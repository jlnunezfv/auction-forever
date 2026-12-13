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

Provenance (review P1-16): only the markets a run computed are pictured (a
market the run did not touch gets no row), and each row names its run
(kpi_snapshot_runs: start, compute and publish times, app version, every
setting in use read when the run started, and the markets it pictured).
available_at is the publish time: at(..., as_of) and known_at never return a
row before it was available. The rows and the run's row are written in the
statistics' publish transaction (a savepoint), so a stopped write leaves
nothing half done.

What the provenance does and does not guarantee:
- The settings are the tuning parameters (Settings > analysis) as the
  statistics process applied them when the run started. That process is
  separate (spawned), and a change made in Settings while it runs reaches
  only the window's process, so the run computes with what was captured.
  Other inputs are not in it (your house, the data itself, the code: only
  the app version), so the captured settings document the run; they are
  not a promise that a rerun gives the same figures.
- available_at is when the statistics were published in the app. The
  prices reach Price Broker later: the app writes its data file after the
  publish, and the addon reads it at the next login or /reload. What
  version the addon actually used for a decision is for the Decision
  Journal to record (not built here).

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


def settings_hash(settings: dict | None = None) -> str:
    from . import tuning
    text = json.dumps(tuning.current() if settings is None else settings, sort_keys=True,
                      default=str)
    return hashlib.sha1(text.encode()).hexdigest()[:12]


def begin_run(now: float | None = None) -> dict:
    """Review P1-16: what a statistics run computes with, read when it starts
    computing (not when it is published): its start time and every setting in
    use, whole (a hash alone cannot be read back)."""
    from . import __version__, tuning

    settings = dict(tuning.current())
    started = int(now or time.time())
    digest = settings_hash(settings)
    return {"run_id": f"{started}-{digest}", "started_at": started, "settings": settings,
            "settings_hash": digest, "app_version": __version__}


def _own(conn, region: str, since: int) -> set:
    out: set = set()
    for part in OWN_ITEMS.split(" UNION "):
        try:
            out.update(i for (i,) in conn.execute(part, {"r": region, "since": since}))
        except sqlite3.OperationalError:   # a table this database does not have
            pass
    return out


def write(conn, now: float | None = None, run: dict | None = None) -> int:
    """Adds today's snapshot of the markets THIS run computed (item_kpis rows
    with computed_at at or after the run's start), for each one that has no
    snapshot today yet. A market the run did not compute (another region, a
    market left from before) gets no row: nothing is made up for it. Runs
    inside the publish of the statistics, after item_kpis is replaced, so the
    rows, the run's row and the publish are one transaction; a failure here
    undoes only the snapshot (a savepoint) and never the statistics. `now` is
    the publish time: the day and the rows' available_at. Without `run` (a
    caller that did not record its start) the run starts at the newest
    computed_at. Returns rows added."""
    if not ENABLED:
        return 0
    from .dbfiles import schema_of

    now = int(now or time.time())
    day = now // 86400
    kpis = f"{schema_of(conn, 'item_kpis')}.item_kpis"
    snaps = f"{schema_of(conn, 'kpi_snapshots')}.kpi_snapshots"
    runs = f"{schema_of(conn, 'kpi_snapshot_runs')}.kpi_snapshot_runs"
    if run is None:
        newest = conn.execute(f"SELECT MAX(computed_at) FROM {kpis}").fetchone()[0]
        run = begin_run(newest or now)
    version = f"{run['app_version']} {run['settings_hash']}"
    cols = ", ".join(COLUMNS)
    added = 0
    pictured = []
    conn.execute("SAVEPOINT kpi_snapshot")
    try:
        for region, scope, computed_at in conn.execute(
                f"SELECT region, scope, MAX(computed_at) FROM {kpis} WHERE computed_at >= ?"
                " GROUP BY region, scope ORDER BY region, scope",
                (run["started_at"],)).fetchall():
            if conn.execute(f"SELECT 1 FROM {snaps} WHERE region=? AND scope=? AND day=?"
                            " LIMIT 1", (region, scope, day)).fetchone():
                continue          # this day's picture is taken: never rewritten
            own = _own(conn, region, now - 30 * 86400)
            rows = conn.execute(
                f"SELECT item_id, suffix, computed_at, {cols} FROM {kpis} WHERE region=?"
                " AND scope=? AND computed_at >= ? AND rec_price IS NOT NULL",
                (region, scope, run["started_at"])).fetchall()
            demand = COLUMNS.index("demand_24h_p50") + 3
            keep = [r for r in rows if (r[demand] or 0) >= SNAPSHOT_MIN_DEMAND or r[0] in own]
            conn.executemany(
                f"INSERT OR IGNORE INTO {snaps} (region, scope, day, item_id, suffix,"
                f" computed_at, version, run_id, available_at, {cols})"
                f" VALUES ({','.join('?' * (len(COLUMNS) + 9))})",
                [(region, scope, day, r[0], r[1], r[2], version, run["run_id"], now, *r[3:])
                 for r in keep])
            added += len(keep)
            pictured.append({"region": region, "scope": scope, "computed_at": computed_at,
                             "items": len(keep)})
            log.info("Daily snapshot of %s %s: %d items (computed %s)", region, scope,
                     len(keep), computed_at)
        if pictured:
            conn.execute(
                f"INSERT OR REPLACE INTO {runs} (run_id, started_at, computed_at, published_at,"
                " app_version, settings_hash, settings, scopes, status) VALUES"
                " (?,?,?,?,?,?,?,?,'published')",
                (run["run_id"], run["started_at"], max(p["computed_at"] for p in pictured),
                 now, run["app_version"], run["settings_hash"],
                 json.dumps(run["settings"], sort_keys=True, default=str),
                 json.dumps(pictured)))
        conn.execute(f"DELETE FROM {snaps} WHERE day < ?", (day - SNAPSHOT_DAYS,))
        market_runs = f"{schema_of(conn, 'kpi_market_runs')}.kpi_market_runs"
        conn.execute(f"DELETE FROM {runs} WHERE published_at < ? AND run_id NOT IN"
                     f" (SELECT DISTINCT run_id FROM {snaps} WHERE run_id IS NOT NULL)"
                     f" AND run_id NOT IN (SELECT run_id FROM {market_runs})",
                     ((day - SNAPSHOT_DAYS) * 86400,))
        conn.execute("RELEASE kpi_snapshot")
    except BaseException:
        conn.execute("ROLLBACK TO kpi_snapshot")
        conn.execute("RELEASE kpi_snapshot")
        raise
    return added



