"""10G.2-D: Price Broker's Sync & health section (SyncUI.lua). Needs lupa.

The `sync` field the game reads is written by the app's own code
(downloader/auction_forever/synchealth.py, sync_lua), so both sides are
tested against the same format. The section only reads: no test here may see
a record leave the buffer because of `sync` (only the receipt removes one).
"""

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "downloader"))

from auction_forever import synchealth, testcenter  # noqa: E402
from test_test_center import TestCenterCase  # noqa: E402

GEN = 1767225600 - 7200   # generatedAt of test_price_broker.APP_DATA


def sync_lua(installs=None, gen=GEN, addon_min="2.11.0", tc_layout=2, receipt=2, scanner=None,
             journal=None, v=1, data_old=24.0):
    s = {"v": v, "gen": gen, "app": "2.0.999",
         "compat": {"addonMin": addon_min, "tcLayout": tc_layout, "receipt": receipt},
         "limits": {"dataOldHours": data_old, "bufferWarn": 0.75},
         "installs": installs or {}, "scanner": scanner or {}, "journal": journal or {}}
    return ("AF_S = {\n" + "\n".join(synchealth.sync_lua(s)) + "\n}\n"
            "PriceBrokerForever_AppData.sync = AF_S.sync")


class SyncCase(TestCenterCase):
    plan = ("TC-01", "TC-02")

    def setUp(self):
        super().setUp()
        self.sync = self.ns.Sync
        if not getattr(self, "first_session", None):
            self.first_session = self.tc.session

    def issues(self):
        out = {}
        lst = self.sync.Issues()
        for i in range(1, len(lst) + 1):
            out[lst[i].id] = lst[i]
        return out

    def records(self):
        r = self.sync.Records()
        return {k: r[k] for k in ("memory", "waiting", "imported_not_acked", "missing", "total")}

    def make_run(self):
        self.open_ah()
        run = self.start("TC-01")
        self.tc.StepDone(run)
        return run

    def tev_count(self):
        return len(self.lua.globals().PriceBrokerForeverDB.tc.tev)


class NoSyncFieldTest(SyncCase):
    def test_an_older_app_is_unknown_not_ok(self):
        self.assertEqual(self.sync.data.state, "absent")
        self.assertIn("sync_absent", self.issues())
        self.assertEqual(self.issues()["sync_absent"].severity, "info")
        self.assertEqual(self.sync.Summary().state, "unknown")

    def test_issue_shape_for_diagnostics(self):
        i = self.issues()["sync_absent"]
        for k in ("id", "severity", "what", "why", "action", "checkedAt"):
            self.assertIsNotNone(i[k], k)
        self.assertEqual(i.affects[1], "testing")

    def test_section_overview_and_slash(self):
        self.ns.AF.Show("sync")
        self.assertEqual(self.ns.AF.current, "sync")
        text = "\n".join(self.sync.Lines().values())
        self.assertIn("not real time", text)
        self.assertIn("The seven stages", text)
        self.assertIn("Where your records are", text)
        overview = "\n".join(self.ns.AF.OverviewLines().values())
        self.assertIn("Sync & health", overview)
        self.ns.AF.Show("overview")
        self.lua.execute('SlashCmdList.AUCTIONFOREVERWINDOW("sync")')
        self.assertEqual(self.ns.AF.current, "sync")
        self.lua.execute('SlashCmdList.AUCTIONFOREVERWINDOW("tests")')   # the others still work
        self.assertEqual(self.ns.AF.current, "tests")


