"""Item sheet: everything about one item in the chosen auction house.

Selling statistics, price and sales chart, the order book now with the
expected sales bands, the posting assistant, the factions side by side and
the watchlist / alert of the item.
"""

from __future__ import annotations

import sqlite3
import time
import webbrowser

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFormLayout,
                               QHBoxLayout, QMenu, QPushButton, QSlider, QSpinBox, QTabWidget,
                               QVBoxLayout, QWidget)

from .. import fmt, markets, preview, wowhead
from ..analysis import price_note
from ..dashboard_data import BOOK_HORIZONS, sells_within
from .page import Page
from .theme import colors
from .item_analysis import AnalysisTab
from .ui.draft import DraftGuard
from .widgets import (Card, Chart, Col, DataTable, MoneyEdit, card_row, label, mark_pro_only,
                      pro_view)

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
        self.price = MoneyEdit(copper=price or 0)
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
        price = self.price.value() or None
        below = self.below.value() / 100 or None
        return price, below


# The tabs of the item sheet, in order (2.0: Sell first).
TAB_KEYS = ("assistant", "chart", "book", "analysis", "compare", "stats")


def decision_line(k: dict, velocity=None) -> tuple[str, str | None, str]:
    """What to do with the item, in one sentence, its colour and a second line
    about buying (a flip). From the same numbers as the cards."""
    from .. import selltiming

    rec = k.get("rec_price")
    when = k.get("sell_when")
    if rec:
        chance = k.get("rec_prob_8h")
        text = f"Sell at {fmt.format_money(rec)} each"
        if chance is not None:
            text += f"  \u00b7  {fmt.pct(chance)} chance within 8 h"
        listing = k.get("rec_listing")
        if listing:
            text += f"  \u00b7  post for {listing} h"
        tone = "green"
        if when in ("later", "days"):
            wait = selltiming.when_text(when, k.get("sell_wait_h"), k.get("sell_at"))
            text = f"Wait: {wait}" if wait else text
            tone = "orange"
    elif k.get("engine") == "ok":
        text, tone = "Wait: " + (k.get("rec_why") or "too many units listed ahead of yours"), \
            "orange"
    else:
        text, tone = "Not enough sales yet to price it.", None
    if k.get("flip_ok"):
        flip = (f"Buy: up to {k.get('flip_units') or 0:,} units at"
                f" {fmt.format_money(k.get('flip_max_buy'))} or less pays"
                f" {fmt.format_money(k.get('flip_profit'))} net (a flip).")
    elif k.get("fair_value"):
        flip = f"No flip now. Fair price {fmt.format_money(k.get('fair_value'))}."
    else:
        flip = ""
    return text, tone, flip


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
        trade = QPushButton("Buy / track ▾")
        trade.setToolTip("Add the item to the buy list of Price Broker Forever, follow a flip on"
                         " paper or record a purchase (Buy, Buy list)")
        menu = QMenu(trade)
        for text, kind in (("Add to the buy list...", "shopping"),
                           ("Follow on paper...", "paper"),
                           ("Record a purchase...", "buy")):
            menu.addAction(text, lambda k=kind: self._trade(k))
        trade.setMenu(menu)
        queue = QPushButton("Add to sell queue", objectName="Primary")
        queue.setToolTip("Price Broker Forever shows the sell queue first in the game and"
                         " moves to the next item after each Post (Sell, Sell queue). All the"
                         " units you hold, in the auction house of this sheet, at Price"
                         " Broker's live price.")
        queue.clicked.connect(self._queue)
        # ECO-F6: the economic actions (sell queue, buy list, paper trade,
        # purchase) are off while the data shown is of an older load (another
        # auction house, region, item or modifier): _actions_current
        self.queue_button, self.trade_button = queue, trade
        self._action_tips = {queue: queue.toolTip(), trade: trade.toolTip()}
        self._shown_key: tuple | None = None
        self._loading_key: tuple | None = None
        shared.context_changed.connect(self._update_actions)
        for w in (self.modifier, queue, self.follow, self.alert_button, trade, wh):
            self.head_right.addWidget(w)
        self.sub = label(muted=True)
        self.add(self.sub)

        self.cards = {
            "rec": Card("Recommended", "The one price Price Broker fills in (Settings > Price"
                        " algorithm > Recommended price aims for), with its chance to sell"
                        " within 2, 8 and 24 hours"),
            "p2": Card("Sell in 2 h", "Highest price that sells the usual stack within 2 hours"
                       " with the chance aimed at (80 % by default), and its interval"),
            "p8": Card("Sell in 8 h", "Highest price that sells the usual stack within 8 hours"
                       " with the chance aimed at, and its interval"),
            "p24": Card("Sell in 24 h", "Highest price that sells the usual stack within 24"
                        " hours with the chance aimed at, and its interval"),
            "when": Card("When to sell", "Sell now or wait for a better hour or day, and the"
                         " listing time for the 8 h price (Formulas & methodology, section"
                         " 13)"),
            "now": Card("Buy now", "Average price of the few cheapest units listed now (no"
                        " single bait unit), against the usual lowest price"),
            "vel": Card("Sales / hour", "Units bought per hour, and days of stock listed"),
            "flip": Card("Flip", "Buy the cheap units and post them again: expected net profit"
                         " after the cut and the deposit (Buy, Flips)"),
        }
        self.decision = label(wrap=True, name="ItemDecision")
        self.decision.setStyleSheet("font-size: 13pt; font-weight: 600;")
        self.add(self.decision)
        self.flip_line = label(muted=True, wrap=True)
        self.add(self.flip_line)
        self.card_row = self.add(card_row(list(self.cards.values())))

        # 2.0: the cards are the analyst's view (Pro columns); the decision line
        # says what to do in one sentence.
        mark_pro_only(self.card_row)
        self.card_row.setVisible(pro_view(self.prefs))

        self.tabs = QTabWidget()
        self.add(self.tabs, 1)
        self.analysis = AnalysisTab(self)
        # Sell first (what to do), then what the market looks like, then the
        # analyst's tabs.
        tabs = {"assistant": (self._assistant_tab, "Sell"), "chart": (self._chart_tab,
                "Price chart"), "book": (self._book_tab, "Order book"),
                "analysis": (lambda: self.analysis, "Analysis"),
                "compare": (self._compare_tab, "Compare auction houses"),
                "stats": (self._stats_tab, "All statistics")}
        for key in TAB_KEYS:
            make, title = tabs[key]
            self.tabs.addTab(make(), title)
        self.tabs.setTabToolTip(TAB_KEYS.index("assistant"), "Posting assistant: the price to"
                                " post at for the units and time you choose")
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
        """Sell: the prices of the sell-time model for the units you want to
        sell, and a simulator: type or slide a price, see its chances."""
        w = QWidget()
        layout = QVBoxLayout(w)
        form = QHBoxLayout()
        form.addWidget(label("I want to sell"))
        self.qty = QSpinBox(minimum=1, maximum=1_000_000, value=1, suffix=" units")
        self.qty.setKeyboardTracking(False)
        self.qty.valueChanged.connect(self._fill_assistant)
        form.addWidget(self.qty)
        self.sell_note = label(muted=True, wrap=True)
        form.addWidget(self.sell_note, 1)
        layout.addLayout(form)
        self.assist_table = DataTable("assistant2", [
            Col("horizon", "Sell within", width=150),
            Col("price", "Price per unit", "money", "Highest price that sells all the units in"
                " time with the chance aimed at", 130),
            Col("interval", "Interval", tip="The price could be anywhere in here: the high end"
                " may still sell, the low end surely does", width=190),
            Col("prob", "Chance", "pct"),
            Col("eta", "Expected time", "dur"),
            Col("listing", "Listing"),
            Col("net", "Net for all", "money", "Expected gold after the cut, counting the"
                " deposit lost when it does not sell", 130),
            Col("note", "", width=300),
        ], self.prefs)
        self.assist_table.setMinimumHeight(60 + 26 * 4)
        self.assist_table.setMaximumHeight(60 + 26 * 4)
        layout.addWidget(self.assist_table)
        sim = QHBoxLayout()
        sim.addWidget(label("Try a price"))
        self.try_price = MoneyEdit()
        self.try_price.changed.connect(lambda _v: self._fill_try(from_box=True, typed=True))
        self._try_typed: tuple | None = None   # (item, modifier, house, units, price)
        self._try_guard = DraftGuard(self.try_price)   # what is typed, not committed
        self._try_guard.immediate(self.try_price)
        sim.addWidget(self.try_price)
        self.try_slider = QSlider(Qt.Horizontal)
        self.try_slider.setRange(0, 1000)
        self.try_slider.valueChanged.connect(lambda _v: self._fill_try(from_slider=True))
        sim.addWidget(self.try_slider, 1)
        layout.addLayout(sim)
        self.try_text = label(wrap=True)
        layout.addWidget(self.try_text)
        layout.addWidget(label("Chance that all the units sell in time at each price:",
                               muted=True))
        self.sell_curve = DataTable("sell_curve", [
            Col("price", "Price per unit", "money", width=130),
            Col("ahead", "Units bought first", "num"),
            *[Col(f"p{h}", f"Within {h} h", "pct") for h in (2, 8, 24)],
            Col("rate", "Gold per hour", "money", "Expected net gold per hour, posting again"
                " each time it does not sell", 130),
        ], self.prefs)
        layout.addWidget(self.sell_curve, 1)
        self._try_range = (1, 2)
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
        # an item opened (again) starts from the recommended prices; a refresh
        # of the item shown keeps the prices tried (UX-015)
        self._try_typed = None
        self.analysis.mine = None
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
        if tab in TAB_KEYS:
            # filled by refresh() below, once the data of the new item is read
            self.tabs.blockSignals(True)
            self.tabs.setCurrentIndex(TAB_KEYS.index(tab))
            self.tabs.blockSignals(False)
        self.refresh()
        if self.info.get("wowhead_name") is None and not preview.active():
            self._lookup_wowhead(item_id)   # never in preview: no network (review 24-12)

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

        key = self._active_key()
        self._loading_key = key
        self._update_actions()
        self.load_async((self.item_id, self.suffix, ctx), load,
                        lambda result: self._show_loaded(result, key), "item",
                        channel="item", on_error=self._load_failed)

    # -- the context the sheet shows (ECO-F6) -------------------------------
    def _active_key(self) -> tuple:
        return self.data.region, self.shared.ctx.market, self.item_id, self.suffix

    def _actions_current(self) -> bool:
        """True when the data shown was read for the active region, market,
        item and modifier, and no load of another one is in flight."""
        shown = self._shown_key
        return (self.item_id is not None and shown is not None
                and shown == self._active_key() and self._loading_key in (None, shown))

    def _update_actions(self) -> None:
        on = self._actions_current()
        for button, tip in self._action_tips.items():
            button.setEnabled(on)
            button.setToolTip(tip if on else
                              "Off while the sheet shows data of an older load (another"
                              " auction house, region, item or modifier): it comes back"
                              " when the data of the one shown is read.")

    def _refused(self) -> bool:
        """True when an economic action must not run: the data shown is not
        of the active region, market and item. A region change made with no
        reload (Settings reloaded or imported) starts the reload here."""
        if self._actions_current():
            return False
        shown = self._shown_key
        if (self._loading_key is None and shown is not None
                and shown[0] != self.data.region):
            self.refresh()
        self._update_actions()
        self.shared.status.emit("The item sheet is still loading the data of the auction"
                                " house shown: try again when it shows.")
        return True

    def _load_failed(self, _message: str) -> None:
        # the data shown stays that of the last load that showed
        self._loading_key = None
        self._update_actions()

    def _queue(self) -> None:
        if not self.item_id or self._refused():
            return
        market = self._shown_key[1] if self._shown_key else None
        self.shared.queue_to_sell(self.item_id, self.suffix or "", market=market)

    def _show_loaded(self, result, key: tuple | None = None) -> None:
        self._shown_key = key
        self._loading_key = None
        self._update_actions()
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
        text, tone, flip = decision_line(k, self.velocity)
        color = colors().get(tone) if tone else None
        self.decision.setText(text)
        self.decision.setStyleSheet("font-size: 13pt; font-weight: 600;"
                                    + (f" color: {color};" if color else ""))
        self.flip_line.setText(flip)
        self.flip_line.setVisible(bool(flip))
        rec = k.get("rec_price")
        chances = "  ·  ".join(f"{h} h {fmt.pct(k.get(f'rec_prob_{h}h'))}" for h in (2, 8, 24)
                               if k.get(f"rec_prob_{h}h") is not None)
        if rec:
            listing = k.get("rec_listing")
            c["rec"].set(fmt.format_money(rec),
                         chances + (f"  ·  post for {listing} h" if listing else ""),
                         "orange" if k.get("followed_up") else None)
        else:
            c["rec"].set("Wait" if k.get("engine") == "ok" else "–",
                         k.get("rec_why") or "", None)
        base = getattr(self, "_rec_tip", None)
        if base is None:
            base = self._rec_tip = c["rec"].toolTip()
        c["rec"].setToolTip(" ".join(t for t in (base,
            "Why: " + k["rec_why"] if k.get("rec_why") else "",
            "The price follows a market dearer than 90 % of recent sales."
            if k.get("followed_up") else "",
            f"{k['my_listed_units']:,} of your own units are listed (not counted as"
            " competition)." if k.get("my_listed_units") else "") if t))
        for h in (2, 8, 24):
            price = k.get(f"price_{h}h_80")
            lo, hi = k.get(f"low_{h}h"), k.get(f"high_{h}h")
            if price:
                sub = (f"{fmt.format_money(lo)} – {fmt.format_money(hi)}" if lo and hi
                       else f"chance {fmt.pct(k.get(f'prob_{h}h'))}")
                c[f"p{h}"].set(fmt.format_money(price), sub)
            else:
                c[f"p{h}"].set("Wait" if k.get("engine") == "ok" else "–",
                               "too many units ahead" if k.get("engine") == "ok"
                               else "not enough sales yet", None)
        from .. import selltiming
        when = selltiming.when_text(k.get("sell_when"), k.get("sell_wait_h"), k.get("sell_at"))
        listing = k.get(f"listing_{selltiming.PLAN_HORIZON}h")
        sub = []
        if listing:
            sub.append(f"post for {listing} h")
        if k.get("sell_gain") and k.get("sell_when") in ("later", "days"):
            sub.append(f"{k['sell_gain']:+.0%}")
        if k.get("my_unsold_streak"):
            sub.append(f"{k['my_unsold_streak']} unsold in a row")
        c["when"].set(when or "–", "  ·  ".join(sub),
                      "green" if k.get("sell_when") in ("now", "stuck") else (
                          "orange" if when else None))
        vs = k.get("price_vs_normal")
        tone = "green" if vs is not None and vs <= -0.15 else (
            "red" if vs is not None and vs >= 0.25 else None)
        buy = k.get("buy_vwap") or k.get("min_price_now") or (min(
            (r["unit_price"] for r in self.book if r["unit_price"]), default=None))
        c["now"].set(fmt.format_money(buy),
                     f"{fmt.pct(vs, signed=True)} vs usual" if vs is not None else "", tone)
        v = self.velocity
        days = k.get("days_of_supply")
        c["vel"].set(fmt.kpi_text("rate", v) if v is not None else "",
                     f"{fmt.kpi_text('days', days, v)} days of stock" if days is not None
                     else "")
        if k.get("flip_ok"):
            c["flip"].set(fmt.format_money(k.get("flip_profit")),
                          f"buy {k.get('flip_units') or 0:,} up to"
                          f" {fmt.format_money(k.get('flip_max_buy'))}", "green")
        elif k.get("fair_value"):
            z = k.get("flip_z")
            c["flip"].set("No deal", f"fair value {fmt.format_money(k.get('fair_value'))}"
                          + (f" · z {z:+.1f}" if z is not None else ""))
        else:
            c["flip"].set("–", "no fair value yet")

    def _fill_tab(self) -> None:
        if self.item_id is None:
            return
        key = self.tab_key()
        if key in getattr(self, "_loaded", set()):
            return
        self._loaded.add(key)
        {"analysis": self._fill_analysis, "assistant": self._fill_assistant,
         "book": self._fill_book, "chart": self._fill_chart, "compare": self._fill_compare,
         "stats": self._fill_stats}[key]()

    def tab_key(self) -> str:
        """The key of the tab shown (TAB_KEYS)."""
        return TAB_KEYS[max(0, self.tabs.currentIndex())]

    def show_tab(self, key: str) -> None:
        self.tabs.setCurrentIndex(TAB_KEYS.index(key))

    # -- analysis -----------------------------------------------------------
    def _fill_analysis(self, keep_market: bool = False, for_sell: bool = False) -> None:
        if self.item_id is None:
            return
        if keep_market and self.analysis.current_market():
            market = self.analysis.current_market()
        else:
            market = self.shared.ctx.market
        self.analysis.fill_markets(self.data.markets(), market)
        params = (self.item_id, self.suffix or "", market)
        region = self.data.region   # what the result is read for (UX-015)

        def got(a, params=params):
            self.analysis.set_result(a, key=(region, params))
            if params[2] == self.shared.ctx.market:
                self._ana, self._ana_key = a, params
                if self.tab_key() == "assistant" or for_sell:
                    self._fill_assistant()

        self.load_async(params, lambda p: self.data.item_analysis(*p), got, "analysis",
                        channel="analysis")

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
        self.book_table.set_rows(rows, context=self.table_context(self.loaded_params("item"), channel="item"))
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

    # -- sell (simulator) ----------------------------------------------------
    def _sell_analysis(self):
        """The item analysis of the auction house shown, when already read."""
        a = getattr(self, "_ana", None)
        if a is None or getattr(self, "_ana_key", None) != (self.item_id, self.suffix or "",
                                                           self.shared.ctx.market):
            return None
        return a

    def _fill_assistant(self) -> None:
        if self.item_id is None:
            return
        a = self._sell_analysis()
        if a is None:
            self._fill_analysis(for_sell=True)
            return
        from .. import sellmodel as sm
        qty = self.qty.value()
        k = a.k or {}
        if a.model is None:
            self.sell_note.setText(a.verdict or "No sales seen yet: the chances cannot be"
                                   " estimated.")
            self.assist_table.set_rows([])
            self.sell_curve.set_rows([])
            return
        target = a.targets.get(24, sm.TARGET)
        t = a.timing
        when = ""
        if t is not None and t.code not in ("none", ""):
            when = f" When: {selltiming_text(t)}."
        self.sell_note.setText(
            f"Aiming at {target:.0%} chance{' (corrected with what really sold)' if a.recalibrated else ''}."
            f" Cut {a.cut:.0%}. Your own auctions are left out of the queue.{when}")
        res = sm.sell_prices(a.model, qty, a.pct, k.get("floor_price"), k.get("p90"), a.cut,
                             target, a.deposit)
        from .. import selltiming
        rows = []
        for h, r in res.items():
            if r.price:
                r.listing = selltiming.choose_listing(a.model, r.price, qty, a.deposit_h).hours
            rows.append({"horizon": f"{h} h", "price": r.price,
                         "interval": (f"{fmt.format_money(r.low)} – {fmt.format_money(r.high)}"
                                      if r.low and r.high else ""),
                         "prob": r.prob, "eta": r.eta * 3600 if r.eta else None,
                         "listing": f"{r.listing} h",
                         "net": r.net * qty if r.net is not None else None,
                         "note": price_note(r)})
        floor = k.get("floor_price") or 0
        cands = [r.price for r in res.values() if r.price] + [
            int(v) for v in (a.pct.get("p50"), a.pct.get("p75"), a.pct.get("p90")) if v]
        best = sm.gold_per_hour(a.model, qty, sm.allowed(cands, floor, sm.market_low(a.model)),
                                a.cut, a.deposit / 24) if sm.EV_PER_HOUR else None
        if best is not None:
            rows.append({"horizon": "Most gold per hour", "price": best.price,
                         "prob": best.prob, "eta": best.hours * 3600,
                         "listing": f"{best.listing} h",
                         "net": None,
                         "note": f"{fmt.format_money(int(best.rate * qty))} per hour,"
                                 " posting again until sold"})
        self.assist_table.set_rows(rows, context=self.table_context(self.loaded_params("item"), channel="item"))
        lo = int(min(x for x in (floor * 0.8 if floor else None, k.get("min_price_now"),
                                 a.pct.get("p50")) if x))
        hi = int(max(x for x in (k.get("p90"), a.pct.get("p50")) if x) * 1.25)
        self._try_range = (max(1, lo), max(lo + 1, hi))
        start = res[8].price or res[24].price or a.pct.get("p50") or lo
        typed = self._try_typed
        if typed is not None and typed[:4] == self._try_key():
            start = typed[4]   # a refresh of the same item: the price tried stays
        with self._try_guard.refreshing():
            self.try_price.set_value(start)
        self._fill_try(from_box=True)
        curve = []
        steps = 14
        for i in range(steps):
            price = int(self._try_range[0] * (self._try_range[1] / self._try_range[0])
                        ** (i / (steps - 1)))
            p = {h: a.model.prob(price, qty, h) for h in (2, 8, 24)}
            gph = sm.gold_per_hour(a.model, qty, [price], a.cut, a.deposit / 24)
            curve.append({"price": price, "ahead": a.model.book.ahead(price),
                          **{f"p{h}": v for h, v in p.items()},
                          "rate": int(gph.rate * qty) if gph else None})
        self.sell_curve.set_rows(curve, context=self.table_context(self.loaded_params("item"), channel="item"))

    def _try_key(self) -> tuple:
        return (self.item_id, self.suffix or "", self.shared.ctx.market, self.qty.value())

    def _fill_try(self, from_box: bool = False, from_slider: bool = False,
                  typed: bool = False) -> None:
        import math as _m
        a = self._sell_analysis()
        lo, hi = self._try_range
        if from_slider:
            price = int(lo * (hi / lo) ** (self.try_slider.value() / 1000))
            self.try_price.set_value(price)
            self._try_typed = (*self._try_key(), price)
        else:
            if typed:
                self._try_typed = (*self._try_key(), self.try_price.value())
            price = self.try_price.value()
            if price > 0 and hi > lo:
                pos = _m.log(max(lo, min(hi, price)) / lo) / _m.log(hi / lo)
                self.try_slider.blockSignals(True)
                self.try_slider.setValue(int(round(pos * 1000)))
                self.try_slider.blockSignals(False)
        if a is None or a.model is None or not price:
            self.try_text.setText("")
            return
        from .. import sellmodel as sm
        qty = self.qty.value()
        parts = [f"{h} h: <b>{fmt.pct(a.model.prob(price, qty, h))}</b>" for h in (2, 8, 24)]
        p24 = a.model.prob(price, qty, 24)
        net = sm.net_per_unit(p24, price, a.cut, a.deposit) * qty
        ahead = int(a.model.book.ahead(price))
        k = a.k or {}
        under = k.get("undercut_2h")
        self.try_text.setText(
            f"At {fmt.format_money(price)}: chance to sell all within " + "  ·  ".join(parts)
            + f".  {ahead:,} units of others are cheaper.  Expected net within 24 h"
            f" {fmt.format_money(int(net))}."
            + (f"  Chance a cheaper listing appears within 2 h: {fmt.pct(under)}."
               if under is not None else ""))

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
        self.compare_table.set_rows(rows, context=self.table_context(self.loaded_params("item"), channel="item"))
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
    def _trade(self, kind: str) -> None:
        """Buy list / paper trade / purchase for this item, prefilled with its flip."""
        from .page_portfolio import trade
        if not self.item_id or self._refused():
            return
        row = dict(self.data.kpis(self.item_id, self.suffix or "", self.shared.ctx.scope) or {})
        row.update(item_id=self.item_id, suffix=self.suffix or "",
                   name=self.title_label.text())
        if trade(self, row, kind):
            self.shared.mark_dirty("portfolio", "home")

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
        return {"assistant": self.assist_table, "book": self.book_table,
                "compare": self.compare_table, "stats": self.stats_table}.get(self.tab_key())


def selltiming_text(t) -> str:
    """The sell now / wait advice of an item analysis (13.2) in one line."""
    import time as _time
    from .. import selltiming
    at = int(_time.time() + t.wait_h * 3600) if t.wait_h else None
    return f"{selltiming.when_text(t.code, t.wait_h, at)} ({t.reason})"
