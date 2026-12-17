"""10G.2-A Evidence Foundation (docs/audit/27 §17.2, §17.7, docs/audit/28)."""

import json
from pathlib import Path, PureWindowsPath

import pytest

from auction_forever import evidence, migrations, ownresults, testhistory, validationcenter
from auction_forever.history import HistoryDB

PATH = Path("C:/WoW/_forever_/WTF/Account/ACC1/SavedVariables/PriceBrokerForever.lua")
SRC = "C:/WoW/_forever_/WTF/Account/ACC1"
AT = 1_797_000_000


def _db(tmp_path):
    return HistoryDB(tmp_path / "history.db")


def _ev(at, t, ev, **kw):
    return {"at": AT + at, "t": t, "ev": ev, **kw}


def _imp(db, rows, sha, now=1, ring="buyTrace", source=SRC):
    return evidence.import_ring(db.conn, source, ring, rows, sha, now=now)


def _ring(start, n):
    return [_ev(start + i, float(start + i), "E") for i in range(n)]


# ---- identity and provenance ---------------------------------------------------

def test_source_is_the_account_folder_and_copies_stay_unknown():
    assert evidence.source_of(PATH, "ab" * 32) == (SRC, "wtf_account")
    assert evidence.source_label(SRC) == "ACC1"
    other = Path("D:/WoW2/WTF/Account/ACC1/SavedVariables/PriceBrokerForever.lua")
    assert evidence.source_of(other)[0] != SRC  # another installation never mixes
    a = evidence.source_of(Path("copies/PriceBrokerForever.lua"), "aa" * 32)
    b = evidence.source_of(Path("copies/PriceBrokerForever.lua"), "bb" * 32)
    assert a[1] == "unknown" and a[0] != b[0]  # two copies are never merged


def test_the_key_is_the_same_on_windows(monkeypatch):
    # Path is WindowsPath on Windows: str() keeps backslashes (review of PR 138)
    monkeypatch.setattr(evidence, "Path", PureWindowsPath)
    win = PureWindowsPath(r"C:\WoW\_forever_\WTF\Account\ACC1\SavedVariables\PriceBrokerForever.lua")
    assert evidence.source_of(win, "ab" * 32) == (SRC, "wtf_account")
    assert evidence.source_label(r"C:\WoW\_forever_\WTF\Account\ACC1") == "ACC1"  # older key


def test_rows_import_once_and_again_idempotently(tmp_path):
    db = _db(tmp_path)
    rows = [_ev(100, 5.5, "mark", note="B-15"), _ev(101, 6.0, "quote", item=765, qty=1)]
    r = _imp(db, rows, "sha1", now=200)
    assert (r["new_rows"], r["repeated_any"], r["continuity"]) == (2, 0, "first")
    again = _imp(db, rows, "sha1", now=300)
    assert again["already_imported"] and again["new_rows"] == 0
    later = _imp(db, rows + [_ev(102, 7.0, "confirm")], "sha2", now=400)
    assert (later["new_rows"], later["repeated_any"], later["overlap_head"],
            later["continuity"]) == (1, 2, 2, "appended")
    n = db.conn.execute("SELECT COUNT(*), MIN(provenance), MIN(identity) FROM ev_trace").fetchone()
    assert n == (3, "legacy_ring", "content")
    assert db.conn.execute("SELECT COUNT(*) FROM ev_trace_import").fetchone()[0] == 2


def test_no_identity_is_invented(tmp_path):
    db = _db(tmp_path)
    _imp(db, [_ev(1, 2.0, "X", a=[1], n=1)], "s", ring="eventTrace")
    cols = [r[1] for r in db.conn.execute("PRAGMA addon.table_info(ev_trace)")]
    assert not {"install", "session", "seq"} & set(cols)
    payload = db.conn.execute("SELECT payload FROM ev_trace").fetchone()[0]
    assert json.loads(payload) == {"a": [1], "n": 1}


