"""10G.2-B: the test catalog and the app side of the guided Test Center
(testcatalog.py, testcenter.py; docs/audit/30)."""

import json
import sys
from pathlib import Path

import pytest

from auction_forever import broker_export, migrations, ownresults, testcatalog, testcenter
from auction_forever import validationcenter
from auction_forever.history import HistoryDB

ROOT = Path(__file__).resolve().parents[2]
PATH = Path("C:/WoW/_forever_/WTF/Account/ACC1/SavedVariables/PriceBrokerForever.lua")
NOW = 1_797_000_000


def _db(tmp_path):
    return HistoryDB(tmp_path / "history.db")


def rec(seq, kind="ev", run="i1:s1:r1", payload="X,1", install="i1", session="s1", at=NOW):
    return f"{install}|{session}|{seq}|{run}|{kind}|{at}|12.500|{payload}"


def run_text(rev=1, state="running", step=1, rid="i1:s1:r1", test="TC-02"):
    fields = [rid, test, "1", "sha", state, str(step), str(rev), str(NOW), str(NOW), "Jhul-",
              "pve_horde", str(NOW - 60), "", "0", "0", "0", str(NOW + 86400), "0", "0", "",
              "", f"1:{NOW}:s1:5:step"]
    return "|".join(fields)


# ---- catalog ----------------------------------------------------------------------------

def test_embedded_catalog_is_the_repository_file():
    assert testcatalog.text() == testcatalog.SOURCE.read_text(encoding="utf-8")
    c = testcatalog.load()
    assert c["sha256"] == testcatalog.sha256(testcatalog.SOURCE.read_text(encoding="utf-8"))
    assert len({t["id"] for t in c["tests"]}) == len(c["tests"])


def test_catalog_validation_is_strict():
    good = json.loads(testcatalog.text())
    assert testcatalog.validate(good) == []

    def broken(change):
        d = json.loads(testcatalog.text())
        change(d["tests"][0])
        return testcatalog.validate(d)

    assert any("unknown type" in p for p in broken(lambda t: t.update(type="quick")))
    assert any("no tab" in p for p in broken(lambda t: t.update(title="a|b")))
    assert any("reload must be" in p for p in broken(lambda t: t["steps"][0].update(reload="x")))
    assert any("families" in p for p in broken(lambda t: t["steps"][0].update(capture=["x"])))
    assert any("unknown game check" in p for p in broken(
        lambda t: t["prereqs"][0].update(check="levitate")))
    assert any("conflict with unknown test" in p for p in broken(
        lambda t: t.update(conflicts=["NOPE"])))
    assert any("waiting step captures nothing" in p for p in broken(
        lambda t: t["steps"][0].update(wait="event", capture=["ah"])))
    assert any("fields differ" in p for p in broken(lambda t: t.update(extra=1)))


def test_pack_is_one_string_per_test():
    c = testcatalog.load()
    t = next(x for x in c["tests"] if x["id"] == "S-16")
    text = testcatalog.pack(t, {"planned": "ok"}, NOW)
    lines = text.split("\n")
    assert lines[0].split("\t")[:4] == ["T", "S-16", "2", "multi_step"]
    planned = next(line for line in lines if line.startswith("P\tplanned"))
    assert planned.split("\t")[6:8] == ["ok", str(NOW)]
    assert sum(1 for line in lines if line.startswith("S\t")) == len(t["steps"])


def test_conflicts_are_symmetric():
    c = testcatalog.load()
    assert testcatalog.conflicts_between(c, ["J-20", "J-14"]) == [("J-20", "J-14")]
    assert testcatalog.conflicts_between(c, ["TC-01", "TC-02"]) == []


# ---- session preparation ----------------------------------------------------------------

def test_prepare_refuses_conflicts_and_desktop_tests(tmp_path):
    db = _db(tmp_path)
    row, problems = testcenter.prepare(db.conn, "eu", ["J-14", "J-20", "RESTORE", "NOPE"], NOW)
    assert "J-14 and J-20 must not run in the same session" in problems
    assert any(p.startswith("RESTORE: nothing to do in the game") for p in problems)
    assert any(p.startswith("NOPE: not in the catalog") for p in problems)
    assert json.loads(row[3]) == ["J-14", "J-20"]


