"""Report 45 §18 (product owner decision of 20-12): automatic flips are locked
in Price Broker Forever too (Buy.AUTO_FLIPS_LOCKED).

The app no longer sends automatic flips (downloader/tests/test_autoflip_lock.py),
but a Data.lua written before still holds them until the next /reload, and a
Data.lua is only data: the addon has its own lock. While it is on, an
automatic entry ("flip") cannot be asked for (Ask price) or confirmed,
whatever its data age, and no Data.lua can lift it. Your own entries and the
crafting materials are not affected, and the automatic entry stays an
automatic entry (it is never turned into one of yours).

These tests keep the addon's real value of the lock (lift_auto_flip_lock =
False); the other tests lift it to check the rules that apply afterwards.

Run from the repository root:  python -m unittest discover -s addon/tests
"""
import re
import unittest

import test_price_broker as tpb
from test_buy_expiry_r02 import AutoFlipAgeCase

H = 3600


class LockCase(AutoFlipAgeCase):
    lift_auto_flip_lock = False

    def refused_codes(self):
        trace = self.lua.globals().PriceBrokerForeverDB.buyTrace
        if not trace:
            return []
        return [trace[i].why for i in range(1, len(trace) + 1) if trace[i].ev == "refused"]


class TheLockTest(LockCase):
    def test_on_in_the_source_and_when_loaded(self):
        src = (tpb.ADDON / "Buy.lua").read_text()
        self.assertRegex(src, re.compile(r"^Buy\.AUTO_FLIPS_LOCKED = true$", re.M))
        self.assertIs(self.buy.AUTO_FLIPS_LOCKED, True)

    def test_a_data_lua_cannot_lift_it(self):
        self.lua.execute("PriceBrokerForever_AppData.autoFlip = { maxAgeH = 48, locked = false }")
        e = self.select(2589, "flip")
        self.assertEqual(self.buy.AutoLocked(e), self.buy.LOCKED_TEXT)
        self.lua.execute("PriceBrokerForever_AppData.autoFlip = nil")      # an older app's file
        self.assertEqual(self.buy.AutoLocked(e), self.buy.LOCKED_TEXT)


class AskPriceTest(LockCase):
    def test_an_old_automatic_entry_cannot_be_asked_for_even_with_fresh_data(self):
        self.scan_age(10 * 60)                               # data 10 min old
        self.select(2589, "flip")
        self.assertIsNone(self.buy.AutoExpired(self.buy.current.entry))   # the age is fine
        ok, msg = self.buy.Start(self.buy, "10")
        self.assertFalse(ok)
        self.assertEqual(msg, self.buy.LOCKED_TEXT)
        self.assertEqual(self.steps(), [])                   # nothing asked of the game
        self.assertEqual(self.refused_codes(), ["autoLocked"])

    def test_the_tab_shows_it_locked_and_ask_price_dimmed(self):
        self.scan_age(10 * 60)
        self.select(2589, "flip")
        self.ui.Refresh(self.ui)
        self.assertFalse(self.ui.d.buy.enabled)
        self.assertIn("Automatic flips are locked", self.ui.d.hint.text)
        d = self.ns.BuyUI.Decision(self.buy.current)
        self.assertEqual((d.verb, d.kind), ("LOCKED", "warning"))

    def test_the_lock_comes_before_the_age_limit(self):
        self.scan_age(30 * H)
        e = self.select(2589, "flip")
        why, code = self.buy.AutoBlocked(e)
        self.assertEqual((why, code), (self.buy.LOCKED_TEXT, "autoLocked"))


class ConfirmTest(LockCase):
    def test_a_quote_obtained_before_the_lock_cannot_be_confirmed(self):
        """Belt and braces: even a quote that exists (asked while unlocked) is
        refused at Confirm, and nothing is bought."""
        self.scan_age(10 * 60)
        self.select(2589, "flip")
        self.buy.AUTO_FLIPS_LOCKED = False
        self.allow_auto_spend()     # report 45 B2a: a spending limit that fits
        ok, msg = self.buy.Start(self.buy, "10")
        self.assertTrue(ok, msg)
        self.quote(800, 10)
        self.buy.AUTO_FLIPS_LOCKED = True
        ok, msg = self.buy.Confirm(self.buy)
        self.assertFalse(ok)
        self.assertEqual(msg, self.buy.LOCKED_TEXT)
        self.assertNotIn("confirm", self.steps())
        self.assertIsNone(self.buy.inflight)
        self.assertEqual(self.refused_codes()[-1], "autoLocked")


class ItemAuctionTest(LockCase):
    def test_an_item_auction_is_locked_too(self):
        """Non-commodity auctions (PlaceBid) go through the same check."""
        self.scan_age(10 * 60)
        self.lua.execute("Mock.commodity[2589] = false")
        e = self.select(2589, "flip")
        self.assertEqual(self.buy.AutoBlocked(e)[0], self.buy.LOCKED_TEXT)
        self.buy.current.state, self.buy.current.isCommodity = "done", False
        ok, msg = self.buy.Start(self.buy, "1")
        self.assertFalse(ok)
        self.assertEqual(msg, self.buy.LOCKED_TEXT)
        self.assertEqual(self.steps(), [])


class NotAffectedTest(LockCase):
    def test_your_own_entry_confirms_with_the_lock_on(self):
        self.scan_age(10 * 60)
        self.select(2592, "list")
        self.lua.execute("Mock.results[2592] = { { unitPrice = 800, quantity = 40 } }")
        self.lua.execute('Mock.FireEvent("COMMODITY_SEARCH_RESULTS_UPDATED", 2592)')
        ok, msg = self.buy.Start(self.buy, "1")
        self.assertTrue(ok, msg)
        self.quote(800, 1)
        ok, msg = self.buy.Confirm(self.buy)
        self.assertTrue(ok, msg)
        self.assertIn("confirm", self.steps())

    def test_your_own_entry_still_buys(self):
        self.scan_age(10 * 60)
        self.select(2592, "list")                            # Wool Cloth, added by you
        ok, msg = self.buy.Start(self.buy, "1")
        self.assertTrue(ok, msg)
        self.assertEqual(self.steps(), ["start"])

    def test_crafting_materials_are_not_locked(self):
        e = self.lua.eval('{ market = "pve_horde", itemID = 2589, suffix = "", maxPrice = 900,'
                          ' units = 5, source = "craft" }')
        self.assertIsNone(self.buy.AutoLocked(e))
        self.assertIsNone(self.buy.AutoBlocked(e))

    def test_the_automatic_entry_stays_automatic(self):
        """Refused, it is still the automatic entry of the loaded list: nothing
        turns it into one of yours."""
        e = self.select(2589, "flip")
        self.buy.Start(self.buy, "10")
        self.assertEqual(e.source, "flip")
        rows = self.ui.list.data
        sources = sorted((rows[i].itemID, rows[i].source, rows[i].market)
                         for i in range(1, len(rows) + 1) if rows[i].itemID)
        self.assertIn((2589, "flip", "pve_horde"), sources)
        self.assertNotIn((2589, "list", "pve_horde"), sources)


if __name__ == "__main__":
    unittest.main()
