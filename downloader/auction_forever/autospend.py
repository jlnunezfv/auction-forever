"""The automatic spending limit, purchase ids and buy intents (report 45 B2a,
product owner decisions Q1-Q7 of 20-12-2026).

What the app sends Price Broker Forever (Data.lua, ``autoSpend`` and
``buyAck``) and keeps (addon.db: my_buys.buy_uid, my_shopping.intent_id,
auto_spend_state, buy_audit):

* Purchase ids. The addon names every purchase "<install>:<seq>" when you
  click Confirm. The app stores a purchase once per id (my_buys.buy_uid,
  unique per region) and acknowledges the ids it holds (``buyAck``): the
  addon drops a purchase row only once acknowledged. The same id with another
  content or time is a conflict: the first is kept, the id is never
  acknowledged, and automatic purchases pause (``blocked``) until you confirm
  you checked it.
* Buy intents (Q1). An entry you add to the buy list gets an intent id
  (my_shopping.intent_id) kept while you edit it (price, units, note) and
  through every re-export; removing it and adding it again gives a new one.
  Entries added before B2a have none: the addon keeps counting them as one
  intent per item (nothing is invented for them).
* Automatic spending limit (Q4): what automatic flips may spend in a rolling
  24 h (or 7 days), on the account and region, whatever the character,
  market, session, installation, setting change, export or /reload. 0 (the
  default) = none. The app sends the automatic purchases it holds of the
  longest window (``buys``); the addon adds its own not yet imported, each id
  once, and the purchase waiting for an answer.
* One installation (mandatory analysis 2). Two installations each see the
  purchases of the other only after an import and an export, so between
  two exports they could together spend twice the limit. A strict limit is
  only possible on one installation: automatic purchases are allowed only on
  the installation you choose here (none chosen = none). Automatic purchases
  of two installations in one window pause them (``blocked``) until the window
  has passed. A copied WTF folder carries the same installation id to a second
  computer: that cannot be told apart and is not supported (documented).
* Gold incident (Q5). Gold that left a character without a record (the
  addon's ledger at login, e.g. the game closed before saving a purchase)
  pauses automatic purchases until the window has passed or you confirm here
  that no automatic purchase was lost (``incidentAck``).
* Audit (Q7). Every change of these controls is written to buy_audit with
  the value before and after. A change that makes more buying possible (a
  higher limit, an installation chosen, an incident confirmed) needs a
  specific confirmation (``confirmed=True``); one that makes less possible
  needs only the action. History is never deleted and the spending of the
  window is never reduced.

Crafting materials keep their own counter (Q3, B2A_CRAFTING_RIESGOS.md).
Automatic flips stay locked (autoflip_lock.py): these rules decide nothing
until the product owner lifts the lock.
"""

from __future__ import annotations

import json
import logging
import sqlite3
import time
import uuid

log = logging.getLogger(__name__)

CAP = 0                 # copper, Settings, Flipping (flip_auto_spend_cap); 0 = none
WINDOW_DAYS = 1         # 1 = rolling 24 h, 7 = rolling 7 days (flip_auto_spend_window)
MAX_WINDOW_H = 168      # the purchases sent cover the longest window

UID_INDEX = ("CREATE UNIQUE INDEX IF NOT EXISTS {s}.ix_my_buys_uid ON my_buys (region, buy_uid)"
             " WHERE buy_uid IS NOT NULL")
# the key every app version uses (also the one before B2a, which recreates it at
# start): it stays on every row, so going back to an older app always opens the
# database and its import of the same SavedVariables adds nothing (R-07). Two
# purchases with ids that share a second, an item, a quantity and a price get
# the next free second (ownresults.import_broker).
OLD_INDEX = ("CREATE UNIQUE INDEX IF NOT EXISTS {s}.ix_my_buys_key ON my_buys (region, character,"
             " bought_at, item_id, quantity, unit_price, source)")
