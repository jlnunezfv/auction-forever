"""PR 10A: the validation dataset, its separate evidence axes, the temporal
and provenance checks, experiment eligibility and the planning helpers
(validationbaseline.py, docs/audit/20)."""

import hashlib
import json
import random

import pytest

from auction_forever import pitbacktest
from auction_forever import validationbaseline as vb
from auction_forever.history import HistoryDB

from test_outcomes import H, T0, auction, dec, house_mail, journal, mail, post, put_mail, put_post

CUT = T0 + 200 * H


@pytest.fixture
def db(tmp_path):
    d = HistoryDB(tmp_path / "history.db")
    yield d
    d.close()


def by_key(rows):
    return {r["post_key"]: r for r in rows}


def ended(db, aid, at, house=7, signal=None):
    db.conn.execute("UPDATE auctions SET ended_at = ?, cancel_signal = ? WHERE house_id = ?"
                    " AND auction_id = ?", (at, signal, house, aid))


def kpi(db, at=CUT, scope="pve_horde", item=2589):
    db.conn.execute("INSERT INTO item_kpis (region, scope, item_id, suffix, computed_at,"
                    " window_hours, grade, auctions_with_sale, sold_units, sell_prob_8h, p50)"
                    " VALUES ('eu',?,?,'',?,336,'B',9,120,0.4,100)", (scope, item, at))


def scenario(db):
    """Five posts: full sale, full expiry, residual expiry, unresolved, censored."""
    ps = [post(1), post(2, item=5471), post(3, item=8153, qty=10, dur=48),
          post(4, item=1608), post(5, at=CUT - H, item=7909)]
    for p in ps:
        put_post(db, p)
    put_mail(db, mail(1, T0 + 2 * H, "sold"))
    put_mail(db, mail(2, T0 + 24 * H + 60, "expired", item=5471))
    put_mail(db, mail(3, T0 + 3 * H, "sold", item=8153, qty=4))
    put_mail(db, mail(4, T0 + 48 * H + 60, "expired", item=8153, qty=6))
    return ps


def linked(db, n=1, item=2589, own="sold", api="sold", house=7, aid=100, signal=None,
           api_end=T0 + 2 * H, at=T0):
    """One post in house 7 with its own mail outcome and one API auction."""
    p = post(n, at=at, item=item, market="pve_horde", realm="Firemaw")
    put_post(db, p)
    put_mail(db, mail(n, at + (2 * H if own == "sold" else 24 * H + 60), own, item=item))
    auction(db, aid, house=house, at=at + 300, item=item, outcome=api)
    if api_end is not None:
        ended(db, aid, api_end, house, signal)
    return p


# -- separate axes (review P0-50) ----------------------------------------------------------------
def test_kinds_and_axes_are_kept_apart(db):
    ps = scenario(db)
    rows = by_key(vb.build_dataset(db.conn, "eu", CUT, api=False))
    got = {k: (r["kind"], r["mail_identity"], r["completeness"], r["outcome_class"],
               r["sold_all"]) for k, r in rows.items()}
    assert got[ps[0].key] == ("full_sale", "unique", "complete", "sold_all", 1)
    assert got[ps[1].key] == ("full_expiry", "unique", "complete", "none_sold", 0)
    assert got[ps[2].key] == ("residual_expiry", "unique", "complete", "partial", None)
    assert got[ps[3].key][2:] == ("unresolved", None, None)
    assert got[ps[4].key][2:] == ("censored", None, None)                 # still listed
    assert sum(r["full_observation"] for r in rows.values()) == 3      # partial included
    assert sum(r["sold_all"] is not None for r in rows.values()) == 2  # binary: not partial
    assert {r["api_identity"] for r in rows.values()} == {"not_run"}
    assert "grade" not in vb.COLUMNS


def test_an_ambiguous_post_is_ambiguous_on_the_mail_axis(db):
    put_post(db, post(1))
    put_post(db, post(2, at=T0 + 60))
    put_mail(db, mail(1, T0 + 2 * H, "sold"))                     # fits both posts
    rows = vb.build_dataset(db.conn, "eu", CUT, api=False)
    assert {r["mail_identity"] for r in rows} == {"ambiguous"}
    assert all(r["full_observation"] == 0 for r in rows)


