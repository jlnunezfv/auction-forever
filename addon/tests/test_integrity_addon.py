"""PR E0: regression harness for the integrity of economic decisions (report 45,
addon side). The app side is downloader/tests/test_integrity_app.py.

Each test reproduces one finding of report 45 (docs/audit/45_INTEGRIDAD_DECISIONES,
repro/repro_addon_sellqueue.py and repro/repro_addon_buycount.py) with the real
Price Broker Forever Lua and the WoW mock of these tests, and asserts the
DESIRED behaviour of the product owner's decisions (report 45, section 16).
A test that fails today is a known failure (unittest.expectedFailure, strict:
an unexpected success fails the run, in unittest and in pytest) and carries
its reason "E0:<id> fixed by PR <pr>"; the PR that fixes it removes the
decorator. Tests without it are guards that pass today.

Matrix (test id -> finding -> fixing PR):

  E0:A-addon         a queue price hides the app's floor Wait and is
                     prefilled for a one-click Post                 A2b (phase 2) (decision 4)
  E0:A-journal       the journal records the queue price as the
                     recommendation followed (APP_QUEUE_PRICE, POST) A2b (phase 2) (decision 4)
  E0:D-source        the unit counter starts again when the same item
                     arrives with another source (manual -> flip)    B2 (phase 2) (decisions 8, 10)
  E0:D-resave        re-saving a manual entry (new added) starts the
                     counter again                                   B2 (phase 2) (decision 8)
                     (interim: the app keeps added_at when an entry
                     is edited, downloader/tests/test_dresave_keep_added.py;
                     the addon still restarts on any new added)
  E0:D-flipback      a flip that leaves the list and comes back
                     starts its counter again                        B2 (phase 2) (decision 8)
  E0:F9-reexport     age from generatedAt: a re-export of old data
                     shows fresh prices                              A0
  E0:F9-recompute    statistics recomputed over old scans show fresh
                     prices                                          A0
  E0:F9-other        another market's update makes this market fresh A0
  E0:F9-unknown      unknown provenance is shown as fresh            A0
                     (the four F9 tests: fixed by PR A0, now guards)
  E0:F10-mode        flip price mode posts at an unvalidated resale
                     target                                          A2a (decision 12)
  E0:F10-button      the Flip price button is not named as the
                     original (historical) target                    A2a (decision 12)
  E0:F10-text        the green "Flip: resell at" line reads as a
                     recommendation                                  A2a (decision 12)
  E0:F10-list        the buy list resale price has no expiry (app data
                     days old)                                       A2a (decision 12)
  E0:F10-queue       a Live queue entry with flip mode posts at the
                     stale target                                    A2a (decision 12, F10)

The five E0:F10 tests are normal tests since PR A2a (decision 12: the original
flip target is a reference; flip mode uses it only with the app's fresh evidence
that it still sells; addon/tests/test_flip_resale.py covers every path).

The addon-side A tests feed a Data.lua that still carries a queue price (an
app before PR A1). PR A1 stops exporting those prices (decision 9, app test
E0:A); what the addon does with one it still receives is the precedence work
of PR A2b (phase 2). Decision 10's counter (100 authorised, 100 bought, then a
flip of 4,302: 0 left) needs a counter per market + item + suffix + intent in
the addon: phase 2 (PR B2), not the minimal PR B1.

Run from the repository root:  python -m unittest discover -s addon/tests
"""
import os
import unittest

import test_price_broker as tpb


def e0(reason):
    """A known failure of report 45 (strict). `reason` is "E0:<id> fixed by PR <pr>".
    E0_RUNXFAIL=1 runs them as normal tests (to see why each one fails)."""
    def mark(fn):
        fn.e0_reason = reason
        return fn if os.environ.get("E0_RUNXFAIL") else unittest.expectedFailure(fn)
    return mark


LINEN_FLOOR = """
PriceBrokerForever_AppData = {
  formatVersion = 1, generatedAt = Mock.now - 3600, region = "eu", homeMarket = "pve_horde",
  realms = {}, suffixes = {},
  fields = { "p2", "p8", "p24", "floor", "p50", "max", "grade", "vel", "stack" },
  markets = { pve_horde = { name = "PvE Horde", dataAt = Mock.now - 3600, items = {
      [2589] = { 1200, 1000, 900, 800, 1000, 1500, "A", 10, 20 } }, variants = {} } },
}
"""

QUEUE_AT = ('PriceBrokerForever_AppData.sellQueue = {{ {{ market = "pve_horde", itemID = 2589,'
            ' suffix = "", price = {price}, added = Mock.now - 86400 * 2, name = "Linen Cloth" }} }}')


