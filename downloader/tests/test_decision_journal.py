"""The decision journal, app side (decisionjournal.py, Phase 0 PR 6)."""

import json
import sqlite3
import sys
from pathlib import Path

import pytest

from auction_forever import broker_export as be
from auction_forever import dbfiles, decisionjournal as dj, luacheck, migrations, ownresults
from auction_forever.history import HistoryDB

T0 = 1767225600
INSTALL = "ab12cd34ef01"
SESSION = "6955b500-3-0a"
ADDON = Path(__file__).resolve().parents[2] / "addon"


def esc(v):
    if v is None:
        return ""
    text = str(v) if not isinstance(v, float) or v != int(v) else str(int(v))
    if isinstance(v, float) and v != int(v):
        text = f"{v:.4f}"
    return (text.replace("%", "%25").replace("|", "%7C").replace("\n", "%0A")
            .replace("\r", "%0D"))


def rec(seq, session=SESSION, install=INSTALL, t=T0, item=2589, qty=5, price=1000, ps=None,
        ex="sent", char="Tester-Firemaw", opp=None, **kw):
    # each sent decision ends its own opportunity (as in game: the next post opens a new one)
    f = {"v": 1, "d": f"{install}:{session}:{seq}", "o": f"{install}:{session}:o{opp or seq}",
         "oat": t - 30 if t else None, "orv": 0, "c": char, "t": t, "m": "pve_horde", "i": item, "s": None,
         "rk": "POST", "rp": price, "rd": 24, "a": "POST", "ap": price, "aq": qty, "ad": 24,
         "ps": ps if ps is not None else seq, "ex": ex, "rc": "APP_PRICE", "av": "2.8.0",
         "ah": "0badf00d", "ta": T0 - 600, "tl": T0 - 900, "mv": "6/2.0.400/1234abcd/"}
    f.update(kw)
    return "|".join(esc(f.get(name)) for name in dj.FIELDS_OF[f["v"]])


def saved(records=(), overflow=(), posts=(), install=INSTALL, activated=None):
    def lua(s):
        return json.dumps(s)
    ring = ", ".join(lua(r) for r in records)
    over = ", ".join(lua(o) for o in overflow)
    log = " ".join(posts)
    return (f'PriceBrokerForeverDB = {{ ["postLog"] = {{ {log} }}, ["dj"] = {{ ["v"] = 1,'
            f' ["install"] = "{install}", ["ring"] = {{ {ring} }},'
            + (f' ["activatedAt"] = {activated},' if activated else "") +
            f' ["overflow"] = {{ {over} }} }} }}').encode()


def post(seq, at=T0 + 2, price=1000, qty=5, item=2589, char="Tester", realm="Firemaw",
         decision=None, journal=1, auction=None):
    """A post log entry. `decision`: the seq of the decision it names (2.8.0+),
    a full id, or None (an older addon, or the journal off)."""
    if isinstance(decision, int):
        decision = f"{INSTALL}:{SESSION}:{decision}"
    named = f' ["decision"] = "{decision}",' if decision else ""
    rec_on = f' ["journal"] = {journal},' if journal is not None else ""
    if auction is not None:
        rec_on += f' ["auctionID"] = {auction}, ["idMatch"] = "single",'
    return (f'{{ ["seq"] = {seq}, ["at"] = {at}, ["itemID"] = {item}, ["quantity"] = {qty},'
            f' ["unitPrice"] = {price}, ["duration"] = 3, ["deposit"] = 50,'
            f' ["character"] = "{char}", ["realm"] = "{realm}", ["status"] = "posted",'
            f' ["market"] = "pve_horde",{named}{rec_on} }},')


def exe(seq, decision, result, auction=None, method=None, detail=None, t=T0 + 5,
        session=SESSION, install=INSTALL):
    """An execution record (Journal.Evidence): its own seq in the session."""
    f = {"v": "E1", "e": f"{install}:{session}:{seq}", "d": f"{install}:{session}:{decision}",
         "t": t, "r": result, "id": auction, "mt": method, "dt": detail}
    return "|".join(esc(f.get(name)) for name in dj.EXEC_FIELDS)


def run(db, data, now=T0 + 60):
    raw = ownresults.read_broker(data)
    ownresults.import_broker(db.conn, raw, "eu", now=now)
    return dj.import_journal(db.conn, raw, "eu", now=now)


@pytest.fixture
def db(tmp_path):
    d = HistoryDB(tmp_path / "history.db")
    yield d
    d.close()


def decisions(db):
    return db.conn.execute("SELECT decision_id, action, rec_price, action_price, exec_status,"
                           " link_method FROM dj_decision ORDER BY seq").fetchall()


def link(db, seq):
    return db.conn.execute("SELECT link_method, post_ident FROM dj_decision WHERE decision_id=?",
                           (f"{INSTALL}:{SESSION}:{seq}",)).fetchone()


