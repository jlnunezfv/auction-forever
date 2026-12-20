"""Read-only queries used by the dashboard window. Kept free of any UI code."""

from __future__ import annotations

import gzip
import json
import re
import sqlite3
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from . import dbfiles, kpis, markets
from .history import outcome_reason

SNAPSHOT_COLUMNS = ("taken_at", "house", "faction", "auctions", "items", "total_value",
                    "new_auctions", "ended_auctions", "download_seconds")

# Columns of the auctions list. Keys are safe to put in ORDER BY.
# The Result column: the stored outcome, with 'sold' split by the
# cancellation checks (see HistoryDB.record and kpis.py).
RESULT_SQL = ("CASE WHEN a.outcome = 'sold' AND a.cancel_signal = 'relist' THEN 'reposted'"
              " WHEN a.outcome = 'sold' AND a.cancel_signal = 'undercut' THEN 'cancelled'"
              " ELSE a.outcome END")

AUCTION_COLUMNS = {
    "auction_id": "a.auction_id",
    "item_id": "a.item_id",
    "item_name": "i.name",
    "quantity": "a.quantity",
    "unit_price": "a.unit_price",
    "total_value": "(a.unit_price * a.quantity)",
    "time_left": "a.time_left",
    "first_seen": "a.first_seen",
    "last_seen": "a.last_seen",
    "outcome": RESULT_SQL,
    "suffix": "COALESCE(a.suffix, '')",
    "house_id": "a.house_id",
}

# Sorting by item name also sorts by suffix ("Cloak of the Bear" < "Cloak of the Eagle").
# "base_name" is the item alone and "suffix" the modifier alone.
AUCTION_SORT = {**AUCTION_COLUMNS,
                "item_name": "(COALESCE(i.name, '') || ' ' || COALESCE(a.suffix, ''))",
                "base_name": "i.name", "wowhead_name": "w.name"}

MODES = ("listed", "new", "ended")
# Longest time an auction can stay listed (48 h in the game), with a margin.
MAX_LISTED_HOURS = 72

# Columns of the items list.
ITEM_COLUMNS = {
    "item_id": "x.item_id",
    "item_name": "i.name",
    "auctions": "x.auctions",
    "quantity": "x.quantity",
    "total_value": "x.total_value",
    "min_price": "x.min_price",
    "suffix": "x.suffix",
}
# Selling statistics (kpis.py) added to every items() row, after the suffix.
ITEM_KPI_COLUMNS = ("max_price", "floor_price", "sell_prob_8h", "sell_prob_24h", "grade",
                    "velocity_per_hour", "days_of_supply", "units_below_max",
                    "min_price_now", "price_vs_normal", "p25", "p50", "p75", "p90",
                    "cancel_share", "trend_3d_vs_14d", "best_hours_utc",
                    "median_hours_to_sell", "ended_auctions")
ITEM_COLUMNS.update({k: f"k.{k}" for k in ITEM_KPI_COLUMNS})
ITEM_SORT = {**ITEM_COLUMNS, "item_name": "(COALESCE(i.name, '') || ' ' || x.suffix)",
             "base_name": "i.name", "wowhead_name": "w.name"}


# The houses of the same market as house ? of region ? (markets.py).
_SAME_MARKET = (f"SELECT h.house_id FROM houses h WHERE h.region = ? AND {markets.MARKET_SQL} ="
                f" (SELECT {markets.MARKET_SQL} FROM houses h WHERE h.region = ? AND"
                " h.house_id = ?)")


def kpi_scope(snapshot, faction: str | None = None) -> str:
    """Which item_kpis scope matches what the Items window shows: the market
    (markets.py) of the scan, or the market given as `faction`."""
    if isinstance(snapshot, FactionScan):
        return snapshot.faction
    if snapshot is not None:
        return snapshot.market
    return faction or "all"


def format_money(copper: int | None) -> str:
    """12345678 -> '1,234g 56s 78c'."""
    if copper is None:
        return ""
    copper = int(copper)
    if copper < 0:
        return "-" + format_money(-copper)
    gold, rest = divmod(copper, 10000)
    silver, cop = divmod(rest, 100)
    if gold:
        return f"{gold:,}g {silver:02d}s {cop:02d}c"
    if silver:
        return f"{silver}s {cop:02d}c"
    return f"{cop}c"


def parse_ids(text: str) -> list[int]:
    """'123, 456 789' -> [123, 456, 789]. Non-numbers are ignored."""
    parts = text.replace(",", " ").replace(";", " ").split()
    return [int(p) for p in parts if p.isdigit()]


