"""PR 10G: the forecast validation readiness gate (readiness10g.py,
docs/audit/26): journal history and instruments, unconditional outcome
identification, per-observation Brier bounds, historical compatibility vs
strict confirmatory eligibility, the approval manifest and the fail-closed
evaluation, two-way dependence and the Track A review of the Reconfigure
rules."""

import copy
import hashlib
import json
from pathlib import Path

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


# -- the journal's history (review §2) ----------------------------------------------------------
def test_the_journal_starts_with_pr6_and_record_version_2_is_pr8():
    assert rg.JOURNAL_HISTORY[1]["addon"] == "2.8.0" and rg.JOURNAL_HISTORY[1]["pr"] == "PR 6"
    assert rg.JOURNAL_HISTORY[2]["addon"] == "2.10.0"
    assert rg.JOURNAL_MIN_ADDON == (2, 8, 0)
    for v in (1, 2):      # no record version so far can provide confirmatory evidence
        assert set(rg.instrument_gaps(v)) == {"forecast_source", "forecast_quantity_basis"}
    assert rg.instrument_gaps(9) == ["unknown_record_version"]
    assert rg.instrument_gaps(None) == ["unknown_record_version"]


# -- outcome identification (review P0-87) ------------------------------------------------------
def test_unconditional_identification():
    assert rg.identify(obs(sales=[(3.0, 5)]), 8)["state"] == "event"
    unc = rg.identify(obs(sales=[(8.5, 5)]), 8)
    assert unc["state"] == "timing_uncertain" and unc["value"] is None
    assert (unc["lo"], unc["hi"]) == (0.0, 1.0)
    # a full sale mailed after h is never a failure without an assumption
    assert rg.identify(obs(sales=[(20.0, 5)]), 8)["state"] == "timing_uncertain"
    # a sale mailed after the contracted end still happened within the listing
    late = rg.identify(obs(listing=8, sales=[(30.0, 5)]), 8)
    assert late["state"] == "event"
    assert rg.identify(obs(end_h=24.0), 8)["state"] == "non_event"
    part = rg.identify(obs(sales=[(1.0, 2)], end_h=24.0), 8)
    assert part["state"] == "non_event"
    assert rg.identify(obs(listing=2, sales=[(1.0, 5)]), 8)["state"] == \
        "listing_shorter_than_horizon"
    assert rg.identify(obs(sales=[(1.0, 5)], ambiguous=True), 8)["state"] == \
        "ambiguous_identity"
    assert rg.identify(obs(sales=[(1.0, 2)], complete=False), 8)["state"] == \
        "outcome_incomplete"
    # an incomplete post whose every unit sold is still an identified event
    assert rg.identify(obs(sales=[(1.0, 5)], complete=False), 8)["state"] == "event"


def test_cancellation_timing_and_censoring():
    assert rg.identify(obs(cancel_h=1.0, end_h=1.0), 8)["state"] == "censored_cancellation"
    # cancelled at or before a mail after h: before or after h is unknown
    assert rg.identify(obs(cancel_h=10.0, end_h=10.0), 8)["state"] == \
        "censoring_timing_uncertain"
    # under an assumed 1 h lag the cancellation is after h: a failure by h
    assert rg.identify(obs(cancel_h=10.0, end_h=10.0), 8, lag=1.0)["state"] == "non_event"


def test_lags_are_conditional_sensitivities_only():
    o = obs(sales=[(10.0, 5)])
    assert rg.identify(o, 8)["state"] == "timing_uncertain"           # primary
    rec = rg.outcome_record(o, 8)
    assert rec["by_lag"] == {"1h": "non_event", "2h": "timing_uncertain",
                             "4h": "timing_uncertain", "8h": "timing_uncertain"}
    assert rec["state"] == "timing_uncertain"
    p = rg.outcome_record(obs(sales=[(1.0, 2)], end_h=24.0), 8)
    assert p["any_unit"] == 1.0 and p["semantics_disagree"]


# -- Brier bounds (review P0-88) ----------------------------------------------------------------
def x(c, v):
    return {"forecast": c, "value": v}


def test_brier_bounds_are_per_observation():
    assert rg.brier_bounds([x(0.2, None), x(0.8, None)]) == [0.04, 0.64]
    assert rg.brier_bounds([x(0.5, None)]) == [0.25, 0.25]          # degenerate
    assert rg.brier_bounds([x(0.2, 1.0), x(0.9, 0.0)]) == [0.725, 0.725]
    lo, hi = rg.brier_bounds([x(0.3, 1.0), x(0.7, None), x(0.0, None)])
    assert lo == pytest.approx((0.49 + 0.09 + 0.0) / 3, abs=1e-6)
    assert hi == pytest.approx((0.49 + 0.49 + 1.0) / 3, abs=1e-6)
    assert rg.brier_bounds([]) is None
    assert rg.rate_bounds([x(0.2, 1.0), x(0.8, None), x(0.5, 0.0)]) == \
        [round(1 / 3, 6), round(2 / 3, 6)]


