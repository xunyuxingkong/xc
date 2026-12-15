"""Design tokens and the application stylesheet.

One place for colour, type, spacing and radius. Widgets take their look from the
stylesheet below plus a few semantic hooks: object names such as ``PageTitle``,
``SectionTitle``, ``Caption``, ``Clock``, ``Card``, ``HeroCard``, ``PaneCard``,
``Note``, ``NavRail``, ``NavItem`` and the button property ``variant``
(``primary`` / ``ghost`` / ``subtle``).

The visual language is "chalkboard and paper": a deep pine rail frames the app,
content sits on quiet warm paper in white cards, ink-green is the working colour
and vermilion is reserved for what needs attention - the timer, due reviews,
drafts and inline formulas. Both themes share the same structure with separate
palettes.
"""
from pathlib import Path
from string import Template

from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication

ASSETS = Path(__file__).resolve().parent / "assets" / "ui"

FAMILIES = ["Microsoft YaHei UI", "Microsoft YaHei", "Noto Sans SC", "Source Han Sans SC",
            "PingFang SC", "Segoe UI", "sans-serif"]
DISPLAY_FAMILIES = ["Noto Serif SC", "Source Han Serif SC", "Songti SC", "SimSun", "STSong", "serif"]
BASE_POINT_SIZE = 10

LIGHT = {
    "window": "#F2F1EC",
    "surface": "#FFFFFF",
    "surface_alt": "#F7F6F1",
    "surface_hover": "#ECEEE8",
    "border": "#E0E2D8",
    "border_strong": "#C7CCC0",
    "text": "#1B2A25",
    "text_muted": "#4C5D56",
    "text_subtle": "#5E6E67",
    "disabled": "#9AA69F",
    "primary": "#1F5C4B",
    "primary_hover": "#184B3D",
    "primary_pressed": "#123B30",
    "primary_soft": "#E4EFE9",
    "on_primary": "#FBFAF5",
    "accent": "#B2402A",
    "accent_soft": "#F8EAE4",
    "success": "#1E7A55",
    "warning": "#8A5A0B",
    "danger": "#AE3527",
    "success_soft": "#E3F2EA",
    "warning_soft": "#F7EEDB",
    "rail": "#152822",
    "rail_hover": "#1F362E",
    "rail_active": "#26493D",
    "rail_text": "#B7C8C0",
    "rail_muted": "#7E948B",
    "rail_text_active": "#F8F6EF",
    "chevron": (ASSETS / "chevron_light.png").as_posix(),
    "up": (ASSETS / "up_light.png").as_posix(),
    "down": (ASSETS / "down_light.png").as_posix(),
    "check": (ASSETS / "check_on.png").as_posix(),
}

DARK = {
    "window": "#101917",
    "surface": "#18231F",
    "surface_alt": "#1E2B26",
    "surface_hover": "#25332E",
    "border": "#2A3A34",
    "border_strong": "#3C4E47",
    "text": "#E9EDE7",
    "text_muted": "#AEBAB3",
    "text_subtle": "#8C9A93",
    "disabled": "#5D6C65",
    "primary": "#6FB89C",
    "primary_hover": "#86C7AE",
    "primary_pressed": "#5CA88C",
    "primary_soft": "#1F332D",
    "on_primary": "#0E1A16",
    "accent": "#E08A6F",
    "accent_soft": "#38241E",
    "success": "#5BBF92",
    "warning": "#D8A657",
    "danger": "#E07B6C",
    "success_soft": "#183026",
    "warning_soft": "#33281A",
    "rail": "#0B1310",
    "rail_hover": "#16231E",
    "rail_active": "#1C3028",
    "rail_text": "#A9BAB2",
    "rail_muted": "#6E847B",
    "rail_text_active": "#F4F2EA",
    "chevron": (ASSETS / "chevron_dark.png").as_posix(),
    "up": (ASSETS / "up_dark.png").as_posix(),
    "down": (ASSETS / "down_dark.png").as_posix(),
    "check": (ASSETS / "check_on_dark.png").as_posix(),
}