@dataclass
class Snapshot:
    id: int
    region: str
    house_id: int
    house: str
    faction: str
    taken_at: int
    auctions: int
    items: int | None
    total_value: int | None
    new_auctions: int | None
    ended_auctions: int | None
    download_seconds: float | None = None
    market: str = ""        # the market of the house (markets.py)


@dataclass
class FactionScan:
    """All houses of one market (server type + faction, markets.py) combined
    for one hour (see unify_factions). faction holds the market key."""
    region: str
    faction: str
    hour: int
    taken_at: int          # newest scan used
    houses: int
    auctions: int
    items: int | None
    total_value: int | None
    new_auctions: int | None
    ended_auctions: int | None
    download_seconds: float | None = None
    # (snapshot id, house id, scan time, previous scan time or None), loaded on demand
    members: list | None = None

    @property
    def id(self) -> str:
        return f"{self.region}|{self.faction}|{self.hour}"

    @property
    def house(self) -> str:
        return markets.long_name(self.faction)

    @property
    def market(self) -> str:
        return self.faction


@dataclass
class ApiUsage:
    last_run: int | None
    last_run_at: int | None
    last_hour: int
    last_day: int


# Book: how far the expected sales reach, and the colour of each band.
BOOK_HORIZONS = ((1, "1 h", "#8fd18f"), (2, "2 h", "#b5e3b5"), (8, "8 h", "#d6f0d6"),
                 (24, "24 h", "#eef9ee"))


def sells_within(cheaper: int, cumulative: int, velocity: float | None) -> str:
    """When the units of a book row are expected to be bought, buyers taking
    the cheapest first at `velocity` units per hour: "1 h" if the whole row
    is bought within an hour, "2 h"... "later" after 24 hours."""
    if not velocity:
        return "no sales data"
    for hours, label, _colour in BOOK_HORIZONS:
        if cumulative <= velocity * hours:
            return label
        if cheaper < velocity * hours:
            return f"part in {label}"
    return "later"


# Which item names the lists show: Blizzard's (items) or Wowhead's
# (wowhead_names, imported from a file), falling back to Blizzard's.
NAME_SOURCES = ("blizzard", "wowhead")
_ITEMS_JOIN = re.compile(r"LEFT JOIN items i ON i\.item_id = (\w+\.item_id)")


READ_CACHE_KB = 64 * 1024  # page cache of each reading connection
_KEPT = threading.local()


class _KeptConnection(sqlite3.Connection):
    """close() keeps it open for the next query of the same thread."""

    parts_attached: tuple = ()  # stats.db / addon.db attached (dbfiles.py)

    def close(self):
        if self.in_transaction:
            self.rollback()


def close_kept_connections() -> None:
    """Really close the reading connections of this thread."""
    for conn in (getattr(_KEPT, "conns", None) or {}).values():
        sqlite3.Connection.close(conn)
    _KEPT.conns = {}


