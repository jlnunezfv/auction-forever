"""Budget picker: the flips chosen for a budget (flipbudget.py)."""

import itertools

import pytest

from auction_forever import flipbudget as fb

G = 10000


def flip(item_id, cost_g, profit_g, prob=0.8, exit_h=6.0, units=10, ok=True, suffix=""):
    cost = int(cost_g * G)
    return {"item_id": item_id, "suffix": suffix, "name": f"Item {item_id}", "flip_ok": ok,
            "flip_units": units, "flip_cost": cost, "flip_max_buy": cost // units,
            "flip_resell": int(cost / units * 1.5), "flip_profit": int(profit_g * G),
            "flip_prob": prob, "flip_exit_h": exit_h, "flip_roi": profit_g / cost_g}


@pytest.fixture(autouse=True)
def defaults(monkeypatch):
    for name, val in (("MIN_PROB", 0.5), ("PROB_WEIGHT", 1.0), ("ITEM_SHARE", 1.0),
                      ("ALLOW_PARTIAL", True), ("ONLY_CLEAR", True),
                      ("FEW_ITEMS_LOSS", 0.0)):
        monkeypatch.setattr(fb, name, val)


def test_no_budget_or_no_flips_picks_nothing():
    assert fb.select([flip(1, 10, 5)], 0).picks == []
    sel = fb.select([], 100 * G)
    assert sel.picks == [] and sel.cost == 0 and sel.roi is None and sel.left == 100 * G


def test_everything_is_picked_when_it_fits():
    rows = [flip(1, 10, 5), flip(2, 20, 4), flip(3, 30, 9)]
    sel = fb.select(rows, 100 * G)
    assert sel.keys() == {(1, ""), (2, ""), (3, "")}
    assert sel.cost == 60 * G and sel.profit == 18 * G and sel.left == 40 * G
    assert sel.picks[0]["item_id"] == 3          # best value first
    assert all(not p["pick_partial"] for p in sel.picks)


def test_knapsack_beats_the_greedy_choice(monkeypatch):
    monkeypatch.setattr(fb, "ALLOW_PARTIAL", False)
    # by profit per gold the first one wins, but the other two fill the budget better
    rows = [flip(1, 60, 33), flip(2, 50, 25), flip(3, 50, 25)]
    sel = fb.select(rows, 100 * G)
    assert sel.keys() == {(2, ""), (3, "")} and sel.profit == 50 * G


def test_matches_brute_force_and_never_exceeds_the_budget(monkeypatch):
    monkeypatch.setattr(fb, "ALLOW_PARTIAL", False)
    rows = [flip(i, c, p, prob) for i, (c, p, prob) in enumerate(
        [(12, 3, .9), (25, 9, .7), (33, 10, .8), (41, 16, .6), (8, 1.5, .95), (19, 6, .85),
         (27, 7, .75), (50, 20, .55)], 1)]
    budget = 100 * G
    best = max((sum(fb.value(r["flip_profit"], r["flip_prob"]) for r in combo)
                for n in range(len(rows) + 1) for combo in itertools.combinations(rows, n)
                if sum(r["flip_cost"] for r in combo) <= budget))
    sel = fb.select(rows, budget)
    assert sel.cost <= budget
    assert sum(p["pick_value"] for p in sel.picks) == pytest.approx(best, rel=0.01)


def test_time_horizon_and_minimum_chance_filter():
    rows = [flip(1, 10, 5, exit_h=1.5), flip(2, 10, 6, exit_h=7), flip(3, 10, 7, exit_h=20),
            flip(4, 10, 9, prob=0.3), flip(5, 10, 8, exit_h=None)]
    assert fb.select(rows, 1000 * G, 2).keys() == {(1, "")}
    assert fb.select(rows, 1000 * G, 8).keys() == {(1, ""), (2, "")}
    assert fb.select(rows, 1000 * G, 24).keys() == {(1, ""), (2, ""), (3, "")}
    assert fb.select(rows, 1000 * G, 0).keys() == {(1, ""), (2, ""), (3, ""), (5, "")}