KEY_COLS = ("region", "character", "bought_at", "item_id", "quantity", "unit_price", "source")


def free_second(conn, row_key: tuple) -> int:
    """The first second at or after bought_at where `row_key` (KEY_COLS values)
    is not taken: a purchase with an id never collides with another one."""
    region, character, at, item, qty, unit, source = row_key
    while conn.execute("SELECT 1 FROM my_buys WHERE region=? AND character=? AND bought_at=?"
                       " AND item_id=? AND quantity=? AND unit_price=? AND source=?",
                       (region, character, at, item, qty, unit, source)).fetchone():
        at += 1
    return at


class NeedsConfirmation(Exception):
    """The change makes more buying possible: show before / after and ask."""

    def __init__(self, before: str, after: str):
        super().__init__(f"{before} -> {after}")
        self.before, self.after = before, after


def window_h(days: float | None = None) -> int:
    """24 or 168: the two windows the product owner allowed."""
    d = WINDOW_DAYS if days is None else days
    return 168 if (d or 1) >= 4 else 24


def new_intent_id(now: float | None = None) -> str:
    return f"L{int(now or time.time())}-{uuid.uuid4().hex[:8]}"


def legacy_id(at, item_id, quantity, unit_price) -> str:
    """The id of a purchase row of Price Broker 2.13 (no id), the same text as
    the addon's Intent.LegacyId, so such an automatic purchase counts once."""
    return f"legacy:{int(at)}:{int(item_id)}:{int(quantity)}:{int(unit_price)}"


def split_uid(uid: str) -> tuple[str, int] | None:
    install, _, seq = str(uid or "").rpartition(":")
    if not install or not seq.isdigit() or ":" in install:
        return None
    return install, int(seq)


# the columns migration 35 adds (additive; NULL for the rows already there)
V35_COLUMNS = (("my_buys", (("buy_uid", "TEXT"), ("intent_id", "TEXT"), ("auto", "INTEGER"),
                            ("sent_at", "INTEGER"), ("total", "INTEGER"))),
               ("my_shopping", (("intent_id", "TEXT"),)))


def add_columns(conn: sqlite3.Connection) -> list[str]:
    """Adds every V35_COLUMNS column a table lacks; returns the ones added
    ("table.column"). Idempotent. Migration 35 runs it, and so does
    ensure_schema at every start: a commit over several files is atomic per
    file only, so a crash can leave history.db at version 35 while addon.db
    lost the new columns; the next start repairs that (RC1 persistence
    review 1, F1)."""
    from .dbfiles import schema_of
    added = []
    for table, cols in V35_COLUMNS:
        try:
            have = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        except sqlite3.Error:
            continue
        if not have:
            continue
        for name, kind in cols:
            if name not in have:
                conn.execute(f"ALTER TABLE {schema_of(conn, table)}.{table}"
                             f" ADD COLUMN {name} {kind}")
                added.append(f"{table}.{name}")
    return added


