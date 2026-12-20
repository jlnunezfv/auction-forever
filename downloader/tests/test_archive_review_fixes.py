"""Independent review of PR #162 (PRUNE162_revision.md): P1-1 (the "archive drive not
mounted" protection fails closed and survives a failed read), P2-1 (restore vs
retention), P2-2 (the interrupted-deletion list), P2-3 (empty day folders only under
the lock), P2-4 (unfinished .tmp and links keep their rows), P2-5 (free space before
hashing, totals once), P2-6 (re-checked sha256 of an archived copy), P2-8 (secured but
not removed counted apart, deleted-downloads.jsonl). Everything runs in temp folders."""

import json
import os
from pathlib import Path

import pytest
from test_safe_delete import NOW, _delete, _ids_in_db, _preview, _rel, _setup

from auction_forever import archive, storage
from auction_forever.history import HistoryDB


def _mount(tmp_path):
    mount = tmp_path.parent / f"{tmp_path.name}-mnt"
    mount.mkdir()
    return mount, mount / "archive"


def _unplug(tmp_path, mount):
    gone = tmp_path.parent / f"{tmp_path.name}-unplugged"
    os.rename(mount, gone)
    mount.mkdir()                                             # the empty mount point


# -- P1-1 -------------------------------------------------------------------------------------
def test_a_failed_status_read_never_loses_the_known_archive(tmp_path, monkeypatch):
    """Probe D of the review: one failed read of archive-status.json followed by a
    status write, then the drive is unplugged: still "not available"."""
    db_path, _root, scans = _setup(tmp_path)
    mount, root = _mount(tmp_path)
    deleted, _r = _delete(tmp_path, db_path, root, [scans[0][0]])
    assert deleted == 1 and (root / archive.ARCHIVE_ID).is_file()
    known = json.loads((tmp_path / archive.KNOWN).read_text())
    assert known["archives"][0]["id"] == (root / archive.ARCHIVE_ID).read_text().strip()
    real = Path.read_text
    calls = []

    def flaky(self, *a, **k):
        if self.name == archive.STATUS and not calls:
            calls.append(1)
            raise PermissionError(13, "sharing violation")
        return real(self, *a, **k)

    monkeypatch.setattr(Path, "read_text", flaky)
    archive.write_status(tmp_path, archive.MoveResult("retention", at="x"))
    monkeypatch.undo()
    _unplug(tmp_path, mount)
    assert "was used before" in archive.archive_unavailable(tmp_path, root)
    moved = storage.prune_snapshots(tmp_path, 3, NOW, root)
    assert moved.moved == 0 and not root.exists()


def test_status_writes_keep_the_archive_list_as_a_union(tmp_path):
    (tmp_path / archive.STATUS).write_text(json.dumps({"archives": ["/old/archive"]}))
    archive._write_status_doc(tmp_path, {"retention": {"at": "x"}})
    doc = archive.read_status(tmp_path)
    assert doc["archives"] == ["/old/archive"] and doc["retention"] == {"at": "x"}


def test_an_unreadable_known_list_fails_closed(tmp_path):
    _mount_dir, root = _mount(tmp_path)
    (tmp_path / archive.KNOWN).write_text("{ damaged")
    problem = archive.archive_unavailable(tmp_path, root)
    assert "cannot be read" in problem and archive.KNOWN in problem
    # remembering never rewrites it from a failed read
    root.mkdir()
    archive._remember_archive(tmp_path, root)
    assert (tmp_path / archive.KNOWN).read_text() == "{ damaged"
    # an archive that is there (its manifest) can still be used
    (root / archive.MANIFEST).write_text("")
    assert archive.archive_unavailable(tmp_path, root) == ""


def test_the_known_archive_is_compared_normalised_and_by_identity(tmp_path):
    db_path, _root, scans = _setup(tmp_path)
    mount, root = _mount(tmp_path)
    assert _delete(tmp_path, db_path, root, [scans[0][0]])[0] == 1
    alias = tmp_path.parent / f"{tmp_path.name}-alias"
    alias.symlink_to(mount)
    spelled = alias / "." / "archive"                         # the same folder, spelled apart
    aid = (root / archive.ARCHIVE_ID).read_text()
    _unplug(tmp_path, mount)
    assert "was used before" in archive.archive_unavailable(tmp_path, spelled)
    # the same archive (its identity) at another path, without its manifest
    other = tmp_path.parent / f"{tmp_path.name}-other"
    other.mkdir()
    (other / archive.ARCHIVE_ID).write_text(aid)
    assert "was used before" in archive.archive_unavailable(tmp_path, other)


def test_the_list_of_earlier_versions_is_still_honoured(tmp_path):
    _mount_dir, root = _mount(tmp_path)
    (tmp_path / archive.STATUS).write_text(json.dumps({"archives": [str(root)]}))
    assert "was used before" in archive.archive_unavailable(tmp_path, root)


