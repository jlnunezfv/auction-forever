"""Reconfigure: the settings changes proposed for orange / red checks
(reconfigure.py) and the window that stays open next to Settings."""
import os

import pytest

from auction_forever import checks_guide as guide
from auction_forever import reconfigure, tuning
from test_checks_page import RESULT


def test_only_orange_and_red_checks_get_a_plan():
    v = guide.verdicts(RESULT)
    assert reconfigure.available("sale_check", v["sale_check"])          # orange
    assert not reconfigure.available("intrahour", v["intrahour"])        # green
    assert not reconfigure.available("ab", v["ab"])                      # no tone
    assert not reconfigure.available("by_mode", v["by_mode"])
    assert not reconfigure.plan("intrahour", RESULT).needed


def test_every_plan_explains_and_proposes_values_in_range():
    values = tuning.defaults()
    v = guide.verdicts(RESULT)
    for key in reconfigure.BUILDERS:
        if not reconfigure.available(key, v[key]):
            continue
        plan = reconfigure.plan(key, RESULT, values)
        assert plan.problem and plan.matters, key
        assert plan.changes or plan.steps or plan.caution, key
        for c in plan.changes:
            p = c.param
            assert p.clean(c.to) == c.to and c.why and not c.done(values)
            assert c.show_to() != c.show_now()


def test_sale_check_and_hidden_flow():
    plan = reconfigure.plan("sale_check", RESULT, tuning.defaults())
    keys = {c.key: c.to for c in plan.changes}
    # both checks say sales are missed, many relist -> sold rows
    assert keys["hidden_flow"] is True and keys["undercut"] == pytest.approx(0.90)
    # D1 safety change: the factor is never proposed for application
    assert "sale_check_correct" not in keys and "sale_check_correct" not in tuning.BY_KEY
    assert any("never multiplies the demand" in s for s in plan.steps)
    old = dict(tuning.defaults(), sale_check_correct=False)   # a saved old value
    assert all(c.key != "sale_check_correct"
               for c in reconfigure.plan("sale_check", RESULT, old).changes)
    low = {"sale_check": [{"part": "total", "cases": 40, "value": 0.7, "value2": 0.6}]}
    plan = reconfigure.plan("sale_check", low, tuning.defaults())
    assert plan.tone == "red" and "phantom" in plan.problem
    assert {c.key for c in plan.changes} == {"undercut", "sell_target"}
    # hidden flow orange but the sale check disagrees: no change, a hint
    disagree = dict(RESULT, sale_check=[{"part": "total", "cases": 50, "value": 0.6,
                                         "value2": 0.9}])
    plan = reconfigure.plan("hidden_flow", disagree, tuning.defaults())
    assert not plan.changes and "does not agree" in plan.steps[0]


def test_backtest_variant_becomes_its_settings():
    plan = reconfigure.plan("backtest", RESULT, tuning.defaults())
    assert [(c.key, c.to) for c in plan.changes] == [("sell_target", 0.90)]
    assert "13 %" in plan.problem and "several days" in plan.caution
    names = {name for name, _change, _target in __import__(
        "auction_forever.backtest", fromlist=["VARIANTS"]).VARIANTS}
    assert set(reconfigure.VARIANT_SETTINGS) == names - {"current settings"}
    for change in reconfigure.VARIANT_SETTINGS.values():
        assert all(k in tuning.BY_KEY and k in reconfigure.VARIANT_WHY for k in change)


def test_promised_holdout_tiers_intrahour():
    vals = tuning.defaults()
    plan = reconfigure.plan("promised", RESULT, vals)
    assert {c.key for c in plan.changes} == {"own_weight"} and "72%" in plan.problem
    red = dict(RESULT, promised=[{"part": "8h", "cases": 60, "promised": 0.8, "sold": 0.5,
                                  "gap": -0.3}])
    keys = {c.key for c in reconfigure.plan("promised", red, dict(vals, objective=1)).changes}
    assert keys == {"own_weight", "sell_target", "objective"}
    plan = reconfigure.plan("holdout", RESULT, vals)
    assert "(8 h)" in plan.problem and [c.key for c in plan.changes] == ["calibration_cases"]
    assert reconfigure.show("calib_method", 3) == "auto (best one)"
    assert "C" in reconfigure.plan("tiers", RESULT, vals).problem
    plan = reconfigure.plan("intrahour", {}, vals)
    assert plan.tone == "orange" and plan.steps and not plan.changes
    odd = {"intrahour": {"scans": 3, "lag_minutes": 90, "lag_measured": 90}}
    assert [c.key for c in reconfigure.plan("intrahour", odd, vals).changes] == ["lag_scans"]


os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def test_the_window_stays_open_and_fills_settings(tmp_path):
    pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)
    from PySide6.QtWidgets import QApplication

    from auction_forever.config import Config
    from auction_forever.gui.core import Shared
    from auction_forever.gui.main_window import MainWindow
    from auction_forever.prefs import Prefs
    from test_market import make_db

    QApplication.instance() or QApplication([])
    data = make_db(tmp_path)
    shared = Shared(data.db_path, Prefs(tmp_path / "prefs.json"))
    cfg = Config(client_id="id", client_secret="secret")
    saved = []
    shared.actions.update({"config": lambda: cfg, "save_config": lambda c: saved.append(c) or "",
                           "interval": lambda: 15, "progress": lambda: None})
    window = MainWindow(shared)
    try:
        window.go("checks")
        page = window.pages["checks"]
        page.show_checks(RESULT)
        assert page.blocks["sale_check"].reconfigure.isVisibleTo(page)
        assert not page.blocks["intrahour"].reconfigure.isVisibleTo(page)
        win = page.open_reconfigure("backtest")
        assert not win.isModal() and win.isVisible()
        row = win.rows[0]
        assert row.change.key == "sell_target" and "90 %" in row.values.text()
        row.put_button.click()
        settings = window.pages["settings"]
        assert window.current_page() is settings and win.isVisible()   # still open
        assert settings.form_value("sell_target") == pytest.approx(0.90)
        assert "press Save" in row.status.text() and win.save_button.isEnabled()
        settings.refresh()   # new data refreshes the page: the value put stays
        assert settings.form_value("sell_target") == pytest.approx(0.90)
        win.show_setting("sell_target")
        assert settings.search.text() == tuning.BY_KEY["sell_target"].label
        win.save_button.click()
        assert saved[-1].analysis["sell_target"] == pytest.approx(0.90)
        assert not settings.pending
        page.show_checks(RESULT)   # the open window follows new data
        assert win.plan.key == "backtest"
        win.close()
    finally:
        tuning.apply({})
        window.close()
