"""The 2026-12 review: fill share of flips, robust fair value, bad case in the
budget picker, backtest of the settings, expiry clock, imports of Price
Broker 1.10.0 (gold, Broker Buy searches, auction ids), promised vs
achieved and results by price mode."""

import json
import math

from auction_forever import backtest, flipbudget, flipping, history, ownresults, sellresults
from auction_forever import sellmodel as sm
from auction_forever.history import HistoryDB

T0 = 1767225600
H = 3600

SAVED = f'''
PriceBrokerForeverDB = {{
  ["postLog"] = {{
    {{ ["at"] = {T0}, ["itemID"] = 2589, ["quantity"] = 20, ["unitPrice"] = 1100,
      ["duration"] = 2, ["deposit"] = 600, ["market"] = "pve_horde", ["character"] = "Tester",
      ["status"] = "posted", ["auctionID"] = 777, ["priceMode"] = "app" }},
  }},
  ["buyTries"] = {{
    {{ ["at"] = {T0}, ["itemID"] = 2589, ["market"] = "pve_horde", ["character"] = "Tester",
      ["result"] = "there", ["kind"] = "flip", ["maxPrice"] = 900 }},
    {{ ["at"] = {T0 + 60}, ["itemID"] = 2589, ["market"] = "pve_horde", ["character"] = "Tester",
      ["result"] = "gone", ["kind"] = "flip" }},
    {{ ["at"] = {T0 + 120}, ["itemID"] = 4306, ["market"] = "pve_horde", ["character"] = "Tester",
      ["result"] = "bought", ["kind"] = "flip" }},
  }},
  ["inventory"] = {{
    ["Tester"] = {{ ["realm"] = "Realm", ["market"] = "pve_horde", ["updatedAt"] = {T0},
      ["money"] = 1234567, ["items"] = {{ }} }},
  }},
}}
'''.encode()


