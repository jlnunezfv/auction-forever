"""The database is three files: raw data, computed data and your own data.

history.db keeps what was downloaded from the Blizzard API (scans, auctions,
sales, the market sums...). Next to it:

* stats.db keeps what is computed from it (STATS_TABLES: the selling
  statistics, their daily sums, the calibration and the latest totals);
* addon.db keeps what the in-game addons and you add (ADDON_TABLES: the
  in-game scans and their sellers, the results and posts of your own
  auctions, your inventory, buys, shopping and watch lists, the recipes and
  crafting data).

Every connection to history.db ATTACHes stats.db as "stats" and addon.db as
"addon", so the code reads and writes those tables by their plain names, as
before (SQLite looks a name up in main first, then in the attached
databases).

Why separate files:
* separate write locks: the statistics job writes stats.db and the addon
  import writes addon.db while a download writes history.db, side by side;
* the computed data can always be rebuilt from the raw data; your own data
  is small and can never be downloaded again; backups, checks and
  compaction of each file are smaller.

A database made before a file existed is split once (split(), at start-up,
under the maintenance lock): a backup first, then the tables are copied to
the new file, then removed from history.db in one transaction. Stopped half
way, history.db still has every table (it wins over the half copy, which is
made again at the next start).
"""

from __future__ import annotations

import logging
import re
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

log = logging.getLogger(__name__)

STATS_FILE = "stats.db"
ADDON_FILE = "addon.db"
SPLIT_KEY = "stats_split"
ADDON_SPLIT_KEY = "addon_split"
WAL_LIMIT = 64 * 1024 * 1024  # bytes: journal_size_limit of every database file
# Computed from the raw data and used by no view of history.db (a view can
# only use tables of its own file).
STATS_TABLES = (
    "item_kpis", "kpi_calibration", "kpi_calib_cases", "kpi_recal", "kpi_own_offsets",
    "kpi_rollup_state", "kpi_daily", "kpi_hours", "kpi_to_sell", "kpi_listed", "kpi_posted",
    "kpi_stacks", "kpi_price_daily", "kpi_checks", "latest_item_totals", "latest_variant_totals", "latest_faction_totals",
    "latest_totals", "kpi_snapshots", "kpi_snapshot_runs", "kpi_market_runs")
# Written by the addon import, the selling addon and you (none is used by a
# view of history.db either).
ADDON_TABLES = (
    "addon_scans", "addon_auctions", "addon_sellers", "my_auction_results", "my_posts",
    "my_inventory", "my_buys", "my_shopping", "watchlist", "recipes", "recipe_reagents",
    "recipe_known", "vendor_prices", "game_items", "disenchant_rules",
    "tsm_not_disenchantable", "craft_queue", "my_gold", "my_buy_tries", "rec_journal",
    "gold_ledger", "gold_characters", "craft_buyers", "recipe_trainer", "my_mail_skipped",
    "my_sell_queue", "my_post_collisions", "dj_install", "dj_opportunity", "dj_decision",
    "dj_execution", "dj_conflict", "dj_outcome", "dj_gap", "mail_reconciliation",
    "post_outcome", "outcome_runs", "ev_trace", "ev_trace_import", "ev_trace_members",
    "ev_trace_rejected",
    "ev_trace_collision", "ev_file_state", "test_result_hist", "tc_event", "tc_run",
    "tc_run_rev", "tc_def", "tc_conflict", "tc_rejected", "tc_file_state", "tc_plan",
    "tc_package", "tc_review", "tc_acceptance",
    "sync_import_log", "sync_publish_log", "my_won_mails", "buy_exclusions", "list_sync",
    "auto_spend_state", "buy_audit")


@dataclass(frozen=True)
class Part:
    """A file split from history.db: attached as `name`, marked by `key`."""
    name: str
    file: str
    key: str
    tables: tuple
    what: str


PARTS = {
    "stats": Part("stats", STATS_FILE, SPLIT_KEY, STATS_TABLES, "the computed data"),
    "addon": Part("addon", ADDON_FILE, ADDON_SPLIT_KEY, ADDON_TABLES,
                  "the in-game and your own data"),
}
# A table and a text column of each file: a DELETE of no row takes its write lock (dbtx.py).
LOCK_TABLE = {"stats": ("kpi_rollup_state", "region"), "addon": ("addon_scans", "scan_id")}


def part_path(db_path, part: str = "stats") -> Path:
    return Path(db_path).with_name(PARTS[part].file)


def stats_path(db_path) -> Path:
    return part_path(db_path, "stats")


def addon_path(db_path) -> Path:
    return part_path(db_path, "addon")


def uri(path, mode: str = "") -> str:
    text = "file:" + quote(Path(path).resolve().as_posix(), safe="/:")
    return text + (f"?mode={mode}" if mode else "")


def attached(conn: sqlite3.Connection, name: str = "stats") -> bool:
    return any(row[1] == name for row in conn.execute("PRAGMA database_list"))


