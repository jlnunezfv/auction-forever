"""ECO-01a (report 46, investment accuracy / FIFO): the economic cases
T01-T29 of 46_casos_prueba.md as executable tests, on fictitious throwaway
databases built with the app's real schema (eco46_book.Book46).

Each case is run against the functions behind the screens:

* ``portfolio.load``      Results > Portfolio and the Home card,
* ``flipresults.load``    Buy > My flips,
* ``accounting.report``   the reconciled book (``cost_basis``), the base the
                          shared lot engine of ECO-01b starts from.

A test that documents what the app gets wrong today is a STRICT expected
failure (``xfail46``): its reason names the T-id and the defect, and the
suite fails as soon as the behaviour is fixed, so the marker has to be
removed in the same change (ECO-01b / ECO-01c). Tests that already pass are
normal tests. Cases whose input the app cannot record yet are listed in
``NOT_TESTABLE_YET`` and skipped with the reason.

No production code is changed by these tests; the buy / sell / pricing
recommendation algorithms are not touched.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from auction_forever import flipresults, flipsupport, ownresults
from eco46_book import (A_MKT, CUT, D, H, H_MKT, HERB, NOT_APPLICABLE, RECOVERED, T0, Book46,
                        break_even_unit, if_sold_now)

EAGLE, BEAR = "of the Eagle", "of the Bear"
GUI = Path(__file__).resolve().parents[1] / "auction_forever" / "gui"


def xfail46(tid: str, defect: str):
    """Current wrong behaviour, kept as a strict expected failure."""
    return pytest.mark.xfail(strict=True, reason=f"{tid}: {defect}")


@pytest.fixture
def book(tmp_path):
    b = Book46(tmp_path)
    yield b
    b.close()


def cost_basis(b: Book46, until: int = T0 + D) -> dict:
    return b.report(T0 - D, until, cutoff=until + D)["cost_basis"]


# -- T01 suffix: the sale consumes only the lot of its own suffix ---------------------------
def t01(b: Book46) -> None:
    b.buy("Me", H_MKT, T0, 1, 500000, EAGLE)
    b.buy("Me", H_MKT, T0, 1, 400000, BEAR)
    b.post("Me", H_MKT, T0 + H, 1, 650000, 24, 1000, EAGLE)
    b.sold("Me", T0 + 3 * H, 1, 650000, 32500, EAGLE)            # net 617,500


def test_t01_book_consumes_only_the_same_suffix_lot(book):
    t01(book)
    cb = cost_basis(book)
    f = cb["fifo_estimated"]
    assert (f["units"], f["cost"], f["proceeds_after_cut"]) == (1, 500000, 617500)
    assert f["estimated_profit"] == 117500
    assert cb["unknown_cost"]["units"] == 0


@xfail46("T01", "ECO-04: Portfolio keys sales by (item, '') and purchases by (item, suffix);"
                " the Eagle sale has no cost and realised profit is 0 (portfolio.py ~109-117)")
def test_t01_portfolio_suffix_sale(book):
    t01(book)
    pf = book.portfolio(T0 + 2 * D)
    assert pf.summary["realized"] == 117500
    assert [(i["suffix"], i["profit"]) for i in pf.items] == [(EAGLE, 117500)]


@xfail46("T01", "My flips takes the suffix from the API auction, not from the mail: a mail"
                " with no linked auction matches no suffix group and the Eagle flip stays open")
def test_t01_my_flips_suffix_sale(book):
    t01(book)
    flips = {f["suffix"]: f for f in book.my_flips(T0 + 2 * D).flips}
    assert (flips[EAGLE]["sold"], flips[EAGLE]["result"]) == (1, 117500)
    assert flips[BEAR]["sold"] == 0


# -- T02 suffix conflict between the mail and the linked API auction -------------------------
def t02(b: Book46) -> None:
    b.buy("Me", H_MKT, T0, 1, 500000, EAGLE)
    b.buy("Me", H_MKT, T0, 1, 400000, BEAR)
    b.post("Me", H_MKT, T0 + H, 1, 650000, 24, 1000, EAGLE)
    b.api_auction(77, T0 + 3 * H, 1, 650000, BEAR)
    b.sold("Me", T0 + 3 * H, 1, 650000, 32500, EAGLE, auction_id=77, house_id=1)


@xfail46("T02", "the book never compares the mail's suffix with the linked API auction's:"
                " a suffix conflict is attributed instead of left unattributed")
def test_t02_book_suffix_conflict_is_unattributed(book):
    t02(book)
    cb = cost_basis(book)
    assert cb["fifo_estimated"]["units"] == 0
    assert cb["unknown_cost"]["by_reason"] == {"suffix_conflict": 1}


@xfail46("T02", "My flips trusts the API auction's suffix over the mail: the Bear flip is"
                " closed with a +217,500 profit from the Eagle sale")
def test_t02_my_flips_suffix_conflict(book):
    t02(book)
    assert all(f["sold"] == 0 for f in book.my_flips(T0 + 2 * D).flips)


# -- T03 market isolation ------------------------------------------------------------------
def t03(b: Book46) -> None:
    b.buy("Me", H_MKT, T0, 100, 1000)
    b.post("Ally", A_MKT, T0 + H, 100, 3000, 24, 0)
    b.sold("Ally", T0 + 2 * H, 100, 300000, 15000)                # net 285,000
    b.snap("Me", H_MKT, T0 + 3 * H, 100)                          # the Horde lot is still held


def test_t03_book_keeps_the_horde_lot_out_of_an_alliance_sale(book):
    t03(book)
    cb = cost_basis(book)
    assert cb["fifo_estimated"]["units"] == 0
    assert cb["unknown_cost"] == {"units": 100, "by_reason": {"lot_of_another_character": 100},
                                  "proceeds_after_cut": 285000, "profit": None}


@xfail46("T03", "Portfolio FIFO has no market nor character: the Horde lot pays for the"
                " Alliance sale (+185,000 realised) and the held Horde units lose their cost")
def test_t03_portfolio_market_isolation(book):
    t03(book)
    pf = book.portfolio(T0 + D)
    assert pf.summary["realized"] == 0
    assert pf.holdings[0]["cost"] == 100000


@xfail46("T03", "My flips follows the mails of every market and character: the Horde flip"
                " is closed by the Alliance sale")
def test_t03_my_flips_market_isolation(book):
    t03(book)
    f = book.my_flips(T0 + D).flips[0]
    assert (f["sold"], f["status"]) == (0, "pending")


# -- T04 unknown cost is never zero --------------------------------------------------------
def t04(b: Book46) -> None:
    b.snap("Me", H_MKT, T0 - D, 90)
    b.buy("Me", H_MKT, T0, 10, 1000)
    b.post("Me", H_MKT, T0 + H, 100, 950, 24, 0)
    b.sold("Me", T0 + 2 * H, 100, 95000, 4750)                    # net 90,250


def test_t04_book_never_counts_an_unknown_cost_as_zero(book):
    t04(book)
    cb = cost_basis(book)
    assert cb["unknown_cost"]["units"] == 90 and cb["unknown_cost"]["profit"] is None
    assert cb["unknown_cost"]["proceeds_after_cut"] == 81225
    # the 10 bought units: an ESTIMATE of -975, never 90,250 - 10,000 = 80,250
    assert cb["fifo_estimated"]["estimated_profit"] == -975
    assert cb["fifo_estimated"]["label"].startswith("estimated")


@xfail46("T04", "Portfolio gives a sale with no lot a cost of 0: 'Profit made' = 80,250 from"
                " 100 units of which 90 have an unknown cost (portfolio.py fifo_costs)")
def test_t04_portfolio_unknown_cost_is_not_profit(book):
    t04(book)
    pf = book.portfolio(T0 + D)
    assert pf.summary["realized"] == 0
    assert pf.items[0]["profit"] is None


# -- T05 an "Auction won" mail is a purchase, once -----------------------------------------
def t05(b: Book46) -> None:
    linked = b.buy("Me", H_MKT, T0, 200, 25)
    for key, qty, gross, buy_id in (("w1", 300, 6000, None), ("w2", 200, 5000, linked)):
        b.c.execute(
            "INSERT INTO my_won_mails (region, character, mail_key, received_at, item_id, suffix,"
            " quantity, gross, unit_price, source_sha256, source_path, imported_at, link_state,"
            " link_reason, buy_id) VALUES ('eu','Me',?,?,10,'',?,?,?,'fixture','fixture',?,?,?,?)",
            (key, T0 + 60, qty, gross, gross // qty, T0,
             "linked" if buy_id else "unlinked", "one_purchase" if buy_id else "no_purchase",
             buy_id))
    b.c.commit()
    b.post("Me", H_MKT, T0 + H, 500, 100, 24, 0)
    b.sold("Me", T0 + 2 * H, 500, 50000, 2500)


@xfail46("T05", "an unlinked 'Auction won' mail never becomes a lot: 300 units bought for"
                " 6,000 are sold with an unknown cost")
def test_t05_won_mail_purchase_creates_a_lot_once(book):
    t05(book)
    f = cost_basis(book)["fifo_estimated"]
    assert (f["units"], f["cost"]) == (500, 6000 + 5000)          # the linked mail: no 2nd lot


# -- T06 a buyLog capture gap --------------------------------------------------------------
def test_t06_a_full_buy_log_that_starts_after_the_last_import_is_reported(book):
    book.buy("Me", H_MKT, T0, 10, 1000)
    log = [{"at": T0 + 5 * H + i, "itemID": 99, "quantity": 1, "unitPrice": 1,
            "character": "Me"} for i in range(ownresults.LOG_CAP)]
    gaps = ownresults.log_gaps(book.c, {"buyLog": log}, "eu")
    assert len(gaps) == 1 and "purchase log is full" in gaps[0] and "5.0 h" in gaps[0]


# -- T07 opening stock makes the sale mixed ------------------------------------------------
def t07(b: Book46) -> None:
    b.snap("Me", H_MKT, T0 - D, 100)
    b.buy("Me", H_MKT, T0, 100, 1000)
    b.post("Me", H_MKT, T0 + H, 100, 1000, 24, 500)
    b.sold("Me", T0 + 2 * H, 100, 100000, 5000)


@xfail46("T07", "no opening balance: the book gives the sale to the purchase although the"
                " character held 100 units of unknown cost before it (should be mixed)")
def test_t07_book_opening_stock_makes_the_sale_mixed(book):
    t07(book)
    assert cost_basis(book)["fifo_estimated"]["units"] == 0


@xfail46("T07", "My flips shows 'Sold at a loss -5,000' as realised for a sale that may be"
                " the opening stock")
def test_t07_my_flips_no_realised_loss_from_opening_stock(book):
    t07(book)
    f = book.my_flips(T0 + D).flips[0]
    assert f["status"] != "loss" and f["result"] is None


@xfail46("T07", "Portfolio realises -5,000 on a sale it cannot attribute with certainty")
def test_t07_portfolio_no_realised_loss_from_opening_stock(book):
    t07(book)
    assert book.portfolio(T0 + D).summary["realized"] == 0


# -- T08 lots grouped by intent, not by time -----------------------------------------------
@xfail46("T08", "My flips groups purchases by a 60-minute window: a flip and a buy-list"
                " purchase are merged (70 / 74,000) and one flip is split by a 3 h gap;"
                " my_buys has no intent id yet (note holds it in this fixture)")
def test_t08_lots_grouped_by_intent_not_by_time(book):
    book.buy("Me", H_MKT, T0, 50, 1000, note="flip:abc")
    book.buy("Me", H_MKT, T0 + 1800, 20, 1200, buy_for="list", note="list:xyz")
    book.buy("Me", H_MKT, T0 + 3 * H, 50, 1000, note="flip:abc")
    got = sorted((f["units"], f["cost"]) for f in book.my_flips(T0 + D).flips)
    assert got == [(20, 24000), (100, 100000)]


# -- T09 partial sale: realised only on the units sold -------------------------------------
def t09(b: Book46) -> None:
    b.buy("Me", H_MKT, T0, 100, 1000)
    b.post("Me", H_MKT, T0 + H, 100, 1579, 24, 0)
    b.sold("Me", T0 + 3 * H, 50, 78950, 3948)                     # net 75,002


def test_t09_partial_sale_realised_on_sold_units(book):
    t09(book)
    assert book.portfolio(T0 + 8 * D).summary["realized"] == 75002 - 50000
    assert cost_basis(book)["fifo_estimated"]["estimated_profit"] == 25002


@xfail46("T09", "My flips turns a stuck flip into a realised loss: result = sales - cost of"
                " ALL units = -24,998 counted in 'lost', instead of realised +25,002 and"
                " 50,000 still in stock (flipresults.classify)")
def test_t09_my_flips_stuck_is_not_a_loss(book):
    t09(book)
    fr = book.my_flips(T0 + 8 * D)
    assert fr.flips[0]["result"] == 25002
    assert fr.summary["lost"] == 0


# -- T13 another character's sale never closes my lot --------------------------------------
def t13(b: Book46, item: int = 10) -> None:
    b.buy("Me", H_MKT, T0, 10, 1000, item=item)
    b.post("Alt", H_MKT, T0 + H, 10, 1579, 24, 0, item=item)
    b.sold("Alt", T0 + 2 * H, 10, 15790, 790, item=item)         # net 15,000


def test_t13_book_other_character_sale_is_unattributed(book):
    t13(book)
    cb = cost_basis(book)
    assert cb["fifo_estimated"]["units"] == 0
    assert cb["unknown_cost"]["by_reason"] == {"lot_of_another_character": 10}
    assert cb["unknown_cost"]["proceeds_after_cut"] == 15000


@xfail46("T13", "My flips: Alt's sale closes Me's flip as 'Sold with profit +5,000'"
                " (flipresults.follow ignores the character)")
def test_t13_my_flips_other_character_sale(book):
    t13(book)
    f = book.my_flips(T0 + D).flips[0]
    assert (f["sold"], f["status"]) == (0, "pending")


@xfail46("T13", "Portfolio: Alt's sale consumes Me's lot, +5,000 realised")
def test_t13_portfolio_other_character_sale(book):
    t13(book)
    assert book.portfolio(T0 + D).summary["realized"] == 0


# -- T14 farmed units with no declaration: proceeds with unknown cost ----------------------
def test_t14_undeclared_farmed_units_are_proceeds_not_profit(book):
    book.snap("Me", H_MKT, T0, 90)
    book.post("Me", H_MKT, T0 + H, 90, 1000, 24, 0)
    book.sold("Me", T0 + 2 * H, 90, 90000, 4500)                  # net 85,500
    pf = book.portfolio(T0 + D)
    assert pf.summary["realized"] == 0
    assert [(i["sales"], i["cost"], i["profit"]) for i in pf.items] == [(85500, None, None)]
    cb = cost_basis(book)
    assert cb["unknown_cost"] == {"units": 90, "by_reason": {"no_purchase": 90},
                                  "proceeds_after_cut": 85500, "profit": None}


# -- T16 craft reagents are consumed, new farmed herbs do not inherit their cost -----------
def t16(b: Book46) -> None:
    b.buy("Me", H_MKT, T0, 50, 2000, buy_for="craft", item=HERB)
    b.snap("Me", H_MKT, T0 + 2 * D, 50, item=HERB)                # 50 herbs farmed later


@xfail46("T16", "Portfolio keeps the reagents bought to craft as open lots: 50 farmed herbs"
                " get a cost of 100,000 (F8)")
def test_t16_portfolio_reagent_lots_are_consumed(book):
    t16(book)
    h = book.portfolio(T0 + 2 * D).holdings[0]
    assert h["cost"] is None


def test_t16_book_craft_lots_never_pay_for_later_herbs(book):
    t16(book)
    book.post("Me", H_MKT, T0 + 2 * D + H, 50, 3000, 24, 0, item=HERB)
    book.sold("Me", T0 + 2 * D + 2 * H, 50, 150000, 7500, item=HERB)
    cb = cost_basis(book, until=T0 + 3 * D)
    assert cb["fifo_estimated"]["units"] == 0
    assert cb["unknown_cost"]["by_reason"] == {"craft_lots_only": 50}


# -- T17 the cut from the mail; unknown proceeds are never 0 -------------------------------
def t17(b: Book46) -> None:
    b.buy("Me", H_MKT, T0, 20, 300)
    b.post("Me", H_MKT, T0 + H, 10, 1000, 24, 0)
    b.sold("Me", T0 + 3 * H, 10, 10000, 500)                      # A: net 9,500
    b.post("Me", H_MKT, T0 + 3 * H + 60, 10, 1200, 24, 0)         # B's post: one candidate
    b.sold("Me", T0 + 4 * H, 10, None, None, net=0)               # B: gold already taken


def test_t17_book_unknown_proceeds_are_not_zero(book):
    t17(book)
    r = book.report(T0 - D, T0 + D, cutoff=T0 + 2 * D)
    f = r["cost_basis"]["fifo_estimated"]
    assert f["proceeds_after_cut"] == 9500 and f["units_proceeds_unknown"] == 10
    assert f["estimated_profit"] == 9500 - 3000                   # B is out, not net 0
    t = r["realized"]["totals"]
    assert t["proceeds_after_known_cut"] == 9500 and t["sold_units_gross_unknown"] == 10
    assert t["sold_qty"] == 20                                    # B's units are sold


@xfail46("T17", "Portfolio counts a sale with unknown proceeds as net 0: realised 3,500"
                " instead of 6,500 with 10 units of unknown proceeds")
def test_t17_portfolio_unknown_proceeds(book):
    t17(book)
    assert book.portfolio(T0 + D).summary["realized"] == 6500


# -- T18 the lost deposit comes from the post, not from the mail ---------------------------
def t18(b: Book46) -> None:
    b.buy("Me", H_MKT, T0 - H, 400, 100)
    b.post("Me", H_MKT, T0, 400, 146, 2, 430)
    b.expired("Me", T0 + 2 * H + 30, 400)                         # deposit NULL in the mail


def test_t18_book_and_my_flips_take_the_deposit_from_the_post(book):
    t18(book)
    r = book.report(T0 - D, T0 + D, cutoff=T0 + 2 * D)
    assert r["realized"]["totals"]["deposit_lost_known"] == 430
    assert [f["deposits"] for f in book.my_flips(T0 + D).flips] == [430]


@xfail46("T18", "Portfolio and the Home card read the deposit from the expiry mail, which"
                " never carries it: 'Lost deposits' 0 instead of 430 (F6)")
def test_t18_portfolio_lost_deposits(book):
    t18(book)
    pf = book.portfolio(T0 + D)
    assert pf.summary["deposits"] == 430
    assert pf.summary["cash"] == -40000 - 430


# -- T19 the deposit follows the sale attribution ------------------------------------------
def t19(b: Book46, opening: bool) -> None:
    if opening:
        b.snap("Me", H_MKT, T0 - D, 100)
    b.buy("Me", H_MKT, T0, 100, 1000)                             # P1
    b.buy("Me", H_MKT, T0 + 3 * H, 100, 1100)                     # P2
    b.post("Me", H_MKT, T0 + 4 * H, 100, 1500, 24, 500)
    b.expired("Me", T0 + 28 * H + 30, 100)


def test_t19_consistent_fifo_gives_the_deposit_to_the_oldest_position(book):
    t19(book, opening=False)
    by_at = {f["bought_at"]: f["deposits"] for f in book.my_flips(T0 + D).flips}
    assert by_at == {T0: 500, T0 + 3 * H: 0}


@xfail46("T19", "with opening stock the posted units cannot be attributed (mixed), yet My"
                " flips charges the deposit to the oldest open flip with no rule")
def test_t19_mixed_attribution_leaves_the_deposit_unattributed(book):
    t19(book, opening=True)
    assert all(f["deposits"] == 0 for f in book.my_flips(T0 + D).flips)


# -- T20 Earthroot: unsold stock is not a realised loss ------------------------------------
EARTH_UNITS, EARTH_UNIT, EARTH_DEPOSITS = 4302, 37, 8604
EARTH_COST = EARTH_UNITS * EARTH_UNIT                             # 159,174


def t20(b: Book46) -> None:
    b.buy("Me", H_MKT, T0, EARTH_UNITS, EARTH_UNIT)
    deposits = [430] * 19 + [434]                                 # 20 posts, 8,604
    for i, dep in enumerate(deposits):
        t = T0 + H + i * 3 * H
        b.post("Me", H_MKT, t, 400, 146, 2, dep)
        if i < 18:                                                # 38 expiry mails
            b.expired("Me", t + 2 * H + 30, 200)
            b.expired("Me", t + 2 * H + 31, 200)
        else:
            b.expired("Me", t + 2 * H + 30, 400)
    b.snap("Me", H_MKT, T0 + 8 * D, 300)
    b.snap("Me", H_MKT, T0 + 8 * D, 4002, location="mail")


def test_t20_earthroot_what_is_right_today(book):
    t20(book)
    now = T0 + 8 * D
    assert book.report(T0 - D, now, cutoff=now)["realized"]["totals"]["deposit_lost_known"] \
        == EARTH_DEPOSITS
    pf = book.portfolio(now)
    assert pf.summary["realized"] == 0
    assert pf.summary["cost"] == EARTH_COST                       # capital at cost, all held
    fr = book.my_flips(now)
    assert fr.flips[0]["deposits"] == EARTH_DEPOSITS


@xfail46("T20", "My flips shows Earthroot as 'Unsold (failed)' with -167,778 'lost': the"
                " capital still held counted as a realised loss (only 8,604 of deposits are)")
def test_t20_earthroot_my_flips_not_a_loss(book):
    t20(book)
    fr = book.my_flips(T0 + 8 * D)
    assert fr.summary["lost"] == -EARTH_DEPOSITS


@xfail46("T20", "Portfolio / Home show 0 lost deposits for Earthroot instead of 8,604")
def test_t20_earthroot_portfolio_lost_deposits(book):
    t20(book)
    assert book.portfolio(T0 + 8 * D).summary["deposits"] == EARTH_DEPOSITS


# -- T21 capital recovered and still in stock ----------------------------------------------
def test_t21_realised_and_capital_at_cost(book):
    book.buy("Me", H_MKT, T0, 100, 1000)
    book.post("Me", H_MKT, T0 + H, 30, 1263, 24, 0)
    book.sold("Me", T0 + 2 * H, 30, 37895, 1895)                  # net 36,000
    book.post("Me", H_MKT, T0 + 3 * H, 20, 1500, 2, 200)
    book.expired("Me", T0 + 5 * H + 30, 20)
    book.post("Me", H_MKT, T0 + 6 * H, 20, 1105, 24, 0)
    book.sold("Me", T0 + 7 * H, 20, 22105, 1105)                  # net 21,000
    book.snap("Me", H_MKT, T0 + 8 * H, 50)
    pf = book.portfolio(T0 + D)
    assert pf.summary["realized"] == 6000 + 1000
    assert pf.summary["cost"] == 50000
    # canonical break-even (oracle): (100,000 + 200 - 57,000) / (50 x 0.95) = 909.5 -> 910
    assert break_even_unit(100000, 200, 57000, 50, CUT[H_MKT]) == 910


# -- T22 listed units are capital still in stock -------------------------------------------
@xfail46("T22", "Portfolio values only units in bags / bank / mail: the 2,000 listed units"
                " (74,000 at cost) vanish from the capital at cost (F9)")
def test_t22_listed_units_count_as_capital_at_cost(book):
    book.buy("Me", H_MKT, T0, EARTH_UNITS, EARTH_UNIT)
    book.post("Me", H_MKT, T0 + D - H, 2000, 146, 24, 1000)      # still listed
    book.snap("Me", H_MKT, T0 + D, 2302)
    assert book.portfolio(T0 + D).summary["cost"] == EARTH_COST


# -- T23 a post made before the purchase never uses the new lot ----------------------------
def t23(b: Book46) -> None:
    b.snap("Me", H_MKT, T0 - D, 100)
    b.post("Me", H_MKT, T0, 100, 1000, 24, 0)
    b.buy("Me", H_MKT, T0 + H, 100, 800)
    b.sold("Me", T0 + 2 * H, 100, 100000, 5000)


def test_t23_book_lot_bought_after_the_post(book):
    t23(book)
    cb = cost_basis(book)
    assert cb["unknown_cost"]["by_reason"] == {"lot_bought_after_the_post": 100}


@xfail46("T23", "Portfolio orders by mail time: the lot bought after the post pays for the"
                " old units, +15,000 realised (F16)")
def test_t23_portfolio_post_before_purchase(book):
    t23(book)
    assert book.portfolio(T0 + D).summary["realized"] == 0


@xfail46("T23", "My flips closes the new flip with the sale of units posted before it was"
                " bought (F16)")
def test_t23_my_flips_post_before_purchase(book):
    t23(book)
    f = book.my_flips(T0 + D).flips[0]
    assert (f["sold"], f["status"]) == (0, "pending")


# -- T24 identical purchases in the same second --------------------------------------------
def test_t24_identical_buys_without_seq_are_one_row(book):
    e = {"at": T0, "itemID": 10, "quantity": 200, "unitPrice": 37, "character": "Me",
         "market": H_MKT, "source": "flip"}
    ownresults.import_broker(book.c, {"buyLog": [dict(e), dict(e)]}, "eu", now=T0 + 60)
    # what the old buyLog (no seq) allows: one lot of 200; the warning and the gold
    # ledger check of 46_casos_prueba.md need ECO-01b (NOT_TESTABLE_YET)
    assert book.c.execute("SELECT COUNT(*), SUM(quantity) FROM my_buys").fetchone() == (1, 200)


# -- T25 one realised figure across pages --------------------------------------------------
@xfail46("T25", "Portfolio, My flips and the book each run their own FIFO: the same account"
                " gives different realised profit and lost deposits on each page")
def test_t25_single_realised_figure_across_pages(book):
    t09(book)                                                     # +25,002 realised
    t13(book, item=HERB)                                          # Alt's sale: unattributed
    book.post("Me", H_MKT, T0 + 5 * H, 10, 146, 2, 40, item=HERB)
    book.expired("Me", T0 + 7 * H + 30, 10, item=HERB)            # 40 lost
    now = T0 + 8 * D
    pf, fr = book.portfolio(now), book.my_flips(now)
    flips_realised = sum(f["result"] or 0 for f in fr.flips)
    assert pf.summary["realized"] == flips_realised == 25002
    assert pf.summary["deposits"] == sum(f["deposits"] for f in fr.flips) == 40


# -- T26 an estimate is never labelled realised --------------------------------------------
@xfail46("T26", "the cards 'Profit made', 'Made in 7 days' and 'Money won / lost' still"
                " exist with labels that mix cash, estimates and capital (F17)")
def test_t26_misleading_card_labels_are_gone():
    text = "".join((GUI / f).read_text(encoding="utf-8")
                   for f in ("page_home.py", "page_portfolio.py", "page_lists.py"))
    for label in ('"Profit made"', '"Made in 7 days"', '"Money won / lost"'):
        assert label not in text, label


# -- T28 break-even and "if sold now" for Earthroot (canonical formulas) -------------------
def test_t28_break_even_earthroot():
    be = break_even_unit(EARTH_COST, EARTH_DEPOSITS, 0, EARTH_UNITS, CUT[H_MKT])
    assert be == 42                                              # 41.05 rounded up
    est = if_sold_now(EARTH_UNITS, 44, CUT[H_MKT], EARTH_COST, EARTH_DEPOSITS)
    assert est["kind"] == "estimate"
    assert est["estimated_exit_value"] == 179824
    assert est["before_lost_deposits"] == 20650
    assert est["estimated_total_result"] == 12046


def test_break_even_edge_cases():
    assert break_even_unit(None, 0, 0, 10, 0.05) is None          # cost unknown: none
    assert break_even_unit(1000, 0, 0, 0, 0.05) == NOT_APPLICABLE  # no units left
    assert break_even_unit(1000, 0, 2000, 5, 0.05) == RECOVERED   # never negative
    assert break_even_unit(0, 0, 0, 5, 0.05) == RECOVERED         # zero cost with evidence


# -- T29 I-05: evidence of a small lot does not validate a big position --------------------
def test_t29_support_is_checked_against_the_units_of_the_position():
    sales = [(T0 - i * 600, 146, 15.0) for i in range(10)]        # 150 units at the target
    scans = [T0 - i * 1800 for i in range(48)]
    small = flipsupport.evaluate(sales, scans, T0, T0, 100, 146)
    big = flipsupport.evaluate(sales, scans, T0, T0, 4100, 146)
    assert small.state == flipsupport.SUPPORTED
    assert big.state != flipsupport.SUPPORTED
    old = flipsupport.evaluate(sales, scans, T0, T0 + 7 * H, 100, 146)
    assert old.state == flipsupport.STALE                         # "Data out of date"


# -- cases the app cannot record yet -------------------------------------------------------
NOT_TESTABLE_YET = {
    "T06": "capture gaps are only warnings at import (log_gaps); no gap interval is stored,"
           " so no engine can cap a sale's confidence to mixed",
    "T10": "no planned units / max price / target per buy-list entry is linked to purchases"
           " (my_buys has no intent id), so a position's fill ratio cannot be computed",
    "T11": "the addon records no mail_out / mail_in between characters: a transfer that"
           " keeps the lot cost cannot be built",
    "T12": "my_inventory keeps only the newest picture per location (no snapshot history):"
           " an inferred transfer cannot be detected",
    "T14a": "there is no 'I farm this item' declaration (farmed_declared)",
    "T15": "no craft event (reagents consumed -> items made) is recorded",
    "T24seq": "my_buys has no seq column and there is no gold-ledger purchase check",
    "T27": "there is no per-lot ledger (sold + listed + held + in transit + consumed +"
           " unaccounted) to conserve",
}


@pytest.mark.parametrize("tid", sorted(NOT_TESTABLE_YET))
def test_not_testable_yet(tid):
    pytest.skip(f"{tid} not testable yet: {NOT_TESTABLE_YET[tid]}")


def test_flipresults_settings_used_by_these_cases():
    # the cases above assume the shipped defaults (Settings > Flipping)
    assert (flipresults.FAIL_DAYS, flipresults.GROUP_MINUTES) == (7, 60)
