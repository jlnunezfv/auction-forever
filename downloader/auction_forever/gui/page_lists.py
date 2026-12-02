"""Opportunities (flips, vendor flips, between auction houses) and the watchlist."""

from __future__ import annotations

from PySide6.QtWidgets import QCheckBox, QDialog, QHBoxLayout, QPushButton, QTabWidget

from .page import Page
from .page_item import AlertDialog
from .page_portfolio import trade
from .theme import colors
from .widgets import Col, DataTable, label


def _named(rows: list[dict]) -> list[dict]:
    for r in rows:
        r["name"] = r.get("name") or r.get("wowhead_name") or f"Item {r['item_id']}"
    return rows


class OpportunitiesPage(Page):
    key = "opportunities"
    title = "Opportunities"
    subtitle = ("Flips: listings well under their fair value that you can post again with a"
                " net profit after the cut and the deposit. Vendor: listings cheaper than a"
                " vendor pays. Between auction houses: buy here, sell in another auction house"
                " of your server type. Right-click a row to add it to the buy list, follow it"
                " on paper or record a purchase.")

    def __init__(self, shared, parent=None):
        super().__init__(shared, parent)
        bar = QHBoxLayout()
        bar.addWidget(label("Confidence:"))
        self.grades = {}
        for g, tip in (("A", "reliable"), ("B", "approximate"), ("C", "little data")):
            box = QCheckBox(g)
            box.setToolTip(tip)
            box.setChecked(g != "C")
            box.toggled.connect(self.refresh)
            self.grades[g] = box
            bar.addWidget(box)
        self.near = QCheckBox("Show near misses")
        self.near.setToolTip("Also flips that fail one check (the Why column says which)")
        self.near.setChecked(bool(self.prefs["flips_near"]))
        self.near.toggled.connect(self._near_changed)
        bar.addWidget(self.near)
        bar.addStretch(1)
        self.count = label(muted=True)
        bar.addWidget(self.count)
        self.layout_.addLayout(bar)
        self.table = DataTable("flips", [
            Col("item_id", "Item ID", "id", hidden=True),
            Col("name", "Item", width=210), Col("suffix", "Modifier", hidden=True),
            Col("flip_units", "Buy units", "num", "Units to buy: the cheap listings up to the"
                " last one that still pays, never more than a share of a usual day of sales"),
            Col("flip_max_buy", "Pay at most", "money", "Highest unit price to pay", 120),
            Col("flip_cost", "Cost", "money", "Gold the purchase takes", 120),
            Col("flip_resell", "Resell at", "money", "Price to post them again", 120),
            Col("flip_prob", "Sells in time", "pct", "Chance the units sell within the"
                " flip's listing time at that price (calibrated)"),
            Col("flip_profit", "Net profit", "money", "Expected profit after the cut, the"
                " deposits and the unsold units", 120),
            Col("flip_roi", "Return", "signed", "Net profit / cost"),
            Col("flip_cvar", "Bad case", "money", "Average result of the worst outcomes"
                " (CVaR): what you lose when it goes wrong", 120),
            Col("flip_exit_h", "Exit (h)", "hours_dur", "Expected time to sell them all"),
            Col("flip_z", "Signal (z)", "rate", "How far under fair value, in standard"
                " deviations: -2 or less is a real gap"),
            Col("fair_value", "Fair value", "money", "Price the market comes back to (Kalman"
                " filter of the hourly lowest price)", 120, hidden=True),
            Col("half_life_h", "Half-life (h)", "rate", "Hours a gap usually takes to close"
                " half way", hidden=True),
            Col("flip_kelly", "Stake", "pct", "Share of your flip capital to put in"
                " (fractional Kelly)", hidden=True),
            Col("velocity_per_hour", "Sales / hour", "rate"),
            Col("grade", "Confidence"),
            Col("flip_why", "Why not", width=260),
        ], self.prefs, row_menu=self._menu)
        self.table.set_style(self._style)
        self.vendor = DataTable("vendor_flips", [
            Col("item_id", "Item ID", "id", hidden=True),
            Col("name", "Item", width=210),
            Col("min_price_now", "Lowest now", "money", width=120),
            Col("sell_price", "Vendor pays", "money", width=120),
            Col("vendor_units", "Units", "num"),
            Col("vendor_profit", "Profit", "money", width=120),
        ], self.prefs, row_menu=self._menu)
        self.between = DataTable("spreads", [
            Col("item_id", "Item ID", "id", hidden=True),
            Col("name", "Item", width=210),
            Col("buy", "Buy here at", "money", "Average price of the cheap listings here", 120),
            Col("buy_units", "Units", "num"),
            Col("market_name", "Sell in"),
            Col("sell", "24 h price there", "money", width=120),
            Col("net", "Net there", "money", "After the cut there and the neutral cut to move"
                " goods between factions", 120),
            Col("roi", "Return", "signed"), Col("profit", "Profit", "money", width=120),
            Col("velocity_per_hour", "Sales / hour there", "rate"),
            Col("grade", "Confidence there"),
        ], self.prefs, row_menu=self._menu)
        self.table.set_empty("No flip now. Tick \"Show near misses\" to see the items that fail"
                             " one check, or lower the thresholds in Settings, Flipping.")
        self.vendor.set_empty("No listing is cheaper than what a vendor pays now.")
        self.between.set_empty("No item is clearly cheaper here than in the other auction houses"
                               " of this server type now.")
        self.tabs = QTabWidget()
        for table, title in ((self.table, "Flips"), (self.vendor, "Vendor"),
                             (self.between, "Between auction houses")):
            table.activated.connect(lambda r: shared.open_item(r["item_id"], r.get("suffix")))
            self.tabs.addTab(table, title)
        self.tabs.currentChanged.connect(lambda _i: self._count())
        self.add(self.tabs, 1)

    def _style(self, row):
        if row.get("flip_ok"):
            return None, None
        c = colors()
        return None, c.get("muted")

    def _menu(self, row):
        open_ = lambda r: self.shared.open_item(r["item_id"], r.get("suffix"))
        return [("Open item sheet", open_),
                ("Order book", lambda r: self.shared.open_item(r["item_id"], r.get("suffix"),
                                                               "book")),
                ("Add to the buy list...", lambda r: self._trade(r, "shopping")),
                ("Follow on paper...", lambda r: self._trade(r, "paper")),
                ("Record a purchase...", lambda r: self._trade(r, "buy")),
                ("Follow (watchlist)", lambda r: self.shared.store.add(r["item_id"],
                                                                        r.get("suffix") or ""))]

    def _trade(self, row, kind) -> None:
        if trade(self, row, kind):
            self.shared.mark_dirty("portfolio")
            self.count.setText({"shopping": "Added to the buy list (Portfolio, Buy list).",
                                "paper": "Paper trade opened (Portfolio, Paper trades).",
                                "buy": "Purchase recorded (Portfolio)."}[kind])

    def _near_changed(self) -> None:
        self.prefs["flips_near"] = self.near.isChecked()
        self.refresh()

    def refresh(self) -> None:
        grades = tuple(g for g, box in self.grades.items() if box.isChecked()) or ("A",)
        self.load_async((self.shared.ctx, grades, self.near.isChecked()), self._load,
                        self._show)

    def _load(self, params):
        ctx, grades, near = params
        return (_named(self.data.opportunities(ctx, grades=grades, near=near)),
                _named(self.data.vendor_flips(ctx)), _named(self.data.spreads(ctx)))

    def _show(self, result) -> None:
        flips, vendor, between = result
        self.table.set_rows(flips)
        self.vendor.set_rows(vendor)
        self.between.set_rows(between)
        self._count()

    def _count(self) -> None:
        table = self.tabs.currentWidget()
        rows = table.rows() if table is not None else []
        extra = ""
        if table is self.table:
            ok = sum(1 for r in rows if r.get("flip_ok"))
            extra = f" ({ok} pass every check)"
        self.count.setText(f"{len(rows):,} items{extra}  ·  {self.shared.context_text()}")

    def main_table(self):
        return self.tabs.currentWidget()


