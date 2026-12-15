"""PR 10E: outcome classification and label integrity (labelintegrity.py,
docs/audit/24). Offline only: no label, statistic or setting is written."""

import pytest

from auction_forever import labelintegrity as li
from auction_forever import selectionbias as sb
from auction_forever.history import HistoryDB

HOUSE = 114
T = 1_797_000_000
H = 3600


@pytest.fixture
def conn(tmp_path):
    d = HistoryDB(tmp_path / "history.db")
    yield d.conn
    d.close()


def put(c, aid, item, price, qty, first, last, ended, outcome, signal=None, ref=None,
        start=None, sold=0, tl="LONG", sfx=None, p_sold=None):
    c.execute(
        "INSERT INTO auctions (region, house_id, auction_id, item_id, unit_price,"
        " start_quantity, quantity, sold_quantity, first_seen, last_seen, ended_at, outcome,"
        " cancel_signal, cancel_ref, time_left, suffix, p_sold) VALUES ('eu', ?, ?, ?, ?, ?,"
        " ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (HOUSE, aid, item, price, start or qty, qty, sold, first, last, ended, outcome, signal,
         ref, tl, sfx, p_sold))


def market(c):
    """Pictures each hour. Auction 1 'sold' with a relist reference that is
    a genuinely new stack (2), and the same kind of stack also appeared in
    its last picture (3): coincidence. Auction 4 'sold' with a reference to
    an auction that reappeared (5, first seen long before). Auction 6
    expired. Auction 7 unknown with a new candidate at its disappearance (8)."""
    put(c, 1, 10, 100, 20, T, T + 3 * H, T + 4 * H, "sold", "relist", 2, sold=20)
    put(c, 2, 10, 95, 20, T + 4 * H, T + 5 * H, None, None)
    put(c, 3, 10, 90, 20, T + 3 * H, T + 5 * H, None, None)
    put(c, 4, 11, 100, 5, T, T + 3 * H, T + 4 * H, "sold", "relist", 5, sold=5)
    put(c, 5, 11, 100, 5, T - 50 * H, T + 6 * H, T - 40 * H, "sold", sold=5)
    put(c, 6, 12, 100, 1, T, T + 3 * H, T + 4 * H, "expired")
    put(c, 7, 13, 50, 2, T, T + 3 * H, T + 4 * H, "unknown", tl="MEDIUM", p_sold=0.5)
    put(c, 8, 13, 50, 2, T + 4 * H, T + 6 * H, None, None)
    c.commit()


def test_features_count_candidates_and_references(conn):
    market(conn)
    w = li.build_features(conn, "eu", (HOUSE,), T + 10 * H, days=1)
    assert w["auctions_ended"] == 4          # 5 ended before the window
    got = {aid: (m_end, m_last, ref_new, reap) for aid, m_end, m_last, ref_new, reap in
           conn.execute("SELECT aid, m_end, m_last, ref_new, reappeared FROM lab")}
    assert got[1] == (1, 1, 1, 0)            # a new candidate, but one in the last picture too
    assert got[4][:3] == (0, 0, 0)           # its reference was not new: a reappearance
    assert got[7][0] == 1
    ev = li.relist_evidence(conn)
    refs = ev["relist_references"]
    assert refs["reference_not_new_in_that_picture"] == 1
    assert refs["of_which_no_new_candidate"] == 1
    cond = ev["conditioned_on_classifier"]["non_gear"]["sold|relist"]
    assert cond["auctions"] == 2 and cond["E+L+"]["n"] == 1 and cond["E-L-"]["n"] == 1


def test_missing_prior_picture_is_never_an_absence(conn):
    """Seen in one picture only: no prior-picture evidence (m_last NULL), its
    own state, and never the strict rule's 'absent before' (review P0-69)."""
    put(conn, 1, 10, 100, 20, T + 3 * H, T + 3 * H, T + 4 * H, "sold", "relist", 2, sold=20)
    put(conn, 2, 10, 95, 20, T + 4 * H, T + 5 * H, None, None)
    conn.commit()
    li.build_features(conn, "eu", (HOUSE,), T + 10 * H, days=1)
    m_last, has_last = conn.execute("SELECT m_last, has_last FROM lab").fetchone()
    assert m_last is None and has_last == 0
    ev = li.relist_evidence(conn)
    st = ev["conditioned_on_classifier"]["non_gear"]["sold|relist"]
    assert st["E+ no prior picture"]["n"] == 1 and st["E+L-"]["n"] == 0
    assert ev["strict_single_candidate"]["no_prior_picture_evidence"] == 1
    strict = li.totals(li.scenario(conn, {"relist": "strict"}))["all"]
    assert strict["cancelled"] == 0 and strict["terminal_sold"] == 20


