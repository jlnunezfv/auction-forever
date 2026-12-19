"""Point-in-time rebuild of one item's flip at a past scan, from the live
database (read-only, immutable=1), keeping only what was known at that scan.

Usage: python3 claude-pit.py <code dir> <data dir> <item id> <cut (unix)> <settings run_id>
       [settings db path]

Exact where the data allows it, approximated (and listed in "approx") where a
value was later rewritten in place (an auction's outcome and cancel signal, the
rollup of the cut's own day, the market-wide hazard model). Validated against
an exact run kept in a backup (see the report).
"""
import json
import math
import os
import sqlite3
import sys

CODE, DATA, ITEM, CUT, RUN = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4]), sys.argv[5]
SETTINGS_DB = sys.argv[6] if len(sys.argv) > 6 else None
HAZARD_DB = os.environ.get("HAZARD_DB")
sys.path.insert(0, CODE)
from auction_forever import analysis, flipping, kpis, ownresults, portfolio, survival, tuning  # noqa: E402
from auction_forever import sellmodel as sm  # noqa: E402

REG, SCOPE, HOUSE = "eu", "pve_horde", 114
out = {"item": ITEM, "cut": CUT, "approx": []}


def ro(path):
    return f"file:{path}?immutable=1"


conn = sqlite3.connect(ro(f"{DATA}/history.db"), uri=True)
conn.execute("ATTACH DATABASE ? AS stats", (ro(f"{DATA}/stats.db"),))
conn.execute("ATTACH DATABASE ? AS addon", (ro(f"{DATA}/addon.db"),))
conn.execute("PRAGMA temp_store=memory")
kpis._register(conn)

# settings of the run
sconn = sqlite3.connect(ro(SETTINGS_DB or f"{DATA}/stats.db"), uri=True)
row = sconn.execute("SELECT settings, app_version FROM kpi_snapshot_runs WHERE run_id=?"
                    " OR settings_hash=? ORDER BY started_at DESC LIMIT 1",
                    (RUN, RUN.split("-")[-1])).fetchone()
tuning.apply(json.loads(row[0]))
out["settings_from"] = {"run": RUN, "app_version": row[1]}

t_end = conn.execute("SELECT MAX(taken_at) FROM snapshots WHERE region=? AND house_id=?"
                     " AND taken_at <= ?", (REG, HOUSE, CUT)).fetchone()[0]
t_first = conn.execute("SELECT MIN(taken_at) FROM snapshots WHERE region=? AND house_id=?",
                       (REG, HOUSE)).fetchone()[0]
out["t_end"] = t_end
now_hour = t_end // 3600

# --- 1. sales of the 14-day window (kpis.house_market), from the auctions
t_start = t_end - kpis.WINDOW_DAYS * 86400
first_day = t_start // 86400 + 1
short_day = (t_end - kpis.SHORT_DAYS * 86400) // 86400 + 1
window_hours = (t_end - max(t_first, first_day * 86400)) / 3600
units_sql = kpis._units_sql().replace(
    "FROM auctions INDEXED BY ix_auctions_ended\nWHERE region = ? AND house_id = ? AND ended_at > ? AND ended_at <= ?",
    "FROM auctions INDEXED BY ix_auctions_item\nWHERE region = ? AND house_id = ? AND item_id = ? AND first_seen > ? AND ended_at > ? AND ended_at <= ?")
assert "item_id = ?" in units_sql
acc = kpis.Acc()
for bucket, recent, n, sales, gen, us, ex, ue, ca, st, value in conn.execute(
        f"SELECT kpi_bucket(unit_price), ended_at / 86400 >= ?, COUNT(*), SUM(genuine + unk_sold > 0),"
        " SUM(genuine), SUM(unk_sold), SUM(expired), SUM(unk_expired), SUM(cancelled),"
        f" SUM(stored_sold), SUM(unit_price * (genuine + unk_sold)) FROM ({units_sql})"
        " WHERE suffix = '' GROUP BY 1, 2",
        (short_day, REG, HOUSE, ITEM, first_day * 86400 - 3 * 86400, first_day * 86400, t_end)):
    acc.ended += n
    acc.with_sale += sales
    acc.genuine += gen
    acc.unk_sold += us
    acc.expired += ex
    acc.unk_expired += ue
    acc.cancelled += ca
    acc.stored_sold += st
    if gen + us > 0:
        price = int(round(value / (gen + us)))
        kpis._add(acc.prices, price, gen + us)
        if recent:
            kpis._add(acc.prices_short, price, gen + us)
out["approx"].append("outcome / cancel signal / p_sold of the auctions ended before the cut are"
                     " read as they are now (reclassified later in place)")

# --- 2. the book at the cut scan
book = {}
for price, qty in conn.execute(
        "SELECT unit_price, quantity FROM auctions INDEXED BY ix_auctions_item WHERE region=?"
        " AND house_id=? AND item_id=? AND COALESCE(suffix, '')='' AND unit_price IS NOT NULL"
        " AND first_seen <= ? AND last_seen >= ?", (REG, HOUSE, ITEM, t_end, t_end)):
    book[price] = book.get(price, 0) + qty
out["approx"].append("units of an auction partly bought later are read as its units left now")
acc.book = book
acc.listed_units = sum(book.values())
k = kpis.finalize(acc, window_hours, None, t_end)
k["miss_rate"] = 0.0
out["k"] = {c: k.get(c) for c in ("p25", "p50", "p75", "p90", "floor_price", "velocity_per_hour",
                                  "min_price_now", "buy_vwap", "buy_units", "listed_units",
                                  "sold_units", "ended_auctions", "auctions_with_sale",
                                  "cancelled_units", "window_hours")}

