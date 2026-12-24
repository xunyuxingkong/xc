"""Native handbook and its shared learning outline."""
import re
from dataclasses import replace

from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import (QApplication, QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMenu, QPushButton, QSizePolicy, QSplitter,
                               QStackedWidget, QToolButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from .. import theme
from ..obsidian import Link, ObsidianLink, note_is_open
from ..rich_text import RichText, offline_view, read_raster
from ..ui_common import ROLE, Debouncer
from .scope import LearningScope
from .outline import SCOPE_ROLE, populate
from .model_card import card_markdown, model_card


def heading_key(title):
    return re.sub(r"^\s*(?:\d+[.、．)）]|[一二三四五六七八九十]+[、.])\s*", "", title).strip().casefold()


class KnowledgePanel(QWidget):
    scope_changed = Signal(object)

    def __init__(self, repo, module, drafts, settings, catalog, render_formula, can_practice=None, training=None):
        super().__init__()
        self.repo, self.module, self.drafts = repo, module, drafts
        self.can_practice = can_practice
        self.training = training
        self.settings, self.catalog, self.render_formula = settings, catalog, render_formula
        self.scope = LearningScope()
        self.snapshot = None
        self.selection_key = (None, None)
        self.current = None
        self.last_module = None
        self.anchor_names = {}
        self.current_formula = ""
        self.obsidian_link = ObsidianLink()
        self.pending_note = None
        self.pending_vault = ""
        self.pending_tries = 0
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索标题、别名、信号、方法或稳定 ID")
        self.search.setClearButtonEnabled(True)
        self._search_debounce = Debouncer(self, lambda: self.search_changed(self.search.text()))
        self.search.textChanged.connect(self._search_debounce.schedule)
        self.directory_mode = QComboBox()
        self.directory_mode.addItems(["教材顺序", "分类目录"])
        self.directory_mode.setCurrentIndex(1 if settings.value("learning/directory", 0, type=int) == 1 else 0)
        self.directory_mode.currentIndexChanged.connect(self.mode_changed)
        self.saved_search_scope = None
        self.sequence = []
        self.sequence_items = {}
        self.tree = QTreeWidget()
        self.tree.setHeaderLabel("知识目录")
        self.tree.currentItemChanged.connect(self.show_item)
        left = QFrame()
        left.setObjectName("PaneCard")
        columns = QVBoxLayout(left)
        columns.setContentsMargins(14, 12, 14, 12)
        columns.setSpacing(8)
        columns.addWidget(self.directory_mode)
        columns.addWidget(self.search)
        columns.addWidget(self.tree)

        self.heading = QLabel("知识学习")
        self.heading.setObjectName("PageTitle")
        self.heading.setTextFormat(Qt.TextFormat.PlainText)
        self.badge = QLabel()
        self.badge.setObjectName("BadgePending")
        self.badge.hide()
        title_row = QHBoxLayout()
        title_row.setContentsMargins(0, 0, 0, 0)
        title_row.setSpacing(9)
        title_row.addWidget(self.heading)
        title_row.addWidget(self.badge, 0, Qt.AlignmentFlag.AlignVCenter)
        title_row.addStretch()
        self.body = RichText(resolve_node=self.resolve_markdown_link)
        self.body.node_clicked.connect(lambda identifier: self.window().open_knowledge(identifier))
        self.formula = offline_view(self)
        self.formula.setMaximumHeight(130)
        self.formula.setMinimumHeight(46)
        self.formula_source = QLabel()
        self.formula_source.setTextFormat(Qt.TextFormat.PlainText)
        self.formula_source.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.formula_source.setWordWrap(True)
        self.formula_view = QStackedWidget()
        self.formula_view.addWidget(self.formula)
        self.formula_view.addWidget(self.formula_source)
        self.formula.loadFinished.connect(self.formula_loaded)
        self.formula.page().renderProcessTerminated.connect(lambda *_: self.formula_loaded(False))
        self.formula_card = QFrame()
        self.formula_card.setObjectName("FormulaCard")
        self.formula_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        card_layout = QVBoxLayout(self.formula_card)
        card_layout.setContentsMargins(1, 1, 1, 1)
        card_layout.addWidget(self.formula_view)
        self.formula_card.hide()
        self.copy = QPushButton("复制 LaTeX")
        self.copy.setProperty("variant", "ghost")
        self.copy.clicked.connect(lambda: QApplication.clipboard().setText(self.current_formula))
        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.setSpacing(8)
        self.file_menu = QToolButton()
        self.file_menu.setText("文件操作")
        menu = QMenu(self.file_menu)
        self.obsidian_action = menu.addAction("在 Obsidian 中打开", self.open_obsidian)
        menu.addAction("打开 Vault 文件夹", self.open_vault_folder)
        self.local_action = menu.addAction("在本地编辑器中打开", self.open_local)
        self.file_menu.setMenu(menu)
        self.file_menu.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.previous = QPushButton("上一节")
        self.next = QPushButton("下一节")
        self.previous.clicked.connect(lambda: self.adjacent(-1))
        self.next.clicked.connect(lambda: self.adjacent(1))
        self.zoom = QComboBox()
        for percent in (85, 100, 115, 130, 150):
            self.zoom.addItem(f"{percent}%", percent)
        self.zoom.setAccessibleName("阅读字号")
        self.zoom.setCurrentIndex(max(0, self.zoom.findData(settings.value("learning/zoom", 100, type=int))))
        self.zoom.currentIndexChanged.connect(self.update_zoom)
        self.sidebar_toggle = QPushButton("右栏")
        self.sidebar_toggle.setCheckable(True)
        self.sidebar_toggle.setChecked(settings.value("learning/sidebar", True, type=bool))
        for button in (self.previous, self.next, self.copy, self.file_menu, self.zoom, self.sidebar_toggle):
            buttons.addWidget(button)
        buttons.addStretch()
        reader = QFrame()
        reader.setObjectName("PaneCard")
        content = QVBoxLayout(reader)
        content.setContentsMargins(18, 14, 18, 14)
        content.setSpacing(10)
        content.addLayout(title_row)
        content.addWidget(self.formula_card)
        content.addLayout(buttons)
        # C2: first screen answers four questions as native cards --
        # common structure signals, necessary conditions, first step, and
        # when to switch -- each labelled by source (速览字段 / 教材定位 /
        # 缺口) so textbook location is never read as a verified condition.
        self.model_path = QWidget()
        jumps = QHBoxLayout(self.model_path)
        jumps.setContentsMargins(0, 0, 0, 0)
        jumps.setSpacing(8)
        self.model_jumps = {}
        self.four_text = {}
        self.four_source = {}
        for key, label in (("recognition", "怎么认 · 共同结构"), ("conditions", "先查什么 · 必要条件"),
                           ("shortcut", "第一步"), ("boundary", "何时换法")):
            card_frame = QFrame()
            card_frame.setObjectName("Card")
            card_box = QVBoxLayout(card_frame)
            card_box.setContentsMargins(12, 10, 12, 10)
            card_box.setSpacing(6)
            heading = QLabel(label)
            heading.setObjectName("SectionTitle")
            text = QLabel()
            text.setObjectName("ActionDetail")
            text.setWordWrap(True)
            source = QLabel()
            source.setObjectName("Caption")
            source.setWordWrap(True)
            button = QPushButton("跳到教材")
            button.setProperty("variant", "ghost")
            button.clicked.connect(lambda checked=False, key=key: self.open_anchor(key))
            self.model_jumps[key] = button
            self.four_text[key] = text
            self.four_source[key] = source
            card_box.addWidget(heading)
            card_box.addWidget(text)
            card_box.addStretch()
            card_box.addWidget(source)
            card_box.addWidget(button)
            jumps.addWidget(card_frame, 1)
        self.model_path.hide()
        content.addWidget(self.model_path)
        self.body_toggle = QPushButton("收起教材与公式")
        self.body_toggle.setProperty("variant", "ghost")
        self.body_toggle.setCheckable(True)
        self.body_toggle.toggled.connect(self._toggle_body)
        toggle_row = QHBoxLayout()
        toggle_row.setContentsMargins(0, 0, 0, 0)
        toggle_row.addStretch()
        toggle_row.addWidget(self.body_toggle)
        content.addLayout(toggle_row)
        content.addWidget(self.body, 1)
        self.links = QListWidget()
        self.links.setWordWrap(True)
        self.links.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.links.itemActivated.connect(self.follow_link)
        related = QFrame()
        related.setObjectName("PaneCard")
        sidebar = QVBoxLayout(related)
        sidebar.setContentsMargins(14, 12, 14, 12)
        sidebar.setSpacing(8)
        caption = QLabel("关联知识")
        caption.setObjectName("SectionTitle")
        self.toc = QListWidget()
        self.toc.setMaximumHeight(185)
        self.toc.setWordWrap(True)
        self.toc.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.toc.setAccessibleName("本节目录")
        self.toc.itemActivated.connect(lambda item: self.open_anchor(item.data(ROLE)))
        toc_caption = QLabel("本节目录")
        toc_caption.setObjectName("SectionTitle")
        sidebar.addWidget(toc_caption)
        sidebar.addWidget(self.toc)
        sidebar.addWidget(caption)
        sidebar.addWidget(self.links)
        split = QSplitter()
        split.setChildrenCollapsible(False)
        for panel in (left, reader, related):
            split.addWidget(panel)
        split.setSizes([252, 650, 240])
        old_state = settings.value("knowledge/splitter")
        if old_state:
            split.restoreState(old_state)
        split.splitterMoved.connect(lambda *_: settings.setValue("knowledge/splitter", split.saveState()))
        self.sidebar_toggle.toggled.connect(related.setVisible)
        self.sidebar_toggle.toggled.connect(lambda shown: settings.setValue("learning/sidebar", shown))
        related.setVisible(self.sidebar_toggle.isChecked())
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(split)
        self.update_zoom()

    def _toggle_body(self, collapsed):
        self.body.setVisible(not collapsed)
        if collapsed:
            self.formula_card.hide()
        elif self.current_formula:
            self.formula_card.show()
        self.body_toggle.setText("展开教材与公式" if collapsed else "收起教材与公式")

    def _fill_four(self, card, meta):
        """Populate the four-question cards from the model card projection."""
        anchors = meta.get("learning", {}).get("section_anchors", {})
        values = {
            "recognition": card["signals"] if card else [],
            "conditions": card["conditions"] if card else [],
            "shortcut": [card["first_step"]] if card and card["first_step"] else [],
            "boundary": card["switch_signals"] if card else [],
        }
        for key, items in values.items():
            if items:
                extra = f"（另 {len(items) - 1} 条见教材）" if len(items) > 1 else ""
                self.four_text[key].setText(str(items[0]) + extra)
                self.four_source[key].setText("来源：模型速览字段")
            elif anchors.get(key):
                self.four_text[key].setText(f"见教材章节「{anchors[key]}」。")
                self.four_source[key].setText("来源：教材定位，尚未形成独立速览")
            else:
                self.four_text[key].setText("暂无内容。")
                self.four_source[key].setText("缺口：未登记，不自动推断")

    def open_anchor(self, anchor):
        index = self.anchor_names.get(anchor) if isinstance(anchor, str) else anchor
        if type(index) is int and 0 <= index < len(self.body.heading_ids):
            if self.body_toggle.isChecked():
                self.body_toggle.setChecked(False)
            self.body.jump_to_heading(index)
            self.toc.setCurrentRow(index)
            if self.current:
                self.settings.setValue(f"learning/anchors/{self.current}", self.body.heading_ids[index])
            return True
        return False

    def update_zoom(self):
        percent = self.zoom.currentData()
        self.body.set_reading_zoom(percent)
        self.settings.setValue("learning/zoom", percent)

    def mode_changed(self, index):
        self.settings.setValue("learning/directory", index)
        if index == 0 and self.snapshot and self.current:
            books = self.snapshot.curricula(LearningScope(self.module(), drafts=self.drafts()))
            if books and not any(self.current in chapter["node_ids"] for book in books for chapter in book["chapters"]):
                self.current = None
                self.selection_key = (None, None)
        self.reload()

    def search_changed(self, text):
        if text and self.saved_search_scope is None:
            self.saved_search_scope = self.selection_key
        elif not text and self.saved_search_scope is not None:
            self.selection_key = self.saved_search_scope
            self.current = None
            self.saved_search_scope = None
        self.reload()

    def reload(self, *_, snapshot=None):
        self.snapshot = snapshot or self.catalog.snapshot()
        module = self.module()
        base = LearningScope(module=module, drafts=self.drafts())
        query = self.search.text().strip().casefold()
        available = {node["meta"]["id"]: node for node in self.snapshot.nodes(base)
                     if not query or query in self.snapshot.node_search_text(node)}
        selected = self.selection_key
        if module != self.last_module and self.current == selected[1]:
            value = self.settings.value(f"learning/selection/{module}", [])
            selected = tuple(part or None for part in value) if isinstance(value, list) and len(value) == 2 else (None, None)
            self.saved_search_scope = None
        self.last_module = module
        if self.current and self.current != selected[1]:
            if module == self.scope.module or self.current in available:
                selected = (None, self.current)
        self.tree.blockSignals(True)
        self.tree.clear()
        self.items = populate(self.tree, self.snapshot, base, available,
                              self.directory_mode.currentIndex() == 0 and not query, bool(query))
        chosen = self.items.get(selected)
        if chosen is None and selected[1] in available:
            chosen = next((item for item in self.items.values() if item.data(0, ROLE) == selected[1]), None)
        if chosen is None and selected[1] in available and self.directory_mode.currentIndex() == 0:
            self.tree.clear()
            self.items = populate(self.tree, self.snapshot, base, available, False, bool(query))
            chosen = self.items.get((None, selected[1]))
        if chosen is None:
            chosen = (next((item for item in self.items.values() if item.data(0, ROLE)), None) if query else None)
            parent = (selected[0], None) if selected[0] else (None, None)
            chosen = chosen or self.items.get(parent) or self.items.get((None, None))
        self.tree.expandAll()
        self.tree.setCurrentItem(chosen)
        self.tree.blockSignals(False)
        self.show_item(chosen)

    def select_key(self, key):
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self.saved_search_scope = None
        self.current = None
        self.selection_key = key
        self.reload()

    def adjacent(self, step):
        if not self.sequence:
            return
        if self.current in self.sequence:
            index = self.sequence.index(self.current) + step
        else:
            index = 0 if step > 0 else -1
        if 0 <= index < len(self.sequence):
            item = self.items.get(self.sequence_items[self.sequence[index]])
            if item:
                self.tree.setCurrentItem(item)
                self.tree.scrollToItem(item)

    def overview(self):
        chapter = self.snapshot.chapter(self.scope)
        nodes = self.snapshot.nodes(self.scope)
        title = self.tree.currentItem().text(0) if self.tree.currentItem() else "知识学习"
        self.heading.setText(title)
        if self.search.text().strip() and not self.current:
            self.body.setPlainText("没有匹配的知识。请调整关键词，或清空搜索恢复原目录。")
            return
        if not nodes:
            self.body.setPlainText("当前范围没有可读知识。可启用待审核内容预览，或切换模块。")
            return
        goals = "\n".join(chapter.get("goals", [])) if chapter else ""
        if chapter and chapter["prerequisite_chapter_ids"]:
            prerequisites = [entry["title"] for book in self.snapshot.curricula(self.scope) for entry in book["chapters"]
                             if entry["id"] in chapter["prerequisite_chapter_ids"]]
            goals += "\n\n前置章节 · " + "、".join(prerequisites)
        self.body.setPlainText("\n\n".join(filter(None, (goals, f"可读知识 {len(nodes)} 节",
            "\n".join(node["meta"]["title"] for node in nodes)))))

    def show_item(self, item, *_):
        self.current = item.data(0, ROLE) if item else None
        self.scope = item.data(0, SCOPE_ROLE) if item else LearningScope(self.module(), drafts=self.drafts())
        self.selection_key = next((key for key, value in self.items.items() if value is item), (None, None))
        node = self.snapshot.node(self.current, self.scope) if self.current else None
        sequence_scope = replace(self.scope, node_id=None)
        if sequence_scope.chapter_id:
            sequence_scope = replace(sequence_scope, category_id=None, model_id=None)
        available_keys = {key[1]: key for key, candidate in reversed(tuple(self.items.items()))
                          if candidate.data(0, ROLE) and (not self.scope.chapter_id or key[0] == self.scope.chapter_id)}
        self.sequence_items = available_keys
        self.sequence = [entry["meta"]["id"] for entry in self.snapshot.nodes(sequence_scope)
                         if entry["meta"]["id"] in available_keys]
        self.previous.setEnabled(self.current in self.sequence and self.sequence.index(self.current) > 0)
        self.next.setEnabled(bool(self.sequence) and (self.current not in self.sequence or self.sequence[-1] != self.current))
        if self.selection_key != (None, None) and not self.search.text().strip():
            self.settings.setValue(f"learning/selection/{self.module()}", [key or "" for key in self.selection_key])
        self.scope_changed.emit(self.scope)
        self.toc.clear()
        self.anchor_names.clear()
        self.obsidian_action.setEnabled(bool(node))
        self.local_action.setEnabled(bool(node))
        self.links.clear()
        self.model_path.hide()
        if not node:
            self.overview()
            self.badge.hide()
            self.formula_card.hide()
            self.copy.hide()
            return
        meta = node["meta"]
        self.heading.setText(meta["title"])
        published = meta["status"] == "published"
        self.badge.setText("已发布" if published else "待审核")
        self.badge.setObjectName("BadgePublished" if published else "BadgePending")
        self.badge.style().unpolish(self.badge)
        self.badge.style().polish(self.badge)
        self.badge.show()
        body = re.sub(r"^\s*#\s+" + re.escape(meta["title"]) + r"\s*\n", "", node["body"], count=1)
        card = model_card(self.repo, self.current, drafts=self.drafts(),
                          can_practice=self.can_practice, training=self.training)
        self._fill_four(card, meta)
        body = (card_markdown(card, include_four=False) + "\n\n---\n\n" if card else "") + self.handbook_text(body, meta)
        self.body.markdown(body, attachment=self.knowledge_image)
        titles = {}
        for index, title in enumerate(self.body.heading_titles):
            item = QListWidgetItem(title, self.toc)
            item.setData(ROLE, index)
            titles.setdefault(heading_key(title), index)
            self.anchor_names[self.body.heading_ids[index]] = index
        self.anchor_names.update(titles)
        for semantic, heading in meta.get("learning", {}).get("section_anchors", {}).items():
            if heading_key(heading) in titles:
                self.anchor_names[semantic] = titles[heading_key(heading)]
        for key, button in self.model_jumps.items():
            button.setVisible(key in self.anchor_names)
            button.setToolTip("跳到教材：" + meta.get("learning", {}).get("section_anchors", {}).get(key, ""))
        has_four = bool(card and (card["signals"] or card["conditions"] or card["first_step"]
                                  or card["switch_signals"]
                                  or meta.get("learning", {}).get("section_anchors")))
        self.model_path.setVisible(has_four)
        self.open_anchor(self.settings.value(f"learning/anchors/{self.current}", ""))
        formulas = meta["formulas"]
        self.current_formula = "\n".join(formula["latex"] for formula in formulas)
        if formulas:
            preview = self.current_formula[:500]
            if len(self.current_formula) > len(preview):
                preview += "\n… 使用「复制 LaTeX」查看完整公式。"
            self.formula_source.setText("正在加载离线公式。\n" + preview)
            self.formula_view.setCurrentWidget(self.formula_source)
            self.formula.page().setBackgroundColor(
                QColor(theme.tokens(theme.current_dark())["surface"]))
            self.formula.setHtml(self.render_formula([formula["latex"] for formula in formulas],
                                              theme.current_dark()))
            rows = sum(max(1, formula['latex'].count('\\\\') + 1) for formula in formulas)
            self.formula.setFixedHeight(min(130, max(60, 35 + 34 * rows)))
        self.formula_card.setVisible(bool(formulas))
        self.copy.setVisible(bool(formulas))
        forward, backward = self.repo.links(self.current, drafts=self.drafts())
        for prefix, links in (("关联", forward), ("反向", backward)):
            for nid in links:
                related = self.repo.get("node", nid, drafts=self.drafts())
                item = QListWidgetItem(f"{prefix} · {related['meta']['title']}", self.links)
                item.setData(ROLE, nid)
        for qid in meta["question_ids"]:
            if (self.can_practice is None or self.can_practice(qid)) and self.repo.get("question", qid, drafts=self.drafts()):
                item = QListWidgetItem(f"关联题目 · {qid}", self.links)
                item.setData(ROLE, qid)
                item.setData(ROLE + 1, 'question')

    def handbook_text(self, body, meta):
        learning = meta.get("learning", {})
        intro = []
        for field, title in (("objectives", "本节目标"), ("signals", "识别提示")):
            if learning.get(field):
                intro.append("## " + title + "\n\n" + "\n".join("- " + text for text in learning[field]))
        references = []
        for field in ("formulas", "rules"):
            for record in meta.get(field, []):
                lines = ["### " + (record.get("name") or record["title"])]
                if field == "rules":
                    lines.append(record["statement"])
                for key, label in (("conditions", "适用条件"), ("exceptions", "边界与例外")):
                    if record.get(key):
                        lines.append(label + "\n\n" + "\n".join("- " + value for value in record[key]))
                references.append("\n\n".join(lines))
        notes = []
        if meta.get("source_locators"):
            notes.append("## 来源定位\n\n" + "\n".join(
                f"- {entry['source_id']} · {entry['locator']}"
                for entry in meta["source_locators"]))
        return "\n\n".join([*intro, body, *(["## 公式与规则说明", *references] if references else []), *notes])

    def formula_loaded(self, ok):
        if ok:
            self.formula_view.setCurrentWidget(self.formula)
        else:
            self.formula_source.setText(self.formula_source.text().replace(
                "正在加载离线公式。", "离线公式暂不可渲染，以下为 LaTeX 源码。", 1))
            self.formula_view.setCurrentWidget(self.formula_source)

    def apply_theme(self):
        """Re-render the formula block so its colours follow the theme."""
        if self.snapshot is not None:
            self.show_item(self.tree.currentItem())

    def resolve_markdown_link(self, reference):
        return self.repo.resolve_knowledge_link(self.current, reference, drafts=self.drafts())

    def knowledge_image(self, reference):
        if not reference.startswith('assets/') or '\\' in reference or ':' in reference:
            return None
        base = self.repo.root / 'knowledge' / 'assets'
        try:
            path = (base.parent / reference).resolve()
            if path.is_relative_to(base) and path.is_file() and path.stat().st_size <= 10 * 1024 * 1024:
                return read_raster(path)
        except (OSError, ValueError, RuntimeError):
            pass
        return None

    def follow_link(self, item):
        identifier = item.data(ROLE)
        if not identifier:
            return
        if item.data(ROLE + 1) == 'question':
            self.window().open_training(identifier)
        else:
            self.window().open_knowledge(identifier)

    def open_obsidian(self):
        if not self.current:
            return
        path = self.repo.obsidian_path(self.current, drafts=self.drafts())
        if not path:
            self.window().statusBar().showMessage("找不到这条知识的文件，无法在 Obsidian 中打开。", 8000)
            return
        result = self.obsidian_link.uri(path)
        if not isinstance(result, Link):
            self.window().statusBar().showMessage(
                f"未在 Obsidian 中打开：{result.reason}。可改用「打开 Vault 文件夹」或「在本地编辑器中打开」。", 12000)
            return
        if not QDesktopServices.openUrl(QUrl(result.uri)):
            self.window().statusBar().showMessage("无法唤起 Obsidian，请确认已安装并注册 obsidian:// 协议。", 12000)
            return
        self.pending_note, self.pending_vault, self.pending_tries = path.stem, result.vault.name, 0
        self.window().statusBar().showMessage(f"已请求 Obsidian 打开 {path.stem}，正在确认窗口…", 4000)
        QTimer.singleShot(600, self.confirm_obsidian)

    def confirm_obsidian(self):
        if not self.pending_note:
            return
        if note_is_open(self.pending_note):
            self.window().statusBar().showMessage(
                f"已在 Obsidian 打开 {self.pending_note}（Vault：{self.pending_vault}）。", 8000)
            self.pending_note = None
        elif self.pending_tries < 12:
            self.pending_tries += 1
            QTimer.singleShot(700, self.confirm_obsidian)
        else:
            self.window().statusBar().showMessage(
                f"未检测到 Obsidian 打开 {self.pending_note} 的窗口。请确认该 Vault 已在 Obsidian 中打开后重试。", 12000)
            self.pending_note = None

    def open_vault_folder(self):
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.repo.root / "knowledge"))):
            self.window().statusBar().showMessage("无法打开 Vault 文件夹。", 8000)

    def open_local(self):
        path = self.repo.obsidian_path(self.current, drafts=self.drafts())
        if path:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
