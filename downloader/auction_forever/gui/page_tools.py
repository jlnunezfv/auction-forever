"""Database management: maintenance of the database and the Wowhead names.

Settings (inside the app) are in page_settings.py."""

from __future__ import annotations

import time

from PySide6.QtCore import QDate, QItemSelection, QItemSelectionModel, Qt, QTimer
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDateEdit, QGroupBox, QHBoxLayout, QLineEdit, QListWidget,
                               QListWidgetItem, QMessageBox, QPushButton, QScrollArea, QSpinBox,
                               QVBoxLayout, QWidget)

from .. import fmt, markets, wowhead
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


def _variants():
    from .. import backtest
    return backtest.VARIANTS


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

        self.checks_text = label("", wrap=True)
        self.checks_text.setTextFormat(Qt.RichText)
        box = _group(
            "Checks of the method",
            "How the app's guesses compare with what really happened, for the auction house"
            " you look at (Formulas & methodology, 15). They are worked out with the"
            " statistics; the backtest at most once a day.")
        box.layout().addWidget(self.checks_text)
        layout.addWidget(box)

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
        self.load_async(self.shared.ctx.market, self.shared.data.checks, self._show_checks,
                        channel="checks")

    # -- checks of the method (section 15) -----------------------------------
    @staticmethod
    def _table(head: list[str], rows: list[list[str]]) -> str:
        cells = "".join("<tr>" + "".join(
            f"<td{' align=right' if i else ''}>{c}</td>" for i, c in enumerate(r)) + "</tr>"
            for r in rows)
        return ("<table cellspacing=6><tr>" + "".join(f"<th>{h}</th>" for h in head)
                + "</tr>" + cells + "</table>")

    def _quant_checks(self, result: dict) -> list[str]:
        """Quant review (section 16): out-of-sample scores, grades by accuracy,
        the A/B arms and the in-game timing."""
        import html as _html
        parts = []
        ho = result.get("holdout") or {}
        if ho.get("scores"):
            ch = ho.get("choice") or {}
            rows = [[_html.escape(r["part"]), fmt.num(int(r.get("cases") or 0)),
                     f"{r['brier']:.3f}" if r.get("brier") is not None else "–",
                     fmt.pct(r["ece"]) if r.get("ece") is not None else "–"]
                    for r in sorted(ho["scores"], key=lambda r: r["part"])]
            parts.append(
                "<b>Chances on auctions kept aside</b> (lower is better): correction in use"
                f" <b>{_html.escape(str(ch.get('calibration', '–')))}</b>"
                f" ({_html.escape(str(ch.get('why', '')))}), hazard model"
                f" {'in use' if ch.get('survival') else 'not used'}."
                + self._table(["Horizon and method", "Auctions", "Brier", "Error"], rows))
        if ho.get("tiers"):
            rows = [[_html.escape(r["tier"]), fmt.num(int(r.get("cases") or 0)),
                     fmt.pct(r["ece"]) if r.get("ece") is not None else "–",
                     _html.escape(str(r.get("grade") or "C"))] for r in ho["tiers"]]
            parts.append("<b>Grade by measured accuracy</b>"
                         + self._table(["Sales a day", "Auctions", "Error", "Grade"], rows))
        ab = result.get("ab") or []
        if ab:
            rows = [[_html.escape(r["part"]), fmt.num(int(r.get("cases") or 0)),
                     fmt.pct(r["value"]) if r.get("value") is not None else "–",
                     fmt.format_money(int(r["value2"])) if r.get("value2") is not None
                     else "–"] for r in sorted(ab, key=lambda r: r["part"])]
            parts.append("<b>A/B test of the recommended price</b> (your own auctions)"
                         + self._table(["Arm", "Auctions", "Sold", "Gold per hour listed"],
                                       rows))
        ih = result.get("intrahour") or {}
        if ih.get("scans"):
            parts.append(
                f"<b>In-game timing</b>: last pass used {fmt.num(int(ih['scans']))} scans"
                f" ({fmt.num(int(ih.get('alive') or 0))} still listed,"
                f" {fmt.num(int(ih.get('gone') or 0))} gone,"
                f" {fmt.num(int(ih.get('posted') or 0))} new), sale chance changed for"
                f" {fmt.num(int(ih.get('changed') or 0))} auctions; API pictures are about"
                f" {ih.get('lag_minutes', 0)} minutes old.")
        return parts

    def _show_checks(self, result: dict) -> None:
        import html as _html
        parts = []
        sale = result.get("sale_check") or []
        if sale:
            from .. import checks
            total = next((r for r in sale if r["part"] == "total"), None)
            rows = [[_html.escape(r["part"]), fmt.num(int(r["cases"] or 0)),
                     fmt.pct(r["value"]) if r.get("value") is not None else "–"]
                    for r in sale if r["part"] != "total"]
            text = "<b>Sale check</b>: what the app guessed for your auctions against your mailbox"
            if total and total.get("cases"):
                n = int(total["cases"])
                text += f": {fmt.pct(total.get('value'))} right on {fmt.num(n)} auctions"
                if total.get("value2") is not None:
                    used = checks.SALE_CHECK_CORRECT and n >= checks.SALE_CHECK_MIN
                    text += (f", demand factor {total['value2']:.2f}"
                             + (" (used)" if used else " (not used: too few auctions or off)"))
            parts.append(text + self._table(["Guess -> truth", "Auctions", "Share"], rows))
        hidden = result.get("hidden_flow") or []
        if hidden:
            from .. import checks
            r = hidden[0]
            parts.append(
                "<b>Hidden flow</b>: listings seen only in game (bought or taken back between two"
                f" downloads): {fmt.pct(r.get('value')) if r.get('value') is not None else '–'}"
                f" of the units seen in {fmt.num(int(r.get('cases') or 0))} in-game scans"
                + (f", demand factor {r['value2']:.2f}" if r.get("value2") is not None else "")
                + (" (used)" if checks.HIDDEN_FLOW else " (shown only)"))
        bt = result.get("backtest") or []
        if bt:
            order = {name: i for i, (name, _, _) in enumerate(_variants())}
            bt = sorted(bt, key=lambda r: order.get(r["part"], 99))
            rows = []
            for r in bt:
                d = r.get("detail") or {}
                ratio = d.get("price_vs_current")
                rows.append([_html.escape(r["part"]), fmt.num(int(r.get("cases") or 0)),
                             fmt.pct(r["value"]) if r.get("value") is not None else "–",
                             fmt.format_money(int(r["value2"])) if r.get("value2") is not None
                             else "–",
                             f"{ratio:.2f} x" if ratio else "–",
                             fmt.num(int(d.get("waited") or 0))])
            hours = (bt[0].get("detail") or {}).get("hours")
            when = fmt.time_text(bt[0]["computed_at"]) if bt[0].get("computed_at") else ""
            parts.append(
                f"<b>Backtest of the price settings</b> ({hours} h, {when}): each row changes"
                " one setting and prices the same past moments again; the best row earns the"
                " most gold per moment at a sell rate you are happy with."
                + self._table(["Settings", "Posted", "Sold in time", "Gold per moment",
                               "Price vs current", "Waited"], rows))
        parts += self._quant_checks(result)
        self.checks_text.setText("<br>".join(parts) if parts else
                                 "No checks yet: they appear after the next statistics run"
                                 " (the sale check needs your own auctions with mailbox"
                                 " results).")
