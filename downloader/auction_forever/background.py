"""How the app's background work runs side by side.

Three kinds of work run independently, each in its own process (Python
runs one thread at a time per process, so a heavy job in the window's
process would make the window stutter):

* the API download (worker.ProcessDownloader, driven by scheduler.py): it
  downloads the auction houses and saves the new scans, nothing more;
* the statistics (statsjob.py): combines the new scans by market and
  recomputes the selling statistics, aside, then publishes them at once;
* the addon import (addonjob.py): reads the in-game scanner and Price Broker
  files every few minutes.

None waits for another: they only share the database file. SQLite lets
any number of readers work while one process writes (WAL mode), and the
writers take turns: every write transaction takes the write lock at its
start (BEGIN IMMEDIATE) and waits up to BUSY_SECONDS for another process's
write to end. Each job keeps its writes short; long work (downloading,
reading, computing) runs outside write transactions.

Maintenance (clear the database, delete downloads, unify, move the data)
needs everything else stopped: it takes the WorkGate exclusively, which
waits for the running jobs to end and holds new ones back meanwhile.
"""

from __future__ import annotations

import importlib
import logging
import multiprocessing as mp
import queue
import threading
import time
import weakref
from contextlib import contextmanager
from typing import Any, Callable

from . import perflog, profiling

log = logging.getLogger(__name__)

# -- settings (tuning.py, group "work") ----------------------------------------
BUSY_SECONDS = 600          # a writer waits this long for another process's write
ADDON_CHECK_MINUTES = 5     # the addon files are checked this often
LOG_SECONDS = 5             # a running task writes a line to the Log page this often
STATS_MIN_GAP_MINUTES = 0   # at least this long between two statistics runs
WINDOW_WRITE_SECONDS = 0.5  # the window waits this long for a write, then queues it

LABELS = {"download": "download", "stats": "statistics", "addon": "addon import",
          "backup": "backup"}


class Cancelled(Exception):
    """A job was asked to stop; nothing it computed was published."""


# -- who may run -----------------------------------------------------------------
class WorkGate:
    """Background jobs run together (shared); maintenance runs alone
    (exclusive). A maintenance task waiting holds new jobs back, so it is
    never starved by jobs starting again and again."""

    def __init__(self):
        self._cond = threading.Condition()
        self._running: dict[str, int] = {}
        self._exclusive = False
        self._waiting = 0

    def running(self) -> list[str]:
        with self._cond:
            return [name for name, n in self._running.items() if n]

    def busy(self, name: str | None = None) -> bool:
        with self._cond:
            if name is None:
                return any(self._running.values()) or self._exclusive
            return bool(self._running.get(name))

    @contextmanager
    def shared(self, name: str):
        with self._cond:
            while self._exclusive or self._waiting:
                self._cond.wait()
            self._running[name] = self._running.get(name, 0) + 1
        try:
            yield
        finally:
            with self._cond:
                self._running[name] -= 1
                self._cond.notify_all()

    @contextmanager
    def exclusive(self, progress: Callable | None = None):
        with self._cond:
            self._waiting += 1
            try:
                busy = [n for n, k in self._running.items() if k]
                if (busy or self._exclusive) and progress:
                    names = ", ".join(LABELS.get(n, n) for n in busy) or "maintenance task"
                    progress(f"waiting for the running {names} to finish", None, None)
                while self._exclusive or any(self._running.values()):
                    self._cond.wait()
            finally:
                self._waiting -= 1
            self._exclusive = True
        try:
            yield
        finally:
            with self._cond:
                self._exclusive = False
                self._cond.notify_all()


# -- a job in its own process -----------------------------------------------------
class _PipeLogHandler(logging.Handler):
    def __init__(self, send):
        super().__init__(logging.INFO)
        self.send = send

    def emit(self, record):
        try:
            self.send(("log", record.levelno, record.name, self.format(record)))
        except Exception:  # the parent is gone: nothing to tell
            pass


def _resolve(target: str) -> Callable:
    module, _, name = target.partition(":")
    return getattr(importlib.import_module(module), name)


