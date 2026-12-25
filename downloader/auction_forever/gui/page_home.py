"""Today: what to do now (the home page)."""

from __future__ import annotations

import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QMessageBox, QPushButton

from .. import alerts, broker_export, fmt, preview
from .core import region_view, rows_region, rows_stale, saved_text
from .page import Page
from .widgets import Card, Col, DataTable, card_row, label

EMPTY = ("Nothing to do now. Your auctions are fine, no alert fired and nothing in your bags or"
         " on the market pays enough. Log in with Price Broker Forever so the app sees your"
         " bags.")
# Preview never reads the game's files (N-05): logging in changes nothing here.
EMPTY_PREVIEW = ("Nothing to do now with the data of the copy. In preview the app does not"
                 " read the game's files or download, so this list changes only with the"
                 " copy's data.")


def push_text(info: dict) -> str:
    """The "Prices sent to the addon" line; in preview the saved history and
    that nothing is sent now (PO 24-12)."""
    line = broker_export.push_line(info)
    if not preview.active():
        return line
    return f"{line} {preview.NOTHING_SENT} (game sync is disabled)."


PUSH_REFRESH_MS = 15_000  # the "x min ago" of the last price push is redrawn this often


ACTION_ORDER = {"Repost lower": 0, "Let it expire, then repost": 1, "Priced low": 1,
                "Alert": 2, "Sell": 3, "Buy": 3}


def actions(listed: list[dict], held: list[dict], flips: list[dict],
            alerts_now: list[dict]) -> list[dict]:
    """The Today list: one row per thing to do, auctions to fix first, then
    the price alerts, then what pays most (selling from the bags, flips).
    Each row: decision, name, why, price (to post or pay at most), gold
    (expected after the cut), go (where a double click leads), item_id."""
    rows = []
    for r in listed:
        if r.get("tone") not in ("red", "amber") or r.get("advice") == "Wait":
            continue
        why = [r.get("character") or ""]
        if r.get("cheaper_units"):
            why.append(f"{fmt.num(r['cheaper_units'])} units cheaper")
        elif r.get("undercut") and r["undercut"] not in ("Cheapest", "Only you"):
            why.append(f"{r['undercut']} above the cheapest")
        rows.append({"decision": r.get("advice"), "item_id": r.get("item_id"),
                     "suffix": r.get("suffix"), "name": r.get("name"),
                     "units": r.get("quantity"), "market": r.get("market_key"),
                     "why": ", ".join(w for w in why if w) or "your auction",
                     "price": r.get("suggested"),
                     "gold": r.get("repost_net") or r.get("expected_net"), "go": "auctions"})
    for a in alerts_now:
        rows.append({"decision": "Alert", "item_id": a["item_id"], "suffix": a.get("suffix"),
                     "name": a.get("name"), "units": None, "why": a.get("reason") or "",
                     "price": a.get("price"), "gold": None, "go": "item"})
    for h in held:
        row = {"decision": "Sell", "item_id": h["item_id"], "suffix": h.get("suffix"),
               "name": h.get("name"), "units": h.get("units"),
               "market": h.get("sell_market"),
               "why": "in your bags, bank or mail", "price": h.get("price"),
               "gold": h.get("value"), "go": "assistant"}
        if "sell_prob_24h" in h:
            # the new Today's Analyst column "Sells in 24 h" (D-F2-04), display
            # only; the classic Today's held rows never carry it, so its rows,
            # columns and queue are unchanged
            row["sell_prob_24h"] = h["sell_prob_24h"]
        rows.append(row)
    for f in flips:
        rows.append({"decision": "Buy", "item_id": f["item_id"], "suffix": f.get("suffix"),
                     "name": f.get("name"), "units": f.get("flip_units"),
                     "why": f"resell at {fmt.format_money(f.get('flip_resell'))}"
                            if f.get("flip_resell") else "flip",
                     "price": f.get("flip_max_buy"), "gold": f.get("flip_profit"),
                     "go": "item"})
    rows.sort(key=lambda r: (ACTION_ORDER.get(r["decision"], 3), -(r.get("gold") or 0)))
    return rows


