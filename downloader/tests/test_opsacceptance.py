"""10G.4-A: the first-week report (opsacceptance.py, docs/audit/40).

Every state on fixtures: acknowledged, pending (and too long), a seq gap
(lost as detected) apart from one the addon counted (overflow), duplicates
and conflicts, unknown executions, aborted scans with and without a cause,
won mails kept apart from journal losses, the window, the criteria and the
guarantee that nothing is written."""

import json
import sqlite3
from collections import Counter

import pytest

from auction_forever import opsacceptance as ops
from auction_forever.history import HistoryDB
from test_decision_journal import INSTALL, SESSION, T0, exe, rec, run, saved

S2 = "6955d520-4-1b"          # a second session, loaded 2 h after T0
H = 3600
DAYS = 86400


def pbf(records, overflow=(), activated=T0 - 100):
    return saved(records, overflow, activated=activated).decode()


def data(acks: dict, gen=T0 + 600):
    rows = ", ".join(f'["{s}"] = "{r}"' for s, r in acks.items())
    return ("-- Written by the app\nPriceBrokerForever_AppData = {\n  formatVersion = 1,\n"
            f"  generatedAt = {gen},\n  journalAck = {{\n    [\"{INSTALL}\"] = {{ {rows} }},\n"
            "  },\n  tests = { plan = { \"T\\tTC-01\\t{ not a brace }\" } },\n}\n")


def scanner(scans=(), mails=()):
    def tbl(d):
        return "{ " + " ".join(f'["{k}"] = {json.dumps(v) if not isinstance(v, bool) else str(v).lower()},'
                               for k, v in d.items()) + " },"
    return ("AuctionForeverScannerDB = { [\"scans\"] = { " + " ".join(tbl(s) for s in scans)
            + " }, [\"mailResults\"] = { " + " ".join(tbl(m) for m in mails) + " } }")


def scan(at, status="complete", imported=True, reason=None):
    d = {"id": f"{at}-Horde", "status": status, "startedAt": at}
    if imported:
        d["rowsImported"] = True
    if reason:
        d["reason"] = reason
    return d


def mail(at, kind, imported=True):
    d = {"mailKey": f"{at}:{kind}|x|0|1|||", "signature": f"{kind}|x|0|1|||", "receivedAt": at}
    if imported:
        d["imported"] = True
    return d


def game(records, acks, overflow=(), since=None, until=None, afs=None, gen=T0 + 600):
    snap = ops.game_snapshot(pbf(records, overflow), afs, data(acks, gen))
    return ops.game_states(snap, since, until)


def test_every_record_acknowledged_is_not_pending_and_nothing_is_lost():
    g = game([rec(1), exe(2, 1, "confirmed", auction=7, method="single"), rec(3)], {SESSION: "1-3"})
    j = g["journal"]
    assert (j["made_in_ring"], j["acknowledged"], j["pending"], j["lost_detected"]) == (3, 3, 0, 0)
    assert j["sent"]["by_status"] == {"awaiting": 1, "confirmed": 1}
    assert j["by_kind"] == {"D1": 2, "E1": 1}


def test_a_record_not_acknowledged_is_pending_with_its_age():
    g = game([rec(1), rec(2, t=T0 - 5 * H)], {SESSION: "1"}, gen=T0 + 600)
    j = g["journal"]
    assert (j["acknowledged"], j["pending"], j["pending_over_limit"]) == (1, 1, 1)
    assert j["pending_oldest_h"] == pytest.approx(5.2, abs=0.1)
    assert j["lost_detected"] == 0


def test_a_missing_seq_is_lost_unless_the_addon_counted_it():
    g = game([rec(1), rec(3)], {SESSION: "1,3"})
    assert g["journal"]["lost_detected"] == 1
    assert g["journal"]["lost_detected_list"] == [{"session": SESSION, "seq": 2, "cause": "unknown"}]
    g = game([rec(1), rec(3)], {SESSION: "1,3"}, overflow=[f"{SESSION}|2|2|1|full"])
    assert g["journal"]["lost_detected"] == 0
    assert g["journal"]["gaps_explained_by_overflow"] == 1
    assert g["journal"]["lost_counted_by_addon"] == {"full": 1}


def test_an_acknowledged_record_released_from_the_ring_is_no_gap():
    g = game([rec(3)], {SESSION: "1-3"})
    assert g["journal"]["lost_detected"] == 0


def test_unsupported_captures_are_not_recorded_by_design_never_lost():
    g = game([rec(1)], {SESSION: "1"}, overflow=[f"{S2}|1|48|48|unsupported:DISENCHANT"])
    j = g["journal"]
    assert j["not_recorded_by_design"]["overflow_unsupported"] == {
        "lines": 1, "records": 48, "causes": {"unsupported:DISENCHANT": 1}}
    assert j["lost_counted_by_addon"] == {} and j["lost_detected"] == 0


def test_duplicates_and_conflicts_are_counted_apart():
    g = game([rec(1), rec(1)], {SESSION: "1"})
    assert (g["journal"]["duplicate_copies"], g["journal"]["duplicate_conflicts"]) == (1, 0)
    g = game([rec(1), rec(1, price=999)], {SESSION: "1"})
    assert (g["journal"]["duplicate_copies"], g["journal"]["duplicate_conflicts"]) == (0, 1)


