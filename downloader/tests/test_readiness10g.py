"""PR 10G: the forecast validation readiness gate (readiness10g.py,
docs/audit/26): versioned semantics, target B outcomes, journal and legacy
funnels, metrics, the preregistered fail-closed evaluation and the Track A
review of the Reconfigure rules."""

import copy

import pytest

from auction_forever import readiness10g as rg
from auction_forever import selectionbias as sb
from auction_forever import validationbaseline as vb
from auction_forever.history import HistoryDB

from test_outcomes import H, T0, dec, journal, mail, post, put_mail, put_post

CUT = T0 + 200 * H


@pytest.fixture
def db(tmp_path):
    d = HistoryDB(tmp_path / "history.db")
    yield d
    d.close()


def obs(qty=5, listing=24, sales=(), end_h=None, cancel_h=None, complete=True,
        ambiguous=False):
    return sb.Obs("k", "post", 1, (1, ""), T0, 1.0, qty, listing, list(sales), end_h, cancel_h,
                  complete, ambiguous=ambiguous)


# -- semantics and the preregistration ---------------------------------------------------------
def test_target_b_states_and_bounds():
    assert rg.target_b(obs(sales=[(3.0, 5)]), 8)["state"] == "event"
    no = rg.target_b(obs(end_h=24.0), 8)
    assert no["state"] == "non_event" and no["value"] == 0.0
    # a sale mailed half an hour after h may have taken place before it
    unc = rg.target_b(obs(sales=[(8.5, 5)]), 8)
    assert unc["state"] == "timing_uncertain" and unc["value"] == 0.0
    assert (unc["lo"], unc["hi"]) == (0.0, 1.0)
    assert rg.target_b(obs(listing=2, sales=[(1.0, 5)]), 8)["state"] == \
        "listing_shorter_than_horizon"
    assert rg.target_b(obs(cancel_h=1.0, end_h=1.0), 8)["state"] == "censored_cancellation"
    assert rg.target_b(obs(sales=[(1.0, 5)], ambiguous=True), 8)["state"] == \
        "ambiguous_identity"
    assert rg.target_b(obs(complete=False), 8)["state"] == "outcome_incomplete"
    part = rg.target_b(obs(sales=[(1.0, 2)], end_h=24.0), 8)
    assert part["state"] == "non_event" and part["any_unit"] == 1.0
    assert part["semantics_disagree"]


def test_timing_sensitivity_widens_with_the_lag():
    t = rg.timing_sensitivity(obs(sales=[(10.0, 5)], end_h=None), 8)
    assert t["1h"] == 0.0 and t["2h"] is None and t["8h"] is None


def test_the_preregistration_is_frozen_by_its_hash(monkeypatch):
    h = rg.prereg_sha256()
    assert h == rg.prereg_sha256() and len(h) == 64
    changed = copy.deepcopy(rg.PREREGISTRATION)
    changed["minimum_sample"]["per_stratum"] = 100
    monkeypatch.setattr(rg, "PREREGISTRATION", changed)
    assert rg.prereg_sha256() != h
    assert rg.PREREG_NOT_BEFORE > T0
    assert not rg.FORECAST_SEMANTICS["general_full_stack"]["family_recorded"]


def test_every_reconfigure_rule_is_reviewed():
    r = rg.reconfigure_review()
    assert r["missing_review"] == [] and r["stale_review"] == []
    assert "promised" in r["proposing_changes"] and "sale_check" not in r["proposing_changes"]
    assert r["validated_by_recorded_evidence"] == []
    assert set(rg.TRACKS) == {"A", "B", "C", "D", "E"}


# -- the journal funnel -------------------------------------------------------------------------
def shown(db, did, chance=0.8, h=8, rec_price=100, action_price=100, prov=True, rec_qty=5,
          dur=24, version="2.10.1", models="1|x|y|z", exec_status=None):
    db.conn.execute("UPDATE dj_decision SET shown_chance = ?, shown_chance_h = ?, rec_kind ="
                    " 'POST', rec_price = ?, action_price = ?, rec_qty = ?, rec_duration_h = ?,"
                    " action_duration_h = ?, data_computed_at = ?, data_published_at = ?,"
                    " addon_version = ?, model_versions = ? WHERE decision_id = ?",
                    (chance, h, rec_price, action_price, rec_qty, dur, dur,
                     T0 - 2 * H if prov else None, T0 - H if prov else None, version, models,
                     did))
    if exec_status:
        db.conn.execute("UPDATE dj_decision SET exec_status = ? WHERE decision_id = ?",
                        (exec_status, did))


