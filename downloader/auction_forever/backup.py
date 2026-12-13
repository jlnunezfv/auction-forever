"""Automatic backups of the database, with an integrity check.

A backup is a compact copy of history.db made with VACUUM INTO: it reads the
database in one read transaction, so it is a consistent copy even while the
download, the statistics or the addon import write (WAL mode), and it never
blocks them. stats.db (the computed data, dbfiles.py) and addon.db (the
in-game and your own data) are copied the same way right after, as
stats-<same time>.db and addon-<same time>.db. Each copy is written under a
temporary name and renamed when complete; then they are checked (PRAGMA
integrity_check) and old backups are rotated out (every file of a backup).

Rotation never trades a good backup for a bad one (Phase 0 audit A2-32):
the result of every check is kept in status.json ("checks", by time stamp),
the newest BACKUP_KEEP backups whose check found no problem are always
kept, a backup is deleted only when it is older than all of those, and a
backup whose check found a problem is kept only while it is the newest one
(so it can be looked at) and is never counted as one of the good copies. A
backup made with the check off counts as good, as before. restore_check()
copies one backup to a scratch folder and opens it the way the app does:
the documented restore test (docs/audit/10, PR 2).

The backup job runs in its own process (background.JobProcess) when the last
backup is older than BACKUP_EVERY_HOURS, or when asked (Settings > Files >
Back up now). What happened is kept in backups/status.json (no write to the
database). To restore: quit the app, replace history.db with a backup
(renamed to history.db), stats.db with the stats-... file of the same time
(renamed to stats.db) and addon.db with the addon-... file (renamed to
addon.db), and delete the -wal and -shm files of all of them. The
computed data can always be rebuilt: without a stats-... file, delete
stats.db and the app computes the statistics again. The settings of the
same time are in settings-<time>.json (config.json and prefs.json without
the API secret): Settings > Files > Import settings puts them back.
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

from . import dbfiles
from .background import Cancelled

log = logging.getLogger(__name__)

# -- settings (tuning.py, group "work") ----------------------------------------
BACKUP_EVERY_HOURS = 24     # 0 = no automatic backups
BACKUP_KEEP = 3             # backups kept (the oldest are deleted)
BACKUP_CHECK = True         # check every new backup (integrity_check)

PREFIX = "history-"
STATS_PREFIX = "stats-"
ADDON_PREFIX = "addon-"
PART_PREFIX = {"stats": STATS_PREFIX, "addon": ADDON_PREFIX}
SETTINGS_PREFIX = "settings-"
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


def _stamp(path: Path) -> str:
    return path.name[len(PREFIX):-len(".db")]


def _save_status(folder: Path, result: BackupResult) -> None:
    status = load_status(folder)
    status["last"] = asdict(result)
    if result.path and result.check:
        checks = status.setdefault("checks", {})
        checks[_stamp(Path(result.path))] = result.check
        present = {_stamp(p) for p in backups(folder)}
        for stamp in [s for s in checks if s not in present]:
            del checks[stamp]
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
                now: float | None = None, settings_base=None) -> BackupResult:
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
    sizes = {"main": db_path.stat().st_size}
    for part in _split(db_path):  # a file that exists but is not marked: a half copy
        if dbfiles.part_path(db_path, part).exists():
            sizes[part] = dbfiles.part_path(db_path, part).stat().st_size
    size = sum(sizes.values())
    free = shutil.disk_usage(folder).free
    if free < size * 1.1 + 100e6:
        result.skipped = (f"not enough free space in {folder} ({free / 1e9:,.1f} GB free,"
                          f" about {size / 1e9:,.1f} GB needed). Choose another backup folder"
                          " in Settings > Files.")
        log.warning("Backup skipped: %s", result.skipped)
        _save_status(folder, result)
        return result
    stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(now))
    finals = {"main": folder / f"{PREFIX}{stamp}.db"}
    finals.update({part: folder / f"{prefix}{stamp}.db" for part, prefix in PART_PREFIX.items()})
    started = time.monotonic()
    conn = sqlite3.connect(db_path, timeout=60, check_same_thread=False)
    try:
        for part in sizes:
            if part != "main":
                dbfiles.attach(conn, db_path, part=part)
        done = 0
        # history.db first: computed data a bit newer than the raw data is
        # computed again at the next statistics run, never missed.
        for schema in sizes:
            _copy(conn, schema, finals[schema], done, size, progress, cancelled)
            done += sizes[schema]
    finally:
        conn.close()
    if settings_base is not None:  # config.json + prefs.json (settings.py), no API secret
        from .settings import save_bundle
        try:
            save_bundle(settings_base, folder / f"{SETTINGS_PREFIX}{stamp}.json")
        except OSError as exc:
            log.warning("Could not keep the settings with the backup: %s", exc)
    final = finals["main"]
    result.path = str(final)
    result.bytes = sum(finals[s].stat().st_size for s in sizes)
    if check:
        problems = []
        for schema in sizes:
            progress(f"checking the backup ({finals[schema].name})")
            copy_conn = sqlite3.connect(f"file:{finals[schema].as_posix()}?mode=ro", uri=True)
            try:
                rows = [r[0] for r in copy_conn.execute("PRAGMA integrity_check(5)")]
            finally:
                copy_conn.close()
            if rows != ["ok"]:
                problems.append(f"{finals[schema].name}: " + "; ".join(rows))
        result.check = "; ".join(problems) or "ok"
        if result.check != "ok":
            log.error("The backup check found a problem: %s", result.check)
    checks = dict(load_status(folder).get("checks") or {})
    if result.check:
        checks[_stamp(final)] = result.check
    for old in to_delete(backups(folder), checks, keep):
        try:
            old.unlink()
            result.deleted += 1
        except OSError as exc:
            log.warning("Could not delete the old backup %s: %s", old, exc)
        stamp_of = _stamp(old)
        for pair in (*(folder / f"{prefix}{stamp_of}.db" for prefix in PART_PREFIX.values()),
                     folder / f"{SETTINGS_PREFIX}{stamp_of}.json"):
            try:
                pair.unlink(missing_ok=True)
            except OSError as exc:
                log.warning("Could not delete the old backup %s: %s", pair, exc)
    result.seconds = time.monotonic() - started
    _save_status(folder, result)
    log.info(result.text())
    return result


def to_delete(found: list[Path], checks: dict, keep: int) -> list[Path]:
    """The backups to delete (`found` newest first): never one of the
    newest `keep` good backups (check "ok", or not checked), never one newer
    than the oldest of those, and a bad backup only when it is not the
    newest. With no good backup at all nothing good is deleted, and only
    bad backups other than the newest go."""
    keep = max(1, keep)

    def good(p: Path) -> bool:
        return checks.get(_stamp(p), "ok") in ("ok", "")

    goods = [p for p in found if good(p)][:keep]
    oldest_kept = goods[-1].name if len(goods) >= keep else ""
    out = []
    for i, p in enumerate(found):
        if p in goods:
            continue
        if not good(p):
            if i > 0:  # a bad backup is kept only while it is the newest
                out.append(p)
        elif oldest_kept and p.name < oldest_kept:
            out.append(p)
    return out


def restore_check(folder: Path, stamp: str, work: Path) -> str:
    """Copies the backup of `stamp` (history-, stats- and addon- files that
    exist) to `work` as history.db, stats.db and addon.db, opens it with the
    app's own HistoryDB (attaching the parts, applying any migration) and
    counts a few tables. Returns "ok: ..." or the problem. The backup itself
    is only read."""
    from .history import HistoryDB

    folder, work = Path(folder), Path(work)
    main = folder / f"{PREFIX}{stamp}.db"
    if not main.exists():
        return f"no backup {main.name} in {folder}"
    work.mkdir(parents=True, exist_ok=True)
    target = work / "history.db"
    shutil.copy2(main, target)
    for part, prefix in PART_PREFIX.items():
        src = folder / f"{prefix}{stamp}.db"
        if src.exists():
            shutil.copy2(src, dbfiles.part_path(target, part))
    try:
        db = HistoryDB(target)
        try:
            counts = {t: db.conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                      for t in ("snapshots", "auctions", "my_posts")}
            rows = [r[0] for r in db.conn.execute("PRAGMA integrity_check(5)")]
        finally:
            db.close()
    except (sqlite3.Error, OSError, RuntimeError) as exc:
        return f"the restored copy could not be opened: {exc}"
    if rows != ["ok"]:
        return "the restored copy has a problem: " + "; ".join(rows)
    return "ok: " + ", ".join(f"{t} {n:,}" for t, n in counts.items())


def _split(db_path: Path) -> tuple:
    conn = sqlite3.connect(dbfiles.uri(db_path, "ro"), uri=True, timeout=60)
    try:
        return dbfiles.split_parts(conn)
    finally:
        conn.close()


def _copy(conn: sqlite3.Connection, schema: str, final: Path, done: int, total: int,
          progress, cancelled) -> None:
    """VACUUM INTO a temporary file in a thread (progress from its size),
    renamed to `final` when complete."""
    tmp = final.with_name(final.name + ".tmp")
    tmp.unlink(missing_ok=True)
    error: list[BaseException] = []

    def copy() -> None:
        try:
            conn.execute(f"VACUUM {schema} INTO ?", (str(tmp),))
        except BaseException as exc:  # reported below
            error.append(exc)

    worker = threading.Thread(target=copy, name="backup", daemon=True)
    worker.start()
    what = "the database" if schema == "main" else dbfiles.PARTS[schema].what
    while worker.is_alive():
        worker.join(1.0)
        written = done + (tmp.stat().st_size if tmp.exists() else 0)
        progress(f"copying {what} ({written / 1e9:,.2f} of about {total / 1e9:,.2f} GB)",
                 min(written, total) // 1_000_000, max(1, total // 1_000_000))
        if cancelled():
            conn.interrupt()  # VACUUM INTO stops at once
            worker.join()
            tmp.unlink(missing_ok=True)
            raise Cancelled("backup stopped")
    if error:
        tmp.unlink(missing_ok=True)
        raise error[0]
    tmp.replace(final)


def split_database(db_path: Path, folder: Path, progress=None) -> str:
    """Split a database made before stats.db or addon.db existed
    (dbfiles.split), after a checked backup. Nothing is split when the
    backup cannot be made or its check finds a problem (tried again at the
    next start). Run it alone (maintenance lock). Returns what happened, or
    "" when nothing to do."""
    progress = progress or (lambda *_a: None)
    db_path = Path(db_path)
    parts = [p for p in dbfiles.PARTS if dbfiles.needs_split(db_path, p)]
    if not parts:
        return ""
    progress("backing up the database before splitting it", None, None)
    result = make_backup(db_path, folder, progress, check=True)
    if result.skipped:
        return ("The database was not split into separate files (tried again at the"
                f" next start): {result.skipped}")
    if result.check != "ok":
        return ("The database was not split into separate files: the check of its"
                f" backup found a problem ({result.check}).")
    done = []
    for part in parts:
        info = dbfiles.PARTS[part]
        try:
            rows = dbfiles.split(db_path, progress, part=part)
        except (sqlite3.Error, RuntimeError, OSError) as exc:
            log.exception("Database split failed")
            done.append(f"{info.what} was not moved to {info.file} ({exc}); it is unchanged"
                        " and is tried again at the next start")
            continue
        done.append(f"{info.what} ({rows:,} rows) is now in {info.file}")
    return f"Database split: {'; '.join(done)}; backup made before: {Path(result.path).name}."


def run(progress, cancelled, db_path: str, folder: str, force: bool = False,
        analysis: dict | None = None, settings_base: str | None = None) -> BackupResult | None:
    """The backup job (background.JobProcess): a backup when due or forced."""
    from . import tuning

    tuning.apply(analysis)
    folder_path = Path(folder)
    if not force and not due(folder_path):
        return None
    return make_backup(Path(db_path), folder_path, progress, cancelled,
                       settings_base=settings_base)
