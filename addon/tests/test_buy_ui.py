"""10G.2-F2: the redesigned Buy tab (BuyUI.lua, docs/audit/36).

Three kinds of tests:
  * golden behaviour: the same purchase driven through the new buttons and
    through Buy:Start / Buy:Confirm / Buy.Resolve directly leaves exactly
    the same game calls, buy trace, buy log, unit counters and open purchase;
  * purchase safety: every safeguard of Buy.lua still holds when the player
    uses the screen (a dimmed button is extra, never instead of a check);
  * layout: every state of the three columns fits 786 x 480 with nothing
    drawn over anything else.
"""

import os
import unittest

import test_price_broker as tpb
from layout import Layout

PANEL = (786, 480)
PREVIEW = os.environ.get("BUY_UI_PREVIEW")   # a folder: draw each state there

SNAP = """
function(db, mock)
  local function copy(x, skip)
    if type(x) ~= "table" then return x end
    local out = {}
    for k, v in pairs(x) do
      if not (skip and skip[k]) then out[k] = copy(v, skip) end
    end
    return out
  end
  local times = { at = true, sentAt = true, t = true, ts = true }
  return { purchases = copy(mock.purchases), trace = copy(db.buyTrace, times),
           log = copy(db.buyLog, times), count = copy(db.buyCount, times), open = copy(db.buyOpen, times) }
end
"""


def plain(v):
    """Lua table -> Python (lists for 1..n keys, dicts otherwise)."""
    if hasattr(v, "keys"):
        keys = list(v.keys())
        if keys and all(isinstance(k, int) for k in keys) and sorted(keys) == list(range(1, len(keys) + 1)):
            return [plain(v[k]) for k in sorted(keys)]
        return {k: plain(v[k]) for k in keys}
    return v


class BuyUICase(tpb.BrokerTestCase):
    app_data = tpb.APP_DATA + tpb.SHOPPING

    def setUp(self):
        tpb.BrokerTestCase.setUp(self)
        self.bag(0, 1, 2589, 20, name="Linen Cloth")
        self.lua.execute("Mock.commodity[2589] = true; Mock.commodity[2592] = true")
        self.open_ah()
        self.buy = self.ns.Buy
        self.ui = self.buy.UI
    results = tpb.BuyAndInventoryTest.results
    linen = tpb.BuyAndInventoryTest.linen
    reload = tpb.BuyAndInventoryTest.reload
    remaining = tpb.BuyAndInventoryTest.remaining
    send_linen = tpb.BuyAndInventoryTest.send_linen
    evs = tpb.BuyAndInventoryTest.evs
    hat = tpb.BuyAndInventoryTest.hat
    item_results = tpb.BuyAndInventoryTest.item_results

    @property
    def d(self):
        return self.ui.d

    def click(self, name):
        b = getattr(self.d, name)
        b.Click(b)

    def db(self):
        return self.lua.globals().PriceBrokerForeverDB

    def snapshot(self):
        return plain(self.lua.eval(SNAP)(self.db(), self.mock))

    def later(self, seconds):
        self.lua.execute(f"Mock.now = Mock.now + {seconds}")

    def quote(self, unit, qty):
        self.lua.execute(f'Mock.FireEvent("COMMODITY_PRICE_UPDATED", {unit}, {qty} * {unit})')

    def lay_out(self, name):
        lay = Layout(self.lua, self.ui.panel, *PANEL).run()
        self.assertEqual(lay.problems, [], name)
        self.assertEqual(lay.overlaps(), [], name)
        if PREVIEW:
            os.makedirs(PREVIEW, exist_ok=True)
            lay.draw(os.path.join(PREVIEW, f"buy_{name}.png"))
        return lay


