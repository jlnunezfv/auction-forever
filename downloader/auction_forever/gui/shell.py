"""The new interface: ShellWindow (UX plan 25 §1.2-§1.3 and §2.1, N-10).

The window of prototype v2.3.1: a top bar (back / forward, search, the
auction house shown, the data and in-game signals, the switch back to the
classic window, the menu), a sidebar with the destinations of the new tree
(nav.NEW) that folds into an icon rail below 1440 logical px and opens as an
overlay below 960 px, the sub pages as tabs above the page, and the status
bar of the classic window.

Until the new pages exist (phase 2), each sub page HOSTS a page of today
(new instances of the same classes, made by this window: a widget has one
parent) with the inner tabs of plan 25 §2.1. Everything the window does
besides its layout (timers, badges, sync tiles, the item sheet, the status
bar, the quit check, the B1 notice) is MainWindow's, inherited unchanged:
both windows implement host.WindowHost, and only one of them exists in a
process (switching restarts the app, plan 25 §5).

PO decision D-04 (d04.py) is applied by MainWindow, so both windows hide
the same cards and show the same costs and profit warning band on the same
hosted pages; here the band sits above the provisional panels.

What only this window shows:

* Lab (App accuracy, Validation Center, Profiling) only with "Show
  developer tools" (Settings › Preferences or the ☰ menu);
* provisional panels of Help (Getting started, workflow, shortcuts, release
  notes) and Lab › Profiling (§2.1) above the page they host;
* its own page Data › Status (N-12, page_status.py) and the sync chip of the
  top bar: the six stages of App -> Data.lua -> /reload -> game (plan 25
  §3.4), the same texts on both, kept across restarts (prefs ``sync_state``);
* the window sizes of §3.2 (UX N-13, gui/fit.py): it fits 853x432 logical
  px; each hosted page scrolls vertically (Today, Flips and Sell queue never
  sideways), header buttons and sub page tabs that do not fit go to "⋯",
  every destination stays visible, dialogs fit the available space with
  their buttons visible, the first window takes 90 % of the available space
  and a saved geometry that does not fit is moved inside.

The keys (N-11) come from gui/shortcuts.py: the New / Classic scheme (a
preference switched in Help › Shortcuts or Settings › Preferences, without a
restart), the "What moved" card shown until it is closed, the hint after a
key whose meaning changed, F1 = Help for the page shown, Ctrl+/ = Help ›
Shortcuts, Ctrl+Tab between sub pages, Esc and Ctrl+Q (asks while a task
runs). The classic window keeps its own keys.

No economic logic lives here: the market chip only opens Settings at
"Auction house shown now" (what the pages show; it does not write your own
auction house), and nothing here exports, queues or changes a
list, a budget or the automatic-flip lock.
"""

from __future__ import annotations

import html
import logging
import time

from PySide6.QtCore import QEvent, QRect, QStringListModel, Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QAbstractSpinBox, QApplication, QButtonGroup, QCheckBox,
                               QComboBox, QCompleter, QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QMenu, QMessageBox,
                               QPlainTextEdit, QPushButton, QRadioButton, QScrollArea,
                               QSpinBox, QTabBar, QTabWidget, QTextEdit, QToolButton,
                               QVBoxLayout, QWidget)

from .. import __version__
from . import d04, fit, host, nav
from . import shortcuts as sc
from .main_window import MainWindow
from .page_home import HomePage
from .page_status import StatusPage, SyncTracker, TopSyncChip, simulation_available
from .page_today import INVESTMENTS_LATER, TodayPage
from .syncbuttons import SyncButton
from .ui.style import Themed, qss

log = logging.getLogger(__name__)

# Window widths (logical px) of plan 25 §1.2: the sidebar is a rail of icons
# below RAIL_BELOW and an overlay opened with ☰ below OVERLAY_BELOW.
RAIL_BELOW = 1440
OVERLAY_BELOW = 960
# The search box of the top bar: its minimum width, and how far it narrows when
# the top bar does not fit otherwise (_fit_top_bar).
SEARCH_MIN = 150
SEARCH_MIN_NARROW = 80
SIDEBAR_WIDTH = 200
RAIL_WIDTH = 60
# The page keeps at least this height under the "What moved" card: in a lower
# window (853x432, a sub page with its band) the card is one line with "Show
# what moved" (P2-1 of the phase 1 integration review, PO 24-12).
PAGE_MIN_HEIGHT = 150
WHAT_MOVED_SHOW = "Show what moved"
WHAT_MOVED_HIDE = "Hide the list"
WHAT_MOVED_TOGGLE = "toggle"
# The card's margins (left, top, right, bottom): the compact form is one line
# of text and links, so a low window keeps its page (853x432 with a band).
WHAT_MOVED_MARGINS = {"full": (12, 8, 12, 8), "compact": (12, 4, 12, 4)}
# Opened from its compact form the list leaves the page at least this height
# and scrolls inside the card when it is taller (never less than one row).
PAGE_OPEN_MIN_HEIGHT = 80
WHAT_MOVED_LIST_MIN = 40


def what_moved_line(opened: bool) -> str:
    """The compact "What moved" card: one line, its links instead of buttons."""
    return ("<b>What moved</b>: new keys in this layout (Ctrl+1 … Ctrl+3 as before)."
            f" <a href='{WHAT_MOVED_TOGGLE}'>{WHAT_MOVED_HIDE if opened else WHAT_MOVED_SHOW}"
            "</a> · <a href='got'>Got it</a> · <a href='classic'>Keep classic shortcuts</a>")

LAB_HIDDEN = ("{label} is in Lab, shown with Show developer tools (Settings › Preferences, or"
              " the ☰ menu).")
# Routes that show the whole Settings page (one page until N-33): one title.
WHOLE_PAGE_TITLES = {"settings": "Settings"}
# Settings › Advanced of the new layout (N-12, plan 25 §3.4).
RELOAD_LABEL = "<b>New layout</b>: \"Type /reload\" shown for up to"
RELOAD_HELP = ("After Data.lua is written, the top bar and Data › Status say \"Written HH:MM ·"
               " type /reload\" and the posts that need the new file wait. After this long (or"
               " earlier, with \"I typed /reload\" or a load record of the addon imported after"
               " the write) they say \"Written HH:MM · load not confirmed\": check in AF-Sell,"
               " then post. The time is not evidence that the game loaded the file; only a"
               " receipt of the addon for that file is, and the addon does not send one yet.")
# Help › Game and app workflow: the sections of Formulas & methodology it shows (§2.1).
WORKFLOW_SECTIONS = (("basics", "Data and markets"), ("timing", "When the numbers are updated"),
                     ("listsync", "Your lists reach the addon"),
                     ("dataage", "How old the prices sent to the addon are"))
QUIT_RUNNING = ("Still running: {tasks}.\n\nQuit anyway? A task stopped half way saves"
                " nothing; it starts again the next time.")

STYLE = """
#ShellTopBar {{ background: {bg_surface}; border-bottom: 1px solid {border}; }}
#ShellTopBar QToolButton {{ border: none; padding: 4px 6px; border-radius: {r_control}px; }}
#ShellTopBar QToolButton:hover {{ background: {bg_surface_alt}; }}
QToolButton#MarketChip {{ border: 1px solid {border_strong}; padding: 3px 8px; font-weight: 600; }}
QToolButton#ShellSignal {{ color: {text_muted}; }}
#HostBar {{ background: {bg_surface}; border-bottom: 1px solid {border}; }}
#ShellPanel {{ background: {bg_surface}; border: 1px solid {border}; border-radius: {r_md}px; }}
#ShellPanel QLabel {{ color: {text}; }}
#ShellToast {{ background: {bg_surface_alt}; border: 1px solid {border_strong};
              border-radius: {r_md}px; }}
"""
RAIL_LIST = ("QListWidget::item {{ padding: 9px 0px; margin: 1px 6px;"
             " border-radius: {r_control}px; }}")
# UX N-13: a window too low for the destinations: lower rows (sidebar or rail).
ROW_PAD, ROW_PAD_COMPACT = 9, 3
COMPACT_LIST = ("QListWidget::item {{ padding: 3px 14px; margin: 0px 8px;"
                " border-radius: {r_control}px; }}")
COMPACT_RAIL = ("QListWidget::item {{ padding: 3px 0px; margin: 0px 6px;"
                " border-radius: {r_control}px; }}")


class _Chrome(Themed, QWidget):
    """The central widget: restyles the shell's own parts with the theme."""

    def style_sheet(self) -> str:
        return qss(STYLE)


def host_label(sub: nav.Sub, host_: nav.Host) -> str:
    """The name of one page hosted by a sub page with several (its tab above the page)."""
    if host_.as_tab:
        return host_.as_tab
    return host_.tabs[0] if len(host_.tabs) == 1 else sub.label


def host_anchor(host_: nav.Host) -> str:
    """The anchor that opens one hosted page of a route ("" for the whole page)."""
    if host_.as_tab:
        return nav.anchor(host_.as_tab)
    return nav.anchor(host_.tabs[0]) if host_.tabs else ""


