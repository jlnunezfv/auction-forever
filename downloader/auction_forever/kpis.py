"""Per item selling statistics (KPIs), as defined in docs/price-analysis.md.

Computed after every download from the `auctions` table and stored in the
`item_kpis` table, for every auction house, every faction (its houses
pooled) and the whole region ("all").

The 8 core KPIs (also exported to the addon):
  max_price        recommended maximum sell price (lowest of three ceilings)
  floor_price      minimum price: below it you sell cheaper than 3/4 of buyers
  p_sold_8h/24h    chance that a unit sells within 8 / 24 hours
  grade            confidence A / B / C
  velocity         genuine units sold per hour (cancellations left out)
  days_of_supply   how long the units listed now last at that pace
  units_cheaper    units listed now below max_price (they sell before yours)
  price_vs_usual   lowest price now / usual price (P50)

Analysis KPIs (Items window only):
  p25..p90         genuine sale price percentiles
  cancel_pct       share of "sold" units that were really cancellations
  trend_pct        3-day P50 against the 14-day P50
  best_hour        UTC hour of the day with the most genuine sales
  hours_to_sell    median time from listing to sale

Cleaning (section 4 of the document): auctions whose disappearance was
noticed more than 2 hours after they were last seen are left out;
"sold" auctions that were re-posted (same quantity, same or lower price) or
that vanished while a listing 5 % cheaper stayed on the AH count as
cancelled; unknown outcomes are split between sold and expired by the
chance they could not have expired yet. Units are weighted by age
(half-life 7 days) inside a 14-day window.
"""

from __future__ import annotations

import logging
import math
import sqlite3
import time
from bisect import bisect_right
from dataclasses import dataclass, field

from .history import TIME_LEFT_HOURS

log = logging.getLogger(__name__)

WINDOW_DAYS = 14
HALF_LIFE_HOURS = 7 * 24
SHORT_WINDOW_DAYS = 3
LISTING_HOURS = 8          # listing duration used for the queue
QUEUE_SHARE = 0.6          # share of the demand that reaches your listing
TARGET_STR = 0.5           # wanted chance of selling, for the price curve
PRIOR_K = 5                # Beta prior strength (units) for the price curve
MAX_GAP_HOURS = 2          # longer gaps: outcome too uncertain, left out
UNDERCUT = 0.95            # "vanished while a listing this much cheaper stayed"
OUTLIER_FACTOR = 3         # order book: listings above 3 x P50 never compete
TREND_THRESHOLD = 0.15
BUCKETS = [0, .85, .90, .95, 1.00, 1.05, 1.10, 1.20, 1.35, 1.50, 2.00]

# Columns of item_kpis after (region, scope, item_id).
KPI_COLUMNS = ("max_price", "floor_price", "p_sold_8h", "p_sold_24h", "grade", "velocity",
               "days_of_supply", "units_cheaper", "current_min", "price_vs_usual",
               "p25", "p50", "p75", "p90", "cancel_pct", "trend_pct", "best_hour",
               "hours_to_sell", "ended_auctions", "genuine_auctions", "sold_units",
               "listed_units", "history_hours", "computed_at")

CORE_KPIS = ("max_price", "floor_price", "p_sold_8h", "p_sold_24h", "grade", "velocity",
             "days_of_supply", "units_cheaper", "price_vs_usual")



def house_scope(house_id: int) -> str:
    return f"house:{house_id}"


def weight_of(age_hours: float) -> float:
    return 0.5 ** (max(age_hours, 0.0) / HALF_LIFE_HOURS)


def weighted_hours(history_hours: float) -> float:
    """Integral of the age weight over the history: the 'effective' hours."""
    if history_hours <= 0:
        return 0.0
    return HALF_LIFE_HOURS / math.log(2) * (1 - 0.5 ** (history_hours / HALF_LIFE_HOURS))


def weighted_percentiles(prices: dict[int, float], qs: list[float]) -> list[int | None]:
    """Quantity-weighted percentiles of {price: units}."""
    total = sum(prices.values())
    if total <= 0:
        return [None] * len(qs)
    out: list[int | None] = [None] * len(qs)
    cum = 0.0
    items = sorted(prices.items())
    i = 0
    for price, units in items:
        cum += units
        while i < len(qs) and cum >= qs[i] * total - 1e-9:
            out[i] = price
            i += 1
    while i < len(qs):
        out[i] = items[-1][0]
        i += 1
    return out


