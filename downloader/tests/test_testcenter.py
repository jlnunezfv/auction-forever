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


def run_text(rev=1, state="running", step=1, rid="i1:s1:r1", test="TC-02", **over):
    f = {"v": "2", "id": rid, "test": test, "tver": "1", "tsha": "0123abcd", "csha": "",
         "state": state, "step": str(step), "rev": str(rev), "started": str(NOW),
         "updated": str(NOW), "char": "Jhul-", "market": "pve_horde", "dataAt": str(NOW - 60),
         "trace": "", "reloads": "0", "overflow": "0", "lost": "0", "cerr": "0",
         "deadline": str(NOW + 86400), "pending": "0", "adhoc": "0", "why": "", "title": "",
         "cps": f"1:{NOW}:s1:5:step", "cpdrop": "0", "ans": "", "dev": "0",
         "stepAt": str(NOW), "cov": ""}
    f.update({k: str(v) for k, v in over.items()})
    return "|".join(f[k] for k in testcenter.RUN_FIELDS)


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
    assert planned.split("\t")[6:9] == ["ok", str(NOW), "-"]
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

def _raw(tev, runs=(), defs=None):
    return {"tc": {"v": 2, "tev": list(tev), "runs": list(runs), "defs": defs or {}}}


def _import(db, raw, data=b"one", mtime="1", now=NOW):
    r = testcenter.import_saved_file(db.conn, PATH, mtime, data, raw, now=now)
    db.conn.commit()
    return r


def test_records_keep_their_exact_identity_and_are_idempotent(tmp_path):
    db = _db(tmp_path)
    raw = _raw([rec(1, "run_start", payload="TC-02,1,0123abcd"), rec(2), rec(3)], [run_text()])
    r = _import(db, raw)
    assert (r["status"], r["new"], r["duplicates"], r["runs"]) == ("ok", 3, 0, 1)
    again = _import(db, raw, data=b"two", mtime="2")
    assert (again["new"], again["duplicates"], again["conflicts"]) == (0, 3, 0)
    vals = db.conn.execute("SELECT values_json FROM tc_event WHERE seq=1").fetchone()[0]
    assert json.loads(vals) == ["TC-02", "1", "0123abcd"]


def test_same_identity_other_content_is_a_conflict_never_replaced(tmp_path):
    db = _db(tmp_path)
    _import(db, _raw([rec(1), rec(2)]))
    r = _import(db, _raw([rec(1), rec(2, payload="OTHER")]), data=b"two", mtime="2")
    assert r["conflicts"] == 1
    assert db.conn.execute("SELECT payload FROM tc_event WHERE seq=2").fetchone()[0] == "X,1"
    rc = testcenter.receipt(db.conn, NOW)
    tev = rc["installs"]["i1"]["tev"]
    assert tev == {"s1": f"1-1:{testcenter.content_hash(rec(1))}"}   # not the conflicting one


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
    assert testcenter.receipt(db.conn, NOW) == {}    # a conflicted run: no ack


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


def test_receipt_lists_identity_and_content_per_install(tmp_path):
    db = _db(tmp_path)
    recs = [rec(1), rec(2), rec(4), rec(1, session="s2")]
    _import(db, _raw(recs, [run_text(rev=2)]))
    rc = testcenter.receipt(db.conn, NOW)
    e = rc["installs"]["i1"]
    assert rc["v"] == 2 and e["fileSha"] == testcenter.hashlib.sha256(b"one").hexdigest()
    h = [testcenter.content_hash(r) for r in recs]
    assert e["tev"] == {"s1": f"1-2:{h[0]}{h[1]};4-4:{h[2]}", "s2": f"1-1:{h[3]}"}
    assert e["runs"] == {"i1:s1:r1": f"2:{testcenter.content_hash(run_text(rev=2))}"}
    text = "\n".join(testcenter.receipt_lua(rc))
    assert '["s1"] = "1-2:' in text and '["i1:s1:r1"] = "2:' in text


