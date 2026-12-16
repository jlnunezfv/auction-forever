"""10G.2-A Evidence Foundation (docs/audit/27 §17.2, §17.7)."""

import json
from pathlib import Path

from auction_forever import evidence, migrations, ownresults, testhistory, validationcenter
from auction_forever.history import HistoryDB

PATH = Path("C:/WoW/_forever_/WTF/Account/ACC1/SavedVariables/PriceBrokerForever.lua")


def _db(tmp_path):
    return HistoryDB(tmp_path / "history.db")


def _ev(at, t, ev, **kw):
    return {"at": at, "t": t, "ev": ev, **kw}


def test_source_is_the_account_folder():
    assert evidence.source_of(PATH) == "ACC1"
    assert evidence.source_of(Path("x/PriceBrokerForever.lua")) == "PriceBrokerForever.lua"


def test_rows_import_once_and_again_idempotently(tmp_path):
    db = _db(tmp_path)
    rows = [_ev(100, 5.5, "mark", note="B-15"), _ev(101, 6.0, "quote", item=765, qty=1)]
    r = evidence.import_ring(db.conn, "ACC1", "buyTrace", rows, "sha1", now=200)
    assert (r["new_rows"], r["repeated_rows"], r["loss"]) == (2, 0, None)
    again = evidence.import_ring(db.conn, "ACC1", "buyTrace", rows, "sha1", now=300)
    assert again["already_imported"] and again["new_rows"] == 0
    # a later file holding the same rows plus one new
    later = evidence.import_ring(db.conn, "ACC1", "buyTrace", rows + [_ev(102, 7.0, "confirm")],
                                 "sha2", now=400)
    assert (later["new_rows"], later["repeated_rows"]) == (1, 2)
    n = db.conn.execute("SELECT COUNT(*), MIN(provenance), MIN(identity) FROM ev_trace").fetchone()
    assert n == (3, "legacy_ring", "content")
    assert db.conn.execute("SELECT COUNT(*) FROM ev_trace_import").fetchone()[0] == 2


def test_no_identity_is_invented(tmp_path):
    db = _db(tmp_path)
    evidence.import_ring(db.conn, "ACC1", "eventTrace", [_ev(1, 2.0, "X", a=[1], n=1)], "s",
                         now=3)
    cols = [r[1] for r in db.conn.execute("PRAGMA addon.table_info(ev_trace)")]
    assert not {"install", "session", "seq"} & set(cols)
    payload = db.conn.execute("SELECT payload FROM ev_trace").fetchone()[0]
    assert json.loads(payload) == {"a": [1], "n": 1}


def test_identical_rows_in_one_file_merge_and_are_counted(tmp_path):
    db = _db(tmp_path)
    r = evidence.import_ring(db.conn, "ACC1", "eventTrace",
                             [_ev(1, 2.0, "X"), _ev(1, 2.0, "X")], "s", now=3)
    assert (r["new_rows"], r["merged_rows"]) == (1, 1)
    detail = db.conn.execute("SELECT detail FROM ev_trace_import").fetchone()[0]
    assert "content identity" in detail


def test_conflicting_payloads_are_kept_and_reported(tmp_path):
    db = _db(tmp_path)
    evidence.import_ring(db.conn, "ACC1", "buyTrace", [_ev(5, 1.0, "quote", total=10)], "a",
                         now=9)
    r = evidence.import_ring(db.conn, "ACC1", "buyTrace", [_ev(5, 1.0, "quote", total=11)],
                             "b", now=10)
    assert r["conflicts"] == 1
    assert db.conn.execute("SELECT COUNT(*) FROM ev_trace").fetchone()[0] == 2
    assert db.conn.execute("SELECT COUNT(*) FROM ev_trace_conflict").fetchone()[0] == 1


def test_malformed_rows_are_counted_not_stored(tmp_path):
    db = _db(tmp_path)
    r = evidence.import_ring(db.conn, "ACC1", "buyTrace",
                             [{"ev": "x"}, {"at": "soon", "ev": "x"}, "junk", _ev(1, None, "ok")],
                             "s", now=2)
    assert (r["malformed"], r["new_rows"]) == (3, 1)


def _full(start, n=300):
    return [_ev(start + i, float(start + i) - 900.0, "E") for i in range(n)]


def test_full_ring_at_first_import_reports_unknown_earlier_rows(tmp_path):
    db = _db(tmp_path)
    r = evidence.import_ring(db.conn, "ACC1", "eventTrace", _full(1000), "s1", now=1)
    assert r["ring_full"] and r["loss"] == "before_first_import"


