"""Profiling: where the app spends its time, written to a report file.

Switched on and off with the "Activate profiling" button of the Log page.
While it is on, every long task (the download, the statistics, the addon
import, the backup in their own processes, and the tasks of the window such
as "Analysing my auctions" or the reads of a page) is watched:

- A sampler looks every SAMPLE_SECONDS at what the task's thread is doing
  (its Python call stack, the app's own lines only). This counts waiting
  too: a slow database query, or a wait for another process's write, shows
  up as the line that runs it. A task that seems stuck shows where it is.
- Where possible the task also runs under cProfile (Python's profiler):
  how many times each function ran and the time spent in it.
- The progress steps of the task are kept with the time they started.

Each task run gives one text file in the "profiling" folder of the data
folder (Settings > Files), named after the time and the task, rewritten every
FLUSH_SECONDS while the task runs (so a task that is stopped or never ends
still leaves its report) and completed when it ends. Runs shorter than
MIN_SECONDS are not kept; only the newest KEEP_REPORTS files are kept.

Switching it on reaches tasks already running too (sampler only: cProfile
can only start with a task), so a task that is stuck can be looked at.
Switching it off stops profiling new tasks; the ones being profiled finish
their reports when they end.

Everything here is in-memory bookkeeping plus one file per task: it changes
no data and costs little (a few percent with cProfile, almost nothing for
the sampler).
"""

from __future__ import annotations

import cProfile
import io
import logging
import os
import platform
import pstats
import re
import sqlite3
import sys
import threading
import time
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

log = logging.getLogger(__name__)

# -- settings (tuning.py, group "work") ----------------------------------------
SAMPLE_SECONDS = 0.5   # how often the sampler looks at a task
FLUSH_SECONDS = 30     # how often the report of a running task is rewritten
MIN_SECONDS = 2.0      # shorter task runs leave no report
KEEP_REPORTS = 200     # report files kept (the oldest are deleted)
USE_CPROFILE = True    # also count calls with cProfile (slightly slower)

FOLDER = "profiling"
STACK_DEPTH = 14       # app lines kept per sampled stack
_PACKAGE = "auction_forever"

_lock = threading.RLock()
_folder: Path | None = None             # where reports go while profiling is on
_running: dict[int, str] = {}           # thread id -> task name (always kept, cheap)
_sessions: dict[int, "Session"] = {}    # thread id -> its session while profiling is on


def folder_of(data_dir) -> Path:
    return Path(data_dir) / FOLDER


def active() -> Path | None:
    """The report folder while profiling is on, else None."""
    return _folder


def start(folder) -> None:
    """Switch profiling on (in this process); tasks already running are
    watched from now on (sampler only)."""
    global _folder
    with _lock:
        _folder = Path(folder)
        running = [(tid, name) for tid, name in _running.items() if tid not in _sessions]
    for tid, name in running:
        s = Session(name, _folder, tid, use_cprofile=False, joined=True)
        with _lock:
            if tid in _running and tid not in _sessions:
                _sessions[tid] = s
                s.start()


def stop() -> None:
    """Switch profiling off: no new task is profiled. The tasks profiled now
    complete their reports when they end (they are rewritten meanwhile)."""
    global _folder
    with _lock:
        _folder = None


@contextmanager
def task(name: str, folder=None) -> Iterator["Session | None"]:
    """Runs a task (in the current thread) under the profiler while
    profiling is on. Yields its session, or None. folder: profile into it
    even if profiling is not on in this process (the job processes)."""
    tid = threading.get_ident()
    with _lock:
        _running[tid] = name
        target = Path(folder) if folder else _folder
        session = None
        if target is not None and tid not in _sessions:
            session = Session(name, target, tid, use_cprofile=USE_CPROFILE)
            _sessions[tid] = session
    if session is not None:
        session.start()
    outcome = "ended"
    try:
        yield session
    except BaseException as exc:
        outcome = f"ended with {type(exc).__name__}: {exc}"[:300]
        raise
    finally:
        with _lock:
            _running.pop(tid, None)
            current = _sessions.pop(tid, None)
        if current is not None:
            current.finish(note=outcome)


