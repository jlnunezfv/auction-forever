import sys, math
sys.path.insert(0, "/home/user/auction-forever/downloader")
from auction_forever import selltiming as st
usual = 10000
for below in (0.06, 0.10, 0.20):
    price_now = int(usual * (1 - below))
    k = {"half_life_h": 24.0, "p75": 10600}
    res = st.reserve_price(k, price_now, None, None, usual)
    kk = dict(k, price_vs_normal=price_now / usual - 1)
    gains = [st.day_change(kk, d, {}, 0) - st.WAIT_COST_DAY * d for d in (1, 2, 3)]
    best = max(gains)
    print(f"cheapest {below:.0%} under fair value: reserve={res} ({res/price_now-1:+.1%} over cheapest);"
          f" timing best day gain={best:+.3f} -> {'Wait' if best >= st.WAIT_MIN_GAIN else 'Sell now'}")
