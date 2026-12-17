"""10G.2-C: test contamination classes of journal decisions (docs/audit/27
§17.5, UX-20; report docs/audit/32 §17, review P0-105).

Every journal decision is put in exactly one class, derived (never written
into the journal) and versioned (CONTAMINATION_VERSION). ``ordinary`` means
that ordinary play is ESTABLISHED, not that no test is known:

  test                    made during an ACTIVE step of a run with the same
                          install and session: ``test_activity``
  unknown                 ordinary play cannot be established: the addon had
                          no Test Center (before 2.11.0); the decision's
                          session is not in the stored Test Center evidence;
                          the session is not closed by a later stored session
                          of the same install (only then were all its records
                          in a saved file); records of the session are
                          missing, unreadable, in conflict, or were dropped
                          (buffer full); a run active in the session has an
                          incomplete record: ``test_attribution_unknown``
  possibly_contaminated   not made in a test step, but possibly affected by
                          one: its opportunity was opened during an active
                          step (any session); its item is named by a run of
                          the same character (during the run and after it:
                          the units may come from the test); units of its
                          item were bought during a test (no carry period
                          ends this: until Decision Journal v3 traces units);
                          a run of the install that can change the game
                          state was open and names no item; the pricing
                          settings differ from those before a run and have
                          not returned: ``possible_test_contamination``
  ordinary                none of the above

Fail closed: only ``ordinary`` can be confirmatory. The time used is the
time of the records in the saved files (the newest closed session), not the
app's import time: a newer import of an older (restored) file closes no
session. Nothing here invents an attribution.
"""
from __future__ import annotations

import json
import sqlite3
from collections import defaultdict

CONTAMINATION_VERSION = "10g2c-contamination-2"
CLASSES = ("ordinary", "test", "possibly_contaminated", "unknown")
REASON = {"test": "test_activity", "possibly_contaminated": "possible_test_contamination",
          "unknown": "test_attribution_unknown"}
TC_MIN_ADDON = (2, 11, 0)       # the Test Center exists from Price Broker 2.11.0
ACTIVATE = ("step", "resume", "continuation")
DEACTIVATE = ("step_done", "pause", "interrupted", "stop", "expired", "abandoned")
ITEM_CHECKS = ("item_in_bags", "key_not_seen_7d", "item_in_last_import")


def _version(text) -> tuple | None:
    try:
        v = tuple(int(x) for x in str(text).split(".")[:3])
    except (TypeError, ValueError):
        return None
    return v if len(v) == 3 else None


def _has(conn, table: str) -> bool:
    try:
        conn.execute(f"SELECT 1 FROM {table} LIMIT 1")
        return True
    except sqlite3.OperationalError:
        return False


def active_intervals(conn: sqlite3.Connection) -> list[dict]:
    """(install, session, from, to, run) while a run had an active step.
    A step is active from its step record in state running (or a resume /
    continuation back to running) to its completion, pause, interruption or
    end; an interval still open at the session's last record lasts to the end
    of that session (to = None: the rest of the session)."""
    out: list[dict] = []
    rows = conn.execute("SELECT run_id, install, session, seq, kind, at, values_json FROM"
                        " tc_event WHERE run_id<>'' ORDER BY run_id, session, seq").fetchall()
    open_: dict[tuple, dict] = {}
    for rid, inst, sess, _seq, kind, at, vals in rows:
        v = json.loads(vals or "[]")
        key = (rid, sess)
        on = (kind == "step" and len(v) > 3 and v[3] == "running") or \
             (kind == "resume" and len(v) > 3 and v[3] == "running") or \
             (kind == "continuation" and len(v) > 1 and v[1] == "continued")
        off = kind in DEACTIVATE or (kind == "step" and not on)
        if on and key not in open_:
            open_[key] = {"run": rid, "install": inst, "session": sess, "from": at, "to": None}
        elif off and key in open_:
            iv = open_.pop(key)
            iv["to"] = at
            out.append(iv)
    out += list(open_.values())
    return out


def _run_items(conn) -> dict[str, dict]:
    """Per run: its character, install, start, end (None if open), the items
    its definition's prerequisites name and whether it can change the game
    state (its declared risk is not "none")."""
    out: dict[str, dict] = {}
    for rid, inst, char, started, state, updated, tsha in conn.execute(
            "SELECT run_id, install, character, started_at, state, updated_at, test_sha"
            " FROM tc_run"):
        items: set[int] = set()
        risky = True                     # unknown definition: assume it can
        d = conn.execute("SELECT raw FROM tc_def WHERE test_sha=?", (tsha or "",)).fetchone()
        for line in (d[0] if d else "").split("\n"):
            f = line.split("\t")
            if f[0] == "P" and len(f) >= 5 and f[3] in ITEM_CHECKS and f[4]:
                first = f[4].split(",")[0]
                if first.isdigit():
                    items.add(int(first))
            elif f[0] == "R" and len(f) >= 2:
                risky = not f[1].strip().lower().startswith("none")
        end = updated if state in ("done", "expired", "abandoned") else None
        out[rid] = {"install": inst, "character": char, "from": started, "to": end,
                    "items": items, "risky": risky}
    return out


