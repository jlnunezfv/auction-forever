"""Run flipsupport.check (the PR's code, copied as claude-flipsupport-mod.py)
read-only on a history database for given flips at a cut time.
usage: claude-fs-check.py <history.db> <cut t_end> <now> item:units:resell ...
Only auctions that ended at or before the cut are read (the window ends there)."""
import importlib.util, json, sqlite3, sys, pathlib
here = pathlib.Path(__file__).parent
spec = importlib.util.spec_from_file_location("fsmod", here / "claude-flipsupport-mod.py")
fs = importlib.util.module_from_spec(spec); sys.modules["fsmod"] = fs; spec.loader.exec_module(fs)
fs.HOURS = 24; fs.window_hours = lambda: 24   # = flipping.HORIZON (no package import)
db, cut, now = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
conn = sqlite3.connect(f"file:{db}?immutable=1", uri=True)
scans = fs.scan_times(conn, "eu", (114,), cut)
out = []
for arg in sys.argv[4:]:
    item, units, resell = (int(v) for v in arg.split(":"))
    s = fs.check(conn, "eu", (114,), (item, ""), cut, now, units, resell, scans)
    out.append({"item": item, "units": units, "resell": resell, "state": s.state,
                "why": s.why(units, resell), **s.fields(), "sales": s.sales,
                "coverage": round(s.coverage, 3), "age_h": s.age_h})
print(json.dumps({"cut": cut, "now": now, "db": db, "scans": len(scans), "flips": out}, indent=1))
