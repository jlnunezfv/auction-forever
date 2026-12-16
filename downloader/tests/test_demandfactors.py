"""PR 10F: global demand correction factors (offline analysis)."""
from __future__ import annotations

import pytest

from auction_forever import checks, demandfactors as df, ownresults


def feat(outcome="sold", signal=None, sold_quantity=1, quantity_left=0, m_end=0,
         has_last=1, m_last=0, reappeared=0, ended_at=10_000, last_seen=9_000):
    return {"outcome": outcome, "signal": signal, "sold_quantity": sold_quantity,
            "quantity_left": quantity_left, "m_end": m_end, "has_last": has_last,
            "m_last": m_last, "reappeared": reappeared, "gap_ok": 1,
            "ended_at": ended_at, "last_seen": last_seen}


def row(truth, f, weight=0.5, item=1, qty=1, auction=1):
    return {"post": auction, "auction": auction, "house": 114, "truth": truth,
            "post_quantity": qty, "post_item": item, "post_suffix": "", "unit_price": 100,
            "id_match": "lifo", "item_agrees": True, "weight": weight, "features": f}


def toy() -> list[dict]:
    """Two true sales the app counts sold, one true sale it labels relist
    (cancelled), one true sale it cannot classify (unknown, weight 0.5) and
    two expirations (one unknown, weight 0.5)."""
    return [
        row("sold", feat("sold"), auction=1, item=1),
        row("sold", feat("sold"), auction=2, item=2),
        row("sold", feat("sold", "relist", m_end=1, has_last=1, m_last=0), auction=3, item=3),
        row("sold", feat("unknown", sold_quantity=0, quantity_left=1), auction=4, item=4),
        row("expired", feat("expired", sold_quantity=0, quantity_left=1), auction=5, item=5),
        row("expired", feat("unknown", sold_quantity=0, quantity_left=1), auction=6, item=6),
    ]


def test_production_variant_is_the_sale_check_formula():
    v = df.variants(toy(), {})
    # 4 true sales over 2 counted sold (relist and unknown count 0)
    assert v["true_sold"] == 4 and v["counted_sold"] == 2
    assert v["production"] == 2.0 and v["production_clamped"] == 2.0
    assert v["production_used"] is False      # fewer than SALE_CHECK_MIN
    # the A2-03 variant adds the unknown weights (2 x 0.5) to the denominator
    assert v["weighted_sold"] == 3.0 and v["weighted"] == round(4 / 3, 4)
    # classification only: classified rows (sold / cancelled / expired)
    assert v["classification_only"] == 3.0 / 2.0
    assert v["cells"]["cancelled -> sold"] == 1
    assert v["cells"]["unknown_weighted -> sold"] == 1


def test_label_rules_move_the_factor():
    strict = df.variants(toy(), {"relist": "strict"})
    assert strict["counted_sold"] == 2       # strict relist still cancelled here
    off = df.variants(toy(), {"relist": "off"})
    assert off["counted_sold"] == 3 and off["production"] == round(4 / 3, 4)
    uncertain = df.variants(toy(), {"relist": "strict_else_unknown",
                                    "unknown": "no_terminal"})
    assert uncertain["weighted_sold"] == 2.0     # unknowns contribute nothing


def test_contrib_conserves_units():
    f = feat("sold", sold_quantity=5, quantity_left=2)
    assert df._contrib("sold", f, 0.3) == (1.0, 1.0, 5.0)
    # a cancelled auction keeps its partial purchases (5 - 2), not the rest
    assert df._contrib("cancelled", f, 0.3) == (0.0, 0.0, 3.0)
    c, w, u = df._contrib("unknown_weighted", feat("unknown", sold_quantity=1, quantity_left=4),
                          0.25)
    assert (c, w) == (0.0, 0.25) and u == pytest.approx(1 + 4 * 0.25)
    assert df._contrib("unknown_weight_0", feat("unknown", sold_quantity=1, quantity_left=4),
                       0.25) == (0.0, 0.0, 1.0)


def test_production_cells_follow_checks_guess():
    cells = df.production_cells(toy())
    assert cells == {"expired -> expired": 1, "relist -> sold": 1, "sold -> sold": 2,
                     "unknown -> expired": 1, "unknown -> sold": 1}
    assert checks._guess("sold", "undercut") == "undercut"


def test_identity_patch_is_restored():
    real = ownresults.trusted_id
    with df.identity("historical"):
        assert ownresults.trusted_id({"auction_id": 7, "id_match": "lifo"}) == 7
    assert ownresults.trusted_id is real
    with pytest.raises(df.DemandFactorError):
        with df.identity("guess"):
            pass
    assert ownresults.trusted_id is real


