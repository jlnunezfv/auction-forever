"""Backups (backup.py), the window's late writes and the scan prepared
outside the write transaction."""

import json
import sqlite3
import threading
import time
from pathlib import Path

import pytest

from auction_forever import backup, dbfiles
from auction_forever.background import Cancelled, LateWrites
from auction_forever.history import HistoryDB, prepare_scan, write_tx
from auction_forever.market import WatchlistStore
from test_kpis import ALLIANCE, _market


def _db(path):
    db = HistoryDB(path)
    _market(db, ALLIANCE, hours=5)
    db.close()


def test_backup_is_a_checked_copy_and_old_ones_are_deleted(tmp_path):
    _db(tmp_path / "history.db")
    folder = tmp_path / "backups"
    made = []
    for i in range(4):
        r = backup.make_backup(tmp_path / "history.db", folder, keep=2, check=True,
                               now=1_800_000_000 + i * 86400)
        made.append(r)
        assert r.check == "ok" and r.bytes > 0 and not r.skipped
    assert [p.name for p in backup.backups(folder)] == [
        "history-" + time.strftime("%Y%m%d-%H%M%S", time.localtime(1_800_000_000 + i * 86400))
        + ".db" for i in (3, 2)]
    conn = sqlite3.connect(backup.backups(folder)[0])
    assert conn.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0] == 5
    conn.close()
    assert "2 backup(s)" in backup.status_text(folder)
    assert "no problem found" in backup.status_text(folder)
    assert not list(folder.glob("*.tmp"))


def test_backup_while_another_process_writes(tmp_path):
    """A consistent copy, and the writer is never blocked."""
    _db(tmp_path / "history.db")
    other = HistoryDB(tmp_path / "history.db")
    with write_tx(other.conn):
        other.conn.execute("INSERT OR REPLACE INTO meta VALUES ('x', '1')")
        r = backup.make_backup(tmp_path / "history.db", tmp_path / "b", check=True)
    other.set_meta("y", "2")  # still writable
    other.close()
    assert r.check == "ok"
    conn = sqlite3.connect(r.path)
    assert conn.execute("SELECT value FROM meta WHERE key='x'").fetchone() is None
    conn.close()


def test_backup_is_due_by_the_setting(tmp_path, monkeypatch):
    folder = tmp_path / "b"
    assert backup.due(folder)
    _db(tmp_path / "history.db")
    backup.make_backup(tmp_path / "history.db", folder, now=time.time())
    assert not backup.due(folder)
    assert backup.due(folder, now=time.time() + 25 * 3600)
    monkeypatch.setattr(backup, "BACKUP_EVERY_HOURS", 0)
    assert not backup.due(folder, now=time.time() + 1e6)
    assert backup.run(lambda *a: None, lambda: False, str(tmp_path / "history.db"),
                      str(folder), analysis={"backup_every_hours": 0}) is None


def test_backup_skipped_without_space(tmp_path, monkeypatch):
    _db(tmp_path / "history.db")
    import collections
    usage = collections.namedtuple("usage", "total used free")
    monkeypatch.setattr(backup.shutil, "disk_usage", lambda _p: usage(0, 0, 10))
    r = backup.make_backup(tmp_path / "history.db", tmp_path / "b")
    assert r.skipped.startswith("not enough free space") and not backup.backups(tmp_path / "b")
    assert "skipped" in backup.status_text(tmp_path / "b")


def test_backup_can_be_stopped(tmp_path):
    _db(tmp_path / "history.db")
    with pytest.raises(Cancelled):
        backup.make_backup(tmp_path / "history.db", tmp_path / "b", cancelled=lambda: True)
    assert not backup.backups(tmp_path / "b") and not list((tmp_path / "b").glob("*.tmp"))


