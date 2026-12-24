"""Native Qt flow for identifying a question's primary topic before solving."""
import sqlite3

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QCheckBox, QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from .rich_text import RichText, read_raster


def timing_text(timing):
    """P0-05 split for display; unknown stays unknown, never zero-filled."""
    if not timing or timing.get("timing_status") != "measured":
        return "计时分列：未知（旧记录不倒推）"
    parts = [f"有效 {timing['active_ms'] / 1000:.0f}s"]
    if timing["paused_ms"]:
        parts.append(f"暂停 {timing['paused_ms'] / 1000:.0f}s")
    if timing["unavailable_ms"]:
        parts.append(f"不可操作 {timing['unavailable_ms'] / 1000:.0f}s")
    return "计时：" + " · ".join(parts) + "（暂停/不可操作不计入有效）"


class RecognitionPanel(QWidget):
    def __init__(self, service, module, drafts, open_training):
        super().__init__()
        self.service = service
        self.module = module
        self.drafts = drafts
        self.open_training = open_training
        self.context = None
        self.event_id = None
        self.result = None
        self.missing_images = False

        self.status = QLabel("判断题目的主考点")
        self.status.setObjectName("PageLead")
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.face = RichText()
        self.face.hide()
        self.choice = QComboBox()
        self.choice.setAccessibleName("主考点")
        self.choice.setPlaceholderText("请选择主考点")
        self.choice.currentIndexChanged.connect(self.update_submit)
        self.rationale = QLineEdit()
        self.rationale.setPlaceholderText("先写识别信号/必要条件，再选主考点（选填）")
        self.rationale.setAccessibleName("辨型依据")
        self.rationale.setMaxLength(400)
        self.submit_button = QPushButton("提交判断")
        self.submit_button.setProperty("variant", "primary")
        self.submit_button.clicked.connect(self.submit)
        self.judgment = QWidget()
        fields = QHBoxLayout(self.judgment)
        fields.setContentsMargins(0, 0, 0, 0)
        fields.addWidget(self.rationale, 2)
        fields.addWidget(self.choice, 1)
        fields.addWidget(self.submit_button)
        self.judgment.hide()

        self.mode_choice = QComboBox()
        self.mode_choice.setAccessibleName("辨型模式")
        self.mode_choice.addItems(["独立测评 · 提交后解释", "连续训练 · 结果暂缓公布"])
        self.confidence_choice = QComboBox()
        self.confidence_choice.setAccessibleName("信心")
        self.confidence_choice.addItems(["信心：未填", "猜测", "较有把握", "确定"])
        self.timed_toggle = QCheckBox("计时")
        self.timed_toggle.setChecked(True)
        self.recall_toggle = QCheckBox("进阶：先回忆再展开候选")
        self.timer_label = QLabel("")
        self.timer_label.setObjectName("Clock")
        self.pause_button = QPushButton("暂停")
        self.pause_button.clicked.connect(self.toggle_pause)
        self.skip_button = QPushButton("跳过")
        self.skip_button.clicked.connect(lambda: self.finish_without("skipped"))
        self.abandon_button = QPushButton("放弃")
        self.abandon_button.clicked.connect(lambda: self.finish_without("abandoned"))
        self.reveal_button = QPushButton("展开候选")
        self.reveal_button.clicked.connect(lambda: self.judgment.show())
        for w in (self.pause_button, self.skip_button, self.abandon_button, self.reveal_button):
            w.hide()
        self.clock = QTimer(self)
        self.clock.timeout.connect(self.tick)
        # Directed family/role pool (e.g. 承上启下 teaching). Reserved
        # questions are excluded by the service in every pool.
        self.pool_choice = QComboBox()
        self.pool_choice.setAccessibleName("辨型题池")
        self.pool_choice.addItem("题池：全部（保留题不入池）", None)
        self.pool_choice.currentIndexChanged.connect(lambda _i: self.reload())
        self.preview_toggle = QCheckBox("真题预览辨型（候选分类，不计入统计）")
        self.preview_toggle.setAccessibleName("真题预览辨型")
        self.preview_toggle.toggled.connect(lambda _checked: (self.update_banner(), self.reload()))
        self.mode_choice.currentIndexChanged.connect(lambda _i: self.update_banner())
        # C4: mode banner states teaching vs assessment, feedback timing
        # and counting before the question appears, not only in tooltips.
        self.mode_banner = QLabel()
        self.mode_banner.setObjectName("ActionDetail")
        self.mode_banner.setWordWrap(True)
        banner = QFrame(); banner.setObjectName("Note")
        banner_layout = QVBoxLayout(banner)
        banner_layout.setContentsMargins(14, 9, 14, 9)
        banner_layout.addWidget(self.mode_banner)
        self.next_button = QPushButton("开始辨型")
        self.next_button.setProperty("variant", "primary")
        self.next_button.clicked.connect(self.next_question)
        self.solve = QPushButton("进入解题")
        self.solve.clicked.connect(self.open_solution_attempt)
        self.solve.hide()
        options = QHBoxLayout()
        options.addWidget(self.mode_choice)
        options.addWidget(self.confidence_choice)
        options.addWidget(self.timed_toggle)
        options.addWidget(self.recall_toggle)
        options.addStretch()
        actions = QHBoxLayout()
        actions.addWidget(self.timer_label)
        actions.addWidget(self.pause_button)
        actions.addWidget(self.skip_button)
        actions.addWidget(self.abandon_button)
        actions.addWidget(self.reveal_button)
        actions.addStretch()
        actions.addWidget(self.next_button)
        actions.addWidget(self.solve)
        card = QFrame()
        card.setObjectName("Card")
        self.card = card
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(26, 22, 26, 22)
        card_layout.setSpacing(14)
        heading = QLabel("快速辨型")
        heading.setObjectName("PageTitle")
        card_layout.addWidget(heading)
        card_layout.addLayout(options)
        card_layout.addWidget(self.pool_choice)
        card_layout.addWidget(banner)
        card_layout.addWidget(self.preview_toggle)
        card_layout.addWidget(self.status)
        card_layout.addWidget(self.face, 1)
        card_layout.addWidget(self.judgment)
        card_layout.addLayout(actions)
        card_layout.addStretch(0)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 0)
        layout.addWidget(card, 1)
        layout.addStretch(0)
        self.update_banner()

    def update_banner(self):
        if self.preview_toggle.isChecked():
            text = "预览模式：真题候选分类，提交后看依据，不计入统计，也不算独立测评。"
        elif self.mode_choice.currentIndex():
            text = "连续训练：结果暂缓公布，避免提示后续选法；结束后再复盘正误。"
        else:
            text = "独立测评：目标标签与推荐在提交前隐藏，提交后立即解释并记录。"
        self.mode_banner.setText(text + "保留（reserved）题永不进入辨型池；定向题池只出所选题族角色的题。")

    def set_options_enabled(self, enabled):
        # Mode/preview switches discard the pending question, so they lock
        # while a question is active instead of silently resetting it.
        for widget in (self.mode_choice, self.preview_toggle, self.pool_choice,
                       self.recall_toggle, self.timed_toggle):
            widget.setEnabled(enabled)

    def showEvent(self, event):
        super().showEvent(event)
        self.service.mark_available()
        self.reload()

    def hideEvent(self, event):
        # Page away = face not operable: unavailable bucket, not paused.
        self.service.mark_unavailable()
        super().hideEvent(event)

    def selected_pool(self):
        data = self.pool_choice.currentData()
        return data if isinstance(data, tuple) else (None, None)

    def refresh_pools(self):
        current = self.pool_choice.currentData()
        pool_options = getattr(self.service, "pool_options", None)
        try:
            options = pool_options(
                self.module(), drafts=self.drafts(),
                preview=self.preview_toggle.isChecked()) if pool_options else ()
        except (OSError, sqlite3.Error, ValueError):
            options = ()
        self.pool_choice.blockSignals(True)
        self.pool_choice.clear()
        self.pool_choice.addItem("题池：全部（保留题不入池）", None)
        for family, role, count in options:
            self.pool_choice.addItem(f"题池：{family} · {role}（{count}题）",
                                     (family, role))
        index = self.pool_choice.findData(current)
        self.pool_choice.setCurrentIndex(index if index >= 0 else 0)
        self.pool_choice.blockSignals(False)

    def reload(self):
        if self.service.pending is None:
            self.refresh_pools()
        context = (self.module(), self.drafts(), self.preview_toggle.isChecked(),
                   self.selected_pool())
        if context != self.context:
            self.context = context
            self.service.discard()
            self.show_idle("判断题目的主考点")
        try:
            if self.service.pending_is_locked():
                self.service.discard()
                self.show_idle("原题属于尚未交卷的模考，请重新选题。")
            elif self.result and self.service.question_is_locked(
                    self.result.get("question_id")):
                # Step 5: cached preview/result text cleared on lock.
                self.show_idle("原题属于尚未交卷的模考，请重新选题。")
            elif self.event_id and not str(self.event_id).startswith('preview-'):
                self.show_result(self.service.result(self.event_id, drafts=self.drafts()))
            elif self.service.pending is None:
                result = self.service.latest_unfinished(self.module(), drafts=self.drafts())
                if result:
                    self.show_result(result)
        except (OSError, sqlite3.Error, ValueError) as error:
            self.show_idle(f"暂时无法读取辨型记录：{error}")

    def tick(self):
        if self.service.pending is None:
            self.clock.stop(); self.timer_label.setText(""); return
        if not self.timed_toggle.isChecked():
            self.timer_label.setText(""); return
        timing = self.service.timing()
        label = f"有效 {timing['active_ms'] / 1000:.0f}s"
        if timing["paused_ms"]:
            label += f" · 暂停 {timing['paused_ms'] / 1000:.0f}s"
        if timing["unavailable_ms"]:
            label += f" · 不可操作 {timing['unavailable_ms'] / 1000:.0f}s"
        self.timer_label.setText(label)

    def toggle_pause(self):
        if self.service.paused_at is None:
            self.service.pause(); self.pause_button.setText("继续")
            # Paused = not operable: only resume stays available.
            for widget in (self.judgment, self.skip_button,
                           self.abandon_button, self.reveal_button, self.next_button):
                widget.setEnabled(False)
            self.mode_banner.setText("已暂停：有效计时停止，暂停时长单独记录、不计入有效用时。点「继续」恢复。")
        else:
            self.service.resume(); self.pause_button.setText("暂停")
            for widget in (self.judgment, self.skip_button,
                           self.abandon_button, self.reveal_button, self.next_button):
                widget.setEnabled(True)
            self.update_banner()
        self.tick()

    def finish_without(self, outcome):
        record = self.service.skip() if outcome == "skipped" else self.service.abandon()
        self.clock.stop()
        self.show_idle("已跳过，未记分。" if outcome == "skipped" else "已放弃，未记分。")

    def show_idle(self, message):
        self.card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        self.event_id = None
        self.result = None
        self.missing_images = False
        # Step 5: clear cached candidates/rationale/confidence so a
        # preview result or prior judgment cannot resurface hidden.
        self.choice.clear()
        self.choice.setCurrentIndex(-1)
        self.rationale.clear()
        self.confidence_choice.setCurrentIndex(0)
        self.face.setPlainText("")
        self.face.hide()
        self.judgment.hide()
        self.solve.setText("进入解题")
        self.solve.hide()
        for w in (self.pause_button, self.skip_button, self.abandon_button, self.reveal_button):
            w.hide()
        self.clock.stop(); self.timer_label.setText("")
        self.set_options_enabled(True)
        self.update_banner()
        self.status.setText(message)
        self.next_button.setText("开始辨型")

    def next_question(self):
        self.show_idle("正在准备题目…")
        try:
            family, role = self.selected_pool()
            prompt = self.service.next_prompt(self.module(), drafts=self.drafts(), preview=self.preview_toggle.isChecked(),
                                              mode="continuous" if self.mode_choice.currentIndex() else "independent",
                                              timed=self.timed_toggle.isChecked(),
                                              family=family, role=role)
        except (OSError, sqlite3.Error, ValueError) as error:
            self.show_idle(f"暂时无法读取辨型题：{error}")
            return
        if prompt is None:
            if family is not None or role is not None:
                self.show_idle("定向题池暂无下一题：本会话已呈现的题不重复抽，"
                               "池内题目已做完或不可判分。重启客户端后可重新练习该题池；"
                               "保留题未入池。")
                self.mode_banner.setText("辨型 · 定向题池已做完：未用池外题或保留题充数。")
                return
            message = "本模块暂无可用辨型题。"
            if not self.drafts():
                message += "可开启「查看待审核内容」，体验已标注的原创样例。"
            elif not self.preview_toggle.isChecked():
                message += "真题草稿需显式开启「真题预览辨型」。"
            gaps = self.service.preview_gaps(self.module(), drafts=self.drafts())
            if gaps:
                message += f" 另有 {len(gaps)} 题因分类/答案/材料缺口仅可查阅、不作判分。"
            message += "可换模块，或先学模型再回来辨型。"
            self.show_idle(message)
            self.mode_banner.setText("辨型 · 空池：本模块没有可判分的辨型题，未用缺口题充数。")
            return
        images = {}
        for identifier in prompt["assets"]:
            try:
                path = self.service.repo.asset_path(identifier)
                images[f"xc-asset:{identifier}"] = read_raster(path) if path else None
            except (OSError, ValueError, RuntimeError):
                images[f"xc-asset:{identifier}"] = None
        message = "请选择题目的主考点。"
        if prompt.get("preview"):
            message += " 【预览】真题候选分类，提交后查看依据，不计入统计。"
        elif prompt["draft"]:
            message += " 当前为待审核资料预览。"
        self.missing_images = any(image is None or image.isNull() for image in images.values())
        if self.missing_images:
            message += " 部分附图不可用，本题已阻止提交，请换一题。"
            self.mode_banner.setText("附图缺失：本题不能正式判断，提交已禁用，换一题继续。")
        self.status.setText(message)
        self.face.markdown(prompt["body"], images=images)
        self.card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.face.show()
        self.choice.clear()
        self.choice.addItems(prompt["candidates"])
        self.choice.setCurrentIndex(-1)
        self.rationale.clear()
        self.confidence_choice.setCurrentIndex(0)
        for w in (self.pause_button, self.skip_button, self.abandon_button):
            w.show()
        self.pause_button.setText("暂停")
        if self.recall_toggle.isChecked():
            self.judgment.hide(); self.reveal_button.show()
            self.status.setText(message + " 先回忆模型，再展开候选。")
        else:
            self.judgment.show(); self.reveal_button.hide()
        self.set_options_enabled(False)
        self.clock.start(500)
        self.update_submit()
        self.next_button.setText("换一题")

    def update_submit(self, *_):
        self.submit_button.setEnabled(self.choice.currentIndex() >= 0 and not self.missing_images)

    def submit(self):
        if not self.submit_button.isEnabled():
            return
        try:
            result = self.service.submit(self.choice.currentIndex(), self.rationale.text(),
                                         module=self.module(), drafts=self.drafts(), preview=self.preview_toggle.isChecked(),
                                         confidence=self.confidence_choice.currentIndex() or None)
        except (OSError, sqlite3.Error, ValueError) as error:
            if self.service.pending is None:
                self.show_idle(str(error))
            else:
                self.status.setText(f"无法提交判断：{error}")
            return
        self.show_result(result)

    def show_result(self, result):
        self.card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        self.clock.stop()
        self.set_options_enabled(True)
        if result is not None and result.get("deferred"):
            self.event_id = result["id"]; self.result = result
            self.face.hide(); self.judgment.hide(); self.solve.hide()
            for w in (self.pause_button, self.skip_button, self.abandon_button, self.reveal_button):
                w.hide()
            self.status.setText("已记录，连续训练暂缓公布辨型结果，避免提示后续解法。")
            self.next_button.setText("下一道辨型题")
            return
        if result is not None and result.get("outcome") == "timeout":
            self.show_idle("超时，未记分。")
            return
        if result is None:
            self.show_idle("当前辨型结果不可查看。")
            return
        self.result = result
        self.event_id = result["id"]
        self.face.setPlainText("")
        self.face.hide()
        self.judgment.hide()
        if result.get("preview"):
            self.status.setText(
                f"【预览】{'与候选分类一致' if result['correct'] else '与候选分类不一致'}（不计入统计）\n"
                f"你的判断：{result['selected_title']}\n候选分类：{result['reference_title']}"
                + (f"\n分类依据：{result['basis']}" if result.get("basis") else "\n分类依据：未登记"))
            self.next_button.setText("下一道预览题")
            self.solve.hide()
            return
        outcome = "辨型命中" if result["correct"] else "辨型未命中"
        scoring = ("解题正确" if result["answer_correct"] else "解题错误") if result["answered"] else "解题未提交"
        draft = "（待审核，仅供预览）" if result["source_status"] != "published" else ""
        self.status.setText(f"{outcome}{draft}\n你的判断：{result['selected_title']}\n"
                            f"参考主考点：{result['reference_title']}\n{scoring}\n"
                            f"{timing_text(result.get('timing'))}")
        self.next_button.setText("下一道辨型题")
        self.solve.setText("查看解题结果" if result["answered"] else
                           "继续解题" if result["attempt_id"] else "进入解题")
        self.solve.setVisible(result["can_solve"])
        if not result["can_solve"]:
            self.status.setText(self.status.text() + "\n题目已更新或下架，可以开始下一题。")

    def open_solution_attempt(self):
        if self.result and self.result["can_solve"]:
            self.open_training(self.result["question_id"], recognition=self.event_id)