def test_factor_mode_sets_both_factors_and_restores_production():
    sc, hf, tid = checks.sale_check, checks.HIDDEN_FLOW, ownresults.trusted_id
    for d1 in df.D1_MODES:
        for d4 in df.D4_MODES:
            with df.factor_mode(d1, d4) as eff:
                assert eff["d1"] == d1 and eff["d4"] == d4
                assert checks.HIDDEN_FLOW is (d4 != "off") and eff["HIDDEN_FLOW"] is checks.HIDDEN_FLOW
                if d1 == "off":
                    assert checks.sale_check is df._no_sale_check
                if d1 == "weighted":
                    assert checks.sale_check is df.weighted_sale_check
                if d1 == "historical":
                    assert checks.sale_check is df.legacy_sale_check
                    assert ownresults.trusted_id({"auction_id": 9, "id_match": "lifo"}) == 9
            assert (checks.sale_check, checks.HIDDEN_FLOW, ownresults.trusted_id) == (sc, hf, tid)
    with pytest.raises(df.DemandFactorError):
        with df.factor_mode("calibrated", "off"):
            pass
    assert (checks.sale_check, checks.HIDDEN_FLOW) == (sc, hf)


def test_every_run_states_both_factors():
    for _n, flags, d1, d4 in df.FACTOR_RUNS + df.RETENTION_FACTOR_RUNS:
        assert d1 in df.D1_MODES and d4 in df.D4_MODES
    names = {n for n, *_x in df.FACTOR_RUNS}
    assert {"FC2N", "FD4R"} <= names
    for ra, rb, fa, fb in df.RETENTION_FACTOR_PAIRS:
        assert fa in names and fb in names


def test_bootstrap_is_deterministic_and_counts_undefined_draws():
    rows = toy()
    a = df.bootstrap(rows, {}, b=200)
    b = df.bootstrap(rows, {}, b=200)
    assert a == b and a["clusters"] == 6 and a["draws"] == 200
    p = a["intervals"]["production"]
    assert p["valid_draws"] + p["undefined_draws"] == 200
    assert p["undefined_draws"] > 0          # draws without any counted sale
    # six clusters and undefined draws: no interval is reported
    assert p["reported"] is False and p["p2_5"] is None and p["p97_5"] is None
    assert p["not_reported_because"] in ("too_few_valid_draws", "too_few_clusters")


def test_bootstrap_reports_an_interval_only_when_adequate():
    rows = [row("sold" if i % 3 else "expired", feat("sold" if i % 2 else "expired",
                                                     sold_quantity=1 if i % 2 else 0,
                                                     quantity_left=0 if i % 2 else 1),
                item=i, auction=i) for i in range(40)]
    b = df.bootstrap(rows, {}, b=300)
    p = b["intervals"]["production"]
    assert b["clusters"] == 40 and p["reported"] is True
    assert p["p2_5"] <= p["p97_5"]


def test_bootstrap_clusters_by_item():
    rows = [row("sold", feat("sold"), item=1, auction=i) for i in range(5)]
    rows.append(row("expired", feat("expired", sold_quantity=0, quantity_left=1), item=2,
                    auction=9))
    assert df.bootstrap(rows, {}, b=50)["clusters"] == 2


def test_inventory_names_every_factor():
    inv = df.inventory()
    assert inv["sale_check"]["default_on"] is df.LEGACY_SALE_CHECK_CORRECT
    assert inv["sale_check"]["applied_since_safety_change"] == checks.D1_APPLIED == 1.0
    assert inv["hidden_flow"]["default_on"] is checks.HIDDEN_FLOW
    assert inv["sale_check"]["min_auctions"] == checks.SALE_CHECK_MIN
    assert "not_scaled" in inv


def test_factor_runs_and_pairs_are_consistent():
    names = {n for n, *_x in df.FACTOR_RUNS}
    assert {a for a, _b, _t in df.FACTOR_PAIRS} <= names
    assert {b for _a, b, _t in df.FACTOR_PAIRS} <= names


# -- review P0-77: identity standards ---------------------------------------------------------
def post(**k):
    p = {"item_id": 10, "suffix": "", "quantity": 5, "unit_price": 100, "posted_at": 1000,
         "character": "Me", "ident": "n.0", "auction_id": 7}
    p.update(k)
    return p


def cand(**k):
    c = {"house": 114, "item": 10, "suffix": "", "start_quantity": 5, "unit_price": 100,
         "first_seen": 1000 + 1800}
    c.update(k)
    return c


