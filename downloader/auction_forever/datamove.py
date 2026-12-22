"""The data folder: how much it uses, and moving it to another folder
(Settings → Data folder → Move data...).

Moving copies everything to the new folder, checks the copy, and only then
switches config.json to it; the old folder is kept until the user deletes it
(Delete old copy...) after the app was restarted on the new one. The
database is copied while holding its write lock, so the copy is exactly
the database at that moment (history.db, stats.db and their journals).
"""

from __future__ import annotations

import os
import shutil
import sqlite3
import time
from pathlib import Path
from typing import Callable

from . import dbfiles

DB_FILES = ("history.db", "history.db-wal", "stats.db", "stats.db-wal",
            "addon.db", "addon.db-wal")  # dbfiles.py
_DB_PREFIXES = ("history.db", "stats.db", "addon.db")  # copied under the write lock, checked apart
CHUNK = 8 * 1024 * 1024
MB = 1024 * 1024


def _walk(folder: Path):
    """Every file under folder, with its size (files that vanish are skipped)."""
    for root, _dirs, files in os.walk(folder):
        for name in files:
            path = Path(root) / name
            try:
                yield path, path.stat().st_size
            except OSError:
                continue


def folder_usage(folder: Path) -> dict:
    """{'database', 'raw', 'other', 'total'} bytes used by the data folder,
    and 'free' bytes on its drive."""
    folder = Path(folder)
    out = {"database": 0, "raw": 0, "other": 0, "total": 0, "free": None}
    if not folder.exists():
        return out
    for path, size in _walk(folder):
        rel = path.relative_to(folder)
        if len(rel.parts) == 1 and rel.name.startswith(_DB_PREFIXES):
            out["database"] += size
        elif rel.parts[0] == "snapshots":
            out["raw"] += size
        else:
            out["other"] += size
        out["total"] += size
    try:
        out["free"] = shutil.disk_usage(folder).free
    except OSError:
        pass
    return out


def size_text(n: int | None) -> str:
    if n is None:
        return "?"
    if n >= 1024 ** 3:
        return f"{n / 1024 ** 3:,.1f} GB"
    if n >= MB:
        return f"{n / MB:,.0f} MB"
    return f"{n / 1024:,.0f} KB"


def _inside(a: Path, b: Path) -> bool:
    """True when a is b or a folder inside b."""
    try:
        a.relative_to(b)
        return True
    except ValueError:
        return False


def target_problem(source: Path, target: Path, needed: int) -> str | None:
    """Why the data cannot be moved to target, or None."""
    source, target = Path(source).resolve(), Path(target).resolve()
    if _inside(target, source) or _inside(source, target):
        return ("Choose a folder that is neither the current data folder, nor inside it,"
                " nor one that contains it.")
    if target.exists() and not target.is_dir():
        return f"{target} is a file, not a folder."
    if target.exists() and any(target.iterdir()):
        return (f"{target} is not empty. Choose an empty folder (or a new one) so"
                " nothing there is mixed up with the data.")
    probe = target
    while not probe.exists() and probe.parent != probe:
        probe = probe.parent
    try:
        free = shutil.disk_usage(probe).free
    except OSError as exc:
        return f"Cannot use {target}: {exc}"
    if free < needed * 1.05 + 200 * MB:
        return (f"Not enough free space there: {size_text(needed)} are needed and the"
                f" drive has {size_text(free)} free.")
    return None


def _copy_file(src: Path, dst: Path, step: Callable[[int], None]) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    with open(src, "rb") as fin, open(dst, "wb") as fout:
        while True:
            block = fin.read(CHUNK)
            if not block:
                break
            fout.write(block)
            step(len(block))
        fout.flush()
        os.fsync(fout.fileno())
    shutil.copystat(src, dst, follow_symlinks=True)


