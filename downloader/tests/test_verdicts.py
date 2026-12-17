"""10G.2-C: assertions, the six verdict dimensions, evidence packages and test
contamination (assertions.py, verdicts.py, evidencepkg.py, contamination.py;
report docs/audit/32)."""

import json
import sys
from pathlib import Path

import pytest

from auction_forever import (assertions, broker_export, contamination, evidencepkg, migrations,
                             ownresults, readiness10g, testcatalog, testcenter, verdicts)
from auction_forever.history import HistoryDB

ROOT = Path(__file__).resolve().parents[2]
PATH = Path("C:/WoW/_forever_/WTF/Account/ACC1/SavedVariables/PriceBrokerForever.lua")
NOW = 1_797_000_000


def _db(tmp_path):
    return HistoryDB(tmp_path / "history.db")


# ---- runs made by the real addon code (lupa) ----------------------------------------------

# The mock lacks C_AuctionHouse.CancelAuction, so by default the game reports
# the calls family as partial, and no negative assertion on calls can pass
# (test_partial_call_capability_is_inconclusive). FULL gives the mock every
# hooked function, as the game is expected to have them (checked in Forever).
FULL = "C_AuctionHouse.CancelAuction = C_AuctionHouse.CancelAuction or function() end"


def _game(plan, full=True):
    pytest.importorskip("lupa")
    sys.path.insert(0, str(ROOT / "addon" / "tests"))
    import test_test_center as addon_tests
    case = addon_tests.TestCenterCase("setUp")
    case.plan = plan
    if full:
        case.extra_mock = addon_tests.EXTRA_MOCK + "\n" + FULL
    case.setUp()
    return case, addon_tests


_MTIME = [0]


def _import(case, addon_tests, db, now=NOW):
    saved = "PriceBrokerForeverDB = " + addon_tests.serialize(case.lua)(
        case.lua.globals().PriceBrokerForeverDB) + "\n"
    data = saved.encode("latin-1")
    raw, _gold = ownresults.read_broker_file(data)
    _MTIME[0] += 1
    r = testcenter.import_saved_file(db.conn, PATH, str(_MTIME[0]), data, raw, now=now)
    db.conn.commit()
    assert r["status"] == "ok", r
    return r


def _tc02(case, answer="as expected", post=False):
    mock = FULL if "CancelAuction" in (case.extra_mock or "") else ""
    case.open_ah()
    run = case.start("TC-02")
    rid = run.id
    case.lua.execute('Mock.FireEvent("COMMODITY_SEARCH_RESULTS_UPDATED", 2589)')
    if post:
        case.tc.OnCall("PostCommodity", "bag 0 slot 1", 1, 100, 8)
    case.tc.StepDone(run)
    case.tc.SaveEvidence()
    case.reload(mock=mock)
    run = case.tc.Run(rid)
    assert run.step == 3, run.why
    case.open_ah()
    case.tc.StepDone(run)
    if answer:
        case.tc.Answer(run, 1, answer)
    case.tc.FinishRun(run)
    return rid


def _by(results):
    return {r["id"]: r for r in results}


def test_a_real_tc02_run_passes_its_assertions_with_established_coverage(tmp_path):
    case, at = _game(("TC-02",))
    rid = _tc02(case)
    db = _db(tmp_path)
    _import(case, at, db)
    res = _by(assertions.evaluate_run(db.conn, "eu", rid)["results"])
    assert set(res) == {"tc.run_record_complete", "tc.checkpoint_at_expected_reload",
                        "tc.no_seq_gap", "tc.no_post_sent"}
    assert {k: r["status"] for k, r in res.items()} == dict.fromkeys(res, "pass"), res
    cov = res["tc.no_post_sent"]["coverage"]
    assert cov["established"] and cov["windows"] and cov["windows"][0].startswith("step 1 ")
    assert "scope: the intervals in which step(s) 1 were active" in \
        res["tc.no_post_sent"]["reasons"][0]
    v = verdicts.run_verdict(db.conn, "eu", rid)
    assert (v["execution"]["value"], v["evidence"]["value"], v["technical"]["value"],
            v["observation"]["value"]) == ("done", "complete", "pass", "as_expected")
    assert v["review"]["value"] == "none" and v["acceptance"]["value"] == "none"
    assert not v["passed"] and v["label"] == "Technically passed — evidence package to build"
    assert v["versions"]["assertions"]["tc.no_post_sent"] == 1
    case.no_game_action()


def test_partial_call_capability_is_decided_by_the_names_missing(tmp_path):
    # the game without CancelAuction still hooks the four posting functions:
    # since the B correction (capture_on names what is missing) "no post" is
    # decidable; without the names it would never be (report 32 finding C-3)
    case, at = _game(("TC-02",), full=False)
    rid = _tc02(case)
    db = _db(tmp_path)
    _import(case, at, db)
    r = _by(assertions.evaluate_run(db.conn, "eu", rid)["results"])["tc.no_post_sent"]
    assert r["status"] == "pass", r
    # an older record without the names: a partial family is never enough
    for (s, q, v) in db.conn.execute("SELECT session, seq, values_json FROM tc_event WHERE"
                                     " run_id=? AND kind='capture_on'", (rid,)).fetchall():
        db.conn.execute("UPDATE tc_event SET values_json=? WHERE session=? AND seq=?",
                        (json.dumps(json.loads(v)[:3]), s, q))
    r = _by(assertions.evaluate_run(db.conn, "eu", rid)["results"])["tc.no_post_sent"]
    assert r["status"] == "inconclusive"
    assert len(r["coverage"]["missing"]) == 1
    assert r["coverage"]["missing"][0].endswith("the game could not fully capture calls:partial"
                                                " (the missing names are not recorded)")
    # a posting function the game does not offer: inconclusive, named
    db.conn.execute("UPDATE tc_event SET values_json=? WHERE run_id=? AND kind='capture_on'"
                    " AND values_json LIKE '[\"1\"%'",
                    (json.dumps(["1", "ah calls", "calls:partial", "calls:PostItem"]), rid))
    r = _by(assertions.evaluate_run(db.conn, "eu", rid)["results"])["tc.no_post_sent"]
    assert [m.split(": ", 1)[1] for m in r["coverage"]["missing"]] == \
        ["the game does not offer PostItem (calls)"]


