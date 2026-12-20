"""Sell queue: what to post next in the game, in order (2.0 redesign, phase 5).

You fill the queue in the app ("Add to sell queue"); the app sends it to
Price Broker Forever (broker_export.py, field `sellQueue`). In the game the
Price Broker tab lists the queue first, opens its first item and, after
each Post, moves on to the next one by itself.

An entry is the intention to sell one item of one market (market key such
as "pve_horde", always the market of the row it was added from, never the
market the window happens to show), with optionally how many units to post
(NULL = all you hold). It is not a price: since report 45 (PR A1, PO
decision 9) the addon always decides the price live. A price stored by an
earlier version stays in the database untouched but is not sent.

Adding an item already in the queue never changes it (no silent overwrite,
report 45 E): it keeps its units, stored price, position and added_at, and
the caller reports "already in the queue". The one exception is an entry
already fully posted ("done"): adding it again is a new decision, so it is
re-armed (armed_at = now, its units = the new ones, at the end of the
queue) and reaches the addon again (report 45 E2). Units posted count from
armed_at (added_at for an entry never re-armed), in the app and, through
the exported `added`, in the addon. Only `update` (an explicit edit by the
user) changes the units of a pending entry.

An entry leaves the queue by itself once Price Broker posted its units
after it was armed (my_posts, imported from the addon's file): see
prune_posted, run at every export. Only posts of the entry's own market
count; a post whose market is unknown counts for no entry.

The table lives in addon.db with the other lists you make (dbfiles.ADDON_TABLES).
"""

from __future__ import annotations

import sqlite3
import time

# Entries sent to the addon at most (the queue is a plan for one game session).
MAX_EXPORT = 200

# Units of the entry's item posted in the entry's market since it was armed
# (a correlated subquery on my_sell_queue `q`).
POSTED_SQL = ("(SELECT COALESCE(SUM(p.quantity), 0) FROM my_posts p WHERE p.region = q.region"
              " AND p.item_id = q.item_id AND p.suffix = q.suffix AND p.market = q.market"
              " AND p.posted_at >= COALESCE(q.armed_at, q.added_at))")

# Insert a new entry at the end of the queue. An entry already there is kept
# as it is, unless it is done (posted all its units): then it is re-armed.
ADD_SQL = (
    "INSERT INTO my_sell_queue AS q (region, market, item_id, suffix, units, price, position,"
    " added_at, armed_at) VALUES (?1, ?2, ?3, ?4, ?5, NULL,"
    " (SELECT COALESCE(MAX(position), 0) + 1 FROM my_sell_queue WHERE region = ?1),"
    " ?6, NULL) ON CONFLICT (region, market, item_id, suffix) DO UPDATE SET"
    " units = excluded.units, armed_at = excluded.added_at, position = excluded.position"
    f" WHERE {POSTED_SQL} > 0 AND (q.units IS NULL OR {POSTED_SQL} >= q.units)")
# The explicit edit of a pending entry by the user (the only path that changes it).
UPDATE_SQL = ("UPDATE my_sell_queue SET units = ? WHERE region = ? AND market = ? AND"
              " item_id = ? AND suffix = ?")
REMOVE_SQL = ("DELETE FROM my_sell_queue WHERE region = ? AND market = ? AND item_id = ?"
              " AND suffix = ?")
CLEAR_SQL = "DELETE FROM my_sell_queue WHERE region = ?"
CLEAR_MARKET_SQL = "DELETE FROM my_sell_queue WHERE region = ? AND market = ?"


def add_args(region: str, market: str, item_id: int, suffix: str = "",
             units: int | None = None, now: float | None = None) -> tuple:
    """The arguments of ADD_SQL (no price: the addon decides it live)."""
    return (region, market, int(item_id), suffix or "", int(units) if units else None,
            int(now or time.time()))


def add(conn: sqlite3.Connection, region: str, market: str, item_id: int, suffix: str = "",
        units: int | None = None, price: int | None = None, now: float | None = None) -> None:
    """Add an item (see ADD_SQL). `price` only stores a price for a new entry,
    as versions before report 45 did (tests, legacy data): it is never sent
    to the addon, never replaces the price of an entry already queued and is
    never put on an entry queued again (re-armed: armed_at is set)."""
    with conn:
        before = conn.total_changes
        conn.execute(ADD_SQL, add_args(region, market, item_id, suffix, units, now))
        if price and conn.total_changes > before:
            conn.execute("UPDATE my_sell_queue SET price = ? WHERE region = ? AND market = ?"
                         " AND item_id = ? AND suffix = ? AND price IS NULL"
                         " AND armed_at IS NULL",
                         (int(price), region, market, int(item_id), suffix or ""))


