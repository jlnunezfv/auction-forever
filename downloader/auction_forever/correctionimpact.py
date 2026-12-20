"""PR 7B: isolated statistics recomputation and the A2-01 correction impact engine.

An offline tool (Phase 0). It recomputes the item statistics of a backup in
a throw-away COPY of its three files, once per scenario, and compares them
item by item:

* ``S0``: the copy as it is, with the stored rollups (``prepare=False``).
  Acceptance: identical to the statistics stored in the backup.
* ``S0c`` (optional, ``--stored-code``): S0 computed by the statistics code
  of the commit that produced the stored statistics, in its own process,
  on the copy as stored (no migration). When the backup was made by older
  code, S0c is the acceptance test of the baseline and S0 against it shows
  the code drift.
* ``S0r``: the ended-auction rollups added up again from the auctions (the
  same rebuild every correction needs), with no correction. The baseline of
  every correction, so that a rebuild difference is never blamed on one.
* ``S1`` reappear, ``S2`` cap_units, ``S3`` both (pitbacktest.SCENARIOS),
  each against ``S0r``.

The corrections (A2-01, 04 §8.1 step 1), applied to the copy only:

* ``reappear``: an auction that ended and was seen again (``last_seen >=
  ended_at``) is re-opened, as the app would have done: its first end is
  undone (outcome, units counted at that end, cancel signal, chance of a
  sale), and it ends at the first API picture of its house after its last
  sighting, labelled by the app's own rule (``history.guess_outcome``) on
  the time left last seen. With no picture after its last sighting it is
  still listed.
* ``cap_units``: no auction sold more units than it listed
  (``sold_quantity <= start_quantity``).

Each run is computed with the settings of the run that produced the stored
statistics (``kpi_snapshot_runs``), in effect for the correction, the rollup
rebuild, the recompute and the export alike, and with the clock frozen at
its time, so that the same inputs give the same content. Nothing in the app
reads this module; it never opens the app's files, and a backup is only
copied.

Integrity (review P0-30/31/32): every scenario is bound to the full SHA-256
of the three backup files, the effective settings, the code and the
environment, and saved with a canonical content hash that is checked before
it is reused or compared. A backup holding data after the stored statistics
were computed, or statistics of mixed vintages, is refused. The work folder
is made by this tool (marker file), locked for one run at a time (a lock
already there is refused, never taken over), never overlaps the backup
folder, and each scenario's copy is a fresh, marked folder made in it and
deleted afterwards. The code is fingerprinted as the whole auction_forever
package.

Usage (one scenario per call, so that each fits a time limit; then the report)::

    python -m auction_forever.correctionimpact <backups> <stamp> --work <dir> --scenario S0
    ...                                                                      --scenario S3
    python -m auction_forever.correctionimpact <backups> <stamp> --work <dir> --out report.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shutil
import socket
import sqlite3
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from . import pitbacktest

REPORT_VERSION = 2
CORRECTIONS = pitbacktest.CORRECTIONS
# name -> (flags, rollups added up again)
RUNS = (("S0", (), False), ("S0r", (), True)) + tuple(
    (name, flags, True) for name, flags in pitbacktest.SCENARIOS[1:])
# PR 10B review §9 Q2: S1 with the units bought after a first end left out of
# sales_hourly (as the old code did) instead of put in the hour of the new end.
# Optional: in the report when computed.
SENSITIVITY_RUNS = (("S1u", ("reappear_untimed",), True),)
# provenance, not figures: when the run computed and which scan it read (PR A0)
SKIP_COLUMNS = ("computed_at", "snapshot_at")


def _label_runs() -> tuple:
    """PR 10E.2's label runs (labelintegrity.LABEL_RUNS): optional, never in
    the 7B report; the 7B scenarios and their results are unchanged."""
    from . import labelintegrity
    return labelintegrity.LABEL_RUNS
GROUPS = ("labels", "demand", "percentiles", "probabilities", "calibration",
          "expected_value", "recommendation", "other")


def group_of(column: str) -> str:
    """The comparison group of an item_kpis column (reporting only)."""
    c = column
    if c in ("ended_auctions", "auctions_with_sale", "sold_units", "expired_units",
             "cancelled_units", "cancel_share", "unknown_share", "miss_rate") \
            or c.startswith("my_"):
        return "labels"
    if c in ("own_offset", "own_expected", "shrink_weight", "meas_x"):
        return "calibration"
    if c.startswith(("net_", "evh_", "dp_", "flip_", "vendor_")):
        return "expected_value"
    if "prob" in c or c.startswith(("str_", "gear_chance", "low_chance")) or c == "grade":
        return "probabilities"
    if c.startswith(("rec_", "sell_", "listing_", "price_", "gear_", "wall", "queue_")) \
            or c in ("max_price", "curve_max", "reserve_price", "followed_up"):
        return "recommendation"
    if c in ("p25", "p50", "p75", "p90", "floor_price", "normal_min_price", "min_price_now",
             "market_low", "trend_3d_vs_14d", "trend_7d", "trend_30d", "volatility_day"):
        return "percentiles"
    if "demand" in c or "velocity" in c or c.startswith(("days_", "median_hours", "eta_",
                                                          "buy_", "units_")) \
            or c in ("elasticity", "listed_units", "half_life_h"):
        return "demand"
    return "other"


# -- the copy ---------------------------------------------------------------------------------
class ImpactError(Exception):
    """A work folder or backup the engine refuses to use."""


def _files(folder: Path, stamp: str) -> dict[str, Path]:
    paths = {part: Path(folder) / f"{part}-{stamp}.db" for part in ("history", "stats", "addon")}
    for path in paths.values():
        if not path.exists():
            raise ImpactError(f"{path.name} not found")
        if Path(str(path) + "-wal").exists():
            raise ImpactError(f"{path.name} has a -wal file: copy it first, never read it live")
    return paths


CHUNK = 1 << 22


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(CHUNK):
            h.update(block)
    return h.hexdigest()


def source_files(folder: Path, stamp: str) -> dict[str, dict]:
    """The full input manifest (review P0-30): name, size and the SHA-256 of
    every byte of each of the three files of the backup. Any change to any
    row (an auction, a rollup, a statistic) changes it, whatever the stamp
    and the source_identity say."""
    return {part: {"name": path.name, "bytes": path.stat().st_size, "sha256": file_sha256(path)}
            for part, path in _files(folder, stamp).items()}


def make_copy(folder: Path, stamp: str, dest: Path, expected: dict | None = None) -> Path:
    """The three files of the backup copied to dest (a folder this tool just
    made) as history.db, stats.db and addon.db (the names the app's code
    opens), each hashed while it is copied and checked against `expected`
    (the manifest the scenario is bound to), so that a file changed after
    the manifest was taken is never computed on. Returns history.db."""
    if _overlap(Path(folder), dest):
        raise ImpactError("the copy may not overlap the backup folder")
    dest.mkdir(parents=True, exist_ok=True)
    if any(p.name != COPY_MARKER for p in dest.iterdir()):
        raise ImpactError(f"the copy folder {dest.name} is not empty")
    for part, src in _files(folder, stamp).items():
        h = hashlib.sha256()
        with open(src, "rb") as fin, open(dest / f"{part}.db", "xb") as fout:
            while block := fin.read(CHUNK):
                h.update(block)
                fout.write(block)
        if expected is not None and h.hexdigest() != expected[part]["sha256"]:
            raise ImpactError(f"{src.name} changed after its fingerprint was taken")
    return dest / "history.db"


def schema_of(conn) -> int:
    row = pitbacktest._rows(conn, "SELECT value FROM meta WHERE key = 'schema_version'")
    return int(row[0][0]) if row else 0


def migrate_copy(history: Path) -> None:
    """A copy of an older backup brought to the current schema by the app's
    own migrations (HistoryDB opens it), as the app does at its next start.
    The same for every scenario; recorded in the inputs."""
    from .history import HistoryDB
    HistoryDB(history).close()


def connect_copy(history: Path) -> sqlite3.Connection:
    from . import dbfiles
    conn = dbfiles.connect(history)
    conn.execute("PRAGMA temp_store=memory")
    return conn


# -- the work folder (review P0-32) -----------------------------------------------------------
MARKER = ".correctionimpact"      # the work folder was made by this tool
LOCK = ".lock"                    # one run at a time in a work folder
OWN_FILES = ("inputs.json", MARKER, LOCK)


def _overlap(a: Path, b: Path) -> bool:
    """a and b are the same folder or one holds the other."""
    a, b = Path(a).resolve(), Path(b).resolve()
    return a == b or a in b.parents or b in a.parents


def claim_work(work: Path, folder: Path) -> None:
    """The work folder: made by this tool (or empty), never the backup
    folder, inside it or holding it. A folder that holds files but no
    marker of this tool is refused, so that no other folder is ever written
    to or cleaned."""
    if _overlap(work, folder):
        raise ImpactError("the work folder and the backup folder may not overlap")
    if work.exists() and not work.is_dir():
        raise ImpactError("the work folder is a file")
    if work.exists() and not (work / MARKER).exists():
        if any(work.iterdir()):
            raise ImpactError("the work folder holds files and was not made by this tool")
    work.mkdir(parents=True, exist_ok=True)
    marker = work / MARKER
    if not marker.exists():
        marker.write_text(json.dumps({"tool": "auction_forever.correctionimpact",
                                      "report_version": REPORT_VERSION}), encoding="utf-8")


def _alive(pid: int) -> bool:
    """Whether a process with this id runs on this computer.

    Never os.kill(pid, 0) on Windows: there signal 0 is CTRL_C_EVENT, which
    sends Ctrl+C to the whole console group (it stopped the Windows test run
    and so the exe build)."""
    if sys.platform == "win32":                    # pragma: no cover - Windows only
        return _alive_windows(pid)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:      # pragma: no cover - another user's process
        return True
    except OSError:              # pragma: no cover
        return True
    return True


def _alive_windows(pid: int) -> bool:             # pragma: no cover - Windows only
    if sys.platform != "win32":                    # mypy checks the rest on Windows only
        return True
    else:
        import ctypes
        from ctypes import wintypes
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE,
                                                ctypes.POINTER(wintypes.DWORD)]
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        process_query_limited_information = 0x1000
        still_active = 259
        error_access_denied = 5
        handle = kernel32.OpenProcess(process_query_limited_information, False, pid)
        if not handle:
            # access denied: the process exists but belongs to someone else
            return ctypes.get_last_error() == error_access_denied
        try:
            code = wintypes.DWORD()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return True
            return code.value == still_active
        finally:
            kernel32.CloseHandle(handle)


COPY_MARKER = ".correctionimpact-copy"   # a copy folder made by this tool


def new_copy_dir(work: Path, name: str) -> Path:
    """A fresh folder for one scenario's copy (mkdtemp in the work folder),
    marked at once as the tool's, so that only such folders are ever
    cleaned up after an interrupted run."""
    d = Path(tempfile.mkdtemp(prefix=f"copy-{name}-", dir=work))
    (d / COPY_MARKER).write_text(json.dumps({"tool": "auction_forever.correctionimpact",
                                             "scenario": name}), encoding="utf-8")
    return d


def _tool_copy(path: Path) -> bool:
    """A folder this tool made for a copy: named copy-*, holding its marker."""
    marker = path / COPY_MARKER
    if not (path.is_dir() and path.name.startswith("copy-") and marker.is_file()):
        return False
    try:
        return json.loads(marker.read_text(encoding="utf-8")).get("tool") \
            == "auction_forever.correctionimpact"
    except (OSError, ValueError):
        return False


def _tool_part(path: Path) -> bool:
    """A half-written scenario file of this tool (<scenario>.json.part)."""
    names = {n for n, _f, _r in RUNS + SENSITIVITY_RUNS} | {"S0c"}
    return path.is_file() and path.name.endswith(".json.part") \
        and path.name[:-len(".json.part")] in names


@contextmanager
def work_lock(work: Path):
    """One run at a time in a work folder: a lock file created exclusively
    (O_EXCL) with the pid and host, removed when the run ends. Review
    P0-32b: a lock that is already there is ALWAYS refused, even when its
    process seems gone (taking it over could race with another run taking
    it at the same moment); recovery is explicit: check that no run is
    active, then delete the lock file. Holding the lock, only leftovers that
    are demonstrably the tool's (marked copy folders, <scenario>.json.part)
    are removed; anything else is left alone."""
    path = work / LOCK
    me = {"pid": os.getpid(), "host": socket.gethostname()}
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        try:
            held = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            held = {}
        state = ""
        if held.get("host") == me["host"] and isinstance(held.get("pid"), int):
            state = (" its process is still running" if _alive(held["pid"])
                     else " its process is not running on this host (stale?)")
        raise ImpactError(f"the work folder is locked (lock {held or 'unreadable'};{state})."
                          " If no run is active, delete " + str(path) + " and run again"
                          ) from None
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(me, f)
    try:
        for leftover in sorted(work.iterdir()):
            if _tool_copy(leftover):
                shutil.rmtree(leftover, ignore_errors=True)
            elif _tool_part(leftover):
                leftover.unlink(missing_ok=True)
        yield
    finally:
        path.unlink(missing_ok=True)


def check_out(out: Path, folder: Path, work: Path) -> None:
    """The report goes to a .json file outside the backup folder and the
    work folder (never over a manifest, a scenario, a database or Lua)."""
    out = Path(out).resolve()
    if out.suffix.lower() != ".json":
        raise ImpactError("the report must be a .json file")
    for name, where in (("backup", folder), ("work", work)):
        if Path(where).resolve() in out.parents:
            raise ImpactError(f"the report may not be written into the {name} folder")


# -- the temporal preflight (review P0-31) -----------------------------------------------------
PREFLIGHT = (
    ("snapshots", "SELECT COUNT(*) FROM snapshots WHERE region = ? AND taken_at > ?"),
    ("auctions.first_seen", "SELECT COUNT(*) FROM auctions WHERE region = ? AND first_seen > ?"),
    ("auctions.last_seen", "SELECT COUNT(*) FROM auctions WHERE region = ? AND last_seen > ?"),
    ("auctions.ended_at", "SELECT COUNT(*) FROM auctions WHERE region = ? AND ended_at > ?"),
    ("my_auction_results.received_at",
     "SELECT COUNT(*) FROM my_auction_results WHERE region = ? AND received_at > ?"),
    ("my_auction_results.imported_at",
     "SELECT COUNT(*) FROM my_auction_results WHERE region = ? AND imported_at > ?"),
    ("my_posts.posted_at", "SELECT COUNT(*) FROM my_posts WHERE region = ? AND posted_at > ?"),
    ("addon_scans.started_at",
     "SELECT COUNT(*) FROM addon_scans WHERE region = ? AND started_at > ?"),
    ("kpi_daily.day", "SELECT COUNT(*) FROM kpi_daily WHERE region = ? AND day > ? / 86400"),
    ("kpi_hours.day", "SELECT COUNT(*) FROM kpi_hours WHERE region = ? AND day > ? / 86400"),
    ("kpi_to_sell.day", "SELECT COUNT(*) FROM kpi_to_sell WHERE region = ? AND day > ? / 86400"),
)


def preflight(conn, region: str, now: int) -> dict:
    """The backup holds nothing the stored run could not have seen: no row
    of the engine's inputs after the time of the stored statistics, and one
    statistical vintage (one computed_at) across every scope. Refused
    otherwise: this tool never filters later data out (it cannot prove that
    every reader of every table would have), so such a backup is not a
    faithful baseline. Returns the counts it checked (all zero)."""
    after = {}
    for name, sql in PREFLIGHT:
        rows = pitbacktest._rows(conn, sql, (region, now))
        after[name] = int(rows[0][0] or 0) if rows else None
    late = {k: v for k, v in after.items() if v}
    if late:
        raise ImpactError("the backup holds data after the stored statistics were computed: "
                          + ", ".join(f"{k} {v}" for k, v in sorted(late.items())))
    vintages = pitbacktest._rows(conn, "SELECT scope, MIN(computed_at), MAX(computed_at)"
                                 " FROM item_kpis WHERE region = ? GROUP BY scope ORDER BY 1",
                                 (region,))
    times = {t for _scope, lo, hi in vintages for t in (lo, hi)}
    if len(times) > 1:
        raise ImpactError("the stored statistics mix vintages (computed_at differs across"
                          f" scopes or rows: {', '.join(f'{s} {lo}-{hi}' for s, lo, hi in vintages)})")
    return {"rows_after_now": after, "scopes": [v[0] for v in vintages],
            "computed_at": sorted(times)}


def effective_settings(settings: dict) -> dict:
    """Every tuning parameter with the value in effect (defaults filled in),
    as this code applies them (tuning.clean)."""
    from . import tuning
    return tuning.clean(settings)


def environment() -> dict:
    return {"python": platform.python_version(), "implementation": platform.python_implementation(),
            "platform": sys.platform, "machine": platform.machine(),
            "sqlite": sqlite3.sqlite_version}


# -- the corrections ---------------------------------------------------------------------------
def correct(conn, region: str, flags: tuple) -> dict:
    """Applies the corrections to the copy. Returns, per correction, the rows
    changed and the items they belong to (attribution)."""
    out: dict = {}
    if "reappear" in flags or "reappear_untimed" in flags:
        # PR 10B: the one implementation of the A2-01 repair (lifecycle.py),
        # which also takes the phantom sales back from sales_hourly
        from . import lifecycle
        now = conn.execute("SELECT MAX(taken_at) FROM snapshots WHERE region = ?",
                           (region,)).fetchone()[0] or 0
        out["reappear"] = lifecycle.repair(
            conn, region, int(now), "none" if "reappear_untimed" in flags else "new_end")
    label = tuple(f for f in flags if not f.startswith(("reappear", "cap_units")))
    if label:
        # PR 10E.2: offline label rules (labelintegrity.apply_rules), copy only
        from . import labelintegrity
        now = conn.execute("SELECT MAX(taken_at) FROM snapshots WHERE region = ?",
                           (region,)).fetchone()[0] or 0
        out["labels"] = labelintegrity.apply_rules(conn, region, int(now), label)
    if "cap_units" in flags:
        rows = conn.execute(
            "SELECT item_id, sold_quantity - start_quantity FROM auctions WHERE region = ?"
            " AND sold_quantity > start_quantity", (region,)).fetchall()
        conn.execute("UPDATE auctions SET sold_quantity = start_quantity WHERE region = ?"
                     " AND sold_quantity > start_quantity", (region,))
        out["cap_units"] = {"rows": len(rows), "units_removed": sum(r[1] for r in rows),
                            "items": sorted({r[0] for r in rows})}
    conn.commit()
    return out


def rebuild_rollups(conn, region: str) -> None:
    """The ended-auction summaries added up again from the auctions (the
    scan summaries are left as stored: no label changes them)."""
    from . import kpis
    kpis.reset_rollups(conn)
    for (house,) in conn.execute("SELECT DISTINCT house_id FROM snapshots WHERE region = ?"
                                 " ORDER BY 1", (region,)).fetchall():
        kpis.update_rollups(conn, region, house)
    newest = conn.execute("SELECT MAX(taken_at) FROM snapshots").fetchone()[0] or 0
    kpis.prune_rollups(conn, newest // 86400)


# -- the stored run ----------------------------------------------------------------------------
def stored_run(conn, region: str, settings: dict | None = None) -> dict:
    """The time and settings of the run behind the stored statistics: the
    newest computed_at of item_kpis, and the settings of the published run
    of the markets (kpi_market_runs -> kpi_snapshot_runs). `settings` given:
    used instead (basis 'given')."""
    from . import kpisnapshot
    now = conn.execute("SELECT MAX(computed_at) FROM item_kpis WHERE region = ?",
                       (region,)).fetchone()[0]
    if now is None:
        raise ImpactError("the backup holds no statistics to recompute")
    found: dict = {"now": int(now), "run_id": None, "basis": "given", "settings": settings}
    if settings is None:
        runs = pitbacktest._rows(conn, "SELECT DISTINCT run_id FROM kpi_market_runs"
                                 " WHERE region = ? AND computed_at = ?", (region, now))
        run = kpisnapshot.run(conn, runs[0][0]) if len(runs) == 1 else None
        if run is None:
            raise ImpactError("the settings of the stored statistics are not recorded"
                              " (no single kpi_market_runs row at their time): give --settings")
        found.update(run_id=run["run_id"], basis="kpi_snapshot_runs", settings=run["settings"])
    found["settings_hash"] = kpisnapshot.settings_hash(found["settings"])
    return found


@contextmanager
def frozen_clock(now: int):
    """time.time() returns `now` meanwhile: the recompute sees the stored
    run's clock wherever the statistics read the time."""
    real = time.time
    time.time = lambda: float(now)  # type: ignore[assignment]
    try:
        yield
    finally:
        time.time = real  # type: ignore[assignment]