def status(db, seq):
    return db.conn.execute("SELECT exec_status, exec_auction_id FROM dj_decision WHERE"
                           " decision_id=?", (f"{INSTALL}:{SESSION}:{seq}",)).fetchone()


def gaps(db, resolved=False):
    sql = "SELECT session, seq_from, seq_to, cause, n FROM dj_gap"
    if not resolved:
        sql += " WHERE resolved_at IS NULL"
    return db.conn.execute(sql + " ORDER BY session, seq_from, cause").fetchall()


# -- the record ---------------------------------------------------------------------------
def test_parse_reads_every_field_and_keeps_unknown_empty():
    r = dj.parse(rec(3, s="of the Bear|x%", p=0.62, ph=8, b=None))
    assert (r["install"], r["session"], r["seq"]) == (INSTALL, SESSION, 3)
    assert r["s"] == "of the Bear|x%"                      # escaping round trip
    assert r["p"] == pytest.approx(0.62) and r["ph"] == 8
    assert r["b"] is None and r["ub"] is None and r["dd"] is None   # unknown: None, never 0


@pytest.mark.parametrize("bad", [
    "1|x",                                                   # too few fields
    rec(1).replace("|POST|", "|SELL|", 2).replace("|SELL|", "|POST|", 1),   # unknown action
    rec(1, ap="12a"),                                        # not a number
    rec(1, ap="nan"),
    rec(1, a=None),                                          # required field empty
    rec(1, c="Tester"),                                      # no realm
    rec(1, rc="APP_PRICE,MADE_UP"),                          # outside the closed list
    rec(1, p=1.5),
    "x" + rec(1),
    rec(1).replace(f"{INSTALL}:{SESSION}:1", "no-id"),
])
def test_malformed_records_are_refused(bad):
    with pytest.raises(dj.Malformed):
        dj.parse(bad)


def test_a_newer_layout_is_read_for_the_known_fields():
    r = dj.parse("3" + rec(1, v=2, ev="explicit", em="post")[1:] + "|extra|more")
    assert r["newer"] and r["seq"] == 1


def test_execution_records_read_and_refuse():
    e = dj.parse_exec(exe(4, 1, "confirmed", auction=777, method="single"))
    assert (e["seq"], e["d"], e["r"], e["id"], e["mt"]) == (
        4, f"{INSTALL}:{SESSION}:1", "confirmed", 777, "single")
    for bad in (exe(4, 1, "posted"),                 # "sent" is never a result
                exe(4, 1, "confirmed"),              # confirmed names its auction
                exe(4, 1, "failed").replace("E1|", "E0|"),
                exe(4, 1, "failed").replace(f"{INSTALL}:{SESSION}:4", "no-id"),
                rec(1)):
        with pytest.raises(dj.Malformed):
            dj.parse_exec(bad)


# -- import ---------------------------------------------------------------------------------
def test_import_is_idempotent_and_order_free(db, tmp_path):
    data = saved([rec(1), rec(2, price=1100, a="OVERRIDE", rp=1000)],
                 posts=[post(1, decision=1), post(2, price=1100, decision=2)])
    first = run(db, data)
    assert (first.new, first.duplicates, first.explicit_links) == (2, 0, 2)
    rows = db.conn.execute("SELECT * FROM dj_decision ORDER BY seq").fetchall()
    again = run(db, data, now=T0 + 999)
    assert (again.new, again.duplicates) == (0, 2)
    assert db.conn.execute("SELECT * FROM dj_decision ORDER BY seq").fetchall() == rows
    # the recommendation is kept apart from what was done
    assert decisions(db)[1][1:4] == ("OVERRIDE", 1000, 1100)
    # another database, the records in reverse order: the same rows but imported_at
    other = HistoryDB(tmp_path / "o" / "history.db")
    run(other, saved([rec(2, price=1100, a="OVERRIDE", rp=1000), rec(1)],
                     posts=[post(2, price=1100, decision=2), post(1, decision=1)]))
    col = [d[0] for d in db.conn.execute("SELECT * FROM dj_decision LIMIT 1").description]
    skip = col.index("imported_at")
    got = other.conn.execute("SELECT * FROM dj_decision ORDER BY seq").fetchall()
    assert [r[:skip] + r[skip + 1:] for r in got] == [r[:skip] + r[skip + 1:] for r in rows]
    other.close()


# -- review P0-19: conflicting content under one id ------------------------------------------
def test_every_distinct_conflicting_record_is_kept_and_never_replaces_the_first(db):
    run(db, saved([rec(1), rec(2)]))
    rep = run(db, saved([rec(1, price=1234)]))
    assert rep.conflicts == 1 and rep.new == 0
    rep = run(db, saved([rec(1, price=1234)]))          # the same other content: kept once
    assert (rep.conflicts, rep.duplicates) == (0, 1)
    rep = run(db, saved([rec(1, price=999)]))           # a third content: kept too
    assert rep.conflicts == 1
    assert db.conn.execute("SELECT action_price, raw FROM dj_decision WHERE seq=1"
                           ).fetchall() == [(1000, rec(1))]
    kept = db.conn.execute("SELECT raw FROM dj_conflict ORDER BY raw").fetchall()
    assert sorted(r for (r,) in kept) == sorted([rec(1, price=1234), rec(1, price=999)])
    assert any("differ" in w for w in rep.warnings)