def ensure_schema(conn: sqlite3.Connection) -> None:
    """The unique keys of my_buys: the old key on every row (an older app opens
    the database and dedupes against it, R-07) and, after migration 35, one per
    purchase id. A database changed by an early build of B2a (the old key replaced
    by one for rows without an id) gets the old key back: a purchase with an id
    sharing it with another moves to the next free second. Run at every start and
    by migration 35; idempotent. A column of migration 35 missing (a torn
    commit over several files, see add_columns) is added first."""
    from .dbfiles import schema_of
    try:
        repaired = add_columns(conn)
    except sqlite3.Error as exc:
        log.warning("my_buys / my_shopping: the columns of migration 35 could not be"
                    " added: %s", exc)
        repaired = []
    if repaired:
        log.warning("Database repaired: columns of migration 35 were missing (%s)",
                    ", ".join(repaired))
    try:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(my_buys)")}
    except sqlite3.Error:
        return
    if not cols:
        return
    where = schema_of(conn, "my_buys")
    if "buy_uid" in cols:
        if "total" not in cols:     # a database migrated by an early build of B2a (review N2)
            conn.execute(f"ALTER TABLE {where}.my_buys ADD COLUMN total INTEGER")
        conn.execute(UID_INDEX.format(s=where))
        have = {r[0] for r in conn.execute(f"SELECT name FROM {where}.sqlite_master"
                                           " WHERE type='index' AND tbl_name='my_buys'")}
        if "ix_my_buys_key" not in have:
            # a row with an id moves whether its twin is older or newer: the row
            # without an id is what the older app wrote and must keep its key
            # (fourth review P2-2)
            twins = conn.execute(
                "SELECT rowid, " + ", ".join(KEY_COLS) + " FROM my_buys b WHERE buy_uid IS NOT NULL"
                " AND EXISTS (SELECT 1 FROM my_buys o WHERE o.rowid <> b.rowid"
                " AND (o.rowid < b.rowid OR o.buy_uid IS NULL) AND "
                + " AND ".join(f"o.{c} IS b.{c}" for c in KEY_COLS) + ") ORDER BY rowid").fetchall()
            for rowid, *key in twins:
                conn.execute("UPDATE my_buys SET bought_at=? WHERE rowid=?",
                             (free_second(conn, tuple(key)), rowid))
        conn.execute(f"DROP INDEX IF EXISTS {where}.ix_my_buys_key_noid")
    try:
        conn.execute(OLD_INDEX.format(s=where))
    except sqlite3.IntegrityError as exc:
        # never stop the database from opening: the purchases with an id are
        # still kept once by ix_my_buys_uid; an older app would not open it
        log.warning("my_buys: the key of older app versions could not be restored: %s", exc)


# -- state and audit ----------------------------------------------------------------------
def _get(conn, region: str, key: str) -> str | None:
    try:
        row = conn.execute("SELECT value FROM auto_spend_state WHERE region=? AND key=?",
                           (region, key)).fetchone()
    except sqlite3.OperationalError:
        return None
    return row[0] if row else None


def _set(conn, region: str, key: str, value) -> None:
    if value is None:
        conn.execute("DELETE FROM auto_spend_state WHERE region=? AND key=?", (region, key))
    else:
        conn.execute("INSERT OR REPLACE INTO auto_spend_state (region, key, value) VALUES (?,?,?)",
                     (region, key, str(value)))


def audit(conn, region: str, action: str, before, after, detail: str = "",
          now: float | None = None) -> None:
    conn.execute("INSERT INTO buy_audit (region, at, action, before, after, detail)"
                 " VALUES (?,?,?,?,?,?)",
                 (region, int(now or time.time()), action,
                  None if before is None else str(before), None if after is None else str(after),
                  detail or None))


def import_audit(conn, region: str, e: dict) -> None:
    """One answer recorded in the game that raised what can be bought
    automatically (Buy.Resolve "failed" on an automatic purchase, third review
    P2-2), stored once in buy_audit."""
    try:
        at = int(e["at"])
    except (KeyError, TypeError, ValueError):
        return
    action = "game:" + str(e.get("action") or "?")
    detail = (f"id {e.get('id') or '?'}, item {e.get('item') or '?'} x {e.get('qty') or '?'},"
              f" total {e.get('total') or '?'}")
    if conn.execute("SELECT 1 FROM buy_audit WHERE region=? AND at=? AND action=? AND detail=?",
                    (region, at, action, detail)).fetchone():
        return
    audit(conn, region, action, e.get("before"), e.get("after"), detail, now=at)


def audit_rows(conn, region: str, limit: int = 200) -> list[dict]:
    try:
        rows = conn.execute("SELECT at, action, before, after, detail FROM buy_audit"
                            " WHERE region=? ORDER BY id DESC LIMIT ?", (region, limit)).fetchall()
    except sqlite3.OperationalError:
        return []
    return [dict(zip(("at", "action", "before", "after", "detail"), r)) for r in rows]


