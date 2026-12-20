"""Report 45 B2a (product owner decisions Q1-Q7 of 20-12-2026): purchase ids,
buy intents and the automatic spending limit in Price Broker Forever.

Automatic flips stay locked (Buy.AUTO_FLIPS_LOCKED, test_autoflip_lock.py);
these tests lift the lock to check the rules that will apply once the
product owner unlocks them.

Money: 1g = 10000 copper. The automatic flip of these tests (Linen Cloth,
PvE Horde) costs 1g a unit, so 10 units = 10g.

Run from the repository root:  python -m unittest discover -s addon/tests
"""
import unittest

import test_price_broker as tpb
from test_buy_expiry_r02 import AutoFlipAgeCase

G = 10000
H = 3600
D = 86400
NOW = 1767225600

FLIP_1G = """
local s = PriceBrokerForever_AppData.shopping
s[1].maxPrice, s[1].resell, s[1].units = 12000, 30000, 30
s[3].maxPrice, s[3].resell, s[3].units = 12000, 30000, 30
"""

DUMP = """function(v)
    local function ser(x)
        if type(x) == "table" then
            local out = {}
            for k, w in pairs(x) do
                local key = type(k) == "number" and ("[" .. k .. "]") or ("[" .. string.format("%q", k) .. "]")
                out[#out + 1] = key .. " = " .. ser(w)
            end
            return "{" .. table.concat(out, ", ") .. "}"
        elseif type(x) == "string" then
            return string.format("%q", x)
        end
        return tostring(x)
    end
    return ser(v)
end"""


def lua_value(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if v is None:
        return "nil"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, str):
        return '"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"'
    if isinstance(v, (list, tuple)):
        return "{" + ", ".join(lua_value(x) for x in v) + "}"
    if isinstance(v, dict):
        return "{" + ", ".join(f"[{lua_value(k)}] = {lua_value(x)}" for k, x in v.items()) + "}"
    raise TypeError(v)


class B2aCase(AutoFlipAgeCase):
    app_extra = FLIP_1G
    cap = 20 * G
    window_h = 24

    def setUp(self):
        self.spend = getattr(self, "spend", None)
        super().setUp()
        self.intent = self.ns.Intent
        self.install = self.intent.Install()
        if self.spend is None:
            self.spend = {"cap": self.cap, "windowH": self.window_h, "install": self.install}
        self.apply_spend()

    # -- the app's data ------------------------------------------------------------------

    def apply_spend(self):
        self.lua.execute(f"PriceBrokerForever_AppData.autoSpend = {lua_value(self.spend)}")

    def limit(self, **kw):
        self.spend.update(kw)
        self.apply_spend()

    def now(self):
        return int(self.lua.eval("Mock.now"))

    def reload(self, later=0, fresh=True, app=""):
        """/reload (or a new session) `later` seconds on: the saved variables are
        kept, the app data are those of a new export (fresh) or the old file."""
        dump = self.lua.eval(DUMP)
        saved = "PriceBrokerForeverDB = " + dump(self.lua.globals().PriceBrokerForeverDB)
        at = self.now() + later
        self.saved = saved
        gen = f"PriceBrokerForever_AppData.generatedAt = {at - 600}\n" if fresh else ""
        snap = (f"PriceBrokerForever_AppData.markets.pve_horde.marketSnapshotAt = {at - 600}\n"
                f"PriceBrokerForever_AppData.markets.pvp_horde.marketSnapshotAt = {at - 600}\n")
        self.extra_mock = f"Mock.now = {at}"
        # the new Data.lua carries the limit when the addon loads (as in the game)
        spend = f"PriceBrokerForever_AppData.autoSpend = {lua_value(self.spend)}\n" if self.spend else ""
        self.app_extra = FLIP_1G + gen + snap + spend + app
        self.setUp()

    # -- buying --------------------------------------------------------------------------

    def pick(self, item_id=2589, source="flip", unit=G, available=100, market="pve_horde"):
        self.ui.tab.Click(self.ui.tab)
        rows = self.ui.list.data
        for i in range(1, len(rows) + 1):
            e = rows[i]
            if e.itemID == item_id and e.source == source and e.market == market:
                self.buy.Select(self.buy, e)
                self.lua.execute(f"Mock.results[{item_id}] = {{ {{ unitPrice = {unit}, quantity = {available} }} }}")
                self.lua.execute(f'Mock.FireEvent("COMMODITY_SEARCH_RESULTS_UPDATED", {item_id})')
                return e
        raise AssertionError((item_id, source, market))

    def ask(self, qty, unit=G):
        ok, msg = self.buy.Start(self.buy, str(qty))
        if ok:
            self.quote(unit, qty)
        return ok, msg

    def send(self, qty, unit=G, **pick):
        self.pick(unit=unit, **pick)
        ok, msg = self.ask(qty, unit)
        self.assertTrue(ok, msg)
        ok, msg = self.buy.Confirm(self.buy)
        self.assertTrue(ok, msg)

    def bought(self, qty, unit=G, **pick):
        self.send(qty, unit, **pick)
        self.lua.execute('Mock.FireEvent("COMMODITY_PURCHASE_SUCCEEDED")')

    def left(self):
        return self.intent.AutoLeft()[0]

    def spent(self):
        return self.intent.AutoSpent()[0]

    def db(self):
        return self.lua.globals().PriceBrokerForeverDB

    def log(self):
        log = self.db().buyLog or {}
        return [log[i] for i in range(1, len(log) + 1)]

    def refused(self):
        trace = self.db().buyTrace
        if not trace:
            return []
        return [trace[i].why for i in range(1, len(trace) + 1) if trace[i].ev == "refused"]

    def remaining(self, e):
        return self.buy.Remaining(e)


