"""Methodology v2 (docs/price-analysis.md section 12) on top of kpis.py.

* house_v2(): per house, after the classic KPIs of kpis.finalize: shrinkage
  toward the faction for thin houses (12.1), the 2 / 8 / 24 h prices at 80 %
  with their time and net gold (12.2), demand bands, competition, trends and
  data quality (12.6), the seller-based correction of sales (12.4) and the
  calibration of the 80 % (12.3, once a day).
* item_analysis(): everything the Item analysis section of the item sheet
  shows for one item in one house (12.7, 12.8).
"""

from __future__ import annotations

import logging
import math
import random
import sqlite3
import time

from . import sellmodel as sm

log = logging.getLogger(__name__)

MIN_ENGINE_UNITS = 5        # genuine units sold in the window to run the model
CALIBRATION_HOURS = 20      # calibration at most once a day
CALIBRATION_CASES = 300     # auctions replayed per house
CALIB_MIN_CASES = 30        # 80 % cases needed to trust the hit rate
CALIB_LOW = 0.75            # below this the house uses the 85 % quantile
MISS_K = 20                 # prior strength of the house rate for an item's miss rate


# ---------------------------------------------------------------- loading
def covered_hours(conn, region: str, house_id: int, since: int) -> frozenset:
    return frozenset(t // 3600 for (t,) in conn.execute(
        "SELECT taken_at FROM snapshots WHERE region=? AND house_id=? AND taken_at >= ?",
        (region, house_id, since)))


def _active_table(conn, keys) -> None:
    conn.execute("DROP TABLE IF EXISTS temp.kpi_active")
    conn.execute("CREATE TEMP TABLE kpi_active (item_id INTEGER, suffix TEXT,"
                 " PRIMARY KEY (item_id, suffix))")
    conn.executemany("INSERT INTO temp.kpi_active VALUES (?, ?)", list(keys))


