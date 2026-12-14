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
statistics (``kpi_snapshot_runs``) and with the clock frozen at its time, so
that the same inputs give the same bytes. Nothing in the app reads this
module; it never opens the app's files, and a backup is only copied.

Usage (one scenario per call, so that each fits a time limit; then the report)::

    python -m auction_forever.correctionimpact <backups> <stamp> --work <dir> --scenario S0
    ...                                                                      --scenario S3
    python -m auction_forever.correctionimpact <backups> <stamp> --work <dir> --out report.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sqlite3
import sys
import time
from contextlib import contextmanager
from pathlib import Path

from . import pitbacktest

REPORT_VERSION = 1
CORRECTIONS = pitbacktest.CORRECTIONS
# name -> (flags, rollups added up again)
RUNS = (("S0", (), False), ("S0r", (), True)) + tuple(
    (name, flags, True) for name, flags in pitbacktest.SCENARIOS[1:])
CODE_FILES = ("correctionimpact", "pitbacktest", "kpis", "analysis", "sellmodel", "ownresults",
              "history", "selltiming", "gearprice", "filltable", "wallrule", "rulesab",
              "broker_export", "tuning")
SKIP_COLUMNS = ("computed_at",)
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


def make_copy(folder: Path, stamp: str, dest: Path) -> Path:
    """The three files of the backup copied to dest as history.db, stats.db
    and addon.db (the names the app's code opens). Returns history.db."""
    if dest.resolve() == Path(folder).resolve() or Path(folder).resolve() in dest.resolve().parents:
        raise ImpactError("the work folder may not be inside the backup folder")
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    for part, src in _files(folder, stamp).items():
        shutil.copyfile(src, dest / f"{part}.db")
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


# -- the corrections ---------------------------------------------------------------------------
def correct(conn, region: str, flags: tuple) -> dict:
    """Applies the corrections to the copy. Returns, per correction, the rows
    changed and the items they belong to (attribution)."""
    from .history import guess_outcome
    out: dict = {}
    if "reappear" in flags:
        rows = conn.execute(
            "SELECT a.house_id, a.auction_id, a.item_id, a.time_left, a.last_seen, a.expires_lo,"
            " a.start_quantity, a.quantity, (SELECT MIN(s.taken_at) FROM snapshots s"
            " WHERE s.region = a.region AND s.house_id = a.house_id AND s.taken_at > a.last_seen)"
            " FROM auctions a WHERE a.region = ? AND a.ended_at IS NOT NULL"
            " AND a.last_seen >= a.ended_at ORDER BY a.house_id, a.auction_id",
            (region,)).fetchall()
        updates = []
        labels: dict[str, int] = {}
        for house, aid, _item, time_left, last, lo, start, qty, nxt in rows:
            partial = max(0, int(start or 0) - int(qty or 0))
            if nxt is None:
                outcome, ended, sold, signal = None, None, partial, None
                labels["still listed"] = labels.get("still listed", 0) + 1
            else:
                outcome = guess_outcome(time_left, (nxt - last) / 3600, nxt, lo)
                ended = nxt
                sold = partial + (int(qty or 0) if outcome == "sold" else 0)
                signal = "" if outcome == "sold" else None
                labels[outcome] = labels.get(outcome, 0) + 1
            updates.append((ended, outcome, sold, signal, region, house, aid))
        conn.executemany(
            "UPDATE auctions SET ended_at = ?, outcome = ?, sold_quantity = ?, cancel_signal = ?,"
            " cancel_ref = NULL, p_sold = NULL WHERE region = ? AND house_id = ?"
            " AND auction_id = ?", updates)
        out["reappear"] = {"rows": len(rows), "new_labels": dict(sorted(labels.items())),
                           "items": sorted({r[2] for r in rows})}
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
    from . import kpis, tuning
    with tuning.trial(run["settings"]), frozen_clock(run["now"]):
        kpis.compute_kpis(conn, region, now=run["now"], prepare=False)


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
        if any(entry[i] for i in range(5)):
            out[key] = entry
    return out


