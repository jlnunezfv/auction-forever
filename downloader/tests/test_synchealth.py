"""10G.2-D: synchronization and system health (synchealth.py, docs/audit/33).

State transitions (3 to 7 as the app observes them), failure and recovery,
the Data.lua sync field and the guarantee that it changes nothing else."""

import json
import os
import sqlite3

from auction_forever import (broker_export, dbfiles, luacheck, migrations, ownresults,
                             synchealth, testcenter)
from auction_forever.history import HistoryDB
from test_broker_export import addons, make_db
from test_testcenter import NOW, PATH, _raw, rec, run_text


def _import(db, raw, data=b"one", mtime="1", now=NOW, path=PATH):
    r = testcenter.import_saved_file(db.conn, path, mtime, data, raw, now=now)
    db.conn.commit()
    synchealth.record_import(db.conn, path, r, mtime, data, now=now)
    db.conn.commit()
    return r


def _publish(db, tmp_path, now):
    folder = addons(tmp_path) / broker_export.DATA_ADDON if not (
        tmp_path / "World of Warcraft").exists() else \
        tmp_path / "World of Warcraft" / "_forever_" / "Interface" / "AddOns" / \
        broker_export.DATA_ADDON
    return broker_export.export(db.conn, "eu", folder, now=now)


def _run(rid="i1:s1:r1", rev=1, state="done"):
    return run_text(rev=rev, state=state, rid=rid)


def test_migration_30_is_additive(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    assert migrations.latest() >= 30
    assert migrations.version(db.conn) == migrations.latest()
    for t in ("sync_import_log", "sync_publish_log"):
        assert db.conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] == 0
        assert t in dbfiles.ADDON_TABLES


def test_states_4_to_7_with_the_time_each_was_observed(tmp_path):
    db = make_db(tmp_path)
    _import(db, _raw([rec(1, "run_start"), rec(2, "stop")], [_run()]), now=NOW)
    [r] = synchealth.run_states(db.conn)
    assert r["imported_at"] == NOW and r["published_at"] is None and r["loaded"] is None
    assert r["checked"] in ("no_problem_detected", "problems_found")
    # state 6: a Data.lua with the receipt
    _publish(db, tmp_path, NOW + 100)
    [r] = synchealth.run_states(db.conn)
    assert r["published_at"] == NOW + 100 and r["loaded"] is None   # 7 not observed yet
    # state 7: the addon's own "receipt" record of its next load, seen at the next import
    load = rec(1, "receipt", run="", session="s2", at=NOW + 500,
               payload=f"ok,{NOW + 100},abc,{NOW},2,0,0,,0,")
    _import(db, _raw([rec(1, "run_start"), rec(2, "stop"), load], [_run()]), data=b"two",
            mtime="2", now=NOW + 600)
    [r] = synchealth.run_states(db.conn)
    assert r["loaded"] == {"generated_at": NOW + 100, "at": NOW + 500}


def test_a_receipt_of_an_older_generation_is_not_state_7(tmp_path):
    db = make_db(tmp_path)
    _import(db, _raw([rec(1, "run_start")], [_run()]))
    _publish(db, tmp_path, NOW + 100)
    old = rec(1, "receipt", run="", session="s2", at=NOW + 500, payload=f"ok,{NOW + 50},,0,0,0,0,,0,")
    _import(db, _raw([rec(1, "run_start"), old], [_run()]), data=b"two", mtime="2")
    assert synchealth.run_states(db.conn)[0]["loaded"] is None


def test_a_later_revision_is_not_published_until_a_receipt_lists_it(tmp_path):
    db = make_db(tmp_path)
    _import(db, _raw([rec(1, "run_start")], [_run(rev=1, state="running")]))
    _publish(db, tmp_path, NOW + 100)
    _import(db, _raw([rec(1, "run_start")], [_run(rev=2, state="done")]), data=b"two", mtime="2")
    assert synchealth.run_states(db.conn)[0]["published_at"] is None
    _publish(db, tmp_path, NOW + 200)
    assert synchealth.run_states(db.conn)[0]["published_at"] == NOW + 200


def test_waiting_for_import_is_a_changed_file(tmp_path):
    db = make_db(tmp_path)
    f = tmp_path / "PriceBrokerForever.lua"
    f.write_bytes(b"x")
    mtime = str(f.stat().st_mtime_ns)
    _import(db, _raw([rec(1)]), mtime=mtime, path=f)
    [s] = synchealth.file_states(db.conn, [f])
    assert s["found"] and not s["waiting_for_import"]
    os.utime(f, ns=(f.stat().st_mtime_ns + 10**9, f.stat().st_mtime_ns + 10**9))
    [s] = synchealth.file_states(db.conn, [f])
    assert s["waiting_for_import"]
    # missing file: known, not found
    f.unlink()
    [s] = synchealth.file_states(db.conn, [])
    assert s["found"] is False and not s["waiting_for_import"]


