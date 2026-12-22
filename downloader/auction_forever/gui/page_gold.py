"""Gold: the gold of each character and of the account, where it comes from
and where it goes (goldledger.py, from Price Broker Forever's gold ledger)."""

from __future__ import annotations

import time
from datetime import datetime, timedelta

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (QComboBox, QDateEdit, QHBoxLayout, QListWidget, QListWidgetItem,
                               QMenu, QPushButton, QScrollArea, QTabWidget, QToolButton,
                               QVBoxLayout, QWidget, QWidgetAction)

from .. import fmt, goldledger
from .goldcharts import BalanceChart, BarList, FlowChart
from .page import Page
from .widgets import Card, Col, DataTable, card_row, label

TODAY = -3
PERIODS = ((TODAY, "Today"), (1, "Last 24 hours"), (7, "Last 7 days"), (30, "Last 30 days"),
           (90, "Last 90 days"), (365, "Last year"), (-1, "Everything"), (-2, "Custom..."))
BUCKETS = (("", "Automatic"), ("hour", "Per hour"), ("day", "Per day"), ("week", "Per week"))
CLASS_NAMES = {"DEATHKNIGHT": "Death Knight", "DEMONHUNTER": "Demon Hunter"}


def class_name(code: str | None) -> str:
    if not code:
        return ""
    return CLASS_NAMES.get(code, code.capitalize())


