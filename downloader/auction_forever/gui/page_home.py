"""Home: what happened since the last time, at a glance."""

from __future__ import annotations

import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QPushButton, QVBoxLayout, QWidget

from .. import fmt, markets
from ..market import today_start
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


class HomePage(Page):
    key = "home"
    title = "Home"

    def __init__(self, shared, parent=None):
        super().__init__(shared, parent)
        self.notice = label(wrap=True, name="Notice")
        self.add(self.notice)
        self.cards = {
            "data": Card("Latest data", "Time of the newest auction house data downloaded and"
                         " of the next download (Ctrl+D downloads now)"),
            "mine": Card("My auctions", "Your auctions listed now and how many need attention"
                         " (repost lower, priced low). Click to open My auctions."),
            "auctions": Card("Auctions listed", "Latest scan of every auction house"),
            "value": Card("Money on the auction house", "Unit price x units of every auction"),
            "sold": Card("Sold today (estimated)", "Units bought since midnight in the chosen"
                         " auction house"),
            "ingame": Card("Latest in-game scan", "Newest scan of the in-game addon and how much"
                           " of it matched the API. Click to open In-game scans."),
        }
        self.cards["mine"].setCursor(Qt.PointingHandCursor)
        self.cards["mine"].mousePressEvent = lambda _e: shared.go("myauctions")
        shared.my_auctions_changed.connect(self._fill_mine)
        self.cards["ingame"].setCursor(Qt.PointingHandCursor)
        self.cards["ingame"].mousePressEvent = lambda _e: shared.go("ingame")
        self.add(card_row(list(self.cards.values())))
        grid = QGridLayout()
        grid.setSpacing(14)
        self.factions = DataTable("home_factions", [
            Col("faction", "Auction house", width=170),
            Col("auctions", "Auctions", "num"), Col("items", "Items", "num"),
            Col("value", "Total value", "money", width=150),
            Col("sold", "Sold today", "num"), Col("sold_value", "Sold today (money)", "money",
                                                  width=150),
        ], self.prefs)
        self.alerts = DataTable("home_alerts", [
            Col("name", "Item", width=200), Col("price", "Lowest now", "money", width=130),
            Col("reason", "Why", width=220), Col("time", "Download", "time"),
        ], self.prefs)
        self.alerts.activated.connect(lambda r: shared.open_item(r["item_id"], r["suffix"]))
        self.sellers = DataTable("home_sellers", [
            Col("name", "Item", width=200), Col("velocity_per_hour", "Sales / hour", "rate"),
            Col("p50", "Median sale", "money", width=120),
            Col("min_price_now", "Lowest now", "money", width=120),
            Col("grade", "Confidence"),
        ], self.prefs)
        self.sellers.activated.connect(lambda r: shared.open_item(r["item_id"], r["suffix"]))
        self.deals = DataTable("home_deals", [
            Col("name", "Item", width=200), Col("min_price_now", "Buy now", "money", width=120),
            Col("price_vs_normal", "vs usual", "signed"),
            Col("max_price", "Resell up to", "money", width=120),
        ], self.prefs)
        self.deals.activated.connect(lambda r: shared.open_item(r["item_id"], r["suffix"]))
        more_deals = QPushButton("All opportunities")
        more_deals.clicked.connect(lambda: shared.go("opportunities"))
        watch = QPushButton("Watchlist")
        watch.clicked.connect(lambda: shared.go("watchlist"))
        grid.addWidget(_box("By auction house (latest data)", self.factions), 0, 0)
        grid.addWidget(_box("Price alerts of your watchlist", self.alerts, watch), 0, 1)
        grid.addWidget(_box("Best sellers (sales x price)", self.sellers), 1, 0)
        grid.addWidget(_box("Opportunities: cheap now, sells well", self.deals, more_deals), 1, 1)
        grid.setRowStretch(0, 1)
        grid.setRowStretch(1, 2)
        holder = QWidget()
        holder.setLayout(grid)
        self.add(holder, 1)
        shared.alerts_changed.connect(self._fill_alerts)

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
        self.load_async((self.shared.ctx, self.prefs["opportunity_discount"]), self._load,
                        self._show)

    def _load(self, params) -> dict:
        """In a thread: everything the page shows."""
        ctx, discount = params
        data = self.data
        start = today_start()
        return {
            "totals": data.latest_totals(), "usage": data.api_usage(),
            "sales": data.sales_since(start), "sold": data.sold_since(ctx, start),
            "ingame": next((x for x in data.ingame_scans(20) if x["status"] == "complete"),
                           None),
            "factions": data.faction_totals(),
            "sellers": self._named(data.top_sellers(ctx, 10)),
            "deals": self._named(data.opportunities(ctx, discount, limit=10)),
            "houses": data.house_status(),
        }

    def _show(self, d: dict) -> None:
        data_time, auctions, value = d["totals"]
        usage = d["usage"]
        if data_time:
            ago = fmt.duration(max(0, time.time() - data_time))
            data_sub = f"{ago} ago, {fmt.time_text(data_time)[:10]}"
        else:
            data_sub = "no download yet"
        interval = self.shared.actions.get("interval", lambda: 15)()
        nxt = (fmt.time_text(usage.last_run_at + interval * 60)[-5:] if usage.last_run_at
               else "soon")
        self.cards["data"].set(fmt.time_text(data_time)[-5:] if data_time else "–",
                               f"{data_sub}  ·  next download {nxt}")
        self._fill_mine()
        self.cards["auctions"].set(fmt.num(auctions), "every auction house")
        self.cards["value"].set(fmt.format_money(value).split(" ")[0] if value else "–",
                                fmt.format_money(value))
        sales = {r["market"]: r for r in d["sales"]}
        sold, money = d["sold"]
        self.cards["sold"].set(fmt.num(sold), f"{fmt.format_money(money)}"
                               f"  ·  {self.shared.context_text()}")
        scan = d["ingame"]
        if scan:
            stored = scan["rows_stored"] or 0
            matched = f"{scan['matched'] / stored:.0%} matched" if stored else "summary only"
            self.cards["ingame"].set(fmt.time_text(scan["started_at"])[-5:],
                                     f"{scan['house_label']}  ·  {fmt.num(scan['auction_count'])}"
                                     f" auctions  ·  {matched}")
        else:
            self.cards["ingame"].set("–", "none yet: scan in the game with the addon")
        rows = []
        for market, _t, _houses, f_auctions, items, f_value in sorted(
                d["factions"], key=lambda r: markets.order(r[0])):
            s = sales.get(market, {})
            rows.append({"faction": markets.long_name(market),
                         "auctions": f_auctions, "items": items, "value": f_value,
                         "sold": s.get("sold"), "sold_value": s.get("sold_value")})
        self.factions.set_rows(rows)
        self.sellers.set_rows(d["sellers"])
        self.deals.set_rows(d["deals"])
        self._fill_alerts()
        self._fill_notice(d["houses"], bool(data_time))

    def _fill_alerts(self) -> None:
        self.alerts.set_rows([{"item_id": a.item_id, "suffix": a.suffix, "name": a.name,
                               "price": a.price, "reason": a.reason, "time": a.data_time}
                              for a in self.shared.alerts])

    def _fill_notice(self, houses, has_data: bool) -> None:
        parts = []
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
