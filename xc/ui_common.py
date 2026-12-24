from PySide6.QtCore import Qt, QTimer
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


class Debouncer:
    """Coalesce per-keystroke panel rebuilds into one run after typing pauses.

    Search boxes used to reload whole panels (SQL scan + payload parse +
    list rebuild) on every character; 180ms matches graph/reference.
    """

    def __init__(self, parent, callback, interval=180):
        self.timer = QTimer(parent)
        self.timer.setSingleShot(True)
        self.timer.setInterval(interval)
        self.timer.timeout.connect(callback)

    def schedule(self, *_):
        self.timer.start()

    def cancel(self):
        self.timer.stop()

    def flush(self):
        """Run the pending callback now (tests, explicit refresh)."""
        if self.timer.isActive():
            self.timer.stop()
            self.timer.timeout.emit()
