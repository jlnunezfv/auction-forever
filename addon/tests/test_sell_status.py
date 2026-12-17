"""10G.2-F1 review P0-110: the post status line under Post says Listed or
Refused only when the answer of the auction house is this post's beyond
doubt; otherwise it says sent, waiting or not confirmed (unknown).

Same attribution rules as the post log (Post.NoteAuctionID idMatch "single")
and the journal (Journal.AuctionError)."""
import unittest

import test_price_broker as tpb


class PostStatusTest(tpb.BrokerTestCase):
    def setUp(self):
        tpb.BrokerTestCase.setUp(self)
        self.bag(0, 1, 2589, 20, name="Linen Cloth")
        self.bag(1, 3, 2592, 4, name="Wool Cloth")
        self.bag(2, 1, 1234, 1, name="Old Sword")
        self.lua.execute("Mock.classes[1234] = 2; Mock.commodity[2589] = true; Mock.commodity[2592] = true")
        self.open_ah()
        self.ui = self.ns.UI
        self.ui.tab.Click(self.ui.tab)

    select = tpb.FlowTest.select

    def post(self, name="Linen Cloth", qty="10"):
        self.select(name)
        d = self.ui.d
        d.qty.SetText(d.qty, qty)
        d.postButton.Click(d.postButton)

    def status(self):
        return self.ui.d.status.text

    def state(self):
        return self.ui.postWatch.state

    def created(self, auction_id):
        self.lua.execute(f'Mock.FireEvent("AUCTION_HOUSE_AUCTION_CREATED", {auction_id})')

    def error(self):
        self.lua.execute('Mock.FireEvent("AUCTION_HOUSE_SHOW_ERROR", 3)')

    def test_single_post_listed(self):
        self.post()
        self.assertEqual(self.state(), "sent")
        self.assertIn("[...]", self.status())
        self.assertIn("Sent 10 x Linen Cloth: waiting for the auction house.", self.status())
        self.created(501)
        self.assertEqual(self.state(), "listed")
        self.assertIn("[OK]", self.status())
        self.assertIn("Listed 10 x Linen Cloth at", self.status())

    def test_foreign_post_makes_the_created_auction_unknown(self):
        self.post()
        self.ns.Post.foreignAt = self.lua.eval("Mock.now")   # the Blizzard tab or another addon posted
        self.created(502)
        self.assertEqual(self.state(), "unknown")
        self.assertIn("[?]", self.status())
        self.assertIn("may be another post", self.status())
        self.assertNotIn("Listed", self.status())

    def test_created_auction_of_an_earlier_post_does_not_list_this_one(self):
        self.post(qty="10")                                # post A
        self.post(qty="5")                                 # post B, watched now
        self.created(601)                                  # the oldest waiting (A) gets it
        self.assertEqual(self.state(), "sent")
        log = self.lua.globals().PriceBrokerForeverDB.postLog
        self.assertEqual((log[1].auctionID, log[2].auctionID), (601, None))
        self.created(602)                                  # B gets an id, but only as a guess (fifo)
        self.assertEqual(log[2].idMatch, "fifo")
        self.assertEqual(self.state(), "unknown")
        self.assertNotIn("Listed", self.status())

    def test_error_with_only_this_post_waiting_is_a_failure(self):
        self.post()
        self.error()
        self.assertEqual(self.state(), "failed")
        self.assertIn("[X]", self.status())
        self.assertIn("error just after 10 x Linen Cloth: it was probably not listed", self.status())

    def test_error_during_a_purchase_is_not_attributed(self):
        self.post()
        self.ns.Buy.inflight = self.lua.eval("{}")
        self.error()
        self.assertEqual(self.state(), "unknown")
        self.assertIn("may concern 10 x Linen Cloth or another action", self.status())

    def test_error_with_two_posts_waiting_is_not_attributed(self):
        self.post(qty="10")
        self.post(qty="5")
        self.error()
        self.assertEqual(self.state(), "unknown")

    def test_error_after_the_post_was_listed_changes_nothing(self):
        self.post()
        self.created(503)
        self.error()
        self.assertEqual(self.state(), "listed")

    def test_no_answer_within_the_window_becomes_unknown(self):
        self.post()
        self.lua.execute("Mock.now = Mock.now + 30")
        self.ui.CheckPostStatus(self.ui)
        self.assertEqual(self.state(), "sent")
        self.lua.execute("Mock.now = Mock.now + 31")
        self.ui.CheckPostStatus(self.ui)
        self.assertEqual(self.state(), "unknown")
        self.assertIn("no answer from the auction house", self.status())
        self.created(504)                                  # too late to be sure: stays unknown
        self.assertEqual(self.state(), "unknown")

    def test_dialog_accepted_then_listed(self):
        self.mock.needsConfirmation = True
        self.select("Old Sword")
        self.ui.SetPrice(self.ui, 25000, None, True)
        self.ui.d.postButton.Click(self.ui.d.postButton)
        self.assertEqual(self.state(), "dialog")
        self.assertIn("Confirm the post in the game's dialog.", self.status())
        self.lua.execute("StaticPopupDialogs.AUCTION_HOUSE_POST_WARNING.OnAccept()")
        self.assertEqual(self.state(), "sent")
        self.assertIn("Sent 1 x Old Sword", self.status())
        self.created(505)
        self.assertEqual(self.state(), "listed")

    def test_dialog_cancelled_becomes_not_posted(self):
        self.mock.needsConfirmation = True
        self.select("Old Sword")
        self.ui.SetPrice(self.ui, 25000, None, True)
        self.ui.d.postButton.Click(self.ui.d.postButton)
        self.lua.execute("StaticPopupDialogs.AUCTION_HOUSE_POST_WARNING.OnCancel()")
        self.ui.CheckPostStatus(self.ui)
        self.assertEqual(self.state(), "unknown")
        self.assertIn("Not posted", self.status())

    def test_refused_by_post(self):
        self.select("Linen Cloth")
        d = self.ui.d
        d.qty.SetText(d.qty, "0")
        d.postButton.Click(d.postButton)
        self.assertEqual(self.state(), "refused")
        self.assertEqual(len(self.mock.posts), 0)


