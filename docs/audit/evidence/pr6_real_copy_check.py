"""PR 6 evidence: migration 23 on a copy of the real data and the constant
budget of the real PriceBrokerForever.lua with a full decision journal.

usage: python3 claude-p6-check.py <code dir> <v22 scratch db> <work dir> <SavedVariables .lua>
Reads the scratch db and the saved file; writes only <work dir>/p6.db and prints JSON.
"""
import json
import os
import random
import re
import shutil
import sqlite3
import sys

code, src, work, saved = sys.argv[1:5]
sys.path.insert(0, code)
from auction_forever import decisionjournal as dj, luacheck, migrations, ownresults, schema  # noqa

out = {}
dst = os.path.join(work, "p6.db")
for ext in ("", "-wal", "-shm", "-journal"):
    if os.path.exists(dst + ext):
        os.remove(dst + ext)
shutil.copyfile(src, dst)
conn = sqlite3.connect(dst)
q = lambda s: conn.execute(s).fetchone()[0]  # noqa: E731
out["version_before"] = q("SELECT value FROM meta WHERE key='schema_version'")
before = conn.execute("SELECT * FROM my_posts ORDER BY region, character, posted_at, item_id,"
                      " quantity, unit_price, ident").fetchall()
counts_before = {t: q(f"SELECT COUNT(*) FROM {t}") for t in
                 ("my_posts", "my_post_collisions", "my_auction_results", "addon_scans", "my_buys")}
conn.executescript(schema.SCHEMA)          # what HistoryDB does before the steps
conn.commit()
out["steps_run"] = migrations.apply(conn)
out["version_after"] = q("SELECT value FROM meta WHERE key='schema_version'")
after = conn.execute("SELECT * FROM my_posts ORDER BY region, character, posted_at, item_id,"
                     " quantity, unit_price, ident").fetchall()
out["my_posts_rows"] = [len(before), len(after)]
out["my_posts_unchanged"] = [r[:-2] for r in after] == before
out["decision_id_journal_all_null"] = all(r[-2:] == (None, None) for r in after)
out["counts_before"] = counts_before
out["counts_after"] = {t: q(f"SELECT COUNT(*) FROM {t}") for t in counts_before}
out["dj_tables"] = {t: q(f"SELECT COUNT(*) FROM {t}") for t in
                    ("dj_install", "dj_opportunity", "dj_decision", "dj_execution",
                     "dj_conflict", "dj_outcome", "dj_gap", "kpi_market_runs")}
out["steps_run_again"] = migrations.apply(conn)

data = open(saved, "rb").read()
raw = ownresults.read_broker(data)
rep = dj.import_journal(conn, raw, "eu")
out["real_file_journal_import"] = rep.as_dict()
out["real_file_has_dj"] = isinstance(raw.get("dj"), dict)

text = data.decode("latin-1")
base = luacheck.check(text)
out["real_constants"] = base.constants
out["real_ok"] = base.ok
logs = {k: len(ownresults._list(raw.get(k))) for k in ("postLog", "buyLog", "buyTries")}
out["real_logs"] = logs

