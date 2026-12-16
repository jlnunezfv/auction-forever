"""10G.2-B: the app side of the guided Test Center (docs/audit/27 §8, §17.2-
17.6; report docs/audit/30).

* ``prepare`` / ``plan_for_game``: the test session the Product Owner prepares
  in the Validation Center, sent to the game in Data.lua (``tests``) with the
  results of the app's planning checks ("at planning", 27 §17.4).
* ``import_saved_file``: the Test Center's evidence of one saved file
  (``PriceBrokerForeverDB.tc``): ``tev`` records with their exact identity
  install/session/seq, the run records and the test definitions the runs
  started with. Strict (review P1-101): anything malformed is kept apart with
  its file and array position, never guessed. Idempotent; the same identity
  with other contents is a conflict, kept apart and never acknowledged.
* ``receipt``: what the next Data.lua tells the game the app has stored
  (``receipt``, 27 §17.6, review P0-97): per install, from the newest file
  that held that install, each record the app stored with exactly the same
  content, as its seq and content hash; each run revision likewise. The
  addon removes a record only when identity AND content hash match.
* ``summary``: the Validation Center's view (runs with their evidence
  coverage, gaps, overflow, conflicts, deviations). Execution only: the
  technical result, the player's observation, the review and the acceptance
  are separate dimensions of 10G.2-C. Nothing here passes a test or records
  a review, and "no problem detected" never means "complete".
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import time
from pathlib import Path

from . import testcatalog

IMPORT_VERSION = "10g2b-2"
MAX_ATTEMPTS = 3
LAYOUT = 2                 # TestCenter.lua TC.LAYOUT (run text) and receipt layout
RECEIPT_MAX_INSTALLS = 8   # receipts sent at most for this many installs (newest)
HASH_P = 4294967291        # TestCenter.lua TC.HASH_P
RUN_FIELDS = ("v", "id", "test", "tver", "tsha", "csha", "state", "step", "rev", "started",
              "updated", "char", "market", "dataAt", "trace", "reloads", "overflow", "lost",
              "cerr", "deadline", "pending", "adhoc", "why", "title", "cps", "cpdrop", "ans",
              "dev", "stepAt", "cov")
RUN_NUMBERS = {"tver", "step", "rev", "started", "updated", "dataAt", "reloads", "overflow",
               "lost", "cerr", "deadline", "pending", "adhoc", "cpdrop", "dev", "stepAt"}
# Set at a run's start and never changed (TestCenter.lua TC.IMMUTABLE).
IMMUTABLE = ("id", "test", "tver", "tsha", "csha", "started", "char", "market", "dataAt",
             "deadline", "adhoc", "title")
RUN_STATES = ("running", "paused", "waiting_event", "waiting_maturity", "interrupted", "done",
              "expired", "abandoned")
TERMINAL = ("done", "expired", "abandoned")
END_KINDS = ("stop", "expired", "abandoned")
# Record kinds TestCenter.lua writes; any other is rejected, never guessed.
KINDS = ("run_start", "prereq", "said", "prereq_check", "step", "step_done", "checkpoint",
         "capture_on", "capture_off", "ev", "call", "buy", "mark", "screenshot", "observation",
         "observing", "answers_missing", "pause", "resume", "save_requested", "reload_seen",
         "session", "load_kind", "continuation", "character_change", "interrupted", "deviation", "expired",
         "abandoned", "stop", "overflow", "trace_on", "restored", "restore_conflict",
         "capture_error", "error", "receipt", "run_unreadable")

_ID = r"[0-9A-Za-z]+"
_SESSION = r"[0-9A-Za-z-]+"
_RECORD = re.compile(rf"^({_ID})\|({_SESSION})\|([1-9]\d*)\|([^|]*)\|([a-z_]+)\|(\d+)\|"
                     r"((?:\d+(?:\.\d+)?)?)\|(.*)$", re.S)
_RUN_ID = re.compile(rf"^({_ID}):({_SESSION}):r(\d+)$")
_CHECKPOINT = re.compile(rf"^(\d+):(\d+):({_SESSION}):(\d+):([0-9A-Za-z_]+)$")
_ANSWERS = re.compile(r"^(\d+=[anu])(,\d+=[anu])*$")
_INT = re.compile(r"^-?\d+$")
_HEX8 = re.compile(r"^[0-9a-f]{8}$")
# One encoded value (TestCenter.lua Enc/Desc/Values): %XX escapes only for
# "%", ",", "|", ";" and control characters; %T at the end = cut; %Z = nil;
# %U<type> = a value of an unsupported type; %M<n> = n more values dropped.
_BODY = r"(?:[^%,|;\x00-\x1f\x7f]|%[0-9A-F]{2})*"
_TOKEN = re.compile(rf"^(?:(%Z)|%U([a-z]+)|%M([1-9]\d*)|({_BODY})(%T)?)$")
_PCT = re.compile(r"%([0-9A-Fa-f]{2})")

PLAN_SQL = ("INSERT INTO tc_plan (prepared_at, catalog_version, catalog_sha, test_ids, planning)"
            " VALUES (?, ?, ?, ?, ?)")


def content_hash(text: str) -> str:
    """TestCenter.lua TC.Hash: a polynomial hash of the UTF-8 bytes modulo a
    prime below 2^32 (8 hex digits). It tells that two texts differ; it is
    not a cryptographic hash (review P0-97)."""
    h = 0
    for b in text.encode("utf-8"):
        h = (h * 257 + b + 1) % HASH_P
    return f"{h:08x}"


def _dec(text: str) -> str:
    return _PCT.sub(lambda m: chr(int(m.group(1), 16)), text)


def _dec_utf8(text: str) -> str:
    """Percent-decoded as bytes, then UTF-8 (a cut value never splits a
    character, so a failure is a malformed record)."""
    raw = bytearray()
    i = 0
    while i < len(text):
        if text[i] == "%":
            raw.append(int(text[i + 1:i + 3], 16))
            i += 3
        else:
            raw.extend(text[i].encode("utf-8"))
            i += 1
    return raw.decode("utf-8")


def decode_values(payload: str) -> tuple[list, dict]:
    """The values of a payload and their flags; raises ValueError when a
    value is not in the format. None is a missing value (nil)."""
    values: list = []
    flags: dict = {"truncated": [], "unsupported": {}, "dropped": 0}
    if payload == "":
        return values, flags
    for i, token in enumerate(payload.split(",")):
        m = _TOKEN.match(token)
        if not m:
            raise ValueError(f"value {i + 1} is not encoded as the Test Center writes it")
        nil, unsupported, dropped, body, cut = m.groups()
        if nil:
            values.append(None)
        elif unsupported:
            values.append(None)
            flags["unsupported"][str(len(values) - 1)] = unsupported
        elif dropped:
            flags["dropped"] = int(dropped)
        else:
            values.append(_dec_utf8(body))
            if cut:
                flags["truncated"].append(len(values) - 1)
    return values, flags


def parse_record(text) -> tuple[dict | None, str | None]:
    """A tev record as a dict, or (None, why). Strict (review P1-101)."""
    if not isinstance(text, str):
        return None, "not a text"
    m = _RECORD.match(text)
    if not m:
        return None, "not install|session|seq|run|kind|at|t|payload"
    install, session, seq, run, kind, at, t, payload = m.groups()
    if kind not in KINDS:
        return None, f"unknown kind {kind!r}"
    if run:
        rm = _RUN_ID.match(run)
        if not rm or rm.group(1) != install:
            return None, "bad run id"
    try:
        values, flags = decode_values(payload)
    except (ValueError, UnicodeDecodeError) as exc:
        return None, str(exc)
    return {"install": install, "session": session, "seq": int(seq), "run_id": run,
            "kind": kind, "at": int(at), "t": t, "payload": payload, "values": values,
            "flags": flags, "raw_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
            "chash": content_hash(text)}, None


def parse_run(text) -> tuple[dict | None, str | None]:
    """A run record (TestCenter.lua RunText, layout 2) as a dict, or (None,
    why). Strict: whole numbers only (no fractions, nan or inf), known
    state, run id, definition hash, checkpoints and answers."""
    if not isinstance(text, str):
        return None, "not a text"
    parts = text.split("|")
    if len(parts) != len(RUN_FIELDS):
        return None, f"{len(parts)} fields, not {len(RUN_FIELDS)}"
    if parts[0] != str(LAYOUT):
        return None, f"layout {parts[0]!r}, not {LAYOUT}"
    run: dict = {}
    for k, v in zip(RUN_FIELDS[1:], parts[1:]):
        if k in RUN_NUMBERS:
            if not _INT.match(v):
                return None, f"{k} is not a whole number"
            run[k] = int(v)
        elif k == "cps":
            cps = [c for c in v.split(";")] if v else []
            if any(not _CHECKPOINT.match(c) for c in cps):
                return None, "malformed checkpoint"
            run[k] = cps
        else:
            if not re.fullmatch(_BODY, v):
                return None, f"{k} is not encoded as the Test Center writes it"
            try:
                run[k] = _dec_utf8(v)
            except UnicodeDecodeError:
                return None, f"{k} is not UTF-8"
    m = _RUN_ID.match(run["id"])
    if not m:
        return None, "bad run id"
    if not run["test"] or run["state"] not in RUN_STATES or run["step"] < 1 or run["rev"] < 0:
        return None, "bad test, state, step or revision"
    if run["adhoc"] not in (0, 1):
        return None, "adhoc must be 0 or 1"
    if run["adhoc"] == 0 and not _HEX8.match(run["tsha"]):
        return None, "no test definition hash"
    if run["ans"] and not _ANSWERS.match(run["ans"]):
        return None, "malformed answers"
    run["install"] = m.group(1)
    run["raw_sha256"] = hashlib.sha256(text.encode("utf-8")).hexdigest()
    run["chash"] = content_hash(text)
    return run, None


def _list(v) -> list | None:
    """A Lua array (list, or dict of 1..n), or None when it is not one."""
    if isinstance(v, list):
        return v
    if isinstance(v, dict):
        if not v:
            return []
        keys = list(v)
        if all(isinstance(k, int) for k in keys) and sorted(keys) == list(range(1, len(keys) + 1)):
            return [v[k] for k in sorted(keys)]
    return None


# ---- import -----------------------------------------------------------------------------

def due(conn: sqlite3.Connection, path: str, mtime_ns: str) -> bool:
    """Should this file's Test Center evidence be (re)imported?"""
    try:
        row = conn.execute("SELECT mtime_ns, import_version, status, attempts, read_error"
                           " FROM tc_file_state WHERE path=?", (path,)).fetchone()
    except sqlite3.OperationalError:   # an older database
        return False
    if row is None:
        return True
    mtime, version, status, attempts, read_error = row
    if mtime != mtime_ns or version != IMPORT_VERSION or read_error:
        return True
    return status == "error" and attempts < MAX_ATTEMPTS