def _db(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    ownresults.import_broker(db.conn, ownresults.read_broker(SAVED), "eu", now=T0)
    return db


def test_import_of_gold_buy_searches_and_auction_ids(tmp_path):
    db = _db(tmp_path)
    assert db.conn.execute("SELECT auction_id FROM my_posts").fetchone() == (777,)
    assert db.conn.execute("SELECT money FROM my_gold").fetchone() == (1234567,)
    tries = db.conn.execute("SELECT item_id, result FROM my_buy_tries ORDER BY tried_at").fetchall()
    assert tries == [(2589, "there"), (2589, "gone"), (4306, "bought")]
    db.close()


def test_fill_rates_lean_on_the_market(tmp_path, monkeypatch):
    db = _db(tmp_path)
    monkeypatch.setattr(flipping, "FILL_PRIOR", 4.0)
    rates = flipping.fill_rates(db.conn, "eu", "pve_horde", T0 + 600)
    base = 2 / 3
    assert math.isclose(rates[None], base)
    assert math.isclose(rates[(2589, "")], (1 + 4 * base) / (2 + 4))
    assert math.isclose(rates[(4306, "")], (1 + 4 * base) / (1 + 4))
    db.close()


def test_hampel_takes_out_a_bait_dip():
    ys = [math.log(1000)] * 10
    ys[5] = math.log(300)        # one hour of bait
    out = flipping.hampel(ys, 3, 3.0)
    assert math.isclose(out[5], math.log(1000))
    assert out[:5] == ys[:5]
    # a real move (several hours) stays
    step = [math.log(1000)] * 6 + [math.log(600)] * 6
    assert flipping.hampel(step, 3, 3.0)[-1] == math.log(600)


def test_fair_value_ignores_the_dip(monkeypatch):
    pts = [(i, 1000.0 + (i % 3)) for i in range(40)]
    pts[-1] = (39, 300.0)
    monkeypatch.setattr(flipping, "FAIR_ROBUST", False)
    raw = flipping.fair_value(pts, 1)
    monkeypatch.setattr(flipping, "FAIR_ROBUST", True)
    robust = flipping.fair_value(pts, 1)
    assert math.exp(robust.level) > math.exp(raw.level)
    assert abs(math.exp(robust.level) - 1000) < 20


def test_budget_value_charges_the_bad_case(monkeypatch):
    monkeypatch.setattr(flipbudget, "PROB_WEIGHT", 0.0)
    monkeypatch.setattr(flipbudget, "RISK_WEIGHT", 0.5)
    assert flipbudget.value(1000, 0.9, -400) == 800
    assert flipbudget.value(1000, 0.9, 200) == 1000     # no loss in the bad case
    safe = {"item_id": 1, "flip_units": 10, "flip_cost": 5000, "flip_profit": 1000,
            "flip_prob": 0.9, "flip_cvar": -100, "flip_ok": 1, "flip_max_buy": 500}
    risky = dict(safe, item_id=2, flip_cvar=-1500)
    pick = flipbudget.select([safe, risky], 5000)
    assert [p["item_id"] for p in pick.picks] == [1]


def test_expiry_clock_counts_an_early_vanish_as_sold(monkeypatch):
    monkeypatch.setattr(history, "EXPIRY_CLOCK", True)
    # MEDIUM (0.5 - 2 h) and a 1.5 h gap is unknown, unless it was gone before
    # it could have expired
    assert history.guess_outcome("MEDIUM", 1.5) == "unknown"
    assert history.guess_outcome("MEDIUM", 1.5, vanished_by=T0, expires_lo=T0 + 600) == "sold"
    assert history.guess_outcome("MEDIUM", 1.5, vanished_by=T0 + 900,
                                 expires_lo=T0 + 600) == "unknown"
    monkeypatch.setattr(history, "EXPIRY_CLOCK", False)
    assert history.guess_outcome("MEDIUM", 1.5, vanished_by=T0, expires_lo=T0 + 600) == "unknown"


def test_backtest_sold_in_time_uses_the_real_hours():
    p50 = 1000
    rb_low = sm.r_bucket(900, p50)
    series = sm.Series(demand={h: 5.0 for h in range(100, 110)},
                       posts={101: {rb_low: 10.0}}, covered=frozenset(range(0, 120)),
                       now_hour=120)
    # 8 hours: 40 bought; 10 posted at 900 jump ahead of a stack at 1000
    assert backtest.sold_in_time(series, p50, 100, 8, 1000, ahead=20, qty=10) is True
    assert backtest.sold_in_time(series, p50, 100, 8, 1000, ahead=25, qty=10) is False
    # at 850 the posts at 900 are not cheaper
    assert backtest.sold_in_time(series, p50, 100, 8, 850, ahead=25, qty=10) is True
    # not over yet
    assert backtest.sold_in_time(series, p50, 115, 8, 1000, ahead=0, qty=1) is None


def test_backtest_variants_and_rows():
    """A steady market: every variant prices, the cheaper chance-90 variant
    sells at least as often as the chance-70 one."""
    p50 = 1000
    hours = range(0, 28 * 24)
    series = sm.Series(demand={h: 3.0 for h in hours}, posts={},
                       covered=frozenset(hours), now_hour=28 * 24)
    cases = []
    for start in (20 * 24, 21 * 24, 22 * 24):
        past = sm.Series(series.demand, series.posts, series.covered, start)
        book = {1000: 10, 1100: 10, 1200: 30}
        cases.append({"model": sm.Model(past, sm.Book.of(book), p50), "series": series,
                      "p50": p50, "pct": {"p50": 1000, "p90": 1300}, "floor_k": {},
                      "qty": 5, "start": start})
    rows = {r["part"]: r for r in backtest.evaluate(cases, 0.05, 8)}
    assert set(rows) == {name for name, _, _ in backtest.VARIANTS}
    assert rows["current settings"]["cases"] == 3
    assert rows["chance 90 %"]["value"] >= rows["chance 70 %"]["value"]
    # settings are put back
    assert sm.MAX_UNDERCUT == 0.0 and sm.BAIT_SKIP == 0.10


def test_promised_rows_sorted_by_horizon(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    rows = [("24h", 5, 0.9, 0.8, None), ("2h", 5, 0.5, 0.4, None),
            ("week 2026-W48", 5, 0.8, 0.7, None), ("8h", 5, 0.8, 0.6,
                                                   json.dumps({"median_hours_to_sell": 3.0}))]
    db.conn.executemany("INSERT INTO kpi_checks (region, scope, kind, part, cases, value,"
                        " value2, detail, computed_at) VALUES ('eu', 'pve_horde', 'promised',"
                        " ?, ?, ?, ?, ?, 0)", rows)
    out = ownresults.promised(db.conn, "eu", "pve_horde")
    assert [r["part"] for r in out] == ["2h", "8h", "24h", "week 2026-W48"]
    eight = out[1]
    assert math.isclose(eight["gap"], -0.2) and eight["median_hours_to_sell"] == 3.0
    db.close()


def test_results_by_price_mode():
    posts = [
        {"price_mode": "app", "posted_at": T0, "last_result_at": T0 + 2 * H, "left": 0,
         "quantity": 2, "sold": 2, "gross": 2000, "cut": 100, "deposit": 50,         "net": 1900, "status": "sold",
         "deposit_lost": 0, "deposit_recovered": 50, "deposit_pending": 0, "back": 0,
         "comparable": False, "extra": 0, "extra_gross": 0, "baseline": 0,},
        {"price_mode": "undercut", "posted_at": T0, "last_result_at": T0 + 4 * H, "left": 0,
         "quantity": 1, "sold": 1, "gross": 800, "cut": 40, "deposit": 50,         "net": 760, "status": "sold",
         "deposit_lost": 0, "deposit_recovered": 50, "deposit_pending": 0, "back": 0,
         "comparable": False, "extra": 0, "extra_gross": 0, "baseline": 0,},
    ]
    rows = {r["mode"]: r for r in sellresults.by_mode(posts)}
    assert rows["app"]["gold_per_hour"] == 1900 / 2
    assert rows["undercut"]["gold_per_hour"] == 760 / 4


def test_promise_out_of_sample_and_tile_horizon():
    from auction_forever import checks_guide
    from auction_forever import sellmodel as sm
    calibrated = lambda h, p: p                                   # noqa: E731
    # three earlier auctions that never sold, then one posted after they ended
    stamps = [(T0, 8, 0.5, 0.0, T0 + 8 * H), (T0, 8, 0.5, 0.0, T0 + 8 * H),
              (T0, 8, 0.5, 0.0, T0 + 8 * H), (T0 + 9 * H, 8, 0.5, 1.0, T0 + 10 * H)]
    offs = ownresults.offsets_before(stamps, calibrated)
    assert offs[:3] == [0.0, 0.0, 0.0]          # nothing known yet when they were posted
    assert offs[3] < 0                          # learned from the three unsold ones
    rows = {r[0]: r for r in ownresults.promised_rows([], stamps, calibrated, -3.0,
                                                      horizon=8)}
    # out of sample: 3 x 0.5 + one lower, not the in-sample offset (-3 -> ~0.05)
    assert 0.4 < rows["8h"][2] < 0.5
    assert json.loads(rows["8h"][4])["main"] is True
    old = ownresults.PROMISE_OUT_OF_SAMPLE
    try:
        ownresults.PROMISE_OUT_OF_SAMPLE = False
        rows = {r[0]: r for r in ownresults.promised_rows([], stamps, calibrated, -3.0)}
        assert math.isclose(rows["8h"][2], sm.logistic(sm.logit(0.5) - 3.0))
    finally:
        ownresults.PROMISE_OUT_OF_SAMPLE = old
    # the tile reads the main horizon (24 h here), not 8 h
    v = checks_guide.promised({"promised": [
        {"part": "8h", "cases": 5, "promised": 0.2, "sold": 0.1, "gap": -0.1, "main": False},
        {"part": "24h", "cases": 5, "promised": 0.6, "sold": 0.6, "gap": 0.0, "main": True}]})
    assert v.headline.startswith("60") and v.text.startswith("24 h")


def test_promise_horizon_follows_sell_within():
    import sqlite3
    import time as _t
    conn = sqlite3.connect(":memory:")
    assert ownresults.promise_horizon(conn, "eu") == 8          # no table: 8 h
    conn.execute("CREATE TABLE my_posts (region, posted_at, sell_within)")
    now = int(_t.time())
    conn.executemany("INSERT INTO my_posts VALUES ('eu', ?, ?)",
                     [(now, 24), (now, 24), (now, 8)])
    assert ownresults.promise_horizon(conn, "eu") == 24
    old = ownresults.PROMISE_HORIZON
    try:
        ownresults.PROMISE_HORIZON = 2
        assert ownresults.promise_horizon(conn, "eu") == 2
    finally:
        ownresults.PROMISE_HORIZON = old
