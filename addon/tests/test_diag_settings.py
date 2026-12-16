"""Price Broker Forever, 10G.2-E: Settings and Diagnostics of the Auction
Forever window (SettingsUI.lua, DiagUI.lua, the coordinated append to
AFWindow.lua). docs/audit/34. Needs lupa.
"""

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import test_price_broker  # noqa: E402
from test_price_broker import BrokerTestCase  # noqa: E402

MUTATING = ("PostItem", "PostCommodity", "ConfirmPostItem", "ConfirmPostCommodity",
            "StartCommoditiesPurchase", "ConfirmCommoditiesPurchase", "CancelCommoditiesPurchase",
            "PlaceBid", "CancelAuction", "SendSearchQuery", "SendBrowseQuery")


class ECase(BrokerTestCase):
    def setUp(self):
        super().setUp()
        self.reg = self.ns.SettingsRegistry
        self.sui = self.ns.SettingsUI
        self.diag = self.ns.DiagUI
        self.s = self.lua.globals().PriceBrokerForeverDB.settings

    def set(self, key, value):
        return self.lua.eval("function(r, k, v) local ok, why = r.Set(k, v) return ok, why or '' end")(self.reg, key, value)

    def slash(self, text):
        self.lua.execute(f'SlashCmdList.PRICEBROKERFOREVER("{text}")')

    def issues(self):
        out = self.diag.Issues()
        return [out[i] for i in range(1, len(out) + 1)]

    def ids(self):
        return [i.id for i in self.issues()]

    def count_mutating_calls(self):
        self.lua.execute("Mock.mutating = {}")
        for name in MUTATING:
            self.lua.execute(f"""
                local old = C_AuctionHouse.{name} or function() end
                C_AuctionHouse.{name} = function(...) table.insert(Mock.mutating, "{name}") return old(...) end
            """)
        return lambda: len(self.lua.globals().Mock.mutating)


class RegistryTest(ECase):
    def test_old_kinds_behave_as_before(self):
        self.assertTrue(self.set("tabLabels", "af")[0])
        self.assertEqual(self.s.tabLabels, "af")
        self.assertFalse(self.set("tabLabels", "nonsense")[0])
        self.assertEqual(self.s.tabLabels, "af")

    def test_number_out_of_range_is_refused_with_a_reason(self):
        ok, why = self.set("undercutPercent", 70)
        self.assertFalse(ok)
        self.assertIn("At most 50", why)
        self.assertEqual(self.s.undercutPercent, 0)
        ok, why = self.set("undercutPercent", 2.4)      # off-step: refused, value kept (P1-102)
        self.assertFalse(ok)
        self.assertIn("steps of", why)
        self.assertEqual(self.s.undercutPercent, 0)
        ok, _ = self.set("undercutPercent", 5)
        self.assertTrue(ok)
        self.assertEqual(self.s.undercutPercent, 5)

    def test_readonly_is_refused(self):
        ok, why = self.set("craftRules", "x")
        self.assertFalse(ok)
        self.assertIn("shown here only", why)

    def test_level_and_scope_defaults(self):
        by = self.reg.byKey
        self.assertEqual((by.sellWithin.level, by.sellWithin.scope), ("basic", "character"))
        self.assertEqual((by.autoNext.level, by.autoNext.scope), ("basic", "account"))
        self.assertEqual((by.craftFloor.level, by.craftFloor.scope), ("advanced", "account"))
        self.assertEqual(by.tabLabels.scope, "account")
        self.assertEqual(by.scannerHouse.scope, "scanner")

    def test_market_choices_follow_the_app_file(self):
        choices = self.reg.Choices(self.reg.byKey.market)
        values = [choices[i].value for i in range(1, len(choices) + 1)]
        self.assertEqual(values, ["auto", "pve_horde", "pve_neutral", "pvp_horde"])
        self.assertTrue(self.set("market", "pvp_horde")[0])
        self.assertFalse(self.set("market", "nowhere")[0])

    def test_per_character_value_is_kept_per_character(self):
        self.set("sellWithin", 24)
        char = self.lua.globals().PriceBrokerForeverDB.charSettings[self.ns.CharKey()]
        self.assertEqual(char.sellWithin, 24)


