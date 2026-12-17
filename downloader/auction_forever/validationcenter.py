"""Validation Center (10G.2-A skeleton, docs/audit/27 §9 and §17.9): one
read-only view of what the existing engines already know. It computes no
metric of its own: every number comes from evidence.py, testhistory.py,
decisionjournal.coverage, readiness10g and the installed addon versions.

The first view answers, as far as 10G.2-A can (the Test Center comes in
10G.2-B, verdicts and reviews in 10G.2-C):
  * which tests already have results, and how they were recorded;
  * how much evidence the app has imported, and what may have been lost;
  * the Decision Journal's coverage (operational acceptance criterion);
  * the readiness gate, computed on demand, never merged into one score
    with operational acceptance or experiment progress.
"""

from __future__ import annotations

import hashlib
import sqlite3
import time
from collections import Counter

from . import __version__, evidence, testhistory

WEEK = 7 * 86400

# Shown in the page: what each area is not (review §10.5: never one percentage).
SECTIONS = ("Summary", "In-game tests", "Evidence", "Journal coverage", "Readiness gate",
            "Versions")


def tests_section(conn: sqlite3.Connection, installed: str | None = None) -> dict:
    """The historical results per test, every attempt kept (P1-94): the
    latest attempt never hides an earlier conclusive result, and no result is
    an acceptance. `installed`: the installed Price Broker version, when known."""
    rows = testhistory.rows(conn)
    by_test: dict = {}
    for r in rows:  # oldest first
        by_test.setdefault(r["test_id"], {"attempts": []})["attempts"].append(r)
    for t in by_test.values():
        att = t["attempts"]
        t["latest_attempt"] = att[-1]
        conclusive = [r for r in att if r["result"] in testhistory.CONCLUSIVE]
        t["latest_conclusive"] = conclusive[-1] if conclusive else None
        why = []
        if t["latest_conclusive"] is None:
            why.append(f"no conclusive result (latest: {att[-1]['result']})")
        for r in att:
            if r.get("coverage") not in (None, "full"):
                why.append(f"{r['session']}: coverage {r['coverage']}")
            if r.get("followup"):
                why.append(f"{r['session']}: {r['followup']}")
        if installed and not any(installed in (r.get("addon_version") or "") for r in att):
            why.append(f"no result recorded for the installed Price Broker {installed}")
        t["needs_verification"] = list(dict.fromkeys(why))
        t["current_acceptance"] = None  # recorded only by delivery C, never here
    counts = Counter(t["latest_attempt"]["result"] for t in by_test.values())
    return {"historical": rows, "by_test": by_test, "latest_counts": dict(counts),
            "installed_version": installed,
            "note": "project reference data recorded before the Test Center, the same in every"
                    " database: not tests run on this installation; no run id, no evidence"
                    " package; no independent review or acceptance is recorded by the app,"
                    " and a historical pass or N/A is not a current acceptance"}


def journal_section(conn: sqlite3.Connection, region: str, now: int) -> dict:
    from . import decisionjournal
    week = decisionjournal.coverage(conn, region, now - WEEK, now)
    return {"last_7_days": week,
            "criterion": "operational acceptance (docs/audit/15): >= 95 % of eligible posts"
                         " linked over 7 days and 0 unexplained gaps; zero gaps does not prove"
                         " that nothing was lost"}


def versions_section(addons_path: str) -> dict:
    from . import addonupdate
    out: dict[str, str | None] = {"app": __version__}
    for addon in ("PriceBrokerForever", "AuctionForeverScanner"):
        try:
            out[addon] = addonupdate.installed_version(addons_path, addon) if addons_path \
                else None
        except Exception:  # a missing folder is shown as unknown
            out[addon] = None
    return out


def evidence_state(ev: dict) -> str:
    """unavailable (no tables), not_imported (no saved file processed yet),
    failed (a file's evidence import failed or gave up) or imported."""
    if not ev.get("available"):
        return "unavailable"
    files = ev.get("files") or []
    if not files:
        return "not_imported"
    if any(f["status"] != "ok" or f.get("read_error") for f in files):
        return "failed"
    return "imported"


