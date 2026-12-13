"""Throwaway: queue model picks rec; fill table (doc's published table) supplies the shown chance."""
import sys, random, math
sys.path.insert(0, "/home/user/auction-forever/downloader")
from auction_forever import sellmodel as sm, filltable as ft

rng = random.Random(1)
now = 24 * 60
demand, posts = {}, {}
for h in range(now - 40 * 24, now):
    lam = 16.7 * (1.5 if 18 <= h % 24 <= 22 else 0.85)
    # crude Poisson
    demand[h] = sum(1 for _ in range(200) if rng.random() < lam / 200)
    # competitors post ~12 units/h just under P50 (r bucket -1) and 6 at -3 %
    posts[h] = {-1: rng.choice([0, 6, 12, 18, 24]), -2: rng.choice([0, 0, 6, 12])}
series = sm.Series(demand, posts, frozenset(range(now - 40 * 24, now)), now)
book = {9500: 30, 10000: 200, 10500: 400}
model = sm.Model(series, sm.Book.of(book), 10000)
pct = {"p10": 9000, "p25": 9400, "p50": 10000, "p75": 10600, "p90": 11000}
cut, dep_h = 0.05, 30 / 24
for qty in (20, 200, 600):
    res = sm.sell_prices(model, qty, pct, None, pct["p90"], cut, 0.8)
    rec2 = sm.recommend(model, qty, res, cut, dep_h, [10000, 10600, 11000], None, 8, None, 2)
    rec0 = sm.recommend(model, qty, res, cut, dep_h, [10000, 10600, 11000], None, 8, None, 0)
    print(f"qty={qty}: p2/p8/p24 = {[res[h].price for h in (2,8,24)]} probs={[round(res[h].prob or 0,2) for h in (2,8,24)]}")
    for name, rec in (("balanced", rec2), ("chance", rec0)):
        if rec is None:
            print("  ", name, None); continue
        daily = model.demand_quantiles(24, (0.5,))[0]
        ahead = sum(u for p, u in book.items() if p <= rec.price)
        x = (ahead + qty) / daily
        # the published fill table (report section 7.9)
        T = {0: (.48, .69, .83), 1: (.37, .63, .81), 2: (.30, .58, .80), 3: (.24, .53, .76), 4: (.18, .45, .71),
             5: (.16, .42, .69), 6: (.14, .35, .61), 7: (.14, .34, .61), 8: (.09, .30, .53)}
        meas = T[ft.bucket(x)]
        print(f"   {name}: rec={rec.price} listing={rec.listing} queue-model chances={[round(rec.chances[h],2) for h in (2,8,24)]}"
              f" | x={x:.3f} fill-table shown={meas}  daily={daily:.0f}")
    # what Lua posts in Smart mode: 9499; its true fill-table chance
    x_lua = (0 + qty) / daily
    print(f"   Lua Smart price 9499: queue-model={[round(model.prob(9499, qty, h),2) for h in (2,8,24)]} fill-table={T[ft.bucket(x_lua)]}")