def editing_field(widget: QWidget | None) -> QWidget | None:
    """The text field / spin box being typed in (Esc belongs to it), or None.
    A read-only field, a plain combo box or any other widget: None."""
    if isinstance(widget, QLineEdit) and not widget.isReadOnly():
        # an editable combo box's line edit: the combo box itself
        parent = widget.parentWidget()
        return parent if isinstance(parent, (QComboBox, QAbstractSpinBox)) else widget
    if isinstance(widget, QAbstractSpinBox) and not widget.isReadOnly():
        return widget
    if isinstance(widget, QComboBox) and widget.isEditable():
        return widget
    if isinstance(widget, (QTextEdit, QPlainTextEdit)) and not widget.isReadOnly():
        return widget
    return None


# Status lines (set_status) start a read of the sync stage at most this often.
SYNC_STATUS_GAP_S = 1.0


class _Dirty(set):
    """The window's set of pages to read again: a classic page replaced in
    the new window (nav.REPLACED) stands for the page that replaces it."""

    def __init__(self, keys=()):
        super().__init__(nav.REPLACED.get(k, k) for k in keys)

    def add(self, key) -> None:
        super().add(nav.REPLACED.get(key, key))

    def update(self, *groups) -> None:
        for keys in groups:
            super().update(nav.REPLACED.get(k, k) for k in keys)

    def discard(self, key) -> None:
        super().discard(nav.REPLACED.get(key, key))