def test_conflicted_journal_evidence_is_its_own_status(db):
    put_post(db, post(1, decision="i:s:1"))
    put_post(db, post(2, item=5471, decision="i:s:2"))
    put_mail(db, mail(1, T0 + 2 * H, "sold"))
    put_mail(db, mail(2, T0 + 2 * H, "sold", item=5471))
    journal(db, [dec("i:s:1", 1, 2589, "POST", 5, 100, "confirmed", 5, link="explicit"),
                 dec("i:s:2", 2, 5471, "POST", 5, 100, "confirmed", 5, link="explicit")])
    db.conn.execute("INSERT INTO dj_conflict (region, record_id, payload_hash, kind, raw,"
                    " found_at) VALUES ('eu','i:s:2','x','decision','',?)", (T0,))
    rows = {r["decision_id"]: r for r in vb.build_dataset(db.conn, "eu", CUT, api=False)}
    assert (rows["i:s:1"]["status"], rows["i:s:1"]["validation"]) == ("clean", "journal")
    assert rows["i:s:2"]["status"] == "conflict" and rows["i:s:2"]["clean"] == 0
    assert rows["i:s:2"]["mail_identity"] == "unique"            # the axes stay independent
    q = vb.evidence_quality(list(rows.values()))
    assert q["conflicted_posts"] == 1 and q["axes"]["status"] == {"clean": 1, "conflict": 1}
    assert q["selection"]["full_observation_clean"]["posts"] == 1


def test_unvalidated_journal_actions_are_reported(db):
    journal(db, [dec("i:s:1", 1, 5471, "VENDOR", 7, 30, "confirmed", 7),
                 dec("i:s:2", 2, 1608, "DISENCHANT", 1, None, "confirmed", 1),
                 dec("i:s:3", 3, 7909, "WAIT", 2, None, "not_sent", 2, dispatch=None)])
    d = vb.decisions_without_posts(db.conn, "eu", vb.times_of(CUT))
    assert d["VENDOR"]["operationally_unvalidated"] == 1
    assert d["DISENCHANT"]["operationally_unvalidated"] == 1
    assert "operationally_unvalidated" not in d["WAIT"]


def test_confirmed_mail_identity_with_a_heuristic_api_link_never_reaches_L3(db):
    house_mail(db, 1)
    p = linked(db, own="expired", api="sold")
    r = by_key(vb.build_dataset(db.conn, "eu", CUT))[p.key]
    assert (r["mail_identity"], r["api_identity"]) == ("unique", "heuristic_unique")
    assert (r["api_region"], r["api_house_id"], r["api_auction_id"]) == ("eu", 7, 100)
    assert r["api_state_at_cutoff"] == "ended_retrospective_label"
    dep = vb.api_label_dependence([r])
    assert dep["L2_complete_binary_clean"]["api_false_sales"] == 1
    assert dep["L3_confirmed_api_identity"]["posts"] == 0        # heuristic never confirmed
    assert dep["nested"] is True


def test_duplicate_auction_ids_in_other_houses_are_never_read(db):
    house_mail(db, 1)
    p = linked(db, own="expired", api="expired", aid=100)
    auction(db, 100, house=8, at=T0 + 300, outcome="sold")       # same id, another house
    ended(db, 100, T0 + 2 * H, house=8)
    r = by_key(vb.build_dataset(db.conn, "eu", CUT))[p.key]
    assert (r["api_house_id"], r["api_outcome"], r["api_label"]) == (7, "expired", "expired")
    assert vb.api_state(db.conn, "eu", (8, 100), CUT)["api_outcome"] == "sold"
    assert vb.api_state(db.conn, "eu", (9, 100), CUT)["api_state_at_cutoff"] == "missing"


