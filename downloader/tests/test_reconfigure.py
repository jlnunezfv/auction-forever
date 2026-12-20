"""Reconfigure: what an orange / red check means and what would settle it
(reconfigure.py), and the window that stays open next to Settings.

G1 (audit report 39 §10, Product Owner decisions Q1, Q5 and Q6 of
17-12-2026): the backtest, kept-aside, grades and promised rules are
read-only and can never produce or apply a settings change; only the
operational in-game timing rule proposes changes."""
import hashlib
import json
import os
import re

import pytest

from auction_forever import checks_guide as guide
from auction_forever import checks, methodology, reconfigure, tuning
from auction_forever import readiness10g as r10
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


READ_ONLY = ("backtest", "holdout", "tiers", "promised")
# tuning.defaults() on main c518144, before G1: G1 changes no default
DEFAULTS_SHA256 = "f833ca1bc61c752e94d21f51a77cffecedb0c1078184d2e91be36aacccb4b3a5"
# added by 10G.2-D (Sync & health), not economic: display thresholds of the
# sync page, left out of the pinned digest and checked by value instead
SYNC_KEYS = {"sync_import_wait_minutes": 15.0, "sync_receipt_wait_hours": 3.0,
             "sync_data_old_hours": 24.0, "sync_buffer_warn_share": 0.75,
             # 10G.4-B (docs/audit/42): won mail evidence linking, not economic
             "won_mail_window_hours": 3.0, "won_mail_price_tolerance": 1}
# report 44 (flip recent support): economic settings added after the pinned digest,
# left out of it and pinned here by value
ADDED_KEYS = {"flip_support": True, "flip_support_hours": 0, "flip_support_share": 1.0,
              "flip_support_min_sales": 5, "flip_support_coverage": 0.5,
              "flip_support_max_age": 6.0,
              # report 45 decision 12 (PR A2a): age limit of the flip-target evidence
              "flip_target_max_age": 6.0,
              # report 45, PR B1: the automatic buy list's guarantees and exclusions
              "flip_auto_budget": 0, "flip_auto_max_age": 6.0, "flip_exclude_days": 0,
              # report 45, PR A0: clock skew between Blizzard's scan time and this PC
              "scan_clock_tolerance": 0.25,
              # report 45, PR C1: when a changed list is sent to the addon
              "list_sync_delay_seconds": 2.0, "list_sync_retry_seconds": 30.0,
              "list_sync_quit_wait_seconds": 10.0, "list_sync_stale_warn_after": 3,
              # report 45 B2a (Q4): the automatic spending limit, 0 = none, 24 h window
              "flip_auto_spend_cap": 0, "flip_auto_spend_window": 1}
# report 45, PR B1 (decision 2): defaults changed on purpose after the pinned digest,
# pinned here by value; the digest is taken with the value it had
CHANGED_KEYS = {"flip_auto_buy_list": (True, False)}   # key: (pinned, now)


def defaults_without_sync() -> dict:
    d = tuning.defaults()
    assert {k: d[k] for k in SYNC_KEYS} == SYNC_KEYS
    assert {k: d[k] for k in ADDED_KEYS} == ADDED_KEYS
    assert {k: d[k] for k in CHANGED_KEYS} == {k: v[1] for k, v in CHANGED_KEYS.items()}
    d.update({k: v[0] for k, v in CHANGED_KEYS.items()})
    return {k: v for k, v in d.items() if k not in SYNC_KEYS and k not in ADDED_KEYS}


def _results():
    """Readings that drove every branch of the four rules' old proposals."""
    red = dict(RESULT, promised=[{"part": "8h", "cases": 60, "promised": 0.8, "sold": 0.5,
                                  "gap": -0.3}])
    brier = dict(RESULT, holdout=dict(RESULT["holdout"], scores=[
        {"part": "all survival", "cases": 400, "brier": 0.30, "ece": 0.2},
        {"part": "8h survival", "cases": 130, "brier": 0.31, "ece": 0.2}]))
    big = dict(RESULT, backtest=RESULT["backtest"] + [
        {"part": "undercut 5 %", "cases": 200, "value": 0.6, "value2": 9000, "detail": {}}])
    return [RESULT, red, brier, big]


def _values():
    d = tuning.defaults()
    return [d, dict(d, objective=1), dict(d, calib_method=0, survival_mode=0),
            dict(d, recalibrate_on_own_results=False, own_weight=1.0, sell_target=0.6),
            dict(d, calibration_cases=200)]