_STYLE = Template("""
QWidget { color: $text; font-size: 13px; }
QMainWindow, QDialog { background: $rail; }
QWidget#Root { background: $rail; }
QWidget#Content { background: $window; }
QWidget#NavRail { background: $rail; }
QWidget#Header { background: transparent; }
QLabel#HeaderLabel { color: $text_muted; font-size: 12px; }

/* ---- chrome: menu bar and status bar share the rail colour ---- */
QMenuBar { background: $rail; color: $rail_text; border: none; padding: 4px 10px; }
QMenuBar::item { background: transparent; color: $rail_text; padding: 4px 10px; border-radius: 6px; }
QMenuBar::item:selected { background: $rail_hover; color: $rail_text_active; }
QMenu { background: $surface; border: 1px solid $border; border-radius: 10px; padding: 6px; }
QMenu::item { padding: 6px 26px 6px 12px; border-radius: 6px; color: $text; }
QMenu::item:selected { background: $primary_soft; color: $primary; }
QMenu::separator { height: 1px; background: $border; margin: 5px 8px; }
QStatusBar { background: $rail; color: $rail_muted; border: none; font-size: 12px; padding: 4px 12px; }
QStatusBar::item { border: none; }

/* ---- navigation rail ---- */
QLabel#Wordmark { color: $rail_text_active; font-family: "Noto Serif SC"; font-size: 19px; font-weight: 600; }
QLabel#WordmarkSub { color: $rail_muted; font-size: 11px; }
QLabel#Seal {
    background: $accent; color: #FBFAF5; border-radius: 7px;
    font-family: "Noto Serif SC"; font-size: 15px; font-weight: 700;
}
QLabel#NavSection { color: $rail_muted; font-size: 11px; font-weight: 600; padding: 10px 12px 3px 12px; }
QPushButton#NavItem {
    background: transparent; border: none; border-radius: 8px; text-align: left;
    padding: 8px 12px; color: $rail_text; font-size: 13px; font-weight: 500;
}
QPushButton#NavItem:hover { background: $rail_hover; color: $rail_text_active; }
QPushButton#NavItem:checked { background: $rail_active; color: $rail_text_active; font-weight: 600; }
QPushButton#NavTheme {
    background: transparent; border: 1px solid $rail_active; border-radius: 8px;
    padding: 6px 10px; color: $rail_text; font-size: 12px; text-align: center;
}
QPushButton#NavTheme:hover { background: $rail_hover; color: $rail_text_active; }
QPushButton#NavTheme:checked { background: $rail_active; color: $rail_text_active; }

/* ---- tabs ---- */
QTabWidget::pane { border: none; background: transparent; }
QTabBar { qproperty-drawBase: 0; }
QTabBar::tab {
    background: transparent; color: $text_muted;
    padding: 8px 14px; margin-right: 2px;
    border: none; border-bottom: 2px solid transparent;
    font-weight: 500;
}
QTabBar::tab:hover { color: $text; }
QTabBar::tab:selected { color: $primary; border-bottom: 2px solid $primary; font-weight: 600; }
QTabWidget#InnerTabs::pane { border: none; background: transparent; }
QTabWidget#InnerTabs QTabBar::tab {
    background: transparent; color: $text_muted;
    padding: 8px 14px; margin-right: 2px;
    border: none; border-bottom: 2px solid transparent;
    font-weight: 500;
}
QTabWidget#InnerTabs QTabBar::tab:hover { color: $text; }
QTabWidget#InnerTabs QTabBar::tab:selected { color: $primary; border-bottom: 2px solid $primary; font-weight: 600; }

/* ---- inputs ---- */
QLineEdit, QSpinBox, QDateEdit, QComboBox {
    background: $surface; color: $text;
    border: 1px solid $border_strong; border-radius: 8px;
    padding: 6px 10px; min-height: 20px;
    selection-background-color: $primary; selection-color: $on_primary;
}
QLineEdit:hover, QSpinBox:hover, QDateEdit:hover, QComboBox:hover { border-color: $text_subtle; }
QLineEdit:focus, QSpinBox:focus, QDateEdit:focus, QComboBox:focus { border-color: $primary; }
QLineEdit:disabled, QSpinBox:disabled, QDateEdit:disabled, QComboBox:disabled {
    color: $disabled; background: $surface_alt; border-color: $border;
}
QComboBox { padding-right: 28px; combobox-popup: 0; }
QComboBox::drop-down { border: none; width: 26px; subcontrol-origin: padding; subcontrol-position: center right; }
QComboBox::down-arrow { image: url($chevron); width: 12px; height: 12px; }
QComboBox::down-arrow:disabled { image: none; }
QComboBox QAbstractItemView {
    background: $surface; color: $text; border: 1px solid $border; border-radius: 8px;
    padding: 6px; outline: none;
    selection-background-color: $primary_soft; selection-color: $primary;
}
QSpinBox { padding-right: 22px; }
QSpinBox::up-button, QDateEdit::up-button {
    subcontrol-origin: border; subcontrol-position: top right; width: 20px;
    border: none; background: transparent; margin: 2px 2px 0 0;
}
QSpinBox::down-button, QDateEdit::down-button {
    subcontrol-origin: border; subcontrol-position: bottom right; width: 20px;
    border: none; background: transparent; margin: 0 2px 2px 0;
}
QSpinBox::up-button:hover, QSpinBox::down-button:hover,
QDateEdit::up-button:hover, QDateEdit::down-button:hover { background: $surface_hover; border-radius: 4px; }
QSpinBox::up-arrow, QDateEdit::up-arrow { image: url($up); width: 9px; height: 9px; }
QSpinBox::down-arrow, QDateEdit::down-arrow { image: url($down); width: 9px; height: 9px; }
QDateEdit { padding-right: 26px; }
QDateEdit::drop-down { border: none; width: 24px; subcontrol-origin: padding; subcontrol-position: center right; }
QDateEdit::down-arrow { image: url($chevron); width: 12px; height: 12px; }

/* ---- buttons ---- */
QPushButton, QToolButton {
    background: $surface; color: $text;
    border: 1px solid $border_strong; border-radius: 8px;
    padding: 7px 14px; min-height: 20px; font-weight: 500;
}
QPushButton:hover, QToolButton:hover { background: $surface_hover; border-color: $primary; color: $primary; }
QPushButton:pressed, QToolButton:pressed { background: $primary_soft; }
QPushButton:disabled, QToolButton:disabled { color: $disabled; background: $surface_alt; border-color: $border; }
QPushButton[variant="primary"] { background: $primary; border-color: $primary; color: $on_primary; }
QPushButton[variant="primary"]:hover {
    background: $primary_hover; border-color: $primary_hover; color: $on_primary;
}
QPushButton[variant="primary"]:pressed { background: $primary_pressed; border-color: $primary_pressed; }
QPushButton[variant="primary"]:disabled { background: $border; border-color: $border; color: $disabled; }
QPushButton[variant="ghost"], QToolButton[variant="ghost"] {
    background: transparent; border-color: transparent; color: $text_muted;
}
QPushButton[variant="ghost"]:hover, QToolButton[variant="ghost"]:hover {
    background: $surface_hover; border-color: transparent; color: $text;
}
QPushButton[variant="ghost"]:disabled { background: transparent; border-color: transparent; }
QPushButton[variant="subtle"] { background: $primary_soft; border-color: transparent; color: $primary; }
QPushButton[variant="subtle"]:hover { background: $surface_hover; border-color: $primary; color: $primary; }
QToolButton::menu-indicator { image: url($chevron); subcontrol-position: right center; right: 8px; width: 10px; height: 10px; }
QToolButton[popupMode="2"] { padding-right: 26px; }

/* ---- selection controls ---- */
QCheckBox, QRadioButton { spacing: 8px; color: $text; }
QCheckBox::indicator, QRadioButton::indicator { width: 16px; height: 16px; }
QCheckBox::indicator {
    border: 1px solid $border_strong; border-radius: 4px; background: $surface;
}
QCheckBox::indicator:hover { border-color: $primary; }
QCheckBox::indicator:checked { background: $primary; border-color: $primary; image: url($check); }
QCheckBox::indicator:disabled { background: $surface_alt; border-color: $border; }
QRadioButton::indicator {
    border: 1px solid $border_strong; border-radius: 8px; background: $surface;
}
QRadioButton::indicator:hover { border-color: $primary; }
QRadioButton::indicator:checked { border: 5px solid $primary; border-radius: 8px; background: $surface; }
QRadioButton::indicator:disabled { border-color: $border; background: $surface_alt; }
QCheckBox:disabled, QRadioButton:disabled { color: $disabled; }
QCheckBox[variant="option"], QRadioButton[variant="option"] {
    background: $surface_alt; border: 1px solid $border; border-radius: 10px;
    padding: 10px 12px; spacing: 10px; font-size: 14px;
}
QCheckBox[variant="option"]:hover, QRadioButton[variant="option"]:hover {
    background: $surface_hover; border-color: $border_strong;
}
QCheckBox[variant="option"]:checked, QRadioButton[variant="option"]:checked {
    background: $primary_soft; border-color: $primary; color: $text;
}
QCheckBox[variant="option"]:disabled, QRadioButton[variant="option"]:disabled {
    background: $surface_alt; border-color: $border; color: $disabled;
}

/* ---- lists, trees, tables ---- */
QListWidget, QTreeWidget, QTableWidget {
    background: $surface; color: $text;
    border: 1px solid $border; border-radius: 12px;
    padding: 6px; outline: none;
    alternate-background-color: $surface_alt;
}
QListWidget::item, QTreeWidget::item, QTableWidget::item {
    padding: 7px 8px; border-radius: 8px; color: $text;
}
QListWidget::item:hover, QTreeWidget::item:hover { background: $surface_hover; }
QListWidget::item:selected, QTreeWidget::item:selected, QTableWidget::item:selected {
    background: $primary_soft; color: $primary;
}
QTableWidget { gridline-color: $border; }
QHeaderView::section {
    background: transparent; color: $text_subtle; border: none;
    border-bottom: 1px solid $border; padding: 7px 8px; font-size: 12px; font-weight: 600;
}
QTreeWidget { show-decoration-selected: 1; }
QTreeWidget::branch { background: transparent; }

/* ---- text surfaces ---- */
QTextBrowser, QTextEdit, QPlainTextEdit {
    background: $surface; color: $text;
    border: 1px solid $border; border-radius: 12px;
    padding: 14px 16px;
    selection-background-color: $primary; selection-color: $on_primary;
}
QPlainTextEdit {
    font-family: "Cascadia Mono", Consolas, "Courier New", monospace;
    font-size: 12px; padding: 12px 14px;
}
QScrollArea { border: none; background: transparent; }
QScrollArea > QWidget > QWidget { background: transparent; }

/* ---- cards and panels ---- */
QFrame#Card, QFrame#PaneCard, QFrame#HeroCard {
    background: $surface; border: 1px solid $border; border-radius: 14px;
}
QFrame#HeroCard { border-radius: 16px; }
QFrame#StatCard {
    background: $surface_alt; border: 1px solid transparent; border-radius: 12px;
}
QFrame#Note {
    background: $accent_soft; border: none; border-left: 3px solid $accent; border-radius: 6px;
}
QFrame#Note QLabel { color: $text; }
QFrame#PaneCard QListWidget, QFrame#PaneCard QTreeWidget, QFrame#PaneCard QTextBrowser,
QFrame#PaneCard QTextEdit, QFrame#PaneCard QPlainTextEdit,
QFrame#HeroCard QTextBrowser, QFrame#HeroCard QTextEdit {
    border: none; background: transparent; padding: 2px;
}
QFrame#PaneCard QPlainTextEdit { padding: 6px; }
QFrame#PaneCard QListWidget { padding: 0; }
QFrame#PaneCard QListWidget::item { padding: 9px 8px; margin: 1px 0; }
QLineEdit[variant="calculation"] { min-height: 32px; font-size: 15px; padding: 8px 12px; }
QTabWidget#InnerTabs QFrame#PaneCard { background: $surface; }

QFrame#PreviewWell {
    background: $surface_alt;
    border: 1px dashed $border_strong;
    border-radius: 12px;
}
QTabWidget#InnerTabs::pane { border: none; background: transparent; }

/* ---- typography hooks ---- */
QLabel { background: transparent; }
QLabel#PageTitle {
    font-family: "Noto Serif SC"; font-size: 26px; font-weight: 600; color: $text;
}
QLabel#PageLead { color: $text_muted; font-size: 13px; }
QLabel#HeroPlan { font-size: 15px; color: $text; }
QLabel#SectionTitle { font-size: 12px; font-weight: 600; color: $text_subtle; }
QLabel#Caption { color: $text_muted; font-size: 12px; }
QLabel#Clock {
    font-family: "Cascadia Mono", Consolas, "Courier New", monospace;
    font-size: 18px; font-weight: 600; color: $accent;
}
QLabel#Empty { color: $text_subtle; font-size: 13px; }
QLabel#EmptyTitle { color: $text_muted; font-size: 15px; font-weight: 600; }
QLabel#EmptyHint { color: $text_subtle; font-size: 12px; }
QLabel#MetricValue {
    font-family: "Noto Serif SC"; font-size: 24px; font-weight: 600; color: $text;
}
QLabel#MetricLabel { color: $text_subtle; font-size: 12px; }
QLabel#MetricValueAccent {
    font-family: "Noto Serif SC"; font-size: 24px; font-weight: 600; color: $accent;
}
QLabel#BadgePending, QLabel#BadgePublished, QLabel#BadgeCount {
    border-radius: 9px; padding: 2px 9px; font-size: 11px; font-weight: 600;
}
QLabel#BadgePending { background: $warning_soft; color: $warning; }
QLabel#BadgePublished { background: $success_soft; color: $success; }
QLabel#BadgeCount { background: $primary_soft; color: $primary; }

QFrame#FormulaCard {
    background: $surface;
    border: 1px solid $border;
    border-radius: 12px;
}

/* ---- progress and scrollbars ---- */
QProgressBar {
    background: $surface_hover; border: none; border-radius: 4px;
    min-height: 8px; max-height: 8px; text-align: center; color: transparent;
}
QProgressBar::chunk { background: $primary; border-radius: 4px; }

QSplitter::handle { background: transparent; }
QSplitter::handle:horizontal { width: 10px; }
QSplitter::handle:vertical { height: 10px; }
QSplitter::handle:hover { background: $border; border-radius: 4px; }

QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: $border_strong; border-radius: 4px; min-height: 28px; }
QScrollBar::handle:vertical:hover { background: $text_subtle; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px; }
QScrollBar::handle:horizontal { background: $border_strong; border-radius: 4px; min-width: 28px; }
QScrollBar::handle:horizontal:hover { background: $text_subtle; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }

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
    QFont.insertSubstitutions("Noto Serif SC",
                              ["Source Han Serif SC", "Songti SC", "STSong", "SimSun", "serif"])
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
