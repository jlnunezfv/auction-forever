"""Light and dark look (Qt Fusion style with our own colours).

Colours keep one meaning everywhere: green = sells soon / good,
orange = your auction or a cancellation, red = a problem.

Design tokens (UX N-02, plan 25 §3.1, visual system doc 10 §2-§4)
------------------------------------------------------------------
``LIGHT_TOKENS`` and ``DARK_TOKENS`` are the single source of every colour of
the app: semantic roles (surfaces, text, accent, positive / warning / negative
/ info), a few roles of the classic stylesheet (controls, focus, checked
buttons) and the chart palettes. ``SPACING``, ``RADIUS``, ``TYPE_SCALE`` and
``FONT_PT`` hold the sizes. The stylesheet is generated from them by
``stylesheet()``; nothing else in the app writes a colour of its own.

``LIGHT`` / ``DARK`` (and ``colors()``) are the tokens plus the historical
names (``window``, ``base``, ``muted``, ``green`` ...) kept as aliases so that
the existing pages keep working unchanged.

The dark theme looks exactly as before N-02. The light theme only changes the
colours that failed WCAG 2.1 AA contrast (UX-030); the list is in
``LIGHT_CONTRAST_FIXES`` and is checked by tests/test_theme_tokens.py.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication, QPalette
from PySide6.QtWidgets import QApplication

THEMES = ("system", "light", "dark")

# -- sizes (shared by both themes) ---------------------------------------------
# Spacing scale in logical px (doc 10 §4, the same xs..xl scale as the addons).
SPACING = {"sp1": 2, "sp2": 4, "sp3": 8, "sp4": 12, "sp5": 16, "sp6": 24}
# Corner radii in logical px. sm/md are the denser radii of the new interface;
# control/card/pill are the radii of the classic stylesheet.
RADIUS = {"xs": 2, "sm": 3, "md": 4, "control": 6, "card": 8, "pill": 10}
# Type scale in points (doc 10 §3): points, never px, so Windows scales them.
TYPE_SCALE = {"xs": 8, "sm": 9, "base": 10, "md": 11, "lg": 13, "xl": 15}
# Font sizes (pt) of the classic stylesheet by role. Most are steps of the
# scale; the four "classic_*" sizes are outside it and are kept so that the
# classic interface looks the same (they go away with the classic pages).
FONT_PT = {
    "fs_base": TYPE_SCALE["base"], "fs_small": TYPE_SCALE["sm"], "fs_tiny": TYPE_SCALE["xs"],
    "fs_sidebar": TYPE_SCALE["md"], "fs_group_head": TYPE_SCALE["lg"],
    "fs_card_value": TYPE_SCALE["xl"],
    "fs_block_title": 12, "fs_app_title": 14, "fs_page_title": 16, "fs_big": 18,
}

# -- colours ----------------------------------------------------------------------
# Token -> colour. Names follow doc 10 §2 (``--bg-window`` -> ``bg_window``).
# ``text_accent`` is doc 10's ``--accent-text`` (gold used AS text); it has a
# different name because the historical alias ``accent_text`` means the text
# drawn ON the accent (``accent_fg``).
LIGHT_TOKENS: dict = {
    # surfaces
    "bg_window": "#f4f5f7", "bg_surface": "#ffffff", "bg_surface_alt": "#f7f8fa",
    "bg_card": "#ffffff", "bg_control": "#ffffff",
    "bg_sidebar": "#20242c", "bg_sidebar_sel": "#343a46",
    # lines
    "border": "#d9dce1", "border_strong": "#8c929c",
    # text
    "text": "#1d2129", "text_muted": "#5f6673", "text_disabled": "#8c929c",
    "text_on_sidebar": "#d6d9df",
    # accent (gold): a fill; as text use text_accent
    "accent": "#c8922a", "accent_fg": "#1d2129", "text_accent": "#8a5a00",
    "selection_bg": "#fbe7b5", "selection_fg": "#1d2129", "pick_bg": "#ffe680",
    # semantic
    "positive": "#1f7a3a", "positive_bg": "#d9f2df",
    "warning": "#a14a00", "warning_bg": "#fde7c8",
    "negative": "#b42318", "negative_bg": "#fde2e0",
    "info": "#2563eb", "info_bg": "#edf2fd",
    # roles of the classic stylesheet
    "control_border": "#8c929c",   # outline of fields and buttons (WCAG 1.4.11)
    "focus": "#8a5a00",            # border of the focused field
    # gold text on bg_sidebar_sel (selected sidebar item, checked button)
    "accent_on_sidebar_sel": "#e0a93b",
    # charts
    "bands": ("#8fd18f", "#b5e3b5", "#d6f0d6", "#eef9ee"),
    "chart_lines": ("#8a5a00", "#2563eb", "#7c3aed"), "chart_bars": "#5c9a6b",
    # categorical series (Gold page), fixed order, checked for colour blindness
    "series": ("#257de0", "#c2410c", "#0f766e", "#9a6700", "#be185d", "#008a17", "#6a4ce2",
               "#ec4647"),
}
DARK_TOKENS: dict = {
    "bg_window": "#17191e", "bg_surface": "#1f2228", "bg_surface_alt": "#24282f",
    "bg_card": "#22262d", "bg_control": "#2a2e36",
    "bg_sidebar": "#111317", "bg_sidebar_sel": "#2a2f39",
    "border": "#363b45", "border_strong": "#767d8a",
    "text": "#e6e8eb", "text_muted": "#9aa1ac", "text_disabled": "#6b7280",
    "text_on_sidebar": "#c9cdd4",
    "accent": "#e0a93b", "accent_fg": "#17191e", "text_accent": "#e0a93b",
    "selection_bg": "#3a3020", "selection_fg": "#e6e8eb", "pick_bg": "#5c4a0a",
    "positive": "#5cc77a", "positive_bg": "#1d3a26",
    "warning": "#f0a03c", "warning_bg": "#3f2c12",
    "negative": "#f27066", "negative_bg": "#43201e",
    "info": "#7aa7ff", "info_bg": "#1e2a44",
    # the dark controls keep their historical outline (dark is unchanged by N-02)
    "control_border": "#363b45", "focus": "#e0a93b", "accent_on_sidebar_sel": "#e0a93b",
    "bands": ("#2e6b3a", "#285a32", "#22492a", "#1d3823"),
    "chart_lines": ("#e0a93b", "#7aa7ff", "#b68cff"), "chart_bars": "#3f7a4f",
    "series": ("#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef",
               "#eb6263"),
}

# Historical colour name -> token. These names are what the pages read with
# colors()["..."]; they stay valid as aliases.
ALIASES = {
    "window": "bg_window", "base": "bg_surface", "alt": "bg_surface_alt", "card": "bg_card",
    "button": "bg_control", "sidebar": "bg_sidebar", "sidebar_sel": "bg_sidebar_sel",
    "sidebar_text": "text_on_sidebar", "muted": "text_muted", "accent_text": "accent_fg",
    "green": "positive", "green_bg": "positive_bg", "orange": "warning",
    "orange_bg": "warning_bg", "red": "negative", "red_bg": "negative_bg", "blue": "info",
}

# Light colours changed by N-02 for contrast (UX-030): historical value -> new
# value, with the reason. Everything else of both themes is as before N-02.
LIGHT_CONTRAST_FIXES = (
    ("text_muted", "#6b7280", "#5f6673", "muted text on the window was 4.43:1, now 5.30:1"),
    ("accent_fg", "#ffffff", "#1d2129",
     "text on gold (primary button, selected row) was 2.76:1, now 5.84:1"),
    ("warning", "#b45309", "#a14a00", "orange text on its notice background was 4.17:1, now 4.99:1"),
    ("text_accent", "#c8922a", "#8a5a00",
     "gold used as text (tabs, 'More', group heads, info button) was 2.53-2.76:1, now 5.43-5.93:1"),
    ("focus", "#c8922a", "#8a5a00", "focused field border was 2.76:1, now 5.93:1"),
    ("control_border", "#d9dce1", "#8c929c", "field and button outline was 1.37:1, now 3.13:1"),
    ("accent_on_sidebar_sel", "#c8922a", "#e0a93b",
     "gold text on the selected sidebar item, the sync tile and a checked button was 4.13:1,"
     " now 5.39:1"),
    ("chart_lines[0]", "#c8922a", "#8a5a00", "gold price line was 2.76:1, now 5.93:1"),
    ("chart_bars", "#9ccfa8", "#5c9a6b", "volume bars were 1.76:1, now 3.34:1"),
    ("series[1]", "#f47230", "#c2410c", "orange series was 2.88:1, now 5.18:1"),
    ("series[2]", "#00b894", "#0f766e", "teal series was 2.54:1, now 5.47:1"),
    ("series[3]", "#f2a600", "#9a6700", "yellow series was 2.05:1, now 4.87:1"),
    ("series[4]", "#ee7fac", "#be185d", "pink series was 2.54:1, now 6.04:1"),
)


def _with_aliases(tokens: dict) -> dict:
    out = dict(tokens)
    for old, token in ALIASES.items():
        out[old] = tokens[token]
    return out


LIGHT = _with_aliases(LIGHT_TOKENS)
DARK = _with_aliases(DARK_TOKENS)

_current = dict(LIGHT)


def colors() -> dict:
    """The colours of the theme in use (tokens and historical aliases)."""
    return _current


def is_dark(mode: str) -> bool:
    if mode == "dark":
        return True
    if mode == "light":
        return False
    hints = QGuiApplication.styleHints()
    return hasattr(hints, "colorScheme") and hints.colorScheme() == Qt.ColorScheme.Dark


def stylesheet(c: dict) -> str:
    """The application stylesheet for the theme ``c`` (LIGHT or DARK)."""
    radius = {f"r_{k}": v for k, v in RADIUS.items()}
    return STYLE_TEMPLATE.format(**c, **FONT_PT, **radius)


def palette(c: dict) -> QPalette:
    """The Qt palette of the theme ``c`` (LIGHT or DARK)."""
    pal = QPalette()
    roles = {
        QPalette.Window: c["bg_window"], QPalette.WindowText: c["text"],
        QPalette.Base: c["bg_surface"], QPalette.AlternateBase: c["bg_surface_alt"],
        QPalette.Text: c["text"], QPalette.Button: c["bg_control"],
        QPalette.ButtonText: c["text"], QPalette.ToolTipBase: c["bg_card"],
        QPalette.ToolTipText: c["text"], QPalette.Highlight: c["accent"],
        QPalette.HighlightedText: c["accent_fg"], QPalette.PlaceholderText: c["text_muted"],
        QPalette.Link: c["info"], QPalette.Mid: c["border"], QPalette.Midlight: c["border"],
    }
    for role, value in roles.items():
        pal.setColor(role, QColor(value))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        pal.setColor(QPalette.Disabled, role, QColor(c["text_muted"]))
    return pal


def apply_theme(app: QApplication, mode: str) -> None:
    c = DARK if is_dark(mode) else LIGHT
    _current.clear()
    _current.update(c)
    app.setStyle("Fusion")
    app.setPalette(palette(c))
    app.setStyleSheet(stylesheet(c))


# The stylesheet: placeholders are token names, FONT_PT roles and r_<RADIUS> names.
# Doubled braces are literal braces of Qt style sheets.
STYLE_TEMPLATE = """
QWidget {{ font-size: {fs_base}pt; }}
#Sidebar {{ background: {bg_sidebar}; border: none; }}
#Page {{ background: {bg_window}; }}
#Sidebar QListWidget {{ background: {bg_sidebar}; color: {text_on_sidebar}; border: none;
    font-size: {fs_sidebar}pt; outline: 0; }}
