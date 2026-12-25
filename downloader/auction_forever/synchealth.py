"""10G.2-D: synchronization and system health (docs/audit/27 §17.6 UX-21,
report docs/audit/33).

What the app can truthfully say about the way evidence travels between the
game and the app, and nothing more. The seven states of UX-21 are observed
in different places, and each is shown only where it is observed:

  1 In addon memory            game only (the addon's current session)
  2 Written to disk            game only, inferred after a reload or logout
  3 Waiting for the app import app: the saved file changed after its last import
  4 Import completed           app: sync_import_log / tc_run_rev
  5 Integrity checks performed app: testcenter.run_evidence (problems detected or
                               not; never "complete" and never test acceptance,
                               which is 10G.2-C and the reviewers)
  6 Receipt published          app: sync_publish_log (a Data.lua that listed it)
  7 Receipt loaded by the game app, LATE: the addon's "receipt" record of a later
                               load, seen only after the next save and import

* ``record_import`` / ``record_publication``: the history (migration 30),
  bounded by ``prune``.
* ``report``: the app's page (Data & health > Sync & health): freshness,
  per-run states with the time each was observed, import and publication
  history, version compatibility and actionable warnings.
* ``for_game`` / ``sync_lua``: the optional ``sync`` field of Data.lua that
  Price Broker's Sync & health section reads (SyncUI.lua, DataExt "sync").
  It never acknowledges anything: only the ``receipt`` (testcenter.py) lets
  the game remove a record, and its contract is unchanged.

Nothing here changes a price, a posting, a purchase or the receipt; it reads
what the imports and the exports already do and records when they did it.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

from . import testcatalog, testcenter

# -- settings (tuning.py, group "work") ----------------------------------------------
IMPORT_WAIT_MINUTES = 15.0   # a saved file changed and not imported after this: warning
RECEIPT_WAIT_HOURS = 3.0     # records imported and no Data.lua with their receipt: warning
DATA_OLD_HOURS = 24.0        # the game warns when the app data it loaded is older
BUFFER_WARN_SHARE = 0.75     # the game's evidence buffer filled to this share: warning
LOG_KEEP_DAYS = 90           # history rows kept (the newest row of each file always)

SYNC_LAYOUT = 1              # the Data.lua "sync" field (SyncUI.lua Sync.LAYOUT)
MIN_PRICE_BROKER = "2.11.0"  # the first Price Broker with the Test Center and the receipt
# the first Price Broker with purchase ids and per-entry counts (report 45 B2a):
# an older one still works with this app (nothing is refused), so only a
# non-blocking notice says that updating it is worth it (RC1 compat review 1, P3-1)
B2A_PRICE_BROKER = "2.14.0"
MAX_RUNS_FOR_GAME = 60       # TestCenter.lua TC.MAX_RUNS
MAX_SESSIONS_FOR_GAME = 12   # newest sessions per install listed in "seen"
SEVERITIES = ("error", "warning", "info")
AFFECTS = ("trading", "testing", "evidence")

_VERSION = re.compile(r"^\d+(\.\d+)*$")


def _now(now) -> int:
    return int(time.time() if now is None else now)


def _available(conn: sqlite3.Connection) -> bool:
    try:
        conn.execute("SELECT 1 FROM sync_publish_log LIMIT 1")
        conn.execute("SELECT 1 FROM tc_event LIMIT 1")
        return True
    except sqlite3.OperationalError:
        return False


def version_key(v) -> tuple:
    """"2.11.0" -> (2, 11, 0); anything else -> () (unknown, never newer)."""
    v = str(v or "").strip()
    return tuple(int(x) for x in v.split(".")) if _VERSION.match(v) else ()


# ---- history (migration 30) ------------------------------------------------------------

# History writes that failed in this process and are not yet written down as
# a gap (P1-109): the next successful write records them, so a failed write
# shows as incomplete history instead of silently looking like "never".
_failed_writes = 0


@contextmanager
def _own_rows(conn: sqlite3.Connection):
    """The history rows in a SAVEPOINT of their own (review P1-109): they
    never commit or roll back the caller's work. With no transaction open,
    the release commits just these rows; inside the caller's transaction they
    go with it (a caller's rollback then shows as a history gap)."""
    conn.execute("SAVEPOINT sync_history")
    try:
        yield
    except BaseException:
        conn.execute("ROLLBACK TO sync_history")
        conn.execute("RELEASE sync_history")
        raise
    conn.execute("RELEASE sync_history")


def _note_gap(conn: sqlite3.Connection, now: int, outer: bool) -> int:
    """Writes the marker of earlier failed history writes, only when it will
    be committed by our own release (no caller transaction open: a caller's
    later rollback would lose it). Returns how many failures it covers; the
    counter goes down only once that is durable (``_settle``)."""
    if not _failed_writes or outer:
        return 0
    conn.execute("INSERT INTO sync_import_log (path, checked_at, outcome, error) VALUES"
                 " ('', ?, 'history_gap', ?)",
                 (now, f"{_failed_writes} sync history write(s) failed before this time"))
    return _failed_writes


def _settle(conn: sqlite3.Connection, noted: int) -> None:
    global _failed_writes
    if noted and not conn.in_transaction:   # the marker is committed
        _failed_writes = max(0, _failed_writes - noted)


def _failed(exc: Exception) -> None:
    global _failed_writes
    _failed_writes += 1

def record_import(conn: sqlite3.Connection, path: Path | str, result: dict | None,
                  mtime_ns: str | None = None, data: bytes | None = None,
                  error: str | None = None, now: int | None = None) -> None:
    """One Test Center import attempt of a saved file, in rows of its own
    (``_own_rows``: the caller's transaction is neither committed nor rolled
    back here). Never raises; a failure is counted and shows as a gap.
    ``result`` is testcenter.import_saved_file's answer; ``error`` alone is a
    read failure (the file could not be read)."""
    try:
        if not _available(conn):
            return
        outer = conn.in_transaction
        with _own_rows(conn):
            noted = _note_gap(conn, _now(now), outer)
            _record_import(conn, path, result, mtime_ns, data, error, _now(now))
        _settle(conn, noted)
    except Exception as exc:  # the history must never stop an import
        _failed(exc)


def _record_import(conn, path, result, mtime_ns, data, error, now) -> None:
    mtime = int(int(mtime_ns) / 1e9) if mtime_ns and str(mtime_ns).isdigit() else None
    sha = hashlib.sha256(data).hexdigest() if data is not None else None
    if result is None:
        last = conn.execute("SELECT outcome, error FROM sync_import_log WHERE path=? ORDER BY id"
                            " DESC LIMIT 1", (str(path),)).fetchone()
        if last == ("read_error", str(error or "unknown")[:500]):
            return   # the same failure at every check is one history row
        conn.execute("INSERT INTO sync_import_log (path, checked_at, file_mtime, file_sha256,"
                     " outcome, error) VALUES (?, ?, ?, ?, 'read_error', ?)",
                     (str(path), now, mtime, sha, str(error or "unknown")[:500]))
        return
    status = result.get("status") or "error"
    row = conn.execute("SELECT installs FROM tc_file_state WHERE path=?",
                       (str(path),)).fetchone()
    installs = row[0] if row and row[0] and status == "ok" else "[]"
    conflicts = sum(int(result.get(k) or 0) for k in ("conflicts", "run_conflicts",
                                                      "meta_conflicts"))
    conn.execute(
        "INSERT INTO sync_import_log (path, checked_at, file_mtime, file_sha256, outcome, error,"
        " records, new, duplicates, conflicts, rejected, runs, installs) VALUES"
        " (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (str(path), now, mtime, sha, status, (str(result.get("error"))[:500]
                                               if result.get("error") else None),
         result.get("records"), result.get("new"), result.get("duplicates"),
         conflicts if status == "ok" else None, result.get("rejected"), result.get("runs"),
         installs))


