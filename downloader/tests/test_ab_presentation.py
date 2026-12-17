"""Objective A/B (old price-target A/B, backtest.ab_arm): presentation only
(Product Owner, 17-12-2026; report 39 §10). The pilot's results stay visible
as exploratory evidence; no text or rule advises a change of target in
Settings or an action that invites one; the A/B computation, the active
target, the defaults and the prices are unchanged."""
import hashlib
import json

from auction_forever import backtest, reconfigure
from auction_forever import checks_guide as guide
from auction_forever import readiness10g as r10

CLEAR = {"ab": [{"part": "arm A", "cases": 400, "value": 0.45, "value2": 600},
                {"part": "arm B", "cases": 200, "value": 0.60, "value2": 800}]}
FEW = {"ab": [{"part": "arm A", "cases": 120, "value": 0.45, "value2": 600},
              {"part": "arm B", "cases": 10, "value": 0.60, "value2": 800}]}
INVITES = ("in Settings", "make that target", "make its target", "Make it the target",
           "raise the arm B share", "turns the test off", "wins gold per hour")


def _ab_texts() -> str:
    rows = [x for k, *rest in guide.DECISIONS if k.startswith("ab_") for x in rest]
    return " ".join([*guide.BLOCKS["ab"], *rows, guide.ab(CLEAR).text, guide.ab(FEW).text])


def test_no_text_invites_a_change_of_target():
    blob = _ab_texts()
    for phrase in INVITES:
        assert phrase not in blob, phrase
    assert "Track E" in blob and "Product Owner" in blob and "E" in r10.TRACKS


def test_results_stay_visible_as_exploratory_evidence():
    v = guide.ab(CLEAR)
    assert "ab_clear" in v.rules and v.tone is None          # never green
    assert v.headline == f"{(0.60 - 0.45) / guide.ab_margin(0.45, 400, 0.60, 200):.1f} margins"
    assert "Exploratory" in v.text and "Arm B" in v.text
    few = guide.ab(FEW)
    assert "ab_few" in few.rules and few.headline == "B: 10 auctions"
    assert "exploratory" in guide.BLOCKS["ab"][2].lower()
    assert not reconfigure.available("ab", v)                # no Reconfigure / Settings action


def test_the_ab_computation_and_target_are_unchanged():
    assert backtest.AB_SHARE == 0.20
    # arms on main c281ea8 before this change
    assert [backtest.ab_arm(i, 1797465600) for i in (2589, 2592, 10940, 152579, 190395,
                                                      1, 2, 3, 4, 5)] == \
        ["A", "A", "A", "A", "A", "B", "A", "B", "A", "B"]
    assert abs(guide.ab_margin(0.45, 120, 0.60, 30) - 0.1) < 0.002
    from test_reconfigure import defaults_without_sync   # 10G.2-D keys left out
    d = defaults_without_sync()
    digest = hashlib.sha256(json.dumps(d, sort_keys=True, default=str).encode()).hexdigest()
    assert digest == "f833ca1bc61c752e94d21f51a77cffecedb0c1078184d2e91be36aacccb4b3a5"
    assert d["ab_share"] == 0.20


# -- wording follow-up of the independent review of PR 139 (remarks R1-R6) ----------------
MID = {"ab": [{"part": "arm A", "cases": 120, "value": 0.45, "value2": 600},
              {"part": "arm B", "cases": 40, "value": 0.55, "value2": 700}]}


def test_r1_below_threshold_reading_is_a_pilot_signal_not_proof():
    text = guide.ab(MID).text
    assert "not proven yet" not in text and "needs 2" not in text
    assert "below the 2-margin pilot signal; exploratory either way" in text


def test_r2_worked_example_never_calls_more_auctions_convincing():
    detail = " ".join(guide.BLOCKS["ab"][4].split())
    assert "convincing" not in detail
    assert "which is still only a pilot signal here" in detail


def _methodology_ab_paragraphs() -> str:
    from auction_forever import methodology
    return methodology.markdown()


def test_r3_ab_rule_is_not_listed_as_a_colour_rule():
    doc = " ".join(_methodology_ab_paragraphs().split())
    colours = doc.split("The readings only colour the page", 1)[1]
    rules, ab_rule = colours.split("The A/B rule", 1)
    assert "A/B" not in rules                         # not among the colouring rules
    ab_rule = ab_rule.split("the A/B is a pilot.", 1)
    assert len(ab_rule) == 2 and "never colours the page" in ab_rule[0]
    assert "only marks its row of the decision guide" in ab_rule[0]


def test_r4_track_e_list_is_complete_and_says_not_evaluable_today():
    evidence = r10.TRACKS["E"]["evidence"]
    assert "linked acquisition" in evidence and "economic champion" in evidence
    for text in (" ".join(guide.BLOCKS["ab"][4].split()),
                 " ".join(_methodology_ab_paragraphs().split())):
        assert "linked acquisition costs, a built economic champion" in text
        assert "Today Track E is not evaluable: the champion is not built, the costs are" \
               " not linked and the journal is not operationally accepted" in text
        assert "Readiness gate shows its current state" in text


def test_r5_ab_help_has_no_hard_coded_decision_date():
    doc = " ".join(_methodology_ab_paragraphs().split())
    six = doc.split("6. Backtest on real outcomes and A/B arms.", 1)[1]
    six = six.split("9. Price, listing and waiting planned together", 1)[0]
    assert "Track E evidence" in six
    assert "express decision of the Product Owner." in six and "17-12-2026" not in six


def test_r6_ab_share_help_does_not_overstate_the_pilot():
    from auction_forever import tuning
    p = tuning.BY_KEY["ab_share"]
    blob = " ".join(p.help.split())
    assert "which objective earns more" not in blob
    assert "a pilot comparison on your own auctions, exploratory evidence only" in blob
    assert p.default == 0.20


def _arms(ga, gb, na=400, nb=200, pa=0.45, pb=0.60) -> dict:
    return {"ab": [{"part": "arm A", "cases": na, "value": pa, "value2": ga},
                   {"part": "arm B", "cases": nb, "value": pb, "value2": gb}]}


def test_b1_wide_gap_without_matching_gold_is_not_called_below_the_signal():
    # review of PR 141, B1: 2 margins or more, but gold per hour missing, tied or opposite
    for ga, gb in ((None, 600), (600, None), (700, 700), (800, 600)):
        v = guide.ab(_arms(ga, gb))
        assert v.headline == "3.5 margins" and v.tone is None and "ab_clear" not in v.rules
        assert "below the" not in v.text
        assert "3.5 margins apart, but gold per hour does not point the same way;" \
               " exploratory either way." in v.text
    assert "below the 2-margin pilot signal" in guide.ab(MID).text
    assert "ab_clear" in guide.ab(_arms(600, 800)).rules
