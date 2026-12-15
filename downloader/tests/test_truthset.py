"""PR 10C: duplicates and truth-set reconciliation (truthset.py, docs/audit/22).
Offline only: nothing in the app changes, the consumers keep their pairing."""

import json
import random

import pytest

from auction_forever import outcomes as oc
from auction_forever import truthset as ts
from auction_forever.history import HistoryDB, write_tx

from test_history import a
from test_outcomes import H, T0, mail, post, put_mail, put_post


@pytest.fixture
def db(tmp_path):
    d = HistoryDB(tmp_path / "history.db")
    yield d
    d.close()


def key(at, outcome="sold", qty=5, money=475, bid=500, other="Buyer"):
    """A scanner mail key: <at>:<outcome>|<subject>|<money>|<qty>|<bid>|<buyout>|<other>."""
    return f"{at}:{outcome}|Auction successful: Linen|{money}|{qty}|{bid}|0|{other}"


def keyed(m, k):
    m.key = f"{m.character}|{k}"
    return m


# -- conservation and proceeds ----------------------------------------------------------------
def test_conservation_sees_a_mail_on_two_posts_and_a_post_above_its_units():
    p1, p2 = post(1), post(2, at=T0 + 10)
    m = mail(1, T0 + H, "sold")
    good = ts.conservation_of({p1.key: [(m.key, 5)]}, [p1, p2], [m])
    assert good["duplicating"] == 0
    bad = ts.conservation_of({p1.key: [(m.key, 5)], p2.key: [(m.key, 5)]}, [p1, p2], [m])
    assert bad["violations"]["mail_on_several_posts"] == 1
    assert bad["violations"]["mail_gives_more_than_it_has"] == 1
    over = ts.conservation_of({p1.key: [(m.key, 5), (mail(2, T0 + 2 * H, "sold").key, 5)]},
                              [p1], [m, mail(2, T0 + 2 * H, "sold")])
    assert over["violations"]["post_above_its_quantity"] == 1
    money = ts.proceeds({p1.key: [(m.key, 5)], p2.key: [(m.key, 5)]}, [m])
    assert money["mails_attributed_above_their_gross"] == 1 and money["share"] == 2.0


# -- the three pairings on identical inputs --------------------------------------------------
def test_an_ambiguous_expiry_is_forced_by_the_old_pairing_and_kept_by_the_engine(db):
    p1, p2 = post(1), post(2)                      # identical listings in one second
    m = mail(1, T0 + 24 * H + 20)
    for p in (p1, p2):
        put_post(db, p)
    put_mail(db, m)
    out = ts.compute(db.conn, "eu")
    assert out["grades"]["ambiguous"] == 2
    assert out["conservation"]["a"]["mail_units_used"] == 5       # forced on the first post
    assert out["conservation"]["u"]["mail_units_used"] == 0       # never forced
    d = out["differences"]["a"]
    assert d["material"] == 1 and d["by_flag"]["repeated"] == 1
    assert d["unexplained"] == 0


def test_a_suffix_variant_is_told_apart_only_by_the_engine(db):
    """A2-23: the old pairings ignore the suffix."""
    bear = post(1, sfx="of the Bear", item=7529, qty=1, unit=5000)
    eagle = post(2, at=T0 + 60, sfx="of the Eagle", item=7529, qty=1, unit=5000)
    m = mail(1, T0 + 2 * H, "sold", qty=1, unit=5000, item=7529, sfx="of the Eagle")
    for p in (bear, eagle):
        put_post(db, p)
    put_mail(db, m)
    out = ts.compute(db.conn, "eu")
    rows = {r["post_key"]: r for r in _csv(out["_posts_csv"])}
    assert rows[eagle.key]["u_sold"] == "1" and rows[bear.key]["u_sold"] == "0"
    assert rows[bear.key]["a_alloc"] == f"{m.key}:1"              # given to the wrong variant
    assert out["differences"]["a"]["by_flag"]["suffix"] == 2