class PendingPurchaseTest(B2aCase):
    """Mandatory analysis 1: a purchase being decided counts once."""

    def test_20g_limit_10g_spent_10g_pending_confirms_once_and_leaves_0g(self):
        self.limit(buys=[{"id": "other:1", "at": NOW - H, "total": 10 * G}])   # 10g spent earlier
        self.assertEqual(self.left(), 10 * G)
        self.pick()
        ok, msg = self.ask(10)                     # the pending 10g purchase
        self.assertTrue(ok, msg)
        self.assertEqual(self.left(), 10 * G)      # a quote reserves nothing yet
        ok, msg = self.buy.Confirm(self.buy)
        self.assertTrue(ok, msg)                   # 10 + 10 <= 20: confirmed once
        self.assertEqual(self.left(), 0)           # the open purchase reserves its 10g
        ok, msg = self.buy.Confirm(self.buy)       # a second click
        self.assertFalse(ok)
        self.assertEqual(self.steps(), ["start", "confirm"])
        # it becomes UNKNOWN: still reserved, still once
        self.lua.execute("Mock.RunTimers()")
        self.assertIsNotNone(self.db().buyOpen.unknown)
        self.assertEqual(self.left(), 0)
        self.assertEqual(self.spent(), 20 * G)
        # recorded as bought later: the log row has the same id as the open purchase
        open_id = self.db().buyOpen.id
        ok, _ = self.buy.Resolve("bought")
        self.assertTrue(ok)
        (row,) = [r for r in self.log() if r.auto]
        self.assertEqual(row.id, open_id)
        self.assertEqual(row.total, 10 * G)
        self.assertEqual(self.spent(), 20 * G)
        # the app imports it and lists it too: still once
        self.limit(buys=[{"id": "other:1", "at": NOW - H, "total": 10 * G},
                         {"id": open_id, "at": row.at, "total": 10 * G}])
        self.assertEqual(self.spent(), 20 * G)
        self.assertEqual(self.left(), 0)
        # nothing more fits, not even 1 unit
        self.pick()
        ok, msg = self.ask(1)
        self.assertFalse(ok)
        self.assertIn("M(200000) of M(200000) spent in the last 24 h", msg)
        self.assertEqual(self.refused()[-1], "autoSpend")

    def test_a_purchase_that_does_not_fit_is_refused_at_ask_price(self):
        self.limit(buys=[{"id": "other:1", "at": NOW - H, "total": 15 * G}])
        self.pick()
        ok, msg = self.ask(10)
        self.assertFalse(ok)
        self.assertIn("15", msg.replace("M(150000)", "15g"))
        self.assertEqual(self.refused()[-1], "autoSpend")
        ok, msg = self.ask(5)                      # exactly what is left
        self.assertTrue(ok, msg)

    def test_the_limit_is_checked_again_at_confirm(self):
        self.pick()
        ok, msg = self.ask(10)
        self.assertTrue(ok, msg)
        # another installation's purchase arrives (a new Data.lua) between Ask and Confirm
        self.limit(buys=[{"id": "other:1", "at": NOW - 60, "total": 15 * G}])
        ok, msg = self.buy.Confirm(self.buy)
        self.assertFalse(ok)
        self.assertEqual(self.refused()[-1], "autoSpend")
        self.assertNotIn("confirm", self.steps())

    def test_a_failed_purchase_frees_the_limit_and_the_units(self):
        e = self.pick()
        self.send(10)
        self.assertEqual(self.left(), 10 * G)
        self.lua.execute('Mock.FireEvent("COMMODITY_PURCHASE_FAILED")')
        self.assertEqual(self.left(), 20 * G)
        self.assertEqual(self.remaining(e), 30)


class ReExportTest(B2aCase):
    def test_re_export_after_15g_of_20g_leaves_5g(self):
        self.bought(15)
        self.assertEqual(self.left(), 5 * G)
        (row,) = self.log()
        # a new export before the app imported the purchase: the addon's log counts it
        self.reload(later=600)
        self.assertEqual(self.left(), 5 * G)
        # a new export after the import: the app lists it, the addon too, once
        self.limit(buys=[{"id": row.id, "at": row.at, "total": row.total}])
        self.assertEqual(self.left(), 5 * G)
        # and a raised export limit of the flip does not widen anything
        e = self.pick()
        self.assertEqual(self.remaining(e), 15)


class IntentTest(B2aCase):
    def list_entry(self, units, intent="intent-1"):
        return self.lua.eval(f'{{ market = "pve_horde", itemID = 2589, suffix = "", maxPrice = 12000,'
                             f' units = {units}, source = "list", intentId = "{intent}" }}')

    def test_partial_purchases_then_an_edit_keep_what_was_bought(self):
        e = self.list_entry(100)
        self.buy.Count(e, 60)
        self.assertEqual(self.remaining(e), 40)
        edited = self.list_entry(200)              # quantity edited in the app: same intent
        self.assertEqual(self.remaining(edited), 140)
        self.reload(later=600)                     # re-export and /reload
        self.assertEqual(self.remaining(self.list_entry(200)), 140)

    def test_remove_and_add_again_is_a_new_intent(self):
        e = self.list_entry(100)
        self.buy.Count(e, 60)
        again = self.list_entry(100, intent="intent-2")
        self.assertEqual(self.remaining(again), 100)
        past = self.db().intentPast["pve_horde:2589::resale"]
        self.assertEqual((past.id, past.n), ("intent-1", 60))     # the earlier one is kept

    def test_an_automatic_flip_never_extends_your_limit(self):
        """Decision 10: 100 bought of 100 -> 0 left, also as an automatic flip."""
        self.buy.Count(self.list_entry(100), 100)
        flip = self.pick()
        self.assertEqual(self.remaining(flip), 0)

    def test_a_larger_recommendation_never_widens_the_first_one(self):
        e = self.pick()
        self.bought(10)
        self.assertEqual(self.remaining(e), 20)
        self.reload(later=600, app="PriceBrokerForever_AppData.shopping[1].units = 50\n")
        self.assertEqual(self.remaining(self.pick()), 20)
        self.reload(later=600, app="PriceBrokerForever_AppData.shopping[1].units = 15\n")
        self.assertEqual(self.remaining(self.pick()), 15)

    def test_missing_or_old_data_never_ends_an_automatic_intent(self):
        self.limit(cap=40 * G)
        e = self.pick()
        self.bought(30)
        self.assertEqual(self.remaining(e), 0)
        gone = "table.remove(PriceBrokerForever_AppData.shopping, 1)\n"
        for _ in range(10):                        # 10 days with an old Data.lua only
            self.reload(later=D, fresh=False, app=gone)
        rec = self.db().intents["pve_horde:2589::resale"]
        self.assertFalse(rec.expired)
        self.reload(later=600)                     # it is recommended again
        self.assertEqual(self.remaining(self.pick()), 0)

    def test_gone_for_7_days_of_valid_data_ends_it_but_keeps_what_it_bought(self):
        self.limit(cap=40 * G)
        self.pick()
        self.bought(30)
        gone = "table.remove(PriceBrokerForever_AppData.shopping, 1)\n"
        for _ in range(8):
            self.reload(later=D, app=gone)
        rec = self.db().intents["pve_horde:2589::resale"]
        self.assertTrue(rec.expired)
        self.reload(later=600)                     # back: a new intent, but Q2: not a full buy
        e = self.pick()
        self.assertEqual(self.remaining(e), 0)
        rec = self.db().intents["pve_horde:2589::resale"]
        self.assertEqual(rec.base, 30)

    def test_exclusions_are_the_apps(self):
        """An entry the app excludes is not in Data.lua: nothing to buy here."""
        self.reload(app="table.remove(PriceBrokerForever_AppData.shopping, 1)\n")
        with self.assertRaises(AssertionError):
            self.pick()