def any_attached(conn: sqlite3.Connection) -> bool:
    names = {row[1] for row in conn.execute("PRAGMA database_list")}
    return bool(names & set(PARTS))


def is_split(conn: sqlite3.Connection, schema: str = "main", part: str = "stats") -> bool:
    try:
        return conn.execute(f"SELECT 1 FROM {schema}.meta WHERE key=?",
                            (PARTS[part].key,)).fetchone() is not None
    except sqlite3.OperationalError:  # no meta table yet
        return False


def split_parts(conn: sqlite3.Connection, schema: str = "main") -> tuple:
    """The names of the files already split from this history.db."""
    return tuple(p for p in PARTS if is_split(conn, schema, p))


def attach(conn: sqlite3.Connection, db_path, readonly: bool = False,
           name: str | None = None, part: str = "stats") -> bool:
    """Attach the file of `part` (stats.db by default) as `name` (the part's
    name by default). Read-only connections: only when it exists; the
    connection must be opened with uri=True then. Returns True when attached."""
    name = name or part
    if attached(conn, name):
        return True
    path = part_path(db_path, part)
    if readonly:
        if not path.exists():
            return False
        conn.execute(f"ATTACH DATABASE ? AS {name}", (uri(path, "ro"),))
        return True
    from . import preview
    # N-05 (SQLite writes it, not Python); content: a hard-linked part is refused
    preview.check_write(path, "the database", content=True)
    conn.execute(f"ATTACH DATABASE ? AS {name}", (str(path),))
    conn.execute(f"PRAGMA {name}.journal_mode=WAL")
    conn.execute(f"PRAGMA {name}.synchronous=NORMAL")
    conn.execute(f"PRAGMA {name}.journal_size_limit={WAL_LIMIT}")
    return True


def attach_all(conn: sqlite3.Connection, db_path, readonly: bool = False) -> tuple:
    """Attach every file split from history.db. Returns the parts attached."""
    return tuple(p for p in split_parts(conn) if attach(conn, db_path, readonly, part=p))


def connect(db_path, **kwargs) -> sqlite3.Connection:
    """A connection to history.db with stats.db and addon.db attached once split."""
    conn = sqlite3.connect(db_path, **kwargs)
    try:
        attach_all(conn, db_path)
    except sqlite3.Error:
        conn.close()
        raise
    return conn


def connect_ro(db_path, timeout: float = 30, check_first: bool = False,
               **kwargs) -> sqlite3.Connection:
    """A read-only connection to history.db with stats.db and addon.db
    attached (once split). ``check_first``: history.db must be readable before
    the split files are looked for, so a locked history.db raises after ONE
    wait of ``timeout`` (is_split takes a lock error for "not split", after
    waiting ``timeout`` once per part)."""
    conn = sqlite3.connect(uri(db_path, "ro"), uri=True, timeout=timeout, **kwargs)
    try:
        if check_first:
            conn.execute("SELECT count(*) FROM main.sqlite_master").fetchone()
        attach_all(conn, db_path, readonly=True)
    except sqlite3.Error:
        conn.close()
        raise
    return conn


_CREATE_TABLE = re.compile(r"CREATE TABLE IF NOT EXISTS (\w+)", re.I)
_CREATE_INDEX = re.compile(r"CREATE (UNIQUE )?INDEX IF NOT EXISTS (\w+)\s+ON\s+(\w+)", re.I)


def schema_script(script: str, split) -> str:
    """The CREATE statements of `script` with the tables of the split files
    (and their indexes) in those files. `split`: the names of the split
    parts (True: stats only, the layout before addon.db; False: none)."""
    parts = ("stats",) if split is True else tuple(split or ())
    if not parts:
        return script
    home = {t: p for p in parts for t in PARTS[p].tables}

    def table(m):
        name = m.group(1)
        return f"CREATE TABLE IF NOT EXISTS {home[name]}.{name}" if name in home else m.group(0)

    def index(m):
        unique, name, on = m.group(1) or "", m.group(2), m.group(3)
        if on in home:
            return f"CREATE {unique}INDEX IF NOT EXISTS {home[on]}.{name} ON {on}"
        return m.group(0)

    return _CREATE_INDEX.sub(index, _CREATE_TABLE.sub(table, script))


def schema_of(conn: sqlite3.Connection, table: str) -> str:
    """'main', 'stats' or 'addon': where `table` is (main when in several, as
    SQLite reads it)."""
    if conn.execute("SELECT 1 FROM main.sqlite_master WHERE type='table' AND name=?",
                    (table,)).fetchone():
        return "main"
    for part in PARTS:
        if attached(conn, part) and conn.execute(
                f"SELECT 1 FROM {part}.sqlite_master WHERE type='table' AND name=?",
                (table,)).fetchone():
            return part
    return "main"


