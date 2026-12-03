"""The data status light of every screen (freshness.py)."""
import time

from auction_forever import freshness
from auction_forever.freshness import GREEN, ORANGE, RED, JobState, WorkState, light

NOW = 1_000_000.0


def jobs(**states):
    out = {name: JobState() for name in freshness.JOBS}
    out.update(states)
    return out


def running(step="working", writing=True):
    return JobState(running=True, writing=writing, step=step, since=NOW - 60)


def test_green_when_nothing_runs():
    result = light("market", jobs(), now=NOW, data_time=NOW - 300)
    assert result.color == GREEN
    assert "latest data" in result.tooltip
    assert "Newest scan" in result.tooltip


def test_red_while_a_job_it_reads_from_writes():
    result = light("market", jobs(stats=running("computing the selling statistics")), now=NOW)
    assert result.color == RED
    assert "computing the selling statistics" in result.tooltip


def test_orange_while_a_job_before_it_runs():
    # the download fetches: the statistics run again afterwards
    result = light("opportunities", jobs(download=running("downloading auction houses",
                                                          writing=False)), now=NOW)
    assert result.color == ORANGE
    assert "then the statistics runs again" in result.tooltip


def test_orange_when_queued_and_red_wins_over_orange():
    queued = light("opportunities", jobs(stats=JobState(pending=True)), now=NOW)
    assert queued.color == ORANGE
    both = light("market", jobs(stats=running(), download=JobState(pending=True)), now=NOW)
    assert both.color == RED


def test_download_fetching_is_orange_saving_is_red():
    fetching = light("auctions", jobs(download=running("downloading auction houses",
                                                       writing=False)), now=NOW)
    assert fetching.color == ORANGE
    snapshot = (type("Run", (), {"started": NOW - 30, "finished": None,
                                 "phase": "saving the new scans"})(), 0)
    saving = light("auctions", jobs(download=freshness.download_state(snapshot)), now=NOW)
    assert saving.color == RED


def test_screens_that_do_not_read_a_job_ignore_it():
    assert light("portfolio", jobs(download=running()), now=NOW).color == ORANGE  # via stats
    assert light("downloads", jobs(stats=running()), now=NOW).color == GREEN
    assert light("settings", jobs(stats=running(), download=running()), now=NOW).color == GREEN


def test_maintenance_and_screen_tasks_and_loading_are_red():
    assert light("market", jobs(), [("Unify auction houses", "combining")],
                 now=NOW).color == RED
    assert light("myauctions", jobs(), [("Analysing my auctions", "")], now=NOW).color == RED
    assert light("market", jobs(), [("Analysing my auctions", "")], now=NOW).color == GREEN
    assert light("market", jobs(), loading=True, now=NOW).color == RED


def test_short_runs_do_not_flicker():
    quick = JobState(running=True, writing=True, since=NOW - 0.1)
    assert light("ingame", jobs(addon=quick), now=NOW).color == GREEN


def test_a_failed_run_is_orange_until_it_works():
    state = WorkState()
    state.started("stats")
    state.done("stats", "database is locked")
    assert light("market", jobs(stats=state.get("stats")), now=NOW).color == ORANGE
    state.started("stats")
    state.done("stats")
    after = state.get("stats")
    assert after.last_done and after.last_done <= time.time()
    assert light("market", jobs(stats=after), now=NOW).color == GREEN


def test_every_page_has_its_inputs():
    import pytest

    pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)
    from auction_forever.gui import main_window

    for _key, pages in main_window.SECTIONS:
        for key, _text in pages:
            assert key in freshness.SCREEN_INPUTS
    assert "item" in freshness.SCREEN_INPUTS