def wilson_width(k: int, n: int, z: float = 1.96) -> float:
    if n <= 0:
        return 1.0
    p = k / n
    denom = 1 + z * z / n
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return 2 * half


def isotonic_non_increasing(values: list[float], weights: list[float]) -> list[float]:
    """Pool adjacent violators: the closest non-increasing sequence."""
    blocks: list[list[float]] = []  # [value, weight, count]
    for v, w in zip(values, weights):
        blocks.append([v, w, 1])
        while len(blocks) > 1 and blocks[-2][0] < blocks[-1][0]:
            v2, w2, c2 = blocks.pop()
            v1, w1, c1 = blocks.pop()
            wt = w1 + w2
            blocks.append([(v1 * w1 + v2 * w2) / wt if wt else (v1 + v2) / 2, wt, c1 + c2])
    out: list[float] = []
    for v, _, c in blocks:
        out += [v] * c
    return out


class _MinTree:
    """Fenwick tree: insert (position, value), query min value over a prefix."""

    def __init__(self, size: int):
        self.n = size
        self.t = [math.inf] * (size + 1)

    def insert(self, pos: int, value: float) -> None:
        i = pos + 1
        while i <= self.n:
            if value < self.t[i]:
                self.t[i] = value
            i += i & -i

    def prefix_min(self, count: int) -> float:
        best = math.inf
        i = count
        while i > 0:
            if self.t[i] < best:
                best = self.t[i]
            i -= i & -i
        return best


@dataclass
class Acc:
    """Per item sums for one market; houses of a faction are merged."""
    sold: float = 0.0            # weighted genuine units (incl. allocated unknown)
    expired: float = 0.0         # weighted expired units (incl. allocated unknown)
    genuine_known: float = 0.0   # weighted genuine units without the unknown part
    unknown: float = 0.0         # weighted unknown units
    genuine_raw: int = 0         # units, unweighted, for the cancellation share
    cancelled_raw: int = 0
    exposure: float = 0.0        # weighted unit-hours on sale
    ended: int = 0               # ended auctions after cleaning
    genuine_auctions: int = 0
    prices: dict = field(default_factory=dict)      # price -> weighted genuine units
    prices_3d: dict = field(default_factory=dict)   # price -> units, last 3 days
    sales_3d: int = 0
    outcomes: dict = field(default_factory=dict)    # price -> [sold, expired] weighted
    hour_units: list = field(default_factory=lambda: [0.0] * 24)
    sell_hours: list = field(default_factory=list)
    listings: dict = field(default_factory=dict)    # price -> units listed now
    listed_units: int = 0

    def merge(self, o: "Acc") -> None:
        for name in ("sold", "expired", "genuine_known", "unknown", "genuine_raw",
                     "cancelled_raw", "exposure", "ended", "genuine_auctions", "sales_3d",
                     "listed_units"):
            setattr(self, name, getattr(self, name) + getattr(o, name))
        for name in ("prices", "prices_3d", "listings"):
            mine = getattr(self, name)
            for k, v in getattr(o, name).items():
                mine[k] = mine.get(k, 0) + v
        for k, (s, x) in o.outcomes.items():
            e = self.outcomes.setdefault(k, [0.0, 0.0])
            e[0] += s
            e[1] += x
        for h in range(24):
            self.hour_units[h] += o.hour_units[h]
        self.sell_hours += o.sell_hours


@dataclass
class Market:
    """One scope: its items plus how much history it has."""
    history_hours: float = 0.0
    items: dict = field(default_factory=dict)  # item_id -> Acc

    def merge(self, o: "Market") -> None:
        self.history_hours = max(self.history_hours, o.history_hours)
        for item_id, acc in o.items.items():
            mine = self.items.get(item_id)
            if mine is None:
                self.items[item_id] = mine = Acc()
            mine.merge(acc)


# Row layout of the query in house_market().
(I_ITEM, I_SUFFIX, I_PRICE, I_START, I_QTY, I_SOLD, I_TL, I_FIRST, I_LAST, I_END,
 I_OUT) = range(11)


