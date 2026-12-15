"""PR 10D: own-calibration selection bias (selectionbias.py, docs/audit/23).
Offline only: nothing in the app changes, no consumer, model or statistic."""

import itertools

import pytest

from auction_forever import outcomes as oc
from auction_forever import ownresults as orr
from auction_forever import selectionbias as sb
from auction_forever import truthset as ts
from auction_forever.history import HistoryDB

from test_outcomes import H, T0, mail, post, put_mail, put_post


@pytest.fixture
def db(tmp_path):
    d = HistoryDB(tmp_path / "history.db")
    yield d
    d.close()


def o_(uid="p", sales=(), q=1, listing=8, end=None, cancel=None, complete=True, item=1,
       sfx="", source="post", weight=1.0, model=1, mail_key="", at=T0, excluded=None,
       segment="other"):
    return sb.Obs(uid, source, item, (item, sfx), at, weight, q, listing, list(sales), end,
                  cancel, complete, segment, str(listing), "q4", "smart", model, mail_key, 0,
                  excluded)


# -- outcome semantics (P0-67) ---------------------------------------------------------------
def test_target_c_is_production_s_own_rule():
    grid = [None, 0.0, 1.9, 2.2, 7.9, 8.0, 8.3, 23.9, 24.0, 30.0]
    for sold, ended, h in itertools.product(grid, grid, sb.HORIZONS):
        if sold is not None and ended is not None:
            continue
        c = orr.Case(1, "", T0, 10, 1, 8, sold, ended)
        assert sb.case_outcome(sold, ended, h) == c.outcome(h)
        o = o_(sales=[(sold, 1)] if sold is not None else [], end=ended)
        assert sb.outcome(o, "C", h) == c.outcome(h)


def test_the_three_targets_on_a_short_listing():
    sold = o_(sales=[(1.0, 1)], listing=2)
    expired = o_(listing=2, end=2.0)
    for o, c, b, a in ((sold, 1.0, None, 1.0), (expired, None, None, 0.0)):
        assert (sb.outcome(o, "C", 8), sb.outcome(o, "B", 8), sb.outcome(o, "A", 8)) == (c, b, a)
    # exposure >= h: B and A agree
    long_ = o_(listing=24, end=24.0)
    assert sb.outcome(long_, "B", 8) == sb.outcome(long_, "A", 8) == 0.0


def test_any_full_and_fraction_stay_apart():
    split = o_(sales=[(1.0, 2), (9.0, 3)], q=5, listing=24)
    assert sb.outcome(split, "B", 8, "any") == 1.0
    assert sb.outcome(split, "B", 8, "full") == 0.0
    assert sb.outcome(split, "B", 8, "fraction") == 0.4
    assert sb.outcome(split, "B", 24, "full") == 1.0
    partial = o_(sales=[(1.0, 2)], q=5, listing=24, end=24.0)
    assert sb.outcome(partial, "A", 24, "full") == 0.0
    assert sb.outcome(partial, "A", 24, "fraction") == 0.4
    with pytest.raises(ValueError):
        sb.outcome(partial, "C", 8, "fraction")


def test_a_cancellation_follows_the_estimand():
    o = o_(listing=24, end=3.0, cancel=3.0)
    assert sb.outcome(o, "C", 2) == 0.0 and sb.outcome(o, "C", 8) is None   # production
    assert sb.outcome(o, "B", 2) == 0.0       # cancelled after h: not a sale within h
    assert sb.outcome(o, "B", 8) is None and sb.outcome(o, "A", 8) is None


def test_an_unresolved_post_is_never_a_failure():
    o = o_(listing=24, complete=False)
    assert all(sb.outcome(o, t, 8) is None for t in sb.TARGETS)
    sold_part = o_(sales=[(1.0, 1)], q=2, listing=24, complete=False)
    assert sb.outcome(sold_part, "B", 8, "any") == 1.0
    assert sb.outcome(sold_part, "B", 8, "full") is None


def test_sale_timing_shift_moves_only_sales():
    o = o_(sales=[(9.0, 1)], listing=24)
    assert sb.outcome(o, "B", 8) == 0.0
    assert sb.outcome(o, "B", 8, shift=1.0) == 1.0