def receipt_digest(receipt: dict) -> dict:
    """What a receipt listed, per install: its identity (fileSha, importedAt),
    each run's revision and content hash, and the number of records per
    session (kept with each publication; record hashes are not kept)."""
    out = {}
    for inst, e in (receipt.get("installs") or {}).items():
        sessions = {}
        for session, text in (e.get("tev") or {}).items():
            n = 0
            for piece in str(text).split(";"):
                m = re.match(r"^(\d+)-(\d+):", piece)
                if m:
                    n += int(m.group(2)) - int(m.group(1)) + 1
            sessions[session] = n
        runs = {}
        for rid, v in (e.get("runs") or {}).items():
            rev, _, chash = str(v).partition(":")
            runs[rid] = {"rev": int(rev), "hash": chash or None}
        out[inst] = {"importedAt": int(e.get("importedAt") or 0), "fileSha": e.get("fileSha"),
                     "sessions": sessions, "records": sum(sessions.values()), "runs": runs}
    return out


def _write_publication(conn: sqlite3.Connection, data: dict | None, error: str,
                       now: int) -> None:
    from . import __version__
    if data is None or error:
        conn.execute("INSERT INTO sync_publish_log (generated_at, written_at, outcome, error,"
                     " app_version) VALUES (?, ?, 'failed', ?, ?)",
                     (int((data or {}).get("generatedAt") or now), now, str(error)[:500],
                      __version__))
    else:
        rc = data.get("receipt") or {}
        lines = "\n".join(testcenter.receipt_lua(rc))
        conn.execute(
            "INSERT INTO sync_publish_log (generated_at, written_at, outcome, app_version,"
            " receipt, receipt_sha256) VALUES (?, ?, 'written', ?, ?, ?)",
            (int(data["generatedAt"]), now, __version__, json.dumps(receipt_digest(rc)),
             hashlib.sha256(lines.encode("utf-8")).hexdigest() if lines else None))
    prune(conn, now)


def record_publication(conn: sqlite3.Connection, data: dict | None, error: str = "",
                       now: int | None = None) -> bool:
    """One Data.lua the app wrote (data = broker_export.collect's dict) or
    failed to write (error). Called after the write; never raises. A
    read-only connection (Settings, Send to addon) is answered with a
    short-lived write connection to the same database, so no publication
    goes unrecorded (else the page would say "not published" falsely).
    Returns whether it was recorded."""
    now = _now(now)
    try:
        if not _available(conn):
            return False
        try:
            outer = conn.in_transaction
            with _own_rows(conn):
                noted = _note_gap(conn, now, outer)
                _write_publication(conn, data, error, now)
            _settle(conn, noted)
            return True
        except sqlite3.OperationalError as exc:
            if "readonly" not in str(exc).replace("-", "").lower():
                raise
        path = next((r[2] for r in conn.execute("PRAGMA database_list") if r[1] == "main"),
                    None)
        if not path:
            return False
        from . import dbfiles
        w = dbfiles.connect(path, timeout=30)
        try:
            outer = w.in_transaction
            with _own_rows(w):
                noted = _note_gap(w, now, outer)
                _write_publication(w, data, error, now)
            if w.in_transaction:
                w.commit()
            _settle(w, noted)
        finally:
            w.close()
        return True
    except Exception as exc:  # never raises; the caller's transaction is left as it was
        _failed(exc)
        return False


def prune(conn: sqlite3.Connection, now: int | None = None) -> None:
    """History older than LOG_KEEP_DAYS goes, but the newest import row of
    each file and the newest written publication always stay."""
    cut = _now(now) - int(LOG_KEEP_DAYS * 86400)
    conn.execute("DELETE FROM sync_import_log WHERE checked_at < ? AND id NOT IN"
                 " (SELECT MAX(id) FROM sync_import_log GROUP BY path)", (cut,))
    conn.execute("DELETE FROM sync_publish_log WHERE written_at < ? AND id NOT IN"
                 " (SELECT MAX(id) FROM sync_publish_log WHERE outcome='written')", (cut,))


# ---- what the app knows ---------------------------------------------------------------

def _publications(conn, where: str = "", args: tuple = (), limit: int | None = 200) -> list[dict]:
    """Publications, newest first. The page lists the newest 200; the state
    lookups (run_states) pass their own filter and no limit (review B1)."""
    out = []
    for gen, written, outcome, error, app, rc in conn.execute(
            "SELECT generated_at, written_at, outcome, error, app_version, receipt FROM"
            f" sync_publish_log {where} ORDER BY generated_at DESC, id DESC"
            + (f" LIMIT {int(limit)}" if limit else ""), args):
        out.append({"generated_at": gen, "written_at": written, "outcome": outcome,
                    "error": error, "app_version": app,
                    "receipt": json.loads(rc) if rc else {}})
    return out


def _receipt_hit(inst, session, seq, at, vals, seen_at) -> dict:
    v = json.loads(vals or "[]")

    def num(i):
        try:
            return int(v[i])
        except (IndexError, TypeError, ValueError):
            return None
    return {"install": inst, "session": session, "seq": seq, "at": at,
            "state": v[0] if v else None, "generated_at": num(1),
            "file_sha": v[2] if len(v) > 2 and v[2] else None, "imported_at": num(3),
            "received": num(4), "kept": num(5), "mismatch": num(6),
            "rejected": str(v[7] or "").split() if len(v) > 7 else [],
            "app_seen_at": seen_at}


_HIT_COLUMNS = "install, session, seq, at, values_json, imported_at"


def _receipts_loaded(conn) -> dict[str, list[dict]]:
    """install -> the addon's own "receipt" records (one per load of a
    Data.lua), newest first (the newest 2000, for the page): what the game
    says it loaded. run_states looks them up without a limit."""
    out: dict[str, list[dict]] = {}
    for row in conn.execute(f"SELECT {_HIT_COLUMNS} FROM tc_event WHERE kind='receipt'"
                            " ORDER BY at DESC, seq DESC LIMIT 2000"):
        out.setdefault(row[0], []).append(_receipt_hit(*row))
    return out