def live(item, price, quantity=50):
    return (f"Mock.results[{item}] = {{ {{ unitPrice = {price}, quantity = {quantity},"
            " owners = {'Bob'}, numOwnerItems = 0, containsOwnerItem = false,"
            f" timeLeftSeconds = 3600 }} }} Mock.FireEvent('COMMODITY_SEARCH_RESULTS_UPDATED', {item})")


class QueuePriceCase(tpb.BrokerTestCase):
    """Linen Cloth: app 8 h price 1000c, floor 800c; 50 units of others at 500c
    (under the floor): the app's analysis says Wait."""
    app_data = LINEN_FLOOR

    def open_sell_tab(self):
        self.bag(0, 1, 2589, 27, name="Linen Cloth")
        self.lua.execute("Mock.commodity[2589] = true")
        self.open_ah()
        ui = self.ns.UI
        ui.tab.Click(ui.tab)
        return ui


class GuardFloorWaitTest(QueuePriceCase):
    def test_guard_without_queue_the_floor_wait_leaves_the_box_empty(self):
        ui = self.open_sell_tab()
        tpb.FlowTest.select(type("S", (), {"ui": ui})(), "Linen Cloth")
        self.lua.execute(live(2589, 500))
        self.assertTrue(ui.waitSuggested)
        self.assertIsNone(ui.suggested)
        self.assertIsNone(ui.d.money.Get(ui.d.money))


class QueuePriceTest(QueuePriceCase):
    app_extra = QUEUE_AT.format(price=1450)

    def opened(self):
        ui = self.open_sell_tab()                 # the tab opens the queue's first item
        self.lua.execute(live(2589, 500))
        self.assertTrue(ui.selectedQueue)
        return ui

    @e0("E0:A-addon fixed by PR A2b (phase 2)")
    def test_A_queue_price_does_not_hide_the_floor_wait(self):
        """Decision 4: with a Wait, the box stays empty; the recommendation, the
        Wait's reason and the manual price are shown; using it is a choice."""
        ui = self.opened()
        self.assertTrue(ui.waitSuggested)
        self.assertIsNone(ui.d.money.Get(ui.d.money))
        self.assertNotEqual(ui.d.postButton.text, "Post")

    @e0("E0:A-journal fixed by PR A2b (phase 2)")
    def test_A_journal_records_the_wait_not_the_queue_price_as_followed(self):
        """The decision journal keeps what the analysis recommended (WAIT); a post
        at the queue price (typed or kept by the user) is recorded as the
        user's intervention (USER_PRICE), not as the recommendation followed."""
        ui = self.opened()
        ui.SetPrice(ui, 1450, None, True)          # "Use my price": a conscious choice
        ui.DoPost(ui)
        self.assertEqual(len(self.mock.posts), 1)
        db = self.lua.globals().PriceBrokerForeverDB
        ring = db.dj and db.dj.ring
        self.assertTrue(ring and len(ring))
        record = ring[len(ring)]
        self.assertIn("|WAIT|", record)
        self.assertIn("USER_PRICE", record)
        self.assertNotIn("APP_QUEUE_PRICE", record)


