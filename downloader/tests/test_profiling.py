"""Profiling (profiling.py, the Log page's "Activate profiling") and the
item reads that must use the item index (analysis.py, myauctions.py...)."""

import threading
import time

import pytest

from auction_forever import analysis, background, dbfiles, profiling
from auction_forever.background import JobProcess
from test_analysis import make
from test_kpis import ORE


@pytest.fixture(autouse=True)
def _fast(monkeypatch):
    monkeypatch.setattr(profiling, "SAMPLE_SECONDS", 0.02)
    monkeypatch.setattr(profiling, "MIN_SECONDS", 0.1)
    yield
    profiling.stop()


def _busy_work(seconds: float) -> int:
    end = time.monotonic() + seconds
    n = 0
    while time.monotonic() < end:
        n += sum(i * i for i in range(200))
    return n


def test_a_task_writes_a_report_with_its_steps_and_lines(tmp_path):
    folder = tmp_path / "profiling"
    profiling.start(folder)
    with profiling.task("Analysing my auctions"):
        profiling.note("reading your auctions")
        _busy_work(0.3)
        profiling.note("analysing Ore")
        _busy_work(0.3)
    reports = profiling.reports(folder)
    assert len(reports) == 1 and reports[0].name.endswith("analysing-my-auctions.txt")
    text = reports[0].read_text(encoding="utf-8")
    assert "Task:       Analysing my auctions" in text
    assert "reading your auctions" in text and "analysing Ore" in text
    assert "Where the time goes" in text
    assert "cProfile: top functions" in text and "_busy_work" in text


def test_nothing_is_written_while_profiling_is_off(tmp_path):
    with profiling.task("Statistics") as session:
        assert session is None
        _busy_work(0.2)
    assert profiling.active() is None
    assert not (tmp_path / "profiling").exists()


def test_short_runs_leave_no_report(tmp_path, monkeypatch):
    monkeypatch.setattr(profiling, "MIN_SECONDS", 5)
    profiling.start(tmp_path)
    with profiling.task("Quick"):
        pass
    assert profiling.reports(tmp_path) == []


def test_switching_on_reaches_a_task_already_running(tmp_path):
    started, release = threading.Event(), threading.Event()

    def stuck():
        with profiling.task("Stuck task"):
            started.set()
            while not release.is_set():
                _busy_work(0.01)

    t = threading.Thread(target=stuck)
    t.start()
    started.wait(5)
    profiling.start(tmp_path)          # switched on while it runs
    time.sleep(0.4)
    profiling.stop()                   # off: its report is completed when it ends
    release.set()
    t.join(5)
    (report,) = profiling.reports(tmp_path)
    text = report.read_text(encoding="utf-8")
    assert "profiling switched on while it ran" in text
    assert "only the sampler" in text and "test_profiling.py" not in text.split("--")[0]


def test_a_running_report_is_written_before_the_task_ends(tmp_path, monkeypatch):
    monkeypatch.setattr(profiling, "FLUSH_SECONDS", 0.1)
    profiling.start(tmp_path)
    with profiling.task("Long task"):
        _busy_work(0.5)
        (report,) = profiling.reports(tmp_path)
        assert "still running when written" in _read_while_rewritten(report)


def _read_while_rewritten(path, tries: int = 50) -> str:
    """Read a report the flusher thread keeps replacing (every 0.1 s here):
    on Windows opening it while os.replace swaps it in fails with
    PermissionError (a sharing violation), so try again a moment later."""
    for _ in range(tries - 1):
        try:
            return path.read_text(encoding="utf-8")
        except PermissionError:
            time.sleep(0.02)
    return path.read_text(encoding="utf-8")


def test_job_processes_write_their_own_reports(tmp_path):
    job = JobProcess("statistics", "test_background:slow_job")
    try:
        background.set_profiling(tmp_path)
        assert job.run({"steps": 50}) == {"steps": 50}  # 2.5 s: past MIN_SECONDS
    finally:
        background.set_profiling(None)
        job.stop()
    (report,) = profiling.reports(tmp_path)
    text = report.read_text(encoding="utf-8")
    assert "Task:       Statistics" in text
    assert "working (49 of 50)" in text  # the progress steps of the job


def test_item_reads_use_the_item_index(tmp_path):
    make(tmp_path)
    conn = dbfiles.connect(tmp_path / "history.db")
    plan = conn.execute(
        "EXPLAIN QUERY PLAN SELECT item_id, start_quantity, COUNT(*) FROM auctions"
        " INDEXED BY ix_auctions_item WHERE region='eu' AND house_id IN (1, 2) AND item_id=1"
        " AND COALESCE(suffix, '')='' AND first_seen >= 0 GROUP BY 1, 2").fetchall()
    assert "ix_auctions_item" in str(plan)
    k = {"stack_size": None}
    assert analysis.stack_sizes(conn, "eu", (1, 2), 0, [(ORE, "")]) is not None
    assert analysis.survival_by_band(conn, "eu", (1, 2), ORE, "", k, 2_000_000_000) is not None


def test_my_auctions_analysis_skips_what_only_the_item_sheet_shows(tmp_path):
    make(tmp_path)
    conn = dbfiles.connect(tmp_path / "history.db")
    full = analysis.item_analysis(conn, "eu", ORE, "", "pve_alliance")
    light = analysis.item_analysis(conn, "eu", ORE, "", "pve_alliance", full=False)
    assert full.survival and full.prices
    assert not light.survival and not light.prices
    assert light.horizons == full.horizons and light.book == full.book
    assert light.verdict == full.verdict