class SlashOnlySettingsTest(ECase):
    """The five behaviours that were slash-only write the same values from
    the page as from their command (docs/audit/34 §1.2)."""

    def test_floorwait(self):
        self.slash("floorwait")
        by_slash = self.s.waitAboveCheapest
        self.slash("floorwait")
        self.assertTrue(self.set("waitAboveCheapest", by_slash)[0])
        self.assertEqual(self.s.waitAboveCheapest, by_slash)
        self.assertFalse(by_slash)

    def test_craftfloor(self):
        self.assertTrue(self.set("craftFloor", False)[0])
        self.assertFalse(self.s.craftFloor)
        self.slash("craftfloor on")
        self.assertTrue(self.s.craftFloor)

    def test_tsm(self):
        self.assertTrue(self.set("tsmPrices", False)[0])
        self.assertFalse(self.s.tsmPrices)
        self.assertTrue(self.set("tsmMarket", "pve_neutral")[0])
        self.assertEqual(self.s.tsmMarket, "pve_neutral")
        self.assertTrue(self.reg.byKey.tsmPrices.reload)

    def test_journal_switch_calls_the_journal(self):
        self.assertTrue(self.set("journalCapture", False)[0])
        self.assertFalse(self.s.journalCapture)
        self.assertFalse(self.ns.Journal.CaptureOn())
        self.assertTrue(self.set("journalCapture", True)[0])
        self.assertTrue(self.ns.Journal.CaptureOn())

    def test_trace_switch_uses_the_diag_switch(self):
        self.assertTrue(self.set("eventTrace", True)[0])
        self.assertTrue(self.ns.Diag.On())
        self.assertEqual(self.reg.Text(self.reg.byKey.eventTrace), "On")
        self.slash("trace off")
        self.assertEqual(self.reg.Text(self.reg.byKey.eventTrace), "Off")

    def test_confirmations_follow_the_po_rules(self):
        """PO 16-12 (E4): confirm turning the journal off and turning the
        event trace on by hand; not re-enabling the journal, not visual or
        safety-limit preferences (they show their consequence inline), not
        turning the trace off unless a running test set it."""
        by = self.reg.byKey
        for key in ("neverBelowCheapest", "maxRaisePercent", "respectFloor", "waitAboveCheapest", "craftFloor",
                    "autoNext", "showDetails", "hideNoData"):
            self.assertIsNone(self.sui.Confirmation(by[key], False), key)
            self.assertTrue(by[key].consequence or by[key].level == "basic", key)
        off = self.sui.Confirmation(by.journalCapture, False)
        self.assertTrue(off.what and off.howLong and off.undo)
        self.assertNotEqual(off.confirmText, "OK")
        self.assertIsNone(self.sui.Confirmation(by.journalCapture, True))
        self.assertTrue(self.sui.Confirmation(by.eventTrace, True))
        self.assertIsNone(self.sui.Confirmation(by.eventTrace, False))

    def test_every_default_is_unchanged(self):
        """The page reports nothing as changed on a fresh install: it uses
        the existing defaults (no default changed by this delivery)."""
        changed = [d.key for d in self.reg.list.values() if self.sui.IsChanged(d)]
        self.assertEqual(changed, [])


class ScannerSettingsTest(ECase):
    FAKE_API = """AuctionForeverScanner_API = { apiVersion = 2,
        store = { houseOverride = "auto", keepFullScans = 3 },
        GetSettings = function()
            local s = AuctionForeverScanner_API.store
            return { { key = "houseOverride", label = "House", value = s.houseOverride, default = "auto", editable = true },
                     { key = "keepFullScans", label = "Full scans", value = s.keepFullScans, default = 3, editable = true },
                     { key = "cooldownSeconds", label = "Cooldown", value = 900, default = 900, editable = false } }
        end,
        SetSetting = function(k, v)
            if k == "keepFullScans" and (v < 1 or v > 3) then return false, "Must be a whole number from 1 to 3." end
            if k ~= "houseOverride" and k ~= "keepFullScans" then return false, "This value is shown only." end
            AuctionForeverScanner_API.store[k] = v
            return true
        end }"""

    def test_without_the_scanner_nothing_breaks(self):
        ok, why = self.set("scannerHouse", "Horde")
        self.assertFalse(ok)
        self.assertIn("not loaded", why)
        self.assertEqual(self.reg.Text(self.reg.byKey.scannerTiming), "Scanner not loaded")

    def test_scanner_settings_go_through_its_api(self):
        self.lua.execute(self.FAKE_API)
        self.assertTrue(self.set("scannerHouse", "Blackwater")[0])
        self.assertEqual(self.lua.globals().AuctionForeverScanner_API.store.houseOverride, "Blackwater")
        self.assertEqual(self.reg.Text(self.reg.byKey.scannerHouse), "Neutral")
        self.assertIn("Cooldown 900", self.reg.Text(self.reg.byKey.scannerTiming))
        self.assertTrue(self.sui.IsChanged(self.reg.byKey.scannerHouse))
        self.assertFalse(self.set("scannerKeepFull", 5)[0])           # the registry's own range


