"""Local relationship view derived only from indexed knowledge links."""
import math

from collections import defaultdict
from dataclasses import replace
from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QPen, QPolygonF
from PySide6.QtWidgets import (
    QComboBox, QFrame, QGraphicsSimpleTextItem, QGraphicsView, QGraphicsScene, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QPushButton, QSplitter, QStackedWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from .ui_common import ROLE, placeholder
from .learning.relationships import LABELS, relationships
from .learning.scope import LearningScope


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
        self.snapshot = self.scope = None
        self.search = QLineEdit()
        self.search.setPlaceholderText('搜索知识点')
        self.search.textChanged.connect(self.reload)
        self.nodes = QListWidget()
        self.nodes.currentItemChanged.connect(self.show_graph)
        left = QFrame()
        left.setObjectName("PaneCard")
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(14, 12, 14, 12)
        left_layout.setSpacing(8)
        left_layout.addWidget(self.search)
        left_layout.addWidget(self.nodes)
        self.scene = QGraphicsScene(self)
        self.view = GraphView(self.scene)
        self.view.activated.connect(self.open_node)
        self.neighbors = QListWidget()
        self.neighbors.itemActivated.connect(self.follow_neighbor)
        self.description = QLabel()
        self.description.setWordWrap(True)
        self.mode = QComboBox()
        self.mode.addItems(["局部引用关系", "章节结构"])
        self.mode.currentIndexChanged.connect(self.switch_mode)
        self.edge_filter = QComboBox()
        self.edge_filter.addItem("全部关系", None)
        for kind, label in LABELS.items():
            self.edge_filter.addItem(label, kind)
        self.edge_filter.currentIndexChanged.connect(lambda: self.show_graph(self.nodes.currentItem()))
        self.structure = QTreeWidget()
        self.structure.setHeaderLabel("教材章节与可见知识")
        self.structure.itemActivated.connect(lambda item, _: self.open_node(item.data(0, ROLE)) if item.data(0, ROLE) else None)
        self.content = QStackedWidget()
        self.content.addWidget(self.view)
        self.content.addWidget(self.structure)
        self.view.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        zoom_in = QPushButton('放大')
        zoom_in.clicked.connect(lambda: self.view.scale(1.2, 1.2))
        zoom_out = QPushButton('缩小')
        zoom_out.clicked.connect(lambda: self.view.scale(1 / 1.2, 1 / 1.2))
        center_button = QPushButton("回到中心")
        center_button.clicked.connect(self.center_view)
        open_button = QPushButton('打开选中知识')
        open_button.clicked.connect(self.follow_neighbor)
        controls = QHBoxLayout()
        controls.addWidget(zoom_in)
        controls.addWidget(zoom_out)
        controls.addWidget(center_button)
        controls.addWidget(open_button)
        controls.addStretch()
        right = QFrame()
        right.setObjectName("PaneCard")
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(16, 14, 16, 14)
        right_layout.setSpacing(8)
        top_filters = QHBoxLayout()
        top_filters.setSpacing(8)
        top_filters.addWidget(self.mode, 1)
        top_filters.addWidget(self.edge_filter, 1)
        right_layout.addLayout(top_filters)
        right_layout.addWidget(self.description)
        right_layout.addWidget(self.content, 3)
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

    def set_context(self, snapshot, scope):
        self.snapshot, self.scope = snapshot, scope
        self.reload()

    def switch_mode(self, index):
        self.content.setCurrentIndex(index)
        self.edge_filter.setVisible(index == 0)
        self.neighbors.setVisible(index == 0)
        if index:
            self.show_structure()
        else:
            self.show_graph(self.nodes.currentItem())

    def show_structure(self):
        self.structure.clear()
        if self.snapshot is None:
            self.description.setText("从知识学习工作台选择范围后查看章节结构。")
            return
        scope = replace(self.scope, node_id=None, category_id=None, model_id=None)
        for book in self.snapshot.curricula(scope):
            root = QTreeWidgetItem(self.structure, [book["title"]])
            for chapter in book["chapters"]:
                if scope.chapter_id and chapter["id"] != scope.chapter_id:
                    continue
                row = QTreeWidgetItem(root, [chapter["title"]])
                for node in self.snapshot.nodes(replace(scope, chapter_id=chapter["id"], curriculum_id=book["id"])):
                    meta = node["meta"]
                    item = QTreeWidgetItem(row, [meta["title"]])
                    item.setData(0, ROLE, meta["id"])
        self.structure.expandAll()
        self.description.setText("展开教材，双击知识点打开手册。" if self.structure.topLevelItemCount()
                                 else "当前范围没有可见教材结构。")

    def reload(self, *_):
        selected = self.nodes.currentItem()
        selected_id = selected.data(ROLE) if selected else None
        self.nodes.clear()
        chosen = None
        if self.snapshot is None:
            nodes = self.repo.search('node', self.search.text(), self.module(), drafts=self.drafts(), limit=-1)
        else:
            query = self.search.text().strip().casefold()
            nodes = [node for node in self.snapshot.nodes(self.scope)
                     if query in (node['meta']['id'] + ' ' + node['meta']['title'] + ' ' + node['body']).casefold()]
        for node in nodes:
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
        if self.mode.currentIndex():
            self.show_structure()
            return
        self.scene.clear()
        self.neighbors.clear()
        identifier = item.data(ROLE) if item else None
        if self.snapshot is not None:
            self.show_scoped_graph(identifier)
            return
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

    def show_scoped_graph(self, identifier):
        if not identifier:
            self.description.setText("选择知识点后查看引用关系。")
            return
        nodes, edges = relationships(self.snapshot, self.scope, identifier)
        if identifier not in nodes:
            return
        targets = defaultdict(list)
        for edge in edges:
            if self.edge_filter.currentData() in (None, edge.kind):
                targets[edge.target].append(edge)
        ordered = sorted(targets, key=lambda key: (key not in nodes, key))
        for target in ordered:
            group = targets[target]
            title = nodes[target]["meta"]["title"] if target in nodes else target
            labels = "、".join(("反向" if not edge.outgoing else "") + LABELS[edge.kind] for edge in group)
            row = QListWidgetItem(f"{labels} · {title}", self.neighbors)
            if target in nodes:
                row.setData(ROLE, target)
        title = nodes[identifier]["meta"]["title"]
        self.description.setText(f"{title} · {len(targets)} 个关系目标"
                                 + (f"（图中前 {self.LIMIT} 个，列表完整）" if len(targets) > self.LIMIT else "")
                                 + "。箭头从引用方指向目标，虚线表示同题或方法。")
        self._node(identifier, title, 0, 0, True)
        for index, target in enumerate(ordered[:self.LIMIT]):
            angle = 2 * math.pi * index / min(len(targets), self.LIMIT)
            x, y = 300 * math.cos(angle), 200 * math.sin(angle)
            group = targets[target]
            dashed = all(edge.kind in {"method", "shared_question"} for edge in group)
            pen = QPen(QColor("#8a9ca9"), 1.5, Qt.PenStyle.DashLine if dashed else Qt.PenStyle.SolidLine)
            line = self.scene.addLine(0, 0, x, y, pen)
            line.setZValue(-1)
            for outgoing in {edge.outgoing for edge in group if edge.kind not in {"method", "shared_question"}}:
                self.arrow(x, y, outgoing, pen)
            title = nodes[target]["meta"]["title"] if target in nodes else target
            self._node(target if target in nodes else None, title, x, y, False)
        self.center_view()

    def arrow(self, x, y, outgoing, pen):
        point = QPointF(x * (.72 if outgoing else .28), y * (.72 if outgoing else .28))
        angle = math.atan2(y, x) + (0 if outgoing else math.pi)
        points = [point, *(point - QPointF(10 * math.cos(angle + offset), 10 * math.sin(angle + offset))
                           for offset in (-.5, .5))]
        self.scene.addPolygon(QPolygonF(points), pen, QBrush(pen.color())).setZValue(-.5)

    def center_view(self):
        if self.scene.items():
            self.view.fitInView(self.scene.itemsBoundingRect().adjusted(-30, -30, 30, 30), Qt.AspectRatioMode.KeepAspectRatio)

    def _node(self, identifier, title, x, y, central):
        display = title if len(title) <= 14 else title[:13] + '…'
        text = QGraphicsSimpleTextItem(display)
        size = text.boundingRect()
        palette = self.view.palette()
        border = palette.color(palette.ColorRole.Highlight)
        fill = palette.color(palette.ColorRole.AlternateBase if central else palette.ColorRole.Base)
        rectangle = self.scene.addRect(-size.width() / 2 - 9, -size.height() / 2 - 6,
                                       size.width() + 18, size.height() + 12,
                                       QPen(border), QBrush(fill))
        rectangle.setPos(x, y)
        rectangle.setData(0, identifier)
        rectangle.setToolTip(title + '\n' + (identifier or '通用方法'))
        text.setParentItem(rectangle)
        text.setBrush(QBrush(palette.color(palette.ColorRole.Text)))
        text.setPos(-size.width() / 2, -size.height() / 2)

    def follow_neighbor(self, *_):
        item = self.neighbors.currentItem()
        identifier = item.data(ROLE) if item else None
        if identifier:
            self.open_node(identifier)