def test_partial_outcomes_stay_out_of_the_binary_levels(db):
    house_mail(db, 1)
    p = post(1, qty=10, market="pve_horde", realm="Firemaw")
    put_post(db, p)
    put_mail(db, mail(1, T0 + 3 * H, "sold", qty=4))
    put_mail(db, mail(2, T0 + 24 * H + 60, "expired", qty=6))
    auction(db, 100, qty=10, outcome="sold")
    ended(db, 100, T0 + 24 * H)
    rows = vb.build_dataset(db.conn, "eu", CUT)
    dep = vb.api_label_dependence(rows)
    assert dep["L0_mail_and_api_link"]["posts"] == 1
    assert dep["L0_mail_and_api_link"]["partial_outcomes"] == 1
    assert dep["L1_complete_binary"]["posts"] == 0


def test_the_levels_are_nested_and_conflicts_leave_L2(db):
    house_mail(db, 1)
    a = linked(db, 1, own="sold", api="sold", aid=100)
    b = linked(db, 2, item=5471, own="expired", api="sold", aid=101)
    db.conn.execute("UPDATE my_posts SET decision_id = 'i:s:2' WHERE item_id = 5471")
    journal(db, [dec("i:s:2", 2, 5471, "POST", 5, 100, "confirmed", 5, link="explicit")])
    db.conn.execute("INSERT INTO dj_conflict (region, record_id, payload_hash, kind, raw,"
                    " found_at) VALUES ('eu','i:s:2','x','decision','',?)", (T0,))
    rows = vb.build_dataset(db.conn, "eu", CUT)
    dep = vb.api_label_dependence(rows)
    assert dep["nested"] is True
    assert dep["L1_complete_binary"]["posts"] == 2
    assert dep["L2_complete_binary_clean"]["posts"] == 1          # the conflicted one leaves
    assert dep["L2_complete_binary_clean"]["api_false_sales"] == 0
    assert {a.key, b.key} == {r["post_key"] for r in rows}


# -- temporal integrity (review P0-49) ----------------------------------------------------------
def test_an_api_ending_after_the_cutoff_is_open_at_the_cutoff(db):
    house_mail(db, 1)
    p = linked(db, own="expired", api="sold", api_end=CUT + H)
    r = by_key(vb.build_dataset(db.conn, "eu", CUT))[p.key]
    assert r["api_state_at_cutoff"] == "open_at_cutoff"
    assert r["api_label"] is None and r["api_outcome"] is None
    dep = vb.api_label_dependence([r])["L2_complete_binary_clean"]
    assert dep["negatives_api_open_at_cutoff"] == 1 and dep["api_false_sales"] == 0


def test_evidence_imported_after_the_availability_time_is_not_used(db):
    p = post(1, decision="i:s:1")
    put_post(db, p)
    put_mail(db, mail(1, T0 + 2 * H, "sold", imported=T0 + 100 * H))
    journal(db, [dec("i:s:1", 1, 2589, "POST", 5, 100, "confirmed", 5, link="explicit")])
    db.conn.execute("UPDATE dj_decision SET imported_at = ?", (T0 + 100 * H,))
    early = by_key(vb.build_dataset(db.conn, "eu", vb.times_of(CUT, CUT, T0 + 50 * H),
                                    api=False))[p.key]
    late = by_key(vb.build_dataset(db.conn, "eu", vb.times_of(CUT), api=False))[p.key]
    assert early["journal_action"] is None and early["sold_all"] is None
    assert late["journal_action"] == "POST" and late["sold_all"] == 1


def test_later_data_or_mixed_vintages_refuse_the_production_baseline(db):
    scenario(db)
    kpi(db, at=CUT)
    t = vb.temporal_checks(db.conn, "eu", vb.times_of(CUT))
    assert t["production_baseline"] == "usable"
    db.conn.execute("INSERT INTO snapshots (region, house_id, taken_at, auctions) VALUES"
                    " ('eu', 7, ?, 1)", (CUT + H,))                     # a future snapshot
    t = vb.temporal_checks(db.conn, "eu", vb.times_of(CUT))
    assert t["production_baseline"] == "refused" and t["snapshots_after_event_cutoff"] == 1
    assert vb.production_baseline(db.conn, "eu", [], 14, CUT, t)["status"] == "refused"
    db.conn.execute("DELETE FROM snapshots")
    kpi(db, at=CUT - H, scope="pve_alliance")                           # a second vintage
    t = vb.temporal_checks(db.conn, "eu", vb.times_of(CUT))
    assert t["production_baseline"] == "refused" and "vintages" in t["preflight"]["reason"]