# a full journal: 2,000 waiting + 500 kept after import (1 in 5 an execution record),
# 500 overflow lines, 300 open
rnd = random.Random(6)
inst = "9f3a1c2e7b10"
recs, over, opens = [], [], []
for n in range(1, 2501):
    blk = n // 40     # one session per 40 numbers (seq 1..40)
    sess = f"6955{blk:04x}-{blk % 4096:x}-{blk * 37 % 256:02x}"
    f = {"v": 1, "d": f"{inst}:{sess}:{n % 40 + 1}", "o": f"{inst}:{sess}:o{n % 40 + 1}",
         "oat": 1797100000 + n * 37, "orv": rnd.randint(0, 9), "c": "Personaje-Realmname",
         "t": 1797100000 + n * 40, "m": "pve_horde", "i": rnd.randint(1, 250000),
         "s": rnd.choice(["", "of the Bear", "of the Eagle"]), "b": rnd.randint(1, 10**7),
         "rk": "POST", "rp": rnd.randint(1, 10**7), "rd": 24, "a": rnd.choice(["POST", "OVERRIDE"]),
         "ap": rnd.randint(1, 10**7), "aq": rnd.randint(1, 200), "ad": 24, "ps": 10000 + n,
         "ex": "sent", "p": f"{rnd.random():.4f}", "ph": 8, "rc": "APP_PRICE,USER_PRICE",
         "av": "2.8.0", "ah": f"{rnd.getrandbits(32):08x}", "x": "rules:new",
         "ta": 1797100000 + n, "ts": 1797099000 + n, "tc": 1797098000 + n, "tp": 1797098500 + n,
         "tl": 1797090000 + n, "mv": f"6/2.0.401/{rnd.getrandbits(32):08x}/{rnd.getrandbits(32):08x}",
         "ub": rnd.randint(0, 9999), "ue": rnd.randint(0, 999), "uo": rnd.randint(0, 99),
         "dd": f"{rnd.random() * 500:.4f}", "ag": rnd.randint(0, 99999), "sa": rnd.randint(0, 999)}
    if n % 5 == 0 and n % 40:   # an execution record (review P0-17) for the decision before it
        e = {"v": "E1", "e": f"{inst}:{sess}:{n % 40 + 1}", "d": f"{inst}:{sess}:{n % 40}",
             "t": 1797100000 + n * 40 + 3, "r": rnd.choice(["confirmed", "unknown"]),
             "mt": "single"}
        e["id"] = rnd.randint(1, 2**31) if e["r"] == "confirmed" else None
        recs.append("|".join("" if e.get(k) is None else str(e[k]) for k in dj.EXEC_FIELDS))
        continue
    f.update(rt=f["t"] - 20, rq=f["aq"], rm="smart", rh=f["ah"], am="smart")
    recs.append("|".join("" if f.get(k) is None else str(f[k]) for k in dj.FIELDS))
for n in range(500):
    over.append(f"6955{n:04x}-{n:x}-{n % 256:02x}|{n + 1}|{n + 3}|3|full")
for n in range(300):
    opens.append((f"Personaje-Realmname|pve_horde|{100000 + n}|",
                  f"{inst}:6955aaaa-1-01:o{n}|1797100000|{n % 7}||{rnd.randint(1, 10**7)}"))


def lq(s):
    return json.dumps(s)


dj_lua = ('\n["dj"] = {\n["v"] = 1,\n["install"] = "' + inst + '",\n["loads"] = 4095,\n["activatedAt"] = 1797090000,\n["ring"] = {\n'
          + ",\n".join(lq(r) for r in recs) + ",\n},\n[\"overflow\"] = {\n"
          + ",\n".join(lq(o) for o in over) + ",\n},\n[\"open\"] = {\n"
          + ",\n".join(f"[{lq(k)}] = {lq(v)}" for k, v in opens) + ",\n},\n},")
m = re.search(r"PriceBrokerForeverDB\s*=\s*\{", text)
full = text[:m.end()] + dj_lua + text[m.end():]
res = luacheck.check(full)
out["with_full_journal_constants"] = res.constants
out["with_full_journal_ok"] = res.ok
out["journal_constants"] = res.constants - base.constants
out["journal_bytes"] = len(dj_lua.encode())
out["limit"] = luacheck.MAX_CONSTANTS
out["headroom"] = luacheck.MAX_CONSTANTS - res.constants
# the importer reads the full synthetic journal (2,500 records, 500 overflow lines)
raw2 = ownresults.read_broker(full.encode("latin-1"))
rep2 = dj.import_journal(conn, raw2, "eu")
out["synthetic_import"] = {k: v for k, v in rep2.as_dict().items() if k != "warnings"}
rep3 = dj.import_journal(conn, raw2, "eu")
out["synthetic_reimport_new"] = rep3.new
conn.close()
os.remove(dst)
print(json.dumps(out, indent=1))