#Sidebar QListWidget::item {{ padding: 9px 14px; border-radius: {r_control}px; margin: 1px 8px; }}
#Sidebar QListWidget::item:selected {{ background: {bg_sidebar_sel}; color: {accent_on_sidebar_sel}; }}
#Sidebar QListWidget::item:hover:!selected {{ background: {bg_sidebar_sel}; }}
#Sidebar QListWidget::item:disabled {{ color: {text_on_sidebar}; font-size: {fs_tiny}pt; font-weight: 600;
    padding: 12px 14px 2px; background: transparent; }}
#AppTitle {{ color: {accent}; font-size: {fs_app_title}pt; font-weight: 600; padding: 14px 16px 10px; }}
#SidebarFoot {{ color: {text_on_sidebar}; padding: 8px 16px; font-size: {fs_small}pt; }}
#Sidebar QScrollBar:vertical {{ background: {bg_sidebar}; width: 8px; border: none; }}
#Sidebar QScrollBar::handle:vertical {{ background: {bg_sidebar_sel}; border-radius: {r_md}px;
    min-height: 30px; }}
#Sidebar QScrollBar::add-line, #Sidebar QScrollBar::sub-line {{ height: 0; }}
#Sidebar QScrollBar::add-page, #Sidebar QScrollBar::sub-page {{ background: none; }}
#SyncTile {{ background: {bg_sidebar_sel}; border: 1px solid {bg_sidebar_sel}; border-radius: {r_card}px; }}
#SyncTile:hover {{ border-color: {accent}; }}
#SyncTile[clickable="false"], #SyncTile[clickable="false"]:hover {{ background: transparent;
    border-color: {bg_sidebar_sel}; }}