def test_receipt_per_install_is_not_starved_by_a_newer_file(tmp_path):
    db = _db(tmp_path)
    other = Path(str(PATH).replace("ACC1", "ACC2"))
    _import(db, _raw([rec(1)]))
    testcenter.import_saved_file(db.conn, other, "1", b"two", {"tc": None}, now=NOW + 10)
    testcenter.import_saved_file(db.conn, other, "2", b"three",
                                 _raw([rec(1, install="i2", run="", kind="receipt")]),
                                 now=NOW + 20)
    db.conn.commit()
    rc = testcenter.receipt(db.conn, NOW + 30)
    assert set(rc["installs"]) == {"i1", "i2"}


def test_receipt_has_no_time_window(tmp_path):
    db = _db(tmp_path)
    _import(db, _raw([rec(1)]), now=NOW - 90 * 86400)
    assert testcenter.receipt(db.conn, NOW)["installs"]["i1"]["tev"]


def test_receipt_never_acknowledges_what_the_app_lost(tmp_path):
    # a restored (older) app database: the file holds records the app does
    # not have any more; they are not acknowledged until stored again
    db = _db(tmp_path)
    _import(db, _raw([rec(1), rec(2)]))
    db.conn.execute("DELETE FROM tc_event WHERE seq=2")
    db.conn.commit()
    tev = testcenter.receipt(db.conn, NOW)["installs"]["i1"]["tev"]
    assert tev == {"s1": f"1-1:{testcenter.content_hash(rec(1))}"}


def test_mixed_installs_are_acknowledged_each_on_their_own(tmp_path):
    db = _db(tmp_path)
    _import(db, _raw([rec(1), rec(1, install="i2", run="")]))
    assert set(testcenter.receipt(db.conn, NOW)["installs"]) == {"i1", "i2"}


def test_data_lua_carries_tests_and_receipt_and_still_parses(tmp_path):
    db = _db(tmp_path)
    row, _ = testcenter.prepare(db.conn, "eu", ["TC-01"], NOW)
    db.conn.execute(testcenter.PLAN_SQL, row)
    _import(db, _raw([rec(1), rec(2)]))
    data = broker_export.collect(db.conn, "eu", now=NOW)
    assert data["tests"]["plan"] and data["receipt"]["installs"]["i1"]["tev"]["s1"].startswith("1-2:")
    text = broker_export.to_lua(data)
    from auction_forever import luacheck
    assert luacheck.check(text).ok
    assert "receipt = { v = 2, installs = {" in text


def test_migration_28_is_additive(tmp_path):
    db = _db(tmp_path)
    assert migrations.latest() >= 28
    for t in ("tc_event", "tc_run", "tc_run_rev", "tc_def", "tc_conflict", "tc_rejected",
              "tc_file_state", "tc_plan"):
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


# ---- review of PR 126 (P0-96 .. P1-101) ------------------------------------------------

def test_strict_record_contract():
    good = rec(1)
    assert testcenter.parse_record(good)[0]
    bad = {
        "nan seq": good.replace("|1|", "|nan|", 1),
        "seq 0": rec(0),
        "float at": good.replace(f"|{NOW}|", f"|{NOW}.5|"),
        "inf time": good.replace("|12.500|", "|inf|"),
        "bad install": rec(1, install="i 1", run=""),
        "run of other install": rec(1, run="i9:s1:r1"),
        "raw separator": rec(1, payload="a;b"),
        "bad escape": rec(1, payload="%zz"),
        "bad marker": rec(1, payload="%Q"),
    }
    for name, text in bad.items():
        assert testcenter.parse_record(text)[0] is None, name


def test_value_markers_are_decoded():
    values, flags = testcenter.decode_values("%Z,%Utable,ab%2C%C3%A9%T,%M3")
    assert values == [None, None, "ab,é"]
    assert flags == {"truncated": [2], "unsupported": {"1": "table"}, "dropped": 3}


