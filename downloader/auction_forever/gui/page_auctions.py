"""Auctions: the downloads (scans) and the auctions of the selected one, with
the details of an auction in a panel on the right."""

from __future__ import annotations

import sqlite3
import textwrap
import webbrowser

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QApplication, QButtonGroup, QComboBox, QDialog, QHBoxLayout,
                               QLineEdit, QPushButton, QRadioButton, QSpinBox, QSplitter,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from .. import fmt, markets, preview, wowhead
from ..dashboard_data import (AUCTION_COLUMNS, FactionScan, parse_ids, raw_auction,
                              raw_file_path)
from ..suffixes import full_name
from .page import Page
from .theme import colors
from .widgets import Col, DataTable, label

ROW_LIMIT = 2000
RESULTS = ("all", "sold", "reposted", "cancelled", "expired", "unknown", "listed")
AUCTION_KEYS = list(AUCTION_COLUMNS) + ["wowhead_name"]

TIME_LEFT_TEXT = {
    "SHORT": "SHORT (less than 30 minutes)",
    "MEDIUM": "MEDIUM (30 minutes to 2 hours)",
    "LONG": "LONG (2 to 12 hours)",
    "VERY_LONG": "VERY_LONG (12 to 48 hours)",
}
OUTCOME_TEXT = {
    "sold": "sold (it vanished well before it could have expired)",
    "reposted": "reposted (cancelled and posted again: not a sale)",
    "cancelled": "cancelled (it vanished while a cheaper listing stayed: not a sale)",
    "expired": "expired (it vanished when its time ran out)",
    "unknown": "unknown (it vanished close to its expiry: sold or expired)",
}

SCAN_COLS = {
    "faction": [
        Col("taken_at", "Data time", "time", width=130),
        Col("faction_name", "Auction house", width=170),
        Col("auctions", "Auctions", "num"),
        Col("items", "Items", "num"),
        Col("total_value", "Total value", "money", width=150),
        Col("new_auctions", "New", "num"),
        Col("ended_auctions", "Disappeared", "num"),
        Col("download_seconds", "Download time", "dur"),
    ],
    "house": [
        Col("taken_at", "Data time", "time", width=130),
        Col("house_id", "House ID", "id", hidden=True),
        Col("house", "Auction house", width=180),
        Col("faction", "Faction"),
        Col("auctions", "Auctions", "num"),
        Col("items", "Items", "num"),
        Col("total_value", "Total value", "money", width=150),
        Col("new_auctions", "New", "num"),
        Col("ended_auctions", "Disappeared", "num"),
        Col("download_seconds", "Download time", "dur"),
    ],
}

AUCTION_TABLE_COLS = [
    Col("auction_id", "Auction ID", "id", width=95),
    Col("item_id", "Item ID", "id", width=70),
    Col("item_name", "Item + modifier", width=220),
    Col("base_name", "Item", width=160, hidden=True),
    Col("wowhead_name", "Wowhead name", width=160, hidden=True),
    Col("suffix", "Modifier", width=100),
    Col("quantity", "Quantity", "num"),
    Col("unit_price", "Unit price", "money", width=130),
    Col("total_value", "Total", "money", width=140),
    Col("time_left", "Time left"),
    Col("first_seen", "First seen", "time", width=125),
    Col("last_seen", "Last seen", "time", width=125),
    Col("outcome", "Result", tip="sold, reposted (cancelled and posted again), cancelled"
        " (vanished while a cheaper listing stayed), expired or unknown"),
    Col("house_id", "House ID", "id", hidden=True),
]


def scan_row(scan) -> dict:
    d = dict(vars(scan))
    d["scan"] = scan
    d["key"] = str(scan.id)
    d["faction_name"] = markets.long_name(scan.market)
    return d