def test_executions_follow_the_apps_rule_never_the_better_record():
    g = game([rec(1), exe(2, 1, "unknown", method="timeout"), rec(3),
              exe(4, 3, "confirmed", auction=9, method="single"),
              exe(5, 3, "unknown", method="timeout"), rec(6),
              exe(7, 6, "confirmed", auction=8, method="single")], {SESSION: "1-7"})
    s = g["journal"]["sent"]
    assert s["by_status"] == {"confirmed": 1, "unknown": 2}   # 3: confirmed + unknown disagree
    assert s["with_a_confirmed_record"] == 2
    assert g["journal"]["malformed"] == 0


def test_exec_class_matches_the_app_rule_cases():
    sale = [("confirmed", None, "ledger_exact")]
    assert ops.exec_class("VENDOR", "sent", sale) == "confirmed"
    assert ops.exec_class("VENDOR", "sent", sale + [("reversed", None, "buyback")]) == "reversed"
    assert ops.exec_class("POST", "sent", [("confirmed", 1, "single"), ("confirmed", 2, "same")]) \
        == "unknown"
    assert ops.exec_class("POST", "sent", [("confirmed", None, "spellcast")]) == "unknown"
    assert ops.exec_class("POST", "sent", []) == "awaiting"
    assert ops.exec_class("POST", "error:x", []) == "call_failed"


def test_the_game_side_status_equals_the_apps_after_an_import(db):
    recs = [rec(1), exe(2, 1, "unknown", method="timeout"), rec(3),
            exe(4, 3, "confirmed", auction=9, method="single"),
            exe(5, 3, "unknown", method="timeout"), rec(6),
            exe(7, 6, "confirmed", auction=8, method="single"), rec(8)]
    run(db, saved(recs), now=T0 + 60)
    from auction_forever import decisionjournal as dj
    app = Counter(dj.exec_status(db.conn, "eu", f"{INSTALL}:{SESSION}:{n}")[0]
                  for n in (1, 3, 6, 8))
    g = game(recs, {SESSION: "1-8"})
    assert g["journal"]["sent"]["by_status"] == dict(app)


def test_scans_and_mails_and_won_mails_are_apart_from_journal_losses():
    afs = scanner([scan(T0), scan(T0 + 10, imported=False),
                   scan(T0 + 20, "aborted", False, "The auction house was closed during the scan."),
                   scan(T0 + 30, "aborted", False)],
                  [mail(T0, "sold"), mail(T0 + 1, "expired", False), mail(T0 + 2, "won", False),
                   mail(T0 + 3, "won", False)])
    g = game([rec(1)], {SESSION: "1"}, afs=afs)
    assert g["scanner"]["states"] == {"complete_acknowledged": 1, "complete_pending": 1,
                                      "aborted": 2}
    assert g["scanner"]["unknown_by_cause"] == {
        "aborted: The auction house was closed during the scan.": 1,
        "aborted: no reason recorded": 1}
    assert g["mails"]["states"] == {"expired_pending": 1, "sold_acknowledged": 1,
                                    "won_not_imported_by_design": 2}
    assert g["journal"]["lost_detected"] == 0          # won mails are no journal loss
    c = ops.criteria(g, None, ops.instruments_since(None))
    assert c["C1"]["status"] == "not_evaluable"        # no database: never a pass
    assert c["C5"]["status"] == "fail"                 # an abort without a cause


def test_the_window_filters_records_and_sessions():
    recs = [rec(1), rec(1, session=S2, t=T0 + 2 * H)]
    g = game(recs, {SESSION: "1", S2: "1"}, since=T0 + H)
    assert (g["journal"]["made_in_ring"], g["journal"]["sessions"]) == (1, 1)
    g = game(recs, {SESSION: "1", S2: "1"}, until=T0 + H)
    assert (g["journal"]["made_in_ring"], g["journal"]["sessions"]) == (1, 1)


def test_criteria_without_a_database_say_what_is_missing():
    g = game([rec(1)], {SESSION: "1"})
    c = ops.criteria(g, None, ops.instruments_since(None))
    assert c["C3"]["status"] == c["C4"]["status"] == c["C6"]["status"] == "not_evaluable"
    assert c["C1"]["status"] == c["C2"]["status"] == "not_evaluable"
    assert c["C3"]["needs"] == ["app database copy",
                                "the game recording which journalAck it loaded (I-1)"]
    assert c["C7"]["status"] == "not_enough_data"
    assert c["C3"]["instruments_missing"] == ["journal_ack_loaded"]
    assert c["C4"]["instruments_missing"] == ["won_mail_import"]
    assert c["C1"]["instruments_missing"] == []
    assert all(v["status"] in ("pass", "fail", "not_evaluable", "not_enough_data")
               for v in c.values())


def test_a_deployed_instrument_is_no_longer_missing():
    inst = ops.instruments_since(None, {"build_id": T0})
    assert inst["build_id"] == {"what": ops.INSTRUMENTS_V2["build_id"][0], "since": T0,
                                "available": True}
    assert not inst["won_mail_import"]["available"]


