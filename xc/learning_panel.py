"""Local attempt history, mistakes, review schedule and descriptive statistics."""
import sqlite3
from datetime import datetime, timezone
from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QGridLayout, QHBoxLayout,
    QInputDialog, QLabel, QLineEdit,
    QDateEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton,
    QSplitter, QTabWidget, QVBoxLayout, QWidget,
)

from scripts.catalog import MODULES
from .desktop import ROLE, placeholder
from .learning_export import export_records_csv, export_records_json
from .learning_metrics import knowledge_coverage
from .rich_text import RichText
from .trend_chart import TrendChart

REASONS = ('题型识别错误', '公式或规则不熟', '条件遗漏', '计算失误', '单位错误', '选项辨析', '时间不足', '其他')


class LearningPanel(QWidget):
    def __init__(self, practice, module, drafts):
        super().__init__()
        self.practice, self.module, self.drafts = practice, module, drafts
        self.training = practice.training
        self.history = QListWidget()
        self.history.itemActivated.connect(self.show_history_detail)
        self.history_rows = []
        self.history_record_source = QComboBox()
        for label, value in (('专项训练', 'training'), ('模拟考试', 'exam'), ('训练与考试', 'all')):
            self.history_record_source.addItem(label, value)
        self.history_difficulty = QComboBox()
        self.history_difficulty.addItem('全部难度', None)
        for value in range(1, 6):
            self.history_difficulty.addItem(f'难度 {value}', value)
        self.history_question_source = QComboBox()
        for label, value in (('全部题目来源', None), ('原创', 'original'),
                             ('考试类来源', 'exam'), ('用户提供', 'user_provided')):
            self.history_question_source.addItem(label, value)
        self.history_category = QComboBox()
        self.history_model = QComboBox()
        self.history_node = QLineEdit()
        self.history_node.setPlaceholderText('知识点 ID 或标题')
        self._reload_history_categories()
        self.history_category.currentIndexChanged.connect(self._history_category_changed)
        for field in (self.history_record_source, self.history_difficulty, self.history_question_source,
                      self.history_model):
            field.currentIndexChanged.connect(self.reload)
        self.history_node.textChanged.connect(self.reload)
        self.reviews = QListWidget()
        self.stats = QLabel()
        self.stats.setObjectName("Caption")
        self.stats.setWordWrap(True)
        panel = QWidget()
        filters = QHBoxLayout()
        self.due_only = QCheckBox("只看到期")
        self.include_paused = QCheckBox("包括暂停 / 已掌握")
        self.review_node = QLineEdit()
        self.review_node.setPlaceholderText('筛选知识点 ID 或标题')
        self.review_node.textChanged.connect(self.reload)
        for field in (self.due_only, self.include_paused):
            filters.addWidget(field)
            field.toggled.connect(self.reload)
        settings = QPushButton("复习间隔")
        settings.clicked.connect(self.configure_intervals)
        filters.addWidget(settings)
        filters.addWidget(self.review_node)
        filters.addStretch()
        controls = QHBoxLayout()
        for label, action in (("原作答与解析", self.show_review), ("编辑错因", self.reason), ("重做", self.retry),
                              ("答对：延长间隔", lambda: self.update_review(True)),
                              ("答错：重置间隔", lambda: self.update_review(False)),
                              ("标记已掌握", self.mark_mastered),
                              ("暂停 / 恢复", self.toggle_review)):
            button = QPushButton(label)
            button.clicked.connect(action)
            controls.addWidget(button)
        left = QVBoxLayout(panel)
        left.addLayout(filters)
        left.addWidget(self.reviews)
        self.reviews.itemActivated.connect(self.show_review)
        left.addLayout(controls)
        self.tabs = QTabWidget()
        self.tabs.setObjectName("InnerTabs")
        history_page = QWidget()
        history_layout = QVBoxLayout(history_page)
        history_filters = QGridLayout()
        history_filters.addWidget(QLabel('记录来源'), 0, 0)
        history_filters.addWidget(self.history_record_source, 0, 1)
        history_filters.addWidget(QLabel('难度'), 0, 2)
        history_filters.addWidget(self.history_difficulty, 0, 3)
        history_filters.addWidget(QLabel('题目来源'), 0, 4)
        history_filters.addWidget(self.history_question_source, 0, 5)
        history_filters.addWidget(QLabel('一级分类'), 1, 0)
        history_filters.addWidget(self.history_category, 1, 1)
        history_filters.addWidget(QLabel('二级模型'), 1, 2)
        history_filters.addWidget(self.history_model, 1, 3)
        history_filters.addWidget(QLabel('知识点'), 1, 4)
        history_filters.addWidget(self.history_node, 1, 5)
        history_layout.addLayout(history_filters)
        history_layout.addWidget(self.history)
        self.tabs.addTab(history_page, "作答历史")
        self.tabs.addTab(panel, "错题与复习")
        summary = QWidget()
        summary_layout = QVBoxLayout(summary)
        date_filters = QHBoxLayout()
        self.use_dates = QCheckBox('按提交日期筛选')
        self.from_date = QDateEdit(QDate.currentDate().addDays(-29))
        self.to_date = QDateEdit(QDate.currentDate())
        date_filters.addWidget(self.use_dates)
        for label, field in (('从', self.from_date), ('至', self.to_date)):
            field.setCalendarPopup(True)
            field.setDisplayFormat('yyyy-MM-dd')
            field.setEnabled(False)
            self.use_dates.toggled.connect(field.setEnabled)
            field.dateChanged.connect(self.reload)
            date_filters.addWidget(QLabel(label))
            date_filters.addWidget(field)
        self.use_dates.toggled.connect(self.reload)
        date_filters.addStretch()
        summary_layout.addLayout(date_filters)
        summary_layout.addWidget(self.stats)
        self.trend = TrendChart()
        summary_layout.addWidget(self.trend)
        summary_layout.addStretch()
        self.tabs.addTab(summary, "学习统计")
        self._build_memory_cards()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        layout.addWidget(self.tabs)
        reload = QPushButton("刷新")
        reload.clicked.connect(self.reload)
        export = QPushButton("导出筛选记录 CSV / JSON")
        export.clicked.connect(self.export_history)
        footer = QHBoxLayout()
        footer.addStretch()
        footer.addWidget(export)
        footer.addWidget(reload)
        layout.addLayout(footer)

    def reload(self):
        module, drafts = self.module(), self.drafts()
        self._reload_history_categories()
        self.history.clear()
        self.history_rows = self._visible_history_rows()
        for row in self.history_rows:
            result = "正确" if row["correct"] else "错误"
            source = '考试' if row.get('source_kind') == 'exam' else '训练'
            elapsed = f" · {row['elapsed_ms']/1000:.1f} 秒" if row.get('elapsed_ms') else ''
            node = f" · {row.get('node_title')}" if row.get('node_title') else ''
            item = QListWidgetItem(f"{row['submitted_at']} UTC · {source} · {row['question_id']} · "
                                   f"{result}{elapsed}{node}", self.history)
            item.setData(ROLE, row)
        for question_id, data in self.training.legacy_history():
            q = self.practice.repo.get("question", question_id, drafts=drafts)
            if q and q["module"] == module and self.history_record_source.currentData() != 'exam':
                answer = data["answer"] or "未答"
                self.history.addItem(f"旧网页 · {question_id} · {answer} · 题目版本未确认")
        self.reviews.clear()
        query = self.review_node.text().strip().casefold()
        nodes = {}
        for row in self.training.review_items(drafts=drafts, due_only=self.due_only.isChecked(),
                                              include_paused=self.include_paused.isChecked()):
            if row["module"] == module:
                node_id = row['node_id'] or ''
                if query and query not in node_id.casefold():
                    if node_id not in nodes:
                        nodes[node_id] = self.practice.repo.get('node', node_id, drafts=drafts) if node_id else None
                    node = nodes[node_id]
                    if node is None or query not in node['meta']['title'].casefold():
                        continue
                state = {"paused": "已暂停 · ", "mastered": "已掌握 · "}.get(row["state"], "")
                item = QListWidgetItem(f"{state}{row['due']} · {row['question_id']} · {row['reason'] or '未记录错因'}", self.reviews)
                item.setData(ROLE, row)
        if not self.history.count():
            self.history.addItem(placeholder("完成一次专项训练后，作答记录会显示在这里。"))
        if not self.reviews.count():
            self.reviews.addItem(placeholder("暂无待复习题目。答错的题会自动进入复习计划。"))
        self.refresh_statistics()
        self.reload_memory_cards()

    def _reload_history_categories(self):
        category_id = self.history_category.currentData()
        self.history_category.blockSignals(True)
        self.history_category.clear()
        self.history_category.addItem('全部一级分类', None)
        tree = self.practice.repo.tree()
        module_tree = next((item for item in tree if item.get('id') == self.module()), None)
        categories = module_tree.get('categories', []) if module_tree else []
        for category in categories:
            self.history_category.addItem(category['name'], category['id'])
        index = self.history_category.findData(category_id)
        self.history_category.setCurrentIndex(max(0, index))
        self.history_category.blockSignals(False)
        self._reload_history_models()

    def _reload_history_models(self):
        model_id = self.history_model.currentData()
        selected_category = self.history_category.currentData()
        self.history_model.blockSignals(True)
        self.history_model.clear()
        self.history_model.addItem('全部二级模型', None)
        tree = self.practice.repo.tree()
        module_tree = next((item for item in tree if item.get('id') == self.module()), None)
        categories = module_tree.get('categories', []) if module_tree else []
        for category in categories:
            if selected_category is not None and category['id'] != selected_category:
                continue
            for model in category.get('models', []):
                self.history_model.addItem(model['name'], model['id'])
        index = self.history_model.findData(model_id)
        self.history_model.setCurrentIndex(max(0, index))
        self.history_model.blockSignals(False)

    def _history_category_changed(self, *_):
        self._reload_history_models()
        self.reload()

    def _visible_history_rows(self):
        module, drafts = self.module(), self.drafts()
        source = self.history_record_source.currentData()
        rows = self.training.history() if source == 'training' else self.training.exam_history() if source == 'exam' else (
            self.training.history() + self.training.exam_history())
        query = self.history_node.text().strip().casefold()
        category_id, model_id = self.history_category.currentData(), self.history_model.currentData()
        difficulty, question_source = self.history_difficulty.currentData(), self.history_question_source.currentData()
        start = self.from_date.date().toString(Qt.DateFormat.ISODate) if self.use_dates.isChecked() else None
        end = self.to_date.date().toString(Qt.DateFormat.ISODate) if self.use_dates.isChecked() else None
        node_cache = {}
        filtered = []
        for original in rows:
            if original['module'] != module or (not drafts and original['status'] != 'published'):
                continue
            if difficulty is not None and original.get('difficulty') != difficulty:
                continue
            if question_source and original.get('question_source') != question_source:
                continue
            node_id = original.get('primary_node_id') or ''
            if node_id not in node_cache:
                node = self.practice.repo.get('node', node_id, drafts=drafts) if node_id else None
                node_cache[node_id] = node['meta'] if node else {}
            meta = node_cache[node_id]
            if category_id and meta.get('category_id') != category_id:
                continue
            if model_id and meta.get('model_id') != model_id:
                continue
            if query and query not in node_id.casefold() and query not in meta.get('title', '').casefold():
                continue
            submitted = datetime.fromisoformat(original['submitted_at'])
            submitted_date = submitted.replace(tzinfo=timezone.utc).astimezone().date().isoformat()
            if (start and submitted_date < start) or (end and submitted_date > end):
                continue
            row = dict(original, node_title=meta.get('title'), category_id=meta.get('category_id'),
                       model_id=meta.get('model_id'))
            filtered.append(row)
        return sorted(filtered, key=lambda row: row['submitted_at'], reverse=True)

    def _build_memory_cards(self):
        page = QWidget()
        self.card_list = QListWidget()
        self.card_list.currentItemChanged.connect(self.show_memory_card)
        self.card_due_only = QCheckBox('只看新卡和到期卡')
        self.card_due_only.setChecked(True)
        self.card_due_only.toggled.connect(self.reload_memory_cards)
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.addWidget(self.card_due_only)
        left_layout.addWidget(self.card_list)

        self.card_title = QLabel('选择一张公式或规则卡')
        self.card_title.setObjectName('PageTitle')
        self.card_prompt = QLabel('先尝试主动回忆，再显示原知识内容。')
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
        actions.addStretch()
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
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
        self.memory_page = page
        self.tabs.addTab(page, '公式与规则记忆卡')
        self.reload_memory_cards()

    def reload_memory_cards(self, *_):
        selected = self.card_list.currentItem()
        selected_key = selected.data(ROLE) if selected else None
        self.card_list.clear()
        states = self.training.memory_card_states()
        today = QDate.currentDate().toString(Qt.DateFormat.ISODate)
        entries = []
        for node in self.practice.repo.search('node', '', self.module(), drafts=self.drafts(), limit=-1):
            meta = node['meta']
            for kind, records in (('formula', meta.get('formulas', [])), ('rule', meta.get('rules', []))):
                for record in records:
                    identifier = record.get('id')
                    if not identifier:
                        continue
                    state = states.get((kind, identifier))
                    due = state['due'] if state else None
                    if self.card_due_only.isChecked() and due and due > today:
                        continue
                    title = record.get('name') or record.get('title') or identifier
                    entries.append((due or '', title.casefold(), kind, identifier, meta, record, state))
        entries.sort(key=lambda entry: (entry[0] > today if entry[0] else False, entry[0], entry[1], entry[3]))
        for _, _, kind, identifier, meta, record, state in entries:
            title = record.get('name') or record.get('title') or identifier
            if state is None:
                status = '新卡'
            elif state['due'] <= today:
                status = '到期'
            else:
                status = f"下次 {state['due']}"
            item = QListWidgetItem(f"{'公式' if kind == 'formula' else '规则'} · {title} · {status}",
                                   self.card_list)
            item.setData(ROLE, {'kind': kind, 'id': identifier, 'node_id': meta['id'],
                                'node_title': meta['title'], 'record': record, 'state': state})
            if selected_key and (kind, identifier) == (selected_key['kind'], selected_key['id']):
                self.card_list.setCurrentItem(item)
        if self.card_list.count():
            if self.card_list.currentItem() is None:
                self.card_list.setCurrentRow(0)
        else:
            self.card_list.addItem(placeholder('当前模块没有可复习的公式或规则。'))
            self.show_memory_card(None)

    def show_memory_card(self, item, *_):
        entry = item.data(ROLE) if item else None
        self.card_revealed = False
        self.card_answer.setVisible(False)
        self.card_answer.setPlainText('')
        self.again_card.setEnabled(False)
        self.remembered_card.setEnabled(False)
        self.reveal_card.setEnabled(bool(entry))
        self.card_status.setText('')
        if not entry:
            self.card_title.setText('选择一张公式或规则卡')
            self.card_prompt.setText('先尝试主动回忆，再显示原知识内容。')
            return
        record = entry['record']
        title = record.get('name') or record.get('title') or entry['id']
        self.card_title.setText(f"{entry['node_title']} · {title}")
        self.card_prompt.setText(f"{'公式' if entry['kind'] == 'formula' else '规则'}：请先尝试回忆核心表达、适用条件和边界。")
        state = entry['state']
        self.card_status.setText(f"引用 {entry['id']} · 已复习 {state['review_count']} 次 · 下次 {state['due']}"
                                 if state else f"引用 {entry['id']} · 尚未复习")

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
            self.card_status.setText(f"已记录。按当前本地复习间隔，下次复习在 {days} 天后。")
            self.reload_memory_cards()
        except (OSError, ValueError, sqlite3.Error) as error:
            QMessageBox.warning(self, '无法保存记忆卡进度', str(error))

    def refresh_statistics(self, *_):
        module, drafts = self.module(), self.drafts()
        start = end = None
        if self.use_dates.isChecked():
            start = self.from_date.date().toString(Qt.DateFormat.ISODate)
            end = self.to_date.date().toString(Qt.DateFormat.ISODate)
            if start > end:
                self.stats.setText('开始日期须早于或等于结束日期。')
                self.trend.set_history([])
                return
        items = self.training.statistics(
            module=module, drafts=drafts, from_date=start, to_date=end,
            source=self.history_record_source.currentData(),
            difficulty=self.history_difficulty.currentData(),
            question_source=self.history_question_source.currentData(),
            node_ids=self._selected_node_ids()).get(module)
        label = MODULES[module][0]
        self.trend.set_history(self.history_rows)
        coverage = knowledge_coverage(self._scoped_node_ids(),
                                      {row.get('primary_node_id') for row in self.history_rows
                                       if row.get('primary_node_id')})
        coverage_label = ('当前筛选没有可计入的知识节点。' if coverage is None else
                          f"当前可见知识覆盖 {coverage['practiced']}/{coverage['available']} "
                          f"（{coverage['rate']:.1%}）" + ('，范围含待审核预览。' if drafts else '。'))
        if not items:
            self.stats.setText(f"{label}暂无可统计的已提交作答。\n{coverage_label}")
            return
        first = (f"{items['first_correct']}/{items['first']}（{items['first_correct']/items['first']:.1%}）"
                 if items['first'] else '暂无记录')
        repeated = (f"{items['repeat_correct']}/{items['repeat']}（{items['repeat_correct']/items['repeat']:.1%}）"
                    if items['repeat'] else '暂无记录')
        average = (f"{items['average_elapsed_ms']/1000:.1f} 秒（{items['elapsed_count']} 条）"
                   if items['average_elapsed_ms'] is not None else '暂无有效用时')
        source_label = self.history_record_source.currentText()
        self.stats.setText(f"{label} · {source_label}\n已做不同题目 {items['questions']} 道\n"
                           f"首次正确 {first}，重做正确 {repeated}\n平均有效用时 {average}\n"
                           f"{coverage_label}")

    def _selected_node_ids(self):
        category_id = self.history_category.currentData()
        model_id = self.history_model.currentData()
        query = self.history_node.text().strip().casefold()
        if not category_id and not model_id and not query:
            return None
        return self._scoped_node_ids()

    def _scoped_node_ids(self):
        category_id = self.history_category.currentData()
        model_id = self.history_model.currentData()
        query = self.history_node.text().strip().casefold()
        result = set()
        for node in self.practice.repo.search('node', '', self.module(), drafts=self.drafts(), limit=-1):
            meta = node['meta']
            if category_id and meta.get('category_id') != category_id:
                continue
            if model_id and meta.get('model_id') != model_id:
                continue
            if query and query not in meta['id'].casefold() and query not in meta['title'].casefold():
                continue
            result.add(meta['id'])
        return result

    def row(self):
        item = self.reviews.currentItem()
        return item.data(ROLE) if item else None

    def show_history_detail(self, item, *_):
        record = item.data(ROLE) if item else None
        if not record or not record.get('attempt_id'):
            return
        try:
            detail = (self.training.exam_detail(record['attempt_id'], record['question_id'], drafts=self.drafts())
                      if record.get('source_kind') == 'exam' else
                      self.training.attempt_detail(record['attempt_id'], drafts=self.drafts()))
        except (OSError, ValueError, sqlite3.Error) as error:
            QMessageBox.warning(self, '无法读取历史作答', str(error))
            return
        if not detail:
            return
        question, answer = detail['question'], detail['answer']
        answer_text = '未答' if answer is None else '、'.join(answer) if isinstance(answer, list) else str(answer)
        expected = (question.get('grading') or {}).get('answers') or question['correct_answer']
        options = '\n'.join(f"- {option['key']}. {option.get('text') or option.get('alt', '')}"
                            for option in question['options'])
        materials = [material['title'] + '\n\n' + material['body_markdown']
                     for material in question.get('materials', [])]
        result = '正确' if detail['correct'] else '错误'
        mode = '考试记录' if record.get('source_kind') == 'exam' else '专项训练'
        elapsed = (f" · 用时 {detail['elapsed_ms'] / 1000:.1f} 秒"
                   if detail.get('elapsed_ms') is not None else '')
        source_ref = (question.get('source') or {}).get('reference', '')
        lines = [f"{question['id']} · 版本 {detail['revision']} · {mode} · {result}{elapsed}",
                 *materials, question['stem'], options,
                 f"原作答：{answer_text}\n\n参考答案：{'、'.join(expected)}"]
        if source_ref:
            lines.append(f"题目来源记录：{source_ref}")
        lines.extend(solution['content'] for solution in question['solutions'])
        dialog = QDialog(self)
        dialog.setWindowTitle('历史作答与解析')
        dialog.resize(700, 520)
        layout = QVBoxLayout(dialog)
        content = RichText()
        content.markdown('\n\n'.join(lines))
        layout.addWidget(content)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(dialog.reject)
        identifier = question.get('primary_node_id')
        node = self.practice.repo.get('node', identifier, drafts=self.drafts()) if identifier else None
        if node:
            go = buttons.addButton('打开关联知识', QDialogButtonBox.ButtonRole.ActionRole)

            def open_node():
                dialog.accept()
                self.window().open_knowledge(identifier)

            go.clicked.connect(open_node)
        layout.addWidget(buttons)
        dialog.exec()
        dialog.deleteLater()

    def reason(self):
        row = self.row()
        if row:
            choices = list(dict.fromkeys([row['reason'], *REASONS]))
            value, accepted = QInputDialog.getItem(self, '录入错因', '选择错因，或输入自定义说明', choices, 0, True)
            if accepted:
                try:
                    self.training.set_reason(row["attempt_id"], value)
                    self.reload()
                except (OSError, ValueError, sqlite3.Error) as error:
                    QMessageBox.warning(self, '保存错因失败', str(error))

    def show_review(self, *_):
        row = self.row()
        try:
            detail = self.training.review_detail(row['attempt_id'], drafts=self.drafts()) if row else None
        except (OSError, ValueError, sqlite3.Error) as error:
            QMessageBox.warning(self, '无法读取原作答', str(error))
            return
        if not detail:
            return
        question, answer, revision = detail
        answer = '、'.join(answer) if isinstance(answer, list) else answer
        expected = (question.get('grading') or {}).get('answers') or question['correct_answer']
        options = '\n'.join(f"- {option['key']}. {option.get('text') or option.get('alt', '')}"
                            for option in question['options'])
        material = [item['title'] + '\n\n' + item['body_markdown'] for item in question.get('materials', [])]
        source = '\n\n'.join([f"{row['question_id']} · 版本 {revision}", *material, question['stem'], options,
                               f"原作答：{answer}\n\n参考答案：{'、'.join(expected)}",
                               *(solution['content'] for solution in question['solutions'])])
        dialog = QDialog(self)
        dialog.setWindowTitle('原作答与解析')
        dialog.resize(680, 500)
        layout = QVBoxLayout(dialog)
        content = RichText()
        content.markdown(source)
        layout.addWidget(content)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(dialog.reject)
        identifier = question.get('primary_node_id')
        node = self.practice.repo.get('node', identifier, drafts=self.drafts()) if identifier else None
        if node:
            go = buttons.addButton('打开当前知识', QDialogButtonBox.ButtonRole.ActionRole)
            def open_node():
                dialog.accept()
                self.window().open_knowledge(node['meta']['id'])
            go.clicked.connect(open_node)
        layout.addWidget(buttons)
        dialog.exec()
        dialog.deleteLater()

    def retry(self):
        row = self.row()
        if row:
            self.window().open_training(row["question_id"], retry=True)

    def update_review(self, correct):
        row = self.row()
        if row:
            try:
                self.training.review(row["attempt_id"], correct)
                self.reload()
            except (OSError, ValueError, sqlite3.Error) as error:
                QMessageBox.warning(self, "无法更新复习", str(error))

    def toggle_review(self):
        row = self.row()
        if row:
            try:
                self.training.set_review_active(row["attempt_id"], not row["active"])
                self.reload()
            except (OSError, ValueError, sqlite3.Error) as error:
                QMessageBox.warning(self, '无法更新复习', str(error))

    def mark_mastered(self):
        row = self.row()
        if row:
            try:
                self.training.set_review_mastered(row["attempt_id"])
                self.reload()
            except (OSError, ValueError, sqlite3.Error) as error:
                QMessageBox.warning(self, '无法更新复习', str(error))

    def configure_intervals(self):
        try:
            current = ", ".join(map(str, self.training.review_intervals()))
        except (OSError, ValueError, sqlite3.Error) as error:
            QMessageBox.warning(self, '无法读取复习间隔', str(error))
            return
        value, accepted = QInputDialog.getText(self, "设置复习间隔", "输入递增的天数，用逗号分隔：", text=current)
        if accepted:
            try:
                parts = value.replace("，", ",").split(",")
                if any(not part.strip().isascii() or not part.strip().isdecimal() for part in parts):
                    raise ValueError("请输入用逗号分隔的整数天数。")
                intervals = [int(part.strip()) for part in parts]
                self.training.set_review_intervals(intervals)
            except (OSError, ValueError, sqlite3.Error) as error:
                QMessageBox.warning(self, "复习间隔无效", str(error))

    def export_history(self):
        filename, selected = QFileDialog.getSaveFileName(
            self, "导出筛选后的学习记录", "学习记录.csv", "CSV 文件 (*.csv);;JSON 文件 (*.json)")
        if not filename:
            return
        json_export = selected.startswith('JSON') or filename.casefold().endswith('.json')
        suffix = '.json' if json_export else '.csv'
        if not filename.casefold().endswith(suffix):
            filename += suffix
        try:
            count = (export_records_json(self.history_rows, filename) if json_export
                     else export_records_csv(self.history_rows, filename))
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "导出失败", str(error))
            return
        QMessageBox.information(self, "导出完成", f"已导出 {count} 条记录到：\n{filename}")