def note(text: str) -> None:
    """A progress step of the task of the current thread (for its timeline)."""
    s = _sessions.get(threading.get_ident())
    if s is not None:
        s.note(text)


def noting(progress):
    """progress(text, done, total) that also adds each step to the timeline."""
    def report(text, done=None, total=None):
        note(f"{text} ({done} of {total})" if total else str(text))
        return progress(text, done, total)

    for attr in ("end",):
        if hasattr(progress, attr):
            setattr(report, attr, getattr(progress, attr))
    return report


# -- one profiled task run --------------------------------------------------------------
class Session:
    def __init__(self, name: str, folder: Path, tid: int, use_cprofile: bool = True,
                 joined: bool = False):
        self.name = name
        self.folder = Path(folder)
        self.tid = tid
        self.joined = joined          # profiling started while the task ran
        self.started = time.time()
        self.t0 = time.monotonic()
        self.samples = 0
        self.stacks: Counter = Counter()
        self.lines: Counter = Counter()   # the innermost app line of each sample
        self.timeline: list[tuple[float, str]] = []
        self.profile: Any = None
        self.use_cprofile = use_cprofile
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._done = False
        self._file = self.folder / (time.strftime("%Y%m%d-%H%M%S", time.localtime(self.started))
                                    + f"-{os.getpid()}-{_slug(name)}.txt")

    def start(self) -> None:
        if self.use_cprofile and self.tid == threading.get_ident():
            try:
                self.profile = cProfile.Profile()
                self.profile.enable()
            except (ValueError, RuntimeError):  # another profiler is on (one at a time)
                self.profile = None
        self._thread = threading.Thread(target=self._sample_loop, daemon=True,
                                        name=f"profiler-{self.name}")
        self._thread.start()

    def note(self, text: str) -> None:
        with _lock:
            self.timeline.append((time.monotonic() - self.t0, text[:200]))
            if len(self.timeline) > 2000:   # a step every 2 s for hours: keep the start
                del self.timeline[1000:1500]

    def _sample_loop(self) -> None:
        last_flush = time.monotonic()
        while not self._stop.wait(SAMPLE_SECONDS):
            frame = sys._current_frames().get(self.tid)
            if frame is None:
                continue
            self._sample(frame)
            del frame
            if time.monotonic() - last_flush >= FLUSH_SECONDS:
                last_flush = time.monotonic()
                self._write(final=False)

    def _sample(self, frame) -> None:
        stack: list[str] = []
        innermost = None   # the innermost line outside the app (a library), if any
        f = frame
        while f is not None and len(stack) < 60:
            code = f.f_code
            fname = code.co_filename.replace("\\", "/")
            if _PACKAGE in fname:
                where = f"{fname.rsplit(_PACKAGE + '/', 1)[-1]}:{f.f_lineno} {code.co_name}"
                stack.append(where)
            elif innermost is None and not stack:
                innermost = f"{Path(fname).name}:{f.f_lineno} {code.co_name}"
            f = f.f_back
        with _lock:
            self.samples += 1
            if stack:
                self.lines[stack[0]] += 1
                self.stacks[" < ".join(stack[:STACK_DEPTH])] += 1
            elif innermost:
                self.lines[innermost] += 1

    def finish(self, note: str = "ended") -> None:
        if self._done:
            return
        self._done = True
        self._stop.set()
        if self.profile is not None:
            try:
                self.profile.disable()
            except (ValueError, RuntimeError):
                pass
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(timeout=2)
        self.ending = note
        seconds = time.monotonic() - self.t0
        if seconds < MIN_SECONDS and not self.joined:
            try:  # a short run: drop a report written meanwhile
                self._file.unlink(missing_ok=True)
            except OSError:
                pass
            return
        self._write(final=True)
        prune(self.folder)

    # -- the report ----------------------------------------------------------------------
    def report(self, final: bool) -> str:
        seconds = time.monotonic() - self.t0
        out = io.StringIO()
        w = out.write
        w("Auction Forever profiling report\n")
        w("=" * 72 + "\n")
        w(f"Task:       {self.name}\n")
        w(f"Started:    {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(self.started))}"
          f"{'  (profiling switched on while it ran)' if self.joined else ''}\n")
        w(f"Duration:   {seconds:,.1f} s"
          f"{'' if final else '  (still running when written)'}\n")
        w(f"Status:     {getattr(self, 'ending', 'running') if final else 'running'}\n")
        w(f"Process:    {os.getpid()}  Python {platform.python_version()}  SQLite"
          f" {sqlite3.sqlite_version}  {platform.platform()}  {os.cpu_count()} CPUs\n")
        w(f"Sampler:    every {SAMPLE_SECONDS} s, {self.samples:,} samples\n")
        data_dir = self.folder.parent
        sizes = []
        for name in ("history.db", "history.db-wal", "stats.db", "stats.db-wal", "addon.db",
                     "addon.db-wal"):
            try:
                sizes.append(f"{name} {(data_dir / name).stat().st_size / 1e6:,.0f} MB")
            except OSError:
                pass
        if sizes:
            w(f"Database:   {', '.join(sizes)}\n")
        with _lock:
            timeline = list(self.timeline)
            lines = self.lines.most_common(40)
            stacks = self.stacks.most_common(25)
            total = max(1, self.samples)

        w("\n-- Steps (progress of the task, with the time each one took) --\n")
        for i, (at, text) in enumerate(timeline):
            end = timeline[i + 1][0] if i + 1 < len(timeline) else seconds
            w(f"{at:9.1f} s  +{end - at:8.1f} s  {text}\n")
        if not timeline:
            w("(no steps reported)\n")

        w("\n-- Where the time goes (share of samples by the innermost app line: its own"
          " Python work or a call it waits for, such as a database query) --\n")
        for where, n in lines:
            w(f"{n / total:6.1%}  {n * SAMPLE_SECONDS:9.1f} s  {where}\n")
        w("\n-- Most frequent call stacks (innermost first) --\n")
        for stack, n in stacks:
            w(f"{n / total:6.1%}  {stack}\n")

        if final and self.profile is not None:
            for key, title in (("cumulative", "cumulative time (with the functions called)"),
                               ("tottime", "own time (without the functions called)")):
                w(f"\n-- cProfile: top functions by {title} --\n")
                s = io.StringIO()
                try:
                    st = pstats.Stats(self.profile, stream=s)
                    st.strip_dirs().sort_stats(key).print_stats(35)
                except (TypeError, ValueError):  # nothing was recorded
                    s.write("(no data)\n")
                w(_trim_pstats(s.getvalue()))
        elif final:
            w("\n(cProfile was not used for this run: only the sampler.)\n")
        return out.getvalue()

    def _write(self, final: bool) -> None:
        try:
            text = self.report(final)
            self.folder.mkdir(parents=True, exist_ok=True)
            tmp = self._file.with_name(self._file.name + ".tmp")
            tmp.write_text(text, encoding="utf-8")
            tmp.replace(self._file)
        except OSError as exc:
            log.warning("Could not write the profiling report: %s", exc)


def _trim_pstats(text: str) -> str:
    lines = text.splitlines()
    start = next((i for i, line in enumerate(lines) if "ncalls" in line), 0)
    return "\n".join(lines[start:]) + "\n"


def _slug(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", name).strip("-").lower()[:40] or "task"


def prune(folder) -> None:
    """Keep only the newest KEEP_REPORTS reports."""
    try:
        files = sorted(Path(folder).glob("*.txt"), key=lambda p: p.stat().st_mtime)
        for p in files[:-KEEP_REPORTS] if len(files) > KEEP_REPORTS else []:
            p.unlink(missing_ok=True)
    except OSError:
        pass


def reports(folder) -> list[Path]:
    """The report files, newest first."""
    try:
        return sorted(Path(folder).glob("*.txt"), key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        return []
