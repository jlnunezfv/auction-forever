"""The decision journal, app side (Phase 0 PR 6, Decision Journal MVP).

Price Broker Forever 2.8.0+ writes one record per post made from its tab
(Journal.lua): the baseline candidate, the recommendation shown, what you
did, what the game answered, and which data and settings the
recommendation came from. This module

* reads the records of the saved file (PriceBrokerForeverDB.dj) and stores
  each one whole in dj_decision (raw) with its fields as columns; a record
  already stored is skipped (the import is idempotent); a second, different
  record under an id already stored is kept as a 'conflict' gap, never
  over the first;
* stores the opportunities (dj_opportunity);
* records what the journal could not write (overflow lines of the addon:
  journal full, a record that could not be built), records that do not
  read ('malformed') and seq numbers missing with no known cause
  ('unknown', possibly a crash before the game saved the file) in dj_gap;
  an unknown gap filled by a later import gets resolved_at, never deleted;
* links each posted decision to its post in my_posts (the persistent post
  identity of version 22: character, realm, post seq, item, units, price,
  time) only when exactly one post fits; otherwise the decision says
  'ambiguous' or 'none' and is tried again at the next import;
* tells the addon which decisions are stored (ack_ranges, written into the
  next price file as journalAck): read from the database's committed rows
  only, after the import's commit with synchronous = FULL, so an ack never
  names a decision that a power cut could take back.

Nothing here changes a price, a recommendation or any other table. The
outcome of a decision (dj_outcome) is PR 9's work; WAIT / VENDOR /
DISENCHANT / NONE decisions are PR 8's.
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

VERSION = 1  # record layout this app reads in full (Journal.VERSION)
# The record layout of version 1, in order (Journal.FIELDS in Journal.lua).
FIELDS = ("v", "d", "o", "op", "oat", "orv", "c", "t", "m", "i", "s", "b", "rk", "rp", "rd",
          "a", "ap", "aq", "ad", "ps", "ex", "p", "ph", "rc", "av", "ah", "x", "ta", "ts",
          "tc", "tp", "tl", "mv", "ub", "ue", "uo", "dd", "ag", "sa")
INTS = {"v", "oat", "orv", "t", "i", "b", "rp", "rd", "ap", "aq", "ad", "ps", "ph", "ta",
        "ts", "tc", "tp", "tl", "ub", "ue", "uo", "ag", "sa"}
FLOATS = {"p", "dd"}
REQUIRED = ("v", "d", "c", "t", "i", "a")
ACTIONS = ("POST", "OVERRIDE")                        # PR 6; PR 8 adds the others
REC_KINDS = ("POST", "WAIT", "VENDOR", "DE", "NONE")
CODES = ("BASE_UNDERCUT", "APP_PRICE", "WALL", "WALL_CAPPED_P75", "FLOOR_WAIT", "RESERVE_WAIT",
         "CRAFT_FLOOR_WAIT", "CRAFT_FLOOR_RAISE", "GEAR_POST", "GEAR_VENDOR", "GEAR_DE",
         "GEAR_WAIT", "NO_DATA", "STALE_DATA", "SEARCH_INCOMPLETE", "USER_PRICE", "USER_MODE",
         "FLOOR_RAISE", "FLIP_RESALE", "APP_QUEUE_PRICE", "NEVER_BELOW")
OVERFLOW_CAUSES = ("full", "serialize", "capture", "folded")
ID_RE = re.compile(r"^([^:|]+):([^:|]+):(\d+)$")
OPP_RE = re.compile(r"^([^:|]+):([^:|]+):o(\d+)$")
ESCAPE_RE = re.compile(r"%([0-9A-Fa-f]{2})")
# A post is logged when the game takes it: at the click, or after the
# confirmation dialog. The post must fall within this window of the decision.
LINK_BEFORE_S = 5
LINK_AFTER_S = 1800
ACK_DAYS = 180       # sessions imported in this many days are acknowledged to the addon


class Malformed(ValueError):
    pass


@dataclass
class Report:
    records: int = 0
    new: int = 0
    duplicates: int = 0
    conflicts: int = 0
    malformed: int = 0
    newer_version: int = 0
    overflow_lines: int = 0
    unknown_gaps: int = 0
    linked: int = 0
    warnings: list = field(default_factory=list)

    def as_dict(self) -> dict:
        return dict(self.__dict__)


def unescape(text: str) -> str:
    return ESCAPE_RE.sub(lambda m: chr(int(m.group(1), 16)), text)


def _int(name: str, text: str):
    if text == "":
        return None
    if re.fullmatch(r"-?\d+", text):
        return int(text)
    value = _float(name, text)          # Lua may write a whole number as 5.0000
    if value != int(value):
        raise Malformed(f"field {name} is not a whole number: {text[:40]!r}")
    return int(value)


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


def parse(record) -> dict:
    """The fields of one record string (Malformed when it does not read).
    Empty fields are None: unknown, never 0. A record of a newer layout
    (v > VERSION, more fields) is read for the fields this app knows."""
    if not isinstance(record, str):
        raise Malformed(f"not a string: {type(record).__name__}")
    parts = record.split("|")
    if not parts or not parts[0].isdigit():
        raise Malformed("no journal version")
    version = int(parts[0])
    if version < 1 or (version == VERSION and len(parts) != len(FIELDS)) or \
            (version > VERSION and len(parts) < len(FIELDS)):
        raise Malformed(f"version {version} with {len(parts)} fields")
    out: dict = {}
    for name, text in zip(FIELDS, parts):
        text = unescape(text)
        if name in INTS:
            out[name] = _int(name, text)
        elif name in FLOATS:
            out[name] = _float(name, text)
        else:
            out[name] = text if text != "" else None
    for name in REQUIRED:
        if out.get(name) is None:
            raise Malformed(f"field {name} is empty")
    m = ID_RE.match(out["d"])
    if not m:
        raise Malformed(f"decision id {out['d'][:60]!r}")
    out["install"], out["session"], out["seq"] = m.group(1), m.group(2), int(m.group(3))
    if out["seq"] < 1:
        raise Malformed("seq below 1")
    if out.get("o") is not None and not OPP_RE.match(out["o"]):
        raise Malformed(f"opportunity id {out['o'][:60]!r}")
    if out["a"] not in ACTIONS:
        raise Malformed(f"action {out['a'][:20]!r}")
    if out.get("rk") is not None and out["rk"] not in REC_KINDS:
        raise Malformed(f"recommendation kind {out['rk'][:20]!r}")
    if out.get("p") is not None and not 0.0 <= out["p"] <= 1.0:
        raise Malformed("shown chance outside 0..1")
    if "-" not in out["c"]:
        raise Malformed("character without realm")
    codes = [c for c in (out.get("rc") or "").split(",") if c]
    unknown = [c for c in codes if c not in CODES]
    if unknown:
        raise Malformed(f"unknown reason code {unknown[0][:30]!r}")
    out["newer"] = version > VERSION
    return out


def parse_overflow(line) -> tuple | None:
    """'<session>|<from>|<to>|<count>|<cause>' -> (session, from, to, n, cause)."""
    if not isinstance(line, str):
        return None
    parts = line.split("|")
    if len(parts) != 5 or not all(p.isdigit() for p in parts[1:4]):
        return None
    session, a, b, n, cause = parts[0], int(parts[1]), int(parts[2]), int(parts[3]), parts[4]
    if cause not in OVERFLOW_CAUSES or b < a or not session:
        return None
    return session, a, b, n, cause


def _list(v) -> list:
    if isinstance(v, list):
        return v
    if isinstance(v, dict):  # a Lua array with holes comes back as a dict
        return [v[k] for k in sorted(v, key=lambda x: (not isinstance(x, int), x))]
    return []


def _split_char(char: str) -> tuple[str, str]:
    name, _, realm = char.partition("-")    # a character name never holds '-'
    return name, realm


DECISION_COLUMNS = (
    "region", "decision_id", "install", "session", "seq", "opportunity_id", "journal_version",
    "character", "at", "imported_at", "market", "item_id", "suffix", "baseline_price",
    "rec_kind", "rec_price", "rec_duration_h", "action", "action_price", "action_qty",
    "action_duration_h", "exec_result", "post_seq", "shown_chance", "shown_chance_h",
    "reasons", "units_below", "units_same", "units_own_same", "daily_demand", "data_age_s",
    "search_age_s", "data_generated_at", "data_snapshot_at", "data_computed_at",
    "data_published_at", "data_loaded_at", "addon_version", "settings_hash", "model_versions",
    "arms", "post_link", "raw")


def _decision_row(region: str, r: dict, raw: str, now: int) -> tuple:
    link = None if r.get("ex") == "posted" else "not_posted"
    return (region, r["d"], r["install"], r["session"], r["seq"], r.get("o"), r["v"], r["c"],
            r["t"], now, r.get("m"), r["i"], r.get("s") or "", r.get("b"), r.get("rk"),
            r.get("rp"), r.get("rd"), r["a"], r.get("ap"), r.get("aq"), r.get("ad"),
            r.get("ex"), r.get("ps"), r.get("p"), r.get("ph"), r.get("rc"), r.get("ub"),
            r.get("ue"), r.get("uo"), r.get("dd"), r.get("ag"), r.get("sa"), r.get("ta"),
            r.get("ts"), r.get("tc"), r.get("tp"), r.get("tl"), r.get("av"), r.get("ah"),
            r.get("mv"), r.get("x"), link, raw)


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
    """Seq numbers of one session that are neither stored nor covered by a
    known cause, as 'unknown' gaps; earlier unknown gaps now filled get
    resolved_at. Numbers after the last one seen cannot be told (06 6.1)."""
    seqs = {s for (s,) in conn.execute(
        "SELECT seq FROM dj_decision WHERE region=? AND install=? AND session=?",
        (region, install, session))}
    covered: set[int] = set()
    top = max(seqs) if seqs else 0
    for a, b in conn.execute(
            "SELECT seq_from, seq_to FROM dj_gap WHERE region=? AND install=? AND session=?"
            " AND cause NOT IN ('unknown', 'conflict')", (region, install, session)):
        if a > 0:
            covered.update(range(a, b + 1))
            top = max(top, b)
    missing = [n for n in range(1, top + 1) if n not in seqs and n not in covered]
    current = _ranges(missing)
    for a, b in conn.execute(
            "SELECT seq_from, seq_to FROM dj_gap WHERE region=? AND install=? AND session=?"
            " AND cause='unknown' AND resolved_at IS NULL", (region, install, session)).fetchall():
        if (a, b) not in current:
            conn.execute("UPDATE dj_gap SET resolved_at=? WHERE region=? AND install=? AND"
                         " session=? AND seq_from=? AND cause='unknown'",
                         (now, region, install, session, a))
    char = conn.execute("SELECT character FROM dj_decision WHERE region=? AND install=? AND"
                        " session=? LIMIT 1", (region, install, session)).fetchone()
    added = 0
    for a, b in current:
        cur = conn.execute(
            "INSERT INTO dj_gap (region, install, session, seq_from, seq_to, cause, n,"
            " character, detail, found_at) VALUES (?,?,?,?,?,'unknown',?,?,?,?)"
            " ON CONFLICT (region, install, session, seq_from, cause) DO UPDATE SET"
            " seq_to = excluded.seq_to, n = excluded.n, resolved_at = NULL"
            " WHERE seq_to != excluded.seq_to OR resolved_at IS NOT NULL",
            (region, install, session, a, b, b - a + 1, char[0] if char else None,
             "seq numbers missing with no known cause (possibly a crash before the game"
             " saved the file, or records removed in game after an import this database"
             " no longer has)", now))
        added += cur.rowcount
    return len(current)


def link_posts(conn, region: str) -> int:
    """Links posted decisions to their post in my_posts when exactly one post
    fits (character, realm, post seq, item, suffix, units, unit price, time
    within the window) and that post has no decision yet. Others are marked
    'ambiguous' (several fit, or the post is taken) or 'none' (none yet: the
    post may come with a later import), and are tried again next time."""
    linked = 0
    rows = conn.execute(
        "SELECT decision_id, character, at, item_id, suffix, action_qty, action_price, post_seq"
        " FROM dj_decision WHERE region=? AND exec_result='posted'"
        " AND (post_link IS NULL OR post_link IN ('none', 'ambiguous'))", (region,)).fetchall()
    for decision, char, at, item, suffix, qty, price, post_seq in rows:
        name, realm = _split_char(char)
        found = [] if post_seq is None or qty is None or price is None else conn.execute(
            "SELECT character, posted_at, ident, auction_id, id_match, decision_id FROM my_posts"
            " WHERE region=? AND character=? AND (realm=? OR realm IS NULL) AND seq=?"
            " AND item_id=? AND suffix=? AND quantity=? AND unit_price=?"
            " AND posted_at BETWEEN ? AND ?",
            (region, name, realm, post_seq, item, suffix, qty, price, at - LINK_BEFORE_S,
             at + LINK_AFTER_S)).fetchall()
        free = [f for f in found if f[5] in (None, decision)]
        if len(found) == 1 and len(free) == 1:
            pchar, posted_at, ident, auction_id, id_match, _ = free[0]
            conn.execute("UPDATE my_posts SET decision_id=? WHERE region=? AND character=? AND"
                         " posted_at=? AND item_id=? AND quantity=? AND unit_price=? AND ident=?",
                         (decision, region, pchar, posted_at, item, qty, price, ident))
            conn.execute("UPDATE dj_decision SET post_link='unique', post_character=?,"
                         " post_posted_at=?, post_ident=?, auction_id=?, auction_id_method=?"
                         " WHERE region=? AND decision_id=?",
                         (pchar, posted_at, ident, auction_id, id_match, region, decision))
            linked += 1
        else:
            conn.execute("UPDATE dj_decision SET post_link=? WHERE region=? AND decision_id=?",
                         ("ambiguous" if found else "none", region, decision))
    # an auction id the post got later (a later file) reaches its decision
    conn.execute(
        "UPDATE dj_decision SET auction_id = (SELECT p.auction_id FROM my_posts p WHERE"
        " p.region = dj_decision.region AND p.decision_id = dj_decision.decision_id),"
        " auction_id_method = (SELECT p.id_match FROM my_posts p WHERE p.region ="
        " dj_decision.region AND p.decision_id = dj_decision.decision_id)"
        " WHERE region=? AND post_link='unique' AND auction_id IS NULL", (region,))
    return linked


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
    parsed, bad = [], []
    for raw in records:
        try:
            parsed.append((parse(raw), raw))
        except Malformed as exc:
            bad.append((raw, str(exc)))
    touched: set[tuple[str, str]] = set()
    if conn.in_transaction:
        conn.commit()
    _durable(conn, True)
    try:
        with addon_tx(conn):
            for r, raw in parsed:
                kept = conn.execute("SELECT raw FROM dj_decision WHERE region=? AND"
                                    " decision_id=?", (region, r["d"])).fetchone()
                touched.add((r["install"], r["session"]))
                if kept is None:
                    conn.execute(
                        f"INSERT INTO dj_decision ({', '.join(DECISION_COLUMNS)}) VALUES"
                        f" ({','.join('?' * len(DECISION_COLUMNS))})",
                        _decision_row(region, r, raw, now))
                    rep.new += 1
                    rep.newer_version += 1 if r["newer"] else 0
                elif kept[0] == raw:
                    rep.duplicates += 1
                else:   # never over the first: both kept, the second as evidence
                    rep.conflicts += 1
                    _gap(conn, region, r["install"], r["session"], r["seq"], r["seq"],
                         "conflict", 1, r["c"], json.dumps({"kept": kept[0], "other": raw}),
                         now)
                if r.get("o"):
                    _opportunity(conn, region, r)
            for raw, why in bad:
                rep.malformed += 1
                text = raw if isinstance(raw, str) else repr(raw)
                m = ID_RE.match(text.split("|")[1]) if text.count("|") >= 1 else None
                if m:
                    ins, ses, seq = m.group(1), m.group(2), int(m.group(3))
                    touched.add((ins, ses))
                else:
                    ins, ses = install or "?", "?" + hashlib.sha1(
                        text.encode("utf-8", "replace")).hexdigest()[:12]
                    seq = 0
                _gap(conn, region, ins, ses, seq, seq, "malformed", 1, None,
                     json.dumps({"why": why, "raw": text[:2000]}), now)
            for line in lines:
                found = parse_overflow(line)
                if not found:
                    rep.malformed += 1
                    text = repr(line)[:2000]
                    _gap(conn, region, install or "?", "?" + hashlib.sha1(
                        text.encode()).hexdigest()[:12], 0, 0, "malformed", 1, None,
                        json.dumps({"why": "overflow line", "raw": text}), now)
                    continue
                session, a, b, n, cause = found
                rep.overflow_lines += 1
                _gap(conn, region, install or "?", session, a, b, cause, n, None,
                     "decisions the journal could not record in game (" + cause + ")", now)
                if session != "*":
                    touched.add((install or "?", session))
            for ins, ses in sorted(touched):
                rep.unknown_gaps += _unknown_gaps(conn, region, ins, ses, now)
            rep.linked = link_posts(conn, region)
    finally:
        _durable(conn, False)
    if rep.conflicts:
        rep.warnings.append(f"{rep.conflicts} decision record(s) differ from the one stored"
                            " under the same id (both kept)")
    if rep.malformed:
        rep.warnings.append(f"{rep.malformed} decision journal line(s) could not be read")
    full = [p for p in (parse_overflow(x) for x in lines) if p and p[4] == "full"]
    if full:
        rep.warnings.append(f"the decision journal was full in game: {sum(p[3] for p in full)}"
                            " decision(s) not recorded (import more often)")
    if rep.unknown_gaps:
        rep.warnings.append(f"{rep.unknown_gaps} range(s) of decisions missing with no known"
                            " cause")
    return rep


def _opportunity(conn, region: str, r: dict) -> None:
    m = OPP_RE.match(r["o"])
    conn.execute(
        "INSERT OR IGNORE INTO dj_opportunity (region, opportunity_id, parent_id, install,"
        " character, market, item_id, suffix, opened_at, revisions) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (region, r["o"], r.get("op"), m.group(1) if m else r["install"], r["c"], r.get("m"),
         r["i"], r.get("s") or "", r.get("oat") or r["t"], r.get("orv") or 0))
    conn.execute("UPDATE dj_opportunity SET revisions = MAX(revisions, ?) WHERE region=? AND"
                 " opportunity_id=?", (r.get("orv") or 0, region, r["o"]))
    if r.get("ex") == "posted":
        conn.execute("UPDATE dj_opportunity SET closed_at = ?, close_kind = 'posted' WHERE"
                     " region=? AND opportunity_id=? AND (closed_at IS NULL OR closed_at > ?)",
                     (r["t"], region, r["o"], r["t"]))


# -- acknowledgement -------------------------------------------------------------------
def ack_ranges(conn: sqlite3.Connection, region: str, now: float | None = None) -> dict:
    """{install: {session: "1-57,59"}}: the decisions this database holds
    (committed rows only), for the sessions imported in ACK_DAYS. The addon
    removes a record only when its exact id is listed here, so an older,
    repeated or foreign ack (another install, a restored database) only
    lists fewer and never makes it drop one the app has not stored."""
    now = int(now or time.time())
    out: dict[str, dict[str, list]] = {}
    try:
        rows = conn.execute(
            "SELECT install, session, seq FROM dj_decision WHERE region=? AND (install, session)"
            " IN (SELECT DISTINCT install, session FROM dj_decision WHERE region=? AND"
            " imported_at >= ?) ORDER BY install, session, seq",
            (region, region, now - ACK_DAYS * 86400)).fetchall()
    except sqlite3.OperationalError:   # no journal table (an old database)
        return {}
    for install, session, seq in rows:
        out.setdefault(install, {}).setdefault(session, []).append(seq)
    return {i: {s: ",".join(f"{a}" if a == b else f"{a}-{b}" for a, b in _ranges(seqs))
                for s, seqs in sessions.items()} for i, sessions in out.items()}


def provenance(conn: sqlite3.Connection, region: str) -> dict:
    """Where the price file's statistics come from (written as prov): the app
    version writing it, when the statistics were computed (newest
    item_kpis.computed_at of the region) and published (meta
    kpis_v2_computed_at), and the settings hash of the statistics run that
    published them (meta kpis_v2_run, PR 6). Unknown values are left out
    (nil in the addon): never the current settings in place of the run's."""
    from . import __version__
    out: dict = {"appVersion": __version__}
    try:
        row = conn.execute("SELECT MAX(computed_at) FROM item_kpis WHERE region=?",
                           (region,)).fetchone()
        if row and row[0]:
            out["computedAt"] = int(row[0])
        meta = dict(conn.execute("SELECT key, value FROM meta WHERE key IN"
                                 " ('kpis_v2_computed_at', 'kpis_v2_run')").fetchall())
    except sqlite3.Error:
        return out
    if str(meta.get("kpis_v2_computed_at") or "").isdigit():
        out["publishedAt"] = int(meta["kpis_v2_computed_at"])
    try:
        run = json.loads(meta.get("kpis_v2_run") or "{}")
    except ValueError:
        run = {}
    if isinstance(run, dict) and run.get("settings_hash"):
        out["settingsHash"] = str(run["settings_hash"])
    return out


