"""PR 9: the one post <-> mail reconciliation and versioned outcomes
(outcomes.py, docs/audit/19)."""

import itertools
import random

import pytest

from auction_forever import dbfiles, migrations
from auction_forever import outcomes as oc
from auction_forever.history import HistoryDB
from auction_forever.outcomes import Mail, Post

T0 = 1_797_000_000
H = 3600


def post(n, at=T0, qty=5, unit=100, dur=24, item=2589, sfx="", aid=None, dep=40, char="Jhul",
         decision=None, market=None, realm=None):
    return Post(f"{char}|{at}|{item}|{qty}|{unit}|n.{n}", char, at, item, sfx, qty, unit, dur,
                dep, aid, decision, market, realm)


def mail(n, at, outcome="expired", qty=5, unit=None, item=2589, sfx="", aid=None, char="Jhul",
         gross=None, cut=None, realm=None, house=None, imported=None, no_price=False,
         deposit=None):
    if outcome == "sold" and unit is None and not no_price:
        unit = 100
    if outcome == "sold" and gross is None and unit is not None:
        gross = unit * qty
        cut = gross * 5 // 100
    return Mail(f"{char}|m{n}", char, at, outcome, item, sfx, qty, unit, gross, cut, aid,
                realm, None, house, imported if imported is not None else at, deposit)


def classes(rec):
    return {k: (m.match, m.candidates) for k, m in rec.matches.items()}


# -- match classes ---------------------------------------------------------------------------
def test_an_expiry_mail_goes_to_the_post_whose_listing_ended_then():
    a, b = post(1, at=T0), post(2, at=T0 + 3 * H)          # same item, quantity and price
    rec = oc.reconcile([a, b], [mail(1, T0 + 3 * H + 24 * H + 30)])
    assert classes(rec) == {"Jhul|m1": ("unique", (b.key,))}
    assert rec.links == [(b.key, "Jhul|m1", 5, "unique", "expiry_time")]


def test_two_identical_posts_leave_the_expiry_mail_ambiguous():
    a, b = post(1), post(2)
    rec = oc.reconcile([a, b], [mail(1, T0 + 24 * H + 20)])
    m = rec.matches["Jhul|m1"]
    assert (m.match, set(m.candidates), m.units) == ("ambiguous", {a.key, b.key}, 0)
    assert rec.links == []                                  # no unit is given


def test_ids_are_neither_evidence_for_nor_against_a_pairing_by_default():
    # the post's id is the game client's, the mail's an API id found by matching:
    # not known to be one namespace (review P0-41)
    a, b = post(1, aid=77), post(2, aid=None)
    rec = oc.reconcile([a, b], [mail(1, T0 + H, "sold", aid=77)])
    assert rec.matches["Jhul|m1"].match == "ambiguous"       # no "exact" from equal numbers
    rec = oc.reconcile([a], [mail(1, T0 + H, "sold", aid=99)])
    assert classes(rec) == {"Jhul|m1": ("unique", (a.key,))}  # another number excludes nothing


def test_with_one_namespace_an_id_is_exact_only_when_nothing_contradicts_it():
    a, b = post(1, aid=77), post(2, aid=None)
    rec = oc.reconcile([a, b], [mail(1, T0 + H, "sold", aid=77)], ids=True)
    assert classes(rec) == {"Jhul|m1": ("exact", (a.key,))}
    rec = oc.reconcile([a], [mail(1, T0 + H, "sold", aid=99)], ids=True)
    assert rec.matches["Jhul|m1"].reason == "auction_id"
    for bad, rule in ((mail(1, T0 + 80 * H, "sold", aid=77), "window"),
                      (mail(1, T0 + H, "sold", aid=77, sfx="of the Bear"), "suffix"),
                      (mail(1, T0 + H, "sold", aid=77, unit=150), "price"),
                      (mail(1, T0 + H, "sold", aid=77, qty=9), "quantity")):
        m = oc.reconcile([a], [bad], ids=True).matches["Jhul|m1"]
        assert (m.match, m.reason) == ("unknown", f"id_contradicted:{rule}")


def test_competing_exact_mails_are_never_given_by_first_fit():
    a = post(1, aid=77, qty=5)
    ms = [mail(1, T0 + H, "sold", aid=77, qty=3), mail(2, T0 + 2 * H, "sold", aid=77, qty=3)]
    rec = oc.reconcile([a], ms, ids=True)
    assert {m.match for m in rec.matches.values()} == {"ambiguous"}
    assert {m.reason for m in rec.matches.values()} == {"id_contended"}
    assert rec.links == []
    shared = [a, post(2, aid=77)]
    assert oc.reconcile(shared, ms[:1], ids=True).matches["Jhul|m1"].reason == "id_shared"


