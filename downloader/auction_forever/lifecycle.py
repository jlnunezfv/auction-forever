"""A2-01: auctions that end and are seen again (PR 10B, docs/audit/21).

Root cause (history.HistoryDB.add_snapshot, docs/audit/21 §2): an auction
missing from one API picture is ended at that picture (its outcome guessed
from its time left: with hourly pictures LONG / VERY_LONG means "sold"),
its units are added to ``sold_quantity`` and to ``sales_hourly``. When a
later picture lists it again, the insert of the "new" auction meets the
stored row (ON CONFLICT) and only its quantity, time left and last sighting
are updated: the first end, its sold units and its hourly sale stay, the
auction is never "listed" again (the open-auction query skips ended rows),
so its real end is never recorded, every later partial purchase is added on
top of the phantom sale (sold > listed, the cap_units symptom), and it
counts as a newly posted auction in every later picture (a possible
re-post reference for the cancellation check of other auctions).

This module separates three things, each behind ``history.REAPPEAR_FIX``
(Settings, default off; nothing here runs while it is off):

* prevention (``reopen``): in ``add_snapshot``, before the auctions are
  compared, an ended auction listed again with the SAME identity (item,
  suffix, unit price, no more units than when last seen) is re-opened: its
  first end is undone (outcome, units counted then, cancellation signal,
  chance of a sale) and the hourly sale counted then is taken back. It is
  then an auction still listed, and its real end is found by the ordinary
  comparison. A re-sighting with another identity is never merged: it is
  recorded as an identity conflict and left as it was (the old code would
  have mixed the two).
* historical repair (``repair``): the same for the rows already in the
  database (``last_seen >= ended_at``), ending each at the first picture of
  its house after its last sighting, labelled by ``history.guess_outcome``
  (still listed when there is none): the rule PR 7B replayed.
* rollups: the days of every changed end are listed in
  ``auction_reopenings`` so that the statistics add those days up again
  (``kpis.redo_reopened_days``).

Nothing is deleted: every re-opening keeps the row's values before it, and
the hourly sales taken back or added, in ``auction_reopenings``
(append-only), so ``restore`` can put them back (rollback).
"""

from __future__ import annotations

import json
import sqlite3

KINDS = ("prevented", "historical", "identity_conflict")
CHUNK = 500


def _hour(t: int) -> int:
    return t - t % 3600


def counted_at_end(outcome: str | None, start: int, sold: int, qty: int) -> tuple[str, int]:
    """What the first end added: the sales_hourly column and the units.
    The units are what was listed then: sold_quantity = (start - q_end)
    partial purchases before + q_end at the end + (q_end - qty) after it,
    so q_end = sold - start + qty for a 'sold' end. For another outcome
    the units listed then are not recoverable once later purchases changed
    the row: the last quantity seen is used (exact without them)."""
    if outcome == "sold":
        return "sold", max(0, sold - start + qty)
    return ("unknown" if outcome == "unknown" else "expired"), qty


def _sales_delta(c, region: str, house: int, item: int, hour: int, column: str, units: int,
                 price: int | None) -> dict:
    """Adds units (negative: takes back) to one hourly sales row."""
    value = units * (price or 0) if column == "sold" else 0
    c.execute("INSERT INTO sales_hourly (region, house_id, item_id, hour, sold, sold_value,"
              " unknown, expired) VALUES (?,?,?,?,0,0,0,0) ON CONFLICT DO NOTHING",
              (region, house, item, hour))
    c.execute(f"UPDATE sales_hourly SET {column} = {column} + ?, sold_value = sold_value + ?"
              " WHERE region=? AND house_id=? AND item_id=? AND hour=?",
              (units, value, region, house, item, hour))
    c.execute("DELETE FROM sales_hourly WHERE region=? AND house_id=? AND item_id=? AND hour=?"
              " AND sold = 0 AND sold_value = 0 AND unknown = 0 AND expired = 0",
              (region, house, item, hour))
    return {"hour": hour, "item_id": item, "column": column, "units": units, "value": value}


_ROW = ("auction_id, item_id, unit_price, start_quantity, quantity, sold_quantity,"
        " COALESCE(suffix, ''), ended_at, outcome, cancel_signal, cancel_ref, p_sold,"
        " time_left, last_seen")


def _record(c, region, house, aid, kind, at, before, after, sales) -> None:
    c.execute("INSERT INTO auction_reopenings (region, house_id, auction_id, kind, at,"
              " ended_before, ended_after, before_row, after_row, sales_delta)"
              " VALUES (?,?,?,?,?,?,?,?,?,?)",
              (region, house, aid, kind, at, before.get("ended_at"),
               after.get("ended_at") if after else None, json.dumps(before, sort_keys=True),
               json.dumps(after, sort_keys=True) if after else None,
               json.dumps(sales, sort_keys=True)))