#SyncTile[busy="true"] {{ border-color: {accent}; }}
#SyncTitle {{ color: {text_on_sidebar}; font-weight: 600; }}
#SyncTime {{ color: {accent_on_sidebar_sel}; font-size: {fs_sidebar}pt; font-weight: 600; }}
#SyncSub {{ color: {text_on_sidebar}; font-size: {fs_tiny}pt; }}
QProgressBar#SyncBar {{ background: {bg_sidebar}; border: none; border-radius: {r_xs}px; }}
QProgressBar#SyncBar::chunk {{ background: {accent}; border-radius: {r_xs}px; }}
#ContextBar {{ background: {bg_surface}; border-bottom: 1px solid {border}; }}
#SubNavBar {{ background: {bg_surface}; border-bottom: 1px solid {border}; }}
QTabBar#SubNav::tab {{ padding: 6px 14px; border: none; color: {text_muted}; background: transparent; }}
QTabBar#SubNav::tab:selected {{ color: {text}; border-bottom: 2px solid {accent}; font-weight: 600; }}
QTabBar#SubNav::tab:hover {{ color: {text}; }}
#PageTitle {{ font-size: {fs_page_title}pt; font-weight: 600; }}
#Muted, QLabel[muted="true"] {{ color: {text_muted}; }}
#MoreButton {{ color: {text_accent}; border: none; background: transparent; }}
#Card {{ background: {bg_card}; border: 1px solid {border}; border-radius: {r_card}px; }}
#CardTitle {{ color: {text_muted}; font-size: {fs_small}pt; }}
#CardValue {{ font-size: {fs_card_value}pt; font-weight: 600; }}
#CardSub {{ color: {text_muted}; font-size: {fs_small}pt; }}
#Big {{ font-size: {fs_big}pt; font-weight: 600; color: {text_accent}; }}
#Notice {{ background: {warning_bg}; color: {warning}; border-radius: {r_control}px; padding: 6px 10px; }}
#Good {{ background: {positive_bg}; color: {positive}; border-radius: {r_control}px; padding: 6px 10px; }}
#Bad {{ background: {negative_bg}; color: {negative}; border-radius: {r_control}px; padding: 6px 10px; }}
#Plain {{ background: {bg_surface_alt}; color: {text_muted}; border-radius: {r_control}px; padding: 6px 10px; }}
#GroupHead {{ font-size: {fs_group_head}pt; font-weight: 600; color: {text_accent}; padding-top: 10px; }}
#BlockTitle {{ font-size: {fs_block_title}pt; font-weight: 600; }}
QToolButton#InfoButton {{ border: 1px solid {text_accent}; border-radius: {r_pill}px; color: {text_accent};
    background: transparent; font-weight: 700; min-width: 20px; max-width: 20px;
    min-height: 20px; max-height: 20px; padding: 0; }}
