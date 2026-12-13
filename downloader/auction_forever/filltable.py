"""Measured chances to sell for materials (Formulas & methodology, section 23).

The chances the app showed came from the queue model (sellmodel.py) and
were not calibrated: auctions promised 32 / 49 / 68 % sold 70 / 74 / 73 %
of the time within 8 h. Here the chance is measured instead of modelled:

1. A *fill table* of the market: at sampled hours of the last DAYS days, for
   the materials with the most sales, a unit posted just under each of the
   first price levels of the order book. x = (units at or below its price +
   1) / units bought in a usual day. It sold within H hours when at least one
   unit of genuine sales at a higher price happened in those H hours (buyers
   take the cheapest first: every cheaper unit, ours included, was gone).
   Per bucket of x and H: sold / tried; made non-increasing in x and
   non-decreasing in H.
2. Your own posts: the same x at the moment you posted (from the auctions
   of that hour) against what really happened (mailbox), a log-odds offset
   for the whole market pulled toward 0 (the test above was ~9 points
   optimistic on your posts).
3. The chance of an item at a price: x from the order book now, the table,
   the offset.

The table is rebuilt at most every REFRESH_H hours (kept in kpi_checks,
kind 'fill'): it reads many auctions.
"""

from __future__ import annotations

import bisect
import heapq
import json
import logging
import math
import sqlite3
import time

from . import sellmodel as sm

log = logging.getLogger(__name__)

ENABLED = True         # show the measured chances (Settings, Price algorithm)
DAYS = 14              # history read
SAMPLE_H = 6           # one sampled hour every this many hours
LEVELS = 5             # price levels tried at each sampled hour
MAX_ITEMS = 300        # materials with the most sales read for the table
MIN_SALES = 50         # sales an item needs in the DAYS to be read
REFRESH_H = 24         # rebuild the table after this many hours
PRIOR = 20.0           # tries a bucket needs before its own share counts fully
OWN_SIGMA = 0.7        # prior sd of your offset (log-odds)
EDGES = (0.02, 0.05, 0.1, 0.25, 0.5, 1.0, 2.0, 4.0)   # bucket upper edges of x
HOURS = (2, 8, 24)
KIND = "fill"
REPLACE = True         # the chances shown (rec_prob_*) are the measured ones

COLUMNS = {"meas_x": "REAL", **{f"meas_prob_{h}h": "REAL" for h in HOURS},
           **{f"model_prob_{h}h": "REAL" for h in HOURS}}


def bucket(x: float) -> int:
    return bisect.bisect_left(EDGES, x)


def label(b: int) -> str:
    lo = 0 if b == 0 else EDGES[b - 1]
    return f"{lo:g}-{EDGES[b]:g}" if b < len(EDGES) else f">{EDGES[-1]:g}"


def _rows(conn, region: str, houses, item: int, since: int):
    marks = ",".join("?" * len(houses))
    return conn.execute(
        "SELECT unit_price, COALESCE(start_quantity, quantity, 1), first_seen, last_seen,"
        " COALESCE(ended_at, last_seen + 3600), COALESCE(outcome = 'sold' AND"
        " COALESCE(cancel_signal, '') = '', 0) FROM auctions INDEXED BY ix_auctions_item WHERE region=?"
        f" AND house_id IN ({marks}) AND item_id=? AND COALESCE(suffix, '') = ''"
        " AND unit_price > 0 AND last_seen >= ?", (region, *houses, item, since)).fetchall()


class ItemBook:
    """The auctions of one item, to read the order book and the sales of any hour."""

    def __init__(self, rows):
        self.rows = [(float(p), float(q), fs, ls) for p, q, fs, ls, _ea, _s in rows]
        sales = sorted(((ls + ea) / 2, float(p), float(q)) for p, q, fs, ls, ea, sold in rows
                       if sold)
        self.st = [s[0] for s in sales]          # time of the sale (between two scans)
        self.sp = [s[1] for s in sales]
        self.cum = [0.0]
        for s in sales:
            self.cum.append(self.cum[-1] + s[2])

    def book(self, t: float) -> dict:
        """{price: units} listed at time t."""
        out: dict = {}
        for p, q, fs, ls in self.rows:
            if fs <= t <= ls:
                out[p] = out.get(p, 0.0) + q
        return out

    def books(self, times):
        """Yields (t, {price: units}) for ascending times, in one sweep."""
        adds = sorted(self.rows, key=lambda r: r[2])
        live: list = []          # heap of (last_seen, price, units)
        book: dict = {}
        i = 0
        for t in times:
            while i < len(adds) and adds[i][2] <= t:
                p, q, _fs, ls = adds[i]
                heapq.heappush(live, (ls, p, q))
                book[p] = book.get(p, 0.0) + q
                i += 1
            while live and live[0][0] < t:
                _ls, p, q = heapq.heappop(live)
                book[p] -= q
                if book[p] <= 1e-9:
                    del book[p]
            yield t, book

    def daily(self, t: float, days: float = 7) -> float:
        i = bisect.bisect_left(self.st, t - days * 86400)
        j = bisect.bisect_left(self.st, t)
        return (self.cum[j] - self.cum[i]) / days

    def top_price(self, t: float, hours: float) -> float:
        """Dearest genuine sale in (t, t + hours], 0 when none."""
        i = bisect.bisect_right(self.st, t)
        j = bisect.bisect_right(self.st, t + hours * 3600)
        return max(self.sp[i:j], default=0.0)


