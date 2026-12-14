"""PR 9: accounting (accounting.py, docs/audit/19): every number labelled,
unknown cost never zero, transfers never wealth, auctions never sales."""

import pytest

from auction_forever import accounting as acc
from auction_forever import outcomes as oc
from auction_forever.history import HistoryDB

from test_outcomes import H, T0, dec, journal, mail, post, put_mail, put_post


@pytest.fixture
def db(tmp_path):
    d = HistoryDB(tmp_path / "history.db")
    yield d
    d.close()


def ledger(db, char, at, source, amount, detail=None, seq=0, balance=0):
    db.conn.execute("INSERT INTO gold_ledger (region, character, at, seq, source, amount,"
                    " balance, detail) VALUES ('eu',?,?,?,?,?,?,?)",
                    (char, at, seq, source, amount, balance, detail))


def chars(db, *names):
    for n in names:
        db.conn.execute("INSERT INTO gold_characters (region, character, name) VALUES"
                        " ('eu',?,?)", (f"{n}-", n))


def buy(db, at, qty, unit, item=2589, buy_for="flip", paper=0, char="Jhul-"):
    db.conn.execute("INSERT INTO my_buys (region, character, bought_at, item_id, quantity,"
                    " unit_price, source, paper, buy_for) VALUES ('eu',?,?,?,?,?,'buy tab',?,?)",
                    (char, at, item, qty, unit, paper, buy_for))


def setup_sales(db):
    put_post(db, post(1, qty=10, unit=100, dep=50), ident="n.1")
    put_post(db, post(2, at=T0 + 600, qty=5, unit=300, item=5471, dep=20), ident="n.2")
    put_post(db, post(3, at=T0 + 1200, qty=4, unit=200, item=8153, dep=16), ident="n.3")
    put_mail(db, mail(1, T0 + 2 * H, "sold", qty=10, unit=100))          # 1000 gross, 50 cut
    put_mail(db, mail(2, T0 + 600 + 24 * H + 20, "expired", qty=5, item=5471))
    oc.update(db.conn, "eu", now=T0 + 200 * H)


CUT = T0 + 200 * H        # one evidence cutoff for every report of a test


def rep(db, since=T0 - H, until=T0 + H, **kw):
    kw.setdefault("cutoff", CUT)
    return acc.report(db.conn, "eu", since, until, **kw)


def test_realized_counts_only_reconciled_sales(db):
    setup_sales(db)
    r = rep(db, horizon_h=168)["realized"]
    t = r["totals"]
    assert (t["sold_qty"], t["gross_known"], t["cut_known"]) == (10, 1000, 50)
    assert (t["expired_qty"], t["unresolved_qty"]) == (5, 4)    # post 3: no mail -> unresolved
    assert t["deposit_lost_known"] == 20 and t["deposit_returned"] == 50
    assert t["deposit_unresolved"] == 16                         # post 3: unknown, not zero
    assert t["ah_contribution_known"] == 1000 - 50 - 20          # an auction is not a sale
    assert r["sensitivity_to_unresolved"]["deposit_lost_range"] == [20, 36]
    assert r["fully_supported"]["contribution"] == 930


def test_unknown_cost_is_never_zero(db):
    setup_sales(db)
    cb = rep(db)["cost_basis"]
    assert cb["fifo_estimated"]["units"] == 0
    assert cb["unknown_cost"] == {"units": 10, "by_reason": {"no_purchase": 10},
                                  "proceeds_after_cut": 950, "profit": None}


def test_purchases_before_the_post_give_an_estimated_cost(db):
    buy(db, T0 - 5 * H, 6, 40)
    buy(db, T0 - 4 * H, 10, 60)
    buy(db, T0 + H, 10, 1)                                       # after the post: never these units
    buy(db, T0 - 6 * H, 10, 1, paper=1)                          # a paper trade: not used
    setup_sales(db)
    cb = rep(db)["cost_basis"]
    f = cb["fifo_estimated"]
    assert (f["units"], f["cost"], f["proceeds_after_cut"]) == (10, 6 * 40 + 4 * 60, 950)
    assert f["estimated_profit"] == 950 - 480 and "estimated" in f["label"]
    assert cb["unknown_cost"]["units"] == 0 and cb["actual_linked"]["units"] == 0
    assert cb["purchase_sections"] == {"flip": 10}