def test_an_id_in_conflict_is_left_out_of_the_ack_until_resolved(db):
    run(db, saved([rec(1), rec(2), exe(3, 1, "confirmed", auction=5)]))
    run(db, saved([rec(1, price=1234), exe(3, 1, "failed")]))
    # neither the decision nor the execution record in conflict is acknowledged
    assert dj.ack_ranges(db.conn, "eu", now=T0 + 60) == {INSTALL: {SESSION: "2"}}
    assert db.conn.execute("SELECT kind FROM dj_conflict ORDER BY kind").fetchall() == [
        ("decision",), ("execution",)]
    db.conn.execute("UPDATE dj_conflict SET resolved_at = ?", (T0 + 100,))
    assert dj.ack_ranges(db.conn, "eu", now=T0 + 60) == {INSTALL: {SESSION: "1-3"}}


def test_malformed_lines_are_kept_as_gaps_and_the_rest_imported(db):
    rep = run(db, saved([rec(1), rec(2, ap="x"), 42, rec(3)], overflow=["junk"]))
    assert rep.new == 2 and rep.malformed == 3
    causes = [g[3] for g in gaps(db)]
    assert causes.count("malformed") == 3
    # seq 2 did not read but its id did: a known cause, not an unknown gap
    assert "unknown" not in causes


def test_overflow_covers_a_gap_and_a_missing_number_is_unknown(db):
    rep = run(db, saved([rec(1), rec(4), rec(6)], overflow=[f"{SESSION}|2|3|2|full"]))
    assert rep.overflow_lines == 1
    assert gaps(db) == [(SESSION, 2, 3, "full", 2), (SESSION, 5, 5, "unknown", 1)]
    assert any("full" in w for w in rep.warnings) and any("no known cause" in w for w in rep.warnings)


def test_execution_records_take_their_place_in_the_session_numbers(db):
    run(db, saved([rec(1), exe(2, 1, "unknown", method="timeout"), rec(3)]))
    assert gaps(db) == []


def test_an_unknown_gap_filled_later_is_resolved_never_deleted(db):
    run(db, saved([rec(1), rec(3)]))
    assert gaps(db) == [(SESSION, 2, 2, "unknown", 1)]
    run(db, saved([rec(1), rec(2), rec(3)]))
    assert gaps(db) == []
    assert gaps(db, resolved=True) == [(SESSION, 2, 2, "unknown", 1)]


def test_overflow_lines_that_grew_and_folded_lines(db):
    run(db, saved([rec(1)], overflow=[f"{SESSION}|2|2|1|full"]))
    run(db, saved([rec(1)], overflow=[f"{SESSION}|2|5|4|full", "*|0|0|7|folded"]))
    assert gaps(db) == [("*", 0, 0, "folded", 7), (SESSION, 2, 5, "full", 4)]


def test_sessions_and_installs_are_apart(db):
    # same seq in two sessions, two installs, same character name on two realms
    run(db, saved([rec(1), rec(1, session="6955b500-4-11"),
                   rec(1, install="ffff0000aaaa", char="Tester-Nethergarde")]))
    assert db.conn.execute("SELECT COUNT(*) FROM dj_decision").fetchone()[0] == 3
    assert gaps(db) == []


def test_the_install_is_recorded_with_its_first_activation(db):
    run(db, saved([rec(1)], activated=T0 - 500), now=T0)
    run(db, saved([rec(1)], activated=T0 - 100), now=T0 + 60)
    assert db.conn.execute("SELECT install, activated_at, first_imported_at, last_imported_at"
                           " FROM dj_install").fetchall() == [(INSTALL, T0 - 500, T0, T0 + 60)]


# -- review P0-17: sent is not executed ---------------------------------------------------------
def test_a_sent_post_without_evidence_is_awaiting_never_posted(db):
    run(db, saved([rec(1)], posts=[post(1, decision=1)]))
    assert status(db, 1) == ("awaiting", None)
    # even linked to its post log entry: the log is written when the call is sent
    assert link(db, 1)[0] == "explicit"


@pytest.mark.parametrize("evidence, expected", [
    ([exe(2, 1, "confirmed", auction=777, method="single")], ("confirmed", 777)),
    ([exe(2, 1, "failed", method="error", detail="ERR_AUCTION_DATABASE_ERROR")], ("failed", None)),
    ([exe(2, 1, "unknown", method="timeout")], ("unknown", None)),
    ([exe(2, 1, "unknown", auction=777, method="fifo")], ("unknown", None)),
    ([exe(2, 1, "unknown", method="foreign")], ("unknown", None)),
    # two records that disagree: unknown, never the better one
    ([exe(2, 1, "confirmed", auction=777, method="single"), exe(3, 1, "failed")],
     ("unknown", None)),
    # two confirmations naming different auctions: no execution reference
    ([exe(2, 1, "confirmed", auction=777, method="single"),
      exe(3, 1, "confirmed", auction=778, method="single")], ("unknown", None)),
])
def test_the_execution_status_comes_only_from_evidence(db, evidence, expected):
    run(db, saved([rec(1), *evidence]))
    assert status(db, 1) == expected