def installation(conn, region: str) -> str:
    return _get(conn, region, "install") or ""


def install_change(region: str, before: str, install: str, confirmed: bool = False,
                   now: float | None = None) -> list[tuple]:
    """The statements that choose the one installation allowed to make
    automatic purchases ("" = none), with their audit row. Choosing one (more
    buying possible) needs confirmed=True; choosing none needs only the action."""
    install = (install or "").strip()
    if install == (before or ""):
        return []
    if install and not confirmed:
        raise NeedsConfirmation(before or "none", install)
    now = int(now or time.time())
    # the audit's "before" is read from the database in the same transaction
    out: list[tuple] = [
        ("INSERT INTO buy_audit (region, at, action, before, after, detail)"
         " SELECT ?, ?, 'install', COALESCE((SELECT value FROM auto_spend_state WHERE"
         " region=? AND key='install'), 'none'), ?, NULL", (region, now, region,
                                                             install or "none")),
        ("DELETE FROM auto_spend_state WHERE region=? AND key='install'", (region,))]
    if install:
        out.append(("INSERT INTO auto_spend_state (region, key, value) VALUES (?, 'install', ?)",
                    (region, install)))
    return out


def set_installation(conn, region: str, install: str, confirmed: bool = False,
                     now: float | None = None) -> None:
    for sql, args in install_change(region, installation(conn, region), install, confirmed, now):
        conn.execute(sql, args)


def known_installs(conn, region: str) -> list[str]:
    """Installations this database has seen (decision journal, purchase ids)."""
    out: set[str] = set()
    for sql in ("SELECT install FROM dj_install WHERE region=?",
                "SELECT buy_uid FROM my_buys WHERE region=? AND buy_uid IS NOT NULL"):
        try:
            for (v,) in conn.execute(sql, (region,)):
                parts = split_uid(v) if ":" in str(v) else (str(v), 0)
                if parts:
                    out.add(parts[0])
        except sqlite3.OperationalError:
            continue
    return sorted(out)


def note_settings(conn, region: str, now: float | None = None) -> None:
    """Writes the limit and window to the audit when they changed since the
    last export (the Settings page saves them; this keeps the trace)."""
    cur = f"{int(CAP)}|{window_h()}"
    before = _get(conn, region, "settings") or "0|24"   # nothing recorded: the defaults
    if before != cur:
        _set(conn, region, "settings", cur)
        audit(conn, region, "limit", before, cur, "cap copper | window h", now=now)
        try:
            old_h = int(before.split("|")[1])
        except (IndexError, ValueError):
            old_h = 24
        if window_h() < old_h:
            # third review P1-B: the app, not the addon's own memory, keeps the
            # longer window in force until it has passed since the change
            _set(conn, region, "window_hold", f"{old_h}|{int(now or time.time())}")
    elif _get(conn, region, "settings") is None:
        _set(conn, region, "settings", cur)


def needs_confirmation(old_cap: int, new_cap: int, old_days: float, new_days: float) -> bool:
    """A higher limit makes more buying possible; a shorter window frees it
    only after the longer one has passed (the addon), so it needs none."""
    # a shorter window lets the same limit be spent more often (review N5)
    shorter = window_h(new_days) < window_h(old_days) and int(new_cap) > 0
    return int(new_cap) > int(old_cap) or shorter


def _setting(analysis: dict, key: str):
    from . import tuning
    p = tuning.BY_KEY[key]
    return p.clean((analysis or {}).get(key, p.default))


def capacity_raised(old_analysis: dict, new_analysis: dict) -> tuple[str, str] | None:
    """(before, after) when saving these settings raises the automatic
    spending limit (Settings asks for a confirmation), else None."""
    from . import fmt
    old_cap, new_cap = (_setting(a, "flip_auto_spend_cap") for a in (old_analysis, new_analysis))
    old_d, new_d = (_setting(a, "flip_auto_spend_window") for a in (old_analysis, new_analysis))
    if not needs_confirmation(old_cap, new_cap, old_d, new_d):
        return None

    def text(cap, days):
        return f"{fmt.format_money(int(cap))} in {'7 days' if window_h(days) == 168 else '24 h'}"
    return text(old_cap, old_d), text(new_cap, new_d)