# -- the preregistration and its manifest (review P0-89) ----------------------------------------
def test_the_design_hash_is_pinned_and_the_committed_manifest_matches():
    assert rg.prereg_sha256() == rg.PREREG_DESIGN_SHA256
    path = Path(__file__).resolve().parents[2] / "docs" / "audit" / "evidence" / \
        rg.MANIFEST_FILE
    assert json.loads(path.read_text(encoding="utf-8")) == \
        json.loads(json.dumps(rg.draft_manifest()))
    assert "baseline trading policy" in rg.PREREGISTRATION["economic_champion"]
    assert "recorded production forecast" in rg.PREREGISTRATION["predictive_champion"]


def test_a_changed_design_fails_the_pin(monkeypatch):
    changed = copy.deepcopy(rg.PREREGISTRATION)
    changed["minimum_sample"]["per_stratum"] = 100
    monkeypatch.setattr(rg, "PREREGISTRATION", changed)
    assert rg.prereg_sha256() != rg.PREREG_DESIGN_SHA256
    assert any("pinned" in r for r in rg.manifest_problems(approved(), CUT * 10))


def test_every_reconfigure_rule_is_reviewed():
    r = rg.reconfigure_review()
    assert r["missing_review"] == [] and r["stale_review"] == []
    assert r["operational_proposals"] == ["intrahour"]
    assert {"backtest", "holdout", "tiers", "promised"} == \
        set(r["economic_or_calibration_proposals"])
    assert r["validated_by_recorded_evidence"] == []
    assert set(rg.TRACKS) == {"A", "B", "C", "D", "E"}


# -- the journal funnel (review P0-86) ----------------------------------------------------------
STRICT = {"data_snapshot_at": T0 - 4 * H, "data_computed_at": T0 - 3 * H,
          "data_published_at": T0 - 3 * H + 60, "data_generated_at": T0 - 2 * H,
          "data_loaded_at": T0 - H, "rec_at": T0 - 60}


def shown(db, did, chance=0.8, h=8, rec_price=100, action_price=100, rec_qty=5, dur=24,
          version="2.10.1", models="1|x|y|z", record=2, prov=None, market="pve_horde",
          character="Jhul-Realm"):
    vals = dict(STRICT, **(prov or {}))
    db.conn.execute(
        "UPDATE dj_decision SET shown_chance = ?, shown_chance_h = ?, rec_kind = 'POST',"
        " rec_price = ?, action_price = ?, rec_qty = ?, rec_duration_h = ?,"
        " action_duration_h = ?, data_snapshot_at = ?, data_computed_at = ?,"
        " data_published_at = ?, data_generated_at = ?, data_loaded_at = ?, rec_at = ?,"
        " addon_version = ?, model_versions = ?, journal_version = ?, market = ?,"
        " character = ? WHERE decision_id = ?",
        (chance, h, rec_price, action_price, rec_qty, dur, dur, vals["data_snapshot_at"],
         vals["data_computed_at"], vals["data_published_at"], vals["data_generated_at"],
         vals["data_loaded_at"], vals["rec_at"], version, models, record, market, character,
         did))


def setup_cases(db, cases):
    for n, item, at, mails, _j in cases:
        put_post(db, post(n, item=item, at=at + 30, decision=f"i:s:{n}", realm="Realm",
                          market="pve_horde"))
        for k, (dt, kind) in enumerate(mails):
            put_mail(db, mail(100 * n + k, at + dt, kind, item=item))
    journal(db, [dec(f"i:s:{n}", n, item, "POST", 5, 100, "confirmed", 5, link="explicit",
                     at=at) for n, item, at, _m, _j in cases])
    for n, _i, _a, _m, j in cases:
        if j is not None:
            shown(db, f"i:s:{n}", **j)