class AuctionDetail(QWidget):
    """Everything known about one auction (right panel)."""

    def __init__(self, page: "AuctionsPage"):
        super().__init__()
        self.page = page
        self.shared = page.shared
        self.auction: dict | None = None
        self.scan = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.title = label("Select an auction", name="CardValue", wrap=True)
        layout.addWidget(self.title)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Field", "Value"])
        self.tree.setColumnWidth(0, 230)
        self.tree.setWordWrap(True)
        layout.addWidget(self.tree, 1)
        bar = QHBoxLayout()
        self.item_button = QPushButton("Item sheet")
        self.item_button.clicked.connect(self._open_item)
        self.book_button = QPushButton("Book at that time")
        self.book_button.setToolTip("Every auction of this item in that scan, this one in"
                                    " orange")
        self.book_button.clicked.connect(self.open_book)
        wh = QPushButton("Wowhead")
        wh.clicked.connect(lambda: self.auction and webbrowser.open(
            wowhead.item_url(self.auction["item_id"])))
        copy = QPushButton("Copy")
        copy.clicked.connect(self._copy)
        for b in (self.item_button, self.book_button, wh, copy):
            bar.addWidget(b)
        bar.addStretch(1)
        layout.addLayout(bar)
        self._token = 0

    def _section(self, title: str, open_: bool = True) -> QTreeWidgetItem:
        item = QTreeWidgetItem(self.tree, [title])
        font = item.font(0)
        font.setBold(True)
        item.setFont(0, font)
        item.setExpanded(open_)
        item.setFirstColumnSpanned(True)
        return item

    def _add(self, parent, field: str, value) -> QTreeWidgetItem:
        item = QTreeWidgetItem(parent, [field, "" if value is None else str(value)])
        item.setToolTip(1, item.text(1))
        return item

    def clear(self) -> None:
        self.tree.clear()
        self.auction = None
        self.title.setText("Select an auction")

    def show_auction(self, scan, house_id: int, auction_id: int) -> None:
        self._token += 1
        token = self._token
        self.tree.clear()
        self.scan = scan
        data = self.shared.data
        snapshot_id = scan.id if not isinstance(scan, FactionScan) else None
        info = data.auction_detail(scan.region, house_id, auction_id, snapshot_id)
        if info is None:
            self.auction = None
            self.title.setText(f"Auction {auction_id}: not found in the database")
            return
        a = info["auction"]
        item = info["item"] or {}
        house = info["house"] or {}
        self.auction = a
        name = full_name(fmt.item_name(item.get("name")), a.get("suffix"))
        self.title.setText(f"{name}  ·  auction {auction_id}")

        sec = self._section("Auction (from the API, as last seen)")
        self._add(sec, "Auction ID", a["auction_id"])
        self._add(sec, "Item ID", a["item_id"])
        self._add(sec, "Item (with modifier)", name)
        self._add(sec, "Modifier", a.get("suffix") or "none")
        self._add(sec, "Bonus IDs", a.get("bonus_lists") or "none")
        self._add(sec, "Modifiers and other item fields", a.get("modifiers") or "none")
        self._add(sec, "Quantity left", fmt.num(a["quantity"]))
        self._add(sec, "Unit price", fmt.format_money(a["unit_price"]))
        if a["unit_price"] is not None:
            self._add(sec, "Total (unit price x quantity left)",
                      fmt.format_money(a["unit_price"] * a["quantity"]))
        self._add(sec, "Time left", TIME_LEFT_TEXT.get(a["time_left"], a["time_left"]))
        ingame = info.get("ingame") or []
        seller = next((g["seller"] for g in ingame if g["seller"]), None)
        self._add(sec, "Seller (in-game scan)",
                  seller or ("hidden by the game" if ingame else "not seen in an in-game scan"))

        if ingame:
            sec = self._section("Seen in the game (Auction Forever Scanner addon)")
            for g in ingame:
                self._add(sec, fmt.time_text(g["started_at"]),
                          f"{g['house_label']}, {g['realm']}: seller {g['seller'] or '?'}")

        sec = self._section("Item")
        self._add(sec, "Name", fmt.item_name(item.get("name")))
        if info.get("wowhead_name") is not None:
            self._add(sec, "Name on Wowhead", info["wowhead_name"] or "not found on Wowhead")
        elif preview.active():   # delta review 24-12, P2-4: preview uses no network
            self._add(sec, "Name on Wowhead", preview.NO_NETWORK)
        else:
            row = self._add(sec, "Name on Wowhead", "looking it up on Wowhead...")
            self._lookup_wowhead(a["item_id"], row, token)
        self._add(sec, "Quality", item.get("quality") or "")
        self._add(sec, "Name looked up", fmt.time_text(item.get("fetched_at")))

        sec = self._section("Auction house")
        self._add(sec, "Region", a["region"].upper())
        self._add(sec, "House ID", a["house_id"])
        self._add(sec, "Auction house", markets.long_name(markets.key(
            house.get("server_type"), house.get("faction") or "neutral")))

        sec = self._section("Tracked by Auction Forever")
        self._add(sec, "First seen", fmt.time_text(a["first_seen"]))
        self._add(sec, "Last seen", fmt.time_text(a["last_seen"]))
        scans = info["scans"]
        self._add(sec, "Scans it was listed in", fmt.num(len(scans)))
        self._add(sec, "Time listed (first to last seen)",
                  fmt.duration(a["last_seen"] - a["first_seen"]))
        self._add(sec, "Starting quantity", fmt.num(a["start_quantity"]))
        self._add(sec, "Quantity sold (partial sales)", fmt.num(a["sold_quantity"]))
        if a["ended_at"]:
            self._add(sec, "Status", "gone from the auction house")
            self._add(sec, "Disappeared in the scan of", fmt.time_text(a["ended_at"]))
            result = a.get("result") or a["outcome"]
            self._add(sec, "Result (estimated)", OUTCOME_TEXT.get(result, result))
        else:
            self._add(sec, "Status", "still listed (in the latest scan)")
            self._add(sec, "Result", "not ended yet")

        market = info["market"]
        price = a["unit_price"]
        if market:
            sec = self._section(f"Item market in the scan of {fmt.time_text(market['taken_at'])}")
            self._add(sec, "Auctions of this item", fmt.num(market["auctions"]))
            self._add(sec, "Units of this item", fmt.num(market["quantity"]))
            self._add(sec, "Lowest unit price", fmt.format_money(market["min_price"]))
            self._add(sec, "Median unit price", fmt.format_money(market["median_price"]))
            self._add(sec, "Total money", fmt.format_money(market["total_value"]))
            if price and market["min_price"]:
                self._add(sec, "This price vs lowest", f"{price / market['min_price'] * 100:,.0f}%")
            if price and market["median_price"]:
                self._add(sec, "This price vs median",
                          f"{price / market['median_price'] * 100:,.0f}%")
            variant = market.get("variant")
            if variant:
                sec = self._section(f"Same item {a['suffix']} in that scan")
                self._add(sec, "Auctions", fmt.num(variant["auctions"]))
                self._add(sec, "Units", fmt.num(variant["quantity"]))
                self._add(sec, "Lowest unit price", fmt.format_money(variant["min_price"]))
                self._add(sec, "Median unit price", fmt.format_money(variant["median_price"]))
                if price and variant["min_price"]:
                    self._add(sec, "This price vs lowest",
                              f"{price / variant['min_price'] * 100:,.0f}%")

        sales = info["sales"]
        if sales:
            sec = self._section(f"Item sales estimated in the hour it disappeared"
                                f" ({fmt.time_text(sales['hour'])})")
            self._add(sec, "Units sold", fmt.num(sales["sold"]))
            self._add(sec, "Money of units sold", fmt.format_money(sales["sold_value"]))
            self._add(sec, "Units sold or expired (unknown)", fmt.num(sales["unknown"]))
            self._add(sec, "Units expired", fmt.num(sales["expired"]))

        stats = info.get("stats")
        if stats:
            sec = self._section("Selling statistics of this item in this house (last 14 days)",
                                False)
            for key, title, tip, kind in fmt.KPI_FIELDS:
                row = self._add(sec, title, fmt.kpi_text(kind, stats.get(key),
                                                          stats.get("velocity_per_hour")))
                row.setToolTip(0, tip)
            if stats.get("max_price") and price:
                self._add(sec, "This price vs max price",
                          f"{price / stats['max_price'] * 100:,.0f}%")

        if len(scans) > 1:
            sec = self._section("Scans it was listed in", False)
            for ts in scans:
                self._add(sec, fmt.time_text(ts), "")

        self.raw_node = self._section("Raw API data (all fields Blizzard sent)", False)
        self._add(self.raw_node, "", "reading the raw scan file...")

        sec = self._section("Why this result (reasoning)")
        for i, line in enumerate(info.get("reasoning") or (), 1):
            for j, part in enumerate(textwrap.wrap(line, 70) or [""]):
                self._add(sec, f"Step {i}" if j == 0 else "", part)

        candidates = []
        taken = scan.taken_at if a["first_seen"] <= scan.taken_at <= a["last_seen"] else None
        for ts in (taken, a["last_seen"]):
            if ts and ts not in candidates:
                candidates.append(ts)
        data_dir = data.db_path.parent
        paths = [(ts, raw_file_path(data_dir, a["region"], a["house_id"], ts))
                 for ts in candidates]

        def work():
            reason = ""
            for ts, path in paths:
                raw, kind = raw_auction(path, auction_id)
                if raw is not None:
                    return raw, kind, ts, path
                reason = kind
            return None, reason, None, None

        self.shared.background(work, lambda r: self._show_raw(token, *r), "raw-auction")

    def _lookup_wowhead(self, item_id: int, row: QTreeWidgetItem, token: int) -> None:
        db_path = self.shared.data.db_path

        def work():
            try:
                name = wowhead.fetch_name(item_id)
                wowhead.save_name(db_path, item_id, name or wowhead.NOT_FOUND)
                return name or "not found on Wowhead"
            except (OSError, sqlite3.Error) as exc:
                return f"could not ask Wowhead ({exc}); it will try again next time"

        def done(text):
            if token == self._token:
                row.setText(1, text)

        self.shared.background(work, done, "wowhead-name")

    def _show_raw(self, token, raw, kind, ts, path) -> None:
        if token != self._token:
            return
        node = self.raw_node
        node.takeChildren()
        if raw is None:
            self._add(node, "Not available", kind)
            return
        self._add(node, "Scan", f"{fmt.time_text(ts)} ({kind} endpoint)")
        self._add(node, "File", str(path))

        def walk(parent, key, value):
            if isinstance(value, dict):
                child = QTreeWidgetItem(parent, [str(key)])
                child.setExpanded(True)
                for k, v in value.items():
                    walk(child, k, v)
            elif isinstance(value, list):
                child = QTreeWidgetItem(parent, [f"{key} ({len(value)})"])
                child.setExpanded(True)
                for i, v in enumerate(value):
                    walk(child, f"[{i}]", v)
            else:
                shown = value
                if key in ("buyout", "bid", "unit_price") and isinstance(value, int):
                    shown = f"{value}  ({fmt.format_money(value)})"
                self._add(parent, str(key), shown)

        for k, v in raw.items():
            walk(node, k, v)

    def _copy(self) -> None:
        lines = []

        def walk(item, depth):
            for i in range(item.childCount()):
                child = item.child(i)
                value = child.text(1)
                lines.append("  " * depth + child.text(0) + (f": {value}" if value else ""))
                walk(child, depth + 1)

        walk(self.tree.invisibleRootItem(), 0)
        QApplication.clipboard().setText("\n".join(lines))

    def _open_item(self) -> None:
        if self.auction:
            self.shared.open_item(self.auction["item_id"], self.auction.get("suffix") or "")

    def open_book(self) -> QDialog | None:
        a = self.auction
        if a is None or self.scan is None:
            return None
        # The scan the auction was last listed in, up to this scan.
        ts = min(self.scan.taken_at, a["last_seen"])
        dialog = BookDialog(self.page, a, ts)
        dialog.show()
        return dialog