def test_the_journal_funnel_is_per_horizon_and_family(db):
    cases = [
        (1, 2589, T0, [(2 * H, "sold")], {}),                         # 8 h event
        (2, 5471, T0, [(24 * H + 60, "expired")], {}),                # 8 h non-event
        (3, 1608, T0, [(2 * H, "sold")], None),                       # no chance
        (4, 7909, T0, [(2 * H, "sold")], {"models": None}),           # no model version
        (5, 8153, T0, [(2 * H, "sold")], {"prov": False}),            # no provenance
        (6, 2592, T0, [(2 * H, "sold")], {"action_price": 90}),       # not the rec
        (7, 2593, T0, [(2 * H, "sold")], {"exec_status": "failed"}),  # execution failed
        (8, 2594, CUT - 20 * H, [], {}),                              # immature
        (9, 2595, T0, [(8 * H + 1800, "sold")], {}),                  # timing-uncertain
        (10, 2596, T0, [(3 * H, "sold")], {"h": 24}),                 # 24 h event
        (11, 2597, T0, [(1 * H, "cancelled")], {}),                   # censored
    ]
    for n, item, at, mails, _j in cases:
        put_post(db, post(n, item=item, at=at, decision=f"i:s:{n}"))
        for k, (dt, kind) in enumerate(mails):
            put_mail(db, mail(100 * n + k, at + dt, kind, item=item))
    journal(db, [dec(f"i:s:{n}", n, item, "POST", 5, 100, "confirmed", 5, link="explicit",
                     at=at) for n, item, at, _m, _j in cases])
    for n, _i, _a, _m, j in cases:
        if j is not None:
            shown(db, f"i:s:{n}", **j)
    g = rg.journal_funnel(db.conn, "eu", vb.times_of(CUT), gear=set())
    f8 = g["funnel"]["8h|general_full_stack"]
    assert g["post_decisions_without_forecast"] == 1
    assert f8["forecast_recorded"] == 9
    assert f8["model_version_recorded"] == 8
    assert f8["temporal_provenance"] == 7
    assert f8["action_compatible"] == 6
    assert f8["execution_not_contradicted"] == 5
    assert f8["mature"] == 4
    assert f8["outcome_complete_unambiguous"] == 3            # the cancellation censored
    assert f8["event_decided_without_timing_uncertainty"] == 2
    assert g["outcome_states"]["8h|general_full_stack"] == {
        "censored_cancellation": 1, "event": 1, "non_event": 1, "timing_uncertain": 1}
    assert g["funnel"]["24h|general_full_stack"]["event_decided_without_timing_uncertainty"] \
        == 1
    for h in rg.HORIZONS:
        assert g["funnel"][f"{h}h|gear_variant"]["post_decisions"] == 0
    o = [x for x in g["_obs"] if x["key"] == "8h|general_full_stack"]
    assert sorted(x["state"] for x in o) == ["event", "non_event", "timing_uncertain"]
    assert all(x["recorded"] for x in o)


def test_gear_items_are_their_own_stratum(db):
    put_post(db, post(1, item=2589, decision="i:s:1"))
    put_mail(db, mail(1, T0 + 2 * H, "sold"))
    journal(db, [dec("i:s:1", 1, 2589, "POST", 5, 100, "confirmed", 5, link="explicit")])
    shown(db, "i:s:1")
    g = rg.journal_funnel(db.conn, "eu", vb.times_of(CUT), gear={2589})
    assert "8h|general_full_stack|gear_item" in g["funnel"]
    assert "8h|general_full_stack" not in g["funnel"]


def test_a_conflicted_decision_leaves_the_funnel(db):
    put_post(db, post(1, decision="i:s:1"))
    put_mail(db, mail(1, T0 + 2 * H, "sold"))
    journal(db, [dec("i:s:1", 1, 2589, "POST", 5, 100, "confirmed", 5, link="explicit")])
    shown(db, "i:s:1")
    db.conn.execute("INSERT INTO dj_conflict (region, record_id, payload_hash, kind, raw,"
                    " found_at) VALUES ('eu','i:s:1','x','decision','',?)", (T0,))
    f = rg.journal_funnel(db.conn, "eu", vb.times_of(CUT), gear=set())["funnel"]
    assert f["8h|general_full_stack"]["one_consistent_post"] == 1
    assert f["8h|general_full_stack"]["no_conflict"] == 0


