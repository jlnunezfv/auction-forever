"""The decision journal, app side (Phase 0 PR 6 MVP, PR 8 full coverage).

Price Broker Forever 2.8.0+ writes one record per post made from its tab
(Journal.lua): the recommendation as one observation captured when it was
produced, what you did, what the post call returned, and which data and
settings the recommendation came from; later, execution records say how far
the game is known to have carried the post out. Since 2.10.0 (record version
2, PR 8) every opportunity looked at in the tab ends with one record: an
explicit action (POST / OVERRIDE / VENDOR / DISENCHANT), an inferred one
(WAIT / NONE: the units were held, nobody acted) or UNRESOLVED (the units left
the bags with no action seen, or it expired or was evicted unseen); the open
ones come with the saved file (dj.open). This module

* reads the records of the saved file (PriceBrokerForeverDB.dj) and stores
  each one whole (raw) with its fields as columns (dj_decision,
  dj_execution); a record already stored is skipped (the import is
  idempotent); any other content under an id already stored is kept in
  dj_conflict (every distinct one), never over the first, and the id is
  left out of the acknowledgement while the conflict is unresolved;
* stores the opportunities (dj_opportunity) and the installs (dj_install:
  when the journal was first loaded, independent of any record);
* records what the journal could not write (overflow lines: journal full,
  a record that could not be built), lines that do not read ('malformed')
  and seq numbers missing with no known cause ('unknown') in dj_gap; an
  unknown gap filled by a later import gets resolved_at, never deleted;
* derives each decision's execution status from the evidence only: a post
  call that returned is 'awaiting' until an execution record says
  confirmed / failed / unknown (never "posted" from the call alone);
* links each decision to its post: 'explicit' when the post log entry names
  the decision id (2.8.0+); otherwise, for recovery only, 'recovered' when
  exactly one post fits and that post fits no other decision, re-checked at
  every import (a later candidate makes it 'ambiguous'); my_posts.decision_id
  is only ever the explicit id from the post log;
* tells the addon which records are stored (ack_ranges, written into the
  next price file as journalAck): committed rows only, after the import's
  commit with synchronous = FULL, and never an id with an unresolved
  conflict.

Nothing here changes a price, a recommendation or any table outside the
journal's. The outcome of a decision (dj_outcome) is PR 9's work: no gold,
sale or value is worked out here for any action.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import sqlite3
import time
from dataclasses import dataclass, field

from .dbtx import addon_tx

log = logging.getLogger(__name__)

VERSION = 2  # record layout this app reads in full (Journal.VERSION)
# The decision record of version 1, in order (Journal.FIELDS in Journal.lua).
FIELDS_V1 = ("v", "d", "o", "op", "oat", "orv", "c", "t", "m", "i", "s", "b",
             "rt", "rk", "rp", "rd", "rq", "rm", "rh", "rc",
             "a", "ap", "aq", "ad", "am", "ah",
             "ps", "ex", "p", "ph", "av", "x", "ta", "ts", "tc", "tp", "tl", "mv",
             "ub", "ue", "uo", "dd", "ag", "sa")
# Version 2 (PR 8) appends the evidence class, the opportunity's units, the
# units of the previous attempt that showed again (qr) and the observation
# continuity (oc).
FIELDS = FIELDS_V1 + ("ev", "em", "oq0", "oq", "qa", "bl", "ob", "ols", "qr", "oc")
FIELDS_OF = {1: FIELDS_V1, 2: FIELDS}
# An open opportunity (Journal.OPEN_FIELDS); PR 6 wrote the first five.
OPEN_FIELDS = ("id", "at", "rev", "parent", "rp", "rk", "rt", "seen", "q0", "q", "ob", "qa", "bl",
               "qr", "qp", "pd", "pc", "ic", "rd", "rq", "rm", "rh", "rc", "x", "ta", "ts", "tc",
               "tp", "tl", "mv", "dd")
OPEN_TEXT = {"id", "parent", "rk", "ob", "pd", "rm", "rh", "rc", "x", "mv"}
OPEN_FLOATS = {"dd"}
# The execution record (Journal.EXEC_FIELDS), "E" + version.
EXEC_FIELDS = ("v", "e", "d", "t", "r", "id", "mt", "dt")
INTS = {"oat", "orv", "t", "i", "b", "rt", "rp", "rd", "rq", "ap", "aq", "ad", "ps", "ph",
        "ta", "ts", "tc", "tp", "tl", "ub", "ue", "uo", "ag", "sa", "id",
        "oq0", "oq", "qa", "bl", "ols", "qr"}
FLOATS = {"p", "dd"}
REQUIRED = ("d", "c", "t", "i", "a")
# What each action is as evidence (PR 8): explicit = the player did it (and
# the addon saw it), inferred = nobody acted and the units were held,
# unknown = no attribution is possible. A record whose class does not match
# its action does not read: nothing is ever upgraded on the way.
EVIDENCE = {"POST": "explicit", "OVERRIDE": "explicit", "VENDOR": "explicit",
            "DISENCHANT": "explicit", "WAIT": "inferred", "NONE": "inferred",
            "UNRESOLVED": "unknown"}
ACTIONS = tuple(EVIDENCE)
POST_ACTIONS = ("POST", "OVERRIDE")
# How each action can come about (a record whose method does not fit its
# action does not read).
METHODS_OF = {"POST": ("post",), "OVERRIDE": ("post",), "VENDOR": ("merchant",),
              "DISENCHANT": ("spell",), "WAIT": ("timeout", "timeout_changed"),
              "NONE": ("timeout", "timeout_changed"),
              "UNRESOLVED": ("left_bags", "expired", "evicted", "interrupted")}
METHODS = tuple(sorted({m for ms in METHODS_OF.values() for m in ms}))
CONTINUITY = ("interrupted",)
REC_KINDS = ("POST", "WAIT", "VENDOR", "DE", "NONE")
RESULTS = ("confirmed", "failed", "unknown", "reversed")
# A confirmation that names no auction: a vendor sale (the exact gold) or a
# disenchant (the cast succeeded). A post is confirmed only with its auction.
CONFIRMED_WITHOUT_AUCTION = ("ledger_exact", "spellcast")
# Execution evidence that can only belong to one kind of action (review
# P0-38): a spellcast never confirms a post, a buyback never reverses a
# disenchant. timeout / reload belong to any sent action.
EXEC_METHODS_OF = {
    "post": ("single", "same", "fifo", "foreign", "error"),
    "vendor": ("ledger_exact", "ledger_inexact", "ledger_ambiguous", "merchant_closed",
               "bags_unchanged", "buyback", "buyback_ambiguous", "buyback_unattributed",
               "buyback_unconfirmed"),
    "de": ("spellcast", "attribution_off", "target_still_there"),
}
ACTION_FAMILY = {"POST": "post", "OVERRIDE": "post", "VENDOR": "vendor", "DISENCHANT": "de"}
CODES = ("BASE_UNDERCUT", "APP_PRICE", "WALL", "WALL_CAPPED_P75", "FLOOR_WAIT", "RESERVE_WAIT",
         "CRAFT_FLOOR_WAIT", "CRAFT_FLOOR_RAISE", "GEAR_POST", "GEAR_VENDOR", "GEAR_DE",
         "GEAR_WAIT", "NO_DATA", "STALE_DATA", "SEARCH_INCOMPLETE", "USER_PRICE", "USER_MODE",
         "FLOOR_RAISE", "FLIP_RESALE", "APP_QUEUE_PRICE", "NEVER_BELOW",
         "USER_DURATION", "USER_QUANTITY", "SETTINGS_CHANGED",
         # report 45 decision 12 (PR A2a): flip mode set the original target aside /
         # you posted at the original target with the Flip price button
         "FLIP_TARGET_UNSUPPORTED", "USER_FLIP_TARGET")
OVERFLOW_CAUSES = ("full", "serialize", "capture", "folded",   # [":" + action] since PR 8
                   "unsupported")      # a capture this client cannot attribute (review P0-36)
ID_RE = re.compile(r"^([^:|]+):([^:|]+):(\d+)$")
OPP_RE = re.compile(r"^([^:|]+):([^:|]+):o(\d+)$")
ESCAPE_RE = re.compile(r"%([0-9A-Fa-f]{2})")
# Recovery only (a post log entry without the decision id): the post must
# fall within this window of the decision.
LINK_BEFORE_S = 5
LINK_AFTER_S = 1800
ACK_DAYS = 180       # sessions imported in this many days are acknowledged to the addon


class Malformed(ValueError):
    pass


@dataclass
class Report:
    records: int = 0
    new: int = 0
    executions: int = 0
    duplicates: int = 0
    conflicts: int = 0
    malformed: int = 0
    newer_version: int = 0
    overflow_lines: int = 0
    unknown_gaps: int = 0
    explicit_links: int = 0
    recovered_links: int = 0
    ambiguous_links: int = 0
    open_opportunities: int = 0
    ack_loads: int = 0          # 10G.4-B: new ack-load lines of the game (dj.ackLoads)
    warnings: list = field(default_factory=list)

    def as_dict(self) -> dict:
        return dict(self.__dict__)


def unescape(text: str) -> str:
    return ESCAPE_RE.sub(lambda m: chr(int(m.group(1), 16)), text)


def _float(name: str, text: str):
    if text == "":
        return None
    try:
        value = float(text)
    except ValueError:
        raise Malformed(f"field {name} is not a number: {text[:40]!r}") from None
    if value != value or value in (float("inf"), float("-inf")):
        raise Malformed(f"field {name} is not a finite number")
    return value


def _int(name: str, text: str):
    if text == "":
        return None
    if re.fullmatch(r"-?\d+", text):
        return int(text)
    value = _float(name, text)          # Lua may write a whole number as 5.0000
    if value != int(value):
        raise Malformed(f"field {name} is not a whole number: {text[:40]!r}")
    return int(value)


def _fields(names, parts) -> dict:
    out: dict = {}
    for name, text in zip(names, parts):
        text = unescape(text)
        if name in INTS:
            out[name] = _int(name, text)
        elif name in FLOATS:
            out[name] = _float(name, text)
        else:
            out[name] = text if text != "" else None
    return out


def _id(text, what: str) -> tuple[str, str, int]:
    m = ID_RE.match(text or "")
    if not m or int(m.group(3)) < 1:
        raise Malformed(f"{what} id {str(text)[:60]!r}")
    return m.group(1), m.group(2), int(m.group(3))


def parse(record) -> dict:
    """The fields of one decision record (Malformed when it does not read).
    Empty fields are None: unknown, never 0. A record of a newer layout
    (v > VERSION, more fields) is read for the fields this app knows."""
    if not isinstance(record, str):
        raise Malformed(f"not a string: {type(record).__name__}")
    parts = record.split("|")
    if not parts[0].isdigit():
        raise Malformed("no journal version")
    version = int(parts[0])
    names = FIELDS_OF.get(version, FIELDS)
    if version < 1 or (version <= VERSION and len(parts) != len(names)) or \
            (version > VERSION and len(parts) < len(FIELDS)):
        raise Malformed(f"version {version} with {len(parts)} fields")
    out = _fields(names, parts)
    out["v"] = version
    if version == 1:            # PR 6 recorded posts only: explicit by construction
        out["ev"], out["em"] = "explicit", "post"
    for name in REQUIRED:
        if out.get(name) is None:
            raise Malformed(f"field {name} is empty")
    out["install"], out["session"], out["seq"] = _id(out["d"], "decision")
    if out.get("o") is not None and not OPP_RE.match(out["o"]):
        raise Malformed(f"opportunity id {out['o'][:60]!r}")
    if out["a"] not in ACTIONS or (version == 1 and out["a"] not in POST_ACTIONS):
        raise Malformed(f"action {out['a'][:20]!r}")
    if version >= 2 and out.get("ev") != EVIDENCE[out["a"]]:
        raise Malformed(f"evidence {str(out.get('ev'))[:20]!r} for action {out['a']}")
    if version >= 2 and out.get("em") is not None and out["em"] not in METHODS_OF[out["a"]]:
        raise Malformed(f"method {out['em'][:20]!r} for action {out['a']}")
    if out.get("oc") is not None and out["oc"] not in CONTINUITY:
        raise Malformed(f"continuity {out['oc'][:20]!r}")
    if out.get("ob") is not None and not OPP_RE.match(out["ob"]):
        raise Malformed(f"previous opportunity id {out['ob'][:60]!r}")
    for name in ("oq0", "oq", "qa", "bl", "qr", "aq"):
        if out.get(name) is not None and out[name] < 0:
            raise Malformed(f"field {name} is negative")
    if out.get("rk") is not None and out["rk"] not in REC_KINDS:
        raise Malformed(f"recommendation kind {out['rk'][:20]!r}")
    if out.get("p") is not None and not 0.0 <= out["p"] <= 1.0:
        raise Malformed("shown chance outside 0..1")
    if "-" not in out["c"]:
        raise Malformed("character without realm")
    unknown = [c for c in (out.get("rc") or "").split(",") if c and c not in CODES]
    if unknown:
        raise Malformed(f"unknown reason code {unknown[0][:30]!r}")
    out["newer"] = version > VERSION
    return out


def parse_exec(record) -> dict:
    """The fields of one execution record ("E1|...")."""
    if not isinstance(record, str) or not record.startswith("E"):
        raise Malformed("not an execution record")
    parts = record.split("|")
    if not parts[0][1:].isdigit():
        raise Malformed("no execution record version")
    version = int(parts[0][1:])
    if version < 1 or (version <= VERSION and len(parts) != len(EXEC_FIELDS)) or \
            (version > VERSION and len(parts) < len(EXEC_FIELDS)):
        raise Malformed(f"execution version {version} with {len(parts)} fields")
    out = _fields(EXEC_FIELDS, parts)
    out["v"] = version
    for name in ("e", "d", "t", "r"):
        if out.get(name) is None:
            raise Malformed(f"field {name} is empty")
    out["install"], out["session"], out["seq"] = _id(out["e"], "execution")
    _id(out["d"], "decision")
    if out["r"] not in RESULTS or (version == 1 and out["r"] == "reversed"):
        raise Malformed(f"result {out['r'][:20]!r}")
    if out["r"] == "confirmed" and out.get("id") is None and \
            out.get("mt") not in CONFIRMED_WITHOUT_AUCTION:
        raise Malformed("confirmed without an auction id")
    return out


def parse_overflow(line) -> tuple | None:
    """'<session>|<from>|<to>|<count>|<cause>' -> (session, from, to, n, cause)."""
    if not isinstance(line, str):
        return None
    parts = line.split("|")
    if len(parts) != 5 or not all(p.isdigit() for p in parts[1:4]):
        return None
    session, a, b, n, cause = parts[0], int(parts[1]), int(parts[2]), int(parts[3]), parts[4]
    base, _, action = cause.partition(":")
    if base not in OVERFLOW_CAUSES or (action and action not in ACTIONS) or b < a or not session:
        return None
    return session, a, b, n, cause


def overflow_action(cause: str) -> str | None:
    """The action an overflow line names ('full:WAIT' -> 'WAIT'), None when none."""
    return cause.partition(":")[2] or None


def _list(v) -> list:
    if isinstance(v, list):
        return v
    if isinstance(v, dict):  # a Lua array with holes comes back as a dict
        return [v[k] for k in sorted(v, key=lambda x: (not isinstance(x, int), x))]
    return []


def _split_char(char: str) -> tuple[str, str]:
    name, _, realm = char.partition("-")    # a character name never holds '-'
    return name, realm


def _hash(raw: str) -> str:
    return hashlib.sha1(raw.encode("utf-8", "surrogatepass")).hexdigest()


DECISION_COLUMNS = (
    "region", "decision_id", "install", "session", "seq", "opportunity_id", "journal_version",
    "character", "at", "imported_at", "market", "item_id", "suffix", "baseline_price",
    "rec_at", "rec_kind", "rec_price", "rec_duration_h", "rec_qty", "rec_mode",
    "rec_settings_hash", "reasons", "action", "action_price", "action_qty",
    "action_duration_h", "action_mode", "settings_hash", "dispatch", "exec_status",
    "post_seq", "shown_chance", "shown_chance_h", "units_below", "units_same",
    "units_own_same", "daily_demand", "data_age_s", "search_age_s", "data_generated_at",
    "data_snapshot_at", "data_computed_at", "data_published_at", "data_loaded_at",
    "addon_version", "model_versions", "arms", "link_method", "raw",
    "evidence", "method", "opp_units_open", "opp_units", "opp_units_added", "opp_units_gone",
    "prev_opportunity_id", "opp_last_seen", "opp_units_returned", "continuity")


def _dispatch_status(ex: str | None) -> str:
    if ex == "sent":
        return "awaiting"
    if ex and ex.startswith("error:"):
        return "call_failed"
    return "not_sent"


def _decision_row(region: str, r: dict, raw: str, now: int) -> tuple:
    status = _dispatch_status(r.get("ex"))
    if r["a"] not in ("VENDOR", "DISENCHANT") and r.get("ex") is None:
        status = "not_applicable"          # WAIT / NONE / UNRESOLVED: nothing was dispatched
    link = None if status == "awaiting" else "not_sent"
    if r["a"] not in POST_ACTIONS:
        link = "not_a_post"
    return (region, r["d"], r["install"], r["session"], r["seq"], r.get("o"), r["v"], r["c"],
            r["t"], now, r.get("m"), r["i"], r.get("s") or "", r.get("b"),
            r.get("rt"), r.get("rk"), r.get("rp"), r.get("rd"), r.get("rq"), r.get("rm"),
            r.get("rh"), r.get("rc"), r["a"], r.get("ap"), r.get("aq"), r.get("ad"),
            r.get("am"), r.get("ah"), r.get("ex"), status, r.get("ps"), r.get("p"),
            r.get("ph"), r.get("ub"), r.get("ue"), r.get("uo"), r.get("dd"), r.get("ag"),
            r.get("sa"), r.get("ta"), r.get("ts"), r.get("tc"), r.get("tp"), r.get("tl"),
            r.get("av"), r.get("mv"), r.get("x"), link, raw,
            r.get("ev"), r.get("em"), r.get("oq0"), r.get("oq"), r.get("qa"), r.get("bl"),
            r.get("ob"), r.get("ols"), r.get("qr"), r.get("oc"))


def _gap(conn, region, install, session, seq_from, seq_to, cause, n, character, detail, now):
    conn.execute(
        "INSERT INTO dj_gap (region, install, session, seq_from, seq_to, cause, n, character,"
        " detail, found_at) VALUES (?,?,?,?,?,?,?,?,?,?)"
        " ON CONFLICT (region, install, session, seq_from, cause) DO UPDATE SET"
        " seq_to = MAX(seq_to, excluded.seq_to), n = MAX(COALESCE(n, 0), excluded.n)",
        (region, install, session, seq_from, seq_to, cause, n, character, detail, now))


def _ranges(numbers) -> list[tuple[int, int]]:
    out: list[list[int]] = []
    for n in sorted(set(numbers)):
        if out and n == out[-1][1] + 1:
            out[-1][1] = n
        else:
            out.append([n, n])
    return [(a, b) for a, b in out]


def _unknown_gaps(conn, region: str, install: str, session: str, now: int) -> int:
    """Seq numbers of one session that are neither stored (decision or
    execution record) nor covered by a known cause, as 'unknown' gaps;
    earlier unknown gaps now filled get resolved_at. Numbers after the last
    one seen cannot be told (06 6.1)."""
    seqs = {s for (s,) in conn.execute(
        "SELECT seq FROM dj_decision WHERE region=? AND install=? AND session=?"
        " UNION SELECT seq FROM dj_execution WHERE region=? AND install=? AND session=?",
        (region, install, session, region, install, session))}
    covered: set[int] = set()
    top = max(seqs) if seqs else 0
    for a, b in conn.execute(
            "SELECT seq_from, seq_to FROM dj_gap WHERE region=? AND install=? AND session=?"
            " AND cause <> 'unknown'", (region, install, session)):
        if a > 0:
            covered.update(range(a, b + 1))
            top = max(top, b)
    current = _ranges(n for n in range(1, top + 1) if n not in seqs and n not in covered)
    for a, b in conn.execute(
            "SELECT seq_from, seq_to FROM dj_gap WHERE region=? AND install=? AND session=?"
            " AND cause='unknown' AND resolved_at IS NULL", (region, install, session)).fetchall():
        if (a, b) not in current:
            conn.execute("UPDATE dj_gap SET resolved_at=? WHERE region=? AND install=? AND"
                         " session=? AND seq_from=? AND cause='unknown'",
                         (now, region, install, session, a))
    char = conn.execute("SELECT character FROM dj_decision WHERE region=? AND install=? AND"
                        " session=? LIMIT 1", (region, install, session)).fetchone()
    for a, b in current:
        conn.execute(
            "INSERT INTO dj_gap (region, install, session, seq_from, seq_to, cause, n,"
            " character, detail, found_at) VALUES (?,?,?,?,?,'unknown',?,?,?,?)"
            " ON CONFLICT (region, install, session, seq_from, cause) DO UPDATE SET"
            " seq_to = excluded.seq_to, n = excluded.n, resolved_at = NULL"
            " WHERE seq_to != excluded.seq_to OR resolved_at IS NOT NULL",
            (region, install, session, a, b, b - a + 1, char[0] if char else None,
             "seq numbers missing with no known cause (possibly a crash before the game"
             " saved the file, or records removed in game after an import this database"
             " no longer has)", now))
    return len(current)


def _store(conn, region: str, table: str, key: str, record_id: str, raw: str, row: tuple,
           columns: tuple, kind: str, now: int, rep: Report) -> str:
    """Stores a record under its id; the same content again changes nothing,
    other content is kept in dj_conflict (never over the first). Returns
    'new', 'duplicate' (the stored content again: canonical) or 'conflict'
    (other content: only kept as evidence, review P0-38)."""
    kept = conn.execute(f"SELECT raw FROM {table} WHERE region=? AND {key}=?",
                        (region, record_id)).fetchone()
    if kept is None:
        conn.execute(f"INSERT INTO {table} ({', '.join(columns)}) VALUES"
                     f" ({','.join('?' * len(columns))})", row)
        return "new"
    if kept[0] == raw:
        rep.duplicates += 1
        return "duplicate"
    cur = conn.execute("INSERT OR IGNORE INTO dj_conflict (region, record_id, payload_hash, kind,"
                       " raw, found_at) VALUES (?,?,?,?,?,?)",
                       (region, record_id, _hash(raw), kind, raw, now))
    rep.conflicts += cur.rowcount
    if cur.rowcount == 0:
        rep.duplicates += 1          # this other content was already kept
    return "conflict"


EXEC_COLUMNS = ("region", "record_id", "install", "session", "seq", "decision_id", "at", "result",
                "auction_id", "method", "detail", "imported_at", "raw")


def exec_status(conn, region: str, decision_id: str,
                until: int | None = None) -> tuple[str, int | None]:
    """The execution status of a decision from what was seen (review P0-17):
    not_sent / call_failed from the record itself; for a sent post,
    'awaiting' until an execution record arrives, then its result. Two
    records that disagree make it 'unknown' (never the better of the two).
    until: only the execution records made by then (PR 9 review P0-43: a
    later buyback never changes an earlier horizon's outcome)."""
    row = conn.execute("SELECT dispatch, action FROM dj_decision WHERE region=? AND"
                       " decision_id=?", (region, decision_id)).fetchone()
    if row is None:
        return "unknown", None
    status = _dispatch_status(row[0])
    if status != "awaiting":
        return status, None
    seen = conn.execute("SELECT result, auction_id, method FROM dj_execution WHERE region=? AND"
                        " decision_id=? AND (? IS NULL OR at <= ?)",
                        (region, decision_id, until, until)).fetchall()
    results = {r for r, _, _ in seen}
    if not results:
        return "awaiting", None
    if not exec_compatible(row[1], seen):
        return "unknown", None     # review P0-38: evidence of another kind of action
    if results == {"confirmed", "reversed"}:
        return "reversed", None    # PR 8: a vendor sale confirmed, then bought back
    if len(results) > 1:
        return "unknown", None
    result = results.pop()
    ids = {a for _, a, _ in seen if a is not None}
    if result == "confirmed" and not ids and all(m in CONFIRMED_WITHOUT_AUCTION
                                                 for _, _, m in seen):
        return "confirmed", None   # PR 8: a vendor sale (exact gold) or a disenchant (the cast)
    if result == "confirmed" and len(ids) != 1:
        return "unknown", None     # review P0-17b: two auction ids are no reference
    return result, (ids.pop() if result == "confirmed" else None)


def exec_compatible(action: str | None, seen) -> bool:
    """Can every execution record seen (result, auction id, method) belong to
    a decision of this action? A method of another kind of action (a
    spellcast for a post, a buyback for a disenchant), a reversal of anything
    but a vendor sale, or an auction id for a vendor sale or disenchant: no."""
    family = ACTION_FAMILY.get(action or "")
    for result, auction, method in seen:
        if family is None:
            return False
        for other, methods in EXEC_METHODS_OF.items():
            if other != family and method in methods:
                return False
        if result == "reversed" and family != "vendor":
            return False
        if auction is not None and family != "post":
            return False
    return True


def decision_conflicts(conn, region: str) -> dict[str, str]:
    """decision id -> why its evidence is contradicted, with the rules of the
    PR 8 coverage (opportunity_coverage, review P0-38b), for every decision
    and not only closures (PR 9 review P0-46): 'conflicting_closure' (a
    second record also ended its opportunity), 'conflicting_decision' (an
    unresolved conflicting copy of the record), 'conflicting_execution' (an
    unresolved conflicting copy of one of its execution records),
    'incompatible_execution' (execution evidence of another kind of action).
    A decision missing here has none of them."""
    out: dict[str, str] = {}
    try:
        rows = conn.execute(
            "SELECT d.decision_id,"
            " EXISTS (SELECT 1 FROM dj_opportunity o WHERE o.region = d.region AND"
            "  o.state = 'conflict' AND (o.close_decision_id = d.decision_id OR"
            "  o.opportunity_id = d.opportunity_id)),"
            " EXISTS (SELECT 1 FROM dj_conflict c WHERE c.region = d.region AND"
            "  c.record_id = d.decision_id AND c.kind = 'decision' AND c.resolved_at IS NULL),"
            " EXISTS (SELECT 1 FROM dj_conflict c JOIN dj_execution e ON e.region = c.region"
            "  AND e.record_id = c.record_id WHERE c.region = d.region AND c.kind ="
            "  'execution' AND c.resolved_at IS NULL AND e.decision_id = d.decision_id),"
            " COALESCE(d.exec_compatible, 1)"
            " FROM dj_decision d WHERE d.region=?", (region,)).fetchall()
    except sqlite3.OperationalError:     # a database before version 24
        return out
    for did, closure, dec, ex, compat in rows:
        if closure:
            out[did] = "conflicting_closure"
        elif dec:
            out[did] = "conflicting_decision"
        elif ex:
            out[did] = "conflicting_execution"
        elif not compat:
            out[did] = "incompatible_execution"
    return out


def link_posts(conn, region: str) -> dict:
    """Links each sent decision to its post (my_posts). 'explicit': the post
    log entry named the decision (my_posts.decision_id, written by the addon
    before the post was sent). For decisions without one, recovery only:
    'recovered' when exactly one post fits (character, realm, post number,
    item, suffix, units, unit price, time window), that post names no
    decision, and no other decision fits it; 'ambiguous' when several fit or
    another decision competes for it; 'none' when none fits yet. Every link
    is worked out again at each import from all the evidence, so a later
    candidate turns a recovered link into 'ambiguous'."""
    counts = {"explicit": 0, "recovered": 0, "ambiguous": 0, "none": 0}
    rows = conn.execute(
        "SELECT decision_id, character, at, item_id, suffix, action_qty, action_price, post_seq"
        " FROM dj_decision WHERE region=? AND dispatch = 'sent' AND action IN ('POST', 'OVERRIDE')",
        (region,)).fetchall()
    named: dict = {}
    for decision, char, at, item, suffix, qty, price, post_seq in conn.execute(
            "SELECT decision_id, character, posted_at, item_id, suffix, quantity, unit_price, seq"
            " FROM my_posts WHERE region=? AND decision_id IS NOT NULL", (region,)):
        named.setdefault(decision, []).append((char, at))
    explicit = {}
    for decision, *_rest in rows:
        if decision in named:
            explicit[decision] = conn.execute(
                "SELECT character, posted_at, ident FROM my_posts WHERE region=? AND"
                " decision_id=?", (region, decision)).fetchall()
    candidates: dict = {}
    for decision, char, at, item, suffix, qty, price, post_seq in rows:
        if decision in explicit or post_seq is None or qty is None or price is None:
            continue
        name, realm = _split_char(char)
        candidates[decision] = [tuple(f) for f in conn.execute(
            "SELECT character, posted_at, ident FROM my_posts WHERE region=? AND character=?"
            " AND (realm=? OR realm IS NULL) AND seq=? AND item_id=? AND suffix=?"
            " AND quantity=? AND unit_price=? AND posted_at BETWEEN ? AND ?"
            " AND decision_id IS NULL",
            (region, name, realm, post_seq, item, suffix, qty, price, at - LINK_BEFORE_S,
             at + LINK_AFTER_S))]
    claims: dict = {}
    for posts in candidates.values():
        for p in posts:
            claims[p] = claims.get(p, 0) + 1
    for decision, *_rest in rows:
        post = None
        if decision in explicit:
            found = explicit[decision]
            method = "explicit" if len(found) == 1 else "ambiguous"
            post = found[0] if len(found) == 1 else None
        else:
            posts = candidates.get(decision, [])
            if len(posts) == 1 and claims[posts[0]] == 1:
                method, post = "recovered", posts[0]
            else:
                method = "ambiguous" if posts else "none"
        counts[method] += 1
        conn.execute("UPDATE dj_decision SET link_method=?, post_character=?, post_posted_at=?,"
                     " post_ident=? WHERE region=? AND decision_id=?",
                     (method, *(post or (None, None, None)), region, decision))
    return counts


def _durable(conn, on: bool) -> None:
    """synchronous = FULL for the journal's commit (WAL with NORMAL may lose
    the last commits at a power cut; an ack must never name those)."""
    from .dbfiles import schema_of
    schema = schema_of(conn, "dj_decision")
    conn.execute(f"PRAGMA {schema}.synchronous={'FULL' if on else 'NORMAL'}")


def import_journal(conn: sqlite3.Connection, db: dict, region: str,
                   now: float | None = None) -> Report:
    """Imports the journal of one saved file (PriceBrokerForeverDB). Safe to
    run any number of times on any copy of the file, in any order."""
    now = int(now or time.time())
    rep = Report()
    dj = db.get("dj") if isinstance(db, dict) else None
    if not isinstance(dj, dict):
        return rep
    install = str(dj.get("install") or "")
    records = _list(dj.get("ring"))
    lines = _list(dj.get("overflow"))
    rep.records = len(records)
    decisions, executions, bad = [], [], []
    for raw in records:
        try:
            if isinstance(raw, str) and raw.startswith("E"):
                executions.append((parse_exec(raw), raw))
            else:
                decisions.append((parse(raw), raw))
        except Malformed as exc:
            bad.append((raw, str(exc)))
    touched: set[tuple[str, str]] = set()
    if conn.in_transaction:
        conn.commit()
    _durable(conn, True)
    try:
        with addon_tx(conn):
            if install:
                activated = dj.get("activatedAt")
                conn.execute(
                    "INSERT INTO dj_install (region, install, activated_at, first_imported_at,"
                    " last_imported_at) VALUES (?,?,?,?,?) ON CONFLICT (region, install) DO"
                    " UPDATE SET last_imported_at = excluded.last_imported_at, activated_at ="
                    " MIN(COALESCE(activated_at, excluded.activated_at),"
                    " COALESCE(excluded.activated_at, activated_at))",
                    (region, install, int(activated) if isinstance(activated, (int, float))
                     else None, now, now))
            for r, raw in decisions:
                touched.add((r["install"], r["session"]))
                stored = _store(conn, region, "dj_decision", "decision_id", r["d"], raw,
                                _decision_row(region, r, raw, now), DECISION_COLUMNS, "decision",
                                now, rep)
                if stored == "new":
                    rep.new += 1
                    rep.newer_version += 1 if r["newer"] else 0
                # review P0-38: only the canonical content of an id makes or ends an
                # opportunity; other content stays evidence in dj_conflict
                if r.get("o") and stored != "conflict":
                    _opportunity(conn, region, r, raw, now, rep)
            opened = dj.get("open")
            if isinstance(opened, dict):
                rep.open_opportunities = _open_opportunities(conn, region, install, opened,
                                                             now, rep)
            for e, raw in executions:
                touched.add((e["install"], e["session"]))
                row = (region, e["e"], e["install"], e["session"], e["seq"], e["d"], e["t"],
                       e["r"], e.get("id"), e.get("mt"), e.get("dt"), now, raw)
                if _store(conn, region, "dj_execution", "record_id", e["e"], raw, row,
                          EXEC_COLUMNS, "execution", now, rep) == "new":
                    rep.executions += 1
            for raw, why in bad:
                rep.malformed += 1
                text = raw if isinstance(raw, str) else repr(raw)
                parts = text.split("|")
                m = ID_RE.match(parts[1]) if len(parts) > 1 else None
                if m:
                    ins, ses, seq = m.group(1), m.group(2), int(m.group(3))
                    touched.add((ins, ses))
                else:
                    ins, ses, seq = install or "?", "?" + _hash(text)[:12], 0
                _gap(conn, region, ins, ses, seq, seq, "malformed", 1, None,
                     json.dumps({"why": why, "raw": text[:2000]}), now)
            for line in lines:
                found = parse_overflow(line)
                if not found:
                    rep.malformed += 1
                    text = repr(line)[:2000]
                    _gap(conn, region, install or "?", "?" + _hash(text)[:12], 0, 0,
                         "malformed", 1, None, json.dumps({"why": "overflow line", "raw": text}),
                         now)
                    continue
                session, a, b, n, cause = found
                rep.overflow_lines += 1
                _gap(conn, region, install or "?", session, a, b, cause, n, None,
                     "records the journal could not write in game (" + cause + ")", now)
                if session != "*":
                    touched.add((install or "?", session))
            for ins, ses in sorted(touched):
                rep.unknown_gaps += _unknown_gaps(conn, region, ins, ses, now)
            for (decision,) in conn.execute(
                    "SELECT decision_id FROM dj_decision WHERE region=? AND dispatch='sent'",
                    (region,)).fetchall():
                status, auction = exec_status(conn, region, decision)
                action = conn.execute("SELECT action FROM dj_decision WHERE region=? AND"
                                      " decision_id=?", (region, decision)).fetchone()[0]
                seen = conn.execute("SELECT result, auction_id, method FROM dj_execution WHERE"
                                    " region=? AND decision_id=?", (region, decision)).fetchall()
                compatible = (1 if exec_compatible(action, seen) else 0) if seen else None
                conn.execute("UPDATE dj_decision SET exec_status=?, exec_auction_id=?,"
                             " exec_compatible=? WHERE region=? AND decision_id=?",
                             (status, auction, compatible, region, decision))
            links = link_posts(conn, region)
            rep.explicit_links = links["explicit"]
            rep.recovered_links = links["recovered"]
            rep.ambiguous_links = links["ambiguous"]
    finally:
        _durable(conn, False)
    if install:
        try:   # a diagnosis: never makes the stored journal look not imported (review P2-1)
            rep.ack_loads = store_ack_loads(conn, region, install, _list(dj.get("ackLoads")))
        except sqlite3.Error as exc:
            rep.warnings.append(f"the game's journal ack-load lines were not kept this time"
                                f" ({exc}); they are read again at the next import")
    if rep.conflicts:
        rep.warnings.append(f"{rep.conflicts} journal record(s) differ from the one stored under"
                            " the same id (all kept; those ids stay in game until resolved)")
    if rep.malformed:
        rep.warnings.append(f"{rep.malformed} decision journal line(s) could not be read")
    full = [p for p in (parse_overflow(x) for x in lines) if p and p[4].partition(":")[0] == "full"]
    if full:
        rep.warnings.append(f"the decision journal was full in game: {sum(p[3] for p in full)}"
                            " record(s) not written (import more often)")
    if rep.unknown_gaps:
        rep.warnings.append(f"{rep.unknown_gaps} range(s) of journal records missing with no"
                            " known cause")
    return rep


# -- 10G.4-B (I-1): when the game loaded the journal acknowledgement ----------------
ACK_LOAD_FIELDS = ("session", "at", "generated_at", "acked", "released", "ring_before",
                   "ring_after", "version", "build", "state")
# what a load found (Journal.Start): app data, an acknowledgement for the install, matches
ACK_LOAD_STATES = ("no_data", "no_ack", "ack_invalid", "no_match", "applied")
ACK_LOADS_KEPT = 200          # per install, newest kept (the game keeps 50)


def parse_ack_load(line) -> dict | None:
    """One line of dj.ackLoads, written by Journal.Start at each load:
    "L|session|at|generatedAt|acked|released|ringBefore|ringAfter|version|build|state".
    generated_at = the app data (Data.lua) the load read (0: none loaded);
    state (ACK_LOAD_STATES) tells apart loading app data, loading a valid
    acknowledgement that matched nothing, and applying one that matched
    records. None when the line has another form."""
    if not isinstance(line, str):
        return None
    parts = line.split("|")
    if len(parts) != 11 or parts[0] != "L" or parts[10] not in ACK_LOAD_STATES:
        return None
    try:
        nums = [int(p) for p in parts[2:8]]
    except ValueError:
        return None
    return dict(zip(ACK_LOAD_FIELDS, [parts[1], *nums, parts[8], parts[9], parts[10]]))


def ack_load_key(region: str, install: str) -> str:
    return f"dj_ack_loads:{region}:{install}"


def store_ack_loads(conn: sqlite3.Connection, region: str, install: str, lines: list) -> int:
    """Keep the game's ack-load lines of one install in meta (history.db),
    merged with those already kept, newest ACK_LOADS_KEPT. They are a
    diagnosis of stage 7 (the game loaded the receipt), never a journal
    record: nothing is acknowledged or removed because of them. Returns how
    many were new."""
    from .history import write_tx
    got = [p for p in (parse_ack_load(x) for x in lines) if p]
    if not got:
        return 0
    key = ack_load_key(region, install)
    row = conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    try:
        kept = json.loads(row[0]) if row else []
    except ValueError:
        kept = []
    seen = {(k.get("session"), k.get("at")) for k in kept if isinstance(k, dict)}
    new = [g for g in got if (g["session"], g["at"]) not in seen]
    if not new:
        return 0
    merged = sorted([k for k in kept if isinstance(k, dict)] + new,
                    key=lambda k: (k.get("at") or 0))[-ACK_LOADS_KEPT:]
    with write_tx(conn):
        conn.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (key, json.dumps(merged)))
    return len(new)


