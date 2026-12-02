"""Automatic backups of the database, with an integrity check.

A backup is a compact copy of history.db made with VACUUM INTO: it reads the
database in one read transaction, so it is a consistent copy even while the
download, the statistics or the addon import write (WAL mode), and it never
blocks them. The copy is written under a temporary name and renamed when
complete; then it is checked (PRAGMA quick_check) and the oldest backups
beyond BACKUP_KEEP are deleted.

The backup job runs in its own process (background.JobProcess) when the last
backup is older than BACKUP_EVERY_HOURS, or when asked (Settings > Files >
Back up now). What happened is kept in backups/status.json (no write to the
database). To restore: quit the app, replace history.db with a backup
(renamed to history.db) and delete history.db-wal and history.db-shm.
"""

from __future__ import annotations

import json
import logging
import shutil
import sqlite3
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from .background import Cancelled

log = logging.getLogger(__name__)

# -- settings (tuning.py, group "work") ----------------------------------------
BACKUP_EVERY_HOURS = 24     # 0 = no automatic backups
BACKUP_KEEP = 3             # backups kept (the oldest are deleted)
BACKUP_CHECK = True         # check every new backup (quick_check)

PREFIX = "history-"
STATUS_FILE = "status.json"


@dataclass
class BackupResult:
    path: str = ""
    bytes: int = 0
    seconds: float = 0.0
    check: str = ""         # "ok", the first problem found, or "" (not checked)
    deleted: int = 0        # old backups deleted
    skipped: str = ""       # why no backup was made
    at: int = 0

    def text(self) -> str:
        if self.skipped:
            return f"Backup skipped: {self.skipped}"
        text = (f"Backup made in {self.seconds:.0f} s ({self.bytes / 1e9:,.2f} GB):"
                f" {Path(self.path).name}")
        if self.check == "ok":
            text += ", checked: no problem found"
        elif self.check:
            text += f", CHECK FOUND A PROBLEM: {self.check}"
        return text + "."


def backup_folder(data_dir: Path, configured: str = "") -> Path:
    return Path(configured) if configured else Path(data_dir) / "backups"


def backups(folder: Path) -> list[Path]:
    """The finished backups, newest first."""
    if not folder.exists():
        return []
    return sorted(folder.glob(f"{PREFIX}*.db"), key=lambda p: p.name, reverse=True)


def load_status(folder: Path) -> dict:
    try:
        return json.loads((folder / STATUS_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_status(folder: Path, result: BackupResult) -> None:
    status = load_status(folder)
    status["last"] = asdict(result)
    if not result.skipped:
        status["last_backup_at"] = result.at
    if result.check:
        status["last_check"] = {"at": result.at, "result": result.check}
    try:
        (folder / STATUS_FILE).write_text(json.dumps(status, indent=1), encoding="utf-8")
    except OSError as exc:
        log.warning("Could not save the backup status: %s", exc)


def due(folder: Path, now: float | None = None) -> bool:
    """True when an automatic backup should be made now."""
    if BACKUP_EVERY_HOURS <= 0:
        return False
    last = load_status(folder).get("last_backup_at") or 0
    return (now or time.time()) - last >= BACKUP_EVERY_HOURS * 3600


def status_text(folder: Path, now: float | None = None) -> str:
    status = load_status(folder)
    found = backups(folder)
    if not found:
        text = "No backup yet."
    else:
        age = ((now or time.time()) - found[0].stat().st_mtime) / 3600
        text = (f"{len(found)} backup(s) in {folder}; the newest is {age:,.0f} h old"
                f" ({found[0].stat().st_size / 1e9:,.2f} GB).")
    check = status.get("last_check")
    if check:
        text += (" Last check: " + ("no problem found." if check["result"] == "ok"
                                    else f"PROBLEM: {check['result']}"))
    last = status.get("last") or {}
    if last.get("skipped"):
        text += f" Last try skipped: {last['skipped']}"
    return text


def make_backup(db_path: Path, folder: Path, progress=None, cancelled=None,
                keep: int | None = None, check: bool | None = None,
                now: float | None = None) -> BackupResult:
    """Copy the database to folder/history-YYYYmmdd-HHMMSS.db (see the module)."""
    progress = progress or (lambda *_a: None)
    cancelled = cancelled or (lambda: False)
    keep = BACKUP_KEEP if keep is None else keep
    check = BACKUP_CHECK if check is None else check
    now = now or time.time()
    result = BackupResult(at=int(now))
    db_path = Path(db_path)
    if not db_path.exists():
        result.skipped = "there is no database yet."
        return result
    folder.mkdir(parents=True, exist_ok=True)
    size = db_path.stat().st_size
    free = shutil.disk_usage(folder).free
    if free < size * 1.1 + 100e6:
        result.skipped = (f"not enough free space in {folder} ({free / 1e9:,.1f} GB free,"
                          f" about {size / 1e9:,.1f} GB needed). Choose another backup folder"
                          " in Settings > Files.")
        log.warning("Backup skipped: %s", result.skipped)
        _save_status(folder, result)
        return result
    stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(now))
    final = folder / f"{PREFIX}{stamp}.db"
    tmp = final.with_name(final.name + ".tmp")
    tmp.unlink(missing_ok=True)
    started = time.monotonic()
    conn = sqlite3.connect(db_path, timeout=60, check_same_thread=False)
    error: list[BaseException] = []

    def copy() -> None:
        try:
            conn.execute("VACUUM INTO ?", (str(tmp),))
        except BaseException as exc:  # reported by the caller
            error.append(exc)

    worker = threading.Thread(target=copy, name="backup", daemon=True)
    worker.start()
    try:
        while worker.is_alive():
            worker.join(1.0)
            written = tmp.stat().st_size if tmp.exists() else 0
            progress(f"copying the database ({written / 1e9:,.2f} of about"
                     f" {size / 1e9:,.2f} GB)", min(written, size) // 1_000_000,
                     max(1, size // 1_000_000))
            if cancelled():
                conn.interrupt()  # VACUUM INTO stops at once
                worker.join()
                tmp.unlink(missing_ok=True)
                raise Cancelled("backup stopped")
    finally:
        conn.close()
    if error:
        tmp.unlink(missing_ok=True)
        raise error[0]
    tmp.replace(final)
    result.path = str(final)
    result.bytes = final.stat().st_size
    if check:
        progress("checking the backup")
        copy_conn = sqlite3.connect(f"file:{final.as_posix()}?mode=ro", uri=True)
        try:
            rows = [r[0] for r in copy_conn.execute("PRAGMA quick_check(5)")]
        finally:
            copy_conn.close()
        result.check = "ok" if rows == ["ok"] else "; ".join(rows)
        if result.check != "ok":
            log.error("The backup check found a problem: %s", result.check)
    for old in backups(folder)[max(1, keep):]:
        try:
            old.unlink()
            result.deleted += 1
        except OSError as exc:
            log.warning("Could not delete the old backup %s: %s", old, exc)
    result.seconds = time.monotonic() - started
    _save_status(folder, result)
    log.info(result.text())
    return result


def run(progress, cancelled, db_path: str, folder: str, force: bool = False,
        analysis: dict | None = None) -> BackupResult | None:
    """The backup job (background.JobProcess): a backup when due or forced."""
    from . import tuning

    tuning.apply(analysis)
    folder_path = Path(folder)
    if not force and not due(folder_path):
        return None
    return make_backup(Path(db_path), folder_path, progress, cancelled)
