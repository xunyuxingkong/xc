"""Design tokens and the application stylesheet.

One place for colour, type, spacing and radius. Widgets get their look from the
stylesheet below plus a few semantic hooks: object names ``PageTitle``,
``SectionTitle``, ``Caption``, ``Clock`` and the button property ``variant``
(``primary`` / ``ghost``).

Palette follows the v2.0 design note: indigo primary, violet for knowledge
links, near-black body text, light neutral surfaces, independent dark tokens.
"""
from string import Template

from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication

FAMILIES = ["Microsoft YaHei UI", "Segoe UI", "Noto Sans SC", "Source Han Sans SC", "sans-serif"]
BASE_POINT_SIZE = 10

LIGHT = {
    "window": "#F4F6FA",
    "surface": "#FFFFFF",
    "surface_alt": "#F7F9FC",
    "surface_hover": "#EEF2F9",
    "border": "#E3E8F1",
    "border_strong": "#CBD4E2",
    "text": "#172334",
    "text_muted": "#4C5768",
    "text_subtle": "#66707F",
    "disabled": "#A6B0C0",
    "primary": "#415EC7",
    "primary_hover": "#3752B4",
    "primary_pressed": "#2C4392",
    "primary_soft": "#E9EEFC",
    "on_primary": "#FFFFFF",
    "accent": "#7656B4",
    "accent_soft": "#F1ECFB",
    "success": "#1C7C54",
    "warning": "#97600F",
    "danger": "#B4342A",
    "success_soft": "#E7F4EE",
    "warning_soft": "#FBF1E0",
}

DARK = {
    "window": "#0F131A",
    "surface": "#171C25",
    "surface_alt": "#1E2430",
    "surface_hover": "#232B38",
    "border": "#29323F",
    "border_strong": "#3A4553",
    "text": "#E7ECF3",
    "text_muted": "#A9B4C4",
    "text_subtle": "#8390A2",
    "disabled": "#5D6878",
    "primary": "#7E93EF",
    "primary_hover": "#93A6F5",
    "primary_pressed": "#6C82E0",
    "primary_soft": "#202A45",
    "on_primary": "#0E1220",
    "accent": "#A88BE0",
    "accent_soft": "#272138",
    "success": "#4FB985",
    "warning": "#D9A24A",
    "danger": "#E5766A",
    "success_soft": "#17342A",
    "warning_soft": "#362A18",
}