# -- purchases ----------------------------------------------------------------------------
def record_conflict(conn, region: str, uid: str, now: float | None = None,
                    content=None) -> None:
    """The same purchase id with another content. Each different content is
    recorded once (the addon's row is imported again at every import); a new
    one reopens an id you had checked (second review N4)."""
    import hashlib
    sig = f"{uid}#{hashlib.sha1(repr(content).encode()).hexdigest()[:10]}"
    seen = (_get(conn, region, "conflict_sigs") or "").split()
    if sig in seen:
        return
    _set(conn, region, "conflict_sigs", " ".join(seen + [sig]))
    known = (_get(conn, region, "conflicts") or "").split()
    if uid not in known:
        _set(conn, region, "conflicts", " ".join(known + [uid]))
    checked = (_get(conn, region, "conflicts_checked") or "").split()
    if uid in checked:
        _set(conn, region, "conflicts_checked", " ".join(u for u in checked if u != uid) or None)
    audit(conn, region, "conflict", None, uid, "same purchase id, other content", now=now)


def conflicts(conn, region: str) -> list[str]:
    """Purchase ids imported with two contents: never acknowledged (the addon
    keeps its rows), and automatic purchases stay paused until you confirm
    that you checked them (conflicts_checked_change)."""
    checked = set((_get(conn, region, "conflicts_checked") or "").split())
    return [u for u in (_get(conn, region, "conflicts") or "").split() if u not in checked]


def unacked_conflicts(conn, region: str) -> set[str]:
    return set((_get(conn, region, "conflicts") or "").split())


def conflicts_checked_change(conn, region: str, confirmed: bool = False,
                             now: float | None = None) -> list[tuple]:
    """You checked the purchases in conflict: automatic purchases may resume
    (more buying possible: confirmed=True). The ids stay unacknowledged and
    on record."""
    open_ids = conflicts(conn, region)
    if not open_ids:
        return []
    if not confirmed:
        raise NeedsConfirmation(f"paused ({len(open_ids)} purchase ids in conflict)",
                                "automatic purchases allowed again")
    done = sorted(set((_get(conn, region, "conflicts_checked") or "").split()) | set(open_ids))
    now = int(now or time.time())
    return [("INSERT OR REPLACE INTO auto_spend_state (region, key, value)"
             " VALUES (?, 'conflicts_checked', ?)", (region, " ".join(done))),
            ("INSERT INTO buy_audit (region, at, action, before, after, detail)"
             " VALUES (?,?,?,?,?,?)", (region, now, "conflicts", "paused", "checked",
                                       " ".join(open_ids)))]


def _incident_parts(conn, region: str) -> dict[int, list]:
    """{start: [amount, last gap, character]} of the open incident. An
    incident stored by an earlier build (one line) is one part."""
    raw = _get(conn, region, "incident_parts")
    if raw:
        try:
            parts = {int(k): [int(v[0]), int(v[1]), str(v[2] or "")]
                     for k, v in json.loads(raw).items()}
            if parts:
                return parts
        except (ValueError, TypeError, AttributeError, IndexError, KeyError):
            # fifth review P2-E: a damaged value never stops an import
            log.warning("auto_spend_state incident_parts unreadable: the single incident is used")
    old = _get(conn, region, "incident")
    if not old:
        return {}
    at, amount, char, last = (old.split("|") + ["", "", ""])[:4]
    try:
        return {int(at): [int(amount or 0), int(last or at), char]}
    except ValueError:
        return {}