def ack_loads(conn: sqlite3.Connection, region: str = "") -> dict[str, list[dict]]:
    """install -> the game's ack-load lines kept (oldest first); without a
    region, "region:install"."""
    out: dict[str, list[dict]] = {}
    prefix = "dj_ack_loads:" + (f"{region}:" if region else "")
    for key, value in conn.execute("SELECT key, value FROM meta WHERE key LIKE ?",
                                   (prefix + "%",)):
        try:
            rest = key[len("dj_ack_loads:"):]
            out[rest.split(":", 1)[1] if region else rest] = json.loads(value)
        except (ValueError, IndexError):
            continue
    return out


CLOSE_KINDS = {"POST": "sent", "OVERRIDE": "sent", "VENDOR": "vendor", "DISENCHANT": "de",
               "WAIT": "wait", "NONE": "none", "UNRESOLVED": "unresolved"}


def _opportunity(conn, region: str, r: dict, raw: str, now: int, rep: Report) -> None:
    """The opportunity of a canonical record: made if new; ended when the
    record ends it. Imports in any order give the same state: the earliest
    ending record (then the smaller decision id) ends it; a second record
    that also ends it is a contradiction (review P0-38), kept in dj_conflict
    (kind 'closure', record_id = the opportunity) and the opportunity's
    state becomes 'conflict'."""
    m = OPP_RE.match(r["o"])
    conn.execute(
        "INSERT OR IGNORE INTO dj_opportunity (region, opportunity_id, parent_id, install,"
        " character, market, item_id, suffix, opened_at, revisions, prev_id, state)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?,'open')",
        (region, r["o"], r.get("op"), m.group(1) if m else r["install"], r["c"], r.get("m"),
         r["i"], r.get("s") or "", r.get("oat") or r["t"], r.get("orv") or 0, r.get("ob")))
    conn.execute("UPDATE dj_opportunity SET revisions = MAX(revisions, ?), prev_id ="
                 " COALESCE(prev_id, ?) WHERE region=? AND opportunity_id=?",
                 (r.get("orv") or 0, r.get("ob"), region, r["o"]))
    # what ends it: an attempt sent (post, vendor sale, disenchant: its
    # execution is the decision's exec_status, never assumed) or an inferred
    # / unresolved end. A post not sent (cancelled, failed call) leaves it open.
    if not (r.get("ex") == "sent" or r["a"] in ("WAIT", "NONE", "UNRESOLVED")):
        return
    kept = conn.execute("SELECT close_decision_id, closed_at, state FROM dj_opportunity WHERE"
                        " region=? AND opportunity_id=?", (region, r["o"])).fetchone()
    other, other_at, state = kept if kept else (None, None, None)
    if other is not None and other != r["d"]:
        first = conn.execute("SELECT raw FROM dj_decision WHERE region=? AND decision_id=?",
                             (region, other)).fetchone()
        for text in (raw, first[0] if first else None):
            if text is not None:
                cur = conn.execute(
                    "INSERT OR IGNORE INTO dj_conflict (region, record_id, payload_hash, kind,"
                    " raw, found_at) VALUES (?,?,?,'closure',?,?)",
                    (region, r["o"], _hash(text), text, now))
                rep.conflicts += cur.rowcount
        conn.execute("UPDATE dj_opportunity SET state = 'conflict' WHERE region=? AND"
                     " opportunity_id=?", (region, r["o"]))
        if (r["t"], r["d"]) >= (other_at, other):
            return                        # the earlier end stays the one shown
        state = "conflict"
    conn.execute(
        "UPDATE dj_opportunity SET closed_at = ?, close_kind = ?, state = ?,"
        " close_decision_id = ?, close_evidence = ?, units_open = ?, units = ?, units_added = ?,"
        " units_gone = ?, units_returned = ?, last_seen = MAX(COALESCE(last_seen, 0),"
        " COALESCE(?, 0)) WHERE region=? AND opportunity_id=?",
        (r["t"], CLOSE_KINDS[r["a"]], "conflict" if state == "conflict" else "closed", r["d"],
         r.get("ev"), r.get("oq0"), r.get("oq"), r.get("qa"), r.get("bl"), r.get("qr"),
         r.get("ols"), region, r["o"]))


