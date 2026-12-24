"""Native, split-pane training with Xournal++ editing and local preview."""
import gzip
import re
import sqlite3
import sys
from pathlib import Path
from time import monotonic

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QImage, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox,
    QPushButton, QRadioButton, QScrollArea, QSizePolicy, QSpinBox, QSplitter, QStackedWidget, QVBoxLayout, QWidget,
)

from scripts.draft_store import DraftStore, find_xournalpp, inspect_xournalpp, xournal_recovery_file
from .ui_common import ROLE, Debouncer
from .rich_text import RichText, read_raster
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


class DockHost(QWidget):
    resized = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_NativeWindow, True)
        self.setMinimumSize(300, 240)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.resized.emit()


class PracticePanel(QWidget):
    xournal_configured = Signal(str)
    submitted = Signal(str, bool)
    PAGE_SIZE = 100

    def __init__(self, root, data, repository, module, drafts, settings=None):
        super().__init__()
        self.repo, self.module, self.drafts = repository, module, drafts
        self.training = TrainingService(data / "user.sqlite3")
        self.settings = settings
        configured = settings.value("xournal/executable", "", type=str) if settings else None
        self.xournal_config_missing = bool(configured and not Path(configured).is_file())
        self.scratch = DraftStore(root / "drafts", data / "desktop-previews", find_xournalpp(configured))
        self.attempt = None
        self.question = None
        self.started = 0
        self.paused = False
        self.elapsed = 0
        self.draft_job = None
        self.draft_success = None
        self.xournal_config_job = None
        self.editors = {}
        self.docked_editor = None
        self.native_windows = None
        self.pending_dock = None
        self.dock_timer = QTimer(self)
        self.dock_timer.setInterval(150)
        self.dock_timer.timeout.connect(self.keep_docked_aligned)
        self.page = 1
        self.choices = None
        self.inputs = []
        self.page_index = 0
        self.answer_save_timer = QTimer(self)
        self.answer_save_timer.setSingleShot(True)
        self.answer_save_timer.timeout.connect(self.save)

        self._filter_debounce = Debouncer(self, self.filters_changed)
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索题干或题目 ID")
        self.search.textChanged.connect(self._filter_debounce.schedule)
        self.difficulty = QComboBox()
        self.difficulty.addItem("全部难度", None)
        for level in range(1, 6):
            self.difficulty.addItem(f"难度 {level}", level)
        self.difficulty.currentIndexChanged.connect(self.filters_changed)
        self.source_filter = QComboBox()
        for label, kind in (("全部来源", None), ("原创练习", "original"), ("资料整理", "user_provided"), ("考试题", "exam")):
            self.source_filter.addItem(label, kind)
        self.source_filter.currentIndexChanged.connect(self.filters_changed)
        self.knowledge_filter = QLineEdit()
        self.knowledge_filter.setPlaceholderText('知识点 / 分类 ID')
        self.knowledge_filter.textChanged.connect(self._filter_debounce.schedule)
        self.progress_filter = QComboBox()
        for label, value in (("全部进度", None), ("未做", "new"), ("已做", "attempted"),
                             ("曾经答错", "wrong"), ("收藏", "favorite")):
            self.progress_filter.addItem(label, value)
        self.progress_filter.currentIndexChanged.connect(self.filters_changed)
        self.questions = QListWidget()
        self.questions.setUniformItemSizes(True)
        self.questions.setWordWrap(True)
        self.questions.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.questions.itemActivated.connect(self.open_question)
        open_button = QPushButton("开始或继续作答")
        open_button.setProperty("variant", "primary")
        open_button.clicked.connect(lambda: self.open_question(self.questions.currentItem()))
        directory = QFrame()
        self.setObjectName("Practice")
        directory.setObjectName("PaneCard")
        listing = QVBoxLayout(directory)
        listing.setContentsMargins(16, 14, 16, 14)
        listing.setSpacing(8)
        listing.addWidget(self.search)
        filter_row1 = QHBoxLayout()
        filter_row1.setSpacing(8)
        filter_row1.addWidget(self.difficulty, 1)
        filter_row1.addWidget(self.source_filter, 1)
        listing.addLayout(filter_row1)
        filter_row2 = QHBoxLayout()
        filter_row2.setSpacing(8)
        filter_row2.addWidget(self.knowledge_filter, 1)
        filter_row2.addWidget(self.progress_filter, 1)
        listing.addLayout(filter_row2)
        self.questions_header = QLabel("题目列表")
        self.questions_header.setObjectName("SectionTitle")
        listing.insertWidget(0, self.questions_header)
        listing.addWidget(self.questions, 1)
        page_controls = QHBoxLayout()
        self.previous_page = QPushButton('上一页')
        self.previous_page.clicked.connect(lambda: self.change_list_page(-1))
        self.page_label = QLabel('第 1 页')
        self.page_label.setObjectName('Caption')
        self.next_page = QPushButton('下一页')
        self.next_page.clicked.connect(lambda: self.change_list_page(1))
        page_controls.addWidget(self.previous_page)
        page_controls.addStretch()
        page_controls.addWidget(self.page_label)
        page_controls.addStretch()
        page_controls.addWidget(self.next_page)
        listing.addLayout(page_controls)
        listing.addWidget(open_button)
        question_navigation = QHBoxLayout()
        for label, step in (("上一题", -1), ("下一题", 1)):
            button = QPushButton(label)
            button.clicked.connect(lambda _checked=False, delta=step: self.move_question(delta))
            question_navigation.addWidget(button, 1)
        listing.addLayout(question_navigation)

        self.stem = RichText()
        self.stem.setPlainText("选择左侧题目开始作答")
        self.stem.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.answers = QVBoxLayout()
        self.answers.setContentsMargins(0, 0, 0, 0)
        self.answers.setSpacing(8)
        self.clock = QLabel("00:00")
        self.clock.setObjectName("Clock")
        self.status = QLabel("")
        self.status.setObjectName("Caption")
        self.status.setWordWrap(True)
        submit = QPushButton("提交答案")
        self.submit_button = submit
        self.submit_button.setEnabled(False)
        submit.setToolTip("快捷键：Ctrl+Enter")
        submit.setProperty("variant", "primary")
        submit.clicked.connect(self.submit)
        retry = QPushButton("重新作答")
        retry.setProperty("variant", "ghost")
        retry.clicked.connect(self.retry_current)
        self.pause_button = QPushButton("暂停计时")
        self.pause_button.setEnabled(False)
        self.pause_button.clicked.connect(self.toggle_pause)
        self.favorite = QCheckBox('收藏本题')
        self.favorite.setEnabled(False)
        self.favorite.toggled.connect(self.favorite_changed)
        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        section = QLabel("作答")
        section.setObjectName("SectionTitle")
        header.addWidget(section)
        header.addStretch()
        header.addWidget(self.clock)
        controls = QHBoxLayout()
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setSpacing(8)
        controls.addWidget(submit)
        controls.addWidget(retry)
        controls.addWidget(self.pause_button)
        controls.addStretch()
        controls.addWidget(self.favorite)
        self.return_learning = QPushButton('返回教材')
        self.return_learning.setProperty("variant", "ghost")
        self.return_learning.setEnabled(False)
        self.return_recognition = QPushButton('返回辨型')
        self.return_recognition.setProperty("variant", "ghost")
        self.return_recognition.hide()
        links = QHBoxLayout()
        links.setContentsMargins(0, 0, 0, 0)
        links.setSpacing(8)
        links.addWidget(self.return_learning)
        links.addWidget(self.return_recognition)
        links.addStretch()
        answer = QFrame()
        answer.setObjectName("PaneCard")
        answer_layout = QVBoxLayout(answer)
        answer_layout.setContentsMargins(18, 14, 18, 14)
        answer_layout.setSpacing(14)
        answer_layout.addLayout(header)
        answer_layout.addWidget(self.stem)
        answer_layout.addLayout(self.answers)
        answer_layout.addLayout(controls)
        answer_layout.addLayout(links)
        answer_layout.addWidget(self.status)
        answer_layout.addStretch()

        self.preview = QLabel("暂无草稿预览")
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
        edit.setProperty("variant", "subtle")
        edit.clicked.connect(lambda: self.open_editor(False))
        alongside = QPushButton("并排打开")
        alongside.clicked.connect(lambda: self.open_editor(True))
        alongside.setVisible(sys.platform == "win32")
        dock = QPushButton("停靠编辑")
        dock.clicked.connect(self.dock_editor)
        dock.setVisible(sys.platform == "win32")
        render = QPushButton("刷新草稿预览")
        render.clicked.connect(self.render_page)
        self.preview_toggle = QPushButton("显示已保存预览")
        self.preview_toggle.clicked.connect(self.toggle_dock_view)
        self.preview_toggle.setVisible(False)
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
        self.page_select.setMinimumWidth(98)
        self.page_select.valueChanged.connect(self.change_page)
        draft_controls = QHBoxLayout()
        draft_controls.setContentsMargins(0, 0, 0, 0)
        draft_controls.setSpacing(8)
        for button in (edit, alongside, dock):
            draft_controls.addWidget(button)
        draft_controls.addStretch()
        draft_extra = QHBoxLayout()
        draft_extra.setContentsMargins(0, 0, 0, 0)
        draft_extra.setSpacing(8)
        for widget in (render, self.page_select, self.preview_toggle):
            draft_extra.addWidget(widget)
        draft_extra.addStretch()
        maintenance = QHBoxLayout()
        maintenance.addStretch()
        for button in (reset, restore):
            maintenance.addWidget(button)
        draft = QFrame()
        draft.setObjectName("PaneCard")
        draft_layout = QVBoxLayout(draft)
        draft_layout.setContentsMargins(18, 14, 18, 14)
        draft_layout.setSpacing(8)
        caption = QLabel("草稿预览")
        caption.setObjectName("SectionTitle")
        draft_layout.addWidget(caption)
        draft_layout.addLayout(draft_controls)
        self.editor_host = DockHost()
        self.editor_host.resized.connect(self.resize_docked_editor)
        self.editor_stack = QStackedWidget()
        self.editor_stack.addWidget(scroller)
        self.editor_stack.addWidget(self.editor_host)
        self.editor_stack.setCurrentWidget(scroller)
        draft_layout.addWidget(self.editor_stack)
        draft_layout.addLayout(draft_extra)
        draft_layout.addLayout(maintenance)
        self.draft_status = QLabel("")
        if self.xournal_config_missing:
            self.draft_status.setText("保存的 Xournal++ 路径不可用，已尝试自动查找；可从应用菜单重新设置。")
        self.draft_status.setObjectName("Caption")
        self.draft_status.setWordWrap(True)
        draft_layout.addWidget(self.draft_status)
        directory.setMinimumWidth(250)
        answer.setMinimumWidth(340)
        draft.setMinimumWidth(360)
        split = QSplitter()
        self.split = split
        for panel in (directory, answer, draft):
            split.addWidget(panel)
        split.setHandleWidth(14)
        split.setSizes([270, 530, 360])
        if self.settings:
            saved = self.settings.value("practice/splitter")
            if saved:
                split.restoreState(saved)
            split.splitterMoved.connect(lambda *_: self.settings.setValue("practice/splitter", split.saveState()))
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
        self.stem.height_changed.connect(lambda: self.fit_timer.start(0))
        self.shortcuts = []
        for sequence, callback in (("Alt+Left", lambda: self.move_question(-1)),
                                   ("Alt+Right", lambda: self.move_question(1)),
                                   ("Ctrl+Return", self.submit), ("Ctrl+Enter", self.submit)):
            shortcut = QShortcut(QKeySequence(sequence), self)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(callback)
            self.shortcuts.append(shortcut)

    def fit_stem(self):
        """Size the stem card to its content so answers stay close to the question."""
        if self.stem.currentWidget() is self.stem.web:
            content_height = self.stem.web.page().contentsSize().height()
            height = max(self.stem.height(), int(content_height))
        else:
            document = self.stem.native.document()
            document.setTextWidth(max(280, self.stem.width() - 20))
            height = int(document.size().height()) + 22
        height = max(72, min(height, 460))
        if height != self.stem.height():
            self.stem.setFixedHeight(height)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.question:
            self.fit_timer.start(120)

    def showEvent(self, event):
        super().showEvent(event)
        self._check_exam_lock()
        if self.question:
            self.fit_timer.start(0)

    def _check_exam_lock(self):
        guard = getattr(self, 'can_practice', None)
        if not self.question or not guard or guard(self.question['id']):
            return False
        if self.save():
            self._clear_current_question()
            self.status.setText("这道题属于尚未交卷的模考，交卷后可重新打开。")
        return True

    def filters_changed(self, *_):
        self.page_index = 0
        self.reload()

    def change_list_page(self, direction):
        if direction < 0 and self.page_index == 0:
            return
        if direction > 0 and not self.next_page.isEnabled():
            return
        self.page_index += direction
        self.reload()

    def _clear_current_question(self):
        self.attempt = self.question = None
        self.return_recognition.hide()
        self.started = self.elapsed = 0
        self.paused = False
        self.pause_button.setEnabled(False)
        self.pause_button.setText("暂停计时")
        self.submit_button.setEnabled(False)
        self.favorite.setEnabled(False)
        self.stem.setPlainText("选择左侧题目开始作答")
        self.inputs = []
        while self.answers.count():
            widget = self.answers.takeAt(0).widget()
            widget.hide()
            widget.deleteLater()
        self.preview.setText("请选择一道题")
        self.status.clear()

    def reload(self, *_):
        if self.question and self.question["status"] != "published" and not self.drafts() and self.save():
            self._clear_current_question()
        self.questions.clear()
        difficulty = self.difficulty.currentData()
        source = self.source_filter.currentData()
        progress = self.progress_filter.currentData()
        attempted = self.training.attempted_question_ids() if progress in {'new', 'attempted'} else set()
        wrong = self.training.wrong_question_ids() if progress == 'wrong' else set()
        favorites = self.training.favorite_question_ids() if progress == 'favorite' else set()
        knowledge = self.knowledge_filter.text().strip().casefold()
        matching_nodes = set()
        if knowledge:
            for node in self.repo.search('node', module=self.module(), drafts=self.drafts(), limit=-1):
                meta = node['meta']
                if any(knowledge in meta.get(field, '').casefold() for field in ('title', 'category_id', 'model_id')):
                    matching_nodes.add(meta['id'])

        def matches(question):
            context = getattr(self, 'exercise_context', None)
            if context is not None and question['id'] not in context.question_ids:
                return False
            if difficulty and question["difficulty"] != difficulty:
                return False
            if source and question["source"]["type"] != source:
                return False
            if ((progress == 'new' and question['id'] in attempted)
                    or (progress == 'attempted' and question['id'] not in attempted)
                    or (progress == 'wrong' and question['id'] not in wrong)
                    or (progress == 'favorite' and question['id'] not in favorites)):
                return False
            if knowledge:
                node_ids = [question['primary_node_id'], *question.get('related_node_ids', [])]
                return any(identifier in matching_nodes or knowledge in str(identifier).casefold()
                           for identifier in node_ids)
            return True

        wanted_skip = self.page_index * self.PAGE_SIZE
        selected = self.repo.search('question', self.search.text(), self.module(), drafts=self.drafts(),
                                    limit=self.PAGE_SIZE + 1, offset=wanted_skip,
                                    matches=matches if difficulty or source or progress or knowledge or
                                    getattr(self, 'exercise_context', None) is not None else None)
        if not selected and self.page_index:
            self.page_index = 0
            self.reload()
            return
        has_next = len(selected) > self.PAGE_SIZE
        for question in selected[:self.PAGE_SIZE]:
            label = question["id"]
            if question["status"] != "published":
                label = "待审核 · " + label
            item = QListWidgetItem(label, self.questions)
            item.setToolTip(label)
            item.setData(ROLE, question["id"])
            if self.question and question["id"] == self.question["id"]:
                self.questions.setCurrentItem(item)
        # No auto-select on reload (step 4 exposure).
        self.previous_page.setEnabled(self.page_index > 0)
        self.next_page.setEnabled(has_next)
        self.page_label.setText(f'第 {self.page_index + 1} 页')

    def open_question(self, item, *, retry=False, drill=None, recognition=None):
        if not item or not self.save():
            return
        question = self.repo.get("question", item.data(ROLE), drafts=self.drafts())
        if not question:
            return
        guard = getattr(self, 'can_practice', None)
        if guard and not guard(question['id']):
            self.status.setText("这道题属于尚未交卷的模考。")
            return
        if self.question and self.question["id"] != question["id"] and not self.detach_editor():
            return
        from .learning.exercises import question_materials
        group, materials_by_id = question_materials(self.repo, question, drafts=self.drafts())
        materials = list(materials_by_id.values())
        if (question.get("group_id") and not group) or any(material is None for material in materials):
            self.status.setText("材料不可用，请检查资料状态。")
            return
        try:
            attempt = self.training.start(question, retry=retry, materials=materials, drill=drill,
                                          recognition=recognition)
            state = self.training.resume(attempt)
            favorite = question['id'] in self.training.favorite_question_ids()
            previous_revision = state["question"].get("revision", 1)
            current_revision = question.get("revision", 1)
            if drill is None and recognition is None and not retry and previous_revision != current_revision:
                prompt = (f"已有作答使用题目版本 {previous_revision}，当前题库为版本 {current_revision}。\n"
                          "选择“是”按当前版本新开练习；选择“否”继续查看原作答快照。")
                if QMessageBox.question(self, "题目已更新", prompt) == QMessageBox.StandardButton.Yes:
                    attempt = self.training.start(question, retry=True, materials=materials)
                    state = self.training.resume(attempt)
        except Exception as exc:
            self.status.setText(f"作答记录无法打开：{exc}")
            return
        self.attempt = attempt
        self.return_recognition.setVisible(recognition is not None)
        self.question = state["question"]
        self.elapsed = state["elapsed_ms"]
        self.started = 0 if state["submitted"] else monotonic()
        self.paused = False
        self.pause_button.setText("暂停计时")
        self.pause_button.setEnabled(not state["submitted"])
        self.submit_button.setEnabled(not state["submitted"])
        self.favorite.blockSignals(True)
        self.favorite.setChecked(favorite)
        self.favorite.blockSignals(False)
        self.favorite.setEnabled(True)
        self.page = 1
        self.preview_revision = None
        self.page_select.blockSignals(True)
        self.page_select.setValue(1)
        self.page_select.blockSignals(False)
        self.status.clear()
        self.question_markdown = "\n\n".join([
            f"**{question['id']}**",
            *[material["title"] + "\n\n" + material["body_markdown"] for material in self.question.get("materials", [])],
            self.question["stem"],
        ])
        assets = dict.fromkeys(self.question["assets"] + [
            aid for material in self.question.get("materials", []) for aid in material["assets"]])
        self.question_images = {'xc-asset:' + aid: self.image(aid) for aid in assets}
        self.stem.markdown(self.question_markdown, images=self.question_images)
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
            field.setProperty("variant", "calculation")
            field.editingFinished.connect(self.save)
            field.textEdited.connect(lambda _: self.answer_save_timer.start(500))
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
                field.setProperty("variant", "option")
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
        return True

    def move_question(self, step):
        row = self.questions.currentRow()
        if row < 0:
            return
        index = row + step
        previous_page = self.page_index
        if not 0 <= index < self.questions.count():
            self.change_list_page(step)
            if self.page_index != previous_page + step:
                return
            index = 0 if step > 0 else self.questions.count() - 1
        item = self.questions.item(index)
        self.open_question(item)
        if item and self.question and self.question["id"] == item.data(ROLE):
            self.questions.setCurrentRow(index)
        elif self.page_index != previous_page:
            self.page_index = previous_page
            self.reload()
            self.questions.setCurrentRow(row)

    def retry_current(self):
        if not self.question:
            return
        item = QListWidgetItem()
        item.setData(ROLE, self.question['id'])
        self.open_question(item, retry=True)

    def favorite_changed(self, checked):
        if not self.question:
            return
        try:
            self.training.set_question_favorite(self.question['id'], checked)
            if self.progress_filter.currentData() == 'favorite':
                self.reload()
        except (OSError, ValueError, sqlite3.Error) as error:
            self.favorite.blockSignals(True)
            self.favorite.setChecked(not checked)
            self.favorite.blockSignals(False)
            self.status.setText(f'收藏保存失败：{error}')

    def elapsed_ms(self):
        return self.elapsed + (int((monotonic() - self.started) * 1000) if self.started else 0)

    def update_clock(self):
        elapsed = self.elapsed_ms() // 1000
        self.clock.setText(f"{'已暂停 · ' if self.paused else ''}{elapsed // 60:02}:{elapsed % 60:02}")

    def toggle_pause(self):
        if not self.attempt:
            return
        if self.paused:
            self.started = monotonic()
            self.paused = False
            self.pause_button.setText("暂停计时")
            self.submit_button.setEnabled(True)
            for field in self.inputs:
                field.setEnabled(True)
        elif self.started and self.save():
            self.elapsed = self.elapsed_ms()
            self.started = 0
            self.paused = True
            self.pause_button.setText("继续计时")
            self.submit_button.setEnabled(False)
            for field in self.inputs:
                field.setEnabled(False)
        self.update_clock()

    def save(self, *_):
        self.answer_save_timer.stop()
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
        if self._check_exam_lock() or not self.attempt or not self.started or not self.save():
            return
        try:
            result = self.training.submit(self.attempt)
        except (ValueError, OSError, sqlite3.Error) as exc:
            self.status.setText(str(exc))
            return
        self.elapsed = self.elapsed_ms()
        self.started = 0
        self.show_result(result)
        self.submitted.emit(self.question['id'], bool(result['correct']))

    def show_result(self, result):
        self.pause_button.setEnabled(False)
        self.submit_button.setEnabled(False)
        for field in self.inputs:
            field.setEnabled(False)
        answer = result["grading"]["answers"] if result["grading"] else result["answers"]
        outcome = "回答正确" if result["correct"] else "回答错误"
        content = "\n\n".join(solution["content"] for solution in result["solutions"])
        self.stem.markdown(self.question_markdown + f"\n\n**{outcome} · 参考答案 {'、'.join(answer)}**\n\n{content}",
                           images=self.question_images)

    def image(self, asset_id):
        path = self.repo.asset_path(asset_id)
        image = read_raster(path) if path else None
        return image if image is not None else QImage()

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
        if self.docked_editor and self.editor_stack.currentWidget() is self.editor_host:
            text = "在右侧编辑草稿，使用 Xournal++ 的保存按钮或 Ctrl+S。"
        self.draft_status.setText(text)

    def reset_draft(self):
        if self.docked_editor:
            self.draft_status.setText("请先保存草稿并关闭 Xournal++，再重置。")
            return
        if self.question and QMessageBox.question(self, "重置草稿", "请先在 Xournal++ 中保存并关闭该草稿。未保存的编辑无法备份。确认已关闭并备份重置？") == QMessageBox.StandardButton.Yes:
            self.run_draft(self.scratch.reset)

    def restore_draft(self):
        if not self.question or self.draft_job:
            return
        if self.docked_editor:
            self.draft_status.setText("请先保存草稿并关闭 Xournal++，再恢复备份。")
            return
        names = [item.name for item in self.scratch.backups(self.question["id"])]
        if not names:
            self.draft_status.setText("没有可恢复的草稿备份。")
            return
        selected, accepted = QInputDialog.getItem(self, "恢复备份", "请选择备份，当前草稿将先备份。", names, editable=False)
        if accepted and QMessageBox.question(self, "恢复草稿", "请先在 Xournal++ 中保存并关闭该草稿。未保存的编辑无法备份。确认已关闭并恢复所选备份？") == QMessageBox.StandardButton.Yes:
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
        if self.docked_editor and not self.native_windows.is_window(self.docked_editor["hwnd"]):
            self.detach_editor()
            self.draft_status.setText("Xournal++ 已关闭；已保存内容仍可刷新预览。")
        state = self.scratch.state(self.question["id"], self.page)
        revision = self.question["id"], self.page, state["source_hash"] or state["updated_at"]
        if state["stale"] and revision != self.preview_revision:
            self.preview_revision = revision
            self.render_page()

    def open_editor(self, alongside):
        if not self.question or self.draft_job:
            return
        if (getattr(self, "docked_editor", None) or getattr(self, "pending_dock", None)) and not self.detach_editor():
            return
        qid = self.question["id"]

        def opened(process):
            self.editors[qid] = process
            if not self.question or self.question["id"] != qid:
                return
            if alongside:
                self.arrange_editor(qid, process)
            else:
                self.draft_status.setText("已请求打开 Xournal++；保存后客户端会刷新预览。")

        process = self.editors.get(qid)
        if process and process.poll() is None:
            opened(process)
        else:
            recovery = xournal_recovery_file() if sys.platform == 'win32' else None
            if recovery:
                QMessageBox.information(self, "Xournal++ 恢复文件",
                                        "检测到 Xournal++ 紧急恢复文件。启动后请根据提示决定是否恢复；"
                                        f"客户端不会删除该文件。\n{recovery}")
            self.run_draft(self.scratch.launch_editor, opened)

    def dock_editor(self):
        if sys.platform != "win32" or not self.question or self.draft_job:
            return
        if self.docked_editor:
            if self.editor_stack.currentWidget() is not self.editor_host:
                self.toggle_dock_view()
            return
        if self.pending_dock:
            return
        qid = self.question["id"]

        def opened(process):
            self.editors[qid] = process
            self.attach_editor(qid, process)

        process = self.editors.get(qid)
        if process and process.poll() is None:
            opened(process)
        else:
            recovery = xournal_recovery_file()
            if recovery:
                QMessageBox.information(self, "Xournal++ 恢复文件",
                                        "检测到紧急恢复文件，请先在 Xournal++ 中处理后再停靠。\n" + str(recovery))
                return
            self.run_draft(self.scratch.launch_editor, opened)

    def attach_editor(self, qid, process):
        from .windows import NativeWindows

        native = self.native_windows or NativeWindows()
        self.native_windows = native
        deadline = monotonic() + 12
        request = object()
        self.pending_dock = request
        seen_window, seen_at = None, 0
        self.draft_status.setText("正在等待 Xournal++ 打开草稿…")

        def wait_for_window():
            nonlocal seen_window, seen_at
            if self.pending_dock is not request:
                return
            if not self.isVisible() or not self.question or self.question["id"] != qid:
                self.pending_dock = None
                return
            now = monotonic()
            hwnd = native.editor_window(process.pid, self.scratch.path(qid).name)
            if hwnd != seen_window:
                seen_window, seen_at = hwnd, now
            # GTK completes window placement after the document first becomes visible.
            if hwnd and now - seen_at >= 1.2:
                self.pending_dock = None
                try:
                    self.editor_stack.setCurrentWidget(self.editor_host)
                    native.dock(int(hwnd), int(self.editor_host.winId()))
                except (OSError, ValueError) as error:
                    if int(hwnd) in native.docked:
                        self.docked_editor = {"question_id": qid, "hwnd": int(hwnd)}
                    else:
                        self.editor_stack.setCurrentIndex(0)
                    self.draft_status.setText(f"Xournal++ 已打开，无法停靠：{error}")
                else:
                    self.docked_editor = {"question_id": qid, "hwnd": int(hwnd)}
                    self.dock_timer.start()
                    self.preview_toggle.setVisible(True)
                    self.preview_toggle.setText("显示已保存预览")
                    self.draft_status.setText("在右侧编辑草稿，使用 Xournal++ 的保存按钮或 Ctrl+S。")
            elif now < deadline and process.poll() is None:
                QTimer.singleShot(150, wait_for_window)
            else:
                self.pending_dock = None
                self.draft_status.setText("没有找到该题对应的 Xournal++ 窗口，编辑器保持独立打开。")

        wait_for_window()

    def resize_docked_editor(self):
        if not self.docked_editor or not self.native_windows:
            return
        try:
            self.native_windows.resize_docked(self.docked_editor["hwnd"], int(self.editor_host.winId()))
        except OSError as error:
            self.draft_status.setText(f"停靠的 Xournal++ 尺寸更新失败：{error}")

    def keep_docked_aligned(self):
        if not self.docked_editor:
            self.dock_timer.stop()
            return
        hwnd = self.docked_editor["hwnd"]
        if not self.native_windows.is_window(hwnd):
            self.detach_editor()
            return
        try:
            self.native_windows.keep_docked_aligned(hwnd, int(self.editor_host.winId()))
        except OSError as error:
            self.dock_timer.stop()
            self.draft_status.setText(f"无法保持停靠：{error}")

    def toggle_dock_view(self):
        if not self.docked_editor:
            return
        if self.editor_stack.currentWidget() is self.editor_host:
            self.editor_stack.setCurrentIndex(0)
            self.preview_toggle.setText("返回 Xournal++")
            self.show_preview()
        else:
            self.editor_stack.setCurrentWidget(self.editor_host)
            self.preview_toggle.setText("显示已保存预览")
            self.resize_docked_editor()
            self.draft_status.setText("在右侧编辑草稿，使用 Xournal++ 的保存按钮或 Ctrl+S。")

    def detach_editor(self):
        self.pending_dock = None
        if not self.docked_editor:
            return True
        hwnd = self.docked_editor["hwnd"]
        try:
            self.native_windows.detach(hwnd)
        except OSError as error:
            self.draft_status.setText(f"Xournal++ 窗口恢复失败：{error}")
            return False
        self.docked_editor = None
        self.dock_timer.stop()
        self.editor_stack.setCurrentIndex(0)
        self.preview_toggle.setVisible(False)
        return True

    def closeEvent(self, event):
        if not self.detach_editor():
            event.ignore()
            return
        super().closeEvent(event)

    def choose_xournal(self):
        if self.xournal_config_job or self.draft_job:
            self.draft_status.setText("请等待正在进行的草稿任务结束，再设置 Xournal++。")
            return
        filename, _ = QFileDialog.getOpenFileName(self, "选择 Xournal++ 程序", "", "可执行程序 (*.exe);;所有文件 (*)")
        if not filename:
            return
        self.xournal_config_job = DraftJob("", lambda _: inspect_xournalpp(filename))
        self.xournal_config_job.signals.complete.connect(self.xournal_checked)
        self.draft_status.setText("正在检查 Xournal++ 版本…")
        QThreadPool.globalInstance().start(self.xournal_config_job)

    def xournal_checked(self, _question_id, error, result):
        self.xournal_config_job = None
        if error:
            self.draft_status.setText(error)
            QMessageBox.warning(self, "Xournal++ 设置失败", error)
            return
        path, version = result
        self.scratch.exe = Path(path)
        self.xournal_config_missing = False
        if self.settings:
            self.settings.setValue("xournal/executable", path)
        self.xournal_configured.emit(path)
        self.draft_status.setText(f"Xournal++ 已设置：{version}")
        QMessageBox.information(self, "Xournal++ 已设置", f"{version}\n{path}")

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
        if not self.question or self.draft_job or self.xournal_config_job:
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
            if not error and on_success:
                on_success(result)
            return
        if error:
            self.draft_status.setText(error)
        else:
            self.show_preview()
            if on_success:
                on_success(result)
