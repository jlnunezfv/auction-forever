"""Archive of historical market data: raw API downloads (.json.gz) moved to an
archive folder without ever losing one.

Product owner decision of 20 Dec 2026: historical downloads are never lost
(back-tests, market analysis, reconstructing a decision, audits, improving the
models). The actions are kept apart:

  A. Download only my house (Settings): only filters the downloads.
  B. Archive historical market data (this module, Maintenance): moves the raw
     files of the other houses to the archive folder, with a manifest. The
     database is not touched.
  C. Remove the other houses from the active database (homehouse.py): rows only,
     after a checked backup; the raw files are kept.
  D. Permanently deleting archived files: not offered.

Product owner decision of 20 Dec 2026 ("Archivar en vez de borrar"): the raw
downloads are never deleted by the app any more. Two more paths move them here
with the same verified copy (move_to_archive, at the end of this module):

  E. Retention, "Archive raw downloads after" (keep_snapshots_days, every house,
     by age only): archive_old_downloads, run by the download process after each
     download (storage.prune_snapshots), at most RETENTION_MAX_FILES files /
     RETENTION_MAX_SECONDS per run, the rest on the next download.
  F. Database management > Delete selected...: the rows are removed from the
     database, the raw files are archived (history.delete_raw_files).

If the archive cannot take a file (invalid archive folder, no space, a failed
copy, the archive in use) the original stays in the data folder; it is never
deleted instead. The outcome is kept in <data>/archive-status.json (Maintenance).

Only one run writes to the archive at a time: inside the app the download holds
the shared side of the WorkGate and the manual actions scheduler.locked (its
exclusive side); across processes (the download runs in its own process, or a
second copy of the app) every writer holds <archive>/.archive.lock (archive_lock,
an OS lock released by the system when the process ends).

Layout of the archive folder (setting archive_dir, default <data>/archive/market-data;
it can be on another drive):

  snapshots/<region>/<YYYY-MM-DD>/<HHMM>_house_<id>.json.gz   the same layout as the data folder
  manifest.jsonl                                               one JSON record per archived file
  README.txt                                                   how to recover the files

How one file is archived (archive_file), so that an interruption, a full disk,
a permission error or a failed copy never loses it:

  1. sha256 and size of the original;
  2. a file with the same name already in the archive: same sha256 -> it is not
     copied again (recorded once); other content -> both are kept, the new one
     with the suffix ~<first 12 hex digits of its sha256>; nothing is replaced;
  3. enough free space at the destination, else stop;
  4. copy to a temporary name (.<name>.part), flush, fsync;
  5. read the copy back: its sha256 must equal the original's, else the copy is
     removed and the original stays;
  6. rename the copy to its final name (never over an existing file);
  7. append its record to manifest.jsonl (flush, fsync);
  8. only then delete the original (if it did not change meanwhile).

The archive folder can never be the original itself: a root that is the data
folder, contains it or lies inside it (other than under <data>/archive), or whose
snapshots folder is a link/junction to the data folder's, is refused
(archive_root_problem); linked day folders and files are never listed; and every
candidate is compared with os.path.samefile before it counts as a duplicate and
before the original is removed.

A re-run after an interruption is safe: a leftover .part file is never counted
(it is overwritten or removed), and a file already in the archive with the same
sha256 is recognised by step 2 (its record is written if it was missing), after
which the original is removed.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import stat
import sys
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from . import homehouse, markets

log = logging.getLogger(__name__)

MANIFEST = "manifest.jsonl"
MANIFEST_BACKUP = "manifest.jsonl.bak"
README = "README.txt"
MANIFEST_VERSION = 1
# Free space left on the destination drive after archiving, whatever happens.
RESERVE_BYTES = 64 * 1024 * 1024
CHUNK = 1024 * 1024

_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_NAME = re.compile(r"^(\d{2})(\d{2})_house_(\d+)\.json\.gz$")


def archive_folder(data_dir: Path, configured: str = "", base: Path | None = None) -> Path:
    """The archive folder: the setting archive_dir, else <data>/archive/market-data.

    A relative archive_dir is resolved against the app folder `base`, like data_dir
    (Config.data_path), never against the working directory of the process (which
    on Windows can be C:\\Windows\\System32 or change between runs)."""
    if not configured:
        return Path(data_dir) / "archive" / "market-data"
    path = Path(configured)
    if not path.is_absolute():
        from .config import app_dir

        path = Path(base or app_dir()) / path
    return path


def _inside(a: Path, b: Path) -> bool:
    """True when a is b or inside b (both already resolved)."""
    try:
        a.relative_to(b)
        return True
    except ValueError:
        return False


def _same_file(a: Path, b: Path) -> bool:
    """os.path.samefile, False when either is missing or unreadable. It sees through
    symbolic links, Windows junctions, letter case and network paths to the same place."""
    try:
        return os.path.samefile(a, b)
    except (OSError, ValueError):
        return False


def _is_link(path: Path) -> bool:
    """A symbolic link or (Windows) a junction / other reparse point."""
    try:
        st = os.lstat(path)
    except OSError:
        return False
    if stat.S_ISLNK(st.st_mode):
        return True
    return bool(getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def archive_root_problem(data_dir, root) -> str:
    """Why `root` cannot be the archive folder of `data_dir` ("" when it can): it may
    not be the data folder, contain it, or be inside it (other than under
    <data>/archive), and its snapshots folder may not be the data folder's (a link
    or junction). Otherwise an "archived" file could be the original itself."""
    data_dir, root = Path(data_dir), Path(root)
    try:
        data_r, root_r = data_dir.resolve(), root.resolve()
    except (OSError, RuntimeError) as exc:
        return f"the archive folder {root} cannot be checked ({exc})."
    if root_r == data_r or _same_file(root, data_dir):
        return f"the archive folder {root} is the data folder itself; choose another folder."
    if _inside(data_r, root_r):
        return (f"the archive folder {root} contains the data folder {data_dir}; choose"
                " another folder.")
    if _inside(root_r, data_r) and not _inside(root_r, data_r / "archive"):
        return (f"the archive folder {root} cannot be inside the data folder {data_dir}"
                " (except under its archive folder); choose another folder.")
    pairs = [(root / "snapshots", data_dir / "snapshots")]
    try:
        pairs += [(root / "snapshots" / d.name, d)
                  for d in (data_dir / "snapshots").iterdir() if d.is_dir()]
    except OSError:
        pass
    for a, b in pairs:
        if _same_file(a, b):
            return (f"{a} in the archive is the data folder's {b} (a link or junction);"
                    " choose another folder.")
    return ""


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            block = fh.read(CHUNK)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def free_bytes(folder: Path) -> int:
    """Free space on the drive of `folder` (or of its nearest existing parent)."""
    folder = Path(folder).absolute()
    while not folder.exists() and folder.parent != folder:
        folder = folder.parent
    return shutil.disk_usage(folder).free


def _device(folder: Path) -> int | None:
    folder = Path(folder).absolute()
    while not folder.exists() and folder.parent != folder:
        folder = folder.parent
    try:
        return os.stat(folder).st_dev
    except OSError:
        return None


def _fsync_dir(folder: Path) -> None:
    """Makes a rename durable (POSIX); not possible on Windows, where it is skipped."""
    try:
        fd = os.open(folder, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


# -- what would be archived --------------------------------------------------------------
@dataclass(frozen=True)
class RawFile:
    """One raw download in the data folder."""
    path: str          # absolute path of the original
    rel: str           # path inside the data folder: snapshots/<region>/<day>/<name>
    region: str
    house_id: int
    faction: str
    market: str        # market of the house now (e.g. other_horde)
    natural_market: str  # market of its own server type (from the API rulesets)
    day: str           # YYYY-MM-DD (UTC)
    time: str          # HH:MM (UTC)
    bytes: int


@dataclass
class ArchivePreview:
    """What archive_market_data would move (preview_archive)."""
    data_dir: str
    archive_root: str
    region: str
    home: dict[str, int]                 # faction -> your house (chosen in Settings)
    automatic: dict[str, int]            # faction -> house only detected: not included
    house_ids: list[int]                 # the other houses whose raw files are listed
    older_than_days: int = 0
    at: str = ""                         # when the preview was made (UTC, ISO)
    cutoff: str | None = None            # files before this UTC time (ISO), when older_than_days
    files: list[RawFile] = field(default_factory=list)
    free: int = 0                        # free space at the destination
    needed: int = 0                      # space the archive needs there (with the reserve)
    problem: str = ""                    # the archive folder cannot be used (archive_root_problem)

    @property
    def total_bytes(self) -> int:
        return sum(f.bytes for f in self.files)

    @property
    def empty(self) -> bool:
        return not self.files

    @property
    def enough_space(self) -> bool:
        return self.free >= self.needed

    def per_house(self) -> dict[int, tuple[int, int]]:
        """house id -> (files, bytes)."""
        out: dict[int, tuple[int, int]] = {}
        for f in self.files:
            n, b = out.get(f.house_id, (0, 0))
            out[f.house_id] = (n + 1, b + f.bytes)
        return out

    def same_scope(self, other: ArchivePreview) -> bool:
        return (self.region, self.home, self.archive_root, self.files) == \
            (other.region, other.home, other.archive_root, other.files)

    def text(self) -> str:
        names = markets.FACTION_NAMES
        lines = []
        if self.automatic:
            lines.append("Not included (house only detected automatically; choose it in"
                         " Settings > Your auction houses to include it): " + ", ".join(
                             f"{names[f]} {h}" for f, h in sorted(self.automatic.items())) + ".")
        if self.empty:
            lines.append("Nothing to archive: no raw download (.json.gz) of another auction"
                         " house of a faction whose house is chosen in Settings"
                         + (f" older than {self.older_than_days} day(s)"
                            if self.older_than_days else "") + ".")
            return "\n".join(lines)
        lines.append("Kept in place (your houses, chosen in Settings): " + ", ".join(
            f"{names[f]} {h}" for f, h in sorted(self.home.items())) + ".")
        lines.append(f"Region {self.region}. Raw downloads (.json.gz) to archive:"
                     f" {len(self.files):,} file(s), {_mb(self.total_bytes)}.")
        for house_id, (n, b) in sorted(self.per_house().items()):
            market = next(f.market for f in self.files if f.house_id == house_id)
            lines.append(f"  House {house_id} ({markets.name(market)}): {n:,} file(s), {_mb(b)}.")
        days = sorted(f"{f.day} {f.time}" for f in self.files)
        lines.append(f"Period: {days[0]} to {days[-1]} UTC"
                     + (f" (only files older than {self.older_than_days} day(s))"
                        if self.older_than_days else "") + ".")
        lines.append(f"Archive folder: {self.archive_root}.")
        if self.problem:
            lines.append(f"REFUSED, nothing would be moved: {self.problem}")
        lines.append(f"Free space there: {_mb(self.free)}; needed: {_mb(self.needed)}"
                     + ("." if self.enough_space else ": NOT ENOUGH, nothing would be moved."))
        lines.append("Each file is copied, its copy is checked (sha256) and recorded in"
                     " manifest.jsonl; only then is the original removed from the data folder."
                     " A file already archived with the same content is not copied twice; a"
                     " different file with the same name is kept beside it, never replaced.")
        lines.append("The database is not changed (removing these houses from it is the"
                     " separate action above). Nothing is deleted for good: README.txt in the"
                     " archive folder explains how to put the files back.")
        return "\n".join(lines)


def _mb(n: int) -> str:
    return f"{n / 1e6:,.1f} MB"


def _houses(db_path: Path, region: str, overrides: dict | None):
    from .history import HistoryDB

    db = HistoryDB(db_path)
    try:
        conn = db.conn
        home = homehouse.chosen_home(conn, region, overrides)
        automatic = {f: h for f, h in homehouse.resolve(conn, region).items() if f not in home}
        natural = homehouse.natural_types(conn, region)
        yours = homehouse.resolve(conn, region, overrides)
        houses = {}
        for house_id, faction, current in conn.execute(
                "SELECT house_id, faction, server_type FROM houses WHERE region = ?",
                (region,)).fetchall():
            if homehouse.is_skipped(int(house_id), faction, home):
                f = faction or "neutral"
                own = natural.get(int(house_id)) or (
                    current if current and current != homehouse.OTHER_TYPE
                    else markets.DEFAULT_TYPE)
                # the market the house belongs to with your houses applied (Other)
                market = markets.key(homehouse.server_type(int(house_id), f, own, yours), f)
                houses[int(house_id)] = (f, market, markets.key(own, f))
    finally:
        db.close()
    return home, automatic, houses


def preview_archive(db_path, region: str, overrides: dict | None, archive_root,
                    older_than_days: int = 0, now: datetime | None = None) -> ArchivePreview:
    """The raw downloads of the other houses of each faction whose house is chosen
    in Settings (homehouse.chosen_home: the automatic detection never decides),
    optionally only those older than `older_than_days`. Reads only."""
    db_path = Path(db_path)
    data_dir = db_path.parent
    root = Path(archive_root)
    now = now or datetime.now(timezone.utc)
    home, automatic, houses = _houses(db_path, region, overrides)
    cutoff = now - timedelta(days=older_than_days) if older_than_days > 0 else None
    preview = ArchivePreview(str(data_dir), str(root), region, home, automatic, sorted(houses),
                             older_than_days=max(0, older_than_days),
                             at=now.isoformat(timespec="seconds"),
                             cutoff=cutoff.isoformat(timespec="seconds") if cutoff else None)
    folder = data_dir / "snapshots" / region
    files = []
    if houses and folder.is_dir():
        for day_dir in sorted(folder.iterdir()):
            # a day folder that is a link or junction may point into the archive itself
            if not _DAY.match(day_dir.name) or _is_link(day_dir) or not day_dir.is_dir():
                continue
            for path in sorted(day_dir.iterdir()):
                m = _NAME.match(path.name)
                if not m or int(m.group(3)) not in houses or _is_link(path) \
                        or not path.is_file():
                    continue
                try:
                    when = datetime.strptime(f"{day_dir.name} {m.group(1)}{m.group(2)}",
                                             "%Y-%m-%d %H%M").replace(tzinfo=timezone.utc)
                except ValueError:
                    continue
                if cutoff is not None and when >= cutoff:
                    continue
                house_id = int(m.group(3))
                faction, market, natural = houses[house_id]
                files.append(RawFile(str(path), path.relative_to(data_dir).as_posix(), region,
                                     house_id, faction, market, natural, day_dir.name,
                                     f"{m.group(1)}:{m.group(2)}", path.stat().st_size))
    preview.files = files
    preview.problem = archive_root_problem(data_dir, root)
    preview.free = free_bytes(root)
    if files:
        same_drive = _device(root) is not None and _device(root) == _device(data_dir)
        # on the same drive each original is removed after its copy: only the largest
        # file needs room at a time; on another drive, all of them
        biggest = max(f.bytes for f in files)
        preview.needed = (biggest if same_drive else preview.total_bytes) + RESERVE_BYTES
    return preview


# -- the manifest --------------------------------------------------------------------------
def _read_lines(path: Path) -> tuple[list[dict], int]:
    """The records of one manifest file and how many lines of it are damaged."""
    out: list[dict] = []
    damaged = 0
    if not path.is_file():
        return out, damaged
    with open(path, "rb") as fh:
        for raw in fh:
            try:
                line = raw.decode("utf-8").strip()
            except UnicodeDecodeError:
                damaged += 1
                continue
            if not line:
                continue
            try:
                record = json.loads(line)
            except ValueError:
                damaged += 1
                continue
            if isinstance(record, dict):
                out.append(record)
            else:
                damaged += 1
    if damaged:
        log.warning("%d damaged line(s) in %s skipped", damaged, path)
    return out, damaged


def _key(record: dict) -> tuple[str, str]:
    return str(record.get("file", "")), str(record.get("sha256", ""))


def read_manifest(root) -> list[dict]:
    """Every record of manifest.jsonl (a damaged line, e.g. cut by a power cut, is
    skipped), plus the records of its backup copy manifest.jsonl.bak that the
    manifest lacks (a line damaged after the backup was made is recovered)."""
    root = Path(root)
    records, _damaged = _read_lines(root / MANIFEST)
    seen = {_key(r) for r in records}
    backup, _bad = _read_lines(root / MANIFEST_BACKUP)
    for record in backup:
        if _key(record) not in seen:
            seen.add(_key(record))
            records.append(record)
    return records


def backup_manifest(root) -> bool:
    """Copies manifest.jsonl to manifest.jsonl.bak (through a temporary file, fsynced,
    then an atomic replace). Never done when the manifest has damaged lines or
    fewer records than the backup: the backup then keeps what it holds. True when
    the backup was written."""
    root = Path(root)
    source = root / MANIFEST
    if not source.is_file():
        return False
    records, damaged = _read_lines(source)
    if damaged:
        log.warning("manifest.jsonl has damaged lines: its backup copy is left as it was")
        return False
    old, _bad = _read_lines(root / MANIFEST_BACKUP)
    if not {_key(r) for r in old} <= {_key(r) for r in records}:
        log.warning("manifest.jsonl lacks records of its backup copy: the backup is kept")
        return False
    tmp = root / (MANIFEST_BACKUP + ".part")
    try:
        tmp.unlink(missing_ok=True)
        with open(source, "rb") as src, open(tmp, "wb") as dst:
            shutil.copyfileobj(src, dst, CHUNK)
            dst.flush()
            os.fsync(dst.fileno())
        os.replace(tmp, root / MANIFEST_BACKUP)
        _fsync_dir(root)
    except OSError as exc:
        log.warning("Could not copy the archive manifest to %s: %s", MANIFEST_BACKUP, exc)
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        return False
    return True


def _append_manifest(root: Path, record: dict) -> None:
    path = root / MANIFEST
    created = not path.exists()
    line = json.dumps(record, sort_keys=True, ensure_ascii=False) + "\n"
    with open(path, "a", encoding="utf-8") as fh:
        # a previous run cut in the middle of a line: start on a new line
        if fh.tell() > 0:
            with open(path, "rb") as check:
                check.seek(-1, os.SEEK_END)
                if check.read(1) != b"\n":
                    line = "\n" + line
        fh.write(line)
        fh.flush()
        os.fsync(fh.fileno())
    if created:
        _fsync_dir(root)   # the new manifest's directory entry survives a power cut


README_TEXT = """Auction Forever: archive of historical market data
====================================================