def parse_open(key, text) -> dict:
    """One open opportunity of the saved file (dj.open[key]): its key
    (character|market|item|suffix) and fields (Journal.OPEN_FIELDS); PR 6
    entries have the first five. Malformed when it does not read."""
    if not isinstance(key, str) or not isinstance(text, str):
        raise Malformed("open opportunity not a string")
    kparts = key.split("|")
    if len(kparts) != 4 or not kparts[2].isdigit() or "-" not in kparts[0]:
        raise Malformed(f"open opportunity key {key[:60]!r}")
    parts = text.split("|")
    if len(parts) < 5 or len(parts) > len(OPEN_FIELDS):
        raise Malformed(f"open opportunity with {len(parts)} fields")
    out: dict = {}
    for name, value in zip(OPEN_FIELDS, parts):
        value = unescape(value)
        if name in OPEN_TEXT:
            out[name] = value or None
        elif name in OPEN_FLOATS:
            out[name] = _float(name, value)
        else:
            out[name] = _int(name, value)
    if len(parts) <= 5:
        out["ic"] = 1          # PR 6: never known to be observed continuously
    if not out["id"] or not OPP_RE.match(out["id"]) or out.get("at") is None:
        raise Malformed(f"open opportunity id {str(out.get('id'))[:60]!r}")
    if out.get("rk") is not None and out["rk"] not in REC_KINDS:
        raise Malformed(f"recommendation kind {out['rk'][:20]!r}")
    out["character"], out["market"] = kparts[0], kparts[1]
    out["item_id"], out["suffix"] = int(kparts[2]), kparts[3]
    return out


