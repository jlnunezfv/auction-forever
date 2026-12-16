"""10G.2-B: worst-case size and Lua constants of the Test Center's saved data
(docs/audit/27 §17.2 asked to measure, not estimate; report docs/audit/30 §6).

Runs the real addon code (lupa, addon/tests mocks): 59 short runs are made,
then one run captures events until the evidence buffer is full (2,000
records, the cap), every run is given the maximum of 8 checkpoints with
complete structural fields (review P0-96: nothing cut), a title at its
limit, answers and coverage notes, and every run its own kept test
definition (the longest of the catalog). With --max-values each captured
event carries 8 values at the 120-byte limit (the byte worst case). The saved data
is serialized as the game does and counted with the app's own luacheck. When
a copy of a real PriceBrokerForever.lua is given, the real file plus the
filled Test Center part is counted as one file.

    python docs/audit/evidence/10g2b_budget.py [real PriceBrokerForever.lua]
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "addon" / "tests"))
sys.path.insert(0, str(ROOT / "downloader"))

import test_test_center as t  # noqa: E402
from auction_forever import luacheck  # noqa: E402


def wow_serialize(lua):
    """As the game writes SavedVariables: array parts as values with a
    "-- [n]" comment (no index constants), other keys as ["key"] = value."""
    return lua.eval(r"""function(v)
        local function ser(x, depth)
            if type(x) == "table" then
                local out, n = {}, #x
                for i = 1, n do
                    out[#out + 1] = ser(x[i], depth + 1) .. ", -- [" .. i .. "]"
                end
                for k, w in pairs(x) do
                    if not (type(k) == "number" and k >= 1 and k <= n and k % 1 == 0) then
                        local key = type(k) == "number" and ("[" .. k .. "]") or ("[" .. string.format("%q", k) .. "]")
                        out[#out + 1] = key .. " = " .. ser(w, depth + 1) .. ","
                    end
                end
                return "{\n" .. table.concat(out, "\n") .. "\n}"
            elseif type(x) == "string" then
                return string.format("%q", x)
            end
            return tostring(x)
        end
        return ser(v, 0)
    end""")


def filled_tc(max_values=False):
    case = t.TestCenterCase("setUp")
    case.plan = ("TC-02",)
    case.setUp()
    case.open_ah()
    tc = case.tc
    while len(tc.runs) < tc.MAX_RUNS - 1:     # the run ring at its cap
        r = case.two(tc.Start(tc.AdhocTest(f"ad-hoc run {len(tc.runs)}")))[0]
        tc.Abandon(r)
    run = case.start("TC-02")
    i = 0
    while not tc.full:
        i += 1
        if max_values:
            case.lua.execute('Mock.now = Mock.now + 1; Mock.FireEvent("COMMODITY_SEARCH_RESULTS_UPDATED",'
                             + ", ".join([f'"{"é" * 70}{i}"'] * 8) + ")")
        else:
            case.lua.execute(f'Mock.now = Mock.now + 1; Mock.FireEvent("COMMODITY_SEARCH_RESULTS_UPDATED",'
                             f' {2000 + i}, "Some Item Name {i}", {i * 7})')
    tc.StepDone(run)
    tc.Abandon(run)
    longest = max((t.testcatalog.pack(x, {}, 1767225600) for x in t.CATALOG["tests"]), key=len)
    defs = case.lua.globals().PriceBrokerForeverDB.tc.defs
    for n, run in enumerate([tc.runs[k] for k in range(1, len(tc.runs) + 1)]):
        run.cps = case.lua.table_from([f"{k}:{1767225600 + k}:{tc.session}:{100000 + k}:expected_reload"
                                       for k in range(1, tc.MAX_CHECKPOINTS + 1)])
        run.title = "é" * 30
        run.ans = "1=a,2=n,3=u"
        run.cov = "ah:partial calls:partial merchant:none bags:none mail:none spell:none money:none"
        text = longest + f" {n}"
        run.tsha = tc.Hash(text)
        defs[run.tsha] = text
        tc.SaveRun(run)
    # rewrite the saved run strings
    db = case.lua.globals().PriceBrokerForeverDB
    db.tc.runs = case.lua.table_from([tc.RunText(tc.runs[k]) for k in range(1, len(tc.runs) + 1)])
    for k in range(1, len(tc.runs) + 1):
        assert tc.ParseRun(db.tc.runs[k]) is not None
    part = "PriceBrokerForeverDB = { tc = " + wow_serialize(case.lua)(db.tc) + " }\n"
    return part, len(db.tc.tev), len(db.tc.runs)


def main():
    max_values = "--max-values" in sys.argv
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    part, n_tev, n_runs = filled_tc(max_values)
    only = luacheck.check(part)
    out = {"tev_records": n_tev, "runs": n_runs, "checkpoints_per_run": 8, "defs": n_runs,
           "max_values": max_values,
           "tc_part_bytes": len(part.encode("utf-8")), "tc_part_constants": only.constants}
    if args:
        real = Path(args[0]).read_text(encoding="latin-1")
        r = luacheck.check(real)
        both = luacheck.check(real + "\nPriceBrokerForeverTC = " + part.split("=", 1)[1])
        out.update({"real_file_bytes": len(real.encode("latin-1")), "real_file_constants": r.constants,
                    "real_plus_tc_constants": both.constants,
                    "real_plus_tc_bytes": len(real.encode("latin-1")) + len(part.encode("utf-8")),
                    "project_limit": 150000, "lua_limit": 262143})
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
