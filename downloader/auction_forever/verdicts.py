"""10G.2-C: the six separate dimensions of a Test Center run (docs/audit/27
§17.7; report docs/audit/32).

  execution            not run, running, paused, waiting, interrupted,
                       expired, abandoned, done (steps done: never a verdict)
  evidence             complete / incomplete (with the gaps) / lost, judged
                       against the run's required assertions
  technical            pass / fail / inconclusive / not_applicable, per
                       required assertion (with its version) and overall
  observation          as_expected / not_as_expected / unsure / none
  review               independent review recorded against the exact package
                       identity (none / approved / changes_requested /
                       rejected); earlier packages' reviews are kept, never
                       carried over
  acceptance           Product Owner: none / accepted /
                       accepted_with_known_failure / rejected / not_applicable

A summary label is derived for display only. **Passed** needs a technical
pass (or, for a visual test, the player's "as expected"), complete
evidence, an approved independent review AND the Product Owner's acceptance,
both of the current package. A technical fail stays a fail: acceptance can
only be "accepted with known failure". Nothing here records a review or an
acceptance by itself: ``review_args`` and ``acceptance_args`` only validate
what the Product Owner enters in the Validation Center (Claude never records
them).
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from pathlib import Path

from . import assertions, testhistory

VERDICT_VERSION = "10g2c-1"
EXECUTION = {"running": "running", "paused": "paused", "waiting_event": "waiting",
             "waiting_maturity": "waiting", "interrupted": "interrupted", "done": "done",
             "expired": "expired", "abandoned": "abandoned"}
VISUAL = ("manual_visual",)
REVIEW_FINDINGS = ("approved", "changes_requested", "rejected")
ACCEPTANCE = ("accepted", "accepted_with_known_failure", "rejected", "not_applicable")
# Deviations a test provokes on purpose (its assertions are about them): a
# deliberate interruption is not an accident.
EXPECTED_DEVIATIONS = {
    "tc.interrupted_after_unallowed_reload": {"reload_not_allowed", "resumed_after_interruption"},
    "tc.capture_restored": {"reload_not_allowed", "resumed_after_interruption"},
}
TYPE_DEVIATIONS = {"across_characters": {"other_character"}}
GAME_ROWS = 30          # runs sent to the game in Data.lua (newest)

REVIEW_SQL = ("INSERT INTO tc_review (package_sha, recorded_at, run_id, reviewer, source, finding,"
              " note) VALUES (?, ?, ?, ?, ?, ?, ?)")
ACCEPTANCE_SQL = ("INSERT INTO tc_acceptance (package_sha, recorded_at, run_id, decision, reason,"
                  " scope, limitation) VALUES (?, ?, ?, ?, ?, ?, ?)")


def canonical(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      default=str)


def evidence_fingerprint(conn: sqlite3.Connection, run_id: str, results: list[dict],
                         inputs: dict | None = None) -> str:
    """Identity of what a package of this run would contain (review P0-106):
    every input the assertion engine read (each query with its exact rows:
    the run's records, its definition, journal, ledger, post log, receipt
    and file state rows), the run's revisions and conflicts, the engine and
    verdict versions and the COMPLETE assertion output (coverage and
    evidence references included). Any material change makes a new
    package, and a review or an acceptance of an earlier one is not carried
    over."""
    h = hashlib.sha256()
    for part in (
            inputs or {},
            conn.execute("SELECT install, session, seq, raw_sha256 FROM tc_event WHERE run_id=?"
                         " ORDER BY session, seq", (run_id,)).fetchall(),
            conn.execute("SELECT rev, raw_sha256 FROM tc_run_rev WHERE run_id=? ORDER BY rev",
                         (run_id,)).fetchall(),
            conn.execute("SELECT d.raw FROM tc_def d JOIN tc_run r ON r.test_sha=d.test_sha"
                         " WHERE r.run_id=?", (run_id,)).fetchall(),
            conn.execute("SELECT part, key, other_sha256 FROM tc_conflict WHERE run_id=? ORDER"
                         " BY 1, 2, 3", (run_id,)).fetchall(),
            [assertions.ENGINE_VERSION, VERDICT_VERSION],
            results):
        h.update(canonical(part).encode("utf-8"))
    return h.hexdigest()


def evidence_root(conn: sqlite3.Connection) -> Path | None:
    """Where the app keeps evidence packages: ``evidence`` next to the main
    database file (None for an in-memory database)."""
    for _seq, name, path in conn.execute("PRAGMA database_list"):
        if name == "main":
            return Path(path).parent / "evidence" if path else None
    return None


def _execution(state: str | None) -> str:
    return EXECUTION.get(state or "", "not_run")


ANSWER_CODE = {"as expected": "a", "not as expected": "n", "unsure": "u"}


def _observation(answers: str, questions: list[str], records: list | None = None) -> dict:
    """The player's answers to the questions of the exact definition (review
    P1-107). Every question of a definition is required (the catalog has no
    optional question); an answer counts only when its index names one of
    those questions, its code is a/n/u, it is given once, and the game's
    observation record for it carries the same question text and answer.
    A test without questions has no observation (none is manufactured)."""
    n = len(questions)
    if n == 0:
        return {"value": "not_required", "note": "the test asks no question", "required": 0}
    codes: dict[str, str] = {}
    invalid: list[str] = []
    seen: set[str] = set()
    for part in (answers or "").split(","):
        if not part:
            continue
        i, _, c = part.partition("=")
        if not i.isdigit() or not 1 <= int(i) <= n or c not in ("a", "n", "u"):
            invalid.append(f"answer {part!r} names no question of the definition")
        elif i in seen:
            # a question answered more than once counts for nothing (review B2)
            if i in codes:
                invalid.append(f"question {i} answered more than once")
                codes.pop(i)
        else:
            seen.add(i)
            codes[i] = c
    if records is not None:
        for i in list(codes):
            recs = [r for r in records if r.v(0) == i]
            q = questions[int(i) - 1]
            if not recs:
                invalid.append(f"question {i}: no observation record in the evidence")
                codes.pop(i)
            elif recs[-1].v(2) not in (None, q) or ANSWER_CODE.get(recs[-1].v(1) or "") \
                    != codes[i]:
                invalid.append(f"question {i}: the observation record does not match the"
                               " question or the answer")
                codes.pop(i)
    vals = list(codes.values())
    missing = [str(i) for i in range(1, n + 1) if str(i) not in codes]
    if "n" in vals:
        value = "not_as_expected"
    elif not codes:
        value = "missing"
    elif "u" in vals:
        value = "unsure"
    elif missing:
        value = "missing"
    else:
        value = "as_expected"
    note = f"{len(codes)} of {n} required answer(s) valid" + (
        f", missing: {', '.join(missing)}" if missing else "")
    return {"value": value, "note": note, "answers": codes, "required": n,
            "missing": missing, "invalid": invalid}


def _technical(test_type: str | None, results: list[dict], execution: str,
               deviations: list[str], required: list[str]) -> dict:
    if test_type in VISUAL or not required:
        return {"value": "not_applicable",
                "note": "visual or manual test: never a technical pass; player observation and"
                        " Product Owner acceptance decide"}
    statuses = [r["status"] for r in results]
    reasons: list[str] = []
    if "fail" in statuses:
        value = "fail"
    elif "inconclusive" in statuses:
        value = "inconclusive"
    elif all(s == "not_applicable" for s in statuses):
        value = "not_applicable"
    else:
        value = "pass"
    if value == "pass" and execution != "done":
        value = "inconclusive"
        reasons.append(f"execution is {execution}, not done")
    allowed = set().union(*(EXPECTED_DEVIATIONS.get(a, set()) for a in required),
                          TYPE_DEVIATIONS.get(test_type or "", set()))
    unexpected = [d for d in deviations if d not in allowed]
    if value == "pass" and unexpected:
        value = "inconclusive"
        reasons.append("procedural deviation(s) the test does not expect: "
                       + ", ".join(sorted(set(unexpected))))
    return {"value": value, "reasons": reasons,
            "deliberate_deviations": sorted(set(deviations) & allowed),
            "unexpected_deviations": sorted(set(unexpected))}


def _evidence(ev: dict, results: list[dict], lost: int) -> dict:
    gaps = [p for k in ("missing_capture_windows", "missing_control_records", "missing_records",
                        "contradictions", "run_end") for p in ev["classes"].get(k, [])]
    for r in results:
        cov = r.get("coverage") or {}
        if cov.get("required") and not cov.get("established"):
            gaps += [f"{r['id']}: {m}" for m in cov.get("missing", [])]
    vals = ev.get("values_unavailable") or {}
    if vals.get("records_with_flags"):
        gaps.append(f"{vals['records_with_flags']} record(s) with values cut, unsupported or"
                    " dropped")
    if ev.get("state") is None:
        return {"value": "lost", "gaps": ["run not stored"]}
    if lost or ev["classes"].get("missing_records"):
        return {"value": "lost", "gaps": list(dict.fromkeys(gaps))}
    return {"value": "incomplete" if gaps else "complete", "gaps": list(dict.fromkeys(gaps)),
            "note": "complete for the run's required assertions" if not gaps else ""}


def packages(conn: sqlite3.Connection, run_id: str) -> list[dict]:
    try:
        rows = conn.execute("SELECT package_sha, run_rev, created_at, folder, engine, supersedes,"
                            " technical, manifest FROM tc_package WHERE run_id=? ORDER BY"
                            " created_at, package_sha", (run_id,)).fetchall()
    except sqlite3.OperationalError:
        return []
    keys = ("package_sha", "run_rev", "created_at", "folder", "engine", "supersedes",
            "technical", "manifest")
    return [dict(zip(keys, r)) for r in rows]


def _decisions(conn, table: str, cols: str, package_sha: str) -> list[tuple]:
    try:
        return conn.execute(f"SELECT {cols} FROM {table} WHERE package_sha=? ORDER BY"
                            " recorded_at", (package_sha,)).fetchall()
    except sqlite3.OperationalError:
        return []


def run_verdict(conn: sqlite3.Connection, region: str, run_id: str,
                installed_version: str | None = None) -> dict:
    """The six dimensions of one run, its versions and its derived label."""
    ctx = assertions.context(conn, region, run_id)
    if ctx is None:
        return {"run_id": run_id, "available": False}
    run = ctx.run
    results = assertions.evaluate_ctx(ctx)
    inputs = ctx.src.log
    execution = _execution(run["state"])
    deviations = list(ctx.evidence.get("deviations") or [])
    starts = ctx.of("run_start")
    addon_version = starts[0].v(7) if starts else None
    definition = conn.execute("SELECT raw FROM tc_def WHERE test_sha=?",
                              (run["test_sha"] or "",)).fetchone()
    test_type = assertions.parse_definition(definition[0]).get("type") if definition else None
    technical = _technical(test_type, results, execution, deviations, ctx.required)
    evidence = _evidence(ctx.evidence, results, int(run.get("lost") or 0))
    observation = _observation(run.get("answers") or "", list(ctx.observations),
                               ctx.of("observation"))
    fp = evidence_fingerprint(conn, run_id, results, inputs)
    pkgs = packages(conn, run_id)
    current = pkgs[-1] if pkgs else None
    current_ok = bool(current and json.loads(current["manifest"]).get("evidence_fingerprint")
                      == fp)
    # review P0-106: a recorded acceptance stands on a package whose folder
    # is verified now; a missing, damaged or unverifiable folder is not
    integrity = "none"
    integrity_problems: list[str] = []
    if current is not None:
        root = evidence_root(conn)
        if root is None:
            integrity = "not_verified"
            integrity_problems = ["the evidence folder is not known (database in memory)"]
        else:
            from . import evidencepkg
            integrity_problems = evidencepkg.verify(root / current["folder"],
                                                    current["package_sha"])
            integrity = "damaged" if integrity_problems else "verified"
    review: dict = {"value": "none"}
    acceptance: dict = {"value": "none"}
    earlier: list[dict] = []
    for p in pkgs:
        revs = _decisions(conn, "tc_review", "recorded_at, reviewer, source, finding, note",
                          p["package_sha"])
        accs = _decisions(conn, "tc_acceptance", "recorded_at, decision, reason, scope,"
                          " limitation", p["package_sha"])
        if p is current and current_ok:
            if revs:
                at, who, src, finding, note = revs[-1]
                review = {"value": finding, "reviewer": who, "source": src, "at": at,
                          "note": note, "package": p["package_sha"]}
            if accs:
                at, decision, reason, ascope, limitation = accs[-1]
                acceptance = {"value": decision, "reason": reason, "scope": ascope,
                              "limitation": limitation, "at": at, "package": p["package_sha"]}
        elif revs or accs:
            earlier.append({"package": p["package_sha"], "reviews": len(revs),
                            "acceptances": len(accs),
                            "note": "recorded on an earlier evidence package: kept, not carried"
                                    " over"})
    tv, ov = technical["value"], observation["value"]
    review_required = (tv == "fail" and ov == "as_expected") or (
        tv == "pass" and ov == "not_as_expected")
    visual = tv == "not_applicable" and (test_type in VISUAL or not ctx.required)
    passed = (current_ok and integrity == "verified" and review["value"] == "approved"
              and acceptance["value"] == "accepted"
              and evidence["value"] == "complete" and execution == "done"
              and (tv == "pass" or (visual and ov == "as_expected"))
              and ov in ("as_expected", "not_required") and not review_required)
    # review P1-107: an acceptance is of the release the run was made on
    scope = "current"
    if not installed_version:
        scope = (f"the installed release is not known: the run was made on Price Broker"
                 f" {addon_version or 'unknown'}")
    elif not same_release(addon_version, installed_version):
        scope = (f"historical for the installed release (run on Price Broker"
                 f" {addon_version or 'unknown'}, installed {installed_version})")
    hist = [r for r in testhistory.rows(conn) if r["test_id"] == run["test_id"]] \
        if _has(conn, "test_result_hist") else []
    label = summary_label(execution, tv, ov, evidence["value"], review["value"],
                          acceptance["value"], passed, visual, current, current_ok,
                          review_required, integrity)
    return {
        "run_id": run_id, "available": True, "test_id": run["test_id"],
        "test_version": run["test_version"], "definition_sha": run["test_sha"],
        "catalog_sha": run["catalog_sha"], "run_rev": run["rev"],
        "versions": {"addon": addon_version, "engine": assertions.ENGINE_VERSION,
                     "verdict": VERDICT_VERSION,
                     "assertions": {r["id"]: r["version"] for r in results},
                     "data_generated_at": run.get("data_generated_at"), "scope": scope},
        "execution": {"value": execution, "state": run["state"],
                      "note": "steps done (not a verdict)" if execution == "done" else ""},
        "evidence": evidence, "technical": {**technical, "assertions": results},
        "observation": observation, "review": review, "acceptance": acceptance,
        "earlier_decisions": earlier, "review_required": review_required,
        "inputs": inputs,
        "package": {"current": current["package_sha"] if current else None,
                    "matches_evidence": current_ok, "evidence_fingerprint": fp,
                    "integrity": integrity, "integrity_problems": integrity_problems,
                    "count": len(pkgs)},
        "historical": [{"session": r["session"], "result": r["result"],
                        "provenance": r["provenance"], "addon_version": r["addon_version"]}
                       for r in hist],
        "passed": passed, "passed_for_installed": passed and scope == "current",
        "label": label if not passed or scope == "current" else
        f"Passed on Price Broker {addon_version or 'unknown'} ("
        + ("installed release not known)" if not installed_version
           else f"not the installed release {installed_version})"),
        "next_action": next_action(execution, tv, ov, evidence["value"], review["value"],
                                   acceptance["value"], passed, visual, current, current_ok,
                                   review_required, integrity)}


def _release(text) -> tuple | None:
    import re
    m = re.match(r"^\s*v?(\d+(?:\.\d+)*)", str(text or ""))
    return tuple(int(x) for x in m.group(1).split(".")) if m else None


def same_release(run_version, installed) -> bool:
    """Exact release comparison by parsed components (2.11.10 is not
    2.11.1; 2.11 equals 2.11.0); an unparsable version is the same only when
    the texts are equal (review B3)."""
    a, b = _release(run_version), _release(installed)
    if a is None or b is None:
        return bool(run_version) and str(run_version).strip() == str(installed).strip()
    n = max(len(a), len(b))
    return a + (0,) * (n - len(a)) == b + (0,) * (n - len(b))


def next_action(execution, tv, ov, evidence, review, acceptance, passed, visual, current,
                current_ok, review_required, integrity) -> str:
    """The one thing that moves the run on (C1: the next required action)."""
    if passed:
        return "none"
    if execution in ("running", "paused", "waiting"):
        return "finish the run in the game"
    if execution != "done":
        return "run the test again (this run did not finish)"
    if tv in ("fail", "inconclusive") and not (tv == "fail" and acceptance != "none"):
        return ("fix the failure or record a decision" if tv == "fail"
                else "complete the evidence or the procedure and run again")
    if ov in ("missing", "unsure") and not visual:
        return "answer the test's questions in the game"
    if visual and ov != "as_expected":
        return "answer the test's questions in the game" if ov in ("missing", "unsure") \
            else "record a decision (the player saw a problem)"
    if evidence != "complete":
        return "complete the evidence and run again"
    if current is None or not current_ok:
        return "build the evidence package"
    if integrity != "verified":
        return "build the evidence package again (the folder does not verify)"
    if review == "none" or review_required:
        return "record the independent review"
    if review != "approved":
        return "address the review"
    if acceptance == "none":
        return "record the Product Owner's decision"
    return "none (decision recorded)"


def _has(conn, table: str) -> bool:
    try:
        conn.execute(f"SELECT 1 FROM {table} LIMIT 1")
        return True
    except sqlite3.OperationalError:
        return False


def summary_label(execution, tv, ov, evidence, review, acceptance, passed, visual, current,
                  current_ok, review_required, integrity="verified") -> str:
    """Display only (27 §17.7): never stored as a result."""
    if passed:
        return "Passed"
    if current_ok and integrity != "verified" and acceptance != "none":
        return (f"Acceptance recorded, but the evidence package is {integrity.replace('_', ' ')}:"
                " not Passed")
    if acceptance == "accepted_with_known_failure" and current_ok:
        return "Accepted with known failure (technical fail)"
    if review_required:
        return "Review required: the player's observation and the technical result disagree"
    if execution != "done":
        return f"Not finished (execution: {execution})"
    if tv == "fail":
        return "Technically failed"
    if tv == "inconclusive":
        return "Inconclusive: evidence or assertion missing"
    if visual:
        if ov != "as_expected":
            return "Visual test: player observation " + ov.replace("_", " ")
        stage = "awaiting Product Owner acceptance"
    elif tv == "pass":
        if ov in ("missing", "unsure"):
            return f"Technically passed — awaiting the player's observation ({ov})"
        stage = "awaiting Product Owner acceptance"
    else:
        return "Not applicable"
    if evidence != "complete":
        return f"Evidence {evidence}"
    if current is None or not current_ok:
        stage = "evidence package to build"
    elif review != "approved":
        stage = "awaiting independent review"
    elif acceptance == "rejected":
        stage = "rejected by the Product Owner"
    prefix = "Visual test: as expected" if visual else "Technically passed"
    return f"{prefix} — {stage}"


# -- what the Product Owner records (validated; written by the GUI's store) -------------

def _package(conn, package_sha: str):
    row = conn.execute("SELECT run_id, technical FROM tc_package WHERE package_sha=?",
                       (package_sha,)).fetchone()
    if row is None:
        raise ValueError("no such evidence package")
    return row


def review_args(conn: sqlite3.Connection, package_sha: str, reviewer: str, source: str,
                finding: str, note: str = "", now: int | None = None) -> tuple:
    """REVIEW_SQL arguments for an independent review the Product Owner
    records with its source; refuses an empty reviewer or source."""
    run_id, _tech = _package(conn, package_sha)
    if finding not in REVIEW_FINDINGS:
        raise ValueError(f"finding must be one of {', '.join(REVIEW_FINDINGS)}")
    if not reviewer.strip() or not source.strip():
        raise ValueError("the reviewer and the source of the review are required")
    return (package_sha, int(time.time() if now is None else now), run_id, reviewer.strip(),
            source.strip(), finding, note.strip() or None)


def acceptance_args(conn: sqlite3.Connection, package_sha: str, decision: str,
                    reason: str = "", now: int | None = None, scope: str = "",
                    limitation: str = "") -> tuple:
    """ACCEPTANCE_SQL arguments: the Product Owner's actual decision (C3). A
    technical fail is never accepted as passed: 'accepted with known
    failure' is an explicit exception that needs a reason, its scope and the
    limitation accepted; not applicable needs a reason and is never Passed."""
    run_id, tech = _package(conn, package_sha)
    if decision not in ACCEPTANCE:
        raise ValueError(f"decision must be one of {', '.join(ACCEPTANCE)}")
    if decision == "accepted" and tech == "fail":
        raise ValueError("a technical fail cannot be accepted as passed: use 'accepted with"
                         " known failure' and give the reason, scope and limitation")
    if decision == "accepted_with_known_failure":
        if tech != "fail":
            raise ValueError("'accepted with known failure' is only for a technical fail")
        if not (reason.strip() and scope.strip() and limitation.strip()):
            raise ValueError("a known failure needs a reason, its scope and the limitation"
                             " accepted")
    if decision == "not_applicable" and not reason.strip():
        raise ValueError("a reason is required")
    return (package_sha, int(time.time() if now is None else now), run_id, decision,
            reason.strip() or None, scope.strip() or None, limitation.strip() or None)


# -- views ------------------------------------------------------------------------------

def summary(conn: sqlite3.Connection, region: str, installed_version: str | None = None,
            limit: int = 100) -> dict:
    try:
        ids = [r for (r,) in conn.execute("SELECT run_id FROM tc_run ORDER BY started_at DESC"
                                          " LIMIT ?", (limit,))]
    except sqlite3.OperationalError:
        return {"available": False}
    runs = [run_verdict(conn, region, rid, installed_version) for rid in ids]
    return {"available": True, "engine": assertions.ENGINE_VERSION, "runs": runs,
            "note": "Six separate dimensions. Completing the steps is execution only; Passed"
                    " needs a technical pass (or the player's observation for a visual test),"
                    " complete evidence, an approved independent review and the Product"
                    " Owner's acceptance of the same evidence package."}


_SHORT = {"pass": "P", "fail": "F", "inconclusive": "I", "not_applicable": "N"}


GAME_FIELDS = ("label", "execution", "evidence", "technical", "observation", "review",
               "acceptance", "package", "assertions", "test", "title", "rev", "addon",
               "pkgstate", "next")


def for_game(conn: sqlite3.Connection, region: str, now: int | None = None) -> dict:
    """Data.lua ``verdicts`` (v 2): what the app concluded about the newest
    runs, shown read-only in the game (TestVerdicts.lua). One packed string
    per run (one Lua constant), GAME_FIELDS joined by "|": the six
    dimensions, the package (12), the assertions (id=code;...), the test's
    code and title, the run revision evaluated and the addon version it ran
    on (the game marks a result stale when its run changed since, or made on
    another release), the package state and the next action (C4)."""
    try:
        ids = [r for (r,) in conn.execute("SELECT run_id FROM tc_run ORDER BY started_at DESC"
                                          " LIMIT ?", (GAME_ROWS,))]
    except sqlite3.OperationalError:
        return {}
    if not ids:
        return {}
    out = {}
    for rid in ids:
        v = run_verdict(conn, region, rid)
        if not v.get("available"):
            continue
        pkg = v["package"]
        pstate = "none" if not pkg["current"] else (
            "outdated" if not pkg["matches_evidence"] else pkg["integrity"])
        title = ""
        d = conn.execute("SELECT raw FROM tc_def WHERE test_sha=?",
                         (v["definition_sha"] or "",)).fetchone()
        for line in (d[0] if d else "").split("\n"):
            f = line.split("\t")
            if f[0] == "T" and len(f) >= 14:
                title = f[13]
        parts = [v["label"], v["execution"]["value"], v["evidence"]["value"],
                 v["technical"]["value"], v["observation"]["value"], v["review"]["value"],
                 v["acceptance"]["value"], (pkg["current"] or "")[:12],
                 ";".join(f"{a['id']}={_SHORT[a['status']]}"
                          for a in v["technical"]["assertions"]),
                 v["test_id"], title, str(v["run_rev"]), v["versions"]["addon"] or "",
                 pstate, v["next_action"]]
        out[rid] = "|".join(str(p).replace("|", "/") for p in parts)
    return {"v": 2, "engine": assertions.ENGINE_VERSION,
            "at": int(time.time() if now is None else now), "runs": out}


def verdicts_lua(d: dict) -> list[str]:
    if not d:
        return []

    def s(v) -> str:
        return json.dumps(str(v), ensure_ascii=False)
    lines = [f"  verdicts = {{ v = {int(d['v'])}, engine = {s(d['engine'])}, at = {int(d['at'])},",
             "    runs = {"]
    lines += [f"      [{s(k)}] = {s(v)}," for k, v in sorted(d["runs"].items())]
    lines += ["    },", "  },"]
    return lines