def ahead(book: dict, price: float) -> float:
    return sum(u for p, u in book.items() if p <= price)


def tries(ib: ItemBook, times) -> list[tuple[float, dict]]:
    """[(x, {H: sold})] of units posted under the first LEVELS levels at `times`."""
    out = []
    for t, book in ib.books(times):
        if not book:
            continue
        daily = ib.daily(t)
        if daily <= 0:
            continue
        top = {h: ib.top_price(t, h) for h in HOURS}
        for lv in sorted(book)[:LEVELS]:
            price = lv - 1
            x = (ahead(book, price) + 1) / daily
            out.append((x, {h: top[h] > price for h in HOURS}))
    return out


def smooth(counts: dict) -> dict:
    """{(bucket, H): chance}: shares pulled toward the share of all tries of H,
    non-increasing in x, non-decreasing in H."""
    from .kpis import isotonic_non_increasing
    out: dict = {}
    nb = len(EDGES) + 1
    for h in HOURS:
        hits = sum(counts.get((b, h), (0, 0))[0] for b in range(nb))
        n = sum(counts.get((b, h), (0, 0))[1] for b in range(nb))
        base = hits / n if n else 0.5
        vals, wts = [], []
        for b in range(nb):
            k, m = counts.get((b, h), (0, 0))
            vals.append((k + PRIOR * base) / (m + PRIOR))
            wts.append(m + 1)
        for b, v in enumerate(isotonic_non_increasing(vals, wts)):
            out[(b, h)] = v
    for b in range(nb):
        for i in range(1, len(HOURS)):
            out[(b, HOURS[i])] = max(out[(b, HOURS[i])], out[(b, HOURS[i - 1])])
    return out


def load(conn, region: str, scope: str) -> tuple[dict, dict, int | None]:
    """(counts {(b, H): (hits, n)}, own {offset, cases}, computed_at) kept, or empty."""
    counts: dict = {}
    own: dict = {}
    at = None
    try:
        for part, cases, value, detail, computed_at in conn.execute(
                "SELECT part, cases, value, detail, computed_at FROM kpi_checks WHERE region=?"
                " AND scope=? AND kind=?", (region, scope, KIND)):
            at = computed_at
            if part == "own":
                own = json.loads(detail or "{}")
            else:
                b, h = map(int, part.split(":"))
                counts[(b, h)] = (value or 0.0, cases or 0.0)
    except sqlite3.OperationalError:
        pass
    return counts, own, at