def recompute(conn, region: str, run: dict) -> None:
    """The statistics computed again, with the clock at the stored run's
    time. Called inside settings_in_effect(run): the settings of the stored
    run are then in effect for the correction, the rebuild, the recompute
    and the export alike (review P0-31)."""
    from . import kpis
    with frozen_clock(run["now"]):
        kpis.compute_kpis(conn, region, now=run["now"], prepare=False)


@contextmanager
def settings_in_effect(run: dict):
    """The stored run's settings applied to every module that reads them
    (tuning.trial), for everything one scenario or the report computes."""
    from . import tuning
    with tuning.trial(run["settings"]):
        yield


# -- what is compared --------------------------------------------------------------------------
def kpi_rows(conn, region: str) -> dict[str, dict]:
    """'scope|item|suffix' -> every item_kpis column but computed_at."""
    cols = _columns(conn)
    out = {}
    for row in conn.execute(f"SELECT scope, item_id, suffix, {', '.join(cols)} FROM item_kpis"
                            " WHERE region = ? ORDER BY 1, 2, 3", (region,)):
        out[f"{row[0]}|{row[1]}|{row[2] or ''}"] = dict(zip(cols, row[3:]))
    return out


def exported(rows: dict[str, dict]) -> dict[str, list]:
    """The Data.lua entry of every market row (broker_export.FIELDS and
    _value), as the addon would read it."""
    from . import broker_export, markets
    out = {}
    for key, r in rows.items():
        scope = key.split("|", 1)[0]
        if not markets.is_market(scope):
            continue
        entry = [broker_export._value(short, r.get(col)) for short, col in broker_export.FIELDS]
        broker_export._flip_evidence(entry)
        if all(entry[i] is None for i in broker_export._FS):
            # report 45 decision 12: the flip-target evidence fields are the last
            # ones; Data.lua leaves them out when there is none (trailing nils)
            entry = entry[:min(broker_export._FS)]
        if any(entry[i] for i in range(5)):
            out[key] = entry
    return out