def test_historical_compatibility_and_confirmatory_eligibility_are_apart(db):
    cases = [
        (1, 2589, T0, [(2 * H, "sold")], {}),                         # 8 h event
        (2, 5471, T0, [(24 * H + 60, "expired")], {}),                # 8 h non-event
        (3, 1608, T0, [(2 * H, "sold")], None),                       # no chance
        (4, 7909, T0, [(2 * H, "sold")], {"models": None}),           # no model version
        (5, 8153, T0, [(2 * H, "sold")], {"action_price": 90}),       # not the rec
        (6, 2592, CUT - 20 * H, [], {}),                              # immature
        (7, 2595, T0, [(8 * H + 1800, "sold")], {}),                  # timing-uncertain
        (8, 2597, T0, [(1 * H, "cancelled")], {}),                    # censored
    ]
    setup_cases(db, cases)
    g = rg.journal_funnel(db.conn, "eu", vb.times_of(CUT), gear=set())
    f8 = g["historical_funnel"]["8h|general_full_stack"]
    assert g["post_decisions_without_forecast"] == 1
    assert f8["forecast_recorded"] == 7
    assert f8["model_version_recorded"] == 6
    assert f8["action_compatible"] == 5
    assert f8["mature"] == 4
    assert f8["outcome_identified_or_bounded"] == 3               # censored out
    assert f8["outcome_identified_unconditionally"] == 2          # uncertain out
    assert g["outcome_states"]["8h|general_full_stack"] == {
        "censored_cancellation": 1, "event": 1, "non_event": 1, "timing_uncertain": 1}
    c8 = g["confirmatory"]["8h|general_full_stack"]
    # record version 2 cannot provide the forecast source and quantity basis
    assert c8["eligible"] == 0
    assert c8["ineligible_by_reason"]["instrument:forecast_source"] == 7
    assert c8["ineligible_by_first_reason"] == {"instrument": 7}
    for h in rg.HORIZONS:
        assert g["historical_funnel"][f"{h}h|gear_variant"]["post_decisions"] == 0
    assert all(not o["confirmatory_eligible"] for o in g["_obs"])


@pytest.fixture
def full_instrument(monkeypatch):
    """A hypothetical record version providing every confirmatory field."""
    monkeypatch.setattr(rg, "INSTRUMENTS", {2: {"provides": rg.CONFIRMATORY_REQUIRES,
                                                "not_recorded": []}})
    ordinary_play(monkeypatch)


def ordinary_play(monkeypatch):
    """Every decision classified ordinary (10G.2-C contamination, tested in
    test_verdicts.py): these tests are about the other eligibility checks."""
    from auction_forever import contamination
    real = contamination.classify

    def classify(conn, region):
        out = real(conn, region)
        for v in out["by_decision"].values():
            v["class"] = "ordinary"
        return out
    monkeypatch.setattr(contamination, "classify", classify)


def reasons_of(db, did="i:s:1"):
    g = rg.journal_funnel(db.conn, "eu", vb.times_of(CUT), gear=set())
    eligible = sum(v["eligible"] for v in g["confirmatory"].values())
    rs = set()
    for v in g["confirmatory"].values():
        rs |= set(v["ineligible_by_reason"])
    return eligible, rs, g


def one(db, j=None, mails=((2 * H, "sold"),)):
    setup_cases(db, [(1, 2589, T0, list(mails), j or {})])


def test_a_clean_decision_is_eligible_with_a_full_instrument(db, full_instrument):
    one(db)
    eligible, rs, g = reasons_of(db)
    assert eligible == 1 and rs == set()
    assert g["_obs"][0]["confirmatory_eligible"]


@pytest.mark.parametrize("change, reason", [
    ({"prov": {"data_loaded_at": None}}, "provenance_missing:data_loaded_at"),
    ({"prov": {"rec_at": None, "data_snapshot_at": None}},
     "provenance_missing:data_snapshot_at,rec_at"),
    ({"prov": {"data_generated_at": T0 - 5 * H}}, "provenance_out_of_order"),
    ({"h": 12}, "horizon_supported"),
    ({"chance": 1.5}, "probability_finite"),
    ({"version": "dev"}, "model_version"),
    ({"character": "Other-Realm"}, "identity_character"),
    ({"character": "Jhul-Elsewhere"}, "identity_realm"),
    ({"character": "Jhul"}, "identity_realm_unknown"),
    ({"market": "pve_alliance"}, "identity_market"),
    ({"market": None}, "identity_market_unknown"),
    ({"record": 7}, "instrument:unknown_record_version"),
])
def test_strict_eligibility_regressions(db, full_instrument, change, reason):
    one(db, change)
    eligible, rs, _g = reasons_of(db)
    assert eligible == 0 and reason in rs


def test_unknown_availability_and_execution_ambiguity_are_not_clean(db, full_instrument,
                                                                    monkeypatch):
    one(db)
    from auction_forever import outcomes
    load = outcomes.load

    def unknown(conn, region):          # an older database: no import time on the post
        posts, mails = load(conn, region)
        for p in posts:
            p.imported_at = None
        return posts, mails
    monkeypatch.setattr(outcomes, "load", unknown)
    db.conn.executemany(
        "INSERT INTO dj_execution (region, record_id, install, session, seq, decision_id, at,"
        " result, method, imported_at, raw) VALUES ('eu',?,'i','s',?,'i:s:1',?,'confirmed',"
        "'same',?,'')", [("e1", 91, T0, T0), ("e2", 92, T0, T0)])
    _e, rs, _g = reasons_of(db)
    assert {"availability_known", "execution_unambiguous"} <= rs


