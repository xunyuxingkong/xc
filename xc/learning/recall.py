"""Active recall using the existing scheduling service and reference IDs."""
import sqlite3

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (QCheckBox, QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
                               QMessageBox, QPushButton, QSplitter, QVBoxLayout, QWidget)

from ..rich_text import RichText
from ..ui_common import ROLE, placeholder
from .catalog import LearningCatalog
from .scope import LearningScope


class MemoryCardPanel(QWidget):
    def __init__(self, repo, training, module, drafts, *, settings=None, open_node=None):
        super().__init__()
        self.catalog, self.training, self.module, self.drafts = LearningCatalog(repo), training, module, drafts
        self.settings, self.open_node = settings, open_node
        self.scope = self.snapshot = None
        self.known_versions = {}
        self.changed_cards = set()
        page = self
        self.card_list = QListWidget()
        self.card_list.setUniformItemSizes(True)
        self.card_list.currentItemChanged.connect(self.show_memory_card)
        self.card_due_only = QCheckBox('只看新卡和到期卡')
        self.card_due_only.setChecked(settings.value("learning/recall/due", True, type=bool) if settings else True)
        self.card_due_only.toggled.connect(self.reload_memory_cards)
        left = QFrame()
        left.setObjectName("PaneCard")
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(16, 14, 16, 14)
        left_layout.setSpacing(8)
        self.all_module = QCheckBox("整个模块")
        self.all_module.setVisible(settings is not None)
        self.all_module.setChecked(settings.value("learning/recall/module", False, type=bool) if settings else False)
        self.all_module.toggled.connect(self.reload_memory_cards)
        if settings:
            self.card_due_only.toggled.connect(lambda value: settings.setValue("learning/recall/due", value))
            self.all_module.toggled.connect(lambda value: settings.setValue("learning/recall/module", value))
        left_layout.addWidget(self.all_module)
        left_layout.addWidget(self.card_due_only)
        left_layout.addWidget(self.card_list)

        self.card_title = QLabel('选择公式或规则卡')
        self.card_title.setTextFormat(Qt.TextFormat.PlainText)
        self.card_title.setObjectName('PageTitle')
        self.card_prompt = QLabel('先尝试回忆，再点击「显示答案」')
        self.card_prompt.setTextFormat(Qt.TextFormat.PlainText)
        self.card_prompt.setWordWrap(True)
        self.card_answer = RichText()
        self.card_answer.setVisible(False)
        self.card_status = QLabel()
        self.card_status.setWordWrap(True)
        self.reveal_card = QPushButton('显示答案')
        self.reveal_card.clicked.connect(self.reveal_memory_card)
        self.again_card = QPushButton('没想起来')
        self.again_card.clicked.connect(lambda: self.rate_memory_card(False))
        self.remembered_card = QPushButton('想起来了')
        self.remembered_card.setProperty('variant', 'primary')
        self.remembered_card.clicked.connect(lambda: self.rate_memory_card(True))
        self.again_card.setEnabled(False)
        self.remembered_card.setEnabled(False)
        actions = QHBoxLayout()
        actions.addWidget(self.reveal_card)
        actions.addWidget(self.again_card)
        actions.addWidget(self.remembered_card)
        if self.open_node:
            self.open_source = QPushButton("打开原知识")
            self.open_source.clicked.connect(self.follow_source)
            actions.addWidget(self.open_source)
        actions.addStretch()
        right = QFrame()
        right.setObjectName("PaneCard")
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(20, 16, 20, 16)
        right_layout.setSpacing(10)
        right_layout.addWidget(self.card_title)
        right_layout.addWidget(self.card_prompt)
        right_layout.addWidget(self.card_answer, 1)
        right_layout.addWidget(self.card_status)
        right_layout.addLayout(actions)

        split = QSplitter()
        split.addWidget(left)
        split.addWidget(right)
        split.setSizes([360, 680])
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(split)
        self.reload_memory_cards()

    def set_context(self, snapshot, scope):
        self.snapshot, self.scope = snapshot, scope
        self.reload_memory_cards()

    def follow_source(self):
        item = self.card_list.currentItem()
        entry = item.data(ROLE) if item else None
        if entry:
            self.open_node(entry["node_id"])

    def hideEvent(self, event):
        self.show_memory_card(self.card_list.currentItem())
        super().hideEvent(event)

    def reload_memory_cards(self, *_):
        selected = self.card_list.currentItem()
        selected_key = selected.data(ROLE) if selected else None
        self.card_list.clear()
        states = self.training.memory_card_states()
        today = QDate.currentDate().toString(Qt.DateFormat.ISODate)
        entries = []
        scope = self.scope or LearningScope(module=self.module(), drafts=self.drafts())
        if self.all_module.isChecked():
            scope = LearningScope(module=scope.module, drafts=scope.drafts)
        snapshot = self.snapshot or self.catalog.snapshot()
        for node in snapshot.nodes(scope):
            meta = node['meta']
            for kind, records in (('formula', meta.get('formulas', [])), ('rule', meta.get('rules', []))):
                for record in records:
                    identifier = record.get('id')
                    if not identifier:
                        continue
                    key = kind, identifier
                    revision = meta['version'], record
                    if key in self.known_versions and self.known_versions[key] != revision:
                        self.changed_cards.add(key)
                    self.known_versions[key] = revision
                    state = states.get((kind, identifier))
                    due = state['due'] if state else None
                    if self.card_due_only.isChecked() and due and due > today and key not in self.changed_cards:
                        continue
                    title = record.get('name') or record.get('title') or identifier
                    entries.append((due or '', title.casefold(), kind, identifier, meta, record, state))
        entries.sort(key=lambda entry: (entry[0] > today if entry[0] else False, entry[0], entry[1], entry[3]))
        for _, _, kind, identifier, meta, record, state in entries:
            title = record.get('name') or record.get('title') or identifier
            if (kind, identifier) in self.changed_cards:
                status = '知识已更新'
            elif state is None:
                status = '新卡'
            elif state['due'] <= today:
                status = '到期'
            else:
                status = f"下次 {state['due']}"
            item = QListWidgetItem(f"{'公式' if kind == 'formula' else '规则'} · {title} · {status}",
                                   self.card_list)
            prompts = meta.get("learning", {}).get("recall_prompts", [])
            prompt = next((entry["prompt"] for entry in prompts if entry["reference_id"] == identifier), None)
            item.setData(ROLE, {'prompt': prompt, 'status': meta['status'], 'version': meta['version'], 'kind': kind, 'id': identifier, 'node_id': meta['id'],
                                'node_title': meta['title'], 'record': record, 'state': state})
            if selected_key and (kind, identifier) == (selected_key['kind'], selected_key['id']):
                self.card_list.setCurrentItem(item)
        if self.card_list.count():
            if self.card_list.currentItem() is None:
                self.card_list.setCurrentRow(0)
        else:
            self.card_list.addItem(placeholder('当前范围没有可复习的公式或规则。'))
            self.show_memory_card(None)

    def show_memory_card(self, item, *_):
        entry = item.data(ROLE) if item else None
        self.card_revealed = False
        self.card_answer.setVisible(False)
        self.card_answer.setPlainText('')
        self.again_card.setEnabled(False)
        self.remembered_card.setEnabled(False)
        self.reveal_card.setEnabled(bool(entry))
        if self.open_node:
            self.open_source.setEnabled(bool(entry))
        self.card_status.setText('')
        if not entry:
            self.card_title.setText('选择一张公式或规则卡')
            self.card_prompt.setText('先尝试主动回忆，再显示原知识内容。')
            return
        record = entry['record']
        title = record.get('name') or record.get('title') or entry['id']
        self.card_title.setText(f"{entry['node_title']} · {title}")
        self.card_prompt.setText(entry["prompt"] or f"{'公式' if entry['kind'] == 'formula' else '规则'}：请先尝试回忆核心表达、适用条件和边界。")
        state = entry['state']
        prefix = f"知识修订 {entry['version']} · " + ("待审核 · " if entry["status"] != "published" else "")
        if (entry["kind"], entry["id"]) in self.changed_cards:
            prefix += "知识已更新，建议重新复习 · "
        self.card_status.setText(prefix + (f"引用 {entry['id']} · 已复习 {state['review_count']} 次 · 下次 {state['due']}"
                                 if state else f"引用 {entry['id']} · 尚未复习"))

    def reveal_memory_card(self):
        item = self.card_list.currentItem()
        entry = item.data(ROLE) if item else None
        if not entry:
            return
        record = entry['record']
        lines = []
        if record.get('latex'):
            lines.append('$$\n' + record['latex'] + '\n$$')
        if record.get('statement'):
            lines.append(record['statement'])
        if record.get('conditions'):
            lines.append('**适用条件**\n' + '\n'.join('- ' + text for text in record['conditions']))
        if record.get('exceptions'):
            lines.append('**边界或例外**\n' + '\n'.join('- ' + text for text in record['exceptions']))
        self.card_answer.markdown('\n\n'.join(lines) or '此条公式或规则没有可展示的表达式。')
        self.card_revealed = True
        self.card_answer.setVisible(True)
        self.reveal_card.setEnabled(False)
        self.again_card.setEnabled(True)
        self.remembered_card.setEnabled(True)

    def rate_memory_card(self, remembered):
        item = self.card_list.currentItem()
        entry = item.data(ROLE) if item else None
        if not entry or not self.card_revealed:
            return
        try:
            days = self.training.review_memory_card(entry['kind'], entry['id'], remembered)
            self.changed_cards.discard((entry['kind'], entry['id']))
            self.reload_memory_cards()
            self.card_status.setText(f"已记录。按当前本地复习间隔，下次复习在 {days} 天后。")
        except (OSError, ValueError, sqlite3.Error) as error:
            QMessageBox.warning(self, '无法保存记忆卡进度', str(error))