def _open_opportunities(conn, region: str, install: str, entries: dict, now: int,
                        rep: Report) -> int:
    """The opportunities still open in game (a snapshot of this file): stored
    as 'open' with their last look and units. Only a later look (last_seen)
    replaces the figures; two snapshots with the same last look and other
    figures cannot be ordered (review P0-38): the figures become unknown and
    snapshot_conflict = 1. An opportunity already ended by its record is
    never reopened."""
    n = 0
    for key, text in sorted(entries.items(), key=lambda kv: str(kv[0])):
        try:
            o = parse_open(key, text)
        except Malformed as exc:
            rep.malformed += 1
            raw = f"{key}={text}"
            _gap(conn, region, install or "?", "?" + _hash(raw)[:12], 0, 0, "malformed", 1, None,
                 json.dumps({"why": "open opportunity: " + str(exc), "raw": raw[:2000]}), now)
            continue
        m = OPP_RE.match(o["id"])
        conn.execute(
            "INSERT OR IGNORE INTO dj_opportunity (region, opportunity_id, parent_id, install,"
            " character, market, item_id, suffix, opened_at, revisions, prev_id, state)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,'open')",
            (region, o["id"], o.get("parent"), m.group(1) if m else install, o["character"],
             o["market"], o["item_id"], o["suffix"], o["at"], o.get("rev") or 0, o.get("ob")))
        seen = o.get("seen") or o["at"]
        figures = (o.get("rk"), o.get("q0"), o.get("q"), o.get("qa"), o.get("bl"), o.get("qr"))
        kept = conn.execute(
            "SELECT last_seen, rec_kind, units_open, units, units_added, units_gone,"
            " units_returned, snapshot_conflict, state, snapshot_at FROM dj_opportunity"
            " WHERE region=? AND opportunity_id=?", (region, o["id"])).fetchone()
        n += 1
        if kept is None or kept[8] != "open":
            continue
        if kept[9] is not None and kept[0] is not None and seen < kept[0]:
            continue                          # an older snapshot: changes nothing
        if kept[9] is not None and kept[0] == seen:
            if kept[7] or tuple(kept[1:7]) != figures:
                conn.execute(
                    "UPDATE dj_opportunity SET snapshot_conflict = 1, rec_kind = NULL,"
                    " units_open = NULL, units = NULL, units_added = NULL, units_gone = NULL,"
                    " units_returned = NULL WHERE region=? AND opportunity_id=?",
                    (region, o["id"]))
            continue
        conn.execute(
            "UPDATE dj_opportunity SET revisions = MAX(revisions, ?), last_seen = ?,"
            " rec_kind = ?, units_open = ?, units = ?, units_added = ?, units_gone = ?,"
            " units_returned = ?, snapshot_conflict = NULL, snapshot_at = ? WHERE region=? AND"
            " opportunity_id=?", (o.get("rev") or 0, seen, *figures, now, region, o["id"]))
    return n


