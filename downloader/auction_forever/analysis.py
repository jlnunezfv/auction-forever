"""Methodology v2 (Formulas & methodology (methodology.py) section 12) on top of kpis.py.

* market_v2(): per market (every house of one server type and faction
  added up, markets.py), after the classic KPIs of kpis.finalize: shrinkage
  toward the region for thin markets (12.1), the 2 / 8 / 24 h prices at 80 %
  with their time and net gold (12.2), demand bands, competition, trends and
  data quality (12.6), the seller-based correction of sales (12.4) and the
  calibration of the 80 % (12.3, once a day).
* item_analysis(): everything the Item analysis section of the item sheet
  shows for one item in one market (12.7, 12.8).
"""

from __future__ import annotations

import logging
import math
import random
import re
import sqlite3
import time
from dataclasses import dataclass, field

from . import sellmodel as sm

log = logging.getLogger(__name__)

MIN_ENGINE_UNITS = 5        # genuine units sold in the window to run the model
CALIBRATION_HOURS = 20      # calibration at most once a day
CALIBRATION_CASES = 1000    # auctions replayed per house
CALIB_MIN_CASES = 30        # 80 % cases needed to trust the hit rate
CALIB_LOW = 0.75            # below this the house uses the 85 % quantile
MISS_K = 20                 # prior strength of the house rate for an item's miss rate
USE_ISOTONIC = True         # correct the chances with what sold (12.3, settings)
OWN_OUT_OF_BOOK = True      # P1: your own auctions are not competition (batch statistics)
# D3: confidence grade with strength borrowed from the items of the same class
GRADE_POOL = True
GRADE_POOL_K = 20           # ended auctions of weight given to the class's sell rate
GRADE_A_N = 100             # ended auctions (with the borrowed ones) for A
GRADE_B_N = 30              # ... for B
GRADE_A_DAYS = 7            # days of history for A
GRADE_A_WIDTH = 0.20        # widest 95 % interval of the sell rate for A
GRADE_B_WIDTH = 0.35        # ... for B
ISOTONIC_MIN_CASES = 60     # weighted cases needed for the correction
SMOOTH_HOURS = 72.0         # 12.11: prior strength (hours) of the class rate of sales


# ---------------------------------------------------------------- loading
# Every loader takes the houses of one market (markets.py) and adds them up.
def _in(houses) -> str:
    """'house_id IN (?, ?)' for the houses of a market."""
    return f"IN ({','.join('?' * len(houses))})"


def covered_hours(conn, region: str, houses, since: int) -> frozenset:
    houses = tuple(houses)
    return frozenset(t // 3600 for (t,) in conn.execute(
        f"SELECT taken_at FROM snapshots WHERE region=? AND house_id {_in(houses)}"
        " AND taken_at >= ?", (region, *houses, since)))


def _active_table(conn, keys) -> None:
    conn.execute("DROP TABLE IF EXISTS temp.kpi_active")
    conn.execute("CREATE TEMP TABLE kpi_active (item_id INTEGER, suffix TEXT,"
                 " PRIMARY KEY (item_id, suffix))")
    conn.executemany("INSERT INTO temp.kpi_active VALUES (?, ?)", list(keys))


