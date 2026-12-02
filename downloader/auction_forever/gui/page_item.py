"""Item sheet: everything about one item in the chosen auction house.

Selling statistics, price and sales chart, the order book now with the
expected sales bands, the posting assistant, the factions side by side and
the watchlist / alert of the item.
"""

from __future__ import annotations

import sqlite3
import time
import webbrowser

from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
                               QFormLayout, QHBoxLayout, QPushButton, QSpinBox, QTabWidget,
                               QVBoxLayout, QWidget)

from .. import fmt, markets, pricing, wowhead
from ..dashboard_data import BOOK_HORIZONS, sells_within
from .page import Page
from .theme import colors
from .item_analysis import AnalysisTab
from .widgets import Card, Chart, Col, DataTable, card_row, label

CHART_RANGES = (("Last 24 hours", 1), ("Last 7 days", 7), ("Last 30 days", 30),
                ("Last 90 days", 90))
# Compare: the three auction houses of the server type shown.
SCOPES = (("alliance", "Alliance"), ("horde", "Horde"), ("neutral", "Neutral"))


def band_index(text: str) -> int | None:
    """Which sales band (BOOK_HORIZONS) a sells_within text falls in."""
    for i, (_h, name, _c) in enumerate(BOOK_HORIZONS):
        if text in (name, f"part in {name}"):
            return i
    return None


def book_rows(book: list[dict], velocity: float | None) -> list[dict]:
    """Adds units cheaper, units up to here and when they sell to book_now rows."""
    rows, cumulative = [], 0
    for r in book:
        price, qty = r["unit_price"], r["quantity"] or 0
        cheaper = sum(x["quantity"] or 0 for x in book
                      if x["unit_price"] is not None and price is not None
                      and x["unit_price"] < price)
        cumulative += qty
        rows.append(dict(r, cheaper=cheaper, cumulative=cumulative,
                         sells=sells_within(cheaper, cumulative, velocity)))
    return rows


class AlertDialog(QDialog):
    def __init__(self, parent, name: str, price: int | None, below: float | None):
        super().__init__(parent)
        self.setWindowTitle(f"Price alert: {name}")
        form = QFormLayout(self)
        self.price = QDoubleSpinBox(decimals=4, maximum=10_000_000, suffix=" g")
        self.price.setValue((price or 0) / 10000)
        self.price.setSpecialValueText("off")
        self.price.setToolTip("Alert when the lowest price listed is this or less (0 = off)")
        self.below = QSpinBox(maximum=95, suffix=" %")
        self.below.setValue(int(round((below or 0) * 100)))
        self.below.setSpecialValueText("off")
        self.below.setToolTip("Alert when the lowest price is this much below its usual"
                              " lowest price (0 = off)")
        form.addRow("Lowest price at or below", self.price)
        form.addRow("or this much below its usual price", self.below)
        form.addRow(label("Checked after every download, in the auction house chosen at"
                          " the top. The alert shows on Home and as a notification.",
                          muted=True, wrap=True))
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def values(self) -> tuple[int | None, float | None]:
        price = int(round(self.price.value() * 10000)) or None
        below = self.below.value() / 100 or None
        return price, below


