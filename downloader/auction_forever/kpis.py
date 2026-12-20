"""Per item selling statistics (KPIs): section 11 of Formulas & methodology (methodology.py).

A market is (region, scope, item_id, suffix). scope is a market key
(markets.py: every house of one server type and faction together, e.g.
'pve_horde') or 'all' (the whole region). suffix is '' for items without a
random suffix. The rollups below stay per house; houses are only added up
into their market when the statistics are derived.

Computed after every download that saved new data and stored in item_kpis.
The work is split so that it stays fast with weeks of real data:

* the cancellation checks (4.2: re-posted, or vanished while a listing 5 %
  cheaper stayed) are done once per auction, when it disappears
  (HistoryDB.record, column auctions.cancel_signal);
* here, SQL adds up the ended auctions of the window per house, item, suffix
  and price, and Python pools houses into factions and the region and
  derives the KPIs (percentiles, queue, price curve, grade...);
* exposure (unit-hours on sale) comes from the per scan listing summaries
  (item_snapshots / variant_snapshots) instead of every auction.
"""

from __future__ import annotations

import json
import logging
import math
import sqlite3
import time
from bisect import bisect_right
from dataclasses import dataclass, field

from . import filltable, gearprice
from . import markets as markets_mod
from . import sellmodel

log = logging.getLogger(__name__)

# 11.1 Parameters.
WINDOW_DAYS = 14
SHORT_DAYS = 3
LISTING_HOURS = 8
TARGET_STR = 0.50
K_QUEUE = 0.6
MAX_GAP_H = 2
PRIOR_K = 5          # Beta prior strength (units) for the price curve (6.2)
OUTLIER_FACTOR = 3   # order book: listings above 3 x P50 never compete (4.4)
TREND_ALERT = 0.15
UNDERCUT = 0.95
FLOOR_Q = 0.25       # min price (floor) = this percentile of genuine sale prices; 0 = none
BAIT_SHARE = 0.10    # "now vs usual" uses the cheapest units up to this share of a day of sales
BUCKETS = [0, .85, .90, .95, 1.00, 1.05, 1.10, 1.20, 1.35, 1.50, 2.00]

# Methodology v2 (section 12), houses only: name -> SQL type.
V2_TYPES = {
    "stack_size": "INTEGER",          # q: median posted stack, used for the prices below
    "engine": "TEXT",                 # ok / few windows (grade C) / no sales
    "sell_target": "REAL",            # 0.80, or 0.85 where the 80 % proved optimistic (12.3)
    **{f"{k}_{h}h{'_80' if k == 'price' else ''}": t for h in sellmodel.HORIZONS
       for k, t in (("price", "INTEGER"), ("prob", "REAL"), ("eta", "REAL"),
                    ("net", "REAL"))},
    **{f"demand_{h}h_{q}": "REAL" for h in sellmodel.HORIZONS for q in ("p10", "p50", "p90")},
    "inflow_below_p50_per_h": "REAL", "undercut_minutes": "REAL",
    "active_sellers": "INTEGER", "top3_share": "REAL", "hhi": "REAL",
    "wall_units": "INTEGER", "gap_next_pct": "REAL",
    "volatility_day": "REAL", "elasticity": "REAL",
    "trend_7d": "REAL", "trend_30d": "REAL", "trend_90d": "REAL", "regime_change": "INTEGER",
    "calib_hit_80": "REAL", "calib_cases": "INTEGER",
    "history_hours": "REAL", "unknown_share": "REAL", "matched_share": "REAL",
    "miss_rate": "REAL",              # 12.4: share of 'genuine' sales that were re-posts
    "shrink_weight": "REAL",          # 12.1: n / (n + K), 1 = the house's own data only
    # quick wins (2026-12): buying price of a few units, price intervals
    "buy_vwap": "INTEGER", "buy_units": "INTEGER",
    **{f"{k}_{h}h": "INTEGER" for h in sellmodel.HORIZONS for k in ("low", "high")},
    # 12.2c: lowest price the live order book allows; 1 = first in the queue
    # because no price above it reached the chance aimed at
    "market_low": "INTEGER",
    **{f"queue_top_{h}h": "INTEGER" for h in sellmodel.HORIZONS},
    # 12.9 most gold per hour with re-posts
    "evh_price": "INTEGER", "evh_listing": "INTEGER", "evh_prob": "REAL", "evh_rate": "REAL",
    # 12.10 own results
    "own_cases": "REAL", "own_sold": "REAL", "own_expected": "REAL", "own_offset": "REAL",
    # 12.11 smoothed demand (Gamma-Poisson by item class)
    "velocity_smoothed": "REAL",
    # 12.12 flipping
    "fair_value": "INTEGER", "fair_sigma": "REAL", "flip_z": "REAL", "half_life_h": "REAL",
    "flip_units": "INTEGER", "flip_max_buy": "INTEGER", "flip_cost": "INTEGER",
    "flip_resell": "INTEGER", "flip_prob": "REAL", "flip_profit": "INTEGER",
    "flip_roi": "REAL", "flip_exit_h": "REAL", "flip_cvar": "INTEGER", "flip_kelly": "REAL",
    "flip_score": "REAL", "flip_ok": "INTEGER", "flip_why": "TEXT",
    "undercut_2h": "REAL", "vendor_units": "INTEGER", "vendor_profit": "INTEGER",
    # 13 duration and timing (selltiming.py): listing time per price, sell now
    # or wait (now / later / days / queue / stuck), your unsold auctions
    **{f"listing_{h}h": "INTEGER" for h in sellmodel.HORIZONS},
    "sell_when": "TEXT", "sell_wait_h": "REAL", "sell_at": "INTEGER", "sell_gain": "REAL",
    "sell_price_then": "INTEGER", "sell_reason": "TEXT",
    "my_sold": "INTEGER", "my_expired": "INTEGER", "my_cancelled": "INTEGER",
    "my_unsold_streak": "INTEGER",
    # 2026-12 review: own auctions out of the book (P1), why a price (P2), the one
    # recommended price and its chances (P3 / P5), reserve price (P4), flip fill (F1)
    "my_listed_units": "INTEGER", "followed_up": "INTEGER",
    **{f"low_chance_{h}h": "INTEGER" for h in sellmodel.HORIZONS},
    "reserve_price": "INTEGER", "sell_floor": "INTEGER",
    "rec_price": "INTEGER", "rec_listing": "INTEGER", "rec_why": "TEXT",
    # quant review 6 / 9: the A/B arm and the price / listing / wait plan
    "ab_arm": "TEXT", "dp_price": "INTEGER", "dp_listing": "INTEGER", "dp_wait_h": "INTEGER",
    "dp_value": "REAL",
    **{f"rec_prob_{h}h": "REAL" for h in sellmodel.HORIZONS},
    # PR 4: what rec_prob_* are: "model" (queue model at rec_price, not checked
    # against sales), "market" / "market+own" (materials: measured at rec_price's
    # place in the queue on market sales, + adjusted to your own results) or
    # "variant..." (gear: the item + suffix's historical sell rate, not
    # conditioned on a price; gearprice.COLUMNS gear_chance_src)
    "rec_prob_src": "TEXT",
    "flip_fill": "REAL",
    # 2026-12-19 recent support of the resale price (flipsupport.py): supported / low_volume /
    # stale / low_activity, inferred units bought at the resale price or above, inferred
    # units bought and their median price in the window
    "flip_support": "TEXT", "flip_support_units": "REAL", "flip_recent_units": "REAL",
    "flip_recent_median": "INTEGER",
    # report 45 decision 12 (PR A2a): the newest scan that check read (unix time), the
    # age of the evidence Price Broker uses to validate a flip's original resale target
    "flip_support_at": "INTEGER",
    # 2026-12-12 pricing phase 1: gear by item + suffix (gearprice.py, section 21)
    **gearprice.COLUMNS,
    # 2026-12-12 pricing phase 3: measured chances (filltable.py, section 23)
    **filltable.COLUMNS,
    # 2026-12-12 pricing phase 4: A/B test of the new rules (rulesab.py, section 24)
    "rules_arm": "TEXT",
}
V2_COLUMNS = tuple(V2_TYPES)
# quant review 2 / 5: columns added to kpi_calib_cases (history._migrate)
CALIB_CASE_TYPES = {"at": "INTEGER", "item_id": "INTEGER", "case_no": "INTEGER",
                    "ahead": "REAL", "qty": "REAL", "daily": "REAL", "r": "REAL"}

