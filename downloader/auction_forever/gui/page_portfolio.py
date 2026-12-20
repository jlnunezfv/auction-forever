"""Portfolio: what you hold, what you made and your paper trades
(portfolio.py), plus the buy list sent to Price Broker Forever."""

from __future__ import annotations

from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout,
                               QMessageBox, QPushButton, QSpinBox, QTabWidget, QVBoxLayout,
                               QWidget)

from .. import fmt
from .page import Page
from .theme import colors
from .widgets import Card, Col, DataTable, MoneyEdit, card_row, label

FOR_SALE_TEXT = {"yes": "Yes, at or under your limit", "above": "Only above your limit",
                 "no": "Not listed"}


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
    subtitle = ("What you hold and what you made. What your characters hold and what it is worth now, what you made (sales"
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
            Col("characters", "Characters", tip="Who holds it and how many units", width=170),
            Col("bags", "Bags", "num"), Col("bank", "Bank", "num"), Col("mail", "Mail", "num"),
            Col("market_name", "Auction house"),
            Col("price", "24 h price", "money", width=120),
            Col("value", "Worth (after cut)", "money", width=130),
            Col("cost", "Cost", "money", width=120),
            Col("unrealized", "Not yet made", "money", width=120),
            Col("updated_at", "Seen", "time"),
        ], self.prefs, row_menu=lambda _r: [
            ("Add to sell queue (Price Broker)", lambda r: shared.queue_to_sell(
                r["item_id"], r.get("suffix"), r.get("units"), market=r.get("sell_market"))),
            ("Sell (posting assistant)", lambda r: shared.open_item(
                r["item_id"], r.get("suffix"), "assistant"))])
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
            Col("checked", "", "check", "Tick the entries to remove with Remove selected",
                34),
            Col("name", "Item", width=210), Col("market", "Auction house"),
            Col("max_price", "Most to pay", "money", width=120),
            Col("units", "Units", "num"), Col("resell", "Resell at", "money", width=120),
            Col("for_sale_text", "For sale now", tip="At the last download: listed at or"
                " under your limit, only dearer, or not listed at all", width=190),
            Col("min_price_now", "Lowest now", "money", "Lowest price listed at the last"
                " download", 120),
            Col("listed_units", "Listed", "num", "Units listed at the last download"),
            Col("added_at", "Added", "time"),
        ], self.prefs, row_menu=lambda _r: [("Remove from the buy list",
                                             lambda r: self._remove_shopping(r))])
        self.shopping.set_style(self._shopping_style)
        self.shopping.model.checked_changed.connect(self._shopping_buttons)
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
        self.paper.set_empty("No paper trade. In Buy, Flips, right-click a flip and choose"
                             " Follow on paper: it is checked against what really sold.")
        self.shopping.set_empty("The buy list is empty. In Buy, Flips, right-click a row and"
                                " choose Add to the buy list.")
        self.buys.set_empty("No purchase recorded. Buy in the Broker Buy tab of the game, or"
                            " record one here or from Buy, Flips.")
        for table in (self.holdings, self.items, self.paper, self.shopping, self.buys):
            table.activated.connect(lambda r: shared.open_item(r["item_id"], r.get("suffix")))
        shop = QWidget()
        lay = QVBoxLayout(shop)
        lay.setContentsMargins(0, 6, 0, 0)
        lay.addWidget(label("Sent to the Buy tab of Price Broker Forever with the next export."
                            " Add items from Buy, Flips (right-click a row). An entry stays"
                            " here until you remove it, also when its cheap listing is gone:"
                            " tick entries and click Remove selected, or remove the ones not"
                            " for sale. The game shows the change after the next export and"
                            " /reload.", muted=True, wrap=True))
        bar = QHBoxLayout()
        self.shop_buttons = {}
        for key, text, tip, fn in (
                ("all", "Select all", "Tick every entry", lambda: self._check_all(True)),
                ("none", "Select none", "Untick every entry", lambda: self._check_all(False)),
                ("selected", "Remove selected", "Remove the ticked entries",
                 self._remove_checked),
                ("unlisted", "Remove not for sale", "Remove the entries that were not listed"
                 " at all in their auction house at the last download",
                 self._remove_unlisted),
                ("clear", "Clear buy list...", "Remove every entry (asks first)",
                 self._clear_shopping)):
            b = QPushButton(text)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            bar.addWidget(b)
            self.shop_buttons[key] = b
            if key == "none":
                bar.addSpacing(12)
        bar.addStretch(1)
        self.shop_info = label(muted=True)
        bar.addWidget(self.shop_info)
        lay.addLayout(bar)
        lay.addWidget(self.shopping, 1)
        held = QWidget()
        lay = QVBoxLayout(held)
        lay.setContentsMargins(0, 6, 0, 0)
        bar = QHBoxLayout()
        bar.addWidget(label("Character:"))
        self.character = QComboBox()
        self.character.setToolTip("Show only what this character holds (bags, bank and"
                                  " mail). The worth cards follow the choice.")
        self.character.setMinimumContentsLength(14)
        self.character.addItem("All characters", "")
        saved = self.prefs["bags_character"] or ""
        if saved:
            self.character.addItem(saved, saved)
            self.character.setCurrentIndex(1)
        self.character.activated.connect(self._character_chosen)
        bar.addWidget(self.character)
        bar.addStretch(1)
        lay.addLayout(bar)
        lay.addWidget(self.holdings, 1)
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
        for widget, title in ((held, "Holdings"), (self.items, "Profit by item"),
                              (self.days, "Profit by day"), (self.paper, "Paper trades"),
                              (shop, "Buy list"), (buys, "Purchases")):
            self.tabs.addTab(widget, title)
        self.add(self.tabs, 1)

    def refresh(self) -> None:
        days = self.period.currentData() or 30
        character = self.character.currentData() or None
        self.load_async((self.shared.ctx.market, days, character), self._load, self._show)

    def _load(self, params):
        market, days, character = params
        return (self.data.portfolio(market, days, character), named(self.data.shopping()),
                named(self.data.buys()), self.data.broker_status())

    def _character_chosen(self) -> None:
        self.prefs["bags_character"] = self.character.currentData() or ""
        self.refresh()

    def _fill_characters(self, characters: list) -> None:
        """The character list: every character with saved holdings, plus the
        one chosen (kept also when it holds nothing now)."""
        chosen = self.character.currentData() or ""
        names = list(characters)
        if chosen and chosen not in names:
            names.append(chosen)
        self.character.blockSignals(True)
        self.character.clear()
        self.character.addItem("All characters", "")
        for name in names:
            self.character.addItem(name, name)
        self.character.setCurrentIndex(max(self.character.findData(chosen), 0))
        self.character.blockSignals(False)

    def _show(self, result) -> None:
        pf, shopping, buys, broker = result
        self._fill_characters(pf.characters)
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
        for r in shopping:
            r["checked"] = False
            r["for_sale_text"] = FOR_SALE_TEXT[r.get("for_sale") or "no"]
        self.shopping.set_rows(shopping)
        self._shopping_buttons()
        self.buys.set_rows([b for b in buys if not b["paper"]])
        who = self.character.currentData()
        self.count.setText(f"{len(pf.holdings):,} items held" + (f" by {who}" if who else "")
                           + f"  ·  {len(shopping)} on the buy list")

    def _delete_buy(self, row) -> None:
        self.shared.store.remove_buy(row["id"])
        self.refresh()

    def _remove_shopping(self, row) -> None:
        self._remove_entries([row])

    # -- buy list: remove several ------------------------------------------------
    def _shopping_style(self, row):
        c = colors()
        if row.get("for_sale") == "no":
            return None, c.get("muted")
        if row.get("for_sale") == "yes":
            return None, c.get("green")
        return None, None

    def _shopping_buttons(self) -> None:
        rows = self.shopping.rows()
        ticked = len(self.shopping.checked())
        unlisted = sum(1 for r in rows if r.get("for_sale") == "no")
        b = self.shop_buttons
        b["all"].setEnabled(bool(rows))
        b["none"].setEnabled(ticked > 0)
        b["selected"].setEnabled(ticked > 0)
        b["selected"].setText(f"Remove selected ({ticked})" if ticked else "Remove selected")
        b["unlisted"].setEnabled(unlisted > 0)
        b["unlisted"].setText(f"Remove not for sale ({unlisted})" if unlisted
                              else "Remove not for sale")
        b["clear"].setEnabled(bool(rows))

    def _check_all(self, on: bool) -> None:
        self.shopping.set_all_checked(on)

    def _confirm(self, title: str, text: str) -> bool:
        return QMessageBox.question(self, title, text, QMessageBox.Yes | QMessageBox.No,
                                    QMessageBox.No) == QMessageBox.Yes

    def _remove_entries(self, rows: list[dict]) -> None:
        for r in rows:
            self.shared.store.remove_shopping(self.data.region, r["market"], r["item_id"],
                                              r.get("suffix") or "")
        if rows:
            self.shop_info.setText(f"{len(rows)} removed from the buy list.")
        self.refresh()

    def _remove_checked(self) -> None:
        self._remove_entries(self.shopping.checked())

    def _remove_unlisted(self) -> None:
        rows = [r for r in self.shopping.rows() if r.get("for_sale") == "no"]
        if rows and self._confirm(
                "Remove not for sale",
                f"Remove the {len(rows)} entries that were not listed in their auction house"
                " at the last download?\n\nEntries listed above your limit are kept."):
            self._remove_entries(rows)

    def _clear_shopping(self) -> None:
        rows = self.shopping.rows()
        if rows and self._confirm(
                "Clear buy list",
                f"Remove all {len(rows)} entries of the buy list?\n\nThe flips the app finds"
                " by itself are not part of this list and stay in the game's Buy tab."):
            self._remove_entries(rows)

    def _add_buy(self) -> None:
        row = self.holdings.current() or self.items.current()
        if not row:
            self.count.setText("Select an item in Holdings or Profit by item first, or record"
                               " purchases from Buy, Flips or the item sheet.")
            return
        if trade(self, dict(row), "buy"):
            self.refresh()

    def main_table(self):
        current = self.tabs.currentWidget()
        if isinstance(current, DataTable):
            return current
        return self.holdings if self.holdings.parentWidget() is current else self.shopping
