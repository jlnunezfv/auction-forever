import sqlite3
from datetime import timedelta

from auction_forever import analysis, kpis
from auction_forever.history import HistoryDB
from test_kpis import ALLIANCE, HORDE, ORE, T0, com, kpi


def _busy(db, house, start, hours):
    for h in range(start, start + hours):
        listed = [com(10_000 + h, 10 + h % 2, 100), com(1, 5, 150), com(900_000 + h, 3, 500)]
        db.record("eu", house, listed, T0 + timedelta(hours=h))


def make(tmp_path, hours=72):
    db = HistoryDB(tmp_path / "history.db")
    _busy(db, ALLIANCE, 0, 24)
    _busy(db, HORDE, 0, 24)
    db.compute_kpis("eu")   # the P50 the posted units are measured against
    _busy(db, ALLIANCE, 24, hours - 24)
    _busy(db, HORDE, 24, 6)  # a thin house
    db.compute_kpis("eu")
    return db


def test_house_fields(tmp_path):
    db = make(tmp_path)
    conn = sqlite3.connect(tmp_path / "history.db")
    k = kpi(conn, "house:110")
    assert k["engine"] in ("ok", "few windows")
    assert k["price_8h_80"] == 100 and k["prob_8h"] >= 0.8
    assert k["price_24h_80"] == 100 and k["eta_8h"] <= 8
    assert k["net_8h"] == k["prob_8h"] * 100 * 0.95
    assert k["demand_8h_p50"] > 70          # about 10.5 units an hour
    assert k["stack_size"] in (3, 5, 10, 11)
    assert k["wall_units"] == 11 or k["wall_units"] == 10
    assert k["history_hours"] > 70 and 0 < k["shrink_weight"] < 1
    assert k["inflow_below_p50_per_h"] == 0  # nothing posted below 100
    assert conn.execute("SELECT COUNT(*) FROM kpi_posted").fetchone()[0] > 0
    assert conn.execute("SELECT COUNT(*) FROM kpi_price_daily").fetchone()[0] > 0
    # 12.3: the calibration ran and is stored per horizon.
    cal = conn.execute("SELECT horizon, cases FROM kpi_calibration WHERE house_id=110"
                       " ORDER BY horizon").fetchall()
    assert [h for h, _ in cal] == [2, 8, 24] and all(n >= 0 for _, n in cal)
    # Faction rows do not get the house-only fields.
    assert kpi(conn, "alliance")["price_8h_80"] is None
    conn.close()
    db.close()


def test_item_analysis(tmp_path):
    db = make(tmp_path)
    conn = sqlite3.connect(tmp_path / "history.db")
    a = analysis.item_analysis(conn, "eu", ORE, "", ALLIANCE.id)
    assert a.house_name == "Alliance Auction House" and a.cut == 0.05
    assert a.verdict.startswith("Sell now")
    assert [r["hours"] for r in a.horizons] == [2, 8, 24]
    assert all(r["price"] == 100 for r in a.horizons)
    assert a.chance(100, a.stack, 8) >= 0.8
    assert a.chance(100, 10_000, 8) == 0.0
    assert a.prices and a.trend_line and a.curve and a.book
    assert any("8 h price" in r["mark"] for r in a.book)
    assert {h["house_id"] for h in a.houses} == {110, 113}
    assert a.patterns is not None
    # The user's own auction is left out of the queue.
    conn.execute("INSERT INTO addon_scans (scan_id, region, character, house_label,"
                 " started_at, rows_stored) VALUES ('s', 'eu', 'Me', 'Alliance', 0, 0)")
    auction = conn.execute("SELECT auction_id FROM auctions WHERE house_id=110 AND"
                           " unit_price=150 AND ended_at IS NULL").fetchone()[0]
    conn.execute("INSERT INTO addon_sellers VALUES ('eu', 110, ?, 'Me-Forever', 0)", (auction,))
    mine = analysis.item_analysis(conn, "eu", ORE, "", ALLIANCE.id)
    assert mine.mine_units == 5 and mine.model.book.ahead(200) == a.model.book.ahead(200) - 5
    conn.close()
    db.close()


def test_seller_reposts_lower_the_sales(tmp_path):
    db = make(tmp_path, hours=30)
    conn = db.conn
    # Two matched "sales" whose seller posted the item again right after.
    rows = conn.execute("SELECT auction_id, last_seen, ended_at FROM auctions WHERE"
                        " house_id=110 AND outcome='sold' AND COALESCE(cancel_signal,'')=''"
                        " ORDER BY ended_at LIMIT 4").fetchall()
    for (aid, _last, _end), (nxt, _l2, _e2) in zip(rows[:2], rows[1:3]):
        conn.execute("INSERT OR REPLACE INTO addon_sellers VALUES ('eu', 110, ?, 'Bob', 0)",
                     (aid,))
        conn.execute("INSERT OR REPLACE INTO addon_sellers VALUES ('eu', 110, ?, 'Bob', 0)",
                     (nxt,))
    conn.commit()
    rate, per = analysis.miss_rates(conn, "eu", 110, 0)
    assert rate is not None and per[(ORE, "")][1] >= 2
    before = kpi(sqlite3.connect(tmp_path / "history.db"), "house:110")["velocity_per_hour"]
    kpis.compute_kpis(conn, "eu")
    k = kpi(sqlite3.connect(tmp_path / "history.db"), "house:110")
    assert k["miss_rate"] > 0 and k["velocity_per_hour"] < before
    db.close()