def _job_main(conn, target: str) -> None:
    """The child process: runs target(progress, cancelled, **kwargs) when asked."""
    lock = threading.Lock()

    def send(message) -> None:
        with lock:
            conn.send(message)

    handler = _PipeLogHandler(send)
    handler.setFormatter(logging.Formatter("%(message)s"))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(logging.INFO)
    commands: queue.Queue = queue.Queue()
    cancel = threading.Event()

    def reader() -> None:  # a cancel must arrive while a job runs
        while True:
            try:
                command = conn.recv()
            except (EOFError, OSError):
                commands.put(("close",))
                return
            if command[0] == "cancel":
                cancel.set()
            elif command[0] == "profile":  # switched on or off from the Log page
                if command[1]:
                    profiling.start(command[1])
                else:
                    profiling.stop()
            else:
                commands.put(command)
                if command[0] == "close":
                    return

    threading.Thread(target=reader, daemon=True).start()
    fn = _resolve(target)
    while True:
        command = commands.get()
        if command[0] == "close":
            break
        if command[0] != "run":
            continue
        cancel.clear()
        profile = command[2] if len(command) > 2 else None
        if profile:
            profiling.start(profile["folder"])
        elif len(command) > 2:
            profiling.stop()

        def progress(text, done=None, total=None):
            profiling.note(f"{text} ({done} of {total})" if total else str(text))
            send(("progress", str(text), done, total))

        perflog.take_lock_wait()
        try:
            with profiling.task(command[3] if len(command) > 3 else target):
                result = fn(progress, cancel.is_set, **command[1])
            send(("result", result, perflog.take_lock_wait()))
        except Cancelled:
            send(("cancelled", perflog.take_lock_wait()))
        except Exception as exc:  # reported to the window, the process goes on
            logging.getLogger(__name__).exception("%s failed", target)
            send(("error", f"{type(exc).__name__}: {exc}", perflog.take_lock_wait()))


_JOBS: "weakref.WeakSet[JobProcess]" = weakref.WeakSet()


def set_profiling(folder) -> None:
    """Profiling on (into folder) or off (None) in this process and in every
    job process (the Log page's button)."""
    if folder:
        profiling.start(folder)
    else:
        profiling.stop()
    for job in list(_JOBS):
        job.set_profiling(folder)


