"""The 2026-12 quant review: exact expiry clock, in-game timing, calibration,
survival model, gold-per-hour objective, flips, grades, backtest, DP plan and
batch crafting."""

import math
import sqlite3
from datetime import datetime, timedelta, timezone

from auction_forever import intrahour, saleclock
from auction_forever.downloader import House
from auction_forever.history import HistoryDB

T0 = datetime(2026, 11, 29, 10, 0, tzinfo=timezone.utc)
HOUSE = House(114, "Horde Auction House", "horde", 2)
H = 3600


def a(auction_id, item, qty, time_left="LONG", buyout=None):
    return {"id": auction_id, "item": {"id": item}, "quantity": qty, "time_left": time_left,
            "buyout": buyout or 100 * qty}


# ---------------------------------------------------------------- 1. exact expiry clock
def test_p_after_bounds():
    t = 1_000_000
    # posted in (t - 1 h, t], 2 h listing: ends in (t + 1 h, t + 2 h]
    assert saleclock.p_after(t - H, t, 2, t, t + H) == 1.0          # gone before any end
    assert saleclock.p_after(t - H, t, 2, t, t + 2 * H) == 0.0      # could all have ended
    assert math.isclose(saleclock.p_after(t - H, t, 2, t, t + 1.5 * H), 0.5)
    # alive at t + 1.5 h: the end is in (t + 1.5 h, t + 2 h]
    assert math.isclose(saleclock.p_after(t - H, t, 2, t + 1.5 * H, t + 1.75 * H), 0.5)


def test_p_sold_adds_the_last_share():
    t = 1_000_000
    assert math.isclose(saleclock.p_sold(t - H, t, 2, t, t + 2 * H, 0.2), 0.2)
    assert saleclock.p_sold(None, t, 2, t, t + H) is None
    assert saleclock.p_sold(t - H, t, None, t, t + H) is None


def test_listed_hours():
    t = 1_000_000
    assert saleclock.listed_hours("MEDIUM", t, t - H) == 2
    assert saleclock.listed_hours("LONG", t, t - H) == 8
    assert saleclock.listed_hours("VERY_LONG", t, t - H) == 24
    assert saleclock.listed_hours("LONG", t, None) is None              # first picture
    assert saleclock.listed_hours("LONG", t, t - 5 * H) is None         # long gap
    assert saleclock.listed_hours_from_life(t, t + 7.5 * H) == 8
    assert saleclock.listed_hours_from_life(t, t + 1.5 * H) == 2
    assert saleclock.listed_hours_from_life(t, t + 15 * H) is None