def test_each_file_membership_is_kept_with_positions_and_multiplicity(tmp_path):
    db = _db(tmp_path)
    r = _imp(db, [_ev(1, 2.0, "X"), _ev(1, 2.0, "X"), "junk"], "s")
    assert (r["new_rows"], r["duplicate_positions"], r["malformed"]) == (1, 1, 1)
    m = evidence.membership(db.conn, r["import_id"])
    assert [x["pos"] for x in m] == [1, 2, 3]
    assert m[0]["fingerprint"] == m[1]["fingerprint"] and m[2]["fingerprint"] is None
    assert m[2]["problem"] == "not a table" and m[2]["raw"] == "'junk'"
    # the same membership in another file is stored once, and still rebuilt
    r2 = _imp(db, [_ev(1, 2.0, "X"), _ev(1, 2.0, "X"), "junk"], "s-other")
    assert evidence.membership(db.conn, r2["import_id"]) == m
    assert db.conn.execute("SELECT COUNT(*) FROM ev_trace_members").fetchone()[0] == 1
    assert db.conn.execute("SELECT COUNT(*) FROM ev_trace_rejected").fetchone()[0] == 1


def test_same_time_different_values_is_a_possible_collision_both_kept(tmp_path):
    db = _db(tmp_path)
    _imp(db, [_ev(5, 1.0, "quote", total=10)], "a")
    r = _imp(db, [_ev(5, 1.0, "quote", total=11)], "b")
    assert r["collisions"] == 1
    assert db.conn.execute("SELECT COUNT(*) FROM ev_trace").fetchone()[0] == 2
    assert db.conn.execute("SELECT kind FROM ev_trace_collision").fetchone()[0] == \
        "possible_content_collision"


# ---- row and ring validation (P0-92) -------------------------------------------

def test_invalid_rows_are_rejected_with_reason_and_valid_rows_kept(tmp_path):
    db = _db(tmp_path)
    rows = [{"ev": "x"}, {"at": "soon", "ev": "x"}, "junk", _ev(1, None, "ok"),
            {"at": AT + 0.5, "ev": "x"}, {"at": float("inf"), "ev": "x"},
            {"at": AT, "t": float("nan"), "ev": "x"}, {"at": AT, "ev": "x", "v": float("inf")},
            {"at": 5, "ev": "x"}, {"at": True, "ev": "x"}]
    r = _imp(db, rows, "s")
    assert (r["malformed"], r["new_rows"]) == (9, 1)
    problems = [m["problem"] for m in evidence.membership(db.conn, r["import_id"])]
    assert "at is fractional (never truncated)" in problems
    assert "t not a finite number" in problems and "at outside 2004..2100" in problems
    assert any(p and p.startswith("payload not JSON-safe") for p in problems)
    assert db.conn.execute("SELECT at FROM ev_trace").fetchone()[0] == AT + 1


def test_absent_malformed_and_empty_rings_are_distinguished(tmp_path):
    db = _db(tmp_path)
    assert evidence.read_ring(None)[0] == "absent"
    assert evidence.read_ring("x")[0] == "malformed"
    assert evidence.read_ring([])[0] == "empty"
    assert evidence.read_ring({})[0] == "empty"
    r = _imp(db, None, "s0")
    assert (r["ring_state"], r["continuity"], r["possible_loss"]) == ("absent", "unavailable",
                                                                      False)
    _imp(db, _ring(0, 3), "s1")
    r = _imp(db, "garbage", "s2")
    assert r["continuity"] == "unavailable" and any("although" in a for a in r["anomalies"])
    r = _imp(db, [], "s3")
    assert (r["continuity"], r["possible_loss"], r["became_head"]) == ("ring_emptied", True,
                                                                       False)


def test_lua_array_holes_and_order_are_kept(tmp_path):
    db = _db(tmp_path)
    rows = _ring(0, 3)
    r = _imp(db, {3: rows[2], 1: rows[0], "x": 1}, "s")
    assert r["holes"] == 1 and [m["pos"] for m in evidence.membership(db.conn, r["import_id"])] \
        == [1, 3]
    assert any("non-array" in a for a in r["anomalies"])
    r = _imp(db, [rows[0], None, rows[2]], "s2", ring="eventTrace")
    assert r["holes"] == 1


# ---- continuity by membership (P0-92) ------------------------------------------