def note_incident(conn, region: str, inc: dict | None, now: float | None = None) -> None:
    """The addon's open gold incident (autoIncident) as imported. Imported
    again at every import: the same start keeps its largest amount. Another
    start while the stored one is still open is a second incident (the
    SavedVariables file was restored before a new gap): both are kept and
    both reserve, the newer never overwrites the older (fourth review P1-2)."""
    if not isinstance(inc, dict) or not inc.get("at"):
        return
    try:
        at, amount = int(inc["at"]), int(inc.get("amount") or 0)
    except (TypeError, ValueError):
        return
    try:
        last = int(inc.get("last") or at)
    except (TypeError, ValueError):
        last = at
    char = str(inc.get("char") or "")
    if last <= int(_get(conn, region, "incident_ack") or 0):
        return                        # already confirmed (fifth review P2-D: a restored file)
    cur = incident(conn, region, now)
    parts = _incident_parts(conn, region)
    if cur and (cur["acknowledged"] or cur["over"]):
        # the stored one ended: only this one is open (a later gap of one of its
        # parts never brings the other, confirmed parts back: sixth review P2-1)
        parts = {at: parts[at]} if at in parts else {}
    old = parts.get(at)
    if old:
        parts[at] = [max(int(old[0]), amount), max(int(old[1]), last), old[2] or char]
    else:
        parts[at] = [amount, last, char]
    _set(conn, region, "incident_parts", json.dumps({str(k): v for k, v in sorted(parts.items())}))
    total = sum(int(p[0]) for p in parts.values())
    first = min(parts)
    newest = max(int(p[1]) for p in parts.values())
    _set(conn, region, "incident", f"{first}|{total}|{parts[first][2]}|{newest}")


def incident(conn, region: str, now: float | None = None) -> dict | None:
    """The gold incident imported (every open part together): acknowledged
    (up to its last gap) and over (its window, the held longer one included,
    has passed: the addon resumes by itself)."""
    raw = _get(conn, region, "incident")
    if not raw:
        return None
    at, amount, char, last = (raw.split("|") + ["", "", ""])[:4]
    last_at = int(last or at)
    ack = int(_get(conn, region, "incident_ack") or 0)
    parts = _incident_parts(conn, region)
    return {"at": int(at), "amount": int(amount or 0), "char": char, "last": last_at,
            "parts": [{"at": k, "amount": int(v[0])} for k, v in sorted(parts.items())],
            "acknowledged": ack >= last_at,
            "over": int(now or time.time()) >= last_at + effective_window_h(conn, region, now) * 3600}


def effective_window_h(conn, region: str, now: float | None = None) -> int:
    """The window in force: the one set, or the longer one still held after it
    was shortened (fourth review P2-4: the addon applies the same)."""
    hold = window_hold(conn, region, now)
    return max(window_h(), hold[0] if hold else 0)


def incident_ack_change(region: str, inc: dict | None, confirmed: bool = False,
                        now: float | None = None) -> list[tuple]:
    """You checked that the gold that left without a record was no automatic
    purchase: the pause ends. More buying possible, so confirmed=True."""
    if not inc or inc.get("acknowledged"):
        return []
    if not confirmed:
        raise NeedsConfirmation("paused", "automatic purchases allowed again")
    now = int(now or time.time())
    return [("INSERT OR REPLACE INTO auto_spend_state (region, key, value)"
             " VALUES (?, 'incident_ack', ?)", (region, str(int(inc.get("last") or inc["at"])))),
            ("INSERT INTO buy_audit (region, at, action, before, after, detail)"
             " VALUES (?,?,?,?,?,?)", (region, now, "incident", "paused", "acknowledged",
                                       f"{inc.get('amount')} copper, {inc.get('char')},"
                                       f" at {inc['at']}"))]


def acknowledge_incident(conn, region: str, confirmed: bool = False,
                         now: float | None = None) -> None:
    for sql, args in incident_ack_change(region, incident(conn, region), confirmed, now):
        conn.execute(sql, args)


