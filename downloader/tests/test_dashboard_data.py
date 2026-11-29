from datetime import timedelta

from auction_forever.dashboard_data import DashboardData, format_money, parse_ids
from auction_forever.history import HistoryDB
from test_history import HOUSE, T0, a


def make_db(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    db.record("eu", HOUSE, [a(1, 2589, 1, "LONG", buyout=500),
                            a(2, 2589, 1, "SHORT", buyout=900),
                            a(4, 4306, 50, "VERY_LONG", unit_price=20)], T0, "lm1")
    db.record("eu", HOUSE, [a(4, 4306, 30, "VERY_LONG", unit_price=20),
                            a(5, 2589, 2, "VERY_LONG", buyout=1200)],
              T0 + timedelta(hours=1), "lm2")
    db.save_items([(2589, "Linen Cloth", "COMMON"), (4306, "Silk Cloth", "COMMON")], T0)
    db.refresh_latest_totals()  # done by the downloader after every run
    db.close()
    return DashboardData(tmp_path / "history.db")


def test_format_money_and_ids():
    assert format_money(12345678) == "1,234g 56s 78c"
    assert format_money(507) == "5s 07c"
    assert format_money(9) == "9c"
    assert format_money(None) == ""
    assert parse_ids("12, 34 x 56") == [12, 34, 56]


def test_snapshot_stats(tmp_path):
    data = make_db(tmp_path)
    latest, first = data.snapshots()
    assert (first.auctions, first.items, first.new_auctions, first.ended_auctions) == (3, 2, 3, 0)
    assert first.total_value == 500 + 900 + 50 * 20
    assert (latest.auctions, latest.items, latest.new_auctions, latest.ended_auctions) == (2, 2, 1, 2)
    assert latest.house == "Alliance Auction House"


def test_auction_lists_filters_and_sorting(tmp_path):
    data = make_db(tmp_path)
    latest, first = data.snapshots()

    rows, total = data.auctions(first, "listed", sort="unit_price", descending=True)
    assert total == 3 and [r[0] for r in rows] == [2, 1, 4]
    rows, total = data.auctions(latest, "listed")
    assert [r[0] for r in rows] == [4, 5]
    rows, _ = data.auctions(latest, "new")
    assert [r[0] for r in rows] == [5]
    rows, _ = data.auctions(latest, "ended", sort="outcome")
    assert [(r[0], r[9]) for r in rows] == [(2, "expired"), (1, "sold")]

    rows, total = data.auctions(first, "listed", item_ids=[2589])
    assert total == 2
    rows, total = data.auctions(first, "listed", auction_ids=[4])
    assert total == 1 and rows[0][5] == 30 * 20  # total value uses last seen quantity


def test_missing_database(tmp_path):
    assert DashboardData(tmp_path / "nope.db").snapshots() == []


def test_filter_and_sort_by_name(tmp_path):
    data = make_db(tmp_path)
    _, first = data.snapshots()
    rows, total = data.auctions(first, "listed", name="silk")
    assert total == 1 and rows[0][2] == "Silk Cloth"
    rows, total = data.auctions(first, "listed", name="cloth LINEN")
    assert total == 2
    rows, _ = data.auctions(first, "listed", sort="item_name", descending=True)
    assert rows[0][2] == "Silk Cloth"
    assert data.auctions(first, "listed", name="100%")[1] == 0


def test_items_list(tmp_path):
    data = make_db(tmp_path)
    latest, first = data.snapshots()
    rows, total = data.items(first)
    # 2589: 500 + 900 copper, 2 auctions, 2 units; 4306: 50 x 20 copper
    assert total == 2
    assert rows[0] == (2589, "Linen Cloth", 2, 2, 1400, 500)
    assert rows[1] == (4306, "Silk Cloth", 1, 50, 1000, 20)
    rows, _ = data.items(first, name="silk")
    assert [r[0] for r in rows] == [4306]
    rows, _ = data.items(None, sort="quantity", descending=False)  # latest scan of each house
    assert [(r[0], r[3]) for r in rows] == [(2589, 2), (4306, 30)]
    assert data.previous_scan_time(latest) == first.taken_at
    assert data.previous_scan_time(first) is None


def test_latest_totals(tmp_path):
    data = make_db(tmp_path)
    data_time, auctions, value = data.latest_totals()
    assert (auctions, value) == (2, 30 * 20 + 1200)
    assert data_time == data.snapshots()[0].taken_at


def test_backfill_fills_missing_totals(tmp_path):
    make_db(tmp_path)
    db = HistoryDB(tmp_path / "history.db")
    full = db.conn.execute("SELECT id, items, total_value, new_auctions, ended_auctions"
                           " FROM snapshots ORDER BY id").fetchall()
    items_full = db.conn.execute("SELECT * FROM item_snapshots ORDER BY 1, 2").fetchall()
    # Pretend the scans were stored by an old version without totals.
    db.conn.execute("UPDATE snapshots SET items=NULL, total_value=NULL,"
                    " new_auctions=NULL, ended_auctions=NULL")
    db.conn.execute("UPDATE item_snapshots SET total_value=NULL")
    db.conn.execute("DELETE FROM latest_totals")
    db.conn.commit()
    assert db.backfill_totals() == 2
    assert db.backfill_totals() == 0  # nothing left to do
    after = db.conn.execute("SELECT id, items, total_value, new_auctions, ended_auctions"
                            " FROM snapshots ORDER BY id").fetchall()
    assert after[1] == full[1]
    # The first scan's item 4306 was later partly bought, so its value is
    # rebuilt from the last seen quantity (approximate for old scans).
    assert after[0][:2] == full[0][:2] and after[0][3:] == full[0][3:]
    assert db.conn.execute("SELECT COUNT(*) FROM latest_totals").fetchone()[0] == 1
    assert len(items_full) == db.conn.execute("SELECT COUNT(*) FROM item_snapshots").fetchone()[0]
