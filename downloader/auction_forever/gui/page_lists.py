"""Opportunities (flips, vendor flips, between auction houses) and the watchlist."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QFormLayout,
                               QHBoxLayout, QPushButton, QSpinBox, QSplitter, QTabWidget,
                               QVBoxLayout, QWidget)

from .. import flipbudget, fmt
from .core import region_view, saved_text
from .page import Page
from .page_item import AlertDialog
from .page_portfolio import trade
from .theme import colors
from .widgets import Card, Col, DataTable, card_row, label, pro_toggle


def _named(rows: list[dict]) -> list[dict]:
    for r in rows:
        r["name"] = r.get("name") or r.get("wowhead_name") or f"Item {r['item_id']}"
    return rows


class OpportunitiesPage(Page):
    key = "opportunities"
    title = "Opportunities"
    subtitle = ("What to buy now and post again for a profit. Flips: listings well under their fair value that you can post again with a"
                " net profit after the cut and the deposit. Vendor: listings cheaper than a"
                " vendor pays. Between auction houses: buy here, sell in another auction house"
                " of your server type. My flips: the flips you really bought and how they"
                " ended. Right-click a row to add it to the buy list, follow it on paper or"
                " record a purchase. Budget picker (under the Flips list): type your gold and"
                " how fast you want it back, and the best flips for it are picked and"
                " highlighted.")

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
        bar.addWidget(pro_toggle(self.prefs))
        bar.addSpacing(12)
        self.count = label(muted=True)
        bar.addWidget(self.count)
        self.layout_.addLayout(bar)
        self.table = DataTable("flips", [
            Col("decision", "Decision", "decision", "Buy: passes every check now. Skip: fails"
                " one check (Why not says which; near misses only)", 90),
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
            Col("flip_support", "Recent support", tip="Did the resale price sell recently"
                " (sales inferred from the scans)? supported: buyers took the lot's units at"
                " that price or above in the last hours; low_volume: not enough recent volume"
                " at the resale price; low_activity: too little recent activity to judge;"
                " stale: data out of date (Settings, Flipping, Recent support)", width=110),
            Col("flip_support_units", "Bought at resale", "num", "Inferred units bought at"
                " the resale price or above in the recent support window (compare with Buy"
                " units, the lot)", 110),
            Col("flip_recent_median", "Recent sales at", "money", "Median price of the"
                " inferred units bought in the recent support window", 115, pro=True),
            Col("flip_roi", "Return", "signed", "Net profit / cost", pro=True),
            Col("flip_cvar", "Bad case", "money", "Average result of the worst outcomes"
                " (CVaR): what you lose when it goes wrong", 120, pro=True),
            Col("flip_exit_h", "Exit (h)", "hours_dur", "Expected time to sell them all",
                pro=True),
            Col("flip_z", "Signal (z)", "rate", "How far under fair value, in standard"
                " deviations: -2 or less is a real gap", pro=True),
            Col("fair_value", "Fair value", "money", "Price the market comes back to (Kalman"
                " filter of the hourly lowest price)", 120, hidden=True, pro=True),
            Col("half_life_h", "Half-life (h)", "rate", "Hours a gap usually takes to close"
                " half way", hidden=True, pro=True),
            Col("flip_kelly", "Stake", "pct", "Share of your flip capital to put in"
                " (fractional Kelly)", hidden=True, pro=True),
            Col("velocity_per_hour", "Sales / hour", "rate", pro=True),
            Col("grade", "Confidence", pro=True),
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
        self.mine = DataTable("my_flips", [
            Col("item_id", "Item ID", "id", hidden=True),
            Col("name", "Item", width=210), Col("suffix", "Modifier", hidden=True),
            Col("bought_at", "Bought", "time"),
            Col("units", "Units", "num"),
            Col("unit_price", "Paid / unit", "money", "Average unit price paid", 115),
            Col("cost", "Cost", "money", width=120),
            Col("target", "Planned resale", "money", "Resale price planned when bought (Broker"
                " Buy list or Flips)", 115),
            Col("sold", "Sold", "num", "Units sold so far (mailbox)"),
            Col("left", "Left", "num", "Units not sold yet"),
            Col("revenue", "Sales (after cut)", "money", width=130),
            Col("deposits", "Lost deposits", "money", "Deposits of the expired and cancelled"
                " auctions of this flip (the game's mail does not say it: taken from the post"
                " that came back)", 115),
            Col("expiries", "Expired", "num", "Times its auctions came back expired"),
            Col("status_text", "Result", width=130),
            Col("result", "Profit / loss", "money", "Money really in and out so far: sales after"
                " the cut - cost - lost deposits (the units left are not counted)", 125),
            Col("roi", "Return", "signed", "Profit / loss divided by the cost"),
            Col("held_value", "Stock value", "money", "Estimated value of the units left, at"
                " their liquidation value after the cut", 115),
            Col("estimate", "If stock sells", "money", "Profit / loss + stock value: the result"
                " if the units left sell at that value", 125),
            Col("estimate_roi", "Return if sells", "signed", "If stock sells / cost",
                pro=True),
            Col("market_name", "Auction house", hidden=True),
            Col("character", "Character", hidden=True),
            Col("buys", "Purchases", "num", "Purchases grouped into this flip", hidden=True),
            Col("buy_for", "Bought from", tip="The section of the Broker Buy list it was"
                " bought from (Flips or Buy list; purchases for Crafting are not flips and are"
                " left out). Not recorded: imported before the app kept it", width=110),
        ], self.prefs, row_menu=lambda _r: [
            ("Open item sheet", lambda r: self.shared.open_item(r["item_id"], r.get("suffix")))])
        self.mine.set_style(self._mine_style)
        self.mine.set_empty("No flip tried yet. Buy with the Broker Buy tab of Price Broker"
                            " Forever (or record a purchase) and /reload: the purchase shows"
                            " here, and its sales come from your mailbox.")
        self.mine_cards = {
            "attempted": Card("Flips tried", "Real purchases in the period (grouped)"),
            "succeeded": Card("Succeeded", "Every unit sold with a profit"),
            "failed": Card("Failed", "Sold at a loss, or still unsold after the limit in"
                           " Settings, Flipping"),
            "net": Card("Money won / lost", "Profit of the winners plus loss of the failed"
                        " flips (closed flips only; money really in and out, the stock left"
                        " is shown apart)"),
            "profitability": Card("Profitability", "Net result / cost of the closed flips"),
        }
        mine = QWidget()
        lay = QVBoxLayout(mine)
        lay.setContentsMargins(0, 6, 0, 0)
        lay.addWidget(card_row(list(self.mine_cards.values())))
        lay.addWidget(self.mine, 1)
        self.selection = flipbudget.Selection()
        self._picked: set[tuple] = set()
        # The (region, market) the rows shown were read for, and the one of the
        # load in flight (None when none). "Add selected / Add all to the buy
        # list" write only rows of the context shown, and only while it is
        # still the active region and market (_picks_usable).
        self._shown_context: tuple[str, str] | None = None
        self._loading_context: tuple[str, str] | None = None
        shared.context_changed.connect(self._context_check)
        self.flips_tab = QSplitter(Qt.Vertical)
        self.flips_tab.addWidget(self.table)
        self.flips_tab.addWidget(self._budget_panel())
        self.flips_tab.setStretchFactor(0, 3)
        self.flips_tab.setStretchFactor(1, 2)
        self.flips_tab.setSizes([430, 260])
        self.tabs = QTabWidget()
        for table, title in ((self.table, "Flips"), (self.vendor, "Vendor"),
                             (self.between, "Between auction houses")):
            table.activated.connect(lambda r: shared.open_item(r["item_id"], r.get("suffix")))
            self.tabs.addTab(self.flips_tab if table is self.table else table, title)
        self.mine.activated.connect(lambda r: shared.open_item(r["item_id"], r.get("suffix")))
        self.mine_tab = mine
        self.tabs.addTab(mine, "My flips")
        self.tabs.currentChanged.connect(lambda _i: self._count())
        self.add(self.tabs, 1)

    # -- budget picker (flipbudget.py) ------------------------------------------
    def _budget_panel(self) -> QWidget:
        panel = QWidget()
        row = QHBoxLayout(panel)
        row.setContentsMargins(0, 8, 0, 0)
        row.setSpacing(14)
        left = QWidget()
        left.setFixedWidth(270)
        column = QVBoxLayout(left)
        column.setContentsMargins(0, 0, 0, 0)
        form = QFormLayout()
        column.addLayout(form)
        form.addRow(label("<b>Budget picker</b>"))
        self.budget = QSpinBox(maximum=99_999_999, suffix=" g")
        self.budget.setGroupSeparatorShown(True)
        self.budget.setSingleStep(100)
        self.budget.setKeyboardTracking(False)
        self.budget.setSpecialValueText("No budget")
        self.budget.setToolTip("Gold you want to spend on flips now. The flips that make the"
                               " most of it are picked on the right and highlighted in the"
                               " list above.")
        self.budget.setValue(int(self.prefs["flip_budget"] or 0) // 10000)
        self.budget.valueChanged.connect(self._budget_changed)
        form.addRow("Budget", self.budget)
        self.horizon = QComboBox()
        for hours in flipbudget.HORIZONS:
            self.horizon.addItem(f"{hours} hours" if hours else "Any", hours)
        self.horizon.setToolTip("Only flips expected to be sold again within this time (the"
                                " Exit (h) column). Any = no limit.")
        index = self.horizon.findData(int(self.prefs["flip_budget_hours"] or 0))
        self.horizon.setCurrentIndex(index if index >= 0 else self.horizon.count() - 1)
        self.horizon.activated.connect(self._budget_changed)
        form.addRow("Flip time", self.horizon)
        self.pick_info = label(wrap=True)
        column.addWidget(self.pick_info)
        column.addStretch(1)
        row.addWidget(left)
        right = QVBoxLayout()
        right.setSpacing(6)
        self.picks = DataTable("flip_picks", [
            Col("item_id", "Item ID", "id", hidden=True),
            Col("name", "Item", width=210), Col("suffix", "Modifier", hidden=True),
            Col("pick_units", "Buy units", "num", "Units to buy within the budget"),
            Col("flip_max_buy", "Pay at most", "money", "Highest unit price to pay", 115),
            Col("pick_cost", "Cost", "money", "Gold set aside for this flip (a part of a flip"
                " is counted at Pay at most for every unit)", 115),
            Col("flip_resell", "Resell at", "money", "Price to post them again", 115),
            Col("flip_prob", "Sells in time", "pct", "Chance the units sell in time"),
            Col("pick_profit", "Net profit", "money", "Expected profit of the units picked",
                115),
            Col("pick_roi", "Return", "signed", "Net profit / cost"),
            Col("flip_exit_h", "Exit (h)", "hours_dur", "Expected time to sell them all"),
            Col("grade", "Confidence"),
            Col("pick_note", "Note", width=120),
        ], self.prefs, row_menu=self._menu)
        self.picks.view.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.picks.activated.connect(
            lambda r: self.shared.open_item(r["item_id"], r.get("suffix")))
        self.picks.set_empty("Type a budget on the left: the flips that make the most of it"
                             " show here.")
        right.addWidget(self.picks, 1)
        buttons = QHBoxLayout()
        self.add_selected = QPushButton("Add selected to the buy list")
        self.add_selected.setToolTip("Select rows with Ctrl or Shift + click")
        self.add_selected.clicked.connect(lambda: self._add_picks(self.picked_rows()))
        self.add_all = QPushButton("Add all to the buy list", objectName="Primary")
        self.add_all.clicked.connect(lambda: self._add_picks(self.picks.rows()))
        buttons.addWidget(self.add_selected)
        buttons.addWidget(self.add_all)
        buttons.addStretch(1)
        self.pick_done = label(muted=True)
        buttons.addWidget(self.pick_done)
        right.addLayout(buttons)
        row.addLayout(right, 1)
        return panel

    def _budget_changed(self, *_a) -> None:
        budget = self.budget.value() * 10000
        changed = budget != int(self.prefs["flip_budget"] or 0)
        self.prefs["flip_budget"] = budget
        if changed:
            self.shared.settings_changed()   # Data.lua's budget (report 45 C1)
        self.prefs["flip_budget_hours"] = int(self.horizon.currentData() or 0)
        self._pick()

    def _pick(self) -> None:
        """Choose the flips for the budget and mark them in the Flips list."""
        budget = self.budget.value() * 10000
        hours = int(self.horizon.currentData() or 0)
        sel = self.selection = flipbudget.select(self.table.rows(), budget, hours)
        self._picked = sel.keys()
        # the picks of another market or budget are other rows: no selection kept
        self.picks.set_rows(sel.picks, context=self._context(budget, hours))
        self.table.model.restyle()
        self.pick_done.setText("")
        self._enable_add(bool(sel.picks))
        money = fmt.format_money
        if not budget:
            self.picks.set_empty("Type a budget on the left: the flips that make the most of"
                                 " it show here.")
            self.pick_info.setText("")
            return
        within = f" that sell within {hours} hours" if hours else ""
        self.picks.set_empty(f"No flip{within} fits this budget now. Try a longer flip time,"
                             " more gold, or the limits in Settings, Flipping.")
        if not sel.picks:
            self.pick_info.setText(f"0 of {sel.candidates} flips picked.")
            return
        self.pick_info.setText(
            f"<b>{len(sel.picks)}</b> of {sel.candidates} flips picked<br>"
            f"Cost: <b>{money(sel.cost)}</b><br>"
            f"Expected profit: <b>{money(sel.profit)}</b> ({sel.roi:+.0%})<br>"
            f"Budget left: {money(sel.left)}")

    def picked_rows(self) -> list[dict]:
        """The rows selected in the picks table."""
        rows = self.picks.rows()
        chosen = sorted({i.row() for i in self.picks.view.selectionModel().selectedRows()})
        return [rows[i] for i in chosen if i < len(rows)]

    # -- the context the picks belong to ------------------------------------------
    def _active_context(self) -> tuple[str, str]:
        return self.data.region, self.shared.ctx.market

    def _picks_usable(self) -> bool:
        """True when the rows shown were read for the active region and market
        and no load of another region or market is in flight."""
        shown = self._shown_context
        return (shown is not None and shown == self._active_context()
                and self._loading_context in (None, shown))

    def _enable_add(self, has_picks: bool) -> None:
        usable = has_picks and self._picks_usable()
        for b in (self.add_selected, self.add_all):
            b.setEnabled(usable)

    def _invalidate_picks(self) -> None:
        """The rows shown are not of the active region and market (a reload is
        in flight, or failed): no earlier selection is kept and nothing can be
        added until the rows of the active context show."""
        self.picks.view.clearSelection()
        self._enable_add(False)
        if self._shown_context is None:
            return   # the first load: nothing shown yet
        self.pick_done.setText("Showing the flips of another auction house or region: wait"
                               " for the list to load, then pick again.")

    def _context_check(self) -> None:
        if not self._picks_usable():
            self._invalidate_picks()

    def _refused(self) -> bool:
        """True when an action must not write from the rows shown, because
        they are not of the active region and market. Then nothing is written,
        the add buttons go off and the selection is dropped. A region change
        made with no reload (Settings reloaded or imported) starts the reload
        of the new region here: no other load would come."""
        if self._picks_usable():
            return False
        self._invalidate_picks()
        shown, active = self._shown_context, self._active_context()
        if (self._loading_context is None and shown is not None
                and shown[0] != active[0]):
            self.refresh()
            self.pick_done.setText("The region changed: the flips are loading again for the"
                                   " new region. Pick again when they show.")
        return True

    def _add_picks(self, rows: list[dict]) -> None:
        if self._refused():
            return   # never written for another market or region
        shown = self.picks.rows()
        if any(not any(r is s for s in shown) for r in rows):
            # rows that are not those of the picks table shown (only a
            # programmatic caller can pass them): nothing is written
            self.pick_done.setText("Pick rows of the table shown, then add them again.")
            return
        if not rows:
            self.pick_done.setText("Select one or more rows first.")
            return
        region, market = self._shown_context
        with self.shared.sync.batch():   # one export for them all (report 45 C1)
            for r in rows:
                self.shared.store.add_shopping(region, market, r["item_id"],
                                               r.get("suffix") or "", int(r["flip_max_buy"]),
                                               int(r["pick_units"]),
                                               int(r["flip_resell"]) if r.get("flip_resell")
                                               else None, note="budget picker")
        self.shared.mark_dirty("portfolio")
        self.pick_done.setText(f"{len(rows)} added to the buy list (Buy, Buy list)."
                               f" {saved_text(self.shared.store)}")

    def _style(self, row):
        c = colors()
        if flipbudget.flip_key(row) in self._picked:
            return c["pick_bg"], None
        if row.get("flip_ok"):
            return None, None
        return None, c.get("muted")

    def _mine_style(self, row):
        c = colors()
        tone = {"profit": "green", "loss": "red", "unsold": "red"}.get(row.get("status"))
        return (None, c.get(tone)) if tone else (None, None)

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
        # the row menus of Flips, Vendor, Between and the budget picks: their
        # rows come from the same load as the picks (_shown_context)
        if self._refused():
            self.count.setText("Showing the flips of another auction house or region:"
                               " wait for the list to load, then try again.")
            return
        if trade(self, row, kind):
            self.shared.mark_dirty("portfolio")
            self.count.setText({"shopping": "Added to the buy list (Buy, Buy list).",
                                "paper": "Paper trade opened (Results, Profit, Paper trades).",
                                "buy": "Purchase recorded (Buy, Buy list, Purchases)."}[kind])

    def _near_changed(self) -> None:
        self.prefs["flips_near"] = self.near.isChecked()
        self.refresh()

    def refresh(self) -> None:
        grades = tuple(g for g, box in self.grades.items() if box.isChecked()) or ("A",)
        context = self._active_context()
        self._loading_context = context
        if context != self._shown_context:
            self._invalidate_picks()
        # the loader reads the region stamped here (context), not the active
        # one when it runs: the rows shown are always of the context they are
        # stamped with, also after eu -> us -> eu during one load (review 2, P2-2)
        self.load_async((self.shared.ctx, grades, self.near.isChecked(), context[0]),
                        self._load, lambda result: self._show(result, context),
                        on_error=self._load_failed)

    def _load_failed(self, _message: str) -> None:
        # the rows shown stay those of the last load that showed
        self._loading_context = None
        self._context_check()

    def _load(self, params):
        ctx, grades, near, region = params
        data = region_view(self.data, region)   # reads `region` only
        return (_named(data.opportunities(ctx, grades=grades, near=near)),
                _named(data.vendor_flips(ctx)), _named(data.spreads(ctx)),
                data.flip_results(ctx.market))

    def _show(self, result, context: tuple[str, str] | None = None) -> None:
        flips, vendor, between, mine = result
        self._shown_context = context
        self._loading_context = None
        for r in flips:
            r["decision"] = "Buy" if r.get("flip_ok") else "Skip"
        context = self._context()
        self.table.set_rows(flips, context=context)
        self._pick()
        self.vendor.set_rows(vendor, context=context)
        self.between.set_rows(between, context=context)
        self.mine.set_rows(mine.flips, context=context)
        self._show_mine(mine.summary)
        self._count()

    def _context(self, *extra):
        """What the rows shown mean (DataTable.set_rows): the region, market
        and filters they were read for, plus `extra`. None before the first
        load (then nothing is kept)."""
        params = self.loaded_params()
        return None if params is None else self.table_context(params, *extra)

    def _show_mine(self, s: dict) -> None:
        money = fmt.format_money
        cards = self.mine_cards
        days = s.get("days")
        cards["attempted"].set(f"{s.get('attempted', 0):,}",
                               f"{s.get('pending', 0)} pending"
                               + (f" ({money(s['pending_cost'])} in play)"
                                  if s.get("pending_cost") else "")
                               + (f" · last {days} days" if days else " · all time"))
        rate = s.get("success_rate")
        cards["succeeded"].set(f"{s.get('succeeded', 0):,}",
                               f"{rate:.0%} of the closed flips" if rate is not None else
                               "none closed yet", "green" if s.get("succeeded") else None)
        cards["failed"].set(f"{s.get('failed', 0):,}",
                            f"{s.get('sold_at_loss', 0)} sold at a loss,"
                            f" {s.get('unsold', 0)} unsold",
                            "red" if s.get("failed") else None)
        net = s.get("net") or 0
        closed = s.get("closed")
        cards["net"].set(money(net) if closed else "–",
                         f"won {money(s.get('won') or 0)} · lost {money(-(s.get('lost') or 0))}"
                         + (f" · {money(s['stock_value'])} in stock"
                            if s.get("stock_value") else "")
                         if closed else "",
                         "green" if net > 0 else ("red" if net < 0 else None))
        prof = s.get("profitability")
        cards["profitability"].set(f"{prof:+.1%}" if prof is not None else "–",
                                   f"on {money(s.get('cost'))} invested" if closed else "",
                                   "green" if (prof or 0) > 0 else
                                   ("red" if (prof or 0) < 0 else None))

    def _count(self) -> None:
        table = self.tabs.currentWidget()
        if table is self.flips_tab:
            table = self.table
        if table is self.mine_tab:
            self.count.setText(f"{len(self.mine.rows()):,} flips tried  ·  green = succeeded,"
                               " red = failed")
            return
        rows = table.rows() if table is not None else []
        extra = ""
        if table is self.table:
            ok = sum(1 for r in rows if r.get("flip_ok"))
            extra = f" ({ok} pass every check)"
            if self._picked:
                extra += f"  ·  {len(self._picked)} highlighted = picked for your budget"
        self.count.setText(f"{len(rows):,} items{extra}  ·  {self.shared.context_text()}")

    def main_table(self):
        widget = self.tabs.currentWidget()
        if widget is self.flips_tab:
            return self.table
        return widget if isinstance(widget, DataTable) else self.mine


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
        self.table.set_rows(rows, context=self.table_context(channel=None))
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
