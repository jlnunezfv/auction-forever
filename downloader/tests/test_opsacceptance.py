"""10G.4-A: the first-week report (opsacceptance.py, docs/audit/40).

Every state on fixtures: acknowledged, pending (and too long), a seq gap
(lost as detected) apart from one the addon counted (overflow), duplicates
and conflicts, unknown executions, aborted scans with and without a cause,
won mails kept apart from journal losses, the window, the criteria and the
guarantee that nothing is written."""

import json
import sqlite3

import pytest

from auction_forever import opsacceptance as ops
from auction_forever.history import HistoryDB
from test_decision_journal import INSTALL, SESSION, T0, exe, rec, run, saved

S2 = "6955d520-4-1b"          # a second session, loaded 2 h after T0
H = 3600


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
    assert j["sent"]["by_evidence"] == {"confirmed": 1, "awaiting_evidence": 1}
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


def test_unknown_executions_keep_their_class_and_a_reversal_is_reported():
    g = game([rec(1), exe(2, 1, "unknown", method="timeout"), rec(3),
              exe(4, 3, "confirmed", auction=9, method="single"),
              exe(5, 3, "reversed", method="buyback").replace("E1|", "E2|", 1)],
             {SESSION: "1-5"})
    s = g["journal"]["sent"]
    assert s["by_evidence"] == {"unknown": 1, "confirmed": 1}
    assert s["confirmed_with_other_records"] == {"reversed": 1}
    assert g["journal"]["malformed"] == 0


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
    assert c["C1"]["status"] == "pass"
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
    assert c["C3"]["needs"] == ["app database copy"]
    assert c["C7"]["status"] == "not_enough_data"
    assert set(c["C1"]["instruments_missing"]) == {"won_mail_import", "build_id",
                                                   "journal_ack_loaded"}
    assert all(v["status"] in ("pass", "fail", "not_evaluable", "not_enough_data")
               for v in c.values())


def test_a_deployed_instrument_is_no_longer_missing():
    inst = ops.instruments_since(None, {"build_id": T0})
    assert inst["build_id"] == {"what": ops.INSTRUMENTS["build_id"][0], "since": T0,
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
    run(db, saved([rec(1), exe(2, 1, "confirmed", auction=7, method="single"), rec(4)]),
        now=T0 + 60)
    out = ops.db_states(db.conn, "eu", None, None)
    assert out["journal_gaps"]["unresolved_by_cause"]["unknown"]["gaps"] == 1
    assert out["journal_timeliness"]["n"] == 3 and out["journal_timeliness"]["within_limit"] == 3
    assert out["executions"]["by_status"] == {"confirmed": 1, "awaiting": 1}
    assert out["own_auction_without_post"]["without_post"] == 0
    assert out["sale_without_post"]["n"] == 0
    g = game([rec(1), exe(2, 1, "confirmed", auction=7, method="single"), rec(4)],
             {SESSION: "1,2,4"})
    c = ops.criteria(g, out, ops.instruments_since(None))
    assert c["C1"]["status"] == "fail"       # the app's unknown gap (seq 3) counts
    assert c["C3"]["status"] == "pass" and c["C4"]["status"] == "pass"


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
    assert b == {"cutoff": ops.BASELINE_CUTOFF, "journal_records_in_ring": 2,
                 "journal_records_acknowledged": 2, "sent_with_confirmed_execution": 1,
                 "sent": 1, "scans_complete_acknowledged": 1, "scans_aborted": 1,
                 "won_mails_pending": 1}
    assert ops.main(["--pbf", str(tmp_path / "missing.lua"), "--out", str(out)]) == 2


def test_the_sync_and_health_card_reads_the_files_next_to_each_other(db, tmp_path):
    saved_dir = tmp_path / "SavedVariables"
    saved_dir.mkdir()
    (saved_dir / "PriceBrokerForever.lua").write_text(pbf([rec(1, t=ops.BASELINE_CUTOFF + 10)]))
    (saved_dir / "AuctionForeverScanner.lua").write_text(scanner([scan(ops.BASELINE_CUTOFF + 5)]))
    d = tmp_path / "Data.lua"
    d.write_text(data({SESSION: "1"}))
    r = ops.week_card(db.conn, "eu", [saved_dir / "PriceBrokerForever.lua"], d,
                      now=ops.BASELINE_CUTOFF + 100)
    assert r["header"]["window"] == {"since": ops.BASELINE_CUTOFF,
                                     "until": ops.BASELINE_CUTOFF + 100}
    assert r["game"]["scanner"]["n"] == 1 and r["game"]["journal"]["made_in_ring"] == 1
    assert ops.week_card(db.conn, "eu", [], None) == {
        "error": "no Price Broker saved file found"}
    assert "Not available" in ops.render_html({"error": "x"})


def test_input_hashes_are_of_the_file_bytes_even_with_crlf(tmp_path):
    import hashlib
    p = tmp_path / "pbf.lua"
    p.write_bytes(pbf([rec(1)]).replace("\n", "\r\n").encode() + b"\r\n")
    assert ops.sha256_text(ops._read(str(p))) == hashlib.sha256(p.read_bytes()).hexdigest()