def evidence_problems(ev: dict) -> list[str]:
    out = []
    for f in ev.get("files") or []:
        if f.get("read_error"):
            last = (f"the evidence shown is from the last successful import"
                    f" ({_t(f['last_ok_at'])}), not verified from the current file"
                    if f.get("last_ok_at") else "no successful import of it yet")
            out.append(f"Saved file {f['path']} could not be read at {_t(f['read_error_at'])}:"
                       f" {f['read_error']}; {last}")
        if f["status"] not in ("ok", "never"):
            out.append(f"Evidence import {f['status']} for {f['path']} (attempt {f['attempts']}):"
                       f" {f['error']}" + (f"; last successful import {_t(f['last_ok_at'])}"
                                           if f.get("last_ok_at") else ""))
    for i in ev.get("imports") or []:
        for key, what in (("malformed", "malformed row(s)"),
                          ("collisions", "possible content collision(s)"),
                          ("holes", "missing array position(s)"),
                          ("imports_with_possible_loss", "observation(s) with a possible loss"),
                          ("imports_ring_unavailable", "file(s) without a readable ring")):
            if i.get(key):
                out.append(f"Trace {i['ring']} ({i['source']}): {i[key]} {what}")
    for p in (ev.get("problems") or [])[:5]:
        out.append(f"Trace {p['ring']} ({p['source']}) {_t(p['imported_at'])}: {p['continuity']}"
                   f" ({p['detail']})" + (f"; {'; '.join(p['anomalies'])}" if p['anomalies']
                                          else ""))
    return out


def data_stamp(conn: sqlite3.Connection, region: str) -> str:
    """A cheap fingerprint of the data the readiness gate and this page read:
    row counts and last row ids of their tables, and the import status. A
    readiness result whose stamp differs from the current one is stale. It
    sees new and removed rows; an edit in place that keeps the counts may not
    be seen (the result always shows when it was computed)."""
    parts = [region]
    for table in ("my_posts", "dj_decision", "dj_execution", "my_auction_results", "rec_journal",
                  "snapshots", "ev_trace_import", "ev_file_state", "test_result_hist"):
        try:
            parts.append(str(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()))
        except sqlite3.Error:
            parts.append("-")
        try:
            parts.append(str(conn.execute(f"SELECT MAX(rowid) FROM {table}").fetchone()))
        except sqlite3.Error:
            parts.append("-")
    try:
        parts.append(str(conn.execute("SELECT value FROM meta WHERE key IN"
                                      " ('broker_file_status', 'kpis_v2_computed_at')"
                                      " ORDER BY key").fetchall()))
    except sqlite3.Error:
        parts.append("-")
    return hashlib.sha256("\x1f".join(parts).encode()).hexdigest()[:16]


def summary(conn: sqlite3.Connection, region: str, addons_path: str = "",
            now: int | None = None) -> dict:
    """Everything the page shows except the readiness gate (on demand)."""
    now = int(time.time() if now is None else now)
    versions = versions_section(addons_path)
    tests = tests_section(conn, versions.get("PriceBrokerForever"))
    ev = evidence.summary(conn)
    state = evidence_state(ev)
    try:
        journal = journal_section(conn, region, now)
    except Exception as exc:  # shown as unavailable, never as zero
        journal = {"error": str(exc), "last_7_days": None}
    problems = evidence_problems(ev)
    cov = journal.get("last_7_days") or {}
    if cov.get("unexplained_gaps"):
        problems.append(f"Decision Journal: {cov['unexplained_gaps']} unexplained gap(s) in"
                        " the last 7 days")
    if cov.get("conflicts_unresolved"):
        problems.append(f"Decision Journal: {cov['conflicts_unresolved']} unresolved"
                        " conflict(s)")
    if journal.get("error"):
        problems.append(f"Decision Journal coverage unavailable: {journal['error']}")
    try:
        from . import testcenter
        guided = testcenter.summary(conn)
    except Exception as exc:  # shown as unavailable, never as zero
        guided = {"available": False, "error": str(exc)}
    if guided.get("available"):
        if guided["gaps"]:
            problems.append(f"Test Center: {len(guided['gaps'])} session(s) with missing"
                            " evidence records")
        if guided["conflicts"]:
            problems.append(f"Test Center: {guided['conflicts']} conflicting record(s), kept"
                            " apart and not acknowledged")
        if guided["rejected"]:
            problems.append(f"Test Center: {guided['rejected']} unreadable record(s)")
    pending = sorted(t for t, r in tests["by_test"].items() if r["needs_verification"])
    verdict_view = verdicts_section(conn, region, versions.get("PriceBrokerForever"))
    return {"generated_at": now, "region": region, "data_stamp": data_stamp(conn, region),
            "evidence_state": state, "problems": problems,
            "tests_needing_verification": pending, "tests": tests, "evidence": ev,
            "test_center": guided, "verdicts": verdict_view,
            "journal": journal, "versions": versions,
            "readiness": {"computed": False,
                          "note": "computed on demand (about 15 s on a copy of the real data)"}}


