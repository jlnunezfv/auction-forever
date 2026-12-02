"""Maintenance (database and Wowhead names) and Settings (inside the app)."""

from __future__ import annotations

import dataclasses
import time
from pathlib import Path

from PySide6.QtCore import QDate, QItemSelection, QItemSelectionModel, Qt, QTimer
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDateEdit, QDoubleSpinBox, QFileDialog,
                               QFormLayout, QGroupBox, QHBoxLayout, QLineEdit, QListWidget,
                               QListWidgetItem, QMessageBox, QPushButton, QScrollArea, QSpinBox,
                               QTabWidget, QVBoxLayout, QWidget)

from .. import addon_install, broker_export, datamove, fmt, ingame, markets, tuning, wowhead
from ..config import FACTIONS, HELP, NESTED_HELP, REGIONS, RULESET_TYPES, WOWHEAD_MIN_SECONDS
from .page import Page
from .settings_analysis import AnalysisTab
from .theme import THEMES
from .widgets import Col, DataTable, label

SHORTCUTS = (
    ("Ctrl+F", "Search an item"),
    ("Ctrl+1 ... Ctrl+0", "Go to the first ten pages of the sidebar"),
    ("Alt+Left", "Back (from an item sheet)"),
    ("F5", "Read the data again"),
    ("Ctrl+D", "Download now"),
    ("Ctrl+E", "Export the table of the page (Excel / CSV)"),
    ("Ctrl+L", "Switch light / dark theme"),
    ("F1", "This list"),
    ("Ctrl+Q", "Quit"),
)


def _group(title: str, text: str, *buttons) -> QGroupBox:
    box = QGroupBox(title)
    layout = QVBoxLayout(box)
    layout.addWidget(label(text, muted=True, wrap=True))
    row = QHBoxLayout()
    for b in buttons:
        row.addWidget(b)
    row.addStretch(1)
    layout.addLayout(row)
    return box