class JobProcess:
    """Runs a function in a child process kept between runs.

    target is "module:function"; the function is called as
    fn(progress, cancelled, **kwargs): progress(text, done=None, total=None)
    reports what it is doing, cancelled() tells whether it should stop
    (then it raises Cancelled). Its log records come to this process's log.
    With perf_dir (the data folder) every run is added to the performance
    history (perflog.py).
    """

    def __init__(self, name: str, target: str, perf_dir=None):
        self.name = name
        self.target = target
        self.perf_dir = perf_dir
        self._process: Any = None
        self._conn: Any = None
        self._lock = threading.Lock()
        self._send_lock = threading.Lock()
        _JOBS.add(self)

    def _start(self) -> None:
        ctx = mp.get_context("spawn")  # the same on Windows and elsewhere
        self._conn, child = ctx.Pipe()
        self._process = ctx.Process(target=_job_main, name=f"auction-forever-{self.name}",
                                    args=(child, self.target), daemon=True)
        self._process.start()
        child.close()

    def run(self, kwargs: dict | None = None, progress: Callable | None = None,
            cancel: threading.Event | None = None) -> Any:
        """Blocks until the job ends: its result, Cancelled, or RuntimeError."""
        started = time.monotonic()
        state: dict[str, Any] = {"outcome": "failed", "wait": 0.0, "detail": "",
                                 "result": None}
        try:
            result = self._run(kwargs, progress, cancel, state)
        except Cancelled:
            state["outcome"] = "stopped"
            raise
        except RuntimeError as exc:
            state["detail"] = str(exc)
            raise
        finally:
            if self.perf_dir is not None:
                result_ = state["result"]
                outcome = state["outcome"]
                if outcome == "ok" and (result_ is None or getattr(result_, "ran", True) is False
                                        or getattr(result_, "skipped", "")):
                    outcome = "nothing"
                perflog.record(self.perf_dir, self.name, time.monotonic() - started, outcome,
                               getattr(result_, "rows", 0) or 0, state["wait"],
                               state["detail"])
        return result

    def _run(self, kwargs, progress, cancel, state) -> Any:
        with self._lock:
            if self._process is None or not self._process.is_alive():
                self._start()
            process, conn = self._process, self._conn
        folder = profiling.active()
        with self._send_lock:
            conn.send(("run", kwargs or {}, {"folder": str(folder)} if folder else None,
                       perflog.LABELS.get(self.name, self.name.capitalize())))
        cancel_sent = False
        while True:
            if cancel is not None and cancel.is_set() and not cancel_sent:
                try:
                    with self._send_lock:
                        conn.send(("cancel",))
                except (OSError, ValueError):
                    pass
                cancel_sent = True
            try:
                ready = conn.poll(0.25)
                message = conn.recv() if ready else None
            except (EOFError, OSError) as exc:
                self._forget(process)
                raise RuntimeError(f"the {self.name} process stopped unexpectedly"
                                   " (see the log)") from exc
            if message is None:
                if not process.is_alive():
                    self._forget(process)
                    raise RuntimeError(f"the {self.name} process stopped unexpectedly"
                                       " (see the log)")
                continue
            kind = message[0]
            if kind == "progress":
                if progress is not None:
                    progress(message[1], message[2], message[3])
            elif kind == "log":
                level, name, text = message[1:]
                logging.getLogger(name).log(level, text)
            elif kind == "result":
                state.update(outcome="ok", result=message[1], wait=message[2])
                return message[1]
            elif kind == "cancelled":
                state["wait"] = message[1]
                raise Cancelled(f"{self.name} stopped")
            elif kind == "error":
                state["wait"] = message[2]
                raise RuntimeError(message[1])

    def set_profiling(self, folder) -> None:
        """Switch profiling on (folder) or off (None) in the running process,
        so the job running now is watched too (profiling.py)."""
        with self._lock:
            process, conn = self._process, self._conn
        if process is None or not process.is_alive():
            return  # the next run takes the setting with it
        try:
            with self._send_lock:
                conn.send(("profile", str(folder) if folder else None))
        except (OSError, ValueError):
            pass

    def _forget(self, process) -> None:
        with self._lock:
            if self._process is process:
                self._process = None

    def stop(self, timeout: float = 3) -> None:
        """End the process now (a running job is abandoned: jobs publish
        their results in one transaction, so nothing is half saved)."""
        with self._lock:
            process, conn = self._process, self._conn
            self._process = None
        if process is None:
            return
        try:
            conn.send(("close",))
        except (OSError, ValueError):
            pass
        process.join(timeout=timeout)
        if process.is_alive():
            process.terminate()
            process.join(timeout=timeout)
        try:
            conn.close()
        except OSError:
            pass


# -- a job run again and again ---------------------------------------------------
class Runner:
    """Runs one kind of job in its own thread: when asked (request()) and
    every interval() seconds when that gives a number. Requests made while it
    runs are merged into one more run. It holds the gate's shared side while
    running, so maintenance waits for it.

    work(cancel) does the job (cancel: a threading.Event set by stop() /
    cancel()); on_start() and on_done(result, error) are called in
    the runner's thread (error "" when it worked, result None when it did
    not)."""

    def __init__(self, name: str, gate: WorkGate, work: Callable,
                 on_done: Callable | None = None, interval: Callable | None = None,
                 min_gap: Callable | None = None, on_start: Callable | None = None):
        self.name = name
        self.gate = gate
        self.work = work
        self.on_done = on_done or (lambda _result, _error: None)
        self.on_start = on_start or (lambda: None)
        self.interval = interval or (lambda: None)
        self.min_gap = min_gap or (lambda: 0)
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._cancel = threading.Event()
        self._running = threading.Event()
        self._queued = threading.Event()  # woken, waiting for the pause or the gate
        self._last_start = 0.0
        self._thread = threading.Thread(target=self._loop, name=f"runner-{name}", daemon=True)

    def start(self) -> None:
        if not self._thread.is_alive() and not self._stop.is_set():
            self._thread.start()

    def request(self) -> None:
        self._wake.set()

    def cancel(self) -> None:
        """Stop the run going on now (if any); the runner goes on."""
        if self._running.is_set():
            self._cancel.set()

    def stop(self) -> None:
        self._stop.set()
        self._cancel.set()
        self._wake.set()

    def is_running(self) -> bool:
        return self._running.is_set()

    def pending(self) -> bool:
        """Asked to run (again) and not started yet: the data it makes is
        about to change (the data status light, freshness.py)."""
        return self._wake.is_set() or self._queued.is_set()

    def run_once(self) -> None:
        """One run now, in the calling thread (also used by tests)."""
        with self.gate.shared(self.name):
            self._cancel.clear()
            self._running.set()
            self._queued.clear()
            self._last_start = time.monotonic()
            try:
                self.on_start()
                result = self.work(self._cancel)
            except Cancelled as exc:
                self._running.clear()
                self.on_done(None, str(exc) or "stopped")
                return
            except Exception as exc:  # the runner goes on whatever happens
                log.exception("%s failed", perflog.LABELS.get(self.name, self.name.capitalize()))
                self._running.clear()
                self.on_done(None, str(exc) or type(exc).__name__)
                return
            self._running.clear()
        self.on_done(result, "")

    def _loop(self) -> None:
        while not self._stop.is_set():
            every = self.interval()
            self._wake.wait(timeout=every if every else None)
            if self._stop.is_set():
                break
            self._queued.set()
            self._wake.clear()
            gap = self.min_gap() - (time.monotonic() - self._last_start)
            if self._last_start and gap > 0 and self._stop.wait(gap):
                break
            self.run_once()