def test_review_and_acceptance_of_the_exact_package_reach_passed(tmp_path):
    case, at = _game(("TC-02",))
    rid = _tc02(case)
    db = _db(tmp_path)
    _import(case, at, db)
    root = tmp_path / "evidence"
    pkg = evidencepkg.build(db.conn, "eu", rid, root, "2.0.test", NOW)
    assert pkg["new"] and evidencepkg.verify(root / pkg["folder"]) == []
    db.conn.execute(evidencepkg.PACKAGE_SQL, pkg["row"])
    v = verdicts.run_verdict(db.conn, "eu", rid)
    assert v["label"] == "Technically passed — awaiting independent review"
    # building again with the same evidence returns the same package
    again = evidencepkg.build(db.conn, "eu", rid, root, "2.0.test", NOW + 5)
    assert (again["new"], again["package_sha"]) == (False, pkg["package_sha"])
    db.conn.execute(verdicts.REVIEW_SQL, verdicts.review_args(
        db.conn, pkg["package_sha"], "ChatGPT", "review thread link", "approved", now=NOW + 10))
    v = verdicts.run_verdict(db.conn, "eu", rid)
    assert v["review"]["value"] == "approved"
    assert v["label"] == "Technically passed — awaiting Product Owner acceptance"
    db.conn.execute(verdicts.ACCEPTANCE_SQL, verdicts.acceptance_args(
        db.conn, pkg["package_sha"], "accepted", now=NOW + 20))
    v = verdicts.run_verdict(db.conn, "eu", rid, installed_version="test")
    assert v["passed"] and v["passed_for_installed"] and v["label"] == "Passed"
    assert v["next_action"] == "none"
    # review P1-107: an acceptance is of the release the run was made on
    v = verdicts.run_verdict(db.conn, "eu", rid, installed_version="2.12.0")
    assert v["passed"] and not v["passed_for_installed"]
    assert v["label"] == "Passed on Price Broker test (not the installed release 2.12.0)"
    v = verdicts.run_verdict(db.conn, "eu", rid)
    assert v["label"] == "Passed on Price Broker test (installed release not known)"


def test_changed_evidence_needs_a_new_package_and_a_new_review(tmp_path):
    case, at = _game(("TC-02",))
    rid = _tc02(case)
    db = _db(tmp_path)
    _import(case, at, db)
    root = tmp_path / "evidence"
    pkg = evidencepkg.build(db.conn, "eu", rid, root, "", NOW)
    db.conn.execute(evidencepkg.PACKAGE_SQL, pkg["row"])
    db.conn.execute(verdicts.REVIEW_SQL, verdicts.review_args(
        db.conn, pkg["package_sha"], "ChatGPT", "src", "approved", now=NOW + 1))
    db.conn.execute(verdicts.ACCEPTANCE_SQL, verdicts.acceptance_args(
        db.conn, pkg["package_sha"], "accepted", now=NOW + 2))
    assert verdicts.run_verdict(db.conn, "eu", rid)["passed"]
    # late contradictory evidence: another content for a stored record of the run
    install, session, seq = db.conn.execute("SELECT install, session, seq FROM tc_event WHERE"
                                            " run_id=? ORDER BY seq LIMIT 1",
                                            (rid,)).fetchone()
    other = f"{install}|{session}|{seq}|{rid}|run_start|{NOW}|1.000|X"
    testcenter.import_file(db.conn, {"tc": {"tev": [other], "runs": [], "defs": {}}}, "f2", NOW)
    v = verdicts.run_verdict(db.conn, "eu", rid)
    assert not v["passed"] and not v["package"]["matches_evidence"]
    assert v["review"]["value"] == "none" and v["earlier_decisions"][0]["reviews"] == 1
    assert v["technical"]["value"] == "inconclusive"     # contradictions: never a pass
    new = evidencepkg.build(db.conn, "eu", rid, root, "", NOW + 3)
    assert new["new"] and new["row"][6] == pkg["package_sha"]        # supersedes
    assert (root / pkg["folder"]).exists()                           # the old one is kept


def test_negative_assertion_needs_its_own_coverage(tmp_path):
    case, at = _game(("TC-02",))
    rid = _tc02(case)
    db = _db(tmp_path)
    _import(case, at, db)
    db.conn.execute("UPDATE tc_run SET overflow=3 WHERE run_id=?", (rid,))
    r = _by(assertions.evaluate_run(db.conn, "eu", rid)["results"])["tc.no_post_sent"]
    assert r["status"] == "inconclusive"
    assert any("buffer full" in m for m in r["coverage"]["missing"])
    # the B indicator is never what decides
    ev = testcenter.run_evidence(db.conn, rid)
    assert ev["assertion_coverage"] == "not_evaluated"


def test_a_missing_capture_window_makes_no_post_inconclusive_not_pass(tmp_path):
    case, at = _game(("TC-02",))
    rid = _tc02(case)
    db = _db(tmp_path)
    _import(case, at, db)
    db.conn.execute("DELETE FROM tc_event WHERE run_id=? AND kind='capture_on'", (rid,))
    res = _by(assertions.evaluate_run(db.conn, "eu", rid)["results"])
    assert res["tc.no_post_sent"]["status"] == "inconclusive"
    assert any("no capture window" in m for m in res["tc.no_post_sent"]["coverage"]["missing"])
    assert res["tc.no_seq_gap"]["status"] == "fail"           # the deleted seqs are a gap


def test_a_captured_post_fails_even_with_incomplete_coverage(tmp_path):
    case, at = _game(("TC-02",))
    rid = _tc02(case, post=True)
    db = _db(tmp_path)
    _import(case, at, db)
    db.conn.execute("UPDATE tc_run SET overflow=1 WHERE run_id=?", (rid,))
    r = _by(assertions.evaluate_run(db.conn, "eu", rid)["results"])["tc.no_post_sent"]
    assert r["status"] == "fail" and "posting call" in r["reasons"][0]
    v = verdicts.run_verdict(db.conn, "eu", rid)
    assert v["technical"]["value"] == "fail"
    assert v["review_required"]          # the player said "as expected"
    assert v["label"].startswith("Review required")


def test_a_technical_fail_is_never_accepted_as_passed(tmp_path):
    case, at = _game(("TC-02",))
    rid = _tc02(case, post=True)
    db = _db(tmp_path)
    _import(case, at, db)
    pkg = evidencepkg.build(db.conn, "eu", rid, tmp_path / "evidence", "", NOW)
    db.conn.execute(evidencepkg.PACKAGE_SQL, pkg["row"])
    with pytest.raises(ValueError, match="cannot be accepted"):
        verdicts.acceptance_args(db.conn, pkg["package_sha"], "accepted")
    with pytest.raises(ValueError, match="reason"):
        verdicts.acceptance_args(db.conn, pkg["package_sha"], "accepted_with_known_failure")
    with pytest.raises(ValueError, match="scope"):     # C3: reason, scope and limitation
        verdicts.acceptance_args(db.conn, pkg["package_sha"], "accepted_with_known_failure",
                                 "cosmetic")
    db.conn.execute(verdicts.ACCEPTANCE_SQL, verdicts.acceptance_args(
        db.conn, pkg["package_sha"], "accepted_with_known_failure", "cosmetic", NOW + 1,
        scope="TC-02 on 2.11.0 only", limitation="a post during browsing is not prevented"))
    v = verdicts.run_verdict(db.conn, "eu", rid)
    assert not v["passed"] and v["label"] == "Accepted with known failure (technical fail)"
    assert v["acceptance"]["scope"] == "TC-02 on 2.11.0 only"
    assert v["technical"]["value"] == "fail"           # the failure is preserved
    with pytest.raises(ValueError, match="reason"):
        verdicts.acceptance_args(db.conn, pkg["package_sha"], "not_applicable")
    with pytest.raises(ValueError, match="source"):
        verdicts.review_args(db.conn, pkg["package_sha"], "ChatGPT", " ", "approved")
    with pytest.raises(ValueError, match="no such"):
        verdicts.review_args(db.conn, "f" * 64, "ChatGPT", "x", "approved")