# --- 3. fair value (sales_hourly up to the cut hour)
since = t_end - flipping.FAIR_DAYS * 86400
rows = conn.execute("SELECT hour / 86400, SUM(sold_value), SUM(sold) FROM sales_hourly WHERE"
                    " region=? AND house_id=? AND item_id=? AND hour >= ? AND hour <= ? AND sold > 0"
                    " AND sold_value > 0 GROUP BY 1 ORDER BY 1",
                    (REG, HOUSE, ITEM, since, t_end)).fetchall()
skip = analysis.event_days(conn)
pts = [(d, v / u) for d, v, u in rows if u and not (flipping.EXCLUDE_EVENTS and d in skip)]
fair = flipping.fair_value(pts, 24.0, "sales")
out["fair"] = {"price": fair.price, "sigma": fair.sigma, "half_life_h": fair.half_life_h,
               "points": fair.points, "series": [(d, round(p, 1)) for d, p in pts]}

# --- 4. regime (daily lowest price; the cut's own day rebuilt from the scans up to the cut)
days = analysis.daily_prices(conn, REG, (HOUSE,), t_end // 86400 - 91, [(ITEM, "")]).get((ITEM, ""), {})
centre = {d: v[2] for d, v in days.items() if v[2] and d < t_end // 86400}
lows = [p for (p,) in conn.execute(
    "SELECT i.min_price FROM item_snapshots i JOIN snapshots s ON s.id = i.snapshot_id WHERE"
    " s.region=? AND s.house_id=? AND i.item_id=? AND s.taken_at >= ? AND s.taken_at <= ?"
    " AND i.min_price > 0", (REG, HOUSE, ITEM, (t_end // 86400) * 86400, t_end))]
if lows:
    centre[t_end // 86400] = math.exp(sum(math.log(p) for p in lows) / len(lows))
k["regime_change"] = sm.regime_change(centre, t_end // 86400)
out["regime"] = {"value": k["regime_change"],
                 "days": {d: round(centre[d], 1) for d in sorted(centre) if d > t_end // 86400 - 12}}

# --- 5. the model: hourly sales and posts up to the cut hour
demand, posts = analysis.load_series(conn, REG, (HOUSE,), now_hour, [(ITEM, "")])
dem = {h: u for h, u in demand.get((ITEM, ""), {}).items() if h <= now_hour}
pst = {h: v for h, v in posts.get((ITEM, ""), {}).items() if h <= now_hour}
covered = frozenset(h for h in analysis.covered_hours(
    conn, REG, (HOUSE,), (now_hour - (sm.ENGINE_DAYS + 1) * 24) * 3600) if h <= now_hour)
out["approx"].append("the hour of the cut holds the sales noticed by later scans of that hour")
series = sm.Series(dem, pst, covered, now_hour, min(covered) if covered else None)
model = sm.Model(series, sm.Book.of(book), k["p50"])
hz = sqlite3.connect(ro(HAZARD_DB or f"{DATA}/stats.db"), uri=True)
r = hz.execute("SELECT detail, computed_at FROM kpi_checks WHERE region=? AND scope=? AND"
               " kind='holdout' AND part='choice'", (REG, SCOPE)).fetchone()
choice = json.loads(r[0])
out["hazard_from"] = {"db": HAZARD_DB or "live stats.db", "stored_at": r[1]}
out["approx"].append("market-wide hazard model and calibration taken from " + out["hazard_from"]["db"])
if choice.get("hazard"):
    h = choice["hazard"]
    model.survival = survival.Hazard([h["coef"][n] for n in survival.NAMES], h.get("cases", 0))
recal = ownresults.recal_points(hz, REG, SCOPE)
offs = ownresults.offsets(hz, REG, SCOPE)
ownresults.apply_to(model, recal, offs, (ITEM, ""))
if choice.get("hazard") and analysis.USE_ISOTONIC:
    pass
else:
    model.survival = None
targets = analysis.targets_of(analysis.calibration(hz, REG, SCOPE),
                              analysis.USE_ISOTONIC and bool(recal))
out["target_24h"] = targets.get(24)
pct = {"p25": k["p25"], "p50": k["p50"], "p75": k["p75"], "p90": k["p90"]}
cut = sm.cut_of("horde")
k["price_24h_80"] = sm.sell_prices(model, 1, pct, sm.sell_floor(k), k["p90"], cut, targets[24],
                                   0.0, horizons=(24,))[24].price
flipping.AUTO_CAPITAL = portfolio.capital(conn, REG, SCOPE, cut) \
    if flipping.CAPITAL_AUTO and not flipping.CAPITAL else 0
out["approx"].append("capital: your gold and holdings read now")
fills = flipping.fill_rates(conn, REG, SCOPE, t_end) if flipping.FILL else {}
dep_hour = ownresults.deposit_per_hour(conn, REG)
f = flipping.analyse(model, book, pct, k, cut, targets.get(24, sm.TARGET), fair, None,
                     dep_hour.get(ITEM, 0.0), fills.get((ITEM, ""), fills.get(None)))
buy = k.get("buy_vwap") or k.get("min_price_now")
out["flip"] = flipping.to_fields(f, fair, fair.z(buy) if buy else None)
out["demand"] = {"q24": model.demand_quantiles(24), "daily": model.daily(), "n_eff": model.n_eff(24)}
out["price_24h_80"] = k["price_24h_80"]
print(json.dumps(out, default=str, indent=1))