def _as_dict(r) -> dict:
    keys = ("auction_id", "item_id", "unit_price", "start_quantity", "quantity",
            "sold_quantity", "suffix", "ended_at", "outcome", "cancel_signal", "cancel_ref",
            "p_sold", "time_left", "last_seen")
    return dict(zip(keys, r))


def reopen(c: sqlite3.Connection, region: str, house: int, seen: dict, ts: int) -> \
        tuple[list[int], set[int]]:
    """Prevention. seen: {auction_id: (item_id, unit_price, quantity, suffix)}
    of the auctions in this picture that were not listed in the previous
    one. Returns (re-opened ids, identity-conflict ids); the caller treats
    the re-opened ones as still listed and leaves the conflicts alone."""
    ids = sorted(seen)
    reopened: list[int] = []
    conflicts: set[int] = set()
    for i in range(0, len(ids), CHUNK):
        part = ids[i:i + CHUNK]
        rows = c.execute(f"SELECT {_ROW} FROM auctions WHERE region=? AND house_id=? AND"
                         f" ended_at IS NOT NULL AND auction_id IN ({','.join('?' * len(part))})",
                         (region, house, *part)).fetchall()
        for r in rows:
            b = _as_dict(r)
            aid = b["auction_id"]
            item, price, qty, suffix = seen[aid]
            if (item, price, suffix or "") != (b["item_id"], b["unit_price"], b["suffix"]) \
                    or qty > b["quantity"]:
                if not c.execute("SELECT 1 FROM auction_reopenings WHERE region=? AND"
                                 " house_id=? AND auction_id=? AND kind='identity_conflict'",
                                 (region, house, aid)).fetchone():
                    _record(c, region, house, aid, "identity_conflict", ts, b,
                            {"item_id": item, "unit_price": price, "quantity": qty,
                             "suffix": suffix or "", "ended_at": b["ended_at"]}, [])
                conflicts.add(aid)
                continue
            sales = _undo_end(c, region, house, b)
            _record(c, region, house, aid, "prevented", ts, b, {"ended_at": None}, sales)
            reopened.append(aid)
    return reopened, conflicts


def _undo_end(c, region: str, house: int, b: dict) -> list:
    column, units = counted_at_end(b["outcome"], b["start_quantity"], b["sold_quantity"],
                                   b["quantity"])
    phantom = units if column == "sold" else 0
    c.execute("UPDATE auctions SET ended_at = NULL, outcome = NULL, cancel_signal = NULL,"
              " cancel_ref = NULL, p_sold = NULL, sold_quantity = MAX(sold_quantity - ?, 0)"
              " WHERE region=? AND house_id=? AND auction_id=?",
              (phantom, region, house, b["auction_id"]))
    return [_sales_delta(c, region, house, b["item_id"], _hour(b["ended_at"]), column, -units,
                         b["unit_price"])] if units else []


def repair(c: sqlite3.Connection, region: str, at: int) -> dict:
    """Historical repair of the rows already ended and seen again: the first
    end undone as in reopen(), then the auction ends at the first picture of
    its house after its last sighting (history.guess_outcome on the time
    left last seen), or stays listed when there is none. The purchases made
    while it was listed again (q_end - quantity) and its new end are added
    to the hourly sales of the hour of that new end. Returns counts."""
    from .history import guess_outcome
    rows = c.execute(f"SELECT {_ROW}, house_id, expires_lo, (SELECT MIN(s.taken_at) FROM"
                     " snapshots s WHERE s.region = a.region AND s.house_id = a.house_id AND"
                     " s.taken_at > a.last_seen) FROM auctions a WHERE a.region = ? AND"
                     " a.ended_at IS NOT NULL AND a.last_seen >= a.ended_at"
                     " ORDER BY house_id, auction_id", (region,)).fetchall()
    labels: dict = {}
    items: set = set()
    units_back = 0
    for r in rows:
        b = _as_dict(r[:14])
        house, lo, nxt = r[14], r[15], r[16]
        column, q_end = counted_at_end(b["outcome"], b["start_quantity"], b["sold_quantity"],
                                       b["quantity"])
        sales = _undo_end(c, region, house, b)
        units_back += q_end if column == "sold" else 0
        during = max(0, q_end - b["quantity"]) if column == "sold" else 0
        if nxt is None:
            after: dict = {"ended_at": None, "outcome": None}
            label = "still listed"
            if during:
                sales.append(_sales_delta(c, region, house, b["item_id"], _hour(b["last_seen"]),
                                          "sold", during, b["unit_price"]))
        else:
            outcome = guess_outcome(b["time_left"], (nxt - b["last_seen"]) / 3600, nxt, lo)
            sold_end = b["quantity"] if outcome == "sold" else 0
            c.execute("UPDATE auctions SET ended_at = ?, outcome = ?, cancel_signal = ?,"
                      " sold_quantity = sold_quantity + ? WHERE region=? AND house_id=? AND"
                      " auction_id=?", (nxt, outcome, "" if outcome == "sold" else None,
                                        sold_end, region, house, b["auction_id"]))
            after = {"ended_at": nxt, "outcome": outcome}
            label = outcome or "unknown"
            col = "sold" if outcome == "sold" else "unknown" if outcome == "unknown" \
                else "expired"
            if during:
                sales.append(_sales_delta(c, region, house, b["item_id"], _hour(nxt), "sold",
                                          during, b["unit_price"]))
            if b["quantity"]:
                sales.append(_sales_delta(c, region, house, b["item_id"], _hour(nxt), col,
                                          b["quantity"], b["unit_price"]))
        _record(c, region, house, b["auction_id"], "historical", at, b, after, sales)
        labels[label] = labels.get(label, 0) + 1
        items.add(b["item_id"])
    return {"rows": len(rows), "new_labels": dict(sorted(labels.items())),
            "phantom_units_taken_back": units_back, "items": sorted(items)}