# -- the legacy recorded forecasts --------------------------------------------------------------
def test_the_legacy_funnel_is_exploratory_and_heuristic(db):
    put_post(db, post(1, item=2589, dur=24))
    put_mail(db, mail(1, T0 + 2 * H, "sold", item=2589))
    put_post(db, post(2, item=5471, dur=24))                   # price 10 % off: not linked
    put_post(db, post(3, item=1608, dur=2))                    # listing shorter than 8 h
    for item, price in ((2589, 101), (5471, 110), (1608, 100)):
        db.conn.execute("INSERT INTO rec_journal (region, market, at, item_id, suffix,"
                        " rec_price, rec_prob_8h) VALUES ('eu','pve_horde',?,?,'',?,0.6)",
                        (T0 - H, item, price))
    lf = rg.legacy_funnel(db.conn, "eu", vb.times_of(CUT), gear=set())
    f = lf["funnel"]
    assert (f["posts"], f["rec_journal_row_in_24h"], f["price_within_2pct"]) == (3, 3, 2)
    assert f["target_b_listing"] == 1 and f["event_decided_without_timing_uncertainty"] == 1
    assert "never confirmatory" in lf["status"]
    assert lf["_obs"][0]["forecast"] == 0.6 and lf["_obs"][0]["forecast_age_h"] == 1.0


# -- metrics ------------------------------------------------------------------------------------
def test_brier_auc_and_reliability():
    assert rg.brier([(1.0, 1), (0.0, 0)]) == 0.0
    assert rg.brier([(0.5, 1), (0.5, 0)]) == 0.25
    assert rg.auc([(0.9, 1), (0.1, 0)]) == 1.0
    assert rg.auc([(0.5, 1), (0.5, 0)]) == 0.5
    assert rg.auc([(0.5, 1)]) is None
    pairs = [(i / 300, int(i % 3 == 0)) for i in range(300)]
    r = rg.reliability(pairs)
    assert len(r["bins"]) == 10 and r["ece"] is not None
    few = rg.reliability(pairs[:90])
    assert len(few["bins"]) == 3 and few["ece"] is None


def synthetic(n=600, items=40, days=20, start=None, uncertain=0, recorded=True, key="8h|g"):
    start = rg.PREREG_NOT_BEFORE if start is None else start
    out = []
    for i in range(n):
        c = 0.2 + 0.6 * ((i * 7) % 100) / 100
        e = float((i * 13) % 100 < c * 100)
        out.append({"key": key, "horizon": 8, "forecast": c, "value": e, "lo": e, "hi": e,
                    "state": "timing_uncertain" if i < uncertain else
                    ("event" if e else "non_event"), "any_unit": e,
                    "semantics_disagree": False,
                    "timing": {f"{lag:g}h": e for lag in sb.TIMING_LAGS},
                    "item": i % items, "variant": f"{i % items}:", "day": i % days,
                    "at": start + (i % days) * 86400, "recorded": recorded})
    return out


def test_metrics_report_cluster_intervals_and_bounds():
    m = rg.metrics(synthetic())
    assert m["n"] == 600 and m["brier_ci_items"] and m["citl_ci_items"]
    assert m["brier_ci_items"][0] <= m["brier"] <= m["brier_ci_items"][1]
    assert m["brier_bounds_timing"][0] == m["brier_bounds_timing"][1]
    small = rg.metrics(synthetic(n=50, items=5))
    assert small["brier_ci_items"] is None          # fewer than 20 item clusters


# -- the fail-closed evaluation -----------------------------------------------------------------
def evaluate(xs, **kw):
    args = {"confirmatory_from": rg.PREREG_NOT_BEFORE, "cutoff": rg.PREREG_NOT_BEFORE
            + 60 * 86400, "prereg_hash": rg.prereg_sha256(), "operationally_accepted": True}
    args.update(kw)
    return rg.evaluate(xs, **args)


def test_evaluation_runs_only_when_every_condition_holds():
    ok = evaluate(synthetic())
    assert ok["status"] == "evaluated"
    assert ok["strata"]["8h|g"]["metrics"]["n"] == 600


