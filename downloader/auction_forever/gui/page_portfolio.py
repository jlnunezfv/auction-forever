"""Portfolio: what you hold, what you made and your paper trades
(portfolio.py), plus the buy list sent to Price Broker Forever."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout,
                               QInputDialog, QMessageBox, QPushButton, QSpinBox, QTabWidget, QVBoxLayout,
                               QWidget)

from .. import buylist, fmt, markets, preview
from .core import region_view, rows_region, rows_stale, saved_text, stale_region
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


@dataclass(frozen=True)
class Acquisition:
    """What is known of the auction house an item was bought in, for "Record
    a purchase" (ECO-F8): `market` with `evidence` "known" (it was bought
    there, unequivocally), "suggested" (only a hint, said as one: `why`) or
    "" with no market (nobody knows: the user must choose)."""
    market: str | None = None
    evidence: str = ""
    why: str = ""


NOT_KNOWN = Acquisition()


def market_choices(data, hint: str | None = None) -> list[str]:
    """The auction houses offered for a purchase: those of the region with
    data, plus the hint; every market when the region has no data yet."""
    found = [m["market"] for m in data.markets()]
    if hint and markets.is_market(hint) and hint not in found:
        found.append(hint)
    if not found:
        found = [markets.key(t, f) for t in markets.SERVER_TYPES for f in markets.FACTIONS]
    return sorted(found, key=markets.order)


SHOP_TEXT = ("Sent to the Buy tab of Price Broker Forever with the next export."
             " Add items from Buy, Flips (right-click a row). An entry stays"
             " here until you remove it, also when its cheap listing is gone:"
             " tick entries and click Remove selected, or remove the ones not"
             " for sale. The game shows the change after the next export and"
             " /reload.")
SHOP_TEXT_PREVIEW = (f"Saved in the app. {preview.NOTHING_SENT} (game sync is disabled), so"
                     " the Buy tab of Price Broker Forever does not change. Add items from"
                     " Buy, Flips (right-click a row). An entry stays here until you remove"
                     " it, also when its cheap listing is gone: tick entries and click Remove"
                     " selected, or remove the ones not for sale.")


def shop_text() -> str:
    """The Shopping list's note: what really happens to the list (delta review
    24-12, P2-2: in preview nothing is sent with an export)."""
    return SHOP_TEXT_PREVIEW if preview.active() else SHOP_TEXT


class TradeDialog(QDialog):
    """Units and prices of a purchase, a paper trade or a buy list entry.
    It always says the region and the auction house written to. For a
    purchase the auction house is chosen here (ECO-F8): preselected only when
    it is known or suggested (the suggestion is labelled as one), otherwise
    OK stays off until one is chosen."""

    def __init__(self, parent, title: str, name: str, units: int = 1, price: int = 0,
                 resell: int = 0, kind: str = "buy", warning: str = "", *,
                 region: str = "", market: str = "", offered: list[str] | None = None,
                 acquisition: Acquisition = NOT_KNOWN):
        super().__init__(parent)
        self.setWindowTitle(title)
        form = QFormLayout(self)
        form.addRow(label(f"<b>{name}</b>"))
        if warning:
            form.addRow(label(warning, wrap=True))
        form.addRow("Region", label((region or "?").upper(), name="TradeRegion"))
        self.market_box: QComboBox | None = None
        self.market_note = label(muted=True, wrap=True, name="TradeMarketNote")
        if kind == "buy":
            box = QComboBox()
            box.setToolTip("The auction house you bought it in: the purchase is recorded"
                           " for this one, whatever auction house the window shows")
            box.addItem("Choose the auction house...", None)
            for m in offered or []:
                box.addItem(markets.long_name(m), m)
            if acquisition.market and acquisition.evidence in ("known", "suggested"):
                box.setCurrentIndex(max(box.findData(acquisition.market), 0))
            self.market_box = box
            form.addRow("Bought in", box)
            if acquisition.evidence == "known" and box.currentData():
                note = f"Bought there: {acquisition.why}." if acquisition.why else ""
            elif acquisition.evidence == "suggested" and box.currentData():
                note = (f"Suggested, not known: {acquisition.why}. Check it: the purchase is"
                        " recorded for the auction house chosen here.")
            else:
                note = ("Where it was bought is not known: choose the auction house you"
                        " bought it in.")
            self.market_note.setText(note)
            form.addRow(self.market_note)
        else:
            form.addRow("Auction house", label(markets.long_name(market) if market else "?",
                                               name="TradeMarket"))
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
        self.ok = buttons.button(QDialogButtonBox.Ok)
        if warning:
            self.ok.setText("Add anyway")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)
        if self.market_box is not None:
            self.market_box.currentIndexChanged.connect(self._market_chosen)
            self._market_chosen()

    def _market_chosen(self) -> None:
        self.ok.setEnabled(self.chosen_market() is not None)

    def chosen_market(self) -> str | None:
        """The auction house chosen for a purchase (None: none chosen yet)."""
        if self.market_box is None:
            return None
        m = self.market_box.currentData()
        return m if m and markets.is_market(m) else None

    def accept(self) -> None:
        if self.market_box is not None and self.chosen_market() is None:
            return   # a purchase needs its auction house
        super().accept()

    def values(self) -> tuple[int, int, int]:
        return self.units.value(), self.price.value(), self.resell.value()


def skip_reason(row: dict) -> str:
    """Why Flips marks this row Skip ("" for a recommended flip or a row that
    is not a flip): adding it is a manual exception (report 45 decision 7)."""
    if row.get("decision") != "Skip":
        return ""
    return str(row.get("flip_why") or "it fails a flip check (see Why not)")


def exception_note(reason: str) -> str:
    """The note kept with a manual exception (my_shopping.note)."""
    return f"Manual exception (added anyway): {reason}"[:500] if reason else ""


def trade(page: Page, row: dict, kind: str, acquisition: Acquisition | None = None) -> bool:
    """Ask and store a purchase ("buy"), a paper trade ("paper") or a buy list
    entry ("shopping") for a row of a flip list.

    The region and the market written to are fixed when the dialog opens and
    shown in it; a region change while it is open writes nothing. A purchase
    is recorded for the auction house chosen in the dialog (ECO-F8), never
    silently for the one the window shows. `acquisition` says what is known
    of it; None: nothing is known, and the auction house the window shows
    is offered only as a labelled suggestion."""
    shared = page.shared
    market = shared.ctx.market
    region = page.data.region
    titles = {"buy": "Record a purchase", "paper": "Paper trade",
              "shopping": "Add to the buy list"}
    units = int(row.get("flip_units") or row.get("vendor_units") or row.get("buy_units") or 1)
    price = int(row.get("flip_max_buy") or row.get("min_price_now") or row.get("buy") or 0)
    resell = int(row.get("flip_resell") or row.get("sell") or row.get("sell_price") or 0)
    skipped = skip_reason(row) if kind == "shopping" else ""
    warning = (f"The app does not recommend this flip: {skipped}<br>Adding it is your own"
               " decision (a manual exception): the reason is kept in the entry's note."
               if skipped else "")
    offered: list[str] = []
    if kind == "buy":
        if acquisition is None:
            acquisition = Acquisition(market, "suggested",
                                      f"the window shows the {markets.long_name(market)}")
        offered = market_choices(page.data, acquisition.market)
    item_id, suffix = row["item_id"], row.get("suffix") or ""
    dialog = TradeDialog(page, titles[kind], row.get("name") or "", units, price, resell, kind,
                         warning, region=region, market=market, offered=offered,
                         acquisition=acquisition or NOT_KNOWN)
    if dialog.exec() != QDialog.Accepted:
        return False
    if page.data.region != region:
        # the region changed while the dialog was open: never written to the
        # other region with the values typed for this one
        shared.status.emit("The region changed while the dialog was open: nothing was"
                           " saved. Open it again.")
        return False
    units, price, resell = dialog.values()
    if kind == "shopping":
        shared.store.add_shopping(region, market, item_id, suffix, price, units or None,
                                  resell or None, note=exception_note(skipped))
    else:
        if kind == "buy":
            market = dialog.chosen_market() or ""
            if not markets.is_market(market):
                return False
        shared.store.add_buy(region, market, item_id, suffix, units, price,
                             paper=kind == "paper", target_price=resell or None)
    return True


def _region_refused(page, region: str | None = None) -> bool:
    """True when the rows shown (holdings, buy list) are not of the active
    region (ECO-F5, ECO-F9): nothing is written, the actions that write go off
    and the page reads the active region. region: the region taken before a
    confirmation box (the rows the user confirmed); default: the region the
    rows shown are stamped with."""
    stale = (rows_stale(page) if region is None
             else stale_region(page.data.region, region))
    if not stale:
        return False
    page._shopping_buttons()
    page.refresh()
    page.shop_info.setText(stale)
    page.count.setText(stale)
    page.shared.status.emit(stale)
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
            ("Add to sell queue (Price Broker)", lambda r: self._queue(r)),
            ("Sell (posting assistant)", lambda r: shared.open_item(
                r["item_id"], r.get("suffix"), "assistant")),
            ("Record a purchase...", lambda r: self._record_purchase(r, "holdings"))])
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
        ], self.prefs, row_menu=lambda _r: [
            ("Record a purchase...", lambda r: self._record_purchase(r, "items"))])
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
            Col("units", "Units", "num"),
            Col("bought", "Bought", "num", "Units bought for this entry, as imported from the"
                " game (an edit keeps them; removing the entry and adding it again starts a"
                " new count)"),
            Col("bought_before", "Bought before", "num", "Units of the same item bought in"
                " the 30 days before this entry was added (an earlier entry or an automatic"
                " flip)"),
            Col("resell", "Resell at", "money", width=120),
            Col("for_sale_text", "For sale now", tip="At the last download: listed at or"
                " under your limit, only dearer, or not listed at all", width=190),
            Col("min_price_now", "Lowest now", "money", "Lowest price listed at the last"
                " download", 120),
            Col("listed_units", "Listed", "num", "Units listed at the last download"),
            Col("added_at", "Added", "time"),
            Col("note", "Note", tip="Your note; a flip that Flips marked Skip and you added"
                " anyway says so here, with the reason (a manual exception)", width=220),
        ], self.prefs, row_menu=lambda _r: [("Remove from the buy list",
                                             lambda r: self._remove_shopping(r))])
        self.shopping.set_style(self._shopping_style)
        self.shopping.model.checked_changed.connect(self._shopping_buttons)
        # PR B1: exactly what the next export sends (buylist.prepared)
        self.prepared = DataTable("pf_prepared", [
            Col("group", "Group", tip="Added by you, For crafting, Flips (automatic), or Held"
                " back (not sent) with the reason", width=150),
            Col("name", "Item", width=210), Col("market", "Auction house"),
            Col("maxPrice", "Most to pay", "money", width=120),
            Col("units", "Units", "num"), Col("resell", "Resell at", "money", width=120),
            Col("reason", "Why held back", width=420),
        ], self.prefs)
        self.prepared.set_empty("Nothing would be sent to the Buy tab of Price Broker Forever"
                                " with the next export.")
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
        # ECO-F8: the Record a purchase button records the item last picked in
        # Holdings or Profit by item (never an older pick of the other table),
        # and only from rows of the region shown. A pick is a row really
        # selected (click, right-click, arrow keys): a keyboard focus entering
        # a table only makes a row "current" without selecting it, which is
        # not a pick (review 1 of #182).
        self._purchase_from: DataTable | None = None
        self._shown_region: str | None = None
        for table in (self.holdings, self.items):
            table.view.selectionModel().selectionChanged.connect(
                lambda *_a, t=table: self._selection_changed(t))
            table.view.pressed.connect(   # a click on the row already selected
                lambda _i, t=table: self._picked_for_purchase(t))
        for table in (self.holdings, self.items, self.paper, self.shopping, self.buys,
                      self.prepared):
            table.activated.connect(lambda r: shared.open_item(r["item_id"], r.get("suffix")))
        shop = QWidget()
        lay = QVBoxLayout(shop)
        lay.setContentsMargins(0, 6, 0, 0)
        lay.addWidget(label(shop_text(), muted=True, wrap=True))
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
        # ECO-F5/F9: the region the rows shown were read for (holdings, buy
        # list; _shown_region, set above, also guards ECO-F8's Record a
        # purchase); their actions write only to it, while it is the active region
        shared.region_changed.connect(self._shopping_buttons)
        bar.addStretch(1)
        self.shop_info = label(muted=True)
        bar.addWidget(self.shop_info)
        lay.addLayout(bar)
        lay.addWidget(self.shopping, 1)
        sent = QWidget()
        lay = QVBoxLayout(sent)
        lay.setContentsMargins(0, 6, 0, 0)
        lay.addWidget(label("What the next export writes for the Buy tab of Price Broker"
                            " Forever (Data.lua), exactly, and what is held back with the"
                            " reason. The game gets it after the next export (Send to addon,"
                            " or by itself after a download) and /reload.", muted=True,
                            wrap=True))
        self.prepared_info = label(muted=True, wrap=True)
        lay.addWidget(self.prepared_info)
        # report 45 B2a (autospend.py): the automatic spending limit and its controls
        self.spend_info = label(muted=True, wrap=True)
        lay.addWidget(self.spend_info)
        bar = QHBoxLayout()
        self.spend_install = QPushButton("Installation for automatic purchases...")
        self.spend_install.setToolTip(
            "Automatic purchases are made only on the one installation chosen here: two"
            " installations could not share the spending limit strictly. A WTF folder copied"
            " to another computer keeps the same installation id: do not buy automatically"
            " from both. None = no automatic purchase. Every change is written to the audit"
            " log.")
        self.spend_install.clicked.connect(self._choose_install)
        self.spend_incident = QPushButton("Gold checked: no automatic purchase lost...")
        self.spend_incident.setToolTip(
            "Gold left a character without a record (the game may have closed before saving a"
            " purchase): automatic purchases are paused until the window has passed. Confirm"
            " here once you checked that it was no automatic purchase.")
        self.spend_incident.clicked.connect(self._ack_incident)
        self.spend_conflicts = QPushButton("Purchase conflicts checked...")
        self.spend_conflicts.setToolTip(
            "A purchase id came from the game twice with different content (a restored or"
            " copied SavedVariables file): automatic purchases are paused. Confirm once you"
            " checked your purchases; the ids stay on record and unacknowledged.")
        self.spend_conflicts.clicked.connect(self._check_conflicts)
        bar.addWidget(self.spend_install)
        bar.addWidget(self.spend_incident)
        bar.addWidget(self.spend_conflicts)
        bar.addStretch(1)
        lay.addLayout(bar)
        self._spend: dict = {}
        lay.addWidget(self.prepared, 1)
        self.buy_tabs = QTabWidget()
        self.buy_tabs.addTab(shop, "Your buy list")
        self.buy_tabs.addTab(sent, "Prepared for addon")
        shop = self.buy_tabs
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
        # ECO-F5/F9: the region is taken here, once; the loader reads it and
        # the rows are stamped with it, so they are always of the region stamped
        region = self.data.region
        self.load_async((self.shared.ctx.market, days, character, region), self._load,
                        lambda result: self._show(result, region))

    def _load(self, params):
        """In a thread: the region taken when the load started (never the one
        active when the thread reads)."""
        market, days, character, region = params
        data = region_view(self.data, region)
        return (data.portfolio(market, days, character), named(data.shopping()),
                named(data.buys()), data.broker_status(),
                data.prepared_for_addon(self.prefs["home_market"] or ""))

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

    def _show(self, result, region: str | None = None) -> None:
        pf, shopping, buys, broker, prepared = result
        self._shown_region = region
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
        # what the rows mean: the market, period and character read (UX-015)
        context = self.table_context(self.loaded_params())
        self.holdings.set_rows(pf.holdings, context=context)
        self.items.set_rows(pf.items, context=context)
        self.days.set_rows(pf.days, context=context)
        self.paper.set_rows(pf.paper, context=context)
        for r in shopping:
            r["checked"] = False
            r["for_sale_text"] = FOR_SALE_TEXT[r.get("for_sale") or "no"]
        # the buy list and the purchases are of every market (each row has its own)
        self.shopping.set_rows(shopping, context=self.table_context(every_market=True))
        self._shopping_buttons()
        self._show_prepared(prepared)
        self.buys.set_rows([b for b in buys if not b["paper"]],
                           context=self.table_context(every_market=True))
        who = self.character.currentData()
        self.count.setText(f"{len(pf.holdings):,} items held" + (f" by {who}" if who else "")
                           + f"  ·  {len(shopping)} on the buy list")

    def _show_prepared(self, prepared: dict) -> None:
        """The Prepared for addon tab (buylist.prepared)."""
        rows = []
        titles = dict(buylist.GROUPS)
        counts = []
        for key, title in buylist.GROUPS:
            group = prepared["groups"].get(key) or []
            counts.append(f"{title}: {len(group)}")
            for r in group:
                rows.append({**r, "item_id": r["itemID"], "group": titles[key],
                             "market": markets.name(r["market"]),
                             "name": (f"{r.get('name') or 'Item ' + str(r['itemID'])}"
                                      + (f" {r['suffix']}" if r.get("suffix") else "")),
                             "reason": r.get("reason") or ""})
        self.prepared.set_rows(rows, context=self.table_context(
            self.prefs["home_market"] or "", every_market=True))
        auto = ("Automatic flips: locked (product owner decision, report 45): none is sent,"
                " whatever the setting says; candidates are listed as held back"
                if prepared.get("locked") else
                "Automatic flips: on (only those that pass every guarantee)"
                if prepared.get("auto") else
                "Automatic flips: off (Settings, Flipping, \"Send clear flips to the Buy tab"
                " by themselves\")")
        at = prepared.get("last_written")
        written = (f"Data.lua last written by the app: {fmt.time_text(at)} (written is not"
                   " loaded: the game reads it at the next /reload)" if at else
                   "The app has not recorded writing Data.lua yet.")
        self.prepared_info.setText("  ·  ".join(counts) + "<br>" + auto + "<br>" + written)
        self._spend = prepared.get("spend") or {}
        self.spend_info.setText(self._spend.get("summary") or "")
        self._spend_buttons()

    # -- automatic spending limit (report 45 B2a) -------------------------------
    # Each of the three buttons writes the state of the region whose rows are
    # shown: the region is taken before any dialog, checked again after it
    # (a reload that ends while a box is open restamps the page) and passed
    # to the store, so a region change never writes one region's spending
    # state to another (RC1 review, conflicts P2-1; ECO-F9).
    def _spend_region(self) -> str | None:
        """The region of the rows shown, or None (refused) when stale."""
        region = rows_region(self)
        if _region_refused(self, region):   # None (no rows read yet) is refused too
            return None
        return region

    def _choose_install(self) -> None:
        from .. import autospend
        region = self._spend_region()
        if region is None:
            return
        before = self._spend.get("install") or ""
        none = "None (no automatic purchase)"
        options = [none] + list(self._spend.get("installs") or [])
        current = options.index(before) if before in options else 0
        choice, ok = QInputDialog.getItem(
            self, "Installation for automatic purchases",
            "Automatic purchases are allowed only on this installation (its id is shown in the"
            " game: /pbf buy).", options, current, False)
        if not ok or _region_refused(self, region):
            return
        install = "" if choice == none else choice
        try:
            self.shared.store.set_auto_install(region, before, install)
        except autospend.NeedsConfirmation as ask:
            if not self._confirm("Allow automatic purchases",
                                 f"Before: {ask.before}\nAfter: {ask.after}\n\nAutomatic"
                                 " purchases will be possible on this installation, within the"
                                 " spending limit (Settings, Flipping). Allow?",
                                 region):
                return
            self.shared.store.set_auto_install(region, before, install, confirmed=True)
        self.refresh()

    def _check_conflicts(self) -> None:
        from .. import autospend
        region = self._spend_region()
        if region is None:
            return
        try:
            self.shared.store.check_auto_conflicts(region)
        except autospend.NeedsConfirmation as ask:
            ids = ", ".join(self._spend.get("conflicts") or [])
            if not self._confirm("Purchase conflicts checked",
                                 f"Purchase ids in conflict: {ids}\n\nBefore: {ask.before}"
                                 f"\nAfter: {ask.after}\n\nConfirm only if you checked these"
                                 " purchases in the game (bags, mail) and in Purchases.",
                                 region):
                return
            self.shared.store.check_auto_conflicts(region, confirmed=True)
        self.refresh()

    def _ack_incident(self) -> None:
        from .. import autospend
        region = self._spend_region()
        if region is None:
            return
        inc = self._spend.get("incident")
        try:
            self.shared.store.ack_auto_incident(region, inc)
        except autospend.NeedsConfirmation as ask:
            if not self._confirm(
                    "Gold checked",
                    f"{fmt.format_money(inc.get('amount'))} left {inc.get('char') or 'a character'}"
                    f" without a record ({fmt.time_text(inc.get('at'))}).\n\nBefore: {ask.before}"
                    f"\nAfter: {ask.after}\n\nConfirm only if you checked that this gold was"
                    " no automatic purchase (mail, bank, a purchase you recorded).",
                    region):
                return
            self.shared.store.ack_auto_incident(region, inc, confirmed=True)
        self.refresh()

    def _spend_buttons(self) -> None:
        """The three spending buttons: off while the rows shown are of another
        region than the active one; otherwise as the state shown allows."""
        if not hasattr(self, "spend_install"):
            return   # still being built
        usable = not rows_stale(self)
        inc = self._spend.get("incident")
        self.spend_install.setEnabled(usable)
        self.spend_incident.setEnabled(usable and bool(inc and not inc.get("acknowledged")
                                                       and not inc.get("over")))
        self.spend_conflicts.setEnabled(usable and bool(self._spend.get("conflicts")))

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

    # -- the region the rows belong to (ECO-F5, ECO-F9) ----------------------------
    def _queue(self, r) -> None:
        """In your bags, Add to sell queue: the row's own market and the
        region its rows were read for (ECO-F5)."""
        if _region_refused(self):
            return   # never queued in another region
        self.shared.queue_to_sell(r["item_id"], r.get("suffix"), r.get("units"),
                                  market=r.get("sell_market"), region=rows_region(self))

    def _shopping_buttons(self) -> None:
        rows = self.shopping.rows()
        ticked = len(self.shopping.checked())
        unlisted = sum(1 for r in rows if r.get("for_sale") == "no")
        b = self.shop_buttons
        b["all"].setEnabled(bool(rows))
        b["none"].setEnabled(ticked > 0)
        # off while the rows shown are of another region than the active one
        usable = not rows_stale(self)
        b["selected"].setEnabled(usable and ticked > 0)
        b["selected"].setText(f"Remove selected ({ticked})" if ticked else "Remove selected")
        b["unlisted"].setEnabled(usable and unlisted > 0)
        b["unlisted"].setText(f"Remove not for sale ({unlisted})" if unlisted
                              else "Remove not for sale")
        b["clear"].setEnabled(usable and bool(rows))
        self._spend_buttons()

    def _check_all(self, on: bool) -> None:
        self.shopping.set_all_checked(on)

    def _confirm(self, title: str, text: str, region: str | None = None) -> bool:
        """Asks; False when the rows are of another region before the box.
        region: the region taken before the action's first dialog; with it
        the answer is also refused when the region changed while the box was
        open (the caller writes only to that region)."""
        if _region_refused(self, region):
            return False   # never asked (nor removed) for rows of another region
        yes = QMessageBox.question(self, title, text, QMessageBox.Yes | QMessageBox.No,
                                   QMessageBox.No) == QMessageBox.Yes
        if yes and region is not None and _region_refused(self, region):
            return False   # changed while the box was open: nothing is written
        return yes

    def _remove_entries(self, rows: list[dict], region: str | None = None) -> None:
        """Removes `rows` from the buy list of `region`: the region taken
        before a confirmation box (default: the stamp of the rows shown). A
        reload that ends while the box is open restamps the page, so the stamp
        is not read again after the box (review 2 P2-1)."""
        if region is None:
            region = rows_region(self)
        if _region_refused(self, region):
            return   # never removed from another region (ECO-F9)
        with self.shared.sync.batch():   # one export for them all (report 45 C1)
            for r in rows:
                self.shared.store.remove_shopping(region, r["market"], r["item_id"],
                                                  r.get("suffix") or "")
        if rows:
            from .. import buylist
            self.shop_info.setText(f"{len(rows)} removed from the buy list."
                                   f" {saved_text(self.shared.store)} "
                                   + buylist.exclusion_note())
        self.refresh()

    def _remove_checked(self) -> None:
        self._remove_entries(self.shopping.checked())

    def _remove_unlisted(self) -> None:
        from .. import buylist
        rows = [r for r in self.shopping.rows() if r.get("for_sale") == "no"]
        region = rows_region(self)   # the region of these rows, before the box
        if rows and self._confirm(
                "Remove not for sale",
                f"Remove the {len(rows)} entries that were not listed in their auction house"
                " at the last download?\n\nEntries listed above your limit are kept.\n\n"
                + buylist.exclusion_note()):
            self._remove_entries(rows, region)

    def _clear_shopping(self) -> None:
        from .. import buylist
        rows = self.shopping.rows()
        region = rows_region(self)   # the region of these rows, before the box
        if rows and self._confirm(
                "Clear buy list",
                f"Remove all {len(rows)} entries of the buy list?\n\n"
                + buylist.exclusion_note()
                + " Buy list, Prepared for addon shows what the next export sends."):
            self._remove_entries(rows, region)

    def _picked_for_purchase(self, table: DataTable) -> None:
        if self._picked_row(table) is not None:
            self._purchase_from = table

    def _selection_changed(self, table: DataTable) -> None:
        if self._picked_row(table) is not None:
            self._purchase_from = table

    @staticmethod
    def _picked_row(table: DataTable) -> dict | None:
        """The row selected (highlighted) in `table`, None when no row or
        several are: never a row that is only current (focus)."""
        rows = {i.row() for i in table.view.selectionModel().selectedRows()}
        if len(rows) != 1:
            return None
        n = rows.pop()
        return table.model.rows[n] if n < len(table.model.rows) else None

    def _add_buy(self) -> None:
        """The Record a purchase button: the item last picked (selected) in
        Holdings or Profit by item."""
        table = self._purchase_from
        row = self._picked_row(table) if table is not None else None
        if not row:
            self.count.setText("Select an item in Holdings or Profit by item first, or record"
                               " purchases from Buy, Flips or the item sheet.")
            return
        self._record_purchase(row, "holdings" if table is self.holdings else "items")

    def _record_purchase(self, row: dict, source: str) -> None:
        """Record a purchase of a Holdings or Profit by item row (ECO-F8). The
        auction house is never assumed: the one where every character holding
        the item is (sell_market) is only a suggestion; otherwise the user
        chooses it in the dialog."""
        if self._shown_region != self.data.region:
            # rows of another region (the region changed in Settings)
            self.count.setText("The region changed: the portfolio is loading again. Pick the"
                               " item again when it shows.")
            self.refresh()
            return
        held_in = row.get("sell_market") if source == "holdings" else None
        if held_in and markets.is_market(held_in):
            acquisition = Acquisition(held_in, "suggested",
                                      "every character holding it is in the"
                                      f" {markets.long_name(held_in)}")
        else:
            acquisition = NOT_KNOWN
        if trade(self, dict(row), "buy", acquisition):
            self.refresh()

    def main_table(self):
        current = self.tabs.currentWidget()
        if current is self.buy_tabs:
            return self.prepared if self.buy_tabs.currentIndex() == 1 else self.shopping
        if isinstance(current, DataTable):
            return current
        return self.holdings if self.holdings.parentWidget() is current else self.shopping