def test_near_misses_only_when_allowed(monkeypatch):
    rows = [flip(1, 10, 5), flip(2, 10, 9, ok=False)]
    assert fb.select(rows, 100 * G).keys() == {(1, "")}
    monkeypatch.setattr(fb, "ONLY_CLEAR", False)
    assert fb.select(rows, 100 * G).keys() == {(1, ""), (2, "")}


def test_chance_weight_prefers_the_safer_flip(monkeypatch):
    monkeypatch.setattr(fb, "ALLOW_PARTIAL", False)
    rows = [flip(1, 100, 30, prob=0.55), flip(2, 100, 25, prob=0.95)]
    assert fb.select(rows, 100 * G).keys() == {(2, "")}
    monkeypatch.setattr(fb, "PROB_WEIGHT", 0.0)
    assert fb.select(rows, 100 * G).keys() == {(1, "")}


def test_part_of_a_flip_when_it_costs_more_than_the_budget(monkeypatch):
    rows = [flip(1, 100, 40, units=10)]
    sel = fb.select(rows, 35 * G)
    (p,) = sel.picks
    assert p["pick_partial"] and p["pick_units"] == 3 and p["pick_cost"] == 30 * G
    assert p["pick_profit"] == 12 * G and p["pick_note"]
    monkeypatch.setattr(fb, "ALLOW_PARTIAL", False)
    assert fb.select(rows, 35 * G).picks == []


def test_share_per_flip_spreads_the_budget(monkeypatch):
    monkeypatch.setattr(fb, "ITEM_SHARE", 0.25)
    rows = [flip(i, 100, 40, units=10) for i in range(1, 6)]
    sel = fb.select(rows, 100 * G)
    assert len(sel.picks) == 5 and sel.cost == 100 * G
    assert all(p["pick_cost"] == 20 * G and p["pick_partial"] for p in sel.picks)


def test_left_over_gold_is_filled(monkeypatch):
    rows = [flip(1, 70, 30, units=7), flip(2, 60, 20, units=6)]
    sel = fb.select(rows, 100 * G)
    assert sel.keys() == {(1, ""), (2, "")}
    part = next(p for p in sel.picks if p["item_id"] == 2)
    assert part["pick_partial"] and part["pick_units"] == 3 and sel.cost == 100 * G


def test_fewer_flips_when_little_value_is_lost(monkeypatch):
    monkeypatch.setattr(fb, "ALLOW_PARTIAL", False)
    # five small flips are worth a little more than one big flip
    rows = [flip(i, 20, 6.2) for i in range(1, 6)] + [flip(9, 100, 29)]
    assert len(fb.select(rows, 100 * G).picks) == 5
    monkeypatch.setattr(fb, "FEW_ITEMS_LOSS", 0.10)
    sel = fb.select(rows, 100 * G)
    assert sel.keys() == {(9, "")} and sel.cost == 100 * G
    # not when it would cost more value than allowed
    monkeypatch.setattr(fb, "FEW_ITEMS_LOSS", 0.02)
    assert len(fb.select(rows, 100 * G).picks) == 5


def test_fewer_flips_drops_the_crumbs_and_keeps_the_value(monkeypatch):
    rows = [flip(1, 40, 20), flip(2, 35, 15), flip(3, 2, 0.5), flip(4, 3, 0.6),
            flip(5, 1, 0.2), flip(6, 30, 2)]
    full = fb.select(rows, 100 * G)
    monkeypatch.setattr(fb, "FEW_ITEMS_LOSS", 0.10)
    sel = fb.select(rows, 100 * G)
    assert len(sel.picks) < len(full.picks) and {(1, ""), (2, "")} <= sel.keys()
    assert sum(p["pick_value"] for p in sel.picks) >= \
        0.9 * sum(p["pick_value"] for p in full.picks)
    assert sel.cost <= 100 * G


def test_fewer_flips_never_empties_a_selection_of_equal_flips(monkeypatch):
    monkeypatch.setattr(fb, "FEW_ITEMS_LOSS", 0.10)
    rows = [flip(i, 5, 2, units=1) for i in range(1, 21)]
    sel = fb.select(rows, 1000 * G)
    assert len(sel.picks) >= 18