def test_read_acks_reads_ranges_and_ignores_braces_in_strings():
    gen, acks = ops.read_acks(data({SESSION: "1-3,5", S2: "2"}))
    assert gen == T0 + 600
    assert acks == {INSTALL: {SESSION: {1, 2, 3, 5}, S2: {2}}}
    assert ops.read_acks("PriceBrokerForever_AppData = { generatedAt = 5 }") == (5, {})


def test_session_start_is_the_hex_time_of_the_load():
    assert ops.session_start(SESSION) == 0x6955b500
    assert ops.session_start("zz-1") is None


def test_a_file_that_does_not_read_is_refused_whole():
    with pytest.raises(ops.OpsError):
        ops.game_snapshot("PriceBrokerForeverDB = { [", None, None)


@pytest.fixture
def db(tmp_path):
    d = HistoryDB(tmp_path / "history.db")
    yield d
    d.close()


def test_database_side_states_and_criteria(db):
    recs = [rec(1), exe(2, 1, "confirmed", auction=7, method="single"), rec(4)]
    run(db, saved(recs), now=T0 + 60)
    out = ops.db_states(db.conn, "eu", None, None)
    assert out["journal_gaps"]["unknown_gap_keys"] == [f"{SESSION}:3"]
    assert out["executions"]["by_status"] == {"confirmed": 1, "awaiting": 1}
    assert out["own_auction_without_post"]["without_post"] == 0
    assert out["sale_without_post"] == {"available": True, "denominator": "sold mails of the"
                                        " window", "n": 0, "unpaired": 0, "not_reconciled": 0}
    g = game(recs, {SESSION: "1,2,4"})
    acks = {INSTALL: {SESSION: {1, 2, 4}}}
    c = ops.criteria(g, out, ops.instruments_since(None), acks)
    assert c["C1"]["status"] == "fail"       # seq 3: once, though both sides see it
    assert c["C1"]["value"]["journal_lost_detected"] == 1
    assert c["C3"]["status"] == "not_evaluable" and c["C4"]["status"] == "not_evaluable"
    dep = ops.instruments_since(None, {"journal_ack_loaded": T0, "won_mail_import": T0})
    c = ops.criteria(g, out, dep, acks)
    assert c["C3"]["status"] == "pass"
    assert c["C3"]["value"]["imported_within_24h"] == 1.0
    assert c["C4"]["status"] == "not_enough_data"   # no own auction, no sold mail
    c = ops.criteria(g, out, dep, {INSTALL: {SESSION: {1}}})
    assert c["C3"]["status"] == "pass"   # imported T0+60, Data.lua T0+600: not 3 h yet
    late = ops.criteria({**g, "data_generated_at": T0 + 5 * H}, out, dep, {INSTALL: {SESSION: {1}}})
    assert late["C3"]["status"] == "fail"
    assert late["C3"]["value"]["imported_not_acknowledged_after_3h"] == 2


def test_an_empty_window_is_never_a_pass(db):
    run(db, saved([rec(1)]), now=T0 + 60)
    afs = scanner([scan(T0)])
    r = ops.report(pbf([rec(1)]), afs, data({SESSION: "1"}), db.conn, since=T0 + 10 * DAYS,
                   until=T0 + 11 * DAYS)
    assert {k: v["status"] for k, v in r["criteria"].items()} == {
        "C1": "not_enough_data", "C2": "not_enough_data", "C3": "not_evaluable",
        "C4": "not_evaluable", "C5": "not_enough_data", "C6": "not_evaluable",
        "C7": "not_enough_data"}


def test_other_accounts_acknowledgements_are_not_this_files_gaps():
    other = ("-- x\nPriceBrokerForever_AppData = {\n  generatedAt = 1,\n  journalAck = {\n"
             f'    ["{INSTALL}"] = {{ ["{SESSION}"] = "1" }},\n'
             f'    ["ffffffffffff"] = {{ ["{SESSION}"] = "1,5" }},\n  }},\n}}\n')
    snap = ops.game_snapshot(pbf([rec(1)]), None, other)
    g = ops.game_states(snap)
    assert g["journal"]["lost_detected"] == 0 and g["journal"]["installs"] == [INSTALL]


def test_folded_overflow_makes_c1_not_evaluable_never_lost_for_sure(db):
    g = game([rec(1), rec(3)], {SESSION: "1,3"}, overflow=["*|0|0|7|folded"])
    assert g["journal"]["overflow_window_unknown"] == {"folded_records": 7, "unreadable_lines": 0}
    run(db, saved([rec(1), rec(3)]), now=T0 + 60)
    c = ops.criteria(g, ops.db_states(db.conn, "eu", None, None), ops.instruments_since(None))
    assert c["C1"]["status"] == "not_evaluable"
    assert any("folded" in n for n in c["C1"]["needs"])


