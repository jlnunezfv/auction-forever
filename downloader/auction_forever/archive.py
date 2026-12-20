"""Archive of historical market data: the raw API downloads (.json.gz) of the
auction houses that are not yours, moved to an archive folder without ever
losing one.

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
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from . import homehouse, markets

log = logging.getLogger(__name__)

MANIFEST = "manifest.jsonl"
README = "README.txt"
MANIFEST_VERSION = 1
# Free space left on the destination drive after archiving, whatever happens.
RESERVE_BYTES = 64 * 1024 * 1024
CHUNK = 1024 * 1024

_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_NAME = re.compile(r"^(\d{2})(\d{2})_house_(\d+)\.json\.gz$")


def archive_folder(data_dir: Path, configured: str = "") -> Path:
    """The archive folder: the setting archive_dir, else <data>/archive/market-data."""
    return Path(configured) if configured else Path(data_dir) / "archive" / "market-data"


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
            if not day_dir.is_dir() or not _DAY.match(day_dir.name):
                continue
            for path in sorted(day_dir.iterdir()):
                m = _NAME.match(path.name)
                if not m or int(m.group(3)) not in houses or not path.is_file() \
                        or path.is_symlink():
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
    preview.free = free_bytes(root)
    if files:
        same_drive = _device(root) is not None and _device(root) == _device(data_dir)
        # on the same drive each original is removed after its copy: only the largest
        # file needs room at a time; on another drive, all of them
        biggest = max(f.bytes for f in files)
        preview.needed = (biggest if same_drive else preview.total_bytes) + RESERVE_BYTES
    return preview


# -- the manifest --------------------------------------------------------------------------
def read_manifest(root) -> list[dict]:
    """Every record of manifest.jsonl (a damaged line, e.g. cut by a power cut, is skipped)."""
    path = Path(root) / MANIFEST
    out: list[dict] = []
    if not path.is_file():
        return out
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
            except ValueError:
                log.warning("Damaged line in %s skipped", path)
                continue
            if isinstance(record, dict):
                out.append(record)
    return out


def _append_manifest(root: Path, record: dict) -> None:
    path = root / MANIFEST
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


README_TEXT = """Auction Forever: archive of historical market data
====================================================

This folder holds raw API downloads (.json.gz) moved out of the data folder by
Maintenance > Archive historical market data. Nothing in it is ever deleted or
replaced by the app.

  snapshots/<region>/<YYYY-MM-DD>/<HHMM>_house_<id>.json.gz
      the raw download of auction house <id> taken at that UTC day and time,
      byte for byte as it was in the data folder.
  manifest.jsonl
      one JSON record per archived file (append-only): region, market, auction
      house, faction, date and time, original location (source), where to put
      it back (restore_to, relative to the data folder), archive date, size and
      sha256 of the content.

A name with a suffix ~<12 hex digits> is a second, different file that had the
same name as one already archived (both are kept; restore_to says the original
name).

How to recover the files
------------------------
Automatically: the function auction_forever.archive.restore(archive_root,
data_dir, filter) copies the files back (it never overwrites a file and checks
the sha256 of every copy).

By hand: copy a file back to <data folder>/snapshots/<region>/<YYYY-MM-DD>/,
keeping its name (without a ~suffix: use the name in restore_to of its manifest
record). Check it with any sha256 tool (for example `certutil -hashfile <file>
SHA256` on Windows or `sha256sum <file>`): it must equal the sha256 of its
record.

Note: raw downloads in the data folder older than the setting "Delete raw
downloads after" (keep_snapshots_days) are deleted again after the next
download. Set it to "keep all" (0) before putting old files back.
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
    tmp.unlink(missing_ok=True)


# -- archiving ------------------------------------------------------------------------------
class ArchiveStop(Exception):
    """Stops the whole run (e.g. not enough free space): the rest stays in place."""


@dataclass
class FileOutcome:
    path: str
    status: str          # archived | duplicate | kept (copy failed or not removable)
    target: str = ""
    message: str = ""