def status(conn, region: str, now: float | None = None) -> dict:
    """What Buy list, Prepared for addon shows and its buttons need."""
    return {"summary": summary(conn, region, now), "install": installation(conn, region),
            "installs": known_installs(conn, region), "incident": incident(conn, region, now),
            "conflicts": conflicts(conn, region)}


def auto_buys(conn, region: str, now: float | None = None,
              hours: float = MAX_WINDOW_H) -> list[dict]:
    """The automatic purchases of the last `hours`: id, time of Confirm and
    total. Rows of 2.13 (no id) bought from an automatic flip get their
    legacy id."""
    now = int(now or time.time())
    try:
        rows = conn.execute(
            "SELECT buy_uid, COALESCE(sent_at, bought_at), item_id, quantity, unit_price, total"
            " FROM my_buys WHERE region=? AND paper=0 AND source='buy tab'"
            " AND (auto=1 OR (buy_uid IS NULL AND buy_for='flip'))"
            " AND COALESCE(sent_at, bought_at) >= ?", (region, now - int(hours * 3600))).fetchall()
    except sqlite3.OperationalError:
        return []
    out = []
    for uid, at, item, qty, unit, total in rows:
        out.append({"id": uid or legacy_id(at, item, qty, unit), "at": int(at),
                    "total": int(total) if total else int(qty) * int(unit)})
    out.sort(key=lambda b: (b["at"], b["id"]))
    return out


def ack_ranges(conn, region: str) -> dict[str, str]:
    """{install: "1-57,59"}: the purchase ids this database holds (none in
    conflict). The addon drops a row only when its exact id is listed."""
    try:
        uids = [r[0] for r in conn.execute(
            "SELECT buy_uid FROM my_buys WHERE region=? AND buy_uid IS NOT NULL", (region,))]
    except sqlite3.OperationalError:
        return {}
    bad = unacked_conflicts(conn, region)
    seqs: dict[str, list[int]] = {}
    for uid in uids:
        if uid in bad:
            continue
        parts = split_uid(uid)
        if parts:
            seqs.setdefault(parts[0], []).append(parts[1])
    out = {}
    for install, values in seqs.items():
        values = sorted(set(values))
        ranges, start, prev = [], values[0], values[0]
        for v in values[1:]:
            if v != prev + 1:
                ranges.append((start, prev))
                start = v
            prev = v
        ranges.append((start, prev))
        out[install] = ",".join(f"{a}" if a == b else f"{a}-{b}" for a, b in ranges)
    return out


def blocked_reason(conn, region: str, now: float | None = None) -> str | None:
    """Why the app pauses automatic purchases, or None."""
    if conflicts(conn, region):
        return ("a purchase id was imported twice with different content: check the purchases"
                " of the Buy tab")
    installs = set()
    for b in auto_buys(conn, region, now, window_h()):
        parts = split_uid(b["id"])
        if parts:
            installs.add(parts[0])
    if len(installs) > 1:
        return (f"automatic purchases from {len(installs)} installations in the same window:"
                " a limit cannot be shared by two installations")
    return None


def spent(conn, region: str, now: float | None = None) -> int:
    """Automatic spending of the window as this database knows it (the addon
    adds what it has not imported yet)."""
    return sum(b["total"] for b in auto_buys(conn, region, now, window_h()))


def for_game(conn, region: str, now: float | None = None) -> dict:
    """AppData.autoSpend."""
    now = int(now or time.time())
    out = {"cap": max(0, int(CAP or 0)), "windowH": window_h(),
           "install": installation(conn, region),
           "buys": auto_buys(conn, region, now)}
    why = blocked_reason(conn, region, now)
    if why:
        out["blocked"] = why
    ack = _get(conn, region, "incident_ack")
    if ack:
        out["incidentAck"] = int(ack)
    hold = window_hold(conn, region, now)
    if hold:
        out["holdH"], out["holdUntil"] = hold
    inc = incident(conn, region, now)
    if inc and not inc["acknowledged"] and not inc["over"]:
        # third review P1-A: sent back so a restored SavedVariables file cannot
        # erase an open gold incident
        out["incident"] = {"at": inc["at"], "last": inc["last"], "amount": inc["amount"],
                           "parts": inc["parts"],
                           "char": inc["char"]}
    return out


