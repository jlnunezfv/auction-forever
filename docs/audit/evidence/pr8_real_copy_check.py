"""PR 8 evidence: migration 24 on a copy of the real data, and the constant
budget of a full version 2 journal with open opportunities.

usage: python3 pr8_real_copy_check.py <code dir> <backups dir> <stamp> <work dir>

Copies history-/addon-/stats-<stamp>.db into <work dir> (the backups are only
read), brings the copy to version 23 with the steps before PR 8, records every
table's row count and a hash of every row, runs step 24 alone, and checks that
nothing but the new journal columns changed. Prints JSON.
"""
import hashlib
import json
import random
import shutil
import sys
import time
from pathlib import Path

code, backups, stamp, work = sys.argv[1:5]
sys.path.insert(0, code)
from auction_forever import decisionjournal as dj, luacheck, migrations  # noqa: E402
from auction_forever.history import HistoryDB  # noqa: E402

work_dir = Path(work)
work_dir.mkdir(parents=True, exist_ok=True)
for name in ("history", "addon", "stats"):
    for ext in ("", "-wal", "-shm", "-journal"):
        p = work_dir / f"{name}.db{ext}"
        if p.exists():
            p.unlink()
    shutil.copyfile(Path(backups) / f"{name}-{stamp}.db", work_dir / f"{name}.db")

out: dict = {"stamp": stamp}
all_steps = list(migrations.STEPS)
t0 = time.time()
migrations.STEPS[:] = [s for s in all_steps if s.version <= 23]
db = HistoryDB(work_dir / "history.db")           # the app's own open: schema + steps <= 23
c = db.conn
out["version_before_24"] = migrations.version(c)
out["seconds_to_23"] = round(time.time() - t0, 1)


def tables():
    rows = c.execute("SELECT 'main', name FROM main.sqlite_master WHERE type='table'").fetchall()
    for (schema,) in [r[1:2] for r in c.execute("PRAGMA database_list").fetchall()]:
        if schema not in ("main", "temp"):
            rows += c.execute(f"SELECT '{schema}', name FROM {schema}.sqlite_master"
                              " WHERE type='table'").fetchall()
    return sorted(rows)


def snapshot(skip_columns=()):
    snap = {}
    for schema, name in tables():
        if name.startswith("sqlite_"):
            continue
        cols = [r[1] for r in c.execute(f"PRAGMA {schema}.table_info({name})")]
        keep = [x for x in cols if (name, x) not in skip_columns]
        h = hashlib.sha256()
        n = 0
        sel = ", ".join(f'"{x}"' for x in keep)
        for row in c.execute(f"SELECT {sel} FROM {schema}.{name} ORDER BY {sel}"):
            h.update(repr(row).encode())
            n += 1
        snap[f"{schema}.{name}"] = {"rows": n, "sha256": h.hexdigest()[:16], "columns": len(cols)}
    return snap


new_cols = {("dj_decision", n.split()[0]) for n in migrations.DJ24_DECISION} | \
           {("dj_opportunity", n.split()[0]) for n in migrations.DJ24_OPPORTUNITY}
before = snapshot()
migrations.STEPS[:] = all_steps
t1 = time.time()
out["steps_run"] = migrations.apply(c)
out["seconds_step_24"] = round(time.time() - t1, 2)
out["version_after"] = migrations.version(c)
after = snapshot(skip_columns=new_cols)
changed = {k: (before[k], after.get(k)) for k in before
           if (before[k]["rows"], before[k]["sha256"]) != (after.get(k, {}).get("rows"),
                                                          after.get(k, {}).get("sha256"))
           and k.split(".")[1] != "meta"}
out["tables"] = len(before)
out["tables_changed_except_meta"] = changed
out["meta_change"] = c.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0]
out["new_columns"] = {t: [r[1] for r in c.execute(f"PRAGMA table_info({t})")
                          if (t, r[1]) in new_cols] for t in ("dj_decision", "dj_opportunity")}
out["dj_rows"] = {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                  for t in ("dj_decision", "dj_opportunity", "dj_execution", "dj_gap")}
out["steps_run_again"] = migrations.apply(c)
out["integrity_check"] = {s: c.execute(f"PRAGMA {s}.quick_check").fetchone()[0]
                          for (_, s, _f) in c.execute("PRAGMA database_list").fetchall()
                          if s != "temp"}
db.close()

# -- the constant budget of a full version 2 journal -----------------------------------
rnd = random.Random(8)
T0 = 1767225600
INSTALL, SESSION = "ab12cd34ef01", "6955b500-3-0a"


def esc(v):
    if v is None:
        return ""
    return str(v).replace("%", "%25").replace("|", "%7C")