def test_strict_needs_exactly_one_candidate(conn):
    put(conn, 1, 10, 100, 20, T, T + 3 * H, T + 4 * H, "sold", "relist", 2, sold=20)
    put(conn, 2, 10, 95, 20, T + 4 * H, T + 5 * H, None, None)
    put(conn, 3, 10, 99, 20, T + 4 * H, T + 5 * H, None, None)
    conn.commit()
    li.build_features(conn, "eu", (HOUSE,), T + 10 * H, days=1)
    assert conn.execute("SELECT m_end, m_last FROM lab").fetchone() == (2, 0)
    assert li.totals(li.scenario(conn, {"relist": "strict"}))["all"]["cancelled"] == 0
    mult = li.relist_evidence(conn)["multiplicity_end_x_last_of_relist_labels"]
    assert mult["non_gear"]["end:2"] == {"last:0": 1}
    conn.execute("DELETE FROM auctions WHERE auction_id = 3")
    li.build_features(conn, "eu", (HOUSE,), T + 10 * H, days=1)
    assert li.totals(li.scenario(conn, {"relist": "strict"}))["all"]["cancelled"] == 20


def test_quantity_left_is_compared_and_partials_kept_apart(conn):
    """20 listed, 12 bought while listed, 8 left: a new stack of 8 is a
    candidate, one of 20 is not; the 12 bought are evidence in every rule."""
    put(conn, 1, 10, 100, 8, T, T + 3 * H, T + 4 * H, "sold", "relist", 2, start=20, sold=20)
    put(conn, 2, 10, 95, 8, T + 4 * H, T + 5 * H, None, None)
    put(conn, 3, 10, 95, 20, T + 4 * H, T + 5 * H, None, None)
    conn.commit()
    li.build_features(conn, "eu", (HOUSE,), T + 10 * H, days=1)
    assert conn.execute("SELECT m_end, partial FROM lab").fetchone() == (1, 12)
    for name, rules in li.scenario_runs().items():
        t = li.totals(li.scenario(conn, rules))["all"]
        assert t["partial"] == 12, name
        assert t["partial"] + t["terminal_sold"] + t["cancelled"] + t["uncertain"] \
            + t["left_out"] == 20, name


def test_same_auction_id_in_another_house_is_not_mixed(conn):
    market(conn)
    # auction 5 also exists in another house, as a genuinely new stack there
    conn.execute(
        "INSERT INTO auctions (region, house_id, auction_id, item_id, unit_price,"
        " start_quantity, quantity, sold_quantity, first_seen, last_seen, ended_at, outcome)"
        " VALUES ('eu', 999, 5, 11, 100, 5, 5, 0, ?, ?, NULL, NULL)", (T + 4 * H, T + 5 * H))
    conn.commit()
    li.build_features(conn, "eu", (HOUSE,), T + 10 * H, days=1)
    ref_new, m_end = conn.execute("SELECT ref_new, m_end FROM lab WHERE aid = 4").fetchone()
    assert ref_new == 0 and m_end == 0      # house 999's auction 5 is another auction
    seller = li.seller_identity(conn, "eu")
    assert seller.get("relist_pairs_with_both_sellers", 0) == 0


def test_every_scenario_conserves_units_without_negatives(conn):
    market(conn)
    li.build_features(conn, "eu", (HOUSE,), T + 10 * H, days=1)
    base = li.scenario(conn, {})
    for name, rules in li.scenario_runs().items():
        rows = li.scenario(conn, rules)
        c = li.conservation(rows)
        assert c["not_conserved"] == 0 and c["negative_class"] == 0, name
        t = li.totals(rows)["all"]
        assert t["demand_lower"] <= t["demand_point"] <= t["demand_upper"], name
        assert t["units_total"] == li.totals(base)["all"]["units_total"], name