def test_the_dataset_does_not_depend_on_input_order(tmp_path):
    texts = set()
    for seed in (1, 2, 3):
        d = HistoryDB(tmp_path / f"h{seed}.db")
        ps = [post(i, at=T0 + i * 7 * H, item=2589 + i) for i in range(6)]
        ms = [mail(i, T0 + i * 7 * H + 2 * H, "sold", item=2589 + i) for i in range(6)]
        random.Random(seed).shuffle(ps)
        random.Random(seed).shuffle(ms)
        for p in ps:
            put_post(d, p)
        for m in ms:
            put_mail(d, m)
        texts.add(vb.dataset_csv(vb.build_dataset(d.conn, "eu", CUT, api=False)))
        d.close()
    assert len(texts) == 1


def test_selection_report_measures_imbalance_with_separate_denominators(db):
    scenario(db)
    q = vb.evidence_quality(vb.build_dataset(db.conn, "eu", CUT, api=False))
    assert q["universe"]["posts"] == 5
    assert q["axes"]["mail_identity"]["unique"] == 3
    full = q["selection"]["full_observation"]
    assert full["posts"] == 3 and full["share_of_universe"] == 0.6
    assert full["sell_through_full_observations"] == 0.5         # 1 sold of 2 binary
    assert full["sell_through_interval_item_clusters"]["interval"] is None   # too few items
    d = q["denominators"]
    assert (d["full_sales"], d["full_negatives"], d["partial_sales"]) == (1, 1, 1)
    assert (d["censored"], d["unresolved"]) == (1, 1)
    b = q["unit_sell_through_bounds"]
    assert b["if_unresolved_unsold"] <= b["resolved_units"] <= b["if_unresolved_sold"]


# -- provenance of earlier reports (review P0-51) -----------------------------------------------
def report(results, **header):
    return {"header": header, "results": results,
            "results_sha256": hashlib.sha256(pitbacktest.canonical(results).encode())
            .hexdigest()}


FILES = {"history": {"sha256": "aa"}, "addon": {"sha256": "bb"}}


def inputs7b(**over):
    base = {"region": "eu", "now": CUT, "settings_hash": "s", "source_files": FILES,
            "settings_effective_sha256": "eff", "engine_window_days": 14,
            "label_window_days": 14}
    return {**base, **over}


def c7b(rep, source="kpi_snapshot_runs", preflight=True, eff="eff", window=14, now=CUT,
        settings="s"):
    return vb.compat_7b(rep, FILES, "eu", now, settings, eff, window, preflight, source)


def test_a_7b_report_is_the_same_baseline_only_when_everything_matches():
    same = report({"x": 1}, inputs=inputs7b())
    assert c7b(same)["status"] == "compatible"
    other = report({"x": 1}, inputs=inputs7b(source_files={**FILES,
                                                           "history": {"sha256": "zz"}}))
    v = c7b(other)
    assert v["status"] == "historical_reference" and v["checks"]["backup_bytes"] is False
    assert c7b(same, now=CUT - H)["status"] == "historical_reference"
    assert c7b(same, settings="t")["checks"]["settings"] is False
    # review P0-51b: effective settings, windows, preflight, circular provenance
    assert c7b(same, eff="other")["checks"]["effective_settings"] is False
    assert c7b(report({"x": 1}, inputs=inputs7b(label_window_days=7)))["checks"][
        "label_window"] is False
    assert c7b(same, window=28)["status"] == "historical_reference"
    assert c7b(same, preflight=False)["checks"]["temporal_preflight"] is False
    circular = c7b(same, source="pr7b_report_header")
    assert circular["status"] == "historical_reference"
    assert circular["checks"]["settings_independently_verified"] is False
    assert "circular" in circular["settings_note"]
    tampered = {**same, "results": {"x": 2}}
    assert c7b(tampered)["status"] == "invalid"