class UnknownAfterCrashTest(B2aCase):
    def test_an_open_purchase_saved_before_a_crash_reserves_the_limit(self):
        self.send(10)
        self.reload(later=120)                     # the game closed; buyOpen was saved
        self.assertIsNotNone(self.db().buyOpen)
        self.assertEqual(self.left(), 10 * G)
        self.assertEqual(self.intent.Install(), self.install)

    def gap(self, amount, money=50 * G):
        self.intent.MoneyGap("Tester", -amount, money)

    def test_gold_gone_without_a_record_pauses_automatic_purchases(self):
        self.gap(10 * G)
        self.pick()
        ok, msg = self.ask(1)
        self.assertFalse(ok)
        self.assertIn("without a record", msg)
        self.assertEqual(self.refused()[-1], "autoIncident")
        # logging in again adds nothing new and does not restart it
        inc = self.db().autoIncident
        at = inc.at
        self.reload(later=H)
        self.assertEqual(self.db().autoIncident.at, at)
        # your own entries are still bought
        self.pick(item_id=2592, source="list", unit=1500)
        ok, msg = self.buy.Start(self.buy, "1")
        self.assertTrue(ok, msg)
        # it ends with the window...
        self.reload(later=24 * H)
        self.assertIsNone(self.intent.OpenIncident())
        self.assertEqual(self.left(), 20 * G)

    def test_confirmed_in_the_app_ends_it(self):
        self.gap(10 * G)
        self.limit(incidentAck=NOW + 1)
        self.assertIsNone(self.intent.OpenIncident())

    def test_small_drops_and_open_purchases_are_no_incident(self):
        self.gap(5000)                             # 50s
        self.assertIsNone(self.db().autoIncident)
        self.send(10)                              # an open purchase of 10g explains 10g
        self.gap(10 * G)
        self.assertIsNone(self.db().autoIncident)

    def test_the_ledger_opens_it_at_login(self):
        self.lua.execute("Mock.money = 30 * 10000; function GetMoney() return Mock.money end")
        self.ns.Ledger.money = None
        self.ns.Ledger.Char()[0].money = 50 * G
        self.ns.Ledger.OnEnterWorld(True, False)
        inc = self.db().autoIncident
        self.assertEqual((inc.amount, inc.char), (20 * G, "Tester"))


class OnceByIdTest(B2aCase):
    def test_duplicate_and_out_of_order_lists_count_each_purchase_once(self):
        self.bought(5)
        (row,) = self.log()
        mine = {"id": row.id, "at": row.at, "total": row.total}
        other = {"id": "other:7", "at": NOW - 2 * H, "total": 3 * G}
        self.limit(buys=[mine, other, other, mine])
        self.assertEqual(self.spent(), 8 * G)

    def test_another_character_and_market_share_the_limit(self):
        self.bought(10)
        self.lua.execute('function UnitName() return "Alt" end')
        e = self.lua.globals().PriceBrokerForever_AppData.shopping[3]   # PvP Horde
        self.buy.Select(self.buy, e)
        self.lua.execute('Mock.FireEvent("COMMODITY_SEARCH_RESULTS_UPDATED", 2589)')
        ok, msg = self.ask(15)
        self.assertFalse(ok)
        self.assertEqual(self.refused()[-1], "autoSpend")
        ok, msg = self.ask(10)
        self.assertTrue(ok, msg)

    def test_purchases_older_than_the_window_are_free_again(self):
        self.bought(20)
        self.assertEqual(self.left(), 0)
        self.reload(later=24 * H + 1)
        self.assertEqual(self.left(), 20 * G)


class ClockAndLimitTest(B2aCase):
    def test_a_clock_behind_the_newest_purchase_pauses(self):
        self.bought(5)
        self.lua.execute(f"Mock.now = Mock.now - {H}")
        self.pick()
        ok, msg = self.ask(1)
        self.assertFalse(ok)
        self.assertEqual(self.refused()[-1], "autoClock")

    def test_a_limit_below_what_was_spent_leaves_0_never_less(self):
        self.bought(10)
        self.limit(cap=5 * G)
        self.assertEqual(self.left(), 0)
        self.pick()
        self.assertFalse(self.ask(1)[0])

    def test_a_limit_of_0_or_none_buys_nothing(self):
        self.limit(cap=0)
        self.pick()
        self.assertFalse(self.ask(1)[0])
        self.lua.execute("PriceBrokerForever_AppData.autoSpend = nil")    # an older app
        self.assertFalse(self.ask(1)[0])
        self.assertEqual(self.refused()[-1], "autoNoLimit")

    def test_7_days_to_24_h_keeps_the_longer_window_until_it_has_passed(self):
        self.limit(windowH=168)
        self.intent.Load()
        self.bought(10)
        self.spend["windowH"] = 24
        self.reload(later=2 * D)                   # 2 days later, the app now says 24 h
        self.assertEqual(self.left(), 10 * G)      # the 7-day window still applies
        self.reload(later=7 * D)
        self.assertEqual(self.left(), 20 * G)

    def test_the_24_h_window_starts_exactly_when_the_7_days_since_the_change_have_passed(self):
        self.limit(windowH=168)
        self.intent.Load()
        self.spend["windowH"] = 24
        self.reload(later=600)                     # the change is seen now
        changed = self.now()
        self.reload(later=5 * D)
        self.pick()
        self.bought(10)                            # 5 days after the change
        self.reload(later=2 * D - 2 * H)           # 6 days 22 h after the change, bought 46 h ago
        self.assertEqual(self.left(), 10 * G)      # still the 7-day window
        self.reload(later=3 * H)                   # 7 days 1 h after the change
        self.assertGreater(self.now(), changed + 7 * D)
        self.assertEqual(self.left(), 20 * G)      # now 24 h: 49 h old, outside

    def test_24_h_to_7_days_applies_at_once(self):
        self.bought(10)
        self.spend["windowH"] = 168
        self.reload(later=2 * D)
        self.assertEqual(self.left(), 10 * G)


class InstallTest(B2aCase):
    def test_only_the_installation_named_by_the_app_buys(self):
        self.limit(install="another-install")
        self.pick()
        ok, msg = self.ask(1)
        self.assertFalse(ok)
        self.assertIn("installation chosen in the app", msg)
        self.assertEqual(self.refused()[-1], "autoInstall")
        self.limit(install="")
        self.assertFalse(self.ask(1)[0])

    def test_paused_by_the_app(self):
        self.limit(blocked="two installations bought in the same window")
        self.pick()
        ok, msg = self.ask(1)
        self.assertFalse(ok)
        self.assertEqual(self.refused()[-1], "autoAppBlocked")

    def test_manual_entries_never_need_the_limit(self):
        self.limit(cap=0, install="another-install")
        self.pick(item_id=2592, source="list", unit=1500)
        ok, msg = self.buy.Start(self.buy, "1")
        self.assertTrue(ok, msg)


