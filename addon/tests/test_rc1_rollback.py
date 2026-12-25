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

* addon back to 2.13.0 and then forward to 2.14.0 again (delta review 2, D-2):
  2.14.0 read buyCount only at its first load (Intent.Migrate), so the units
  2.13.0 bought in between were forgotten and the entry could be bought past
  its units.

Run from the repository root:  python -m unittest discover -s addon/tests
"""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import test_price_broker as tpb
from test_intent_b2a import DUMP, NOW, B2aCase, D, G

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



# -- addon back to 2.13.0, then forward to 2.14.0 again (D-2) ---------------------------

LIST_4 = f"""local s = PriceBrokerForever_AppData.shopping
s[2].units, s[2].added, s[2].intentId, s[2].maxPrice = 4, {ADDED}, "L1", 12000
"""


def old_addon():
    """The Price Broker Forever 2.13.0 of main beec461 (app 2.0.619), or None
    when this checkout has no history (CI checks out one commit)."""
    tmp = Path(tempfile.mkdtemp(prefix="pb213-"))
    root = Path(__file__).resolve().parents[2]
    try:
        tar = subprocess.run(["git", "-C", str(root), "archive", "beec461", "addon/PriceBrokerForever"],
                             capture_output=True, check=True).stdout
        subprocess.run(["tar", "-x", "-C", str(tmp)], input=tar, check=True)
    except (OSError, subprocess.CalledProcessError):
        shutil.rmtree(tmp, ignore_errors=True)
        return None
    return tmp / "addon" / "PriceBrokerForever"


OLD = old_addon()


class ReUpgradeTest(B2aCase):
    """2.14 buys, 2.13 buys more, 2.14 again: never more than the entry's units."""
    app_extra = B2aCase.app_extra + LIST_4

    def keep_app(self):
        self.app_extra = B2aCase.app_extra + LIST_4

    def again(self):
        """Forward to 2.14 again on these saved variables (the same Data.lua)."""
        self.reload(60, app=LIST_4)

    def wool(self):
        return self.pick(item_id=2592, source="list")

    def as_2_13(self, units):
        """What a Confirm of `units` with 2.13.0 writes: its counter per start time."""
        self.lua.execute(f"""local c = PriceBrokerForeverDB.buyCount["{KEY}"]
            c.n, c.at = c.n + {units}, Mock.now""")

    def assert_refused(self, qty=1):
        self.wool()
        ok, msg = self.ask(qty)
        if ok:
            ok, msg = self.buy.Confirm(self.buy)
        self.assertFalse(ok, msg)

    def test_units_bought_with_2_13_count_when_2_14_loads_again(self):
        self.bought(2, item_id=2592, source="list")
        self.assertEqual(self.remaining(self.wool()), 2)
        self.as_2_13(2)                                # downgrade: 2.13 buys the other 2
        self.again()
        e = self.wool()
        self.assertEqual(self.remaining(e), 0)
        self.assert_refused()
        rec = self.db().intents["pve_horde:2592::resale"]
        self.assertEqual(rec.id, "L1")
        self.assertEqual((rec.base or 0) + (rec.n or 0), 4)
        self.assertEqual(self.db().intentUsed["pve_horde:2592::resale"], 4)   # for a later carry

    def test_counted_once_at_load_and_never_again(self):
        self.bought(1, item_id=2592, source="list")
        self.as_2_13(1)
        self.again()
        self.assertEqual(self.remaining(self.wool()), 2)
        self.again()                                   # another load: nothing new
        self.assertEqual(self.remaining(self.wool()), 2)
        self.bought(1, item_id=2592, source="list")     # 2.14 buys: counted once
        self.assertEqual(self.remaining(self.wool()), 1)
        self.assertEqual(self.db().buyCount[KEY].n, 3)
        self.again()
        self.assertEqual(self.remaining(self.wool()), 1)
        self.assertEqual(self.db().intentUsed["pve_horde:2592::resale"], 3)

    def test_the_normal_path_counts_nothing_twice(self):
        for _ in range(3):
            self.bought(1, item_id=2592, source="list")
            self.again()
        self.assertEqual(self.remaining(self.wool()), 1)
        self.assertEqual(self.db().buyCount[KEY].n, 3)
        self.assertEqual(self.db().intentUsed["pve_horde:2592::resale"], 3)

    def test_a_failure_answered_with_2_14_is_not_counted_back_in(self):
        self.send(2, item_id=2592, source="list")
        self.lua.execute("Mock.RunTimers()")           # no answer: UNKNOWN
        ok, msg = self.buy.Resolve("failed")
        self.assertTrue(ok, msg)
        self.again()
        self.assertEqual(self.remaining(self.wool()), 4)

    def test_another_named_intent_with_the_same_added_still_starts_at_0(self):
        self.bought(2, item_id=2592, source="list")
        l2 = LIST_4.replace('"L1"', '"L2"')
        self.reload(60, app=l2)
        self.assertEqual(self.remaining(self.wool()), 4)
        self.reload(60, app=l2)
        self.assertEqual(self.remaining(self.wool()), 4)

    def test_an_entry_added_while_on_2_13_keeps_what_2_13_bought(self):
        newer = ADDED + 3600
        self.lua.execute(f"""PriceBrokerForeverDB.buyCount["{KEY}"] =
            {{ since = {newer}, n = 3, seeded = 0, at = Mock.now }}""")
        app = LIST_4.replace(str(ADDED), str(newer)).replace('"L1"', '"L3"')
        self.reload(60, app=app)
        self.assertEqual(self.remaining(self.wool()), 1)