def test_finished_run_with_too_few_records_never_passes(tmp_path):
    db = _db(tmp_path)
    cat = testcatalog.load()
    text = testcatalog.pack(next(t for t in cat["tests"] if t["id"] == "TC-02"), {}, NOW)
    h = testcenter.content_hash(text)
    sys.path.insert(0, str(Path(__file__).parent))
    from test_testcenter import _raw, rec, run_text
    testcenter.import_saved_file(db.conn, PATH, "1", b"x", _raw(
        [rec(1, "run_start"), rec(2), rec(3, "stop")],
        [run_text(rev=3, state="done", step=4, tsha=h, ans="1=a")], {h: text}), now=NOW)
    res = _by(assertions.evaluate_run(db.conn, "eu", "i1:s1:r1")["results"])
    assert res["tc.run_record_complete"]["status"] == "fail"
    assert res["tc.no_post_sent"]["status"] == "inconclusive"
    assert res["tc.checkpoint_at_expected_reload"]["status"] in ("fail", "inconclusive")
    v = verdicts.run_verdict(db.conn, "eu", "i1:s1:r1")
    assert v["technical"]["value"] == "fail" and v["evidence"]["value"] == "incomplete"


def test_abandoned_and_unfinished_runs_never_pass(tmp_path):
    case, at = _game(("TC-02",))
    case.open_ah()
    run = case.start("TC-02")
    case.tc.Abandon(run)
    db = _db(tmp_path)
    _import(case, at, db)
    v = verdicts.run_verdict(db.conn, "eu", run.id)
    assert v["execution"]["value"] == "abandoned"
    assert v["technical"]["value"] != "pass" and not v["passed"]
    assert v["evidence"]["value"] != "complete"


def test_tc03_deliberate_interruption_is_not_an_accident(tmp_path):
    case, at = _game(("TC-03",))
    run = case.start("TC-03")
    rid = run.id
    case.reload()
    run = case.tc.Run(rid)
    assert run.state == "interrupted"
    case.tc.Resume(run)
    case.tc.StepDone(run)
    case.tc.StepDone(run)
    case.tc.Answer(run, 1, "as expected")
    case.tc.FinishRun(run)
    db = _db(tmp_path)
    _import(case, at, db)
    res = _by(assertions.evaluate_run(db.conn, "eu", rid)["results"])
    assert res["tc.interrupted_after_unallowed_reload"]["status"] == "pass", res
    assert res["tc.capture_restored"]["status"] == "pass", res
    v = verdicts.run_verdict(db.conn, "eu", rid)
    assert v["technical"]["value"] == "pass", v["technical"]
    assert "reload_not_allowed" in v["technical"]["deliberate_deviations"]


def test_unexpected_deviation_blocks_a_technical_pass(tmp_path):
    case, at = _game(("TC-02",))
    case.open_ah()
    run = case.start("TC-02")
    rid = run.id
    case.tc.StepDone(run)
    case.tc.SaveEvidence()
    case.reload(enter="login")          # a new login where a reload was expected
    db = _db(tmp_path)
    _import(case, at, db)
    res = _by(assertions.evaluate_run(db.conn, "eu", rid)["results"])
    assert res["tc.checkpoint_at_expected_reload"]["status"] == "fail"


def test_visual_test_is_never_a_technical_pass(tmp_path):
    case, at = _game(("TC-01",))
    case.open_ah()
    run = case.start("TC-01")
    case.tc.StepDone(run)
    case.tc.StepDone(run)
    case.tc.Answer(run, 1, "as expected")
    case.tc.Answer(run, 2, "as expected")
    case.tc.FinishRun(run)
    db = _db(tmp_path)
    _import(case, at, db)
    v = verdicts.run_verdict(db.conn, "eu", run.id)
    assert v["technical"]["value"] == "not_applicable"
    assert v["label"] == "Visual test: as expected — evidence package to build"
    pkg = evidencepkg.build(db.conn, "eu", run.id, tmp_path / "evidence", "", NOW)
    db.conn.execute(evidencepkg.PACKAGE_SQL, pkg["row"])
    db.conn.execute(verdicts.REVIEW_SQL, verdicts.review_args(
        db.conn, pkg["package_sha"], "ChatGPT", "src", "approved", now=NOW + 1))
    db.conn.execute(verdicts.ACCEPTANCE_SQL, verdicts.acceptance_args(
        db.conn, pkg["package_sha"], "accepted", now=NOW + 2))
    assert verdicts.run_verdict(db.conn, "eu", run.id)["passed"]


def test_unimplemented_and_unknown_assertions_are_inconclusive(tmp_path):
    case, at = _game(("TC-02",))
    rid = _tc02(case)
    db = _db(tmp_path)
    _import(case, at, db)
    ctx = assertions.context(db.conn, "eu", rid)
    assert assertions.evaluate(ctx, "buy.unit_limit_respected")["status"] == "inconclusive"
    assert assertions.evaluate(ctx, "x.unknown")["status"] == "inconclusive"
    assert not assertions.implemented("buy.unit_limit_respected")


def test_every_catalog_assertion_is_registered_with_a_contract():
    for t in testcatalog.load()["tests"]:
        for a in t["assertions"]:
            spec = assertions.REGISTRY.get(a)
            assert spec is not None, a
            assert spec.claim and spec.requires
    negatives = [a for a in assertions.REGISTRY.values() if a.kind == "negative"]
    assert {a.id for a in negatives} == {"tc.no_seq_gap", "tc.no_post_sent",
                                         "dj.no_record_for_key", "dj.no_new_record_while_off"}


def _j14(tmp_path):
    case, at = _game(("J-14",))
    case.bag(0, 1, 2459, 2)
    case.tc.confirmed["J-14"] = case.lua.table_from({"ahclosed": True, "unseen_said": True})
    run = case.start("J-14")
    case.lua.execute('Mock.FireEvent("MERCHANT_SHOW")')
    case.tc.StepDone(run)
    case.tc.Answer(run, 1, "as expected")
    case.tc.FinishRun(run)
    db = _db(tmp_path)
    _import(case, at, db)
    return db, run.id


