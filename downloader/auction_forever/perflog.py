"""Performance history of the background jobs (Download status page).

Each finished run of a job (download, statistics, addon import, backup) is
one line in data/work/job-runs.jsonl: when, how long, how it ended, how
many rows it handled and how long it waited for the database write lock.
It is written by the app's own process when the job ends (a plain file, no
database lock), and the oldest lines beyond PERF_KEEP are dropped.

The lock wait is counted in the job's process: history.begin_write and the
statistics publish add the time they waited for the write lock to
waited(); the job process sends the total with its result.
"""

from __future__ import annotations

import json
import logging
import statistics
import threading
import time
from pathlib import Path

log = logging.getLogger(__name__)

# -- settings (tuning.py, group "work") ----------------------------------------
PERF_KEEP = 2000            # runs kept in the history
PERF_SLOW_WAIT = 30         # a lock wait this long (seconds) is shown as a warning

FILE = "job-runs.jsonl"
LABELS = {"download": "Download", "statistics": "Statistics", "addon import": "Addon import",
          "backup": "Backup"}

_lock = threading.Lock()
_wait = [0.0]


# -- lock waits, counted in the job's process ------------------------------------------
def waited(seconds: float) -> None:
    with _lock:
        _wait[0] += max(0.0, seconds)


def take_lock_wait() -> float:
    """The lock wait counted since the last call (and start again from 0)."""
    with _lock:
        value, _wait[0] = _wait[0], 0.0
    return value


# -- the history file -------------------------------------------------------------------
def path(data_dir) -> Path:
    return Path(data_dir) / "work" / FILE


def record(data_dir, job: str, seconds: float, outcome: str = "ok", rows: int = 0,
           lock_wait: float = 0.0, detail: str = "", at: float | None = None) -> None:
    """Add one run (outcome: ok, nothing, stopped or failed)."""
    entry = {"at": int(at or time.time()), "job": job, "seconds": round(seconds, 2),
             "outcome": outcome, "rows": int(rows or 0), "lock_wait": round(lock_wait, 2),
             "detail": detail[:300]}
    file = path(data_dir)
    try:
        with _lock:
            file.parent.mkdir(parents=True, exist_ok=True)
            with file.open("a", encoding="utf-8") as f:
                f.write(json.dumps(entry) + "\n")
            if file.stat().st_size > PERF_KEEP * 400:  # trim now and then, not every time
                lines = file.read_text(encoding="utf-8").splitlines()
                if len(lines) > PERF_KEEP:
                    tmp = file.with_name(FILE + ".tmp")
                    tmp.write_text("\n".join(lines[-PERF_KEEP:]) + "\n", encoding="utf-8")
                    tmp.replace(file)
    except OSError as exc:
        log.warning("Could not save the job history: %s", exc)


def load(data_dir, since: float | None = None) -> list[dict]:
    """The runs kept, oldest first (only those at or after `since`)."""
    try:
        lines = path(data_dir).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out = []
    for line in lines:
        try:
            entry = json.loads(line)
        except ValueError:
            continue  # a line cut by a crash
        if isinstance(entry, dict) and (since is None or entry.get("at", 0) >= since):
            out.append(entry)
    return out


def summary(data_dir, now: float | None = None, hours: float = 24) -> list[dict]:
    """Per job, the runs of the last `hours`: runs, failures, typical and
    longest time, total lock wait, the last run."""
    now = now or time.time()
    by_job: dict[str, list[dict]] = {}
    for entry in load(data_dir, now - hours * 3600):
        by_job.setdefault(entry.get("job", "?"), []).append(entry)
    out = []
    for job in [j for j in LABELS if j in by_job] + sorted(set(by_job) - set(LABELS)):
        runs = by_job[job]
        worked = [r for r in runs if r.get("outcome") == "ok"] or runs
        times = [r.get("seconds", 0) for r in worked]
        out.append({
            "job": job, "label": LABELS.get(job, job), "runs": len(runs),
            "failed": sum(r.get("outcome") == "failed" for r in runs),
            "median": statistics.median(times) if times else 0.0,
            "longest": max(times) if times else 0.0,
            "rows": sum(r.get("rows", 0) for r in runs),
            "lock_wait": sum(r.get("lock_wait", 0) for r in runs),
            "max_wait": max((r.get("lock_wait", 0) for r in runs), default=0.0),
            "last": runs[-1]})
    return out


def summary_text(data_dir, now: float | None = None) -> str:
    from .fmt import duration

    now = now or time.time()
    rows = summary(data_dir, now)
    if not rows:
        return "Background jobs: no run in the last 24 hours yet."
    parts = []
    for s in rows:
        text = (f"{s['label']}: {s['runs']} run(s), usually {duration(s['median'])}"
                f" (longest {duration(s['longest'])})")
        if s["failed"]:
            text += f", {s['failed']} failed"
        if s["lock_wait"] >= 1:
            text += f", waited {duration(s['lock_wait'])} for the database"
            if s["max_wait"] >= PERF_SLOW_WAIT:
                text += f" (up to {duration(s['max_wait'])} at once: SLOW)"
        last = s["last"]
        text += f"; last {duration(now - last.get('at', now))} ago: {last.get('outcome', '?')}"
        parts.append(text)
    return "Background jobs, last 24 hours. " + ".  ".join(parts) + "."
