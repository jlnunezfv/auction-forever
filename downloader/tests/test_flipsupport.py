"""Recent support of a flip's resale price (flipsupport.py, report 44).

The scenarios the check must tell apart: a crash with recent sales and a
stable market whose buyers pay less than the resale price (both: not enough
recent volume at the resale price), a gradual decline, an isolated bargain in
a stable market (still supported), an item that rarely sells (too little
recent activity) and data out of date (stale)."""

import sqlite3

import pytest

from auction_forever import broker_export, dbfiles, market, flipping, flipsupport as fs, kpis, tuning
from auction_forever.history import HistoryDB


@pytest.fixture
def unlocked(monkeypatch):
    """Report 45 §18: automatic flips are locked (autoflip_lock.LOCKED). These
    tests check the rules that apply once the lock is lifted, so they lift it
    here, for the test only."""
    from auction_forever import autoflip_lock
    monkeypatch.setattr(autoflip_lock, "LOCKED", False)

H = 3600
T_END = 1_797_621_439          # Earthroot, 18 Dec 2026 19:17 UTC (the scan the flip was made at)
HOURLY = [T_END - i * H for i in range(24)]


@pytest.fixture(autouse=True)
def defaults(monkeypatch):
    for name, value in (("ENABLED", True), ("HOURS", 0), ("SHARE", 1.0), ("MIN_SALES", 5),
                        ("MIN_COVERAGE", 0.5), ("MAX_AGE_H", 6.0)):
        monkeypatch.setattr(fs, name, value)
    monkeypatch.setattr(flipping, "HORIZON", 24)


def sales_every_hour(price_of_hour, units=200, hours=48):
    """One inferred sale per hour: (time, unit price, units)."""
    return [(T_END - i * H, price_of_hour(i), units) for i in range(hours)]


def test_window_is_the_flip_horizon_unless_set():
    assert fs.window_hours() == 24
    fs.HOURS = 12
    assert fs.window_hours() == 12


def test_crash_with_recent_sales_lacks_volume_at_the_resale_price():
    # Earthroot: sold at 1s30+ until a few days ago, every sale of the last day under 60c
    sales = sales_every_hour(lambda i: 40 if i < 24 else 130)
    s = fs.evaluate(sales, HOURLY, T_END, T_END + 300, 4302, 146)
    assert s.state == fs.LOW_VOLUME and not s.ok
    assert s.units_sold == 24 * 200 and s.units_at_target == 0 and s.sales == 24
    assert s.median_price == 40 and s.coverage == 1.0
    assert s.why(4302, 146) == (
        "Not enough recent volume at the resale price: last 24 h, 0 inferred units bought at"
        " 1s 46c or more, lot of 4,302 (4,800 bought in all, median 40c)")


def test_stable_market_without_volume_at_the_target_is_not_recommended():
    # an active, stable market (95c to 1s 05c every hour, no fall at all) whose buyers
    # take only a few hundred units a day at 1s 05c: a lot of 2,000 is not backed there
    sales = sales_every_hour(lambda i: 95 + (i % 11), units=100)
    s = fs.evaluate(sales, HOURLY, T_END, T_END, 2000, 105)
    assert s.state == fs.LOW_VOLUME and s.units_sold == 2400 and s.units_at_target == 200
    assert s.why(2000, 105).startswith("Not enough recent volume at the resale price:")
    assert "price fell" not in s.why(2000, 105)
    # the same market backs a target its buyers pay
    assert fs.evaluate(sales, HOURLY, T_END, T_END, 2000, 96).ok


def test_earthroot_at_19_17_stays_blocked():
    """Earthroot, 18 Dec 2026 19:17 UTC, the flip that was bought (4,302 units to post at
    1s 46c), with the totals the scans had shown by then (report 44, pit1917.json): 15,234
    inferred units bought in 874 auctions in the 24 h before, 225 of them at 1s 46c or more,
    median 66c, 23 of the window's 24 hours scanned. The prices of the other auctions are
    spread around the median (the real ones are in the history database)."""
    sales = [(T_END - (i % 24) * H - 60, 60 + i % 13, 15_009 / 873) for i in range(873)]
    sales.append((T_END - 5 * H, 146, 225.0))
    scans = [T_END - i * H for i in range(24) if i != 7]
    s = fs.evaluate(sales, scans, T_END, 1_797_621_510, 4302, 146)
    assert s.state == fs.LOW_VOLUME and s.sales == 874 and round(s.coverage, 3) == 0.958
    assert round(s.units_sold) == 15_234 and s.units_at_target == 225 and s.median_price == 66
    assert s.why(4302, 146) == (   # as pit1917.json shows it for the real data
        "Not enough recent volume at the resale price: last 24 h, 225 inferred units bought at"
        " 1s 46c or more, lot of 4,302 (15,234 bought in all, median 66c)")


