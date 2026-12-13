"""My auctions: the auctions of the user's own characters and how they are
doing (the My auctions page).

Where they come from: the game only names the seller of your own auctions,
so every in-game scan of the Auction Forever Scanner addon lists them
(addon_auctions rows with a seller). Each one matched to the API is then
followed in every API download (still listed, sold, expired or cancelled);
one that could not be matched is taken as still listed while the latest API
download still lists an identical auction in that house.

For each auction still listed, the item analysis of its auction house
(analysis.item_analysis: the sell-time model, own auctions left out of the
queue) gives: the units of other sellers cheaper than it, the chance it sells
in the time it has left and within 24 h, the price that sells within 24 h
with the user's chance (80 %), and from that an advice: keep, repost lower,
priced too low... The mailbox results the addon reads (my_auction_results)
give the history: what sold, expired or was cancelled, and the gold made.

Auctions posted with Price Broker Forever after the latest in-game scan of
their auction house (my_posts) are listed too, as "posted, not scanned yet",
until a scan sees them: the game writes the addons' files only on /reload
or logout, so without them a fresh post would be missing for hours.
"""

from __future__ import annotations

import math
import re
import sqlite3
import time
from dataclasses import dataclass, field

from . import analysis, markets
from . import sellmodel as sm
from .history import TIME_LEFT_HOURS
from .ownresults import TRUSTED_ID

RECENT_DAYS = 3          # in-game scans looked at for auctions still listed
HISTORY_DAYS = 30        # mailbox results summed up
MAX_LISTING_H = 24       # longest listing in WoW: Forever (2, 8 or 24 h)
CHEAP_FACTOR = 0.85      # priced low: under this share of the 24 h price (settings)
ENDING_HOURS = 2.0       # ends this soon: not worth cancelling (settings)
ADDON_TIME_LEFT = {0: "SHORT", 1: "MEDIUM", 2: "LONG", 3: "VERY_LONG", 4: "VERY_LONG"}

KEEP, REPOST, CHEAP, WAIT, UNKNOWN, ENDING = ("Keep", "Repost lower", "Priced low", "Wait",
                                              "Not enough data", "Let it expire, then repost")


@dataclass
class MyAuctions:
    listed: list = field(default_factory=list)    # auctions listed now, with the advice
    ended: list = field(default_factory=list)     # followed in the API, ended lately
    history: list = field(default_factory=list)   # mailbox results per item, 30 days
    summary: dict = field(default_factory=dict)
    characters: list = field(default_factory=list)
    last_scan: int | None = None                   # latest in-game scan (unix time)
    posted_unscanned: int = 0                       # listed from Price Broker posts only


def character_of(seller: str | None) -> str:
    """'Jhul Banker' / 'Jhul-Realm' -> 'Jhul'."""
    return re.split(r"[-\s]", seller or "", maxsplit=1)[0]


def _names(conn, ids) -> dict:
    out: dict = {}
    ids = list(set(ids))
    for i in range(0, len(ids), 500):
        part = ids[i:i + 500]
        marks = ",".join("?" * len(part))
        for sql in (f"SELECT item_id, name FROM wowhead_names WHERE item_id IN ({marks})",
                    f"SELECT item_id, name FROM items WHERE item_id IN ({marks})"):
            try:
                out.update({k: v for k, v in conn.execute(sql, part) if v})
            except sqlite3.OperationalError:
                pass
    return out


def hours_left(time_left: str | None, seen_at: int, now: float,
               first_seen: int | None = None) -> tuple[float, float]:
    """(least, most) hours an auction still has, from the time left shown
    when it was last seen."""
    low, high = TIME_LEFT_HOURS.get(time_left or "", (0, MAX_LISTING_H))
    gone = max(0.0, (now - seen_at) / 3600)
    low, high = max(0.0, low - gone), max(0.0, min(high, MAX_LISTING_H) - gone)
    if first_seen:
        high = min(high, max(0.0, (first_seen + MAX_LISTING_H * 3600 - now) / 3600))
        low = min(low, high)
    return low, high