def _state(conn, path: str, now: int, **cols) -> None:
    """Upsert one file's state; columns not given are kept (the last good
    import survives later failures, as ev_file_state, P0-91b)."""
    if conn.execute("SELECT 1 FROM tc_file_state WHERE path=?", (path,)).fetchone() is None:
        conn.execute("INSERT INTO tc_file_state (path, mtime_ns, import_version, status,"
                     " attempts, last_attempt_at) VALUES (?, '', ?, 'never', 0, ?)",
                     (path, IMPORT_VERSION, now))
    sets = ", ".join(f"{k}=?" for k in cols)
    conn.execute(f"UPDATE tc_file_state SET {sets} WHERE path=?", (*cols.values(), path))


def record_read_failure(conn: sqlite3.Connection, path: Path, error: str,
                        now: int | None = None) -> None:
    """The saved file could not be read (missing, locked). Kept apart from the
    last good import, which stays (and keeps feeding the receipt only with
    records the app really stored)."""
    now = int(time.time() if now is None else now)
    _state(conn, str(path), now, read_error=str(error)[:500], read_error_at=now)


def _reject(conn, file_sha, path, part, pos, raw, why, now) -> None:
    conn.execute("INSERT OR IGNORE INTO tc_rejected (file_sha256, path, part, position, raw,"
                 " reason, found_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                 (file_sha, path, part, pos, str(raw)[:2000], why, now))


def _conflict(conn, part, key, run_ids, stored, other, raw, file_sha, now) -> None:
    """One conflict, linked to every run it concerns (review P1-101b): one
    row per affected run ('' when none is known), so each of them shows it
    whatever the import order."""
    ids = sorted({r for r in run_ids if r}) or [""]
    for rid in ids:
        conn.execute("INSERT OR IGNORE INTO tc_conflict (part, key, run_id, stored_sha256,"
                     " other_sha256, other_raw, file_sha256, found_at) VALUES"
                     " (?, ?, ?, ?, ?, ?, ?, ?)", (part, key, rid, stored, other, raw, file_sha,
                                                   now))


def import_file(conn: sqlite3.Connection, raw: dict, file_sha: str, now: int,
                path: str = "") -> dict:
    """Stores the tc part of one saved file (inside the caller's transaction).
    ``section`` says whether the file had no tc part (absent), a readable one
    (ok) or one that is not a table of the expected parts (malformed)."""
    tc = raw.get("tc") if isinstance(raw, dict) else None
    out: dict = {"section": "absent", "records": 0, "new": 0, "duplicates": 0, "conflicts": 0,
                 "rejected": 0, "runs": 0, "run_revisions_new": 0, "run_conflicts": 0,
                 "meta_conflicts": 0, "defs": 0, "installs": set(),
                 "present": {"tev": {}, "runs": {}}}
    if tc is None:
        return out
    tev = _list(tc.get("tev")) if isinstance(tc, dict) else None
    runs_raw = _list(tc.get("runs")) if isinstance(tc, dict) else None
    defs = tc.get("defs", {}) if isinstance(tc, dict) else None
    if defs == []:      # the reader gives an empty Lua table as a list: no definitions kept
        defs = {}
    if tev is None or runs_raw is None or not isinstance(defs, dict):
        out["section"] = "malformed"
        out["rejected"] += 1
        _reject(conn, file_sha, path, "tc", 0, json.dumps(tc, default=str)[:2000],
                "the tc section is not {tev = {...}, runs = {...}, defs = {...}}", now)
        return out
    out["section"] = "ok"
    present_tev: dict = out["present"]["tev"]
    for pos, text in enumerate(tev, 1):
        out["records"] += 1
        rec, why = parse_record(text)
        if rec is None:
            out["rejected"] += 1
            _reject(conn, file_sha, path, "tev", pos, text, why, now)
            continue
        out["installs"].add(rec["install"])
        present_tev.setdefault(rec["install"], {}).setdefault(rec["session"], []).append(
            [rec["seq"], rec["chash"]])
        have = conn.execute("SELECT raw_sha256 FROM tc_event WHERE install=? AND session=? AND"
                            " seq=?", (rec["install"], rec["session"], rec["seq"])).fetchone()
        if have is None:
            conn.execute(
                "INSERT INTO tc_event (install, session, seq, run_id, kind, at, t, payload,"
                " values_json, flags_json, raw_sha256, chash, file_sha256, imported_at) VALUES"
                " (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (rec["install"], rec["session"], rec["seq"], rec["run_id"], rec["kind"],
                 rec["at"], rec["t"], rec["payload"], json.dumps(rec["values"]),
                 json.dumps(rec["flags"]), rec["raw_sha256"], rec["chash"], file_sha, now))
            out["new"] += 1
        elif have[0] == rec["raw_sha256"]:
            out["duplicates"] += 1
        else:
            out["conflicts"] += 1
            stored_run = conn.execute("SELECT run_id FROM tc_event WHERE install=? AND"
                                      " session=? AND seq=?", (rec["install"], rec["session"],
                                                               rec["seq"])).fetchone()[0]
            # both the stored record's run and the other payload's run
            _conflict(conn, "tev", f"{rec['install']}|{rec['session']}|{rec['seq']}",
                      (rec["run_id"], stored_run), have[0], rec["raw_sha256"], text, file_sha,
                      now)
    for sha, text in sorted(defs.items(), key=lambda kv: str(kv[0])):
        test = None
        if isinstance(sha, str) and _HEX8.match(sha) and isinstance(text, str) \
                and content_hash(text) == sha:
            first = text.split("\n", 1)[0].split("\t")
            if len(first) == 14 and first[0] == "T" and _INT.match(first[2]):
                test = (first[1], int(first[2]))
        if test is None:
            out["rejected"] += 1
            _reject(conn, file_sha, path, "defs", 0, f"{sha}: {str(text)[:1900]}",
                    "not a test definition stored under its own content hash", now)
            continue
        out["defs"] += 1
        have = conn.execute("SELECT raw FROM tc_def WHERE test_sha=?", (sha,)).fetchone()
        if have is None:
            conn.execute("INSERT INTO tc_def VALUES (?, ?, ?, ?, ?, ?)",
                         (sha, test[0], test[1], text, file_sha, now))
        elif have[0] != text:   # a hash collision: kept apart, never replaced
            # every run that names this definition shows it (run_evidence
            # looks the definition up by key, so runs imported later too)
            users = [r for (r,) in conn.execute("SELECT run_id FROM tc_run WHERE test_sha=?",
                                                (sha,))]
            _conflict(conn, "def", sha, users, hashlib.sha256(have[0].encode()).hexdigest(),
                      hashlib.sha256(text.encode()).hexdigest(), text, file_sha, now)
    for pos, text in enumerate(runs_raw, 1):
        run, why = parse_run(text)
        if run is None:
            out["rejected"] += 1
            _reject(conn, file_sha, path, "runs", pos, text, why, now)
            continue
        out["runs"] += 1
        out["installs"].add(run["install"])
        out["present"]["runs"][run["id"]] = [run["rev"], run["chash"]]
        _store_run(conn, run, text, file_sha, now, out)
    return out