class BookDialog(QDialog):
    """The order book of one item in one scan of a house, the auction in orange."""

    def __init__(self, page, auction: dict, ts: int):
        super().__init__(page)
        from .page_item import book_rows, band_index

        self.setWindowTitle(f"Book of item {auction['item_id']} at {fmt.time_text(ts)}")
        self.resize(980, 560)
        data = page.shared.data
        rows = data.book(auction["region"], auction["house_id"], auction["item_id"], ts)
        velocity = data.item_velocity(auction["region"], auction["house_id"],
                                      auction["item_id"])
        book = [{"auction_id": r[0], "name": full_name(fmt.item_name(r[1]), r[2]),
                 "suffix": r[2], "quantity": r[3], "unit_price": r[4], "total": r[5],
                 "time_left": r[6], "first_seen": r[7], "last_seen": r[8], "result": r[9]}
                for r in rows]
        rows = book_rows(book, velocity)
        mine = auction["auction_id"]

        def style(row):
            c = colors()
            if row["auction_id"] == mine:
                return c["orange_bg"], c["orange"]
            band = band_index(row["sells"])
            return (c["bands"][band] if band is not None else None), None

        layout = QVBoxLayout(self)
        units = sum(r["quantity"] or 0 for r in rows)
        layout.addWidget(label(
            f"{len(rows):,} auctions, {units:,} units in this scan. Orange: the auction you"
            " opened. Green: expected to be bought within 1 / 2 / 8 / 24 hours"
            + (f" at {velocity:,.1f} units per hour." if velocity else " (no sales data)."),
            muted=True, wrap=True))
        table = DataTable("book_at", [
            Col("auction_id", "Auction ID", "id"), Col("name", "Item + modifier", width=220),
            Col("quantity", "Units", "num"), Col("unit_price", "Unit price", "money", width=130),
            Col("total", "Total", "money", width=130),
            Col("cheaper", "Cheaper units", "num"), Col("cumulative", "Units up to here", "num"),
            Col("sells", "Sells within"), Col("time_left", "Time left"),
            Col("first_seen", "First seen", "time"), Col("result", "Result"),
        ], page.prefs)
        table.set_style(style)
        table.set_rows(rows)
        table.select(lambda r: r["auction_id"] == mine)
        layout.addWidget(table, 1)
        self.table = table


