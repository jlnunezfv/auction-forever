"""10G.4-B: the mails of the auctions you won, kept as evidence of your
purchases (migration 31, report docs/audit/42).

The Scanner reads every auction house mail, "Auction won" invoices included
(outcome ``won``), but the app imported only sold / expired / cancelled
(``ingame.MAIL_OUTCOMES``): the won mails were never stored and never
acknowledged, so they stayed whole in the Scanner's file. They are the only
record of a purchase that does not come from Price Broker's own buy log,
which makes them the independent check of purchase capture.

* ``import_won``: stores the won mails not stored yet, each with the file it
  was first read from (SHA-256 and path) and the Scanner's stable mail key.
  The same file read again, or the same mail in a later file, adds nothing
  (primary key region + character + mail key). The keys are then listed in
  the Scanner's acknowledgement like the other mails (scanner_note.collect),
  so the Scanner may free them.
* ``relink``: looks for the purchase (``my_buys``, never a paper trade) each
  unlinked mail belongs to. A mail is linked only when exactly one purchase
  fits it and that purchase fits no other unlinked mail; every other mail
  stays unlinked with its reason (``REASONS``). A link, once made, is kept.
* ``recover``: once per database, reads the won mails still held by the
  Scanner's saved files and by the app's kept copies (data/addon-files),
  read only, and imports them with the same logic.
* ``summary``: counts by state and reason, and the unlinked mails, for the
  Sync & health page.

Nothing here creates a purchase, or changes a budget, a limit or a price:
``my_buys`` and every table other than ``my_won_mails`` and
``my_mail_skipped`` are only read.
"""
from __future__ import annotations

import logging
import sqlite3
import time
from pathlib import Path

from .dbtx import addon_tx

log = logging.getLogger(__name__)

OUTCOME = "won"
# -- settings (tuning.py, group "work") ----------------------------------------------
# A purchase and its mail: the buy log time is the click, the mail time is
# estimated by the game from the days left; same window as sales and their
# API auction (ingame.MAIL_MATCH_BEFORE / AFTER).
MATCH_WINDOW = 3 * 3600      # seconds (won_mail_window_hours)
PRICE_TOLERANCE = 1          # copper per unit, rounding of gross / quantity
RECOVERED_KEY = "won_mails_recovered"   # meta: the one-time recovery ran
UNLINKED_SHOWN = 50

REASONS = {
    "one_purchase": "exactly one purchase fits this mail and no other mail",
    "no_purchase": "no purchase of this item by this character near the mail's time",
    "purchase_differs": "purchases of this item near this time, but none with the same"
                        " quantity and unit price",
    "several_purchases": "several purchases fit this mail",
    "purchase_shared": "the one purchase that fits also fits another mail",
    "purchase_linked_elsewhere": "the purchases that fit are already linked to other mails",
    "item_unknown": "the mail tells neither the item's link nor a known item name",
    "no_quantity_or_price": "the mail has no quantity or no price",
    "purchase_removed": "the purchase it was linked to was deleted",
}


def _candidates(conn, region: str, mail: dict, taken: set) -> tuple[list[int], bool, bool]:
    """(ids of the purchases that fit the mail and are not linked to another
    mail (`taken`), whether any purchase fits at all, whether any purchase of
    the item by the character was near it at all)."""
    near = conn.execute(
        "SELECT id, quantity, unit_price, character FROM my_buys WHERE region=? AND paper=0"
        " AND item_id=? AND suffix=? AND bought_at BETWEEN ? AND ?",
        (region, mail["item_id"], mail["suffix"] or "", mail["received_at"] - MATCH_WINDOW,
         mail["received_at"] + MATCH_WINDOW)).fetchall()
    who = (mail["character"] or "").lower()
    # a purchase typed by hand has no character: it may be anyone's
    near = [r for r in near if not r[3] or r[3].lower() == who]
    fit = [r[0] for r in near
           if r[1] == mail["quantity"] and abs(r[2] - mail["unit_price"]) <= PRICE_TOLERANCE]
    return [b for b in fit if b not in taken], len(fit) > 0, bool(near)