class GoldenTest(BuyUICase):
    """The screen sends exactly what the functions send."""

    def run_both(self, through_ui, through_api):
        through_ui()
        ui = self.snapshot()
        self.setUp()
        through_api()
        api = self.snapshot()
        self.maxDiff = None
        self.assertEqual(ui, api)
        return ui

    def test_commodity_purchase(self):
        def ui():
            self.linen("{ unitPrice = 800, quantity = 40 }")
            self.d.qty.SetText(self.d.qty, "10")
            self.click("buy")
            self.quote(800, 10)
            self.click("confirm")
            self.lua.execute('Mock.FireEvent("COMMODITY_PURCHASE_SUCCEEDED")')

        def api():
            self.linen("{ unitPrice = 800, quantity = 40 }")
            self.buy.Start(self.buy, "10")
            self.quote(800, 10)
            self.buy.Confirm(self.buy)
            self.lua.execute('Mock.FireEvent("COMMODITY_PURCHASE_SUCCEEDED")')

        snap = self.run_both(ui, api)
        self.assertEqual([p["step"] for p in snap["purchases"]], ["start", "confirm"])
        self.assertEqual(len(snap["log"]), 1)

    def test_failed_purchase(self):
        def go(start, confirm):
            self.linen("{ unitPrice = 800, quantity = 40 }")
            start()
            self.quote(800, 5)
            confirm()
            self.lua.execute('Mock.FireEvent("COMMODITY_PURCHASE_FAILED")')

        def ui():
            go(lambda: (self.d.qty.SetText(self.d.qty, "5"), self.click("buy")), lambda: self.click("confirm"))

        def api():
            go(lambda: self.buy.Start(self.buy, "5"), lambda: self.buy.Confirm(self.buy))

        snap = self.run_both(ui, api)
        self.assertFalse(snap.get("log"))

    def test_cancel_and_ask_again(self):
        def ui():
            self.linen("{ unitPrice = 800, quantity = 40 }")
            self.d.qty.SetText(self.d.qty, "5")
            self.click("buy")
            self.quote(800, 5)
            self.later(31)
            self.ui.Refresh(self.ui)
            self.click("again")
            self.quote(800, 5)
            self.click("confirm")
            self.lua.execute('Mock.FireEvent("COMMODITY_PURCHASE_SUCCEEDED")')

        def api():
            self.linen("{ unitPrice = 800, quantity = 40 }")
            self.buy.Start(self.buy, "5")
            self.quote(800, 5)
            self.later(31)
            self.buy.Cancel(self.buy)
            self.buy.Start(self.buy, "5")
            self.quote(800, 5)
            self.buy.Confirm(self.buy)
            self.lua.execute('Mock.FireEvent("COMMODITY_PURCHASE_SUCCEEDED")')

        snap = self.run_both(ui, api)
        self.assertEqual([p["step"] for p in snap["purchases"]], ["start", "cancel", "start", "confirm"])

    def test_unknown_resolved_as_bought_and_as_not_arrived(self):
        for outcome, button in (("bought", "arrived"), ("failed", "notArrived")):
            def ui():
                self.linen("{ unitPrice = 800, quantity = 40 }")
                self.send_linen(10)
                self.lua.execute("Mock.RunTimers()")
                self.ui.Refresh(self.ui)
                self.click(button)
                self.click("resolveYes")

            def api():
                self.linen("{ unitPrice = 800, quantity = 40 }")
                self.send_linen(10)
                self.lua.execute("Mock.RunTimers()")
                self.buy.Resolve(outcome, None, True)   # the screen's two steps confirm

            with self.subTest(outcome=outcome):
                snap = self.run_both(ui, api)
                self.assertIsNone(snap.get("open"))
                self.setUp()

    def test_gear_buy_out(self):
        rows = ("{ auctionID = 12, quantity = 1, buyoutAmount = 9500,"
                " itemLink = '|Hitem:15000|h[Pathfinder Hat of the Bandit]|h' }")

        def go(start, confirm):
            self.hat()
            self.item_results("{ itemID = 15000, itemLevel = 30, itemSuffix = 7 }", rows)
            start()
            confirm()
            self.lua.execute('Mock.FireEvent("AUCTION_HOUSE_PURCHASE_COMPLETED", 12)')

        snap = self.run_both(lambda: go(lambda: self.click("buy"), lambda: self.click("confirm")),
                             lambda: go(lambda: self.buy.Start(self.buy, ""), lambda: self.buy.Confirm(self.buy)))
        self.assertEqual(snap["purchases"][0]["step"], "bid")