# -- D: the units still wanted (Buy.Remaining) -------------------------------------------
class BuyCounterTest(tpb.BrokerTestCase):
    """repro_addon_buycount.py: 100 units of a manual entry bought in full."""

    def setUp(self):
        super().setUp()
        self.lua.globals().ns_ = self.ns
        self.lua.execute("""PriceBrokerForever_AppData.shopping = {
          { market = "pve_horde", itemID = 2589, suffix = "", maxPrice = 40, units = 100,
            resell = 80, source = "list", added = time() - 3600 } }""")
        self.remaining = self.lua.eval("function(e) return ns_.Buy.Remaining(e) end")
        self.assertEqual(self.remaining(self.entry()), 100)
        self.buy(100, 37)
        self.assertEqual(self.remaining(self.entry()), 0)

    def entry(self):
        return self.lua.eval("PriceBrokerForever_AppData.shopping[1]")

    def buy(self, units, price):
        self.lua.execute(f"ns_.Buy.Log(PriceBrokerForever_AppData.shopping[1], {units}, {price});"
                         f" ns_.Buy.Count(PriceBrokerForever_AppData.shopping[1], {units})")

    def load(self, entry_lua):
        """The next Data.lua (after /reload) with this buy list."""
        self.lua.execute(f"PriceBrokerForever_AppData.shopping = {{ {entry_lua} }}")
        self.lua.execute("ns_.Buy.PruneFirstSeen()")

    @e0("E0:D-source fixed by PR B2 (phase 2)")
    def test_D_flip_of_the_same_item_does_not_widen_what_was_bought(self):
        """Decision 10: authorised 100, bought 100, then an automatic flip of
        4,302 of the same market, item and suffix: 0 left."""
        self.load('{ market = "pve_horde", itemID = 2589, suffix = "", maxPrice = 59,'
                  ' units = 4302, resell = 146, source = "flip" }')
        self.assertEqual(self.remaining(self.entry()), 0)

    @e0("E0:D-resave fixed by PR B2 (phase 2)")
    def test_D_resaving_the_manual_entry_does_not_reset_what_was_bought(self):
        """Decision 8: editing the entry (INSERT OR REPLACE writes a new added)
        does not start the count again."""
        self.load('{ market = "pve_horde", itemID = 2589, suffix = "", maxPrice = 40,'
                  ' units = 100, resell = 80, source = "list", added = time() + 1 }')
        self.assertEqual(self.remaining(self.entry()), 0)

    @e0("E0:D-flipback fixed by PR B2 (phase 2)")
    def test_D_flip_back_after_a_load_without_it_does_not_reset(self):
        flip = ('{ market = "pve_horde", itemID = 2592, suffix = "", maxPrice = 500, units = 50,'
                ' resell = 900, source = "flip" }')
        self.load(flip)
        self.buy(50, 450)
        self.assertEqual(self.remaining(self.entry()), 0)
        self.load("")                                    # a load without it
        self.lua.execute("Mock.now = Mock.now + 60")
        self.load(flip)                                  # and back at the next one
        self.assertEqual(self.remaining(self.entry()), 0)

    def test_guard_same_entry_counts_down(self):
        """Guard: the entry itself, unchanged, stays at 0 after its 100."""
        self.load('{ market = "pve_horde", itemID = 2589, suffix = "", maxPrice = 40,'
                  ' units = 100, resell = 80, source = "list", added = time() - 3600 }')
        self.assertEqual(self.remaining(self.entry()), 0)


# -- F9: the age of the app's data -------------------------------------------------------
class DataAgeTest(tpb.BrokerTestCase):
    """UI.DataAgeText (top bar). generatedAt is when Data.lua was written; the
    data are as old as the market's scans (report 45 F9)."""

    def age_text(self, markets_lua, generated="Mock.now - 60"):
        self.lua.execute(f"PriceBrokerForever_AppData.generatedAt = {generated};"
                         f" for k, v in pairs({markets_lua}) do"
                         " for f, x in pairs(v) do PriceBrokerForever_AppData.markets[k][f] = x end end")
        app = self.lua.eval("PriceBrokerForever_AppData")
        return self.ns.UI.DataAgeText("PvE Horde", app, None, self.lua.eval("Mock.now"))

    def test_guard_old_export_is_stale(self):
        text = self.age_text("{ pve_horde = { dataAt = Mock.now - 3 * 86400 } }",
                             generated="Mock.now - 3 * 86400")
        self.assertIn("[!]", text)

    def test_F9_reexport_of_old_data_is_stale(self):
        text = self.age_text("{ pve_horde = { dataAt = Mock.now - 3 * 86400,"
                             " marketSnapshotAt = Mock.now - 3 * 86400 } }")
        self.assertIn("[!]", text)

    def test_F9_recompute_over_old_scans_is_stale(self):
        text = self.age_text("{ pve_horde = { dataAt = Mock.now - 120,"
                             " marketSnapshotAt = Mock.now - 3 * 86400 } }")
        self.assertIn("[!]", text)

    def test_F9_another_market_update_does_not_freshen_this_one(self):
        text = self.age_text("{ pve_horde = { dataAt = Mock.now - 3 * 86400,"
                             " marketSnapshotAt = Mock.now - 3 * 86400 },"
                             " pvp_horde = { dataAt = Mock.now - 120, marketSnapshotAt = Mock.now - 600 } }")
        self.assertIn("[!]", text)

    def test_F9_unknown_provenance_is_not_fresh(self):
        """No scan time and no dataAt: the age is unknown, never 'fresh'."""
        text = self.age_text("{ pve_horde = { dataAt = 0 } }")
        self.assertTrue("[!]" in text or "[?]" in text or "unknown" in text.lower(), text)


