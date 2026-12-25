"""Release candidate RC1: going back to the previous versions (app 2.0.619 and/or
Price Broker Forever 2.13.0) after buying with 2.14.0 never gives back the units
already bought of an entry of your buy list.

Found by the RC1 end-to-end validation (real 2.0.619 / 2.13.0 code on
fictitious data):

* app back to 2.0.619, addon kept at 2.14.0: the older app sends the same
  entry (same `added`) without its intentId; 2.14.0 closed the named intent
  and opened a new one at 0, so the units bought could be bought again.
* addon back to 2.13.0: 2.13.0 counts your entries with buyCount (per start
  time `added`), which 2.14.0 no longer advanced for them, so 2.13.0 saw 0.

Run from the repository root:  python -m unittest discover -s addon/tests
"""
import unittest

from test_intent_b2a import NOW, B2aCase, D

ADDED = NOW - D
KEY = "pve_horde:2592::list"      # the 2.13 counter of the entry (Buy.EntryKey)


class RollbackTest(B2aCase):
    def entry(self, units, intent=None, added=ADDED):
        extra = (f', intentId = "{intent}"' if intent else "") + (f", added = {added}" if added else "")
        return self.lua.eval(f'{{ market = "pve_horde", itemID = 2592, suffix = "", maxPrice = 3000,'
                             f' units = {units}, source = "list"{extra} }}')

    # -- app back to 2.0.619, addon 2.14.0 ----------------------------------------------
    def test_an_older_app_sending_the_same_entry_keeps_what_was_bought(self):
        e = self.entry(10, "L1")
        self.buy.Count(e, 4)
        self.assertEqual(self.remaining(e), 6)
        older = self.entry(10)                     # 2.0.619: no intentId, the same added
        self.assertEqual(self.remaining(older), 6)
        self.buy.Count(older, 1)                   # bought while the older app runs
        self.assertEqual(self.remaining(older), 5)
        self.assertEqual(self.db().intents["pve_horde:2592::resale"].id, "L1")
        self.assertEqual(self.remaining(self.entry(10, "L1")), 5)   # RC1 again

    def test_removed_and_added_again_by_the_older_app_is_a_new_intent(self):
        e = self.entry(10, "L1")
        self.buy.Count(e, 4)
        again = self.entry(10, added=ADDED + 60)   # a newer added: removed and added again
        self.assertEqual(self.remaining(again), 10)

    def test_another_named_intent_with_the_same_added_is_still_a_new_one(self):
        self.buy.Count(self.entry(10, "L1"), 4)
        self.assertEqual(self.remaining(self.entry(10, "L2")), 10)

    # -- addon back to 2.13.0 --------------------------------------------------------------
    def test_the_2_13_counter_follows_every_purchase_of_your_entries(self):
        e = self.entry(10, "L1")
        self.assertEqual(self.remaining(e), 10)
        self.buy.Count(e, 4)
        c = self.db().buyCount[KEY]
        self.assertEqual((c.since, c.n), (ADDED, 4))   # what 2.13 reads: 10 - 4 = 6
        self.buy.Count(e, -1)                          # a failure gives one back
        self.assertEqual(self.db().buyCount[KEY].n, 3)
        self.assertEqual(self.remaining(e), 7)

    def test_a_purchase_through_the_buy_tab_counts_in_both(self):
        self.lua.execute(f"""local s = PriceBrokerForever_AppData.shopping
            s[2].units, s[2].added, s[2].intentId, s[2].maxPrice = 10, {ADDED}, "L1", 12000""")
        e = self.pick(item_id=2592, source="list")
        self.bought(4, item_id=2592, source="list")
        self.assertEqual(self.remaining(e), 6)
        self.assertEqual(self.db().buyCount[KEY].n, 4)
        self.send(2, item_id=2592, source="list")
        self.lua.execute('Mock.FireEvent("COMMODITY_PURCHASE_FAILED")')
        self.assertEqual(self.remaining(e), 6)
        self.assertEqual(self.db().buyCount[KEY].n, 4)

    def test_a_failure_answered_later_gives_back_in_both(self):
        self.lua.execute(f"""local s = PriceBrokerForever_AppData.shopping
            s[2].units, s[2].added, s[2].intentId, s[2].maxPrice = 10, {ADDED}, "L1", 12000""")
        e = self.pick(item_id=2592, source="list")
        self.send(3, item_id=2592, source="list")
        self.lua.execute("Mock.RunTimers()")           # no answer: UNKNOWN
        self.assertEqual(self.db().buyCount[KEY].n, 3)
        ok, msg = self.buy.Resolve("failed")
        self.assertTrue(ok, msg)
        self.assertEqual(self.remaining(e), 10)
        self.assertEqual(self.db().buyCount[KEY].n, 0)


if __name__ == "__main__":
    unittest.main()