def test_window_write_does_not_wait_for_a_busy_database(tmp_path, monkeypatch):
    from auction_forever import background

    monkeypatch.setattr(background, "WINDOW_WRITE_SECONDS", 0.2)
    HistoryDB(tmp_path / "history.db").close()
    done = []
    store = WatchlistStore(tmp_path / "history.db", LateWrites(lambda _ok: done.append(1)))
    # BEGIN IMMEDIATE locks every attached file (the watch list is in addon.db).
    holder = dbfiles.connect(tmp_path / "history.db", isolation_level=None,
                             check_same_thread=False)
    holder.execute("BEGIN IMMEDIATE")
    started = time.monotonic()
    store.add(2589)
    store.remove(2589)
    store.add(4306)  # queued too, in order
    assert time.monotonic() - started < 2
    threading.Timer(0.5, holder.rollback).start()
    assert store.late.wait(10)
    holder.close()
    conn = dbfiles.connect(tmp_path / "history.db")
    assert [r[0] for r in conn.execute("SELECT item_id FROM watchlist")] == [4306]
    conn.close()
    assert done == [1]


def test_prepared_scan_records_the_same(tmp_path):
    from test_history import HOUSE, T0, a
    from datetime import timedelta

    scans = [[a(1, 2589, 2, buyout=200), a(2, 4306, 1, buyout=50)],
             [a(2, 4306, 1, buyout=50), a(3, 2589, 5, buyout=250)]]
    dbs = [HistoryDB(tmp_path / f"{n}.db") for n in ("plain", "prepared")]
    for i, auctions in enumerate(scans):
        when = T0 + timedelta(hours=i)
        assert dbs[0].record("eu", HOUSE, auctions, when)
        assert dbs[1].record("eu", HOUSE, None, when, prepared=prepare_scan(auctions))
    for table in ("snapshots", "item_snapshots", "auctions", "sales_hourly"):
        rows = [sorted(d.conn.execute(f"SELECT * FROM {table}").fetchall(), key=repr)
                for d in dbs]
        assert rows[0] == rows[1], table
    for d in dbs:
        d.close()


def test_backup_job_in_its_own_process(tmp_path):
    from auction_forever.background import JobProcess

    _db(tmp_path / "history.db")
    job = JobProcess("backup", "auction_forever.backup:run")
    try:
        r = job.run({"db_path": str(tmp_path / "history.db"), "folder": str(tmp_path / "b"),
                     "force": True})
    finally:
        job.stop()
    assert r.check == "ok" and len(backup.backups(tmp_path / "b")) == 1


# -- Phase 0 PR 2: a bad backup never pushes good ones out (audit A2-32) --------

def _names(stamps):
    return [Path(f"history-{s}.db") for s in stamps]


V, F, U = backup.VERIFIED, backup.FAILED, backup.UNKNOWN


def test_rotation_keeps_verified_backups_when_new_ones_fail():
    found = _names(["5", "4", "3", "2", "1"])  # newest first
    states = {"5": F, "4": F, "3": F, "2": V, "1": V}
    gone = [p.name for p in backup.to_delete(found, states, keep=2)]
    # the newest failed one stays to be looked at; the two verified ones stay
    assert gone == ["history-4.db", "history-3.db"]


def test_rotation_as_before_when_every_check_passes():
    found = _names(["4", "3", "2", "1"])
    gone = [p.name for p in backup.to_delete(found, dict.fromkeys("4321", V), keep=2)]
    assert gone == ["history-2.db", "history-1.db"]


def test_rotation_with_fewer_verified_backups_than_keep_deletes_no_verified_one():
    found = _names(["3", "2", "1"])
    gone = backup.to_delete(found, {"3": V, "2": F, "1": V}, keep=3)
    assert [p.name for p in gone] == ["history-2.db"]


def test_unknown_backups_never_push_verified_ones_out():
    # missing / unreadable records, interrupted backups, check off: UNKNOWN
    found = _names(["6", "5", "4", "3", "2", "1"])
    gone = [p.name for p in backup.to_delete(found, {"2": V, "1": V}, keep=2)]
    # the two verified stay; of the four unknown only the newest two stay
    assert gone == ["history-4.db", "history-3.db"]
    assert backup.to_delete(_names(["2", "1"]), {}, keep=2) == []