def api_auction(db, aid, at, qty=5, unit=100, item=2589, sfx=""):
    db.conn.execute(
        "INSERT INTO auctions (region, house_id, auction_id, item_id, unit_price,"
        " start_quantity, quantity, first_seen, last_seen, ended_at, outcome, suffix)"
        " VALUES ('eu', 7, ?, ?, ?, ?, ?, ?, ?, ?, 'sold', ?)",
        (aid, item, unit, qty, qty, at, at + H, at + 2 * H, sfx))


def classify(db, now=T0 + 100 * H):
    with write_tx(db.conn):
        db.conn.execute("UPDATE my_auction_results SET house_id = 7, house_label = 'Horde'")
    posts, mails = oc.load(db.conn, "eu")
    pa = ts.production_a(db.conn, "eu", (7,), now)
    pb = ts.production_b(db.conn, "eu", now)
    out = ts.classify_api_cases(pa, oc.reconcile(posts, mails),
                                oc.api_links(db.conn, "eu", posts))
    return pa, out, ts.fidelity(db.conn, "eu", (7,), now, pa, pb)


def test_an_api_case_of_a_post_a_never_paired_is_not_a_duplicate(db):
    """P0-61: A needs the same quantity, so a partial sale mail is left to
    the API cases: the post has no post case, so nothing is counted twice."""
    put_post(db, post(1, dur=24))
    put_mail(db, mail(1, T0 + 2 * H, "sold", qty=2, aid=900))
    api_auction(db, 900, T0 + 60)
    pa, out, fid = classify(db)
    assert fid["a_cases_identical"] and fid["b_posts_identical"]
    assert pa["post_cases"] == {} and len(pa["api_cases"]) == 1
    assert out["counts"]["api_of_post_absent_from_a"] == 1
    rec = out["records"][0]
    assert (rec["region"], rec["house_id"], rec["auction_id"]) == ("eu", 7, 900)


def test_an_api_case_contending_with_a_post_case_is_only_a_possible_overlap(db):
    p = post(1, dur=24)
    put_post(db, p)
    put_mail(db, mail(1, T0 + 2 * H, "sold"))                    # A's post case
    put_mail(db, mail(2, T0 + 3 * H, "sold", aid=900))           # same post, contended
    api_auction(db, 900, T0 + 60)
    pa, out, fid = classify(db)
    assert fid["a_cases_identical"]
    assert list(pa["post_cases"]) == [p.key]
    assert out["counts"]["possible_overlap"] == 1                   # never attributed
    assert out["records"][0]["unified"] == "ambiguous"


def test_a_duplicate_needs_two_independent_links_to_one_listing(db):
    """The engine gives the API sale to the post A already counted (A took
    another mail, of another suffix), and the post's own API listing is that
    auction (same region, house, auction): supported, still not confirmed."""
    p = post(1, dur=24)
    put_post(db, p)
    put_mail(db, mail(1, T0 + 2 * H, "sold", sfx="of the Bear"))  # A ignores the suffix
    put_mail(db, mail(2, T0 + 3 * H, "sold", aid=900))
    api_auction(db, 900, T0 + 60)
    pa, out, _fid = classify(db)
    assert out["counts"]["duplicate_supported"] == 1
    r = out["records"][0]
    assert r["candidates_whose_api_listing_is_this_auction"] == [p.key]
    assert r["a_post_case_mail"] == {p.key: "Jhul|m1"}


# -- consumer fidelity and post identity (P0-60) ------------------------------------------
def test_two_identical_posts_keep_their_own_mail():
    p1, p2 = post(1), post(2)
    m1, m2 = mail(1, T0 + H, "sold"), mail(2, T0 + 2 * H, "sold")
    a_links, _b = oc.legacy_links([p1, p2], [m1, m2])
    assert sorted(a_links) == sorted([p1.key, p2.key])           # not both on the first
    assert ts.conservation_of(a_links, [p1, p2], [m1, m2])["duplicating"] == 0


