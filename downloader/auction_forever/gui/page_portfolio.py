"""Portfolio: what you hold, what you made and your paper trades
(portfolio.py), plus the buy list sent to Price Broker Forever."""

from __future__ import annotations

from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout,
                               QPushButton, QSpinBox, QTabWidget, QVBoxLayout, QWidget)

from .. import fmt
from .page import Page
from .widgets import Card, Col, DataTable, MoneyEdit, card_row, label


def named(rows: list[dict]) -> list[dict]:
    for r in rows:
        name = r.get("name") or r.get("wowhead_name") or f"Item {r['item_id']}"
        r["name"] = f"{name} {r['suffix']}" if r.get("suffix") else name
    return rows


class TradeDialog(QDialog):
    """Units and prices of a purchase, a paper trade or a buy list entry."""

    def __init__(self, parent, title: str, name: str, units: int = 1, price: int = 0,
                 resell: int = 0, kind: str = "buy"):
        super().__init__(parent)
        self.setWindowTitle(title)
        form = QFormLayout(self)
        form.addRow(label(f"<b>{name}</b>"))
        self.units = QSpinBox(minimum=0 if kind == "shopping" else 1, maximum=1_000_000)
        self.units.setValue(max(units, 0 if kind == "shopping" else 1))
        if kind == "shopping":
            self.units.setSpecialValueText("No limit")
        self.price = MoneyEdit(copper=price)
        self.resell = MoneyEdit(copper=resell)
        form.addRow("Units", self.units)
        form.addRow("Most to pay per unit" if kind == "shopping" else "Price paid per unit",
                    self.price)
        form.addRow("Resell at (per unit)", self.resell)
        if kind == "paper":
            form.addRow(label("A paper trade spends no gold: it is closed after the flip's"
                              " listing time and counted as sold only if the market really"
                              " bought that many units at the resale price or more.",
                              muted=True, wrap=True))
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def values(self) -> tuple[int, int, int]:
        return self.units.value(), self.price.value(), self.resell.value()


def trade(page: Page, row: dict, kind: str) -> bool:
    """Ask and store a purchase ("buy"), a paper trade ("paper") or a buy list
    entry ("shopping") for a row of a flip list."""
    shared = page.shared
    market = shared.ctx.market
    titles = {"buy": "Record a purchase", "paper": "Paper trade",
              "shopping": "Add to the buy list"}
    units = int(row.get("flip_units") or row.get("vendor_units") or row.get("buy_units") or 1)
    price = int(row.get("flip_max_buy") or row.get("min_price_now") or row.get("buy") or 0)
    resell = int(row.get("flip_resell") or row.get("sell") or row.get("sell_price") or 0)
    dialog = TradeDialog(page, titles[kind], row.get("name") or "", units, price, resell, kind)
    if dialog.exec() != QDialog.Accepted:
        return False
    units, price, resell = dialog.values()
    region = page.data.region
    if kind == "shopping":
        shared.store.add_shopping(region, market, row["item_id"], row.get("suffix") or "",
                                  price, units or None, resell or None)
    else:
        shared.store.add_buy(region, market, row["item_id"], row.get("suffix") or "", units,
                             price, paper=kind == "paper", target_price=resell or None)
    return True


