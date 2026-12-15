"""Tests for the recipe and vendor price recorder of Price Broker Forever
(Crafting.lua). Needs `pip install lupa`."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_price_broker import BrokerTestCase  # noqa: E402

GAME = """
Mock.itemInfo = {
  [2996] = { "Bolt of Linen Cloth", 1, 10, 7, 5, 40, 0, "" },
  [2589] = { "Linen Cloth", 1, 5, 7, 5, 13, 0, "" },
  [2320] = { "Coarse Thread", 1, 5, 7, 5, 2, 0, "" },
  [2568] = { "Brown Linen Vest", 2, 10, 4, 1, 15, 2, "INVTYPE_CHEST" },
}
Mock.loadRequests = {}
function GetItemInfo(id)
  local i = Mock.itemInfo[id]
  if not i then return nil end
  return i[1], "link", i[2], i[3], 1, "c", "s", 20, i[8], 1, i[6], i[4], i[5], i[7]
end
C_Item.RequestLoadItemDataByID = function(id) table.insert(Mock.loadRequests, id) end
Mock.ready = true
Mock.linked = false
Mock.recipes = {
  [2963] = { info = { name = "Bolt of Linen Cloth", learned = true, categoryID = 1 },
             schematic = { outputItemID = 2996, quantityMin = 1, quantityMax = 1,
               reagentSlotSchematics = { { reagentType = 1, quantityRequired = 2, reagents = { { itemID = 2589 } } } } } },
  [2385] = { info = { name = "Brown Linen Vest", learned = false, categoryID = 2 },
             schematic = { outputItemID = 2568, quantityMin = 1, quantityMax = 1,
               reagentSlotSchematics = {
                 { reagentType = 1, quantityRequired = 1, reagents = { { itemID = 2996 } } },
                 { reagentType = 1, quantityRequired = 1, reagents = { { itemID = 2320 } } },
                 { reagentType = 0, quantityRequired = 1, reagents = { { itemID = 9999 } } } } } },
  [7418] = { info = { name = "Enchant Bracer - Minor Health", learned = true, categoryID = 3 },
             schematic = { quantityMin = 1, quantityMax = 1,
               reagentSlotSchematics = { { reagentType = 1, quantityRequired = 1, reagents = { { itemID = 10940 } } } } } },
}
C_TradeSkillUI = {
  IsTradeSkillReady = function() return Mock.ready end,
  IsDataSourceChanging = function() return false end,
  IsTradeSkillLinked = function() return Mock.linked end,
  GetBaseProfessionInfo = function() return { professionName = "Tailoring", professionID = 197, skillLevel = 50, maxSkillLevel = 75 } end,
  GetAllRecipeIDs = function() local ids = {} for id in pairs(Mock.recipes) do ids[#ids + 1] = id end table.sort(ids) return ids end,
  GetRecipeInfo = function(id) return Mock.recipes[id].info end,
  GetRecipeSchematic = function(id) return Mock.recipes[id].schematic end,
  GetCategoryInfo = function(id) return { name = ({ "Materials", "Armor", "Enchant" })[id] } end,
}
Mock.merchant = {
  { itemID = 2320, price = 10, stack = 1, available = -1 },
  { itemID = 2678, price = 40, stack = 5, available = -1 },
  { itemID = 3000, price = 500, stack = 1, available = 3 },
  { itemID = 3001, price = 0, stack = 1, available = -1, extended = true },
}
function GetMerchantNumItems() return #Mock.merchant end
function GetMerchantItemID(i) return Mock.merchant[i].itemID end
function GetMerchantItemInfo(i)
  local m = Mock.merchant[i]
  return "n", 1, m.price, m.stack, m.available, true, true, m.extended or false
end
"""


class CraftingTest(BrokerTestCase):
    def setUp(self):
        super().setUp()
        self.lua.execute(GAME)

    def db(self):
        return self.lua.globals().PriceBrokerForeverDB

    def open_profession(self):
        self.lua.execute('Mock.FireEvent("TRADE_SKILL_SHOW"); Mock.FireEvent("TRADE_SKILL_LIST_UPDATE");'
                         ' Mock.RunTimers()')

    def test_toc_lists_crafting_and_version(self):
        text = (Path(__file__).resolve().parents[1] / "PriceBrokerForever"
                / "PriceBrokerForever.toc").read_text()
        self.assertIn("Crafting.lua", text)
        self.assertIn("## Version: 2.10.1", text)

    def test_load_message_reports_crafting(self):
        self.lua.execute('SlashCmdList.PRICEBROKERFOREVER("")')
        printed = list(self.mock.printed.values())
        self.assertTrue(any("Crafting: no recipe recorded yet" in p for p in printed), printed)

    def test_records_every_recipe_with_reagents(self):
        self.open_profession()
        recipes = self.db().recipes
        bolt = recipes[2963]
        self.assertEqual(bolt.profession, "Tailoring")
        self.assertEqual(bolt.professionID, 197)
        self.assertEqual(bolt.item, 2996)
        self.assertEqual(bolt.category, "Materials")
        self.assertEqual((bolt.reagents[1][1], bolt.reagents[1][2]), (2589, 2))
        vest = recipes[2385]
        # the optional (modifying) reagent is left out
        self.assertEqual(len(vest.reagents), 2)
        self.assertIsNone(recipes[7418].item)  # an enchantment makes no item
        known = self.db().known["Tester-Testrealm"]["Tailoring"]
        self.assertTrue(known.recipes[2963])
        self.assertIsNone(known.recipes[2385])
        self.assertEqual(known.rank, 50)
        self.assertTrue(any("Tailoring: 3 recipes recorded" in p for p in self.mock.printed.values()))

    def test_item_details_and_pending_items(self):
        self.open_profession()
        items = self.db()["items"]
        vest = items[2568]
        self.assertEqual((vest.quality, vest.level, vest.classID, vest.sellPrice, vest.bind),
                         (2, 10, 4, 15, 2))
        self.assertEqual(vest.equipLoc, "INVTYPE_CHEST")
        self.assertIsNone(items[10940])
        self.assertIn(10940, list(self.mock.loadRequests.values()))
        self.lua.execute('Mock.itemInfo[10940] = { "Strange Dust", 1, 10, 7, 12, 25, 0, "" };'
                         ' Mock.FireEvent("GET_ITEM_INFO_RECEIVED", 10940, true)')
        self.assertEqual(self.db()["items"][10940].name, "Strange Dust")

    def test_not_ready_and_linked_professions(self):
        self.lua.execute("Mock.ready = false")
        self.open_profession()
        self.assertIsNone(self.db().recipes[2963])
        self.lua.execute("Mock.ready = true; Mock.linked = true")
        self.open_profession()
        self.assertIsNotNone(self.db().recipes[2963])  # recipes are kept
        self.assertIsNone(self.db().known["Tester-Testrealm"])  # but not as learned

    def test_profession_read_once_per_session(self):
        scans = lambda: sum("recipes recorded for the app" in p  # noqa: E731
                            for p in self.mock.printed.values())
        self.open_profession()
        self.assertEqual(scans(), 1)
        self.assertTrue(self.ns.Crafting.ScannedThisSession("Tailoring"))
        seen = self.db().recipes[2963].seenAt
        self.lua.execute("Mock.now = Mock.now + 600")
        self.lua.execute('Mock.FireEvent("TRADE_SKILL_CLOSE")')
        self.open_profession()  # same profession, same character, same session
        self.assertEqual(scans(), 1)
        self.assertEqual(self.db().recipes[2963].seenAt, seen)
        # another character of the account reads it once more
        self.lua.execute('Mock.realm = "Otherrealm"')
        self.assertFalse(self.ns.Crafting.ScannedThisSession("Tailoring"))
        self.open_profession()
        self.assertEqual(scans(), 2)
        self.open_profession()
        self.assertEqual(scans(), 2)
        # /pbf crafting reads the open profession again on demand
        self.lua.execute('SlashCmdList.PRICEBROKERFOREVER("crafting")')
        self.assertEqual(scans(), 3)

    def test_linked_profession_does_not_use_up_your_own_scan(self):
        self.lua.execute("Mock.linked = true")
        self.open_profession()
        self.assertIsNone(self.db().known["Tester-Testrealm"])
        self.lua.execute("Mock.linked = false")
        self.open_profession()
        self.assertIsNotNone(self.db().known["Tester-Testrealm"])

    def test_vendor_prices(self):
        self.lua.execute('Mock.FireEvent("MERCHANT_SHOW"); Mock.RunTimers()')
        prices = self.db().vendorPrices
        self.assertEqual(prices[2320].price, 10)
        self.assertEqual(prices[2678].price, 8)  # 40 for a stack of 5
        self.assertIsNone(prices[3000])  # limited supply
        self.assertIsNone(prices[3001])  # paid with something else

    def test_trainer_recipes(self):
        self.lua.execute("""
            Enum.TrainerType = { General = 0, Tradeskills = 2 }
            Mock.trainerType = 2
            C_Trainer = { GetTrainerType = function() return Mock.trainerType end }
            Mock.filters = { available = true, unavailable = false, used = false }
            Mock.services = {
              { name = "Journeyman Tailoring", type = "available", cost = 500, prof = true },
              { name = "Brown Linen Vest", type = "available", cost = 200, skill = 10 },
              { name = "Red Linen Robe", type = "unavailable", cost = 400, skill = 40 },
              { name = "Bolt of Linen Cloth", type = "used", cost = 50, skill = 1 },
            }
            local function shown()
              local out = {}
              for _, s in ipairs(Mock.services) do
                if Mock.filters[s.type] then out[#out + 1] = s end
              end
              return out
            end
            function GetTrainerServiceTypeFilter(f) return Mock.filters[f] end
            function SetTrainerServiceTypeFilter(f, on) Mock.filters[f] = on and true or false end
            function GetNumTrainerServices() return #shown() end
            function GetTrainerServiceInfo(i) local s = shown()[i]; return s.name, s.type end
            function GetTrainerServiceCost(i) local s = shown()[i]; return s.cost, s.prof or false end
            function GetTrainerServiceSkillLine(i) return "Tailoring" end
            function GetTrainerServiceSkillReq(i) return "Tailoring", shown()[i].skill, true end
            Mock.FireEvent("TRAINER_SHOW"); Mock.RunTimers()
        """)
        taught = self.db().trainerRecipes["Tailoring"]
        self.assertEqual(taught["Red Linen Robe"].cost, 400)
        self.assertEqual(taught["Red Linen Robe"].skill, 40)
        self.assertEqual(taught["Bolt of Linen Cloth"].cost, 50)
        self.assertIsNone(taught["Journeyman Tailoring"])   # learning the profession itself
        # the filters are put back as they were
        self.assertFalse(self.lua.eval("Mock.filters.unavailable"))
        self.assertTrue(self.lua.eval("Mock.filters.available"))
        self.assertIn("Trainer: 3 recipes of Tailoring recorded", list(self.mock.printed.values())[-1])
        self.lua.execute('Mock.trainerType = 0; PriceBrokerForeverDB.trainerRecipes = {};'
                         ' Mock.FireEvent("TRAINER_SHOW"); Mock.RunTimers()')
        self.assertIsNone(self.db().trainerRecipes["Tailoring"])   # not a profession trainer

    def test_vendor_reminder_for_craft_list(self):
        self.lua.execute('PriceBrokerForever_AppData.craftVendor = { { itemID = 2320,'
                         ' name = "Coarse Thread", units = 6 } }')
        self.lua.execute('Mock.FireEvent("MERCHANT_SHOW"); Mock.RunTimers()')
        last = list(self.mock.printed.values())[-1]
        self.assertIn("6 x Coarse Thread", last)

    def test_craft_list_printed_when_the_profession_opens(self):
        self.lua.execute('PriceBrokerForever_AppData.craftList = {'
                         ' { market = "pve_horde", recipeID = 2963, crafts = 4, name = "",'
                         '   profession = "Tailoring" },'
                         ' { market = "pvp_horde", recipeID = 2963, crafts = 2, name = "",'
                         '   profession = "Tailoring" },'
                         ' { market = "pve_horde", recipeID = 7418, crafts = 3,'
                         '   name = "Enchant Bracer - Minor Health", profession = "Enchanting" } }')
        self.open_profession()
        printed = list(self.mock.printed.values())
        lines = [p for p in printed if "Craft list" in p]
        # merged by recipe, named from the recorded recipe, other professions left out
        self.assertEqual(len(lines), 1, printed)
        self.assertTrue(lines[0].endswith("Craft list (Tailoring): 6 x Bolt of Linen Cloth."))
        self.open_profession()  # once per opening of the window
        self.assertEqual(sum("Craft list" in p for p in self.mock.printed.values()), 1)
        self.lua.execute('Mock.FireEvent("TRADE_SKILL_CLOSE")')
        self.open_profession()
        self.assertEqual(sum("Craft list" in p for p in self.mock.printed.values()), 2)
        self.lua.execute('SlashCmdList.PRICEBROKERFOREVER("crafting")')
        last = [p for p in self.mock.printed.values() if "Craft list: " in p]
        self.assertIn("3 x Enchant Bracer - Minor Health", last[-1])
        self.assertIn("6 x Bolt of Linen Cloth", last[-1])

    def test_slash_crafting_empty_craft_list(self):
        self.lua.execute('SlashCmdList.PRICEBROKERFOREVER("crafting")')
        self.assertTrue(any("Craft list: empty" in p for p in self.mock.printed.values()))

    def test_slash_crafting(self):
        self.open_profession()
        self.lua.execute('SlashCmdList.PRICEBROKERFOREVER("crafting")')
        printed = list(self.mock.printed.values())
        self.assertTrue(any("Crafting: 3 recipes recorded (Tailoring)" in p for p in printed))


class CraftBuyListTest(BrokerTestCase):
    app_data = BrokerTestCase.app_data + """
PriceBrokerForever_AppData.shopping = {
  { market = "pve_horde", itemID = 2589, suffix = "", name = "Linen Cloth", maxPrice = 120,
    units = 40, source = "craft", since = 1767225600 - 100 },
}
"""

    def test_remaining_units_after_purchases(self):
        self.lua.execute("""
            local e = PriceBrokerForever_AppData.shopping[1]
            PriceBrokerForeverDB.buyLog = {
              { at = 1767225600 - 50, itemID = 2589, quantity = 15, source = "craft" },
              { at = 1767225600 - 500, itemID = 2589, quantity = 30, source = "craft" },
              { at = 1767225600 - 10, itemID = 2589, quantity = 5, source = "flip" },
            }
            PriceBrokerForeverDB.buyCount = nil  -- as saved by 2.4.0: the counter is made from the log
        """)
        left = self.lua.eval("function(ns) return ns.Buy.Remaining(PriceBrokerForever_AppData.shopping[1]) end")(self.ns)
        self.assertEqual(left, 25)

    def test_names_missing_in_the_app_data(self):
        self.lua.execute("""
            Mock.loaded = {}
            Mock.names = {}
            C_Item.RequestLoadItemDataByID = function(id) table.insert(Mock.loaded, id) end
            function GetItemInfo(id) return Mock.names[id] end
            Mock.events = {}
        """)
        name = self.lua.eval("function(ns, e) return ns.Buy.Name(e) end")
        entry = self.lua.eval('{ itemID = 867, name = "" }')
        self.assertEqual(name(self.ns, entry), "Item 867")  # not loaded yet: asked for
        self.assertEqual(list(self.lua.globals().Mock.loaded.values()), [867])
        name(self.ns, entry)
        self.assertEqual(len(self.lua.globals().Mock.loaded), 1)  # asked once
        self.lua.execute('Mock.names[867] = "Gloom Reaper";'
                         ' Mock.FireEvent("GET_ITEM_INFO_RECEIVED", 867, true); Mock.RunTimers()')
        self.assertEqual(name(self.ns, entry), "Gloom Reaper")
        self.assertEqual(name(self.ns, self.lua.eval('{ itemID = 1, name = "Kept" }')), "Kept")


if __name__ == "__main__":
    unittest.main()
