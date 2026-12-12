"""Light and dark look (Qt Fusion style with our own colours).

Colours keep one meaning everywhere: green = sells soon / good,
orange = your auction or a cancellation, red = a problem.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication, QPalette
from PySide6.QtWidgets import QApplication

THEMES = ("system", "light", "dark")

LIGHT = {
    "window": "#f4f5f7", "base": "#ffffff", "alt": "#f7f8fa", "text": "#1d2129",
    "muted": "#6b7280", "button": "#ffffff", "border": "#d9dce1", "accent": "#c8922a",
    "accent_text": "#ffffff", "sidebar": "#20242c", "sidebar_text": "#d6d9df",
    "sidebar_sel": "#343a46", "card": "#ffffff",
    "green": "#1f7a3a", "green_bg": "#d9f2df", "orange": "#b45309", "orange_bg": "#fde7c8",
    "red": "#b42318", "red_bg": "#fde2e0", "blue": "#2563eb",
    "pick_bg": "#ffe680",
    "bands": ("#8fd18f", "#b5e3b5", "#d6f0d6", "#eef9ee"),
    "chart_lines": ("#c8922a", "#2563eb", "#7c3aed"), "chart_bars": "#9ccfa8",
    # categorical series (Gold page), fixed order, checked for colour blindness
    "series": ("#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2",
               "#ec4647"),
}
DARK = {
    "window": "#17191e", "base": "#1f2228", "alt": "#24282f", "text": "#e6e8eb",
    "muted": "#9aa1ac", "button": "#2a2e36", "border": "#363b45", "accent": "#e0a93b",
    "accent_text": "#17191e", "sidebar": "#111317", "sidebar_text": "#c9cdd4",
    "sidebar_sel": "#2a2f39", "card": "#22262d",
    "green": "#5cc77a", "green_bg": "#1d3a26", "orange": "#f0a03c", "orange_bg": "#3f2c12",
    "red": "#f27066", "red_bg": "#43201e", "blue": "#7aa7ff",
    "pick_bg": "#5c4a0a",
    "bands": ("#2e6b3a", "#285a32", "#22492a", "#1d3823"),
    "chart_lines": ("#e0a93b", "#7aa7ff", "#b68cff"), "chart_bars": "#3f7a4f",
    "series": ("#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef",
               "#eb6263"),
}

_current = dict(LIGHT)


def colors() -> dict:
    """The colours of the theme in use."""
    return _current


def is_dark(mode: str) -> bool:
    if mode == "dark":
        return True
    if mode == "light":
        return False
    hints = QGuiApplication.styleHints()
    return hasattr(hints, "colorScheme") and hints.colorScheme() == Qt.ColorScheme.Dark


def apply_theme(app: QApplication, mode: str) -> None:
    c = DARK if is_dark(mode) else LIGHT
    _current.clear()
    _current.update(c)
    app.setStyle("Fusion")
    pal = QPalette()
    roles = {
        QPalette.Window: c["window"], QPalette.WindowText: c["text"], QPalette.Base: c["base"],
        QPalette.AlternateBase: c["alt"], QPalette.Text: c["text"], QPalette.Button: c["button"],
        QPalette.ButtonText: c["text"], QPalette.ToolTipBase: c["card"],
        QPalette.ToolTipText: c["text"], QPalette.Highlight: c["accent"],
        QPalette.HighlightedText: c["accent_text"], QPalette.PlaceholderText: c["muted"],
        QPalette.Link: c["blue"], QPalette.Mid: c["border"], QPalette.Midlight: c["border"],
    }
    for role, value in roles.items():
        pal.setColor(role, QColor(value))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        pal.setColor(QPalette.Disabled, role, QColor(c["muted"]))
    app.setPalette(pal)
    app.setStyleSheet(STYLE.format(**c))


STYLE = """
QWidget {{ font-size: 10pt; }}
#Sidebar {{ background: {sidebar}; border: none; }}
#Page {{ background: {window}; }}
#Sidebar QListWidget {{ background: {sidebar}; color: {sidebar_text}; border: none;
    font-size: 11pt; outline: 0; }}
#Sidebar QListWidget::item {{ padding: 9px 14px; border-radius: 6px; margin: 1px 8px; }}
#Sidebar QListWidget::item:selected {{ background: {sidebar_sel}; color: {accent}; }}
#Sidebar QListWidget::item:hover:!selected {{ background: {sidebar_sel}; }}
#Sidebar QListWidget::item:disabled {{ color: {sidebar_text}; font-size: 8pt; font-weight: 600;
    padding: 12px 14px 2px; background: transparent; }}
#AppTitle {{ color: {accent}; font-size: 14pt; font-weight: 600; padding: 14px 16px 10px; }}
#SidebarFoot {{ color: {sidebar_text}; padding: 8px 16px; font-size: 9pt; }}
#Sidebar QScrollBar:vertical {{ background: {sidebar}; width: 8px; border: none; }}
#Sidebar QScrollBar::handle:vertical {{ background: {sidebar_sel}; border-radius: 4px;
    min-height: 30px; }}