# Columns of item_kpis after (region, scope, item_id, suffix), in order.
KPI_COLUMNS = (
    "computed_at", "window_hours",
    # core (11.2)
    "max_price", "floor_price", "sell_prob_8h", "sell_prob_24h", "grade",
    "velocity_per_hour", "days_of_supply", "units_below_max", "min_price_now",
    "price_vs_normal",
    # analysis (11.3)
    "p25", "p50", "p75", "p90", "cancel_share", "trend_3d_vs_14d", "trend_alert",
    "best_hours_utc", "median_hours_to_sell",
    # supporting
    "ended_auctions", "auctions_with_sale", "sold_units", "expired_units", "cancelled_units",
    "str_low", "str_high", "listed_units", "normal_min_price", "curve_max", "queue_max",
    # report 45 F9 (PR A0): the newest auction scan this run read for the market
    # (Market.t_end of its houses), written by the run itself; never a scan of
    # the database taken later. NULL = unknown (rows of a run before PR A0).
    "snapshot_at",
) + V2_COLUMNS

# Exported to the addon, with their short Lua names (11.4).
CORE_EXPORT = (("max", "max_price"), ("floor", "floor_price"), ("p8", "sell_prob_8h"),
               ("p24", "sell_prob_24h"), ("grade", "grade"), ("vel", "velocity_per_hour"),
               ("dos", "days_of_supply"), ("below", "units_below_max"),
               ("min", "min_price_now"), ("vsn", "price_vs_normal"))


def market_of_house(conn: sqlite3.Connection, region: str, house_id: int) -> str:
    """The market key (markets.py) of a house: its item_kpis scope."""
    row = conn.execute(f"SELECT {markets_mod.MARKET_SQL} FROM houses h WHERE h.region = ?"
                       " AND h.house_id = ?", (region, house_id)).fetchone()
    return row[0] if row else markets_mod.key(None, None)


# ---------------------------------------------------------------- helpers
def weighted_percentiles(prices: dict, qs: list[float]) -> list[int | None]:
    """Quantity-weighted percentiles of {price: units}: the first price whose
    cumulative share reaches q, as in the SQL of section 9.4."""
    items = sorted((p, u) for p, u in prices.items() if u > 0)
    total = sum(u for _, u in items)
    if total <= 0:
        return [None] * len(qs)
    out: list[int | None] = [None] * len(qs)
    cum, i = 0.0, 0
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
    return 2 * z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom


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


def _add(d: dict, k, v) -> None:
    d[k] = d.get(k, 0) + v


# ---------------------------------------------------------------- per market sums
@dataclass
class Acc:
    """Sums for one market; houses are added together for factions/region."""
    ended: int = 0
    with_sale: int = 0
    genuine: float = 0.0      # genuine units sold, without the unknown part
    unk_sold: float = 0.0     # unknown units allocated to sold
    expired: float = 0.0
    unk_expired: float = 0.0
    cancelled: int = 0
    stored_sold: int = 0      # units stored as 'sold' before cleaning
    exposure: float = 0.0     # unit-hours on sale
    prices: dict = field(default_factory=dict)        # price -> genuine units (incl. unknown)
    prices_short: dict = field(default_factory=dict)  # same, last SHORT_DAYS
    expired_at: dict = field(default_factory=dict)    # price -> expired units (incl. unknown)
    hours: dict = field(default_factory=dict)         # UTC hour -> genuine units
    to_sell: dict = field(default_factory=dict)       # seconds -> genuine auctions
    book: dict = field(default_factory=dict)          # price -> units listed now
    listed_units: int = 0

    def merge(self, o: "Acc") -> None:
        for name in ("ended", "with_sale", "genuine", "unk_sold", "expired", "unk_expired",
                     "cancelled", "stored_sold", "exposure", "listed_units"):
            setattr(self, name, getattr(self, name) + getattr(o, name))
        for name in ("prices", "prices_short", "expired_at", "hours", "to_sell", "book"):
            mine = getattr(self, name)
            for k, v in getattr(o, name).items():
                _add(mine, k, v)


@dataclass
class Market:
    window_hours: float = 0.0
    items: dict = field(default_factory=dict)       # (item_id, suffix) -> Acc
    normal: dict = field(default_factory=dict)      # (item_id, suffix) -> usual lowest price
    history_hours: float = 0.0                      # hours since the first scan of the house
    t_end: int = 0                                  # time of the latest scan of the house

    def acc(self, key) -> Acc:
        a = self.items.get(key)
        if a is None:
            self.items[key] = a = Acc()
        return a

    def merge(self, o: "Market") -> None:
        self.window_hours = max(self.window_hours, o.window_hours)
        self.history_hours = max(self.history_hours, o.history_hours)
        self.t_end = max(self.t_end, o.t_end)
        for key, acc in o.items.items():
            self.acc(key).merge(acc)

    def adopt(self, o: "Market") -> None:
        """merge() into an empty market without a copy: the sums of `o`
        themselves (the same values; neither market may change them later)."""
        self.window_hours = max(self.window_hours, o.window_hours)
        self.history_hours = max(self.history_hours, o.history_hours)
        self.t_end = max(self.t_end, o.t_end)
        self.items = o.items


# Unknown outcomes (4.3): share allocated to sold, by the time left bucket.
_LO = "(CASE time_left WHEN 'SHORT' THEN 0 WHEN 'MEDIUM' THEN 0.5 WHEN 'LONG' THEN 2 ELSE 12 END)"
_HI = "(CASE time_left WHEN 'SHORT' THEN 0.5 WHEN 'MEDIUM' THEN 2 WHEN 'LONG' THEN 12 ELSE 48 END)"
_W = f"MAX(0.0, MIN(1.0, ({_HI} - (ended_at - last_seen) / 3600.0) / ({_HI} - {_LO})))"
_CANCELLED = "(outcome = 'sold' AND cancel_signal IN ('relist', 'undercut'))"

# 9.1 cleaning, per auction, as columns (ended auctions with lo < ended_at <= hi).
_UNITS = f"""
SELECT item_id, COALESCE(suffix, '') AS suffix, unit_price, first_seen, ended_at, outcome,
       cancel_signal,
       CASE WHEN {_CANCELLED} THEN sold_quantity - quantity ELSE sold_quantity END AS genuine,
       CASE WHEN {_CANCELLED} THEN quantity ELSE 0 END AS cancelled,
       CASE WHEN outcome = 'expired' THEN quantity ELSE 0 END AS expired,
       CASE WHEN outcome = 'unknown' THEN quantity * {{w}} ELSE 0 END AS unk_sold,
       CASE WHEN outcome = 'unknown' THEN quantity * (1 - {{w}}) ELSE 0 END AS unk_expired,
       CASE WHEN outcome = 'sold' THEN sold_quantity ELSE 0 END AS stored_sold
FROM auctions INDEXED BY ix_auctions_ended
WHERE region = ? AND house_id = ? AND ended_at > ? AND ended_at <= ?
  AND unit_price IS NOT NULL AND ended_at - last_seen <= {MAX_GAP_H * 3600}
"""


def _units_sql() -> str:
    """_UNITS with the weight of an unknown auction: its chance of a sale from
    the exact expiry clock (saleclock.py, quant review 1) when known and the
    setting is on, else the uniform weight _W."""
    from . import saleclock
    w = f"COALESCE(p_sold, {_W})" if saleclock.EXACT_CLOCK else _W
    return _UNITS.replace("{w}", w)

# ---------------------------------------------------------------- daily summaries
# Reading every auction of 14 days at every download would get slow (a busy
# house ends hundreds of thousands of auctions a day), so ended auctions and
# scans are added to small per day summaries once, incrementally, and the
# KPIs are computed from those. Prices are grouped in 1 % steps; each step
# keeps the exact average price of its sales.
PRICE_STEP = math.log(1.01)


def price_bucket(price: int) -> int:
    return int(round(math.log(max(price, 1)) / PRICE_STEP))


def bucket_price(bucket: int) -> float:
    return math.exp(bucket * PRICE_STEP)