class QueueStatusTest(tpb.BrokerTestCase):
    app_data = tpb.APP_DATA + """
PriceBrokerForever_AppData.sellQueue = {
  { market = "pve_horde", itemID = 2592, suffix = "", units = 4, added = 1767225000, name = "Wool Cloth" },
  { market = "pve_horde", itemID = 2589, suffix = "", added = 1767225000, name = "Linen Cloth" } }
"""

    def setUp(self):
        tpb.BrokerTestCase.setUp(self)
        self.bag(0, 1, 2589, 20, name="Linen Cloth")
        self.bag(1, 3, 2592, 4, name="Wool Cloth")
        self.bag(2, 1, 1234, 1, name="Old Sword")
        self.lua.execute("Mock.classes[1234] = 2; Mock.commodity[2589] = true; Mock.commodity[2592] = true")
        self.open_ah()
        self.ui = self.ns.UI
        self.ui.tab.Click(self.ui.tab)

    select = tpb.FlowTest.select

    def test_status_stays_with_the_posted_item_when_the_queue_moves_on(self):
        self.assertEqual(self.ui.selected.name, "Wool Cloth")
        d = self.ui.d
        d.postButton.Click(d.postButton)
        self.assertEqual(self.ui.selected.name, "Linen Cloth")     # the queue opened the next item
        self.assertIn("Sent 4 x Wool Cloth", d.status.text)
        self.lua.execute('Mock.FireEvent("AUCTION_HOUSE_AUCTION_CREATED", 701)')
        self.assertIn("Listed 4 x Wool Cloth", d.status.text)
        self.assertNotIn("Linen", d.status.text)

    def queue_post_through_dialog(self):
        self.mock.needsConfirmation = True
        d = self.ui.d
        d.postButton.Click(d.postButton)                    # Wool Cloth, waits for the game's dialog
        self.assertEqual(self.ui.postWatch.state, "dialog")
        self.lua.execute("StaticPopupDialogs.AUCTION_HOUSE_POST_WARNING.OnAccept()")
        self.assertEqual(self.ui.selected.name, "Linen Cloth")     # the queue moved on
        self.assertIn("Sent 4 x Wool Cloth", d.status.text)
        self.mock.needsConfirmation = False

    def test_refused_post_after_a_dialog_post_of_the_queue_is_not_left_sending(self):
        """Review B1: AfterPost of a dialog post left UI.advanced set."""
        self.queue_post_through_dialog()
        d = self.ui.d
        d.qty.SetText(d.qty, "0")
        d.postButton.Click(d.postButton)
        self.assertEqual(self.ui.postWatch.state, "refused")
        self.assertNotIn("Sending", d.status.text)

    def test_sent_post_after_a_dialog_post_of_the_queue_is_listed(self):
        """Review B1: the next post was stuck at "Sending..." even once listed."""
        self.queue_post_through_dialog()
        self.lua.execute('Mock.FireEvent("AUCTION_HOUSE_AUCTION_CREATED", 801)')   # Wool Cloth's
        rows = self.ui.bagList.rows
        others = next(rows[i] for i in range(1, len(rows) + 1)
                      if rows[i].entry and rows[i].entry.text == "Other bag items")
        others.Click(others)                                # open the bags outside the queue
        self.select("Old Sword")                            # not in the sell queue
        d = self.ui.d
        self.ui.SetPrice(self.ui, 25000, None, True)
        d.postButton.Click(d.postButton)                    # sent at once
        self.assertEqual(self.ui.postWatch.state, "sent")
        self.assertIn("Sent 1 x Old Sword", d.status.text)
        self.lua.execute('Mock.FireEvent("AUCTION_HOUSE_AUCTION_CREATED", 802)')
        self.assertEqual(self.ui.postWatch.state, "listed")
        self.assertIn("Listed 1 x Old Sword", d.status.text)

    def test_error_result_without_a_log_entry_is_unknown(self):
        """Review B3: no post log entry -> unknown; answered -> nil."""
        w = self.lua.eval('{ state = "sent" }')
        self.assertEqual(self.ui.PostErrorResult(w), "unknown")
        w.entry = self.lua.eval("{ auctionID = 9 }")
        self.assertIsNone(self.ui.PostErrorResult(w))

    def test_queue_units_are_the_recommended_quantity_and_your_terms_never_rewrite_it(self):
        """Review P1-111: the box keeps the recommendation (queue units, Settings duration)."""
        d = self.ui.d
        self.assertEqual(self.ui.selected.name, "Wool Cloth")
        self.assertIn("SELL|r 4 at", d.decision.text)
        self.assertIn("(units from your sell queue)", d.decision.text)
        before = d.decision.text
        d.qty.SetText(d.qty, "2")
        self.ui.RefreshTotals(self.ui)
        d.durButtons[4].Click(d.durButtons[4])             # 24 h for this post only
        self.ui.SetPrice(self.ui, 12345, "your price", True)
        self.assertEqual(d.decision.text, before)
        self.assertIn("Chance not estimated for 2 at M(12345)", d.notes.text)