def window_hold(conn, region: str, now: float | None = None) -> tuple[int, int] | None:
    """(hours, until) of a longer window that still applies after the window
    was shortened in Settings (third review P1-B), else None."""
    raw = _get(conn, region, "window_hold")
    if not raw:
        return None
    try:
        h, at = (int(x) for x in raw.split("|")[:2])
    except ValueError:
        return None
    until = at + h * 3600
    if h <= window_h() or int(now or time.time()) >= until:
        return None
    return h, until


def summary(conn, region: str, now: float | None = None) -> str:
    """One line for Buy list, Prepared for addon."""
    from . import fmt
    h = window_h()
    span = "24 h" if h == 24 else "7 days"
    install = installation(conn, region)
    parts = [f"Automatic spending: {fmt.format_money(spent(conn, region, now))} of"
             f" {fmt.format_money(int(CAP or 0))} in the last {span}"
             + (" (0 = no automatic purchase)" if not CAP else ""),
             f"installation allowed: {install or 'none (no automatic purchase)'}"]
    why = blocked_reason(conn, region, now)
    if why:
        parts.append(f"paused: {why}")
    inc = incident(conn, region, now)
    if inc and not inc["acknowledged"] and not inc["over"]:
        resumes = inc["last"] + effective_window_h(conn, region, now) * 3600
        parts.append(f"gold left {inc['char'] or 'a character'} without a record"
                     f" ({fmt.format_money(inc['amount'])}, {fmt.time_text(inc['at'])}"
                     + (f", again {fmt.time_text(inc['last'])}" if inc["last"] != inc["at"] else "")
                     + f"): paused in the game until {fmt.time_text(resumes)} or until you confirm")
    return "  ·  ".join(parts)


# -- Data.lua ----------------------------------------------------------------------------
def to_lua(spend: dict, acks: dict) -> list[str]:
    from .broker_export import _lua_scalar, _lua_string
    lines = []
    if spend:
        buys = ", ".join(f"{{ id = {_lua_string(b['id'])}, at = {int(b['at'])},"
                         f" total = {int(b['total'])} }}" for b in spend.get("buys") or [])
        extra = ""
        if spend.get("blocked"):
            extra += f", blocked = {_lua_string(spend['blocked'])}"
        if spend.get("incidentAck"):
            extra += f", incidentAck = {int(spend['incidentAck'])}"
        if spend.get("holdH"):
            extra += f", holdH = {int(spend['holdH'])}, holdUntil = {int(spend['holdUntil'])}"
        inc = spend.get("incident")
        if inc:
            extra += (f", incident = {{ at = {int(inc['at'])}, last = {int(inc['last'])},"
                      f" amount = {int(inc['amount'])}, char = {_lua_string(inc.get('char') or '')}"
                      + "".join(f"{', parts = { ' if i == 0 else ', '}{{ at = {int(p['at'])},"
                                f" amount = {int(p['amount'])} }}"
                                for i, p in enumerate(inc.get("parts") or []))
                      + (" }" if inc.get("parts") else "") + " }")
        lines.append(f"  autoSpend = {{ cap = {_lua_scalar(int(spend.get('cap') or 0))},"
                     f" windowH = {int(spend.get('windowH') or 24)},"
                     f" install = {_lua_string(spend.get('install') or '')}{extra},"
                     f" buys = {{ {buys} }} }},")
    if acks:
        inner = ", ".join(f"[{_lua_string(i)}] = {_lua_string(r)}" for i, r in sorted(acks.items()))
        lines.append(f"  buyAck = {{ {inner} }},")
    return lines