class PortfolioPage(Page):
    key = "portfolio"
    title = "Portfolio"
    subtitle = ("What your characters hold and what it is worth now, what you made (sales"
                " minus what the items cost, first in first out) and your paper trades. Holdings"
                " and purchases come from Price Broker Forever; you can also type purchases.")

    def __init__(self, shared, parent=None):
        super().__init__(shared, parent)
        bar = QHBoxLayout()
        bar.addWidget(label("Period:"))
        self.period = QComboBox()
        for days in (7, 30, 90, 365):
            self.period.addItem(f"Last {days} days", days)
        self.period.setCurrentIndex(1)
        self.period.activated.connect(self.refresh)
        bar.addWidget(self.period)
        bar.addStretch(1)
        self.count = label(muted=True)
        bar.addWidget(self.count)
        self.layout_.addLayout(bar)
        self.broker = label(muted=True, wrap=True)
        self.layout_.addWidget(self.broker)
        self.cards = {
            "value": Card("Holdings worth", "Units held x the 24 h price after the auction house"
                          " cut"),
            "unrealized": Card("Not yet made", "What the holdings are worth minus what they"
                               " cost"),
            "realized": Card("Profit made", "Sales after the cut minus the cost of the units"
                             " sold (only items with purchases)"),
            "cash": Card("Cash flow", "Sales after the cut minus lost deposits minus"
                         " purchases"),
            "paper": Card("Paper trades", "Result of the closed paper trades"),
        }
        self.add(card_row(list(self.cards.values())))
        self.tabs = QTabWidget()
        self.holdings = DataTable("pf_holdings", [
            Col("item_id", "Item ID", "id", hidden=True),
            Col("name", "Item", width=210), Col("units", "Units", "num"),
            Col("bags", "Bags", "num"), Col("bank", "Bank", "num"), Col("mail", "Mail", "num"),
            Col("market_name", "Auction house"),
            Col("price", "24 h price", "money", width=120),
            Col("value", "Worth (after cut)", "money", width=130),
            Col("cost", "Cost", "money", width=120),
            Col("unrealized", "Not yet made", "money", width=120),
            Col("updated_at", "Seen", "time"),
        ], self.prefs)
        self.days = DataTable("pf_days", [
            Col("day", "Day"), Col("sales", "Sales (after cut)", "money", width=140),
            Col("deposits", "Lost deposits", "money", width=120),
            Col("bought", "Purchases", "money", width=120),
            Col("cash", "Cash flow", "money", width=130),
        ], self.prefs)
        self.items = DataTable("pf_items", [
            Col("item_id", "Item ID", "id", hidden=True),
            Col("name", "Item", width=210), Col("units", "Units sold", "num"),
            Col("sales", "Sales (after cut)", "money", width=140),
            Col("cost", "Cost (FIFO)", "money", width=120),
            Col("profit", "Profit", "money", width=120), Col("roi", "Return", "signed"),
        ], self.prefs)
        self.paper = DataTable("pf_paper", [
            Col("name", "Item", width=210), Col("market_name", "Auction house"),
            Col("bought_at", "Opened", "time"), Col("quantity", "Units", "num"),
            Col("unit_price", "Buy at", "money", width=115),
            Col("target", "Resell at", "money", width=115),
            Col("sold_at_target", "Market bought at target", "num"),
            Col("ends_at", "Closes", "time"), Col("status", "Status"),
            Col("result", "Result", "money", width=120),
        ], self.prefs, row_menu=lambda _r: [("Delete", lambda r: self._delete_buy(r))])
        self.shopping = DataTable("pf_shopping", [
            Col("name", "Item", width=210), Col("market", "Auction house"),
            Col("max_price", "Most to pay", "money", width=120),
            Col("units", "Units", "num"), Col("resell", "Resell at", "money", width=120),
            Col("added_at", "Added", "time"),
        ], self.prefs, row_menu=lambda _r: [("Remove from the buy list",
                                             lambda r: self._remove_shopping(r))])
        self.buys = DataTable("pf_buys", [
            Col("name", "Item", width=210), Col("bought_at", "When", "time"),
            Col("quantity", "Units", "num"), Col("unit_price", "Price", "money", width=115),
            Col("character", "Character"), Col("source", "From"),
        ], self.prefs, row_menu=lambda _r: [("Delete", lambda r: self._delete_buy(r))])
        self.holdings.set_empty("Nothing saved yet. Price Broker Forever saves your bags (and the"
                                " bank and mailbox when you open them) when you log out or type"
                                " /reload.")
        self.items.set_empty("No sale in the period. Sales come from your mailbox (scanner"
                             " addon); the profit needs the purchases.")
        self.days.set_empty("No sales, deposits or purchases in the period.")
        self.paper.set_empty("No paper trade. In Opportunities, right-click a flip and choose"
                             " Follow on paper: it is checked against what really sold.")
        self.shopping.set_empty("The buy list is empty. In Opportunities, right-click a row and"
                                " choose Add to the buy list.")
        self.buys.set_empty("No purchase recorded. Buy in the Broker Buy tab of the game, or"
                            " record one here or from Opportunities.")
        for table in (self.holdings, self.items, self.paper, self.shopping, self.buys):
            table.activated.connect(lambda r: shared.open_item(r["item_id"], r.get("suffix")))
        shop = QWidget()
        lay = QVBoxLayout(shop)
        lay.setContentsMargins(0, 6, 0, 0)
        lay.addWidget(label("Sent to the Buy tab of Price Broker Forever with the next export."
                            " Add items from Opportunities (right-click a row).", muted=True,
                            wrap=True))
        lay.addWidget(self.shopping, 1)
        buys = QWidget()
        lay = QVBoxLayout(buys)
        lay.setContentsMargins(0, 6, 0, 0)
        add = QPushButton("Record a purchase...")
        add.clicked.connect(self._add_buy)
        row = QHBoxLayout()
        row.addWidget(add)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addWidget(self.buys, 1)
        for widget, title in ((self.holdings, "Holdings"), (self.items, "Profit by item"),
                              (self.days, "Profit by day"), (self.paper, "Paper trades"),
                              (shop, "Buy list"), (buys, "Purchases")):
            self.tabs.addTab(widget, title)
        self.add(self.tabs, 1)

    def refresh(self) -> None:
        days = self.period.currentData() or 30
        self.load_async((self.shared.ctx.market, days), self._load, self._show)

    def _load(self, params):
        market, days = params
        return (self.data.portfolio(market, days), named(self.data.shopping()),
                named(self.data.buys()), self.data.broker_status())

    def _show(self, result) -> None:
        pf, shopping, buys, broker = result
        self.broker.setText(broker)
        s = pf.summary
        money = fmt.format_money
        self.cards["value"].set(money(s.get("value")) if s.get("value") else "–",
                                f"{len(pf.holdings)} items held")
        unreal = s.get("unrealized") if s.get("cost") else None
        self.cards["unrealized"].set(money(unreal) if unreal else "–",
                                     f"cost {money(s.get('cost'))}" if s.get("cost") else
                                     "no purchases recorded",
                                     "green" if (unreal or 0) > 0 else
                                     ("red" if (unreal or 0) < 0 else None))
        self.cards["realized"].set(money(s.get("realized")) if s.get("realized") else "–",
                                   f"sales {money(s.get('sales'))}" if s.get("sales") else
                                   "no sales in the period",
                                   "green" if s.get("realized", 0) > 0 else
                                   ("red" if s.get("realized", 0) < 0 else None))
        self.cards["cash"].set(money(s.get("cash")) if s.get("cash") else "–",
                               f"deposits lost {money(s.get('deposits'))}" if s.get("deposits")
                               else "")
        closed = [p for p in pf.paper if p["status"] != "open"]
        self.cards["paper"].set(money(s.get("paper_result")) if closed else "–",
                                f"{len(closed)} closed, {s.get('paper_open', 0)} open")
        self.holdings.set_rows(pf.holdings)
        self.items.set_rows(pf.items)
        self.days.set_rows(pf.days)
        self.paper.set_rows(pf.paper)
        self.shopping.set_rows(shopping)
        self.buys.set_rows([b for b in buys if not b["paper"]])
        self.count.setText(f"{len(pf.holdings):,} items held  ·  {len(shopping)} on the buy"
                           " list")

    def _delete_buy(self, row) -> None:
        self.shared.store.remove_buy(row["id"])
        self.refresh()

    def _remove_shopping(self, row) -> None:
        self.shared.store.remove_shopping(self.data.region, row["market"], row["item_id"],
                                          row.get("suffix") or "")
        self.refresh()

    def _add_buy(self) -> None:
        row = self.holdings.current() or self.items.current()
        if not row:
            self.count.setText("Select an item in Holdings or Profit by item first, or record"
                               " purchases from Opportunities or the item sheet.")
            return
        if trade(self, dict(row), "buy"):
            self.refresh()

    def main_table(self):
        return self.tabs.currentWidget() if isinstance(self.tabs.currentWidget(), DataTable) \
            else self.shopping
