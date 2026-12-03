"""Cancellations (Formulas & methodology 4.2): was an auction that ended
early bought, or taken back by its seller to post it again (relist) or
because a cheaper one appeared (undercut)? kpis.py imports these names, so
`kpis.reclassify_auctions` keeps working; the setting UNDERCUT is read from
kpis (tuning.py writes it there)."""

from __future__ import annotations

import logging
import math
import sqlite3
from bisect import bisect_right

from . import kpis

log = logging.getLogger(__name__)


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


def _signals(rows: list[tuple]) -> dict[int, str]:
    """Cancellation checks (4.2) of the 'sold' auctions of one item and suffix.

    rows: (auction_id, price, start_quantity, quantity, first_seen, last_seen,
    ended_at, outcome). Returns {auction_id: 'relist' / 'undercut' / ''}.
    Used for auctions that ended before the checks were done at download time.
    """
    out: dict[int, str] = {}
    posted: dict[tuple, int] = {}
    for r in rows:
        key = (r[4], r[2])
        if key not in posted or r[1] < posted[key]:
            posted[key] = r[1]
    queries = []
    for r in rows:
        if r[7] != "sold" or r[6] is None:
            continue
        p = posted.get((r[6], r[3]))
        if p is not None and p <= r[1]:
            out[r[0]] = "relist"
        else:
            queries.append(r)
    if not queries:
        return out
    ends = sorted({r[6] for r in rows if r[6] is not None})
    m = len(ends) + 1

    def rev_pos(end):  # position counted from the latest end (still listed = 0)
        k = len(ends) if end is None else bisect_right(ends, end) - 1
        return m - 1 - k

    tree = _MinTree(m)
    bs = sorted(rows, key=lambda r: r[4])
    j = 0
    for d in sorted(queries, key=lambda r: r[5]):
        # listings first seen by d's last scan, still there after d ended
        while j < len(bs) and bs[j][4] <= d[5]:
            tree.insert(rev_pos(bs[j][6]), bs[j][1])
            j += 1
        count = m - 1 - (bisect_right(ends, d[6]) - 1)
        out[d[0]] = "undercut" if tree.prefix_min(count) <= d[1] * kpis.UNDERCUT else ""
    return out


# Set once a default pass has checked every stored auction. Downloads check
# each auction when it ends (history.record), so no unchecked auction can
# appear afterwards and the next passes would only read the whole auctions
# table (12 GB: about 5 minutes of every statistics run) to find nothing.
BACKFILL_KEY = "cancel_backfill_done"


def _backfill_done(conn: sqlite3.Connection) -> bool:
    try:
        return conn.execute("SELECT 1 FROM meta WHERE key=?", (BACKFILL_KEY,)
                            ).fetchone() is not None
    except sqlite3.OperationalError:
        return False


_TODO = ("ended_at IS NOT NULL AND (outcome_reason IS NULL OR (outcome = 'sold'"
         " AND cancel_signal IS NULL AND unit_price IS NOT NULL))")


def reclassify_auctions(conn: sqlite3.Connection, everything: bool = False,
                        progress=None) -> int:
    """Cancellation checks and reasoning for stored auctions.

    By default only auctions saved before the checks were done at download
    time (cancel_signal or outcome_reason still empty), and only until one
    such pass has run (BACKFILL_KEY). everything=True
    (the "Unify by faction" button) checks every stored auction again.
    Reads one house at a time, a few hundred items at a time. Returns the
    auctions updated. progress(done, total) is called per house.
    """
    from .history import outcome_reason, write_tx
    if not everything and _backfill_done(conn):
        return 0
    where = "ended_at IS NOT NULL" if everything else _TODO
    houses = conn.execute(f"SELECT DISTINCT region, house_id FROM auctions WHERE {where}"
                          ).fetchall()
    updated = 0
    for n, (region, house_id) in enumerate(houses, 1):
        if progress:
            progress(n - 1, len(houses))
        items = [r[0] for r in conn.execute(
            f"SELECT DISTINCT item_id FROM auctions WHERE region=? AND house_id=? AND {where}",
            (region, house_id))]
        for i in range(0, len(items), 300):
            batch = items[i:i + 300]
            with write_tx(conn):  # read and update with no download in between
                updated += _reclassify_batch(conn, region, house_id, batch, where,
                                             everything, outcome_reason)
    if progress and houses:
        progress(len(houses), len(houses))
    if not everything:
        with write_tx(conn):
            conn.execute("INSERT OR REPLACE INTO meta VALUES (?, '1')", (BACKFILL_KEY,))
    if updated:
        log.info("Checked %d stored auction(s) for cancellations and reasons", updated)
    return updated


def _reclassify_batch(conn, region, house_id, batch, where, everything,
                      outcome_reason) -> int:
    """Check one batch of items (inside reclassify_auctions' transaction)."""
    groups: dict[tuple, list] = {}
    for item, sfx, *r in conn.execute(
            "SELECT item_id, COALESCE(suffix, ''), auction_id, unit_price,"
            " start_quantity, quantity, first_seen, last_seen, ended_at, outcome,"
            " time_left, cancel_signal, outcome_reason FROM auctions INDEXED BY ix_auctions_item"
            f" WHERE region=? AND house_id=? AND item_id IN ({','.join('?' * len(batch))})",
            (region, house_id, *batch)).fetchall():
        groups.setdefault((item, sfx), []).append(r)
    updates = []
    for rows in groups.values():
        signals = _signals([tuple(r[:8]) for r in rows if r[1] is not None])
        for (aid, price, _sq, _q, _fs, last, end, outcome, time_left, old_sig,
             reason) in rows:
            if end is None:
                continue
            checkable = outcome == "sold" and price is not None
            if everything:
                sig = signals.get(aid) if checkable else None
            elif old_sig is not None or not checkable:
                sig = old_sig
            else:
                sig = signals.get(aid)
            if not everything and reason is not None and sig == old_sig:
                continue
            text = outcome_reason(outcome, time_left, (end - last) / 3600, sig)
            if sig != old_sig or text != reason:
                updates.append((sig, text, region, house_id, aid))
    conn.executemany("UPDATE auctions SET cancel_signal=?, outcome_reason=?"
                     " WHERE region=? AND house_id=? AND auction_id=?", updates)
    return len(updates)


def explain_auction(a: dict) -> list[str]:
    """Why an auction got its result, one step per line (detail window)."""
    from .history import cancel_reason, outcome_reason
    if not a.get("ended_at"):
        return ["Still listed: no result yet."]
    gap_h = (a["ended_at"] - a["last_seen"]) / 3600
    signal = a.get("cancel_signal")
    stored = a.get("outcome_reason")
    lines = (stored or outcome_reason(a["outcome"], a["time_left"], gap_h, signal)).split("\n")
    if stored and a["outcome"] == "sold" and signal is not None and not any(
            line.startswith(("Re-posted", "Cheaper listing", "No sign")) for line in lines):
        lines += cancel_reason(signal)  # checked later by the backfill
    if a["outcome"] == "sold" and signal is None and a["unit_price"] is not None:
        lines.append("Not checked for cancellation yet (it ended before this version);"
                     " the next statistics calculation checks it.")
    left = a["quantity"]
    if a["outcome"] == "sold" and a["sold_quantity"] > left:
        lines.append(f"Before it disappeared, {a['sold_quantity'] - left:,} unit(s) were bought"
                     " (its quantity went down between scans).")
    elif a["outcome"] != "sold" and a["sold_quantity"]:
        lines.append(f"Before that, {a['sold_quantity']:,} unit(s) were bought (its quantity"
                     " went down between scans); those count as sold.")
    return lines