def test_status_json_is_fsynced(tmp_path, monkeypatch):
    synced = []
    real = os.fsync
    monkeypatch.setattr(archive.os, "fsync", lambda fd: (synced.append(fd), real(fd)))
    archive._write_json(tmp_path / "x.json", {"a": 1})
    assert synced and json.loads((tmp_path / "x.json").read_text()) == {"a": 1}
    assert not list(tmp_path.glob(".x.json.*"))


def test_the_last_status_of_a_deletion_is_written_under_the_archive_lock(tmp_path,
                                                                          monkeypatch):
    db_path, root, scans = _setup(tmp_path, hours=1)
    seen = []
    real = archive.write_status

    def spy(data_dir, result):
        seen.append((result.source, archive.archive_in_use(root)))
        real(data_dir, result)

    monkeypatch.setattr(archive, "write_status", spy)
    assert _delete(tmp_path, db_path, root, [scans[0][0]])[0] == 1
    assert seen == [("delete_downloads", True)]


# -- P2-1 -------------------------------------------------------------------------------------
def test_a_restore_finished_meanwhile_is_read_again_under_the_lock(tmp_path, monkeypatch):
    """Probe B: a restore of another process ends between the first look of the
    retention and its archive lock: the restored file stays."""
    _db, root, scans = _setup(tmp_path, hours=1)
    rel = _rel(tmp_path, scans[0][4])
    real = archive.read_restored
    calls = []

    def late(data_dir):
        calls.append(1)
        return {} if len(calls) == 1 else real(data_dir)   # the first look: not yet

    archive.note_restored(tmp_path, [rel], NOW)
    monkeypatch.setattr(archive, "read_restored", late)
    result = archive.archive_old_downloads(tmp_path, root, 3, NOW)
    assert len(calls) >= 2 and scans[0][4].exists() and result.restored_kept == 1
    assert rel not in result.moved_rels and result.moved == len(scans) - 1


# -- P2-2 -------------------------------------------------------------------------------------
def test_a_refused_resume_keeps_the_interrupted_deletion_list(tmp_path):
    """Probe C: Finish interrupted deletion while the archive is in use: refused, and
    the list stays; it is not offered while the archive is in use."""
    db_path, root, scans = _setup(tmp_path, hours=1)
    ids = [s[0] for s in scans]
    root.mkdir(parents=True)
    archive._pending(tmp_path, root, add=ids)
    preview = _preview(tmp_path, db_path, root, ids)
    with archive.archive_lock(root, 0):
        assert archive.pending_delete(tmp_path, running=False) == []    # in use: not offered
        result = archive.delete_downloads(tmp_path, root, preview, lambda _ids: None,
                                          lock_wait=0)
        assert "in use" in result.refused and not result.deleted
    assert archive.pending_delete(tmp_path) == sorted(ids)
    assert archive.pending_delete(tmp_path, running=False) == sorted(ids)
    assert len(_ids_in_db(db_path)) == len(ids)


def test_a_crash_leaves_only_the_downloads_not_deleted_in_the_list(tmp_path):
    db_path, root, scans = _setup(tmp_path)
    ids = [s[0] for s in scans]
    preview = _preview(tmp_path, db_path, root, ids)
    calls = []

    class Crash(Exception):
        pass

    def rows(chunk):
        calls.append(chunk)
        if len(calls) == 2:
            raise Crash()

    with pytest.raises(Crash):
        archive.delete_downloads(tmp_path, root, preview, rows, chunk=2)
    left = archive.pending_delete(tmp_path)
    assert left == sorted(set(ids) - set(calls[0]))
    doc = json.loads((tmp_path / archive.PENDING_DELETE).read_text())
    assert doc["archive_root"] == str(root) and doc["pid"] == os.getpid()


# -- P2-3 -------------------------------------------------------------------------------------
def test_empty_day_folders_stay_while_the_archive_is_in_use(tmp_path):
    _db, root, scans = _setup(tmp_path, hours=1)
    empty = scans[0][4].parent.parent / "2026-11-20"
    empty.mkdir()
    root.mkdir(parents=True)
    with archive.archive_lock(root, 0):
        busy = archive.archive_old_downloads(tmp_path, root, 3, NOW)
    assert "in use" in busy.problem and empty.is_dir() and busy.removed_dirs == 0
    done = archive.archive_old_downloads(tmp_path, root, 3, NOW)
    assert not empty.exists() and done.removed_dirs >= 1