def test_a_purchase_after_the_post_never_pays_for_its_units(db):
    put_post(db, post(1, qty=5))
    buy(db, T0 + 600, 5, 10)                                     # bought after posting
    put_mail(db, mail(1, T0 + 2 * H, "sold"))
    cb = rep(db)["cost_basis"]
    assert cb["unknown_cost"]["by_reason"] == {"lot_bought_after_the_post": 5}


def test_lots_are_used_once_across_periods_and_prior_sales(db):
    # two non-overlapping periods: a lot used by the first sale is gone for the second
    buy(db, T0 - H, 5, 10)
    put_post(db, post(1, qty=5))
    put_post(db, post(2, at=T0 + 50 * H, qty=5))
    put_mail(db, mail(1, T0 + 2 * H, "sold"))
    put_mail(db, mail(2, T0 + 52 * H, "sold"))
    one = rep(db, T0 - H, T0 + 40 * H)["cost_basis"]
    two = rep(db, T0 + 40 * H, T0 + 80 * H)["cost_basis"]
    both = rep(db, T0 - H, T0 + 80 * H)["cost_basis"]
    assert one["fifo_estimated"]["units"] == 5 and two["fifo_estimated"]["units"] == 0
    assert two["unknown_cost"]["by_reason"] == {"lots_already_used": 5}
    for k in ("units", "cost"):
        assert one["fifo_estimated"][k] + two["fifo_estimated"][k] == both["fifo_estimated"][k]
    assert one["unknown_cost"]["units"] + two["unknown_cost"]["units"] == \
        both["unknown_cost"]["units"]


def test_partial_sales_use_lots_at_their_own_mail_times(db):
    buy(db, T0 - H, 4, 10)
    a, b = post(1, qty=10, dur=48), post(2, at=T0 + 600, qty=6, unit=200)
    put_post(db, a)
    put_post(db, b)
    put_mail(db, mail(1, T0 + 5 * H, "sold", qty=6))             # a, later
    put_mail(db, mail(2, T0 + 2 * H, "sold", qty=6, unit=200))   # b, first: takes the 4 units
    cb = rep(db)["cost_basis"]
    assert cb["fifo_estimated"]["units"] == 4
    assert cb["fifo_estimated"]["proceeds_after_cut"] == round((1200 - 60) / 6 * 4)


def test_other_characters_and_craft_purchases_give_no_cost(db):
    db.conn.execute("INSERT INTO my_buys (region, character, bought_at, item_id, quantity,"
                    " unit_price, source, paper, buy_for) VALUES ('eu','Helms-',?,2589,5,10,"
                    "'buy tab',0,'flip')", (T0 - H,))
    buy(db, T0 - H, 5, 10, item=5471, buy_for="craft")
    put_post(db, post(1))
    put_post(db, post(2, item=5471))
    put_mail(db, mail(1, T0 + 2 * H, "sold"))
    put_mail(db, mail(2, T0 + 2 * H, "sold", item=5471))
    cb = rep(db)["cost_basis"]
    assert cb["unknown_cost"]["by_reason"] == {"craft_lots_only": 5,
                                               "lot_of_another_character": 5}


def test_unknown_money_is_never_zero(db):
    put_post(db, post(1, dep=None))                              # deposit unknown
    put_post(db, post(2, item=5471))
    put_post(db, post(3, item=8153))
    put_mail(db, mail(1, T0 + 2 * H, "sold", no_price=True))     # gross unknown
    put_mail(db, mail(2, T0 + 2 * H, "sold", item=5471, unit=100, gross=500, cut=None))
    put_mail(db, mail(3, T0 + 3 * H, "cancelled", item=8153))
    r = rep(db)["realized"]
    t, inc = r["totals"], r["incomplete"]
    assert inc["sold_units_gross_unknown"] == 5 and inc["sold_units_cut_unknown"] == 5
    assert inc["gross_with_cut_unknown"] == 500 and inc["posts_deposit_unknown"] == 1
    assert t["gross_known"] == 500 and t["proceeds_after_known_cut"] == 0
    assert t["deposit_lost_known"] == 40                         # the cancelled post
    assert r["fully_supported"]["posts"] == 1                    # the cancellation only


def test_repeated_failed_listings_are_counted_per_item(db):
    for n in range(3):
        put_post(db, post(n + 1, at=T0 + n * 25 * H))
        put_mail(db, mail(n + 1, T0 + n * 25 * H + 24 * H + 5))
    fc = rep(db, T0 - H, T0 + 100 * H)["failures_and_concentration"]
    assert fc["items_failed_twice_or_more"] == 1 and fc["deposit_lost_on_those"] == 120
    va = rep(db, T0 - H, T0 + 100 * H)["vendor_per_attempt"]
    assert "never summed" in va["note"]


