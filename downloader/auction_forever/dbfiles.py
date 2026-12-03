"""The database is two files: raw data and computed data.

history.db keeps what was downloaded or imported (scans, auctions, sales,
addon scans, your own results...). stats.db, next to it, keeps what is
computed from it (STATS_TABLES: the selling statistics, their daily sums,
the calibration and the latest totals).

Every connection to history.db ATTACHes stats.db as "stats", so the code
reads and writes those tables by their plain names, as before (SQLite looks
a name up in main first, then in the attached databases).

Why two files:
* two write locks: the statistics job writes stats.db while a download
  writes history.db, side by side;
* the computed data can always be rebuilt from the raw data; backups,
  checks and compaction of each file are smaller.

A database made before this version is split once (split(), at start-up,
under the maintenance lock): a backup first, then the tables are copied to
stats.db, then removed from history.db in one transaction. Stopped half way,
history.db still has every table (it wins over the half copy, which is
made again at the next start).
"""

from __future__ import annotations

import logging
import re
import sqlite3
import time
from pathlib import Path
from urllib.parse import quote

log = logging.getLogger(__name__)

STATS_FILE = "stats.db"
SPLIT_KEY = "stats_split"
WAL_LIMIT = 64 * 1024 * 1024  # bytes: journal_size_limit of history.db and stats.db
# Computed from the raw data and used by no view of history.db (a view can
# only use tables of its own file).
STATS_TABLES = (
    "item_kpis", "kpi_calibration", "kpi_calib_cases", "kpi_recal", "kpi_own_offsets",
    "kpi_rollup_state", "kpi_daily", "kpi_hours", "kpi_to_sell", "kpi_listed", "kpi_posted",
    "kpi_stacks", "kpi_price_daily", "latest_item_totals", "latest_variant_totals", "latest_faction_totals",
    "latest_totals")


def stats_path(db_path) -> Path:
    return Path(db_path).with_name(STATS_FILE)


def uri(path, mode: str = "") -> str:
    text = "file:" + quote(Path(path).resolve().as_posix(), safe="/:")
    return text + (f"?mode={mode}" if mode else "")


def attached(conn: sqlite3.Connection, name: str = "stats") -> bool:
    return any(row[1] == name for row in conn.execute("PRAGMA database_list"))


def is_split(conn: sqlite3.Connection, schema: str = "main") -> bool:
    try:
        return conn.execute(f"SELECT 1 FROM {schema}.meta WHERE key=?",
                            (SPLIT_KEY,)).fetchone() is not None
    except sqlite3.OperationalError:  # no meta table yet
        return False


def attach(conn: sqlite3.Connection, db_path, readonly: bool = False,
           name: str = "stats") -> bool:
    """Attach stats.db (read-only connections: only when it exists; the
    connection must be opened with uri=True then). Returns True when attached."""
    if attached(conn, name):
        return True
    path = stats_path(db_path)
    if readonly:
        if not path.exists():
            return False
        conn.execute(f"ATTACH DATABASE ? AS {name}", (uri(path, "ro"),))
        return True
    conn.execute(f"ATTACH DATABASE ? AS {name}", (str(path),))
    conn.execute(f"PRAGMA {name}.journal_mode=WAL")
    conn.execute(f"PRAGMA {name}.synchronous=NORMAL")
    conn.execute(f"PRAGMA {name}.journal_size_limit={WAL_LIMIT}")
    return True


def connect(db_path, **kwargs) -> sqlite3.Connection:
    """A connection to history.db with stats.db attached once split."""
    conn = sqlite3.connect(db_path, **kwargs)
    try:
        if is_split(conn):
            attach(conn, db_path)
    except sqlite3.Error:
        conn.close()
        raise
    return conn


def connect_ro(db_path, timeout: float = 30, **kwargs) -> sqlite3.Connection:
    """A read-only connection to history.db with stats.db attached (once split)."""
    conn = sqlite3.connect(uri(db_path, "ro"), uri=True, timeout=timeout, **kwargs)
    try:
        if is_split(conn):
            attach(conn, db_path, readonly=True)
    except sqlite3.Error:
        conn.close()
        raise
    return conn


_CREATE_TABLE = re.compile(r"CREATE TABLE IF NOT EXISTS (\w+)", re.I)
_CREATE_INDEX = re.compile(r"CREATE (UNIQUE )?INDEX IF NOT EXISTS (\w+) ON (\w+)", re.I)


def schema_script(script: str, split: bool) -> str:
    """The CREATE statements of `script` with the STATS_TABLES (and their
    indexes) in stats.db when the database is split."""
    if not split:
        return script

    def table(m):
        name = m.group(1)
        return f"CREATE TABLE IF NOT EXISTS stats.{name}" if name in STATS_TABLES else m.group(0)

    def index(m):
        unique, name, on = m.group(1) or "", m.group(2), m.group(3)
        if on in STATS_TABLES:
            return f"CREATE {unique}INDEX IF NOT EXISTS stats.{name} ON {on}"
        return m.group(0)

    return _CREATE_INDEX.sub(index, _CREATE_TABLE.sub(table, script))


def schema_of(conn: sqlite3.Connection, table: str) -> str:
    """'main' or 'stats': where `table` is (main when in both, as SQLite reads it)."""
    if conn.execute("SELECT 1 FROM main.sqlite_master WHERE type='table' AND name=?",
                    (table,)).fetchone():
        return "main"
    if attached(conn) and conn.execute(
            "SELECT 1 FROM stats.sqlite_master WHERE type='table' AND name=?",
            (table,)).fetchone():
        return "stats"
    return "main"


