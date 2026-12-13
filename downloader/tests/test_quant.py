"""The 2026-12 quant review: exact expiry clock, in-game timing, calibration,
survival model, gold-per-hour objective, flips, grades, backtest, DP plan and
batch crafting."""

import math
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
        " status, api_house_id, api_final, import_state) VALUES"
        " (?, 'eu', 'Horde', ?, ?, 'complete', ?, 1, 'complete')",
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


def test_ready_scans_wait_in_order():
    now = 100 * H
    pending = [("a", "eu", 114, now - 3 * H, 0, 1),
               ("b", "eu", None, now - 20 * H, 0, 0),   # never matched: left out
               ("c", "eu", 114, now - 2 * H, 0, 1),
               ("d", "eu", 114, now - H, 0, 0),         # waits: holds back e
               ("e", "eu", 114, now - H // 2, 0, 1)]
    ready, waiting = intrahour.ready_scans(sorted(pending, key=lambda r: r[3]), now)
    assert [r[0] for r in ready] == ["a", "c"] and waiting == 2


def test_lag_is_measured_on_new_prices(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    t = int(T0.timestamp())
    old = [a(1000 + i, 5000 + i, 1, "LONG", 100) for i in range(10)]
    new = [a(2000 + i, 6000 + i, 1, "LONG", 100) for i in range(100)]
    db.record("eu", HOUSE, old, T0, None)
    # 100 new prices at T1; one more new auction at an old price does not count
    db.record("eu", HOUSE, old + new + [a(3000, 5000, 1, "LONG", 100)],
              T0 + timedelta(hours=1), None)
    times = [t, t + H]
    # scan at 30 min holding 60 of the new prices, none matched to an auction id:
    # f = 0.6 => delay = 0.6 h - 0.5 h = 6 min
    prices = {(6000 + i, 100) for i in range(60)} | {(5000 + i, 100) for i in range(10)}
    lag = intrahour.lag_of_scan(db.conn, "eu", 114, times, t + H // 2, prices)
    assert math.isclose(lag, 360)
    db.conn.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)",
                    (intrahour.LAG_KEY, "[-600, 120, 300]"))
    assert intrahour.measured_lag(db.conn) == (120.0, 3)
    db.conn.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)",
                    (intrahour.LAG_KEY, "[-600, -120, 300]"))
    assert intrahour.measured_lag(db.conn)[0] == -120.0
    assert intrahour.lag_seconds(db.conn) == 0.0        # never below 0 when used
    db.close()


# ---------------------------------------------------------------- 2. labels and Platt
def test_case_label_censors_cancels_and_uses_p_sold():
    from auction_forever.analysis import case_label
    t = 1_000_000
    # cancelled (relisted) within the horizon: censored
    assert case_label("sold", "relist", t, t + H, t + H, 1, 1, None, 2) is None
    assert case_label("unknown", "", t, t + H, t + H, 1, None, 0.3, 2) == 0.3
    assert case_label("sold", "", t, t + H, t + H, 2, 2, None, 2) == 1.0
    assert case_label("expired", "", t, t + 7 * H, t + 8 * H, 1, None, None, 24) == 0.0
    # still listed after 2 h: not sold in 2 h; listed for 3 h only: 8 h unknown
    assert case_label("sold", "", t, t + 5 * H, t + 5 * H, 1, 1, None, 2) == 0.0
    assert case_label(None, "", t, t + 3 * H, None, 1, None, None, 8) is None


def test_platt_fit_finds_an_overconfident_model():
    from auction_forever import holdout
    import random
    rng = random.Random(1)
    cases = []
    for _ in range(2000):
        p = rng.random()
        true = 0.2 + 0.5 * p          # the model says p, the truth is flatter
        cases.append((p, 1.0 if rng.random() < true else 0.0, 1.0))
    a, b = holdout.platt_fit(cases)
    assert 0 < b < 1                  # shrinks the raw chance toward the middle
    rc = holdout.fit_map("platt", cases)
    assert abs(rc(0.95) - 0.675) < 0.08 and abs(rc(0.05) - 0.225) < 0.08
    # no skill at all: a flat line at the share sold
    flat = [(rng.random(), 1.0 if rng.random() < 0.4 else 0.0, 1.0) for _ in range(500)]
    a, b = holdout.platt_fit(flat)
    assert b < 0.3