def _test_buys(conn) -> list[tuple]:
    """(character, item, at) of every purchase captured during a run."""
    out = []
    for rid, at, vals in conn.execute("SELECT run_id, at, values_json FROM tc_event WHERE"
                                      " kind='buy'"):
        item = None
        for x in json.loads(vals or "[]")[1:]:
            if isinstance(x, str) and x.startswith("item="):
                item = x[5:]
        r = conn.execute("SELECT character FROM tc_run WHERE run_id=?", (rid,)).fetchone()
        if item and item.isdigit() and r:
            out.append((r[0], int(item), at))
    return out


def session_states(conn: sqlite3.Connection) -> dict[tuple, dict]:
    """(install, session) -> {closed, problems, first_at, last_at}. A session
    is closed when a LATER session of the same install is stored: its file
    was then written at its end, so every record it made is in a saved file
    the app imported (records acknowledged earlier were stored before)."""
    from . import testcenter
    rows = conn.execute("SELECT install, session, MIN(at), MAX(at) FROM tc_event GROUP BY"
                        " install, session").fetchall()
    by_install: dict[str, list] = defaultdict(list)
    for inst, sess, lo, hi in rows:
        by_install[inst].append((lo, sess, hi))
    out: dict[tuple, dict] = {}
    for inst, lst in by_install.items():
        lst.sort()
        for i, (lo, sess, hi) in enumerate(lst):
            out[(inst, sess)] = {"closed": i < len(lst) - 1, "problems": [],
                                 "first_at": lo, "last_at": hi}
    for g in testcenter.gaps(conn):
        st = out.get((g["install"], g["session"]))
        if st:
            st["problems"].append(f"{g['missing']} Test Center record(s) missing in the session")
    for key, in conn.execute("SELECT key FROM tc_conflict WHERE part='tev'"):
        parts = str(key).split("|")
        st = out.get((parts[0], parts[1])) if len(parts) >= 2 else None
        if st:
            st["problems"].append("a Test Center record of the session is in conflict")
    for inst, sess in conn.execute("SELECT DISTINCT install, session FROM tc_event WHERE"
                                   " kind='overflow'"):
        st = out.get((inst, sess))
        if st:
            st["problems"].append("the Test Center buffer was full in the session")
    rejected: dict[str, int] = defaultdict(int)
    for installs, n in conn.execute(
            "SELECT f.installs, COUNT(*) FROM tc_rejected r JOIN tc_file_state f ON"
            " f.last_ok_sha256 = r.file_sha256 WHERE r.part IN ('tev', 'tc') GROUP BY"
            " f.installs"):
        for inst in json.loads(installs or "[]"):
            rejected[inst] += n
    for (inst, _sess), st in out.items():
        if rejected.get(inst):
            st["problems"].append(f"{rejected[inst]} unreadable Test Center record(s) in files"
                                  " of the install")
    # a run with lost control records or missing step records: its active
    # intervals are not known in the sessions it touched
    for rid, lost in conn.execute("SELECT run_id, lost FROM tc_run WHERE lost > 0"):
        for inst, sess in conn.execute("SELECT DISTINCT install, session FROM tc_event WHERE"
                                       " run_id=?", (rid,)):
            st = out.get((inst, sess))
            if st:
                st["problems"].append(f"run {rid}: {lost} control record(s) lost")
    return out


def _settings_drift(decisions: list, runs: dict) -> dict[str, str]:
    """decision_id -> run: pricing settings that differ from the settings
    before a run of the same install, from the run's start until a decision
    shows the earlier settings again."""
    by_inst: dict[str, list] = defaultdict(list)
    for d in decisions:
        by_inst[d[1]].append(d)
    out: dict[str, str] = {}
    for rid, r in runs.items():
        lst = sorted(by_inst.get(r["install"], []), key=lambda d: d[4])
        before = [d for d in lst if d[4] < (r["from"] or 0) and d[8]]
        if not before:
            continue
        pre = before[-1][8]
        for d in lst:
            if d[4] < (r["from"] or 0) or not d[8]:
                continue
            if d[8] == pre:
                break
            out.setdefault(d[0], rid)
    return out