def label_mix(conn, region: str, now: int, days: int) -> dict[str, dict]:
    """Per item: auctions ended in the statistics window by label, and units
    counted as sold."""
    out: dict[str, dict] = {}
    for item, outcome, signal, n, units in conn.execute(
            "SELECT item_id, COALESCE(outcome, 'listed'), COALESCE(cancel_signal, ''), COUNT(*),"
            " SUM(CASE WHEN outcome = 'sold' THEN sold_quantity ELSE 0 END) FROM auctions"
            " WHERE region = ? AND ended_at > ? AND ended_at <= ? GROUP BY 1, 2, 3",
            (region, now - days * 86400, now)):
        d = out.setdefault(str(item), {"sold": 0, "cancelled": 0, "expired": 0, "unknown": 0,
                                       "sold_units": 0})
        label = "cancelled" if outcome == "sold" and signal in ("relist", "undercut") else outcome
        d[label] = d.get(label, 0) + n
        d["sold_units"] += int(units or 0)
    return out


def l1_labels(conn, region: str, now: int) -> dict[str, dict]:
    """Your auctions whose true result a mail gives (sold / expired /
    cancelled, matched to an API auction id): the label the scenario holds
    for them. L1 truth, read up to now."""
    out = {}
    for aid, house, truth, qty, outcome, sold, signal in pitbacktest._rows(
            conn, "SELECT r.auction_id, a.house_id, r.outcome, r.quantity, a.outcome,"
            " a.sold_quantity, a.cancel_signal FROM my_auction_results r JOIN auctions a"
            " ON a.region = r.region AND a.auction_id = r.auction_id"
            " AND (r.house_id IS NULL OR a.house_id = r.house_id)"
            " WHERE r.region = ? AND r.received_at <= ? AND r.auction_id IS NOT NULL"
            " AND r.outcome IN ('sold', 'expired', 'cancelled') ORDER BY 1, 2", (region, now)):
        label = outcome or "listed"
        if outcome == "sold" and signal in ("relist", "undercut"):
            label = "cancelled"
        out[f"{house}|{aid}"] = {"truth": truth, "truth_units": qty, "label": label,
                                 "units": sold}
    return out


def _run_stored_code(folder: Path, stamp: str, work: Path, region: str, run: dict,
                     inputs: dict) -> dict:
    code = inputs.get("stored_code")
    if not code:
        raise ImpactError("S0c needs --stored-code (the code that made the stored statistics)")
    copy_dir = work / "copy-S0c"
    history = make_copy(folder, stamp, copy_dir)
    started = time.monotonic()
    try:
        conn = connect_copy(history)
        try:
            cols = _columns(conn)
        finally:
            conn.close()
        rows = run_stored_code(history, Path(code["path"]), region, run, cols,
                               work / "S0c.rows.part")
    finally:
        shutil.rmtree(copy_dir, ignore_errors=True)
        (work / "S0c.rows.part").unlink(missing_ok=True)
    result = {"name": "S0c", "inputs": inputs, "flags": [], "rollups_rebuilt": False,
              "touched": {}, "kpis": rows, "export": exported(rows), "labels": {}, "l1": {},
              "seconds": round(time.monotonic() - started, 1)}
    tmp = work / "S0c.json.part"
    tmp.write_text(json.dumps(result, sort_keys=True), encoding="utf-8")
    tmp.replace(work / "S0c.json")
    return result


def _columns(conn) -> list[str]:
    from . import kpis
    have = {r[1] for r in conn.execute("PRAGMA table_info(item_kpis)")}
    return [c for c in kpis.KPI_COLUMNS if c not in SKIP_COLUMNS and c in have]


def code_hash() -> str:
    here = Path(__file__).resolve().parent
    h = hashlib.sha256()
    for f in CODE_FILES:
        h.update(f.encode() + b"\0" + (here / f"{f}.py").read_bytes())
    return h.hexdigest()


def inputs_of(conn, stamp: str, region: str, days: int, run: dict,
              stored_code: Path | None = None) -> dict:
    """What every scenario of one comparison must share: the backup (its
    stamp and identity), region, window, the stored run's time and settings,
    and the code."""
    return {"stamp": stamp, "region": region, "days": int(days), "now": run["now"],
            "run_id": run["run_id"], "settings_basis": run["basis"],
            "settings_hash": run["settings_hash"],
            "source_identity": pitbacktest.source_identity(conn, region),
            "code_sha256": code_hash(),
            "migrated_from": schema if (schema := schema_of(conn)) < current_schema() else None,
            "stored_code": ({"path": str(Path(stored_code).resolve()), **code_identity(stored_code)}
                            if stored_code else None)}