def test_j14_negative_journal_assertion_needs_the_journal_evidence(tmp_path):
    # J-14 v4 records that the journal was recording (catalog 2026.12.16-3);
    # without the journal imported over the run, "no record" stays inconclusive
    db, rid = _j14(tmp_path)
    r = _by(assertions.evaluate_run(db.conn, "eu", rid)["results"])["dj.no_record_for_key"]
    assert r["status"] == "inconclusive"
    assert r["coverage"]["missing"] == ["no journal of this install is imported"]
    inst = rid.split(":")[0]
    db.conn.execute("INSERT INTO dj_install VALUES ('eu', ?, 1, 1, ?)", (inst, NOW * 2))
    r = _by(assertions.evaluate_run(db.conn, "eu", rid)["results"])["dj.no_record_for_key"]
    assert r["status"] == "pass", r
    char = db.conn.execute("SELECT character FROM tc_run WHERE run_id=?", (rid,)).fetchone()[0]
    at = db.conn.execute("SELECT started_at FROM tc_run WHERE run_id=?", (rid,)).fetchone()[0]
    _decision(db, "d-j14", inst, "x", at, item=2459, char=char)
    r = _by(assertions.evaluate_run(db.conn, "eu", rid)["results"])["dj.no_record_for_key"]
    assert r["status"] == "fail"


def test_a_journal_test_without_the_recording_check_is_inconclusive(tmp_path):
    db, rid = _j14(tmp_path)
    inst = rid.split(":")[0]
    db.conn.execute("INSERT INTO dj_install VALUES ('eu', ?, 1, 1, ?)", (inst, NOW * 2))
    db.conn.execute("DELETE FROM tc_event WHERE run_id=? AND kind IN ('prereq', 'prereq_check')"
                    " AND values_json LIKE '[\"journal\"%'", (rid,))
    r = _by(assertions.evaluate_run(db.conn, "eu", rid)["results"])["dj.no_record_for_key"]
    assert r["status"] == "inconclusive"
    assert any("journal_capture_on" in m for m in r["coverage"]["missing"])


def test_package_contents_are_minimal_and_verifiable(tmp_path):
    case, at = _game(("TC-02",))
    rid = _tc02(case)
    db = _db(tmp_path)
    _import(case, at, db)
    root = tmp_path / "evidence"
    pkg = evidencepkg.build(db.conn, "eu", rid, root, "", NOW)
    folder = root / pkg["folder"]
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    for key in ("run", "test", "versions", "provenance", "results", "observations",
                "known_gaps", "evidence_fingerprint", "files"):
        assert key in manifest
    assert manifest["provenance"]["event_identities"]
    blob = "".join(p.read_text(encoding="utf-8") for p in folder.rglob("*") if p.is_file())
    assert "ACC1" not in blob and "WTF" not in blob       # no account folder
    assert (folder / "summary.md").read_text(encoding="utf-8").startswith("# Evidence package")
    (folder / "derived" / "assertions.json").write_text("[]", encoding="utf-8")
    assert any("differs from its sha256" in p for p in evidencepkg.verify(folder))


def test_data_lua_carries_verdicts_and_still_parses(tmp_path):
    case, at = _game(("TC-02",))
    rid = _tc02(case)
    db = _db(tmp_path)
    _import(case, at, db)
    data = broker_export.collect(db.conn, "eu", now=NOW)
    assert data["verdicts"]["runs"][rid].split("|")[3] == "pass"
    text = broker_export.to_lua(data)
    from auction_forever import luacheck
    assert luacheck.check(text).ok and "verdicts = { v = 2" in text


def test_verdicts_never_stop_the_prices(tmp_path, monkeypatch):
    db = _db(tmp_path)

    def boom(*_a, **_k):
        raise RuntimeError("x")
    monkeypatch.setattr(verdicts, "for_game", boom)
    data = broker_export.collect(db.conn, "eu", now=NOW)
    assert data["verdicts"] == {}


def test_golden_economic_equivalence_of_data_lua(tmp_path):
    """The verdicts block is the only difference C makes to Data.lua."""
    case, at = _game(("TC-02",))
    _tc02(case)
    db = _db(tmp_path)
    _import(case, at, db)
    data = broker_export.collect(db.conn, "eu", now=NOW)
    with_v = broker_export.to_lua(data)
    without = broker_export.to_lua({**data, "verdicts": {}})
    a, b = with_v.splitlines(), without.splitlines()
    extra = [x for x in a if x not in b]
    assert all(x not in a for x in b if x not in a) and [x for x in b if x not in a] == []
    assert extra[0].startswith("  verdicts = {")


def test_migration_29_is_additive(tmp_path):
    db = _db(tmp_path)
    assert migrations.latest() >= 29
    for t in ("tc_package", "tc_review", "tc_acceptance"):
        assert db.conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] == 0


def test_upgrade_from_v28_keeps_every_record_and_runs_once(tmp_path):
    """Review Part VII: a v28 database (also a restored v28 backup) with
    Test Center evidence upgrades to 29 without changing a row; opening it
    again runs nothing; no version is skipped."""
    import shutil
    case, at = _game(("TC-02",))
    _tc02(case)
    db = _db(tmp_path / "live")
    _import(case, at, db)
    tables = ("tc_event", "tc_run", "tc_run_rev", "tc_def", "tc_file_state", "my_posts",
              "dj_decision")
    before = {t: db.conn.execute(f"SELECT * FROM {t} ORDER BY 1, 2").fetchall()
              for t in tables}
    for t in ("tc_package", "tc_review", "tc_acceptance"):    # back to the v28 schema
        db.conn.execute(f"DROP TABLE {t}")
    db.conn.execute("UPDATE meta SET value='28' WHERE key='schema_version'")
    db.conn.commit()
    db.close()
    shutil.copytree(tmp_path / "live", tmp_path / "restored")   # a v28 backup restored
    for folder in ("live", "restored"):
        db = _db(tmp_path / folder)
        assert migrations.version(db.conn) == migrations.latest()
        for t in tables:
            assert db.conn.execute(f"SELECT * FROM {t} ORDER BY 1, 2").fetchall() == before[t]
        for t in ("tc_package", "tc_review", "tc_acceptance"):
            assert db.conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] == 0
        assert migrations.apply(db.conn) == []                # repeated startup: nothing
        db.close()


# ---- contamination (27 §17.5) ---------------------------------------------------------------