def test_api_identity_compatible():
    assert df.api_identity(post(), [cand()], 1) == {"status": "compatible", "conflicts": []}


def test_api_identity_repeated_id_across_houses_is_ambiguous():
    a = df.api_identity(post(), [cand(), cand(house=115)], 1)
    assert a["status"] == "ambiguous_houses" and a["houses"] == [114, 115]


def test_api_identity_incompatible_variants_are_conflicts():
    a = df.api_identity(post(suffix="2"), [cand(suffix="5")], 1)
    assert a["status"] == "conflict" and a["conflicts"] == ["suffix"]
    a = df.api_identity(post(), [cand(item=11, start_quantity=4, unit_price=99,
                                      first_seen=1000 + 4 * 3600)], 1)
    assert a["conflicts"] == ["item", "quantity", "price", "timing"]
    assert df.api_identity(post(), [cand(first_seen=1000 - 3600)], 1)["conflicts"] == ["timing"]
    assert df.api_identity(post(), [], 1)["status"] == "no_api_row"


def test_api_identity_duplicate_observations():
    a = df.api_identity(post(), [cand()], 2)
    assert a["status"] == "duplicate_id"


def test_identity_api_modes_need_the_compatible_posts_and_restore():
    real = ownresults.trusted_id
    with pytest.raises(df.DemandFactorError):
        with df.identity("api_compatible"):
            pass
    p = post(id_match="lifo")
    with df.identity("api_compatible", {df.post_key(p)}):
        assert ownresults.trusted_id(p) == 7
        assert ownresults.trusted_id(post(posted_at=5)) is None
    with df.identity("sure_api_compatible", {df.post_key(p)}):
        assert ownresults.trusted_id(p) is None          # compatible but not a sure client id
        assert ownresults.trusted_id(post(id_match="single")) == 7
    assert ownresults.trusted_id is real


def test_post_key_tells_posts_apart():
    assert df.post_key(post()) != df.post_key(post(ident="n.1"))
    assert df.post_key(post(character="ME")) == df.post_key(post())


# -- review P0-78: the engine's own contributions ---------------------------------------------
def eng(outcome="sold", genuine=1.0, w=0.0, unk_sold=0.0, cancel_signal=None, cancelled=0.0):
    return {"outcome": outcome, "genuine": genuine, "w": w, "unk_sold": unk_sold,
            "cancel_signal": cancel_signal, "cancelled": cancelled, "quantity": 1,
            "expired": 0.0, "unk_expired": 0.0, "stored_sold": 0.0}


def erow(truth, e, sold_units, f=None):
    r = row(truth, f or feat("sold"))
    r["engine"] = e
    r["post_sold"] = sold_units
    return r


def test_engine_variants_count_and_units_apart():
    rows = [erow("sold", eng(), 1),
            erow("sold", eng("sold", genuine=0.0, cancel_signal="relist", cancelled=1.0), 1),
            erow("sold", eng("unknown", genuine=0.0, w=0.5, unk_sold=0.5), 1),
            erow("expired", eng("expired", genuine=1.0), 0),        # a partial purchase
            erow("expired", {"excluded": "gap_over_max"}, 0)]
    v = df.engine_variants(rows)
    assert v["used"] == 4 and v["excluded"] == {"gap_over_max": 1}
    assert v["true_sold"] == 3 and v["counted_sold"] == 1 and v["expected_sold"] == 1.5
    assert v["count_production"] == 3.0 and v["count_weighted"] == 2.0
    assert v["engine_units"] == {"terminal_sold": 1.0, "partial": 1.0,
                                 "unknown_weighted": 0.5, "total": 2.5}
    assert v["units"] == round(3 / 2.5, 4) and v["units_without_partial"] == 2.0


def test_engine_variants_keep_negative_partials_unclamped():
    rows = [erow("sold", eng("sold", genuine=-2.0, cancel_signal="relist", cancelled=3.0), 1)]
    v = df.engine_variants(rows)
    assert v["negative_partial"] == 1 and v["engine_units"]["partial"] == -2.0


def test_reconcile_names_the_differences():
    agree = erow("sold", eng("sold", genuine=1.0), 1, feat("sold", sold_quantity=1))
    agree["weight"] = 0.0
    neg = erow("sold", eng("sold", genuine=-1.0, cancel_signal="relist", cancelled=2.0), 0,
               feat("sold", "relist", sold_quantity=1, quantity_left=2))
    out = erow("sold", {"excluded": "no_price"}, 1)
    r = df.reconcile([agree, neg, out])
    assert r["agree"] == 1
    assert r["differ"] == {"engine_excludes:no_price": 1, "negative_partial_clamped": 1}