def test_scenarios_move_units_between_classes_only(conn):
    market(conn)
    li.build_features(conn, "eu", (HOUSE,), T + 10 * H, days=1)
    s0 = li.totals(li.scenario(conn, {}))["all"]
    off = li.totals(li.scenario(conn, {"relist": "off"}))["all"]
    new = li.totals(li.scenario(conn, {"relist": "new_reference"}))["all"]
    strict = li.totals(li.scenario(conn, {"relist": "strict"}))["all"]
    unc = li.totals(li.scenario(conn, {"relist": "strict_else_unknown"}))["all"]
    zero = li.totals(li.scenario(conn, {"unknown": "relist_zero"}))["all"]
    none = li.totals(li.scenario(conn, {"unknown": "no_terminal"}))["all"]
    assert (s0["genuine"], s0["cancelled"]) == (0, 25)
    assert (off["genuine"], off["cancelled"]) == (25, 0)
    assert (new["genuine"], new["cancelled"]) == (5, 20)    # auction 4 loses its relist
    assert (strict["genuine"], strict["cancelled"]) == (25, 0)   # 1 matched its last picture
    # uncertainty kept: neither sold nor cancelled, bounds 0 .. all units
    assert (unc["genuine"], unc["cancelled"], unc["uncertain"]) == (0, 0, 25)
    assert unc["demand_lower"] == 0 + 0 and unc["demand_upper"] == 25 + 2
    assert s0["unknown_as_sold"] == 1.0 and zero["unknown_as_sold"] == 0
    assert none["unknown_as_sold"] == 0 and none["unknown"] == 2
    assert conn.execute("SELECT cancel_signal FROM auctions WHERE auction_id = 1"
                        ).fetchone()[0] == "relist"            # source untouched


def test_s0_matches_the_production_units(conn):
    market(conn)
    li.build_features(conn, "eu", (HOUSE,), T + 10 * H, days=1)
    base = li.scenario(conn, {})
    fid = li.s0_fidelity(conn, "eu", (HOUSE,), [T + 10 * H - 86400, T + 10 * H], base)
    assert fid["items_different"] == 0


def test_label_of_follows_the_rules():
    f = {"outcome": "sold", "signal": "relist", "m_end": 1, "m_last": 1, "has_last": 1,
         "gap_ok": 1, "reappeared": 0}
    assert li.label_of(f, {}) == "cancelled"
    assert li.label_of(f, {"relist": "strict"}) == "sold"
    assert li.label_of(f, {"relist": "strict_else_unknown"}) == "uncertain"
    assert li.label_of({**f, "m_last": 0}, {"relist": "strict"}) == "cancelled"
    assert li.label_of({**f, "m_last": None, "has_last": 0}, {"relist": "strict"}) == "sold"
    assert li.label_of({**f, "m_end": 0}, {"relist": "new_reference"}) == "sold"
    assert li.label_of({**f, "reappeared": 1}, {"reappeared": "left_out"}) == \
        "left_out_reappeared"
    u = {"outcome": "unknown", "signal": "", "m_end": 2, "m_last": 0, "has_last": 1,
         "reappeared": 0}
    assert li.label_of(u, {}) == "unknown_weighted"
    assert li.label_of(u, {"unknown": "relist_zero"}) == "unknown_weight_0"
    assert li.label_of(u, {"unknown": "no_terminal"}) == "unknown_no_terminal"
    assert li.label_of({**u, "outcome": "listed"}, {}) == "still_listed"


def test_own_truth_keeps_expiry_cancellation_and_ambiguity_apart():
    base = {"unresolved": 0, "cancellation": 0, "all_units_sold": 1, "partial_sale": 0,
            "any_units_sold": 1}
    assert li.own_truth(base, False) == "all_sold"
    assert li.own_truth(base, True) == "ambiguous"
    assert li.own_truth({**base, "unresolved": 1}, False) == "unresolved"
    assert li.own_truth({**base, "all_units_sold": 0, "partial_sale": 1}, False) == \
        "partial_sale"
    none = {**base, "all_units_sold": 0, "any_units_sold": 0}
    assert li.own_truth(none, False) == "confirmed_expiry"
    assert li.own_truth({**none, "cancellation": 1}, False) == "confirmed_cancellation"
    assert li.own_truth({**base, "cancellation": 1}, False) == "cancellation_and_sale"


def test_demand_change_counts_both_directions_and_zero_moves():
    base = {"a": {"genuine": 10}, "b": {"genuine": 10}, "c": {"genuine": 0}}
    other = {"a": {"genuine": 20}, "b": {"genuine": 5}, "c": {"genuine": 3}}
    d = li.demand_change(base, other)
    assert (d["items"], d["up_10pct"], d["down_10pct"]) == (3, 1, 1)
    assert d["zero_to_positive"] == 1 and d["positive_to_zero"] == 0