class LogTest(B2aCase):
    def test_rows_the_app_has_not_stored_are_kept_past_the_cap(self):
        for _ in range(3):
            self.bought(1)
        self.buy.MAX_LOG = 2
        self.bought(1)
        self.assertEqual(len(self.log()), 4)       # none acknowledged: none dropped
        ids = [r.id for r in self.log()]
        _, last = self.intent.SplitId(ids[-1])
        self.lua.execute(f'PriceBrokerForever_AppData.buyAck = {{ ["{self.install}"] = "1-{last}" }}')
        self.lua.execute(f"Mock.now = Mock.now + {9 * D}")
        self.scan_age(600)
        self.bought(1)
        self.assertEqual(len(self.log()), 2)       # old acknowledged rows go

    def test_too_many_rows_not_in_the_app_pause_automatic_purchases(self):
        self.intent.LOG_HARD = 2
        for _ in range(3):
            self.bought(1)
        self.assertEqual(self.db().buyLogPressure, 3)
        self.pick()
        ok, msg = self.ask(1)
        self.assertFalse(ok)
        self.assertEqual(self.refused()[-1], "autoLogFull")

    def test_an_app_that_acknowledges_less_than_before_pauses(self):
        self.bought(1)
        self.lua.execute(f'PriceBrokerForever_AppData.buyAck = {{ ["{self.install}"] = "1-1" }}')
        self.intent.Load()
        self.lua.execute(f'PriceBrokerForever_AppData.buyAck = {{ ["{self.install}"] = "" }}')
        self.pick()
        ok, msg = self.ask(1)
        self.assertFalse(ok)
        self.assertEqual(self.refused()[-1], "autoAckBack")


class ReviewFindingsTest(B2aCase):
    """Independent review of PR 165 (P0-1, P0-2, P1-1..P1-4, P2)."""

    def test_a_restored_file_never_reuses_an_id_nor_hides_a_purchase(self):
        self.bought(10)
        (row,) = self.log()
        self.limit(buys=[{"id": row.id, "at": row.at, "total": row.total}])
        self.lua.execute(f'PriceBrokerForever_AppData.buyAck = {{ ["{self.install}"] = "1" }}')
        # the SavedVariables file is restored from before that purchase
        self.lua.execute("local db = PriceBrokerForeverDB; db.buyOpenSeq = 0; db.buyLog = {};"
                         " db.buyAckSeen = nil; db.intents = nil")
        self.lua.execute(f"Mock.now = Mock.now + 60")
        self.intent.Load()
        self.bought(5)
        ids = [r.id for r in self.log()]
        self.assertEqual(ids, [f"{self.install}:2"])               # never :1 again
        self.assertEqual(self.spent(), 15 * G)
        self.pick()
        self.assertFalse(self.ask(6)[0])

    def test_the_same_id_at_another_time_counts_twice(self):
        self.limit(buys=[{"id": "x:1", "at": NOW - 2 * H, "total": 10 * G},
                         {"id": "x:1", "at": NOW - H, "total": 10 * G}])
        self.assertEqual(self.spent(), 20 * G)

    def test_the_app_and_the_addon_disagree_on_a_total_the_higher_counts(self):
        self.bought(5)
        (row,) = self.log()
        self.limit(buys=[{"id": row.id, "at": row.at, "total": row.total - 3}])
        self.assertEqual(self.spent(), 5 * G)

    def test_a_crash_lost_purchase_on_a_rich_character_opens_an_incident(self):
        self.intent.MoneyGap("Tester", -500 * G, 500000 * G)
        self.assertEqual(self.db().autoIncident.amount, 500 * G)

    def test_no_incident_where_no_automatic_purchase_can_be_made(self):
        self.limit(install="another")
        self.intent.MoneyGap("Tester", -500 * G, 1000 * G)
        self.assertIsNone(self.db().autoIncident)
        self.limit(install=self.install, cap=0)
        self.intent.MoneyGap("Tester", -500 * G, 1000 * G)
        self.assertIsNone(self.db().autoIncident)

    def test_an_open_purchase_of_another_character_explains_nothing(self):
        self.send(10)
        self.intent.MoneyGap("Alt", -10 * G, 50 * G)
        self.assertEqual(self.db().autoIncident.amount, 10 * G)

    def test_a_second_gap_needs_its_own_acknowledgement(self):
        self.intent.MoneyGap("Tester", -10 * G, 50 * G)
        first = self.db().autoIncident.at
        self.lua.execute("Mock.now = Mock.now + 600")
        self.intent.MoneyGap("Tester", -5 * G, 50 * G)
        self.limit(incidentAck=first)                              # acknowledged the first only
        self.assertIsNotNone(self.intent.OpenIncident())
        self.limit(incidentAck=self.db().autoIncident.last)
        self.assertIsNone(self.intent.OpenIncident())

    def test_a_later_gap_reserves_for_a_whole_window(self):
        self.intent.MoneyGap("Tester", -10 * G, 50 * G)
        self.lua.execute(f"Mock.now = Mock.now + {23 * H}")
        self.intent.MoneyGap("Tester", -5 * G, 50 * G)
        self.lua.execute(f"Mock.now = Mock.now + {2 * H}")      # 25 h after the first gap
        self.assertIsNotNone(self.intent.OpenIncident())
        self.assertEqual(self.spent(), 15 * G)

    def test_a_migrated_count_without_dates_is_carried(self):
        self.lua.execute("""local db = PriceBrokerForeverDB; db.intents = nil
            db.buyCount = { ["pve_horde:2589::flip"] = { n = 30 } }""")
        self.intent.Migrate()
        self.assertIsNone(self.db().intents["pve_horde:2589::resale"].lastBuy)
        gone = "table.remove(PriceBrokerForever_AppData.shopping, 1)\n"
        for _ in range(8):
            self.reload(later=D, app=gone)
        self.reload(later=600)
        self.assertEqual(self.remaining(self.pick()), 0)

    def test_two_expiries_still_carry_what_was_bought(self):
        self.limit(cap=40 * G)
        self.pick()
        self.bought(30)
        gone = "table.remove(PriceBrokerForever_AppData.shopping, 1)\n"
        for _round in range(2):
            for _ in range(8):
                self.reload(later=D, app=gone)
            self.assertTrue(self.db().intents["pve_horde:2589::resale"].expired)
            self.reload(later=600)
            self.assertEqual(self.remaining(self.pick()), 0)

    def test_a_migrated_flip_count_survives_its_expiry(self):
        self.lua.execute(f"""local db = PriceBrokerForeverDB; db.intents = nil
            db.buyCount = {{ ["pve_horde:2589::flip"] = {{ n = 30, since = {NOW - D}, at = {NOW - H} }} }}""")
        self.intent.Migrate()
        self.assertEqual(self.db().intents["pve_horde:2589::resale"].lastBuy, NOW - H)
        gone = "table.remove(PriceBrokerForever_AppData.shopping, 1)\n"
        for _ in range(8):
            self.reload(later=D, app=gone)
        self.reload(later=600)
        self.assertEqual(self.remaining(self.pick()), 0)

    def list_entry(self, units, intent=None, added=None):
        extra = (f', intentId = "{intent}"' if intent else "") + (f", added = {added}" if added else "")
        return self.lua.eval(f'{{ market = "pve_horde", itemID = 2589, suffix = "", maxPrice = 12000,'
                             f' units = {units}, source = "list"{extra} }}')

    def test_an_entry_of_before_b2a_added_again_is_a_new_intent(self):
        added = NOW - D
        self.lua.execute(f"""local db = PriceBrokerForeverDB; db.intents = nil
            db.buyCount = {{ ["pve_horde:2589::list"] = {{ n = 100, since = {added}, at = {NOW - H} }} }}""")
        self.intent.Migrate()
        self.assertEqual(self.remaining(self.list_entry(100, added=added)), 0)
        # edited in the app (added kept), now with an intent id: the same intent
        self.assertEqual(self.remaining(self.list_entry(100, "L1", added=added)), 0)

    def test_an_entry_of_before_b2a_removed_and_added_again(self):
        added = NOW - D
        self.lua.execute(f"""local db = PriceBrokerForeverDB; db.intents = nil
            db.buyCount = {{ ["pve_horde:2589::list"] = {{ n = 100, since = {added}, at = {NOW - H} }} }}""")
        self.intent.Migrate()
        self.assertEqual(self.remaining(self.list_entry(100, "L2", added=NOW - 60)), 100)

    def test_a_closed_intent_id_never_opens_again_at_0(self):
        self.buy.Count(self.list_entry(100, "L1"), 60)
        self.assertEqual(self.remaining(self.list_entry(100, "L2")), 100)    # added again
        self.assertEqual(self.remaining(self.list_entry(100, "L1")), 40)     # an older Data.lua

    def test_the_log_pause_lifts_once_the_app_acknowledges(self):
        self.intent.LOG_HARD = 2
        for _ in range(3):
            self.bought(1)
        self.assertEqual(self.db().buyLogPressure, 3)
        self.lua.execute(f'PriceBrokerForever_AppData.buyAck = {{ ["{self.install}"] = "1-3" }}')
        self.intent.Load()
        self.assertIsNone(self.db().buyLogPressure)
        self.pick()
        self.assertTrue(self.ask(1)[0])

    def test_days_without_valid_data_are_not_counted_as_gone(self):
        self.limit(cap=40 * G)
        self.pick()
        self.bought(30)
        gone = "table.remove(PriceBrokerForever_AppData.shopping, 1)\n"
        for _ in range(10):
            self.reload(later=D, fresh=False, app=gone)
        self.reload(later=D, app=gone)                             # first valid load without it
        rec = self.db().intents["pve_horde:2589::resale"]
        self.assertFalse(rec.expired)
        for _ in range(7):
            self.reload(later=D, app=gone)
        self.assertTrue(self.db().intents["pve_horde:2589::resale"].expired)

    def test_a_new_price_after_confirm_reserves_the_higher_total(self):
        self.pick()
        ok, msg = self.ask(10)
        self.assertTrue(ok, msg)
        ok, msg = self.buy.Confirm(self.buy)
        self.assertTrue(ok, msg)
        self.quote(G - 1000, 10)          # cheaper after Confirm: the reserve stays at the search's cost
        self.assertEqual(self.left(), 10 * G)