def test_the_same_character_name_on_another_realm_is_another_character():
    a = post(1, realm="Firemaw")
    m = oc.reconcile([a], [mail(1, T0 + 24 * H, realm="Golemagg")]).matches["Jhul|m1"]
    assert (m.match, m.reason) == ("unknown", "realm")
    m = oc.reconcile([a], [mail(1, T0 + 24 * H, realm="")]).matches["Jhul|m1"]
    assert m.match == "unique"                                 # unknown realm: not a contradiction


def test_a_mail_from_another_house_never_fits():
    a = post(1, market="pve_horde")
    m = oc.reconcile([a], [mail(1, T0 + 24 * H, house="Alliance")]).matches["Jhul|m1"]
    assert (m.match, m.reason) == ("unknown", "house")
    for label in ("Horde", None):
        assert oc.reconcile([a], [mail(1, T0 + 24 * H, house=label)]).matches[
            "Jhul|m1"].match == "unique"


def test_a_sale_mail_without_price_is_not_price_evidence():
    a = post(1)
    rec = oc.reconcile([a], [mail(1, T0 + H, "sold", no_price=True)])
    m = rec.matches["Jhul|m1"]
    assert (m.match, m.basis) == ("unique", "window_no_price")
    o = oc.post_outcome(a, rec.by_post()[a.key], {"Jhul|m1": mail(1, T0 + H, "sold",
                                                                  no_price=True)}, 0, T0 + 30 * H)
    assert o["gross"] is None and o["cut"] is None              # unknown money, never zero


def test_full_and_residual_expiries_are_told_apart():
    a = post(1, qty=10)
    ms = [mail(1, T0 + 2 * H, "sold", qty=4), mail(2, T0 + 24 * H + 5, qty=6)]
    rec = oc.reconcile([a], ms)
    o = oc.post_outcome(a, rec.by_post()[a.key], {m.key: m for m in ms}, 0, T0 + 30 * H)
    assert o["expiry_kind"] == "residual"
    b = post(2)
    m = mail(3, T0 + 24 * H + 5)
    rec = oc.reconcile([b], [m])
    assert oc.post_outcome(b, rec.by_post()[b.key], {m.key: m}, 0, T0 + 30 * H)[
        "expiry_kind"] == "full"


def test_the_suffix_must_match():
    a = post(1, item=15235, sfx="of the Boar", qty=1)
    rec = oc.reconcile([a], [mail(1, T0 + 24 * H, qty=1, item=15235, sfx="of the Eagle")])
    assert rec.matches["Jhul|m1"].match == "unknown"
    assert rec.matches["Jhul|m1"].reason == "no_post"
    assert oc.why_not(mail(1, T0 + 24 * H, qty=1, item=15235, sfx="of the Eagle"), a) == "suffix"


def test_an_expiry_mail_far_from_the_end_of_the_listing_is_not_paired():
    a = post(1)
    rec = oc.reconcile([a], [mail(1, T0 + 10 * H)])          # 14 h before it ended
    assert (rec.matches["Jhul|m1"].match, rec.matches["Jhul|m1"].reason) == (
        "unknown", "expiry_time")


def test_a_post_of_unknown_duration_never_takes_an_expiry_mail():
    rec = oc.reconcile([post(1, dur=None)], [mail(1, T0 + 24 * H)])
    assert rec.matches["Jhul|m1"].reason == "duration_unknown"


def test_a_mail_without_item_is_unknown():
    m = mail(1, T0 + 24 * H, item=None)
    assert oc.reconcile([post(1)], [m]).matches["Jhul|m1"].reason == "no_item"


def test_partial_sales_then_the_rest_expires():
    a = post(1, qty=20)
    ms = [mail(1, T0 + 2 * H, "sold", qty=5), mail(2, T0 + 5 * H, "sold", qty=5),
          mail(3, T0 + 24 * H + 10, "expired", qty=10)]
    rec = oc.reconcile([a], ms)
    assert [m.match for m in rec.matches.values()] == ["unique"] * 3
    o = oc.post_outcome(a, rec.by_post()[a.key], {m.key: m for m in ms}, 0, T0 + 30 * H)
    assert (o["sold_qty"], o["expired_qty"], o["pending_qty"], o["unresolved_qty"]) == (
        10, 10, 0, 0)
    assert (o["gross"], o["cut"], o["deposit_lost"], o["deposit_returned"]) == (1000, 50, 20, 20)
    assert o["evidence"] == "unique"


