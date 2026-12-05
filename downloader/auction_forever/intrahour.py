"""In-game scans as minute-precise pictures between the hourly API pictures
(2026-12 quant review, proposal 11; Formulas & methodology section 16).

The API shows the auction house about once an hour; the Auction Forever
Scanner addon shows it at the exact minute of each in-game scan. A scan that
falls between two API pictures T0 < s < T1 of its house tells, for the
auctions of those pictures:

* alive at s: an API auction matched one to one in the scan (same auction
  id) was still listed at s, so it vanished after s;
* gone by s: an auction listed at T0 whose item had no listing at its unit
  price in the scan was gone before s (a partial purchase keeps the price,
  so the test ignores the quantity);
* posted by s: an auction first seen at T1 and matched in the scan was
  already posted at s.

These bounds go to auction_bounds and narrow the exact expiry clock of
saleclock.py: an unknown auction's chance of a sale is computed again with
them.

The API pictures are late: Blizzard publishes data some minutes after the
moment it shows. The scan measures that delay. Among the auctions new at T1
(posted in the API interval), the share already listed at s is

    f = (s - T0 + delay) / (T1 - T0)   =>   delay = f (T1 - T0) - (s - T0)

The median of the last LAG_SCANS scans (between 0 and 60 minutes) converts
the time of a scan to the API's clock (s + delay) before it is compared.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from bisect import bisect_left

from . import saleclock

log = logging.getLogger(__name__)

# Settings (tuning.py, tab "Calibration and my results")
INGAME_TIMING = True     # use the in-game scans to time the auctions
API_LAG_AUTO = True      # measure the delay of the API pictures with the in-game scans
API_LAG_MIN = 0.0        # delay used when it cannot be measured (minutes)
LAG_SCANS = 10           # in-game scans whose delays are combined (median)
MAX_INTERVAL_H = 2.0     # API pictures further apart: the scan is not used

DONE_KEY = "intrahour_done_to"     # meta: started_at of the last scan used
LAG_KEY = "intrahour_lags"         # meta: delays (seconds) of the last scans, newest last
STATS_KEY = "intrahour_stats"      # meta: what the last pass found (for the checks page)

BOUNDS_SQL = """
CREATE TABLE IF NOT EXISTS auction_bounds (
    region    TEXT NOT NULL, house_id INTEGER NOT NULL, auction_id INTEGER NOT NULL,
    posted_by INTEGER,   -- it was already listed at this time (API clock)
    alive_to  INTEGER,   -- still listed at this time
    gone_by   INTEGER,   -- no longer listed at this time
    applied   INTEGER NOT NULL DEFAULT 0,   -- 1 = nothing new since it was last used
    PRIMARY KEY (region, house_id, auction_id)
) WITHOUT ROWID"""


def _meta(conn, key: str) -> str | None:
    try:
        row = conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    except sqlite3.OperationalError:
        return None
    return row[0] if row else None


def lag_seconds(conn) -> float:
    """The delay of the API pictures in use (seconds)."""
    if API_LAG_AUTO:
        try:
            lags = json.loads(_meta(conn, LAG_KEY) or "[]")[-max(1, int(LAG_SCANS)):]
        except ValueError:
            lags = []
        if lags:
            lags = sorted(lags)
            mid = len(lags) // 2
            med = lags[mid] if len(lags) % 2 else (lags[mid - 1] + lags[mid]) / 2
            return min(max(med, 0.0), 3600.0)
    return max(0.0, API_LAG_MIN) * 60


def scan_lag(new_in: int, new_out: int, t0: int, t1: int, s: int) -> float | None:
    """The API delay one scan shows (see the module text), or None with too
    few new auctions to tell."""
    n = new_in + new_out
    if n < 50 or t1 <= t0:
        return None
    return new_in / n * (t1 - t0) - (s - t0)


def bracket(times: list[int], at: float) -> tuple[int, int] | None:
    """The API pictures just before and at/after `at`, when close enough."""
    i = bisect_left(times, at)
    if i == 0 or i >= len(times):
        return None
    t0, t1 = times[i - 1], times[i]
    if t1 - t0 > MAX_INTERVAL_H * 3600:
        return None
    return t0, t1


def _scan_rows(conn, scan_id: str) -> tuple[set, set]:
    ids, prices = set(), set()
    for item, unit, auction in conn.execute(
            "SELECT item_id, unit_price, auction_id FROM addon_auctions WHERE scan_id = ?",
            (scan_id,)):
        prices.add((item, unit))
        if auction is not None:
            ids.add(auction)
    return ids, prices


_NEW: dict = {}   # (region, house, t1) -> rows, for the scans of one pass


def _new_at(conn, region: str, house: int, t1: int) -> list:
    """(auction, item, unit price) of the auctions first seen at the picture
    t1: still listed, or ended within a day (no listing lasts longer)."""
    key = (region, house, t1)
    if key in _NEW:
        return _NEW[key]
    if len(_NEW) > 8:
        _NEW.clear()
    rows = conn.execute(
        "SELECT auction_id, item_id, unit_price FROM auctions INDEXED BY ix_auctions_open_item"
        " WHERE region=? AND house_id=? AND ended_at IS NULL AND first_seen = ?"
        " AND unit_price IS NOT NULL", (region, house, t1)).fetchall()
    rows += conn.execute(
        "SELECT auction_id, item_id, unit_price FROM auctions INDEXED BY ix_auctions_ended"
        " WHERE region=? AND house_id=? AND ended_at >= ? AND ended_at <= ? AND first_seen = ?"
        " AND unit_price IS NOT NULL", (region, house, t1, t1 + 26 * 3600, t1)).fetchall()
    _NEW[key] = rows
    return rows


def bounds_of_scan(conn, region: str, house: int, times: list[int], started: int,
                   finished: int, lag: float, ids: set, prices: set
                   ) -> tuple[list, dict]:
    """(bounds rows, counts) for one scan: rows (auction, posted_by, alive_to,
    gone_by); counts of what was found and the scan's own delay sample."""
    counts = {"alive": 0, "gone": 0, "posted": 0, "new_in": 0, "new_out": 0}
    rows: list = []
    # the delay this scan shows, on the API pictures around its raw time
    raw = bracket(times, started)
    if raw:
        t0, t1 = raw
        for auction, item, unit in _new_at(conn, region, house, t1):
            if auction in ids:
                counts["new_in"] += 1
            elif (item, unit) not in prices:
                counts["new_out"] += 1
        counts["lag"] = scan_lag(counts["new_in"], counts["new_out"], t0, t1, started)
    alive_at, gone_at = started + lag, finished + lag   # on the API's clock
    br = bracket(times, alive_at)
    if not br:
        return rows, counts
    t0, t1 = br
    rows_t = conn.execute(
        "SELECT auction_id, item_id, unit_price, first_seen FROM auctions INDEXED BY"
        " ix_auctions_ended WHERE region=? AND house_id=? AND ended_at = ? AND last_seen = ?"
        " AND outcome = 'unknown' AND unit_price IS NOT NULL", (region, house, t1, t0)).fetchall()
    rows_t += [(a, i, u, t1) for a, i, u in _new_at(conn, region, house, t1)]
    for auction, item, unit, first in rows_t:
        if first == t1:
            if auction in ids:
                rows.append((auction, int(alive_at), None, None))
                counts["posted"] += 1
            continue
        if auction in ids:
            rows.append((auction, None, int(alive_at), None))
            counts["alive"] += 1
        elif (item, unit) not in prices and gone_at < t1:
            rows.append((auction, None, None, int(gone_at)))
            counts["gone"] += 1
    return rows, counts