def test_full_ring_at_first_import_is_a_possible_loss_not_a_count(tmp_path):
    db = _db(tmp_path)
    r = _imp(db, _ring(1000, 300), "s1", ring="eventTrace")
    assert r["ring_full"] and (r["continuity"], r["possible_loss"]) == ("first_full", True)
    detail = db.conn.execute("SELECT detail FROM ev_trace_import").fetchone()[0]
    assert "may have been evicted" in detail


def test_eviction_with_overlap_is_consistent_and_a_gap_is_possible_loss(tmp_path):
    db = _db(tmp_path)
    _imp(db, _ring(1000, 300), "s1", ring="eventTrace")
    r = _imp(db, _ring(1100, 300), "s2", ring="eventTrace")
    assert (r["continuity"], r["possible_loss"], r["overlap_head"]) == (
        "appended_with_eviction", False, 200)
    r = _imp(db, _ring(5000, 300), "s3", ring="eventTrace")
    assert (r["continuity"], r["possible_loss"]) == ("no_overlap_full", True)
    assert db.conn.execute("SELECT COUNT(*) FROM ev_trace").fetchone()[0] == 400 + 300


def test_rows_leaving_a_ring_that_is_not_full_are_reported(tmp_path):
    db = _db(tmp_path)
    _imp(db, _ring(0, 10), "s1")
    r = _imp(db, _ring(3, 10), "s2")
    assert r["continuity"] == "partial_disappearance"
    assert any("not full" in a for a in r["anomalies"])


def test_membership_finds_what_timestamps_miss(tmp_path):
    """Rows missing in the middle: the clocks look continuous (oldest older
    than the previous newest), the membership does not."""
    db = _db(tmp_path)
    a, b, c, d = _ring(0, 4)
    _imp(db, [a, b, c], "s1")
    r = _imp(db, [a, c, d], "s2")
    assert r["continuity"] == "reordered" and not r["became_head"]


def test_older_or_restored_file_never_becomes_the_head(tmp_path):
    db = _db(tmp_path)
    rows = _ring(0, 6)
    _imp(db, rows[:3], "s1")
    _imp(db, rows[:5], "s2")
    r = _imp(db, rows[:3], "s1-restored")  # the older content under another file hash
    assert (r["continuity"], r["became_head"]) == ("ambiguous_subset", False)
    assert r["repeated_any"] == 3  # seen before, by any import
    r = _imp(db, rows, "s3")  # compared with the real head (5 rows), not the restored one
    assert (r["continuity"], r["overlap_head"]) == ("appended", 5)


def test_a_contraction_never_replaces_the_head(tmp_path):
    """P0-92b: [A, B, C] then [B, C]: a partial or restored file looks the
    same as rows leaving the front, so the head stays [A, B, C]."""
    db = _db(tmp_path)
    a, b, c, d = _ring(0, 4)
    _imp(db, [a, b, c], "s1")
    for sha, obs in (("s2", [b, c]), ("s3", [a, b]), ("s4", [b])):
        r = _imp(db, obs, sha)
        assert (r["continuity"], r["became_head"], r["possible_loss"]) == (
            "ambiguous_subset", False, False)
        assert any("ambiguous" in x for x in r["anomalies"])
    r = _imp(db, [a, b, c, d], "s5")  # still compared with the complete head
    assert (r["continuity"], r["overlap_head"], r["became_head"]) == ("appended", 3, True)
    # rows left the front AND newer rows follow: newer, taken, with the anomaly
    r = _imp(db, [c, d] + _ring(10, 1), "s6")
    assert (r["continuity"], r["became_head"]) == ("partial_disappearance", True)
    assert db.conn.execute("SELECT COUNT(*) FROM ev_trace_import").fetchone()[0] == 6  # all kept


def test_refilling_after_an_empty_ring_is_not_a_second_break(tmp_path):
    db = _db(tmp_path)
    _imp(db, _ring(0, 5), "s1")
    r = _imp(db, [], "s2")
    assert (r["continuity"], r["possible_loss"], r["became_head"]) == ("ring_emptied", True,
                                                                       False)
    r = _imp(db, _ring(100, 2), "s3")  # the game refilled the ring
    assert (r["continuity"], r["possible_loss"], r["became_head"]) == (
        "refilled_after_empty", False, True)
    r = _imp(db, _ring(100, 3), "s4")
    assert r["continuity"] == "appended"
    # an empty first observation, then rows: an ordinary fill
    _imp(db, [], "e1", ring="eventTrace")
    r = _imp(db, _ring(0, 2), "e2", ring="eventTrace")
    assert (r["continuity"], r["possible_loss"]) == ("appended", False)