# -- report ----------------------------------------------------------------------------
def coverage(conn: sqlite3.Connection, region: str, since: int, until: int) -> dict:
    """Operational acceptance (docs/audit/15): of the posts made in
    [since, until) since the journal began for each character (its first
    decision), how many are linked to a decision; overflow and unexplained
    gaps found in the period."""
    try:
        starts = dict(conn.execute(
            "SELECT character, MIN(at) FROM dj_decision WHERE region=? GROUP BY character",
            (region,)).fetchall())
    except sqlite3.OperationalError:
        return {}
    eligible, linked, unmatched = 0, 0, []
    for char, first in starts.items():
        name, realm = _split_char(char)
        for posted_at, item, qty, price, seq, decision in conn.execute(
                "SELECT posted_at, item_id, quantity, unit_price, seq, decision_id FROM my_posts"
                " WHERE region=? AND character=? AND (realm=? OR realm IS NULL) AND"
                " posted_at >= ? AND posted_at >= ? AND posted_at < ? ORDER BY posted_at",
                (region, name, realm, first, since, until)):
            eligible += 1
            if decision:
                linked += 1
            else:
                unmatched.append({"character": char, "posted_at": posted_at, "item_id": item,
                                  "quantity": qty, "unit_price": price, "seq": seq})
    gaps = conn.execute(
        "SELECT cause, COUNT(*), COALESCE(SUM(n), 0) FROM dj_gap WHERE region=? AND"
        " found_at >= ? AND found_at < ? AND resolved_at IS NULL GROUP BY cause",
        (region, since, until)).fetchall()
    by = {c: {"ranges": k, "decisions": n} for c, k, n in gaps}
    links = dict(conn.execute("SELECT COALESCE(post_link, 'pending'), COUNT(*) FROM dj_decision"
                              " WHERE region=? AND at >= ? AND at < ? GROUP BY 1",
                              (region, since, until)).fetchall())
    return {"since": since, "until": until, "eligible_posts": eligible, "linked_posts": linked,
            "linked_share": (linked / eligible) if eligible else None,
            "unmatched_posts": unmatched, "decisions_by_link": links, "gaps": by,
            "overflow_decisions": sum(by.get(c, {}).get("decisions", 0)
                                      for c in OVERFLOW_CAUSES),
            "unexplained_gaps": by.get("unknown", {}).get("ranges", 0)}