def label_mix(conn, region: str, now: int, days: int) -> dict[str, dict]:
    """Per item: auctions ended in the label window by label, and units
    counted as sold. The label window (label_window_days) defaults to the
    engine's statistics window (window_days in effect); both are recorded,
    so a different label window is never mistaken for the engine's."""
    out: dict[str, dict] = {}
    for item, outcome, signal, n, units in conn.execute(
            "SELECT item_id, COALESCE(outcome, 'listed'), COALESCE(cancel_signal, ''), COUNT(*),"
            " SUM(CASE WHEN outcome = 'sold' THEN sold_quantity ELSE 0 END) FROM auctions"
            " WHERE region = ? AND ended_at > ? AND ended_at <= ? GROUP BY 1, 2, 3",
            (region, now - days * 86400, now)):
        d = out.setdefault(str(item), {"sold": 0, "cancelled": 0, "expired": 0, "unknown": 0,
                                       "sold_units": 0})
        label = _label(outcome, signal)
        d[label] = d.get(label, 0) + n
        d["sold_units"] += int(units or 0)
    return out


def _label(outcome, signal) -> str:
    if outcome == "sold" and signal in ("relist", "undercut"):
        return "cancelled"
    return outcome or "listed"


L1_REASONS = ("ambiguous_house", "conflicting_house", "no_api_auction", "conflicting",
              "duplicate", "partial")


def l1_labels(conn, region: str, now: int) -> dict:
    """Your auctions whose true result a mail gives (sold / expired /
    cancelled, matched to an API auction id), read up to now, and the label
    the scenario holds for them (L1 truth). Review P1-34: the mails are
    grouped per auction (never one overwriting another) and only the clean
    subset is scored: one mail, one auction of one house, a whole result.
    Excluded, with the reason:

    * ambiguous_house: the mail names no house and the id is in several;
    * conflicting_house: mails of the id name different houses;
    * no_api_auction: no API auction has the id in that house;
    * conflicting: mails of one auction give different results;
    * duplicate: several mails give the same result (partial sales or a
      duplicated mail; which, cannot be told);
    * partial: one sale mail for fewer units than the auction listed (the
      rest has no result)."""
    mails: dict[int, list] = {}
    for house, aid, truth, qty, char, key in pitbacktest._rows(
            conn, "SELECT house_id, auction_id, outcome, quantity, character, mail_key"
            " FROM my_auction_results WHERE region = ? AND received_at <= ?"
            " AND auction_id IS NOT NULL AND outcome IN ('sold', 'expired', 'cancelled')"
            " ORDER BY auction_id, character, mail_key", (region, now)):
        mails.setdefault(int(aid), []).append((house, truth, qty, f"{char}|{key}"))
    houses = [r[0] for r in pitbacktest._rows(
        conn, "SELECT DISTINCT house_id FROM snapshots WHERE region = ? ORDER BY 1", (region,))]
    clean: dict[str, dict] = {}
    excluded: dict[str, dict] = {}
    for aid, ms in sorted(mails.items()):
        named = {m[0] for m in ms if m[0] is not None}
        found = {}
        for h in (sorted(named) if named else houses):
            row = conn.execute("SELECT start_quantity, outcome, sold_quantity, cancel_signal"
                               " FROM auctions WHERE region = ? AND house_id = ?"
                               " AND auction_id = ?", (region, h, aid)).fetchone()
            if row is not None:
                found[h] = row
        reason = None
        if len(named) > 1:
            reason = "conflicting_house"
        elif len(found) > 1:
            reason = "ambiguous_house"
        elif not found:
            reason = "no_api_auction"
        if reason:
            excluded[f"?|{aid}"] = {"reason": reason, "label": None, "units": None}
            continue
        house, (start, outcome, sold, signal) = next(iter(found.items()))
        key = f"{house}|{aid}"
        label = _label(outcome, signal)
        truths = {m[1] for m in ms}
        if len(truths) > 1:
            reason = "conflicting"
        elif len({m[3] for m in ms}) > 1:
            reason = "duplicate"
        elif ms[0][1] == "sold" and int(ms[0][2] or 0) < int(start or 0):
            reason = "partial"
        if reason:
            excluded[key] = {"reason": reason, "label": label, "units": sold}
            continue
        clean[key] = {"truth": ms[0][1], "truth_units": ms[0][2], "label": label, "units": sold}
    return {"clean": clean, "excluded": excluded}


