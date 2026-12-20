"""Price Broker Forever 2.0.0 (redesign phase 5): the sell queue, the
settings behind the gear, the decision and Why lines, the scanner strip,
per-character settings and the Broker Buy budget and next item.

Run from the repository root:  python -m unittest discover -s addon/tests
"""
import unittest

import test_price_broker as tpb

QUEUE = """
PriceBrokerForever_AppData.sellQueue = {
  { market = "pve_horde", itemID = 2592, suffix = "", added = 1767225000, name = "Wool Cloth" },
  { market = "pve_horde", itemID = 4444, suffix = "", added = 1767225000, name = "Not In Bags" },
  { market = "pve_horde", itemID = 2589, suffix = "", units = 10, price = 990, added = 1767225000,
    name = "Linen Cloth" },
  { market = "pvp_horde", itemID = 2589, suffix = "", added = 1767225000, name = "Linen Cloth" },
}
"""

SCANNER = """
Mock.scanner = { busy = false, lastFullAt = Mock.now - 840, lastFullHouse = "Horde", cooldownLeft = 60,
                 house = "Horde", houseSource = "auto", unsent = false }
Mock.scannerCalls = {}
AuctionForeverScanner_API = {
  Status = function() return Mock.scanner end,
  Scan = function() table.insert(Mock.scannerCalls, "scan") end,
  SendToApp = function() table.insert(Mock.scannerCalls, "send"); return true end,
  CycleHouse = function() table.insert(Mock.scannerCalls, "house") end,
}
"""


class SellTabCase(tpb.BrokerTestCase):
    select = tpb.FlowTest.select

    def setUp(self):
        super().setUp()
        self.bag(0, 1, 2589, 27, name="Linen Cloth")
        self.bag(1, 3, 2592, 4, name="Wool Cloth")
        self.bag(2, 1, 1234, 1, name="Old Sword")
        self.lua.execute("Mock.classes[1234] = 2; Mock.commodity[2589] = true; Mock.commodity[2592] = true")
        self.open_ah()
        self.ui = self.ns.UI

    def rows(self):
        data = self.ui.bagList.data
        out = []
        for i in range(1, len(data) + 1):
            r = data[i]
            if r.header:
                out.append(("H", r.text or r.group.name))
            elif r.missing:
                out.append(("missing", r.missing.entry.name))
            else:
                out.append((r.queue and r.queue.step, r.item.name))
        return out

    def post(self):
        b = self.ui.d.postButton
        b.Click(b)


class SellQueueTest(SellTabCase):
    app_data = tpb.APP_DATA + QUEUE

    def test_queue_first_rest_folded_first_item_open(self):
        self.ui.tab.Click(self.ui.tab)
        self.assertEqual(self.rows(), [("H", "Sell queue (from the app)"), (1, "Wool Cloth"),
                                       ("missing", "Not In Bags"), (3, "Linen Cloth"),
                                       ("H", "Other bag items")])
        # the first item of the queue is open
        self.assertEqual(self.ui.selected.name, "Wool Cloth")
        others = self.ui.bagList.rows[5]
        others.Click(others)
        self.assertIn(("H", "Trade Goods"), self.rows())

    def test_queue_units_and_price_then_next_after_post(self):
        self.ui.tab.Click(self.ui.tab)
        self.post()                                    # Wool Cloth, all 4
        self.assertEqual(self.mock.posts[1].quantity, 4)
        # next item of the queue (the one not in bags is skipped)
        self.assertEqual(self.ui.selected.name, "Linen Cloth")
        self.assertIn("Next in the sell queue: Linen Cloth", self.ui.d.status.text)
        self.assertEqual(self.ui.d.qty.text, "10")      # the queue's units
        self.assertEqual(self.ui.d.money.Get(self.ui.d.money), 990)   # the queue's price
        # Wool Cloth is done: it left the queue
        self.assertNotIn((1, "Wool Cloth"), self.rows())
        self.post()
        self.assertEqual((self.mock.posts[2].quantity, self.mock.posts[2].price), (10, 990))
        self.assertIsNone(self.ui.selected)
        self.assertIn("Sell queue done", self.ui.d.decision.text)
        self.assertEqual(self.ns.Queue.AppEntries()[1].name, "Not In Bags")

    def test_partial_post_keeps_the_entry(self):
        self.ui.tab.Click(self.ui.tab)
        row = next(r for r in self.ui.queueRows.values() if r.item and r.item.name == "Linen Cloth")
        self.ui.SelectItem(self.ui, row.item, row)
        self.ui.d.qty.SetText(self.ui.d.qty, "4")
        self.post()
        entry = row.entry
        self.assertEqual(self.ns.Queue.UnitsLeft(entry), 6)
        self.assertFalse(self.ns.Queue.IsDone(entry))

    def test_load_line_counts_the_queue(self):
        self.assertIn("sell queue 3 items", self.mock.printed[1])
        self.lua.execute('SlashCmdList.PRICEBROKERFOREVER("")')
        self.assertIn("Sell queue: 3 item(s) to post in PvE Horde (4 in every market",
                      "\n".join(self.mock.printed.values()))


