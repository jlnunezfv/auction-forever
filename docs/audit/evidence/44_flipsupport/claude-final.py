"""Final rule (flipsupport.evaluate, default settings) on the 7 runs' evidence."""
import json, sys, collections
sys.path.insert(0, "/home/user/auction-forever/downloader")
from auction_forever import flipsupport as fs
d = json.load(open("/home/user/realdata/fs/all.json"))
DESIGN = {"d20261211-121159", "d20261212-121944", "d20261213-130333"}
rows = []
for x in d:
    e = x["evidence"]["24"]; t = x["t_end"]; R = x["flip_resell"]; U = x["flip_units"]
    if not R:
        continue
    ge, tot, n = e["ge_0.0"], e["total"], e["auctions"]
    sales = []
    if ge:
        sales.append((t, R, ge))
    rest, k = tot - ge, max(n - (1 if ge else 0), 0)
    for i in range(k):
        sales.append((t, R - 1, rest / k))
    scans = [t - i * 3600 for i in range(min(e["scans"], 24))]
    s = fs.evaluate(sales, scans, t, x["computed_at"], U, R)
    o = x["outcome"]
    rows.append({"run": x["run"], "set": "design" if x["run"] in DESIGN else "test",
                 "item": x["item_id"], "name": x["name"], "rec": x["flip_ok"], "U": U, "R": R,
                 "state": s.state, "ge24": ge, "sold24": tot, "sales24": n,
                 "reached": o.get("reached"), "censored": o.get("censored"),
                 "profit": x["flip_profit"]})
json.dump(rows, open("/home/user/realdata/fs/out/final.json", "w"), indent=0)
for sset in ("design", "test"):
    c = collections.Counter(); r = collections.Counter()
    for x in rows:
        if x["set"] != sset: continue
        k = "kept" if x["state"] == fs.SUPPORTED else "blocked"
        c[k] += 1; r[k] += bool(x["reached"]); c[x["state"]] += 1; r[x["state"]] += bool(x["reached"])
        if x["rec"]:
            c["rec_" + k] += 1; r["rec_" + k] += bool(x["reached"])
    print(sset, {k: (c[k], r[k]) for k in sorted(c)})
print("recommended:")
for x in rows:
    if x["rec"] or x["item"] in (2449, 2450, 3818, 13465):
        print(x["set"], x["run"], x["item"], x["name"][:30], x["rec"], x["U"], x["R"], x["ge24"], x["sold24"], x["sales24"], x["state"], x["reached"], x["censored"])