def test_units_taken_make_another_mail_unique():
    # m1 (its expiry time) fits only post a; then a has no room left and m2 can only be b's
    a, b = post(1), post(2, at=T0 + 60, dur=48)
    ms = [mail(1, T0 + 24 * H + 5), mail(2, T0 + 2 * H, "sold")]
    rec = oc.reconcile([a, b], ms)
    assert classes(rec) == {"Jhul|m1": ("unique", (a.key,)), "Jhul|m2": ("unique", (b.key,))}


def test_two_mails_contending_for_one_post_stay_ambiguous():
    a = post(1, qty=5)
    ms = [mail(1, T0 + H, "sold", qty=5), mail(2, T0 + 2 * H, "sold", qty=5)]
    rec = oc.reconcile([a], ms)
    assert {m.match for m in rec.matches.values()} == {"ambiguous"}
    assert rec.links == []


def test_the_result_does_not_depend_on_the_input_order():
    posts = [post(1), post(2, at=T0 + 600), post(3, at=T0 + 3 * H, aid=5), post(4, qty=10)]
    mails = [mail(1, T0 + 24 * H + 5), mail(2, T0 + H, "sold", aid=5),
             mail(3, T0 + 2 * H, "sold", qty=3), mail(4, T0 + 24 * H + 610),
             mail(5, T0 + 24 * H + 30, qty=10)]
    ref = oc.reconcile(posts, mails)
    rnd = random.Random(1)
    for _ in range(20):
        ps, ms = posts[:], mails[:]
        rnd.shuffle(ps)
        rnd.shuffle(ms)
        rec = oc.reconcile(ps, ms)
        assert classes(rec) == classes(ref)
        assert sorted(rec.links) == sorted(ref.links)


# -- point in time ----------------------------------------------------------------------------
def test_an_outcome_never_uses_a_mail_received_after_its_horizon():
    a = post(1, qty=5, dur=48)
    ms = [mail(1, T0 + 30 * H, "sold")]                      # 30 h: after the 24 h horizon
    at24 = oc.outcomes_at([a], ms, 24, now=T0 + 400 * H)[a.key]
    at72 = oc.outcomes_at([a], ms, 72, now=T0 + 400 * H)[a.key]
    assert at24["sold_qty"] == 0 and at24["evidence_vintage"] is None
    assert at72["sold_qty"] == 5 and at72["evidence_vintage"] == T0 + 30 * H


def test_a_later_post_does_not_change_an_earlier_horizon():
    a, b = post(1), post(2, at=T0 + 30 * H)
    m = mail(1, T0 + 24 * H + 5)
    at24 = oc.outcomes_at([a, b], [m], 24, now=T0 + 400 * H)
    assert at24[a.key]["expired_qty"] == 0                   # the mail came 5 s after 24 h
    at72 = oc.outcomes_at([a, b], [m], 72, now=T0 + 400 * H)
    assert at72[a.key]["expired_qty"] == 5


def test_units_with_no_mail_after_the_listing_are_unresolved_not_zero():
    a = post(1)
    o = oc.outcomes_at([a], [], 72, now=T0 + 400 * H)[a.key]
    assert (o["unresolved_qty"], o["evidence"], o["deposit_lost"]) == (5, "unknown", 0)
    o = oc.outcomes_at([a], [], 72, now=T0 + 2 * H)[a.key]
    assert (o["pending_qty"], o["evidence"]) == (5, "pending")


def test_unknown_deposit_stays_unknown():
    a = post(1, dep=None)
    o = oc.outcomes_at([a], [mail(1, T0 + 24 * H)], 72, now=T0 + 400 * H)[a.key]
    assert (o["deposit_lost"], o["deposit_returned"]) == (None, None)


# -- database: versions, decisions, migration ------------------------------------------------
@pytest.fixture
def db(tmp_path):
    d = HistoryDB(tmp_path / "history.db")
    yield d
    d.close()


def put_post(db, p: Post, ident=None):
    ident = ident or p.key.rsplit("|", 1)[1]
    db.conn.execute(
        "INSERT INTO my_posts (region, character, posted_at, item_id, suffix, quantity,"
        " unit_price, duration_h, deposit, imported_at, ident, auction_id, id_match,"
        " decision_id, realm, market) VALUES ('eu',?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (p.character, p.posted_at, p.item_id, p.suffix, p.quantity, p.unit_price, p.duration_h,
         p.deposit, T0, ident, p.client_id, "single" if p.client_id else None, p.decision_id,
         p.realm, p.market))