def _store_run(conn, run: dict, text: str, file_sha: str, now: int, out: dict) -> None:
    have = conn.execute("SELECT raw_sha256 FROM tc_run_rev WHERE run_id=? AND rev=?",
                        (run["id"], run["rev"])).fetchone()
    if have is not None and have[0] != run["raw_sha256"]:
        out["run_conflicts"] += 1
        _conflict(conn, "run", f"{run['id']}|{run['rev']}", (run["id"],), have[0],
                  run["raw_sha256"], text, file_sha, now)
        return
    # immutable metadata: compared with the first revision stored
    first = conn.execute("SELECT raw FROM tc_run_rev WHERE run_id=? ORDER BY rev LIMIT 1",
                         (run["id"],)).fetchone()
    if first is not None:
        base, _why = parse_run(first[0])
        changed = [k for k in IMMUTABLE if base and base[k] != run[k]]
        if changed:
            out["meta_conflicts"] += 1
            _conflict(conn, "run_meta", f"{run['id']}|{run['rev']}", (run["id"],),
                      content_hash(first[0]), run["chash"],
                      json.dumps({"changed": changed, "raw": text}), file_sha, now)
            return
    if have is None:
        conn.execute("INSERT INTO tc_run_rev (run_id, rev, raw, raw_sha256, chash, file_sha256,"
                     " imported_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                     (run["id"], run["rev"], text, run["raw_sha256"], run["chash"], file_sha,
                      now))
        out["run_revisions_new"] += 1
    cur = conn.execute("SELECT rev FROM tc_run WHERE run_id=?", (run["id"],)).fetchone()
    if cur is None or run["rev"] > cur[0]:
        conn.execute(
            "INSERT INTO tc_run (run_id, install, test_id, test_version, test_sha, catalog_sha,"
            " state, step, rev, started_at, updated_at, character, market, data_generated_at,"
            " trace, reloads, overflow, lost, capture_errors, deviations, coverage, answers,"
            " deadline, adhoc, why, title, checkpoints, checkpoints_dropped, file_sha256,"
            " imported_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,"
            " ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(run_id) DO UPDATE SET"
            " state=excluded.state, step=excluded.step, rev=excluded.rev,"
            " updated_at=excluded.updated_at, trace=excluded.trace, reloads=excluded.reloads,"
            " overflow=excluded.overflow, lost=excluded.lost,"
            " capture_errors=excluded.capture_errors, deviations=excluded.deviations,"
            " coverage=excluded.coverage, answers=excluded.answers, why=excluded.why,"
            " checkpoints=excluded.checkpoints,"
            " checkpoints_dropped=excluded.checkpoints_dropped,"
            " file_sha256=excluded.file_sha256, imported_at=excluded.imported_at",
            (run["id"], run["install"], run["test"], run["tver"], run["tsha"], run["csha"],
             run["state"], run["step"], run["rev"], run["started"], run["updated"], run["char"],
             run["market"], run["dataAt"], run["trace"], run["reloads"], run["overflow"],
             run["lost"], run["cerr"], run["dev"], run["cov"], run["ans"], run["deadline"],
             run["adhoc"], run["why"], run["title"], json.dumps(run["cps"]), run["cpdrop"],
             file_sha, now))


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
        found = import_file(conn, raw, sha, now, key)
        installs = sorted(found.pop("installs"))
        present = found.pop("present")
        _state(conn, key, now, mtime_ns=mtime_ns, file_sha256=sha,
               import_version=IMPORT_VERSION, status="ok", attempts=attempts, error=None,
               last_attempt_at=now, section=found["section"], read_error=None,
               read_error_at=None, last_ok_at=now, last_ok_sha256=sha,
               installs=json.dumps(installs), present=json.dumps(present))
        conn.execute("RELEASE SAVEPOINT tc_file")
    except Exception as exc:  # recorded, retried; never stops the other imports
        conn.execute("ROLLBACK TO SAVEPOINT tc_file")
        conn.execute("RELEASE SAVEPOINT tc_file")
        attempts += 1
        status = "gave_up" if attempts >= MAX_ATTEMPTS else "error"
        _state(conn, key, now, mtime_ns=mtime_ns, file_sha256=sha,
               import_version=IMPORT_VERSION, status=status, attempts=attempts,
               error=str(exc)[:500], last_attempt_at=now, read_error=None, read_error_at=None)
        return {"status": status, "attempts": attempts, "error": str(exc)}
    return {"status": "ok", **found}