class ResetTest(ECase):
    def test_reset_includes_this_characters_own_settings(self):
        """PO decision 16-12-2026: Reset also resets the four per-character settings."""
        self.set("sellWithin", 24)
        self.set("priceMode", "app")
        self.set("autoNext", False)
        self.slash("reset")
        s = self.lua.globals().PriceBrokerForeverDB.settings
        self.assertEqual((s.sellWithin, s.priceMode, s.autoNext), (8, "smart", True))
        self.assertIsNone(self.lua.globals().PriceBrokerForeverDB.charSettings[self.ns.CharKey()])
        self.assertIn("this character's own", self.sui.ResetText())

    def test_other_characters_and_trace_are_kept(self):
        self.lua.execute('PriceBrokerForeverDB.charSettings["Other-Realm"] = { sellWithin = 2 }')
        self.set("eventTrace", True)
        self.sui.Reset()
        db = self.lua.globals().PriceBrokerForeverDB
        self.assertEqual(db.charSettings["Other-Realm"].sellWithin, 2)
        self.assertTrue(self.ns.Diag.On())

    def test_other_commands_still_reach_core(self):
        self.slash("floorwait")
        self.assertFalse(self.lua.globals().PriceBrokerForeverDB.settings.waitAboveCheapest)


class SectionTest(ECase):
    def test_replace_section_and_register_still_refuses_duplicates(self):
        af = self.ns.AF
        self.assertFalse(af.RegisterSection("settings", "X", 1, None, None))
        self.assertTrue(af.ReplaceSection("settings", None, None, None, None))
        self.assertEqual(af.sections.settings.title, "Settings")
        self.assertEqual(af.sections.settings.order, 40)


