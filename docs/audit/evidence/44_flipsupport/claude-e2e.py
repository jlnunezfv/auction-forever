"""End-to-end check of the normal path with the PR's code, read-only on the
real databases: statistics computed aside (sandbox, as statsjob.py does) for a
few items, then the Price Broker Data.lua written from them (broker_export.collect
+ write) into a scratch folder, and its automatic buy list read back.

usage: claude-e2e.py <code dir> <data dir> <work dir> <out dir> item,item,... [off]
With "off" the recent-support check is turned off (flip_support False on top of the
run's settings): the "before" run of report 44 §7 (e2e-before.json).
The real databases are attached with immutable=1 (never written; WAL not read).
Nothing is published: the sandbox's tables are read in place."""
import json, sys, time, re
from pathlib import Path
code, data, work, out = (Path(a) for a in sys.argv[1:5])
items = {int(x) for x in sys.argv[5].split(",")}
CHECK_OFF = len(sys.argv) > 6 and sys.argv[6] == "off"
sys.path.insert(0, str(code))
from auction_forever import dbfiles, sandbox, kpis, analysis, broker_export, flipsupport, tuning


def ro_uri(path, mode=""):
    text = "file:" + __import__("urllib.parse").parse.quote(Path(path).resolve().as_posix(),
                                                         safe="/:")
    return text + ("?immutable=1" if mode == "ro" else "")


dbfiles.uri = sandbox.uri = ro_uri
_remove = sandbox._remove


def keep_if_locked(p):   # the scratch folder does not allow deleting: leave the file
    try:
        _remove(p)
    except PermissionError:
        pass


sandbox._remove = keep_if_locked
orig = analysis.market_v2


def mv2(conn, region, scope, houses, market, house_k, faction_k, *a, **kw):
    for k in [k for k in house_k if k[0] not in items]:
        house_k.pop(k)
    market.items = {k: v for k, v in market.items.items() if k[0] in items}
    return orig(conn, region, scope, houses, market, house_k, faction_k, *a, **kw)


analysis.market_v2 = mv2
t0 = time.time()
with sandbox.open_sandbox(data / "history.db", work) as box:
    # the settings of the app's latest statistics run (kpi_snapshot_runs), as it computes;
    # the new flip_support settings are not among them: their defaults apply
    srow = box.execute("SELECT run_id, settings, app_version FROM kpi_snapshot_runs"
                       " ORDER BY started_at DESC LIMIT 1").fetchone()
    tuning.apply({**tuning.defaults(), **{k: v for k, v in json.loads(srow[1]).items()
                                          if k in tuning.defaults()},
                  **({"flip_support": False} if CHECK_OFF else {})})
    # In the app, opening the database (history.HistoryDB) adds the new item_kpis columns
    # before the statistics run; the real files are read-only here, so the shadow copy gets
    # them the same way (kpis.V2_TYPES).
    have = {r[1] for r in box.execute("PRAGMA main.table_info(item_kpis)")}
    for col, typ in kpis.V2_TYPES.items():
        if col not in have:
            box.execute(f"ALTER TABLE main.item_kpis ADD COLUMN {col} {typ}")
    rows = kpis.compute_kpis(box, "eu", prepare=False, cache_dir=work.parent / "hc")
    t1 = time.time()
    flips = [dict(zip(("item", "flip_ok", "units", "max_buy", "resell", "support", "at", "sold",
                       "median", "why"), r)) for r in box.execute(
        "SELECT item_id, flip_ok, flip_units, flip_max_buy, flip_resell, flip_support,"
        " flip_support_units, flip_recent_units, flip_recent_median, flip_why FROM item_kpis"
        " WHERE region='eu' AND scope='pve_horde' AND item_id IN (%s)" % ",".join(
            map(str, sorted(items))))]
    shop = [r for r in broker_export.shopping(box, "eu") if r.get("source") == "flip"]
    d = broker_export.collect(box, "eu")
    out.mkdir(parents=True, exist_ok=True)
    broker_export.write(out, d)
lua = (out / "Data.lua").read_text(encoding="utf-8")
seg = lua[lua.find("shopping"):]
in_lua = sorted({int(m) for m in re.findall(r'itemID = (\d+),[^{}]*source = "flip"', seg)})
res = {"settings_from": srow[0], "app_version_of_that_run": srow[2], "rows": rows, "compute_s": round(t1 - t0, 1), "flipsupport_enabled": flipsupport.ENABLED,
       "flips": flips, "buy_list_flip_items": [r["itemID"] for r in shop],
       "data_lua_flip_items": in_lua,
       "data_lua_generatedAt": re.search(r"generatedAt = (\d+)", lua).group(1)}
(out / "e2e.json").write_text(json.dumps(res, indent=1))
print(json.dumps(res, indent=1)[:4000])