# ---- receipt (27 §17.6, review P0-97) -------------------------------------------------------

def _acks(pairs: list[tuple[int, str]]) -> str:
    """seq -> hash pairs as "first-last:hashes;..." (ranges of consecutive
    seqs). A seq listed twice with the same hash counts once; one listed
    with two different hashes is left out (review P1-101b): never a
    duplicate or overlapping range."""
    seen: dict[int, set[str]] = {}
    for seq, h in pairs:
        seen.setdefault(int(seq), set()).add(h)
    clean = sorted((seq, next(iter(hs))) for seq, hs in seen.items() if len(hs) == 1)
    out = []
    i = 0
    while i < len(clean):
        j = i
        while j + 1 < len(clean) and clean[j + 1][0] == clean[j][0] + 1:
            j += 1
        out.append(f"{clean[i][0]}-{clean[j][0]}:" + "".join(h for _s, h in clean[i:j + 1]))
        i = j + 1
    return ";".join(out)


def receipt(conn: sqlite3.Connection, now: int | None = None) -> dict:
    """The receipt for Data.lua, or {} when there is nothing to acknowledge.

    Per install (at most RECEIPT_MAX_INSTALLS, newest first), the source is
    the newest successfully read file that held records of that install: a
    newer file of another install, or one without Test Center records, never
    hides it. Listed are exactly the records of that file the app stored with
    the same content (content hash), and the run revisions likewise; records
    with a conflict are left out. So the receipt is bounded by what the game
    still holds, has no time window, and can never acknowledge content the
    app does not have (a restored game file, a restored app database)."""
    try:
        rows = conn.execute("SELECT path, installs, present, last_ok_at, last_ok_sha256 FROM"
                            " tc_file_state WHERE last_ok_at IS NOT NULL AND present IS NOT NULL"
                            " ORDER BY last_ok_at DESC, path").fetchall()
    except sqlite3.OperationalError:
        return {}
    newest: dict[str, tuple] = {}
    for _path, installs, present, at, sha in rows:
        for inst in json.loads(installs or "[]"):
            newest.setdefault(inst, (json.loads(present), at, sha))
    conflicted = {k for (k,) in conn.execute("SELECT key FROM tc_conflict WHERE part='tev'")}
    bad_runs = {r for (r,) in conn.execute(
        "SELECT DISTINCT run_id FROM tc_conflict WHERE part IN ('run', 'run_meta')"
        " AND run_id <> ''")}
    out: dict = {}
    for inst, (present, at, sha) in sorted(newest.items(), key=lambda kv: -kv[1][1])[
            :RECEIPT_MAX_INSTALLS]:
        tev: dict[str, str] = {}
        for session, pairs in (present.get("tev", {}).get(inst) or {}).items():
            ok = []
            for seq, chash in pairs:
                if f"{inst}|{session}|{seq}" in conflicted:
                    continue
                stored = conn.execute("SELECT chash FROM tc_event WHERE install=? AND session=?"
                                      " AND seq=?", (inst, session, seq)).fetchone()
                if stored and stored[0] == chash:
                    ok.append((int(seq), chash))
            if ok:
                tev[session] = _acks(ok)
        runs: dict[str, str] = {}
        for run_id, (rev, chash) in (present.get("runs") or {}).items():
            if not run_id.startswith(inst + ":") or run_id in bad_runs:
                continue
            stored = conn.execute("SELECT chash FROM tc_run_rev WHERE run_id=? AND rev=?",
                                  (run_id, rev)).fetchone()
            if stored and stored[0] == chash:
                runs[run_id] = f"{int(rev)}:{chash}"
        if tev or runs:
            out[inst] = {"fileSha": sha, "importedAt": int(at), "tev": tev, "runs": runs}
    if not out:
        return {}
    return {"v": LAYOUT, "installs": out}


