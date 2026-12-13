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
moment it shows. The scan measures that delay. Among the prices (item, unit
price) new at T1 (listed at T1 but by no auction at T0, so posted in the API
interval), the share already listed at s is

    f = (s - T0 + delay) / (T1 - T0)   =>   delay = f (T1 - T0) - (s - T0)

Prices, not auction ids: only about a quarter of the in-game rows match one
API auction, and which ones do depends on the other stacks at the same price,
so a share of matched ids moved with the matching and not with the time (it
even fell between two scans of the same hour). A price new at T1 is in the
scan or not, whatever the matching.

The median of the last LAG_SCANS scans (between 0 and 60 minutes) converts
the time of a scan to the API's clock (s + delay) before it is compared.
"""

from __future__ import annotations

import json
import logging
import sqlite3
import time
from bisect import bisect_left

from . import saleclock

log = logging.getLogger(__name__)

# Settings (tuning.py, tab "Calibration and my results")
INGAME_TIMING = True     # use the in-game scans to time the auctions
API_LAG_AUTO = True      # measure the delay of the API pictures with the in-game scans
API_LAG_MIN = 0.0        # delay used when it cannot be measured (minutes)
LAG_SCANS = 10           # in-game scans whose delays are combined (median)
MAX_INTERVAL_H = 2.0     # API pictures further apart: the scan is not used
WAIT_FINAL_H = 6.0       # a scan not matched for good yet holds back the later ones this long

DONE_KEY = "intrahour_done_to"     # meta: started_at of the last scan used
# meta: delays (seconds) of the last scans, newest last. "intrahour_lags" held
# the samples of the old id-based measure (2026-12): they are left unused.
LAG_KEY = "intrahour_lags_v2"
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


def measured_lag(conn) -> tuple[float | None, int]:
    """(median delay of the last LAG_SCANS samples in seconds, not clamped,
    or None without samples; number of samples)."""
    try:
        lags = json.loads(_meta(conn, LAG_KEY) or "[]")[-max(1, int(LAG_SCANS)):]
    except ValueError:
        lags = []
    if not lags:
        return None, 0
    lags = sorted(lags)
    mid = len(lags) // 2
    med = lags[mid] if len(lags) % 2 else (lags[mid - 1] + lags[mid]) / 2
    return float(med), len(lags)


def lag_seconds(conn) -> float:
    """The delay of the API pictures in use (seconds)."""
    if API_LAG_AUTO:
        med, _ = measured_lag(conn)
        if med is not None:
            return min(max(med, 0.0), 3600.0)
    return max(0.0, API_LAG_MIN) * 60


def scan_lag(new_in: int, new_out: int, t0: int, t1: int, s: int) -> float | None:
    """The API delay one scan shows (see the module text), or None with too
    few new prices to tell."""
    n = new_in + new_out
    if n < 50 or t1 <= t0:
        return None
    return new_in / n * (t1 - t0) - (s - t0)


def ready_scans(pending: list, now: int) -> tuple[list, int]:
    """The scans to use now, in time order, and how many wait. A scan is used
    once the API picture after it is in (api_final): its house and matches
    no longer change. The scans after one that still waits wait too (the
    pass remembers only the last scan it used), unless it waited more than
    WAIT_FINAL_H hours: then it never had an API picture near it and is
    left out."""
    ready = []
    for i, (scan_id, region, house, started, finished, final, *whole) in enumerate(pending):
        # review P0-14: a scan imported only in part waits like one without its
        # API picture (a later copy of the file may fill it), then is left out:
        # its missing rows would read as auctions gone
        if final and house is not None and (not whole or whole[0]):
            ready.append((scan_id, region, house, started, finished))
        elif now - started < WAIT_FINAL_H * 3600:
            return ready, len(pending) - i
    return ready, 0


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


_OLD: dict = {}   # (region, house, t0) -> prices listed at t0


def _prices_at(conn, region: str, house: int, t0: int) -> set:
    """(item, unit price) of every auction the picture t0 showed."""
    key = (region, house, t0)
    if key in _OLD:
        return _OLD[key]
    if len(_OLD) > 4:
        _OLD.clear()
    out = set(conn.execute(
        "SELECT item_id, unit_price FROM auctions INDEXED BY ix_auctions_ended"
        " WHERE region=? AND house_id=? AND ended_at IS NULL AND first_seen <= ?"
        " AND unit_price IS NOT NULL", (region, house, t0)))
    out.update(conn.execute(
        "SELECT item_id, unit_price FROM auctions INDEXED BY ix_auctions_ended"
        " WHERE region=? AND house_id=? AND ended_at > ? AND first_seen <= ? AND last_seen >= ?"
        " AND unit_price IS NOT NULL", (region, house, t0, t0, t0)))
    _OLD[key] = out
    return out


def lag_of_scan(conn, region: str, house: int, times: list[int], started: int,
                prices: set) -> float | None:
    """The delay one scan shows: the share of the prices new at T1 (no
    auction at that item and unit price at T0) that the scan already held."""
    raw = bracket(times, started)
    if not raw:
        return None
    t0, t1 = raw
    old = _prices_at(conn, region, house, t0)
    new = {(item, unit) for _, item, unit in _new_at(conn, region, house, t1)} - old
    new_in = len(new & prices)
    return scan_lag(new_in, len(new) - new_in, t0, t1, started)


def bounds_of_scan(conn, region: str, house: int, times: list[int], started: int,
                   finished: int, lag: float, ids: set, prices: set
                   ) -> tuple[list, dict]:
    """(bounds rows, counts) for one scan: rows (auction, posted_by, alive_to,
    gone_by); counts of what was found and the scan's own delay sample."""
    counts = {"alive": 0, "gone": 0, "posted": 0}
    rows: list = []
    # the delay this scan shows, on the API pictures around its raw time
    counts["lag"] = lag_of_scan(conn, region, house, times, started, prices)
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


