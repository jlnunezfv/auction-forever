"""The compact auctions table (database redesign of December 2026).

Until version 14 every stored auction carried a paragraph of English text
explaining its result (outcome_reason, about 380 bytes) and the item's
bonus IDs and other API fields as text, and an index sorted by last_seen
that moved at every download. On a real database that was 90 % of a
13.6 GB history.db. The compact table (schema.py) keeps the same facts in
about a fifth of the space:

* the explanation is written when it is shown (history.outcome_reason),
  from columns that are stored anyway; the auction that showed a
  cancellation is kept as a number (cancel_ref);
* the bonus IDs and other fields go to item_variants, one row per
  different pair, and the auction keeps its variant_id;
* ix_auctions_seen and ix_auctions_active are replaced by one index,
  ix_auctions_ended (region, house_id, ended_at, first_seen), written
  once per auction.

upgrade() rebuilds an old table inside the same file (Windows does not let a
file in use be renamed): the auctions are copied house by house in short
transactions into auctions_v2 (a stopped copy goes on from where it was at
the next start), counted, and only then, in one transaction, the old table
is dropped and the new one takes its name. The old rows are never changed
before that last step. give_space_back() then shrinks the file (VACUUM),
when there is room for it; otherwise the free space inside the file is
used by the next downloads, and it is tried again at the next start.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import sqlite3
import time
from pathlib import Path

from . import dbfiles

log = logging.getLogger(__name__)

NEW_TABLE = "auctions_v2"
VACUUM_KEY = "compact_vacuum_pending"   # meta: the file still has to be shrunk
BATCH = 50_000                          # auctions copied per transaction

# The compact table under its temporary name, and its indexes (made after the swap).
V2_TABLE_SQL = f"""
CREATE TABLE IF NOT EXISTS {NEW_TABLE} (
    region TEXT NOT NULL, house_id INTEGER NOT NULL, auction_id INTEGER NOT NULL,
    item_id INTEGER NOT NULL, unit_price INTEGER, start_quantity INTEGER NOT NULL,
    quantity INTEGER NOT NULL, sold_quantity INTEGER NOT NULL DEFAULT 0, time_left TEXT,
    first_seen INTEGER NOT NULL, last_seen INTEGER NOT NULL, ended_at INTEGER, outcome TEXT,
    suffix TEXT, variant_id INTEGER, cancel_signal TEXT, cancel_ref INTEGER,
    expires_lo INTEGER, listed_h INTEGER, posted_after INTEGER, p_sold REAL,
    PRIMARY KEY (region, house_id, auction_id)
) WITHOUT ROWID"""
VARIANTS_SQL = """
CREATE TABLE IF NOT EXISTS item_variants (
    variant_id INTEGER PRIMARY KEY, bonus_lists TEXT NOT NULL DEFAULT '',
    modifiers TEXT NOT NULL DEFAULT '', UNIQUE (bonus_lists, modifiers))"""
INDEX_SQL = (
    "CREATE INDEX IF NOT EXISTS ix_auctions_open_item ON auctions (region, house_id, item_id)"
    " WHERE ended_at IS NULL",
    "CREATE INDEX IF NOT EXISTS ix_auctions_item ON auctions"
    " (region, house_id, item_id, first_seen)",
    "CREATE INDEX IF NOT EXISTS ix_auctions_ended ON auctions"
    " (region, house_id, ended_at, first_seen)",
)
NEW_COLUMNS = ("region", "house_id", "auction_id", "item_id", "unit_price", "start_quantity",
               "quantity", "sold_quantity", "time_left", "first_seen", "last_seen", "ended_at",
               "outcome", "suffix", "variant_id", "cancel_signal", "cancel_ref")
_REF = re.compile(r"\(auction (\d+)\)")


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {r[1] for r in conn.execute(f"PRAGMA main.table_info({table})")}


def old_layout(conn: sqlite3.Connection) -> bool:
    """True while main.auctions is the old wide table."""
    return bool(_columns(conn, "auctions") & {"outcome_reason", "bonus_lists", "modifiers"})


def needs_upgrade(db_path) -> bool:
    db_path = Path(db_path)
    if not db_path.exists() or db_path.stat().st_size == 0:
        return False
    conn = sqlite3.connect(dbfiles.uri(db_path, "ro"), uri=True, timeout=60)
    try:
        return old_layout(conn)
    finally:
        conn.close()


def vacuum_pending(db_path) -> bool:
    db_path = Path(db_path)
    if not db_path.exists():
        return False
    conn = sqlite3.connect(dbfiles.uri(db_path, "ro"), uri=True, timeout=60)
    try:
        return conn.execute("SELECT 1 FROM meta WHERE key=?", (VACUUM_KEY,)).fetchone() \
            is not None
    except sqlite3.OperationalError:
        return False
    finally:
        conn.close()


class VariantIds:
    """(bonus_lists, modifiers) -> item_variants.variant_id, adding new pairs."""

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self.ids = {(b, m): v for v, b, m in
                    conn.execute("SELECT variant_id, bonus_lists, modifiers FROM item_variants")}

    def get(self, bonus_lists: str | None, modifiers: str | None) -> int | None:
        key = (bonus_lists or "", modifiers or "")
        if key == ("", ""):
            return None
        found = self.ids.get(key)
        if found is None:
            self.conn.execute("INSERT OR IGNORE INTO item_variants (bonus_lists, modifiers)"
                              " VALUES (?, ?)", key)
            found = self.conn.execute("SELECT variant_id FROM item_variants WHERE"
                                      " bonus_lists=? AND modifiers=?", key).fetchone()[0]
            self.ids[key] = found
        return found


def _houses(conn: sqlite3.Connection) -> list[tuple[str, int]]:
    return [tuple(r) for r in conn.execute(
        "SELECT region, house_id FROM snapshots GROUP BY 1, 2"
        " UNION SELECT region, house_id FROM houses ORDER BY 1, 2")]


def upgrade(db_path, progress=None, busy_seconds: float = 600) -> str:
    """Rebuild an old auctions table as the compact one (see the module text).
    Run it alone (maintenance lock). Returns what happened ("" = nothing to do)."""
    progress = progress or (lambda *_a: None)
    db_path = Path(db_path)
    from . import migrations
    migrations.require_complete("compact the database")
    if not needs_upgrade(db_path):
        return ""
    started = time.monotonic()
    conn = sqlite3.connect(db_path, timeout=busy_seconds, isolation_level=None)
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute(f"PRAGMA journal_size_limit={dbfiles.WAL_LIMIT}")
        conn.execute("PRAGMA cache_size=-131072")
        old_cols = _columns(conn, "auctions")
        conn.execute(V2_TABLE_SQL)
        conn.execute(VARIANTS_SQL)
        variants = VariantIds(conn)

        def col(name: str, default: str = "NULL") -> str:
            return name if name in old_cols else default

        select = (f"SELECT auction_id, item_id, unit_price, start_quantity, quantity,"
                  f" sold_quantity, time_left, first_seen, last_seen, ended_at, outcome,"
                  f" {col('suffix')}, {col('bonus_lists')}, {col('modifiers')},"
                  f" {col('cancel_signal')}, {col('outcome_reason')} FROM main.auctions"
                  f" WHERE region=? AND house_id=? AND auction_id > ?"
                  f" ORDER BY auction_id LIMIT {BATCH}")
        insert = (f"INSERT OR REPLACE INTO {NEW_TABLE} ({', '.join(NEW_COLUMNS)})"
                  f" VALUES ({', '.join('?' * len(NEW_COLUMNS))})")
        houses = _houses(conn)
        copied = 0
        for n, (region, house_id) in enumerate(houses, 1):
            last = conn.execute(f"SELECT MAX(auction_id) FROM {NEW_TABLE} WHERE region=?"
                                f" AND house_id=?", (region, house_id)).fetchone()[0]
            last = -1 if last is None else last
            while True:
                rows = conn.execute(select, (region, house_id, last)).fetchall()
                if not rows:
                    break
                out = []
                for (aid, item, price, sq, q, sold, tl, fs, ls, end, outcome, sfx, bonus,
                     mods, signal, reason) in rows:
                    ref = None
                    if reason and signal in ("relist", "undercut"):
                        m = _REF.search(reason)
                        ref = int(m.group(1)) if m else None
                    out.append((region, house_id, aid, item, price, sq, q, sold, tl, fs, ls,
                                end, outcome, sfx, variants.get(bonus, mods), signal, ref))
                conn.execute("BEGIN IMMEDIATE")
                try:
                    conn.executemany(insert, out)
                    conn.execute("COMMIT")
                except BaseException:
                    conn.execute("ROLLBACK")
                    raise
                last = rows[-1][0]
                copied += len(rows)
                progress(f"making the auctions table smaller: house {n} of {len(houses)}"
                         f" ({copied:,} auctions copied)", n - 1, len(houses))
        # Check before anything old is removed.
        progress("checking the copy", len(houses), len(houses))
        old = conn.execute("SELECT COUNT(*), COALESCE(SUM(sold_quantity), 0)"
                           " FROM main.auctions").fetchone()
        new = conn.execute(f"SELECT COUNT(*), COALESCE(SUM(sold_quantity), 0)"
                           f" FROM {NEW_TABLE}").fetchone()
        if tuple(old) != tuple(new):
            raise RuntimeError(f"The copy of the auctions is not complete ({new[0]:,} of"
                               f" {old[0]:,} auctions); the old table is kept.")
        progress("switching to the smaller auctions table and building its indexes"
                 " (a few minutes)", None, None)
        conn.execute("BEGIN IMMEDIATE")
        try:
            conn.execute("DROP TABLE main.auctions")
            conn.execute(f"ALTER TABLE {NEW_TABLE} RENAME TO auctions")
            for sql in INDEX_SQL:
                conn.execute(sql)
            conn.execute("INSERT OR REPLACE INTO meta VALUES (?, '1')", (VACUUM_KEY,))
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        progress("measuring the tables for the query planner", None, None)
        analyze(conn)
        conn.execute("PRAGMA main.wal_checkpoint(TRUNCATE)")
    finally:
        conn.close()
    log.info("Auctions table made compact: %s auctions in %.0f s", f"{copied:,}",
             time.monotonic() - started)
    return (f"The auctions table is now compact ({copied:,} auctions copied in"
            f" {(time.monotonic() - started) / 60:.0f} min).")


def analyze(conn: sqlite3.Connection) -> None:
    """Planner statistics (sqlite_stat1), from a sample of each index: fast
    even on big tables. SQLite then picks the right index by itself (the
    INDEXED BY hints of the code stay as a safety net)."""
    conn.execute("PRAGMA analysis_limit=1000")
    conn.execute("ANALYZE main")


def give_space_back(db_path, progress=None, work_dir=None) -> str:
    """Shrink history.db after upgrade() (VACUUM), when the disk has room:
    SQLite writes a temporary copy (in work_dir) and the journal next to the
    database, each about the size of the data. Returns what happened."""
    progress = progress or (lambda *_a: None)
    db_path = Path(db_path)
    if not vacuum_pending(db_path):
        return ""
    work = Path(work_dir) if work_dir else db_path.parent / "work"
    work.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, timeout=600, isolation_level=None)
    try:
        pages, free = (conn.execute("PRAGMA page_count").fetchone()[0],
                       conn.execute("PRAGMA freelist_count").fetchone()[0])
        page = conn.execute("PRAGMA page_size").fetchone()[0]
        used = (pages - free) * page
        need = int(used * 1.2) + 500_000_000
        for place in {str(db_path.parent), str(work)}:
            if shutil.disk_usage(place).free < need:
                return (f"history.db keeps {free * page / 1e9:,.1f} GB of free space inside"
                        f" (used by the next downloads): not enough room on the disk to shrink"
                        f" it now ({need / 1e9:,.1f} GB needed); tried again at the next start.")
        progress(f"giving {free * page / 1e9:,.1f} GB of disk space back (a few minutes)",
                 None, None)
        previous = os.environ.get("TMP"), os.environ.get("TEMP"), os.environ.get("SQLITE_TMPDIR")
        os.environ["TMP"] = os.environ["TEMP"] = os.environ["SQLITE_TMPDIR"] = str(work)
        try:
            conn.execute("PRAGMA temp_store=FILE")
            try:
                conn.execute("PRAGMA temp_store_directory = ?".replace("?", "'"
                             + str(work).replace("'", "''") + "'"))
            except sqlite3.Error:
                pass  # not in every SQLite build; TMP points there too
            started = time.monotonic()
            conn.execute("VACUUM main")
            conn.execute("DELETE FROM meta WHERE key=?", (VACUUM_KEY,))
            conn.execute("PRAGMA main.wal_checkpoint(TRUNCATE)")
        finally:
            for name, value in zip(("TMP", "TEMP", "SQLITE_TMPDIR"), previous):
                if value is None:
                    os.environ.pop(name, None)
                else:
                    os.environ[name] = value
    except sqlite3.Error as exc:
        log.warning("Shrinking history.db failed: %s", exc)
        return f"history.db was not shrunk ({exc}); tried again at the next start."
    finally:
        conn.close()
    size = db_path.stat().st_size
    log.info("history.db shrunk to %.2f GB in %.0f s", size / 1e9, time.monotonic() - started)
    return f"history.db is now {size / 1e9:,.1f} GB."
