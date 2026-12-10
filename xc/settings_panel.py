"""Native settings and local integration actions for the desktop client."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QFormLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget


class SettingsPanel(QWidget):
    def __init__(self, root, data, settings, *, xournal_path, choose_xournal, check_obsidian,
                 backup, restore, refresh, set_dark):
        super().__init__()
        self.settings, self.xournal_path = settings, xournal_path
        title = QLabel('系统设置')
        title.setObjectName('PageTitle')
        paths = QFormLayout()
        self.root_path = QLabel(str(root))
        self.data_path = QLabel(str(data))
        self.xournal_location = QLabel()
        for field in (self.root_path, self.data_path, self.xournal_location):
            field.setTextInteractionFlags(field.textInteractionFlags() | Qt.TextInteractionFlag.TextSelectableByMouse)
            field.setWordWrap(True)
        paths.addRow('资料根目录', self.root_path)
        paths.addRow('学习数据目录', self.data_path)
        paths.addRow('Xournal++', self.xournal_location)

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
        integrations = QHBoxLayout()
        for button in (xournal, obsidian, backup_button, restore_button, refresh_button):
            integrations.addWidget(button)
        note = QLabel('个人设置保存在学习数据目录；资料与用户数据库仍分开管理。更换资料根目录请重新启动时选择目标目录。')
        note.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.addWidget(title)
        layout.addLayout(paths)
        layout.addWidget(self.dark)
        layout.addLayout(integrations)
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