def receipt_lua(r: dict) -> list[str]:
    """The receipt's lines in Data.lua."""
    if not r:
        return []

    def s(v) -> str:
        return json.dumps(str(v), ensure_ascii=False)
    lines = [f"  receipt = {{ v = {int(r['v'])}, installs = {{"]
    for inst, e in sorted(r["installs"].items()):
        lines.append(f"    [{s(inst)}] = {{ fileSha = {s(e['fileSha'])},"
                     f" importedAt = {int(e['importedAt'])},")
        lines.append("      tev = { " + ", ".join(f"[{s(k)}] = {s(v)}" for k, v in
                                               sorted(e["tev"].items())) + " },")
        lines.append("      runs = { " + ", ".join(f"[{s(k)}] = {s(v)}" for k, v in
                                                sorted(e["runs"].items())) + " },")
        lines.append("    },")
    lines.append("  } },")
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
                        "stored": n, "missing": hi - n + (lo - 1)})
    return out


ASSERTION_COVERAGE_NOTE = (
    "not evaluated: which records, capture windows and argument values a negative assertion"
    " needs is defined per assertion in delivery C (10G.2-C); a run without detected capture"
    " problems is not thereby sufficient evidence")


def _definition_steps(raw: str) -> list[dict]:
    steps = []
    for line in raw.split("\n"):
        f = line.split("\t")
        if f[0] == "S" and len(f) >= 8:
            steps.append({"id": f[1], "reload": f[2], "capture": [c for c in f[3].split(",") if c],
                          "wait": f[5]})
    return steps