def current_schema() -> int:
    from .history import SCHEMA_VERSION
    return int(SCHEMA_VERSION)


def bind_work(work: Path, inputs: dict) -> None:
    """A work folder serves one comparison: its first use records the
    inputs (work/inputs.json); a later use with other inputs is refused, so
    scenarios of different backups, windows, settings or code never mix."""
    work.mkdir(parents=True, exist_ok=True)
    path = work / "inputs.json"
    if path.exists():
        had = json.loads(path.read_text(encoding="utf-8"))
        differ = sorted(k for k in set(had) | set(inputs) if had.get(k) != inputs.get(k))
        if differ:
            raise ImpactError("this work folder holds a comparison of other inputs:"
                              f" {', '.join(differ)} differ")
        return
    if any(work.iterdir()):
        raise ImpactError("the work folder is not empty and holds no comparison")
    path.write_text(json.dumps(inputs, sort_keys=True), encoding="utf-8")


def load_scenario(work: Path, name: str, inputs: dict) -> dict | None:
    path = work / f"{name}.json"
    if not path.exists():
        return None
    r = json.loads(path.read_text(encoding="utf-8"))
    if r.get("inputs") != inputs:
        raise ImpactError(f"scenario {name} was computed from other inputs")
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
try:
    with tuning.trial(json.loads(settings)):
        kpis.compute_kpis(conn, region, now=now, prepare=False)
finally:
    time.time = real
cols = json.loads(cols)
rows = {}
for r in conn.execute(f"SELECT scope, item_id, suffix, {', '.join(cols)} FROM item_kpis"
                      " WHERE region = ? ORDER BY 1, 2, 3", (region,)):
    rows[f"{r[0]}|{r[1]}|{r[2] or ''}"] = dict(zip(cols, r[3:]))