def test_gradual_decline_blocks_a_target_above_the_recent_prices():
    # 1c lower every hour: 150c two days ago, 127c to 104c in the last day
    sales = sales_every_hour(lambda i: 104 + i)
    assert fs.evaluate(sales, HOURLY, T_END, T_END, 1000, 145).state == fs.LOW_VOLUME
    # the same market still backs a target its recent buyers paid
    s = fs.evaluate(sales, HOURLY, T_END, T_END, 1000, 115)
    assert s.state == fs.SUPPORTED and s.units_at_target == 13 * 200


def test_isolated_bargain_in_a_stable_market_stays_supported():
    # stable at 1s; one cheap lot sold (the bargain) does not move the answer,
    # listings are never read
    sales = sales_every_hour(lambda i: 100)
    sales.append((T_END - 2 * H, 30, 500))
    s = fs.evaluate(sales, HOURLY, T_END, T_END, 2000, 100)
    assert s.state == fs.SUPPORTED and s.why(2000, 100) is None
    assert s.units_at_target == 24 * 200


def test_low_liquidity_item_is_insufficient_not_a_fall():
    # gear that sold twice in a day, under the resale price
    s = fs.evaluate([(T_END - 3 * H, 9000, 1), (T_END - 20 * H, 8500, 1)], HOURLY, T_END,
                    T_END, 1, 12000)
    assert s.state == fs.LOW_ACTIVITY
    assert s.why(1, 12000) == ("Too little recent activity: last 24 h, 2 inferred units bought"
                                " in 2 auctions, 0 at 1g 20s 00c or more, lot of 1")
    # nothing sold at all
    assert fs.evaluate([], HOURLY, T_END, T_END, 1, 12000).state == fs.LOW_ACTIVITY
    # enough sales but fewer units than the lot
    few = sales_every_hour(lambda i: 50, units=10, hours=24)
    assert fs.evaluate(few, HOURLY, T_END, T_END, 1000, 100).state == fs.LOW_ACTIVITY


def test_out_of_date_data_is_stale():
    sales = sales_every_hour(lambda i: 40)
    # the newest scan is 10 h old when the statistics are computed
    s = fs.evaluate(sales, HOURLY, T_END, T_END + 10 * H, 1000, 146)
    assert s.state == fs.STALE and s.why(1000, 146) == "Data out of date: newest scan 10 h old"
    # only 5 of the window's 24 hours were scanned
    s = fs.evaluate(sales, HOURLY[:5], T_END, T_END, 1000, 146)
    assert s.why(1000, 146) == "Data out of date: only 21% of the last 24 h scanned"
    # out-of-date data block even a supported target: the listings may be gone
    assert fs.evaluate(sales, HOURLY, T_END, T_END + 10 * H, 1000, 40).state == fs.STALE
    # few scans but the sales are there: supported
    assert fs.evaluate(sales, HOURLY[:5], T_END, T_END, 1000, 40).state == fs.SUPPORTED


def test_coverage_counts_hours_of_the_window_not_clock_hours():
    # hourly scans at :17 fill the 24 hours of a window ending at :17, never more
    assert fs.evaluate([], HOURLY, T_END, T_END, 1, 100).coverage == 1.0
    two_per_hour = HOURLY + [t - 1800 for t in HOURLY]
    assert fs.evaluate([], two_per_hour, T_END, T_END, 1, 100).coverage == 1.0
    every_3h = HOURLY[::3]
    assert fs.evaluate([], every_3h, T_END, T_END, 1, 100).coverage == 8 / 24


def test_sales_outside_the_window_do_not_count():
    sales = [(T_END - 25 * H, 150, 5000), (T_END + H, 150, 5000)]
    sales += [(T_END - i * H, 40, 10) for i in range(10)]
    s = fs.evaluate(sales, HOURLY, T_END, T_END, 100, 146)
    assert s.units_at_target == 0 and s.units_sold == 100