def refine(conn, now: int | None = None) -> int:
    """Uses the in-game scans not used yet (matched with the API, so their
    house is known) and recomputes the sale chance of the unknown auctions
    they time. Returns the auctions whose chance changed (the daily sums
    must then be added up again)."""
    from .history import write_tx
    if not INGAME_TIMING:
        return 0
    try:
        done_to = int(_meta(conn, DONE_KEY) or 0)
        scans = conn.execute(
            "SELECT scan_id, region, api_house_id, started_at, COALESCE(finished_at,"
            " started_at) FROM addon_scans WHERE status = 'complete' AND api_final = 1"
            " AND api_house_id IS NOT NULL AND started_at > ? ORDER BY started_at",
            (done_to,)).fetchall()
    except sqlite3.OperationalError:
        return 0
    if not scans:
        return _apply(conn)
    with write_tx(conn):
        conn.execute(BOUNDS_SQL)
    times_of: dict = {}
    try:
        lags = json.loads(_meta(conn, LAG_KEY) or "[]")
    except ValueError:
        lags = []
    totals = {"scans": 0, "alive": 0, "gone": 0, "posted": 0}
    for scan_id, region, house, started, finished in scans:
        key = (region, house)
        if key not in times_of:
            times_of[key] = [t for (t,) in conn.execute(
                "SELECT taken_at FROM snapshots WHERE region=? AND house_id=? ORDER BY 1",
                key)]
        ids, prices = _scan_rows(conn, scan_id)
        rows, counts = bounds_of_scan(conn, region, house, times_of[key], started, finished,
                                      lag_seconds(conn), ids, prices)
        with write_tx(conn):
            if counts.get("lag") is not None:
                lags = (lags + [counts["lag"]])[-50:]
                conn.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)",
                             (LAG_KEY, json.dumps([round(x) for x in lags])))
            conn.executemany(
                "INSERT INTO auction_bounds (region, house_id, auction_id, posted_by,"
                " alive_to, gone_by) VALUES (?,?,?,?,?,?) ON CONFLICT DO UPDATE SET"
                " posted_by = MIN(COALESCE(posted_by, excluded.posted_by),"
                "  COALESCE(excluded.posted_by, posted_by)),"
                " alive_to = MAX(COALESCE(alive_to, excluded.alive_to),"
                "  COALESCE(excluded.alive_to, alive_to)),"
                " gone_by = MIN(COALESCE(gone_by, excluded.gone_by),"
                "  COALESCE(excluded.gone_by, gone_by)), applied = 0",
                [(region, house, *r) for r in rows])
            conn.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (DONE_KEY, str(started)))
        totals["scans"] += 1
        for k in ("alive", "gone", "posted"):
            totals[k] += counts.get(k, 0)
    _NEW.clear()
    changed = _apply(conn)
    totals["changed"] = changed
    totals["lag_minutes"] = round(lag_seconds(conn) / 60, 1)
    with write_tx(conn):
        conn.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (STATS_KEY, json.dumps(totals)))
    log.info("In-game timing: %s", totals)
    return changed


