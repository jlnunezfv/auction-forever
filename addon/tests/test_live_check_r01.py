"""Review R-01 (PO 20-12): no provisional automatic price while the live
market is checked for an item whose flip target is not supported.

PR A2a made the flip price mode fall back to the Smart recommendation when the
flip's original target has no recent support. But the Smart price is filled in
at once, before the auction house search answers: for the Earthroot lot (target
146c, app evidence low_volume checked at 145c, app price 145c, floor 82c,
cheapest auction 50c) the box showed 145c and Post was enabled until the search
ended, almost the price just discarded.

Now, for an item with an original flip target that is not supported (not
selling recently, or it cannot be checked), in the flip and Smart price modes:
- while the search runs: no automatic price, "Checking live market...", Post
  cannot be clicked without a typed price;
- when it answers: the definitive recommendation (here WAIT);
- when it gives no answer in Search.TIMEOUT seconds: "Could not check the live
  market", still no automatic price;
- a price you type (or the Flip price button) stays yours, and a late answer
  never overwrites it;
- the journal records the open check (FLIP_TARGET_UNSUPPORTED,
  SEARCH_INCOMPLETE).
Items without a flip target, a supported target, and the App mode keep their
behaviour (Undercut mode is covered too: independent review P1-1).

Run from the repository root:  python -m unittest discover -s addon/tests
"""
import unittest

import test_price_broker as tpb
from test_flip_resale import EARTHROOT, tpb_live

EARTHROOT_ID = 2449


def typed(ui, copper):
    """You type a price in the copper box (as the game does: userInput true)."""
    box = ui.d.money.copper
    ui.d.money.gold.SetText(ui.d.money.gold, "")
    ui.d.money.silver.SetText(ui.d.money.silver, "")
    box.SetText(box, str(copper))
    box.scripts.OnTextChanged(box, True)


class EarthrootLiveCheckCase(tpb.BrokerTestCase):
    """200 Earthroot in the bags, bought in Broker Buy to resell at 146c."""
    app_data = EARTHROOT
    mode = "flip"

    def setUp(self):
        super().setUp()
        self.bag(0, 1, EARTHROOT_ID, 200, name="Earthroot")
        self.bag(0, 2, 2589, 20, name="Linen Cloth")
        self.lua.execute(f"Mock.commodity[{EARTHROOT_ID}] = true; Mock.commodity[2589] = true")
        # Linen Cloth: an item without a flip target (app 8 h price 1000c)
        self.lua.execute("PriceBrokerForever_AppData.markets.pve_horde.items[2589] ="
                         ' { 1200, 1000, 900, 800, 1000, 1500, "A", 12.5, 20 }')
        self.lua.execute(f"""PriceBrokerForeverDB.buyLog[1] = {{ at = time() - 3600,
            itemID = {EARTHROOT_ID}, quantity = 4302, unitPrice = 59, resell = 146,
            market = "pve_horde" }}""")
        self.open_ah()
        self.ui = self.ns.UI
        self.db = self.lua.globals().PriceBrokerForeverDB
        self.db.settings.priceMode = self.mode

    def select(self, name):
        ui = self.ui
        if not ui.panel or not ui.panel.shown:
            ui.tab.Click(ui.tab)
        return tpb.FlowTest.select(type("S", (), {"ui": ui})(), name)

    def answer(self, price=50, item=EARTHROOT_ID):
        self.lua.execute(tpb_live(item, price))

    def timeout(self):
        self.lua.execute(f"Mock.now = Mock.now + {self.ns.Search.TIMEOUT}; Mock.RunTimers()")

    def price(self):
        return self.ui.d.money.Get(self.ui.d.money)

    def post_enabled(self):
        return self.ui.d.postButton.enabled


