"""Runs the downloader in a background thread every N minutes."""

from __future__ import annotations

import logging
import threading
from datetime import datetime
from typing import Callable

from .downloader import Downloader, RunResult

log = logging.getLogger(__name__)


class Scheduler:
    def __init__(self, make_downloader: Callable[[], Downloader], interval_minutes: int,
                 on_status: Callable[[str], None] | None = None):
        self.make_downloader = make_downloader
        self.interval_minutes = interval_minutes
        self.on_status = on_status or (lambda text: None)
        self._downloader: Downloader | None = None
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._thread = threading.Thread(target=self._loop, name="downloader", daemon=True)
        self.last_status = "Starting..."

    def start(self) -> None:
        if not self._thread.is_alive():
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()

    def run_now(self) -> None:
        self._wake.set()

    def reload(self, make_downloader: Callable[[], Downloader], interval_minutes: int) -> None:
        with self._lock:
            self.make_downloader = make_downloader
            self.interval_minutes = interval_minutes
            if self._downloader is not None:
                self._downloader.close()
            self._downloader = None
        self._wake.set()

    def _status(self, text: str) -> None:
        self.last_status = text
        log.info(text)
        self.on_status(text)

    def run_once(self) -> RunResult | None:
        with self._lock:
            if self._downloader is None:
                self._downloader = self.make_downloader()
            downloader = self._downloader
        self._status("Downloading...")
        try:
            result = downloader.run_once()
        except Exception as exc:  # keep the app alive whatever happens
            log.exception("Download failed")
            self._status(f"Last run failed at {datetime.now():%H:%M}: {exc}")
            return None
        for err in result.errors:
            log.warning(err)
        self._status(f"Last run {datetime.now():%H:%M}: {result.summary()}")
        return result

    def _loop(self) -> None:
        while not self._stop.is_set():
            self.run_once()
            self._wake.wait(timeout=self.interval_minutes * 60)
            self._wake.clear()