class SafetyTest(BuyUICase):
    def test_confirm_dims_at_the_same_age_the_code_refuses(self):
        self.linen("{ unitPrice = 800, quantity = 40 }")
        self.d.qty.SetText(self.d.qty, "5")
        self.click("buy")
        self.quote(800, 5)
        self.later(30)
        self.ui.Refresh(self.ui)
        self.assertTrue(self.d.confirm.enabled)               # 30 s: Buy:Confirm still accepts
        self.assertFalse(self.d.again.shown)
        self.later(1)
        self.ui.Refresh(self.ui)
        self.assertFalse(self.d.confirm.enabled)              # 31 s: dimmed
        self.assertTrue(self.d.again.shown)
        self.assertIn("EXPIRED", self.d.verb.text)
        self.click("confirm")                                 # a click anyway is still refused
        self.assertEqual([p.step for p in self.mock.purchases.values()], ["start", "cancel"])
        self.assertIn("refused", self.evs())
        self.assertEqual(len(self.db().buyLog or {}), 0)

    def test_quote_rows_show_the_checks_and_keep_the_budget_apart(self):
        self.lua.execute("PriceBrokerForever_AppData.budget = 5000")
        self.linen("{ unitPrice = 800, quantity = 40 }")
        self.d.qty.SetText(self.d.qty, "10")
        self.click("buy")
        self.quote(800, 10)
        keys = [self.d.rows[i].k.text for i in range(1, len(self.d.rows) + 1)]
        text = "\n".join(k for k in keys if k)
        checked, info = text.split("Not checked, for information")
        self.assertIn("At or under your limit", checked)
        self.assertIn("At or under the search", checked)
        self.assertIn("Still wanted", checked)
        self.assertIn("Quote younger than 30 s", checked)
        self.assertNotIn("Budget", checked)
        self.assertIn("Budget left today", info)

    def test_budget_never_blocks_a_purchase(self):
        self.lua.execute("PriceBrokerForever_AppData.budget = 100")   # far below the purchase
        self.linen("{ unitPrice = 800, quantity = 40 }")
        self.d.qty.SetText(self.d.qty, "10")
        self.click("buy")
        self.quote(800, 10)
        self.assertTrue(self.d.confirm.enabled)
        self.click("confirm")
        self.assertEqual(self.mock.purchases[2].step, "confirm")

    def test_quantity_problems_dim_ask_price_with_the_reason(self):
        self.linen("{ unitPrice = 800, quantity = 12 }, { unitPrice = 950, quantity = 50 }")
        self.d.qty.SetText(self.d.qty, "20")
        self.d.qty.scripts.OnTextChanged(self.d.qty, True)
        self.assertFalse(self.d.buy.enabled)
        self.assertIn("Only 12 listed at or under your limit", self.d.hint.text)
        self.d.qty.SetText(self.d.qty, "40")
        self.d.qty.scripts.OnTextChanged(self.d.qty, True)
        self.assertIn("Only 30 still wanted", self.d.hint.text)
        self.d.qty.SetText(self.d.qty, "12")
        self.d.qty.scripts.OnTextChanged(self.d.qty, True)
        self.assertTrue(self.d.buy.enabled)
        self.assertEqual(len(self.mock.purchases), 0)          # typing sends nothing

    def test_cap_reached_says_done_and_ask_price_is_off(self):
        entry = self.linen("{ unitPrice = 800, quantity = 40 }")
        self.send_linen(30)
        self.lua.execute('Mock.FireEvent("COMMODITY_PURCHASE_SUCCEEDED")')
        self.buy.Select(self.buy, entry)
        self.results(2589, "{ unitPrice = 800, quantity = 40 }")
        self.assertEqual(self.remaining(entry), 0)
        self.assertIn("DONE", self.d.verb.text)
        self.assertFalse(self.d.buy.enabled)

    def test_pending_purchase_locks_and_offers_only_a_stop_request(self):
        self.linen("{ unitPrice = 800, quantity = 40 }")
        self.send_linen(10)
        self.assertIn("BUYING", self.d.verb.text)
        self.assertFalse(self.d.buy.enabled)
        self.assertTrue(self.d.stop.shown)
        self.assertFalse(self.d.arrived.shown)                 # cannot answer while the game may
        self.assertFalse(self.ui.CanResolve())
        self.click("stop")
        self.assertEqual(self.mock.purchases[3].step, "cancel")
        self.assertIsNotNone(self.db().buyOpen)                # still counted, still open

    def test_unknown_needs_two_clicks_and_cancel_records_nothing(self):
        entry = self.linen("{ unitPrice = 800, quantity = 40 }")
        self.send_linen(10)
        self.lua.execute("Mock.RunTimers()")
        self.ui.Refresh(self.ui)
        self.assertIn("UNKNOWN", self.d.verb.text)
        self.assertTrue(self.ui.CanResolve())
        self.assertTrue(self.d.arrived.shown and self.d.notArrived.shown)
        self.assertFalse(self.d.buy.shown and self.d.buy.enabled)
        self.click("notArrived")                               # first click: a question only
        self.assertIsNotNone(self.db().buyOpen)
        self.assertIn("Record that it did not arrive?", self.d.hint.text)
        self.assertEqual(self.d.resolveYes.text, "Yes, it did not arrive")
        self.click("resolveNo")                                # cancel: nothing recorded
        self.assertIsNotNone(self.db().buyOpen)
        self.assertEqual(self.remaining(entry), 20)
        self.click("notArrived")
        self.click("resolveYes")
        self.assertIsNone(self.db().buyOpen)
        self.assertEqual(self.remaining(entry), 30)
        self.assertEqual(self.evs()[-1], "resolved")

    def test_unknown_from_before_a_reload_can_be_answered_at_once(self):
        self.linen("{ unitPrice = 800, quantity = 40 }")
        self.send_linen(10)
        self.reload()
        self.linen("{ unitPrice = 800, quantity = 40 }")
        self.assertTrue(self.ui.CanResolve())
        self.assertIn("Opened before a reload", self.d.sub.text)
        self.click("arrived")
        self.click("resolveYes")
        self.assertEqual(len(self.db().buyLog), 1)

    def test_ticker_only_redraws(self):
        self.linen("{ unitPrice = 800, quantity = 40 }")
        self.d.qty.SetText(self.d.qty, "5")
        self.click("buy")
        self.quote(800, 5)
        before = self.snapshot()
        for _ in range(5):
            self.later(1)
            self.lua.execute("Mock.RunTimers()")
        self.assertEqual(self.snapshot(), before)
        self.assertIn("Quote valid for 25 s", self.d.timer.text)

    def test_resolve_api_for_diagnostics(self):
        r = self.ns.BuyUI.RESOLVE
        self.assertEqual((r.arrived, r.arrivedYes, r.notArrived, r.notArrivedYes),
                         ("It arrived", "Yes, it arrived", "It did not arrive", "Yes, it did not arrive"))
        self.assertFalse(self.ns.BuyUI.CanResolve())

    def test_messages_name_the_new_buttons(self):
        self.linen("{ unitPrice = 800, quantity = 40 }")
        ok, msg = self.buy.Confirm(self.buy)
        self.assertFalse(ok)
        self.assertEqual(msg, "Click Ask price first.")


