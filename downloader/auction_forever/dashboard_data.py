"""Read-only queries used by the dashboard window. Kept free of any UI code."""

from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

SNAPSHOT_COLUMNS = ("taken_at", "house", "faction", "auctions", "items", "total_value",
                    "new_auctions", "ended_auctions")

# Columns of the auctions list. Keys are safe to put in ORDER BY.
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
    "outcome": "a.outcome",
}

MODES = ("listed", "new", "ended")

# Columns of the items list.
ITEM_COLUMNS = {
    "item_id": "x.item_id",
    "item_name": "i.name",
    "auctions": "x.auctions",
    "quantity": "x.quantity",
    "total_value": "x.total_value",
    "min_price": "x.min_price",
}


def format_money(copper: int | None) -> str:
    """12345678 -> '1,234g 56s 78c'."""
    if copper is None:
        return ""
    copper = int(copper)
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


@dataclass
class ApiUsage:
    last_run: int | None
    last_run_at: int | None
    last_hour: int
    last_day: int


class DashboardData:
    def __init__(self, db_path: Path):
        self.db_path = db_path

    def _connect(self) -> sqlite3.Connection | None:
        if not self.db_path.exists():
            return None
        conn = sqlite3.connect(f"file:{self.db_path.as_posix()}?mode=ro", uri=True)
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

    def snapshots(self, limit: int = 1000) -> list[Snapshot]:
        conn = self._connect()
        if conn is None:
            return []
        try:
            rows = conn.execute(
                "SELECT s.id, s.region, s.house_id, COALESCE(h.name, 'House ' || s.house_id),"
                " COALESCE(h.faction, ''), s.taken_at, s.auctions, s.items, s.total_value,"
                " s.new_auctions, s.ended_auctions"
                " FROM snapshots s LEFT JOIN houses h"
                " ON h.region = s.region AND h.house_id = s.house_id"
                " ORDER BY s.taken_at DESC, s.house_id LIMIT ?", (limit,)).fetchall()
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

    def previous_scan_time(self, snapshot: Snapshot) -> int | None:
        """Time of the scan of the same house that came before `snapshot`.

        New and disappeared auctions of `snapshot` are relative to that scan.
        """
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
              limit: int = 5000) -> tuple[list[tuple], int]:
        """Per item totals: (item_id, name, auctions, quantity, total_value, min_price).

        snapshot=None adds up the latest scan of every house.
        """
        if snapshot is not None:
            source = ("SELECT item_id, auctions, quantity, total_value, min_price"
                      " FROM item_snapshots WHERE snapshot_id = ?")
            args: list = [snapshot.id]
        else:  # pre-computed after every download
            source = ("SELECT item_id, SUM(auctions) AS auctions, SUM(quantity) AS quantity,"
                      " SUM(total_value) AS total_value, MIN(min_price) AS min_price"
                      " FROM latest_item_totals GROUP BY item_id")
            args = []
        where = ["1=1"]
        if item_ids:
            where.append(f"x.item_id IN ({','.join('?' * len(item_ids))})")
            args += item_ids
        for word in name.split():
            where.append("i.name LIKE ? ESCAPE '\\'")
            escaped = word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            args.append(f"%{escaped}%")
        order = ITEM_COLUMNS.get(sort, "x.total_value")
        direction = "DESC" if descending else "ASC"
        sql = (f"FROM ({source}) x LEFT JOIN items i ON i.item_id = x.item_id"
               f" WHERE {' AND '.join(where)}")
        conn = self._connect()
        if conn is None:
            return [], 0
        try:
            total = conn.execute(f"SELECT COUNT(*) {sql}", args).fetchone()[0]
            rows = conn.execute(
                f"SELECT {', '.join(ITEM_COLUMNS.values())} {sql}"
                f" ORDER BY {order} IS NULL, {order} {direction}, x.item_id LIMIT ?",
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
                 limit: int = 2000) -> tuple[list[tuple], int]:
        """Auctions of one snapshot. Returns (rows, total matching rows).

        mode: listed = on the AH at that moment, new = first seen in that
        snapshot, ended = gone in that snapshot (sold, expired or unknown).
        Quantity is the quantity the last time the auction was seen.
        """
        if mode not in MODES:
            raise ValueError(mode)
        where = ["a.region = ?", "a.house_id = ?"]
        args: list = [snapshot.region, snapshot.house_id]
        ts = snapshot.taken_at
        if mode == "listed":
            where.append("a.first_seen <= ? AND a.last_seen >= ?")
            args += [ts, ts]
        elif mode == "new":
            where.append("a.first_seen = ?")
            args.append(ts)
        else:
            where.append("a.ended_at = ?")
            args.append(ts)
        if auction_ids:
            where.append(f"a.auction_id IN ({','.join('?' * len(auction_ids))})")
            args += auction_ids
        if item_ids:
            where.append(f"a.item_id IN ({','.join('?' * len(item_ids))})")
            args += item_ids
        if name.strip():
            # Words in any order: "silk cloth" matches "Silk Cloth" and "Cloth of Silk".
            for word in name.split():
                where.append("i.name LIKE ? ESCAPE '\\'")
                escaped = word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
                args.append(f"%{escaped}%")
        order = AUCTION_COLUMNS.get(sort, "a.auction_id")
        direction = "DESC" if descending else "ASC"
        sql_where = " AND ".join(where)

        conn = self._connect()
        if conn is None:
            return [], 0
        try:
            join = "FROM auctions a LEFT JOIN items i ON i.item_id = a.item_id"
            total = conn.execute(f"SELECT COUNT(*) {join} WHERE {sql_where}",
                                 args).fetchone()[0]
            rows = conn.execute(
                f"SELECT {', '.join(AUCTION_COLUMNS.values())} {join}"
                f" WHERE {sql_where} ORDER BY {order} IS NULL, {order} {direction},"
                f" a.auction_id LIMIT ?", args + [limit]).fetchall()
        except sqlite3.OperationalError:
            return [], 0  # database from an older version not upgraded yet
        finally:
            conn.close()
        return rows, total