class BestToSellTest(SellTabCase):
    def test_no_queue_lists_the_most_gold_first(self):
        self.ui.tab.Click(self.ui.tab)
        rows = self.rows()
        # 27 x 1000c before 4 x 3000c; the sword has no price
        self.assertEqual(rows[:3], [("H", "Best to sell now"), (1, "Linen Cloth"), (2, "Wool Cloth")])
        self.assertIsNone(self.ui.selected)            # nothing opens by itself
        self.select("Linen Cloth")
        row = next(r for r in self.ui.queueRows.values() if r.item.name == "Linen Cloth")
        self.ui.SelectItem(self.ui, row.item, row)
        self.post()
        self.assertEqual(self.ui.selected.name, "Wool Cloth")   # next of the list

    def test_auto_next_can_be_switched_off(self):
        self.ns.SetSetting("autoNext", False)
        self.ui.tab.Click(self.ui.tab)
        row = next(r for r in self.ui.queueRows.values() if r.item.name == "Linen Cloth")
        self.ui.SelectItem(self.ui, row.item, row)
        self.post()
        self.assertEqual(self.ui.selected.name, "Linen Cloth")


class DecisionAndSettingsTest(SellTabCase):
    def test_decision_and_why_lines(self):
        self.ui.tab.Click(self.ui.tab)
        self.select("Linen Cloth")
        d = self.ui.d
        # review P1-111: picked from the bags, the recommendation has no
        # quantity (27 is only what the ticket fills in), so the box says the
        # verb, the price and the horizon; the chance and the proceeds are in
        # the ticket, for the post's own terms (PR 4: never a hard-coded 80 %)
        self.assertIn("SELL|r at M(1000) each", d.decision.text)
        self.assertIn("sell within 8 h", d.decision.text)
        self.assertNotIn("27", d.decision.text)
        self.assertNotIn("%", d.decision.text)
        self.assertNotIn("after the cut", d.decision.text)
        self.assertEqual(d.qty.text, "27")
        self.assertIn("Chance not estimated for 27 at M(1000)", d.notes.text)
        self.assertNotIn("80 %", d.notes.text)
        self.assertEqual(d.sums[3].label.text, "If all sell, after the 5 % cut")
        self.assertEqual(d.sums[3].value.text, "M(25650)")
        self.assertTrue(d.reason.text.startswith("Why: "))
        # 10G.2-F1: the card is the Prices tab of the evidence
        self.assertFalse(d.stats.shown)
        self.assertTrue(d.auctions.shown)
        prices = d.tabs[2]
        self.assertEqual(prices.text, "Prices")
        prices.Click(prices)
        self.assertTrue(d.stats.shown)
        self.assertFalse(d.auctions.shown)
        self.assertTrue(prices.locked)
        d.tabs[3].Click(d.tabs[3])
        self.assertTrue(d.history.shown)
        self.assertIn("No auctions of yours recorded", d.history.text)

    def test_wait_decision(self):
        verb, text = self.ui.Decision(self.lua.eval("{ p8 = 1000, when = 'later', waitH = 6, at = 1767247200 }"),
                                      1000, 5, self.ns.settings, "pve_horde", "wait", 8, 1767225600)
        self.assertEqual(verb, "WAIT")
        self.assertIn("Wait 6 h", text)
        verb, text = self.ui.Decision(None, None, 1, self.ns.settings, "pve_horde", None)
        self.assertIsNone(verb)
        self.assertIn("type one", text)

    def decision(self, entry, price, qty, duration=0, cs=None, market="pve_horde"):
        settings = self.lua.eval("{ sellWithin = 8, duration = %d }" % duration)
        _verb, text = self.ui.Decision(self.lua.eval(entry), price, qty, settings, market, None)
        return text

    def test_chance_only_for_the_price_quantity_and_listing_it_was_estimated_for(self):
        e = "{ p8 = 1200, rec = 1000, stack = 20, c2 = 0.3, c8 = 0.62, c24 = 0.9, cs = 'market' }"
        text = self.decision(e, 1000, 20)
        self.assertIn("62 % in 8 h (measured at this price's place in the queue, on market sales)", text)
        for price, qty, duration in ((999, 20, 0),     # below rec: not carried over
                                     (1100, 20, 0),    # between rec and p8: no hard-coded 80 %
                                     (1000, 19, 0),    # another quantity
                                     (1000, 40, 0),
                                     (1000, 20, 1)):   # a 2 h listing ends before 8 h
            text = self.decision(e, price, qty, duration)
            self.assertIn("Chance not estimated", text, (price, qty, duration))
            self.assertNotIn("%", text.replace("|cff", ""), (price, qty, duration))
        self.assertIn("62 % in 8 h", self.decision(e, 1000, 20, duration=3))   # 24 h listing

    def test_chance_source_is_labelled(self):
        base = "{ rec = 1000, stack = 1, c8 = 0.5%s }"
        self.assertIn("(queue model at this price, not checked against real sales)",
                      self.decision(base % ", cs = 'model'", 1000, 1))
        self.assertIn("(measured at this price's place in the queue, on market sales, adjusted to your own results)",
                      self.decision(base % ", cs = 'market+own'", 1000, 1))
        self.assertIn("(source not stated by the app)", self.decision(base % "", 1000, 1))

    def test_gear_history_is_never_a_chance_at_a_price(self):
        # review P1-10: g / c of gear are the variant's history, whatever the price
        e = "{ gpr = 1000, rec = 1000, stack = 1, c8 = 0.4, cs = 'variant+own' }"
        for price in (1000, 900):
            text = self.decision(e, price, 1)
            self.assertIn("Chance not estimated for this price; this item + suffix sold 40 % within"
                          " 8 h in its history (not a chance at a price, adjusted to your own results)", text)
            self.assertNotIn("40 % in 8 h", text)
        blocks = self.ns.UI.SellBlocks(self.lua.eval("{ p8 = 1000, rec = 1000, c2 = 0.1, c8 = 0.4,"
                                                     " c24 = 0.6, cs = 'variant+default-timing' }"),
                                       self.lua.eval("{ sellWithin = 8 }"), "pve_horde", 8, 0)
        card = next(blocks[i] for i in range(1, len(blocks) + 1) if blocks[i].kind == "chances")
        self.assertIn("Sold in its history, this item + suffix (not a chance at a price;"
                      " time to sell assumed (too little history))", card.label)
        self.assertEqual(card["items"][2].label, "Sold within 8 h")

    def test_gear_in_the_old_arm_keeps_the_models_chance_at_its_price(self):
        # old A/B arm: the app keeps the queue model's chance at rec for the usual stack
        e = "{ gpr = 1200, rec = 1000, stack = 3, c8 = 0.5, cs = 'model', abOld = 1 }"
        self.assertIn("50 % in 8 h (queue model at this price, not checked against real sales)",
                      self.decision(e, 1000, 3))
        self.assertIn("Chance not estimated", self.decision(e, 1000, 1))

    def test_cut_comes_from_the_app_when_sent(self):
        self.lua.globals().PriceBrokerForever_AppData.cut = self.lua.eval("{ faction = 0.1, neutral = 0.2 }")
        self.ns.Data.cache = None
        self.assertEqual(self.ns.Data.Cut("pve_horde"), 0.1)
        self.assertEqual(self.ns.Data.Cut("pve_neutral"), 0.2)
        self.lua.globals().PriceBrokerForever_AppData.cut = None
        self.assertEqual(self.ns.Data.Cut("pve_neutral"), 0.15)
        self.assertEqual(self.ns.Data.Cut("pvp_alliance"), 0.05)

    def test_neutral_cut_is_15_percent(self):
        _verb, text = self.ui.Decision(self.lua.eval("{ p8 = 1000 }"), 1000, 10, self.ns.settings,
                                       "pve_neutral", None)
        self.assertIn("~M(8500) after the cut", text)

    def test_gear_summary_and_per_character_settings(self):
        self.ui.tab.Click(self.ui.tab)
        c = self.ui.controls
        # 10G.2-F1: chips instead of the summary line
        self.assertEqual([c.chips[i].text for i in range(1, 4)],
                         ["Price: Smart", "Sell within: 8 h", "Duration: Auto"])
        self.assertFalse(self.ui.settingsBox.shown)
        c.gear.Click(c.gear)
        self.assertTrue(self.ui.settingsBox.shown)
        self.ns.SetSetting("priceMode", "undercut")
        self.ns.SetSetting("undercutPercent", 5)
        self.assertEqual(c.chips[1].text, "Price: Undercut")
        db = self.lua.globals().PriceBrokerForeverDB
        self.assertEqual(db.charSettings["Tester-Testrealm"].priceMode, "undercut")
        # another character keeps its own; this one gets its own back
        db.charSettings["Tester-Testrealm"].priceMode = "app"
        self.ns.InitDB()
        self.assertEqual(self.ns.settings.priceMode, "app")


