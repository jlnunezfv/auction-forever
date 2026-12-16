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


def _d1(factor, n=50, extra=()):
    rows = [{"part": "sold -> sold", "cases": 20, "value": 0.4}, *extra,
            {"part": "total", "cases": n, "value": 0.64, "value2": factor,
             "detail": {"application_policy": "neutral", "applied": 1.0}}]
    return dict(RESULT, sale_check=rows)


ECONOMIC = {"undercut", "expiry_clock", "hidden_flow", "sell_target", "sale_check_min"}


@pytest.mark.parametrize("factor, tone", [(1.32, "orange"), (0.6, "red")])
def test_d1_plan_is_informational_for_high_and_low(factor, tone):
    """D1 safety review P0-83: no setting is proposed from the sale check."""
    extra = ({"part": "relist -> sold", "cases": 8, "value": 0.16},
             {"part": "expired -> sold", "cases": 6, "value": 0.12},
             {"part": "sold -> expired", "cases": 5, "value": 0.1})
    plan = reconfigure.plan("sale_check", _d1(factor, extra=extra), tuning.defaults())
    assert plan.tone == tone and plan.changes == [] and not plan.already
    assert plan.problem and plan.matters and "not to validated" in plan.caution
    text = " ".join(plan.steps)
    assert "8 real sales were taken for cancellations" in text
    assert "6 real sales were taken for expiries" in text
    assert "5 counted sales were really expiries" in text
    assert "never multiplies the demand" in text
    assert ("phantom" in plan.problem) is (factor < 1)


def test_d1_near_neutral_has_no_plan_and_no_changes():
    plan = reconfigure.plan("sale_check", _d1(1.02), tuning.defaults())
    assert plan.tone == "green" and not plan.needed and plan.changes == []


@pytest.mark.parametrize("values", [tuning.defaults(),
                                    dict(tuning.defaults(), hidden_flow=True, undercut=0.9,
                                         expiry_clock=False, sell_target=0.6)])
def test_no_d1_plan_changes_an_economic_setting(values):
    for factor in (1.32, 0.6, 1.02, None):
        for extra in ((), ({"part": "relist -> sold", "cases": 30, "value": 0.6},),
                      ({"part": "expired -> sold", "cases": 30, "value": 0.6},)):
            plan = reconfigure.plan("sale_check", _d1(factor, extra=extra), values)
            assert not {c.key for c in plan.changes} & ECONOMIC, (factor, extra)


def test_old_d1_rows_get_the_same_informational_plan():
    old = dict(RESULT, sale_check=[
        {"part": "relist -> sold", "cases": 8, "value": 0.16},
        {"part": "total", "cases": 189, "value": 0.6, "value2": 1.3333,
         "detail": {"true_sold": 60, "counted_sold": 45}}])
    plan = reconfigure.plan("sale_check", old, tuning.defaults())
    assert plan.changes == [] and "never multiplies the demand" in " ".join(plan.steps)
    assert "applied then unknown" in guide.sale_check(old).text
    assert "sale_check_correct" not in tuning.BY_KEY


@pytest.mark.parametrize("d1", [1.32, 0.9, None])
def test_hidden_flow_plan_never_uses_d1_as_evidence(d1):
    result = _d1(d1)
    plan = reconfigure.plan("hidden_flow", result, tuning.defaults())
    assert plan.tone == "orange" and plan.changes == []
    assert "Sale check" not in " ".join(plan.steps)
    assert "not identified sales" in plan.matters and "not to validated" in plan.caution
    on = reconfigure.plan("hidden_flow", result, dict(tuning.defaults(), hidden_flow=True))
    assert on.changes == []     # the setting is left as it is either way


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