def row_menu(shared, row: dict | None, shown_region=None) -> list:
    """The right-click menu of a Today row. Add to sell queue uses the row's
    own market and units, never a price (report 45, PO decisions 9 and 14);
    a Buy or Alert row sells nothing you hold, so it has none. A row of an
    auction you have listed (Repost lower, Priced low, "Let it expire, then
    repost") has none either: that auction is still up, so it leads to My
    auctions instead (decision 11). shown_region(): the region the rows were
    read for, asked at click time (ECO-F5); None: the active region."""
    go = (row or {}).get("go")
    if go == "auctions":
        first = [("Open in My auctions", lambda _r: shared.go("sell/auctions"))]
    elif (row or {}).get("decision") in ("Buy", "Alert"):
        first = []
    else:
        first = [("Add to sell queue (Price Broker)", lambda r: shared.queue_to_sell(
            r["item_id"], r.get("suffix"), r.get("units"), market=r.get("market"),
            region=(shown_region() or "") if shown_region is not None else None))]
    return first + [
        ("Open the item sheet", lambda r: shared.open_item(r["item_id"], r.get("suffix"))),
        ("Sell (posting assistant)", lambda r: shared.open_item(
            r["item_id"], r.get("suffix"), "assistant"))]


def _refused(page) -> bool:
    """True when the Sell rows shown are not of the active region (ECO-F5):
    nothing is queued, and Today reads the active region."""
    stale = rows_stale(page)
    if not stale:
        return False
    page._region_check()
    page.refresh()
    page.shared.status.emit(stale)
    return True


def queue_summary(plan: dict) -> str:
    """The summary shown before the Today button changes the sell queue."""
    def names(rows, limit=5):
        shown = ", ".join(str(r.get("name") or r["item_id"]) for r in rows[:limit])
        return shown + (f" and {len(rows) - limit} more" if len(rows) > limit else "")

    add = len(plan["new"]) + len(plan["rearm"])
    lines = [f"Queue {add} item(s) at Price Broker's live price (no price is sent: the"
             " addon decides it in the game)?"]
    if plan["new"]:
        lines.append(f"New: {len(plan['new'])} ({names(plan['new'])}).")
    if plan["rearm"]:
        lines.append(f"Posted before, queued again: {len(plan['rearm'])}"
                     f" ({names(plan['rearm'])}).")
    if plan["kept"]:
        lines.append(f"Already in the queue, kept as they are: {len(plan['kept'])}"
                     f" ({names(plan['kept'])}).")
    if plan["conflict"]:
        lines.append(f"In the queue with other units or a stored price, kept as they are:"
                     f" {len(plan['conflict'])} ({names(plan['conflict'])}). Remove them in"
                     " Sell, Sell queue to queue them again.")
    if plan["skipped"]:
        why: dict[str, int] = {}
        for r in plan["skipped"]:
            why[r["why"]] = why.get(r["why"], 0) + 1
        lines.append(f"Left out: {len(plan['skipped'])} ("
                     + ", ".join(f"{k} {n}" for k, n in why.items())
                     + "). Only items you hold are queued; your listed auctions are handled"
                     " in Sell, My auctions.")
    return "\n".join(lines)