This folder holds raw API downloads (.json.gz) moved out of the data folder by
Maintenance > Archive historical market data, by the setting "Archive raw
downloads after" (raw downloads older than that many days, after each download)
and by Maintenance > Database management > Delete selected... (the raw files of
the deleted downloads). Nothing in it is ever deleted or replaced by the app.

  snapshots/<region>/<YYYY-MM-DD>/<HHMM>_house_<id>.json.gz
      the raw download of auction house <id> taken at that UTC day and time,
      byte for byte as it was in the data folder.
  manifest.jsonl
      one JSON record per archived file (append-only): region, market, auction
      house, faction, date and time, original location (source), where to put
      it back (restore_to, relative to the data folder), archive date, size and
      sha256 of the content, and why it was moved (reason).

A name with a suffix ~<12 hex digits> is a second, different file that had the
same name as one already archived (both are kept; restore_to says the original
name).

manifest.jsonl.bak
      a copy of manifest.jsonl made after each run (records missing from a
      damaged manifest are read from it).

How to recover the files
------------------------
In the app: Maintenance > Restore from archive... (a preview, then one
confirmation) copies the files back; it never overwrites a file and checks the
sha256 of every copy. Maintenance > Verify archive checks every file against
the manifest without changing anything.

By hand: copy a file back to <data folder>/snapshots/<region>/<YYYY-MM-DD>/,
keeping its name (without a ~suffix: use the name in restore_to of its manifest
record). Check it with any sha256 tool (for example `certutil -hashfile <file>
SHA256` on Windows or `sha256sum <file>`): it must equal the sha256 of its
record.

