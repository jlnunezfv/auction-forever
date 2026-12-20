"""Price and sales history in a local SQLite database (data/history.db).

Every time Blizzard publishes new data for an auction house (about once an
hour) one "snapshot" is recorded:

* item_snapshots: per item, what was listed at that moment (lowest price,
  median price, quantity, number of auctions). This is the price history and
  "how many are on the AH" history, at intraday resolution.
* auctions: every individual auction, with when it was first and last seen.
  When an auction disappears before its time ran out, it was most likely
  bought (it can also have been cancelled; the API cannot tell them apart).
  When a commodity auction shrinks in quantity, the difference was bought.
* sales_hourly: estimated units sold per item per hour, filled from the above.

Views (v_*) roll this up per day, week and month. Open the file with
"DB Browser for SQLite" (https://sqlitebrowser.org) to explore it.
"""

from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from . import background, compact, dbfiles, homehouse, markets, migrations, saleclock
from .dbtx import (OWN_RESULTS_KEY, STATS_PENDING_KEY, begin_write,  # noqa: F401 (re-exported)
                   consume_stats_pending, mark_own_results, mark_stats_pending,
                   addon_tx, own_results_new, stats_pending, stats_tx, write_tx)
from .schema import AUCTIONS_ENDED_INDEX, SCHEMA  # the tables (schema.py)
from .suffixes import bonus_ids, modifiers_text, suffix_of

log = logging.getLogger(__name__)

SCHEMA_VERSION = migrations.latest()  # versions: migrations.py

# Remaining time (min, max) in hours for each time_left value of the API.
TIME_LEFT_HOURS = {
    "SHORT": (0, 0.5),
    "MEDIUM": (0.5, 2),
    "LONG": (2, 12),
    "VERY_LONG": (12, 48),
}


REAPPEAR_FIX = False  # A2-01 (lifecycle.py): re-open auctions listed again after they ended
# Retention provenance (A2-01 review P0-55b): prune_auctions records, per
# house, the boundary before which ended auctions were deleted. Tracking is
# "1" when every prune since the history was empty recorded it (a new
# database); "0" on a database that had auctions before migration 26, whose
# pruning before that is unknown.
PRUNED_BEFORE_KEY = "auctions_pruned_before:"
PRUNE_TRACKED_KEY = "auctions_prune_tracked"
EXPIRY_CLOCK = True  # D2: use every scan of an auction to bound when it would expire


def low_bound(time_left: str | None, seen_at: int) -> int:
    """D2: the earliest moment an auction seen at `seen_at` with `time_left`
    can expire (unix time)."""
    low, _high = TIME_LEFT_HOURS.get(time_left or "", (0, 48))
    return int(seen_at + low * 3600)


def guess_outcome(time_left: str | None, gap_hours: float,
                  vanished_by: int | None = None, expires_lo: int | None = None) -> str:
    """What a disappeared auction most likely means.

    `time_left` is what the API showed the last time we saw the auction and
    `gap_hours` the time between that snapshot and this one.
      - it had more time left than the gap  -> it could not have expired: sold
      - it had less time left than the gap  -> it most likely expired
      - otherwise                           -> unknown
    With hourly snapshots: SHORT = expired, MEDIUM = unknown, LONG and
    VERY_LONG = sold. After a long pause (PC off) most become unknown, so the
    pause does not show up as a fake burst of sales.
    """
    low, high = TIME_LEFT_HOURS.get(time_left or "", (0, 48))
    if gap_hours <= low:
        return "sold"
    if gap_hours >= high:
        return "expired"
    # D2: every scan that showed the auction bounds its end from below (the
    # latest of seen_at + the shortest time left shown then). Gone before
    # that moment, it cannot have expired.
    if EXPIRY_CLOCK and expires_lo and vanished_by and vanished_by <= expires_lo:
        return "sold"
    return "unknown"

TIME_LEFT_RANGE_TEXT = {
    "SHORT": "less than 30 minutes",
    "MEDIUM": "30 minutes to 2 hours",
    "LONG": "2 to 12 hours",
    "VERY_LONG": "12 to 48 hours",
}


def _hours_text(hours: float) -> str:
    if hours < 1:
        return f"{hours * 60:.0f} minutes"
    text = f"{hours:.1f}".removesuffix(".0")
    return "1 hour" if text == "1" else f"{text} hours"


CANCEL_UNDERCUT = 0.95  # "a listing at least 5 % cheaper stayed on the AH"


def cancel_reason(signal: str | None, other: tuple | None = None) -> list[str]:
    """The cancellation check of a 'sold' auction, explained (see record())."""
    ref = f" (auction {other[1]})" if other else ""
    if signal == "relist":
        return ["Re-posted: in the same scan a new auction of the same item" + ref +
                " appeared with exactly the quantity that was left, at the same or a lower"
                " price. The seller most likely cancelled it and posted it again, so the"
                " price statistics count it as CANCELLED, not sold."]
    if signal == "undercut":
        return ["Cheaper listing present: a listing of the same item at least 5 % cheaper"
                + ref + " was there before and is still there after it disappeared. Buyers"
                " take the cheapest first, so a purchase is unlikely: the price statistics"
                " count it as CANCELLED, not sold."]
    if signal == "":
        return ["No sign of cancellation (not posted again, and no listing 5 % cheaper"
                " stayed on the AH): the price statistics count it as a genuine sale."]
    return []


def outcome_reason(outcome: str, time_left: str | None, gap_hours: float,
                   cancel_signal: str | None = None, other: tuple | None = None) -> str:
    """Why guess_outcome() decided `outcome`, one step per line."""
    low, high = TIME_LEFT_HOURS.get(time_left or "", (0, 48))
    shown = TIME_LEFT_RANGE_TEXT.get(time_left or "", "unknown (taken as 0 to 48 hours)")
    gap = _hours_text(gap_hours)
    lines = [
        f"The last scan that listed it showed time left {time_left or '?'}: {shown}.",
        f"The next scan, {gap} later, no longer listed it.",
    ]
    if outcome == "sold":
        lines.append(f"It still had at least {_hours_text(low)} left, more than the {gap}"
                     " between the scans, so it cannot have run out: it was bought.")
        lines.append("The API cannot tell a purchase from a seller cancelling the auction,"
                     " so two signs of a cancellation are checked.")
        lines += cancel_reason(cancel_signal, other)
    elif outcome == "expired":
        lines.append(f"It had at most {_hours_text(high)} left, no more than the {gap}"
                     " between the scans, so it most likely ran out without being bought.")
    else:
        lines.append(f"It had between {_hours_text(low)} and {_hours_text(high)} left and"
                     f" {gap} passed, so it could have been bought or have run out:"
                     " the result is unknown.")
        lines.append("The price statistics count it partly as sold and partly as expired,"
                     " by the chance it had not run out yet.")
    if gap_hours > 2:
        lines.append(f"The gap of {gap} is longer than 2 hours (the PC was off or downloads"
                     " were missed), so the price statistics leave this auction out.")
    return "\n".join(lines)


def unit_price(auction: dict) -> int | None:
    """Price per single item in copper (buyout split by quantity)."""
    if auction.get("unit_price"):
        return int(auction["unit_price"])
    if auction.get("buyout"):
        return int(auction["buyout"]) // max(int(auction.get("quantity") or 1), 1)
    return None


def item_id_of(auction: dict) -> int | None:
    item = auction.get("item")
    if isinstance(item, dict) and "id" in item:
        return int(item["id"])
    return None


def fingerprint(pairs) -> str:
    """Hash of (auction id, quantity) pairs: the same when two downloads hold
    the same auctions (an auction's price never changes)."""
    h = hashlib.sha1()
    for key in sorted(pairs):
        h.update(b"%d:%d;" % key)
    return h.hexdigest()


def fingerprint_auctions(auctions: list) -> str:
    return fingerprint((int(a.get("id") or 0), int(a.get("quantity") or 1))
                       for a in auctions)


def _weighted_median(prices: list[tuple[int, int]]) -> int | None:
    """prices: list of (price, quantity)."""
    if not prices:
        return None
    prices.sort()
    half = sum(q for _, q in prices) / 2
    running = 0
    for price, qty in prices:
        running += qty
        if running >= half:
            return price
    return prices[-1][0]


@dataclass
class PreparedScan:
    """What record() needs of a scan, computed from the auctions alone (no
    database): done before the write transaction, so the database is locked
    only for the reads and writes themselves."""
    content_hash: str
    count: int
    item_rows: list          # (item_id, min, median, quantity, auctions, total_value)
    variant_rows: list       # (item_id, suffix, min, median, quantity, auctions, value)
    current: dict            # auction id -> (item_id, unit price, quantity, time_left)
    details: dict            # auction id -> (suffix, bonus_lists, modifiers)