def relink(conn: sqlite3.Connection, region: str, now: float | None = None,
           in_tx: bool = False) -> int:
    """Look for the purchase of every unlinked won mail. Returns how many were
    linked now. in_tx: the caller's addon.db transaction is open."""
    now = int(time.time() if now is None else now)
    try:
        linked = {buy for (buy,) in conn.execute(
            "SELECT buy_id FROM my_won_mails WHERE region=? AND link_state='linked'",
            (region,))}
        todo = [dict(zip(("character", "mail_key", "received_at", "item_id", "suffix",
                          "quantity", "unit_price"), r)) for r in conn.execute(
            "SELECT character, mail_key, received_at, item_id, suffix, quantity, unit_price"
            " FROM my_won_mails WHERE region=? AND link_state='unlinked'", (region,))]
        gone = [(k, c) for c, k, b in conn.execute(
            "SELECT character, mail_key, buy_id FROM my_won_mails w WHERE region=?"
            " AND link_state='linked' AND NOT EXISTS (SELECT 1 FROM my_buys b"
            " WHERE b.id = w.buy_id)", (region,))]
    except sqlite3.OperationalError:   # table not there (database before version 31)
        return 0
    fits: dict[tuple, list[int]] = {}
    updates = []
    for m in todo:
        ident = (m["character"], m["mail_key"])
        if m["item_id"] is None:
            updates.append(("unlinked", "item_unknown", None, 0, now, *ident))
        elif not m["quantity"] or m["unit_price"] is None:
            updates.append(("unlinked", "no_quantity_or_price", None, 0, now, *ident))
        else:
            fit, any_fit, near = _candidates(conn, region, m, linked)
            if fit:
                fits[ident] = fit
            else:
                reason = ("purchase_linked_elsewhere" if any_fit
                          else "purchase_differs" if near else "no_purchase")
                updates.append(("unlinked", reason, None, 0, now, *ident))
    wanted: dict[int, int] = {}
    for fit in fits.values():
        for buy in fit:
            wanted[buy] = wanted.get(buy, 0) + 1
    new = 0
    for ident, fit in fits.items():
        if len(fit) > 1:
            updates.append(("unlinked", "several_purchases", None, len(fit), now, *ident))
        elif len(fit) == 1 and wanted[fit[0]] > 1:
            updates.append(("unlinked", "purchase_shared", None, 1, now, *ident))
        elif len(fit) == 1:
            updates.append(("linked", "one_purchase", fit[0], 1, now, *ident))
            new += 1
    updates += [("unlinked", "purchase_removed", None, 0, now, c, k) for k, c in gone]
    if not updates:
        return 0
    sql = ("UPDATE my_won_mails SET link_state=?, link_reason=?, buy_id=?, candidates=?,"
           " checked_at=? WHERE region=? AND character=? AND mail_key=?")
    rows = [(s, r, b, n, t, region, c, k) for s, r, b, n, t, c, k in updates]
    if in_tx:
        conn.executemany(sql, rows)
    else:
        with addon_tx(conn):
            conn.executemany(sql, rows)
    return new