def _l1(run: dict) -> dict:
    l1 = run.get("l1") or {}
    return l1 if "clean" in l1 else {"clean": l1, "excluded": {}}


def l1_evidence(run: dict) -> dict:
    """How much own evidence there is, and why the rest is not scored."""
    l1 = _l1(run)
    reasons = {r: 0 for r in L1_REASONS}
    for v in l1["excluded"].values():
        reasons[v["reason"]] += 1
    truths: dict[str, int] = {}
    for v in l1["clean"].values():
        truths[v["truth"]] = truths.get(v["truth"], 0) + 1
    return {"mailed_auctions": len(l1["clean"]) + len(l1["excluded"]),
            "clean_single_outcome": len(l1["clean"]), "excluded": reasons,
            "clean_truths": dict(sorted(truths.items())),
            # with sales only as truth, a false sale (the error A2-01 makes) cannot be seen
            "can_see_false_sales": any(t != "sold" for t in truths)}


def _run_stored_code(folder: Path, stamp: str, work: Path, region: str, run: dict,
                     inputs: dict) -> dict:
    code = inputs.get("stored_code")
    if not code:
        raise ImpactError("S0c needs --stored-code (the code that made the stored statistics)")
    copy_dir = new_copy_dir(work, "S0c")
    started = time.monotonic()
    try:
        history = make_copy(folder, stamp, copy_dir, inputs["source_files"])
        conn = connect_copy(history)
        try:
            cols = _columns(conn)
        finally:
            conn.close()
        got = run_stored_code(history, Path(code["path"]), region, run, cols,
                              copy_dir / "S0c.rows")
    finally:
        shutil.rmtree(copy_dir, ignore_errors=True)
    rows = got["rows"]
    result = {"name": "S0c", "inputs": inputs, "flags": [], "rollups_rebuilt": False,
              "touched": {}, "kpis": rows, "export": exported(rows), "labels": {}, "l1": {},
              "settings_effective": got.get("settings_effective"),
              "seconds": round(time.monotonic() - started, 1)}
    return _save(work, "S0c", result)


def _columns(conn) -> list[str]:
    from . import kpis
    have = {r[1] for r in conn.execute("PRAGMA table_info(item_kpis)")}
    return [c for c in kpis.KPI_COLUMNS if c not in SKIP_COLUMNS and c in have]


PACKAGE_ROOT: Path | None = None    # tests point it at a copy; None = this package
SKIP_PARTS = ("__pycache__",)
SKIP_SUFFIXES = (".pyc", ".pyo")


def package_files(root: Path) -> dict[str, str]:
    """Every file of a code tree's auction_forever package (review P0-30b):
    relative path -> SHA-256 of its bytes, all modules, migrations and
    auxiliary files, in a fixed order. Compiled caches are left out."""
    root = Path(root).resolve()
    out = {}
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root)
        if not path.is_file() or any(part in SKIP_PARTS for part in rel.parts) \
                or path.suffix in SKIP_SUFFIXES:
            continue
        out[rel.as_posix()] = file_sha256(path)
    return out


def package_hash(root: Path) -> str:
    """One deterministic fingerprint of the whole package (paths and bytes)."""
    return hashlib.sha256(pitbacktest.canonical(package_files(root)).encode()).hexdigest()


def package_root() -> Path:
    return Path(PACKAGE_ROOT or Path(__file__).resolve().parent)


def code_hash() -> str:
    """The fingerprint of this code: the whole auction_forever package, so a
    change in any module (not only those the statistics are known to read)
    makes another comparison."""
    return package_hash(package_root())


def inputs_of(conn, folder: Path, stamp: str, region: str, run: dict,
              label_days: int | None = None, stored_code: Path | None = None) -> dict:
    """What every scenario of one comparison must share (review P0-30/31):
    the backup (full SHA-256 of its three files, its stamp and replay
    identity), the region, the stored run's time and settings (as recorded
    and as in effect, defaults included), the engine window and the label
    window, the code and the environment."""
    eff = effective_settings(run["settings"])
    engine_days = int(eff["window_days"])
    return {"stamp": stamp, "region": region, "now": run["now"],
            "run_id": run["run_id"], "settings_basis": run["basis"],
            "settings_hash": run["settings_hash"],
            "settings_effective_sha256": hashlib.sha256(
                pitbacktest.canonical(eff).encode()).hexdigest(),
            "engine_window_days": engine_days,
            "label_window_days": int(label_days) if label_days else engine_days,
            "source_files": source_files(folder, stamp),
            "source_identity": pitbacktest.source_identity(conn, region),
            "code_sha256": code_hash(), "environment": environment(),
            "migrated_from": schema if (schema := schema_of(conn)) < current_schema() else None,
            "stored_code": ({"path": str(Path(stored_code).resolve()), **code_identity(stored_code)}
                            if stored_code else None)}


def current_schema() -> int:
    from .history import SCHEMA_VERSION
    return int(SCHEMA_VERSION)


def bind_work(work: Path, inputs: dict) -> None:
    """A work folder serves one comparison: its first use records the
    inputs (work/inputs.json); a later use with other inputs is refused, so
    scenarios of different backups (any byte), windows, settings, code or
    environments never mix."""
    path = work / "inputs.json"
    if path.exists():
        had = json.loads(path.read_text(encoding="utf-8"))
        differ = sorted(k for k in set(had) | set(inputs) if had.get(k) != inputs.get(k))
        if differ:
            raise ImpactError("this work folder holds a comparison of other inputs:"
                              f" {', '.join(differ)} differ")
        return
    if any(p.name not in OWN_FILES for p in work.iterdir()):
        raise ImpactError("the work folder holds files of no recorded comparison")
    path.write_text(json.dumps(inputs, sort_keys=True), encoding="utf-8")


NONDETERMINISTIC = ("seconds", "content_sha256")   # never part of a scenario's content hash


def content_sha256(result: dict) -> str:
    """The canonical hash of a scenario's content: every field but the
    elapsed time (and the hash itself)."""
    return hashlib.sha256(pitbacktest.canonical(
        {k: v for k, v in result.items() if k not in NONDETERMINISTIC}).encode()).hexdigest()


def _save(work: Path, name: str, result: dict) -> dict:
    """Written atomically (never a half-written scenario) with its content
    hash, checked again whenever it is read."""
    result["content_sha256"] = content_sha256(result)
    tmp = work / f"{name}.json.part"
    tmp.write_text(json.dumps(result, sort_keys=True), encoding="utf-8")
    tmp.replace(work / f"{name}.json")
    return result


def file_bytes_sha256(work: Path, name: str) -> str:
    return file_sha256(work / f"{name}.json")


def load_scenario(work: Path, name: str, inputs: dict) -> dict | None:
    """A completed scenario, only if it is bound to these inputs and its
    content still has the hash it was saved with (review P0-30)."""
    path = work / f"{name}.json"
    if not path.exists():
        return None
    try:
        r = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as e:
        raise ImpactError(f"scenario {name} is not readable: {e}") from e
    if r.get("inputs") != inputs:
        raise ImpactError(f"scenario {name} was computed from other inputs")
    if r.get("content_sha256") != content_sha256(r):
        raise ImpactError(f"scenario {name} was changed after it was computed"
                          " (its content hash does not match)")
    return r


STORED_CODE_SCRIPT = r"""
import json, sys, time
code, history, region, now, settings, cols, out = sys.argv[1:8]
sys.path.insert(0, code)
from auction_forever import dbfiles, kpis, tuning
conn = dbfiles.connect(history)
now = int(now)
real = time.time
time.time = lambda: float(now)
settings = json.loads(settings)
try:
    with tuning.trial(settings):
        effective = tuning.current()
        kpis.compute_kpis(conn, region, now=now, prepare=False)
finally:
    time.time = real
cols = json.loads(cols)
rows = {}
for r in conn.execute(f"SELECT scope, item_id, suffix, {', '.join(cols)} FROM item_kpis"
                      " WHERE region = ? ORDER BY 1, 2, 3", (region,)):
    rows[f"{r[0]}|{r[1]}|{r[2] or ''}"] = dict(zip(cols, r[3:]))
conn.close()
open(out, "w", encoding="utf-8").write(json.dumps({"rows": rows,
                                                   "settings_effective": effective},
                                                  sort_keys=True))
"""