def test_prepared_plan_goes_to_data_lua_with_planning_checks(tmp_path):
    db = _db(tmp_path)
    db.conn.execute("INSERT INTO my_inventory (region, character, item_id, location, count,"
                    " updated_at) VALUES ('eu', 'Jhul', 2589, 'bags', 25, 1)")
    row, problems = testcenter.prepare(db.conn, "eu", ["S-16", "TC-02"], NOW)
    assert problems == []
    db.conn.execute(testcenter.PLAN_SQL, row)
    t = testcenter.plan_for_game(db.conn)
    assert t["preparedAt"] == NOW and len(t["plan"]) == 2
    assert "P\tplanned\tapp\titem_in_last_import\t2589,20\t0\tok\t" in t["plan"][0]
    lua = "\n".join(testcenter.plan_lua(t))
    assert lua.startswith("  tests = {") and "catalogSha" in lua


def test_plan_of_another_catalog_is_not_sent(tmp_path):
    db = _db(tmp_path)
    db.conn.execute(testcenter.PLAN_SQL, (NOW, "old", "0" * 64, '["TC-01"]', "{}"))
    assert testcenter.plan_for_game(db.conn) == {}


# ---- import --------------------------------------------------------------------------------

def _raw(tev, runs=()):
    return {"tc": {"v": 1, "tev": list(tev), "runs": list(runs)}}


def _import(db, raw, data=b"one", mtime="1", now=NOW):
    r = testcenter.import_saved_file(db.conn, PATH, mtime, data, raw, now=now)
    db.conn.commit()
    return r


def test_records_keep_their_exact_identity_and_are_idempotent(tmp_path):
    db = _db(tmp_path)
    raw = _raw([rec(1, "run_start", payload="TC-02,1,sha"), rec(2), rec(3)], [run_text()])
    r = _import(db, raw)
    assert (r["status"], r["new"], r["duplicates"], r["runs"]) == ("ok", 3, 0, 1)
    again = _import(db, raw, data=b"two", mtime="2")
    assert (again["new"], again["duplicates"], again["conflicts"]) == (0, 3, 0)
    vals = db.conn.execute("SELECT values_json FROM tc_event WHERE seq=1").fetchone()[0]
    assert json.loads(vals) == ["TC-02", "1", "sha"]


def test_same_identity_other_content_is_a_conflict_never_replaced(tmp_path):
    db = _db(tmp_path)
    _import(db, _raw([rec(1), rec(2)]))
    r = _import(db, _raw([rec(1), rec(2, payload="OTHER")]), data=b"two", mtime="2")
    assert r["conflicts"] == 1
    assert db.conn.execute("SELECT payload FROM tc_event WHERE seq=2").fetchone()[0] == "X,1"
    rc = testcenter.receipt(db.conn, NOW)
    assert rc["tev"] == {"s1": "1"}           # the conflicting record is not acknowledged


def test_malformed_and_unknown_kinds_are_rejected(tmp_path):
    db = _db(tmp_path)
    r = _import(db, _raw([rec(1), "garbage", rec(2, kind="teleport")], ["a|b"]))
    assert (r["new"], r["rejected"]) == (1, 3)
    reasons = [x for (x,) in db.conn.execute("SELECT reason FROM tc_rejected ORDER BY position")]
    assert any("unknown kind" in x for x in reasons)


def test_runs_keep_the_latest_revision_and_every_revision(tmp_path):
    db = _db(tmp_path)
    _import(db, _raw([], [run_text(rev=1)]))
    _import(db, _raw([], [run_text(rev=3, state="done", step=4)]), data=b"b", mtime="2")
    _import(db, _raw([], [run_text(rev=2, state="paused")]), data=b"c", mtime="3")
    assert db.conn.execute("SELECT state, rev FROM tc_run").fetchone() == ("done", 3)
    assert db.conn.execute("SELECT COUNT(*) FROM tc_run_rev").fetchone()[0] == 3
    r = _import(db, _raw([], [run_text(rev=3, state="abandoned")]), data=b"d", mtime="4")
    assert r["run_conflicts"] == 1
    assert testcenter.receipt(db.conn, NOW).get("runs", {}) == {}   # a conflicted run: no ack


def test_gaps_are_reported(tmp_path):
    db = _db(tmp_path)
    _import(db, _raw([rec(1), rec(2), rec(5)]))
    (g,) = testcenter.gaps(db.conn)
    assert (g["first"], g["last"], g["stored"], g["missing"]) == (1, 5, 3, 2)


def test_failure_is_recorded_and_retried(tmp_path):
    db = _db(tmp_path)
    r = testcenter.import_saved_file(db.conn, PATH, "1", b"x", None, "bad file", now=NOW)
    db.conn.commit()
    assert r["status"] == "error"
    assert testcenter.due(db.conn, str(PATH), "1")
    assert db.conn.execute("SELECT COUNT(*) FROM tc_event").fetchone()[0] == 0