ROLLUP_SCHEMA = """
CREATE TABLE IF NOT EXISTS kpi_rollup_state (
    region TEXT NOT NULL, house_id INTEGER NOT NULL,
    ended_to INTEGER NOT NULL DEFAULT 0,   -- ended auctions added up to this time
    scans_to INTEGER NOT NULL DEFAULT 0,   -- scans added up to this time
    posted_to INTEGER NOT NULL DEFAULT 0,
    prices_to INTEGER NOT NULL DEFAULT 0,
    stacks_to INTEGER NOT NULL DEFAULT 0,  -- new auctions' stack sizes added up to this time
    changed_at INTEGER NOT NULL DEFAULT 0, -- when anything was last added (house cache)
    PRIMARY KEY (region, house_id)
);
-- Ended auctions per day and price step (cleaned as in Formulas & methodology (methodology.py) 9.1).
CREATE TABLE IF NOT EXISTS kpi_daily (
    region TEXT NOT NULL, house_id INTEGER NOT NULL, item_id INTEGER NOT NULL,
    suffix TEXT NOT NULL, day INTEGER NOT NULL, bucket INTEGER NOT NULL,
    ended INTEGER NOT NULL, with_sale INTEGER NOT NULL,
    genuine REAL NOT NULL, unk_sold REAL NOT NULL, expired REAL NOT NULL,
    unk_expired REAL NOT NULL, cancelled INTEGER NOT NULL, stored_sold INTEGER NOT NULL,
    sold_value REAL NOT NULL,  -- unit price x genuine units, for the average price
    PRIMARY KEY (region, house_id, item_id, suffix, day, bucket)
) WITHOUT ROWID;
-- Genuine units sold per day and hour of the day (UTC), for the best hours.
CREATE TABLE IF NOT EXISTS kpi_hours (
    region TEXT NOT NULL, house_id INTEGER NOT NULL, item_id INTEGER NOT NULL,
    suffix TEXT NOT NULL, day INTEGER NOT NULL, hour INTEGER NOT NULL, units REAL NOT NULL,
    PRIMARY KEY (region, house_id, item_id, suffix, day, hour)
) WITHOUT ROWID;
-- Genuine sales per day by time to sell (tenths of an hour).
CREATE TABLE IF NOT EXISTS kpi_to_sell (
    region TEXT NOT NULL, house_id INTEGER NOT NULL, item_id INTEGER NOT NULL,
    suffix TEXT NOT NULL, day INTEGER NOT NULL, tenths INTEGER NOT NULL, n INTEGER NOT NULL,
    PRIMARY KEY (region, house_id, item_id, suffix, day, tenths)
) WITHOUT ROWID;
-- Listings per day: unit-hours on sale (exposure) and the lowest prices.
CREATE TABLE IF NOT EXISTS kpi_listed (
    region TEXT NOT NULL, house_id INTEGER NOT NULL, item_id INTEGER NOT NULL,
    suffix TEXT NOT NULL, day INTEGER NOT NULL,
    unit_hours REAL NOT NULL, min_sum REAL NOT NULL, min_n INTEGER NOT NULL,
    PRIMARY KEY (region, house_id, item_id, suffix, day)
) WITHOUT ROWID;
-- New units posted per hour by relative price (12.2): rb = floor(ln(unit
-- price / P50 of the item at the time) / ln 1.02); posts above 2 x P50 left out.
CREATE TABLE IF NOT EXISTS kpi_posted (
    region TEXT NOT NULL, house_id INTEGER NOT NULL, item_id INTEGER NOT NULL,
    suffix TEXT NOT NULL, hour INTEGER NOT NULL, rb INTEGER NOT NULL, units REAL NOT NULL,
    PRIMARY KEY (region, house_id, item_id, suffix, hour, rb)
) WITHOUT ROWID;
-- New auctions per day of their first scan by stack size (posted stacks: the
-- median stack of the last STACK_DAYS days, read without the auctions table).
CREATE TABLE IF NOT EXISTS kpi_stacks (
    region TEXT NOT NULL, house_id INTEGER NOT NULL, item_id INTEGER NOT NULL,
    suffix TEXT NOT NULL, day INTEGER NOT NULL, quantity INTEGER NOT NULL, n INTEGER NOT NULL,
    PRIMARY KEY (region, house_id, item_id, suffix, day, quantity)
) WITHOUT ROWID;
-- Lowest price listed per day (over the scans of the day), for trends (12.6, 12.8).
CREATE TABLE IF NOT EXISTS kpi_price_daily (
    region TEXT NOT NULL, house_id INTEGER NOT NULL, item_id INTEGER NOT NULL,
    suffix TEXT NOT NULL, day INTEGER NOT NULL,
    lo INTEGER NOT NULL, hi INTEGER NOT NULL, sum_log REAL NOT NULL, n INTEGER NOT NULL,
    PRIMARY KEY (region, house_id, item_id, suffix, day)
) WITHOUT ROWID;
-- 12.3: how often the 80 % prices really sold in time, per market and horizon.
CREATE TABLE IF NOT EXISTS kpi_calibration (
    region TEXT NOT NULL, scope TEXT NOT NULL, horizon INTEGER NOT NULL,
    computed_at INTEGER NOT NULL,
    cases INTEGER NOT NULL,        -- auctions replayed
    cases_80 INTEGER NOT NULL,     -- of them, predicted between 70 % and 90 %
    hit_80 REAL,                   -- share of those that sold in time
    brier REAL,                    -- mean of (P - outcome)^2 over every case
    PRIMARY KEY (region, scope, horizon)
);
-- 12.3: the auctions replayed by the last check: the raw chance the model gave
-- when each was posted and whether it sold in time (p, y), per horizon.
CREATE TABLE IF NOT EXISTS kpi_calib_cases (
    region TEXT NOT NULL, scope TEXT NOT NULL, horizon INTEGER NOT NULL,
    p REAL NOT NULL, y REAL NOT NULL,
    -- quant review 2 / 5: when it was posted (time holdout), the item, the
    -- case (rows of one auction), and what the hazard model reads
    at INTEGER, item_id INTEGER, case_no INTEGER, ahead REAL, qty REAL, daily REAL, r REAL
);
CREATE INDEX IF NOT EXISTS ix_kpi_calib_cases ON kpi_calib_cases (region, scope, horizon);
-- 12.3 / 12.10: isotonic map of the chances per market and horizon (JSON list
-- of [raw, real] points), fitted on the replayed auctions and your own results.
CREATE TABLE IF NOT EXISTS kpi_recal (
    region TEXT NOT NULL, scope TEXT NOT NULL, horizon INTEGER NOT NULL,
    computed_at INTEGER NOT NULL, points TEXT NOT NULL,
    api_cases INTEGER NOT NULL, own_cases INTEGER NOT NULL,
    PRIMARY KEY (region, scope, horizon)
);
-- 12.10: log-odds correction from your own results: item_id -1 = the whole
-- market, else one item (added to the market's).
CREATE TABLE IF NOT EXISTS kpi_own_offsets (
    region TEXT NOT NULL, scope TEXT NOT NULL, item_id INTEGER NOT NULL,
    suffix TEXT NOT NULL, delta REAL NOT NULL, cases REAL NOT NULL,
    sold REAL NOT NULL, expected REAL NOT NULL, computed_at INTEGER NOT NULL,
    PRIMARY KEY (region, scope, item_id, suffix)
);
-- 2026-12 review: checks of the method against what really happened, per
-- market. check = promised (T1: chance given vs sold, part = horizon or
-- week), sale_check (D1: what the app guessed vs your mailbox), hidden_flow
-- (D4: auctions bought or taken back between two downloads), backtest (T5).
CREATE TABLE IF NOT EXISTS kpi_checks (
    region TEXT NOT NULL, scope TEXT NOT NULL, kind TEXT NOT NULL, part TEXT NOT NULL,
    cases REAL, value REAL, value2 REAL, detail TEXT, computed_at INTEGER NOT NULL,
    PRIMARY KEY (region, scope, kind, part)
);
-- 12.8: patches, content phases... shown on the price chart (weekly resets are automatic).
CREATE TABLE IF NOT EXISTS events (
    day TEXT NOT NULL,             -- YYYY-MM-DD
    label TEXT NOT NULL,
    PRIMARY KEY (day, label)
);
"""
ROLLUP_TABLES = ("kpi_rollup_state", "kpi_daily", "kpi_hours", "kpi_to_sell", "kpi_listed",
                 "kpi_posted", "kpi_stacks", "kpi_price_daily", "kpi_calibration")
ENGINE_DAYS = 28        # hourly demand and posts kept for the sell-time model (12.2)
TREND_DAYS = 92         # daily lowest prices kept for the 90-day trend
STACK_DAYS = 14         # posted stacks: the median stack of the auctions first seen this long ago


def migrate_rollups(conn: sqlite3.Connection) -> None:
    columns = {r[1] for r in conn.execute("PRAGMA table_info(kpi_rollup_state)")}
    for name in ("posted_to", "prices_to", "stacks_to"):
        if name not in columns:
            conn.execute(f"ALTER TABLE kpi_rollup_state ADD COLUMN {name} INTEGER NOT NULL"
                         " DEFAULT 0")


def reset_rollups(conn: sqlite3.Connection, scans_too: bool = False) -> None:
    """Forget the ended-auction summaries (after results were re-checked)."""
    from .history import stats_tx

    with stats_tx(conn):
        for table in ("kpi_daily", "kpi_hours", "kpi_to_sell"):
            conn.execute(f"DELETE FROM {table}")
        if scans_too:
            for table in ("kpi_listed", "kpi_posted", "kpi_stacks", "kpi_price_daily",
                          "kpi_rollup_state"):
                conn.execute(f"DELETE FROM {table}")
        else:
            conn.execute("UPDATE kpi_rollup_state SET ended_to = 0, changed_at = ?",
                         (time.time_ns(),))


def update_rollups(conn: sqlite3.Connection, region: str, house_id: int) -> None:
    """Add the auctions ended and the scans saved since the last time.

    One write transaction from the first read to the last write: a download
    saving meanwhile cannot slip auctions between "what was added up to
    when" and the sums (they would be counted twice or never). With the
    database split it reads one snapshot of history.db and locks only
    stats.db (history.stats_tx), so a download can save meanwhile."""
    from .history import stats_tx

    with stats_tx(conn):
        _update_rollups(conn, region, house_id)


