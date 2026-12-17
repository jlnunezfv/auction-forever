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
        # a choice of E's own (tabLabels may leave the registry: PR 136)
        self.assertTrue(self.set("waitAboveCheapest", False)[0])
        self.assertEqual(self.s.waitAboveCheapest, False)
        self.assertFalse(self.set("waitAboveCheapest", "nonsense")[0])
        self.assertEqual(self.s.waitAboveCheapest, False)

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
        self.slash("reset")                                   # only says what would change
        self.assertEqual(self.lua.globals().PriceBrokerForeverDB.settings.sellWithin, 24)
        self.assertIn("/pbf reset confirm", "\n".join(self.mock.printed.values()))
        self.slash("reset confirm")
        s = self.lua.globals().PriceBrokerForeverDB.settings
        self.assertEqual((s.sellWithin, s.priceMode, s.autoNext), (8, "smart", True))
        self.assertIsNone(self.lua.globals().PriceBrokerForeverDB.charSettings[self.ns.CharKey()])
        self.assertIn("this character's own", self.sui.ResetText())

    def test_plain_pbf_reset_changes_nothing(self):
        """PO decision 17-12 (review P1-B): /pbf reset only explains."""
        self.set("sellWithin", 24)
        self.set("autoNext", False)
        before = self.lua.execute(NoChangeGoldenTest.DUMP)
        self.slash("reset")
        self.assertEqual(self.lua.execute(NoChangeGoldenTest.DUMP), before)
        printed = "\n".join(self.mock.printed.values())
        self.assertIn("/pbf reset confirm", printed)
        self.assertIn("this character's own included", printed)

    def test_pbf_reset_confirm_is_refused_during_a_test_run(self):
        self.set("autoNext", False)
        self.lua.eval("function(tc) tc.Active = function() return { id = 'i:s:r1' } end end")(self.ns.TestCenter)
        self.slash("reset confirm")
        self.assertFalse(self.lua.globals().PriceBrokerForeverDB.settings.autoNext)
        self.assertIn("is running", "\n".join(self.mock.printed.values()))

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
        ok, why = self.lua.eval("function(d) return d.Resolve('failed') end")(self.diag)
        self.assertFalse(ok)                      # no snapshot: never resolved blind
        snap = self.diag.Snapshot()
        ok, _ = self.lua.eval("function(d, s) return d.Resolve('failed', s) end")(self.diag, snap)
        self.assertTrue(ok)
        self.assertIsNone(self.lua.globals().PriceBrokerForeverDB.buyOpen)
        self.assertEqual(calls(), 0)

    def test_in_flight_purchase_cannot_be_resolved(self):
        self.lua.execute("""PriceBrokerForeverDB.buyOpen = { at = Mock.now, name = "Linen Cloth", quantity = 1 }""")
        self.lua.eval("function(b) b.inflight = { state = 'buying' } end")(self.ns.Buy)
        self.assertEqual(self.issues()[0].id, "purchase.inflight")
        self.assertFalse(self.diag.CanResolve())
        snap = self.diag.Snapshot()
        self.assertFalse(self.lua.eval("function(d, s) return d.Resolve('bought', s) end")(self.diag, snap)[0])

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