def code_identity(code_dir: Path) -> dict:
    """The commit of a code tree (git, when it is one) and the fingerprint
    of its whole auction_forever package."""
    import subprocess
    root = Path(code_dir).resolve()
    try:
        commit = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], text=True,
                                capture_output=True, timeout=10).stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        commit = None
    package = root / "auction_forever"
    if not package.is_dir():
        raise ImpactError(f"no auction_forever package in {root}")
    return {"commit": commit, "files_sha256": package_hash(package)}


def run_stored_code(history: Path, code_dir: Path, region: str, run: dict,
                    cols: list[str], out: Path) -> dict:
    """S0 by another code tree, in its own process (its modules never mix
    with this one's)."""
    import subprocess
    subprocess.run([sys.executable, "-I", "-c", STORED_CODE_SCRIPT, str(Path(code_dir).resolve()),
                    str(history), region, str(run["now"]), json.dumps(run["settings"]),
                    json.dumps(cols), str(out)], check=True, timeout=7200)
    got = json.loads(out.read_text(encoding="utf-8"))
    return got if "rows" in got else {"rows": got, "settings_effective": None}


def run_scenario(folder: Path, stamp: str, work: Path, region: str, name: str,
                 run: dict, inputs: dict) -> dict:
    """One scenario in its own copy of the backup (a folder this tool makes
    in the work folder and deletes afterwards). The result is written to
    work/<name>.json with the inputs and its content hash, and returned.
    Already computed with the same inputs and intact: returned as is."""
    bind_work(work, inputs)
    done = load_scenario(work, name, inputs)
    if done is not None:
        return done
    if name == "S0c":
        return _run_stored_code(folder, stamp, work, region, run, inputs)
    flags, rebuild = next((f, r) for n, f, r in RUNS + SENSITIVITY_RUNS + _label_runs()
                          if n == name)
    copy_dir = new_copy_dir(work, name)
    started = time.monotonic()
    try:
        history = make_copy(folder, stamp, copy_dir, inputs["source_files"])
        if inputs.get("migrated_from") is not None:
            migrate_copy(history)
        conn = connect_copy(history)
        try:
            with settings_in_effect(run):
                touched = correct(conn, region, flags)
                if rebuild:
                    rebuild_rollups(conn, region)
                recompute(conn, region, run)
                rows = kpi_rows(conn, region)
                result = {"name": name, "inputs": inputs, "flags": list(flags),
                          "rollups_rebuilt": rebuild,
                          "touched": touched, "kpis": rows, "export": exported(rows),
                          "labels": label_mix(conn, region, run["now"],
                                              inputs["label_window_days"]),
                          "l1": l1_labels(conn, region, run["now"]),
                          "settings_effective": effective_settings(run["settings"]),
                          "seconds": round(time.monotonic() - started, 1)}
        finally:
            conn.close()
    finally:
        shutil.rmtree(copy_dir, ignore_errors=True)
    return _save(work, name, result)


# -- comparison --------------------------------------------------------------------------------
# The exported fields the addon reads (Data.lua, broker_export.FIELDS) and
# analytical thresholds for this report (review P1-33): a change of an
# exported field above them is "export changed above threshold". That is
# NOT a changed decision: what the addon finally does also depends on the
# live auction house at the moment of the decision (its Lua pricing logic,
# not reimplemented here), so actual policy decisions changed are not
# measured by this tool. No model reads these thresholds.
EFFECTIVE_PRICES = ("rec", "p2", "p8", "p24", "floor", "max", "res", "gpr")
EFFECTIVE_DECISIONS = ("when", "recL", "l2", "l8", "l24", "why")
EFFECTIVE_CHANCES = ("c2", "c8", "c24", "g2", "g8", "g24")
RELEVANT_PRICE = 0.01     # an exported price moved by 1 % or more
RELEVANT_CHANCE = 0.05    # an exported chance moved by 5 points or more
TOP = 20
CLASSES = ("unchanged", "statistics_only", "export_changed_below_threshold",
           "export_changed_above_threshold")
POLICY_NOTE = ("not measured: the exported fields are inputs of the addon's decision, which"
               " also reads the live auction house; a decision changed would need that"
               " decision replayed with evidence (PR 7A replay, Decision Journal), not done here")
PROJECTION_NOTE = (
    "Export comparisons are of the projection broker_export.FIELDS of the market rows"
    " computed from item_kpis (what each item's Data.lua entry is made of), never the whole"
    " historical Data.lua file (its top-level tables, timing, gear, wall and provenance"
    " fields, and the file the addon actually loaded, are not compared).")


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _rel(a, b) -> float | None:
    if _num(a) and _num(b):
        if a == 0:
            return None if b == 0 else 1.0
        return abs(b - a) / abs(a)
    return None


def _quantile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    v = sorted(values)
    return round(v[min(len(v) - 1, int(q * len(v)))], 6)


def _dist(values: list[float]) -> dict:
    return {"n": len(values), "median": _quantile(values, 0.5), "p90": _quantile(values, 0.9),
            "p95": _quantile(values, 0.95),
            "max": round(max(values), 6) if values else None}


def _fields() -> list[str]:
    from . import broker_export
    return [short for short, _ in broker_export.FIELDS]


def effective_change(a: list | None, b: list | None) -> dict:
    """How the exported entry (Data.lua projection) of one item changed: per
    field, whether any change is above the analytical thresholds
    (RELEVANT_PRICE, RELEVANT_CHANCE, any changed decision field), and
    whether a decision field changed."""
    if a == b:
        return {"changed": False, "above_threshold": False, "decision_field": False,
                "fields": {}, "score": 0.0}
    if a is None or b is None:
        return {"changed": True, "above_threshold": True, "decision_field": True,
                "fields": {"(entry)": [a is not None, b is not None]}, "score": 1.0}
    names = _fields()
    fields = {}
    above = decision = False
    score = 0.0
    for i, f in enumerate(names):
        x = a[i] if i < len(a) else None
        y = b[i] if i < len(b) else None
        if x == y:
            continue
        fields[f] = [x, y]
        if f in EFFECTIVE_PRICES:
            r = _rel(x, y)
            r = 1.0 if r is None else r
            score = max(score, r)
            above |= r >= RELEVANT_PRICE
        elif f in EFFECTIVE_CHANCES:
            d = abs(float(y) - float(x)) if _num(x) and _num(y) else 1.0  # type: ignore[arg-type]
            score = max(score, d)
            above |= d >= RELEVANT_CHANCE
        elif f in EFFECTIVE_DECISIONS:
            score = max(score, 1.0)
            above = decision = True
    return {"changed": True, "above_threshold": above, "decision_field": decision,
            "fields": fields, "score": round(score, 6)}