def _register(conn: sqlite3.Connection) -> None:
    conn.create_function("kpi_bucket", 1, price_bucket, deterministic=True)
    conn.create_function("kpi_rb", 2, sellmodel.r_bucket, deterministic=True)
    conn.create_function("kpi_ln", 1, lambda v: math.log(v) if v and v > 0 else 0.0,
                         deterministic=True)


def _add_ended(conn: sqlite3.Connection, region: str, house_id: int, lo: int, hi: int,
               first_scan: int) -> None:
    """Add the auctions of a house that ended in lo < ended_at <= hi to the
    daily sums (kpi_daily, kpi_hours, kpi_to_sell)."""
    args = (region, house_id, lo, hi)
    key = "region, house_id, item_id, suffix, day"
    sums = ("ended", "with_sale", "genuine", "unk_sold", "expired", "unk_expired",
            "cancelled", "stored_sold", "sold_value")
    conn.execute(
        f"INSERT INTO kpi_daily SELECT ?, ?, item_id, suffix, ended_at / 86400,"
        f" kpi_bucket(unit_price), COUNT(*), SUM(genuine + unk_sold > 0),"
        f" SUM(genuine), SUM(unk_sold), SUM(expired), SUM(unk_expired), SUM(cancelled),"
        f" SUM(stored_sold), SUM(unit_price * (genuine + unk_sold)) FROM ({_units_sql()})"
        f" WHERE true GROUP BY 3, 4, 5, 6 ON CONFLICT ({key}, bucket) DO UPDATE SET "
        + ", ".join(f"{c} = {c} + excluded.{c}" for c in sums),
        (region, house_id, *args))
    conn.execute(
        f"INSERT INTO kpi_hours SELECT ?, ?, item_id, suffix, ended_at / 86400,"
        f" CAST(ended_at / 3600 AS INTEGER) % 24, SUM(genuine + unk_sold)"
        f" FROM ({_units_sql()}) WHERE genuine + unk_sold > 0 GROUP BY 3, 4, 5, 6"
        f" ON CONFLICT ({key}, hour) DO UPDATE SET units = units + excluded.units",
        (region, house_id, *args))
    conn.execute(
        f"INSERT INTO kpi_to_sell SELECT ?, ?, item_id, suffix, ended_at / 86400,"
        f" CAST(ROUND((ended_at - first_seen) / 360.0) AS INTEGER), COUNT(*)"
        f" FROM ({_units_sql()}) WHERE outcome = 'sold' AND COALESCE(cancel_signal, '') = ''"
        f" AND first_seen > ? GROUP BY 3, 4, 5, 6"
        f" ON CONFLICT ({key}, tenths) DO UPDATE SET n = n + excluded.n",
        (region, house_id, *args, first_scan or 0))


def _first_scan(conn: sqlite3.Connection, region: str, house_id: int) -> int:
    return conn.execute("SELECT MIN(taken_at) FROM snapshots WHERE region=? AND house_id=?",
                        (region, house_id)).fetchone()[0] or 0


