import sys
sys.path.insert(0, "/home/user/auction-forever/downloader")
from auction_forever import flipbudget as fb, flipping as fl, sellmodel as sm
# 1. double P in selector
A = dict(p=0.95, E=1000); B = dict(p=0.55, E=1700)
print("selector value A,B:", fb.value(A["E"],A["p"]), fb.value(B["E"],B["p"]))
# 2. crafting AH formula vs geometric relist expectation
price, cut, dep, P = 10000, 0.05, 300, 0.80
code = price*(1-cut) - (1-P)*dep
relist = price*(1-cut) - (1-P)/P*dep            # relist until sold, same price & P each time
one_shot = P*price*(1-cut) + (1-P)*(0.85*price*(1-cut) - dep)  # one listing then liquidate
print("craft AH/unit code=%.0f relist-forever=%.0f one-shot+liquidate=%.0f" % (code, relist, one_shot))
# 3. craft floor whole deposit vs expected loss
cost = 5000
print("floor code=%.0f  breakeven if sold=%.0f  with expected dep loss=%.0f" % ((cost+dep)/(1-cut), cost/(1-cut), (cost+(1-P)/P*dep)/(1-cut)))
# 4. Kelly example
p, units, resell, unit_cost = 0.8, 10, 1000, 700
p24, floor, day = 950, 800, 50
cost = units*unit_cost
uns = fl.UNSOLD_VALUE*sm.liquidation_value(units,p24,floor,day,cut)/units
gain=(units*resell*(1-cut)-cost)/cost; loss=-(units*uns-cost)/cost
print("unsold/unit=%.0f gain=%.3f loss=%.3f kelly_full=%s quarter=%s" % (uns,gain,loss, fl.kelly(p,gain,loss), (fl.kelly(p,gain,loss) or 0)*0.25))
# 5 lognormal median vs mean
import math
for s in (0.15,0.3,0.5):
    print("sigma",s,"mean/median-1=%.3f"%(math.exp(s*s/2)-1))