def test_holdout_choice_and_grades():
    from auction_forever import holdout
    import random
    rng = random.Random(2)
    cases = []
    for n in range(600):
        p = rng.random()
        ys = {}
        for h, k in ((2, 0.3), (8, 0.6), (24, 0.8)):
            ys[h] = 1.0 if rng.random() < k * p + 0.1 else 0.0
        for h in (8, 24):   # a sale stays a sale
            ys[h] = max(ys[h], ys[2] if h == 8 else ys[8])
        cases.append({"at": n, "item": 1, "x": (0.0, 0.0, 1.0), "daily": 5.0,
                      "p": {2: p, 8: p, 24: p}, "y": ys})
    ch = holdout.choose(cases, {}, 10)
    assert ch.method in ("isotonic", "platt")       # both beat the raw chance
    assert ch.scores[(0, ch.method)][0] < ch.scores[(0, "raw")][0]
    assert set(ch.recal) == {2, 8, 24}
    assert ch.tiers["1-10 a day"][2] == 540           # 30 % of 600 kept aside x 3 horizons
    assert holdout.grade_of(0.03, 200) == "A" and holdout.grade_of(0.08, 50) == "B"
    assert holdout.grade_of(0.03, 10) == "C"
    assert holdout.combine_grades("A", "C") in ("C", "A")


# ---------------------------------------------------------------- 5. survival model
def test_survival_model_learns_queue_and_price_effects():
    from auction_forever import survival
    import random
    rng = random.Random(3)
    cases = []
    for _ in range(800):
        ahead, daily, r = rng.uniform(0, 40), rng.uniform(1, 30), rng.uniform(0.7, 1.5)
        x = survival.features(ahead, 1, daily, r)
        hz = 1 / (1 + math.exp(-(0.5 - 1.2 * x[0] - 2.0 * x[1])))
        ys, sold = {}, 0.0
        for end in (2, 8, 24):
            if not sold and rng.random() < hz:
                sold = 1.0
            ys[end] = sold
        cases.append((x, ys, 1.0))
    m = survival.fit(cases)
    assert m is not None
    assert m.coef[3] < 0 and m.coef[4] < 0
    cheap = survival.features(0, 1, 10, 0.9)
    dear = survival.features(0, 1, 10, 1.4)
    assert m.prob(cheap, 8) > m.prob(dear, 8)
    assert m.prob(cheap, 2) < m.prob(cheap, 8) < m.prob(cheap, 24)
    # censored after 2 h: one interval only
    assert len(survival.person_periods([((0, 0, 0), {2: 0.0}, 1.0)])) == 1
    assert survival.fit(cases[:10]) is None


# ---------------------------------------------------------------- 3 / 8. flips
def test_flip_fdr_kendall_and_wilson():
    from auction_forever import flipping
    # Benjamini-Hochberg: one strong signal among noise survives, weak ones do not
    zs = [-5.0] + [-0.5] * 99
    cut = flipping.fdr_cut(zs, 0.10)
    assert cut is not None and flipping.normal_cdf(-5.0) <= cut < flipping.normal_cdf(-0.5)
    house = {1: {"flip_ok": 1, "flip_z": -5.0}, 2: {"flip_ok": 1, "flip_z": -2.1},
             **{i: {"flip_z": -0.5} for i in range(3, 100)}}
    assert flipping.apply_fdr(house) == 1
    assert house[1]["flip_ok"] == 1 and house[2]["flip_ok"] == 0
    assert "chance" in house[2]["flip_why"]
    # Kendall: the half-life is longer once the small-sample bias is removed
    gaps = [0.5 * 0.5 ** i for i in range(10)]
    old = flipping.KENDALL
    try:
        flipping.KENDALL = False
        raw = flipping.ar1_half_life(gaps, 1.0)
        flipping.KENDALL = True
        fixed = flipping.ar1_half_life(gaps, 1.0)
    finally:
        flipping.KENDALL = old
    assert fixed > raw
    assert flipping.wilson_low(1.0, 20, 1.28) < 0.95
    assert flipping.wilson_low(0.5, 1e6, 1.28) > 0.49


# ---------------------------------------------------------------- 4. balanced objective
def test_balanced_uses_the_least_chance_per_listing():
    from auction_forever import sellmodel as sm

    class Fake:
        def prob(self, p, qty, L):
            return {2: 0.3, 8: 0.5, 24: 0.9}[L] * (1.0 if p <= 100 else 0.5)

        def eta(self, p, qty, L):
            return L / 2
    best = sm.gold_per_hour(Fake(), 1, [100, 120], 0.05, 0.0, {2: 0.4, 8: 0.4, 24: 0.6})
    assert best.listing in (8, 24)             # the 2 h listing is below its least chance
    assert sm.gold_per_hour(Fake(), 1, [100, 120], 0.05, 0.0, {2: 1, 8: 1, 24: 1}) is None