def test_engine_row_is_the_engine_sql_restricted_to_one_auction():
    import sqlite3

    from auction_forever import kpis
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE auctions (region, house_id, auction_id, item_id, suffix,"
                 " unit_price, first_seen, ended_at, last_seen, outcome, cancel_signal,"
                 " sold_quantity, quantity, start_quantity, time_left, p_sold)")
    conn.execute("CREATE INDEX ix_auctions_ended ON auctions (region, house_id, ended_at)")
    rows = [(1, "sold", None, 5, 0, "LONG", None, 3600),
            (2, "sold", "relist", 3, 2, "LONG", None, 3600),      # partial 1, relist
            (3, "unknown", None, 1, 4, "MEDIUM", 0.25, 1800),
            (4, "expired", None, 2, 3, "SHORT", None, 3600),
            (5, "sold", None, 4, 0, "LONG", None, 3 * 3600)]      # gap over MAX_GAP_H
    for aid, out, sig, sq, q, tl, ps, gap in rows:
        conn.execute("INSERT INTO auctions VALUES ('eu', 114, ?, 10, '', 100, 0, ?, ?, ?, ?,"
                     " ?, ?, 5, ?, ?)", (aid, 100_000, 100_000 - gap, out, sig, sq, q, tl, ps))
    total = conn.execute(f"SELECT SUM(genuine + unk_sold) FROM ({kpis._units_sql()})",
                         ("eu", 114, 0, 200_000)).fetchone()[0]
    per = [df.engine_row(conn, "eu", 114, a) for a in range(1, 6)]
    assert per[4] == {"excluded": "gap_over_max"}
    assert sum(e["genuine"] + e["unk_sold"] for e in per[:4]) == pytest.approx(total)
    assert per[1]["genuine"] == 1 and per[1]["cancelled"] == 2
    assert df.engine_row(conn, "eu", 114, 99) == {"excluded": "no_row"}


# -- review P1-81b: baseline provenance and equality ------------------------------------------
def _run(name="S0r", kpis=None, export=None, **kw):
    from auction_forever import correctionimpact as ci
    r = {"name": name, "flags": [], "retention": None, "rollups_rebuilt": True,
         "inputs": {"stamp": "s", "now": 1, "code_sha256": name},
         "settings_effective": {"x": 1},
         "kpis": kpis if kpis is not None else {"114|1": {"v": 1}, "114|2": {"v": 2}},
         "export": export if export is not None else {"1": {"p": 1}}, "seconds": 1.0}
    r.update(kw)
    r["content_sha256"] = ci.content_sha256(r)
    return r


def _baseline(monkeypatch, tmp_path, a, b):
    import json
    monkeypatch.setattr(df, "S0R_CONTENT_SHA256", b["content_sha256"])
    p = tmp_path / "S0r.json"
    p.write_text(json.dumps(b), encoding="utf-8")
    return df._baseline_run(a, p)


def test_baseline_not_supplied_is_not_acceptance():
    r = df._baseline_run(_run("F1"), None)
    assert r == {"status": "not_supplied", "acceptance": False}


def test_baseline_verified_identical(monkeypatch, tmp_path):
    r = _baseline(monkeypatch, tmp_path, _run("F1"), _run())
    assert r["status"] == "verified_identical" and r["acceptance"]
    assert r["rows"]["identical"] == 2 and r["rows"]["only_in_a"] == r["rows"]["only_in_b"] == 0


def test_baseline_verified_different_counts_both_directions(monkeypatch, tmp_path):
    a = _run("F1", kpis={"114|1": {"v": 1}, "114|2": {"v": 3}, "114|9": {"v": 9}})
    b = _run(kpis={"114|1": {"v": 1}, "114|2": {"v": 2}, "114|8": {"v": 8}},
             export={"1": {"p": 2}, "2": {"p": 2}})
    r = _baseline(monkeypatch, tmp_path, a, b)
    assert r["status"] == "verified_different" and not r["acceptance"]
    assert (r["rows"]["only_in_a"], r["rows"]["only_in_b"], r["rows"]["different"],
            r["rows"]["identical"]) == (1, 1, 1, 1)
    assert r["export"]["only_in_b"] == 1 and r["export"]["different"] == 1


def test_baseline_missing_rows_alone_make_it_different(monkeypatch, tmp_path):
    a = _run("F1", kpis={"114|1": {"v": 1}})
    r = _baseline(monkeypatch, tmp_path, a, _run())
    assert r["status"] == "verified_different"
    assert r["rows"]["only_in_b"] == 1 and r["rows"]["different"] == 0


