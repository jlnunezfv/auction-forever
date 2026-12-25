"""Market: every item listed now in the context, with its selling statistics."""

from __future__ import annotations

from PySide6.QtWidgets import (QCheckBox, QHBoxLayout, QLineEdit, QPushButton, QTabWidget,
                               QVBoxLayout, QWidget)

from .. import fmt
from ..dashboard_data import ITEM_COLUMNS
from ..suffixes import full_name
from .page import Page
from .widgets import Col, DataTable, kpi_cols, label

ITEM_KEYS = list(ITEM_COLUMNS) + ["wowhead_name"]
LIMIT = 5000


def item_rows(rows: list[tuple]) -> list[dict]:
    out = []
    for r in rows:
        d = dict(zip(ITEM_KEYS, r))
        d["base_name"] = fmt.item_name(d["item_name"])
        d["full_name"] = full_name(d["base_name"], d["suffix"])
        d["wowhead_name"] = d.get("wowhead_name") or ""
        out.append(d)
    return out


def item_cols() -> list[Col]:
    return [
        Col("item_id", "Item ID", "id", width=70),
        Col("full_name", "Item + modifier", width=230),
        Col("base_name", "Item", width=170, hidden=True),
        Col("suffix", "Modifier", width=110),
        Col("wowhead_name", "Wowhead name", width=170, hidden=True),
        Col("auctions", "Auctions", "num", "Auctions listed now"),
        Col("quantity", "Units", "num", "Units listed now"),
        Col("min_price", "Lowest price", "money", "Lowest unit price listed now", 120),
        Col("total_value", "Total value", "money", "Unit price x units of every auction", 150),
    ] + kpi_cols()