class TicketSemanticsTest(tpb.BrokerTestCase):
    def setUp(self):
        tpb.BrokerTestCase.setUp(self)
        self.bag(0, 1, 2589, 27, name="Linen Cloth")
        self.lua.execute("Mock.commodity[2589] = true")
        self.open_ah()
        self.ui = self.ns.UI
        self.ui.tab.Click(self.ui.tab)

    select = tpb.FlowTest.select

    def test_bag_quantity_is_not_shown_as_recommended(self):
        self.select("Linen Cloth")
        d = self.ui.d
        self.assertIsNone(self.ui.RecommendedQuantity(self.ui))
        self.assertEqual(d.qty.text, "27")                 # the ticket's default only
        self.assertNotIn("27", d.decision.text)

    def test_typed_price_keeps_the_recommendation(self):
        self.select("Linen Cloth")
        d = self.ui.d
        before = d.decision.text
        self.ui.SetPrice(self.ui, 777, "an auction you clicked", True)
        self.assertEqual(d.decision.text, before)
        self.assertIn("From an auction you clicked", d.vsApp.text)
        self.assertEqual(self.ui.suggested, 1000)

    def test_ticket_chance_states_its_terms_and_gear_history_is_not_a_chance(self):
        settings = self.lua.eval("{ sellWithin = 8, duration = 3 }")
        e = self.lua.eval("{ rec = 1000, stack = 1, c8 = 0.5, l8 = 2, cs = 'model' }")
        text, color = self.ui.TicketChance(e, 1000, 1, settings)
        self.assertIn("Chance for this post (1 at M(1000), 24 h listing)", text)
        self.assertIn("estimated", text)
        self.assertEqual(color, "info")
        gear = self.lua.eval("{ gpr = 1000, rec = 1000, stack = 1, c8 = 0.4, cs = 'variant+own' }")
        text, color = self.ui.TicketChance(gear, 900, 1, self.lua.eval("{ sellWithin = 8 }"))
        self.assertIn("Chance not estimated for this price; this item + suffix sold 40 %", text)
        self.assertNotIn("Chance for this post", text)

    def test_hidden_warnings_stay_reachable(self):
        ctx = self.lua.eval("""{ entry = { max = 100, d24 = 5, rec = 1000, stack = 1, c8 = 0.5, cs = 'model' },
            price = 200, quantity = 50, mine = 3, problem = "No price file", settings = { sellWithin = 8 } }""")
        notes, text = self.ui.TicketNotes(ctx)
        self.assertEqual(len(notes), 4)
        self.assertTrue(notes[1].text.startswith("[X] No price file"))
        self.assertTrue(notes[2].text.startswith("[!] Above the app's maximum"))
        self.assertTrue(notes[3].text.startswith("[!] 50 is more than"))
        self.assertEqual(notes[4].text, "2 more notes: hover here to read them all.")
        for part in ("No price file", "maximum", "50 is more than", "You have 3 listed", "Chance"):
            self.assertIn(part, text)
        # a hidden warning is flagged on the last line
        ctx.problem = None
        ctx.age = 200000
        ctx.mine = 0
        ctx.price = 200
        self.ui.MAX_NOTES = 2
        notes, _ = self.ui.TicketNotes(ctx)
        self.assertTrue(notes[2].text.startswith("[!] 3 more notes"))
        self.assertEqual(notes[2].color, "warning")


if __name__ == "__main__":
    unittest.main()