def _addon_versions(conn) -> dict[str, dict]:
    """install -> the newest Price Broker version its records name (run_start
    and session records carry ns.VERSION)."""
    out: dict[str, dict] = {}
    for inst, kind, at, vals in conn.execute(
            "SELECT install, kind, at, values_json FROM tc_event WHERE kind IN"
            " ('run_start', 'session') ORDER BY at DESC LIMIT 400"):
        if inst in out:
            continue
        v = json.loads(vals or "[]")
        pos = 7 if kind == "run_start" else 2
        ver = v[pos] if len(v) > pos else None
        # 10G.4-B: the build id, last value of both records (absent before)
        bpos = 12 if kind == "run_start" else 6
        build = v[bpos] if len(v) > bpos and isinstance(v[bpos], str) else None
        if isinstance(ver, str) and version_key(ver):
            out[inst] = {"version": ver, "at": at, "build": build}
    return out


def _entry(p: dict, install: str) -> dict:
    return (p.get("receipt") or {}).get(install) or {}


def _lists(entry: dict, run_id: str, rev: int, chash: str | None) -> bool:
    r = (entry.get("runs") or {}).get(run_id)
    return isinstance(r, dict) and r.get("rev") == rev and chash is not None \
        and r.get("hash") == chash


def receipt_load_identity(pubs: list[dict], hit: dict, install: str) -> tuple[dict | None, str]:
    """The one publication a game "receipt" record of ``install`` proves it
    loaded (review P0-108), or None and why not. Its data generation must be a
    publication in the history, every publication of that generation must
    carry the same receipt entry for this installation (several may share a
    second), and that entry's fileSha and importedAt must be the ones the game
    reports. A later generation alone proves nothing."""
    if hit.get("state") != "ok":
        return None, f"the game could not read that receipt ({hit.get('state')})"
    if install in (hit.get("rejected") or []):
        return None, "the game rejected this installation's receipt entry"
    if not hit.get("file_sha"):
        return None, "the receipt the game loaded had no entry for this installation"
    same = [p for p in pubs if p["generated_at"] == hit.get("generated_at")]
    if not same:
        return None, "no publication of that data generation is in the history"
    entries = {json.dumps(_entry(p, install), sort_keys=True) for p in same}
    if len(entries) > 1:
        return None, (f"{len(same)} publications share that data generation with different"
                      " receipts")
    e = _entry(same[0], install)
    if e.get("fileSha") != hit["file_sha"] or int(e.get("importedAt") or 0) != \
            int(hit.get("imported_at") or -1):
        return None, "the receipt the game reports differs from the one published"
    return same[0], ""


def run_states(conn: sqlite3.Connection, limit: int = 100) -> list[dict]:
    """The states 4 to 7 of each run the app has, with the time each was
    observed (None: not observed). State 5 is the list of detected evidence
    problems (testcenter.run_evidence) and the values that were cut or
    unsupported: no problem detected is not completeness, and never test
    acceptance. States 6 and 7 are exact (review P0-108): 6 is the first
    publication whose receipt listed this run's revision AND content hash; 7
    is a game record of loading exactly such a publication (same generation,
    same installation entry, same fileSha and importedAt). Otherwise state 7
    is "not established", with the reason."""
    history_from = conn.execute("SELECT MIN(written_at) FROM sync_publish_log").fetchone()[0]
    out = []
    for (run_id, install, test, rev, state, imported, title, adhoc) in conn.execute(
            "SELECT run_id, install, test_id, rev, state, imported_at, title, adhoc FROM tc_run"
            " ORDER BY started_at DESC LIMIT ?", (limit,)).fetchall():
        ev = testcenter.run_evidence(conn, run_id)
        problems = [p for cls, items in ev["classes"].items() for p in items]
        values = ev.get("values_unavailable") or {}
        cut = int(ev.get("values_cut_or_unsupported") or 0)
        row = conn.execute("SELECT chash FROM tc_run_rev WHERE run_id=? AND rev=?",
                           (run_id, rev)).fetchone()
        chash = row[0] if row else None
        # every publication naming this run, however old (review B1: no cap)
        naming = _publications(conn, "WHERE outcome='written' AND instr(receipt, ?) > 0",
                               (json.dumps(run_id),), limit=None)
        listing = sorted((p for p in naming if _lists(_entry(p, install), run_id, rev, chash)),
                         key=lambda p: (p["generated_at"], p["written_at"]))
        published = listing[0] if listing else None
        if published:
            seen, why, status = None, "the game has not reported loading it", "not_established"
        elif history_from is None or (imported is not None and history_from > imported):
            seen, why, status = None, ("the publication history does not reach back to this"
                                       " run's import"), "unknown"
        else:
            seen, why, status = None, "not published yet", "not_published"
        if published:
            for hit_row in conn.execute(
                    f"SELECT {_HIT_COLUMNS} FROM tc_event WHERE install=? AND kind='receipt'"
                    " ORDER BY at, seq", (install,)).fetchall():
                hit = _receipt_hit(*hit_row)
                if (hit.get("generated_at") or 0) < published["generated_at"]:
                    continue
                same = _publications(conn, "WHERE outcome='written' AND generated_at=?",
                                     (hit.get("generated_at"),), limit=None)
                pub, reason = receipt_load_identity(same, hit, install)
                if pub is not None and _lists(_entry(pub, install), run_id, rev, chash):
                    seen = {"generated_at": hit["generated_at"], "at": hit["at"],
                            "app_seen_at": hit.get("app_seen_at"), "session": hit["session"],
                            "received": hit.get("received"), "kept": hit.get("kept"),
                            "mismatch": hit.get("mismatch")}
                    why, status = "", "established"
                    break
                if reason:
                    why = reason
                else:
                    why = "the receipts the game loaded later did not list this revision"
        out.append({"run_id": run_id, "install": install, "test_id": test, "rev": rev,
                    "state": state, "title": title if adhoc else "",
                    "imported_at": imported,
                    "checked": "problems_found" if problems else "no_problem_detected",
                    "problems": problems, "values_unavailable": cut,
                    "values_detail": values,
                    "published_at": published["generated_at"] if published else None,
                    "published_written_at": published["written_at"] if published else None,
                    "loaded": seen, "loaded_status": status,
                    "loaded_why": why})
    return out


def file_states(conn: sqlite3.Connection, files: list[Path] | None = None,
                now: int | None = None) -> list[dict]:
    """Each saved file the app knows or finds: state 3 (it changed after its
    last import) and the last import's outcome."""
    now = _now(now)
    known = {r[0]: r for r in conn.execute(
        "SELECT path, mtime_ns, status, attempts, error, read_error, read_error_at, last_ok_at,"
        " installs FROM tc_file_state")}
    paths = sorted(set(known) | {str(f) for f in (files or [])})
    out = []
    for path in paths:
        row = known.get(path)
        current = None
        if files is not None and path in {str(f) for f in files}:
            try:
                current = Path(path).stat().st_mtime_ns
            except OSError:
                current = None
        imported_mtime = int(row[1]) if row and str(row[1]).isdigit() else None
        waiting = current is not None and (imported_mtime is None or current != imported_mtime)
        last = conn.execute("SELECT checked_at, outcome, error, new, duplicates, conflicts,"
                            " rejected FROM sync_import_log WHERE path=? ORDER BY id DESC"
                            " LIMIT 1", (path,)).fetchone()
        out.append({
            "path": path, "found": current is not None if files is not None else None,
            "modified_at": int(current / 1e9) if current else None,
            "waiting_for_import": waiting,
            "waiting_minutes": (now - int(current / 1e9)) / 60 if waiting and current else 0,
            "status": row[2] if row else "never", "attempts": row[3] if row else 0,
            "error": row[4] if row else None, "read_error": row[5] if row else None,
            "last_ok_at": row[7] if row else None,
            "installs": json.loads(row[8]) if row and row[8] else [],
            "last_check": dict(zip(("at", "outcome", "error", "new", "duplicates",
                                    "conflicts", "rejected"), last)) if last else None})
    return out