# -- acknowledgement -------------------------------------------------------------------
def ack_ranges(conn: sqlite3.Connection, region: str, now: float | None = None) -> dict:
    """{install: {session: "1-57,59"}}: the records this database holds
    (committed rows only: decisions and execution records), for the sessions
    imported in ACK_DAYS. An id with an unresolved conflict (review P0-19) is
    left out, so the addon keeps it. The addon removes a record only when its
    exact id is listed here, so an older, repeated or foreign ack (another
    install, a restored database) only lists fewer and never makes it drop one
    the app has not stored. It acknowledges an id, not a content: the
    database holds the first content stored for it, every other one in
    dj_conflict."""
    now = int(now or time.time())
    out: dict[str, dict[str, list]] = {}
    try:
        rows = conn.execute(
            "SELECT install, session, seq FROM ("
            " SELECT install, session, seq, decision_id AS id FROM dj_decision WHERE region=:r"
            " UNION ALL SELECT install, session, seq, record_id AS id FROM dj_execution"
            " WHERE region=:r) WHERE (install, session) IN ("
            " SELECT install, session FROM dj_decision WHERE region=:r AND imported_at >= :s"
            " UNION SELECT install, session FROM dj_execution WHERE region=:r AND"
            " imported_at >= :s)"
            " AND id NOT IN (SELECT record_id FROM dj_conflict WHERE region=:r AND"
            " resolved_at IS NULL) ORDER BY install, session, seq",
            {"r": region, "s": now - ACK_DAYS * 86400}).fetchall()
    except sqlite3.OperationalError:   # no journal table (an old database)
        return {}
    for install, session, seq in rows:
        out.setdefault(install, {}).setdefault(session, []).append(seq)
    return {i: {s: ",".join(f"{a}" if a == b else f"{a}-{b}" for a, b in _ranges(seqs))
                for s, seqs in sessions.items()} for i, sessions in out.items()}