def classify(conn: sqlite3.Connection, region: str) -> dict:
    """decision_id -> {class, reasons, version}; counts per class and per
    reason (the original denominator is the number of decisions). Without
    Test Center tables every decision is unknown (fail closed)."""
    try:
        decisions = conn.execute(
            "SELECT decision_id, install, session, character, at, item_id, opportunity_id,"
            " addon_version, settings_hash FROM dj_decision WHERE region=?",
            (region,)).fetchall()
    except sqlite3.OperationalError:
        return {"version": CONTAMINATION_VERSION, "evidence_as_of": None, "by_decision": {},
                "counts": {}, "reason_counts": {}, "decisions": 0}
    has_tc = _has(conn, "tc_event") and _has(conn, "tc_file_state")
    intervals: dict[str, list] = defaultdict(list)       # install -> intervals
    runs: dict = {}
    buys: list = []
    sessions: dict[tuple, dict] = {}
    as_of = imported_at = None
    drift: dict[str, str] = {}
    if has_tc:
        for iv in active_intervals(conn):
            intervals[iv["install"]].append(iv)
        runs = _run_items(conn)
        buys = _test_buys(conn)
        sessions = session_states(conn)
        as_of = max((st["last_at"] for st in sessions.values() if st["closed"]), default=None)
        imported_at = conn.execute("SELECT MAX(last_ok_at) FROM tc_file_state WHERE"
                                   " section='ok'").fetchone()[0]
        drift = _settings_drift(decisions, runs)
    opened: dict[str, int] = {}
    try:
        for oid, at in conn.execute("SELECT opportunity_id, opened_at FROM dj_opportunity"
                                    " WHERE region=?", (region,)):
            opened[oid] = at
    except sqlite3.OperationalError:
        pass

    def active(inst, sess, at) -> bool:
        return any(iv["from"] <= at and (iv["to"] is None or at <= iv["to"])
                   and (sess is None or iv["session"] == sess) for iv in intervals.get(inst, []))

    out: dict[str, dict] = {}
    counts: dict[str, int] = defaultdict(int)
    reason_counts: dict[str, int] = defaultdict(int)
    for did, inst, sess, char, at, item, opp, version, _sh in decisions:
        reasons: list[str] = []
        cls = "ordinary"
        if has_tc and active(inst, sess, at):
            cls = "test"
            reasons.append("made during an active test step (same install and session)")
        if cls == "ordinary":
            v = _version(version)
            st = sessions.get((inst, sess))
            if not has_tc:
                reasons.append("no Test Center evidence in this database")
            elif v is None or v < TC_MIN_ADDON:
                reasons.append(f"addon {version or 'unknown'} has no Test Center: whether a"
                               " test was running cannot be known")
            elif st is None:
                reasons.append("the decision's session is not in the stored Test Center"
                               " evidence")
            else:
                if not st["closed"]:
                    reasons.append("the decision's session is not closed by a later stored"
                                   " session: its last records may not be imported yet")
                reasons += st["problems"]
            if reasons:
                cls = "unknown"
        if cls == "ordinary":
            oat = opened.get(opp or "")
            if oat is not None and active(inst, None, oat):
                reasons.append("its opportunity was opened during an active test step")
            for rid, r in runs.items():
                if r["install"] != inst or (r["from"] or 0) > at:
                    continue
                running = r["to"] is None or at <= r["to"]
                if r["character"] == char and item in r["items"]:
                    reasons.append(f"its item is named by run {rid}"
                                   + ("" if running else " (after the run: the units may come"
                                      " from the test)"))
                elif running and r["risky"] and not r["items"]:
                    reasons.append(f"run {rid} can change the game state, names no item and"
                                   " was open")
            for bchar, bitem, bat in buys:
                if bchar == char and bitem == item and bat <= at:
                    reasons.append("units of its item were bought during a test (followed"
                                   " until Decision Journal v3 can trace units)")
            if did in drift:
                reasons.append(f"its pricing settings differ from those before run"
                               f" {drift[did]} and had not returned")
            if reasons:
                cls = "possibly_contaminated"
        counts[cls] += 1
        for r in dict.fromkeys(_reason_code(x) for x in reasons):
            reason_counts[f"{cls}: {r}"] += 1
        out[did] = {"class": cls, "reasons": reasons, "version": CONTAMINATION_VERSION}
    return {"version": CONTAMINATION_VERSION, "evidence_as_of": as_of,
            "evidence_as_of_note": "time of the newest record of a closed session in the saved"
                                   " files (not the import time)",
            "imported_at": imported_at, "by_decision": out, "counts": dict(counts),
            "reason_counts": dict(reason_counts), "decisions": len(decisions)}


def _reason_code(text: str) -> str:
    """A reason without its identifiers (run ids, counts), for the counts."""
    return " ".join(w for w in text.split() if not any(c.isdigit() for c in w)
                    or w.isalpha())
