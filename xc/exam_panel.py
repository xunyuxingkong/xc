"""Native timed mock exam page."""
import sqlite3
from PySide6.QtCore import QSignalBlocker, QThreadPool, Qt, QTimer
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QMessageBox, QPushButton, QSpinBox, QSplitter, QVBoxLayout, QWidget,
)

from .ui_common import placeholder
from .practice_panel import DraftJob
from .rich_text import RasterCache, RichText
from .exams import ExamService
from scripts.catalog import MODULES
from scripts.draft_store import DraftStore, xournal_recovery_file


def exam_summary(state):
    results, questions, answers = state['results'], state['questions'], state['answers']
    correct = sum(bool(result['correct']) for result in results.values())
    unanswered = sum(answers.get(item['id']) in (None, '', []) for item in questions)
    totals = {}
    for item in questions:
        module = item['module']
        bucket = totals.setdefault(module, [0, 0])
        bucket[0] += int(bool(results[item['id']]['correct']))
        bucket[1] += 1
    modules = '；'.join(f"{MODULES[key][0]} {right}/{total}" for key, (right, total) in totals.items())
    return f"{state['title']} · 模拟正确 {correct}/{len(questions)} · 未答 {unanswered}\n{modules}"


class CustomExamDialog(QDialog):
    def __init__(self, module, parent=None):
        super().__init__(parent)
        self.setWindowTitle('自定义模拟组卷')
        self.module_rows = {}
        self.module_order = []
        self.module_form = QVBoxLayout()
        for key, (label, _, _) in MODULES.items():
            enabled = QCheckBox(label)
            enabled.setChecked(key == module)
            count = QSpinBox()
            count.setRange(1, 300)
            count.setValue(10)
            minutes = QSpinBox()
            minutes.setRange(1, 1440)
            minutes.setValue(60)
            row = QWidget()
            details = QHBoxLayout(row)
            details.setContentsMargins(0, 0, 0, 0)
            details.addWidget(enabled)
            details.addWidget(QLabel('题量'))
            details.addWidget(count)
            details.addWidget(QLabel('时长（分钟）'))
            details.addWidget(minutes)
            up = QPushButton('↑')
            up.setToolTip('本模块计时提前')
            up.clicked.connect(lambda _, item=key: self.move_module_row(item, -1))
            down = QPushButton('↓')
            down.setToolTip('本模块计时延后')
            down.clicked.connect(lambda _, item=key: self.move_module_row(item, 1))
            details.addWidget(up)
            details.addWidget(down)
            self.module_form.addWidget(row)
            self.module_rows[key] = (enabled, count, minutes, row)
            self.module_order.append(key)
        default_row = self.module_rows.get(module, next(iter(self.module_rows.values())))
        self.count, self.minutes = default_row[1], default_row[2]
        self.difficulty = QComboBox()
        self.difficulty.addItem('全部', None)
        for level in range(1, 6):
            self.difficulty.addItem(str(level), level)
        self.source = QComboBox()
        for label, value in (('全部', None), ('原创练习', 'original'), ('资料整理', 'user_provided'), ('考试题', 'exam')):
            self.source.addItem(label, value)
        self.node = QLineEdit()
        self.node.setPlaceholderText('可选，输入知识点稳定 ID')
        self.exclude = QCheckBox('排除已有训练或考试作答的题目')
        self.seed = QSpinBox()
        self.seed.setRange(0, 2147483647)
        self.seed.setToolTip('相同资料、条件和种子生成相同题目顺序。')
        form = QFormLayout()
        for label, widget in (('统一筛选 · 难度', self.difficulty), ('题目来源', self.source),
                              ('知识点 ID', self.node), ('避免重复', self.exclude), ('随机种子', self.seed)):
            form.addRow(label, widget)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel('勾选模块并设置题量、时长；可用箭头调整模块计时顺序。'))
        layout.addLayout(self.module_form)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def values(self):
        sections = [{'module': key, 'count': count.value(), 'duration_seconds': minutes.value() * 60}
                    for key in self.module_order
                    for enabled, count, minutes, _ in [self.module_rows[key]] if enabled.isChecked()]
        return dict(sections=sections, difficulty=self.difficulty.currentData(),
                    source_type=self.source.currentData(), node_id=self.node.text().strip() or None,
                    exclude_attempted=self.exclude.isChecked(), seed=self.seed.value())

    def move_module_row(self, module, offset):
        index = self.module_order.index(module)
        target = max(0, min(len(self.module_order) - 1, index + offset))
        if target == index:
            return
        row = self.module_rows[module][3]
        self.module_form.removeWidget(row)
        self.module_order.pop(index)
        self.module_order.insert(target, module)
        self.module_form.insertWidget(target, row)