def redo_rollup_days(conn: sqlite3.Connection, days: dict) -> int:
    """Add up again only the days whose ended auctions changed: days maps
    (region, house_id) to the days (unix time // 86400) of the auctions whose
    sale chance changed (intrahour.refine). The same sums as reset_rollups
    followed by a full update, without reading every ended auction of the
    window again (that took minutes after every in-game scan). Days beyond
    what was already added (ended_to) are left to update_rollups. Returns
    the days added up again."""
    from .history import stats_tx

    redone = 0
    for (region, house_id), wanted in sorted(days.items()):
        if not wanted:
            continue
        with stats_tx(conn):
            _register(conn)
            row = conn.execute("SELECT ended_to FROM kpi_rollup_state WHERE region=?"
                               " AND house_id=?", (region, house_id)).fetchone()
            ended_to = row[0] if row else 0
            if not ended_to:
                continue  # nothing added yet: update_rollups adds everything
            first_scan = _first_scan(conn, region, house_id)
            for day in sorted(d for d in wanted if d <= ended_to // 86400):
                for table in ("kpi_daily", "kpi_hours", "kpi_to_sell"):
                    conn.execute(f"DELETE FROM {table} WHERE region=? AND house_id=?"
                                 " AND day=?", (region, house_id, day))
                _add_ended(conn, region, house_id, day * 86400 - 1,
                           min(day * 86400 + 86399, ended_to), first_scan)
                redone += 1
            conn.execute("UPDATE kpi_rollup_state SET changed_at = ? WHERE region=?"
                         " AND house_id=?", (time.time_ns(), region, house_id))
    return redone


def _update_rollups(conn: sqlite3.Connection, region: str, house_id: int) -> None:
    _register(conn)
    row = conn.execute("SELECT ended_to, scans_to, posted_to, prices_to, stacks_to, changed_at"
                       " FROM kpi_rollup_state WHERE region=? AND house_id=?",
                       (region, house_id)).fetchone()
    ended_to, scans_to, posted_to, prices_to, stacks_to, changed_at = \
        row if row else (0, 0, 0, 0, 0, 0)
    before = (ended_to, scans_to, posted_to, prices_to, stacks_to)
    new_ended = conn.execute("SELECT MAX(ended_at) FROM auctions WHERE region=? AND house_id=?"
                             " AND ended_at > ?", (region, house_id, ended_to)).fetchone()[0]
    key = "region, house_id, item_id, suffix, day"
    if new_ended is not None:
        _add_ended(conn, region, house_id, ended_to, new_ended,
                   _first_scan(conn, region, house_id))
        ended_to = new_ended
    # Scans: each one counts until the next scan of the house (gaps over
    # MAX_GAP_H count nothing), so a scan is added once the next one exists.
    scans = conn.execute("SELECT id, taken_at FROM snapshots WHERE region=? AND house_id=?"
                         " AND taken_at >= ? ORDER BY taken_at",
                         (region, house_id, scans_to)).fetchall()
    pairs = [(sid, t, nxt - t) for (sid, t), (_n, nxt) in zip(scans, scans[1:])
             if t > scans_to or scans_to == 0]
    if pairs:
        conn.execute("DROP TABLE IF EXISTS temp.kpi_new_scans")
        conn.execute("CREATE TEMP TABLE kpi_new_scans (id INTEGER PRIMARY KEY,"
                     " day INTEGER, dur REAL)")
        conn.executemany("INSERT INTO temp.kpi_new_scans VALUES (?, ?, ?)",
                         [(sid, t // 86400, d / 3600 if d <= MAX_GAP_H * 3600 else 0.0)
                          for sid, t, d in pairs])
        upsert = (f" ON CONFLICT ({key}) DO UPDATE SET unit_hours = unit_hours +"
                  " excluded.unit_hours, min_sum = min_sum + excluded.min_sum,"
                  " min_n = min_n + excluded.min_n")
        conn.execute(
            "INSERT INTO kpi_listed SELECT ?, ?, v.item_id, v.suffix, s.day,"
            " SUM(v.quantity * s.dur), 0, 0 FROM variant_snapshots v"
            " JOIN temp.kpi_new_scans s ON s.id = v.snapshot_id WHERE v.suffix != ''"
            " GROUP BY 3, 4, 5" + upsert, (region, house_id))
        conn.execute(
            "INSERT INTO kpi_listed SELECT ?, ?, i.item_id, '', s.day,"
            " SUM((i.quantity - COALESCE(v.q, 0)) * s.dur),"
            " SUM(COALESCE(i.min_price, 0)), SUM(i.min_price IS NOT NULL)"
            " FROM item_snapshots i JOIN temp.kpi_new_scans s ON s.id = i.snapshot_id"
            " LEFT JOIN (SELECT snapshot_id, item_id, SUM(quantity) AS q"
            "  FROM variant_snapshots WHERE suffix != '' AND snapshot_id IN"
            "  (SELECT id FROM temp.kpi_new_scans) GROUP BY 1, 2) v"
            "  ON v.snapshot_id = i.snapshot_id AND v.item_id = i.item_id"
            " WHERE true GROUP BY 3, 5" + upsert, (region, house_id))
        conn.execute("DROP TABLE temp.kpi_new_scans")
        scans_to = pairs[-1][1]
    posted_to = _rollup_posted(conn, region, house_id, posted_to)
    prices_to = _rollup_prices(conn, region, house_id, prices_to)
    stacks_to = _rollup_stacks(conn, region, house_id, stacks_to)
    if (ended_to, scans_to, posted_to, prices_to, stacks_to) != before or row is None:
        changed_at = time.time_ns()  # what house_market reads changed: no cached copy
    conn.execute("INSERT OR REPLACE INTO kpi_rollup_state (region, house_id, ended_to,"
                 " scans_to, posted_to, prices_to, stacks_to, changed_at)"
                 " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                 (region, house_id, ended_to, scans_to, posted_to, prices_to, stacks_to,
                  changed_at))


def _rollup_posted(conn: sqlite3.Connection, region: str, house_id: int, posted_to: int) -> int:
    """New auctions since posted_to, per hour and price relative to the P50
    the item had then (the last statistics computed). Items without a P50 yet
    are not counted; auctions of the first scan of a house were not new."""
    span = conn.execute("SELECT MIN(taken_at), MAX(taken_at) FROM snapshots WHERE region=?"
                        " AND house_id=?", (region, house_id)).fetchone()
    if not span or span[1] is None:
        return posted_to
    first_scan, last_scan = span
    conn.execute("DROP TABLE IF EXISTS temp.kpi_refs")
    conn.execute("CREATE TEMP TABLE kpi_refs (item_id INTEGER, suffix TEXT, p50 INTEGER,"
                 " PRIMARY KEY (item_id, suffix))")
    conn.execute("INSERT INTO temp.kpi_refs SELECT item_id, suffix, p50 FROM item_kpis"
                 " WHERE region=? AND scope=? AND p50 > 0",
                 (region, market_of_house(conn, region, house_id)))
    if not conn.execute("SELECT 1 FROM temp.kpi_refs LIMIT 1").fetchone():
        conn.execute("DROP TABLE temp.kpi_refs")
        return posted_to  # no statistics yet: wait for them, nothing is lost
    since = max(posted_to, first_scan, last_scan - (ENGINE_DAYS + 1) * 86400)
    conn.execute(
        f"INSERT INTO kpi_posted SELECT ?, ?, a.item_id, r.suffix, a.first_seen / 3600,"
        f" kpi_rb(a.unit_price, r.p50), SUM(a.start_quantity)"
        f" FROM ({_new_since('item_id, suffix, first_seen, unit_price, start_quantity')}) a"
        f" JOIN temp.kpi_refs r ON r.item_id = a.item_id AND r.suffix = COALESCE(a.suffix, '')"
        f" WHERE a.unit_price IS NOT NULL AND a.unit_price < r.p50 * {sellmodel.R_MAX}"
        f" GROUP BY 3, 4, 5, 6 ON CONFLICT (region, house_id, item_id, suffix, hour, rb)"
        f" DO UPDATE SET units = units + excluded.units",
        (region, house_id, region, house_id, since, region, house_id, since, since))
    conn.execute("DROP TABLE temp.kpi_refs")
    return last_scan


def _new_since(columns: str) -> str:
    """The auctions of one house first seen after a time, read on
    ix_auctions_ended: still listed, or ended after that time (an auction
    ends after it is first seen). Parameters: region, house_id, since, twice."""
    part = (f"SELECT {columns} FROM auctions INDEXED BY ix_auctions_ended"
            " WHERE region=? AND house_id=? AND ended_at {} AND first_seen > ?")
    return (part.replace("{}", "IS NULL") + " UNION ALL "
            + part.replace("{}", "> ?"))


def _rollup_stacks(conn: sqlite3.Connection, region: str, house_id: int, stacks_to: int) -> int:
    """The auctions first seen since stacks_to, counted per day and stack size
    into kpi_stacks. Each auction is counted once (its first scan never
    changes); the first time it reads the last STACK_DAYS + 1 days."""
    last = conn.execute("SELECT MAX(taken_at) FROM snapshots WHERE region=? AND house_id=?",
                        (region, house_id)).fetchone()[0]
    if last is None or last <= stacks_to:
        return stacks_to
    since = max(stacks_to, last - (STACK_DAYS + 1) * 86400)
    # Only the new ones, found on the index of the end times.
    conn.execute(
        "INSERT INTO kpi_stacks SELECT ?, ?, item_id, COALESCE(suffix, ''), first_seen / 86400,"
        f" start_quantity, COUNT(*) FROM ({_new_since('item_id, suffix, first_seen, start_quantity')})"
        " WHERE 1 GROUP BY 3, 4, 5, 6 ON CONFLICT (region, house_id, item_id, suffix, day, quantity)"
        " DO UPDATE SET n = n + excluded.n",
        (region, house_id, region, house_id, since, region, house_id, since, since))
    return last


def _rollup_prices(conn: sqlite3.Connection, region: str, house_id: int, prices_to: int) -> int:
    """Lowest price of every scan since prices_to into kpi_price_daily."""
    last = conn.execute("SELECT MAX(taken_at) FROM snapshots WHERE region=? AND house_id=?",
                        (region, house_id)).fetchone()[0]
    if last is None or last <= prices_to:
        return prices_to
    since = max(prices_to, last - TREND_DAYS * 86400)
    upsert = (" ON CONFLICT (region, house_id, item_id, suffix, day) DO UPDATE SET"
              " lo = MIN(lo, excluded.lo), hi = MAX(hi, excluded.hi),"
              " sum_log = sum_log + excluded.sum_log, n = n + excluded.n")
    conn.execute(
        "INSERT INTO kpi_price_daily SELECT ?, ?, i.item_id, '', s.taken_at / 86400,"
        " MIN(i.min_price), MAX(i.min_price), SUM(kpi_ln(i.min_price)), COUNT(*)"
        " FROM snapshots s JOIN item_snapshots i ON i.snapshot_id = s.id"
        " WHERE s.region=? AND s.house_id=? AND s.taken_at > ? AND i.min_price > 0"
        " GROUP BY 3, 5" + upsert, (region, house_id, region, house_id, since))
    conn.execute(
        "INSERT INTO kpi_price_daily SELECT ?, ?, v.item_id, v.suffix, s.taken_at / 86400,"
        " MIN(v.min_price), MAX(v.min_price), SUM(kpi_ln(v.min_price)), COUNT(*)"
        " FROM snapshots s JOIN variant_snapshots v ON v.snapshot_id = s.id"
        " WHERE s.region=? AND s.house_id=? AND s.taken_at > ? AND v.min_price > 0"
        " AND v.suffix != '' GROUP BY 3, 4, 5" + upsert, (region, house_id, region, house_id,
                                                          since))
    return last


def prune_rollups(conn: sqlite3.Connection, newest_day: int) -> None:
    """Drop what no statistic reads any more (each table its own span)."""
    from .history import stats_tx

    with stats_tx(conn):
        for table in ("kpi_daily", "kpi_to_sell"):
            conn.execute(f"DELETE FROM {table} WHERE day < ?", (newest_day - WINDOW_DAYS - 2,))
        conn.execute("DELETE FROM kpi_hours WHERE day < ?", (newest_day - ENGINE_DAYS - 2,))
        conn.execute("DELETE FROM kpi_posted WHERE hour < ?",
                     ((newest_day - ENGINE_DAYS - 2) * 24,))
        conn.execute("DELETE FROM kpi_stacks WHERE day < ?", (newest_day - STACK_DAYS - 2,))
        for table in ("kpi_listed", "kpi_price_daily"):
            conn.execute(f"DELETE FROM {table} WHERE day < ?", (newest_day - TREND_DAYS - 1,))


def house_market(conn: sqlite3.Connection, region: str, house_id: int,
                 update: bool = True) -> Market | None:
    """What the statistics need of one house, read from the rollups (brought
    up to date first unless update=False: prepare_kpis did it already)."""
    span = conn.execute("SELECT MIN(taken_at), MAX(taken_at) FROM snapshots"
                        " WHERE region=? AND house_id=?", (region, house_id)).fetchone()
    if not span or span[1] is None:
        return None
    if update:
        update_rollups(conn, region, house_id)
    t_first, t_end = span
    t_start = t_end - WINDOW_DAYS * 86400
    first_day = t_start // 86400 + 1          # whole days: the window is 14 days
    short_day = (t_end - SHORT_DAYS * 86400) // 86400 + 1
    m = Market(window_hours=(t_end - max(t_first, first_day * 86400)) / 3600,
               history_hours=(t_end - t_first) / 3600, t_end=t_end)
    args = (region, house_id, first_day)
    where = "region=? AND house_id=? AND day >= ?"

    # Sales, expiries and cancellations per price step (KPIs 1-5, 9-11).
    # The rows of one item come together (GROUP BY): its Acc is looked up
    # once, not for each of the ~800k rows of a house.
    key = a = None
    for item, sfx, bucket, recent, n, sales, gen, us, ex, ue, ca, st, value in conn.execute(
            f"SELECT item_id, suffix, bucket, day >= ?, SUM(ended), SUM(with_sale),"
            f" SUM(genuine), SUM(unk_sold), SUM(expired), SUM(unk_expired), SUM(cancelled),"
            f" SUM(stored_sold), SUM(sold_value) FROM kpi_daily WHERE {where}"
            f" GROUP BY 1, 2, 3, 4", (short_day, *args)):
        if key != (item, sfx):
            key = (item, sfx)
            a = m.acc(key)
        a.ended += n
        a.with_sale += sales
        a.genuine += gen
        a.unk_sold += us
        a.expired += ex
        a.unk_expired += ue
        a.cancelled += ca
        a.stored_sold += st
        if gen + us > 0:
            price = int(round(value / (gen + us)))
            _add(a.prices, price, gen + us)
            if recent:
                _add(a.prices_short, price, gen + us)
        if ex + ue > 0:
            _add(a.expired_at, int(round(bucket_price(bucket))), ex + ue)
    key = d = None
    for item, sfx, hour, units in conn.execute(
            f"SELECT item_id, suffix, hour, SUM(units) FROM kpi_hours WHERE {where}"
            f" GROUP BY 1, 2, 3", args):
        if key != (item, sfx):
            key = (item, sfx)
            d = m.acc(key).hours
        d[hour] = d.get(hour, 0) + units
    key = d = None
    for item, sfx, tenths, n in conn.execute(
            f"SELECT item_id, suffix, tenths, SUM(n) FROM kpi_to_sell WHERE {where}"
            f" GROUP BY 1, 2, 3", args):
        if key != (item, sfx):
            key = (item, sfx)
            d = m.acc(key).to_sell
        d[tenths * 360] = d.get(tenths * 360, 0) + n
    for item, sfx, unit_hours, min_sum, min_n in conn.execute(
            f"SELECT item_id, suffix, SUM(unit_hours), SUM(min_sum), SUM(min_n)"
            f" FROM kpi_listed WHERE {where} GROUP BY 1, 2", args):
        if unit_hours > 0:
            m.acc((item, sfx)).exposure = unit_hours
        if min_n:
            m.normal[(item, sfx)] = min_sum / min_n

    # Order book now (KPIs 6-8).
    for item, sfx, price, units in conn.execute(
            "SELECT item_id, COALESCE(suffix, ''), unit_price, SUM(quantity) FROM auctions"
            " INDEXED BY ix_auctions_open_item"  # else every stored auction (2-3 min a house)
            " WHERE region=? AND house_id=? AND ended_at IS NULL AND unit_price IS NOT NULL"
            " GROUP BY 1, 2, 3", (region, house_id)):
        a = m.acc((item, sfx))
        _add(a.book, price, units)
        a.listed_units += units
    return m


# ---------------------------------------------------------------- the KPIs
def _grade(n: int, k: int, str_low, str_high, window_hours: float) -> str:
    """Section 8 / 11.5."""
    narrow = str_low is not None and str_high - str_low <= 0.20
    if (n >= 100 and k >= 30 and window_hours >= 168 and narrow
            and wilson_width(k, n) <= 0.15):
        return "A"
    if n >= 30 and k >= 10 and window_hours >= 24 and narrow:
        return "B"
    return "C"


def _curve(acc: Acc, p50: int) -> list[tuple[float, float, float]] | None:
    """Price-response curve (6.2): (sold units, rate, upper r) per bucket of
    r = price / P50, with a Beta prior and isotonic fit."""
    sold = acc.genuine + acc.unk_sold
    total = sold + acc.expired + acc.unk_expired
    if total <= 0:
        return None
    str_all = sold / total
    # One pass per price list: the units of each bucket [lo, hi) of r, kept
    # in their order and added up as before (not a pass per bucket).
    n = len(BUCKETS) - 1
    parts = []
    for prices in (acc.prices, acc.expired_at):
        units: list[list] = [[] for _ in range(n)]
        for p, u in prices.items():
            i = bisect_right(BUCKETS, p / p50) - 1
            if 0 <= i < n:
                units[i].append(u)
        parts.append([sum(us) for us in units])
    buckets = list(zip(parts[0], parts[1], BUCKETS[1:]))
    rates = [(s + PRIOR_K * str_all) / (s + x + PRIOR_K) for s, x, _ in buckets]
    rates = isotonic_non_increasing(rates, [s + x + PRIOR_K for s, x, _ in buckets])
    return [(s, rate, hi) for (s, _, hi), rate in zip(buckets, rates)]


def _curve_max(acc: Acc, p50: int, curve=None) -> int | None:
    """Ceiling 2 (6.2): highest bucket still selling at TARGET_STR."""
    curve = _curve(acc, p50) if curve is None else curve
    ok = [hi for s, rate, hi in curve or [] if rate >= TARGET_STR and s > 0]
    return int(p50 * max(ok)) if ok else None


def _elasticity(acc: Acc, p50: int, curve=None) -> float | None:
    """12.6: d ln(STR) / d ln(r) between the buckets at r = 1.0 and r = 1.1."""
    curve = _curve(acc, p50) if curve is None else curve
    if not curve:
        return None
    at = {hi: rate for _s, rate, hi in curve}
    r1, r2 = at.get(1.05), at.get(1.20)   # buckets [1.00, 1.05) and [1.10, 1.20)
    if not r1 or not r2:
        return None
    return (math.log(r2) - math.log(r1)) / math.log(1.15 / 1.025)


def _queue_max(acc: Acc, p50: int, demand: float) -> int | None:
    """Ceiling 3 (6.3): highest price whose cheaper units fit in the demand."""
    best, cum = None, 0
    for price in sorted(acc.book):
        if price > OUTLIER_FACTOR * p50:
            break
        if cum <= demand:
            best = price - 1
        cum += acc.book[price]
    if cum <= demand:
        return None  # the whole book sells: no limit
    return best


def vwap(book: dict, units: float) -> float | None:
    """Average unit price of the cheapest `units` units of the book (fewer when
    the book holds fewer)."""
    got = cost = 0.0
    for price in sorted(book):
        take = min(book[price], units - got)
        if take <= 0:
            break
        got += take
        cost += take * price
    return cost / got if got else None


def _buy_price(acc: Acc, velocity: float | None) -> tuple:
    """(lowest price now, units of a usual buy, their average price)."""
    min_now = min(acc.book) if acc.book else None
    buy_units = max(1.0, BAIT_SHARE * (velocity or 0) * 24)
    buy_vwap = vwap(acc.book, buy_units) if acc.book else None
    if BAIT_SHARE <= 0:
        buy_vwap = min_now
    return min_now, buy_units, buy_vwap


def finalize(acc: Acc, window_hours: float, normal: float | None, now: int) -> dict:
    sold = acc.genuine + acc.unk_sold
    denom = acc.genuine + acc.expired + acc.unk_sold + acc.unk_expired
    str_low = acc.genuine / denom if denom else None
    str_high = (acc.genuine + acc.unk_sold + acc.unk_expired) / denom if denom else None
    p25, p50, p75, p90 = weighted_percentiles(acc.prices, [.25, .5, .75, .9])
    velocity = sold / window_hours if window_hours > 0 else None
    h = sold / acc.exposure if acc.exposure > 0 else None
    min_now, buy_units, buy_vwap = _buy_price(acc, velocity)

    curve_max = queue_max = max_price = trend = elasticity = None
    if p50:
        curve = _curve(acc, p50) or []   # once for both
        elasticity = _elasticity(acc, p50, curve)
        curve_max = _curve_max(acc, p50, curve)
        queue_max = _queue_max(acc, p50, (velocity or 0) * LISTING_HOURS * K_QUEUE)
        max_price = min(c for c in (curve_max, queue_max, p90) if c is not None)
        p50_short = weighted_percentiles(acc.prices_short, [.5])[0]
        trend = p50_short / p50 - 1 if p50_short else None
    best_hours = None
    if window_hours >= 168 and acc.hours:
        top = sorted(acc.hours, key=lambda hr: (-acc.hours[hr], hr))[:3]
        best_hours = ",".join(str(hr) for hr in sorted(top))
    tts = None
    if acc.to_sell:
        n = sum(acc.to_sell.values())
        cum = 0
        for secs in sorted(acc.to_sell):
            cum += acc.to_sell[secs]
            if cum >= n / 2:
                tts = round(secs / 3600, 1)
                break
    return {
        "computed_at": now,
        "window_hours": window_hours,
        "max_price": max_price,
        "floor_price": (p25 if FLOOR_Q == 0.25 else
                        weighted_percentiles(acc.prices, [FLOOR_Q])[0] if FLOOR_Q > 0
                        else None),
        "sell_prob_8h": 1 - math.exp(-h * 8) if h is not None else None,
        "sell_prob_24h": 1 - math.exp(-h * 24) if h is not None else None,
        "grade": _grade(acc.ended, acc.with_sale, str_low, str_high, window_hours),
        "velocity_per_hour": velocity,
        "days_of_supply": (acc.listed_units / (velocity * 24)) if velocity else None,
        "units_below_max": (sum(u for p, u in acc.book.items() if p < max_price)
                            if max_price is not None else None),
        "min_price_now": min_now,
        "price_vs_normal": buy_vwap / normal - 1 if buy_vwap and normal else None,
        "buy_vwap": int(round(buy_vwap)) if buy_vwap else None,
        "buy_units": int(math.ceil(buy_units)),
        "p25": p25, "p50": p50, "p75": p75, "p90": p90,
        "cancel_share": acc.cancelled / acc.stored_sold if acc.stored_sold else None,
        "trend_3d_vs_14d": trend,
        "trend_alert": int(abs(trend) > TREND_ALERT) if trend is not None else None,
        "best_hours_utc": best_hours,
        "median_hours_to_sell": tts,
        "ended_auctions": acc.ended,
        "auctions_with_sale": acc.with_sale,
        "sold_units": sold,
        "expired_units": acc.expired + acc.unk_expired,
        "cancelled_units": acc.cancelled,
        "str_low": str_low,
        "str_high": str_high,
        "listed_units": acc.listed_units,
        "normal_min_price": int(normal) if normal else None,
        "curve_max": curve_max,
        "queue_max": queue_max,
        "elasticity": elasticity,
        "unknown_share": (acc.unk_sold + acc.unk_expired) / denom if denom else None,
    }


def _finals(market: Market, now: int) -> dict:
    """{(item_id, suffix): KPI dict} of a market."""
    out = {}
    for key, acc in market.items.items():
        if not acc.ended and not acc.book:
            continue
        out[key] = finalize(acc, market.window_hours, market.normal.get(key), now)
    return out


def _finals_like(market: Market, finals: dict, normal: dict) -> dict:
    """_finals of a market with the same sums as the one `finals` was made
    of but another usual price (`normal`): only the two values that read it
    are worked out again. `finals` must not have been changed since."""
    out = {}
    for key, k in finals.items():
        usual = normal.get(key)
        _min, _units, buy_vwap = _buy_price(market.items[key], k["velocity_per_hour"])
        k = dict(k)
        k["price_vs_normal"] = buy_vwap / usual - 1 if buy_vwap and usual else None
        k["normal_min_price"] = int(usual) if usual else None
        out[key] = k
    return out


def _rows(region: str, scope: str, finals: dict, snapshot_at: int | None = None) -> list[tuple]:
    """item_kpis rows of a market. `snapshot_at`: the newest scan the run read
    for it (report 45 F9), the same for every row of the market."""
    at = int(snapshot_at) if snapshot_at else None
    return [(region, scope, item_id, suffix,
             *(at if c == "snapshot_at" else k.get(c) for c in KPI_COLUMNS))
            for (item_id, suffix), k in finals.items()]


def _faction_normals(conn: sqlite3.Connection, region: str, t_start: int) -> dict:
    """Usual lowest price per faction (faction_item_hourly) and for the region."""
    out: dict = {}
    for faction, item, normal in conn.execute(
            "SELECT faction, item_id, AVG(min_price) FROM faction_item_hourly"
            " WHERE region=? AND hour >= ? AND min_price IS NOT NULL GROUP BY 1, 2",
            (region, t_start)):
        out.setdefault(faction, {})[(item, "")] = normal
    for item, normal in conn.execute(
            "SELECT item_id, AVG(m) FROM (SELECT item_id, hour, MIN(min_price) AS m"
            " FROM faction_item_hourly WHERE region=? AND hour >= ? AND min_price IS NOT NULL"
            " GROUP BY 1, 2) GROUP BY 1", (region, t_start)):
        out.setdefault("all", {})[(item, "")] = normal
    return out


def _meta(conn: sqlite3.Connection, key: str) -> str | None:
    try:
        row = conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    except sqlite3.OperationalError:
        return None
    return row[0] if row else None


def _del_meta(conn: sqlite3.Connection, key: str) -> None:
    if _meta(conn, key) is None:
        return
    from .history import write_tx
    with write_tx(conn):
        conn.execute("DELETE FROM meta WHERE key=?", (key,))


REOPEN_KEY = "reopen_days_to"   # the newest auction_reopenings id already added up again
REOPEN_KEPT_KEY = "reopen_days_kept"   # JSON: days left as stored (retention), see below


def day_status(conn: sqlite3.Connection, region: str, house_id: int, day: int) -> str:
    """Whether every auction that ended on a day is still stored (review
    P0-55b): 'complete', 'incomplete' (known: the day starts before the
    deletion boundary prune_auctions recorded) or 'unknown' (a database
    pruned before the boundary was recorded, migration 26: only the days
    after its oldest surviving end are known complete, because pruning
    deletes every end before a cutoff and keeps every end after it; an
    empty surviving history says nothing). Only a complete day may be added
    up again from the stored rows."""
    from .history import PRUNE_TRACKED_KEY, PRUNED_BEFORE_KEY
    start = day * 86400
    if _meta(conn, PRUNE_TRACKED_KEY) == "1":
        boundary = int(_meta(conn, f"{PRUNED_BEFORE_KEY}{region}:{house_id}") or 0)
        return "complete" if start >= boundary else "incomplete"
    oldest = conn.execute("SELECT MIN(ended_at) FROM auctions INDEXED BY ix_auctions_ended"
                          " WHERE region=? AND house_id=? AND ended_at IS NOT NULL",
                          (region, house_id)).fetchone()[0]
    boundary = _meta(conn, f"{PRUNED_BEFORE_KEY}{region}:{house_id}")
    if boundary is not None and start < int(boundary):
        return "incomplete"
    if oldest is not None and start > oldest:
        return "complete"
    return "unknown"


def redo_reopened_days(conn: sqlite3.Connection) -> int:
    """A2-01 (lifecycle.py): add up again the rollup days of the ends that
    re-openings, repairs and restores changed since the last time. Empty
    (nothing to do) while history.REAPPEAR_FIX is off and no repair ran.

    Idempotent: a day added up twice gives the same sums, so a crash between
    the days and the watermark (REOPEN_KEY) only adds them up again next
    time. A day that is not known complete (day_status: lost auctions to
    retention, or unknown on an old database) is never added up again from
    the surviving rows: its stored sums are kept and the day is listed with
    its status in REOPEN_KEPT_KEY, where lifecycle.invariants reports it
    (docs/audit/21 §4). Returns the days added up again."""
    from . import lifecycle
    from .history import write_tx
    since = int(_meta(conn, REOPEN_KEY) or 0)
    try:
        days, newest = lifecycle.changed_days(conn, since)
    except sqlite3.OperationalError:
        return 0           # a database from before migration 26
    if newest == since:
        return 0
    safe: dict = {}
    kept = []
    for (region, house_id), wanted in sorted(days.items()):
        for day in sorted(wanted):
            status = day_status(conn, region, house_id, day)
            if status == "complete":
                safe.setdefault((region, house_id), set()).add(day)
            else:
                kept.append([region, house_id, day, status])
    n = redo_rollup_days(conn, safe)
    with write_tx(conn):
        if kept:
            old = json.loads(_meta(conn, REOPEN_KEPT_KEY) or "[]")
            conn.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)",
                         (REOPEN_KEPT_KEY, json.dumps(sorted({tuple(k) for k in old + kept}))))
        conn.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (REOPEN_KEY, str(newest)))
    return n


