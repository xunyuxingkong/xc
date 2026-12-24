"""Local relationship view derived only from indexed knowledge links."""

from collections import defaultdict
from dataclasses import replace
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import (
    QComboBox, QFrame, QGraphicsSimpleTextItem, QGraphicsView, QGraphicsScene, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QPushButton, QSplitter, QStackedWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from .ui_common import ROLE, placeholder, section_label
from . import theme
from .learning.relationships import LABELS, relationships
from .learning.scope import LearningScope


NODE_WIDTH = 188
NODE_HEIGHT = 60
COLUMN_OFFSET = 304
ROW_GAP = 76


def relationship_positions(rows):
    """Deterministic two-sided local layout; preserve order and directional semantics.

    A row is (target, incoming_only). Incoming references stay to the left,
    outgoing, bidirectional and nondirectional relations stay to the right.
    A fixed node envelope keeps labels disjoint, even at the display limit.
    """
    groups = ([key for key, inbound in rows if inbound],
              [key for key, inbound in rows if not inbound])
    return {key: (side * COLUMN_OFFSET, (i - (len(group) - 1) / 2) * ROW_GAP)
            for side, group in zip((-1, 1), groups) for i, key in enumerate(group)}


class GraphView(QGraphicsView):
    activated = Signal(str)
    focused = Signal(str)

    def zoom(self, factor):
        current = self.transform().m11()
        target = min(2.5, max(.55, current * factor))
        if current:
            self.scale(target / current, target / current)

    def wheelEvent(self, event):
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.zoom(1.12 if event.angleDelta().y() > 0 else 1 / 1.12)
            event.accept()
        else:
            super().wheelEvent(event)

    def mousePressEvent(self, event):
        item = self.itemAt(event.position().toPoint())
        while item and not item.data(0):
            item = item.parentItem()
        if item and item.data(0):
            self.focused.emit(str(item.data(0)))
        super().mousePressEvent(event)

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

    def __init__(self, repo, module, drafts, open_node, can_reveal=None):
        super().__init__()
        self.repo, self.module, self.drafts, self.open_node = repo, module, drafts, open_node
        self.snapshot = self.scope = None
        self.can_reveal = can_reveal
        self.search = QLineEdit()
        self.search.setPlaceholderText('搜索知识点')
        # Debounce: rebuilding the node list and graph per keystroke made
        # typing (and the clicks queued behind it) stutter.
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(180)
        self._search_timer.timeout.connect(self.reload)
        self.search.textChanged.connect(lambda *_: self._search_timer.start())
        self.nodes = QListWidget()
        self.nodes.setUniformItemSizes(True)
        self.nodes.currentItemChanged.connect(self.show_graph)
        left = QFrame()
        left.setObjectName("PaneCard")
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(14, 12, 14, 12)
        left_layout.setSpacing(8)
        left_layout.addWidget(section_label("知识目录"))
        left_layout.addWidget(self.search)
        left_layout.addWidget(self.nodes)
        self.scene = QGraphicsScene(self)
        self.view = GraphView(self.scene)
        self.view.activated.connect(self.open_node)
        self.view.focused.connect(self.focus_node)
        self.view.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        self.view.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.view.setAccessibleName("局部知识关系图")
        self.view.setToolTip("拖动画布平移，Ctrl+滚轮缩放，双击节点打开知识。")
        self.node_items = {}
        self.neighbors = QListWidget()
        self.neighbors.setUniformItemSizes(True)
        self.neighbors.itemActivated.connect(self.follow_neighbor)
        self.neighbors.currentItemChanged.connect(self.highlight_neighbor)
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
        zoom_in.clicked.connect(lambda: self.view.zoom(1.2))
        zoom_out = QPushButton('缩小')
        zoom_out.clicked.connect(lambda: self.view.zoom(1 / 1.2))
        center_button = QPushButton("适应视图")
        center_button.clicked.connect(self.center_view)
        self.open_button = QPushButton('打开选中知识')
        self.open_button.setEnabled(False)
        self.open_button.clicked.connect(self.follow_neighbor)
        self.graph_tools = QWidget()
        controls = QHBoxLayout(self.graph_tools)
        controls.setContentsMargins(0, 0, 0, 0)
        controls.addWidget(zoom_in)
        controls.addWidget(zoom_out)
        controls.addWidget(center_button)
        controls.addWidget(self.open_button)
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
        right_layout.addWidget(section_label("知识关系"))
        right_layout.addLayout(top_filters)
        right_layout.addWidget(self.description)
        right_layout.addWidget(self.content, 3)
        self.neighbor_caption = section_label("关系明细")
        right_layout.addWidget(self.neighbor_caption)
        right_layout.addWidget(self.neighbors, 1)
        right_layout.addWidget(self.graph_tools)
        split = QSplitter()
        split.addWidget(left)
        split.addWidget(right)
        split.setSizes([230, 850])
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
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
        self.neighbor_caption.setVisible(index == 0)
        self.graph_tools.setVisible(index == 0)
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
                     if not query or query in self.snapshot.node_search_text(node)]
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
        self.node_items.clear()
        self.scene.clear()
        self.neighbors.clear()
        self.open_button.setEnabled(False)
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
        rows = []
        for other in shown:
            node = self.repo.get('node', other, drafts=self.drafts())
            if node:
                direction = '双向' if other in forward and other in backward else '关联' if other in forward else '反向'
                rows.append((other, node['meta']['title'], direction,
                             other in backward and other not in forward,
                             False, {True} if direction == '关联' else {False} if direction == '反向' else {True, False}))
        self.draw_relationships(identifier, center['meta']['title'], rows)

    def show_scoped_graph(self, identifier):
        if not identifier:
            self.description.setText("选择知识点后查看引用关系。")
            return
        nodes, edges = relationships(self.snapshot, self.scope, identifier, self.can_reveal)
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
        rows = []
        for target in ordered[:self.LIMIT]:
            group = targets[target]
            directed = {edge.outgoing for edge in group if edge.kind not in {"method", "shared_question"}}
            dashed = not directed
            target_title = nodes[target]["meta"]["title"] if target in nodes else target
            labels = "、".join(dict.fromkeys(("反向" if not edge.outgoing else "") + LABELS[edge.kind]
                                             for edge in group))
            rows.append((target, target_title, labels, directed == {False}, dashed, directed))
        self.draw_relationships(identifier, title, rows, known=nodes)

    def draw_relationships(self, identifier, title, rows, known=None):
        self._node(identifier, title, 0, 0, True, "当前知识")
        positions = relationship_positions([(key, inbound) for key, _, _, inbound, _, _ in rows])
        values = theme.tokens(theme.current_dark())
        for key, label, detail, inbound, dashed, directed in rows:
            x, y = positions[key]
            side = -1 if inbound else 1
            pen = QPen(QColor(values["text_subtle"] if not dashed else values["primary"]), 1.2,
                       Qt.PenStyle.DashLine if dashed else Qt.PenStyle.SolidLine)
            # Ordered orthogonal elbows, with a shared spine per direction/line style.
            port = 9 if dashed else -9
            start, end = QPointF(side * NODE_WIDTH / 2, port), QPointF(x - side * NODE_WIDTH / 2, y)
            rail = side * (NODE_WIDTH / 2 + (48 if dashed else 70))
            path = QPainterPath(start)
            radius = min(8, abs(y - port) / 2)
            bend = radius if y > port else -radius
            path.lineTo(rail - side * radius, port)
            path.quadTo(rail, port, rail, port + bend)
            path.lineTo(rail, y - bend)
            path.quadTo(rail, y, rail + side * radius, y)
            path.lineTo(end)
            self.scene.addPath(path, pen).setZValue(-2)
            if True in directed:
                self.arrow(end, side, pen)
            if False in directed:
                self.arrow(start, -side, pen)
            self._node(key if known is None or key in known else None, label, x, y, False, detail)
        self.scene.setSceneRect(self.scene.itemsBoundingRect().adjusted(-32, -36, 32, 36))
        self.center_view()

    def arrow(self, point, direction, pen):
        vertices = [point, point - QPointF(direction * 9, 4),
                    point - QPointF(direction * 9, -4)]
        self.scene.addPolygon(QPolygonF(vertices), pen, QBrush(pen.color())).setZValue(-.5)

    def center_view(self):
        if self.scene.items():
            self.view.resetTransform()
            self.view.fitInView(self.scene.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)
            # Use scrolling instead of squeezing a densely linked graph into illegibility.
            self.view.zoom(1)
            self.view.centerOn(0, 0)

    def refresh_theme(self):
        self.show_graph(self.nodes.currentItem())

    def _node(self, identifier, title, x, y, central, detail):
        values = theme.tokens(theme.current_dark())
        path = QPainterPath()
        path.addRoundedRect(QRectF(-NODE_WIDTH / 2, -NODE_HEIGHT / 2, NODE_WIDTH, NODE_HEIGHT), 9, 9)
        border = QColor(values["primary"] if central else values["border_strong"])
        fill = QColor(values["primary"] if central else values["surface"])
        rectangle = self.scene.addPath(path, QPen(border, 1.3), QBrush(fill))
        rectangle.setPos(x, y)
        rectangle.setData(0, identifier)
        rectangle.setToolTip(title + '\n' + detail + '\n' + (identifier or '通用方法'))
        for label, key, offset, size, bold in (
            (detail, "on_primary" if central else "primary", -19, 10, False),
            (title, "on_primary" if central else "text", 1, 12, True),
        ):
            text = QGraphicsSimpleTextItem(rectangle)
            font = QFont(self.view.font())
            font.setPointSize(size)
            font.setBold(bold)
            text.setFont(font)
            text.setText(QFontMetricsF(font).elidedText(label, Qt.TextElideMode.ElideRight, NODE_WIDTH - 20))
            text.setBrush(QBrush(QColor(values[key])))
            text.setPos(-text.boundingRect().width() / 2, offset)
        if identifier:
            self.node_items[identifier] = (rectangle, central)

    def focus_node(self, identifier):
        for index in range(self.neighbors.count()):
            row = self.neighbors.item(index)
            if row.data(ROLE) == identifier:
                self.neighbors.setCurrentItem(row)
                self.neighbors.scrollToItem(row)
                return

    def highlight_neighbor(self, current, *_):
        selected = current.data(ROLE) if current else None
        self.open_button.setEnabled(bool(selected))
        values = theme.tokens(theme.current_dark())
        for identifier, (item, central) in self.node_items.items():
            color = values["primary"] if central or identifier == selected else values["border_strong"]
            item.setPen(QPen(QColor(color), 2.5 if identifier == selected else 1.3))

    def follow_neighbor(self, *_):
        item = self.neighbors.currentItem()
        identifier = item.data(ROLE) if item else None
        if identifier:
            self.open_node(identifier)