def test_transfers_between_own_characters_and_untracked_gold_are_not_wealth(db):
    chars(db, "Jhul", "Helms")
    ledger(db, "Jhul-", T0, "mail", 5000, detail="Helms", seq=1)
    ledger(db, "Helms-", T0, "mail", -5000, detail="Jhul", seq=1)
    ledger(db, "Jhul-", T0 + 1, "mail", 700, detail="Stranger", seq=2)
    ledger(db, "Jhul-", T0 + 2, "untracked", 99999, seq=3, balance=99999)
    ledger(db, "Jhul-", T0 + 3, "ah_sale", 1000, seq=4, balance=100999)
    cf = acc.cash_flow(db.conn, "eu", T0 - H, T0 + H)
    assert cf["transfers_between_own_characters"] == 0          # +5000 - 5000
    assert cf["by_source"]["transfer"]["rows"] == 2
    assert cf["net_cash_excluding_transfers_and_untracked"] == 700 + 1000
    assert cf["ah_net_cash"] == 1000


def test_ingpah_is_not_computable_and_the_agreed_proxy_comes_first(db):
    setup_sales(db)
    ledger(db, "Jhul-", T0, "login", 0, seq=1)
    ledger(db, "Jhul-", T0 + 600, "ah_buy", -300, seq=2)
    ledger(db, "Jhul-", T0 + 900, "ah_sale", 1000, seq=3)
    ledger(db, "Jhul-", T0 + 1800, "logout", 0, seq=4)
    r = rep(db)
    assert r["ingpah"]["status"] == "not computable"
    ns = r["proxies"]["north_star_proxy"]
    assert ns["value"] == pytest.approx(700 / 0.5)               # purchases included
    assert r["proxies"]["ah_contribution_per_observed_ah_hour"]["status"].startswith(
        "unavailable")
    assert "not INGPAH" in r["proxies"]["label"]
    assert r["scopes"]["inventory_snapshot"] is None


def test_observed_auction_house_time_gives_a_proxy(db):
    setup_sales(db)
    ledger(db, "Jhul-", T0, "ah_open", 0, seq=1)
    ledger(db, "Jhul-", T0 + 1800, "ah_close", 0, seq=2)
    r = rep(db)
    assert r["time"]["ah_open"]["observed_min"] == 30
    assert r["proxies"]["ah_contribution_per_observed_ah_hour"]["value"] == 930 / 0.5


def test_negative_evidence_is_counted_by_match_class(db):
    setup_sales(db)
    ne = rep(db)["negative_evidence"]
    assert ne["mails"]["expired"]["unique"] == 1
    assert ne["reliable_negative_mails"] == 1
    assert ne["sale_mails_with_an_inferred_api_id"] == 0
    assert ne["expiry_mails_by_kind"] == {"full": 1}


def test_journal_dispositions_keep_their_validation_and_skip_conflicts(db):
    from test_outcomes import dec, journal
    journal(db, [dec("i:s:1", 1, 5471, "VENDOR", 7, 30, "confirmed", 7),
                 dec("i:s:2", 2, 5471, "VENDOR", 7, 30, "confirmed", 7)])
    db.conn.execute("INSERT INTO dj_conflict (region, record_id, payload_hash, kind, raw,"
                    " found_at) VALUES ('eu','i:s:2','h','decision','x',?)", (T0,))
    jd = rep(db)["journal_dispositions"]["actions"]["VENDOR"]
    assert (jd["decisions"], jd["conflicts"], jd["vendor_gold_confirmed"]) == (2, 1, 210)
    assert jd["validation"] == "operationally_unvalidated"


def test_repeated_posts_of_one_item_are_checked_against_a_permutation_reference():
    outcomes = []
    for item, results in ((1, [1, 1, 1]), (2, [0, 0, 0]), (3, [1, 0])):
        for sold in results:
            p = post(len(outcomes) + 1, item=item)
            outcomes.append((p, {"evidence": "unique", "pending_qty": 0, "sold_qty": sold}))
    ind = acc.independence(outcomes, n=500)
    assert ind["pairs"] == 3 + 3 + 1 and ind["within_item_agreement"] == 6 / 7
    assert ind["permutation_mean"] < 6 / 7 and 0 < ind["permutation_p"] <= 1
    assert ind == acc.independence(outcomes, n=500)              # seeded: deterministic


