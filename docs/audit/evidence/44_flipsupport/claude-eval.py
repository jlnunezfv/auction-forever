"""Recent support of every flip the app proposed in one statistics run, and
what happened next. Read-only (immutable=1).

Usage: python3 claude-eval.py <run label> <stats db> <evidence history db> <live history db> <out json>

* proposals: item_kpis rows of pve_horde with flip_units > 0 (flip_ok 1 =
  recommended, 0 = near miss), computed at T (the run's computed_at).
* evidence (what the app knew at T): the run's own history file (a backup
  taken right after the run) or the live file, auctions ended at or before the
  run's newest scan only.
* outcome (known now): genuine units sold above the resale price in the 24 h
  after the run, from the live file.
Genuine sale: outcome 'sold' and no cancel signal (filltable.py), its units
sold_quantity, its time ended_at (the scan that noticed it).
"""
import json
import sqlite3
import sys

LABEL, STATS, EVID, LIVE, OUT = sys.argv[1:6]
REG, HOUSE, SCOPE = "eu", 114, "pve_horde"
WINDOWS = (6, 12, 24, 48)
TOLS = (0.0, 0.05, 0.10)


def ro(p):
    c = sqlite3.connect(f"file:{p}?immutable=1", uri=True)
    c.execute("PRAGMA temp_store=memory")
    return c


st = ro(STATS)
ev = ro(EVID)
live = ro(LIVE) if LIVE != EVID else ev
cols = ("item_id", "suffix", "computed_at", "flip_ok", "flip_why", "flip_units", "flip_max_buy",
        "flip_resell", "flip_prob", "flip_profit", "flip_cost", "min_price_now", "buy_vwap", "p25",
        "p50", "p75", "p90", "fair_value", "flip_z", "listed_units", "velocity_per_hour",
        "demand_24h_p50", "grade", "regime_change")
rows = [dict(zip(cols, r)) for r in st.execute(
    f"SELECT {', '.join(cols)} FROM item_kpis WHERE region=? AND scope=? AND flip_units > 0",
    (REG, SCOPE))]
T = max(r["computed_at"] for r in rows) if rows else None
t_end = ev.execute("SELECT MAX(taken_at) FROM snapshots WHERE region=? AND house_id=? AND"
                   " taken_at <= ?", (REG, HOUSE, T)).fetchone()[0]
live_last = live.execute("SELECT MAX(taken_at) FROM snapshots WHERE region=? AND house_id=?",
                         (REG, HOUSE)).fetchone()[0]
scans = [t for (t,) in ev.execute("SELECT taken_at FROM snapshots WHERE region=? AND house_id=?"
                                  " AND taken_at > ? AND taken_at <= ?",
                                  (REG, HOUSE, t_end - 48 * 3600, t_end))]
names = dict(live.execute("SELECT item_id, name FROM items WHERE item_id IN (%s)" % ",".join(
    str(r["item_id"]) for r in rows) or "0"))
SQL = ("SELECT ended_at, unit_price, sold_quantity FROM auctions INDEXED BY ix_auctions_item"
       " WHERE region=? AND house_id=? AND item_id=? AND COALESCE(suffix, '')=? AND first_seen >= ?"
       " AND ended_at > ? AND ended_at <= ? AND outcome='sold' AND COALESCE(cancel_signal, '')=''"
       " AND unit_price > 0 AND sold_quantity > 0")
out = []
for r in rows:
    item, sfx, units, resell = r["item_id"], r["suffix"] or "", r["flip_units"], r["flip_resell"]
    if not resell:
        continue
    past = ev.execute(SQL, (REG, HOUSE, item, sfx, t_end - 96 * 3600, t_end - 48 * 3600,
                            t_end)).fetchall()
    after = live.execute(SQL, (REG, HOUSE, item, sfx, t_end - 48 * 3600, t_end,
                               t_end + 24 * 3600)).fetchall()
    e = {}
    for w in WINDOWS:
        sel = [(p, q) for t, p, q in past if t > t_end - w * 3600]
        tot = sum(q for _, q in sel)
        med = None
        if tot:
            acc = 0
            for p, q in sorted(sel):
                acc += q
                if acc >= tot / 2:
                    med = p
                    break
        e[w] = {"total": tot, "auctions": len(sel), "median": med,
                "scans": sum(1 for t in scans if t > t_end - w * 3600),
                **{f"ge_{tol}": sum(q for p, q in sel if p >= resell * (1 - tol)) for tol in TOLS}}
    o = {"gt": sum(q for t, p, q in after if p > resell),
         "ge": sum(q for t, p, q in after if p >= resell),
         "total": sum(q for _, _, q in after),
         "hours_known": round(max(0, min(live_last, t_end + 24 * 3600) - t_end) / 3600, 2)}
    o["reached"] = o["gt"] >= units
    o["censored"] = o["hours_known"] < 24
    out.append({"run": LABEL, "T": T, "t_end": t_end, "name": names.get(item), **r,
                "evidence": e, "outcome": o})
json.dump({"run": LABEL, "T": T, "t_end": t_end, "live_last": live_last, "rows": out},
          open(OUT, "w"))
print(LABEL, T, t_end, len(out), "proposals", sum(x["flip_ok"] for x in out), "recommended")
