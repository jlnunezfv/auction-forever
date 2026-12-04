"""Backups (backup.py), the window's late writes and the scan prepared
outside the write transaction."""

import sqlite3
import threading
import time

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
    store = WatchlistStore(tmp_path / "history.db", LateWrites(lambda: done.append(1)))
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
