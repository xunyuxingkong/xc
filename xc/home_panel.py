"""A small, real-data overview with links to ongoing learning."""
import sqlite3

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QCheckBox, QDateEdit, QDialog, QDialogButtonBox, QFormLayout, QGridLayout, QHBoxLayout,
    QLabel, QMessageBox, QPushButton, QSpinBox, QVBoxLayout, QWidget,
)

from scripts.catalog import MODULES


class HomePanel(QWidget):
    def __init__(self, training, module, drafts, open_training, open_review, open_memory_cards=None,
                 *, repository=None, open_knowledge=None, settings=None):
        super().__init__()
        self.training, self.module, self.drafts = training, module, drafts
        self.open_training, self.open_review = open_training, open_review
        self.open_memory_cards = open_memory_cards
        self.repository, self.open_knowledge, self.settings = repository, open_knowledge, settings
        self.latest = None
        title = QLabel('学习首页')
        title.setObjectName('PageTitle')
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.latest_text = QLabel()
        self.latest_text.setWordWrap(True)
        self.plan_text = QLabel()
        self.plan_text.setWordWrap(True)
        self.recommendation = QLabel()
        self.recommendation.setWordWrap(True)
        self.recommendations_enabled = (settings.value('show_learning_recommendations', True, type=bool)
                                        if settings else True)
        self.recommendations_toggle = QCheckBox('显示本地学习建议')
        self.recommendations_toggle.setChecked(self.recommendations_enabled)
        self.recommendations_toggle.toggled.connect(self.set_recommendations_enabled)
        self.weak_point_text = QLabel('样本不足，暂不判断薄弱知识。')
        self.weak_point_text.setWordWrap(True)
        self.weak_point = QPushButton('打开本模块薄弱知识')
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
        controls = QHBoxLayout()
        controls.addWidget(self.resume)
        controls.addWidget(review)
        controls.addWidget(memory)
        controls.addWidget(edit_plan)
        controls.addWidget(self.weak_point)
        controls.addStretch()
        layout = QVBoxLayout(self)
        layout.addWidget(title)
        layout.addWidget(self.summary)
        layout.addWidget(self.plan_text)
        layout.addWidget(self.recommendation)
        layout.addWidget(self.weak_point_text)
        layout.addWidget(self.recommendations_toggle)
        layout.addWidget(self.latest_text)
        layout.addLayout(controls)
        layout.addStretch()
        self.reload()

    def reload(self):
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
        self.plan_text.setText(f"今日计划：本模块约 {question_target} 题、{minute_target} 分钟（模块比重 {weight}%）"
                               f"；全局 {plan['daily_questions']} 题、{plan['daily_minutes']} 分钟{deadline}。")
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
            self.weak_point_text.setText('本模块每个知识点至少积累 5 次作答后，才会显示薄弱知识。')
            self.weak_point.setText('打开本模块薄弱知识')
            self.weak_point.setEnabled(False)
        if due:
            recommendation = f"本地规则建议：先完成 {len(due)} 项到期复习，再按计划练习。"
        elif weak_points:
            candidate = weak_points[0]
            recommendation = (f"本地规则建议：优先复习 {candidate['node_id']}，已有 {candidate['attempts']} 次记录，"
                              f"正确率 {candidate['accuracy']:.0%}。")
        elif attempts >= 5 and correct / attempts < 0.7:
            recommendation = (f"本地规则建议：本模块已有 {attempts} 次作答，正确率 {correct / attempts:.0%}；"
                              "可优先安排针对性练习。")
        else:
            recommendation = "本地规则建议：按模块比重完成今日练习；当前样本不足以判断薄弱点。"
        self.recommendation.setText(recommendation)
        self.recommendation.setVisible(self.recommendations_enabled)
        self.latest = unfinished[0] if unfinished else None
        self.resume.setEnabled(bool(self.latest))
        self.latest_text.setText(f"最近未完成：{self.latest['question_id']}"
                                 if self.latest else '当前模块没有未完成的专项训练。')

    def set_recommendations_enabled(self, enabled):
        self.recommendations_enabled = bool(enabled)
        if self.settings:
            self.settings.setValue('show_learning_recommendations', self.recommendations_enabled)
        self.recommendation.setVisible(self.recommendations_enabled)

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

    def resume_training(self):
        if self.latest:
            self.open_training(self.latest['question_id'])
