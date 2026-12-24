"""Native Qt flow for practising one verified strategy across its questions."""
import sqlite3
from time import monotonic

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QPushButton, QRadioButton, QSizePolicy, QVBoxLayout, QWidget)

from .learning.method_comparison import comparison_markdown
from .learning.timing import StageTimer
from .recognition_panel import timing_text
from .rich_text import RichText, read_raster

NO_STRATEGY = "不套用套路（按常规解法）"
ROLE_TITLES = {"standard": "常规解", "shortcut": "速解", "alternative": "其他可行解"}
SOURCE_TITLES = {"strategy_condition": "识别条件", "strategy_exclusion": "禁用条件", "strategy_step": "操作步骤"}
ERRORS = (OSError, sqlite3.Error, ValueError, KeyError)


class MethodPanel(QWidget):
    def __init__(self, service, module, drafts, open_knowledge, selection_service=None):
        super().__init__()
        self.service = service
        self.module = module
        self.drafts = drafts
        self.open_knowledge = open_knowledge
        self.selection = selection_service
        self.session_id = None
        self.session_stage = None
        self.short_id = None
        self.first_step_options = []
        self.context = None
        self.view = None
        self.attempt = None
        self.hints = []
        self.inputs = []
        self.choices = None
        self.missing_images = False
        self.started = 0
        self.picker_locked = False
        self.unseen_session = False
        self.empty_kind = None
        self.teach_timer = None  # P0-05 split for same-method practice
        self.paused = False

        self.status = QLabel("选择一条套路，开始同法练习。")
        self.status.setObjectName("PageLead")
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.strategy_choice = QComboBox()
        self.strategy_choice.setAccessibleName("练习套路")
        self.strategy_choice.setMaximumWidth(460)
        self.start_button = QPushButton("开始练习")
        self.start_button.setProperty("variant", "subtle")
        self.start_button.clicked.connect(self.start_practice)
        picker = QHBoxLayout()
        picker.setSpacing(8)
        # C5: teaching practice and independent assessment are labelled
        # groups, not one undifferentiated row of buttons.
        teach_label = QLabel("教学练习")
        teach_label.setObjectName("SectionTitle")
        picker.addWidget(teach_label)
        picker.addWidget(self.strategy_choice, 1)
        picker.addWidget(self.start_button)
        self.selection_button = QPushButton("独立选法")
        self.selection_button.setProperty("variant", "primary")
        self.selection_button.setToolTip("辨型 → 选第一步 → 作答，推荐在选法后才揭示")
        self.selection_button.clicked.connect(self.start_selection)
        self.selection_button.setVisible(selection_service is not None)
        assess_label = QLabel("独立测评")
        assess_label.setObjectName("SectionTitle")
        assess_label.setVisible(selection_service is not None)
        picker.addWidget(assess_label)
        picker.addWidget(self.selection_button)
        self.unseen_button = QPushButton("未见复测")
        self.unseen_button.setProperty("variant", "subtle")
        self.unseen_button.setToolTip("只抽从未呈现过的题族；无合格题时不回退普通练习")
        self.unseen_button.clicked.connect(lambda: self.start_selection(unseen_only=True))
        self.unseen_button.setVisible(selection_service is not None)
        picker.addWidget(self.unseen_button)
        self.short_choice = QComboBox()
        self.short_choice.setAccessibleName("短练类型")
        for label, kind in (("只辨型", "recognition"), ("只核条件", "conditions"),
                            ("只选第一步", "first_step"), ("只拒绝误用", "reject_misuse")):
            self.short_choice.addItem(label, kind)
        self.short_button = QPushButton("短练")
        self.short_button.setToolTip("只练一步判断，不建作答/错题/整题分")
        self.short_button.clicked.connect(self.start_short)
        self.short_button.setVisible(selection_service is not None)
        self.short_choice.setVisible(selection_service is not None)
        # Teaching group order: strategy, start, short practice, then the
        # independent-assessment group.
        picker.insertWidget(picker.indexOf(assess_label), self.short_choice)
        picker.insertWidget(picker.indexOf(assess_label), self.short_button)
        # Directed family/role pool shared by 同法练习 / 独立选法 / 短练
        # (e.g. 承上启下 training 5, counterexample 7). Reserved
        # questions are excluded by the services in every pool here;
        # only 未见复测 may present them, and it ignores this picker.
        self.pool_choice = QComboBox()
        self.pool_choice.setAccessibleName("练习题池")
        self.pool_choice.addItem("题池：全部（保留题不入池）", None)
        self.pool_choice.setToolTip(
            "定向题池只出所选题族角色的题且不重复；保留题永不入池，"
            "只走未见复测。")
        self.pool_choice.currentIndexChanged.connect(
            lambda _i: self.load_strategies())
        picker.insertWidget(picker.indexOf(assess_label), self.pool_choice)
        self.finish_short_button = QPushButton("只选第一步，结束")
        self.finish_short_button.setProperty("variant", "subtle")
        self.finish_short_button.clicked.connect(self.finish_selection_only)
        self.finish_short_button.hide()
        picker.addWidget(self.finish_short_button)
        self.no_feedback_button = QPushButton("不看反馈，直接作答")
        self.no_feedback_button.setProperty("variant", "primary")
        self.no_feedback_button.setToolTip("全程无提示：选法反馈延迟到复盘，作答记为独立")
        self.no_feedback_button.clicked.connect(self.begin_solving_without_feedback)
        self.no_feedback_button.hide()
        picker.addWidget(self.no_feedback_button)
        picker.addStretch()

        self.face = RichText()
        self.face.hide()
        self.solution_choice = QComboBox()
        self.solution_choice.setAccessibleName("所用解法")
        self.begin_button = QPushButton("开始作答")
        self.begin_button.clicked.connect(lambda: self.begin())
        self.selection_row = QWidget()
        selection = QHBoxLayout(self.selection_row)
        selection.setContentsMargins(0, 0, 0, 0)
        selection.addWidget(QLabel("我用的解法："))
        selection.addWidget(self.solution_choice, 1)
        self.rationale = QLineEdit()
        self.rationale.setPlaceholderText("依据（可选）")
        self.rationale.setAccessibleName("判断依据")
        selection.addWidget(self.rationale, 1)
        selection.addWidget(self.begin_button)
        self.selection_row.hide()

        self.answer_box = QWidget()
        self.answer_layout = QVBoxLayout(self.answer_box)
        self.answer_layout.setContentsMargins(0, 0, 0, 0)
        self.answer_box.hide()
        self.hint_view = QLabel()
        self.hint_view.setWordWrap(True)
        self.hint_view.setTextFormat(Qt.TextFormat.PlainText)
        self.hint_view.hide()
        self.hint_button = QPushButton("再给一级提示")
        self.hint_button.clicked.connect(self.reveal_hint)
        self.submit_button = QPushButton("提交答案")
        self.submit_button.setProperty("variant", "primary")
        self.submit_button.clicked.connect(self.submit)
        self.answer_row = QWidget()
        actions = QHBoxLayout(self.answer_row)
        actions.setContentsMargins(0, 0, 0, 0)
        actions.addWidget(self.hint_button)
        actions.addWidget(self.submit_button)
        actions.addStretch()
        self.answer_row.hide()

        self.result_view = RichText()
        self.result_view.hide()
        self.extra = QLabel()
        self.extra.setWordWrap(True)
        self.extra.setTextFormat(Qt.TextFormat.PlainText)
        self.extra.hide()
        self.back_button = QPushButton("回学主知识点")
        self.back_button.clicked.connect(self.back_to_study)
        self.back_button.hide()
        self.next_button = QPushButton("下一题")
        self.next_button.clicked.connect(self.next_question)
        self.next_button.hide()
        self.pause_button = QPushButton("暂停")
        self.pause_button.clicked.connect(self.toggle_pause)
        self.pause_button.hide()
        self.timer_label = QLabel("")
        self.timer_label.setObjectName("Clock")
        self.clock = QTimer(self)
        self.clock.timeout.connect(self.tick)
        footer = QHBoxLayout()
        footer.addWidget(self.pause_button)
        footer.addWidget(self.timer_label)
        footer.addWidget(self.next_button)
        footer.addWidget(self.back_button)
        footer.addStretch()

        card = QFrame()
        card.setObjectName("Card")
        self.card = card
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(26, 22, 26, 22)
        card_layout.setSpacing(14)
        heading = QLabel("选法与迁移")
        heading.setObjectName("PageTitle")
        card_layout.addWidget(heading)
        self.stage_banner = QLabel()
        self.stage_banner.setObjectName("ActionDetail")
        self.stage_banner.setWordWrap(True)
        banner = QFrame(); banner.setObjectName("Note")
        banner_layout = QVBoxLayout(banner)
        banner_layout.setContentsMargins(14, 9, 14, 9)
        banner_layout.addWidget(self.stage_banner)
        card_layout.addWidget(banner)
        card_layout.addWidget(self.status)
        card_layout.addLayout(picker)
        card_layout.addWidget(self.face, 1)
        card_layout.addWidget(self.selection_row)
        card_layout.addWidget(self.answer_box)
        card_layout.addWidget(self.hint_view)
        card_layout.addWidget(self.answer_row)
        card_layout.addWidget(self.result_view, 1)
        card_layout.addWidget(self.extra)
        card_layout.addLayout(footer)
        card_layout.addStretch(0)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 0)
        layout.addWidget(card, 1)
        layout.addStretch(0)
        self.set_stage("教学练习可看提示与解析；独立测评在提交前隐藏推荐，反馈可延迟到复盘。")

    # ---------- state ----------

    def set_stage(self, text):
        self.stage_banner.setText(text)

    # ---------- P0-05 pause / unavailable wiring ----------

    def _timing_id(self):
        return self.session_id or self.short_id

    def _timing_snapshot(self):
        if self.teach_timer is not None:
            return self.teach_timer.snapshot()
        timing_id = self._timing_id()
        if timing_id and self.selection is not None:
            return self.selection.stage_timing(timing_id)
        return None

    def tick(self):
        timing = self._timing_snapshot()
        if not timing or timing.get("timing_status") != "measured":
            self.timer_label.setText("")
            return
        label = f"有效 {timing['active_ms'] / 1000:.0f}s"
        if timing["paused_ms"]:
            label += f" · 暂停 {timing['paused_ms'] / 1000:.0f}s"
        if timing["unavailable_ms"]:
            label += f" · 不可操作 {timing['unavailable_ms'] / 1000:.0f}s"
        self.timer_label.setText(label)

    def _set_operable(self, enabled):
        for widget in (self.selection_row, self.answer_box, self.answer_row,
                       self.finish_short_button, self.no_feedback_button,
                       self.next_button):
            widget.setEnabled(enabled)

    def toggle_pause(self):
        timing_id = self._timing_id()
        if self.teach_timer is None and not timing_id:
            return
        self.paused = not self.paused
        if self.teach_timer is not None:
            self.teach_timer.pause() if self.paused else self.teach_timer.resume()
        elif self.selection is not None:
            (self.selection.pause_timing if self.paused
             else self.selection.resume_timing)(timing_id)
        self.pause_button.setText("继续" if self.paused else "暂停")
        self._set_operable(not self.paused)
        if self.paused:
            self._stage_before_pause = self.stage_banner.text()
            self.set_stage("已暂停：有效计时停止，暂停时长单独记录、不计入有效用时。点「继续」恢复。")
        else:
            self.set_stage(getattr(self, "_stage_before_pause", self.stage_banner.text()))
        self.tick()

    def _mark_unavailable(self):
        if self.teach_timer is not None:
            self.teach_timer.mark_unavailable()
        timing_id = self._timing_id()
        if timing_id and self.selection is not None:
            self.selection.mark_unavailable(timing_id)

    def _mark_available(self):
        if self.teach_timer is not None:
            self.teach_timer.mark_available()
        timing_id = self._timing_id()
        if timing_id and self.selection is not None:
            self.selection.mark_available(timing_id)

    def assess_name(self):
        return "未见复测" if self.unseen_session else "独立测评"

    def show_empty(self, kind):
        # Empty pool is a state, not an error: say what the pool requires,
        # that nothing was substituted, and what can be done instead.
        # The service returns no reason code, so causes are listed as
        # possibilities, never asserted.
        self.show_idle("")
        self.empty_kind = kind
        drafts_hint = ("" if self.drafts() else
                       "当前未开启「查看待审核内容」，已标注样例不在池内。")
        family, role = self.selected_pool()
        if kind != "unseen" and family is not None:
            drafts_hint += (f"当前定向题池 {family} · {role} 已做完或无可用题，"
                            "未用池外题或保留题充数；可换题池或重启客户端重练。")
        if kind == "unseen":
            self.set_stage("未见复测 · 空池：没有从未呈现过的合格题族，未用已见题充数。")
            self.status.setText(
                "本模块暂无未见合格题。合格需同时满足：已审核标签、可判分、"
                "有已核策略关系，且题族从未呈现过。" + drafts_hint +
                "可换模块，或先做教学练习/短练；补齐新题族后这里会自动有题。")
        elif kind == "selection":
            self.set_stage("独立测评 · 空池：没有可独立选法的题，未降级为教学练习。")
            self.status.setText(
                "本模块暂无可独立选法的题（需已审核标签、可判分与已核策略关系）。"
                + drafts_hint + "可换模块，或先做教学练习/环节短练。")
        elif kind == "short":
            self.set_stage("教学练习 · 短练空池：该环节暂无合格题。")
            self.status.setText(
                "本模块暂无可做该短练的题（需已审核标签与策略关系）。"
                + drafts_hint + "可换一种短练、换模块，或先学模型。")
        elif kind == "practice":
            self.set_stage("教学练习 · 空池：这条套路暂时没有可练的题目。")
            self.status.setText(
                "这条套路暂时没有可练的题目，未用其他套路的题替代。"
                + drafts_hint + "可换一条套路或换模块。")

    def set_picker_enabled(self, enabled):
        # Entry controls lock during an active question/session so a stray
        # click cannot discard independent-assessment state.
        self.picker_locked = not enabled
        for widget in (self.strategy_choice, self.start_button,
                       self.selection_button, self.unseen_button,
                       self.short_choice, self.short_button,
                       self.pool_choice):
            widget.setEnabled(enabled)
        if enabled and not self.strategy_choice.count():
            self.start_button.setEnabled(False)

    def showEvent(self, event):
        super().showEvent(event)
        self._mark_available()
        self.reload()

    def hideEvent(self, event):
        # Page away = face not operable: unavailable bucket, not paused.
        self._mark_unavailable()
        super().hideEvent(event)

    def reload(self):
        context = (self.module(), self.drafts())
        changed = context != self.context
        self.context = context
        if changed:
            self.service.discard()
            self.show_idle("选择一条套路，开始同法练习。")
        try:
            if self.service.pending_is_locked():
                self.service.discard()
                self.show_idle("原题属于尚未交卷的模考，请重新选题。")
                return
            # Step 5: a cached selection review / short result is also
            # cleared when its question enters an unsubmitted exam.
            if self.selection is not None and (
                    (self.session_id is not None
                     and self.selection.session_is_locked(self.session_id))
                    or (self.short_id is not None
                        and self.selection.short_is_locked(self.short_id))):
                self.show_idle("原题属于尚未交卷的模考，请重新选题。")
                return
            self.refresh_pools()
            self.load_strategies()
            if changed and self.attempt is None:
                resumed = self.service.unfinished(drafts=self.drafts())
                if resumed:
                    self.show_question(resumed)
                    self.begin(resumed["attempt_id"], resumed["selection"], resumed["hints"])
        except ERRORS as error:
            self.show_idle(f"暂时无法读取同法练习：{error}")

    def selected_pool(self):
        data = self.pool_choice.currentData()
        return data if isinstance(data, tuple) else (None, None)

    def refresh_pools(self):
        current = self.pool_choice.currentData()
        options = []
        pool_options = getattr(self.selection, "pool_options", None)
        if pool_options is not None:
            try:
                options = list(pool_options(self.module(), drafts=self.drafts()))
            except ERRORS:
                options = []
        self.pool_choice.blockSignals(True)
        self.pool_choice.clear()
        self.pool_choice.addItem("题池：全部（保留题不入池）", None)
        for family, role, count in options:
            self.pool_choice.addItem(f"题池：{family} · {role}（{count}题）",
                                     (family, role))
        index = self.pool_choice.findData(current)
        self.pool_choice.setCurrentIndex(index if index >= 0 else 0)
        self.pool_choice.blockSignals(False)

    def load_strategies(self):
        current = self.strategy_choice.currentData()
        self.strategy_choice.clear()
        family, role = self.selected_pool()
        for item in self.service.strategies(self.module(), drafts=self.drafts(),
                                            family=family, role=role):
            label = f"{item['title']}（{item['question_count']} 题）"
            self.strategy_choice.addItem(label, item["id"])
        if self.strategy_choice.count():
            index = self.strategy_choice.findData(current)
            self.strategy_choice.setCurrentIndex(index if index >= 0 else 0)
            self.start_button.setEnabled(not self.picker_locked)
            return
        self.strategy_choice.setPlaceholderText("本模块暂无套路")
        self.start_button.setEnabled(False)
        if self.empty_kind:
            return
        message = "本模块还没有经过验证的套路练习。"
        if not self.drafts():
            message += "可开启「查看待审核内容」，体验已标注的原创样例。"
        self.status.setText(message)

    def show_idle(self, message):
        self.card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        self.session_id = None
        self.session_stage = None
        self.short_id = None
        self.first_step_options = []
        self.finish_short_button.hide()
        self.no_feedback_button.hide()
        self.begin_button.setText("开始作答")
        self.view = None
        self.attempt = None
        self.hints = []
        self.missing_images = False
        # Step 5: clear every cached trace of the previous question --
        # review text, hints, feedback, rationale and choices must not
        # linger hidden and resurface on the next question or after an
        # exam lock / context switch.
        self.feedback_shown = False
        self.pending_feedback = ""
        self.unseen_session = False
        self.started = 0
        self.inputs = []
        if self.choices is not None:
            self.choices.deleteLater()
            self.choices = None
        while self.answer_layout.count():
            item = self.answer_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.solution_choice.clear()
        self.rationale.clear()
        self.rationale.setPlaceholderText("依据（可选）")
        self.face.setPlainText("")
        self.face.hide()
        self.selection_row.hide()
        self.answer_box.hide()
        self.answer_row.hide()
        self.hint_view.setText("")
        self.hint_view.hide()
        self.result_view.setPlainText("")
        self.result_view.hide()
        self.extra.setText("")
        self.extra.hide()
        self.back_button.hide()
        self.next_button.hide()
        self.teach_timer = None
        self.paused = False
        self.pause_button.setText("暂停")
        self.pause_button.hide()
        self.clock.stop()
        self.timer_label.setText("")
        self._set_operable(True)
        self.set_picker_enabled(True)
        self.empty_kind = None
        self.set_stage("教学练习可看提示与解析；独立测评在提交前隐藏推荐，反馈可延迟到复盘。")
        self.status.setText(message)

    # ---------- question ----------

    def start_practice(self):
        strategy_id = self.strategy_choice.currentData()
        if not strategy_id:
            return
        self.show_idle("正在准备题目…")
        try:
            family, role = self.selected_pool()
            view = self.service.next_question(strategy_id, drafts=self.drafts(),
                                              family=family, role=role)
        except ERRORS as error:
            self.show_idle(f"暂时无法读取同法练习题：{error}")
            return
        if view is None:
            self.show_empty("practice")
            return
        self.show_question(view)

    def render_face(self, body, assets):
        """P0-08: every path loads material/option images the same way;
        missing required images block formal judging."""
        images = {}
        for identifier in assets or []:
            try:
                path = self.service.repo.asset_path(identifier)
                images[f"xc-asset:{identifier}"] = read_raster(path) if path else None
            except (OSError, ValueError, RuntimeError):
                images[f"xc-asset:{identifier}"] = None
        self.missing_images = any(image is None or image.isNull() for image in images.values())
        self.face.markdown(body, images=images)
        self.card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.face.show()
        return self.missing_images

    def show_question(self, view):
        self.view = view
        self.attempt = None
        self.hints = []
        self.render_face(view["body"], view["assets"])
        message = "先选择你打算用的解法，再开始作答。"
        if view["draft"]:
            message += " 当前为待审核资料预览。"
        if self.missing_images:
            message += " 部分附图不可用，请换一题。"
        self.status.setText(message)
        self.solution_choice.clear()
        for item in view["solutions"]:
            self.solution_choice.addItem(item["title"], item["strategy_id"])
        self.solution_choice.addItem(NO_STRATEGY, None)
        self.solution_choice.setCurrentIndex(-1)
        self.selection_row.show()
        self.begin_button.setEnabled(not self.missing_images)
        self.set_picker_enabled(False)
        self.set_stage("教学练习 · 同法练习：先选解法再作答，提示会记录，解析在提交后。"
                       + ("附图缺失，本题已阻止开始作答。" if self.missing_images else ""))
        self.next_button.setText("换一题")
        self.next_button.show()

    def next_question(self):
        self.start_practice()

    # ---------- answering ----------

    def begin(self, attempt_id=None, selection=None, hints=()):
        if self.short_id is not None:
            self.submit_short()
            return
        if self.session_id is not None and self.session_stage == "selection_feedback":
            if not getattr(self, "feedback_shown", False):
                self.feedback_shown = True
                self.no_feedback_button.hide()
                self.begin_button.setText("开始作答（已看反馈）")
                self.status.setText(getattr(self, "pending_feedback", ""))
                return
            self.begin_solving_after_feedback()
            return
        if self.session_id is not None and self.session_stage == "solving":
            self.change_method()
            return
        if self.session_id is not None:
            self.advance_selection()
            return
        if self.view is None:
            return
        if attempt_id is None:
            if self.solution_choice.currentIndex() < 0:
                self.status.setText("请先选择你用的解法；不用套路也请选最后一项。")
                return
            try:
                attempt_id = self.service.begin(self.solution_choice.currentData(), drafts=self.drafts())
            except ERRORS as error:
                self.status.setText(f"无法开始作答：{error}")
                return
        self.attempt = attempt_id
        self.hints = list(hints)
        self.started = monotonic()
        self.teach_timer = StageTimer()
        self.pause_button.show()
        self.clock.start(500)
        self.selection_row.hide()
        self.build_answers()
        self.render_hints()
        self.answer_row.show()
        self.next_button.hide()
        self.set_stage("教学练习 · 作答中：看提示会记为提示后作答。")
        self.status.setText("作答中。提示会记录在这次练习里。")

    def build_answers(self):
        while self.answer_layout.count():
            item = self.answer_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()
        self.inputs = []
        if self.choices:
            self.choices.deleteLater()
        self.choices = QButtonGroup(self)
        question = self.view["question"]
        if question["question_type"] == "calculation":
            field = QLineEdit()
            field.setPlaceholderText("填写计算结果")
            field.setAccessibleName("作答内容")
            field.setProperty("variant", "calculation")
            self.answer_layout.addWidget(field)
            self.inputs.append(field)
        else:
            multiple = question["question_type"] == "multiple_choice"
            self.choices.setExclusive(not multiple)
            for option in question["options"]:
                widget = QCheckBox if multiple else QRadioButton
                text = option.get("text") or option.get("alt") or option.get("latex", "")
                field = widget(f"{option['key']}  {text}")
                field.setProperty("answer", option["key"])
                field.setProperty("variant", "option")
                self.choices.addButton(field)
                self.answer_layout.addWidget(field)
                self.inputs.append(field)
        self.answer_box.show()

    def current_answer(self):
        question = self.view["question"]
        if question["question_type"] == "calculation":
            return self.inputs[0].text().strip()
        keys = [button.property("answer") for button in self.choices.buttons() if button.isChecked()]
        if question["question_type"] == "multiple_choice":
            return keys
        return keys[0] if keys else None

    def reveal_hint(self):
        if self.session_id is not None and self.session_stage == "solving":
            try:
                hint = self.selection.reveal_hint(self.session_id, len(self.hints) + 1,
                                                  drafts=self.drafts())
            except ERRORS as error:
                self.status.setText(str(error))
                return
            self.hints.append(hint)
            self.render_hints()
            return
        if self.attempt is None:
            return
        try:
            hint = self.service.reveal_hint(self.attempt, len(self.hints) + 1, drafts=self.drafts())
        except ERRORS as error:
            self.status.setText(str(error))
            return
        self.hints.append(hint)
        self.render_hints()

    def render_hints(self):
        if not self.hints:
            self.hint_view.hide()
            return
        lines = [f"提示 {hint['level']}（{SOURCE_TITLES.get(hint['source_kind'], hint['source_kind'])}）：{hint['text']}"
                 for hint in self.hints]
        self.hint_view.setText("\n".join(lines))
        self.hint_view.show()

    def submit(self):
        if self.session_id is not None and self.session_stage == "solving":
            self.submit_selection_answer()
            return
        if self.attempt is None:
            return
        answer = self.current_answer()
        if not answer:
            self.status.setText("请先作答。")
            return
        try:
            timing = self.teach_timer.snapshot() if self.teach_timer else None
            result = self.service.submit_answer(
                self.attempt, answer,
                timing["active_ms"] if timing else int((monotonic() - self.started) * 1000),
                drafts=self.drafts(), timing=timing)
        except ERRORS as error:
            self.status.setText(f"无法提交：{error}")
            return
        if result is None:
            self.show_idle("这次练习已不可查看，请重新开始。")
            return
        self.show_result(result)

    # ---------- result ----------

    def show_result(self, result):
        self.answer_box.hide()
        self.answer_row.hide()
        self.hint_view.hide()
        self.face.hide()
        lines = [f"**{'作答正确' if result['correct'] else '作答错误'}**",
                 f"提示 {result['hint_count']} 次；"
                 f"{'独立作答' if result['independent_answer'] else '提示后作答'}。"]
        if result["revision_drift"]:
            lines.append("题目已修订，以上解析对应你作答时的版本。")
        for item in result["solutions"]:
            origin = "第三方解析" if item["origin"] == "source_analysis" else "自研解析"
            draft = "（待审核）" if item["status"] != "published" else ""
            lines.append(f"### {ROLE_TITLES.get(item['role'], item['role'])} · {origin}{draft}")
            for layer in item["layers"]:
                lines.append(f"**{layer['name']}**\n\n{layer['content']}")
        if not result["solutions"]:
            lines.append("本题暂无已登记的分层解析。")
        card = comparison_markdown(result.get("comparison"))
        if card:
            lines.append(card)
        self.result_view.markdown("\n\n".join(lines))
        self.card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.result_view.show()

        extra = []
        for example in result["counterexamples"]:
            extra.append(f"反例：{example['description']}")
        for group in result["variations"]:
            relation = {"original": "原题", "variant": "变式", "counterexample": "反例"}.get(group["relation"],
                                                                                         group["relation"])
            extra.append(f"变式组「{group['title']}」（本题为{relation}）："
                         + "；".join(f"{member['kind']} {member['id']} · {member['relation']}"
                                     for member in group["members"]))
            extra.extend(f"  改变条件：{item}" for item in group["changed_conditions"])
        self.extra.setText("\n".join(extra))
        self.extra.setVisible(bool(extra))
        self.back_button.setVisible(bool(result["back_to_study"]["node_id"]))
        self.next_button.setText("下一题")
        self.next_button.show()
        self.set_picker_enabled(True)
        self.pause_button.hide()
        self.clock.stop()
        self.set_stage("教学练习 · 复盘：解析、反例与变式已揭示。")
        self.status.setText("已提交。解析、反例与变式见下。")


    # ---------- A5-08 independent selection ----------

    def start_selection(self, unseen_only=False):
        if self.selection is None:
            return
        try:
            # 未见复测 is the only entry allowed reserved questions and
            # ignores the directed pool; ordinary selection is gated.
            family, role = (None, None) if unseen_only else self.selected_pool()
            view = self.selection.next_session(self.module(), drafts=self.drafts(),
                                               unseen_only=unseen_only,
                                               family=family, role=role)
        except ERRORS as error:
            self.show_idle(f"暂时无法开始独立选法：{error}")
            return
        if view is None:
            self.show_empty("unseen" if unseen_only else "selection")
            return
        self.show_idle("先辨型：选择模型并写依据，推荐尚未揭示。")
        self.unseen_session = unseen_only
        self.session_id = view["session_id"]
        self.session_stage = "recognition"
        self.view = {"question": self.selection.repo.get("question", view["question_id"],
                                                        drafts=self.drafts())}
        self.render_face(view["body"], view.get("assets"))
        # Step 3/4: exposure/timing start only on actual display;
        # missing image = contacted, no active timing, judging blocked.
        self.selection.confirm_presented(view["session_id"],
                                         operable=not self.missing_images)
        if self.missing_images:
            self.status.setText("部分附图不可用，本题不能正式判断，请换一题。")
        self.solution_choice.clear()
        for index, title in enumerate(view["candidates"]):
            self.solution_choice.addItem(title, index)
        self.solution_choice.setCurrentIndex(-1)
        self.begin_button.setText("提交辨型")
        self.begin_button.setEnabled(not self.missing_images)
        self.set_picker_enabled(False)
        self.pause_button.show()
        self.clock.start(500)
        self.set_stage(f"{self.assess_name()} 1/4 · 辨型：目标标签与推荐隐藏，先写信号与条件。"
                       + ("附图缺失，本题已阻止提交。" if self.missing_images else ""))
        self.selection_row.show()

    def advance_selection(self):
        if self.solution_choice.currentIndex() < 0:
            self.status.setText("请先作出选择。")
            return
        try:
            if self.session_stage == "recognition":
                # P0-3: continuous flow defers recognition correctness to
                # review so it cannot hint the selection stage.
                result = self.selection.submit_recognition(
                    self.session_id, self.solution_choice.currentData(),
                    self.rationale.text(), drafts=self.drafts(), reveal=False)
                self.session_stage = "selection"
                self.first_step_options = result["first_step_options"]
                self.solution_choice.clear()
                for option in result["first_step_options"]:
                    self.solution_choice.addItem(option["first_step"], option.get("link_id") or option["strategy_id"])
                self.solution_choice.setCurrentIndex(-1)
                self.rationale.clear()
                self.begin_button.setText("提交选法")
                self.set_stage(f"{self.assess_name()} 2/4 · 选法：辨型正误延迟到复盘，推荐仍未揭示。")
                self.status.setText("已记录辨型（正误延迟到复盘）。现在选第一步及依据，推荐仍未揭示。")
            elif self.session_stage == "selection":
                result = self.selection.submit_selection(
                    self.session_id, self.solution_choice.currentData(),
                    self.rationale.text(), drafts=self.drafts())
                # Feedback is shown first; solving starts only on explicit
                # action and is then recorded as hinted.  Or end as a
                # first-step-only short practice with no attempt.
                self.session_stage = "selection_feedback"
                self.feedback_shown = False
                note = result["efficiency_note"]
                if result["no_reliable_recommendation"]:
                    note += "；本题无可靠推荐"
                self.pending_feedback = (f"选法状态：{result['selection_status']}。{note}。"
                                         "开始作答记为提示后。")
                self.rationale.clear()
                self.rationale.setPlaceholderText("换法理由（换法时填写）")
                # P0-05: feedback is not shown until explicitly requested;
                # the no-feedback path keeps solving independent.
                self.begin_button.setText("查看选法反馈")
                self.finish_short_button.show()
                self.no_feedback_button.show()
                self.set_stage(f"{self.assess_name()} 3/4 · 反馈选择：不看反馈作答记为独立，看反馈后记为提示后。")
                self.status.setText("选法已记录。可不看反馈直接作答（独立），"
                                    "查看反馈后作答（提示后），或只选第一步结束。")
        except ERRORS as error:
            self.status.setText(str(error))

    def begin_solving_after_feedback(self):
        try:
            self.attempt = self.selection.begin_solve(
                self.session_id, drafts=self.drafts(), feedback_seen=True)
        except ERRORS as error:
            self.status.setText(str(error))
            return
        self.session_stage = "solving"
        self.started = monotonic()
        self.finish_short_button.hide()
        self.no_feedback_button.hide()
        self.build_answers()
        self.answer_row.show()
        # Change-method row stays available: initial/actual/reason recorded.
        self.solution_choice.clear()
        for option in self.first_step_options:
            self.solution_choice.addItem(option["first_step"], option.get("link_id") or option["strategy_id"])
        self.solution_choice.setCurrentIndex(-1)
        self.begin_button.setText("换法并记录理由")
        self.selection_row.show()
        self.set_stage(f"{self.assess_name()} 3/4 · 作答（提示后）：已看选法反馈，换法须记录理由。")
        self.status.setText("作答中（已看选法反馈，记为提示后）。换法请选新第一步并写理由。")

    def begin_solving_without_feedback(self):
        """P0-05: continue solving without revealing selection feedback;
        correctness stays deferred to review, solving stays independent."""
        try:
            self.attempt = self.selection.begin_solve(
                self.session_id, drafts=self.drafts(), feedback_seen=False)
        except ERRORS as error:
            self.status.setText(str(error))
            return
        self.session_stage = "solving"
        self.started = monotonic()
        self.finish_short_button.hide()
        self.no_feedback_button.hide()
        self.build_answers()
        self.answer_row.show()
        self.solution_choice.clear()
        for option in self.first_step_options:
            self.solution_choice.addItem(option["first_step"], option.get("link_id") or option["strategy_id"])
        self.solution_choice.setCurrentIndex(-1)
        self.begin_button.setText("换法并记录理由")
        self.selection_row.show()
        self.set_stage(f"{self.assess_name()} 3/4 · 作答（独立）：未看反馈；看提示将记为提示后。")
        self.status.setText("作答中（未看选法反馈，独立作答）。换法请选新第一步并写理由。")

    def finish_selection_only(self):
        if self.session_id is None:
            return
        try:
            review = self.selection.finish_selection_only(self.session_id)
        except ERRORS as error:
            self.status.setText(str(error))
            return
        self.session_stage = "completed"
        self.selection_row.hide()
        self.finish_short_button.hide()
        dev = review["deviations"]
        def mark(value):
            return "未知" if value is None else ("有偏差" if value else "无偏差")
        timing = review.get("timing") or {}
        timing_lines = "".join(
            f"\n\n{name}{timing_text(timing[key])}"
            for name, key in (("辨型", "recognition"), ("选法", "selection"))
            if key in timing)
        self.result_view.markdown(
            f"**只选第一步短练完成**\n\n辨型：{mark(dev['recognition'])}；"
            f"选法：{mark(dev['selection'])}。未建作答、错题或整题分。{timing_lines}")
        self.card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.result_view.show()
        self.set_picker_enabled(True)
        self.pause_button.hide()
        self.clock.stop()
        self.set_stage(f"{self.assess_name()} 4/4 · 复盘：只选第一步，未建作答记录。")
        self.status.setText("短练结束。")

    def change_method(self):
        if self.solution_choice.currentIndex() < 0:
            self.status.setText("请先选择新的第一步。")
            return
        try:
            result = self.selection.set_actual_method(
                self.session_id, self.solution_choice.currentData(),
                drafts=self.drafts(), reason=self.rationale.text())
        except ERRORS as error:
            self.status.setText(str(error))
            return
        self.rationale.clear()
        self.status.setText("已换法并记录理由。" if result["changed"] else "实际方法未变化。")

    def start_short(self):
        if self.selection is None:
            return
        kind = self.short_choice.currentData()
        try:
            family, role = self.selected_pool()
            view = self.selection.next_short(self.module(), kind, drafts=self.drafts(),
                                             family=family, role=role)
        except ERRORS as error:
            self.show_idle(f"暂时无法开始短练：{error}")
            return
        if view is None:
            self.show_empty("short")
            return
        self.show_idle("短练：只做这一步判断，提交后解释，不建作答记录。")
        self.short_id = view["short_id"]
        self.render_face(view["body"], view.get("assets"))
        self.selection.confirm_presented(view["short_id"],
                                         operable=not self.missing_images)
        if self.missing_images:
            self.status.setText("部分附图不可用，本题不能正式判断，请换一题。")
        self.solution_choice.clear()
        for option in view["options"]:
            self.solution_choice.addItem(option["label"], option["key"])
        self.solution_choice.setCurrentIndex(-1)
        self.begin_button.setText("提交短练")
        self.begin_button.setEnabled(not self.missing_images)
        self.set_picker_enabled(False)
        self.pause_button.show()
        self.clock.start(500)
        self.set_stage("教学练习 · 环节短练：只做这一步判断，不建作答/错题/整题分。"
                       + ("附图缺失，本题已阻止提交。" if self.missing_images else ""))
        self.selection_row.show()

    def submit_short(self):
        if self.solution_choice.currentIndex() < 0:
            self.status.setText("请先作出选择。")
            return
        try:
            result = self.selection.submit_short(
                self.short_id, self.solution_choice.currentData(),
                self.rationale.text(), drafts=self.drafts())
        except ERRORS as error:
            self.status.setText(str(error))
            return
        self.short_id = None
        self.selection_row.hide()
        verdict = {True: "判断成立", False: "判断不成立", None: "未核实，不判对错"}[result["correct"]]
        self.result_view.markdown(f"**{verdict}**\n\n{result['explanation']}\n\n"
                                  f"{timing_text(result.get('timing'))}")
        self.card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.result_view.show()
        self.set_picker_enabled(True)
        self.pause_button.hide()
        self.clock.stop()
        self.set_stage("教学练习 · 短练复盘：解释已揭示，未建作答记录。")
        self.status.setText("短练完成，未建作答、错题或整题分。")

    def submit_selection_answer(self):
        answer = self.current_answer()
        if not answer:
            self.status.setText("请先作答。")
            return
        try:
            review = self.selection.submit_answer(
                self.session_id, answer, 0, drafts=self.drafts())
        except ERRORS as error:
            self.status.setText(f"无法提交：{error}")
            return
        self.session_stage = "completed"
        self.answer_box.hide()
        self.answer_row.hide()
        self.selection_row.hide()
        self.hint_view.hide()
        dev = review["deviations"]
        def mark(value):
            return "未知" if value is None else ("有偏差" if value else "无偏差")
        lines = [f"**{'作答正确' if review['answer_correct'] else '作答错误'}**",
                 f"辨型：{mark(dev['recognition'])}；选法：{mark(dev['selection'])}；"
                 f"计算/阅读：{mark(dev['execution'])}。",
                 f"初选方法：{review['initial_strategy_id'] or '常规解法'}；"
                 f"实际方法：{review['actual_strategy_id'] or '常规解法'}"
                 + ("（已换法）" if review["method_changed"] else "")
                 + (f"；换法理由：{review['change_reason']}" if review.get("change_reason") else ""),
                 f"效率：{review['efficiency_note']}"]
        timing = review.get("timing") or {}
        for stage_name, key in (("辨型", "recognition"), ("选法", "selection"),
                                ("作答", "solving")):
            if key in timing:
                lines.append(f"{stage_name}{timing_text(timing[key])}")
        self.result_view.markdown("\n\n".join(lines))
        self.card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.result_view.show()
        self.set_picker_enabled(True)
        self.pause_button.hide()
        self.clock.stop()
        self.set_stage(f"{self.assess_name()} 4/4 · 复盘：辨型、选法、执行偏差分列。")
        self.status.setText("复盘完成：三阶段偏差分列，最终答对不抹除前两步偏差。")

    def back_to_study(self):
        if self.attempt is None:
            return
        try:
            result = self.service.result(self.attempt, drafts=self.drafts())
        except ERRORS as error:
            self.status.setText(f"暂时无法读取回学信息：{error}")
            return
        node_id = (result or {}).get("back_to_study", {}).get("node_id")
        if node_id:
            self.open_knowledge(node_id)
