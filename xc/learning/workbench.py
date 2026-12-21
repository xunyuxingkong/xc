"""One Qt entry point for reading, reference lookup and relationships."""
import sqlite3
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMessageBox, QPushButton, QTabWidget, QVBoxLayout, QWidget

from .navigation import Location, Navigation

VIEWS = ("教材手册", "公式与规则", "知识关系", "对比", "动态演示", "主动回忆", "关联练习")


class Workbench(QWidget):
    def __init__(self, handbook, reference, graph, comparison, demo, recall, settings, set_module, exercises=None, progress=None):
        super().__init__()
        self.handbook, self.reference, self.graph = handbook, reference, graph
        self.comparison, self.demo, self.recall = comparison, demo, recall
        self.settings, self.set_module = settings, set_module
        self.progress = progress
        self.navigation = Navigation()
        self.restoring = False
        self.views = QTabWidget()
        self.views.setObjectName("InnerTabs")
        for panel, title in zip((handbook, reference, graph, comparison, demo, recall), VIEWS):
            self.views.addTab(panel, title)
        self.exercises = exercises
        if exercises is not None:
            self.views.addTab(exercises, VIEWS[-1])
        self.views.setUsesScrollButtons(True)
        self.views.setCurrentIndex(max(0, min(self.views.count() - 1, settings.value("learning/view", 0, type=int))))
        self.back = QPushButton("后退")
        self.forward = QPushButton("前进")
        self.back.clicked.connect(lambda: self.move(-1))
        self.forward.clicked.connect(lambda: self.move(1))
        self.scope_label = QLabel("正在加载知识目录…")
        self.scope_label.setWordWrap(True)
        self.scope_label.setObjectName("ScopeLabel")
        controls = QHBoxLayout()
        controls.addWidget(self.back)
        controls.addWidget(self.forward)
        controls.addWidget(self.scope_label, 1)
        if progress is not None:
            self.reading_status = QLabel()
            controls.addWidget(self.reading_status)
            for label, state in (("标记已读", "read"), ("需要复习", "review")):
                button = QPushButton(label)
                button.clicked.connect(lambda checked=False, state=state: self.mark_reading(state))
                controls.addWidget(button)
            handbook.toc.itemActivated.connect(self.save_anchor)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        layout.addLayout(controls)
        layout.addWidget(self.views)
        self.views.currentChanged.connect(self.view_changed)
        self.handbook.scope_changed.connect(self.context_changed)
        self.update_history_buttons()

    def refresh(self):
        self.handbook.reload()

    def context_changed(self, scope):
        row = self.handbook.tree.currentItem()
        self.scope_label.setText(row.text(0) if row else "知识学习")
        snapshot = self.handbook.snapshot
        if snapshot is not None:
            for panel, count in ((self.comparison, len(snapshot.comparisons(scope))),
                                 (self.demo, len(snapshot.demos(scope))),
                                 (self.recall, snapshot.reference_page(scope, limit=1)["total"])):
                index = self.views.indexOf(panel)
                self.views.setTabText(index, f"{VIEWS[index]} {count}")
            if self.exercises is not None:
                self.views.setTabText(self.views.indexOf(self.exercises), f"关联练习 {len(snapshot.exercises(scope))}")
        self.synchronize_view()
        self.update_reading()
        self.record()

    def update_reading(self):
        if self.progress is None:
            return
        node = self.handbook.snapshot.node(self.handbook.current, self.handbook.scope) if self.handbook.current else None
        if not node:
            self.reading_status.setText("")
            return
        try:
            record = self.progress.progress(node)
            label = {None: "未标记", "read": "已读", "review": "需复习"}[record["state"]]
            if record["content_changed"]:
                label += " · 内容已更新"
            elif record["content_changed"] is None:
                label += " · 旧记录"
            if record["status_changed"]:
                label += " · 发布状态已变更"
            self.reading_status.setText(label)
            self.progress.save_resume(self.handbook.current, self.handbook.module(), self.handbook.scope.chapter_id,
                                      self.settings.value(f"learning/anchors/{self.handbook.current}", ""))
        except (OSError, sqlite3.Error, ValueError) as error:
            self.reading_status.setText("进度读取或保存失败")
            self.reading_status.setToolTip(str(error))

    def mark_reading(self, state):
        node = self.handbook.snapshot.node(self.handbook.current, self.handbook.scope) if self.handbook.current else None
        if node:
            try:
                self.progress.mark(node, state)
                self.update_reading()
            except (OSError, sqlite3.Error, ValueError) as error:
                QMessageBox.warning(self, "无法保存阅读状态", str(error))

    def save_anchor(self, item):
        self.update_reading()

    def synchronize_view(self):
        snapshot, scope = self.handbook.snapshot, self.handbook.scope
        if snapshot is None:
            return
        current = self.views.currentWidget()
        if current is not self.handbook:
            current.set_context(snapshot, scope)

    def refresh_visible_view(self):
        # Exam visibility may change without a new repository revision.
        # Rebuild the visible handbook card rather than retaining pre-exam examples.
        if self.views.currentWidget() is self.handbook and self.handbook.snapshot is not None:
            self.handbook.show_item(self.handbook.tree.currentItem())
        else:
            self.synchronize_view()

    def view_changed(self, index):
        self.settings.setValue("learning/view", index)
        self.refresh_visible_view()
        self.record()

    def record(self):
        if not self.restoring and self.handbook.snapshot and self.handbook.snapshot.revision:
            self.navigation.record(Location(self.handbook.module(), self.handbook.selection_key,
                                            self.views.currentIndex(), self.handbook.directory_mode.currentIndex()))
        self.update_history_buttons()

    def update_history_buttons(self):
        self.back.setEnabled(self.navigation.can_move(-1))
        self.forward.setEnabled(self.navigation.can_move(1))

    def move(self, delta):
        location = self.navigation.move(delta)
        if location is None:
            return
        self.restoring = True
        try:
            self.set_module(location.module)
            self.handbook.directory_mode.setCurrentIndex(location.directory)
            self.handbook.select_key(location.selection)
            self.views.setCurrentIndex(location.view)
        finally:
            self.restoring = False
            self.update_history_buttons()

    def open_node(self, identifier, module):
        current = self.handbook.scope
        chapter = current.chapter_id if current.module == module else None
        current_selection = self.handbook.selection_key
        self.restoring = True
        try:
            self.set_module(module)
            if current_selection != (chapter, identifier) or self.handbook.search.text():
                self.handbook.select_key((chapter, identifier))
            self.views.setCurrentWidget(self.handbook)
        finally:
            self.restoring = False
        self.record()