def test_a_delayed_confirmation_arrives_in_a_later_import(db):
    run(db, saved([rec(1)]))
    assert status(db, 1) == ("awaiting", None)
    run(db, saved([rec(1), exe(2, 1, "confirmed", auction=42, method="single")]))
    assert status(db, 1) == ("confirmed", 42)


def test_posts_not_sent_or_refused_at_the_call(db):
    run(db, saved([rec(1, ex="cancelled", ps=None), rec(2, ex="error:no item", ps=None)],
                  posts=[post(1)]))
    assert [r[4:] for r in decisions(db)] == [("not_sent", "not_sent"), ("call_failed", "not_sent")]


# -- review P0-18: the decision named by its post -----------------------------------------------
def test_two_identical_posts_each_link_to_the_decision_they_name(db):
    # same item, units, price and post number (a restored saved file numbered
    # its posts again): only the explicit id tells them apart
    run(db, saved([rec(1, ps=7), rec(2, ps=7)],
                  posts=[post(7, decision=1), post(7, at=T0 + 3, decision=2)]))
    assert link(db, 1)[0] == link(db, 2)[0] == "explicit"
    assert db.conn.execute("SELECT post_posted_at FROM dj_decision ORDER BY seq").fetchall() == [
        (T0 + 2,), (T0 + 3,)]
    assert db.conn.execute("SELECT posted_at, decision_id FROM my_posts ORDER BY posted_at"
                           ).fetchall() == [(T0 + 2, f"{INSTALL}:{SESSION}:1"),
                                            (T0 + 3, f"{INSTALL}:{SESSION}:2")]


def test_identical_posts_of_two_saved_files_stay_two_posts_by_their_decisions(tmp_path):
    """Review P0-18b: same character and realm, second, item, suffix, units,
    price, listing time, deposit and post number, no auction id: only the
    explicit decision ids tell them apart. Each file is imported on its own,
    again, and in the reverse order."""
    other = "6955b600-5-22"
    file_a = saved([rec(1, ps=7)], posts=[post(7, decision=1)])
    file_b = saved([rec(1, session=other, ps=7)],
                   posts=[post(7, decision=f"{INSTALL}:{other}:1")])
    q_posts = "SELECT decision_id FROM my_posts ORDER BY decision_id"
    q_links = ("SELECT d.decision_id, d.link_method, p.decision_id FROM dj_decision d"
               " JOIN my_posts p ON p.posted_at = d.post_posted_at AND p.ident = d.post_ident"
               " ORDER BY d.decision_id")
    results = []
    for n, files in enumerate(([file_a, file_b, file_a, file_b], [file_b, file_a, file_b])):
        d = HistoryDB(tmp_path / str(n) / "history.db")
        for data in files:
            run(d, data)
        assert d.conn.execute(q_posts).fetchall() == [(f"{INSTALL}:{SESSION}:1",),
                                                      (f"{INSTALL}:{other}:1",)]
        links = d.conn.execute(q_links).fetchall()
        assert [(a, m) for a, m, _b in links] == [(f"{INSTALL}:{SESSION}:1", "explicit"),
                                                  (f"{INSTALL}:{other}:1", "explicit")]
        assert all(a == b for a, _m, b in links)       # each post is its own decision's
        assert d.conn.execute("SELECT COUNT(*) FROM my_post_collisions").fetchone()[0] == 0
        results.append(links)
        d.close()
    assert results[0] == results[1]


def test_two_decisions_on_one_auction_id_are_a_contradiction_kept_as_evidence(db):
    run(db, saved([rec(1, ps=7)], posts=[post(7, decision=1, auction=555)]))
    run(db, saved([rec(1, session="6955b600-5-22", ps=7)],
                  posts=[post(7, decision=f"{INSTALL}:6955b600-5-22:1", auction=555)]))
    assert db.conn.execute("SELECT decision_id FROM my_posts").fetchall() == [
        (f"{INSTALL}:{SESSION}:1",)]
    (reason,) = db.conn.execute("SELECT reason FROM my_post_collisions").fetchone()
    assert "contradiction" in reason
    # read again: still one post, the evidence once
    run(db, saved([rec(1, session="6955b600-5-22", ps=7)],
                  posts=[post(7, decision=f"{INSTALL}:6955b600-5-22:1", auction=555)]))
    assert db.conn.execute("SELECT COUNT(*) FROM my_post_collisions").fetchone()[0] == 1
    assert db.conn.execute("SELECT COUNT(*) FROM my_posts").fetchone()[0] == 1