class ResolveFlowTest(ECase):
    """PO E4: two steps, identity/quantity/cost/uncertainty shown, both
    consequences explained, "Not now" everywhere, revalidated at the final
    click, never inferred from bags, never automatic."""

    OPEN = """PriceBrokerForeverDB.buyOpen = { at = Mock.now - 600, itemID = 2589, name = "Linen Cloth",
        quantity = 10, unitPrice = 800, total = 8000, key = "k", since = 1, auctionID = 7 }"""

    def dialog(self):
        return self.ns.SettingsUI.Dialog

    def text(self):
        f = self.dialog().frame
        return f.title.text + "\n" + f.body.text

    def test_two_steps_then_resolved(self):
        self.lua.execute(self.OPEN)
        calls = self.count_mutating_calls()
        self.diag.ShowResolve()
        f = self.dialog().frame
        body = self.text()
        for needle in ("10 x Linen Cloth", "before", "If it arrived", "If it did not arrive", "Not now",
                       "does not know"):
            self.assertIn(needle, body)
        self.assertNotIn("bag", body.lower().replace("check your bags", ""))   # no bag-count inference
        self.assertEqual(f.confirm.text, "It arrived")
        self.assertEqual(f.other.text, "It did not arrive")
        self.assertEqual(f.cancel.text, "Not now")
        self.assertIsNotNone(self.lua.globals().PriceBrokerForeverDB.buyOpen)   # step 1 changes nothing
        f.other.Click(f.other)                                                   # -> step 2
        self.assertIn("failed", self.text())
        self.assertEqual(f.confirm.text, "Yes, it did not arrive")
        self.assertEqual(f.cancel.text, "Not now")
        self.assertIsNotNone(self.lua.globals().PriceBrokerForeverDB.buyOpen)
        f.confirm.Click(f.confirm)
        self.assertIsNone(self.lua.globals().PriceBrokerForeverDB.buyOpen)
        self.assertEqual(calls(), 0)

    def test_not_now_changes_nothing(self):
        self.lua.execute(self.OPEN)
        self.diag.ShowResolve()
        f = self.dialog().frame
        f.cancel.Click(f.cancel)
        self.assertIsNotNone(self.lua.globals().PriceBrokerForeverDB.buyOpen)
        self.diag.ShowResolve()
        f.confirm.Click(f.confirm)                 # step 2 of "It arrived"
        f.cancel.Click(f.cancel)                   # Not now
        self.assertIsNotNone(self.lua.globals().PriceBrokerForeverDB.buyOpen)

    def test_revalidated_at_the_final_click(self):
        self.lua.execute(self.OPEN)
        self.diag.ShowResolve()
        f = self.dialog().frame
        f.confirm.Click(f.confirm)                 # step 2 shown
        # meanwhile another purchase replaced it (or it was resolved by /pbf buy)
        self.lua.execute("PriceBrokerForeverDB.buyOpen.quantity = 3; PriceBrokerForeverDB.buyOpen.total = 2400")
        f.confirm.Click(f.confirm)
        self.assertIsNotNone(self.lua.globals().PriceBrokerForeverDB.buyOpen)
        self.assertIn("not the one you were shown", self.diag.lastControl)

    def test_answering_purchase_blocks_the_final_click(self):
        self.lua.execute(self.OPEN)
        self.diag.ShowResolve()
        f = self.dialog().frame
        f.confirm.Click(f.confirm)
        self.lua.eval("function(b) b.inflight = { state = 'buying' } end")(self.ns.Buy)
        f.confirm.Click(f.confirm)
        self.assertIsNotNone(self.lua.globals().PriceBrokerForeverDB.buyOpen)

    def test_nothing_to_resolve(self):
        ok = self.lua.eval("function(d) return (d.ShowResolve()) end")(self.diag)
        self.assertFalse(ok)


class DiagnosticsPageTest(ECase):
    def page(self):
        self.ns.AF.Show("diagnostics")
        self.assertIsNone(self.ns.AF.errors, self.ns.AF.lastError)
        return self.lua.globals().AuctionForeverFrame.pages["diagnostics"]

    def test_quiet_install_says_what_was_checked(self):
        p = self.page()
        self.assertIn("No problem found", p.summary.text)
        self.assertIn("by these checks", p.summary.text)
        self.assertIn("Addon memory", p.status.text)          # "not available", never OK
        self.assertIn("Not available", p.status.text)

    def test_issue_block_has_why_affects_action_and_check(self):
        self.lua.execute("PriceBrokerForeverDB.buyOpen = { at = Mock.now - 60, name = 'Linen Cloth', quantity = 2,"
                         " total = 10, key = 'k' }")
        p = self.page()
        b = p.blocks[1]
        for needle in ("[X] Critical", "Why it matters:", "Affects: trading, evidence", "What to do:", "Checked"):
            self.assertIn(needle, b.text.text)
        self.assertTrue(b.control.shown)
        self.assertEqual(b.control.text, "Resolve...")
        self.assertIn("changes behaviour", b.tag.text)
        b.details.Click(b.details)
        self.assertTrue(p.blocks[1].extra.shown)
        self.assertIn("Last purchase steps", p.blocks[1].extra.text)

    def test_trace_control_uses_the_settings_confirmation(self):
        p = self.page()
        p.traceButton.Click(p.traceButton)
        self.assertFalse(self.ns.Diag.On())                   # confirmation first
        f = self.ns.SettingsUI.Dialog.frame
        self.assertEqual(f.confirm.text, "Turn on the event trace")
        f.confirm.Click(f.confirm)
        self.assertTrue(self.ns.Diag.On())
        p.traceButton.Click(p.traceButton)                    # off: no confirmation without a test
        self.assertFalse(self.ns.Diag.On())

    def test_read_only_tools_change_nothing(self):
        p = self.page()
        calls = self.count_mutating_calls()
        for b in (p.postButton, p.buyButton, p.check, p.eventsButton):
            b.Click(b)
        self.assertIn("Event trace", p.toolOut.text)
        self.assertEqual(calls(), 0)

    def test_copy_report_has_no_names_or_gold(self):
        self.lua.execute("PriceBrokerForeverDB.buyOpen = { at = Mock.now - 60, name = 'Linen Cloth', quantity = 2,"
                         " total = 123456, key = 'k' }")
        p = self.page()
        p.copy.Click(p.copy)
        report = p.report
        self.assertIn("purchase.unknown", report)
        self.assertNotIn("Linen", report)
        self.assertNotIn("12g", report)
        realm = self.lua.eval("GetRealmName and GetRealmName() or 'NO_REALM_FN'")
        if realm and realm != "NO_REALM_FN":
            self.assertNotIn(realm, report)
        self.assertNotIn("|c", report)