def save(conn, region: str, scope: str, counts: dict, own: dict, now: int) -> None:
    rows = [(region, scope, KIND, f"{b}:{h}", n, k, None, None, now)
            for (b, h), (k, n) in counts.items()]
    rows.append((region, scope, KIND, "own", own.get("cases", 0), own.get("offset", 0.0),
                 own.get("sold", 0), json.dumps(own), now))
    with conn:
        conn.execute("DELETE FROM kpi_checks WHERE region=? AND scope=? AND kind=?",
                     (region, scope, KIND))
        conn.executemany(
            "INSERT INTO kpi_checks (region, scope, kind, part, cases, value, value2, detail,"
            " computed_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)


def build(conn, region: str, houses, house_k: dict, t_end: int, note=None) -> dict:
    """{(b, H): (hits, n)} of the market's materials with the most sales."""
    houses = tuple(houses)
    items = sorted(((k.get("sold_units") or 0, key[0]) for key, k in house_k.items()
                    if not key[1] and (k.get("sold_units") or 0) >= MIN_SALES
                    and k.get("gear_rate") is None), reverse=True)[:MAX_ITEMS]
    since = t_end - (DAYS + 8) * 86400        # 7 days before the first try for its daily sales
    start, stop = t_end - DAYS * 86400, t_end - max(HOURS) * 3600
    times = list(range(int(start), int(stop), int(SAMPLE_H * 3600)))
    counts: dict = {}
    last = time.monotonic()
    for n, (_sold, item) in enumerate(items, 1):
        if note and time.monotonic() - last >= 2:
            last = time.monotonic()
            note(f"measured chances, {n:,} of {len(items):,} items")
        ib = ItemBook(_rows(conn, region, houses, item, since))
        for x, outcome in tries(ib, times):
            b = bucket(x)
            for h, sold in outcome.items():
                k, m = counts.get((b, h), (0, 0))
                counts[(b, h)] = (k + sold, m + 1)
    return counts


def own_offset(conn, region: str, houses, house_k: dict, table: dict, now: int) -> dict:
    """{offset, cases, sold}: your commodity posts against the table."""
    from . import ownresults
    houses = tuple(houses)
    obs = []
    sold = 0
    books: dict = {}
    for c in ownresults.cases(conn, region, houses, now):
        k = house_k.get((c.item_id, c.suffix or ""))
        if c.suffix or not k or k.get("gear_rate") is not None:
            continue
        y = c.outcome(8)
        if y is None:
            continue
        if c.item_id not in books:
            books[c.item_id] = ItemBook(_rows(conn, region, houses, c.item_id,
                                              c.posted_at - 8 * 86400))
        ib = books[c.item_id]
        daily = ib.daily(c.posted_at)
        if daily <= 0:
            continue
        x = (ahead(ib.book(c.posted_at - 1), c.unit_price) + c.quantity) / daily
        p = min(max(table[(bucket(x), 8)], 0.01), 0.99)
        obs.append((math.log(p / (1 - p)), y, 1.0))
        sold += y
    off = ownresults.fit_offset(obs, OWN_SIGMA) if obs else 0.0
    return {"offset": off, "cases": len(obs), "sold": sold}


def chance(table: dict, offset: float, x: float, h: int) -> float:
    p = min(max(table[(bucket(x), h)], 1e-4), 1 - 1e-4)
    return sm.logistic(math.log(p / (1 - p)) + offset)


def fields(conn, region: str, scope: str, houses, house_k: dict, books: dict, t_end: int,
           note=None) -> int:
    """Adds meas_prob_{2,8,24}h (and meas_x) to the KPI dicts of the materials
    at their recommended price (rec_price, else the 8 h price). Returns how
    many items got them."""
    if not ENABLED:
        return 0
    counts, own, at = load(conn, region, scope)
    if not counts or at is None or t_end - at >= REFRESH_H * 3600:
        counts = build(conn, region, houses, house_k, t_end, note)
        if not counts:
            return 0
        own = own_offset(conn, region, houses, house_k, smooth(counts), t_end)
        save(conn, region, scope, counts, own, t_end)
        log.info("Measured chances of %s: %d tries, your offset %.2f (%d posts)", scope,
                 sum(n for (_b, h), (_k, n) in counts.items() if h == 8),
                 own.get("offset", 0.0), own.get("cases", 0))
    table = smooth(counts)
    offset = float(own.get("offset") or 0.0)
    done = 0
    for key, k in house_k.items():
        if key[1] or k.get("gear_rate") is not None:
            continue
        price = k.get("rec_price") or k.get("price_8h_80")
        daily = k.get("demand_24h_p50") or ((k.get("velocity_per_hour") or 0) * 24)
        if not price or not daily:
            continue
        book = books.get(key) or {}
        ahead = sum(u for p, u in book.items() if p <= price)
        x = (ahead + (k.get("stack_size") or 1)) / daily
        k["meas_x"] = round(x, 4)
        for h in HOURS:
            k[f"meas_prob_{h}h"] = round(chance(table, offset, x, h), 4)
        if REPLACE and k.get("rec_price"):
            for h in HOURS:
                k[f"model_prob_{h}h"] = k.get(f"rec_prob_{h}h")
                k[f"rec_prob_{h}h"] = k[f"meas_prob_{h}h"]
            k["rec_prob_src"] = "market+own" if own.get("cases") else "market"
        done += 1
    if REPLACE:
        replace_gear(house_k)
    return done


def replace_gear(house_k: dict) -> None:
    """Gear: the recommended price and its chances are those of section 21."""
    for k in house_k.values():
        if k.get("gear_price") and k.get("gear_rate") is not None \
                and k.get("rules_arm") != "old":
            for h in HOURS:
                k[f"model_prob_{h}h"] = k.get(f"rec_prob_{h}h")
                k[f"rec_prob_{h}h"] = k.get(f"gear_chance_{h}h")
            k["rec_price"] = k["gear_price"]
            k["rec_prob_src"] = k.get("gear_chance_src") or "variant"
            k["rec_why"] = "gear: item + suffix"


def table_rows(conn, region: str, scope: str) -> list[dict]:
    """The table as rows for the Checks page / methodology: bucket, chances, tries."""
    counts, own, at = load(conn, region, scope)
    if not counts:
        return []
    table = smooth(counts)
    rows = []
    for b in range(len(EDGES) + 1):
        rows.append({"x": label(b), "tries": int(counts.get((b, 8), (0, 0))[1]),
                     **{f"p{h}": table[(b, h)] for h in HOURS}})
    return rows
