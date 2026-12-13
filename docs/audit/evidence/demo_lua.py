"""Throwaway: drive Data.Suggest / UI.Decision / GearPlan with concrete numbers."""
import sys
sys.path.insert(0, "/home/user/auction-forever/addon/tests")
from pathlib import Path
from lupa import lua51
import test_price_broker as t

APP = """
PriceBrokerForever_AppData = {
  formatVersion = 1, generatedAt = 1767225600 - 600, region = "eu", homeMarket = "pve_horde",
  realms = {}, suffixes = {}, objective = "balanced",
  wall = { on = true, levels = 10, guard = 0.25, capP75 = true, batch = true, duration = true, cover = 1.5 },
  gear = { on = true, vendorAdvice = true, minMargin = 0, dump = 0.8, stepAfter = 2 },
  fields = { "p2","p8","p24","floor","p50","rec","c2","c8","c24","d24","vel","p75","gpr","gref","gcap","g2","g8","g24","gvend","gde" },
  markets = { pve_horde = { name = "PvE Horde", items = {
     -- commodity: queue-model rec 10499 (just under the 1.05g level), measured chances at rec
     [1001] = { 9000, 10000, 10499, 9400, 10000, 10499, 0.16, 0.42, 0.69, 400, 16.7, 11000 },
     -- reserve floor above the cheapest
     [1002] = { 9000, 10000, 10499, 9800, 10000, 10499, 0.16, 0.42, 0.69, 400, 16.7, 11000 },
     -- gear: price 10g, P(24h)=0.20, vendor 2g
     [2001] = { nil, nil, nil, nil, 100000, 100000, 0.05, 0.12, 0.20, nil, nil, nil, 100000, 100000, 125000, 0.05, 0.12, 0.20, 20000, nil },
  }, variants = {} } },
}
"""
lua = lua51.LuaRuntime(unpack_returned_tuples=True)
lua.execute((t.HERE / "broker_mock.lua").read_text())
lua.execute(APP)
ns = lua.table()
files, _ = t.toc()
for name in files:
    chunk = lua.eval("function(code, name) return assert(loadstring(code, name)) end")((t.ADDON / name).read_text(), name)
    chunk("PriceBrokerForever", ns)
lua.globals().Mock.FireEvent("ADDON_LOADED", "PriceBrokerForever")
lua.globals().Mock.FireEvent("PLAYER_LOGIN")
D, UI = ns.Data, ns.UI
S = ns.settings or lua.eval("{}")
mk = lua.eval("function(list) local t = {} for i, v in ipairs(list) do t[i] = { unitPrice = v[1], quantity = v[2] } end return t end")
def auctions(rows):
    return mk(lua.table_from([lua.table_from(r) for r in rows]))
settings = lua.eval("{ sellWithin = 8, priceMode = 'smart', neverBelowCheapest = true, respectFloor = true, maxRaisePercent = 50 }")

print("== Case 1: Smart undercuts below rec; SELL line shows rec's chance ==")
e = D.Entry(D, 1001, "", "pve_horde")
book = [(9500, 30), (10000, 200), (10500, 400)]
for qty in (20, 600):
    ctx = lua.eval("function(q) return { commodity = true, qty = q } end")(qty)
    price, reason = D.Suggest(e, auctions(book), settings, None, None, None, None, ctx)[:2]
    verb, text = UI.Decision(e, price, qty, settings, "pve_horde", None)
    print(f"qty={qty}: price={price} reason={reason!r}\n   decision={text!r}")

print("== Case 2: reserve floor above cheapest -> Wait ==")
e2 = D.Entry(D, 1002, "", "pve_horde")
r = D.Suggest(e2, auctions(book), settings, None, None, None, None, lua.eval("{commodity=true, qty=20}"))
print(r[0], r[1])

print("== Case 3: gear plan, P24=0.20, price 10g, vendor 2g; ctx.cut forced 0.05 ==")
e3 = D.Entry(D, 2001, "", "pve_horde")
for dep in (2000, 5000):
    ctx = lua.eval(f"{{ commodity = false, qty = 1, deposits = {{ [2] = {dep//12}, [8] = {dep//3}, [24] = {dep} }}, vendor = 20000, cut = 0.05 }}")
    plan = D.GearPlan(e3, auctions([]), ctx, D.App(D))
    print(f"deposit24={dep}: hours={plan.hours} chance={plan.chance} ev={plan.ev:.0f} alt={plan.alt} post={plan.post}")
    # with neutral cut
    ctx.cut = 0.15
    plan = D.GearPlan(e3, auctions([]), ctx, D.App(D))
    print(f"   neutral cut 0.15: ev={plan.ev:.0f} post={plan.post}")