class WatchlistPage(Page):
    key = "watchlist"
    title = "Watchlist"
    subtitle = ("Items you follow, with their prices now. Set an alert to be told after a"
                " download when the price falls. Follow items from their sheet or by"
                " right-clicking them in any list.")

    def __init__(self, shared, parent=None):
        super().__init__(shared, parent)
        bar = QHBoxLayout()
        for text, fn in (("Open item sheet", self._open), ("Alert...", self._alert),
                         ("Stop following", self._remove)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            bar.addWidget(b)
        bar.addStretch(1)
        self.count = label(muted=True)
        bar.addWidget(self.count)
        self.layout_.addLayout(bar)
        self.table = DataTable("watchlist", [
            Col("item_id", "Item ID", "id", hidden=True),
            Col("name", "Item", width=210), Col("suffix", "Modifier"),
            Col("min_price_now", "Lowest now", "money", width=125),
            Col("price_vs_normal", "vs usual", "signed"),
            Col("max_price", "Max price", "money", width=125),
            Col("floor_price", "Min price", "money", width=125),
            Col("velocity_per_hour", "Sales / hour", "rate"),
            Col("sell_prob_8h", "Sells in 8 h", "pct"),
            Col("trend_3d_vs_14d", "Trend 3d/14d", "trend"),
            Col("grade", "Confidence"),
            Col("alert_price", "Alert at or below", "money", width=125),
            Col("alert_below_normal", "Alert % below usual", "pct"),
            Col("added_at", "Following since", "time", hidden=True),
        ], self.prefs, row_menu=lambda _r: [("Open item sheet", lambda r: self._open()),
                                            ("Alert...", lambda r: self._alert()),
                                            ("Stop following", lambda r: self._remove())])
        self.table.set_style(self._style)
        self.table.set_empty("You follow no item yet. Click Follow on an item sheet, or"
                             " right-click an item in any list.")
        self.table.activated.connect(lambda r: shared.open_item(r["item_id"], r["suffix"]))
        self.add(self.table, 1)

    def _style(self, row):
        price = row.get("min_price_now")
        c = colors()
        if price and row.get("alert_price") and price <= row["alert_price"]:
            return c["green_bg"], c["green"]
        below = row.get("alert_below_normal")
        if below and row.get("price_vs_normal") is not None and \
                row["price_vs_normal"] <= -abs(below):
            return c["green_bg"], c["green"]
        return None, None

    def refresh(self) -> None:
        rows = _named(self.data.watchlist(self.shared.ctx))
        self.table.set_rows(rows)
        self.count.setText(f"{len(rows):,} items  ·  {self.shared.context_text()}  ·  green ="
                           " alert reached")

    def _open(self) -> None:
        row = self.table.current()
        if row:
            self.shared.open_item(row["item_id"], row["suffix"])

    def _alert(self) -> None:
        row = self.table.current()
        if not row:
            return
        dialog = AlertDialog(self, row["name"], row.get("alert_price"),
                             row.get("alert_below_normal"))
        if dialog.exec() == QDialog.Accepted:
            self.shared.store.set_alert(row["item_id"], row["suffix"], *dialog.values())
            self.refresh()

    def _remove(self) -> None:
        row = self.table.current()
        if row:
            self.shared.store.remove(row["item_id"], row["suffix"])
            self.refresh()

    def main_table(self):
        return self.table
