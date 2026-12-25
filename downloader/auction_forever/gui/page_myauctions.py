"""My auctions: the auctions of your characters, whether each price is
right, and what you sold (myauctions.py)."""

from __future__ import annotations

import html

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QPushButton, QTabWidget, QVBoxLayout, QWidget

from .. import fmt, myauctions
from ..fmt import format_money
from .core import region_view, rows_region, rows_stale
from .page import Page
from .theme import colors
from .widgets import Card, Col, DataTable, card_row, label, pro_toggle

# Advice of an auction still up that is not queued for selling (report 45,
# PO decision 11): what to do with it is the advice itself.
QUEUE_NOT_OFFERED = (myauctions.REPOST, myauctions.CHEAP, myauctions.ENDING)

TASK = "Analysing my auctions"
SELL_TASK = "Reading my selling results"
OUTCOME_TEXT = {"sold": "Sold", "expired": "Expired", "cancelled": "Cancelled",
                "unknown": "Ended (sold or expired)", "gone": "Gone (sold or cancelled)",
                "expired?": "Probably expired"}


def queue_row(page, r) -> None:
    """Add to sell queue with the auction's own market and the region its
    rows were read for (ECO-F5): rows of another region than the active one
    add nothing, and the page reads again."""
    stale = rows_stale(page)
    if stale:
        page.shared.status.emit(stale)
        page.note.setText(stale)
        if not page.shared.busy(TASK):
            page.refresh()
        return
    page.shared.queue_to_sell(r["item_id"], r.get("suffix") or "", r.get("quantity"),
                              market=r.get("market_key"), region=rows_region(page))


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
        # ECO-F5: the region the auctions shown were read for; Add to sell
        # queue writes only for it, and only while it is the active region
        self._shown_region: str | None = None
        self.update_button = QPushButton("Analyse again", objectName="Primary")
        self.update_button.setToolTip("Read your auctions and analyse them again")
        self.update_button.clicked.connect(self.refresh)
        self.head_right.addWidget(pro_toggle(self.prefs))
        self.head_right.addSpacing(12)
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
            Col("advice", "Decision", "decision", "What to do with this auction (the line under the"
                " table says why)", 150),
            Col("name", "Item", width=190), Col("suffix", "Modifier", pro=True),
            Col("character", "Character"),
            Col("quantity", "Units", "num"),
            Col("unit_price", "My price / unit", "money", width=120),
            Col("lowest_other", "Lowest of others", "money", "The cheapest unit other sellers"
                " list now", 120),
            Col("undercut", "vs lowest", tip="Cheapest: nobody sells cheaper. Otherwise how much"
                " above the lowest price of others you are", pro=True),
            Col("cheaper_units", "Units cheaper", "num", "Units of other sellers listed below"
                " your price: they are bought before yours", pro=True),
            Col("hours_high", "Time left (up to)", "hours_dur", "From the time left the game"
                " showed when it was last seen", pro=True),
            Col("chance_left", "Sells in time left", "pct", "Chance it sells before it"
                " expires, from the sell-time model of the item", pro=True),
            Col("chance_24h", "Sells in 24 h", "pct", "Chance it sells within 24 h at this"
                " price"),
            Col("suggested", "Suggested price", "money", "Highest price that sells within 24 h"
                " with your chance (80 %)", 120),
            Col("suggested_chance", "Chance at suggested", "pct", hidden=True),
            Col("repost_listing", "Post for", tip="Listing time to choose when you post it"
                " again at the suggested price (lowest expected cost of re-posting)", pro=True),
            Col("when", "When to sell", tip="Sell now, or wait for a better hour or day"
                " (Formulas & methodology, section 13)", width=110),
            Col("unsold_streak", "Unsold in a row", "num", "Your auctions of this item that"
                " came back unsold (expired or cancelled) since its last sale", pro=True),
            Col("p50", "Usual sale price", "money", "Median price of genuine sales", 120, pro=True),
            Col("expected_net", "Expected gold", "money", "Price x units x chance in the time"
                " left, after the 5 % cut", 120, pro=True),
            Col("repost_net", "If reposted", "money", "Expected gold if posted again at the"
                " suggested price (24 h), after the cut and a new deposit", 120,
                pro=True),
            Col("seen_from", "Seen in", tip="In-game scan: a scan of the Auction Forever"
                " Scanner listed it. Your post: posted with Price Broker after the latest"
                " scan, shown from its log until a scan sees it", pro=True),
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
        self.tabs.addTab(self._build_selling(), "Selling results")
        self.add(self.tabs, 1)
        # A method, not a lambda: the connection ends with the page (UX N-10:
        # a window that failed to start leaves nothing connected behind).
        shared.tasks_changed.connect(self._update_button_state)

    def _update_button_state(self) -> None:
        self.update_button.setEnabled(not self.shared.busy(TASK))

    def _build_selling(self) -> QWidget:
        """Selling results: posts made with Price Broker Forever, what they
        earned, what the auction house kept and the extra margin over the
        cheapest auction (sellresults.py)."""
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 6, 0, 0)
        self.sell_cards = {
            "posted": Card("Posted", "Auctions posted with the Price Broker tab of Price Broker"
                           " Forever in the period (Settings > My auctions and alerts)"),
            "deposits": Card("Deposits paid", "Paid to post; returned with each sale, lost"
                             " when the auction expires or is cancelled"),
            "kept": Card("Kept by the auction house", "Cut of your sales + deposits you did"
                         " not get back"),
            "gross": Card("Gross sales", "What buyers paid for the units sold"),
            "net": Card("Net earned", "Gross - cut - deposits lost"),
            "extra": Card("Extra margin", "Gold the app's prices brought over selling at the"
                          " cheapest other auction when you posted, after the cut"
                          " (Formulas & methodology, 9)"),
        }
        lay.addWidget(card_row(list(self.sell_cards.values())))
        self.sell_note = label("", muted=True, wrap=True)
        lay.addWidget(self.sell_note)
        # T1 / T2 (2026-12 review): promised vs achieved, results by price mode
        self.sell_checks = label("", wrap=True)
        self.sell_checks.setTextFormat(Qt.TextFormat.RichText)
        lay.addWidget(self.sell_checks)
        self.selling = DataTable("my_selling", [
            Col("posted_at", "Posted", "time"),
            Col("name", "Item", width=190), Col("suffix", "Modifier", hidden=True),
            Col("character", "Character"),
            Col("quantity", "Units", "num"),
            Col("unit_price", "My price / unit", "money", width=120),
            Col("lowest", "Cheapest other then", "money", "The cheapest unit price of the"
                " other sellers when you posted (blank: none, or the list had not loaded)",
                120),
            Col("vs_lowest", "vs cheapest", "signed", "How much above (or below) the cheapest"
                " other auction you posted"),
            Col("followed_text", "Suggested price", tip="Yes: you posted at the price the"
                " addon suggested"),
            Col("status_text", "Result", width=170),
            Col("sold", "Units sold", "num"),
            Col("gross", "Gross", "money", width=110),
            Col("cut", "AH cut", "money", width=100),
            Col("deposit", "Deposit", "money", width=100),
            Col("deposit_lost", "Deposit lost", "money", width=100),
            Col("net", "Net", "money", "Gross - cut - deposit lost", 110),
            Col("extra", "Extra margin", "money", "(price - cheapest other then) x units sold,"
                " after the cut", 110),
            Col("app_price", "App price", "money", hidden=True),
            Col("price_mode", "Price mode", hidden=True),
            Col("market_name", "Auction house", hidden=True),
            Col("item_id", "Item ID", "id", hidden=True),
        ], self.prefs, row_menu=self._menu)
        self.selling.set_style(self._selling_style)
        self.selling.activated.connect(self._open)
        lay.addWidget(self.selling, 1)
        return page

    # -- reading -------------------------------------------------------------
    def refresh(self) -> None:
        if not self.shared.busy(SELL_TASK):
            market = self.shared.ctx.market
            # what the rows mean, taken when they are read (UX-015)
            selling = self.table_context(channel=None)
            self.shared.run_task(SELL_TASK,
                                 lambda _report: self.data.sell_results(market=market),
                                 lambda result: self._show_selling(result, market, selling),
                                 lambda message: self.sell_note.setText(message))
        if self.shared.busy(TASK):
            return
        self.note.setText("Reading your auctions...")
        # ECO-F5: the region is taken here, once; the loader reads it and the
        # rows are stamped with it (_shown_region). UX-015: the selection
        # context of the tables is taken at the same moment.
        region = self.data.region
        mine = self.table_context(channel=None, every_market=True)
        self.shared.run_task(TASK, lambda report: self._load(report, region),
                             lambda result: self._show(result, region, mine),
                             lambda message: self.note.setText(message))

    def _load(self, report, region: str):
        """In a thread: your auctions in the region taken when the load
        started (never the one active when the thread reads)."""
        return region_view(self.data, region).my_auctions(report)

    def _show_selling(self, result, market: str | None = None, context=None) -> None:
        s = result.summary
        c = self.sell_cards
        days = s.get("days")
        period = f"last {days} days" if days else "all time"
        pending = s.get("listed_units", 0) + s.get("waiting_units", 0)
        c["posted"].set(fmt.num(s.get("posts", 0)),
                        f"{fmt.num(s.get('units', 0))} units, {period}"
                        + (f", {fmt.num(pending)} pending" if pending else ""))
        c["deposits"].set(format_money(s.get("deposits")),
                          f"{format_money(s.get('deposit_recovered'))} recovered,"
                          f" {format_money(s.get('deposit_lost'))} lost",
                          "orange" if s.get("deposit_lost") else None)
        share = s.get("cut_share")
        c["kept"].set(format_money(s.get("ah_kept")),
                      f"cut {format_money(s.get('cut'))}"
                      + (f" ({fmt.pct(share)} of sales)" if share is not None else "")
                      + f" + lost deposits {format_money(s.get('deposit_lost'))}")
        through = s.get("sell_through")
        c["gross"].set(format_money(s.get("gross")),
                       f"{fmt.num(s.get('units_sold', 0))} units sold"
                       + (f", {fmt.pct(through)} of those ended" if through is not None
                          else ""))
        c["net"].set(format_money(s.get("net")), "after the cut and lost deposits",
                     "green" if (s.get("net") or 0) > 0 else None)
        extra = s.get("extra") or 0
        if s.get("compared"):
            sub = f"on {s['compared']} sale(s)"
            if s.get("extra_share") is not None:
                sub += f", {fmt.pct(s['extra_share'])} over the cheapest"
            c["extra"].set(format_money(extra), sub,
                           "green" if extra > 0 else "red" if extra < 0 else None)
        else:
            c["extra"].set("–", "no sale to compare yet")
        notes = []
        if not s.get("posts"):
            notes.append("No post made with Price Broker Forever in the period yet. Post in its"
                         " Price Broker tab at the auction house, then /reload or log out so"
                         " WoW writes its file.")
        if s.get("not_compared"):
            notes.append(f"{s['not_compared']} sale(s) have nothing to compare with: no other"
                         " seller, the auction list had not loaded, or posted with a Price"
                         " Broker Forever older than 1.8.0.")
        if s.get("compared"):
            notes.append(f"{s.get('followed', 0)} of the compared sales were at the suggested"
                         f" price ({format_money(s.get('extra_followed'))} of the extra"
                         " margin).")
        if s.get("deposits_unknown"):
            notes.append(f"{s['deposits_unknown']} post(s) have no known deposit.")
        notes.append("Results come from your mailbox (Auction Forever Scanner reads it when you"
                     " open the mailbox).")
        self.sell_note.setText(" ".join(notes))
        self.sell_checks.setText(self._checks_html(result))
        for r in result.posts:
            r["followed_text"] = ("yes" if r.get("followed") else
                                  "no" if r.get("suggested") else "")
        self.selling.set_rows(result.posts, context=context)   # UX-015
        self.tabs.setTabText(self.tabs.indexOf(self.selling.parentWidget()),
                             f"Selling results ({s.get('posts', 0)})")

    @staticmethod
    def _checks_html(result) -> str:
        """T1: the chance the app promised against the share that sold in
        time; T2: what each price mode of Price Broker earned."""
        parts = []
        rows = [r for r in getattr(result, "promised", []) if r.get("cases")]
        if rows:
            cells = []
            for r in rows:
                gap = r.get("gap")
                tone = ("" if gap is None else "color:#2e9d4f" if gap >= -0.05
                        else "color:#d9822b" if gap >= -0.15 else "color:#d64545")
                hours = r.get("median_hours_to_sell")
                cells.append(
                    f"<tr><td>{html.escape(str(r['part']))}</td>"
                    f"<td align=right>{fmt.num(r['cases'])}</td>"
                    f"<td align=right>{fmt.pct(r.get('promised')) if r.get('promised') is not None else '–'}</td>"
                    f"<td align=right style='{tone}'>"
                    f"{fmt.pct(r.get('sold')) if r.get('sold') is not None else '–'}</td>"
                    f"<td align=right>{f'{hours:.1f} h' if hours is not None else '–'}</td></tr>")
            parts.append(
                "<b>Promised vs achieved</b> (your auctions: the chance the app gave when you"
                " posted against the share that sold in time; Formulas &amp; methodology, 15)"
                "<table cellspacing=6><tr><th align=left>Horizon / week</th><th>Auctions</th>"
                "<th>Promised</th><th>Sold in time</th><th>Median time to sell</th></tr>"
                + "".join(cells) + "</table>")
        modes = getattr(result, "by_mode", [])
        if modes:
            cells = []
            for m in modes:
                gph = m.get("gold_per_hour")
                through = m.get("sell_through")
                cells.append(
                    f"<tr><td>{html.escape(str(m.get('mode_name') or ''))}</td>"
                    f"<td align=right>{fmt.num(m.get('posts', 0))}</td>"
                    f"<td align=right>{fmt.pct(through) if through is not None else '–'}</td>"
                    f"<td align=right>{format_money(m.get('net'))}</td>"
                    f"<td align=right>{format_money(int(gph)) if gph is not None else '–'}</td>"
                    f"<td align=right>{format_money(m.get('extra'))}</td></tr>")
            parts.append(
                "<b>By price mode</b> (which price button of Price Broker earned more)"
                "<table cellspacing=6><tr><th align=left>Mode</th><th>Posts</th><th>Sold</th>"
                "<th>Net</th><th>Gold per hour listed</th><th>Extra margin</th></tr>"
                + "".join(cells) + "</table>")
        return "<br>".join(parts)

    def _show(self, result, region: str | None = None, mine=None) -> None:
        self.result = result
        self._shown_region = region
        s = result.summary
        self.shared.my_summary = s
        self.shared.my_listed = list(result.listed)   # Today lists the ones to fix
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
        posted = (f" {result.posted_unscanned} posted after it with Price Broker are listed"
                  " from its log." if result.posted_unscanned else "")
        self.note.setText(f"Your characters: {chars}. Latest in-game scan: {scan}.{posted}"
                          " The game writes the addons' files only on /reload or logout: after"
                          " posting or scanning, type /reload so the app sees them (a few"
                          " minutes later).")
        self.listed.set_rows(result.listed, context=mine)
        for r in result.ended:
            r["outcome_text"] = OUTCOME_TEXT.get(r.get("outcome"), r.get("outcome") or "")
        self.ended.set_rows(result.ended, context=mine)
        self.history.set_rows(result.history, context=mine)
        self.tabs.setTabText(0, f"Listed now ({len(result.listed)})")
        self.tabs.setTabText(1, f"Ended lately ({len(result.ended)})")
        self._show_why(self.listed.current())
        if region is not None and rows_stale(self):
            # read for a region changed while it was read (its reload could not
            # start then): read the active region now
            self.refresh()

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

    def _selling_style(self, row):
        c = colors()
        extra = row.get("extra")
        if row.get("status") in ("expired", "cancelled", "back"):
            return c["orange_bg"], c["orange"]
        if extra is not None and row.get("sold"):
            if extra > 0:
                return c["green_bg"], c["green"]
            if extra < 0:
                return c["red_bg"], c["red"]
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

    def _menu(self, row):
        # the auction's own market and units (report 45, PO decision 14); the
        # addon decides the price live. Not for an auction to repost (Repost
        # lower, Priced low, "Let it expire, then repost"): it is still up and
        # its advice here is what to do with it (decision 11).
        queue = [] if (row or {}).get("advice") in QUEUE_NOT_OFFERED else [
            ("Add to sell queue (Price Broker)", lambda r: queue_row(self, r))]
        return queue + [
                ("Open item sheet", self._open),
                ("Sell (posting assistant)", lambda r: self.shared.open_item(
                    r["item_id"], r.get("suffix") or "", "assistant"))]

    def main_table(self):
        return self.tabs.currentWidget() if isinstance(self.tabs.currentWidget(), DataTable) \
            else self.listed
