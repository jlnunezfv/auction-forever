"""Item analysis section of the item sheet (Formulas & methodology (methodology.py) 12.7).

Top to bottom, for one auction house (every house of a server type and
faction added up, markets.py; the one of the top bar by default): the
verdict with the prices for 2, 8 and 24 hours at 80 % and a live chance for
your own price; price; demand; competition; time patterns; the same item in
the other auction houses; data quality and your own results from the
mailbox.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QComboBox, QFrame, QHBoxLayout, QLabel,
                               QScrollArea, QSpinBox, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

from .. import fmt, markets, sellmodel as sm
from .theme import colors
from .widgets import Card, Chart, Col, DataTable, MoneyEdit, card_row, label

WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def _pct(v, signed=False):
    return fmt.pct(v, signed) if v is not None else ""


def _week(v):
    return f"{v * 100:+.1f}% / week" if v is not None else ""


def _hours(v):
    return fmt.duration(v * 3600) if v is not None else ""


def _title(text: str) -> QLabel:
    w = QLabel(text, objectName="SectionTitle")
    w.setStyleSheet("font-size: 15px; font-weight: 600; margin-top: 10px;")
    return w


def _fixed(table: DataTable, rows: int) -> DataTable:
    table.setMinimumHeight(60 + 26 * rows)
    table.setMaximumHeight(60 + 26 * rows)
    return table


class AnalysisTab(QWidget):
    def __init__(self, page):
        super().__init__()
        self.page = page
        self.shared = page.shared
        self.prefs = page.prefs
        self.result = None
        # UX-015: the price and units typed under "My price", kept while the
        # same item, modifier and auction house are read again (a download)
        self.shown_key = None
        self.mine: tuple | None = None   # (key, price, units)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        bar = QHBoxLayout()
        bar.addWidget(label("Auction house"))
        self.market = QComboBox()
        self.market.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.market.setToolTip("Every auction house is analysed: Alliance, Horde and Neutral"
                               " of each server type, all their realms added up. The one"
                               " chosen in the top bar is shown first.")
        self.market.activated.connect(lambda _i: self.page._fill_analysis(keep_market=True))
        bar.addWidget(self.market)
        self.note = label(muted=True)
        bar.addWidget(self.note, 1)
        outer.addLayout(bar)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        body = QWidget()
        self.body = QVBoxLayout(body)
        self.body.setContentsMargins(0, 0, 8, 0)
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)
        add = self.body.addWidget

        # 1. Verdict
        add(_title("1. Verdict"))
        self.verdict = label(name="Big")
        add(self.verdict)
        self.reasons = label(wrap=True)
        add(self.reasons)
        self.horizons = _fixed(DataTable("analysis_horizons", [
            Col("horizon", "Sell within"),
            Col("price", "Price per unit", "money", "Highest price with the chance below,"
                " for the usual stack", 130),
            Col("interval", "Interval", tip="The price could be anywhere in here: the high"
                " end may still sell, the low end surely does", width=180),
            Col("prob", "Chance", "pct", "Chance that the whole stack is bought in time"),
            Col("eta", "Expected time", "dur", "Median time until it is bought"),
            Col("listing", "Listing", tip="Listing duration to choose"),
            Col("net", "Net per unit", "money", "Expected gold per unit after the cut and the"
                " deposit lost when it does not sell", 120),
            Col("total", "Net for the stack", "money", width=130),
            Col("grade", "Confidence"),
            Col("note", "", width=320),
        ], self.prefs), 4)
        add(self.horizons)
        mine = QHBoxLayout()
        mine.addWidget(label("My price"))
        self.my_price = MoneyEdit()
        self.my_price.changed.connect(lambda _v: (self._remember(), self._fill_live()))
        mine.addWidget(self.my_price)
        mine.addWidget(label("units"))
        self.my_qty = QSpinBox(minimum=1, maximum=1_000_000, value=1)
        self.my_qty.valueChanged.connect(lambda _v: (self._remember(), self._fill_live()))
        mine.addWidget(self.my_qty)
        self.live = label(wrap=True)
        mine.addWidget(self.live, 1)
        add(self._boxed(mine))

        # 2. Price
        add(_title("2. Price"))
        self.price_cards = {
            "now": Card("Lowest now", "Lowest unit price listed now in this auction house"),
            "band": Card("Sales P25 – P90", "Range of the prices buyers paid (genuine sales)"),
            "vol": Card("Daily swing", "Median of (highest - lowest) / centre of the lowest"
                        " price within a day"),
            "trend": Card("Trend 7 / 30 / 90 d", "Robust slope of the daily lowest price"),
        }
        add(card_row(list(self.price_cards.values())))
        self.chart = Chart()
        self.chart.setMinimumHeight(240)
        add(self.chart)

        # 3. Demand
        add(_title("3. Demand"))
        self.demand_cards = {h: Card(f"Bought in {h} h", "Units bought in windows of this"
                                     " length starting at this hour: pessimistic (P10),"
                                     " normal (P50), optimistic (P90)")
                             for h in sm.HORIZONS}
        self.demand_cards["vel"] = Card("Sales / hour", "Genuine units bought per hour")
        add(card_row(list(self.demand_cards.values())))
        add(label("Chance that the usual stack sells in time at each price:", muted=True))
        self.curve = _fixed(DataTable("analysis_curve", [
            Col("price", "Price per unit", "money", width=130),
            Col("ahead", "Units bought first", "num"),
            *[Col(f"p{h}", f"Within {h} h", "pct") for h in sm.HORIZONS],
        ], self.prefs), 8)
        add(self.curve)

        # 4. Competition
        add(_title("4. Competition"))
        self.comp_cards = {
            "wall": Card("Wall", "Units at the lowest price, and the gap to the next price"),
            "inflow": Card("New cheap units / h", "Units posted per hour below the median sale"
                           " price, last 7 days at this hour"),
            "undercut": Card("Undercut every", "Median time between two drops of the lowest"
                             " price"),
            "sellers": Card("Sellers", "From the latest in-game scan: sellers with listings,"
                            " share of the 3 largest and concentration (HHI)"),
        }
        add(card_row(list(self.comp_cards.values())))
        self.book = _fixed(DataTable("analysis_book", [
            Col("unit_price", "Unit price", "money", width=130),
            Col("quantity", "Units", "num"),
            Col("cumulative", "Units up to here", "num"),
            Col("mine", "Mine", "num", "Your own units (left out of the queue)"),
            Col("mark", "", width=320),
        ], self.prefs), 10)
        add(self.book)

        add(label("Sold within 2, 8 and 24 h by price (last 14 days; expired and"
                  " cancelled auctions count as unknown after they ended, Kaplan-Meier):",
                  muted=True))
        self.survival = _fixed(DataTable("analysis_survival", [
            Col("band", "Price", width=130), Col("auctions", "Auctions", "num"),
            *[Col(f"s{h}", f"Sold within {h} h", "pct") for h in sm.HORIZONS],
        ], self.prefs), 4)
        add(self.survival)

        # 5. Flipping
        add(_title("5. Flipping"))
        self.flip_cards = {
            "fair": Card("Fair value", "Level of the lowest price (Kalman filter), and how"
                         " far the buying price is from it in standard deviations (z)"),
            "half": Card("Gaps close in", "Half-life of a gap between the price and its fair"
                         " value (AR(1))"),
            "plan": Card("Buy", "How many of the cheapest units to buy, up to which price"),
            "profit": Card("Expected profit", "After the cut and the deposit, with its return"),
            "risk": Card("Bad case", "Mean result of the worst cases (CVaR), and the Kelly"
                         " share of your capital"),
        }
        add(card_row(list(self.flip_cards.values())))
        self.flip_text = label(wrap=True)
        add(self.flip_text)

        # 6. Time patterns
        add(_title("6. Time patterns (your time zone)"))
        self.patterns_text = label(wrap=True)
        add(self.patterns_text)
        self.heat = QTableWidget(9, 24)
        self.heat.setEditTriggers(QTableWidget.NoEditTriggers)
        self.heat.setHorizontalHeaderLabels([f"{h}" for h in range(24)])
        self.heat.setVerticalHeaderLabels(list(WEEKDAYS) + ["All days", "Buyers"])
        self.heat.horizontalHeader().setDefaultSectionSize(38)
        self.heat.verticalHeader().setDefaultSectionSize(22)
        self.heat.setMinimumHeight(9 * 22 + 40)
        self.heat.setMaximumHeight(9 * 22 + 40)
        add(self.heat)

        # 6. Other auction houses
        add(_title("7. Other auction houses"))
        self.houses = _fixed(DataTable("analysis_markets", [
            Col("name", "Auction house", width=180),
            Col("min_price_now", "Lowest now", "money", width=120),
            Col("p50", "Median sale", "money", width=120),
            Col("velocity_per_hour", "Sales / hour", "rate"),
            Col("price_8h_80", "8 h price", "money", width=120),
            Col("price_24h_80", "24 h price", "money", width=120),
            Col("trend_7d", "Trend 7 d", "signed"),
            Col("grade", "Confidence"),
        ], self.prefs), 6)
        add(self.houses)

        # 7. Data quality and my results
        add(_title("8. Data quality and my results"))
        self.quality_cards = {
            "history": Card("History", "Hours of downloads of this auction house"),
            "unknown": Card("Unknown / cancelled", "Share of units whose end is unknown, and"
                            " share of 'sold' that were cancellations"),
            "matched": Card("Seen in the game", "Share of the latest in-game scan matched with"
                            " the API, and the share of 'sales' that were re-posts"),
            "calib": Card("80 % checked", "How often the 80 % prices really sold in time, on"
                          " the last 28 days replayed (should be about 80 %)"),
            "own": Card("My results", "Your own auctions (mailbox and Price Broker posts):"
                        " sold in time against what the model expected, and the correction"
                        " they apply to the chances (log-odds)"),
        }
        add(card_row(list(self.quality_cards.values())))
        self.results_text = label(wrap=True)
        add(self.results_text)
        self.results = _fixed(DataTable("analysis_results", [
            Col("received_at", "Mail", "time", width=130), Col("outcome", "Result"),
            Col("character", "Character"), Col("quantity", "Units", "num"),
            Col("unit_price", "Unit price", "money", width=120),
            Col("net", "Net", "money", width=120), Col("deposit", "Deposit", "money"),
        ], self.prefs), 6)
        add(self.results)
        self.body.addStretch(1)

    @staticmethod
    def _boxed(layout) -> QWidget:
        w = QWidget()
        w.setLayout(layout)
        return w

    # -- filling ----------------------------------------------------------------
    def fill_markets(self, found: list[dict], current: str) -> None:
        keys = [m["market"] for m in found]
        if current not in keys:
            keys.append(current)
        self.market.blockSignals(True)
        self.market.clear()
        for key in sorted(keys, key=markets.order):
            self.market.addItem(f"{markets.name(key)} auction house", key)
        self.market.setCurrentIndex(max(0, self.market.findData(current)))
        self.market.blockSignals(False)

    def current_market(self) -> str | None:
        return self.market.currentData()

    def _remember(self) -> None:
        if self.shown_key is not None:
            self.mine = (self.shown_key, self.my_price.value(), self.my_qty.value())

    def set_result(self, a, key=None) -> None:
        """key: what was read (item, modifier, auction house). Read again with
        the same key (a refresh), the price and units typed are kept."""
        self.result = a
        mine = self.mine if key is not None and self.mine and self.mine[0] == key else None
        self.shown_key = key
        if mine is None:
            self.mine = None
        if a is None:
            self.verdict.setText("No data for this item yet")
            return
        k = a.k
        self.note.setText(f"Cut {a.cut:.0%}"
                          + (f"  ·  usual stack {a.stack:,}" if a.model else "")
                          + (f"  ·  aiming at {a.targets.get(8, sm.TARGET):.0%}"
                             if a.targets.get(8, sm.TARGET) != sm.TARGET else ""))
        tone = colors().get(a.verdict_tone) if a.verdict_tone else None
        self.verdict.setText(a.verdict)
        self.verdict.setStyleSheet(f"color: {tone};" if tone else "")
        self.reasons.setText(" ".join(a.reasons))
        rows = []
        for r in a.horizons:
            rows.append(dict(r, horizon=r["horizon"] + (" (wait)" if r["wait"] else "")))
        if a.evh is not None:
            rows.append({"horizon": "Most gold / hour", "price": a.evh.price,
                         "prob": a.evh.prob, "eta": a.evh.hours * 3600,
                         "listing": f"{a.evh.listing} h",
                         "note": f"{fmt.format_money(int(a.evh.rate * (a.stack or 1)))} per"
                                 " hour for the stack, posting again until it sells"})
        self.horizons.set_rows(rows, context=key)
        self.my_qty.blockSignals(True)
        self.my_qty.setValue(mine[2] if mine else a.stack or 1)
        self.my_qty.blockSignals(False)
        start = next((r["price"] for r in a.horizons if r["hours"] == 8 and r["price"]), None)
        self.my_price.set_value(mine[1] if mine else start or k.get("p50") or 0)
        self._fill_live()

        c = self.price_cards
        vs = k.get("price_vs_normal")
        c["now"].set(fmt.format_money(k.get("min_price_now")),
                     f"{_pct(vs, True)} vs usual" if vs is not None else "",
                     "green" if vs is not None and vs >= 0.1 else (
                         "red" if vs is not None and vs <= -0.15 else None))
        c["band"].set(f"{fmt.format_money(k.get('p25'))} – {fmt.format_money(k.get('p90'))}"
                      if k.get("p25") else "", f"median {fmt.format_money(k.get('p50'))}"
                      if k.get("p50") else "")
        c["vol"].set(_pct(k.get("volatility_day")), "")
        regime = k.get("regime_change") or 0
        c["trend"].set(_week(k.get("trend_7d")),
                       f"30 d {_week(k.get('trend_30d')) or 'n/a'}  ·  90 d {_week(k.get('trend_90d')) or 'n/a'}"
                       + ("  ·  jumped up and stayed" if regime > 0 else
                          "  ·  dropped and stayed" if regime < 0 else ""),
                       "green" if (k.get("trend_7d") or 0) > 0.05 else (
                           "red" if (k.get("trend_7d") or 0) < -0.05 else None))
        self.chart.set_data([("Lowest price", a.prices), ("7-day median", a.trend_line)],
                            ("Units sold", a.sold), 3600,
                            "No price history in this auction house yet.", a.markers)

        for h in sm.HORIZONS:
            lo, mid, hi = (k.get(f"demand_{h}h_{q}") for q in ("p10", "p50", "p90"))
            self.demand_cards[h].set(fmt.num(round(mid)) if mid is not None else "",
                                     f"{fmt.num(round(lo))} – {fmt.num(round(hi))} units"
                                     if lo is not None else "")
        self.demand_cards["vel"].set(fmt.kpi_text("rate", k.get("velocity_per_hour")),
                                     f"median time to sell {_hours(k.get('median_hours_to_sell'))}"
                                     if k.get("median_hours_to_sell") is not None else "")
        self.curve.set_rows(a.curve, context=key)

        c = self.comp_cards
        c["wall"].set(fmt.num(k.get("wall_units")),
                      f"next price {_pct(k.get('gap_next_pct'), True)}"
                      if k.get("gap_next_pct") is not None else "")
        c["inflow"].set(fmt.kpi_text("rate", k.get("inflow_below_p50_per_h")), "")
        c["undercut"].set(fmt.duration(k["undercut_minutes"] * 60)
                          if k.get("undercut_minutes") else "",
                          f"undercut within 2 h: {_pct(k.get('undercut_2h'))}"
                          if k.get("undercut_2h") is not None else "")
        c["sellers"].set(fmt.num(k.get("active_sellers")),
                         f"top 3 {_pct(k.get('top3_share'))}  ·  HHI {k['hhi']:.2f}"
                         if k.get("hhi") is not None else "no in-game scan of this auction house")
        self.book.set_rows(a.book, context=key)
        self.survival.set_rows(a.survival, context=key)
        self._fill_flip(k)

        self._fill_patterns(a.patterns)
        self.houses.set_rows([dict(m, name=f"{m['name']} auction house") for m in a.markets],
                             context=key)
        self.houses.select(lambda r: r.get("market") == a.market)

        c = self.quality_cards
        c["history"].set(fmt.duration((k.get("history_hours") or 0) * 3600)
                         if k.get("history_hours") else "",
                         f"{k.get('ended_auctions') or 0:,} ended auctions in 14 days"
                         + (f"  ·  own data weight {k['shrink_weight']:.0%}"
                            if k.get("shrink_weight") is not None else ""))
        c["unknown"].set(_pct(k.get("unknown_share")), f"cancelled {_pct(k.get('cancel_share'))}"
                         if k.get("cancel_share") is not None else "")
        c["matched"].set(_pct(k.get("matched_share")), f"re-posts {_pct(k.get('miss_rate'))}"
                         if k.get("miss_rate") is not None else "")
        cal = [(h, a.calibration.get(h)) for h in sm.HORIZONS]
        hits = [f"{h} h {_pct(v[0])}" for h, v in cal if v and v[0] is not None]
        cases = max((v[1] for _h, v in cal if v), default=0)
        c["calib"].set(hits[1].split(" ", 2)[-1] if len(hits) > 1 else (
            hits[0].split(" ", 2)[-1] if hits else ""),
            ("  ·  ".join(hits) + f"  ({cases} cases)") if hits else "not checked yet")
        o = a.own or {}
        if o.get("item_cases"):
            c["own"].set(f"{o['item_sold']:.0f} of {o['item_cases']:.0f} sold",
                         f"model expected {o['item_expected']:.1f}  ·  correction"
                         f" {o['offset']:+.2f}",
                         "red" if o["item_sold"] + 0.5 < o["item_expected"] else (
                             "green" if o["item_sold"] > o["item_expected"] + 0.5 else None))
        elif o.get("market_cases"):
            c["own"].set("auction house only", f"{o['market_cases']:.0f} of your auctions"
                         f"  ·  correction {o['market_offset']:+.2f}")
        else:
            c["own"].set("none yet", "post with Price Broker Forever and open the mailbox")
        s = a.results_summary
        if a.results:
            self.results_text.setText(
                f"Your mailbox: {s['sold']} sold, {s['expired']} expired, {s['cancelled']}"
                f" cancelled. Net gold {fmt.format_money(s['net'])} for {s['units']:,} units,"
                f" average price {fmt.format_money(s['avg_price'])}"
                + (f" (8 h price now {fmt.format_money(k.get('price_8h_80'))})."
                   if k.get("price_8h_80") else "."))
        else:
            self.results_text.setText("No mailbox results for this item yet (the addon records"
                                      " them when you open the mailbox).")
        self.results.set_rows(a.results, context=key)

    def _fill_flip(self, k: dict) -> None:
        c = self.flip_cards
        z = k.get("flip_z")
        c["fair"].set(fmt.format_money(k.get("fair_value")) if k.get("fair_value") else "",
                      f"buy price z {z:+.1f}" if z is not None else "not enough history",
                      "green" if z is not None and z <= -2 else None)
        hl = k.get("half_life_h")
        c["half"].set(_hours(hl) if hl is not None else "", "half the gap gone"
                      if hl is not None else "")
        if k.get("flip_units"):
            c["plan"].set(f"{k['flip_units']:,} units", f"up to"
                          f" {fmt.format_money(k.get('flip_max_buy'))}  ·  cost"
                          f" {fmt.format_money(k.get('flip_cost'))}")
            c["profit"].set(fmt.format_money(k.get("flip_profit")),
                            f"return {_pct(k.get('flip_roi'))}  ·  resell at"
                            f" {fmt.format_money(k.get('flip_resell'))}",
                            "green" if k.get("flip_ok") else None)
            c["risk"].set(fmt.format_money(k.get("flip_cvar")) if k.get("flip_cvar") is not None
                          else "", f"Kelly {_pct(k.get('flip_kelly'))} of capital"
                          if k.get("flip_kelly") is not None else "")
        else:
            for key in ("plan", "profit", "risk"):
                c[key].set("", "")
        if k.get("flip_ok"):
            self.flip_text.setText("<b>A clear flip.</b> Buy the units above and post them"
                                   " again within 24 h (Buy, Flips lists every flip).")
        elif k.get("flip_why"):
            self.flip_text.setText("No flip now: " + k["flip_why"] + ".")
        else:
            self.flip_text.setText("No flip now: the buying price is not far enough under the"
                                   " fair value.")

    def _fill_live(self) -> None:
        a = self.result
        if a is None or a.model is None:
            self.live.setText("")
            return
        price = self.my_price.value()
        qty = self.my_qty.value()
        if not price:
            self.live.setText("")
            return
        parts = []
        for h in sm.HORIZONS:
            p = a.chance(price, qty, h)
            parts.append(f"{h} h: <b>{_pct(p)}</b>")
        p8 = a.chance(price, qty, 8) or 0
        net = sm.net_per_unit(p8, price, a.cut, a.deposit) * qty
        self.live.setText("Chance to sell all within " + "  ·  ".join(parts)
                          + f"  ·  expected net in 8 h {fmt.format_money(int(net))}")

    def _fill_patterns(self, pat) -> None:
        c = colors()
        self.heat.clearContents()
        if pat is None:
            self.patterns_text.setText("")
            return
        lines = []
        best = pat.best_hours()
        if best:
            lines.append("Dearest hours: " + ", ".join(f"{h}:00" for h in best) + ".")
        demand = pat.best_demand_hours()
        if demand:
            lines.append("Most buyers: " + ", ".join(f"{h}:00" for h in demand) + ".")
        day = pat.best_day()
        if day is not None:
            lines.append(f"Best day: {WEEKDAYS[day]}.")
        shown = [e for e in pat.hours + pat.weekdays + pat.demand_hours if e.shown]
        if not shown and not pat.note:
            lines.append("No hour or day stands out: the price does not repeat a daily or"
                         " weekly pattern.")
        if pat.note:
            lines.append(pat.note)
        lines.append("Cells: % price against its 7-day trend (green = dearer, red = cheaper)"
                     " and, in the last row, % more or fewer buyers than an average hour."
                     " Faint colours did not repeat often enough to count.")
        self.patterns_text.setText(" ".join(lines))

        def cell(row, col, value, strong):
            item = QTableWidgetItem(f"{value * 100:+.0f}" if value is not None else "")
            item.setTextAlignment(Qt.AlignCenter)
            if value is not None:
                base = QColor(c["green"] if value > 0 else c["red"])
                alpha = min(200, int(abs(value) / 0.10 * 160) + 20) if strong else 25
                base.setAlpha(alpha)
                item.setBackground(base)
            self.heat.setItem(row, col, item)

        # hour x weekday only with 4 weeks of history; the day rows hide before
        for wd in range(7):
            self.heat.setRowHidden(wd, not pat.heat)
        for (wd, h), v in pat.heat.items():
            cell(wd, h, v, True)
        for e in pat.hours:
            cell(7, e.key, e.effect, e.shown)
        for e in pat.demand_hours:
            cell(8, e.key, e.effect, e.shown)