_STYLE = Template("""
QWidget { color: $text; font-size: 13px; }
QMainWindow, QDialog { background: $window; }
QWidget#Root { background: $window; }

QWidget#Toolbar {
    background: $surface;
    border: 1px solid $border;
    border-radius: 10px;
}

QMenuBar { background: $window; border: none; padding: 2px 6px; }
QMenuBar::item { padding: 5px 10px; border-radius: 6px; background: transparent; color: $text_muted; }
QMenuBar::item:selected { background: $surface_hover; color: $text; }
QMenu { background: $surface; border: 1px solid $border; border-radius: 8px; padding: 6px; }
QMenu::item { padding: 6px 24px 6px 12px; border-radius: 6px; }
QMenu::item:selected { background: $primary_soft; color: $primary; }
QMenu::separator { height: 1px; background: $border; margin: 4px 8px; }

QTabWidget::pane { border: none; background: transparent; }
QTabBar { qproperty-drawBase: 0; }
QTabBar::tab {
    background: transparent; color: $text_muted;
    padding: 7px 15px; margin-right: 2px;
    border: none; border-bottom: 2px solid transparent;
    font-weight: 500;
}
QTabBar::tab:hover { color: $text; }
QTabBar::tab:selected { color: $primary; border-bottom: 2px solid $primary; }

QLineEdit, QSpinBox, QComboBox {
    background: $surface; color: $text;
    border: 1px solid $border_strong; border-radius: 7px;
    padding: 5px 9px; min-height: 22px;
    selection-background-color: $primary; selection-color: $on_primary;
}
QLineEdit:hover, QSpinBox:hover, QComboBox:hover { border-color: $text_subtle; }
QLineEdit:focus, QSpinBox:focus, QComboBox:focus { border-color: $primary; }
QLineEdit:disabled, QSpinBox:disabled, QComboBox:disabled {
    color: $disabled; background: $surface_alt; border-color: $border;
}
QComboBox::drop-down { border: none; width: 20px; }
QComboBox QAbstractItemView {
    background: $surface; border: 1px solid $border; border-radius: 8px;
    padding: 4px; outline: none;
    selection-background-color: $primary_soft; selection-color: $primary;
}

QPushButton {
    background: $surface; color: $text;
    border: 1px solid $border_strong; border-radius: 7px;
    padding: 6px 14px; min-height: 22px; font-weight: 500;
}
QPushButton:hover { background: $surface_hover; border-color: $primary; color: $primary; }
QPushButton:pressed { background: $primary_soft; }
QPushButton:disabled { color: $disabled; background: $surface_alt; border-color: $border; }
QPushButton[variant="primary"] {
    background: $primary; border-color: $primary; color: $on_primary;
}
QPushButton[variant="primary"]:hover {
    background: $primary_hover; border-color: $primary_hover; color: $on_primary;
}
QPushButton[variant="primary"]:pressed { background: $primary_pressed; }
QPushButton[variant="primary"]:disabled {
    background: $border; border-color: $border; color: $disabled;
}
QPushButton[variant="ghost"] {
    background: transparent; border-color: transparent; color: $text_muted;
}
QPushButton[variant="ghost"]:hover {
    background: $surface_hover; border-color: transparent; color: $text;
}

QCheckBox, QRadioButton { spacing: 7px; color: $text; }
QCheckBox::indicator, QRadioButton::indicator { width: 15px; height: 15px; }
QCheckBox:disabled, QRadioButton:disabled { color: $disabled; }

QListWidget, QTreeWidget, QTableWidget {
    background: $surface; color: $text;
    border: 1px solid $border; border-radius: 8px;
    padding: 4px; outline: none;
    alternate-background-color: $surface_alt;
}
QListWidget::item, QTreeWidget::item, QTableWidget::item {
    padding: 5px 6px; border-radius: 6px; color: $text;
}
QListWidget::item:hover, QTreeWidget::item:hover { background: $surface_hover; }
QListWidget::item:selected, QTreeWidget::item:selected, QTableWidget::item:selected {
    background: $primary_soft; color: $primary;
}
QHeaderView::section {
    background: transparent; color: $text_subtle; border: none;
    border-bottom: 1px solid $border; padding: 6px; font-size: 12px; font-weight: 600;
}
QTreeWidget { show-decoration-selected: 1; }

QTextBrowser, QTextEdit, QPlainTextEdit {
    background: $surface; color: $text;
    border: 1px solid $border; border-radius: 10px;
    padding: 14px 16px;
    selection-background-color: $primary; selection-color: $on_primary;
}
QPlainTextEdit {
    font-family: "Cascadia Mono", Consolas, "Courier New", monospace;
    font-size: 12px; padding: 12px 14px;
}
QScrollArea { border: none; background: transparent; }
QScrollArea > QWidget > QWidget { background: transparent; }

QFrame#PreviewWell {
    background: $surface_alt;
    border: 1px dashed $border_strong;
    border-radius: 10px;
}
QTabWidget#InnerTabs::pane { border: none; background: transparent; }
QTabWidget#InnerTabs QTabBar::tab {
    background: $surface_alt; color: $text_muted;
    border: 1px solid $border; border-bottom: none;
    border-top-left-radius: 7px; border-top-right-radius: 7px;
    padding: 6px 12px; margin-right: 4px; font-weight: 500;
}
QTabWidget#InnerTabs QTabBar::tab:hover { color: $text; }
QTabWidget#InnerTabs QTabBar::tab:selected {
    background: $surface; color: $primary; border-color: $border;
    border-bottom: 1px solid $surface;
}

QLabel { background: transparent; }
QLabel#PageTitle { font-size: 20px; font-weight: 600; color: $text; }
QLabel#SectionTitle { font-size: 12px; font-weight: 600; color: $text_subtle; }
QLabel#Caption { color: $text_muted; font-size: 12px; }
QLabel#Clock { font-size: 16px; font-weight: 600; color: $primary; }
QLabel#Empty { color: $text_subtle; font-size: 13px; }
QLabel#EmptyTitle { color: $text_muted; font-size: 15px; font-weight: 600; }
QLabel#EmptyHint { color: $text_subtle; font-size: 12px; }
QLabel#BadgePending, QLabel#BadgePublished {
    border-radius: 9px; padding: 2px 9px; font-size: 11px; font-weight: 600;
}
QLabel#BadgePending { background: $warning_soft; color: $warning; }
QLabel#BadgePublished { background: $success_soft; color: $success; }

QFrame#FormulaCard {
    background: $surface;
    border: 1px solid $border;
    border-radius: 10px;
}

QSplitter::handle { background: transparent; }
QSplitter::handle:horizontal { width: 9px; }
QSplitter::handle:vertical { height: 9px; }
QSplitter::handle:hover { background: $border; border-radius: 4px; }

QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: $border_strong; border-radius: 4px; min-height: 28px; }
QScrollBar::handle:vertical:hover { background: $text_subtle; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px; }
QScrollBar::handle:horizontal { background: $border_strong; border-radius: 4px; min-width: 28px; }
QScrollBar::handle:horizontal:hover { background: $text_subtle; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }

QStatusBar {
    background: $window; color: $text_muted;
    border-top: 1px solid $border; font-size: 12px;
}
QStatusBar::item { border: none; }

QToolTip {
    background: $text; color: $surface; border: none;
    padding: 5px 8px; border-radius: 6px;
}
QMessageBox { background: $surface; }
QMessageBox QLabel { color: $text; }
""")


