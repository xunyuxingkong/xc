"""Native settings and local integration actions for the desktop client."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QFormLayout, QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget,
)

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
        tool_layout.addWidget(self.dark)
        tool_layout.addLayout(integrations)

        note = QLabel('个人设置保存在学习数据目录；资料与用户数据库仍分开管理。更换资料根目录请重新启动时选择目标目录。')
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