def _record(item: RawFile, target_rel: str, sha: str, root: Path, note: str = "") -> dict:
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
        tmp.unlink(missing_ok=True)


def archive_file(item: RawFile, root: Path, known: dict[tuple[str, str], dict],
                 reserve: int = RESERVE_BYTES) -> FileOutcome:
    """Archives one raw file (see the module text). `known` maps (file, sha256)
    of the manifest to its record and is updated. Raises ArchiveStop when the
    destination has not enough free space; any other problem keeps the original
    and is returned as status 'kept'."""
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
        if (rel, sha) not in known:
            note = "" if status == "archived" else \
                "identical file already in the archive (not copied again)"
            record = _record(item, rel, sha, root, note)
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
                        progress: Callable | None = None) -> ArchiveResult:
    """Archives exactly the files `preview` listed, only when `confirmed` and when
    the data still matches the preview. Never touches the database. Run it alone
    (scheduler.locked)."""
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
    snapshots = (Path(preview.data_dir) / "snapshots").resolve()
    if root.resolve() == snapshots or snapshots in root.resolve().parents:
        result.refused = "the archive folder cannot be inside the raw downloads folder."
        return result
    try:
        root.mkdir(parents=True, exist_ok=True)
        _write_readme(root)
    except OSError as exc:
        result.refused = f"the archive folder cannot be written ({exc})."
        return result
    known = {(r.get("file", ""), r.get("sha256", "")): r for r in read_manifest(root)}
    total = len(preview.files)
    for n, item in enumerate(preview.files):
        progress(f"archiving {item.rel}", n, total)
        try:
            outcome = archive_file(item, root, known)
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
    progress("archive done", total, total)
    log.info(result.text(str(root)))
    return result


# -- restoring ------------------------------------------------------------------------------
@dataclass
class RestoreResult:
    restored: list[str] = field(default_factory=list)      # data-folder paths written
    present: list[str] = field(default_factory=list)       # already there, same sha256
    conflicts: list[str] = field(default_factory=list)     # another file there: not replaced
    damaged: list[str] = field(default_factory=list)       # archive file missing or wrong sha
    failed: list[str] = field(default_factory=list)        # copy failed (disk full, rights...)

    def text(self) -> str:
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


def restore(archive_root, data_dir, filter=None, progress: Callable | None = None) -> RestoreResult:
    """Copies archived files back to <data_dir>/<restore_to> (the archive keeps
    them). `filter`: None (everything), a function record -> bool, or a dict with
    any of region, house_id, house_ids, from_date, to_date (YYYY-MM-DD). Never
    overwrites a file; every copy is checked against the manifest's sha256."""
    progress = progress or (lambda *_a: None)
    root, data_dir = Path(archive_root), Path(data_dir)
    result = RestoreResult()
    seen = set()
    records = [r for r in read_manifest(root) if _matches(r, filter)]
    for n, record in enumerate(records):
        key = (record.get("file"), record.get("sha256"))
        if key in seen:
            continue
        seen.add(key)
        progress(f"restoring {record.get('restore_to')}", n, len(records))
        rel_src, rel_dst, sha = record.get("file"), record.get("restore_to"), record.get("sha256")
        if not rel_src or not rel_dst or not sha or Path(rel_dst).is_absolute() \
                or ".." in Path(rel_dst).parts or ".." in Path(rel_src).parts:
            result.damaged.append(str(rel_src))
            continue
        source, target = root / rel_src, data_dir / rel_dst
        if target.exists():
            try:
                same = sha256_of(target) == sha
            except OSError:
                same = False
            (result.present if same else result.conflicts).append(str(target))
            continue
        try:
            if sha256_of(source) != sha:
                result.damaged.append(str(source))
                continue
        except OSError:
            result.damaged.append(str(source))
            continue
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            _copy_verified(source, target, sha)
        except FileExistsError:
            result.conflicts.append(str(target))
            continue
        except OSError as exc:
            log.warning("Could not restore %s: %s", source, exc)
            result.failed.append(str(source))
            continue
        result.restored.append(str(target))
    return result