@unittest.skipUnless(OLD, "no git history: Price Broker Forever 2.13.0 (beec461) not available")
class RealOldAddonTest(B2aCase):
    """The same, with the real code of Price Broker Forever 2.13.0 in between
    (the probe of delta review 2: 2589 units 4, 2592 units 12)."""
    PROBE = f"""local s = PriceBrokerForever_AppData.shopping
s[1].source, s[1].units, s[1].added, s[1].intentId, s[1].maxPrice, s[1].resell = "list", 4, {ADDED}, "L89", 12000, nil
s[2].units, s[2].added, s[2].intentId, s[2].maxPrice = 12, {ADDED}, "L92", 12000
"""
    app_extra = B2aCase.app_extra + PROBE

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(OLD.parents[1], ignore_errors=True)

    def dump(self):
        return "PriceBrokerForeverDB = " + self.lua.eval(DUMP)(self.lua.globals().PriceBrokerForeverDB)

    def old_session(self, buys, fresh=False):
        """A session of 2.13.0 on these saved variables (none when `fresh`): buys
        [(item, qty)], then the units it shows left. self.saved holds its saved
        variables afterwards, for the next session."""
        self.saved = None if fresh else self.dump()
        new, tpb.ADDON = tpb.ADDON, OLD
        try:
            tpb.BrokerTestCase.setUp(self)
            self.assertIsNone(self.ns.Intent)          # really 2.13.0
            self.lua.execute("Mock.commodity[2589] = true; Mock.commodity[2592] = true")
            self.open_ah()
            self.buy = self.ns.Buy
            self.ui = self.buy.UI
            for item, qty in buys:
                self.bought(qty, item_id=item, source="list")
            left = {i: self.buy.Remaining(self.pick(item_id=i, source="list")) for i in (2589, 2592)}
            self.saved = self.dump()
        finally:
            tpb.ADDON = new
        return left

    def left(self):
        return {i: self.remaining(self.pick(item_id=i, source="list")) for i in (2589, 2592)}

    def test_2_14_2_13_2_14_never_past_the_units(self):
        # 2.13 era (before the upgrade): 3 of 2592 bought
        self.assertEqual(self.old_session([(2592, 3)], fresh=True), {2589: 4, 2592: 9})
        self.setUp()                                     # 2.14: migrates buyCount
        self.assertIsNotNone(self.db().intents["pve_horde:2592::resale"].migratedAt)
        self.assertEqual(self.left(), {2589: 4, 2592: 9})
        self.bought(2, item_id=2589, source="list")
        self.bought(1, item_id=2592, source="list")
        self.assertEqual(self.left(), {2589: 2, 2592: 8})
        # downgrade: 2.13 sees what 2.14 bought (D-1) and buys the rest
        self.assertEqual(self.old_session([]), {2589: 2, 2592: 8})
        self.assertEqual(self.old_session([(2589, 2), (2592, 8)]), {2589: 0, 2592: 0})
        # forward to 2.14 again
        self.setUp()
        self.assertEqual(self.left(), {2589: 0, 2592: 0})
        for item in (2589, 2592):
            self.pick(item_id=item, source="list")
            ok, msg = self.ask(1)
            if ok:
                ok, msg = self.buy.Confirm(self.buy)
            self.assertFalse(ok, (item, msg))
        used = self.db().intentUsed
        self.assertEqual((used["pve_horde:2589::resale"], used["pve_horde:2592::resale"]), (4, 12))

    def test_2_14_2_13_2_14_part_bought(self):
        self.bought(2, item_id=2592, source="list")
        self.assertEqual(self.old_session([(2592, 2)]), {2589: 4, 2592: 8})
        self.setUp()
        self.assertEqual(self.left(), {2589: 4, 2592: 8})
        self.bought(8, item_id=2592, source="list")
        self.assertEqual(self.left(), {2589: 4, 2592: 0})
        self.assertEqual(self.old_session([]), {2589: 4, 2592: 0})


if __name__ == "__main__":
    unittest.main()
