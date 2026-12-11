"""Inspect and explicitly approve staged file changes."""
import json

from PySide6.QtWidgets import (
    QFileDialog, QHBoxLayout, QInputDialog, QLabel, QListWidget, QListWidgetItem,
    QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget,
)

from .ui_common import ROLE, placeholder
from .proposals import ProposalService
from .file_transactions import RelocatedTransaction, inspect as inspect_transaction, pending, rollback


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
        actions = QHBoxLayout()
        actions.setContentsMargins(0, 0, 0, 0)
        actions.setSpacing(8)
        for label, action in (("导入提案", self.stage), ("审核写入", self.approve),
                              ("退回", self.reject), ("恢复中断事务", self.recover),
                              ("核对中断提案", self.reconcile)):
            button = QPushButton(label)
            if label == "审核写入":
                button.setProperty("variant", "primary")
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
                label = {"draft": "待审核", "applying": "写入待核对", "approved": "已写入", "rejected": "已退回"}[proposal["status"]]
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
            except (OSError, ValueError, RuntimeError) as error:
                self.reload()
                self.status.setText(str(error))
                self.window().refresh_recovery_notice()

    def reject(self):
        item = self.requests.currentItem()
        if item:
            try:
                self.service.reject(item.data(ROLE))
                self.reload()
            except (OSError, ValueError) as error:
                self.status.setText(str(error))

    def recover(self):
        directory = self.service.directory.parent / 'file-transactions'
        transactions = pending(directory)
        if not transactions:
            self.status.setText('没有未完成的文件事务。')
            return
        choices = [identifier for identifier, _ in transactions]
        selected, accepted = QInputDialog.getItem(self, '恢复中断事务', '选择需要检查的事务：', choices, editable=False)
        if not accepted:
            return
        try:
            relocated = False
            try:
                _, entries = inspect_transaction(self.service.root, directory, selected)
            except RelocatedTransaction as error:
                message = f'{error}\n是否在当前资料目录预览恢复？此步骤不会写入文件。'
                if QMessageBox.question(self, '恢复目录不同', message) != QMessageBox.StandardButton.Yes:
                    return
                relocated = True
                _, entries = inspect_transaction(self.service.root, directory, selected, allow_relocation=True)
            labels = {'original': '原始状态', 'changed_by_transaction': '可恢复', 'conflict': '外部修改，保留'}
            lines = [f'{name}：{labels[state]}' for name, state, _, _ in entries]
            description = '\n'.join(lines[:40])
            if len(lines) > 40:
                description += f'\n另有 {len(lines) - 40} 个文件。'
            if QMessageBox.question(self, '确认恢复', f'{description}\n\n恢复可回滚文件？外部修改将保留，冲突需人工核对。') != QMessageBox.StandardButton.Yes:
                return
            conflicts = rollback(self.service.root, directory, selected, allow_relocation=relocated)
            self.status.setText('仍需人工核对：' + '、'.join(conflicts) if conflicts else '事务已回滚。')
            self.window().refresh_recovery_notice()
            self.window().refresh()
        except (OSError, ValueError, KeyError, TypeError) as error:
            self.status.setText(f'无法恢复事务：{error}')

    def reconcile(self):
        try:
            choices = [item['id'] for item in self.service.records() if item['status'] == 'applying']
            if not choices:
                self.status.setText('没有状态待核对的提案。')
                return
            selected, accepted = QInputDialog.getItem(self, '核对中断提案', '选择需要核对的提案：', choices, editable=False)
            if not accepted:
                return
            state = self.service.reconciliation(selected)
            label = '待审核' if state == 'draft' else '已写入'
            if QMessageBox.question(self, '确认提案状态', f'文件状态对应「{label}」。确认更新提案状态？') != QMessageBox.StandardButton.Yes:
                return
            self.service.reconcile(selected)
            self.reload()
            self.status.setText(f'提案状态已更新为「{label}」。')
            self.window().refresh_recovery_notice()
        except (OSError, ValueError, KeyError, TypeError) as error:
            self.status.setText(f'无法核对提案：{error}')
