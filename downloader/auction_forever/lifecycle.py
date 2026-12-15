"""A2-01: auctions that end and are seen again (PR 10B, docs/audit/21).

Root cause (history.HistoryDB.record, docs/audit/21 §2): an auction missing
from one API picture is ended at that picture (its outcome guessed from its
time left: with hourly pictures LONG / VERY_LONG means "sold"), its units
are added to ``sold_quantity`` and to ``sales_hourly``. When a later picture
lists it again, the insert of the "new" auction meets the stored row (ON
CONFLICT) and only its quantity, time left and last sighting are updated:
the first end, its counted units and its hourly row stay, the auction is
never "listed" again (the open-auction query skips ended rows), so its real
end is never recorded, every later partial purchase is added to
``sold_quantity`` on top of the phantom sale (sold > listed, the cap_units
symptom) but never to ``sales_hourly``, and it counts as a newly posted
auction in every later picture (a possible re-post reference for the
cancellation check of other auctions). The upsert keeps the first item,
price and variant and drops those of the re-sighting, so the stored rows
cannot tell a missed observation from a reused auction id (review P0-57).

Two operations, controlled separately (docs/audit/21 §8):

* prevention (``reopen``), in ``record`` behind ``history.REAPPEAR_FIX``
  (Settings, default off; nothing here runs while it is off): an ended
  auction listed again in the next pictures with the SAME identity (item,
  suffix, variant, unit price, no more units) and never seen since its end
  is re-opened before the comparison: its end is undone (outcome, units
  counted then, cancellation signal, chance of a sale) and its hourly row
  taken back; its real end is then found by the ordinary comparison and
  its later purchases are counted in the hour of the picture that saw them.
  Another identity is an identity conflict, never merged; an auction with a
  conflict on record is never re-opened automatically; one whose end cannot
  be taken back exactly is left to the old code ("skipped").
* historical repair (``repair``), an explicit offline command (``main``):
  the rows already ended and seen again, only where the units counted at
  the first end are known (``first_end``) and the hourly row still holds
  them; each ends at the first picture of its house after its last
  sighting (``history.guess_outcome``: a reconstructed label, never
  confirmed by the game) or stays listed. Rows without that evidence, and
  known identity conflicts, are recorded as "skipped" and left as they are.

Every change is recorded in ``auction_reopenings`` with the whole row
before and after it and the exact hourly deltas (append-only, except the
episode end ``seen_last`` and ``restored_at``), so that ``restore`` can undo
a repair run exactly, and refuses, before changing anything, when it cannot
(review P0-54). ``changed_days`` lists the days whose ends changed (re-
openings, repairs and restores alike) for ``kpis.redo_reopened_days``.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys

KINDS = ("prevented", "historical", "skipped", "identity_conflict", "restored")
CHANGES = ("prevented", "historical", "restored")   # kinds that change an end
CHUNK = 500
DURING_HOUR = ("new_end", "none")
COLUMNS = ("sold", "unknown", "expired")
PREVENTION_NOT_RESTORABLE = (
    "prevention changes how a whole picture is compared (cancellation references and"
    " new-auction counts of other auctions, purchases noticed in later pictures): it is"
    " not reversible from its record; turn the setting off and, for the old database,"
    " restore the verified backup made before activation (docs/audit/21 §8)")


class NegativeHourly(ValueError):
    """An hourly sales row would go below zero: the transaction is rolled back."""


def _hour(t: int) -> int:
    return t - t % 3600


_COLS = ("auction_id", "item_id", "unit_price", "start_quantity", "quantity", "sold_quantity",
         "suffix", "variant_id", "ended_at", "outcome", "cancel_signal", "cancel_ref", "p_sold",
         "time_left", "last_seen", "first_seen", "expires_lo")
_ROW = ", ".join("COALESCE(suffix, '')" if k == "suffix" else k for k in _COLS)
# restore writes back only what a repair changes (the rest must be unchanged)
_RESTORED = ("ended_at", "outcome", "cancel_signal", "cancel_ref", "p_sold", "sold_quantity")


def _as_dict(r) -> dict:
    return dict(zip(_COLS, r))


def _read_row(c, region: str, house: int, aid: int) -> dict | None:
    r = c.execute(f"SELECT {_ROW} FROM auctions WHERE region=? AND house_id=? AND auction_id=?",
                  (region, house, aid)).fetchone()
    return _as_dict(r) if r else None


def _hourly(c, region: str, house: int, item: int, hour: int) -> dict | None:
    r = c.execute("SELECT sold, sold_value, unknown, expired FROM sales_hourly WHERE region=?"
                  " AND house_id=? AND item_id=? AND hour=?", (region, house, item, hour)).fetchone()
    return dict(zip(("sold", "sold_value", "unknown", "expired"), r)) if r else None


def _covers(c, region: str, house: int, item: int, hour: int, column: str, units: int,
            value: int) -> bool:
    """The hourly row still holds what is to be taken back from it."""
    row = _hourly(c, region, house, item, hour)
    return row is not None and row[column] >= units and row["sold_value"] >= value


def _sales_delta(c, region: str, house: int, item: int, hour: int, column: str, units: int,
                 value: int) -> dict:
    """Adds units and value (negative: takes back) to one hourly sales row;
    a row left all zero is deleted. Never leaves a negative row: raises
    NegativeHourly (the caller's transaction is rolled back)."""
    c.execute("INSERT INTO sales_hourly (region, house_id, item_id, hour, sold, sold_value,"
              " unknown, expired) VALUES (?,?,?,?,0,0,0,0) ON CONFLICT DO NOTHING",
              (region, house, item, hour))
    c.execute(f"UPDATE sales_hourly SET {column} = {column} + ?, sold_value = sold_value + ?"
              " WHERE region=? AND house_id=? AND item_id=? AND hour=?",
              (units, value, region, house, item, hour))
    row = _hourly(c, region, house, item, hour)
    if row is None or min(row.values()) < 0:
        raise NegativeHourly(f"sales_hourly {region}/{house}/{item}/{hour} {column} {units}")
    if not any(row.values()):
        c.execute("DELETE FROM sales_hourly WHERE region=? AND house_id=? AND item_id=? AND"
                  " hour=?", (region, house, item, hour))
    return {"hour": hour, "item_id": item, "column": column, "units": units, "value": value}


def _record(c, region, house, aid, kind, batch, at, evidence, before, after, sales,
            seen_last=None, restores=None) -> None:
    c.execute("INSERT INTO auction_reopenings (region, house_id, auction_id, kind, batch, at,"
              " evidence, ended_before, ended_after, before_row, after_row, sales_delta,"
              " seen_last, restores) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
              (region, house, aid, kind, batch, at, evidence, before.get("ended_at"),
               after.get("ended_at") if after else None, json.dumps(before, sort_keys=True),
               json.dumps(after, sort_keys=True) if after is not None else None,
               json.dumps(sales, sort_keys=True), seen_last, restores))


def first_end(b: dict) -> tuple[str, int, int, str] | str:
    """What the first end of a stored row counted, from the row alone:
    (sales_hourly column, units counted then, units bought after it,
    evidence) or the reason it is not known.

    sold_quantity = (start - q_end) bought before the end + q_end counted at a
    'sold' end + (q_end - quantity) added by the upsert of every re-sighting
    after it, so q_end = sold - start + quantity is known for a 'sold' end.
    Another end added nothing to sold_quantity, so the units listed then are
    known only when nothing was ever bought (quantity = start); otherwise
    they lie somewhere in [quantity, start] (review P0-56). A row not seen
    since its end (last_seen < ended_at) still holds the units of its end."""
    start, sold, qty = b["start_quantity"], b["sold_quantity"], b["quantity"]
    fresh = b["last_seen"] < b["ended_at"]
    if b["outcome"] == "sold":
        q_end = sold - start + qty
        if q_end < qty or q_end > start or (fresh and q_end != qty):
            return "units_inconsistent"
        return "sold", q_end, q_end - qty, "exact" if q_end == qty else "estimated"
    column = "unknown" if b["outcome"] == "unknown" else "expired"
    if fresh or qty == start:
        if sold != start - qty:
            return "units_inconsistent"
        return column, qty, 0, "exact"
    return "units_at_first_end_unknown"


def _undo(c, region: str, house: int, b: dict, column: str, units: int) -> list:
    """Undoes the first end of a row (its hourly row was checked to hold it)."""
    phantom = units if column == "sold" else 0
    if b["sold_quantity"] < phantom:
        raise NegativeHourly(f"auction {house}/{b['auction_id']}: sold_quantity below zero")
    c.execute("UPDATE auctions SET ended_at = NULL, outcome = NULL, cancel_signal = NULL,"
              " cancel_ref = NULL, p_sold = NULL, sold_quantity = sold_quantity - ?"
              " WHERE region=? AND house_id=? AND auction_id=?",
              (phantom, region, house, b["auction_id"]))
    value = units * (b["unit_price"] or 0) if column == "sold" else 0
    return [_sales_delta(c, region, house, b["item_id"], _hour(b["ended_at"]), column, -units,
                         -value)] if units else []


def _episode(c, region, house, aid, kind, ts, prev_ts, before, observed, evidence) -> None:
    """One record per episode (consecutive pictures, the same observation):
    a repeated conflict is never collapsed into an earlier one."""
    last = c.execute("SELECT id, after_row, seen_last, evidence FROM auction_reopenings WHERE"
                     " region=? AND house_id=? AND auction_id=? AND kind=? ORDER BY id DESC"
                     " LIMIT 1", (region, house, aid, kind)).fetchone()
    if last and prev_ts is not None and last[2] == prev_ts and last[3] == evidence \
            and json.loads(last[1]) == observed:
        c.execute("UPDATE auction_reopenings SET seen_last=? WHERE id=?", (ts, last[0]))
        return
    _record(c, region, house, aid, kind, f"P{ts}", ts, evidence, before, observed, [],
            seen_last=ts)


def reopen(c: sqlite3.Connection, region: str, house: int, seen: dict, ts: int,
           prev_ts: int | None = None) -> tuple[list[int], set[int]]:
    """Prevention. seen: {auction_id: (item_id, unit_price, quantity, suffix,
    variant_id)} of the auctions in this picture that were not listed in the
    previous one. Returns (re-opened ids, identity-conflict ids): the caller
    treats the re-opened ones as still listed and leaves the conflicts out
    of the auctions table (they stay in the picture's item summaries). A
    'skipped' one is left to the old code."""
    ids = sorted(seen)
    reopened: list[int] = []
    conflicts: set[int] = set()
    for i in range(0, len(ids), CHUNK):
        part = ids[i:i + CHUNK]
        marks = ",".join("?" * len(part))
        rows = c.execute(f"SELECT {_ROW} FROM auctions WHERE region=? AND house_id=? AND"
                         f" ended_at IS NOT NULL AND auction_id IN ({marks})",
                         (region, house, *part)).fetchall()
        known = {r[0] for r in c.execute(
            "SELECT DISTINCT auction_id FROM auction_reopenings WHERE region=? AND house_id=?"
            f" AND kind='identity_conflict' AND auction_id IN ({marks})",
            (region, house, *part))}
        for r in rows:
            b = _as_dict(r)
            aid = b["auction_id"]
            item, price, qty, suffix, variant = seen[aid]
            observed = {"item_id": item, "unit_price": price, "quantity": qty,
                        "suffix": suffix or "", "variant_id": variant}
            differs = [k for k, x, y in (("item", item, b["item_id"]),
                                         ("price", price, b["unit_price"]),
                                         ("suffix", suffix or "", b["suffix"]),
                                         ("variant", variant, b["variant_id"])) if x != y]
            if qty > b["quantity"]:
                differs.append("more_units")
            if differs or aid in known:
                _episode(c, region, house, aid, "identity_conflict", ts, prev_ts, b, observed,
                         ",".join(differs) or "compatible_after_conflict")
                conflicts.add(aid)
                continue
            plan = first_end(b) if b["last_seen"] < b["ended_at"] \
                else "seen_again_before_prevention"
            if isinstance(plan, tuple):
                column, units, _during, _ev = plan
                value = units * (b["unit_price"] or 0) if column == "sold" else 0
                if not _covers(c, region, house, b["item_id"], _hour(b["ended_at"]), column,
                               units, value):
                    plan = "hourly_evidence_missing"
            if isinstance(plan, str):
                _episode(c, region, house, aid, "skipped", ts, prev_ts, b, observed,
                         f"unrecoverable:{plan}")
                continue
            sales = _undo(c, region, house, b, column, units)
            _record(c, region, house, aid, "prevented", f"P{ts}", ts, "exact", b,
                    {"ended_at": None}, sales)
            reopened.append(aid)
    return reopened, conflicts


def repair(c: sqlite3.Connection, region: str, at: int, during_hour: str = "new_end") -> dict:
    """Historical repair of the rows already ended and seen again (one run =
    one batch, restorable as a whole). Only rows whose first end is known
    (first_end) and whose hourly row still holds it, and never a known
    identity conflict; the others are recorded as 'skipped' (once while the
    row is unchanged) and left alone. The first end is undone, then the
    auction ends at the first picture of its house after its last sighting
    (history.guess_outcome on the time left last seen: reconstructed; its
    cancellation is left unchecked, NULL) or stays listed. The units bought
    after the first end (estimated cases) are added to sales_hourly in the
    hour of the new end (or of the last sighting while listed): an
    imputation, the hour is not known; during_hour='none' leaves them out
    of sales_hourly as the old code did (sensitivity). Returns counts."""
    from .history import guess_outcome
    assert during_hour in DURING_HOUR
    first = c.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM auction_reopenings").fetchone()[0]
    batch = f"R{at}.{first}"
    conflicted = set(c.execute("SELECT DISTINCT house_id, auction_id FROM auction_reopenings"
                               " WHERE region=? AND kind='identity_conflict'", (region,)))
    skipped_rows: dict = {}
    for house, aid, row in c.execute("SELECT house_id, auction_id, after_row FROM"
                                     " auction_reopenings WHERE region=? AND kind='skipped'"
                                     " ORDER BY id", (region,)):
        skipped_rows[(house, aid)] = row
    rows = c.execute(f"SELECT {_ROW}, house_id, (SELECT MIN(s.taken_at) FROM"
                     " snapshots s WHERE s.region = a.region AND s.house_id = a.house_id AND"
                     " s.taken_at > a.last_seen) FROM auctions a WHERE a.region = ? AND"
                     " a.ended_at IS NOT NULL AND a.last_seen >= a.ended_at"
                     " ORDER BY house_id, auction_id", (region,)).fetchall()
    n = len(_COLS)
    labels: dict = {}
    evidence: dict = {}
    items: set = set()
    gross = {k: 0 for k in COLUMNS}
    added = {"sold_after_first_end": 0, "sold_at_new_end": 0, "unknown": 0, "expired": 0}
    repaired = still_skipped = 0
    for r in rows:
        b = _as_dict(r[:n])
        house, nxt = r[n], r[n + 1]
        aid = b["auction_id"]
        plan: tuple | str = "identity_conflict" if (house, aid) in conflicted else first_end(b)
        if isinstance(plan, tuple):
            column, q_end, during, ev = plan
            value = q_end * (b["unit_price"] or 0) if column == "sold" else 0
            if not _covers(c, region, house, b["item_id"], _hour(b["ended_at"]), column, q_end,
                           value):
                plan = "hourly_evidence_missing"
        if isinstance(plan, str):
            key = f"unrecoverable:{plan}"
            evidence[key] = evidence.get(key, 0) + 1
            if skipped_rows.get((house, aid)) == json.dumps(b, sort_keys=True):
                still_skipped += 1          # recorded already, unchanged: idempotent
                continue
            _record(c, region, house, aid, "skipped", batch, at, key, b, b, [])
            continue
        sales = _undo(c, region, house, b, column, q_end)
        gross[column] += q_end
        timed = during if during_hour == "new_end" else 0
        if nxt is None:
            label = "still listed"
            if timed:
                sales.append(_sales_delta(c, region, house, b["item_id"], _hour(b["last_seen"]),
                                          "sold", timed, timed * (b["unit_price"] or 0)))
        else:
            outcome = guess_outcome(b["time_left"], (nxt - b["last_seen"]) / 3600, nxt,
                                    b["expires_lo"]) or "unknown"
            sold_end = b["quantity"] if outcome == "sold" else 0
            c.execute("UPDATE auctions SET ended_at = ?, outcome = ?, sold_quantity ="
                      " sold_quantity + ? WHERE region=? AND house_id=? AND auction_id=?",
                      (nxt, outcome, sold_end, region, house, aid))
            label = outcome
            col = outcome if outcome in COLUMNS else "expired"
            if timed:
                sales.append(_sales_delta(c, region, house, b["item_id"], _hour(nxt), "sold",
                                          timed, timed * (b["unit_price"] or 0)))
            if b["quantity"]:
                sales.append(_sales_delta(
                    c, region, house, b["item_id"], _hour(nxt), col, b["quantity"],
                    b["quantity"] * (b["unit_price"] or 0) if col == "sold" else 0))
                added["sold_at_new_end" if col == "sold" else col] += b["quantity"]
        added["sold_after_first_end"] += timed
        after = _read_row(c, region, house, aid)
        _record(c, region, house, aid, "historical", batch, at, ev, b, after, sales)
        repaired += 1
        labels[label] = labels.get(label, 0) + 1
        evidence[ev] = evidence.get(ev, 0) + 1
        items.add(b["item_id"])
    return {"batch": batch, "candidates": len(rows), "rows": repaired,
            "skipped_already_recorded": still_skipped,
            "evidence": dict(sorted(evidence.items())), "new_labels": dict(sorted(labels.items())),
            "units_removed_gross": gross, "units_added": added,
            "net_sold_units": added["sold_after_first_end"] + added["sold_at_new_end"]
            - gross["sold"],
            "phantom_units_taken_back": gross["sold"], "during_hour": during_hour,
            "items": sorted(items)}


def batches(c: sqlite3.Connection, region: str | None = None) -> list[dict]:
    """The repair runs and restores on record, oldest first."""
    q = ("SELECT region, batch, kind, COUNT(*), MIN(at), SUM(restored_at IS NOT NULL) FROM"
         " auction_reopenings WHERE kind IN ('historical', 'skipped', 'restored')"
         + (" AND region = ?" if region else "") + " GROUP BY 1, 2, 3 ORDER BY MIN(id)")
    return [{"region": r[0], "batch": r[1], "kind": r[2], "rows": r[3], "at": r[4],
             "restored": r[5]} for r in c.execute(q, (region,) if region else ())]


def restore(c: sqlite3.Connection, region: str, batch: str, at: int,
            dry_run: bool = False) -> dict:
    """Rollback of one repair run, exact or not at all (review P0-54).

    Refused, before anything is changed, when: the batch is unknown, was
    restored already or is a prevention record (PREVENTION_NOT_RESTORABLE);
    a repaired row is gone (retention) or differs in any column from what
    the repair left (a later picture listed, bought from or ended it, or a
    later re-opening or repair touched it); or reversing its hourly deltas
    would take a row below zero. Otherwise every row gets its values before
    the repair back and every hourly delta is reversed, which is exactly the
    database without that repair (later pictures could not depend on rows
    they never changed). Each undone record gets a 'restored' record of its
    own (new id: the rollup days are added up again) and restored_at. One
    transaction: the caller commits; a crash leaves the database as before."""
    recs = c.execute("SELECT id, house_id, auction_id, kind, before_row, after_row,"
                     " sales_delta, restored_at FROM auction_reopenings WHERE region=? AND"
                     " batch=? AND kind != 'restored' ORDER BY id DESC", (region, batch)).fetchall()
    refused: list[str] = []
    if not recs:
        refused.append(f"no repair run {batch!r} in {region}")
    elif any(r[3] == "prevented" for r in recs):
        refused.append(PREVENTION_NOT_RESTORABLE)
    elif any(r[7] is not None for r in recs):
        refused.append(f"{batch} was restored already")
    todo = [r for r in recs if r[3] == "historical"] if not refused else []
    totals: dict = {}
    for rid, house, aid, _kind, _before, after, sales, _done in todo:
        cur = _read_row(c, region, house, aid)
        if cur is None:
            refused.append(f"{house}/{aid}: the row is gone (retention)")
        elif cur != json.loads(after):
            refused.append(f"{house}/{aid}: changed since the repair")
        elif c.execute("SELECT 1 FROM auction_reopenings WHERE id > ? AND region=? AND"
                       " house_id=? AND auction_id=? AND kind IN ('prevented', 'historical')"
                       " AND restored_at IS NULL", (rid, region, house, aid)).fetchone():
            refused.append(f"{house}/{aid}: re-opened or repaired again later")
        for d in json.loads(sales):
            key = (house, d["item_id"], d["hour"], d["column"])
            t = totals.setdefault(key, [0, 0])
            t[0] -= d["units"]
            t[1] -= d["value"]
    for (house, item, hour, column), (units, value) in sorted(totals.items()):
        if units >= 0 and value >= 0:
            continue
        row = _hourly(c, region, house, item, hour)
        if row is None or row[column] + units < 0 or row["sold_value"] + value < 0:
            refused.append(f"sales_hourly {house}/{item}/{hour}: would go below zero")
    if refused:
        return {"batch": batch, "restored": 0, "refused": len(refused),
                "reasons": refused[:50]}
    if dry_run:
        return {"batch": batch, "restored": 0, "refused": 0, "would_restore": len(todo)}
    for rid, house, aid, _kind, before, after, sales, _done in todo:
        b, a = json.loads(before), json.loads(after)
        back = [_sales_delta(c, region, house, d["item_id"], d["hour"], d["column"],
                             -d["units"], -d["value"]) for d in json.loads(sales)]
        c.execute(f"UPDATE auctions SET {', '.join(k + '=?' for k in _RESTORED)} WHERE"
                  " region=? AND house_id=? AND auction_id=?",
                  (*(b[k] for k in _RESTORED), region, house, aid))
        _record(c, region, house, aid, "restored", f"U{at}.{batch}", at, "exact", a, b, back,
                restores=rid)
        c.execute("UPDATE auction_reopenings SET restored_at=? WHERE id=?", (at, rid))
    return {"batch": batch, "restored": len(todo), "refused": 0}


def changed_days(c: sqlite3.Connection, since_id: int = 0) -> tuple[dict, int]:
    """{(region, house_id): {days}} of the ends changed by re-openings,
    repairs and restores recorded after since_id, and the newest id: the
    rollup days to add up again (kpis.redo_reopened_days). A restore is a
    record of its own, so it is seen whatever was added up before."""
    out: dict = {}
    newest = since_id
    for rid, region, house, before, after, kind in c.execute(
            "SELECT id, region, house_id, ended_before, ended_after, kind FROM"
            " auction_reopenings WHERE id > ? ORDER BY id", (since_id,)):
        newest = rid
        if kind not in CHANGES:
            continue
        days = out.setdefault((region, house), set())
        for t in (before, after):
            if t is not None:
                days.add(t // 86400)
    return out, newest


def invariants(c: sqlite3.Connection, region: str, since: int | None = None) -> dict:
    """The deterministic checks of docs/audit/21 §4 on one database (counts;
    zero = holds). Known identity conflicts and rows recorded as not
    repairable are counted apart, never forced. With since (the activation
    time), each violation is split into pre-existing and new: new = an end
    recorded, or an auction first seen, at or after since."""
    q = lambda sql, a=(region,): c.execute(sql, a).fetchone()[0] or 0  # noqa: E731
    marked = ("SELECT 1 FROM auction_reopenings r WHERE r.region=a.region AND"
              " r.house_id=a.house_id AND r.auction_id=a.auction_id AND r.kind IN ({}))")
    again = "a.region=? AND a.ended_at IS NOT NULL AND a.last_seen >= a.ended_at"
    out = {
        "ended_then_seen_again": q(f"SELECT COUNT(*) FROM auctions a WHERE {again} AND NOT"
                                   f" EXISTS ({marked.format(repr('identity_conflict'))}"
                                   f" AND NOT EXISTS ({marked.format(repr('skipped'))}"),
        "kept_not_repairable": q(f"SELECT COUNT(*) FROM auctions a WHERE {again} AND EXISTS"
                                 f" ({marked.format(repr('skipped'))} AND NOT EXISTS"
                                 f" ({marked.format(repr('identity_conflict'))}"),
        "kept_identity_conflict": q(f"SELECT COUNT(*) FROM auctions a WHERE {again} AND EXISTS"
                                    f" ({marked.format(repr('identity_conflict'))}"),
        "sold_more_than_listed": q("SELECT COUNT(*) FROM auctions WHERE region=? AND"
                                   " sold_quantity > start_quantity"),
        "open_with_outcome": q("SELECT COUNT(*) FROM auctions WHERE region=? AND ended_at IS"
                               " NULL AND outcome IS NOT NULL"),
        "identity_conflicts": q("SELECT COUNT(DISTINCT house_id || ':' || auction_id) FROM"
                                " auction_reopenings WHERE region=? AND"
                                " kind='identity_conflict'"),
        "identity_conflict_episodes": q("SELECT COUNT(*) FROM auction_reopenings WHERE"
                                        " region=? AND kind='identity_conflict'"),
        "negative_hourly_sales": q("SELECT COUNT(*) FROM sales_hourly WHERE region=? AND"
                                   " (sold < 0 OR unknown < 0 OR expired < 0 OR"
                                   " sold_value < 0)")}
    if since is not None:
        new = "(a.ended_at >= ? OR a.first_seen >= ?)"
        out["new_since"] = {
            "since": since,
            "ended_then_seen_again": q(f"SELECT COUNT(*) FROM auctions a WHERE {again} AND"
                                       f" {new}", (region, since, since)),
            "sold_more_than_listed": q("SELECT COUNT(*) FROM auctions a WHERE a.region=? AND"
                                       f" a.sold_quantity > a.start_quantity AND {new}",
                                       (region, since, since)),
            "open_with_outcome": q("SELECT COUNT(*) FROM auctions a WHERE a.region=? AND"
                                   " a.ended_at IS NULL AND a.outcome IS NOT NULL AND"
                                   " a.first_seen >= ?", (region, since))}
    return out


# -- the offline command (docs/audit/21 §8) ------------------------------------------------
def _backup_is_current(conn: sqlite3.Connection, folder: str, stamp: str) -> str:
    """'' when the backup <folder>/<stamp> is VERIFIED and holds every
    picture of the database (no download since), else why not."""
    from pathlib import Path

    from . import backup
    if backup.state(Path(folder), stamp) != backup.VERIFIED:
        return f"backup {stamp} is not VERIFIED (backup.state)"
    path = Path(folder) / f"{backup.PREFIX}{stamp}.db"
    b = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        theirs = b.execute("SELECT MAX(taken_at) FROM snapshots").fetchone()[0]
    finally:
        b.close()
    ours = conn.execute("SELECT MAX(taken_at) FROM snapshots").fetchone()[0]
    if theirs != ours:
        return (f"backup {stamp} is older than the database (last picture {theirs} vs {ours}):"
                " make a new backup first")
    return ""


def main(argv: list[str] | None = None) -> int:
    """python -m auction_forever.lifecycle check|batches|repair|restore <history.db> ...
    Run with the app closed. repair needs a VERIFIED backup holding every
    picture of the database; restore and repair --dry-run change nothing
    when refused or dry."""
    import time

    from .history import HistoryDB, write_tx
    p = argparse.ArgumentParser(prog="python -m auction_forever.lifecycle")
    p.add_argument("command", choices=("check", "batches", "repair", "restore"))
    p.add_argument("db", help="history.db (stats.db and addon.db next to it)")
    p.add_argument("--region", default="eu")
    p.add_argument("--since", type=int, help="check: activation time (unix)")
    p.add_argument("--backup", nargs=2, metavar=("FOLDER", "STAMP"),
                   help="repair: the verified backup made just before")
    p.add_argument("--during-hour", choices=DURING_HOUR, default="new_end")
    p.add_argument("--batch", help="restore: the repair run (see batches)")
    p.add_argument("--dry-run", action="store_true")
    a = p.parse_args(argv)
    from pathlib import Path
    db = HistoryDB(Path(a.db))
    c = db.conn
    try:
        if a.command == "check":
            out: object = invariants(c, a.region, a.since)
        elif a.command == "batches":
            out = batches(c, a.region)
        elif a.command == "repair":
            why = "" if a.dry_run else ("--backup is required" if not a.backup
                                        else _backup_is_current(c, *a.backup))
            if why:
                print(json.dumps({"refused": why}))
                return 2
            started = time.monotonic()
            with write_tx(c):
                out = repair(c, a.region, int(time.time()), a.during_hour)
                out.pop("items")
                if a.dry_run:
                    raise _DryRun(out)
            out["seconds_write_lock"] = round(time.monotonic() - started, 2)
        else:
            if not a.batch:
                print(json.dumps({"refused": "--batch is required"}))
                return 2
            with write_tx(c):
                out = restore(c, a.region, a.batch, int(time.time()), a.dry_run)
            if out.get("refused"):
                print(json.dumps(out, indent=1))
                return 2
    except _DryRun as dry:
        out = {"dry_run": True, **dry.args[0]}
    finally:
        db.close()
    print(json.dumps(out, indent=1))
    return 0


class _DryRun(Exception):
    """Rolls a dry repair back (write_tx rolls back on any exception)."""


if __name__ == "__main__":
    sys.exit(main())
