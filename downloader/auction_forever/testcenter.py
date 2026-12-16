"""10G.2-B: the app side of the guided Test Center (docs/audit/27 §8, §17.2-
17.6; report docs/audit/30).

* ``prepare`` / ``plan_for_game``: the test session the Product Owner prepares
  in the Validation Center, sent to the game in Data.lua (``tests``) with the
  results of the app's planning checks ("at planning", 27 §17.4).
* ``import_saved_file``: the Test Center's evidence of one saved file
  (``PriceBrokerForeverDB.tc``): ``tev`` records with their exact identity
  install/session/seq, and the run records. Idempotent; the same identity
  with other contents is a conflict, kept apart and never acknowledged.
* ``receipt``: what the next Data.lua tells the game the app has stored
  (``receipt``, 27 §17.6): exact seq ranges per session and the latest
  revision of each run, for ONE install, with the hash and time of the
  import. The addon removes a record only when its exact identity is listed.
* ``summary``: the Validation Center's view (runs, gaps, overflow,
  conflicts). Execution only: the technical result, the player's
  observation, the review and the acceptance are separate dimensions of
  10G.2-C. Nothing here passes a test or records a review.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import time
from pathlib import Path

from . import testcatalog

IMPORT_VERSION = "10g2b-1"
MAX_ATTEMPTS = 3
RECEIPT_DAYS = 30          # sessions imported in this window are acknowledged
RUN_FIELDS = ("id", "test", "tver", "csha", "state", "step", "rev", "started", "updated",
              "char", "market", "dataAt", "trace", "reloads", "overflow", "lost", "deadline",
              "pending", "adhoc", "why", "title", "cps")
RUN_NUMBERS = {"tver", "step", "rev", "started", "updated", "dataAt", "reloads", "overflow",
               "lost", "deadline", "pending", "adhoc"}
RUN_STATES = ("running", "paused", "waiting_event", "waiting_maturity", "interrupted", "done",
              "expired", "abandoned")
TERMINAL = ("done", "expired", "abandoned")
# Record kinds TestCenter.lua writes; any other is rejected, never guessed.
KINDS = ("run_start", "prereq", "said", "step", "step_done", "checkpoint", "capture_on",
         "capture_off", "ev", "call", "buy", "mark", "screenshot", "observation", "observing",
         "pause", "resume", "save_requested", "reload_seen", "session", "interrupted",
         "expired", "abandoned", "stop", "overflow", "trace_on", "restored", "restore_conflict")
_RECORD = re.compile(r"^([^|]+)\|([^|]+)\|(\d+)\|([^|]*)\|([^|]+)\|(\d+)\|([^|]*)\|(.*)$", re.S)
_PCT = re.compile(r"%([0-9A-Fa-f]{2})")

PLAN_SQL = ("INSERT INTO tc_plan (prepared_at, catalog_version, catalog_sha, test_ids, planning)"
            " VALUES (?, ?, ?, ?, ?)")


def _dec(text: str) -> str:
    return _PCT.sub(lambda m: chr(int(m.group(1), 16)), text)


def decode_values(payload: str) -> list[str]:
    """The values of a payload ("," separated, percent-encoded)."""
    return [_dec(v) for v in payload.split(",")] if payload != "" else []


def parse_record(text) -> tuple[dict | None, str | None]:
    """A tev record as a dict, or (None, why)."""
    if not isinstance(text, str):
        return None, "not a text"
    m = _RECORD.match(text)
    if not m:
        return None, "not install|session|seq|run|kind|at|t|payload"
    install, session, seq, run, kind, at, t, payload = m.groups()
    if kind not in KINDS:
        return None, f"unknown kind {kind!r}"
    if int(seq) < 1:
        return None, "seq must start at 1"
    if t:
        try:
            float(t)
        except ValueError:
            return None, "bad client time"
    return {"install": install, "session": session, "seq": int(seq), "run_id": run,
            "kind": kind, "at": int(at), "t": t, "payload": payload,
            "values": decode_values(payload),
            "raw_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()}, None


def parse_run(text) -> tuple[dict | None, str | None]:
    """A run record (TestCenter.lua RunText) as a dict, or (None, why)."""
    if not isinstance(text, str):
        return None, "not a text"
    parts = text.split("|")
    if len(parts) != len(RUN_FIELDS):
        return None, f"{len(parts)} fields, not {len(RUN_FIELDS)}"
    run: dict = {}
    for k, v in zip(RUN_FIELDS, parts):
        v = _dec(v)
        if k in RUN_NUMBERS:
            try:
                run[k] = int(float(v)) if v != "" else 0
            except ValueError:
                return None, f"{k} is not a number"
        elif k == "cps":
            run[k] = [c for c in v.split(";") if c]
        else:
            run[k] = v
    if not run["id"] or not run["test"]:
        return None, "no run id or test"
    if run["state"] not in RUN_STATES:
        return None, f"unknown state {run['state']!r}"
    run["install"] = run["id"].split(":", 1)[0]
    run["raw_sha256"] = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return run, None


def _list(v) -> list:
    if isinstance(v, list):
        return v
    if isinstance(v, dict):   # a Lua array read as a dict of numbers
        return [v[k] for k in sorted(k for k in v if isinstance(k, int))]
    return []


# ---- import -----------------------------------------------------------------------------

def due(conn: sqlite3.Connection, path: str, mtime_ns: str) -> bool:
    """Should this file's Test Center evidence be (re)imported?"""
    try:
        row = conn.execute("SELECT mtime_ns, import_version, status, attempts FROM tc_file_state"
                           " WHERE path=?", (path,)).fetchone()
    except sqlite3.OperationalError:   # an older database
        return False
    if row is None:
        return True
    mtime, version, status, attempts = row
    if mtime != mtime_ns or version != IMPORT_VERSION:
        return True
    return status == "error" and attempts < MAX_ATTEMPTS