QToolButton#InfoButton:hover {{ background: {accent}; color: {accent_fg}; }}
#Card[link="true"]:hover {{ border-color: {accent}; }}
QPushButton {{ padding: 5px 12px; border: 1px solid {control_border}; border-radius: {r_control}px;
    background: {bg_control}; }}
QPushButton:hover {{ border-color: {accent}; }}
QPushButton#Primary {{ background: {accent}; color: {accent_fg}; border-color: {accent};
    font-weight: 600; }}
QPushButton#Primary:disabled {{ background: {bg_control}; color: {text_muted}; border-color: {border}; }}
QPushButton#Danger {{ color: {negative}; }}
QPushButton:checked {{ background: {bg_sidebar_sel}; color: {accent_on_sidebar_sel}; }}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{ padding: 4px 6px; border: 1px solid {control_border};
    border-radius: {r_control}px; background: {bg_surface}; }}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{ border-color: {focus}; }}
QTableView {{ border: 1px solid {border}; border-radius: {r_control}px; gridline-color: {border};
    selection-background-color: {accent}; selection-color: {accent_fg}; }}
QHeaderView::section {{ background: {bg_surface_alt}; padding: 5px 6px; border: none;
    border-right: 1px solid {border}; border-bottom: 1px solid {border}; font-weight: 600; }}
QTreeWidget {{ border: 1px solid {border}; border-radius: {r_control}px; }}
QTabWidget::pane {{ border: 1px solid {border}; border-radius: {r_control}px; top: -1px; }}
QTabBar::tab {{ padding: 6px 14px; border: none; }}
QTabBar::tab:selected {{ color: {text_accent}; border-bottom: 2px solid {accent}; }}
QGroupBox {{ border: 1px solid {border}; border-radius: {r_card}px; margin-top: 14px; padding: 10px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 4px; font-weight: 600; }}
QStatusBar {{ border-top: 1px solid {border}; }}
QStatusBar QLabel {{ color: {text_muted}; padding: 0 8px; }}
QToolTip {{ border: 1px solid {border}; padding: 4px; }}
"""