def test_two_decisions_competing_for_one_post_link_to_none_of_it(db):
    # recovery only (the post names no decision): both fit the one post
    run(db, saved([rec(1, ps=7), rec(1, session="6955b500-4-11", ps=7)],
                  posts=[post(7, journal=None)]))
    methods = [m for (m,) in db.conn.execute("SELECT link_method FROM dj_decision")]
    assert methods == ["ambiguous", "ambiguous"]
    assert db.conn.execute("SELECT decision_id FROM my_posts").fetchone() == (None,)


def test_a_recovered_link_is_reconsidered_when_a_later_candidate_arrives(db):
    run(db, saved([rec(1, ps=7)], posts=[post(7, journal=None)]))
    assert link(db, 1) == ("recovered", "s7.0")
    run(db, saved([rec(1, ps=7)], posts=[post(7, journal=None),
                                         post(7, at=T0 + 3, journal=None)]))
    assert link(db, 1) == ("ambiguous", None)
    # a recovered link is never written into the post: decision_id is explicit only
    assert db.conn.execute("SELECT COUNT(*) FROM my_posts WHERE decision_id IS NOT NULL"
                           ).fetchone()[0] == 0


def test_an_explicit_link_is_not_moved_by_a_fitting_post(db):
    run(db, saved([rec(1, ps=7)], posts=[post(7, decision=1),
                                         post(7, at=T0 + 3, journal=None)]))
    assert link(db, 1) == ("explicit", "s7.0")


def test_the_journal_before_its_posts_links_once_they_arrive(db, tmp_path):
    records = [rec(1, ps=7), rec(2, ps=8)]
    posts = [post(7, decision=1), post(8, at=T0 + 3, decision=2)]
    raw = ownresults.read_broker(saved(records, posts=posts))
    dj.import_journal(db.conn, raw, "eu", now=T0 + 60)        # the journal first
    assert link(db, 1) == ("none", None)
    ownresults.import_broker(db.conn, raw, "eu", now=T0 + 60)
    dj.import_journal(db.conn, raw, "eu", now=T0 + 60)
    other = HistoryDB(tmp_path / "o" / "history.db")
    run(other, saved(records, posts=posts))                   # the usual order
    q = "SELECT decision_id, link_method, post_ident FROM dj_decision ORDER BY seq"
    assert db.conn.execute(q).fetchall() == other.conn.execute(q).fetchall()
    assert [r[1] for r in db.conn.execute(q)] == ["explicit", "explicit"]
    other.close()


def test_another_realm_or_too_late_is_not_recovered(db):
    run(db, saved([rec(1, ps=7)], posts=[post(7, realm="Nethergarde", journal=None),
                                         post(7, at=T0 + 4000, journal=None)]))
    assert link(db, 1) == ("none", None)


def test_a_missing_record_or_a_missing_post_log_entry(db):
    # the post names decision 5, never stored; decision 1 was sent, no post logged
    run(db, saved([rec(1, ps=7)], posts=[post(9, decision=5)]))
    assert link(db, 1) == ("none", None)
    cov = dj.coverage(db.conn, "eu", T0 - 10, T0 + 100)
    assert [p["decision_id"] for p in cov["posts_naming_a_missing_decision"]] == [
        f"{INSTALL}:{SESSION}:5"]
    assert cov["linked_posts"] == 0 and cov["eligible_posts"] == 1


def test_the_opportunity_is_stored_and_closed_by_the_sent_post(db):
    run(db, saved([rec(1, orv=3), rec(2, opp=2, op=f"{INSTALL}:{SESSION}:o1", ex="cancelled")]))
    rows = db.conn.execute("SELECT opportunity_id, parent_id, revisions, close_kind"
                           " FROM dj_opportunity ORDER BY opportunity_id").fetchall()
    assert rows == [(f"{INSTALL}:{SESSION}:o1", None, 3, "sent"),
                    (f"{INSTALL}:{SESSION}:o2", f"{INSTALL}:{SESSION}:o1", 0, None)]


# -- review P1-21: coverage with an independent denominator ------------------------------------
def test_coverage_counts_every_eligible_post_whatever_its_record(db):
    run(db, saved([rec(1, ps=1), rec(2, ps=2), exe(3, 1, "confirmed", auction=9)],
                  activated=T0 - 100,
                  posts=[post(1, decision=1), post(2, decision=2),
                         post(3, decision=9),                 # its record never arrived
                         post(4, journal=1),                  # recording, no id (capture failed)
                         post(5, journal=0),                  # /pbf journal off
                         post(6, journal=None)]))             # an older addon after activation
    cov = dj.coverage(db.conn, "eu", T0 - 1000, T0 + 1000)
    assert (cov["eligible_posts"], cov["linked_posts"], cov["unmatched_posts"]) == (4, 2, 2)
    assert cov["linked_share"] == 0.5
    assert len(cov["posts_naming_a_missing_decision"]) == 1
    assert len(cov["posts_naming_no_decision"]) == 1
    assert (cov["posts_journal_off"], cov["posts_older_addon_after_activation"]) == (1, 1)
    assert cov["decisions_by_execution"] == {"confirmed": 1, "awaiting": 1}
    assert cov["unknown_execution"] == 1
    assert cov["unexplained_gaps"] == 0 and "does not prove" in cov["note"]