def compatibility(conn: sqlite3.Connection, installed: str | None) -> dict:
    """What the app reads and writes, the installed Price Broker and the
    version the newest evidence was written with."""
    seen = _addon_versions(conn)
    newest = max(seen.values(), key=lambda x: x["at"]) if seen else None
    layout_rejects = conn.execute("SELECT COUNT(*) FROM tc_rejected WHERE reason LIKE"
                                  " 'layout %'").fetchone()[0]
    problems = []
    if installed and version_key(installed) and \
            version_key(installed) < version_key(MIN_PRICE_BROKER):
        problems.append(("error", f"Price Broker {installed} is installed; the Test Center and"
                         f" its receipt need {MIN_PRICE_BROKER} or newer",
                         "Update Price Broker (sidebar button), then /reload in the game."))
    elif installed and version_key(installed) and \
            version_key(installed) < version_key(B2A_PRICE_BROKER):
        problems.append(("info", f"Price Broker {installed} is installed; {B2A_PRICE_BROKER}"
                         " adds purchase ids and per-entry counts of the buy list (the"
                         " Bought column). Everything else works with the version installed",
                         "Update Price Broker from the sidebar, then exit and restart WoW"
                         " (a /reload does not load the new files)."))
    if newest and installed and version_key(newest["version"]) and version_key(installed) \
            and version_key(newest["version"]) != version_key(installed):
        problems.append(("warning", f"The newest evidence was written by Price Broker"
                         f" {newest['version']}, but {installed} is installed",
                         "If you just updated, /reload or restart the game so it runs the"
                         " installed version."))
    if layout_rejects:
        problems.append(("error", f"{layout_rejects} run record(s) have a layout this app"
                         " cannot read", "Update the app and Price Broker together."))
    try:
        schema = testcatalog.load()["schema"]
    except testcatalog.CatalogError:
        schema = None
    return {"app_reads": {"run_layout": testcenter.LAYOUT, "receipt_layout": testcenter.LAYOUT,
                          "catalog_schema": schema, "sync_layout": SYNC_LAYOUT},
            "min_price_broker": MIN_PRICE_BROKER, "installed": installed,
            "seen": seen, "newest_seen": newest, "problems": problems,
            "state": "incompatible" if any(p[0] == "error" for p in problems)
            else ("check" if any(p[0] == "warning" for p in problems)
                  else ("compatible" if installed or newest else "unknown"))}


def scanner_state(conn: sqlite3.Connection, region: str = "") -> list[dict]:
    """The newest scan the app imported per auction house of the Scanner
    (addon_scans): when it was taken, complete or not, auctions counted vs
    kept, when the app imported it. A scan the game has not saved, or the
    app has not imported, is not here (seen only in the game)."""
    try:
        rows = conn.execute(
            "SELECT house_label, started_at, status, auction_count, rows_stored, imported_at,"
            " matched FROM addon_scans s WHERE (? = '' OR region = ?) AND started_at ="
            " (SELECT MAX(started_at) FROM addon_scans t WHERE t.house_label = s.house_label"
            " AND (? = '' OR t.region = ?)) ORDER BY started_at DESC",
            (region, region, region, region)).fetchall()
    except sqlite3.OperationalError:
        return []
    return [dict(zip(("house", "scan_at", "status", "count", "stored", "imported_at",
                      "matched"), r)) for r in rows]


def journal_state(conn: sqlite3.Connection, region: str = "") -> dict:
    """The Decision Journal as the app holds it: last import per install and
    unresolved conflicts (the journal's own ack, journalAck, is unchanged)."""
    try:
        installs = {i: {"first": f, "last": la} for i, f, la in conn.execute(
            "SELECT install, first_imported_at, last_imported_at FROM dj_install WHERE"
            " (? = '' OR region = ?)", (region, region))}
        conflicts = conn.execute("SELECT COUNT(*) FROM dj_conflict WHERE resolved_at IS NULL"
                                 " AND (? = '' OR region = ?)", (region, region)).fetchone()[0]
    except sqlite3.OperationalError:
        return {"available": False}
    from .decisionjournal import ack_loads
    # 10G.4-B (I-1): stage 7 of the journal, from the game's own ack-load lines
    loads = {i: v[-1] for i, v in ack_loads(conn, region).items() if v}
    return {"available": True, "installs": installs, "conflicts": conflicts,
            "ack_loaded": loads}


def ack_load_text(a: dict) -> str:
    """One journal ack-load line in words: what the game found at that load
    (decisionjournal.ACK_LOAD_STATES), never more than it says."""
    state, gen = a.get("state"), _t(a.get("generated_at"))
    if state == "no_data":
        return "no app data was loaded: nothing could be acknowledged."
    if state == "no_ack":
        return (f"the app data of {gen} was loaded; it held no journal acknowledgement for this"
                f" install ({a['ring_after']} record(s) kept).")
    if state == "ack_invalid":
        return (f"the app data of {gen} was loaded; its acknowledgement for this install could"
                f" not be read ({a['ring_after']} record(s) kept).")
    if state == "no_match":
        return (f"the app data of {gen} was loaded with a valid acknowledgement that named none"
                f" of the {a['ring_before']} record(s) in the game (all kept).")
    if state != "applied":   # stored by a build before the states (never released)
        return (f"the app data of {gen} was loaded: {a['acked']} record(s) acknowledged,"
                f" {a['released']} released (this build did not record what it found).")
    return (f"the acknowledgement in the app data of {gen} was applied: {a['acked']} record(s)"
            f" acknowledged, {a['released']} released, {a['ring_after']} kept.")


def _issue(id_, severity, what, why, affects, action, now) -> dict:
    assert severity in SEVERITIES and all(a in AFFECTS for a in affects)
    return {"id": id_, "severity": severity, "what": what, "why": why,
            "affects": list(affects), "action": action, "checked_at": now}


GENERATED_AT = re.compile(rb"generatedAt\s*=\s*(\d+)")


def data_file_generation(path: Path | None) -> int | None:
    """The generatedAt of the Data.lua in AddOns (read from its first 64 KB),
    or None when it cannot be read."""
    try:
        with open(path, "rb") as fh:   # type: ignore[arg-type]
            m = GENERATED_AT.search(fh.read(65536))
        return int(m.group(1)) if m else None
    except (OSError, TypeError):
        return None