def test_maturity_does_not_depend_on_the_outcome_and_has_a_margin():
    cutoff = T0 + 12 * H
    assert sb.mature_for(T0, 8, cutoff) is False
    assert sb.mature_for(T0, 2, cutoff) is True
    assert sb.mature_for(T0, 8, cutoff, margin=4.0) is True
    assert sb.mature_for(T0, 8, T0 + int((8 + sb.MAIL_LAG_H) * H)) is True


def test_semantics_keeps_every_definition():
    p = post(1, qty=5, dur=24)
    ms = [mail(1, T0 + 1 * H, "sold", qty=2), mail(2, T0 + 24 * H, qty=3)]
    s = sb.semantics(p, [(m.key, u) for m, u in zip(ms, [2, 3])], {m.key: m for m in ms})
    assert s["partial_sale"] == 1 and s["any_units_sold"] == 1 and s["all_units_sold"] == 0
    assert s["sales"] == [(1.0, 2)] and s["end_h"] == 24.0 and s["complete"]


# -- scenarios -------------------------------------------------------------------------------
def test_the_scenarios_select_only_what_they_name():
    xs = [o_("p1", [(1.0, 1)]), o_("p2", end=8.0), o_("a1", [(1.0, 1)], source="api",
                                                      listing=None, mail_key="m1"),
          o_("a2", [(1.0, 1)], source="api", listing=None, mail_key="m2"),
          o_("nm", [(1.0, 1)], model=0), o_("young", end=8.0, at=T0 + 10 * H),
          o_("short_sold", [(1.0, 1)], listing=2), o_("short_unsold", listing=2, end=2.0),
          o_("conflict", [(1.0, 1)], excluded="import_collision")]
    ids = lambda sel: {o.uid for o, _y in sel}  # noqa: E731
    cut = T0 + 20 * H
    assert ids(sb.select(xs, 8)) == {"p1", "p2", "a1", "a2", "young", "short_sold"}
    assert "conflict" in ids(sb.select(xs, 8, common=False))
    assert ids(sb.select(xs, 8, api="none")) == {"p1", "p2", "young", "short_sold"}
    assert "a1" not in ids(sb.select(xs, 8, api="without_possible_overlaps",
                                     overlaps={"m1"}))
    assert "young" not in ids(sb.select(xs, 8, maturity="on", cutoff=cut))
    assert ids(sb.select(xs, 8, "B")) == {"p1", "p2", "young"}        # API listing unknown
    assert {"short_sold", "short_unsold"} <= ids(sb.select(xs, 8, "A"))


def test_kish_effective_sample_size():
    assert sb.ess([1.0] * 4) == 4.0
    assert sb.ess([5.0, 5.0, 1.0, 1.0]) == pytest.approx(12 ** 2 / 52, abs=0.01)


def many():
    xs = []
    for i in range(30):
        xs += [o_(f"p{i}", [(1.0, 1)] if i % 3 else [], listing=24, end=None if i % 3
                  else 24.0, item=i, sfx="a" if i % 2 else ""),
               o_(f"s{i}", [(1.0, 1)], listing=2, item=i),
               o_(f"a{i}", [(1.0, 1)], source="api", listing=None, item=i, mail_key=f"m{i}"),
               o_(f"y{i}", end=24.0, item=i, at=T0 + 30 * H, listing=24)]
    return xs