def test_record_uses_the_listing_time(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    db.record("eu", HOUSE, [a(1, 2589, 1, "LONG")], T0, None)
    # 2 h auctions posted between the pictures: first seen MEDIUM
    db.record("eu", HOUSE, [a(1, 2589, 1, "LONG"), a(2, 2589, 1, "MEDIUM"),
                            a(3, 2589, 1, "MEDIUM")], T0 + timedelta(hours=1), None)
    # 2: gone one hour later (it cannot have run out: posted after T0 + 0 h)
    db.record("eu", HOUSE, [a(1, 2589, 1, "LONG"), a(3, 2589, 1, "MEDIUM")],
              T0 + timedelta(hours=2), None)
    # 3: gone two hours later: it may have run out
    db.record("eu", HOUSE, [a(1, 2589, 1, "LONG")], T0 + timedelta(hours=3), None)
    rows = dict((r[0], r[1:]) for r in db.conn.execute(
        "SELECT auction_id, outcome, listed_h, p_sold FROM auctions"))
    assert rows[2][0] == "sold" and rows[2][1] == 2
    assert rows[3][0] == "unknown" and rows[3][1] == 2
    assert math.isclose(rows[3][2], saleclock.LAST_SHARE)
    db.close()


def test_rollups_use_the_sale_chance(tmp_path, monkeypatch):
    from auction_forever import kpis
    db = HistoryDB(tmp_path / "history.db")
    db.record("eu", HOUSE, [a(1, 7, 9, "LONG")], T0, None)
    db.record("eu", HOUSE, [a(1, 7, 8, "LONG"), a(3, 2589, 4, "MEDIUM")],
              T0 + timedelta(hours=1), None)
    db.record("eu", HOUSE, [a(1, 7, 7, "LONG"), a(3, 2589, 4, "MEDIUM")],
              T0 + timedelta(hours=2), None)
    db.record("eu", HOUSE, [a(1, 7, 6, "LONG")], T0 + timedelta(hours=3), None)
    kpis.prepare_kpis(db.conn, "eu")
    unk = db.conn.execute("SELECT SUM(unk_sold) FROM kpi_daily").fetchone()[0]
    assert math.isclose(unk, 4 * saleclock.LAST_SHARE)
    monkeypatch.setattr(saleclock, "EXACT_CLOCK", False)
    kpis.reset_rollups(db.conn)
    kpis.prepare_kpis(db.conn, "eu")
    unk = db.conn.execute("SELECT SUM(unk_sold) FROM kpi_daily").fetchone()[0]
    assert unk > 4 * saleclock.LAST_SHARE    # the uniform weight of before
    db.close()


# ---------------------------------------------------------------- 11. in-game timing
def test_scan_lag_and_bracket():
    assert intrahour.scan_lag(80, 20, 0, 3600, 1800) == 0.8 * 3600 - 1800
    assert intrahour.scan_lag(10, 5, 0, 3600, 1800) is None
    assert intrahour.bracket([0, 3600, 7200], 4000) == (3600, 7200)
    assert intrahour.bracket([0, 3600, 7200], 9000) is None
    assert intrahour.bracket([0, 10 * 3600], 4000) is None


def _addon_scan(db, scan_id, started, house, rows):
    db.conn.execute(
        "INSERT INTO addon_scans (scan_id, region, house_label, started_at, finished_at,"
        " status, api_house_id, api_final) VALUES (?, 'eu', 'Horde', ?, ?, 'complete', ?, 1)",
        (scan_id, started, started + 60, house))
    db.conn.executemany(
        "INSERT INTO addon_auctions (scan_id, row_no, item_id, quantity, unit_price, buyout,"
        " match, auction_id) VALUES (?,?,?,?,?,?,?,?)",
        [(scan_id, n, item, qty, unit, unit * qty, "matched" if aid else "not_found", aid)
         for n, (item, qty, unit, aid) in enumerate(rows)])
    db.conn.commit()


def test_ingame_scan_times_unknown_auctions(tmp_path, monkeypatch):
    from auction_forever import kpis
    monkeypatch.setattr(intrahour, "API_LAG_AUTO", False)
    monkeypatch.setattr(intrahour, "API_LAG_MIN", 0.0)
    db = HistoryDB(tmp_path / "history.db")
    t = int(T0.timestamp())
    db.record("eu", HOUSE, [a(9, 1, 9, "LONG", 900)], T0, None)
    db.record("eu", HOUSE, [a(9, 1, 8, "LONG", 800), a(2, 2589, 1, "MEDIUM", 100),
                            a(3, 2589, 1, "MEDIUM", 300)], T0 + timedelta(hours=1), None)
    db.record("eu", HOUSE, [a(9, 1, 7, "LONG", 700), a(2, 2589, 1, "MEDIUM", 100),
                            a(3, 2589, 1, "MEDIUM", 300)], T0 + timedelta(hours=2), None)
    db.record("eu", HOUSE, [a(9, 1, 6, "LONG", 600)], T0 + timedelta(hours=3), None)
    before = dict(db.conn.execute("SELECT auction_id, p_sold FROM auctions WHERE item_id=2589"))
    assert math.isclose(before[2], saleclock.LAST_SHARE)
    # in-game scan 10 minutes after the 2 h picture: 2 is gone (no listing at its
    # price), 3 is still there
    _addon_scan(db, "s1", t + 2 * H + 600, 114, [(1, 7, 100, 9), (2589, 1, 300, 3)])
    changed = intrahour.refine(db.conn)
    assert changed == 1
    after = dict(db.conn.execute("SELECT auction_id, p_sold FROM auctions WHERE item_id=2589"))
    assert after[2] > before[2]          # gone before it could all have ended
    assert math.isclose(after[3], before[3])   # alive at s, gone before T1: no news
    assert db.conn.execute("SELECT COUNT(*) FROM auction_bounds").fetchone()[0] == 0
    assert intrahour.refine(db.conn) == 0      # nothing new
    kpis.prepare_kpis(db.conn, "eu")
    db.close()