class ScannerStripTest(SellTabCase):
    def test_no_scanner(self):
        self.ui.tab.Click(self.ui.tab)
        self.assertIn("not enabled", self.ui.strip.text.text)
        self.assertFalse(self.ui.strip.scan.shown)

    def test_strip_states_and_buttons(self):
        self.lua.execute(SCANNER)
        self.ui.tab.Click(self.ui.tab)
        s = self.ui.strip
        self.assertIn("Full scan: 14 min ago (Horde)", s.text.text)
        self.assertIn("next full scan in 1 min", s.text.text)
        self.assertFalse(s.scan.enabled)
        self.assertEqual(s.send.text, "Send to the app")
        self.lua.execute("Mock.scanner.cooldownLeft = 0; Mock.scanner.unsent = true")
        self.ui.RefreshScanner(self.ui)
        self.assertIn("Scan saved.|r Send it to the app now?", s.text.text)
        self.assertTrue(s.scan.enabled)
        s.scan.Click(s.scan)
        s.send.Click(s.send)
        # the Scanner's auction house is set on the Settings page (10G.2-E), not in Sell
        self.assertIsNone(self.ui.controls.house)
        self.assertEqual(list(self.lua.globals().Mock.scannerCalls.values()), ["scan", "send"])
        self.lua.execute("Mock.scanner.busy = true; Mock.scanner.message = 'Scan progress: 40%'")
        self.ui.RefreshScanner(self.ui)
        self.assertIn("Scanning:|r Scan progress: 40%", s.text.text)
        self.assertFalse(s.send.enabled)
        self.assertTrue(self.lua.globals().PriceBrokerForever_ScannerStrip)

    def test_scanner_api_v2_line_and_actions(self):
        """10G.2-F3 contract: apiVersion 2 draws the Scanner's own StripLine and runs its actions."""
        self.lua.execute(SCANNER + SCANNER_V2)
        self.ui.tab.Click(self.ui.tab)
        s = self.ui.strip
        self.assertIn("[!] Not sent", s.text.text)
        self.assertIn(" · Scan saved 2 min ago, not in the app yet  (40 %)", s.text.text)
        self.assertEqual(self.ui.scannerTip, "The game writes scans at a reload.")
        self.assertEqual((s.send.text, s.send.shown, s.send.enabled), ("Send to the app", True, True))
        self.assertEqual((s.scan.text, s.scan.shown), ("Scan now", True))
        s.send.Click(s.send)
        s.scan.Click(s.scan)
        self.assertEqual(list(self.lua.globals().Mock.scannerCalls.values()), ["run:send", "run:scan"])
        # no secondary action: the button hides
        self.lua.execute("Mock.v2.secondary = nil")
        self.ui.RefreshScanner(self.ui)
        self.assertFalse(s.scan.shown)
        # a failing StripLine falls back to the version 1 line
        self.lua.execute("AuctionForeverScanner_API.StripLine = function() error('boom') end")
        self.ui.RefreshScanner(self.ui)
        self.assertIn("Full scan: 14 min ago (Horde)", s.text.text)
        self.assertEqual(s.send.text, "Send to the app")
        self.assertTrue(s.scan.shown)