def history_state(conn: sqlite3.Connection, data_file: Path | None = None) -> dict:
    """How complete the sync history is (review P1-109): when it starts,
    recorded gaps (writes that failed), imports the file states know but the
    history lacks, and whether the Data.lua in AddOns is a publication the
    history has. An absent row is never proof that nothing happened."""
    first = conn.execute("SELECT MIN(t) FROM (SELECT MIN(checked_at) t FROM sync_import_log"
                         " UNION ALL SELECT MIN(written_at) FROM sync_publish_log)").fetchone()[0]
    gaps = [dict(zip(("at", "what"), r)) for r in conn.execute(
        "SELECT checked_at, error FROM sync_import_log WHERE outcome='history_gap'"
        " ORDER BY id DESC LIMIT 10")]
    missing_imports = []
    for path, last_ok in conn.execute("SELECT path, last_ok_at FROM tc_file_state"
                                      " WHERE last_ok_at IS NOT NULL"):
        if first is None or last_ok < first:
            continue
        has = conn.execute("SELECT 1 FROM sync_import_log WHERE path=? AND outcome='ok' AND"
                           " checked_at >= ?", (path, last_ok)).fetchone()
        if not has:
            missing_imports.append({"path": path, "at": last_ok})
    on_disk = data_file_generation(data_file) if data_file else None
    known = on_disk is not None and conn.execute(
        "SELECT 1 FROM sync_publish_log WHERE generated_at=? AND outcome='written'",
        (on_disk,)).fetchone() is not None
    return {"starts_at": first, "gaps": gaps, "missing_imports": missing_imports,
            "data_file": str(data_file) if data_file else None,
            "data_file_generation": on_disk,
            "data_file_in_history": known if on_disk is not None else None,
            "complete": not gaps and not missing_imports
            and (on_disk is None or known)}


def report(conn: sqlite3.Connection, files: list[Path] | None = None,
           installed: str | None = None, now: int | None = None, region: str = "",
           data_file: Path | None = None) -> dict:
    """The Sync & health page (read only). ``data_file``: the Data.lua in
    AddOns, to check that the history knows the publication the game reads."""
    now = _now(now)
    if not _available(conn):
        return {"available": False, "generated_at": now}
    fstates = file_states(conn, files, now)
    runs = run_states(conn)
    pubs = _publications(conn)
    written = [p for p in pubs if p["outcome"] == "written"]
    last_pub = written[0] if written else None
    last_try = pubs[0] if pubs else None
    imports = [dict(zip(("path", "checked_at", "file_mtime", "outcome", "error", "records",
                         "new", "duplicates", "conflicts", "rejected", "runs"), r))
               for r in conn.execute(
                   "SELECT path, checked_at, file_mtime, outcome, error, records, new, duplicates,"
                   " conflicts, rejected, runs FROM sync_import_log ORDER BY id DESC LIMIT 30")]
    last_import = conn.execute("SELECT MAX(imported_at) FROM tc_event").fetchone()[0]
    loaded = _receipts_loaded(conn)
    compat = compatibility(conn, installed)
    conflicts = conn.execute("SELECT COUNT(*) FROM (SELECT DISTINCT part, key, other_sha256"
                             " FROM tc_conflict)").fetchone()[0]
    rejected = conn.execute("SELECT COUNT(*) FROM tc_rejected").fetchone()[0]

    issues = []
    for f in fstates:
        name = Path(f["path"]).name
        if f["read_error"]:
            issues.append(_issue("file_unreadable", "error", f"{name} could not be read",
                                 f["read_error"], ("testing", "evidence"),
                                 "Close the game or wait for it to finish writing; the app"
                                 " tries again at the next check.", now))
        if f["status"] in ("error", "gave_up"):
            issues.append(_issue("import_failed", "error",
                                 f"The Test Center import of {name} failed ({f['status']},"
                                 f" attempt {f['attempts']})", f["error"] or "unknown",
                                 ("testing", "evidence"),
                                 "See the Log; the records stay in the game (nothing is"
                                 " acknowledged).", now))
        if f["waiting_for_import"] and f["waiting_minutes"] >= IMPORT_WAIT_MINUTES:
            issues.append(_issue("import_waiting", "warning",
                                 f"{name} changed {int(f['waiting_minutes'])} min ago and is not"
                                 " imported yet", "the in-game import runs every few minutes",
                                 ("testing", "evidence"), "Press Import in-game.", now))
    if last_import and (last_pub is None or last_pub["generated_at"] < last_import):
        hours = (now - last_import) / 3600
        issues.append(_issue(
            "receipt_not_published", "warning" if hours >= RECEIPT_WAIT_HOURS else "info",
            "Imported records are not in a receipt yet",
            "the receipt goes out with the next price update (Data.lua is written after a"
            " download's statistics)", ("testing", "evidence"),
            "Wait for the next price update, or send the prices now (Settings, Price Broker),"
            " then /reload in the game.", now))
    history = history_state(conn, data_file)
    if not history["complete"]:
        parts = []
        if history["gaps"]:
            parts.append(history["gaps"][0]["what"])
        if history["missing_imports"]:
            parts.append(f"{len(history['missing_imports'])} successful import(s) not in it")
        if history["data_file_in_history"] is False:
            parts.append(f"the Data.lua in AddOns (data of"
                         f" {_t(history['data_file_generation'])}) is not in it")
        issues.append(_issue("history_incomplete", "warning",
                             "The sync history is incomplete",
                             "; ".join(parts) + ": a missing row is not proof that nothing"
                             " happened", ("testing", "evidence"),
                             "Nothing is lost from the evidence. States 6 and 7 of the runs"
                             " affected may show as not established; the next import and"
                             " price update are recorded again.", now))
    if last_try and last_try["outcome"] == "failed":
        issues.append(_issue("publication_failed", "error",
                             "The last Data.lua could not be written",
                             last_try["error"] or "unknown", ("trading", "testing"),
                             "See Settings > Price Broker; the game keeps the last good file.",
                             now))
    if conflicts:
        issues.append(_issue("conflicts", "warning",
                             f"{conflicts} record(s) conflict with what the app stored",
                             "same identity, other content: kept apart, never acknowledged",
                             ("evidence",), "Nothing to do in the game; see Validation Center"
                             " for the runs affected.", now))
    if rejected:
        issues.append(_issue("rejected", "warning", f"{rejected} record(s) could not be read",
                             "not in the format the Test Center writes", ("evidence",),
                             "Kept apart with their position; report it with the Log.", now))
    for inst, hits in loaded.items():
        h = hits[0]
        if h["kept"] is not None and h["kept"] >= BUFFER_WARN_SHARE * 2000:
            issues.append(_issue("buffer_filling", "warning",
                                 f"The game's evidence buffer held {h['kept']} of 2000 records"
                                 f" at its load of {_t(h['at'])}",
                                 "when it is full, detail capture stops", ("testing", "evidence"),
                                 "Let the app import and publish a receipt, then /reload.", now))
        if h["mismatch"]:
            issues.append(_issue("mismatch", "warning",
                                 f"At its load of {_t(h['at'])} the game kept {h['mismatch']}"
                                 " record(s) that differ from what the app stored",
                                 "same identity, other content", ("evidence",),
                                 "Nothing to do in the game; they are kept, never removed.",
                                 now))
        if h["state"] == "malformed":
            issues.append(_issue("receipt_unreadable", "error",
                                 "The game could not read the app's receipt",
                                 "a receipt it cannot read acknowledges nothing",
                                 ("testing", "evidence"), "Update the app and Price Broker"
                                 " together.", now))
    for sev, what, action in compat["problems"]:
        issues.append(_issue("version_update" if sev == "info" else "version", sev, what,
                             "an update is worth it; nothing is refused" if sev == "info"
                             else "versions must match the formats",
                             ("testing", "evidence"), action, now))
    scanner = scanner_state(conn, region)
    for sc in scanner:
        if sc["status"] != "complete":
            issues.append(_issue("scan_incomplete", "warning",
                                 f"The newest {sc['house']} scan the app imported is"
                                 f" {sc['status'] or 'of unknown status'} ({_t(sc['scan_at'])})",
                                 "an incomplete scan is never used as a complete one",
                                 ("trading",), "Scan again in the game when the Scanner says it"
                                 " is ready, then /reload so the game saves it.", now))
    journal = journal_state(conn, region)
    if journal.get("conflicts"):
        issues.append(_issue("journal_conflicts", "warning",
                             f"{journal['conflicts']} Decision Journal record(s) conflict with"
                             " what the app stored", "kept apart, not acknowledged",
                             ("evidence",), "Nothing to do in the game; see Validation Center,"
                             " Decision Journal.", now))
    from . import wonmails
    won = wonmails.summary(conn, region)
    if won.get("unlinked"):
        reasons = ", ".join(f"{n} {r.replace('_', ' ')}" for r, n in
                            sorted(won["by_reason"].items()) if r != "one_purchase")
        issues.append(_issue("won_mails_unlinked", "info",
                             f"{won['unlinked']} won auction mail(s) are not linked to a"
                             f" purchase ({reasons})",
                             "a mail is linked only when exactly one purchase fits it; the"
                             " others are kept as evidence with their reason",
                             ("evidence",), "Nothing to do; see Won auction mails below.",
                             now))
    order = {s: i for i, s in enumerate(SEVERITIES)}
    issues.sort(key=lambda i: order[i["severity"]])
    stages = _stages(fstates, runs, last_pub, loaded)
    newest_loaded = max((h for hs in loaded.values() for h in hs if h["state"] == "ok"),
                        key=lambda h: (h["generated_at"] or 0), default=None)
    return {"available": True, "generated_at": now, "files": fstates, "runs": runs,
            "imports": imports, "publications": pubs[:30], "last_publication": last_pub,
            "last_import_at": last_import, "newest_loaded": newest_loaded,
            "compatibility": compat, "issues": issues, "scanner": scanner,
            "journal": journal, "conflicts": conflicts, "won_mails": won,
            "rejected": rejected, "stages": stages, "history": history,
            "note": "Each step is shown with the time the app observed it. States 1 and 2"
                    " (recorded, saved) are seen only in the game; state 7 (the game loaded the"
                    " receipt) is seen only after the game's next save and import. Nothing is"
                    " real time."}


