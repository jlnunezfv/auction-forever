"""PO review of 20 Dec 2026 ("Archivar en vez de borrar"), Delete selected... and the
automatic retention under failure: a raw file is archived and verified BEFORE the rows
of its download are removed; a failure keeps the rows and the file; interrupted runs
resume from the manifest and the status files without duplicating, overwriting or
losing anything. Everything runs in temporary folders."""

import errno
import json
import os
import stat
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from auction_forever import archive, storage
from auction_forever.downloader import House
from auction_forever.history import HistoryDB, raw_file
from auction_forever.scheduler import Scheduler

T0 = datetime(2026, 11, 29, 10, 5, tzinfo=timezone.utc)
NOW = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
HOUSES = [("eu", House(110, "Alliance AH", "alliance", 2), "pve"),
          ("eu", House(114, "Horde AH", "horde", 2), "pvp"),
          ("us", House(3, "US Alliance AH", "alliance", 2), "pve")]


def _auction(n):
    return {"id": n, "item": {"id": 2589}, "quantity": 1, "time_left": "LONG",
            "buyout": 500 + n}


def _setup(tmp_path, hours=2):
    """history.db with `hours` scans of three houses (two regions, three markets) and
    a raw file with its own content for each scan. Returns (db_path, root, scans) with
    scans = [(id, region, house_id, taken_at, path)] oldest first."""
    db_path = tmp_path / "history.db"
    db = HistoryDB(db_path)
    for region, house, server_type in HOUSES:
        db.conn.execute("INSERT OR REPLACE INTO houses VALUES (?, ?, ?, ?, ?)",
                        (region, house.id, house.name, house.faction, server_type))
    db.conn.commit()
    n = 0
    for h in range(hours):
        for region, house, _t in HOUSES:
            n += 1
            assert db.record(region, house, [_auction(n)], T0 + timedelta(hours=h))
    rows = db.conn.execute("SELECT id, region, house_id, taken_at FROM snapshots"
                           " ORDER BY taken_at, region, house_id").fetchall()
    db.close()
    scans = []
    for sid, region, house_id, taken_at in rows:
        path = raw_file(tmp_path, region, house_id, taken_at)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(f"raw download {sid} {region} {house_id}".encode() * 20)
        scans.append((sid, region, house_id, taken_at, path))
    return db_path, tmp_path / "archive" / "market-data", scans


def _ids_in_db(db_path):
    db = HistoryDB(db_path)
    try:
        return {r[0] for r in db.conn.execute("SELECT id FROM snapshots")}
    finally:
        db.close()


def _delete(tmp_path, db_path, root, ids, preview=None):
    return Scheduler(lambda: None, 15).delete_downloads(db_path, ids, tmp_path,
                                                        archive_root=root, preview=preview)


def _preview(tmp_path, db_path, root, ids):
    return Scheduler(lambda: None, 15).preview_delete_downloads(db_path, ids, tmp_path, root)


def _records_for(root, rel):
    return [r for r in archive.read_manifest(root) if r["restore_to"] == rel]


def _rel(tmp_path, path):
    return path.relative_to(tmp_path).as_posix()


# -- preview --------------------------------------------------------------------------------
def test_preview_shows_available_missing_archived_and_damaged_across_regions(tmp_path):
    db_path, root, scans = _setup(tmp_path)
    available, missing, archived, damaged = scans[0], scans[1], scans[2], scans[3]
    missing[4].unlink()
    for scan in (archived, damaged):     # archived earlier (by the retention, say)
        item = archive._raw_item(tmp_path, scan[4], scan[1], scan[4].parent.name,
                                 archive._NAME.match(scan[4].name), {})
        root.mkdir(parents=True, exist_ok=True)
        assert archive.archive_file(item, root, {}).status == "archived"
    (root / _rel(tmp_path, damaged[4])).write_bytes(b"bit rot")
    preview = _preview(tmp_path, db_path, root, [s[0] for s in scans] + [999999])
    states = {s.scan_id: s.state for s in preview.scans}
    assert states[available[0]] == "available"
    assert states[missing[0]] == "missing"
    assert states[archived[0]] == "archived"
    assert states[damaged[0]] == "damaged"
    assert preview.not_found == 1 and not preview.problem
    text = preview.text()
    # the real scope: every region and market of the selection, each state counted
    assert "eu pve_horde" in text and "eu pve_alliance" in text and "us pve_alliance" in text
    assert "already in the archive" in text and "missing" in text and "NOT deleted" in text
    # files and database records are told apart
    assert "does NOT rebuild these database records" in text