def _decision(db, did, inst, sess, at, version="2.11.0", item=2589, char="Jhul-",
              opp=None):
    db.conn.execute("INSERT INTO dj_decision (region, decision_id, install, session, seq,"
                    " journal_version, character, at, imported_at, item_id, action, raw,"
                    " addon_version, opportunity_id) VALUES ('eu', ?, ?, ?, 1, 2, ?, ?, ?, ?,"
                    " 'POST', '', ?, ?)", (did, inst, sess, char, at, at, item, version, opp))


def test_contamination_classes(tmp_path):
    case, at = _game(("TC-02", "TC-05"))
    rid = _tc02(case)
    run05 = case.start("TC-05")
    case.tc.StepDone(run05)                  # waiting for an event: no active step
    wait_at = int(case.mock.now) + 1
    case.tc.SaveEvidence()
    case.reload(mock=FULL)                   # a later session closes the waiting one
    db = _db(tmp_path)
    _import(case, at, db)
    rows = db.conn.execute("SELECT session, MIN(at), MAX(at) FROM tc_event WHERE run_id=?"
                           " GROUP BY session ORDER BY 2", (rid,)).fetchall()
    inst = rid.split(":")[0]
    s1, t1_lo, _t1_hi = rows[0]
    s2 = rows[-1][0]
    s3 = db.conn.execute("SELECT session FROM tc_event WHERE install=? ORDER BY at DESC, seq"
                         " DESC LIMIT 1", (inst,)).fetchone()[0]
    assert s3 not in (s1, s2)
    _decision(db, "d-test", inst, s1, t1_lo)                      # inside step 1
    _decision(db, "d-old", inst, s1, t1_lo, version="2.10.1")    # no Test Center: but in step
    _decision(db, "d-old2", inst, "other", t1_lo, version="2.10.1")
    _decision(db, "d-wait", inst, s2, wait_at)                    # while TC-05 waits
    _decision(db, "d-open", inst, s3, NOW * 2)                    # newest session: not closed
    _decision(db, "d-nosess", inst, "unseen", NOW)                # session not in the evidence
    c = contamination.classify(db.conn, "eu")
    cls = {k: v["class"] for k, v in c["by_decision"].items()}
    assert cls["d-test"] == "test" and cls["d-old"] == "test"
    assert cls["d-old2"] == "unknown"
    assert cls["d-wait"] == "ordinary", c["by_decision"]["d-wait"]
    assert cls["d-open"] == "unknown"
    assert "not closed by a later stored session" in c["by_decision"]["d-open"]["reasons"][0]
    assert cls["d-nosess"] == "unknown"
    assert c["version"] == contamination.CONTAMINATION_VERSION
    # the original denominator and the reasons are kept
    assert c["decisions"] == 6 and sum(c["counts"].values()) == 6
    assert any(k.startswith("unknown: ") for k in c["reason_counts"])
    assert c["evidence_as_of"] is not None and "not the import time" in c["evidence_as_of_note"]
    # a newer import of an older copy of the file closes nothing
    old = db.conn.execute("SELECT COUNT(*) FROM tc_event").fetchone()[0]
    _import(case, at, db, now=NOW * 3)
    assert db.conn.execute("SELECT COUNT(*) FROM tc_event").fetchone()[0] == old
    assert contamination.classify(db.conn, "eu")["by_decision"]["d-open"]["class"] == "unknown"
    # a gap or a dropped record in a session: ordinary is no longer established
    db.conn.execute("DELETE FROM tc_event WHERE install=? AND session=? AND seq=1", (inst, s2))
    c = contamination.classify(db.conn, "eu")["by_decision"]["d-wait"]
    assert c["class"] == "unknown" and any("missing in the session" in r for r in c["reasons"])


def _closed_j14(case):
    """J-14 started (follows item 2459) and paused, then a reload: the
    session of the run is closed by a later stored session."""
    case.bag(0, 1, 2459, 2)
    case.tc.confirmed["J-14"] = case.lua.table_from({"ahclosed": True, "unseen_said": True})
    run = case.start("J-14")
    case.tc.Pause(run)
    t = int(case.mock.now) + 5           # after the pause (same second counts as the step)
    case.tc.SaveEvidence()
    case.reload(mock=FULL)
    return run, t


def test_followed_item_and_test_purchase_are_possibly_contaminated(tmp_path):
    case, at = _game(("J-14",))
    run, t = _closed_j14(case)
    db = _db(tmp_path)
    _import(case, at, db)
    inst, sess = run.id.split(":")[0], run.id.split(":")[1]
    _decision(db, "d-item", inst, sess, t, item=2459, char=run.char)
    _decision(db, "d-other", inst, sess, t, item=2589, char=run.char)
    cls = {k: v["class"] for k, v in contamination.classify(db.conn, "eu")["by_decision"].items()}
    assert cls == {"d-item": "possibly_contaminated", "d-other": "ordinary"}
    # a purchase captured in a test follows its item with no carry period
    db.conn.execute("INSERT INTO tc_event (install, session, seq, run_id, kind, at, t, payload,"
                    " values_json, flags_json, raw_sha256, chash, file_sha256, imported_at)"
                    " VALUES (?, ?, (SELECT MAX(seq) + 1 FROM tc_event WHERE install=? AND"
                    " session=?), ?, 'buy', ?, '0', '', ?, '{}', '', '', '', ?)",
                    (inst, sess, inst, sess, run.id, t - 1,
                     json.dumps(["bought", "item=2589"]), NOW))
    _decision(db, "d-later", inst, sess, t + 40 * 86400, item=2589, char=run.char)
    c = contamination.classify(db.conn, "eu")["by_decision"]
    assert c["d-later"]["class"] in ("possibly_contaminated", "unknown")
    assert any("bought during a test" in r for r in c["d-other"]["reasons"] + c["d-later"][
        "reasons"])


def test_opportunity_settings_and_open_risky_runs(tmp_path):
    case, at = _game(("J-14",))
    run, t = _closed_j14(case)
    db = _db(tmp_path)
    _import(case, at, db)
    inst, sess = run.id.split(":")[0], run.id.split(":")[1]
    start = db.conn.execute("SELECT started_at FROM tc_run WHERE run_id=?",
                            (run.id,)).fetchone()[0]
    # an opportunity opened during the active step, decided later
    db.conn.execute("INSERT INTO dj_opportunity (region, opportunity_id, install, character,"
                    " item_id, opened_at) VALUES ('eu', 'o1', ?, ?, 2589, ?)",
                    (inst, run.char, start))
    _decision(db, "d-opp", inst, sess, t, item=2589, char=run.char, opp="o1")
    # pricing settings changed after the run started and never returned
    _decision(db, "d-pre", inst, sess, start - 10, item=2590, char=run.char)
    _decision(db, "d-set", inst, sess, t, item=2591, char=run.char)
    db.conn.execute("UPDATE dj_decision SET settings_hash='A' WHERE decision_id='d-pre'")
    db.conn.execute("UPDATE dj_decision SET settings_hash='B' WHERE decision_id='d-set'")
    c = contamination.classify(db.conn, "eu")["by_decision"]
    assert c["d-opp"]["class"] == "possibly_contaminated"
    assert any("opportunity was opened" in r for r in c["d-opp"]["reasons"])
    assert c["d-set"]["class"] == "possibly_contaminated"
    assert any("pricing settings differ" in r for r in c["d-set"]["reasons"])
    # an open run whose test can change the game state and names no item
    for check in contamination.ITEM_CHECKS:
        db.conn.execute("UPDATE tc_def SET raw=replace(raw, ?, '\tconfirm\t')",
                        (f"\t{check}\t",))
    c = contamination.classify(db.conn, "eu")["by_decision"]
    assert any("can change the game state" in r for r in c["d-set"]["reasons"]), c["d-set"]


