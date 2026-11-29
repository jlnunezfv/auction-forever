import math
import sqlite3
from datetime import datetime, timedelta, timezone

from auction_forever import kpis, storage
from auction_forever.downloader import House
from auction_forever.history import HistoryDB

T0 = datetime(2026, 11, 1, 10, 5, tzinfo=timezone.utc)
ALLIANCE = House(110, "Alliance Auction House", "alliance", 2)
ALLIANCE2 = House(111, "Alliance Auction House 2", "alliance", 2)
HORDE = House(113, "Horde Auction House", "horde", 2)
ORE = 3858


def com(auction_id, qty, price, time_left="VERY_LONG", item=ORE):
    return {"id": auction_id, "item": {"id": item}, "quantity": qty, "unit_price": price,
            "time_left": time_left}


def kpi(conn, scope, item=ORE):
    conn.row_factory = sqlite3.Row
    return conn.execute("SELECT * FROM item_kpis WHERE scope=? AND item_id=?",
                        (scope, item)).fetchone()


def test_helpers():
    assert kpis.weighted_percentiles({10: 1, 20: 1, 30: 1, 40: 1}, [.25, .5, .75, .9]) == \
        [10, 20, 30, 40]
    assert kpis.weighted_percentiles({}, [.5]) == [None]
    assert kpis.isotonic_non_increasing([0.9, 0.5, 0.7, 0.2], [1, 1, 1, 1]) == \
        [0.9, 0.6, 0.6, 0.2]
    assert kpis.wilson_width(50, 100) < 0.2
    assert math.isclose(kpis.weighted_hours(10_000), 168 / math.log(2), rel_tol=1e-3)


def _market(db, house, hours=40):
    """Every hour: one stack of 10 or 11 at 100c sells (different sizes, so it
    does not look like a re-post), one at 150c sits there
    unsold, one at 500c is cancelled and re-posted at the same price."""
    relist_id = 900_000
    for h in range(hours):
        listed = [com(10_000 + h, 10 + h % 2, 100),  # bought before the next scan
                  com(1, 5, 150),                     # never sells
                  com(relist_id + h, 3, 500)]         # cancelled and re-posted
        db.record("eu", house, listed, T0 + timedelta(hours=h))


def test_kpis_from_a_simple_market(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    _market(db, ALLIANCE)
    _market(db, HORDE)
    assert db.needs_kpis()
    assert db.compute_kpis("eu") > 0
    assert not db.needs_kpis()
    conn = sqlite3.connect(tmp_path / "history.db")
    k = kpi(conn, "house:110")
    # Genuine sales were all at 100c; the 500c "sales" were re-posts.
    assert (k["p25"], k["p50"], k["p90"]) == (100, 100, 100)
    assert k["cancel_pct"] > 0.2
    assert k["floor_price"] == 100
    assert k["max_price"] == 100   # capped by P90
    assert k["current_min"] == 100 and k["price_vs_usual"] == 1.0
    assert 9 < k["velocity"] < 11   # about 10 units per hour
    assert k["units_cheaper"] == 0
    assert 0 < k["p_sold_8h"] < k["p_sold_24h"] <= 1
    assert k["grade"] == "B"        # 39 hours, 78 ended auctions
    assert k["best_hour"] is not None
    assert k["hours_to_sell"] == 1
    assert k["days_of_supply"] is not None and k["days_of_supply"] < 1
    # Factions pool their houses; "all" is the region.
    assert kpi(conn, "alliance")["p50"] == 100
    assert kpi(conn, "horde")["ended_auctions"] == k["ended_auctions"]
    assert kpi(conn, "all")["ended_auctions"] == 2 * k["ended_auctions"]
    conn.close()
    stats = kpis.load_core(db.conn, "eu")
    assert set(stats) == {"house:110", "house:113", "alliance", "horde", "all"}
    assert stats["alliance"][ORE][0] == 100
    db.close()


def test_undercut_listing_marks_cancellation(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    # A cheap stack stays listed the whole time; an expensive one vanishes.
    db.record("eu", ALLIANCE, [com(1, 5, 100), com(2, 5, 300)], T0)
    db.record("eu", ALLIANCE, [com(1, 5, 100)], T0 + timedelta(hours=1))
    db.compute_kpis("eu")
    conn = sqlite3.connect(tmp_path / "history.db")
    k = kpi(conn, "house:110")
    assert k["cancel_pct"] == 1.0
    assert k["p50"] is None and k["max_price"] is None
    assert k["grade"] == "C"
    conn.close()
    db.close()


def test_long_gap_is_left_out(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    db.record("eu", ALLIANCE, [com(1, 5, 100), com(2, 5, 100)], T0)
    db.record("eu", ALLIANCE, [com(2, 5, 100)], T0 + timedelta(hours=5))  # PC was off
    db.compute_kpis("eu")
    conn = sqlite3.connect(tmp_path / "history.db")
    k = kpi(conn, "house:110")
    assert k["ended_auctions"] == 0 and k["sold_units"] == 0
    conn.close()
    db.close()


def test_queue_limits_max_price(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    # Sales spread between 100 and 200c, then a deep book at 110c.
    for h in range(30):
        price = 100 + (h % 11) * 10
        listed = [com(10_000 + h, 2 + h % 2, price)]
        if h == 29:
            listed += [com(5, 1000, 110), com(6, 10, 130)]
        db.record("eu", ALLIANCE, listed, T0 + timedelta(hours=h))
    db.compute_kpis("eu")
    conn = sqlite3.connect(tmp_path / "history.db")
    k = kpi(conn, "house:110")
    assert k["p90"] >= 180
    assert k["max_price"] == 109   # demand (~12 units in 8 h) cannot clear 1000 units
    assert k["units_cheaper"] == 0
    conn.close()
    db.close()


def test_stats_in_exports(tmp_path):
    stats = {"house:110": {ORE: (100, 90, 0.8312, 0.99, "B", 10.456, 0.123, 0, 1.0)},
             "alliance": {ORE: (100, 90, 0.8, 0.99, "B", 10.0, 0.1, 0, 1.0)},
             "all": {ORE: (100, 90, 0.8, 0.99, "A", 20.0, None, 0, None)}}
    houses = {110: storage.summarize(ALLIANCE, [com(1, 5, 100)], [])}
    storage.write_latest(tmp_path, "eu", houses, T0, stats=stats)
    lua = (tmp_path / "latest" / "AuctionForeverData.lua").read_text()
    assert "stats = {" in lua
    assert f"[{ORE}] = {{100, 90, 0.83, 0.99, \"B\", 10.46, 0.1, 0, 1.0}}," in lua
    assert f"[{ORE}] = {{100, 90, 0.8, 0.99, \"A\", 20.0, nil, 0, nil}}," in lua
    import json
    doc = json.loads((tmp_path / "latest" / "eu_prices.json").read_text())
    assert doc["stats"]["fields"][0] == "max_price"
    assert doc["stats"]["houses"]["110"][str(ORE)][4] == "B"
    assert doc["stats"]["factions"]["alliance"][str(ORE)][0] == 100