def test_a_failed_journal_import_is_retried_on_the_unchanged_file(tmp_path, monkeypatch):
    folder = tmp_path / "SavedVariables"
    folder.mkdir()
    (folder / ownresults.FILE_NAME).write_bytes(
        saved([rec(1, ps=1)], posts=[post(1, decision=1)]))
    db_path = tmp_path / "history.db"
    HistoryDB(db_path).close()
    real, calls = dj.import_journal, {"journal": 0, "posts": 0}
    real_posts = ownresults.import_broker

    def flaky(*a, **kw):
        calls["journal"] += 1
        if calls["journal"] == 1:
            raise sqlite3.OperationalError("database is locked")
        return real(*a, **kw)

    def posts(*a, **kw):
        calls["posts"] += 1
        return real_posts(*a, **kw)
    monkeypatch.setattr(dj, "import_journal", flaky)
    monkeypatch.setattr(ownresults, "import_broker", posts)

    def stored():
        d = HistoryDB(db_path)
        try:
            return (d.conn.execute("SELECT COUNT(*) FROM dj_decision").fetchone()[0],
                    d.conn.execute("SELECT COUNT(*) FROM my_posts").fetchone()[0])
        finally:
            d.close()
    ownresults.check("", str(folder), db_path, "eu")
    assert stored() == (0, 1) and calls == {"journal": 1, "posts": 1}   # posts imported
    ownresults.check("", str(folder), db_path, "eu")                     # same file
    assert stored() == (1, 1) and calls == {"journal": 2, "posts": 1}   # only the journal
    ownresults.check("", str(folder), db_path, "eu")
    assert calls == {"journal": 2, "posts": 1}                          # nothing left to do
    d = HistoryDB(db_path)
    assert link_of(d) == "explicit"
    d.close()


def link_of(d):
    return d.conn.execute("SELECT link_method FROM dj_decision").fetchone()[0]


# -- acknowledgement ------------------------------------------------------------------------
def test_ack_lists_exactly_the_stored_records(db):
    run(db, saved([rec(1), rec(2), rec(4), exe(5, 1, "unknown"), rec(1, session="s2")]))
    assert dj.ack_ranges(db.conn, "eu", now=T0 + 60) == {
        INSTALL: {SESSION: "1-2,4-5", "s2": "1"}}
    assert dj.ack_ranges(db.conn, "us", now=T0 + 60) == {}


def test_a_failed_import_stores_nothing_and_acks_nothing(db, monkeypatch):
    def boom(conn, region):
        raise RuntimeError("stopped half way")
    monkeypatch.setattr(dj, "link_posts", boom)
    with pytest.raises(RuntimeError):
        run(db, saved([rec(1), rec(2)]))
    assert db.conn.execute("SELECT COUNT(*) FROM dj_decision").fetchone()[0] == 0
    assert dj.ack_ranges(db.conn, "eu", now=T0 + 60) == {}
    # synchronous is back to NORMAL for the rest of the app
    assert db.conn.execute(f"PRAGMA {dbfiles.schema_of(db.conn, 'dj_decision')}.synchronous"
                           ).fetchone()[0] == 1


def test_the_import_commits_with_full_synchronous(db, monkeypatch):
    seen = []
    original = dj.link_posts

    def spy(conn, region):
        schema = dbfiles.schema_of(conn, "dj_decision")
        seen.append(conn.execute(f"PRAGMA {schema}.synchronous").fetchone()[0])
        return original(conn, region)
    monkeypatch.setattr(dj, "link_posts", spy)
    run(db, saved([rec(1)]))
    assert seen == [2]          # FULL


def test_a_restored_database_acks_less_and_reimports(tmp_path):
    data = saved([rec(1), rec(2)])
    newer = HistoryDB(tmp_path / "a" / "history.db")
    run(newer, data)
    assert dj.ack_ranges(newer.conn, "eu", now=T0 + 60) == {INSTALL: {SESSION: "1-2"}}
    newer.close()
    restored = HistoryDB(tmp_path / "b" / "history.db")       # a backup from before
    assert dj.ack_ranges(restored.conn, "eu", now=T0 + 60) == {}
    run(restored, data)                                        # the records kept in game
    assert dj.ack_ranges(restored.conn, "eu", now=T0 + 60) == {INSTALL: {SESSION: "1-2"}}
    restored.close()


