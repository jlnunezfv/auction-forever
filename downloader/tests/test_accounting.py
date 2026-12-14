"""PR 9: accounting (accounting.py, docs/audit/19): every number labelled,
unknown cost never zero, transfers never wealth, auctions never sales."""

import pytest

from auction_forever import accounting as acc
from auction_forever import outcomes as oc
from auction_forever.history import HistoryDB

from test_outcomes import H, T0, mail, post, put_mail, put_post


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


def buy(db, at, qty, unit, item=2589, buy_for="flip", paper=0):
    db.conn.execute("INSERT INTO my_buys (region, bought_at, item_id, quantity, unit_price,"
                    " source, paper, buy_for) VALUES ('eu',?,?,?,?,'buy tab',?,?)",
                    (at, item, qty, unit, paper, buy_for))


def setup_sales(db):
    put_post(db, post(1, qty=10, unit=100, dep=50), ident="n.1")
    put_post(db, post(2, at=T0 + 600, qty=5, unit=300, item=5471, dep=20), ident="n.2")
    put_post(db, post(3, at=T0 + 1200, qty=4, unit=200, item=8153, dep=16), ident="n.3")
    put_mail(db, mail(1, T0 + 2 * H, "sold", qty=10, unit=100))          # 1000 gross, 50 cut
    put_mail(db, mail(2, T0 + 600 + 24 * H + 20, "expired", qty=5, item=5471))
    oc.update(db.conn, "eu", now=T0 + 200 * H)


def test_realized_counts_only_reconciled_sales(db):
    setup_sales(db)
    r = acc.report(db.conn, "eu", T0 - H, T0 + H, horizon_h=168)["realized"]["totals"]
    assert (r["sold_qty"], r["gross"], r["cut"]) == (10, 1000, 50)
    assert (r["expired_qty"], r["unresolved_qty"]) == (5, 4)    # post 3: no mail -> unresolved
    assert r["deposit_lost"] == 20 and r["deposit_returned"] == 50
    assert r["net_realized"] == 1000 - 50 - 20                  # an auction is not a sale


def test_unknown_cost_is_never_zero(db):
    setup_sales(db)
    cb = acc.report(db.conn, "eu", T0 - H, T0 + H)["cost_basis"]
    assert cb["known_cost"]["units"] == 0
    assert cb["unknown_cost"] == {"units": 10, "proceeds": 950, "realized_profit": None}


def test_purchases_before_the_sale_give_a_cost_first_in_first_out(db):
    buy(db, T0 - 5 * H, 6, 40)
    buy(db, T0 - 4 * H, 10, 60)
    buy(db, T0 + 50 * H, 10, 1)                                  # after the sale: not used
    buy(db, T0 - 6 * H, 10, 1, paper=1)                          # a paper trade: not used
    setup_sales(db)
    cb = acc.report(db.conn, "eu", T0 - H, T0 + H)["cost_basis"]
    assert cb["known_cost"] == {"units": 10, "cost": 6 * 40 + 4 * 60, "proceeds": 950,
                                "realized_profit": 950 - 480}
    assert cb["unknown_cost"]["units"] == 0
    assert cb["purchase_sections"] == {"flip": 10}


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


def test_ingpah_is_not_computable_and_proxies_are_labelled(db):
    setup_sales(db)
    rep = acc.report(db.conn, "eu", T0 - H, T0 + H)
    assert rep["ingpah"]["status"] == "not computable"
    assert rep["proxies"]["net_realized_per_observed_ah_hour"] is None
    assert rep["proxies"]["ah_time_status"].startswith("unavailable")
    assert "not INGPAH" in rep["proxies"]["label"]


def test_observed_auction_house_time_gives_a_proxy(db):
    setup_sales(db)
    ledger(db, "Jhul-", T0, "ah_open", 0, seq=1)
    ledger(db, "Jhul-", T0 + 1800, "ah_close", 0, seq=2)
    rep = acc.report(db.conn, "eu", T0 - H, T0 + H)
    assert rep["time"]["ah_open"]["observed_min"] == 30
    assert rep["proxies"]["net_realized_per_observed_ah_hour"] == 930 / 0.5


def test_negative_evidence_is_counted_by_match_class(db):
    setup_sales(db)
    ne = acc.negative_evidence(db.conn, "eu")
    assert ne["mails"]["expired"]["unique"] == 1
    assert ne["reliable_negative_mails_now"] == 1
    assert ne["mails_with_auction_id_before"] == 0


def test_repeated_posts_of_one_item_are_checked_for_independence():
    posts = []
    for item, results in ((1, [1, 1, 1]), (2, [0, 0, 0]), (3, [1, 0])):
        for n, sold in enumerate(results):
            posts.append({"item_id": item, "suffix": "", "evidence": "unique",
                          "pending_qty": 0, "sold_qty": sold})
    ind = acc.independence(posts)
    assert ind["pairs"] == 3 + 3 + 1 and ind["within_item_agreement"] == 6 / 7
    assert ind["agreement_if_independent"] == pytest.approx((4 / 8) ** 2 + (4 / 8) ** 2)


def test_an_empty_database_reports_without_failing(db):
    rep = acc.report(db.conn, "eu", 0, T0)
    assert rep["realized"]["totals"]["net_realized"] == 0
    assert rep["cost_basis"]["unknown_cost"]["units"] == 0