# -- writes of the window -------------------------------------------------------
class LateWrites:
    """Writes the window could not make at once (another process was writing):
    made in one background thread, in order, waiting as long as needed.

    pending() counts every write not finished yet, the one the thread is
    making included (report 45, independent review 2.4: a write taken off the
    queue is still pending, so a later change cannot overtake it). Once the
    queue is empty, done(ok) is called (in that thread): ok is False when a
    write of the batch was given up (the database stayed busy for 5 tries, or
    another error); what it was is kept in failures() until taken."""

    def __init__(self, done: Callable | None = None):
        self.done = done or (lambda _ok: None)
        self._queue: queue.Queue = queue.Queue()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._failed: list[str] = []
        self._batch_ok = True

    def put(self, db_path, sql, args=(), what: str = "") -> None:
        """One write: `sql` with `args`, or a list of (sql, args) made in one
        transaction. `what` names it if it fails ("a sell queue change")."""
        self._queue.put((db_path, sql, args, what))
        with self._lock:
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._loop, name="late-writes",
                                                daemon=True)
                self._thread.start()

    def pending(self) -> int:
        """Writes queued or being made (not finished)."""
        return self._queue.unfinished_tasks

    def failures(self, take: bool = True) -> list[str]:
        """What the writes given up were (oldest first); taken unless take=False."""
        with self._lock:
            out = list(self._failed)
            if take:
                self._failed.clear()
        return out

    def wait(self, timeout: float = 10) -> bool:
        """True once everything queued was written (or given up)."""
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if self._queue.unfinished_tasks == 0:
                return True
            time.sleep(0.02)
        return self._queue.unfinished_tasks == 0

    def _write(self, db_path, sql, args) -> bool:
        import sqlite3

        statements = sql if isinstance(sql, list) else [(sql, args)]
        for _attempt in range(5):
            try:
                from . import dbfiles  # addon.db: your lists
                conn = dbfiles.connect(db_path, timeout=BUSY_SECONDS)
                try:
                    with conn:
                        for one_sql, one_args in statements:
                            conn.execute(one_sql, one_args)
                finally:
                    conn.close()
                return True
            except sqlite3.OperationalError as exc:
                if not is_busy_error(exc):
                    raise
                log.info("A change of yours waits for the database (%s)", exc)
        log.warning("A change of yours could not be saved: the database stayed busy")
        return False

    def _loop(self) -> None:
        while True:
            try:
                db_path, sql, args, what = self._queue.get(timeout=5)
            except queue.Empty:
                return
            try:
                ok = self._write(db_path, sql, args)
            except Exception:
                log.exception("A change of yours could not be saved")
                ok = False
            with self._lock:
                if not ok:
                    self._failed.append(what or "a change")
                    self._batch_ok = False
                batch_ok = self._batch_ok
            # finished before done() runs: pending() inside done() is 0 when
            # nothing else waits
            self._queue.task_done()
            if self._queue.unfinished_tasks == 0:
                with self._lock:
                    self._batch_ok = True
                try:
                    self.done(batch_ok)
                except Exception:
                    log.exception("After a late write")


def is_busy_error(exc: BaseException) -> bool:
    text = str(exc).lower()
    return "locked" in text or "busy" in text