def readiness(conn: sqlite3.Connection, region: str, now: int | None = None) -> dict:
    """The readiness gate on the live database, for display. It is NOT the
    reproducible run (readiness10g.run on a backup, with fingerprints and the
    temporal preflight); its provenance says so, and the preflight it lacks
    keeps the evaluation fail-closed."""
    from . import readiness10g, validationbaseline
    now = int(time.time() if now is None else now)
    times = validationbaseline.times_of(now)
    prov = {"source": "live database (display only, not the reproducible backup run)"}
    stamp = data_stamp(conn, region)
    rep = readiness10g.compute(conn, region, times, prov)
    return {"computed": True, "computed_at": now, "region": region, "data_stamp": stamp,
            "track_status": rep["track_status"],
            "cohorts": rep["cohorts"],
            "project_status": rep["evaluation"].get("project_status"),
            "global_reasons": rep["evaluation"].get("global_reasons"),
            "manifest_level": (rep["evaluation"].get("manifest") or {}).get("level"),
            "gate": rep["gate"],
            "report_sha256": rep["header"]["report_sha256"],
            "note": prov["source"]}


def _t(ts) -> str:
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts)) if ts else "-"


def readiness_state(s: dict) -> str:
    """not_computed, failed, other_region, stale (a change was detected since)
    or no_change_detected. The lightweight data stamp can miss edits in place:
    no detected change is not a verified identity of the input."""
    r = s.get("readiness") or {}
    if r.get("error"):
        return "failed"
    if not r.get("computed"):
        return "not_computed"
    if r.get("region") != s.get("region"):
        return "other_region"
    if r.get("data_stamp") != s.get("data_stamp"):
        return "stale"
    return "no_change_detected"


EVIDENCE_STATE_TEXT = {
    "unavailable": "Evidence unavailable: this database has no evidence tables (older"
                   " version).",
    "not_imported": "No evidence imported yet: no Price Broker saved file has been processed"
                    " by this version (after a /reload or logout it is).",
    "failed": "The evidence import failed for at least one saved file (see below).",
    "imported": "Evidence imported from every saved file found.",
}


