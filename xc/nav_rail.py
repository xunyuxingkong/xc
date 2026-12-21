"""Left navigation rail: grouped sections bound to the main tab stack."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget, QScrollArea

GROUPS = (
    ("知识与方法", ("学习首页", "知识学习")),
    ("思维与决策", ("辨型练习", "同法练习", "复习与分析")),
    ("真题与实战", ("题库", "题集", "专项训练", "模拟考试")),
    ("维护", ("内容审核", "系统设置", "数据备份")),
)


class NavRail(QWidget):
    selected = Signal(int)
    theme_toggled = Signal(bool)

    def __init__(self, titles, dark=False, parent=None):
        super().__init__(parent)
        self.setObjectName("NavRail")
        self.setFixedWidth(172)
        self.buttons = {}
        brand = QHBoxLayout()
        brand.setContentsMargins(4, 0, 0, 0)
        brand.setSpacing(10)
        seal = QLabel("研")
        seal.setObjectName("Seal")
        seal.setFixedSize(30, 30)
        seal.setAlignment(Qt.AlignmentFlag.AlignCenter)
        wordmark = QLabel("行测研习室")
        wordmark.setObjectName("Wordmark")
        brand.addWidget(seal)
        brand.addWidget(wordmark, 1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 16, 12, 12)
        layout.setSpacing(2)
        layout.addLayout(brand)
        layout.addSpacing(10)
        scroll = QScrollArea()
        scroll.setObjectName("NavScroll")
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        body.setObjectName("NavBody")
        items = QVBoxLayout(body)
        items.setContentsMargins(0, 0, 0, 0)
        items.setSpacing(2)
        scroll.setWidget(body)
        layout.addWidget(scroll, 1)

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
            items.addWidget(label)
            for index, title in members:
                button = QPushButton({"知识学习": "知识与方法", "辨型练习": "快速辨型",
                                      "同法练习": "选法与迁移", "复习与分析": "复习与能力分析"}.get(title, title))
                button.setAccessibleName(title)
                button.setObjectName("NavItem")
                button.setCheckable(True)
                button.setAutoExclusive(True)
                button.setCursor(Qt.CursorShape.PointingHandCursor)
                button.clicked.connect(lambda checked=False, index=index: self.selected.emit(index))
                items.addWidget(button)
                self.buttons[index] = button
        items.addStretch()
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
