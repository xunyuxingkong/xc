"""Design tokens and the application stylesheet.

One place for colour, type, spacing and radius. Widgets take their look from the
stylesheet below plus a few semantic hooks: object names such as ``PageTitle``,
``SectionTitle``, ``Caption``, ``Clock``, ``Card``, ``HeroCard``, ``PaneCard``,
``Note``, ``NavRail``, ``NavItem`` and the button property ``variant``
(``primary`` / ``ghost`` / ``subtle``).

The visual language is a quiet study desk: warm neutral surfaces, ink text,
teal for the current action, restrained borders, and warm accents for attention.
Both themes share hierarchy and semantic colours.
"""
from pathlib import Path
from string import Template

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtWidgets import QApplication

ASSETS = Path(__file__).resolve().parent / "assets" / "ui"

FAMILIES = ["Microsoft YaHei UI", "Microsoft YaHei", "Noto Sans SC", "Noto Sans CJK SC", "Source Han Sans SC",
            "PingFang SC", "Segoe UI", "sans-serif"]
DISPLAY_FAMILIES = ["Noto Serif SC", "Source Han Serif SC", "Songti SC", "SimSun", "STSong", "serif"]
BASE_POINT_SIZE = 10

LIGHT = {
    "window": "#F6F4F0",
    "surface": "#FFFFFF",
    "surface_alt": "#FAF8F5",
    "surface_hover": "#EEEBE5",
    "border": "#E2DED7",
    "border_strong": "#C8C4BB",
    "text": "#182632",
    "text_muted": "#46535B",
    "text_subtle": "#606D73",
    "disabled": "#9AA69F",
    "primary": "#17645D",
    "primary_hover": "#12544E",
    "primary_pressed": "#10443F",
    "primary_soft": "#E0EEE9",
    "on_primary": "#FBFAF5",
    "accent": "#A84D35",
    "accent_soft": "#FAEFE9",
    "success": "#1E7A55",
    "warning": "#8A5A0B",
    "danger": "#AE3527",
    "success_soft": "#E3F2EA",
    "warning_soft": "#F7EEDB",
    "rail": "#F1EEE8",
    "rail_hover": "#E7E4DD",
    "rail_active": "#DDECE7",
    "rail_text": "#3E4C52",
    "rail_muted": "#616D71",
    "rail_text_active": "#145C55",
    "chevron": (ASSETS / "chevron_light.png").as_posix(),
    "right": (ASSETS / "right_light.png").as_posix(),
    "up": (ASSETS / "up_light.png").as_posix(),
    "down": (ASSETS / "down_light.png").as_posix(),
    "check": (ASSETS / "check_on.png").as_posix(),
}

DARK = {
    "window": "#111A21",
    "surface": "#1A252D",
    "surface_alt": "#223039",
    "surface_hover": "#2A3943",
    "border": "#33434D",
    "border_strong": "#4B5B64",
    "text": "#EEF1F2",
    "text_muted": "#B9C4CB",
    "text_subtle": "#9DAEB8",
    "disabled": "#5D6C65",
    "primary": "#85CFBB",
    "primary_hover": "#A0DDCD",
    "primary_pressed": "#6BB9A5",
    "primary_soft": "#233E3C",
    "on_primary": "#102421",
    "accent": "#E08A6F",
    "accent_soft": "#38241E",
    "success": "#5BBF92",
    "warning": "#D8A657",
    "danger": "#E07B6C",
    "success_soft": "#183026",
    "warning_soft": "#33281A",
    "rail": "#141E26",
    "rail_hover": "#24313A",
    "rail_active": "#26433F",
    "rail_text": "#CBD6DB",
    "rail_muted": "#9AACB6",
    "rail_text_active": "#B1E5D5",
    "chevron": (ASSETS / "chevron_dark.png").as_posix(),
    "right": (ASSETS / "right_dark.png").as_posix(),
    "up": (ASSETS / "up_dark.png").as_posix(),
    "down": (ASSETS / "down_dark.png").as_posix(),
    "check": (ASSETS / "check_on_dark.png").as_posix(),
}