def run_evidence(conn: sqlite3.Connection, run_id: str) -> dict:
    """What can and cannot be said about one run's evidence (reviews P0-100,
    P0-100b). Every known reason the evidence may be incomplete or
    contradictory is listed, by class:

      missing_capture_windows   a step that should have captured and has no
                                capture window, detail records not captured
                                (buffer full), callback errors, families the
                                game could not capture;
      missing_control_records   start, step, step_done, end or deviation
                                records that should exist and are not stored,
                                control records lost (buffer full);
      missing_records           seqs missing inside the run's span (kind
                                unknown);
      values_unavailable        argument values cut, of unsupported type or
                                dropped (counted per flag, never hidden);
      contradictions            conflicting records, revisions, metadata or
                                definitions, records after the end;
      run_end                   abandoned or expired: not a completed run.

    ``no_capture_problem_detected`` is only the absence of those; it is not
    coverage. ``assertion_coverage`` stays "not_evaluated" in 10G.2-B: a
    negative assertion in delivery C must establish its own required
    coverage (records, windows, values) and may not rely on this field."""
    row = conn.execute(
        "SELECT state, overflow, lost, capture_errors, deviations, coverage, answers, test_sha,"
        " checkpoints_dropped, step FROM tc_run WHERE run_id=?", (run_id,)).fetchone()
    classes: dict[str, list[str]] = {k: [] for k in (
        "missing_capture_windows", "missing_control_records", "missing_records",
        "contradictions", "run_end", "other")}
    values = {"records_with_flags": 0, "truncated": 0, "unsupported": 0, "dropped": 0}
    deviations: list[str] = []
    base = {"deviations": deviations, "values_unavailable": values,
            "assertion_coverage": "not_evaluated",
            "assertion_coverage_note": ASSERTION_COVERAGE_NOTE}
    if row is None:
        return {**base, "problems": ["run not stored"], "classes": classes,
                "no_capture_problem_detected": False, "answers_missing": None,
                "values_cut_or_unsupported": 0, "state": None,
                "note": "evidence incomplete or contradictory"}
    state, overflow, lost, cerr, dev, cov, answers, tsha, cpdrop, run_step = row
    if overflow:
        classes["missing_capture_windows"].append(
            f"{overflow} detail record(s) not captured (buffer full)")
    if cerr:
        classes["missing_capture_windows"].append(f"{cerr} capture callback error(s)")
    if cov:
        classes["missing_capture_windows"].append(f"the game could not capture: {cov}")
    if lost:
        classes["missing_control_records"].append(f"{lost} control record(s) lost (buffer full)")
    install = run_id.split(":", 1)[0]
    for session, lo, hi in conn.execute(
            "SELECT session, MIN(seq), MAX(seq) FROM tc_event WHERE run_id=? GROUP BY session",
            (run_id,)):
        stored = conn.execute("SELECT COUNT(*) FROM tc_event WHERE install=? AND session=? AND"
                              " seq BETWEEN ? AND ?", (install, session, lo, hi)).fetchone()[0]
        if stored < hi - lo + 1:
            classes["missing_records"].append(
                f"{hi - lo + 1 - stored} record(s) missing inside this run's records of session"
                f" {session}")
    # conflicts linked to this run, and conflicts of the definition it names
    for part, n in conn.execute(
            "SELECT part, COUNT(DISTINCT key || '|' || other_sha256) FROM tc_conflict"
            " WHERE run_id=? AND part <> 'def' GROUP BY part", (run_id,)):
        classes["contradictions"].append(f"{n} conflicting {part} record(s)")
    if tsha:
        n = conn.execute("SELECT COUNT(DISTINCT other_sha256) FROM tc_conflict WHERE part='def'"
                         " AND key=?", (tsha,)).fetchone()[0]
        if n:
            classes["contradictions"].append(
                f"{n} other definition text(s) share this run's definition hash {tsha}: which"
                " one the run followed is unknown")
    end = conn.execute("SELECT session, seq, at FROM tc_event WHERE run_id=? AND kind IN"
                       f" ({','.join('?' * len(END_KINDS))}) ORDER BY at, seq LIMIT 1",
                       (run_id, *END_KINDS)).fetchone()
    if end:
        late = conn.execute(
            "SELECT COUNT(*) FROM tc_event WHERE run_id=? AND ((session=? AND seq>?) OR"
            " (session<>? AND at>?))", (run_id, end[0], end[1], end[0], end[2])).fetchone()[0]
        if late:
            classes["contradictions"].append(f"{late} record(s) after the run ended")
    elif state in TERMINAL:
        classes["missing_control_records"].append("the run's end record is not stored")
    if state in ("abandoned", "expired"):
        classes["run_end"].append(f"the run ended {state}, not completed")
    if cpdrop:
        classes["other"].append(
            f"{cpdrop} older checkpoint(s) not kept on the run (the records keep them)")
    for (vals,) in conn.execute("SELECT values_json FROM tc_event WHERE run_id=? AND"
                                " kind='deviation' ORDER BY at, seq", (run_id,)):
        v = json.loads(vals)
        deviations.append(str(v[0]) if v else "?")
    if dev and len(deviations) < dev:
        classes["missing_control_records"].append(
            f"{dev - len(deviations)} deviation record(s) not stored")
    kinds = {k: n for k, n in conn.execute(
        "SELECT kind, COUNT(*) FROM tc_event WHERE run_id=? GROUP BY kind", (run_id,))}
    if not kinds.get("run_start"):
        classes["missing_control_records"].append("the run's start record is not stored")
    for (flags,) in conn.execute("SELECT flags_json FROM tc_event WHERE run_id=?", (run_id,)):
        f = json.loads(flags or "{}")
        t, u, d = len(f.get("truncated") or []), len(f.get("unsupported") or {}), \
            int(f.get("dropped") or 0)
        if t or u or d:
            values["records_with_flags"] += 1
            values["truncated"] += t
            values["unsupported"] += u
            values["dropped"] += d
    missing_answers = None
    if tsha:
        d = conn.execute("SELECT raw FROM tc_def WHERE test_sha=?", (tsha,)).fetchone()
        if d is None:
            classes["missing_control_records"].append(
                "the definition the run started with is not stored")
        else:
            questions = sum(1 for line in d[0].split("\n") if line.startswith("O\t"))
            given = len(answers.split(",")) if answers else 0
            missing_answers = max(questions - given, 0)
            steps = _definition_steps(d[0])
            reached = min(int(run_step or 1), len(steps) + 1)
            step_recs: dict[int, list] = {}
            for (vals,) in conn.execute("SELECT values_json FROM tc_event WHERE run_id=? AND"
                                        " kind='step'", (run_id,)):
                v = json.loads(vals)
                if v and str(v[0]).isdigit():
                    step_recs.setdefault(int(v[0]), []).append(v)
            done = {int(json.loads(v)[0]) for (v,) in conn.execute(
                "SELECT values_json FROM tc_event WHERE run_id=? AND kind='step_done'",
                (run_id,)) if json.loads(v) and str(json.loads(v)[0]).isdigit()}
            windows = {int(json.loads(v)[0]) for (v,) in conn.execute(
                "SELECT values_json FROM tc_event WHERE run_id=? AND kind='capture_on'",
                (run_id,)) if json.loads(v) and str(json.loads(v)[0]).isdigit()}
            for n in range(1, reached + 1):
                if n > len(steps):
                    break
                if n not in step_recs:
                    classes["missing_control_records"].append(f"step {n}: no step record")
                    continue
                if n < reached and n not in done:
                    classes["missing_control_records"].append(f"step {n}: no step_done record")
                entered_running = any(len(v) > 3 and v[3] == "running" for v in step_recs[n])
                if steps[n - 1]["capture"] and entered_running and n not in windows:
                    classes["missing_capture_windows"].append(
                        f"step {n}: should capture {','.join(steps[n - 1]['capture'])}, no"
                        " capture window recorded")
    capture_classes = ("missing_capture_windows", "missing_control_records", "missing_records",
                       "contradictions", "run_end", "other")
    problems = [p for k in capture_classes for p in classes[k]]
    if values["records_with_flags"]:
        problems.append(f"{values['records_with_flags']} record(s) with values cut, unsupported or"
                        " dropped")
    clean = not problems
    return {**base, "problems": problems, "classes": classes, "state": state,
            "no_capture_problem_detected": clean,
            "values_cut_or_unsupported": values["records_with_flags"],
            "answers_missing": missing_answers,
            "note": "no capture problem detected (not coverage, not sufficient evidence; "
                    "assertion coverage not evaluated)" if clean
                    else "evidence incomplete or contradictory"}