def test_an_empty_database_reports_without_failing(db):
    r = rep(db, 0, T0)
    assert r["realized"]["totals"].get("ah_contribution_known") == 0
    assert r["cost_basis"]["unknown_cost"]["units"] == 0 and r["conservation"]["ok"]


# -- final review: P0-44b cost --------------------------------------------------------------
def test_cost_units_follow_the_outcome_horizon(db):
    buy(db, T0 - H, 10, 10)
    put_post(db, post(1, qty=10, dur=48))
    put_mail(db, mail(1, T0 + 2 * H, "sold", qty=4))
    put_mail(db, mail(2, T0 + 30 * H, "sold", qty=6))            # after the 24 h horizon
    for h, units in ((24, 4), (72, 10), (168, 10)):
        r = rep(db, horizon_h=h)
        cb = r["cost_basis"]
        assert cb["sold_units_reported"] == units == r["realized"]["totals"]["sold_qty"]
        assert cb["fifo_estimated"]["units"] + cb["unknown_cost"]["units"] == units
    # the later sale still consumed its lot: a following period sees none left
    put_post(db, post(2, at=T0 + 60 * H, qty=1))
    put_mail(db, mail(3, T0 + 62 * H, "sold", qty=1))
    later = rep(db, T0 + 59 * H, T0 + 61 * H, horizon_h=24)["cost_basis"]
    assert later["unknown_cost"]["by_reason"] == {"lots_already_used": 1}


def test_a_lot_with_no_character_is_never_another_character(db):
    buy(db, T0 - H, 5, 10, char=None)
    put_post(db, post(1))
    put_mail(db, mail(1, T0 + 2 * H, "sold"))
    cb = rep(db)["cost_basis"]
    assert cb["fifo_estimated"]["units"] == 0
    assert cb["unknown_cost"]["by_reason"] == {"lot_character_unknown": 5}
    assert cb["lot_units_without_character"] == 5


def test_the_same_name_on_another_realm_is_another_character(db):
    buy(db, T0 - H, 5, 10, char="Jhul-Outland")
    buy(db, T0 - H, 5, 20, item=5471, char="Jhul-Firemaw")
    put_post(db, post(1, realm="Firemaw"))
    put_post(db, post(2, item=5471, realm="Firemaw"))
    put_mail(db, mail(1, T0 + 2 * H, "sold"))
    put_mail(db, mail(2, T0 + 2 * H, "sold", item=5471))
    cb = rep(db)["cost_basis"]
    assert cb["fifo_estimated"]["units"] == 5 and cb["fifo_estimated"]["cost"] == 100
    assert cb["unknown_cost"]["by_reason"] == {"lot_of_another_character": 5}


def test_a_vendor_sale_never_consumes_a_clean_lot(db):
    buy(db, T0 - 3 * H, 5, 10)
    journal(db, [dec("i:s:1", 1, 2589, "VENDOR", 5, 3, "confirmed", 5, at=T0 - 2 * H)])
    put_post(db, post(1))
    put_mail(db, mail(1, T0 + 2 * H, "sold"))
    cb = rep(db)["cost_basis"]
    assert cb["fifo_estimated"]["units"] == 0
    assert cb["unknown_cost"]["by_reason"] == {"lot_possibly_used_by_vendor_sale": 5}
    assert cb["vendor_units_holding_lots"] == {"operationally_unvalidated": 5}


def test_a_conflicted_vendor_sale_holds_lots_too(db):
    buy(db, T0 - 3 * H, 5, 10)
    journal(db, [dec("i:s:1", 1, 2589, "VENDOR", 3, 3, "confirmed", 3, at=T0 - 2 * H)])
    db.conn.execute("INSERT INTO dj_conflict (region, record_id, payload_hash, kind, raw,"
                    " found_at) VALUES ('eu','i:s:1','x','decision','',?)", (T0,))
    put_post(db, post(1))
    put_mail(db, mail(1, T0 + 2 * H, "sold"))
    cb = rep(db)["cost_basis"]
    assert cb["vendor_units_holding_lots"] == {"conflicted": 3}
    assert cb["fifo_estimated"]["units"] == 2                     # only the clean units
    assert cb["unknown_cost"]["by_reason"] == {"lot_possibly_used_by_vendor_sale": 3}