def test_contamination_is_a_confirmatory_check_of_preregistration_v4():
    assert readiness10g.PREREGISTRATION["version"] == 4
    # review P0-105: v4 is a draft; no manifest is approved, so no confirmatory window opens
    assert readiness10g.APPROVED_MANIFESTS == {} or not readiness10g.APPROVED_MANIFESTS
    assert "test_contamination" in readiness10g.CONFIRMATORY_CHECKS
    assert "test_contamination" in readiness10g.PREREGISTRATION["populations"]
    for r in ("test_activity", "possible_test_contamination", "test_attribution_unknown"):
        assert readiness10g._check_of(r) == "test_contamination"


def test_validation_center_shows_six_dimensions_and_the_store_writes_po_records(tmp_path):
    from auction_forever import validationcenter
    from auction_forever.market import WatchlistStore
    case, at = _game(("TC-02",))
    rid = _tc02(case)
    db = _db(tmp_path)
    _import(case, at, db)
    s = validationcenter.summary(db.conn, "eu")
    assert s["verdicts"]["available"]
    html = validationcenter.render_html(s)
    assert "Test verdicts" in html and "not evaluated" not in html
    for _k, title in validationcenter.DIMENSIONS:
        assert f"<th>{title}</th>" in html
    assert "[ok] pass" in html and "Coverage established." in html
    assert "evidence package to build" in html
    # the GUI's store records what the Product Owner enters (validated first)
    root = tmp_path / "evidence"
    pkg = evidencepkg.build(db.conn, "eu", rid, root, "", NOW)
    db.conn.commit()
    store = WatchlistStore(tmp_path / "history.db")
    store.save_evidence_package(pkg["row"])
    store.save_review(verdicts.review_args(db.conn, pkg["package_sha"], "ChatGPT", "link",
                                           "approved", now=NOW + 1))
    store.save_acceptance(verdicts.acceptance_args(db.conn, pkg["package_sha"], "accepted",
                                                   now=NOW + 2))
    v = verdicts.run_verdict(db.conn, "eu", rid)
    assert v["passed"], v["label"]
    html = validationcenter.render_html(validationcenter.summary(db.conn, "eu"))
    assert "[ok] approved" in html and "[ok] accepted" in html
    assert "<b>Passed on Price Broker test (installed release not known)</b>" in html


def test_validation_center_verdicts_never_break_the_page(tmp_path, monkeypatch):
    from auction_forever import validationcenter
    db = _db(tmp_path)
    monkeypatch.setattr(verdicts, "summary", lambda *a, **k: 1 / 0)
    s = validationcenter.summary(db.conn, "eu")
    assert s["verdicts"]["available"] is False and "division" in s["verdicts"]["error"]
    assert "Test verdicts" in validationcenter.render_html(s)


# ---- review P0-104: capture intervals reconstructed per assertion -------------------------

def _tc02_db(tmp_path):
    case, at = _game(("TC-02",))
    rid = _tc02(case)
    db = _db(tmp_path)
    _import(case, at, db)
    return db, rid


def _rec(db, rid, kind, values=None, flags=None, nth=0):
    """Rewrites the nth record of ``kind`` of the run (kind/values/flags)."""
    s, q, v = db.conn.execute("SELECT session, seq, values_json FROM tc_event WHERE run_id=? AND"
                              " kind=? ORDER BY session, seq", (rid, kind[0])).fetchall()[nth]
    db.conn.execute("UPDATE tc_event SET kind=?, values_json=?, flags_json=? WHERE session=?"
                    " AND seq=?", (kind[1], json.dumps(values if values is not None
                                                       else json.loads(v)),
                                   json.dumps(flags or {}), s, q))


def _post(db, rid, _unused):
    return _by(assertions.evaluate_run(db.conn, "eu", rid)["results"])["tc.no_post_sent"]


def test_early_capture_off_is_an_unexplained_interruption(tmp_path):
    db, rid = _tc02_db(tmp_path)
    _rec(db, rid, ("ev", "capture_off"), ["1", "0", "0"])   # off before step 1 is done
    r = _post(db, rid, None)
    assert r["status"] == "inconclusive"
    assert any("capture stopped at" in m and "before the step ended" in m
               for m in r["coverage"]["missing"]), r


def test_missing_capture_on_and_wrong_family(tmp_path):
    db, rid = _tc02_db(tmp_path)
    _rec(db, rid, ("capture_on", "mark"), ["1", "note"])
    r = _post(db, rid, None)
    assert r["status"] == "inconclusive"
    assert any("no capture window naming calls" in m for m in r["coverage"]["missing"])
    db2, rid2 = _tc02_db(tmp_path / "b")
    _rec(db2, rid2, ("capture_on", "capture_on"), ["1", "ah", "", ""])
    r = _post(db2, rid2, None)
    assert r["status"] == "inconclusive"
    assert any("does not capture calls (ah)" in m for m in r["coverage"]["missing"])


def test_unknown_or_absent_capability_is_never_enough(tmp_path):
    for i, (cov, names, why) in enumerate((
            ("calls:unknown", "", "capability for calls is unknown"),
            ("calls:none", "", "offers none of the calls hooks"),
            ("calls:partial", "", "partial but no missing name is recorded"))):
        db, rid = _tc02_db(tmp_path / str(i))
        _rec(db, rid, ("capture_on", "capture_on"), ["1", "ah calls", cov, names])
        r = _post(db, rid, None)
        assert r["status"] == "inconclusive" and any(why in m for m in r["coverage"]["missing"]), r


def test_a_call_whose_function_name_is_cut_is_not_evidence_of_absence(tmp_path):
    db, rid = _tc02_db(tmp_path)
    _rec(db, rid, ("ev", "call"), ["PostCo"], {"truncated": [0]})
    r = _post(db, rid, None)
    assert r["status"] == "inconclusive"
    assert any("function name is cut" in m for m in r["coverage"]["missing"])