def _state(conn, path, **cols) -> None:
    names = ", ".join(cols)
    marks = ", ".join("?" for _ in cols)
    updates = ", ".join(f"{k}=excluded.{k}" for k in cols)
    conn.execute(f"INSERT INTO tc_file_state (path, {names}) VALUES (?, {marks})"
                 f" ON CONFLICT(path) DO UPDATE SET {updates}", (path, *cols.values()))


def import_file(conn: sqlite3.Connection, raw: dict, file_sha: str, now: int) -> dict:
    """Stores the tc part of one saved file (inside the caller's transaction)."""
    tc = raw.get("tc") if isinstance(raw, dict) else None
    out = {"records": 0, "new": 0, "duplicates": 0, "conflicts": 0, "rejected": 0,
           "runs": 0, "run_revisions_new": 0, "run_conflicts": 0, "installs": set()}
    if not isinstance(tc, dict):
        return out
    for pos, text in enumerate(_list(tc.get("tev")), 1):
        out["records"] += 1
        rec, why = parse_record(text)
        if rec is None:
            out["rejected"] += 1
            conn.execute("INSERT OR IGNORE INTO tc_rejected (file_sha256, part, position, raw,"
                         " reason, found_at) VALUES (?, 'tev', ?, ?, ?, ?)",
                         (file_sha, pos, str(text)[:2000], why, now))
            continue
        out["installs"].add(rec["install"])
        have = conn.execute("SELECT raw_sha256 FROM tc_event WHERE install=? AND session=? AND"
                            " seq=?", (rec["install"], rec["session"], rec["seq"])).fetchone()
        if have is None:
            conn.execute(
                "INSERT INTO tc_event (install, session, seq, run_id, kind, at, t, payload,"
                " values_json, raw_sha256, file_sha256, imported_at) VALUES"
                " (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (rec["install"], rec["session"], rec["seq"], rec["run_id"], rec["kind"],
                 rec["at"], rec["t"], rec["payload"], json.dumps(rec["values"]),
                 rec["raw_sha256"], file_sha, now))
            out["new"] += 1
        elif have[0] == rec["raw_sha256"]:
            out["duplicates"] += 1
        else:
            out["conflicts"] += 1
            conn.execute("INSERT OR IGNORE INTO tc_conflict (part, key, stored_sha256,"
                         " other_sha256, other_raw, file_sha256, found_at) VALUES"
                         " ('tev', ?, ?, ?, ?, ?, ?)",
                         (f"{rec['install']}|{rec['session']}|{rec['seq']}", have[0],
                          rec["raw_sha256"], text, file_sha, now))
    for pos, text in enumerate(_list(tc.get("runs")), 1):
        run, why = parse_run(text)
        if run is None:
            out["rejected"] += 1
            conn.execute("INSERT OR IGNORE INTO tc_rejected (file_sha256, part, position, raw,"
                         " reason, found_at) VALUES (?, 'runs', ?, ?, ?, ?)",
                         (file_sha, pos, str(text)[:2000], why, now))
            continue
        out["runs"] += 1
        out["installs"].add(run["install"])
        have = conn.execute("SELECT raw_sha256 FROM tc_run_rev WHERE run_id=? AND rev=?",
                            (run["id"], run["rev"])).fetchone()
        if have is None:
            conn.execute("INSERT INTO tc_run_rev (run_id, rev, raw, raw_sha256, file_sha256,"
                         " imported_at) VALUES (?, ?, ?, ?, ?, ?)",
                         (run["id"], run["rev"], text, run["raw_sha256"], file_sha, now))
            out["run_revisions_new"] += 1
        elif have[0] != run["raw_sha256"]:
            out["run_conflicts"] += 1
            conn.execute("INSERT OR IGNORE INTO tc_conflict (part, key, stored_sha256,"
                         " other_sha256, other_raw, file_sha256, found_at) VALUES"
                         " ('run', ?, ?, ?, ?, ?, ?)",
                         (f"{run['id']}|{run['rev']}", have[0], run["raw_sha256"], text,
                          file_sha, now))
            continue
        cur = conn.execute("SELECT rev FROM tc_run WHERE run_id=?", (run["id"],)).fetchone()
        if cur is None or run["rev"] > cur[0]:
            conn.execute(
                "INSERT INTO tc_run (run_id, install, test_id, test_version, catalog_sha, state,"
                " step, rev, started_at, updated_at, character, market, data_generated_at,"
                " trace, reloads, overflow, lost, deadline, adhoc, why, title, checkpoints,"
                " file_sha256, imported_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,"
                " ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(run_id) DO UPDATE SET"
                " state=excluded.state, step=excluded.step, rev=excluded.rev,"
                " updated_at=excluded.updated_at, trace=excluded.trace,"
                " reloads=excluded.reloads, overflow=excluded.overflow, lost=excluded.lost,"
                " why=excluded.why, checkpoints=excluded.checkpoints,"
                " file_sha256=excluded.file_sha256, imported_at=excluded.imported_at",
                (run["id"], run["install"], run["test"], run["tver"], run["csha"], run["state"],
                 run["step"], run["rev"], run["started"], run["updated"], run["char"],
                 run["market"], run["dataAt"], run["trace"], run["reloads"], run["overflow"],
                 run["lost"], run["deadline"], run["adhoc"], run["why"], run["title"],
                 json.dumps(run["cps"]), file_sha, now))
    return out


