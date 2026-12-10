"""Tests for the crafting cost floor of Price Broker Forever (CraftCost.lua).
Needs `pip install lupa`."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_price_broker import APP_DATA, BrokerTestCase  # noqa: E402

FLOOR = """
PriceBrokerForever_AppData.craftFloor = {
  settings = { enabled = true, recorded = true, current = true, recordDays = 30, buyDays = 30,
               margin = 0, deposit = true, wait = true, cut = 0.05 },
  markets = { pve_horde = { items = { [2568] = 2000 }, mats = { [2996] = 900, [2320] = 50 } } },
}
"""

RECIPES = """
PriceBrokerForeverDB.recipes = {
  [2385] = { profession = "Tailoring", item = 2568, min = 1, max = 1,
             reagents = { { 2996, 2 }, { 2320, 1 } } },
}
PriceBrokerForeverDB.vendorPrices = { [2320] = { price = 10, stack = 1 } }
"""


class CraftCostTest(BrokerTestCase):
    app_data = APP_DATA + FLOOR

    def setUp(self):
        super().setUp()
        self.lua.execute(RECIPES)
        self.cc = self.ns.CraftCost
        self.lua.globals().ns_Data = self.ns.Data
        self.lua.globals().ns_CC = self.cc

    def craft(self, item=2568, quantity=1):
        self.lua.execute(f'Mock.FireEvent("TRADE_SKILL_ITEM_CRAFTED_RESULT",'
                         f' {{ itemID = {item}, quantity = {quantity} }})')

    def test_records_craft_at_market_prices_without_purchases(self):
        self.craft()
        rec = self.lua.globals().PriceBrokerForeverDB.craftCosts[2568][1]
        # 2 x 900 (app material price) + 1 x 50 (app beats the vendor price)
        self.assertEqual(rec.cost, 1850)
        self.assertEqual(rec.units, 1)
        self.assertEqual(rec.recipe, 2385)

    def test_paid_price_wins_and_old_purchases_do_not_count(self):
        self.lua.execute("""
            PriceBrokerForeverDB.buyLog = {
              { at = Mock.now - 3600, itemID = 2996, quantity = 4, unitPrice = 700 },
              { at = Mock.now - 3600, itemID = 2996, quantity = 1, unitPrice = 1200 },
              { at = Mock.now - 40 * 86400, itemID = 2320, quantity = 5, unitPrice = 999 },
            }""")
        self.craft()
        rec = self.lua.globals().PriceBrokerForeverDB.craftCosts[2568][1]
        self.assertEqual(rec.cost, 2 * 800 + 50)

    def test_multicraft_splits_the_cost(self):
        self.craft(quantity=2)
        rec = self.lua.globals().PriceBrokerForeverDB.craftCosts[2568][1]
        self.assertEqual(rec.cost, 925)
        self.assertEqual(rec.units, 2)

    def test_vendor_price_when_app_has_none_and_unknown_reagent_skips(self):
        self.lua.execute("PriceBrokerForever_AppData.craftFloor.markets.pve_horde.mats[2320] = nil")
        self.craft()
        self.assertEqual(self.lua.globals().PriceBrokerForeverDB.craftCosts[2568][1].cost, 1810)
        self.lua.execute("PriceBrokerForever_AppData.craftFloor.markets.pve_horde.mats[2996] = nil")
        self.craft()
        self.assertEqual(len(self.lua.globals().PriceBrokerForeverDB.craftCosts[2568]), 1)
        self.assertIn("1 without a cost", self.cc.Report())

    def test_floor_uses_recorded_average_then_today(self):
        floor = self.cc.Floor(2568, 100)
        # nothing recorded: today's cost 2000 -> (2000 + 100) / 0.95
        self.assertEqual(floor.source, "current")
        self.assertEqual(floor.price, 2211)
        self.craft()
        self.lua.execute("Mock.now = Mock.now + 60")
        self.lua.execute("PriceBrokerForever_AppData.craftFloor.markets.pve_horde.mats[2996] = 1100")
        self.craft()
        floor = self.cc.Floor(2568, 0)
        self.assertEqual(floor.source, "recorded")
        self.assertEqual(floor.cost, (1850 + 2250) / 2)
        self.assertEqual(floor.price, 2158)   # ceil(2050 / 0.95)
        # older than recordDays: back to today's cost
        self.lua.execute("Mock.now = Mock.now + 31 * 86400")
        self.assertEqual(self.cc.Floor(2568, 0).source, "current")

    def test_margin_deposit_and_switches(self):
        self.lua.execute("""local s = PriceBrokerForever_AppData.craftFloor.settings
            s.margin = 0.10; s.deposit = false""")
        self.assertEqual(self.cc.Floor(2568, 500).price, 2316)   # ceil(2200 / 0.95)
        self.lua.execute("PriceBrokerForever_AppData.craftFloor.settings.current = false")
        self.assertIsNone(self.cc.Floor(2568, 0))
        self.lua.execute("PriceBrokerForever_AppData.craftFloor.settings.current = true;"
                         " PriceBrokerForeverDB.settings.craftFloor = false")
        self.assertIsNone(self.cc.Floor(2568, 0))
        self.lua.execute("PriceBrokerForeverDB.settings.craftFloor = true;"
                         " PriceBrokerForever_AppData.craftFloor.settings.enabled = false")
        self.assertIsNone(self.cc.Floor(2568, 0))

    def suggest_with(self, craft, auctions="{}", **settings):
        s = {"sellWithin": 8, "priceMode": "smart", "undercutPercent": 0, "respectFloor": True}
        s.update(settings)
        fields = ", ".join(f"{k} = {self.lua_value(v)}" for k, v in s.items())
        price, reason, *_ = self.lua.eval(
            f"(function() return ns_Data.Suggest({{ p8 = 1000, p50 = 1000 }}, {auctions},"
            f" {{ {fields} }}, nil, nil, {craft}) end)()")
        return price, reason

    def test_suggest_raised_to_the_crafting_floor(self):
        price, reason = self.suggest_with("{ price = 1500, source = 'recorded', wait = true }")
        self.assertEqual(price, 1500)
        self.assertIn("crafting cost", reason)
        self.assertIn("cost when you crafted it", reason)

    def test_suggest_waits_when_floor_is_above_the_cheapest(self):
        auctions = "{ { unitPrice = 1200, quantity = 1 } }"
        price, reason = self.suggest_with("{ price = 1500, source = 'current', wait = true }",
                                          auctions)
        self.assertIsNone(price)
        self.assertTrue(reason.startswith("Wait: your crafting cost"))
        price, _ = self.suggest_with("{ price = 1500, source = 'current', wait = false }",
                                     auctions)
        self.assertEqual(price, 1500)

    def test_suggest_unchanged_when_price_is_above_the_floor(self):
        price, reason = self.suggest_with("{ price = 500, source = 'current', wait = true }")
        self.assertEqual(price, 1000)
        self.assertNotIn("crafting", reason)

    def card_rows(self, craft, floor=800):
        blocks = self.ns.UI.SellBlocks(self.lua.eval(f"{{ p8 = 1000, floor = {floor}, max = 1500 }}"),
                                       self.lua.eval("{ sellWithin = 8 }"), "pve_horde", 8, 0,
                                       self.lua.eval(craft) if craft else None)
        grid = next(blocks[i] for i in range(1, len(blocks) + 1) if blocks[i].kind == "grid")
        return [(grid.rows[i].label, grid.rows[i].value, grid.rows[i].color)
                for i in range(1, len(grid.rows) + 1)]

    def test_card_shows_craft_cost_and_break_even(self):
        rows = self.card_rows("{ price = 2158, cost = 2050, source = 'recorded' }")
        self.assertEqual(rows[0], ("Floor (your craft cost)", "M(2158)", "orange"))
        self.assertEqual(rows[1][0], "Max (rarely sells above)")
        self.assertEqual(rows[2], ("Craft cost (when crafted)", "M(2050)", "yellow"))
        self.assertEqual(rows[3], ("Break-even (+ AH costs)", "M(2158)", "yellow"))
        # the app's floor is higher: it stays, the craft lines are still shown
        rows = self.card_rows("{ price = 700, cost = 600.4, source = 'current' }", floor=800)
        self.assertEqual(rows[0], ("Floor (lowest worth posting)", "M(800)", None))
        self.assertEqual(rows[2][:2], ("Craft cost (today's mats)", "M(600)"))
        # not a craft: only floor and max
        self.assertEqual([r[0] for r in self.card_rows(None)],
                         ["Floor (lowest worth posting)", "Max (rarely sells above)"])

    def test_load_message_mentions_the_floor(self):
        self.lua.execute('SlashCmdList.PRICEBROKERFOREVER("")')
        printed = "\n".join(self.mock.printed.values())
        self.assertIn("Crafting floor: on (cost when crafted, else today's material cost,"
                      " + AH cut and deposit)", printed)
        self.assertIn("today's cost of 1 item(s) from the app", printed)

    def test_slash_command_switches_it_off(self):
        self.lua.execute('SlashCmdList.PRICEBROKERFOREVER("craftfloor off")')
        self.assertFalse(self.lua.globals().PriceBrokerForeverDB.settings.craftFloor)
        self.assertIn("Crafting floor: off", list(self.mock.printed.values())[-1])


if __name__ == "__main__":
    unittest.main()