class ExamPanel(QWidget):
    def __init__(self, practice, repo, drafts):
        super().__init__()
        self.repo, self.drafts = repo, drafts
        self.practice = practice
        self.module = practice.module
        self.service = ExamService(practice.training, repo)
        self.session = None
        self.image_cache = RasterCache()
        self.image_session = None
        self.state = None
        self.question = None
        self.widgets = []
        self.draft_job = None
        self.draft_editors = {}
        self.papers = QComboBox()
        self.clock = QLabel("")
        self.clock.setObjectName("Clock")
        self.summary = QLabel("选择试卷开始模考")
        self.summary.setObjectName("Caption")
        self.summary.setWordWrap(True)
        self.nav = QListWidget()
        self.nav.setUniformItemSizes(True)
        self.nav.currentRowChanged.connect(self.select)
        self.nav.addItem(placeholder("尚未开始模考"))
        self.content = RichText()
        self.content.setPlainText("选择试卷并点击「开始模考」")
        self.answer = QVBoxLayout()

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(8)
        header.addWidget(self.papers)
        for label, callback in (
            ("开始模考", self.start), ("自定义组卷", self.start_custom),
            ("续做最近试卷", self.resume), ("交卷", self.submit),
        ):
            button = QPushButton(label)
            if label == "开始模考":
                self.start_button = button
                button.setProperty("variant", "primary")
            elif label == "续做最近试卷":
                button.setProperty("variant", "ghost")
            button.clicked.connect(callback)
            header.addWidget(button)
        header.addStretch()
        header.addWidget(self.clock)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        layout.addLayout(header)
        layout.addWidget(self.summary)
        left_card = QFrame()
        left_card.setObjectName("PaneCard")
        left_layout = QVBoxLayout(left_card)
        left_layout.setContentsMargins(14, 12, 14, 12)
        left_layout.addWidget(self.nav)
        right_card = QFrame()
        right_card.setObjectName("PaneCard")
        right = QVBoxLayout(right_card)
        right.setContentsMargins(18, 14, 18, 14)
        right.setSpacing(10)
        right.addWidget(self.content, 1)
        right.addLayout(self.answer)
        columns = QSplitter()
        columns.addWidget(left_card)
        columns.addWidget(right_card)
        columns.setSizes([240, 760])
        layout.addWidget(columns, 1)
        navigation = QHBoxLayout()
        for label, callback in (("上一题", lambda: self.move_question(-1)),
                                ("下一题", lambda: self.move_question(1))):
            button = QPushButton(label)
            button.clicked.connect(callback)
            navigation.addWidget(button)
        self.mark_button = QPushButton("标记本题")
        self.mark_button.clicked.connect(self.toggle_mark)
        self.mark_button.setEnabled(False)
        navigation.addWidget(self.mark_button)
        for label, whole_paper in (('整卷草稿', True), ('本题草稿', False)):
            button = QPushButton(label)
            button.clicked.connect(lambda _, whole=whole_paper: self.open_draft(whole))
            navigation.addWidget(button)
        navigation.addStretch()
        layout.addLayout(navigation)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(1000)
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(500)
        self._save_timer.timeout.connect(self.save)

    def reload(self):
        self.image_cache.clear()
        if (
            self.state and not self.drafts()
            and any(item["status"] != "published" for item in self.state["questions"])
            and self.save()
        ):
            self.session = self.state = self.question = None
            self.nav.clear()
            self.content.setPlainText('选择试卷并点击「开始模考」')
            while self.answer.count():
                self.answer.takeAt(0).widget().deleteLater()
            self.summary.setText("开启待审核内容预览后，可以续做原创草稿样卷。")
            self.clock.clear()
            self.mark_button.setEnabled(False)
        self.papers.clear()
        for paper in self.repo.search("paper", drafts=self.drafts()):
            if not self.service.allows_full_exam(paper):
                continue
            profile = self.repo.get("profile", paper["profile_id"], drafts=self.drafts())
            if profile:
                self.papers.addItem(profile["title"], paper["id"])
        self.start_button.setEnabled(self.papers.count() > 0)
        self.papers.setPlaceholderText("" if self.papers.count() else "暂无可用整卷")
        if self.papers.count():
            self.papers.setCurrentIndex(0)

    def _can_start(self):
        if self.session and self.state and not self.state["submitted"]:
            self.summary.setText("请先完成当前模考，可继续作答或交卷。")
            return False
        try:
            unfinished = self.service.unfinished()
        except (OSError, sqlite3.Error) as exc:
            self.summary.setText(f"无法检查未交卷记录，请稍后重试。{exc}")
            return False
        if unfinished:
            self.summary.setText("有尚未交卷的模考，请点击「续做最近试卷」继续。")
            return False
        return True

    def start(self):
        if not self._can_start():
            return
        try:
            self.session = self.service.start(self.papers.currentData(), self.drafts())
            self.load()
        except Exception as error:
            self.summary.setText(str(error))

    def resume(self):
        if self.session and not self.save():
            return
        try:
            latest = self.service.unfinished() or self.service.latest()
            if not latest:
                self.summary.setText("暂无可续做的模考记录。")
                return
            state = self.service.state(latest)
        except (OSError, sqlite3.Error, ValueError) as exc:
            self.summary.setText(f"无法读取模考记录，请稍后重试。{exc}")
            return
        if not self.drafts() and any(item["status"] != "published" for item in state["questions"]):
            self.summary.setText("请先开启待审核内容预览。")
            return
        self.session = latest
        self.load(state=state)

    def start_custom(self):
        if not self._can_start():
            return
        dialog = CustomExamDialog(self.module(), self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            values = dialog.values()
            sections = values.pop('sections')
            if len(sections) == 1:
                section = sections[0]
                self.session = self.service.start_custom(**section, **values, drafts=self.drafts())
            else:
                self.session = self.service.start_custom_multi(sections, **values, drafts=self.drafts())
            self.load()
        except Exception as error:
            self.summary.setText(str(error))

    def load(self, index=None, *, state=None):
        self.state = self.service.state(self.session) if state is None else state
        module = self.state.get("active_module")
        questions = self.state["questions"]
        if index is None:
            index = next((i for i, q in enumerate(questions) if q["id"] == self.state.get("position")), 0)
        if module and questions[index]["module"] != module:
            index = next(i for i, question in enumerate(questions) if question["module"] == module)
        self.nav.blockSignals(True)
        self.nav.clear()
        for num, question in enumerate(self.state["questions"], 1):
            self.nav.addItem(f"{num:02}")
        self.nav.setCurrentRow(index)
        self.nav.blockSignals(False)
        self.summary.setText(self.state["title"])
        if self.state["submitted"]:
            self.summary.setText(exam_summary(self.state))
        self.show_question(index)
        self.update_clock()

    def save(self):
        if not self.session or not self.question or not self.state or self.state["submitted"]:
            return True
        try:
            if self.question["question_type"] == "calculation":
                answer = self.widgets[0].text().strip()
            elif self.question["question_type"] == "single_choice":
                answer = self.widgets[0].currentData()
            else:
                answer = [box.property("option") for box in self.widgets if box.isChecked()]
            if not self.service.save(self.session, self.question["id"], answer):
                self.load(self.current_index)
                self.summary.setText("答题时间已结束，本次未保存的输入未计入答案。")
                return False
            self.state["answers"][self.question["id"]] = answer
            self.update_navigation()
            return True
        except Exception as exc:
            self.summary.setText(f"保存失败，当前答案仍在。{exc}")
            return False

    def select(self, index):
        if index < 0 or not self.session:
            return
        module = self.state.get("active_module")
        if module and self.state["questions"][index]["module"] != module:
            return
        if not self.save():
            self.nav.blockSignals(True)
            self.nav.setCurrentRow(self.current_index)
            self.nav.blockSignals(False)
            return
        self.show_question(index)

    def update_navigation(self):
        marks = set(self.state["marks"])
        module = self.state.get("active_module")
        with QSignalBlocker(self.nav):
            for index, question in enumerate(self.state["questions"]):
                status = "已答" if self.state["answers"].get(question["id"]) else "未答"
                if question["id"] in marks:
                    status += " · 标记"
                if index == self.current_index:
                    status += " · 当前"
                item = self.nav.item(index)
                available = not module or question["module"] == module
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEnabled if available else
                              item.flags() & ~Qt.ItemFlag.ItemIsEnabled)
                item.setText(f"{index + 1:02}  {status}" + ("" if available else " · 锁定"))
        self.mark_button.setText("取消标记" if self.question["id"] in marks else "标记本题")
        self.mark_button.setEnabled(not self.state["submitted"])

    def move_question(self, step):
        if self.session and self.state:
            target = self.nav.currentRow() + step
            while 0 <= target < self.nav.count():
                if self.nav.item(target).flags() & Qt.ItemFlag.ItemIsEnabled:
                    self.nav.setCurrentRow(target)
                    return
                target += step

    def toggle_mark(self):
        if not self.session or not self.question or self.state["submitted"]:
            return
        qid = self.question["id"]
        marked = qid not in self.state["marks"]
        try:
            if not self.service.set_mark(self.session, qid, marked):
                self.load(self.current_index)
                self.summary.setText("本题作答时间已结束，未修改题目标记。")
                return
            if marked:
                self.state["marks"].append(qid)
            else:
                self.state["marks"].remove(qid)
            self.update_navigation()
        except Exception as exc:
            self.summary.setText(f"无法保存标记，请重试。{exc}")

    def show_question(self, index):
        self.current_index = index
        self.question = question = self.state["questions"][index]
        if not self.state["submitted"]:
            try:
                self.service.remember_position(self.session, question["id"])
            except (OSError, sqlite3.Error) as exc:
                self.summary.setText(f"未能保存续做位置，请检查存储空间。{exc}")
        self.update_navigation()
        try:
            self.service.record_question_shown(self.session, question["id"])
        except Exception:
            pass
        content = [m["title"] + "\n\n" + m["body_markdown"] for m in question.get("materials", [])]
        content.append(question["stem"])
        while self.answer.count():
            self.answer.takeAt(0).widget().deleteLater()
        self.widgets = []
        answer = self.state["answers"].get(question["id"])
        if question["question_type"] == "calculation":
            field = QLineEdit(answer or "")
            self.widgets.append(field)
        elif question["question_type"] == "single_choice":
            field = QComboBox()
            field.addItem("请选择", None)
            for item in question["options"]:
                field.addItem(f"{item['key']}  {item.get('text', item.get('alt', ''))}", item["key"])
            field.setCurrentIndex(max(0, field.findData(answer)))
            self.widgets.append(field)
        else:
            for item in question["options"]:
                box = QCheckBox(f"{item['key']}  {item.get('text', item.get('alt', ''))}")
                box.setProperty("option", item["key"])
                box.setChecked(item["key"] in (answer or []))
                self.widgets.append(box)
        for field in self.widgets:
            self.answer.addWidget(field)
            field.setEnabled(not self.state["submitted"])
            if isinstance(field, QLineEdit):
                field.textEdited.connect(lambda _: self._save_timer.start())
            elif isinstance(field, QComboBox):
                field.currentIndexChanged.connect(lambda _: self.save())
            else:
                field.toggled.connect(lambda _: self.save())
        option_images = []
        for option in question.get('options', []):
            for asset_id in option.get('asset_ids', []):
                image = self.exam_image(asset_id)
                if image.isNull():
                    content.append(f"选项 {option['key']} 的图片快照不可用：{asset_id}")
                else:
                    option_images.append((option['key'], image))
        for key, image in option_images:
            label = QLabel(f"选项 {key}")
            self.answer.addWidget(label)
            picture = QLabel()
            picture.setPixmap(QPixmap.fromImage(image).scaledToWidth(
                min(420, image.width()), Qt.TransformationMode.SmoothTransformation))
            self.answer.addWidget(picture)
        if self.state["submitted"]:
            result = self.state["results"][question["id"]]
            correct = result["grading"]["answers"] if result["grading"] else result["answers"]
            content.append("参考答案：" + "、".join(correct))
            if result.get("exam_labels"):
                content.append("本卷选项 → 解析中的规范选项：" + "、".join(
                    f"{source} → {key}" for source, key in sorted(result["exam_labels"].items())))
            content.extend(solution["content"] for solution in result["solutions"])
        images = {}
        identifiers = list(question.get('assets', []))
        for material in question.get('materials', []):
            identifiers.extend(material.get('assets', []))
        for asset_id in dict.fromkeys(identifiers):
            image = self.exam_image(asset_id)
            if image.isNull():
                content.append(f"图片快照不可用：{asset_id}")
            else:
                images['xc-exam-asset:' + asset_id] = image
        self.content.markdown("\n\n".join(content), images=images)

    def exam_image(self, asset_id):
        if self.image_session != self.session:
            self.image_cache.clear()
            self.image_session = self.session
        try:
            return self.image_cache.get(asset_id, lambda: self.service.asset(self.session, asset_id))
        except (OSError, ValueError, sqlite3.Error) as error:
            self.summary.setText(str(error))
            return QImage()

    def open_draft(self, whole_paper):
        if not self.session or not self.question:
            self.summary.setText('请先开始或续做一场模考。')
            return
        if self.draft_job:
            return
        store = self.practice.scratch
        if not store.exe:
            self.summary.setText('未找到 Xournal++，可在「应用」菜单设置程序路径。')
            return
        scope, identifier = ('paper', 'whole-paper') if whole_paper else ('questions', self.question['id'])
        key = self.session, scope, identifier
        self.draft_editors = {item: process for item, process in self.draft_editors.items() if process.poll() is None}
        if key in self.draft_editors:
            self.summary.setText('这份草稿已在 Xournal++ 中打开。')
            return
        if xournal_recovery_file():
            QMessageBox.information(self, 'Xournal++ 恢复文件', '检测到紧急恢复文件。请在 Xournal++ 中按提示处理。')
        draft = DraftStore(store.drafts / 'exams' / self.session / scope,
                           store.previews / 'exams' / self.session / scope, store.exe)

        def opened(_, error, process):
            self.draft_job = None
            if error:
                self.summary.setText(error)
            else:
                self.draft_editors[key] = process

        job = DraftJob(identifier, draft.launch_editor)
        job.signals.complete.connect(opened)
        self.draft_job = job
        QThreadPool.globalInstance().start(job)

    def submit(self):
        if self.session and self.state and not self.state["submitted"]:
            if QMessageBox.question(self, "交卷", "确认提交这份试卷？") == QMessageBox.StandardButton.Yes and self.save():
                self.service.state(self.session, submit=True)
                self.load(self.current_index)

    def update_clock(self):
        module = self.state.get("active_module")
        left = self.state["section_remaining"] if module else self.state["remaining"]
        label = MODULES[module][0] if module else "剩余"
        self.clock.setText("已交卷" if self.state["submitted"] else f"{label} {left // 60:02}:{left % 60:02}")

    def tick(self):
        if not self.session or not self.state or self.state["submitted"]:
            return
        # Local countdown from the deadlines state() already returned;
        # full state() per second re-parsed the whole snapshot under a
        # write transaction and fought save() for the write lock. Only
        # expiry / section change (or a legacy state without deadlines)
        # goes back to the service.
        import time as _time
        deadline = self.state.get("deadline")
        if deadline is None:
            try:
                current = self.service.state(self.session)
            except Exception as exc:
                self.summary.setText(f"无法更新考试时间，已保存答案仍保留，请检查后重试。{exc}")
                return
            if current["submitted"] or current.get("active_module") != self.state.get("active_module"):
                self.load(self.current_index)
            else:
                self.state.update({key: current.get(key) for key in
                                   ("remaining", "section_remaining", "deadline",
                                    "section_deadlines", "active_module")})
                self.update_clock()
            return
        now = int(_time.time())
        remaining = max(0, deadline - now)
        section = next(((module, end) for module, end
                        in self.state.get("section_deadlines") or [] if now < end), None)
        active = section[0] if section else None
        if not remaining or active != self.state.get("active_module"):
            self.load(self.current_index)
            return
        self.state["remaining"] = remaining
        self.state["section_remaining"] = section[1] - now if section else None
        self.update_clock()