def _unknown_weight(time_left: str | None, gap_h: float) -> float:
    lo, hi = TIME_LEFT_HOURS.get(time_left or "", (0, 48))
    if hi <= lo:
        return 0.0
    return max(0.0, min(1.0, (hi - gap_h) / (hi - lo)))


def _cancelled_flags(rows: list[tuple]) -> set[int]:
    """Indexes of 'sold' rows that were really cancelled (rules 4.2 a and b)."""
    flagged: set[int] = set()
    by_suffix: dict[str, list[int]] = {}
    for i, r in enumerate(rows):
        if r[I_PRICE] is not None:
            by_suffix.setdefault(r[I_SUFFIX] or "", []).append(i)
    for idxs in by_suffix.values():
        # a) re-posted: new auction first seen when this one vanished, with the
        #    quantity that was left, at the same or a lower price.
        posted: dict[tuple[int, int], int] = {}
        for i in idxs:
            r = rows[i]
            key = (r[I_FIRST], r[I_START])
            if key not in posted or r[I_PRICE] < posted[key]:
                posted[key] = r[I_PRICE]
        queries = []
        for i in idxs:
            r = rows[i]
            if r[I_OUT] != "sold" or r[I_END] is None:
                continue
            p = posted.get((r[I_END], r[I_QTY]))
            if p is not None and p <= r[I_PRICE]:
                flagged.add(i)
            else:
                queries.append(i)
        if not queries:
            continue
        # b) vanished while a listing >= 5 % cheaper was there before and after:
        #    some b with first_seen <= d.last_seen and end > d.ended_at.
        ends = sorted({rows[i][I_END] for i in idxs if rows[i][I_END] is not None})
        m = len(ends) + 1  # +1: still listed (end = infinity)

        def rev_pos(end):  # position counted from the latest end
            k = len(ends) if end is None else bisect_right(ends, end) - 1
            return m - 1 - k

        tree = _MinTree(m)
        bs = sorted(idxs, key=lambda i: rows[i][I_FIRST])
        j = 0
        for i in sorted(queries, key=lambda i: rows[i][I_LAST]):
            d = rows[i]
            while j < len(bs) and rows[bs[j]][I_FIRST] <= d[I_LAST]:
                b = rows[bs[j]]
                tree.insert(rev_pos(b[I_END]), b[I_PRICE])
                j += 1
            # ends strictly greater than d.ended_at: reversed positions < count
            count = m - 1 - (bisect_right(ends, d[I_END]) - 1)
            if tree.prefix_min(count) <= d[I_PRICE] * UNDERCUT:
                flagged.add(i)
    return flagged