# -- F10: the flip resale price (Data:FlipPrice) -----------------------------------------
class FlipCase(tpb.BrokerTestCase):
    """Linen Cloth bought in Broker Buy 10 days ago to resell at 1350c (the
    original target, never validated since); the app's 8 h price is 1000c."""
    app_data = tpb.APP_DATA + tpb.SHOPPING

    def setUp(self):
        super().setUp()
        self.bag(0, 1, 2589, 20, name="Linen Cloth")
        self.lua.execute("Mock.commodity[2589] = true")
        self.lua.execute("""PriceBrokerForeverDB.buyLog[1] = { at = time() - 10 * 86400,
            itemID = 2589, quantity = 20, unitPrice = 800, resell = 1350, market = "pve_horde" }
            PriceBrokerForever_AppData.shopping = {}""")
        self.open_ah()
        self.ui = self.ns.UI
        self.data = self.ns.Data

    def select_linen(self):
        ui = self.ui
        ui.tab.Click(ui.tab)
        tpb.FlowTest.select(type("S", (), {"ui": ui})(), "Linen Cloth")
        return ui


class FlipPriceTest(FlipCase):
    def test_guard_the_bought_target_is_still_known(self):
        """Guard: the original target is kept (history, conscious manual use)."""
        price, source, check = self.data.FlipPrice(self.data, 2589, "", "pve_horde")
        self.assertEqual((price, source), (1350, "bought"))
        self.assertFalse(check.ok)                 # a reference, not validated

    def test_F10_flip_mode_does_not_post_at_an_unvalidated_target(self):
        """Decision 12: without recent support the original target is not the
        recommended price; flip mode falls back to the current recommendation."""
        self.lua.globals().PriceBrokerForeverDB.settings.priceMode = "flip"
        ui = self.select_linen()
        self.assertNotEqual(ui.d.money.Get(ui.d.money), 1350)

    def test_F10_flip_price_button_names_the_original_target(self):
        """Manual use stays possible, named for what it is: the original target."""
        ui = self.select_linen()
        ui.d.flipButton.Click(ui.d.flipButton)
        self.assertEqual(ui.d.money.Get(ui.d.money), 1350)
        self.assertIn("original", ui.d.vsApp.text.lower())

    def test_F10_green_line_is_not_a_resale_recommendation(self):
        ui = self.select_linen()
        self.assertNotIn("Flip: resell at", ui.d.owned.text)
        self.assertIn("original target", ui.d.owned.text.lower())

    def test_F10_buy_list_resale_price_expires_with_old_data(self):
        """The resale price of the app's buy list has no age of its own: with
        app data three days old it is not offered as a recommendation."""
        self.lua.execute("""PriceBrokerForeverDB.buyLog = {}
            PriceBrokerForever_AppData.generatedAt = time() - 3 * 86400
            for _, m in pairs(PriceBrokerForever_AppData.markets) do m.dataAt = time() - 3 * 86400 end
            PriceBrokerForever_AppData.shopping = { { market = "pve_horde", itemID = 2589,
              suffix = "", maxPrice = 900, units = 30, resell = 1200, source = "flip" } }""")
        # PR A2a: the price stays known as the original target (a reference), but
        # it is not validated, so it is not offered as the recommendation
        price, source, check = self.data.FlipPrice(self.data, 2589, "", "pve_horde")
        self.assertEqual((price, source), (1200, "list"))
        self.assertFalse(check.ok)
        self.lua.globals().PriceBrokerForeverDB.settings.priceMode = "flip"
        ui = self.select_linen()
        self.assertNotEqual(ui.d.money.Get(ui.d.money), 1200)


class FlipQueueTest(FlipCase):
    app_data = tpb.APP_DATA + tpb.SHOPPING + (
        'PriceBrokerForever_AppData.sellQueue = { { market = "pve_horde", itemID = 2589,'
        ' suffix = "", added = 1767225600 - 600, name = "Linen Cloth" } }')

    def test_F10_live_queue_entry_in_flip_mode_does_not_post_at_the_stale_target(self):
        """Report 45 F10: a queue entry without a price (Live) with the addon's
        flip mode still posts at the resale target; A1 cannot fix it."""
        self.lua.globals().PriceBrokerForeverDB.settings.priceMode = "flip"
        ui = self.ui
        ui.tab.Click(ui.tab)                       # opens the queue's first item
        self.assertTrue(ui.selectedQueue)
        self.assertEqual(ui.selected.name, "Linen Cloth")
        self.assertNotEqual(ui.d.money.Get(ui.d.money), 1350)


if __name__ == "__main__":
    unittest.main()