def prepare_scan(auctions: list) -> PreparedScan:
    per_item: dict[int, dict] = {}
    per_variant: dict[tuple[int, str], dict] = {}
    suffixed_items: set[int] = set()
    current: dict[int, tuple] = {}
    details: dict[int, tuple] = {}
    for a in auctions:
        item_id = item_id_of(a)
        if item_id is None or "id" not in a:
            continue
        qty = int(a.get("quantity") or 1)
        price = unit_price(a)
        suffix = suffix_of(a)
        for e in (per_item.setdefault(item_id, {"prices": [], "qty": 0, "n": 0}),
                  per_variant.setdefault((item_id, suffix), {"prices": [], "qty": 0, "n": 0})):
            e["qty"] += qty
            e["n"] += 1
            if price is not None:
                e["prices"].append((price, qty))
        if suffix:
            suffixed_items.add(item_id)
        current[int(a["id"])] = (item_id, price, qty, a.get("time_left"))
        bonuses = bonus_ids(a)
        details[int(a["id"])] = (suffix, ",".join(map(str, bonuses)) or None,
                                 modifiers_text(a))

    def summary(e):
        return (min((p for p, _ in e["prices"]), default=None),
                _weighted_median(e["prices"]), e["qty"], e["n"],
                sum(p * q for p, q in e["prices"]))

    return PreparedScan(
        content_hash=fingerprint_auctions(auctions), count=len(auctions),
        item_rows=[(item_id, *summary(e)) for item_id, e in per_item.items()],
        variant_rows=[(item_id, suffix, *summary(e))
                      for (item_id, suffix), e in per_variant.items()
                      if item_id in suffixed_items],
        current=current, details=details)