class AuctionsPage(Page):
    key = "auctions"
    title = "Auction browser"
    subtitle = ("Pick a download, then the auctions in it. New = first seen in that download,"
                " Disappeared = gone in it, with the estimated result.")

    def __init__(self, shared, parent=None):
        super().__init__(shared, parent)
        self._scans: list = []
        self.selected = None
        # downloads list
        bar = QHBoxLayout()
        # Downloads are shown per auction house (every realm house of a server
        # type and faction added up, per hour); single realm houses are only
        # shown in Maintenance > Database management.
        self.view = QComboBox()
        self.view.addItem("By auction house", "faction")
        self.view.currentIndexChanged.connect(self._view_changed)
        self.view.hide()
        bar.addWidget(label("Show:"))
        self.show_group = QButtonGroup(self)
        self.show_radios = {}
        for text, value in (("Latest download", "latest"), ("Last", "last"), ("All", "all")):
            radio = QRadioButton(text)
            self.show_group.addButton(radio)
            self.show_radios[value] = radio
            bar.addWidget(radio)
            if value == "last":
                self.last_n = QSpinBox(minimum=2, maximum=9999)
                self.last_n.setValue(int(self.prefs["last_downloads"] or 3))
                self.last_n.setSuffix(" downloads")
                self.last_n.valueChanged.connect(self._last_changed)
                bar.addWidget(self.last_n)
        self.show_radios.get(self.prefs["show_downloads"], self.show_radios["latest"]) \
            .setChecked(True)
        for value, radio in self.show_radios.items():
            radio.toggled.connect(lambda on, v=value: on and self._show_changed(v))
        bar.addStretch(1)
        self.scan_count = label(muted=True)
        bar.addWidget(self.scan_count)
        self.layout_.addLayout(bar)

        split = QSplitter(Qt.Vertical)
        self.scan_tables = {}
        scans_box = QWidget()
        scans_layout = QVBoxLayout(scans_box)
        scans_layout.setContentsMargins(0, 0, 0, 0)
        for view, cols in SCAN_COLS.items():
            table = DataTable(f"scans_{view}", cols, self.prefs, sort=("taken_at", True))
            table.current_changed.connect(self._scan_selected)
            scans_layout.addWidget(table)
            self.scan_tables[view] = table
        split.addWidget(scans_box)

        lower = QSplitter(Qt.Horizontal)
        auctions_box = QWidget()
        al = QVBoxLayout(auctions_box)
        al.setContentsMargins(0, 0, 0, 0)
        fbar = QHBoxLayout()
        self.mode = QComboBox()
        for text, value in (("All listed", "listed"), ("New", "new"),
                            ("Disappeared", "ended")):
            self.mode.addItem(text, value)
        self.mode.currentIndexChanged.connect(self.load_auctions)
        fbar.addWidget(self.mode)
        self.auction_filter = QLineEdit(placeholderText="Auction ID")
        self.item_filter = QLineEdit(placeholderText="Item ID")
        self.name_filter = QLineEdit(placeholderText="Item name")
        for w, width in ((self.auction_filter, 100), (self.item_filter, 90),
                         (self.name_filter, 160)):
            w.setMaximumWidth(width + 60)
            w.setClearButtonEnabled(True)
            w.returnPressed.connect(self.load_auctions)
            fbar.addWidget(w)
        self.result = QComboBox()
        for r in RESULTS:
            self.result.addItem("Any result" if r == "all" else r.capitalize(), r)
        self.result.currentIndexChanged.connect(self.load_auctions)
        fbar.addWidget(self.result)
        go = QPushButton("Filter")
        go.clicked.connect(self.load_auctions)
        clear = QPushButton("Clear")
        clear.clicked.connect(self._clear)
        fbar.addWidget(go)
        fbar.addWidget(clear)
        fbar.addStretch(1)
        al.addLayout(fbar)
        info = QHBoxLayout()
        self.compare = label(muted=True, wrap=True)
        info.addWidget(self.compare, 1)
        self.count = label(muted=True)
        info.addWidget(self.count)
        al.addLayout(info)
        self.table = DataTable("auctions", AUCTION_TABLE_COLS, self.prefs, server_sort=True,
                               sort=("auction_id", False), row_menu=self._menu)
        self.table.sort_changed.connect(lambda *_a: self.load_auctions())
        self.table.current_changed.connect(self._auction_selected)
        self.table.activated.connect(lambda r: self.detail.open_book())
        al.addWidget(self.table, 1)
        lower.addWidget(auctions_box)
        self.detail = AuctionDetail(self)
        lower.addWidget(self.detail)
        lower.setStretchFactor(0, 3)
        lower.setStretchFactor(1, 2)
        split.addWidget(lower)
        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 3)
        self.add(split, 1)
        self._view_changed(reload=False)

    # -- downloads ----------------------------------------------------------
    def _mode(self) -> str:
        return next((v for v, r in self.show_radios.items() if r.isChecked()), "latest")

    def hours(self) -> int | None:
        mode = self._mode()
        if mode == "all":
            return None
        return 1 if mode == "latest" else max(1, self.last_n.value())

    def _show_changed(self, value: str) -> None:
        self.prefs["show_downloads"] = value
        self.refresh()

    def _last_changed(self) -> None:
        self.prefs["last_downloads"] = self.last_n.value()
        if self._mode() != "last":
            self.show_radios["last"].setChecked(True)
        else:
            self.refresh()

    def _view(self) -> str:
        return self.view.currentData()

    def _view_changed(self, *_a, reload: bool = True) -> None:
        for view, table in self.scan_tables.items():
            table.setVisible(view == self._view())
        self.selected = None
        if reload:
            self.refresh()

    def refresh(self) -> None:
        """Read only the downloads the switch shows, for the current view."""
        hours = self.hours()
        ctx = self.shared.ctx
        if self._view() == "faction":
            scans = self.data.faction_scans(hours=hours)
        else:
            scans = self.data.snapshots(hours=hours)
        scans = [s for s in scans if s.market == ctx.market]
        self._scans = scans
        table = self.scan_tables[self._view()]
        keep = self.selected
        table.set_rows([scan_row(s) for s in scans])
        if keep is None or not table.select(lambda r: r["key"] == str(keep.id)):
            table.select_first()
        what = {"latest": "latest download", "all": "all downloads"}.get(
            self._mode(), f"last {self.hours()} downloads")
        self.scan_count.setText(f"{len(scans):,} download(s)  ·  {what}  ·"
                                f"  {self.shared.context_text()}")
        if not scans:
            self.selected = None
            self.load_auctions()

    def _scan_selected(self, row) -> None:
        scan = row["scan"] if row else None
        same = scan is not None and self.selected is not None and \
            type(scan) is type(self.selected) and scan.id == self.selected.id
        self.selected = scan
        if not same or not self.table.model.rows:
            self.load_auctions()

    def select_scan(self, scan) -> None:
        view = "faction" if isinstance(scan, FactionScan) else "house"
        self.view.setCurrentIndex(self.view.findData(view))
        self.selected = scan
        self.refresh()

    # -- auctions -----------------------------------------------------------
    def _clear(self) -> None:
        for w in (self.auction_filter, self.item_filter, self.name_filter):
            w.clear()
        self.result.setCurrentIndex(0)
        self.load_auctions()

    def _menu(self, row):
        return [("Item sheet", lambda r: self.shared.open_item(r["item_id"], r["suffix"])),
                ("Book at that time", lambda r: self.detail.open_book()),
                ("Follow (watchlist)", lambda r: self.shared.store.add(r["item_id"],
                                                                        r["suffix"]))]

    def load_auctions(self) -> None:
        scan = self.selected
        data = self.data
        if scan is None:
            self.table.set_rows([])
            self.count.setText("Select a download above")
            self.compare.setText("")
            self.detail.clear()
            return
        previous = data.previous_scan_time(scan)
        if isinstance(scan, FactionScan):
            members = data.faction_members(scan)
            self.compare.setText(
                f"{markets.long_name(scan.market)}: {len(members)} realm house(s) added up,"
                " each at its latest scan of that hour. New (green) and Disappeared compare each house with"
                " its previous hour" + (f" (up to {fmt.time_text(previous)})." if previous
                                        else " (none yet: everything counts as new)."))
            prev = {h: (p if p is not None else -1) for _sid, h, _ts, p in members}

            def is_new(r):
                return r["first_seen"] > prev.get(r["house_id"], r["first_seen"])
        else:
            if previous:
                self.compare.setText(
                    f"New (green) and Disappeared compare this scan"
                    f" ({fmt.time_text(scan.taken_at)}) with the previous scan of {scan.house}"
                    f" ({fmt.time_text(previous)}).")
            else:
                self.compare.setText("First scan of this house: there is no earlier scan to"
                                     " compare with, so every auction counts as new.")
            ts = scan.taken_at

            def is_new(r):
                return r["first_seen"] == ts
        key, desc = self.table.sort
        result = self.result.currentData()
        params = (scan, self.mode.currentData(), parse_ids(self.auction_filter.text()),
                  parse_ids(self.item_filter.text()), self.name_filter.text(), key, desc,
                  "" if result == "all" else result, is_new)
        self.load_async(params, self._load_auctions, self._show_auctions, "auctions")

    def _load_auctions(self, params):
        """In a thread: the auctions of the selected download."""
        scan, mode, auction_ids, item_ids, name, key, desc, result, is_new = params
        rows, total = self.data.auctions(
            scan, mode, auction_ids=auction_ids, item_ids=item_ids, name=name, sort=key,
            descending=desc, limit=ROW_LIMIT, result=result)
        out = []
        for r in rows:
            d = dict(zip(AUCTION_KEYS, r))
            d["base_name"] = fmt.item_name(d["item_name"])
            d["item_name"] = full_name(d["base_name"], d["suffix"])
            d["wowhead_name"] = d["wowhead_name"] or ""
            d["new"] = is_new(d)
            out.append(d)
        return out, len(rows), total

    def _show_auctions(self, result) -> None:
        out, n_rows, total = result
        rows = out
        self.table.set_style(self._style)
        self.table.set_rows(out)
        shown = f"{n_rows:,} of {total:,}" if total > n_rows else f"{total:,}"
        self.count.setText(f"{shown} auctions")
        if rows:
            self.table.select_first()
        else:
            self.detail.clear()

    def _style(self, row):
        c = colors()
        if row.get("new"):
            return c["green_bg"], c["green"]
        if row.get("outcome") in ("reposted", "cancelled"):
            return None, c["orange"]
        return None, None

    def _auction_selected(self, row) -> None:
        if row is None or self.selected is None:
            return
        self.detail.show_auction(self.selected, row["house_id"], row["auction_id"])

    def main_table(self):
        return self.table


class AuctionDialog(QDialog):
    """The details of one API auction in a window of its own (from other pages)."""

    def __init__(self, auctions_page, region: str, house_id: int, auction_id: int, ts: int,
                 parent=None):
        super().__init__(parent)
        from types import SimpleNamespace

        self.setWindowTitle(f"Auction {auction_id}")
        self.resize(620, 720)
        layout = QVBoxLayout(self)
        self.detail = AuctionDetail(auctions_page)
        layout.addWidget(self.detail)
        self.detail.show_auction(SimpleNamespace(region=region, id=None, taken_at=ts),
                                 house_id, auction_id)