class ResolveIdentityTest(BuyUICase):
    """Review 10G.2, P0-112: an answer applies only to the purchase it was chosen for."""

    def unknown(self, qty=10):
        self.send_linen(qty)
        self.lua.execute("Mock.RunTimers()")
        self.ui.Refresh(self.ui)
        self.assertIn("UNKNOWN", self.d.verb.text)

    def test_answer_chosen_for_a_purchase_resolved_elsewhere_does_not_apply_to_the_next(self):
        entry = self.linen("{ unitPrice = 800, quantity = 40 }")
        self.unknown(10)
        first = self.buy.OpenId()
        self.click("notArrived")                               # step 1 for purchase A
        stale = self.ui.resolveAsk
        self.assertEqual(stale.id, first)
        ok, _ = self.buy.Resolve("bought")                     # A resolved elsewhere (/pbf buy, Diagnostics)
        self.assertTrue(ok)
        self.unknown(5)                                        # purchase B, also UNKNOWN
        second = self.buy.OpenId()
        self.assertNotEqual(first, second)
        # the screen drops the old choice and asks again
        self.assertIsNone(self.ui.resolveAsk)
        self.assertFalse(self.d.resolveYes.shown)
        self.assertTrue(self.d.arrived.shown and self.d.notArrived.shown)
        self.assertIn("Nothing was recorded", self.d.message.text)
        # a click that raced the redraw records nothing either
        self.ui.resolveAsk = stale
        before = self.snapshot()
        self.click("resolveYes")
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.buy.OpenId(), second)
        self.assertEqual(self.remaining(entry), 15)            # 30 wanted - 10 bought (A) - 5 still counted (B)
        self.assertEqual(self.evs()[-1], "unknown")

    def test_buy_resolve_checks_the_identity_it_is_given(self):
        entry = self.linen("{ unitPrice = 800, quantity = 40 }")
        self.unknown(10)
        ok, msg = self.buy.Resolve("failed", "1|0|other")
        self.assertFalse(ok)
        self.assertIn("Nothing was recorded", msg)
        self.assertIsNotNone(self.db().buyOpen)
        self.assertEqual(self.remaining(entry), 20)
        ok, _ = self.buy.Resolve("failed", self.buy.OpenId(), True)
        self.assertTrue(ok)
        self.assertEqual(self.remaining(entry), 30)

    def test_typed_command_still_resolves_the_open_purchase(self):
        self.linen("{ unitPrice = 800, quantity = 40 }")
        self.unknown(10)
        self.lua.execute('SlashCmdList.PRICEBROKERFOREVER("buy bought")')
        self.assertIsNone(self.db().buyOpen)
        self.assertEqual(len(self.db().buyLog), 1)

    def test_identity_survives_a_reload_and_old_records_without_seq(self):
        self.linen("{ unitPrice = 800, quantity = 40 }")
        self.send_linen(10)
        before = self.buy.OpenId()
        self.reload()
        self.linen("{ unitPrice = 800, quantity = 40 }")
        self.assertEqual(self.ns.Buy.OpenId(), before)
        self.db().buyOpen.seq = None                           # saved by an older version
        self.ui.Refresh(self.ui)
        self.click("arrived")
        self.assertIsNotNone(self.ui.resolveAsk.id)
        self.click("resolveYes")
        self.assertIsNone(self.db().buyOpen)
        self.assertEqual(len(self.db().buyLog), 1)

    def test_begin_resolve_refuses_while_the_game_may_answer_and_bad_outcomes(self):
        b = self.ns.BuyUI
        self.assertIsNone(b.BeginResolve("bought"))            # nothing open
        self.linen("{ unitPrice = 800, quantity = 40 }")
        self.send_linen(10)
        self.assertIsNone(b.BeginResolve("bought"))            # buying: the game may answer
        self.lua.execute("Mock.RunTimers()")
        self.assertIsNone(b.BeginResolve("maybe"))
        ask = b.BeginResolve("bought")
        self.assertTrue(b.AskValid(ask))
        ok, _ = b.FinishResolve(ask)
        self.assertTrue(ok)
        self.assertFalse(b.AskValid(ask))
        ok, msg = b.FinishResolve(ask)                         # a second click records nothing
        self.assertFalse(ok)
        self.assertEqual(len(self.db().buyLog), 1)

    def test_resolution_never_buys(self):
        self.linen("{ unitPrice = 800, quantity = 40 }")
        self.unknown(10)
        calls = len(self.mock.purchases)
        self.click("arrived")
        self.click("resolveYes")
        self.assertEqual(len(self.mock.purchases), calls)