def update(conn: sqlite3.Connection, region: str, market: str, item_id: int, suffix: str = "",
           units: int | None = None) -> None:
    """The user's explicit edit of an entry's units (None = all you hold)."""
    with conn:
        conn.execute(UPDATE_SQL, (int(units) if units else None, region, market, int(item_id),
                                  suffix or ""))


def remove(conn: sqlite3.Connection, region: str, market: str, item_id: int,
           suffix: str = "") -> None:
    with conn:
        conn.execute(REMOVE_SQL, (region, market, int(item_id), suffix or ""))


def entries(conn: sqlite3.Connection, region: str, market: str | None = None) -> list[dict]:
    """The queue in order: market, item_id, suffix, name, units, price (stored,
    not sent), position, added_at, armed_at (added_at when never re-armed)
    and `posted` (units Price Broker posted in the entry's market since it
    was armed)."""
    sql = ("SELECT q.market, q.item_id, q.suffix, q.units, q.price, q.position, q.added_at,"
           f" COALESCE(q.armed_at, q.added_at) AS armed_at, {POSTED_SQL} AS posted"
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
    """The queue as the addon reads it (Data.lua `sellQueue`), in order.
    Never a price (PO decision 9): the addon decides it live. `added` is the
    time the entry was armed, from which the addon counts the units posted
    (so a re-armed entry is not taken as done by the posts before it).
    `units` is the entry's TOTAL, never the units left: the addon subtracts
    what it posted since `added` itself (Queue.lua Posted / UnitsLeft /
    IsDone), so subtracting here too would count those posts twice
    (independent review of PR A1, P1-1)."""
    out = []
    for r in entries(conn, region)[:MAX_EXPORT]:
        if is_done(r):
            continue
        out.append({"market": r["market"], "itemID": int(r["item_id"]),
                    "suffix": r["suffix"] or "", "units": r["units"], "price": None,
                    "added": int(r["armed_at"]), "name": r["name"]})
    return out


def state(rows: list[dict], market: str, item_id: int, suffix: str = "") -> str:
    """What adding this item would do to the queue `rows` (entries()):
    "new", "rearm" (done: queued again) or "queued" (pending: kept)."""
    for r in rows:
        if (r["market"] == market and int(r["item_id"]) == int(item_id)
                and (r["suffix"] or "") == (suffix or "")):
            return "rearm" if is_done(r) else "queued"
    return "new"


def plan(rows: list[dict], wanted: list[dict]) -> dict[str, list[dict]]:
    """Sorts the rows to add (item_id, suffix, units, market, name; `skip` =
    the reason a row is left out) against the queue `rows`:
    new (added), rearm (posted before, queued again), kept (already queued
    with the same units: left as it is), conflict (already queued with other
    units or a stored price: left as it is), skipped (left out, `why`)."""
    from . import markets
    out: dict[str, list[dict]] = {k: [] for k in ("new", "rearm", "kept", "conflict",
                                                  "skipped")}
    seen = set()
    for w in wanted:
        market = w.get("market") or ""
        if w.get("skip"):
            out["skipped"].append({**w, "why": w["skip"]})
            continue
        if not markets.is_market(market):
            out["skipped"].append({**w, "why": "auction house not known"})
            continue
        key = (market, int(w["item_id"]), w.get("suffix") or "")
        if key in seen:
            out["skipped"].append({**w, "why": "twice in the list"})
            continue
        seen.add(key)
        what = state(rows, *key)
        if what != "queued":
            out[what].append(w)
            continue
        entry = next(r for r in rows if (r["market"], int(r["item_id"]),
                                         r["suffix"] or "") == key)
        same = (entry["units"] or None) == (int(w["units"]) if w.get("units") else None)
        out["kept" if same and not entry.get("price") else "conflict"].append(
            {**w, "entry": entry})
    return out
