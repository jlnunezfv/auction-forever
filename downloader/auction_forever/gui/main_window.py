"""The window: sidebar of pages on the left with the Download API and Import
in-game buttons pinned at its bottom, context bar on top (auction house,
search), the page in the middle, status bar below."""

from __future__ import annotations

import time

from PySide6.QtCore import QByteArray, QStringListModel, Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QComboBox, QProgressBar, QCompleter, QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMainWindow, QMessageBox,
                               QStackedWidget, QVBoxLayout, QWidget)

from .. import __version__, fmt, markets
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
from .page_myauctions import MyAuctionsPage
from .page_lists import OpportunitiesPage, WatchlistPage
from .page_market import MarketPage
from .page_methodology import MethodologyPage
from .page_portfolio import PortfolioPage
from .page_settings import SHORTCUTS, SettingsPage
from .page_tools import ToolsPage
from .syncbuttons import SyncButton

# The sidebar: sections of pages, what you do most first. Ctrl+1 ... Ctrl+9
# and Ctrl+0 open the first ten pages.
SECTIONS = (
    ("Sell", (("home", "⌂   Today"), ("myauctions", "♦   My auctions"),
              ("portfolio", "$   Portfolio"), ("gold", "◎   Gold"))),
    ("Buy and market", (("opportunities", "★   Opportunities"), ("watchlist", "◉   Watchlist"),
                        ("crafting", "⚗   Crafting"), ("market", "▦   Market"))),
    ("Data", (("auctions", "☰   Auction browser"), ("ingame", "⌖   In-game scans"),
              ("downloads", "⇩   Download status"))),
    ("Check the app", (("checks", "✓   Checks of the method"),)),
    ("App", (("tools", "⚒   Maintenance"), ("settings", "⚙   Settings"), ("log", "≡   Log"),
             ("methodology", "∑   Formulas & methodology"))),
)
SIDEBAR = tuple(page for _section, pages in SECTIONS for page in pages)
SIDEBAR_TEXT = dict(SIDEBAR)