class ReadTest(SyncCase):
    def test_app_written_field_is_read(self):
        self.app_extra = self.app_extra + "\n" + sync_lua(
            {"i1": {"importedAt": GEN - 60, "fileAt": GEN - 120, "fileSha": "ab", "seen": {"s-1": 4},
                    "runs": {"i1:s-1:r1": "3:ok", "i1:s-1:r2": "1:p2"}}},
            scanner={"Horde": {"scanAt": GEN - 500, "status": "complete", "count": 10, "stored": 10,
                               "importedAt": GEN - 400}}, journal={"i1": GEN - 60})
        self._keep_extra = True
        self.setUp()
        d = self.sync.data
        self.assertEqual(d.state, "ok")
        self.assertEqual(d.installs["i1"].seen["s-1"], 4)
        self.assertEqual(d.installs["i1"].runs["i1:s-1:r2"].problems, 2)
        self.assertFalse(d.installs["i1"].runs["i1:s-1:r2"].ok)
        self.assertEqual(d.scanner["Horde"].count, 10)
        self.assertEqual(d.journal["i1"], GEN - 60)

    def check_state(self, lua, state):
        self.app_extra = self.app_extra + "\n" + lua
        self._keep_extra = True
        self.setUp()
        self.assertEqual(self.sync.data.state, state)

    def test_another_generation_is_not_read(self):
        self.check_state(sync_lua(gen=GEN - 1), "malformed")

    def test_newer_layout_is_not_read(self):
        self.check_state(sync_lua(v=2), "newer")
        self.assertIn("sync_newer", self.issues())

    def test_values_cut_suffix_is_read(self):
        self.check_state(sync_lua({"i1": {"importedAt": GEN, "fileAt": GEN, "fileSha": "ab", "seen": {},
                                          "runs": {"i1:s-1:r1": "2:okv3", "i1:s-1:r2": "1:p1v2",
                                                   "i1:s-1:r3": "1:ok"}}}), "ok")
        runs = self.sync.data.installs["i1"].runs
        self.assertEqual((runs["i1:s-1:r1"].ok, runs["i1:s-1:r1"].cut), (True, 3))
        self.assertEqual((runs["i1:s-1:r2"].problems, runs["i1:s-1:r2"].cut), (1, 2))
        self.assertEqual(runs["i1:s-1:r3"].cut, 0)

    def test_garbage_is_malformed(self):
        self.check_state("PriceBrokerForever_AppData.sync = 'x'", "malformed")
        self.assertIn("sync_malformed", self.issues())

    def test_bad_install_entry_is_dropped_and_named(self):
        self.check_state(sync_lua({"i1": {"importedAt": 1, "fileAt": 1, "fileSha": "", "seen": {"s": -1},
                                          "runs": {}}}), "ok")
        self.assertEqual(self.sync.data.rejected[1], "i1")
        self.assertIn("sync_install_rejected", self.issues())


class RecordStatesTest(SyncCase):
    """The game's classes of a record, and that `sync` never removes one."""

    def test_memory_then_waiting_after_a_reload(self):
        self.make_run()
        r = self.records()
        self.assertGreater(r["memory"], 0)
        self.assertEqual(r["waiting"], 0)
        n = r["memory"]
        self.reload()
        r = self.records()
        self.assertEqual(r["waiting"], n)           # saved, the app data predates the save
        self.assertGreater(r["memory"], 0)          # this load's own records
        self.assertIn("records_waiting", self.issues())
        self.assertEqual(self.issues()["records_waiting"].severity, "info")
        self.assertIn("A reload before that does not help", self.issues()["records_waiting"].action)

    def test_imported_but_not_acknowledged_is_kept_and_flagged(self):
        self.make_run()
        n = self.tev_count()
        self.reload(sync_lua({self.tc.install: {"importedAt": GEN, "fileAt": GEN, "fileSha": "x",
                                                "seen": {self.first_session: n}, "runs": {}}}))
        r = self.records()
        self.assertEqual(r["imported_not_acked"], n)
        self.assertEqual(r["waiting"], 0)
        self.assertIn("records_differ", self.issues())
        old = [t for t in (self.lua.globals().PriceBrokerForeverDB.tc.tev[i]
                           for i in range(1, self.tev_count() + 1)) if f"|{self.first_session}|" in t]
        self.assertEqual(len(old), n)               # sync acknowledged nothing

    def test_a_newer_import_without_them_is_missing_not_waiting(self):
        self.make_run()
        n = self.tev_count()
        later = self.mock.now + 3600
        self.reload(sync_lua({self.tc.install: {"importedAt": later, "fileAt": later, "fileSha": "x",
                                                "seen": {}, "runs": {}}}))
        r = self.records()
        self.assertEqual(r["missing"], n)
        self.assertEqual(self.issues()["records_missing"].severity, "warning")

    def test_receipt_still_removes_and_counts(self):
        self.make_run()
        texts = [self.lua.globals().PriceBrokerForeverDB.tc.tev[i] for i in range(1, self.tev_count() + 1)]
        by = {}
        for t in texts:
            _i, s, seq = t.split("|")[:3]
            by.setdefault(s, []).append((int(seq), testcenter.content_hash(t)))
        rc = {"v": 2, "installs": {self.tc.install: {"fileSha": "ab", "importedAt": GEN,
                                                     "tev": {s: testcenter._acks(p) for s, p in by.items()},
                                                     "runs": {}}}}
        lua = ("AF_R = {\n" + "\n".join(testcenter.receipt_lua(rc)) + "\n}\n"
               "PriceBrokerForever_AppData.receipt = AF_R.receipt\n" + sync_lua(
                   {self.tc.install: {"importedAt": GEN, "fileAt": GEN, "fileSha": "ab",
                                      "seen": {self.first_session: len(texts)}, "runs": {}}}))
        self.reload(lua)
        r = self.sync.Records()
        self.assertEqual(r.received, len(texts))
        self.assertEqual(r.waiting + r.imported_not_acked + r.missing, 0)