def _t(ts) -> str:
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts)) if ts else "-"


# ---- the "sync" field of Data.lua -------------------------------------------------------

def for_game(conn: sqlite3.Connection, generated_at: int, region: str = "") -> dict:
    """What the game's Sync & health section needs (SyncUI.lua): per install,
    the app's newest import of a file holding it, the highest seq it stored
    per session (records listed there but not acknowledged are a conflict,
    never "waiting"), and each run's revision and checked state. Empty when
    the app has nothing to say."""
    from . import __version__
    if not _available(conn):
        return {}
    out: dict = {"v": SYNC_LAYOUT, "gen": int(generated_at), "app": __version__,
                 "compat": {"addonMin": MIN_PRICE_BROKER, "tcLayout": testcenter.LAYOUT,
                            "receipt": testcenter.LAYOUT},
                 "limits": {"dataOldHours": float(DATA_OLD_HOURS),
                            "bufferWarn": float(BUFFER_WARN_SHARE)},
                 "installs": {}}
    rows = conn.execute("SELECT path, installs, last_ok_at, last_ok_sha256, mtime_ns FROM"
                        " tc_file_state WHERE last_ok_at IS NOT NULL ORDER BY last_ok_at DESC,"
                        " path").fetchall()
    newest: dict[str, tuple] = {}
    for path, installs, at, sha, mtime in rows:
        for inst in json.loads(installs or "[]"):
            newest.setdefault(inst, (at, sha, mtime))
    out["scanner"] = {str(sc["house"]): {
        "scanAt": int(sc["scan_at"] or 0), "status": str(sc["status"] or "unknown"),
        "count": int(sc["count"] or 0), "stored": int(sc["stored"] or 0),
        "importedAt": int(sc["imported_at"] or 0)} for sc in scanner_state(conn, region)[:6]}
    js = journal_state(conn, region)
    out["journal"] = {str(i): int(v["last"] or 0) for i, v in
                      sorted((js.get("installs") or {}).items(),
                             key=lambda kv: -(kv[1]["last"] or 0))[:8]}
    runs = {r["run_id"]: r for r in run_states(conn, limit=MAX_RUNS_FOR_GAME * 4)}
    for inst, (at, sha, mtime) in sorted(newest.items(), key=lambda kv: -kv[1][0])[
            :testcenter.RECEIPT_MAX_INSTALLS]:
        seen = {}
        for session, top in conn.execute(
                "SELECT session, MAX(seq) FROM tc_event WHERE install=? GROUP BY session"
                " ORDER BY MAX(at) DESC LIMIT ?", (inst, MAX_SESSIONS_FOR_GAME)):
            seen[session] = int(top)
        rr = {}
        for rid, r in runs.items():
            if r["install"] == inst and len(rr) < MAX_RUNS_FOR_GAME:
                rr[rid] = (f"{int(r['rev'])}:"
                           + ("ok" if r["checked"] == "no_problem_detected"
                              else f"p{len(r['problems'])}")
                           + (f"v{r['values_unavailable']}" if r["values_unavailable"]
                              else ""))
        out["installs"][inst] = {
            "importedAt": int(at), "fileSha": str(sha or "")[:16],
            "fileAt": int(int(mtime) / 1e9) if str(mtime or "").isdigit() else 0,
            "seen": seen, "runs": rr}
    return out