@pytest.mark.parametrize("key", READ_ONLY)
def test_the_four_rules_never_produce_a_settings_change(key):
    seen_needed = False
    for result in _results():
        for values in _values():
            before = dict(values)
            plan = reconfigure.plan(key, result, values)
            assert plan.changes == [] and plan.already == [], (key, result is RESULT)
            assert values == before            # the values given are never touched
            assert plan.kind == "read-only"
            if plan.needed:
                seen_needed = True
                review = r10.RECONFIGURE_REVIEW[key]
                st = plan.settle
                assert st is not None and st.track == review["track"]
                assert st.evidence == review["evidence_before_any_change"]
                assert st.insufficient == review["concern"]
                assert st.used_to_propose == [tuning.BY_KEY[c].label if c in tuning.BY_KEY
                                              else c for c in review["changes"]]
                assert "Not validated by recorded evidence" in st.state
                assert all(n.split(":")[0].split()[-1] in r10.TRACKS for n in st.track_names)
                assert plan.caution == reconfigure.NO_CHANGE
    assert seen_needed, key


@pytest.mark.parametrize("key", READ_ONLY + reconfigure.INFORMATIONAL)
def test_what_would_settle_this_says_nothing_stale(key):
    """Review of PR 137 (B1): the window's texts come from RECONFIGURE_REVIEW;
    none may claim a proposal, name code, or show a raw settings key."""
    st = reconfigure.settle(key)
    texts = [st.insufficient, st.evidence, st.state, *st.used_to_propose, *st.track_names]
    blob = " ".join(texts)
    assert "proposes the change" not in blob and "reconfigure." not in blob
    words = set(re.findall(r"[a-z]+(?:_[a-z0-9]+)+", blob))
    assert not words & set(tuning.BY_KEY), words & set(tuning.BY_KEY)
    track_a = r10.track_status({"confirmatory": {}}, {"project_status": "x"},
                               r10.reconfigure_review())["A"]["why"]
    assert "read-only" in track_a and "rules propose" not in track_a


def test_plan_turns_a_refused_proposal_into_no_change(monkeypatch):
    def rogue(b, result, v):
        b.plan.problem = "observed"
        b.change("sell_target", 0.9, "why")
    monkeypatch.setitem(reconfigure.BUILDERS, "backtest", rogue)
    plan = reconfigure.plan("backtest", RESULT, tuning.defaults())
    assert plan.changes == [] and plan.settle is not None and plan.problem == "observed"


@pytest.mark.parametrize("key", READ_ONLY + reconfigure.INFORMATIONAL)
def test_a_builder_refuses_to_propose_for_non_operational_rules(key):
    plan = reconfigure.Plan(key, "t", "orange", "", "", "")
    b = reconfigure._Builder(plan, tuning.defaults())
    with pytest.raises(PermissionError):
        b.change("sell_target", 0.9, "why")
    assert plan.changes == []


def test_rule_kinds_match_the_readiness_review():
    review = r10.reconfigure_review()
    assert set(reconfigure.READ_ONLY) == set(review["economic_or_calibration_proposals"])
    assert set(reconfigure.OPERATIONAL) == set(review["operational_proposals"])
    assert set(reconfigure.INFORMATIONAL) == {
        k for k, v in r10.RECONFIGURE_REVIEW.items() if not v["changes"]}
    assert set(reconfigure.BUILDERS) == set(
        reconfigure.READ_ONLY + reconfigure.OPERATIONAL + reconfigure.INFORMATIONAL)
    assert not review["missing_review"] and not review["stale_review"]
    assert review["validated_by_recorded_evidence"] == []
    for k in reconfigure.BUILDERS:
        for t in r10.RECONFIGURE_REVIEW[k]["track"].split("/"):
            assert t in r10.TRACKS
    assert reconfigure.button_label("intrahour") == "Reconfigure (operational)"
    assert reconfigure.button_label("backtest") == "What would settle this?"


def test_operational_timing_still_proposes_its_settings():
    vals = tuning.defaults()
    plan = reconfigure.plan("intrahour", {}, vals)        # no scans
    assert plan.kind == "operational" and plan.tone == "orange" and plan.settle is None
    assert plan.steps and not plan.changes and plan.already    # ingame_timing already on
    off = reconfigure.plan("intrahour", {}, dict(vals, ingame_timing=False))
    assert [(c.key, c.to) for c in off.changes] == [("ingame_timing", True)]
    odd = {"intrahour": {"scans": 3, "lag_minutes": 90, "lag_measured": 90}}
    plan = reconfigure.plan("intrahour", odd, vals)
    assert [(c.key, c.to) for c in plan.changes] == [("lag_scans", 30)]
    assert all(c.key in tuning.BY_KEY and c.param.clean(c.to) == c.to for c in plan.changes)