class MainWindow(QMainWindow):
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

        central = QWidget()
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._sidebar())
        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(0)
        right.addWidget(self._context_bar())
        self.stack = QStackedWidget()
        right.addWidget(self.stack, 1)
        root.addLayout(right, 1)
        self.setCentralWidget(central)

        for cls in (HomePage, MarketPage, OpportunitiesPage, WatchlistPage, CraftingPage,
                    MyAuctionsPage,
                    PortfolioPage, GoldPage,
                    AuctionsPage,
                    InGamePage, DownloadsPage, ChecksPage, ToolsPage, SettingsPage, LogPage, MethodologyPage,
                    ItemPage):
            page = cls(shared)
            self.pages[cls.key] = page
            self.stack.addWidget(page)
        self.dirty = set(self.pages)

        self._status_bar()
        self._shortcuts()
        shared.context_changed.connect(self._context_changed)
        shared.data_changed.connect(self.data_changed)
        shared.status.connect(self.set_status)
        shared.heartbeat.timeout.connect(self._download_heartbeat)
        shared.alerts_changed.connect(self._update_badges)
        geometry = shared.prefs["window"]
        if geometry:
            self.restoreGeometry(QByteArray.fromBase64(geometry.encode()))
        start = shared.prefs["page"]
        self.go(start if start in self.pages and start != "item" else "home")
        self.tick = QTimer(self, interval=30_000)
        self.tick.timeout.connect(self.refresh_status)
        self.tick.start()
        from .. import freshness
        self.light_timer = QTimer(self, interval=int(freshness.LIGHT_REFRESH_SECONDS * 1000))
        self.light_timer.timeout.connect(self.update_light)
        self.light_timer.start()
        shared.tasks_changed.connect(self.update_light)
        self.update_light()

    # -- building -----------------------------------------------------------
    def _sidebar(self) -> QWidget:
        side = QFrame(objectName="Sidebar")
        side.setFixedWidth(210)
        layout = QVBoxLayout(side)
        layout.setContentsMargins(0, 0, 0, 8)
        layout.addWidget(QLabel("Auction Forever", objectName="AppTitle"))
        self.nav = QListWidget()
        number = 0
        for section, pages in SECTIONS:
            head = QListWidgetItem(section.upper())
            head.setFlags(Qt.NoItemFlags)  # a title: not clickable (styled in theme.py)
            self.nav.addItem(head)
            for key, text in pages:
                number += 1
                item = QListWidgetItem(text)
                item.setData(Qt.UserRole, key)
                if number <= 10:
                    item.setToolTip(f"Ctrl+{number % 10}")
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
        layout.addWidget(self.side_foot)
        # Always visible at the bottom: get new data and see when it last came in.
        self.sync_download = SyncButton("Download API", [
            ("Download now", self._download_clicked),
            ("Open Download status", lambda: self.go("downloads"))])
        self.sync_download.clicked.connect(self._download_clicked)
        self.sync_addon = SyncButton("Import in-game", [
            ("Check the addon files now", self._addon_clicked),
            ("Open In-game scans", lambda: self.go("ingame")),
            ("Open the addon files folder", lambda: self.shared.action("ingame_folder")),
            ("Choose the folders in Settings", lambda: self.go("settings"))])
        self.sync_addon.clicked.connect(self._addon_clicked)
        tiles = QVBoxLayout()
        tiles.setContentsMargins(8, 0, 8, 0)
        tiles.setSpacing(6)
        tiles.addWidget(self.sync_download)
        tiles.addWidget(self.sync_addon)
        layout.addLayout(tiles)
        return side

    def nav_row(self, key: str) -> int:
        """The sidebar row of a page (-1: not in the sidebar, the item sheet)."""
        for i in range(self.nav.count()):
            if self.nav.item(i).data(Qt.UserRole) == key:
                return i
        return -1

    def _context_bar(self) -> QWidget:
        bar = QFrame(objectName="ContextBar")
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(16, 8, 16, 8)
        self.market = QComboBox()
        self.market.setToolTip("The auction house the pages show: every auction house of a"
                               " server type and faction added up (all PvE Horde realms...)")
        self.market.setMinimumWidth(190)
        self.market.currentIndexChanged.connect(self._market_picked)
        layout.addWidget(self.market)
        layout.addSpacing(12)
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
        layout.addSpacing(12)
        self.names = QComboBox()
        self.names.addItem("Blizzard names", "blizzard")
        self.names.addItem("Wowhead names", "wowhead")
        self.names.setToolTip("Which item names the lists show")
        self.names.setCurrentIndex(max(0, self.names.findData(self.shared.prefs["names"])))
        self.names.currentIndexChanged.connect(
            lambda: self.shared.set_names(self.names.currentData()))
        layout.addWidget(self.names)
        self._fill_context()
        return bar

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
        for i, (page, _t) in enumerate(SIDEBAR[:10], 1):
            key(f"Ctrl+{i % 10}", lambda p=page: self.go(p))  # the 10th is Ctrl+0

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
    def _nav_clicked(self, key: str | None) -> None:
        if key is None:
            return  # a section title
        if self.stack.currentWidget() is not self.pages.get(key):
            self.go(key)

    def go(self, key: str) -> None:
        page = self.pages[key]
        current = self.stack.currentWidget()
        if current is not None and current is not page:
            self.history.append(current.key)
            self.history = self.history[-30:]
        self._show_page(page)
        if key != "item":
            self.shared.prefs.values["page"] = key  # saved with the next preference
        self.nav.blockSignals(True)
        row = self.nav_row(key)
        self.nav.setCurrentRow(row)
        if row < 0:
            self.nav.clearSelection()
        self.nav.blockSignals(False)
        if key in self.dirty:
            self.refresh_current()
        if key == "ingame":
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
        while self.history:
            key = self.history.pop()
            if key in self.pages:
                self._show_page(self.pages[key])
                self.nav.blockSignals(True)
                self.nav.setCurrentRow(self.nav_row(key))
                self.nav.blockSignals(False)
                if key in self.dirty:
                    self.refresh_current()
                return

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
        alerts = len(self.shared.alerts)
        item = self.nav.item(self.nav_row("watchlist"))
        item.setText(SIDEBAR_TEXT["watchlist"] + (f"  ({alerts})" if alerts else ""))
        new = getattr(self, "_ingame_new", 0)
        item = self.nav.item(self.nav_row("ingame"))
        item.setText(SIDEBAR_TEXT["ingame"] + (f"  ({new} new)" if new else ""))
        flips = getattr(self, "_flips", 0)
        item = self.nav.item(self.nav_row("opportunities"))
        item.setText(SIDEBAR_TEXT["opportunities"] + (f"  ({flips})" if flips else ""))
        attention = getattr(self, "my_attention", 0)
        item = self.nav.item(self.nav_row("myauctions"))
        item.setText(SIDEBAR_TEXT["myauctions"] + (f"  ({attention})" if attention else ""))
        self.side_foot.setText(f"Showing: {self.shared.context_text()}")

    # -- window -------------------------------------------------------------
    def closeEvent(self, event):
        self.shared.prefs["window"] = bytes(self.saveGeometry().toBase64()).decode()
        hide = self.shared.actions.get("hide_on_close")
        if hide is not None and hide():
            event.ignore()
            self.hide()
        else:
            event.accept()