def test_a_7a_report_never_binds_and_an_incompatible_window_is_shown(db):
    scenario(db)
    rep = report({"opportunities": {"posts": 5}}, region="eu", now=CUT, days=14,
                 source_kind={"source": "backup 20261213-130333"})
    v = vb.compat_7a(rep, "eu", "20261213-130333", CUT, 0, 5)
    assert v["status"] == "historical_reference"          # no byte hashes in a 7A report
    assert v["checks"]["evaluation_window"] and v["checks"]["backup_named"]
    early = report({"opportunities": {"posts": 5}}, region="eu", now=T0 + H, days=14,
                   source_kind={"source": "backup 20261213-130333"})
    n = vb._events_between(db.conn, "eu", T0 + H, CUT)
    assert n > 0
    v = vb.compat_7a(early, "eu", "20261213-130333", CUT, n, 5)
    assert v["checks"]["evaluation_window"] is False and v["window"]["events_between"] == n
    c = vb.champion_baseline(rep, "h", vb.compat_7a(rep, "eu", "x", CUT, 0, 5))
    assert c["pr7a_price_replay"]["report"]["role"].startswith("separate historical")
    assert c["full_economic_champion"].startswith("not implemented")


def test_compute_records_effective_settings_times_and_keeps_projection_apart(db, tmp_path):
    scenario(db)
    kpi(db)
    files = {"history": {"sha256": "x"}}
    a = vb.compute(db.conn, "eu", 168, files, "s", settings={})
    b = vb.compute(db.conn, "eu", 168, files, "s", settings={})
    m = a["manifest"]
    assert m["dataset_sha256"] == b["manifest"]["dataset_sha256"]
    assert m["times"]["outcome_event_cutoff"] == CUT
    assert m["times"]["statistics_computed_at"] == CUT
    assert m["statistics_settings_effective"]                   # defaults filled in
    assert m["identity"]["api_identity_confirmed_available"] is False
    prod = a["baseline"]["production"]
    assert prod["status"] == "usable" and prod["statistics_rows"] == 1
    assert prod["exported_basis"].startswith("reconstructed projection")
    assert a["baseline"]["champion"]["pr7a_price_replay"]["report"].startswith("not given")
    assert a["baseline"]["denominators"]["censored"] == 1
    imp = tmp_path / "7b.json"
    imp.write_text(json.dumps(report({"y": 1}, inputs={"region": "eu", "now": CUT,
                                                       "settings_hash": "other",
                                                       "source_files": files})))
    assert m["statistics_run"]["settings_source"] == "given"
    c = vb.compute(db.conn, "eu", 168, files, "s", impact_report=str(imp), settings={})
    assert c["baseline"]["correction_impact_7b"]["role"] == "separate historical reference"
    put_mail(db, mail(9, T0 + 24 * H + 60, "expired", item=1608))  # new evidence: new hash
    d = vb.compute(db.conn, "eu", 168, files, "s", settings={})
    assert d["manifest"]["dataset_sha256"] != m["dataset_sha256"]


# -- eligibility and readiness (review P0-52) ---------------------------------------------------
def shown(db, did, chance=0.8, h=8, rec_price=100, action_price=100, prov=True, rec_qty=5,
          dur=24, published=T0 - H):
    db.conn.execute("UPDATE dj_decision SET shown_chance = ?, shown_chance_h = ?, rec_kind ="
                    " 'POST', rec_price = ?, action_price = ?, rec_qty = ?, rec_duration_h = ?,"
                    " action_duration_h = ?, data_computed_at = ?, data_published_at = ?"
                    " WHERE decision_id = ?",
                    (chance, h, rec_price, action_price, rec_qty, dur, dur,
                     T0 - 2 * H if prov else None, published if prov else None, did))