def obs(**kw):
    base = dict(uid="p", source="post", item=1, variant=(1, ""), posted_at=T, weight=1.0,
                quantity=1, listing=24, sales=[(3.0, 1)], end_h=None, cancel_h=None,
                complete=True)
    base.update(kw)
    return sb.Obs(**base)


def test_own_truth_and_population_at_the_10d_vintage():
    cut = T + 60 * H
    assert li.own_truth_obs(obs()) == "all_sold"
    assert li.own_truth_obs(obs(sales=[], end_h=5.0, cancel_h=5.0)) == "confirmed_cancellation"
    assert li.own_truth_obs(obs(sales=[], end_h=24.0)) == "confirmed_expiry"
    assert li.own_truth_obs(obs(sales=[], complete=False)) == "unresolved"
    assert li.population_of(obs(), cut, T)[0] == "clean"
    # imported after the run time, or an unresolved import collision: 10D left it out
    assert li.population_of(obs(excluded="imported_after_run"), cut, T)[0] == \
        "excluded:imported_after_run"
    assert li.population_of(obs(excluded="import_collision"), cut, T)[0] == \
        "excluded:import_collision"
    assert li.population_of(obs(ambiguous=True), cut, T)[0] == "ambiguous_identity"
    assert li.population_of(None, cut, T)[0] == "not_in_10d_population"
    assert li.population_of(obs(posted_at=cut - 10 * H), cut, T)[0] == "not_mature"
    # the sale mail came 5 h before the API still showed the linked auction
    assert li.population_of(obs(), cut, T + 8 * H) == (
        "temporally_uncertain", "sale_mail_before_api_last_sighting")


def test_target_b_levels():
    cut = T + 40 * H
    lv = li.LEVELS
    assert li.target_b_level(obs(), 8, cut)[:2] == (lv[1], "evidence")
    assert li.target_b_level(obs(sales=[], end_h=24.0), 8, cut) == (lv[1], "evidence", 0.0)
    assert li.target_b_level(obs(listing=2), 8, cut)[:2] == \
        (lv[0], "contracted_duration_shorter_than_h")
    assert li.target_b_level(obs(source="api", listing=None), 8, cut)[1] == \
        "contracted_duration_unknown"
    assert li.target_b_level(obs(ambiguous=True), 8, cut)[1] == "ambiguous_identity"
    assert li.target_b_level(obs(excluded="import_collision"), 8, cut)[1] == \
        "excluded:import_collision"
    assert li.target_b_level(obs(posted_at=cut - 10 * H), 8, cut)[:2] == (lv[3], "not_mature")
    assert li.target_b_level(obs(sales=[], end_h=2.0, cancel_h=2.0), 8, cut)[1] == \
        "cancelled_before_h"
    # cancelled after h by its mail: it may have happened earlier
    assert li.target_b_level(obs(sales=[], end_h=12.0, cancel_h=12.0), 8, cut)[:2] == \
        (lv[2], "cancellation_at_its_mail_time")
    # mailed 9 h after posting: before or after 8 h is not known from the evidence
    got = li.target_b_level(obs(sales=[(9.0, 1)]), 8, cut)
    assert got[0] == lv[2] and got[1] == "mail_time_convention"
    assert li.target_b_level(obs(sales=[], complete=False), 8, cut)[:2] == (lv[3], "unresolved")
    sample = li.target_b_sample([obs(), obs(uid="q", sales=[(9.0, 1)])], cut)
    b = sample["per_horizon"][8]["unconditional_bounds"]
    assert (b["identified"], b["open"], b["lower"], b["upper"]) == (1, 1, 0.5, 1.0)
    assert sample["forecast_eligibility"]["eligible"] == 0


def test_apply_rules_writes_only_the_copy_rows_chosen_on_stored_labels(conn):
    conn.execute("INSERT INTO snapshots (region, house_id, taken_at, auctions) VALUES ('eu', ?, ?, 0)",
                 (HOUSE, T + 10 * H))
    market(conn)
    out = li.apply_rules(conn, "eu", T + 10 * H, ("relist_strict_else_unknown",
                                                  "unknown_relist_zero"))
    assert out["relist_strict_else_unknown"]["rows"] == 2
    assert out["unknown_relist_zero"]["rows"] == 1     # auction 7 only, not the relists
    rows = {aid: (o, s, q, p) for aid, o, s, q, p in conn.execute(
        "SELECT auction_id, outcome, cancel_signal, sold_quantity, p_sold FROM auctions")}
    assert rows[1][:3] == ("unknown", None, 0)
    assert rows[1][3] is None                           # weighed like any unknown
    assert rows[7][3] == 0.0
    with pytest.raises(li.LabelIntegrityError):
        li.apply_rules(conn, "eu", T + 10 * H, ("relist_strict", "relist_strict_else_unknown"))