@pytest.mark.parametrize("order", range(3))
def test_the_reproductions_equal_the_consumers(tmp_path, order):
    """Equal timestamps, identical posts, another market, a post outside the
    window and any insertion order: the same cases and page as the real
    consumers, and every post keeps its identity."""
    d = HistoryDB(tmp_path / "h.db")
    now = T0 + 100 * H
    rows = [("p", post(1)), ("p", post(2)), ("p", post(3, char="Gorlan")),
            ("p", post(4, at=now - 90 * 86400)),
            ("m", mail(1, T0 + H, "sold")), ("m", mail(2, T0 + H, "sold")),
            ("m", mail(3, T0 + 2 * H, "sold", char="Gorlan"))]
    random.Random(order).shuffle(rows)
    for kind, x in rows:
        (put_post if kind == "p" else put_mail)(d, x)
    with write_tx(d.conn):
        d.conn.execute("UPDATE my_auction_results SET house_id = 7")
        d.conn.execute("INSERT INTO addon_scans (scan_id, region, character, api_house_id)"
                       " VALUES ('s1', 'eu', 'Gorlan', 8)")      # Gorlan sells elsewhere
    pa = ts.production_a(d.conn, "eu", (7,), now)
    pb = ts.production_b(d.conn, "eu", now)
    fid = ts.fidelity(d.conn, "eu", (7,), now, pa, pb)
    d.close()
    assert fid["a_cases_identical"] and fid["b_posts_identical"]
    assert len(pa["post_cases"]) == 2                              # Jhul's two posts
    assert len({mk for mk, _o in pa["post_cases"].values()}) == 2  # one mail each
    assert post(3, char="Gorlan").key not in pa["population"]      # another market
    assert post(4, at=now - 90 * 86400).key not in pa["population"]  # outside 60 days


# -- duplicates -------------------------------------------------------------------------------
@pytest.mark.parametrize("posts,expect", [(2, "feasible"), (1, "infeasible"),
                                          (0, "no_post_to_judge")])
def test_identical_mails_close_together_are_classified_never_deleted(db, posts, expect):
    """A2-28: two identical sale mails 2 minutes apart can be two sales when
    two posts can each take one, not when only one post can; without a post
    nothing can be judged."""
    ps = [post(n, at=T0 + n * 60) for n in range(posts)]
    ms = [keyed(mail(n, T0 + H + n * 120, "sold"), key(T0 + H + n * 120)) for n in range(2)]
    for p in ps:
        put_post(db, p)
    for m in ms:
        put_mail(db, m)
    out = ts.compute(db.conn, "eu")
    md = out["duplicates"]["mails"]
    assert md["clusters_within_same_mail_seconds"] == {expect: 1}
    assert md["stored"] == 2                                      # nothing removed
    rows = _csv(out["_mails_csv"])
    assert {r["duplicate_cluster"] for r in rows} == {expect}


def test_enough_total_room_is_not_enough(db):
    """P0-62: the two cluster mails fit P1 (room 5); one also fits P2, whose
    room another mail already took. The posts that fit hold 10 units in all,
    but the two mails cannot both be placed."""
    p1 = post(1, at=T0)
    p2 = post(2, at=T0 - 24 * H)                     # its sale window ends at T0 + 2 h
    z = keyed(mail(9, T0 - H, "sold"), key(T0 - H, other="Someone"))
    x = keyed(mail(1, T0 + 2 * H - 60, "sold"), key(T0 + 2 * H - 60))
    y = keyed(mail(2, T0 + 2 * H + 60, "sold"), key(T0 + 2 * H + 60))
    for p in (p1, p2):
        put_post(db, p)
    for m in (z, x, y):
        put_mail(db, m)
    out = ts.compute(db.conn, "eu")
    rec = out["duplicates"]["mails"]["cluster_records"]
    assert [r["class"] for r in rec] == ["infeasible"]
    assert rec[0]["candidates"] == {x.key: sorted([p1.key, p2.key]), y.key: [p1.key]}


def test_a_feasible_cluster_may_need_another_mail_to_move():
    """x and y fit p1 and p2; the engine gave another mail to p2, which could
    as well go to p3: only with that move can both be placed."""
    p1, p2 = post(1, at=T0), post(2, at=T0 + 60)
    p3 = post(3, at=T0 - 24 * H)                     # its sale window ends at T0 + 2 h
    other = mail(9, T0 + H, "sold")
    x, y = mail(1, T0 + 2 * H + 60, "sold"), mail(2, T0 + 2 * H + 120, "sold")
    rec = oc.Reconciliation()
    rec.links = [(p2.key, other.key, 5, "unique", "price_window")]
    _c, verdicts = ts._judge([[(0, x.key), (1, y.key)]], [p1, p2, p3], [other, x, y], rec)
    assert verdicts[0]["class"] == "feasible_with_reallocation"