def load_series(conn, region: str, house_id: int, now_hour: int, keys=None) -> tuple:
    """(demand, posts) per (item_id, suffix) of the last ENGINE_DAYS days,
    for the keys in temp.kpi_active (keys=None) or the given keys."""
    first_hour = now_hour - (sm.ENGINE_DAYS + 1) * 24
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
            f" WHERE k.region=? AND k.house_id=? AND k.day >= ?",
            (region, house_id, first_hour // 24))
    else:
        cur = conn.execute(
            "SELECT k.item_id, k.suffix, k.day * 24 + k.hour, k.units FROM kpi_hours k"
            f" WHERE k.region=? AND k.house_id=? AND k.day >= ?{join_d}",
            (region, house_id, first_hour // 24, *args_extra))
    for item, sfx, hour, units in cur:
        demand.setdefault((item, sfx), {})[hour] = units
    if keys is None:
        cur = conn.execute(
            f"SELECT k.item_id, k.suffix, k.hour, k.rb, k.units FROM kpi_posted k{join_p}"
            f" WHERE k.region=? AND k.house_id=? AND k.hour >= ?",
            (region, house_id, first_hour))
    else:
        cur = conn.execute(
            "SELECT k.item_id, k.suffix, k.hour, k.rb, k.units FROM kpi_posted k"
            f" WHERE k.region=? AND k.house_id=? AND k.hour >= ?{join_p}",
            (region, house_id, first_hour, *args_extra))
    for item, sfx, hour, rb, units in cur:
        posts.setdefault((item, sfx), {}).setdefault(hour, {})[rb] = units
    return demand, posts


def stack_sizes(conn, region: str, house_id: int, since: int, keys=None) -> dict:
    """Median posted stack per (item_id, suffix) since `since`."""
    counts: dict = {}
    if keys is None:
        cur = conn.execute(
            "SELECT x.item_id, COALESCE(x.suffix, ''), x.start_quantity, COUNT(*)"
            " FROM auctions x JOIN temp.kpi_active a ON a.item_id = x.item_id"
            " AND a.suffix = COALESCE(x.suffix, '') WHERE x.region=? AND x.house_id=?"
            " AND x.last_seen >= ? AND x.first_seen >= ? GROUP BY 1, 2, 3",
            (region, house_id, since, since))
    else:
        (item_id, suffix), = keys
        cur = conn.execute(
            "SELECT item_id, COALESCE(suffix, ''), start_quantity, COUNT(*) FROM auctions"
            " WHERE region=? AND house_id=? AND item_id=? AND COALESCE(suffix, '')=?"
            " AND first_seen >= ? GROUP BY 1, 2, 3", (region, house_id, item_id, suffix, since))
    for item, sfx, qty, n in cur:
        counts.setdefault((item, sfx), []).append((qty, n))
    return {k: int(sm.weighted_quantile(v, 0.5)) for k, v in counts.items()}


def daily_prices(conn, region: str, house_id: int, since_day: int, keys=None) -> dict:
    """{(item, suffix): {day: (lo, hi, geometric mean)}} of the lowest price."""
    out: dict = {}
    if keys is None:
        cur = conn.execute(
            "SELECT p.item_id, p.suffix, p.day, p.lo, p.hi, p.sum_log, p.n FROM kpi_price_daily p"
            " JOIN temp.kpi_active a ON a.item_id = p.item_id AND a.suffix = p.suffix"
            " WHERE p.region=? AND p.house_id=? AND p.day >= ?", (region, house_id, since_day))
    else:
        (item_id, suffix), = keys
        cur = conn.execute(
            "SELECT item_id, suffix, day, lo, hi, sum_log, n FROM kpi_price_daily WHERE region=?"
            " AND house_id=? AND item_id=? AND suffix=? AND day >= ?",
            (region, house_id, item_id, suffix, since_day))
    for item, sfx, day, lo, hi, sum_log, n in cur:
        out.setdefault((item, sfx), {})[day] = (lo, hi, math.exp(sum_log / n) if n else None)
    return out


def undercut_minutes(conn, region: str, house_id: int, since: int, keys=None) -> dict:
    """Median minutes between two drops of the lowest price (a cheaper
    listing appearing), plain items only."""
    if keys is None:
        join = " JOIN temp.kpi_active a ON a.item_id = i.item_id AND a.suffix = ''"
        args: tuple = (region, house_id, since)
        extra = ""
    else:
        (item_id, _sfx), = keys
        join, extra, args = "", " AND i.item_id = ?", (region, house_id, since, item_id)
    try:
        cur = conn.execute(
            "SELECT item_id, taken_at FROM (SELECT i.item_id, s.taken_at, i.min_price,"
            " LAG(i.min_price) OVER (PARTITION BY i.item_id ORDER BY s.taken_at) AS prev"
            f" FROM snapshots s JOIN item_snapshots i ON i.snapshot_id = s.id{join}"
            f" WHERE s.region=? AND s.house_id=? AND s.taken_at >= ?{extra})"
            " WHERE min_price < prev ORDER BY item_id, taken_at", args)
    except sqlite3.OperationalError:  # very old SQLite without window functions
        return {}
    drops: dict = {}
    for item, t in cur:
        drops.setdefault(item, []).append(t)
    out = {}
    for item, ts in drops.items():
        gaps = [(b - a) / 60 for a, b in zip(ts, ts[1:])]
        if len(gaps) >= 3:
            out[(item, "")] = sm.median(gaps)
    return out


def latest_addon_scan(conn, region: str, house_id: int) -> str | None:
    row = conn.execute("SELECT scan_id FROM addon_scans WHERE region=? AND api_house_id=?"
                       " AND rows_stored > 0 ORDER BY started_at DESC LIMIT 1",
                       (region, house_id)).fetchone()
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
                    sum(x * x for x in shares) if shares else None, m / n if n else None)
    return out


def miss_rates(conn, region: str, house_id: int, since: int) -> tuple[float | None, dict]:
    """12.4: of the matched auctions (seller known) counted as genuinely
    sold, the share whose seller posted the same item again within the next
    scan (a re-post or a reset, so not a sale). (house rate, {key: (k, n)})."""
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
            " FROM addon_sellers s JOIN auctions a ON a.region = s.region"
            "  AND a.house_id = s.house_id AND a.auction_id = s.auction_id"
            " WHERE s.region=? AND s.house_id=? AND a.outcome = 'sold'"
            "  AND COALESCE(a.cancel_signal, '') = '' AND a.ended_at > ?"
            " GROUP BY 1, 2", (region, house_id, since))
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


def calibration(conn, region: str, house_id: int) -> dict:
    """{horizon: (hit_80, cases_80, brier, cases)} last stored."""
    try:
        return {h: (hit, c80, brier, cases) for h, hit, c80, brier, cases in conn.execute(
            "SELECT horizon, hit_80, cases_80, brier, cases FROM kpi_calibration"
            " WHERE region=? AND house_id=?", (region, house_id))}
    except sqlite3.OperationalError:
        return {}


def targets_of(calib: dict) -> dict:
    """The chance to aim at per horizon: 85 % where the 80 % proved optimistic."""
    out = {}
    for h in sm.HORIZONS:
        hit, c80, _b, _n = calib.get(h, (None, 0, None, 0))
        out[h] = sm.STRICT_TARGET if (hit is not None and c80 >= CALIB_MIN_CASES
                                      and hit < CALIB_LOW) else sm.TARGET
    return out


def my_deposits(conn, region: str, house_id: int) -> dict:
    """Median deposit per unit by item from the user's mailbox results."""
    out: dict = {}
    try:
        for item, dep, qty in conn.execute(
                "SELECT item_id, deposit, quantity FROM my_auction_results WHERE region=?"
                " AND (house_id=? OR house_id IS NULL) AND deposit > 0 AND quantity > 0"
                " AND item_id IS NOT NULL", (region, house_id)):
            out.setdefault((item, ""), []).append(dep / qty)
    except sqlite3.OperationalError:
        return {}
    return {k: sm.median(v) for k, v in out.items()}


# ---------------------------------------------------------------- per house (kpis.py)
def shrink_kpis(k: dict, f: dict | None, n: float) -> None:
    """12.1 in place: thin houses lean on their faction."""
    k["shrink_weight"] = n / (n + sm.K_SHRINK)
    if not f or f is k:
        return
    for c in ("p25", "p50", "p75", "p90", "floor_price"):
        k[c] = sm.shrink_price(k.get(c), n, f.get(c))
    for c in ("sell_prob_8h", "sell_prob_24h", "str_low", "str_high", "cancel_share"):
        k[c] = sm.shrink(k.get(c), n, f.get(c))
    if k.get("max_price") and k.get("p90"):
        k["max_price"] = min(k["max_price"], k["p90"])


def percentiles_of(acc) -> dict:
    from .kpis import weighted_percentiles
    qs = (0.1, 0.25, 0.5, 0.75, 0.9)
    return dict(zip(("p10", "p25", "p50", "p75", "p90"), weighted_percentiles(acc.prices, qs)))


def engine_fields(model: sm.Model, k: dict, pct: dict, qty: int, cut: float,
                  targets: dict, deposit: float = 0.0) -> dict:
    """The 12.2 / 12.6 fields of one item from its model."""
    out: dict = {"stack_size": qty, "sell_target": targets.get(8, sm.TARGET)}
    few = False
    for h in sm.HORIZONS:
        res = sm.sell_prices(model, qty, pct, k.get("floor_price"), pct.get("p90"), cut,
                             targets[h], deposit, horizons=(h,))[h]
        few = few or res.fallback
        out[f"price_{h}h_80"] = res.price
        out[f"prob_{h}h"] = res.prob
        out[f"eta_{h}h"] = res.eta
        out[f"net_{h}h"] = res.net
        for q, v in zip(("p10", "p50", "p90"), model.demand_quantiles(h)):
            out[f"demand_{h}h_{q}"] = v
    out["engine"] = "few windows" if few else "ok"
    out["inflow_below_p50_per_h"] = model.inflow_below(0)
    return out


def house_v2(conn, region: str, house_id: int, faction: str, market, house_k: dict,
             faction_k: dict) -> None:
    """Adds the v2 fields to the KPI dicts of one house (in place)."""
    started = time.monotonic()
    t_end = market.t_end
    now_hour = t_end // 3600
    window_start = t_end - 14 * 86400
    house_rate, per_item = miss_rates(conn, region, house_id, window_start)
    calib = calibration(conn, region, house_id)
    targets = targets_of(calib)
    hit8 = calib.get(8, (None, 0, None, 0))
    for key, k in house_k.items():
        acc = market.items[key]
        shrink_kpis(k, faction_k.get(key), acc.ended)
        k["history_hours"] = market.history_hours
        k["calib_hit_80"], k["calib_cases"] = hit8[0], hit8[1]
        units, gap = sm.Book.of(acc.book).wall()
        k["wall_units"], k["gap_next_pct"] = units, gap
        miss = item_miss_rate(house_rate, per_item.get(key))
        k["miss_rate"] = miss
        if miss is not None and k.get("velocity_per_hour") is not None:
            k["velocity_per_hour"] *= 1 - miss
            if k["velocity_per_hour"] and k.get("listed_units") is not None:
                k["days_of_supply"] = k["listed_units"] / (k["velocity_per_hour"] * 24)
    active = [key for key, k in house_k.items()
              if k.get("p50") and (k.get("sold_units") or 0) >= MIN_ENGINE_UNITS]
    for key, k in house_k.items():
        if key not in active:
            k["engine"] = "no sales" if not k.get("sold_units") else "few sales"
    seller_stats = sellers(conn, latest_addon_scan(conn, region, house_id))
    for key, (n_sellers, top3, hhi, matched) in seller_stats.items():
        if key in house_k:
            k = house_k[key]
            k["active_sellers"], k["top3_share"], k["hhi"] = n_sellers, top3, hhi
            k["matched_share"] = matched
    if not active:
        return
    _active_table(conn, active)
    covered = covered_hours(conn, region, house_id, (now_hour - (sm.ENGINE_DAYS + 1) * 24) * 3600)
    demand, posts = load_series(conn, region, house_id, now_hour)
    stacks = stack_sizes(conn, region, house_id, t_end - 14 * 86400)
    days = daily_prices(conn, region, house_id, t_end // 86400 - 91)
    undercuts = undercut_minutes(conn, region, house_id, t_end - 7 * 86400)
    deposits = my_deposits(conn, region, house_id)
    cut = sm.cut_of(faction)
    models = {}
    for key in active:
        k = house_k[key]
        acc = market.items[key]
        series = sm.Series(_scaled(demand.get(key, {}), k.get("miss_rate")),
                           posts.get(key, {}), covered, now_hour)
        model = sm.Model(series, sm.Book.of(acc.book), k["p50"])
        models[key] = model
        pct = percentiles_of(acc)
        pct.update({c: k.get(c) for c in ("p25", "p50", "p75", "p90")})
        k.update(engine_fields(model, k, pct, stacks.get(key) or 1, cut, targets,
                               deposits.get(key) or 0.0))
        k["undercut_minutes"] = undercuts.get(key)
        k.update(trend_fields(days.get(key, {}), t_end // 86400))
    conn.execute("DROP TABLE IF EXISTS temp.kpi_active")
    calibrate(conn, region, house_id, models, t_end)
    log.info("House %s: sell-time model for %d items in %.1f s", house_id, len(active),
             time.monotonic() - started)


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
def calibrate(conn, region: str, house_id: int, models: dict, t_end: int, cases: int = CALIBRATION_CASES, seed: int | None = None) -> None:
    """Replays the model on auctions posted in the last ENGINE_DAYS days: the
    chance it would have given when each was posted (only data from before
    that moment), against whether it sold in time. Once a day per house."""
    last = conn.execute("SELECT MAX(computed_at) FROM kpi_calibration WHERE region=? AND"
                        " house_id=?", (region, house_id)).fetchone()[0]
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
        " x.sold_quantity FROM auctions x JOIN temp.kpi_active a ON a.item_id = x.item_id"
        " AND a.suffix = COALESCE(x.suffix, '') WHERE x.region=? AND x.house_id=?"
        " AND x.last_seen >= ? AND x.first_seen >= ? AND x.unit_price IS NOT NULL",
        (region, house_id, first, first)).fetchall()
    conn.execute("DROP TABLE IF EXISTS temp.kpi_active")
    if len(rows) > cases:
        rows = rng.sample(rows, cases)
    stats = {h: [0, 0, 0, 0.0] for h in sm.HORIZONS}  # cases, cases_80, hits_80, brier sum
    for item, sfx, first_seen, last_seen, ended, outcome, signal, price, qty, sold in rows:
        model = models[(item, sfx)]
        hour = first_seen // 3600
        series = sm.Series(model.series.demand, model.series.posts, model.series.covered, hour)
        ahead = conn.execute(
            "SELECT COALESCE(SUM(quantity), 0) FROM auctions WHERE region=? AND house_id=?"
            " AND item_id=? AND COALESCE(suffix, '')=? AND first_seen < ? AND last_seen >= ?"
            " AND unit_price <= ?", (region, house_id, item, sfx, first_seen, first_seen,
                                    price)).fetchone()[0]
        past = sm.Model(series, sm.Book([price - 1], [0, ahead]) if ahead else sm.Book([], [0]),
                        model.p50)
        for h in sm.HORIZONS:
            sold_in_time = (outcome == "sold" and signal == "" and ended is not None
                            and ended - first_seen <= h * 3600 and sold >= qty)
            resolved = sold_in_time or ended is not None or last_seen - first_seen >= h * 3600
            if not resolved or outcome == "unknown":
                continue
            p = past.prob(price, qty, h)
            y = 1.0 if sold_in_time else 0.0
            st = stats[h]
            st[0] += 1
            st[3] += (p - y) ** 2
            if 0.70 <= p < 0.90:
                st[1] += 1
                st[2] += y
    with conn:
        for h, (n, n80, hits, brier) in stats.items():
            conn.execute("INSERT OR REPLACE INTO kpi_calibration VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                         (region, house_id, h, t_end, n, n80, hits / n80 if n80 else None,
                          brier / n if n else None))
