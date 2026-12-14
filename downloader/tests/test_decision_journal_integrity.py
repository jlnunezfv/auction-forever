"""Canonical decision / opportunity integrity in the app (PR 107 review P0-38).

An opportunity's state comes only from canonical records (the first content
stored under each id): conflicting content stays evidence, two records that
end one opportunity are a contradiction, open snapshots that cannot be
ordered leave their figures unknown, and execution evidence must fit the
action. Imports in any order and repeated imports give the same state.
docs/audit/18.
"""

import itertools

import pytest

from auction_forever import decisionjournal as dj
from auction_forever.history import HistoryDB

from test_decision_journal import INSTALL, SESSION, T0, exe, run
from test_decision_journal_coverage import KEY, open_text, rec2, saved2

OPP = f"{INSTALL}:{SESSION}:o"


@pytest.fixture
def db(tmp_path):
    d = HistoryDB(tmp_path / "history.db")
    yield d
    d.close()


def state(db, n=1):
    return db.conn.execute(
        "SELECT state, close_kind, close_decision_id, units, snapshot_conflict FROM dj_opportunity"
        " WHERE opportunity_id=?", (f"{OPP}{n}",)).fetchone()


def everything(db):
    return [db.conn.execute(f"SELECT * FROM {t} ORDER BY 1, 2, 3").fetchall()
            for t in ("dj_decision", "dj_opportunity", "dj_conflict")]


def d(seq):
    return f"{INSTALL}:{SESSION}:{seq}"


def acked(db):
    """The seq numbers of this session the app acknowledges to the addon."""
    text = dj.ack_ranges(db.conn, "eu", now=T0 + 60).get(INSTALL, {}).get(SESSION, "")
    out = set()
    for part in filter(None, text.split(",")):
        a, _, b = part.partition("-")
        out.update(range(int(a), int(b or a) + 1))
    return out


# -- conflicting content of one id -------------------------------------------------------
def test_same_decision_id_with_another_opportunity_never_makes_one(db):
    run(db, saved2([rec2(1, "WAIT", opp=1)]))
    rep = run(db, saved2([rec2(1, "WAIT", opp=9)]))       # the same id, another opportunity
    assert rep.conflicts == 1
    ids = [i for (i,) in db.conn.execute("SELECT opportunity_id FROM dj_opportunity")]
    assert ids == [f"{OPP}1"]                              # o9 was never made
    assert 1 not in acked(db)                              # PR 6: kept in game until resolved


def test_same_decision_id_with_another_terminal_action_never_ends_it(db):
    run(db, saved2([rec2(1, "POST", opp=1, ex="cancelled")]))    # a post not sent: still open
    assert state(db)[0] == "open"
    rep = run(db, saved2([rec2(1, "WAIT", opp=1)]))       # other content under that id
    assert rep.conflicts == 1
    assert state(db)[:2] == ("open", None)                 # only canonical evidence ends it


def test_repeated_conflicting_imports_change_nothing_more(db):
    run(db, saved2([rec2(1, "WAIT", opp=1)]))
    run(db, saved2([rec2(1, "NONE", opp=1, rk="NONE")]))
    before = everything(db)
    for _ in range(3):
        rep = run(db, saved2([rec2(1, "NONE", opp=1, rk="NONE")]))
        assert (rep.conflicts, rep.new) == (0, 0)
    assert everything(db) == before


# -- two records that end one opportunity ---------------------------------------------------
def test_two_closures_of_one_opportunity_are_a_contradiction(db):
    run(db, saved2([rec2(1, "WAIT", opp=1, t=T0), rec2(2, "VENDOR", opp=1, aq=4, t=T0 + 50)]))
    st, kind, by, _, _ = state(db)
    assert (st, kind, by) == ("conflict", "wait", d(1))   # the earlier end shown, flagged
    kept = db.conn.execute("SELECT kind, record_id FROM dj_conflict").fetchall()
    assert kept == [("closure", f"{OPP}1")] * 2
    cov = dj.coverage(db.conn, "eu", T0 - 3600, T0 + 3600)
    assert cov["opportunities_in_conflict"] == 1
    assert acked(db) == {1, 2}                             # both records stored: acked


@pytest.mark.parametrize("order", list(itertools.permutations(range(3))))
def test_import_order_never_changes_the_state(tmp_path, order):
    files = [saved2([rec2(1, "WAIT", opp=1, t=T0)]),
             saved2([rec2(2, "UNRESOLVED", opp=1, t=T0 + 50, oq=0, bl=20)]),
             saved2(opened={KEY: open_text(1, seen=T0 - 5, q=20)})]
    reference = HistoryDB(tmp_path / "ref.db")
    for f in files:
        run(reference, f)
    expected = state(reference)
    reference.close()
    db = HistoryDB(tmp_path / f"{order}.db")
    for i in order:
        run(db, files[i])
    assert state(db) == expected == ("conflict", "wait", d(1), 20, None)
    db.close()


