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


def test_factor_mode_restores_production():
    sc, hf, tid = checks.sale_check, checks.HIDDEN_FLOW, ownresults.trusted_id
    for mode in ("off", "hidden", "historical", "weighted"):
        with df.factor_mode(mode):
            if mode in ("off", "hidden"):
                assert checks.sale_check is df._no_sale_check
                assert checks.HIDDEN_FLOW is (mode == "hidden")
            if mode == "weighted":
                assert checks.sale_check is df.weighted_sale_check
        assert (checks.sale_check, checks.HIDDEN_FLOW, ownresults.trusted_id) == (sc, hf, tid)
    with pytest.raises(df.DemandFactorError):
        with df.factor_mode("calibrated"):
            pass
    assert (checks.sale_check, checks.HIDDEN_FLOW) == (sc, hf)


def test_bootstrap_is_deterministic_and_counts_undefined_draws():
    rows = toy()
    a = df.bootstrap(rows, {}, b=200)
    b = df.bootstrap(rows, {}, b=200)
    assert a == b and a["clusters"] == 6 and a["draws"] == 200
    p = a["intervals"]["production"]
    assert p["valid_draws"] + p["undefined_draws"] == 200
    assert p["undefined_draws"] > 0          # draws without any counted sale
    assert p["p2_5"] <= p["p97_5"]


def test_bootstrap_clusters_by_item():
    rows = [row("sold", feat("sold"), item=1, auction=i) for i in range(5)]
    rows.append(row("expired", feat("expired", sold_quantity=0, quantity_left=1), item=2,
                    auction=9))
    assert df.bootstrap(rows, {}, b=50)["clusters"] == 2


def test_inventory_names_every_factor():
    inv = df.inventory()
    assert inv["sale_check"]["default_on"] is checks.SALE_CHECK_CORRECT
    assert inv["hidden_flow"]["default_on"] is checks.HIDDEN_FLOW
    assert inv["sale_check"]["min_auctions"] == checks.SALE_CHECK_MIN
    assert "not_scaled" in inv


def test_factor_runs_and_pairs_are_consistent():
    names = {n for n, _c, _m in df.FACTOR_RUNS}
    assert {a for a, _b, _t in df.FACTOR_PAIRS} <= names
    assert {b for _a, b, _t in df.FACTOR_PAIRS} <= names
    assert all(m in ("off", "historical", "weighted", "hidden") for _n, _c, m in df.FACTOR_RUNS)


def test_no_sale_check_records_the_off_mode():
    import sqlite3
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE kpi_checks (region, scope, kind, part, cases, value, value2,"
                 " detail, computed_at)")
    conn.execute("INSERT INTO kpi_checks VALUES ('eu', 'pve_horde', 'sale_check', 'total',"
                 " 189, 0.6, 1.3333, NULL, 1)")
    assert df._no_sale_check(conn, "eu", "pve_horde", (114,), 5) is None
    rows = checks.rows(conn, "eu", "pve_horde", "sale_check")
    assert len(rows) == 1 and rows[0]["value2"] is None
    assert rows[0]["detail"] == {"factor_mode": "off"}
