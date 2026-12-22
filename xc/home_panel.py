"""A small, real-data overview with links to ongoing learning."""
import sqlite3

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QCheckBox, QDateEdit, QDialog, QDialogButtonBox, QFormLayout, QFrame, QGridLayout, QHBoxLayout,
    QLabel, QMessageBox, QProgressBar, QPushButton, QScrollArea, QSpinBox, QVBoxLayout, QWidget,
)

from scripts.catalog import MODULES
from .ui_common import card, section_label


class HomePanel(QWidget):
    def __init__(self, training, module, drafts, open_training, open_review, open_memory_cards=None,
                 *, repository=None, open_knowledge=None, settings=None, open_recognition=None, open_method=None,
                 open_catalog=None):
        super().__init__()
        self.training, self.module, self.drafts = training, module, drafts
        self.open_training, self.open_review = open_training, open_review
        self.open_memory_cards = open_memory_cards
        self.repository, self.open_knowledge, self.settings = repository, open_knowledge, settings
        self.open_recognition = open_recognition
        self.open_method = open_method
        self.open_catalog = open_catalog
        self.pilot_id = None
        self.latest = None
        title = QLabel('今日学习')
        title.setObjectName('PageTitle')
        self.summary = QLabel()
        self.summary.setObjectName('PageLead')
        self.summary.setWordWrap(True)
        self.latest_text = QLabel()
        self.latest_text.setObjectName('Caption')
        self.latest_text.setWordWrap(True)
        self.reading_text = QLabel('暂无阅读记录')
        self.reading_text.setWordWrap(True)
        self.reading_resume = QPushButton('继续教材学习')
        self.reading_resume.setProperty('variant', 'subtle')
        self.reading_resume.setEnabled(False)
        self.reading_resume.clicked.connect(self.resume_reading)
        self.reading_bar = QProgressBar()
        self.reading_bar.setTextVisible(False)
        self.reading_bar.setRange(0, 100)
        self.reading_bar.setFixedHeight(8)
        self.reading_bar.hide()
        self.reading_progress = None
        self.learning_snapshot = None
        self.open_reading = None
        self.plan_text = QLabel()
        self.plan_text.setObjectName('HeroPlan')
        self.plan_text.setWordWrap(True)
        self.recommendation = QLabel()
        self.recommendation.setWordWrap(True)
        self.recommendations_enabled = (settings.value('show_learning_recommendations', True, type=bool)
                                        if settings else True)
        self.recommendations_toggle = QCheckBox('学习建议')
        self.recommendations_toggle.setChecked(self.recommendations_enabled)
        self.recommendations_toggle.toggled.connect(self.set_recommendations_enabled)
        self.weak_point_text = QLabel('暂无足够作答样本')
        self.weak_point_text.setWordWrap(True)
        self.weak_point = QPushButton('打开薄弱知识')
        self.weak_point.clicked.connect(self.open_weak_point)
        self.weak_point.setEnabled(False)
        self.weak_point_id = None
        self.resume = QPushButton('继续上次训练')
        self.resume.setProperty('variant', 'subtle')
        self.resume.clicked.connect(self.resume_training)
        review = QPushButton('查看错题复习')
        review.clicked.connect(self.open_review)
        memory = QPushButton('复习公式与规则')
        memory.clicked.connect(open_memory_cards or self.open_review)
        edit_plan = QPushButton('编辑学习计划')
        edit_plan.clicked.connect(self.configure_plan)

        hero, hero_layout = card('HeroCard', margins=(26, 22, 26, 22), spacing=10)
        hero_layout.addWidget(section_label('备考计划'))
        hero_layout.addWidget(self.plan_text)
        self.note = QFrame()
        self.note.setObjectName('Note')
        note_layout = QVBoxLayout(self.note)
        note_layout.setContentsMargins(14, 9, 14, 9)
        note_layout.addWidget(self.recommendation)
        hero_layout.addWidget(self.note)
        resume_row = QHBoxLayout()
        resume_row.setSpacing(12)
        resume_row.addWidget(self.resume)
        resume_row.addWidget(self.latest_text, 1)
        hero_layout.addLayout(resume_row)

        reading_card, reading_layout = card('Card', margins=(20, 20, 20, 20), spacing=8)
        reading_layout.addWidget(section_label('教材阅读'))
        reading_layout.addWidget(self.reading_text)
        reading_layout.addWidget(self.reading_bar)
        reading_row = QHBoxLayout()
        reading_row.addWidget(self.reading_resume)
        reading_row.addStretch()
        reading_layout.addLayout(reading_row)
        reading_layout.addStretch()

        weak_card, weak_layout = card('Card', margins=(20, 20, 20, 20), spacing=8)
        weak_layout.addWidget(section_label('重点知识'))
        weak_layout.addWidget(self.weak_point_text)
        weak_row = QHBoxLayout()
        weak_row.addWidget(self.weak_point)
        weak_row.addStretch()
        weak_layout.addLayout(weak_row)
        weak_layout.addStretch()

        review_card, review_layout = card('Card', margins=(20, 20, 20, 20), spacing=12)
        review_layout.addWidget(section_label('复习与记忆'))
        review_actions = QHBoxLayout()
        review_actions.setSpacing(8)
        review_actions.addWidget(review)
        review_actions.addWidget(memory)
        review_actions.addStretch()
        review_layout.addLayout(review_actions)
        plan_actions = QHBoxLayout()
        plan_actions.setSpacing(8)
        plan_actions.addWidget(edit_plan)
        plan_actions.addWidget(self.recommendations_toggle)
        plan_actions.addStretch()
        review_layout.addLayout(plan_actions)
        review_layout.addStretch()

        columns = QHBoxLayout()
        columns.setSpacing(14)
        columns.addWidget(hero, 3)
        columns.addWidget(reading_card, 2)
        bottom = QHBoxLayout()
        bottom.setSpacing(14)
        bottom.addWidget(weak_card, 3)
        bottom.addWidget(review_card, 2)

        # Study actions are primary; planning, review and volume are supporting tools.
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(2, 6, 4, 12)
        layout.setSpacing(14)
        layout.addWidget(title)
        layout.addWidget(self.summary)
        primary = QHBoxLayout()
        primary.setSpacing(12)
        self.learn_model = QPushButton('学一个模型')
        self.learn_model.setProperty('variant', 'primary')
        self.learn_model.clicked.connect(self.open_pilot_model)
        self.primary_note = QLabel()
        self.primary_note.setObjectName('ActionDetail')
        self.primary_note.setWordWrap(True)
        # C1: the next-step card states what to learn, why it is recommended,
        # and how completion is verified; empty states stay distinct.
        self.next_basis = QLabel()
        self.next_basis.setObjectName('ActionDetail')
        self.next_basis.setWordWrap(True)
        self.next_verify = QLabel()
        self.next_verify.setObjectName('ActionDetail')
        self.next_verify.setWordWrap(True)
        self.start_recognition = QPushButton('开始辨型')
        self.start_recognition.setProperty('variant', 'subtle')
        self.start_recognition.clicked.connect(lambda: self.open_recognition() if self.open_recognition else None)
        self.start_recognition.setEnabled(bool(self.open_recognition))
        self.start_method = QPushButton('进入选法练习')
        self.start_method.setProperty('variant', 'subtle')
        self.start_method.clicked.connect(lambda: self.open_method() if self.open_method else None)
        self.start_method.setEnabled(bool(self.open_method))
        for index, (name, detail, button) in enumerate((
            ('下一步 · 学一个模型', self.primary_note, self.learn_model),
            ('快速辨型', QLabel('先判断共同结构与识别信号，再查看解释。'), self.start_recognition),
            ('选法与迁移', QLabel('核对必要条件，选择第一步，练习反例换法。'), self.start_method),
        )):
            action, content = card('ActionCard', margins=(18, 18, 18, 18), spacing=10)
            action.setProperty('featured', index == 0)
            heading = QLabel(name)
            heading.setObjectName('ActionTitle')
            detail.setObjectName('ActionDetail')
            detail.setWordWrap(True)
            content.addWidget(heading)
            content.addWidget(detail)
            if index == 0:
                content.addWidget(self.next_basis)
                content.addWidget(self.next_verify)
            content.addStretch()
            content.addWidget(button)
            primary.addWidget(action, 2 if index == 0 else 1)
        layout.addLayout(primary)
        layout.addLayout(columns)
        layout.addLayout(bottom)
        layout.addStretch()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(body)
        wrapper = QVBoxLayout(self)
        wrapper.setContentsMargins(0, 0, 0, 0)
        wrapper.addWidget(scroll)
        self.reload()

    def reload(self):
        self.reload_reading()
        module, drafts = self.module(), self.drafts()
        self.reload_model(module, drafts)
        unfinished = self.training.unfinished(module=module, drafts=drafts)
        due = [item for item in self.training.review_items(drafts=drafts, due_only=True) if item['module'] == module]
        stats = self.training.statistics(module=module, drafts=drafts).get(module)
        completed = (stats['first'] + stats['repeat']) if stats else 0
        self.summary.setText(f"{MODULES[module][0]} · 已提交 {completed} 次 · 到期复习 {len(due)} 项")
        plan = self.training.learning_plan()
        weight = plan['module_weights'][module]
        question_target = round(plan['daily_questions'] * weight / 100)
        minute_target = round(plan['daily_minutes'] * weight / 100)
        deadline = f" · 目标日期 {plan['target_date']}" if plan['target_date'] else ''
        self.plan_text.setText(
            f"本模块约 {question_target} 题 · {minute_target} 分钟（模块比重 {weight}%）\n"
            f"全局 {plan['daily_questions']} 题 · {plan['daily_minutes']} 分钟{deadline}")
        attempts = (stats['first'] + stats['repeat']) if stats else 0
        correct = (stats['first_correct'] + stats['repeat_correct']) if stats else 0
        weak_points = [item for item in self.training.knowledge_statistics(module=module, drafts=drafts)
                       if item['sample_sufficient']]
        self.weak_point_id = None
        if weak_points:
            candidate = weak_points[0]
            node = (self.repository.get('node', candidate['node_id'], drafts=drafts)
                    if self.repository else None)
            self.weak_point_id = candidate['node_id']
            title = node['meta']['title'] if node else candidate['node_id']
            self.weak_point_text.setText(f"重点知识：{title} · {candidate.get('independent_families', 0)} 个独立题族，"
                                         f"{candidate.get('wrong_families', 0)} 族有误 · {candidate['correct']}/{candidate['attempts']} 次正确 "
                                         f"（{candidate['accuracy']:.0%}）")
            self.weak_point.setText(f'打开：{title}')
            self.weak_point.setEnabled(bool(self.open_knowledge and node))
        else:
            self.weak_point_text.setText('至少 5 个独立题族且有可判定错误后显示薄弱项；重复作答不计样本')
            self.weak_point.setText('打开薄弱知识')
            self.weak_point.setEnabled(False)
        if due:
            recommendation = f"先完成 {len(due)} 项到期复习，再按计划练习。"
        elif weak_points:
            candidate = weak_points[0]
            recommendation = (f"优先复习 {candidate['node_id']}（{candidate['attempts']} 次记录，"
                              f"正确率 {candidate['accuracy']:.0%}）。")
        elif attempts >= 5 and correct / attempts < 0.7:
            recommendation = (f"本模块已有 {attempts} 次作答，正确率 {correct / attempts:.0%}，"
                              "建议针对性练习。")
        else:
            recommendation = "先学一个模型，再尝试辨型与选法；积累记录后查看薄弱环节。"
        self.recommendation.setText(recommendation)
        self.recommendation.setVisible(self.recommendations_enabled)
        self.note.setVisible(self.recommendations_enabled)
        self.latest = unfinished[0] if unfinished else None
        self.resume.setEnabled(bool(self.latest))
        self.latest_text.setText(f"未完成：{self.latest['question_id']}"
                                 if self.latest else '无未完成训练')

    def reload_reading(self):
        try:
            self.reading_latest = self.reading_progress.resume() if self.reading_progress else None
            item = self.reading_latest
            self.reading_resume.setEnabled(bool(item and self.open_reading))
            text = f"继续：{item['node_id']}" if item else '暂无阅读记录'
            self.reading_bar.hide()
            if self.reading_progress and self.learning_snapshot:
                counts = self.reading_progress.course_counts(self.learning_snapshot(), self.module())
                total = counts['published_total']
                published = f"{counts['published_read']}/{total}" if total else '0/0'
                text += f" · 发布 {published} · 草稿 {counts['draft_read']}/{counts['draft_total']}"
                progress_total = total or counts['draft_total']
                progress_read = counts['published_read'] if total else counts['draft_read']
                if progress_total:
                    self.reading_bar.setValue(round(progress_read * 100 / progress_total))
                    self.reading_bar.show()
            self.reading_text.setText(text)
        except (OSError, sqlite3.Error, ValueError):
            self.reading_latest = None
            self.reading_resume.setEnabled(False)
            self.reading_bar.hide()
            self.reading_text.setText('无法读取教材进度。')

    def resume_reading(self):
        if self.reading_latest and self.open_reading:
            self.open_reading(self.reading_latest)

    def set_recommendations_enabled(self, enabled):
        self.recommendations_enabled = bool(enabled)
        if self.settings:
            self.settings.setValue('show_learning_recommendations', self.recommendations_enabled)
        self.recommendation.setVisible(self.recommendations_enabled)
        self.note.setVisible(self.recommendations_enabled)

    def open_weak_point(self):
        if self.weak_point_id and self.open_knowledge:
            self.open_knowledge(self.weak_point_id)

    def configure_plan(self):
        try:
            plan = self.training.learning_plan()
        except (OSError, sqlite3.Error, ValueError) as error:
            QMessageBox.warning(self, '无法读取学习计划', str(error))
            return
        dialog = QDialog(self)
        dialog.setWindowTitle('学习计划')
        dialog.resize(520, 440)
        layout = QVBoxLayout(dialog)
        form = QFormLayout()
        questions = QSpinBox()
        questions.setRange(1, 500)
        questions.setValue(plan['daily_questions'])
        minutes = QSpinBox()
        minutes.setRange(1, 1440)
        minutes.setValue(plan['daily_minutes'])
        form.addRow('每日题量', questions)
        form.addRow('每日学习时长（分钟）', minutes)
        target_enabled = QCheckBox('设置目标日期')
        target_date = QDateEdit()
        target_date.setCalendarPopup(True)
        target_date.setDisplayFormat('yyyy-MM-dd')
        target_date.setDate(QDate.fromString(plan['target_date'], Qt.DateFormat.ISODate)
                            if plan['target_date'] else QDate.currentDate().addDays(30))
        target_enabled.setChecked(bool(plan['target_date']))
        target_date.setEnabled(bool(plan['target_date']))
        target_enabled.toggled.connect(target_date.setEnabled)
        target_row = QHBoxLayout()
        target_row.addWidget(target_enabled)
        target_row.addWidget(target_date)
        form.addRow('备考目标', target_row)
        layout.addLayout(form)

        layout.addWidget(QLabel('模块学习比重（合计须为 100%）'))
        weights = {}
        grid = QGridLayout()
        for index, (module, (label, _, _)) in enumerate(MODULES.items()):
            row, column = divmod(index, 2)
            field = QSpinBox()
            field.setRange(0, 100)
            field.setSuffix('%')
            field.setValue(plan['module_weights'][module])
            weights[module] = field
            grid.addWidget(QLabel(label), row, column * 2)
            grid.addWidget(field, row, column * 2 + 1)
        layout.addLayout(grid)
        total = QLabel()
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        save_button = buttons.button(QDialogButtonBox.StandardButton.Ok)

        def update_total(*_):
            current = sum(field.value() for field in weights.values())
            total.setText(f'当前合计：{current}%')
            save_button.setEnabled(current == 100)

        for field in weights.values():
            field.valueChanged.connect(update_total)
        update_total()
        layout.addWidget(total)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            self.training.set_learning_plan(
                daily_questions=questions.value(), daily_minutes=minutes.value(),
                target_date=target_date.date().toString(Qt.DateFormat.ISODate) if target_enabled.isChecked() else None,
                module_weights={module: field.value() for module, field in weights.items()})
            self.reload()
        except (OSError, ValueError, sqlite3.Error) as error:
            QMessageBox.warning(self, '无法保存学习计划', str(error))

    def reload_model(self, module, drafts):
        from .learning.model_card import PILOT_NODES, model_card
        self.pilot_id = None
        node = None
        if self.repository and self.open_knowledge:
            for nid in PILOT_NODES:
                candidate = self.repository.get('node', nid, drafts=drafts)
                if candidate and candidate['meta']['module'] == module:
                    self.pilot_id, node = nid, candidate
                    break
        if node:
            published = node['meta']['status'] == 'published'
            self.primary_note.setText(node['meta']['title'] + ('' if published else ' · 待审核'))
            self.next_basis.setText(
                '依据：本模块试点模型已发布，可直接首学。' if published else
                '依据：当前为待审核草稿预览，学到的结构不计正式学习证据。')
            self.next_verify.setText(self._verify_text(model_card, module, drafts))
            self.learn_model.setText('学一个模型')
            self.learn_model.setEnabled(True)
            return
        # No visible pilot: distinguish draft-only from no material, and keep
        # a one-step route to readable textbook content either way.  The
        # hidden check reads existence only; no draft title is shown.
        draft_only = bool(self.repository) and any(
            (hidden := self.repository.get('node', nid, drafts=True))
            and hidden['meta']['module'] == module
            for nid in PILOT_NODES)
        if draft_only:
            self.primary_note.setText('本模块试点仅有待审核草稿，当前未开启预览。')
            self.next_basis.setText('依据：草稿不自动开放；先读已发布教材，不把预览当正式首学。')
        else:
            self.primary_note.setText('当前模块暂无试点模型资料。')
            self.next_basis.setText('依据：无可用试点时不硬推模型，也不把重复作答当薄弱证据。')
        self.next_verify.setText('验证：读完一节后，用快速辨型检验能否认出识别信号。')
        self.learn_model.setText('打开知识目录')
        self.learn_model.setEnabled(bool(self.open_catalog))

    def _verify_text(self, model_card, module, drafts):
        try:
            card = model_card(self.repository, self.pilot_id, drafts=drafts)
        except Exception:
            card = None
        if not card:
            return '验证：学完用快速辨型认信号，再到选法与迁移核条件选第一步。'
        examples = len(card.get('examples') or [])
        if examples < 2:
            return (f'验证：对照题不足（现有 {examples} 例），先自述共同结构与必要条件，'
                    '再用快速辨型核对。')
        if not (card.get('practice_counts') or {}).get('selection'):
            return '验证：暂无可练选法题（缺已核策略或复测题），学完先做快速辨型。'
        return '验证：学完用快速辨型认信号，再到选法与迁移核条件选第一步。'

    def open_pilot_model(self):
        # Re-check visibility at the point of activation.
        self.reload_model(self.module(), self.drafts())
        if self.pilot_id and self.open_knowledge:
            self.open_knowledge(self.pilot_id)
        elif self.open_catalog:
            self.open_catalog()

    def resume_training(self):
        if self.latest:
            self.open_training(self.latest['question_id'])