# -- provenance ------------------------------------------------------------------------
def provenance(conn: sqlite3.Connection, region: str) -> dict:
    """What the price file says of itself (prov): the app version writing it.
    The statistics' run is per market (market_provenance)."""
    from . import __version__
    return {"appVersion": __version__}


def market_provenance(conn: sqlite3.Connection, region: str, scope: str,
                      computed_at: int) -> dict:
    """Review P1-22: the statistics run that published this market's figures
    (the run whose newest computed_at of the market is the one exported),
    with its publish time and settings hash (kpi_market_runs and
    kpi_snapshot_runs, PR 5). Empty when the app does not know it (figures
    published before PR 6): never the newest run of another market or
    region in its place."""
    try:
        row = conn.execute(
            "SELECT m.run_id, m.computed_at, m.published_at, r.settings_hash"
            " FROM kpi_market_runs m JOIN kpi_snapshot_runs r ON r.run_id = m.run_id"
            " WHERE m.region=? AND m.scope=? AND m.computed_at=?"
            " ORDER BY m.published_at DESC LIMIT 1",
            (region, scope, int(computed_at))).fetchone()
    except sqlite3.OperationalError:   # tables of an old database
        return {}
    if not row:
        return {}
    out = {"runId": str(row[0]), "computedAt": int(row[1]), "publishedAt": int(row[2])}
    if row[3]:
        out["settingsHash"] = str(row[3])
    return out