def test_import_failures_and_retry_are_history_and_issues(tmp_path):
    db = make_db(tmp_path)
    r = testcenter.import_saved_file(db.conn, PATH, "1", b"x", None, "locked", now=NOW)
    synchealth.record_import(db.conn, PATH, r, "1", b"x", now=NOW)
    synchealth.record_import(db.conn, PATH, None, error="locked", now=NOW + 1)
    synchealth.record_import(db.conn, PATH, None, error="locked", now=NOW + 2)   # not repeated
    rows = db.conn.execute("SELECT outcome, error FROM sync_import_log ORDER BY id").fetchall()
    assert rows == [("error", "the file could not be read: locked"), ("read_error", "locked")]
    rep = synchealth.report(db.conn, now=NOW + 10)
    assert "import_failed" in {i["id"] for i in rep["issues"]}
    # recovery: the next import succeeds, the issue goes
    _import(db, _raw([rec(1)]), data=b"y", mtime="2", now=NOW + 20)
    rep = synchealth.report(db.conn, now=NOW + 30)
    assert "import_failed" not in {i["id"] for i in rep["issues"]}


def test_receipt_not_published_is_info_then_warning(tmp_path):
    db = make_db(tmp_path)
    _import(db, _raw([rec(1)]), now=NOW)
    ids = {i["id"]: i for i in synchealth.report(db.conn, now=NOW + 60)["issues"]}
    assert ids["receipt_not_published"]["severity"] == "info"
    late = NOW + int(synchealth.RECEIPT_WAIT_HOURS * 3600) + 1
    ids = {i["id"]: i for i in synchealth.report(db.conn, now=late)["issues"]}
    assert ids["receipt_not_published"]["severity"] == "warning"
    _publish(db, tmp_path, late)
    ids = {i["id"] for i in synchealth.report(db.conn, now=late + 1)["issues"]}
    assert "receipt_not_published" not in ids


def test_a_failed_write_is_recorded_and_the_error_raised(tmp_path, monkeypatch):
    db = make_db(tmp_path)

    def boom(*a, **kw):
        raise OSError("disk full")
    monkeypatch.setattr(broker_export, "_write_atomic", boom)
    try:
        _publish(db, tmp_path, NOW)
        raise AssertionError("no error")
    except OSError:
        pass
    row = db.conn.execute("SELECT outcome, error FROM sync_publish_log").fetchone()
    assert row == ("failed", "disk full")
    ids = {i["id"] for i in synchealth.report(db.conn, now=NOW)["issues"]}
    assert "publication_failed" in ids


def test_a_read_only_connection_still_records_the_publication(tmp_path):
    db = make_db(tmp_path)
    db.close()
    ro = dbfiles.connect_ro(tmp_path / "history.db")
    data = broker_export.collect(ro, "eu", now=NOW)
    assert synchealth.record_publication(ro, data, now=NOW)
    ro.close()
    c = sqlite3.connect(tmp_path / "history.db")
    dbfiles.attach_all(c, tmp_path / "history.db")
    assert c.execute("SELECT generated_at, outcome FROM sync_publish_log").fetchall() == [
        (NOW, "written")]


def test_conflicts_and_versions_are_actionable(tmp_path):
    db = make_db(tmp_path)
    _import(db, _raw([rec(1, "run_start", payload="TC-02,1,0123abcd,,1,Jhul-,pve_horde,2.10.0")],
                     [_run()]))
    _import(db, _raw([rec(1, "run_start", payload="other")], [_run()]), data=b"two", mtime="2")
    rep = synchealth.report(db.conn, installed="2.11.0", now=NOW)
    ids = {i["id"]: i for i in rep["issues"]}
    assert ids["conflicts"]["affects"] == ["evidence"]
    assert rep["compatibility"]["newest_seen"]["version"] == "2.10.0"
    assert ids["version"]["severity"] == "warning"          # seen 2.10.0, installed 2.11.0
    rep = synchealth.report(db.conn, installed="2.10.0", now=NOW)
    assert rep["compatibility"]["state"] == "incompatible"
    for i in rep["issues"]:
        assert i["severity"] in synchealth.SEVERITIES and i["action"]


