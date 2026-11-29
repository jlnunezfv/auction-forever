import sqlite3
from datetime import datetime, timedelta, timezone

from auction_forever.downloader import House
from auction_forever.history import HistoryDB, guess_outcome

T0 = datetime(2026, 11, 29, 10, 5, tzinfo=timezone.utc)
HOUSE = House(110, "Alliance Auction House", "alliance", 2)


def a(auction_id, item, qty, time_left="LONG", buyout=None, unit_price=None):
    d = {"id": auction_id, "item": {"id": item}, "quantity": qty, "time_left": time_left}
    if buyout:
        d["buyout"] = buyout
    if unit_price:
        d["unit_price"] = unit_price
    return d


def test_guess_outcome():
    assert guess_outcome("SHORT", 1) == "expired"
    assert guess_outcome("MEDIUM", 1) == "unknown"
    assert guess_outcome("LONG", 1) == "sold"
    assert guess_outcome("VERY_LONG", 1) == "sold"
    assert guess_outcome("LONG", 20) == "expired"  # PC was off for a long time
    assert guess_outcome("VERY_LONG", 20) == "unknown"


def test_history_tracks_prices_and_sales(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    first = [
        a(1, 2589, 1, "LONG", buyout=500),       # bought before next snapshot
        a(2, 2589, 1, "SHORT", buyout=900),      # expires
        a(3, 2589, 1, "MEDIUM", buyout=700),     # unknown
        a(4, 4306, 50, "VERY_LONG", unit_price=20),  # commodity, partly bought
    ]
    assert db.record("eu", HOUSE, first, T0, "lm1")
    assert not db.record("eu", HOUSE, first, T0, "lm1")  # same snapshot twice

    second = [a(4, 4306, 30, "VERY_LONG", unit_price=20), a(5, 2589, 2, "VERY_LONG", buyout=1200)]
    assert db.record("eu", HOUSE, second, T0 + timedelta(hours=1), "lm2")
    db.close()

    conn = sqlite3.connect(tmp_path / "history.db")
    sales = {r[0]: r[1:] for r in conn.execute(
        "SELECT item_id, sold, sold_value, unknown, expired FROM sales_hourly")}
    assert sales[2589] == (1, 500, 1, 1)
    assert sales[4306] == (20, 400, 0, 0)

    hour = conn.execute("SELECT hour_utc FROM v_sales_hourly LIMIT 1").fetchone()[0]
    assert hour == "2026-11-29 11:00:00"

    prices = conn.execute(
        "SELECT taken_at_utc, min_price, median_price, quantity, auctions FROM v_item_prices"
        " WHERE item_id=2589 ORDER BY taken_at_utc").fetchall()
    assert prices == [("2026-11-29 10:05:00", 500, 700, 3, 3),
                      ("2026-11-29 11:05:00", 600, 600, 2, 1)]

    daily = conn.execute("SELECT day, lowest_price, snapshots FROM v_item_prices_daily"
                         " WHERE item_id=2589").fetchone()
    assert daily == ("2026-11-29", 500, 2)
    assert conn.execute("SELECT sold FROM v_sales_monthly WHERE item_id=4306").fetchone() == (20,)
    for view in ("v_item_prices_weekly", "v_item_prices_monthly", "v_sales_daily",
                 "v_sales_weekly", "v_sales_by_hour_of_day"):
        conn.execute(f"SELECT * FROM {view}").fetchall()


def test_prune_keeps_summaries(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    db.record("eu", HOUSE, [a(1, 2589, 1, "LONG", buyout=500)], T0, "lm1")
    db.record("eu", HOUSE, [], T0 + timedelta(hours=1), "lm2")
    db.prune_auctions(30, T0 + timedelta(days=31))
    n_auctions = db.conn.execute("SELECT COUNT(*) FROM auctions").fetchone()[0]
    n_sales = db.conn.execute("SELECT COUNT(*) FROM sales_hourly").fetchone()[0]
    assert (n_auctions, n_sales) == (0, 1)
