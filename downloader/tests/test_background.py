"""The parallel background work (background.py, sandbox.py, statsjob.py):
jobs side by side, statistics computed aside and published at once, no
lost or double-counted data when several processes write."""

import shutil
import sqlite3
import threading
import time

import pytest

from auction_forever import background, dbfiles, kpis, sandbox, statsjob
from auction_forever.background import Cancelled, JobProcess, Runner, WorkGate
from auction_forever.dbtx import stats_tx
from auction_forever.history import HistoryDB, write_tx
from auction_forever.downloader import House
from test_kpis import ALLIANCE, HORDE, T0, _market


def _db_with_market(path, pending=True):
    db = HistoryDB(path)
    _market(db, ALLIANCE)
    _market(db, HORDE)
    if pending:
        hours = sorted({int(r[0]) - int(r[0]) % 3600
                        for r in db.conn.execute("SELECT taken_at FROM snapshots")})
        with write_tx(db.conn):
            db.mark_stats_pending("eu", hours)
    db.close()


def _kpis(path):
    conn = dbfiles.connect(path)
    try:
        cols = [r[1] for r in conn.execute("PRAGMA table_info(item_kpis)")
                if r[1] != "computed_at"]
        return sorted(conn.execute(f"SELECT {', '.join(cols)} FROM item_kpis").fetchall(),
                      key=repr)
    finally:
        conn.close()


def _quiet(*_args):
    pass


def _never():
    return False


# -- statistics computed aside -------------------------------------------------------
def test_sandbox_gives_the_same_statistics_as_computing_in_place(tmp_path, monkeypatch):
    monkeypatch.setattr(kpis.time, "time", lambda: T0.timestamp() + 50 * 3600)
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    _db_with_market(tmp_path / "a" / "history.db")
    shutil.copy(tmp_path / "a" / "history.db", tmp_path / "b" / "history.db")

    db = HistoryDB(tmp_path / "a" / "history.db")
    db.unify_factions()
    db.refresh_latest_totals()
    in_place = db.compute_kpis("eu")
    db.close()
    result = statsjob.run(_quiet, _never, str(tmp_path / "b" / "history.db"))
    assert result.ran and result.rows == in_place > 0 and not result.more_pending
    assert _kpis(tmp_path / "a" / "history.db") == _kpis(tmp_path / "b" / "history.db")
    db = HistoryDB(tmp_path / "b" / "history.db")
    assert db.stats_pending() is None and not db.needs_kpis()
    assert db.conn.execute("SELECT COUNT(*) FROM faction_hourly").fetchone()[0] > 0
    db.close()
    assert not (tmp_path / "b" / "work" / "stats-work.db").exists()  # scratch removed


def test_sandbox_cannot_change_the_real_database(tmp_path):
    _db_with_market(tmp_path / "history.db")
    with sandbox.open_sandbox(tmp_path / "history.db", tmp_path / "work") as box:
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            box.execute("DELETE FROM snapshots")
        box.execute("DELETE FROM item_kpis")  # its own copy: allowed


def test_window_sees_old_statistics_until_publish(tmp_path):
    db_path = tmp_path / "history.db"
    _db_with_market(db_path)
    statsjob.run(_quiet, _never, str(db_path))
    before = _kpis(db_path)
    assert before
    with sandbox.open_sandbox(db_path, tmp_path / "work") as box:
        box.execute("DELETE FROM item_kpis")
        box.commit()  # held: the sandbox's own transaction goes on
        assert _kpis(db_path) == before  # a reader of history.db sees nothing yet
        sandbox.publish(box, db_path)
    assert _kpis(db_path) == []  # all at once


def test_snapshot_is_consistent_while_others_write(tmp_path):
    """Reads in the sandbox see history.db as it was when it opened."""
    db_path = tmp_path / "history.db"
    _db_with_market(db_path)
    with sandbox.open_sandbox(db_path, tmp_path / "work") as box:
        n = box.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0]
        other = HistoryDB(db_path)
        _market(other, House(115, "Alliance Auction House", "alliance", 2), hours=3)
        other.close()
        assert box.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0] == n


def test_scans_saved_during_the_statistics_are_computed_next_time(tmp_path):
    db_path = tmp_path / "history.db"
    _db_with_market(db_path)
    marked = []

    def progress(text, done=None, total=None):
        if text.startswith("publishing") and not marked:
            other = HistoryDB(db_path)  # a download saves while the job runs
            with write_tx(other.conn):
                other.mark_stats_pending("eu", [123 * 3600])
            other.close()
            marked.append(1)

    result = statsjob.run(progress, _never, str(db_path))
    assert result.ran and result.more_pending
    db = HistoryDB(db_path)
    assert 123 * 3600 in db.stats_pending()["hours"]["eu"]
    db.close()
    again = statsjob.run(_quiet, _never, str(db_path))
    assert again.ran and not again.more_pending