class HistoryDB:
    def __init__(self, path: Path, split_new: bool = True):
        """split_new: a new database is made as three files (dbfiles.py);
        False makes it in the old one-file layout (tests of the migration),
        "stats" with stats.db only (the layout before addon.db)."""
        # A build with a missing migration step must not touch the file at
        # all: building the schema below would already add newer tables and
        # stamp a new database with the latest version (10G.2 review of PR 135).
        migrations.require_complete()
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        new = not path.exists() or path.stat().st_size == 0
        # Several processes write to this file (downloads, statistics, addon
        # imports): a writer waits up to BUSY_SECONDS for another one's write
        # to end, and every write transaction takes the write lock at its
        # start (IMMEDIATE), so it never fails half way because another
        # process wrote in between (background.py).
        self.conn = sqlite3.connect(path, check_same_thread=False,
                                    timeout=background.BUSY_SECONDS,
                                    isolation_level="IMMEDIATE")
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=NORMAL")
        # The journal file is cut back to this size once written to the
        # database (it had grown past 1 GB while readers kept it busy).
        self.conn.execute(f"PRAGMA journal_size_limit={dbfiles.WAL_LIMIT}")
        self.conn.execute("PRAGMA cache_size=-131072")  # 128 MB: big downloads and statistics
        self.conn.execute("PRAGMA temp_store=MEMORY")
        # Computed data in stats.db, in-game and your own data in addon.db
        # (dbfiles.py): new databases, and old ones once split at start-up.
        # An old database keeps working as it is until then.
        if new and split_new:
            parts = ("stats",) if split_new == "stats" else tuple(dbfiles.PARTS)
        else:
            parts = dbfiles.split_parts(self.conn)
        self.parts = parts
        self.split = "stats" in parts
        for part in parts:
            dbfiles.attach(self.conn, path, part=part)
        if self.split:
            self.conn.execute("PRAGMA stats.cache_size=-65536")  # 64 MB
        # An auctions table of before the redesign (compact.py) gets no new
        # index here: compact.upgrade() rebuilds it at start-up.
        self.old_auctions = compact.old_layout(self.conn)
        self._schema(self._main_schema)
        if new and split_new:
            for part in parts:
                self.conn.execute("INSERT OR REPLACE INTO meta VALUES (?, '1')",
                                  (dbfiles.PARTS[part].key,))
        from .kpis import ROLLUP_SCHEMA, migrate_rollups
        self._schema(ROLLUP_SCHEMA)
        migrate_rollups(self.conn)
        self._migrate()
        self.conn.commit()
        migrations.apply(self.conn)

    @property
    def _main_schema(self) -> str:
        return SCHEMA.replace(AUCTIONS_ENDED_INDEX, "") if self.old_auctions else SCHEMA

    def _schema(self, script: str) -> None:
        """Create the missing tables, indexes and views (computed tables in
        stats.db, in-game and your own data in addon.db, when split)."""
        self.conn.executescript(dbfiles.schema_script(script, self.parts))

    def _migrate(self) -> None:
        """Add columns introduced after version 1 to an existing database."""
        latest_columns = {r[1] for r in self.conn.execute("PRAGMA table_info(latest_item_totals)")}
        variant_columns = {r[1] for r in
                           self.conn.execute("PRAGMA table_info(latest_variant_totals)")}
        if "faction" not in latest_columns or "faction" not in variant_columns:
            # Pre-computed tables only: rebuilt per faction from the scans.
            self.conn.execute("DROP TABLE IF EXISTS latest_item_totals")
            self.conn.execute("DROP TABLE IF EXISTS latest_variant_totals")
            self.conn.execute("DELETE FROM latest_totals")  # triggers a refresh
            self._schema(self._main_schema)
        house_columns = {r[1] for r in self.conn.execute("PRAGMA table_info(houses)")}
        if "server_type" not in house_columns:
            self.conn.execute("ALTER TABLE houses ADD COLUMN server_type TEXT")
        columns = {row[1] for row in self.conn.execute("PRAGMA table_info(snapshots)")}
        for name, kind in (("items", "INTEGER"), ("total_value", "INTEGER"),
                           ("new_auctions", "INTEGER"), ("ended_auctions", "INTEGER"),
                           ("content_hash", "TEXT"), ("download_seconds", "REAL")):
            if name not in columns:
                self.conn.execute(f"ALTER TABLE snapshots ADD COLUMN {name} {kind}")
        row = self.conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
        if row and int(row[0]) < 10:
            # v9 computed this view from the scans; it now reads faction_item_hourly.
            self.conn.execute("DROP VIEW IF EXISTS v_faction_item_prices_hourly")
            self._schema(self._main_schema)
        fh_columns = {r[1] for r in self.conn.execute("PRAGMA table_info(faction_hourly)")}
        if "new_auctions" not in fh_columns:
            # v10 table without new/disappeared: rebuilt by unify_factions().
            self.conn.execute("DROP VIEW IF EXISTS v_faction_hourly")
            self.conn.execute("DROP TABLE faction_hourly")
            self.conn.execute("DELETE FROM faction_item_hourly")
            self._schema(self._main_schema)
        kpi_columns = {r[1] for r in self.conn.execute("PRAGMA table_info(item_kpis)")}
        if "suffix" not in kpi_columns:
            # first version of the statistics: rebuilt after the next download
            self.conn.execute("DROP TABLE item_kpis")
            self._schema(self._main_schema)
            kpi_columns = {r[1] for r in self.conn.execute("PRAGMA table_info(item_kpis)")}
        from .kpis import V2_TYPES
        for name, kind in V2_TYPES.items():  # methodology v2 (section 12)
            if name not in kpi_columns:
                self.conn.execute(f"ALTER TABLE item_kpis ADD COLUMN {name} {kind}")
        from .kpis import CALIB_CASE_TYPES
        case_columns = {r[1] for r in self.conn.execute("PRAGMA table_info(kpi_calib_cases)")}
        for name, kind in CALIB_CASE_TYPES.items():  # quant review 2 / 5
            if case_columns and name not in case_columns:
                self.conn.execute(f"ALTER TABLE kpi_calib_cases ADD COLUMN {name} {kind}")
        if self.old_auctions:  # columns compact.upgrade() reads
            auction_columns = {r[1] for r in self.conn.execute("PRAGMA table_info(auctions)")}
            for name in ("suffix", "bonus_lists", "modifiers", "outcome_reason",
                         "cancel_signal"):
                if name not in auction_columns:
                    self.conn.execute(f"ALTER TABLE auctions ADD COLUMN {name} TEXT")
        scan_columns = {r[1] for r in self.conn.execute("PRAGMA table_info(addon_scans)")}
        if "api_final" not in scan_columns:
            self.conn.execute("ALTER TABLE addon_scans ADD COLUMN api_final INTEGER NOT NULL"
                              " DEFAULT 0")
        if "api_checked_at" not in scan_columns:
            self.conn.execute("ALTER TABLE addon_scans ADD COLUMN api_checked_at INTEGER")
        items_cols = {r[1] for r in self.conn.execute("PRAGMA table_info(items)")}
        for name in ("sell_price", "item_class", "item_subclass", "item_level"):
            if name not in items_cols:
                self.conn.execute(f"ALTER TABLE items ADD COLUMN {name} INTEGER")
        item_columns = {r[1] for r in self.conn.execute("PRAGMA table_info(item_snapshots)")}
        if "total_value" not in item_columns:
            self.conn.execute("ALTER TABLE item_snapshots ADD COLUMN total_value INTEGER")
        row = self.conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
        if row and int(row[0]) < 13:
            self._to_markets()
        if row and int(row[0]) < 3:
            self._remove_repeated_snapshots()
        if row and int(row[0]) < 5:
            self._remove_empty_snapshots()
        if row and int(row[0]) < 7:
            fixed = self.repair_scan_references()
            if fixed:
                log.info("Repaired %d auction(s) that pointed at deleted scans", fixed)
        if row is None:   # a new database: every prune is recorded (P0-55b)
            self.conn.execute("INSERT OR IGNORE INTO meta VALUES (?, '1')",
                              (PRUNE_TRACKED_KEY,))
            # and holds the earlier in-game test results (migration 27 for older ones)
            from . import testhistory
            testhistory.seed(self.conn)
        # New database: made current, no step to run (migrations.py).
        self.conn.execute("INSERT OR REPLACE INTO meta VALUES ('schema_version', ?)",
                          (str(migrations.latest() if row is None
                               else max(int(row[0]), migrations.BASELINE)),))

    def _to_markets(self) -> None:
        """v13: houses are combined by server type and faction (markets.py).
        Find the server type of the stored houses in their raw files, then
        empty what was combined per faction: it is combined again per market
        at the next start (needs_unify / needs_kpis)."""
        self.backfill_server_types()
        for view in ("v_faction_sales_hourly", "v_faction_sales_daily"):
            self.conn.execute(f"DROP VIEW IF EXISTS {view}")
        self._schema(self._main_schema)
        for table in ("faction_item_hourly", "faction_hourly", "latest_item_totals",
                      "latest_variant_totals", "latest_faction_totals", "latest_totals"):
            self.conn.execute(f"DELETE FROM {table}")
        self.conn.execute("DELETE FROM item_kpis")
        self.conn.execute("DELETE FROM meta WHERE key = 'kpis_v2_computed_at'")
        try:
            self.conn.execute("DROP TABLE IF EXISTS kpi_calibration")
            from .kpis import ROLLUP_SCHEMA
            self._schema(ROLLUP_SCHEMA)
        except sqlite3.OperationalError:
            pass
        self.conn.commit()

    def backfill_server_types(self) -> int:
        """Server type of the houses saved before it was stored, read from the
        start of their latest raw file ('rulesets'); PvE when none is left.
        Returns how many houses were set."""
        import gzip
        import json
        import re

        from . import markets

        done = 0
        rows = self.conn.execute(
            "SELECT h.region, h.house_id, (SELECT MAX(taken_at) FROM snapshots s"
            " WHERE s.region = h.region AND s.house_id = h.house_id) FROM houses h"
            " WHERE h.server_type IS NULL").fetchall()
        for region, house_id, taken_at in rows:
            server_type = None
            if taken_at:
                path = raw_file(self.path.parent, region, house_id, taken_at)
                try:
                    with gzip.open(path, "rt", encoding="utf-8") as fh:
                        head = fh.read(4096)
                    found = re.search(r'"rulesets":\s*(\[[^\]]*\])', head)
                    if found:
                        server_type = markets.server_type_of(json.loads(found.group(1)))
                except (OSError, ValueError, EOFError):
                    pass
            self.conn.execute("UPDATE houses SET server_type = ? WHERE region = ?"
                              " AND house_id = ?",
                              (server_type or markets.DEFAULT_TYPE, region, house_id))
            done += 1
        return done

    def _remove_repeated_snapshots(self) -> None:
        """Version 2 stored the same Blizzard data again when it was downloaded
        twice (every 15 minutes, while Blizzard publishes about once an hour).
        Those copies show 0 new and 0 disappeared auctions. Remove them."""
        with self.conn:
            self.conn.execute("""
                CREATE TEMP TABLE repeated AS
                SELECT s.id FROM snapshots s
                WHERE s.new_auctions = 0 AND s.ended_auctions = 0 AND s.auctions > 0
                  AND EXISTS (SELECT 1 FROM snapshots p WHERE p.region = s.region
                              AND p.house_id = s.house_id AND p.taken_at < s.taken_at)""")
            self.conn.execute("DELETE FROM item_snapshots WHERE snapshot_id IN"
                              " (SELECT id FROM repeated)")
            self.conn.execute("DELETE FROM snapshots WHERE id IN (SELECT id FROM repeated)")
            self.conn.execute("DROP TABLE repeated")

    def _remove_empty_snapshots(self) -> None:
        """Older versions stored scans of houses that have no auctions at all."""
        with self.conn:
            self.conn.execute("DELETE FROM item_snapshots WHERE snapshot_id IN"
                              " (SELECT id FROM snapshots WHERE auctions = 0)")
            self.conn.execute("DELETE FROM snapshots WHERE auctions = 0")
            self.conn.execute("DELETE FROM latest_totals")  # rebuilt by backfill_totals

    def close(self) -> None:
        self.conn.close()

    # -- one download = one transaction ---------------------------------------
    @contextmanager
    def run_transaction(self):
        """Everything written inside is saved together at the end, or not at all.

        The write lock is taken at the start: keep what runs inside short
        (no network, no heavy work that does not need the database)."""
        if self.conn.in_transaction:
            self.conn.commit()
        begin_write(self.conn)
        self._in_run = True
        try:
            yield
            self.conn.commit()
        except BaseException:
            self.conn.rollback()
            raise
        finally:
            self._in_run = False

    def _tx(self):
        # Inside run_transaction the outer block commits; otherwise commit now.
        return nullcontext() if getattr(self, "_in_run", False) else write_tx(self.conn)

    def _stats_tx(self):
        """_tx for work that writes only computed tables (stats_tx)."""
        return nullcontext() if getattr(self, "_in_run", False) else stats_tx(self.conn)

    def _addon_tx(self):
        """_tx for work that writes only addon.db's tables (addon_tx)."""
        return nullcontext() if getattr(self, "_in_run", False) else addon_tx(self.conn)

    # -- statistics waiting to be computed (statsjob.py) ----------------------
    def mark_stats_pending(self, region: str, hours) -> None:
        """New scans of these hours wait for the statistics job. Written in
        the caller's transaction, so it is saved together with the scans."""
        mark_stats_pending(self.conn, region, hours)

    def stats_pending(self) -> dict | None:
        return stats_pending(self.conn)

    def last_auction_count(self, region: str, house_id: int) -> int | None:
        row = self.conn.execute(
            "SELECT auctions FROM snapshots WHERE region=? AND house_id=?"
            " ORDER BY taken_at DESC LIMIT 1", (region, house_id)).fetchone()
        return row[0] if row else None

    def last_modified(self, region: str, house_id: int) -> str | None:
        row = self.conn.execute(
            "SELECT last_modified FROM snapshots WHERE region=? AND house_id=? "
            "ORDER BY taken_at DESC LIMIT 1", (region, house_id)).fetchone()
        return row[0] if row else None

    def has_snapshot(self, region: str, house_id: int, taken_at: int) -> bool:
        return self.conn.execute(
            "SELECT 1 FROM snapshots WHERE region=? AND house_id=? AND taken_at=?",
            (region, house_id, taken_at)).fetchone() is not None

    def record(self, region: str, house, auctions: list | None, taken_at: datetime,
               last_modified: str | None = None,
               download_seconds: float | None = None,
               prepared: "PreparedScan | None" = None) -> bool:
        """Store one snapshot.

        Returns False (and stores nothing) when this snapshot was already
        stored, or when the data is identical to the previous download of the
        house: Blizzard publishes new data about once an hour, so most
        15-minute downloads return the same auctions again.

        prepared (prepare_scan(auctions)) can be computed beforehand, outside
        the write transaction: then auctions is not needed.
        """
        if prepared is None:
            prepared = prepare_scan(auctions or [])
        ts = int(taken_at.timestamp())
        newest = self.conn.execute(
            "SELECT MAX(taken_at) FROM snapshots WHERE region=? AND house_id=?",
            (region, house.id)).fetchone()[0]
        if newest is not None and ts <= newest:
            return False  # already stored, or older than what we have
        content_hash = prepared.content_hash
        latest = self.conn.execute(
            "SELECT content_hash FROM snapshots WHERE region=? AND house_id=?"
            " ORDER BY taken_at DESC LIMIT 1", (region, house.id)).fetchone()
        if latest:
            previous_hash = latest[0]
            if previous_hash is None:  # stored by an older version: rebuild it
                previous_hash = fingerprint(self.conn.execute(
                    "SELECT auction_id, quantity FROM auctions INDEXED BY ix_auctions_open_item"
                    " WHERE region=? AND house_id=? AND ended_at IS NULL", (region, house.id)))
            if previous_hash == content_hash:
                return False
        hour = ts - ts % 3600
        row = self.conn.execute(
            "SELECT MAX(taken_at) FROM snapshots WHERE region=? AND house_id=?",
            (region, house.id)).fetchone()
        gap_hours = (ts - row[0]) / 3600 if row and row[0] else 0.0
        prev_ts = row[0] if row and row[0] else None  # the house's previous picture
        current, details = prepared.current, prepared.details
        with self._tx():
            c = self.conn
            natural = markets.server_type_of(getattr(house, "rulesets", None))
            types = homehouse.natural_types(c, region)
            if types.get(house.id) != natural:
                types[house.id] = natural
                c.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)",
                          (homehouse.natural_key(region),
                           json.dumps({str(k): v for k, v in sorted(types.items())})))
            # Only your own house of the faction keeps its server type (homehouse.py).
            server_type = homehouse.server_type(house.id, house.faction, natural,
                                                homehouse.stored_home(c, region))
            before = c.execute("SELECT server_type FROM houses WHERE region=? AND house_id=?",
                               (region, house.id)).fetchone()
            if before and before[0] and before[0] != server_type:
                # Its market changed: everything is combined again at the next start.
                c.execute("INSERT OR REPLACE INTO meta VALUES ('markets_changed', '1')")
            c.execute("INSERT INTO houses VALUES (?,?,?,?,?) ON CONFLICT(region, house_id) "
                      "DO UPDATE SET name=excluded.name, faction=excluded.faction,"
                      " server_type=excluded.server_type",
                      (region, house.id, house.name, house.faction, server_type))
            cur = c.execute("INSERT INTO snapshots (region, house_id, taken_at, last_modified,"
                            " auctions, content_hash, download_seconds) VALUES (?,?,?,?,?,?,?)",
                            (region, house.id, ts, last_modified, prepared.count, content_hash,
                             download_seconds))
            snapshot_id = cur.lastrowid

            # 1. Per item listing summary (computed in prepare_scan).
            c.executemany(
                "INSERT INTO item_snapshots (snapshot_id, item_id, min_price, median_price,"
                " quantity, auctions, total_value) VALUES (?,?,?,?,?,?,?)",
                [(snapshot_id, *r) for r in prepared.item_rows])
            c.executemany(
                "INSERT INTO variant_snapshots (snapshot_id, item_id, suffix, min_price,"
                " median_price, quantity, auctions, total_value) VALUES (?,?,?,?,?,?,?,?)",
                [(snapshot_id, *r) for r in prepared.variant_rows])

            # 2. Compare with the auctions that were listed last time.
            # The small index of the auctions still listed: without the hint
            # SQLite read every stored auction of the house (minutes on a big
            # database, holding the write lock all that time).
            previous = {row[0]: row[1:] for row in c.execute(
                "SELECT auction_id, item_id, unit_price, quantity, time_left,"
                " COALESCE(suffix, ''), expires_lo, first_seen, last_seen, listed_h, posted_after"
                " FROM auctions INDEXED BY ix_auctions_open_item "
                "WHERE region=? AND house_id=? AND ended_at IS NULL", (region, house.id))}
            variants = compact.VariantIds(c)  # read in this transaction
            # A2-01 (lifecycle.py, off by default): an ended auction listed again
            # with the same identity is re-opened before the comparison, so it
            # is "still listed" and ends when it really disappears.
            if REAPPEAR_FIX and prev_ts is not None:
                from . import lifecycle
                again = {aid: (v[0], v[1], v[2], details[aid][0] or "",
                               variants.get(details[aid][1], details[aid][2]))
                         for aid, v in current.items() if aid not in previous}
                reopened, conflicts = lifecycle.reopen(c, region, house.id, again, ts, prev_ts)
                for i in range(0, len(reopened), lifecycle.CHUNK):
                    part = reopened[i:i + lifecycle.CHUNK]
                    previous.update({row[0]: row[1:] for row in c.execute(
                        "SELECT auction_id, item_id, unit_price, quantity, time_left,"
                        " COALESCE(suffix, ''), expires_lo, first_seen, last_seen, listed_h,"
                        " posted_after FROM auctions WHERE region=? AND house_id=? AND"
                        f" auction_id IN ({','.join('?' * len(part))})",
                        (region, house.id, *part))})
                if conflicts:  # recorded in auction_reopenings, never merged into the row
                    current = {k: v for k, v in current.items() if k not in conflicts}
            # For the cancellation checks (Formulas & methodology (methodology.py) 4.2): per item
            # and suffix, the new auctions by quantity, and the cheapest auction
            # that was listed before and is still listed now.
            reposted: dict[tuple, tuple[int, int]] = {}   # (item, suffix, qty) -> (price, id)
            stayed: dict[tuple, tuple[int, int]] = {}     # (item, suffix) -> (price, id)
            for auction_id, (item_id, price, qty, _tl) in current.items():
                if price is None:
                    continue
                suffix = details[auction_id][0] or ""
                if auction_id in previous:
                    key = (item_id, suffix)
                    if key not in stayed or price < stayed[key][0]:
                        stayed[key] = (price, auction_id)
                else:
                    key = (item_id, suffix, qty)
                    if key not in reposted or price < reposted[key][0]:
                        reposted[key] = (price, auction_id)
            sales: dict[int, list[int]] = {}  # item_id -> [sold, sold_value, unknown, expired]

            def add(item_id, kind, qty, price):
                s = sales.setdefault(item_id, [0, 0, 0, 0])
                if kind == "sold":
                    s[0] += qty
                    s[1] += qty * (price or 0)
                elif kind == "unknown":
                    s[2] += qty
                else:
                    s[3] += qty

            ended = []
            for auction_id, (item_id, price, qty, time_left, suffix, lo, first, last, listed,
                             posted_after) in previous.items():
                if auction_id in current:
                    continue
                outcome = guess_outcome(time_left, gap_hours, ts, lo)
                p_sold = None
                if outcome == "unknown" and saleclock.EXACT_CLOCK:
                    # Quant review 1: the listing time and the posting interval
                    # tell when it could run out (saleclock.py)
                    p_sold = saleclock.p_sold(posted_after, first, listed, last, ts)
                    if p_sold is not None and p_sold >= 0.999:
                        outcome = "sold"  # gone before it could have run out
                add(item_id, outcome, qty, price)
                signal = other = None
                if outcome == "sold" and price is not None:
                    signal = ""
                    hit = reposted.get((item_id, suffix, qty))
                    if hit and hit[0] <= price:
                        signal, other = "relist", hit
                    else:
                        hit = stayed.get((item_id, suffix))
                        if hit and hit[0] <= price * CANCEL_UNDERCUT:
                            signal, other = "undercut", hit
                # The explanation of the outcome is written when it is shown
                # (outcome_reason), from these columns.
                ended.append((ts, outcome, qty if outcome == "sold" else 0, signal,
                              other[1] if other else None,
                              p_sold if outcome == "unknown" else None,
                              region, house.id, auction_id))
            c.executemany(
                "UPDATE auctions SET ended_at=?, outcome=?, sold_quantity=sold_quantity+?,"
                " cancel_signal=?, cancel_ref=?, p_sold=? "
                "WHERE region=? AND house_id=? AND auction_id=?", ended)

            # Auctions still listed: only what changes (quantity, time left,
            # last seen); new ones: the whole row. The item details of an
            # auction never change, so they are written once.
            updates, inserts = [], []
            for auction_id, (item_id, price, qty, time_left) in current.items():
                old = previous.get(auction_id)
                if old is not None:
                    if qty < old[2]:
                        add(item_id, "sold", old[2] - qty, price)  # partial purchase
                    lo = max(old[5] or 0, low_bound(time_left, ts)) if EXPIRY_CLOCK else None
                    updates.append((qty, qty, time_left, ts, lo, region, house.id, auction_id))
                else:
                    suffix, bonus_lists, modifiers = details[auction_id]
                    inserts.append((region, house.id, auction_id, item_id, price, qty, qty,
                                    time_left, ts, ts, suffix,
                                    variants.get(bonus_lists, modifiers),
                                    low_bound(time_left, ts) if EXPIRY_CLOCK else None,
                                    saleclock.listed_hours(time_left, ts, prev_ts), prev_ts))
            c.executemany(
                "UPDATE auctions SET sold_quantity = sold_quantity + MAX(quantity - ?, 0),"
                " quantity = ?, time_left = ?, last_seen = ?, expires_lo = ?"
                " WHERE region=? AND house_id=? AND auction_id=?", updates)
            # Seen again after it had ended (a scan missed it): listed again.
            c.executemany(
                "INSERT INTO auctions (region, house_id, auction_id, item_id, unit_price,"
                " start_quantity, quantity, time_left, first_seen, last_seen, suffix,"
                " variant_id, expires_lo, listed_h, posted_after)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)"
                " ON CONFLICT(region, house_id, auction_id) DO UPDATE SET"
                " sold_quantity = sold_quantity + MAX(quantity - excluded.quantity, 0),"
                " quantity = excluded.quantity, time_left = excluded.time_left,"
                " last_seen = excluded.last_seen, expires_lo = excluded.expires_lo", inserts)

            new_count = sum(1 for auction_id in current if auction_id not in previous)
            total_value = sum((e[1] or 0) * e[2] for e in current.values())
            c.execute("UPDATE snapshots SET items=?, total_value=?, new_auctions=?,"
                      " ended_auctions=? WHERE id=?",
                      (len(prepared.item_rows), total_value, new_count, len(ended),
                       snapshot_id))

            # 3. Hourly sales totals. Sales are counted in the hour of the
            # snapshot that noticed them. The first snapshot of a house has no
            # "previous" to compare with, so it never produces sales.
            c.executemany(
                "INSERT INTO sales_hourly VALUES (?,?,?,?,?,?,?,?)"
                " ON CONFLICT(region, house_id, item_id, hour) DO UPDATE SET"
                " sold=sold+excluded.sold, sold_value=sold_value+excluded.sold_value,"
                " unknown=unknown+excluded.unknown, expired=expired+excluded.expired",
                [(region, house.id, item_id, hour, *s) for item_id, s in sales.items()])
        return True

    def items_without_name(self, limit: int, now: datetime | None = None) -> list[int]:
        """Item ids seen on the AH that still need a name lookup.

        That is items never looked up (or whose lookup failed, since failures
        are not saved), plus items Blizzard did not know (empty name) once
        their last try is a week old.
        """
        retry_before = int((now or datetime.now()).timestamp()) - 7 * 86400
        rows = self.conn.execute(
            "SELECT item_id FROM (SELECT DISTINCT item_id FROM item_snapshots) a"
            " LEFT JOIN items i USING (item_id)"
            " WHERE i.item_id IS NULL OR (i.name = '' AND i.fetched_at < ?)"
            " OR (i.name != '' AND i.sell_price IS NULL)"  # details added later (vendor price)
            " ORDER BY i.item_id IS NOT NULL LIMIT ?", (retry_before, limit)).fetchall()
        return [r[0] for r in rows]

    def save_items(self, items: list[tuple], now: datetime) -> None:
        """items: (item_id, name, quality[, sell_price, item_class, item_subclass,
        item_level])."""
        ts = int(now.timestamp())
        rows = []
        for it in items:
            it = tuple(it) + (None,) * (7 - len(it))
            item_id, name, quality, sell, klass, sub, level = it[:7]
            rows.append((item_id, name, quality, ts, sell, klass, sub, level))
        with self._tx():  # history.db's lock only (see prune_auctions)
            self.conn.executemany(
                "INSERT OR REPLACE INTO items (item_id, name, quality, fetched_at, sell_price,"
                " item_class, item_subclass, item_level) VALUES (?,?,?,?,?,?,?,?)", rows)

    # -- pre-computed totals ---------------------------------------------------
    # Totals per scan (snapshots.items / total_value / new_auctions /
    # ended_auctions) and per item per scan (item_snapshots) are written by
    # record(). The two latest_* tables hold the "all houses" totals.

    def unify_factions(self, region: str | None = None,
                       hours: list[int] | None = None) -> int:
        """Combine the stored downloads by market, hour by hour.

        For every hour, the latest scan of each house in that hour is taken
        and the houses of the same market (server type and faction,
        markets.py) are added up into faction_item_hourly and faction_hourly
        (their faction column holds the market key). With `hours` only those
        hours (unix time of their start) are rebuilt, else everything.
        Returns the number of (market, hour) rows written.
        """
        # Days already thinned (thin_scans, thin_market_hours) keep their sums.
        floor = self.thinned_before()
        where, args = ["s.taken_at >= ?"], [floor]
        if region:
            where.append("s.region = ?")
            args.append(region)
        if hours is not None:
            if not hours:
                return 0
            where.append(f"(s.taken_at - s.taken_at % 3600) IN ({','.join('?' * len(hours))})")
            args += list(hours)
        c = self.conn
        with self._tx():
            if hours is None and region is None:
                c.execute("DELETE FROM meta WHERE key = 'markets_changed'")
            c.execute("DROP TABLE IF EXISTS temp.unify_scans")
            c.execute(
                "CREATE TEMP TABLE unify_scans AS SELECT id, region, house_id, faction, hour,"
                " taken_at, auctions, total_value, download_seconds FROM (SELECT s.id, s.region,"
                f" s.house_id, {markets.MARKET_SQL} AS faction,"
                " s.taken_at - s.taken_at % 3600 AS hour, s.taken_at, s.auctions,"
                " s.total_value, s.download_seconds,"
                " ROW_NUMBER() OVER (PARTITION BY s.region, s.house_id,"
                "   s.taken_at - s.taken_at % 3600 ORDER BY s.taken_at DESC) AS rn"
                " FROM snapshots s LEFT JOIN houses h"
                " ON h.region = s.region AND h.house_id = s.house_id"
                f" WHERE {' AND '.join(where)}) WHERE rn = 1", args)
            # New / disappeared since the previous unified hour of each house:
            # the scans of the house after its last scan of an earlier hour.
            c.execute("ALTER TABLE temp.unify_scans ADD COLUMN new_auctions INTEGER")
            c.execute("ALTER TABLE temp.unify_scans ADD COLUMN ended_auctions INTEGER")
            c.execute(
                "UPDATE temp.unify_scans SET (new_auctions, ended_auctions) = ("
                " SELECT SUM(s.new_auctions), SUM(s.ended_auctions) FROM snapshots s"
                " WHERE s.region = unify_scans.region AND s.house_id = unify_scans.house_id"
                " AND s.taken_at <= unify_scans.taken_at AND s.taken_at > COALESCE("
                "  (SELECT MAX(p.taken_at) FROM snapshots p WHERE p.region = unify_scans.region"
                "   AND p.house_id = unify_scans.house_id AND p.taken_at < unify_scans.hour),"
                "  -1))")
            keys = "SELECT DISTINCT region, faction, hour FROM temp.unify_scans"
            for table in ("faction_item_hourly", "faction_hourly"):
                if hours is None and region is None:
                    c.execute(f"DELETE FROM {table} WHERE hour >= ?", (floor,))
                else:
                    c.execute(f"DELETE FROM {table} WHERE (region, faction, hour) IN ({keys})")
            c.execute(
                "INSERT INTO faction_item_hourly SELECT u.region, u.faction, u.hour, i.item_id,"
                " COUNT(*), MIN(i.min_price),"
                " CAST(SUM(i.median_price * i.quantity) / NULLIF(SUM(CASE WHEN i.median_price"
                "   IS NOT NULL THEN i.quantity END), 0) AS INTEGER),"
                " SUM(i.quantity), SUM(i.auctions), SUM(i.total_value)"
                " FROM temp.unify_scans u JOIN item_snapshots i ON i.snapshot_id = u.id"
                " GROUP BY u.region, u.faction, u.hour, i.item_id")
            written = c.execute(
                "INSERT INTO faction_hourly SELECT u.region, u.faction, u.hour, MAX(u.taken_at),"
                " COUNT(*), SUM(u.auctions), (SELECT COUNT(*) FROM faction_item_hourly f"
                "   WHERE f.region = u.region AND f.faction = u.faction AND f.hour = u.hour),"
                " SUM(u.total_value), SUM(u.new_auctions), SUM(u.ended_auctions),"
                " MAX(u.download_seconds) FROM temp.unify_scans u"
                " GROUP BY u.region, u.faction, u.hour").rowcount
            c.execute("DROP TABLE temp.unify_scans")
        return written

    def compute_kpis(self, region: str | None = None, progress=None) -> int:
        """Refresh the per item selling statistics (see kpis.py).
        progress(done, total, text) tells how far it got (see kpis.compute_kpis)."""
        from . import kpis
        written = kpis.compute_kpis(self.conn, region, progress=progress)
        self.set_meta("kpis_v2_computed_at", str(int(datetime.now().timestamp())))
        return written

    def needs_kpis(self) -> bool:
        """True when there are scans but the statistics were never computed."""
        return (self.get_meta("kpis_v2_computed_at") is None
                and self.conn.execute("SELECT 1 FROM snapshots LIMIT 1").fetchone() is not None)

    def needs_unify(self) -> bool:
        """True when stored scans are not combined by market yet."""
        if self.get_meta("markets_changed"):
            return True
        return bool(self.conn.execute(
            "SELECT 1 FROM snapshots s WHERE s.taken_at >= ? AND NOT EXISTS (SELECT 1 FROM"
            " faction_hourly f WHERE f.region = s.region"
            " AND f.hour = s.taken_at - s.taken_at % 3600) LIMIT 1", (self.thinned_before(),)
        ).fetchone())

    def refresh_latest_totals(self, region: str | None = None) -> None:
        """Totals of the latest scan of every house, per faction and per region."""
        regions = [region] if region else [r[0] for r in self.conn.execute(
            "SELECT DISTINCT region FROM snapshots")]
        # The latest scan of every house of the region, with its faction.
        latest = (f"SELECT s.id, {markets.MARKET_SQL} AS faction, s.taken_at,"
                  " s.auctions, s.total_value FROM snapshots s"
                  " LEFT JOIN houses h ON h.region = s.region AND h.house_id = s.house_id"
                  " WHERE s.region = ? AND s.taken_at = (SELECT MAX(taken_at) FROM snapshots l"
                  " WHERE l.region = s.region AND l.house_id = s.house_id)")
        with self._stats_tx():
            for reg in regions:
                for table in ("latest_item_totals", "latest_variant_totals",
                              "latest_faction_totals", "latest_totals"):
                    self.conn.execute(f"DELETE FROM {table} WHERE region = ?", (reg,))
                self.conn.execute(
                    "INSERT INTO latest_item_totals SELECT ?, l.faction, i.item_id,"
                    " SUM(i.auctions), SUM(i.quantity), SUM(i.total_value), MIN(i.min_price)"
                    f" FROM item_snapshots i JOIN ({latest}) l ON l.id = i.snapshot_id"
                    " GROUP BY l.faction, i.item_id", (reg, reg))
                self.conn.execute(
                    "INSERT INTO latest_variant_totals SELECT ?, l.faction, v.item_id, v.suffix,"
                    " SUM(v.auctions), SUM(v.quantity), SUM(v.total_value), MIN(v.min_price)"
                    f" FROM variant_snapshots v JOIN ({latest}) l ON l.id = v.snapshot_id"
                    " GROUP BY l.faction, v.item_id, v.suffix", (reg, reg))
                self.conn.execute(
                    "INSERT INTO latest_faction_totals SELECT ?, l.faction, MAX(l.taken_at),"
                    " COUNT(*), COALESCE(SUM(l.auctions), 0),"
                    " (SELECT COUNT(*) FROM latest_item_totals t WHERE t.region = ?"
                    "  AND t.faction = l.faction), SUM(l.total_value)"
                    f" FROM ({latest}) l GROUP BY l.faction", (reg, reg, reg))
                self.conn.execute(
                    "INSERT INTO latest_totals SELECT ?, MAX(data_time), COALESCE(SUM(houses), 0),"
                    " COALESCE(SUM(auctions), 0),"
                    " (SELECT COUNT(DISTINCT item_id) FROM latest_item_totals WHERE region = ?),"
                    " SUM(total_value) FROM latest_faction_totals WHERE region = ?",
                    (reg, reg, reg))

    def backfill_totals(self) -> int:
        """Compute totals for scans stored without them (older versions).

        Uses the auctions table, so for scans whose ended auctions were
        already pruned (keep_auction_days) the values are approximate.
        Returns the number of scans that were completed.
        """
        c = self.conn
        missing = c.execute(
            "SELECT id, region, house_id, taken_at FROM snapshots"
            " WHERE items IS NULL OR total_value IS NULL OR new_auctions IS NULL"
            " OR ended_auctions IS NULL OR EXISTS (SELECT 1 FROM item_snapshots i"
            " WHERE i.snapshot_id = snapshots.id AND i.total_value IS NULL)").fetchall()
        for snapshot_id, region, house_id, ts in missing:
            listed = ("FROM auctions WHERE region = ? AND house_id = ?"
                      " AND first_seen <= ? AND last_seen >= ?")
            args = (region, house_id, ts, ts)
            with c:
                values = dict(c.execute(
                    f"SELECT item_id, SUM(unit_price * quantity) {listed} GROUP BY item_id",
                    args))
                c.executemany(
                    "UPDATE item_snapshots SET total_value = ?"
                    " WHERE snapshot_id = ? AND item_id = ? AND total_value IS NULL",
                    [(v, snapshot_id, item_id) for item_id, v in values.items()])
                c.execute(
                    "UPDATE snapshots SET"
                    " items = COALESCE(items, (SELECT COUNT(*) FROM item_snapshots"
                    "   WHERE snapshot_id = :id)),"
                    " total_value = COALESCE(total_value, (SELECT SUM(total_value)"
                    "   FROM item_snapshots WHERE snapshot_id = :id)),"
                    " new_auctions = COALESCE(new_auctions, (SELECT COUNT(*) FROM auctions"
                    "   WHERE region = :r AND house_id = :h AND first_seen = :ts)),"
                    " ended_auctions = COALESCE(ended_auctions, (SELECT COUNT(*) FROM auctions"
                    "   WHERE region = :r AND house_id = :h AND ended_at = :ts))"
                    " WHERE id = :id",
                    {"id": snapshot_id, "r": region, "h": house_id, "ts": ts})
        has_latest = c.execute("SELECT 1 FROM latest_totals LIMIT 1").fetchone()
        if missing or not has_latest:
            self.refresh_latest_totals()
        return len(missing)

    # -- Database Cleanup ------------------------------------------------------
    def _scan_signature(self, snapshot_id: int) -> str:
        """Fingerprint of a stored scan from its per-item totals."""
        h = hashlib.sha1()
        for row in self.conn.execute(
                "SELECT item_id, quantity, auctions, COALESCE(min_price, -1)"
                " FROM item_snapshots WHERE snapshot_id = ? ORDER BY item_id", (snapshot_id,)):
            h.update(b"%d:%d:%d:%d;" % row)
        return h.hexdigest()

    def find_duplicate_scans(self) -> list[int]:
        """Scans identical to the previous scan of the same house (the newer copies).

        Two scans are identical when they have the same data fingerprint, or,
        for scans saved without one, the same number of auctions and exactly
        the same per-item quantities, auction counts and lowest prices, with
        no new and no disappeared auctions in between.
        """
        duplicates = []
        houses = self.conn.execute("SELECT DISTINCT region, house_id FROM snapshots").fetchall()
        for region, house_id in houses:
            scans = self.conn.execute(
                "SELECT id, auctions, content_hash, new_auctions, ended_auctions"
                " FROM snapshots WHERE region = ? AND house_id = ? ORDER BY taken_at",
                (region, house_id)).fetchall()
            kept = None  # (auctions, content_hash, signature) of the last kept scan
            for scan_id, auctions, content_hash, new, ended in scans:
                signature = self._scan_signature(scan_id)
                if kept is not None:
                    same_hash = content_hash is not None and content_hash == kept[1]
                    same_items = (auctions == kept[0] and signature == kept[2]
                                  and not new and not ended)
                    if same_hash or same_items:
                        duplicates.append(scan_id)
                        continue  # compare the next scan with the older kept one
                kept = (auctions, content_hash, signature)
        return duplicates

    def delete_scans(self, scan_ids: list[int], progress=None) -> None:
        """Delete scans and combine the faction totals of their hours again.

        progress(text, done, total) reports each step (done/total = None
        when it cannot be counted)."""
        progress = progress or (lambda *_args: None)
        hours: set[int] = set()
        for i in range(0, len(scan_ids), 500):
            chunk = scan_ids[i:i + 500]
            hours.update(r[0] for r in self.conn.execute(
                "SELECT DISTINCT taken_at - taken_at % 3600 FROM snapshots"
                f" WHERE id IN ({','.join('?' * len(chunk))})", chunk))
        step = 50
        with self._tx():
            for i in range(0, len(scan_ids), step):
                progress("removing their prices", i, len(scan_ids))
                chunk = scan_ids[i:i + step]
                marks = ",".join("?" * len(chunk))
                for table in ("item_snapshots", "variant_snapshots"):
                    self.conn.execute(f"DELETE FROM {table} WHERE snapshot_id IN ({marks})",
                                      chunk)
                self.conn.execute(f"DELETE FROM snapshots WHERE id IN ({marks})", chunk)
            # Auctions seen in a deleted copy were also in the older scan it
            # copied: point them back at a scan that still exists.
            progress("updating the auctions that pointed at them", None, None)
            self._repair_scan_references()
        ordered = sorted(hours)
        for i in range(0, len(ordered), 24):
            progress("combining the faction totals of those hours again", i, len(ordered))
            self.unify_factions(hours=ordered[i:i + 24])
        progress("refreshing the latest totals", None, None)
        self.refresh_latest_totals()

    def repair_scan_references(self) -> int:
        """Point auction times that name a deleted scan at a scan that exists.

        Returns how many auctions were changed.
        """
        with self._tx():
            return self._repair_scan_references()

    def _repair_scan_references(self) -> int:
        def scan_exists(column: str) -> str:
            return (f"EXISTS (SELECT 1 FROM snapshots s WHERE s.region = auctions.region"
                    f" AND s.house_id = auctions.house_id AND s.taken_at = auctions.{column})")

        def nearest(column: str, op: str, agg: str) -> str:
            return (f"(SELECT {agg}(s.taken_at) FROM snapshots s WHERE s.region = auctions.region"
                    f" AND s.house_id = auctions.house_id AND s.taken_at {op} auctions.{column})")

        changed = 0
        # Last seen in a deleted copy: the scan it copied (the latest one before).
        # First seen / ended in a deleted scan: the next scan that exists.
        for column, op, agg in (("last_seen", "<=", "MAX"), ("first_seen", ">=", "MIN"),
                                ("ended_at", ">=", "MIN")):
            target = nearest(column, op, agg)
            changed += self.conn.execute(
                f"UPDATE auctions SET {column} = {target}"
                f" WHERE {column} IS NOT NULL AND NOT {scan_exists(column)}"
                f" AND {target} IS NOT NULL").rowcount
        # Keep first_seen <= last_seen.
        self.conn.execute("UPDATE auctions SET last_seen = first_seen WHERE last_seen < first_seen")
        return changed

    def add_api_requests(self, timestamps: list[float]) -> None:
        per_minute: dict[int, int] = {}
        for t in timestamps:
            minute = int(t) - int(t) % 60
            per_minute[minute] = per_minute.get(minute, 0) + 1
        with self._tx():  # history.db's lock only (see prune_auctions)
            self.conn.executemany(
                "INSERT INTO api_requests VALUES (?, ?) ON CONFLICT(minute)"
                " DO UPDATE SET count = count + excluded.count", per_minute.items())

    def get_meta(self, key: str) -> str | None:
        row = self.conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row[0] if row else None

    def set_meta(self, key: str, value: str) -> None:
        with self._tx():
            self.conn.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (key, value))

    def set_last_run_requests(self, count: int, when: datetime) -> None:
        with self._tx():  # history.db's lock only (see prune_auctions)
            self.conn.executemany("INSERT OR REPLACE INTO meta VALUES (?, ?)", [
                ("last_run_requests", str(count)),
                ("last_run_at", str(int(when.timestamp())))])

    def api_request_times(self, since: float) -> list[float]:
        """Approximate request times since `since` (one per request, at its minute)."""
        out: list[float] = []
        for minute, count in self.conn.execute(
                "SELECT minute, count FROM api_requests WHERE minute >= ?", (int(since) - 60,)):
            out.extend([float(minute)] * count)
        return out

    def prune_auctions(self, keep_days: int, now: datetime) -> None:
        """Delete individual ended auctions older than keep_days.

        The summaries (item_snapshots, sales_hourly) are kept forever.
        """
        if keep_days <= 0:
            return
        cutoff = int(now.timestamp()) - keep_days * 86400
        # House by house, so the index on (region, house_id, ended_at) finds
        # only the auctions to delete; one statement for all houses read the
        # whole index every download (minutes, holding the write lock).
        houses = self.conn.execute(
            "SELECT region, house_id FROM snapshots GROUP BY 1, 2"
            " UNION SELECT region, house_id FROM houses").fetchall()
        # history.db's write lock only (write_tx): Python's implicit BEGIN
        # IMMEDIATE (`with self.conn:`) locks every attached file, so the
        # download waited here for the statistics job's stats.db lock (2.5
        # minutes on 2026-12-07 while the daily sums were added up).
        with self._tx():
            for region, house_id in houses:
                gone = self.conn.execute(
                    "DELETE FROM auctions INDEXED BY ix_auctions_ended WHERE region=?"
                    " AND house_id=? AND ended_at IS NOT NULL AND ended_at < ?",
                    (region, house_id, cutoff)).rowcount
                if gone > 0:
                    # The deletion boundary (A2-01 review P0-55b): the ends
                    # before it may be gone, so kpis never adds those
                    # rollup days up again from the surviving rows.
                    key = f"{PRUNED_BEFORE_KEY}{region}:{house_id}"
                    old = self.conn.execute("SELECT value FROM meta WHERE key=?",
                                            (key,)).fetchone()
                    self.conn.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)",
                                      (key, str(max(cutoff, int(old[0]) if old else 0))))
            self.conn.execute("DELETE FROM api_requests WHERE minute < ?",
                              (int(now.timestamp()) - 90 * 86400,))

    def prune_ingame(self, keep_days: int, now: datetime) -> int:
        """In-game scans older than keep_days: delete their auctions without a
        seller (other players' auctions, matched with the API already). Your
        own auctions (with a seller: My auctions) and the scans' totals stay.
        Returns the rows deleted."""
        if keep_days <= 0:
            return 0
        cutoff = int(now.timestamp()) - keep_days * 86400
        try:
            scans = [r[0] for r in self.conn.execute(
                "SELECT scan_id FROM addon_scans WHERE started_at < ?", (cutoff,))]
        except sqlite3.OperationalError:
            return 0
        deleted = 0
        for scan_id in scans:  # one short transaction per scan (primary key range)
            with self._addon_tx():
                deleted += self.conn.execute(
                    "DELETE FROM addon_auctions WHERE scan_id = ?"
                    " AND COALESCE(seller, '') = ''", (scan_id,)).rowcount
        return deleted


    SCANS_THINNED_KEY = "scans_thinned_before"
    HOURS_THINNED_KEY = "hours_thinned_before"

    def thinned_before(self) -> int:
        """Unix time before which the scans keep only the first of each house
        and day (thin_scans) or the market sums one row per day
        (thin_market_hours): 0 when nothing was thinned. Combining by market
        never rebuilds those days (from the few scans left)."""
        values = [self.get_meta(k) for k in (self.SCANS_THINNED_KEY, self.HOURS_THINNED_KEY)]
        return max([int(v) for v in values if v and v.isdigit()] or [0])

    def thin_scans(self, keep_days: int, now: datetime) -> int:
        """Scans older than keep_days (whole UTC days): keep only the first
        scan of each house and day, with its per-item summaries
        (item_snapshots, variant_snapshots); the others are deleted. The
        market sums made from them (faction_item_hourly, sales, statistics)
        stay. One short transaction per house and day. Returns the scans
        deleted."""
        if keep_days <= 0:
            return 0
        cutoff = (int(now.timestamp()) // 86400 - keep_days) * 86400
        since = self.thinned_before()
        if cutoff <= since:
            return 0
        days: dict = {}
        for sid, region, house_id, taken_at in self.conn.execute(
                "SELECT id, region, house_id, taken_at FROM snapshots"
                " WHERE taken_at >= ? AND taken_at < ? ORDER BY region, house_id, taken_at",
                (since, cutoff)):
            days.setdefault((region, house_id, taken_at // 86400), []).append(sid)
        deleted = 0
        for scans in days.values():
            extra = scans[1:]  # the first scan of the day stays
            if not extra:
                continue
            marks = ",".join("?" * len(extra))
            with self._tx():
                for table in ("item_snapshots", "variant_snapshots"):
                    self.conn.execute(f"DELETE FROM {table} WHERE snapshot_id IN ({marks})",
                                      extra)
                deleted += self.conn.execute(f"DELETE FROM snapshots WHERE id IN ({marks})",
                                             extra).rowcount
        with self._tx():
            self.conn.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)",
                              (self.SCANS_THINNED_KEY, str(cutoff)))
        if deleted:
            log.info("Kept one scan per house and day before %s: %d scans removed",
                     datetime.fromtimestamp(cutoff, timezone.utc).date(), deleted)
        return deleted

    def thin_market_hours(self, keep_days: int, now: datetime) -> int:
        """Market hours older than keep_days (whole UTC days): the hourly rows
        of faction_item_hourly and faction_hourly of each day become one row
        at the start of the day: the average of the hours (lowest price,
        median, quantity, auctions, value), the most houses, and for
        faction_hourly the sums of new and ended auctions. One short
        transaction per day. Returns the days made daily."""
        if keep_days <= 0:
            return 0
        cutoff = (int(now.timestamp()) // 86400 - keep_days) * 86400
        value = self.get_meta(self.HOURS_THINNED_KEY)
        since = int(value) if value and value.isdigit() else 0
        if cutoff <= since:
            return 0
        # The markets (faction_hourly is small: one row per market and hour);
        # every query below reads one market's hours by its primary key.
        markets_days = sorted({(r, f, h - h % 86400) for r, f, h in self.conn.execute(
            "SELECT region, faction, hour FROM faction_hourly WHERE hour >= ? AND hour < ?",
            (since, cutoff))})
        item_days = [(r, f, d) for r, f, d in markets_days if self.conn.execute(
            "SELECT 1 FROM faction_item_hourly WHERE region = ? AND faction = ? AND hour > ?"
            " AND hour < ? LIMIT 1", (r, f, d, d + 86400)).fetchone()]
        hour_days = [(r, f, d) for r, f, d in markets_days if self.conn.execute(
            "SELECT 1 FROM faction_hourly WHERE region = ? AND faction = ? AND hour > ?"
            " AND hour < ? LIMIT 1", (r, f, d, d + 86400)).fetchone()]
        c = self.conn
        items_sql = (
            "SELECT region, faction, ?, item_id, MAX(houses), CAST(AVG(min_price) AS INTEGER),"
            " CAST(AVG(median_price) AS INTEGER), CAST(AVG(quantity) AS INTEGER),"
            " CAST(AVG(auctions) AS INTEGER), CAST(AVG(total_value) AS INTEGER)"
            " FROM faction_item_hourly WHERE region = ? AND faction = ? AND hour >= ?"
            " AND hour < ? GROUP BY item_id")
        hours_sql = (
            "SELECT region, faction, ?, MAX(data_time), MAX(houses),"
            " CAST(AVG(auctions) AS INTEGER), CAST(AVG(items) AS INTEGER),"
            " CAST(AVG(total_value) AS INTEGER), SUM(new_auctions), SUM(ended_auctions),"
            " MAX(download_seconds) FROM faction_hourly WHERE region = ? AND faction = ?"
            " AND hour >= ? AND hour < ? GROUP BY region, faction")
        days = set()
        for table, sql, todo in (("faction_item_hourly", items_sql, item_days),
                                 ("faction_hourly", hours_sql, hour_days)):
            for region, faction, day in todo:
                args = (region, faction, day, day + 86400)
                with self._tx():
                    rows = c.execute(sql, (day, *args)).fetchall()
                    c.execute(f"DELETE FROM {table} WHERE region = ? AND faction = ?"
                              " AND hour >= ? AND hour < ?", args)
                    if rows:
                        c.executemany(f"INSERT INTO {table} VALUES"
                                      f" ({','.join('?' * len(rows[0]))})", rows)
                days.add(day)
        with self._tx():
            c.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)",
                      (self.HOURS_THINNED_KEY, str(cutoff)))
        if days:
            log.info("Market hours before %s kept as one row per day: %d day(s)",
                     datetime.fromtimestamp(cutoff, timezone.utc).date(), len(days))
        return len(days)


