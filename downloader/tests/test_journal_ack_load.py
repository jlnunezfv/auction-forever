"""10G.4-B (I-1, docs/audit/43): the game's ack-load lines (dj.ackLoads) make
stage 7 of the journal observable: which Data.lua's acknowledgement a load
applied and how many records it released. Kept in meta; never a record."""

from auction_forever import decisionjournal as dj
from auction_forever import synchealth
from auction_forever.history import HistoryDB

INSTALL = "ab12cd34ef01"
T0 = 1767225600


def line(session, at, gen, acked=2, released=2, before=5, after=3, build="abc1234",
         state=None):
    state = state or ("no_data" if not gen else "applied" if acked else "no_match")
    return f"L|{session}|{at}|{gen}|{acked}|{released}|{before}|{after}|2.12.0|{build}|{state}"


def test_parse_and_bad_lines():
    assert dj.parse_ack_load(line("s1", T0, T0 - 60)) == {
        "session": "s1", "at": T0, "generated_at": T0 - 60, "acked": 2, "released": 2,
        "ring_before": 5, "ring_after": 3, "version": "2.12.0", "build": "abc1234",
        "state": "applied"}
    for bad in ("", "L|s1|x|1|1|1|1|1|v|b|applied", "E1|...", 7, "L|s1|1|1|1|1|1|1|v|b",
                "L|s1|1|1|1|1|1|1|v|b|maybe"):
        assert dj.parse_ack_load(bad) is None


def test_import_keeps_lines_once_and_changes_no_record(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    raw = {"dj": {"install": INSTALL, "ring": [],
                  "ackLoads": [line("s1", T0, 0, 0, 0, 0, 0), line("s2", T0 + 60, T0 - 60),
                               "garbage"]}}
    rep = dj.import_journal(db.conn, raw, "eu", now=T0 + 120)
    assert rep.ack_loads == 2 and rep.new == 0 and rep.records == 0
    again = dj.import_journal(db.conn, raw, "eu", now=T0 + 180)
    assert again.ack_loads == 0
    raw["dj"]["ackLoads"].append(line("s3", T0 + 600, T0 + 500, build="dev"))
    assert dj.import_journal(db.conn, raw, "eu", now=T0 + 700).ack_loads == 1
    kept = dj.ack_loads(db.conn, "eu")[INSTALL]
    assert [k["session"] for k in kept] == ["s1", "s2", "s3"]
    assert db.conn.execute("SELECT COUNT(*) FROM dj_decision").fetchone()[0] == 0
    state = synchealth.journal_state(db.conn, "eu")
    assert state["ack_loaded"][INSTALL]["generated_at"] == T0 + 500
    html = synchealth.render_html(synchealth.report(db.conn, now=T0 + 800, region="eu"))
    assert "was applied: 2 record(s) acknowledged" in html and "build dev" in html
    db.close()


def test_without_lines_stage_7_is_not_observed(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    dj.import_journal(db.conn, {"dj": {"install": INSTALL, "ring": []}}, "eu", now=T0)
    html = synchealth.render_html(synchealth.report(db.conn, now=T0 + 10, region="eu"))
    assert "When the game loaded the journal receipt: not observed yet" in html
    db.close()


def test_a_receipt_that_acknowledged_nothing_says_so(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    raw = {"dj": {"install": INSTALL, "ring": [],
                  "ackLoads": [line("s1", T0, T0 - 60, acked=0, released=0, before=4, after=4)]}}
    dj.import_journal(db.conn, raw, "eu", now=T0 + 60)
    html = synchealth.render_html(synchealth.report(db.conn, now=T0 + 90, region="eu"))
    assert "a valid acknowledgement that named none of the 4 record(s)" in html
    assert list(dj.ack_loads(db.conn)) == [f"eu:{INSTALL}"]
    db.close()


def test_each_state_has_its_own_words(tmp_path):
    texts = {st: synchealth.ack_load_text(dj.parse_ack_load(
        line("s", T0, 0 if st == "no_data" else T0, acked=2 if st == "applied" else 0,
             state=st))) for st in dj.ACK_LOAD_STATES}
    assert len(set(texts.values())) == 5
    assert "nothing could be acknowledged" in texts["no_data"]
    assert "held no journal acknowledgement" in texts["no_ack"]
    assert "could not be read" in texts["ack_invalid"]
    assert "named none" in texts["no_match"]
    assert "was applied" in texts["applied"]
    # a line stored by a build before the states is never shown as applied
    old = dj.parse_ack_load(line("s", T0, T0, acked=0, state="applied"))
    old.pop("state")
    assert "was applied" not in synchealth.ack_load_text(old)
    assert "did not record what it found" in synchealth.ack_load_text(old)