def restore(c: sqlite3.Connection, region: str, at: int, kinds=("historical", "prevented")) \
        -> int:
    """Rollback: every re-opening not yet restored, newest first, gets its
    row's values before it back and its hourly sales deltas reversed. Rows
    the ordinary ingestion changed since (a later end found by prevention)
    get the recorded first end back too: the database then holds what the
    old code would have kept for that auction. Marks them restored."""
    rows = c.execute(f"SELECT id, house_id, auction_id, before_row, sales_delta FROM"
                     f" auction_reopenings WHERE region=? AND restored_at IS NULL AND kind IN"
                     f" ({','.join('?' * len(kinds))}) ORDER BY id DESC",
                     (region, *kinds)).fetchall()
    for rid, house, aid, before, sales in rows:
        b = json.loads(before)
        for d in json.loads(sales):
            _sales_delta(c, region, house, d["item_id"], d["hour"], d["column"], -d["units"],
                         (d["value"] // d["units"]) if d["column"] == "sold" and d["units"]
                         else None)
        c.execute("UPDATE auctions SET ended_at=?, outcome=?, cancel_signal=?, cancel_ref=?,"
                  " p_sold=?, sold_quantity=?, quantity=?, time_left=?, last_seen=MAX(last_seen,"
                  " ?) WHERE region=? AND house_id=? AND auction_id=?",
                  (b["ended_at"], b["outcome"], b["cancel_signal"], b["cancel_ref"],
                   b["p_sold"], b["sold_quantity"], b["quantity"], b["time_left"],
                   b["last_seen"], region, house, aid))
        c.execute("UPDATE auction_reopenings SET restored_at=? WHERE id=?", (at, rid))
    return len(rows)


def changed_days(c: sqlite3.Connection, since_id: int = 0) -> tuple[dict, int]:
    """{(region, house_id): {days}} of the ends changed by re-openings and
    restores recorded after since_id, and the newest id: the rollup days to
    add up again (kpis.redo_reopened_days)."""
    out: dict = {}
    newest = since_id
    for rid, region, house, before, after in c.execute(
            "SELECT id, region, house_id, ended_before, ended_after FROM auction_reopenings"
            " WHERE id > ? AND kind != 'identity_conflict' ORDER BY id", (since_id,)):
        days = out.setdefault((region, house), set())
        for t in (before, after):
            if t is not None:
                days.add(t // 86400)
        newest = rid
    return out, newest


def invariants(c: sqlite3.Connection, region: str) -> dict:
    """The deterministic checks of docs/audit/21 §4 on one database (counts;
    zero = holds). Identity conflicts are reported apart, never forced."""
    q = lambda sql, a=(region,): c.execute(sql, a).fetchone()[0] or 0  # noqa: E731
    conflict_ids = "SELECT auction_id FROM auction_reopenings WHERE region=a.region AND" \
                   " house_id=a.house_id AND kind='identity_conflict'"
    return {
        "ended_then_seen_again": q("SELECT COUNT(*) FROM auctions a WHERE region=? AND"
                                   " ended_at IS NOT NULL AND last_seen >= ended_at AND"
                                   f" auction_id NOT IN ({conflict_ids})"),
        "sold_more_than_listed": q("SELECT COUNT(*) FROM auctions WHERE region=? AND"
                                   " sold_quantity > start_quantity"),
        "open_with_outcome": q("SELECT COUNT(*) FROM auctions WHERE region=? AND ended_at IS"
                               " NULL AND outcome IS NOT NULL"),
        "identity_conflicts": q("SELECT COUNT(DISTINCT house_id || ':' || auction_id) FROM"
                                " auction_reopenings WHERE region=? AND"
                                " kind='identity_conflict'"),
        "negative_hourly_sales": q("SELECT COUNT(*) FROM sales_hourly WHERE region=? AND"
                                   " (sold < 0 OR unknown < 0 OR expired < 0 OR"
                                   " sold_value < 0)")}