def test_strict_run_contract():
    assert testcenter.parse_run(run_text())[0]
    for name, over in {"float": {"rev": "1.5"}, "nan": {"step": "nan"}, "inf": {"deadline": "inf"},
                       "state": {"state": "passed"}, "layout": {"v": "1"},
                       "checkpoint": {"cps": "1:x:s1:5:step"}, "answers": {"ans": "1=y"},
                       "no def hash": {"tsha": ""}, "adhoc 2": {"adhoc": "2"},
                       "bad id": {"id": "i1-s1-r1"}}.items():
        assert testcenter.parse_run(run_text(**over))[0] is None, name
    assert testcenter.parse_run(run_text(adhoc=1, tsha=""))[0]


def test_absent_and_malformed_sections_are_told_apart(tmp_path):
    db = _db(tmp_path)
    r = _import(db, {"other": 1})
    assert r["section"] == "absent"
    r = _import(db, {"tc": {"tev": "nope", "runs": []}}, data=b"2", mtime="2")
    assert (r["section"], r["rejected"]) == ("malformed", 1)
    row = db.conn.execute("SELECT path, part, position FROM tc_rejected").fetchone()
    assert row == (str(PATH), "tc", 0)
    assert db.conn.execute("SELECT section FROM tc_file_state").fetchone()[0] == "malformed"


def test_malformed_records_keep_their_position_and_file(tmp_path):
    db = _db(tmp_path)
    _import(db, _raw([rec(1), "garbage", rec(3)]))
    assert db.conn.execute("SELECT path, part, position FROM tc_rejected").fetchall() == [
        (str(PATH), "tev", 2)]


def test_definitions_are_stored_by_content_hash(tmp_path):
    db = _db(tmp_path)
    c = testcatalog.load()
    text = testcatalog.pack(next(t for t in c["tests"] if t["id"] == "TC-01"), {}, NOW)
    h = testcenter.content_hash(text)
    r = _import(db, _raw([], [run_text(tsha=h, test="TC-01")], {h: text, "0badbeef": text}))
    assert (r["defs"], r["rejected"]) == (1, 1)
    assert db.conn.execute("SELECT test_id, test_version FROM tc_def").fetchone() == ("TC-01", 1)


def test_contradictory_run_metadata_is_a_conflict(tmp_path):
    db = _db(tmp_path)
    _import(db, _raw([], [run_text(rev=1)]))
    r = _import(db, _raw([], [run_text(rev=2, char="Gorlan-")]), data=b"2", mtime="2")
    assert r["meta_conflicts"] == 1
    assert db.conn.execute("SELECT rev, character FROM tc_run").fetchone() == (1, "Jhul-")
    assert db.conn.execute("SELECT part, run_id FROM tc_conflict").fetchone() == (
        "run_meta", "i1:s1:r1")
    assert testcenter.receipt(db.conn, NOW) == {"v": 2, "installs": {"i1": {
        "fileSha": testcenter.hashlib.sha256(b"2").hexdigest(), "importedAt": NOW,
        "tev": {}, "runs": {}}}} or testcenter.receipt(db.conn, NOW) == {}


def test_run_evidence_names_every_known_gap(tmp_path):
    db = _db(tmp_path)
    tev = [rec(1, "run_start"), rec(2), rec(4), rec(5, "stop"), rec(6),
           rec(7, "capture_error", payload="event%20X,boom")]
    _import(db, _raw(tev, [run_text(rev=3, state="done", step=2, overflow=2, cerr=1,
                                    cov="calls:partial")]))
    _import(db, _raw([rec(6, payload="OTHER")]), data=b"2", mtime="2")
    ev = testcenter.run_evidence(db.conn, "i1:s1:r1")
    text = "; ".join(ev["problems"])
    for part in ("2 detail record(s) not captured", "1 capture callback error(s)",
                 "the game could not capture: calls:partial",
                 "1 record(s) missing inside this run's records",
                 "1 conflicting tev record(s)", "2 record(s) after the run ended",
                 "the definition the run started with is not stored"):
        assert part in text, part
    assert ev["no_capture_problem_detected"] is False
    assert ev["assertion_coverage"] == "not_evaluated"
    assert "coverage_established" not in ev


