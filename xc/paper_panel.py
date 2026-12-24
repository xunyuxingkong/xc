"""Paper-first reading: the exam → region → year → session → slot tree.

Reading a paper never creates an attempt. Answers stay hidden, analyses stay
collapsed until the reader opens them, and a slot the source never contained
still occupies its position in the paper.
"""
from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton,
    QSplitter, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from .learning.browse import (
    LAYER_LABELS, LAYER_ORDER, BrowseScope, paper_label, paper_tree, slot_label, slot_markdown,
    slot_number_label,
)
from .projections import question_family_key
from .rich_text import RasterCache, RichText
from .ui_common import ROLE, Debouncer, placeholder


class PaperBrowsePanel(QWidget):
    """Read real papers in their own order, including the slots that are missing."""

    def __init__(self, repository, drafts, open_training, *, open_knowledge=None, open_drill=None, can_reveal=None, training=None):
        super().__init__()
        self.repo = repository
        self.image_cache = RasterCache()
        self.open_drill = open_drill
        self.drafts = drafts
        self.open_training = open_training
        self.open_knowledge = open_knowledge
        self.can_reveal = can_reveal or (lambda _: True)
        self.training = training
        self.papers = {}
        self.slots = []
        self.slot_index = -1
        self.current_paper = None
        self.current_question = None
        self.revealed = False

        self.search = QLineEdit()
        self.search.setPlaceholderText('筛选考试、地区、年度、卷名')
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setUniformRowHeights(True)
        self.tree.currentItemChanged.connect(self.selection_changed)
        self.tree.itemExpanded.connect(self.expand_item)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.detail = RichText()
        self.detail.setPlainText('选择左侧原卷可逐题位阅读。预览不会开始作答，也不显示答案。')
        self.occurrences = QListWidget()
        self.occurrences.setMaximumHeight(84)
        self.occurrences.setToolTip('同一逻辑题在其他原卷中的题位')
        self.occurrences.itemActivated.connect(self.follow_occurrence)
        self.occurrences.itemClicked.connect(self.follow_occurrence)
        self.position = QLabel()
        self.previous = QPushButton('上一题位')
        self.next = QPushButton('下一题位')
        self.previous.clicked.connect(lambda: self.step(-1))
        self.next.clicked.connect(lambda: self.step(1))
        for keys, delta in (("Alt+Left", -1), ("Alt+Right", 1)):
            shortcut = QShortcut(QKeySequence(keys), self)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(lambda step=delta: self.step(step))
        self.layer = QComboBox()
        self.layer.addItem('全部层次', None)
        for name in LAYER_ORDER:
            self.layer.addItem(LAYER_LABELS[name], name)
        self.layer.setToolTip('逐层展开深度解析')
        self.layer.currentIndexChanged.connect(self.layer_changed)
        self.reveal = QPushButton('展开解析')
        self.reveal.setCheckable(True)
        self.reveal.toggled.connect(self.toggle_reveal)
        self.start_training = QPushButton('在专项训练中作答')
        self.start_training.setProperty('variant', 'primary')
        self.start_training.clicked.connect(self.open_selected)
        self.drill = QPushButton('把本卷组成题集')
        self.drill.setToolTip('按本卷题序冻结成题集；缺题与不可计分的题位会明确跳过。')
        self.drill.clicked.connect(self.start_drill)
        self.knowledge = QPushButton('打开主知识点')
        self.knowledge.setEnabled(False)
        self.knowledge.clicked.connect(self.open_knowledge_of_slot)

        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.addWidget(self.search)
        left_layout.addWidget(self.tree)
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.addWidget(self.summary)
        right_layout.addWidget(self.detail, 1)
        right_layout.addWidget(QLabel('同一逻辑题的其他题位'))
        right_layout.addWidget(self.occurrences)
        steps = QHBoxLayout()
        steps.addWidget(self.previous)
        steps.addWidget(self.position)
        steps.addWidget(self.next)
        steps.addStretch()
        right_layout.addLayout(steps)
        actions = QHBoxLayout()
        actions.addWidget(self.reveal)
        actions.addWidget(self.layer)
        actions.addWidget(self.start_training)
        actions.addWidget(self.drill)
        actions.addWidget(self.knowledge)
        actions.addStretch()
        right_layout.addLayout(actions)
        split = QSplitter()
        split.addWidget(left)
        split.addWidget(right)
        split.setSizes([380, 720])
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(split)

        self._filter_debounce = Debouncer(self, self.filter_changed)
        self.search.textChanged.connect(self._filter_debounce.schedule)
        self.reload()

    # ---------- loading ----------

    def showEvent(self, event):
        """Re-read the index whenever the paper axis becomes visible again."""
        super().showEvent(event)
        self.reload()

    def reload(self, *_):
        # Image bytes only change with the index; clearing on every
        # reload (incl. showEvent) forced re-decode of every figure.
        revision = self.repo.revision() if hasattr(self.repo, "revision") else None
        if revision != getattr(self, "_image_cache_revision", None):
            self._image_cache_revision = revision
            self.image_cache.clear()
        papers = self.repo.search('paper', drafts=self.drafts(), limit=-1)
        self.papers = {paper['id']: paper for paper in papers}
        selected = self.current_paper
        self.tree.blockSignals(True)
        self.tree.clear()
        for series in paper_tree(papers):
            series_item = QTreeWidgetItem([f"{series['label']}（{series['count']} 卷）"])
            self.tree.addTopLevelItem(series_item)
            for region in series['regions']:
                region_item = QTreeWidgetItem([f"{region['label']}（{region['count']} 卷）"])
                series_item.addChild(region_item)
                for year in region['years']:
                    year_item = QTreeWidgetItem([f"{year['label']}（{year['count']} 卷）"])
                    region_item.addChild(year_item)
                    for session in year['sessions']:
                        session_item = QTreeWidgetItem([f"{session['label']}（{session['count']} 卷）"])
                        year_item.addChild(session_item)
                        for paper in session['papers']:
                            item = QTreeWidgetItem([paper_label(paper)])
                            item.setData(0, ROLE, ('paper', paper['id']))
                            item.setToolTip(0, paper['id'])
                            session_item.addChild(item)
            series_item.setExpanded(self.tree.topLevelItemCount() == 1)
        self.tree.blockSignals(False)
        if not papers:
            self.summary.setText('索引中没有可阅读的原卷。导入原卷与题位后，这里按考试、地区、年度和卷型展开。')
            self.detail.setPlainText('暂无原卷。缺少原卷不等于缺少题目：题目可在「按题目」中阅读。')
            self.set_slot_buttons()
            return
        self.restore(selected)
        self.filter_changed()

    def restore(self, paper_id):
        if not paper_id:
            return
        for item in self.paper_items():
            if item.data(0, ROLE) == ('paper', paper_id):
                parent = item.parent()
                while parent:
                    parent.setExpanded(True)
                    parent = parent.parent()
                self.tree.setCurrentItem(item)
                return

    def paper_items(self):
        for series in range(self.tree.topLevelItemCount()):
            yield from self._walk(self.tree.topLevelItem(series))

    def _walk(self, item):
        """Yield paper items only; expanded slot children are never papers."""
        for index in range(item.childCount()):
            child = item.child(index)
            data = child.data(0, ROLE)
            if data and data[0] == 'paper':
                yield child
            elif not data:
                yield from self._walk(child)

    def filter_changed(self, *_):
        query = self.search.text().strip().casefold()
        visible = 0
        for series_index in range(self.tree.topLevelItemCount()):
            series = self.tree.topLevelItem(series_index)
            for paper_item in list(self._walk(series)):
                paper = self.papers.get(paper_item.data(0, ROLE)[1], {})
                haystack = ' '.join([paper_item.text(0), paper.get('id', ''),
                                     paper.get('exam_series') or '', paper.get('region_code') or '',
                                     paper.get('session_label') or '',
                                     paper.get('variant_raw') or '']).casefold()
                match = not query or query in haystack
                paper_item.setHidden(not match)
                visible += int(match)
            self._refresh_group(series)
        if query:
            self.summary.setText(f'筛选「{self.search.text().strip()}」命中 {visible} 卷。')

    def _refresh_group(self, item):
        """A group stays visible only while one of its papers is visible."""
        visible = False
        for index in range(item.childCount()):
            child = item.child(index)
            data = child.data(0, ROLE)
            if data and data[0] == 'paper':
                visible = visible or not child.isHidden()
            elif not data:
                visible = self._refresh_group(child) or visible
        item.setHidden(not visible)
        return visible

    def expand_item(self, item):
        """Load one paper's slots only when the reader expands it."""
        data = item.data(0, ROLE)
        if not data or data[0] != 'paper' or item.childCount():
            return
        paper_id = data[1]
        for slot in self.repo.paper_slots(paper_id, drafts=self.drafts(), limit=None)['slots']:
            question = slot['question']
            label = slot_label(slot['slot'], question)
            child = QTreeWidgetItem([label])
            child.setData(0, ROLE, ('slot', paper_id, slot['slot']['id']))
            child.setToolTip(0, label)
            item.addChild(child)

    # ---------- selection ----------

    def selection_changed(self, item, *_):
        data = item.data(0, ROLE) if item else None
        if not data:
            return
        if data[0] == 'paper':
            self.open_paper(data[1])
        elif data[0] == 'slot':
            self.open_paper(data[1], occurrence_id=data[2])

    def open_paper(self, paper_id, *, occurrence_id=None):
        paper = self.papers.get(paper_id)
        if not paper:
            return
        payload = self.repo.paper_slots(paper_id, drafts=self.drafts(), limit=None)
        self.current_paper = paper_id
        self.slots = payload['slots']
        filled = sum(1 for item in self.slots if item['question'])
        missing = sum(item['slot']['completeness'] == 'missing' for item in self.slots)
        expected = paper.get('expected_slots')
        observed = paper.get('observed_slots')
        if expected is None:
            coverage = "全卷预期题位数未知。"
        elif observed is None:
            coverage = "已登记题位总数未知。"
        else:
            coverage = f"未登记 {max(0, expected - observed)} 个题位。"
        self.summary.setText(
            f"{paper_label(paper)} · {paper_id}\n"
            f"题位 {len(self.slots)} 个，有题记录 {filled} 个"
            f"（独立题 {payload['question_count']} 个），缺题 {missing} 个。{coverage}")
        index = 0
        if occurrence_id:
            index = next((position for position, slot in enumerate(self.slots)
                          if slot['slot']['id'] == occurrence_id), 0)
        if not self.slots:
            self.current_question = None
            self.occurrences.clear()
            self.detail.setPlainText(
                '本卷尚未登记题位记录。卷信息可以阅读，题位与题目需要导入后才出现；'
                '缺少题位不等于整卷缺失。')
            self.position.setText('第 0 / 0 个题位')
            self.set_slot_buttons()
            return
        self.show_slot(index)

    def step(self, delta):
        index = self.slot_index + delta
        if not 0 <= index < len(self.slots):
            return
        self.show_slot(index)
        self.sync_tree(index)

    def sync_tree(self, index):
        slot = self.slots[index]
        for item in self.paper_items():
            data = item.data(0, ROLE)
            if data and data[0] == 'paper' and data[1] == self.current_paper:
                if not item.childCount():
                    self.expand_item(item)
                for position in range(item.childCount()):
                    child = item.child(position)
                    child_data = child.data(0, ROLE)
                    if child_data and child_data[2] == slot['slot']['id']:
                        self.tree.blockSignals(True)
                        self.tree.setCurrentItem(child)
                        self.tree.scrollToItem(child)
                        self.tree.blockSignals(False)
                        return

    def show_slot(self, index):
        if not 0 <= index < len(self.slots):
            return
        self.slot_index = index
        slot = self.slots[index]
        question = slot['question']
        self.current_question = question['id'] if question else None
        materials = self.materials(slot, question)
        blocked = bool(question and not self.can_reveal(question['id']))
        if blocked:
            self.revealed = False
            self.reveal.blockSignals(True)
            self.reveal.setChecked(False)
            self.reveal.blockSignals(False)
            self.reveal.setText('展开解析')
        analyses = self.repo.analyses(question['id'], drafts=self.drafts(),
                                      revealed=self.revealed) if question and not blocked else []
        strategies = self.repo.question_strategies(question['id'], drafts=self.drafts()) if question and not blocked else []
        chosen = self.layer.currentData()
        images = self.images(slot, question, materials)
        missing = [key.split(":", 1)[1] for key, picture in images.items() if picture is None]
        source = slot_markdown(slot['slot'], self.papers.get(self.current_paper), question,
                               [item for item in materials.values()], analyses,
                               revealed=self.revealed, strategies=strategies,
                               layers={chosen} if chosen else None,
                               missing_images=missing)
        if blocked:
            source += '\n\n> 本题属于尚未交卷的模考。'
        self.detail.markdown(source, images=images)
        if question and self.training is not None:
            # Step 2: reading a paper slot presents the stem (and the
            # analysis when revealed); register it as exposure.
            self.training.record_exposure(
                question['id'], revision=question.get('revision', 1),
                source="paper_browse",
                revealed="analysis" if self.revealed and not blocked else "face",
                root_id=getattr(self.repo, "root_id", None),
                family_key=question_family_key(question))
        self.fill_occurrences(slot['slot'], question)
        self.position.setText(f"第 {index + 1} / {len(self.slots)} 个题位")
        self.previous.setEnabled(index > 0)
        self.next.setEnabled(index < len(self.slots) - 1)
        self.reveal.setEnabled(bool(analyses))
        self.reveal.setToolTip('交卷后可查看解析和套路。' if blocked else '')
        self.layer.setEnabled(bool(analyses) and self.revealed)
        self.start_training.setEnabled(bool(question) and not blocked
                                       and slot['slot']['completeness'] == 'present'
                                       and not question.get('paper_options_incomplete')
                                       and question.get('answer_status', 'provided') == 'provided')
        self.start_training.setToolTip(
            '' if self.start_training.isEnabled() else
            '交卷后可练习此题。' if blocked else '当前题位不适合自动计分。')
        self.drill.setEnabled(bool(self.open_drill and not blocked and self.current_paper and len(self.slots) > 1))
        self.knowledge.setEnabled(bool(self.open_knowledge and question
                                       and not blocked
                                       and self.repo.get('node', question.get('primary_node_id', ''),
                                                         drafts=self.drafts())))

    def start_drill(self):
        if self.current_question and not self.can_reveal(self.current_question):
            return
        if self.open_drill and self.current_paper:
            self.open_drill('paper', self.current_paper)

    def set_slot_buttons(self):
        for button in (self.previous, self.next, self.reveal, self.start_training, self.knowledge, self.drill):
            button.setEnabled(False)
        self.layer.setEnabled(False)

    # ---------- cross-paper links ----------

    def fill_occurrences(self, slot, question):
        """List the same logical question in other papers; never merge them."""
        self.occurrences.clear()
        self.occurrence_targets = []
        if not question:
            self.occurrences.addItem(placeholder('本题没有题目记录，无法比较其他题位。'))
            return
        others = [item for item in self.repo.question_occurrences(question['id'], drafts=self.drafts())
                  if item['slot']['id'] != slot['id']]
        for item in others:
            paper = item['paper']
            number = slot_number_label(item['slot'])
            text = (f"{paper_label(paper)} · {number}"
                    f"（{item['slot'].get('completeness')}）")
            row = QListWidgetItem(text)
            row.setData(ROLE, (paper['id'], item['slot']['id']))
            self.occurrences.addItem(row)
            self.occurrence_targets.append(row.data(ROLE))
        if not others:
            self.occurrences.addItem(placeholder('本题只在这一卷出现过。'))

    def follow_occurrence(self, item):
        target = item.data(ROLE) if item else None
        if target:
            self.jump(*target)

    def jump(self, paper_id, occurrence_id):
        """Open another paper at one slot, from any entry point."""
        if paper_id not in self.papers:
            self.reload()
        self.restore(paper_id)
        self.open_paper(paper_id, occurrence_id=occurrence_id)
        self.sync_tree(self.slot_index)

    # ---------- helpers ----------

    def materials(self, slot, question):
        from .learning.exercises import question_materials
        if not question:
            return {}
        _, materials = question_materials(self.repo, question, drafts=self.drafts())
        _, source_materials = question_materials(self.repo, slot['slot'], drafts=self.drafts())
        if source_materials:
            return source_materials
        return materials

    def images(self, slot, question, materials):
        assets = {}
        if question:
            for aid in question.get('assets', []):
                assets.setdefault(aid)
            for option in question.get('options', []):
                for aid in option.get('asset_ids', []):
                    assets.setdefault(aid)
        for material in materials.values():
            if material:
                for aid in material.get('assets', []):
                    assets.setdefault(aid)
        pictures = {}
        for aid in assets:
            try:
                verified = self.repo.verified_asset(aid)
                picture = self.image_cache.get(verified[1], lambda: verified[2]) if verified else None
            except (OSError, ValueError, RuntimeError):
                picture = None
            pictures[f'xc-asset:{aid}'] = picture
        return pictures

    def layer_changed(self, *_):
        if self.revealed and self.slots:
            self.show_slot(self.slot_index)

    def toggle_reveal(self, checked):
        self.revealed = bool(checked)
        self.reveal.setText('收起解析' if self.revealed else '展开解析')
        if self.slots:
            self.show_slot(self.slot_index)

    def open_selected(self):
        if self.current_question and self.can_reveal(self.current_question):
            self.open_training(self.current_question)

    def open_knowledge_of_slot(self):
        if not (self.open_knowledge and self.current_question):
            return
        if not self.can_reveal(self.current_question):
            return
        question = self.repo.get('question', self.current_question, drafts=self.drafts())
        if question:
            self.open_knowledge(question['primary_node_id'])

    def scope(self):
        """The browse scope this panel currently represents."""
        if not self.current_paper:
            return None
        occurrence = self.slots[self.slot_index]['slot']['id'] if self.slot_index >= 0 else None
        return BrowseScope(axis='paper', paper_id=self.current_paper,
                           occurrence_id=occurrence, drafts=self.drafts())
