"""The database in two files: history.db (raw data) and stats.db (computed
data), and the split of a database made before (dbfiles.py)."""

import sqlite3
from collections import namedtuple

import pytest

from auction_forever import backup, datamove, dbfiles, kpis, statsjob
from auction_forever.history import HistoryDB, stats_tx, write_tx
from test_kpis import ALLIANCE, HORDE, T0, _market


def _quiet(*_a):
    pass


def _never():
    return False


def _tables(path):
    conn = sqlite3.connect(path)
    try:
        return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    finally:
        conn.close()


def _old_db(path):
    """A database in the one-file layout of earlier versions, with statistics."""
    db = HistoryDB(path, split_new=False)
    _market(db, ALLIANCE)
    _market(db, HORDE)
    db.unify_factions()
    db.refresh_latest_totals()
    db.compute_kpis("eu")
    db.close()


def _snapshot(path):
    """Every computed table's rows (to compare before and after)."""
    conn = dbfiles.connect(path)
    try:
        return {t: sorted(conn.execute(f"SELECT * FROM {t}").fetchall(), key=repr)
                for t in dbfiles.STATS_TABLES}
    finally:
        conn.close()


def test_a_new_database_is_made_in_two_files(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    _market(db, ALLIANCE, hours=5)
    db.refresh_latest_totals()
    assert db.split
    db.close()
    raw, computed = _tables(tmp_path / "history.db"), _tables(tmp_path / "stats.db")
    assert set(dbfiles.STATS_TABLES) <= computed
    assert not raw & set(dbfiles.STATS_TABLES)
    assert {"snapshots", "auctions", "meta", "events"} <= raw
    assert not dbfiles.needs_split(tmp_path / "history.db")
    conn = dbfiles.connect_ro(tmp_path / "history.db")
    assert conn.execute("SELECT COUNT(*) FROM latest_totals").fetchone()[0] == 1
    conn.close()


def test_an_old_database_is_split_with_nothing_lost(tmp_path, monkeypatch):
    monkeypatch.setattr(kpis.time, "time", lambda: T0.timestamp() + 50 * 3600)
    path = tmp_path / "history.db"
    _old_db(path)
    assert dbfiles.needs_split(path) and not (tmp_path / "stats.db").exists()
    before = _snapshot(path)
    assert before["item_kpis"] and before["kpi_daily"]
    db = HistoryDB(path)  # works as it is before the split
    assert not db.split and db.conn.execute("SELECT COUNT(*) FROM item_kpis").fetchone()[0]
    db.close()

    steps = []
    rows = dbfiles.split(path, lambda text, d=None, n=None: steps.append((text, d, n)))
    assert rows == sum(len(v) for v in before.values())
    assert any("copying" in t for t, _d, _n in steps)
    assert not dbfiles.needs_split(path)
    assert not _tables(path) & set(dbfiles.STATS_TABLES)
    assert _snapshot(path) == before
    db = HistoryDB(path)
    assert db.split
    db.close()
    assert dbfiles.split(path) == 0  # done once


def test_a_split_stopped_half_way_leaves_the_database_as_it_was(tmp_path):
    path = tmp_path / "history.db"
    _old_db(path)
    before = _snapshot(path)

    def stop(text, done=None, total=None):
        if "table 3 of" in text:
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        dbfiles.split(path, stop)
    assert dbfiles.needs_split(path)
    assert not (tmp_path / "stats.db").exists()  # the half copy is removed
    assert _snapshot(path) == before
    # A half copy left by a crash: history.db still wins, and the next split
    # starts again.
    conn = sqlite3.connect(tmp_path / "stats.db")
    conn.execute("CREATE TABLE item_kpis (x)")
    conn.commit()
    conn.close()
    conn = dbfiles.connect_ro(path)
    assert not dbfiles.attached(conn)
    conn.close()
    dbfiles.split(path)
    assert _snapshot(path) == before


def test_split_at_start_makes_a_checked_backup_first(tmp_path):
    path = tmp_path / "history.db"
    _old_db(path)
    folder = tmp_path / "backups"
    text = backup.split_database(path, folder)
    assert "Database split" in text and not dbfiles.needs_split(path)
    made = backup.backups(folder)
    assert len(made) == 1
    assert "item_kpis" in _tables(made[0])  # the backup is the old layout, whole
    assert backup.split_database(path, folder) == ""


def test_no_split_when_the_backup_cannot_be_made(tmp_path, monkeypatch):
    path = tmp_path / "history.db"
    _old_db(path)
    usage = namedtuple("usage", "total used free")
    monkeypatch.setattr(backup.shutil, "disk_usage", lambda _p: usage(1, 1, 1000))
    text = backup.split_database(path, tmp_path / "backups")
    assert "not split" in text and "free space" in text
    assert dbfiles.needs_split(path)


def test_statistics_job_gives_the_same_results_in_both_layouts(tmp_path, monkeypatch):
    monkeypatch.setattr(kpis.time, "time", lambda: T0.timestamp() + 50 * 3600)
    results = []
    for name, split in (("old", False), ("new", True)):
        (tmp_path / name).mkdir()
        db = HistoryDB(tmp_path / name / "history.db", split_new=split)
        _market(db, ALLIANCE)
        _market(db, HORDE)
        db.close()
        result = statsjob.run(_quiet, _never, str(tmp_path / name / "history.db"), force=True)
        assert result.ran and result.rows > 0
        assert (tmp_path / name / "stats.db").exists() == split
        snap = _snapshot(tmp_path / name / "history.db")
        for table in ("item_kpis", "kpi_calibration", "kpi_calib_cases", "kpi_recal",
                      "kpi_own_offsets"):  # computed_at differs
            snap.pop(table)
        snap["kpi_rollup_state"] = [r[:-1] for r in snap["kpi_rollup_state"]]  # changed_at
        results.append(snap)
    assert results[0] == results[1]


def test_download_writes_while_the_statistics_hold_their_lock(tmp_path):
    """Two write locks: a download saves while the statistics job writes."""
    path = tmp_path / "history.db"
    db = HistoryDB(path)
    _market(db, ALLIANCE, hours=5)
    db.close()
    stats_job = HistoryDB(path)
    download = HistoryDB(path)
    download.conn.execute("PRAGMA busy_timeout=0")
    with stats_tx(stats_job.conn):
        stats_job.conn.execute("DELETE FROM latest_totals")
        with write_tx(download.conn):  # would fail at once if it had to wait
            download.conn.execute("INSERT OR REPLACE INTO meta VALUES ('x', '1')")
    # ... and the other way round.
    with write_tx(download.conn):
        download.conn.execute("INSERT OR REPLACE INTO meta VALUES ('y', '1')")
        stats_job.conn.execute("PRAGMA busy_timeout=0")
        with stats_tx(stats_job.conn):
            stats_job.conn.execute("DELETE FROM kpi_daily")
    assert download.get_meta("x") == "1"
    stats_job.close()
    download.close()


def test_backup_copies_both_files_and_deletes_them_together(tmp_path):
    path = tmp_path / "history.db"
    db = HistoryDB(path)
    _market(db, ALLIANCE, hours=5)
    db.refresh_latest_totals()
    db.close()
    folder = tmp_path / "b"
    for i in range(3):
        r = backup.make_backup(path, folder, keep=2, check=True, now=1_800_000_000 + i * 86400)
        assert r.check == "ok"
    assert len(backup.backups(folder)) == 2
    stats = sorted(folder.glob("stats-*.db"))
    assert len(stats) == 2
    assert [p.name[len("stats-"):] for p in stats] == sorted(
        p.name[len("history-"):] for p in backup.backups(folder))
    conn = sqlite3.connect(stats[-1])
    assert conn.execute("SELECT COUNT(*) FROM latest_totals").fetchone()[0] == 1
    conn.close()


def test_moving_the_data_folder_takes_both_files(tmp_path):
    source = tmp_path / "old"
    source.mkdir()
    db = HistoryDB(source / "history.db")
    _market(db, ALLIANCE, hours=5)
    db.refresh_latest_totals()
    db.close()
    datamove.move_data(source, tmp_path / "new", _quiet)
    conn = dbfiles.connect_ro(tmp_path / "new" / "history.db")
    assert conn.execute("SELECT COUNT(*) FROM latest_totals").fetchone()[0] == 1
    conn.close()
    assert datamove.folder_usage(source)["database"] > 0


def test_clear_database_empties_both_files(tmp_path):
    from auction_forever.history import clear_history_file

    path = tmp_path / "history.db"
    db = HistoryDB(path)
    _market(db, ALLIANCE, hours=5)
    db.refresh_latest_totals()
    db.close()
    clear_history_file(path)
    conn = dbfiles.connect(path)
    assert conn.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM latest_totals").fetchone()[0] == 0
    conn.close()


def test_schema_script_puts_only_computed_tables_in_stats():
    script = ("CREATE TABLE IF NOT EXISTS item_kpis (a);\n"
              "CREATE UNIQUE INDEX IF NOT EXISTS ix_k ON item_kpis (a);\n"
              "CREATE TABLE IF NOT EXISTS snapshots (a);\n"
              "CREATE INDEX IF NOT EXISTS ix_s ON snapshots (a);\n")
    out = dbfiles.schema_script(script, True)
    assert "TABLE IF NOT EXISTS stats.item_kpis" in out
    assert "UNIQUE INDEX IF NOT EXISTS stats.ix_k ON item_kpis" in out
    assert "TABLE IF NOT EXISTS snapshots" in out and "stats.ix_s" not in out
    assert dbfiles.schema_script(script, False) == script
