"""Price Broker Forever: the decision journal after the PR 107 review.

P0-35 vendor sale and buyback attribution, P0-36 disenchant target identity,
P0-37 attempts versus confirmed dispositions and quantity continuity, P0-39
observation continuity, P1-40 the recommendation kept for every record.
Needs lupa.
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_journal_coverage import HOURS, CoverageCase  # noqa: E402

SWORD = "|cffffffff|Hitem:1234::::::::60:::::|h[Item 1234]|h|r"
WOOL = "|cffffffff|Hitem:2592::::::::60:::::|h[Item 2592]|h|r"


class AttemptCase(CoverageCase):
    def results(self):
        return [(e["r"], e["mt"]) for e in self.execs()]

    def pending(self):
        return dict(self.dj().pending.items())

    def buyback(self, link, count, price, gold=True, back=None, item_id=None):
        self.lua.execute(f'Mock.buyback[1] = {{ link = "{link}", price = {price}, count = {count} }};'
                         " BuybackItem(1)")
        if back:
            self.bag(back[0], back[1], item_id, count, link=link)
            self.bags_changed()
        if gold:
            self.gold(-price)

    def timeout(self):
        self.later(61)
        self.lua.execute('Mock.FireEvent("MERCHANT_SHOW")')


class VendorAttributionTest(AttemptCase):
    """P0-35: an attempted sale, an attributable execution and an unknown one."""

    def test_two_sales_with_the_same_expected_gold_are_both_unknown(self):
        self.select("Linen Cloth")
        self.select("Wool Cloth")
        self.vendor(0, 1, 5)                                       # 20 x 5 = 100
        self.vendor(1, 3, 25)                                      # 4 x 25 = 100
        self.gold(100)                                             # which one? FIFO is no proof
        self.gold(100)
        self.assertEqual(self.results(), [("unknown", "ledger_ambiguous")] * 2)
        self.assertEqual(self.pending(), {})

    def test_an_unrelated_gold_event_never_confirms_a_failed_sale(self):
        self.select("Wool Cloth")
        self.vendor(1, 3, 25, remove=False)                        # the sale failed: still in the bags
        self.gold(100)                                             # gold of something else, same amount
        self.assertEqual(self.execs(), [])                         # the gold alone confirms nothing
        self.timeout()
        self.assertEqual(self.results(), [("unknown", "bags_unchanged")])

    def test_another_operation_expecting_the_same_gold_makes_it_unknown(self):
        self.select("Wool Cloth")
        self.ns.Ledger.Expect(self.lua.eval('{ source = "mail", sign = 1, expected = 100 }'))
        self.vendor(1, 3, 25, gold=100)
        self.assertEqual(self.results(), [("unknown", "ledger_ambiguous")])
        rows = self.lua.globals().PriceBrokerForeverGold.chars["Tester-Testrealm"].rows
        self.assertIn(";mail;100;", rows[len(rows)])               # the ledger's own choice unchanged

    def test_gold_after_the_merchant_closed_is_unknown(self):
        self.select("Wool Cloth")
        self.vendor(1, 3, 25)
        self.lua.execute('Mock.FireEvent("MERCHANT_CLOSED")')      # the grace period is no proof
        self.gold(100)
        self.assertEqual(self.results(), [("unknown", "merchant_closed")])

    def test_a_failed_sale_is_unknown_never_confirmed(self):
        self.select("Wool Cloth")
        self.vendor(1, 3, 25, remove=False)                        # no gold, nothing left the bags
        self.timeout()
        self.assertEqual(self.results(), [("unknown", "timeout")])

    def test_gold_first_and_the_bags_later_confirms(self):
        self.select("Wool Cloth")
        self.vendor(1, 3, 25, gold=100, remove=False)              # delayed bag evidence
        self.assertEqual(self.execs(), [])
        self.take(1, 3)
        self.bags_changed()
        self.assertEqual(self.results(), [("confirmed", "ledger_exact")])

    def test_bags_after_the_window_stay_unknown(self):
        self.select("Wool Cloth")
        self.vendor(1, 3, 25, gold=100, remove=False)
        self.timeout()
        self.take(1, 3)
        self.bags_changed()
        self.assertEqual(self.results(), [("unknown", "bags_unchanged")])

    def test_a_buyback_reverses_nothing_before_its_evidence(self):
        self.select("Wool Cloth")
        self.vendor(1, 3, 25, gold=100)
        self.buyback(WOOL, 4, 100, gold=False)                     # the hook only
        self.assertEqual([e["r"] for e in self.execs()], ["confirmed"])
        self.gold(-100)                                            # gold, but the units are not back
        self.assertEqual([e["r"] for e in self.execs()], ["confirmed"])
        self.bag(1, 3, 2592, 4, link=WOOL)
        self.bags_changed()
        self.assertEqual(self.results(), [("confirmed", "ledger_exact"), ("reversed", "buyback")])

    def test_a_failed_buyback_reverses_nothing(self):
        self.select("Wool Cloth")
        self.vendor(1, 3, 25, gold=100)
        self.buyback(WOOL, 4, 100, gold=False)                     # no gold, no units: it failed
        self.timeout()
        self.assertEqual(self.results(), [("confirmed", "ledger_exact")])
        self.assertEqual(self.pending(), {})

    def test_a_successful_buyback_reverses_the_sale(self):
        self.select("Wool Cloth")
        self.vendor(1, 3, 25, gold=100)
        self.buyback(WOOL, 4, 100, back=(1, 3), item_id=2592)
        self.assertEqual(self.results(), [("confirmed", "ledger_exact"), ("reversed", "buyback")])

    def test_a_buyback_whose_units_never_came_back_makes_the_sale_unknown(self):
        self.select("Wool Cloth")
        self.vendor(1, 3, 25, gold=100)
        self.buyback(WOOL, 4, 100)                                 # gold went, units not seen back
        self.timeout()
        self.assertEqual(self.results(), [("confirmed", "ledger_exact"),
                                          ("unknown", "buyback_unconfirmed")])

    def test_variants_of_one_item_id_keep_the_buyback_ambiguous(self):
        self.bag(3, 1, 1234, 1, link=SWORD.replace("1234::", "1234::::::-17:"), name="Old Sword")
        self.refresh()
        self.select("Old Sword")
        self.vendor(2, 1, 50, gold=50)
        self.vendor(3, 1, 60, gold=60)
        self.assertEqual(self.results(), [("confirmed", "ledger_exact")] * 2)
        self.buyback(SWORD, 1, 60, back=(2, 1), item_id=1234)      # which of the two? not told
        self.assertEqual(self.results()[2:], [("unknown", "buyback_ambiguous")] * 2)
        self.assertNotIn("reversed", [e["r"] for e in self.execs()])

    def test_a_buyback_of_another_count_fits_only_its_sale(self):
        self.bag(3, 2, 2592, 3, name="Wool Cloth")
        self.refresh()
        self.select("Wool Cloth")
        self.vendor(1, 3, 25, gold=100)
        self.vendor(3, 2, 25, gold=75)
        self.buyback(WOOL, 3, 75, back=(3, 2), item_id=2592)
        reversed_ = [e["d"] for e in self.execs() if e["r"] == "reversed"]
        second = [r for r in self.records() if r["a"] == "VENDOR"][1]
        self.assertEqual(reversed_, [second["d"]])


class BuybackIdentityTest(AttemptCase):
    """P0-35b: one buyback attempt, one identity; evidence used once."""

    def sell_two_wool(self, second=4):
        self.bag(3, 2, 2592, second, name="Wool Cloth")
        self.refresh()
        self.select("Wool Cloth")
        self.vendor(1, 3, 25, gold=100)
        self.vendor(3, 2, 25, gold=25 * second)

    def test_two_buybacks_in_one_second_have_their_own_identity(self):
        self.sell_two_wool(second=3)
        self.lua.execute(f'Mock.buyback[1] = {{ link = "{WOOL}", price = 100, count = 4 }}; BuybackItem(1);'
                         f' Mock.buyback[1] = {{ link = "{WOOL}", price = 75, count = 3 }}; BuybackItem(1)')
        tokens = [k for k in self.pending() if k.startswith("B:")]
        self.assertEqual(len(tokens), 2)
        self.bag(1, 3, 2592, 4, link=WOOL)
        self.bag(3, 2, 2592, 3, link=WOOL)
        self.bags_changed()
        self.gold(-100)
        self.gold(-75)
        self.assertEqual(sorted(e["r"] for e in self.execs()),
                         ["confirmed", "confirmed", "reversed", "reversed"])

    def test_one_return_of_units_never_settles_two_buybacks(self):
        self.sell_two_wool(second=3)                              # sales of 4 and of 3
        self.lua.execute(f'Mock.buyback[1] = {{ link = "{WOOL}", price = 100, count = 4 }}; BuybackItem(1)')
        self.lua.execute(f'Mock.buyback[1] = {{ link = "{WOOL}", price = 75, count = 3 }}; BuybackItem(1)')
        self.bag(1, 3, 2592, 4, link=WOOL)                        # only the 4 came back
        self.bags_changed()
        self.gold(-100)
        self.gold(-75)                                            # its gold went, its units did not
        self.timeout()
        self.assertEqual([(e["r"], e["mt"]) for e in self.execs()[2:]],
                         [("reversed", "buyback"), ("unknown", "buyback_unconfirmed")])

    def test_two_buybacks_that_fit_the_same_sales_stay_ambiguous(self):
        self.sell_two_wool()                                      # two sales of 4
        self.lua.execute(f'Mock.buyback[1] = {{ link = "{WOOL}", price = 100, count = 4 }}; BuybackItem(1)')
        self.bag(1, 3, 2592, 4, link=WOOL)
        self.bags_changed()
        self.gold(-100)
        self.assertEqual([e["mt"] for e in self.execs()[2:]], ["buyback_ambiguous"] * 2)
        self.assertNotIn("reversed", [e["r"] for e in self.execs()])

    def test_repeated_calls_for_one_sale_reverse_it_once(self):
        self.select("Wool Cloth")
        self.vendor(1, 3, 25, gold=100)
        self.lua.execute(f'Mock.buyback[1] = {{ link = "{WOOL}", price = 100, count = 4 }};'
                         " BuybackItem(1); BuybackItem(1)")                   # a double click
        self.bag(1, 3, 2592, 4, link=WOOL)
        self.bags_changed()
        self.gold(-100)                                           # two exact candidates: ambiguous
        self.timeout()
        self.assertEqual([e["r"] for e in self.execs()].count("reversed"), 0)
        self.assertEqual(self.pending(), {})

    def test_a_stale_candidate_is_dropped_at_settlement(self):
        self.select("Wool Cloth")
        self.vendor(1, 3, 25, gold=100)
        self.lua.execute(f'Mock.buyback[1] = {{ link = "{WOOL}", price = 100, count = 4 }}; BuybackItem(1)')
        sale = self.j.sold[1]
        sale.doubted = True                                       # made unknown meanwhile
        self.bag(1, 3, 2592, 4, link=WOOL)
        self.bags_changed()
        self.gold(-100)
        self.assertNotIn("reversed", [e["r"] for e in self.execs()])

    def test_two_sales_one_bag_change_confirm_neither(self):
        # overlapping evidence: one stack left the bags, two sales claim it
        self.bag(3, 2, 2592, 3, name="Wool Cloth")
        self.refresh()
        self.select("Wool Cloth")
        self.vendor(1, 3, 25, remove=False)
        self.vendor(3, 2, 25, remove=False)
        self.take(1, 3)
        self.bags_changed()
        self.gold(100)
        self.gold(75)
        self.assertEqual(self.execs(), [])
        self.timeout()
        self.assertEqual(self.results(), [("unknown", "bags_unchanged")] * 2)

    def test_two_sales_whose_units_both_left_confirm_both(self):
        self.bag(3, 2, 2592, 3, name="Wool Cloth")
        self.refresh()
        self.select("Wool Cloth")
        self.vendor(1, 3, 25, remove=False)
        self.vendor(3, 2, 25, remove=False)
        self.take(1, 3)
        self.take(3, 2)
        self.bags_changed()
        self.gold(100)
        self.gold(75)
        self.assertEqual(self.results(), [("confirmed", "ledger_exact")] * 2)


class DisenchantDefaultTest(AttemptCase):
    def test_confirmed_disenchant_is_off_by_default(self):
        self.assertFalse(self.j.DE_CONFIRM)
        self.select("Old Sword")
        self.disenchant(2, 1)
        self.assertEqual(self.results(), [("unknown", "attribution_off")])
        self.assertIn("unvalidated", self.j.StatusLines()[2])


class DisenchantTargetTest(AttemptCase):
    """P0-36: the cast and the identity of its target are separate evidence.
    The mechanism is tested with confirmation switched on (as J-15 would);
    by default it is off (review P0-36 final)."""

    def setUp(self):
        super().setUp()
        self.j.DE_CONFIRM = True

    def test_moving_the_item_to_another_bag_never_confirms(self):
        self.select("Old Sword")
        self.disenchant(2, 1, consume=False)
        self.bag(3, 1, 1234, 1, link=SWORD)                       # moved, not destroyed
        self.take(2, 1)
        self.bags_changed()
        self.assertEqual(self.execs(), [])
        self.timeout()
        self.assertEqual(self.results(), [("unknown", "target_still_there")])

    def test_two_items_clicked_for_one_cast_are_not_attributed(self):
        self.select("Old Sword")
        self.click_target(1, 3)
        self.disenchant(2, 1)
        self.assertEqual(self.records(), [])
        self.assertEqual(self.overflow()[-1].split("|")[-1], "unsupported:DISENCHANT")

    def test_a_stale_target_is_not_attributed(self):
        self.select("Old Sword")
        self.click_target(2, 1)
        self.later(30)
        self.lua.execute('Mock.FireEvent("UNIT_SPELLCAST_SENT", "player", "", "Cast-2", 13262)')
        self.assertEqual(self.records(), [])
        self.assertTrue(self.overflow()[-1].endswith("|unsupported:DISENCHANT"))

    def test_another_targeting_spell_takes_the_clicked_item(self):
        self.select("Old Sword")
        self.click_target(2, 1)
        self.lua.execute('Mock.FireEvent("UNIT_SPELLCAST_SENT", "player", "", "Cast-3", 7411)')
        self.lua.execute('Mock.FireEvent("UNIT_SPELLCAST_SENT", "player", "", "Cast-4", 13262)')
        self.lua.execute('Mock.FireEvent("UNIT_SPELLCAST_SUCCEEDED", "player", "Cast-4", 13262)')
        self.assertEqual(self.records(), [])

    def test_success_is_confirmed_only_once_the_target_left_the_bags(self):
        self.select("Old Sword")
        self.disenchant(2, 1, consume=False)                       # bag update delayed
        self.assertEqual(self.execs(), [])
        self.take(2, 1)
        self.bags_changed()
        self.assertEqual(self.results(), [("confirmed", "spellcast")])

    def test_success_with_the_target_still_there_is_unknown(self):
        self.select("Old Sword")
        self.disenchant(2, 1, consume=False)
        self.timeout()
        self.assertEqual(self.results(), [("unknown", "target_still_there")])

    def test_repeated_success_events_confirm_once(self):
        self.select("Old Sword")
        self.disenchant(2, 1)
        for event in ("UNIT_SPELLCAST_SUCCEEDED", "UNIT_SPELLCAST_FAILED"):
            self.lua.execute(f'Mock.FireEvent("{event}", "player", "Cast-1", 13262)')
        self.bags_changed()
        self.assertEqual(self.results(), [("confirmed", "spellcast")])

    def test_a_failure_after_the_success_is_ignored(self):
        self.select("Old Sword")
        self.disenchant(2, 1, consume=False)
        self.lua.execute('Mock.FireEvent("UNIT_SPELLCAST_FAILED_QUIET", "player", "Cast-1", 13262)')
        self.take(2, 1)
        self.bags_changed()
        self.assertEqual(self.results(), [("confirmed", "spellcast")])

    def test_attribution_switched_off_keeps_a_success_unknown(self):
        self.j.DE_CONFIRM = False
        self.select("Old Sword")
        self.disenchant(2, 1)
        self.assertEqual(self.results(), [("unknown", "attribution_off")])

    def test_an_interrupted_cast_fails(self):
        self.select("Old Sword")
        self.disenchant(2, 1, result="UNIT_SPELLCAST_INTERRUPTED")
        self.assertEqual(self.results(), [("failed", "spellcast")])


class ContinuityTest(AttemptCase):
    """P0-37: an attempt never says the units were consumed."""

    def error(self):
        self.lua.execute('Mock.FireEvent("AUCTION_HOUSE_SHOW_ERROR", 3)')

    def test_a_failed_partial_post_returns_its_units_not_new_ones(self):
        self.select("Linen Cloth")
        first = self.opp(2589)["id"]
        self.post("5")
        self.error()
        self.select("Linen Cloth")                                 # still 20 in the bags
        o = self.opp(2589)
        self.assertEqual((o["parent"], o["q0"], o["q"], o["qr"], o["qa"], o["bl"]),
                         (first, "15", "20", "5", "0", "0"))
        self.post("20")
        for r in self.all_records():
            self.check_units(r)
        self.assertEqual(self.posts()[1]["qr"], "5")

    def test_a_failed_full_post_returns_every_unit(self):
        self.select("Linen Cloth")
        first = self.opp(2589)["id"]
        self.post("20")
        self.error()
        self.select("Linen Cloth")
        o = self.opp(2589)
        self.assertEqual((o["ob"], o["parent"], o["q0"], o["q"], o["qr"], o["qa"]),
                         (first, "", "0", "20", "20", "0"))

    def test_a_cancelled_confirmation_then_another_attempt_is_one_opportunity(self):
        self.mock.needsConfirmation = True
        self.select("Old Sword")
        opp = self.opp(1234)["id"]
        self.ui.SetPrice(self.ui, 25000, None, True)
        self.ui.d.postButton.Click(self.ui.d.postButton)
        self.lua.execute("StaticPopupDialogs.AUCTION_HOUSE_POST_WARNING.OnCancel()")
        self.assertEqual(self.opp(1234)["id"], opp)                # not sent: still open
        self.ui.d.postButton.Click(self.ui.d.postButton)
        self.lua.execute("StaticPopupDialogs.AUCTION_HOUSE_POST_WARNING.OnAccept()")
        a, b = self.records()
        self.assertEqual((a["o"], a["ex"], b["o"], b["ex"]), (opp, "cancelled", opp, "sent"))
        closed = self.dj().closed["Tester-Testrealm|pve_horde|1234|"].split("|")
        self.assertEqual((closed[0], closed[4], closed[5]), (opp, b["d"], "p"))

    def test_a_failed_partial_vendor_sale_returns_its_units(self):
        self.bag(3, 2, 2589, 15, name="Linen Cloth")
        self.refresh()
        self.select("Linen Cloth")
        self.vendor(3, 2, 5, remove=False)                         # nothing happened
        self.timeout()
        self.select("Linen Cloth")
        o = self.opp(2589)
        self.assertEqual((o["q0"], o["q"], o["qr"], o["qa"]), ("20", "35", "15", "0"))

    def test_a_failed_disenchant_returns_its_unit(self):
        self.select("Old Sword")
        self.disenchant(2, 1, result="UNIT_SPELLCAST_FAILED")
        self.select("Old Sword")
        o = self.opp(1234)
        self.assertEqual((o["q0"], o["q"], o["qr"], o["qa"]), ("0", "1", "1", "0"))

    def test_a_confirmed_sale_bought_back_returns_its_units(self):
        self.select("Wool Cloth")
        self.vendor(1, 3, 25, gold=100)
        self.buyback(WOOL, 4, 100, back=(1, 3), item_id=2592)
        self.select("Wool Cloth")
        o = self.opp(2592)
        self.assertEqual((o["q0"], o["q"], o["qr"], o["qa"]), ("0", "4", "4", "0"))

    def test_new_units_right_after_a_confirmed_post_are_new(self):
        self.select("Linen Cloth")
        self.post("5")
        self.lua.execute('Mock.FireEvent("AUCTION_HOUSE_AUCTION_CREATED", 777)')
        self.assertEqual(self.results(), [("confirmed", "single")])
        self.set_count(0, 1, 15)                                   # the bags show the 5 gone
        self.bags_changed()
        self.set_count(0, 1, 25)                                   # then 10 looted
        self.bags_changed()
        self.refresh()
        self.select("Linen Cloth")
        o = self.opp(2589)
        self.assertEqual((o["q0"], o["q"], o["qa"], o["qr"]), ("15", "25", "10", "0"))

    def test_confirmation_before_the_bags_refresh_is_not_new_inventory(self):
        # review P0-37b: 20 held, 5 posted, confirmed while the bags still show 20
        self.select("Linen Cloth")
        self.post("5")
        self.lua.execute('Mock.FireEvent("AUCTION_HOUSE_AUCTION_CREATED", 779)')
        self.select("Linen Cloth")                                 # successor opens at 20
        o = self.opp(2589)
        self.assertEqual((o["q0"], o["q"], o["qa"], o["qr"], o["pc"]), ("15", "20", "0", "5", "1"))
        self.set_count(0, 1, 15)                                   # the bags catch up
        self.bags_changed()
        self.refresh()
        self.select("Linen Cloth")
        o = self.opp(2589)
        self.assertEqual((o["q"], o["qa"], o["qr"], o["bl"], o["qp"]), ("15", "0", "0", "0", "0"))
        self.post("15")
        self.check_units(self.posts()[1])

    def test_loot_before_any_bag_reading_stays_unresolved_not_new(self):
        # no reading between the confirmation and 10 looted: lag and loot cannot be
        # told apart; the 5 stay qr (returned-or-lagging), only the rest is new
        self.select("Linen Cloth")
        self.post("5")
        self.lua.execute('Mock.FireEvent("AUCTION_HOUSE_AUCTION_CREATED", 780)')
        self.set_count(0, 1, 25)
        self.refresh()
        self.select("Linen Cloth")
        o = self.opp(2589)
        self.assertEqual((o["q0"], o["q"], o["qr"], o["qa"]), ("15", "25", "5", "5"))

    def test_a_confirmation_after_the_child_opened_ends_the_explanation(self):
        self.select("Linen Cloth")
        self.post("5")
        self.select("Linen Cloth")                                 # bags lag: 20 shown
        self.lua.execute('Mock.FireEvent("AUCTION_HOUSE_AUCTION_CREATED", 778)')
        self.set_count(0, 1, 15)                                   # the bags catch up
        self.refresh()
        self.select("Linen Cloth")
        o = self.opp(2589)
        self.assertEqual((o["q0"], o["q"], o["qr"], o["bl"], o["qa"]), ("15", "15", "0", "0", "0"))


class ObservationTest(AttemptCase):
    """P0-39: no holding is inferred across an unobserved interval."""

    def test_journal_off_sell_reacquire_on_then_timeout_is_unresolved(self):
        self.select("Wool Cloth")
        self.lua.globals().SlashCmdList.PRICEBROKERFOREVER("journal off")
        self.vendor(1, 3, 25, gold=100)                            # sold, not recorded
        self.bag(1, 3, 2592, 4, name="Wool Cloth")                 # bought again elsewhere
        self.lua.globals().SlashCmdList.PRICEBROKERFOREVER("journal on")
        self.close_ah()
        self.later(7 * HOURS)
        self.reopen_ah()
        (r,) = self.records()
        self.assertEqual((r["a"], r["ev"], r["em"], r["oc"]),
                         ("UNRESOLVED", "unknown", "interrupted", "interrupted"))
        self.assertEqual(int(self.dj().interruptions), 1)

    def test_changes_in_between_make_a_qualified_inference(self):
        self.select("Linen Cloth")
        self.set_count(0, 1, 12)
        self.refresh()
        self.select("Linen Cloth")
        self.set_count(0, 1, 30)
        self.refresh()
        self.select("Linen Cloth")
        self.close_ah()
        self.later(7 * HOURS)
        self.reopen_ah()
        (r,) = self.all_records()
        self.assertEqual((r["a"], r["em"], r["aq"], r["bl"], r["qa"]),
                         ("WAIT", "timeout_changed", "30", "8", "18"))

    def test_an_unchanged_count_is_a_plain_timeout(self):
        self.select("Linen Cloth")
        self.close_ah()
        self.later(7 * HOURS)
        self.reopen_ah()
        (r,) = self.records()
        self.assertEqual((r["a"], r["em"], r["oc"]), ("WAIT", "timeout", ""))

    def test_an_older_addon_in_between_interrupts_observation(self):
        self.select("Linen Cloth")
        self.lua.execute("PriceBrokerForeverDB.dj.loads = PriceBrokerForeverDB.dj.loads + 1")
        self.reload()                                              # the older one counted a load
        self.later(7 * HOURS)
        self.reopen_ah()
        (r,) = self.records()
        self.assertEqual((r["a"], r["em"]), ("UNRESOLVED", "interrupted"))
        self.assertIn("older addon", self.dj().lastInterruption)

    def test_a_plain_reload_does_not_interrupt(self):
        self.select("Linen Cloth")
        self.reload()
        self.later(7 * HOURS)
        self.reopen_ah()
        (r,) = self.records()
        self.assertEqual(r["a"], "WAIT")


class RecommendationContextTest(AttemptCase):
    """P1-40: every record that ends an opportunity carries the frozen recommendation."""

    KEPT = ("rd", "rm", "rh", "ta", "ts", "tl", "mv", "dd", "rc")

    def test_an_inferred_wait_keeps_the_recommendation_as_shown(self):
        self.select("Linen Cloth")
        shown = self.opp(2589)
        self.assertTrue(all(shown[k] for k in ("rd", "rm", "rh", "mv")), shown)
        self.ns.settings.undercutPercent = 7                       # later settings never rewrite it
        self.close_ah()
        self.later(7 * HOURS)
        self.reopen_ah()
        (r,) = self.records()
        for k in self.KEPT:
            self.assertEqual(r[k], shown[k], k)
        self.assertNotEqual(r["rh"], self.j.SettingsHash(self.ns.settings))
        if r["ts"]:
            self.assertEqual(int(r["ag"]), int(r["t"]) - int(r["ts"]))

    def test_a_vendor_sale_keeps_the_recommendation_as_shown(self):
        self.select("Wool Cloth")
        shown = self.opp(2592)
        self.vendor(1, 3, 25, gold=100)
        (r,) = self.records()
        for k in self.KEPT:
            self.assertEqual(r[k], shown[k], k)
        self.assertEqual(r["p"], "")                               # no chance estimated for it

    def test_unknown_context_stays_empty(self):
        key = "Tester-Testrealm|pve_horde|2589|"
        self.lua.execute(f'PriceBrokerForeverDB.dj.open["{key}"] = "abc:s1:o7|{self.mock.now}|0||1000"')
        self.reload()
        self.later(7 * HOURS)
        self.reopen_ah()
        (r,) = self.records()
        self.assertEqual([r[k] for k in self.KEPT], [""] * len(self.KEPT))

    def test_an_open_entry_is_still_one_string(self):
        self.select("Linen Cloth")
        text = self.dj().open["Tester-Testrealm|pve_horde|2589|"]
        self.assertIsInstance(text, str)
        self.assertLess(len(text), 400)


if __name__ == "__main__":
    unittest.main()
