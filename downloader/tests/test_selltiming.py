import math
import sqlite3
import time

from auction_forever import sellmodel as sm
from auction_forever import selltiming as st

NOW = 500_000  # an absolute hour (NOW % 24 == 8: 08:00 UTC)


def series(demand, days=28, now=NOW):
    hours = range(now - days * 24, now)
    return sm.Series({h: demand(h) for h in hours}, {}, frozenset(hours), now)


def test_choose_listing_prefers_short_when_it_costs_the_same():
    # 10 units an hour, 5 ahead: 2 h sells 10 + 10 always -> shortest listing
    model = sm.Model(series(lambda h: 10.0), sm.Book.of({100: 5}), 100)
    c = st.choose_listing(model, 99, 10, deposit_h=0.1)
    assert c.hours == 2 and c.prob == 1.0 and c.reposts == 0


def test_choose_listing_goes_longer_when_short_rarely_sells():
    # 1 unit an hour, 20 ahead: 2 h never, 8 h never, 24 h always
    model = sm.Model(series(lambda h: 1.0), sm.Book.of({100: 20}), 100)
    c = st.choose_listing(model, 101, 2, deposit_h=0.5)
    assert c.hours == 24
    assert c.options[2][2] is None and c.options[24][1] == 0


def test_choose_listing_weighs_deposit_against_reposts():
    # sells within 8 h on 3 of 4 days and always within 24 h: with a large
    # repost cost the 24 h listing wins, with none the 8 h one (tie -> shorter)
    def demand(h):
        return 0.0 if (h // 24) % 4 == 0 else 3.0
    model = sm.Model(series(demand), sm.Book.of({100: 10}), 100)
    p8 = model.prob(101, 10, 8)
    assert 0.5 < p8 < 1.0 and model.prob(101, 10, 24) == 1.0
    old = st.REPOST_COST
    try:
        st.REPOST_COST = 0.10
        assert st.choose_listing(model, 101, 10, 0.0).hours == 24
        st.REPOST_COST = 0.0
        assert st.choose_listing(model, 101, 10, 0.0).hours == 8
    finally:
        st.REPOST_COST = old


def test_timing_waits_for_the_busy_evening():
    # 2 units an hour, 40 an hour from 18:00 to 22:00 UTC; now is 08:00
    def demand(h):
        return 40.0 if 18 <= h % 24 < 22 else 2.0
    book = sm.Book.of({100: 5, 120: 30, 150: 40})
    model = sm.Model(series(demand), book, 100)
    pct = {"p50": 100, "p75": 120, "p90": 160}
    k = {"floor_price": 80}
    t = st.timing(model, k, 10, pct, 0.05, 0.8)
    assert t.code == "later" and 6 <= t.wait_h <= 12
    assert t.price_then > t.price_now and t.gain > 0.05


def test_timing_sells_now_when_flat():
    model = sm.Model(series(lambda h: 10.0), sm.Book.of({100: 5, 130: 50}), 100)
    t = st.timing(model, {"floor_price": 80}, 10, {"p50": 100, "p90": 140}, 0.05, 0.8)
    assert t.code == "now" and t.wait_h == 0


def test_timing_waits_days_when_the_price_is_low_and_comes_back():
    model = sm.Model(series(lambda h: 10.0), sm.Book.of({100: 5, 130: 50}), 100)
    k = {"floor_price": 80, "price_vs_normal": -0.25, "half_life_h": 24}
    t = st.timing(model, k, 10, {"p50": 100, "p90": 140}, 0.05, 0.8, daily={}, last_day=0)
    assert t.code == "days" and t.wait_h >= 24 and t.gain > 0.1


def test_timing_stuck_after_unsold_in_a_row():
    model = sm.Model(series(lambda h: 10.0), sm.Book.of({100: 5, 130: 50}), 100)
    t = st.timing(model, {"floor_price": 80}, 10, {"p50": 100, "p90": 140}, 0.05, 0.8,
                  unsold_streak=3)
    assert t.code == "stuck" and t.price_then


def test_timing_queue_when_only_under_the_floor():
    model = sm.Model(series(lambda h: 1.0), sm.Book.of({50: 500}), 100)
    k = {"floor_price": 90, "reserve_price": 90, "velocity_per_hour": 10.0}
    t = st.timing(model, k, 10, {"p50": 100, "p90": 140}, 0.05, 0.8)
    assert t.code == "queue" and t.wait_h == 50


def test_every_queue_wait_has_a_time():
    """2026-12-10: no sales rate -> wait QUEUE_RECHECK_H, never 0 h."""
    model = sm.Model(series(lambda h: 1.0), sm.Book.of({50: 500}), 100)
    k = {"floor_price": 90, "reserve_price": 90}
    t = st.timing(model, k, 10, {"p50": 100, "p90": 140}, 0.05, 0.8)
    assert t.code == "queue" and t.wait_h == st.QUEUE_RECHECK_H
    assert "check again" in t.reason
    # a usual day of sales stands in for the hourly rate
    t = st.timing(model, dict(k, demand_24h_p50=240.0), 10, {"p50": 100, "p90": 140}, 0.05, 0.8)
    assert t.wait_h == 50
    # at least 1 h
    t = st.timing(model, dict(k, velocity_per_hour=10_000.0), 10, {"p50": 100, "p90": 140},
                  0.05, 0.8)
    assert t.wait_h == 1.0


def test_weekday_effects_find_a_dear_saturday():
    first = 20_000
    daily = {}
    for d in range(first, first + 63):
        wd = (d + 3) % 7
        daily[d] = 100 * (1.10 if wd == 5 else 1.0)
    fx = st.weekday_effects(daily, first + 62)
    assert set(fx) == {5} and math.isclose(math.exp(fx[5]), 1.10, rel_tol=1e-6)
    # Thursday -> Saturday in 2 days
    thursday = next(d for d in range(first + 50, first + 60) if (d + 3) % 7 == 3)
    assert math.isclose(st.day_change({}, 2, fx, thursday), fx[5])


def test_unsold_counts_and_streak():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE my_auction_results (region TEXT, house_id INTEGER, item_id"
                 " INTEGER, outcome TEXT, received_at INTEGER)")
    now = int(time.time())
    rows = [(1, "expired", now - 100), (1, "cancelled", now - 200), (1, "sold", now - 300),
            (1, "expired", now - 400), (2, "sold", now - 10), (2, "expired", now - 20)]
    conn.executemany("INSERT INTO my_auction_results VALUES ('eu', 7, ?, ?, ?)", rows)
    u = st.unsold_counts(conn, "eu", now - 86400)
    assert (u[1].sold, u[1].expired, u[1].cancelled, u[1].streak) == (1, 2, 1, 2)
    assert u[2].streak == 0 and u[2].last_sold_at == now - 10
    assert st.unsold_counts(conn, "eu", now - 86400, houses=(9,)) == {}


def test_fields_and_text():
    model = sm.Model(series(lambda h: 10.0), sm.Book.of({100: 5, 130: 50}), 100)
    k = {"floor_price": 80, "price_2h_80": 129, "price_8h_80": 129, "price_24h_80": 129}
    out = st.fields(model, k, 10, {"p50": 100, "p90": 140}, 0.05, {8: 0.8}, 0.0, None, None,
                    NOW * 3600, st.Unsold(sold=2, expired=1))
    assert out["listing_8h"] in sm.LISTINGS and out["sell_when"] == "now"
    assert out["my_expired"] == 1 and out["my_unsold_streak"] == 0
    assert st.when_text("now", 0) == "Sell now"
    assert st.when_text("later", 6).startswith("Wait 6 h")
    assert st.when_text("days", 48) == "Wait 2 days"


def test_reserve_price_follows_the_expected_recovery():
    # 20 % under its usual level, gaps close with a 24 h half-life: holding pays
    k = {"price_vs_normal": -0.2, "half_life_h": 24.0}
    r = st.reserve_price(k, 800, None, None)
    assert r > 800
    # a normal market: the reserve is under the price now (posting is fine)
    assert st.reserve_price({"price_vs_normal": 0.0}, 800, None, None) < 800
    assert st.reserve_price({}, None, None, None) is None


def test_reserve_price_returns_to_the_sales_not_to_a_dear_listing():
    # real case (Scroll of Spirit III): cheapest now 237, the usual cheapest
    # listing ~1,670 (a lone dear listing), sales around 240, fair value 149
    k = {"price_vs_normal": -0.858, "half_life_h": 1.3, "p50": 239, "p75": 329}
    old_anchor = st.RESERVE_SALES_ANCHOR
    try:
        st.RESERVE_SALES_ANCHOR = False
        assert st.reserve_price(k, 237, None, None, 149) == 329   # only the cap holds it
        st.RESERVE_SALES_ANCHOR = True
        assert st.reserve_price(k, 237, None, None, 149) < 237    # posting now is fine
    finally:
        st.RESERVE_SALES_ANCHOR = old_anchor


def test_reserve_price_cap_by_sales_percentile():
    # a steep 7-day trend of a rare item: never above P75 of the sales, or
    # above the cheapest price now when that is higher
    k = {"trend_7d": 3.58, "p50": 29999, "p75": 43000, "p90": 49999}
    old = st.RESERVE_CAP_Q
    try:
        assert st.reserve_price(k, 35000, None, None) == 43000
        assert st.reserve_price(dict(k, p75=20000), 35000, None, None) == 35000
        st.RESERVE_CAP_Q = 80                         # next percentile up: P90
        assert st.reserve_price(k, 35000, None, None) > 43000
        st.RESERVE_CAP_Q = 0
        assert st.reserve_price(k, 35000, None, None) > 45000
    finally:
        st.RESERVE_CAP_Q = old