def put_mail(db, m: Mail):
    db.conn.execute(
        "INSERT INTO my_auction_results (region, character, mail_key, received_at, outcome,"
        " item_id, suffix, quantity, unit_price, gross, cut, auction_id, imported_at)"
        " VALUES ('eu',?,?,?,?,?,?,?,?,?,?,?,?)",
        (m.character, m.key.split("|", 1)[1], m.received_at, m.outcome, m.item_id, m.suffix,
         m.quantity, m.unit_price, m.gross, m.cut, m.api_id, m.imported_at or T0))


def versions(db, table="post_outcome"):
    return db.conn.execute(f"SELECT * FROM {table} ORDER BY 1, 2, 3, 4").fetchall()


def test_versions_are_append_only_and_added_only_on_change(db):
    put_post(db, post(1))
    oc.update(db.conn, "eu", now=T0 + 3 * H)
    first = versions(db)
    assert {r[3] for r in first} == {1}
    assert oc.update(db.conn, "eu", now=T0 + 3 * H)["post_versions"] == 0   # nothing new
    put_mail(db, mail(1, T0 + 24 * H + 10))                  # the expiry mail arrives
    c = oc.update(db.conn, "eu", now=T0 + 30 * H)
    assert c["post_versions"] == 2                           # 72 h and 168 h change
    after = versions(db)
    assert after[:len(first)] == first or set(first) <= set(after)          # old rows kept
    latest = {r["horizon_h"]: r for r in oc.latest_post_outcomes(db.conn, "eu", 72)}
    assert latest[72]["expired_qty"] == 5 and latest[72]["reason"] == "late_evidence"
    assert latest[72]["version"] == 2


def test_a_code_change_adds_a_pairing_fix_version(db):
    put_post(db, post(1))
    put_mail(db, mail(1, T0 + 24 * H + 10))
    oc.update(db.conn, "eu", now=T0 + 30 * H)
    oc.update(db.conn, "eu", now=T0 + 31 * H, code_version="pairing-next")
    reasons = [r for (r,) in db.conn.execute(
        "SELECT reason FROM post_outcome WHERE horizon_h = 72 ORDER BY version")]
    assert reasons == ["first", "pairing_fix"]
    changes = [r for (r,) in db.conn.execute(
        "SELECT change FROM mail_reconciliation ORDER BY version")]
    assert changes == ["first", "pairing_fix"]


def test_a_provisional_outcome_is_never_frozen_by_a_late_run(db):
    # review P0-43: the run after the freeze point must still write the mature figures
    put_post(db, post(1))
    oc.update(db.conn, "eu", now=T0 + 2 * H)                 # every horizon provisional
    assert {r for (r,) in db.conn.execute("SELECT state FROM post_outcome")} == {"provisional"}
    put_mail(db, mail(1, T0 + 24 * H + 10))
    c = oc.update(db.conn, "eu", now=T0 + (72 + 7 * 24 + 1) * H)   # a missed week of runs
    assert c["frozen"] == 0
    rows = dict(db.conn.execute("SELECT horizon_h || ':' || version, state || ':' || reason"
                                " FROM post_outcome").fetchall())
    assert rows["24:2"] == "frozen:matured"                  # same figures, a later state
    assert rows["72:2"] == "frozen:late_evidence"            # the expiry is now in it
    assert rows["168:2"] == "mature:late_evidence"
    # a frozen (mature-computed) version stays when later evidence would change it
    put_post(db, post(2))                                    # the expiry mail now fits two posts
    c = oc.update(db.conn, "eu", now=T0 + 250 * H)
    assert c["frozen"] == 1                                  # 72 h of post 1 (24 h: no change)
    latest = {r["horizon_h"]: r for h in (24, 72, 168)
              for r in oc.latest_post_outcomes(db.conn, "eu", h)
              if r["post_key"] == post(1).key}
    assert (latest[72]["version"], latest[72]["expired_qty"]) == (2, 5)
    assert latest[168]["evidence"] == "ambiguous"            # not frozen yet: recomputed
    assert db.conn.execute("SELECT match FROM mail_reconciliation ORDER BY version DESC"
                           " LIMIT 1").fetchone() == ("ambiguous",)


