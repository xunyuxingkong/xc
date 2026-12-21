"""Native settings and local integration actions for the desktop client."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFormLayout, QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget,
)

from . import theme
from .ui_common import card, section_label


class SettingsPanel(QWidget):
    def __init__(self, root, data, settings, *, xournal_path, choose_xournal, check_obsidian,
                 backup, restore, refresh, set_dark):
        super().__init__()
        self.settings, self.xournal_path = settings, xournal_path
        title = QLabel('系统设置')
        title.setObjectName('PageTitle')
        paths = QFormLayout()
        paths.setHorizontalSpacing(18)
        paths.setVerticalSpacing(10)
        self.root_path = QLabel(str(root))
        self.data_path = QLabel(str(data))
        self.xournal_location = QLabel()
        for field in (self.root_path, self.data_path, self.xournal_location):
            field.setTextInteractionFlags(field.textInteractionFlags() | Qt.TextInteractionFlag.TextSelectableByMouse)
            field.setWordWrap(True)
        paths.addRow('资料根目录', self.root_path)
        paths.addRow('学习数据目录', self.data_path)
        paths.addRow('Xournal++', self.xournal_location)
        location_card, location_layout = card('Card', margins=(22, 18, 22, 18), spacing=12)
        location_layout.addWidget(section_label('资料位置'))
        location_layout.addLayout(paths)

        self.dark = QCheckBox('深色主题')
        self.dark.setChecked(settings.value('dark', False, type=bool))
        self.dark.toggled.connect(set_dark)
        xournal = QPushButton('选择 Xournal++ 程序')
        xournal.clicked.connect(self._choose_xournal)
        obsidian = QPushButton('检查 Obsidian Vault')
        obsidian.clicked.connect(check_obsidian)
        backup_button = QPushButton('备份资料与学习记录')
        backup_button.clicked.connect(backup)
        restore_button = QPushButton('恢复备份到新目录')
        restore_button.clicked.connect(restore)
        refresh_button = QPushButton('重建资料索引')
        refresh_button.clicked.connect(lambda: refresh(full=True))
        integrations = QGridLayout()
        integrations.setHorizontalSpacing(10)
        integrations.setVerticalSpacing(10)
        for index, button in enumerate((xournal, obsidian, backup_button, restore_button, refresh_button)):
            row, column = divmod(index, 3)
            integrations.addWidget(button, row, column)
        for column in range(3):
            integrations.setColumnStretch(column, 1)
        tool_card, tool_layout = card('Card', margins=(22, 18, 22, 18), spacing=12)
        tool_layout.addWidget(section_label('外观与工具'))
        appearance = QHBoxLayout()
        appearance.addWidget(QLabel("背景配色"))
        self.background = QComboBox()
        for key, label in theme.BACKGROUNDS.items():
            self.background.addItem(label, key)
        self.background.setCurrentIndex(max(0, self.background.findData(settings.value("background", "classic"))))
        self.background.setAccessibleName("背景配色")
        def change_background():
            settings.setValue("background", self.background.currentData())
            set_dark(self.dark.isChecked())
        self.background.currentIndexChanged.connect(change_background)
        appearance.addWidget(self.background)
        appearance.addSpacing(16)
        appearance.addWidget(self.dark)
        appearance.addStretch()
        tool_layout.addLayout(appearance)
        tool_layout.addLayout(integrations)

        note = QLabel('更换资料根目录需重启客户端后选择。')
        note.setObjectName('Caption')
        note.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(2, 6, 2, 4)
        layout.setSpacing(12)
        layout.addWidget(title)
        layout.addWidget(location_card)
        layout.addWidget(tool_card)
        layout.addWidget(note)
        layout.addStretch()
        self.reload()

    def reload(self):
        self.xournal_location.setText(str(self.xournal_path() or '未找到 Xournal++'))

    def _choose_xournal(self):
        self.choose_xournal()
        self.reload()

    def sync_theme(self, dark):
        self.dark.blockSignals(True)
        self.dark.setChecked(bool(dark))
        self.dark.blockSignals(False)
