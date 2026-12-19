"""Read-only reconstruction of one flip recommendation (Earthroot case).

Usage: python3 claude-recon.py <code dir> <data dir> <item id> <computed_at> [scope]

Opens history.db / stats.db / addon.db with immutable=1 (no write, WAL not
read: the files as of their last checkpoint), rebuilds the item's fair value,
sell-time model and flip sweep with the app's own functions and prints what
each figure was made of. Prints JSON.
"""
import json
import math
import sqlite3
import sys

CODE, DATA, ITEM, T = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
SCOPE = sys.argv[5] if len(sys.argv) > 5 else "pve_horde"
sys.path.insert(0, CODE)
from auction_forever import analysis, flipping, ownresults, tuning  # noqa: E402
from auction_forever import sellmodel as sm  # noqa: E402

out = {"item": ITEM, "scope": SCOPE, "computed_at": T}


import os  # noqa: E402
FILES = {"history.db": os.environ.get("HIST"), "stats.db": os.environ.get("STATS"),
         "addon.db": os.environ.get("ADDON")}


def ro(name):
    return f"file:{FILES.get(name) or DATA + '/' + name}?immutable=1"


conn = sqlite3.connect(ro("history.db"), uri=True)
conn.execute("ATTACH DATABASE ? AS stats", (ro("stats.db"),))
conn.execute("ATTACH DATABASE ? AS addon", (ro("addon.db"),))
conn.execute("PRAGMA temp_store=memory")
REG = "eu"

# --- the statistics run and its settings
run = conn.execute("SELECT run_id, computed_at, published_at FROM kpi_market_runs WHERE region=?"
                   " AND scope=? ORDER BY ABS(computed_at - ?) LIMIT 1", (REG, SCOPE, T)).fetchone()
out["run"] = run
settings = None
if run:
    r = conn.execute("SELECT app_version, settings FROM kpi_snapshot_runs WHERE run_id=?",
                     (run[0],)).fetchone()
    if r:
        out["app_version"] = r[0]
        settings = json.loads(r[1])
if settings is None:   # the run is not a day's first: the newest captured settings
    r = conn.execute("SELECT run_id, app_version, settings FROM kpi_snapshot_runs"
                     " WHERE started_at <= ? ORDER BY started_at DESC LIMIT 1", (T,)).fetchone()
    out["settings_from_run"] = r[0]
    out["app_version"] = r[1]
    settings = json.loads(r[2])
tuning.apply(settings)
out["flip_settings"] = {k: getattr(flipping, k) for k in (
    "Z_MIN", "MIN_ROI", "MIN_PROFIT", "MAX_HALF_LIFE_H", "HORIZON", "DEMAND_SHARE", "FAIR_DAYS",
    "FAIR_SOURCE", "FAIR_SALES_DAYS", "FAIR_ROBUST", "MIN_HISTORY_DAYS", "FDR", "CAPITAL",
    "CAPITAL_AUTO", "UNSOLD_VALUE")}

houses = analysis.market_houses(conn, REG, SCOPE)
out["houses"] = houses
scans = conn.execute(f"SELECT taken_at FROM snapshots WHERE region=? AND house_id IN"
                     f" ({','.join('?' * len(houses))}) ORDER BY taken_at DESC LIMIT 6",
                     (REG, *houses)).fetchall()
out["last_scans"] = [s[0] for s in scans]
t_end = max(s[0] for s in scans if s[0] <= T)
out["t_end"] = t_end
out["scans_after_T_in_file"] = [s[0] for s in scans if s[0] > T]

k = analysis._dict(conn.execute("SELECT * FROM item_kpis WHERE region=? AND scope=? AND"
                                " item_id=? AND suffix=''", (REG, SCOPE, ITEM)))
out["stored"] = {c: k.get(c) for c in (
    "computed_at", "min_price_now", "buy_vwap", "buy_units", "fair_value", "fair_sigma", "flip_z",
    "half_life_h", "flip_units", "flip_max_buy", "flip_cost", "flip_resell", "flip_prob",
    "flip_profit", "flip_roi", "flip_exit_h", "flip_cvar", "flip_kelly", "flip_ok", "flip_why",
    "flip_fill", "regime_change", "p25", "p50", "p75", "p90", "floor_price", "price_24h_80",
    "velocity_per_hour", "listed_units", "demand_24h_p50", "miss_rate", "sold_units",
    "ended_auctions", "auctions_with_sale", "cancelled_units", "grade", "trend_7d",
    "volatility_day", "top3_share", "window_hours")}