def test_receipt_is_for_one_install_with_exact_ranges(tmp_path):
    db = _db(tmp_path)
    _import(db, _raw([rec(1), rec(2), rec(4), rec(1, session="s2")], [run_text(rev=2)]))
    rc = testcenter.receipt(db.conn, NOW)
    assert rc["install"] == "i1" and rc["savedSha"] == testcenter.hashlib.sha256(b"one").hexdigest()
    assert rc["tev"] == {"s1": "1-2,4", "s2": "1"}
    assert rc["runs"] == {"i1:s1:r1": 2}
    text = "\n".join(testcenter.receipt_lua(rc))
    assert '["s1"] = "1-2,4"' in text and '["i1:s1:r1"] = 2' in text


def test_no_receipt_when_a_file_mixes_installs(tmp_path):
    db = _db(tmp_path)
    _import(db, _raw([rec(1), rec(1, install="i2")]))
    assert testcenter.receipt(db.conn, NOW) == {}


def test_data_lua_carries_tests_and_receipt_and_still_parses(tmp_path):
    db = _db(tmp_path)
    row, _ = testcenter.prepare(db.conn, "eu", ["TC-01"], NOW)
    db.conn.execute(testcenter.PLAN_SQL, row)
    _import(db, _raw([rec(1), rec(2)]))
    data = broker_export.collect(db.conn, "eu", now=NOW)
    assert data["tests"]["plan"] and data["receipt"]["tev"] == {"s1": "1-2"}
    text = broker_export.to_lua(data)
    from auction_forever import luacheck
    assert luacheck.check(text).ok
    assert "receipt = { install = \"i1\"" in text


def test_migration_28_is_additive(tmp_path):
    db = _db(tmp_path)
    assert migrations.latest() >= 28
    for t in ("tc_event", "tc_run", "tc_run_rev", "tc_conflict", "tc_rejected", "tc_file_state",
              "tc_plan"):
        assert db.conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] == 0


def test_validation_center_shows_runs_apart_from_verdicts(tmp_path):
    db = _db(tmp_path)
    _import(db, _raw([rec(1, "run_start")], [run_text(rev=1, state="interrupted")]))
    s = testcenter.summary(db.conn)
    assert s["available"] and s["runs"][0]["state"] == "interrupted"
    assert "not finished" in s["runs"][0]["evidence_problems"]
    assert "never passes a test" in s["note"]
    html = validationcenter.render_html(validationcenter.summary(db.conn, "eu", ""))
    assert "Guided Test Center" in html and "interrupted" in html


# ---- end to end with the real addon code (lupa) ---------------------------------------

def test_end_to_end_capture_import_receipt_and_removal(tmp_path):
    pytest.importorskip("lupa")
    sys.path.insert(0, str(ROOT / "addon" / "tests"))
    import test_test_center as addon_tests
    case = addon_tests.TestCenterCase("setUp")
    case.plan = ("TC-02",)
    case.setUp()
    case.open_ah()
    run = case.start("TC-02")
    case.lua.execute('Mock.FireEvent("COMMODITY_SEARCH_RESULTS_UPDATED", 2589)')
    case.tc.StepDone(run)
    case.tc.SaveEvidence()
    saved = "PriceBrokerForeverDB = " + addon_tests.serialize(case.lua)(
        case.lua.globals().PriceBrokerForeverDB) + "\n"
    data = saved.encode("latin-1")
    raw, _gold = ownresults.read_broker_file(data)
    db = _db(tmp_path)
    r = testcenter.import_saved_file(db.conn, PATH, "1", data, raw, now=NOW)
    db.conn.commit()
    n = len(case.records())
    assert (r["status"], r["new"], r["rejected"], r["runs"]) == ("ok", n, 0, 1)
    assert testcenter.gaps(db.conn) == []
    rc = testcenter.receipt(db.conn, NOW)
    lua = "AF_R = {\n" + "\n".join(testcenter.receipt_lua(rc)) + "\n}\n"
    case.reload(lua + "PriceBrokerForever_AppData.receipt = AF_R.receipt")
    left = case.records()
    assert all(x["session"] == case.tc.session for x in left)   # every saved record was acked
    assert case.tc.receivedTotal == n
    assert case.tc.Run(run.id).step == 3                          # expected reload: next step
    case.no_game_action()