def render_html(s: dict) -> str:
    """The page body as simple HTML (one section per area, never one score)."""
    from html import escape as e

    state = s.get("evidence_state", "unavailable")
    out = [f"<p><i>Read-only view of region {e(str(s.get('region')))}, generated"
           f" {e(_t(s.get('generated_at')))}. Readiness, operational acceptance and experiment"
           " progress are shown apart, never as one percentage.</i></p>", "<h3>Summary</h3>",
           f"<p>{e(EVIDENCE_STATE_TEXT.get(state, state))}</p>"]
    if s.get("problems"):
        out.append("<ul>" + "".join(f"<li>{e(p)}</li>" for p in s["problems"]) + "</ul>")
    elif state == "imported":
        out.append("<p>No evidence problem found by the import. This does not mean the"
                   " evidence is complete.</p>")
    need = s.get("tests_needing_verification") or []
    out.append(f"<p>Tests that still need operational verification: {len(need)}"
               + (f" ({e(', '.join(need))})" if need else "") + ". Historical results are"
               " not acceptances; runs of the Test Center have their verdicts under Test"
               " verdicts.</p>")
    tests = s.get("tests") or {}
    out.append("<h3>In-game tests: project reference data (not run on this installation)</h3>"
               f"<p><i>{e(tests.get('note', ''))}</i></p>")
    by_test = tests.get("by_test") or {}
    if by_test:
        out.append("<table border='0' cellspacing='0' cellpadding='3'><tr><th>Test</th>"
                   "<th>Session</th><th>Date</th><th>Version</th><th>Recorded result</th>"
                   "<th>Coverage</th><th>Provenance</th><th>Evidence</th></tr>")
        for r in tests.get("historical") or []:
            out.append("<tr>" + "".join(f"<td>{e(str(r.get(k) or '-'))}</td>" for k in (
                "test_id", "session", "recorded_on", "addon_version", "result", "coverage",
                "provenance", "evidence")) + "</tr>")
        out.append("</table><p>Still to verify:</p><ul>")
        for tid, t in by_test.items():
            if t["needs_verification"]:
                out.append(f"<li><b>{e(tid)}</b>: {e('; '.join(t['needs_verification']))}</li>")
        out.append("</ul>")
    else:
        out.append("<p>No data (database from an older version).</p>")
    out.extend(_test_center_html(s.get("test_center") or {}))
    out.extend(verdicts_html(s.get("verdicts") or {}))
    ev = s.get("evidence") or {}
    out.append("<h3>Evidence imported from the addon's traces</h3>")
    if not ev.get("available"):
        out.append("<p>Not available (database from an older version).</p>")
    else:
        out.append(f"<p><i>{e(ev['note'])}</i></p>")
        for f in ev["files"]:
            line = f"File {f['path']} ({f['source']}): latest import {f['status']}"
            if f["completed_at"]:
                line += f" at {_t(f['completed_at'])}"
            elif f["status"] not in ("ok", "never"):
                line += f", attempt {f['attempts']}: {f['error']}"
            if f.get("read_error"):
                line += (f"; NOT READABLE since {_t(f['read_error_at'])} ({f['read_error']}):"
                         " the evidence below comes from the last successful import"
                         f" ({_t(f.get('last_ok_at'))}), not from the current file")
            out.append(f"<p>{e(line)}</p>")
        if not ev["files"]:
            out.append("<p>No saved file processed yet: no observation, which is not the same"
                       " as zero rows.</p>")
        for r in ev["rings"]:
            out.append(f"<p>{e(r['source'])} / {e(r['ring'])}: {r['rows']} distinct row(s),"
                       f" {e(_t(r['oldest_at']))} to {e(_t(r['newest_at']))}</p>")
        for h in ev.get("heads") or []:
            out.append(f"<p>Latest accepted observation {e(h['source'])} / {e(h['ring'])}:"
                       f" {h['positions']} position(s), {e(h['continuity'])}</p>")
        for i in ev["imports"]:
            out.append(f"<p>{e(i['source'])} / {e(i['ring'])}: {i['imports']} observation(s),"
                       f" last {e(_t(i['last_import_at']))}; ring full in"
                       f" {i['imports_with_ring_full']}, possible loss in"
                       f" {i['imports_with_possible_loss']}, anomalies in"
                       f" {i['imports_with_anomalies']}, ring unavailable in"
                       f" {i['imports_ring_unavailable']}; malformed {i['malformed']},"
                       f" holes {i['holes']}, possible content collisions {i['collisions']},"
                       f" repeated positions {i['duplicate_positions']}</p>")
        mk = ev.get("marks") or {}
        out.append(f"<p>Test markers (/pbf mark): {mk.get('count', 0)} in {e(str(mk.get('ring')))}"
                   f" ({mk.get('copies_other_ring', 0)} copies in the other ring, kept, not"
                   f" paired). <i>{e(mk.get('note', ''))}</i></p>")
        if mk.get("latest"):
            out.append("<ul>" + "".join(
                f"<li>{e(_t(m['at']))} {e(str(m['payload']))}</li>"
                for m in mk["latest"][:10]) + "</ul>")
        st = ev.get("storage") or {}
        out.append("<p><i>Stored: " + ", ".join(f"{e(k)} {v}" for k, v in st.items())
                   + " rows. Nothing is deleted automatically.</i></p>")
    jr = s.get("journal") or {}
    j = jr.get("last_7_days")
    out.append("<h3>Decision Journal coverage (last 7 days)</h3>"
               f"<p><i>{e(jr.get('criterion', ''))}</i></p>")
    if jr.get("error"):
        out.append(f"<p>Unavailable: {e(jr['error'])}</p>")
    elif j and j.get("eligible_posts"):
        share = j.get("linked_share")
        out.append(f"<p>Eligible posts {j.get('eligible_posts')}, linked {j.get('linked_posts')}"
                   f" ({'-' if share is None else f'{share:.0%}'}); unexplained gaps"
                   f" {j.get('unexplained_gaps')}; unresolved conflicts"
                   f" {j.get('conflicts_unresolved')}; overflow records"
                   f" {j.get('overflow_records')}.</p>")
    elif j:
        out.append("<p>No eligible post in the last 7 days (zero observations, not a"
                   " coverage).</p>")
    else:
        out.append("<p>No journal data.</p>")
    r = s.get("readiness") or {}
    rstate = readiness_state(s)
    out.append("<h3>Readiness gate</h3>")
    if rstate == "failed":
        out.append(f"<p>The last computation failed: {e(str(r.get('error')))}</p>")
    elif rstate == "not_computed":
        out.append(f"<p>{e(r.get('note', ''))}. Press <b>Compute readiness</b>.</p>")
    else:
        if rstate == "other_region":
            out.append(f"<p><b>Computed for region {e(str(r.get('region')))}, not for this one."
                       " Press Compute readiness again.</b></p>")
        elif rstate == "stale":
            out.append("<p><b>Stale: a change in the data was detected after this result was"
                       " computed. Press Compute readiness again.</b></p>")
        else:
            out.append("<p>No change detected in the data since this result was computed"
                       " (a lightweight check of row counts and import status, not a verified"
                       " identity of the input: edits in place can go unseen).</p>")
        out.append(f"<p><i>{e(r['note'])}; computed {e(_t(r.get('computed_at')))} for region"
                   f" {e(str(r.get('region')))}; report {e(r['report_sha256'][:12])}. For"
                   " display only and fail-closed: the only confirmatory evaluation is the"
                   " reproducible run on a backup.</i></p>"
                   f"<p>Project status: <b>{e(str(r['project_status']))}</b>; manifest:"
                   f" {e(str(r.get('manifest_level')))}</p><ul>")
        for k, v in (r.get("track_status") or {}).items():
            out.append(f"<li>Track {e(k)}: {e(str(v.get('status')))} — {e(str(v.get('why')))}"
                       "</li>")
        out.append("</ul>")
        c = (r.get("cohorts") or {}).get("counts")
        if c:
            out.append(f"<p>Cohorts: {e(str(c))} (total {(r['cohorts'] or {}).get('total')})"
                       "</p>")
    v = s.get("versions") or {}
    out.append("<h3>Versions</h3><p>" + "; ".join(
        f"{e(k)} {e(str(x) if x else 'unknown')}" for k, x in v.items()) + "</p>")
    return "\n".join(out)


