"""Gear by item + suffix in Price Broker Forever (2.2.0, app section 21).

Run from the repository root:  python -m unittest discover -s addon/tests
"""

import unittest

from test_price_broker import BrokerTestCase

GEAR = "{ gpr = 10000, gref = 10000, gcap = 13000, g2 = 0.1, g8 = 0.3, g24 = 0.6, gde = 0, gst = 0 }"
CTX = "{ deposits = { [2] = 100, [8] = 400, [24] = 1200 }, vendor = 500, cut = 0.05 }"


class GearTest(BrokerTestCase):
    def setUp(self):
        super().setUp()
        self.lua.globals().ns_Data = self.ns.Data

    def plan(self, entry=GEAR, auctions="{}", ctx=CTX):
        return self.lua.eval(f"ns_Data.GearPlan({entry}, {auctions}, {ctx}, ns_Data:App())")

    def suggest_gear(self, entry=GEAR, auctions="{}", ctx=CTX, mode="smart"):
        return self.lua.eval(
            f"(function() local e = {entry}; local p, r, est, plan = ns_Data.Suggest(e, {auctions},"
            f" {{ sellWithin = 8, priceMode = '{mode}', undercutPercent = 0, respectFloor = true }},"
            f" nil, nil, nil, 1000, {ctx}); return p, r, plan, e end)()")

    def test_best_listing_time_by_expected_gold(self):
        p = self.plan()
        # 24 h: 0.6 x 9500 - 0.4 x 1200 = 5220 beats 8 h (2570) and 2 h (860)
        self.assertEqual(p.hours, 24)
        self.assertAlmostEqual(p.ev, 0.6 * 10000 * 0.95 - 0.4 * 1200)
        self.assertTrue(p.post)

    def test_follows_the_cheapest_of_the_same_suffix_within_limits(self):
        self.assertEqual(self.plan(auctions="{ { unitPrice = 9000 } }").price, 8999)
        # a dump below 80 % of the usual price is not followed
        self.assertEqual(self.plan(auctions="{ { unitPrice = 5000 } }").price, 10000)
        # dearer cheapest: up to just under it, never above the cap
        self.assertEqual(self.plan(auctions="{ { unitPrice = 12000 } }").price, 11999)
        self.assertEqual(self.plan(auctions="{ { unitPrice = 20000 } }").price, 10000)
        # your own auctions are not competition
        self.assertEqual(self.plan(auctions="{ { unitPrice = 9000, mine = true } }").price, 10000)

    def test_stepped_down_price_does_not_climb_back(self):
        e = GEAR.replace("gst = 0", "gst = 3")
        self.assertEqual(self.plan(entry=e, auctions="{ { unitPrice = 12000 } }").price, 10000)

    def test_vendor_or_disenchant_when_posting_does_not_pay(self):
        e = "{ gpr = 1000, gref = 1000, gcap = 1200, g2 = 0.02, g8 = 0.05, g24 = 0.1, gde = 900 }"
        price, reason, plan, _ = self.suggest_gear(entry=e)
        self.assertIsNone(price)
        self.assertFalse(plan.post)
        self.assertTrue(reason.startswith("Disenchant it"))
        e2 = e.replace("gde = 900", "gde = 0")
        price, reason, *_ = self.suggest_gear(entry=e2)
        self.assertTrue(reason.startswith("Sell it to a vendor"))

    def test_suggest_uses_the_gear_plan_and_its_duration(self):
        price, reason, plan, entry = self.suggest_gear(auctions="{ { unitPrice = 9500 } }")
        self.assertEqual(price, 9499)
        self.assertIn("gear:", reason)
        # PR 4 (review P1-10): the gear rate is the variant's history, no chance at a price
        self.assertIn("Chance not estimated at M(9499); this item + suffix sold 60 % within 24 h"
                      " in its history (not a chance at a price)", reason)
        self.assertEqual(entry.gearHours, 24)
        idx = self.lua.eval("function(e) return ns_Data.DurationIndex({ duration = 0, sellWithin = 8 }, e) end")(entry)
        self.assertEqual(idx, 3)

    def test_gear_chance_shown_at_the_app_price_with_its_source(self):
        e = "{ gpr = 10000, gref = 10000, gcap = 12000, g2 = 0.2, g8 = 0.4, g24 = 0.6, cs = 'variant+own' }"
        price, reason, plan, _ = self.suggest_gear(entry=e, auctions="{}")
        self.assertEqual(price, 10000)
        # also at the app's own gear price: still history, never "a chance at this price"
        self.assertIn("Chance not estimated at M(10000); this item + suffix sold 60 % within 24 h"
                      " in its history (not a chance at a price, adjusted to your own results)", reason)
        e2 = e.replace("'variant+own'", "'variant+default-timing'")
        _p, reason, *_ = self.suggest_gear(entry=e2, auctions="{}")
        self.assertIn("time to sell assumed (too little history)", reason)

    def test_gear_plan_uses_the_neutral_cut(self):
        e = self.lua.eval("{ gpr = 10000, gref = 10000, gcap = 12000, g2 = 0.5, g8 = 0.5, g24 = 0.5 }")
        plan = self.lua.eval("function(e, m) return ns_Data.GearPlan(e, {}, { market = m }, {}) end")
        # EV = 0.5 x 10000 x (1 - cut) (no deposit)
        self.assertAlmostEqual(plan(e, "pve_horde").ev, 4750)
        self.assertAlmostEqual(plan(e, "pve_neutral").ev, 4250)

    def test_undercut_mode_and_items_without_gear_fields_are_unchanged(self):
        price, reason, plan, _ = self.suggest_gear(mode="undercut", auctions="{ { unitPrice = 9500 } }")
        self.assertEqual(price, 9499)
        self.assertIsNone(plan)
        price, reason, plan, _ = self.suggest_gear(entry="{ p8 = 1000 }")
        self.assertEqual(price, 1000)
        self.assertIsNone(plan)

    def test_old_arm_of_the_ab_test_has_no_gear_plan(self):
        price, reason, plan, _ = self.suggest_gear(entry=GEAR.replace("gst = 0", "gst = 0, abOld = 1"),
                                                   auctions="{ { unitPrice = 9500 } }")
        self.assertIsNone(plan)
        self.assertEqual(price, 9499)

    def test_gear_off_in_the_app(self):
        self.lua.execute("PriceBrokerForever_AppData.gear = { on = false }")
        self.assertIsNone(self.plan())


if __name__ == "__main__":
    unittest.main()
