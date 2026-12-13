"""Daily point-in-time snapshot of the item statistics (PR 5, Measurement
Integrity; Formulas & methodology section 27).

The statistics (item_kpis) are replaced at every run, so what the app said
about an item on a past day was lost. Once a day, right when a statistics
run is published, the main figures of every traded item are copied into
kpi_snapshots (stats.db) under that day, with the time they were computed,
the app's version and a short hash of the settings in use.

Point in time: a day's rows are the first run published that day, written
then and never changed or filled in later; no past day is ever rebuilt from
data that came after it. A day with no statistics run has no rows.

Kept: SNAPSHOT_DAYS days (older days are dropped). Rows: the items with a
recommended price whose usual sales reach SNAPSHOT_MIN_DEMAND units a day,
plus every item you posted, bought, hold or have on your lists. On the
real market (house 114, Dec 2026) that is about 21,000 items a day.
"""

from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
import time

log = logging.getLogger(__name__)

ENABLED = True
SNAPSHOT_DAYS = 400
SNAPSHOT_MIN_DEMAND = 1.0     # usual units sold in 24 h

COLUMNS = ("rec_price", "rec_listing", "rec_prob_2h", "rec_prob_8h", "rec_prob_24h",
           "rec_prob_src", "min_price_now", "p25", "p50", "p75", "p90", "price_8h_80",
           "floor_price", "reserve_price", "sell_floor", "demand_24h_p50", "velocity_per_hour",
           "stack_size", "grade", "engine", "gear_price", "gear_rate", "rules_arm")

# your own items (addon.db): always kept, whatever their sales
OWN_ITEMS = ("SELECT item_id FROM my_posts WHERE region = :r AND posted_at >= :since"
             " UNION SELECT item_id FROM my_buys WHERE region = :r AND bought_at >= :since"
             " UNION SELECT item_id FROM my_inventory WHERE region = :r"
             " UNION SELECT item_id FROM my_shopping"
             " UNION SELECT item_id FROM my_sell_queue")


def settings_hash() -> str:
    from . import tuning
    text = json.dumps(tuning.current(), sort_keys=True, default=str)
    return hashlib.sha1(text.encode()).hexdigest()[:12]


def _own(conn, region: str, since: int) -> set:
    out: set = set()
    for part in OWN_ITEMS.split(" UNION "):
        try:
            out.update(i for (i,) in conn.execute(part, {"r": region, "since": since}))
        except sqlite3.OperationalError:   # a table this database does not have
            pass
    return out


def write(conn, now: float | None = None) -> int:
    """Adds today's snapshot when today has none yet (per region and market).
    Runs inside the publish of the statistics, after item_kpis is replaced.
    Returns rows added."""
    if not ENABLED:
        return 0
    from . import __version__

    from .dbfiles import schema_of

    now = int(now or time.time())
    day = now // 86400
    kpis = f"{schema_of(conn, 'item_kpis')}.item_kpis"
    snaps = f"{schema_of(conn, 'kpi_snapshots')}.kpi_snapshots"
    version = f"{__version__} {settings_hash()}"
    cols = ", ".join(COLUMNS)
    added = 0
    for region, scope, computed_at in conn.execute(
            f"SELECT region, scope, MAX(computed_at) FROM {kpis} GROUP BY region, scope"
            ).fetchall():
        if conn.execute(f"SELECT 1 FROM {snaps} WHERE region=? AND scope=? AND day=?"
                        " LIMIT 1", (region, scope, day)).fetchone():
            continue          # this day's picture is taken: never rewritten
        own = _own(conn, region, now - 30 * 86400)
        rows = conn.execute(
            f"SELECT item_id, suffix, computed_at, {cols} FROM {kpis} WHERE region=?"
            " AND scope=? AND rec_price IS NOT NULL", (region, scope)).fetchall()
        demand = COLUMNS.index("demand_24h_p50") + 3
        keep = [r for r in rows if (r[demand] or 0) >= SNAPSHOT_MIN_DEMAND or r[0] in own]
        conn.executemany(
            f"INSERT OR IGNORE INTO {snaps} (region, scope, day, item_id, suffix,"
            f" computed_at, version, {cols}) VALUES ({','.join('?' * (len(COLUMNS) + 7))})",
            [(region, scope, day, r[0], r[1], r[2], version, *r[3:]) for r in keep])
        added += len(keep)
        log.info("Daily snapshot of %s %s: %d items (computed %s)", region, scope, len(keep),
                 computed_at)
    conn.execute(f"DELETE FROM {snaps} WHERE day < ?", (day - SNAPSHOT_DAYS,))
    return added


def at(conn, region: str, scope: str, item_id: int, day: int, suffix: str = "") -> dict | None:
    """What the app said about an item on a day (None: no snapshot that day).
    Never a later day's figures."""
    cur = conn.execute(f"SELECT day, computed_at, version, {', '.join(COLUMNS)} FROM"
                       " kpi_snapshots WHERE region=? AND scope=? AND item_id=? AND suffix=?"
                       " AND day=?", (region, scope, item_id, suffix, day))
    row = cur.fetchone()
    if row is None:
        return None
    return dict(zip([d[0] for d in cur.description], row))