def test_unconfirmed_execution_explicit_link_and_conflicts(db, full_instrument):
    one(db)
    db.conn.execute("UPDATE dj_decision SET exec_status = 'awaiting', link_method ="
                    " 'recovered'")
    db.conn.execute("INSERT INTO dj_conflict (region, record_id, payload_hash, kind, raw,"
                    " found_at) VALUES ('eu','i:s:1','x','decision','',?)", (T0,))
    _e, rs, g = reasons_of(db)
    assert {"execution_confirmed", "explicit_link", "no_journal_conflict"} <= rs
    # the lenient funnel still counts the post as not contradicted
    assert g["historical_funnel"]["8h|general_full_stack"]["execution_not_contradicted"] == 1


def test_overrides_are_their_own_forecast_kind(db, full_instrument):
    one(db)
    db.conn.execute("UPDATE dj_decision SET action = 'OVERRIDE'")
    _e, rs, g = reasons_of(db)
    assert "forecast_kind:recommendation_terms_override" in rs
    assert g["override_forecasts"] == {"8h|general_full_stack": 1}


def test_gear_items_are_their_own_stratum(db):
    one(db)
    g = rg.journal_funnel(db.conn, "eu", vb.times_of(CUT), gear={2589})
    assert "8h|general_full_stack|gear_item" in g["historical_funnel"]
    assert "8h|general_full_stack" not in g["historical_funnel"]


# -- the legacy recorded forecasts --------------------------------------------------------------
def test_the_legacy_funnel_is_exploratory_and_descriptive(db):
    put_post(db, post(1, item=2589, dur=24))
    put_mail(db, mail(1, T0 + 2 * H, "sold", item=2589))
    put_post(db, post(2, item=5471, dur=24))                   # price 10 % off: not linked
    put_post(db, post(3, item=1608, dur=2))                    # listing shorter than 8 h
    put_post(db, post(4, item=7909, dur=24))
    put_mail(db, mail(4, T0 + 12 * H, "sold", item=7909))     # mail after 8 h: uncertain
    for item, price in ((2589, 101), (5471, 110), (1608, 100), (7909, 100)):
        db.conn.execute("INSERT INTO rec_journal (region, market, at, item_id, suffix,"
                        " rec_price, rec_prob_8h) VALUES ('eu','pve_horde',?,?,'',?,0.6)",
                        (T0 - H, item, price))
    lf = rg.legacy_funnel(db.conn, "eu", vb.times_of(CUT), gear=set())
    f = lf["funnel"]
    assert (f["posts"], f["rec_journal_row_in_24h"], f["price_within_2pct"]) == (4, 4, 3)
    assert f["target_b_listing"] == 2
    assert f["outcome_identified_or_bounded"] == 2
    assert f["outcome_identified_unconditionally"] == 1
    assert lf["outcome_states_by_conditional_lag"]["1h"] == {"event": 1, "non_event": 1}
    assert "never confirmatory" in lf["status"]
    m = rg.metrics(lf["_obs"], descriptive=True)
    assert m["descriptive_only"] and "brier_ci_two_way" not in m
    assert m["timing_uncertain"] == 1
    assert m["brier_bounds_full"][0] < m["brier_bounds_full"][1]


# -- metrics, dependence and power (review P1-90) -----------------------------------------------
def test_brier_auc_and_reliability():
    assert rg.brier([(1.0, 1), (0.0, 0)]) == 0.0
    assert rg.auc([(0.9, 1), (0.1, 0)]) == 1.0
    assert rg.auc([(0.5, 1), (0.5, 0)]) == 0.5
    assert rg.auc([(0.5, 1)]) is None
    pairs = [(i / 300, int(i % 3 == 0)) for i in range(300)]
    r = rg.reliability(pairs)
    assert len(r["bins"]) == 10 and r["ece"] is not None
    few = rg.reliability(pairs[:90])
    assert len(few["bins"]) == 3 and few["ece"] is None