def _apply(conn) -> int:
    """The sale chance of the ended unknown auctions with new bounds; the
    bounds of every ended auction are then dropped."""
    from .history import write_tx
    try:
        rows = conn.execute(
            "SELECT b.region, b.house_id, b.auction_id, b.posted_by, b.alive_to, b.gone_by,"
            " a.posted_after, a.first_seen, a.last_seen, a.ended_at, a.listed_h, a.p_sold,"
            " a.outcome FROM auction_bounds b JOIN auctions a ON a.region = b.region"
            " AND a.house_id = b.house_id AND a.auction_id = b.auction_id"
            " WHERE b.applied = 0 AND a.ended_at IS NOT NULL").fetchall()
    except sqlite3.OperationalError:
        return 0
    updates, done = [], []
    for (region, house, auction, posted_by, alive_to, gone_by, posted_after, first, last,
         ended, hours, old, outcome) in rows:
        done.append((region, house, auction))
        if outcome != "unknown" or not saleclock.EXACT_CLOCK:
            continue
        p = saleclock.p_sold(posted_after, min(first, posted_by or first), hours,
                             max(last, alive_to or last), min(ended, gone_by or ended))
        if p is not None and (old is None or abs(p - old) > 1e-6):
            updates.append((p, region, house, auction))
    if done:
        with write_tx(conn):
            conn.executemany("UPDATE auctions SET p_sold=? WHERE region=? AND house_id=?"
                             " AND auction_id=?", updates)
            # folded into the sale chance: the bounds are not needed any more
            conn.executemany("DELETE FROM auction_bounds WHERE region=? AND house_id=?"
                             " AND auction_id=?", done)
    return len(updates)


def stats(conn) -> dict:
    """What the last pass found (Maintenance > Checks of the method)."""
    try:
        return json.loads(_meta(conn, STATS_KEY) or "{}")
    except ValueError:
        return {}
