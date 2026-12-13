"""PR 5: the daily point-in-time snapshot of the item statistics."""

import sqlite3

import pytest

from auction_forever import kpisnapshot, tuning
from auction_forever.history import HistoryDB

DAY = 86400
NOW = 1_767_300_000


def kpi(conn, item, rec, demand, at, region="eu", scope="pve_horde"):
    conn.execute("DELETE FROM item_kpis WHERE item_id = ? AND region = ? AND scope = ?",
                 (item, region, scope))
    conn.execute("INSERT INTO item_kpis (region, scope, item_id, suffix, computed_at,"
                 " window_hours, grade, rec_price, demand_24h_p50, p50) VALUES"
                 " (?, ?, ?, '', ?, 336, 'B', ?, ?, ?)", (region, scope, item, at, rec, demand,
                                                         rec))


def recompute(conn, at, region="eu", scope="pve_horde"):
    """A statistics run computes every item of a market again (same computed_at)."""
    conn.execute("UPDATE item_kpis SET computed_at = ? WHERE region = ? AND scope = ?",
                 (at, region, scope))


def test_one_picture_a_day_never_changed_nor_filled_in_later(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    c = db.conn
    kpi(c, 1, 100, 5.0, NOW)          # traded: kept
    kpi(c, 2, 200, 0.2, NOW)          # rarely sold: left out ...
    kpi(c, 3, 300, 0.2, NOW)          # ... unless it is yours
    kpi(c, 4, None, 9.0, NOW)         # no recommended price: left out
    c.execute("INSERT INTO my_inventory (region, character, item_id, suffix, location, count,"
              " updated_at) VALUES ('eu', 'Me', 3, '', 'bags', 1, ?)", (NOW,))
    run = kpisnapshot.begin_run(NOW)
    assert kpisnapshot.write(c, now=NOW + 60, run=run) == 2
    # later the same day: a new run does not change the day's picture
    kpi(c, 1, 150, 5.0, NOW + 3600)
    recompute(c, NOW + 3600)
    assert kpisnapshot.write(c, now=NOW + 3660, run=kpisnapshot.begin_run(NOW + 3600)) == 0
    day = (NOW + 60) // DAY
    first = kpisnapshot.at(c, "eu", "pve_horde", 1, day)
    assert first["rec_price"] == 100 and first["computed_at"] == NOW
    assert first["version"] and len(first["version"].split()[1]) == 12
    assert first["run_id"] == run["run_id"] and first["available_at"] == NOW + 60
    assert kpisnapshot.at(c, "eu", "pve_horde", 2, day) is None
    assert kpisnapshot.at(c, "eu", "pve_horde", 3, day)["rec_price"] == 300
    # next day: a new picture; the past day keeps its own, a missed day stays empty
    recompute(c, NOW + 2 * DAY)
    assert kpisnapshot.write(c, now=NOW + 2 * DAY + 60,
                             run=kpisnapshot.begin_run(NOW + 2 * DAY)) == 2
    assert kpisnapshot.at(c, "eu", "pve_horde", 1, day + 2)["rec_price"] == 150
    assert kpisnapshot.at(c, "eu", "pve_horde", 1, day)["rec_price"] == 100
    assert kpisnapshot.at(c, "eu", "pve_horde", 1, day + 1) is None
    # older than SNAPSHOT_DAYS: dropped, with the runs nothing points to any more
    later = NOW + (kpisnapshot.SNAPSHOT_DAYS + 1) * DAY
    recompute(c, later)
    kpisnapshot.write(c, now=later + 60, run=kpisnapshot.begin_run(later))
    assert kpisnapshot.at(c, "eu", "pve_horde", 1, day) is None
    assert kpisnapshot.run(c, run["run_id"]) is None
    db.close()


def test_only_the_markets_the_run_computed_are_pictured(tmp_path, monkeypatch):
    """Review P1-16: two markets; after a settings change only one is computed
    again. The other gets no row that day (nothing made up), and each row
    carries the settings of the run that computed it, read when it started."""
    db = HistoryDB(tmp_path / "history.db")
    c = db.conn
    for item in (1, 2):
        kpi(c, item, 100, 5.0, NOW, "eu", "pve_horde")
        kpi(c, item, 500, 5.0, NOW, "us", "pve_alliance")
    old = dict(tuning.current())
    first = kpisnapshot.begin_run(NOW)
    assert kpisnapshot.write(c, now=NOW + 60, run=first) == 4
    # a setting changes; the next day only the eu market is computed again
    changed = dict(old, kpi_snapshot_min_demand=2.0)
    monkeypatch.setattr(tuning, "current", lambda: changed)
    second = kpisnapshot.begin_run(NOW + DAY)
    # the setting changes again while the run computes: the run keeps what it read
    monkeypatch.setattr(tuning, "current", lambda: dict(old, kpi_snapshot_min_demand=9.0))
    recompute(c, NOW + DAY, "eu", "pve_horde")
    assert kpisnapshot.write(c, now=NOW + DAY + 60, run=second) == 2
    d0, d1 = (NOW + 60) // DAY, (NOW + DAY + 60) // DAY
    assert kpisnapshot.at(c, "us", "pve_alliance", 1, d1) is None        # untouched market
    assert kpisnapshot.at(c, "us", "pve_alliance", 1, d0)["run_id"] == first["run_id"]
    eu = kpisnapshot.at(c, "eu", "pve_horde", 1, d1)
    assert eu["run_id"] == second["run_id"]
    assert eu["version"].split()[1] == kpisnapshot.settings_hash(changed) != \
        kpisnapshot.settings_hash(old)
    info = kpisnapshot.run(c, second["run_id"])
    assert info["settings"]["kpi_snapshot_min_demand"] == 2.0            # whole, recoverable
    assert info["scopes"] == [{"region": "eu", "scope": "pve_horde", "computed_at": NOW + DAY,
                               "items": 2}]
    assert info["started_at"] == NOW + DAY and info["published_at"] == NOW + DAY + 60
    assert kpisnapshot.run(c, first["run_id"])["settings"]["kpi_snapshot_min_demand"] == \
        old["kpi_snapshot_min_demand"]
    db.close()


def test_a_replay_never_sees_a_snapshot_before_it_was_available(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    c = db.conn
    kpi(c, 1, 100, 5.0, NOW)
    published = NOW + 900          # computed at NOW, published 15 min later
    kpisnapshot.write(c, now=published, run=kpisnapshot.begin_run(NOW))
    day = published // DAY
    assert kpisnapshot.at(c, "eu", "pve_horde", 1, day, as_of=published - 1) is None
    assert kpisnapshot.at(c, "eu", "pve_horde", 1, day, as_of=published)["rec_price"] == 100
    assert kpisnapshot.known_at(c, "eu", "pve_horde", 1, published - 1) is None
    # the next day's picture is not seen before it is published either
    kpi(c, 1, 120, 5.0, NOW + DAY)
    kpisnapshot.write(c, now=NOW + DAY + 900, run=kpisnapshot.begin_run(NOW + DAY))
    assert kpisnapshot.known_at(c, "eu", "pve_horde", 1, NOW + DAY + 899)["rec_price"] == 100
    assert kpisnapshot.known_at(c, "eu", "pve_horde", 1, NOW + DAY + 900)["rec_price"] == 120
    db.close()


def test_a_stopped_write_leaves_nothing_half_done(tmp_path, monkeypatch):
    db = HistoryDB(tmp_path / "history.db")
    c = db.conn
    kpi(c, 1, 100, 5.0, NOW, "eu", "pve_horde")
    kpi(c, 1, 100, 5.0, NOW, "us", "pve_alliance")
    c.commit()
    calls = []
    real = kpisnapshot._own

    def own(*args):
        calls.append(1)
        if len(calls) == 2:          # the second market fails half-way
            raise sqlite3.OperationalError("disk I/O error")
        return real(*args)

    monkeypatch.setattr(kpisnapshot, "_own", own)
    c.execute("BEGIN IMMEDIATE")    # as in the statistics' publish
    c.execute("INSERT OR REPLACE INTO meta VALUES ('published', '1')")
    with pytest.raises(sqlite3.OperationalError):
        kpisnapshot.write(c, now=NOW + 60, run=kpisnapshot.begin_run(NOW))
    c.execute("COMMIT")             # the statistics are published anyway
    assert c.execute("SELECT COUNT(*) FROM kpi_snapshots").fetchone()[0] == 0
    assert c.execute("SELECT COUNT(*) FROM kpi_snapshot_runs").fetchone()[0] == 0
    assert c.execute("SELECT value FROM meta WHERE key = 'published'").fetchone()[0] == '1'
    db.close()
