"""10G.2-C: test contamination classes of journal decisions (docs/audit/27
§17.5, UX-20; report docs/audit/32).

Every journal decision is put in exactly one class, derived (never written
into the journal) and versioned (CONTAMINATION_VERSION) with the time of
the newest Test Center evidence it used:

  test                    made during an ACTIVE step of a run with the same
                          install and session (identity first; time only
                          inside that session): excluded, ``test_activity``
  unknown                 attribution cannot be decided: the addon had no
                          Test Center (before 2.11.0); the Test Center
                          evidence of the install was not imported after the
                          decision; records are missing in the decision's
                          session (a crash or lost record could hide a step):
                          excluded, ``test_attribution_unknown``
  possibly_contaminated   not made in a test step, but affected by one: its
                          opportunity was opened during an active step; its
                          item is the item a run of the same character
                          follows (named by the test's prerequisites) while
                          the run is open; or units of the item were bought
                          during a run of the same character in the
                          CARRY_DAYS before: excluded,
                          ``possible_test_contamination``
  ordinary                none of the above: eligible if the other rules allow

Fail closed: only ``ordinary`` can be confirmatory. A run that waits (an
event, time to pass) or is paused or interrupted has no active step: ordinary
play meanwhile stays ordinary, except the item the run follows. Nothing here
invents an attribution: a historical decision with no Test Center evidence
is ``unknown``, never ``ordinary``.
"""
from __future__ import annotations

import json
import sqlite3
from collections import defaultdict

CONTAMINATION_VERSION = "10g2c-contamination-1"
CLASSES = ("ordinary", "test", "possibly_contaminated", "unknown")
REASON = {"test": "test_activity", "possibly_contaminated": "possible_test_contamination",
          "unknown": "test_attribution_unknown"}
TC_MIN_ADDON = (2, 11, 0)       # the Test Center exists from Price Broker 2.11.0
CARRY_DAYS = 7                  # units bought in a test are followed this long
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
    """Per run: its character, install, start, end (None if open) and the
    items its definition's prerequisites name."""
    out: dict[str, dict] = {}
    for rid, inst, char, started, state, updated, tsha in conn.execute(
            "SELECT run_id, install, character, started_at, state, updated_at, test_sha"
            " FROM tc_run"):
        items: set[int] = set()
        d = conn.execute("SELECT raw FROM tc_def WHERE test_sha=?", (tsha or "",)).fetchone()
        for line in (d[0] if d else "").split("\n"):
            f = line.split("\t")
            if f[0] == "P" and len(f) >= 5 and f[3] in ITEM_CHECKS and f[4]:
                first = f[4].split(",")[0]
                if first.isdigit():
                    items.add(int(first))
        end = updated if state in ("done", "expired", "abandoned") else None
        out[rid] = {"install": inst, "character": char, "from": started, "to": end,
                    "items": items}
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


def classify(conn: sqlite3.Connection, region: str) -> dict:
    """decision_id -> {class, reasons, version}; plus the evidence time used.
    Without Test Center tables every decision is unknown (fail closed)."""
    try:
        decisions = conn.execute(
            "SELECT decision_id, install, session, character, at, item_id, opportunity_id,"
            " addon_version FROM dj_decision WHERE region=?", (region,)).fetchall()
    except sqlite3.OperationalError:
        return {"version": CONTAMINATION_VERSION, "evidence_as_of": None, "by_decision": {},
                "counts": {}}
    has_tc = _has(conn, "tc_event") and _has(conn, "tc_file_state")
    intervals: dict[tuple, list] = defaultdict(list)
    runs: dict = {}
    buys: list = []
    imported: dict[str, int] = {}
    gap_sessions: set = set()
    as_of = None
    if has_tc:
        for iv in active_intervals(conn):
            intervals[(iv["install"], iv["session"])].append(iv)
        runs = _run_items(conn)
        buys = _test_buys(conn)
        for installs, last in conn.execute("SELECT installs, last_ok_at FROM tc_file_state"
                                           " WHERE last_ok_at IS NOT NULL AND section='ok'"):
            for inst in json.loads(installs or "[]"):
                imported[inst] = max(imported.get(inst, 0), int(last))
        from . import testcenter
        gap_sessions = {(g["install"], g["session"]) for g in testcenter.gaps(conn)}
        as_of = max(imported.values(), default=None)
    opened: dict[str, int] = {}
    try:
        for oid, at in conn.execute("SELECT opportunity_id, opened_at FROM dj_opportunity"
                                    " WHERE region=?", (region,)):
            opened[oid] = at
    except sqlite3.OperationalError:
        pass
    out: dict[str, dict] = {}
    counts: dict[str, int] = defaultdict(int)
    for did, inst, sess, char, at, item, opp, version in decisions:
        reasons: list[str] = []
        cls = "ordinary"
        here = intervals.get((inst, sess), [])
        if any(iv["from"] <= at and (iv["to"] is None or at <= iv["to"]) for iv in here):
            cls = "test"
            reasons.append("made during an active test step (same install and session)")
        if cls == "ordinary":
            v = _version(version)
            if not has_tc:
                reasons.append("no Test Center evidence in this database")
            elif v is None or v < TC_MIN_ADDON:
                reasons.append(f"addon {version or 'unknown'} has no Test Center: whether a"
                               " test was running cannot be known")
            elif imported.get(inst, 0) < at:
                reasons.append("the Test Center evidence of this install was not imported"
                               " after the decision")
            elif (inst, sess) in gap_sessions:
                reasons.append("Test Center records are missing in the decision's session")
            if reasons:
                cls = "unknown"
        if cls == "ordinary":
            oat = opened.get(opp or "")
            if oat is not None and any(iv["from"] <= oat and (iv["to"] is None
                                                              or oat <= iv["to"])
                                       for iv in intervals.get((inst, sess), [])):
                reasons.append("its opportunity was opened during an active test step")
            for rid, r in runs.items():
                if r["install"] == inst and r["character"] == char and item in r["items"] \
                        and r["from"] <= at and (r["to"] is None or at <= r["to"]):
                    reasons.append(f"its item is followed by run {rid}")
            for bchar, bitem, bat in buys:
                if bchar == char and bitem == item and bat <= at <= bat + CARRY_DAYS * 86400:
                    reasons.append("units of its item were bought during a test")
            if reasons:
                cls = "possibly_contaminated"
        counts[cls] += 1
        out[did] = {"class": cls, "reasons": reasons, "version": CONTAMINATION_VERSION}
    return {"version": CONTAMINATION_VERSION, "evidence_as_of": as_of, "by_decision": out,
            "counts": dict(counts)}