def test_defaults_values_and_demand_factors_are_unchanged():
    d = defaults_without_sync()
    digest = hashlib.sha256(json.dumps(d, sort_keys=True, default=str).encode()).hexdigest()
    assert digest == DEFAULTS_SHA256 and len(d) == 289
    current = dict(tuning.current())
    for key in reconfigure.BUILDERS:
        for result in _results():
            reconfigure.plan(key, result)
    assert tuning.current() == current
    assert checks.D1_APPLIED == 1.0 and checks.D1_POLICY == "neutral"
    assert checks.HIDDEN_FLOW is False and d["hidden_flow"] is False


OBSOLETE = ("Keep the correction on", "turning the hidden flow on", "Change that setting",
            "aim for higher chances", "Change it only if it keeps winning",
            "two pointing the same way", "Change a setting only when")


def test_texts_drop_the_obsolete_advice_and_name_existing_things():
    texts = [x for row in guide.DECISIONS for x in row[1:]] + [guide.ROUTINE]
    texts += [x for blk in guide.BLOCKS.values() for x in blk] + [g[1] for g in guide.GROUPS]
    tuning.apply({})
    texts.append(methodology.markdown())
    blob = " ".join(texts)
    for phrase in OBSOLETE:
        assert phrase not in blob, phrase
    for t in re.findall(r"Track ([A-Z])\b", blob):
        assert t in r10.TRACKS
    # every rule key of the guide is produced by a reader
    rules = {k for k, *_ in guide.DECISIONS}
    assert {"sale_high", "sale_low", "hidden_high", "bt_variant", "promise_red"} <= rules


@pytest.mark.parametrize("d1", [None, 0.6, 1.32])
def test_hidden_flow_reading_never_uses_d1(d1):
    rows = [] if d1 is None else [{"part": "total", "cases": 50, "value": 0.6, "value2": d1}]
    v = guide.hidden_flow(dict(RESULT, sale_check=rows))
    assert "hidden_high" in v.rules and "nothing to change" in v.text


os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def _window(tmp_path):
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
    return MainWindow(shared), saved


def test_read_only_windows_explain_and_offer_no_settings_action(tmp_path):
    window, saved = _window(tmp_path)
    try:
        window.go("checks")
        page = window.pages["checks"]
        page.show_checks(RESULT)
        settings = window.pages["settings"]
        before = settings.form_value("sell_target")
        for key in ("backtest", "holdout", "tiers", "promised", "sale_check"):
            block = page.blocks[key]
            assert not block.reconfigure.isHidden(), key   # G2: cards sit in tabs
            assert block.reconfigure.text() == "What would settle this?"
            win = page.open_reconfigure(key)
            assert not win.isModal() and win.isVisible()
            assert win.rows == [] and not win.put_all.isVisibleTo(win)
            assert not win.save_button.isVisibleTo(win)
            assert win.windowTitle().startswith("What would settle this?")
            win.close()
        assert saved == [] and settings.form_value("sell_target") == before
        assert not settings.pending
    finally:
        tuning.apply({})
        window.close()


def test_the_operational_window_stays_open_and_fills_settings(tmp_path):
    window, saved = _window(tmp_path)
    odd = dict(RESULT, intrahour={"scans": 3, "lag_minutes": 90, "lag_measured": 90})
    try:
        window.go("checks")
        page = window.pages["checks"]
        page.show_checks(odd)
        assert page.blocks["intrahour"].reconfigure.text() == "Reconfigure (operational)"
        win = page.open_reconfigure("intrahour")
        assert not win.isModal() and win.isVisible()
        assert win.windowTitle().startswith("Reconfigure (operational)")
        row = win.rows[0]
        assert row.change.key == "lag_scans" and "30" in row.values.text()
        row.put_button.click()
        settings = window.pages["settings"]
        assert window.current_page() is settings and win.isVisible()   # still open
        assert settings.form_value("lag_scans") == 30
        assert "press Save" in row.status.text() and win.save_button.isEnabled()
        win.save_button.click()
        assert saved[-1].analysis["lag_scans"] == 30
        page.show_checks(odd)   # the open window follows new data
        assert win.plan.key == "intrahour"
        win.close()
    finally:
        tuning.apply({})
        window.close()
