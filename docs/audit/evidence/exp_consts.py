import sys, random
sys.path.insert(0, "/home/user/auction-forever/downloader")
from auction_forever import broker_export as be
from lupa import lua51
def make(n_items, n_markets):
    fields=[s for s,_ in be.FIELDS]
    mk={}
    rnd=random.Random(1)
    for m in range(n_markets):
        items={}
        for i in range(n_items):
            items[100000+i]=[rnd.randint(1,10**9) for _ in range(12)]
        mk[f"pve_m{m}"]={"name":f"M{m}","dataAt":1,"items":items,"variants":{}}
    data={"formatVersion":1,"generatedAt":1,"region":"eu","homeMarket":"pve_horde","realms":{},"suffixes":{},
          "fields":fields,"markets":mk,"shopping":[],"craftVendor":[],"sellQueue":[],"craftList":[]}
    return be.to_lua(data)
for n_items,n_m in [(5000,3),(10000,3),(25000,1)]:
    text=make(n_items,n_m)
    L=lua51.LuaRuntime()
    f=L.eval("function(s) local f,err=loadstring(s,'Data.lua'); if not f then return 'ERR '..tostring(err) end; f(); return 'OK' end")
    print(n_items,n_m, n_items*n_m*12, "distinct-ish numbers ->", f(text)[:120])
print(repr(be._lua_scalar(float('nan'))), repr(be._lua_scalar(float('inf'))))
try: print(be._value("p2", float('inf')))
except Exception as e: print("p2 inf ->", type(e).__name__, e)