# PR 6 review P1-22: every run's publication of each market (not only the
# day's first, which write() pictures), kept MARKET_RUN_DAYS days. The price
# file names, per market, the run behind its figures (broker_export ->
# decisionjournal.market_provenance); the run's row keeps its settings.
MARKET_RUN_DAYS = 30


def record_publication(conn, run: dict, now: float | None = None) -> int:
    """Records which markets this run published (item_kpis rows computed at
    or after its start), with their newest computed_at, inside the publish
    transaction. A market the run did not compute keeps its older run: it is
    never credited to this one. The run's own row (settings) is added if the
    day's snapshot did not add it. A failure undoes only this (a savepoint).
    Returns the markets recorded."""
    from .dbfiles import schema_of

    now = int(now or time.time())
    kpis = f"{schema_of(conn, 'item_kpis')}.item_kpis"
    runs = f"{schema_of(conn, 'kpi_snapshot_runs')}.kpi_snapshot_runs"
    market_runs = f"{schema_of(conn, 'kpi_market_runs')}.kpi_market_runs"
    conn.execute("SAVEPOINT kpi_market_runs")
    try:
        found = conn.execute(
            f"SELECT region, scope, MAX(computed_at) FROM {kpis} WHERE computed_at >= ?"
            " GROUP BY region, scope", (run["started_at"],)).fetchall()
        if found:
            conn.execute(
                f"INSERT OR IGNORE INTO {runs} (run_id, started_at, computed_at, published_at,"
                " app_version, settings_hash, settings, scopes, status) VALUES"
                " (?,?,?,?,?,?,?,'[]','published')",
                (run["run_id"], run["started_at"], max(r[2] for r in found), now,
                 run["app_version"], run["settings_hash"],
                 json.dumps(run["settings"], sort_keys=True, default=str)))
            conn.executemany(
                f"INSERT OR REPLACE INTO {market_runs} (region, scope, run_id, computed_at,"
                " published_at) VALUES (?,?,?,?,?)",
                [(region, scope, run["run_id"], int(at), now) for region, scope, at in found])
        conn.execute(f"DELETE FROM {market_runs} WHERE published_at < ?",
                     (now - MARKET_RUN_DAYS * 86400,))
        conn.execute("RELEASE kpi_market_runs")
    except BaseException:
        conn.execute("ROLLBACK TO kpi_market_runs")
        conn.execute("RELEASE kpi_market_runs")
        raise
    return len(found)

SELECT = ("SELECT s.day, s.computed_at, s.version, s.run_id, s.available_at, {cols}"
          " FROM kpi_snapshots s JOIN kpi_snapshot_runs r ON r.run_id = s.run_id"
          " AND r.status = 'published' WHERE s.region=? AND s.scope=? AND s.item_id=?"
          " AND s.suffix=?")


def _row(cur) -> dict | None:
    row = cur.fetchone()
    if row is None:
        return None
    return dict(zip([d[0] for d in cur.description], row))


def at(conn, region: str, scope: str, item_id: int, day: int, suffix: str = "",
       as_of: int | None = None) -> dict | None:
    """What the app said about an item on a day (None: no snapshot that day).
    Never a later day's figures. With as_of (a unix time), only a snapshot
    already available then (review P1-16): a replay of a decision at as_of
    never reads figures published after it."""
    sql = SELECT.format(cols=", ".join(COLUMNS)) + " AND s.day = ?"
    args: tuple = (region, scope, item_id, suffix, day)
    if as_of is not None:
        sql += " AND s.available_at <= ?"
        args += (int(as_of),)
    return _row(conn.execute(sql, args))


def known_at(conn, region: str, scope: str, item_id: int, as_of: int,
             suffix: str = "") -> dict | None:
    """The newest snapshot of an item that was available at as_of (None:
    none yet). Only picks a snapshot: it is not a replay engine."""
    sql = SELECT.format(cols=", ".join(COLUMNS)) + \
        " AND s.available_at <= ? ORDER BY s.available_at DESC LIMIT 1"
    return _row(conn.execute(sql, (region, scope, item_id, suffix, int(as_of))))


def run(conn, run_id: str) -> dict | None:
    """A run's provenance: when, the app version and every setting it used."""
    cur = conn.execute("SELECT * FROM kpi_snapshot_runs WHERE run_id = ?", (run_id,))
    out = _row(cur)
    if out is not None:
        out["settings"] = json.loads(out["settings"])
        out["scopes"] = json.loads(out["scopes"])
    return out