# ---------------------------------------------------------------- 6. backtest truth, A/B
def test_backtest_real_outcome_bounds_and_ab_arms():
    from auction_forever import backtest
    assert backtest.real_outcome((100, 1.0), 90) is True
    assert backtest.real_outcome((100, 1.0), 110) is None
    assert backtest.real_outcome((100, 0.0), 110) is False
    assert backtest.real_outcome((100, 0.0), 90) is None
    assert backtest.real_outcome((100, 0.5), 90) is None
    week = 1_764_000_000
    arms = [backtest.ab_arm(i, week) for i in range(2000)]
    assert 0.15 < arms.count("B") / 2000 < 0.25
    assert arms == [backtest.ab_arm(i, week + 3600) for i in range(2000)]   # same week

    class C:
        def __init__(self, item, sold):
            self.item_id, self.posted_at, self.quantity, self.unit_price = item, week, 1, 100
            self.sold_after, self.ended_after, self.listing = (2.0, None, 8) if sold else \
                (None, 8.0, 8)
    rows = backtest.ab_rows([C(i, i % 2 == 0) for i in range(40)], 0.05)
    assert {r[0] for r in rows} <= {"arm A", "arm B"} and sum(r[1] for r in rows) == 40


# ---------------------------------------------------------------- 9. DP plan
def test_dp_plan_waits_for_a_better_hour():
    from auction_forever import sellplan

    class M:
        def __init__(self, busy):
            self.busy = busy

        def prob(self, p, qty, L):
            base = 0.9 if self.busy else 0.1
            return base if p <= 100 else base / 2
    plan = sellplan.plan(lambda t: M(t >= 4), 1, [100, 150], 0.05, 5.0, 20.0)
    assert plan.wait_h == 4 and plan.price is not None
    now = sellplan.plan(lambda t: M(True), 1, [100, 150], 0.05, 5.0, 20.0)
    assert now.wait_h == 0 and now.value > plan.value


# ---------------------------------------------------------------- 10. batch crafting
def test_batch_crafting_stops_when_the_next_craft_does_not_pay():
    from auction_forever import crafting
    p = crafting.Prices(
        region="eu", market="pve_horde", cut=0.0,
        books={10: [(10, 100)]}, vendor={},
        stats={5: {"price": 100, "vel": 0.25, "floor": 50}, 10: {"price": 12}},
        details={5: {}}, rules=[], blocked=set(),
        recipes=[{"recipe_id": 1, "item_id": 5, "out_min": 1, "out_max": 1}],
        reagents={1: [(10, 2)]})
    n, profit = crafting.batch(p, p.recipes[0])
    # 6 a day x 3 days = 18 units at 100, then 85 % of 50 = 42.5 < 20 of reagents? no: 42.5 > 20
    assert n == crafting.BATCH_MAX and profit > 0
    p.stats[5]["floor"] = 10        # the units beyond 3 days are worth 8.5 < 20
    n, profit = crafting.batch(p, p.recipes[0])
    assert n == 18 and math.isclose(profit, 18 * (100 - 20))
    # a reagent you hold costs its sell price, not the book
    p.held = {10: 4}
    row = crafting.reagent_cost(p, 10, 6)
    assert row["held_used"] == 4 and row["cost"] == 4 * 12 + 2 * 10


def test_ingame_timing_redoes_only_the_changed_days(tmp_path, monkeypatch):
    """A scan that changes some sale chances adds up again only their days,
    with the same daily sums as adding up the whole window again."""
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
    kpis.prepare_kpis(db.conn, "eu")

    def sums():
        return {table: sorted(db.conn.execute(f"SELECT * FROM {table}").fetchall())
                for table in ("kpi_daily", "kpi_hours", "kpi_to_sell")}

    _addon_scan(db, "s1", t + 2 * H + 600, 114, [(1, 7, 100, 9), (2589, 1, 300, 3)])
    calls, redo = [], kpis.redo_rollup_days
    monkeypatch.setattr(kpis, "reset_rollups",
                        lambda *args, **kw: calls.append(args) or None)
    monkeypatch.setattr(kpis, "redo_rollup_days",
                        lambda conn, days: calls.append(redo(conn, days)) or 0)
    kpis.prepare_kpis(db.conn, "eu")
    assert calls == [1]                    # one day added up again, no full rebuild
    redone = sums()
    monkeypatch.undo()
    kpis.reset_rollups(db.conn)
    kpis.prepare_kpis(db.conn, "eu")
    full = sums()
    for table, rows in full.items():
        assert len(rows) == len(redone[table]), table
        for x, y in zip(rows, redone[table]):
            assert x[:6] == y[:6]
            assert all(math.isclose(p, q, abs_tol=1e-9) for p, q in zip(x[6:], y[6:])), table
    db.close()
