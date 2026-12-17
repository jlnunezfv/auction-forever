"""Versioned migrations (migrations.py), the realm-house cache of the
statistics, the recalibration after new results of your own auctions and
the performance history (perflog.py)."""

import threading
import time
from datetime import timedelta

import pytest

from auction_forever import dbfiles, kpis, migrations, perflog, statsjob
from auction_forever.background import Cancelled, JobProcess
from auction_forever.history import (OWN_RESULTS_KEY, HistoryDB, mark_own_results,
                                     own_results_new, write_tx)
from test_kpis import ALLIANCE, HORDE, T0, _market


def _quiet(*_a):
    pass


def _never():
    return False


# -- migrations -------------------------------------------------------------------------
def _columns(db, table):
    return {r[1] for r in db.conn.execute(f"PRAGMA table_info({table})")}


def test_a_new_database_starts_at_the_latest_version(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    assert migrations.version(db.conn) == migrations.latest() >= 14
    assert "changed_at" in _columns(db, "kpi_rollup_state")
    db.close()


def _version_13(path):
    """A database as version 13 left it: no changed_at in the rollup state."""
    db = HistoryDB(path)
    _market(db, ALLIANCE, hours=5)
    db.close()
    conn = dbfiles.connect(path)
    conn.execute("ALTER TABLE kpi_rollup_state DROP COLUMN changed_at")
    conn.execute("UPDATE meta SET value='13' WHERE key='schema_version'")
    conn.commit()
    conn.close()


def test_an_old_database_runs_each_newer_step_once(tmp_path, monkeypatch):
    path = tmp_path / "history.db"
    _version_13(path)
    ran = []
    original = migrations.STEPS[0]
    monkeypatch.setattr(migrations, "STEPS", [migrations.Step(
        original.version, original.text,
        lambda conn: (ran.append(original.version), original.run(conn)))])
    db = HistoryDB(path)
    assert ran == [14]
    assert migrations.version(db.conn) == 14
    assert "changed_at" in _columns(db, "kpi_rollup_state")
    assert db.conn.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0] == 5
    db.close()
    HistoryDB(path).close()
    assert ran == [14]  # never twice


def test_a_failing_step_changes_nothing_and_is_tried_again(tmp_path, monkeypatch):
    path = tmp_path / "history.db"
    _version_13(path)

    def broken(conn):
        conn.execute("ALTER TABLE kpi_rollup_state ADD COLUMN changed_at INTEGER")
        raise RuntimeError("stopped half way")

    monkeypatch.setattr(migrations, "STEPS", [migrations.Step(14, "broken", broken)])
    with pytest.raises(RuntimeError):
        HistoryDB(path)
    conn = dbfiles.connect(path)
    assert conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0] == "13"
    assert "changed_at" not in {r[1] for r in conn.execute("PRAGMA table_info(kpi_rollup_state)")}
    conn.close()
    monkeypatch.undo()
    db = HistoryDB(path)
    assert migrations.version(db.conn) == migrations.latest()
    db.close()


def test_versions_are_unique_and_above_the_baseline():
    with pytest.raises(ValueError):
        migrations.step(14, "again")(lambda conn: None)
    with pytest.raises(ValueError):
        migrations.step(migrations.BASELINE, "too low")(lambda conn: None)


def test_the_steps_have_no_gap():
    # 10G.2 consolidated review: a build with step 30 but not 29 would stamp
    # v30 and later skip 29 for ever. Steps must be contiguous.
    assert migrations.gaps() == []


