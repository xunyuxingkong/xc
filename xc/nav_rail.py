"""Left navigation rail: grouped sections bound to the main tab stack."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

GROUPS = (
    ("学习", ("学习首页", "知识学习", "题库", "题集", "辨型练习", "同法练习")),
    ("训练", ("专项训练", "模拟考试")),
    ("复盘", ("复习与分析",)),
    ("管理", ("内容审核", "系统设置", "数据备份")),
)


class NavRail(QWidget):
    selected = Signal(int)
    theme_toggled = Signal(bool)

    def __init__(self, titles, dark=False, parent=None):
        super().__init__(parent)
        self.setObjectName("NavRail")
        self.setFixedWidth(212)
        self.buttons = {}
        brand = QHBoxLayout()
        brand.setContentsMargins(4, 0, 0, 0)
        brand.setSpacing(10)
        seal = QLabel("研")
        seal.setObjectName("Seal")
        seal.setFixedSize(30, 30)
        seal.setAlignment(Qt.AlignmentFlag.AlignCenter)
        names = QVBoxLayout()
        names.setContentsMargins(0, 0, 0, 0)
        names.setSpacing(1)
        wordmark = QLabel("行测研习室")
        wordmark.setObjectName("Wordmark")
        subtitle = QLabel("六模块 · 本地资料")
        subtitle.setObjectName("WordmarkSub")
        names.addWidget(wordmark)
        names.addWidget(subtitle)
        brand.addWidget(seal)
        brand.addLayout(names, 1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 16, 12, 12)
        layout.setSpacing(2)
        layout.addLayout(brand)
        layout.addSpacing(14)

        grouped = {title for _, group in GROUPS for title in group}
        extra = tuple(title for title in titles if title not in grouped)
        sections = list(GROUPS)
        if extra:
            sections.append(("更多", extra))
        order = {title: index for index, title in enumerate(titles)}
        for caption, group in sections:
            members = [(order[title], title) for title in group if title in order]
            if not members:
                continue
            label = QLabel(caption)
            label.setObjectName("NavSection")
            layout.addWidget(label)
            for index, title in members:
                button = QPushButton(title)
                button.setObjectName("NavItem")
                button.setCheckable(True)
                button.setAutoExclusive(True)
                button.setCursor(Qt.CursorShape.PointingHandCursor)
                button.clicked.connect(lambda checked=False, index=index: self.selected.emit(index))
                layout.addWidget(button)
                self.buttons[index] = button
        layout.addStretch()
        note = QLabel("离线可用 · 数据留在本机")
        note.setObjectName("WordmarkSub")
        layout.addWidget(note)
        self.theme_button = QPushButton("深色主题")
        self.theme_button.setObjectName("NavTheme")
        self.theme_button.setCheckable(True)
        self.theme_button.setChecked(bool(dark))
        self.theme_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.theme_button.toggled.connect(self.theme_toggled.emit)
        layout.addWidget(self.theme_button)

    def set_current(self, index):
        button = self.buttons.get(index)
        if button is not None and not button.isChecked():
            button.setChecked(True)

    def set_theme(self, dark):
        if self.theme_button.isChecked() != bool(dark):
            self.theme_button.blockSignals(True)
            self.theme_button.setChecked(bool(dark))
            self.theme_button.blockSignals(False)