class QuoteFidelityTest(BuyUICase):
    """What the ticket shows is what Buy:Confirm sends."""

    def test_ticket_shows_the_pending_quote_confirm_will_use(self):
        self.linen("{ unitPrice = 800, quantity = 40 }")
        self.d.qty.SetText(self.d.qty, "5")
        self.click("buy")
        self.quote(790, 5)
        p = self.buy.pending
        self.assertIn("Confirm 5 for", self.d.confirm.text)
        self.assertIn(self.ns.MoneyText(p.total), self.d.confirm.text)
        self.assertIn("5 x", self.d.rows[1].k.text)
        self.assertEqual(self.d.rows[1].v.text, self.ns.MoneyText(p.total))
        self.assertFalse(self.d.qty.shown)                     # the units cannot change after Ask price
        self.quote(795, 5)                                     # the game requotes
        self.assertIn(self.ns.MoneyText(5 * 795), self.d.confirm.text)
        self.click("confirm")
        last = self.mock.purchases[len(self.mock.purchases)]
        self.assertEqual((last.step, last.quantity), ("confirm", 5))
        self.assertEqual(self.db().buyOpen.total, 5 * 795)

    def test_ask_again_uses_the_units_of_the_expired_quote(self):
        self.linen("{ unitPrice = 800, quantity = 40 }")
        self.d.qty.SetText(self.d.qty, "5")
        self.click("buy")
        self.quote(800, 5)
        self.later(31)
        self.ui.Refresh(self.ui)
        self.assertFalse(self.d.confirm.enabled)
        self.d.qty.SetText(self.d.qty, "9")                    # hidden box reset meanwhile
        self.click("again")
        last = self.mock.purchases[len(self.mock.purchases)]
        self.assertEqual((last.step, last.quantity), ("start", 5))