# --- fair value: the daily average price of the units sold (sales_hourly)
since = t_end - flipping.FAIR_DAYS * 86400
sales_rows = conn.execute(
    "SELECT hour / 86400, SUM(sold_value), SUM(sold), SUM(unknown), SUM(expired) FROM sales_hourly"
    f" WHERE region=? AND house_id IN ({','.join('?' * len(houses))}) AND item_id=?"
    " AND hour >= ? AND hour <= ? GROUP BY 1 ORDER BY 1",
    (REG, *houses, ITEM, since, t_end)).fetchall()
out["fair_series"] = [{"day": d, "avg": (v / u if u else None), "sold": u, "unknown": un,
                       "expired": ex} for d, v, u, un, ex in sales_rows]
skip = analysis.event_days(conn)
pts = [(d, v / u) for d, v, u, _, _ in sales_rows if u and v and not (
    flipping.EXCLUDE_EVENTS and d in skip)]
out["event_days_skipped"] = sorted(d for d, *_ in sales_rows if d in skip)
fair = flipping.fair_value(pts, 24.0, "sales")
ys = [math.log(p) for _, p in pts]
hy = flipping.hampel(ys, flipping.FAIR_HAMPEL_WINDOW, flipping.FAIR_HAMPEL_K) \
    if flipping.FAIR_ROBUST else ys
levels, p_last, q, r = flipping.kalman_level(hy, 24.0)
out["fair_steps"] = [{"day": d, "avg": round(p, 1), "after_hampel": round(math.exp(h), 1),
                      "level": round(math.exp(lv), 1)} for (d, p), h, lv in zip(pts, hy, levels)]
out["fair"] = {"price": fair.price, "sigma": fair.sigma, "half_life_h": fair.half_life_h,
               "points": fair.points, "days": fair.days, "R": r, "Q": q, "P": p_last}
buy = k.get("buy_vwap") or k.get("min_price_now")
out["z_reproduced"] = fair.z(buy)

# --- regime change detector input: centre of the daily lowest price
days = analysis.daily_prices(conn, REG, houses, t_end // 86400 - 91,
                             [(ITEM, "")]).get((ITEM, ""), {})
centre = {d: v[2] for d, v in days.items() if v[2]}
last_day = t_end // 86400
out["regime_input"] = {d: centre[d] for d in sorted(centre) if d > last_day - 12}
out["regime_reproduced"] = sm.regime_change(centre, last_day)


def check(day):
    recent = [centre[d] for d in range(day - 2, day + 1) if centre.get(d)]
    base = [centre[d] for d in range(day - 9, day - 2) if centre.get(d)]
    lb = [math.log(x) for x in base]
    if len(recent) < 2 or len(base) < 5:
        return {"day": day, "result": "not enough days"}
    m, spread = sm.median(lb), max(sm.mad(lb) or 0.0, 0.01)
    rr = sm.median([math.log(x) for x in recent])
    return {"day": day, "recent": recent, "base": base, "recent_median": math.exp(rr),
            "low_limit": math.exp(m - 3 * spread), "high_limit": math.exp(m + 3 * spread),
            "flag": 1 if rr > m + 3 * spread else (-1 if rr < m - 3 * spread else 0)}


out["regime_checks"] = [check(last_day), check(last_day - 1)]

# --- the book and the sell-time model, as item_analysis builds them
mine = analysis.my_characters(conn)
book, own = {}, {}
for price, qty, seller in conn.execute(
        "SELECT a.unit_price, a.quantity, s.seller FROM auctions a"
        " INDEXED BY ix_auctions_open_item LEFT JOIN addon_sellers s"
        " ON s.region = a.region AND s.house_id = a.house_id AND s.auction_id = a.auction_id"
        f" WHERE a.region=? AND a.house_id IN ({','.join('?' * len(houses))}) AND a.item_id=?"
        " AND COALESCE(a.suffix, '')='' AND a.ended_at IS NULL AND a.unit_price IS NOT NULL",
        (REG, *houses, ITEM)):
    book[price] = book.get(price, 0) + qty
    if analysis._is_mine(seller, mine):
        own[price] = own.get(price, 0) + qty
comp = {p: u - own.get(p, 0) for p, u in book.items() if u - own.get(p, 0) > 0}
lv = sorted(comp)
cum, acc = [], 0
for p in lv:
    acc += comp[p]
    cum.append((p, comp[p], acc))