def test_tev_gaps_are_read_from_the_app(db):
    db.conn.executemany(
        "INSERT INTO tc_event (install, session, seq, run_id, kind, at, payload, values_json,"
        " flags_json, raw_sha256, chash, file_sha256, imported_at) VALUES"
        " (?, ?, ?, '', 'ev', ?, '', '[]', '{}', 'x', 'x', 'x', ?)",
        [(INSTALL, SESSION, 1, T0, T0), (INSTALL, SESSION, 3, T0, T0)])
    out = ops.db_states(db.conn, "eu", None, None)
    assert out["tev_gaps"]["missing"] == {f"{INSTALL}:{SESSION}": [2]}
    assert out["tev_stage7"]["available"] is True


def test_an_own_auction_without_a_post_is_listed(db):
    c = db.conn
    c.execute("INSERT INTO my_posts (region, character, posted_at, item_id, quantity,"
              " unit_price, imported_at) VALUES ('eu', 'Tester', ?, 2589, 5, 1000, ?)",
              (T0 - 100, T0))
    c.execute("INSERT INTO addon_scans (scan_id, region, started_at, status) VALUES"
              " ('s1', 'eu', ?, 'complete')", (T0,))
    c.executemany("INSERT INTO addon_auctions (scan_id, row_no, item_id, quantity, unit_price,"
                  " seller) VALUES ('s1', ?, ?, ?, ?, ?)",
                  [(1, 2589, 5, 1000, "Tester"), (2, 2589, 5, 900, "Tester"),
                   (3, 2589, 5, 800, "Someone")])
    out = ops.db_states(c, "eu", None, None)
    assert out["own_auction_without_post"]["without_post"] == 1   # row 2 only


def test_missing_tables_are_reported_never_zero():
    conn = sqlite3.connect(":memory:")
    out = ops.db_states(conn, "eu", None, None)
    assert all(v == {"available": False, "why": v["why"]} for v in out.values())
    g = game([rec(1)], {SESSION: "1"})
    assert ops.criteria(g, out, ops.instruments_since(None))["C4"]["status"] == "not_evaluable"


def test_the_report_writes_nothing_and_never_accepts(db, tmp_path):
    run(db, saved([rec(1)]), now=T0 + 60)
    db.conn.commit()
    before = db.conn.total_changes
    text = pbf([rec(1)])
    r = ops.report(text, scanner([scan(T0)]), data({SESSION: "1"}), db.conn, since=None,
                   now=T0 + 700)
    assert db.conn.total_changes == before
    dumped = json.dumps(r, default=str)
    assert '"accepted"' not in dumped and "operationally accepted" not in dumped
    assert r["header"]["inputs"]["price_broker_sha256"] == ops.sha256_text(text)
    again = ops.report(text, scanner([scan(T0)]), data({SESSION: "1"}), db.conn, since=None,
                       now=T0 + 999)
    assert again["header"]["report_sha256"] == r["header"]["report_sha256"]
    other = ops.report(text, scanner([scan(T0)]), data({SESSION: "1"}), db.conn,
                       since=T0 + 10 * DAYS, now=T0 + 700)
    assert other["header"]["report_sha256"] != r["header"]["report_sha256"]   # the window
    assert "First week of real use" in ops.render_html(r)


def test_baseline_ends_at_the_publication_and_the_cli(tmp_path):
    p, a, d = tmp_path / "pbf.lua", tmp_path / "afs.lua", tmp_path / "data.lua"
    p.write_text(pbf([rec(1), exe(2, 1, "confirmed", auction=7, method="single")]))
    a.write_text(scanner([scan(T0), scan(T0 + 1, "aborted", False, "closed")],
                         [mail(T0, "won", False)]))
    d.write_text(data({SESSION: "1-2"}))
    out = tmp_path / "b.json"
    assert ops.main(["--pbf", str(p), "--scanner", str(a), "--data", str(d), "--baseline",
                     "--out", str(out)]) == 0
    b = json.loads(out.read_text())["baseline"]
    b.pop("criteria_note")
    assert b == {"cutoff": ops.BASELINE_CUTOFF, "journal_records_in_ring": 2,
                 "journal_records_acknowledged": 2, "sent": 1,
                 "sent_by_status": {"confirmed": 1}, "sent_with_a_confirmed_record": 1,
                 "scans_complete_acknowledged": 1, "scans_aborted": 1, "won_mails_pending": 1}
    assert ops.main(["--pbf", str(tmp_path / "missing.lua"), "--out", str(out)]) == 2
    assert ops.main(["--pbf", str(p), "--out", str(p)]) == 2                 # overwrite
    assert ops.main(["--pbf", str(p), "--baseline", "--until", "5", "--out", str(out)]) == 2
    assert ops.main(["--pbf", str(p), "--db", str(tmp_path / "none.db"), "--out", str(out)]) == 2
    assert ops.main(["--pbf", str(p), "--out", str(out)]) == 0
    w = json.loads(out.read_text())["header"]["window"]
    assert w == {"since": ops.BASELINE_CUTOFF, "until": ops.BASELINE_CUTOFF + 7 * DAYS}