class ToolsPage(Page):
    key = "tools"
    title = "Maintenance"

    def __init__(self, shared, parent=None):
        super().__init__(shared, parent)
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)

        self.crawl_button = QPushButton("Get all Wowhead names: Start")
        self.crawl_button.clicked.connect(self.toggle_crawler)
        self.crawl_status = label(muted=True, wrap=True)
        box = _group("Wowhead item names",
                     "Asks Wowhead for the name of every item, one at a time (the pause between"
                     " two requests is set in Settings), items without a Blizzard name first."
                     " It pauses on errors and stops if Wowhead refuses.", self.crawl_button)
        box.layout().addWidget(self.crawl_status)
        layout.addWidget(box)

        unify = QPushButton("Unify auction houses...")
        unify.clicked.connect(lambda: shared.action("unify"))
        layout.addWidget(_group(
            "Unify auction houses",
            "Combines every stored download into auction houses: the realm houses of the same"
            " server type and faction added up per hour (PvE Horde, PvE Alliance...),"
            " checks every auction again for cancellations and recalculates the selling"
            " statistics. New downloads are combined automatically.", unify))

        events = QGroupBox("Events on the item charts")
        ev = QVBoxLayout(events)
        ev.addWidget(label("Patches, new content phases... are marked on the price chart of the"
                           " Item analysis (the weekly resets are marked by themselves), to"
                           " see what moved a price.", muted=True, wrap=True))
        row = QHBoxLayout()
        self.event_day = QDateEdit(QDate.currentDate(), calendarPopup=True)
        self.event_day.setDisplayFormat("yyyy-MM-dd")
        self.event_label = QLineEdit(placeholderText="What happened (e.g. Phase 2 opens)")
        add_event = QPushButton("Add")
        add_event.clicked.connect(self._add_event)
        remove_event = QPushButton("Remove selected")
        remove_event.clicked.connect(self._remove_event)
        for w in (self.event_day, self.event_label, add_event, remove_event):
            row.addWidget(w)
        ev.addLayout(row)
        self.events = QListWidget()
        self.events.setMaximumHeight(120)
        ev.addWidget(self.events)
        layout.addWidget(events)

        folder = QPushButton("Open data folder")
        folder.clicked.connect(lambda: shared.action("data_folder"))
        log = QPushButton("Open log")
        log.clicked.connect(lambda: shared.action("open_log"))
        layout.addWidget(_group("Files", "The data folder has history.db, the raw downloads"
                                " and the files for the addon.", folder, log))

        layout.addWidget(self._downloads_group())

        clear = QPushButton("Clear database...", objectName="Danger")
        clear.clicked.connect(self._confirm_clear)
        layout.addWidget(_group(
            "Clear database", "Deletes ALL price, auction and sales history. Item names, the"
            " watchlist and API request counts are kept. Cannot be undone.", clear))
        layout.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setWidget(body)
        self.add(scroll, 1)
        self.timer = QTimer(self, interval=1000)
        self.timer.timeout.connect(self._show_crawler)
        self.clear_button = clear
        shared.tasks_changed.connect(self._show_busy)

    # -- Wowhead names ------------------------------------------------------
    def toggle_crawler(self) -> None:
        shared = self.shared
        if shared.crawler is None:
            shared.crawler = wowhead.NameCrawler(shared.data.db_path,
                                                 interval=lambda: shared.wowhead_seconds)
        if shared.crawler.running:
            shared.crawler.stop()
            shared.data_changed.emit()  # show the names found
        else:
            shared.crawler.start()
            self.timer.start()
        self._show_crawler()

    def _show_crawler(self) -> None:
        crawler = self.shared.crawler
        running = crawler is not None and crawler.running
        self.crawl_button.setText(f"Get all Wowhead names: {'Stop' if running else 'Start'}")
        self.crawl_status.setText(crawler.status if crawler else "")
        if not running and self.timer.isActive():
            self.timer.stop()
            self.shared.data_changed.emit()

    # -- clear database -----------------------------------------------------
    def _confirm_clear(self) -> None:
        if QMessageBox.warning(
                self, "Clear database",
                "Delete ALL price, auction and sales history from the database?\n\n"
                "Item names, the watchlist and API request counts are kept.",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        if QMessageBox.warning(
                self, "Clear database: are you sure?",
                "This cannot be undone. The history will be lost for good.\n\nReally delete it?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        self.shared.action("clear_db")

    # -- database management --------------------------------------------------
    DOWNLOAD_COLS = [
        Col("taken_at", "Date and time", "time", "When Blizzard published the data (your time)",
            130),
        Col("region", "Region", tip="Battle.net region", hidden=True),
        Col("faction_text", "Auction house", tip="The auction house (server type and faction)"
            " this download is added to", width=170),
        Col("house", "Realm house", tip="The house of one group of connected realms that was"
            " downloaded (only shown here, to manage the data)", width=220),
        Col("auctions", "Auctions", "num", "Auctions in the download"),
        Col("items", "Items", "num", "Different items listed"),
        Col("new_auctions", "New", "num", "Auctions not seen in the download before"),
        Col("ended_auctions", "Gone", "num", "Auctions of the download before that are gone"),
        Col("total_value", "Value", "money", "Buyout value of everything listed"),
        Col("download_seconds", "Took", "dur", "How long downloading the house took"),
        Col("size_db", "Size in database", "mb",
            "Estimated space of its price rows in history.db"),
        Col("size_raw", "Raw file", "mb", "Size of its raw .json.gz file (empty when the file"
            " was already deleted, see 'Keep raw downloads' in Settings)"),
        Col("size", "Total size", "mb"),
    ]

    def _downloads_group(self) -> QGroupBox:
        box = QGroupBox("Database management")
        lay = QVBoxLayout(box)
        lay.addWidget(label(
            "Every download stored in the database: one row per realm house and scan (the app"
            " adds the realm houses of the same server type and faction up into one auction"
            " house; they are only shown separately here). Select"
            " one or several rows (Ctrl+click, Shift+click) and delete them. Deleting a"
            " download removes its prices from history.db and its raw .json.gz file; the"
            " auctions it saw stay (they were also in the scans before and after it).",
            muted=True, wrap=True))
        row = QHBoxLayout()
        self.dl_faction = QComboBox()
        self.dl_faction.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.dl_faction.currentIndexChanged.connect(self._show_downloads)
        self.dl_house = QComboBox()
        self.dl_house.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.dl_house.currentIndexChanged.connect(self._show_downloads)
        self.dl_days = QSpinBox(minimum=1, maximum=3650, value=30, suffix=" days")
        older = QPushButton("Select older than")
        older.clicked.connect(self._select_older)
        select_all = QPushButton("Select all shown")
        select_all.clicked.connect(lambda: self.downloads.view.selectAll())
        reload_ = QPushButton("Refresh")
        reload_.clicked.connect(self._load_downloads)
        self.dl_delete = QPushButton("Delete selected...", objectName="Danger")
        self.dl_delete.clicked.connect(self._confirm_delete_downloads)
        for w in (self.dl_faction, self.dl_house, select_all, older, self.dl_days, reload_):
            row.addWidget(w)
        row.addStretch(1)
        row.addWidget(self.dl_delete)
        lay.addLayout(row)
        self.downloads = DataTable("stored_downloads", self.DOWNLOAD_COLS, self.prefs,
                                   sort=("taken_at", True))
        self.downloads.view.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.downloads.view.selectionModel().selectionChanged.connect(self._show_selection)
        self.downloads.setMinimumHeight(320)
        lay.addWidget(self.downloads)
        self.dl_summary = label(muted=True, wrap=True)
        lay.addWidget(self.dl_summary)
        self._all_downloads: list[dict] = []
        self.clear_button = None
        return box

    def _load_downloads(self) -> None:
        self.load_async(None, lambda _p: self.data.downloads(), self._downloads_loaded,
                        "downloads", "downloads")

    def _downloads_loaded(self, rows: list[dict]) -> None:
        for r in rows:
            r["market"] = markets.key(r["server_type"], r["faction"] or "neutral")
            r["faction_text"] = markets.name(r["market"])
            r["size"] = (r["size_db"] or 0) + (r["size_raw"] or 0)
        self._all_downloads = rows
        keep_market = self.dl_faction.currentData()
        self.dl_faction.blockSignals(True)
        self.dl_faction.clear()
        self.dl_faction.addItem("All auction houses", "")
        for key in sorted({r["market"] for r in rows}, key=markets.order):
            self.dl_faction.addItem(f"{markets.name(key)} auction house", key)
        self.dl_faction.setCurrentIndex(max(0, self.dl_faction.findData(keep_market or "")))
        self.dl_faction.blockSignals(False)
        keep = self.dl_house.currentData()
        houses = sorted({(r["house"] or f"House {r['house_id']}", r["house_id"]) for r in rows})
        self.dl_house.blockSignals(True)
        self.dl_house.clear()
        self.dl_house.addItem("All realm houses", 0)
        for name, house_id in houses:
            self.dl_house.addItem(name, house_id)
        i = self.dl_house.findData(keep) if keep else 0
        self.dl_house.setCurrentIndex(max(i, 0))
        self.dl_house.blockSignals(False)
        self._show_downloads()

    def _shown_downloads(self) -> list[dict]:
        market = self.dl_faction.currentData()
        house = self.dl_house.currentData()
        return [r for r in self._all_downloads
                if (not market or r["market"] == market)
                and (not house or r["house_id"] == house)]

    def _show_downloads(self) -> None:
        self.downloads.set_rows(self._shown_downloads())
        self._show_selection()

    def selected_downloads(self) -> list[dict]:
        rows = self.downloads.model.rows
        picked = {i.row() for i in self.downloads.view.selectionModel().selectedRows()}
        return [rows[i] for i in sorted(picked) if i < len(rows)]

    def _select_older(self) -> None:
        cutoff = time.time() - self.dl_days.value() * 86400
        view = self.downloads.view
        view.clearSelection()
        model = self.downloads.model
        selection = view.selectionModel()
        picked = QItemSelection()
        for i, r in enumerate(model.rows):
            if r["taken_at"] < cutoff:
                picked.select(model.index(i, 0), model.index(i, len(model.cols) - 1))
        selection.select(picked, QItemSelectionModel.Select | QItemSelectionModel.Rows)

    @staticmethod
    def _size_text(n: int) -> str:
        return f"{n / 1_000_000:,.1f} MB"

    def _show_selection(self, *_args) -> None:
        shown = self.downloads.model.rows
        total = sum(r["size"] for r in self._all_downloads)
        text = (f"{len(self._all_downloads):,} download(s) stored, {self._size_text(total)}"
                f" ({self._size_text(sum(r['size_db'] for r in self._all_downloads))} in the"
                f" database, {self._size_text(sum(r['size_raw'] for r in self._all_downloads))}"
                f" raw files).")
        if len(shown) != len(self._all_downloads):
            text += f" Shown: {len(shown):,}."
        picked = self.selected_downloads()
        if picked:
            text += (f" Selected: {len(picked):,},"
                     f" {self._size_text(sum(r['size'] for r in picked))}.")
        self.dl_summary.setText(text)
        self._show_busy()

    def _database_busy(self) -> bool:
        return any(t.title.startswith(("Deleting", "Clearing", "Unify"))
                   for t in self.shared.tasks.values())

    def _show_busy(self) -> None:
        """While the database is being changed, its buttons wait (the status
        bar shows how far it got)."""
        busy = self._database_busy()
        self.dl_delete.setEnabled(not busy and bool(self.selected_downloads()))
        self.dl_delete.setText("Please wait..." if busy else "Delete selected...")
        if self.clear_button is not None:
            self.clear_button.setEnabled(not busy)

    def _confirm_delete_downloads(self) -> None:
        picked = self.selected_downloads()
        if not picked:
            return
        first = min(r["taken_at"] for r in picked)
        last = max(r["taken_at"] for r in picked)
        houses = len({(r["region"], r["house_id"]) for r in picked})
        span = fmt.time_text(first) if first == last else \
            f"{fmt.time_text(first)} to {fmt.time_text(last)}"
        if QMessageBox.warning(
                self, "Delete downloads",
                f"Delete {len(picked):,} download(s) of {houses:,} realm house(s)?\n\n"
                f"From {span}, {self._size_text(sum(r['size'] for r in picked))}.\n\n"
                "Their prices are removed from the history and their raw files are deleted.",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        if QMessageBox.warning(
                self, "Delete downloads: are you sure?",
                f"This cannot be undone. The {len(picked):,} download(s) will be lost for"
                " good.\n\nReally delete them?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        self.shared.action("delete_downloads", [r["id"] for r in picked])

    # -- events -------------------------------------------------------------
    def _show_events(self) -> None:
        self.events.clear()
        for e in self.data.events():
            item = QListWidgetItem(f"{e['day']}   {e['label']}")
            item.setData(Qt.UserRole, (e["day"], e["label"]))
            self.events.addItem(item)

    def _add_event(self) -> None:
        text = self.event_label.text().strip()
        if not text:
            return
        self.shared.store.add_event(self.event_day.date().toString("yyyy-MM-dd"), text)
        self.event_label.clear()
        self._show_events()

    def _remove_event(self) -> None:
        item = self.events.currentItem()
        if item is not None:
            self.shared.store.remove_event(*item.data(Qt.UserRole))
            self._show_events()

    def refresh(self) -> None:
        self._show_crawler()
        self._show_events()
        self._load_downloads()


class SettingsPage(Page):
    key = "settings"
    title = "Settings"
    subtitle = ("Saved in config.json next to the app. Hover a setting to see what it does."
                " Downloads use the new settings at once.")

    def __init__(self, shared, parent=None):
        super().__init__(shared, parent)
        save = QPushButton("Save settings", objectName="Primary")
        save.clicked.connect(self.save)
        revert = QPushButton("Undo changes")
        revert.clicked.connect(self.refresh)
        raw = QPushButton("Open config.json")
        raw.clicked.connect(lambda: shared.action("edit_config"))
        reload = QPushButton("Reload config.json")
        reload.setToolTip("Read config.json again after editing it by hand")
        reload.clicked.connect(lambda: (shared.action("reload"), self.refresh()))
        for b in (revert, raw, reload, save):
            self.head_right.addWidget(b)
        self.message = label(wrap=True)
        self.add(self.message)
        self.message.hide()

        # Tabs: the app's own settings, then one tab per group of analysis
        # settings (tuning.GROUPS).
        self.tabs = QTabWidget()
        pages = {}
        for key, title in (("general", "General"), ("files", "Files and addons"),
                           ("window", "Window")):
            page = QWidget()
            QVBoxLayout(page)
            pages[key] = page
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QScrollArea.NoFrame)
            scroll.setWidget(page)
            self.tabs.addTab(scroll, title)
        left = pages["general"].layout()
        files_tab = pages["files"].layout()
        right = pages["window"].layout()
        self.analysis_tabs: list[AnalysisTab] = []
        for key, title, text in tuning.GROUPS:
            tab = AnalysisTab(key, text)
            self.analysis_tabs.append(tab)
            self.tabs.addTab(tab, title)

        self.fields: dict[str, QWidget] = {}
        api = QGroupBox("Battle.net API")
        form = QFormLayout(api)
        self.fields["client_id"] = QLineEdit()
        secret = QLineEdit(echoMode=QLineEdit.Password)
        show = QCheckBox("show")
        show.toggled.connect(lambda on: secret.setEchoMode(
            QLineEdit.Normal if on else QLineEdit.Password))
        row = QHBoxLayout()
        row.addWidget(secret)
        row.addWidget(show)
        self.fields["client_secret"] = secret
        region = QComboBox()
        region.addItems(list(REGIONS))
        self.fields["region"] = region
        self.fields["locale"] = QLineEdit()
        form.addRow("Client ID", self.fields["client_id"])
        form.addRow("Client secret", row)
        form.addRow("Region", region)
        form.addRow("Language of item names", self.fields["locale"])
        form.addRow(label('Create a client at <a href="https://develop.battle.net/access/clients">'
                          "develop.battle.net</a> (free) and paste its ID and secret.",
                          muted=True, wrap=True))
        left.addWidget(api)

        dl = QGroupBox("Downloads")
        form = QFormLayout(dl)
        self.fields["interval_minutes"] = QSpinBox(minimum=1, maximum=1440, suffix=" min")
        self.fields["parallel_downloads"] = QSpinBox(minimum=0, maximum=100)
        self.fields["parallel_downloads"].setSpecialValueText("all at once")
        self.fields["keep_snapshots_days"] = QSpinBox(maximum=3650, suffix=" days")
        self.fields["keep_snapshots_days"].setSpecialValueText("keep all")
        self.fields["history_enabled"] = QCheckBox("Keep the price and sales history")
        self.fields["keep_auction_days"] = QSpinBox(maximum=3650, suffix=" days")
        self.fields["keep_auction_days"].setSpecialValueText("keep all")
        form.addRow("Download every", self.fields["interval_minutes"])
        form.addRow("Houses at the same time", self.fields["parallel_downloads"])
        form.addRow("Delete raw downloads after", self.fields["keep_snapshots_days"])
        form.addRow("", self.fields["history_enabled"])
        form.addRow("Delete single ended auctions after", self.fields["keep_auction_days"])
        left.addWidget(dl)

        files = QGroupBox("Files")
        form = QFormLayout(files)
        self.fields["data_dir"] = QLineEdit(readOnly=True)
        self.fields["data_dir"].setToolTip("Change it with Move data..., which copies the"
                                           " data there first")
        self.fields["addon_export_path"] = QLineEdit()
        browse = QPushButton("Browse...")
        browse.clicked.connect(self._browse_addon)
        row = QHBoxLayout()
        row.addWidget(self.fields["addon_export_path"])
        row.addWidget(browse)
        form.addRow("Data folder", self.fields["data_dir"])
        self.data_usage = label("", muted=True, wrap=True)
        form.addRow("", self.data_usage)
        self.move_button = QPushButton("Move data...")
        self.move_button.setToolTip("Copy all the data (database, raw downloads...) to another"
                                    " folder, check the copy and use it from then on")
        self.move_button.clicked.connect(self._move_data)
        self.old_data = label("", muted=True, wrap=True)
        self.delete_old_button = QPushButton("Delete old copy...")
        self.delete_old_button.clicked.connect(self._delete_old_data)
        moves = QHBoxLayout()
        moves.addWidget(self.move_button)
        moves.addWidget(self.delete_old_button)
        moves.addStretch(1)
        form.addRow("", moves)
        form.addRow("", self.old_data)
        self.fields["backup_dir"] = QLineEdit()
        self.fields["backup_dir"].setPlaceholderText("empty = the backups folder inside the"
                                                     " data folder")
        browse_backup = QPushButton("Browse...")
        browse_backup.clicked.connect(self._browse_backup)
        self.backup_button = QPushButton("Back up now")
        self.backup_button.setToolTip("A compact, checked copy of the database, made in the"
                                      " background (how often and how many: Background work"
                                      " tab)")
        self.backup_button.clicked.connect(lambda: self.shared.action("backup_now"))
        backup_row = QHBoxLayout()
        backup_row.addWidget(self.fields["backup_dir"])
        backup_row.addWidget(browse_backup)
        backup_row.addWidget(self.backup_button)
        form.addRow("Backup folder", backup_row)
        self.backup_status = label("", muted=True, wrap=True)
        form.addRow("", self.backup_status)
        form.addRow("Extra .lua file for the addon", row)
        files_tab.addWidget(files)
        shared.tasks_changed.connect(self._show_moving)
        files_tab.addWidget(self._addon_group())
        files_tab.addWidget(self._broker_group())
        files_tab.addStretch(1)

        what = QGroupBox("What to download")
        form = QFormLayout(what)
        self.checks: dict[tuple[str, str], QCheckBox] = {}
        for group, keys in (("rulesets", RULESET_TYPES), ("factions", FACTIONS)):
            for key in keys:
                box = QCheckBox(NESTED_HELP[group][key])
                self.checks[(group, key)] = box
                form.addRow(box)
        left.addWidget(what)

        wh = QGroupBox("Wowhead")
        form = QFormLayout(wh)
        self.fields["wowhead_seconds"] = QDoubleSpinBox(minimum=WOWHEAD_MIN_SECONDS,
                                                        maximum=3600, decimals=1, suffix=" s")
        form.addRow("Seconds between requests", self.fields["wowhead_seconds"])
        left.addWidget(wh)
        left.addStretch(1)

        look = QGroupBox("Window")
        form = QFormLayout(look)
        self.theme = QComboBox()
        for t in THEMES:
            self.theme.addItem({"system": "Same as Windows"}.get(t, t.capitalize()), t)
        self.theme.setCurrentIndex(max(0, self.theme.findData(self.prefs["theme"])))
        self.theme.currentIndexChanged.connect(
            lambda: shared.action("theme", self.theme.currentData()))
        form.addRow("Theme", self.theme)
        self.names = QComboBox()
        self.names.addItem("Blizzard", "blizzard")
        self.names.addItem("Wowhead (Blizzard where unknown)", "wowhead")
        self.names.setCurrentIndex(max(0, self.names.findData(self.prefs["names"])))
        self.names.currentIndexChanged.connect(
            lambda: shared.set_names(self.names.currentData()))
        form.addRow("Item names", self.names)
        self.home_market = QComboBox()
        self.home_market.setToolTip("The auction house the app opens on (yours). Every auction"
                                    " house is analysed anyway; the top bar switches between"
                                    " them.")
        self.home_market.activated.connect(self._home_market_picked)
        form.addRow("My auction house", self.home_market)
        keys = label("<br>".join(f"<b>{k}</b>: {t}" for k, t in SHORTCUTS), wrap=True)
        form.addRow("Shortcuts", keys)
        right.addWidget(look)
        right.addStretch(1)

        for key, widget in self.fields.items():
            if key in HELP:
                widget.setToolTip(HELP[key])
        self.add(self.tabs, 1)

    # -- WoW: Forever addon ----------------------------------------------------
    def _addon_group(self) -> QGroupBox:
        box = QGroupBox("WoW: Forever addon (Auction Forever Scanner)")
        form = QFormLayout(box)
        path = QLineEdit(placeholderText=r"...\World of Warcraft\_forever_\Interface\AddOns")
        self.fields["wow_addons_path"] = path
        browse = QPushButton("Browse...")
        browse.clicked.connect(self._browse_addons_dir)
        find = QPushButton("Find")
        find.setToolTip("Look for WoW: Forever in the usual folders")
        find.clicked.connect(self._find_addons_dir)
        row = QHBoxLayout()
        row.addWidget(path)
        row.addWidget(browse)
        row.addWidget(find)
        form.addRow("AddOns folder", row)
        saved = QLineEdit(placeholderText=r"empty = ...\_forever_\WTF\Account\<ACCOUNT>"
                          r"\SavedVariables (found from the AddOns folder)")
        saved.setToolTip("Folder where WoW saves the addon's scans"
                         " (AuctionForeverScanner.lua). Leave it empty to look in every account"
                         " of the WoW: Forever installation of the AddOns folder.")
        self.fields["wow_savedvariables_path"] = saved
        browse = QPushButton("Browse...")
        browse.clicked.connect(self._browse_saved_dir)
        find = QPushButton("Find")
        find.setToolTip("Look for the addon's file in the accounts of the AddOns folder's"
                        " installation")
        find.clicked.connect(self._find_saved_dir)
        row = QHBoxLayout()
        row.addWidget(saved)
        row.addWidget(browse)
        row.addWidget(find)
        form.addRow("SavedVariables folder", row)
        self.saved_status = label(muted=True, wrap=True)
        form.addRow(self.saved_status)
        saved.editingFinished.connect(self._saved_dir_chosen)
        self.token = QLineEdit(echoMode=QLineEdit.Password)
        self.token.setPlaceholderText("stored (type a new one to change it)" if
                                      self._stored_token() else "github_pat_...")
        self.token.setToolTip("Fine-grained GitHub token for the auction-forever repository with"
                              " Actions: Read-only (the same one the exe updater uses). Kept"
                              " encrypted for your Windows user in updater-token.dat.")
        show = QCheckBox("show")
        show.toggled.connect(lambda on: self.token.setEchoMode(
            QLineEdit.Normal if on else QLineEdit.Password))
        row = QHBoxLayout()
        row.addWidget(self.token)
        row.addWidget(show)
        form.addRow("GitHub token", row)
        self.addon_status = label(muted=True, wrap=True)
        form.addRow(self.addon_status)
        check = QPushButton("Check for a new version")
        check.clicked.connect(self.check_addon)
        self.install_button = QPushButton("Install / update addon", objectName="Primary")
        self.install_button.setToolTip("Downloads the newest addon built on GitHub and copies it"
                                       " into the AddOns folder")
        self.install_button.clicked.connect(self.install_addon)
        row = QHBoxLayout()
        row.addWidget(check)
        row.addWidget(self.install_button)
        row.addStretch(1)
        form.addRow(row)
        ingame = label("The scans the addon saves in the game (when you log out or type"
                       " /reload) are read every 5 minutes from the SavedVariables folder"
                       " (or, when it is empty, from every account of this installation)."
                       " See them in <a href='#ingame'>In-game scans</a>.", muted=True,
                       wrap=True)
        ingame.setOpenExternalLinks(False)
        ingame.linkActivated.connect(lambda _l: self.shared.go("ingame"))
        form.addRow(ingame)
        path.editingFinished.connect(self._show_installed)
        path.editingFinished.connect(lambda: self._show_broker())
        return box

    # -- Price Broker Forever ---------------------------------------------------
    def _broker_group(self) -> QGroupBox:
        box = QGroupBox("Price Broker Forever addon (selling tab in the auction house)")
        form = QFormLayout(box)
        enabled = QCheckBox("Send the prices to the addon after every download")
        self.fields["broker_enabled"] = enabled
        form.addRow("", enabled)
        path = QLineEdit(placeholderText=r"empty = <AddOns folder>\PriceBrokerForever_Data")
        self.fields["broker_data_path"] = path
        browse = QPushButton("Browse...")
        browse.clicked.connect(self._browse_broker_dir)
        row = QHBoxLayout()
        row.addWidget(path)
        row.addWidget(browse)
        form.addRow("Price data folder", row)
        self.broker_status = label(muted=True, wrap=True)
        form.addRow(self.broker_status)
        send = QPushButton("Send prices now")
        send.setToolTip("Writes the latest recommended prices for the addon now")
        send.clicked.connect(self.send_broker_prices)
        self.broker_install = QPushButton("Install / update Price Broker Forever")
        self.broker_install.setToolTip("Downloads the newest Price Broker Forever built on GitHub"
                                       " and copies it into the AddOns folder (uses the GitHub"
                                       " token above)")
        self.broker_install.clicked.connect(self.install_broker)
        self.broker_check = QPushButton("Check for a new version")
        self.broker_check.setToolTip("Shows the installed version of Price Broker Forever and"
                                     " the newest build on GitHub, without installing")
        self.broker_check.clicked.connect(self.check_broker)
        row = QHBoxLayout()
        row.addWidget(send)
        row.addWidget(self.broker_check)
        row.addWidget(self.broker_install)
        row.addStretch(1)
        form.addRow(row)
        form.addRow(label(
            "The addon adds a <b>Price Broker</b> tab to the auction house: your bags, the"
            " current auctions and these prices, filled in for you. WoW reads the prices only"
            " when you log in or type /reload. They are written as a small separate addon,"
            " PriceBrokerForever_Data, so the addon's own settings and post log (kept by WoW)"
            " are never touched.", muted=True, wrap=True))
        path.editingFinished.connect(self._show_broker)
        return box

    def _broker_folder(self) -> Path | None:
        return broker_export.data_folder(self.fields["broker_data_path"].text().strip(),
                                          self.fields["wow_addons_path"].text().strip())

    def _browse_broker_dir(self) -> None:
        start = self.fields["broker_data_path"].text() or self.fields["wow_addons_path"].text()
        path = QFileDialog.getExistingDirectory(
            self, "Folder for the prices (PriceBrokerForever_Data)", start)
        if path:
            if Path(path).name.lower() != broker_export.DATA_ADDON.lower():
                path = str(Path(path) / broker_export.DATA_ADDON)
            self.fields["broker_data_path"].setText(path)
            self._show_broker()

    def _show_broker(self) -> None:
        folder = self._broker_folder()
        problem = broker_export.check_folder(folder)
        addons = self.fields["wow_addons_path"].text().strip()
        version = (addon_install.toc_version(Path(addons) / broker_export.ADDON,
                                             broker_export.ADDON) if addons else None)
        installed = ("Price Broker Forever is not installed yet." if version is None else
                     f"Price Broker Forever installed: version {version or '(no number)'}.")
        last = broker_export.status_text(broker_export.load_status(self.data.db_path.parent))
        self.broker_status.setText(" ".join(t for t in (problem, installed, last) if t))

    def send_broker_prices(self) -> None:
        folder = self._broker_folder()
        problem = broker_export.check_folder(folder)
        if problem:
            self.broker_status.setText(problem)
            return
        if self.shared.busy("Preparing the database"):
            self.broker_status.setText(
                "The app is still preparing the database (see the status bar): the selling"
                " statistics are being computed. The prices are sent to the addon by"
                " themselves when it finishes.")
            return
        get = self.shared.actions.get("config")
        region = get().region if get else "eu"
        home = self.prefs["home_market"]
        db_path = self.data.db_path
        self.broker_status.setText("Writing the prices...")

        def work(_report):
            import sqlite3
            try:
                conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=30)
                try:
                    result = broker_export.export(conn, region, folder, home)
                finally:
                    conn.close()
            except (broker_export.ExportError, OSError, sqlite3.Error) as exc:
                broker_export.save_status(db_path.parent, None, str(exc))
                return False, str(exc)
            broker_export.save_status(db_path.parent, result)
            return True, result.text()

        def done(result):
            self._show_broker()
            ok, text = result
            if not ok:
                self.broker_status.setText("Not sent: " + text)

        self.shared.run_task("Sending prices to Price Broker Forever", work, done,
                             lambda message: self.broker_status.setText(message),
                             text="writing the prices")

    def check_broker(self) -> None:
        """Like the scanner's button: installed version and newest build on GitHub."""
        token = self._token()
        self.broker_status.setText("Asking GitHub...")

        def done(result):
            ok, value = result
            if not ok:
                self.broker_status.setText(value)
                return
            self._show_broker()
            self.broker_status.setText(self.broker_status.text() + " " +
                                       self._build_text(value))

        self.shared.run_task(
            "Checking Price Broker Forever",
            lambda _report: self._call(
                lambda: addon_install.latest_build(token, artifact=broker_export.ADDON)),
            done, text="asking GitHub")

    def install_broker(self) -> None:
        path = self.fields["wow_addons_path"].text().strip()
        problem = addon_install.check_addons_dir(path)
        if problem:
            self.broker_status.setText(problem)
            return
        self._addons_dir_chosen()
        token = self._token()
        backup = self.data.db_path.parent / "addon-backup"
        addon = broker_export.ADDON
        self.broker_install.setEnabled(False)
        self.broker_status.setText("Downloading the newest Price Broker Forever from GitHub...")

        def work(report):
            report("asking GitHub for the newest build", 0, 3)
            build = addon_install.latest_build(token, artifact=addon)
            if build is None:
                raise addon_install.InstallError("GitHub has no build of Price Broker Forever"
                                                 " yet.")
            report("downloading it", 1, 3)
            data = addon_install.download(build, token)
            report("copying it into the AddOns folder", 2, 3)
            return build, addon_install.install(data, Path(path), backup, addon)

        def done(result):
            self.broker_install.setEnabled(True)
            ok, value = result
            if not ok:
                self.broker_status.setText(value)
                return
            build, version = value
            self._show_broker()
            self.broker_status.setText(
                f"Installed Price Broker Forever {version}, built {build.created_at[:10]}"
                f" ({build.branch}, {build.commit}). In the game type /reload, or restart WoW. "
                + self.broker_status.text())

        def failed(message):
            self.broker_install.setEnabled(True)
            self.broker_status.setText(message)

        self.shared.run_task("Installing Price Broker Forever",
                             lambda report: self._call(work, report), done, failed)

    def _base(self):
        get = self.shared.actions.get("base")
        return get() if get else None

    def _stored_token(self) -> str:
        base = self._base()
        return addon_install.load_token(base) if base else ""

    def _token(self) -> str:
        """The token typed (saved for next time) or the stored one."""
        typed = self.token.text().strip()
        base = self._base()
        if typed and base:
            try:
                addon_install.save_token(base, typed)
                self.token.clear()
                self.token.setPlaceholderText("stored (type a new one to change it)")
            except OSError as exc:
                self._show_message(f"The token could not be stored: {exc}", "Bad")
        return typed or self._stored_token()

    def _browse_addons_dir(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "AddOns folder of WoW: Forever",
                                                self.fields["wow_addons_path"].text())
        if path:
            self.fields["wow_addons_path"].setText(path)
            self._addons_dir_chosen()

    def _find_addons_dir(self) -> None:
        found = addon_install.find_addons_dirs()
        if found:
            self.fields["wow_addons_path"].setText(found[0])
            self._addons_dir_chosen()
        else:
            self.addon_status.setText("WoW: Forever was not found in the usual folders: use"
                                      " Browse... and pick _forever_\\Interface\\AddOns.")

    def _browse_saved_dir(self) -> None:
        start = self.fields["wow_savedvariables_path"].text() or self._derived_wtf()
        path = QFileDialog.getExistingDirectory(self, "SavedVariables folder of WoW: Forever",
                                                start)
        if path:
            self.fields["wow_savedvariables_path"].setText(path)
            self._saved_dir_chosen()

    def _derived_wtf(self) -> str:
        addons = self.fields["wow_addons_path"].text().strip()
        if not addons:
            return ""
        wtf = Path(addons).parent.parent / "WTF" / "Account"
        return str(wtf) if wtf.is_dir() else ""

    def _find_saved_dir(self) -> None:
        found = ingame.saved_variables_files(self.fields["wow_addons_path"].text().strip())
        if found:
            self.fields["wow_savedvariables_path"].setText(str(found[0].parent))
            self._saved_dir_chosen()
        else:
            self.saved_status.setText("No AuctionForeverScanner.lua found under the AddOns"
                                      " folder's WTF\\Account: scan in the game and log out or"
                                      " type /reload first, or use Browse...")

    def _saved_dir_chosen(self) -> None:
        """Keep the folder in config.json at once when the other settings allow it."""
        self._show_saved()
        get = self.shared.actions.get("config")
        save = self.shared.actions.get("save_config")
        if get is None or save is None:
            return
        cfg = get()
        path = self.fields["wow_savedvariables_path"].text().strip()
        if cfg.wow_savedvariables_path != path and not cfg.validate():
            save(dataclasses.replace(cfg, wow_savedvariables_path=path))

    def _show_saved(self) -> None:
        saved = self.fields["wow_savedvariables_path"].text().strip()
        addons = self.fields["wow_addons_path"].text().strip()
        if saved and not Path(saved).exists():
            self.saved_status.setText(f"The folder {saved} does not exist.")
            return
        files = ingame.saved_variables_files(addons, saved)
        if files:
            names = ", ".join(str(f) for f in files[:3])
            self.saved_status.setText(f"Addon file found: {names}" +
                                      (f" (+{len(files) - 3} more)" if len(files) > 3 else ""))
        elif saved or addons:
            self.saved_status.setText("No AuctionForeverScanner.lua there yet. WoW writes it"
                                      " when you log out or type /reload after a scan.")
        else:
            self.saved_status.setText("")

    def _addons_dir_chosen(self) -> None:
        """Keep the folder in config.json at once when the other settings allow it."""
        get = self.shared.actions.get("config")
        save = self.shared.actions.get("save_config")
        self._show_installed()
        self._show_saved()
        self._show_broker()
        if get is None or save is None:
            return
        cfg = get()
        path = self.fields["wow_addons_path"].text().strip()
        if cfg.wow_addons_path != path and not cfg.validate():
            save(dataclasses.replace(cfg, wow_addons_path=path))

    def _show_installed(self) -> None:
        path = self.fields["wow_addons_path"].text().strip()
        problem = addon_install.check_addons_dir(path)
        if problem:
            self.addon_status.setText(problem)
            return
        version = addon_install.toc_version(Path(path) / addon_install.ADDON)
        self.addon_status.setText(
            "The addon is not installed in this folder yet." if version is None else
            f"Installed: version {version or '(no number)'}.")

    def _build_text(self, build) -> str:
        if build is None:
            return "GitHub has no build of the addon yet."
        when = build.created_at.replace("T", " ").replace("Z", " UTC")
        return f"Newest on GitHub: built {when} (branch {build.branch}, {build.commit})."

    def check_addon(self) -> None:
        token = self._token()
        self.addon_status.setText("Asking GitHub...")

        def done(result):
            ok, value = result
            if not ok:
                self.addon_status.setText(value)
                return
            self._show_installed()
            self.addon_status.setText(self.addon_status.text() + " " + self._build_text(value))

        self.shared.run_task("Checking the addon",
                             lambda _report: self._call(addon_install.latest_build, token), done,
                             text="asking GitHub")

    @staticmethod
    def _call(fn, *args):
        try:
            return True, fn(*args)
        except addon_install.InstallError as exc:
            return False, str(exc)

    def install_addon(self) -> None:
        path = self.fields["wow_addons_path"].text().strip()
        problem = addon_install.check_addons_dir(path)
        if problem:
            self.addon_status.setText(problem)
            return
        self._addons_dir_chosen()
        token = self._token()
        backup = self.data.db_path.parent / "addon-backup"
        self.install_button.setEnabled(False)
        self.addon_status.setText("Downloading the newest addon from GitHub...")

        def work(report):
            report("asking GitHub for the newest build", 0, 3)
            build = addon_install.latest_build(token)
            if build is None:
                raise addon_install.InstallError("GitHub has no build of the addon yet.")
            report("downloading it", 1, 3)
            data = addon_install.download(build, token)
            report("copying it into the AddOns folder", 2, 3)
            return build, addon_install.install(data, Path(path), backup)

        def done(result):
            self.install_button.setEnabled(True)
            ok, value = result
            if not ok:
                self.addon_status.setText(value)
                return
            build, version = value
            self.addon_status.setText(
                f"Installed version {version}, built {build.created_at[:10]} ({build.branch},"
                f" {build.commit}). In the game type"
                " /reload, or restart WoW. The previous version is in data\\addon-backup.")

        def failed(message):
            self.install_button.setEnabled(True)
            self.addon_status.setText(message)

        self.shared.run_task("Installing the addon", lambda report: self._call(work, report),
                             done, failed)

    # -- data folder -----------------------------------------------------------
    def _show_usage(self) -> None:
        get = self.shared.actions.get("data_usage")
        if get is None:
            return

        def show(info) -> None:
            folder, usage, old, old_size = info
            self.fields["data_dir"].setText(str(folder))
            self.data_usage.setText(
                f"Used now: <b>{datamove.size_text(usage['total'])}</b> (database"
                f" {datamove.size_text(usage['database'])}, raw downloads"
                f" {datamove.size_text(usage['raw'])}, other"
                f" {datamove.size_text(usage['other'])}). Free on that drive:"
                f" {datamove.size_text(usage['free'])}.")
            self.old_data.setVisible(old is not None)
            self.delete_old_button.setVisible(old is not None)
            if old is not None:
                self.old_data.setText(f"The old copy is still in {old} ({datamove.size_text(old_size)}),"
                                      " not used any more. Delete it once you have checked that"
                                      " everything is in the new folder.")
            self._show_moving()

        self.data_usage.setText("Measuring the data folder...")
        self.shared.background(get, show, "Measuring the data folder")

    def _show_moving(self) -> None:
        busy = any(t.title.startswith(("Moving the data", "Deleting the old data"))
                   for t in self.shared.tasks.values())
        self.move_button.setEnabled(not busy)
        self.delete_old_button.setEnabled(not busy)

    def _move_data(self) -> None:
        current = Path(self.fields["data_dir"].text() or ".")
        start = str(current.parent) if current.parent != current else ""
        target = QFileDialog.getExistingDirectory(
            self, "Move the data to (choose or create an empty folder)", start)
        if target:
            self.shared.action("move_data", Path(target))

    def _delete_old_data(self) -> None:
        self.shared.action("delete_old_data")

    def _browse_backup(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Backup folder",
                                                self.fields["backup_dir"].text())
        if path:
            self.fields["backup_dir"].setText(path)

    def _show_backup(self) -> None:
        get = self.shared.actions.get("backup_status")
        if get is not None:
            self.backup_status.setText(get())

    def _browse_addon(self) -> None:
        path, _f = QFileDialog.getSaveFileName(self, "Extra .lua file for the addon",
                                               self.fields["addon_export_path"].text(),
                                               "Lua file (*.lua)")
        if path:
            self.fields["addon_export_path"].setText(path)

    def refresh(self) -> None:
        get = self.shared.actions.get("config")
        cfg = get() if get else None
        if cfg is None:
            return
        f = self.fields
        f["client_id"].setText(cfg.client_id)
        f["client_secret"].setText(cfg.client_secret)
        f["region"].setCurrentText(cfg.region)
        f["locale"].setText(cfg.locale)
        f["interval_minutes"].setValue(int(cfg.interval_minutes))
        parallel = cfg.parallel_downloads
        f["parallel_downloads"].setValue(0 if str(parallel).lower() == "all" else int(parallel))
        f["keep_snapshots_days"].setValue(int(cfg.keep_snapshots_days))
        f["history_enabled"].setChecked(bool(cfg.history_enabled))
        f["keep_auction_days"].setValue(int(cfg.keep_auction_days))
        f["data_dir"].setText(cfg.data_dir)
        f["backup_dir"].setText(cfg.backup_dir)
        self._show_backup()
        self._show_usage()
        f["addon_export_path"].setText(cfg.addon_export_path)
        f["wowhead_seconds"].setValue(float(cfg.wowhead_seconds))
        f["wow_addons_path"].setText(cfg.wow_addons_path)
        f["wow_savedvariables_path"].setText(cfg.wow_savedvariables_path)
        f["broker_enabled"].setChecked(bool(cfg.broker_enabled))
        f["broker_data_path"].setText(cfg.broker_data_path)
        self._show_installed()
        self._show_broker()
        self._show_saved()
        for (group, key), box in self.checks.items():
            box.setChecked(bool(getattr(cfg, group).get(key)))
        self.theme.setCurrentIndex(max(0, self.theme.findData(self.prefs["theme"])))
        self.names.setCurrentIndex(max(0, self.names.findData(self.prefs["names"])))
        self._fill_home_market()
        for tab in self.analysis_tabs:
            tab.set_values(cfg.analysis)
        problems = self.shared.actions.get("problems", lambda: [])()
        self._show_message(" ".join(problems), "Bad" if problems else None)

    def _fill_home_market(self) -> None:
        self.home_market.clear()
        self.home_market.addItem("Automatic (that of your latest in-game scan)", "")
        for m in self.data.markets():
            self.home_market.addItem(f"{m['name']} auction house", m["market"])
        self.home_market.setCurrentIndex(max(0, self.home_market.findData(
            self.prefs["home_market"])))

    def _home_market_picked(self, _index=None) -> None:
        market = self.home_market.currentData() or ""
        self.prefs["home_market"] = market
        self.shared.set_context(market or self.data.home_market())

    def values(self, cfg):
        """A copy of cfg with the values of the form."""
        f = self.fields
        wowhead_seconds = f["wowhead_seconds"].value()
        return dataclasses.replace(
            cfg, client_id=f["client_id"].text().strip(),
            client_secret=f["client_secret"].text().strip(),
            region=f["region"].currentText(), locale=f["locale"].text().strip() or "en_US",
            interval_minutes=f["interval_minutes"].value(),
            parallel_downloads=f["parallel_downloads"].value(),
            keep_snapshots_days=f["keep_snapshots_days"].value(),
            history_enabled=f["history_enabled"].isChecked(),
            keep_auction_days=f["keep_auction_days"].value(),
            data_dir=cfg.data_dir,  # changed only by Move data...
            backup_dir=f["backup_dir"].text().strip(),
            addon_export_path=f["addon_export_path"].text().strip(),
            wow_addons_path=f["wow_addons_path"].text().strip(),
            wow_savedvariables_path=f["wow_savedvariables_path"].text().strip(),
            broker_enabled=f["broker_enabled"].isChecked(),
            broker_data_path=f["broker_data_path"].text().strip(),
            wowhead_seconds=int(wowhead_seconds) if wowhead_seconds.is_integer()
            else wowhead_seconds,
            rulesets={k: self.checks[("rulesets", k)].isChecked() for k in RULESET_TYPES},
            factions={k: self.checks[("factions", k)].isChecked() for k in FACTIONS},
            analysis=self.analysis_values())

    def analysis_values(self) -> dict:
        """The analysis settings of the form, only those that differ from
        the default (config.json stays short)."""
        out = {}
        defaults = tuning.defaults()
        for tab in self.analysis_tabs:
            for key, value in tab.values().items():
                if value != defaults[key]:
                    out[key] = value
        return out

    def save(self) -> None:
        get = self.shared.actions.get("config")
        save = self.shared.actions.get("save_config")
        if get is None or save is None:
            return
        cfg = self.values(get())
        problems = cfg.validate()
        if problems:
            self._show_message("Not saved: " + " ".join(problems), "Bad")
            return
        error = save(cfg)
        if error:
            self._show_message(f"Not saved: {error}", "Bad")
        else:
            self._show_message("Saved. Downloads use the new settings from now on; the analysis"
                               " settings apply from the next statistics computation.", "Good")
            self.shared.mark_dirty(*[k for k in ("home", "opportunities", "myauctions",
                                                 "portfolio", "methodology", "item")])

    def _show_message(self, text: str, kind: str | None) -> None:
        self.message.setObjectName(kind or "")
        self.message.setStyleSheet("")  # re-read the style of the new name
        self.message.style().unpolish(self.message)
        self.message.style().polish(self.message)
        self.message.setText(text)
        self.message.setVisible(bool(text))