conn.close()
open(out, "w", encoding="utf-8").write(json.dumps(rows, sort_keys=True))
"""


def code_identity(code_dir: Path) -> dict:
    """The commit of a code tree (git, when it is one) and a hash of its
    statistics modules."""
    import subprocess
    root = Path(code_dir).resolve()
    try:
        commit = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], text=True,
                                capture_output=True, timeout=10).stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        commit = None
    h = hashlib.sha256()
    for f in CODE_FILES[2:]:
        path = root / "auction_forever" / f"{f}.py"
        h.update(f.encode() + b"\0" + (path.read_bytes() if path.exists() else b""))
    return {"commit": commit, "files_sha256": h.hexdigest()}


def run_stored_code(history: Path, code_dir: Path, region: str, run: dict,
                    cols: list[str], out: Path) -> dict:
    """S0 by another code tree, in its own process (its modules never mix
    with this one's)."""
    import subprocess
    subprocess.run([sys.executable, "-I", "-c", STORED_CODE_SCRIPT, str(Path(code_dir).resolve()),
                    str(history), region, str(run["now"]), json.dumps(run["settings"]),
                    json.dumps(cols), str(out)], check=True, timeout=7200)
    return json.loads(out.read_text(encoding="utf-8"))


def run_scenario(folder: Path, stamp: str, work: Path, region: str, name: str,
                 run: dict, inputs: dict, days: int = 14) -> dict:
    """One scenario in its own copy of the backup; the copy is deleted
    afterwards. The result is written to work/<name>.json (with the inputs)
    and returned. Already computed with the same inputs: returned as is."""
    bind_work(work, inputs)
    done = load_scenario(work, name, inputs)
    if done is not None:
        return done
    if name == "S0c":
        return _run_stored_code(folder, stamp, work, region, run, inputs)
    flags, rebuild = next((f, r) for n, f, r in RUNS if n == name)
    copy_dir = work / f"copy-{name}"
    history = make_copy(folder, stamp, copy_dir)
    started = time.monotonic()
    if inputs.get("migrated_from") is not None:
        migrate_copy(history)
    conn = connect_copy(history)
    try:
        touched = correct(conn, region, flags)
        if rebuild:
            rebuild_rollups(conn, region)
        recompute(conn, region, run)
        rows = kpi_rows(conn, region)
        result = {"name": name, "inputs": inputs, "flags": list(flags),
                  "rollups_rebuilt": rebuild,
                  "touched": touched, "kpis": rows, "export": exported(rows),
                  "labels": label_mix(conn, region, run["now"], days),
                  "l1": l1_labels(conn, region, run["now"]),
                  "seconds": round(time.monotonic() - started, 1)}
    finally:
        conn.close()
        shutil.rmtree(copy_dir, ignore_errors=True)
    tmp = work / f"{name}.json.part"
    tmp.write_text(json.dumps(result, sort_keys=True), encoding="utf-8")
    tmp.replace(work / f"{name}.json")      # never a half-written scenario
    return result


# -- comparison --------------------------------------------------------------------------------
# What the addon acts on (Data.lua fields, broker_export.FIELDS): the effective
# recommendation. Reporting thresholds only (what counts as an economically
# relevant change in this report); no model reads them.
EFFECTIVE_PRICES = ("rec", "p2", "p8", "p24", "floor", "max", "res", "gpr")
EFFECTIVE_DECISIONS = ("when", "recL", "l2", "l8", "l24", "why")
EFFECTIVE_CHANCES = ("c2", "c8", "c24", "g2", "g8", "g24")
RELEVANT_PRICE = 0.01     # a recommended price moved by 1 % or more
RELEVANT_CHANCE = 0.05    # a shown chance moved by 5 points or more
TOP = 20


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
    """How the Data.lua entry of one item changed: per effective field, and
    whether the change is economically relevant (RELEVANT_PRICE,
    RELEVANT_CHANCE, any changed decision)."""
    if a == b:
        return {"changed": False, "relevant": False, "fields": {}, "score": 0.0}
    if a is None or b is None:
        return {"changed": True, "relevant": True, "fields": {"(entry)": [a is not None,
                                                                         b is not None]},
                "score": 1.0}
    names = _fields()
    fields = {}
    relevant = False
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
            relevant |= r >= RELEVANT_PRICE
        elif f in EFFECTIVE_CHANCES:
            d = abs(float(y) - float(x)) if _num(x) and _num(y) else 1.0  # type: ignore[arg-type]
            score = max(score, d)
            relevant |= d >= RELEVANT_CHANCE
        elif f in EFFECTIVE_DECISIONS:
            score = max(score, 1.0)
            relevant = True
    return {"changed": True, "relevant": relevant, "fields": fields, "score": round(score, 6)}


def compare(base: dict, other: dict, top: int = TOP) -> dict:
    """Item by item (scope|item|suffix): statistics changed (item_kpis) and
    effective recommendations changed (the Data.lua entry); absolute and
    relative changes per column with their distribution; rows split into
    unchanged / statistics only / recommendation changed below the
    thresholds / economically relevant; the `top` rows most affected."""
    keys = sorted(set(base["kpis"]) | set(other["kpis"]))
    classes = {"unchanged": 0, "statistics_only": 0, "recommendation_minor": 0,
               "recommendation_relevant": 0}
    col_abs: dict[str, list] = {}
    col_rel: dict[str, list] = {}
    group_items = {g: 0 for g in GROUPS}
    group_rel: dict[str, list] = {g: [] for g in GROUPS}
    exp_fields: dict[str, int] = {}
    changed_keys = []
    ranked = []
    for key in keys:
        a, b = base["kpis"].get(key), other["kpis"].get(key)
        eff = effective_change(base["export"].get(key), other["export"].get(key))
        if a == b and not eff["changed"]:
            classes["unchanged"] += 1
            continue
        changed_keys.append(key)
        stats_score = 0.0
        if a is None or b is None:
            stats_score = 1.0
        else:
            hit = set()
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
        cls = ("recommendation_relevant" if eff["relevant"] else
               "recommendation_minor" if eff["changed"] else "statistics_only")
        classes[cls] += 1
        ranked.append((cls == "recommendation_relevant", eff["score"], stats_score, key, eff))
    ranked.sort(key=lambda r: (not r[0], -r[1], -r[2], r[3]))
    return {
        "rows": len(keys), "rows_changed": len(changed_keys), "classes": classes,
        "groups": {g: {"items": group_items[g], "rel_change": _dist(group_rel[g])}
                   for g in GROUPS},
        "columns": {c: {"rows": max(len(col_rel.get(c, [])), len(col_abs.get(c, []))),
                        "abs_change": _dist(col_abs.get(c, [])),
                        "rel_change": _dist(col_rel.get(c, []))}
                    for c in sorted(set(col_abs) | set(col_rel))},
        "export_fields": dict(sorted(exp_fields.items())),
        "label_items_changed": sum(1 for k in set(base["labels"]) | set(other["labels"])
                                   if base["labels"].get(k) != other["labels"].get(k)),
        "top": [{"key": k, "relevant": rel, "recommendation_score": sc,
                 "statistics_max_rel_change": round(st, 6), "fields": e["fields"]}
                for rel, sc, st, k, e in ranked[:top]],
        "changed_keys": changed_keys}


def attribute(s0r: dict, runs: dict) -> dict:
    """Every changed row of S1 / S2 against S0r split into items the
    correction touched (direct) and others (through market-wide figures);
    every changed row of S3 attributed to reappear (S3 equals S1 there),
    cap_units (equals S2) or their interaction (neither)."""
    out: dict = {}
    for name, corr in (("S1", "reappear"), ("S2", "cap_units")):
        r = runs[name]
        touched = {str(i) for i in r["touched"].get(corr, {}).get("items", [])}
        keys = compare(s0r, r)["changed_keys"]
        direct = [k for k in keys if k.split("|")[1] in touched]
        out[name] = {"correction": corr, "rows_changed": len(keys), "direct": len(direct),
                     "market_wide": len(keys) - len(direct)}
    s1, s2, s3 = runs["S1"]["kpis"], runs["S2"]["kpis"], runs["S3"]["kpis"]
    counts = {"reappear": 0, "cap_units": 0, "both_same": 0, "interaction": 0}
    for key in compare(s0r, runs["S3"])["changed_keys"]:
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


MIN_L1 = 30   # fewer decided own auctions than this: the label score is declared insufficient


def l1_score(run: dict) -> dict:
    """Your auctions whose true result a mail gives: the scenario's label
    against the truth (sold or not). The labelling rule reads no mail, so
    this evidence is never its training data."""
    m: dict = {"n": 0, "tp": 0, "fp": 0, "fn": 0, "tn": 0, "unknown": 0, "listed": 0,
               "units_abs_error": 0}
    for v in run["l1"].values():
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
    """Your auctions with a mail whose label the correction changed, and
    whether the new label agrees with the truth more often."""
    out = {"changed": 0, "now_right": 0, "now_wrong": 0, "other": 0}
    for k, b in base["l1"].items():
        o = other["l1"].get(k)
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
            "export_entries_changed": diff["classes"]["recommendation_minor"]
            + diff["classes"]["recommendation_relevant"],
            "columns": diff["columns"], "first_keys": diff["changed_keys"][:20]}


