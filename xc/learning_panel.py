"""Local attempt history, mistakes, review schedule and descriptive statistics."""
import sqlite3
from datetime import datetime, timezone
from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QGridLayout, QHBoxLayout,
    QInputDialog, QLabel, QLineEdit,
    QDateEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton,
    QFrame, QTabWidget, QTextEdit, QVBoxLayout, QWidget,
)

from scripts.catalog import MODULES
from .ui_common import ROLE, Debouncer, placeholder
from .learning.analytics import LearningAnalytics
from .learning.recall import MemoryCardPanel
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
        self.analytics = LearningAnalytics(practice.repo, self.training)
        self.history = QListWidget()
        self.history.setUniformItemSizes(True)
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
        self._reload_debounce = Debouncer(self, self.reload)
        self.history_node.textChanged.connect(self._reload_debounce.schedule)
        self.reviews = QListWidget()
        self.reviews.setUniformItemSizes(True)
        self.stats = QLabel()
        self.stats.setObjectName("Caption")
        self.stats.setWordWrap(True)
        panel = QWidget()
        filters = QHBoxLayout()
        self.due_only = QCheckBox("只看到期")
        self.include_paused = QCheckBox("包括暂停 / 已掌握")
        self.review_node = QLineEdit()
        self.review_node.setPlaceholderText('筛选知识点 ID 或标题')
        self.review_node.textChanged.connect(self._reload_debounce.schedule)
        for field in (self.due_only, self.include_paused):
            filters.addWidget(field)
            field.toggled.connect(self.reload)
        settings = QPushButton("复习间隔")
        settings.clicked.connect(self.configure_intervals)
        filters.addWidget(settings)
        filters.addWidget(self.review_node)
        filters.addStretch()
        review_actions = QHBoxLayout()
        review_actions.setSpacing(8)
        for label, action in (("原作答与解析", self.show_review), ("编辑错因", self.reason), ("重做", self.retry)):
            button = QPushButton(label)
            button.clicked.connect(action)
            review_actions.addWidget(button)
        review_actions.addStretch()
        schedule_actions = QHBoxLayout()
        schedule_actions.setSpacing(8)
        for label, action in (("答对：延长间隔", lambda: self.update_review(True)),
                              ("答错：重置间隔", lambda: self.update_review(False)),
                              ("标记已掌握", self.mark_mastered),
                              ("暂停 / 恢复", self.toggle_review)):
            button = QPushButton(label)
            button.clicked.connect(action)
            schedule_actions.addWidget(button)
        schedule_actions.addStretch()
        left = QVBoxLayout(panel)
        left.addLayout(filters)
        left.addWidget(self.reviews)
        self.reviews.itemActivated.connect(self.show_review)
        left.addLayout(review_actions)
        left.addLayout(schedule_actions)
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
        five_title = QLabel("个人能力五问（每问独立样本，不足 5 条待评估，不用总正确率代替）")
        five_title.setObjectName("SectionTitle")
        summary_layout.addWidget(five_title)
        self.five_cards = {}
        five_grid = QGridLayout()
        five_grid.setSpacing(10)
        for index, key in enumerate(
                ("recognition", "conditions", "selection", "timing", "unseen")):
            card = QFrame()
            card.setObjectName("Card")
            box = QVBoxLayout(card)
            box.setContentsMargins(14, 10, 14, 10)
            box.setSpacing(4)
            question = QLabel("")
            question.setObjectName("SectionTitle")
            question.setWordWrap(True)
            status = QLabel("")
            status.setObjectName("Caption")
            status.setWordWrap(True)
            detail = QLabel("")
            detail.setObjectName("Caption")
            detail.setWordWrap(True)
            box.addWidget(question)
            box.addWidget(status)
            box.addWidget(detail)
            box.addStretch()
            five_grid.addWidget(card, index // 3, index % 3)
            self.five_cards[key] = (question, status, detail)
        summary_layout.addLayout(five_grid)
        self.analytics_view = QTextEdit()
        self.analytics_view.setReadOnly(True)
        self.analytics_view.setObjectName("Caption")
        summary_layout.addWidget(self.analytics_view, 1)
        self.trend = TrendChart()
        summary_layout.addWidget(self.trend, 0)
        self.summary_page = summary
        self.tabs.addTab(summary, "学习统计")
        self.memory_page = MemoryCardPanel(self.practice.repo, self.training, module, drafts)
        self.tabs.addTab(self.memory_page, "公式与规则记忆卡")
        self.tabs.currentChanged.connect(self._tab_changed)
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
            if not getattr(self.practice, 'can_practice', lambda _: True)(question_id):
                continue
            q = self.practice.repo.get("question", question_id, drafts=drafts)
            if q and q["module"] == module and self.history_record_source.currentData() != 'exam':
                answer = data["answer"] or "未答"
                self.history.addItem(f"旧网页 · {question_id} · {answer} · 题目版本未确认")
        self.reviews.clear()
        query = self.review_node.text().strip().casefold()
        nodes = {}
        for row in self.training.review_items(drafts=drafts, due_only=self.due_only.isChecked(),
                                              include_paused=self.include_paused.isChecked()):
            if row["module"] == module and getattr(
                    self.practice, 'can_practice', lambda _: True)(row['question_id']):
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
        if self.tabs.currentWidget() is self.summary_page:
            self.refresh_analytics()
        else:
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
        can_practice = getattr(self.practice, 'can_practice', lambda _: True)
        for original in rows:
            if not can_practice(original['question_id']):
                continue  # exam-locked: no correct/node leak in list/export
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

    def reload_memory_cards(self):
        self.memory_page.reload_memory_cards()

    @property
    def card_list(self):
        return self.memory_page.card_list

    @property
    def card_due_only(self):
        return self.memory_page.card_due_only

    @property
    def card_answer(self):
        return self.memory_page.card_answer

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

    def _tab_changed(self, *_):
        if self.tabs.currentWidget() is self.summary_page:
            self.refresh_analytics()
        else:
            self.reload_memory_cards()

    @staticmethod
    def _sample_label(sample):
        if sample["sufficient"]:
            return f"样本 {sample['total']}"
        return f"缺数据（样本 {sample['total']} < {sample['minimum']}）"

    FIVE_NEXT = {
        "recognition": "下一步：快速辨型，先写信号与条件再选标签。",
        "conditions": "下一步：环节短练选「只核条件 / 只拒绝误用」。",
        "selection": "下一步：独立选法，先选第一步再看反馈。",
        "timing": "下一步：完成带分列计时的辨型/选法/作答。",
        "unseen": "下一步：未见复测，陌生题独立做完。",
    }

    def _refresh_five(self, module, drafts):
        five = self.analytics.five_questions(module=module, drafts=drafts)
        for item in five["items"]:
            question, status, detail = self.five_cards[item["key"]]
            question.setText(item["question"])
            sample = item["sample"]
            if item["status"] == "可评估":
                status.setText(f"可评估 · 样本 {sample['total']}")
                detail.setText(item["conclusion"] or "")
            else:
                status.setText(f"待评估 · 样本 {sample['total']}/{sample['minimum']}")
                detail.setText("证据不足，不下结论。" + self.FIVE_NEXT[item["key"]])
        return five

    def refresh_analytics(self):
        """Render the D3-04 view from one consistent read of saved events."""
        module, drafts = self.module(), self.drafts()
        try:
            frequency = self.analytics.exam_frequency(module=module, drafts=drafts)
            answers = self.analytics.answer_stats(module=module, drafts=drafts)
            methods = self.analytics.method_mastery(module=module, drafts=drafts)
            recognition = self.analytics.recognition_stats(module=module, drafts=drafts)
            reasons = self.analytics.reason_stats(module=module, drafts=drafts)
            drills = self.analytics.drill_stats(module=module)
            advice = self.analytics.suggestions(module=module, drafts=drafts)
            five = self._refresh_five(module, drafts)
        except (sqlite3.Error, ValueError, KeyError) as exc:
            self.analytics_view.setPlainText(f"统计读取失败：{exc}")
            return

        lines = [f"口径：{'草稿与正式' if drafts else '仅正式'} · 索引修订 {frequency['index_revision']}"]
        lines.append(f"【个人能力五问】可评估 {five['assessable']}/5 · 待评估 {five['pending']}/5"
                     "（详见上方五问卡；每问独立分母）")
        lines.append("【考频：已核验卷位，题次与独立题分开】")
        lines.append(f"已找到 {frequency['papers']} 卷 · 题次 {frequency['slots']} · 独立题 {frequency['questions']} · "
                     f"未分类 {frequency['unclassified_slots']} · "
                     f"{self._sample_label(frequency['sample'])}")
        gaps = frequency["paper_gaps"]
        lines.append(f"全部卷位（跨模块）· 已登记但缺题 {frequency['missing_slots']} · "
                     f"已知未登记 {gaps['unregistered']} · 总数未知 {gaps['unknown_totals']} 卷")
        if gaps["inconsistent"]:
            lines.append(f"{gaps['inconsistent']} 卷登记数超过预期，请核对来源。")
        if frequency["coverage"]:
            coverage = frequency["coverage"]
            lines.append(f"已登记 {coverage['observed_slots']} / 预期 {coverage['expected_slots']}"
                         f" · 有题记录 {coverage['found_slots']}")
        for key, title in (("primary_nodes", "主考点"), ("related_nodes", "关联知识"), ("strategies", "方法覆盖")):
            rows = frequency[key][:4]
            if rows:
                detail = "；".join(
                    f"{row.get('node_id') or row.get('strategy_id')} 题次{row['slots']}/独立题{row['questions']}"
                    for row in rows)
                lines.append(f"{title}：{detail}")
        if frequency["by_year"]:
            lines.append("按年度：" + "；".join(
                f"{row['key']} {row['slots']}题次/{row['questions']}独立题" for row in frequency["by_year"]))

        lines.append("")
        lines.append("【作答与用时：训练与考试分开】")
        first, repeat = answers["first"], answers["repeat"]
        lines.append(f"训练提交 {answers['attempts']} · 独立题 {answers['questions']} · {self._sample_label(answers['sample'])}")
        lines.append(f"首次正确 {first['correct']}/{first['count']}"
                     + (f"（{first['accuracy']:.0%}）" if first["count"] else "（缺数据）")
                     + f"；重做正确 {repeat['correct']}/{repeat['count']}"
                     + (f"（{repeat['accuracy']:.0%}）" if repeat["count"] else "（缺数据）"))
        elapsed = answers["elapsed"]
        if elapsed["sample"]:
            timing_sample = self._sample_label(dict(total=elapsed["sample"], minimum=5,
                                                    sufficient=elapsed["sample_sufficient"]))
            lines.append(f"用时中位数 {elapsed['median_ms']/1000:.1f} 秒 · "
                         f"P25 {elapsed['p25_ms']/1000:.1f} · P75 {elapsed['p75_ms']/1000:.1f} · {timing_sample}")
        else:
            lines.append("有效用时：缺数据（无实测记录）")

        lines.append("")
        lines.append("【方法掌握：只计用户实际选定解法】")
        if methods["entries"]:
            for row in methods["entries"][:4]:
                lines.append(f"{row['title']}（{row['strategy_id']}）：提交 {row['submitted']} · 正确 {row['correct']} · "
                             f"独立正确 {row['independent']} · 用过提示 {row['hinted']} · {self._sample_label(row['sample'])}")
        else:
            lines.append("暂无用户选定解法的作答；题目关联一个方法不算掌握证据。")
        lines.append(f"旧记录无法判定是否用了套路：{methods['legacy_unknown_attempts']} 条（unknown，不补事件）")

        lines.append("")
        lines.append("【辨型与错因】")
        if recognition["entries"]:
            for row in recognition["entries"]:
                lines.append(f"{row['verification']}：辨型命中 {row['correct']}/{row['events']} · "
                             f"解题正确 {row['answer_correct']}/{row['answered']} · {self._sample_label(row['sample'])}")
        else:
            lines.append("辨型：缺数据（未提交辨型不计失败）")
        lines.append("错因：" + ("；".join(f"{row['reason_code']} {row['count']}" for row in reasons["reasons"][:4])
                                or "缺数据") + f" · 未记录 {reasons['unknown_attempts']} 条")
        lines.append(f"题集：{drills['sets_count']} 组 · {drills['answered']} 题已答 / {drills['skipped']} 题跳过")

        lines.append("")
        lines.append("【学习建议：仅事实与规则，不生成预测分数】")
        for item in advice["items"][:6]:
            lines.append(f"· [{item['kind']}] {item['title']}：{' / '.join(item['evidence'])}"
                         f"（{self._sample_label(item['sample'])}）")
        lines.append("历史频率只作学习参考；样本不足显示事实，不调用 AI 或生成预测。")
        self.analytics_view.setPlainText("\n".join(lines))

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
        if not getattr(self.practice, 'can_practice', lambda _: True)(question['id']):
            self.window().statusBar().showMessage('这道题属于尚未交卷的模考。', 8000)
            return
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
        if row and not getattr(self.practice, 'can_practice', lambda _: True)(row['question_id']):
            self.window().statusBar().showMessage('这道题属于尚未交卷的模考。', 8000)
            return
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