def runs(conn: sqlite3.Connection, limit: int = 100) -> list[dict]:
    cur = conn.execute(
        "SELECT r.run_id, r.test_id, r.test_version, r.state, r.step, r.rev, r.started_at,"
        " r.updated_at, r.character, r.reloads, r.adhoc, r.why, r.title, r.checkpoints,"
        " (SELECT COUNT(*) FROM tc_event e WHERE e.run_id = r.run_id)"
        " FROM tc_run r ORDER BY r.started_at DESC LIMIT ?", (limit,))
    out = []
    for row in cur.fetchall():
        (rid, test, ver, state, step, rev, started, updated, char, reloads, adhoc, why, title,
         cps, events) = row
        ev = run_evidence(conn, rid)
        problems = list(ev["problems"])
        if state not in TERMINAL:
            problems.append("not finished")
        out.append({"run_id": rid, "test_id": test, "test_version": ver, "state": state,
                    "step": step, "rev": rev, "started_at": started, "updated_at": updated,
                    "character": char, "reloads": reloads, "events": events,
                    "checkpoints": len(json.loads(cps or "[]")), "adhoc": bool(adhoc),
                    "why": why, "title": title, "evidence_problems": problems,
                    "deviations": ev["deviations"],
                    "no_capture_problem_detected": ev["no_capture_problem_detected"],
                    "assertion_coverage": ev["assertion_coverage"],
                    "answers_missing": ev["answers_missing"]})
    return out