# -- Database management (Maintenance page) -------------------------------------------------
# Average bytes of one stored row, used when SQLite cannot measure its tables
# (the dbstat table is not in every SQLite build).
ITEM_ROW_BYTES = 40
VARIANT_ROW_BYTES = 55


def raw_file(data_dir: Path, region: str, house_id: int, taken_at: int) -> Path:
    """Where storage.save_snapshot wrote the raw data of a download."""
    when = datetime.fromtimestamp(taken_at, timezone.utc)
    return (data_dir / "snapshots" / region / when.strftime("%Y-%m-%d")
            / f"{when.strftime('%H%M')}_house_{house_id}.json.gz")


def _row_bytes(conn, table: str, rows: int, fallback: int) -> float:
    if rows <= 0:
        return fallback
    try:
        size = conn.execute("SELECT SUM(pgsize) FROM dbstat WHERE name = ?", (table,)).fetchone()[0]
    except sqlite3.OperationalError:
        return fallback
    return size / rows if size else fallback


def list_downloads(conn, data_dir: Path | None = None) -> list[dict]:
    """Every stored download (one scan of one house), newest first.

    size_db is an estimate of the space its rows take in history.db; size_raw
    is the size of its raw .json.gz file (0 when it was already deleted).
    """
    rows = conn.execute(
        "SELECT s.id, s.region, s.house_id, COALESCE(h.name, '') AS house,"
        " COALESCE(h.faction, '') AS faction, s.taken_at, s.auctions, s.items,"
        " s.total_value, s.new_auctions, s.ended_auctions, s.download_seconds,"
        " COALESCE(h.server_type, 'pve') AS server_type"
        " FROM snapshots s LEFT JOIN houses h ON h.region = s.region AND h.house_id = s.house_id"
        " ORDER BY s.taken_at DESC, s.region, s.house_id").fetchall()
    cols = ("id", "region", "house_id", "house", "faction", "taken_at", "auctions", "items",
            "total_value", "new_auctions", "ended_auctions", "download_seconds", "server_type")
    variants = dict(conn.execute(
        "SELECT snapshot_id, COUNT(*) FROM variant_snapshots GROUP BY snapshot_id").fetchall())
    item_rows = sum(r[7] or 0 for r in rows)
    item_bytes = _row_bytes(conn, "item_snapshots", item_rows, ITEM_ROW_BYTES)
    variant_bytes = _row_bytes(conn, "variant_snapshots", sum(variants.values()),
                               VARIANT_ROW_BYTES)
    out = []
    for r in rows:
        d = dict(zip(cols, r))
        d["variants"] = variants.get(d["id"], 0)
        d["size_db"] = int((d["items"] or 0) * item_bytes + d["variants"] * variant_bytes)
        d["size_raw"] = 0
        if data_dir is not None:
            try:
                d["size_raw"] = raw_file(data_dir, d["region"], d["house_id"],
                                         d["taken_at"]).stat().st_size
            except OSError:
                pass
        out.append(d)
    return out