def test_the_shapley_split_adds_up_to_the_whole_change():
    xs = many()
    out = sb.effects({"A": xs, "U": xs[: len(xs) // 2]}, set(), T0 + 40 * H)
    for h in sb.HORIZONS:
        e = out[h]
        assert e["shapley"]["status"] == "complete"
        assert sum(e["shapley"]["values"].values()) == pytest.approx(
            e["total_d0_to_full"]["item"]["difference"], abs=2e-4)
        assert len(e["shapley"]["paths"]) == 24
        assert e["one_factor_from_d0"]["api"]["variant"]["cluster"] == "variant"


def test_no_shapley_from_incomplete_paths():
    xs = [o_("a", [(1.0, 1)], source="api", listing=None)]
    out = sb.shapley({"A": xs, "U": xs}, set(), 8, T0 + 40 * H)
    assert out["status"].startswith("not_evaluable") and out["incomplete_paths"]
    assert "values" not in out


def test_the_bootstrap_records_valid_draws_and_refuses_too_few_clusters():
    xs = many()
    a = sb.select(xs, 8)
    b = sb.select(xs, 8, api="none")
    d = sb.boot_diff(a, b)
    assert d["valid_draws"] <= d["draws"] and d["coverage"] == d["valid_draws"] / d["draws"]
    assert d["status"] == "nominal_exploratory" and d["interval"]
    few = sb.boot_diff(a[:5], b[:5])
    assert few["interval"] is None and few["status"].startswith("not_evaluable")
    # an empty side in most draws: not evaluable rather than a narrow interval
    rare = [(o, y) for o, y in a if o.item == 0]
    assert sb.boot_diff(a, rare)["status"].startswith("not_evaluable")


def test_a_direction_needs_both_intervals_on_one_side():
    up = {"interval": [0.01, 0.05]}
    assert sb._direction(up, up) == "up"
    assert sb._direction(up, {"interval": [-0.01, 0.05]}) == "not_established"
    assert sb._direction({"interval": None}, up) == "not_established"


def test_separate_denominators():
    xs = [o_("f", [(1.0, 2)], q=2), o_("p", [(1.0, 1)], q=2, end=8.0),
          o_("c", end=1.0, cancel=1.0), o_("u", complete=False), o_("s", listing=2, end=2.0),
          o_("n", end=8.0)]
    got = sb.outcome_classes(xs, 8)
    assert got == {f"post:{k}": 1 for k in (
        "full_sale_by_h", "partial_sale_by_h", "cancelled_before_h", "unresolved",
        "listing_shorter_than_h_no_sale_by_h", "no_sale_by_h")}


def test_mantel_haenszel_and_pictures():
    assert sb.mantel_haenszel([(10, 10, 10, 10)]) == 1.0
    assert sb.mantel_haenszel([(2, 8, 8, 2), (2, 8, 8, 2)]) == pytest.approx(0.062, abs=1e-3)
    assert sb.snapshots_between([10, 20, 30], 15, 30) == 2
    assert sb.snapshots_between([10, 20, 30], 31, 40) == 0


# -- production fidelity (P0-65) -------------------------------------------------------------
def test_one_missing_case_is_found_exactly():
    cases = [orr.Case(1, "", T0, 10, 1, 8, 1.0, None, 4.0),
             orr.Case(2, "", T0, 10, 1, None, 3.0, None, 3.0, "api"),
             orr.Case(3, "", T0, 10, 1, 24, None, 24.0, 2.0)]
    pa = {"cases": cases, "uids": ["p1", "api:1:9|m7", "p3"]}
    n, w, ws = sb._totals([cases[0], cases[2]])
    stored = {"own_cases_per_horizon": n, "market_offset": {"weighted_cases": w,
                                                             "weighted_sold": ws}}
    assert [f["case"] for f in sb.explain_by_one_removal(pa, stored)] == ["api:1:9|m7"]


def test_api_case_ids_carry_their_mail():
    pa = {"case_keys": ["p1", "api:1:9", "api:1:9"],
          "api_cases": [{"mail": "Jhul|m1"}, {"mail": "Jhul|m2"}]}
    assert sb.case_uids(pa) == ["p1", "api:1:9|Jhul|m1", "api:1:9|Jhul|m2"]


def test_the_item_filter_before_pairing_changes_who_gets_the_mail(db):
    # two posts of one item and quantity, different suffixes; one mail fits
    # both. Without keys the first post takes it; production skips the post
    # of the item without a model, so the other post gets the mail.
    nomodel = post(1, at=T0, qty=1, sfx="a")
    model = post(2, at=T0 + H, qty=1, sfx="b")
    put_post(db, nomodel)
    put_post(db, model)
    put_mail(db, mail(1, T0 + 2 * H, "sold", qty=1))
    keys = {(2589, "b")}
    now = T0 + 30 * H
    pa = sb._with_uids(ts.production_a(db.conn, "eu", [1], now, keys))
    pa_all = sb._with_uids(ts.production_a(db.conn, "eu", [1], now))
    assert [c.suffix for c in pa["cases"]] == ["b"]
    assert [tuple(map(str, c.__dict__.values())) for c in pa["cases"]] == [
        tuple(map(str, c.__dict__.values())) for c in orr.cases(db.conn, "eu", [1], now, keys)]
    got = sb.pre_vs_post_filter(pa, pa_all, keys)
    assert got["filter_before_pairing"] == 1 and got["filter_after_pairing"] == 0
    assert got["identical"] is False and got["only_before"] == [model.key]


# -- the evidence at a cutoff and the common population (P0-66) -------------------------------
def test_the_vintage_removes_later_evidence_and_never_changes_the_copy(db):
    put_post(db, post(1))
    put_mail(db, mail(1, T0 + 24 * H, imported=T0 + 50 * H))          # imported later
    put_mail(db, mail(2, T0 + 40 * H, imported=T0 + 20 * H))          # happens later
    tables = ("my_posts", "my_auction_results")
    count = lambda: [db.conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]  # noqa: E731
                     for t in tables]
    before = count()
    with sb.at_vintage(db.conn, "eu", T0 + 30 * H) as left:
        assert count() == [1, 0]
        assert left["mails_imported_after"] == 1 and left["mails_received_after"] == 1
    assert count() == before
    out = sb.fill_population(db.conn, "eu", "pve_horde", [1], T0 + 30 * H)
    assert out["cases"] == 0 and out["kind"] == "population-count fidelity"
    assert count() == before


def test_the_common_population_gives_every_reason():
    def p(n, at=T0, imported=T0, char="Jhul"):
        x = post(n, at=at, char=char)
        x.imported_at = imported
        return x
    posts = [p(1), p(2, at=T0 - 40 * 86400), p(3, char="Alt"), p(4, imported=T0 + 99 * H),
             p(5, imported=None), p(6), p(7), p(8), p(9, at=T0 + 99 * H, imported=T0 + 99 * H)]
    pa_all = {"since": T0 - 30 * 86400,
              "population": {x.key for x in posts if x.character == "Jhul"}}
    rows = {x.key: {"journal_conflict": "", "import_collision": 0} for x in posts}
    rows[posts[5].key]["journal_conflict"] = "price"
    rows[posts[6].key]["import_collision"] = 1
    del rows[posts[7].key]
    got = sb.population(posts, pa_all, T0 + 50 * H, rows)
    assert [got[x.key] for x in posts] == [
        None, "outside_window", "other_market", "evidence_after_cutoff", "import_time_unknown",
        "journal_conflict", "import_collision", "no_evidence_row", "posted_after_cutoff"]


def test_conflicts_are_unknown_in_the_bounds():
    posts = [post(i) for i in range(4)]
    sem = {x.key: {"all_units_sold": 1, "unresolved": 0} for x in posts}
    sem[posts[3].key]["unresolved"] = 1
    pop = {posts[0].key: None, posts[1].key: None, posts[2].key: "import_collision",
           posts[3].key: None}
    attr = {x.key: ("commodity",) for x in posts}
    b = sb.bounds(posts, sem, {}, pop, attr)
    assert b["all"] == {"posts": 4, "known": 2, "unknown": 2, "observed_rate": 1.0,
                        "lower": 0.5, "upper": 1.0}
    assert b["unknown_reasons"] == {"import_collision": 1, "unresolved": 1}


def test_complete_versus_binary():
    xs = [o_("f", [(1.0, 2)], q=2), o_("p", [(1.0, 1)], q=2, end=8.0), o_("n", end=8.0),
          o_("u", complete=False)]
    got = sb.complete_vs_binary(xs)
    assert (got["complete"], got["partial_sale"], got["binary_all_or_none"]) == (3, 1, 2)


def test_post_imported_at_is_loaded():
    assert "imported_at" in oc.Post.__dataclass_fields__
