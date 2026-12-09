"""Native timed mock exam page."""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QTextBlockFormat, QTextCursor
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QHBoxLayout, QLabel, QLineEdit, QListWidget, QMessageBox,
    QPushButton, QVBoxLayout, QWidget,
)

from .desktop import LocalBrowser, placeholder
from .exams import ExamService


class ExamPanel(QWidget):
    def __init__(self, practice, repo, drafts):
        super().__init__()
        self.repo, self.drafts = repo, drafts
        self.service = ExamService(practice.training, repo)
        self.session = None
        self.state = None
        self.question = None
        self.widgets = []
        self.papers = QComboBox()
        self.clock = QLabel("")
        self.clock.setObjectName("Clock")
        self.summary = QLabel("选择试卷后开始；交卷后显示答案与解析。")
        self.summary.setObjectName("Caption")
        self.summary.setWordWrap(True)
        self.nav = QListWidget()
        self.nav.currentRowChanged.connect(self.select)
        self.nav.addItem(placeholder("尚未开始模考"))
        self.content = LocalBrowser()
        self.content.setPlainText("选择一份试卷后点击「开始模考」\n题目会显示在这里。")
        self.center_content()
        self.answer = QVBoxLayout()

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(8)
        header.addWidget(self.papers)
        for label, callback in (
            ("开始模考", self.start), ("续做最近试卷", self.resume), ("交卷", self.submit),
        ):
            button = QPushButton(label)
            if label == "开始模考":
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
        columns = QHBoxLayout()
        columns.setSpacing(10)
        columns.addWidget(self.nav, 1)
        right = QVBoxLayout()
        right.setSpacing(10)
        right.addWidget(self.content)
        right.addLayout(self.answer)
        columns.addLayout(right, 4)
        layout.addLayout(columns)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(1000)

    def center_content(self):
        cursor = self.content.textCursor()
        cursor.select(QTextCursor.SelectionType.Document)
        block = QTextBlockFormat()
        block.setAlignment(Qt.AlignmentFlag.AlignCenter)
        cursor.mergeBlockFormat(block)

    def reload(self):
        if (
            self.state and not self.drafts()
            and any(item["status"] != "published" for item in self.state["questions"])
            and self.save()
        ):
            self.session = self.state = self.question = None
            self.nav.clear()
            self.content.clear()
            while self.answer.count():
                self.answer.takeAt(0).widget().deleteLater()
            self.summary.setText("开启待审核内容预览后，可以续做原创草稿样卷。")
            self.clock.clear()
        self.papers.clear()
        for paper in self.repo.search("paper", drafts=self.drafts()):
            profile = self.repo.get("profile", paper["profile_id"], drafts=self.drafts())
            if profile:
                self.papers.addItem(profile["title"], paper["id"])

    def start(self):
        if self.session and self.state and not self.state["submitted"]:
            self.summary.setText("请先完成当前模考，可继续作答或交卷。")
            return
        try:
            self.session = self.service.start(self.papers.currentData(), self.drafts())
            self.load()
        except Exception as error:
            self.summary.setText(str(error))

    def resume(self):
        if self.session and not self.save():
            return
        latest = self.service.latest()
        if not latest:
            return
        state = self.service.state(latest)
        if not self.drafts() and any(item["status"] != "published" for item in state["questions"]):
            self.summary.setText("请先开启待审核内容预览。")
            return
        self.session = latest
        self.load()

    def load(self, index=0):
        self.state = self.service.state(self.session)
        self.nav.blockSignals(True)
        self.nav.clear()
        for num, question in enumerate(self.state["questions"], 1):
            self.nav.addItem(f"{num:02}  " + ("已答" if self.state["answers"].get(question["id"]) else "未答"))
        self.nav.setCurrentRow(index)
        self.nav.blockSignals(False)
        self.summary.setText(self.state["title"])
        if self.state["submitted"]:
            results = self.state["results"]
            self.summary.setText(f"{self.state['title']} · 正确 {sum(item['correct'] for item in results.values())}/{len(results)}")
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
            self.service.save(self.session, self.question["id"], answer)
            self.state["answers"][self.question["id"]] = answer
            return True
        except Exception as exc:
            self.summary.setText(f"保存失败，当前答案仍在。{exc}")
            return False

    def select(self, index):
        if index < 0 or not self.session:
            return
        if not self.save():
            self.nav.blockSignals(True)
            self.nav.setCurrentRow(self.current_index)
            self.nav.blockSignals(False)
            return
        if self.question:
            state = "已答" if self.state["answers"].get(self.question["id"]) else "未答"
            self.nav.item(self.current_index).setText(f"{self.current_index + 1:02}  {state}")
        self.show_question(index)

    def show_question(self, index):
        self.current_index = index
        self.question = question = self.state["questions"][index]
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
                field.textEdited.connect(lambda _: self.save())
            elif isinstance(field, QComboBox):
                field.currentIndexChanged.connect(lambda _: self.save())
            else:
                field.toggled.connect(lambda _: self.save())
        if self.state["submitted"]:
            result = self.state["results"][question["id"]]
            correct = result["grading"]["answers"] if result["grading"] else result["answers"]
            content.append("参考答案：" + "、".join(correct))
            content.extend(solution["content"] for solution in result["solutions"])
        self.content.markdown("\n\n".join(content))

    def submit(self):
        if self.session and self.state and not self.state["submitted"]:
            if QMessageBox.question(self, "交卷", "确认提交这份试卷？") == QMessageBox.StandardButton.Yes and self.save():
                self.service.state(self.session, submit=True)
                self.load(self.current_index)

    def update_clock(self):
        left = self.state["remaining"]
        self.clock.setText("已交卷" if self.state["submitted"] else f"剩余 {left // 60:02}:{left % 60:02}")

    def tick(self):
        if not self.session or not self.state or self.state["submitted"]:
            return
        current = self.service.state(self.session)
        if current["submitted"]:
            self.load(self.current_index)
        else:
            self.state["remaining"] = current["remaining"]
            self.update_clock()