def _own_rows(conn, region: str, since: int, mine: set) -> list[dict]:
    rows = []
    # Recent scans first, then only their rows with a seller (a small partial
    # index): a plain JOIN read every stored row of every scan. Without the
    # index (a database not opened by this version yet) the same query
    # without the hint.
    sql = ("SELECT a.scan_id, a.row_no, a.item_id, a.suffix, a.quantity, a.unit_price,"
           " a.buyout, a.time_left, a.seller, a.match, a.auction_id, s.started_at,"
           " s.api_house_id FROM addon_scans s CROSS JOIN addon_auctions a{hint}"
           " ON a.scan_id = s.scan_id"
           " WHERE a.seller != '' AND s.started_at >= ?"
           " AND (s.region = ? OR s.region IS NULL OR s.region = '')"
           " ORDER BY s.started_at")
    try:
        cur = conn.execute(sql.format(hint=" INDEXED BY ix_addon_auctions_seller"),
                           (since, region))
    except sqlite3.OperationalError:
        try:
            cur = conn.execute(sql.format(hint=""), (since, region))
        except sqlite3.OperationalError:
            return []
    cols = [d[0] for d in cur.description]
    for r in cur:
        row = dict(zip(cols, r))
        name = character_of(row["seller"])
        if mine and name not in mine and row["seller"] not in mine:
            continue
        row["character"] = name
        rows.append(row)
    return rows


def load(conn, region: str, now: float | None = None, tz=None, progress=None,
         target: float = sm.TARGET) -> MyAuctions:
    """Everything the My auctions page shows. progress(text, done, total)."""
    now = now or time.time()
    progress = progress or (lambda _t, _d=None, _n=None: None)
    out = MyAuctions()
    mine = analysis.my_characters(conn)
    progress("reading your auctions from the in-game scans")
    try:
        out.last_scan = conn.execute("SELECT MAX(started_at) FROM addon_scans").fetchone()[0]
    except sqlite3.OperationalError:
        out.last_scan = None
    rows = _own_rows(conn, region, int(now - RECENT_DAYS * 86400), mine)

    # One entry per auction: the latest scan that saw it. Unmatched ones are
    # told apart by their place among identical auctions of the same scan.
    latest_scan_of_house: dict = {}
    for r in rows:
        latest_scan_of_house[r["api_house_id"]] = max(
            latest_scan_of_house.get(r["api_house_id"], 0), r["started_at"])
    entries: dict = {}
    nth: dict = {}
    for r in rows:
        if r["auction_id"] is not None:
            key = ("id", r["api_house_id"], r["auction_id"])
        else:
            same = (r["scan_id"], r["item_id"], r["suffix"], r["quantity"], r["unit_price"],
                    r["character"])
            nth[same] = nth.get(same, 0) + 1
            key = ("row", r["api_house_id"], *same[1:], nth[same])
        entries[key] = r

    listed, ended = [], []
    for r in _posts_after_scans(conn, region, now):
        if r["auction_id"] is not None and r["api_house_id"] is not None:
            api = conn.execute(
                "SELECT ended_at, outcome FROM auctions WHERE region=? AND house_id=?"
                " AND auction_id=?", (region, r["api_house_id"], r["auction_id"])).fetchone()
            if api is not None and api[0] is not None:
                r.update(ended_at=api[0], outcome=api[1] or "unknown")
                ended.append(r)
                continue
        listed.append(r)
        out.posted_unscanned += 1
    for key, r in entries.items():
        house = r["api_house_id"]
        api = None
        if r["auction_id"] is not None and house is not None:
            api = conn.execute(
                "SELECT first_seen, last_seen, ended_at, outcome, time_left FROM auctions"
                " WHERE region=? AND house_id=? AND auction_id=?",
                (region, house, r["auction_id"])).fetchone()
        last_api = conn.execute("SELECT MAX(taken_at) FROM snapshots WHERE region=? AND"
                                " house_id=?", (region, house)).fetchone()[0] if house else None
        r["first_seen"] = api[0] if api else None
        if api is not None and api[2] is not None:
            r.update(ended_at=api[2], outcome=api[3] or "unknown")
            ended.append(r)
            continue
        if api is not None:
            r.update(seen_at=api[1], api_time_left=api[4])
        else:
            if r["started_at"] < latest_scan_of_house.get(house, 0):
                continue  # an unmatched auction the newest scan no longer shows
            r.update(seen_at=r["started_at"], api_time_left=ADDON_TIME_LEFT.get(r["time_left"]))
            if last_api and last_api > r["started_at"] + 1800 and house is not None:
                still = conn.execute(
                    "SELECT COUNT(*) FROM auctions INDEXED BY ix_auctions_open_item"
                    " WHERE region=? AND house_id=? AND item_id=?"
                    " AND COALESCE(suffix, '')=? AND unit_price=? AND quantity=?"
                    " AND ended_at IS NULL", (region, house, r["item_id"], r["suffix"] or "",
                                              r["unit_price"], r["quantity"])).fetchone()[0]
                if not still:
                    r.update(ended_at=last_api, outcome="gone")
                    ended.append(r)
                    continue
        low, high = hours_left(r["api_time_left"], r["seen_at"], now, r["first_seen"])
        if high <= 0:
            r.update(ended_at=None, outcome="expired?")
            ended.append(r)
            continue
        r["hours_low"], r["hours_high"] = low, high
        listed.append(r)

    names = _names(conn, [r["item_id"] for r in listed + ended])
    market_of: dict = {}

    def market(house) -> str:
        if house not in market_of:
            from .kpis import market_of_house
            market_of[house] = market_of_house(conn, region, house) if house is not None \
                else markets.DEFAULT_MARKET
        return market_of[house]

    # The analysis of each item once per auction house.
    groups: dict = {}
    for r in listed:
        mkt = r.get("market_key") or market(r["api_house_id"])
        groups.setdefault((mkt, r["item_id"], r["suffix"] or ""), []).append(r)
    for n, ((mkt, item_id, suffix), group) in enumerate(sorted(groups.items()), 1):
        progress(f"analysing {names.get(item_id) or f'item {item_id}'}", n - 1, len(groups))
        try:
            a = analysis.item_analysis(conn, region, item_id, suffix, mkt, tz, full=False)
        except sqlite3.OperationalError:
            a = None
        for r in group:
            _advise(r, a, target)
            r["market"] = markets.name(mkt)
    progress("adding up your results", len(groups), len(groups))

    for r in listed + ended:
        r["name"] = names.get(r["item_id"]) or f"Item {r['item_id']}"
        if r.get("source") == "post":
            r["seen_from"] = "Your post (not scanned yet)"
            if "ended_at" not in r:
                r["why"] = ("Posted with Price Broker after your latest in-game scan: the"
                            " time left counts from the post. " + (r.get("why") or ""))
        else:
            r["seen_from"] = "In-game scan"
        r["total"] = (r["unit_price"] or 0) * (r["quantity"] or 0)
    out.listed = sorted(listed, key=lambda r: (_TONE_ORDER.get(r.get("tone"), 9), r["name"]))
    out.ended = sorted(ended, key=lambda r: -(r.get("ended_at") or r["started_at"]))
    out.history = _history(conn, region, now)
    out.characters = sorted({r["character"] for r in listed + ended} | mine)
    out.summary = _summary(out, conn, region, now)
    return out