def tokens(dark=False):
    return DARK if dark else LIGHT


def palette(values=None):
    """Map tokens onto Qt colour roles so native dialogs match the theme."""
    values = values or LIGHT
    result = QPalette()
    roles = {
        "Window": "window",
        "WindowText": "text",
        "Base": "surface",
        "AlternateBase": "surface_alt",
        "Text": "text",
        "Button": "surface",
        "ButtonText": "text",
        "Highlight": "primary",
        "HighlightedText": "on_primary",
        "ToolTipBase": "text",
        "ToolTipText": "surface",
        "PlaceholderText": "text_subtle",
    }
    for role, token in roles.items():
        result.setColor(getattr(QPalette.ColorRole, role), QColor(values[token]))
    result.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor(values["disabled"]))
    result.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText, QColor(values["disabled"]))
    result.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor(values["disabled"]))
    return result


def stylesheet(dark=False):
    return _STYLE.substitute(tokens(dark))


def apply(app, dark=False):
    """Apply the full theme: Fusion base style, palette, font and stylesheet."""
    values = tokens(dark)
    app.setStyle("Fusion")
    app.setPalette(palette(values))
    font = QFont()
    font.setFamilies(FAMILIES)
    font.setPointSize(BASE_POINT_SIZE)
    app.setFont(font)
    app.setStyleSheet(stylesheet(dark))


def contrast(first, second):
    """WCAG contrast ratio, used by the checks in tests."""
    def channel(value):
        value = value / 255
        return value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4

    def luminance(hex_color):
        color = QColor(hex_color)
        return (0.2126 * channel(color.red()) + 0.7152 * channel(color.green())
                + 0.0722 * channel(color.blue()))

    high, low = sorted((luminance(first), luminance(second)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def current_dark():
    app = QApplication.instance()
    if app is None:
        return False
    return app.property("xcDark") is True


def set_dark(app, dark):
    app.setProperty("xcDark", bool(dark))
    apply(app, bool(dark))