def test_no_overlap_and_older_clock_is_ambiguous(tmp_path):
    db = _db(tmp_path)
    _imp(db, _ring(100, 3), "s1")
    r = _imp(db, _ring(0, 3), "s2")
    assert (r["continuity"], r["became_head"]) == ("clock_ambiguous", False)
    r = _imp(db, _ring(500, 3), "s3")
    assert (r["continuity"], r["possible_loss"]) == ("no_overlap", True)


def test_sources_are_kept_apart(tmp_path):
    db = _db(tmp_path)
    rows = [_ev(1, 1.0, "mark")]
    _imp(db, rows, "s", source="A")
    assert _imp(db, rows, "s", source="B")["new_rows"] == 1


# ---- processing state and recovery (P0-91) -------------------------------------

SAVED = b'''
PriceBrokerForeverDB = {
  ["postLog"] = {},
  ["buyTrace"] = {
    { ["at"] = 1797000000, ["t"] = 120.5, ["ev"] = "mark", ["note"] = "b-15" },
    { ["at"] = 1797000010, ["t"] = 130.25, ["ev"] = "quote", ["item"] = 765, ["qty"] = 1,
      ["total"] = 22 },
  },
  ["eventTrace"] = {
    { ["at"] = 1797000000, ["t"] = 120.5, ["ev"] = "mark", ["a"] = { "b-15" }, ["n"] = 1 },
    { ["at"] = 1797000011, ["t"] = 131.0, ["ev"] = "COMMODITY_PRICE_UPDATED",
      ["a"] = { 22, 22 }, ["n"] = 2 },
  },
}
'''


def _setup(tmp_path, accounts=("ACC1",)):
    folders = []
    for acc in accounts:
        saved = tmp_path / "WTF" / "Account" / acc / "SavedVariables"
        saved.mkdir(parents=True)
        (saved / "PriceBrokerForever.lua").write_bytes(SAVED)
        folders.append(saved)
    db_path = tmp_path / "history.db"
    HistoryDB(db_path).close()
    return folders, db_path


def _count(db_path, sql):
    db = HistoryDB(db_path)
    try:
        return db.conn.execute(sql).fetchall()
    finally:
        db.close()


def test_the_broker_file_check_imports_the_traces(tmp_path):
    (saved,), db_path = _setup(tmp_path)
    ownresults.check("", str(saved), db_path, "eu")
    rows = _count(db_path, "SELECT ring, ev FROM ev_trace ORDER BY ring, at")
    assert rows == [("buyTrace", "mark"), ("buyTrace", "quote"), ("eventTrace", "mark"),
                    ("eventTrace", "COMMODITY_PRICE_UPDATED")]
    ownresults.check("", str(saved), db_path, "eu")
    assert _count(db_path, "SELECT COUNT(*) FROM ev_trace")[0][0] == 4
    assert _count(db_path, "SELECT status, attempts FROM ev_file_state") == [("ok", 0)]


def test_upgrade_imports_evidence_of_a_file_already_processed(tmp_path, monkeypatch):
    (saved,), db_path = _setup(tmp_path)
    f = saved / "PriceBrokerForever.lua"
    db = HistoryDB(db_path)
    db.set_meta(f"broker_file_mtime:{f}", str(f.stat().st_mtime_ns))  # an older app read it
    db.close()
    calls = []
    monkeypatch.setattr(ownresults, "import_broker", lambda *a: calls.append(1) or (0, 0))
    ownresults.check("", str(saved), db_path, "eu")
    assert calls == []  # the other imports are not repeated
    assert _count(db_path, "SELECT COUNT(*) FROM ev_trace")[0][0] == 4