def _posts_after_scans(conn, region: str, now: float) -> list[dict]:
    """Price Broker posts still running that no in-game scan of their
    faction's auction house can have seen yet (posted after its latest scan),
    as listed-auction rows."""
    from .homehouse import LABEL_FACTION, stored_home
    try:
        posts = conn.execute(
            "SELECT character, posted_at, item_id, suffix, quantity, unit_price, duration_h,"
            f" market, {TRUSTED_ID} FROM my_posts WHERE region=? AND posted_at >= ?"
            " ORDER BY posted_at", (region, int(now - MAX_LISTING_H * 3600))).fetchall()
        scans = conn.execute(
            "SELECT house_label, started_at, api_house_id FROM addon_scans WHERE region=?"
            " AND status='complete' ORDER BY started_at", (region,)).fetchall()
    except sqlite3.OperationalError:
        return []
    last_scan: dict = {}
    scan_house: dict = {}   # faction -> API house of its newest matched scan
    for label, at, house in scans:
        faction = LABEL_FACTION.get((label or "").lower())
        if faction:
            last_scan[faction] = max(last_scan.get(faction, 0), at or 0)
            if house is not None:
                scan_house[faction] = house
    try:
        home = {**scan_house, **stored_home(conn, region)}
    except sqlite3.OperationalError:
        home = scan_house
    rows = []  # Price Broker logs only your own posts: every character is yours
    for char, at, item, suffix, qty, unit, dur, mkt, auction_id in posts:
        mkt = mkt if mkt and markets.is_market(mkt) else markets.DEFAULT_MARKET
        faction = markets.faction_of(mkt)
        if at <= last_scan.get(faction, 0):
            continue  # a scan after the post shows it (or it is gone)
        left = (min(dur or MAX_LISTING_H, MAX_LISTING_H) * 3600 - (now - at)) / 3600
        if left <= 0:
            continue
        rows.append({
            "scan_id": None, "row_no": None, "item_id": item, "suffix": suffix or "",
            "quantity": qty, "unit_price": unit, "buyout": unit * qty, "time_left": None,
            "seller": char, "match": "posted", "auction_id": auction_id, "started_at": at,
            "api_house_id": home.get(faction), "character": char, "market_key": mkt,
            "first_seen": None, "seen_at": at, "api_time_left": None,
            "hours_low": left, "hours_high": left, "source": "post"})
    return rows