class ThirdReviewTest(B2aCase):
    """Third independent review (B2A_revision_3_final.md): P1-A (the app sends
    the gold incident back), P1-B (a shortened window held by the app, a
    missing autoSpend records nothing), P2-1 (unlock from the last gap), P2-2
    (an answer that frees the limit is confirmed and audited)."""

    def test_a_data_file_without_autospend_never_looks_like_a_shorter_window(self):
        self.limit(windowH=168, buys=[{"id": "x:1", "at": NOW - 3 * D, "total": 20 * G}])
        self.intent.Load()
        self.assertEqual(self.left(), 0)
        self.lua.execute("PriceBrokerForever_AppData.autoSpend = nil")   # older app / export error
        self.intent.Load()
        self.assertEqual(self.intent.WindowSeconds(), 168 * H)
        self.lua.execute(f"Mock.now = Mock.now + {8 * D}")
        self.spend = {"cap": self.cap, "windowH": 24, "install": self.install,
                      "buys": [{"id": "x:2", "at": NOW + 6 * D, "total": 20 * G}]}
        self.apply_spend()
        self.intent.Load()
        self.assertEqual(self.left(), 0)     # 7 days still apply after the real change

    def test_the_app_keeps_a_shortened_window_after_a_restored_file(self):
        self.limit(windowH=168, buys=[{"id": "x:1", "at": NOW - 3 * D, "total": 20 * G}])
        self.intent.Load()
        self.lua.execute("PriceBrokerForeverDB.autoWindow = nil")   # restored / new WTF
        self.limit(windowH=24, holdH=168, holdUntil=NOW + 6 * D)
        self.assertEqual(self.left(), 0)
        self.lua.execute(f"Mock.now = Mock.now + {6 * D + 1}")     # the hold has passed
        self.assertEqual(self.left(), 20 * G)

    def test_an_incident_sent_back_by_the_app_survives_a_restored_file(self):
        self.intent.MoneyGap("Tester", -10 * G, 50 * G)
        inc = self.db().autoIncident
        sent = {"at": inc.at, "last": inc.last, "amount": inc.amount, "char": "Tester"}
        self.lua.execute("PriceBrokerForeverDB.autoIncident = nil")
        self.assertEqual(self.left(), 20 * G)               # what the review found
        self.limit(incident=sent)
        self.assertEqual(self.left(), 10 * G)
        why, code = self.intent.AutoSpendBlocked(self.lua.eval('{source="flip"}'), 1, None)
        self.assertEqual(code, "autoIncident")
        self.limit(incidentAck=inc.last)                   # confirmed in the app
        self.assertEqual(self.left(), 20 * G)

    def test_the_unlock_shown_counts_from_the_last_gap(self):
        self.intent.MoneyGap("Tester", -10 * G, 50 * G)
        self.lua.execute(f"Mock.now = Mock.now + {23 * H}")
        self.intent.MoneyGap("Tester", -5 * G, 50 * G)
        last = int(self.db().autoIncident.last)
        why = self.intent.AutoSpendBlocked(self.lua.eval('{source="flip"}'), 1, None)[0]
        shown = self.lua.eval(f'date("%d-%m %H:%M", {last + 24 * H})')
        self.assertIn("Resumes on " + shown, why)

    def test_failed_on_an_automatic_purchase_is_confirmed_and_audited(self):
        self.send(10)
        self.lua.execute("Mock.RunTimers()")
        self.assertEqual(self.left(), 10 * G)
        ok, msg = self.buy.Resolve("failed")
        self.assertFalse(ok)
        self.assertIn("after this answer", msg)
        self.assertIn("/pbf buy failed confirm", msg)
        self.assertEqual(self.left(), 10 * G)               # nothing changed
        ok, msg = self.buy.Resolve("failed", None, True)
        self.assertTrue(ok, msg)
        self.assertEqual(self.left(), 20 * G)
        audit = self.db().buyAudit
        self.assertEqual(audit[1].action, "failed_auto")
        self.assertEqual(int(audit[1].before) - int(audit[1].after), 10 * G)

    def test_bought_answer_needs_no_extra_confirmation(self):
        self.send(10)
        self.lua.execute("Mock.RunTimers()")
        ok, msg = self.buy.Resolve("bought")
        self.assertTrue(ok, msg)
        self.assertEqual(self.left(), 10 * G)
        self.assertIsNone(self.db().buyAudit)


