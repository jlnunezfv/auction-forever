"""PR 9 evidence: migration 25 and the unified reconciliation on a copy of
the real data (docs/audit/19).

usage: python3 pr9_real_copy_check.py <code dir> <backups dir> <stamp> <work dir> <out.json>

Copies history-/addon-/stats-<stamp>.db into <work dir> (the backups are only
read), brings the copy to version 24 with the steps before PR 9, records
every table's row count and a hash of every row, runs step 25 alone and
checks that nothing but the new columns / tables changed. Then runs the
reconciliation twice (the second adds no version), in shuffled input orders
(same result), compares it with the two old pairings, measures the timing
evidence of expiry mails, and writes the accounting report of the whole
period. Writes JSON.
"""
import hashlib
import json
import random
import shutil
import sys
import time
from collections import Counter
from pathlib import Path

code, backups, stamp, work, out_path = sys.argv[1:6]
sys.path.insert(0, code)
from auction_forever import accounting, migrations  # noqa: E402
from auction_forever import outcomes as oc  # noqa: E402
from auction_forever.history import HistoryDB, write_tx  # noqa: E402

REGION = "eu"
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
migrations.STEPS[:] = [s for s in all_steps if s.version <= 24]
db = HistoryDB(work_dir / "history.db")
c = db.conn
out["version_before_25"] = migrations.version(c)
out["seconds_to_24"] = round(time.time() - t0, 1)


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
        snap[f"{schema}.{name}"] = {"rows": n, "sha256": h.hexdigest()[:16]}
    return snap


new_cols = {("dj_outcome", n.split()[0]) for n in migrations.DJ25_OUTCOME}
before = snapshot()
migrations.STEPS[:] = all_steps
t1 = time.time()
out["steps_run"] = migrations.apply(c)
out["seconds_step_25"] = round(time.time() - t1, 2)
out["version_after"] = migrations.version(c)
after = snapshot(skip_columns=new_cols)
out["tables_before"] = len(before)
out["tables_changed"] = sorted(k for k in before if (before[k]["rows"], before[k]["sha256"]) != (
    after.get(k, {}).get("rows"), after.get(k, {}).get("sha256")))
out["tables_new"] = sorted(set(after) - set(before))
out["integrity"] = [r[0] for r in c.execute("PRAGMA addon.integrity_check")]

# -- reconciliation ------------------------------------------------------------------------
posts, mails = oc.load(c, REGION)
out["posts"], out["mails"] = len(posts), len(mails)
out["trusted_ids"] = sum(1 for p in posts if p.auction_id)
out["decision_links"] = sum(1 for p in posts if p.decision_id)
now = max([m.received_at for m in mails] + [p.posted_at for p in posts]) + 3600
out["now"] = now
rec = oc.reconcile(posts, mails)
ref = sorted((k, m.match, m.candidates) for k, m in rec.matches.items())
digest = hashlib.sha256(repr((ref, sorted(rec.links))).encode()).hexdigest()[:16]
same = True
rnd = random.Random(7)
for _ in range(5):
    ps, ms = posts[:], mails[:]
    rnd.shuffle(ps)
    rnd.shuffle(ms)
    r2 = oc.reconcile(ps, ms)
    same &= sorted((k, m.match, m.candidates) for k, m in r2.matches.items()) == ref
    same &= sorted(r2.links) == sorted(rec.links)
out["reconcile_hash"] = digest
out["shuffled_orders_identical"] = same
out["summary"] = oc.summary(rec, mails)
mail_of = {m.key: m for m in mails}
post_of = {p.key: p for p in posts}
deltas = [mail_of[mk].received_at - post_of[pk].expiry()
          for pk, mk, _u, _m, basis in rec.links if basis == "expiry_time"]
out["expiry_delay_seconds"] = {
    "n": len(deltas), "min": min(deltas, default=None), "max": max(deltas, default=None),
    "within_60s": sum(1 for d in deltas if 0 <= d <= 60),
    "histogram_minutes": dict(sorted(Counter(d // 60 for d in deltas).items()))}
sold_links = [(post_of[pk], mail_of[mk]) for pk, mk, _u, _m, basis in rec.links
              if basis in ("price_window", "auction_id")]
out["sale_delay_hours"] = dict(sorted(Counter(
    min(48, (m.received_at - p.posted_at) // 3600) for p, m in sold_links).items()))
unknown = [(mail_of[k], m) for k, m in rec.matches.items() if m.match != "exact" and
           m.match != "unique"]
out["not_reliable_examples"] = [
    {"mail": mk.key.split("|", 1)[0], "outcome": mk.outcome, "item": mk.item_id,
     "suffix": mk.suffix, "qty": mk.quantity, "match": mt.match, "reason": mt.reason,
     "candidates": len(mt.candidates)} for mk, mt in sorted(unknown, key=lambda x: x[0].key)]
out["legacy"] = oc.compare_legacy(posts, mails)

# -- versions ----------------------------------------------------------------------------
t2 = time.time()
with write_tx(c):
    out["update_first"] = oc.update(c, REGION, now=now)
with write_tx(c):
    out["update_second"] = oc.update(c, REGION, now=now)
out["seconds_update"] = round(time.time() - t2, 2)
out["rows"] = {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
               for t in ("mail_reconciliation", "post_outcome", "dj_outcome", "outcome_runs")}

# -- accounting ----------------------------------------------------------------------------
since = min(p.posted_at for p in posts)
out["accounting"] = accounting.report(c, REGION, since, now, horizon_h=168)
first_ledger = c.execute("SELECT MIN(at) FROM gold_ledger WHERE region=? AND source LIKE"
                         " 'ah_%'", (REGION,)).fetchone()[0]
if first_ledger:
    led = accounting.report(c, REGION, first_ledger, now, horizon_h=168)
    out["ledger_period"] = {"since": first_ledger, "ledger_ah": {
        s: v for s, v in led["cash_flow"]["by_source"].items() if s.startswith("ah_")},
        "reconciled": led["realized"]["totals"],
        "note": "the ledger pays a deposit when posting and books a sale when its gold is"
                " taken from the mailbox; posts of the period are reconciled by their mails"}
out["accounting_72h"] = accounting.report(c, REGION, since, now, horizon_h=72)["realized"]
text = json.dumps(out, indent=1, sort_keys=True, default=str)
out["results_hash"] = hashlib.sha256(json.dumps(
    {k: out[k] for k in ("summary", "legacy", "accounting", "reconcile_hash")},
    sort_keys=True, default=str).encode()).hexdigest()[:16]
db.close()
Path(out_path).write_text(json.dumps(out, indent=1, sort_keys=True, default=str))
print(json.dumps({k: out[k] for k in ("version_after", "tables_changed", "tables_new",
                                      "summary", "results_hash", "shuffled_orders_identical",
                                      "update_second")}, indent=1, default=str))