def delete_raw_files(data_dir: Path, scans: list[tuple[str, int, int]], archive_root=None,
                     houses: dict | None = None, progress=None):
    """The raw files of deleted (region, house_id, taken_at) downloads: MOVED to the
    archive (default <data>/archive/market-data) with a checked copy and a manifest
    record, never deleted (product owner decision of 20 Dec 2026). A file the
    archive cannot take stays in the data folder. `houses`: archive.house_markets,
    for the market in the manifest. Returns archive.MoveResult (also written to
    <data>/archive-status.json)."""
    from . import archive

    data_dir = Path(data_dir)
    root = Path(archive_root) if archive_root else archive.archive_folder(data_dir)
    result = archive.MoveResult(
        "delete_downloads", at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    items, result.missing = archive.raw_items(data_dir, scans, houses)
    archive.move_to_archive(data_dir, root, items, result,
                            reason="download deleted (Maintenance > Database management)",
                            progress=progress)
    if items:
        archive.write_status(data_dir, result)
    return result


# Tables emptied by "Clear database". Item names and API request counts are
# kept: names would cost thousands of API requests to look up again, and the
# request counts are needed to stay under Blizzard's hourly limit.
CLEARED_TABLES = ("item_snapshots", "variant_snapshots", "snapshots", "auctions",
                  "sales_hourly", "latest_item_totals", "latest_variant_totals",
                  "latest_faction_totals", "latest_totals", "faction_item_hourly",
                  "faction_hourly", "item_kpis", "kpi_rollup_state", "kpi_daily", "kpi_hours",
                  "kpi_to_sell", "kpi_listed", "kpi_posted", "kpi_stacks", "kpi_price_daily",
                  "kpi_calibration",
                  "addon_scans", "addon_auctions", "addon_sellers", "my_auction_results")


def clear_history_file(path: Path, progress=None) -> None:
    """Delete all price, auction and sales history from the database file.
    progress(text, done, total) reports each step."""
    progress = progress or (lambda *_args: None)
    if not path.exists():
        return
    conn = sqlite3.connect(path, timeout=60)
    try:
        parts = dbfiles.attach_all(conn, path)
        existing = {r[0] for r in conn.execute("SELECT name FROM main.sqlite_master")}
        for part in parts:
            existing |= {r[0] for r in conn.execute(f"SELECT name FROM {part}.sqlite_master")}
        tables = [t for t in CLEARED_TABLES if t in existing]
        with conn:
            for i, table in enumerate(tables):
                progress(f"emptying {table}", i, len(tables))
                conn.execute(f"DELETE FROM {table}")
        progress("giving the disk space back (can take a few minutes)", None, None)
        conn.execute("VACUUM main")  # give the disk space back
        for part in parts:
            conn.execute(f"VACUUM {part}")
    finally:
        conn.close()