class SecondAdvisorTest(B2aCase):
    """PO 20-12 20:16: R-01 (a 2.13 purchase still open at the migration),
    R-02 (gaps without valid data), decision 3 (CARRY_DAYS removed)."""

    GONE = "table.remove(PriceBrokerForever_AppData.shopping, 1)\n"

    def legacy_open(self, n_counted, pending, since):
        self.lua.execute(f"""local db = PriceBrokerForeverDB; db.intents = nil
            db.buyCount = {{ ["pve_horde:2589::list"] = {{ n = {n_counted}, since = {since}, at = {NOW - H} }} }}
            db.buyOpen = {{ seq = 7, at = {NOW - H}, kind = "commodity", itemID = 2589, suffix = "",
                name = "Linen", source = "list", market = "pve_horde", key = "pve_horde:2589::list",
                since = {since}, quantity = {pending}, unitPrice = {G}, total = {pending * G},
                unknown = "reload" }}""")
        self.lua.execute(f"Mock.now = {NOW}")
        self.intent.Migrate()

    def entry(self, since):
        return self.lua.eval(f'{{ market = "pve_horde", itemID = 2589, suffix = "", maxPrice = 12000,'
                             f' units = 100, source = "list", added = {since} }}')

    # R-01: 100 authorised, 60 bought, 20 pending with 2.13, update to B2a
    def test_r01_a_pending_purchase_of_2_13_that_failed_gives_its_units_back(self):
        since = NOW - D
        self.legacy_open(80, 20, since)        # 2.13 counted the 20 at Confirm
        e = self.entry(since)
        self.assertEqual(self.buy.Remaining(e), 20)
        ok, msg = self.buy.Resolve("failed")
        self.assertTrue(ok, msg)
        self.assertEqual(self.buy.Remaining(e), 40)
        self.assertEqual(self.db().buyCount["pve_horde:2589::list"].n, 60)   # the old counter too

    def test_r01_a_pending_purchase_of_2_13_that_arrived_leaves_20(self):
        since = NOW - D
        self.legacy_open(80, 20, since)
        e = self.entry(since)
        ok, msg = self.buy.Resolve("bought")
        self.assertTrue(ok, msg)
        self.assertEqual(self.buy.Remaining(e), 20)
        self.assertEqual(self.log()[-1].quantity, 20)

    def test_r01_a_purchase_confirmed_after_the_migration_is_not_taken_from_the_base(self):
        since = NOW - D
        self.legacy_open(80, 20, since)
        self.lua.execute(f"PriceBrokerForeverDB.buyOpen.at = {NOW + 60}")   # an older addon after
        self.buy.Resolve("failed")
        self.assertEqual(self.buy.Remaining(self.entry(since)), 20)

    # R-02: one valid absence, 8 days without valid data, a new valid absence
    def test_r02_days_without_valid_data_are_not_absence(self):
        self.pick()
        self.bought(10)
        self.reload(later=D, app=self.GONE)             # first valid load without it
        self.reload(later=8 * D, fresh=False, app=self.GONE)   # 8 days: old data only
        self.reload(later=600, app=self.GONE)           # valid again, still absent
        rec = self.db().intents["pve_horde:2589::resale"]
        self.assertFalse(rec.expired)
        self.assertEqual(rec.absentFor, 0)
        for day in range(6):
            self.reload(later=D, app=self.GONE)
            self.assertFalse(self.db().intents["pve_horde:2589::resale"].expired, day)
        self.reload(later=D, app=self.GONE)             # 7 days of valid data without it
        self.assertTrue(self.db().intents["pve_horde:2589::resale"].expired)

    # decision 3: elapsed time never re-authorises a full automatic purchase
    def check_carried_after(self, days, sold=0, inventory_known=True):
        self.limit(cap=40 * G)
        self.pick()
        self.bought(30)
        # fourth review P2-11: before B2b the addon reads no position. Sales made
        # since (sold) or bags it cannot see (inventory unknown) must free
        # nothing: the data below is there to show it is not used to free units
        if sold:
            self.lua.execute(f"PriceBrokerForeverDB.sellLog = {{ {{ itemID = 2589, quantity = {sold} }} }}")
        if not inventory_known:
            self.lua.execute("PriceBrokerForeverDB.inventory = nil")
        for _ in range(8):                               # the intent expires
            self.reload(later=D, app=self.GONE)
        self.assertTrue(self.db().intents["pve_horde:2589::resale"].expired)
        self.reload(later=max(0, days - 8) * D + 600)    # `days` after the purchase, back again
        self.assertEqual(self.remaining(self.pick()), 0, days)

    def test_carry_30_days(self):
        self.check_carried_after(30)

    def test_carry_31_days(self):
        self.check_carried_after(31)

    def test_carry_60_days_partly_sold(self):
        self.check_carried_after(60, sold=10)

    def test_carry_90_days_inventory_unknown(self):
        self.check_carried_after(90, inventory_known=False)

    def test_carry_180_days(self):
        self.check_carried_after(180)

    def test_a_manual_entry_is_never_limited_by_an_old_automatic_intent(self):
        self.limit(cap=40 * G)
        self.pick()
        self.bought(30)
        for _ in range(8):                               # the automatic intent expires
            self.reload(later=D, app=self.GONE)
        self.reload(later=30 * D)
        e = self.lua.eval('{ market = "pve_horde", itemID = 2589, suffix = "", maxPrice = 12000,'
                          ' units = 50, source = "list", intentId = "L1" }')
        self.assertEqual(self.buy.Remaining(e), 50)