def _test_center_html(tc: dict) -> list[str]:
    """The guided Test Center (10G.2-B): the prepared session, the runs and
    their evidence. Execution and evidence only, never a verdict."""
    from html import escape as e
    out = ["<h3>Guided Test Center (runs in the game)</h3>"]
    if not tc.get("available"):
        out.append("<p>Not available" + (f": {e(tc['error'])}" if tc.get("error") else
                                         " (database from an older version)") + ".</p>")
        return out
    out.append(f"<p><i>{e(tc['note'])}</i></p>")
    cat = tc.get("catalog") or {}
    if cat.get("error"):
        out.append(f"<p><b>The test catalog is not valid: {e(cat['error'])}</b></p>")
    else:
        out.append(f"<p>Catalog {e(cat['version'])} ({e(cat['sha256'][:12])}):"
                   f" {len(cat['tests'])} test(s),"
                   f" {sum(1 for t in cat['tests'] if t['in_game'])} with steps in the game.</p>")
    plan = tc.get("plan")
    if plan:
        same = plan["catalog_sha"] == cat.get("sha256")
        out.append(f"<p>Prepared session ({e(_t(plan['prepared_at']))}):"
                   f" {e(', '.join(plan['test_ids']) or 'none')}"
                   + ("" if same else " <b>(prepared with another catalog version: not sent;"
                      " prepare it again)</b>") + ". It reaches the game with the next price"
                   " file (Send to addon, then /reload).</p>")
    else:
        out.append("<p>No session prepared: press <b>Prepare test session</b>. Without one the"
                   " game offers only ad-hoc runs.</p>")
    files = tc.get("files") or []
    for f in files:
        line = f"Saved file {f['path']}: Test Center import {f['status']}"
        if f.get("section") and f["section"] != "ok":
            line += f" (Test Center part {f['section']})"
        if f["status"] != "ok":
            line += f", attempt {f['attempts']}: {f['error']}"
        if f.get("read_error"):
            line += f"; NOT READABLE at the latest check: {f['read_error']}"
        if f.get("last_ok_at"):
            line += f"; last successful import {_t(f['last_ok_at'])}"
        out.append(f"<p>{e(line)}</p>")
    if not files:
        out.append("<p>No saved file processed yet by the Test Center import.</p>")
    out.append(f"<p>Evidence records stored: {tc['records']}; conflicts {tc['conflicts']};"
               f" unreadable {tc['rejected']}; sessions with missing records"
               f" {len(tc['gaps'])}.</p>")
    for g in tc["gaps"]:
        out.append(f"<p>Session {e(g['session'])}: records {g['first']} to {g['last']},"
                   f" {g['missing']} missing (stored {g['stored']}).</p>")
    rc = tc.get("receipt") or {}
    parts = [f"install {e(inst)}: {r['sessions']} session(s), {r['runs']} run(s), from the"
             f" import of {e(_t(r['importedAt']))}" for inst, r in sorted(rc.items())]
    out.append("<p>Receipt for the game: " + ("; ".join(parts) if parts else
               "nothing to acknowledge yet") + ". The game removes only the records listed in"
               " it with the same content, at its next reload.</p>")
    runs = tc.get("runs") or []
    if runs:
        out.append("<table border='0' cellspacing='0' cellpadding='3'><tr><th>Test</th>"
                   "<th>Run</th><th>Execution</th><th>Step</th><th>Started</th><th>Character</th>"
                   "<th>Records</th><th>Checkpoints</th><th>Evidence</th></tr>")
        for r in runs:
            name = r["test_id"] + (f" ({r['title']})" if r["adhoc"] and r["title"] else "")
            problems = "; ".join(r["evidence_problems"]) or ("no capture problem detected (not"
                                                             " coverage, not a verdict)")
            problems += "; assertion coverage: per assertion in Test verdicts below"
            if r.get("deviations"):
                problems += "; deviations: " + ", ".join(r["deviations"])
            if r.get("answers_missing"):
                problems += f"; {r['answers_missing']} answer(s) missing"
            out.append("<tr>" + "".join(f"<td>{e(str(x))}</td>" for x in (
                name, r["run_id"], r["state"] + (f": {r['why']}" if r["why"] else ""), r["step"],
                _t(r["started_at"]), r["character"], r["events"], r["checkpoints"], problems))
                + "</tr>")
        out.append("</table>")
    else:
        out.append("<p>No run imported yet.</p>")
    return out


