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
         decision=None):
    return Post(f"{char}|{at}|{item}|{qty}|{unit}|n.{n}", char, at, item, sfx, qty, unit, dur,
                dep, aid, decision)


def mail(n, at, outcome="expired", qty=5, unit=None, item=2589, sfx="", aid=None, char="Jhul",
         gross=None, cut=None):
    if outcome == "sold" and unit is None:
        unit = 100
    if outcome == "sold" and gross is None:
        gross = unit * qty
        cut = gross * 5 // 100
    return Mail(f"{char}|m{n}", char, at, outcome, item, sfx, qty, unit, gross, cut, aid)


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


def test_a_sale_with_the_posts_auction_id_is_exact():
    a, b = post(1, aid=77), post(2, aid=None)
    rec = oc.reconcile([a, b], [mail(1, T0 + H, "sold", aid=77)])
    assert classes(rec) == {"Jhul|m1": ("exact", (a.key,))}


def test_a_sale_with_another_id_never_fits_a_post_with_a_trusted_id():
    a = post(1, aid=77)
    rec = oc.reconcile([a], [mail(1, T0 + H, "sold", aid=99)])
    assert rec.matches["Jhul|m1"].match == "unknown"
    assert rec.matches["Jhul|m1"].reason == "auction_id"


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
    # m1 fits only post a (exact id); then a has no room left and m2 can only be b's
    a, b = post(1, aid=7), post(2, at=T0 + 60)
    ms = [mail(1, T0 + H, "sold", aid=7), mail(2, T0 + 2 * H, "sold")]
    rec = oc.reconcile([a, b], ms)
    assert classes(rec) == {"Jhul|m1": ("exact", (a.key,)), "Jhul|m2": ("unique", (b.key,))}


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


def put_post(db, p: Post, ident="n.0"):
    db.conn.execute(
        "INSERT INTO my_posts (region, character, posted_at, item_id, suffix, quantity,"
        " unit_price, duration_h, deposit, imported_at, ident, auction_id, id_match,"
        " decision_id) VALUES ('eu',?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (p.character, p.posted_at, p.item_id, p.suffix, p.quantity, p.unit_price, p.duration_h,
         p.deposit, T0, ident, p.auction_id, "single" if p.auction_id else None, p.decision_id))


def put_mail(db, m: Mail):
    db.conn.execute(
        "INSERT INTO my_auction_results (region, character, mail_key, received_at, outcome,"
        " item_id, suffix, quantity, unit_price, gross, cut, auction_id, imported_at)"
        " VALUES ('eu',?,?,?,?,?,?,?,?,?,?,?,?)",
        (m.character, m.key.split("|", 1)[1], m.received_at, m.outcome, m.item_id, m.suffix,
         m.quantity, m.unit_price, m.gross, m.cut, m.auction_id, T0))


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
    oc.update(db.conn, "eu", now=T0 + 31 * H, code_version="pairing-2")
    reasons = [r for (r,) in db.conn.execute(
        "SELECT reason FROM post_outcome WHERE horizon_h = 72 ORDER BY version")]
    assert reasons == ["first", "pairing_fix"]
    changes = [r for (r,) in db.conn.execute(
        "SELECT change FROM mail_reconciliation ORDER BY version")]
    assert changes == ["first", "pairing_fix"]


def test_an_outcome_is_frozen_after_its_horizon_plus_7_days(db):
    put_post(db, post(1))
    oc.update(db.conn, "eu", now=T0 + 2 * H)
    put_mail(db, mail(1, T0 + 24 * H + 10))
    c = oc.update(db.conn, "eu", now=T0 + (72 + 7 * 24 + 1) * H)   # 24 and 72 h frozen
    rows = db.conn.execute("SELECT horizon_h, MAX(version) FROM post_outcome GROUP BY 1"
                           ).fetchall()
    assert dict(rows) == {24: 1, 72: 1, 168: 2}
    assert c["frozen"] == 1                                  # 72 h (24 h did not change)
    # the mail's own reconciliation is still recorded
    assert db.conn.execute("SELECT match FROM mail_reconciliation").fetchall() == [("unique",)]


def test_decisions_get_their_outcomes(db):
    put_post(db, post(1, decision="i:s:1"))
    put_mail(db, mail(1, T0 + 2 * H, "sold"))
    db.conn.executemany(
        "INSERT INTO dj_decision (region, decision_id, install, session, seq, journal_version,"
        " character, at, imported_at, item_id, action, action_qty, action_price, exec_status,"
        " opp_units, raw) VALUES ('eu',?,'i','s',?,2,'Jhul',?,?,?,?,?,?,?,?,'')",
        [("i:s:1", 1, T0, T0, 2589, "POST", 5, 100, "confirmed", 5),
         ("i:s:2", 2, T0, T0, 5471, "VENDOR", 7, 30, "confirmed", 7),
         ("i:s:3", 3, T0, T0, 5471, "VENDOR", 7, 30, "reversed", 7),
         ("i:s:4", 4, T0, T0, 1608, "DISENCHANT", 1, None, "confirmed", 1),
         ("i:s:5", 5, T0, T0, 7909, "WAIT", 2, None, "not_applicable", 2)])
    oc.update(db.conn, "eu", now=T0 + 200 * H)
    got = {d: (s, g, v, de, held, ev) for d, s, g, v, de, held, ev in db.conn.execute(
        "SELECT decision_id, sold_qty, gross, vendor_gold, de_value, held_qty, evidence"
        " FROM dj_outcome WHERE horizon_h = 72")}
    assert got == {"i:s:1": (5, 500, None, None, None, "unique"),
                   "i:s:2": (7, None, 210, None, None, "exact"),
                   "i:s:3": (0, None, 0, None, None, "exact"),
                   "i:s:4": (None, None, None, None, None, "exact"),   # never a value
                   "i:s:5": (None, None, None, None, 2, "not_applicable")}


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
    assert migrations.version(c) == 25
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