def test_stopped_statistics_publish_nothing(tmp_path):
    db_path = tmp_path / "history.db"
    _db_with_market(db_path)
    calls = []

    def cancelled():
        calls.append(1)
        return len(calls) > 5

    with pytest.raises(Cancelled):
        statsjob.run(_quiet, cancelled, str(db_path))
    db = HistoryDB(db_path)
    assert db.stats_pending() is not None  # still waiting
    assert db.conn.execute("SELECT COUNT(*) FROM item_kpis").fetchone()[0] == 0
    db.close()
    assert not (tmp_path / "work" / "stats-work.db").exists()


def test_house_that_changed_server_type_recombines_everything(tmp_path):
    db_path = tmp_path / "history.db"
    _db_with_market(db_path, pending=False)
    db = HistoryDB(db_path)
    db.set_meta("markets_changed", "1")
    db.close()
    assert statsjob.run(_quiet, _never, str(db_path)).ran
    db = HistoryDB(db_path)
    assert db.get_meta("markets_changed") is None
    db.close()


# -- several writers ----------------------------------------------------------------
def test_a_writer_waits_for_another_process_instead_of_failing(tmp_path):
    db_path = tmp_path / "history.db"
    HistoryDB(db_path).close()
    holding, done = threading.Event(), threading.Event()

    def long_write():
        db = HistoryDB(db_path)
        with write_tx(db.conn):
            db.conn.execute("INSERT OR REPLACE INTO meta VALUES ('a', '1')")
            holding.set()
            time.sleep(1.0)
        db.close()
        done.set()

    threading.Thread(target=long_write).start()
    holding.wait(5)
    db = HistoryDB(db_path)
    db.set_meta("b", "2")  # waits for the other write (no "database is locked")
    assert done.is_set()
    assert db.get_meta("a") == "1" and db.get_meta("b") == "2"
    db.close()


def test_rollups_count_each_auction_once_while_downloads_save(tmp_path):
    """update_rollups reads and writes in one transaction: auctions that end
    while it runs are counted at the next run, never twice."""
    db_path = tmp_path / "history.db"
    _db_with_market(db_path)
    db = HistoryDB(db_path)
    kpis.prepare_kpis(db.conn, "eu")
    total = db.conn.execute("SELECT SUM(ended) FROM kpi_daily").fetchone()[0]
    _market(db, ALLIANCE, hours=45)  # more hours: more ended auctions
    kpis.prepare_kpis(db.conn, "eu")
    kpis.prepare_kpis(db.conn, "eu")  # again: nothing new, nothing added twice
    ended = db.conn.execute("SELECT COUNT(*) FROM auctions WHERE ended_at IS NOT NULL"
                            ).fetchone()[0]
    assert db.conn.execute("SELECT SUM(ended) FROM kpi_daily").fetchone()[0] == ended
    assert ended > total
    db.close()


# -- running side by side ----------------------------------------------------------
def test_gate_lets_jobs_run_together_and_maintenance_alone():
    gate = WorkGate()
    order = []
    with gate.shared("download"), gate.shared("stats"):
        assert sorted(gate.running()) == ["download", "stats"]
        steps = []
        t = threading.Thread(target=lambda: _exclusive(gate, order, steps))
        t.start()
        while not steps:
            time.sleep(0.01)
        assert steps[0] == "waiting for the running download, statistics to finish"
        # A job asked for now waits behind the maintenance task.
        late = threading.Thread(target=lambda: _shared(gate, order))
        late.start()
        time.sleep(0.1)
        assert order == []
    t.join(5)
    late.join(5)
    assert order == ["maintenance", "addon"]


def _exclusive(gate, order, steps):
    with gate.exclusive(lambda text, *_a: steps.append(text)):
        order.append("maintenance")


def _shared(gate, order):
    with gate.shared("addon"):
        order.append("addon")


def test_runner_merges_requests_made_while_it_runs():
    gate = WorkGate()
    runs, done = [], []
    started = threading.Event()

    def work(cancel):
        runs.append(1)
        started.set()
        time.sleep(0.2)
        return len(runs)

    runner = Runner("stats", gate, work, lambda result, error: done.append((result, error)))
    runner.start()
    runner.request()
    started.wait(5)
    for _ in range(5):
        runner.request()  # while it runs: one more run, not five
    end = time.time() + 5
    while len(done) < 2 and time.time() < end:
        time.sleep(0.02)
    time.sleep(0.3)
    runner.stop()
    assert done == [(1, ""), (2, "")]


def test_runner_reports_failure_and_goes_on():
    gate = WorkGate()
    done = []
    runner = Runner("addon", gate, lambda cancel: 1 / 0,
                    lambda result, error: done.append((result, error)))
    runner.run_once()
    runner.run_once()
    assert done == [(None, "division by zero")] * 2
    assert not gate.busy()