# -- 10G.2-C: test verdicts (six dimensions), appended (docs/audit/32) ---------------------

DIMENSIONS = (("execution", "Execution"), ("evidence", "Evidence"),
              ("technical", "Technical"), ("observation", "Player observation"),
              ("review", "Independent review"), ("acceptance", "PO acceptance"))
# status = symbol + text, never colour alone (design system, docs/audit/31)
SYMBOL = {"pass": "[ok]", "done": "[ok]", "complete": "[ok]", "as_expected": "[ok]",
          "approved": "[ok]", "accepted": "[ok]", "fail": "[X]", "lost": "[X]",
          "not_as_expected": "[X]", "rejected": "[X]", "changes_requested": "[X]",
          "accepted_with_known_failure": "[!]"}


def verdicts_section(conn: sqlite3.Connection, region: str,
                     installed: str | None = None) -> dict:
    """The six verdict dimensions of the newest runs (verdicts.summary).
    Never raises: a failure is shown as unavailable, never as no result."""
    try:
        from . import verdicts
        return verdicts.summary(conn, region, installed)
    except Exception as exc:
        return {"available": False, "error": str(exc)}


def _sym(value) -> str:
    v = str(value or "none")
    return f"{SYMBOL.get(v, '[?]' if v in ('inconclusive', 'incomplete', 'unknown') else '[-]')}" \
        f" {v.replace('_', ' ')}"