def test_the_sync_and_health_card_reads_the_files_next_to_each_other(db, tmp_path):
    saved_dir = tmp_path / "SavedVariables"
    saved_dir.mkdir()
    (saved_dir / "PriceBrokerForever.lua").write_text(pbf([rec(1, t=ops.BASELINE_CUTOFF + 10)]))
    (saved_dir / "AuctionForeverScanner.lua").write_text(scanner([scan(ops.BASELINE_CUTOFF + 5)]))
    bad = tmp_path / "other" / "PriceBrokerForever.lua"
    bad.parent.mkdir()
    bad.write_text("PriceBrokerForeverDB = { [")
    d = tmp_path / "Data.lua"
    d.write_text(data({SESSION: "1"}))
    r = ops.week_card(db.conn, "eu", [saved_dir / "PriceBrokerForever.lua", bad], d,
                      now=ops.BASELINE_CUTOFF + 100)
    assert r[0]["header"]["window"] == {"since": ops.BASELINE_CUTOFF,
                                        "until": ops.BASELINE_CUTOFF + 100}
    assert r[0]["game"]["scanner"]["n"] == 1 and r[0]["game"]["journal"]["made_in_ring"] == 1
    assert "does not read" in r[1]["error"]                    # shown, never raised
    assert ops.week_card(db.conn, "eu", [], None) == [{"error": "no Price Broker saved file found"}]
    html = ops.render_html(r)
    assert "Not available" in html and "First week of real use" in html


def test_input_hashes_are_of_the_file_bytes_even_with_crlf(tmp_path):
    import hashlib
    p = tmp_path / "pbf.lua"
    p.write_bytes(pbf([rec(1)]).replace("\n", "\r\n").encode() + b"\r\n")
    assert ops.sha256_text(ops._read(str(p))) == hashlib.sha256(p.read_bytes()).hexdigest()


def test_the_cli_reads_a_real_three_file_database_and_a_backup(tmp_path):
    import shutil
    folder = tmp_path / "data"
    folder.mkdir()
    d = HistoryDB(folder / "history.db")
    run(d, saved([rec(1), rec(3)]), now=T0 + 60)
    d.conn.commit()
    d.close()
    parts = sorted(p.name for p in folder.glob("*.db"))
    assert "addon.db" in parts
    p, out = tmp_path / "pbf.lua", tmp_path / "w.json"
    p.write_text(pbf([rec(1), rec(3)]))
    args = ["--pbf", str(p), "--since", str(T0 - H), "--until", str(T0 + DAYS), "--out", str(out)]
    assert ops.main(args + ["--db", str(folder / "history.db")]) == 0
    app = json.loads(out.read_text())["app"]
    assert app["journal_gaps"]["unknown_gap_keys"] == [f"{SESSION}:2"]
    assert all(v["available"] for v in app.values())
    bk = tmp_path / "backup"
    bk.mkdir()
    for f in parts:
        shutil.copy(folder / f, bk / f.replace(".db", "-20261225-071500.db"))
    assert ops.main(args + ["--db", str(bk / "history-20261225-071500.db")]) == 0
    assert json.loads(out.read_text())["app"]["journal_gaps"]["available"] is True
    (bk / "addon-20261225-071500.db").unlink()
    assert ops.main(args + ["--db", str(bk / "history-20261225-071500.db")]) == 2


def test_the_database_side_is_this_files_installs_only(db):
    other = "ffffffffffff"
    run(db, saved([rec(1, install=other), rec(3, install=other)], install=other), now=T0 + 60)
    run(db, saved([rec(1)]), now=T0 + 60)
    mine = ops.db_states(db.conn, "eu", None, None, {INSTALL})
    assert mine["journal_gaps"]["unknown_gap_keys"] == []
    assert mine["journal_records"]["decisions"] == 1
    every = ops.db_states(db.conn, "eu", None, None)
    assert every["journal_gaps"]["unknown_gap_keys"] == [f"{SESSION}:2"]   # the other install


def test_c3_needs_its_own_tables():
    g = game([rec(1)], {SESSION: "1"})
    db = {"journal_gaps": {"available": True, "unknown_gap_keys": []},
          "journal_records": {"available": False, "why": "no such table"},
          "tev_stage7": {"available": False, "why": "no such table"}}
    dep = ops.instruments_since(None, {"journal_ack_loaded": T0, "won_mail_import": T0})
    c = ops.criteria(g, db, dep)
    assert c["C3"]["status"] == "not_evaluable"
    assert c["C3"]["value"]["imported_within_24h"] is None
    assert "app table for journal_records" in c["C3"]["needs"]


def test_a_malformed_ack_is_skipped_or_refused_never_a_traceback(tmp_path):
    p, d, out = tmp_path / "pbf.lua", tmp_path / "data.lua", tmp_path / "o.json"
    p.write_text(pbf([rec(1)]))
    d.write_text("PriceBrokerForever_AppData = {\n  journalAck = {\n    [\"x\"] = { [\"s\"] = \"a-b\" },\n  },\n}\n")
    assert ops.main(["--pbf", str(p), "--data", str(d), "--out", str(out)]) == 0   # skipped
    d.write_text("PriceBrokerForever_AppData = {\n  journalAck = {\n    [\"x\"] = { [\"s\"] = \"1-99999999999999999999999\" },\n  },\n}\n")
    assert ops.main(["--pbf", str(p), "--data", str(d), "--out", str(out)]) == 2   # refused


# ---- layout 3: the day-7 reading with the 10G.4-B sources (report 40 §9) -------------------
WEEK = (T0 - 1 * H, T0 + 7 * DAYS - 1 * H)    # a 168 h window around the fixtures