def test_no_profit_from_costs_whose_proceeds_are_unknown(db):
    buy(db, T0 - H, 5, 10)
    buy(db, T0 - H, 5, 10, item=5471)
    put_post(db, post(1))
    put_post(db, post(2, item=5471))
    put_mail(db, mail(1, T0 + 2 * H, "sold", no_price=True))      # proceeds unknown
    put_mail(db, mail(2, T0 + 2 * H, "sold", item=5471))
    f = rep(db)["cost_basis"]["fifo_estimated"]
    assert f["units"] == 10 and f["units_proceeds_unknown"] == 5
    assert f["cost"] == 50 and f["cost_of_units_proceeds_unknown"] == 50
    assert f["estimated_profit"] == 475 - 50


# -- final review: P0-45b deposits ----------------------------------------------------------
def test_fully_supported_needs_every_unit_resolved(db):
    put_post(db, post(1, qty=10, dep=50, dur=48))
    put_mail(db, mail(1, T0 + 2 * H, "sold", qty=4))              # 6 units still pending
    r = rep(db, cutoff=T0 + 10 * H)["realized"]
    assert r["totals"]["pending_qty"] == 6
    assert r["fully_supported"].get("posts", 0) == 0


def test_a_contradictory_deposit_is_counted_apart_never_clipped(db):
    put_post(db, post(1, qty=5, dep=40))
    m = mail(1, T0 + 2 * H, "sold")
    put_mail(db, m)
    db.conn.execute("UPDATE my_auction_results SET deposit = 90")  # more than the post paid
    r = rep(db)["realized"]
    t = r["totals"]
    assert t["posts_deposit_contradictory"] == 1 and t["deposits_paid_contradictory"] == 40
    assert t.get("deposit_returned", 0) == 0 and t.get("deposits_paid_known", 0) == 0
    assert r["fully_supported"].get("posts", 0) == 0
    assert r["deposits"]["posts_contradictory"] == 1
    assert "conditional" in r["sensitivity_to_unresolved"]["deposit_lost_range_label"]


def test_observed_and_proportional_deposits_are_apart(db):
    put_post(db, post(1, qty=5, dep=40))
    put_post(db, post(2, item=5471, qty=5, dep=40))
    put_mail(db, mail(1, T0 + 2 * H, "sold"))
    put_mail(db, mail(2, T0 + 2 * H, "sold", item=5471))
    db.conn.execute("UPDATE my_auction_results SET deposit = 40 WHERE mail_key = 'm1'")
    d = rep(db)["realized"]["deposits"]
    assert d["returned_observed_in_mails"] == 40 and d["returned_proportional_estimate"] == 40


# -- final review: §5 times --------------------------------------------------------------
def test_event_cutoff_availability_and_computation_are_apart(db):
    put_post(db, post(1))
    put_mail(db, mail(1, T0 + 2 * H, "sold", imported=T0 + 30 * H))
    r = rep(db)
    s = r["scopes"]
    assert s["evidence_event_cutoff"] == CUT and s["evidence_available_until"] == T0 + 30 * H
    assert s["computed_at"] >= s["evidence_available_until"]
    early = rep(db, available_by=T0 + 10 * H)                      # imported later: not known yet
    assert early["realized"]["totals"]["sold_qty"] == 0
    assert r["realized"]["totals"]["sold_qty"] == 5


# -- final review: P0-48 binary sample and evidence records --------------------------------
def test_api_sample_has_only_full_observations_and_records_disagreements(db):
    from test_outcomes import auction, house_mail
    house_mail(db, 1)
    put_post(db, post(1, market="pve_horde", realm="Firemaw"))                     # not sold
    put_post(db, post(2, item=5471, qty=10, dur=48, market="pve_horde", realm="Firemaw"))
    put_mail(db, mail(1, T0 + 24 * H + 60, "expired"))
    put_mail(db, mail(2, T0 + 2 * H, "sold", item=5471, qty=4))                    # partial
    put_mail(db, mail(3, T0 + 48 * H + 60, "expired", item=5471, qty=6))
    auction(db, 100, outcome="sold")                                               # API: sold
    auction(db, 101, item=5471, qty=10, outcome="sold")
    a = rep(db, api=True)["api_link"]
    assert a["grade"] == "heuristic_unique" and a["universe_posts"] == 2
    assert a["own_outcome_vs_api_outcome"] == {"not_sold:sold": 1}
    assert a["unique_links_not_full_observations"] == {"partial": 1}
    (d,) = a["disagreements"]
    assert d["own_outcome"] == "not_sold" and d["api_link"]["api_label"] == "sold"
    assert d["mails"][0]["outcome"] == "expired" and d["api_candidates"][0]["auction_id"] == 100