# -- report ----------------------------------------------------------------------------
def coverage(conn: sqlite3.Connection, region: str, since: int, until: int) -> dict:
    """Operational acceptance (docs/audit/15). The denominator does not depend
    on any decision record: the eligible posts are those in [since, until)
    whose post log entry says the journal was recording (my_posts.journal = 1,
    written by Price Broker 2.8.0+ whatever happened to the record). Posts with
    the journal switched off (journal = 0) and posts of an older addon after
    the first activation are counted apart. Zero unexplained gaps is not proof
    that nothing was lost (06 6.1)."""
    try:
        q = conn.execute
        posts = q("SELECT p.character, p.posted_at, p.item_id, p.quantity, p.unit_price,"
                  " p.seq, p.decision_id, d.link_method FROM my_posts p LEFT JOIN dj_decision d"
                  " ON d.region = p.region AND d.decision_id = p.decision_id"
                  " WHERE p.region=? AND p.journal = 1 AND p.posted_at >= ? AND p.posted_at < ?"
                  " ORDER BY p.posted_at", (region, since, until)).fetchall()
        first = q("SELECT MIN(activated_at) FROM dj_install WHERE region=?",
                  (region,)).fetchone()[0]
    except sqlite3.OperationalError:
        return {}
    linked = 0
    missing: list[dict] = []
    unnamed: list[dict] = []
    for char, at, item, qty, price, seq, decision, method in posts:
        if decision and method == "explicit":
            linked += 1
        else:
            row = {"character": char, "posted_at": at, "item_id": item, "quantity": qty,
                   "unit_price": price, "seq": seq, "decision_id": decision}
            (missing if decision else unnamed).append(row)
    off = q("SELECT COUNT(*) FROM my_posts WHERE region=? AND journal = 0 AND posted_at >= ?"
            " AND posted_at < ?", (region, since, until)).fetchone()[0]
    older = q("SELECT COUNT(*) FROM my_posts WHERE region=? AND journal IS NULL AND"
              " posted_at >= ? AND posted_at >= ? AND posted_at < ?",
              (region, first, since, until)).fetchone()[0] if first else 0
    links = dict(q("SELECT COALESCE(link_method, 'pending'), COUNT(*) FROM dj_decision WHERE"
                   " region=? AND at >= ? AND at < ? GROUP BY 1", (region, since, until)))
    status = dict(q("SELECT exec_status, COUNT(*) FROM dj_decision WHERE region=? AND at >= ?"
                    " AND at < ? GROUP BY 1", (region, since, until)))
    gaps = q("SELECT cause, COUNT(*), COALESCE(SUM(n), 0) FROM dj_gap WHERE region=? AND"
             " found_at >= ? AND found_at < ? AND resolved_at IS NULL GROUP BY cause",
             (region, since, until)).fetchall()
    by = {c: {"ranges": k, "records": n} for c, k, n in gaps}
    overflow_by_action: dict[str, int] = {}
    overflow_records = 0
    for c, _k, n in gaps:
        base, _, action = c.partition(":")
        if base in OVERFLOW_CAUSES:
            overflow_records += n
            overflow_by_action[action or "unnamed"] = overflow_by_action.get(action or "unnamed",
                                                                             0) + n
    conflicts = q("SELECT COUNT(*) FROM dj_conflict WHERE region=? AND resolved_at IS NULL",
                  (region,)).fetchone()[0]
    eligible = len(posts)
    return {
        "since": since, "until": until, "journal_first_activated_at": first,
        "eligible_posts": eligible, "linked_posts": linked,
        "linked_share": (linked / eligible) if eligible else None,
        "unmatched_posts": len(missing) + len(unnamed),
        "posts_naming_a_missing_decision": missing, "posts_naming_no_decision": unnamed,
        "posts_journal_off": off, "posts_older_addon_after_activation": older,
        "decisions_by_link": links, "ambiguous_links": links.get("ambiguous", 0),
        "decisions_by_execution": status,
        "unknown_execution": status.get("unknown", 0) + status.get("awaiting", 0),
        "overflow_records": overflow_records,
        "overflow_by_action": overflow_by_action,
        "malformed": by.get("malformed", {}).get("records", 0),
        "conflicts_unresolved": conflicts,
        "unexplained_gaps": by.get("unknown", {}).get("ranges", 0),
        "note": "zero unexplained gaps does not prove that no decision was lost: a session lost"
                " whole before the game saved it leaves no gap (docs/audit/06 6.1)",
        **opportunity_coverage(conn, region, since, until),
    }