def test_a_post_sent_after_a_cancelled_one_is_one_closure(db):
    run(db, saved2([rec2(1, "POST", opp=1, ex="cancelled"), rec2(2, "POST", opp=1, ps=2)]))
    assert state(db)[:3] == ("closed", "sent", d(2))
    assert db.conn.execute("SELECT COUNT(*) FROM dj_conflict").fetchone()[0] == 0


# -- open snapshots ----------------------------------------------------------------------------
def test_equal_time_snapshots_with_other_quantities_leave_them_unknown(db):
    a = saved2(opened={KEY: open_text(1, seen=T0 + 100, q=18, bl=2)})
    b = saved2(opened={KEY: open_text(1, seen=T0 + 100, q=15, bl=5)})
    run(db, a)
    run(db, b)
    assert state(db) == ("open", None, None, None, 1)
    run(db, a)                                             # either again: still unknown
    assert state(db) == ("open", None, None, None, 1)
    run(db, saved2(opened={KEY: open_text(1, seen=T0 + 200, q=12, bl=8)}))
    assert state(db) == ("open", None, None, 12, None)     # a later look is ordered again


def test_the_same_snapshot_twice_is_no_conflict(db):
    a = saved2(opened={KEY: open_text(1, seen=T0 + 100, q=18, bl=2)})
    run(db, a)
    run(db, a)
    assert state(db) == ("open", None, None, 18, None)