def test_share_scales_the_units_needed():
    sales = sales_every_hour(lambda i: 150, units=10, hours=24)      # 240 units at 150
    assert fs.evaluate(sales, HOURLY, T_END, T_END, 200, 146).ok
    fs.SHARE = 2.0
    assert not fs.evaluate(sales, HOURLY, T_END, T_END, 200, 146).ok


def test_apply_turns_the_flip_off_and_keeps_its_resale_price():
    f = flipping.Flip(units=4302, max_buy=59, resell=146, prob=0.94, profit=220_000, ok=True)
    s = fs.evaluate(sales_every_hour(lambda i: 40), HOURLY, T_END, T_END, 4302, 146)
    fs.apply(f, s)
    fields = flipping.to_fields(f, None, None)
    assert fields["flip_ok"] == 0 and fields["flip_resell"] == 146   # no new price made up
    assert fields["flip_why"].startswith("Not enough recent volume at the resale price")
    assert s.fields() == {"flip_support": "low_volume", "flip_support_units": 0,
                          "flip_recent_units": 4800, "flip_recent_median": 40,
                          "flip_support_at": T_END}   # report 45 decision 12: the scan read
    ok = flipping.Flip(units=10, resell=40, ok=True)
    fs.apply(ok, fs.evaluate(sales_every_hour(lambda i: 40), HOURLY, T_END, T_END, 10, 40))
    assert ok.ok and ok.why == []


def _db(tmp_path):
    HistoryDB(tmp_path / "h.db").close()
    conn = sqlite3.connect(tmp_path / "h.db")
    for t in HOURLY:
        conn.execute("INSERT INTO snapshots (region, house_id, taken_at, auctions)"
                     " VALUES ('eu', 114, ?, 1)", (t,))
    return conn


def _auction(conn, aid, price, qty, ended, outcome="sold", cancel=None, suffix="", item=2449,
             house=114, bought=0, last_seen=None):
    """qty: units left when it was last seen; bought: units bought before (partial)."""
    sold = bought + (qty if outcome == "sold" else 0)
    conn.execute(
        "INSERT INTO auctions (region, house_id, auction_id, item_id, unit_price,"
        " start_quantity, quantity, sold_quantity, first_seen, last_seen, ended_at, outcome,"
        " suffix, cancel_signal) VALUES ('eu', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (house, aid, item, price, qty + bought, qty, sold, (ended or last_seen) - 6 * H,
         last_seen or ended - 300, ended, outcome, suffix, cancel))


def test_check_reads_only_genuine_sales_of_the_item(tmp_path):
    conn = _db(tmp_path)
    _auction(conn, 1, 150, 3000, T_END - H, cancel="reposted")      # a cancellation
    _auction(conn, 2, 150, 3000, T_END - H, outcome="expired")
    _auction(conn, 3, 150, 3000, T_END - H, item=2450)              # another item
    _auction(conn, 4, 150, 3000, T_END - H, suffix="7:1")           # another variant
    _auction(conn, 5, 150, 3000, T_END - H, house=115)              # another house
    _auction(conn, 6, 150, 3000, T_END - 30 * H)                    # before the window
    for i in range(6):
        _auction(conn, 10 + i, 40, 500, T_END - i * H)
    s = fs.check(conn, "eu", (114,), (2449, ""), T_END, T_END, 2000, 146)
    assert (s.state, s.units_sold, s.sales, s.units_at_target, s.coverage) == \
        (fs.LOW_VOLUME, 3000, 6, 0, 1.0)
    # units bought of auctions not counted above: a part bought before a
    # cancellation, a part bought of one that expired, of one still listed
    _auction(conn, 30, 150, 3000, T_END - H, cancel="undercut", bought=400)
    _auction(conn, 31, 150, 3000, T_END - H, outcome="expired", bought=300)
    _auction(conn, 32, 150, 3000, None, outcome=None, bought=200, last_seen=T_END)
    _auction(conn, 33, 150, 3000, None, outcome=None, bought=999, last_seen=T_END - 30 * H)
    s = fs.check(conn, "eu", (114,), (2449, ""), T_END, T_END, 2000, 146)
    assert (s.units_sold, s.units_at_target, s.sales) == (3900, 900, 9)
    _auction(conn, 20, 146, 1100, T_END - 2 * H)
    assert fs.check(conn, "eu", (114,), (2449, ""), T_END, T_END, 2000, 146).ok
    # the suffix's own sales
    assert fs.check(conn, "eu", (114,), (2449, "7:1"), T_END, T_END, 3000, 146).ok
    conn.close()


