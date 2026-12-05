import math
from datetime import datetime, timezone

from auction_forever import sellmodel as sm

NOW = 500_000  # an absolute hour


def series(demand=10.0, posts=None, days=28, now=NOW):
    hours = range(now - days * 24, now)
    return sm.Series({h: demand for h in hours},
                     {h: dict(posts) for h in hours} if posts else {},
                     frozenset(hours), now)


def test_probability_follows_the_queue():
    book = sm.Book.of({100: 5, 110: 10})
    model = sm.Model(series(10.0), book, p50=100)
    # 2 h: 20 units bought. 5 ahead at 105 + 5 mine = 10 -> always.
    assert model.prob(105, 5, 2) == 1.0
    # 15 ahead at 115 + 6 mine = 21 > 20 -> never.
    assert model.prob(115, 6, 2) == 0.0
    assert model.prob(115, 5, 2) == 1.0
    price, p = model.best_price(5, 2, sm.candidates(book, [], None) + [150], 0.8)
    assert price == 150 and p == 1.0
    assert model.best_price(6, 2, [99, 109, 150], 0.8)[0] == 109


def test_new_cheaper_posts_jump_the_queue():
    book = sm.Book.of({100: 5})
    # 4 units an hour posted at 0.9 x P50: cheaper than 95, not than 85
    rb = sm.r_bucket(90, 100)
    model = sm.Model(series(10.0, {rb: 4.0}), book, p50=100)
    assert model.prob(85, 10, 2) == 1.0          # nothing ahead: 20 >= 10
    assert model.prob(95, 10, 2) == 1.0          # 20 - 8 >= 0 + 10
    assert model.prob(101, 10, 2) == 0.0         # 20 - 8 < 5 + 10
    assert model.inflow_below(0) == 4.0


def test_windows_start_near_the_current_hour_and_weigh_recent_days_more():
    s = series(10.0)
    ws = sm.windows(s, 8)
    starts = {(w.start - NOW) % 24 for w in ws}
    assert starts == {23, 0, 1}
    assert len(ws) >= 3 * 27
    newest = max(ws, key=lambda w: w.start)
    oldest = min(ws, key=lambda w: w.start)
    assert newest.weight > 0.9 and oldest.weight < 0.1
    # A gap without scans: those windows are left out.
    kept = frozenset(h for h in s.covered if h % 24 != NOW % 24)
    gappy = sm.Series({h: 10.0 for h in kept}, {}, kept, NOW)
    assert all(w.demand == 80.0 for w in sm.windows(gappy, 8))