def import_saved_file(conn: sqlite3.Connection, path: Path, mtime_ns: str, data: bytes,
                      raw: dict | None, read_error: str | None = None,
                      now: int | None = None) -> dict:
    """The Test Center evidence of one saved file, with its own processing
    state (as evidence.import_saved_file): rows and state in one savepoint;
    a failure is recorded and retried, the other imports are not touched."""
    now = int(time.time() if now is None else now)
    key = str(path)
    sha = hashlib.sha256(data).hexdigest()
    prev = conn.execute("SELECT mtime_ns, import_version, attempts FROM tc_file_state WHERE"
                        " path=?", (key,)).fetchone()
    attempts = prev[2] if prev and prev[0] == mtime_ns and prev[1] == IMPORT_VERSION else 0
    if not conn.in_transaction:
        conn.execute("BEGIN")
    conn.execute("SAVEPOINT tc_file")
    try:
        if raw is None:
            raise ValueError(f"the file could not be read: {read_error or 'unknown error'}")
        found = import_file(conn, raw, sha, now)
        installs = sorted(found.pop("installs"))
        _state(conn, key, mtime_ns=mtime_ns, file_sha256=sha, import_version=IMPORT_VERSION,
               status="ok", attempts=attempts, error=None, last_attempt_at=now,
               last_ok_at=now, last_ok_sha256=sha, installs=json.dumps(installs))
        conn.execute("RELEASE SAVEPOINT tc_file")
    except Exception as exc:  # recorded, retried; never stops the other imports
        conn.execute("ROLLBACK TO SAVEPOINT tc_file")
        conn.execute("RELEASE SAVEPOINT tc_file")
        attempts += 1
        status = "gave_up" if attempts >= MAX_ATTEMPTS else "error"
        _state(conn, key, mtime_ns=mtime_ns, file_sha256=sha, import_version=IMPORT_VERSION,
               status=status, attempts=attempts, error=str(exc)[:500], last_attempt_at=now)
        return {"status": status, "attempts": attempts, "error": str(exc)}
    return {"status": "ok", **found}


