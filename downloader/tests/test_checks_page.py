"""The Checks of the method page: readings of every check (checks_guide.py)
and the page itself."""
import os

import pytest

from auction_forever import checks_guide as guide

RESULT = {
    "sale_check": [
        {"part": "sold -> sold", "cases": 20, "value": 0.4},
        {"part": "expired -> expired", "cases": 12, "value": 0.24},
        {"part": "relist -> sold", "cases": 8, "value": 0.16},
        {"part": "sold -> expired", "cases": 5, "value": 0.1},
        {"part": "unknown -> sold", "cases": 5, "value": 0.1},
        {"part": "total", "cases": 50, "value": 0.64, "value2": 1.32},
    ],
    "hidden_flow": [{"part": "total", "cases": 40, "value": 0.08, "value2": 1.2,
                     "detail": {"seen_units": 100000, "hidden_units": 8000}}],
    "backtest": [
        {"part": "current settings", "cases": 180, "value": 0.42, "value2": 6100,
         "detail": {"hours": 8, "waited": 20}, "computed_at": 1_700_000_000},
        {"part": "chance 90 %", "cases": 190, "value": 0.55, "value2": 6900,
         "detail": {"price_vs_current": 0.93, "waited": 10}},
        {"part": "no floor", "cases": 200, "value": 0.47, "value2": 5500, "detail": {}},
    ],
    "ab": [{"part": "arm A", "cases": 120, "value": 0.45, "value2": 600},
           {"part": "arm B", "cases": 30, "value": 0.60, "value2": 800}],
    "holdout": {
        "choice": {"calibration": "platt", "survival": True,
                   "why": "lowest Brier score on the kept cases"},
        "scores": [{"part": "all raw", "cases": 400, "brier": 0.199, "ece": 0.08},
                   {"part": "all survival", "cases": 400, "brier": 0.151, "ece": 0.04},
                   {"part": "8h survival", "cases": 130, "brier": 0.16, "ece": 0.12}],
        "tiers": [{"tier": "10-100 a day", "cases": 250, "ece": 0.04, "grade": "A"},
                  {"tier": "under 1 a day", "cases": 25, "ece": 0.03, "grade": "C"}],
    },
    "intrahour": {"scans": 12, "alive": 8000, "gone": 1500, "posted": 900, "changed": 2100,
                  "lag_minutes": 17},
    "promised": [{"part": "8h", "cases": 60, "promised": 0.72, "sold": 0.58, "gap": -0.14,
                  "median_hours_to_sell": 3.5}],
    "by_mode": [{"mode": "app", "mode_name": "App", "posts": 10, "sell_through": 0.5, "net": 1000,
                 "gold_per_hour": 50, "extra": 10},
                {"mode": "undercut", "mode_name": "Undercut", "posts": 5, "sell_through": 0.8, "net": 900,
                 "gold_per_hour": 80, "extra": 0}],
}


def test_readings_follow_the_decision_guide():
    v = guide.verdicts(RESULT)
    assert v["sale_check"].tone == "orange" and "1.32" in v["sale_check"].headline
    assert "sale_high" in v["sale_check"].rules
    assert v["hidden_flow"].tone == "orange" and "hidden_high" in v["hidden_flow"].rules
    assert v["backtest"].tone == "orange" and v["backtest"].headline.startswith("chance 90 %")
    assert v["holdout"].tone == "orange" and "8h" in v["holdout"].text  # survival in use
    assert v["tiers"].headline == "A×1 C×1" and "grade_c" in v["tiers"].rules
    # the lecture's example: 15 points apart, 1.5 margins: not proven
    assert v["ab"].tone is None and "1.5 margins" in v["ab"].text
    assert round(guide.ab_margin(0.45, 120, 0.60, 30), 2) == 0.10
    assert v["intrahour"].tone == "green" and "17 minutes" in v["intrahour"].text
    assert v["promised"].tone == "orange"
    assert v["by_mode"].headline == "Undercut"
    assert {"sale_high", "hidden_high", "bt_variant", "ece_bad", "grade_c"} \
        <= guide.active_rules(RESULT)


def test_readings_without_data_and_edges():
    v = guide.verdicts({})
    assert set(v) == set(guide.BLOCKS) and all(x.tone is None for k, x in v.items()
                                               if k != "intrahour")
    assert "scans_none" in v["intrahour"].rules
    neg = guide.intrahour({"intrahour": {"scans": 1, "lag_minutes": 0.0, "lag_measured": -3.2,
                                         "lag_samples": 10}})
    assert neg.tone == "orange" and "-3.2 minutes" in neg.text and "0 is used" in neg.text
    none = guide.intrahour({"intrahour": {"scans": 1, "lag_minutes": 0.0, "lag_measured": None,
                                          "lag_samples": 0}})
    assert none.tone == "green" and "not measured yet" in none.text
    few = {"sale_check": [{"part": "total", "cases": 10, "value": 0.7, "value2": 0.6}]}
    assert "Only 10 checked" in guide.sale_check(few).text
    low = {"sale_check": [{"part": "total", "cases": 40, "value": 0.7, "value2": 0.6}]}
    assert guide.sale_check(low).tone == "red"
    tie = {"backtest": [{"part": "current settings", "value2": 100},
                        {"part": "no floor", "value2": 105}]}
    assert "bt_current" in guide.backtest(tie).rules
    bad = {"holdout": {"choice": {"calibration": "none"},
                       "scores": [{"part": "all raw", "brier": 0.3, "ece": 0.2}]}}
    assert guide.holdout(bad).tone == "red"
    assert guide.promise_tone(-0.2) == "red" and guide.promise_tone(0.02) == "green"
    clear = {"ab": [{"part": "arm A", "cases": 400, "value": 0.45, "value2": 600},
                    {"part": "arm B", "cases": 200, "value": 0.60, "value2": 800}]}
    assert "ab_clear" in guide.ab(clear).rules
    assert guide.verdicts({"backtest": [{"part": "current settings", "value2": "x"}]})


def test_every_block_has_its_texts_and_a_group():
    keys = [k for _t, _q, ks in guide.GROUPS for k in ks]
    assert sorted(keys) == sorted(guide.BLOCKS) == sorted(guide.READERS)
    for title, question, short, columns, detail in guide.BLOCKS.values():
        assert title and question.endswith(("?", "here.")) and short and columns
        assert "What to do" in detail or "Caution" in detail or "same table" in detail
    rules = {k for k, *_ in guide.DECISIONS}
    assert len(rules) == len(guide.DECISIONS)


os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def test_the_page(tmp_path):
    pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)
    from PySide6.QtWidgets import QApplication

    from auction_forever.gui.page_checks import ChecksPage

    QApplication.instance() or QApplication([])

    class Shared:
        def go(self, key):
            pass

    shared = Shared()
    shared.data = shared.prefs = None
    page = ChecksPage(shared)
    page.show_checks(RESULT)
    assert "1.32" in page.blocks["sale_check"].verdict.text()   # G2: tiles became cards
    assert "relist -&gt; sold" in page.blocks["sale_check"].data.text() \
        or "relist -> sold" in page.blocks["sale_check"].data.text()
    assert "chance 90 %" in page.blocks["backtest"].data.text()
    assert "margin of error about 10 points" in page.blocks["ab"].data.text()
    assert page.decisions.text().count("▶") >= 5
    page.show_info(*guide.BLOCKS["backtest"][:1], guide.BLOCKS["backtest"][4])
    assert "queue rule" in page.dialog.text.toPlainText()
    page.dialog.close()
    page.go_to("promised")
    page.show_checks({})
    assert not page.blocks["sale_check"].data.isVisibleTo(page)
