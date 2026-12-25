"""The window: sidebar of pages on the left with the Download API and Import
in-game buttons pinned at its bottom, context bar on top (auction house,
search), the page in the middle, status bar below."""

from __future__ import annotations

import time

from PySide6.QtCore import QByteArray, QStringListModel, Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QComboBox, QProgressBar, QCompleter, QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QPushButton,
                               QTabBar, QStackedWidget, QVBoxLayout, QWidget)

from .. import __version__, fmt, markets
from . import d04, nav
from .core import Shared
from .page_auctions import AuctionsPage
from .page_checks import ChecksPage
from .page_crafting import CraftingPage
from .page_downloads import DownloadsPage
from .page_gold import GoldPage
from .page_home import HomePage
from .page_ingame import InGamePage
from .page_item import ItemPage
from .page_log import LogPage
from .page_validation import ValidationPage
from .page_synchealth import SyncHealthPage
from .page_myauctions import MyAuctionsPage
from .page_lists import OpportunitiesPage, WatchlistPage
from .page_market import MarketPage
from .page_methodology import MethodologyPage
from .page_portfolio import PortfolioPage
from .page_sellqueue import SellQueuePage
from .page_shuffle import ShufflePage
from .page_settings import SHORTCUTS, SettingsPage
from .page_tools import ToolsPage
from .syncbuttons import SyncButton

# The sidebar (2.0): five destinations for the daily work, then three for
# looking after the app. Each destination has sub pages, shown as tabs above
# the page: (sub key, label, page key, inner tabs of that page shown there).
# A page split between destinations (Portfolio, Opportunities) shows only its
# own inner tabs in each. Ctrl+1 ... Ctrl+8 open the destinations. The tree
# comes from the single table of routes (nav.py, the classic tree).
DESTINATIONS, FOOTER = nav.classic_tuples()
ALL_DESTINATIONS = DESTINATIONS + FOOTER
DEST_TEXT = {d: text for d, text, _subs in ALL_DESTINATIONS}
# Every sub page: "dest/sub" -> (dest, sub, label, page key, inner tabs)
SUBS = {f"{d}/{k}": (d, k, label, page, tabs)
        for d, _t, subs in ALL_DESTINATIONS for k, label, page, tabs in subs}
# Every page of the sidebar once: (page key, label of its first sub page)
SIDEBAR = tuple({page: label for _d, _k, label, page, _t in reversed(list(SUBS.values()))}
                .items())[::-1]
PAGE_KEYS = tuple(dict.fromkeys(v[3] for v in SUBS.values()))


def resolve(key: str) -> str | None:
    """"dest/sub", a destination or a page key -> the sub page id, or None."""
    if key in SUBS:
        return key
    for d, _t, subs in ALL_DESTINATIONS:
        if key == d:
            return f"{d}/{subs[0][0]}"
    return next((sid for sid, v in SUBS.items() if v[3] == key), None)


