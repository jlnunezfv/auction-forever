"""Transactions on the database and the job markers kept in meta.

* begin_write / write_tx: a write that holds history.db's write lock from
  its start (downloads, addon imports, maintenance);
* stats_tx: a write of computed tables only (stats.db, the statistics job);
* addon_tx: a write of in-game and your own data only (addon.db: the addon
  import, the selling addon's data, crafting, your lists);
* the pending hours of the statistics and the new results of your own
  auctions (statsjob.py reads and clears them).

history.py imports everything here, so `from .history import write_tx`
keeps working.
"""

from __future__ import annotations

import json
import sqlite3
import time
from contextlib import contextmanager

from . import dbfiles, perflog


def begin_write(conn: sqlite3.Connection) -> None:
    """Start a transaction holding history.db's write lock from its start.

    BEGIN IMMEDIATE would take the write lock of every attached file, so
    with stats.db and addon.db attached (dbfiles.py) a download would wait
    for the statistics job and the addon import. Instead a write that
    changes nothing takes history.db's lock alone; the other files' locks are
    taken only if the transaction writes there."""
    started = time.monotonic()
    if not dbfiles.any_attached(conn):
        conn.execute("BEGIN IMMEDIATE")
    else:
        conn.execute("BEGIN")
        try:
            conn.execute("DELETE FROM main.meta WHERE key = ' takes the write lock'")
        except BaseException:
            conn.rollback()
            raise
    perflog.waited(time.monotonic() - started)  # the job's lock wait (Download status)


@contextmanager
def write_tx(conn: sqlite3.Connection):
    """One write transaction that takes the database write lock at its
    start (BEGIN IMMEDIATE), waiting for another process's write to end.

    Read-then-write work inside it sees no other writer's changes between
    its reads and its writes. Not nestable: a transaction left open on the
    connection (an implicit one) is committed first.
    """
    if conn.in_transaction:
        conn.commit()
    begin_write(conn)
    try:
        yield conn
    except BaseException:
        conn.rollback()
        raise
    conn.commit()


@contextmanager
def _part_tx(conn: sqlite3.Connection, part: str):
    """A write transaction holding only the write lock of the split file
    `part` (taken at its start). Without that file attached it is write_tx."""
    if not dbfiles.attached(conn, part):
        with write_tx(conn) as tx:
            yield tx
        return
    if conn.in_transaction:
        conn.commit()
    started = time.monotonic()
    conn.execute("BEGIN DEFERRED")
    table, column = dbfiles.LOCK_TABLE[part]
    try:
        conn.execute(f"DELETE FROM {part}.{table} WHERE {column} = ' takes the write lock'")
    except sqlite3.OperationalError as exc:
        if "no such table" not in str(exc):
            conn.rollback()
            raise
    perflog.waited(time.monotonic() - started)
    try:
        yield conn
    except BaseException:
        conn.rollback()
        raise
    conn.commit()


@contextmanager
def stats_tx(conn: sqlite3.Connection):
    """A write transaction that only writes computed tables (and reads
    anything). With the database split (dbfiles.py) it takes only stats.db's
    write lock, at its first write: downloads and addon imports keep writing
    history.db meanwhile, and its reads see history.db as it was at the first
    read (one consistent snapshot, WAL). Without the split it is write_tx.

    stats.db's write lock is taken at the start, by a write that changes
    nothing, before anything is read. Other processes take it too for a
    moment (a transaction begun with BEGIN IMMEDIATE, such as Python's
    implicit ones on history.py's connections, locks every attached file).
    Taken later, after a read, SQLite cannot wait for it: it fails at once
    with "database is locked" (this ended statistics runs right when a
    download finished). Taken first, it waits up to BUSY_SECONDS.
    """
    with _part_tx(conn, "stats") as tx:
        yield tx


@contextmanager
def addon_tx(conn: sqlite3.Connection):
    """A write transaction that only writes the tables of addon.db (and
    reads anything), holding only addon.db's write lock: a download keeps
    writing history.db meanwhile (see stats_tx). Without addon.db attached
    (a database not split yet) it is write_tx."""
    with _part_tx(conn, "addon") as tx:
        yield tx


STATS_PENDING_KEY = "stats_pending"
OWN_RESULTS_KEY = "own_results_new"  # new results of your own auctions to calibrate with


def mark_own_results(conn: sqlite3.Connection, count: int) -> None:
    """New results of the user's own auctions were imported (in the
    caller's transaction): the statistics job recalibrates with them."""
    row = conn.execute("SELECT value FROM meta WHERE key=?", (OWN_RESULTS_KEY,)).fetchone()
    total = (int(row[0]) if row and str(row[0]).isdigit() else 0) + int(count)
    conn.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (OWN_RESULTS_KEY, str(total)))


def own_results_new(conn: sqlite3.Connection) -> int:
    row = conn.execute("SELECT value FROM meta WHERE key=?", (OWN_RESULTS_KEY,)).fetchone()
    return int(row[0]) if row and str(row[0]).isdigit() else 0


def stats_pending(conn: sqlite3.Connection) -> dict | None:
    """{"gen": n, "hours": {region: [hour, ...]}} of the saved scans whose
    statistics were not computed yet, or None."""

    row = conn.execute("SELECT value FROM meta WHERE key=?", (STATS_PENDING_KEY,)).fetchone()
    if not row:
        return None
    try:
        value = json.loads(row[0])
        return {"gen": int(value.get("gen", 0)),
                "hours": {str(r): sorted({int(h) for h in hs})
                          for r, hs in (value.get("hours") or {}).items()}}
    except (ValueError, TypeError, AttributeError):
        return {"gen": 0, "hours": {}}


def mark_stats_pending(conn: sqlite3.Connection, region: str, hours) -> None:
    """Add hours to the pending statistics (in the caller's transaction)."""

    pending = stats_pending(conn) or {"gen": 0, "hours": {}}
    known = set(pending["hours"].get(region, []))
    known.update(int(h) for h in hours)
    pending["hours"][region] = sorted(known)
    pending["gen"] += 1
    conn.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)",
                 (STATS_PENDING_KEY, json.dumps(pending)))


def consume_stats_pending(conn: sqlite3.Connection, done: dict) -> dict | None:
    """Clear the pending statistics after a run that computed `done` (as
    read when it started), in the caller's transaction. When a download
    marked more hours meanwhile (another generation), everything pending
    stays for the next run: an hour can get a newer scan, and combining an
    hour again is cheap. Returns what is still pending (or None)."""
    now = stats_pending(conn)
    if now is None or now["gen"] == done["gen"]:
        conn.execute("DELETE FROM meta WHERE key=?", (STATS_PENDING_KEY,))
        return None
    return now
