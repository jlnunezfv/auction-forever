"""Automatic backups of the database, with an integrity check.

A backup is a compact copy of history.db made with VACUUM INTO: it reads the
database in one read transaction, so it is a consistent copy even while the
download, the statistics or the addon import write (WAL mode), and it never
blocks them. stats.db (the computed data, dbfiles.py) and addon.db (the
in-game and your own data) are copied the same way right after, as
stats-<same time>.db and addon-<same time>.db. Each copy is written under a
temporary name and renamed when complete; then they are checked (PRAGMA
integrity_check) and old backups are rotated out (every file of a backup).

Rotation never trades a verified backup for an unverified one (Phase 0
audit A2-32, review of PR 2). Every backup is in one of three states:
VERIFIED (its check found no problem and its record says so), FAILED (its
check found a problem) or UNKNOWN (no record: the check was off, the backup
was interrupted before its check, it was made by an older version, or the
record cannot be read). The record is a small file per backup,
check-<time>.json, written under a temporary name and renamed (atomic) only
after the check, and listing the files of the backup; a backup with a file
missing is not VERIFIED. Rotation (to_delete) keeps the newest BACKUP_KEEP
VERIFIED backups and deletes a VERIFIED one only when it is older than all
of those; it also keeps the newest BACKUP_KEEP UNKNOWN ones (so a backup
made with the check off is kept, but never takes the place of a verified
one); a FAILED backup is kept only while it is the newest one. Deleting a
backup removes its record first (it becomes UNKNOWN), then history-<time>.db,
then its other files only once that worked, so an interruption at any point
never leaves a verified-looking incomplete backup and never touches the
newest verified complete one. restore_check() copies one backup to an empty
scratch folder, requires every file the backup needs, and opens it the way
the app does: the documented restore test (docs/audit/10, PR 2).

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
CHECK_PREFIX = "check-"
STATUS_FILE = "status.json"

VERIFIED, FAILED, UNKNOWN = "verified", "failed", "unknown"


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


def _write_json(path: Path, data: dict) -> None:
    """Write a JSON file under a temporary name, then rename it (atomic)."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
    tmp.replace(path)


def _check_path(folder: Path, stamp: str) -> Path:
    return Path(folder) / f"{CHECK_PREFIX}{stamp}.json"


def _files_of(folder: Path, stamp: str) -> dict:
    """Every file a backup can have, by part ("main", "stats", "addon")."""
    files = {"main": Path(folder) / f"{PREFIX}{stamp}.db"}
    files.update({part: Path(folder) / f"{prefix}{stamp}.db" for part, prefix in PART_PREFIX.items()})
    return files


def record_check(folder: Path, stamp: str, result: str, parts) -> None:
    """The check record of one backup (atomic): its result and its files."""
    _write_json(_check_path(folder, stamp), {"result": result, "parts": list(parts)})


def state(folder: Path, stamp: str) -> str:
    """VERIFIED, FAILED or UNKNOWN (see the module)."""
    try:
        record = json.loads(_check_path(folder, stamp).read_text(encoding="utf-8"))
        result, parts = record["result"], record["parts"]
    except (OSError, ValueError, KeyError, TypeError):
        return UNKNOWN
    if result != "ok":
        return FAILED if result else UNKNOWN
    files = _files_of(folder, stamp)
    if "main" not in parts or not all(p in files and files[p].exists() for p in parts):
        return UNKNOWN  # a file of it is missing: not a verified complete backup
    return VERIFIED


def _save_status(folder: Path, result: BackupResult) -> None:
    status = load_status(folder)
    status.pop("checks", None)  # the check records are files of their own now
    status["last"] = asdict(result)
    if not result.skipped:
        status["last_backup_at"] = result.at
    if result.check:
        status["last_check"] = {"at": result.at, "result": result.check}
    try:
        _write_json(folder / STATUS_FILE, status)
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
        verified = sum(state(folder, _stamp(p)) == VERIFIED for p in found)
        text = (f"{len(found)} backup(s) in {folder} ({verified} verified); the newest is"
                f" {age:,.0f} h old ({found[0].stat().st_size / 1e9:,.2f} GB).")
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
    # a record left by an earlier try of the same second must not verify this copy
    _check_path(folder, stamp).unlink(missing_ok=True)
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
        try:
            record_check(folder, _stamp(final), result.check, sizes)
        except OSError as exc:  # no record: the backup stays UNKNOWN
            log.warning("Could not save the check of the backup: %s", exc)
    states = {_stamp(p): state(folder, _stamp(p)) for p in backups(folder)}
    for old in to_delete(backups(folder), states, keep):
        if _remove(folder, _stamp(old)):
            result.deleted += 1
    result.seconds = time.monotonic() - started
    _save_status(folder, result)
    log.info(result.text())
    return result