def test_post_log_scope_is_the_active_intervals_of_the_runs_market(tmp_path):
    db, rid = _tc02_db(tmp_path)
    start = db.conn.execute("SELECT started_at, character FROM tc_run WHERE run_id=?",
                            (rid,)).fetchone()
    sql = ("INSERT INTO my_posts (region, character, posted_at, item_id, quantity, unit_price,"
           " market, imported_at) VALUES ('eu', ?, ?, 2589, 1, 100, ?, ?)")
    # in a step that does not capture calls, and on another market: not the test's
    db.conn.execute(sql, (start[1], start[0] + 60, "pve_horde", NOW))
    db.conn.execute(sql, (start[1], start[0], "pve_alliance", NOW))
    r = _post(db, rid, None)
    assert r["status"] == "pass", r
    assert r["coverage"]["unattributed_posts"] == 2
    assert any("not attributed to the test" in x for x in r["reasons"])
    # the run's market inside the active interval: a post is a post
    db.conn.execute(sql.replace("2589", "2590"), (start[1], start[0], "pve_horde", NOW))
    assert _post(db, rid, None)["status"] == "fail"


def test_paused_and_resumed_capture_is_covered_and_the_pause_is_outside_the_scope(tmp_path):
    case, at = _game(("TC-02",))
    case.open_ah()
    run = case.start("TC-02")
    rid = run.id
    case.tc.Pause(run)
    case.tc.OnCall("PostCommodity", "bag 0 slot 1", 1, 100, 8)   # not captured while paused
    case.tc.Resume(case.tc.Run(rid))
    run = case.tc.Run(rid)
    case.tc.StepDone(run)
    case.tc.SaveEvidence()
    case.reload(mock=FULL)
    run = case.tc.Run(rid)
    case.open_ah()
    case.tc.StepDone(run)
    case.tc.Answer(run, 1, "as expected")
    case.tc.FinishRun(run)
    db = _db(tmp_path)
    _import(case, at, db)
    r = _post(db, rid, None)
    assert r["status"] == "pass", r["coverage"]
    ivs = r["coverage"]["intervals"]
    assert [iv["step"] for iv in ivs] == [1, 1] and all(iv["capture_on"] for iv in ivs)
    assert "paused" in r["coverage"]["scope"]
    # the resumed interval without its capture window: inconclusive
    _rec(db, rid, ("capture_on", "mark"), ["1", "x"], nth=1)
    r = _post(db, rid, None)
    assert r["status"] == "inconclusive"
    assert any("no capture window naming calls" in m for m in r["coverage"]["missing"])


# ---- review P0-106: reproducible packages, integrity before Passed -----------------------

def _accepted(tmp_path):
    db, rid = _tc02_db(tmp_path)
    root = tmp_path / "evidence"
    pkg = evidencepkg.build(db.conn, "eu", rid, root, "", NOW)
    db.conn.execute(evidencepkg.PACKAGE_SQL, pkg["row"])
    db.conn.execute(verdicts.REVIEW_SQL, verdicts.review_args(
        db.conn, pkg["package_sha"], "ChatGPT", "src", "approved", now=NOW + 1))
    db.conn.execute(verdicts.ACCEPTANCE_SQL, verdicts.acceptance_args(
        db.conn, pkg["package_sha"], "accepted", now=NOW + 2))
    return db, rid, root, pkg


def test_package_is_reproduced_from_its_inputs_alone(tmp_path):
    db, rid, root, pkg = _accepted(tmp_path)
    folder = root / pkg["folder"]
    assert pkg["problems"] == [] and evidencepkg.reproduce(folder) == []
    inputs = json.loads((folder / "raw" / "inputs.json").read_text(encoding="utf-8"))
    assert any("my_posts" in k for k in inputs)          # the external post log and its scope
    assert any("tc_event" in k for k in inputs)
    # a changed input is detected by the hashes; a changed derivation by the replay
    out = json.loads((folder / "derived" / "assertions.json").read_text(encoding="utf-8"))
    out[0]["status"] = "fail"
    (folder / "derived" / "assertions.json").write_text(json.dumps(out), encoding="utf-8")
    assert evidencepkg.reproduce(folder)


def test_a_damaged_or_missing_package_is_never_passed(tmp_path):
    import shutil
    db, rid, root, pkg = _accepted(tmp_path)
    v = verdicts.run_verdict(db.conn, "eu", rid)
    assert v["passed"] and v["package"]["integrity"] == "verified"
    folder = root / pkg["folder"]
    (folder / "summary.md").write_text("edited", encoding="utf-8")
    v = verdicts.run_verdict(db.conn, "eu", rid)
    assert not v["passed"] and v["package"]["integrity"] == "damaged"
    assert v["label"].startswith("Acceptance recorded, but the evidence package is damaged")
    # building again with the same evidence reports the damage, never hides it
    again = evidencepkg.build(db.conn, "eu", rid, root, "", NOW + 5)
    assert not again["new"] and any("summary.md" in p for p in again["problems"])
    shutil.rmtree(folder)
    v = verdicts.run_verdict(db.conn, "eu", rid)
    assert not v["passed"] and any("missing" in p for p in v["package"]["integrity_problems"])


def test_verify_refuses_unsafe_paths_and_unlisted_files(tmp_path):
    db, rid, root, pkg = _accepted(tmp_path)
    folder = root / pkg["folder"]
    (folder / "extra.txt").write_text("x", encoding="utf-8")
    assert any("not listed" in p for p in evidencepkg.verify(folder))
    (folder / "extra.txt").unlink()
    m = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    m["files"]["../outside.json"] = "0" * 64
    (folder / "manifest.json").write_bytes(evidencepkg._dump(m))
    problems = evidencepkg.verify(folder, pkg["package_sha"])
    assert any("unsafe path" in p for p in problems)
    assert any("identity differs" in p for p in problems)


def test_an_external_evidence_change_withdraws_passed_without_changing_the_label(tmp_path):
    # expected discovery: the evidential basis can change while the short
    # technical result stays the same
    db, rid, _root, _pkg = _accepted(tmp_path)
    assert verdicts.run_verdict(db.conn, "eu", rid)["passed"]
    start, char = db.conn.execute("SELECT started_at, character FROM tc_run WHERE run_id=?",
                                  (rid,)).fetchone()
    db.conn.execute("INSERT INTO my_posts (region, character, posted_at, item_id, quantity,"
                    " unit_price, market, imported_at) VALUES ('eu', ?, ?, 1, 1, 1,"
                    " 'pve_horde', ?)", (char, start + 60, NOW))   # outside the intervals
    v = verdicts.run_verdict(db.conn, "eu", rid)
    assert v["technical"]["value"] == "pass"
    assert not v["passed"] and not v["package"]["matches_evidence"]
    assert v["earlier_decisions"] and v["earlier_decisions"][0]["acceptances"] == 1