def test_the_10g_funnel_is_per_horizon_and_keeps_uncertain_forecasts_out(db):
    # (n, item, posted at, own mails, journal changes, eligible?)
    cases = [
        (1, 2589, T0, [(2 * H, "sold")], {}),                              # eligible, 8 h: 1
        (2, 5471, T0, [(2 * H, "sold")], None),                            # no chance shown
        (3, 1608, T0, [(2 * H, "sold")], {"action_price": 90}),            # not the rec
        (4, 7909, T0, [(2 * H, "sold")], {"rec_qty": 10}),                 # other quantity
        (5, 8153, T0, [(2 * H, "sold")], {"published": T0 + H}),           # published later
        (6, 2592, CUT - 20 * H, [], {}),                                   # not mature
        (7, 2593, T0, [(2 * H, "sold")], {}),                              # conflicted
        (8, 2594, T0, [(24 * H + 60, "expired")], {}),                     # open at 8 h -> 0
        (9, 2595, T0, [(10 * H, "sold")], {}),                             # sale time unknown
        (10, 2596, T0, [(30 * H, "sold")], {"h": 24}),                     # 24 h: mail late
        (11, 2597, T0, [(3 * H, "sold")], {"h": 24}),                      # eligible, 24 h: 1
        (12, 2598, T0, [(2 * H, "sold")], {"dur": 2}),                     # listing < horizon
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
    db.conn.execute("UPDATE dj_decision SET action_duration_h = 24 WHERE decision_id ="
                    " 'i:s:12'")                                           # posted for 24 h
    db.conn.execute("UPDATE my_posts SET duration_h = 2 WHERE decision_id = 'i:s:12'")
    db.conn.execute("INSERT INTO dj_conflict (region, record_id, payload_hash, kind, raw,"
                    " found_at) VALUES ('eu','i:s:7','x','decision','',?)", (T0,))
    g = vb.eligibility_10g(db.conn, "eu", vb.times_of(CUT))
    assert g["eligible_by_horizon_h"] == {8: 2, 24: 1}
    f8, f24 = g["funnel_by_horizon_h"][8], g["funnel_by_horizon_h"][24]
    assert f8["with_shown_chance"] == 9 and f8["action_is_recommendation"] == 8
    assert f8["quantity_and_duration_consistent"] == 6     # rec_qty 10, 2 h listing out
    assert f8["with_temporal_provenance"] == 5
    assert f8["mature_at_chance_horizon"] == 4             # the recent post out
    assert f8["final_outcome_complete_and_clean"] == 3     # the conflict out
    assert f8["event_decided"] == 2                        # the late sale mail out
    assert g["decision_by_horizon_h"][8] == {"decided_after_horizon": 1,
                                             "decided_at_horizon": 2,
                                             "uncertain_sale_time": 1}
    assert f24["event_decided"] == 1
    r8 = g["readiness_by_horizon_h"][8]
    assert r8["eligible"] == 2 and r8["event_rate"] == 0.5 and not r8["precision_ready"]
    assert r8["precision_target_n"] < r8["improvement_detection_n"]
    assert "never" in g["targets"]["pooling"] and "not established" in g["event_semantics"]


def opp_journal(db, n=3, conflict_on=None):
    for i in range(1, n + 1):
        put_post(db, post(i, item=2589 + i, decision=f"i:s:{i}"))
        put_mail(db, mail(i, T0 + 2 * H, "sold", item=2589 + i))
    journal(db, [dec(f"i:s:{i}", i, 2589 + i, "POST", 5, 100, "confirmed", 5,
                     link="explicit") for i in range(1, n + 1)])
    db.conn.execute("UPDATE dj_decision SET baseline_price = 99, arms = 'A:100,B:95'")
    if conflict_on:
        db.conn.execute("INSERT INTO dj_conflict (region, record_id, payload_hash, kind, raw,"
                        " found_at) VALUES ('eu',?,'x','decision','',?)", (conflict_on, T0))


def test_10h_stays_not_ready_with_superficially_complete_proxies(db):
    opp_journal(db, conflict_on="i:s:3")
    rows = vb.build_dataset(db.conn, "eu", CUT, api=False)
    r = vb.readiness_10h(db.conn, "eu", vb.times_of(CUT), rows)
    assert r["eligible_opportunities"] == 2 and r["conflicted_opportunities"] == 1
    p = r["proxies_not_validated"]
    assert p["opportunities_with_baseline_price"] == 1.0
    assert p["opportunities_with_arms_field"] == 1.0
    assert p["opportunities_with_complete_linked_outcome"] == 1.0
    assert r["ready"] is False
    assert set(r["blocking"]) == {"champion_candidate", "challenger_candidate",
                                  "economic_outcome", "acquisition_cost", "activity_time",
                                  "operationally_validated"}
    assert r["coverage_validated"]["challenger_candidate"] is None
    assert "arms field is not" in r["blocking_reasons"]["challenger_candidate"]
    assert "FIFO" in r["blocking_reasons"]["acquisition_cost"]


def test_10h_fails_closed_even_when_every_flag_is_on(db, monkeypatch):
    for flag in ("FULL_CHAMPION_IMPLEMENTED", "CHALLENGER_FORECASTS_RECORDED",
                 "LINKED_ACQUISITION_COST", "JOURNAL_OPERATIONALLY_ACCEPTED"):
        monkeypatch.setattr(vb, flag, True)
    opp_journal(db)
    rows = vb.build_dataset(db.conn, "eu", CUT, api=False)
    r = vb.readiness_10h(db.conn, "eu", vb.times_of(CUT), rows)
    assert r["ready"] is False and "activity_time" in r["blocking"]   # no AH coverage
    assert "acquisition_cost" in r["blocking"]                        # no linked costs here
    empty = vb.readiness_10h(db.conn, "eu", vb.times_of(T0 - H), [])
    assert empty["ready"] is False and empty["eligible_opportunities"] == 0


def test_feasibility_is_computed_from_the_data_never_fixed(db):
    scenario(db)
    rows = vb.build_dataset(db.conn, "eu", CUT, api=False)
    f = vb.feasibility(rows, vb.api_label_dependence(rows), {}, weeks=1.0)
    steps = {c["step"]: c for c in f["corrections"]}
    assert set(steps) == {"10B", "10C", "10D", "10E", "10F", "10G", "10H"}
    assert steps["10C"]["acceptance"].startswith("deterministic")
    assert steps["10G"]["verdict"].startswith("not evaluable")
    assert steps["10H"]["verdict"].startswith("not ready")
    assert steps["10B"]["sample"] == 0 and steps["10B"]["needs_confirmed_api_identity"]
    assert not steps["10D"]["needs_confirmed_api_identity"]
    g = {"funnel": {}, "eligible_by_horizon_h": {8: 400, 24: 900},
         "readiness_by_horizon_h": {
             8: {"eligible": 400, "precision_ready": True, "improvement_ready": False},
             24: {"eligible": 900, "precision_ready": True, "improvement_ready": True}}}
    f2 = vb.feasibility(rows, vb.api_label_dependence(rows), {}, 1.0, g,
                        {"ready": True, "blocking": [], "eligible_opportunities": 50})
    s2 = {c["step"]: c for c in f2["corrections"]}
    assert s2["10G"]["sample_by_horizon_h"] == {8: 400, 24: 900}      # never pooled
    assert "8 h: 400 eligible, precision target reached" in s2["10G"]["verdict"]
    assert "24 h: 900 eligible, improvement-detection size reached" in s2["10G"]["verdict"]
    assert s2["10H"]["verdict"].startswith("components covered")


# -- descriptive questions (review §9) ----------------------------------------------------------
def test_descriptive_questions_split_linked_and_unlinked(db):
    house_mail(db, 1)
    linked(db, 1, own="sold", api="expired", aid=100)                  # a missed sale
    linked(db, 2, item=5471, own="expired", api="expired", aid=101)
    put_post(db, post(3, item=1608, market="pve_horde", realm="Firemaw"))   # no API auction
    put_mail(db, mail(3, T0 + 2 * H, "sold", item=1608))
    q = vb.descriptive_questions(vb.build_dataset(db.conn, "eu", CUT))
    q1 = q["q1_gap_and_gear_mix"]
    assert (q1["linked"], q1["unlinked"]) == (2, 1)
    assert q1["raw_gap"] == pytest.approx(-0.5)
    assert q["q3_missed_sales_by_cause"] == {"missed": 1, "api_expired": 1}


def test_the_cancel_signal_is_checked_against_own_outcomes(db):
    house_mail(db, 1)
    linked(db, 1, own="sold", api="sold", aid=100, signal="relist")
    linked(db, 2, item=5471, own="expired", api="sold", aid=101, signal="relist")
    rows = vb.build_dataset(db.conn, "eu", CUT)
    chk = vb.api_label_dependence(rows)["cancel_signal_check"]
    assert chk["flagged_relist"] == 2 and chk["flagged_undercut"] == 0
    assert chk["flagged_on_own_full_sales"] == 1 and chk["flagged_on_own_full_non_sales"] == 1
    seg = vb.evidence_quality(rows)["segments"]
    assert seg["commodity"]["full_observations"] == 2 and seg["gear"]["posts"] == 0


# -- statistics helpers (review P1-53) ----------------------------------------------------------
def test_icc_is_zero_without_clustering_and_one_with_full_clustering():
    assert vb.icc({"a": [1, 0, 1, 0], "b": [1, 0, 1, 0]}) == 0.0
    assert vb.icc({"a": [1, 1, 1], "b": [0, 0, 0]}) == pytest.approx(1.0)
    assert vb.icc({"a": [1]}) is None


def test_mde_and_sample_size_are_consistent():
    m = vb.mde_proportion(0.5, 400, groups=2)
    assert m == pytest.approx(0.099, abs=0.002)
    assert vb.n_for(0.5, m, groups=2) == pytest.approx(400, abs=2)
    assert vb.mde_proportion(0.5, 400, design=2.0) > vb.mde_proportion(0.5, 400)
    assert vb.deff([3, 3, 3], 0.1) == pytest.approx(1.2)


def test_exact_power_says_when_a_rare_event_cannot_be_detected():
    rare = vb.exact_mde_decrease(1 / 68, 68)
    assert rare["critical_count"] is None and "undetectable" in rare["note"]
    common = vb.exact_mde_decrease(0.3, 400)
    assert common["critical_count"] is not None and 0 < common["detectable_rate"] < 0.3
    assert vb.mcnemar_min_discordant() == 6          # 2 * 0.5^6 < 0.05 <= 2 * 0.5^5


def test_cluster_bootstrap_needs_enough_clusters_and_is_seeded():
    few = vb.cluster_bootstrap({i: [1, 0] for i in range(5)})
    assert few["interval"] is None and "fewer than" in few["limitation"]
    many = {i: [1, 0, i % 2] for i in range(30)}
    a, b = vb.cluster_bootstrap(many), vb.cluster_bootstrap(many)
    assert a == b and a["interval"][0] < 0.5 < a["interval"][1]


def test_wilson_and_smd():
    lo, hi = vb.wilson(2, 68)
    assert lo < 2 / 68 < hi and lo > 0
    assert vb.wilson(0, 0) is None
    assert vb.smd([1, 1, 1, 0], [0, 0, 1, 0, 0, 1]) > 0
    assert vb.smd([1], [0, 1]) is None


def test_the_holdout_split_is_frozen():
    assert vb.holdout(2589, "") == vb.holdout(2589, "")
    share = sum(vb.holdout(i, "") for i in range(5000)) / 5000
    assert 0.17 < share < 0.23


def test_run_refuses_to_write_over_or_into_the_backups(tmp_path):
    backups = tmp_path / "backups"
    backups.mkdir()
    out = tmp_path / "out"
    out.mkdir()
    (out / "x").write_text("keep")
    with pytest.raises(vb.BaselineError):
        vb.run(backups, "s", tmp_path / "work", out)
    with pytest.raises(vb.BaselineError):
        vb.run(backups, "s", backups / "work", tmp_path / "o2")
