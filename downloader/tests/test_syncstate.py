"""The Download API and Import in-game buttons of the sidebar (syncstate.py)."""
import time

from auction_forever import alerts, syncstate


def at(hour, minute=0, day=7):
    return time.mktime((2026, 12, day, hour, minute, 0, 0, 0, -1))


NOW = at(13, 30)


def test_clock_today_week_and_older():
    assert syncstate.clock(at(13, 5), NOW) == "13:05"
    assert syncstate.clock(at(22, 10, day=5), NOW).endswith("22:10")
    assert syncstate.clock(at(22, 10, day=5), NOW) != "22:10"   # not today: weekday shown
    assert syncstate.clock(at(9, 0, day=1), NOW) == "1 Dec"
    assert syncstate.clock(None, NOW) == "never"


def test_download_colours():
    on_time = syncstate.download_tile(at(13, 20), 15, now=NOW)
    assert (on_time.time, on_time.color, on_time.busy) == ("13:20", "green", False)
    assert on_time.sub == "next ~13:35"
    late = syncstate.download_tile(at(12, 50), 15, now=NOW)        # 40 min > 2 x 15
    assert late.color == "orange"
    stale = syncstate.download_tile(NOW - (alerts.STALE_MINUTES + 1) * 60, 15, now=NOW)
    assert stale.color == "red"
    failed = syncstate.download_tile(at(13, 20), 15, error="timeout", now=NOW)
    assert failed.color == "red" and "timeout" in failed.tooltip
    never = syncstate.download_tile(None, 15, now=NOW)
    assert (never.time, never.color) == ("never", "muted")


def test_download_running_shows_progress():
    tile = syncstate.download_tile(at(13, 20), 15, ("downloading · 2/5 · 0:12", 2, 5), now=NOW)
    assert tile.busy and (tile.done, tile.total) == (2, 5)
    assert tile.sub.startswith("downloading") and tile.color == "green"


def test_addon_colours():
    def tile(copy, **kw):
        return syncstate.addon_tile(copy, NOW - 60, True, 5, now=NOW, **kw)

    assert tile(NOW - 3600).color == "green"
    assert tile(NOW - 5 * 3600).color == "orange"
    assert tile(NOW - 30 * 3600).color == "red"
    assert tile(None).color == "muted"
    assert tile(NOW - 600, state={"problem": "file not found"}).color == "orange"
    busy = tile(NOW - 600, state={"busy": True, "step": "reading the file"}, progress=(3, 10))
    assert busy.busy and busy.sub == "reading the file" and (busy.done, busy.total) == (3, 10)
    assert tile(NOW - 600, state={"next": at(13, 35)}).sub == "next check ~13:35"
    assert tile(NOW - 600, state={"pending": True}).sub == "after the download"


def test_addon_not_configured_opens_settings():
    tile = syncstate.addon_tile(None, None, False, 5, now=NOW)
    assert not tile.configured and tile.color == "muted" and "Settings" in tile.tooltip


def test_thresholds_are_settings():
    from auction_forever import tuning

    keys = {p.key for p in tuning.PARAMS}
    assert {"sync_api_late_intervals", "sync_ingame_fresh_hours",
            "sync_ingame_old_hours"} <= keys
