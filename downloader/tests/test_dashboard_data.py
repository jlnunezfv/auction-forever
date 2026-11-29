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
    assert [(r[0], r[8]) for r in rows] == [(2, "expired"), (1, "sold")]

    rows, total = data.auctions(first, "listed", item_ids=[2589])
    assert total == 2
    rows, total = data.auctions(first, "listed", auction_ids=[4])
    assert total == 1 and rows[0][4] == 30 * 20  # total value uses last seen quantity


def test_missing_database(tmp_path):
    assert DashboardData(tmp_path / "nope.db").snapshots() == []