def _tc02():
    c = testcatalog.load()
    text = testcatalog.pack(next(t for t in c["tests"] if t["id"] == "TC-02"), {}, NOW)
    return text, testcenter.content_hash(text)


def _full_tc02_records(window_step1=True, step_done2=True):
    recs = [rec(1, "run_start"), rec(2, "step", payload="1,browse,not_allowed,running,0")]
    if window_step1:
        recs.append(rec(3, "capture_on", payload="1,ah%20calls,"))
    recs += [rec(4), rec(5, "step_done", payload="1,browse,player_done,30"),
             rec(6, "step", payload="2,save,expected,running,0")]
    if step_done2:
        recs.append(rec(7, "step_done", payload="2,save,reload_observed,10"))
    recs += [rec(8, "step", payload="3,after,allowed,running,0"),
             rec(9, "capture_on", payload="3,ah,"),
             rec(10, "step_done", payload="3,after,player_done,5"), rec(11, "stop")]
    # renumber so a missing record leaves no seq gap
    return [r.replace(f"|{r.split('|')[2]}|", f"|{i}|", 1) for i, r in enumerate(recs, 1)]


def test_clean_run_is_only_no_problem_detected(tmp_path):
    # review P0-100b: a finished run without detected problems is still not
    # evidence coverage; assertion coverage is not evaluated in 10G.2-B
    db = _db(tmp_path)
    text, h = _tc02()
    _import(db, _raw(_full_tc02_records(),
                     [run_text(rev=3, state="done", step=4, tsha=h, ans="1=a")], {h: text}))
    ev = testcenter.run_evidence(db.conn, "i1:s1:r1")
    assert ev["problems"] == [], ev["problems"]
    assert ev["no_capture_problem_detected"] is True
    assert ev["assertion_coverage"] == "not_evaluated"
    assert "delivery C" in ev["assertion_coverage_note"]
    assert "not coverage" in ev["note"] and "not sufficient" in ev["note"]
    assert ev["answers_missing"] == 0
    run = testcenter.runs(db.conn)[0]
    assert run["assertion_coverage"] == "not_evaluated" and "coverage_established" not in run


def test_finished_run_with_too_few_records_is_not_clean(tmp_path):
    # the old indicator ("no problem and finished") accepted this run
    db = _db(tmp_path)
    text, h = _tc02()
    _import(db, _raw([rec(1, "run_start"), rec(2), rec(3, "stop")],
                     [run_text(rev=3, state="done", step=4, tsha=h, ans="1=a")], {h: text}))
    ev = testcenter.run_evidence(db.conn, "i1:s1:r1")
    assert ev["no_capture_problem_detected"] is False
    assert ev["classes"]["missing_control_records"] == [
        "step 1: no step record", "step 2: no step record", "step 3: no step record"]


def test_missing_windows_and_control_records_are_told_apart(tmp_path):
    db = _db(tmp_path)
    text, h = _tc02()
    _import(db, _raw(_full_tc02_records(window_step1=False, step_done2=False),
                     [run_text(rev=3, state="done", step=4, tsha=h, ans="1=a")], {h: text}))
    c = testcenter.run_evidence(db.conn, "i1:s1:r1")["classes"]
    assert c["missing_capture_windows"] == [
        "step 1: should capture ah,calls, no capture window recorded"]
    assert c["missing_control_records"] == ["step 2: no step_done record"]
    assert c["missing_records"] == []