def test_a_build_with_a_missing_step_refuses_to_update(tmp_path, monkeypatch):
    path = tmp_path / "history.db"
    _version_13(path)
    ran = []
    first = migrations.STEPS[0]
    monkeypatch.setattr(migrations, "STEPS", [
        migrations.Step(first.version, first.text, lambda conn: (ran.append(14), first.run(conn))),
        migrations.Step(first.version + 2, "after a gap", lambda conn: ran.append(16))])
    assert migrations.gaps() == [first.version + 1]
    before = path.read_bytes()
    with pytest.raises(RuntimeError, match="missing"):
        HistoryDB(path)
    assert ran == []                                        # nothing ran, nothing stamped
    assert path.read_bytes() == before                      # not even a table was added
    conn = dbfiles.connect(path)
    assert conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0] == "13"
    conn.close()
    with pytest.raises(RuntimeError, match="missing"):
        migrations.apply(dbfiles.connect(path))             # the engine refuses on its own too
    fresh = tmp_path / "new" / "history.db"
    with pytest.raises(RuntimeError, match="missing"):
        HistoryDB(fresh)                                    # a new database is not made at all
    assert not fresh.exists()


def _files(folder):
    """Every file under folder (the -wal and -shm side files included), with its bytes."""
    return {str(f.relative_to(folder)): f.read_bytes() for f in sorted(folder.rglob("*")) if f.is_file()}


def _gap(monkeypatch):
    first = migrations.STEPS[0]
    monkeypatch.setattr(migrations, "STEPS", [
        first, migrations.Step(first.version + 2, "after a gap", lambda conn: None)])


def test_no_entry_point_touches_a_database_while_a_step_is_missing(tmp_path, monkeypatch):
    # Review of PR 138: the app compacts and splits an old database before it
    # opens it; with a missing step none of that may run, for any layout.
    from types import SimpleNamespace

    from auction_forever import app, backup, compact

    one_file = tmp_path / "one" / "history.db"
    one_file.parent.mkdir()
    _version_13(one_file)
    split = tmp_path / "split" / "history.db"
    split.parent.mkdir()
    HistoryDB(split).close()
    for p in (one_file, split):
        dbfiles.connect(p).execute("PRAGMA wal_checkpoint(TRUNCATE)").close()
    before = _files(tmp_path)
    _gap(monkeypatch)
    for p in (one_file, split):
        with pytest.raises(RuntimeError, match="missing"):
            HistoryDB(p)
        with pytest.raises(RuntimeError, match="missing"):
            backup.split_database(p, tmp_path / "backups")
        with pytest.raises(RuntimeError, match="missing"):
            compact.upgrade(p)
        cfg = SimpleNamespace(data_path=lambda base, p=p: p.parent, backup_dir="")
        monkeypatch.setattr(app, "load_valid_config", lambda f, cfg=cfg: (cfg, []))
        assert app.run_console(tmp_path, tmp_path / "config.json", once=True) == 3
    assert _files(tmp_path) == before          # same files, same bytes, no side files
    fresh = tmp_path / "fresh"
    cfg = SimpleNamespace(data_path=lambda base: fresh, backup_dir="")
    monkeypatch.setattr(app, "load_valid_config", lambda f: (cfg, []))
    assert app.run_console(tmp_path, tmp_path / "config.json", once=True) == 3
    with pytest.raises(RuntimeError, match="missing"):
        HistoryDB(fresh / "history.db")
    assert not fresh.exists()                  # a new install makes no folder or file


# -- realm-house cache ------------------------------------------------------------------
def _db(path):
    db = HistoryDB(path)
    _market(db, ALLIANCE)
    _market(db, HORDE)
    db.unify_factions()
    db.refresh_latest_totals()
    kpis.prepare_kpis(db.conn, "eu")
    return db


def _rows(db):
    names = [c[1] for c in db.conn.execute("PRAGMA table_info(item_kpis)")]
    return sorted(tuple(v for k, v in zip(names, r) if k != "computed_at")
                  for r in db.conn.execute("SELECT * FROM item_kpis"))