def test_transient_failure_is_retried_on_the_same_file(tmp_path, monkeypatch):
    (saved,), db_path = _setup(tmp_path)
    real = evidence.import_file
    fail = {"n": 1}

    def flaky(*a, **kw):
        if fail["n"]:
            fail["n"] -= 1
            real(*a, **kw)  # half the work done, then a failure: rolled back
            raise RuntimeError("disk hiccup")
        return real(*a, **kw)
    monkeypatch.setattr(evidence, "import_file", flaky)
    ownresults.check("", str(saved), db_path, "eu")
    assert _count(db_path, "SELECT status, attempts, error FROM ev_file_state") == [
        ("error", 1, "disk hiccup")]
    assert _count(db_path, "SELECT COUNT(*) FROM ev_trace")[0][0] == 0
    assert _count(db_path, "SELECT COUNT(*) FROM meta WHERE key LIKE 'broker_file_mtime:%'"
                  )[0][0] == 1  # the posts import succeeded and stays
    ownresults.check("", str(saved), db_path, "eu")  # same file, no reload in game
    assert _count(db_path, "SELECT status FROM ev_file_state") == [("ok",)]
    assert _count(db_path, "SELECT COUNT(*) FROM ev_trace")[0][0] == 4


def test_permanent_failure_gives_up_then_a_new_version_retries(tmp_path, monkeypatch):
    (saved,), db_path = _setup(tmp_path)
    calls = []

    def broken(*a, **kw):
        calls.append(1)
        raise RuntimeError("bad")
    monkeypatch.setattr(evidence, "import_file", broken)
    for _ in range(evidence.MAX_ATTEMPTS + 2):
        ownresults.check("", str(saved), db_path, "eu")
    assert len(calls) == evidence.MAX_ATTEMPTS
    assert _count(db_path, "SELECT status, attempts FROM ev_file_state") == [
        ("gave_up", evidence.MAX_ATTEMPTS)]
    monkeypatch.undo()
    monkeypatch.setattr(evidence, "IMPORT_VERSION", "10g2a-next")
    ownresults.check("", str(saved), db_path, "eu")
    assert _count(db_path, "SELECT status, import_version FROM ev_file_state") == [
        ("ok", "10g2a-next")]


def test_a_new_import_version_really_reinterprets_the_file(tmp_path, monkeypatch):
    (saved,), db_path = _setup(tmp_path)
    ownresults.check("", str(saved), db_path, "eu")
    monkeypatch.setattr(evidence, "IMPORT_VERSION", "10g2a-next")
    ownresults.check("", str(saved), db_path, "eu")
    rows = _count(db_path, "SELECT import_version, ring, continuity FROM ev_trace_import"
                           " ORDER BY rowid")
    assert [r[0] for r in rows] == ["10g2a-2", "10g2a-2", "10g2a-next", "10g2a-next"]
    assert rows[2][2] == "identical"  # a new observation, compared with the head
    assert _count(db_path, "SELECT COUNT(*) FROM ev_trace")[0][0] == 4  # contents not doubled


def test_read_failures_are_shown_apart_from_the_last_import(tmp_path, monkeypatch):
    _folders, db_path = _setup(tmp_path, ("ACC1", "ACC2"))
    files = [tmp_path / "WTF" / "Account" / a / "SavedVariables" / "PriceBrokerForever.lua"
             for a in ("ACC1", "ACC2")]
    monkeypatch.setattr(ownresults, "broker_files", lambda *_: files)
    ownresults.check("", "", db_path, "eu")
    real = Path.read_bytes

    def locked(self):
        if "ACC1" in str(self):
            raise PermissionError("locked by another program")
        return real(self)
    monkeypatch.setattr(Path, "read_bytes", locked)
    files[0].touch()  # changed, so it is read again, and the read fails
    import os
    os.utime(files[0], ns=(files[0].stat().st_atime_ns, files[0].stat().st_mtime_ns + 10**9))
    ownresults.check("", "", db_path, "eu")
    db = HistoryDB(db_path)
    s = validationcenter.summary(db.conn, "eu", now=AT)
    db.close()
    acc1 = next(f for f in s["evidence"]["files"] if "ACC1" in f["path"])
    acc2 = next(f for f in s["evidence"]["files"] if "ACC2" in f["path"])
    assert acc1["read_error"] and acc1["last_ok_at"] and acc1["status"] == "ok"
    assert acc2["read_error"] is None  # isolated
    assert s["evidence_state"] == "failed"
    assert any("could not be read" in p and "not verified from the current file" in p
               for p in s["problems"])
    assert "NOT READABLE" in validationcenter.render_html(s)
    monkeypatch.setattr(Path, "read_bytes", real)
    ownresults.check("", "", db_path, "eu")  # readable again: recovered
    assert _count(db_path, "SELECT COUNT(*) FROM ev_file_state WHERE read_error IS NOT NULL"
                  )[0][0] == 0
    # a file that disappears is a read failure, its evidence kept
    files[1].unlink()
    monkeypatch.setattr(ownresults, "broker_files", lambda *_: files[:1])
    ownresults.check("", "", db_path, "eu")
    st = _count(db_path, "SELECT read_error, last_ok_at FROM ev_file_state WHERE path LIKE"
                         " '%ACC2%'")
    assert "not found" in st[0][0] and st[0][1]
    assert _count(db_path, "SELECT COUNT(*) FROM ev_trace")[0][0] == 8


