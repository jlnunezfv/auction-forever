import sys, sqlite3
sys.path.insert(0, "/home/user/auction-forever/downloader")
from auction_forever import broker_export as be, markets
cols = [c for _, c in be.FIELDS]
conn = sqlite3.connect(":memory:")
conn.execute("CREATE TABLE item_kpis (region, scope, item_id, suffix, computed_at, " + ", ".join(cols) + ")")
scope = next(s for s in ("pve_horde", "pve_alliance", "pvp_horde") if markets.is_market(s))
row = {c: None for c in cols}
row.update(gear_price=15000, gear_ref=15000, gear_cap=19000, gear_chance_24h=0.3, gear_chance_8h=0.15,
           gear_chance_2h=0.05, rec_price=15000, rec_prob_24h=0.3)
conn.execute("INSERT INTO item_kpis VALUES (?,?,?,?,?," + ",".join("?" * len(cols)) + ")",
             ("eu", scope, 15000, "of the Bear", 1, *[row[c] for c in cols]))
d = be.collect(conn, "eu")
print("markets exported:", list(d["markets"]), "-> variant with gear price but no p2/p8/p24/floor/p50 dropped:",
      not any(m["variants"] for m in d["markets"].values()))
print("repr(float('nan')) ->", be._lua_scalar(float('nan')), "; repr(-inf) ->", be._lua_scalar(float('-inf')))