class IssuesTest(ECase):
    def test_quiet_install_has_no_warning(self):
        sev = [i.severity for i in self.issues()]
        self.assertNotIn("critical", sev)
        self.assertNotIn("warning", sev)

    def test_missing_app_data_is_critical(self):
        self.lua.execute("PriceBrokerForever_AppData = nil")
        issues = self.issues()
        self.assertEqual(issues[0].id, "appdata.problem")
        self.assertEqual(issues[0].severity, "critical")
        self.assertEqual(issues[0].affects[1], "trading")

    def test_stale_app_data_is_a_warning(self):
        self.lua.execute("Mock.now = Mock.now + 3 * 86400")
        self.assertIn("appdata.stale", self.ids())

    def test_trace_left_on_without_a_test(self):
        self.set("eventTrace", True)
        issue = [i for i in self.issues() if i.id == "trace.left_on"][0]
        self.assertEqual(issue.severity, "warning")
        self.assertEqual(issue.action.control, "trace")

    def test_journal_off(self):
        self.set("journalCapture", False)
        self.assertIn("journal.off", self.ids())

    def test_unknown_purchase_before_a_reload_is_critical_and_resolvable(self):
        self.lua.execute("""PriceBrokerForeverDB.buyOpen = { at = Mock.now - 600, itemID = 2589, name = "Linen Cloth",
            quantity = 10, unitPrice = 800, total = 8000, key = "k", since = 1 }""")
        issue = self.issues()[0]
        self.assertEqual((issue.id, issue.severity), ("purchase.unknown", "critical"))
        self.assertTrue(issue.before)
        self.assertIn("before a reload", issue.why)
        self.assertTrue(self.diag.CanResolve())
        calls = self.count_mutating_calls()
        ok, _ = self.lua.eval("function(d) return d.Resolve('failed') end")(self.diag)
        self.assertTrue(ok)
        self.assertIsNone(self.lua.globals().PriceBrokerForeverDB.buyOpen)
        self.assertEqual(calls(), 0)

    def test_in_flight_purchase_cannot_be_resolved(self):
        self.lua.execute("""PriceBrokerForeverDB.buyOpen = { at = Mock.now, name = "Linen Cloth", quantity = 1 }""")
        self.lua.eval("function(b) b.inflight = { state = 'buying' } end")(self.ns.Buy)
        self.assertEqual(self.issues()[0].id, "purchase.inflight")
        self.assertFalse(self.diag.CanResolve())
        self.assertFalse(self.lua.eval("function(d) return d.Resolve('bought') end")(self.diag)[0])

    def test_external_issues_are_mapped_and_degrade(self):
        self.assertNotIn("scanner", "".join(self.ids()))   # no Scanner API: nothing, no error
        self.lua.execute("""AuctionForeverScanner_API = { apiVersion = 2,
            Issues = function() return { { severity = "warning", text = "The last scan is incomplete", action = "scan" } } end }""")
        self.lua.eval("function(ns) ns.Sync = { Issues = function() return {"
                      " { id = 'pending', severity = 'error', what = 'Receipt mismatch', why = 'x',"
                      " affects = { 'evidence' }, action = 'Reload', checkedAt = 5 } } end } end")(self.ns)
        by = {i.id: i for i in self.issues()}
        self.assertEqual(by["sync.pending"].severity, "critical")
        self.assertEqual(by["sync.pending"].checkedAt, 5)
        self.assertEqual(by["scanner.1"].severity, "warning")
        self.assertEqual(by["scanner.1"].affects[1], "trading")

    def test_tsm_bridge_warns_only_when_tsm_is_loaded(self):
        self.assertNotIn("tsm.bridge", self.ids())
        self.lua.execute("TSM_API = {}")
        self.assertIn("tsm.bridge", self.ids())
        self.set("tsmPrices", False)
        self.assertNotIn("tsm.bridge", self.ids())

    def test_failing_check_is_reported_not_skipped(self):
        self.lua.eval("function(d) d.Register('boom', function() error('bad') end) end")(self.diag)
        issue = [i for i in self.issues() if i.id == "check.boom"][0]
        self.assertEqual(issue.severity, "unknown")
        self.assertIn("[?] Not available", self.diag.SeverityText("unknown"))
        self.assertIn("[X] Critical", self.diag.SeverityText("critical"))

    def test_issues_and_measurements_call_nothing_at_the_auction_house(self):
        self.open_ah()
        calls = self.count_mutating_calls()
        self.set("eventTrace", True)
        self.issues()
        self.diag.MeasureStorage()
        self.diag.MemoryKB()
        self.assertEqual(calls(), 0)


class StorageTest(ECase):
    def test_constant_estimate(self):
        n, truncated = self.lua.eval(
            "function(d) return d.CountConstants({ a = 'x', b = 'x', c = { 1, 2, 2 }, [3] = 'y' }) end")(self.diag)
        # strings a, b, c, x, y; numbers 1, 2, 3
        self.assertEqual((n, truncated), (8, False))

    def test_near_limit_is_reported(self):
        self.lua.eval("function(d) d.storage = { constants = 140000, at = 1 } end")(self.diag)
        issue = [i for i in self.issues() if i.id == "storage.constants"][0]
        self.assertEqual(issue.severity, "critical")

    def test_memory_unavailable_is_nil(self):
        self.lua.execute("UpdateAddOnMemoryUsage = nil; GetAddOnMemoryUsage = nil")
        self.assertIsNone(self.diag.MemoryKB())


class PostDryRunDurationTest(BrokerTestCase):
    """Found by 10G.2-F1: the Post dry run ignored the duration chosen for
    this post in the Sell tab; it now uses the same duration as Post."""

    select = test_price_broker.FlowTest.select

    def setUp(self):
        super().setUp()
        self.bag(0, 1, 2589, 20, name="Linen Cloth")
        self.lua.execute("Mock.commodity[2589] = true")
        self.open_ah()
        self.ui = self.ns.UI

    def test_dry_run_uses_the_per_post_duration(self):
        self.ui.tab.Click(self.ui.tab)
        self.select("Linen Cloth")
        self.ui.d.qty.SetText(self.ui.d.qty, "10")
        self.ui.durationOverride = 3
        plan = self.ns.Diag.PostPlan()
        self.assertEqual(plan.duration, 3)
        self.ui.d.postButton.Click(self.ui.d.postButton)
        self.assertEqual(self.mock.posts[1].duration, plan.duration)


if __name__ == "__main__":
    unittest.main()
