"""PR 10A: the validation dataset, its grades, the selection report and the
feasibility helpers (validationbaseline.py, docs/audit/20)."""

import random

import pytest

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


def test_kinds_and_grades_are_kept_apart(db):
    ps = scenario(db)
    rows = by_key(vb.build_dataset(db.conn, "eu", CUT, api=False))
    got = {k: (r["kind"], r["grade"], r["sold_all"]) for k, r in rows.items()}
    assert got[ps[0].key] == ("full_sale", "unique_mail", 1)
    assert got[ps[1].key] == ("full_expiry", "unique_mail", 0)
    assert got[ps[2].key] == ("residual_expiry", "unique_mail", None)   # partial: not binary
    assert got[ps[3].key] == ("unresolved", "unresolved", None)
    assert got[ps[4].key] == ("censored", "censored", None)             # still listed
    assert sum(r["full_observation"] for r in rows.values()) == 3


def test_an_ambiguous_post_is_its_own_grade(db):
    put_post(db, post(1))
    put_post(db, post(2, at=T0 + 60))
    put_mail(db, mail(1, T0 + 2 * H, "sold"))                     # fits both posts
    rows = vb.build_dataset(db.conn, "eu", CUT, api=False)
    assert {r["grade"] for r in rows} == {"ambiguous"}
    assert all(r["full_observation"] == 0 for r in rows)


def test_conflicted_journal_evidence_is_not_clean(db):
    put_post(db, post(1, decision="i:s:1"))
    put_post(db, post(2, item=5471, decision="i:s:2"))
    put_mail(db, mail(1, T0 + 2 * H, "sold"))
    put_mail(db, mail(2, T0 + 2 * H, "sold", item=5471))
    journal(db, [dec("i:s:1", 1, 2589, "POST", 5, 100, "confirmed", 5, link="explicit"),
                 dec("i:s:2", 2, 5471, "POST", 5, 100, "confirmed", 5, link="explicit")])
    db.conn.execute("INSERT INTO dj_conflict (region, record_id, payload_hash, kind, raw,"
                    " found_at) VALUES ('eu','i:s:2','x','decision','',?)", (T0,))
    rows = {r["decision_id"]: r for r in vb.build_dataset(db.conn, "eu", CUT, api=False)}
    assert rows["i:s:1"]["clean"] == 1 and rows["i:s:1"]["journal_action"] == "POST"
    assert rows["i:s:2"]["clean"] == 0
    assert rows["i:s:2"]["journal_conflict"] == "conflicting_decision"
    q = vb.evidence_quality(list(rows.values()))
    assert q["conflicted_posts"] == 1
    assert q["selection"]["full_observation_clean"]["posts"] == 1


def test_unvalidated_journal_actions_are_reported(db):
    journal(db, [dec("i:s:1", 1, 5471, "VENDOR", 7, 30, "confirmed", 7),
                 dec("i:s:2", 2, 1608, "DISENCHANT", 1, None, "confirmed", 1),
                 dec("i:s:3", 3, 7909, "WAIT", 2, None, "not_sent", 2, dispatch=None)])
    d = vb.decisions_without_posts(db.conn, "eu", CUT)
    assert d["VENDOR"]["operationally_unvalidated"] == 1
    assert d["DISENCHANT"]["operationally_unvalidated"] == 1
    assert "operationally_unvalidated" not in d["WAIT"]


def test_the_api_link_is_a_separate_heuristic_axis(db):
    house_mail(db, 1)
    put_post(db, post(1, market="pve_horde", realm="Firemaw"))
    put_mail(db, mail(1, T0 + 24 * H + 60, "expired"))
    auction(db, 100, outcome="sold")
    (r,) = [x for x in vb.build_dataset(db.conn, "eu", CUT) if x["item_id"] == 2589
            and x["quantity"] == 5 and x["posted_at"] == T0]
    assert r["grade"] == "unique_mail" and r["api_grade"] == "heuristic_unique"
    assert (r["api_outcome"], r["api_label"]) == ("sold", "sold")
    dep = vb.api_label_dependence([r])
    assert dep["L2_full_observation_clean"]["api_false_sales"] == 1
    assert dep["L3_confirmed_identity"]["posts"] == 0          # heuristic never confirmed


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


