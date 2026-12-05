"""Compute aside, then publish at once.

The statistics take minutes on a big database. Computed in place, the
window would see half-new statistics for minutes, and the write lock would
be held all that time. Instead the computation runs in a sandbox:

* a scratch database file (data/work/stats-work.db) is the sandbox's main
  database; history.db is attached to it READ-ONLY as "h", stats.db
  (the computed data, dbfiles.py) READ-ONLY as "hs" and addon.db (the
  in-game and your own data) READ-ONLY as "ha";
* the tables the statistics write (SHADOW_TABLES) are copied into the
  scratch file. SQLite looks unqualified table names up in temp, then main,
  then the attached databases: the existing statistics code reads and
  writes the copies without a change, and reads everything else (scans,
  auctions...) from history.db. A write to any other table fails (read
  only), so nothing can be changed in place by mistake;
* everything is read in ONE read transaction: one consistent picture of
  history.db, whatever the downloads and the addon import write meanwhile
  (WAL mode keeps that picture for the reader);
* publish() then replaces the real tables with the copies in one short
  write transaction. The window reads either the old statistics or the new
  ones, never a mix.

The statistics job is the only writer of the shadow tables, so nothing
written to them meanwhile is lost by the replacement.
"""

from __future__ import annotations

import logging
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

from . import background, dbfiles, perflog

log = logging.getLogger(__name__)

# What the statistics computation writes (kpis.compute + analysis.market_v2
# + ownresults.correct). Everything else it only reads.
SHADOW_TABLES = ("item_kpis", "kpi_calibration", "kpi_calib_cases", "kpi_recal",
                 "kpi_own_offsets", "kpi_checks")


uri = dbfiles.uri


class SandboxConnection(sqlite3.Connection):
    """While `hold` is set, commit() and `with conn:` do not end the read
    transaction: the whole computation sees the same picture of history.db."""

    hold = False
    sandbox_tables: tuple = ()
    scratch_path: Path = Path()

    def commit(self):
        if not self.hold:
            super().commit()

    def __exit__(self, exc_type, exc, tb):
        if self.hold:
            return False  # an error ends the sandbox anyway
        return super().__exit__(exc_type, exc, tb)


def _remove(path: Path) -> None:
    for p in (path, path.with_name(path.name + "-journal"),
              path.with_name(path.name + "-wal"), path.with_name(path.name + "-shm")):
        try:
            p.unlink()
        except FileNotFoundError:
            pass


def _columns(conn, schema: str, table: str) -> list[str]:
    return [r[1] for r in conn.execute(f"PRAGMA {schema}.table_info({table})")]


@contextmanager
def open_sandbox(db_path: Path, work_dir: Path, tables=SHADOW_TABLES):
    """Yields a connection that reads history.db as it is now and writes the
    shadow copies. Nothing reaches history.db until publish()."""
    work_dir.mkdir(parents=True, exist_ok=True)
    scratch = work_dir / "stats-work.db"
    _remove(scratch)
    conn = sqlite3.connect(uri(scratch), uri=True, factory=SandboxConnection,
                           timeout=background.BUSY_SECONDS, check_same_thread=False)
    try:
        conn.execute("PRAGMA journal_mode=OFF")  # a scratch file: rebuilt if lost
        conn.execute("PRAGMA synchronous=OFF")
        conn.execute("PRAGMA cache_size=-131072")
        conn.execute("PRAGMA temp_store=MEMORY")
        conn.execute("ATTACH DATABASE ? AS h", (uri(db_path, "ro"),))
        schemas = ["h"]
        if dbfiles.is_split(conn, "h") and dbfiles.attach(conn, db_path, readonly=True,
                                                          name="hs"):
            schemas.append("hs")
        if dbfiles.is_split(conn, "h", "addon"):  # your own results, the in-game sellers
            dbfiles.attach(conn, db_path, readonly=True, name="ha", part="addon")
        conn.execute("BEGIN")  # one read transaction: one picture of the database
        conn.hold = True
        where: dict[str, str] = {}  # table -> the schema it is read from (h when in both)
        ddl = []
        for schema in schemas:
            for kind, name, tbl, sql in conn.execute(
                    f"SELECT type, name, tbl_name, sql FROM {schema}.sqlite_master"
                    f" WHERE tbl_name IN ({','.join('?' * len(tables))}) AND sql IS NOT NULL",
                    list(tables)).fetchall():
                if where.setdefault(tbl, schema) == schema:
                    ddl.append((kind, name, sql))
        missing = set(tables) - set(where)
        if missing:
            raise RuntimeError(f"the database has no table {', '.join(sorted(missing))}")
        for _kind, _name, sql in sorted(ddl, key=lambda d: d[0] == "index"):
            conn.execute(sql)  # unqualified: created in the scratch file
        for table in tables:
            cols = ", ".join(_columns(conn, "main", table))
            conn.execute(f"INSERT INTO main.{table} ({cols}) SELECT {cols}"
                         f" FROM {where[table]}.{table}")
        conn.sandbox_tables = tuple(tables)
        conn.scratch_path = scratch
        yield conn
    finally:
        conn.hold = False
        try:
            conn.rollback()
            conn.close()
        except sqlite3.Error:
            pass
        _remove(scratch)


def publish(sandbox: SandboxConnection, db_path: Path, before_commit=None) -> dict:
    """Replace the real tables with the sandbox's copies, in one write
    transaction (on history.db, with stats.db attached when split: the
    tables are replaced where they are). before_commit(conn) runs inside it.
    Returns {table: rows}."""
    sandbox.hold = False
    sandbox.commit()  # the copies are complete on disk; the read picture ends
    started = time.monotonic()
    conn = sqlite3.connect(uri(db_path), uri=True, timeout=background.BUSY_SECONDS,
                           isolation_level=None)
    rows = {}
    try:
        if dbfiles.is_split(conn):
            dbfiles.attach(conn, db_path)
        conn.execute("ATTACH DATABASE ? AS s", (uri(sandbox.scratch_path, "ro"),))
        waiting = time.monotonic()
        conn.execute("BEGIN IMMEDIATE")
        perflog.waited(time.monotonic() - waiting)
        try:
            for table in sandbox.sandbox_tables:
                target = dbfiles.schema_of(conn, table)
                cols = [c for c in _columns(conn, target, table)
                        if c in set(_columns(conn, "s", table))]
                names = ", ".join(cols)
                conn.execute(f"DELETE FROM {target}.{table}")
                conn.execute(f"INSERT INTO {target}.{table} ({names})"
                             f" SELECT {names} FROM s.{table}")
                rows[table] = conn.execute(f"SELECT COUNT(*) FROM {target}.{table}").fetchone()[0]
            if before_commit is not None:
                before_commit(conn)
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        conn.execute("DETACH DATABASE s")
    finally:
        conn.close()
    log.info("Statistics published in %.1f s (%s)", time.monotonic() - started,
             ", ".join(f"{t}: {n:,}" for t, n in rows.items()))
    return rows
