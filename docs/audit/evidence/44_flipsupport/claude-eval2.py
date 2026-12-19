"""The PR's recent-support check (claude-flipsupport-mod.py = flipsupport.py)
on every flip the app proposed in one statistics run, and what happened next.
Read-only (immutable=1).

Usage: python3 claude-eval2.py <run label> <stats db> <evidence history db> <live history db> <out json>

* proposals: item_kpis rows of pve_horde with flip_units > 0 (flip_ok 1 =
  recommended, 0 = near miss), computed at T.
* state: flipsupport.check on the evidence file (a backup taken right after
  the run, or the live file) with the window ending at the run's newest scan.
* outcome (unchanged back-test label, known now): genuine units (outcome sold,
  no cancel sign) sold above the resale price in the 24 h after the run; the
  proposal reached when they cover its units; censored when 24 h are not known.
"""
import importlib.util
import json
import pathlib
import sqlite3
import sys

here = pathlib.Path(__file__).parent
spec = importlib.util.spec_from_file_location("fsmod", here / "claude-flipsupport-mod.py")
fs = importlib.util.module_from_spec(spec)
sys.modules["fsmod"] = fs
spec.loader.exec_module(fs)
fs.HOURS = 24
fs.window_hours = lambda: 24   # = flipping.HORIZON (no package import)

LABEL, STATS, EVID, LIVE, OUT = sys.argv[1:6]
REG, HOUSE, SCOPE = "eu", 114, "pve_horde"


def ro(p):
    c = sqlite3.connect(f"file:{p}?immutable=1", uri=True)
    c.execute("PRAGMA temp_store=memory")
    return c


st, ev = ro(STATS), ro(EVID)
live = ro(LIVE) if LIVE != EVID else ev
cols = ("item_id", "suffix", "computed_at", "flip_ok", "flip_units", "flip_resell", "flip_profit")
rows = [dict(zip(cols, r)) for r in st.execute(
    f"SELECT {', '.join(cols)} FROM item_kpis WHERE region=? AND scope=? AND flip_units > 0",
    (REG, SCOPE))]
T = max(r["computed_at"] for r in rows)
t_end = ev.execute("SELECT MAX(taken_at) FROM snapshots WHERE region=? AND house_id=? AND"
                   " taken_at <= ?", (REG, HOUSE, T)).fetchone()[0]
live_last = live.execute("SELECT MAX(taken_at) FROM snapshots WHERE region=? AND house_id=?",
                         (REG, HOUSE)).fetchone()[0]
scans = fs.scan_times(ev, REG, (HOUSE,), t_end)
names = dict(live.execute("SELECT item_id, name FROM items WHERE item_id IN (%s)" % ",".join(
    str(r["item_id"]) for r in rows) or "0"))
AFTER = ("SELECT unit_price, sold_quantity FROM auctions INDEXED BY ix_auctions_item"
         " WHERE region=? AND house_id=? AND item_id=? AND COALESCE(suffix, '')=?"
         " AND first_seen >= ? AND ended_at > ? AND ended_at <= ? AND outcome='sold'"
         " AND COALESCE(cancel_signal, '')='' AND unit_price > 0 AND sold_quantity > 0")
out = []
for r in rows:
    item, sfx, units, resell = r["item_id"], r["suffix"] or "", r["flip_units"], r["flip_resell"]
    if not resell:
        continue
    s = fs.check(ev, REG, (HOUSE,), (item, sfx), t_end, T, units, resell, scans)
    after = live.execute(AFTER, (REG, HOUSE, item, sfx, t_end - 48 * 3600, t_end,
                                 t_end + 24 * 3600)).fetchall()
    gt = sum(q for p, q in after if p > resell)
    known = round(max(0, min(live_last, t_end + 24 * 3600) - t_end) / 3600, 2)
    out.append({"run": LABEL, "T": T, "t_end": t_end, "name": names.get(item), **r,
                "state": s.state, **s.fields(), "sales": s.sales, "coverage": s.coverage,
                "age_h": s.age_h, "after_gt": gt, "reached": gt >= units, "censored": known < 24})
json.dump({"run": LABEL, "T": T, "t_end": t_end, "live_last": live_last, "rows": out},
          open(OUT, "w"))
print(LABEL, T, t_end, len(out), "proposals", sum(x["flip_ok"] for x in out), "recommended",
      {k: sum(1 for x in out if x["state"] == k) for k in fs.STATES})