# ---- review P1-107: required player observations ----------------------------------------

def test_observations_are_validated_against_the_definitions_questions(tmp_path):
    qs = ["Q one?", "Q two?"]
    o = verdicts._observation("1=a,2=a", qs)
    assert o["value"] == "as_expected" and o["required"] == 2
    assert verdicts._observation("1=a", qs)["value"] == "missing"
    assert verdicts._observation("1=a,2=u", qs)["value"] == "unsure"
    o = verdicts._observation("1=a,1=a,3=a,2=x", qs)       # duplicate, out of range, bad code
    assert o["value"] == "missing" and len(o["invalid"]) == 3 and o["answers"] == {}
    # review B2: a question answered three times, or with conflicting answers, counts for nothing
    for text in ("1=a,1=a,1=a,2=a", "1=a,1=n,1=a,2=a"):
        o = verdicts._observation(text, qs)
        assert o["value"] == "missing" and "1" not in o["answers"], (text, o)


def test_release_scope_compares_parsed_versions():
    # review B3: 2.11.10 is not 2.11.1
    assert not verdicts.same_release("2.11.10", "2.11.1")
    assert verdicts.same_release("2.11.0", "2.11") and verdicts.same_release("2.11.1", "2.11.1")
    assert not verdicts.same_release(None, "2.11.1")
    assert verdicts.same_release("test", "test") and not verdicts.same_release("test", "2.11.1")
    assert verdicts._observation("", [])["value"] == "not_required"


def test_a_technically_passed_run_without_its_answer_is_not_passed(tmp_path):
    case, at = _game(("TC-02",))
    rid = _tc02(case, answer=None)
    db = _db(tmp_path)
    _import(case, at, db)
    v = verdicts.run_verdict(db.conn, "eu", rid)
    assert v["technical"]["value"] == "pass" and v["observation"]["value"] == "missing"
    assert v["label"] == "Technically passed — awaiting the player's observation (missing)"
    assert v["next_action"] == "answer the test's questions in the game"
    root = tmp_path / "evidence"
    pkg = evidencepkg.build(db.conn, "eu", rid, root, "", NOW)
    db.conn.execute(evidencepkg.PACKAGE_SQL, pkg["row"])
    db.conn.execute(verdicts.REVIEW_SQL, verdicts.review_args(
        db.conn, pkg["package_sha"], "ChatGPT", "src", "approved", now=NOW + 1))
    db.conn.execute(verdicts.ACCEPTANCE_SQL, verdicts.acceptance_args(
        db.conn, pkg["package_sha"], "accepted", now=NOW + 2))
    assert not verdicts.run_verdict(db.conn, "eu", rid)["passed"]


def test_an_answer_without_its_matching_observation_record_does_not_count(tmp_path):
    db, rid = _tc02_db(tmp_path)
    db.conn.execute("UPDATE tc_event SET values_json=? WHERE run_id=? AND kind='observation'",
                    (json.dumps(["1", "as expected", "another question?"]), rid))
    v = verdicts.run_verdict(db.conn, "eu", rid)
    assert v["observation"]["value"] == "missing"
    assert any("does not match" in x for x in v["observation"]["invalid"])


def test_record_dialogs_show_the_package_identity_and_refuse_incomplete_decisions(tmp_path,
                                                                                    monkeypatch):
    pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)
    from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QLabel, QLineEdit,
                                   QPlainTextEdit, QPushButton)

    from auction_forever import validationcenter
    from auction_forever.gui.core import Shared
    from auction_forever.gui.page_validation import ValidationPage
    from auction_forever.prefs import Prefs
    QApplication.instance() or QApplication([])
    case, at = _game(("TC-02",))
    rid = _tc02(case, post=True)                 # a technical fail
    db = _db(tmp_path)
    _import(case, at, db)
    pkg = evidencepkg.build(db.conn, "eu", rid, tmp_path / "evidence", "", NOW)
    db.conn.execute(evidencepkg.PACKAGE_SQL, pkg["row"])
    db.conn.commit()
    page = ValidationPage(Shared(tmp_path / "history.db", Prefs(tmp_path / "p.json")))
    page.result = validationcenter.summary(db.conn, "eu")
    seen = {}

    def fake_exec(dlg):
        seen["ids"] = [w.text() for w in dlg.findChildren(QLineEdit) if w.isReadOnly()]
        seen["buttons"] = [b.text() for b in dlg.findChildren(QPushButton)]
        boxes = dlg.findChildren(QComboBox)
        boxes[1].setCurrentIndex(boxes[1].findData("accepted_with_known_failure"))
        dlg.findChildren(QPlainTextEdit)[0].setPlainText("cosmetic")
        ok = [b for b in dlg.findChildren(QPushButton) if b.text() in ("OK", "&OK")][0]
        ok.click()                                # no scope, no limitation: refused
        seen["note"] = [w.text() for w in dlg.findChildren(QLabel) if "Not recorded" in w.text()]
        return 0

    monkeypatch.setattr(QDialog, "exec", fake_exec)
    page.record_decision("acceptance")
    assert seen["ids"] == [pkg["package_sha"]]
    assert "Copy package identity" in seen["buttons"] and "Open evidence folder" in seen["buttons"]
    assert seen["note"] and "scope" in seen["note"][0]
    assert db.conn.execute("SELECT COUNT(*) FROM tc_acceptance").fetchone()[0] == 0


def test_a_crashed_session_inside_the_run_is_never_covered(tmp_path):
    # review B1: the game was played between two stored sessions (a crash
    # lost that session's file): a post there fails, and no negative
    # assertion is established over it
    db, rid = _tc02_db(tmp_path)
    start, char = db.conn.execute("SELECT started_at, character FROM tc_run WHERE run_id=?",
                                  (rid,)).fetchone()
    db.conn.execute("INSERT INTO gold_ledger (region, character, at, seq, source, amount,"
                    " balance) VALUES ('eu', ?, ?, 1, 'loot_mob', 5, 5)", (char, start + 20))
    res = _by(assertions.evaluate_run(db.conn, "eu", rid)["results"])
    for aid in ("tc.no_post_sent", "tc.no_seq_gap"):
        assert res[aid]["status"] == "inconclusive", res[aid]
        assert any("a session is missing" in m for m in res[aid]["coverage"]["missing"])
    db.conn.execute("INSERT INTO my_posts (region, character, posted_at, item_id, quantity,"
                    " unit_price, market, imported_at) VALUES ('eu', ?, ?, 2589, 1, 100,"
                    " 'pve_horde', ?)", (char, start + 30, NOW))
    r = _post(db, rid, None)
    assert r["status"] == "fail"
    assert any("session of the run that was not stored" in x for x in r["reasons"])
