"""The wall rule for materials in Price Broker Forever (2.3.0, app section 22).

Run from the repository root:  python -m unittest discover -s addon/tests
"""

import unittest

from test_price_broker import BrokerTestCase

BOOK = ("{ { unitPrice = 100, quantity = 5 }, { unitPrice = 102, quantity = 10 },"
        " { unitPrice = 105, quantity = 400 }, { unitPrice = 120, quantity = 50 } }")


class WallTest(BrokerTestCase):
    def setUp(self):
        super().setUp()
        self.lua.globals().ns_Data = self.ns.Data

    def suggest(self, entry, auctions=BOOK, ctx="{ commodity = true, qty = 20 }", mode="smart"):
        return self.lua.eval(
            f"(function() local e = {entry}; local p, r = ns_Data.Suggest(e, {auctions},"
            f" {{ sellWithin = 8, priceMode = '{mode}', undercutPercent = 0, respectFloor = false }},"
            f" nil, nil, nil, 1000, {ctx}); return p, r, e end)()")

    def test_under_the_wall_when_few_units_before_it(self):
        # 15 units before the wall, a day sells 100 (guard 25 units)
        price, reason, e = self.suggest("{ p8 = 90, d24 = 100, p75 = 110 }")
        self.assertEqual(price, 104)
        self.assertIn("just under the wall", reason)
        # 15 + 20 units at 4.17 an hour = 8.4 h x 1.5 -> 24 h
        self.assertEqual(e.wallHours, 24)

    def test_cheapest_when_too_many_units_before_the_wall(self):
        price, reason, _ = self.suggest("{ p8 = 90, d24 = 40, p75 = 110 }")
        self.assertEqual(price, 99)

    def test_capped_at_p75(self):
        price, reason, _ = self.suggest("{ p8 = 90, d24 = 100, p75 = 103 }")
        self.assertEqual(price, 102)
        self.assertIn("capped at the P75", reason)

    def test_only_commodities_in_smart_mode(self):
        self.assertEqual(self.suggest("{ p8 = 90, d24 = 100, p75 = 110 }", ctx="nil")[0], 99)
        self.assertEqual(self.suggest("{ p8 = 90, d24 = 100, p75 = 110 }", mode="undercut")[0], 99)
        self.assertEqual(self.suggest("{ p8 = 90, d24 = 100, p75 = 110 }",
                                      ctx="{ commodity = false, qty = 1 }")[0], 99)

    def test_batch_warning_and_rule_off(self):
        _, reason, _ = self.suggest("{ p8 = 90, d24 = 10, vel = 0.2, p75 = 110 }",
                                    ctx="{ commodity = true, qty = 50 }")
        self.assertIn("post fewer", reason)
        self.lua.execute("PriceBrokerForever_AppData.wall = { on = false }")
        self.assertEqual(self.suggest("{ p8 = 90, d24 = 100, p75 = 110 }")[0], 99)

    def test_old_arm_of_the_ab_test_keeps_the_old_rule(self):
        self.assertEqual(self.suggest("{ p8 = 90, d24 = 100, p75 = 110, abOld = 1 }")[0], 99)


if __name__ == "__main__":
    unittest.main()