def synthetic(n=900, items=60, days=20, start=None, uncertain=0, key="8h|general_full_stack",
              **over):
    start = rg.PREREG_NOT_BEFORE if start is None else start
    out = []
    for i in range(n):
        c = 0.2 + 0.6 * ((i * 7) % 100) / 100
        e = float((i * 13 + i // 7) % 100 < c * 100)
        rec = {"key": key, "horizon": 8, "forecast": c, "value": None if i < uncertain else e,
               "lo": 0.0 if i < uncertain else e, "hi": 1.0 if i < uncertain else e,
               "state": "timing_uncertain" if i < uncertain else
               ("event" if e else "non_event"), "any_unit": e, "semantics_disagree": False,
               "by_lag": {f"{lag:g}h": "event" for lag in rg.LAGS_H},
               "item": i % items, "variant": f"{i % items}:", "day": i % days,
               "at": start + (i % days) * 86400 + i, "recorded": True,
               "decision": f"d{i}", "post": f"p{i}", "forecast_id": f"d{i}|8|general",
               "addon_version": "2.11.0",
               "journal_version": 3, "model_versions": "m",
               "confirmatory_eligible": True}
        rec.update(over)
        out.append(rec)
    return out


def test_two_way_bootstrap_coverage_and_limits():
    xs = synthetic()
    b = rg.bootstrap(xs, rg._wbrier)
    assert b["interval"] and b["coverage"] >= rg.MIN_COVERAGE and b["mode"] == "two_way"
    assert rg.bootstrap(synthetic(n=50, items=5), rg._wbrier)["interval"] is None
    assert rg.bootstrap(synthetic(days=1), rg._wbrier)["interval"] is None


def test_unequal_cluster_sizes_raise_the_design_effect():
    equal = rg.deff_unequal([10, 10, 10, 10], 0.1)
    unequal = rg.deff_unequal([1, 1, 1, 37], 0.1)
    assert equal == pytest.approx(1.9) and unequal > equal
    assert rg.deff_unequal([5, 5], None) is None
    d = rg.two_way_deff(synthetic())
    assert d["identified"] and d["two_way_design_effect"] >= 1 - 1e-9


def test_paired_power_is_not_the_precision_reference():
    n = rg.paired_brier_n(0.2, 0.02)
    assert n == 785 and rg.paired_brier_mde(0.2, n) <= 0.02
    assert rg.paired_brier_mde(0.2, 385) > 0.02
    r = rg.requirements(None, 0, None)
    assert r["design_effect"] is None and r["needed_observations"] is None
    assert set(r["planning_needed_if_unidentified"]) == {"rho_0.02", "rho_0.05", "rho_0.1"}
    assert "not computable" in r["comparison_power"]


# -- the fail-closed evaluation (reviews P0-89, P0-89b, P0-89c, P1-90b) ------------------------
ACCEPT_TEXT = b"operational acceptance record\n"
ACCEPT_SHA = hashlib.sha256(ACCEPT_TEXT).hexdigest()
READ = rg.PREREG_NOT_BEFORE + 40 * 86400
PREFLIGHT_OK = {"production": {"preflight": {"status": "ok"}},
                "times": {"outcome_event_cutoff": READ, "evidence_available_by": READ}}


def approved(**over):
    m = rg.draft_manifest()
    a = m["approval"]
    a.update({"status": "approved", "approved_by": "reviewer",
              "approved_at": rg.PREREG_NOT_BEFORE - 86400,
              "confirmatory_start": rg.PREREG_NOT_BEFORE,
              "reading_date": rg.PREREG_NOT_BEFORE + 30 * 86400,
              "allowed_addon_versions": ["2.11.0"], "allowed_record_versions": [3],
              "allowed_model_versions": ["m"],
              "strata": ["8h|general_full_stack"],
              "operational_acceptance": {"accepted_at": rg.PREREG_NOT_BEFORE - 3600,
                                         "evidence": {"document": "acceptance.md",
                                                      "sha256": ACCEPT_SHA}}})
    a.update(over)
    return json.loads(json.dumps(m))


def renamed(xs, prefix):
    return [dict(y, decision=prefix + y["decision"], post=prefix + y["post"],
                 forecast_id=prefix + y["forecast_id"]) for y in xs]


@pytest.fixture
def ev(tmp_path, monkeypatch):
    """evaluate() with a real acceptance document in an evidence folder, the
    manifest's identity recorded (record=False: not recorded) and a passing
    preflight, unless the test overrides them."""
    (tmp_path / "acceptance.md").write_bytes(ACCEPT_TEXT)
    registry: dict = {}
    monkeypatch.setattr(rg, "APPROVED_MANIFESTS", registry)

    def run(obs, manifest, cutoff=READ, record=True, **kw):
        if record and isinstance(manifest, dict):
            registry[rg.manifest_identity(manifest)] = {"approved_by": "test"}
        kw.setdefault("preflight", PREFLIGHT_OK)
        kw.setdefault("evidence_root", tmp_path)
        return rg.evaluate(obs, manifest, cutoff, **kw)
    run.root = tmp_path
    return run


def test_evaluation_runs_only_with_an_approved_manifest_and_a_valid_cohort(ev):
    m = approved()
    ok = ev(synthetic(), m)
    assert ok["project_status"] == "evaluated", ok["strata"]
    assert ok["manifest"]["level"] == "independently_approved"
    assert ok["manifest"]["identity"] == rg.manifest_identity(m)
    assert ok["manifest"]["acceptance_document_verified"]
    assert set(ok["protocol_outputs"]) >= {"override_population_evaluation",
                                            "paired_challenger_comparison_and_power"}
    r = ok["strata"]["8h|general_full_stack"]["metrics"]
    assert r["n"] == 900 and r["brier_ci_two_way"]["interval"]
    assert r["brier_bounds_full"][0] == r["brier_bounds_full"][1]
    assert r["brier_bounds_full"][0] == pytest.approx(r["brier_identified"], abs=1e-4)


@pytest.mark.parametrize("manifest, reason", [
    (None, "no approval manifest"),
    (rg.draft_manifest(), "not approved"),
    (approved(confirmatory_start=rg.PREREG_NOT_BEFORE - 1), "confirmatory start"),
    (approved(reading_date=rg.PREREG_NOT_BEFORE), "reading date"),
    (approved(operational_acceptance=None), "operational acceptance evidence missing"),
    (approved(operational_acceptance={"accepted_at": rg.PREREG_NOT_BEFORE + 1,
                                      "evidence": {"document": "acceptance.md",
                                                   "sha256": ACCEPT_SHA}}),
     "later than the confirmatory start"),
    (approved(allowed_addon_versions=[]), "no allowed addon versions"),
    (approved(allowed_model_versions=[]), "no allowed model versions"),
    ({**approved(), "design_sha256": "x"}, "pinned"),
])
def test_evaluation_fails_closed_on_the_manifest(ev, manifest, reason):
    r = ev(synthetic(), manifest)
    assert r["project_status"] == "not_evaluable"
    assert any(reason in w for w in r["global_reasons"]), r["global_reasons"]


def test_an_empty_model_version_list_authorises_no_version(ev):
    r = ev(synthetic(), approved(allowed_model_versions=[]))
    assert r["manifest"]["level"] == "structurally_invalid"
    assert r["project_status"] == "not_evaluable"
    bad = approved(allowed_model_versions=["other"])
    s = ev(synthetic(), bad)["strata"]["8h|general_full_stack"]
    assert "observation: model version not allowed" in s["reasons"]


@pytest.mark.parametrize("change, reason", [
    (lambda root: (root / "acceptance.md").write_bytes(b"edited"),
     "does not match its recorded sha256"),
    (lambda root: (root / "acceptance.md").unlink(), "not found"),
])
def test_the_acceptance_document_is_verified_against_its_hash(ev, change, reason):
    change(ev.root)
    r = ev(synthetic(), approved())
    assert r["manifest"]["level"] == "structurally_valid"
    assert not r["manifest"]["acceptance_document_verified"]
    assert any(reason in w for w in r["global_reasons"]), r["global_reasons"]
    assert r["project_status"] == "not_evaluable"


def test_a_caller_supplied_name_and_hash_are_not_evidence(ev):
    r = ev(synthetic(), approved(), evidence_root=None)
    assert any("no evidence folder" in w for w in r["global_reasons"])
    out = approved(operational_acceptance={
        "accepted_at": rg.PREREG_NOT_BEFORE - 3600,
        "evidence": {"document": "../outside.md", "sha256": ACCEPT_SHA}})
    (ev.root.parent / "outside.md").write_bytes(ACCEPT_TEXT)
    r2 = ev(synthetic(), out)
    assert any("outside the evidence folder" in w for w in r2["global_reasons"])
    with pytest.raises(TypeError):
        rg.evaluate(synthetic(), approved(), READ, operationally_accepted=True)


def test_a_valid_manifest_must_be_recorded_as_approved(ev):
    r = ev(synthetic(), approved(), record=False)
    assert r["manifest"]["level"] == "structurally_valid"
    assert r["manifest"]["acceptance_document_verified"]
    assert "manifest identity not recorded in APPROVED_MANIFESTS" in r["global_reasons"]
    assert r["project_status"] == "not_evaluable"
    # the identity binds the whole manifest: a changed date is a different manifest
    m = approved()
    ev(synthetic(), m)
    later = approved(reading_date=m["approval"]["reading_date"] + 86400)
    assert rg.manifest_identity(later) != rg.manifest_identity(m)
    assert rg.manifest_status(later, READ, ev.root)["level"] == "structurally_valid"
    assert rg.manifest_status(rg.draft_manifest(), READ, ev.root)["level"] == "draft"
    assert rg.manifest_status(None, READ)["level"] == "invalid"


@pytest.mark.parametrize("preflight, reason", [
    (None, "no preflight"),
    ({**PREFLIGHT_OK, "production": {"preflight": {"status": "refused"}}},
     "temporal preflight refused"),
    ({**PREFLIGHT_OK, "times": {"outcome_event_cutoff": READ,
                                "evidence_available_by": READ - 1}},
     "evidence availability before the event cutoff"),
])
def test_a_refused_preflight_blocks_the_evaluation(ev, preflight, reason):
    r = ev(synthetic(), approved(), preflight=preflight)
    assert r["project_status"] == "not_evaluable"
    assert any(reason in w for w in r["global_reasons"]), r["global_reasons"]


def test_the_cutoff_must_cover_the_reading_date(ev):
    r = ev(synthetic(), approved(), rg.PREREG_NOT_BEFORE + 31 * 86400)
    assert any("reading date plus maturity" in w for w in r["global_reasons"])


@pytest.mark.parametrize("data, reason", [
    (synthetic(n=200), "observations <"),
    (synthetic(items=10), "items <"),
    (synthetic(days=5), "days <"),
    (synthetic(uncertain=200), "timing-uncertain"),
    (synthetic(recorded=False), "reconstructed"),
    (synthetic(confirmatory_eligible=False), "not confirmatory-eligible"),
    (synthetic(start=rg.PREREG_NOT_BEFORE - 86400 * 3), "outside the confirmatory window"),
    (synthetic(addon_version="2.10.1"), "addon version not allowed"),
    (synthetic(journal_version=2), "record version not allowed"),
    (synthetic(state="ambiguous_identity"), "outcome not scorable"),
])
def test_an_invalid_observation_included_explicitly_fails_its_stratum(ev, data, reason):
    r = ev(data, approved())
    s = r["strata"]["8h|general_full_stack"]
    assert s["status"] == "not_evaluable"
    assert any(reason in w for w in s["reasons"]), s["reasons"]


def test_cohorts_keep_history_out_of_a_valid_prospective_cohort(ev):
    m = approved()
    old = renamed(synthetic(start=rg.PREREG_NOT_BEFORE - 60 * 86400, journal_version=1,
                            confirmatory_eligible=False), "old")
    bad = renamed(synthetic(n=40, confirmatory_eligible=False), "bad")
    late = renamed(synthetic(n=10, start=m["approval"]["reading_date"]), "late")
    good = synthetic()
    c = rg.cohorts(old + bad + late + good, m, READ)
    k = c["counts"]["8h|general_full_stack"]
    assert (k["all"], k["exploratory"], k["incompatible"], k["out_of_window"],
            k["confirmatory"]) == (900 + 40 + 10 + 900, 900, 40, 10, 900)
    assert c["total"] == sum(k[x] for x in rg.COHORTS)
    r = ev(c["confirmatory"], m, reference=c["exploratory"])
    assert r["project_status"] == "evaluated", r["strata"]
    # without an approved window everything is exploratory: nothing is scored
    d = rg.cohorts(good, rg.draft_manifest(), READ)
    assert len(d["exploratory"]) == 900 and d["confirmatory"] == [] and d["window"] is None


def test_one_decision_may_carry_several_horizons_but_no_duplicate(ev):
    m = approved(strata=["8h|general_full_stack", "24h|general_full_stack"])
    eight = synthetic()
    day = [dict(o, key="24h|general_full_stack", horizon=24,
                forecast_id=o["decision"] + "|24|general") for o in synthetic(key="x")]
    r = ev(eight + day, m, READ + 86400)
    assert "forecast identity" not in " ".join(r["global_reasons"])
    assert r["project_status"] == "evaluated", r["strata"]
    dup = synthetic()
    dup[1]["forecast_id"] = dup[0]["forecast_id"]
    assert any("not unique" in w for w in ev(dup, approved())["global_reasons"])
    same_post = synthetic()
    same_post[1]["post"] = same_post[0]["post"]
    assert any("not unique" in w for w in ev(same_post, approved())["global_reasons"])
    missing = synthetic()
    missing[0]["forecast_id"] = None
    assert any("missing" in w for w in ev(missing, approved())["global_reasons"])


def test_undeclared_strata_are_refused(ev):
    other = renamed(synthetic(key="24h|general_full_stack"), "z")
    r2 = ev(synthetic() + other, approved())
    assert r2["strata"]["8h|general_full_stack"]["status"] == "evaluated"
    assert "undeclared" in " ".join(r2["strata"]["24h|general_full_stack"]["reasons"])
    assert r2["project_status"] == "not_evaluable"


def test_declared_strata_without_observations_are_reported(ev):
    m = approved(strata=["8h|general_full_stack", "2h|general_full_stack", "8h|gear_variant"])
    r = ev(synthetic(), m)
    assert r["strata"]["2h|general_full_stack"]["reasons"] == ["no observations"]
    assert "never recorded" in " ".join(r["strata"]["8h|gear_variant"]["reasons"])
    assert r["strata_evaluated"] == ["8h|general_full_stack"]
    assert r["project_status"] == "not_evaluable"


def test_the_base_rate_reference_is_embargoed(ev):
    ref = renamed(synthetic(start=rg.PREREG_NOT_BEFORE - 60 * 86400,
                            confirmatory_eligible=False), "r")
    late = [dict(y, value=1.0) for y in
            renamed(synthetic(n=30, start=rg.PREREG_NOT_BEFORE - 86400), "l")]
    a = ev(synthetic(), approved(), reference=ref)
    b = ev(synthetic(), approved(), reference=ref + late)
    ma = a["strata"]["8h|general_full_stack"]["metrics"]
    mb = b["strata"]["8h|general_full_stack"]["metrics"]
    assert ma["brier_skill_vs_exploratory_base_rate"] is not None
    assert ma["brier_skill_vs_exploratory_base_rate"] == \
        mb["brier_skill_vs_exploratory_base_rate"] and ma["reference_n"] == mb["reference_n"]


# -- metric definitions (review P1-90b) ---------------------------------------------------------
def test_citl_bounds_follow_the_event_rate_bounds():
    xs = synthetic(n=100, uncertain=20)
    lo, hi = rg.rate_bounds(xs)
    mean_f = sum(x["forecast"] for x in xs) / len(xs)
    c = rg.citl_bounds(xs)
    assert c[0] == pytest.approx(mean_f - hi, abs=1e-6)
    assert c[1] == pytest.approx(mean_f - lo, abs=1e-6)
    m = rg.metrics(xs, descriptive=True)
    assert m["event_rate_bounds_full"] == [lo, hi] and m["citl_bounds_full"] == c
    ident = [x for x in xs if x["value"] is not None]
    assert m["identified"] == 80 and m["citl_identified"] == pytest.approx(
        sum(x["forecast"] for x in ident) / 80 - sum(x["value"] for x in ident) / 80,
        abs=1e-4)


def test_cancellation_as_failure_scores_the_censored_population():
    prim = synthetic(n=60)
    cens = [dict(o, state="censored_cancellation", value=None, lo=None, hi=None)
            for o in renamed(synthetic(n=20), "c")]
    m = rg.metrics(prim + cens, descriptive=True)
    assert m["n"] == 60 and m["censored"] == 20
    caf = m["cancellation_as_failure"]
    assert caf["n"] == 80
    e = sum(x["value"] for x in prim)
    assert caf["event_rate_bounds_full"] == [round(e / 80, 6)] * 2
    assert m["event_rate_bounds_full"] == [round(e / 60, 6)] * 2
    expect = (sum((x["forecast"] - x["value"]) ** 2 for x in prim)
              + sum(x["forecast"] ** 2 for x in cens)) / 80
    assert caf["brier_bounds_full"][0] == pytest.approx(expect, abs=1e-5)


# -- readiness on a database --------------------------------------------------------------------
def test_compute_is_deterministic_and_not_ready_without_journal(db):
    put_post(db, post(1))
    put_mail(db, mail(1, T0 + 2 * H, "sold"))
    a = rg.compute(db.conn, "eu", vb.times_of(CUT))
    b = rg.compute(db.conn, "eu", vb.times_of(CUT))
    assert a["header"]["report_sha256"] == b["header"]["report_sha256"]
    assert not a["gate"]["project_ready"] and a["gate"]["strata_ready"] == []
    assert a["track_status"]["D"]["status"] == "not_evaluable"
    assert "never recorded" in a["requirements"]["8h|gear_variant"]["blocked"]
    assert a["prospective"]["decisions"] == 0
    assert "no approval manifest" not in a["evaluation"]["global_reasons"]
    assert any("not approved" in w for w in a["evaluation"]["global_reasons"])
    for s in ("2h|general_full_stack", "8h|gear_variant"):
        assert a["evaluation"]["strata"][s]["n"] == 0


def test_planning_projection_counts_recordable_posts(db):
    for n, (sw, app, dur) in enumerate([(8, 100, 24), (8, 90, 24), (24, 100, 8),
                                        (24, 100, 24)], 1):
        put_post(db, post(n, at=T0 + n * 86400, dur=dur))
        db.conn.execute("UPDATE my_posts SET sell_within = ?, app_price = ? WHERE posted_at"
                        " = ?", (sw, app, T0 + n * 86400))
    p = rg.planning_projection(db.conn, "eu")["by_horizon_h"]
    assert p[8]["app_price_proxy"]["current"]["posts"] == 1
    assert p[8]["app_price_proxy"]["all_horizons"]["posts"] == 3
    assert p[24]["app_price_proxy"]["current"]["posts"] == 1
    assert p[2]["app_price_proxy"]["current"]["weeks_to_385_lower_bound"] is None
    assert p[2]["app_price_proxy"]["all_horizons"]["posts"] == 3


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