# ---- receipt (27 §17.6) -------------------------------------------------------------------

def _ranges(seqs: list[int]) -> str:
    out, start, prev = [], None, None
    for s in sorted(set(seqs)):
        if start is None:
            start = prev = s
        elif s == prev + 1:
            prev = s
        else:
            out.append(f"{start}" if start == prev else f"{start}-{prev}")
            start = prev = s
    if start is not None:
        out.append(f"{start}" if start == prev else f"{start}-{prev}")
    return ",".join(out)


def receipt(conn: sqlite3.Connection, now: int | None = None) -> dict:
    """The receipt for Data.lua, or {} when there is nothing to acknowledge.
    One install: the one of the newest successful import (a second WoW
    account's records simply wait, they are never acknowledged wrongly).
    Records with an unresolved conflict are left out, so the game keeps them."""
    now = int(time.time() if now is None else now)
    try:
        row = conn.execute("SELECT installs, last_ok_at, last_ok_sha256 FROM tc_file_state"
                           " WHERE last_ok_at IS NOT NULL ORDER BY last_ok_at DESC, path"
                           " LIMIT 1").fetchone()
    except sqlite3.OperationalError:
        return {}
    if not row:
        return {}
    installs = json.loads(row[0] or "[]")
    if len(installs) != 1:
        # none, or several installs in one saved file (not expected): no
        # receipt rather than a guess
        return {}
    install = installs[0]
    conflicted = {k for (k,) in conn.execute("SELECT key FROM tc_conflict WHERE part='tev'")}
    sessions: dict[str, list[int]] = {}
    for session, seq in conn.execute(
            "SELECT session, seq FROM tc_event WHERE install=? AND session IN (SELECT session"
            " FROM tc_event WHERE install=? AND imported_at >= ?) ORDER BY session, seq",
            (install, install, now - RECEIPT_DAYS * 86400)):
        if f"{install}|{session}|{seq}" not in conflicted:
            sessions.setdefault(session, []).append(seq)
    run_conflicts = {k.split("|")[0] for (k,) in
                     conn.execute("SELECT key FROM tc_conflict WHERE part='run'")}
    runs = {r: rev for r, rev in conn.execute("SELECT run_id, rev FROM tc_run WHERE install=?",
                                                (install,)) if r not in run_conflicts}
    if not sessions and not runs:
        return {}
    return {"install": install, "importedAt": int(row[1]), "savedSha": row[2],
            "tev": {s: _ranges(v) for s, v in sessions.items()}, "runs": runs}


def receipt_lua(r: dict) -> list[str]:
    """The receipt's lines in Data.lua."""
    if not r:
        return []

    def s(v) -> str:
        return json.dumps(str(v), ensure_ascii=False)
    lines = [f"  receipt = {{ install = {s(r['install'])}, importedAt = {int(r['importedAt'])},"
             f" savedSha = {s(r['savedSha'])},"]
    lines.append("    tev = { " + ", ".join(f"[{s(k)}] = {s(v)}" for k, v in
                                           sorted(r["tev"].items())) + " },")
    lines.append("    runs = { " + ", ".join(f"[{s(k)}] = {int(v)}" for k, v in
                                            sorted(r["runs"].items())) + " },")
    lines.append("  },")
    return lines