@pytest.mark.parametrize("change, why", [
    ({"content_sha256": "0" * 64}, "own"),
    ({"flags": ["relist"]}, "flags"),
    ({"name": "S0"}, "name"),
    ({"rollups_rebuilt": False}, "full-rebuild"),
    ({"settings_effective": {"x": 2}}, "settings"),
    ({"inputs": {"stamp": "other", "now": 1, "code_sha256": "S0r"}}, "input stamp")])
def test_baseline_provenance_failures_are_unverifiable(monkeypatch, tmp_path, change, why):
    import json
    from auction_forever import correctionimpact as ci
    b = _run()
    monkeypatch.setattr(df, "S0R_CONTENT_SHA256", b["content_sha256"])
    b.update(change)
    if "content_sha256" not in change:
        b["content_sha256"] = ci.content_sha256(b)
    p = tmp_path / "S0r.json"
    p.write_text(json.dumps(b), encoding="utf-8")
    r = df._baseline_run(_run("F1"), p)
    assert r["status"] == "unverifiable" and not r["acceptance"]
    assert any(why in w for w in r["why"])


def test_baseline_not_listed_in_10e_report_is_unverifiable(tmp_path):
    import json
    p = tmp_path / "S0r.json"
    p.write_text(json.dumps(_run()), encoding="utf-8")
    r = df._baseline_run(_run("F1"), p)
    assert r["status"] == "unverifiable"
    assert any("10E report" in w for w in r["why"])


def test_baseline_unreadable_is_unverifiable(tmp_path):
    p = tmp_path / "S0r.json"
    p.write_text("{not json", encoding="utf-8")
    assert df._baseline_run(_run("F1"), p)["status"] == "unverifiable"
    assert df._baseline_run(_run("F1"), tmp_path / "missing.json")["status"] == "unverifiable"


def test_engine_trees_may_differ_between_baseline_and_run(monkeypatch, tmp_path):
    a = _run("F1")
    assert a["inputs"]["code_sha256"] != _run()["inputs"]["code_sha256"]
    assert _baseline(monkeypatch, tmp_path, a, _run())["status"] == "verified_identical"


# -- review P1-82: market scope and attribution -------------------------------------------------
def _scope_db():
    import sqlite3
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE snapshots (region TEXT, house_id INT, taken_at INT)")
    c.execute("CREATE TABLE houses (region TEXT, house_id INT, server_type TEXT, faction TEXT)")
    c.execute("CREATE TABLE auctions (region TEXT, house_id INT, auction_id INT)")
    c.executemany("INSERT INTO snapshots VALUES ('eu', ?, 1)", [(114,), (115,), (110,)])
    c.executemany("INSERT INTO houses VALUES ('eu', ?, ?, ?)",
                  [(114, "pve", "horde"), (115, "pve", "horde"), (110, "pve", "alliance"),
                   (113, "other", "horde")])
    c.executemany("INSERT INTO auctions VALUES ('eu', ?, 1)", [(114,), (110,), (113,)])
    return c


def test_houses_are_the_production_market_houses():
    c = _scope_db()
    assert df._houses(c, "eu") == (114, 115)


def test_market_scope_reports_the_differences():
    s = df.market_scope(_scope_db(), "eu")
    assert s["production_market_houses"] == [114, 115]
    assert s["region_snapshot_houses"] == [110, 114, 115]
    assert s["version_2_houses_differ"] and s["outside_market_in_version_2"] == [110]
    assert s["identity_search_houses"] == [110, 113, 114]
    assert s["identity_search_wider_on_purpose"] == [110, 113]


def test_field_groups_separate_direct_derived_and_indirect():
    def run(**fields):
        return {"kpis": {"pve_horde|1|0": dict(fields)}}
    base = dict(velocity_per_hour=1.0, days_of_supply=2.0, rec_price=10)
    only_mult = df._groups(run(**base), run(**{**base, "velocity_per_hour": 2.0}))
    assert only_mult["rows_changed_only_in_direct_fields"] == 1
    both = df._groups(run(**base), run(**{**base, "days_of_supply": 1.0, "rec_price": 9}))
    assert both["rows_with_direct_and_indirect_engine_effects"] == 1
    assert both["rows_changed_by_group"]["derived"] == 1
    ind = df._groups(run(**base), run(**{**base, "rec_price": 9}))
    assert ind["rows_with_indirect_engine_effects_only"] == 1
    assert "refit" not in " ".join(df.REPORT_FIELD_GROUPS)
    assert ind["actual_parameter_refits"].startswith("not measured")