class GoldPage(Page):
    key = "gold"
    title = "Gold"
    subtitle = ("The gold of your characters, alone or together. How it changed, where it came"
                " from (loot, quests, auction sales, vendors...) and where it went (repairs,"
                " auction house cut and deposits, purchases, flights...). Recorded by Price"
                " Broker Forever in the game (1.11.0 or newer); WoW saves it at /reload or"
                " logout.")

    def __init__(self, shared, parent=None):
        super().__init__(shared, parent)
        self._report = None
        bar = QHBoxLayout()
        bar.addWidget(label("Period:"))
        self.period = QComboBox()
        for days, text in PERIODS:
            self.period.addItem(text, days)
        self.period.activated.connect(self._period_changed)
        bar.addWidget(self.period)
        today = QDate.currentDate()
        self.date_from = QDateEdit(today.addDays(-30), calendarPopup=True)
        self.date_to = QDateEdit(today, calendarPopup=True)
        for w in (self.date_from, self.date_to):
            w.setDisplayFormat("yyyy-MM-dd")
            w.dateChanged.connect(lambda _d: self.refresh())
        self.date_from_label = label("from")
        self.date_to_label = label("to")
        for w in (self.date_from_label, self.date_from, self.date_to_label, self.date_to):
            bar.addWidget(w)
        bar.addSpacing(10)
        self.chars_button = QToolButton()
        self.chars_button.setPopupMode(QToolButton.InstantPopup)
        self.chars_button.setToolButtonStyle(Qt.ToolButtonTextOnly)
        self.chars_button.setToolTip("Tick the characters to show, alone or together")
        menu = QMenu(self.chars_button)
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(6, 6, 6, 6)
        row = QHBoxLayout()
        for text, on in (("All", True), ("None", False)):
            b = QPushButton(text)
            b.clicked.connect(lambda _c=False, on=on: self._check_all(on))
            row.addWidget(b)
        lay.addLayout(row)
        self.char_list = QListWidget()
        self.char_list.setMinimumWidth(280)
        self.char_list.itemChanged.connect(self._chars_changed)
        lay.addWidget(self.char_list)
        action = QWidgetAction(menu)
        action.setDefaultWidget(box)
        menu.addAction(action)
        self.chars_button.setMenu(menu)
        bar.addWidget(label("Characters:"))
        bar.addWidget(self.chars_button)
        self.realm = QComboBox()
        self.faction = QComboBox()
        for combo, title in ((self.realm, "Realm:"), (self.faction, "Faction:")):
            combo.addItem("All", "")
            combo.activated.connect(lambda _i: self.refresh())
            bar.addWidget(label(title))
            bar.addWidget(combo)
        bar.addWidget(label("Source:"))
        self.source = QComboBox()
        self.source.addItem("All sources", None)
        for group in goldledger.GROUPS:
            codes = [k for k, (_n, g) in goldledger.SOURCES.items() if g == group]
            self.source.addItem(f"{group} (all)", codes)
            for code in codes:
                self.source.addItem(f"    {goldledger.source_name(code)}", [code])
        self.source.setToolTip("Count only these sources (the balances always show all the"
                               " gold)")
        self.source.activated.connect(lambda _i: self.refresh())
        bar.addWidget(self.source)
        bar.addWidget(label("Bars:"))
        self.bucket = QComboBox()
        for code, text in BUCKETS:
            self.bucket.addItem(text, code)
        self.bucket.setToolTip("Size of the chart bars and balance points: per hour, per day,"
                               " per week, or automatic from the length of the period")
        index = self.bucket.findData(self.prefs["gold_bucket"] or "")
        self.bucket.setCurrentIndex(max(0, index))
        self.bucket.activated.connect(self._bucket_changed)
        bar.addWidget(self.bucket)
        bar.addStretch(1)
        self.layout_.addLayout(bar)
        self.info = label(muted=True, wrap=True)
        self.layout_.addWidget(self.info)

        self.cards = {
            "now": Card("Gold now", "The gold of the characters chosen at their last change"),
            "change": Card("Change in the period", "Gold at the end minus gold at the start"
                           " of the period (every source, also transfers and untracked)"),
            "income": Card("Earned", "Every gold that came in (the sources chosen; not"
                           " transfers between your characters)"),
            "expense": Card("Spent", "Every gold that went out (the sources chosen)"),
            "net": Card("Net", "Earned minus spent"),
            "hour": Card("Net per hour played", "Net gold / hours played in the period"
                         " (from login and logout)"),
        }
        self.add(card_row(list(self.cards.values())))

        self.tabs = QTabWidget()
        # Overview: balance and flows
        over = QWidget()
        lay = QVBoxLayout(over)
        lay.setContentsMargins(0, 6, 0, 0)
        self.balance = BalanceChart()
        self.flow = FlowChart()
        lay.addWidget(label("<b>Gold over time</b> (Total dashed; hover for the values)"))
        lay.addWidget(self.balance, 3)
        self.flow_title = label("<b>Earned and spent</b>")
        lay.addWidget(self.flow_title)
        lay.addWidget(self.flow, 2)
        # By source
        self.sources = DataTable("gold_sources", [
            Col("group", "Group", width=120), Col("name", "Source", width=230),
            Col("income", "Earned", "money", width=130),
            Col("expense", "Spent", "money", width=130),
            Col("net", "Net", "money", width=130),
            Col("income_share", "Share of earned", "pct"),
            Col("expense_share", "Share of spent", "pct"),
            Col("count", "Changes", "num"),
        ], self.prefs)
        self.income_bars = BarList("Where the gold comes from", 0)
        self.expense_bars = BarList("Where the gold goes", 1)
        src = QWidget()
        lay = QVBoxLayout(src)
        lay.setContentsMargins(0, 6, 0, 0)
        bars = QHBoxLayout()
        bars.addWidget(self.income_bars, 1)
        bars.addWidget(self.expense_bars, 1)
        lay.addLayout(bars)
        lay.addWidget(self.sources, 1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(src)
        # Characters
        self.chars = DataTable("gold_chars", [
            Col("character", "Character", width=180), Col("class_name", "Class"),
            Col("level", "Level", "num"), Col("realm", "Realm"), Col("faction", "Faction"),
            Col("money", "Gold now", "money", width=130),
            Col("income", "Earned", "money", width=120),
            Col("expense", "Spent", "money", width=120),
            Col("net", "Net", "money", width=120),
            Col("transfers", "Transfers in/out", "money", "Gold received from (+) or sent to"
                " (-) your other characters", 120),
            Col("play_hours", "Hours played", "num"),
            Col("per_hour", "Net per hour", "money", width=120),
            Col("updated_at", "Last seen", "time"),
        ], self.prefs)
        # Items
        item_cols = [
            Col("item_id", "Item ID", "id", hidden=True), Col("name", "Item", width=220),
            Col("units", "Units", "num"), Col("gold", "Gold", "money", width=130),
            Col("each", "Average each", "money", width=120),
            Col("ah", "Auction house", "money", width=120),
            Col("vendor", "Vendor", "money", width=120), Col("times", "Times", "num"),
        ]
        self.sold = DataTable("gold_sold", list(item_cols), self.prefs)
        self.bought = DataTable("gold_bought", list(item_cols), self.prefs)
        items = QWidget()
        lay = QHBoxLayout(items)
        lay.setContentsMargins(0, 6, 0, 0)
        for title, table in (("<b>Sold the most</b> (gold received, before the cut)", self.sold),
                             ("<b>Bought the most</b> (gold paid)", self.bought)):
            col = QVBoxLayout()
            col.addWidget(label(title))
            col.addWidget(table, 1)
            lay.addLayout(col, 1)
        for table in (self.sold, self.bought):
            table.activated.connect(lambda r: shared.open_item(r["item_id"]))
        # Zones
        self.zones = DataTable("gold_zones", [
            Col("zone", "Zone", width=200), Col("gold", "Gold (loot + quests)", "money",
                                                    width=140),
            Col("loot", "Loot", "money", width=120), Col("quest", "Quests", "money", width=120),
            Col("times", "Changes", "num"),
        ], self.prefs)
        # By day
        self.days = DataTable("gold_days", [
            Col("day", "Day"), Col("income", "Earned", "money", width=120),
            Col("expense", "Spent", "money", width=120), Col("net", "Net", "money", width=120),
            Col("farming", "Farming", "money", "Loot and quests", 120),
            Col("auction", "Auction house", "money", "Sales minus cut, deposits and"
                " purchases", 120),
            Col("vendors", "Vendors", "money", "Sales minus purchases and repairs", 120),
            Col("services", "Services", "money", "Flights, training...", 120),
        ], self.prefs)
        # Ledger
        self.ledger = DataTable("gold_ledger", [
            Col("at", "When", "time"), Col("character", "Character", width=160),
            Col("source_name", "Source", width=200),
            Col("amount", "Amount", "money", width=120),
            Col("balance", "Gold after", "money", width=130),
            Col("item_name", "Item", width=180), Col("count", "Units", "num"),
            Col("zone", "Zone"), Col("detail", "Detail", width=180),
        ], self.prefs)
        for table, text in (
                (self.sources, "No gold change in this period."),
                (self.chars, "No character yet. Install Price Broker Forever 1.11.0 or newer"
                             " (Settings, Files and addons), play and type /reload."),
                (self.sold, "No item sold in this period."),
                (self.bought, "No item bought in this period."),
                (self.zones, "No loot or quest gold in this period."),
                (self.days, "No gold change in this period."),
                (self.ledger, "No gold change in this period.")):
            table.set_empty(text)
        for widget, title in ((over, "Overview"), (scroll, "By source"),
                              (self.chars, "Characters"), (items, "Top items"),
                              (self.zones, "Zones"), (self.days, "By day"),
                              (self.ledger, "Ledger")):
            self.tabs.addTab(widget, title)
        self.add(self.tabs, 1)
        self._known: list[dict] = []
        saved = self.prefs["gold_period"] or goldledger.DEFAULT_DAYS
        index = self.period.findData(saved)
        self.period.setCurrentIndex(index if index >= 0 else 2)
        self._show_dates()

    # -- filters ---------------------------------------------------------------
    def _show_dates(self) -> None:
        custom = self.period.currentData() == -2
        for w in (self.date_from_label, self.date_from, self.date_to_label, self.date_to):
            w.setVisible(custom)

    def _period_changed(self) -> None:
        self._show_dates()
        days = self.period.currentData()
        if days and (days > 0 or days == TODAY):
            self.prefs["gold_period"] = days
        self.refresh()

    def _bucket_changed(self) -> None:
        self.prefs["gold_bucket"] = self.bucket.currentData() or ""
        self.refresh()

    def _range(self) -> tuple[int, int]:
        now = int(time.time())
        days = self.period.currentData()
        if days == -2:
            a = self.date_from.date().toPython()
            b = self.date_to.date().toPython()
            start = int(datetime(a.year, a.month, a.day).timestamp())
            end = int((datetime(b.year, b.month, b.day) + timedelta(days=1)).timestamp()) - 1
            return min(start, end), max(start, end)
        if days == TODAY:
            d = datetime.fromtimestamp(now)
            return int(datetime(d.year, d.month, d.day).timestamp()), now
        if days == -1:
            first = [c.get("first_at") for c in self._known if c.get("first_at")]
            return (min(first) if first else now - 30 * 86400), now
        return now - int(days or 30) * 86400, now

    def _chosen(self) -> list[str] | None:
        saved = self.prefs["gold_characters"]
        return list(saved) if isinstance(saved, list) else None

    def _check_all(self, on: bool) -> None:
        self.prefs["gold_characters"] = None if on else []
        self._fill_chars()
        self.refresh()

    def _chars_changed(self, _item) -> None:
        if self._filling:
            return
        chosen = [self.char_list.item(i).data(Qt.UserRole) for i in range(self.char_list.count())
                  if self.char_list.item(i).checkState() == Qt.Checked]
        every = len(chosen) == self.char_list.count()
        self.prefs["gold_characters"] = None if every else chosen
        self._chars_text()
        self.refresh()

    _filling = False

    def _fill_chars(self) -> None:
        chosen = self._chosen()
        self._filling = True
        try:
            self.char_list.clear()
            for c in self._known:
                text = (f"{c['character']}  ·  {class_name(c.get('class'))} {c.get('level') or ''}"
                        f"  ·  {fmt.format_money(c.get('money'))}")
                item = QListWidgetItem(text)
                item.setData(Qt.UserRole, c["character"])
                item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
                on = chosen is None or c["character"] in chosen
                item.setCheckState(Qt.Checked if on else Qt.Unchecked)
                self.char_list.addItem(item)
        finally:
            self._filling = False
        self._chars_text()

    def _chars_text(self) -> None:
        total = self.char_list.count()
        on = sum(1 for i in range(total) if self.char_list.item(i).checkState() == Qt.Checked)
        if not total:
            self.chars_button.setText("none yet")
        elif on == total:
            self.chars_button.setText(f"All ({total})")
        elif on == 1:
            item = next(self.char_list.item(i) for i in range(total)
                        if self.char_list.item(i).checkState() == Qt.Checked)
            self.chars_button.setText(item.data(Qt.UserRole))
        else:
            self.chars_button.setText(f"{on} of {total}")

    def _fill_combo(self, combo: QComboBox, values: list[str]) -> None:
        current = combo.currentData()
        combo.clear()
        combo.addItem("All", "")
        for v in values:
            combo.addItem(v, v)
        index = combo.findData(current)
        combo.setCurrentIndex(index if index >= 0 else 0)

    # -- loading ---------------------------------------------------------------
    def refresh(self) -> None:
        start, end = self._range()
        filters = goldledger.Filters(start=start, end=end, characters=self._chosen(),
                                     sources=self.source.currentData(),
                                     realm=self.realm.currentData() or "",
                                     faction=self.faction.currentData() or "",
                                     bucket=self.bucket.currentData() or "")
        self.load_async(filters, self.data.gold, self._show)

    def _show(self, rep) -> None:
        self._report = rep
        known = [c["character"] for c in self._known]
        if [c["character"] for c in rep.characters] != known or any(
                a.get("money") != b.get("money") for a, b in zip(self._known, rep.characters)):
            self._known = [dict(c) for c in rep.characters]
            self._fill_chars()
        self._fill_combo(self.realm, rep.realms)
        self._fill_combo(self.faction, rep.factions)
        s = rep.summary
        money = fmt.format_money
        chosen = [c for c in rep.characters if c["character"] in rep.selected]
        gold_now = sum(c.get("money") or 0 for c in chosen)
        self.cards["now"].set(money(gold_now) if chosen else "–",
                              f"{len(chosen)} character(s)")
        self.cards["change"].set(money(s["change"]) if chosen else "–",
                                 f"from {money(s['balance_start'])}" if chosen else "",
                                 "green" if s["change"] > 0 else ("red" if s["change"] < 0
                                                                  else None))
        best, worst = s.get("best"), s.get("worst")
        self.cards["income"].set(money(s["income"]) if s["income"] else "–",
                                 f"most from {best['name'].lower()}" if best and best["income"]
                                 else "")
        self.cards["expense"].set(money(s["expense"]) if s["expense"] else "–",
                                  f"most on {worst['name'].lower()}" if worst and
                                  worst["expense"] else "")
        self.cards["net"].set(money(s["net"]) if s["income"] or s["expense"] else "–",
                              f"transfers between your characters {money(s['transfers'])}"
                              if s["transfers"] else "",
                              "green" if s["net"] > 0 else ("red" if s["net"] < 0 else None))
        self.cards["hour"].set(money(int(s["per_hour"])) if s["per_hour"] is not None else "–",
                               f"{s['play_h']:.1f} h played")
        span = {"hour": "per hour", "day": "per day", "week": "per week"}[rep.bucket]
        if not rep.characters:
            self.info.setText("No gold data yet. Install or update Price Broker Forever"
                              " (Settings, Files and addons, 1.11.0 or newer), log in with each"
                              " character and type /reload: from then on every change of gold"
                              " is recorded. /pbf gold in the game shows this session.")
        else:
            self.info.setText(
                f"{len(rep.selected)} of {len(rep.characters)} character(s), {s['rows']:,} gold"
                f" changes in the period. Bars {span}"
                f"{' (too many bars for the size chosen)' if rep.bucket_widened else ''}."
                f" Untracked (changed while the addon was"
                f" off): {money(s['untracked'])}.")
        self.balance.set_data(rep.series)
        self.flow.set_data(rep.buckets, rep.bucket)
        self.flow_title.setText(f"<b>Earned and spent</b> ({span}; hover a bar for the values)")
        income = [s_ for s_ in rep.sources if goldledger.counts(s_["source"])]
        self.income_bars.set_rows(sorted(
            [(r["name"], r["income"], f"{r['name']}: {money(r['income'])}") for r in income],
            key=lambda r: -r[1]))
        self.expense_bars.set_rows(sorted(
            [(r["name"], r["expense"], f"{r['name']}: {money(r['expense'])}") for r in income],
            key=lambda r: -r[1]))
        context = self.table_context(self.loaded_params())   # the filters read (UX-015)
        self.sources.set_rows(rep.sources, context=context)
        rows = []
        for c in rep.characters:
            if c["character"] in rep.selected:
                rows.append({**c, "class_name": class_name(c.get("class"))})
        self.chars.set_rows(rows, context=context)
        self.sold.set_rows(rep.items_sold, context=context)
        self.bought.set_rows(rep.items_bought, context=context)
        self.zones.set_rows(rep.zones, context=context)
        self.days.set_rows(rep.days, context=context)
        self.ledger.set_rows(rep.ledger, context=context)

    def main_table(self):
        w = self.tabs.currentWidget()
        return w if isinstance(w, DataTable) else self.sources