def _add_item(acc: Acc, rows: list[tuple], t_start: int, t_end: int, first_scan: int) -> None:
    cancelled = _cancelled_flags(rows)
    for i, r in enumerate(rows):
        price, end, last = r[I_PRICE], r[I_END], r[I_LAST]
        if end is None:  # still listed
            if price is not None:
                acc.listings[price] = acc.listings.get(price, 0) + r[I_QTY]
            acc.listed_units += r[I_QTY]
            stop = min(last, t_end)
            mid_age = (t_end - (max(r[I_FIRST], t_start) + stop) / 2) / 3600
            hours = (stop - max(r[I_FIRST], t_start)) / 3600
            if hours > 0:
                acc.exposure += r[I_QTY] * hours * weight_of(mid_age)
            continue
        gap_h = (end - last) / 3600
        excluded = gap_h > MAX_GAP_HOURS
        stop = min(last if excluded else end, t_end)
        start = max(r[I_FIRST], t_start)
        w_age = weight_of((t_end - (start + stop) / 2) / 3600)
        if stop > start:
            acc.exposure += r[I_QTY] * (stop - start) / 3600 * w_age
        if excluded or price is None or end <= t_start:
            continue
        w_end = weight_of((t_end - end) / 3600)
        left, outcome = r[I_QTY], r[I_OUT]
        if outcome == "sold" and i in cancelled:
            genuine, cancel, expired, unk = r[I_SOLD] - left, left, 0, 0
        elif outcome == "sold":
            genuine, cancel, expired, unk = r[I_SOLD], 0, 0, 0
        elif outcome == "expired":
            genuine, cancel, expired, unk = r[I_SOLD], 0, left, 0
        else:
            genuine, cancel, expired, unk = r[I_SOLD], 0, 0, left
        genuine = max(genuine, 0)
        wu = _unknown_weight(r[I_TL], gap_h) if unk else 0.0
        sold_w = (genuine + unk * wu) * w_end
        exp_w = (expired + unk * (1 - wu)) * w_end
        acc.ended += 1
        acc.sold += sold_w
        acc.expired += exp_w
        acc.genuine_known += genuine * w_end
        acc.unknown += unk * w_end
        acc.genuine_raw += genuine
        acc.cancelled_raw += cancel
        o = acc.outcomes.setdefault(price, [0.0, 0.0])
        o[0] += sold_w
        o[1] += exp_w
        if sold_w > 0:
            acc.genuine_auctions += 1
            acc.prices[price] = acc.prices.get(price, 0) + sold_w
            hour = int(((last + end) / 2) // 3600 % 24)
            acc.hour_units[hour] += sold_w
            if end > t_end - SHORT_WINDOW_DAYS * 86400:
                acc.prices_3d[price] = acc.prices_3d.get(price, 0) + genuine + unk * wu
                acc.sales_3d += 1
            if outcome == "sold" and i not in cancelled and r[I_FIRST] > first_scan:
                acc.sell_hours.append((end - r[I_FIRST]) / 3600)


def house_market(conn: sqlite3.Connection, region: str, house_id: int) -> Market | None:
    span = conn.execute("SELECT MIN(taken_at), MAX(taken_at) FROM snapshots"
                        " WHERE region=? AND house_id=?", (region, house_id)).fetchone()
    if not span or span[1] is None:
        return None
    first_scan, t_end = span
    t_start = t_end - WINDOW_DAYS * 86400
    market = Market(history_hours=(t_end - max(first_scan, t_start)) / 3600)
    cur = conn.execute(
        "SELECT item_id, suffix, unit_price, start_quantity, quantity, sold_quantity,"
        " time_left, first_seen, last_seen, ended_at, outcome FROM auctions"
        " WHERE region=? AND house_id=? AND (ended_at IS NULL OR ended_at > ?)"
        " ORDER BY item_id", (region, house_id, t_start))
    item_id, rows = None, []
    for r in cur:
        if r[I_ITEM] != item_id:
            if rows:
                _add_item(market.items.setdefault(item_id, Acc()), rows, t_start, t_end,
                          first_scan)
            item_id, rows = r[I_ITEM], []
        rows.append(r)
    if rows:
        _add_item(market.items.setdefault(item_id, Acc()), rows, t_start, t_end, first_scan)
    return market


def _grade(acc: Acc, history_hours: float) -> str:
    total = acc.sold + acc.expired
    # Unknown units decide between "all expired" and "all sold": if those two
    # bounds are more than 20 points apart the estimate is too uncertain.
    if total > 0 and acc.unknown / total > 0.20:
        return "C"
    n, k = acc.ended, acc.genuine_auctions
    if n >= 100 and k >= 30 and wilson_width(k, n) <= 0.15 and history_hours >= 7 * 24:
        return "A"
    if n >= 30 and k >= 10 and history_hours >= 24:
        return "B"
    return "C"


def _curve_max(acc: Acc, p50: int) -> int | None:
    total = acc.sold + acc.expired
    if total <= 0:
        return None
    str_all = acc.sold / total
    buckets = []
    for lo, hi in zip(BUCKETS, BUCKETS[1:]):
        s = x = 0.0
        for price, (ps, px) in acc.outcomes.items():
            if lo <= price / p50 < hi:
                s += ps
                x += px
        buckets.append((s, x, hi))
    rates = [(s + PRIOR_K * str_all) / (s + x + PRIOR_K) for s, x, _ in buckets]
    rates = isotonic_non_increasing(rates, [s + x + PRIOR_K for s, x, _ in buckets])
    ok = [hi for (s, _, hi), rate in zip(buckets, rates) if rate >= TARGET_STR and s > 0]
    return int(p50 * max(ok)) if ok else None


def finalize(acc: Acc, history_hours: float, now: int) -> dict:
    """The KPIs of one item in one market."""
    p25, p50, p75, p90 = weighted_percentiles(acc.prices, [.25, .5, .75, .9])
    hours = weighted_hours(history_hours)
    velocity = acc.sold / hours if hours > 0 else 0.0
    h = acc.sold / acc.exposure if acc.exposure > 0 else None
    grade = _grade(acc, history_hours)
    current_min = min(acc.listings) if acc.listings else None

    max_price = None
    if p50:
        ceilings = [p90]
        if grade in ("A", "B"):
            ceilings.append(_curve_max(acc, p50))
        demand = velocity * LISTING_HOURS * QUEUE_SHARE
        queue_max, cum = None, 0
        for price in sorted(acc.listings):
            if price > OUTLIER_FACTOR * p50:
                break
            if cum <= demand:
                queue_max = price - 1
            cum += acc.listings[price]
        if cum > demand and queue_max is not None:
            ceilings.append(max(queue_max, 1))
        max_price = min(c for c in ceilings if c is not None)

    trend = None
    if p50 and acc.sales_3d >= 5 and history_hours >= 4 * 24:
        p50_3d = weighted_percentiles(acc.prices_3d, [.5])[0]
        if p50_3d:
            trend = p50_3d / p50 - 1
    best_hour = None
    if sum(acc.hour_units) > 0:
        best_hour = max(range(24), key=lambda i: acc.hour_units[i])
    to_sell = None
    if acc.sell_hours:
        s = sorted(acc.sell_hours)
        mid = len(s) // 2
        to_sell = s[mid] if len(s) % 2 else (s[mid - 1] + s[mid]) / 2
    stored = acc.genuine_raw + acc.cancelled_raw
    return {
        "max_price": max_price,
        "floor_price": p25,
        "p_sold_8h": 1 - math.exp(-h * 8) if h is not None else None,
        "p_sold_24h": 1 - math.exp(-h * 24) if h is not None else None,
        "grade": grade,
        "velocity": velocity,
        "days_of_supply": (acc.listed_units / (velocity * 24)) if velocity > 0 else None,
        "units_cheaper": (sum(q for p, q in acc.listings.items() if p < max_price)
                          if max_price is not None else None),
        "current_min": current_min,
        "price_vs_usual": current_min / p50 if current_min and p50 else None,
        "p25": p25, "p50": p50, "p75": p75, "p90": p90,
        "cancel_pct": acc.cancelled_raw / stored if stored else None,
        "trend_pct": trend,
        "best_hour": best_hour,
        "hours_to_sell": to_sell,
        "ended_auctions": acc.ended,
        "genuine_auctions": acc.genuine_auctions,
        "sold_units": acc.sold,
        "listed_units": acc.listed_units,
        "history_hours": history_hours,
        "computed_at": now,
    }


def _rows(region: str, scope: str, market: Market, now: int) -> list[tuple]:
    rows = []
    for item_id, acc in market.items.items():
        k = finalize(acc, market.history_hours, now)
        rows.append((region, scope, item_id, *(k[c] for c in KPI_COLUMNS)))
    return rows


def compute_kpis(conn: sqlite3.Connection, region: str | None = None,
                 now: int | None = None) -> int:
    """Recompute item_kpis for every house, faction and region. Returns rows written.

    The reading takes a while on a big database; the table is only locked
    for writing at the end, for a moment.
    """
    now = int(now or time.time())
    started = time.monotonic()
    regions = [region] if region else [r[0] for r in conn.execute(
        "SELECT DISTINCT region FROM snapshots")]
    results: dict[str, list[tuple]] = {}
    for reg in regions:
        houses = conn.execute(
            "SELECT DISTINCT s.house_id, COALESCE(h.faction, 'neutral') FROM snapshots s"
            " LEFT JOIN houses h ON h.region = s.region AND h.house_id = s.house_id"
            " WHERE s.region = ? ORDER BY s.house_id", (reg,)).fetchall()
        by_faction: dict[str, list[int]] = {}
        for house_id, faction in houses:
            by_faction.setdefault(faction, []).append(house_id)
        rows: list[tuple] = []
        region_market = Market()
        for faction, ids in sorted(by_faction.items()):
            faction_market = Market()
            for house_id in ids:
                market = house_market(conn, reg, house_id)
                if market is None:
                    continue
                rows += _rows(reg, house_scope(house_id), market, now)
                faction_market.merge(market)
            rows += _rows(reg, faction, faction_market, now)
            region_market.merge(faction_market)
        rows += _rows(reg, "all", region_market, now)
        results[reg] = rows
    marks = ",".join("?" * (3 + len(KPI_COLUMNS)))
    written = 0
    with conn:
        for reg, rows in results.items():
            conn.execute("DELETE FROM item_kpis WHERE region=?", (reg,))
            conn.executemany(f"INSERT INTO item_kpis (region, scope, item_id,"
                             f" {', '.join(KPI_COLUMNS)}) VALUES ({marks})", rows)
            written += len(rows)
    log.info("Item statistics: %d rows in %.1f s", written, time.monotonic() - started)
    return written


def load_core(conn: sqlite3.Connection, region: str) -> dict[str, dict[int, tuple]]:
    """{scope: {item_id: core KPIs}} for the addon export; items with sales only."""
    out: dict[str, dict[int, tuple]] = {}
    try:
        cur = conn.execute(f"SELECT scope, item_id, {', '.join(CORE_KPIS)} FROM item_kpis"
                           " WHERE region=? AND p50 IS NOT NULL ORDER BY scope, item_id",
                           (region,))
        for scope, item_id, *values in cur:
            out.setdefault(scope, {})[item_id] = tuple(values)
    except sqlite3.OperationalError:
        pass
    return out


def explain_auction(conn: sqlite3.Connection, a: dict) -> list[str]:
    """How the price statistics treat one ended auction, for the detail window.

    `a` is the auctions row as a dict. Applies the same rules as _add_item().
    """
    from .history import outcome_reason
    if not a.get("ended_at"):
        return ["Still listed: no result yet."]
    gap_h = (a["ended_at"] - a["last_seen"]) / 3600
    stored = a.get("outcome_reason") or outcome_reason(a["outcome"], a["time_left"], gap_h)
    lines = stored.split("\n")
    left = a["quantity"]
    if a["outcome"] == "sold" and a["sold_quantity"] > left:
        lines.append(f"Before it disappeared, {a['sold_quantity'] - left:,} unit(s) were bought"
                     " (its quantity went down between scans).")
    elif a["outcome"] != "sold" and a["sold_quantity"]:
        lines.append(f"Before that, {a['sold_quantity']:,} unit(s) were bought (its quantity"
                     " went down between scans); those count as sold.")
    if a["outcome"] != "sold" or gap_h > MAX_GAP_HOURS or a["unit_price"] is None:
        return lines
    key = (a["region"], a["house_id"], a["item_id"], a.get("suffix") or "")
    relist = conn.execute(
        "SELECT auction_id, unit_price FROM auctions WHERE region=? AND house_id=?"
        " AND item_id=? AND COALESCE(suffix, '')=? AND first_seen=? AND start_quantity=?"
        " AND unit_price <= ? ORDER BY unit_price LIMIT 1",
        (*key, a["ended_at"], left, a["unit_price"])).fetchone()
    if relist:
        lines.append(f"Price statistics: counted as CANCELLED, not sold. In the same scan a new"
                     f" auction ({relist[0]}) of the same item appeared with exactly the"
                     f" {left:,} unit(s) that were left, at the same or a lower price: the"
                     " seller most likely cancelled and posted it again.")
        return lines
    cheaper = conn.execute(
        "SELECT auction_id, unit_price FROM auctions WHERE region=? AND house_id=?"
        " AND item_id=? AND COALESCE(suffix, '')=? AND first_seen <= ?"
        " AND (ended_at IS NULL OR ended_at > ?) AND unit_price <= ?"
        " ORDER BY unit_price LIMIT 1",
        (*key, a["last_seen"], a["ended_at"], a["unit_price"] * UNDERCUT)).fetchone()
    if cheaper:
        lines.append(f"Price statistics: counted as CANCELLED, not sold. A listing of the same"
                     f" item at least 5 % cheaper (auction {cheaper[0]}) was there before and"
                     " still there after it disappeared; buyers take the cheapest first, so"
                     " a purchase is unlikely.")
    else:
        lines.append("Price statistics: counted as a genuine sale (it was not posted again,"
                     " and no listing 5 % cheaper stayed on the auction house).")
    return lines
