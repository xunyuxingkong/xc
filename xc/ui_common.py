from PySide6.QtCore import Qt
from PySide6.QtWidgets import QListWidgetItem

ROLE = Qt.ItemDataRole.UserRole


def placeholder(text):
    """A non-selectable hint row for empty lists."""
    item = QListWidgetItem(text)
    item.setFlags(Qt.ItemFlag.NoItemFlags)
    return item