class FourthReviewTest(B2aCase):
    """Fourth independent review of 846198c: P1-1 (a removed entry of yours
    authorised automatic flips and the carry could fall to 0), P1-2 (a new
    local incident hid the one the app sent back), P2-1."""

    GONE = "table.remove(PriceBrokerForever_AppData.shopping, 1)\n"
    IK = "pve_horde:2589::resale"

    def list_entry(self, units, intent):
        return self.lua.eval(f'{{ market = "pve_horde", itemID = 2589, suffix = "", maxPrice = 12000,'
                             f' units = {units}, source = "list", intentId = "{intent}" }}')

    def expire_auto_30(self):
        self.limit(cap=40 * G)
        self.pick()
        self.bought(30)
        for _ in range(8):
            self.reload(later=D, app=self.GONE)
        self.assertTrue(self.db().intents[self.IK].expired)

    def test_p1_1_a_removed_entry_of_yours_never_authorises_a_flip(self):
        self.expire_auto_30()
        e = self.list_entry(50, "L1")
        self.assertEqual(self.buy.Remaining(e), 50)      # yours: not limited (decision 3)
        self.buy.Count(e, 5)
        self.reload(later=60 * D)                        # entry removed, the flip is back
        self.assertEqual(self.remaining(self.pick()), 0)
        rec = self.db().intents[self.IK]
        self.assertEqual(rec.origin, "flip")
        self.assertEqual(self.intent.Consumed(rec), 35)  # 30 automatic + 5 yours

    def test_p1_1_closing_entries_never_lowers_what_was_bought(self):
        self.expire_auto_30()
        self.buy.Remaining(self.list_entry(50, "L1"))
        self.buy.Remaining(self.list_entry(50, "L2"))   # removed and added again
        self.assertEqual(self.intent.Used(self.IK), 30)
        self.reload(later=90 * D)
        self.assertEqual(self.remaining(self.pick()), 0)

    def test_p1_1_a_failed_purchase_still_gives_its_units_back(self):
        self.limit(cap=40 * G)
        self.pick()
        self.bought(10)
        self.assertEqual(self.intent.Used(self.IK), 10)
        self.intent.GiveBack(self.lua.eval(
            f'{{ ik = "{self.IK}", intentId = PriceBrokerForeverDB.intents["{self.IK}"].id, quantity = 4 }}'))
        self.assertEqual(self.intent.Used(self.IK), 6)

    def test_p1_1_an_early_b2a_file_without_the_total_starts_from_what_it_holds(self):
        self.expire_auto_30()
        self.lua.execute("PriceBrokerForeverDB.intentUsed = nil")
        self.assertEqual(self.intent.Used(self.IK), 30)

    def test_r02_loads_always_more_than_24_h_apart_never_expire_an_intent(self):
        # conservative (documented): without two valid loads within 24 h no
        # absence is ever counted, so the intent and what it bought stay
        self.pick()
        self.bought(10)
        for _ in range(30):
            self.reload(later=25 * H, app=self.GONE)
        self.assertFalse(self.db().intents[self.IK].expired)

    def test_p2_8_a_later_larger_recommendation_never_widens_an_expired_intent(self):
        self.expire_auto_30()
        bigger = "PriceBrokerForever_AppData.shopping[1].units = 100\n"
        self.reload(later=D, app=bigger)               # an export without flips looked absent
        rec_e = self.pick()
        self.assertEqual(rec_e.units, 100)
        self.assertEqual(self.remaining(rec_e), 0)       # min(30, 100) - 30 bought

    def test_p1_2_a_new_gap_after_a_restore_never_hides_the_incident_sent_back(self):
        self.limit(cap=20 * G)
        self.intent.MoneyGap("Tester", -10 * G, 50 * G)
        inc = self.db().autoIncident
        sent = {"at": inc.at, "last": inc.last, "amount": inc.amount, "char": "Tester"}
        self.lua.execute("PriceBrokerForeverDB.autoIncident = nil")      # restored file
        self.limit(cap=20 * G, incident=sent)
        self.assertEqual(self.left(), 10 * G)
        self.lua.execute(f"Mock.now = Mock.now + {H}")
        self.intent.MoneyGap("Tester", -5 * G, 50 * G)
        self.assertEqual(self.left(), 5 * G)                              # both reserve

    def test_p1_2_two_different_open_incidents_both_reserve(self):
        self.limit(cap=20 * G, incident={"at": NOW - H, "last": NOW - H, "amount": 10 * G, "char": "A"})
        self.lua.execute(f"PriceBrokerForeverDB.autoIncident = {{ at = {NOW}, last = {NOW},"
                         f" amount = {3 * G}, char = 'B' }}")
        self.assertEqual(self.left(), 7 * G)
        self.lua.execute(f"PriceBrokerForeverDB.autoIncident.at = {NOW - H}")   # the same one
        self.assertEqual(self.left(), 10 * G)

    def test_p2_1_a_2_13_purchase_of_another_counter_start_is_not_given_back(self):
        since = NOW - D
        self.lua.execute(f"""local db = PriceBrokerForeverDB; db.intents = nil; db.intentUsed = nil
            db.buyCount = {{ ["pve_horde:2589::list"] = {{ n = 80, since = {since}, at = {NOW - H} }} }}
            db.buyOpen = {{ seq = 7, at = {NOW - H}, kind = "commodity", itemID = 2589, suffix = "",
                name = "Linen", source = "list", market = "pve_horde", key = "pve_horde:2589::list",
                since = {since - D}, quantity = 20, unitPrice = {G}, total = {20 * G},
                unknown = "reload" }}""")
        self.intent.Migrate()
        ok, msg = self.buy.Resolve("failed")
        self.assertTrue(ok, msg)
        self.assertEqual(self.db().intents[self.IK].base, 80)
        self.assertEqual(self.intent.Used(self.IK), 80)