def test_failed_check_does_not_delete_the_good_backups(tmp_path, monkeypatch):
    _db(tmp_path / "history.db")
    folder = tmp_path / "backups"
    for i in range(2):
        r = backup.make_backup(tmp_path / "history.db", folder, keep=2, check=True,
                               now=1_800_000_000 + i * 86400)
        assert r.check == "ok"
    good = [p.name for p in backup.backups(folder)]

    real_connect = sqlite3.connect

    class BadCheck:
        def __init__(self, conn):
            self.conn = conn

        def execute(self, sql, *args):
            if "integrity_check" in sql:
                return iter([("*** in database main *** Page 7: btree damaged",)])
            return self.conn.execute(sql, *args)

        def close(self):
            self.conn.close()

    def connect(target, *a, **k):
        conn = real_connect(target, *a, **k)
        return BadCheck(conn) if "mode=ro" in str(target) else conn

    monkeypatch.setattr(backup.sqlite3, "connect", connect)
    for i in range(2, 5):
        r = backup.make_backup(tmp_path / "history.db", folder, keep=2, check=True,
                               now=1_800_000_000 + i * 86400)
        assert r.check != "ok"
    names = [p.name for p in backup.backups(folder)]
    assert set(good) <= set(names)      # both good backups survived three bad ones
    assert len(names) == 3              # plus only the newest bad one
    assert "PROBLEM" in backup.status_text(folder)
    assert "(2 verified)" in backup.status_text(folder)


def test_restore_check_opens_a_backup_like_the_app(tmp_path):
    _db(tmp_path / "history.db")
    folder = tmp_path / "backups"
    r = backup.make_backup(tmp_path / "history.db", folder, keep=2, check=True, now=1_800_000_000)
    stamp = Path(r.path).name[len("history-"):-len(".db")]
    before = {p.name: p.stat().st_mtime_ns for p in folder.iterdir()}
    result = backup.restore_check(folder, stamp, tmp_path / "restore")
    assert result.startswith("ok: snapshots 5"), result
    assert {p.name: p.stat().st_mtime_ns for p in folder.iterdir()} == before  # only read
    assert backup.restore_check(folder, "19990101-000000", tmp_path / "x").startswith("no backup")


def _stamp_of(r):
    return Path(r.path).name[len("history-"):-len(".db")]


def _three_files(tmp_path):
    """A history.db split like the app's (stats.db and addon.db)."""
    _db(tmp_path / "history.db")
    for part in dbfiles.PARTS:
        dbfiles.split(tmp_path / "history.db", part=part)


def test_backup_record_is_verified_only_with_every_file(tmp_path):
    _three_files(tmp_path)
    folder = tmp_path / "backups"
    r = backup.make_backup(tmp_path / "history.db", folder, keep=2, check=True, now=1_800_000_000)
    stamp = _stamp_of(r)
    assert backup.state(folder, stamp) == V
    assert sorted(json.loads((folder / f"check-{stamp}.json").read_text())["parts"]) == [
        "addon", "main", "stats"]
    (folder / f"addon-{stamp}.db").unlink()       # incomplete set: no longer verified
    assert backup.state(folder, stamp) == U


@pytest.mark.parametrize("record", [None, "", "{not json", '{"parts": ["main"]}'])
def test_missing_or_corrupt_record_is_unknown(tmp_path, record):
    _db(tmp_path / "history.db")
    folder = tmp_path / "backups"
    r = backup.make_backup(tmp_path / "history.db", folder, keep=2, check=True, now=1_800_000_000)
    stamp = _stamp_of(r)
    path = folder / f"check-{stamp}.json"
    if record is None:
        path.unlink()
    else:
        path.write_text(record)
    assert backup.state(folder, stamp) == U


def test_corrupt_status_or_check_off_never_deletes_verified_backups(tmp_path):
    _db(tmp_path / "history.db")
    folder = tmp_path / "backups"
    verified = []
    for i in range(2):
        r = backup.make_backup(tmp_path / "history.db", folder, keep=2, check=True,
                               now=1_800_000_000 + i * 86400)
        verified.append(Path(r.path).name)
    (folder / "status.json").write_text("{broken")
    for i in range(2, 6):                       # check off: UNKNOWN backups
        r = backup.make_backup(tmp_path / "history.db", folder, keep=2, check=False,
                               now=1_800_000_000 + i * 86400)
        assert r.check == ""
    names = [p.name for p in backup.backups(folder)]
    assert set(verified) <= set(names)
    assert len(names) == 4                      # 2 verified + the newest 2 unknown
    assert json.loads((folder / "status.json").read_text())["last"]["check"] == ""