_TONE_ORDER = {"red": 0, "amber": 1, None: 2, "green": 3}


def _advise(r: dict, a, target: float) -> None:
    """Fill the analysis of one listed auction (r) from the item analysis a."""
    price, qty = r["unit_price"], r["quantity"] or 1
    r.update(lowest_other=None, cheaper_units=None, chance_left=None, chance_24h=None,
             suggested=None, suggested_chance=None, p50=None, max_price=None,
             expected_net=None, repost_net=None, advice=UNKNOWN, tone=None, why="",
             unsold_streak=None, repost_listing=None, when="")
    if a is None:
        r["why"] = "The item could not be analysed."
        return
    k = a.k or {}
    r["p50"], r["max_price"], r["floor_price"] = k.get("p50"), k.get("max_price"), \
        k.get("floor_price")
    others = [x["unit_price"] for x in a.book if x["quantity"] - x.get("mine", 0) > 0]
    r["lowest_other"] = min(others) if others else None
    if not price:
        r["why"] = "Bid only: no buyout price to judge."
        return
    if a.model is not None:
        r["cheaper_units"] = int(a.model.book.ahead(price))
    if r["lowest_other"] is None:
        r["undercut"] = "Only you"
    elif price <= r["lowest_other"]:
        r["undercut"] = "Cheapest"
    else:
        r["undercut"] = f"{(price / r['lowest_other'] - 1):+.0%}"
    rec = next((h for h in a.horizons if h["hours"] == 24), None)
    if rec and rec["price"]:
        r["suggested"], r["suggested_chance"] = rec["price"], rec["prob"]
        r["repost_listing"] = rec.get("listing")
    if getattr(a, "unsold", None) is not None:
        r["unsold_streak"] = a.unsold.streak
    t = getattr(a, "timing", None)
    if t is not None and t.code not in ("none", ""):
        from .selltiming import when_text
        r["when"] = when_text(t.code, t.wait_h)
    if a.model is None:
        r["why"] = (a.verdict or "No sales seen yet") + ": the chance to sell cannot be"\
            " estimated."
        return
    mid = (r["hours_low"] + r["hours_high"]) / 2
    left = max(1, math.ceil(mid))
    r["chance_left"] = a.model.prob(price, qty, left)
    r["chance_24h"] = a.model.prob(price, qty, 24)
    cut = a.cut
    r["expected_net"] = price * qty * (1 - cut) * r["chance_left"]
    if r["suggested"]:
        # Cancelling loses the deposit already paid (sunk, not counted here);
        # the new deposit comes back with the sale and is lost only when the
        # new auction does not sell.
        chance = r["suggested_chance"] or 0
        r["repost_net"] = (r["suggested"] * qty * (1 - cut) * chance
                           - (1 - chance) * (a.deposit or 0) * qty)
    ahead = r["cheaper_units"] or 0
    span = f"{r['hours_high']:.0f} h" if r["hours_high"] >= 1 else "less than 1 h"
    sug = r["suggested"]
    if r["chance_left"] >= target:
        r["advice"], r["tone"] = KEEP, "green"
        r["why"] = (f"{r['chance_left']:.0%} chance it sells in the time it has left (up to"
                    f" {span}); {ahead:,} units of others are cheaper.")
        floor = r.get("floor_price")
        if sug and price < sug * CHEAP_FACTOR and (not floor or price < floor):
            r["advice"], r["tone"] = CHEAP, "amber"
            r["why"] += (f" But it is priced low: {sm_money(sug)} still sells within 24 h"
                         f" with {r['suggested_chance'] or 0:.0%}.")
        return
    if sug and price > sug:
        if r["hours_high"] <= ENDING_HOURS:
            r["advice"], r["tone"] = ENDING, "amber"
            r["why"] = (f"Only {r['chance_left']:.0%} chance to sell in the time left, but it"
                        f" ends within {span}: cancelling now would only lose the deposit."
                        f" When it comes back, post it at {sm_money(sug)}.")
        else:
            r["advice"], r["tone"] = REPOST, "red"
            r["why"] = (f"Only {r['chance_left']:.0%} chance to sell in the time left (up to"
                        f" {span}): {ahead:,} units of others are cheaper. At"
                        f" {sm_money(sug)} it sells within 24 h with"
                        f" {r['suggested_chance'] or 0:.0%} (cancelling loses the deposit).")
        return
    r["advice"], r["tone"] = WAIT, "amber"
    r["why"] = (f"{r['chance_left']:.0%} chance in the time left and {r['chance_24h']:.0%}"
                " within 24 h. Your price is already at or below the suggested price: few"
                " buyers right now, a lower price would not help much.")