def journal(db, rows, executions=()):
    db.conn.executemany(
        "INSERT INTO dj_decision (region, decision_id, install, session, seq, journal_version,"
        " character, at, imported_at, item_id, action, action_qty, action_price, dispatch,"
        " exec_status, opp_units, link_method, continuity, opportunity_id, raw)"
        " VALUES ('eu',?,'i','s',?,2,'Jhul',?,?,?,?,?,?,?,?,?,?,?,?,'')", rows)
    db.conn.executemany(
        "INSERT INTO dj_execution (region, record_id, install, session, seq, decision_id, at,"
        " result, method, imported_at, raw) VALUES ('eu',?,'i','s',?,?,?,?,?,?,'')", executions)


def dec(did, seq, item, action, aq, ap, status, units, dispatch="sent", at=T0, link=None,
        continuity=None, opp=None):
    return (did, seq, at, at, item, action, aq, ap, dispatch, status, units, link, continuity,
            opp or f"o{seq}")


def test_decisions_get_their_outcomes(db):
    put_post(db, post(1, decision="i:s:1"))
    put_mail(db, mail(1, T0 + 2 * H, "sold"))
    journal(db, [dec("i:s:1", 1, 2589, "POST", 5, 100, "confirmed", 5, link="explicit"),
                 dec("i:s:2", 2, 5471, "VENDOR", 7, 30, "confirmed", 7),
                 dec("i:s:3", 3, 5471, "VENDOR", 7, 30, "reversed", 7),
                 dec("i:s:4", 4, 1608, "DISENCHANT", 1, None, "confirmed", 1),
                 dec("i:s:5", 5, 7909, "WAIT", 2, None, "not_sent", 2, dispatch=None),
                 dec("i:s:6", 6, 7909, "WAIT", 2, None, "not_sent", 2, dispatch=None,
                     continuity="interrupted")],
            [("e1", 11, "i:s:2", T0 + 60, "confirmed", "ledger_exact", T0),
             ("e2", 12, "i:s:3", T0 + 60, "confirmed", "ledger_exact", T0),
             ("e3", 13, "i:s:3", T0 + 120, "reversed", "buyback", T0),
             ("e4", 14, "i:s:4", T0 + 30, "confirmed", "spellcast", T0)])
    oc.update(db.conn, "eu", now=T0 + 200 * H)
    got = {d: (s, g, v, de, held, ev, val) for d, s, g, v, de, held, ev, val in db.conn.execute(
        "SELECT decision_id, sold_qty, gross, vendor_gold, de_value, held_qty, evidence,"
        " validation FROM dj_outcome WHERE horizon_h = 72")}
    un = "operationally_unvalidated"
    assert got == {"i:s:1": (5, 500, None, None, None, "unique", None),
                   "i:s:2": (7, None, 210, None, None, "exact", un),
                   "i:s:3": (0, None, 0, None, None, "exact", un),
                   "i:s:4": (None, None, None, None, None, "exact", un),   # never a value
                   "i:s:5": (None, None, None, None, 2, "inferred", None),
                   "i:s:6": (None, None, None, None, None, "unknown", None)}


def test_a_later_buyback_never_changes_an_earlier_horizon(db):
    journal(db, [dec("i:s:2", 2, 5471, "VENDOR", 7, 30, "reversed", 7)],
            [("e1", 11, "i:s:2", T0 + 60, "confirmed", "ledger_exact", T0),
             ("e2", 12, "i:s:2", T0 + 30 * H, "reversed", "buyback", T0 + 30 * H)])
    oc.update(db.conn, "eu", now=T0 + 200 * H)
    got = dict(db.conn.execute("SELECT horizon_h, vendor_gold || ':' || exec_status_at FROM"
                               " dj_outcome"))
    assert got == {24: "210:confirmed", 72: "0:reversed", 168: "0:reversed"}
    # an execution record after the run (a future one) is not used either
    db.conn.execute("DELETE FROM dj_outcome")
    oc.update(db.conn, "eu", now=T0 + 2 * H)
    assert dict(db.conn.execute("SELECT horizon_h, exec_status_at FROM dj_outcome")) == {
        24: "confirmed", 72: "confirmed", 168: "confirmed"}


@pytest.mark.parametrize("kind", ["decision", "execution", "closure", "incompatible",
                                  "ambiguous_link"])
