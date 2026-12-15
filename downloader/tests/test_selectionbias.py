"""PR 10D: own-calibration selection bias (selectionbias.py, docs/audit/23).
Offline only: nothing in the app changes, no consumer, model or statistic."""

import itertools

import pytest

from auction_forever import ownresults as orr
from auction_forever import selectionbias as sb
from auction_forever.history import HistoryDB

from test_outcomes import H, T0, mail, post, put_mail, put_post


@pytest.fixture
def db(tmp_path):
    d = HistoryDB(tmp_path / "history.db")
    yield d
    d.close()


def test_the_case_outcome_is_production_s_own_rule():
    grid = [None, 0.0, 1.9, 2.2, 7.9, 8.0, 8.3, 23.9, 24.0, 30.0]
    for sold, ended, h in itertools.product(grid, grid, sb.HORIZONS):
        if sold is not None and ended is not None:
            continue
        c = orr.Case(1, "", T0, 10, 1, 8, sold, ended)
        assert sb.case_outcome(sold, ended, h) == c.outcome(h)


def semantics(p, mails, units):
    of = {m.key: m for m in mails}
    return sb.semantics(p, [(m.key, u) for m, u in zip(mails, units)], of)


def test_the_outcome_definitions_stay_apart():
    p = post(1, qty=5, dur=24)
    split = semantics(p, [mail(1, T0 + 1 * H, "sold", qty=2), mail(2, T0 + 9 * H, "sold", qty=3)],
                      [2, 3])
    assert split["all_units_sold"] == 1 and split["first_sale_h"] == 1.0
    assert split["sold_before_h"] == {2: 0.0, 8: 0.0, 24: 1.0}   # all units: the last sale
    partial = semantics(p, [mail(1, T0 + 1 * H, "sold", qty=2), mail(2, T0 + 24 * H, qty=3)],
                        [2, 3])
    assert partial["partial_sale"] == 1 and partial["any_units_sold"] == 1
    assert partial["all_units_sold"] == 0 and partial["fraction_sold"] == 0.4
    assert partial["sold_before_h"] == {2: 0.0, 8: 0.0, 24: 0.0}
    none = semantics(p, [mail(1, T0 + 24 * H)], [5])
    assert none["complete_non_sale"] == 1 and none["sold_before_h"][24] == 0.0
    open_ = semantics(p, [mail(1, T0 + 1 * H, "sold", qty=2)], [2])
    assert open_["unresolved"] == 1 and set(open_["sold_before_h"].values()) == {None}


def test_a_cancellation_is_censored_not_a_failure_to_sell():
    p = post(1, qty=1, dur=24)
    out = semantics(p, [mail(1, T0 + 3 * H, "cancelled", qty=1)], [1])
    assert out["cancellation"] == 1 and out["complete_non_sale"] == 0
    assert out["sold_before_h"] == {2: 0.0, 8: None, 24: None}


def test_a_short_listing_that_expired_says_nothing_about_a_longer_horizon():
    p = post(1, qty=1, dur=8)
    out = semantics(p, [mail(1, T0 + 8 * H)], [1])
    assert out["sold_before_h"] == {2: 0.0, 8: 0.0, 24: None}


def test_maturity_does_not_depend_on_the_outcome():
    cutoff = T0 + 12 * H
    # a fast sale is known at once, but the event 'sold within 8 h' is mature
    # only when a sale inside 8 h must have mailed: the same for both posts
    assert sb.mature_for(T0, 8, cutoff) is False
    assert sb.mature_for(T0, 2, cutoff) is True
    assert sb.mature_for(T0, 8, T0 + int((8 + sb.MAIL_LAG_H) * H)) is True


def obs(uid, y8, source="post", listing=8, item=1, weight=1.0, mail_key="", model=1,
        mature=True):
    return sb.Obs(uid, source, (item, ""), T0, weight, {2: y8, 8: y8, 24: y8}, "other", "8",
                  "q4", "smart", {h: mature for h in sb.HORIZONS}, None, 0, 0, model, mail_key,
                  listing)


