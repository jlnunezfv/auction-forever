"""Live state of the current (or last) download, for the Download status window.

Written by the download threads, read by the window; all access is locked.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field, replace

# House stages, in order.
WAITING = "waiting"
DOWNLOADING = "downloading auctions"
COMMODITIES = "downloading commodities"
DOWNLOADED = "downloaded, waiting to save"
SAVING = "saving"
SAVED = "saved"
UNCHANGED = "no new data"
EMPTY = "empty house"
FAILED = "failed"
CANCELLED = "cancelled"
FINAL = {SAVED, UNCHANGED, EMPTY, FAILED, CANCELLED}


@dataclass
class HouseProgress:
    house_id: int
    name: str
    faction: str
    stage: str = WAITING
    started: float | None = None      # download start
    downloaded: float | None = None   # download end
    finished: float | None = None     # saved / skipped / failed
    bytes: int = 0
    auctions: int | None = None
    error: str = ""

    def elapsed(self, now: float) -> float | None:
        if self.started is None:
            return None
        return (self.finished or now) - self.started

    def download_seconds(self) -> float | None:
        if self.started is None or self.downloaded is None:
            return None
        return self.downloaded - self.started


@dataclass
class RunProgress:
    started: float | None = None
    finished: float | None = None
    phase: str = "idle"
    parallel: int = 1
    houses: list[HouseProgress] = field(default_factory=list)
    requests_at_start: int = 0
    message: str = ""


class DownloadProgress:
    def __init__(self, request_counter=None):
        self._lock = threading.Lock()
        self._run = RunProgress()
        self.request_counter = request_counter  # callable -> total requests so far

    # -- writers ------------------------------------------------------------
    def start_run(self, parallel: int) -> None:
        with self._lock:
            self._run = RunProgress(started=time.time(), phase="finding auction houses",
                                    parallel=parallel,
                                    requests_at_start=self._requests())

    def set_parallel(self, parallel: int) -> None:
        with self._lock:
            self._run.parallel = parallel

    def set_phase(self, phase: str) -> None:
        with self._lock:
            self._run.phase = phase

    def set_houses(self, houses) -> None:
        with self._lock:
            self._run.houses = [HouseProgress(h.id, h.name, h.faction) for h in houses]
            self._run.phase = "downloading auction houses"

    def _house(self, house_id: int) -> HouseProgress | None:
        return next((h for h in self._run.houses if h.house_id == house_id), None)

    def update(self, house_id: int, stage: str | None = None, error: str | None = None,
               add_bytes: int = 0, auctions: int | None = None) -> None:
        now = time.time()
        with self._lock:
            h = self._house(house_id)
            if h is None:
                return
            if stage:
                if stage == DOWNLOADING and h.started is None:
                    h.started = now
                if stage == DOWNLOADED:
                    h.downloaded = now
                if stage in FINAL:
                    h.finished = now
                    if h.downloaded is None and h.started is not None:
                        h.downloaded = now
                h.stage = stage
            h.bytes += add_bytes
            if auctions is not None:
                h.auctions = auctions
            if error is not None:
                h.error = error

    def finish_run(self, message: str) -> None:
        now = time.time()
        with self._lock:
            self._run.finished = now
            self._run.phase = "finished"
            self._run.message = message
            for h in self._run.houses:
                if h.stage not in FINAL:
                    h.stage = CANCELLED
                    h.finished = now

    # -- readers ------------------------------------------------------------
    def _requests(self) -> int:
        try:
            return int(self.request_counter()) if self.request_counter else 0
        except Exception:
            return 0

    def snapshot(self) -> tuple[RunProgress, int]:
        """A copy of the current state and the API requests made in this run."""
        with self._lock:
            run = replace(self._run, houses=[replace(h) for h in self._run.houses])
        return run, max(0, self._requests() - run.requests_at_start)

    def download_seconds(self, house_id: int) -> float | None:
        with self._lock:
            h = self._house(house_id)
            return h.download_seconds() if h else None