def test_contradicted_decisions_have_no_outcome_values(db, kind):
    # review P0-46: the PR 8 conflict rules, reused (decisionjournal.decision_conflicts)
    put_post(db, post(1, decision="i:s:1"))
    put_mail(db, mail(1, T0 + 2 * H, "sold"))
    journal(db, [dec("i:s:1", 1, 2589, "POST", 5, 100, "confirmed", 5,
                     link="ambiguous" if kind == "ambiguous_link" else "explicit", opp="o1")],
            [("e1", 11, "i:s:1", T0 + 5, "confirmed", "single", T0)])
    if kind == "decision":
        db.conn.execute("INSERT INTO dj_conflict (region, record_id, payload_hash, kind, raw,"
                        " found_at) VALUES ('eu','i:s:1','h','decision','x',?)", (T0,))
    elif kind == "execution":
        db.conn.execute("INSERT INTO dj_conflict (region, record_id, payload_hash, kind, raw,"
                        " found_at) VALUES ('eu','e1','h','execution','x',?)", (T0,))
    elif kind == "closure":
        db.conn.execute("INSERT INTO dj_opportunity (region, opportunity_id, install,"
                        " character, item_id, opened_at, state, close_decision_id) VALUES"
                        " ('eu','o1','i','Jhul',2589,?,'conflict','i:s:1')", (T0,))
    elif kind == "incompatible":
        db.conn.execute("UPDATE dj_decision SET exec_compatible = 0")
    oc.update(db.conn, "eu", now=T0 + 200 * H)
    rows = db.conn.execute("SELECT evidence, sold_qty, gross FROM dj_outcome").fetchall()
    assert {r[0] for r in rows} == {"conflict"} and {r[1:] for r in rows} == {(None, None)}


def test_several_posts_naming_one_decision_are_a_conflict(db):
    put_post(db, post(1, decision="i:s:1"))
    put_post(db, post(2, at=T0 + H, decision="i:s:1"))
    journal(db, [dec("i:s:1", 1, 2589, "POST", 5, 100, "confirmed", 5, link="explicit")])
    oc.update(db.conn, "eu", now=T0 + 200 * H)
    rows = db.conn.execute("SELECT evidence, pair_method, links FROM dj_outcome").fetchall()
    assert {r[:2] for r in rows} == {("conflict", "several_posts")}
    assert all(r[2].count("post=") == 2 for r in rows)       # both kept, neither chosen


def test_a_decision_outcome_names_the_post_version_it_comes_from(db):
    put_post(db, post(1, decision="i:s:1"))
    journal(db, [dec("i:s:1", 1, 2589, "POST", 5, 100, "confirmed", 5, link="explicit")])
    oc.update(db.conn, "eu", now=T0 + 2 * H)
    put_mail(db, mail(1, T0 + 3 * H, "sold"))
    oc.update(db.conn, "eu", now=T0 + 100 * H)
    for h in oc.HORIZONS:
        post_v = [r["version"] for r in oc.latest_post_outcomes(db.conn, "eu", h)][0]
        (links,) = db.conn.execute(
            "SELECT links FROM dj_outcome WHERE horizon_h=? ORDER BY version DESC LIMIT 1",
            (h,)).fetchone()
        assert links == f"post={post(1).key}#v{post_v}"


def test_mails_imported_after_the_cutoff_are_counted_as_late(db):
    put_post(db, post(1))
    put_mail(db, mail(1, T0 + 20 * H, "sold", imported=T0 + 40 * H))
    oc.update(db.conn, "eu", now=T0 + 100 * H)
    (o,) = [r for r in oc.latest_post_outcomes(db.conn, "eu", 24)]
    assert (o["sold_qty"], o["late_imported_qty"]) == (5, 5)
    assert o["reconstruction"] == "event_time_retrospective"
    assert (o["evidence_vintage"], o["evidence_available_at"]) == (T0 + 20 * H, T0 + 40 * H)


def test_a_replay_at_an_earlier_time_ignores_later_mails(db):
    put_post(db, post(1))
    put_mail(db, mail(1, T0 + 20 * H, "sold"))
    oc.update(db.conn, "eu", now=T0 + 10 * H)                # the mail is in the database already
    (o,) = oc.latest_post_outcomes(db.conn, "eu", 24)
    assert (o["sold_qty"], o["pending_qty"], o["state"]) == (0, 5, "provisional")


def test_the_run_manifest_names_the_journal_and_the_policy(db):
    put_post(db, post(1))
    oc.update(db.conn, "eu", now=T0 + 2 * H)
    journal(db, [dec("i:s:9", 9, 5471, "VENDOR", 7, 30, "awaiting", 7)])
    oc.update(db.conn, "eu", now=T0 + 3 * H)
    runs = db.conn.execute("SELECT inputs_hash, policy_version, summary FROM outcome_runs"
                           " ORDER BY run_at").fetchall()
    assert runs[0][0] != runs[1][0]                          # the journal changed the inputs
    import json
    s = json.loads(runs[1][2])
    assert s["params"]["policy"] == oc.POLICY_VERSION and s["journal_hash"]
    assert s["conservation"]["ok"] is True


