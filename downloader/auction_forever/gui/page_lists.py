"""Opportunities (cheap now and sells well) and the watchlist."""

from __future__ import annotations

from PySide6.QtWidgets import QCheckBox, QDialog, QHBoxLayout, QPushButton, QSpinBox

from .page import Page
from .page_item import AlertDialog
from .theme import colors
from .widgets import Col, DataTable, label


def _named(rows: list[dict]) -> list[dict]:
    for r in rows:
        r["name"] = r.get("name") or r.get("wowhead_name") or f"Item {r['item_id']}"
    return rows


class OpportunitiesPage(Page):
    key = "opportunities"
    title = "Opportunities"
    subtitle = ("Items listed now well below their usual lowest price that also sell: buy at"
                " the lowest price now and post again up to the max price. Best first (margin"
                " x what sells in a day). Double-click to open the item sheet.")

    def __init__(self, shared, parent=None):
        super().__init__(shared, parent)
        bar = QHBoxLayout()
        bar.addWidget(label("At least"))
        self.discount = QSpinBox(minimum=5, maximum=90, suffix=" % below the usual price")
        self.discount.setValue(int(round(self.prefs["opportunity_discount"] * 100)))
        self.discount.valueChanged.connect(self._discount_changed)
        bar.addWidget(self.discount)
        bar.addWidget(label("  Confidence:"))
        self.grades = {}
        for g, tip in (("A", "reliable"), ("B", "approximate"), ("C", "little data")):
            box = QCheckBox(g)
            box.setToolTip(tip)
            box.setChecked(g != "C")
            box.toggled.connect(self.refresh)
            self.grades[g] = box
            bar.addWidget(box)
        bar.addStretch(1)
        self.count = label(muted=True)
        bar.addWidget(self.count)
        self.layout_.addLayout(bar)
        self.table = DataTable("opportunities", [
            Col("item_id", "Item ID", "id", hidden=True),
            Col("name", "Item", width=210), Col("suffix", "Modifier"),
            Col("min_price_now", "Buy now at", "money", "Lowest unit price listed now", 125),
            Col("normal_min_price", "Usual lowest", "money", "Usual lowest price listed", 125),
            Col("price_vs_normal", "vs usual", "signed"),
            Col("max_price", "Resell up to", "money", "Max price: most likely sells within 8 h",
                125),
            Col("margin", "Margin / unit", "money", "Resell price minus buy price (before the"
                " auction house cut)", 125),
            Col("margin_pct", "Margin %", "pct"),
            Col("velocity_per_hour", "Sales / hour", "rate"),
            Col("days_of_supply", "Days of stock", "days"),
            Col("units_below_max", "Units below max", "num"),
            Col("grade", "Confidence"),
        ], self.prefs, row_menu=self._menu)
        self.table.activated.connect(lambda r: shared.open_item(r["item_id"], r["suffix"]))
        self.add(self.table, 1)

    def _menu(self, row):
        return [("Open item sheet", lambda r: self.shared.open_item(r["item_id"], r["suffix"])),
                ("Order book", lambda r: self.shared.open_item(r["item_id"], r["suffix"],
                                                               "book")),
                ("Follow (watchlist)", lambda r: self.shared.store.add(r["item_id"],
                                                                        r["suffix"]))]

    def _discount_changed(self) -> None:
        self.prefs["opportunity_discount"] = self.discount.value() / 100
        self.refresh()

    def refresh(self) -> None:
        grades = tuple(g for g, box in self.grades.items() if box.isChecked()) or ("A",)
        rows = _named(self.data.opportunities(self.shared.ctx, self.discount.value() / 100,
                                              grades=grades))
        self.table.set_rows(rows)
        self.count.setText(f"{len(rows):,} items  ·  {self.shared.context_text()}")

    def main_table(self):
        return self.table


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