#Sidebar QScrollBar::add-line, #Sidebar QScrollBar::sub-line {{ height: 0; }}
#Sidebar QScrollBar::add-page, #Sidebar QScrollBar::sub-page {{ background: none; }}
#SyncTile {{ background: {sidebar_sel}; border: 1px solid {sidebar_sel}; border-radius: 8px; }}
#SyncTile:hover {{ border-color: {accent}; }}
#SyncTile[clickable="false"], #SyncTile[clickable="false"]:hover {{ background: transparent;
    border-color: {sidebar_sel}; }}
#SyncTile[busy="true"] {{ border-color: {accent}; }}
#SyncTitle {{ color: {sidebar_text}; font-weight: 600; }}
#SyncTime {{ color: {accent}; font-size: 11pt; font-weight: 600; }}
#SyncSub {{ color: {sidebar_text}; font-size: 8pt; }}
QProgressBar#SyncBar {{ background: {sidebar}; border: none; border-radius: 2px; }}
QProgressBar#SyncBar::chunk {{ background: {accent}; border-radius: 2px; }}
#ContextBar {{ background: {base}; border-bottom: 1px solid {border}; }}
#SubNavBar {{ background: {base}; border-bottom: 1px solid {border}; }}
QTabBar#SubNav::tab {{ padding: 6px 14px; border: none; color: {muted}; background: transparent; }}
QTabBar#SubNav::tab:selected {{ color: {text}; border-bottom: 2px solid {accent}; font-weight: 600; }}
QTabBar#SubNav::tab:hover {{ color: {text}; }}
#PageTitle {{ font-size: 16pt; font-weight: 600; }}
#Muted, QLabel[muted="true"] {{ color: {muted}; }}
#MoreButton {{ color: {accent}; border: none; background: transparent; }}
#Card {{ background: {card}; border: 1px solid {border}; border-radius: 8px; }}
#CardTitle {{ color: {muted}; font-size: 9pt; }}
#CardValue {{ font-size: 15pt; font-weight: 600; }}
#CardSub {{ color: {muted}; font-size: 9pt; }}
#Big {{ font-size: 18pt; font-weight: 600; color: {accent}; }}
#Notice {{ background: {orange_bg}; color: {orange}; border-radius: 6px; padding: 6px 10px; }}
#Good {{ background: {green_bg}; color: {green}; border-radius: 6px; padding: 6px 10px; }}
#Bad {{ background: {red_bg}; color: {red}; border-radius: 6px; padding: 6px 10px; }}
#Plain {{ background: {alt}; color: {muted}; border-radius: 6px; padding: 6px 10px; }}
#GroupHead {{ font-size: 13pt; font-weight: 600; color: {accent}; padding-top: 10px; }}
#BlockTitle {{ font-size: 12pt; font-weight: 600; }}
QToolButton#InfoButton {{ border: 1px solid {accent}; border-radius: 10px; color: {accent};
    background: transparent; font-weight: 700; min-width: 20px; max-width: 20px;
    min-height: 20px; max-height: 20px; padding: 0; }}
QToolButton#InfoButton:hover {{ background: {accent}; color: {accent_text}; }}
#Card[link="true"]:hover {{ border-color: {accent}; }}
QPushButton {{ padding: 5px 12px; border: 1px solid {border}; border-radius: 6px;
    background: {button}; }}
QPushButton:hover {{ border-color: {accent}; }}
QPushButton#Primary {{ background: {accent}; color: {accent_text}; border-color: {accent};
    font-weight: 600; }}
QPushButton#Primary:disabled {{ background: {button}; color: {muted}; border-color: {border}; }}
QPushButton#Danger {{ color: {red}; }}
QPushButton:checked {{ background: {sidebar_sel}; color: {accent}; }}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{ padding: 4px 6px; border: 1px solid {border};
    border-radius: 6px; background: {base}; }}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{ border-color: {accent}; }}
QTableView {{ border: 1px solid {border}; border-radius: 6px; gridline-color: {border};
    selection-background-color: {accent}; selection-color: {accent_text}; }}
QHeaderView::section {{ background: {alt}; padding: 5px 6px; border: none;
    border-right: 1px solid {border}; border-bottom: 1px solid {border}; font-weight: 600; }}
QTreeWidget {{ border: 1px solid {border}; border-radius: 6px; }}
QTabWidget::pane {{ border: 1px solid {border}; border-radius: 6px; top: -1px; }}
QTabBar::tab {{ padding: 6px 14px; border: none; }}
QTabBar::tab:selected {{ color: {accent}; border-bottom: 2px solid {accent}; }}
QGroupBox {{ border: 1px solid {border}; border-radius: 8px; margin-top: 14px; padding: 10px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 4px; font-weight: 600; }}
QStatusBar {{ border-top: 1px solid {border}; }}
QStatusBar QLabel {{ color: {muted}; padding: 0 8px; }}
QToolTip {{ border: 1px solid {border}; padding: 4px; }}
"""