def test_label_runs_never_change_the_7b_scenarios():
    from auction_forever import correctionimpact as ci
    names = {n for n, _f, _r in ci.RUNS + ci.SENSITIVITY_RUNS}
    assert not names & {n for n, _f, _r in li.LABEL_RUNS}
    assert all(f in li.LABEL_FLAGS or f == "reappear" for _n, fl, _r in li.LABEL_RUNS
               for f in fl)


def test_inventory_records_the_two_undercut_constants():
    inv = li.inventory()
    assert inv["undercut"]["CANCEL_UNDERCUT_online"] == 0.95
    assert "consistent_now" in inv["undercut"]


def test_seller_identity_needs_both_sides_with_full_identity(conn):
    market(conn)
    try:
        conn.execute("SELECT 1 FROM addon_sellers LIMIT 1")
    except Exception:   # noqa: BLE001 - schema without the addon tables
        pytest.skip("no addon tables in this schema")
    conn.execute("INSERT INTO addon_sellers VALUES ('eu', ?, 1, 'Jhul', ?)", (HOUSE, T))
    conn.commit()
    li.build_features(conn, "eu", (HOUSE,), T + 10 * H, days=1)
    s = li.seller_identity(conn, "eu")
    assert (s["relist_labels_with_seller"], s["relist_pairs_with_both_sellers"],
            s["relist_pairs_same_seller"]) == (1, 0, 0)
    # the reference's seller in ANOTHER house does not count
    conn.execute("INSERT INTO addon_sellers VALUES ('eu', 999, 2, 'Jhul', ?)", (T,))
    li.build_features(conn, "eu", (HOUSE,), T + 10 * H, days=1)
    assert li.seller_identity(conn, "eu")["relist_pairs_with_both_sellers"] == 0
    conn.execute("INSERT INTO addon_sellers VALUES ('eu', ?, 2, 'Jhul', ?)", (HOUSE, T))
    li.build_features(conn, "eu", (HOUSE,), T + 10 * H, days=1)
    s = li.seller_identity(conn, "eu")
    assert (s["relist_pairs_with_both_sellers"], s["relist_pairs_same_seller"]) == (1, 1)


def test_retention_safe_rebuild_keeps_days_of_unproven_completeness(conn):
    """Review P0-74: a day whose completeness is not established keeps its
    stored sums; a complete day is added up again from the corrected rows."""
    from auction_forever import kpis
    from auction_forever.history import PRUNED_BEFORE_KEY
    for t in range(T - 60 * H, T + 12 * H, H):
        conn.execute("INSERT INTO snapshots (region, house_id, taken_at, auctions)"
                     " VALUES ('eu', ?, ?, 0)", (HOUSE, t))
    market(conn)
    old_day, new_day = (T - 40 * H) // 86400, (T + 4 * H) // 86400
    conn.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)",
                 (f"{PRUNED_BEFORE_KEY}eu:{HOUSE}", str((old_day + 1) * 86400)))
    conn.commit()
    kpis.update_rollups(conn, "eu", HOUSE)
    q = "SELECT day, SUM(with_sale) FROM kpi_daily GROUP BY day"
    assert dict(conn.execute(q).fetchall()) == {old_day: 1, new_day: 1}
    conn.execute("UPDATE auctions SET outcome = 'expired', sold_quantity = 0 WHERE auction_id = 5")
    conn.execute("UPDATE auctions SET outcome = 'sold', sold_quantity = 1 WHERE auction_id = 6")
    conn.commit()
    out = li.retention_safe_rebuild(conn, "eu")
    assert out["days_by_status"]["incomplete"] == 1 and out["stored_sums_kept"] == 1
    assert dict(conn.execute(q).fetchall()) == {old_day: 1, new_day: 2}


def test_retention_runs_are_their_own_and_pair_with_full_rebuild_runs():
    names = {n for n, _f in li.RETENTION_RUNS}
    assert not names & {n for n, _f, _r in li.LABEL_RUNS}
    full = {n: f for n, f, _r in li.LABEL_RUNS}
    ret = dict(li.RETENTION_RUNS)
    for r, f in li.RETENTION_PAIRS:
        assert tuple(ret[r]) == tuple(full[f])