class HomePage(Page):
    key = "home"
    title = "Today"
    subtitle = ("What to do now, most valuable first. Auctions to post again come first,"
                " then your price alerts, then what pays most: items in your bags to sell and"
                " flips to buy. Double-click a row to act on it (the posting assistant, the"
                " item sheet or My auctions). Totals of the market are in Explore.")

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
            "mine": Card("To fix", "Your auctions listed now and how many need attention"
                         " (repost lower, priced low). Click to open Sell, My auctions."),
            "holdings": Card("Worth selling", "What your characters hold, worth after the cut"
                             " (Price Broker Forever saves it). Click to open Sell, In your"
                             " bags."),
            "flips": Card("Flips to buy", "Flips that pass every check now. Click to open Buy,"
                          " Flips."),
            "profit": Card("Made in 7 days", "Sales after the cut minus lost deposits minus"
                           " purchases, last 7 days. Click to open Results, Profit."),
            "ingame": Card("In game", "Newest scan of the in-game addon and how much of it"
                           " matched the API. Click to open Data & health, In-game scans."),
        }
        for key, page in (("mine", "sell/auctions"), ("holdings", "sell/bags"),
                          ("profit", "results/profit"), ("flips", "buy/flips"),
                          ("ingame", "data/ingame")):
            self.cards[key].setCursor(Qt.PointingHandCursor)
            self.cards[key].mousePressEvent = lambda _e, p=page: shared.go(p)
        shared.my_auctions_changed.connect(self._fill_mine)
        self.add(card_row(list(self.cards.values())))
        head = label("What to do now", name="SectionTitle")
        head.setStyleSheet("font-weight: 600; font-size: 11pt;")
        self.add(head)
        self.table = DataTable("today_actions", [
            Col("decision", "Decision", "decision", "Repost lower / Priced low: one of your"
                " auctions. Alert: a price alert of your watchlist. Sell: in your bags. Buy:"
                " a flip that passes every check", 130),
            Col("name", "Item", width=220),
            Col("units", "Units", "num"),
            Col("why", "Why", width=240),
            Col("price", "Price", "money", "Price to post at (Sell, Repost) or to pay at most"
                " (Buy); the price now for an alert", 120),
            Col("gold", "Expected gold", "money", "After the cut: worth of the units (Sell),"
                " gold if posted again (Repost), net profit (Buy)", 130),
            Col("item_id", "Item ID", "id", hidden=True),
        ], self.prefs, row_menu=lambda row: row_menu(shared, row, self._row_region))
        self.table.activated.connect(self._act)
        self.table.set_empty(EMPTY_PREVIEW if preview.active() else EMPTY)
        self.add(self.table, 1)
        queue = QPushButton("Queue the Sell rows (live price)", objectName="Primary")
        queue.setToolTip("Every Sell row (items in your bags, bank or mail) goes to the sell"
                         " queue of Price Broker Forever, in its own auction house, without a"
                         " price: in the game the addon decides the price live, shows them"
                         " first and moves to the next one after each Post. Items already in"
                         " the queue are kept as they are; your listed auctions are handled in"
                         " Sell, My auctions. You see a summary before anything changes.")
        queue.clicked.connect(self._queue_all)
        self.head_right.addWidget(queue)
        self.queue_button = queue
        # ECO-F5: the region the Sell rows shown were read for; the sell queue
        # is written only for it, and only while it is the active region
        self._shown_region: str | None = None
        shared.region_changed.connect(self._region_check)
        self.days = DataTable("today_days", [
            Col("day", "Day"), Col("sales", "Sales (after cut)", "money", width=140),
            Col("deposits", "Lost deposits", "money", width=120),
            Col("bought", "Purchases", "money", width=120),
            Col("cash", "Result", "money", width=120),
        ], self.prefs)   # kept for Results; not shown on Today
        self.days.hide()
        self._listed: list[dict] = []
        self._held: list[dict] = []
        self._flips: list[dict] = []
        shared.alerts_changed.connect(self._fill_actions)

    def _act(self, row: dict) -> None:
        if row.get("go") == "auctions":
            self.shared.go("sell/auctions")
        elif row.get("go") == "assistant":
            self.shared.open_item(row["item_id"], row.get("suffix"), "assistant")
        else:
            self.shared.open_item(row["item_id"], row.get("suffix"))

    # -- the region the rows belong to ------------------------------------------
    def _row_region(self) -> str | None:
        """The region of the rows shown, for a row action at click time. A
        stale one is refused by queue_to_sell; the page then reads again."""
        if rows_stale(self):
            self.refresh()
        return self._shown_region

    def _region_check(self) -> None:
        self.queue_button.setEnabled(not rows_stale(self))

    def _queue_all(self) -> None:
        """Report 45 (PO decision 11): only the rows that sell what you hold
        (Sell) go to the queue, each in its own market, without a price; a
        summary is shown first and nothing changes without Confirm."""
        if _refused(self):
            return   # never queued in another region
        region = rows_region(self)
        wanted = [{"item_id": r["item_id"], "suffix": r.get("suffix") or "",
                   "units": r.get("units"), "market": r.get("market"),
                   "name": r.get("name") or f"Item {r['item_id']}",
                   "skip": None if r.get("decision") == "Sell" else r.get("decision") or "other"}
                  for r in self.table.rows()]
        plan = self.shared.queue_plan(wanted)
        text = queue_summary(plan)
        if not (plan["new"] or plan["rearm"]):
            self.shared.status.emit(" ".join(["Nothing to add to the sell queue."]
                                             + text.splitlines()[1:]))
            return
        answer = QMessageBox.question(
            self, "Queue the Sell rows", text,
            QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel)
        if answer != QMessageBox.Yes:
            self.shared.status.emit("Sell queue not changed.")
            return
        if _refused(self):
            return   # the region changed while the question was open
        added = self.shared.apply_queue(plan, region=region)
        kept = len(plan["kept"]) + len(plan["conflict"])
        self.shared.status.emit(f"{added} added to the sell queue, {kept} kept as they were."
                                f" {saved_text(self.shared.store)}")

    def _fill_actions(self) -> None:
        alerts_now = [{"item_id": a.item_id, "suffix": a.suffix, "name": a.name,
                       "price": a.price, "reason": a.reason} for a in self.shared.alerts]
        self.table.set_rows(actions(self._listed, self._held, self._flips, alerts_now),
                            context=self.table_context(self.loaded_params()))

    def main_table(self):
        return self.table

    def _fill_push(self) -> None:
        """Top line: last time prices went to the addon, and how long ago (live)."""
        info = broker_export.load_status(self.data.db_path.parent)
        self.push.setText(push_text(info))
        failed = bool(info.get("error"))
        self.push.setStyleSheet("font-weight: 600;" + (" color: #d9822b;" if failed else ""))

    def _fill_mine(self) -> None:
        s = self.shared.my_summary
        self._listed = self._named(list(getattr(self.shared, "my_listed", None) or []))
        if s is None:
            self.cards["mine"].set("–", "open My auctions")
        else:
            attention = s.get("attention", 0)
            self.cards["mine"].set(
                f"{attention} to fix" if attention else "all fine",
                f"{s.get('listed', 0):,} listed",
                "red" if s.get("repost") else ("orange" if attention else "green"))
        self._fill_actions()

    @staticmethod
    def _named(rows: list[dict]) -> list[dict]:
        for r in rows:
            name = r.get("name") or r.get("wowhead_name") or f"Item {r['item_id']}"
            r["name"] = f"{name} {r['suffix']}" if r.get("suffix") else name
        return rows

    def refresh(self) -> None:
        # ECO-F5: the region is taken here, once; the loader reads it and the
        # rows are stamped with it, so they are always of the region stamped
        region = self.data.region
        self.load_async((self.shared.ctx, region), self._load,
                        lambda d: self._show(d, region))

    def _load(self, params) -> dict:
        """In a thread: everything the page shows, for the region taken when
        the load started (never the one active when the thread reads)."""
        ctx, region = params
        data = region_view(self.data, region)
        return {
            "totals": data.latest_totals(), "usage": data.api_usage(),
            "ingame": next((x for x in data.ingame_scans(20) if x["status"] == "complete"),
                           None),
            "deals": self._named(data.opportunities(ctx, limit=10)),
            "portfolio": data.portfolio(ctx.market, 7),
            "houses": data.house_status(),
        }

    def _show(self, d: dict, region: str | None = None) -> None:
        self._shown_region = region
        data_time, _auctions, _value = d["totals"]
        pf = d["portfolio"]
        s = pf.summary
        held = [h for h in pf.holdings if h.get("value")]
        self.cards["holdings"].set(fmt.format_money(s.get("value")) if s.get("value") else "–",
                                   f"{len(held)} items in your bags" if held else
                                   "bags not saved yet")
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
            ago = time.time() - (scan["started_at"] or 0)
            self.cards["ingame"].set(fmt.time_text(scan["started_at"])[-5:],
                                     ("scan again" if ago > 6 * 3600
                                      else matched),
                                     "orange" if ago > 6 * 3600 else None)
        else:
            self.cards["ingame"].set("–", "no scan yet", "orange")
        self._held = held[:30]
        self._flips = deals
        self.days.set_rows(pf.days, context=self.table_context(self.loaded_params()))
        self._fill_mine()
        self._fill_push()
        self._fill_notice(d["houses"], data_time)
        self._region_check()

    def _fill_notice(self, houses, data_time) -> None:
        has_data = bool(data_time)
        parts = []
        if has_data and alerts.is_stale(data_time):
            parts.append(f"The newest data is {fmt.duration(time.time() - data_time)} old:"
                         " prices and chances may be out of date. "
                         + (preview.DOWNLOADS_OFF if preview.active()
                            else "Download now (Ctrl+D)."))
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
            parts.append("No data yet. " + preview.DOWNLOADS_OFF if preview.active() else
                         "No data yet. The first download starts by itself; it can take a"
                         " few minutes.")
        self.notice.setText("  ·  ".join(parts))
        self.notice.setVisible(bool(parts))