_STYLE = Template("""
QWidget { color: $text; font-size: 13px; }
QMainWindow, QDialog { background: $window; }
QWidget#Root { background: $rail; }
QWidget#Content { background: $window; }
QWidget#NavRail { background: $rail; border-right: 1px solid $border; }
QWidget#NavBody { background: $rail; }
QScrollArea#NavScroll { background: $rail; }
QWidget#Header { background: transparent; border-bottom: 1px solid $border; padding-bottom: 8px; }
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
QLabel#Wordmark { color: $text; font-size: 17px; font-weight: 700; }
QLabel#WordmarkSub { color: $rail_muted; font-size: 11px; }
QLabel#Seal {
    background: $primary; color: $on_primary; border-radius: 8px;
    font-size: 15px; font-weight: 700;
}
QLabel#NavSection { color: $rail_muted; font-size: 11px; font-weight: 600; padding: 14px 12px 4px 12px; }
QPushButton#NavItem {
    background: transparent; border: none; border-radius: 8px; text-align: left;
    padding: 8px 12px; min-height: 18px; color: $rail_text; font-size: 14px; font-weight: 500;
}
QPushButton#NavItem:hover { background: $rail_hover; color: $rail_text_active; }
QPushButton#NavItem:checked { background: $rail_active; color: $rail_text_active; font-weight: 700; }
QPushButton#NavItem:focus { border: 1px solid $primary; }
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
    padding: 6px 13px; min-height: 20px; font-weight: 500;
}
QPushButton:hover, QToolButton:hover { background: $surface_hover; border-color: $primary; color: $primary; }
QPushButton:pressed, QToolButton:pressed { background: $primary_soft; }
QPushButton:focus, QToolButton:focus { border-color: $primary; }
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
QPushButton[variant="subtle"]:disabled { background: $surface_alt; border-color: $border; color: $disabled; }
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
QTableWidget { gridline-color: $border; border-radius: 8px; }
QGraphicsView { background: $surface_alt; border: 1px solid $border; border-radius: 10px; }
QHeaderView::section {
    background: transparent; color: $text_subtle; border: none;
    border-bottom: 1px solid $border; padding: 7px 8px; font-size: 12px; font-weight: 600;
}
QTreeWidget { show-decoration-selected: 0; }
QTreeWidget::branch:selected { background: $primary_soft; }
QTreeWidget::branch:open:has-children { image: url($down); }
QTreeWidget::branch:closed:has-children { image: url($right); }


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
QFrame#Card, QFrame#PaneCard, QFrame#HeroCard, QFrame#ActionCard {
    background: $surface; border: 1px solid $border; border-radius: 14px;
}
QFrame#HeroCard { border-radius: 12px; background: $surface_alt; }
QFrame#ActionCard { border-radius: 12px; }
QFrame#ActionCard[featured="true"] { border: 1px solid $primary; background: $primary_soft; }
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
    font-size: 26px; font-weight: 700; color: $text;
}
QLabel#PageLead { color: $text_muted; font-size: 13px; }
QLabel#HeroPlan { font-size: 15px; font-weight: 500; color: $text; }
QLabel#SectionTitle { font-size: 15px; font-weight: 700; color: $text; }
QWidget#Practice QFrame#PaneCard { border: none; border-radius: 14px; }
QWidget#Practice QTextBrowser { font-size: 16px; }
QWidget#Practice QFrame#PreviewWell { background: $window; border: none; }
QWidget#Practice QComboBox, QWidget#Practice QLineEdit, QWidget#Practice QSpinBox {
    background: $surface_alt; border-color: $border;
}
QWidget#Practice QComboBox:focus, QWidget#Practice QLineEdit:focus, QWidget#Practice QSpinBox:focus {
    border-color: $primary;
}
QWidget#Practice QPushButton { padding: 6px 9px; }
QWidget#Practice QPushButton[variant="primary"] { padding: 7px 18px; font-weight: 600; }
QWidget#Practice QLabel#Clock { color: $text_muted; font-size: 16px; }
QLabel#ActionTitle { font-size: 17px; font-weight: 700; color: $text; }
QLabel#ActionDetail { color: $text_muted; font-size: 13px; }
QLabel#ScopeLabel { color: $primary; font-size: 14px; font-weight: 600; }
QLabel#Caption { color: $text_muted; font-size: 12px; }
QLabel#Clock {
    font-family: "Cascadia Mono", Consolas, "Courier New", monospace;
    font-size: 18px; font-weight: 600; color: $accent;
}
QLabel#Empty { color: $text_subtle; font-size: 13px; }
QLabel#EmptyTitle { color: $text_muted; font-size: 14px; font-weight: 600; }
QLabel#EmptyHint { color: $text_subtle; font-size: 12px; }
QLabel#MetricValue {
    font-size: 22px; font-weight: 700; color: $text;
}
QLabel#MetricLabel { color: $text_subtle; font-size: 12px; }
QLabel#MetricValueAccent {
    font-size: 22px; font-weight: 700; color: $accent;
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


BACKGROUNDS = {"classic": "原色", "indigo": "靛蓝", "pine": "松绿", "iris": "藤紫"}
_COLOR_KEYS = "window rail surface surface_alt surface_hover border border_strong primary primary_hover primary_pressed primary_soft on_primary".split()
_PALETTES = {
    "indigo": (
        "E8EDF9 E0E7F7 FFFFFF F2F5FC E6ECFA D4DDF1 A5B3D3 4056B8 344AA4 263D91 E0E7FF FFFFFF",
        "101932 141F3C 202D4D 2B3A5D 34466D 394B71 62759C AABEFF C2CFFF 94A9FF 314779 101932"),
    "pine": (
        "E2F0E9 DAEAE1 FCFFFD EEF7F1 DFEFE6 CEDFD6 A2BFB0 156650 105442 0C4637 D5EEE2 FFFFFF",
        "0D201C 122922 1B342D 254238 305045 38574C 638575 88DBB6 A3E6CA 6AC59E 275541 09281D"),
    "iris": (
        "F1EAF8 EAE1F4 FFFDFF F7F2FB EFE6F8 E2D6EC BCA9D0 724699 603987 502B74 EDDEF9 FFFFFF",
        "20182D 281F36 332843 413454 503F66 56456C 816E97 D7B5FC E4CBFF C89DEE 553A71 261237"),
}


def tokens(dark=False):
    base = DARK if dark else LIGHT
    app = QApplication.instance()
    pair = _PALETTES.get(app.property("xcBackground")) if app else None
    if not pair:
        return base
    colors = dict(zip(_COLOR_KEYS, ("#" + code for code in pair[bool(dark)].split())))
    colors.update(disabled="#94A0B5" if dark else "#798297",
                  rail_active=colors["primary_soft"], rail_text_active=colors["primary"],
                  rail_hover=colors["surface_hover"])
    return {**base, **colors}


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
        "Link": "primary",
        "LinkVisited": "text_muted",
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


def window_icon(dark):
    values = tokens(dark)
    icon = QIcon()
    for size in (16, 20, 24, 32, 40, 48, 64, 128, 256):
        image = QPixmap(size, size)
        image.fill(Qt.GlobalColor.transparent)
        with QPainter(image) as painter:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(values["primary"]))
            painter.drawRoundedRect(image.rect(), size / 4, size / 4)
            font = QFont()
            font.setFamilies(FAMILIES)
            font.setBold(True)
            font.setPixelSize(round(size * 0.75))
            painter.setFont(font)
            painter.setPen(QColor(values["on_primary"]))
            painter.drawText(image.rect(), Qt.AlignmentFlag.AlignCenter, "研")
        icon.addPixmap(image)
    return icon


def apply_window_frame(window, dark):
    window.setWindowIcon(window_icon(dark))
    if QApplication.platformName() != "windows":
        return

    import ctypes
    values = tokens(dark)

    def colorref(key):
        color = QColor(values[key])
        return color.red() | (color.green() << 8) | (color.blue() << 16)

    # DWM ignores unsupported attributes on older Windows versions.
    hwnd = ctypes.c_void_p(int(window.winId()))
    try:
        set_attribute = ctypes.windll.dwmapi.DwmSetWindowAttribute
        for attribute, value in ((20, int(dark)), (34, colorref("rail")),
                                 (35, colorref("rail")), (36, colorref("text"))):
            data = ctypes.c_uint32(value)
            result = set_attribute(hwnd, attribute, ctypes.byref(data), ctypes.sizeof(data))
            if attribute == 20 and result != 0:  # Earlier Windows 10 dark mode
                set_attribute(hwnd, 19, ctypes.byref(data), ctypes.sizeof(data))
    except (AttributeError, OSError):
        pass  # Keep native decorations when DWM is unavailable.


def current_dark():
    app = QApplication.instance()
    if app is None:
        return False
    return app.property("xcDark") is True


def set_dark(app, dark):
    app.setProperty("xcDark", bool(dark))
    apply(app, bool(dark))