Note: raw downloads in the data folder older than the setting "Archive raw
downloads after" (keep_snapshots_days) are moved back here after the next
download (recognised as already archived, not copied twice). Set it to 0 (keep
in the data folder) before putting old files back to keep them there.

.archive.lock
      held while the app writes to this folder (harmless; never remove it while
      the app runs).
"""


def _write_readme(root: Path) -> None:
    path = root / README
    if path.exists():
        return
    tmp = root / (README + ".part")
    tmp.write_text(README_TEXT, encoding="utf-8")
    try:
        os.link(tmp, path)
    except FileExistsError:
        pass
    except OSError:
        if not path.exists():
            os.rename(tmp, path)
    try:
        tmp.unlink(missing_ok=True)
    except OSError:
        pass
    _fsync_dir(root)


# -- archiving ------------------------------------------------------------------------------
class ArchiveStop(Exception):
    """Stops the whole run (e.g. not enough free space): the rest stays in place."""


@dataclass
class FileOutcome:
    path: str
    status: str          # archived | duplicate | kept (copy failed or not removable)
    target: str = ""
    message: str = ""


def _record(item: RawFile, target_rel: str, sha: str, root: Path, note: str = "",
            reason: str = "") -> dict:
    record = {
        "v": MANIFEST_VERSION,
        "file": target_rel,
        "sha256": sha,
        "bytes": item.bytes,
        "region": item.region,
        "market": item.market,
        "natural_market": item.natural_market,
        "faction": item.faction,
        "house_id": item.house_id,
        "date": item.day,
        "time": item.time,
        "source": item.path,
        "restore_to": item.rel,
        "archived_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "archive_root": str(root),
    }
    if note:
        record["note"] = note
    if reason:
        record["reason"] = reason
    return record


def _targets(root: Path, item: RawFile, sha: str):
    """Candidate names in the archive: the original name, then name~<sha12>, ..."""
    base = root / item.rel
    yield base
    stem = base.name[:-len(".json.gz")]
    yield base.with_name(f"{stem}~{sha[:12]}.json.gz")
    n = 2
    while True:
        yield base.with_name(f"{stem}~{sha[:12]}-{n}.json.gz")
        n += 1


def _copy_verified(source: Path, target: Path, sha: str) -> None:
    """Copies `source` to `target` (which must not exist) through a temporary
    file, fsynced and checked by its sha256. On any error nothing is left at
    `target` and the exception goes up."""
    tmp = target.with_name(f".{target.name}.part")
    # a leftover .part may be a hard link of an archived file: unlink it rather than
    # truncate it through open(..., "wb")
    tmp.unlink(missing_ok=True)
    try:
        with open(source, "rb") as src, open(tmp, "wb") as dst:
            while True:
                block = src.read(CHUNK)
                if not block:
                    break
                dst.write(block)
            dst.flush()
            os.fsync(dst.fileno())
        copied = sha256_of(tmp)
        if copied != sha:
            raise OSError(f"the copy of {source.name} does not match the original (sha256"
                          f" {copied[:12]} instead of {sha[:12]})")
        try:
            os.link(tmp, target)       # fails if target exists: never replaces a file
        except FileExistsError:
            raise
        except OSError:                # drive without hard links (FAT, exFAT, some shares)
            if target.exists():
                raise FileExistsError(str(target)) from None
            os.rename(tmp, target)
        _fsync_dir(target.parent)
    finally:
        # the copy is done and checked: a .part that cannot be removed (an antivirus
        # holding it on Windows) must not turn it into "copy failed"
        try:
            tmp.unlink(missing_ok=True)
        except OSError as exc:
            log.warning("Could not remove the temporary file %s: %s", tmp, exc)


def archive_file(item: RawFile, root: Path, known: dict[tuple[str, str], dict],
                 reserve: int = RESERVE_BYTES, reason: str = "") -> FileOutcome:
    """Archives one raw file (see the module text). `known` maps (file, sha256)
    of the manifest to its record and is updated; it is only looked into for a
    file already in the archive (a new copy always gets its record). Raises
    ArchiveStop when the destination has not enough free space; any other problem
    keeps the original and is returned as status 'kept'. `reason` is recorded in
    the manifest (why the file left the data folder)."""
    source = Path(item.path)
    try:
        before = source.stat()
        sha = sha256_of(source)
    except OSError as exc:
        return FileOutcome(item.path, "kept", message=f"cannot read the original: {exc}")
    if before.st_size != item.bytes:
        return FileOutcome(item.path, "kept", message="the original changed since the preview")
    target = None
    status = "archived"
    for candidate in _targets(root, item, sha):
        if not candidate.exists():
            target = candidate
            break
        if _same_file(source, candidate):
            # the archive is the data folder (or a link / junction to it): this
            # "archived copy" is the original itself and must never be removed
            return FileOutcome(item.path, "kept", message="the archive and the data folder"
                               " are the same file; nothing moved")
        try:
            same = candidate.is_file() and sha256_of(candidate) == sha
        except OSError as exc:
            return FileOutcome(item.path, "kept", message=f"cannot read {candidate}: {exc}")
        if same:
            target, status = candidate, "duplicate"
            break
    assert target is not None
    rel = target.relative_to(root).as_posix()
    if status == "archived":
        if free_bytes(root) < item.bytes + reserve:
            raise ArchiveStop(f"not enough free space in {root} (needs {_mb(item.bytes)} plus"
                              f" {_mb(reserve)} kept free)")
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            _copy_verified(source, target, sha)
        except FileExistsError:
            return FileOutcome(item.path, "kept",
                               message=f"{rel} appeared meanwhile; nothing replaced")
        except OSError as exc:
            return FileOutcome(item.path, "kept", message=f"copy failed: {exc}")
    try:
        # a new copy always gets its record (a stale one for a file removed from the
        # archive by hand is harmless: readers count each (file, sha256) once)
        if status == "archived" or (rel, sha) not in known:
            note = "" if status == "archived" else \
                "identical file already in the archive (not copied again)"
            record = _record(item, rel, sha, root, note, reason)
            _append_manifest(root, record)
            known[(rel, sha)] = record
    except OSError as exc:
        # the copy is there and checked, but unrecorded: keep the original too
        return FileOutcome(item.path, "kept", rel, f"manifest not written: {exc}")
    try:
        after = source.stat()
        if (after.st_size, after.st_mtime_ns) != (before.st_size, before.st_mtime_ns):
            return FileOutcome(item.path, "kept", rel, "the original changed while it was"
                               " copied; it was left in place")
        if _same_file(source, target) or not target.is_file():
            return FileOutcome(item.path, "kept", rel, "the archived copy is the original"
                               " itself or is missing; it was left in place")
        source.unlink()
    except FileNotFoundError:
        pass
    except OSError as exc:
        return FileOutcome(item.path, "kept", rel,
                           f"archived and checked, but the original could not be removed: {exc}")
    return FileOutcome(item.path, status, rel)


@dataclass
class ArchiveResult:
    archived: int = 0
    duplicates: int = 0
    kept: list[FileOutcome] = field(default_factory=list)
    bytes: int = 0
    stopped: str = ""
    refused: str = ""

    def text(self, root: str = "") -> str:
        if self.refused:
            return f"Nothing was archived: {self.refused}"
        parts = [f"Archived {self.archived:,} raw download(s) ({_mb(self.bytes)})"
                 + (f" to {root}" if root else "") + "."]
        if self.duplicates:
            parts.append(f"{self.duplicates:,} were already in the archive with the same"
                         " content (not copied again; their originals were removed).")
        if self.kept:
            parts.append(f"{len(self.kept):,} stayed in the data folder: "
                         + "; ".join(f"{Path(k.path).name}: {k.message}" for k in self.kept[:5])
                         + (" ..." if len(self.kept) > 5 else "") + ".")
        if self.stopped:
            parts.append(f"Stopped: {self.stopped}. Everything not archived is still in the"
                         " data folder; run it again when that is fixed.")
        parts.append("The database was not changed.")
        return " ".join(parts)


def archive_market_data(db_path, preview: ArchivePreview, overrides: dict | None,
                        confirmed: bool = False,
                        progress: Callable | None = None,
                        lock_wait: float = 30.0) -> ArchiveResult:
    """Archives exactly the files `preview` listed, only when `confirmed` and when
    the data still matches the preview. Never touches the database. Run it alone
    (scheduler.locked); it also holds archive_lock (other processes)."""
    progress = progress or (lambda *_a: None)
    result = ArchiveResult()
    if not confirmed:
        result.refused = "the archiving was not confirmed."
        return result
    if preview.empty:
        result.refused = "the preview listed nothing to archive."
        return result
    # the same cutoff as the preview: files that grew old enough since are not added
    now = datetime.fromisoformat(preview.at) if preview.at else None
    again = preview_archive(db_path, preview.region, overrides, preview.archive_root,
                            preview.older_than_days, now)
    if not preview.same_scope(again):
        result.refused = ("the raw downloads or your houses changed since the preview. Open"
                          " the preview again.")
        return result
    if not again.enough_space:
        result.refused = (f"not enough free space in {preview.archive_root}"
                          f" ({_mb(again.free)} free, {_mb(again.needed)} needed).")
        return result
    root = Path(preview.archive_root)
    problem = archive_root_problem(preview.data_dir, root)
    if problem:
        result.refused = problem
        return result
    try:
        with archive_lock(root, lock_wait):
            return _archive_listed(root, preview, result, progress)
    except ArchiveBusy as exc:
        result.refused = f"{exc}."
        return result
    except OSError as exc:   # the archive folder or its lock file cannot be created
        result.refused = f"the archive folder cannot be written ({exc})."
        return result


def _archive_listed(root: Path, preview: ArchivePreview, result: ArchiveResult,
                    progress: Callable) -> ArchiveResult:
    try:
        _write_readme(root)
    except OSError as exc:
        result.refused = f"the archive folder cannot be written ({exc})."
        return result
    known = {(r.get("file", ""), r.get("sha256", "")): r for r in read_manifest(root)}
    total = len(preview.files)
    for n, item in enumerate(preview.files):
        progress(f"archiving {item.rel}", n, total)
        try:
            outcome = archive_file(item, root, known,
                                   reason="Maintenance > Archive historical market data")
        except ArchiveStop as exc:
            result.stopped = str(exc)
            break
        if outcome.status == "archived":
            result.archived += 1
            result.bytes += item.bytes
        elif outcome.status == "duplicate":
            result.duplicates += 1
        else:
            result.kept.append(outcome)
            log.warning("Not archived: %s: %s", item.path, outcome.message)
    backup_manifest(root)
    progress("archive done", total, total)
    log.info(result.text(str(root)))
    return result


# -- restoring and verifying --------------------------------------------------------------
_ARCHIVED = re.compile(r"^(\d{2})(\d{2})_house_(\d+)(~[0-9a-f]{12}(?:-\d+)?)?\.json\.gz$")


def _bad_record(record: dict) -> bool:
    """A record whose paths could leave the archive or the data folder."""
    rel_src, rel_dst, sha = record.get("file"), record.get("restore_to"), record.get("sha256")
    if not isinstance(rel_src, str) or not isinstance(rel_dst, str) or not rel_src \
            or not rel_dst or not sha:
        return True
    for rel in (rel_src, rel_dst):
        path = Path(rel)
        if path.is_absolute() or path.drive or ".." in path.parts \
                or rel.startswith(("/", "\\")):
            return True
    return False


def _archived_files(root: Path):
    """Every .json.gz under <archive>/snapshots/<region>/<day>/ (no links followed)."""
    folder = root / "snapshots"
    if not folder.is_dir():
        return
    for region in sorted(folder.iterdir()):
        if _is_link(region) or not region.is_dir():
            continue
        for day in sorted(region.iterdir()):
            if not _DAY.match(day.name) or _is_link(day) or not day.is_dir():
                continue
            for path in sorted(day.iterdir()):
                m = _ARCHIVED.match(path.name)
                if m and not _is_link(path) and path.is_file():
                    yield path, region.name, day.name, m


def _unrecorded(root: Path, recorded: set[str]) -> list[dict]:
    """Records deduced from the names of archived files that have no manifest record
    (e.g. its line was damaged): region, day, time and house from the path."""
    out = []
    for path, region, day, m in _archived_files(root):
        rel = path.relative_to(root).as_posix()
        if rel in recorded:
            continue
        try:
            sha, size = sha256_of(path), path.stat().st_size
        except OSError:
            continue
        out.append({"file": rel, "sha256": sha, "bytes": size, "region": region,
                    "house_id": int(m.group(3)), "date": day,
                    "time": f"{m.group(1)}:{m.group(2)}",
                    "restore_to": f"snapshots/{region}/{day}/{m.group(1)}{m.group(2)}"
                                  f"_house_{m.group(3)}.json.gz",
                    "unrecorded": True})
    return out


@dataclass
class RestoreItem:
    record: dict
    source: str
    target: str
    state: str          # restore | present | conflict | damaged


@dataclass
class RestorePreview:
    """What restore would do (preview_restore)."""
    archive_root: str
    data_dir: str
    items: list[RestoreItem] = field(default_factory=list)

    def of(self, state: str) -> list[RestoreItem]:
        return [i for i in self.items if i.state == state]

    @property
    def to_restore(self) -> list[str]:
        return [i.target for i in self.of("restore")]

    @property
    def empty(self) -> bool:
        return not self.of("restore")

    def text(self) -> str:
        todo = self.of("restore")
        lines = [f"Archive folder: {self.archive_root}."]
        if not todo:
            lines.append("Nothing to restore: no archived file matches, or every matching file"
                         " is already in the data folder.")
        else:
            size = sum(int(i.record.get("bytes") or 0) for i in todo)
            houses = sorted({int(i.record.get("house_id") or 0) for i in todo})
            days = sorted(f"{i.record.get('date')} {i.record.get('time')}" for i in todo)
            lines.append(f"Files to copy back to {self.data_dir}: {len(todo):,} ({_mb(size)}),"
                         f" auction house(s) {', '.join(map(str, houses))}, from {days[0]} to"
                         f" {days[-1]} UTC.")
            unrecorded = sum(1 for i in todo if i.record.get("unrecorded"))
            if unrecorded:
                lines.append(f"{unrecorded:,} of them have no manifest record (read from their"
                             " names).")
        for state, label in (("present", "already in the data folder (skipped)"),
                             ("conflict", "not restored: another file has that name (never"
                                          " replaced)"),
                             ("damaged", "missing or damaged in the archive (skipped)")):
            if self.of(state):
                lines.append(f"{len(self.of(state)):,} {label}.")
        if todo:
            lines.append("The archive keeps its files; every copy is checked (sha256) and"
                         " nothing in the data folder is overwritten.")
        return "\n".join(lines)


@dataclass
class RestoreResult:
    restored: list[str] = field(default_factory=list)      # data-folder paths written
    present: list[str] = field(default_factory=list)       # already there, same sha256
    conflicts: list[str] = field(default_factory=list)     # another file there: not replaced
    damaged: list[str] = field(default_factory=list)       # archive file missing or wrong sha
    failed: list[str] = field(default_factory=list)        # copy failed (disk full, rights...)
    refused: str = ""

    def text(self) -> str:
        if self.refused:
            return f"Nothing was restored: {self.refused}"
        return (f"Restored {len(self.restored):,} file(s); {len(self.present):,} already in"
                f" place; {len(self.conflicts):,} not restored because another file has that"
                f" name (nothing replaced); {len(self.damaged):,} missing or damaged in the"
                f" archive; {len(self.failed):,} could not be copied.")


def _matches(record: dict, flt) -> bool:
    if flt is None:
        return True
    if callable(flt):
        return bool(flt(record))
    if "region" in flt and record.get("region") != flt["region"]:
        return False
    if "house_ids" in flt and record.get("house_id") not in set(flt["house_ids"]):
        return False
    if "house_id" in flt and record.get("house_id") != flt["house_id"]:
        return False
    if "from_date" in flt and str(record.get("date", "")) < flt["from_date"]:
        return False
    if "to_date" in flt and str(record.get("date", "")) > flt["to_date"]:
        return False
    return True


def restore_filter(region: str, houses: str = "", from_date: str = "",
                   to_date: str = "") -> tuple[dict, str]:
    """The filter of Maintenance > Restore from archive from its fields: house ids
    separated by commas or spaces (empty = all), dates YYYY-MM-DD (empty = open).
    Returns (filter, problem); problem is "" when the fields are valid."""
    flt: dict = {"region": region}
    ids = [x for x in re.split(r"[\s,;]+", houses.strip()) if x]
    if ids:
        if not all(x.isdigit() for x in ids):
            return flt, "auction houses must be numbers (e.g. 113, 120), or empty for all."
        flt["house_ids"] = sorted({int(x) for x in ids})
    for key, value in (("from_date", from_date.strip()), ("to_date", to_date.strip())):
        if not value:
            continue
        try:
            datetime.strptime(value, "%Y-%m-%d")
        except ValueError:
            return flt, f"{value!r} is not a date YYYY-MM-DD."
        flt[key] = value
    if flt.get("from_date", "") > flt.get("to_date", "9999"):
        return flt, "the first date is after the last one."
    return flt, ""


def preview_restore(archive_root, data_dir, filter=None,
                    progress: Callable | None = None) -> RestorePreview:
    """What restore(archive_root, data_dir, filter) would copy back. Reads only.
    The manifest's records (and those of its backup copy), plus the archived files
    that have no record (deduced from their names)."""
    progress = progress or (lambda *_a: None)
    root, data = Path(archive_root), Path(data_dir)
    preview = RestorePreview(str(root), str(data))
    records = read_manifest(root)
    recorded = {str(r.get("file")) for r in records}
    records += _unrecorded(root, recorded)
    seen: set[tuple[str, str]] = set()
    todo = [r for r in records if _matches(r, filter)]
    targets: set[str] = set()
    for n, record in enumerate(todo):
        key = _key(record)
        if key in seen:
            continue
        seen.add(key)
        progress(f"checking {record.get('file')}", n, len(todo))
        if _bad_record(record):
            preview.items.append(RestoreItem(record, str(record.get("file")), "", "damaged"))
            continue
        source, target = root / record["file"], data / record["restore_to"]
        sha = record["sha256"]
        if str(target) in targets or target.exists():
            try:
                same = sha256_of(target) == sha
            except OSError:
                same = False
            preview.items.append(RestoreItem(record, str(source), str(target),
                                             "present" if same else "conflict"))
            continue
        try:
            good = sha256_of(source) == sha
        except OSError:
            good = False
        if not good:
            preview.items.append(RestoreItem(record, str(source), str(target), "damaged"))
            continue
        targets.add(str(target))
        preview.items.append(RestoreItem(record, str(source), str(target), "restore"))
    return preview


def restore(archive_root, data_dir, filter=None, progress: Callable | None = None,
            expected: list[str] | None = None,
            lock_wait: float = 30.0) -> RestoreResult:
    """Copies archived files back to <data_dir>/<restore_to> (the archive keeps
    them). `filter`: None (everything), a function record -> bool, or a dict with
    any of region, house_id, house_ids, from_date, to_date (YYYY-MM-DD). Never
    overwrites a file; every copy is checked against the manifest's sha256.
    `expected` (RestorePreview.to_restore): refuse when the files to restore are
    no longer exactly those of the preview."""
    progress = progress or (lambda *_a: None)
    result = RestoreResult()
    plan = preview_restore(archive_root, data_dir, filter)
    if expected is not None and plan.to_restore != list(expected):
        result.refused = "the archive or the data folder changed since the preview. Open the" \
                         " preview again."
        return result
    result.present = [i.target for i in plan.of("present")]
    result.conflicts = [i.target for i in plan.of("conflict")]
    result.damaged = [i.source for i in plan.of("damaged")]
    todo = plan.of("restore")
    if not todo:
        return result
    try:
        with archive_lock(archive_root, lock_wait):
            _restore_items(todo, result, progress)
    except ArchiveBusy as exc:
        result.refused = f"{exc}."
    except OSError as exc:
        result.refused = f"the archive folder cannot be used ({exc})."
    return result


def _restore_items(todo: list[RestoreItem], result: RestoreResult,
                   progress: Callable) -> None:
    for n, item in enumerate(todo):
        progress(f"restoring {item.record.get('restore_to')}", n, len(todo))
        source, target = Path(item.source), Path(item.target)
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            _copy_verified(source, target, item.record["sha256"])
        except FileExistsError:
            result.conflicts.append(str(target))
            continue
        except OSError as exc:
            if "does not match" in str(exc):
                result.damaged.append(str(source))
            else:
                log.warning("Could not restore %s: %s", source, exc)
                result.failed.append(str(source))
            continue
        result.restored.append(str(target))
    progress("restore done", len(todo), len(todo))


@dataclass
class VerifyResult:
    """verify(): the archive checked against its manifest. Nothing is changed."""
    records: int = 0
    ok: int = 0
    missing: list[str] = field(default_factory=list)       # record without its file
    mismatched: list[str] = field(default_factory=list)    # file whose sha256 differs
    invalid: list[str] = field(default_factory=list)       # record with unusable paths
    unrecorded: list[str] = field(default_factory=list)    # file without a record
    damaged_lines: int = 0                                 # in manifest.jsonl
    from_backup: int = 0                                   # records read only from the .bak
    leftovers: list[str] = field(default_factory=list)     # .part files of an interrupted run

    @property
    def clean(self) -> bool:
        return not (self.missing or self.mismatched or self.invalid or self.unrecorded
                    or self.damaged_lines or self.from_backup)

    def text(self) -> str:
        parts = [f"Archive checked: {self.ok:,} of {self.records:,} recorded file(s) present"
                 " with the right content (sha256)."]
        for items, label in ((self.missing, "recorded but missing"),
                             (self.mismatched, "with a different content than recorded"
                                               " (damaged)"),
                             (self.invalid, "with an unusable manifest record"),
                             (self.unrecorded, "in the archive without a manifest record"
                                               " (Restore still finds them by name)")):
            if items:
                parts.append(f"{len(items):,} file(s) {label}: "
                             + ", ".join(Path(x).name for x in items[:5])
                             + (" ..." if len(items) > 5 else "") + ".")
        if self.damaged_lines:
            parts.append(f"manifest.jsonl has {self.damaged_lines:,} damaged line(s)"
                         + (f"; {self.from_backup:,} record(s) were recovered from"
                            f" {MANIFEST_BACKUP}." if self.from_backup else "."))
        elif self.from_backup:
            parts.append(f"{self.from_backup:,} record(s) are only in {MANIFEST_BACKUP}.")
        if self.leftovers:
            parts.append(f"{len(self.leftovers):,} temporary .part file(s) of an interrupted"
                         " run (harmless).")
        parts.append("Nothing was changed." if not self.clean else
                     "Everything is in order. Nothing was changed.")
        return " ".join(parts)


def verify(archive_root, progress: Callable | None = None) -> VerifyResult:
    """Checks every archived file against the manifest (sha256), and every file of
    the archive for a record. Reads only."""
    progress = progress or (lambda *_a: None)
    root = Path(archive_root)
    result = VerifyResult()
    main, result.damaged_lines = _read_lines(root / MANIFEST)
    records = read_manifest(root)
    result.from_backup = len(records) - len({_key(r) for r in main})
    seen: set[tuple[str, str]] = set()
    recorded: set[str] = set()
    for n, record in enumerate(records):
        key = _key(record)
        if key in seen:
            continue
        seen.add(key)
        result.records += 1
        progress(f"checking {record.get('file')}", n, len(records))
        if _bad_record(record):
            result.invalid.append(str(record.get("file")))
            continue
        recorded.add(record["file"])
        path = root / record["file"]
        try:
            if _is_link(path) or not path.is_file():
                result.missing.append(str(path))
            elif sha256_of(path) != record["sha256"]:
                result.mismatched.append(str(path))
            else:
                result.ok += 1
        except OSError:
            result.missing.append(str(path))
    for path, _region, _day, _m in _archived_files(root):
        if path.relative_to(root).as_posix() not in recorded:
            result.unrecorded.append(str(path))
    if (root / "snapshots").is_dir():
        result.leftovers = [str(p) for p in (root / "snapshots").rglob(".*.part")]
    progress("check done", len(records), len(records))
    return result


# -- one archive writer at a time ------------------------------------------------------------
LOCK = ".archive.lock"
LOCK_WAIT_SECONDS = 30.0


class ArchiveBusy(Exception):
    """Another run (another process, or another window of the app) is writing to
    the archive folder."""


def _try_lock(fh) -> bool:
    """An exclusive, non-blocking lock on the open lock file. The system lets it go
    when the file is closed or the process ends (also after a crash): a stale
    lock file never blocks anything."""
    fh.seek(0)
    try:
        if sys.platform == "win32":
            import msvcrt

            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return False
    return True


def _unlock(fh) -> None:
    try:
        fh.seek(0)
        if sys.platform == "win32":
            import msvcrt

            msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
    except OSError:
        pass


@contextmanager
def archive_lock(root, wait: float = LOCK_WAIT_SECONDS, sleep: Callable = time.sleep):
    """Holds <archive>/.archive.lock while files are written to (or restored from)
    the archive: the automatic archiving after a download (in the download
    process), Archive historical market data, Delete selected... and Restore (in
    the window's process) never run at the same time, even from two copies of the
    app. Within one app they are already apart (the download holds the WorkGate's
    shared side, the others scheduler.locked); this also covers separate processes.
    Waits up to `wait` seconds, then raises ArchiveBusy. Creates the archive folder."""
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    fh = open(root / LOCK, "a+b")
    try:
        deadline = time.monotonic() + max(0.0, wait)
        while not _try_lock(fh):
            if time.monotonic() >= deadline:
                raise ArchiveBusy(f"the archive folder {root} is in use by another run"
                                  " (another download, archive or restore); try again later")
            sleep(0.2)
        try:
            yield
        finally:
            _unlock(fh)
    finally:
        fh.close()


# -- moving raw downloads out of the data folder (retention, Delete selected...) ------------
# Product owner decision of 20 Dec 2026 ("Archivar en vez de borrar"): the raw downloads
# older than keep_snapshots_days ("Archive raw downloads after", every house) and the raw
# files of the downloads deleted in Database management are moved to the archive with
# archive_file (verified copy, manifest) instead of being deleted. If the archive cannot
# take a file the original stays where it is: nothing is ever deleted instead.

STATUS = "archive-status.json"          # in the data folder: last runs, for Maintenance
# Per run of the automatic archiving (after each download): at most this many files
# and, once one file is done, no new file after this many seconds; the rest (oldest
# first) waits for the next download. A first run after an upgrade with weeks of raw
# downloads therefore never holds a download (and the maintenance tasks waiting on
# it) for long.
RETENTION_MAX_FILES = 500
RETENTION_MAX_SECONDS = 60.0
UNKNOWN_MARKET = "unknown"


def house_markets(conn) -> dict[tuple[str, int], tuple[str, str, str]]:
    """(region, house id) -> (faction, market now, natural market) of every house in
    the history database (houses table; the natural type from the API rulesets).
    Empty when it cannot be read: the files are then recorded with market unknown,
    the archiving never fails for that."""
    out: dict[tuple[str, int], tuple[str, str, str]] = {}
    if conn is None:
        return out
    try:
        rows = conn.execute("SELECT region, house_id, faction, server_type FROM houses"
                            ).fetchall()
        natural: dict[str, dict[int, str]] = {}
        for region, house_id, faction, current in rows:
            if region not in natural:
                natural[region] = homehouse.natural_types(conn, region)
            f = faction or "neutral"
            own = natural[region].get(int(house_id)) or (
                current if current and current != homehouse.OTHER_TYPE
                else markets.DEFAULT_TYPE)
            out[(str(region), int(house_id))] = (f, markets.key(current or own, f),
                                                 markets.key(own, f))
    except Exception as exc:  # noqa: BLE001 - a market is a label, never a reason to stop
        log.warning("Archive: the markets of the houses could not be read (%s); they are"
                    " recorded as unknown", exc)
        return {}
    return out


def _raw_item(data_dir: Path, path: Path, region: str, day: str, m, houses) -> RawFile:
    house_id = int(m.group(3))
    faction, market, natural = houses.get((region, house_id),
                                          ("", UNKNOWN_MARKET, UNKNOWN_MARKET))
    return RawFile(str(path), path.relative_to(data_dir).as_posix(), region, house_id,
                   faction, market, natural, day, f"{m.group(1)}:{m.group(2)}",
                   path.stat().st_size)


def retention_candidates(data_dir, keep_days: int, now: datetime,
                         houses: dict | None = None) -> tuple[list[RawFile], list[Path]]:
    """The raw downloads the automatic archiving would move, oldest first, and the
    day folders they are in. By age only (every region and house): the day folders
    snapshots/<region>/<YYYY-MM-DD> before now - keep_days (UTC day, as before),
    never today's. Only finished downloads (<HHMM>_house_<id>.json.gz): a .tmp being
    written, a .part, anything else, links and junctions are never touched."""
    data_dir = Path(data_dir)
    if keep_days <= 0:
        return [], []
    houses = houses or {}
    cutoff = (now - timedelta(days=keep_days)).strftime("%Y-%m-%d")
    today = now.strftime("%Y-%m-%d")
    files: list[RawFile] = []
    days: list[Path] = []
    top = data_dir / "snapshots"
    if not top.is_dir() or _is_link(top):
        return files, days
    for region_dir in sorted(top.iterdir()):
        if _is_link(region_dir) or not region_dir.is_dir():
            continue
        for day_dir in sorted(region_dir.iterdir()):
            name = day_dir.name
            if not _DAY.match(name) or name >= cutoff or name >= today \
                    or _is_link(day_dir) or not day_dir.is_dir():
                continue
            days.append(day_dir)
            for path in sorted(day_dir.iterdir()):
                m = _NAME.match(path.name)
                if not m or _is_link(path) or not path.is_file():
                    continue
                try:
                    files.append(_raw_item(data_dir, path, region_dir.name, name, m, houses))
                except OSError:
                    continue
    files.sort(key=lambda f: (f.day, f.time, f.region, f.house_id))
    return files, days


@dataclass
class MoveResult:
    """What one run of the automatic archiving (or of Delete selected...) did."""
    source: str                     # retention | delete_downloads
    at: str = ""
    archive_root: str = ""
    keep_days: int = 0
    eligible: int = 0               # files that should leave the data folder
    archived: int = 0
    duplicates: int = 0             # already in the archive with the same content
    bytes: int = 0
    kept: list[FileOutcome] = field(default_factory=list)   # stayed in the data folder
    remaining: int = 0              # not tried in this run (per-run cap): next run
    removed_dirs: int = 0           # empty day folders removed
    missing: int = 0                # (delete) no raw file on disk
    stopped: str = ""               # the run stopped (no space): the rest stays
    problem: str = ""               # nothing moved: invalid archive folder, in use...

    @property
    def moved(self) -> int:
        return self.archived + self.duplicates

    @property
    def left_in_place(self) -> int:
        """Files that should have left the data folder and are still there."""
        return self.eligible - self.moved

    def text(self) -> str:
        parts = []
        if self.moved:
            parts.append(f"{self.moved:,} raw download(s) moved to the archive"
                         f" {self.archive_root} ({_mb(self.bytes)} copied"
                         + (f"; {self.duplicates:,} were already there" if self.duplicates
                            else "") + ").")
        if self.problem:
            parts.append(f"Nothing was moved: {self.problem}.")
        if self.stopped:
            parts.append(f"Stopped: {self.stopped}.")
        if self.kept:
            parts.append(f"{len(self.kept):,} stayed in the data folder: "
                         + "; ".join(f"{Path(k.path).name}: {k.message}" for k in self.kept[:3])
                         + (" ..." if len(self.kept) > 3 else "") + ".")
        if self.remaining:
            parts.append(f"{self.remaining:,} more are moved after the next download(s).")
        if self.left_in_place and (self.problem or self.stopped or self.kept):
            parts.append(f"{self.left_in_place:,} raw download(s) are still in the data"
                         " folder; nothing was deleted.")
        if not parts:
            parts.append("Nothing to move.")
        return " ".join(parts)

    def to_dict(self) -> dict:
        return {"source": self.source, "at": self.at, "archive_root": self.archive_root,
                "keep_days": self.keep_days, "eligible": self.eligible,
                "archived": self.archived, "duplicates": self.duplicates,
                "bytes": self.bytes, "kept": len(self.kept),
                "kept_files": [{"path": k.path, "message": k.message} for k in self.kept[:20]],
                "remaining": self.remaining, "removed_dirs": self.removed_dirs,
                "missing": self.missing, "stopped": self.stopped, "problem": self.problem,
                "text": self.text()}


def _backup_due(root: Path, hours: float = 24) -> bool:
    """The manifest backup after an automatic run: at most once a day (it reads and
    copies the whole manifest, which grows with every archived file)."""
    try:
        age = time.time() - (root / MANIFEST_BACKUP).stat().st_mtime
    except OSError:
        return True
    return age >= hours * 3600


class _LazyManifest(dict):
    """The manifest's records, read only when first needed (archive_file looks into
    it only for a file already in the archive)."""

    def __init__(self, root: Path):
        super().__init__()
        self._root = root
        self._loaded = False

    def _load(self) -> None:
        if not self._loaded:
            self._loaded = True
            for r in read_manifest(self._root):
                self.setdefault((r.get("file", ""), r.get("sha256", "")), r)

    def __contains__(self, key) -> bool:
        self._load()
        return super().__contains__(key)


def move_to_archive(data_dir, root, items: list[RawFile], result: MoveResult,
                    reason: str, wait: float = LOCK_WAIT_SECONDS,
                    max_files: int | None = None, max_seconds: float | None = None,
                    clock: Callable[[], float] = time.monotonic,
                    progress: Callable | None = None) -> MoveResult:
    """Moves `items` (raw files of the data folder) to the archive `root` with
    archive_file, in order, under archive_lock. Never deletes a file that is not
    archived and checked: with an invalid archive folder (archive_root_problem),
    the archive in use, no space or any copy error the originals stay where they
    are (logged, and in `result`). Stops taking new files after `max_files` files
    or `max_seconds` (at least one file per run); the rest is result.remaining."""
    progress = progress or (lambda *_a: None)
    data_dir, root = Path(data_dir), Path(root)
    result.archive_root = str(root)
    result.eligible += len(items)
    if not items:
        return result
    result.problem = archive_root_problem(data_dir, root)
    if result.problem:
        log.warning("Raw downloads not archived (they stay in the data folder): %s",
                    result.problem)
        return result
    try:
        with archive_lock(root, wait):
            _write_readme(root)
            known = _LazyManifest(root)
            started = clock()
            for n, item in enumerate(items):
                if n and ((max_files is not None and n >= max_files)
                          or (max_seconds is not None and clock() - started >= max_seconds)):
                    result.remaining = len(items) - n
                    break
                progress(f"archiving {item.rel}", n, len(items))
                try:
                    outcome = archive_file(item, root, known, reason=reason)
                except ArchiveStop as exc:
                    result.stopped = str(exc)
                    log.warning("Archiving raw downloads stopped, the rest stays in the data"
                                " folder: %s", exc)
                    break
                if outcome.status == "archived":
                    result.archived += 1
                    result.bytes += item.bytes
                elif outcome.status == "duplicate":
                    result.duplicates += 1
                else:
                    result.kept.append(outcome)
                    log.warning("Not archived, kept in the data folder: %s: %s", item.path,
                                outcome.message)
            if result.moved and (result.source != "retention" or _backup_due(root)):
                backup_manifest(root)
    except ArchiveBusy as exc:
        result.problem = str(exc)
        log.warning("Raw downloads not archived this time: %s", exc)
    except OSError as exc:
        result.problem = f"the archive folder cannot be written ({exc})"
        log.warning("Raw downloads not archived (they stay in the data folder): %s", exc)
    return result


def _remove_empty(day_dirs: list[Path]) -> int:
    """os.rmdir of the day folders that are empty now (never anything with a file)."""
    removed = 0
    for day in day_dirs:
        try:
            if any(day.iterdir()):
                continue
            os.rmdir(day)
            removed += 1
        except OSError:
            continue
    return removed


def archive_old_downloads(data_dir, root, keep_days: int, now: datetime,
                          houses: dict | None = None,
                          max_files: int | None = RETENTION_MAX_FILES,
                          max_seconds: float | None = RETENTION_MAX_SECONDS,
                          clock: Callable[[], float] = time.monotonic) -> MoveResult:
    """The automatic retention ("Archive raw downloads after", keep_snapshots_days):
    run by the download process at the end of each download, after its raw files
    were renamed to their final names. Moves the raw downloads of every house older
    than `keep_days` (retention_candidates) to the archive `root`, oldest first,
    within the per-run cap; then removes the old day folders that are empty. Does
    not wait for the archive lock: when another run holds it, this run moves nothing
    and the next download tries again. 0 days keeps everything in the data folder.
    The outcome is written to <data>/archive-status.json (Maintenance shows it)."""
    data_dir = Path(data_dir)
    result = MoveResult("retention", at=now.isoformat(timespec="seconds"),
                        archive_root=str(root), keep_days=max(0, keep_days))
    if keep_days <= 0:
        return result
    items, days = retention_candidates(data_dir, keep_days, now, houses)
    move_to_archive(data_dir, root, items, result,
                    reason=f"older than {keep_days} day(s) (Archive raw downloads after)",
                    wait=0, max_files=max_files, max_seconds=max_seconds, clock=clock)
    result.removed_dirs = _remove_empty(days)
    if result.moved or result.kept or result.problem or result.stopped or result.remaining:
        log.info("Automatic archiving of raw downloads: %s", result.text())
    write_status(data_dir, result)
    return result


def raw_items(data_dir, scans: list[tuple[str, int, int]],
              houses: dict | None = None) -> tuple[list[RawFile], int]:
    """The raw files on disk of (region, house_id, taken_at) downloads, and how many
    have none."""
    from .history import raw_file

    data_dir = Path(data_dir)
    houses = houses or {}
    out: list[RawFile] = []
    missing = 0
    for region, house_id, taken_at in scans:
        path = raw_file(data_dir, region, int(house_id), int(taken_at))
        m = _NAME.match(path.name)
        if m is None or _is_link(path) or not path.is_file():
            missing += 1
            continue
        try:
            out.append(_raw_item(data_dir, path, region, path.parent.name, m, houses))
        except OSError:
            missing += 1
    return out, missing


# -- status for Maintenance --------------------------------------------------------------------
def write_status(data_dir, result: MoveResult) -> None:
    """Keeps the last outcome of each source in <data>/archive-status.json (through a
    temporary file and an atomic replace). Never raises."""
    path = Path(data_dir) / STATUS
    try:
        doc = read_status(data_dir)
        doc[result.source] = result.to_dict()
        tmp = path.with_name(f".{STATUS}.{os.getpid()}.part")
        tmp.write_text(json.dumps(doc, indent=1, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)
    except OSError as exc:
        log.warning("Could not write %s: %s", path, exc)


def read_status(data_dir) -> dict:
    try:
        doc = json.loads((Path(data_dir) / STATUS).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return doc if isinstance(doc, dict) else {}


def status_text(data_dir) -> str:
    """One or two lines for Maintenance: the last automatic archiving and, when it
    left files in place, the last Delete selected... ("" before the first run)."""
    doc = read_status(data_dir)
    lines = []
    last = doc.get("retention")
    if isinstance(last, dict) and last.get("at"):
        lines.append(f"Automatic archiving (raw downloads older than {last.get('keep_days')}"
                     f" day(s)), last run {str(last.get('at'))[:16].replace('T', ' ')} UTC:"
                     f" {last.get('text', '')}")
    deleted = doc.get("delete_downloads")
    if isinstance(deleted, dict) and (deleted.get("kept") or deleted.get("problem")
                                      or deleted.get("stopped")):
        lines.append(f"Last Delete selected... ({str(deleted.get('at'))[:16].replace('T', ' ')}"
                     f" UTC): {deleted.get('text', '')}")
    return "\n".join(lines)