SCANNER_V2 = """
Mock.v2 = { state = "unsent", kind = "warning", mark = "!", word = "Not sent",
            text = "Not sent · Scan saved 2 min ago, not in the app yet", tip = "The game writes scans at a reload.",
            progress = 0.4,
            action = { id = "send", label = "Send to the app", enabled = true },
            secondary = { id = "scan", label = "Scan now", enabled = true } }
AuctionForeverScanner_API.apiVersion = 2
AuctionForeverScanner_API.StripLine = function() return Mock.v2 end
AuctionForeverScanner_API.Run = function(id) table.insert(Mock.scannerCalls, "run:" .. id); return true end
"""

BUDGET = tpb.SHOPPING + """
PriceBrokerForever_AppData.budget = 500000
"""


class BuyBudgetTest(tpb.BrokerTestCase):
    app_data = tpb.APP_DATA + BUDGET

    def setUp(self):
        super().setUp()
        self.lua.execute("Mock.commodity[2589] = true; Mock.commodity[2592] = true")
        self.open_ah()
        self.buy = self.ns.Buy
        self.ui = self.buy.UI
        self.ui.tab.Click(self.ui.tab)

    def results(self, item_id, rows):
        self.lua.execute(f"Mock.results[{item_id}] = {{ {rows} }}")
        self.lua.execute(f'Mock.FireEvent("COMMODITY_SEARCH_RESULTS_UPDATED", {item_id})')

    def test_budget_header(self):
        b = self.buy.Budget("pve_horde")
        # flips with resale: Linen 30 x (1200 x 0.95 - 900), Hat 1 x (31494 x 0.95 - 10000)
        self.assertEqual((b.budget, b.spent, b.left), (500000, 0, 500000))
        self.assertEqual(b.profit, 30 * (1140 - 900) + int(31494 * 0.95 - 10000))
        self.assertIn("Budget left today: |cff4dff4dM(500000)|r of M(500000)", self.ui.d.budget.text)
        self.assertIn("profit expected", self.ui.d.budget.text)
        self.lua.execute("PriceBrokerForever_AppData.budget = nil")
        self.ui.Refresh(self.ui)
        self.assertIn("No budget", self.ui.d.budget.text)

    def test_buying_moves_to_the_next_item_and_counts_the_budget(self):
        rows = self.ui.list.data
        wool = next(rows[i] for i in range(1, len(rows) + 1) if rows[i].name == "Wool Cloth")
        self.buy.Select(self.buy, wool)
        self.results(2592, "{ unitPrice = 1500, quantity = 3 }")
        self.ui.d.buy.Click(self.ui.d.buy)
        self.lua.execute('Mock.FireEvent("COMMODITY_PRICE_UPDATED", 1500, 3 * 1500)')
        self.ui.d.confirm.Click(self.ui.d.confirm)
        self.lua.execute('Mock.FireEvent("COMMODITY_PURCHASE_SUCCEEDED")')
        # Wool Cloth has no unit limit: done, the next entry of the list opens
        self.assertEqual(self.buy.current.entry.name, "Linen Cloth")
        self.assertIn("Next: Linen Cloth.", self.buy.lastMessage)
        self.assertEqual(self.buy.Budget("pve_horde").spent, 4500)
        self.assertIn("M(495500)", self.ui.d.budget.text)

    def test_status_words(self):
        rows = self.ui.list.data
        linen = next(rows[i] for i in range(1, len(rows) + 1) if rows[i].name == "Linen Cloth")
        self.buy.Select(self.buy, linen)
        self.results(2589, "")
        self.assertEqual(self.buy.Status(linen), "|cffff8040Not listed|r")
        self.buy.Select(self.buy, linen)
        self.results(2589, "{ unitPrice = 5000, quantity = 3 }")
        self.assertEqual(self.buy.Status(linen), "|cffff8040Above your limit|r")
        # report 45 B2a: the units of a resale entry count per intent (Buy.Count at
        # Confirm), not from rows of the purchase log
        self.lua.globals().ns_ = self.ns
        self.lua.execute("""local e = PriceBrokerForever_AppData.shopping[1]
            ns_.Buy.Count(e, 30)""")
        self.assertEqual(self.buy.Status(linen), "|cff4dff4dBought 30/30|r")


if __name__ == "__main__":
    unittest.main()