@pytest.mark.parametrize("first,second", [(100, 200), (200, 100)])
def test_snapshots_in_either_order_keep_the_later_look(db, first, second):
    for seen in (first, second):
        run(db, saved2(opened={KEY: open_text(1, seen=T0 + seen, q=seen // 10)}))
    assert state(db)[3] == 20


# -- execution evidence against the action ---------------------------------------------------
@pytest.mark.parametrize("action,result,method,auction", [
    ("POST", "confirmed", "spellcast", None),          # a spellcast cannot confirm a post
    ("POST", "confirmed", "ledger_exact", None),
    ("DISENCHANT", "reversed", "buyback", None),       # a buyback cannot reverse a disenchant
    ("DISENCHANT", "confirmed", "single", 777),        # an auction for a disenchant
    ("VENDOR", "confirmed", "spellcast", None),
    ("POST", "reversed", "buyback", None),
])
def test_execution_evidence_of_another_action_is_unknown(db, action, result, method, auction):
    extra = {"aq": 1} if action != "POST" else {"ps": 1}
    records = [rec2(1, action, opp=1, **extra),
               exe(2, 1, result, auction=auction, method=method).replace("E1|", "E2|")]
    run(db, saved2(records))
    row = db.conn.execute("SELECT exec_status, exec_compatible FROM dj_decision").fetchone()
    assert row == ("unknown", 0)
    assert dj.coverage(db.conn, "eu", T0 - 3600, T0 + 3600)["execution_evidence_incompatible"] == 1


@pytest.mark.parametrize("action,method", [("VENDOR", "ledger_exact"), ("DISENCHANT", "spellcast")])
def test_execution_evidence_of_its_own_action_counts(db, action, method):
    run(db, saved2([rec2(1, action, opp=1, aq=1),
                    exe(2, 1, "confirmed", method=method).replace("E1|", "E2|")]))
    assert db.conn.execute("SELECT exec_status, exec_compatible FROM dj_decision"
                           ).fetchone() == ("confirmed", 1)


# -- the attempt is not the disposition -------------------------------------------------------
def test_coverage_tells_attempts_from_confirmed_dispositions(db):
    records = [rec2(1, "POST", opp=1, ps=1), rec2(2, "VENDOR", opp=2, aq=4),
               rec2(3, "DISENCHANT", opp=3, aq=1), rec2(4, "WAIT", opp=4),
               exe(5, 2, "confirmed", method="ledger_exact").replace("E1|", "E2|"),
               exe(6, 3, "failed", method="spellcast").replace("E1|", "E2|")]
    run(db, saved2(records))
    cov = dj.coverage(db.conn, "eu", T0 - 3600, T0 + 3600)
    assert cov["attempt_closures_by_execution"] == {"awaiting": 1, "confirmed": 1, "failed": 1}
    assert cov["opportunities"]["wait"] == 1               # inferred: not an attempt


def test_records_carry_returned_units_and_interruptions(db):
    records = [rec2(1, "POST", opp=1, ps=1, oq0=15, oq=20, qr=5),
               rec2(2, "UNRESOLVED", opp=2, em="interrupted", oc="interrupted", oq=4, bl=16,
                    aq=None),
               rec2(3, "WAIT", opp=3, em="timeout_changed", oq0=20, qa=18, bl=8, oq=30, aq=30)]
    rep = run(db, saved2(records))
    assert rep.malformed == 0
    cov = dj.coverage(db.conn, "eu", T0 - 3600, T0 + 3600)
    assert (cov["units_not_adding_up"], cov["records_after_interruption"]) == (0, 1)
    assert db.conn.execute("SELECT units_returned FROM dj_opportunity WHERE opportunity_id"
                           " LIKE '%o1'").fetchone() == (5,)


@pytest.mark.parametrize("bad", [
    rec2(1, "WAIT", em="interrupted"),                    # an interruption is never a holding
    rec2(1, "UNRESOLVED", em="timeout"),
    rec2(1, "VENDOR", em="spell"),
    rec2(1, "WAIT", oc="maybe"),
    rec2(1, "POST", qr=-1),
])
def test_methods_must_fit_their_action(bad):
    with pytest.raises(dj.Malformed):
        dj.parse(bad)


def test_unsupported_captures_are_counted_gaps(db):
    rep = run(db, saved2([rec2(1)], overflow=[f"{SESSION}|2|2|1|unsupported:DISENCHANT"]))
    assert rep.malformed == 0
    cov = dj.coverage(db.conn, "eu", 0, T0 + 3600)
    assert cov["overflow_by_action"] == {"DISENCHANT": 1}


# -- conflicts never reach clean economic counts (review P0-38b) ----------------------------
def clean(db):
    cov = dj.coverage(db.conn, "eu", T0 - 3600, T0 + 3600)
    return cov["clean_attempt_closures_by_action"], cov["attempt_closures_excluded"]


def vendor_ok(seq=10, opp=5):
    """A clean, confirmed vendor sale on another opportunity: always counted."""
    return [rec2(seq, "VENDOR", opp=opp, aq=4),
            exe(seq + 1, seq, "confirmed", method="ledger_exact").replace("E1|", "E2|")]


CONFLICT_CASES = {
    # two records end opportunity 1
    "closure": [saved2([rec2(1, "VENDOR", opp=1, aq=4, t=T0),
                        exe(2, 1, "confirmed", method="ledger_exact").replace("E1|", "E2|")]),
                saved2([rec2(3, "WAIT", opp=1, t=T0 + 50)])],
    # one decision id with two contents
    "decision": [saved2([rec2(1, "VENDOR", opp=1, aq=4),
                         exe(2, 1, "confirmed", method="ledger_exact").replace("E1|", "E2|")]),
                 saved2([rec2(1, "VENDOR", opp=1, aq=3)])],
    # one execution record id with two contents
    "execution": [saved2([rec2(1, "VENDOR", opp=1, aq=4),
                          exe(2, 1, "confirmed", method="ledger_exact").replace("E1|", "E2|")]),
                  saved2([rec2(1, "VENDOR", opp=1, aq=4),
                          exe(2, 1, "failed", method="ledger_exact").replace("E1|", "E2|")])],
}


@pytest.mark.parametrize("kind", sorted(CONFLICT_CASES))
@pytest.mark.parametrize("reverse", [False, True])
def test_conflicts_stay_out_of_clean_counts_in_either_order(tmp_path, kind, reverse):
    files = CONFLICT_CASES[kind] + [saved2(vendor_ok())]
    order = [files[1], files[0], files[2]] if reverse else files
    db = HistoryDB(tmp_path / f"{kind}{reverse}.db")
    for f in order:
        run(db, f)
    by_action, excluded = clean(db)
    assert by_action == {"VENDOR": {"confirmed": 1}}       # only the clean sale
    assert sum(excluded.values()) == 1
    assert excluded[f"conflicting_{kind}"] == 1
    assert db.conn.execute("SELECT COUNT(*) FROM dj_conflict").fetchone()[0] >= 1   # kept
    db.close()


def test_a_contradicted_opportunity_counts_as_conflict_not_as_its_shown_end(db):
    run(db, CONFLICT_CASES["closure"][0])
    run(db, CONFLICT_CASES["closure"][1])
    cov = dj.coverage(db.conn, "eu", T0 - 3600, T0 + 3600)
    assert cov["opportunities"] == {"conflict": 1}
    assert state(db)[:3] == ("conflict", "vendor", d(1))   # display convention only
    assert "display convention" in cov["conflict_note"]
    assert cov["operationally_unvalidated_actions"] == ["VENDOR", "DISENCHANT"]


def test_incompatible_execution_is_excluded_from_clean_counts(db):
    run(db, saved2([rec2(1, "VENDOR", opp=1, aq=4),
                    exe(2, 1, "confirmed", method="spellcast").replace("E1|", "E2|")]))
    by_action, excluded = clean(db)
    assert by_action == {} and excluded["incompatible_execution"] == 1