def to_delete(found: list[Path], states: dict, keep: int) -> list[Path]:
    """The backups to delete (`found` newest first, `states` by time stamp,
    a missing one is UNKNOWN): never one of the newest `keep` VERIFIED
    backups nor a VERIFIED one newer than the oldest of those; UNKNOWN
    backups beyond the newest `keep` of them; a FAILED backup unless it is
    the newest. With fewer than `keep` VERIFIED backups no VERIFIED backup
    is deleted."""
    keep = max(1, keep)

    def of(p: Path) -> str:
        return states.get(_stamp(p), UNKNOWN)

    verified = [p for p in found if of(p) == VERIFIED][:keep]
    oldest_kept = verified[-1].name if len(verified) >= keep else ""
    unknown = [p for p in found if of(p) == UNKNOWN][:keep]
    out = []
    for i, p in enumerate(found):
        kind = of(p)
        if kind == FAILED:
            if i > 0:  # a failed backup is kept only while it is the newest
                out.append(p)
        elif kind == UNKNOWN:
            if p not in unknown:
                out.append(p)
        elif p not in verified and oldest_kept and p.name < oldest_kept:
            out.append(p)
    return out


def _remove(folder: Path, stamp: str) -> bool:
    """Delete one backup: its check record first (it is UNKNOWN from then
    on), then history-<stamp>.db, then its other files only when that
    worked. True when history-<stamp>.db is gone."""
    files = _files_of(folder, stamp)
    try:
        _check_path(folder, stamp).unlink(missing_ok=True)
        files["main"].unlink()
    except OSError as exc:
        log.warning("Could not delete the old backup %s: %s", files["main"], exc)
        return False
    for other in (*(f for part, f in files.items() if part != "main"),
                  Path(folder) / f"{SETTINGS_PREFIX}{stamp}.json"):
        try:
            other.unlink(missing_ok=True)
        except OSError as exc:
            log.warning("Could not delete the old backup %s: %s", other, exc)
    return True


def restore_check(folder: Path, stamp: str, work: Path) -> str:
    """Copies the backup of `stamp` to a new empty folder inside `work` as
    history.db, stats.db and addon.db, opens it with the app's own HistoryDB
    (attaching the parts, applying any migration), runs integrity_check on
    every file and counts a few tables. Every file the backup needs must be
    there: history-<stamp>.db, and every file its history.db says was split
    from it (stats-, addon-) or its check record lists; a missing one is a
    failure, never an empty database made by the app. Returns "ok: ..." or
    the problem. The backup itself is only read."""
    import tempfile

    from .history import HistoryDB

    folder, work = Path(folder), Path(work)
    files = _files_of(folder, stamp)
    if not files["main"].exists():
        return f"no backup {files['main'].name} in {folder}"
    try:
        conn = sqlite3.connect(dbfiles.uri(files["main"], "ro"), uri=True)
        try:
            needed = set(dbfiles.split_parts(conn))
        finally:
            conn.close()
    except sqlite3.Error as exc:
        return f"the backup could not be read: {exc}"
    try:
        record = json.loads(_check_path(folder, stamp).read_text(encoding="utf-8"))
        needed |= {p for p in record.get("parts", []) if p != "main"}
    except (OSError, ValueError, AttributeError):
        pass
    missing = [files[p].name for p in sorted(needed) if p not in files or not files[p].exists()]
    if missing:
        return "the backup is incomplete: " + ", ".join(missing) + " missing"
    work.mkdir(parents=True, exist_ok=True)
    scratch = Path(tempfile.mkdtemp(prefix=f"restore-{stamp}-", dir=work))  # always empty
    target = scratch / "history.db"
    shutil.copy2(files["main"], target)
    for part in needed:
        shutil.copy2(files[part], dbfiles.part_path(target, part))
    try:
        db = HistoryDB(target)
        try:
            attached = {row[1] for row in db.conn.execute("PRAGMA database_list")}
            if not needed <= attached:
                return "the restored copy did not attach " + ", ".join(sorted(needed - attached))
            counts = {t: db.conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                      for t in ("snapshots", "auctions", "my_posts")}
            problems = []
            for schema in ("main", *sorted(needed)):
                rows = [r[0] for r in db.conn.execute(f"PRAGMA {schema}.integrity_check(5)")]
                if rows != ["ok"]:
                    problems.append(f"{schema}: " + "; ".join(rows))
        finally:
            db.close()
    except (sqlite3.Error, OSError, RuntimeError) as exc:
        return f"the restored copy could not be opened: {exc}"
    if problems:
        return "the restored copy has a problem: " + "; ".join(problems)
    return "ok: " + ", ".join(f"{t} {n:,}" for t, n in counts.items()) + \
        f" (files: history{''.join(', ' + p for p in sorted(needed))})"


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
    from . import preview
    preview.check_write(tmp, "the backup")   # N-05: VACUUM INTO is written by SQLite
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
    from . import migrations
    migrations.require_complete("split the database")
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
    from . import preview, tuning

    if preview.active():   # N-05: no backups in preview
        return None
    tuning.apply(analysis)
    folder_path = Path(folder)
    if not force and not due(folder_path):
        return None
    return make_backup(Path(db_path), folder_path, progress, cancelled,
                       settings_base=settings_base)