def import_won(conn: sqlite3.Connection, found: list, region: str,
               now: float | None = None) -> int:
    """Store the won mails not stored yet. ``found``: (MailResult, source
    SHA-256, source path) in the order they were read; the first file that
    holds a mail is its provenance. A second read of a mail recorded by a
    Scanner before 1.7.0 (its items taken) goes to my_mail_skipped, as for
    the other mails. Returns how many were new; then relinks."""
    from . import ingame

    now = int(time.time() if now is None else now)
    try:
        have = {(c, k) for table in ("my_won_mails", "my_mail_skipped")
                for c, k in conn.execute(f"SELECT character, mail_key FROM {table}"
                                         " WHERE region=?", (region,))}
    except sqlite3.OperationalError:
        return 0
    index = ingame._MailIndex(conn, region)
    rows, skipped = [], []
    ordered = sorted(found, key=lambda f: ingame.mail_taken(ingame.mail_key_fields(
        f[0].mail_key)))
    for m, sha, path in ordered:
        if m.outcome != OUTCOME or not m.mail_key or not m.character:
            continue
        if m.region and m.region.lower() != region:
            continue
        if (m.character, m.mail_key) in have:
            continue
        have.add((m.character, m.mail_key))
        if index.is_second_read(m.character, m.mail_key):
            skipped.append((region, m.character, m.mail_key, now))
            index.add(m.character, m.mail_key)
            continue
        index.add(m.character, m.mail_key)
        item_id, suffix = ingame.mail_item(conn, m.item_id, m.item_name)
        gross = m.gross
        unit = int(round(gross / m.quantity)) if gross and m.quantity else None
        rows.append((region, m.character, m.mail_key, m.received_at, m.house, m.realm,
                     item_id, suffix or "", m.item_name, m.quantity, gross, unit,
                     m.other_player, sha, str(path), now))
    if rows or skipped:
        with addon_tx(conn):
            conn.executemany(
                "INSERT OR IGNORE INTO my_won_mails (region, character, mail_key, received_at,"
                " house_label, realm, item_id, suffix, item_name, quantity, gross, unit_price,"
                " seller, source_sha256, source_path, imported_at)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
            conn.executemany(
                "INSERT OR IGNORE INTO my_mail_skipped (region, character, mail_key,"
                " imported_at) VALUES (?,?,?,?)", skipped)
    relink(conn, region, now)
    return len(rows)


def recover(conn: sqlite3.Connection, files: list[Path], region: str,
            now: float | None = None, log_step=None, force: bool = False) -> dict:
    """Once per database (meta RECOVERED_KEY): import the won mails still
    held by ``files`` (the Scanner's saved files and the app's kept copies),
    read only. A file that cannot be read is counted and skipped. Returns
    {"files", "read", "unreadable", "mails_seen", "new"}."""
    from . import ingame

    step = log_step or (lambda _t: None)
    out = {"files": len(files), "read": 0, "unreadable": 0, "mails_seen": 0, "new": 0}
    try:
        row = conn.execute("SELECT value FROM meta WHERE key=?", (RECOVERED_KEY,)).fetchone()
        conn.execute("SELECT 1 FROM my_won_mails LIMIT 1")
    except sqlite3.OperationalError:
        return out
    if row and not force:
        out["skipped"] = "done before"
        return out
    found = []
    for n, path in enumerate(files, 1):
        step(f"looking for won mails in kept files ({n} of {len(files)})")
        try:
            data = Path(path).read_bytes()
            try:
                _scans, mails = ingame.load_file(data, frozenset(), lost={})
            except ValueError:
                _scans, mails = ingame.load_file(data, frozenset(), salvage=True, lost={})
        except (OSError, ValueError) as exc:
            log.info("Could not read %s for won mails: %s", path, exc)
            out["unreadable"] += 1
            continue
        out["read"] += 1
        won = [m for m in mails if m.outcome == OUTCOME]
        out["mails_seen"] += len(won)
        sha = ingame.file_hash(data)
        found += [(m, sha, str(path)) for m in won]
    out["new"] = import_won(conn, found, region, now)
    conn.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)",
                 (RECOVERED_KEY, str(int(time.time() if now is None else now))))
    conn.commit()
    return out


def summary(conn: sqlite3.Connection, region: str = "") -> dict:
    """Won mails by state and reason, and the newest unlinked ones."""
    try:
        rows = conn.execute(
            "SELECT link_state, link_reason, COUNT(*), MIN(received_at), MAX(received_at)"
            " FROM my_won_mails WHERE (? = '' OR region = ?) GROUP BY 1, 2",
            (region, region)).fetchall()
        unlinked = [dict(zip(("character", "received_at", "item_id", "item_name", "quantity",
                              "gross", "reason", "candidates", "source_path"), r))
                    for r in conn.execute(
            "SELECT character, received_at, item_id, item_name, quantity, gross, link_reason,"
            " candidates, source_path FROM my_won_mails WHERE (? = '' OR region = ?)"
            " AND link_state='unlinked' ORDER BY received_at DESC LIMIT ?",
            (region, region, UNLINKED_SHOWN))]
    except sqlite3.OperationalError:
        return {"available": False}
    by_reason = {}
    total = linked = 0
    first = last = None
    for state, reason, n, lo, hi in rows:
        total += n
        if state == "linked":
            linked += n
        by_reason[reason or "not_checked"] = by_reason.get(reason or "not_checked", 0) + n
        first = lo if first is None else min(first, lo)
        last = hi if last is None else max(last, hi)
    return {"available": True, "total": total, "linked": linked, "unlinked": total - linked,
            "by_reason": by_reason, "first_at": first, "last_at": last,
            "unlinked_rows": unlinked}
