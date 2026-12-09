"""Native, split-pane training with Xournal++ editing and local preview."""
import gzip
import re
import sqlite3
import sys
from time import monotonic

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QImage, QPixmap, QTextDocument
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QFrame, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox,
    QPushButton, QRadioButton, QScrollArea, QSizePolicy, QSpinBox, QSplitter, QVBoxLayout, QWidget,
)

from scripts.draft_store import DraftStore, find_xournalpp
from .desktop import LocalBrowser, ROLE
from .training import TrainingService


class DraftSignals(QObject):
    complete = Signal(str, object, object)


class DraftJob(QRunnable):
    def __init__(self, question_id, action):
        super().__init__()
        self.question_id = question_id
        self.action = action
        self.signals = DraftSignals()

    def run(self):
        result = None
        try:
            error = None
            result = self.action(self.question_id)
        except Exception as exc:
            error = str(exc)
        self.signals.complete.emit(self.question_id, error, result)


class PracticePanel(QWidget):
    def __init__(self, root, data, repository, module, drafts):
        super().__init__()
        self.repo, self.module, self.drafts = repository, module, drafts
        self.training = TrainingService(data / "user.sqlite3")
        self.scratch = DraftStore(root / "drafts", data / "desktop-previews", find_xournalpp())
        self.attempt = None
        self.question = None
        self.started = 0
        self.elapsed = 0
        self.draft_job = None
        self.draft_success = None
        self.editors = {}
        self.page = 1
        self.choices = None
        self.inputs = []

        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索题干或题目 ID")
        self.search.textChanged.connect(self.reload)
        self.difficulty = QComboBox()
        self.difficulty.addItem("全部难度", None)
        for level in range(1, 6):
            self.difficulty.addItem(f"难度 {level}", level)
        self.difficulty.currentIndexChanged.connect(self.reload)
        self.source_filter = QComboBox()
        for label, kind in (("全部来源", None), ("原创练习", "original"), ("资料整理", "user_provided"), ("考试题", "exam")):
            self.source_filter.addItem(label, kind)
        self.source_filter.currentIndexChanged.connect(self.reload)
        self.questions = QListWidget()
        self.questions.setWordWrap(True)
        self.questions.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.questions.itemActivated.connect(self.open_question)
        open_button = QPushButton("开始或继续作答")
        open_button.setProperty("variant", "primary")
        open_button.clicked.connect(lambda: self.open_question(self.questions.currentItem()))
        directory = QWidget()
        listing = QVBoxLayout(directory)
        listing.setContentsMargins(0, 0, 0, 0)
        listing.setSpacing(8)
        listing.addWidget(self.search)
        listing.addWidget(self.difficulty)
        listing.addWidget(self.source_filter)
        listing.addWidget(self.questions)
        listing.addWidget(open_button)

        self.stem = LocalBrowser()
        self.stem.setPlainText("选择一道题，开始专项训练。")
        self.stem.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.stem.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.answers = QVBoxLayout()
        self.answers.setContentsMargins(0, 0, 0, 0)
        self.answers.setSpacing(8)
        self.clock = QLabel("00:00")
        self.clock.setObjectName("Clock")
        self.status = QLabel("")
        self.status.setObjectName("Caption")
        self.status.setWordWrap(True)
        submit = QPushButton("提交答案")
        submit.setProperty("variant", "primary")
        submit.clicked.connect(self.submit)
        retry = QPushButton("重新作答")
        retry.setProperty("variant", "ghost")
        retry.clicked.connect(lambda: self.open_question(self.questions.currentItem(), retry=True))
        controls = QHBoxLayout()
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setSpacing(8)
        controls.addWidget(submit)
        controls.addWidget(retry)
        controls.addStretch()
        controls.addWidget(self.clock)
        answer = QWidget()
        answer_layout = QVBoxLayout(answer)
        answer_layout.setContentsMargins(0, 0, 0, 0)
        answer_layout.setSpacing(10)
        answer_layout.addWidget(self.stem)
        answer_layout.addLayout(self.answers)
        answer_layout.addLayout(controls)
        answer_layout.addWidget(self.status)
        answer_layout.addStretch()

        self.preview = QLabel("请选择一道题")
        self.preview.setObjectName("Empty")
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setWordWrap(True)
        well = QFrame()
        well.setObjectName("PreviewWell")
        well_layout = QVBoxLayout(well)
        well_layout.setContentsMargins(16, 16, 16, 16)
        well_layout.addWidget(self.preview)
        scroller = QScrollArea()
        scroller.setWidget(well)
        scroller.setWidgetResizable(True)
        edit = QPushButton("用 Xournal++ 编辑")
        edit.setProperty("variant", "primary")
        edit.clicked.connect(lambda: self.open_editor(False))
        alongside = QPushButton("并排打开")
        alongside.clicked.connect(lambda: self.open_editor(True))
        alongside.setVisible(sys.platform == "win32")
        render = QPushButton("刷新草稿预览")
        render.clicked.connect(self.render_page)
        reset = QPushButton("备份并重置")
        reset.setProperty("variant", "ghost")
        reset.clicked.connect(self.reset_draft)
        restore = QPushButton("恢复备份")
        restore.setProperty("variant", "ghost")
        restore.clicked.connect(self.restore_draft)
        self.page_select = QSpinBox()
        self.page_select.setPrefix("第 ")
        self.page_select.setSuffix(" 页")
        self.page_select.setRange(1, 1)
        self.page_select.valueChanged.connect(self.change_page)
        draft_controls = QHBoxLayout()
        draft_controls.setContentsMargins(0, 0, 0, 0)
        draft_controls.setSpacing(8)
        for button in (edit, alongside, render):
            draft_controls.addWidget(button)
        draft_controls.addStretch()
        draft_extra = QHBoxLayout()
        draft_extra.setContentsMargins(0, 0, 0, 0)
        draft_extra.setSpacing(8)
        for button in (reset, restore, self.page_select):
            draft_extra.addWidget(button)
        draft_extra.addStretch()
        draft = QWidget()
        draft_layout = QVBoxLayout(draft)
        draft_layout.setContentsMargins(0, 0, 0, 0)
        draft_layout.setSpacing(8)
        caption = QLabel("草稿预览")
        caption.setObjectName("SectionTitle")
        draft_layout.addWidget(caption)
        draft_layout.addLayout(draft_controls)
        draft_layout.addLayout(draft_extra)
        draft_layout.addWidget(scroller)
        self.draft_status = QLabel("在 Xournal++ 中编辑并保存后，可刷新预览。")
        self.draft_status.setObjectName("Caption")
        self.draft_status.setWordWrap(True)
        draft_layout.addWidget(self.draft_status)
        directory.setMinimumWidth(210)
        answer.setMinimumWidth(340)
        draft.setMinimumWidth(370)
        split = QSplitter()
        for panel in (directory, answer, draft):
            split.addWidget(panel)
        split.setSizes([225, 430, 470])
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(split)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update_clock)
        self.timer.start(500)
        self.preview_timer = QTimer(self)
        self.preview_timer.timeout.connect(self.refresh_preview_if_changed)
        self.preview_timer.start(3000)
        self.preview_revision = None
        self.fit_timer = QTimer(self)
        self.fit_timer.setSingleShot(True)
        self.fit_timer.timeout.connect(self.fit_stem)

    def fit_stem(self):
        """Size the stem card to its content so answers stay close to the question."""
        document = self.stem.document()
        document.setTextWidth(max(280, self.stem.viewport().width()))
        height = max(96, min(int(document.size().height()) + 44, 460))
        self.stem.setFixedHeight(height)
        overflow = self.stem.verticalScrollBar().maximum()
        if overflow > 0 and height < 460:
            self.stem.setFixedHeight(min(460, height + overflow + 2))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.question:
            self.fit_timer.start(120)

    def showEvent(self, event):
        super().showEvent(event)
        if self.question:
            self.fit_timer.start(0)

    def reload(self, *_):
        if self.question and self.question["status"] != "published" and not self.drafts() and self.save():
            self.attempt = self.question = None
            self.started = self.elapsed = 0
            self.stem.setPlainText("选择一道题，开始专项训练。")
            while self.answers.count():
                self.answers.takeAt(0).widget().deleteLater()
            self.preview.setText("请选择一道题")
            self.status.clear()
        self.questions.clear()
        for question in self.repo.search("question", self.search.text(), self.module(), drafts=self.drafts(), limit=-1):
            if self.difficulty.currentData() and question["difficulty"] != self.difficulty.currentData():
                continue
            if self.source_filter.currentData() and question["source"]["type"] != self.source_filter.currentData():
                continue
            label = question["stem"]
            if question["status"] != "published":
                label = "待审核 · " + label
            item = QListWidgetItem(label, self.questions)
            item.setToolTip(label)
            item.setData(ROLE, question["id"])
            if self.question and question["id"] == self.question["id"]:
                self.questions.setCurrentItem(item)
        if self.questions.count() and not self.questions.currentItem():
            self.questions.setCurrentRow(0)

    def open_question(self, item, *, retry=False):
        if not item or not self.save():
            return
        question = self.repo.get("question", item.data(ROLE), drafts=self.drafts())
        if not question:
            return
        materials = [self.repo.get("material", mid, drafts=self.drafts()) for mid in question.get("material_ids", [])]
        if any(material is None for material in materials):
            self.status.setText("材料不可用，请检查资料状态。")
            return
        try:
            attempt = self.training.start(question, retry=retry, materials=materials)
            state = self.training.resume(attempt)
        except Exception as exc:
            self.status.setText(f"作答记录无法打开：{exc}")
            return
        self.attempt = attempt
        self.question = state["question"]
        self.elapsed = state["elapsed_ms"]
        self.started = 0 if state["submitted"] else monotonic()
        self.page = 1
        self.preview_revision = None
        self.page_select.blockSignals(True)
        self.page_select.setValue(1)
        self.page_select.blockSignals(False)
        self.status.clear()
        self.stem.markdown("\n\n".join([
            f"**{question['id']}**",
            *[material["title"] + "\n\n" + material["body_markdown"] for material in self.question.get("materials", [])],
            self.question["stem"],
        ]))
        self.add_images(self.stem, self.question["assets"] + [
            aid for material in self.question.get("materials", []) for aid in material["assets"]
        ])
        self.fit_stem()
        while self.answers.count():
            item = self.answers.takeAt(0)
            item.widget().deleteLater()
        self.inputs = []
        if self.choices:
            self.choices.deleteLater()
        self.choices = QButtonGroup(self)
        if self.question["question_type"] == "calculation":
            field = QLineEdit(str(state["answer"] or ""))
            field.setPlaceholderText("填写计算结果")
            field.editingFinished.connect(self.save)
            self.answers.addWidget(field)
            self.inputs.append(field)
        else:
            multiple = self.question["question_type"] == "multiple_choice"
            self.choices.setExclusive(not multiple)
            selected = state["answer"] if multiple else [state["answer"]]
            for option in self.question["options"]:
                widget = QCheckBox if multiple else QRadioButton
                field = widget(f"{option['key']}  {option.get('text') or option.get('alt') or option.get('latex', '')}")
                field.setProperty("answer", option["key"])
                field.setChecked(option["key"] in (selected or []))
                field.clicked.connect(self.save)
                self.choices.addButton(field)
                self.answers.addWidget(field)
                for aid in option.get("asset_ids", []):
                    image = self.image(aid)
                    if not image.isNull():
                        picture = QLabel()
                        picture.setPixmap(QPixmap.fromImage(image).scaledToWidth(
                            min(420, image.width()), Qt.TransformationMode.SmoothTransformation))
                        self.answers.addWidget(picture)
                self.inputs.append(field)
        if state["submitted"]:
            self.show_result(self.training.submit(attempt))
        self.update_clock()
        self.show_preview()

    def elapsed_ms(self):
        return self.elapsed + (int((monotonic() - self.started) * 1000) if self.started else 0)

    def update_clock(self):
        elapsed = self.elapsed_ms() // 1000
        self.clock.setText(f"{elapsed // 60:02}:{elapsed % 60:02}")

    def save(self, *_):
        if not self.attempt or not self.started:
            return True
        if self.question["question_type"] == "calculation":
            answer = self.inputs[0].text().strip()
        else:
            choices = [field.property("answer") for field in self.inputs if field.isChecked()]
            answer = choices if self.question["question_type"] == "multiple_choice" else next(iter(choices), None)
        try:
            self.training.save_answer(self.attempt, answer, self.elapsed_ms())
        except Exception as exc:
            self.status.setText(f"保存失败，当前作答仍在，请重试。{exc}")
            return False
        return True

    def submit(self):
        if not self.attempt or not self.started or not self.save():
            return
        try:
            result = self.training.submit(self.attempt)
        except (ValueError, OSError, sqlite3.Error) as exc:
            self.status.setText(str(exc))
            return
        self.elapsed = self.elapsed_ms()
        self.started = 0
        self.show_result(result)

    def show_result(self, result):
        for field in self.inputs:
            field.setEnabled(False)
        answer = result["grading"]["answers"] if result["grading"] else result["answers"]
        outcome = "回答正确" if result["correct"] else "回答错误"
        content = "\n\n".join(solution["content"] for solution in result["solutions"])
        self.stem.markdown(self.stem.document().toMarkdown() + f"\n\n**{outcome} · 参考答案 {'、'.join(answer)}**\n\n{content}")

    def image(self, asset_id):
        path = self.repo.asset_path(asset_id)
        return QImage(str(path)) if path else QImage()

    def add_images(self, browser, assets):
        from PySide6.QtCore import QUrl
        cursor = browser.textCursor()
        for aid in assets:
            image = self.image(aid)
            if not image.isNull():
                url = QUrl("xc-asset:" + aid)
                rendered = image.scaledToWidth(min(560, image.width()), Qt.TransformationMode.SmoothTransformation)
                browser.document().addResource(QTextDocument.ResourceType.ImageResource, url, rendered)
                cursor.movePosition(cursor.MoveOperation.End)
                cursor.insertBlock()
                cursor.insertImage(url.toString())

    def show_preview(self):
        qid = self.question["id"]
        path = self.scratch.preview_path(qid, self.page)
        pixmap = QPixmap(str(path))
        if pixmap.isNull():
            self.preview.setText("暂无草稿预览")
        else:
            self.preview.setPixmap(pixmap.scaledToWidth(430, Qt.TransformationMode.SmoothTransformation))
        state = self.scratch.state(qid, self.page)
        if state["exists"]:
            try:
                with gzip.open(self.scratch.path(qid), "rb") as document:
                    pages = len(re.findall(rb"<page(?:\s|>)", document.read(32 * 1024 * 1024)))
            except (OSError, EOFError):
                pages = 1
            self.page_select.setMaximum(max(1, min(pages, 1000)))
        else:
            self.page_select.setMaximum(1)
        text = "预览来自已保存的文件。" if state["exists"] else "用 Xournal++ 编辑，保存后刷新预览。"
        if not self.scratch.exe:
            text = "未找到 Xournal++。可以继续答题。"
        elif state["stale"]:
            text = "保存文件后，点击刷新草稿预览。"
        self.draft_status.setText(text)

    def reset_draft(self):
        if self.question and QMessageBox.question(self, "重置草稿", "先关闭 Xournal++ 中该草稿。确认备份并重置？") == QMessageBox.StandardButton.Yes:
            self.run_draft(self.scratch.reset)

    def restore_draft(self):
        if not self.question or self.draft_job:
            return
        names = [item.name for item in self.scratch.backups(self.question["id"])]
        if not names:
            self.draft_status.setText("没有可恢复的草稿备份。")
            return
        selected, accepted = QInputDialog.getItem(self, "恢复备份", "请选择备份，当前草稿将先备份。", names, editable=False)
        if accepted:
            self.run_draft(lambda qid: self.scratch.restore(qid, selected))

    def change_page(self, page):
        self.page = page
        if self.question:
            self.show_preview()
            if self.scratch.state(self.question["id"], page)["stale"]:
                self.render_page()

    def render_page(self):
        page = self.page
        self.run_draft(lambda qid: self.scratch.render(qid, page))

    def refresh_preview_if_changed(self):
        if not self.isVisible() or not self.question or self.draft_job or not self.scratch.exe:
            return
        state = self.scratch.state(self.question["id"], self.page)
        revision = self.question["id"], self.page, state["updated_at"]
        if state["stale"] and revision != self.preview_revision:
            self.preview_revision = revision
            self.render_page()

    def open_editor(self, alongside):
        if not self.question or self.draft_job:
            return
        qid = self.question["id"]

        def opened(process):
            self.editors[qid] = process
            if alongside:
                self.arrange_editor(qid, process)
            else:
                self.draft_status.setText("已请求打开 Xournal++；保存后客户端会刷新预览。")

        process = self.editors.get(qid)
        if process and process.poll() is None:
            opened(process)
        else:
            self.run_draft(self.scratch.launch_editor, opened)

    def arrange_editor(self, qid, process):
        from .windows import NativeWindows

        native = NativeWindows()
        deadline = monotonic() + 7

        def wait_for_window():
            if not self.question or self.question["id"] != qid:
                return
            hwnd = native.editor_window(process.pid, self.scratch.path(qid).name)
            if hwnd:
                try:
                    top = self.window()
                    if top.isMaximized() or top.isFullScreen():
                        top.showNormal()
                    native.arrange(int(top.winId()), hwnd)
                except (OSError, ValueError) as error:
                    self.draft_status.setText(f"Xournal++ 已打开，无法自动并排：{error}")
                else:
                    self.draft_status.setText("Xournal++ 已并排打开；保存后客户端会刷新预览。")
            elif monotonic() < deadline and process.poll() is None:
                QTimer.singleShot(150, wait_for_window)
            else:
                self.draft_status.setText("未能找到这道题的独立窗口，可在 Xournal++ 中继续编辑。")

        wait_for_window()

    def run_draft(self, action, on_success=None):
        if not self.question or self.draft_job:
            return
        self.draft_job = DraftJob(self.question["id"], action)
        self.draft_success = on_success
        self.draft_job.signals.complete.connect(self.draft_ready)
        self.draft_status.setText("正在处理草稿…")
        QThreadPool.globalInstance().start(self.draft_job)

    def draft_ready(self, question_id, error, result):
        self.draft_job = None
        on_success, self.draft_success = self.draft_success, None
        if not self.question or self.question["id"] != question_id:
            return
        if error:
            self.draft_status.setText(error)
        else:
            self.show_preview()
            if on_success:
                on_success(result)