class NoChangeGoldenTest(ECase):
    """Opening both pages, switching levels, filtering, the read-only tools
    and Copy report leave the saved data byte-identical and call nothing that
    posts, buys, bids or cancels (report 34 §6)."""

    DUMP = """local function dump(v, seen)
        if type(v) ~= "table" then return type(v) .. ":" .. tostring(v) end
        local keys = {}
        for k in pairs(v) do keys[#keys + 1] = k end
        table.sort(keys, function(a, b) return tostring(a) < tostring(b) end)
        local out = {}
        for _, k in ipairs(keys) do out[#out + 1] = tostring(k) .. "=" .. dump(v[k]) end
        return "{" .. table.concat(out, ",") .. "}"
    end
    return dump(PriceBrokerForeverDB)"""

    def test_pages_change_no_saved_state(self):
        before = self.lua.execute(self.DUMP)
        calls = self.count_mutating_calls()
        self.ns.AF.Show("settings")
        s = self.lua.globals().AuctionForeverFrame.pages["settings"]
        for b in (s.advancedButton, s.changedButton, s.changedButton, s.basicButton):
            b.Click(b)
        self.ns.AF.Show("diagnostics")
        d = self.lua.globals().AuctionForeverFrame.pages["diagnostics"]
        for b in (d.check, d.postButton, d.eventsButton, d.buyButton, d.copy):
            b.Click(b)
        self.lua.globals().AuctionForeverFrame.Hide(self.lua.globals().AuctionForeverFrame)
        self.assertIsNone(self.ns.AF.errors, self.ns.AF.lastError)
        self.assertEqual(self.lua.execute(self.DUMP), before)
        self.assertEqual(calls(), 0)


class TestDependencyTest(ECase):
    """PO E4/Reset: respect active test dependencies."""

    def fake_run(self, trace):
        self.lua.eval("function(tc, t) tc.Active = function() return { id = 'i:s:r1', test = 'TC-01', trace = t } end end")(
            self.ns.TestCenter, trace)

    def test_trace_off_asks_only_when_the_running_test_turned_it_on(self):
        by = self.reg.byKey
        self.fake_run("")
        self.assertIsNone(self.sui.Confirmation(by.eventTrace, False))
        self.fake_run("set")
        spec = self.sui.Confirmation(by.eventTrace, False)
        self.assertIn("i:s:r1", spec.what)
        self.assertIn("managed by a test", list(self.sui.Tags(by.eventTrace).values()))

    def test_reset_is_refused_during_a_test_run(self):
        changed = not self.s.autoNext
        self.set("autoNext", changed)
        self.fake_run("")
        self.assertIsNotNone(self.sui.ResetBlocked())
        self.ns.AF.Show("settings")
        page = self.lua.globals().AuctionForeverFrame.pages["settings"]
        page.reset.Click(page.reset)
        self.assertIn("is running", page.status.text)
        self.assertFalse(self.ns.SettingsUI.Dialog.IsShown())
        self.assertEqual(self.s.autoNext, changed)          # nothing reset under the test


class BuyOpenIdTest(ECase):
    """With F2's ns.Buy.OpenId (PR 128) the snapshot's id is passed to
    ns.Buy.Resolve(outcome, expectedId); without it, the one-argument call."""

    def test_open_id_is_passed_when_buy_offers_it(self):
        self.lua.execute(ResolveFlowTest.OPEN)
        self.lua.eval("""function(b)
            b.OpenId = function(o) return "seq7|" .. tostring(o.quantity) end
            local real = b.Resolve
            b.Resolve = function(outcome, expected) Mock.expected = expected; return real(outcome) end
        end""")(self.ns.Buy)
        snap = self.diag.Snapshot()
        ok = self.lua.eval("function(d, s) return (d.Resolve('bought', s)) end")(self.diag, snap)
        self.assertTrue(ok)
        self.assertEqual(self.lua.globals().Mock.expected, "seq7|10")

    def test_without_open_id_the_old_call_is_used(self):
        self.lua.execute(ResolveFlowTest.OPEN)
        self.lua.eval("function(b) b.OpenId = nil end")(self.ns.Buy)      # an older Buy.lua
        snap = self.diag.Snapshot()
        self.assertIsNone(snap.openId)
        ok = self.lua.eval("function(d, s) return (d.Resolve('failed', s)) end")(self.diag, snap)
        self.assertTrue(ok)


