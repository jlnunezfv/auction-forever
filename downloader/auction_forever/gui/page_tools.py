"""Database management: maintenance of the database and the Wowhead names.

Settings (inside the app) are in page_settings.py."""

from __future__ import annotations

import time

from PySide6.QtCore import QDate, QItemSelection, QItemSelectionModel, Qt, QTimer
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDateEdit, QGroupBox, QHBoxLayout, QLineEdit, QListWidget,
                               QListWidgetItem, QMessageBox, QPushButton, QScrollArea, QSpinBox,
                               QVBoxLayout, QWidget)

from .. import markets, wowhead
from .page import Page
from .widgets import Col, DataTable, label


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

        others = QPushButton("Remove other auction houses from the database...",
                             objectName="Danger")
        others.clicked.connect(lambda: shared.action("delete_other_houses"))
        layout.addWidget(_group(
            "Other auction houses of your faction",
            "Removes from the active database the stored history of the auction houses of a"
            " faction that are not yours (market Other). Only for the factions whose house is"
            " chosen in Settings > Your auction houses (never from the automatic detection)."
            " Shows first exactly what would be removed (houses, rows, period, space, backup)"
            " and asks to confirm; a checked backup of the database is made first. Their raw"
            " .json.gz downloads are always kept where they are. Settings never remove this"
            " by themselves.",
            others))

        archive = QPushButton("Archive historical market data...")
        self.archive_days = QSpinBox(minimum=0, maximum=3650, value=0, suffix=" days",
                                     prefix="older than ")
        self.archive_days.setSpecialValueText("all dates")
        self.archive_days.setToolTip("Only the raw downloads older than this (0 = all dates)")
        archive.clicked.connect(
            lambda: shared.action("archive_market_data", self.archive_days.value()))
        archive_box = _group(
            "Archive historical market data",
            "Moves the raw downloads (.json.gz) of the auction houses of a faction that are"
            " not yours (same houses as above: only factions whose house is chosen in"
            " Settings) to the archive folder (Settings > Archive folder), optionally only"
            " the older ones. Shows first exactly what would move (files, houses, period,"
            " size, free space there) and asks to confirm. Each file is copied, checked"
            " (sha256) and recorded in manifest.jsonl before its original is removed; nothing"
            " is overwritten and nothing is deleted for good (README.txt in the archive says"
            " how to put files back). The database is not changed. Raw downloads of every"
            " house older than 'Archive raw downloads after' (Settings) are moved there"
            " automatically after each download.",
            archive, self.archive_days)
        self.archive_status = label(muted=True, wrap=True)
        self.archive_status.setVisible(False)
        archive_box.layout().addWidget(self.archive_status)
        layout.addWidget(archive_box)
        self.archive_button = archive

        restore = QPushButton("Restore from archive...")
        self.restore_houses = QLineEdit(placeholderText="houses, e.g. 113, 120 (empty = all)")
        self.restore_from = QLineEdit(placeholderText="from YYYY-MM-DD")
        self.restore_to = QLineEdit(placeholderText="to YYYY-MM-DD")
        restore.clicked.connect(lambda: shared.action(
            "restore_archive", self.restore_houses.text(), self.restore_from.text(),
            self.restore_to.text()))
        verify = QPushButton("Verify archive")
        verify.clicked.connect(lambda: shared.action("verify_archive"))
        layout.addWidget(_group(
            "Restore or verify the archive",
            "Restore copies archived raw downloads of your region back to the data folder"
            " (optionally only some auction houses or dates). Shows first what would be"
            " copied and asks to confirm; the archive keeps its files, every copy is checked"
            " (sha256) and nothing in the data folder is replaced. Archived files without a"
            " manifest record are found by their names. Verify checks every archived file"
            " against manifest.jsonl (missing, damaged or unrecorded files, damaged manifest"
            " lines) and changes nothing.",
            restore, self.restore_houses, self.restore_from, self.restore_to, verify))
        self.restore_button = restore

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
        Col("house_id", "AH number", "id", "The number of the auction house (connected realm"
            " id in the Blizzard API, e.g. 114)", 80),
        Col("auctions", "Auctions", "num", "Auctions in the download"),
        Col("items", "Items", "num", "Different items listed"),
        Col("new_auctions", "New", "num", "Auctions not seen in the download before"),
        Col("ended_auctions", "Gone", "num", "Auctions of the download before that are gone"),
        Col("total_value", "Value", "money", "Buyout value of everything listed"),
        Col("download_seconds", "Took", "dur", "How long downloading the house took"),
        Col("size_db", "Size in database", "mb",
            "Estimated space of its price rows in history.db"),
        Col("size_raw", "Raw file", "mb", "Size of its raw .json.gz file in the data folder"
            " (empty when the file was moved to the archive: by Archive historical market"
            " data, or after the days of 'Archive raw downloads after' in Settings)"),
        Col("size", "Total size", "mb"),
    ]

    def _downloads_group(self) -> QGroupBox:
        box = QGroupBox("Database management")
        lay = QVBoxLayout(box)
        lay.addWidget(label(
            "Every download stored in the database: one row per realm house and scan (the app"
            " adds the realm houses of the same server type and faction up into one auction"
            " house; they are only shown separately here). Select"
            " one or several rows (Ctrl+click, Shift+click) and delete them. Delete"
            " selected... first shows what will happen to each raw .json.gz file (in the data"
            " folder, already archived, or missing). Then, download by download, its raw file"
            " is moved to the archive folder (Settings > Archive folder; checked copy,"
            " manifest) BEFORE its prices are removed from history.db; a download whose file"
            " cannot be archived is not deleted. Restore from archive puts raw files back but"
            " does not rebuild deleted database records. The auctions it saw stay (they were"
            " also in the scans before and after it).",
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
        self.dl_resume = QPushButton("Finish interrupted deletion...")
        self.dl_resume.setToolTip("A Delete selected... was interrupted (power cut, crash):"
                                  " run it again on the downloads it had not finished. Raw"
                                  " files already archived are recognised (never copied twice).")
        self.dl_resume.clicked.connect(self._resume_delete_downloads)
        self.dl_resume.setVisible(False)
        row.addWidget(self.dl_resume)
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
            self.dl_house.addItem(f"{name} (AH {house_id})", house_id)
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
        self.downloads.set_rows(self._shown_downloads(), context=self.table_context(
            self.dl_faction.currentData(), self.dl_house.currentData(), channel="downloads",
            every_market=True))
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
        return any(t.title.startswith(("Deleting", "Clearing", "Unify", "Archiving"))
                   for t in self.shared.tasks.values())

    def _show_busy(self) -> None:
        """While the database is being changed, its buttons wait (the status
        bar shows how far it got)."""
        busy = self._database_busy()
        self.dl_delete.setEnabled(not busy and bool(self.selected_downloads()))
        self.dl_delete.setText("Please wait..." if busy else "Delete selected...")
        self.dl_resume.setEnabled(not busy)
        if self.clear_button is not None:
            self.clear_button.setEnabled(not busy)
        for name in ("archive_button", "restore_button"):
            if getattr(self, name, None) is not None:
                getattr(self, name).setEnabled(not busy)

    def _confirm_delete_downloads(self) -> None:
        """The app shows the preview of the real scope (raw files in the data folder,
        already archived, missing) and asks to confirm (app.delete_downloads)."""
        picked = self.selected_downloads()
        if picked:
            self.shared.action("delete_downloads", [r["id"] for r in picked])

    def _resume_delete_downloads(self) -> None:
        from .. import archive

        pending = archive.pending_delete(self.data.db_path.parent, running=False)
        if pending and not self._database_busy():
            self.shared.action("delete_downloads", pending)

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

    def _show_archive_status(self) -> None:
        """The last automatic archiving (archive-status.json, written by the download)."""
        from .. import archive

        try:
            text = archive.status_text(self.data.db_path.parent)
        except Exception:  # noqa: BLE001 - only a status line
            text = ""
        self.archive_status.setText(text)
        self.archive_status.setVisible(bool(text))
        try:
            pending = bool(archive.pending_delete(self.data.db_path.parent, running=False))
        except Exception:  # noqa: BLE001 - only a button
            pending = False
        self.dl_resume.setVisible(pending)

    def refresh(self) -> None:
        self._show_archive_status()
        self._show_crawler()
        self._show_events()
        self._load_downloads()