def slow_job(progress, cancelled, steps=50):
    """Used by the tests below, in a child process."""
    for i in range(steps):
        progress("working", i, steps)
        if cancelled():
            raise Cancelled("stopped")
        time.sleep(0.05)
    return {"steps": steps}


def test_job_runs_in_another_process_with_progress():
    job = JobProcess("test", "test_background:slow_job")
    seen = []
    try:
        assert job.run({"steps": 3}, progress=lambda *a: seen.append(a)) == {"steps": 3}
        assert seen[-1] == ("working", 2, 3)
        assert job.run({"steps": 1}) == {"steps": 1}  # the same process again
    finally:
        job.stop()


def test_job_can_be_cancelled():
    job = JobProcess("test", "test_background:slow_job")
    cancel = threading.Event()
    try:
        threading.Timer(0.5, cancel.set).start()
        with pytest.raises(Cancelled):
            job.run({"steps": 200}, cancel=cancel)
        assert job.run({"steps": 1}) == {"steps": 1}  # still usable
    finally:
        job.stop()


def test_settings_reach_the_background_module():
    from auction_forever import tuning

    tuning.apply({"busy_seconds": 30, "addon_check_minutes": 2, "log_seconds": 10,
                  "stats_min_gap_minutes": 5})
    try:
        assert background.BUSY_SECONDS == 30 and background.ADDON_CHECK_MINUTES == 2
        assert background.LOG_SECONDS == 10 and background.STATS_MIN_GAP_MINUTES == 5
    finally:
        tuning.apply({})
    assert background.BUSY_SECONDS == 600


# -- the download takes no write lock while downloading ------------------------------
def test_download_holds_no_write_lock_while_downloading(tmp_path):
    from auction_forever.config import Config
    from auction_forever.downloader import Downloader
    from test_downloader import FakeClient

    db_path = tmp_path / "history.db"
    free = []
    probe = threading.Lock()  # the download threads probe one at a time

    class Probe(FakeClient):
        def get(self, path, **kw):
            if path.rsplit("/", 1)[-1].isdigit() and db_path.exists():
                with probe:
                    self._probe(path)
            return super().get(path, **kw)

        def _probe(self, path):
            conn = sqlite3.connect(db_path, timeout=0)
            try:
                conn.execute("BEGIN IMMEDIATE")  # fails if a write is going on
                conn.rollback()
                free.append(path)
            finally:
                conn.close()

    cfg = Config(client_id="a", client_secret="b", data_dir=str(tmp_path))
    downloader = Downloader(cfg, client=Probe())
    downloader.run_once()
    downloader._last_modified.clear()
    downloader.client.last_modified = "Sun, 29 Nov 2026 11:00:00 GMT"
    assert downloader.run_once().houses_saved == 0  # same content: nothing new
    downloader.close()
    assert len(free) >= 6
    assert not list(tmp_path.rglob("*.tmp"))  # temporary raw files cleaned up


def test_runner_tells_when_it_is_queued():
    import threading

    from auction_forever.background import Runner, WorkGate

    release = threading.Event()
    started = threading.Event()

    def work(_cancel):
        started.set()
        release.wait(5)

    runner = Runner("stats", WorkGate(), work)
    assert not runner.pending()
    runner.start()
    runner.request()
    assert started.wait(5)
    assert runner.is_running() and not runner.pending()
    runner.request()  # a download saved meanwhile: one more run
    assert runner.pending()
    release.set()
    runner.stop()


def test_stats_write_waits_for_a_short_write_of_another_process(tmp_path):
    """stats_tx takes stats.db's write lock first: a download's short
    transaction (BEGIN IMMEDIATE locks every attached file) arriving after
    the job's first read makes the download wait, not the job fail."""
    a = HistoryDB(tmp_path / "history.db")
    b = HistoryDB(tmp_path / "history.db")
    done = []

    def other_process():
        with b.conn:  # implicit BEGIN IMMEDIATE, as history.py's set_meta etc.
            b.conn.execute("INSERT OR REPLACE INTO meta VALUES ('x', '1')")
            time.sleep(1.0)  # still holding the locks when the job writes
        done.append(True)

    with stats_tx(a.conn):
        a.conn.execute("SELECT COUNT(*) FROM kpi_rollup_state").fetchone()
        t = threading.Thread(target=other_process)
        t.start()
        time.sleep(0.3)
        a.conn.execute("INSERT INTO kpi_rollup_state (region, house_id) VALUES ('eu', 1)")
    t.join(10)
    assert done == [True]
    assert a.conn.execute("SELECT COUNT(*) FROM kpi_rollup_state").fetchone()[0] == 1
    a.close()
    b.close()