def test_post_duplicates_count_shared_keys_ids_and_legacy_matches(db):
    put_post(db, post(1, aid=55))
    put_post(db, post(2, aid=55))                                 # same key, same client id
    with write_tx(db.conn):
        db.conn.execute("UPDATE my_posts SET id_match='lifo' WHERE ident='n.2'")
    out = ts.compute(db.conn, "eu")["duplicates"]["posts"]
    assert out["keys_with_several_posts"] == 1 and out["posts_sharing_a_key"] == 2
    assert out["any_client_id_on_several_posts"] == 1
    assert out["id_match"] == {"lifo": 1, "single": 1}


# -- truth set -------------------------------------------------------------------------------
def story(db, order):
    items = [post(1), post(2, at=T0 + 3 * H), post(3, at=T0 + 4 * H, qty=2, unit=300)]
    mails = [mail(1, T0 + 3 * H + 24 * H + 30), mail(2, T0 + 5 * H, "sold", qty=2, unit=300),
             mail(3, T0 + 2 * H, "sold", qty=1)]
    rows = [("p", x) for x in items] + [("m", x) for x in mails]
    random.Random(order).shuffle(rows)
    for kind, x in rows:
        (put_post if kind == "p" else put_mail)(db, x)


def test_the_truth_set_is_reproducible_whatever_the_order(tmp_path):
    shas = set()
    for order in range(4):
        d = HistoryDB(tmp_path / f"h{order}.db")
        story(d, order)
        out = ts.compute(d.conn, "eu")
        d.close()
        shas.add((out["truth_set"]["posts_sha256"], out["truth_set"]["mails_sha256"],
                  out["main_analysis_sha256"]))
        assert out["unified_conservation"]["ok"]
        assert sum(out["grades"].values()) == 3
    assert len(shas) == 1


def test_grades_are_explicit():
    p = post(1)
    assert ts.grade_of(p, [], 0) == "unresolved"
    assert ts.grade_of(p, [("m", 5, "unique", "price_window")], 0) == "heuristic_complete"
    assert ts.grade_of(p, [("m", 2, "unique", "price_window")], 0) == "heuristic_partial"
    assert ts.grade_of(p, [("m", 5, "exact", "auction_id")], 0) == "confirmed"
    assert ts.grade_of(p, [("m", 5, "unique", "price_window")], 1) == "ambiguous"


def test_reimport_is_idempotent(db):
    story(db, 0)
    with write_tx(db.conn):
        db.conn.execute("UPDATE my_auction_results SET mail_key = ? || mail_key",
                        (f"{T0}:",))
    out = ts.reimport(db.conn, "eu", T0 + 100 * H)
    assert out == {"posts_given": 3, "new_posts": 0, "mails_given": 3, "new_mails": 0,
                   "tables_changed": [], "ok": True}


def test_the_old_pairings_are_unchanged_by_the_refactor():
    """compare_legacy now uses legacy_links: same links as before."""
    p1, p2 = post(1), post(2)
    m = mail(1, T0 + 24 * H + 20)
    a_links, b_links = oc.legacy_links([p1, p2], [m])
    assert a_links == {p1.key: [(m.key, 5)]}
    assert b_links == {p1.key: [(m.key, 5)]}
    assert oc.compare_legacy([p1, p2], [m])["a"]["material"] == 1