class MarketPage(Page):
    key = "market"
    title = "Market"
    subtitle = ("Every item listed now in the chosen auction house, with its selling"
                " statistics. Double-click an item to open its sheet. Right-click a column"
                " title to choose the columns or export.")

    def __init__(self, shared, parent=None):
        super().__init__(shared, parent)
        bar = QHBoxLayout()
        self.filter = QLineEdit(placeholderText="Filter by name (words in any order)")
        self.filter.returnPressed.connect(self.refresh)
        self.filter.setClearButtonEnabled(True)
        self.filter.textChanged.connect(lambda t: t or self.refresh())
        bar.addWidget(self.filter, 2)
        self.by_suffix = QCheckBox("One row per modifier")
        self.by_suffix.setToolTip("Items with modifiers (\"of the Bear\"...) get one row each")
        self.by_suffix.setChecked(True)
        self.by_suffix.toggled.connect(self.refresh)
        bar.addWidget(self.by_suffix)
        go = QPushButton("Filter")
        go.clicked.connect(self.refresh)
        bar.addWidget(go)
        bar.addStretch(1)
        self.count = label(muted=True)
        bar.addWidget(self.count)
        self.layout_.addLayout(bar)
        self.table = DataTable("market", item_cols(), self.prefs, sort=("total_value", True),
                               row_menu=self._menu)
        self.table.activated.connect(lambda r: shared.open_item(r["item_id"], r["suffix"]))
        # ECO-F1: the (region, market) the item rows shown were read for, and
        # the one of the items load in flight (None when none). The row
        # actions that write (buy list, purchase) use only rows of the context
        # shown, and only while it is still the active region and market
        # (same guard as Buy, Flips: page_lists.OpportunitiesPage).
        self._shown_context: tuple[str, str] | None = None
        self._loading_context: tuple[str, str] | None = None
        # Overview: the totals of every auction house and the best sellers here.
        self.factions = DataTable("home_factions", [
            Col("faction", "Auction house", width=170),
            Col("auctions", "Auctions", "num"), Col("items", "Items", "num"),
            Col("value", "Total value", "money", width=150),
            Col("sold", "Sold today", "num"), Col("sold_value", "Sold today (money)", "money",
                                                  width=150),
        ], self.prefs)
        self.sellers = DataTable("home_sellers", [
            Col("name", "Item", width=220), Col("velocity_per_hour", "Sales / hour", "rate"),
            Col("p50", "Median sale", "money", width=120),
            Col("min_price_now", "Lowest now", "money", width=120),
            Col("grade", "Confidence"),
        ], self.prefs)
        self.sellers.activated.connect(lambda r: shared.open_item(r["item_id"], r["suffix"]))
        overview = QWidget()
        lay = QVBoxLayout(overview)
        lay.setContentsMargins(0, 6, 0, 0)
        lay.addWidget(label("Every auction house (latest data)"))
        lay.addWidget(self.factions, 1)
        lay.addWidget(label("Best sellers here (sales x price)"))
        lay.addWidget(self.sellers, 2)
        self.tabs = QTabWidget()
        self.tabs.addTab(self.table, "Items")
        self.tabs.addTab(overview, "Overview")
        self.tabs.currentChanged.connect(lambda _i: self.refresh())
        self.add(self.tabs, 1)

    def _menu(self, row):
        return [("Open item sheet", lambda r: self.shared.open_item(r["item_id"], r["suffix"])),
                ("Sell (posting assistant)", lambda r: self.shared.open_item(
                    r["item_id"], r["suffix"], "assistant")),
                ("Add to the buy list...", lambda r: self._trade(r, "shopping")),
                ("Record a purchase...", lambda r: self._trade(r, "buy")),
                ("Follow (watchlist)", lambda r: (self.shared.store.add(r["item_id"],
                                                                         r["suffix"]),
                                                   self.shared.data_changed.emit()))]

    # -- the context the item rows belong to --------------------------------------
    def _active_context(self) -> tuple[str, str]:
        return self.data.region, self.shared.ctx.market

    def _rows_usable(self) -> bool:
        """True when the item rows shown were read for the active region and
        market and no items load of another region or market is in flight."""
        shown = self._shown_context
        return (shown is not None and shown == self._active_context()
                and self._loading_context in (None, shown))

    def _refused(self, row) -> bool:
        """True when a row action must not write: the rows shown are not of
        the active region and market, or `row` is not one of them. A region
        change made with no reload (Settings reloaded or imported) starts the
        reload of the new region here: no other load would come."""
        if self._rows_usable():
            if any(row is r for r in self.table.rows()):
                return False
            self.count.setText("Pick a row of the list shown, then try again.")
            return True
        shown, active = self._shown_context, self._active_context()
        if (self._loading_context is None and shown is not None
                and shown[0] != active[0]):
            self.refresh()
            self.count.setText("The region changed: the items are loading again for the new"
                               " region. Try again when they show.")
        else:
            self.count.setText("Showing the items of another auction house or region: wait"
                               " for the list to load, then try again.")
        return True

    def _trade(self, row, kind) -> None:
        from .page_portfolio import trade
        if self._refused(row):
            return   # never written for another market or region
        r = dict(row, name=row.get("full_name") or row.get("base_name"),
                 min_price_now=row.get("min_price"))
        if trade(self, r, kind):
            self.shared.mark_dirty("portfolio", "home")

    def refresh(self) -> None:
        ctx = self.shared.ctx
        if self.tabs.currentIndex() == 1:
            self.load_async(ctx, self._load_overview, self._show_overview, "overview",
                            channel="overview")
            return
        context = self._active_context()
        self._loading_context = context
        self.load_async((ctx, self.filter.text(), self.by_suffix.isChecked()), self._load,
                        lambda result: self._show(result, context), "items",
                        on_error=self._load_failed)

    def _load_failed(self, _message: str) -> None:
        # the rows shown stay those of the last load that showed (refused
        # while they are not of the active context)
        self._loading_context = None

    def _load(self, params):
        """In a thread: the rows to show."""
        ctx, name, by_suffix = params
        rows, total = self.data.items(None, name=name, limit=LIMIT, by_suffix=by_suffix,
                                      faction=ctx.market)
        return item_rows(rows), total

    def _show(self, result, context: tuple[str, str] | None = None) -> None:
        rows, total = result
        self._shown_context = context
        self._loading_context = None
        # the market and the per-modifier switch: what a row is (the name filter
        # only narrows the rows, so the selected item stays selected, as before)
        _ctx, _name, by_suffix = self.loaded_params()
        self.table.set_rows(rows, keep="item_id", context=self.table_context(by_suffix))
        shown = f"{len(rows):,} of {total:,}" if total > len(rows) else f"{total:,}"
        self.count.setText(f"{shown} items  ·  {self.shared.context_text()}")

    def _load_overview(self, ctx):
        from ..market import today_start
        data = self.data
        start = today_start()
        sellers = data.top_sellers(ctx, 30)
        for r in sellers:
            name = r.get("name") or r.get("wowhead_name") or f"Item {r['item_id']}"
            r["name"] = f"{name} {r['suffix']}" if r.get("suffix") else name
        return data.faction_totals(), data.sales_since(start), sellers

    def _show_overview(self, result) -> None:
        from .. import markets
        factions, sales, sellers = result
        sales = {r["market"]: r for r in sales}
        rows = []
        for market, _t, _houses, f_auctions, items, f_value in sorted(
                factions, key=lambda r: markets.order(r[0])):
            s = sales.get(market, {})
            rows.append({"faction": markets.long_name(market), "auctions": f_auctions,
                         "items": items, "value": f_value, "sold": s.get("sold"),
                         "sold_value": s.get("sold_value")})
        context = self.table_context(channel="overview")
        self.factions.set_rows(rows, context=context)
        self.sellers.set_rows(sellers, context=context)
        self.count.setText(f"{len(rows)} auction houses  ·  {self.shared.context_text()}")

    def main_table(self):
        return self.table if self.tabs.currentIndex() == 0 else self.sellers
