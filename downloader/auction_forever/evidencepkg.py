"""10G.2-C: immutable evidence packages of Test Center runs (docs/audit/27
§8.6, §17.8; report docs/audit/32).

A package is one folder ``<evidence root>/runs/<run>/<package sha 16>/``:

  raw/records.json        the run's records exactly as imported (identity
                          install/session/seq, kind, times, the payload as
                          recorded, its sha256 and content hash, the saved
                          file it was first read from)
  raw/run_revisions.json  every revision of the run record as imported
  raw/definition.txt      the exact test definition the run started with
  raw/receipts.json       receipt records of the install after the run started
  raw/conflicts.json      conflicting records, revisions or definitions
  raw/sources.json        fingerprints of the saved files used (file name and
                          sha256 only: no account folder, no other content)
  raw/inputs.json         every database read of the assertion engine, each
                          query (its scope) with its exact rows: journal,
                          ledger, post log, receipts, file states, the run's
                          own records (review P0-106). ``reproduce()``
                          evaluates the assertions again from it alone
  derived/assertions.json the assertion results (engine and versions)
  derived/verdict.json    execution, evidence, technical and observation
                          dimensions (the review and the acceptance refer to
                          the package: they are recorded apart, by identity)
  derived/evidence.json   the run's evidence problems by class
  summary.md              a readable report for independent review
  manifest.json           every file above with its sha256, and the run's
                          identity, versions, provenance and known gaps

The package identity is the sha256 of the canonical manifest. Its folder is
written once and never changed: building again with the same evidence
returns the existing package; changed evidence (a late import, a new engine)
makes a new package that names the one it supersedes. Earlier reviews stay
with their package and are not carried over (verdicts.py).

Data minimisation: only the run's own records, the receipts of its install
after its start, file names without their folders; no credentials, no mail
contents, no other character's rows.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
import time
from pathlib import Path

from . import assertions, verdicts

LAYOUT = 1
PACKAGE_SQL = ("INSERT OR IGNORE INTO tc_package (package_sha, run_id, run_rev, created_at,"
               " folder, engine, supersedes, technical, manifest) VALUES"
               " (?, ?, ?, ?, ?, ?, ?, ?, ?)")


def _dump(obj) -> bytes:
    return (json.dumps(obj, indent=1, sort_keys=True, ensure_ascii=False, default=str)
            + "\n").encode("utf-8")


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def safe(run_id: str) -> str:
    return re.sub(r"[^0-9A-Za-z-]", "_", run_id)


def _rows(conn, sql: str, args: tuple) -> list[dict]:
    cur = conn.execute(sql, args)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def contents(conn: sqlite3.Connection, region: str, run_id: str,
             app_version: str = "") -> tuple[dict, dict[str, bytes]]:
    """The manifest (without its own identity) and the files of the package
    the current evidence of the run would make."""
    v = verdicts.run_verdict(conn, region, run_id)
    return _contents(conn, region, run_id, app_version, v)


def _contents(conn, region, run_id, app_version, v) -> tuple[dict, dict[str, bytes]]:
    if not v.get("available"):
        raise ValueError("run not stored")
    run = _rows(conn, "SELECT * FROM tc_run WHERE run_id=?", (run_id,))[0]
    recs = _rows(conn, "SELECT install, session, seq, run_id, kind, at, t, payload, values_json,"
                 " flags_json, raw_sha256, chash, file_sha256, imported_at FROM tc_event WHERE"
                 " run_id=? ORDER BY session, seq", (run_id,))
    start = min((r["at"] for r in recs), default=run.get("started_at") or 0)
    receipts = _rows(conn, "SELECT install, session, seq, kind, at, payload, raw_sha256,"
                     " file_sha256 FROM tc_event WHERE install=? AND kind='receipt' AND at>=?"
                     " ORDER BY at, seq", (run["install"], start))
    revs = _rows(conn, "SELECT rev, raw, raw_sha256, chash, file_sha256, imported_at FROM"
                 " tc_run_rev WHERE run_id=? ORDER BY rev", (run_id,))
    definition = conn.execute("SELECT raw FROM tc_def WHERE test_sha=?",
                              (run["test_sha"] or "",)).fetchone()
    conflicts = _rows(conn, "SELECT part, key, stored_sha256, other_sha256, other_raw,"
                      " file_sha256, found_at FROM tc_conflict WHERE run_id=? OR (part='def'"
                      " AND key=?) ORDER BY part, key", (run_id, run["test_sha"] or ""))
    shas = sorted({r["file_sha256"] for r in recs + receipts + revs if r.get("file_sha256")})
    sources = []
    for sha in shas:
        row = conn.execute("SELECT path FROM tc_file_state WHERE last_ok_sha256=? OR"
                           " file_sha256=? LIMIT 1", (sha, sha)).fetchone()
        name = Path(str(row[0]).replace("\\", "/")).name if row else "unknown"
        sources.append({"file": name, "sha256": sha})
    results = v["technical"]["assertions"]
    derived_verdict = {k: v[k] for k in ("run_id", "test_id", "test_version", "definition_sha",
                                         "run_rev", "versions", "execution", "evidence",
                                         "observation", "review_required")}
    derived_verdict["technical"] = {k: x for k, x in v["technical"].items()
                                    if k != "assertions"}
    ev = assertions.context(conn, region, run_id, assertions.Source(log=v["inputs"]))
    assert ev is not None
    questions = ev.observations
    files: dict[str, bytes] = {
        "raw/records.json": _dump(recs),
        "raw/run_revisions.json": _dump(revs),
        "raw/definition.txt": (definition[0] if definition else "").encode("utf-8"),
        "raw/receipts.json": _dump(receipts),
        "raw/conflicts.json": _dump(conflicts),
        "raw/sources.json": _dump(sources),
        "raw/inputs.json": _dump(v["inputs"]),
        "derived/assertions.json": _dump(results),
        "derived/verdict.json": _dump(derived_verdict),
        "derived/evidence.json": _dump(ev.evidence),
    }
    starts = ev.of("run_start")
    prev = verdicts.packages(conn, run_id)
    manifest = {
        "layout": LAYOUT,
        "run": {"id": run_id, "revision": run["rev"], "install": run["install"],
                "character": run["character"], "market": run["market"],
                "started_at": run["started_at"], "updated_at": run["updated_at"],
                "state": run["state"]},
        "test": {"id": run["test_id"], "version": run["test_version"],
                 "definition_sha": run["test_sha"], "catalog_sha": run["catalog_sha"],
                 "definition_stored": definition is not None},
        "versions": {"addon": v["versions"]["addon"], "app": app_version,
                     "engine": assertions.ENGINE_VERSION, "verdict": verdicts.VERDICT_VERSION,
                     "assertions": v["versions"]["assertions"]},
        "provenance": {"data_lua_generated_at": run.get("data_generated_at"),
                       "data_lua_note": "the Data.lua generation the addon had loaded when the"
                                        " run started (recorded by the addon at start)",
                       "settings_at_start": starts[0].v(8) if starts else None,
                       "trace_at_start": starts[0].v(9) if starts else None,
                       "sources": sources, "records": len(recs),
                       "event_identities": [f"{r['install']}|{r['session']}|{r['seq']}"
                                            for r in recs]},
        "results": {"technical": v["technical"]["value"],
                    "assertions": {r["id"]: r["status"] for r in results}},
        "observations": {"questions": questions, "answers": v["observation"].get("answers", {}),
                         "value": v["observation"]["value"]},
        "known_gaps": v["evidence"]["gaps"],
        "conflicts": len(conflicts),
        "evidence_fingerprint": v["package"]["evidence_fingerprint"],
        "reproduction": "assertions.replay(raw/inputs.json) gives derived/assertions.json"
                        " (evidencepkg.reproduce); hashes show the files were not changed"
                        " after the package was built, not that the game's records are"
                        " authentic",
        "supersedes": prev[-1]["package_sha"] if prev else None,
        "review_and_acceptance": "recorded apart against this package's identity (tc_review,"
                                 " tc_acceptance); none is part of the package",
        "files": {name: _sha(data) for name, data in sorted(files.items())},
    }
    files["summary.md"] = summary_md(manifest, v).encode("utf-8")
    manifest["files"]["summary.md"] = _sha(files["summary.md"])
    return manifest, files


def identity(manifest: dict) -> str:
    return _sha(verdicts.canonical(manifest).encode("utf-8"))


def summary_md(m: dict, v: dict) -> str:
    out = [f"# Evidence package: {m['test']['id']} v{m['test']['version']}, run {m['run']['id']}",
           "",
           "Built by the Auction Forever app (10G.2-C). This package is evidence for an"
           " independent review; it is not a review or an acceptance.", "",
           f"* Run revision {m['run']['revision']}, character {m['run']['character']},"
           f" market {m['run']['market']}",
           f"* Definition {m['test']['definition_sha']} (catalog {m['test']['catalog_sha']})",
           f"* Price Broker {m['versions']['addon']}, app {m['versions']['app'] or 'unknown'},"
           f" engine {m['versions']['engine']}",
           f"* Data.lua loaded at start: generatedAt {m['provenance']['data_lua_generated_at']}",
           f"* Settings at start: {m['provenance']['settings_at_start']}", "",
           "## Dimensions", "",
           f"* Execution: {v['execution']['value']} ({v['execution']['note'] or '-'})",
           f"* Evidence: {v['evidence']['value']}",
           f"* Technical: {v['technical']['value']}",
           f"* Player observation: {v['observation']['value']}"
           f" ({v['observation'].get('note', '')})",
           "* Independent review and Product Owner acceptance: recorded apart, against this"
           " package's identity", ""]
    if v["review_required"]:
        out += ["**Review required:** the player's observation and the technical result"
                " disagree.", ""]
    out += ["## Assertions", ""]
    for a in v["technical"]["assertions"]:
        out.append(f"* `{a['id']}` v{a['version']} ({a['kind']}): **{a['status']}**")
        out += [f"  * {r}" for r in a["reasons"]]
        cov = a.get("coverage") or {}
        if cov.get("required"):
            out.append("  * coverage " + ("established" if cov.get("established")
                                          else "NOT established: " + "; ".join(cov["missing"])))
    if not v["technical"]["assertions"]:
        out.append("* none: " + (v["technical"].get("note") or ""))
    out += ["", "## Known gaps", ""] + ([f"* {g}" for g in m["known_gaps"]] or ["* none found"])
    out += ["", "## Files", ""] + [f"* `{k}` {h}" for k, h in m["files"].items()]
    return "\n".join(out) + "\n"


class _Snapshot:
    """One read transaction around the evaluation and the package contents,
    so both come from the same state of the database (review P0-106)."""

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self.mine = False

    def __enter__(self):
        if not self.conn.in_transaction:
            self.conn.execute("BEGIN")
            self.mine = True
        return self

    def __exit__(self, *exc):
        if self.mine and self.conn.in_transaction:
            self.conn.execute("ROLLBACK")      # read only: nothing to keep


def build(conn: sqlite3.Connection, region: str, run_id: str, root: Path,
          app_version: str = "", now: int | None = None) -> dict:
    """Writes the package (once) and returns {package_sha, folder, new, row,
    problems}: ``row`` are the PACKAGE_SQL arguments the caller stores. When
    the newest package of the run already has this evidence, its folder is
    verified and returned unchanged; a damaged one is reported, never used
    silently."""
    now = int(time.time() if now is None else now)
    with _Snapshot(conn):
        manifest, files = contents(conn, region, run_id, app_version)
        prev = verdicts.packages(conn, run_id)
    if prev and json.loads(prev[-1]["manifest"]).get("evidence_fingerprint") \
            == manifest["evidence_fingerprint"]:
        p = prev[-1]
        problems = verify(Path(root) / p["folder"], p["package_sha"])
        return {"package_sha": p["package_sha"], "folder": p["folder"], "new": False,
                "row": None, "problems": problems}
    sha = identity(manifest)
    rel = f"runs/{safe(run_id)}/{sha[:16]}"
    target = Path(root) / rel
    data = _dump(manifest)
    if target.exists():
        problems = verify(target, sha)
        if problems:
            raise ValueError(f"{target} exists and does not verify: never overwritten ("
                             + "; ".join(problems) + ")")
    else:
        tmp = target.with_name(target.name + f".tmp{os.getpid()}")
        if tmp.exists():
            shutil.rmtree(tmp)
        for name, blob in files.items():
            f = tmp / name
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(blob)
        (tmp / "manifest.json").write_bytes(data)
        tmp.rename(target)
    row = (sha, run_id, int(manifest["run"]["revision"]), now, rel, assertions.ENGINE_VERSION,
           manifest["supersedes"], manifest["results"]["technical"], verdicts.canonical(manifest))
    return {"package_sha": sha, "folder": rel, "new": True, "row": row,
            "problems": verify(target, sha)}


def _safe_rel(name: str) -> bool:
    p = Path(name)
    return bool(name) and "\\" not in name and not p.is_absolute() and ".." not in p.parts \
        and not name.startswith("/")


def verify(folder: Path, package_sha: str | None = None) -> list[str]:
    """Problems of a package folder (empty: verified): the folder and its
    manifest exist; the manifest's identity is the package's (and the
    folder's name); every listed file has a safe relative path, exists and
    has its sha256; no file is unlisted."""
    folder = Path(folder)
    if not folder.is_dir():
        return [f"the package folder {folder.name} is missing"]
    mpath = folder / "manifest.json"
    try:
        raw = mpath.read_bytes()
        manifest = json.loads(raw)
    except (OSError, ValueError) as exc:
        return [f"manifest.json cannot be read: {exc}"]
    problems = []
    sha = identity(manifest)
    if raw != _dump(manifest):
        problems.append("manifest.json is not in its canonical form")
    if package_sha and sha != package_sha:
        problems.append("the manifest's identity differs from the recorded package")
    if not folder.name.startswith(sha[:16]):
        problems.append("the folder name differs from the manifest's identity")
    listed = manifest.get("files") or {}
    for name, want in listed.items():
        if not _safe_rel(name):
            problems.append(f"unsafe path in the manifest: {name!r}")
            continue
        f = folder / name
        if not f.is_file():
            problems.append(f"{name} is missing")
        elif _sha(f.read_bytes()) != want:
            problems.append(f"{name} differs from its sha256")
    for f in folder.rglob("*"):
        rel = f.relative_to(folder).as_posix()
        if f.is_file() and rel != "manifest.json" and rel not in listed:
            problems.append(f"{rel} is not listed in the manifest")
    return problems


def reproduce(folder: Path, region: str = "eu") -> list[str]:
    """Evaluates the assertions again from the package's raw/inputs.json
    alone and compares them with derived/assertions.json (empty: same)."""
    folder = Path(folder)
    problems = verify(folder)
    if problems:
        return problems
    manifest = json.loads((folder / "manifest.json").read_bytes())
    inputs = json.loads((folder / "raw/inputs.json").read_bytes())
    want = json.loads((folder / "derived/assertions.json").read_bytes())
    if manifest["versions"]["engine"] != assertions.ENGINE_VERSION:
        return [f"built by engine {manifest['versions']['engine']}, this app has"
                f" {assertions.ENGINE_VERSION}"]
    got = json.loads(json.dumps(assertions.replay(inputs, region, manifest["run"]["id"]),
                                default=str))
    if got != want:
        diff = [g["id"] for g, w in zip(got, want) if g != w] or ["the list of assertions"]
        return [f"reproduction differs: {', '.join(diff)}"]
    return []