# -- A2-01, isolated -------------------------------------------------------------------------
def test_the_a201_scenario_changes_api_evidence_but_never_the_pairing(db):
    from auction_forever.downloader import House
    house = House(7, "Horde Auction House", "horde", 2)
    pics = [[a(1, 2589, 5, "LONG", unit_price=100), a(2, 4306, 1, "VERY_LONG", unit_price=9)],
            [a(2, 4306, 1, "VERY_LONG", unit_price=9)],
            [a(1, 2589, 5, "LONG", unit_price=100), a(2, 4306, 1, "VERY_LONG", unit_price=9)],
            [a(2, 4306, 1, "VERY_LONG", unit_price=10)]]
    from datetime import datetime, timezone
    for h, pic in enumerate(pics):
        assert db.record("eu", house, pic, datetime.fromtimestamp(T0 + h * 3 * H, timezone.utc),
                         f"x{h}")
    p = post(1, at=T0 - 60)
    m = mail(1, T0 + 9 * H + 600, "sold")                     # sold at its real end
    put_post(db, p)
    put_mail(db, m)
    with write_tx(db.conn):
        db.conn.execute("UPDATE my_auction_results SET house_id = 7")
    posts, mails = oc.load(db.conn, "eu")
    out = ts.a201_scenario(db.conn, "eu", posts, mails, T0 + 100 * H)
    assert out["repair"]["rows"] == 1
    assert out["unified_pairing_unchanged"] is True
    assert out["mail_api_found_before_after"] == [0, 1]       # the real end is now there
    assert out["mail_api_auction_changed_by_repair"] == 1


def _csv(text):
    import csv
    import io
    return list(csv.DictReader(io.StringIO(text)))


def ten_a_row(**kw):
    r = {"post_key": "Jhul|1000|2589|5|100|n.0", "posted_at": 1000, "completeness": "complete",
         "sold_qty": 5, "expired_qty": 0, "cancelled_qty": 0, "quantity": 5,
         "decision_id": None, "journal_conflict": None, "sold_all": 1, "clean": 1,
         "kind": "full_sale", "mail_identity": "heuristic_unique", "api_identity": "",
         "evidence_available_at": 2000}
    r.update(kw)
    return r


def test_an_unresolved_import_collision_is_never_a_clean_binary_observation():
    now = 1000 + 30 * 86400                       # long after the horizon: mature
    clean = ts.eligibility(ten_a_row(), now, 168, set())
    assert clean["conflict_free_binary"] == clean["clean_cohort"] == 1
    coll = ts.eligibility(ten_a_row(), now, 168, {"Jhul|1000|2589|5|100"})
    assert coll["import_collision"] == 1
    assert coll["ten_a_binary"] == 1              # PR 10A's own test, kept apart
    assert coll["conflict_free_binary"] == coll["clean_cohort"] == 0
    conf = ts.eligibility(ten_a_row(journal_conflict="closure"), now, 168, set())
    assert conf["conflict_free_binary"] == conf["clean_cohort"] == 0
    young = ts.eligibility(ten_a_row(), 1000 + 3600, 168, set())
    assert young["conflict_free_binary"] == 1 and young["clean_cohort"] == 0
    assert all(e["forecast_eligible"] == 0 for e in (clean, coll, conf, young))


def test_the_eligible_intersection_is_counted_post_by_post():
    def row(**kw):
        r = {k: 0 for k in ts.ELIGIBILITY_COLUMNS}
        r.update(journal_conflict="", **kw)
        return r
    # every column is reached by two posts, but no post reaches all of them
    prow = [row(complete_outcome=1, mature=1, binary=1),
            row(complete_outcome=1, binary=1, conflict_free_binary=1),
            row(mature=1, conflict_free_binary=1)]
    out = ts.eligibility_summary(prow)
    assert min(out["marginal"][k] for k in ("complete_outcome", "mature", "binary",
                                            "conflict_free_binary")) == 2
    assert out["intersection_post_by_post"]["complete+mature+binary+conflict_free"] == 0


def test_the_report_hash_covers_every_scenario_but_not_the_run_metadata():
    base = {"main_analysis_sha256": "x", "reimport": {"new_posts": 0},
            "a201_isolated": {"post_api_outcome_changes_unique": {"sold->unknown": 1}},
            "_posts_csv": "csv", "run": {"started_at": 1}}
    h = ts.report_sha256(base)
    changed = json.loads(json.dumps(base))
    changed["a201_isolated"]["post_api_outcome_changes_unique"] = {"sold->unknown": 2}
    assert ts.report_sha256(changed) != h
    changed = json.loads(json.dumps(base))
    changed["reimport"]["new_posts"] = 1
    assert ts.report_sha256(changed) != h
    assert ts.report_sha256({**base, "run": {"started_at": 2}}) == h
    assert ts.report_sha256({**base, "report_sha256": "old"}) == h