out["book"] = {"units": acc, "levels": len(lv), "own_units": sum(own.values()),
               "first_levels": cum[:25],
               "units_below": {str(x): sum(u for p, u in comp.items() if p < x)
                               for x in (40, 57, 60, 92, 101, 145, 146)}}
now_hour = t_end // 3600
demand, posts = analysis.load_series(conn, REG, houses, now_hour, [(ITEM, "")])
covered = analysis.covered_hours(conn, REG, houses, (now_hour - (sm.ENGINE_DAYS + 1) * 24) * 3600)
series = sm.Series(analysis._scaled(demand.get((ITEM, ""), {}), k.get("miss_rate")),
                   posts.get((ITEM, ""), {}), covered, now_hour, min(covered) if covered else None)
model = sm.Model(series, sm.Book.of(comp), k["p50"])
recal = ownresults.recal_points(conn, REG, SCOPE)
offs = ownresults.offsets(conn, REG, SCOPE)
ownresults.apply_to(model, recal, offs, (ITEM, ""))
from auction_forever import survival  # noqa: E402
row = conn.execute("SELECT detail, computed_at FROM kpi_checks WHERE region=? AND scope=?"
                   " AND kind='holdout' AND part='choice'", (REG, SCOPE)).fetchone()
choice = json.loads(row[0]) if row else {}
out["holdout_choice"] = {"stored_at": row[1] if row else None, **choice}
haz = choice.get("hazard")
if haz and analysis.USE_ISOTONIC:
    model.survival = survival.Hazard([haz["coef"][n] for n in survival.NAMES], haz.get("cases", 0))
calib = analysis.calibration(conn, REG, SCOPE)
targets = analysis.targets_of(calib, analysis.USE_ISOTONIC and bool(recal))
d24 = model.demand_quantiles(24)
ws = model.windows(24)
daily_units = {}
for h, u in demand.get((ITEM, ""), {}).items():
    daily_units[h // 24] = daily_units.get(h // 24, 0) + u
out["demand"] = {"quantiles_24h": d24, "windows_24h": len(ws.weights) if ws else 0,
                 "n_eff_24h": model.n_eff(24), "engine_days": sm.ENGINE_DAYS,
                 "max_units": int(flipping.DEMAND_SHARE * (d24[1] or 0)),
                 "units_per_day_in_series": {d: round(u) for d, u in sorted(daily_units.items())},
                 "covered_hours": len(covered), "miss_rate": k.get("miss_rate"),
                 "target_24h": targets.get(24)}

# --- the sweep, as market_v2 calls it
pct = {"p25": k.get("p25"), "p50": k.get("p50"), "p75": k.get("p75"), "p90": k.get("p90")}
cut = sm.cut_of("horde")
from auction_forever import portfolio  # noqa: E402
flipping.AUTO_CAPITAL = portfolio.capital(conn, REG, SCOPE, cut) \
    if flipping.CAPITAL_AUTO and not flipping.CAPITAL else 0
out["capital"] = flipping.capital()
dep_hour = ownresults.deposit_per_hour(conn, REG)
deposits = analysis.my_deposits(conn, REG, houses)
fills = flipping.fill_rates(conn, REG, SCOPE, t_end) if flipping.FILL else {}
f = flipping.analyse(model, comp, pct, k, cut, targets.get(24, sm.TARGET), fair,
                     None, dep_hour.get(ITEM, (deposits.get((ITEM, "")) or 0.0) / 24),
                     fills.get((ITEM, ""), fills.get(None)))
out["sweep_reproduced"] = flipping.to_fields(f, fair, fair.z(buy))
# what the model says of the resale price at each candidate, with the lot removed
bought, left = {}, f.units or 0
for p in sorted(comp):
    if left <= 0 or (f.max_buy and p > f.max_buy):
        break
    take = min(comp[p], left)
    bought[p] = take
    left -= take
out["resale_curve"] = []
for price in (60, 80, 92, 101, 110, 125, 145, 160):
    hr = model.prob(price, f.units or 1, 24, exclude=bought)
    raw = model.prob(price, f.units or 1, 24, exclude=bought, raw=True)
    feats = survival.features(model.book.ahead(price, bought), f.units or 1, model.daily(),
                              price / model.p50)
    out["resale_curve"].append({"price": price, "ahead": model.book.ahead(price, bought),
                                "prob_24h_used": hr, "prob_24h_queue_windows": raw,
                                "hazard_features": feats})
out["model_daily_demand"] = model.daily()
print(json.dumps(out, default=str, indent=1))