class HealthTest(SyncCase):
    def with_sync(self, **kw):
        self.app_extra = self.app_extra + "\n" + sync_lua(**kw)
        self._keep_extra = True
        self.setUp()

    def test_older_addon_than_app_needs(self):
        self.with_sync(addon_min="9.0.0")
        self.ns.VERSION = "2.11.0"
        self.assertEqual(self.issues()["version_old"].severity, "error")
        self.assertEqual(self.sync.Summary().state, "blocked")

    def test_layout_mismatch(self):
        self.with_sync(tc_layout=3)
        self.assertEqual(self.issues()["layout"].severity, "error")

    def test_old_data_uses_the_app_limit(self):
        self.with_sync(data_old=1.0)                 # data is 2 h old in the fixture
        self.assertIn("data_old", self.issues())
        self.with_sync(data_old=24.0)
        self.assertNotIn("data_old", self.issues())

    def test_market_without_prices(self):
        self.with_sync()
        self.lua.execute('ns_settings_market = true')
        self.ns.settings.market = "pvp_alliance"
        self.assertIn("market_missing", self.issues())
        self.ns.settings.market = "pve_horde"
        self.assertNotIn("market_missing", self.issues())

    def test_all_clear_is_never_called_complete(self):
        self.with_sync()
        s = self.sync.Summary()
        self.assertEqual(s.state, "ok")
        self.assertIn("not proof", s.line)

    def test_section_shows_runs_as_the_app_knew_them(self):
        self.make_run()
        run = self.tc.runs[1]
        self.reload(sync_lua({self.tc.install: {"importedAt": GEN, "fileAt": GEN, "fileSha": "x", "seen": {},
                                                "runs": {run.id: "1:p2"}}}))
        run = self.tc.runs[1]
        self.assertIn("changed since the app's import", self.sync.RunLine(run))
        text = "\n".join(self.sync.Lines().values())
        self.assertIn(run.id, text)


class StagesTest(SyncCase):
    """PO 19:04: the seven stages, observed / inferred / unknown / unavailable kept
    apart, integrity checks never acceptance, the next action first, and no
    reload advice while no new receipt exists."""

    def kinds(self):
        st = self.sync.Stages()
        return [st[i].kind for i in range(1, 8)]

    def test_without_the_app_details_the_app_stages_are_unknown(self):
        k = self.kinds()
        self.assertEqual(k[0], "observed")
        self.assertEqual(k[1], "inferred")
        self.assertEqual(k[2], "unavailable")
        self.assertEqual(k[3], "unknown")
        self.assertEqual(k[4], "unknown")

    def test_with_the_app_details_and_integrity_is_not_acceptance(self):
        self.make_run()
        run = self.tc.runs[1]
        self.reload(sync_lua({self.tc.install: {"importedAt": GEN, "fileAt": GEN, "fileSha": "x", "seen": {},
                                                "runs": {run.id: "1:ok"}}}))
        st = self.sync.Stages()
        self.assertEqual([st[i].kind for i in range(4, 6)], ["observed", "observed"])
        self.assertEqual(st[5].name, "Integrity checks performed")
        self.assertIn("not test acceptance", st[5].text)
        self.assertNotIn("passed", st[5].text.lower())
        text = "\n".join(self.sync.Lines().values())
        for name in ("Recorded in game memory", "Saved to disk", "Waiting for import", "Imported by the app",
                     "Integrity checks performed", "Receipt published", "Receipt loaded by the addon"):
            self.assertIn(name, text)
        self.assertIn("[inferred]", text)
        self.assertIn("[not visible in game]", text)

    def test_next_action_comes_first(self):
        self.make_run()
        self.reload()
        lines = self.sync.Lines()
        self.assertTrue(lines[2].startswith("|cffffd200Next:|r"))
        self.assertEqual(self.sync.Summary().next, self.sync.Issues()[1].action)
        overview = "\n".join(self.ns.AF.OverviewLines().values())
        self.assertIn("Next:", overview)

    def test_no_reload_advice_while_no_new_receipt_exists(self):
        self.make_run()
        self.reload()
        a = self.issues()["records_waiting"].action
        self.assertTrue(a.startswith("Nothing to do in the game now"))
        self.assertIn("reload only after", a)
        self.assertNotIn("then /reload", a)