class FifthReviewTest(B2aCase):
    """Fifth independent review of 1d947a0: P2-A, P2-B (regressions of the
    P1-1 fix), P2-C (incident counted twice), P2-F, P2-G (own entry adopting a
    live automatic intent)."""

    GONE = "table.remove(PriceBrokerForever_AppData.shopping, 1)\n"
    IK = "pve_horde:2589::resale"

    def list_entry(self, units, intent):
        return self.lua.eval(f'{{ market = "pve_horde", itemID = 2589, suffix = "", maxPrice = 12000,'
                             f' units = {units}, source = "list", intentId = "{intent}" }}')

    def test_p2_a_an_entry_added_again_after_a_flip_is_a_new_intent(self):
        e1 = self.list_entry(100, "L1")
        self.buy.Count(e1, 100)
        self.assertEqual(self.remaining(self.pick()), 0)           # decision 10
        self.assertEqual(self.buy.Remaining(self.list_entry(100, "L2")), 100)   # Q1
        self.assertEqual(self.intent.Used(self.IK), 100)          # automatic flips still see it
        self.assertEqual(self.remaining(self.pick()), 0)

    def test_p2_b_the_same_entry_back_after_a_flip_keeps_its_own_count(self):
        self.limit(cap=40 * G)
        self.pick()
        self.bought(30)
        for _ in range(8):
            self.reload(later=D, app=self.GONE)
        e1 = self.list_entry(100, "L1")
        self.assertEqual(self.buy.Remaining(e1), 100)
        self.buy.Count(e1, 40)
        self.reload(later=D)                                       # the flip shows once
        self.remaining(self.pick())
        self.assertEqual(self.buy.Remaining(self.list_entry(100, "L1")), 60)

    def test_p2_g_an_entry_adopting_a_live_automatic_intent_counts_only_its_purchases(self):
        self.limit(cap=40 * G)
        self.pick()
        self.bought(30)
        for _ in range(8):
            self.reload(later=D, app=self.GONE)
        self.reload(later=D)
        self.assertEqual(self.remaining(self.pick()), 0)           # the live one: 30 carried
        self.assertEqual(self.buy.Remaining(self.list_entry(100, "L1")), 100)

    def test_p2_c_the_incident_this_file_holds_is_counted_once(self):
        self.limit(cap=30 * G, incident={"at": NOW - 2 * H, "last": NOW - H, "amount": 15 * G, "char": "A",
                                         "parts": [{"at": NOW - 2 * H, "amount": 10 * G},
                                                   {"at": NOW - H, "amount": 5 * G}]})
        self.lua.execute(f"PriceBrokerForeverDB.autoIncident = {{ at = {NOW - H}, last = {NOW - H},"
                         f" amount = {5 * G}, char = 'B' }}")
        self.assertEqual(self.left(), 15 * G)
        self.lua.execute(f"PriceBrokerForeverDB.autoIncident.amount = {8 * G}")   # a later gap here
        self.assertEqual(self.left(), 12 * G)
        self.limit(incidentAck=NOW - H)
        self.assertEqual(self.left(), 30 * G)

    def test_r6_p2_2_damaged_parts_never_lower_the_amount_sent(self):
        self.limit(cap=30 * G, incident={"at": NOW - 2 * H, "last": NOW - H, "amount": 15 * G, "char": "A",
                                         "parts": [{}]})
        self.lua.execute(f"PriceBrokerForeverDB.autoIncident = {{ at = {NOW - H}, last = {NOW - H},"
                         f" amount = {5 * G}, char = 'B' }}")
        self.assertLessEqual(self.left(), 15 * G)

    def test_p2_f_no_give_back_without_a_migrated_counter_of_that_source(self):
        self.lua.execute(f"""local db = PriceBrokerForeverDB; db.intents = nil; db.intentUsed = nil
            db.buyCount = {{ ["pve_horde:2589::flip"] = {{ n = 30, since = {NOW - 5 * D}, at = {NOW - 4 * D} }} }}
            db.buyOpen = {{ seq = 7, at = {NOW - 2 * D}, kind = "commodity", itemID = 2589, suffix = "",
                name = "Linen", source = "list", market = "pve_horde", key = "pve_horde:2589::list",
                since = {NOW - 40 * D}, quantity = 20, unitPrice = {G}, total = {20 * G}, unknown = "reload" }}""")
        self.lua.execute(f"Mock.now = {NOW}")
        self.intent.Migrate()
        ok, msg = self.buy.Resolve("failed")
        self.assertTrue(ok, msg)
        self.assertEqual(self.db().intents[self.IK].base, 30)


class StatusTest(B2aCase):
    def test_pbf_buy_shows_this_installation_and_the_limit(self):
        self.bought(5)
        self.lua.execute("Mock.printed = {}")
        self.lua.execute('SlashCmdList.PRICEBROKERFOREVER("buy")')
        printed = list(self.mock.printed.values())
        line = [p for p in printed if "This installation" in p][0]
        self.assertIn(self.install, line)
        self.assertIn("M(50000) of M(200000) spent in the last 24 h, M(150000) left", line)


class MigrationTest(B2aCase):
    def migrate(self, lua):
        db = self.db()
        db.intents = None
        self.lua.execute(lua)
        self.intent.Migrate()

    def test_counters_of_2_13_become_the_base_of_the_intents(self):
        self.migrate("""local db = PriceBrokerForeverDB
            db.buyCount = { ["pve_horde:2589::flip"] = { n = 20, since = 1 },
                            ["pve_horde:2589::list"] = { n = 4, since = 2 },
                            ["pve_horde:2592::craft"] = { n = 7, since = 3 },
                            ["bad key"] = { n = 99 } }""")
        rec = self.db().intents["pve_horde:2589::resale"]
        self.assertEqual((rec.base, rec.id, rec.origin), (24, "legacy", "list"))
        self.assertEqual(self.remaining(self.pick()), 6)
        self.assertEqual(self.db().buyCount["pve_horde:2592::craft"].n, 7)   # kept as it was

    def test_without_counters_nothing_is_invented(self):
        self.migrate("PriceBrokerForeverDB.buyCount = nil")
        self.assertEqual(self.remaining(self.pick()), 30)

    def test_automatic_rows_of_2_13_count_in_the_window(self):
        self.lua.execute(f"""PriceBrokerForeverDB.buyLog = {{ {{ at = {NOW - H}, itemID = 2589,
            quantity = 12, unitPrice = {G}, source = "flip" }}, {{ at = {NOW - H}, itemID = 2592,
            quantity = 1, unitPrice = {50 * G}, source = "list" }} }}""")
        self.assertEqual(self.spent(), 12 * G)
        legacy = self.intent.LegacyId(self.log()[0])
        self.limit(buys=[{"id": legacy, "at": NOW - H, "total": 12 * G}])   # the app lists it too
        self.assertEqual(self.spent(), 12 * G)


if __name__ == "__main__":
    unittest.main()
