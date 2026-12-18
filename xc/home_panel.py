"""A small, real-data overview with links to ongoing learning."""
import sqlite3

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QCheckBox, QDateEdit, QDialog, QDialogButtonBox, QFormLayout, QFrame, QGridLayout, QHBoxLayout,
    QLabel, QMessageBox, QProgressBar, QPushButton, QSpinBox, QVBoxLayout, QWidget,
)

from scripts.catalog import MODULES
from .ui_common import card, section_label


class HomePanel(QWidget):
    def __init__(self, training, module, drafts, open_training, open_review, open_memory_cards=None,
                 *, repository=None, open_knowledge=None, settings=None, open_recognition=None):
        super().__init__()
        self.training, self.module, self.drafts = training, module, drafts
        self.open_training, self.open_review = open_training, open_review
        self.open_memory_cards = open_memory_cards
        self.repository, self.open_knowledge, self.settings = repository, open_knowledge, settings
        self.open_recognition = open_recognition
        self.latest = None
        title = QLabel('学习首页')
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
        self.resume.setProperty('variant', 'primary')
        self.resume.clicked.connect(self.resume_training)
        review = QPushButton('查看错题复习')
        review.clicked.connect(self.open_review)
        memory = QPushButton('复习公式与规则')
        memory.clicked.connect(open_memory_cards or self.open_review)
        edit_plan = QPushButton('编辑学习计划')
        edit_plan.clicked.connect(self.configure_plan)

        hero, hero_layout = card('HeroCard', margins=(26, 22, 26, 22), spacing=10)
        hero_layout.addWidget(section_label('今日计划'))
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

        layout = QVBoxLayout(self)
        layout.setContentsMargins(2, 6, 2, 4)
        layout.setSpacing(12)
        layout.addWidget(title)
        layout.addWidget(self.summary)
        primary = QHBoxLayout(); primary.setSpacing(12)
        self.learn_model = QPushButton('学一个模型'); self.learn_model.setProperty('variant','primary')
        self.learn_model.clicked.connect(self.open_pilot_model)
        self.start_recognition = QPushButton('开始辨型'); self.start_recognition.setProperty('variant','primary')
        self.start_recognition.clicked.connect(lambda: self.open_recognition() if self.open_recognition else None)
        self.primary_note = QLabel(); self.primary_note.setWordWrap(True)
        primary.addWidget(self.learn_model); primary.addWidget(self.start_recognition); primary.addWidget(self.primary_note,1)
        layout.addLayout(primary)
        layout.addSpacing(2)
        layout.addLayout(columns)
        layout.addLayout(bottom)
        layout.addStretch()
        self.reload()

    def reload(self):
        self.reload_reading()
        module, drafts = self.module(), self.drafts()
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
            self.weak_point_text.setText(f"重点知识：{title} · {candidate['correct']}/{candidate['attempts']} 次正确 "
                                         f"（{candidate['accuracy']:.0%}）")
            self.weak_point.setText(f'打开：{title}')
            self.weak_point.setEnabled(bool(self.open_knowledge and node))
        else:
            self.weak_point_text.setText('每个知识点至少积累 5 次作答后显示薄弱项')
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
            recommendation = "按模块比重完成今日练习"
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

    def open_pilot_model(self):
        from .learning.model_card import PILOT_NODES
        if self.open_knowledge:
            for nid in PILOT_NODES:
                if not self.repository or self.repository.get('node', nid, drafts=self.drafts()):
                    self.open_knowledge(nid); return
        self.primary_note.setText('暂无可练模型：试点节点不可见，可启用待审核内容后重试。')

    def resume_training(self):
        if self.latest:
            self.open_training(self.latest['question_id'])