# -- the order: archive and verify, then the rows ------------------------------------------
def test_each_raw_file_is_archived_and_verified_before_its_rows_are_deleted(tmp_path):
    db_path, root, scans = _setup(tmp_path)
    contents = {s[0]: s[4].read_bytes() for s in scans}
    rels = {s[0]: _rel(tmp_path, s[4]) for s in scans}
    preview = _preview(tmp_path, db_path, root, [s[0] for s in scans])
    checked = []

    def delete_rows(ids):
        for sid in ids:   # at the moment its rows go: the file is in the archive, recorded
            record = _records_for(root, rels[sid])
            assert record and (root / record[0]["file"]).read_bytes() == contents[sid]
            assert archive.sha256_of(root / record[0]["file"]) == record[0]["sha256"]
            assert not (tmp_path / rels[sid]).exists()
            checked.append(sid)

    result = archive.delete_downloads(tmp_path, root, preview, delete_rows, chunk=2)
    assert sorted(checked) == sorted(contents) == sorted(result.deleted)
    assert result.archived == len(scans) and not result.kept
    assert all("deleted" in r["reason"] for r in archive.read_manifest(root))
    assert archive.pending_delete(tmp_path) == []
    assert archive.verify(root).clean


def test_multi_selection_with_a_failure_on_a_middle_file(tmp_path, monkeypatch):
    db_path, root, scans = _setup(tmp_path)
    middle = scans[len(scans) // 2]
    real = archive._copy_verified

    def broken(source, target, sha):
        if Path(source) == middle[4]:
            raise OSError(errno.EIO, "Input/output error")
        return real(source, target, sha)

    monkeypatch.setattr(archive, "_copy_verified", broken)
    deleted, result = _delete(tmp_path, db_path, root, [s[0] for s in scans])
    assert deleted == len(scans) - 1
    assert [k[0] for k in result.kept] == [middle[0]] and "copy failed" in result.kept[0][2]
    assert _ids_in_db(db_path) == {middle[0]}           # only the failed scan keeps its rows
    assert middle[4].exists()                           # and its file
    assert not any(s[4].exists() for s in scans if s is not middle)
    assert "NOT deleted" in result.text()
    assert "Delete selected" in archive.status_text(tmp_path)


# -- failures: nothing is deleted for the download concerned ------------------------------
def test_disk_full_before_the_copy_keeps_rows_and_files(tmp_path, monkeypatch):
    db_path, root, scans = _setup(tmp_path)
    monkeypatch.setattr(archive, "free_bytes", lambda _f: 1024)
    deleted, result = _delete(tmp_path, db_path, root, [s[0] for s in scans])
    assert deleted == 0 and result.stopped and "free space" in result.stopped
    assert len(result.kept) == len(scans)
    assert _ids_in_db(db_path) == {s[0] for s in scans}
    assert all(s[4].exists() for s in scans)


def test_disk_full_during_the_copy_keeps_rows_and_files(tmp_path, monkeypatch):
    db_path, root, scans = _setup(tmp_path, hours=1)
    real_fsync = os.fsync

    def full(fd):
        if stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError(errno.ENOSPC, "No space left on device")
        return real_fsync(fd)

    monkeypatch.setattr(archive.os, "fsync", full)
    deleted, result = _delete(tmp_path, db_path, root, [scans[0][0]])
    assert deleted == 0 and "No space" in result.kept[0][2]
    assert scans[0][4].exists() and scans[0][0] in _ids_in_db(db_path)
    assert not list(root.rglob("*.part")) and not list(root.rglob("*.json.gz"))


def test_permission_failure_on_the_archive_keeps_rows_and_files(tmp_path, monkeypatch):
    db_path, root, scans = _setup(tmp_path, hours=1)

    def denied(source, target, sha):
        raise PermissionError(errno.EACCES, "Permission denied", str(target))

    monkeypatch.setattr(archive, "_copy_verified", denied)
    deleted, result = _delete(tmp_path, db_path, root, [s[0] for s in scans])
    assert deleted == 0 and all("Permission denied" in k[2] for k in result.kept)
    assert all(s[4].exists() for s in scans) and len(_ids_in_db(db_path)) == len(scans)


def test_permission_failure_on_the_original_after_a_checked_copy(tmp_path, monkeypatch):
    """The copy is in the archive, checked and recorded: the rows may go; the original
    that could not be removed stays and is recognised later (no second copy)."""
    db_path, root, scans = _setup(tmp_path, hours=1)
    target = scans[0]
    real_unlink = Path.unlink

    def no_unlink(self, *a, **k):
        if self == target[4]:
            raise PermissionError(errno.EACCES, "Permission denied")
        return real_unlink(self, *a, **k)

    monkeypatch.setattr(archive.Path, "unlink", no_unlink)
    deleted, result = _delete(tmp_path, db_path, root, [target[0]])
    assert deleted == 1 and target[4].exists()
    # counted apart: archived and checked, but the original is still in the data folder
    assert result.archived == 0 and result.left_in_data == 1 and result.bytes == 0
    assert "still in the data folder" in result.text() and "moved to" not in result.text()
    assert target[0] not in _ids_in_db(db_path)
    logged = archive.read_deleted_log(tmp_path)
    assert [(e["scan_id"], e["state"]) for e in logged] == [(target[0],
                                                             "archived_original_kept")]
    monkeypatch.undo()
    later = storage.prune_snapshots(tmp_path, 3, NOW, root)
    assert later.duplicates >= 1 and not target[4].exists()
    assert len(_records_for(root, _rel(tmp_path, target[4]))) == 1


def test_archive_drive_missing_refuses_everything(tmp_path):
    db_path, root, scans = _setup(tmp_path, hours=1)
    usb = tmp_path.parent / f"{tmp_path.name}-usb" / "archive"     # its drive is not there
    preview = _preview(tmp_path, db_path, usb, [s[0] for s in scans])
    assert "not available" in preview.problem and "Nothing can be deleted" in preview.text()
    deleted, result = _delete(tmp_path, db_path, usb, [s[0] for s in scans])
    assert deleted == 0 and "not available" in result.refused
    assert all(s[4].exists() for s in scans) and len(_ids_in_db(db_path)) == len(scans)
    assert not usb.parent.exists()                  # nothing created in its place
    # the automatic retention also leaves everything in place
    moved = storage.prune_snapshots(tmp_path, 3, NOW, usb)
    assert moved.moved == 0 and "not available" in moved.problem
    assert all(s[4].exists() for s in scans)


def test_archive_drive_not_mounted_is_not_replaced_by_its_empty_mount_point(tmp_path):
    db_path, _root, scans = _setup(tmp_path)
    mount = tmp_path.parent / f"{tmp_path.name}-mnt"
    root = mount / "archive"
    mount.mkdir()
    deleted, _r = _delete(tmp_path, db_path, root, [scans[0][0]])
    assert deleted == 1 and (root / archive.MANIFEST).is_file()
    os.rename(mount, tmp_path.parent / f"{tmp_path.name}-unplugged")   # drive unplugged
    mount.mkdir()                                                       # empty mount point
    deleted, result = _delete(tmp_path, db_path, root, [scans[1][0]])
    assert deleted == 0 and "was used before" in result.refused
    assert scans[1][4].exists() and not root.exists()
    moved = storage.prune_snapshots(tmp_path, 3, NOW, root)
    assert moved.moved == 0 and "was used before" in moved.problem and not root.exists()


def test_corrupted_copy_keeps_rows_and_file(tmp_path, monkeypatch):
    db_path, root, scans = _setup(tmp_path, hours=1)
    real = archive.sha256_of

    def bad_copy(path):
        return "0" * 64 if Path(path).name.endswith(".part") else real(path)

    monkeypatch.setattr(archive, "sha256_of", bad_copy)
    deleted, result = _delete(tmp_path, db_path, root, [scans[0][0]])
    assert deleted == 0 and "does not match" in result.kept[0][2]
    assert scans[0][4].exists() and scans[0][0] in _ids_in_db(db_path)
    assert not list(root.rglob("*.json.gz*"))


def test_unreadable_original_keeps_rows_and_file(tmp_path, monkeypatch):
    db_path, root, scans = _setup(tmp_path, hours=1)
    real = archive.sha256_of

    def unreadable(path):
        if Path(path) == scans[0][4]:
            raise OSError(errno.EIO, "Input/output error")
        return real(path)

    monkeypatch.setattr(archive, "sha256_of", unreadable)
    deleted, result = _delete(tmp_path, db_path, root, [scans[0][0]])
    assert deleted == 0 and "cannot read the original" in result.kept[0][2]
    assert scans[0][4].exists() and scans[0][0] in _ids_in_db(db_path)


def test_damaged_archived_copy_without_original_keeps_the_rows(tmp_path):
    db_path, root, scans = _setup(tmp_path, hours=1)
    target = scans[0]
    storage.prune_snapshots(tmp_path, 3, NOW, root)       # archived by the retention
    assert not target[4].exists()
    (root / _rel(tmp_path, target[4])).write_bytes(b"bit rot")
    deleted, result = _delete(tmp_path, db_path, root, [target[0]])
    assert deleted == 0 and "damaged" in result.kept[0][2]
    assert target[0] in _ids_in_db(db_path)


def test_file_modified_during_the_operation(tmp_path, monkeypatch):
    db_path, root, scans = _setup(tmp_path, hours=1)
    target = scans[0]
    real = archive._copy_verified

    def writer_meanwhile(source, dest, sha):
        real(source, dest, sha)
        with open(source, "ab") as fh:               # someone writes to it meanwhile
            fh.write(b" more")
        st = os.stat(source)
        os.utime(source, ns=(st.st_atime_ns, st.st_mtime_ns + 10**9))

    monkeypatch.setattr(archive, "_copy_verified", writer_meanwhile)
    deleted, result = _delete(tmp_path, db_path, root, [target[0]])
    assert deleted == 0 and "changed while it was copied" in result.kept[0][2]
    assert target[4].read_bytes().endswith(b" more") and target[0] in _ids_in_db(db_path)
    monkeypatch.undo()
    # the next try archives the new content under its own name; both copies are kept
    deleted, result = _delete(tmp_path, db_path, root, [target[0]])
    assert deleted == 1 and not target[4].exists()
    records = _records_for(root, _rel(tmp_path, target[4]))
    assert len(records) == 2 and len({r["file"] for r in records}) == 2
    assert archive.verify(root).clean


def test_a_file_changed_between_preview_and_run_is_not_deleted_blindly(tmp_path):
    db_path, root, scans = _setup(tmp_path, hours=1)
    target = scans[0]
    preview = _preview(tmp_path, db_path, root, [target[0]])
    assert preview.scans[0].state == "available"
    os.rename(target[4], tmp_path / "moved-away.json.gz")    # gone, and not archived
    deleted, result = _delete(tmp_path, db_path, root, [target[0]], preview=preview)
    assert deleted == 0 and "disappeared" in result.kept[0][2]
    assert target[0] in _ids_in_db(db_path)


# -- interruptions and restart --------------------------------------------------------------
class Crash(BaseException):
    """A power cut: nothing after it runs."""


def test_interruption_after_the_copy_and_before_the_manifest_record(tmp_path, monkeypatch):
    db_path, root, scans = _setup(tmp_path, hours=1)
    target = scans[0]
    rel = _rel(tmp_path, target[4])

    def crash(_root, _record):
        raise Crash()

    monkeypatch.setattr(archive, "_append_manifest", crash)
    with pytest.raises(Crash):
        _delete(tmp_path, db_path, root, [s[0] for s in scans])
    # copied, not recorded: the original and the rows are untouched, the run is pending
    assert (root / rel).is_file() and target[4].exists()
    assert _records_for(root, rel) == []
    assert _ids_in_db(db_path) == {s[0] for s in scans}
    assert archive.pending_delete(tmp_path) == sorted(s[0] for s in scans)
    assert "interrupted" in archive.status_text(tmp_path)
    monkeypatch.undo()
    # restart: the same selection again (Finish interrupted deletion...)
    deleted, result = _delete(tmp_path, db_path, root, archive.pending_delete(tmp_path))
    assert deleted == len(scans) and result.duplicates == 1 and not result.kept
    assert len(_records_for(root, rel)) == 1 and not target[4].exists()
    assert archive.pending_delete(tmp_path) == [] and _ids_in_db(db_path) == set()
    assert archive.verify(root).clean


def test_interruption_after_the_manifest_and_before_removing_the_original(tmp_path,
                                                                          monkeypatch):
    db_path, root, scans = _setup(tmp_path, hours=1)
    target = scans[0]
    rel = _rel(tmp_path, target[4])
    real_unlink = Path.unlink

    def crash(self, *a, **k):
        if self == target[4]:
            raise Crash()
        return real_unlink(self, *a, **k)

    monkeypatch.setattr(archive.Path, "unlink", crash)
    with pytest.raises(Crash):
        _delete(tmp_path, db_path, root, [s[0] for s in scans])
    assert len(_records_for(root, rel)) == 1 and target[4].exists()
    assert _ids_in_db(db_path) == {s[0] for s in scans}
    monkeypatch.undo()
    deleted, result = _delete(tmp_path, db_path, root, archive.pending_delete(tmp_path))
    assert deleted == len(scans) and result.duplicates == 1
    assert len(_records_for(root, rel)) == 1          # recorded once, never twice
    assert not target[4].exists() and archive.pending_delete(tmp_path) == []
    assert archive.verify(root).clean


def test_interruption_between_archiving_and_the_database(tmp_path, monkeypatch):
    """Files archived, the database change not committed: the rows stay; the rerun
    finds every file already archived and only removes the rows."""
    db_path, root, scans = _setup(tmp_path, hours=1)

    def crash(self, ids, progress=None, recompute=True):
        raise Crash()

    monkeypatch.setattr(HistoryDB, "delete_scans", crash)
    with pytest.raises(Crash):
        _delete(tmp_path, db_path, root, [s[0] for s in scans])
    assert not any(s[4].exists() for s in scans)
    assert _ids_in_db(db_path) == {s[0] for s in scans}
    monkeypatch.undo()
    preview = _preview(tmp_path, db_path, root, archive.pending_delete(tmp_path))
    assert {s.state for s in preview.scans} == {"archived"}
    deleted, result = _delete(tmp_path, db_path, root, preview.ids, preview=preview)
    assert deleted == len(scans) and result.already == len(scans) and result.archived == 0
    assert len(archive.read_manifest(root)) == len(scans)


def test_application_restart_resumes_the_retention_from_the_manifest(tmp_path, monkeypatch):
    db_path, root, scans = _setup(tmp_path)
    real = archive.archive_file
    calls = []

    def crash_on_third(item, *a, **k):
        calls.append(item.rel)
        if len(calls) == 3:
            raise Crash()
        return real(item, *a, **k)

    monkeypatch.setattr(archive, "archive_file", crash_on_third)
    with pytest.raises(Crash):
        storage.prune_snapshots(tmp_path, 3, NOW, root)
    monkeypatch.undo()
    assert len(archive.read_manifest(root)) == 2
    # a new process: state from the manifest and the status file only
    result = storage.prune_snapshots(tmp_path, 3, NOW, root)
    assert result.archived == len(scans) - 2 and not result.kept
    assert len(archive.read_manifest(root)) == len(scans)     # nothing recorded twice
    assert not any(s[4].exists() for s in scans)
    assert archive.read_status(tmp_path)["retention"]["archived"] == len(scans) - 2
    assert archive.verify(root).clean


# -- already archived, name collisions --------------------------------------------------------
def test_file_already_archived(tmp_path):
    db_path, root, scans = _setup(tmp_path, hours=1)
    storage.prune_snapshots(tmp_path, 3, NOW, root)
    before = len(archive.read_manifest(root))
    deleted, result = _delete(tmp_path, db_path, root, [s[0] for s in scans])
    assert deleted == len(scans) and result.already == len(scans) and result.archived == 0
    assert len(archive.read_manifest(root)) == before


def test_name_collision_keeps_both_files(tmp_path):
    db_path, root, scans = _setup(tmp_path, hours=1)
    target = scans[0]
    rel = _rel(tmp_path, target[4])
    other = root / rel                       # another file with that name, already there
    other.parent.mkdir(parents=True)
    other.write_bytes(b"a different download with the same name")
    deleted, result = _delete(tmp_path, db_path, root, [target[0]])
    assert deleted == 1 and result.archived == 1
    assert other.read_bytes() == b"a different download with the same name"
    record = _records_for(root, rel)[0]
    assert "~" in record["file"] and (root / record["file"]).is_file()


# -- restore, then the retention ---------------------------------------------------------------
def test_restore_then_retention_keeps_restored_files_for_the_grace_period(tmp_path):
    db_path, root, scans = _setup(tmp_path, hours=1)
    storage.prune_snapshots(tmp_path, 3, NOW, root)
    restored = archive.restore(root, tmp_path, {"region": "eu"})
    assert len(restored.restored) == 2
    when = datetime.now(timezone.utc)
    soon = storage.prune_snapshots(tmp_path, 3, when + timedelta(hours=2), root)
    assert soon.restored_kept == 2 and soon.moved == 0
    assert all(s[4].exists() for s in scans if s[1] == "eu")
    later = storage.prune_snapshots(
        tmp_path, 3, when + timedelta(days=archive.RESTORED_GRACE_DAYS, hours=1), root)
    assert later.duplicates == 2 and later.archived == 0
    assert not any(s[4].exists() for s in scans)
    assert len(_ids_in_db(db_path)) == len(scans)     # the retention never touches rows


def test_restore_preview_says_files_only(tmp_path):
    db_path, root, scans = _setup(tmp_path, hours=1)
    _delete(tmp_path, db_path, root, [scans[0][0]])
    text = archive.preview_restore(root, tmp_path).text()
    assert "does NOT rebuild historical database records" in text
    archive.restore(root, tmp_path)
    assert scans[0][4].exists() and scans[0][0] not in _ids_in_db(db_path)


# -- same drive, other drive ---------------------------------------------------------------
@pytest.mark.parametrize("other_drive", [False, True])
def test_same_drive_and_other_drive(tmp_path, monkeypatch, other_drive):
    """On another drive a rename between the data folder and the archive is impossible
    (EXDEV): the archive never relies on one (copy, check, then remove)."""
    db_path, root, scans = _setup(tmp_path)
    data_dev, archive_dev = 1, (2 if other_drive else 1)

    def device(folder):
        return archive_dev if root in Path(folder).absolute().parents \
            or Path(folder).absolute() == root else data_dev

    monkeypatch.setattr(archive, "_device", device)
    for name in ("rename", "replace", "link"):
        real = getattr(os, name)

        def guarded(src, dst, *a, _real=real, **k):
            crosses = (root in Path(src).absolute().parents) != \
                (root in Path(dst).absolute().parents)
            if other_drive and crosses:
                raise OSError(errno.EXDEV, "Invalid cross-device link")
            return _real(src, dst, *a, **k)

        monkeypatch.setattr(archive.os, name, guarded)
    half = len(scans) // 2
    deleted, result = _delete(tmp_path, db_path, root, [s[0] for s in scans[:half]])
    assert deleted == half and result.archived == half
    moved = storage.prune_snapshots(tmp_path, 3, NOW, root)
    assert moved.archived == len(scans) - half and not moved.kept
    assert not any(s[4].exists() for s in scans)
    restored = archive.restore(root, tmp_path, {"region": "us"})
    assert len(restored.restored) == 2 and not restored.failed
    assert archive.verify(root).clean


# -- the retention: never the database, queue, leftovers ---------------------------------------
def test_retention_never_changes_the_database(tmp_path):
    db_path, root, scans = _setup(tmp_path)

    def dump():
        db = HistoryDB(db_path)
        try:
            return list(db.conn.iterdump())
        finally:
            db.close()

    before = dump()
    db = HistoryDB(db_path)
    try:
        result = storage.prune_snapshots(tmp_path, 3, NOW, root, db.conn)
    finally:
        db.close()
    assert result.archived == len(scans)
    assert dump() == before


def test_failed_files_do_not_hold_the_front_of_the_queue(tmp_path, monkeypatch):
    db_path, root, scans = _setup(tmp_path)
    stubborn = {scans[0][4], scans[1][4]}
    real = archive._copy_verified

    def broken(source, target, sha):
        if Path(source) in stubborn:
            raise PermissionError(errno.EACCES, "Permission denied")
        return real(source, target, sha)

    monkeypatch.setattr(archive, "_copy_verified", broken)
    first = storage.prune_snapshots(tmp_path, 3, NOW, root, max_files=2)
    assert first.moved == 0 and len(first.kept) == 2
    second = storage.prune_snapshots(tmp_path, 3, NOW + timedelta(hours=1), root, max_files=2)
    assert second.waiting_retry == 2 and second.archived == 2        # the next ones
    status = archive.read_status(tmp_path)["retention"]
    assert len(status["failed_at"]) == 2
    # a day later the stubborn ones are tried again (still failing: retried once a day)
    third = storage.prune_snapshots(tmp_path, 3, NOW + timedelta(hours=26), root)
    assert len(third.kept) == 2 and third.archived == len(scans) - 4
    assert all(p.exists() for p in stubborn)


def test_old_leftover_temporary_files_are_reported_not_deleted(tmp_path):
    db_path, root, scans = _setup(tmp_path, hours=1)
    day = scans[0][4].parent
    leftover = day / "0300_house_110.json.gz.tmp"
    leftover.write_bytes(b"half a download")
    old = (NOW - timedelta(days=5)).timestamp()
    os.utime(leftover, (old, old))
    result = storage.prune_snapshots(tmp_path, 3, NOW, root)
    assert result.stale_temp == [str(leftover)] and leftover.exists()
    assert day.exists()                     # not empty: never removed
    assert "leftover temporary" in archive.status_text(tmp_path)
    assert json.loads((tmp_path / archive.STATUS).read_text())["retention"]["stale_temp"] == 1


def test_keep_zero_disables_the_automatic_archiving(tmp_path):
    db_path, root, scans = _setup(tmp_path)
    assert storage.prune_snapshots(tmp_path, 0, NOW, root) is None
    assert all(s[4].exists() for s in scans) and not root.exists()


def test_pending_deletion_is_not_offered_while_it_runs_and_forgotten_when_done(tmp_path):
    db_path, root, scans = _setup(tmp_path, hours=1)
    seen = []

    def spy(ids):
        seen.append((archive.pending_delete(tmp_path),
                     archive.pending_delete(tmp_path, running=False),
                     archive.status_text(tmp_path)))

    preview = _preview(tmp_path, db_path, root, [scans[0][0]])
    archive.delete_downloads(tmp_path, root, preview, spy)
    listed, offered, text = seen[0]
    assert listed == [scans[0][0]] and offered == [] and "interrupted" not in text
    # a journal left by a run whose rows were already removed: forgotten by the next look
    archive._pending(tmp_path, None, add=[987654])
    assert archive.pending_delete(tmp_path, running=False) == [987654]
    deleted, _result = _delete(tmp_path, db_path, root, [987654])
    assert deleted == 0 and archive.pending_delete(tmp_path) == []