def test_abandoned_and_expired_runs_are_never_clean(tmp_path):
    for state, end in (("abandoned", "abandoned"), ("expired", "expired")):
        db = _db(tmp_path / state)
        text, h = _tc02()
        recs = _full_tc02_records()[:-1] + [rec(11, end)]
        _import(db, _raw(recs, [run_text(rev=3, state=state, step=4, tsha=h, ans="1=a")],
                         {h: text}))
        ev = testcenter.run_evidence(db.conn, "i1:s1:r1")
        assert ev["classes"]["run_end"] == [f"the run ended {state}, not completed"]
        assert ev["no_capture_problem_detected"] is False


def test_unavailable_values_keep_their_flags(tmp_path):
    db = _db(tmp_path)
    text, h = _tc02()
    recs = _full_tc02_records()
    recs[3] = recs[3].rsplit("|", 1)[0] + "|abc%T,%Utable,%Ufunction,%M2"
    _import(db, _raw(recs, [run_text(rev=3, state="done", step=4, tsha=h, ans="1=a")],
                     {h: text}))
    ev = testcenter.run_evidence(db.conn, "i1:s1:r1")
    assert ev["values_unavailable"] == {"records_with_flags": 1, "truncated": 1,
                                        "unsupported": 2, "dropped": 2}
    assert ev["no_capture_problem_detected"] is False
    flags = json.loads(db.conn.execute("SELECT flags_json FROM tc_event WHERE seq=4").fetchone()[0])
    assert flags == {"truncated": [0], "unsupported": {"1": "table", "2": "function"},
                     "dropped": 2}


# ---- review P1-101b: conflicts reach every affected run ----------------------------------

def _conflict_runs(db, part=None):
    q = "SELECT DISTINCT run_id FROM tc_conflict" + (" WHERE part=?" if part else "")
    return sorted(r for (r,) in db.conn.execute(q, (part,) if part else ()))


def test_conflicting_event_reaches_both_runs_in_either_order(tmp_path):
    a = _raw([rec(1, "run_start"), rec(2)], [run_text(rev=1)])
    b = _raw([rec(1, "run_start", run="i1:s1:r2"), rec(2, run="i1:s1:r2", payload="Y")],
             [run_text(rev=1, rid="i1:s1:r2")])
    for order, name in (((a, b), "ab"), ((b, a), "ba")):
        db = _db(tmp_path / name)
        _import(db, order[0])
        _import(db, order[1], data=b"two", mtime="2")
        assert _conflict_runs(db, "tev") == ["i1:s1:r1", "i1:s1:r2"], name
        for rid in ("i1:s1:r1", "i1:s1:r2"):
            ev = testcenter.run_evidence(db.conn, rid)
            assert "2 conflicting tev record(s)" in ev["problems"], (name, rid, ev["problems"])
        # the canonical record and the alternative are both kept
        assert db.conn.execute("SELECT COUNT(*) FROM tc_event").fetchone()[0] == 2
        assert db.conn.execute("SELECT COUNT(DISTINCT other_raw) FROM tc_conflict").fetchone()[0] == 2
        assert testcenter.summary(db.conn)["conflicts"] == 2
        # never acknowledged, whichever file is the newest
        assert not testcenter.receipt(db.conn, NOW).get("installs", {}).get("i1", {}).get("tev")


def test_definition_conflict_reaches_every_run_using_it(tmp_path):
    text, h = _tc02()
    forged = text.replace("TC-02", "TC-02", 1) + "\nO\tanother question"
    db = _db(tmp_path)
    _import(db, _raw([], [run_text(rev=1, tsha=h)], {h: text}))
    # same (non-cryptographic) hash, other text: forced through the parser
    real = testcenter.content_hash
    testcenter.content_hash = lambda s: h if s == forged else real(s)
    try:
        _import(db, _raw([], [run_text(rev=1, rid="i1:s1:r3", tsha=h)], {h: forged}),
                data=b"two", mtime="2")
    finally:
        testcenter.content_hash = real
    _import(db, _raw([], [run_text(rev=1, rid="i1:s1:r4", tsha=h)]), data=b"three", mtime="3")
    assert db.conn.execute("SELECT raw FROM tc_def WHERE test_sha=?", (h,)).fetchone()[0] == text
    for rid in ("i1:s1:r1", "i1:s1:r3", "i1:s1:r4"):      # before, with and after the conflict
        ev = testcenter.run_evidence(db.conn, rid)
        assert any("share this run's definition hash" in p for p in ev["classes"]["contradictions"]), rid


