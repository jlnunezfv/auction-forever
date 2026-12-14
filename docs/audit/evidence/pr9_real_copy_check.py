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
out["trusted_client_ids"] = sum(1 for p in posts if p.client_id)
out["sale_mails_with_an_inferred_api_id"] = sum(1 for m in mails if m.api_id)
out["client_ids_equal_to_an_api_id"] = len({p.client_id for p in posts if p.client_id} &
                                           {m.api_id for m in mails if m.api_id})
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
              if basis in ("price_window", "window_no_price", "auction_id")]
out["sale_delay_hours"] = dict(sorted(Counter(
    min(48, (m.received_at - p.posted_at) // 3600) for p, m in sold_links).items()))
unknown = [(mail_of[k], m) for k, m in rec.matches.items() if m.match != "exact" and
           m.match != "unique"]
out["not_reliable_examples"] = [
    {"mail": mk.key.split("|", 1)[0], "outcome": mk.outcome, "item": mk.item_id,
     "suffix": mk.suffix, "qty": mk.quantity, "match": mt.match, "reason": mt.reason,
     "candidates": len(mt.candidates)} for mk, mt in sorted(unknown, key=lambda x: x[0].key)]
out["legacy"] = oc.compare_legacy(posts, mails)

out["conservation"] = oc.conservation(rec, posts, mails)
out["mails_by_basis"] = dict(sorted(Counter(m.basis for m in rec.matches.values()).items(),
                                    key=lambda kv: str(kv[0])))

# -- versions: plan outside the lock, write inside; preserved across later runs ----------
t2 = time.time()
pl = oc.plan(c, REGION, now=now)
t3 = time.time()
with write_tx(c):
    out["update_first"] = oc.write(c, pl)
t4 = time.time()
out["timing_first"] = {"plan_s": round(t3 - t2, 2), "write_lock_s": round(t4 - t3, 3)}
VERSION_TABLES = ("mail_reconciliation", "post_outcome", "dj_outcome")


def rows_of(table):
    return c.execute(f"SELECT * FROM {table} ORDER BY 1, 2, 3, 4").fetchall()


first_rows = {t: rows_of(t) for t in VERSION_TABLES}
t5 = time.time()
pl2 = oc.plan(c, REGION, now=now)
with write_tx(c):
    out["update_second"] = oc.write(c, pl2)
out["timing_second"] = {"total_s": round(time.time() - t5, 2)}
later = now + 10 * 86400           # a run ten days later: outcomes mature / freeze
with write_tx(c):
    out["update_ten_days_later"] = oc.update(c, REGION, now=later)
kept = {t: set(first_rows[t]) <= set(rows_of(t)) for t in VERSION_TABLES}
out["prior_versions_preserved"] = kept
out["rows"] = {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
               for t in VERSION_TABLES + ("outcome_runs",)}
out["states"] = dict(c.execute("SELECT horizon_h || ':' || state, COUNT(*) FROM post_outcome o"
                               " WHERE version = (SELECT MAX(version) FROM post_outcome x WHERE"
                               " x.post_key = o.post_key AND x.horizon_h = o.horizon_h)"
                               " GROUP BY 1").fetchall())
out["horizon_overlap"] = {h: oc.horizon_overlap(c, REGION, h) for h in oc.HORIZONS}
out["frozen_versions_conservation"] = {
    h: oc.horizon_overlap(c, REGION, h)["mails_on_several_posts"] for h in oc.HORIZONS}

# -- accounting at one common cutoff -----------------------------------------------------
since = min(p.posted_at for p in posts)
t6 = time.time()
out["accounting"] = accounting.report(c, REGION, since, now, horizon_h=168, cutoff=now,
                                      api=True)
out["seconds_accounting_with_api_links"] = round(time.time() - t6, 1)
again = accounting.report(c, REGION, since, now, horizon_h=168, cutoff=now, api=True)


def stable(r):
    r = json.loads(json.dumps(r, sort_keys=True, default=str))
    r["scopes"].pop("computed_at", None)       # the run time, not a result
    return json.dumps(r, sort_keys=True)


out["accounting_deterministic"] = stable(again) == stable(out["accounting"])
# final review P0-44b: cost units = the sales inside each outcome horizon
out["cost_units_by_horizon"] = {}
for h in oc.HORIZONS:
    r = accounting.report(c, REGION, since, now, horizon_h=h, cutoff=now)
    cb = r["cost_basis"]
    out["cost_units_by_horizon"][h] = {
        "realized_sold_qty": r["realized"]["totals"]["sold_qty"],
        "cost_sold_units_reported": cb["sold_units_reported"],
        "fifo_units": cb["fifo_estimated"]["units"], "unknown_units": cb["unknown_cost"]["units"],
        "aligned": r["realized"]["totals"]["sold_qty"] == cb["sold_units_reported"]
        == cb["fifo_estimated"]["units"] + cb["unknown_cost"]["units"]}
# final review §5: clean validation datasets and the write guard
out["clean_outcomes"] = {h: {k: (len(v) if isinstance(v, list) else v)
                             for k, v in oc.clean_outcomes(c, REGION, h).items()}
                         for h in oc.HORIZONS}
tg = time.time()
out["guard"] = {"equal_to_last_plan": oc.guard(c, REGION) == oc.plan(c, REGION, now=later).guard,
                "seconds": round(time.time() - tg, 2)}
mid = since + (now - since) // 2
halves = [accounting.report(c, REGION, a, b, horizon_h=168, cutoff=now)
          for a, b in ((since, mid), (mid, now))]


def add(key_path):
    def get(r):
        x = r
        for k in key_path:
            x = x.get(k, 0) if isinstance(x, dict) else 0
        return x
    return [get(h) for h in halves], get(out["accounting"])


checks = {}
for path in (("realized", "totals", "sold_qty"), ("realized", "totals", "gross_known"),
             ("realized", "totals", "deposit_lost_known"),
             ("realized", "totals", "ah_contribution_known"),
             ("cost_basis", "fifo_estimated", "units"), ("cost_basis", "fifo_estimated", "cost"),
             ("cost_basis", "unknown_cost", "units"), ("cash_flow", "ah_net_cash")):
    parts, whole = add(path)
    checks[".".join(path)] = {"halves": parts, "whole": whole, "equal": sum(parts) == whole}
out["periods_consistency"] = checks
first_ledger = c.execute("SELECT MIN(at) FROM gold_ledger WHERE region=? AND source LIKE"
                         " 'ah_%'", (REGION,)).fetchone()[0]
if first_ledger:
    led = accounting.report(c, REGION, first_ledger, now, horizon_h=168, cutoff=now)
    out["ledger_period"] = {"since": first_ledger, "ledger_ah": {
        s: v for s, v in led["cash_flow"]["by_source"].items() if s.startswith("ah_")},
        "reconciled": led["realized"]["totals"],
        "note": "the ledger pays a deposit when posting and books a sale when its gold is"
                " taken from the mailbox; posts of the period are reconciled by their mails"}
out["accounting_72h"] = accounting.report(c, REGION, since, now, horizon_h=72,
                                          cutoff=now)["realized"]
# §11: gear relisting, per item: posts, failures, sold, deposits lost
gear = accounting._gear(c)
book = accounting.Book(c, REGION, now)
by_item: dict = {}
for p in book.posts:
    if not p.suffix and p.item_id not in gear:
        continue
    o = book.outcome(p, 168)
    r = by_item.setdefault(f"{p.item_id}|{p.suffix}", {"posts": 0, "failed": 0, "sold": 0,
                                                         "deposit_lost": 0, "gross": 0,
                                                         "unresolved": 0})
    r["posts"] += 1
    r["failed"] += 1 if (o["expired_qty"] or o["cancelled_qty"]) else 0
    r["sold"] += 1 if o["sold_qty"] else 0
    r["deposit_lost"] += o["deposit_lost"] or 0
    r["gross"] += o["gross"] or 0
    r["unresolved"] += 1 if o["unresolved_qty"] else 0
relist = [v for v in by_item.values() if v["posts"] >= 2]
out["gear_relisting"] = {
    "items": len(by_item), "items_posted_twice_or_more": len(relist),
    "sold_eventually": sum(1 for v in relist if v["sold"]),
    "never_sold": sum(1 for v in relist if not v["sold"]),
    "deposit_lost_relisted": sum(v["deposit_lost"] for v in relist),
    "gross_relisted": sum(v["gross"] for v in relist),
    "by_attempts": {n: {"items": sum(1 for v in relist if v["posts"] == n),
                        "sold": sum(1 for v in relist if v["posts"] == n and v["sold"])}
                    for n in sorted({v["posts"] for v in relist})}}


def clean(x):
    if isinstance(x, dict):
        return {str(k): clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [clean(v) for v in x]
    return x


out = clean(out)
out["results_hash"] = hashlib.sha256(json.dumps(
    {k: out[k] for k in ("summary", "legacy", "accounting", "reconcile_hash")},
    sort_keys=True, default=str).encode()).hexdigest()[:16]
db.close()
Path(out_path).write_text(json.dumps(out, indent=1, sort_keys=True, default=str))
print(json.dumps({k: out[k] for k in ("version_after", "tables_changed", "tables_new",
                                      "summary", "results_hash", "shuffled_orders_identical",
                                      "update_second", "prior_versions_preserved",
                                      "timing_first", "accounting_deterministic")},
                 indent=1, default=str))