# -- P2-4 -------------------------------------------------------------------------------------
def test_an_unfinished_download_or_a_link_keeps_its_rows(tmp_path):
    db_path, root, scans = _setup(tmp_path, hours=1)
    unfinished, linked = scans[0], scans[1]
    tmp = unfinished[4].with_name(unfinished[4].name + ".tmp")
    unfinished[4].rename(tmp)
    elsewhere = tmp_path / "elsewhere.json.gz"
    linked[4].rename(elsewhere)
    linked[4].symlink_to(elsewhere)
    preview = _preview(tmp_path, db_path, root, [unfinished[0], linked[0]])
    states = {s.scan_id: s.state for s in preview.scans}
    assert states == {unfinished[0]: "unfinished", linked[0]: "link"}
    assert ".tmp" in preview.text() and "link" in preview.text()
    deleted, result = _delete(tmp_path, db_path, root, [unfinished[0], linked[0]],
                              preview=preview)
    assert deleted == 0 and len(result.kept) == 2
    assert {unfinished[0], linked[0]} <= _ids_in_db(db_path)
    assert tmp.is_file() and linked[4].is_symlink() and elsewhere.is_file()


# -- P2-5 -------------------------------------------------------------------------------------
def test_a_full_archive_stops_before_reading_the_original(tmp_path, monkeypatch):
    _db, root, scans = _setup(tmp_path, hours=1)
    item = archive._raw_item(tmp_path, scans[0][4], scans[0][1], scans[0][4].parent.name,
                             archive._NAME.match(scans[0][4].name), {})
    hashed = []
    real = archive.sha256_of
    monkeypatch.setattr(archive, "sha256_of", lambda p: (hashed.append(p), real(p))[1])
    monkeypatch.setattr(archive, "free_bytes", lambda _f: 0)
    root.mkdir(parents=True)
    with pytest.raises(archive.ArchiveStop):
        archive.archive_file(item, root, {})
    assert hashed == [] and scans[0][4].exists()


def test_the_totals_are_combined_once_for_a_chunked_deletion(tmp_path, monkeypatch):
    db_path, root, scans = _setup(tmp_path, hours=3)
    refreshed = []
    real = HistoryDB.refresh_latest_totals
    monkeypatch.setattr(HistoryDB, "refresh_latest_totals",
                        lambda self, *a: (refreshed.append(1), real(self, *a))[1])
    monkeypatch.setattr(archive, "DELETE_CHUNK", 2)
    deleted, _r = _delete(tmp_path, db_path, root, [s[0] for s in scans])
    assert deleted == len(scans) > 4 and len(refreshed) == 1
    assert _ids_in_db(db_path) == set()


# -- P2-6 -------------------------------------------------------------------------------------
def test_an_archived_copy_with_the_same_size_but_damaged_content_keeps_the_rows(tmp_path):
    """Probe A: bit rot of the same size, no original: the preview says archived (it
    only compares sizes), the run checks the sha256 again and keeps the rows."""
    db_path, root, scans = _setup(tmp_path, hours=1)
    target = scans[0]
    storage.prune_snapshots(tmp_path, 3, NOW, root)
    assert not target[4].exists()
    copy = root / _rel(tmp_path, target[4])
    data = bytearray(copy.read_bytes())
    data[len(data) // 2] ^= 0xFF
    copy.write_bytes(bytes(data))
    preview = _preview(tmp_path, db_path, root, [target[0]])
    assert preview.scans[0].state == "archived"
    deleted, result = _delete(tmp_path, db_path, root, [target[0]], preview=preview)
    assert deleted == 0 and "sha256" in result.kept[0][2]
    assert target[0] in _ids_in_db(db_path)
    assert archive.read_deleted_log(tmp_path) == []


# -- P2-8 -------------------------------------------------------------------------------------
def test_every_deleted_download_is_listed_in_the_deleted_log(tmp_path):
    db_path, root, scans = _setup(tmp_path)
    fresh, missing, before = scans[0], scans[1], scans[2]
    missing[4].unlink()
    storage_item = archive._raw_item(tmp_path, before[4], before[1], before[4].parent.name,
                                     archive._NAME.match(before[4].name), {})
    root.mkdir(parents=True)
    earlier = archive.archive_file(storage_item, root, {})
    assert earlier.status == "archived"
    ids = [fresh[0], missing[0], before[0]]
    deleted, _r = _delete(tmp_path, db_path, root, ids)
    assert deleted == 3
    logged = {e["scan_id"]: e for e in archive.read_deleted_log(tmp_path)}
    assert logged[fresh[0]]["state"] == "archived"
    assert logged[fresh[0]]["sha256"] == archive.sha256_of(root / _rel(tmp_path, fresh[4]))
    assert logged[missing[0]]["state"] == "missing" and logged[missing[0]]["sha256"] == ""
    assert logged[before[0]]["state"] == "already_archived"
    assert logged[before[0]]["sha256"] == earlier.sha256
    for e in logged.values():
        assert {"region", "house_id", "taken_at", "rel", "deleted_at"} <= set(e)