def prepare_kpis(conn: sqlite3.Connection, region: str | None = None,
                 progress=None) -> None:
    """The incremental part of the statistics, written in place in short
    transactions: cancellation checks of the newly ended auctions and the
    rollups (daily sums) of every house, then old rollup days dropped.
    progress(done, total, text) as in compute_kpis."""
    if progress:
        progress(0, None, "checking stored auctions for cancellations")
    if reclassify_auctions(conn, progress=lambda done, total: progress and progress(
            done, total, "checking stored auctions for cancellations")):
        reset_rollups(conn)  # results changed: add the ended auctions up again
    from . import intrahour, migrations
    if progress:
        progress(0, None, "using the in-game scans to time the auctions")
    changed_days: dict = {}
    if _meta(conn, migrations.REBUILD_ROLLUPS_KEY):
        intrahour.refine(conn)
        reset_rollups(conn)
    elif intrahour.refine(conn, days=changed_days):
        # sale chances changed: add up again only the days of those auctions
        redo_rollup_days(conn, changed_days)
    _del_meta(conn, migrations.REBUILD_ROLLUPS_KEY)
    redo_reopened_days(conn)
    houses = conn.execute("SELECT DISTINCT region, house_id FROM snapshots"
                          + (" WHERE region = ?" if region else "") + " ORDER BY 1, 2",
                          (region,) if region else ()).fetchall()
    for n, (reg, house_id) in enumerate(houses, 1):
        if progress:
            progress(n - 1, len(houses), f"adding up the new auctions of realm house {n}"
                     f" of {len(houses)}")
        update_rollups(conn, reg, house_id)
    newest = conn.execute("SELECT MAX(taken_at) FROM snapshots").fetchone()[0] or 0
    prune_rollups(conn, newest // 86400)


class HouseCache:
    """What house_market read of each realm house, kept between statistics
    runs (data/work/house-cache): a house without a new scan and whose daily
    sums did not change (kpi_rollup_state.changed_at) is not read again.
    The key also holds every setting the reading uses, so a changed setting
    reads again. Only the statistics job uses it (one process)."""

    VERSION = 2  # bump when house_market or Market change (2: key stored on its own)

    def __init__(self, folder):
        from pathlib import Path
        self.folder = Path(folder)
        self.hits = 0

    def key(self, conn, region: str, house_id: int):
        state = conn.execute("SELECT changed_at FROM kpi_rollup_state WHERE region=?"
                             " AND house_id=?", (region, house_id)).fetchone()
        if not state or not state[0]:
            return None
        span = conn.execute("SELECT MIN(taken_at), MAX(taken_at), COUNT(*) FROM snapshots"
                            " WHERE region=? AND house_id=?", (region, house_id)).fetchone()
        return (self.VERSION, region, house_id, state[0], *span, WINDOW_DAYS, SHORT_DAYS)

    def _file(self, region: str, house_id: int):
        return self.folder / f"{region}-{house_id}.pickle"

    def get(self, key):
        import pickle
        if key is None:
            return None
        try:
            with self._file(key[1], key[2]).open("rb") as f:
                # the key is stored first, on its own: after a download the
                # house changed and the big rest is not read for nothing
                if pickle.load(f) != key:
                    return None
                market = pickle.load(f)
        except (OSError, EOFError, pickle.UnpicklingError, AttributeError, ValueError,
                TypeError):
            return None
        self.hits += 1
        return market

    def put(self, key, market) -> None:
        import pickle
        if key is None:
            return
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            file = self._file(key[1], key[2])
            tmp = file.with_name(file.name + ".tmp")
            with tmp.open("wb") as f:
                pickle.dump(key, f, protocol=pickle.HIGHEST_PROTOCOL)
                pickle.dump(market, f, protocol=pickle.HIGHEST_PROTOCOL)
            tmp.replace(file)
        except OSError as exc:  # only slower next time
            log.info("Could not keep the house statistics in the cache: %s", exc)


# -- settings (tuning.py, group "work") ----------------------------------------
HOUSE_CACHE = True  # keep what was read of unchanged realm houses between runs


def compute_kpis(conn: sqlite3.Connection, region: str | None = None,
                 now: int | None = None, progress=None, prepare: bool = True,
                 cancelled=None, cache_dir=None) -> int:
    """Recompute item_kpis for every house, faction and the region.

    With prepare=True the rollups are brought up to date first
    (prepare_kpis); the statistics job does that before it opens its
    sandbox (sandbox.py) and calls this with prepare=False: then it only
    reads, and writes item_kpis and the calibration tables. Returns the
    rows written. progress(done, total, text) is called per house read, per
    market analysed and every few seconds in between (text: what is being
    done). cancelled() true stops it (background.Cancelled). With cache_dir
    (and HOUSE_CACHE) unchanged realm houses come from HouseCache.
    """
    from . import analysis
    from .background import Cancelled
    now = int(now or time.time())
    started = time.monotonic()
    if prepare:  # its own steps, shown without a count (the count below only goes up)
        prepare_kpis(conn, region, progress and (
            lambda _done, _total, text=None: progress(0, None, text)))
    regions = [region] if region else [r[0] for r in conn.execute(
        "SELECT DISTINCT region FROM snapshots")]
    results: dict[str, list[tuple]] = {}
    total = conn.execute("SELECT COUNT(*) FROM (SELECT DISTINCT region, house_id FROM snapshots"
                         + (" WHERE region = ?)" if region else ")"),
                         (region,) if region else ()).fetchone()[0]
    total += conn.execute(
        f"SELECT COUNT(DISTINCT s.region || {markets_mod.MARKET_SQL}) FROM snapshots s"
        " LEFT JOIN houses h ON h.region = s.region AND h.house_id = s.house_id"
        + (" WHERE s.region = ?" if region else ""), (region,) if region else ()).fetchone()[0]
    step = 0
    cache = HouseCache(cache_dir) if cache_dir is not None and HOUSE_CACHE else None

    def tick(text: str | None = None, advance: bool = True) -> None:
        nonlocal step
        if cancelled is not None and cancelled():
            raise Cancelled("statistics stopped")
        if advance:
            step += 1
        if progress:
            progress(min(step, total), total, text)

    for reg in regions:
        houses = conn.execute(
            f"SELECT DISTINCT s.house_id, {markets_mod.MARKET_SQL} FROM snapshots s"
            " LEFT JOIN houses h ON h.region = s.region AND h.house_id = s.house_id"
            " WHERE s.region = ? ORDER BY s.house_id", (reg,)).fetchall()
        t_end = conn.execute("SELECT MAX(taken_at) FROM snapshots WHERE region=?",
                             (reg,)).fetchone()[0] or 0
        normals = _faction_normals(conn, reg, t_end - WINDOW_DAYS * 86400)
        by_market: dict[str, list[int]] = {}
        for house_id, market_key in houses:
            by_market.setdefault(market_key, []).append(house_id)
        rows: list[tuple] = []
        region_market = Market(normal=normals.get("all", {}))
        pooled: dict[str, tuple] = {}
        # Every house of a market (server type + faction) added up: the app
        # analyses markets, never single houses (markets.py).
        for market_key, ids in sorted(by_market.items()):
            pool = Market(normal=normals.get(market_key, {}))
            used = []
            for i, house_id in enumerate(ids, 1):
                tick(f"{markets_mod.long_name(market_key)}: reading realm house"
                     f" {i} of {len(ids)}", advance=False)
                t0 = time.monotonic()
                key = cache.key(conn, reg, house_id) if cache else None
                one = cache.get(key) if cache else None
                if one is None:
                    one = house_market(conn, reg, house_id, update=False)
                    if cache and one is not None:
                        cache.put(key, one)
                    log.info("Statistics: realm house %s read in %.1f s", house_id,
                             time.monotonic() - t0)
                tick()
                if one is None:
                    continue
                used.append(house_id)
                if len(ids) == 1:
                    pool.adopt(one)   # the only house: nothing to add up
                else:
                    pool.merge(one)
            if not used:
                tick()
                continue
            pooled[market_key] = (pool, used)
            if len(by_market) == 1:
                region_market.adopt(pool)
            else:
                region_market.merge(pool)
        tick("adding up the whole region", advance=False)
        finals: dict[str, dict] = {}
        if len(by_market) == 1 and pooled:
            # One market in the region (your own auction house only): the
            # region has the same sums, so its statistics are those of the
            # market with the usual price of the region.
            (market_key, (pool, _used)), = pooled.items()
            finals[market_key] = _finals(pool, now)
            region_k = _finals_like(region_market, finals[market_key], region_market.normal)
        else:
            region_k = _finals(region_market, now)
        for market_key, (pool, used) in pooled.items():
            name = markets_mod.long_name(market_key)
            tick(f"{name}: preparing", advance=False)
            market_k = finals.pop(market_key, None) or _finals(pool, now)
            analysis.market_v2(conn, reg, market_key, used, pool, market_k, region_k,
                               note=lambda text, name=name: tick(f"{name}: {text}",
                                                                 advance=False), now=now)
            tick()
            rows += _rows(reg, market_key, market_k, pool.t_end)
        rows += _rows(reg, "all", region_k, region_market.t_end)
        results[reg] = rows
    marks = ",".join("?" * (4 + len(KPI_COLUMNS)))
    written = 0
    tick("saving the statistics", advance=False)
    with conn:
        for reg, rows in results.items():
            conn.execute("DELETE FROM item_kpis WHERE region=?", (reg,))
            conn.executemany(f"INSERT INTO item_kpis (region, scope, item_id, suffix,"
                             f" {', '.join(KPI_COLUMNS)}) VALUES ({marks})", rows)
            written += len(rows)
    log.info("Item statistics: %d rows in %.1f s%s", written, time.monotonic() - started,
             f" ({cache.hits} unchanged realm house(s) from the cache)" if cache else "")
    return written


def load_core(conn: sqlite3.Connection, region: str) -> dict[str, dict]:
    """{scope: {(item_id, suffix): {short name: value}}} of the markets
    (server type + faction) and the region, for the addon export; items with
    genuine sales only."""
    out: dict[str, dict] = {}
    cols = ", ".join(c for _, c in CORE_EXPORT)
    try:
        cur = conn.execute(f"SELECT scope, item_id, suffix, {cols} FROM item_kpis"
                           " WHERE region=? AND p50 IS NOT NULL AND scope NOT LIKE 'house:%'"
                           " ORDER BY scope, item_id, suffix", (region,))
        for scope, item_id, suffix, *values in cur:
            out.setdefault(scope, {})[(item_id, suffix)] = {
                short: v for (short, _), v in zip(CORE_EXPORT, values)}
    except sqlite3.OperationalError:
        pass
    return out


# Cancellations: their own module (imported last: it reads kpis.UNDERCUT).
from .cancellations import (_MinTree, _reclassify_batch, _signals,  # noqa: E402,F401
                            explain_auction, reclassify_auctions)