def compare(base: dict, other: dict, top: int = TOP) -> dict:
    """Item by item (scope|item|suffix), four layers (review P1-33):
    statistics changed (item_kpis), exported fields changed (the Data.lua
    projection), exported fields changed above the analytical thresholds,
    and actual policy decisions changed (not measured: None). Absolute and
    relative changes per column with their distribution; rows classed as
    CLASSES; the `top` rows most affected. `_rows` (internal, stripped from
    the report) keeps the per-row detail for the cohort analysis."""
    keys = sorted(set(base["kpis"]) | set(other["kpis"]))
    classes = {c: 0 for c in CLASSES}
    layers: dict = {"statistics_changed": 0, "export_fields_changed": 0,
              "export_fields_above_threshold": 0, "policy_decisions_changed": None,
              "policy_decisions_note": POLICY_NOTE}
    col_abs: dict[str, list] = {}
    col_rel: dict[str, list] = {}
    group_items = {g: 0 for g in GROUPS}
    group_rel: dict[str, list] = {g: [] for g in GROUPS}
    exp_fields: dict[str, int] = {}
    changed_keys = []
    detail: dict[str, dict] = {}
    ranked = []
    for key in keys:
        a, b = base["kpis"].get(key), other["kpis"].get(key)
        eff = effective_change(base["export"].get(key), other["export"].get(key))
        if a == b and not eff["changed"]:
            classes["unchanged"] += 1
            continue
        changed_keys.append(key)
        stats_score = 0.0
        hit: set = set()
        if a != b:
            layers["statistics_changed"] += 1
        if a is None or b is None:
            stats_score = 1.0
        else:
            for c in sorted(set(a) | set(b)):
                x, y = a.get(c), b.get(c)
                if x == y:
                    continue
                g = group_of(c)
                hit.add(g)
                r = _rel(x, y)
                if _num(x) and _num(y):
                    col_abs.setdefault(c, []).append(abs(y - x))
                if r is not None:
                    col_rel.setdefault(c, []).append(r)
                    group_rel[g].append(r)
                    stats_score = max(stats_score, r)
                else:
                    col_rel.setdefault(c, [])
            for g in hit:
                group_items[g] += 1
        for f in eff["fields"]:
            exp_fields[f] = exp_fields.get(f, 0) + 1
        layers["export_fields_changed"] += eff["changed"]
        layers["export_fields_above_threshold"] += eff["above_threshold"]
        cls = ("export_changed_above_threshold" if eff["above_threshold"] else
               "export_changed_below_threshold" if eff["changed"] else "statistics_only")
        classes[cls] += 1
        rels = sorted(r for r in (_rel(a.get(c), b.get(c)) for c in set(a) | set(b)
                                  if a.get(c) != b.get(c)) if r is not None) \
            if a is not None and b is not None else []
        detail[key] = {"class": cls, "stats_max_rel": round(stats_score, 6),
                       "stats_median_rel": _quantile(rels, 0.5),
                       "export_score": eff["score"], "decision_field": eff["decision_field"],
                       "groups": sorted(hit), "fields": sorted(eff["fields"])}
        ranked.append((eff["above_threshold"], eff["score"], stats_score, key, eff))
    ranked.sort(key=lambda r: (not r[0], -r[1], -r[2], r[3]))
    return {
        "rows": len(keys), "rows_changed": len(changed_keys), "classes": classes,
        "layers": layers,
        "groups": {g: {"items": group_items[g], "rel_change": _dist(group_rel[g])}
                   for g in GROUPS},
        "columns": {c: {"rows": max(len(col_rel.get(c, [])), len(col_abs.get(c, []))),
                        "abs_change": _dist(col_abs.get(c, [])),
                        "rel_change": _dist(col_rel.get(c, []))}
                    for c in sorted(set(col_abs) | set(col_rel))},
        "export_fields": dict(sorted(exp_fields.items())),
        "label_items_changed": sum(1 for k in set(base["labels"]) | set(other["labels"])
                                   if base["labels"].get(k) != other["labels"].get(k)),
        "top": [{"key": k, "export_above_threshold": ab, "export_score": sc,
                 "statistics_max_rel_change": round(st, 6), "fields": e["fields"]}
                for ab, sc, st, k, e in ranked[:top]],
        "changed_keys": changed_keys, "_rows": detail}


def attribute(s0r: dict, runs: dict, cmps: dict | None = None) -> dict:
    """Every changed row of S1 / S2 against S0r split into items the
    correction touched (direct) and others (through market-wide figures);
    every changed row of S3 attributed to reappear (S3 equals S1 there),
    cap_units (equals S2) or their interaction (neither)."""
    out: dict = {}
    for name, corr in (("S1", "reappear"), ("S2", "cap_units")):
        r = runs[name]
        touched = {str(i) for i in r["touched"].get(corr, {}).get("items", [])}
        keys = (cmps[name] if cmps else compare(s0r, r))["changed_keys"]
        direct = [k for k in keys if k.split("|")[1] in touched]
        out[name] = {"correction": corr, "rows_changed": len(keys), "direct": len(direct),
                     "market_wide": len(keys) - len(direct)}
    s1, s2, s3 = runs["S1"]["kpis"], runs["S2"]["kpis"], runs["S3"]["kpis"]
    counts = {"reappear": 0, "cap_units": 0, "both_same": 0, "interaction": 0}
    for key in (cmps["S3"] if cmps else compare(s0r, runs["S3"]))["changed_keys"]:
        same1, same2 = s3.get(key) == s1.get(key), s3.get(key) == s2.get(key)
        if same1 and same2:
            counts["both_same"] += 1
        elif same1:
            counts["reappear"] += 1
        elif same2:
            counts["cap_units"] += 1
        else:
            counts["interaction"] += 1
    out["S3"] = counts
    return out


# -- cohorts and hypotheses (review section 9) --------------------------------------------------
LOW_SALES = 5           # fewer auctions with a sale in the window: low frequency
SMALL_INPUT = 0.05      # a statistics change below 5 % (median over changed columns) is small
GEAR_CLASSES = (2, 4)   # weapon, armour
INPUT_GROUPS = ("labels", "demand", "percentiles")
CONCENTRATION_TOP = 10


def item_classes(conn) -> dict[str, int]:
    """item id -> item class (items, else the addon's game_items)."""
    out: dict[str, int] = {}
    for table in ("game_items", "items"):
        for item, cls in pitbacktest._rows(conn, f"SELECT item_id, item_class FROM {table}"
                                           " WHERE item_class IS NOT NULL"):
            out[str(item)] = int(cls)
    return out