def test_a_restored_database_with_a_newer_ack_already_in_game(tmp_path):
    """Review P0-19: the newer database acked 1-3 and the addon then dropped
    records 1-2 (past its keep window); the database is restored from a backup
    without them. The restored database imports what is still in game (3, 4)
    and names 1-2 as an unknown gap: they are lost to it, and said so (the
    recovery limit in docs/audit/15), never acknowledged by it."""
    newer = HistoryDB(tmp_path / "a" / "history.db")
    run(newer, saved([rec(1), rec(2), rec(3)]))
    assert dj.ack_ranges(newer.conn, "eu", now=T0 + 60) == {INSTALL: {SESSION: "1-3"}}
    newer.close()
    restored = HistoryDB(tmp_path / "b" / "history.db")
    run(restored, saved([rec(3), rec(4)]))                    # what the game still holds
    assert dj.ack_ranges(restored.conn, "eu", now=T0 + 60) == {INSTALL: {SESSION: "3-4"}}
    assert gaps(restored) == [(SESSION, 1, 2, "unknown", 2)]
    restored.close()


# -- review P1-22: each market's own statistics run --------------------------------------------
def kpi_row(db, region, scope, at):
    db.conn.execute("INSERT OR REPLACE INTO item_kpis (region, scope, item_id, suffix,"
                    " computed_at, window_hours, price_8h_80, grade) VALUES"
                    " (?,?,2589,'',?,336,1000,'A')", (region, scope, at))


def a_run(started, digest):
    return {"run_id": f"{started}-{digest}", "started_at": started, "settings": {"k": digest},
            "settings_hash": digest, "app_version": "test"}


def test_each_market_names_its_own_run_never_the_newest_global_one(db):
    from auction_forever import kpisnapshot
    run(db, saved([rec(1), rec(3)]))
    kpi_row(db, "eu", "pve_horde", T0 - 900)
    kpisnapshot.record_publication(db.conn, a_run(T0 - 1000, "aaa"), now=T0 - 800)
    # later, another region is recomputed with other settings
    kpi_row(db, "us", "pve_horde", T0 - 100)
    kpisnapshot.record_publication(db.conn, a_run(T0 - 200, "bbb"), now=T0 - 50)
    db.conn.commit()
    data = be.collect(db.conn, "eu", now=T0)
    m = data["markets"]["pve_horde"]
    assert {k: m.get(k) for k in be.MARKET_PROV} == {
        "runId": f"{T0 - 1000}-aaa", "computedAt": T0 - 900, "publishedAt": T0 - 800,
        "settingsHash": "aaa"}
    us = be.collect(db.conn, "us", now=T0)["markets"]["pve_horde"]
    assert (us["runId"], us["settingsHash"]) == (f"{T0 - 200}-bbb", "bbb")
    assert set(data["prov"]) == {"appVersion"}
    assert data["journalAck"] == {INSTALL: {SESSION: "1,3"}}
    text = be.to_lua(data)
    assert f'runId = "{T0 - 1000}-aaa",' in text and 'settingsHash = "aaa",' in text
    assert f'["{INSTALL}"] = {{ ["{SESSION}"] = "1,3" }},' in text
    assert luacheck.check(text).ok


def test_a_market_published_before_the_record_has_no_run(db):
    kpi_row(db, "eu", "pve_horde", T0 - 900)
    db.conn.commit()
    m = be.collect(db.conn, "eu", now=T0)["markets"]["pve_horde"]
    assert not set(be.MARKET_PROV) & set(m)            # unknown: left out, never guessed


def test_a_run_that_did_not_compute_a_market_is_not_credited_with_it(db):
    from auction_forever import kpisnapshot
    kpi_row(db, "eu", "pve_horde", T0 - 900)
    kpisnapshot.record_publication(db.conn, a_run(T0 - 1000, "aaa"), now=T0 - 800)
    assert kpisnapshot.record_publication(db.conn, a_run(T0 - 500, "ccc"), now=T0 - 400) == 0
    assert db.conn.execute("SELECT run_id FROM kpi_market_runs").fetchall() == [
        (f"{T0 - 1000}-aaa",)]
    assert db.conn.execute("SELECT settings FROM kpi_snapshot_runs").fetchall() == [
        ('{"k": "aaa"}',)]


# -- migration 23 ---------------------------------------------------------------------------
def test_migration_23_is_additive(tmp_path):
    path = tmp_path / "history.db"
    db = HistoryDB(path)
    ownresults.import_broker(db.conn, ownresults.read_broker(saved(posts=[post(1), post(2)])), "eu",
                             now=T0)
    c = db.conn
    schema = dbfiles.schema_of(c, "my_posts")
    tables = ("dj_install", "dj_opportunity", "dj_decision", "dj_execution", "dj_conflict",
              "dj_outcome", "dj_gap", "kpi_market_runs")
    for table in tables:
        c.execute(f"DROP TABLE {dbfiles.schema_of(c, table)}.{table}")
    c.execute(f"ALTER TABLE {schema}.my_posts DROP COLUMN decision_id")
    c.execute(f"ALTER TABLE {schema}.my_posts DROP COLUMN journal")
    c.execute("UPDATE meta SET value='22' WHERE key='schema_version'")
    c.commit()
    before = c.execute("SELECT * FROM my_posts ORDER BY posted_at, ident").fetchall()
    db.close()
    db = HistoryDB(path)                                      # runs step 23 (and later ones)
    c = db.conn
    assert migrations.version(c) == migrations.latest()
    after = c.execute("SELECT * FROM my_posts ORDER BY posted_at, ident").fetchall()
    assert [r[:-2] for r in after] == before and all(r[-2:] == (None, None) for r in after)
    for table in tables[:-1]:
        assert dbfiles.schema_of(c, table) == dbfiles.schema_of(c, "my_posts")
    assert dbfiles.schema_of(c, "kpi_market_runs") == dbfiles.schema_of(c, "kpi_snapshot_runs")
    assert migrations.apply(c) == []
    db.close()