def test_unreadable_file_is_recorded_as_an_evidence_error(tmp_path):
    (saved,), db_path = _setup(tmp_path)
    (saved / "PriceBrokerForever.lua").write_bytes(b"PriceBrokerForeverDB = { [")
    ownresults.check("", str(saved), db_path, "eu")
    st = _count(db_path, "SELECT status, error FROM ev_file_state")
    assert st[0][0] == "error" and "could not be read" in st[0][1]


def test_state_is_not_complete_before_the_commit(tmp_path):
    db = _db(tmp_path)
    r = evidence.import_saved_file(db.conn, PATH, "1", SAVED, {"buyTrace": _ring(0, 2)})
    assert r["status"] == "ok"
    db.conn.rollback()  # the caller's commit never happened
    assert db.conn.execute("SELECT COUNT(*) FROM ev_file_state").fetchone()[0] == 0
    assert db.conn.execute("SELECT COUNT(*) FROM ev_trace").fetchone()[0] == 0
    assert evidence.due(db.conn, str(PATH), "1")


def test_one_failing_source_is_not_hidden_by_another(tmp_path, monkeypatch):
    folders, db_path = _setup(tmp_path, ("ACC1", "ACC2"))
    real = evidence.import_file

    def fail_acc1(conn, raw, path, *a, **kw):
        if "ACC1" in str(path):
            raise RuntimeError("acc1 broken")
        return real(conn, raw, path, *a, **kw)
    monkeypatch.setattr(evidence, "import_file", fail_acc1)
    monkeypatch.setattr(ownresults, "broker_files",
                        lambda *_: [f / "PriceBrokerForever.lua" for f in folders])
    ownresults.check("", str(folders[0]), db_path, "eu")
    db = HistoryDB(db_path)
    s = validationcenter.summary(db.conn, "eu", now=AT)
    db.close()
    assert s["evidence_state"] == "failed"
    assert any("ACC1" in p and "acc1 broken" in p for p in s["problems"])
    assert {f["status"] for f in s["evidence"]["files"]} == {"ok", "error"}


# ---- historical results (P1-94) ------------------------------------------------

def test_historical_results_are_reference_data_seeded_once_and_never_upgraded(tmp_path):
    db = _db(tmp_path)
    assert migrations.version(db.conn) >= 27
    n = db.conn.execute("SELECT COUNT(*) FROM test_result_hist").fetchone()[0]
    assert n == len(testhistory.RESULTS)
    assert testhistory.seed(db.conn) == 0
    rows = testhistory.rows(db.conn)
    assert {r["scope"] for r in rows} == {"project_reference"}
    assert {r["provenance"] for r in rows} <= {"hand_recorded", "sv_copy_checked_by_claude"}
    assert all("no run id" in r["limits"] for r in rows)
    j19 = next(r for r in rows if r["test_id"] == "J-19")
    assert (j19["result"], j19["coverage"]) == ("pass", "partial") and "import" in j19["followup"]
    i04 = [r for r in rows if r["test_id"] == "I-04"]
    assert i04[1]["addon_version"] == "Price Broker 2.4.1 rc"  # corrected transcription