def liquidity_cohorts(s0r: dict) -> tuple[dict[str, str], dict]:
    """Every row's liquidity in the baseline (S0r): zero sale (no auction
    with a sale in the window), low frequency (1 to LOW_SALES - 1), then the
    quartiles of the units sold among the rest. Returns key -> cohort and
    the quartile bounds."""
    out: dict[str, str] = {}
    rest = []
    for key, r in s0r["kpis"].items():
        n = r.get("auctions_with_sale") or 0
        if n <= 0:
            out[key] = "zero_sale"
        elif n < LOW_SALES:
            out[key] = "low_frequency"
        else:
            rest.append((float(r.get("sold_units") or 0), key))
    rest.sort()
    bounds = {}
    for i, (_units, key) in enumerate(rest):
        q = min(4, 1 + i * 4 // len(rest))
        out[key] = f"q{q}"
    for q in range(1, 5):
        units = [u for u, k in rest if out[k] == f"q{q}"]
        bounds[f"q{q}"] = [min(units), max(units)] if units else None
    return out, bounds


def _cohort_stats(keys: list[str], rows: dict[str, dict]) -> dict:
    n = len(keys)
    changed = [rows[k] for k in keys if k in rows]
    stats = [d for d in changed if d["stats_max_rel"] or d["groups"]]
    export = [d for d in changed if d["class"] != "statistics_only"]
    above = [d for d in changed if d["class"] == "export_changed_above_threshold"]
    return {"n": n, "changed": len(changed), "statistics_changed": len(stats),
            "export_changed": len(export), "export_above_threshold": len(above),
            "share_changed": round(len(changed) / n, 4) if n else None,
            "share_export_above_threshold": round(len(above) / n, 4) if n else None,
            "statistics_max_rel": _dist([d["stats_max_rel"] for d in stats]),
            "export_score": _dist([d["export_score"] for d in export])}


def cohorts(s0r: dict, cmp: dict, touched: set[str], classes: dict[str, int]) -> dict:
    """The changed rows of one comparison by cohort (review section 9): the
    baseline liquidity, gear or not, touched by the correction (direct) or
    not, and market rows (exported) apart from the region-level rows (scope
    'all', never exported). Each cohort: n, rows changed, statistics /
    export / above threshold, shares, and the distributions of the changes."""
    from . import markets
    rows = cmp["_rows"]
    liq, bounds = liquidity_cohorts(s0r)
    keys = sorted(set(s0r["kpis"]) | set(rows))
    dims: dict[str, dict[str, list]] = {"level": {}, "liquidity": {}, "kind": {}, "touch": {},
                                        "level_x_touch": {}, "level_x_liquidity": {},
                                        "market_touch_x_liquidity": {}, "market_touch_x_kind": {}}
    for key in keys:
        scope, item, suffix = (key.split("|") + ["", ""])[:3]
        level = "market" if markets.is_market(scope) else "region_all"
        kind = "gear" if suffix or classes.get(item) in GEAR_CLASSES else "non_gear"
        touch = "direct" if item in touched else "indirect"
        lq = liq.get(key, "not_in_baseline")
        for dim, value in (("level", level), ("liquidity", lq), ("kind", kind), ("touch", touch),
                           ("level_x_touch", f"{level}/{touch}"),
                           ("level_x_liquidity", f"{level}/{lq}")):
            dims[dim].setdefault(value, []).append(key)
        if level == "market":     # what is exported: liquidity and kind within touched or not
            dims["market_touch_x_liquidity"].setdefault(f"{touch}/{lq}", []).append(key)
            dims["market_touch_x_kind"].setdefault(f"{touch}/{kind}", []).append(key)
    return {"liquidity_bounds_sold_units": bounds, "low_sales_below": LOW_SALES,
            **{dim: {v: _cohort_stats(ks, rows) for v, ks in sorted(groups.items())}
               for dim, groups in dims.items()}}


def concentration(cmp: dict, classes: dict[str, int]) -> dict:
    """Where the export changes above threshold sit: their share in the
    CONCENTRATION_TOP items with most of them, and by market, item class and
    variant (suffix or not)."""
    above = [k for k, d in cmp["_rows"].items() if d["class"] == "export_changed_above_threshold"]
    per_item: dict[str, int] = {}
    by: dict[str, dict[str, int]] = {"scope": {}, "item_class": {}, "variant": {}}
    for k in above:
        scope, item, suffix = (k.split("|") + ["", ""])[:3]
        per_item[item] = per_item.get(item, 0) + 1
        for dim, v in (("scope", scope), ("item_class", str(classes.get(item, "unknown"))),
                       ("variant", "suffix" if suffix else "base")):
            by[dim][v] = by[dim].get(v, 0) + 1
    top = sorted(per_item.items(), key=lambda kv: (-kv[1], kv[0]))[:CONCENTRATION_TOP]
    return {"rows_above_threshold": len(above), "items_above_threshold": len(per_item),
            "top_items": [{"item": i, "rows": n} for i, n in top],
            "top_items_share": round(sum(n for _i, n in top) / len(above), 4) if above else None,
            **{dim: dict(sorted(v.items())) for dim, v in by.items()}}


def near_threshold(cmp: dict) -> dict:
    """Are the rows whose export changed above threshold near a decision
    threshold? A decision field (when / duration / reason) that flips while
    the statistics move little (median relative change over the changed
    columns below SMALL_INPUT) was sitting near its threshold. Checked for
    every row above threshold and for the top rows."""
    rows = cmp["_rows"]
    above = {k: d for k, d in rows.items() if d["class"] == "export_changed_above_threshold"}
    flips = {k: d for k, d in above.items() if d["decision_field"]}
    small = [k for k, d in flips.items()
             if d["stats_median_rel"] is not None and d["stats_median_rel"] < SMALL_INPUT]
    top = [t["key"] for t in cmp["top"]]
    return {"rows_above_threshold": len(above), "decision_field_flips": len(flips),
            "flips_with_small_statistics_change": len(small),
            "flip_statistics_median_rel": _dist([d["stats_median_rel"] for d in flips.values()
                                                 if d["stats_median_rel"] is not None]),
            "price_or_chance_only": len(above) - len(flips),
            "price_or_chance_export_score": _dist([d["export_score"] for k, d in above.items()
                                                   if k not in flips]),
            "top": [{"key": k, "decision_field": rows[k]["decision_field"],
                     "stats_median_rel": rows[k]["stats_median_rel"],
                     "stats_max_rel": rows[k]["stats_max_rel"],
                     "export_fields": rows[k]["fields"], "groups": rows[k]["groups"]}
                    for k in top if k in rows],
            "small_input_below": SMALL_INPUT}


def calibration_path(cmp: dict) -> dict:
    """Rows changed with no change in their own inputs (labels, demand,
    percentiles): only through global figures (calibration, probabilities,
    expected value, recommendation). How many of them changed the export,
    and above threshold."""
    rows = cmp["_rows"]
    glob = {k: d for k, d in rows.items() if d["groups"] and
            not set(d["groups"]) & set(INPUT_GROUPS)}
    only_cal = [d for d in glob.values() if set(d["groups"]) <= {"calibration", "probabilities"}]
    return {"rows_changed": len(rows), "rows_without_input_change": len(glob),
            "of_which_calibration_or_probability_only": len(only_cal),
            "export_changed": sum(1 for d in glob.values() if d["class"] != "statistics_only"),
            "export_above_threshold": sum(1 for d in glob.values()
                                          if d["class"] == "export_changed_above_threshold"),
            "statistics_max_rel": _dist([d["stats_max_rel"] for d in glob.values()])}


def analysis(s0r: dict, runs: dict, classes: dict[str, int],
             cmps: dict | None = None) -> dict:
    """Section 9 of the review, per correction against S0r: cohorts,
    concentration, near-threshold rows and the global-calibration path. The
    hypotheses are judged from these numbers in report 17; nothing here is
    fitted or tuned."""
    out = {}
    for name, corr in (("S1", "reappear"), ("S2", "cap_units"), ("S3", None)):
        r = runs[name]
        touched = {str(i) for c, t in r["touched"].items() if corr in (None, c)
                   for i in t.get("items", [])}
        cmp = cmps[name] if cmps else compare(s0r, r)
        out[f"{name} vs S0r"] = {"cohorts": cohorts(s0r, cmp, touched, classes),
                                 "concentration": concentration(cmp, classes),
                                 "near_threshold": near_threshold(cmp),
                                 "global_path": calibration_path(cmp)}
    return out


MIN_L1 = 30   # fewer decided own auctions than this: the label score is declared insufficient


def l1_score(run: dict) -> dict:
    """Your auctions whose true result a mail gives: the scenario's label
    against the truth (sold or not). The labelling rule reads no mail, so
    this evidence is never its training data."""
    m: dict = {"n": 0, "tp": 0, "fp": 0, "fn": 0, "tn": 0, "unknown": 0, "listed": 0,
               "units_abs_error": 0}
    for v in _l1(run)["clean"].values():
        m["n"] += 1
        if v["label"] in ("unknown", "listed"):
            m[v["label"]] += 1
            continue
        said, sold = v["label"] == "sold", v["truth"] == "sold"
        m[("t" if said == sold else "f") + ("p" if said else "n")] += 1
        m["units_abs_error"] += abs(int(v["units"] or 0) * said
                                    - int(v["truth_units"] or 0) * sold)
    decided = m["tp"] + m["fp"] + m["fn"] + m["tn"]
    m["decided"] = decided
    m["accuracy"] = round((m["tp"] + m["tn"]) / decided, 4) if decided else None
    m["sufficient"] = decided >= MIN_L1
    return m


def l1_changes(base: dict, other: dict) -> dict:
    """Your auctions with clean evidence whose label the correction changed,
    and whether the new label agrees with the truth more often; also the
    corrected auctions whose only evidence was excluded (never scored). With
    no corrected auction on clean evidence, the correction has no
    independent validation here, and the report says so."""
    out: dict = {"changed": 0, "now_right": 0, "now_wrong": 0, "other": 0}
    ob, oo = _l1(base), _l1(other)
    out["changed_with_excluded_evidence"] = sum(
        1 for k, b in ob["excluded"].items()
        if k in oo["excluded"] and (oo["excluded"][k]["label"], oo["excluded"][k]["units"])
        != (b["label"], b["units"]))
    for k, b in ob["clean"].items():
        o = oo["clean"].get(k)
        if o is None or (o["label"], o["units"]) == (b["label"], b["units"]):
            continue
        out["changed"] += 1
        right_before = (b["label"] == "sold") == (b["truth"] == "sold") \
            if b["label"] not in ("unknown", "listed") else None
        right_after = (o["label"] == "sold") == (o["truth"] == "sold") \
            if o["label"] not in ("unknown", "listed") else None
        if right_after and right_before is not True:
            out["now_right"] += 1
        elif right_after is False and right_before is not False:
            out["now_wrong"] += 1
        else:
            out["other"] += 1
    out["independent_validation"] = out["changed"] > 0
    return out


PROBABILITY_SCORING = (
    "Not scored. The recomputed statistics hold everything up to the backup, so scoring"
    " the chances shown at past decisions with them would use later information; the"
    " chances actually shown are the stored daily pictures (kpi_snapshots), which no"
    " correction can change retroactively. A Brier or ECE of a correction needs its"
    " statistics recomputed as of each decision (a point-in-time rerun per day), which"
    " this PR does not build.")
SEPARATION = (
    "Training: the API auctions and their labels (what the corrections change). Calibration:"
    " the engine's own step inside every recompute (your mails through kpi_own_offsets /"
    " kpi_recal), run unchanged with the stored settings; no method or parameter is"
    " re-fitted by this tool. Evaluation: your auctions with a mail matched to an API"
    " auction id; the labelling rule never reads mails, so the label score is out of"
    " sample, but the same mails do enter the engine's calibration, so they are never used"
    " here to score probabilities.")


ROUNDING = 1e-9   # a relative difference this small is floating-point rounding


def stored_equal(stored: dict, s0: dict) -> dict:
    """S0 against the stored statistics: identical, or how they differ. A
    row whose only differences are numbers within ROUNDING (relative) is
    counted apart as rounding (another platform's floating-point library),
    never as equal; the exported entries are compared as the addon reads
    them."""
    diff = compare({"kpis": stored, "export": exported(stored), "labels": {}},
                   {"kpis": s0["kpis"], "export": s0["export"], "labels": {}})
    rounding = 0
    worst = 0.0
    for key in diff["changed_keys"]:
        a, b = stored.get(key), s0["kpis"].get(key)
        if a is None or b is None:
            continue
        rels = []
        for c in set(a) | set(b):
            x, y = a.get(c), b.get(c)
            if x != y:
                r = _rel(x, y) if _num(x) and _num(y) else None
                rels.append(r if r is not None else 1.0)
        if rels and max(rels) <= ROUNDING:
            rounding += 1
            worst = max(worst, max(rels))
    return {"identical": diff["rows_changed"] == 0, "rows": diff["rows"],
            "rows_changed": diff["rows_changed"], "rows_rounding_only": rounding,
            "rows_beyond_rounding": diff["rows_changed"] - rounding,
            "max_rel_rounding": worst, "rounding_threshold": ROUNDING,
            "export_projection_entries_changed": diff["layers"]["export_fields_changed"],
            "export_projection_note": PROJECTION_NOTE,
            "columns": diff["columns"], "first_keys": diff["changed_keys"][:20]}


def sensitivity(work: Path, inputs: dict, s0r: dict, s1: dict, cmp_s1: dict) -> dict | None:
    """Review §9 Q2: how much of S1 depends on where the units bought after a
    first end are put in sales_hourly (the hour of the new end, an
    imputation) versus left out (S1u, as the old code did). None while S1u
    is not computed."""
    s1u = load_scenario(work, "S1u", inputs)
    if s1u is None:
        return None
    cmp_u = compare(s0r, s1u)

    def above(c: dict) -> set:
        return {k for k, d in c["_rows"].items()
                if d["class"] == "export_changed_above_threshold"}
    a, b = above(cmp_s1), above(cmp_u)
    return {"S1u vs S0r": _strip(cmp_u), "S1u vs S1": _strip(compare(s1, s1u)),
            "above_threshold": {"S1": len(a), "S1u": len(b), "both": len(a & b),
                                "only_S1": len(a - b), "only_S1u": len(b - a)},
            "touched": {k: v for k, v in s1u["touched"].get("reappear", {}).items()
                        if k != "items"}}


def _strip(c: dict) -> dict:
    c = dict(c)
    c.pop("changed_keys", None)
    c.pop("_rows", None)
    return c


def settings_drift(a: dict | None, b: dict | None) -> dict | None:
    """Effective settings of two code versions: the keys only one of them
    has, and the keys whose value differs."""
    if a is None or b is None:
        return None
    return {"only_stored_code": sorted(set(a) - set(b)), "only_this_code": sorted(set(b) - set(a)),
            "different": {k: [a[k], b[k]] for k in sorted(set(a) & set(b)) if a[k] != b[k]}}


def report(folder: Path, stamp: str, work: Path, inputs: dict, run: dict,
           commit: str | None = None) -> dict:
    """Every scenario's comparison, from the work/<name>.json files (all of
    the same inputs, each with its content hash checked)."""
    from . import __version__
    runs = {}
    names = [n for n, _f, _r in RUNS] + (["S0c"] if inputs.get("stored_code") else [])
    for name in names:
        r = load_scenario(work, name, inputs)
        if r is None:
            raise ImpactError(f"scenario {name} not computed yet (--scenario {name})")
        runs[name] = r
    conn = pitbacktest.open_backup(folder, stamp)
    try:
        stored = kpi_rows(conn, inputs["region"])
        classes = item_classes(conn)
    finally:
        conn.close()
    s0r = runs["S0r"]
    with settings_in_effect(run):
        cmps = {n: compare(s0r, runs[n]) for n in ("S1", "S2", "S3")}
        results: dict = {
            "acceptance_s0_equals_stored": stored_equal(stored, runs["S0c"] if "S0c" in runs
                                                        else runs["S0"]),
            "acceptance_basis": ("S0c: the code that made the stored statistics"
                                 if "S0c" in runs else "S0: this code"),
            "code_drift": ({"S0 vs stored": stored_equal(stored, runs["S0"]),
                            "S0 vs S0c": _strip(compare(runs["S0c"], runs["S0"])),
                            "effective_settings": settings_drift(
                                runs["S0c"].get("settings_effective"),
                                runs["S0"].get("settings_effective"))}
                           if "S0c" in runs else None),
            "rollup_rebuild": _strip(compare(runs["S0"], s0r)),
            "corrections": {f"{n} vs S0r": _strip(cmps[n]) for n in ("S1", "S2", "S3")},
            "attribution": attribute(s0r, runs, cmps),
            "analysis": analysis(s0r, runs, classes, cmps),
            "touched": {n: {c: {k: v for k, v in t.items() if k != "items"}
                            | {"items": len(t["items"])} for c, t in runs[n]["touched"].items()}
                        for n in ("S1", "S2", "S3")},
            "validation": {
                "evidence": l1_evidence(s0r),
                "labels": {n: l1_score(runs[n]) for n, _f, _r in RUNS},
                "label_changes": {f"{n} vs S0r": l1_changes(s0r, runs[n])
                                  for n in ("S1", "S2", "S3")},
                "min_decided": MIN_L1,
                "probabilities": PROBABILITY_SCORING, "separation": SEPARATION},
            "windows": {"engine_days": inputs["engine_window_days"],
                        "label_mix_days": inputs["label_window_days"]},
            "thresholds": {"relevant_price_rel": RELEVANT_PRICE,
                           "relevant_chance_abs": RELEVANT_CHANCE,
                           "prices": list(EFFECTIVE_PRICES), "chances": list(EFFECTIVE_CHANCES),
                           "decisions": list(EFFECTIVE_DECISIONS), "top": TOP,
                           "meaning": "analytical thresholds on exported fields, not decisions",
                           "projection": PROJECTION_NOTE},
            "sensitivity_hourly_attribution": sensitivity(work, inputs, s0r, runs["S1"],
                                                          cmps["S1"]),
            "economic_claim": "none: statistics and exported fields that change are not an"
                              " economic improvement; that needs the replay and a controlled"
                              " experiment (PR 10)"}
    code = pitbacktest.code_version()
    code["files"] = package_files(package_root())
    if commit:
        code["commit"] = commit
    header = {"report_version": REPORT_VERSION, "source": f"backup {stamp}", "inputs": inputs,
              "app_version": __version__, "code": code,
              "stored_run": {k: v for k, v in run.items() if k != "settings"},
              "settings": run["settings"],
              "settings_effective": effective_settings(run["settings"]),
              "runs": {n: {"flags": list(runs[n]["flags"]),
                           "rollups_rebuilt": runs[n]["rollups_rebuilt"],
                           "seconds": runs[n].get("seconds")} for n in runs},
              # canonical: the content without the elapsed time; equal for equal runs
              "scenario_sha256": {n: runs[n]["content_sha256"] for n in runs},
              # the files' bytes: they also hold the elapsed time, so two identical
              # runs give identical canonical hashes but different file hashes
              "scenario_file_sha256": {n: file_bytes_sha256(work, n) for n in runs},
              "production_unchanged": True}
    return {"header": header, "results": results,
            "results_sha256": hashlib.sha256(pitbacktest.canonical(results).encode())
            .hexdigest()}


# -- command line ------------------------------------------------------------------------------
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("folder", help="the backups folder")
    ap.add_argument("stamp", help="the backup stamp, e.g. 20261214-030000")
    ap.add_argument("--work", required=True,
                    help="a new folder for the copies and the results (made by this tool)")
    ap.add_argument("--region", default="eu")
    ap.add_argument("--scenario", choices=[n for n, _f, _r in RUNS + SENSITIVITY_RUNS
                                           + _label_runs()] + ["S0c"])
    ap.add_argument("--stored-code", help="the downloader folder of the code (commit) that made"
                                          " the stored statistics, for S0c")
    ap.add_argument("--settings", help="a JSON file of the settings (when not recorded)")
    ap.add_argument("--days", type=int, default=None,
                    help="window of the label mix (default: the engine's window in effect)")
    ap.add_argument("--out", help="write the report here, a .json file (default: stdout)")
    args = ap.parse_args(argv)
    folder, work = Path(args.folder), Path(args.work)
    try:
        if args.out:
            check_out(Path(args.out), folder, work)
        _files(folder, args.stamp)
        claim_work(work, folder)
        settings = (json.loads(Path(args.settings).read_text(encoding="utf-8"))
                    if args.settings else None)
        with work_lock(work):
            conn = pitbacktest.open_backup(folder, args.stamp)
            try:
                run = stored_run(conn, args.region, settings)
                preflight(conn, args.region, run["now"])
                inputs = inputs_of(conn, folder, args.stamp, args.region, run, args.days,
                                   Path(args.stored_code) if args.stored_code else None)
            finally:
                conn.close()
            if args.scenario:
                r = run_scenario(folder, args.stamp, work, args.region, args.scenario, run,
                                 inputs)
                print(json.dumps({"scenario": args.scenario, "rows": len(r["kpis"]),
                                  "seconds": r["seconds"],
                                  "content_sha256": r["content_sha256"]}))
                return 0
            bind_work(work, inputs)
            rep = report(folder, args.stamp, work, inputs, run)
            # the inputs again after the report: a file changed meanwhile is refused
            if source_files(folder, args.stamp) != inputs["source_files"]:
                raise ImpactError("the backup changed while the report was made")
    except ImpactError as e:
        print(f"refused: {e}", file=sys.stderr)
        return 2
    text = json.dumps(rep, indent=1, sort_keys=True)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
        print(rep["results_sha256"])
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