def test_sync_field_lua_parses_and_is_bound_to_the_generation(tmp_path):
    db = make_db(tmp_path)
    _import(db, _raw([rec(1, "run_start"), rec(2)], [_run()]))
    data = broker_export.collect(db.conn, "eu", now=NOW + 5)
    s = data["sync"]
    assert s["gen"] == data["generatedAt"] == NOW + 5
    assert s["installs"]["i1"]["seen"] == {"s1": 2}
    assert s["installs"]["i1"]["runs"]["i1:s1:r1"].startswith("1:")
    assert s["scanner"]["Horde"]["scanAt"] == 200
    text = broker_export.to_lua(data)
    assert luacheck.check(text).ok and "  sync = { v = 1, gen =" in text


def test_the_sync_field_changes_nothing_else_in_data_lua(tmp_path):
    """Golden economic equivalence of the price file: the lines without the
    sync field are exactly what the code wrote without it."""
    db = make_db(tmp_path)
    _import(db, _raw([rec(1, "run_start"), rec(2)], [_run()]))
    data = broker_export.collect(db.conn, "eu", now=NOW)
    with_sync = broker_export.to_lua(data)
    without = broker_export.to_lua({**data, "sync": {}})
    sync_lines = synchealth.sync_lua(data["sync"])
    assert sync_lines and all(line in with_sync for line in sync_lines)
    block = "\n".join(sync_lines) + "\n"
    assert with_sync.count(block) == 1
    assert with_sync.replace(block, "") == without
    assert data["receipt"] == testcenter.receipt(db.conn, NOW)   # receipt contract untouched


def test_empty_database_gives_no_sync_field_and_an_honest_report(tmp_path):
    db = make_db(tmp_path)
    data = broker_export.collect(db.conn, "eu", now=NOW)
    assert data["sync"]["installs"] == {}
    rep = synchealth.report(db.conn, now=NOW)
    html = synchealth.render_html(rep)
    assert "No Test Center run imported yet" in html
    assert "Nothing is real time" in rep["note"]


def test_old_history_is_pruned_but_the_newest_rows_stay(tmp_path):
    db = make_db(tmp_path)
    old = NOW - int(synchealth.LOG_KEEP_DAYS * 86400) - 10
    synchealth.record_import(db.conn, PATH, None, error="a", now=old)
    synchealth.record_import(db.conn, PATH, None, error="b", now=old + 1)
    synchealth.record_publication(db.conn, {"generatedAt": old, "receipt": {}}, now=old)
    synchealth.record_publication(db.conn, {"generatedAt": NOW, "receipt": {}}, now=NOW)
    assert db.conn.execute("SELECT error FROM sync_import_log").fetchall() == [("b",)]
    assert db.conn.execute("SELECT generated_at FROM sync_publish_log").fetchall() == [(NOW,)]


def test_the_broker_file_check_writes_the_history(tmp_path):
    saved = tmp_path / "WTF" / "Account" / "ACC1" / "SavedVariables"
    saved.mkdir(parents=True)
    tev = ", ".join(json.dumps(t) for t in (rec(1, "run_start"), rec(2)))
    (saved / "PriceBrokerForever.lua").write_text(
        "PriceBrokerForeverDB = {\n  [\"tc\"] = { [\"v\"] = 2, [\"tev\"] = { " + tev
        + " }, [\"runs\"] = { }, [\"defs\"] = { } },\n}\n", encoding="utf-8")
    db_path = tmp_path / "history.db"
    HistoryDB(db_path).close()
    ownresults.check("", str(saved), db_path, "eu")
    db = HistoryDB(db_path)
    rows = db.conn.execute("SELECT outcome, new, installs FROM sync_import_log").fetchall()
    assert rows == [("ok", 2, '["i1"]')]
    db.close()


def test_seven_stages_say_how_the_app_knows_each(tmp_path):
    """PO 19:04: observed / inferred / unknown / unavailable kept apart;
    integrity checks are never test acceptance."""
    db = make_db(tmp_path)
    r = synchealth.report(db.conn, [], None, now=NOW)
    st = r["stages"]
    assert [s["name"] for s in st] == list(synchealth.STAGES)
    assert [s["kind"] for s in st][:3] == ["unavailable", "unavailable", "unknown"]
    assert st[6]["kind"] == "unknown"
    _import(db, _raw([rec(1, "run_start")], [_run()]))
    _publish(db, tmp_path, NOW + 100)
    st = synchealth.report(db.conn, [], None, now=NOW + 200)["stages"]
    assert st[3]["kind"] == st[4]["kind"] == st[5]["kind"] == "observed"
    assert "not test acceptance" in st[4]["text"]
    html = synchealth.render_html(synchealth.report(db.conn, [], None, now=NOW + 200))
    assert "Integrity checks performed" in html and "not visible to the app" in html
