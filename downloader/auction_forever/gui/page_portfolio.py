"""Portfolio: what you hold, what you made and your paper trades
(portfolio.py), plus the buy list sent to Price Broker Forever."""

from __future__ import annotations

from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout,
                               QMessageBox, QPushButton, QSpinBox, QTabWidget, QVBoxLayout,
                               QWidget)

from .. import buylist, fmt, markets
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


class TradeDialog(QDialog):
    """Units and prices of a purchase, a paper trade or a buy list entry."""

    def __init__(self, parent, title: str, name: str, units: int = 1, price: int = 0,
                 resell: int = 0, kind: str = "buy", warning: str = ""):
        super().__init__(parent)
        self.setWindowTitle(title)
        form = QFormLayout(self)
        form.addRow(label(f"<b>{name}</b>"))
        if warning:
            form.addRow(label(warning, wrap=True))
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
        if warning:
            buttons.button(QDialogButtonBox.Ok).setText("Add anyway")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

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
    skipped = skip_reason(row) if kind == "shopping" else ""
    warning = (f"The app does not recommend this flip: {skipped}<br>Adding it is your own"
               " decision (a manual exception): the reason is kept in the entry's note."
               if skipped else "")
    dialog = TradeDialog(page, titles[kind], row.get("name") or "", units, price, resell, kind,
                         warning)
    if dialog.exec() != QDialog.Accepted:
        return False
    units, price, resell = dialog.values()
    region = page.data.region
    if kind == "shopping":
        shared.store.add_shopping(region, market, row["item_id"], row.get("suffix") or "",
                                  price, units or None, resell or None,
                                  note=exception_note(skipped))
    else:
        shared.store.add_buy(region, market, row["item_id"], row.get("suffix") or "", units,
                             price, paper=kind == "paper", target_price=resell or None)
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
        for table in (self.holdings, self.items, self.paper, self.shopping, self.buys,
                      self.prepared):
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
        # ECO-F5/F9: the region the rows shown were read for (holdings, buy
        # list); their actions write only to it, while it is the active region
        self._shown_region: str | None = None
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
        self.holdings.set_rows(pf.holdings)
        self.items.set_rows(pf.items)
        self.days.set_rows(pf.days)
        self.paper.set_rows(pf.paper)
        for r in shopping:
            r["checked"] = False
            r["for_sale_text"] = FOR_SALE_TEXT[r.get("for_sale") or "no"]
        self.shopping.set_rows(shopping)
        self._shopping_buttons()
        self._show_prepared(prepared)
        self.buys.set_rows([b for b in buys if not b["paper"]])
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
        self.prepared.set_rows(rows)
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

    def _check_all(self, on: bool) -> None:
        self.shopping.set_all_checked(on)

    def _confirm(self, title: str, text: str) -> bool:
        if _region_refused(self):
            return False   # never asked (nor removed) for rows of another region
        return QMessageBox.question(self, title, text, QMessageBox.Yes | QMessageBox.No,
                                    QMessageBox.No) == QMessageBox.Yes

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
        if current is self.buy_tabs:
            return self.prepared if self.buy_tabs.currentIndex() == 1 else self.shopping
        if isinstance(current, DataTable):
            return current
        return self.holdings if self.holdings.parentWidget() is current else self.shopping