def test_selection_report_measures_imbalance(db):
    scenario(db)
    q = vb.evidence_quality(vb.build_dataset(db.conn, "eu", CUT, api=False))
    assert q["universe"]["posts"] == 5
    assert q["by_grade"]["unique_mail"]["posts"] == 3
    full = q["selection"]["full_observation"]
    assert full["posts"] == 3 and full["share_of_universe"] == 0.6
    assert full["sell_through_full_observations"] == 0.5         # 1 sold of 2 binary
    b = q["unit_sell_through_bounds"]
    assert b["if_unresolved_unsold"] <= b["resolved_units"] <= b["if_unresolved_sold"]


# -- statistics helpers -------------------------------------------------------------------------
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


def test_wilson_and_smd():
    lo, hi = vb.wilson(2, 68)
    assert lo < 2 / 68 < hi and lo > 0
    assert vb.wilson(0, 0) is None
    assert vb.smd([1, 1, 1, 0], [0, 0, 1, 0, 0, 1]) > 0
    assert vb.smd([1], [0, 1]) is None


def test_feasibility_never_forces_a_conclusion(db):
    scenario(db)
    rows = vb.build_dataset(db.conn, "eu", CUT, api=False)
    f = vb.feasibility(rows, vb.api_label_dependence(rows), {}, weeks=1.0)
    steps = {c["step"]: c for c in f["corrections"]}
    assert set(steps) == {"10B", "10C", "10D", "10E", "10F", "10G", "10H"}
    assert steps["10C"]["kind"] == "deterministic correctness"
    assert "not evaluable" in steps["10G"]["verdict"]
    assert steps["10B"]["sample"] == 0 and steps["10B"]["precision_now"] is None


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


def test_compute_binds_the_dataset_to_its_inputs_and_keeps_production_apart(db):
    scenario(db)
    db.conn.execute("INSERT INTO item_kpis (region, scope, item_id, suffix, computed_at,"
                    " window_hours, grade, auctions_with_sale, sold_units, sell_prob_8h, p50)"
                    " VALUES ('eu','pve_horde',2589,'',?,336,'B',9,120,0.4,100)", (CUT,))
    files = {"history": {"sha256": "x"}}
    a = vb.compute(db.conn, "eu", 168, files, "s", settings={})
    b = vb.compute(db.conn, "eu", 168, files, "s", settings={})
    assert a["manifest"]["dataset_sha256"] == b["manifest"]["dataset_sha256"]
    assert a["manifest"]["evaluation_cutoff"] == CUT
    assert a["baseline"]["production"]["statistics_rows"] == 1
    assert a["baseline"]["champion"]["replay"].startswith("not given")
    assert a["baseline"]["sample_sizes"]["excluded"]["censored"] == 1
    put_mail(db, mail(9, T0 + 24 * H + 60, "expired", item=1608))  # new evidence: new hash
    c = vb.compute(db.conn, "eu", 168, files, "s", settings={})
    assert c["manifest"]["dataset_sha256"] != a["manifest"]["dataset_sha256"]
    assert c["manifest"]["inputs"]["posts_mails_journal"] != \
        a["manifest"]["inputs"]["posts_mails_journal"]


def test_the_cancel_signal_is_checked_against_own_outcomes(db):
    house_mail(db, 1)
    put_post(db, post(1, market="pve_horde", realm="Firemaw"))                     # sold
    put_post(db, post(2, item=5471, market="pve_horde", realm="Firemaw"))          # expired
    put_mail(db, mail(1, T0 + 2 * H, "sold"))
    put_mail(db, mail(2, T0 + 24 * H + 60, "expired", item=5471))
    auction(db, 100, outcome="sold")
    auction(db, 101, item=5471, outcome="sold")
    db.conn.execute("UPDATE auctions SET cancel_signal = 'relist'")
    rows = vb.build_dataset(db.conn, "eu", CUT)
    chk = vb.api_label_dependence(rows)["cancel_signal_check"]
    assert chk["flagged_on_own_full_sales"] == 1 and chk["flagged_on_own_full_non_sales"] == 1
    seg = vb.evidence_quality(rows)["segments"]
    assert seg["commodity"]["full_observations"] == 2 and seg["gear"]["posts"] == 0