def test_gap_between_imports_is_reported_never_repaired(tmp_path):
    db = _db(tmp_path)
    evidence.import_ring(db.conn, "ACC1", "eventTrace", _full(1000), "s1", now=1)
    # overlapping save: no loss
    r = evidence.import_ring(db.conn, "ACC1", "eventTrace", _full(1100), "s2", now=2)
    assert r["loss"] is None
    # nothing in common with the newest import and the ring full: a gap
    r = evidence.import_ring(db.conn, "ACC1", "eventTrace", _full(5000), "s3", now=3)
    assert r["loss"] == "gap"
    stored = db.conn.execute("SELECT COUNT(*) FROM ev_trace").fetchone()[0]
    assert stored == 400 + 300  # rows as found, nothing invented between them


def test_older_file_and_inconsistent_are_flagged(tmp_path):
    db = _db(tmp_path)
    evidence.import_ring(db.conn, "ACC1", "buyTrace", [_ev(500, 1.0, "a")], "s1", now=1)
    r = evidence.import_ring(db.conn, "ACC1", "buyTrace", [_ev(100, 1.0, "b")], "s0", now=2)
    assert r["loss"] == "older_file"
    r = evidence.import_ring(db.conn, "ACC1", "buyTrace", [_ev(900, 1.0, "c")], "s2", now=3)
    assert r["loss"] == "inconsistent"


def test_sources_are_kept_apart(tmp_path):
    db = _db(tmp_path)
    rows = [_ev(1, 1.0, "mark")]
    evidence.import_ring(db.conn, "ACC1", "buyTrace", rows, "s", now=1)
    r = evidence.import_ring(db.conn, "ACC2", "buyTrace", rows, "s", now=1)
    assert r["new_rows"] == 1


SAVED = b'''
PriceBrokerForeverDB = {
  ["postLog"] = {},
  ["buyTrace"] = {
    { ["at"] = 1797000000, ["t"] = 120.5, ["ev"] = "mark", ["note"] = "b-15" },
    { ["at"] = 1797000010, ["t"] = 130.25, ["ev"] = "quote", ["item"] = 765, ["qty"] = 1,
      ["total"] = 22 },
  },
  ["eventTrace"] = {
    { ["at"] = 1797000011, ["t"] = 131.0, ["ev"] = "COMMODITY_PRICE_UPDATED",
      ["a"] = { 22, 22 }, ["n"] = 2 },
  },
}
'''


def test_the_broker_file_check_imports_the_traces(tmp_path):
    saved = tmp_path / "WTF" / "Account" / "ACC1" / "SavedVariables"
    saved.mkdir(parents=True)
    (saved / "PriceBrokerForever.lua").write_bytes(SAVED)
    db_path = tmp_path / "history.db"
    HistoryDB(db_path).close()
    ownresults.check("", str(saved), db_path, "eu")
    db = HistoryDB(db_path)
    rows = db.conn.execute("SELECT source, ring, ev FROM ev_trace ORDER BY at").fetchall()
    assert rows == [("ACC1", "buyTrace", "mark"), ("ACC1", "buyTrace", "quote"),
                    ("ACC1", "eventTrace", "COMMODITY_PRICE_UPDATED")]
    # the same file checked again adds nothing
    db.close()
    ownresults.check("", str(saved), db_path, "eu")
    db = HistoryDB(db_path)
    assert db.conn.execute("SELECT COUNT(*) FROM ev_trace").fetchone()[0] == 3


def test_historical_results_are_seeded_once_and_never_upgraded(tmp_path):
    db = _db(tmp_path)
    assert migrations.version(db.conn) >= 27
    n = db.conn.execute("SELECT COUNT(*) FROM test_result_hist").fetchone()[0]
    assert n == len(testhistory.RESULTS)
    assert testhistory.seed(db.conn) == 0
    rows = testhistory.rows(db.conn)
    assert {r["provenance"] for r in rows} <= {"hand_recorded", "sv_copy_checked_by_claude"}
    assert all("no run id" in r["limits"] for r in rows)
    assert next(r for r in rows if r["test_id"] == "B-05")["result"] == "not_executed"


def test_validation_center_summary_reads_only_and_renders(tmp_path):
    db = _db(tmp_path)
    evidence.import_ring(db.conn, "ACC1", "eventTrace", _full(1000), "s1", now=1)
    db.conn.commit()
    changes = db.conn.total_changes
    s = validationcenter.summary(db.conn, "eu", now=2_000_000_000)
    assert db.conn.total_changes == changes
    assert s["evidence"]["rings"][0]["rows"] == 300
    assert any("before_first_import" in p for p in s["problems"])
    assert "B-05" in s["tests_needing_action"] and "B-15" not in s["tests_needing_action"]
    html = validationcenter.render_html(s)
    assert "never as one percentage" in html and "B-15" in html


def test_migration_27_seeds_an_existing_database_and_changes_no_row(tmp_path):
    from auction_forever import dbfiles
    path = tmp_path / "history.db"
    db = HistoryDB(path)
    db.conn.execute("DELETE FROM test_result_hist")
    evidence.import_ring(db.conn, "ACC1", "buyTrace", [_ev(1, 1.0, "mark")], "s", now=1)
    db.conn.execute("UPDATE meta SET value='26' WHERE key='schema_version'")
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