def test_tuning_has_the_settings():
    keys = {p.key: p for p in tuning.PARAMS}
    for key in ("flip_support", "flip_support_hours", "flip_support_share",
                "flip_support_min_sales", "flip_support_coverage", "flip_support_max_age"):
        assert key in keys and keys[key].group == "flip"


def test_market_flips_carry_the_support_and_stay_off_the_buy_list(tmp_path, monkeypatch, unlocked):
    """Through the statistics: a flip whose resale price did not sell in the
    last day is stored with flip_ok 0, its state and its reason."""
    from test_analysis import make
    from test_kpis import ORE, T0
    db = make(tmp_path)
    db.close()
    targets = {}

    def fake(*_a, **_kw):
        return flipping.Flip(units=20, max_buy=50, cost=900, resell=targets["resell"],
                             prob=0.95, profit=500, ok=True)

    monkeypatch.setattr(flipping, "is_candidate", lambda *_a, **_kw: True)
    monkeypatch.setattr(flipping, "analyse", fake)
    monkeypatch.setattr(flipping, "FDR", 0)
    conn = dbfiles.connect(tmp_path / "history.db")
    now = int(T0.timestamp()) + 72 * H
    conn.row_factory = sqlite3.Row

    monkeypatch.setattr(flipping, "AUTO_BUY_LIST", True)
    from auction_forever import buylist
    monkeypatch.setattr(buylist, "AUTO_BUDGET", 10**9)

    def on_buy_list():
        # PR B1: the automatic list takes only the home market's flips with fresh data
        sent, held = buylist.plan(conn, "eu", "pve_alliance", now)
        return any(r["itemID"] == ORE and r.get("source") == "flip" for r in sent)

    def flip_row():
        kpis.compute_kpis(conn, "eu", now=now)
        return conn.execute("SELECT flip_ok, flip_why, flip_resell, flip_support,"
                            " flip_support_units, flip_recent_units FROM item_kpis"
                            " WHERE scope='pve_alliance' AND item_id=?", (ORE,)).fetchone()

    targets["resell"] = 100_000            # far above every sale of a stable market
    row = flip_row()
    assert row["flip_ok"] == 0 and row["flip_resell"] == 100_000
    assert row["flip_support"] == fs.LOW_VOLUME and row["flip_support_units"] == 0
    assert row["flip_why"].startswith("Not enough recent volume at the resale price: last"
                                      " 24 h, 0 inferred units bought at 10g 00s 00c or more,"
                                      " lot of 20")
    assert not on_buy_list()
    # still shown in Flips with the near misses, with the units and the reason
    near = market.MarketData(tmp_path / "history.db").opportunities(
        market.Context("pve_alliance"), grades=tuple("ABCDEF"), near=True)
    shown = [r for r in near if r["item_id"] == ORE]
    assert shown and shown[0]["flip_support"] == fs.LOW_VOLUME
    assert shown[0]["flip_support_units"] == 0 and shown[0]["flip_units"] == 20
    # what you add to the buy list yourself stays there: only the automatic flip goes
    conn.execute("INSERT INTO my_shopping (region, market, item_id, suffix, max_price, units,"
                 " resell, added_at) VALUES ('eu', 'pve_alliance', ?, '', 80, 5, 120, 1)",
                 (ORE,))
    conn.commit()
    mine = [r for r in broker_export.shopping(conn, "eu") if r["itemID"] == ORE]
    assert [r["source"] for r in mine] == ["list"]
    conn.execute("DELETE FROM my_shopping")
    conn.commit()
    targets["resell"] = 90                 # under the 1s the market sells at
    row = flip_row()
    assert row["flip_support"] == fs.SUPPORTED and row["flip_support_units"] >= 20
    assert row["flip_ok"] == 1
    # PR B1: the automatic list also needs confidence A (this small fixture grades C)
    conn.execute("UPDATE item_kpis SET grade = 'A' WHERE scope = 'pve_alliance' AND item_id = ?",
                 (ORE,))
    conn.commit()
    assert on_buy_list()
    conn.close()