def load(at, gen, state, session=SESSION, acked=0, build="82355c1", version="2.12.0"):
    """One ack-load line as Journal.Start writes it (PR 146)."""
    return f"L|{session}|{at}|{gen}|{acked}|{acked}|{acked + 1}|1|{version}|{build}|{state}"


def pbf3(records, loads=(), activated=T0 - 100):
    text = pbf(records, activated=activated)
    lines = ", ".join(json.dumps(x) for x in loads)
    return text.replace('["ring"]', f'["ackLoads"] = {{ {lines} }}, ["ring"]', 1)


def week(db, pb_text, afs=None, acks=None, gen=T0 + 600):
    return ops.report(pb_text, afs, data(acks or {}, gen), db.conn, "eu", WEEK[0], WEEK[1],
                      now=T0 + 9 * DAYS)


def test_the_baseline_layout_is_frozen_and_the_week_is_layout_3(db):
    text = pbf([rec(1)])
    base = ops.report(text, None, data({SESSION: "1"}), since=None, until=T0 + 10, layout=2)
    assert base["header"]["report_version"] == ops.BASELINE_REPORT_VERSION == "10g4a-2"
    assert "coverage" not in base and base["detectors"] is ops.DETECTORS_V2
    assert base["game"]["journal"]["ack_loaded_by_game"] == "not observable (I-1, 10G.4-B)"
    assert base["instruments"]["won_mail_import"]["since"] is None
    r = ops.report(text, None, data({SESSION: "1"}), since=None, until=T0 + 10)
    assert r["header"]["report_version"] == ops.REPORT_VERSION == "10g4a-3"
    assert set(r["coverage"]) == {"journal_ack_loaded", "build_id", "won_mail_import", "window"}


def test_c3_without_ack_load_lines_is_not_evaluable_never_declared(db):
    run(db, saved([rec(1)]), now=T0 + 60)
    r = week(db, pbf3([rec(1)]), acks={SESSION: "1"})
    assert r["coverage"]["journal_ack_loaded"]["available"] is False
    assert r["coverage"]["journal_ack_loaded"]["uncovered_hours"] == 168.0
    assert r["criteria"]["C3"]["status"] == "not_evaluable"
    assert any("ack-load lines" in n for n in r["criteria"]["C3"]["needs"])
    assert "deployed" not in ops.report.__code__.co_varnames   # no declaration can stand in


def test_c3_is_read_from_the_first_ack_load_line_with_stage7(db):
    # load 1 (before the record) starts the coverage; load 2 reads app data made
    # after the import and applies it; the record has left the ring
    loads = [load(T0 - 10, T0 - 600, "no_ack"), load(T0 + 700, T0 + 600, "applied", acked=1)]
    run(db, saved([rec(1)]), now=T0 + 60)
    r = week(db, pbf3([], loads), acks={SESSION: "1"})
    cov = r["coverage"]
    inst = cov["journal_ack_loaded"]["by_install"][INSTALL]
    assert (inst["covered_from"], inst["covered_until"]) == (T0 - 10, T0 + 700)
    assert inst["uncovered_hours"] == round(168 - 710 / 3600, 2)    # first to newest line
    assert cov["build_id"]["available"] and cov["build_id"]["first_at"] == T0 - 10
    assert set(cov["build_id"]["price_broker"]) == {"2.12.0 build 82355c1"}
    c3 = r["criteria"]["C3"]
    assert c3["status"] == "pass", c3
    assert c3["value"]["journal_stage7"] == {"established": 1}
    assert c3["scope"]["partial"] and c3["scope"]["label"].startswith("on 0.2 h of 168 h")
    assert "pass (the journal records on 0.2 h of 168 h)" in ops.render_html(r)
    assert r["game"]["journal"]["ack_loaded_by_game"]["by_state"] == {"applied": 1,
                                                                       "no_ack": 1}


def test_stage7_fails_when_the_load_after_the_import_did_not_apply(db):
    run(db, saved([rec(1)]), now=T0 + 60)
    loads = [load(T0 - 10, T0 - 600, "no_ack"), load(T0 + 700, T0 + 600, "no_match")]
    r = week(db, pbf3([], loads), acks={SESSION: "1"})
    assert r["criteria"]["C3"]["status"] == "fail"
    assert r["criteria"]["C3"]["value"]["journal_stage7"] == {"not_established: no_match": 1}
    # applied while the record is still in the ring: the addon keeps acknowledged
    # records a while (KEEP_ACKED), so that is no failure (review of PR 147, P0-1)
    loads = [load(T0 - 10, T0 - 600, "no_ack"), load(T0 + 700, T0 + 600, "applied", acked=1)]
    r = week(db, pbf3([rec(1)], loads), acks={SESSION: "1"})
    assert r["criteria"]["C3"]["value"]["journal_stage7"] == {"established": 1}
    assert r["criteria"]["C3"]["status"] == "pass"