def summary(conn: sqlite3.Connection) -> dict:
    """The Validation Center's Test Center section (execution and evidence
    only; verdicts are 10G.2-C)."""
    try:
        conn.execute("SELECT 1 FROM tc_event LIMIT 1")
    except sqlite3.OperationalError:
        return {"available": False}
    files = [dict(zip(("path", "status", "attempts", "error", "section", "read_error",
                       "last_ok_at", "installs"), r))
             for r in conn.execute("SELECT path, status, attempts, error, section, read_error,"
                                   " last_ok_at, installs FROM tc_file_state ORDER BY path")]
    counts = dict(conn.execute("SELECT kind, COUNT(*) FROM tc_event GROUP BY kind").fetchall())
    conflicts = conn.execute("SELECT COUNT(*) FROM (SELECT DISTINCT part, key, other_sha256"
                             " FROM tc_conflict)").fetchone()[0]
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
    rec = receipt(conn)
    return {"available": True, "catalog": catalog, "plan": current_plan(conn),
            "files": files, "records": sum(counts.values()), "by_kind": counts,
            "runs": runs(conn), "gaps": gaps(conn), "conflicts": conflicts,
            "rejected": rejected,
            "receipt": {inst: {"fileSha": e["fileSha"], "importedAt": e["importedAt"],
                               "sessions": len(e["tev"]), "runs": len(e["runs"])}
                        for inst, e in (rec.get("installs") or {}).items()},
            "note": "Execution and evidence only. Completing the steps never passes a test:"
                    " technical checks, the player's observation, the independent review and"
                    " the Product Owner's acceptance are recorded apart (10G.2-C). No capture"
                    " problem detected is not proof that everything was captured."}