def _strip(c: dict) -> dict:
    c = dict(c)
    c.pop("changed_keys", None)
    return c


def report(folder: Path, stamp: str, work: Path, inputs: dict, run: dict,
           commit: str | None = None) -> dict:
    """Every scenario's comparison, from the work/<name>.json files (all of
    the same inputs)."""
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
    finally:
        conn.close()
    s0r = runs["S0r"]
    results: dict = {
        "acceptance_s0_equals_stored": stored_equal(stored, runs["S0c"] if "S0c" in runs
                                                    else runs["S0"]),
        "acceptance_basis": ("S0c: the code that made the stored statistics" if "S0c" in runs
                             else "S0: this code"),
        "code_drift": ({"S0 vs stored": stored_equal(stored, runs["S0"]),
                        "S0 vs S0c": _strip(compare(runs["S0c"], runs["S0"]))}
                       if "S0c" in runs else None),
        "rollup_rebuild": _strip(compare(runs["S0"], s0r)),
        "corrections": {f"{n} vs S0r": _strip(compare(s0r, runs[n])) for n in ("S1", "S2", "S3")},
        "attribution": attribute(s0r, runs),
        "touched": {n: {c: {k: v for k, v in t.items() if k != "items"}
                        | {"items": len(t["items"])} for c, t in runs[n]["touched"].items()}
                    for n in ("S1", "S2", "S3")},
        "validation": {
            "labels": {n: l1_score(runs[n]) for n, _f, _r in RUNS},
            "label_changes": {f"{n} vs S0r": l1_changes(s0r, runs[n]) for n in ("S1", "S2", "S3")},
            "min_decided": MIN_L1,
            "probabilities": PROBABILITY_SCORING, "separation": SEPARATION},
        "thresholds": {"relevant_price_rel": RELEVANT_PRICE, "relevant_chance_abs": RELEVANT_CHANCE,
                       "prices": list(EFFECTIVE_PRICES), "chances": list(EFFECTIVE_CHANCES),
                       "decisions": list(EFFECTIVE_DECISIONS), "top": TOP},
        "economic_claim": "none: statistics and recommendations that change are not an"
                          " economic improvement; that needs the replay and a controlled"
                          " experiment (PR 10)"}
    code = pitbacktest.code_version()
    here = Path(__file__).resolve().parent
    code["files"] = {f: hashlib.sha256((here / f"{f}.py").read_bytes()).hexdigest()
                     for f in CODE_FILES}
    if commit:
        code["commit"] = commit
    header = {"report_version": REPORT_VERSION, "source": f"backup {stamp}", "inputs": inputs,
              "app_version": __version__, "code": code,
              "stored_run": {k: v for k, v in run.items() if k != "settings"},
              "settings": run["settings"],
              "runs": {n: {"flags": list(runs[n]["flags"]),
                           "rollups_rebuilt": runs[n]["rollups_rebuilt"],
                           "seconds": runs[n].get("seconds")} for n in runs},
              "scenario_sha256": {n: hashlib.sha256(pitbacktest.canonical(
                  {k: v for k, v in runs[n].items() if k != "seconds"}).encode()).hexdigest()
                  for n in runs},
              "production_unchanged": True}
    return {"header": header, "results": results,
            "results_sha256": hashlib.sha256(pitbacktest.canonical(results).encode())
            .hexdigest()}