class DashboardData:
    def __init__(self, db_path: Path):
        self.db_path = db_path
        self.name_source = "blizzard"

    def _names(self, sql: str) -> str:
        """Use the chosen item names in `sql` and add the Wowhead name join."""
        if self.name_source == "wowhead":
            sql = sql.replace("i.name", "COALESCE(NULLIF(w.name, ''), i.name)")
        return _ITEMS_JOIN.sub(r"\g<0> LEFT JOIN wowhead_names w ON w.item_id = \1", sql)

    def _connect(self) -> sqlite3.Connection | None:
        """A read-only connection, kept open per thread: its page cache stays
        warm between the queries of the window (close() does not close it)."""
        if not self.db_path.exists():
            return None
        kept = getattr(_KEPT, "conns", None)
        if kept is None:
            kept = _KEPT.conns = {}
        key = str(self.db_path)
        conn = kept.get(key)
        if conn is None:
            conn = sqlite3.connect(f"file:{self.db_path.as_posix()}?mode=ro", uri=True,
                                   timeout=30, factory=_KeptConnection)
            conn.execute(f"PRAGMA cache_size=-{READ_CACHE_KB}")
            conn.execute("PRAGMA temp_store=MEMORY")
            kept[key] = conn
        if len(getattr(conn, "parts_attached", ())) < len(dbfiles.PARTS):
            # The computed data (stats.db) and the in-game and your own data
            # (addon.db), dbfiles.py; split at start-up, perhaps after this
            # connection was opened.
            try:
                conn.parts_attached = dbfiles.attach_all(conn, self.db_path, readonly=True)
            except sqlite3.Error:
                conn.parts_attached = ()
        conn.row_factory = None
        return conn

    def api_usage(self, now: float | None = None) -> ApiUsage:
        """Requests in the last download, the last hour and the last 24 hours."""
        now = time.time() if now is None else now
        conn = self._connect()
        if conn is None:
            return ApiUsage(None, None, 0, 0)
        try:
            meta = dict(conn.execute(
                "SELECT key, value FROM meta WHERE key IN ('last_run_requests', 'last_run_at')"))
            hour, day = conn.execute(
                "SELECT COALESCE(SUM(CASE WHEN minute > ? THEN count END), 0),"
                " COALESCE(SUM(count), 0) FROM api_requests WHERE minute > ?",
                (int(now) - 3600 - 60, int(now) - 86400 - 60)).fetchone()
        except sqlite3.OperationalError:
            return ApiUsage(None, None, 0, 0)
        finally:
            conn.close()
        last = meta.get("last_run_requests")
        at = meta.get("last_run_at")
        return ApiUsage(int(last) if last else None, int(at) if at else None, hour, day)

    def house_status(self) -> tuple[int, dict | None]:
        """(houses the API listed at the last download, the last change or None).

        The change is {"at": unix time, "new": [...], "missing": [...]}.
        """
        conn = self._connect()
        if conn is None:
            return 0, None
        try:
            meta = dict(conn.execute(
                "SELECT key, value FROM meta WHERE key LIKE 'known_houses_%'"
                " OR key LIKE 'house_changes_%'"))
        except sqlite3.OperationalError:
            return 0, None
        finally:
            conn.close()
        known = sum(len(json.loads(v)) for k, v in meta.items() if k.startswith("known_"))
        changes = [json.loads(v) for k, v in meta.items() if k.startswith("house_changes_")]
        latest = max(changes, key=lambda c: c.get("at", 0)) if changes else None
        return known, latest

    def faction_scans(self, limit: int | None = None,
                      hours: int | None = None) -> list[FactionScan]:
        """Downloads combined by faction, newest first. hours=N reads only the N
        latest downloads (data hours) from the database; None reads them all."""
        conn = self._connect()
        if conn is None:
            return []
        where, args = "", []
        if hours:
            where = ("WHERE hour >= COALESCE((SELECT hour FROM (SELECT DISTINCT hour"
                     " FROM faction_hourly ORDER BY hour DESC LIMIT 1 OFFSET ?)), 0)")
            args.append(hours - 1)
        try:
            rows = conn.execute(
                "SELECT region, faction, hour, data_time, houses, auctions, items, total_value,"
                f" new_auctions, ended_auctions, download_seconds FROM faction_hourly {where}"
                " ORDER BY hour DESC, faction LIMIT ?", (*args, limit or -1)).fetchall()
        except sqlite3.OperationalError:
            return []
        finally:
            conn.close()
        scans = [FactionScan(*r) for r in rows]
        scans.sort(key=lambda x: (-x.hour, markets.order(x.faction)))
        return scans

    def faction_members(self, scan: FactionScan) -> list[tuple]:
        """The house scans combined in `scan`:
        (snapshot id, house id, scan time, previous scan time of the house or None)."""
        if scan.members is not None:
            return scan.members
        conn = self._connect()
        if conn is None:
            return []
        try:
            rows = conn.execute(
                "SELECT id, house_id, taken_at FROM (SELECT s.id, s.house_id, s.taken_at,"
                " ROW_NUMBER() OVER (PARTITION BY s.house_id ORDER BY s.taken_at DESC) AS rn"
                " FROM snapshots s JOIN houses h ON h.region = s.region"
                f" AND h.house_id = s.house_id WHERE s.region = ? AND {markets.MARKET_SQL} = ?"
                " AND s.taken_at >= ? AND s.taken_at < ?) WHERE rn = 1 ORDER BY house_id",
                (scan.region, scan.faction, scan.hour, scan.hour + 3600)).fetchall()
            members = []
            for snapshot_id, house_id, ts in rows:
                prev = conn.execute(
                    "SELECT MAX(taken_at) FROM snapshots WHERE region=? AND house_id=?"
                    " AND taken_at < ?", (scan.region, house_id, scan.hour)).fetchone()[0]
                members.append((snapshot_id, house_id, ts, prev))
        except sqlite3.OperationalError:
            return []
        finally:
            conn.close()
        scan.members = members
        return members

    def house_snapshot(self, scan: FactionScan, house_id: int) -> Snapshot | None:
        """The scan of one house that is part of a faction scan."""
        for snapshot_id, h, _ts, _prev in self.faction_members(scan):
            if h == house_id:
                return next((x for x in self.snapshots_by_id([snapshot_id])), None)
        return None

    def snapshots_by_id(self, ids: list[int]) -> list[Snapshot]:
        conn = self._connect()
        if conn is None or not ids:
            return []
        try:
            rows = conn.execute(
                "SELECT s.id, s.region, s.house_id, COALESCE(h.name, 'House ' || s.house_id),"
                " COALESCE(h.faction, ''), s.taken_at, s.auctions, s.items, s.total_value,"
                " s.new_auctions, s.ended_auctions, s.download_seconds,"
                f" {markets.MARKET_SQL} FROM snapshots s LEFT JOIN houses h"
                " ON h.region = s.region AND h.house_id = s.house_id"
                f" WHERE s.id IN ({','.join('?' * len(ids))})", ids).fetchall()
        finally:
            conn.close()
        return [Snapshot(*r) for r in rows]

    def snapshots(self, limit: int | None = None, hours: int | None = None) -> list[Snapshot]:
        """House scans, newest first. hours=N reads only the scans of the N
        latest downloads (data hours); None reads them all."""
        conn = self._connect()
        if conn is None:
            return []
        where, args = "", []
        if hours:
            where = ("WHERE s.taken_at >= COALESCE((SELECT h FROM (SELECT DISTINCT"
                     " taken_at - taken_at % 3600 AS h FROM snapshots ORDER BY h DESC"
                     " LIMIT 1 OFFSET ?)), 0)")
            args.append(hours - 1)
        try:
            rows = conn.execute(
                "SELECT s.id, s.region, s.house_id, COALESCE(h.name, 'House ' || s.house_id),"
                " COALESCE(h.faction, ''), s.taken_at, s.auctions, s.items, s.total_value,"
                " s.new_auctions, s.ended_auctions, s.download_seconds,"
                f" {markets.MARKET_SQL} FROM snapshots s LEFT JOIN houses h"
                f" ON h.region = s.region AND h.house_id = s.house_id {where}"
                " ORDER BY s.taken_at DESC, s.house_id LIMIT ?", (*args, limit or -1)).fetchall()
        except sqlite3.OperationalError:
            return []  # database is still being created
        finally:
            conn.close()
        return [Snapshot(*r) for r in rows]

    def name_status(self) -> tuple[int, int, int, int]:
        """Item names: (items seen, with a name, unknown to Blizzard, still to load)."""
        conn = self._connect()
        if conn is None:
            return 0, 0, 0, 0
        try:
            row = conn.execute(
                "SELECT COUNT(*), COALESCE(SUM(i.name <> ''), 0), COALESCE(SUM(i.name = ''), 0),"
                " COALESCE(SUM(i.item_id IS NULL), 0)"
                " FROM (SELECT DISTINCT item_id FROM item_snapshots) a"
                " LEFT JOIN items i USING (item_id)").fetchone()
        except sqlite3.OperationalError:
            return 0, 0, 0, 0
        finally:
            conn.close()
        return tuple(row)

    def latest_totals(self) -> tuple[int | None, int, int | None]:
        """(data time, auctions, total value) of the latest scan of every house."""
        conn = self._connect()
        if conn is None:
            return None, 0, None
        try:
            row = conn.execute("SELECT MAX(data_time), COALESCE(SUM(auctions), 0),"
                               " SUM(total_value) FROM latest_totals").fetchone()
        except sqlite3.OperationalError:
            return None, 0, None
        finally:
            conn.close()
        return row

    def faction_totals(self) -> list[tuple]:
        """Per faction, the latest scan of each of its houses added up:
        (faction, data time, houses, auctions, items, total value)."""
        conn = self._connect()
        if conn is None:
            return []
        try:
            return conn.execute(
                "SELECT faction, MAX(data_time), SUM(houses), SUM(auctions), SUM(items),"
                " SUM(total_value) FROM latest_faction_totals GROUP BY faction"
                " ORDER BY CASE faction WHEN 'alliance' THEN 0 WHEN 'horde' THEN 1 ELSE 2 END"
            ).fetchall()
        except sqlite3.OperationalError:
            return []
        finally:
            conn.close()

    def previous_scan_time(self, snapshot) -> int | None:
        """Time of the scan of the same house that came before `snapshot`
        (for a faction scan: the newest previous scan of its houses).

        New and disappeared auctions of `snapshot` are relative to that scan.
        """
        if isinstance(snapshot, FactionScan):
            prevs = [p for *_x, p in self.faction_members(snapshot) if p]
            return max(prevs) if prevs else None
        conn = self._connect()
        if conn is None:
            return None
        try:
            row = conn.execute(
                "SELECT MAX(taken_at) FROM snapshots WHERE region=? AND house_id=?"
                " AND taken_at < ?", (snapshot.region, snapshot.house_id,
                                      snapshot.taken_at)).fetchone()
        finally:
            conn.close()
        return row[0] if row else None

    def items(self, snapshot: Snapshot | None, item_ids: list[int] | None = None,
              name: str = "", sort: str = "total_value", descending: bool = True,
              limit: int = 5000, by_suffix: bool = False,
              faction: str | None = None) -> tuple[list[tuple], int]:
        """Per item totals: (item_id, name, auctions, quantity, total_value, min_price,
        suffix, *ITEM_KPI_COLUMNS).

        The selling statistics are the latest ones (computed after the last
        download) of the matching house, faction or the whole region.

        snapshot=None adds up the latest scan of every house, or of every
        house of `faction` (alliance, horde, neutral) when given. by_suffix=True
        gives one row per item and suffix ("of the Bear"...) for items that
        have suffixes; suffix is "" otherwise.
        """
        totals = ("SUM(auctions) AS auctions, SUM(quantity) AS quantity,"
                  " SUM(total_value) AS total_value, MIN(min_price) AS min_price")
        if isinstance(snapshot, FactionScan):
            ids = [m[0] for m in self.faction_members(snapshot)] or [-1]
            marks = ",".join("?" * len(ids))
            source = (f"SELECT item_id, '' AS suffix, {totals} FROM item_snapshots"
                      f" WHERE snapshot_id IN ({marks}) GROUP BY item_id")
            args = list(ids)
            if by_suffix:
                source = (f"SELECT item_id, suffix, {totals} FROM variant_snapshots"
                          f" WHERE snapshot_id IN ({marks}) GROUP BY item_id, suffix UNION ALL"
                          f" SELECT item_id, '' AS suffix, {totals} FROM item_snapshots"
                          f" WHERE snapshot_id IN ({marks}) AND item_id NOT IN (SELECT item_id"
                          f" FROM variant_snapshots WHERE snapshot_id IN ({marks}))"
                          " GROUP BY item_id")
                args = ids * 3
        elif snapshot is not None:
            plain = ("SELECT item_id, '' AS suffix, auctions, quantity, total_value, min_price"
                     " FROM item_snapshots WHERE snapshot_id = ?")
            args: list = [snapshot.id]
            if by_suffix:
                plain = (f"SELECT item_id, suffix, auctions, quantity, total_value, min_price"
                         f" FROM variant_snapshots WHERE snapshot_id = ? UNION ALL {plain}"
                         " AND item_id NOT IN (SELECT item_id FROM variant_snapshots"
                         " WHERE snapshot_id = ?)")
                args = [snapshot.id, snapshot.id, snapshot.id]
            source = plain
        else:  # pre-computed after every download
            only = "faction = ?" if faction else "1=1"
            fargs = [faction] if faction else []
            source = (f"SELECT item_id, '' AS suffix, {totals}"
                      f" FROM latest_item_totals WHERE {only} GROUP BY item_id")
            args = list(fargs)
            if by_suffix:
                source = (f"SELECT item_id, suffix, {totals} FROM latest_variant_totals"
                          f" WHERE {only} GROUP BY item_id, suffix UNION ALL"
                          f" SELECT item_id, '' AS suffix, {totals} FROM latest_item_totals"
                          f" WHERE {only} AND item_id NOT IN (SELECT item_id"
                          f" FROM latest_variant_totals WHERE {only}) GROUP BY item_id")
                args = fargs * 3
        where, where_args = ["1=1"], []
        if item_ids:
            where.append(f"x.item_id IN ({','.join('?' * len(item_ids))})")
            where_args += item_ids
        for word in name.split():
            where.append("(COALESCE(i.name, '') || ' ' || x.suffix) LIKE ? ESCAPE '\\'")
            escaped = word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            where_args.append(f"%{escaped}%")
        order = ITEM_SORT.get(sort, "x.total_value")
        direction = "DESC" if descending else "ASC"
        join_args = [kpi_scope(snapshot, faction)]
        region_cond = ""
        if snapshot is not None:
            region_cond = " AND k.region = ?"
            join_args.append(snapshot.region)
        sql = (f"FROM ({source}) x LEFT JOIN items i ON i.item_id = x.item_id"
               f" LEFT JOIN item_kpis k ON k.item_id = x.item_id AND k.suffix = x.suffix"
               f" AND k.scope = ?{region_cond}"
               f" WHERE {' AND '.join(where)}")
        args = args + join_args + where_args
        conn = self._connect()
        if conn is None:
            return [], 0
        try:
            total = conn.execute(self._names(f"SELECT COUNT(*) {sql}"), args).fetchone()[0]
            rows = conn.execute(self._names(
                f"SELECT {', '.join(ITEM_COLUMNS.values())}, w.name {sql}"
                f" ORDER BY {order} IS NULL, {order} {direction}, x.item_id, x.suffix LIMIT ?"),
                args + [limit]).fetchall()
        except sqlite3.OperationalError:
            return [], 0
        finally:
            conn.close()
        return rows, total

    def auctions(self, snapshot: Snapshot, mode: str = "listed",
                 auction_ids: list[int] | None = None, item_ids: list[int] | None = None,
                 name: str = "",
                 sort: str = "auction_id", descending: bool = False,
                 limit: int = 2000, result: str = "") -> tuple[list[tuple], int]:
        """Auctions of one snapshot. Returns (rows, total matching rows).

        mode: listed = on the AH at that moment, new = first seen in that
        snapshot, ended = gone in that snapshot (sold, expired or unknown).
        Quantity is the quantity the last time the auction was seen.
        result: only auctions with that Result (sold, reposted, cancelled,
        expired, unknown, or "listed" for the ones still listed).
        """
        if mode not in MODES:
            raise ValueError(mode)
        if isinstance(snapshot, FactionScan):
            # Every house of the faction at its scan of that hour; new and
            # disappeared since the house's previous unified hour.
            scans = [(house_id, ts, prev if prev is not None else -1)
                     for _sid, house_id, ts, prev in self.faction_members(snapshot)]
        else:
            # One house: new = first seen in this scan, ended = gone in it.
            scans = [(snapshot.house_id, snapshot.taken_at, snapshot.taken_at - 1)]
        # One indexed query per house, put together with UNION ALL (an OR
        # between houses makes SQLite read every auction of the faction).
        parts, args = [], []
        for house_id, ts, prev in scans:
            # Only the key, read from the index itself; the rows are fetched
            # by primary key afterwards.
            part = ("SELECT region, house_id, auction_id FROM auctions INDEXED BY"
                    " ix_auctions_ended WHERE region = ? AND house_id = ?")
            if mode == "ended":
                parts.append(part + " AND ended_at > ? AND ended_at <= ?")
                args += [snapshot.region, house_id, prev, ts]
            else:
                # Listed at ts: first seen at ts or before, and still listed
                # or ended after ts (both read from the index itself). An
                # auction lasts 48 hours at most, so it also ended before
                # ts + MAX_LISTED_HOURS and was first seen after
                # ts - MAX_LISTED_HOURS: this keeps the index ranges short.
                since = prev if mode == "new" else ts - MAX_LISTED_HOURS * 3600
                parts.append(part + " AND ended_at IS NULL AND first_seen <= ?"
                             " AND first_seen > ?")
                args += [snapshot.region, house_id, ts, since]
                parts.append(part + " AND ended_at > ? AND ended_at < ? AND first_seen <= ?"
                             " AND first_seen > ?")
                args += [snapshot.region, house_id, ts, ts + MAX_LISTED_HOURS * 3600, ts,
                         since]
        source = (" UNION ALL ".join(parts)
                  or "SELECT region, house_id, auction_id FROM auctions WHERE 0")
        where: list[str] = []
        if auction_ids:
            where.append(f"a.auction_id IN ({','.join('?' * len(auction_ids))})")
            args += auction_ids
        if item_ids:
            where.append(f"a.item_id IN ({','.join('?' * len(item_ids))})")
            args += item_ids
        if name.strip():
            # Words in any order: "silk cloth" matches "Silk Cloth" and "Cloth of Silk".
            for word in name.split():
                where.append("(COALESCE(i.name, '') || ' ' || COALESCE(a.suffix, ''))"
                             " LIKE ? ESCAPE '\\'")
                escaped = word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
                args.append(f"%{escaped}%")
        order = AUCTION_SORT.get(sort, "a.auction_id")
        direction = "DESC" if descending else "ASC"
        if result:
            # "listed" = still on the auction house (no result yet).
            where.append(f"COALESCE({RESULT_SQL}, 'listed') = ?")
            args.append(result)
        sql_where = " AND ".join(where) or "1=1"

        conn = self._connect()
        if conn is None:
            return [], 0
        try:
            join = (f"FROM ({source}) k JOIN auctions a ON a.region = k.region"
                    " AND a.house_id = k.house_id AND a.auction_id = k.auction_id"
                    " LEFT JOIN items i ON i.item_id = a.item_id")
            if where:
                total = conn.execute(self._names(f"SELECT COUNT(*) {join} WHERE {sql_where}"),
                                     args).fetchone()[0]
            else:  # counted on the index alone
                total = conn.execute(f"SELECT COUNT(*) FROM ({source})", args).fetchone()[0]
            rows = conn.execute(self._names(
                f"SELECT {', '.join(AUCTION_COLUMNS.values())}, w.name {join}"
                f" WHERE {sql_where} ORDER BY {order} IS NULL, {order} {direction},"
                f" a.auction_id LIMIT ?"), args + [limit]).fetchall()
        except sqlite3.OperationalError:
            return [], 0  # database from an older version not upgraded yet
        finally:
            conn.close()
        return rows, total

    def book(self, region: str, house_id: int, item_id: int, ts: int) -> list[tuple]:
        """The order book of one item in the auction house (market) of a
        house: every auction of it (any modifier) listed in that house's scan
        of `ts`, and in the other houses of the market in the same hour,
        cheapest first.

        Rows: (auction_id, item_name, suffix, quantity, unit_price, total,
        time_left, first_seen, last_seen, result, wowhead_name).
        """
        conn = self._connect()
        if conn is None:
            return []
        try:
            return conn.execute(self._names(
                "SELECT a.auction_id, i.name, COALESCE(a.suffix, ''), a.quantity, a.unit_price,"
                f" a.unit_price * a.quantity, a.time_left, a.first_seen, a.last_seen,"
                f" {RESULT_SQL}, w.name FROM auctions a LEFT JOIN items i ON i.item_id = a.item_id"
                " WHERE a.region = ? AND a.item_id = ?"
                " AND a.first_seen <= ? AND a.first_seen > ? AND (a.house_id = ? AND"
                " a.last_seen >= ? OR a.house_id <> ? AND a.last_seen >= ? AND a.house_id IN"
                f" ({_SAME_MARKET})) ORDER BY a.unit_price IS NULL, a.unit_price, a.auction_id"),
                (region, item_id, ts, ts - MAX_LISTED_HOURS * 3600, house_id, ts, house_id,
                 ts - ts % 3600, region, region, house_id)).fetchall()
        except sqlite3.OperationalError:
            return []
        finally:
            conn.close()

    def item_velocity(self, region: str, house_id: int, item_id: int) -> float | None:
        """Units of the item bought per hour in the auction house (market) of
        that house (all its modifiers together), from the selling statistics;
        None if not computed yet."""
        conn = self._connect()
        if conn is None:
            return None
        try:
            row = conn.execute(
                "SELECT SUM(velocity_per_hour) FROM item_kpis WHERE region=? AND scope=?"
                " AND item_id=?", (region, kpis.market_of_house(conn, region, house_id),
                                   item_id)).fetchone()
        except sqlite3.OperationalError:
            return None
        finally:
            conn.close()
        return row[0] if row else None

    # -- one auction --------------------------------------------------------
    def auction_detail(self, region: str, house_id: int, auction_id: int,
                       snapshot_id: int | None = None) -> dict | None:
        """Everything the database knows about one auction.

        Returns a dict with the keys "auction" (the auctions row), "house",
        "item" (name cache), "market" (the item in the given scan, or the
        last scan the auction was seen in), "scans" (times the auction was
        listed) and "sales" (estimated sales of the item in the hour it ended).
        """
        conn = self._connect()
        if conn is None:
            return None
        conn.row_factory = sqlite3.Row
        try:
            row = conn.execute(
                "SELECT * FROM auctions WHERE region=? AND house_id=? AND auction_id=?",
                (region, house_id, auction_id)).fetchone()
            if row is None:
                return None
            auction = dict(row)
            # The item details and the explanation of the result are not
            # stored in the auction row (compact.py): read and written here.
            auction["bonus_lists"] = auction["modifiers"] = None
            if auction.get("variant_id") is not None:
                v = conn.execute("SELECT bonus_lists, modifiers FROM item_variants"
                                 " WHERE variant_id=?", (auction["variant_id"],)).fetchone()
                if v is not None:
                    auction["bonus_lists"] = v["bonus_lists"] or None
                    auction["modifiers"] = v["modifiers"] or None
            if auction.get("ended_at") and "outcome_reason" not in auction:
                ref = auction.get("cancel_ref")
                auction["outcome_reason"] = outcome_reason(
                    auction["outcome"], auction["time_left"],
                    (auction["ended_at"] - auction["last_seen"]) / 3600,
                    auction.get("cancel_signal"), (None, ref) if ref else None)
            house = conn.execute("SELECT name, faction, server_type FROM houses WHERE region=? AND house_id=?",
                                 (region, house_id)).fetchone()
            item = conn.execute("SELECT name, quality, fetched_at FROM items WHERE item_id=?",
                                (auction["item_id"],)).fetchone()
            scans = [r[0] for r in conn.execute(
                "SELECT taken_at FROM snapshots WHERE region=? AND house_id=?"
                " AND taken_at BETWEEN ? AND ? ORDER BY taken_at",
                (region, house_id, auction["first_seen"], auction["last_seen"]))]
            market_row = None
            if snapshot_id is not None:
                market_row = conn.execute(
                    "SELECT s.id, s.taken_at FROM snapshots s WHERE s.id=?"
                    " AND s.taken_at BETWEEN ? AND ?",
                    (snapshot_id, auction["first_seen"], auction["last_seen"])).fetchone()
            if market_row is None:
                market_row = conn.execute(
                    "SELECT id, taken_at FROM snapshots WHERE region=? AND house_id=?"
                    " AND taken_at=?", (region, house_id, auction["last_seen"])).fetchone()
            market = None
            if market_row is not None:
                m = conn.execute(
                    "SELECT min_price, median_price, quantity, auctions, total_value"
                    " FROM item_snapshots WHERE snapshot_id=? AND item_id=?",
                    (market_row["id"], auction["item_id"])).fetchone()
                if m is not None:
                    market = dict(m)
                    market["taken_at"] = market_row["taken_at"]
                    if auction.get("suffix"):
                        v = conn.execute(
                            "SELECT min_price, median_price, quantity, auctions, total_value"
                            " FROM variant_snapshots WHERE snapshot_id=? AND item_id=?"
                            " AND suffix=?", (market_row["id"], auction["item_id"],
                                              auction["suffix"])).fetchone()
                        market["variant"] = dict(v) if v else None
            sales = None
            if auction["ended_at"]:
                hour = auction["ended_at"] - auction["ended_at"] % 3600
                s = conn.execute(
                    "SELECT sold, sold_value, unknown, expired FROM sales_hourly"
                    " WHERE region=? AND house_id=? AND item_id=? AND hour=?",
                    (region, house_id, auction["item_id"], hour)).fetchone()
                if s is not None:
                    sales = dict(s)
                    sales["hour"] = hour
            auction["result"] = auction["outcome"]
            if auction["outcome"] == "sold":
                auction["result"] = {"relist": "reposted", "undercut": "cancelled"}.get(
                    auction.get("cancel_signal") or "", "sold")
            reasoning = kpis.explain_auction(auction)
            try:
                stats = conn.execute(
                    "SELECT * FROM item_kpis WHERE region=? AND scope=? AND item_id=?"
                    " AND suffix=?", (region, kpis.market_of_house(conn, region, house_id),
                                      auction["item_id"], auction.get("suffix") or "")).fetchone()
                stats = dict(stats) if stats else None
            except sqlite3.OperationalError:  # older database, not computed yet
                stats = None
            try:
                row = conn.execute("SELECT name FROM wowhead_names WHERE item_id=?",
                                   (auction["item_id"],)).fetchone()
                wowhead_name = row[0] if row else None
            except sqlite3.OperationalError:
                wowhead_name = None
            try:
                ingame = conn.execute(
                    "SELECT x.scan_id, x.seller, s.started_at, s.realm, s.house_label"
                    " FROM addon_auctions x JOIN addon_scans s ON s.scan_id = x.scan_id"
                    " WHERE x.auction_id=? AND x.match='matched' AND s.region=?"
                    " AND s.api_house_id=? ORDER BY s.started_at DESC",
                    (auction_id, region, house_id)).fetchall()
                ingame = [dict(r) for r in ingame]
            except sqlite3.OperationalError:  # older database
                ingame = []
        except sqlite3.OperationalError:
            return None
        finally:
            conn.close()
        return {
            "auction": auction,
            "house": dict(house) if house else None,
            "item": dict(item) if item else None,
            "market": market,
            "scans": scans,
            "sales": sales,
            "reasoning": reasoning,
            "stats": stats,
            "wowhead_name": wowhead_name,
            "ingame": ingame,
        }


def raw_file_path(data_dir: Path, region: str, house_id: int, taken_at: int) -> Path:
    """Where the raw API data of a scan is saved (see storage.save_snapshot)."""
    when = datetime.fromtimestamp(taken_at, timezone.utc)
    return (data_dir / "snapshots" / region / when.strftime("%Y-%m-%d")
            / f"{when.strftime('%H%M')}_house_{house_id}.json.gz")


def raw_auction(path: Path, auction_id: int) -> tuple[dict | None, str]:
    """The auction exactly as the API sent it, from a raw scan file.

    Returns (auction or None, "auctions"/"commodities" or a reason it was not found).
    Slow for big houses (the whole file is read): call it off the UI thread.
    """
    if not path.exists():
        return None, "the raw file of this scan is not in the data folder (moved to the" \
                     " archive after the days set in keep_snapshots_days: Maintenance >" \
                     " Restore from archive puts it back; or deleted by an older version)"
    try:
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            payload = json.load(fh)
    except (OSError, ValueError) as exc:
        return None, f"the raw file could not be read: {exc}"
    for kind in ("auctions", "commodities"):
        for auction in payload.get(kind) or ():
            if auction.get("id") == auction_id:
                return auction, kind
    return None, "the auction is not in the raw file of this scan"
