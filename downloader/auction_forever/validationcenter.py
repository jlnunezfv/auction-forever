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

import sqlite3
import time
from collections import Counter

from . import __version__, evidence, testhistory

WEEK = 7 * 86400

# Shown in the page: what each area is not (review §10.5: never one percentage).
SECTIONS = ("Summary", "In-game tests", "Evidence", "Journal coverage", "Readiness gate",
            "Versions")


def tests_section(conn: sqlite3.Connection) -> dict:
    rows = testhistory.rows(conn)
    latest: dict = {}
    for r in rows:  # oldest first: the last one wins per test id
        latest[r["test_id"]] = r
    by_result = Counter(r["result"] for r in latest.values())
    return {"historical": rows, "latest_by_test": latest, "latest_counts": dict(by_result),
            "note": "historical results recorded before the Test Center: no run id, no"
                    " evidence package, no independent review or acceptance recorded by the"
                    " app (testhistory.py)"}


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


def summary(conn: sqlite3.Connection, region: str, addons_path: str = "",
            now: int | None = None) -> dict:
    """Everything the page shows except the readiness gate (on demand)."""
    now = int(time.time() if now is None else now)
    tests = tests_section(conn)
    ev = evidence.summary(conn)
    journal = journal_section(conn, region, now)
    problems = []
    for lo in ev.get("losses", [])[:5]:
        problems.append(f"Trace {lo['ring']} ({lo['source']}): {lo['loss']}: {lo['detail']}")
    cov = journal.get("last_7_days") or {}
    if cov.get("unexplained_gaps"):
        problems.append(f"Decision Journal: {cov['unexplained_gaps']} unexplained gap(s) in"
                        " the last 7 days")
    if cov.get("conflicts_unresolved"):
        problems.append(f"Decision Journal: {cov['conflicts_unresolved']} unresolved"
                        " conflict(s)")
    pending = sorted(t for t, r in tests["latest_by_test"].items()
                     if r["result"] not in ("pass", "n/a"))
    return {"generated_at": now, "region": region, "problems": problems,
            "tests_needing_action": pending, "tests": tests, "evidence": ev,
            "journal": journal, "versions": versions_section(addons_path),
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
    rep = readiness10g.compute(conn, region, times, prov)
    return {"computed": True, "computed_at": now,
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


def render_html(s: dict) -> str:
    """The page body as simple HTML (one section per area, never one score)."""
    from html import escape as e

    out = [f"<p><i>Read-only view. Generated {e(_t(s.get('generated_at')))}. Readiness,"
           " operational acceptance and experiment progress are shown apart, never as one"
           " percentage.</i></p>", "<h3>Summary</h3>"]
    if s.get("problems"):
        out.append("<ul>" + "".join(f"<li>{e(p)}</li>" for p in s["problems"]) + "</ul>")
    else:
        out.append("<p>No evidence problem found by the import.</p>")
    need = s.get("tests_needing_action") or []
    out.append(f"<p>Tests whose latest recorded result is not pass or N/A: {len(need)}"
               + (f" ({e(', '.join(need))})" if need else "") + ".</p>")
    tests = s.get("tests") or {}
    out.append("<h3>In-game tests (historical, before the Test Center)</h3>"
               f"<p><i>{e(tests.get('note', ''))}</i></p>")
    rows = tests.get("historical") or []
    if rows:
        out.append("<table border='0' cellspacing='0' cellpadding='3'><tr><th>Test</th>"
                   "<th>Session</th><th>Date</th><th>Version</th><th>Result</th>"
                   "<th>Provenance</th><th>Evidence</th></tr>")
        for r in rows:
            out.append("<tr>" + "".join(f"<td>{e(str(r[k]))}</td>" for k in (
                "test_id", "session", "recorded_on", "addon_version", "result", "provenance",
                "evidence")) + "</tr>")
        out.append("</table>")
    else:
        out.append("<p>None recorded.</p>")
    ev = s.get("evidence") or {}
    out.append("<h3>Evidence imported from the addon's traces</h3>")
    if not ev.get("available"):
        out.append("<p>Not available (database from an older version).</p>")
    else:
        out.append(f"<p><i>{e(ev['note'])}</i></p>")
        if not ev["rings"]:
            out.append("<p>No trace row imported yet. They are imported from the next saved"
                       " file of Price Broker Forever (after a /reload or logout).</p>")
        for r in ev["rings"]:
            out.append(f"<p>{e(r['source'])} / {e(r['ring'])}: {r['rows']} row(s),"
                       f" {e(_t(r['oldest_at']))} to {e(_t(r['newest_at']))}</p>")
        for i in ev["imports"]:
            out.append(f"<p>{e(i['source'])} / {e(i['ring'])}: {i['imports']} import(s), last"
                       f" {e(_t(i['last_import_at']))}; ring full in"
                       f" {i['imports_with_ring_full']}, possible loss in"
                       f" {i['imports_with_loss']}, conflicts {i['conflicts']}, malformed"
                       f" {i['malformed']}, merged identical rows {i['merged_rows']}</p>")
        if ev["marks"]:
            out.append("<p>Latest test markers (/pbf mark):</p><ul>" + "".join(
                f"<li>{e(_t(m['at']))} {e(m['ring'])}: {e(str(m['payload']))}</li>"
                for m in ev["marks"][:10]) + "</ul>")
    j = (s.get("journal") or {}).get("last_7_days") or {}
    out.append("<h3>Decision Journal coverage (last 7 days)</h3>"
               f"<p><i>{e((s.get('journal') or {}).get('criterion', ''))}</i></p>")
    if j:
        share = j.get("linked_share")
        out.append(f"<p>Eligible posts {j.get('eligible_posts')}, linked {j.get('linked_posts')}"
                   f" ({'-' if share is None else f'{share:.0%}'}); unexplained gaps"
                   f" {j.get('unexplained_gaps')}; unresolved conflicts"
                   f" {j.get('conflicts_unresolved')}; overflow records"
                   f" {j.get('overflow_records')}.</p>")
    else:
        out.append("<p>No journal data.</p>")
    r = s.get("readiness") or {}
    out.append("<h3>Readiness gate</h3>")
    if not r.get("computed"):
        out.append(f"<p>{e(r.get('note', ''))}. Press <b>Compute readiness</b>.</p>")
    else:
        out.append(f"<p><i>{e(r['note'])}; report {e(r['report_sha256'][:12])}</i></p>"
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
