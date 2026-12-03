"""My auctions: the auctions of your characters, whether each price is
right, and what you sold (myauctions.py)."""

from __future__ import annotations

from PySide6.QtWidgets import QPushButton, QTabWidget, QVBoxLayout, QWidget

from .. import fmt
from ..fmt import format_money
from .page import Page
from .theme import colors
from .widgets import Card, Col, DataTable, card_row, label

TASK = "Analysing my auctions"
OUTCOME_TEXT = {"sold": "Sold", "expired": "Expired", "cancelled": "Cancelled",
                "unknown": "Ended (sold or expired)", "gone": "Gone (sold or cancelled)",
                "expired?": "Probably expired"}


class MyAuctionsPage(Page):
    key = "myauctions"
    title = "My auctions"
    subtitle = ("The auctions of your characters and whether their price is right. The game"
                " names the seller only of your own auctions, so they come from your in-game"
                " scans (Auction Forever Scanner: scan at the auction house after posting) and"
                " are then followed in every download. Results come from your mailbox.")

    def __init__(self, shared, parent=None):
        super().__init__(shared, parent)
        self.result = None
        self.update_button = QPushButton("Analyse again", objectName="Primary")
        self.update_button.setToolTip("Read your auctions and analyse them again")
        self.update_button.clicked.connect(self.refresh)
        self.head_right.addWidget(self.update_button)
        self.cards = {
            "listed": Card("Listed now", "Your auctions listed now (seen in your in-game"
                           " scans and still in the latest download)"),
            "attention": Card("Need attention", "Auctions to repost lower or priced too low"),
            "expected": Card("Expected gold", "Gold you can expect from the auctions listed"
                             " now: price x chance to sell in their time left, after the cut"),
            "net7": Card("Gold made, 7 days", "Net gold of your sales from the mailbox"),
            "net30": Card("Gold made, 30 days"),
            "through": Card("Sold, 30 days", "Share of your auctions that sold (the rest"
                            " expired or were cancelled), from the mailbox"),
        }
        self.add(card_row(list(self.cards.values())))
        self.note = label("", muted=True, wrap=True)
        self.add(self.note)

        self.tabs = QTabWidget()
        listed = QWidget()
        lay = QVBoxLayout(listed)
        lay.setContentsMargins(0, 6, 0, 0)
        self.listed = DataTable("my_listed", [
            Col("advice", "Advice", width=150),
            Col("name", "Item", width=190), Col("suffix", "Modifier"),
            Col("character", "Character"),
            Col("quantity", "Units", "num"),
            Col("unit_price", "My price / unit", "money", width=120),
            Col("lowest_other", "Lowest of others", "money", "The cheapest unit other sellers"
                " list now", 120),
            Col("undercut", "vs lowest", tip="Cheapest: nobody sells cheaper. Otherwise how much"
                " above the lowest price of others you are"),
            Col("cheaper_units", "Units cheaper", "num", "Units of other sellers listed below"
                " your price: they are bought before yours"),
            Col("hours_high", "Time left (up to)", "hours_dur", "From the time left the game"
                " showed when it was last seen"),
            Col("chance_left", "Sells in time left", "pct", "Chance it sells before it"
                " expires, from the sell-time model of the item"),
            Col("chance_24h", "Sells in 24 h", "pct", "Chance it sells within 24 h at this"
                " price"),
            Col("suggested", "Suggested price", "money", "Highest price that sells within 24 h"
                " with your chance (80 %)", 120),
            Col("suggested_chance", "Chance at suggested", "pct", hidden=True),
            Col("repost_listing", "Post for", tip="Listing time to choose when you post it"
                " again at the suggested price (lowest expected cost of re-posting)"),
            Col("when", "When to sell", tip="Sell now, or wait for a better hour or day"
                " (Formulas & methodology, section 13)", width=110),
            Col("unsold_streak", "Unsold in a row", "num", "Your auctions of this item that"
                " came back unsold (expired or cancelled) since its last sale"),
            Col("p50", "Usual sale price", "money", "Median price of genuine sales", 120),
            Col("expected_net", "Expected gold", "money", "Price x units x chance in the time"
                " left, after the 5 % cut", 120),
            Col("repost_net", "If reposted", "money", "Expected gold if posted again at the"
                " suggested price (24 h), after the cut and a new deposit", 120),
            Col("market", "Auction house", hidden=True),
            Col("seen_at", "Last seen", "time", hidden=True),
            Col("item_id", "Item ID", "id", hidden=True),
        ], self.prefs, row_menu=self._menu)
        self.listed.set_style(self._style)
        self.listed.activated.connect(self._open)
        self.listed.current_changed.connect(self._show_why)
        lay.addWidget(self.listed, 1)
        self.why = label("Select an auction to see why.", muted=True, wrap=True)
        lay.addWidget(self.why)
        self.tabs.addTab(listed, "Listed now")

        self.ended = DataTable("my_ended", [
            Col("outcome_text", "Result", width=170),
            Col("name", "Item", width=190), Col("suffix", "Modifier"),
            Col("character", "Character"),
            Col("quantity", "Units", "num"),
            Col("unit_price", "Price / unit", "money", width=120),
            Col("total", "Total", "money", width=120),
            Col("ended_at", "Ended", "time"),
            Col("item_id", "Item ID", "id", hidden=True),
        ], self.prefs, row_menu=self._menu)
        self.ended.activated.connect(self._open)
        self.tabs.addTab(self.ended, "Ended lately")

        self.history = DataTable("my_history", [
            Col("name", "Item", width=190),
            Col("sold", "Sold", "num"), Col("expired", "Expired", "num"),
            Col("cancelled", "Cancelled", "num"),
            Col("sell_through", "Sold %", "pct", "Auctions sold out of all that ended"),
            Col("unsold_streak", "Unsold in a row", "num", "Expired or cancelled since the"
                " last sale (counted over the days of Settings > Duration and timing)"),
            Col("units_sold", "Units sold", "num"),
            Col("avg_price", "Average price", "money", width=120),
            Col("net", "Net gold", "money", "After the auction house cut", 120),
            Col("last", "Last result", "time"),
            Col("characters", "Characters"),
            Col("item_id", "Item ID", "id", hidden=True),
        ], self.prefs, row_menu=self._menu)
        self.history.set_style(self._history_style)
        self.history.activated.connect(self._open)
        self.tabs.addTab(self.history, "My results (30 days)")
        self.add(self.tabs, 1)
        shared.tasks_changed.connect(
            lambda: self.update_button.setEnabled(not shared.busy(TASK)))

    # -- reading -------------------------------------------------------------
    def refresh(self) -> None:
        if self.shared.busy(TASK):
            return
        self.note.setText("Reading your auctions...")
        self.shared.run_task(TASK, lambda report: self.data.my_auctions(report), self._show,
                             lambda message: self.note.setText(message))

    def _show(self, result) -> None:
        self.result = result
        s = result.summary
        self.shared.my_summary = s
        if self.shared.window is not None:
            self.shared.window.my_attention = s.get("attention", 0)
            self.shared.window._update_badges()
        self.shared.my_auctions_changed.emit()
        c = self.cards
        c["listed"].set(fmt.num(s.get("listed", 0)),
                        f"{format_money(s.get('listed_value'))} listed" if s.get("listed")
                        else "none seen")
        c["attention"].set(fmt.num(s.get("attention", 0)),
                           f"{s.get('repost', 0)} to repost lower" if s.get("repost") else "",
                           "red" if s.get("repost") else ("orange" if s.get("attention")
                                                           else None))
        c["expected"].set(format_money(s.get("expected")) if s.get("listed") else "–",
                          "after the cut, if nothing changes")
        c["net7"].set(format_money(s.get("net_7d")), f"{s.get('sold_7d', 0)} sales")
        c["net30"].set(format_money(s.get("net_30d")), f"{s.get('sold_30d', 0)} sales,"
                       f" {s.get('expired_30d', 0)} expired")
        through = s.get("sell_through_30d")
        c["through"].set(fmt.pct(through) if through is not None else "–", "of your auctions",
                         None if through is None else "green" if through >= 0.8 else "orange")
        scan = fmt.time_text(result.last_scan) if result.last_scan else "never"
        chars = ", ".join(result.characters) or "none yet"
        self.note.setText(f"Your characters: {chars}. Latest in-game scan: {scan}. Auctions"
                          " posted after it show up after your next scan at the auction house.")
        self.listed.set_rows(result.listed)
        for r in result.ended:
            r["outcome_text"] = OUTCOME_TEXT.get(r.get("outcome"), r.get("outcome") or "")
        self.ended.set_rows(result.ended)
        self.history.set_rows(result.history)
        self.tabs.setTabText(0, f"Listed now ({len(result.listed)})")
        self.tabs.setTabText(1, f"Ended lately ({len(result.ended)})")
        self._show_why(self.listed.current())

    # -- rows ------------------------------------------------------------------
    def _style(self, row):
        c = colors()
        tone = row.get("tone")
        if tone == "red":
            return c["red_bg"], c["red"]
        if tone == "amber":
            return c["orange_bg"], c["orange"]
        if tone == "green":
            return c["green_bg"], c["green"]
        return None, None

    def _history_style(self, row):
        through = row.get("sell_through")
        if through is not None and through < 0.5:
            c = colors()
            return c["orange_bg"], c["orange"]
        return None, None

    def _show_why(self, row) -> None:
        if not row:
            self.why.setText("Select an auction to see why.")
            return
        self.why.setText(f"<b>{row['name']}</b> ({row['quantity']} x"
                         f" {format_money(row['unit_price'])}): <b>{row['advice']}</b>. "
                         f"{row.get('why') or ''}")

    def _open(self, row) -> None:
        self.shared.open_item(row["item_id"], row.get("suffix") or "")

    def _menu(self, _row):
        return [("Open item sheet", self._open),
                ("Sell (posting assistant)", lambda r: self.shared.open_item(
                    r["item_id"], r.get("suffix") or "", "assistant"))]

    def main_table(self):
        return self.tabs.currentWidget() if isinstance(self.tabs.currentWidget(), DataTable) \
            else self.listed