class ItemPage(Page):
    key = "item"
    title = "Item"

    def __init__(self, shared, parent=None):
        super().__init__(shared, parent)
        self.item_id: int | None = None
        self.suffix: str | None = None
        self.info: dict = {}
        self.stats: dict | None = None
        self.book: list[dict] = []
        self.velocity: float | None = None
        self._lookups: set[int] = set()

        self.back = QPushButton("← Back")
        self.back.setToolTip("Back to the previous page (Alt+Left)")
        self.back.clicked.connect(lambda: shared.window and shared.window.back())
        self.layout_.itemAt(0).layout().insertWidget(0, self.back)  # before the title
        self.modifier = QComboBox()
        self.modifier.setToolTip("Modifier (suffix) of the item, like \"of the Bear\"")
        self.modifier.currentIndexChanged.connect(self._modifier_changed)
        self.follow = QPushButton("☆ Follow", checkable=True)
        self.follow.setToolTip("Add the item to the watchlist")
        self.follow.clicked.connect(self._toggle_follow)
        self.alert_button = QPushButton("Alert...")
        self.alert_button.clicked.connect(self._edit_alert)
        wh = QPushButton("Open on Wowhead")
        wh.clicked.connect(lambda: self.item_id and webbrowser.open(
            wowhead.item_url(self.item_id)))
        for w in (self.modifier, self.follow, self.alert_button, wh):
            self.head_right.addWidget(w)
        self.sub = label(muted=True)
        self.add(self.sub)

        self.cards = {
            "max_price": Card("Max price", "The most to ask so it most likely sells in 8 hours"),
            "floor_price": Card("Min price", "Below this you sell cheaper than 3 of 4 buyers"
                                " paid"),
            "min_price_now": Card("Lowest now", "Lowest unit price listed now"),
            "velocity_per_hour": Card("Sales / hour", "Units bought per hour"),
            "sell_prob_8h": Card("Sells in 8 h", "Chance that a unit at the max price sells"
                                 " within 8 hours"),
            "trend_3d_vs_14d": Card("Trend", "Median sale price of 3 days against 14 days"),
        }
        self.add(card_row(list(self.cards.values())))

        self.tabs = QTabWidget()
        self.add(self.tabs, 1)
        self.analysis = AnalysisTab(self)
        self.tabs.addTab(self.analysis, "Analysis")
        self.tabs.addTab(self._assistant_tab(), "Sell")
        self.tabs.setTabToolTip(1, "Posting assistant: the price to post at for the units"
                                   " and time you choose")
        self.tabs.addTab(self._book_tab(), "Order book")
        self.tabs.addTab(self._chart_tab(), "Price chart")
        self.tabs.addTab(self._compare_tab(), "Compare auction houses")
        self.tabs.addTab(self._stats_tab(), "All statistics")
        self.tabs.currentChanged.connect(lambda _i: self._fill_tab())
        shared.data_changed.connect(self._names_maybe_changed)

    # -- tabs ---------------------------------------------------------------
    def _chart_tab(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        bar = QHBoxLayout()
        self.range = QComboBox()
        for text, days in CHART_RANGES:
            self.range.addItem(text, days)
        days = self.prefs["chart_days"]
        self.range.setCurrentIndex(max(0, [d for _t, d in CHART_RANGES].index(days)
                                       if days in [d for _t, d in CHART_RANGES] else 1))
        self.range.currentIndexChanged.connect(self._range_changed)
        bar.addWidget(self.range)
        self.chart_note = label(muted=True)
        bar.addWidget(self.chart_note, 1)
        layout.addLayout(bar)
        self.chart = Chart()
        layout.addWidget(self.chart, 1)
        return w

    def _book_tab(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        self.book_note = label(muted=True, wrap=True)
        layout.addWidget(self.book_note)
        self.book_table = DataTable("book", [
            Col("auction_id", "Auction ID", "num", hidden=True),
            Col("suffix", "Modifier"),
            Col("quantity", "Units", "num"),
            Col("unit_price", "Unit price", "money", width=130),
            Col("total", "Total", "money", width=130),
            Col("cheaper", "Cheaper units", "num", "Units listed at a lower price: they are"
                " bought before this auction"),
            Col("cumulative", "Units up to here", "num", "Units of this and every cheaper"
                " auction"),
            Col("sells", "Sells within", tip="When buyers are expected to reach this auction,"
                " at the item's sales per hour"),
            Col("time_left", "Time left", width=95),
            Col("seller", "Seller", tip="Seller seen by the in-game scanner addon for this"
                " auction (empty = not matched with an in-game scan)", width=120),
            Col("first_seen", "Listed since", "time", width=130),
        ], self.prefs)
        self.book_table.set_style(self._book_style)
        layout.addWidget(self.book_table, 1)
        return w

    def _assistant_tab(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        form = QHBoxLayout()
        form.addWidget(label("I want to sell"))
        self.qty = QSpinBox(minimum=1, maximum=1_000_000, value=1, suffix=" units")
        self.qty.valueChanged.connect(self._fill_assistant)
        form.addWidget(self.qty)
        form.addWidget(label("within"))
        self.horizon = QComboBox()
        for h in pricing.HORIZONS:
            self.horizon.addItem(f"{h} hours" if h > 1 else "1 hour", h)
        hours = self.prefs["assistant_hours"]
        self.horizon.setCurrentIndex(pricing.HORIZONS.index(hours)
                                     if hours in pricing.HORIZONS else 2)
        self.horizon.currentIndexChanged.connect(self._horizon_changed)
        form.addWidget(self.horizon)
        form.addStretch(1)
        layout.addLayout(form)
        self.suggest_price = label(name="Big")
        layout.addWidget(self.suggest_price)
        self.suggest_text = label(wrap=True)
        layout.addWidget(self.suggest_text)
        self.suggest_notes = label(wrap=True, name="Notice")
        layout.addWidget(self.suggest_notes)
        layout.addWidget(label("For every time limit:", muted=True))
        self.assist_table = DataTable("assistant", [
            Col("horizon", "Sell within"),
            Col("price", "Price per unit", "money", width=140),
            Col("total", "Stack total", "money", width=140),
            Col("ahead", "Units cheaper", "num"),
            Col("hours", "Expected time", "dur"),
        ], self.prefs)
        layout.addWidget(self.assist_table, 1)
        layout.addWidget(label("Buyers take the cheapest units first. With the sales per hour"
                               " of the item, the assistant picks the highest price (1 copper"
                               " under an existing price) at which the units listed cheaper"
                               " plus yours are bought in time, never above the max price.",
                               muted=True, wrap=True))
        return w

    def _compare_tab(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        self.compare_note = label(wrap=True)
        layout.addWidget(self.compare_note)
        self.compare_table = DataTable("compare", [Col("title", "Statistic", width=170)] + [
            Col(key, name, width=150) for key, name in SCOPES], self.prefs)
        layout.addWidget(self.compare_table, 1)
        return w

    def _stats_tab(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        self.stats_table = DataTable("stats", [
            Col("title", "Statistic", width=170), Col("value", "Value", width=170),
            Col("tip", "What it means", width=420)], self.prefs)
        layout.addWidget(self.stats_table, 1)
        return w

    # -- loading ------------------------------------------------------------
    def show_item(self, item_id: int, suffix: str | None = None, tab: str | None = None) -> None:
        self.item_id = item_id
        self.info = self.data.item_info(item_id)
        self.modifier.blockSignals(True)
        self.modifier.clear()
        suffixes = self.info.get("suffixes") or []
        if suffixes:
            self.modifier.addItem("All modifiers", None)
            self.modifier.addItem("No modifier", "")
            for s in suffixes:
                self.modifier.addItem(s, s)
            index = self.modifier.findData(suffix) if suffix else 0
            self.modifier.setCurrentIndex(max(0, index))
        else:
            self.modifier.addItem("No modifier", "")
        self.modifier.setVisible(bool(suffixes))
        self.modifier.blockSignals(False)
        self.suffix = self.modifier.currentData()
        tabs = {"analysis": 0, "assistant": 1, "book": 2, "chart": 3, "compare": 4, "stats": 5}
        if tab in tabs:
            # filled by refresh() below, once the data of the new item is read
            self.tabs.blockSignals(True)
            self.tabs.setCurrentIndex(tabs[tab])
            self.tabs.blockSignals(False)
        self.refresh()
        if self.info.get("wowhead_name") is None:
            self._lookup_wowhead(item_id)

    def _lookup_wowhead(self, item_id: int) -> None:
        if item_id in self._lookups:
            return
        self._lookups.add(item_id)
        db_path = self.data.db_path

        def work():
            try:
                name = wowhead.fetch_name(item_id)
                wowhead.save_name(db_path, item_id, name or wowhead.NOT_FOUND)
                return name
            except (OSError, sqlite3.Error):
                return None

        def done(name):
            if name and self.item_id == item_id:
                self.info = self.data.item_info(item_id)
                self._fill_head()

        self.shared.background(work, done, "wowhead-name")

    def _names_maybe_changed(self) -> None:
        if self.item_id is not None and self.isVisible():
            self.info = self.data.item_info(self.item_id)

    def _modifier_changed(self) -> None:
        self.suffix = self.modifier.currentData()
        self.refresh()

    def refresh(self) -> None:
        """Reads the item in the background (a busy item has thousands of
        auctions in big houses), then fills the cards and the tab shown."""
        if self.item_id is None:
            return
        self._loaded = set()
        self._fill_head()
        ctx = self.shared.ctx
        data = self.data

        def load(p):
            item_id, suffix, ctx = p
            return (data.kpis(item_id, suffix or "", ctx.scope),
                    data.velocity(item_id, ctx, suffix), data.book_now(item_id, ctx, suffix))

        self.load_async((self.item_id, self.suffix, ctx), load, self._show_loaded, "item")

    def _show_loaded(self, result) -> None:
        self.stats, self.velocity, self.book = result
        self._fill_cards()
        self._loaded = set()
        self._fill_tab()

    def _fill_head(self) -> None:
        name = self.data.display_name(self.info)
        if self.suffix:
            name = f"{name} {self.suffix}"
        self.title_label.setText(name)
        other = self.info.get("wowhead_name") if self.data.name_source == "blizzard" else \
            self.info.get("name")
        parts = [f"Item {self.item_id}"]
        if self.info.get("quality"):
            parts.append(self.info["quality"].title())
        if other and other != self.data.display_name(self.info):
            parts.append(f"also called “{other}”")
        parts.append(f"in {self.shared.context_text()}")
        if self.suffix is None and self.info.get("suffixes"):
            parts.append("all modifiers together")
        self.sub.setText("  ·  ".join(parts))
        watched = self.data.watched(self.item_id, self.suffix or "")
        self.follow.setChecked(watched is not None)
        self.follow.setText("★ Following" if watched else "☆ Follow")
        alert = watched and (watched.get("alert_price") or watched.get("alert_below_normal"))
        self.alert_button.setText("Alert: on" if alert else "Alert...")

    def _fill_cards(self) -> None:
        k = self.stats or {}
        c = self.cards
        c["max_price"].set(fmt.format_money(k.get("max_price")),
                           f"confidence {k['grade']}" if k.get("grade") else "no statistics yet")
        c["floor_price"].set(fmt.format_money(k.get("floor_price")),
                             f"median sale {fmt.format_money(k.get('p50'))}" if k.get("p50")
                             else "")
        vs = k.get("price_vs_normal")
        tone = "green" if vs is not None and vs <= -0.15 else (
            "red" if vs is not None and vs >= 0.25 else None)
        low = k.get("min_price_now") or (min((r["unit_price"] for r in self.book
                                              if r["unit_price"]), default=None))
        c["min_price_now"].set(fmt.format_money(low),
                               f"{fmt.pct(vs, signed=True)} vs usual" if vs is not None else "",
                               tone)
        v = self.velocity
        days = k.get("days_of_supply")
        c["velocity_per_hour"].set(
            fmt.kpi_text("rate", v) if v is not None else "",
            f"{fmt.kpi_text('days', days, v)} days of stock" if days is not None else "")
        prob = k.get("sell_prob_8h")
        c["sell_prob_8h"].set(fmt.pct(prob), f"in 24 h: {fmt.pct(k.get('sell_prob_24h'))}"
                              if k.get("sell_prob_24h") is not None else "",
                              "green" if prob and prob >= 0.6 else None)
        trend = k.get("trend_3d_vs_14d")
        c["trend_3d_vs_14d"].set(fmt.trend(trend), "price going up" if trend and trend > 0.15
                                 else "price going down" if trend and trend < -0.15 else "",
                                 "green" if trend and trend > 0.15 else (
                                     "red" if trend and trend < -0.15 else None))

    def _fill_tab(self) -> None:
        if self.item_id is None:
            return
        i = self.tabs.currentIndex()
        if i in getattr(self, "_loaded", set()):
            return
        self._loaded.add(i)
        [self._fill_analysis, self._fill_assistant, self._fill_book, self._fill_chart,
         self._fill_compare, self._fill_stats][i]()

    # -- analysis -----------------------------------------------------------
    def _fill_analysis(self, keep_market: bool = False) -> None:
        if self.item_id is None:
            return
        if keep_market and self.analysis.current_market():
            market = self.analysis.current_market()
        else:
            market = self.shared.ctx.market
        self.analysis.fill_markets(self.data.markets(), market)
        params = (self.item_id, self.suffix or "", market)
        self.load_async(params, lambda p: self.data.item_analysis(*p),
                        self.analysis.set_result, "analysis", channel="analysis")

    # -- chart --------------------------------------------------------------
    def _range_changed(self) -> None:
        self.prefs["chart_days"] = self.range.currentData()
        self._fill_chart()

    def _fill_chart(self) -> None:
        days = self.range.currentData()
        daily = days > 7
        since = int(time.time()) - days * 86400
        # the history is kept with the time of the data; start from the latest
        latest = self.data.latest_totals()[0]
        if latest and latest < time.time() - 86400:
            since = latest - days * 86400
        ctx = self.shared.ctx
        prices = self.data.price_history(self.item_id, ctx, since, daily)
        sales = self.data.sales_history(self.item_id, ctx, since, daily)
        self.chart.set_data(
            [("Lowest price", [(r["t"], r["min_price"]) for r in prices]),
             ("Median price", [(r["t"], r["median_price"]) for r in prices])],
            ("Units sold (estimated)", [(r["t"], r["sold"] or 0) for r in sales]),
            86400 if daily else 3600,
            "No price history for this period yet.")
        sold = sum(r["sold"] or 0 for r in sales)
        self.chart_note.setText(
            f"{'Daily' if daily else 'Hourly'} values in {self.shared.context_text()}, all"
            f" modifiers  ·  {sold:,} units sold in the period (estimated)")

    # -- order book ---------------------------------------------------------
    def _book_style(self, row):
        band = band_index(row.get("sells", ""))
        if band is None:
            return None, None
        return colors()["bands"][band], None

    def _fill_book(self) -> None:
        rows = book_rows(self.book, self.velocity)
        self.book_table.set_rows(rows)
        units = sum(r["quantity"] or 0 for r in self.book)
        v = self.velocity
        if v:
            bands = "  ·  ".join(f"{name}: about {v * h:,.0f} units" for h, name, _c
                                 in BOOK_HORIZONS)
            text = (f"{len(rows):,} auctions, {units:,} units listed now in"
                    f" {self.shared.context_text()}. Sales: {v:,.1f} units per hour, so buyers"
                    f" are expected to take, cheapest first: {bands}. Green rows are bought"
                    " within those times (darker = sooner).")
        else:
            text = (f"{len(rows):,} auctions, {units:,} units listed now. No sales seen yet,"
                    " so the time to sell is unknown.")
        self.book_note.setText(text)

    # -- assistant ----------------------------------------------------------
    def _horizon_changed(self) -> None:
        self.prefs["assistant_hours"] = self.horizon.currentData()
        self._fill_assistant()

    def _suggest(self, hours: float) -> pricing.Suggestion:
        k = self.stats or {}
        book = [(r["unit_price"], r["quantity"] or 0) for r in self.book]
        return pricing.suggest_price(book, self.qty.value(), self.velocity, hours,
                                     k.get("max_price"), k.get("floor_price"))

    def _fill_assistant(self) -> None:
        if self.item_id is None:
            return
        qty = self.qty.value()
        hours = self.horizon.currentData()
        s = self._suggest(hours)
        if s.price is None:
            self.suggest_price.setText("–")
            self.suggest_text.setText("")
        else:
            self.suggest_price.setText(f"{fmt.format_money(s.price)} per unit")
            text = (f"Stack total {fmt.format_money(s.price * qty)}. {s.ahead:,} units are"
                    f" listed cheaper and will be bought first.")
            if s.hours is not None:
                text += f" Expected to be bought in about {fmt.duration(s.hours * 3600)}."
            self.suggest_text.setText(text)
        self.suggest_notes.setText("  ".join(s.notes))
        self.suggest_notes.setVisible(bool(s.notes))
        rows = []
        for h in pricing.HORIZONS:
            x = self._suggest(h)
            rows.append({"horizon": f"{h} h", "price": x.price,
                         "total": x.price * qty if x.price else None, "ahead": x.ahead,
                         "hours": x.hours * 3600 if x.hours is not None else None})
        self.assist_table.set_rows(rows)

    # -- compare the Alliance, Horde and Neutral auction houses ----------------
    def _fill_compare(self) -> None:
        server_type = markets.split(self.shared.ctx.market)[0]
        by_market = self.data.kpis_by_market(self.item_id, self.suffix or "")
        by = {f: by_market.get(markets.key(server_type, f)) for f, _n in SCOPES}
        rows = []
        for key, title, tip, kind in fmt.KPI_FIELDS:
            row = {"title": title}
            for scope, _name in SCOPES:
                k = by.get(scope) or {}
                row[scope] = fmt.kpi_text(kind, k.get(key), k.get("velocity_per_hour"))
            rows.append(row)
        self.compare_table.set_rows(rows)
        names = {f: markets.long_name(markets.key(server_type, f)) for f, _n in SCOPES}
        lows = {f: by[f]["min_price_now"] for f in names
                if by.get(f) and by[f].get("min_price_now")}
        highs = {f: by[f]["max_price"] for f in names if by.get(f) and by[f].get("max_price")}
        parts = []
        if lows:
            f = min(lows, key=lows.get)
            parts.append(f"Cheapest to buy now: {names[f]} ({fmt.format_money(lows[f])}).")
        if highs:
            f = max(highs, key=highs.get)
            parts.append(f"Best to sell: {names[f]} (max price {fmt.format_money(highs[f])}).")
        if len(lows) > 1 and highs:
            buy = min(lows, key=lows.get)
            sell = max(highs, key=highs.get)
            if buy != sell and highs[sell] > lows[buy]:
                parts.append(f"Buying in {names[buy]} and selling in {names[sell]} leaves about"
                             f" {fmt.format_money(highs[sell] - lows[buy])} per unit (before"
                             " the auction house cut).")
        self.compare_note.setText(" ".join(parts) or "No selling statistics for this item yet.")

    def _fill_stats(self) -> None:
        k = self.stats or {}
        self.stats_table.set_rows([
            {"title": title, "value": fmt.kpi_text(kind, k.get(key), k.get("velocity_per_hour")),
             "tip": tip} for key, title, tip, kind in fmt.KPI_FIELDS])

    # -- watchlist ----------------------------------------------------------
    def _toggle_follow(self) -> None:
        if self.item_id is None:
            return
        if self.follow.isChecked():
            self.shared.store.add(self.item_id, self.suffix or "")
        else:
            self.shared.store.remove(self.item_id, self.suffix or "")
        self._fill_head()

    def _edit_alert(self) -> None:
        if self.item_id is None:
            return
        watched = self.data.watched(self.item_id, self.suffix or "") or {}
        dialog = AlertDialog(self, self.title_label.text(), watched.get("alert_price"),
                             watched.get("alert_below_normal"))
        if dialog.exec() == QDialog.Accepted:
            price, below = dialog.values()
            self.shared.store.set_alert(self.item_id, self.suffix or "", price, below)
            self._fill_head()

    def main_table(self):
        return {1: self.assist_table, 2: self.book_table, 4: self.compare_table,
                5: self.stats_table}.get(self.tabs.currentIndex())