class EarthrootSequenceTest(EarthrootLiveCheckCase):
    def test_1_to_7_the_earthroot_sequence(self):
        # 1-3: target 146c, evidence low_volume (checked at 145c), app price 145c
        target, _src, check = self.ns.Data.FlipPrice(self.ns.Data, EARTHROOT_ID, "", "pve_horde")
        self.assertEqual(target, 146)
        self.assertEqual((check.status, check.state), ("unsupported", "low_volume"))
        entry = self.ns.Data.Entry(self.ns.Data, EARTHROOT_ID, "", "pve_horde")
        self.assertEqual(self.ns.Data.AppPrice(entry, 8)[0], 145)
        # 4: the auctions not read yet
        ui = self.ui
        self.select("Earthroot")
        self.assertEqual(self.ns.Search.current.state, "searching")
        # 5: the automatic price stays empty while it waits
        self.assertIsNone(self.price())
        self.assertEqual(ui.liveCheck, "pending")
        self.assertTrue(ui.d.reason.text.startswith("Why: Checking live market..."))
        self.assertIn("original target of the flip (M(146)) not used: not selling recently",
                      ui.d.reason.text)
        self.assertEqual(ui.d.decision.text, "Checking live market...")
        self.assertIsNone(ui.suggested)
        self.assertFalse(self.post_enabled())
        self.assertEqual(ui.d.postButton.text, "Checking...")
        # ... and a click on Post sends nothing, at 145c or any price
        ui.DoPost(ui)
        self.assertEqual(len(self.mock.posts), 0)
        # 6: the market answers (cheapest auction 50c)
        self.answer(50)
        # 7: WAIT (floor 82c above the cheapest), never 145c nor 146c
        self.assertIsNone(ui.liveCheck)
        self.assertTrue(ui.waitSuggested)
        self.assertIsNone(self.price())
        self.assertIn("WAIT", ui.d.decision.text)
        self.assertFalse(self.post_enabled())
        ui.DoPost(ui)
        self.assertEqual(len(self.mock.posts), 0)

    def test_no_post_at_145_during_the_interval_even_with_the_suggested_button(self):
        ui = self.ui
        self.select("Earthroot")
        ui.d.suggestedButton.Click(ui.d.suggestedButton)
        self.assertIsNone(self.price())
        self.assertFalse(self.post_enabled())

    def test_the_wait_is_journaled_after_the_open_check(self):
        ui = self.ui
        self.select("Earthroot")
        rec = ui.journalRec
        self.assertEqual(rec.rk, "NONE")
        self.assertIsNone(rec.rp)
        codes = self.ns.Journal.Codes(rec.reason, rec.codes)
        self.assertIn("FLIP_TARGET_UNSUPPORTED", codes)
        self.assertIn("SEARCH_INCOMPLETE", codes)
        self.answer(50)
        self.assertEqual(ui.journalRec.rk, "WAIT")
        self.assertNotIn("SEARCH_INCOMPLETE", self.ns.Journal.Codes(ui.journalRec.reason) or "")


class TimeoutTest(EarthrootLiveCheckCase):
    def test_no_answer_says_the_market_could_not_be_checked(self):
        ui = self.ui
        self.select("Earthroot")
        self.lua.execute("Mock.RunTimers()")           # the timer fires early: nothing yet
        self.assertEqual(self.ns.Search.current.state, "searching")
        self.timeout()
        self.assertEqual(self.ns.Search.current.state, "timeout")
        self.assertEqual(ui.liveCheck, "failed")
        self.assertIsNone(self.price())
        self.assertIn("Could not check the live market", ui.d.reason.text)
        self.assertIn("no automatic price", ui.d.decision.text)
        self.assertEqual(ui.d.state.text, "no answer: click Refresh")
        self.assertFalse(self.post_enabled())
        self.assertIn("SEARCH_INCOMPLETE", self.ns.Journal.Codes(ui.journalRec.reason))

    def test_a_late_answer_still_gives_the_definitive_recommendation(self):
        ui = self.ui
        self.select("Earthroot")
        self.timeout()
        self.answer(50)
        self.assertIsNone(ui.liveCheck)
        self.assertTrue(ui.waitSuggested)

    def test_timeout_never_touches_a_finished_or_replaced_search(self):
        search = self.ns.Search
        self.select("Earthroot")
        self.answer(50)
        s = search.current
        self.lua.execute(f"Mock.now = Mock.now + {search.TIMEOUT}")
        self.assertFalse(search.CheckTimeout(s))
        self.assertEqual(s.state, "done")
        self.select("Linen Cloth")
        self.assertFalse(search.CheckTimeout(s, s.startedAt + 3600))


