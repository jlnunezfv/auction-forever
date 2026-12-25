"""Runs the downloader in a background thread every N minutes.

The download runs side by side with the statistics and the addon import
(background.py): it holds the WorkGate's shared side while it runs, and the
maintenance tasks below take the gate exclusively (they wait for every
background job, not only the download).
"""

from __future__ import annotations

import logging
import threading
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Callable

from .background import WorkGate
from .downloader import Downloader, RunResult

log = logging.getLogger(__name__)


class Scheduler:
    def __init__(self, make_downloader: Callable[[], Downloader], interval_minutes: int,
                 on_status: Callable[[str], None] | None = None,
                 gate: WorkGate | None = None):
        self.make_downloader = make_downloader
        self.interval_minutes = interval_minutes
        self.on_status = on_status or (lambda text: None)
        self._downloader: Downloader | None = None
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._run_lock = threading.Lock()  # one download at a time
        self.gate = gate or WorkGate()      # shared with the other background jobs
        self._stale = False  # settings changed: make a new downloader before the next run
        self._thread = threading.Thread(target=self._loop, name="downloader", daemon=True)
        self.last_status = "Starting..."
        self.last_result: RunResult | None = None  # of the last download (None = failed)

    def start(self) -> None:
        from . import preview
        if preview.active():   # N-05: no downloads in preview (nothing is started)
            log.info("Downloads: %s", preview.DISABLED)
            return
        if not self._thread.is_alive():
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        with self._lock:
            downloader = self._downloader
        stop = getattr(downloader, "stop", None)  # ProcessDownloader: end its process
        if stop is not None:
            stop()

    def run_now(self) -> None:
        from . import preview
        if preview.active():
            log.info("Download now: %s", preview.DISABLED)
            return
        self._wake.set()

    def reload(self, make_downloader: Callable[[], Downloader], interval_minutes: int) -> None:
        with self._lock:
            self.make_downloader = make_downloader
            self.interval_minutes = interval_minutes
            self._stale = True
        self._wake.set()

    @contextmanager
    def locked(self, progress=None):
        """Run alone: wait for the download, the statistics and the addon
        import to finish (saying so) and hold new ones back meanwhile."""
        with self.gate.exclusive(progress):
            yield

    def clear_history(self, db_path, progress=None) -> None:
        """Wait for a running download to finish, then empty the history database.

        progress(text, done, total) reports each step. Blocks; call it from a
        worker thread, not the UI thread.
        """
        from .history import clear_history_file

        with self.locked(progress):
            with self._lock:
                if self._downloader is not None:
                    self._downloader.close()
                self._downloader = None  # forget what was downloaded before
            clear_history_file(db_path, progress)

    def find_duplicates(self, db_path, progress=None) -> list[int]:
        """Blocks while a download runs; call it from a worker thread."""
        from .history import HistoryDB

        with self.locked(progress):
            db = HistoryDB(db_path)
            try:
                return db.find_duplicate_scans()
            finally:
                db.close()

    def delete_scans(self, db_path, scan_ids: list[int]) -> None:
        from .history import HistoryDB

        with self.locked():
            db = HistoryDB(db_path)
            try:
                # Re-check under the lock: only delete scans still duplicates.
                still = set(db.find_duplicate_scans())
                db.delete_scans([i for i in scan_ids if i in still])
            finally:
                db.close()

    def preview_delete_downloads(self, db_path, scan_ids: list[int], data_dir,
                                 archive_root=None):
        """What Delete selected... would do (archive.preview_delete_downloads): the
        downloads still in the database and the state of each raw file. Reads only."""
        from . import archive
        from .history import HistoryDB

        root = archive_root or archive.archive_folder(Path(data_dir))
        db = HistoryDB(db_path)
        try:
            return archive.preview_delete_downloads(db.conn, data_dir, root, scan_ids)
        finally:
            db.close()

    def delete_downloads(self, db_path, scan_ids: list[int], data_dir=None,
                         progress=None, archive_root=None, preview=None):
        """Delete stored downloads (scans) safely (archive.delete_downloads): each
        raw file is archived and checked (or found in the archive, or confirmed
        missing) BEFORE the rows of its download are removed; a download whose file
        cannot be secured keeps its rows and its file. `preview`: the one the user
        confirmed (never deletes more than it said). Without `data_dir` (no data
        folder: tests, tools) only the rows are removed.

        Returns (downloads deleted, archive.DeleteResult or None without data_dir).
        progress(text, done, total) reports each step. Blocks while a download
        runs; call it from a worker thread.
        """
        from . import archive
        from .history import HistoryDB

        with self.locked(progress):
            db = HistoryDB(db_path)
            try:
                if data_dir is None:
                    ids = [r[0] for i in range(0, len(scan_ids), 500)
                           for r in db.conn.execute(
                               "SELECT id FROM snapshots WHERE id IN"
                               f" ({','.join('?' * len(scan_ids[i:i + 500]))})",
                               list(scan_ids[i:i + 500]))]
                    if ids:
                        db.delete_scans(ids, progress)
                    return len(ids), None
                root = Path(archive_root) if archive_root else \
                    archive.archive_folder(Path(data_dir))
                fresh = archive.expect_states(
                    archive.preview_delete_downloads(db.conn, data_dir, root, scan_ids),
                    preview)
                hours: set[int] = set()

                def delete_rows(ids):
                    # rows by chunk (each right after its raw files were secured); the
                    # totals of all their hours are combined once, at the end
                    hours.update(db.delete_scans(ids, progress, recompute=False))

                try:
                    result = archive.delete_downloads(data_dir, root, fresh, delete_rows,
                                                      progress, chunk=archive.DELETE_CHUNK)
                finally:
                    if hours:
                        db.recompute_after_delete(hours, progress)
                        if progress:
                            progress("delete done", len(fresh.scans), len(fresh.scans))
                return len(result.deleted), result
            finally:
                db.close()

    def progress_snapshot(self):
        """(RunProgress, requests in this run) of the current or last download,
        or None before the first download started."""
        with self._lock:
            downloader = self._downloader
        return downloader.progress.snapshot() if downloader is not None else None

    def is_running(self) -> bool:
        return self._run_lock.locked()

    def busy(self) -> bool:
        """A download or maintenance task is running."""
        return self._run_lock.locked() or self.gate.busy()

    def unify_factions(self, db_path, duplicate_ids: list[int],
                       status=None) -> tuple[int, int, int, int]:
        """Remove the given duplicate scans (if still duplicates), combine all
        stored downloads by faction, check every stored auction again for
        cancellations (reposted / cancelled results and their reasoning) and
        recompute the selling statistics.

        Returns (scans deleted, faction-hours written, auctions updated,
        statistics rows). status(text, done, total) reports progress. Blocks while a
        download runs; call it from a worker thread.
        """
        from . import kpis
        from .history import STATS_PENDING_KEY, HistoryDB, write_tx

        status = status or (lambda _text, _done=None, _total=None: None)
        with self.locked(status):
            db = HistoryDB(db_path)
            try:
                status("looking for duplicate scans", None, None)
                still = set(db.find_duplicate_scans())
                ids = [i for i in duplicate_ids if i in still]
                if ids:
                    db.delete_scans(ids, lambda text, done, total: status(
                        f"duplicate scans: {text}", done, total))
                status("combining the stored downloads by auction house", None, None)
                written = db.unify_factions()
                db.refresh_latest_totals()
                updated = kpis.reclassify_auctions(
                    db.conn, everything=True, progress=lambda done, total: status(
                        "checking results (reposted / cancelled) house by house",
                        done, total))
                kpis.reset_rollups(db.conn, scans_too=True)  # add everything up again
                rows = db.compute_kpis(progress=lambda done, total, text=None: status(
                    "selling statistics" + (f": {text}" if text else ""), done, total))
                with write_tx(db.conn):  # everything is computed: nothing waits
                    db.conn.execute("DELETE FROM meta WHERE key=?", (STATS_PENDING_KEY,))
                return len(ids), written, updated, rows
            finally:
                db.close()

    def count_scans(self, db_path, progress=None) -> int:
        from .history import HistoryDB

        with self.locked(progress):
            db = HistoryDB(db_path)
            try:
                return db.conn.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0]
            finally:
                db.close()

    def _status(self, text: str) -> None:
        self.last_status = text
        log.info(text)
        self.on_status(text)

    def run_once(self) -> RunResult | None:
        from . import preview
        if preview.active():
            log.info("Download: %s", preview.DISABLED)
            return None
        with self._run_lock, self.gate.shared("download"):
            return self._run_once_locked()

    def _run_once_locked(self) -> RunResult | None:
        try:
            with self._lock:
                if self._stale and self._downloader is not None:
                    self._downloader.close()
                    self._downloader = None
                self._stale = False
                if self._downloader is None:
                    self._downloader = self.make_downloader()
                downloader = self._downloader
            self._status("Downloading...")
            result = downloader.run_once()
        except Exception as exc:  # keep the app alive whatever happens
            log.exception("Download failed")
            self.last_result = None
            self._status(f"Last run failed at {datetime.now():%H:%M}: {exc}")
            return None
        self.last_result = result
        for err in result.errors:
            log.warning(err)
        self._status(f"Last run {datetime.now():%H:%M}: {result.summary()}")
        return result

    def _loop(self) -> None:
        while not self._stop.is_set():
            self.run_once()
            self._wake.wait(timeout=self.interval_minutes * 60)
            self._wake.clear()