# -- command line ------------------------------------------------------------------------------
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("folder", help="the backups folder")
    ap.add_argument("stamp", help="the backup stamp, e.g. 20261214-030000")
    ap.add_argument("--work", required=True, help="a folder for the copies and the results")
    ap.add_argument("--region", default="eu")
    ap.add_argument("--scenario", choices=[n for n, _f, _r in RUNS] + ["S0c"])
    ap.add_argument("--stored-code", help="the downloader folder of the code (commit) that made"
                                          " the stored statistics, for S0c")
    ap.add_argument("--settings", help="a JSON file of the settings (when not recorded)")
    ap.add_argument("--days", type=int, default=14, help="window of the label mix")
    ap.add_argument("--out", help="write the report here (default: stdout)")
    args = ap.parse_args(argv)
    folder, work = Path(args.folder), Path(args.work)
    try:
        if work.resolve() == folder.resolve() or folder.resolve() in work.resolve().parents:
            raise ImpactError("the work folder may not be inside the backup folder")
        if args.out and (Path(args.out).resolve().parent == folder.resolve()
                         or Path(args.out).suffix.lower() in (".db", ".lua")):
            raise ImpactError("the report may not be written into the backup folder or over"
                              " a database or Lua file")
        _files(folder, args.stamp)
        settings = (json.loads(Path(args.settings).read_text(encoding="utf-8"))
                    if args.settings else None)
        conn = pitbacktest.open_backup(folder, args.stamp)
        try:
            run = stored_run(conn, args.region, settings)
            inputs = inputs_of(conn, args.stamp, args.region, args.days, run,
                               Path(args.stored_code) if args.stored_code else None)
        finally:
            conn.close()
        if args.scenario:
            r = run_scenario(folder, args.stamp, work, args.region, args.scenario, run, inputs,
                             args.days)
            print(json.dumps({"scenario": args.scenario, "rows": len(r["kpis"]),
                              "seconds": r["seconds"]}))
            return 0
        bind_work(work, inputs)
        rep = report(folder, args.stamp, work, inputs, run)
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