def test_a_pass_is_not_a_current_acceptance_and_is_not_hidden(tmp_path):
    db = _db(tmp_path)
    db.conn.execute("INSERT INTO test_result_hist VALUES ('J-02', 'Later attempt', '2026-12-20',"
                    " 'Price Broker 2.10.1', 'partial', 'x', 'y', 'hand_recorded', 'z',"
                    " 'project_reference', 'partial', 'not finished')")
    t = validationcenter.tests_section(db.conn, "2.10.1")
    j02 = t["by_test"]["J-02"]
    assert j02["latest_attempt"]["result"] == "partial"
    assert j02["latest_conclusive"]["session"] == "Journal 2.8.0"  # kept
    assert j02["current_acceptance"] is None
    b15 = t["by_test"]["B-15"]
    assert any("installed Price Broker 2.10.1" in w for w in b15["needs_verification"])


# ---- Validation Center (P1-95) -------------------------------------------------

def test_validation_center_states_are_truthful(tmp_path):
    db = _db(tmp_path)
    s = validationcenter.summary(db.conn, "eu", now=AT)
    assert s["evidence_state"] == "not_imported"
    html = validationcenter.render_html(s)
    assert "No evidence problem found" not in html and "No evidence imported yet" in html
    evidence.import_saved_file(db.conn, PATH, "1", SAVED, {"eventTrace": _ring(0, 300)})
    db.conn.commit()
    changes = db.conn.total_changes
    s = validationcenter.summary(db.conn, "eu", now=AT)
    assert db.conn.total_changes == changes  # read-only
    assert s["evidence_state"] == "imported"
    assert any("possible loss" in p for p in s["problems"])
    assert "B-05" in s["tests_needing_verification"]
    html = validationcenter.render_html(s)
    assert "never as one percentage" in html and "B-15" in html
    assert "not run on this installation" in html


def test_readiness_result_is_bound_to_region_and_data(tmp_path):
    db = _db(tmp_path)
    s = validationcenter.summary(db.conn, "eu", now=AT)
    ready = {"computed": True, "region": "eu", "data_stamp": s["data_stamp"], "note": "n",
             "computed_at": AT, "report_sha256": "f" * 64, "project_status": "x",
             "track_status": {}}
    assert validationcenter.readiness_state({**s, "readiness": ready}) == "no_change_detected"
    html = validationcenter.render_html({**s, "readiness": ready})
    assert "not a verified identity" in html and "reproducible run on a backup" in html
    assert validationcenter.readiness_state({**s, "region": "us", "readiness": ready}) == \
        "other_region"
    evidence.import_saved_file(db.conn, PATH, "1", SAVED, {"buyTrace": _ring(0, 2)})
    db.conn.commit()
    s2 = validationcenter.summary(db.conn, "eu", now=AT)
    assert validationcenter.readiness_state({**s2, "readiness": ready}) == "stale"
    assert "Stale" in validationcenter.render_html({**s2, "readiness": ready})
    failed = {"computed": False, "error": "boom", "region": "eu"}
    assert validationcenter.readiness_state({**s2, "readiness": failed}) == "failed"


def test_marks_are_counted_once(tmp_path):
    (saved,), db_path = _setup(tmp_path)
    ownresults.check("", str(saved), db_path, "eu")
    db = HistoryDB(db_path)
    mk = evidence.marks(db.conn)
    db.close()
    assert (mk["ring"], mk["count"], mk["copies_other_ring"]) == ("buyTrace", 1, 1)


@pytest.mark.parametrize("version", [26])
def test_migration_27_seeds_an_existing_database_and_changes_no_row(tmp_path, version):
    from auction_forever import dbfiles
    path = tmp_path / "history.db"
    db = HistoryDB(path)
    db.conn.execute("DELETE FROM test_result_hist")
    _imp(db, [_ev(1, 1.0, "mark")], "s")
    db.conn.execute("UPDATE meta SET value=? WHERE key='schema_version'", (str(version),))
    db.conn.commit()
    before = {t: db.conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
              for t in dbfiles.ADDON_TABLES if t != "test_result_hist"}
    db.close()
    db = HistoryDB(path)
    assert migrations.version(db.conn) == migrations.latest()
    assert db.conn.execute("SELECT COUNT(*) FROM test_result_hist").fetchone()[0] == \
        len(testhistory.RESULTS)
    after = {t: db.conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in before}
    assert after == before