def needs_split(db_path, part: str = "stats") -> bool:
    """True for a history.db made before the split of `part` (it has its tables)."""
    db_path = Path(db_path)
    if not db_path.exists():
        return False
    conn = sqlite3.connect(uri(db_path, "ro"), uri=True, timeout=60)
    try:
        if is_split(conn, part=part):
            return False
        tables = PARTS[part].tables
        return conn.execute(
            f"SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name IN"
            f" ({','.join('?' * len(tables))})", tables).fetchone()[0] > 0
    finally:
        conn.close()


def split(db_path, progress=None, busy_seconds: float = 600, part: str = "stats") -> int:
    """Move the tables of `part` (STATS_TABLES to stats.db, ADDON_TABLES to
    addon.db) of an old history.db to their file (see the module text; make
    a backup first). Returns the rows copied. Run it alone (no other job
    using the database)."""
    progress = progress or (lambda *_a: None)
    info = PARTS[part]
    alias = info.name
    db_path = Path(db_path)
    started = time.monotonic()
    conn = sqlite3.connect(db_path, timeout=busy_seconds, isolation_level=None)
    try:
        if is_split(conn, part=part):
            return 0
        target = part_path(db_path, part)
        for suffix in ("", "-wal", "-shm", "-journal"):  # a half copy from before
            Path(str(target) + suffix).unlink(missing_ok=True)
        attach(conn, db_path, part=part)
        # No journal while copying: a stopped copy is deleted anyway, and the
        # rows are written once instead of twice (journal, then the file).
        conn.execute(f"PRAGMA {alias}.journal_mode=OFF")
        tables = [r[0] for r in conn.execute(
            f"SELECT name FROM main.sqlite_master WHERE type='table' AND name IN"
            f" ({','.join('?' * len(info.tables))})", info.tables)]
        counts = {t: conn.execute(f"SELECT COUNT(*) FROM main.{t}").fetchone()[0]
                  for t in tables}
        total = sum(counts.values()) or 1
        done = 0
        # 1. Copy into the new file (history.db unchanged: it wins if stopped here).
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
                    label[0] = (f"copying {info.what} to {info.file}: {table}"
                                f" ({counts[table]:,} rows, table {n} of {len(tables)})")
                    progress(label[0], done, total)
                    sql = conn.execute("SELECT sql FROM main.sqlite_master WHERE type='table'"
                                       " AND name=?", (table,)).fetchone()[0]
                    conn.execute(re.sub(r"^CREATE TABLE (IF NOT EXISTS )?(\"?)(\w+)\2",
                                        lambda m: f"CREATE TABLE {alias}.{m.group(3)}", sql,
                                        count=1))
                    for (isql,) in conn.execute(
                            "SELECT sql FROM main.sqlite_master WHERE type='index'"
                            " AND tbl_name=? AND sql IS NOT NULL", (table,)).fetchall():
                        conn.execute(re.sub(r"INDEX (IF NOT EXISTS )?(\w+)",
                                            lambda m: f"INDEX {alias}.{m.group(2)}", isql, count=1))
                    cols = ", ".join(r[1] for r in
                                     conn.execute(f"PRAGMA main.table_info({table})"))
                    conn.execute(f"INSERT INTO {alias}.{table} ({cols})"
                                 f" SELECT {cols} FROM main.{table}")
                    done += counts[table]
                conn.execute("COMMIT")
            finally:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                conn.set_progress_handler(None, 0)
            for table in tables:  # the copy is complete: check it
                if conn.execute(f"SELECT COUNT(*) FROM {alias}.{table}").fetchone()[0] \
                        != counts[table]:
                    raise RuntimeError(f"The copy of {table} to {info.file} is not complete.")
            progress(f"checking {info.file}", done, total)
            problem = conn.execute(f"PRAGMA {alias}.quick_check(1)").fetchone()[0]
            if problem != "ok":
                raise RuntimeError(f"The copy to {info.file} is damaged ({problem}).")
            conn.execute(f"PRAGMA {alias}.journal_mode=WAL")
        except BaseException:
            try:
                conn.execute(f"DETACH DATABASE {alias}")
            except sqlite3.Error:
                pass
            for suffix in ("", "-wal", "-shm", "-journal"):  # the space back (disk full?)
                Path(str(target) + suffix).unlink(missing_ok=True)
            raise
        # 2. Remove them from history.db and mark the split, together.
        progress(f"removing {info.what} from history.db", done, total)
        conn.execute("BEGIN IMMEDIATE")
        try:
            for table in tables:
                conn.execute(f"DROP TABLE main.{table}")
            conn.execute("INSERT OR REPLACE INTO main.meta VALUES (?, '1')", (info.key,))
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        conn.execute("PRAGMA main.wal_checkpoint(TRUNCATE)")
    finally:
        conn.close()
    log.info("Database split: %d tables (%s rows) moved to %s in %.0f s",
             len(tables), f"{done:,}", info.file, time.monotonic() - started)
    return done
