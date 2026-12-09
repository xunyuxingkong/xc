"""Local attempt history, mistakes, review schedule and descriptive statistics."""
from PySide6.QtWidgets import (
    QHBoxLayout, QInputDialog, QLabel, QListWidget, QListWidgetItem, QPushButton,
    QTabWidget, QVBoxLayout, QWidget,
)

from scripts.catalog import MODULES
from .desktop import ROLE, placeholder


class LearningPanel(QWidget):
    def __init__(self, practice, module, drafts):
        super().__init__()
        self.practice, self.module, self.drafts = practice, module, drafts
        self.training = practice.training
        self.history = QListWidget()
        self.reviews = QListWidget()
        self.stats = QLabel()
        self.stats.setObjectName("Caption")
        self.stats.setWordWrap(True)
        panel = QWidget()
        controls = QHBoxLayout()
        for label, action in (("编辑错因", self.reason), ("重做", self.retry),
                              ("复习已掌握", lambda: self.update_review(True)),
                              ("仍需复习", lambda: self.update_review(False))):
            button = QPushButton(label)
            button.clicked.connect(action)
            controls.addWidget(button)
        left = QVBoxLayout(panel)
        left.addWidget(self.reviews)
        left.addLayout(controls)
        tabs = QTabWidget()
        tabs.setObjectName("InnerTabs")
        tabs.addTab(self.history, "作答历史")
        tabs.addTab(panel, "错题与复习")
        summary = QWidget()
        QVBoxLayout(summary).addWidget(self.stats)
        tabs.addTab(summary, "学习统计")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        layout.addWidget(tabs)
        reload = QPushButton("刷新")
        reload.clicked.connect(self.reload)
        footer = QHBoxLayout()
        footer.addStretch()
        footer.addWidget(reload)
        layout.addLayout(footer)

    def reload(self):
        module, drafts = self.module(), self.drafts()
        self.history.clear()
        for row in self.training.history():
            if row["module"] == module and (drafts or row["status"] == "published"):
                result = "正确" if row["correct"] else "错误"
                self.history.addItem(f"{row['submitted_at']} UTC · {row['question_id']} · {result} · {row['elapsed_ms']/1000:.1f} 秒")
        for question_id, data in self.training.legacy_history():
            q = self.practice.repo.get("question", question_id, drafts=drafts)
            if q and q["module"] == module:
                answer = data["answer"] or "未答"
                self.history.addItem(f"旧网页 · {question_id} · {answer} · 题目版本未确认")
        self.reviews.clear()
        for row in self.training.review_items(drafts=drafts):
            if row["module"] == module:
                item = QListWidgetItem(f"{row['due']} · {row['question_id']} · {row['reason'] or '未记录错因'}", self.reviews)
                item.setData(ROLE, row)
        if not self.history.count():
            self.history.addItem(placeholder("完成一次专项训练后，作答记录会显示在这里。"))
        if not self.reviews.count():
            self.reviews.addItem(placeholder("暂无待复习题目。答错的题会自动进入复习计划。"))
        items = self.training.statistics(module=module, drafts=drafts).get(module)
        label = MODULES[module][0]
        if not items:
            self.stats.setText(f"{label}暂无可统计的已提交作答。")
            return
        self.stats.setText(f"{label}\n已做不同题目 {items['questions']} 道，累计作答时间 {items['elapsed_ms']/1000:.1f} 秒\n"
                           f"首次正确 {items['first_correct']}/{items['first']}，重做正确 {items['repeat_correct']}/{items['repeat']}。")

    def row(self):
        item = self.reviews.currentItem()
        return item.data(ROLE) if item else None

    def reason(self):
        row = self.row()
        if row:
            value, accepted = QInputDialog.getText(self, "录入错因", "错因或笔记", text=row["reason"])
            if accepted:
                self.training.set_reason(row["attempt_id"], value)
                self.reload()

    def retry(self):
        row = self.row()
        if row:
            for index in range(self.practice.questions.count()):
                item = self.practice.questions.item(index)
                if item.data(ROLE) == row["question_id"]:
                    self.practice.questions.setCurrentItem(item)
                    self.practice.open_question(item, retry=True)
                    self.window().tabs.setCurrentWidget(self.practice)
                    return

    def update_review(self, correct):
        row = self.row()
        if row:
            self.training.review(row["attempt_id"], correct)
            self.reload()