class ManualPriceTest(EarthrootLiveCheckCase):
    def test_a_typed_price_can_be_posted_and_a_late_answer_keeps_it(self):
        ui = self.ui
        self.select("Earthroot")
        typed(ui, 70)
        self.assertEqual(self.price(), 70)
        self.assertTrue(self.post_enabled())
        self.answer(50)
        self.assertEqual(self.price(), 70)              # never overwritten
        self.assertTrue(ui.waitSuggested)               # the definitive recommendation shown
        self.assertIn("WAIT", ui.d.decision.text)
        ui.DoPost(ui)
        self.assertEqual(len(self.mock.posts), 1)
        self.assertEqual(self.mock.posts[1].price, 70)

    def test_posting_a_typed_price_during_the_check_is_an_override(self):
        ui = self.ui
        self.select("Earthroot")
        typed(ui, 70)
        ui.DoPost(ui)
        self.assertEqual(len(self.mock.posts), 1)
        ring = self.db.dj.ring
        names = list(self.ns.Journal.FIELDS.values())
        r = dict(zip(names, ring[len(ring)].split("|")))
        self.assertEqual((r["a"], r["rk"], r["rp"], r["ap"]), ("OVERRIDE", "NONE", "", "70"))
        self.assertIn("SEARCH_INCOMPLETE", r["rc"])
        self.assertIn("FLIP_TARGET_UNSUPPORTED", r["rc"])

    def test_flip_price_button_is_a_conscious_choice_kept_after_the_answer(self):
        ui = self.ui
        self.select("Earthroot")
        ui.d.flipButton.Click(ui.d.flipButton)
        self.assertEqual(self.price(), 146)
        self.assertIn("From the original target of the flip", ui.d.vsApp.text)
        self.assertIn("no suggestion to compare", ui.d.vsApp.text)
        self.answer(50)
        self.assertEqual(self.price(), 146)
        self.assertTrue(ui.waitSuggested)
        self.assertEqual(ui.d.vsApp.text, "Your price: the recommendation is WAIT.")


class PathsTest(EarthrootLiveCheckCase):
    def test_an_answer_for_the_previous_item_is_never_used(self):
        """Fast switch: Earthroot, then Linen; Earthroot's late answer is ignored
        and never prices Linen; Linen (no flip target) keeps its usual price."""
        ui = self.ui
        self.select("Earthroot")
        self.select("Linen Cloth")
        self.assertIsNone(ui.liveCheck)
        self.assertEqual(self.price(), 1000)            # no flip target: today's behaviour
        self.answer(50)                                 # Earthroot's answer, late
        self.assertEqual(self.ns.Search.current.state, "searching")
        self.assertEqual(self.price(), 1000)
        self.select("Earthroot")                        # back: a new check
        self.assertIsNone(self.price())
        self.assertEqual(ui.liveCheck, "pending")

    def test_live_sell_queue_entry_has_no_provisional_price(self):
        """A Live sell queue entry (no price), selected when the tab opens."""
        self.lua.execute(f'PriceBrokerForever_AppData.sellQueue = {{ {{ market = "pve_horde",'
                         f' itemID = {EARTHROOT_ID}, suffix = "",'
                         ' added = Mock.now - 600, name = "Earthroot" } }')
        ui = self.ui
        ui.tab.Click(ui.tab)
        self.assertTrue(ui.selectedQueue)
        self.assertEqual(ui.selected.itemID, EARTHROOT_ID)
        self.assertIsNone(self.price())
        self.assertFalse(self.post_enabled())
        self.answer(50)
        self.assertTrue(ui.waitSuggested)

    def test_an_old_queue_price_is_not_a_provisional_price_either(self):
        """An older app's Data.lua still carries a queue price (the app no longer
        sends one since PR A1): it is not offered while the market is checked."""
        self.lua.execute(f'PriceBrokerForever_AppData.sellQueue = {{ {{ market = "pve_horde",'
                         f' itemID = {EARTHROOT_ID}, suffix = "", price = 145,'
                         ' added = Mock.now - 600, name = "Earthroot" } }')
        ui = self.ui
        ui.tab.Click(ui.tab)
        self.assertEqual(ui.selected.itemID, EARTHROOT_ID)
        self.assertIsNone(self.price())
        self.assertFalse(self.post_enabled())

    def test_next_queue_item_after_a_post_has_no_provisional_price(self):
        """Automatic selection of the next item of the queue (autoNext)."""
        self.lua.execute('PriceBrokerForever_AppData.sellQueue = { { market = "pve_horde",'
                         ' itemID = 2589, suffix = "", added = Mock.now - 900, name = "Linen Cloth" },'
                         f' {{ market = "pve_horde", itemID = {EARTHROOT_ID}, suffix = "",'
                         ' added = Mock.now - 600, name = "Earthroot" } }')
        ui = self.ui
        ui.tab.Click(ui.tab)
        self.assertEqual(ui.selected.itemID, 2589)
        self.assertEqual(self.price(), 1000)
        ui.DoPost(ui)
        self.lua.execute("Mock.RunTimers()")
        self.assertEqual(ui.selected.itemID, EARTHROOT_ID)
        self.assertIsNone(self.price())
        self.assertEqual(ui.liveCheck, "pending")