def move_data(source: Path, target: Path,
              progress: Callable | None = None) -> dict:
    """Copy the data folder to target and check the copy. The old folder
    is left as it is. progress(text, done, total) is told how far it got
    (done / total in MB). Raises RuntimeError when the copy is not right
    (the new folder is then removed again). Call it while no download runs.
    Refused in preview (N-05).
    Returns {'files', 'bytes', 'seconds'}."""
    from . import preview
    if preview.active():
        raise preview.PreviewWriteBlocked(preview.disabled_text("Move data"))
    source, target = Path(source).resolve(), Path(target).resolve()
    progress = progress or (lambda _t, _d=None, _n=None: None)
    started = time.monotonic()
    usage = folder_usage(source)
    problem = target_problem(source, target, usage["total"])
    if problem:
        raise RuntimeError(problem)
    target.mkdir(parents=True, exist_ok=True)
    total = max(1, usage["total"])
    copied = [0, 0.0]  # bytes, time of the last report

    def step(n: int, what: str) -> None:
        copied[0] += n
        now = time.monotonic()
        if now - copied[1] >= 0.5:
            copied[1] = now
            progress(f"copying {what}", copied[0] // MB, total // MB)

    db = source / "history.db"
    files = 0
    try:
        # 1. Everything but the database (raw downloads, addon files...).
        for path, _size in _walk(source):
            rel = path.relative_to(source)
            if len(rel.parts) == 1 and rel.name.startswith(_DB_PREFIXES):
                continue
            what = "the raw downloads" if rel.parts[0] == "snapshots" else rel.parts[0]
            _copy_file(path, target / rel, lambda n, w=what: step(n, w))
            files += 1
        # 2. The database, under its write lock: nothing changes it meanwhile.
        if db.exists():
            progress("waiting for the database", copied[0] // MB, total // MB)
            conn = sqlite3.connect(db, timeout=120, isolation_level=None)
            try:
                for part in dbfiles.PARTS:  # their write locks too
                    if dbfiles.part_path(db, part).exists():
                        dbfiles.attach(conn, db, part=part)
                try:
                    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")  # smaller journals
                except sqlite3.OperationalError:
                    pass
                conn.execute("BEGIN IMMEDIATE")
                try:
                    for name in DB_FILES:
                        if (source / name).exists():
                            _copy_file(source / name, target / name,
                                       lambda n: step(n, "the database"))
                            files += 1
                finally:
                    conn.execute("ROLLBACK")
            finally:
                conn.close()
        # 3. Check the copy: every file there with the same size, and the
        # database readable with the same downloads.
        progress("checking the copy", None, None)
        for path, size in _walk(source):
            rel = path.relative_to(source)
            if len(rel.parts) == 1 and rel.name.startswith(_DB_PREFIXES):
                continue
            new = target / rel
            if not new.exists() or new.stat().st_size != size:
                raise RuntimeError(f"The copy of {rel} is not complete.")
        if db.exists():
            _check_database(db, target / "history.db", progress)
            for part in dbfiles.PARTS:
                if dbfiles.part_path(db, part).exists():
                    _check_database(dbfiles.part_path(db, part), target / dbfiles.PARTS[part].file,
                                    progress, count_rows=False)
    except BaseException:
        shutil.rmtree(target, ignore_errors=True)
        raise
    return {"files": files, "bytes": copied[0], "seconds": time.monotonic() - started}


def _check_database(old: Path, new: Path, progress: Callable, count_rows: bool = True) -> None:
    def count(path: Path) -> tuple:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=60)
        try:
            return tuple(conn.execute(f"SELECT COUNT(*), MAX(id) FROM {t}").fetchone()
                         for t in ("snapshots",)) + (
                conn.execute("PRAGMA user_version").fetchone()[0],)
        except sqlite3.OperationalError:  # empty database: no tables yet
            return ()
        finally:
            conn.close()

    progress("checking the copied database", None, None)
    # A copy with its journal opens in write mode once to take the journal in.
    conn = sqlite3.connect(new, timeout=60)
    try:
        result = conn.execute("PRAGMA quick_check(1)").fetchone()[0]
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        conn.close()
    if result != "ok":
        raise RuntimeError(f"The copied database is damaged ({result}).")
    if count_rows and count(new) != count(old):
        raise RuntimeError("The copied database does not hold the same downloads.")


def delete_problem(folder: Path, keep: Path, also_keep=()) -> str:
    """Why the old data folder `folder` cannot be deleted ("" when it can): it is
    `keep` (the folder in use) or contains it, or one of `also_keep` (the archive
    of market data, the backups) is inside it or contains it."""
    folder, keep = Path(folder).resolve(), Path(keep).resolve()
    if _inside(keep, folder) or _inside(folder, keep):
        return "That folder holds the data in use; it is not deleted."
    for other in also_keep:
        if not other:
            continue
        other = Path(other).resolve()
        if _inside(other, folder) or _inside(folder, other):
            return (f"That folder holds {other}, which is still in use (the archive or backup"
                    " folder in Settings); it is not deleted. Change that setting (or move"
                    " that folder elsewhere) first.")
    return ""


def delete_folder(folder: Path, keep: Path, progress: Callable | None = None,
                  also_keep=()) -> int:
    """Delete the old data folder (never `keep`, the folder in use, nor a
    folder containing it; nothing when a folder of `also_keep` lies inside it,
    see delete_problem). Returns the bytes freed."""
    from . import preview
    if preview.active():
        raise preview.PreviewWriteBlocked(preview.disabled_text("Delete old copy"))
    problem = delete_problem(folder, keep, also_keep)
    if problem:
        raise RuntimeError(problem)
    folder = Path(folder).resolve()
    progress = progress or (lambda _t, _d=None, _n=None: None)
    entries = list(_walk(folder))
    freed = 0
    for n, (path, size) in enumerate(entries, 1):
        try:
            path.unlink()
            freed += size
        except OSError:
            pass
        if n % 200 == 0:
            progress("deleting the old files", n, len(entries))
    shutil.rmtree(folder, ignore_errors=True)
    return freed