# ---- session preparation ---------------------------------------------------------------

def planning_checks(conn: sqlite3.Connection, test: dict, region: str) -> dict:
    """The app's planning prerequisites of a test: id -> ok / fail / unknown,
    from the last import (any character's bags)."""
    out = {}
    for p in test["prereqs"]:
        if p["origin"] != "app":
            continue
        result = "unknown"
        if p["check"] == "item_in_last_import":
            item, need = int(p["args"][0]), int(p["args"][1])
            try:
                have = conn.execute("SELECT COALESCE(MAX(n), 0) FROM (SELECT SUM(count) AS n FROM"
                                    " my_inventory WHERE region=? AND item_id=? AND"
                                    " location='bags' GROUP BY character)",
                                    (region, item)).fetchone()[0]
                result = "ok" if have >= need else "fail"
            except sqlite3.OperationalError:
                result = "unknown"
        out[p["id"]] = result
    return out


def prepare(conn: sqlite3.Connection, region: str, test_ids: list[str],
            now: int | None = None, catalog: dict | None = None) -> tuple[tuple, list[str]]:
    """The row of a prepared session (PLAN_SQL arguments) and its problems.
    Refuses unknown tests, tests with nothing to do in the game and tests
    that conflict with each other (27 §17.4: never in one session)."""
    now = int(time.time() if now is None else now)
    cat = catalog or testcatalog.load()
    by = {t["id"]: t for t in cat["tests"]}
    problems = []
    ids = []
    for tid in test_ids:
        if tid not in by:
            problems.append(f"{tid}: not in the catalog")
        elif not testcatalog.in_game(by[tid]):
            problems.append(f"{tid}: nothing to do in the game ({by[tid]['type']})")
        elif tid not in ids:
            ids.append(tid)
    for a, b in testcatalog.conflicts_between(cat, ids):
        problems.append(f"{a} and {b} must not run in the same session")
    planning = {tid: planning_checks(conn, by[tid], region) for tid in ids}
    return ((now, cat["catalogVersion"], cat["sha256"], json.dumps(ids), json.dumps(planning)),
            problems)


def current_plan(conn: sqlite3.Connection) -> dict | None:
    try:
        row = conn.execute("SELECT prepared_at, catalog_version, catalog_sha, test_ids, planning"
                           " FROM tc_plan ORDER BY prepared_at DESC LIMIT 1").fetchone()
    except sqlite3.OperationalError:
        return None
    if not row:
        return None
    return {"prepared_at": row[0], "catalog_version": row[1], "catalog_sha": row[2],
            "test_ids": json.loads(row[3]), "planning": json.loads(row[4])}


def plan_for_game(conn: sqlite3.Connection) -> dict:
    """Data.lua ``tests``: the latest prepared session, packed; {} when none.
    A session prepared with another catalog version than the app's own is
    not sent (the ids could mean other tests)."""
    plan = current_plan(conn)
    if not plan or not plan["test_ids"]:
        return {}
    cat = testcatalog.load()
    if plan["catalog_sha"] != cat["sha256"]:
        return {}
    by = {t["id"]: t for t in cat["tests"]}
    packed = [testcatalog.pack(by[t], plan["planning"].get(t, {}), plan["prepared_at"])
              for t in plan["test_ids"] if t in by]
    return {"catalogVersion": cat["catalogVersion"], "catalogSha": cat["sha256"],
            "preparedAt": int(plan["prepared_at"]), "plan": packed}


def plan_lua(t: dict) -> list[str]:
    if not t:
        return []

    def s(v) -> str:
        return json.dumps(str(v), ensure_ascii=False)
    lines = [f"  tests = {{ catalogVersion = {s(t['catalogVersion'])},"
             f" catalogSha = {s(t['catalogSha'])}, preparedAt = {int(t['preparedAt'])},",
             "    plan = {"]
    lines += [f"      {s(p)}," for p in t["plan"]]
    lines += ["    },", "  },"]
    return lines


# ---- read-only views -----------------------------------------------------------------------

