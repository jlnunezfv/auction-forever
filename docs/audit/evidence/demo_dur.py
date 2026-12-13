import sys
sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent))
exec(open(__import__("pathlib").Path(__file__).parent / "demo_lua.py").read().split('print("== Case 1')[0])
e = lua.eval("{ p8 = 10000, l8 = 24, rec = 10499, recL = 2, c2 = 0.30, c8 = 0.55, c24 = 0.75 }")
s = lua.eval("{ sellWithin = 8, duration = 0 }")
print("DurationIndex ->", D.DurationIndex(s, e), "(1=2h, 2=8h, 3=24h); recL=2 is ignored")
# price above rec but <= p8 shows 80%; price below rec shows rec's chance
for price in (9000, 10499, 10500):
    print(price, UI.Decision(lua.eval("{ p8 = 11000, rec = 10499, c2 = 0.30, c8 = 0.55, c24 = 0.75 }"), price, 10, s, "pve_horde", None)[1])
