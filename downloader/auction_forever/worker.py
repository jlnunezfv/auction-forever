"""Runs the downloads in a separate process.

Reading and saving a download (hundreds of thousands of auctions) is heavy
Python work; in the window's own process it would make the window stutter
for minutes (Python runs one thread at a time). ProcessDownloader has the
interface the Scheduler uses (run_once, progress.snapshot, close) and does
the work in a child process that keeps one Downloader between runs.

The child sends back progress snapshots (twice a second), its log records
(written to the app's log by this process), "saved" as soon as a download
is saved (the statistics start then, in their own process, while this one
writes the files and looks up item names) and the result of each run.
"""

from __future__ import annotations

import logging
import multiprocessing as mp
import threading
import time
from pathlib import Path
from typing import Any

from . import perflog, profiling

log = logging.getLogger(__name__)

PROGRESS_SECONDS = 0.5


class _ProgressProxy:
    """What Scheduler.progress_snapshot reads: the last snapshot received."""

    def __init__(self):
        self.last = None

    def snapshot(self):
        return self.last


class _PipeLogHandler(logging.Handler):
    def __init__(self, send):
        super().__init__(logging.INFO)
        self.send = send

    def emit(self, record):
        try:
            self.send(("log", record.levelno, record.name, self.format(record)))
        except Exception:  # the parent is gone: nothing to tell
            pass


def _worker_main(conn, cfg, base_dir, client_factory=None) -> None:
    """The child process: one Downloader, runs it when asked."""
    from .downloader import Downloader

    lock = threading.Lock()

    def send(message) -> None:
        with lock:
            conn.send(message)

    handler = _PipeLogHandler(send)
    handler.setFormatter(logging.Formatter("%(message)s"))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(logging.INFO)
    downloader = None
    while True:
        try:
            command = conn.recv()
        except (EOFError, OSError):
            break
        if command[0] == "close":
            break
        if command[0] != "run":
            continue
        try:
            if downloader is None:
                client = client_factory() if client_factory else None
                downloader = Downloader(cfg, client=client, base_dir=base_dir,
                                        on_saved=lambda: send(("saved",)))
            done = threading.Event()

            def report(d=downloader, done=done):
                while not done.wait(PROGRESS_SECONDS):
                    send(("progress", d.progress.snapshot()))

            reporter = threading.Thread(target=report, daemon=True)
            reporter.start()
            perflog.take_lock_wait()
            folder = command[1] if len(command) > 1 else None
            try:
                with profiling.task("Download", folder):
                    result = downloader.run_once()
            finally:
                done.set()
                reporter.join()
            send(("progress", downloader.progress.snapshot()))
            send(("result", result, perflog.take_lock_wait()))
        except Exception as exc:  # reported to the window, the process goes on
            logging.getLogger(__name__).exception("Download failed")
            send(("error", f"{type(exc).__name__}: {exc}", perflog.take_lock_wait()))
    if downloader is not None:
        downloader.close()


class ProcessDownloader:
    """A Downloader that runs in its own process (see the module text)."""

    def __init__(self, cfg, base_dir: Path | None = None, client_factory=None,
                 on_saved=None):
        self.cfg = cfg
        self.on_saved = on_saved  # called (in the scheduler's thread) once a download is saved
        self.base_dir = base_dir
        self.client_factory = client_factory
        self.progress = _ProgressProxy()
        self._process: Any = None
        self._conn: Any = None

    def _start(self) -> None:
        ctx = mp.get_context("spawn")  # the same on Windows and elsewhere
        self._conn, child = ctx.Pipe()
        self._process = ctx.Process(target=_worker_main, name="auction-forever-download",
                                    args=(child, self.cfg, self.base_dir,
                                          self.client_factory), daemon=True)
        self._process.start()
        child.close()

    def run_once(self):
        """One download in the child process; the run is added to the
        performance history (perflog.py)."""
        started = time.monotonic()
        state = {"outcome": "failed", "wait": 0.0, "result": None, "detail": ""}
        try:
            return self._run_once(state)
        except RuntimeError as exc:
            state["detail"] = str(exc)
            raise
        finally:
            result = state["result"]
            outcome = state["outcome"]
            if result is not None and outcome == "ok":
                if getattr(result, "aborted", False):
                    outcome = "failed"
                    state["detail"] = (result.errors or [""])[-1]
                elif not getattr(result, "houses_saved", 0):
                    outcome = "nothing"
            try:
                perflog.record(self.cfg.data_path(self.base_dir), "download",
                               time.monotonic() - started, outcome,
                               getattr(result, "auctions", 0) or 0, state["wait"],
                               state["detail"])
            except Exception:  # the history is optional
                log.exception("Could not record the download run")

    def _run_once(self, state):
        if self._process is None or not self._process.is_alive():
            self._start()
        folder = profiling.active()
        self._conn.send(("run", str(folder) if folder else None))
        while True:
            if not self._conn.poll(1.0):
                if not self._process.is_alive():
                    self._process = None
                    raise RuntimeError("the download process stopped unexpectedly"
                                       " (see the log)")
                continue
            try:
                message = self._conn.recv()
            except (EOFError, OSError) as exc:
                self._process = None
                raise RuntimeError("the download process stopped unexpectedly") from exc
            kind = message[0]
            if kind == "progress":
                self.progress.last = message[1]
            elif kind == "log":
                _level, name, text = message[1:]
                logging.getLogger(name).log(_level, text)
            elif kind == "saved":
                if self.on_saved is not None:
                    try:
                        self.on_saved()
                    except Exception:  # telling is optional
                        log.exception("on_saved failed")
            elif kind == "result":
                state.update(outcome="ok", result=message[1], wait=message[2])
                return message[1]
            elif kind == "error":
                state["wait"] = message[2]
                raise RuntimeError(message[1])

    def close(self) -> None:
        process, conn = self._process, self._conn
        self._process = None
        if process is None:
            return
        try:
            conn.send(("close",))
        except (OSError, ValueError):
            pass
        process.join(timeout=10)
        if process.is_alive():
            process.terminate()
            process.join(timeout=5)
        conn.close()

    def stop(self, timeout: float = 3) -> None:
        """Quit now: a running download is abandoned (nothing half saved:
        a download is saved all at once at its end)."""
        process = self._process
        self._process = None
        if process is not None and process.is_alive():
            process.terminate()
            process.join(timeout=timeout)
