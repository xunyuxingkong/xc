"""A read-only question library with safe previews and import preflight."""
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMessageBox,
    QLineEdit, QPushButton, QSplitter, QTabWidget, QVBoxLayout, QWidget,
)

from scripts.import_questions import prepare
from scripts.catalog import MODULES
from .ui_common import ROLE, Debouncer, placeholder
from .rich_text import RichText, read_raster
from .learning.exercises import question_materials
from .paper_panel import PaperBrowsePanel
from .projections import question_family_key
from .training import public_question


class QuestionBankPanel(QWidget):
    PAGE_SIZE = 100

    def __init__(self, repository, training, module, drafts, open_training, *, open_knowledge=None,
                 papers=True, open_drill=None, can_reveal=None):
        super().__init__()
        self.repo, self.training, self.module, self.drafts = repository, training, module, drafts
        # P0-02: the by-question preview honours the same exam lock as the
        # by-paper axis; without a callback there is no lock to apply.
        self.can_reveal = can_reveal or (lambda _identifier: True)
        self.open_training = open_training
        self.open_knowledge = open_knowledge
        self.open_drill = open_drill
        self.knowledge_id = None
        self.page_index = 0
        self.current_question = None
        self.scope_question_ids = None
        self.scope_key = None

        self.search = QLineEdit()
        self.search.setPlaceholderText('搜索题目 ID、题干或材料')
        self.difficulty = QComboBox()
        self.difficulty.addItem('全部难度', None)
        for value in range(1, 6):
            self.difficulty.addItem(f'难度 {value}', value)
        self.source = QComboBox()
        for label, value in (('全部来源', None), ('原创', 'original'),
                             ('考试类来源', 'exam'), ('用户提供', 'user_provided')):
            self.source.addItem(label, value)
        self.question_type = QComboBox()
        self.question_type.addItem('全部题型', None)
        for label, value in (('单选', 'single_choice'), ('多选', 'multiple_choice'), ('计算', 'calculation')):
            self.question_type.addItem(label, value)
        self.progress = QComboBox()
        for label, value in (('全部进度', None), ('未做', 'new'), ('已做', 'attempted'),
                             ('曾经答错', 'wrong'), ('收藏', 'favorite')):
            self.progress.addItem(label, value)
        self.questions = QListWidget()
        self.questions.setUniformItemSizes(True)
        self.questions.setWordWrap(True)
        self.questions.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.questions.currentItemChanged.connect(self.show_question)
        self.page_label = QLabel('第 1 页')
        self.previous = QPushButton('上一页')
        self.next = QPushButton('下一页')
        self.previous.clicked.connect(lambda: self.change_page(-1))
        self.next.clicked.connect(lambda: self.change_page(1))
        self.start_training = QPushButton('在专项训练中作答')
        self.start_training.setProperty('variant', 'primary')
        self.start_training.clicked.connect(self.open_selected)
        self.paper_button = QPushButton('查看原卷题位')
        self.paper_button.clicked.connect(self.open_paper_context)
        self.precheck = QPushButton('预检题目 JSONL')
        self.precheck.clicked.connect(self.preflight_import)
        self.detail = RichText()
        self.detail.setPlainText('选择左侧题目预览（答案已隐藏）')
        self.drill_button = QPushButton('用主知识点组题集')
        self.drill_button.setEnabled(False)
        self.drill_button.setToolTip('把这道题的主知识点下所有题目冻结成题集')
        self.drill_button.clicked.connect(self.start_node_drill)
        self.knowledge_button = QPushButton('打开主知识点')
        self.knowledge_button.setEnabled(False)
        self.knowledge_button.clicked.connect(self.open_selected_knowledge)

        left = QFrame()
        left.setObjectName("PaneCard")
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(16, 14, 16, 14)
        left_layout.setSpacing(8)
        left_layout.addWidget(self.search)
        type_row = QHBoxLayout()
        type_row.setSpacing(8)
        type_row.addWidget(self.difficulty, 1)
        type_row.addWidget(self.question_type, 1)
        left_layout.addLayout(type_row)
        scope_row = QHBoxLayout()
        scope_row.setSpacing(8)
        scope_row.addWidget(self.source, 1)
        scope_row.addWidget(self.progress, 1)
        left_layout.addLayout(scope_row)
        listing = QLabel("题目列表")
        listing.setObjectName("SectionTitle")
        left_layout.addSpacing(2)
        left_layout.addWidget(listing)
        left_layout.addWidget(self.questions, 1)
        pages = QHBoxLayout()
        pages.addWidget(self.previous)
        pages.addStretch()
        self.page_label.setObjectName("Caption")
        pages.addWidget(self.page_label)
        pages.addStretch()
        pages.addWidget(self.next)
        left_layout.addLayout(pages)
        left_layout.addWidget(self.start_training)
        actions = QHBoxLayout()
        actions.setSpacing(8)
        actions.addWidget(self.paper_button, 1)
        actions.addWidget(self.precheck, 1)
        left_layout.addLayout(actions)
        right = QFrame()
        right.setObjectName("PaneCard")
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(18, 14, 18, 14)
        right_layout.setSpacing(10)
        preview_caption = QLabel("题目预览")
        preview_caption.setObjectName("SectionTitle")
        right_layout.addWidget(preview_caption)
        right_layout.addWidget(self.detail, 1)
        drill_row = QHBoxLayout()
        drill_row.setSpacing(8)
        drill_row.addWidget(self.knowledge_button)
        drill_row.addWidget(self.drill_button)
        drill_row.addStretch()
        right_layout.addLayout(drill_row)
        split = QSplitter()
        split.addWidget(left)
        split.addWidget(right)
        split.setSizes([440, 650])
        self.paper_browse = None
        if papers:
            self.paper_browse = PaperBrowsePanel(repository, drafts, open_training,
                                                 open_knowledge=open_knowledge,
                                                 open_drill=open_drill, can_reveal=can_reveal, training=training)
            self.axes = QTabWidget()
            self.axes.setObjectName('InnerTabs')
            self.axes.addTab(split, '按题目')
            self.axes.addTab(self.paper_browse, '按原卷')
            body = self.axes
        else:
            body = split
            self.paper_button.hide()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(body)

        self._filter_debounce = Debouncer(self, self.filters_changed)
        self.search.textChanged.connect(self._filter_debounce.schedule)
        for field in (self.difficulty, self.source, self.question_type, self.progress):
            field.currentIndexChanged.connect(self.filters_changed)
        self.reload()

    def filters_changed(self, *_):
        self.page_index = 0
        self.reload()

    def change_page(self, direction):
        if direction < 0 and self.page_index == 0:
            return
        if direction > 0 and not self.next.isEnabled():
            return
        self.page_index += direction
        self.reload()

    def reload(self, *_):
        if self.paper_browse is not None and self.paper_browse.isVisible():
            self.paper_browse.reload()
        query = self.search.text().strip().casefold()
        difficulty = self.difficulty.currentData()
        source = self.source.currentData()
        kind = self.question_type.currentData()
        progress = self.progress.currentData()
        attempted = self.training.attempted_question_ids() if progress in {'new', 'attempted'} else set()
        wrong = self.training.wrong_question_ids() if progress == 'wrong' else set()
        favorites = self.training.favorite_question_ids() if progress == 'favorite' else set()

        def matches(question):
            if self.scope_question_ids is not None and question['id'] not in self.scope_question_ids:
                return False
            if difficulty is not None and question.get('difficulty') != difficulty:
                return False
            if source and question.get('source', {}).get('type') != source:
                return False
            if kind and question.get('question_type') != kind:
                return False
            if ((progress == 'new' and question['id'] in attempted)
                    or (progress == 'attempted' and question['id'] not in attempted)
                    or (progress == 'wrong' and question['id'] not in wrong)
                    or (progress == 'favorite' and question['id'] not in favorites)):
                return False
            return True

        selected = self.repo.search('question', query, self.module(), drafts=self.drafts(),
                                    limit=self.PAGE_SIZE + 1, offset=self.page_index * self.PAGE_SIZE,
                                    matches=matches if difficulty is not None or source or kind or progress or self.scope_question_ids is not None else None)
        if not selected and self.page_index:
            self.page_index = 0
            self.reload()
            return
        has_next = len(selected) > self.PAGE_SIZE
        current_id = self.current_question
        self.questions.clear()
        for question in selected[:self.PAGE_SIZE]:
            status = '待审核 · ' if question.get('status') != 'published' else ''
            # Step 4: list rows carry no stem -- browsing a page must
            # not expose 100 questions; only the opened preview does.
            label = f"{status}{question['id']} · {MODULES[question['module']][0]}"
            item = QListWidgetItem(label, self.questions)
            item.setData(ROLE, question['id'])
            item.setToolTip(label)
            if question['id'] == current_id:
                self.questions.setCurrentItem(item)
        # No auto-select: construction/reload must not burn the first
        # question as exposed before the learner opens it.
        if not self.questions.count():
            self.questions.addItem(placeholder('当前筛选没有可用题目。'))
            self.show_question(None)
        self.previous.setEnabled(self.page_index > 0)
        self.next.setEnabled(has_next)
        self.page_label.setText(f'第 {self.page_index + 1} 页')

    def set_context(self, snapshot, scope):
        key = (snapshot.revision, scope)
        if key == self.scope_key:
            return
        self.scope_key = key
        self.scope_question_ids = {item['id'] for item in snapshot.exercises(scope)}
        self.page_index = 0
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self.reload()

    def _locked(self, identifier):
        return bool(identifier) and not self.can_reveal(identifier)

    def _blocked_now(self):
        """Re-ask the lock for an action on a preview opened before the exam."""
        if not self._locked(self.current_question):
            return False
        self.show_question(self.questions.currentItem())
        return True

    def show_question(self, item, *_):
        identifier = item.data(ROLE) if item else None
        question = self.repo.get('question', identifier, drafts=self.drafts()) if identifier else None
        self.current_question = question['id'] if question else None
        blocked = bool(question) and self._locked(question['id'])
        self.start_training.setEnabled(bool(question) and not blocked)
        self.start_training.setToolTip('交卷后可练习此题。' if blocked else '')
        self.paper_button.setEnabled(bool(self.paper_browse and question and not blocked
                                          and self.occurrences_of(question['id'])))
        self.knowledge_id = question.get('primary_node_id') if question else None
        self.knowledge_button.setEnabled(bool(self.open_knowledge and self.knowledge_id and not blocked
                                              and self.repo.get('node', self.knowledge_id, drafts=self.drafts())))
        self.knowledge_button.setToolTip('交卷后可查看主知识点。' if blocked else '')
        self.drill_button.setEnabled(bool(self.open_drill and self.knowledge_id and not blocked))
        self.drill_button.setToolTip('交卷后可用主知识点组题集。' if blocked
                                      else '把这道题的主知识点下所有题目冻结成题集')
        if not question:
            self.detail.setPlainText('选择左侧题目预览（答案已隐藏）')
            return
        enriched = self.repo.with_family(question) \
            if hasattr(self.repo, "with_family") else question
        if "reserved" in (enriched.get("partition_roles") or []):
            # Fail-closed: bank preview presents the stem and records
            # exposure, which would burn unseen eligibility. Reserved
            # questions are only presented by 未见复测.
            self.start_training.setEnabled(False)
            self.paper_button.setEnabled(False)
            self.knowledge_button.setEnabled(False)
            self.drill_button.setEnabled(False)
            self.knowledge_id = None
            self.detail.setPlainText(
                '保留题：为保护未见复测资格，题库不呈现题面与知识点，'
                '也不记曝光。保留题只在「未见复测」中呈现。')
            return
        # Step 2: bank preview presents the stem; register before the
        # public projection drops family/hash identity fields.
        self.training.record_exposure(
            question['id'], revision=question.get('revision', 1),
            source="question_bank", root_id=getattr(self.repo, "root_id", None),
            entry_point="question_bank", shown_scope="options",
            family_key=question_family_key(enriched))
        question = public_question(question)
        lines = [f"{question['id']} · {MODULES[question['module']][0]} · "
                 f"难度 {question.get('difficulty', '未标注')} · 状态 {question['status']}"]
        source = question.get('source') or {}
        lines.append(f"来源类型：{source.get('type', '未标注')} · {source.get('reference', '')}")
        if source.get('verified') is False:
            lines.append('来源尚未核实。')
        group, materials = question_materials(self.repo, question, drafts=self.drafts())
        if group:
            lines.append(f"题组：{group.get('title', group['id'])} · 共 {len(group['question_ids'])} 道")
        assets = dict.fromkeys(question.get('assets', []))
        for material_id, material in materials.items():
            if material:
                lines.append(f"## {material['title']}\n\n{material['body_markdown']}")
                assets.update(dict.fromkeys(material.get('assets', [])))
            else:
                lines.append(f"材料不可用（{material_id}）")
        lines.append(f"## 题干\n\n{question['stem']}")
        options = []
        for option in question['options']:
            content = option.get('text')
            if not content and option.get('latex'):
                content = '$' + option['latex'] + '$'
            if not content:
                content = option.get('alt') or '（含受控附件）'
            options.append(f"- {option['key']}. {content}")
            for aid in option.get('asset_ids', []):
                assets.setdefault(aid)
                options.append(f"\n  ![选项 {option['key']} 附图](xc-asset:{aid})")
        lines.append('## 选项\n\n' + '\n'.join(options))
        if blocked:
            lines.append('> 本题属于尚未交卷的模考。交卷后可查看主知识点并组题集。')
        else:
            lines.append(f"主知识点：{question.get('primary_node_id', '未关联')}")
        images = {}
        for aid in assets:
            try:
                path = self.repo.asset_path(aid)
                picture = read_raster(path) if path else None
            except (OSError, ValueError, RuntimeError):
                picture = None
            images[f'xc-asset:{aid}'] = picture
            if picture is None or picture.isNull():
                lines.append(f"图片不可用（{aid}）")
        self.detail.markdown('\n\n'.join(lines), images=images)

    def occurrences_of(self, identifier):
        return self.repo.question_occurrences(identifier, drafts=self.drafts())

    def open_paper_context(self):
        """Cross-axis jump: from a question list straight to its paper slot."""
        if self._blocked_now():
            return
        if not (self.paper_browse and self.current_question):
            return
        rows = self.occurrences_of(self.current_question)
        if not rows:
            return
        self.axes.setCurrentWidget(self.paper_browse)
        self.paper_browse.jump(rows[0]["paper"]["id"], rows[0]["slot"]["id"])

    def open_selected(self):
        if self._blocked_now():
            return
        item = self.questions.currentItem()
        identifier = item.data(ROLE) if item else None
        if identifier:
            self.open_training(identifier)

    def start_node_drill(self):
        if self._blocked_now():
            return
        if self.open_drill and self.knowledge_id:
            self.open_drill('node', self.knowledge_id)

    def open_selected_knowledge(self):
        if self._blocked_now():
            return
        if self.open_knowledge and self.knowledge_id:
            self.open_knowledge(self.knowledge_id)

    def preflight_import(self):
        filename, _ = QFileDialog.getOpenFileName(self, '选择待预检题目 JSONL', '', 'JSONL 文件 (*.jsonl)')
        if not filename:
            return
        try:
            changes, _, identifiers = prepare(self.repo.root, Path(filename))
        except (OSError, ValueError, RuntimeError) as error:
            QMessageBox.warning(self, '题目预检未通过', str(error))
            return
        files = '\n'.join(sorted(changes))
        QMessageBox.information(
            self, '题目预检通过',
            f"{len(identifiers)} 道草稿题目通过结构及引用预检，涉及 {len(changes)} 个受管文件：\n{files}\n\n"
            '本页面只做预检，不写入题库。需要写入时，请使用项目导入 CLI 的显式 --apply。')