@pytest.mark.parametrize("change, reason", [
    ({"prereg_hash": "x"}, "preregistration hash"),
    ({"confirmatory_from": None}, "confirmatory start"),
    ({"confirmatory_from": rg.PREREG_NOT_BEFORE - 1}, "confirmatory start"),
    ({"operationally_accepted": False}, "not operationally accepted"),
    ({"cutoff": rg.PREREG_NOT_BEFORE + 5 * 86400}, "immature"),
])
def test_evaluation_fails_closed_on_global_conditions(change, reason):
    r = evaluate(synthetic(), **change)
    assert r["status"] == "not_evaluable"
    assert any(reason in x for x in r["strata"]["8h|g"]["reasons"])


@pytest.mark.parametrize("data, reason", [
    (synthetic(n=200), "observations <"),
    (synthetic(items=10), "items <"),
    (synthetic(days=5), "days <"),
    (synthetic(uncertain=100), "timing-uncertain"),
    (synthetic(recorded=False), "reconstructed"),
    (synthetic(start=rg.PREREG_NOT_BEFORE - 86400), "before the confirmatory start"),
])
def test_evaluation_fails_closed_per_stratum(data, reason):
    r = evaluate(data)
    assert r["status"] == "not_evaluable"
    assert any(reason in x for x in r["strata"]["8h|g"]["reasons"])


def test_the_base_rate_reference_is_embargoed():
    ref = synthetic(start=rg.PREREG_NOT_BEFORE - 40 * 86400)
    late = synthetic(n=10, start=rg.PREREG_NOT_BEFORE - 86400)
    for x in late:
        x["value"] = 1.0                               # would move the base rate if used
    a = evaluate(synthetic(), reference=ref)
    b = evaluate(synthetic(), reference=ref + late)
    ka = a["strata"]["8h|g"]["metrics"]["brier_skill_vs_exploratory_base_rate"]
    assert ka is not None
    assert ka == b["strata"]["8h|g"]["metrics"]["brier_skill_vs_exploratory_base_rate"]


# -- readiness on a database --------------------------------------------------------------------
def test_compute_is_deterministic_and_not_ready_without_journal(db):
    put_post(db, post(1))
    put_mail(db, mail(1, T0 + 2 * H, "sold"))
    a = rg.compute(db.conn, "eu", vb.times_of(CUT))
    b = rg.compute(db.conn, "eu", vb.times_of(CUT))
    assert a["header"]["report_sha256"] == b["header"]["report_sha256"]
    assert not a["gate"]["ready"]
    assert a["track_status"]["D"]["status"] == "not_evaluable"
    assert a["requirements"]["8h|gear_variant"]["blocked"]
    assert a["prospective"]["decisions"] == 0 and not a["prospective"]["operationally_accepted"]


def test_requirements_scale_with_the_design_effect():
    r = rg.requirements({"design_effect": 2.0, "items": 5, "days": 3}, 100, 4.0)
    assert r["needed_observations"] == 770 and r["missing"] == 670
    assert r["eligible_per_week"] == 25.0 and r["weeks_to_minimum"] == 27
    assert rg.requirements(None, 0, None)["weeks_to_minimum"] is None


def test_planning_projection_counts_recordable_posts(db):
    for n, (sw, app, dur) in enumerate([(8, 100, 24), (8, 90, 24), (24, 100, 8),
                                        (24, 100, 24)], 1):
        put_post(db, post(n, at=T0 + n * 86400, dur=dur))
        db.conn.execute("UPDATE my_posts SET sell_within = ?, app_price = ? WHERE posted_at"
                        " = ?", (sw, app, T0 + n * 86400))
    p = rg.planning_projection(db.conn, "eu")
    assert p["by_horizon_h"][8]["recordable_posts"] == 1
    assert p["by_horizon_h"][24]["recordable_posts"] == 1
    assert p["by_horizon_h"][2]["weeks_to_minimum_lower_bound"] is None


def test_run_refuses_to_write_over_or_into_the_backups(tmp_path):
    backups = tmp_path / "backups"
    backups.mkdir()
    out = tmp_path / "out"
    out.mkdir()
    (out / "x").write_text("keep")
    with pytest.raises(rg.ReadinessError):
        rg.run(backups, "s", tmp_path / "work", out)
    with pytest.raises(rg.ReadinessError):
        rg.run(backups, "s", backups / "work", tmp_path / "o2")