def opportunity_coverage(conn: sqlite3.Connection, region: str, since: int, until: int) -> dict:
    """PR 8 (docs/audit/18 section 10): three cohorts, never one denominator.
    Opportunities opened in [since, until) and how they ended; records (an
    attempt, an inference or an unresolved end) made in it, per action and
    evidence class; and the attempts' execution as far as it is known. The
    same units can be in several opportunities (markets, sequential
    attempts): they are linked (parent / previous), never independent
    observations. Also the units that do not add up, opportunity numbers
    never seen (neither a record nor an open entry: lost with an overflow, or
    a file not imported yet), contradictions and interruptions."""
    q = conn.execute
    try:
        # a contradicted ending is reported as 'conflict', never as the ending
        # shown (that one is only a display convention, review P0-38b)
        states = dict(q("SELECT CASE WHEN state = 'conflict' THEN 'conflict' ELSE"
                        " COALESCE(close_kind, state) END, COUNT(*) FROM dj_opportunity WHERE"
                        " region=? AND opened_at >= ? AND opened_at < ? GROUP BY 1",
                        (region, since, until)).fetchall())
        actions: dict = {}
        for action, evidence, n in q(
                "SELECT action, COALESCE(evidence, 'explicit'), COUNT(*) FROM dj_decision WHERE"
                " region=? AND at >= ? AND at < ? GROUP BY 1, 2", (region, since, until)):
            actions.setdefault(action, {})[evidence] = n
        unbalanced = q(
            "SELECT COUNT(*) FROM dj_decision WHERE region=? AND at >= ? AND at < ? AND"
            " opp_units IS NOT NULL AND opp_units_open IS NOT NULL AND opp_units_open +"
            " COALESCE(opp_units_added, 0) + COALESCE(opp_units_returned, 0) -"
            " COALESCE(opp_units_gone, 0) <> opp_units", (region, since, until)).fetchone()[0]
        attempts: dict = {}
        clean: dict = {}
        excluded = {"conflicting_closure": 0, "conflicting_decision": 0,
                    "conflicting_execution": 0, "incompatible_execution": 0}
        for action, status, closure, dec, ex, compat, n in q(
                "SELECT d.action, COALESCE(d.exec_status, 'awaiting'),"
                " o.state = 'conflict',"
                " EXISTS (SELECT 1 FROM dj_conflict c WHERE c.region = d.region AND"
                "  c.record_id = d.decision_id AND c.kind = 'decision' AND c.resolved_at IS NULL),"
                " EXISTS (SELECT 1 FROM dj_conflict c JOIN dj_execution e ON e.region = c.region"
                "  AND e.record_id = c.record_id WHERE c.region = d.region AND c.kind ="
                "  'execution' AND c.resolved_at IS NULL AND e.decision_id = d.decision_id),"
                " COALESCE(d.exec_compatible, 1), COUNT(*)"
                " FROM dj_opportunity o JOIN dj_decision d ON d.region = o.region AND"
                " d.decision_id = o.close_decision_id WHERE o.region=? AND o.opened_at >= ? AND"
                " o.opened_at < ? AND o.close_evidence = 'explicit' GROUP BY 1, 2, 3, 4, 5, 6",
                (region, since, until)):
            if closure:
                excluded["conflicting_closure"] += n
            elif dec:
                excluded["conflicting_decision"] += n
            elif ex:
                excluded["conflicting_execution"] += n
            elif not compat:
                excluded["incompatible_execution"] += n
            else:
                attempts[status] = attempts.get(status, 0) + n
                by = clean.setdefault(action, {})
                by[status] = by.get(status, 0) + n
        in_conflict = q(
            "SELECT COUNT(*) FROM dj_opportunity WHERE region=? AND opened_at >= ? AND"
            " opened_at < ? AND state = 'conflict'", (region, since, until)).fetchone()[0]
        snapshot_conflicts = q(
            "SELECT COUNT(*) FROM dj_opportunity WHERE region=? AND opened_at >= ? AND"
            " opened_at < ? AND snapshot_conflict = 1", (region, since, until)).fetchone()[0]
        incompatible = q(
            "SELECT COUNT(*) FROM dj_decision WHERE region=? AND at >= ? AND at < ? AND"
            " exec_compatible = 0", (region, since, until)).fetchone()[0]
        interrupted = q(
            "SELECT COUNT(*) FROM dj_decision WHERE region=? AND at >= ? AND at < ? AND"
            " continuity = 'interrupted'", (region, since, until)).fetchone()[0]
        over_held = q(
            "SELECT COUNT(*) FROM dj_decision WHERE region=? AND at >= ? AND at < ? AND"
            " opp_units IS NOT NULL AND action_qty IS NOT NULL AND action_qty > opp_units",
            (region, since, until)).fetchone()[0]
        ids = [i for (i,) in q("SELECT opportunity_id FROM dj_opportunity WHERE region=?",
                               (region,))]
    except sqlite3.OperationalError:     # a database before version 24
        return {}
    seen: dict = {}
    for i in ids:
        m = OPP_RE.match(i)
        if m:
            seen.setdefault((m.group(1), m.group(2)), set()).add(int(m.group(3)))
    not_seen = sum(max(nums) - len(nums) for nums in seen.values())
    return {
        "opportunities": states,
        "opportunities_open": states.get("open", 0),
        "decisions_by_action": actions,
        "units_not_adding_up": unbalanced,
        "attempt_closures_by_execution": attempts,
        "clean_attempt_closures_by_action": clean,
        "attempt_closures_excluded": excluded,
        "conflict_note": "clean counts leave out every opportunity whose ending is contradicted"
                         " (a second record also ended it), whose closing decision or one of its"
                         " execution records has an unresolved conflicting copy, or whose"
                         " execution evidence does not fit the action; all of that evidence is"
                         " kept and counted apart. The ending shown for a contradicted"
                         " opportunity (the earliest) is a display convention, not a reliable"
                         " economic conclusion",
        "operationally_unvalidated_actions": ["VENDOR", "DISENCHANT"],
        "operational_note": "VENDOR and DISENCHANT evidence is operationally unvalidated until"
                            " in-game cases J-12..J-16 pass; confirmed DISENCHANT is off in the"
                            " addon until J-15",
        "opportunities_in_conflict": in_conflict,
        "snapshot_conflicts": snapshot_conflicts,
        "execution_evidence_incompatible": incompatible,
        "records_after_interruption": interrupted,
        "action_units_above_held": over_held,
        "opportunity_numbers_not_seen": not_seen,
        "opportunity_note": "an opportunity number never seen was opened in game but neither its"
                            " record nor its open entry reached the app (overflow, a file not"
                            " imported yet, or lost before the game saved it)",
        "cohort_note": "opportunities (opened in the window), records (made in it) and attempts"
                       " (their execution) are different cohorts: an opportunity ended by an"
                       " attempt is not a disposition until its execution is confirmed; the same"
                       " units can appear in several markets and in sequential attempts (linked,"
                       " not independent); folded overflow lines lose the action of their"
                       " records",
    }