def test_a_record_waiting_for_the_next_load_is_reported_never_a_pass(db):
    run(db, saved([rec(1)]), now=T0 + 60)
    loads = [load(T0 - 10, T0 - 600, "no_ack"), load(T0 + 30, T0 - 600, "no_ack")]
    r = week(db, pbf3([rec(1)], loads), acks={SESSION: "1"})
    assert r["criteria"]["C3"]["value"]["journal_stage7"] == {"awaiting_a_load": 1}
    assert r["criteria"]["C3"]["status"] == "not_enough_data"   # no stage 7 established
    # a load 4 h after the import that still read older app data: the receipt is late
    loads.append(load(T0 + 4 * H, T0 - 600, "no_ack"))
    r = week(db, pbf3([rec(1)], loads), acks={SESSION: "1"})
    assert r["criteria"]["C3"]["status"] == "fail"
    assert list(r["criteria"]["C3"]["value"]["journal_stage7"]) == [
        "not_established: a load 3 h after the import read older or no app data"]


def test_records_outside_the_first_and_newest_lines_are_left_out_and_said(db):
    run(db, saved([rec(1)]), now=T0 + 60)
    first = T0 + 2 * H        # the only load with PR 146, two hours after the record
    r = week(db, pbf3([], [load(first, T0 + 600, "applied", acked=1)]), acks={SESSION: "1"})
    c3 = r["criteria"]["C3"]
    assert c3["value"]["coverage"]["records_outside_coverage"] == 1
    assert c3["value"]["coverage"]["uncovered_hours"] == 168.0     # one line: 0 h covered
    assert c3["status"] == "not_enough_data"                       # nothing covered to read


def test_the_apps_kept_lines_count_once_with_the_game_files(db):
    loads = [load(T0 - 10, T0 - 600, "no_ack"), load(T0 + 700, T0 + 600, "applied", acked=1)]
    run(db, pbf3([rec(1)], loads).encode(), now=T0 + 60)      # the app keeps them (meta)
    r = week(db, pbf3([], loads), acks={SESSION: "1"})
    assert r["coverage"]["journal_ack_loaded"]["lines"] == 2
    assert r["app"]["ack_loads"]["lines"] == 2


def won_row(conn, at, state="linked", reason="one_purchase", key=None, imported=None):
    conn.execute("INSERT INTO my_won_mails (region, character, mail_key, received_at,"
                 " quantity, gross, unit_price, source_sha256, source_path, imported_at,"
                 " link_state, link_reason) VALUES ('eu', 'Tester', ?, ?, 1, 100, 100, 'x',"
                 " 'p', ?, ?, ?)", (key or f"{at}:won|x|0|1|||", at, imported or at + 60,
                                    state, reason))


def won_mail(at, imported, read_at):
    d = mail(at, "won", imported)
    d.update({"character": "Tester", "recordedAt": read_at})
    return d


def test_c4_without_won_mails_stored_is_not_evaluable(db):
    db.conn.execute("DROP TABLE my_won_mails")
    r = week(db, pbf3([rec(1)]))
    c4 = r["criteria"]["C4"]
    assert c4["status"] == "not_evaluable"
    assert "won mails stored by the app (PR 144, migration 31)" in c4["needs"]
    assert r["coverage"]["won_mail_import"]["uncovered_hours"] == 168.0


def test_c4_reads_the_won_mails_up_to_the_newest_import(db):
    c = db.conn
    c.execute("INSERT OR REPLACE INTO meta VALUES ('won_mails_recovered', ?)", (str(T0),))
    won_row(c, T0 + 1 * H, imported=T0 + 3 * DAYS)               # linked
    won_row(c, T0 + 2 * H, "unlinked", "no_purchase", imported=T0 + 3 * DAYS)
    afs = scanner([], [won_mail(T0 + 1 * H, True, T0 + 1 * H),
                       won_mail(T0 + 2 * H, True, T0 + 2 * H),
                       won_mail(T0 + 4 * DAYS, False, T0 + 4 * DAYS)])   # read after it
    r = week(db, pbf3([rec(1)]), afs)
    won = r["coverage"]["won_mail_import"]
    assert won["available"] and won["first_at"] == T0
    assert won["covered_until"] == T0 + 3 * DAYS
    assert won["uncovered_hours"] == 168 - 73.0                  # 3 days + 1 h covered
    c4 = r["criteria"]["C4"]["value"]
    assert c4["won_mails_covered"] == 2 and c4["won_mails_linked"] == 1
    assert c4["won_mails_unlinked_by_reason"] == {"no_purchase": 1}
    assert c4["won_mails_in_scanner_file"] == {"stored": 2}     # the 3rd is after coverage
    assert r["criteria"]["C4"]["status"] == "fail"               # counted until explained
    assert "not accredited" in c4["unlinked_reading"]
    assert r["game"]["mails"]["states"].get("won_pending") == 1   # no longer "by design"


