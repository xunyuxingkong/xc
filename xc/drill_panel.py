"""Drill sets: frozen membership, explicit skips, continue and 回学."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton, QSplitter, QVBoxLayout, QWidget,
)

from .ui_common import ROLE, placeholder, section_label

STATE_LABELS = {"pending": "待做", "skipped": "已跳过", "answered": "已作答"}
KIND_LABELS = {"paper": "整卷", "paper_excerpt": "原卷节选", "occurrence": "单题位",
               "node": "知识点", "strategy": "套路"}


class DrillPanel(QWidget):
    """One drill set at a time; answering still happens in the practice panel."""

    def __init__(self, repository, drills, drafts, open_training, *, open_knowledge=None):
        super().__init__()
        self.repo = repository
        self.drills = drills
        self.drafts = drafts
        self.open_training = open_training
        self.open_knowledge = open_knowledge
        self.set_id = None
        self.state = None

        self.sets = QListWidget()
        self.sets.setUniformItemSizes(True)
        self.sets.itemActivated.connect(self.open_set)
        self.sets.itemClicked.connect(self.open_set)
        self.summary = QLabel('暂无题集，可从题库或原卷中创建')
        self.summary.setWordWrap(True)
        self.items = QListWidget()
        self.items.setUniformItemSizes(True)
        self.items.itemActivated.connect(self.open_item)
        self.continue_button = QPushButton('继续作答')
        self.continue_button.setProperty('variant', 'primary')
        self.continue_button.clicked.connect(self.continue_current)
        self.skip_button = QPushButton('跳过本题')
        self.skip_button.clicked.connect(self.skip_current)
        self.study_button = QPushButton('回学知识点')
        self.study_button.clicked.connect(self.back_to_study)
        self.refresh_button = QPushButton('刷新')
        self.refresh_button.clicked.connect(self.reload)

        left = QFrame()
        left.setObjectName("PaneCard")
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(16, 14, 16, 14)
        left_layout.setSpacing(8)
        left_layout.addWidget(section_label('我的题集'))
        left_layout.addWidget(self.sets)
        right = QFrame()
        right.setObjectName("PaneCard")
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(20, 16, 20, 16)
        right_layout.setSpacing(10)
        right_layout.addWidget(self.summary)
        right_layout.addWidget(self.items, 1)
        actions = QHBoxLayout()
        for button in (self.continue_button, self.skip_button, self.study_button, self.refresh_button):
            actions.addWidget(button)
        actions.addStretch()
        right_layout.addLayout(actions)
        split = QSplitter()
        split.addWidget(left)
        split.addWidget(right)
        split.setSizes([300, 720])
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(split)
        self.reload()

    # ---------- listing ----------

    def showEvent(self, event):
        super().showEvent(event)
        self.reload()

    def reload(self, *_):
        selected = self.set_id
        self.sets.clear()
        for row in self.drills.sets():
            label = (f"{row['title']}\n{KIND_LABELS.get(row['source_kind'], row['source_kind'])}"
                     f" · {row['answered'] or 0}/{row['total']} 已答"
                     f" · 跳过 {row['skipped'] or 0}")
            item = QListWidgetItem(label)
            item.setData(ROLE, row['id'])
            self.sets.addItem(item)
            if row['id'] == selected:
                self.sets.setCurrentItem(item)
        if not self.sets.count():
            self.summary.setText('暂无题集，可从题库或原卷中创建')
            self.items.clear()
            self.set_buttons(False)
            return
        if selected:
            self.open_set(self.sets.currentItem())
        else:
            self.open_set(self.sets.item(0))

    def open_set(self, item):
        set_id = item.data(ROLE) if item else None
        if not set_id:
            return
        try:
            state = self.drills.state(set_id)
        except (KeyError, ValueError) as error:
            self.summary.setText(f'题集无法读取：{error}')
            self.items.clear()
            self.set_buttons(False)
            return
        self.set_id, self.state = set_id, state
        remaining = sum(1 for entry in state['items'] if entry['state'] == 'pending')
        self.summary.setText(
            f"{state['title']} · {KIND_LABELS.get(state['source_kind'], state['source_kind'])}\n"
            f"题位 {state['total']} 个，可计分 {state['gradable']} 个，已答 {state['answered']}，"
            f"跳过 {state['skipped']}，剩余 {remaining}。"
            + ('题集已完成。' if state['finished'] else '点「继续作答」按原顺序做题。'))
        self.items.clear()
        for entry in state['items']:
            label = f"{entry['position']}. 第 {entry['source_number'] or '?'} 题"
            if entry['question_id'] is None:
                label += f" · 缺题：{entry['skip_reason'] or '来源未收录'}"
            elif entry['state'] == 'skipped':
                label += f" · {STATE_LABELS['skipped']}：{entry['skip_reason'] or '不计分'}"
            else:
                label += f" · {STATE_LABELS.get(entry['state'], entry['state'])}"
                if entry['state'] == 'answered':
                    label += '（正确）' if entry['correct'] else '（错误）'
            row = QListWidgetItem(label)
            row.setData(ROLE, entry['position'])
            if entry['state'] == 'skipped':
                row.setForeground(self.palette().mid())
            self.items.addItem(row)
        self.set_buttons(True)
        self.skip_button.setEnabled(not state['finished'])
        self.continue_button.setEnabled(not state['finished'])
        self.continue_button.setText('继续作答' if state['position'] not in (None, 1) else '开始作答')

    def set_buttons(self, enabled):
        for button in (self.continue_button, self.skip_button, self.study_button):
            button.setEnabled(enabled)

    # ---------- actions ----------

    def current_position(self):
        if not self.state:
            return None
        row = self.items.currentItem()
        if row is not None:
            return row.data(ROLE)
        return self.state['position']

    def continue_current(self):
        if not self.state:
            return
        position = self.state['position']
        if position is None:
            self.summary.setText(self.summary.text() + '\n题集已完成，没有待做的题位。')
            return
        self.start(position)

    def start(self, position):
        entry = next((item for item in self.state['items'] if item['position'] == position), None)
        if entry is None:
            return
        if entry['state'] != 'pending':
            self.summary.setText(self.summary.text().split('\n')[0] + '\n这个题位已经处理过。')
            return
        if not entry['question_id']:
            self.summary.setText(self.summary.text().split('\n')[0] + '\n这个题位没有题目记录，无法作答。')
            return
        self.open_training(entry['question_id'], drill=(self.set_id, position))

    def open_item(self, item):
        if item is None or not self.state:
            return
        self.start(item.data(ROLE))

    def skip_current(self):
        if not self.state:
            return
        position = self.current_position()
        if position is None:
            return
        try:
            self.drills.skip(self.set_id, position, '在题集中跳过')
        except ValueError as error:
            self.summary.setText(f'{self.state["title"]}\n{error}')
            return
        self.reload()

    def back_to_study(self):
        if not self.state:
            return
        position = self.current_position() or self.state['position']
        if position is None:
            return
        note = self.drills.back_to_study(self.set_id, position)
        if not note.get('node_id'):
            self.summary.setText(f"{self.state['title']}\n{note.get('reason') or '没有可回学的知识点。'}")
            return
        if self.open_knowledge:
            self.open_knowledge(note['node_id'])

    def show_set(self, set_id):
        """Open one drill set by id, from any entry point."""
        self.reload()
        for row in range(self.sets.count()):
            item = self.sets.item(row)
            if item.data(ROLE) == set_id:
                self.sets.setCurrentItem(item)
                self.open_set(item)
                return