def verdicts_html(vs: dict) -> list[str]:
    from html import escape as e
    out = ["<h3>Test verdicts (assertions, review, acceptance)</h3>"]
    if not vs.get("available"):
        out.append("<p>Not available" + (f": {e(vs['error'])}" if vs.get("error") else
                                         " (database from an older version)") + ".</p>")
        return out
    out.append(f"<p><i>{e(vs['note'])} Assertion engine {e(vs['engine'])}. The app never"
               " records a review or an acceptance by itself: the Product Owner records them,"
               " bound to one evidence package.</i></p>")
    runs = [r for r in vs.get("runs") or [] if r.get("available")]
    if not runs:
        out.append("<p>No run imported yet.</p>")
        return out
    out.append("<table border='0' cellspacing='0' cellpadding='3'><tr><th>Test</th><th>Run</th>"
               + "".join(f"<th>{e(t)}</th>" for _k, t in DIMENSIONS)
               + "<th>Package</th><th>Summary</th><th>Next action</th></tr>")
    for r in runs:
        pkg = r["package"]
        if not pkg["current"]:
            ptxt = "none"
        elif not pkg["matches_evidence"]:
            ptxt = pkg["current"][:12] + " (outdated: build again)"
        else:
            ptxt = pkg["current"][:12] + f" ({pkg['integrity'].replace('_', ' ')})"
        execution = _sym(r["execution"]["value"]) + (" (steps done, not a verdict)" if
                                                     r["execution"]["value"] == "done" else "")
        cells = [execution] + [_sym(r[k]["value"]) for k, _t in DIMENSIONS[1:]]
        out.append("<tr>" + f"<td>{e(r['test_id'])} v{e(str(r['test_version']))}</td>"
                   f"<td>{e(r['run_id'])}</td>"
                   + "".join(f"<td>{e(c)}</td>" for c in cells)
                   + f"<td>{e(ptxt)}</td><td><b>{e(r['label'])}</b></td>"
                   f"<td>{e(r.get('next_action', ''))}</td></tr>")
    out.append("</table>")
    for r in runs:
        ni = [a for a in r["technical"]["assertions"] if a["version"] == 0]
        release = ("acceptance of the installed release" if r.get("passed_for_installed") else
                   r["versions"]["scope"])
        out.append(f"<p><b>{e(r['test_id'])} {e(r['run_id'])}</b>: {e(r['label'])}."
                   f" Release: {e(release)}. Evidence: {e(r['evidence']['value'])}"
                   + (f" ({len(r['evidence'].get('gaps') or [])} gap(s))"
                      if r["evidence"].get("gaps") else "")
                   + (f". <b>{len(ni)} assertion(s) not implemented</b> (inconclusive)"
                      if ni else "") + ".</p><ul>")
        for a in r["technical"]["assertions"]:
            cov = a.get("coverage") or {}
            ctext = ("" if not cov.get("required") else " Coverage established." if
                     cov.get("established") else " Coverage NOT established: "
                     + "; ".join(cov.get("missing") or []) + ".")
            scope = f" Scope: {cov['scope']}." if cov.get("scope") else ""
            out.append(f"<li>{e(_sym(a['status']))} {e(a['id'])} (v{a['version']}):"
                       f" {e('; '.join(a['reasons']))}.{e(ctext)}{e(scope)}</li>")
        if not r["technical"]["assertions"]:
            out.append(f"<li>{e(r['technical'].get('note') or 'no assertion')}</li>")
        for g in (r["evidence"].get("gaps") or [])[:10]:
            out.append(f"<li>[?] evidence gap: {e(g)}</li>")
        for x in r["observation"].get("invalid") or []:
            out.append(f"<li>[?] answer not counted: {e(x)}</li>")
        if r.get("review_required"):
            out.append("<li>[!] The player's observation and the technical result disagree:"
                       " review required.</li>")
        acc = r.get("acceptance") or {}
        if acc.get("value") == "accepted_with_known_failure":
            out.append(f"<li>[!] Accepted with known failure (not Passed): reason"
                       f" {e(str(acc.get('reason')))}; scope {e(str(acc.get('scope')))};"
                       f" limitation {e(str(acc.get('limitation')))}.</li>")
        for p in r["package"].get("integrity_problems") or []:
            out.append(f"<li>[X] package: {e(p)}</li>")
        for d in r.get("earlier_decisions") or []:
            out.append(f"<li>Package {e(d['package'][:12])}: {d['reviews']} review(s),"
                       f" {d['acceptances']} acceptance(s), {e(d['note'])}.</li>")
        for h in r.get("historical") or []:
            out.append(f"<li>Historical result (project reference, not this run and not an"
                       f" acceptance): {e(str(h['session']))} {e(str(h['result']))}"
                       f" ({e(str(h['provenance']))}).</li>")
        out.append("</ul>")
    return out
