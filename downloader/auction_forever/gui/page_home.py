"""Today: what to do now (the home page)."""

from __future__ import annotations

import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QGridLayout, QPushButton, QVBoxLayout, QWidget

from .. import alerts, broker_export, fmt
from .page import Page
from .widgets import Card, Col, DataTable, card_row, label


def _box(title: str, widget, button: QPushButton | None = None) -> QWidget:
    w = QWidget()
    layout = QVBoxLayout(w)
    layout.setContentsMargins(0, 0, 0, 0)
    head = label(title)
    head.setStyleSheet("font-weight: 600; font-size: 11pt;")
    layout.addWidget(head)
    layout.addWidget(widget, 1)
    if button is not None:
        layout.addWidget(button)
    return w


PUSH_REFRESH_MS = 15_000  # the "x min ago" of the last price push is redrawn this often


class HomePage(Page):
    key = "home"
    title = "Today"
    subtitle = ("What to do now: auctions to post again, items in your bags worth selling,"
                " flips that pay and your price alerts. Market totals are on the Market page.")

    def __init__(self, shared, parent=None):
        super().__init__(shared, parent)
        self.push = label(wrap=True, name="PricePush")
        self.push.setStyleSheet("font-weight: 600;")
        self.push.setToolTip("When the app last wrote prices to the Price Broker Forever addon"
                             " (AddOns\\PriceBrokerForever_Data). In the game type /reload to"
                             " load them. Updated every few seconds.")
        self.add(self.push)
        self._push_timer = QTimer(self, interval=PUSH_REFRESH_MS)
        self._push_timer.timeout.connect(self._fill_push)
        self._push_timer.start()
        self._fill_push()
        self.notice = label(wrap=True, name="Notice")
        self.add(self.notice)
        self.cards = {
            "data": Card("Latest data", "Time of the newest auction house data downloaded and"
                         " of the next download (Ctrl+D downloads now)"),
            "mine": Card("My auctions", "Your auctions listed now and how many need attention"
                         " (repost lower, priced low). Click to open My auctions."),
            "holdings": Card("In your bags", "What your characters hold, worth after the cut"
                             " (Price Broker Forever saves it). Click to open Sell, In your bags."),
            "profit": Card("Made in 7 days", "Sales after the cut minus lost deposits minus"
                           " purchases, last 7 days. Click to open Results, Profit."),
            "flips": Card("Flips", "Flips that pass every check now. Click to open Buy,"
                          " Flips."),
            "ingame": Card("Latest in-game scan", "Newest scan of the in-game addon and how much"
                           " of it matched the API. Click to open In-game scans."),
        }
        for key, page in (("mine", "sell/auctions"), ("holdings", "sell/bags"),
                          ("profit", "results/profit"), ("flips", "buy/flips"),
                          ("ingame", "data/ingame")):
            self.cards[key].setCursor(Qt.PointingHandCursor)
            self.cards[key].mousePressEvent = lambda _e, p=page: shared.go(p)
        shared.my_auctions_changed.connect(self._fill_mine)
        self.add(card_row(list(self.cards.values())))
        grid = QGridLayout()
        grid.setSpacing(14)
        self.bags = DataTable("today_bags", [
            Col("name", "Item", width=200), Col("units", "Units", "num"),
            Col("price", "24 h price", "money", width=120),
            Col("value", "Worth (after cut)", "money", width=130),
            Col("market_name", "Sell in"),
        ], self.prefs, row_menu=lambda _r: [
            ("Sell (posting assistant)", lambda r: shared.open_item(r["item_id"], r["suffix"],
                                                                     "assistant"))])
        self.bags.activated.connect(lambda r: shared.open_item(r["item_id"], r["suffix"],
                                                               "assistant"))
        self.alerts = DataTable("home_alerts", [
            Col("name", "Item", width=200), Col("price", "Lowest now", "money", width=130),
            Col("reason", "Why", width=220), Col("time", "Download", "time"),
        ], self.prefs)
        self.alerts.activated.connect(lambda r: shared.open_item(r["item_id"], r["suffix"]))
        self.deals = DataTable("today_flips", [
            Col("name", "Item", width=200), Col("flip_units", "Units", "num"),
            Col("flip_max_buy", "Pay at most", "money", width=120),
            Col("flip_resell", "Resell at", "money", width=120),
            Col("flip_profit", "Net profit", "money", width=120),
        ], self.prefs)
        self.deals.activated.connect(lambda r: shared.open_item(r["item_id"], r["suffix"]))
        self.days = DataTable("today_days", [
            Col("day", "Day"), Col("sales", "Sales (after cut)", "money", width=140),
            Col("deposits", "Lost deposits", "money", width=120),
            Col("bought", "Purchases", "money", width=120),
            Col("cash", "Result", "money", width=120),
        ], self.prefs)
        buttons = {}
        for key, text, page in (("bags", "In your bags", "sell/bags"),
                                ("deals", "All flips", "buy/flips"),
                                ("alerts", "Watchlist", "buy/watchlist"),
                                ("days", "Profit", "results/profit")):
            b = QPushButton(text)
            b.clicked.connect(lambda _c=False, p=page: shared.go(p))
            buttons[key] = b
        grid.addWidget(_box("Sell from your bags (most worth first)", self.bags,
                            buttons["bags"]), 0, 0)
        grid.addWidget(_box("Flips that pay now", self.deals, buttons["deals"]), 0, 1)
        grid.addWidget(_box("Price alerts of your watchlist", self.alerts, buttons["alerts"]),
                       1, 0)
        grid.addWidget(_box("Last days", self.days, buttons["days"]), 1, 1)
        self.bags.set_empty("Nothing saved yet. Install Price Broker Forever (Settings, Files and"
                            " addons) and log in: it saves your bags, bank and mail.")
        self.deals.set_empty("No flip passes every check now. Buy, Flips shows the near"
                             " misses.")
        self.alerts.set_empty("No price alert. Follow items (right-click any list) and set an"
                              " alert in the Watchlist.")
        self.days.set_empty("No sales, deposits or purchases in the last 7 days. Your mailbox"
                            " results come from the scanner addon.")
        holder = QWidget()
        holder.setLayout(grid)
        self.add(holder, 1)
        shared.alerts_changed.connect(self._fill_alerts)

    def _fill_push(self) -> None:
        """Top line: last time prices went to the addon, and how long ago (live)."""
        info = broker_export.load_status(self.data.db_path.parent)
        self.push.setText(broker_export.push_line(info))
        failed = bool(info.get("error"))
        self.push.setStyleSheet("font-weight: 600;" + (" color: #d9822b;" if failed else ""))

    def _fill_mine(self) -> None:
        s = self.shared.my_summary
        if s is None:
            self.cards["mine"].set("Open", "to analyse your auctions")
            return
        attention = s.get("attention", 0)
        self.cards["mine"].set(
            f"{s.get('listed', 0):,} listed",
            f"{attention} need attention" if attention else "all fine",
            "red" if s.get("repost") else ("orange" if attention else "green"))

    @staticmethod
    def _named(rows: list[dict]) -> list[dict]:
        for r in rows:
            name = r.get("name") or r.get("wowhead_name") or f"Item {r['item_id']}"
            r["name"] = f"{name} {r['suffix']}" if r.get("suffix") else name
        return rows

    def refresh(self) -> None:
        self.load_async(self.shared.ctx, self._load, self._show)

    def _load(self, ctx) -> dict:
        """In a thread: everything the page shows."""
        data = self.data
        return {
            "totals": data.latest_totals(), "usage": data.api_usage(),
            "ingame": next((x for x in data.ingame_scans(20) if x["status"] == "complete"),
                           None),
            "deals": self._named(data.opportunities(ctx, limit=10)),
            "portfolio": data.portfolio(ctx.market, 7),
            "houses": data.house_status(),
        }

    def _show(self, d: dict) -> None:
        data_time, _auctions, _value = d["totals"]
        usage = d["usage"]
        stale = alerts.is_stale(data_time)
        if data_time:
            ago = fmt.duration(max(0, time.time() - data_time))
            data_sub = f"{ago} ago, {fmt.time_text(data_time)[:10]}"
        else:
            data_sub = "no download yet"
        interval = self.shared.actions.get("interval", lambda: 15)()
        nxt = (fmt.time_text(usage.last_run_at + interval * 60)[-5:] if usage.last_run_at
               else "soon")
        self.cards["data"].set(fmt.time_text(data_time)[-5:] if data_time else "–",
                               f"{data_sub}  ·  next download {nxt}",
                               "red" if stale and data_time else None)
        self._fill_mine()
        pf = d["portfolio"]
        s = pf.summary
        held = [h for h in pf.holdings if h.get("value")]
        self.cards["holdings"].set(fmt.format_money(s.get("value")) if s.get("value") else "–",
                                   f"{len(held)} items worth selling" if held else
                                   "no inventory saved yet by the addon")
        cash = s.get("cash")
        self.cards["profit"].set(fmt.format_money(cash) if cash else "–",
                                 f"sales {fmt.format_money(s.get('sales'))}" if s.get("sales")
                                 else "no sales in 7 days",
                                 "green" if (cash or 0) > 0 else ("red" if (cash or 0) < 0
                                                                  else None))
        deals = [r for r in d["deals"] if r.get("flip_ok")]
        best = max((r.get("flip_profit") or 0 for r in deals), default=0)
        self.cards["flips"].set(str(len(deals)) if deals else "0",
                                f"best {fmt.format_money(best)} net" if deals else
                                "none pass every check now")
        scan = d["ingame"]
        if scan:
            stored = scan["rows_stored"] or 0
            matched = f"{scan['matched'] / stored:.0%} matched" if stored else "summary only"
            self.cards["ingame"].set(fmt.time_text(scan["started_at"])[-5:],
                                     f"{scan['house_label']}  ·  {fmt.num(scan['auction_count'])}"
                                     f" auctions  ·  {matched}")
        else:
            self.cards["ingame"].set("–", "none yet: scan in the game with the addon")
        self.bags.set_rows(held[:30])
        self.deals.set_rows(deals)
        self.days.set_rows(pf.days)
        self._fill_alerts()
        self._fill_push()
        self._fill_notice(d["houses"], data_time)

    def _fill_alerts(self) -> None:
        self.alerts.set_rows([{"item_id": a.item_id, "suffix": a.suffix, "name": a.name,
                               "price": a.price, "reason": a.reason, "time": a.data_time}
                              for a in self.shared.alerts])

    def _fill_notice(self, houses, data_time) -> None:
        has_data = bool(data_time)
        parts = []
        if has_data and alerts.is_stale(data_time):
            parts.append(f"The newest data is {fmt.duration(time.time() - data_time)} old:"
                         " prices and chances may be out of date. Download now (Ctrl+D).")
        problems = self.shared.actions.get("problems", lambda: [])()
        if problems:
            parts.append("Settings problem: " + " ".join(problems) + " Open Settings to fix it.")
        _known, change = houses
        if change and change.get("at", 0) > time.time() - 7 * 86400:
            if change.get("new"):
                parts.append("New auction houses: " + "; ".join(change["new"]))
            if change.get("missing"):
                parts.append("No longer listed: " + "; ".join(change["missing"]))
        if not has_data and not problems:
            parts.append("No data yet. The first download starts by itself; it can take a"
                         " few minutes.")
        self.notice.setText("  ·  ".join(parts))
        self.notice.setVisible(bool(parts))