def test_the_scenarios_select_only_what_they_name():
    xs = [obs("p1", 1.0), obs("p2", 0.0), obs("a1", 1.0, "api", None, mail_key="m1"),
          obs("a2", 1.0, "api", None, mail_key="m2"), obs("nm", 1.0, model=0),
          obs("young", 0.0, mature=False), obs("short_sold", 1.0, listing=2),
          obs("short_unsold", None, listing=2)]
    ids = lambda sel: {o.uid for o in sel}  # noqa: E731
    assert ids(sb.select(xs, "all", "off", {"m1"}, 8)) == {
        "p1", "p2", "a1", "a2", "young", "short_sold"}
    assert ids(sb.select(xs, "none", "off", {"m1"}, 8)) == {"p1", "p2", "young", "short_sold"}
    assert ids(sb.select(xs, "without_possible_overlaps", "off", {"m1"}, 8)) == {
        "p1", "p2", "a2", "young", "short_sold"}
    assert "young" not in ids(sb.select(xs, "all", "on", set(), 8))
    # production keeps a short listing that sold and censors one that expired;
    # the symmetric rule leaves both out
    assert "short_sold" not in ids(sb.select(xs, "all", "off", set(), 8, "symmetric"))
    assert "nm" not in ids(sb.select(xs, "all", "off", set(), 8))


def test_kish_effective_sample_size():
    assert sb.ess([1.0] * 4) == 4.0
    assert sb.ess([5.0, 5.0, 1.0, 1.0]) == pytest.approx(12 ** 2 / 52, abs=0.01)


def test_the_shapley_split_adds_up_to_the_whole_change():
    xs = []
    for i in range(30):
        xs += [obs(f"p{i}", 1.0 if i % 3 else 0.0, item=i, listing=24),
               obs(f"s{i}", 1.0, listing=2, item=i),
               obs(f"a{i}", 1.0, "api", None, item=i, mail_key=f"m{i}"),
               obs(f"y{i}", 0.0, item=i, mature=False, listing=24)]
    out = sb.effects({"A": xs, "U": xs[: len(xs) // 2]}, set())
    for h in sb.HORIZONS:
        e = out[h]
        assert sum(e["shapley"].values()) == pytest.approx(
            e["total_d0_to_full"]["difference"], abs=2e-4)
        assert len(e["paths"]) == 24          # every order of the four factors


def test_a_direction_needs_both_intervals_on_one_side():
    up = {"interval": [0.01, 0.05]}
    assert sb._direction(up, up) == "up"
    assert sb._direction(up, {"interval": [-0.01, 0.05]}) == "not_established"
    assert sb._direction({"interval": None}, up) == "not_established"


def test_mantel_haenszel_and_pictures():
    assert sb.mantel_haenszel([(10, 10, 10, 10)]) == 1.0
    assert sb.mantel_haenszel([(2, 8, 8, 2), (2, 8, 8, 2)]) == pytest.approx(0.062, abs=1e-3)
    assert sb.snapshots_between([10, 20, 30], 15, 30) == 2
    assert sb.snapshots_between([10, 20, 30], 31, 40) == 0


def test_one_missing_case_is_found_exactly():
    cases = [orr.Case(1, "", T0, 10, 1, 8, 1.0, None, 4.0),
             orr.Case(2, "", T0, 10, 1, None, 3.0, None, 3.0, "api"),
             orr.Case(3, "", T0, 10, 1, 24, None, 24.0, 2.0)]
    pa = {"cases": cases, "case_keys": ["p1", "api:1:9", "p3"]}
    models = {(1, ""), (2, ""), (3, "")}
    n, w, ws = sb._totals([cases[0], cases[2]])
    stored = {"own_cases_per_horizon": n, "market_offset": {"weighted_cases": w,
                                                             "weighted_sold": ws}}
    found = sb.explain_by_one_removal(pa, models, stored)
    assert [f["case"] for f in found] == ["api:1:9"]


def test_the_fill_table_vintage_never_changes_the_copy(db):
    put_post(db, post(1))
    put_mail(db, mail(1, T0 + 24 * H, imported=T0 + 50 * H))
    before = [db.conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
              for t in ("my_posts", "my_auction_results")]
    out = sb.fill_population(db.conn, "eu", "pve_horde", [1], T0 + 30 * H)
    assert out["imported_later_left_out"] == {"posts": 0, "mails": 1}
    assert out["cases"] == 0
    after = [db.conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
             for t in ("my_posts", "my_auction_results")]
    assert before == after