class SafeReloadTest(ECase):
    """Review P1-A: E's reload buttons go through the shared reload check."""

    def setUp(self):
        super().setUp()
        self.lua.execute("Mock.reloaded = nil; ReloadUI = function() Mock.reloaded = true end")

    def reloaded(self):
        return bool(self.lua.globals().Mock.reloaded)

    def diag_reload(self):
        self.ns.AF.Show("diagnostics")
        p = self.lua.globals().AuctionForeverFrame.pages["diagnostics"]
        p.reloadButton.Click(p.reloadButton)
        return p

    def settings_reload(self):
        self.ns.AF.Show("settings")
        p = self.lua.globals().AuctionForeverFrame.pages["settings"]
        p.reload.Click(p.reload)
        return p

    def assert_refused(self, needle):
        p = self.diag_reload()
        self.assertFalse(self.reloaded())
        self.assertIn("Not now:", p.controlNote.text)
        self.assertIn(needle, p.controlNote.text)
        s = self.settings_reload()
        self.assertFalse(self.reloaded())
        self.assertIn("Not now:", s.status.text)
        self.assertIn(needle, s.status.text)

    def test_quiet_reload_goes_through(self):
        self.diag_reload()
        self.assertTrue(self.reloaded())
        self.lua.execute("Mock.reloaded = nil")
        self.settings_reload()
        self.assertTrue(self.reloaded())

    def test_purchase_in_flight_refuses(self):
        self.lua.eval("function(b) b.inflight = { state = 'buying' } end")(self.ns.Buy)
        self.assert_refused("purchase was sent")

    def test_post_pending_refuses(self):
        self.ns.Post.pending = self.lua.table_from({"at": 1})
        self.assert_refused("post is waiting")

    def test_forbidden_test_step_refuses(self):
        self.lua.eval("""function(tc) tc.CanSave = function()
            return false, "this step does not allow a reload" end end""")(self.ns.TestCenter)
        self.assert_refused("does not allow a reload")

    def test_guard_of_another_addon_refuses_and_fails_closed(self):
        self.lua.execute('AuctionForever_AddReloadGuard("scanner", function() return false, "a scan is running" end)')
        self.assert_refused("a scan is running")

    def test_erroring_guard_refuses(self):
        self.lua.execute('AuctionForever_AddReloadGuard("broken", function() error("boom") end)')
        self.assert_refused("could not be checked")


class ReviewP2Test(ECase):
    def page(self):
        self.ns.AF.Show("settings")
        return self.lua.globals().AuctionForeverFrame.pages["settings"]

    def test_reset_text_has_no_double_space_and_counts_shown_settings(self):
        text = self.sui.ResetText("all")
        self.assertNotIn("  ", text)
        n = int(text.split()[1])
        internal = [k for k in self.sui.ResetKeys("all").values() if self.sui.INTERNAL[k]]
        self.assertEqual(n, len(self.sui.ResetKeys("all")) - len(internal))
        self.assertIn("Basic setting(s)", self.sui.ResetText("basic"))

    def test_hidden_keys_are_not_counted_as_changed(self):
        self.lua.execute("PriceBrokerForeverDB.settings.collapsed = not PriceBrokerForeverDB.settings.collapsed")
        p = self.page()
        self.assertTrue(p.summary.text.startswith("0 setting(s)"), p.summary.text)

    def test_unreadable_values_say_so(self):
        reg = self.reg
        self.lua.eval("""function(reg)
            local d = reg.byKey.maxRaisePercent
            d.get = function() error("broken") end
            local t = reg.byKey.autoNext
            t.get = function() error("broken") end
        end""")(reg)
        p = self.page()
        p.advancedButton.Click(p.advancedButton)
        row = p.rowByKey.maxRaisePercent
        self.assertEqual(row.edit.text, "Unavailable")
        p.basicButton.Click(p.basicButton)
        before = self.s.autoNext
        row = p.rowByKey.autoNext
        row.button.Click(row.button)
        self.assertIn("could not be read", p.status.text)
        self.assertNotIn("On or Off", p.status.text)
        self.assertEqual(self.s.autoNext, before)
