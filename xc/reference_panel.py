"""Search formulas and non-mathematical rules from the authoritative nodes."""
import sqlite3

from PySide6.QtWidgets import (
    QApplication, QCheckBox, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton,
    QSplitter, QVBoxLayout, QWidget,
)

from .desktop import ROLE, placeholder
from .rich_text import RichText


class ReferencePanel(QWidget):
    def __init__(self, repo, module, drafts, open_node, training):
        super().__init__()
        self.repo, self.module, self.drafts, self.open_node = repo, module, drafts, open_node
        self.training = training
        self.search = QLineEdit()
        self.search.setPlaceholderText('搜索公式、规则、条件或知识点')
        self.search.textChanged.connect(self.reload)
        self.only_favorites = QCheckBox('只看收藏')
        self.only_favorites.toggled.connect(self.reload)
        self.listing = QListWidget()
        self.listing.currentItemChanged.connect(self.show_item)
        self.listing.itemActivated.connect(self.follow)
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.addWidget(self.search)
        left_layout.addWidget(self.only_favorites)
        left_layout.addWidget(self.listing)
        self.details = RichText()
        self.copy = QPushButton('复制公式 / 规则')
        self.copy.setEnabled(False)
        self.copy.clicked.connect(self.copy_current)
        self.open = QPushButton('打开对应知识')
        self.open.setEnabled(False)
        self.open.clicked.connect(self.follow)
        self.favorite = QCheckBox('收藏')
        self.favorite.setEnabled(False)
        self.favorite.toggled.connect(self.favorite_changed)
        controls = QHBoxLayout()
        controls.addWidget(self.copy)
        controls.addWidget(self.open)
        controls.addWidget(self.favorite)
        controls.addStretch()
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.addWidget(QLabel('公式与规则详情'))
        right_layout.addWidget(self.details)
        right_layout.addLayout(controls)
        split = QSplitter()
        split.addWidget(left)
        split.addWidget(right)
        split.setSizes([340, 700])
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(split)
        self.reload()

    def reload(self, *_):
        query = self.search.text().strip().casefold()
        favorites = self.training.favorite_reference_ids()
        nodes = self.repo.search('node', self.search.text(), self.module(), drafts=self.drafts(), limit=-1)
        self.listing.clear()
        for node in nodes:
            meta = node['meta']
            node_match = not query or any(query in value.casefold() for value in
                                           [meta['id'], meta['title'], *meta.get('aliases', []),
                                            *meta.get('keywords', [])])
            for kind, records in (('公式', meta.get('formulas', [])), ('规则', meta.get('rules', []))):
                for record in records:
                    if self.only_favorites.isChecked() and (kind, record['id']) not in favorites:
                        continue
                    text = ' '.join([record.get('id', ''), record.get('name', ''), record.get('title', ''),
                                     record.get('latex', ''), record.get('statement', ''),
                                     *record.get('conditions', []), *record.get('exceptions', [])])
                    if not node_match and query not in text.casefold():
                        continue
                    title = record.get('name') or record.get('title') or record['id']
                    suffix = ' · 待审核' if meta['status'] != 'published' else ''
                    item = QListWidgetItem(f"{kind} · {title}{suffix}", self.listing)
                    item.setData(ROLE, {'node_id': meta['id'], 'node_title': meta['title'],
                                        'kind': kind, 'record': record})
        if self.listing.count():
            self.listing.setCurrentRow(0)
        else:
            self.listing.addItem(placeholder('当前条件下没有可显示的公式或规则。'))
            self.show_item(None)

    def show_item(self, item, *_):
        entry = item.data(ROLE) if item else None
        self.copy.setEnabled(bool(entry))
        self.open.setEnabled(bool(entry))
        self.favorite.setEnabled(bool(entry))
        self.favorite.blockSignals(True)
        self.favorite.setChecked(bool(entry and (entry['kind'], entry['record']['id']) in self.training.favorite_reference_ids()))
        self.favorite.blockSignals(False)
        if not entry:
            self.details.setPlainText('可切换模块或搜索条件；草稿需开启待审核内容预览。')
            return
        record = entry['record']
        text = record.get('latex') or record.get('statement', '')
        if record.get('latex'):
            text = '$$\n' + text + '\n$$'
        conditions = '\n'.join('- ' + item for item in record.get('conditions', [])) or '未提供'
        exceptions = '\n'.join('- ' + item for item in record.get('exceptions', []))
        content = f"{entry['node_title']}\n{record['id']}\n\n{text}\n\n适用条件\n{conditions}"
        if exceptions:
            content += '\n\n边界或例外\n' + exceptions
        self.details.markdown(content)

    def copy_current(self):
        item = self.listing.currentItem()
        entry = item.data(ROLE) if item else None
        if entry:
            record = entry['record']
            QApplication.clipboard().setText(record.get('latex') or record.get('statement', ''))

    def follow(self, *_):
        item = self.listing.currentItem()
        entry = item.data(ROLE) if item else None
        if entry:
            self.open_node(entry['node_id'])

    def favorite_changed(self, checked):
        item = self.listing.currentItem()
        entry = item.data(ROLE) if item else None
        if not entry:
            return
        try:
            self.training.set_reference_favorite(entry['kind'], entry['record']['id'], checked)
            if self.only_favorites.isChecked():
                self.reload()
        except (OSError, ValueError, sqlite3.Error) as error:
            self.favorite.blockSignals(True)
            self.favorite.setChecked(not checked)
            self.favorite.blockSignals(False)
            self.details.setPlainText(f'收藏保存失败：{error}')