def sm_money(copper) -> str:
    from .fmt import format_money
    return format_money(copper)


def _history(conn, region: str, now: float) -> list[dict]:
    """Mailbox results of the last HISTORY_DAYS days, one row per item."""
    since = int(now - HISTORY_DAYS * 86400)
    try:
        cur = conn.execute(
            "SELECT item_id, MAX(item_name), SUM(outcome = 'sold'), SUM(outcome = 'expired'),"
            " SUM(outcome = 'cancelled'), SUM(CASE WHEN outcome = 'sold' THEN quantity END),"
            " SUM(CASE WHEN outcome = 'sold' THEN gross END),"
            " SUM(CASE WHEN outcome = 'sold' THEN net END), MAX(received_at),"
            " GROUP_CONCAT(DISTINCT character)"
            " FROM my_auction_results WHERE region=? AND received_at >= ? GROUP BY item_id",
            (region, since))
    except sqlite3.OperationalError:
        return []
    out = []
    for item, name, sold, expired, cancelled, units, gross, net, last, chars in cur:
        done = (sold or 0) + (expired or 0) + (cancelled or 0)
        out.append({"item_id": item, "name": name or f"Item {item}", "sold": sold or 0,
                    "expired": expired or 0, "cancelled": cancelled or 0,
                    "units_sold": units or 0, "gross": gross or 0, "net": net or 0,
                    "avg_price": (gross / units) if units else None,
                    "sell_through": (sold or 0) / done if done else None,
                    "last": last, "characters": chars or ""})
    names = _names(conn, [r["item_id"] for r in out if r["item_id"]])
    from .selltiming import OWN_DAYS, unsold_counts
    unsold = unsold_counts(conn, region, int(now - OWN_DAYS * 86400))
    for r in out:
        r["name"] = names.get(r["item_id"]) or r["name"]
        u = unsold.get(r["item_id"])
        r["unsold_streak"] = u.streak if u else 0
    return sorted(out, key=lambda r: -r["net"])


def _summary(out: MyAuctions, conn, region: str, now: float) -> dict:
    s = {"listed": len(out.listed), "listed_value": sum(r["total"] for r in out.listed),
         "expected": sum(r.get("expected_net") or 0 for r in out.listed),
         "attention": sum(1 for r in out.listed if r.get("tone") in ("red", "amber")),
         "repost": sum(1 for r in out.listed if r.get("advice") == REPOST)}
    for days in (7, 30):
        try:
            sold, net, expired, done = conn.execute(
                "SELECT SUM(outcome = 'sold'), SUM(CASE WHEN outcome = 'sold' THEN net END),"
                " SUM(outcome = 'expired'), COUNT(*) FROM my_auction_results"
                " WHERE region=? AND received_at >= ?",
                (region, int(now - days * 86400))).fetchone()
        except sqlite3.OperationalError:
            sold = net = expired = done = None
        s[f"net_{days}d"] = net or 0
        s[f"sold_{days}d"] = sold or 0
        s[f"expired_{days}d"] = expired or 0
        s[f"sell_through_{days}d"] = (sold or 0) / done if done else None
    return s