def test_per_post_cutoffs_can_put_one_mail_on_two_posts_but_money_counts_it_once(db):
    # review P0-42: m1 is a's at a's 24 h cutoff (b not posted yet) and b's at b's cutoff
    a = post(1, dur=48)
    b = post(2, at=T0 + 24 * H + 300, dur=8)
    m1 = mail(1, T0 + 24 * H - 100, "sold")                  # 400 s before b: fits b too
    m2 = mail(2, T0 + 48 * H + 5)                            # a's expiry: a is then full
    for p in (a, b):
        put_post(db, p)
    for m in (m1, m2):
        put_mail(db, m)
    oc.update(db.conn, "eu", now=T0 + 200 * H)
    at24 = {r["post_key"]: r for r in oc.latest_post_outcomes(db.conn, "eu", 24)}
    assert at24[a.key]["sold_qty"] == 5 and at24[b.key]["sold_qty"] == 5
    assert oc.horizon_overlap(db.conn, "eu", 24)["mails_on_several_posts"] == 1
    from auction_forever import accounting as acc
    r = acc.report(db.conn, "eu", T0 - H, T0 + 100 * H, horizon_h=24, cutoff=T0 + 200 * H)
    assert r["conservation"]["ok"] and r["realized"]["totals"]["sold_qty"] == 5


def test_repeated_updates_are_idempotent(db):
    for n, p in enumerate([post(1), post(2, at=T0 + 3 * H), post(3, aid=9)]):
        put_post(db, p, ident=f"n.{n}")
    for m in [mail(1, T0 + 27 * H + 5), mail(2, T0 + H, "sold", aid=9)]:
        put_mail(db, m)
    oc.update(db.conn, "eu", now=T0 + 100 * H)
    before = [versions(db, t) for t in ("post_outcome", "mail_reconciliation", "dj_outcome")]
    for _ in range(3):
        c = oc.update(db.conn, "eu", now=T0 + 100 * H)
        assert (c["post_versions"], c["mail_versions"]) == (0, 0)
    assert [versions(db, t) for t in ("post_outcome", "mail_reconciliation",
                                      "dj_outcome")] == before


def test_migration_25_is_additive(tmp_path):
    path = tmp_path / "history.db"
    db = HistoryDB(path)
    c = db.conn
    c.execute("INSERT INTO dj_outcome (region, decision_id, horizon_h, version, evidence,"
              " reason, computed_at) VALUES ('eu','d',24,1,'unknown','first',1)")
    schema = dbfiles.schema_of(c, "dj_outcome")
    for name in migrations.DJ25_OUTCOME:
        c.execute(f"ALTER TABLE {schema}.dj_outcome DROP COLUMN {name.split()[0]}")
    c.execute("UPDATE meta SET value='24' WHERE key='schema_version'")
    c.commit()
    before = c.execute("SELECT * FROM dj_outcome").fetchall()
    db.close()
    db = HistoryDB(path)
    c = db.conn
    assert migrations.version(c) == migrations.latest()
    after = c.execute("SELECT * FROM dj_outcome").fetchall()
    assert [r[:len(before[0])] for r in after] == before
    assert migrations.apply(c) == []
    db.close()


# -- the old pairings ---------------------------------------------------------------------
def test_old_pairings_give_an_expiry_mail_to_the_first_post_and_the_difference_is_explained():
    a, b = post(1, at=T0), post(2, at=T0 + H)
    m = mail(1, T0 + H + 24 * H + 30)                        # in both posts' windows
    out = oc.compare_legacy([a, b], [m])
    for name in ("a", "b"):
        assert out[name]["material"] == 2                    # a lost it, b gained it
        assert out[name]["unexplained"] == 0
    assert out["a"]["reasons"] == {"new:unique_elsewhere:expiry_time": 1,
                                   "old:given_to_another_post": 1}


@pytest.mark.parametrize("perm", list(itertools.permutations(range(3))))
def test_compare_is_deterministic(perm):
    ps = [post(1), post(2, at=T0 + 3 * H), post(3, qty=10)]
    ms = [mail(1, T0 + 27 * H + 1), mail(2, T0 + H, "sold", qty=4)]
    ref = oc.compare_legacy(ps, ms)
    got = oc.compare_legacy([ps[i] for i in perm], ms)
    assert {k: ref[k]["reasons"] for k in "ab"} == {k: got[k]["reasons"] for k in "ab"}