# -- constant budget ------------------------------------------------------------------------
def test_a_full_journal_costs_about_one_constant_per_record():
    """2,000 waiting records + 500 kept + 500 overflow lines: one constant each
    (plus a handful of keys), measured with the app's own Lua counter."""
    import random
    rnd = random.Random(1)
    records = [rec(n, price=rnd.randint(1, 10**7), t=T0 + n, ps=n, p=rnd.random(), ph=8,
                   b=rnd.randint(1, 10**7), ub=rnd.randint(0, 999), dd=rnd.random() * 100)
               for n in range(1, 2501)]
    over = [f"s{n}|{n}|{n}|1|full" for n in range(500)]
    empty = luacheck.check(saved([], []).decode()).constants
    full = luacheck.check(saved(records, over).decode()).constants
    assert full - empty <= 2500 + 500 + 10
    assert len(saved(records, over)) < 1_500_000


# -- end to end with the addon (lupa) -------------------------------------------------------
def test_records_written_by_the_addon_import_link_and_are_acknowledged(tmp_path):
    pytest.importorskip("lupa")
    sys.path.insert(0, str(ADDON / "tests"))
    from test_price_broker import BrokerTestCase  # noqa: E402

    class Game(BrokerTestCase):
        def runTest(self):
            pass

    game = Game()
    game.setUp()
    game.bag(0, 1, 2589, 20, name="Linen Cloth")
    game.lua.execute("Mock.commodity[2589] = true")
    game.open_ah()
    ui = game.ns.UI
    ui.tab.Click(ui.tab)
    rows = ui.bagList.data
    item = next(rows[i].item for i in range(1, len(rows) + 1)
                if rows[i].item and rows[i].item.name == "Linen Cloth")
    for qty in ("5", "3"):
        ui.SelectItem(ui, item)
        ui.d.qty.SetText(ui.d.qty, qty)
        ui.d.postButton.Click(ui.d.postButton)
    dump = game.lua.eval("""function(v)
        local function ser(x)
            if type(x) == "table" then
                local out = {}
                for k, w in pairs(x) do
                    local key = type(k) == "number" and ("[" .. k .. "]")
                        or ("[" .. string.format("%q", k) .. "]")
                    out[#out + 1] = key .. " = " .. ser(w)
                end
                return "{" .. table.concat(out, ", ") .. "}"
            elseif type(x) == "string" then
                return string.format("%q", x)
            end
            return tostring(x)
        end
        return ser(v)
    end""")
    text = "PriceBrokerForeverDB = " + dump(game.lua.globals().PriceBrokerForeverDB)
    db = HistoryDB(tmp_path / "history.db")
    raw = ownresults.read_broker(text.encode())
    ownresults.import_broker(db.conn, raw, "eu", now=T0 + 60)
    rep = dj.import_journal(db.conn, raw, "eu", now=T0 + 60)
    assert (rep.new, rep.malformed, rep.unknown_gaps, rep.explicit_links) == (2, 0, 0, 2)
    assert rep.recovered_links == rep.ambiguous_links == 0
    # the post log entries name their decisions (written before the call)
    named = db.conn.execute("SELECT p.decision_id, d.link_method, d.exec_status FROM my_posts p"
                            " JOIN dj_decision d ON d.decision_id = p.decision_id").fetchall()
    assert len(named) == 2 and {r[1:] for r in named} == {("explicit", "awaiting")}
    assert dj.coverage(db.conn, "eu", 0, 2**40)["linked_share"] == 1.0
    acks = dj.ack_ranges(db.conn, "eu", now=T0 + 60)
    session = game.ns.Journal.session
    assert list(acks.values()) == [{session: "1-2"}]
    # the ack as the app writes it is read by the addon
    lua_ack = be.to_lua({**be.collect(db.conn, "eu", now=T0), "markets": {}})
    start = lua_ack.index("  journalAck = {")
    block = lua_ack[start:lua_ack.index("\n  },", start) + 5]
    game.lua.execute("PriceBrokerForever_AppData." + block.strip().rstrip(","))
    first = game.lua.globals().PriceBrokerForeverDB.dj.ring[1]
    assert game.ns.Journal.IsAcked(game.lua.globals().PriceBrokerForever_AppData,
                                   game.ns.Journal.IdOf(first)[0])
    db.close()