def test_a_won_mail_not_stored_while_a_later_one_was_is_a_capture_loss(db):
    c = db.conn
    won_row(c, T0 + 5 * H, imported=T0 + 3 * DAYS)
    other = won_mail(T0 + 2 * H, False, T0 + 2 * H)
    other["region"] = "us"                                   # another region: not this one's
    afs = scanner([], [won_mail(T0 + 1 * H, False, T0 + 1 * H), other,
                       won_mail(T0 + 5 * H, True, T0 + 5 * H)])
    r = week(db, pbf3([rec(1)]), afs)
    c4 = r["criteria"]["C4"]
    assert c4["value"]["won_mails_in_scanner_file"] == {
        "not_stored_although_a_later_one_was": 1, "stored": 1}
    assert c4["status"] == "fail"
    # read after the newest stored one: waiting, never a loss (review of PR 147, P1-4)
    afs2 = scanner([], [won_mail(T0 + 5 * H, True, T0 + 5 * H),
                        won_mail(T0 + 6 * H, False, T0 + 6 * H)])
    assert week(db, pbf3([rec(1)]), afs2)["criteria"]["C4"]["value"][
        "won_mails_in_scanner_file"] == {"awaiting_import": 1, "stored": 1}
    # a second read kept apart by the app is no loss (P1-3)
    c.execute("INSERT INTO my_mail_skipped (region, character, mail_key, imported_at) VALUES"
              " ('eu', 'Tester', ?, ?)", (f"{T0 + 1 * H}:won|x|0|1|||", T0))
    r = week(db, pbf3([rec(1)]), afs)
    assert r["criteria"]["C4"]["value"]["won_mails_in_scanner_file"] == {
        "second_read_kept_apart": 1, "stored": 1}
    assert r["criteria"]["C4"]["status"] == "pass"
    assert r["criteria"]["C4"]["scope"]["applies_to"] == "the purchases"


def test_the_week_report_is_reproducible_and_the_card_shows_coverage(db):
    run(db, saved([rec(1)]), now=T0 + 60)
    a = week(db, pbf3([], [load(T0 - 10, T0 - 600, "no_ack")]), acks={SESSION: "1"})
    b = ops.report(pbf3([], [load(T0 - 10, T0 - 600, "no_ack")]), None,
                   data({SESSION: "1"}), db.conn, "eu", WEEK[0], WEEK[1], now=T0 + 99 * DAYS)
    assert a["header"]["report_sha256"] == b["header"]["report_sha256"]
    html = ops.render_html(a)
    assert "Coverage of the 10G.4-B sources" in html and "won mails" in html.lower()


def test_a_failing_c3_stays_a_failure_while_its_stage7_waits(db):
    # second review of PR 147, P1-A: imported, still not acknowledged by a Data.lua
    # made 5 h later, stage 7 only awaiting: a failure, never "not enough data"
    run(db, saved([rec(1)]), now=T0 + 60)
    loads = [load(T0 - 10, T0 - 600, "no_ack"), load(T0 + 30, T0 - 600, "no_ack")]
    r = week(db, pbf3([rec(1)], loads), acks={}, gen=T0 + 5 * H)
    c3 = r["criteria"]["C3"]
    assert c3["value"]["journal_stage7"] == {"awaiting_a_load": 1}
    assert c3["value"]["imported_not_acknowledged_after_3h"] == 1
    assert c3["status"] == "fail"


def test_scanner_stubs_and_mails_without_a_key_are_never_a_loss(db):
    # the Scanner trims an acknowledged mail to a stub (Imported.lua STUB_FIELDS: no
    # recordedAt): its receivedAt stands in for the read time, which can only miss a loss
    c = db.conn
    won_row(c, T0 + 5 * H, imported=T0 + 3 * DAYS)
    stub = {"mailKey": f"{T0 + 5 * H}:won|x|0|1|||", "signature": "won|x|0|1|||",
            "receivedAt": T0 + 5 * H, "character": "Tester", "imported": True}
    nokey = {"signature": "won|x|0|1|||", "receivedAt": T0 + 2 * H, "recordedAt": T0 + 2 * H}
    r = week(db, pbf3([rec(1)]), scanner([], [stub, nokey]))
    assert r["criteria"]["C4"]["value"]["won_mails_in_scanner_file"] == {
        "stored": 1, "without_key_or_character": 1}


def test_c4_never_passes_without_a_stored_won_mail_in_the_covered_part(db):
    # third review of PR 147, P1-C: a recovery mark alone, no stored won mail, a won
    # mail of the window waiting: never a pass
    c = db.conn
    c.execute("INSERT OR REPLACE INTO meta VALUES ('won_mails_recovered', ?)", (str(T0),))
    r = week(db, pbf3([rec(1)]), scanner([], [won_mail(T0 + 1 * H, False, T0 + 1 * H)]))
    c4 = r["criteria"]["C4"]
    assert c4["value"]["won_mails_covered"] == 0
    assert c4["value"]["won_mails_in_scanner_file"] == {}      # after the covered part (T0)
    assert c4["status"] == "not_enough_data"


def test_c3_with_nothing_imported_but_a_pending_record_too_long_is_a_failure(db):
    # third review P2-1: denominator 0 is no excuse for a record pending over 3 h
    loads = [load(T0 - 10, T0 - 600, "no_ack"), load(T0 + 30, T0 - 600, "no_ack")]
    r = week(db, pbf3([rec(1)], loads), acks={}, gen=T0 + 5 * H)
    c3 = r["criteria"]["C3"]
    assert c3["value"]["denominator"] == 0 and c3["value"]["pending_over_limit_in_game"] == 1
    assert c3["status"] == "fail"