def record(n, action):
    f = {"v": 2, "d": f"{INSTALL}:{SESSION}:{n}", "o": f"{INSTALL}:{SESSION}:o{n}",
         "oat": T0 + n - 30, "orv": rnd.randint(0, 9), "c": "Jhul-", "t": T0 + n,
         "m": "pve_horde", "i": rnd.randint(1, 30000), "rt": T0 + n - 5, "rk": "POST",
         "rp": rnd.randint(1, 10**7), "rd": 24, "rm": "smart", "rh": "0badf00d",
         "rc": "APP_PRICE,WALL", "a": action, "ev": dj.EVIDENCE[action],
         "em": {"POST": "post", "OVERRIDE": "post", "VENDOR": "merchant", "DISENCHANT": "spell",
                "WAIT": "timeout_changed", "NONE": "timeout", "UNRESOLVED": "interrupted"}[action],
         "av": "2.10.0", "ta": T0 - 600, "ts": T0 - 3600, "tc": T0 - 3500, "tp": T0 - 3400,
         "tl": T0 - 900, "mv": "6/2.0.420/1234abcd/9f8e7d6c/run-123", "dd": round(rnd.random() * 300, 4),
         "oq0": rnd.randint(1, 1000), "oq": rnd.randint(1, 1000), "qa": 0, "bl": 0,
         "ob": f"{INSTALL}:{SESSION}:o{n - 1}", "ols": T0 + n - 1, "qr": rnd.randint(0, 5),
         "oc": "interrupted" if n % 50 == 0 else None}
    if action in ("POST", "OVERRIDE"):
        f.update(ap=f["rp"], aq=rnd.randint(1, 200), ad=24, am="smart", ah="0badf00d", ps=n,
                 ex="sent", p=round(rnd.random(), 4), ph=8, b=f["rp"] - 1, ub=rnd.randint(0, 999),
                 ue=rnd.randint(0, 99), uo=0, ag=3600, sa=12)
    elif action in ("VENDOR", "DISENCHANT"):
        f.update(aq=rnd.randint(1, 20), ex="sent", ap=rnd.randint(1, 9999) if action == "VENDOR" else None)
    elif action != "UNRESOLVED":
        f.update(aq=f["oq"])
    return "|".join(esc(f.get(k)) for k in dj.FIELDS)


actions = list(dj.ACTIONS)
ring = [record(n, actions[n % len(actions)]) for n in range(1, 2501)]
over = [f"s{n}|{n}|{n}|1|full:{actions[n % len(actions)]}" for n in range(500)]
# review P1-40 / P0-37: every open entry carries the frozen recommendation and
# the previous attempt's units; every closed link names its attempt
opened = {f"Jhul-|pve_horde|{100000 + n}|":
          "|".join([f"{INSTALL}:{SESSION}:o{3000 + n}", str(T0 + n), str(n % 7),
                    f"{INSTALL}:{SESSION}:o{1000 + n}", str(rnd.randint(1, 10**7)), "POST",
                    str(T0 + n), str(T0 + n), str(n + 1), str(n + 6),
                    f"{INSTALL}:{SESSION}:o{2000 + n}", "0", "0", "5", "5",
                    f"{INSTALL}:{SESSION}:{8000 + n}", "", "", "24", "", "smart", "0badf00d",
                    "APP_PRICE,WALL,USER_MODE", "rules:new", str(T0 - 600), str(T0 - 3600),
                    str(T0 - 3500), str(T0 - 3400), str(T0 - 900),
                    "6/2.0.420/1234abcd/9f8e7d6c/run-123", str(round(rnd.random() * 300, 4))])
          for n in range(400)}
closed = {f"Jhul-|pve_horde|{200000 + n}|":
          f"{INSTALL}:{SESSION}:o{5000 + n}|{T0 + n}|17|5|{INSTALL}:{SESSION}:{9000 + n}|c"
          for n in range(400)}


def lua_table(d):
    return "{ " + ", ".join(f"[{json.dumps(k)}] = {json.dumps(v)}" for k, v in d.items()) + " }"


text = ("PriceBrokerForeverDB = { [\"dj\"] = { [\"v\"] = 2, [\"install\"] = \"%s\", [\"ring\"] = { %s },"
        " [\"overflow\"] = { %s }, [\"open\"] = %s, [\"closed\"] = %s } }"
        % (INSTALL, ", ".join(json.dumps(r) for r in ring), ", ".join(json.dumps(o) for o in over),
           lua_table(opened), lua_table(closed)))
empty = luacheck.check('PriceBrokerForeverDB = { ["dj"] = { ["v"] = 2 } }').constants
full = luacheck.check(text)
out["budget"] = {
    "ring_strings": len(ring), "overflow_lines": len(over), "open": len(opened),
    "closed": len(closed), "journal_constants": full.constants - empty,
    "journal_bytes": len(text), "lua_ok": full.ok, "fields_per_record": len(dj.FIELDS),
    "open_fields": len(dj.OPEN_FIELDS), "open_entry_bytes": max(len(v) for v in opened.values()),
    "open_entries_parse": all(dj.parse_open(k, v) for k, v in opened.items()),
    "records_parse": all(dj.parse(r) for r in ring),
    "pr6_real_file_constants_13_12": 11472,
    "pr6_real_plus_full_v2_journal": 11472 + full.constants - empty,
    "lua_limit": luacheck.MAX_CONSTANTS,
}
print(json.dumps(out, indent=1, default=str))