class ShellWindow(MainWindow):
    """The new interface (host.WindowHost)."""

    SHELL = host.NEW

    def __init__(self, shared):
        self.dev_tools = bool(shared.prefs[host.DEV_TOOLS_PREF])
        self.route: str | None = None          # route shown, with its anchor
        self.forward_history: list[str] = []
        self._route_host: dict[str, int] = {}  # route -> hosted page shown last
        self._side_mode = "expanded"           # expanded / rail / overlay
        self._side_choice: str | None = None   # ☰ in a wide window: expanded or rail
        self._overlay_open = False
        self._side_expanded = True
        self._nav_style: tuple[bool, bool] | None = None   # (expanded, compact) applied
        self.panels: dict[str, QWidget] = {}
        # (available space, frame) used instead of the screen's (tools/ui_matrix.py)
        self.area_override: tuple[QRect, tuple[int, int]] | None = None
        self.top_bar_over = 0                  # px the top bar lacks (_fit_top_bar)
        # N-11: the shortcut scheme (gui/shortcuts.py) and its QShortcut objects.
        self.scheme, retired = sc.retire(shared.prefs[sc.SCHEME_PREF])
        self._keys: dict[str, QShortcut] = {}
        self._dest_keys: list[QShortcut] = []
        self.scheme_radios: list[dict[str, QRadioButton]] = []
        self.help_anchor_shown: str | None = None
        # N-12: the App -> game sync stage (made before the pages: Data › Status shows it).
        self.sync_tracker = SyncTracker(shared)
        super().__init__(shared)
        self.sync_tracker.setParent(self)
        self.setWindowTitle(f"Auction Forever {__version__} · new layout")
        # UX N-13 (plan 25 §3.2): the smallest approved space, 853x432, fits.
        self.setMinimumSize(fit.MIN_WINDOW)
        self.place_window(bool(shared.prefs["window"]))
        self.dialog_fitter = fit.DialogFitter(self)
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self.dialog_fitter)
        self._update_side_mode()
        self._start_shortcut_transition(retired)
        # Read on the window's own timers (no timer or connection of its own, so
        # both windows run the same ones): the light (update_light, every
        # syncstatus.POLL_SECONDS at most), the status line (set_status: a line of
        # the list synchronisation) and refresh_status (every 30 s, after imports).
        self._sync_polled = 0.0
        self._sync_soon = False                # a read asked by a status line is due
        self.sync_tracker.changed.connect(self._sync_changed)
        self.sync_tracker.poll(full=True)
        self._sync_changed()

    def _page_classes(self) -> tuple:
        # N-20: the new Today replaces the classic one here (nav.REPLACED); the
        # classic window keeps HomePage, unchanged.
        return tuple(c for c in super()._page_classes() if c is not HomePage) + (
            StatusPage, TodayPage)

    # The pages that read again ("dirty"): a classic page key replaced here
    # (nav.REPLACED, e.g. "home" marked by an import) names the new page.
    @property
    def dirty(self) -> set[str]:
        return self._dirty

    @dirty.setter
    def dirty(self, keys) -> None:
        self._dirty = _Dirty(keys)

    # -- building (hooks of MainWindow) -------------------------------------------------
    def _build_central(self) -> QWidget:
        central = _Chrome()
        central.restyle()
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self._top_bar())
        self.body = QWidget()
        body = QHBoxLayout(self.body)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        self.sidebar = self._sidebar()
        body.addWidget(self.sidebar)
        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(0)
        self.subnav_holder = QFrame(objectName="SubNavBar")
        sub_layout = QHBoxLayout(self.subnav_holder)
        sub_layout.setContentsMargins(16, 4, 16, 0)
        self.subnav = self._subnav()
        sub_layout.addWidget(self.subnav)
        self.subnav_more = fit.more_button("More sub pages")
        sub_layout.addWidget(self.subnav_more)
        sub_layout.addStretch(1)
        self.subnav_holder.installEventFilter(self)
        right.addWidget(self.subnav_holder)
        # A sub page hosting several pages (Results › Trades, Data › Downloads).
        self.hostbar_holder = QFrame(objectName="HostBar")
        host_layout = QHBoxLayout(self.hostbar_holder)
        host_layout.setContentsMargins(16, 2, 16, 0)
        self.hostbar = self._subnav()
        self.hostbar.tabBarClicked.disconnect()
        self.hostbar.tabBarClicked.connect(self._hostbar_clicked)
        host_layout.addWidget(self.hostbar)
        self.hostbar_more = fit.more_button("More pages of this sub page")
        host_layout.addWidget(self.hostbar_more)
        host_layout.addStretch(1)
        self.hostbar_holder.installEventFilter(self)
        self.hostbar_holder.hide()
        right.addWidget(self.hostbar_holder)
        # N-11: the "What moved" card (once) and the hint after a key that changed.
        notes = self.notes = QVBoxLayout()
        notes.setContentsMargins(16, 6, 16, 0)
        self.what_moved = self._what_moved_card()
        notes.addWidget(self.what_moved)
        self.toast = self._toast()
        notes.addWidget(self.toast)
        right.addLayout(notes)
        # The band and the provisional panels of the route shown.
        self.panel_area = QWidget()
        panel_layout = QVBoxLayout(self.panel_area)
        panel_layout.setContentsMargins(16, 8, 16, 0)
        panel_layout.setSpacing(6)
        self.band = d04.make_band()
        panel_layout.addWidget(self.band)
        for route, panel in self._make_panels().items():
            self.panels[route] = panel
            panel_layout.addWidget(panel)
        right.addWidget(self.panel_area)
        # Each page in a scroll area (UX N-13): it never forces the window's size.
        self.stack = fit.PageStack()
        right.addWidget(self.stack, 1)
        self.stack.installEventFilter(self)
        body.addLayout(right, 1)
        outer.addWidget(self.body, 1)
        self.body.installEventFilter(self)
        return central

    def _top_bar(self) -> QWidget:
        bar = QFrame(objectName="ShellTopBar")
        self.top_bar = bar
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(6)
        self.menu_button = QToolButton(text="\u2630")
        self.menu_button.setToolTip("Show or fold the sidebar")
        self.menu_button.clicked.connect(self.toggle_sidebar)
        self.back_button = QToolButton(text="\u25c0")
        self.back_button.setToolTip("Back (Alt+Left)")
        self.back_button.clicked.connect(self.back)
        self.forward_button = QToolButton(text="\u25b6")
        self.forward_button.setToolTip("Forward (Alt+Right)")
        self.forward_button.clicked.connect(self.forward)
        for w in (self.menu_button, self.back_button, self.forward_button):
            layout.addWidget(w)
        # The context of the classic window: the auction house list
        # (_fill_context; Settings › Window shows it as "Auction house shown
        # now", it is not in the top bar) and the item search, the same widgets.
        self.market = QComboBox()
        self.market.currentIndexChanged.connect(self._market_picked)
        self.search = QLineEdit(placeholderText="Search items   (Ctrl+K)")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(SEARCH_MIN)
        self.search.setMaximumWidth(420)
        self.completer = QCompleter(self)
        self.completer.setCompletionMode(QCompleter.UnfilteredPopupCompletion)
        self.completer.setModel(QStringListModel(self))
        self.completer.setMaxVisibleItems(15)
        self.search.setCompleter(self.completer)
        self.completer.activated.connect(self._search_picked)
        self.search.textEdited.connect(self._search_typed)
        self.search.returnPressed.connect(self._search_enter)
        layout.addWidget(self.search, 1)
        # Shows the auction house; it does not change it (Settings does).
        self.market_chip = QToolButton(objectName="MarketChip")
        self.market_chip.setToolTip("The auction house the pages show. Click to change it:"
                                    " Settings, \"Auction house shown now\" (it does not"
                                    " change your own auction house).")
        self.market_chip.clicked.connect(self.show_market_setting)
        layout.addWidget(self.market_chip)
        layout.addStretch(1)
        self.signal_data = QToolButton(objectName="ShellSignal")
        self.signal_data.setToolTip("Age of the newest market data. Click for Data › Status.")
        self.signal_data.clicked.connect(lambda: self.go("data/status"))
        self.signal_ingame = QToolButton(objectName="ShellSignal")
        self.signal_ingame.setToolTip("Newest in-game scan copied. Click for Data › Status.")
        self.signal_ingame.clicked.connect(lambda: self.go("data/status"))
        # N-12: the stage of App -> game (the same chip and texts as Data › Status).
        self.signal_sync = TopSyncChip(self.sync_tracker.model)
        self.signal_sync.clicked.connect(lambda: self.go("data/status"))
        layout.addWidget(self.signal_data)
        layout.addWidget(self.signal_ingame)
        layout.addWidget(self.signal_sync)
        layout.addWidget(self._switch_button(host.CLASSIC))
        self.more_button = QToolButton(text="More \u2630")
        self.more_button.setPopupMode(QToolButton.InstantPopup)
        menu = QMenu(self.more_button)
        # the market chip, when the top bar has no room for it (_fit_top_bar)
        self.market_action = menu.addAction("", self.show_market_setting)
        self.market_action.setVisible(False)
        menu.addAction("Switch to classic interface", lambda: self.switch_layout(host.CLASSIC))
        self.dev_action = menu.addAction("Show developer tools (Lab)")
        self.dev_action.setCheckable(True)
        self.dev_action.setChecked(self.dev_tools)
        self.dev_action.toggled.connect(self.set_dev_tools)
        menu.addSeparator()
        menu.addAction("Keyboard shortcuts", self.show_shortcuts)
        menu.addAction("Formulas && methodology", lambda: self.go("help/formulas"))
        self.more_button.setMenu(menu)
        layout.addWidget(self.more_button)
        self._fill_context()
        return bar

    def _sidebar(self) -> QWidget:
        side = QFrame(objectName="Sidebar")
        side.setFixedWidth(SIDEBAR_WIDTH)
        layout = QVBoxLayout(side)
        layout.setContentsMargins(0, 0, 0, 8)
        self.app_title = QLabel("Auction Forever", objectName="AppTitle")
        layout.addWidget(self.app_title)
        self.nav = QListWidget()
        self.app_head = None
        for dest in nav.NEW:
            if dest.app and self.app_head is None:
                self.app_head = QListWidgetItem("APP")
                self.app_head.setFlags(Qt.NoItemFlags)
                self.nav.addItem(self.app_head)
            item = QListWidgetItem("")
            item.setData(Qt.UserRole, dest.key)
            item.setToolTip(f"{dest.label}  ({dest.shortcut})" if dest.shortcut else dest.label)
            self.nav.addItem(item)
            item.setHidden(dest.dev_only and not self.dev_tools)
        self.nav.setFocusPolicy(Qt.NoFocus)
        self.nav.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.nav.itemClicked.connect(lambda item: self._nav_clicked(item.data(Qt.UserRole)))
        layout.addWidget(self.nav, 1)
        # The addons' versions and the two sync tiles, as in the classic window.
        from .. import addonupdate

        self._addon_states = {a: addonupdate.AddonState(a) for a in addonupdate.ADDONS}
        self.addon_buttons: dict[str, SyncButton] = {}
        for addon in addonupdate.ADDONS:
            button = SyncButton(addonupdate.TITLES[addon], [
                ("Check for new versions now", lambda: self.check_addon_versions(True)),
                ("Open Settings › Files && addons", lambda: self.go("settings/files"))])
            button.clicked.connect(lambda a=addon: self._addon_version_clicked(a))
            self.addon_buttons[addon] = button
        self.sync_download = SyncButton("Download API", [
            ("Download now", self._download_clicked),
            ("Open Data › Downloads", lambda: self.go("data/downloads"))])
        self.sync_download.clicked.connect(self._download_clicked)
        self.sync_addon = SyncButton("Import in-game", [
            ("Check the addon files now", self._addon_clicked),
            ("Open Data › In-game scans", lambda: self.go("data/ingame")),
            ("Open the addon files folder", lambda: self.shared.action("ingame_folder")),
            ("Choose the folders in Settings", lambda: self.go("settings/files"))])
        self.sync_addon.clicked.connect(self._addon_clicked)
        self.tiles = QWidget()
        tiles = QVBoxLayout(self.tiles)
        tiles.setContentsMargins(6, 0, 6, 0)   # N-13: "Import in-game" whole
        tiles.setSpacing(6)
        for button in self.addon_buttons.values():
            tiles.addWidget(button)
        tiles.addWidget(self.sync_download)
        tiles.addWidget(self.sync_addon)
        layout.addWidget(self.tiles)
        self._fill_sidebar_texts()
        return side

    def _make_panels(self) -> dict[str, QWidget]:
        """The provisional panels of §2.1, shown above the page their route hosts."""
        def panel(text: str, *buttons: tuple[str, object]) -> QFrame:
            frame = QFrame(objectName="ShellPanel")
            row = QHBoxLayout(frame)
            row.setContentsMargins(12, 8, 12, 8)
            lab = QLabel(text)
            lab.setWordWrap(True)
            lab.setTextFormat(Qt.RichText)
            lab.linkActivated.connect(self._panel_link)
            row.addWidget(lab, 1)
            for name, fn in buttons:
                b = QPushButton(name)
                b.clicked.connect(fn)
                row.addWidget(b, 0, Qt.AlignTop)
            frame.hide()
            return frame

        panels = {}
        # Settings › Preferences: the interface and the developer tools.
        prefs_panel = QFrame(objectName="ShellPanel")
        grid = QGridLayout(prefs_panel)
        grid.setContentsMargins(12, 8, 12, 8)
        grid.addWidget(QLabel("<b>Interface</b>: the new layout (a preview; the classic window"
                              " is still the default)."), 0, 0)
        back = QPushButton(host.SWITCH_TEXT[host.CLASSIC])
        back.setToolTip(host.switch_tip(host.CLASSIC))
        back.clicked.connect(lambda: self.switch_layout(host.CLASSIC))
        grid.addWidget(back, 0, 1)
        self.dev_check = QCheckBox("Show developer tools (Lab: App accuracy, Validation Center,"
                                   " Profiling)")
        self.dev_check.setChecked(self.dev_tools)
        self.dev_check.toggled.connect(self.set_dev_tools)
        grid.addWidget(self.dev_check, 1, 0, 1, 2)
        grid.addWidget(self._scheme_selector("<b>Keyboard</b>:"), 2, 0, 1, 2)
        grid.setColumnStretch(0, 1)
        prefs_panel.hide()
        panels["settings/preferences"] = prefs_panel
        panels["help/start"] = panel(
            "<b>Getting started</b> (provisional until N-34). First-time setup asks for the"
            " Battle.net API keys and the game folders, then downloads. Then read <a"
            " href='go:help/workflow'>Game and app workflow</a> and the formulas below.",
            ("Open First-time setup", self._open_setup),
            ("Game and app workflow", lambda: self.go("help/workflow")))
        links = " · ".join(f"<a href='anchor:{a}'>{t}</a>" for a, t in WORKFLOW_SECTIONS)
        panels["help/workflow"] = panel(
            "<b>Game and app workflow</b> (provisional until N-34): the sections of Formulas &"
            f" methodology that explain it: {links}.")
        panels["help/shortcuts"] = self._shortcuts_panel()
        panels["help/releases"] = panel(
            f"<b>Release notes</b> are not in the app yet (N-34). This is version {__version__};"
            " the formulas below are those of this version.")
        panels["settings/advanced"] = self._advanced_panel()
        # D-F2-05: the Investments card of Today is hidden before ECO-01
        panels["results/overview"] = panel(f"<b>Investments</b>: {INVESTMENTS_LATER}")
        panels["lab/profiling"] = panel(
            "<b>Profiling</b>: \"Activate profiling\" and the folder are on the Log page below.")
        return panels

    def _advanced_panel(self) -> QFrame:
        """Settings › Advanced of the new layout (N-12): the time limit of "type
        /reload" (a window preference: it never changes Data.lua)."""
        from .. import syncstatus

        frame = QFrame(objectName="ShellPanel")
        grid = QGridLayout(frame)
        grid.setContentsMargins(12, 8, 12, 8)
        grid.addWidget(QLabel(RELOAD_LABEL), 0, 0)
        self.reload_minutes = QSpinBox()
        lo, hi = syncstatus.RELOAD_MINUTES_RANGE
        self.reload_minutes.setRange(lo, hi)
        self.reload_minutes.setSuffix(" min")
        self.reload_minutes.setValue(int(round(syncstatus.reload_minutes(
            self.shared.prefs[syncstatus.RELOAD_PREF]))))
        self.reload_minutes.setToolTip(RELOAD_HELP)
        self.reload_minutes.setAccessibleName(RELOAD_LABEL)
        self.reload_minutes.valueChanged.connect(self._reload_minutes_changed)
        grid.addWidget(self.reload_minutes, 0, 1)
        help_ = QLabel(RELOAD_HELP)
        help_.setWordWrap(True)
        help_.setObjectName("Muted")
        grid.addWidget(help_, 1, 0, 1, 3)
        grid.setColumnStretch(2, 1)
        frame.hide()
        return frame

    def _reload_minutes_changed(self, value: int) -> None:
        from .. import syncstatus

        self.shared.prefs[syncstatus.RELOAD_PREF] = float(value)
        self._poll_sync()

    def _start_page(self) -> str:
        """The route of the last session in this window, else the classic
        window's page migrated (nav.migrate_page_pref), else Today."""
        prefs = self.shared.prefs
        return (nav.migrate_page_pref(prefs[host.PAGE_PREF], self.dev_tools)
                or nav.migrate_page_pref(prefs["page"], self.dev_tools) or "today/today")

    def _shortcuts(self) -> None:
        """The keys of gui/shortcuts.py: COMMON, then the scheme's destinations."""
        handlers = {
            "help_for_page": self.help_for_page, "shortcuts": self.show_shortcuts,
            "search": self._focus_search, "back": self.back, "forward": self.forward,
            "next_sub": lambda: self.step_sub(1), "prev_sub": lambda: self.step_sub(-1),
            "escape": self.escape, "refresh": self.refresh_all,
            "download": self._download_clicked, "export_table": self.export_current,
            "theme": lambda: self.shared.action("toggle_theme"), "quit": self.quit_asked,
        }
        for c in sc.COMMON:
            shortcut = QShortcut(QKeySequence(c.key), self, activated=handlers[c.action])
            if c.action == "shortcuts":
                # Ctrl+/ and its alternatives may all match one press on a
                # layout where "/" needs Shift: they do the same, so an
                # ambiguous match still opens the list.
                shortcut.activatedAmbiguously.connect(handlers[c.action])
            self._keys[c.key] = shortcut
        self._register_destinations()

    def _register_destinations(self) -> None:
        """(Re)make the destination keys of the scheme, without a restart."""
        for shortcut in self._dest_keys:
            self._keys.pop(shortcut.key().toString(), None)
            shortcut.setEnabled(False)
            shortcut.setParent(None)
            shortcut.deleteLater()
        self._dest_keys = []
        for dest, seq in sc.SHORTCUT_MAP[self.scheme].items():
            shortcut = QShortcut(QKeySequence(seq), self,
                                 activated=lambda d=dest, k=seq: self.destination_key(d, k))
            self._dest_keys.append(shortcut)
            self._keys[seq] = shortcut
        self._fill_sidebar_tips()

    def _focus_search(self) -> None:
        self.search.setFocus()
        self.search.selectAll()

    # -- N-11: shortcut actions ---------------------------------------------------------
    def destination_key(self, dest: str, key: str) -> None:
        """A destination key: open it, then (new scheme, the first 14 days, 3
        times per key at most) say what the key opened before."""
        self.go(self.last_sub.get(dest, dest))
        prefs = self.shared.prefs
        hint = sc.hint_due(key, self.scheme, time.time(), prefs[sc.HINT_UNTIL_PREF] or 0,
                           prefs[sc.HINT_COUNTS_PREF] or {})
        if hint is not None:
            counts = dict(prefs[sc.HINT_COUNTS_PREF] or {})
            counts[key] = int(counts.get(key, 0)) + 1
            prefs[sc.HINT_COUNTS_PREF] = counts
            self.show_toast(hint.text, (f"Go to {sc.dest_label(hint.old_dest)}",
                                        lambda d=hint.old_dest: self.go(self.last_sub.get(d, d))))

    def help_for_page(self) -> None:
        """F1: Help › Formulas & methodology at the section of the page shown."""
        current = self.current_page()
        here = "item" if current is self.pages.get("item") else self.route
        anchor = sc.help_anchor(here)
        self.go("help/formulas")
        text = self.pages["methodology"].text
        if anchor:
            text.scrollToAnchor(anchor)
        else:
            text.verticalScrollBar().setValue(0)
        self.help_anchor_shown = anchor

    def step_sub(self, step: int) -> None:
        """Ctrl+Tab / Ctrl+Shift+Tab: the next / previous sub page. With the
        focus in a page's own tabs, those tabs move instead (as Qt does)."""
        widget = QApplication.focusWidget()
        while widget is not None and widget is not self:
            if isinstance(widget, QTabWidget) and widget.count() > 1:
                widget.setCurrentIndex((widget.currentIndex() + step) % widget.count())
                return
            widget = widget.parentWidget()
        if self.route is None or not self.subnav_holder.isVisibleTo(self):
            return
        count = self.subnav.count()
        if count > 1:
            index = (self.subnav.currentIndex() + step) % count
            self.go(self.subnav.tabData(index))

    def escape(self) -> None:
        """Esc: with the focus in a text field or spin box, only leave the
        field (what was typed stays, the page does not change); else close
        the sidebar overlay, else leave the item sheet. It never stops or
        cancels a task."""
        field = editing_field(QApplication.focusWidget())
        if field is not None and field.window() is self:
            field.clearFocus()
            return
        page_escape = getattr(self.current_page(), "escape", None)
        if callable(page_escape) and page_escape():
            return       # the page closed something of its own (Today's detail panel)
        if self._overlay_open:
            self._close_overlay()
        elif self.current_page() is self.pages.get("item") and self.history:
            self.back()

    def running_tasks(self) -> list[str]:
        """The long tasks running now (the status bar's), the download first."""
        names = [t.title for t in self.shared.tasks.values()]
        if self._download_running() is not None and "Download" not in names:
            names.insert(0, "Download")
        return names

    def quit_asked(self) -> None:
        """Ctrl+Q: asks first while a task is running (UX-018), then quits as
        the tray's Quit does (its own checks of pending changes included)."""
        running = self.running_tasks()
        if running:
            answer = QMessageBox.question(
                self, "Quit Auction Forever", QUIT_RUNNING.format(tasks=", ".join(running)),
                QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel)
            if answer != QMessageBox.Yes:
                return
        self.shared.action("quit")

    # -- N-11: schemes, What moved, hints ---------------------------------------------
    def set_scheme(self, scheme: str) -> None:
        """New / Classic shortcuts: saved, and the keys change at once."""
        scheme = sc.scheme_of(scheme)
        for radios in self.scheme_radios:
            if not radios[scheme].isChecked():
                radios[scheme].blockSignals(True)
                radios[scheme].setChecked(True)
                radios[scheme].blockSignals(False)
        if scheme == self.scheme:
            return
        self.scheme = scheme
        self.shared.prefs[sc.SCHEME_PREF] = scheme
        self._register_destinations()
        self._fill_shortcut_texts()
        if scheme == sc.CLASSIC:
            self.hide_toast()
        self.set_status(f"{sc.SCHEME_NAMES[scheme]} on.")

    def _scheme_selector(self, title: str) -> QWidget:
        box = QWidget()
        row = QHBoxLayout(box)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(QLabel(title))
        group = QButtonGroup(box)
        radios = {}
        for scheme in sc.SCHEMES:
            radio = QRadioButton(sc.SCHEME_NAMES[scheme])
            radio.setChecked(scheme == self.scheme)
            radio.toggled.connect(lambda on, s=scheme: on and self.set_scheme(s))
            group.addButton(radio)
            row.addWidget(radio)
            radios[scheme] = radio
        row.addStretch(1)
        self.scheme_radios.append(radios)
        return box

    def _shortcuts_panel(self) -> QFrame:
        frame = QFrame(objectName="ShellPanel")
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.addWidget(QLabel("<b>Keyboard shortcuts of the new layout</b> (the classic"
                                " window keeps its own)."))
        layout.addWidget(self._scheme_selector("Use:"))
        self.shortcuts_table = QLabel()
        self.shortcuts_table.setTextFormat(Qt.RichText)
        self.shortcuts_table.setWordWrap(True)
        layout.addWidget(self.shortcuts_table)
        note = QLabel(sc.CLASSIC_UNTIL)
        note.setWordWrap(True)
        layout.addWidget(note)
        frame.hide()
        return frame

    def _fill_shortcut_texts(self) -> None:
        """Help › Shortcuts, the Settings row and the sidebar's tooltips, from
        the one table of gui/shortcuts.py."""
        e = html.escape
        on = {sc.CLASSIC: 1, sc.NEW: 2}[self.scheme]
        head = "".join(f"<th align='left'>{'&#9654; ' if i == on else ''}{t}&nbsp;&nbsp;</th>"
                       for i, t in enumerate(("Action", "Classic", "New", "")))
        body = "".join(
            f"<tr><td>{e(a)}&nbsp;&nbsp;</td><td><b>{e(c)}</b>&nbsp;&nbsp;</td>"
            f"<td><b>{e(n)}</b>&nbsp;&nbsp;</td><td>{'changes' if ch else ''}</td></tr>"
            for a, c, n, ch in sc.table())
        self.shortcuts_table.setText(f"<table cellpadding='1'><tr>{head}</tr>{body}</table>")
        settings = self.pages.get("settings")
        label = getattr(settings, "shortcuts_label", None)
        if label is not None:
            label.setText(f"{sc.SCHEME_NAMES[self.scheme]} (Help › Shortcuts, Ctrl+/):<br>"
                          + "<br>".join(f"<b>{e(k)}</b>: {e(t)}" for k, t in sc.rows(self.scheme)))
        self._fill_sidebar_tips()

    def _fill_sidebar_tips(self) -> None:
        if not hasattr(self, "nav"):
            return
        keys = dict(sc.SHORTCUT_MAP[self.scheme])
        for d in nav.NEW:
            if d.key == "help":
                keys["help"] = "F1"
        for i in range(self.nav.count()):
            item = self.nav.item(i)
            key = item.data(Qt.UserRole)
            if key is None:
                continue
            label = sc.dest_label(key)
            item.setToolTip(f"{label}  ({keys[key]})" if key in keys else label)

    def _what_moved_card(self) -> QFrame:
        """The card: the whole list with Got it / Keep classic shortcuts, or (in
        a low window) one line whose links open the whole list under it
        (scrolling inside the card when it is taller than the room left), close
        it again, or close the card (PO 24-12: compact, opened on demand, never
        out of reach)."""
        frame = QFrame(objectName="ShellPanel")
        frame.setAccessibleName("What moved")
        outer = QVBoxLayout(frame)
        outer.setContentsMargins(*WHAT_MOVED_MARGINS["full"])
        outer.setSpacing(4)
        layout = self.what_moved_row = QHBoxLayout()
        layout.setContentsMargins(0, 0, 0, 0)
        outer.addLayout(layout)
        e = html.escape
        rows = "".join(f"<tr><td><b>{e(k)}</b>&nbsp;&nbsp;</td><td>{e(b)} &rarr; {e(n)}</td></tr>"
                       for k, b, n in sc.moved())
        whole = ("<b>What moved</b>: the new layout has its own keys. Ctrl+1 … Ctrl+3 are as"
                 f" before.<table cellpadding='1'>{rows}</table>")
        self.what_moved_text = QLabel(whole)
        self.what_moved_text.setTextFormat(Qt.RichText)
        self.what_moved_text.setWordWrap(True)
        layout.addWidget(self.what_moved_text, 1)
        # the compact form: one line of text and links, no buttons (low windows)
        self.what_moved_opened = False
        self.what_moved_short = QLabel(what_moved_line(False))
        self.what_moved_short.setTextFormat(Qt.RichText)
        self.what_moved_short.setWordWrap(True)
        self.what_moved_short.setTextInteractionFlags(Qt.TextBrowserInteraction)  # Tab, Enter
        self.what_moved_short.setToolTip("The list of every key is also in More ☰ › Keyboard"
                                         " shortcuts.")
        # delta review 24-12, P3-5: links in a label are read worse than buttons by a
        # screen reader: the label says what it is and which links it holds, and
        # it takes the keyboard focus (Tab moves between the links, Enter opens one)
        self.what_moved_short.setFocusPolicy(Qt.StrongFocus)
        self._name_what_moved_short()
        self.what_moved_short.linkActivated.connect(self._what_moved_link)
        self.what_moved_short.hide()
        layout.addWidget(self.what_moved_short, 1)
        got = QPushButton("Got it")
        got.setDefault(True)
        got.clicked.connect(lambda: self.close_what_moved(keep_classic=False))
        keep = QPushButton("Keep classic shortcuts")
        keep.clicked.connect(lambda: self.close_what_moved(keep_classic=True))
        self.what_moved_buttons = (got, keep)
        for b in (got, keep):
            layout.addWidget(b, 0, Qt.AlignTop)
        # the whole list opened from the one line: it scrolls inside the card
        self.what_moved_list_text = QLabel(whole)
        self.what_moved_list_text.setTextFormat(Qt.RichText)
        self.what_moved_list_text.setWordWrap(True)
        self.what_moved_list_text.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.what_moved_list = QScrollArea()
        self.what_moved_list.setFrameShape(QFrame.NoFrame)
        self.what_moved_list.setWidgetResizable(True)
        # the text wraps at the area's width: nothing is ever to the right
        self.what_moved_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.what_moved_list.setWidget(self.what_moved_list_text)
        self.what_moved_list.viewport().setAutoFillBackground(False)
        self.what_moved_list_text.setAutoFillBackground(False)
        self.what_moved_list.hide()
        outer.addWidget(self.what_moved_list)
        self.what_moved_form = "full"
        frame.hide()
        return frame

    def _name_what_moved_short(self) -> None:
        """The compact line's accessible name and description (P3-5)."""
        toggle = WHAT_MOVED_HIDE if self.what_moved_opened else WHAT_MOVED_SHOW
        self.what_moved_short.setAccessibleName("What moved: new keys in this layout")
        self.what_moved_short.setAccessibleDescription(
            f"Links: {toggle}, Got it, Keep classic shortcuts. Tab moves between the links;"
            " Enter or Space opens one.")

    def _what_moved_link(self, href: str) -> None:
        if href == WHAT_MOVED_TOGGLE:
            self.open_what_moved(not self.what_moved_opened)
        elif href == "got":
            self.close_what_moved(keep_classic=False)
        elif href == "classic":
            self.close_what_moved(keep_classic=True)

    def open_what_moved(self, opened: bool) -> None:
        """The compact card's "Show what moved" / "Hide the list"."""
        self.what_moved_opened = opened
        self.what_moved_short.setText(what_moved_line(opened))
        self._name_what_moved_short()
        self._fit_what_moved()

    def _what_moved_height(self, label: QLabel) -> int:
        """The card's height with `label` (the whole list with its buttons, or
        the one line of the compact form), at its width now, border included."""
        card = self.what_moved
        form = "compact" if label is self.what_moved_short else "full"
        left, top, right, bottom = WHAT_MOVED_MARGINS[form]
        width = card.width() - left - right - 2 * card.frameWidth()
        if form == "compact":
            return label.heightForWidth(max(1, width)) + top + bottom + 2 * card.frameWidth()
        spacing = self.what_moved_row.spacing()
        width -= sum(b.sizeHint().width() + spacing for b in self.what_moved_buttons)
        tallest = max([label.heightForWidth(max(1, width))]
                      + [b.sizeHint().height() for b in self.what_moved_buttons])
        return tallest + top + bottom + 2 * card.frameWidth()

    def _what_moved_full_height(self) -> int:
        return self._what_moved_height(self.what_moved_text)

    def _fit_what_moved_soon(self) -> None:
        """After the layout pass under way: the card's own height is set after
        the page's, and a change of the card lays the window out again."""
        if not getattr(self, "_what_moved_due", False):
            self._what_moved_due = True
            QTimer.singleShot(0, self, self._fit_what_moved)

    def _fit_what_moved(self) -> None:
        """Until it is closed, the card shows its whole list while the page
        keeps PAGE_MIN_HEIGHT below it; otherwise it is compact: one line with
        "Show what moved" · Got it · Keep classic shortcuts as links (PO 24-12).
        Opened, the list takes the room the page can spare down to
        PAGE_OPEN_MIN_HEIGHT and scrolls inside the card when it is taller;
        "Hide the list" makes it one line again. The card is never hidden
        before it is closed. The space of the card and the page together is
        measured the same way whatever is shown, so the choice is stable."""
        self._what_moved_due = False
        card = self.what_moved
        if self.shared.prefs[sc.WHAT_MOVED_PREF] or not self.isVisible():
            return
        top = self.notes.contentsMargins().top()
        room = self.stack.height() + top + (0 if card.isHidden() else card.height())
        compact = room - self._what_moved_full_height() - top < PAGE_MIN_HEIGHT
        form = self.what_moved_form = "compact" if compact else "full"
        if not compact and self.what_moved_opened:     # a lower window starts closed
            self.what_moved_opened = False
            self.what_moved_short.setText(what_moved_line(False))
            self._name_what_moved_short()
        opened = compact and self.what_moved_opened
        card.layout().setContentsMargins(*WHAT_MOVED_MARGINS[form])
        self.what_moved_short.setVisible(compact)
        self.what_moved_text.setVisible(not compact)
        for b in self.what_moved_buttons:
            b.setVisible(not compact)
        self.what_moved_list.setVisible(opened)
        if opened:
            left, _top, right, _bottom = WHAT_MOVED_MARGINS[form]
            line_card = self._what_moved_height(self.what_moved_short)   # margins, border
            spare = room - top - line_card - card.layout().spacing() - PAGE_OPEN_MIN_HEIGHT
            whole_w = card.width() - left - right - 2 * card.frameWidth()
            text_h = self.what_moved_list_text.heightForWidth(
                max(1, whole_w - self.what_moved_list.verticalScrollBar().sizeHint().width()))
            self.what_moved_list.setFixedHeight(max(WHAT_MOVED_LIST_MIN, min(text_h, spare)))
        if card.isHidden():
            card.show()

    def close_what_moved(self, keep_classic: bool) -> None:
        self.shared.prefs[sc.WHAT_MOVED_PREF] = __version__
        self.what_moved.hide()
        if keep_classic:
            self.set_scheme(sc.CLASSIC)

    def _toast(self) -> QFrame:
        frame = QFrame(objectName="ShellToast")
        frame.setAccessibleName("Shortcut hint")
        row = QHBoxLayout(frame)
        row.setContentsMargins(12, 6, 12, 6)
        self.toast_text = QLabel()
        self.toast_text.setWordWrap(True)
        row.addWidget(self.toast_text, 1)
        self.toast_go = QPushButton()
        self.toast_go.clicked.connect(self._toast_go_clicked)
        self.toast_classic = QPushButton("Use classic shortcuts")
        self.toast_classic.clicked.connect(lambda: self.set_scheme(sc.CLASSIC))
        row.addWidget(self.toast_go)
        row.addWidget(self.toast_classic)
        self._toast_action = None
        self.toast_timer = QTimer(self)
        self.toast_timer.setSingleShot(True)
        self.toast_timer.timeout.connect(self.hide_toast)
        frame.hide()
        return frame

    def show_toast(self, text: str, go: tuple[str, object] | None = None,
                   offer_classic: bool = True) -> None:
        """A note that goes by itself after HINT_SECONDS (not modal)."""
        self.toast_text.setText(text)
        self._toast_action = go[1] if go else None
        self.toast_go.setText(go[0] if go else "")
        self.toast_go.setVisible(go is not None)
        self.toast_classic.setVisible(offer_classic)
        self.toast.show()
        self.toast_timer.start(sc.HINT_SECONDS * 1000)

    def hide_toast(self) -> None:
        self.toast_timer.stop()
        self.toast.hide()

    def _toast_go_clicked(self) -> None:
        action = self._toast_action
        self.hide_toast()
        if callable(action):
            action()

    def _start_shortcut_transition(self, retired: str) -> None:
        """The first use of the new window starts the 14 days of hints; the
        "What moved" card shows until it is closed; a scheme no longer
        offered is replaced once, with a notice."""
        prefs = self.shared.prefs
        if not prefs[sc.HINT_UNTIL_PREF]:
            prefs[sc.HINT_UNTIL_PREF] = time.time() + sc.HINT_DAYS * 86400
        self._fill_shortcut_texts()
        self.what_moved.setVisible(not prefs[sc.WHAT_MOVED_PREF])
        if retired:
            prefs[sc.SCHEME_PREF] = self.scheme
            self.set_status(retired)
            self.show_toast(retired, offer_classic=False)

    # -- navigation -----------------------------------------------------------------------
    def resolve_route(self, key: str) -> str | None:
        """A route of either tree, a destination or a page key -> the route
        shown ("dest/sub", maybe with "#tab"); "" when it is not shown (Lab
        without the developer tools); None when unknown."""
        dest = next((d for d in nav.NEW if d.key == key), None)
        if dest is not None:
            route = next((f"{d.key}/{s.key}" for d in (dest,) for s in d.subs if s.visible), "")
        else:
            route = nav.migrate_page_pref(key, dev_tools=True)
        if not route:
            return None
        return route if nav.shown(route, self.dev_tools) else ""

    def go(self, key: str, remember: bool = True) -> None:
        """Show a page: "item", a route of the new or the classic tree, a
        destination or a page key."""
        if key == "item":
            route = None
            page = self.pages["item"]
        else:
            route = self.resolve_route(key)
            if route is None:
                raise KeyError(key)
            if route == "":
                label = nav.NEW_ROUTES[nav.migrate_page_pref(key, True).partition("#")[0]].label
                self.set_status(LAB_HIDDEN.format(label=label))
                return
        current = self.stack.currentWidget()
        here = "item" if current is self.pages.get("item") else self.route
        if remember and here is not None and here != (route or "item"):
            self.history.append(here)
            self.history = self.history[-30:]
            self.forward_history.clear()
        if route is not None:
            page = self._show_route(route)
        else:
            self.route = None
            for w in (self.subnav_holder, self.hostbar_holder):
                w.hide()
            self._show_panels(None)
        self._show_page(page)
        self.nav.blockSignals(True)
        row = self.nav_row(route) if route else -1
        self.nav.setCurrentRow(row)
        if row < 0:
            self.nav.clearSelection()
        self.nav.blockSignals(False)
        if page.key in self.dirty:
            self.refresh_current()
        if page.key == "ingame":
            self.mark_ingame_seen()
        if route is not None and page.key == "methodology":
            self._scroll_methodology(route)
        self._close_overlay()
        self._update_arrows()

    def _host_index(self, sub: nav.Sub, base: str, anchor: str) -> tuple[int, str]:
        """(hosted page, inner tab to select) of a route and its anchor."""
        for i, h in enumerate(sub.hosts):
            if anchor and h.as_tab and nav.anchor(h.as_tab) == anchor:
                return i, ""
            for tab in h.tabs:
                if anchor and nav.anchor(tab) == anchor:
                    return i, tab
        index = self._route_host.get(base, 0)
        return (index if index < len(sub.hosts) else 0), ""

    def _show_route(self, route: str):
        base, _sep, anchor = route.partition("#")
        sub = nav.NEW_ROUTES[base]
        dest = base.partition("/")[0]
        index, tab = self._host_index(sub, base, anchor)
        self._route_host[base] = index
        hosted = sub.hosts[index]
        page = self.pages[hosted.page]
        name = host_label(sub, hosted)
        title = sub.label if name == sub.label else f"{sub.label} · {name}"
        self._show_inner_tabs(page, WHOLE_PAGE_TITLES.get(hosted.page, title), hosted.tabs)
        inner = getattr(page, "tabs", None)
        if tab and inner is not None and hasattr(inner, "count"):
            for i in range(inner.count()):
                if inner.tabText(i) == tab:
                    inner.setCurrentIndex(i)
        self.route = route
        self.current_sub = base
        self.last_sub[dest] = base
        self._fill_subnav(base)
        self._fill_hostbar(base, sub, index)
        self._show_panels(base)
        self.shared.prefs.values[host.PAGE_PREF] = route   # saved with the next preference
        return page

    def _show_panels(self, base: str | None) -> None:
        text = d04.new_band(base)
        if text:
            self.band.text.setText(text)
            self.band.setAccessibleDescription(text)
        self.band.setVisible(bool(text))
        for route, panel in self.panels.items():
            panel.setVisible(route == base)
        self.panel_area.setVisible(bool(text) or base in self.panels)

    def _scroll_methodology(self, route: str) -> None:
        anchors = {"help/workflow": WORKFLOW_SECTIONS[0][0]}
        target = anchors.get(route.partition("#")[0])
        if target:
            self.pages["methodology"].text.scrollToAnchor(target)

    def _panel_link(self, link: str) -> None:
        kind, _sep, value = link.partition(":")
        if kind == "go":
            self.go(value)
        elif kind == "anchor":
            self.pages["methodology"].text.scrollToAnchor(value)

    def show_market_setting(self) -> None:
        """The market chip: Settings with "Auction house shown now" found
        (only the view changes: "My auction house" is another setting)."""
        self.go("settings/preferences")
        settings = self.pages.get("settings")
        if settings is not None and hasattr(settings, "show_advanced"):
            settings.show_advanced("Auction house shown now")

    def _open_setup(self) -> None:
        settings = self.pages.get("settings")
        if settings is not None:
            settings.open_setup()

    def back(self) -> None:
        if self.history:
            here = self.route or "item"
            self.forward_history.append(here)
            self.go(self.history.pop(), remember=False)

    def forward(self) -> None:
        if self.forward_history:
            here = self.route or "item"
            self.history.append(here)
            self.go(self.forward_history.pop(), remember=False)

    def _update_arrows(self) -> None:
        self.back_button.setEnabled(bool(self.history))
        self.forward_button.setEnabled(bool(self.forward_history))

    def show_item(self, item_id: int, suffix: str | None = None, tab: str | None = None) -> None:
        super().show_item(item_id, suffix, tab)
        self._update_arrows()

    def show_shortcuts(self) -> None:
        self.go("help/shortcuts")

    # -- sidebar and sub pages ---------------------------------------------------------
    def _subnav(self) -> QTabBar:
        """The tabs of the sub pages: never elided nor scrolled (UX N-13); those
        that do not fit go to the "⋯" beside them (_fit_tabs)."""
        bar = fit.TabStrip(objectName="SubNav")
        bar.setExpanding(False)
        bar.setDrawBase(False)
        bar.setDocumentMode(True)
        bar.setFocusPolicy(Qt.NoFocus)
        bar.tabBarClicked.connect(self._subnav_clicked)
        return bar

    def _fit_tabs(self) -> None:
        for bar, more, holder in ((self.subnav, self.subnav_more, self.subnav_holder),
                                  (self.hostbar, self.hostbar_more, self.hostbar_holder)):
            margins = holder.layout().contentsMargins()
            fit.fit_tabs(bar, more, holder.width() - margins.left() - margins.right())

    def nav_row(self, key: str) -> int:
        dest = (key or "").partition("#")[0].partition("/")[0]
        for i in range(self.nav.count()):
            if self.nav.item(i).data(Qt.UserRole) == dest:
                return i
        return -1

    def _nav_clicked(self, dest: str | None) -> None:
        if dest is None:
            return
        if self.route is None or self.route.partition("/")[0] != dest:
            self.go(self.last_sub.get(dest, dest))
        self._close_overlay()

    def _visible_subs(self, dest: str) -> list[nav.Sub]:
        d = next(d for d in nav.NEW if d.key == dest)
        return [s for s in d.subs if s.visible]

    def _fill_subnav(self, sid: str) -> None:
        dest = sid.partition("/")[0]
        subs = self._visible_subs(dest)
        bar = self.subnav
        fit.unfold_tabs(bar)
        bar.blockSignals(True)
        if self._subnav_dest != dest:
            while bar.count():
                bar.removeTab(0)
            for s in subs:
                i = bar.addTab(self._sub_text(f"{dest}/{s.key}", s.label))
                bar.setTabData(i, f"{dest}/{s.key}")
            self._subnav_dest = dest
        bar.setCurrentIndex(next((i for i in range(bar.count()) if bar.tabData(i) == sid), 0))
        bar.blockSignals(False)
        self.subnav_holder.setVisible(len(subs) > 1)
        self._fit_tabs()

    def _subnav_clicked(self, index: int) -> None:
        sid = self.subnav.tabData(index)
        if sid and sid != self.current_sub:
            self.go(sid)

    def _fill_hostbar(self, base: str, sub: nav.Sub, index: int) -> None:
        bar = self.hostbar
        fit.unfold_tabs(bar)
        bar.blockSignals(True)
        while bar.count():
            bar.removeTab(0)
        if len(sub.hosts) > 1:
            for h in sub.hosts:
                i = bar.addTab(nav.tab_text(host_label(sub, h)))
                anchor = host_anchor(h)
                bar.setTabData(i, f"{base}#{anchor}" if anchor else base)
            bar.setCurrentIndex(index)
        bar.blockSignals(False)
        self.hostbar_holder.setVisible(len(sub.hosts) > 1)
        self._fit_tabs()

    def _hostbar_clicked(self, index: int) -> None:
        route = self.hostbar.tabData(index)
        if route and index != self._route_host.get(self.current_sub or "", -1):
            if "#" not in route:
                self._route_host[route] = index
            self.go(route)

    def _fill_sidebar_texts(self) -> None:
        rail = self._side_mode == "rail"
        badges = getattr(self, "_badges", {})
        for i in range(self.nav.count()):
            item = self.nav.item(i)
            key = item.data(Qt.UserRole)
            if key is None:
                item.setHidden(rail)
                continue
            dest = next(d for d in nav.NEW if d.key == key)
            counts = [n for sid, n in badges.items() if n and sid.startswith(key + "/")]
            if rail:
                text = dest.icon + ("\u2022" if counts else "")
            else:
                text = f"{dest.icon}   {dest.label}"
                if key == "data" and counts:
                    text += f"  ({counts[0]} new)"
                elif counts:
                    text += f"  ({sum(counts)})"
            item.setText(text)
            item.setTextAlignment(Qt.AlignCenter if rail else Qt.AlignLeft | Qt.AlignVCenter)
            item.setHidden(dest.dev_only and not self.dev_tools)

    def _update_badges(self) -> None:
        """The counts beside the destinations and sub pages (as the classic
        window's, on the routes of the new tree)."""
        self._badges = {
            "sell/auctions": getattr(self, "my_attention", 0),
            "buy/flips": getattr(self, "_flips", 0),
            "market/watchlist": len(self.shared.alerts),
            "data/ingame": getattr(self, "_ingame_new", 0),
        }
        if not hasattr(self, "nav"):
            return
        self._fill_sidebar_texts()
        for i in range(self.subnav.count()):
            sid = self.subnav.tabData(i)
            sub = nav.NEW_ROUTES.get(sid)
            if sub is None:
                continue
            count = self._badges.get(sid, 0)
            if sid == "data/ingame" and count:
                self.subnav.setTabText(i, nav.tab_text(f"{sub.label}  ({count} new)"))
            else:
                self.subnav.setTabText(i, self._sub_text(sid, sub.label))
        self._fit_tabs()
        self.market_chip.setText(self.shared.ctx.name)
        self._update_signals()

    def _update_signals(self) -> None:
        """The top bar: age of the newest data, time of the newest in-game copy."""
        from .. import alerts, fmt
        from .theme import colors

        data_time = self._data_time
        if data_time:
            minutes = max(0, int((time.time() - data_time) / 60))
            age = f"{minutes} min" if minutes < 120 else f"{minutes // 60} h"
            stale = alerts.is_stale(data_time)
            self.signal_data.setText(f"\u25cf Data {age}")
            self.signal_data.setStyleSheet(f"color: {colors()['red' if stale else 'green']};")
        else:
            self.signal_data.setText("\u25cb No data yet")
            self.signal_data.setStyleSheet("")
        copied = (self._ingame_status or {}).get("last_copy_at")
        self.signal_ingame.setText(f"In-game scan {fmt.time_text(copied)[-5:]}" if copied
                                   else "In-game: no scan")
        if hasattr(self, "signal_sync"):
            self.signal_sync.refresh()   # the time limit of /reload pending
        self._fit_top_bar()              # the texts' widths changed

    # -- N-12: the sync stage ---------------------------------------------------------
    def _sync_changed(self) -> None:
        """The model moved (or was replaced): the top bar and Data › Status."""
        tracker = self.sync_tracker
        if tracker.simulation and not simulation_available(self.shared.prefs):
            tracker.stop_simulation(emit=False)    # the developer tools were turned off
        model = tracker.model
        tracker.apply_mode(self.signal_sync)
        if self.signal_sync.model is not model:
            self.signal_sync.set_model(model)
        else:
            self.signal_sync.refresh()
        self._fit_top_bar()              # the chip's text changed width
        page = self.pages.get("status")
        if page is not None:
            page.show_sync()
        today = self.pages.get("today")
        if today is not None:
            today.show_sync()

    def _poll_sync(self, full: bool = False) -> None:
        tracker = getattr(self, "sync_tracker", None)
        if tracker is None or not hasattr(self, "signal_sync"):
            return     # still being built
        self._sync_polled = time.monotonic()
        self._sync_soon = False
        tracker.poll_async(full=full)      # read in a thread: never blocks the window

    def refresh_status(self) -> None:
        super().refresh_status()
        self._poll_sync(full=True)   # an in-game import may hold a new addon load record

    def update_light(self) -> None:
        super().update_light()
        from .. import syncstatus
        if time.monotonic() - getattr(self, "_sync_polled", 0.0) >= syncstatus.POLL_SECONDS:
            self._poll_sync()

    def set_status(self, text: str) -> None:
        super().set_status(text)
        # a line of the list synchronisation (written, failed...): read the stage
        # soon, at most once per SYNC_STATUS_GAP_S (maintenance jobs send bursts)
        if getattr(self, "_sync_soon", True):
            return     # one is due already (or the window is still being built)
        self._sync_soon = True
        since = time.monotonic() - self._sync_polled
        QTimer.singleShot(int(max(0.0, SYNC_STATUS_GAP_S - since) * 1000), self,
                          self._poll_sync)   # dropped if the window is gone

    # -- developer tools ---------------------------------------------------------------
    def set_dev_tools(self, on: bool) -> None:
        """Show developer tools: the Lab destination (a preference of this window)."""
        on = bool(on)
        for w in (self.dev_check, self.dev_action):
            if w.isChecked() != on:
                w.blockSignals(True)
                w.setChecked(on)
                w.blockSignals(False)
        if on == self.dev_tools:
            return
        self.dev_tools = on
        self.shared.prefs[host.DEV_TOOLS_PREF] = on
        self._fill_sidebar_texts()
        self._fit_sidebar_height()
        self._sync_changed()     # Data › Status: the simulated scenarios (preview only)
        if not on and self.route is not None and not nav.shown(self.route, False):
            self.history = [r for r in self.history if r == "item" or nav.shown(r, False)]
            self.forward_history = [r for r in self.forward_history
                                    if r == "item" or nav.shown(r, False)]
            self.last_sub.pop("lab", None)
            self.go("today/today", remember=False)

    # -- the sidebar's width (plan 25 §1.2) ---------------------------------------------
    def toggle_sidebar(self) -> None:
        if self._side_mode == "overlay" or self.width() < OVERLAY_BELOW:
            if self._overlay_open:
                self._close_overlay()
            else:
                self._open_overlay()
            return
        self._side_choice = "rail" if self._side_mode == "expanded" else "expanded"
        self._update_side_mode()

    def side_mode_for(self, width: int) -> str:
        if width < OVERLAY_BELOW:
            return "overlay"
        if self._side_choice is not None:
            return self._side_choice
        return "rail" if width < RAIL_BELOW else "expanded"

    def _update_side_mode(self) -> None:
        mode = self.side_mode_for(self.width())
        layout = self.body.layout()
        if mode == "overlay":
            if layout.indexOf(self.sidebar) >= 0:
                layout.removeWidget(self.sidebar)
            self._side_mode = mode
            # the rows' texts first: the rail hides the "APP" header, so the
            # height of the destinations is measured with the rows of this mode
            self._fill_sidebar_texts()
            self._set_sidebar_width(expanded=True)
            if not self._overlay_open:
                self.sidebar.hide()
            return
        self._overlay_open = False
        if layout.indexOf(self.sidebar) < 0:
            layout.insertWidget(0, self.sidebar)
        self._side_mode = mode
        self._fill_sidebar_texts()
        self._set_sidebar_width(expanded=mode == "expanded")
        self.sidebar.show()

    def _set_sidebar_width(self, expanded: bool) -> None:
        self.sidebar.setFixedWidth(SIDEBAR_WIDTH if expanded else RAIL_WIDTH)
        self._side_expanded = expanded
        self._fit_sidebar_height()

    def nav_height(self, compact: bool = False) -> int:
        """The height the destinations take in the sidebar, every row shown."""
        pad = ROW_PAD_COMPACT if compact else ROW_PAD
        line = self.nav.fontMetrics().height()
        rows = sum(line + 2 * pad + (0 if compact else 2) for i in range(self.nav.count())
                   if not self.nav.item(i).isHidden())
        return rows + 2 * self.nav.frameWidth() + 4

    def _fit_sidebar_height(self) -> None:
        """UX N-13: every destination stays visible. In a window too low for
        the destinations, the sync tiles give way first (their state is in the
        top bar's signals and in Data › Status; Ctrl+D downloads), then the
        app's title, then the rows get lower."""
        expanded = self._side_expanded
        if not self.body.isVisible():   # not laid out yet: decided when shown (resize)
            self.tiles.setVisible(expanded)
            self.app_title.setVisible(expanded)
            return
        side = self.sidebar.layout()
        margins, gap = side.contentsMargins(), max(0, side.spacing())
        height = self.body.height() - margins.top() - margins.bottom()
        # each part above or below the list also takes the layout's spacing
        title = self.app_title.sizeHint().height() + gap if expanded else 0
        tiles = self.tiles.sizeHint().height() + max(16, gap) if expanded else 0
        nav = self.nav_height()
        self.tiles.setVisible(expanded and title + nav + tiles <= height)
        self.app_title.setVisible(expanded and title + nav <= height)
        compact = nav > height - (title if self.app_title.isVisibleTo(self.sidebar) else 0)
        if self._nav_style != (expanded, compact):
            self._nav_style = (expanded, compact)
            sheet = ((COMPACT_LIST if expanded else COMPACT_RAIL) if compact
                     else ("" if expanded else RAIL_LIST))
            self.nav.setStyleSheet(qss(sheet) if sheet else "")

    def _open_overlay(self) -> None:
        self._overlay_open = True
        self.sidebar.setParent(self.body)
        self.sidebar.setGeometry(0, 0, SIDEBAR_WIDTH, self.body.height())
        self.sidebar.raise_()
        self.sidebar.show()

    def _close_overlay(self) -> None:
        if self._overlay_open and self._side_mode == "overlay":
            self._overlay_open = False
            self.sidebar.hide()

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt name
        super().resizeEvent(event)
        if hasattr(self, "body"):
            self._update_side_mode()
            self._fit_tabs()
            self._fit_top_bar()

    def _fit_top_bar(self) -> None:
        """The signals and the switch's text give way in a narrow window (N-13),
        and further while the top bar does not fit, so the sync chip (N-12) keeps
        its whole text (plan 25 §3.4: the same text as Data › Status): the in-game
        signal goes, then the switch's text is shortened, then the data age goes
        (both are in Data › Status, one click on the chip), then the search box
        narrows (down to SEARCH_MIN_NARROW; its placeholder is elided), and last
        the market chip moves into the More ☰ menu (the first entry, which opens
        the same setting). The switch itself stays: the classic interface is one
        click away (plan §0). The state is computed first and only what differs
        is changed (no show / hide / text events on every refresh of the
        signals); if the bar still does not fit, it is logged."""
        if not hasattr(self, "signal_sync") or not self.isVisible():
            return     # still being built, or not shown (its resizeEvent comes at show)
        layout = self.top_bar.layout()
        gap = max(0, layout.spacing())
        switch, chip = self.shell_switch, self.market_chip
        long_text, short_text = host.SWITCH_TEXT[host.CLASSIC], "Classic layout"

        def text_w(text: str) -> int:
            return switch.fontMetrics().size(Qt.TextShowMnemonic, text).width()

        def part(w: QWidget) -> int:          # what a widget takes in the bar, shown
            return max(w.minimumSizeHint().width(), w.minimumWidth()) + gap

        optional = (self.signal_ingame, self.signal_data, chip)
        # the bar's minimum with everything shown, from its minimum now
        need = (layout.minimumSize().width()
                + sum(part(w) for w in optional if w.isHidden())
                + text_w(long_text) - text_w(switch.text())
                + SEARCH_MIN - self.search.minimumWidth())
        over = need - self.width()
        narrow = self.width() < OVERLAY_BELOW
        ingame = data = market = True
        text, search = long_text, SEARCH_MIN
        if narrow or over > 0:
            ingame = False
            over -= part(self.signal_ingame)
        if narrow or over > 0:
            text = short_text
            over -= text_w(long_text) - text_w(short_text)
        if over > 0:
            data = False
            over -= part(self.signal_data)
        if over > 0:
            cut = min(over, SEARCH_MIN - SEARCH_MIN_NARROW)
            search -= cut
            over -= cut
        if over > 0:
            market = False
            over -= part(chip)
        changed = False
        for w, shown in ((self.signal_ingame, ingame), (self.signal_data, data),
                         (chip, market)):
            if w.isHidden() == shown:
                w.setVisible(shown)
                changed = True
        if switch.text() != text:
            switch.setText(text)
            changed = True
        if self.search.minimumWidth() != search:
            self.search.setMinimumWidth(search)
            changed = True
        if self.market_action.isVisible() == market:
            self.market_action.setVisible(not market)
        if not market:
            self.market_action.setText(f"Auction house shown: {chip.text()}")
        if changed:
            layout.invalidate()
        over = layout.minimumSize().width() - self.width()
        if over > 0 and over != self.top_bar_over:
            log.warning("The top bar needs %d px more than the window (%d px): the sync"
                        " chip may be cut", over, self.width())
        self.top_bar_over = over

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 - Qt name
        if obj is getattr(self, "body", None) and event.type() == QEvent.Resize:
            if self._overlay_open:
                self.sidebar.setGeometry(0, 0, SIDEBAR_WIDTH, self.body.height())
            self._fit_sidebar_height()
        elif event.type() == QEvent.Resize and obj in (getattr(self, "subnav_holder", None),
                                                       getattr(self, "hostbar_holder", None)):
            self._fit_tabs()
        elif obj is getattr(self, "stack", None) and event.type() == QEvent.Resize:
            self._fit_what_moved_soon()  # the window, or the band above the page, changed
        return super().eventFilter(obj, event)

    # -- the window's size (UX N-13, plan 25 §3.2) ----------------------------------------
    def inner_area(self) -> tuple[QRect, tuple[int, int]]:
        """(The available space of the window's screen, the window frame): what
        dialogs must fit in. The frame is measured when the system draws one."""
        if self.area_override is not None:
            return self.area_override
        screen = self.screen() or QApplication.primaryScreen()
        frame = fit.FRAME
        fg, g = self.frameGeometry(), self.geometry()
        if fg.width() > g.width() and fg.height() > g.height():
            frame = (fg.width() - g.width(), fg.height() - g.height())
        return screen.availableGeometry(), frame

    def place_window(self, saved: bool) -> None:
        """The first window takes 90 % of the available space; a saved geometry
        (restored by MainWindow) is moved and shrunk inside it when it does not fit."""
        if self.isMaximized() or self.isFullScreen():
            return
        area, frame = self.inner_area()
        self.setGeometry(fit.place(area, self.geometry() if saved else None, frame))


    # -- B1 ----------------------------------------------------------------------------
    def auto_buy_list_notice(self) -> bool:
        """The B1 notice, as in the classic window (never from a window that
        failed to start and was replaced)."""
        if self.shared.window is not self:
            return False
        return super().auto_buy_list_notice()