def needs_split(db_path) -> bool:
    """True for a history.db made before the split (it has the tables)."""
    db_path = Path(db_path)
    if not db_path.exists():
        return False
    conn = sqlite3.connect(uri(db_path, "ro"), uri=True, timeout=60)
    try:
        if is_split(conn):
            return False
        return conn.execute(
            f"SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name IN"
            f" ({','.join('?' * len(STATS_TABLES))})", STATS_TABLES).fetchone()[0] > 0
    finally:
        conn.close()


def split(db_path, progress=None, busy_seconds: float = 600) -> int:
    """Move the STATS_TABLES of an old history.db to stats.db (see the module
    text; make a backup first). Returns the rows copied. Run it alone (no
    other job using the database)."""
    progress = progress or (lambda *_a: None)
    db_path = Path(db_path)
    started = time.monotonic()
    conn = sqlite3.connect(db_path, timeout=busy_seconds, isolation_level=None)
    try:
        if is_split(conn):
            return 0
        target = stats_path(db_path)
        for suffix in ("", "-wal", "-shm", "-journal"):  # a half copy from before
            Path(str(target) + suffix).unlink(missing_ok=True)
        attach(conn, db_path)
        # No journal while copying: a stopped copy is deleted anyway, and the
        # rows are written once instead of twice (journal, then the file).
        conn.execute("PRAGMA stats.journal_mode=OFF")
        tables = [r[0] for r in conn.execute(
            f"SELECT name FROM main.sqlite_master WHERE type='table' AND name IN"
            f" ({','.join('?' * len(STATS_TABLES))})", STATS_TABLES)]
        counts = {t: conn.execute(f"SELECT COUNT(*) FROM main.{t}").fetchone()[0]
                  for t in tables}
        total = sum(counts.values()) or 1
        done = 0
        # 1. Copy into stats.db (history.db unchanged: it wins if stopped here).
        label = [""]
        last = [time.monotonic()]

        def written() -> int:  # every few seconds inside a long INSERT
            if time.monotonic() - last[0] >= 5:
                last[0] = time.monotonic()
                size = target.stat().st_size if target.exists() else 0
                progress(f"{label[0]}, {size / 1e9:,.2f} GB written", done, total)
            return 0

        conn.set_progress_handler(written, 100_000)
        try:
            conn.execute("BEGIN IMMEDIATE")
            try:
                for n, table in enumerate(tables, 1):
                    label[0] = (f"copying the computed data to stats.db: {table}"
                                f" ({counts[table]:,} rows, table {n} of {len(tables)})")
                    progress(label[0], done, total)
                    sql = conn.execute("SELECT sql FROM main.sqlite_master WHERE type='table'"
                                       " AND name=?", (table,)).fetchone()[0]
                    conn.execute(re.sub(r"^CREATE TABLE (IF NOT EXISTS )?(\"?)(\w+)\2",
                                        lambda m: f"CREATE TABLE stats.{m.group(3)}", sql,
                                        count=1))
                    for (isql,) in conn.execute(
                            "SELECT sql FROM main.sqlite_master WHERE type='index'"
                            " AND tbl_name=? AND sql IS NOT NULL", (table,)).fetchall():
                        conn.execute(re.sub(r"INDEX (IF NOT EXISTS )?(\w+)",
                                            lambda m: f"INDEX stats.{m.group(2)}", isql, count=1))
                    cols = ", ".join(r[1] for r in
                                     conn.execute(f"PRAGMA main.table_info({table})"))
                    conn.execute(f"INSERT INTO stats.{table} ({cols})"
                                 f" SELECT {cols} FROM main.{table}")
                    done += counts[table]
                conn.execute("COMMIT")
            finally:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                conn.set_progress_handler(None, 0)
            for table in tables:  # the copy is complete: check it
                if conn.execute(f"SELECT COUNT(*) FROM stats.{table}").fetchone()[0] \
                        != counts[table]:
                    raise RuntimeError(f"The copy of {table} to stats.db is not complete.")
            progress("checking stats.db", done, total)
            problem = conn.execute("PRAGMA stats.quick_check(1)").fetchone()[0]
            if problem != "ok":
                raise RuntimeError(f"The copy to stats.db is damaged ({problem}).")
            conn.execute("PRAGMA stats.journal_mode=WAL")
        except BaseException:
            try:
                conn.execute("DETACH DATABASE stats")
            except sqlite3.Error:
                pass
            for suffix in ("", "-wal", "-shm", "-journal"):  # the space back (disk full?)
                Path(str(target) + suffix).unlink(missing_ok=True)
            raise
        # 2. Remove them from history.db and mark the split, together.
        progress("removing the computed data from history.db", done, total)
        conn.execute("BEGIN IMMEDIATE")
        try:
            for table in tables:
                conn.execute(f"DROP TABLE main.{table}")
            conn.execute("INSERT OR REPLACE INTO main.meta VALUES (?, '1')", (SPLIT_KEY,))
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        conn.execute("PRAGMA main.wal_checkpoint(TRUNCATE)")
    finally:
        conn.close()
    log.info("Database split: %d computed tables (%s rows) moved to %s in %.0f s",
             len(tables), f"{done:,}", STATS_FILE, time.monotonic() - started)
    return done