def test_interrupted_backup_is_unknown_and_deletes_nothing(tmp_path, monkeypatch):
    _three_files(tmp_path)
    folder = tmp_path / "backups"
    good = [backup.make_backup(tmp_path / "history.db", folder, keep=1, check=True,
                               now=1_800_000_000).path]
    real_copy = backup._copy

    def copy(conn, schema, final, *a):
        if schema == "addon":
            raise KeyboardInterrupt  # the app stops after history- and stats- are written
        real_copy(conn, schema, final, *a)

    monkeypatch.setattr(backup, "_copy", copy)
    with pytest.raises(KeyboardInterrupt):
        backup.make_backup(tmp_path / "history.db", folder, keep=1, check=True,
                           now=1_800_000_000 + 86400)
    monkeypatch.setattr(backup, "_copy", real_copy)
    stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(1_800_000_000 + 86400))
    assert (folder / f"history-{stamp}.db").exists()
    assert backup.state(folder, stamp) == U       # no record: never counted as verified
    assert backup.restore_check(folder, stamp, tmp_path / "r").startswith("the backup is incomplete")
    # the next backup's rotation keeps the verified one (keep=1) and the newest unknown
    r = backup.make_backup(tmp_path / "history.db", folder, keep=1, check=True,
                           now=1_800_000_000 + 2 * 86400)
    names = [p.name for p in backup.backups(folder)]
    assert Path(r.path).name in names and Path(good[0]).name not in names  # replaced by a newer verified
    assert f"history-{stamp}.db" in names                                  # newest unknown kept


def test_companion_files_stay_when_the_main_file_cannot_be_deleted(tmp_path, monkeypatch):
    _three_files(tmp_path)
    folder = tmp_path / "backups"
    first = backup.make_backup(tmp_path / "history.db", folder, keep=1, check=True,
                               now=1_800_000_000)
    stamp = _stamp_of(first)
    real_unlink = Path.unlink

    def unlink(self, *a, **k):
        if self.name == f"history-{stamp}.db":
            raise PermissionError("in use")
        return real_unlink(self, *a, **k)

    monkeypatch.setattr(Path, "unlink", unlink)
    r = backup.make_backup(tmp_path / "history.db", folder, keep=1, check=True,
                           now=1_800_000_000 + 86400)
    assert r.deleted == 0
    for prefix in ("history-", "stats-", "addon-"):
        assert (folder / f"{prefix}{stamp}.db").exists()
    assert backup.state(folder, stamp) == U       # its record went first


def test_restore_check_needs_every_file_and_an_empty_folder(tmp_path):
    _three_files(tmp_path)
    folder = tmp_path / "backups"
    r = backup.make_backup(tmp_path / "history.db", folder, keep=2, check=True, now=1_800_000_000)
    stamp = _stamp_of(r)
    work = tmp_path / "restore"
    work.mkdir()
    (work / "history.db").write_text("left from an earlier test")   # never reused
    (work / "addon.db").write_text("left from an earlier test")
    result = backup.restore_check(folder, stamp, work)
    assert result.startswith("ok: snapshots 5") and "addon" in result and "stats" in result, result
    (folder / f"check-{stamp}.json").unlink()   # without a record the history.db still names its parts
    (folder / f"addon-{stamp}.db").rename(folder / "elsewhere.db")
    assert backup.restore_check(folder, stamp, work) == (
        f"the backup is incomplete: addon-{stamp}.db missing")
    (folder / "elsewhere.db").rename(folder / f"addon-{stamp}.db")
    (folder / f"stats-{stamp}.db").write_bytes(b"not a database" * 100)
    assert not backup.restore_check(folder, stamp, work).startswith("ok")
