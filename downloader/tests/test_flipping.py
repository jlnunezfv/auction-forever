import math
import random

from auction_forever import flipping, sellmodel as sm, tuning
from auction_forever.ownresults import Case, fit_offset

NOW = 500_000


def series(demand=10.0, days=28, now=NOW, noise=0.0, seed=1):
    rng = random.Random(seed)
    hours = range(now - days * 24, now)
    return sm.Series({h: max(0.0, demand + rng.gauss(0, noise)) for h in hours}, {},
                     frozenset(hours), now)


def test_isotonic_fit_is_monotone_and_recal_maps_chances():
    rng = random.Random(3)
    cases = []
    for _ in range(2000):
        p = rng.random()
        y = 1.0 if rng.random() < p * 0.8 else 0.0   # the model is 25 % optimistic
        cases.append((p, y, 1.0))
    pts = sm.isotonic_fit(cases)
    ys = [y for _, y in pts]
    assert ys == sorted(ys)
    rc = sm.Recal(pts)
    assert abs(rc(0.8) - 0.64) < 0.08
    assert rc(0.0) <= rc(0.5) <= rc(1.0)


def test_model_applies_recal_and_offset():
    book = sm.Book.of({100: 5})
    model = sm.Model(series(10.0, noise=4), book, p50=100)
    raw = model.prob(110, 10, 2, raw=True)
    model.recal = {2: sm.Recal([(0.0, 0.0), (1.0, 0.5)])}
    assert abs(model.prob(110, 10, 2) - raw * 0.5) < 1e-9
    model.offset = 1.0
    assert model.prob(110, 10, 2) > raw * 0.5


def test_price_band_brackets_the_price():
    book = sm.Book.of({100: 5, 105: 5, 110: 5, 120: 5, 130: 5})
    model = sm.Model(series(8.0, noise=5), book, p50=110)
    cands = sm.candidates(book, [100, 110, 120, 140], None)
    price, _ = model.best_price(5, 8, cands, 0.8)
    lo, hi = model.price_band(5, 8, cands, 0.8)
    assert lo is not None and hi is not None and lo <= price <= hi


def test_fit_offset_moves_toward_the_results():
    # the model says 80 %, 10 of 20 sold: the offset is negative
    obs = [(sm.logit(0.8), 1.0 if i < 10 else 0.0, 1.0) for i in range(20)]
    d = fit_offset(obs, sigma=1.0)
    assert d < -0.5
    # a strong prior keeps it near 0
    assert abs(fit_offset(obs, sigma=0.05)) < 0.05


def test_case_outcomes_are_censored_correctly():
    sold = Case(1, "", 0, 100, 1, 24, 5.0, None)
    assert (sold.outcome(2), sold.outcome(8), sold.outcome(24)) == (0.0, 1.0, 1.0)
    expired = Case(1, "", 0, 100, 1, 8, None, 8.0)
    assert (expired.outcome(2), expired.outcome(8), expired.outcome(24)) == (0.0, 0.0, None)
    cancelled = Case(1, "", 0, 100, 1, 24, None, 1.0)
    assert cancelled.outcome(2) is None


def test_kalman_fair_value_and_half_life():
    rng = random.Random(7)
    level, gap, pts = math.log(1000), 0.0, []
    for t in range(24 * 20):
        gap = 0.8 * gap + rng.gauss(0, 0.05)      # gaps halve in about 3 hours
        pts.append((t, math.exp(level + gap)))
    fair = flipping.fair_value(pts, 1.0)
    assert abs(fair.price - 1000) < 80
    assert fair.half_life_h is not None and fair.half_life_h < 10
    assert fair.z(1000 * math.exp(-0.5)) < -2


def test_sweep_buys_the_cheap_units_and_counts_the_cut():
    tuning.apply({"flip_min_profit": 0})
    book = {50: 10, 95: 30, 100: 40, 105: 40}
    model = sm.Model(series(20.0, noise=3), sm.Book.of(book), p50=100)
    k = {"floor_price": 95, "buy_vwap": 50, "min_price_now": 50, "regime_change": 0}
    pct = {"p25": 95, "p50": 100, "p75": 105, "p90": 110}
    f = flipping.sweep(model, book, pct, k, 0.05, 0.8)
    assert f.units >= 10 and f.max_buy >= 50
    assert f.resell > 50
    # the profit counts the 5 % cut: less than the gross margin
    gross = f.units * f.resell - f.cost
    assert f.profit < gross
    assert f.cvar is not None and f.cvar <= f.profit
    # never more than DEMAND_SHARE of a usual day
    assert f.units <= flipping.DEMAND_SHARE * model.demand_quantiles(24)[1] + 1
    fair = flipping.Fair(math.log(100), 0.1, 6.0, 100, 30.0)
    done = flipping.analyse(model, book, pct, k, 0.05, 0.8, fair, 0.2)
    assert done.ok, done.why
    fields = flipping.to_fields(done, fair, fair.z(50))
    assert fields["flip_ok"] == 1 and fields["flip_profit"] > 0
    tuning.apply({})


def test_falling_price_is_no_deal():
    book = {50: 10, 100: 40}
    model = sm.Model(series(20.0), sm.Book.of(book), p50=100)
    k = {"floor_price": 95, "buy_vwap": 50, "regime_change": -1}
    pct = {"p25": 95, "p50": 100, "p90": 110}
    fair = flipping.Fair(math.log(100), 0.1, 6.0, 100, 30.0)
    f = flipping.analyse(model, book, pct, k, 0.05, 0.8, fair, None)
    assert not f.ok and any("falling" in w for w in f.why)


def test_vendor_flip_and_kaplan_meier_and_gold_per_hour():
    assert flipping.vendor({80: 3, 150: 2, 400: 1}, 300) == (5, 3 * 220 + 2 * 150)
    km = sm.kaplan_meier([(1, True, 1), (3, False, 1), (5, True, 1), (30, False, 1)])
    assert km[2] == 0.25 and 0.25 < km[8] < 1 and km[24] == km[8]
    book = sm.Book.of({100: 5})
    model = sm.Model(series(10.0, noise=3), book, p50=100)
    best = sm.gold_per_hour(model, 5, [100, 110, 130, 160], 0.05, 0.5)
    assert best is not None and best.rate > 0 and best.listing in sm.LISTINGS
    assert sm.undercut_chance(60, 1) == 0.5


def test_tuning_writes_the_modules():
    vals = tuning.apply({"sell_target": 0.9, "flip_z": 3, "half_life_days": 2,
                         "flip_capital": "oops"})
    assert sm.TARGET == 0.9 and flipping.Z_MIN == 3 and sm.HALF_LIFE_H == 48
    assert vals["flip_capital"] == 0
    assert tuning.clean({"sell_target": 5})["sell_target"] == 0.99
    tuning.apply({})
    assert sm.TARGET == 0.8


def test_methodology_names_every_section_and_is_in_docs():
    from pathlib import Path

    from auction_forever import methodology
    tuning.apply({})
    page = methodology.html()
    for _a, title, _b in methodology.sections():
        assert title in page
    for p in tuning.PARAMS:   # every setting is listed with its value
        assert p.label in page
    tuning.apply({"flip_z": 3})
    assert ">3</span>" in methodology.html()
    tuning.apply({})
    doc = Path(__file__).resolve().parents[1] / "docs" / "methodology.md"
    assert doc.read_text(encoding="utf-8") == methodology.markdown(), (
        "docs/methodology.md is out of date: write methodology.markdown() to it")
