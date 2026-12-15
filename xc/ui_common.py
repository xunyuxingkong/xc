from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QListWidgetItem, QVBoxLayout

ROLE = Qt.ItemDataRole.UserRole


def placeholder(text):
    """A non-selectable hint row for empty lists."""
    item = QListWidgetItem(text)
    item.setFlags(Qt.ItemFlag.NoItemFlags)
    return item


def card(object_name="Card", margins=(20, 18, 20, 18), spacing=10):
    """A bordered surface for grouping real controls; returns the frame and its layout."""
    frame = QFrame()
    frame.setObjectName(object_name)
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(*margins)
    layout.setSpacing(spacing)
    return frame, layout


def section_label(text):
    """Small muted caption above a block of content."""
    from PySide6.QtWidgets import QLabel
    label = QLabel(text)
    label.setObjectName("SectionTitle")
    return label