def sync_lua(s: dict) -> list[str]:
    """The sync field's lines in Data.lua (after the receipt)."""
    if not s:
        return []

    def q(v) -> str:
        return json.dumps(str(v), ensure_ascii=False)

    def num(v) -> str:
        return repr(float(v)) if isinstance(v, float) else str(int(v))
    c, lim = s["compat"], s["limits"]
    lines = [f"  sync = {{ v = {int(s['v'])}, gen = {int(s['gen'])}, app = {q(s['app'])},",
             f"    compat = {{ addonMin = {q(c['addonMin'])}, tcLayout = {int(c['tcLayout'])},"
             f" receipt = {int(c['receipt'])} }},",
             "    limits = { " + ", ".join(f"{k} = {num(v)}" for k, v in sorted(lim.items()))
             + " },", "    installs = {"]
    for inst, e in sorted(s["installs"].items()):
        lines.append(f"      [{q(inst)}] = {{ importedAt = {int(e['importedAt'])},"
                     f" fileAt = {int(e['fileAt'])}, fileSha = {q(e['fileSha'])},")
        lines.append("        seen = { " + ", ".join(f"[{q(k)}] = {int(v)}" for k, v in
                                                     sorted(e["seen"].items())) + " },")
        lines.append("        runs = { " + ", ".join(f"[{q(k)}] = {q(v)}" for k, v in
                                                     sorted(e["runs"].items())) + " },")
        lines.append("      },")
    lines.append("    },")
    lines.append("    scanner = {")
    for house, sc in sorted((s.get("scanner") or {}).items()):
        lines.append(f"      [{q(house)}] = {{ scanAt = {int(sc['scanAt'])},"
                     f" status = {q(sc['status'])}, count = {int(sc['count'])},"
                     f" stored = {int(sc['stored'])}, importedAt = {int(sc['importedAt'])} }},")
    lines.append("    },")
    lines.append("    journal = { " + ", ".join(f"[{q(k)}] = {int(v)}" for k, v in
                                               sorted((s.get("journal") or {}).items())) + " },")
    lines.append("  },")
    return lines


STAGES = ("Recorded in game memory", "Saved to disk", "Waiting for import",
          "Imported by the app", "Integrity checks performed", "Receipt published",
          "Receipt loaded by the addon")
KIND_WORD = {"observed": "observed", "inferred": "inferred", "unknown": "unknown",
             "unavailable": "not visible to the app"}


def _stages(files: list, runs: list, last_pub: dict | None, loaded: dict) -> list[dict]:
    """The seven stages of UX-21 as the app can know them, each with how it
    knows (observed, inferred, unknown, unavailable) and the time it observed
    it. Integrity checks (5) are never test acceptance."""
    waiting = [f for f in files if f["waiting_for_import"]]
    unseen = [f for f in files if f["found"] is None]
    out = [("unavailable", "only the game sees its memory"),
           ("unavailable", "the game saves at a reload or logout; the app sees the file"
                           " only when it changes (stage 3)")]
    if waiting:
        out.append(("observed", f"{len(waiting)} saved file(s) changed after their last import"))
    elif unseen or not files:
        out.append(("unknown", "no saved file checked yet"))
    else:
        out.append(("observed", "no saved file waiting"))
    imported = [r for r in runs if r["imported_at"]]
    out.append(("observed", f"{len(imported)} run(s) imported, newest"
                f" {_t(max((r['imported_at'] for r in imported), default=None))}")
               if imported else ("observed", "no run imported yet"))
    bad = sum(1 for r in runs if r["checked"] == "problems_found")
    cut = sum(1 for r in runs if r.get("values_unavailable"))
    out.append(("observed", f"{len(runs) - bad} run(s) with no problem detected, {bad} with"
                f" problems, {cut} with argument values cut or unsupported; integrity checks"
                " are not test acceptance") if runs else
               ("observed", "no run checked yet"))
    out.append(("observed", f"last Data.lua with a receipt written {_t(last_pub['generated_at'])}")
               if last_pub else ("observed", "no receipt written yet"))
    est = [r for r in runs if r.get("loaded_status") == "established"]
    pend = [r for r in runs if r.get("loaded_status") == "not_established"]
    if est:
        out.append(("observed", f"{len(est)} run(s) whose exact receipt the game reported"
                    f" loading (seen late, after its next save and import); {len(pend)} not"
                    " established"))
    else:
        out.append(("unknown", f"not established for any run ({len(pend)} published); the"
                    " game's report is seen only after its next save and import"))
    return [{"n": i + 1, "name": STAGES[i], "kind": k, "text": t}
            for i, (k, t) in enumerate(out)]


# ---- the app page ------------------------------------------------------------------

STATE_TEXT = {"no_problem_detected": "no problem detected (not proof of completeness)",
              "problems_found": "problems found"}
SEVERITY_MARK = {"error": "[!] Error", "warning": "[~] Warning", "info": "[i] Info"}