def gaps(conn: sqlite3.Connection) -> list[dict]:
    """Missing seq numbers inside each (install, session) stored so far.
    Seq 1 is the first record of a session, so a missing start is a gap too."""
    out = []
    for install, session, lo, hi, n in conn.execute(
            "SELECT install, session, MIN(seq), MAX(seq), COUNT(*) FROM tc_event"
            " GROUP BY install, session"):
        missing = hi - n
        if missing > 0 or lo != 1:
            out.append({"install": install, "session": session, "first": lo, "last": hi,
                        "stored": n, "missing": hi - n})
    return out


def runs(conn: sqlite3.Connection, limit: int = 100) -> list[dict]:
    cur = conn.execute(
        "SELECT r.run_id, r.test_id, r.test_version, r.state, r.step, r.rev, r.started_at,"
        " r.updated_at, r.character, r.reloads, r.overflow, r.lost, r.adhoc, r.why, r.title,"
        " r.checkpoints, (SELECT COUNT(*) FROM tc_event e WHERE e.run_id = r.run_id),"
        " (SELECT COUNT(*) FROM tc_conflict c WHERE c.part='run' AND c.key LIKE r.run_id || '|%')"
        " FROM tc_run r ORDER BY r.started_at DESC LIMIT ?", (limit,))
    out = []
    for row in cur:
        (rid, test, ver, state, step, rev, started, updated, char, reloads, overflow, lost,
         adhoc, why, title, cps, events, conflicts) = row
        complete_problems = []
        if overflow:
            complete_problems.append(f"{overflow} detail record(s) not captured (buffer full)")
        if lost:
            complete_problems.append(f"{lost} control record(s) lost (buffer full)")
        if conflicts:
            complete_problems.append(f"{conflicts} conflicting revision(s)")
        if state not in TERMINAL:
            complete_problems.append("not finished")
        out.append({"run_id": rid, "test_id": test, "test_version": ver, "state": state,
                    "step": step, "rev": rev, "started_at": started, "updated_at": updated,
                    "character": char, "reloads": reloads, "events": events,
                    "checkpoints": len(json.loads(cps or "[]")), "adhoc": bool(adhoc),
                    "why": why, "title": title, "evidence_problems": complete_problems})
    return out


def summary(conn: sqlite3.Connection) -> dict:
    """The Validation Center's Test Center section (execution and evidence
    only; verdicts are 10G.2-C)."""
    try:
        conn.execute("SELECT 1 FROM tc_event LIMIT 1")
    except sqlite3.OperationalError:
        return {"available": False}
    files = [dict(zip(("path", "status", "attempts", "error", "last_ok_at", "installs"), r))
             for r in conn.execute("SELECT path, status, attempts, error, last_ok_at, installs"
                                   " FROM tc_file_state ORDER BY path")]
    counts = dict(conn.execute("SELECT kind, COUNT(*) FROM tc_event GROUP BY kind").fetchall())
    conflicts = conn.execute("SELECT COUNT(*) FROM tc_conflict").fetchone()[0]
    rejected = conn.execute("SELECT COUNT(*) FROM tc_rejected").fetchone()[0]
    try:
        cat = testcatalog.load()
        catalog = {"version": cat["catalogVersion"], "sha256": cat["sha256"],
                   "tests": [{"id": t["id"], "title": t["title"], "type": t["type"],
                              "in_game": testcatalog.in_game(t), "effortMin": t["effortMin"],
                              "goldAtRisk": t["goldAtRisk"], "conflicts": t["conflicts"],
                              "needsOtherPlayer": t["needsOtherPlayer"]}
                             for t in cat["tests"]]}
    except testcatalog.CatalogError as exc:
        catalog = {"error": str(exc)}
    return {"available": True, "catalog": catalog, "plan": current_plan(conn),
            "files": files, "records": sum(counts.values()), "by_kind": counts,
            "runs": runs(conn), "gaps": gaps(conn), "conflicts": conflicts,
            "rejected": rejected, "receipt": receipt(conn),
            "note": "Execution and evidence only. Completing the steps never passes a test:"
                    " technical checks, the player's observation, the independent review and"
                    " the Product Owner's acceptance are recorded apart (10G.2-C)."}
