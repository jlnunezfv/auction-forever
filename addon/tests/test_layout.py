"""Price Broker sell tab: laid out like the game does (layout.py), no text may
be drawn over another one, whatever the item shows.

Set PREVIEW_DIR to also save a picture of each case (a preview drawn from the
layout, not a game screenshot).
"""
import os
import unittest

from layout import Layout
import test_price_broker as tpb

# The Price Broker page inside the auction house window (800 x 538 less the
# margins of UI:Build).
PANEL = (786, 480)

HEAVY = """
local e = PriceBrokerForever_UI_selected.entry
e.rec, e.c2, e.c8, e.c24 = 1000, 0.13, 0.27, 0.3
e.p2, e.p8, e.p24 = 1000, 1000, 1000
e.up, e.mine = 1, 3
e.when, e.waitH = "queue", 9
e.floor = nil   -- 2.1.0: with a floor under every live auction the queue wait is over
e.sold, e.expired, e.cancelled, e.unsold = 7, 3, 1, 2
"""


def lay_out_problems(case):
    return Layout(case.lua, case.ui.panel, *PANEL).run().overlaps()


def lay_ok(case):
    return lay_out_problems(case) == []


class SellTabLayoutTest(tpb.BrokerTestCase):
    select = tpb.FlowTest.select

    def setUp(self):
        super().setUp()
        self.bag(0, 1, 2589, 27, name="Linen Cloth")
        self.bag(1, 3, 2592, 4, name="Wool Cloth")
        self.bag(2, 1, 1234, 1, name="Old Sword of the Very Long Item Name")
        self.lua.execute("Mock.classes[1234] = 2; Mock.commodity[2589] = true; Mock.commodity[2592] = true")
        self.open_ah()
        self.ui = self.ns.UI

    def lay_out(self):
        lay = Layout(self.lua, self.ui.panel, *PANEL).run()
        # the game tells each list its laid-out height: it shows the rows that fit
        for lst in (self.ui.auctionList, self.ui.bagList):
            r = lay.rects[str(lst)]
            lst.h = r[3] - r[1]
            lst.scripts.OnSizeChanged(lst)
        return Layout(self.lua, self.ui.panel, *PANEL).run()

    def open_item(self, name, auctions=30):
        self.ui.tab.Click(self.ui.tab)
        self.lua.execute("""Mock.results[2589] = {}
            for i = 1, %d do Mock.results[2589][i] = { unitPrice = 900 + i, quantity = i,
              owners = {"Somebody Withalongname"}, numOwnerItems = 0, containsOwnerItem = false,
              timeLeftSeconds = 3600 * i } end""" % auctions)
        self.select(name)
        self.lua.execute('Mock.FireEvent("COMMODITY_SEARCH_RESULTS_UPDATED", 2589)')

    def check(self, lay, case):
        if os.environ.get("PREVIEW_DIR"):
            lay.draw(os.path.join(os.environ["PREVIEW_DIR"], f"sell-tab-{case}.png"))
        self.assertEqual(lay.problems, [])
        self.assertEqual(lay.overlaps(), [])
        self.assertEqual(lay.outside(self.ui.d.auctions), [])
        self.assertEqual(lay.outside(self.ui.d.postBox), [])
        self.assertEqual(lay.outside(self.ui.settingsBar), [])
        self.assertEqual(lay.outside(self.ui.bagFrame), [])
        box = lay.rects[str(self.ui.d.auctions)]
        why = lay.rects[str(self.ui.d.why)]
        self.assertLessEqual(why[3], box[1])
        if self.ns.settings.showDetails:
            # Details on: the card ends above the auctions box
            card = lay.rects[str(self.ui.d.stats)]
            self.assertLessEqual(card[3], box[1])
        else:
            self.assertFalse(self.ui.d.stats.shown)
        if self.ui.settingsBox.shown:
            self.assertEqual(lay.outside(self.ui.settingsBox), [])
            settings = lay.rects[str(self.ui.settingsBox)]
            self.assertLessEqual(settings[3], lay.rects[str(self.ui.bagFrame)][1])

    def details(self, on=True):
        self.ns.SetSetting("showDetails", on)

    def test_simple_item(self):
        self.open_item("Linen Cloth")
        lay = self.lay_out()
        self.check(lay, "simple")
        self.assertGreaterEqual(self.ui.auctionList.visible, 10)
        self.assertIn("SELL", self.ui.d.decision.text)
        self.assertTrue(self.ui.d.reason.text.startswith("Why: "))
        self.details()
        lay = self.lay_out()
        self.check(lay, "simple-details")
        self.assertGreaterEqual(self.ui.auctionList.visible, 6)

    def test_settings_open(self):
        """2.0.0: the gear opens the settings under the bar; nothing overlaps."""
        self.open_item("Linen Cloth")
        gear = self.ui.controls.gear
        gear.Click(gear)
        self.assertTrue(self.ui.settingsBox.shown)
        self.assertEqual(gear.text, "Close")
        lay = self.lay_out()
        self.check(lay, "settings")
        self.assertGreaterEqual(self.ui.auctionList.visible, 6)
        gear.Click(gear)
        self.assertFalse(self.ui.settingsBox.shown)

    def test_scanner_strip_and_sell_queue(self):
        """2.0.0: the scanner strip and the app's sell queue fit the tab."""
        self.lua.execute("""AuctionForeverScanner_API = { Status = function() return {
            busy = false, lastFullAt = Mock.now - 840, lastFullHouse = "Horde", cooldownLeft = 60,
            house = "Horde", houseSource = "auto" } end }
            PriceBrokerForever_AppData.sellQueue = {
              { market = "pve_horde", itemID = 2592, suffix = "", added = 1, name = "Wool Cloth" },
              { market = "pve_horde", itemID = 2589, suffix = "", units = 10, price = 990, added = 1,
                name = "Linen Cloth" },
              { market = "pve_horde", itemID = 4444, suffix = "", added = 1, name = "Not Here" } }""")
        self.open_item("Linen Cloth")
        self.assertIn("Full scan: 14 min ago (Horde)", self.ui.strip.text.text)
        lay = self.lay_out()
        self.check(lay, "queue")

    def test_card_with_wait_banner_notes_and_history(self):
        self.open_item("Linen Cloth")
        self.lua.globals().PriceBrokerForever_UI_selected = self.ui.selected
        self.lua.execute(HEAVY)
        self.ui.RefreshDetail(self.ui)
        self.assertIn("WAIT", self.ui.d.decision.text)
        self.check(self.lay_out(), "wait")
        self.details()
        lay = self.lay_out()
        self.check(lay, "wait-details")
        # 2.0.0: the decision and Why lines sit over the card (Details is optional)
        self.assertGreaterEqual(self.ui.auctionList.visible, 2)
        self.assertEqual(self.ui.d.postButton.text, "Post (wait)")

    def test_card_with_craft_cost_lines(self):
        """1.19.0: craft cost and break-even rows fit without overlapping."""
        self.open_item("Linen Cloth")
        self.lua.globals().PriceBrokerForever_UI_selected = self.ui.selected
        self.lua.execute(HEAVY)
        self.lua.execute("""PriceBrokerForever_AppData.craftFloor = { markets = {
            pve_horde = { items = { [2589] = 1234567 }, mats = {} } } }""")
        self.ui.RefreshDetail(self.ui)
        self.assertIn("Craft cost (today's mats)", self.ui.d.stats.text)
        self.assertIn("Floor (your craft cost)", self.ui.d.stats.text)
        self.assertIn("Craft cost", self.ui.cardText)     # the Why line's tooltip has it
        self.details()
        lay = self.lay_out()
        self.check(lay, "craft")
        # the heaviest card (banner, notes, history and craft rows) still leaves auctions to see
        self.assertGreaterEqual(self.ui.auctionList.visible, 1)
        self.details(False)
        self.assertGreaterEqual(self.lay_out() and self.ui.auctionList.visible, 10)

    def test_wait_without_price_says_type_a_price(self):
        """1.16.1: a Wait suggestion leaves no price; Post says so, then posts once typed."""
        self.ns.SetSetting("respectFloor", True)
        self.ui.tab.Click(self.ui.tab)
        self.lua.execute("""Mock.results[2589] = { { unitPrice = 700, quantity = 5, owners = {"Bob"},
            numOwnerItems = 0, containsOwnerItem = false } }""")
        self.select("Linen Cloth")
        self.lua.execute('Mock.FireEvent("COMMODITY_SEARCH_RESULTS_UPDATED", 2589)')
        b = self.ui.d.postButton
        self.assertIsNone(self.ui.d.money.Get(self.ui.d.money))
        self.assertEqual((b.text, b.enabled), ("Type a price", False))
        self.assertIn("type a unit price", b.toneTip)
        self.assertIn("better to wait", b.toneTip)
        m = self.ui.d.money
        m.silver.SetText(m.silver, "9")
        m.silver.scripts.OnTextChanged(m.silver, True)
        self.assertEqual((b.text, b.enabled), ("Post (wait)", True))
        self.assertTrue(lay_ok(self))

    def test_no_item_selected(self):
        self.ui.tab.Click(self.ui.tab)
        self.check(self.lay_out(), "empty")
        self.assertEqual(self.ui.d.postButton.text, "Post")


class BuyTabLayoutTest(tpb.BrokerTestCase):
    def test_buy_tab_anchors(self):
        self.open_ah()
        buy = self.ns.Buy.UI
        buy.tab.Click(buy.tab)
        lay = Layout(self.lua, buy.panel, *PANEL).run()
        self.assertEqual(lay.problems, [])
        self.assertEqual(lay.overlaps(), [])


if __name__ == "__main__":
    unittest.main()
