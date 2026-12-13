import sys
sys.path.insert(0, "/home/user/auction-forever/downloader")
from auction_forever import sellmodel as sm
res = {2: sm.HorizonResult(2, price=9000, listing=2), 8: sm.HorizonResult(8, price=None, wait=True),
       24: sm.HorizonResult(24, price=11000, listing=24)}
base = res.get(8) or next((r for r in res.values() if r.price), None)
print("bool(HorizonResult with price None) =", bool(res[8]), "-> base.price =", base.price,
      "; the 'or next(...)' fallback to p2/p24 never runs")
# gold per hour: implied time value
def rate(P, p, t, L, cut=0.05, d=30/24):
    return (P*p*(1-cut) - (1-P)*d*L) / (P*t + (1-P)*L)
for name, P, p, t, L in (("A cheap", 0.98, 10000, 6, 24), ("B dear", 0.60, 10499, 10, 24)):
    r = rate(P, p, t, L); per_item = (P*p*0.95 - (1-P)*30/24*L)/P; hours = (P*t+(1-P)*L)/P
    print(f"{name}: rate={r:.0f} c/h, value per item if reposted until sold={per_item:.0f} c, expected hours={hours:.1f}")