# -- final review: P0-48 API links --------------------------------------------------------
def house_mail(db, n, char="Jhul", realm="Firemaw", house=7, label="Horde"):
    db.conn.execute(
        "INSERT INTO my_auction_results (region, character, mail_key, received_at, outcome,"
        " item_id, suffix, quantity, unit_price, realm, house_id, house_label, imported_at)"
        " VALUES ('eu',?,?,?,'expired',1,'',1,NULL,?,?,?,?)",
        (char, f"h{n}", T0 - 100 * H, realm, house, label, T0))


def auction(db, aid, house=7, at=T0 + 300, qty=5, unit=100, item=2589, outcome="expired"):
    db.conn.execute(
        "INSERT INTO auctions (region, house_id, auction_id, item_id, unit_price,"
        " start_quantity, quantity, first_seen, last_seen, outcome, suffix) VALUES"
        " ('eu',?,?,?,?,?,?,?,?,?,'')", (house, aid, item, unit, qty, qty, at, at + H, outcome))


def test_api_uniqueness_counts_every_post_that_lists_the_auction(db):
    house_mail(db, 1)
    auction(db, 100, at=T0 + 6600)
    auction(db, 101, at=T0 + 10000)
    a = post(1, market="pve_horde", realm="Firemaw")                   # sees 100 only
    b = post(2, at=T0 + 7000, market="pve_horde", realm="Firemaw")     # sees both auctions
    links = oc.api_links(db.conn, "eu", [a, b])
    assert links[a.key][0] == "ambiguous" and links[b.key][0] == "ambiguous"
    # only the sample given: a alone looks unique, which is why the universe is passed
    assert oc.api_links(db.conn, "eu", [a])[a.key][:2] == ("unique", (7, 100))


def test_api_houses_follow_the_posts_market_and_realm(db):
    house_mail(db, 1, house=7, label="Horde")
    house_mail(db, 2, house=8, label="Alliance")
    house_mail(db, 3, house=9, label="Horde", realm="Outland")
    auction(db, 100, house=8)
    auction(db, 101, house=9)
    p = post(1, market="pve_horde", realm="Firemaw")
    assert oc.api_links(db.conn, "eu", [p])[p.key][0] == "none"       # houses 8, 9 excluded
    q = post(2, char="Nobody", market="pve_horde")
    assert oc.api_links(db.conn, "eu", [q])[q.key][0] == "no_house"   # unknown stays unknown


# -- final review: §5 clean datasets and the write guard ------------------------------------
def test_a_conflict_found_later_excludes_frozen_outcomes_from_clean_data(db):
    put_post(db, post(1, decision="i:s:1"))
    put_mail(db, mail(1, T0 + 2 * H, "sold"))
    journal(db, [dec("i:s:1", 1, 2589, "POST", 5, 100, "confirmed", 5, link="explicit")])
    oc.update(db.conn, "eu", now=T0 + 400 * H)                         # every horizon frozen
    clean = oc.clean_outcomes(db.conn, "eu", 24)
    assert len(clean["posts"]) == 1 and len(clean["decisions"]) == 1
    before = versions(db)
    db.conn.execute("INSERT INTO dj_conflict (region, record_id, payload_hash, kind, raw,"
                    " found_at) VALUES ('eu','i:s:1','x','decision','',?)", (T0 + 401 * H,))
    clean = oc.clean_outcomes(db.conn, "eu", 24)
    assert clean["posts"] == [] and clean["decisions"] == []
    assert clean["excluded"] == {"decision_conflicted_later_frozen": 1,
                                 "post_of_a_conflicted_decision_frozen": 1}
    oc.update(db.conn, "eu", now=T0 + 402 * H)
    assert versions(db) == before                                      # frozen rows untouched


def test_the_write_guard_sees_journal_fields_and_stored_versions(db):
    put_post(db, post(1, decision="i:s:1"))
    journal(db, [dec("i:s:1", 1, 2589, "POST", 5, 100, "confirmed", 5, link="explicit")])
    pl = oc.plan(db.conn, "eu", now=T0 + 10 * H)
    assert oc.guard(db.conn, "eu") == pl.guard
    db.conn.execute("UPDATE dj_decision SET dispatch = 'failed'")      # a journal field used
    assert oc.guard(db.conn, "eu") != pl.guard
    pl = oc.plan(db.conn, "eu", now=T0 + 10 * H)
    oc.write(db.conn, pl)                                              # stored versions change
    assert oc.guard(db.conn, "eu") != pl.guard