def test_repeated_positions_make_no_duplicate_ack_ranges(tmp_path):
    h1, h2 = testcenter.content_hash(rec(1)), testcenter.content_hash(rec(2))
    assert testcenter._acks([(1, h1), (1, h1), (2, h2)]) == f"1-2:{h1}{h2}"
    assert testcenter._acks([(1, h1), (1, "ffffffff"), (2, h2)]) == f"2-2:{h2}"
    db = _db(tmp_path)
    _import(db, _raw([rec(1), rec(1), rec(2)]))           # the same record twice in one file
    tev = testcenter.receipt(db.conn, NOW)["installs"]["i1"]["tev"]
    assert tev == {"s1": f"1-2:{h1}{h2}"}


def test_same_file_with_two_contents_for_one_identity_is_not_acknowledged(tmp_path):
    db = _db(tmp_path)
    _import(db, _raw([rec(1), rec(1, payload="OTHER"), rec(2)]))
    tev = testcenter.receipt(db.conn, NOW)["installs"]["i1"]["tev"]
    assert tev == {"s1": f"2-2:{testcenter.content_hash(rec(2))}"}


def test_read_failure_and_missing_file_are_recorded(tmp_path):
    db = _db(tmp_path)
    _import(db, _raw([rec(1)]))
    testcenter.record_read_failure(db.conn, PATH, "the file was not found at the last check")
    db.conn.commit()
    assert testcenter.due(db.conn, str(PATH), "1")
    row = db.conn.execute("SELECT status, read_error, last_ok_at FROM tc_file_state").fetchone()
    assert row == ("ok", "the file was not found at the last check", NOW)
    assert testcenter.summary(db.conn)["files"][0]["read_error"]


def test_catalog_requires_clock_maturity_and_assisted_bounded_checks():
    def broken(test_id, change):
        d = json.loads(testcatalog.text())
        change(next(t for t in d["tests"] if t["id"] == test_id))
        return testcatalog.validate(d)

    assert any("minHours" in p for p in broken("S-10", lambda t: t["steps"][1].pop("minHours")))
    assert any("only for a maturity wait" in p for p in broken(
        "TC-01", lambda t: t["steps"][0].update(minHours=2)))
    assert any("bounded history" in p for p in broken(
        "J-14", lambda t: next(p for p in t["prereqs"] if p["id"] == "unseen").pop("assist")))
    assert any("player prerequisite" in p for p in broken(
        "J-14", lambda t: next(p for p in t["prereqs"] if p["id"] == "unseen").update(
            assist="item")))


def test_empty_definitions_table_is_not_malformed(tmp_path):
    # found by 10G.2-D: the saved-file reader returns an empty Lua table as
    # []; a file whose runs are all ad hoc (or that has only per-load
    # records) keeps defs = {} and was rejected whole as malformed
    db = _db(tmp_path)
    raw = {"tc": {"v": 2, "tev": [rec(1, "receipt", run=""), rec(2, "receipt", run="")],
                  "runs": [], "defs": []}}
    r = _import(db, raw)
    assert r["status"] == "ok" and r["section"] == "ok" and r["new"] == 2
    assert testcenter.receipt(db.conn, NOW)["installs"]["i1"]["tev"]
    # a non-empty list is still not a definitions table
    r = _import(db, {"tc": {"v": 2, "tev": [], "runs": [], "defs": ["x"]}}, data=b"2", mtime="2")
    assert r["section"] == "malformed"