def test_unchanged_houses_come_from_the_cache_with_the_same_numbers(tmp_path, monkeypatch):
    monkeypatch.setattr(kpis.time, "time", lambda: T0.timestamp() + 50 * 3600)
    db = _db(tmp_path / "history.db")
    cache = tmp_path / "cache"
    kpis.compute_kpis(db.conn, "eu", prepare=False, cache_dir=cache)
    kpis.prepare_kpis(db.conn, "eu")  # the posted stacks need statistics: added now
    kpis.compute_kpis(db.conn, "eu", prepare=False, cache_dir=cache)
    first = _rows(db)
    assert len(list(cache.glob("*.pickle"))) == 2
    hits = []
    real = kpis.HouseCache.get

    def counting(self, key):
        found = real(self, key)
        hits.append(found is not None)
        return found

    monkeypatch.setattr(kpis.HouseCache, "get", counting)
    kpis.compute_kpis(db.conn, "eu", prepare=False, cache_dir=cache)
    assert hits == [True, True] and _rows(db) == first
    # A new scan of one house: only that one is read again.
    hits.clear()
    _market(db, ALLIANCE, hours=45)
    kpis.prepare_kpis(db.conn, "eu")
    kpis.compute_kpis(db.conn, "eu", prepare=False, cache_dir=cache)
    assert sorted(hits) == [False, True]
    with_cache = _rows(db)
    kpis.compute_kpis(db.conn, "eu", prepare=False)  # no cache: the same numbers
    assert _rows(db) == with_cache
    # A setting the reading uses: everything read again.
    hits.clear()
    monkeypatch.setattr(kpis, "WINDOW_DAYS", kpis.WINDOW_DAYS + 1)
    kpis.compute_kpis(db.conn, "eu", prepare=False, cache_dir=cache)
    assert hits == [False, False]
    db.close()


def test_reset_rollups_reads_the_houses_again(tmp_path):
    db = _db(tmp_path / "history.db")
    cache = kpis.HouseCache(tmp_path / "cache")
    before = cache.key(db.conn, "eu", 110)
    time.sleep(0.01)
    kpis.reset_rollups(db.conn)
    assert cache.key(db.conn, "eu", 110) != before
    db.close()


# -- recalibration after new results of your own auctions -------------------------------
def test_new_own_results_start_a_recalibration(tmp_path, monkeypatch):
    monkeypatch.setattr(kpis.time, "time", lambda: T0.timestamp() + 50 * 3600)
    path = tmp_path / "history.db"
    db = HistoryDB(path)
    _market(db, ALLIANCE)
    db.close()
    statsjob.run(_quiet, _never, str(path), force=True)
    assert not statsjob.run(_quiet, _never, str(path)).ran  # nothing new
    db = HistoryDB(path)
    with write_tx(db.conn):
        mark_own_results(db.conn, 3)
        mark_own_results(db.conn, 2)
    assert own_results_new(db.conn) == 5
    db.close()
    result = statsjob.run(_quiet, _never, str(path))
    assert result.ran and result.own_results == 5 and "recalibrated" in result.text()
    db = HistoryDB(path)
    assert db.get_meta(OWN_RESULTS_KEY) is None
    db.close()
    db = HistoryDB(path)
    with write_tx(db.conn):
        mark_own_results(db.conn, 1)
    db.close()
    off = {"recalibrate_on_own_results": False}
    assert not statsjob.run(_quiet, _never, str(path), analysis=off).ran  # the setting is off
    statsjob.run(_quiet, _never, str(path), analysis={})  # back to the default


def test_results_imported_during_the_run_wait_for_the_next(tmp_path, monkeypatch):
    path = tmp_path / "history.db"
    db = HistoryDB(path)
    _market(db, ALLIANCE, hours=5)
    with write_tx(db.conn):
        mark_own_results(db.conn, 1)
    db.close()
    real = kpis.compute_kpis

    def meanwhile(*args, **kwargs):
        other = HistoryDB(path)
        with write_tx(other.conn):
            mark_own_results(other.conn, 4)
        other.close()
        return real(*args, **kwargs)

    monkeypatch.setattr(kpis, "compute_kpis", meanwhile)
    statsjob.run(_quiet, _never, str(path))
    db = HistoryDB(path)
    assert own_results_new(db.conn) == 5
    db.close()