def refine(conn, now: int | None = None, days: dict | None = None) -> int:
    """Uses the in-game scans not used yet (matched with the API, so their
    house is known) and recomputes the sale chance of the unknown auctions
    they time. Returns the auctions whose chance changed (the daily sums
    of their days must then be added up again: kpis.redo_rollup_days).
    `days`, when given, receives {(region, house_id): {day of their end}}."""
    from .history import write_tx
    if not INGAME_TIMING:
        return 0
    try:
        done_to = int(_meta(conn, DONE_KEY) or 0)
        pending = conn.execute(
            "SELECT scan_id, region, api_house_id, started_at, COALESCE(finished_at,"
            " started_at), api_final, import_state = 'complete' FROM addon_scans"
            " WHERE status = 'complete'"
            " AND started_at > ? ORDER BY started_at", (done_to,)).fetchall()
    except sqlite3.OperationalError:
        return 0
    scans, waiting = ready_scans(pending, int(now or time.time()))
    times_of: dict = {}
    if API_LAG_AUTO and _meta(conn, LAG_KEY) is None:
        _measure_past(conn, done_to, times_of)
    if not scans:
        return _apply(conn, days)
    with write_tx(conn):
        conn.execute(BOUNDS_SQL)
    try:
        lags = json.loads(_meta(conn, LAG_KEY) or "[]")
    except ValueError:
        lags = []
    totals = {"scans": 0, "alive": 0, "gone": 0, "posted": 0, "waiting": waiting}
    for scan_id, region, house, started, finished in scans:
        ids, prices = _scan_rows(conn, scan_id)
        times = _times(conn, times_of, region, house)
        rows, counts = bounds_of_scan(conn, region, house, times, started, finished,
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
    _OLD.clear()
    changed = _apply(conn, days)
    totals["changed"] = changed
    totals["lag_minutes"] = round(lag_seconds(conn) / 60, 1)
    med, n = measured_lag(conn)
    totals["lag_measured"] = None if med is None else round(med / 60, 1)
    totals["lag_samples"] = n
    try:
        totals["scans_total"] = conn.execute(
            "SELECT COUNT(*) FROM addon_scans WHERE status = 'complete' AND api_final = 1"
            " AND import_state = 'complete'"
            " AND api_house_id IS NOT NULL AND started_at <= ?",
            (int(_meta(conn, DONE_KEY) or 0),)).fetchone()[0]
    except sqlite3.OperationalError:
        pass
    with write_tx(conn):
        conn.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (STATS_KEY, json.dumps(totals)))
    log.info("In-game timing: %s", totals)
    return changed


def _times(conn, times_of: dict, region: str, house: int) -> list[int]:
    key = (region, house)
    if key not in times_of:
        times_of[key] = [t for (t,) in conn.execute(
            "SELECT taken_at FROM snapshots WHERE region=? AND house_id=? ORDER BY 1", key)]
    return times_of[key]


def _measure_past(conn, done_to: int, times_of: dict) -> None:
    """Measures the delay again on the last scans already used (once, when the
    measure changed), so the median does not start from nothing."""
    from .history import write_tx
    try:
        past = conn.execute(
            "SELECT scan_id, region, api_house_id, started_at FROM addon_scans"
            " WHERE status = 'complete' AND api_final = 1 AND api_house_id IS NOT NULL"
            " AND import_state = 'complete'"
            " AND started_at <= ? ORDER BY started_at DESC LIMIT ?",
            (done_to, max(1, int(LAG_SCANS)))).fetchall()
    except sqlite3.OperationalError:
        past = []
    lags = []
    for scan_id, region, house, started in reversed(past):
        _, prices = _scan_rows(conn, scan_id)
        lag = lag_of_scan(conn, region, house, _times(conn, times_of, region, house),
                          started, prices)
        if lag is not None:
            lags.append(lag)
    with write_tx(conn):
        conn.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)",
                     (LAG_KEY, json.dumps([round(x) for x in lags])))
    log.info("In-game timing: API delay measured again on %d past scans", len(lags))


def _apply(conn, days: dict | None = None) -> int:
    """The sale chance of the ended unknown auctions with new bounds; the
    bounds of every ended auction are then dropped. `days` receives the
    days (ended_at // 86400) of the changed auctions per house."""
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
            if days is not None:
                days.setdefault((region, house), set()).add(ended // 86400)
    if done:
        with write_tx(conn):
            conn.executemany("UPDATE auctions SET p_sold=? WHERE region=? AND house_id=?"
                             " AND auction_id=?", updates)
            # folded into the sale chance: the bounds are not needed any more
            conn.executemany("DELETE FROM auction_bounds WHERE region=? AND house_id=?"
                             " AND auction_id=?", done)
    return len(updates)


def stats(conn) -> dict:
    """What the last pass found (the Checks of the method page)."""
    try:
        return json.loads(_meta(conn, STATS_KEY) or "{}")
    except ValueError:
        return {}