def load_series(conn, region: str, houses, now_hour: int, keys=None) -> tuple:
    """(demand, posts) per (item_id, suffix) of the last ENGINE_DAYS days,
    for the keys in temp.kpi_active (keys=None) or the given keys."""
    first_hour = now_hour - (sm.ENGINE_DAYS + 1) * 24
    houses = tuple(houses)
    within = f"k.house_id {_in(houses)}"
    join_d = join_p = ""
    args_extra: tuple = ()
    if keys is None:
        join_d = (" JOIN temp.kpi_active a ON a.item_id = k.item_id AND a.suffix = k.suffix")
        join_p = join_d
    else:
        (item_id, suffix), = keys
        join_d = join_p = " AND k.item_id = ? AND k.suffix = ?"
        args_extra = (item_id, suffix)
    demand: dict = {}
    posts: dict = {}
    if keys is None:
        cur = conn.execute(
            f"SELECT k.item_id, k.suffix, k.day * 24 + k.hour, k.units FROM kpi_hours k{join_d}"
            f" WHERE k.region=? AND {within} AND k.day >= ?",
            (region, *houses, first_hour // 24))
    else:
        cur = conn.execute(
            "SELECT k.item_id, k.suffix, k.day * 24 + k.hour, k.units FROM kpi_hours k"
            f" WHERE k.region=? AND {within} AND k.day >= ?{join_d}",
            (region, *houses, first_hour // 24, *args_extra))
    for item, sfx, hour, units in cur:
        by_hour = demand.setdefault((item, sfx), {})
        by_hour[hour] = by_hour.get(hour, 0) + units
    if keys is None:
        cur = conn.execute(
            f"SELECT k.item_id, k.suffix, k.hour, k.rb, k.units FROM kpi_posted k{join_p}"
            f" WHERE k.region=? AND {within} AND k.hour >= ?",
            (region, *houses, first_hour))
    else:
        cur = conn.execute(
            "SELECT k.item_id, k.suffix, k.hour, k.rb, k.units FROM kpi_posted k"
            f" WHERE k.region=? AND {within} AND k.hour >= ?{join_p}",
            (region, *houses, first_hour, *args_extra))
    for item, sfx, hour, rb, units in cur:
        by_rb = posts.setdefault((item, sfx), {}).setdefault(hour, {})
        by_rb[rb] = by_rb.get(rb, 0) + units
    return demand, posts


def stack_sizes(conn, region: str, houses, since: int, keys=None) -> dict:
    """Median posted stack per (item_id, suffix) of the auctions first seen
    since `since` (for all items: from the day of `since`, kpi_stacks)."""
    houses = tuple(houses)
    counts: dict = {}
    if keys is None:
        # From the daily counts (kpis._rollup_stacks): reading the auctions
        # table here took 4-5 minutes per statistics run.
        cur = conn.execute(
            "SELECT k.item_id, k.suffix, k.quantity, SUM(k.n) FROM kpi_stacks k"
            " JOIN temp.kpi_active a ON a.item_id = k.item_id AND a.suffix = k.suffix"
            f" WHERE k.region=? AND k.house_id {_in(houses)} AND k.day >= ? GROUP BY 1, 2, 3",
            (region, *houses, since // 86400))
    else:
        (item_id, suffix), = keys
        cur = conn.execute(
            "SELECT item_id, COALESCE(suffix, ''), start_quantity, COUNT(*) FROM auctions"
            " INDEXED BY ix_auctions_item"
            f" WHERE region=? AND house_id {_in(houses)} AND item_id=? AND COALESCE(suffix, '')=?"
            " AND first_seen >= ? GROUP BY 1, 2, 3", (region, *houses, item_id, suffix, since))
    for item, sfx, qty, n in cur:
        counts.setdefault((item, sfx), []).append((qty, n))
    return {k: int(sm.weighted_quantile(v, 0.5)) for k, v in counts.items()}


def daily_prices(conn, region: str, houses, since_day: int, keys=None) -> dict:
    """{(item, suffix): {day: (lo, hi, geometric mean)}} of the lowest price,
    the houses of the market together."""
    houses = tuple(houses)
    acc: dict = {}
    if keys is None:
        cur = conn.execute(
            "SELECT p.item_id, p.suffix, p.day, p.lo, p.hi, p.sum_log, p.n FROM kpi_price_daily p"
            " JOIN temp.kpi_active a ON a.item_id = p.item_id AND a.suffix = p.suffix"
            f" WHERE p.region=? AND p.house_id {_in(houses)} AND p.day >= ?",
            (region, *houses, since_day))
    else:
        (item_id, suffix), = keys
        cur = conn.execute(
            "SELECT item_id, suffix, day, lo, hi, sum_log, n FROM kpi_price_daily WHERE region=?"
            f" AND house_id {_in(houses)} AND item_id=? AND suffix=? AND day >= ?",
            (region, *houses, item_id, suffix, since_day))
    for item, sfx, day, lo, hi, sum_log, n in cur:
        a = acc.setdefault((item, sfx), {}).get(day)
        acc[(item, sfx)][day] = (lo, hi, sum_log, n) if a is None else (
            min(a[0], lo), max(a[1], hi), a[2] + sum_log, a[3] + n)
    return {key: {day: (lo, hi, math.exp(sl / n) if n else None)
                  for day, (lo, hi, sl, n) in days.items()} for key, days in acc.items()}


def undercut_minutes(conn, region: str, houses, since: int, keys=None) -> dict:
    """Median minutes between two drops of the lowest price (a cheaper
    listing appearing) in any house of the market, plain items only."""
    houses = tuple(houses)
    if keys is None:
        join = " JOIN temp.kpi_active a ON a.item_id = i.item_id AND a.suffix = ''"
        args: tuple = (region, *houses, since)
        extra = ""
    else:
        (item_id, _sfx), = keys
        join, extra, args = "", " AND i.item_id = ?", (region, *houses, since, item_id)
    try:
        cur = conn.execute(
            "SELECT item_id, taken_at FROM (SELECT i.item_id, s.taken_at, i.min_price,"
            " LAG(i.min_price) OVER (PARTITION BY s.house_id, i.item_id ORDER BY s.taken_at)"
            f" AS prev FROM snapshots s JOIN item_snapshots i ON i.snapshot_id = s.id{join}"
            f" WHERE s.region=? AND s.house_id {_in(houses)} AND s.taken_at >= ?{extra})"
            " WHERE min_price < prev ORDER BY item_id, taken_at", args)
    except sqlite3.OperationalError:  # very old SQLite without window functions
        return {}
    drops: dict = {}
    for item, t in cur:
        drops.setdefault(item, []).append(t)
    out = {}
    for item, ts in drops.items():
        ts.sort()
        gaps = [(b - a) / 60 for a, b in zip(ts, ts[1:])]
        if len(gaps) >= 3:
            out[(item, "")] = sm.median(gaps)
    return out


def latest_addon_scan(conn, region: str, houses) -> str | None:
    houses = tuple(houses)
    row = conn.execute("SELECT scan_id FROM addon_scans WHERE region=? AND api_house_id"
                       f" {_in(houses)} AND rows_stored > 0 AND import_state = 'complete'"
                       " ORDER BY started_at DESC LIMIT 1",
                       (region, *houses)).fetchone()
    return row[0] if row else None


def sellers(conn, scan_id: str | None, keys=None) -> dict:
    """{(item, suffix): (active sellers, top-3 share, HHI, matched share)}
    from one in-game scan."""
    if scan_id is None:
        return {}
    args: tuple = (scan_id,)
    extra = ""
    if keys is not None:
        (item_id, suffix), = keys
        extra, args = " AND item_id = ? AND suffix = ?", (scan_id, item_id, suffix)
    units: dict = {}
    matched: dict = {}
    for item, sfx, seller, qty, n, m in conn.execute(
            "SELECT item_id, suffix, COALESCE(seller, ''), SUM(quantity), COUNT(*),"
            " SUM(match = 'matched') FROM addon_auctions WHERE scan_id = ?" + extra +
            " GROUP BY 1, 2, 3", args):
        key = (item, sfx)
        if seller:
            units.setdefault(key, {})[seller] = qty
        tot = matched.setdefault(key, [0, 0])
        tot[0] += m or 0
        tot[1] += n
    out = {}
    for key, (m, n) in matched.items():
        by = units.get(key, {})
        total = sum(by.values())
        shares = sorted((u / total for u in by.values()), reverse=True) if total else []
        out[key] = (len(by), sum(shares[:3]) if shares else None,
                    sum(x * x for x in shares) if shares else None, m / n if n else None,
                    shares[0] if shares else None)
    return out


def miss_rates(conn, region: str, houses, since: int) -> tuple[float | None, dict]:
    """12.4: of the matched auctions (seller known) counted as genuinely
    sold, the share whose seller posted the same item again within the next
    scan (a re-post or a reset, so not a sale). (market rate, {key: (k, n)}).

    CROSS JOIN keeps the order: the few auctions with a known seller first,
    then each one's auction. Left to choose, SQLite read every auction of
    the houses (about 5 minutes per statistics run)."""
    houses = tuple(houses)
    per: dict = {}
    try:
        cur = conn.execute(
            "SELECT a.item_id, COALESCE(a.suffix, ''), COUNT(*), SUM(EXISTS ("
            "  SELECT 1 FROM addon_sellers s2 JOIN auctions b ON b.region = s2.region"
            "   AND b.house_id = s2.house_id AND b.auction_id = s2.auction_id"
            "  WHERE s2.region = a.region AND s2.house_id = a.house_id AND s2.seller = s.seller"
            "   AND b.item_id = a.item_id AND COALESCE(b.suffix, '') = COALESCE(a.suffix, '')"
            "   AND b.auction_id != a.auction_id AND b.first_seen > a.last_seen"
            "   AND b.first_seen <= a.ended_at + 3600))"
            " FROM addon_sellers s CROSS JOIN auctions a ON a.region = s.region"
            "  AND a.house_id = s.house_id AND a.auction_id = s.auction_id"
            f" WHERE s.region=? AND s.house_id {_in(houses)} AND a.outcome = 'sold'"
            "  AND COALESCE(a.cancel_signal, '') = '' AND a.ended_at > ?"
            " GROUP BY 1, 2", (region, *houses, since))
        for item, sfx, n, k in cur:
            per[(item, sfx)] = (k or 0, n)
    except sqlite3.OperationalError:
        return None, {}
    n_all = sum(n for _k, n in per.values())
    if not n_all:
        return None, {}
    return sum(k for k, _n in per.values()) / n_all, per


def item_miss_rate(house_rate: float | None, kn: tuple | None) -> float | None:
    if house_rate is None:
        return None
    k, n = kn or (0, 0)
    return (k + MISS_K * house_rate) / (n + MISS_K)


def calibration(conn, region: str, scope: str) -> dict:
    """{horizon: (hit_80, cases_80, brier, cases)} last stored for a market."""
    try:
        return {h: (hit, c80, brier, cases) for h, hit, c80, brier, cases in conn.execute(
            "SELECT horizon, hit_80, cases_80, brier, cases FROM kpi_calibration"
            " WHERE region=? AND scope=?", (region, scope))}
    except sqlite3.OperationalError:
        return {}


def targets_of(calib: dict, recalibrated: bool = False) -> dict:
    """The chance to aim at per horizon. With the isotonic correction the
    chances are already true to what sold: the target as set. Without it,
    85 % where the 80 % proved optimistic (the first version of 12.3)."""
    out = {}
    if recalibrated:
        return {h: sm.TARGET for h in sm.HORIZONS}
    for h in sm.HORIZONS:
        hit, c80, _b, _n = calib.get(h, (None, 0, None, 0))
        out[h] = sm.STRICT_TARGET if (hit is not None and c80 >= CALIB_MIN_CASES
                                      and hit < CALIB_LOW) else sm.TARGET
    return out


def my_deposits(conn, region: str, houses) -> dict:
    """Median deposit per unit by item from the user's mailbox results."""
    houses = tuple(houses)
    out: dict = {}
    try:
        for item, dep, qty in conn.execute(
                "SELECT item_id, deposit, quantity FROM my_auction_results WHERE region=?"
                f" AND (house_id {_in(houses)} OR house_id IS NULL) AND deposit > 0"
                " AND quantity > 0 AND item_id IS NOT NULL", (region, *houses)):
            out.setdefault((item, ""), []).append(dep / qty)
    except sqlite3.OperationalError:
        return {}
    return {k: sm.median(v) for k, v in out.items()}


# ---------------------------------------------------------------- per market (kpis.py)
def shrink_kpis(k: dict, f: dict | None, n: float) -> None:
    """12.1 in place: thin markets lean on the whole region."""
    k["shrink_weight"] = n / (n + sm.K_SHRINK)
    if not f or f is k:
        return
    for c in ("p25", "p50", "p75", "p90", "floor_price"):
        k[c] = sm.shrink_price(k.get(c), n, f.get(c))
    for c in ("sell_prob_8h", "sell_prob_24h", "str_low", "str_high", "cancel_share"):
        k[c] = sm.shrink(k.get(c), n, f.get(c))
    if k.get("max_price") and k.get("p90"):
        k["max_price"] = min(k["max_price"], k["p90"])


def price_note(r: sm.HorizonResult) -> str:
    """The note of a 2 / 8 / 24 h price in the tables."""
    if r.below_floor:
        return f"wait: needs {_money(r.below_floor)}, under the min price"
    if r.wait:
        return "wait: too many units ahead"
    if r.queue_top:
        return (f"first in the queue ({_money(r.price)}): no price above the cheapest"
                " listing reaches the chance aimed at")
    return ""


def percentiles_of(acc) -> dict:
    from .kpis import weighted_percentiles
    qs = (0.1, 0.25, 0.5, 0.75, 0.9)
    return dict(zip(("p10", "p25", "p50", "p75", "p90"), weighted_percentiles(acc.prices, qs)))


def engine_fields(model: sm.Model, k: dict, pct: dict, qty: int, cut: float,
                  targets: dict, deposit: float = 0.0, deposit_h: float | None = None) -> dict:
    """The 12.2 / 12.6 / 12.9 fields of one item from its model."""
    out: dict = {"stack_size": qty, "sell_target": targets.get(8, sm.TARGET)}
    few = False
    prices = []
    floor = sm.sell_floor(k)
    followed = False
    for h in sm.HORIZONS:
        res = sm.sell_prices(model, qty, pct, floor, pct.get("p90"), cut,
                             targets[h], deposit, horizons=(h,))[h]
        followed = followed or res.followed_up
        out[f"low_chance_{h}h"] = int(res.low_chance)
        few = few or res.fallback
        out[f"price_{h}h_80"] = res.price
        out[f"prob_{h}h"] = res.prob
        out[f"eta_{h}h"] = res.eta
        out[f"net_{h}h"] = res.net
        out[f"low_{h}h"], out[f"high_{h}h"] = res.low, res.high
        out[f"queue_top_{h}h"] = int(res.queue_top)
        out["market_low"] = res.market_low
        if res.price:
            prices.append(res.price)
        for q, v in zip(("p10", "p50", "p90"), model.demand_quantiles(h)):
            out[f"demand_{h}h_{q}"] = v
    out["followed_up"] = int(followed)
    out["engine"] = "few windows" if few else "ok"
    out["inflow_below_p50_per_h"] = model.inflow_below(0)
    if sm.EV_PER_HOUR:
        extra = [int(v) for v in (pct.get("p50"), pct.get("p75"), pct.get("p90")) if v]
        cands = sm.allowed(prices + extra, floor, sm.market_low(model))
        dep_h = deposit_h if deposit_h is not None else (deposit or 0.0) / 24
        best = sm.gold_per_hour(model, qty, cands, cut, dep_h)
        if best is not None:
            out.update(evh_price=best.price, evh_listing=best.listing, evh_prob=best.prob,
                       evh_rate=best.rate)
    return out


def class_sell_rates(conn, house_k: dict) -> dict:
    """D3: {(item_class, item_subclass): share of ended auctions with a sale}
    over the items of a market, and "_items": item -> class."""
    try:
        cls = {i: (c, sc) for i, c, sc in conn.execute(
            "SELECT item_id, item_class, item_subclass FROM items WHERE item_class IS NOT NULL")}
    except sqlite3.OperationalError:
        cls = {}
    acc: dict = {}
    total = [0, 0]
    for (item, _sfx), k in house_k.items():
        n, w = k.get("ended_auctions") or 0, k.get("auctions_with_sale") or 0
        total[0] += w
        total[1] += n
        c = cls.get(item)
        if c is not None:
            a = acc.setdefault(c, [0, 0])
            a[0] += w
            a[1] += n
    out = {c: w / n for c, (w, n) in acc.items() if n >= GRADE_POOL_K}
    out["_items"] = cls
    out["_all"] = total[0] / total[1] if total[1] else None
    return out


def pooled_grade(k: dict, rates: dict, item: int, few: bool) -> str:
    """D3: the confidence grade from the item's ended auctions plus
    GRADE_POOL_K of its class (the class's sell rate): A needs GRADE_A_N
    of them, GRADE_A_DAYS of history and a 95 % interval of the sell rate
    at most GRADE_A_WIDTH wide; B needs GRADE_B_N, a day and GRADE_B_WIDTH;
    and the sell-time model enough past windows (else C)."""
    from .kpis import wilson_width
    n, w = k.get("ended_auctions") or 0, k.get("auctions_with_sale") or 0
    rate = rates.get(rates.get("_items", {}).get(item)) or rates.get("_all")
    if rate is not None:
        n, w = n + GRADE_POOL_K, w + GRADE_POOL_K * rate
    width = wilson_width(int(round(w)), int(round(n))) if n else 1.0
    hours = k.get("history_hours") or k.get("window_hours") or 0
    if few:
        return "C"
    if n >= GRADE_A_N and hours >= GRADE_A_DAYS * 24 and width <= GRADE_A_WIDTH:
        return "A"
    if n >= GRADE_B_N and hours >= 24 and width <= GRADE_B_WIDTH:
        return "B"
    return "C"


def recommend_fields(model: sm.Model, k: dict, pct: dict, qty: int, cut: float,
                     deposit_h: float, objective: int | None = None) -> dict:
    """P3 / P5: the one recommended price (Price algorithm > What you aim
    for > Recommended price), its listing time and its chance of selling
    within 2, 8 and 24 hours."""
    from . import selltiming
    res = {}
    for h in sm.HORIZONS:
        r = sm.HorizonResult(h, listing=k.get(f"listing_{h}h") or sm.listing_hours(h))
        r.price = k.get(f"price_{h}h_80")
        res[h] = r
    extra = [int(v) for v in (pct.get("p50"), pct.get("p75"), pct.get("p90")) if v]
    plan = selltiming.PLAN_HORIZON if selltiming.PLAN_HORIZON in sm.HORIZONS else 8
    rec = sm.recommend(model, qty, res, cut, deposit_h, extra, sm.sell_floor(k), plan,
                       k.get(f"listing_{plan}h"), objective)
    if rec is None:
        return {"rec_price": None, "rec_listing": None, "rec_why": None,
                "rec_prob_src": None, **{f"rec_prob_{h}h": None for h in sm.HORIZONS}}
    return {"rec_price": rec.price, "rec_listing": rec.listing, "rec_why": rec.why,
            "rec_prob_src": "model",
            **{f"rec_prob_{h}h": rec.chances.get(h) for h in sm.HORIZONS}}


def class_rates(conn, k_all: dict) -> dict:
    """12.11: mean sales per hour of the items of each item class and subclass
    (the prior of the smoothed rate)."""
    try:
        cls = {i: (c, sc) for i, c, sc in conn.execute(
            "SELECT item_id, item_class, item_subclass FROM items WHERE item_class IS NOT NULL")}
    except sqlite3.OperationalError:
        return {}
    acc: dict = {}
    for (item, _sfx), k in k_all.items():
        c = cls.get(item)
        if c is None or k.get("velocity_per_hour") is None:
            continue
        a = acc.setdefault(c, [0.0, 0])
        a[0] += k["velocity_per_hour"]
        a[1] += 1
    return {"_items": cls, **{c: v / n for c, (v, n) in acc.items() if n >= 3}}


def smoothed_velocity(k: dict, rates: dict, item: int, window_hours: float) -> float | None:
    """Gamma-Poisson: (units sold + H x class rate) / (hours + H)."""
    v = k.get("velocity_per_hour")
    if v is None:
        return None
    c = rates.get("_items", {}).get(item)
    prior = rates.get(c) if c is not None else None
    if prior is None or not window_hours:
        return v
    units = v * window_hours
    return (units + SMOOTH_HOURS * prior) / (window_hours + SMOOTH_HOURS)


def hourly_lowest(conn, region: str, market: str, item_id: int, since: int) -> list:
    """(hour, lowest price) of the market's houses together, oldest first.

    The index hint matters: without it SQLite took the primary key (region,
    faction, hour) and read every item of the last days for each item
    (about 200 ms per item instead of under 1 ms)."""
    try:
        return [(h // 3600, p) for h, p in conn.execute(
            "SELECT hour, min_price FROM faction_item_hourly"
            " INDEXED BY ix_faction_item_hourly_item WHERE item_id=? AND region=?"
            " AND faction=? AND hour >= ? AND min_price > 0 ORDER BY hour",
            (item_id, region, market, since))]
    except sqlite3.OperationalError:
        return []


def hourly_lowest_all(conn, region: str, market: str, since: int) -> dict:
    """{item: (hours, lowest prices)} of the market, oldest first, for every
    item at once: one pass over the market's rows in the order they are
    stored (primary key region, faction, hour). Reading item by item through
    the item index looked every row up again (about 15 ms per item, 100 s
    a run); this takes a few seconds. Kept in compact arrays."""
    from array import array
    out: dict = {}
    try:
        for item, hour, price in conn.execute(
                "SELECT item_id, hour, min_price FROM faction_item_hourly"
                " WHERE region=? AND faction=? AND hour >= ? AND min_price > 0",
                (region, market, since)):
            got = out.get(item)
            if got is None:
                got = out[item] = (array("q"), array("q"))
            got[0].append(hour // 3600)
            got[1].append(price)
    except sqlite3.OperationalError:
        return {}
    return out


def event_days(conn) -> set:
    """Days (days since 1970) of the marked events and the 2 days after."""
    from datetime import date
    out: set = set()
    try:
        for (day,) in conn.execute("SELECT day FROM events"):
            try:
                d = date.fromisoformat(day).toordinal() - date(1970, 1, 1).toordinal()
            except ValueError:
                continue
            out |= {d, d + 1, d + 2}
    except sqlite3.OperationalError:
        pass
    return out


def my_items(conn, region: str, now: int) -> set:
    """Quant review 9: (item_id, suffix) you hold, list or posted in the last
    30 days."""
    out: set = set()
    for sql, args in (
            ("SELECT DISTINCT item_id, COALESCE(suffix, '') FROM my_inventory WHERE region=?",
             (region,)),
            ("SELECT DISTINCT item_id, COALESCE(suffix, '') FROM my_posts WHERE region=?"
             " AND posted_at >= ?", (region, now - 30 * 86400))):
        try:
            out |= {(i, s) for i, s in conn.execute(sql, args)}
        except sqlite3.OperationalError:
            pass
    return out


def sales_daily_all(conn, region: str, houses, since: int) -> dict:
    """Quant review 8: {item: [(day, average price of the units really
    sold that day)]} of the market's houses, oldest first (sales_hourly)."""
    houses = tuple(houses)
    out: dict = {}
    try:
        for item, day, value, units in conn.execute(
                "SELECT item_id, hour / 86400, SUM(sold_value), SUM(sold) FROM sales_hourly"
                f" WHERE region=? AND house_id {_in(houses)} AND hour >= ? AND sold > 0"
                " AND sold_value > 0 GROUP BY 1, 2 ORDER BY 1, 2", (region, *houses, since)):
            if units:
                out.setdefault(item, []).append((day, value / units))
    except sqlite3.OperationalError:
        return {}
    return out


def fair_of(conn, region: str, market: str, key, days: dict, t_end: int,
            skip_days: set, hourly: dict | None = None, sales: dict | None = None):
    """The fair value of an item (flipping.py): with FAIR_SOURCE 1 the
    average price of the real sales per day (when there are FAIR_SALES_DAYS
    of them), else hourly lowest prices of the market for plain items, daily
    ones for items with a suffix. hourly: the market's hourly lowest prices
    already read (hourly_lowest_all); sales: sales_daily_all."""
    from . import flipping
    item, sfx = key
    since = t_end - flipping.FAIR_DAYS * 86400
    if not sfx and flipping.FAIR_SOURCE == 1 and sales:
        pts = [(d, p) for d, p in sales.get(item, ())
               if not (flipping.EXCLUDE_EVENTS and d in skip_days)]
        if len(pts) >= flipping.FAIR_SALES_DAYS:
            return flipping.fair_value(pts, 24.0, "sales")
    if not sfx:
        if hourly is None:
            pts = hourly_lowest(conn, region, market, item, since)
        else:
            got = hourly.get(item)
            pts = list(zip(*got)) if got else []
        if flipping.EXCLUDE_EVENTS and skip_days:
            pts = [(h, p) for h, p in pts if h // 24 not in skip_days]
        if len(pts) >= 24:
            return flipping.fair_value(pts, 1.0)
    first_day = t_end // 86400 - flipping.FAIR_DAYS
    pts = [(d, v[2]) for d, v in sorted(days.items()) if d > first_day and v[2]
           and not (flipping.EXCLUDE_EVENTS and d in skip_days)]
    return flipping.fair_value(pts, 24.0)


def market_v2(conn, region: str, scope: str, houses, market, house_k: dict,
              faction_k: dict, note=None, now: int | None = None) -> None:
    """Adds the v2 fields to the KPI dicts of one market (in place): scope is
    its key (markets.py), houses its houses, market their pooled data and
    faction_k the region's statistics it is shrunk toward. note(text) is
    told what is being done (for the progress shown and the log). now: when
    the statistics are computed (the age of the data in the flips' recent
    support check, flipsupport.py)."""
    from . import markets
    houses = tuple(houses)
    started = time.monotonic()
    stage_t = [started]

    def stage(text: str) -> None:
        now = time.monotonic()
        log.info("Market %s: %s (%.1f s since the last step)", scope, text, now - stage_t[0])
        stage_t[0] = now
        if note:
            note(text)

    stage("reading the in-game sellers")
    t_end = market.t_end
    now_hour = t_end // 3600
    window_start = t_end - 14 * 86400
    house_rate, per_item = miss_rates(conn, region, houses, window_start)
    # 2026-12 review D1 / D4: the hidden flow may scale the demand (setting,
    # off by default); the sale check is recorded as a diagnostic and its
    # applied factor is always checks.D1_APPLIED (PR 10F safety change)
    from . import checks
    stage("checking the sale detection against your mailbox")
    sale_factor = checks.sale_check(conn, region, scope, houses, t_end)
    sold_ph = sum(k.get("velocity_per_hour") or 0 for k in house_k.values())
    hidden_factor = checks.hidden_flow(conn, region, scope, houses, t_end, sold_ph)
    demand_factor = (sale_factor or 1.0) * (hidden_factor or 1.0)
    calib = calibration(conn, region, scope)
    targets = targets_of(calib)
    hit8 = calib.get(8, (None, 0, None, 0))
    mine_books = own_books(conn, region, houses) if OWN_OUT_OF_BOOK else {}
    books = {}   # P1: the competition: the order book less your own auctions
    for key, k in house_k.items():
        acc = market.items[key]
        shrink_kpis(k, faction_k.get(key), acc.ended)
        k["history_hours"] = market.history_hours
        k["calib_hit_80"], k["calib_cases"] = hit8[0], hit8[1]
        own_book = mine_books.get(key)
        books[key] = without_own(acc.book, own_book)
        k["my_listed_units"] = sum(own_book.values()) if own_book else 0
        if own_book and k.get("buy_units"):
            from .kpis import vwap
            k["buy_vwap"] = int(round(vwap(books[key], k["buy_units"]) or 0)) or None
        units, gap = sm.Book.of(books[key]).wall()
        k["wall_units"], k["gap_next_pct"] = units, gap
        miss = item_miss_rate(house_rate, per_item.get(key))
        if demand_factor != 1.0:
            miss = 1 - (1 - (miss or 0.0)) * demand_factor
        k["miss_rate"] = miss
        if miss is not None and k.get("velocity_per_hour") is not None:
            k["velocity_per_hour"] *= 1 - miss
            if k["velocity_per_hour"] and k.get("listed_units") is not None:
                k["days_of_supply"] = k["listed_units"] / (k["velocity_per_hour"] * 24)
    active = [key for key, k in house_k.items()
              if k.get("p50") and (k.get("sold_units") or 0) >= MIN_ENGINE_UNITS]
    active_set = set(active)  # a list lookup per item was quadratic (over a minute)
    for key, k in house_k.items():
        if key not in active_set:
            k["engine"] = "no sales" if not k.get("sold_units") else "few sales"
    seller_stats = sellers(conn, latest_addon_scan(conn, region, houses))
    top1: dict = {}
    for key, (n_sellers, top3, hhi, matched, first) in seller_stats.items():
        if key in house_k:
            k = house_k[key]
            k["active_sellers"], k["top3_share"], k["hhi"] = n_sellers, top3, hhi
            k["matched_share"] = matched
            top1[key] = first
    from . import crafting, selltiming
    unsold = selltiming.unsold_counts(conn, region, t_end - selltiming.OWN_DAYS * 86400, houses)
    for key, k in house_k.items():
        u = unsold.get(key[0]) if not key[1] else None
        if u is not None:
            k.update(my_sold=u.sold, my_expired=u.expired, my_cancelled=u.cancelled,
                     my_unsold_streak=u.streak)
    from . import gearprice
    stage("gear prices by item and suffix")
    gearprice.fields(conn, region, houses, market, house_k, books,
                     sm.cut_of(markets.faction_of(scope)), t_end)
    from . import rulesab
    rulesab.write(conn, region, scope, houses, house_k, sm.cut_of(markets.faction_of(scope)),
                  t_end)
    if not active:
        return
    stage(f"reading the sales history of {len(active):,} items")
    _active_table(conn, active)
    covered = covered_hours(conn, region, houses, (now_hour - (sm.ENGINE_DAYS + 1) * 24) * 3600)
    demand, posts = load_series(conn, region, houses, now_hour)
    stage("reading the posted stacks")
    from .kpis import STACK_DAYS
    stacks = stack_sizes(conn, region, houses, t_end - STACK_DAYS * 86400)
    stage("reading the daily prices")
    days = daily_prices(conn, region, houses, t_end // 86400 - 91)
    stage("reading how often prices are undercut")
    undercuts = undercut_minutes(conn, region, houses, t_end - 7 * 86400)
    deposits = my_deposits(conn, region, houses)
    from . import flipping, ownresults
    dep_hour = ownresults.deposit_per_hour(conn, region)
    cut = sm.cut_of(markets.faction_of(scope))
    first_hour = min(covered) if covered else None
    models = {}
    stage(f"sell-time model, 0 of {len(active):,} items")
    last_note = time.monotonic()
    for n, key in enumerate(active, 1):
        if note and time.monotonic() - last_note >= 2:
            last_note = time.monotonic()
            note(f"sell-time model, {n:,} of {len(active):,} items")
        k = house_k[key]
        acc = market.items[key]
        series = sm.Series(_scaled(demand.get(key, {}), k.get("miss_rate")),
                           posts.get(key, {}), covered, now_hour, first_hour)
        models[key] = sm.Model(series, sm.Book.of(books[key]), k["p50"])
    conn.execute("DROP TABLE IF EXISTS temp.kpi_active")
    stage("checking past prices against what really sold")
    calibrate(conn, region, scope, houses, models, t_end)
    from . import backtest
    stage("learning from your own auctions")
    own = ownresults.correct(conn, region, scope, houses, models, t_end)
    recalibrated = USE_ISOTONIC and bool(ownresults.recal_points(conn, region, scope))
    targets = targets_of(calib, recalibrated)
    rates = class_rates(conn, house_k)
    grade_rates = class_sell_rates(conn, house_k) if GRADE_POOL else {}
    skip_days = event_days(conn)
    items_vendor = {}
    try:
        items_vendor = {i: v for i, v in conn.execute(
            "SELECT item_id, sell_price FROM items WHERE sell_price > 0")}
    except sqlite3.OperationalError:
        pass
    fills = flipping.fill_rates(conn, region, scope, t_end) if flipping.FILL else {}
    from . import portfolio
    flipping.AUTO_CAPITAL = portfolio.capital(conn, region, scope, cut) \
        if flipping.CAPITAL_AUTO and not flipping.CAPITAL else 0
    stage("reading the hourly lowest prices")
    hourly = hourly_lowest_all(conn, region, scope, t_end - flipping.FAIR_DAYS * 86400)
    from . import sellplan
    mine = my_items(conn, region, t_end) if sellplan.SCOPE == 1 else set()
    sales = (sales_daily_all(conn, region, houses, t_end - flipping.FAIR_DAYS * 86400)
             if flipping.FAIR_SOURCE == 1 else {})
    from . import holdout
    tier_grades = holdout.tier_grades(conn, region, scope) if holdout.GRADE_MODE else {}
    from . import flipsupport
    support_scans = (flipsupport.scan_times(conn, region, houses, t_end)
                     if flipsupport.ENABLED else [])
    stage(f"prices and flips, 0 of {len(active):,} items")
    last_note = time.monotonic()
    for n, key in enumerate(active, 1):
        if note and time.monotonic() - last_note >= 2:
            last_note = time.monotonic()
            note(f"prices and flips, {n:,} of {len(active):,} items")
        k = house_k[key]
        acc = market.items[key]
        book = books[key]
        model = models[key]
        pct = percentiles_of(acc)
        pct.update({c: k.get(c) for c in ("p25", "p50", "p75", "p90")})
        stack = stacks.get(key) or 1
        # trend and fair value first: the reserve price (P4) needs them
        k.update(trend_fields(days.get(key, {}), t_end // 86400))
        fair = fair_of(conn, region, scope, key, days.get(key, {}), t_end, skip_days, hourly,
                       sales)
        if fair and fair.half_life_h is not None and fair.half_life_h != float("inf"):
            k["half_life_h"] = fair.half_life_h
        low_now = sm.market_low(model)
        daily_low = {d: v[2] for d, v in days.get(key, {}).items()}
        k["reserve_price"] = selltiming.reserve_price(
            k, (low_now + 1) if low_now else k.get("min_price_now"), daily_low, t_end // 86400,
            fair.price if fair else None)
        k["sell_floor"] = sm.sell_floor(k)
        dep_h_item = deposit_hour(dep_hour.get(key[0]), deposits.get(key),
                                  items_vendor.get(key[0]), crafting.DEPOSIT_RATE)
        k.update(engine_fields(model, k, pct, stack, cut, targets, deposits.get(key) or 0.0,
                               dep_hour.get(key[0])))
        if GRADE_POOL:
            k["grade"] = pooled_grade(k, grade_rates, key[0], k.get("engine") != "ok")
        if tier_grades:   # quant review 7: the accuracy measured for items like it
            measured = "C" if k.get("engine") != "ok" else \
                tier_grades.get(holdout.tier_of(model.daily()), "C")
            k["grade"] = holdout.combine_grades(k.get("grade") or "C", measured)
        k["undercut_minutes"] = undercuts.get(key)
        k["undercut_2h"] = sm.undercut_chance(undercuts.get(key), 2)
        k["velocity_smoothed"] = smoothed_velocity(k, rates, key[0], market.window_hours)
        cases, sold, expected, offset = own.get(key, (None, None, None, model.offset or None))
        k.update(own_cases=cases, own_sold=sold, own_expected=expected, own_offset=offset)
        units, profit = flipping.vendor(book, items_vendor.get(key[0]))
        k["vendor_units"], k["vendor_profit"] = units or None, profit or None
        buy = k.get("buy_vwap") or k.get("min_price_now")
        z = fair.z(buy) if fair and buy else None
        if flipping.is_candidate(k, fair):
            f = flipping.analyse(model, book, pct, k, cut, targets.get(24, sm.TARGET), fair,
                                 top1.get(key),
                                 dep_hour.get(key[0], (deposits.get(key) or 0.0) / 24),
                                 fills.get(key, fills.get(None)))
            if flipsupport.ENABLED and f.units and f.resell:
                # the resale price must have sold recently (Earthroot, Dec 2026)
                support = flipsupport.check(conn, region, houses, key, t_end, now, f.units,
                                            f.resell, support_scans)
                flipsupport.apply(f, support)
                k.update(support.fields())
            k.update(flipping.to_fields(f, fair, z))
        else:
            k.update(fair_value=fair.price if fair else None,
                     fair_sigma=fair.sigma if fair else None, flip_z=z,
                     half_life_h=(fair.half_life_h if fair and fair.half_life_h is not None
                                  and fair.half_life_h != float("inf") else None),
                     flip_ok=0)
        k.update(selltiming.fields(
            model, k, stack, pct, cut, targets, dep_h_item, daily_low, t_end // 86400, t_end,
            unsold.get(key[0]) if not key[1] else None))
        k["ab_arm"] = backtest.ab_arm(key[0], t_end)   # quant review 6
        k.update(recommend_fields(model, k, pct, stack, cut, dep_h_item,
                                  backtest.ab_objective(key[0], t_end)))
        if sellplan.SCOPE == 2 or (sellplan.SCOPE == 1 and key in mine):   # quant review 9
            low = sm.market_low(model)
            k.update(sellplan.fields(
                model, k, stack, [k.get("rec_price"), *(k.get(f"price_{h}h_80")
                                                        for h in sm.HORIZONS),
                                  pct.get("p50"), pct.get("p75"), pct.get("p90"),
                                  (low + 1) if low else None], cut, dep_h_item))
        # The item is done: its model, the windows and totals worked out for
        # it and its hours are not read again. Kept until the end they added
        # up to gigabytes over the 30,000 items of a big market.
        del models[key]
        demand.pop(key, None)
        posts.pop(key, None)
    from . import filltable
    stage("measured chances to sell")
    filltable.fields(conn, region, scope, houses, house_k, books, t_end,
                     note=lambda text: note(text) if note else None)
    flipping.apply_fdr(house_k)   # quant review 8: flips that could be chance
    # PR 5 (A3-14): the backtest runs once every item has its reserve price
    # (set in the loop above), so "current settings" uses the floor the app
    # really uses; before, it ran first and no variant had a reserve floor.
    if backtest.BACKTEST:
        stage("backtest of the price settings")
        backtest.run(conn, region, scope, houses, models,
                     {key: percentiles_of(market.items[key]) for key in active}, house_k,
                     cut, t_end)
    log.info("Market %s: sell-time model for %d items in %.1f s", scope, len(active),
             time.monotonic() - started)


def deposit_hour(per_hour: float | None, per_unit_24h: float | None, vendor: int | None,
                 rate: float) -> float:
    """Deposit per unit and listing hour (13.1): what you paid per hour
    (Price Broker posts), else your mailbox deposits over 24 h, else the
    vendor price x rate per 12 hours (crafting.DEPOSIT_RATE)."""
    if per_hour:
        return per_hour
    if per_unit_24h:
        return per_unit_24h / 24
    return (vendor or 0) * rate / 12


def _scaled(demand: dict, miss: float | None) -> dict:
    if not miss:
        return demand
    return {h: u * (1 - miss) for h, u in demand.items()}


def trend_fields(days: dict, last_day: int) -> dict:
    centre = {d: v[2] for d, v in days.items() if v[2]}
    recent = {d: v for d, v in days.items() if d > last_day - 14}
    return {
        "trend_7d": sm.trend_per_week(centre, last_day, 7),
        "trend_30d": sm.trend_per_week(centre, last_day, 30),
        "trend_90d": sm.trend_per_week(centre, last_day, 90),
        "regime_change": sm.regime_change(centre, last_day),
        "volatility_day": sm.volatility_day(recent),
    }


# ---------------------------------------------------------------- calibration (12.3)
def case_label(outcome: str, signal: str, first_seen: int, last_seen: int, ended: int | None,
               qty: int, sold: int | None, p_sold: float | None, h: int) -> float | None:
    """Quant review 2: did a replayed auction sell within h hours? 1 / 0, the
    chance it sold (p_sold) for an unknown end in time, or None when it is
    not known (cancelled before h: censored; still listed and younger than h)."""
    in_time = ended is not None and ended - first_seen <= h * 3600
    if in_time and signal:
        return None                    # cancelled / relisted before h: censored
    if in_time and outcome == "unknown":
        return None if p_sold is None else float(p_sold)
    if in_time and outcome == "sold":
        return 1.0 if (sold or 0) >= qty else 0.0
    if in_time:
        return 0.0                     # expired (or cancelled with no sign) in time
    if ended is not None or last_seen - first_seen >= h * 3600:
        return 0.0                     # still listed after h hours
    return None


def calibrate(conn, region: str, scope: str, houses, models: dict, t_end: int,
              cases: int = CALIBRATION_CASES, seed: int | None = None) -> None:
    """Replays the model on auctions posted in the last ENGINE_DAYS days in
    the houses of a market: the chance it would have given when each was
    posted (only data from before that moment), against whether it sold in
    time. Once a day per market."""
    houses = tuple(houses)
    last = conn.execute("SELECT MAX(computed_at) FROM kpi_calibration WHERE region=? AND"
                        " scope=?", (region, scope)).fetchone()[0]
    if last and t_end - last < CALIBRATION_HOURS * 3600:
        return
    keys = list(models)
    if not keys:
        return
    first = t_end - (sm.ENGINE_DAYS - 7) * 86400   # a week of history before each case
    rng = random.Random(seed if seed is not None else t_end)
    _active_table(conn, keys)
    rows = conn.execute(
        "SELECT x.item_id, COALESCE(x.suffix, ''), x.first_seen, x.last_seen, x.ended_at,"
        " x.outcome, COALESCE(x.cancel_signal, ''), x.unit_price, x.start_quantity,"
        " x.sold_quantity, x.p_sold FROM auctions x JOIN temp.kpi_active a ON a.item_id = x.item_id"
        f" AND a.suffix = COALESCE(x.suffix, '') WHERE x.region=? AND x.house_id {_in(houses)}"
        " AND x.last_seen >= ? AND x.first_seen >= ? AND x.unit_price IS NOT NULL",
        (region, *houses, first, first)).fetchall()
    conn.execute("DROP TABLE IF EXISTS temp.kpi_active")
    if len(rows) > cases:
        rows = rng.sample(rows, cases)
    stats = {h: [0, 0, 0, 0.0] for h in sm.HORIZONS}  # cases, cases_80, hits_80, brier sum
    replay = []
    for case_no, (item, sfx, first_seen, last_seen, ended, outcome, signal, price, qty, sold,
                  p_sold) in enumerate(rows):
        model = models[(item, sfx)]
        hour = first_seen // 3600
        series = sm.Series(model.series.demand, model.series.posts, model.series.covered, hour,
                           model.series.first_hour, model.series.memo)
        ahead = conn.execute(
            "SELECT COALESCE(SUM(quantity), 0) FROM auctions INDEXED BY ix_auctions_item"
            " WHERE region=? AND house_id"
            f" {_in(houses)} AND item_id=? AND COALESCE(suffix, '')=? AND first_seen < ?"
            " AND last_seen >= ? AND unit_price <= ?",
            (region, *houses, item, sfx, first_seen, first_seen, price)).fetchone()[0]
        past = sm.Model(series, sm.Book([price - 1], [0, ahead]) if ahead else sm.Book([], [0]),
                        model.p50)
        daily = sm.daily_demand(model.series.demand, hour)
        r = price / model.p50 if model.p50 else 1.0
        for h in sm.HORIZONS:
            y = case_label(outcome, signal, first_seen, last_seen, ended, qty, sold, p_sold, h)
            if y is None:
                continue
            p = past.prob(price, qty, h, raw=True)
            replay.append((region, scope, h, p, y, first_seen, item, case_no, ahead, qty, daily, r))
            st = stats[h]
            st[0] += 1
            st[3] += (p - y) ** 2
            if 0.70 <= p < 0.90:
                st[1] += 1
                st[2] += y
    with conn:
        conn.execute("DELETE FROM kpi_calib_cases WHERE region=? AND scope=?", (region, scope))
        conn.executemany(
            "INSERT INTO kpi_calib_cases (region, scope, horizon, p, y, at, item_id, case_no,"
            " ahead, qty, daily, r) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", replay)
        for h, (n, n80, hits, brier) in stats.items():
            conn.execute("INSERT OR REPLACE INTO kpi_calibration VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                         (region, scope, h, t_end, n, n80, hits / n80 if n80 else None,
                          brier / n if n else None))


# ---------------------------------------------------------------- item sheet (12.7)
CURVE_POINTS = 12


def _dict(cur) -> dict | None:
    row = cur.fetchone()
    return dict(zip([d[0] for d in cur.description], row)) if row else None


def my_characters(conn) -> set[str]:
    names: set[str] = set()
    for sql in ("SELECT DISTINCT character FROM addon_scans",
                "SELECT DISTINCT character FROM my_auction_results"):
        try:
            names |= {c for (c,) in conn.execute(sql) if c}
        except sqlite3.OperationalError:
            pass
    return names


def own_books(conn, region: str, houses, mine: set[str] | None = None) -> dict:
    """P1: {(item_id, suffix): {unit price: units}} of the user's own
    auctions listed now (seller known from the in-game scans), so that the
    queue, the market floor and the flips leave them out."""
    houses = tuple(houses)
    mine = my_characters(conn) if mine is None else mine
    out: dict = {}
    if not houses or not mine:
        return out
    try:
        rows = conn.execute(
            "SELECT a.item_id, COALESCE(a.suffix, ''), a.unit_price, a.quantity, s.seller"
            " FROM addon_sellers s CROSS JOIN auctions a ON a.region = s.region"
            " AND a.house_id = s.house_id AND a.auction_id = s.auction_id"
            f" WHERE s.region=? AND s.house_id {_in(houses)} AND a.ended_at IS NULL"
            " AND a.unit_price IS NOT NULL", (region, *houses)).fetchall()
    except sqlite3.OperationalError:
        return out
    for item, sfx, price, qty, seller in rows:
        if _is_mine(seller, mine):
            book = out.setdefault((item, sfx), {})
            book[price] = book.get(price, 0) + (qty or 0)
    return out


def without_own(book: dict, own: dict | None) -> dict:
    """The order book less the user's own units (P1)."""
    if not own:
        return book
    return {p: u - own.get(p, 0) for p, u in book.items() if u - own.get(p, 0) > 0}


def _is_mine(seller: str | None, mine: set[str]) -> bool:
    if not seller:
        return False
    # the game names your own auctions 'Name Realm' or 'Name-Realm'
    return seller in mine or re.split(r"[-\s]", seller, maxsplit=1)[0] in mine


@dataclass
class ItemAnalysis:
    market: str                                     # market key (markets.py)
    market_name: str = ""                           # "PvE Horde"
    faction: str = ""
    house_ids: tuple = ()                           # the houses added up
    k: dict = field(default_factory=dict)          # item_kpis row of the market
    model: sm.Model | None = None
    pct: dict = field(default_factory=dict)        # p10..p90 of genuine sales
    stack: int = 1
    cut: float = 0.05
    deposit: float = 0.0
    targets: dict = field(default_factory=dict)
    verdict: str = ""
    verdict_tone: str | None = None
    reasons: list = field(default_factory=list)
    horizons: list = field(default_factory=list)    # rows for the verdict table
    prices: list = field(default_factory=list)      # (t, lowest price) per scan, 30 days
    trend_line: list = field(default_factory=list)  # (t, rolling 7-day median)
    sold: list = field(default_factory=list)        # (hour start, units bought)
    markers: list = field(default_factory=list)     # (t, label)
    curve: list = field(default_factory=list)       # rows price -> chance 2/8/24 h
    book: list = field(default_factory=list)        # price levels with marks
    mine_units: int = 0                             # my units in the book (left out)
    patterns: sm.Patterns | None = None
    markets: list = field(default_factory=list)     # same item in every market
    calibration: dict = field(default_factory=dict)
    results: list = field(default_factory=list)     # my mailbox results of the item
    results_summary: dict = field(default_factory=dict)
    evh: sm.GoldPerHour | None = None               # 12.9 most gold per hour
    own: dict = field(default_factory=dict)         # 12.10 own results and corrections
    recalibrated: bool = False
    survival: list = field(default_factory=list)    # 12.13 sold within 2/8/24 h by price band
    timing: object = None                           # 13.2 selltiming.Timing
    unsold: object = None                           # 13.3 selltiming.Unsold
    deposit_h: float = 0.0                          # deposit per unit and listing hour

    def chance(self, price: int, qty: int, hours: int) -> float | None:
        """Live: chance to sell qty units at price within hours (12.2)."""
        if self.model is None or not price:
            return None
        return self.model.prob(price, qty, hours)


def market_houses(conn, region: str, market: str) -> tuple:
    """The houses of a market (markets.py)."""
    from . import markets
    return tuple(h for (h,) in conn.execute(
        f"SELECT h.house_id FROM houses h WHERE h.region = ? AND {markets.MARKET_SQL} = ?"
        " ORDER BY h.house_id", (region, market)))


def item_analysis(conn, region: str, item_id: int, suffix: str, market: str,
                  tz=None, full: bool = True) -> ItemAnalysis:
    """Everything the Item analysis shows for one item in one market: every
    auction house of its server type and faction added up. full=False (My
    auctions) stops after the prices, the book and the advice: no survival
    table, price history, patterns or other markets, which only the item
    sheet shows and which read the most rows."""
    from . import markets
    sfx = suffix or ""
    a = ItemAnalysis(market, markets.name(market), markets.faction_of(market))
    houses = a.house_ids = market_houses(conn, region, market) or (-1,)
    a.cut = sm.cut_of(a.faction)
    try:
        a.k = _dict(conn.execute("SELECT * FROM item_kpis WHERE region=? AND scope=? AND"
                                 " item_id=? AND suffix=?",
                                 (region, market, item_id, sfx))) or {}
    except sqlite3.OperationalError:
        a.k = {}
    k = a.k
    t_end = conn.execute(f"SELECT MAX(taken_at) FROM snapshots WHERE region=? AND house_id"
                         f" {_in(houses)}", (region, *houses)).fetchone()[0] or 0
    now_hour = t_end // 3600
    keys = [(item_id, sfx)]

    # the book now, my own auctions left out of the queue
    mine = my_characters(conn)
    book: dict = {}
    own: dict = {}
    for price, qty, seller in conn.execute(
            "SELECT a.unit_price, a.quantity, s.seller FROM auctions a"
            " INDEXED BY ix_auctions_open_item LEFT JOIN addon_sellers s"
            " ON s.region = a.region AND s.house_id = a.house_id AND s.auction_id = a.auction_id"
            f" WHERE a.region=? AND a.house_id {_in(houses)} AND a.item_id=?"
            " AND COALESCE(a.suffix, '')=? AND a.ended_at IS NULL AND a.unit_price IS NOT NULL",
            (region, *houses, item_id, sfx)):
        book[price] = book.get(price, 0) + qty
        if _is_mine(seller, mine):
            own[price] = own.get(price, 0) + qty
    a.mine_units = sum(own.values())
    competition = {p: u - own.get(p, 0) for p, u in book.items() if u - own.get(p, 0) > 0}

    calib = calibration(conn, region, market)
    a.calibration = calib
    a.targets = targets_of(calib)
    p50 = k.get("p50")
    if p50:
        demand, posts = load_series(conn, region, houses, now_hour, keys)
        covered = covered_hours(conn, region, houses, (now_hour - (sm.ENGINE_DAYS + 1) * 24)
                                * 3600)
        series = sm.Series(_scaled(demand.get(keys[0], {}), k.get("miss_rate")),
                           posts.get(keys[0], {}), covered, now_hour)
        a.model = sm.Model(series, sm.Book.of(competition), p50)
        from . import ownresults
        recal = ownresults.recal_points(conn, region, market)
        offs = ownresults.offsets(conn, region, market)
        ownresults.apply_to(a.model, recal, offs, keys[0])
        a.recalibrated = USE_ISOTONIC and bool(recal)
        a.targets = targets_of(calib, a.recalibrated)
        market_off = offs.get((-1, ""))
        item_off = offs.get(keys[0])
        a.own = {"market_offset": market_off[0] if market_off else None,
                 "market_cases": market_off[1] / ownresults.OWN_WEIGHT
                 if market_off and ownresults.OWN_WEIGHT else None,
                 "item_offset": item_off[0] if item_off else None,
                 "item_cases": item_off[1] / ownresults.OWN_WEIGHT
                 if item_off and ownresults.OWN_WEIGHT else None,
                 "item_sold": item_off[2] / ownresults.OWN_WEIGHT
                 if item_off and ownresults.OWN_WEIGHT else None,
                 "item_expected": item_off[3] / ownresults.OWN_WEIGHT
                 if item_off and ownresults.OWN_WEIGHT else None,
                 "offset": a.model.offset}
        a.pct = {"p10": None, "p25": k.get("p25"), "p50": p50, "p75": k.get("p75"),
                 "p90": k.get("p90")}
        a.stack = k.get("stack_size") or stack_sizes(conn, region, houses,
                                                     t_end - 14 * 86400, keys).get(keys[0], 1)
        a.deposit = my_deposits(conn, region, houses).get(keys[0]) or 0.0
        res = {}
        for h in sm.HORIZONS:
            res[h] = sm.sell_prices(a.model, a.stack, a.pct, sm.sell_floor(k),
                                    k.get("p90"), a.cut, a.targets[h], a.deposit,
                                    horizons=(h,))[h]
        dep_h = ownresults.deposit_per_hour(conn, region).get(item_id, a.deposit / 24)
        if sm.EV_PER_HOUR:
            cands = [r.price for r in res.values() if r.price] + [
                int(v) for v in (a.pct.get("p50"), a.pct.get("p75"), a.pct.get("p90")) if v]
            a.evh = sm.gold_per_hour(a.model, a.stack, sm.allowed(
                cands, sm.sell_floor(k), sm.market_low(a.model)), a.cut, dep_h)
        from . import crafting, selltiming
        vendor = None
        try:
            row = conn.execute("SELECT sell_price FROM items WHERE item_id=?",
                               (item_id,)).fetchone()
            vendor = row[0] if row else None
        except sqlite3.OperationalError:
            pass
        a.deposit_h = deposit_hour(ownresults.deposit_per_hour(conn, region).get(item_id),
                                   a.deposit, vendor, crafting.DEPOSIT_RATE)
        a.unsold = selltiming.unsold_counts(conn, region, t_end - selltiming.OWN_DAYS * 86400,
                                            houses).get(item_id) if not sfx else None
        days = daily_prices(conn, region, houses, t_end // 86400 - 91, keys).get(keys[0], {})
        live_k = dict(k, **{f"price_{h}h_80": r.price for h, r in res.items()})
        a.timing = selltiming.timing(a.model, live_k, a.stack, a.pct, a.cut,
                                     a.targets.get(selltiming.PLAN_HORIZON, sm.TARGET),
                                     {d: v[2] for d, v in days.items()}, t_end // 86400,
                                     a.unsold.streak if a.unsold else 0)
        for h, r in res.items():
            if r.price:
                r.listing = selltiming.choose_listing(a.model, r.price, a.stack,
                                                      a.deposit_h).hours
            a.horizons.append({"horizon": f"{h} h", "hours": h, "price": r.price,
                               "low": r.low, "high": r.high,
                               "interval": (f"{_money(r.low)} – {_money(r.high)}"
                                            if r.low and r.high else ""),
                               "prob": r.prob, "eta": r.eta * 3600 if r.eta else None,
                               "net": r.net, "total": r.net * a.stack if r.net else None,
                               "listing": f"{r.listing} h", "wait": r.wait,
                               "note": price_note(r),
                               "grade": "C" if r.fallback else (k.get("grade") or "")})
        _verdict(a, res)
        _timing_reasons(a, t_end)
        lo = min(x for x in (k.get("p25"), k.get("min_price_now"), p50) if x)
        hi = max(x for x in (k.get("p90"), p50) if x)
        steps = [int(lo * (hi / lo) ** (i / (CURVE_POINTS - 1))) for i in range(CURVE_POINTS)] \
            if hi > lo else [lo]
        for price in sorted(set(steps)):
            a.curve.append({"price": price, "ahead": a.model.book.ahead(price),
                            **{f"p{h}": a.model.prob(price, a.stack, h) for h in sm.HORIZONS}})
        cum = 0
        for price in sorted(book)[:200]:
            cum += book[price]
            a.book.append({"unit_price": price, "quantity": book[price], "cumulative": cum,
                           "mine": own.get(price, 0), "mark": ""})
        # each recommended price goes on the first level it undercuts
        for h, r in res.items():
            if r.price is None:
                continue
            row = next((x for x in a.book if x["unit_price"] > r.price), None)
            if row is not None:
                text = f"{h} h price {_money(r.price)} just below"
                row["mark"] = f"{row['mark']}, {text}" if row["mark"] else text
        if full:
            a.survival = survival_by_band(conn, region, houses, item_id, sfx, k, t_end)
    else:
        a.verdict = "No sales seen in this auction house yet"
        a.reasons.append("The prices for 2, 8 and 24 hours need genuine sales of the item in"
                         f" the {a.market_name} auction house.")
    if not full:
        return a

    # price history (the lowest price of the market each hour), trend line and events
    since = t_end - 30 * 86400
    table, extra = ("item_snapshots", "") if not sfx else ("variant_snapshots",
                                                          " AND x.suffix = ?")
    tail = (item_id,) if not sfx else (item_id, sfx)

    def lowest(start: int) -> list:
        return [(t, p) for t, p in conn.execute(
            f"SELECT MAX(s.taken_at), MIN(x.min_price) FROM snapshots s JOIN {table} x"
            f" ON x.snapshot_id = s.id WHERE s.region=? AND s.house_id {_in(houses)}"
            f" AND s.taken_at >= ? AND x.item_id = ?{extra} AND x.min_price > 0"
            " GROUP BY s.taken_at / 3600 ORDER BY 1", (region, *houses, start, *tail))]

    a.prices = lowest(since)
    if a.prices:
        logs = [(t, math.log(p)) for t, p in a.prices]
        trail = []
        times = [t for t, _ in logs]
        from bisect import bisect_left
        for i, (t, _y) in enumerate(logs):
            lo = bisect_left(times, t - 7 * 86400)
            trail.append((t, math.exp(sm.median([y for _, y in logs[lo:i + 1]]))))
        a.trend_line = trail
    long_prices = lowest(t_end - 90 * 86400)
    demand_hours: dict = {}
    for day, hour, units in conn.execute(
            f"SELECT day, hour, units FROM kpi_hours WHERE region=? AND house_id {_in(houses)}"
            " AND item_id=? AND suffix=? AND day >= ?",
            (region, *houses, item_id, sfx, t_end // 86400 - sm.ENGINE_DAYS)):
        demand_hours[day * 24 + hour] = demand_hours.get(day * 24 + hour, 0) + units
    a.sold = sorted((h * 3600, u) for h, u in demand_hours.items() if h * 3600 >= since)
    a.patterns = sm.patterns(long_prices, demand_hours, tz)
    if a.prices:
        start = a.prices[0][0]
        a.markers = [(t, "Weekly reset") for t in sm.weekly_resets(region, start, t_end)]
        try:
            from datetime import datetime
            for day, label in conn.execute("SELECT day, label FROM events"):
                try:
                    t = int(datetime.strptime(day, "%Y-%m-%d").timestamp())
                except ValueError:
                    continue
                if start <= t <= t_end:
                    a.markers.append((t, label))
        except sqlite3.OperationalError:
            pass

    # every market
    try:
        rows = [dict(zip(("market", "min_price_now", "p50", "velocity_per_hour",
                          "price_8h_80", "price_24h_80", "grade", "trend_7d"), r))
                for r in conn.execute(
            "SELECT scope, min_price_now, p50, velocity_per_hour, price_8h_80, price_24h_80,"
            " grade, trend_7d FROM item_kpis WHERE region=? AND item_id=? AND suffix=?",
            (region, item_id, sfx))]
    except sqlite3.OperationalError:
        rows = []
    a.markets = sorted((dict(r, name=markets.name(r["market"])) for r in rows
                        if markets.is_market(r["market"])), key=lambda r: markets.order(r["market"]))

    # my results
    try:
        a.results = [dict(zip(("received_at", "outcome", "character", "quantity", "unit_price",
                               "gross", "cut", "deposit", "net", "house_id"), r))
                     for r in conn.execute(
            "SELECT received_at, outcome, character, quantity, unit_price, gross, cut, deposit,"
            " net, house_id FROM my_auction_results WHERE region=? AND item_id=?"
            " ORDER BY received_at DESC LIMIT 500", (region, item_id))]
    except sqlite3.OperationalError:
        a.results = []
    sold = [r for r in a.results if r["outcome"] == "sold"]
    a.results_summary = {
        "sold": len(sold), "expired": sum(r["outcome"] == "expired" for r in a.results),
        "cancelled": sum(r["outcome"] == "cancelled" for r in a.results),
        "net": sum(r["net"] or 0 for r in sold),
        "units": sum(r["quantity"] or 0 for r in sold),
        "avg_price": (sum(r["gross"] or 0 for r in sold) / sum(r["quantity"] or 0 for r in sold)
                      if sum(r["quantity"] or 0 for r in sold) else None),
    }
    return a


def survival_by_band(conn, region: str, houses, item_id: int, sfx: str, k: dict,
                     t_end: int) -> list[dict]:
    """12.13 Kaplan-Meier: share of the auctions of the last 14 days sold
    within 2, 8 and 24 h, by price band against the sale percentiles.
    Expired and cancelled auctions are censored at their end."""
    p25, p50, p75 = k.get("p25"), k.get("p50"), k.get("p75")
    if not (p25 and p50 and p75):
        return []
    bands = (("Below P25", 0, p25), ("P25 – P50", p25, p50), ("P50 – P75", p50, p75),
             ("Above P75", p75, 10 ** 15))
    groups: dict = {b[0]: [] for b in bands}
    try:
        cur = conn.execute(
            "SELECT unit_price, first_seen, COALESCE(ended_at, last_seen), outcome,"
            " COALESCE(cancel_signal, '') FROM auctions INDEXED BY ix_auctions_item"
            " WHERE region=? AND house_id"
            f" {_in(houses)} AND item_id=? AND COALESCE(suffix, '')=? AND first_seen >= ?"
            " AND unit_price IS NOT NULL AND (ended_at IS NOT NULL OR last_seen < ?)",
            (region, *houses, item_id, sfx, t_end - 14 * 86400, t_end - 3600))
        for price, first, end, outcome, signal in cur:
            hours = max(0.05, (end - first) / 3600)
            sold = outcome == "sold" and not signal
            for name, lo, hi in bands:
                if lo <= price < hi:
                    groups[name].append((hours, sold, 1.0))
                    break
    except sqlite3.OperationalError:
        return []
    out = []
    for name, _lo, _hi in bands:
        g = groups[name]
        km = sm.kaplan_meier(g)
        out.append({"band": name, "auctions": len(g),
                    **{f"s{h}": km.get(h) if g else None for h in sm.HORIZONS}})
    return out


def _money(copper) -> str:
    from .fmt import format_money
    return format_money(copper)


def _verdict(a: ItemAnalysis, res: dict) -> None:
    k = a.k
    vs = k.get("price_vs_normal")
    regime = k.get("regime_change") or 0
    trend = k.get("trend_7d")
    sellable = [h for h, r in res.items() if r.price]
    if not sellable:
        a.verdict, a.verdict_tone = "Wait", "red"
        a.reasons.append("No price above the minimum reaches the chance in 24 hours: too many"
                         " units are listed cheaper for the buyers expected.")
        return
    if vs is not None and vs <= -0.15 and (trend or 0) <= 0:
        a.verdict, a.verdict_tone = "Wait: the price is low now", "red"
        a.reasons.append(f"The lowest price is {abs(vs):.0%} under its usual level and not"
                         " rising.")
    elif regime < 0:
        a.verdict, a.verdict_tone = "Sell now: the price has dropped and stayed down", None
        a.reasons.append("The price jumped down and has not come back for at least a day:"
                         " waiting for the old level may not pay.")
    else:
        a.verdict, a.verdict_tone = "Sell now", "green"
    waiting = [h for h, r in res.items() if r.wait]
    if waiting:
        a.reasons.append("Within " + " and ".join(f"{h} h" for h in waiting) + " it only"
                         " sells under the min price: better give it more time.")
    top = [h for h, r in res.items() if r.queue_top]
    if top:
        r = res[top[0]]
        a.reasons.append("Within " + " and ".join(f"{h} h" for h in top) + " no price above"
                         f" the cheapest listing reaches the chance aimed at, so the price is"
                         f" {_money(r.price)}: first in the queue, never far below the market"
                         " (Settings > Price algorithm).")
    best = max(sellable, key=lambda h: res[h].net or 0)
    a.reasons.append(f"Best net gold per unit: within {best} h at"
                     f" {_money(res[best].price)}.")
    if regime > 0:
        a.reasons.append("The price jumped up and stayed up for at least a day.")
    if trend is not None and abs(trend) >= 0.05:
        a.reasons.append(f"Trend of the last 7 days: {trend:+.0%} a week.")
    if a.mine_units:
        a.reasons.append(f"{a.mine_units:,} units listed by your characters are left out of"
                         " the queue.")


def _timing_reasons(a: ItemAnalysis, now_ts: int) -> None:
    """13: duration, sell now or wait, and your unsold auctions, in the verdict."""
    from . import selltiming
    t = a.timing
    plan = next((r for r in a.horizons if r["hours"] == selltiming.PLAN_HORIZON), None)
    if plan and plan.get("price"):
        a.reasons.append(f"Post the {selltiming.PLAN_HORIZON} h price for {plan['listing']}"
                         " (the listing time with the lowest expected cost of re-posting).")
    if t is not None and t.code not in ("none", ""):
        at = int(now_ts + t.wait_h * 3600) if t.wait_h else None
        text = selltiming.when_text(t.code, t.wait_h, at)
        a.reasons.append(f"When: {text}: {t.reason}"
                         + (f" ({_money(t.price_now)} now, about {_money(t.price_then)} then)."
                            if t.code in ("later", "days") and t.price_then else "."))
        if t.code in ("later", "days") and a.verdict_tone != "red":
            a.verdict, a.verdict_tone = f"{text}: {t.reason}", None
    u = a.unsold
    if u is not None and (u.expired or u.cancelled):
        a.reasons.append(f"Your auctions of the last {selltiming.OWN_DAYS} days: {u.sold} sold,"
                         f" {u.expired} expired, {u.cancelled} cancelled"
                         + (f"; {u.streak} unsold in a row since the last sale."
                            if u.streak else "."))
