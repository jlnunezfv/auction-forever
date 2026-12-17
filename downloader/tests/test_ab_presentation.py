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
