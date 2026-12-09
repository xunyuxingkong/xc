"""Inspect and explicitly approve staged file changes."""
import json

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal
from PySide6.QtWidgets import (
    QFileDialog, QHBoxLayout, QInputDialog, QLabel, QListWidget, QListWidgetItem,
    QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget,
)

from .ai_provider import suggest
from .desktop import ROLE, placeholder
from .proposals import ProposalService


class SuggestionSignals(QObject):
    done = Signal(object)


class SuggestionJob(QRunnable):
    def __init__(self, text, candidates):
        super().__init__()
        self.text, self.candidates = text, candidates
        self.signals = SuggestionSignals()

    def run(self):
        try:
            self.signals.done.emit(suggest(self.text, self.candidates))
        except (ValueError, KeyError, IndexError, TypeError, OSError) as error:
            self.signals.done.emit(str(error))


class ReviewPanel(QWidget):
    def __init__(self, root, data, repository):
        super().__init__()
        self.service = ProposalService(root, data / "review-queue")
        self.repo = repository
        self.requests = QListWidget()
        self.requests.currentItemChanged.connect(self.inspect)
        self.content = QPlainTextEdit()
        self.content.setReadOnly(True)
        self.status = QLabel("导入提案后可预览差异，确认审核后写入资料文件。")
        self.status.setObjectName("Caption")
        self.status.setWordWrap(True)
        self.job = None
        actions = QHBoxLayout()
        actions.setContentsMargins(0, 0, 0, 0)
        actions.setSpacing(8)
        for label, action in (("导入提案", self.stage), ("审核写入", self.approve),
                              ("退回", self.reject), ("请求 AI 建议", self.ai)):
            button = QPushButton(label)
            if label == "审核写入":
                button.setProperty("variant", "primary")
            elif label == "请求 AI 建议":
                button.setProperty("variant", "ghost")
            actions.addWidget(button)
            button.clicked.connect(action)
        actions.addStretch()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        layout.addLayout(actions)
        layout.addWidget(self.requests, 1)
        layout.addWidget(self.content, 4)
        layout.addWidget(self.status)
        self.reload()

    def reload(self):
        self.requests.clear()
        try:
            for proposal in self.service.records():
                label = {"draft": "待审核", "approved": "已写入", "rejected": "已退回"}[proposal["status"]]
                item = QListWidgetItem(f"{label} · {proposal['title']}", self.requests)
                item.setData(ROLE, proposal["id"])
        except (OSError, ValueError, KeyError) as error:
            self.status.setText(f"提案列表读取失败：{error}")
        if not self.requests.count():
            self.requests.addItem(placeholder("暂无提案。点击「导入提案」载入 JSON 后在此审核。"))

    def stage(self):
        path, _ = QFileDialog.getOpenFileName(self, "导入提案 JSON", "", "JSON (*.json)")
        if path:
            try:
                with open(path, encoding="utf-8") as stream:
                    document = json.load(stream)
                self.service.stage(document["title"], document["files"])
                self.reload()
            except (OSError, ValueError, KeyError) as error:
                self.status.setText(f"无法导入提案：{error}")

    def inspect(self, item, *_):
        if not item or not item.data(ROLE):
            self.content.clear()
            return
        try:
            _, diff, errors = self.service.inspect(item.data(ROLE))
            self.content.setPlainText(("\n".join(errors) + "\n\n" if errors else "") + diff)
            self.status.setText("校验未通过，无法写入。" if errors else "请人工核对差异与来源。")
        except (OSError, ValueError) as error:
            self.content.setPlainText(str(error))

    def approve(self):
        item = self.requests.currentItem()
        if item and QMessageBox.question(self, "审核写入", "确认将选定提案写入资料文件？") == QMessageBox.StandardButton.Yes:
            try:
                self.service.approve(item.data(ROLE))
                self.reload()
                self.window().refresh()
            except (OSError, ValueError) as error:
                self.status.setText(str(error))

    def reject(self):
        item = self.requests.currentItem()
        if item:
            try:
                self.service.reject(item.data(ROLE))
                self.reload()
            except (OSError, ValueError) as error:
                self.status.setText(str(error))

    def ai(self):
        if self.job:
            return
        text, ok = QInputDialog.getMultiLineText(self, "AI 分析", "粘贴本次允许发送的题目文字")
        if not ok or not text.strip():
            return
        rows = self.repo.search("node", module=self.window().module.currentData(), limit=30)
        candidates = [dict(id=row["meta"]["id"], title=row["meta"]["title"]) for row in rows]
        if QMessageBox.question(self, "发送给已配置的 AI 服务",
                                f"发送刚输入的题目文字及本模块 {len(candidates)} 条已发布知识标题和 ID？") != QMessageBox.StandardButton.Yes:
            return
        self.job = SuggestionJob(text, candidates)
        self.job.signals.done.connect(self.ai_done)
        self.status.setText("等待 AI 建议…")
        QThreadPool.globalInstance().start(self.job)

    def ai_done(self, result):
        self.job = None
        if isinstance(result, str):
            self.status.setText(f"AI 请求失败：{result}")
        else:
            self.content.setPlainText(json.dumps(result, indent=2, ensure_ascii=False))
            self.status.setText("建议已返回，可人工整理成文件提案。")