class MainWindow(QMainWindow):
    SHELL = "classic"   # host.CLASSIC: which interface this window is (UX N-10)

    def __init__(self, shared: Shared):
        super().__init__()
        self.shared = shared
        shared.window = self
        self.setWindowTitle(f"Auction Forever {__version__}")
        self.resize(1400, 860)
        self.pages: dict = {}
        self.dirty: set[str] = set()
        self.history: list[str] = []
        self._search_hits: dict[str, int] = {}
        self._data_time: float | None = None  # newest scan (the light's tooltip)
        self._last_run_at: float | None = None  # end of the last download (sync button)
        self._ingame_status: dict = {}
        self._download_asked = 0.0  # Download API clicked: "starting" until it runs
        self.my_attention = 0       # auctions that need attention (set by My auctions)
        self._badges: dict[str, int] = {}
        self._subnav_dest = None
        self.current_sub = None
        self.last_sub: dict[str, str] = {}
        self.setCentralWidget(self._build_central())

        for cls in self._page_classes():
            page = cls(shared)
            self.pages[cls.key] = page
            self.stack.addWidget(page)
        self.dirty = set(self.pages)
        self._apply_d04()

        self._status_bar()
        self._shortcuts()
        shared.context_changed.connect(self._context_changed)
        shared.region_changed.connect(self._region_changed)
        shared.data_changed.connect(self.data_changed)
        shared.status.connect(self.set_status)
        shared.heartbeat.timeout.connect(self._download_heartbeat)
        shared.alerts_changed.connect(self._update_badges)
        geometry = shared.prefs["window"]
        if geometry:
            self.restoreGeometry(QByteArray.fromBase64(geometry.encode()))
        self.go(self._start_page())
        self.tick = QTimer(self, interval=30_000)
        self.tick.timeout.connect(self.refresh_status)
        self.tick.start()
        from .. import freshness
        self.light_timer = QTimer(self, interval=int(freshness.LIGHT_REFRESH_SECONDS * 1000))
        self.light_timer.timeout.connect(self.update_light)
        self.light_timer.start()
        shared.tasks_changed.connect(self.update_light)
        self.update_light()
        # The addons' versions: when the app starts, then every few hours (Settings).
        from .. import addonupdate
        self.addon_timer = QTimer(self, interval=self._addon_check_ms())
        self.addon_timer.timeout.connect(self.check_addon_versions)
        self.addon_timer.start()
        shared.actions["addon_versions"] = self.refresh_addon_versions
        shared.actions["addon_check"] = self.check_addon_versions
        self.refresh_addon_versions()
        QTimer.singleShot(int(addonupdate.START_DELAY_SECONDS * 1000), self.check_addon_versions)
        # First start (no Battle.net API keys yet): First-time setup. Then
        # PR B1: the automatic buy list is turned off once, with a notice.
        QTimer.singleShot(0, self._startup_checks)

    def _page_classes(self) -> tuple:
        """The pages of the window (ShellWindow adds the pages only it shows)."""
        return (HomePage, MarketPage, OpportunitiesPage, WatchlistPage, CraftingPage, ShufflePage,
                MyAuctionsPage, SellQueuePage,
                PortfolioPage, GoldPage,
                AuctionsPage,
                InGamePage, DownloadsPage, ChecksPage, ToolsPage, SettingsPage, LogPage,
                MethodologyPage,
                ValidationPage, SyncHealthPage,
                ItemPage)

    def _build_central(self) -> QWidget:
        """The sidebar, the context bar, the sub pages and the page area (the
        new interface builds its own: shell.py)."""
        central = QWidget()
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._sidebar())
        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(0)
        right.addWidget(self._context_bar())
        self.subnav_holder = QFrame(objectName="SubNavBar")
        sub_layout = QHBoxLayout(self.subnav_holder)
        sub_layout.setContentsMargins(16, 4, 16, 0)
        self.subnav = self._subnav()
        sub_layout.addWidget(self.subnav)
        sub_layout.addStretch(1)
        right.addWidget(self.subnav_holder)
        # PO decision D-04: the band of the screens whose costs are provisional.
        self.band_holder = QWidget()
        band_layout = QVBoxLayout(self.band_holder)
        band_layout.setContentsMargins(16, 8, 16, 0)
        self.band = d04.make_band()
        band_layout.addWidget(self.band)
        self.band_holder.hide()
        right.addWidget(self.band_holder)
        self.stack = QStackedWidget()
        right.addWidget(self.stack, 1)
        root.addLayout(right, 1)
        return central

    def _apply_d04(self) -> None:
        """PO decision D-04, in both windows (d04.py): no card of net realised
        profit or of capital at cost until the accounting fix (ECO-01); the
        cash flow says what it is."""
        d04.apply(self.pages)

    def _show_band(self, text: str) -> None:
        """The D-04 band with `text`, or hidden when it is ""."""
        if text:
            self.band.text.setText(text)
            self.band.setAccessibleDescription(text)
        self.band.setVisible(bool(text))
        self.band_holder.setVisible(bool(text))

    def _start_page(self) -> str:
        """The page shown first: the one of the last session (not the item sheet)."""
        prefs = self.shared.prefs
        start = resolve(prefs["page"] or "") if prefs["page"] != "item" else None
        return start or "today"

    def _startup_checks(self) -> None:
        """First-time setup (first start) and the B1 notice, once the window
        runs. Nothing for a window that failed to start and was replaced
        (UX N-10: the new interface falls back to this window)."""
        if self.shared.window is not self:
            return
        try:
            self.pages["settings"].first_run_check()
        finally:   # as when these were two timers: the notice runs even if setup failed
            self.auto_buy_list_notice()

    def auto_buy_list_notice(self) -> bool:
        """PR B1 (report 45 decisions 2 and 13), once per installation: the
        automatic buy list goes off (a value stored before is dropped: it
        cannot be told from the old default) and an existing installation
        is told what changed, why and how to turn it on again. Returns
        whether the notice was shown."""
        import dataclasses

        from .. import buylist
        prefs = self.shared.prefs
        if prefs[buylist.PREF_KEY]:
            return False
        get = self.shared.actions.get("config")
        cfg = get() if get else None
        if cfg is None:
            return False
        analysis, changed = buylist.migrate(dict(cfg.analysis or {}), False)
        if changed:
            save = self.shared.actions.get("save_config")
            if save is None or save(dataclasses.replace(cfg, analysis=analysis)):
                return False   # not saved: try again at the next start
        existing = not self.pages["settings"].needs_setup()
        prefs[buylist.PREF_KEY] = True
        if existing:   # not blocking: the window keeps loading behind it
            box = QMessageBox(QMessageBox.Information, buylist.NOTICE_TITLE,
                              buylist.NOTICE_TEXT, QMessageBox.Ok, self)
            box.setAttribute(Qt.WA_DeleteOnClose)
            box.open()
            self.b1_notice = box
        return existing

    # -- building -----------------------------------------------------------
    def _sidebar(self) -> QWidget:
        side = QFrame(objectName="Sidebar")
        side.setFixedWidth(210)
        layout = QVBoxLayout(side)
        layout.setContentsMargins(0, 0, 0, 8)
        layout.addWidget(QLabel("Auction Forever", objectName="AppTitle"))
        self.nav = QListWidget()
        for n, (dest, text, _subs) in enumerate(ALL_DESTINATIONS):
            if n == len(DESTINATIONS):   # the app's own pages under a quiet title
                head = QListWidgetItem("APP")
                head.setFlags(Qt.NoItemFlags)  # a title: not clickable (styled in theme.py)
                self.nav.addItem(head)
            item = QListWidgetItem(text)
            item.setData(Qt.UserRole, dest)
            item.setToolTip(f"Ctrl+{n + 1}")
            self.nav.addItem(item)
        # Clicks only: following the current row would also react when the list
        # gets the focus with no current row (on the item sheet) and Qt makes
        # its first row (Home) current by itself.
        self.nav.setFocusPolicy(Qt.NoFocus)
        self.nav.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)  # long names are elided
        self.nav.itemClicked.connect(lambda item: self._nav_clicked(item.data(Qt.UserRole)))
        layout.addWidget(self.nav, 1)
        self.side_foot = QLabel("", objectName="SidebarFoot")
        self.side_foot.setWordWrap(True)
        self.side_foot.setToolTip("The auction house the pages show. Change it in"
                                  " Settings > Window.")
        layout.addWidget(self.side_foot)
        # Always visible at the bottom: the addons' versions (a button only when an
        # update is waiting), then get new data and see when it last came in.
        from .. import addonupdate

        self._addon_states = {a: addonupdate.AddonState(a) for a in addonupdate.ADDONS}
        self.addon_buttons: dict[str, SyncButton] = {}
        for addon in addonupdate.ADDONS:
            button = SyncButton(addonupdate.TITLES[addon], [
                ("Check for new versions now", lambda: self.check_addon_versions(True)),
                ("Open Settings (WoW addon)", lambda: self.go("settings"))])
            button.clicked.connect(lambda a=addon: self._addon_version_clicked(a))
            self.addon_buttons[addon] = button
        self.sync_download = SyncButton("Download API", [
            ("Download now", self._download_clicked),
            ("Open Downloads (Data && health)", lambda: self.go("downloads"))])
        self.sync_download.clicked.connect(self._download_clicked)
        self.sync_addon = SyncButton("Import in-game", [
            ("Check the addon files now", self._addon_clicked),
            ("Open In-game scans (Data && health)", lambda: self.go("ingame")),
            ("Open the addon files folder", lambda: self.shared.action("ingame_folder")),
            ("Choose the folders in Settings", lambda: self.go("settings"))])
        self.sync_addon.clicked.connect(self._addon_clicked)
        tiles = QVBoxLayout()
        tiles.setContentsMargins(8, 0, 8, 0)
        tiles.setSpacing(6)
        for button in self.addon_buttons.values():
            tiles.addWidget(button)
        tiles.addWidget(self.sync_download)
        tiles.addWidget(self.sync_addon)
        layout.addLayout(tiles)
        return side

    def nav_row(self, key: str) -> int:
        """The sidebar row of a destination, sub page or page (-1: not in the
        sidebar, the item sheet)."""
        sid = resolve(key)
        dest = SUBS[sid][0] if sid else None
        for i in range(self.nav.count()):
            if dest is not None and self.nav.item(i).data(Qt.UserRole) == dest:
                return i
        return -1

    def _subnav(self) -> QTabBar:
        """The sub pages of the destination shown, as tabs above the page."""
        bar = QTabBar(objectName="SubNav")
        bar.setExpanding(False)
        bar.setDrawBase(False)
        bar.setDocumentMode(True)
        bar.setFocusPolicy(Qt.NoFocus)
        bar.tabBarClicked.connect(self._subnav_clicked)
        return bar

    def _fill_subnav(self, sid: str) -> None:
        dest = SUBS[sid][0]
        subs = next(s for d, _t, s in ALL_DESTINATIONS if d == dest)
        bar = self.subnav
        bar.blockSignals(True)
        if self._subnav_dest != dest:
            while bar.count():
                bar.removeTab(0)
            for key, label, _page, _tabs in subs:
                i = bar.addTab(self._sub_text(f"{dest}/{key}", label))
                bar.setTabData(i, f"{dest}/{key}")
            self._subnav_dest = dest
        bar.setCurrentIndex(next(i for i in range(bar.count()) if bar.tabData(i) == sid))
        bar.blockSignals(False)
        self.subnav_holder.setVisible(len(subs) > 1)

    def _sub_text(self, sid: str, label: str) -> str:
        count = self._badges.get(sid, 0)
        return nav.tab_text(f"{label}  ({count})" if count else label)

    def _subnav_clicked(self, index: int) -> None:
        sid = self.subnav.tabData(index)
        if sid and sid != self.current_sub:
            self.go(sid)

    @staticmethod
    def _show_inner_tabs(page, label: str, tabs: tuple) -> None:
        """A page split between destinations shows only the inner tabs of the
        sub page, under the sub page's name."""
        page.title_label.setText(label)
        inner = getattr(page, "tabs", None)
        if inner is None or not hasattr(inner, "setTabVisible"):
            return
        wanted = [i for i in range(inner.count()) if not tabs or inner.tabText(i) in tabs]
        for i in range(inner.count()):
            inner.setTabVisible(i, i in wanted)
        if wanted and inner.currentIndex() not in wanted:
            inner.setCurrentIndex(wanted[0])
        inner.tabBar().setVisible(len(wanted) > 1)

    def _context_bar(self) -> QWidget:
        bar = QFrame(objectName="ContextBar")
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(16, 8, 16, 8)
        # The auction house shown is chosen in Settings > Window (your own
        # house is found by itself) and named at the foot of the sidebar; the
        # top bar keeps only the search.
        self.market = QComboBox()
        self.market.setToolTip("The auction house the pages show (yours by default)")
        self.market.setMinimumWidth(190)
        self.market.currentIndexChanged.connect(self._market_picked)
        self.search = QLineEdit(placeholderText="Search an item by name or ID   (Ctrl+F)")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(320)
        self.completer = QCompleter(self)
        self.completer.setCompletionMode(QCompleter.UnfilteredPopupCompletion)
        self.completer.setModel(QStringListModel(self))
        self.completer.setMaxVisibleItems(15)
        self.search.setCompleter(self.completer)
        self.completer.activated.connect(self._search_picked)
        self.search.textEdited.connect(self._search_typed)
        self.search.returnPressed.connect(self._search_enter)
        layout.addWidget(self.search, 1)
        self._fill_context()
        return bar

    def _switch_button(self, target: str) -> QPushButton:
        """"Try the new layout" / "Back to the classic layout" (UX N-10): in the
        classic window it is in Settings › Window (row "Interface") and the
        tray menu, in the new one in its top bar."""
        from . import host
        button = QPushButton(host.SWITCH_TEXT[target], objectName="ShellSwitch")
        button.setToolTip(host.switch_tip(target))
        button.setCursor(Qt.PointingHandCursor)
        button.clicked.connect(lambda: self.switch_layout(target))
        self.shell_switch = button
        return button

    def unsaved_settings(self) -> bool:
        """Settings has edits not saved yet (Save settings): a restart loses them."""
        guard = getattr(self.pages.get("settings"), "draft_guard", None)
        return bool(guard is not None and guard.drafts)

    def switch_layout(self, target: str, ask: bool = True) -> bool:
        """Open the other interface: asks (and warns when Settings has edits
        not saved: the restart loses them), then the app's switch
        (host.switch_shell: the normal quit check, the choice saved, a
        restart). False when nothing happened."""
        from . import host
        switch = self.shared.actions.get("switch_shell")
        if switch is None:
            self.set_status("The layout can only be switched in the running app.")
            return False
        if ask and self.unsaved_settings():
            if QMessageBox.warning(
                    self, host.SWITCH_TEXT[target], host.UNSAVED_SETTINGS_TEXT,
                    QMessageBox.Yes | QMessageBox.Cancel,
                    QMessageBox.Cancel) != QMessageBox.Yes:
                return False
        elif ask and QMessageBox.question(
                self, host.SWITCH_TEXT[target], host.switch_tip(target) + "\n\nRestart now?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes) != QMessageBox.Yes:
            return False
        return bool(switch(target))

    def _status_bar(self) -> None:
        bar = self.statusBar()
        self.task_bar = QProgressBar()
        self.task_bar.setFixedWidth(160)
        self.task_bar.setTextVisible(False)
        self.task_bar.hide()
        self.task_text = QLabel("")
        self.task_text.setCursor(Qt.PointingHandCursor)
        self.task_text.mousePressEvent = lambda _e: self.go("log")
        self.task_text.hide()
        bar.addWidget(self.task_bar)
        bar.addWidget(self.task_text)
        self.status_text = QLabel("")
        bar.addWidget(self.status_text, 1)
        self.task_timer = QTimer(self, interval=500)
        self.task_timer.timeout.connect(self.show_tasks)
        self.task_timer.start()
        self.shared.tasks_changed.connect(self.show_tasks)
        self.data_label = QLabel("")
        self.api_label = QLabel("")
        self.wowhead_label = QLabel("")
        for w in (self.wowhead_label, self.data_label, self.api_label):
            bar.addPermanentWidget(w)
        self.refresh_status()

    def _shortcuts(self) -> None:
        def key(seq, fn):
            QShortcut(QKeySequence(seq), self, activated=fn)

        key("Ctrl+F", lambda: (self.search.setFocus(), self.search.selectAll()))
        key("F5", self.refresh_all)
        key("Ctrl+D", self._download_clicked)
        key("Ctrl+E", self.export_current)
        key("Alt+Left", self.back)
        key("Ctrl+L", lambda: self.shared.action("toggle_theme"))
        key("F1", self.show_shortcuts)
        key("Ctrl+Q", lambda: self.shared.action("quit"))
        for i, (dest, _t, _s) in enumerate(ALL_DESTINATIONS, 1):
            key(f"Ctrl+{i}", lambda d=dest: self.go(self.last_sub.get(d, d)))

    # -- context ------------------------------------------------------------
    def _fill_context(self) -> None:
        """The auction houses with data: Alliance, Horde and Neutral of each
        server type downloaded."""
        ctx = self.shared.ctx
        found = self.shared.data.markets()
        keys = [m["market"] for m in found]
        if ctx.market not in keys:
            keys.append(ctx.market)
        self.market.blockSignals(True)
        self.market.clear()
        for key in sorted(keys, key=markets.order):
            self.market.addItem(f"{markets.name(key)} auction house", key)
        self.market.setCurrentIndex(max(0, self.market.findData(ctx.market)))
        self.market.blockSignals(False)

    def _market_picked(self) -> None:
        self.shared.set_context(self.market.currentData())

    def _context_changed(self) -> None:
        self.dirty = set(self.pages)
        self.refresh_current()
        self.refresh_status()   # the badges count the new auction house

    def _region_changed(self) -> None:
        """Every page reads the new region's data (ECO-F4/F5/F9): the page
        shown now, the others when shown. Settings itself is not read again
        here: it is the page that changed the region, and its form already
        holds the new settings."""
        self.dirty = set(self.pages)
        self._fill_context()   # the auction houses with data in the new region
        page = self.current_page()
        if page is not None and page.key != "settings":
            self.refresh_current()
        self.refresh_status()

    # -- search -------------------------------------------------------------
    def _search_typed(self, text: str) -> None:
        hits = self.shared.data.search_items(text, 20) if len(text.strip()) >= 2 or \
            text.strip().isdigit() else []
        self._search_hits = {}
        lines = []
        for h in hits:
            name = self.shared.data.display_name(h)
            line = f"{name}   #{h['item_id']}"
            self._search_hits[line] = h["item_id"]
            lines.append(line)
        self.completer.model().setStringList(lines)
        if lines:
            self.completer.complete()

    def _search_picked(self, text: str) -> None:
        item_id = self._search_hits.get(text)
        if item_id is not None:
            QTimer.singleShot(0, self.search.clear)
            self.show_item(item_id)

    def _search_enter(self) -> None:
        text = self.search.text().strip()
        if text in self._search_hits:
            self._search_picked(text)
        elif text.isdigit():
            self.search.clear()
            self.show_item(int(text))
        elif self._search_hits:
            self._search_picked(next(iter(self._search_hits)))

    # -- pages --------------------------------------------------------------
    def _nav_clicked(self, dest: str | None) -> None:
        if dest is None:
            return  # a section title
        if self.current_sub is None or SUBS[self.current_sub][0] != dest \
                or self.current_page().key == "item":
            self.go(self.last_sub.get(dest, dest))

    def go(self, key: str, remember: bool = True) -> None:
        """Show a page: "item", a sub page "dest/sub", a destination or a page
        key (its first sub page)."""
        if key == "item":
            sid = None
            page = self.pages["item"]
        else:
            sid = resolve(key)
            if sid is None:
                raise KeyError(key)
            page = self.pages[SUBS[sid][3]]
        current = self.stack.currentWidget()
        here = "item" if current is self.pages.get("item") else self.current_sub
        if remember and here is not None and here != (sid or "item"):
            self.history.append(here)
            self.history = self.history[-30:]
        if sid is not None:
            dest, _sub, label, _page, tabs = SUBS[sid]
            self.current_sub = sid
            self.last_sub[dest] = sid
            self._show_inner_tabs(page, label, tabs)
            self._fill_subnav(sid)
            self.shared.prefs.values["page"] = sid  # saved with the next preference
        else:
            self.subnav_holder.hide()
        self._show_band(d04.classic_band(sid))
        self._show_page(page)
        self.nav.blockSignals(True)
        row = self.nav_row(sid) if sid else -1
        self.nav.setCurrentRow(row)
        if row < 0:
            self.nav.clearSelection()
        self.nav.blockSignals(False)
        if page.key in self.dirty:
            self.refresh_current()
        if page.key == "ingame":
            self.mark_ingame_seen()

    def mark_ingame_seen(self) -> None:
        """The scans are seen: no "new" badge until the next one."""
        latest = self.shared.data.ingame_latest_start()
        if latest and latest != self.shared.prefs["ingame_seen"]:
            self.shared.prefs["ingame_seen"] = latest
        self._ingame_new = 0
        self._update_badges()

    def _show_page(self, page) -> None:
        self.stack.setCurrentWidget(page)
        self.update_light()
        # Repaint the whole page area at once (see Page: no leftovers of the
        # page shown before).
        self.stack.update()
        page.update()

    def back(self) -> None:
        if self.history:
            self.go(self.history.pop(), remember=False)

    def show_item(self, item_id: int, suffix: str | None = None, tab: str | None = None) -> None:
        page = self.pages["item"]
        self.go("item")
        page.show_item(item_id, suffix, tab)
        self.dirty.discard("item")

    def current_page(self):
        return self.stack.currentWidget()

    def refresh_current(self) -> None:
        page = self.current_page()
        if page is None:
            return
        self.dirty.discard(page.key)
        try:
            page.refresh()
        except Exception as exc:  # a page must not take the window down
            import logging

            logging.getLogger(__name__).exception("Refreshing %s failed", page.key)
            self.set_status(f"Could not show {page.title}: {exc}")

    def data_changed(self) -> None:
        """New data: refresh the page shown now, the others when shown."""
        self.dirty = set(self.pages)
        self._fill_context()  # a new server type may have been downloaded
        self.refresh_current()
        self.refresh_status()

    def ingame_busy_changed(self) -> None:
        """Only the check button and the line of the in-game page (no tables)
        and the Import in-game button."""
        self.pages["ingame"].show_check_state()
        state = self.shared.actions.get("ingame_state", lambda: {})()
        if not state.get("busy"):
            self._ingame_status = self.shared.data.ingame_status()  # the new copy time
        self.update_sync()

    def refresh_ingame(self) -> None:
        """The in-game page shows the state of the file check (busy, next check)."""
        if self.current_page() is self.pages["ingame"]:
            self.refresh_current()
        else:
            self.dirty.add("ingame")

    def refresh_all(self) -> None:
        self.data_changed()

    def export_current(self) -> None:
        table = self.current_page().main_table()
        if table is not None:
            table.export_dialog()

    def show_shortcuts(self) -> None:
        QMessageBox.information(self, "Keyboard shortcuts",
                                "\n".join(f"{k}:  {t}" for k, t in SHORTCUTS))

    # -- status -------------------------------------------------------------
    TASK_DELAY = 0.7  # seconds: quick tasks never show up

    def _download_task(self):
        """The download running now, as (line, done, total), or None."""
        get = self.shared.actions.get("progress")
        state = get() if get else None
        if state is None:
            return None
        run = state[0]
        if not run.started or run.finished:
            return None
        from ..progress import FINAL

        seconds = int(time.time() - run.started)
        houses = run.houses
        done = sum(1 for h in houses if h.stage in FINAL)
        text = f"Downloading: {run.phase}"
        if houses:
            text += f" ({done:,} of {len(houses):,} houses)"
        return f"{text}  ·  {seconds // 60}:{seconds % 60:02d}", done, len(houses) or None

    def _download_heartbeat(self) -> None:
        """The download runs in another process: its line for the Log page."""
        download = self._download_task()
        if download is not None:
            self.shared.add_log(f"{time.strftime('%H:%M:%S')}  {download[0]}")

    def show_tasks(self) -> None:
        """The long tasks running now: a progress bar (moving when the steps
        cannot be counted), what is being done and for how long."""
        self.update_sync()
        now = time.monotonic()
        lines = [(t.line(now), t.done, t.total) for t in self.shared.tasks.values()
                 if now - t.started >= self.TASK_DELAY]
        download = self._download_task()
        if download is not None:
            lines.append(download)
        if not lines:
            if not self.task_bar.isHidden():
                self.task_bar.hide()
                self.task_text.hide()
            return
        line, done, total = lines[0]
        if total:
            self.task_bar.setRange(0, total)
            self.task_bar.setValue(min(done or 0, total))
        else:
            self.task_bar.setRange(0, 0)  # busy: the bar moves by itself
        text = line + (f"   (+{len(lines) - 1} more)" if len(lines) > 1 else "")
        self.task_text.setText(text)
        self.task_text.setToolTip("\n".join(x[0] for x in lines) + "\n\nClick to open the Log")
        self.task_bar.setToolTip(self.task_text.toolTip())
        self.task_bar.show()
        self.task_text.show()

    def light_for(self, page):
        """The data status light of a page (freshness.py)."""
        from .. import freshness

        get = self.shared.actions.get("work_state")
        jobs = get() if get else {}
        now = time.time()
        since = page.loading_since()
        loading = since is not None and now - since >= freshness.LIGHT_DELAY_SECONDS
        tasks = [(t.title, t.text) for t in self.shared.tasks.values()]
        return freshness.light(page.key, jobs, tasks, loading, self._data_time, now)

    def update_light(self) -> None:
        """Paint the light of the page shown (the others when they are shown)."""
        from .. import freshness

        page = self.current_page()
        if page is None:
            return
        try:
            result = self.light_for(page)
        except Exception as exc:  # the light must never break the window
            import logging

            logging.getLogger(__name__).exception("Data status light failed")
            result = freshness.Light("muted", f"The data status is unknown: {exc}")
        page.set_light(result.color, result.tooltip)
        every = int(freshness.LIGHT_REFRESH_SECONDS * 1000)
        timer = getattr(self, "light_timer", None)
        if timer is not None and timer.interval() != every:
            timer.setInterval(every)

    def set_status(self, text: str) -> None:
        self.status_text.setText(text)
        self.status_text.setToolTip(text)

    def refresh_status(self) -> None:
        data = self.shared.data
        data_time = data.latest_totals()[0]
        self._data_time = data_time
        usage = data.api_usage()
        self._last_run_at = usage.last_run_at
        text = f"Data: {fmt.time_text(data_time)}" if data_time else "No data yet"
        from .. import alerts
        from .theme import colors
        stale = alerts.is_stale(data_time)
        if stale:
            text = "⚠ Old data  ·  " + text
        self.data_label.setText(text)
        self.data_label.setStyleSheet(f"color: {colors()['red']};" if stale else "")
        self.data_label.setToolTip(
            f"The newest data is older than {alerts.STALE_MINUTES} minutes: prices and chances"
            " may be out of date (Settings, Advice)." if stale else "")
        self.api_label.setText(f"API: {usage.last_hour:,} requests in the last hour")
        self._ingame_status = data.ingame_status()
        self._ingame_new = data.ingame_new_scans(self.shared.prefs["ingame_seen"])
        self._flips = data.flip_count(self.shared.ctx.scope)
        crawler = self.shared.crawler
        running = crawler is not None and crawler.running
        self.wowhead_label.setVisible(running)
        if running:
            self.wowhead_label.setText(f"Wowhead names: {crawler.found:,} found")
        self._update_badges()
        self.update_sync()
        self.refresh_addon_versions()

    # -- sync buttons (syncstate.py) ----------------------------------------
    def _addon_configured(self) -> bool:
        get = self.shared.actions.get("config")
        cfg = get() if get else None
        return bool(cfg is not None and (getattr(cfg, "wow_addons_path", "")
                                         or getattr(cfg, "wow_savedvariables_path", "")))

    def _download_running(self):
        """(what it does, done, total) of the download running now, or None."""
        get = self.shared.actions.get("progress")
        state = get() if get else None
        run = state[0] if state else None
        if run is not None and run.started and not run.finished:
            from ..progress import FINAL

            seconds = int(time.time() - run.started)
            houses = run.houses
            done = sum(1 for h in houses if h.stage in FINAL)
            text = run.phase
            if houses:
                text += f" · {done}/{len(houses)}"
            return f"{text} · {seconds // 60}:{seconds % 60:02d}", done, len(houses) or None
        if self._download_asked and time.time() - self._download_asked < 15:
            if run is None or not run.started or run.started < self._download_asked - 1:
                return "starting...", None, None  # clicked: the download starts in a moment
        self._download_asked = 0.0
        return None

    def update_sync(self) -> None:
        """Paint the Download API and Import in-game buttons (no database read:
        the times come from refresh_status / ingame_busy_changed)."""
        from .. import background, syncstate

        if not hasattr(self, "sync_download"):
            return
        try:
            interval = self.shared.actions.get("interval", lambda: 15)()
            error = self.shared.actions.get("download_error", lambda: "")()
            self.sync_download.show_tile(syncstate.download_tile(
                self._last_run_at, interval, self._download_running(), error))
            state = self.shared.actions.get("ingame_state", lambda: {})()
            task = next((t for t in self.shared.tasks.values() if t.title == "In-game scans"),
                        None)
            progress = (task.done, task.total) if task is not None else (None, None)
            status = self._ingame_status or {}
            self.sync_addon.show_tile(syncstate.addon_tile(
                status.get("last_copy_at"), status.get("last_check_at"),
                self._addon_configured(), background.ADDON_CHECK_MINUTES, state, progress))
        except Exception:  # the buttons must never break the window
            import logging

            logging.getLogger(__name__).exception("Sync buttons failed")

    # -- addon version buttons (addonupdate.py) ---------------------------------
    @staticmethod
    def _addon_check_ms() -> int:
        from .. import addonupdate

        return max(60_000, int(addonupdate.CHECK_HOURS * 3600 * 1000))

    def _addons_path(self) -> str:
        get = self.shared.actions.get("config")
        cfg = get() if get else None
        return (getattr(cfg, "wow_addons_path", "") or "").strip() if cfg is not None else ""

    def _github_token(self) -> str:
        from .. import addon_install

        get = self.shared.actions.get("base")
        base = get() if get else None
        return addon_install.load_token(base) if base else ""

    def refresh_addon_versions(self) -> None:
        """Re-read the installed versions (no network: the AddOns folder only),
        e.g. after an install from Settings."""
        from .. import addonupdate
        import dataclasses

        path = self._addons_path()
        for addon, state in self._addon_states.items():
            self._addon_states[addon] = dataclasses.replace(
                state, installed=addonupdate.installed_version(path, addon))
        self.update_addon_buttons()

    def update_addon_buttons(self) -> None:
        from .. import addonupdate

        if not hasattr(self, "addon_buttons"):
            return
        try:
            path = self._addons_path()
            has_token = bool(self._github_token())
            for addon, button in self.addon_buttons.items():
                button.show_tile(addonupdate.tile(self._addon_states[addon], path, has_token))
        except Exception:  # the buttons must never break the window
            import logging

            logging.getLogger(__name__).exception("Addon buttons failed")
        timer = getattr(self, "addon_timer", None)
        if timer is not None and timer.interval() != self._addon_check_ms():
            timer.setInterval(self._addon_check_ms())

    def check_addon_versions(self, manual: bool = False) -> None:
        """Ask GitHub for the newest version of both addons, in a thread."""
        from .. import addonupdate
        import dataclasses

        path = self._addons_path()
        token = self._github_token()
        if not path or not token:
            self.refresh_addon_versions()
            if manual:
                self.set_status("Choose the AddOns folder and type the GitHub token in"
                                " Settings first.")
            return
        for addon, state in list(self._addon_states.items()):
            if state.busy:
                continue
            self._addon_states[addon] = dataclasses.replace(state, busy="checking")

            def work(state=self._addon_states[addon]):
                return addonupdate.check(state, path, token)

            def done(new, addon=addon):
                if self._addon_states[addon].busy == "checking":
                    self._addon_states[addon] = new
                    self.update_addon_buttons()

            def failed(message, addon=addon):
                self._addon_states[addon] = dataclasses.replace(
                    self._addon_states[addon], busy="", error=message)
                self.update_addon_buttons()

            self.shared.background(work, done, f"Checking {addon} version", failed)
        self.update_addon_buttons()

    def _addon_version_clicked(self, addon: str) -> None:
        from .. import addonupdate
        import dataclasses

        button = self.addon_buttons[addon]
        tile = button.tile
        if tile is None or not tile.clickable:
            return
        if tile.action == addonupdate.SETTINGS:
            self.go("settings")
            return
        if tile.action != addonupdate.INSTALL:
            return
        path, token = self._addons_path(), self._github_token()
        get = self.shared.actions.get("config")
        cfg = get() if get else None
        with_bridge = bool(getattr(cfg, "broker_tsm_bridge", True))
        backup = self.shared.data.db_path.parent / "addon-backup"
        state = dataclasses.replace(self._addon_states[addon], busy="installing")
        self._addon_states[addon] = state
        self.update_addon_buttons()

        def done(result):
            new, line = result
            self._addon_states[addon] = new
            self.update_addon_buttons()
            self.set_status(line)
            self.shared.add_log(f"{time.strftime('%H:%M:%S')}  {line}")

        def failed(message):
            self._addon_states[addon] = dataclasses.replace(state, busy="", error=message)
            self.update_addon_buttons()

        self.shared.run_task(
            f"Updating {addonupdate.TITLES[addon]}",
            lambda report: addonupdate.install(state, path, token, backup, with_bridge, report),
            done, failed, text="asking GitHub")

    def _download_clicked(self) -> None:
        tile = self.sync_download.tile
        if tile is not None and tile.busy:
            self.go("downloads")  # running: show its progress instead
            return
        self._download_asked = time.time()
        self.shared.action("download")
        self.update_sync()

    def _addon_clicked(self) -> None:
        tile = self.sync_addon.tile
        if tile is not None and not tile.configured:
            self.go("settings")
        elif tile is not None and tile.busy:
            self.go("ingame")
        else:
            self.shared.action("ingame_check", True)
            self.update_sync()

    def _update_badges(self) -> None:
        """Counts beside the destinations and their sub pages: auctions that
        need attention, flips that pass, price alerts, new in-game scans."""
        self._badges = {
            "sell/auctions": getattr(self, "my_attention", 0),
            "buy/flips": getattr(self, "_flips", 0),
            "buy/watchlist": len(self.shared.alerts),
            "data/ingame": getattr(self, "_ingame_new", 0),
        }
        for i in range(self.nav.count()):
            item = self.nav.item(i)
            dest = item.data(Qt.UserRole)
            if dest is None:
                continue
            counts = [(sid, n) for sid, n in self._badges.items() if n and sid.startswith(dest + "/")]
            text = DEST_TEXT[dest]
            if dest == "data" and counts:
                text += f"  ({counts[0][1]} new)"
            elif counts:
                text += f"  ({sum(n for _s, n in counts)})"
            item.setText(text)
        for i in range(self.subnav.count()):
            sid = self.subnav.tabData(i)
            if sid in SUBS:
                label = SUBS[sid][2]
                count = self._badges.get(sid, 0)
                if sid == "data/ingame" and count:
                    self.subnav.setTabText(i, f"{label}  ({count} new)")
                else:
                    self.subnav.setTabText(i, self._sub_text(sid, label))
        self.side_foot.setText(f"Showing: {self.shared.context_text()}")

    # -- window -------------------------------------------------------------
    def closeEvent(self, event):
        self.shared.prefs["window"] = bytes(self.saveGeometry().toBase64()).decode()
        hide = self.shared.actions.get("hide_on_close")
        if hide is not None and hide():
            event.ignore()
            self.hide()
        elif not self.shared.quit_check(self):   # report 45 C1: pending changes
            event.ignore()
        else:
            event.accept()
