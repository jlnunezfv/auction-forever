"""Review R-02 (PO 20-12): the age limit of automatic flips at Ask price and
at Confirm.

PR B1 sends an automatic flip (source "flip") to the Buy tab only when the
market data it was computed from are at most 6 h old (Settings, Flipping),
but it checked that only when the app wrote Data.lua. The game keeps a
Data.lua loaded until the next /reload, so an automatic flip exported with
data 5 h old could still be asked for and confirmed hours later. Now the
addon checks the age again (the market's scan time, marketSnapshotAt of PR
A0, against AppData.autoFlip.maxAgeH) at Ask price and at Confirm. The limit
is the age of the economic evidence, not the 30 s of a game quote. Your own
entries and the crafting materials are not affected. Unknown age counts as
too old.

Run from the repository root:  python -m unittest discover -s addon/tests
"""
import unittest

import test_price_broker as tpb

NOW = 1767225600   # Mock.now
H = 3600


class AutoFlipAgeCase(tpb.BrokerTestCase):
    app_data = tpb.APP_DATA + tpb.SHOPPING

    def setUp(self):
        super().setUp()
        self.lua.execute("Mock.commodity[2589] = true; Mock.commodity[2592] = true")
        self.open_ah()
        self.buy = self.ns.Buy
        self.ui = self.buy.UI

    def scan_age(self, seconds, market="pve_horde"):
        self.lua.execute(f"PriceBrokerForever_AppData.markets.{market}.marketSnapshotAt = Mock.now - {seconds}")

    def later(self, seconds):
        self.lua.execute(f"Mock.now = Mock.now + {seconds}")

    def select(self, item_id, source):
        self.ui.tab.Click(self.ui.tab)
        rows = self.ui.list.data
        for i in range(1, len(rows) + 1):
            e = rows[i]
            if e.itemID == item_id and e.source == source and e.market == "pve_horde":
                self.buy.Select(self.buy, e)
                self.lua.execute(f"Mock.results[{item_id}] = {{ {{ unitPrice = 800, quantity = 40 }} }}")
                self.lua.execute(f'Mock.FireEvent("COMMODITY_SEARCH_RESULTS_UPDATED", {item_id})')
                return e
        raise AssertionError((item_id, source))

    def quote(self, unit, qty):
        self.lua.execute(f'Mock.FireEvent("COMMODITY_PRICE_UPDATED", {unit}, {qty} * {unit})')

    def steps(self):
        return [self.mock.purchases[i].step for i in range(1, len(self.mock.purchases) + 1)]


class AskPriceTest(AutoFlipAgeCase):
    def test_loaded_before_the_limit_refused_at_ask_after_it(self):
        """Data.lua loaded with data 5 h old; 2 h later (7 h) Ask price is refused."""
        self.scan_age(5 * H)
        self.select(2589, "flip")
        self.later(2 * H)
        ok, msg = self.buy.Start(self.buy, "10")
        self.assertFalse(ok)
        self.assertIn("Automatic flip: its market data are older than the limit of 6 h", msg)
        self.assertEqual(self.steps(), [])                 # nothing asked of the game
        self.ui.Refresh(self.ui)
        self.assertFalse(self.ui.d.buy.enabled)            # Ask price dimmed, with the reason
        self.assertIn("Automatic flip", self.ui.d.hint.text)
        self.assertEqual(self.ns.BuyUI.Decision(self.buy.current).verb, "TOO OLD")

    def test_within_the_limit_ask_price_works(self):
        self.scan_age(5 * H)
        self.select(2589, "flip")
        ok, msg = self.buy.Start(self.buy, "10")
        self.assertTrue(ok, msg)
        self.assertEqual(self.steps(), ["start"])


class ConfirmTest(AutoFlipAgeCase):
    def test_confirm_is_refused_when_the_data_age_crosses_the_limit_after_ask(self):
        """Asked at 6 h minus 1 s, confirmed 2 s later: the 30 s quote is still
        valid, but the market data are now older than 6 h."""
        self.scan_age(6 * H - 1)
        self.select(2589, "flip")
        ok, msg = self.buy.Start(self.buy, "10")
        self.assertTrue(ok, msg)
        self.quote(800, 10)
        self.later(2)
        ok, msg = self.buy.Confirm(self.buy)
        self.assertFalse(ok)
        self.assertIn("older than the limit of 6 h", msg)
        self.assertNotIn("30 s", msg)
        trace = self.lua.globals().PriceBrokerForeverDB.buyTrace
        refused = [trace[i].why for i in range(1, len(trace) + 1) if trace[i].ev == "refused"]
        self.assertEqual(refused[-1], "autoAge")
        self.assertNotIn("confirm", self.steps())
        self.assertIsNone(self.buy.inflight)

    def test_confirm_within_the_limit_buys(self):
        self.scan_age(1 * H)
        self.select(2589, "flip")
        self.buy.Start(self.buy, "10")
        self.quote(800, 10)
        ok, msg = self.buy.Confirm(self.buy)
        self.assertTrue(ok, msg)
        self.assertIn("confirm", self.steps())


class ScopeTest(AutoFlipAgeCase):
    def test_your_own_entry_is_not_affected(self):
        self.scan_age(30 * H)
        self.select(2592, "list")                          # Wool Cloth, added by you
        ok, msg = self.buy.Start(self.buy, "1")
        self.assertTrue(ok, msg)

    def test_crafting_materials_are_not_affected(self):
        self.scan_age(30 * H)
        e = self.lua.eval('{ market = "pve_horde", itemID = 2589, suffix = "", maxPrice = 900,'
                          ' units = 5, source = "craft" }')
        self.assertIsNone(self.buy.AutoExpired(e))

    def test_unknown_age_counts_as_too_old(self):
        self.lua.execute("PriceBrokerForever_AppData.markets.pve_horde.marketSnapshotAt = nil")
        e = self.select(2589, "flip")
        self.assertIn("unknown", self.buy.AutoExpired(e))
        ok, _msg = self.buy.Start(self.buy, "10")
        self.assertFalse(ok)

    def test_an_older_app_file_without_scan_times_counts_as_too_old(self):
        self.lua.execute("PriceBrokerForever_AppData.snapshotTimes = nil;"
                         " PriceBrokerForever_AppData.markets.pve_horde.marketSnapshotAt = nil")
        e = self.select(2589, "flip")
        self.assertIsNotNone(self.buy.AutoExpired(e))

    def test_the_app_limit_is_used(self):
        self.lua.execute("PriceBrokerForever_AppData.autoFlip = { maxAgeH = 2 }")
        self.scan_age(3 * H)
        e = self.select(2589, "flip")
        self.assertIn("limit of 2 h", self.buy.AutoExpired(e))
        self.scan_age(1 * H)
        self.assertIsNone(self.buy.AutoExpired(e))


if __name__ == "__main__":
    unittest.main()
