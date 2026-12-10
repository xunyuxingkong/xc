"""Local relationship view derived only from indexed knowledge links."""
import math

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QBrush, QColor, QPen
from PySide6.QtWidgets import (
    QGraphicsSimpleTextItem, QGraphicsView, QGraphicsScene, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QPushButton, QSplitter, QVBoxLayout, QWidget,
)

from .desktop import ROLE, placeholder


class GraphView(QGraphicsView):
    activated = Signal(str)

    def mouseDoubleClickEvent(self, event):
        item = self.itemAt(event.position().toPoint())
        while item and not item.data(0):
            item = item.parentItem()
        if item and item.data(0):
            self.activated.emit(str(item.data(0)))
        else:
            super().mouseDoubleClickEvent(event)


class GraphPanel(QWidget):
    LIMIT = 24

    def __init__(self, repo, module, drafts, open_node):
        super().__init__()
        self.repo, self.module, self.drafts, self.open_node = repo, module, drafts, open_node
        self.search = QLineEdit()
        self.search.setPlaceholderText('搜索知识点')
        self.search.textChanged.connect(self.reload)
        self.nodes = QListWidget()
        self.nodes.currentItemChanged.connect(self.show_graph)
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.addWidget(self.search)
        left_layout.addWidget(self.nodes)
        self.scene = QGraphicsScene(self)
        self.view = GraphView(self.scene)
        self.view.activated.connect(self.open_node)
        self.neighbors = QListWidget()
        self.neighbors.itemActivated.connect(self.follow_neighbor)
        self.description = QLabel()
        self.description.setWordWrap(True)
        zoom_in = QPushButton('放大')
        zoom_in.clicked.connect(lambda: self.view.scale(1.2, 1.2))
        zoom_out = QPushButton('缩小')
        zoom_out.clicked.connect(lambda: self.view.scale(1 / 1.2, 1 / 1.2))
        open_button = QPushButton('打开选中知识')
        open_button.clicked.connect(self.follow_neighbor)
        controls = QHBoxLayout()
        controls.addWidget(zoom_in)
        controls.addWidget(zoom_out)
        controls.addWidget(open_button)
        controls.addStretch()
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.addWidget(self.description)
        right_layout.addWidget(self.view, 3)
        right_layout.addWidget(self.neighbors, 1)
        right_layout.addLayout(controls)
        split = QSplitter()
        split.addWidget(left)
        split.addWidget(right)
        split.setSizes([300, 740])
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(split)
        self.reload()

    def reload(self, *_):
        selected = self.nodes.currentItem()
        selected_id = selected.data(ROLE) if selected else None
        self.nodes.clear()
        chosen = None
        for node in self.repo.search('node', self.search.text(), self.module(), drafts=self.drafts(), limit=-1):
            meta = node['meta']
            label = meta['title'] + (' · 待审核' if meta['status'] != 'published' else '')
            item = QListWidgetItem(label, self.nodes)
            item.setData(ROLE, meta['id'])
            if meta['id'] == selected_id:
                chosen = item
        if self.nodes.count():
            self.nodes.setCurrentItem(chosen or self.nodes.item(0))
        else:
            self.nodes.addItem(placeholder('当前条件下没有可用知识。'))
            self.show_graph(None)

    def show_graph(self, item, *_):
        self.scene.clear()
        self.neighbors.clear()
        identifier = item.data(ROLE) if item else None
        center = self.repo.get('node', identifier, drafts=self.drafts()) if identifier else None
        if not center:
            self.description.setText('选择知识点后查看其关联和反向链接。')
            return
        forward, backward = self.repo.links(identifier, drafts=self.drafts())
        ids = sorted((set(forward) | set(backward)) - {identifier})
        shown = ids[:self.LIMIT]
        self.description.setText(f"{center['meta']['title']} · {len(ids)} 个关联节点"
                                 + (f'，图中显示前 {self.LIMIT} 个' if len(ids) > self.LIMIT else '')
                                 + '。双击图中节点可打开知识。')
        for other in ids:
            node = self.repo.get('node', other, drafts=self.drafts())
            if not node:
                continue
            direction = '双向' if other in forward and other in backward else '关联' if other in forward else '反向'
            row = QListWidgetItem(f"{direction} · {node['meta']['title']}", self.neighbors)
            row.setData(ROLE, other)
        self._node(identifier, center['meta']['title'], 0, 0, True)
        for index, other in enumerate(shown):
            node = self.repo.get('node', other, drafts=self.drafts())
            if not node:
                continue
            angle = 2 * math.pi * index / max(1, len(shown))
            x, y = 300 * math.cos(angle), 190 * math.sin(angle)
            line = self.scene.addLine(0, 0, x, y, QPen(QColor('#8a9ca9'), 1.5))
            line.setZValue(-1)
            self._node(other, node['meta']['title'], x, y, False)
        self.view.fitInView(self.scene.itemsBoundingRect().adjusted(-30, -30, 30, 30), Qt.AspectRatioMode.KeepAspectRatio)

    def _node(self, identifier, title, x, y, central):
        display = title if len(title) <= 14 else title[:13] + '…'
        text = QGraphicsSimpleTextItem(display)
        size = text.boundingRect()
        rectangle = self.scene.addRect(-size.width() / 2 - 9, -size.height() / 2 - 6,
                                       size.width() + 18, size.height() + 12,
                                       QPen(QColor('#395a72')), QBrush(QColor('#dcecf5' if central else '#f5f9fb')))
        rectangle.setPos(x, y)
        rectangle.setData(0, identifier)
        rectangle.setToolTip(title + '\n' + identifier)
        text.setParentItem(rectangle)
        text.setBrush(QBrush(QColor('#173448')))
        text.setPos(-size.width() / 2, -size.height() / 2)

    def follow_neighbor(self, *_):
        item = self.neighbors.currentItem()
        identifier = item.data(ROLE) if item else None
        if identifier:
            self.open_node(identifier)