def render_html(r: dict) -> str:
    """The Sync & health page as simple HTML. Every state carries the time it
    was observed or says that it was not observed; text marks carry the
    severity (never colour alone)."""
    from html import escape as e
    if not r.get("available"):
        return ("<p>Sync & health is not available: this database is from an older version"
                " (it comes with the next database update).</p>")
    out = [f"<p><i>{e(r['note'])}</i></p>", "<h3>What needs you</h3>"]
    stages = ["<h3>The seven stages (as the app knows them)</h3><table cellpadding='3'>"]
    for st in r.get("stages") or []:
        stages.append("<tr>" + "".join(f"<td>{e(str(v))}</td>" for v in (
            st["n"], st["name"], KIND_WORD[st["kind"]], st["text"])) + "</tr>")
    stages.append("</table>")
    issues = r.get("issues") or []
    if not issues:
        out.append("<p>No problem detected (this is not proof that every record arrived).</p>")
    for i in issues:
        out.append(f"<p><b>{e(SEVERITY_MARK[i['severity']])}: {e(i['what'])}.</b> "
                   f"Why: {e(str(i['why']))}. Affects: {e(', '.join(i['affects']))}."
                   f" <b>Do:</b> {e(i['action'])} <span style='color:#777'>(checked"
                   f" {e(_t(i['checked_at']))})</span></p>")
    out.extend(stages)
    out.append("<h3>Saved files (state 3: waiting for the app import)</h3>")
    for f in r.get("files") or []:
        found = {True: "found", False: "NOT FOUND", None: "not checked"}[f["found"]]
        line = (f"{f['path']}: {found}; modified {_t(f['modified_at'])}; Test Center import"
                f" {f['status']}")
        if f["waiting_for_import"]:
            line += f"; changed since its last import ({int(f['waiting_minutes'])} min): waiting"
        if f.get("last_ok_at"):
            line += f"; last successful import {_t(f['last_ok_at'])}"
        if f.get("read_error"):
            line += f"; read error: {f['read_error']}"
        if f["status"] in ("error", "gave_up"):
            line += f"; attempt {f['attempts']}: {f['error']} (retried at the next check up to" \
                    f" {testcenter.MAX_ATTEMPTS} times)"
        out.append(f"<p>{e(line)}</p>")
    if not r.get("files"):
        out.append("<p>No Price Broker saved file found or imported yet.</p>")
    lp = r.get("last_publication")
    nl = r.get("newest_loaded")
    h = r.get("history") or {}
    out.append("<h3>History</h3><p>" + e(
        (f"Recorded since {_t(h.get('starts_at'))}" if h.get("starts_at") else
         "Nothing recorded yet") + ". " + ("Complete as far as the app can check." if
                                           h.get("complete") else "INCOMPLETE (see above).")
        + " A missing row is not proof that nothing happened.") + "</p>")
    out.append("<h3>Receipt to the game (states 6 and 7)</h3><p>"
               + e(f"Last Data.lua written: {_t(lp['generated_at'])} (app {lp['app_version']})"
                   if lp else "No Data.lua written by this version yet") + ". "
               + e(f"Newest Data.lua the game says it loaded: the data of"
                   f" {_t(nl['generated_at'])}, at {_t(nl['at'])} in the game, seen by the"
                   f" app {_t(nl.get('app_seen_at'))}. Which runs that receipt really"
                   " acknowledged is in the table below (a later Data.lua alone proves"
                   " nothing)" if nl else
                   "The game has not yet reported loading a Data.lua") + ".</p>")
    out.append("<h3>Runs (states 4 to 7)</h3>")
    runs = r.get("runs") or []
    if runs:
        out.append("<table cellpadding='3'><tr><th>Test</th><th>Run</th><th>Rev.</th>"
                   "<th>Imported by the app (4)</th><th>Integrity checks (5)</th>"
                   "<th>Receipt published (6): data of / written</th>"
                   "<th>Receipt loaded (7): in game / seen by the app</th></tr>")
        for x in runs:
            lo = x["loaded"]
            loaded = (f"data of {_t(lo['generated_at'])}: {_t(lo['at'])} / {_t(lo['app_seen_at'])}"
                      if lo else ("not established: " if x["loaded_status"] == "not_established"
                                  else "") + x["loaded_why"])
            checked = STATE_TEXT[x["checked"]] + (f" ({len(x['problems'])})"
                                                  if x["problems"] else "") + (
                f"; {x['values_unavailable']} record(s) with values cut or unsupported"
                if x.get("values_unavailable") else "")
            out.append("<tr>" + "".join(f"<td>{e(str(v))}</td>" for v in (
                x["test_id"] + (f" ({x['title']})" if x["title"] else ""), x["run_id"], x["rev"],
                _t(x["imported_at"]), checked,
                f"{_t(x['published_at'])} / {_t(x['published_written_at'])}"
                if x["published_at"] else ("unknown: the history does not reach back"
                                           if x["loaded_status"] == "unknown" else "not yet"),
                loaded)) + "</tr>")
        out.append("</table>")
    else:
        out.append("<p>No Test Center run imported yet.</p>")
    out.append("<h3>Import history</h3><table cellpadding='3'><tr><th>Checked</th><th>File"
               " saved</th><th>Result</th><th>Records</th><th>New</th><th>Duplicates</th>"
               "<th>Conflicts</th><th>Rejected</th></tr>")
    for i in r.get("imports") or []:
        res = i["outcome"] + (f": {i['error']}" if i["error"] else "")
        out.append("<tr>" + "".join(f"<td>{e(str(v if v is not None else '-'))}</td>" for v in (
            _t(i["checked_at"]), _t(i["file_mtime"]), res, i["records"], i["new"],
            i["duplicates"], i["conflicts"], i["rejected"])) + "</tr>")
    out.append("</table><h3>Publication history (Data.lua)</h3><table cellpadding='3'><tr>"
               "<th>Data of</th><th>Result</th><th>App</th><th>Receipt</th></tr>")
    for p in r.get("publications") or []:
        rc = p["receipt"] or {}
        what = "; ".join(f"install {k}: {v['records']} record(s), {len(v['runs'])} run(s)"
                         for k, v in sorted(rc.items())) or "nothing to acknowledge"
        res = p["outcome"] + (f": {p['error']}" if p["error"] else "")
        out.append("<tr>" + "".join(f"<td>{e(str(v))}</td>" for v in (
            _t(p["generated_at"]), res, p["app_version"], what)) + "</tr>")
    out.append("</table><h3>Scanner (as imported by the app)</h3>")
    for sc in r.get("scanner") or []:
        out.append(f"<p>{e(str(sc['house']))}: newest scan {e(_t(sc['scan_at']))},"
                   f" {e(str(sc['status']))}, {sc['count'] or 0} auction(s) counted,"
                   f" {sc['stored'] or 0} kept in the file, imported"
                   f" {e(_t(sc['imported_at']))}.</p>")
    if not r.get("scanner"):
        out.append("<p>No Scanner scan imported yet.</p>")
    j = r.get("journal") or {}
    out.append("<h3>Decision Journal</h3>")
    if j.get("available"):
        for inst, v in sorted((j.get("installs") or {}).items()):
            out.append(f"<p>Install {e(inst)}: last import {e(_t(v['last']))}.</p>")
        out.append(f"<p>Unresolved conflicts: {j['conflicts']}.</p>")
        for inst, a in sorted((j.get("ack_loaded") or {}).items()):
            out.append(f"<p>Install {e(inst)}, last load {e(_t(a['at']))} (Price Broker"
                       f" {e(str(a['version']))}, build {e(str(a['build']))}): "
                       + e(ack_load_text(a)) + " Seen after the game's next save and import.</p>")
        if not j.get("ack_loaded"):
            out.append("<p>When the game loaded the journal receipt: not observed yet (needs"
                       " Price Broker with ack-load lines, then a save and an import).</p>")
    else:
        out.append("<p>Not available in this database.</p>")
    w = r.get("won_mails") or {}
    out.append("<h3>Won auction mails (purchase evidence)</h3>")
    if not w.get("available"):
        out.append("<p>Not available in this database.</p>")
    elif not w.get("total"):
        out.append("<p>No won auction mail imported yet.</p>")
    else:
        from .wonmails import REASONS
        out.append(f"<p>{w['total']} mail(s) from {e(_t(w['first_at']))} to"
                   f" {e(_t(w['last_at']))}: {w['linked']} linked to a purchase,"
                   f" {w['unlinked']} not linked. A mail never creates a purchase.</p>")
        out.append("<table cellpadding='3'><tr><th>Reason</th><th>Mails</th></tr>")
        for reason, n in sorted(w["by_reason"].items()):
            out.append(f"<tr><td>{e(REASONS.get(reason, reason))}</td><td>{n}</td></tr>")
        out.append("</table>")
        if w["unlinked_rows"]:
            out.append("<table cellpadding='3'><tr><th>Received</th><th>Character</th>"
                       "<th>Item</th><th>Qty</th><th>Paid</th><th>Why not linked</th></tr>")
            for u in w["unlinked_rows"]:
                out.append("<tr>" + "".join(f"<td>{e(str(v))}</td>" for v in (
                    _t(u["received_at"]), u["character"], u["item_name"] or u["item_id"],
                    u["quantity"], u["gross"], REASONS.get(u["reason"], u["reason"]))) + "</tr>")
            out.append("</table>")
    c = r.get("compatibility") or {}
    reads = c.get("app_reads") or {}
    seen = c.get("newest_seen")
    out.append("<h3>Versions</h3><p>" + e(
        f"This app reads run layout {reads.get('run_layout')}, writes receipt layout"
        f" {reads.get('receipt_layout')} and sync layout {reads.get('sync_layout')}, catalog"
        f" schema {reads.get('catalog_schema')}. Price Broker installed:"
        f" {c.get('installed') or 'unknown'} (needs {c.get('min_price_broker')} or newer);"
        f" newest evidence written by {seen['version'] if seen else 'unknown'}"
        f"{' (build ' + str(seen['build']) + ')' if seen and seen.get('build') else ''}."
        f" State: {c.get('state')}.") + "</p>")
    return "\n".join(out)
