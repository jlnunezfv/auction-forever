"""10G.2-F3 Scanner UX: status model, sync labels, API v2 and the window.

Run from the repository root:  python -m unittest discover -s addon/tests
"""

import unittest

import test_addon
from test_addon import AddonTestCase


class ScannerUxTest(AddonTestCase):
    # helpers (shared with test_addon, without running its tests twice) -----

    set_auctions = test_addon.AddonTest.set_auctions
    open_ah = test_addon.AddonTest.open_ah
    tick = test_addon.AddonTest.tick
    run_scan = test_addon.AddonTest.run_scan

    def model(self):
        return self.ns.Status.Model(self.ns.Status)

    def api(self):
        return self.lua.globals().AuctionForeverScanner_API

    def start(self, count=50, missing_every=0):
        self.set_auctions(count, missing_every)
        self.open_ah()
        self.assertTrue(self.ns.Scanner.Start(self.ns.Scanner, False))

    def after_reload(self):
        """What a /reload leaves: the file on disk, no session state."""
        self.lua.eval("function(ns) ns.sessionScans = {}; ns.unsentMail = 0; ns.lastResult = nil end")(self.ns)

    def set_note(self, scans, format_version=1, written_at=1767230000):
        ids = ", ".join(f'"{s}"' for s in scans)
        self.lua.execute(
            f"AuctionForeverScanner_Imported = {{ formatVersion = {format_version}, "
            f"writtenAt = {written_at}, prune = true, scans = {{ {ids} }}, mails = {{}} }}"
        )

    def scan_id(self, index=1):
        return self.db().scans[index].id

    # states ----------------------------------------------------------------

    def test_ready_offers_only_the_scan(self):
        self.open_ah()
        m = self.model()
        self.assertEqual((m.state, m.kind, m.word), ("ready", "ok", "Ready"))
        self.assertEqual((m.action.id, m.action.label, m.action.enabled), ("scan", "Scan all auctions", True))
        self.assertIsNone(m.secondary)  # S1: no Send to the app with nothing waiting
        self.assertIn("No full scan saved yet", m.detail)

    def test_closed_auction_house_disables_the_scan(self):
        m = self.model()
        self.assertEqual(m.state, "ready")
        self.assertFalse(m.action.enabled)
        self.assertIn("open the auction house", m.text)

    def test_waiting_for_the_server(self):
        self.start()
        m = self.model()
        self.assertEqual((m.state, m.kind, m.word), ("waiting", "pending", "Asking the server"))
        self.assertIn("asked 1 time", m.text)
        self.assertIsNone(m.progress)
        self.assertIsNone(m.action)
        self.assertIn("closing it now loses this scan", m.detail)

    def test_reading_shows_progress_and_estimate(self):
        self.start(count=400)
        self.tick(1)
        self.lua.execute('Mock.FireEvent("REPLICATE_ITEM_LIST_UPDATE")')
        for _ in range(40):
            self.tick(1)
            if self.ns.Scanner.state == "reading" and self.ns.Scanner.nextIndex > 20:
                break
        m = self.model()
        self.assertEqual(m.state, "reading")
        self.assertTrue(0 < m.progress < 1)
        self.assertTrue(m.word.startswith("Scanning "))
        self.assertIn("of 400 auctions read", m.text)
        self.assertIn("left (estimate)", m.detail)
        self.assertIsNone(m.action)

    def test_complete_scan_waits_in_game_memory(self):
        self.run_scan(count=7)
        m = self.model()
        self.assertEqual((m.state, m.kind, m.word), ("unsaved", "warning", "Not sent"))
        self.assertIn("complete, 7 auctions", m.text)
        self.assertIn("In game memory - not saved yet", m.detail)
        self.assertEqual((m.action.id, m.action.label), ("send", "Send to the app"))
        # S2: during the cooldown the scan button is disabled, with its reason.
        self.assertEqual(m.secondary.id, "scan")
        self.assertFalse(m.secondary.enabled)
        self.assertTrue(m.secondary.label.startswith("Scan in "))

    def test_scan_with_gaps_is_never_shown_complete(self):
        self.run_scan(count=20, missing_every=5)
        scan = self.db().scans[1]
        self.assertGreater(scan.missingInfoCount, 0)
        m = self.model()
        self.assertEqual((m.state, m.kind, m.word), ("gaps", "warning", "Complete with gaps"))
        self.assertIn("saved without item data", m.detail)
        kind, word = self.ns.Status.Result(self.ns.Status, scan)
        self.assertEqual(kind, "warning")
        self.assertTrue(word.startswith("Gaps"))

    def test_scan_stopped_by_closing_the_auction_house(self):
        self.start(count=400)
        self.tick(1)
        self.lua.execute('Mock.FireEvent("REPLICATE_ITEM_LIST_UPDATE")')
        for _ in range(40):
            self.tick(1)
            if self.ns.Scanner.state == "reading" and self.ns.Scanner.nextIndex > 20:
                break
        self.lua.execute('Mock.FireEvent("AUCTION_HOUSE_CLOSED")')
        m = self.model()
        self.assertEqual((m.state, m.kind), ("stopped", "error"))
        self.assertRegex(m.word, r"^Stopped at \d+ %$")
        self.assertIn("Nothing saved (Nothing to import)", m.detail)
        self.assertIn("No scan listed here is confirmed imported by the app", m.detail)
        # The data had arrived: the server's 15 minutes are already spent.
        self.assertIn("the next one in about", m.detail)
        self.assertEqual(self.ns.Status.Sync(self.ns.Status, self.db().scans[1]), "none")

    def test_failed_scan_offers_try_again(self):
        self.start()
        self.tick(61, times=17)
        self.assertEqual(self.db().scans[1].status, "failed")
        m = self.model()
        self.assertEqual((m.state, m.kind, m.word), ("failed", "error", "Failed"))
        self.assertEqual((m.action.label, m.action.enabled), ("Try again", True))
        self.assertIn("Nothing saved", m.detail)

    def test_new_scan_replaces_the_failure_line(self):
        self.start()
        self.tick(61, times=17)
        self.assertEqual(self.model().state, "failed")
        self.assertTrue(self.ns.Scanner.Start(self.ns.Scanner, False))
        self.assertEqual(self.model().state, "waiting")

    def test_mail_results_waiting_alone(self):
        self.open_ah()
        self.lua.eval("function(ns) ns.unsentMail = 2 end")(self.ns)
        m = self.model()
        self.assertEqual(m.state, "unsaved")
        self.assertEqual(m.text, "2 mail results in game memory")
        self.assertEqual(m.action.id, "send")

    def test_another_addons_scan_can_be_saved(self):
        self.open_ah()
        self.set_auctions(30)  # another addon's full scan arrives
        self.lua.execute('Mock.FireEvent("REPLICATE_ITEM_LIST_UPDATE")')
        m = self.model()
        self.assertEqual((m.state, m.word), ("reuse", "Save it"))
        self.assertEqual((m.action.label, m.action.enabled), ("Save this scan", True))
        self.assertIn("30 auctions", m.text)

    def test_cooldown_after_a_reload(self):
        self.run_scan(count=5)
        self.after_reload()
        m = self.model()
        self.assertEqual((m.state, m.kind, m.word), ("cooldown", "pending", "Wait"))
        self.assertIn("next full scan in about", m.text)
        self.assertFalse(m.action.enabled)
        self.assertIn("received by this addon", m.detail)
        self.assertIn("Import status unknown", m.detail)

    # sync with the app --------------------------------------------------------

    def test_sync_states_follow_the_apps_note(self):
        status = self.ns.Status
        self.run_scan(count=5)
        scan = self.db().scans[1]
        self.assertEqual(status.Sync(status, scan), "memory")
        self.after_reload()
        self.assertEqual(status.Sync(status, scan), "unknown")  # no note yet
        self.set_note([])
        self.assertEqual(status.Sync(status, scan), "saved")
        self.set_note([scan.id])
        state, written = status.Sync(status, scan)
        self.assertEqual((state, written), ("imported", 1767230000))
        text, _ = status.SyncText(status, scan)
        self.assertIn("Imported by the app (app note", text)
        self.assertIn("as of the last reload", text)
        self.set_note([scan.id], format_version=2)
        self.assertEqual(status.Sync(status, scan), "unknown")  # newer app note

    def test_freed_scans_stay_imported_and_old_ones_unknown(self):
        status = self.ns.Status
        self.run_scan(count=5)
        self.after_reload()
        self.set_note([])
        scan = self.db().scans[1]
        scan.rowsImported = True
        self.assertEqual(status.Sync(status, scan)[0], "imported")
        scan.rowsImported = None
        scan.finishedAt = scan.finishedAt - 31 * 86400
        self.assertEqual(status.Sync(status, scan), "unknown")

    def test_api_sync_state(self):
        self.run_scan(count=5)
        state, label, _ = self.api().SyncState(self.scan_id())
        self.assertEqual((state, label), ("memory", "In game memory - not saved yet"))
        state, label, _ = self.api().SyncState("no-such-scan")
        self.assertEqual(state, "unknown")

    # API v2 ------------------------------------------------------------------

    def test_strip_line_matches_the_window(self):
        api = self.api()
        self.assertEqual(api.apiVersion, 2)
        self.run_scan(count=7)
        line = api.StripLine()
        self.assertEqual((line.state, line.kind, line.mark), ("unsaved", "warning", "!"))
        self.assertTrue(line.text.startswith("Not sent · full scan"))
        self.assertNotIn("|c", line.text)
        self.assertEqual(line.action.id, "send")
        frame = self.lua.globals().AuctionForeverScannerFrame
        self.ns.UI.Refresh(self.ns.UI)
        self.assertIn("[!] Not sent", frame.status.text)
        self.assertIn(line.text.split(" · ", 1)[1], frame.status.text)

    def test_run_actions(self):
        api = self.api()
        self.set_auctions(5)
        self.open_ah()
        ok, _ = api.Run("scan")
        self.assertTrue(ok)
        self.assertEqual(self.mock.replicateCalls, 1)
        ok, message = api.Run("send")  # refused while the scan runs
        self.assertFalse(ok)
        self.assertIn("Wait until the scan finishes", message)
        self.assertFalse(self.mock.reloaded)
        ok, _ = api.Run("nope")
        self.assertFalse(ok)

    def test_settings_only_two_are_editable(self):
        api = self.api()
        settings = api.GetSettings()
        keys = [settings[i].key for i in range(1, len(settings) + 1)]
        self.assertEqual(keys, ["houseOverride", "keepFullScans", "cooldownSeconds", "retrySeconds",
                                "maxWaitSeconds", "reuseSeconds", "keepHistory"])
        self.assertEqual(settings[2].default, 3)
        self.assertEqual(api.SetSetting("houseOverride", "neutral"), True)
        self.assertEqual(self.db().settings.houseOverride, "Blackwater")
        ok, why = api.SetSetting("houseOverride", "Moon")
        self.assertFalse(ok)
        self.assertIn("Not a choice", why)
        ok, why = api.SetSetting("keepFullScans", 4)
        self.assertFalse(ok)
        self.assertIn("1 to 3", why)
        self.assertTrue(api.SetSetting("keepFullScans", 2))
        ok, why = api.SetSetting("cooldownSeconds", 60)
        self.assertFalse(ok)
        self.assertEqual(self.db().settings.cooldownSeconds, 900)

    def test_issues_have_severity_action_and_time(self):
        self.run_scan(count=5)
        self.api().SetSetting("houseOverride", "Horde")
        issues = self.api().Issues()
        rows = [issues[i] for i in range(1, len(issues) + 1)]
        unsaved = [r for r in rows if r.action == "send"]
        self.assertEqual(len(unsaved), 1)
        self.assertEqual(unsaved[0].severity, "warning")
        self.assertIsNotNone(unsaved[0].checkedAt)
        self.assertTrue(any("set by you to Horde" in r.text for r in rows))

    def test_diag_lines_through_the_api(self):
        self.run_scan(count=5)
        lines = self.api().DiagLines()
        text = "\n".join(lines[i] for i in range(1, len(lines) + 1))
        self.assertIn("Last scan and the app: In game memory - not saved yet.", text)
        self.assertEqual(self.mock.replicateCalls, 1)

    def test_afs_house_command(self):
        self.lua.execute('SlashCmdList.AUCTIONFOREVERSCANNER("house neutral")')
        self.assertEqual(self.db().settings.houseOverride, "Blackwater")
        self.lua.execute('SlashCmdList.AUCTIONFOREVERSCANNER("house auto")')
        self.assertEqual(self.db().settings.houseOverride, "auto")

    # window ------------------------------------------------------------------

    def test_window_is_compact_by_default_and_remembers_expanded(self):
        self.open_ah()
        frame = self.ns.UI.Frame(self.ns.UI)
        self.assertTrue(frame.shown)
        self.assertFalse(frame.more.shown)
        self.assertIsNone(self.db().ui.expanded)
        self.lua.eval("function(f) f.expand.scripts.OnClick(f.expand) end")(frame)
        self.assertTrue(frame.more.shown)
        self.assertTrue(self.db().ui.expanded)
        self.assertEqual(frame.expand.text, "-")

    def test_window_scan_button_disabled_during_cooldown(self):
        self.run_scan(count=5)
        self.after_reload()
        frame = self.ns.UI.Frame(self.ns.UI)
        self.ns.UI.Refresh(self.ns.UI)
        self.assertFalse(frame.primary.enabled)
        self.assertTrue(frame.primary.text.startswith("Scan in "))
        self.assertEqual(frame.actionHint.text, "/afs scan force: ask anyway")
        self.assertFalse(frame.secondary.shown)

    def test_window_house_chip_warns_when_set_by_hand(self):
        self.open_ah()
        frame = self.ns.UI.Frame(self.ns.UI)
        self.assertNotIn("[!]", frame.house.text)
        self.api().SetSetting("houseOverride", "Horde")
        self.assertIn("[!] Horde · set by you", frame.house.text)

    def test_copy_report_lists_the_diagnostics(self):
        self.run_scan(count=5)
        self.ns.UI.Show(self.ns.UI, True)
        frame = self.ns.UI.Frame(self.ns.UI)
        self.lua.eval("function(f) f.copy.scripts.OnClick(f.copy) end")(frame)
        self.assertTrue(frame.copyBox.shown)

    # review findings P1-113 / P1-114 ------------------------------------------

    def next_scan(self, count):
        """Lets the server limit pass, then runs another full scan."""
        self.tick(901)
        self.run_scan(count=count)

    def test_p1_113_last_scan_is_not_called_the_apps_scan(self):
        status = self.ns.Status
        self.run_scan(count=5)
        first = self.scan_id()
        self.after_reload()
        self.set_note([first])
        self.next_scan(6)
        self.after_reload()  # the app has not imported the second scan yet
        self.tick(901)
        m = self.model()
        self.assertEqual(m.state, "ready")
        self.assertIn("6 auctions. In game: saved on disk with every auction. App: Saved - waiting for the app", m.detail)
        self.assertIn("The newest scan the app confirmed importing is", m.detail)
        self.assertNotIn("keeps using", m.detail)
        self.assertEqual(status.LastImported(status).id, first)
        self.assertEqual(status.LastComplete(status).id, self.scan_id(1))

    def test_p1_113_no_import_confirmed_says_so(self):
        self.run_scan(count=5)
        self.after_reload()
        self.tick(901)
        m = self.model()
        self.assertIn("App: Import status unknown", m.detail)
        self.assertIn("No scan listed here is confirmed imported by the app", m.detail)

    def test_p1_113_gaps_stay_marked_after_the_session(self):
        self.run_scan(count=20, missing_every=5)
        self.after_reload()
        self.tick(901)
        self.assertIn("with gaps (0 unreadable, 4 without item data)", self.model().detail)

    def test_p1_114_failure_keeps_pending_scan_and_send(self):
        self.run_scan(count=5)
        self.tick(901)
        self.assertTrue(self.ns.Scanner.Start(self.ns.Scanner, False))
        self.tick(61, times=17)
        m = self.model()
        self.assertEqual(m.state, "failed")
        self.assertIn("Still in game memory, not saved yet: 1 scan and 0 mail results.", m.detail)
        self.assertEqual(m.secondary.id, "send")
        frame = self.ns.UI.Frame(self.ns.UI)
        self.ns.UI.Refresh(self.ns.UI)
        self.assertEqual(frame.secondary.text, "Send to the app")

    def test_p1_114_rows_dropped_before_saving_are_reported_not_counted(self):
        self.db().settings.keepFullScans = 1
        self.run_scan(count=5)
        first = self.scan_id()
        self.next_scan(6)
        status = self.ns.Status
        self.assertEqual(status.Unsaved(status)[0], 1)  # only the scan still held
        self.assertEqual(status.Sync(status, self.db().scans[2]), "dropped")
        self.assertEqual(self.ns.droppedUnconfirmed[1].id, first)
        self.assertTrue(self.ns.droppedUnconfirmed[1].neverSaved)
        printed = "\n".join(self.mock.printed[i] for i in range(1, len(self.mock.printed) + 1))
        self.assertIn("dropped before the app confirmed importing them", printed)
        issues = self.api().Issues()
        texts = [issues[i].text for i in range(1, len(issues) + 1)]
        self.assertTrue(any("without ever being written to disk" in t for t in texts))
        self.assertIn("Rows dropped", self.api().SyncState(first)[1])

    def test_p1_114_imported_rows_dropped_are_not_lost(self):
        self.db().settings.keepFullScans = 1
        self.run_scan(count=5)
        first = self.scan_id()
        self.after_reload()
        self.lua.execute(f'AuctionForeverScanner_Imported = {{ formatVersion = 1, writtenAt = 1, prune = false, scans = {{ "{first}" }}, mails = {{}} }}')
        self.next_scan(6)
        self.assertEqual(len(list(self.ns.droppedUnconfirmed.values())), 0)
        self.assertEqual(self.ns.Status.Sync(self.ns.Status, self.db().scans[2])[0], "imported")

    def test_p1_114_lowering_the_limit_cannot_drop_unconfirmed_rows(self):
        api = self.api()
        self.run_scan(count=5)
        self.next_scan(6)
        self.after_reload()
        ok, why = api.SetSetting("keepFullScans", 2)
        self.assertFalse(ok)
        self.assertIn("not confirmed imported by the app yet", why)
        self.assertEqual(self.db().settings.keepFullScans, 3)
        self.set_note([self.scan_id(1), self.scan_id(2)])
        self.assertTrue(api.SetSetting("keepFullScans", 2))
        self.assertTrue(api.SetSetting("keepFullScans", 3))  # raising is always allowed

    def test_reload_respects_another_addons_check(self):
        self.lua.execute('AuctionForever_ReloadCheck = function() return false, "a test step does not allow a reload" end')
        ok, why = self.api().SendToApp()
        self.assertFalse(ok)
        self.assertIn("a test step does not allow a reload", why)
        self.assertFalse(self.mock.reloaded)
        self.lua.execute('AuctionForever_ReloadCheck = function() return true end')
        self.assertTrue(self.api().SendToApp())
        self.assertTrue(self.mock.reloaded)

    def test_b1_reload_check_that_fails_refuses(self):
        for body in ('error("boom")', 'return nil'):
            self.lua.execute(f'AuctionForever_ReloadCheck = function() {body} end')
            ok, why = self.api().SendToApp()
            self.assertFalse(ok)
            self.assertEqual(why, "Not now: the reload check failed.")
            self.assertFalse(self.mock.reloaded)
        self.lua.execute('AuctionForever_ReloadCheck = nil')  # no check: scan guard only
        self.assertTrue(self.api().SendToApp())

    def test_b2_old_dropped_scan_is_unknown_not_lost(self):
        status = self.ns.Status
        self.run_scan(count=5)
        self.after_reload()
        scan = self.db().scans[1]
        scan.auctionChunks = None
        scan.rowsDropped = True
        self.assertEqual(status.Sync(status, scan), "dropped")
        scan.finishedAt = scan.finishedAt - 31 * 86400
        self.assertEqual(status.Sync(status, scan), "unknown")
        self.set_note([])
        self.assertEqual(status.Sync(status, scan), "unknown")

    def test_b3_dropped_scan_is_named_in_window_and_details(self):
        self.db().settings.keepFullScans = 1
        self.run_scan(count=5)
        started = self.db().scans[1].startedAt
        self.next_scan(6)
        m = self.model()
        self.assertIn("[!] The rows of the scan of", m.detail)
        self.assertIn("were dropped before the app confirmed them", m.detail)
        lines = self.api().DiagLines()
        text = "\n".join(lines[i] for i in range(1, len(lines) + 1))
        self.assertIn(f"Rows dropped before the app confirmed them: scans started date({started})", text)

    def test_active_scan_guard_joins_price_brokers_check(self):
        self.lua.execute("""
            Mock.guards = {}
            AuctionForever_AddReloadGuard = function(name, fn) Mock.guards[name] = fn; return true end
            Mock.FireEvent("PLAYER_LOGIN")""")
        guard = self.lua.eval('Mock.guards["Auction Forever Scanner"]')
        self.assertTrue(guard())
        self.start()
        ok, why = guard()
        self.assertFalse(ok)
        self.assertIn("a full scan is running", why)
        self.lua.execute('Mock.FireEvent("PLAYER_LOGIN")')  # registers once
        self.assertTrue(self.ns.reloadGuardAdded)

    # nothing else changes ------------------------------------------------------

    def test_saved_file_keeps_its_fields(self):
        """Golden check: the scan record and the file's top level are as before
        (only the window preference table `ui` is new)."""
        self.run_scan(count=5)
        db = self.db()
        top = sorted(k for k in db.keys())
        self.assertEqual(top, ["formatVersion", "lastReplicateAt", "lastReplicateBy", "lastRequestAt",
                               "mailResults", "rowFormat", "scans", "settings", "ui"])
        scan = db.scans[1]
        self.assertEqual(sorted(k for k in scan.keys()), sorted([
            "id", "status", "addonVersion", "region", "realm", "character", "playerFaction", "house",
            "houseSource", "startedAt", "dataSource", "auctionCount", "missingInfoCount",
            "finishedAt", "expected", "holes", "auctionChunks"]))
        self.assertEqual(sorted(k for k in db.settings.keys()),
                         ["cooldownSeconds", "houseOverride", "keepFullScans", "keepHistory",
                          "maxWaitSeconds", "retrySeconds", "reuseSeconds"])


if __name__ == "__main__":
    unittest.main()
