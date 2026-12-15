"""Native Qt flow for identifying a question's primary topic before solving."""
import sqlite3

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from .rich_text import RichText, read_raster
from .ui_common import section_label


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

        self.status = QLabel("先判断题目的主考点，提交判断后再解题。")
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
        self.rationale.setPlaceholderText("选填：你根据什么条件判断？")
        self.rationale.setAccessibleName("辨型依据")
        self.rationale.setMaxLength(400)
        self.submit_button = QPushButton("提交判断")
        self.submit_button.clicked.connect(self.submit)
        self.judgment = QWidget()
        fields = QHBoxLayout(self.judgment)
        fields.setContentsMargins(0, 0, 0, 0)
        fields.addWidget(self.choice, 1)
        fields.addWidget(self.rationale, 2)
        fields.addWidget(self.submit_button)
        self.judgment.hide()

        self.next_button = QPushButton("开始辨型")
        self.next_button.setProperty("variant", "primary")
        self.next_button.clicked.connect(self.next_question)
        self.solve = QPushButton("进入解题")
        self.solve.clicked.connect(self.open_solution_attempt)
        self.solve.hide()
        actions = QHBoxLayout()
        actions.addWidget(self.next_button)
        actions.addWidget(self.solve)
        actions.addStretch()
        card = QFrame()
        card.setObjectName("HeroCard")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(26, 22, 26, 22)
        card_layout.setSpacing(14)
        card_layout.addWidget(section_label("辨型练习"))
        card_layout.addWidget(self.status)
        card_layout.addWidget(self.face, 1)
        card_layout.addWidget(self.judgment)
        card_layout.addLayout(actions)
        card_layout.addStretch()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 0)
        layout.addWidget(card)
        layout.addStretch()

    def showEvent(self, event):
        super().showEvent(event)
        self.reload()

    def reload(self):
        context = (self.module(), self.drafts())
        if context != self.context:
            self.context = context
            self.service.discard()
            self.show_idle("先判断题目的主考点，提交判断后再解题。")
        try:
            if self.service.pending_is_locked():
                self.service.discard()
                self.show_idle("原题属于尚未交卷的模考，请重新选题。")
            elif self.event_id:
                self.show_result(self.service.result(self.event_id, drafts=self.drafts()))
            elif self.service.pending is None:
                result = self.service.latest_unfinished(self.module(), drafts=self.drafts())
                if result:
                    self.show_result(result)
        except (OSError, sqlite3.Error, ValueError) as error:
            self.show_idle(f"暂时无法读取辨型记录：{error}")

    def show_idle(self, message):
        self.event_id = None
        self.result = None
        self.missing_images = False
        self.face.setPlainText("")
        self.face.hide()
        self.judgment.hide()
        self.solve.hide()
        self.status.setText(message)
        self.next_button.setText("开始辨型")

    def next_question(self):
        self.show_idle("正在准备题目…")
        try:
            prompt = self.service.next_prompt(self.module(), drafts=self.drafts())
        except (OSError, sqlite3.Error, ValueError) as error:
            self.show_idle(f"暂时无法读取辨型题：{error}")
            return
        if prompt is None:
            message = "本模块暂无可用辨型题。"
            if not self.drafts():
                message += "可开启「查看待审核内容」，体验已标注的原创样例。"
            self.show_idle(message)
            return
        images = {}
        for identifier in prompt["assets"]:
            try:
                path = self.service.repo.asset_path(identifier)
                images[f"xc-asset:{identifier}"] = read_raster(path) if path else None
            except (OSError, ValueError, RuntimeError):
                images[f"xc-asset:{identifier}"] = None
        message = "请选择题目的主考点。"
        if prompt["draft"]:
            message += " 当前为待审核资料预览。"
        self.missing_images = any(image is None or image.isNull() for image in images.values())
        if self.missing_images:
            message += " 部分附图不可用，请换一题。"
        self.status.setText(message)
        self.face.markdown(prompt["body"], images=images)
        self.face.show()
        self.choice.clear()
        self.choice.addItems(prompt["candidates"])
        self.choice.setCurrentIndex(-1)
        self.rationale.clear()
        self.judgment.show()
        self.update_submit()
        self.next_button.setText("换一题")

    def update_submit(self, *_):
        self.submit_button.setEnabled(self.choice.currentIndex() >= 0 and not self.missing_images)

    def submit(self):
        if not self.submit_button.isEnabled():
            return
        try:
            result = self.service.submit(self.choice.currentIndex(), self.rationale.text(),
                                         module=self.module(), drafts=self.drafts())
        except (OSError, sqlite3.Error, ValueError) as error:
            if self.service.pending is None:
                self.show_idle(str(error))
            else:
                self.status.setText(f"无法提交判断：{error}")
            return
        self.show_result(result)

    def show_result(self, result):
        if result is None:
            self.show_idle("当前辨型结果不可查看。")
            return
        self.result = result
        self.event_id = result["id"]
        self.face.setPlainText("")
        self.face.hide()
        self.judgment.hide()
        outcome = "辨型命中" if result["correct"] else "辨型未命中"
        scoring = ("解题正确" if result["answer_correct"] else "解题错误") if result["answered"] else "解题未提交"
        draft = "（待审核，仅供预览）" if result["source_status"] != "published" else ""
        self.status.setText(f"{outcome}{draft}\n你的判断：{result['selected_title']}\n"
                            f"参考主考点：{result['reference_title']}\n{scoring}")
        self.next_button.setText("下一道辨型题")
        self.solve.setText("查看解题结果" if result["answered"] else
                           "继续解题" if result["attempt_id"] else "进入解题")
        self.solve.setVisible(result["can_solve"])
        if not result["can_solve"]:
            self.status.setText(self.status.text() + "\n题目已更新或下架，可以开始下一题。")

    def open_solution_attempt(self):
        if self.result and self.result["can_solve"]:
            self.open_training(self.result["question_id"], recognition=self.event_id)
