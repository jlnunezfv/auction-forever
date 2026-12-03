"""Old scans keep one per house and day, old market hours one row per day
(HistoryDB.thin_scans, thin_market_hours)."""

from datetime import timedelta

from auction_forever import downloader
from auction_forever.config import Config
from auction_forever.history import HistoryDB
from test_kpis import ALLIANCE, HORDE, T0, _market

LATER = T0 + timedelta(days=40)  # every scan below is older than 30 days then


def _db(tmp_path, hours=50):
    db = HistoryDB(tmp_path / "history.db")
    _market(db, ALLIANCE, hours=hours)  # 1 Nov 10:05 to 3 Nov 11:05: three days
    _market(db, HORDE, hours=hours)
    db.unify_factions()
    return db


def _count(db, sql, *args):
    return db.conn.execute(sql, args).fetchone()[0]


def test_old_scans_keep_the_first_of_each_house_and_day(tmp_path):
    db = _db(tmp_path)
    market_rows = sorted(db.conn.execute("SELECT * FROM faction_item_hourly"))
    assert db.thin_scans(0, LATER) == 0  # 0 keeps every scan
    assert db.thin_scans(30, LATER) == 2 * (50 - 3)
    kept = sorted(db.conn.execute("SELECT house_id, taken_at FROM snapshots"))
    assert kept == sorted((h.id, int((T0 + timedelta(hours=x)).timestamp()))
                          for h in (ALLIANCE, HORDE) for x in (0, 14, 38))
    assert _count(db, "SELECT COUNT(DISTINCT snapshot_id) FROM item_snapshots") == 6
    assert _count(db, "SELECT COUNT(*) FROM item_snapshots WHERE snapshot_id NOT IN"
                      " (SELECT id FROM snapshots)") == 0
    # The market sums stay, and are not rebuilt from the few scans left.
    assert not db.needs_unify()
    db.unify_factions()
    assert sorted(db.conn.execute("SELECT * FROM faction_item_hourly")) == market_rows
    assert db.thin_scans(30, LATER) == 0  # done once
    db.close()


def test_old_market_hours_become_one_row_per_day(tmp_path):
    db = _db(tmp_path)
    before = {r[0]: r[1:] for r in db.conn.execute(
        "SELECT faction, SUM(new_auctions), SUM(ended_auctions), MAX(houses)"
        " FROM faction_hourly GROUP BY faction")}
    prices = {r[0]: r[1] for r in db.conn.execute(
        "SELECT faction, AVG(min_price) FROM faction_item_hourly GROUP BY faction")}
    assert db.thin_market_hours(30, LATER) == 3
    for table in ("faction_hourly", "faction_item_hourly"):
        assert _count(db, f"SELECT COUNT(*) FROM {table} WHERE hour % 86400 != 0") == 0
        assert _count(db, f"SELECT COUNT(DISTINCT hour) FROM {table}") == 3
    after = {r[0]: r[1:] for r in db.conn.execute(
        "SELECT faction, SUM(new_auctions), SUM(ended_auctions), MAX(houses)"
        " FROM faction_hourly GROUP BY faction")}
    assert after == before  # new and ended auctions are added up
    for faction, price in db.conn.execute(
            "SELECT faction, AVG(min_price) FROM faction_item_hourly GROUP BY faction"):
        assert abs(price - prices[faction]) < 1
    assert not db.needs_unify()  # the start does not rebuild them by the hour
    assert db.thin_market_hours(30, LATER) == 0
    db.close()


def test_recent_days_are_not_touched(tmp_path):
    db = _db(tmp_path, hours=10)
    soon = T0 + timedelta(days=5)
    assert db.thin_scans(30, soon) == 0 and db.thin_market_hours(90, soon) == 0
    assert _count(db, "SELECT COUNT(*) FROM snapshots") == 20
    assert _count(db, "SELECT COUNT(*) FROM faction_hourly") == 20
    db.close()


def test_scans_stay_while_their_single_auctions_do():
    cfg = Config(keep_scan_days=30, keep_auction_days=60)
    assert downloader.scan_days(cfg) == 62
    assert downloader.scan_days(Config(keep_scan_days=30, keep_auction_days=0)) == 30
    assert downloader.scan_days(Config(keep_scan_days=0)) == 0
