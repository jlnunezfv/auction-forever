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


def test_scenarios_move_units_between_classes_only(conn):
    market(conn)
    li.build_features(conn, "eu", (HOUSE,), T + 10 * H, days=1)
    s0 = li.totals(li.scenario(conn, {}))["all"]
    off = li.totals(li.scenario(conn, {"relist": "off"}))["all"]
    new = li.totals(li.scenario(conn, {"relist": "new_reference"}))["all"]
    strict = li.totals(li.scenario(conn, {"relist": "strict"}))["all"]
    checked = li.totals(li.scenario(conn, {"unknown": "relist_checked"}))["all"]
    unknown = li.totals(li.scenario(conn, {"unknown": "left_unknown"}))["all"]
    assert (s0["genuine"], s0["cancelled"]) == (0, 25)
    assert (off["genuine"], off["cancelled"]) == (25, 0)
    assert (new["genuine"], new["cancelled"]) == (5, 20)    # auction 4 loses its relist
    assert (strict["genuine"], strict["cancelled"]) == (25, 0)   # 1 matched its last picture
    assert s0["unknown_as_sold"] == 1.0 and checked["unknown_as_sold"] == 0
    assert unknown["unknown_as_sold"] == 0 and unknown["unknown"] == 2
    for t in (off, new, strict):              # units are moved, never created
        assert t["genuine"] + t["cancelled"] == s0["genuine"] + s0["cancelled"]
    conn.execute("SELECT COUNT(*) FROM auctions").fetchone()   # source untouched
    assert conn.execute("SELECT cancel_signal FROM auctions WHERE auction_id = 1"
                        ).fetchone()[0] == "relist"


def test_label_of_follows_the_rules():
    f = {"outcome": "sold", "signal": "relist", "m_end": 1, "m_last": 1, "reappeared": 0}
    assert li.label_of(f, {}) == "cancelled"
    assert li.label_of(f, {"relist": "strict"}) == "sold"
    assert li.label_of({**f, "m_last": 0}, {"relist": "strict"}) == "cancelled"
    assert li.label_of({**f, "m_end": 0}, {"relist": "new_reference"}) == "sold"
    assert li.label_of({**f, "reappeared": 1}, {"reappeared": "left_out"}) == \
        "left_out_reappeared"
    u = {"outcome": "unknown", "signal": "", "m_end": 2, "m_last": 0, "reappeared": 0}
    assert li.label_of(u, {}) == "unknown_weighted"
    assert li.label_of(u, {"unknown": "relist_checked"}) == "unknown_weight_0"
    assert li.label_of({**u, "outcome": "listed"}, {}) == "still_listed"


def test_own_truth_keeps_ambiguity_apart():
    base = {"unresolved": 0, "cancellation": 0, "all_units_sold": 1, "partial_sale": 0}
    assert li.own_truth(base, False) == "all_sold"
    assert li.own_truth(base, True) == "ambiguous"
    assert li.own_truth({**base, "unresolved": 1}, False) == "unresolved"
    assert li.own_truth({**base, "all_units_sold": 0, "partial_sale": 1}, False) == \
        "partial_sale"
    assert li.own_truth({**base, "all_units_sold": 0}, False) == "none_sold"


def test_demand_change_counts_both_directions():
    base = {"a": {"genuine": 10, "unknown_as_sold": 0}, "b": {"genuine": 10,
                                                             "unknown_as_sold": 0}}
    other = {"a": {"genuine": 20, "unknown_as_sold": 0}, "b": {"genuine": 5,
                                                              "unknown_as_sold": 0}}
    d = li.demand_change(base, other)
    assert (d["items"], d["up_10pct"], d["down_10pct"]) == (2, 1, 1)


def obs(**kw):
    base = dict(uid="p", source="post", item=1, variant=(1, ""), posted_at=T, weight=1.0,
                quantity=1, listing=24, sales=[(3.0, 1)], end_h=None, cancel_h=None,
                complete=True)
    base.update(kw)
    return sb.Obs(**base)


def test_target_b_candidate_reasons():
    cut = T + 40 * H
    assert li.target_b_candidate(obs(), 8, cut) == "eligible"
    assert li.target_b_candidate(obs(listing=2), 8, cut) == "contracted_duration_shorter_than_h"
    assert li.target_b_candidate(obs(source="api", listing=None), 8, cut) == \
        "contracted_duration_unknown"
    assert li.target_b_candidate(obs(ambiguous=True), 8, cut) == "ambiguous_identity"
    assert li.target_b_candidate(obs(excluded="import_collision"), 8, cut) == \
        "excluded:import_collision"
    assert li.target_b_candidate(obs(posted_at=cut - 10 * H), 8, cut) == "not_mature"
    assert li.target_b_candidate(obs(sales=[], end_h=2.0, cancel_h=2.0), 8, cut) == \
        "cancelled_before_h"
    assert li.target_b_candidate(obs(sales=[(9.0, 1)]), 8, cut, lag=2.0) == \
        "sale_timing_undetermined"
    assert li.target_b_candidate(obs(sales=[], complete=False), 8, cut) == "unresolved"


def test_inventory_records_the_two_undercut_constants():
    inv = li.inventory()
    assert inv["undercut"]["CANCEL_UNDERCUT_online"] == 0.95
    assert "consistent_now" in inv["undercut"]