# -- performance history ----------------------------------------------------------------
def test_job_runs_are_kept_and_summed_up(tmp_path, monkeypatch):
    now = 1_800_000_000
    perflog.record(tmp_path, "download", 30, "ok", 1000, 0.5, at=now - 600)
    perflog.record(tmp_path, "download", 50, "ok", 1000, 40, at=now - 300)
    perflog.record(tmp_path, "statistics", 120, "failed", 0, 0, "boom", at=now - 100)
    perflog.record(tmp_path, "download", 10, "ok", at=now - 3 * 86400)  # too old
    rows = {s["job"]: s for s in perflog.summary(tmp_path, now)}
    assert rows["download"]["runs"] == 2 and rows["download"]["median"] == 40
    assert rows["statistics"]["failed"] == 1
    text = perflog.summary_text(tmp_path, now)
    assert "Download: 2 run(s)" in text and "SLOW" in text and "1 failed" in text
    monkeypatch.setattr(perflog, "PERF_KEEP", 3)
    for i in range(10):
        perflog.record(tmp_path, "backup", 1, at=now + i, detail="x" * 500)
    assert len(perflog.load(tmp_path)) <= 2 * 3 + 10
    (perflog.path(tmp_path)).open("a").write("{cut by a crash\n")
    assert perflog.load(tmp_path)  # a broken line is skipped


def test_a_job_process_records_its_runs_and_lock_wait(tmp_path):
    job = JobProcess("test", "test_background:slow_job", perf_dir=tmp_path)
    cancel = threading.Event()
    try:
        job.run({"steps": 2})
        threading.Timer(0.5, cancel.set).start()
        with pytest.raises(Cancelled):
            job.run({"steps": 100}, cancel=cancel)
    finally:
        job.stop()
    runs = perflog.load(tmp_path)
    assert [r["outcome"] for r in runs] == ["ok", "stopped"]
    assert runs[0]["job"] == "test" and runs[0]["seconds"] > 0


def test_write_transactions_count_their_lock_wait(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    perflog.take_lock_wait()
    with write_tx(db.conn):
        pass
    assert perflog.take_lock_wait() >= 0
    db.close()


def test_scans_saved_after_a_cached_run_reach_the_statistics(tmp_path, monkeypatch):
    """End to end: the statistics job with the cache, then one more download."""
    monkeypatch.setattr(kpis.time, "time", lambda: T0.timestamp() + 60 * 3600)
    path = tmp_path / "history.db"
    db = HistoryDB(path)
    _market(db, ALLIANCE)
    _market(db, HORDE)
    db.close()
    statsjob.run(_quiet, _never, str(path), force=True)
    assert list((tmp_path / "work" / "house-cache").glob("*.pickle"))
    db = HistoryDB(path)
    _market(db, ALLIANCE, hours=45)
    hours = sorted({t - t % 3600 for (t,) in db.conn.execute("SELECT taken_at FROM snapshots")
                    if t > (T0 + timedelta(hours=40)).timestamp()})
    with write_tx(db.conn):
        db.mark_stats_pending("eu", hours)
    db.close()
    cached = statsjob.run(_quiet, _never, str(path))
    assert cached.ran
    with_cache = _kpis(path)
    import shutil
    shutil.rmtree(tmp_path / "work" / "house-cache")
    statsjob.run(_quiet, _never, str(path), force=True)
    assert _kpis(path) == with_cache


def _kpis(path):
    conn = dbfiles.connect(path)
    try:
        cols = [r[1] for r in conn.execute("PRAGMA table_info(item_kpis)")
                if r[1] != "computed_at"]
        return sorted(conn.execute(f"SELECT {', '.join(cols)} FROM item_kpis").fetchall(),
                      key=repr)
    finally:
        conn.close()