class LayoutTest(BuyUICase):
    def test_every_state_fits(self):
        self.ui.tab.Click(self.ui.tab)
        self.lay_out("01_nothing_selected")
        self.linen("{ unitPrice = 800, quantity = 12 }, { unitPrice = 900, quantity = 10 },"
                   " { unitPrice = 1000, quantity = 50 }")
        self.lay_out("02_detail")
        for tab in ("Prices", "My purchases", "Why"):
            self.ui.evTab = tab
            self.ui.Refresh(self.ui)
            self.lay_out("03_tab_" + tab.replace(" ", "_"))
        self.ui.evTab = "Listings"
        self.d.qty.SetText(self.d.qty, "50")
        self.d.qty.scripts.OnTextChanged(self.d.qty, True)
        self.lay_out("04_quantity_problem")
        self.d.qty.SetText(self.d.qty, "10")
        self.click("buy")
        self.lay_out("05_asking")
        self.quote(800, 10)
        self.lay_out("06_quote")
        self.quote(790, 10)                                  # a new, cheaper total
        self.assertIn("CHECK", self.d.verb.text)
        self.lay_out("07_requote")
        self.later(31)
        self.ui.Refresh(self.ui)
        self.lay_out("08_expired")
        self.click("again")
        self.quote(800, 10)
        self.click("confirm")
        self.lay_out("09_buying")
        self.lua.execute("Mock.RunTimers()")
        self.ui.Refresh(self.ui)
        self.lay_out("10_unknown")
        self.click("arrived")
        self.lay_out("11_unknown_confirm")
        self.click("resolveYes")
        self.lay_out("12_resolved")

    def test_gear_states_fit(self):
        self.hat()
        self.lay_out("13_gear_searching")
        self.item_results("{ itemID = 15000, itemLevel = 30, itemSuffix = 7 }",
                          "{ auctionID = 12, quantity = 1, buyoutAmount = 9500,"
                          " itemLink = '|Hitem:15000|h[Pathfinder Hat of the Bandit]|h' }")
        self.lay_out("14_gear_detail")
        self.click("buy")
        self.lay_out("15_gear_buy_out")


if __name__ == "__main__":
    unittest.main()
