"""PR 10E review P0-71b / P1-75 / P1-76: the 10E.2 report aggregation
(labelimpact.py): run-set identity, denominators, sale-mail recognition and
cross-scenario robustness."""
import json
from pathlib import Path

import pytest

from auction_forever import correctionimpact as ci
from auction_forever import labelimpact as lm

FIELDS = ci._fields()


def entry(rec=100, c8=0.5, when="now", **kw):
    e = [1] * len(FIELDS)
    vals = {"rec": rec, "c8": c8, "when": when, **kw}
    for k, v in vals.items():
        e[FIELDS.index(k)] = v
    return e


def test_dims_thresholds_signs_and_missing():
    a = entry()
    d = lm.dims(a, entry(rec=102))
    assert d["price"] == (True, 1) and d["chance"] == (False, 0)
    assert d["recommendation"] == (False, 0)
    d = lm.dims(a, entry(rec=100.5, c8=0.44, when="wait"))
    assert d["price"] == (False, 1) and d["chance"] == (True, -1)
    assert d["recommendation"][0] is True
    assert lm.dims(a, None) == {k: "missing" for k in lm.DIMENSIONS}
    assert lm.dims(a, entry(rec=None))["price"] == "undefined"


def base_run(keys):
    kpis = {k: {"auctions_with_sale": 10, "sold_units": i + 1, "rec_prob_src": "model"}
            for i, k in enumerate(keys)}
    kpis.update({f"all|{k.split('|')[1]}|": {} for k in keys})
    return {"kpis": kpis, "export": {k: entry() for k in keys}}


def test_robustness_categories_and_offsets():
    keys = [f"pve_horde|{i}|" for i in range(1, 7)]
    base = base_run(keys)
    rb = lm.Robustness(base, {})
    up, down = entry(rec=110), entry(rec=90)
    plan = {   # key -> {run: entry}
        keys[0]: {},                                            # stable
        keys[1]: {"LS": up},                                    # relist only
        keys[2]: {"LZ": down},                                  # unknown only
        keys[3]: {"LS": up, "LZ": down},                        # both, offsetting (C1 unchanged)
        keys[4]: {"LS": up, "LZ": up, "C1": up},                # both, same direction
        keys[5]: {"C1": None},                                  # entry removed in C1
    }
    for run in ("S1", "LS", "LU", "LZ", "LN", "C1", "C2"):
        exp = {k: (plan[k].get(run, base["export"][k]) if run in plan[k] else base["export"][k])
               for k in keys}
        exp = {k: v for k, v in exp.items() if v is not None}
        rb.add(run, {"export": exp})
    got = {k: rb.classify(k, "price") for k in keys}
    assert got[keys[0]] == ("stable", False)
    assert got[keys[1]] == ("relist_only", False)
    assert got[keys[2]] == ("unknown_only", False)
    assert got[keys[3]] == ("both", True)
    assert got[keys[4]] == ("both", False)
    assert got[keys[5]][0] == "missing_entry"
    rep = rb.report()
    allp = rep["all_runs"]["price"]["all"]
    assert allp["n"] == 6 and allp["stable"] == 1 and allp["offsetting"] == 1
    assert "kind:commodity" in rep["all_runs"]["price"]
    assert rep["market_rows"] == 6


def test_denominators_count_market_rows_and_export_entries():
    base = {"kpis": {"pve_horde|1|": {}, "pve_horde|2|": {}, "all|1|": {}, "all|2|": {}},
            "export": {"pve_horde|1|": entry(), "pve_horde|2|": entry()}}
    run = {"kpis": dict(base["kpis"]), "export": {"pve_horde|1|": entry(rec=120, c8=0.7),
                                                  "pve_horde|3|": entry()}}
    run["kpis"]["pve_horde|3|"] = {}
    base["kpis"]["pve_horde|1|"] = {"prob_8h": 0.5}
    run["kpis"]["pve_horde|1|"] = {"prob_8h": 0.7}
    cmp = ci.compare({**base, "labels": {}}, {**run, "labels": {}})
    d = lm.denominators(base, run, cmp)
    assert d["statistics_rows"] == 5 and d["market_rows"] == 3 and d["region_rows"] == 2
    assert d["export_entries_base"] == 2 and d["export_entries_run"] == 2
    assert d["export_entries_added"] == 1 and d["export_entries_removed"] == 1
    assert d["probability_changes"]["prob_8h"]["abs_points_median"] == pytest.approx(20.0)
    assert d["share_above_of_market_rows"] == round(d["export_above_threshold"] / 3, 4)


def test_sale_mail_recognition_is_not_an_accuracy(monkeypatch):
    monkeypatch.setattr(ci, "l1_score", lambda run: {"n": 54, "tp": 37, "fn": 11, "fp": 0,
                                                     "tn": 0, "unknown": 6, "listed": 0,
                                                     "decided": 48})
    r = lm.sale_mail_recognition({})
    assert r["labelled_sold"] == 37 and r["labelled_not_sold"] == 11
    assert r["recognition_among_decided"] == round(37 / 48, 4)
    assert r["decided_coverage"] == round(48 / 54, 4)
    assert r["non_sales_scored"] == 0 and "accuracy" not in r


def test_run_set_identity_refuses_a_tree_that_did_not_make_the_runs(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    pkg = Path(ci.__file__).resolve().parent
    (work / "inputs.json").write_text(json.dumps({"code_sha256": "0" * 64}), encoding="utf-8")
    with pytest.raises(lm.LabelImpactError):
        lm.run_set_identity(work, pkg, lm.cid.EXECUTION_ROOTS)
    (work / "inputs.json").write_text(json.dumps({"code_sha256": ci.package_hash(pkg)}),
                                      encoding="utf-8")
    ident = lm.run_set_identity(work, pkg, lm.cid.EXECUTION_ROOTS, "abc")
    assert ident["execution_compatibility"]["compatible"]
    assert ident["engine_package_sha256"] == ident["recorded_code_sha256"]
    inputs = lm.expected_inputs({"code_sha256": "x", "stamp": "s"}, ident)
    assert inputs == {"code_sha256": ci.package_hash(pkg), "stamp": "s"}


def test_a_value_that_appears_in_one_run_is_its_own_category():
    keys = ["pve_horde|1|"]
    base = base_run(keys)
    rb = lm.Robustness(base, {})
    for run in ("LS", "LZ"):
        rb.add(run, {"export": {keys[0]: entry(rec=None) if run == "LZ" else entry()}})
    assert rb.classify(keys[0], "price")[0] == "value_appears_or_disappears"
    assert rb.classify(keys[0], "chance")[0] == "stable"
