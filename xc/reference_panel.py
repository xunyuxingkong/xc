"""Search formulas and non-mathematical rules from the authoritative nodes."""
import sqlite3
from dataclasses import replace

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton,
    QSplitter, QVBoxLayout, QWidget,
)

from .ui_common import ROLE, placeholder, section_label
from .rich_text import RichText
from .learning.catalog import LearningCatalog
from .learning.scope import LearningScope

KINDS = {"formula": "公式", "rule": "规则"}


class ReferencePanel(QWidget):
    PAGE_SIZE = 50

    def __init__(self, repo, module, drafts, open_node, training):
        super().__init__()
        self.repo, self.module, self.drafts, self.open_node = repo, module, drafts, open_node
        self.training = training
        self.catalog = LearningCatalog(repo)
        self.scope = None
        self.snapshot = None
        self.page = 0
        self.search = QLineEdit()
        self.search.setPlaceholderText('搜索公式、规则、条件或知识点')
        self.search.setClearButtonEnabled(True)
        # Debounce typing only; kind/range/favorites stay immediate.
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(180)
        self._search_timer.timeout.connect(self.reset_page)
        self.search.textChanged.connect(lambda *_: self._search_timer.start())
        self.kind = QComboBox()
        self.kind.addItem("全部类型", None)
        for key, label in KINDS.items():
            self.kind.addItem(label, key)
        self.kind.currentIndexChanged.connect(self.reset_page)
        self.range = QComboBox()
        self.range.setAccessibleName("速查范围")
        self.range.currentIndexChanged.connect(self.reset_page)
        self.update_ranges()
        self.only_favorites = QCheckBox('只看收藏')
        self.only_favorites.toggled.connect(self.reset_page)
        self.listing = QListWidget()
        self.listing.setUniformItemSizes(True)
        self.listing.currentItemChanged.connect(self.show_item)
        self.listing.itemActivated.connect(self.follow)
        left = QFrame()
        left.setObjectName("PaneCard")
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(16, 14, 16, 14)
        left_layout.setSpacing(8)
        left_layout.addWidget(self.search)
        filters = QHBoxLayout()
        filters.addWidget(self.range, 1)
        filters.addWidget(self.kind)
        left_layout.addLayout(filters)
        left_layout.addWidget(self.only_favorites)
        left_layout.addWidget(self.listing)
        pagination = QHBoxLayout()
        self.previous = QPushButton("上一页")
        self.next = QPushButton("下一页")
        self.page_label = QLabel()
        for widget in (self.previous, self.page_label, self.next):
            pagination.addWidget(widget)
        self.previous.clicked.connect(lambda: self.move_page(-1))
        self.next.clicked.connect(lambda: self.move_page(1))
        left_layout.addLayout(pagination)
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
        right = QFrame()
        right.setObjectName("PaneCard")
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(18, 14, 18, 14)
        right_layout.setSpacing(10)
        right_layout.addWidget(section_label('公式与规则详情'))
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

    def set_context(self, snapshot, scope):
        if scope != self.scope:
            self.page = 0
            self.scope = scope
            self.update_ranges()
        self.snapshot = snapshot
        self.reload()

    def update_ranges(self):
        self.range.blockSignals(True)
        self.range.clear()
        self.range.addItem("当前范围", "current")
        if self.scope:
            if self.scope.chapter_id and self.scope.node_id:
                self.range.addItem("整个章节", "chapter")
            if self.scope.model_id and self.scope.node_id:
                self.range.addItem("同一模型", "model")
            if self.scope.category_id and (self.scope.model_id or self.scope.chapter_id):
                self.range.addItem("同一分类", "category")
            if any((self.scope.curriculum_id, self.scope.category_id, self.scope.chapter_id, self.scope.node_id)):
                self.range.addItem("整个模块", "module")
        self.range.blockSignals(False)

    def selected_scope(self):
        scope = self.scope or LearningScope(module=self.module(), drafts=self.drafts())
        mode = self.range.currentData()
        if mode == "chapter":
            return replace(scope, node_id=None, category_id=None, model_id=None)
        if mode == "model":
            return replace(scope, node_id=None, chapter_id=None, curriculum_id=None)
        if mode == "category":
            return replace(scope, node_id=None, model_id=None, chapter_id=None, curriculum_id=None)
        if mode == "module":
            return LearningScope(module=scope.module, drafts=scope.drafts)
        return scope

    def reset_page(self, *_):
        self.page = 0
        self.reload()

    def move_page(self, delta):
        self.page = max(0, self.page + delta)
        self.reload()

    def reload(self, *_):
        scope = self.selected_scope()
        snapshot = self.snapshot or self.catalog.snapshot()
        query = self.search.text().strip()
        favorites = None
        if self.only_favorites.isChecked():
            favorites = {(key, identifier) for label, identifier in self.training.favorite_reference_ids()
                         for key, name in KINDS.items() if name == label}
        arguments = dict(kind=self.kind.currentData(), favorites=favorites, limit=self.PAGE_SIZE)
        result = snapshot.reference_page(scope, query, offset=self.page * self.PAGE_SIZE, **arguments)
        pages = max(1, (result["total"] + self.PAGE_SIZE - 1) // self.PAGE_SIZE)
        if self.page >= pages:
            self.page = pages - 1
            result = snapshot.reference_page(scope, query, offset=self.page * self.PAGE_SIZE, **arguments)
        self.previous.setEnabled(self.page > 0)
        self.next.setEnabled(self.page + 1 < pages)
        self.page_label.setText(f"{self.page + 1}/{pages} · {result['total']} 项")
        old = self.listing.currentItem()
        selected_id = old.data(ROLE)["record"]["id"] if old and old.data(ROLE) else None
        self.listing.blockSignals(True)
        self.listing.clear()
        selected = None
        for row in result["rows"]:
            record = row["reference"]
            kind = KINDS[row["kind"]]
            title = record.get("name") or record.get("title") or record["id"]
            suffix = " · 待审核" if row["status"] != "published" else ""
            item = QListWidgetItem(f"{kind} · {title}{suffix}", self.listing)
            item.setData(ROLE, dict(node_id=row["node_id"], node_title=row["node_title"], kind=kind, record=record))
            if record["id"] == selected_id:
                selected = item
        if self.listing.count():
            self.listing.setCurrentItem(selected or self.listing.item(0))
        else:
            self.listing.addItem(placeholder("当前范围没有可显示的公式或规则。"))
        self.listing.blockSignals(False)
        self.show_item(self.listing.currentItem())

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
        if record.get("variables"):
            variables = []
            for variable in record["variables"]:
                qualifiers = [value for value in (variable.get("unit"), variable.get("domain")) if value]
                label = f"- {variable['symbol']}：{variable['meaning']}"
                variables.append(label + (" · " + " · ".join(qualifiers) if qualifiers else ""))
            content += "\n\n变量\n" + "\n".join(variables)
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