class ReloadGuardTest(SyncCase):
    """Review P1-109 / PR 135: reload advice respects the shared reload check."""

    def test_reload_advice_says_not_now_when_a_reload_is_unsafe(self):
        self.make_run()
        self.reload()
        tc = self.tc
        tc.ReloadCheck = self.lua.eval("function() return false, 'a post is waiting for the game dialog' end")
        i = self.issues()["records_waiting"]
        self.assertIn("Not now: a post is waiting for the game dialog", i.action)
        self.assertEqual(i.reloadBlocked, "a post is waiting for the game dialog")
        self.assertIn("Not now", self.sync.Summary().next)

    def test_a_failing_check_fails_closed(self):
        self.make_run()
        self.reload()
        self.tc.ReloadCheck = self.lua.eval("function() error('boom') end")
        self.assertIn("Not now: the reload check failed", self.issues()["records_waiting"].action)

    def test_safe_reload_leaves_the_advice(self):
        self.make_run()
        self.reload()
        self.tc.ReloadCheck = self.lua.eval("function() return true end")
        self.assertNotIn("Not now", self.issues()["records_waiting"].action)


class SafetyTest(SyncCase):
    def test_no_game_action_and_no_setting_change(self):
        def scalars():
            return {k: v for k, v in self.ns.settings.items() if not hasattr(v, "items")}
        before = scalars()
        self.ns.AF.Show("sync")
        self.sync.Lines()
        self.sync.Issues()
        self.no_game_action()
        self.assertEqual(scalars(), before)


if __name__ == "__main__":
    unittest.main()


class MarketScanAgeTest(SyncCase):
    """Review of PR A0, P2-2: Sync & health and the Test Center measure the
    age of the market scan behind the prices, not when the file was written
    (re-exporting old data does not make it new); a file of an older app
    falls back to when it was written, labelled as such."""

    with_sync = HealthTest.with_sync

    def reexported_old_scan(self, scan_age):
        self.lua.execute(f"""
            local app = PriceBrokerForever_AppData
            app.snapshotTimes = true
            app.generatedAt = Mock.now - 60
            for _, m in pairs(app.markets) do
                m.marketSnapshotAt = {'nil' if scan_age is None else f'Mock.now - {scan_age}'}
            end""")

    def test_reexported_old_prices_are_old(self):
        self.reexported_old_scan(3 * 86400)
        issue = self.issues().get("data_old")
        self.assertIsNotNone(issue)
        self.assertIn("(market scan)", issue.what)
        ok, why = self.tc.CHECKS.app_data_age_max_h(24)[0:2]
        self.assertFalse(ok)
        self.assertIn("old (market scan)", why)

    def test_fresh_scan_is_fine(self):
        self.reexported_old_scan(600)
        self.assertNotIn("data_old", self.issues())
        self.assertTrue(self.tc.CHECKS.app_data_age_max_h(24)[0])

    def test_unknown_age_is_not_fresh(self):
        self.reexported_old_scan(None)
        self.assertIn("unknown", self.issues()["data_old"].what)
        ok, why = self.tc.CHECKS.app_data_age_max_h(24)[0:2]
        self.assertFalse(ok)
        self.assertIn("unknown", why)

    def test_old_app_file_falls_back_to_the_write_time_and_says_so(self):
        self.with_sync(data_old=1.0)                 # data is 2 h old in the fixture
        self.assertIn("older app", self.issues()["data_old"].what)
        ok, why = self.tc.CHECKS.app_data_age_max_h(1)[0:2]
        self.assertFalse(ok)
        self.assertIn("exported", why)
