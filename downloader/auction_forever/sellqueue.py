"""Sell queue: what to post next in the game, in order (2.0 redesign, phase 5).

You fill the queue in the app ("Add to sell queue"); the app sends it to
Price Broker Forever with the prices (broker_export.py, field `sellQueue`).
In the game the Price Broker tab lists the queue first, opens its first item
and, after each Post, moves on to the next one by itself.

An entry is one item of one market (market key such as "pve_horde"), with
optionally how many units to post (NULL = all you hold) and a price per unit
(NULL = the price Price Broker suggests). The queue keeps its order
(`position`). An entry leaves the queue by itself once Price Broker posted
its units after it was added (my_posts, imported from the addon's file):
see prune_posted, run at every export.

The table lives in addon.db with the other lists you make (dbfiles.ADDON_TABLES).
"""

from __future__ import annotations

import sqlite3
import time

# Entries sent to the addon at most (the queue is a plan for one game session).
MAX_EXPORT = 200

ADD_SQL = (
    "INSERT INTO my_sell_queue (region, market, item_id, suffix, units, price, position,"
    " added_at) VALUES (?1, ?2, ?3, ?4, ?5, ?6,"
    " (SELECT COALESCE(MAX(position), 0) + 1 FROM my_sell_queue WHERE region = ?1),"
    " ?7) ON CONFLICT (region, market, item_id, suffix) DO UPDATE SET"
    " units = excluded.units, price = excluded.price")
REMOVE_SQL = ("DELETE FROM my_sell_queue WHERE region = ? AND market = ? AND item_id = ?"
              " AND suffix = ?")
CLEAR_SQL = "DELETE FROM my_sell_queue WHERE region = ?"
CLEAR_MARKET_SQL = "DELETE FROM my_sell_queue WHERE region = ? AND market = ?"


def add_args(region: str, market: str, item_id: int, suffix: str = "",
             units: int | None = None, price: int | None = None,
             now: float | None = None) -> tuple:
    """The arguments of ADD_SQL: put an item at the end of the queue (an item
    already queued keeps its place and gets the new units and price)."""
    return (region, market, int(item_id), suffix or "",
            int(units) if units else None, int(price) if price else None,
            int(now or time.time()))


def add(conn: sqlite3.Connection, region: str, market: str, item_id: int, suffix: str = "",
        units: int | None = None, price: int | None = None, now: float | None = None) -> None:
    with conn:
        conn.execute(ADD_SQL, add_args(region, market, item_id, suffix, units, price, now))


def remove(conn: sqlite3.Connection, region: str, market: str, item_id: int,
           suffix: str = "") -> None:
    with conn:
        conn.execute(REMOVE_SQL, (region, market, int(item_id), suffix or ""))


def entries(conn: sqlite3.Connection, region: str, market: str | None = None) -> list[dict]:
    """The queue in order: market, item_id, suffix, name, units, price,
    position, added_at and `posted` (units Price Broker posted since the
    entry was added)."""
    sql = ("SELECT q.market, q.item_id, q.suffix, q.units, q.price, q.position, q.added_at,"
           " (SELECT COALESCE(SUM(p.quantity), 0) FROM my_posts p WHERE p.region = q.region"
           "  AND p.item_id = q.item_id AND p.suffix = q.suffix"
           "  AND (p.market IS NULL OR p.market = q.market)"
           "  AND p.posted_at >= q.added_at) AS posted"
           " FROM my_sell_queue q WHERE q.region = ?")
    args: list = [region]
    if market:
        sql += " AND q.market = ?"
        args.append(market)
    sql += " ORDER BY q.position, q.added_at"
    try:
        cur = conn.execute(sql, args)
    except sqlite3.OperationalError:
        return []   # an older database without the table
    cols = [c[0] for c in cur.description]
    rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    if rows:
        from .broker_export import item_names
        names = item_names(conn)
        for r in rows:
            r["name"] = names.get(r["item_id"]) or ""
    return rows


def is_done(entry: dict) -> bool:
    """Posted all its units (an entry without units: posted any)."""
    posted = entry.get("posted") or 0
    units = entry.get("units")
    return posted > 0 and (not units or posted >= units)


def prune_posted(conn: sqlite3.Connection, region: str) -> int:
    """Takes off the queue the entries Price Broker posted. Returns how many."""
    done = [r for r in entries(conn, region) if is_done(r)]
    if done:
        with conn:
            conn.executemany(REMOVE_SQL, [(region, r["market"], r["item_id"], r["suffix"])
                                          for r in done])
    return len(done)


def export_entries(conn: sqlite3.Connection, region: str) -> list[dict]:
    """The queue as the addon reads it (Data.lua `sellQueue`), in order."""
    out = []
    for r in entries(conn, region)[:MAX_EXPORT]:
        if is_done(r):
            continue
        units = r["units"]
        if units and r["posted"]:
            units = max(1, units - r["posted"])
        out.append({"market": r["market"], "itemID": int(r["item_id"]),
                    "suffix": r["suffix"] or "", "units": units, "price": r["price"],
                    "added": int(r["added_at"]), "name": r["name"]})
    return out