def test_busy_evenings():
    # 2 units an hour, 30 an hour from 18:00 to 22:00 UTC
    hours = range(NOW - 28 * 24, NOW)
    now = (NOW // 24) * 24 + 18
    demand = {h: (30.0 if 18 <= h % 24 < 22 else 2.0) for h in hours}
    s = sm.Series(demand, {}, frozenset(hours), now)
    evening = sm.Model(s, sm.Book.of({100: 20}), 100)
    morning = sm.Model(sm.Series(demand, {}, frozenset(hours), now - 12), sm.Book.of({100: 20}),
                       100)
    assert evening.prob(101, 10, 2) > 0.9 and morning.prob(101, 10, 2) == 0.0
    assert evening.eta(99, 10, 2) == 1.0
    lo, mid, hi = evening.demand_quantiles(2)
    assert lo <= mid <= hi and mid == 60.0


def test_sell_prices_wait_below_floor_and_net():
    book = sm.Book.of({100: 500})
    model = sm.Model(series(10.0), book, p50=100)
    # Only undercutting (99, nobody ahead) sells, and that is below the floor.
    res = sm.sell_prices(model, 10, {"p50": 100, "p90": 130}, floor=100, cap=130, cut=0.05)
    assert res[2].wait and res[2].price is None
    assert res[24].price is None and res[24].wait
    cheap = sm.sell_prices(sm.Model(series(10.0), sm.Book.of({100: 5}), 100), 10,
                           {"p50": 100, "p90": 130}, floor=90, cap=130, cut=0.05)
    r = cheap[8]
    assert r.price == 130 and r.listing == 8 and cheap[24].listing == 24
    assert math.isclose(r.net, r.prob * 130 * 0.95)


def test_price_never_far_below_the_cheapest_listing():
    """The real case that started 12.2c: cheapest listing 800, P25 411. New
    posts at 0.85 x P50 keep jumping the queue, so the old search fell to the
    411 percentile, half the market price."""
    rb = sm.r_bucket(765, 900)
    book = sm.Book.of({800: 3, 850: 4})
    pct = {"p25": 411, "p50": 900, "p75": 950, "p90": 990}
    model = sm.Model(series(1.0, {rb: 2.0}), book, p50=900)
    sm.MARKET_FLOOR = False
    try:
        old = sm.sell_prices(model, 1, pct, floor=411, cap=990, cut=0.05)
    finally:
        sm.MARKET_FLOOR = True
    assert old[8].price == 411          # the bug: far under the cheapest listing
    # 2026-12 review (P2): first in the queue only with QUEUE_TOP_MIN_CHANCE;
    # this stack never sells in time, so by default it waits
    low = sm.sell_prices(model, 1, pct, floor=411, cap=990, cut=0.05)[8]
    assert low.wait and low.low_chance and low.price is None
    sm.QUEUE_TOP_MIN_CHANCE = 0.0
    try:
        res = sm.sell_prices(model, 1, pct, floor=411, cap=990, cut=0.05)
    finally:
        sm.QUEUE_TOP_MIN_CHANCE = 0.25
    r = res[8]
    assert r.market_low == 799 and r.price == 799 and r.queue_top
    assert r.prob < 0.8 and r.low is None
    sm.TOP_OF_QUEUE = False
    try:
        assert sm.sell_prices(model, 1, pct, floor=411, cap=990, cut=0.05)[8].wait
    finally:
        sm.TOP_OF_QUEUE = True
    sm.MAX_UNDERCUT = 0.05
    try:
        assert sm.sell_prices(model, 1, pct, floor=411, cap=990, cut=0.05)[8].price >= 760
    finally:
        sm.MAX_UNDERCUT = 0.0


def test_market_floor_skips_bait_and_follows_the_market_up():
    # 1 bait unit at 50; 100 units a day are sold, so 10 % = 10 units are skipped.
    book = sm.Book.of({50: 1, 200: 40, 210: 40})
    model = sm.Model(series(100 / 24), book, p50=150)
    assert sm.market_anchor(book, 100) == 200
    assert sm.market_anchor(book, 0) == 50
    assert sm.market_low(model) == 199
    # P90 of recent sales (160) is under the whole market: follow it up.
    res = sm.sell_prices(model, 1, {"p50": 150, "p90": 160}, floor=120, cap=160, cut=0.05)
    assert res[24].price is not None and res[24].price >= 199
    sm.FOLLOW_MARKET_UP = False
    try:
        res = sm.sell_prices(model, 1, {"p50": 150, "p90": 160}, floor=120, cap=160, cut=0.05)
        assert res[24].price is None and res[24].wait
    finally:
        sm.FOLLOW_MARKET_UP = True
    # An empty book: no market floor, the percentiles are used as before.
    empty = sm.Model(series(10.0), sm.Book.of({}), p50=100)
    assert sm.market_low(empty) is None
    assert sm.allowed([90, 100, 130, None], 95, None) == [100, 130]
    assert sm.allowed([90, 100, 130], 95, 120) == [130]


def test_shrinkage():
    assert sm.shrink(0.5, 20, 0.7) == 0.6
    assert sm.shrink(None, 0, 0.7) == 0.7
    assert sm.shrink_price(100, 20, 400) == 200   # half way on log price
    assert sm.shrink_price(100, 10_000, 400) in (100, 101)


def test_trend_regime_and_volatility():
    days = {d: 100 * 1.01 ** d for d in range(40)}  # +1 % a day
    t = sm.trend_per_week(days, 39, 30)
    assert abs(t - (1.01 ** 7 - 1)) < 1e-9
    flat = {d: 100.0 for d in range(30)}
    assert sm.regime_change(flat, 29) == 0
    jump = {**flat, **{d: 150.0 for d in range(26, 30)}}
    assert sm.regime_change(jump, 29) == 1
    assert math.isclose(sm.volatility_day({1: (90, 110, 100), 2: (95, 105, 100)}), 0.15)


def test_patterns_find_the_evening_price():
    tz = timezone.utc
    start = int(datetime(2026, 10, 1, tzinfo=tz).timestamp())
    prices = []
    for h in range(35 * 24):
        t = start + h * 3600
        hour = (h % 24)
        prices.append((t, int(1000 * (1.10 if hour == 20 else 1.0) * (1 + 0.001 * (h % 7)))))
    demand = {start // 3600 + h: (5.0 if h % 24 == 20 else 1.0) for h in range(35 * 24)}
    pat = sm.patterns(prices, demand, tz=tz)
    assert pat.days > 34
    assert pat.best_hours() == [20]
    assert not pat.hours[3].shown
    assert pat.best_demand_hours() == [20]
    assert pat.heat and pat.best_day() is None
    short = sm.patterns(prices[:24 * 5], {}, tz=tz)
    assert short.best_hours() == [] and "hour patterns need 14" in short.note


def test_weekly_resets_eu_wednesday():
    start = int(datetime(2026, 11, 1, tzinfo=timezone.utc).timestamp())
    resets = sm.weekly_resets("eu", start, start + 14 * 86400)
    assert [datetime.fromtimestamp(t, timezone.utc).strftime("%a %H") for t in resets] \
        == ["Wed 07", "Wed 07"]


def test_eta_matches_hour_by_hour_sum():
    import random
    from auction_forever import sellmodel as sm
    rng = random.Random(3)
    now = 10_000
    first = now - 29 * 24
    demand = {h: float(rng.randint(0, 6)) for h in range(first, now) if rng.random() < 0.6}
    posts = {h: {rng.randint(-10, 20): float(rng.randint(1, 5))} for h in range(first, now)
             if rng.random() < 0.4}
    covered = frozenset(range(first, now + 1))
    model = sm.Model(sm.Series(demand, posts, covered, now, first), sm.Book([100], [0, 3]), 100)

    def slow(price, qty, hours):  # the definition: units reaching the stack, hour by hour
        need = model.book.ahead(price) + qty
        rb = sm.r_bucket(price, model.p50)
        times = []
        for w in model.windows(hours):
            got, when = 0.0, hours * 10
            for i, h in enumerate(range(w.start, w.start + hours)):
                got += demand.get(h, 0.0)
                got -= sum(u for b, u in posts.get(h, {}).items() if b < rb)
                if got >= need:
                    when = i + 1
                    break
            times.append((when, w.weight))
        m = sm.weighted_quantile(times, 0.5)
        return None if m is None or m > hours else float(m)

    for hours in sm.HORIZONS:
        for price in (80, 100, 101, 130, 180):
            for qty in (1, 5, 20):
                assert model.eta(price, qty, hours) == slow(price, qty, hours)


def _random_model(seed=7, units=(1, 5)):
    import random
    rng = random.Random(seed)
    now = 10_000
    first = now - 12 * 24
    demand = {h: float(rng.randint(0, 9)) for h in range(first, now) if rng.random() < 0.7}
    posts = {h: {rng.choice((-12, -3, 0, 4, 9)): float(rng.randint(*units))}
             for h in range(first, now) if rng.random() < 0.4}
    covered = frozenset(h for h in range(first, now + 1) if rng.random() < 0.95)
    s = sm.Series(demand, posts, covered, now, first)
    return s, sm.Model(s, sm.Book([100], [0, 3]), 100)


def test_chance_is_the_weighted_share_of_windows_that_sold():
    # The columns and shared lists of the model against the definition of
    # 12.1, summed hour by hour for every window (also with corrections
    # that take units away: negative posts).
    for units in ((1, 5), (-2, 5)):
        s, model = _random_model(units=units)
        for hours in sm.HORIZONS:
            ws = list(model.windows(hours))
            assert ws and len(ws) == len(model.windows(hours))
            total = sum(w.weight for w in ws)
            for price in (70, 79, 80, 95, 100, 101, 109, 120, 180):
                rb = sm.r_bucket(price, model.p50)
                for qty in (1, 4, 15):
                    need = model.book.ahead(price) + qty
                    ok = 0.0
                    for w in ws:
                        span = range(w.start, w.start + hours)
                        have = sum(1 for h in span if h in s.covered)
                        d = max(0.0, sum(s.demand.get(h, 0.0) for h in span)) * hours / have
                        c = max(0.0, sum(u for h in span for b, u in s.posts.get(h, {}).items()
                                         if b < rb)) * hours / have
                        assert math.isclose(w.demand, d, abs_tol=1e-9)
                        assert math.isclose(w.posted_below(rb), c, abs_tol=1e-9)
                        if d >= need and d - c >= need:
                            ok += w.weight
                    assert math.isclose(model.prob(price, qty, hours, raw=True), ok / total,
                                        abs_tol=1e-9)


def test_prices_without_posts_between_them_share_one_list():
    _s, model = _random_model()
    # posts only at the steps -12, -3, 0, 4 and 9: the steps 5 to 9 see the same posts
    assert model.left(8, 5) is model.left(8, 9)
    assert model.left(8, 5) is not model.left(8, 10)
    # nothing is posted below the lowest step: the units bought themselves
    assert model.left(8, -12) is model.windows(8).demands
    assert model.left(8, 10) != model.windows(8).demands


def test_too_few_hour_of_day_windows_are_not_built():
    s, model = _random_model()
    near = sm.windows(s, 8)
    assert 0 < len(near) < 60
    assert len(sm.windows(s, 8, at_least=len(near))) == len(near)
    assert len(sm.windows(s, 8, at_least=60)) == 0
    # the model then uses every hour, as it did when it counted them first
    assert len(near) >= sm.MIN_WINDOWS or len(model.windows(8)) > len(near)
    assert [w.start for w in sm.windows(s, 8)] == sorted(w.start for w in sm.windows(s, 8))


def test_market_floor_is_worked_out_once_per_setting(monkeypatch):
    s = series(10.0)
    model = sm.Model(s, sm.Book.of({100: 5, 110: 10}), p50=100)
    low = sm.market_low(model)
    calls = []
    monkeypatch.setattr(sm, "market_anchor", lambda *a: calls.append(a) or 200)
    assert sm.market_low(model) == low and not calls
    monkeypatch.setattr(sm, "BAIT_SKIP", 0.5)   # a changed setting: again
    assert sm.market_low(model) == 199 and len(calls) == 1


def test_follow_market_up_is_limited_above_p90():
    """P2: a market dearer than every recent sale is followed at most
    FOLLOW_UP_LIMIT above P90; further up the item waits."""
    book = sm.Book.of({3000: 50})
    pct = {"p25": 800, "p50": 900, "p75": 950, "p90": 1000}
    model = sm.Model(series(5.0), book, p50=900)
    r = sm.sell_prices(model, 1, pct, floor=None, cap=1000, cut=0.05)[8]
    assert r.price == 2000 and r.followed_up   # 3000 > 2 x P90: at most 2 x P90
    old = sm.FOLLOW_UP_LIMIT
    sm.FOLLOW_UP_LIMIT = 0.0                   # no limit: follows it as before
    try:
        r = sm.sell_prices(model, 1, pct, floor=None, cap=1000, cut=0.05)[8]
    finally:
        sm.FOLLOW_UP_LIMIT = old
    assert r.price == 2999 and r.followed_up


def test_sell_floor_rules():
    k = {"floor_price": 500, "reserve_price": 700}
    assert sm.sell_floor(k) == 700             # default: the reserve price only
    sm.FLOOR_RULE = True
    try:
        assert sm.sell_floor({"floor_price": 500, "reserve_price": 300}) == 500
    finally:
        sm.FLOOR_RULE = False
    assert sm.sell_floor({"floor_price": 500}) is None


def test_liquidation_value():
    # 10 units, 2 sold a day, 3 days: 6 at the 24 h price, 4 at 85 % of the min price
    v = sm.liquidation_value(10, 1000, 800, 2.0, 0.05)
    assert round(v) == round((6 * 1000 + 4 * 680) * 0.95)
    assert sm.liquidation_value(3, 1000, 800, 2.0, 0.0) == 3000
    assert sm.liquidation_value(0, 1000, 800, 2.0, 0.0) == 0


def test_recommended_price_and_its_chances():
    book = sm.Book.of({1000: 2, 1100: 5})
    pct = {"p25": 800, "p50": 1000, "p75": 1100, "p90": 1200}
    model = sm.Model(series(4.0), book, p50=1000)
    res = sm.sell_prices(model, 1, pct, None, 1200, 0.05)
    rec = sm.recommend(model, 1, res, 0.05, 0.0, [1000, 1100, 1200], None, objective=0)
    assert rec.price == res[8].price and rec.why == "chance"
    assert rec.chances[24] >= rec.chances[8] >= rec.chances[2]
    old = sm.OBJECTIVE
    sm.OBJECTIVE = 1
    try:
        best = sm.recommend(model, 1, res, 0.05, 0.0, [1000, 1100, 1200], None)
    finally:
        sm.OBJECTIVE = old
    assert best.why == "gold per hour" and best.rate is not None