class SmartModeTest(EarthrootLiveCheckCase):
    mode = "smart"

    def test_smart_mode_waits_for_the_live_market_too(self):
        self.select("Earthroot")
        self.assertIsNone(self.price())
        self.assertEqual(self.ui.liveCheck, "pending")
        self.answer(50)
        self.assertTrue(self.ui.waitSuggested)


class UndercutModeTest(EarthrootLiveCheckCase):
    """Independent review P1-1: Undercut mode also needs the live auctions;
    before they answer it fell back to the app's 145c ("no other auctions")."""
    mode = "undercut"

    def test_undercut_mode_waits_for_the_live_market_too(self):
        ui = self.ui
        self.select("Earthroot")
        self.assertIsNone(self.price())
        self.assertEqual(ui.liveCheck, "pending")
        self.assertFalse(self.post_enabled())
        ui.DoPost(ui)
        self.assertEqual(len(self.mock.posts), 0)
        self.answer(50)
        self.assertIsNone(ui.liveCheck)
        self.assertNotEqual(self.price(), 145)


class AppModeTest(EarthrootLiveCheckCase):
    mode = "app"

    def test_app_mode_is_your_explicit_choice_and_is_unchanged(self):
        self.select("Earthroot")
        self.assertIsNone(self.ui.liveCheck)
        self.assertEqual(self.price(), 145)


class SupportedTargetTest(EarthrootLiveCheckCase):
    def test_a_supported_target_needs_no_live_check(self):
        self.lua.execute(f"local e = PriceBrokerForever_AppData.markets.pve_horde.items[{EARTHROOT_ID}];"
                         ' e[10], e[11] = "supported", 150')
        self.select("Earthroot")
        self.assertIsNone(self.ui.liveCheck)
        self.assertEqual(self.price(), 146)


class LiveCheckRuleTest(EarthrootLiveCheckCase):
    def test_the_rule(self):
        live = self.ns.Data.LiveCheck
        t = self.lua.table
        ok, bad = t(ok=True), t(ok=False)
        flip, smart, app, under = t(priceMode="flip"), t(priceMode="smart"), t(priceMode="app"), \
            t(priceMode="undercut")
        self.assertIsNone(live(None, None, flip, "searching"))          # not a flip
        self.assertIsNone(live(146, ok, flip, "searching"))             # supported
        self.assertEqual(live(146, bad, flip, "waiting"), "pending")
        self.assertEqual(live(146, bad, flip, "searching"), "pending")
        self.assertEqual(live(146, None, smart, "searching"), "pending")  # cannot be checked
        self.assertEqual(live(146, bad, flip, "timeout"), "failed")
        self.assertEqual(live(146, bad, flip, None), "failed")          # no search of it
        self.assertIsNone(live(146, bad, flip, "done"))
        self.assertIsNone(live(146, bad, app, "searching"))
        self.assertEqual(live(146, bad, under, "searching"), "pending")


if __name__ == "__main__":
    unittest.main()
