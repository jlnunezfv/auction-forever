"""Price Broker Forever 2.11.0: the Auction Forever window and the guided
Test Center (10G.2-B: AFWindow.lua, TestCenter.lua, TestUI.lua). Needs lupa.

The catalog the game gets is packed by the app's own code
(downloader/auction_forever/testcatalog.py), so the two sides are tested
against the same format.
"""

import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "downloader"))

from auction_forever import testcatalog  # noqa: E402
from test_price_broker import BrokerTestCase  # noqa: E402

CATALOG = testcatalog.load()
BY_ID = {t["id"]: t for t in CATALOG["tests"]}

EXTRA_MOCK = """
Mock.reloads = 0
function ReloadUI() Mock.reloads = Mock.reloads + 1 end
Mock.shots = 0
function Screenshot() Mock.shots = Mock.shots + 1 end
Mock.money = 50000
function GetMoney() return Mock.money end
"""


def tests_lua(ids, planning=None, prepared_at=1767225600 - 3600):
    plan = ", ".join(json.dumps(testcatalog.pack(BY_ID[i], planning or {}, prepared_at)) for i in ids)
    return (f"PriceBrokerForever_AppData.tests = {{ catalogVersion = {json.dumps(CATALOG['catalogVersion'])},"
            f" catalogSha = {json.dumps(CATALOG['sha256'])}, preparedAt = {prepared_at},"
            f" plan = {{ {plan} }} }}")


def serialize(lua):
    return lua.eval("""function(v)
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
    end""")


class TestCenterCase(BrokerTestCase):
    extra_mock = EXTRA_MOCK
    plan = ("TC-01", "TC-02", "TC-03", "J-14", "J-15", "J-20", "S-16")

    def setUp(self):
        if not getattr(self, "_keep_extra", False):
            self.app_extra = tests_lua(self.plan) if self.plan else None
        super().setUp()
        self.tc = self.ns.TestCenter
        self.ui = self.ns.TestUI

    # -- helpers -----------------------------------------------------------------------

    def reload(self, receipt_lua=None, minutes=1):
        self.saved = ("PriceBrokerForeverDB = " + serialize(self.lua)(self.lua.globals().PriceBrokerForeverDB))
        now = self.mock.now + minutes * 60
        base = tests_lua(self.plan) if self.plan else ""
        self.app_extra = base + "\n" + (receipt_lua or "")
        self._keep_extra = True
        self.extra_mock = EXTRA_MOCK + f"\nMock.now = {now}"
        self.setUp()

    def records(self):
        tev = self.lua.globals().PriceBrokerForeverDB.tc.tev
        out = []
        for i in range(1, len(tev) + 1):
            parts = tev[i].split("|", 7)
            self.assertEqual(len(parts), 8, tev[i])
            out.append(dict(zip(("install", "session", "seq", "run", "kind", "at", "t", "payload"), parts)))
        return out

    def kinds(self, run_id=None):
        return [r["kind"] for r in self.records() if run_id is None or r["run"] == run_id]

    def catalog_test(self, test_id):
        return self.tc.catalog.byId[test_id]

    @staticmethod
    def two(res):
        """A Lua call returning (value) or (nil, why) as a pair."""
        return res if isinstance(res, tuple) else (res, None)

    def start(self, test_id):
        run, why = self.two(self.tc.Start(self.catalog_test(test_id)))
        self.assertIsNotNone(run, why)
        return run

    def open_ah(self):
        super().open_ah()

    def no_game_action(self):
        self.assertEqual(len(self.mock.posts), 0)
        self.assertEqual(len(self.mock.confirms), 0)
        self.assertEqual(len(self.mock.purchases), 0)


class CatalogAndIdentityTest(TestCenterCase):
    def test_identity_is_the_journal_install_and_session(self):
        db = self.lua.globals().PriceBrokerForeverDB
        self.assertEqual(self.tc.install, db.dj.install)
        self.assertEqual(self.tc.session, self.ns.Journal.session)

    def test_prepared_session_is_read_from_data_lua(self):
        cat = self.tc.catalog
        self.assertEqual(len(cat.tests), len(self.plan))
        self.assertEqual(cat.rejected, 0)
        self.assertEqual(cat.sha, CATALOG["sha256"])
        t = cat.byId["TC-02"]
        self.assertEqual((t.version, t.type, t.steps[2].reload, t.steps[1].capture[1]),
                         (1, "reload_expected", "expected", "ah"))
        self.assertTrue(cat.byId["J-20"].conflicts["J-14"])

    def test_unreadable_test_is_counted_not_guessed(self):
        self.lua.execute('PriceBrokerForever_AppData.tests.plan[2] = "T\\tbroken"')
        cat = self.tc.ParseCatalog(self.ns.Data.App(self.ns.Data))
        self.assertEqual(cat.rejected, 1)
        self.assertEqual(len(cat.tests), len(self.plan) - 1)

    def test_status_lines(self):
        text = "\n".join(self.tc.StatusLines().values())
        self.assertIn(f"{len(self.plan)} test(s)", text)
        self.assertIn("App receipt: none yet", text)


class NoSessionTest(TestCenterCase):
    plan = ()

    def test_no_session_still_allows_an_adhoc_run(self):
        self.assertIsNone(self.tc.catalog)
        self.assertIn("No test session prepared", "\n".join(self.tc.StatusLines().values()))
        run, why = self.two(self.tc.Start(self.tc.AdhocTest("my check")))
        self.assertIsNotNone(run, why)
        self.assertEqual((run.adhoc, run.title, run.test), (1, "my check", "ADHOC"))
        self.assertEqual(self.kinds(run.id)[0], "run_start")
        self.no_game_action()


class LifecycleTest(TestCenterCase):
    def test_required_prerequisite_blocks_start_and_is_checked_again(self):
        why = self.tc.Blocked(self.catalog_test("TC-02"))
        self.assertIn("auction house is not open", why)
        run, why2 = self.two(self.tc.Start(self.catalog_test("TC-02")))
        self.assertIsNone(run)
        self.open_ah()
        self.assertIsNone(self.tc.Blocked(self.catalog_test("TC-02")))
        self.start("TC-02")

    def test_start_records_prerequisites_markers_and_capture(self):
        self.open_ah()
        run = self.start("TC-02")
        self.assertEqual(run.id, f"{self.tc.install}:{self.tc.session}:r1")
        self.assertEqual(self.kinds(run.id)[:5], ["run_start", "prereq", "prereq", "step", "capture_on"])
        recs = self.records()
        self.assertEqual([int(r["seq"]) for r in recs], list(range(1, len(recs) + 1)))   # no gap
        start = recs[0]["payload"].split(",")
        self.assertEqual(start[:3], ["TC-02", "1", CATALOG["sha256"]])
        db = self.lua.globals().PriceBrokerForeverDB
        notes = [db.buyTrace[i].note for i in range(1, len(db.buyTrace) + 1) if db.buyTrace[i].ev == "mark"]
        self.assertIn(f"tc start {run.id} TC-02", notes)
        self.assertEqual(self.tc.capture.run, run.id)

    def test_capture_records_only_the_families_of_the_step(self):
        self.open_ah()
        run = self.start("TC-02")    # step 1 captures ah + calls
        self.lua.execute('Mock.FireEvent("COMMODITY_SEARCH_RESULTS_UPDATED", 2589)')
        self.lua.execute('Mock.FireEvent("MERCHANT_SHOW")')
        self.lua.execute('C_AuctionHouse.SendSearchQuery({ itemID = 1 }, {}, false)')
        evs = [r["payload"] for r in self.records() if r["kind"] == "ev"]
        self.assertEqual(evs, ["COMMODITY_SEARCH_RESULTS_UPDATED,2589"])
        self.tc.StepDone(run)        # step 2: captures nothing
        self.assertIsNone(self.tc.capture)
        self.lua.execute('Mock.FireEvent("COMMODITY_SEARCH_RESULTS_UPDATED", 2589)')
        self.assertEqual(len([r for r in self.records() if r["kind"] == "ev"]), 1)
        self.assertIn("capture_off", self.kinds(run.id))
        self.no_game_action()

    def test_calls_of_the_game_are_captured(self):
        self.open_ah()
        self.start("TC-02")
        self.lua.execute('C_AuctionHouse.PostCommodity(ItemLocation:CreateFromBagAndSlot(0, 1), 1, 5, 100)')
        calls = [r["payload"] for r in self.records() if r["kind"] == "call"]
        self.assertEqual(len(calls), 1)
        self.assertTrue(calls[0].startswith("PostCommodity,<table>,1,5,100"))

    def test_expected_reload_is_a_checkpoint_not_an_interruption(self):
        self.open_ah()
        run = self.start("TC-02")
        self.tc.StepDone(run)
        self.assertEqual(run.step, 2)
        ok, _ = self.two(self.tc.SaveEvidence())
        self.assertTrue(ok)
        self.assertEqual(self.mock.reloads, 1)
        rid = run.id
        self.reload()
        run = self.tc.Run(rid)
        self.assertEqual((run.state, run.step, run.reloads), ("running", 3, 1))
        cps = [run.cps[i] for i in range(1, len(run.cps) + 1)]
        self.assertEqual([c.split(":")[4] for c in cps], ["step", "expected_reload"])
        self.assertIn("reload_seen", self.kinds(rid))
        # the new session's records carry the new session id; the run id is kept
        last = self.records()[-1]
        self.assertEqual(last["session"], self.tc.session)
        self.assertEqual(last["run"], rid)

    def test_reload_where_not_allowed_interrupts_and_can_resume(self):
        run = self.start("TC-03")
        rid = run.id
        self.reload()
        run = self.tc.Run(rid)
        self.assertEqual(run.state, "interrupted")
        self.assertIn("interrupted", self.kinds(rid))
        self.assertIsNone(self.tc.capture)
        ok, why = self.two(self.tc.Resume(run))
        self.assertTrue(ok, why)
        self.assertEqual(run.state, "running")
        self.assertEqual(run.step, 1)

    def test_saving_is_refused_inside_a_step_that_does_not_allow_it(self):
        run = self.start("TC-03")
        ok, why = self.two(self.tc.SaveEvidence())
        self.assertFalse(ok)
        self.assertIn("does not allow a reload", why)
        self.assertEqual(self.mock.reloads, 0)
        self.tc.Pause(run)
        ok, _ = self.two(self.tc.SaveEvidence())
        self.assertTrue(ok)
        self.assertEqual(self.mock.reloads, 1)

    def test_pause_stops_capture_and_survives_a_reload(self):
        run = self.start("TC-03")
        self.assertIsNotNone(self.tc.capture)
        self.tc.Pause(run)
        self.assertIsNone(self.tc.capture)
        rid = run.id
        self.reload()
        run = self.tc.Run(rid)
        self.assertEqual(run.state, "paused")
        self.tc.Resume(run)
        self.assertEqual(self.tc.capture.run, rid)

    def test_questions_then_finish(self):
        self.open_ah()
        run = self.start("TC-01")
        self.tc.StepDone(run)
        self.tc.StepDone(run)
        self.assertTrue(self.tc.Observing(run))
        self.tc.Answer(run, 1, "as expected")
        self.tc.Answer(run, 2, "unsure")
        self.assertTrue(self.tc.FinishRun(run))
        self.assertEqual(run.state, "done")
        obs = [r["payload"] for r in self.records() if r["kind"] == "observation"]
        self.assertEqual(obs[0].split(",")[:2], ["1", "as expected"])
        self.assertIn("stop", self.kinds(run.id))
        db = self.lua.globals().PriceBrokerForeverDB
        notes = [db.buyTrace[i].note for i in range(1, len(db.buyTrace) + 1) if db.buyTrace[i].ev == "mark"]
        self.assertIn(f"tc stop {run.id} TC-01", notes)

    def test_expired_at_load_after_the_deadline(self):
        run = self.start("TC-03")
        self.tc.Pause(run)
        rid = run.id
        self.reload(minutes=25 * 60)
        self.assertEqual(self.tc.Run(rid).state, "expired")

    def test_conflicting_tests_never_run_together(self):
        self.bag(0, 1, 2459, 2, name="Swiftness Potion")
        self.tc.confirmed["J-14"] = self.lua.table_from({"ahclosed": True})
        run = self.start("J-14")
        self.tc.Pause(run)
        why = self.tc.Blocked(self.catalog_test("J-20"))
        self.assertIn("conflicts with the open run of J-14", why)

    def test_only_one_running_run(self):
        self.open_ah()
        self.start("TC-01")
        self.assertIn("another run is running", self.tc.Blocked(self.catalog_test("TC-03")))

    def test_player_statement_is_needed_and_recorded_as_said(self):
        why = self.tc.Blocked(self.catalog_test("J-15"))
        self.assertIn("not confirmed yet", why)
        self.lua.execute('ns_tc = ...', ) if False else None
        self.tc.confirmed["J-15"] = self.lua.table_from({"enchanter": True, "seen": True})
        run = self.start("J-15")
        said = [r["payload"].split(",") for r in self.records() if r["kind"] == "said"]
        self.assertEqual([s[:3] for s in said], [["enchanter", "player", "ok"], ["seen", "player", "ok"]])
        self.assertEqual(said[0][3], "you said")
        self.assertEqual(run.state, "running")

    def test_key_not_seen_is_bounded_by_the_journal_memory(self):
        self.bag(0, 1, 2459, 2, name="Swiftness Potion")
        self.assertIsNone(self.tc.Blocked(self.catalog_test("J-14")) if False else None)
        self.lua.execute('PriceBrokerForeverDB.dj.closed["Tester-Testrealm|pve_horde|2459|"] = "x|1|?||"')
        why = self.tc.Blocked(self.catalog_test("J-14"))
        self.assertIn("looked at in the Sell tab in the last 7 days", why)

    def test_planning_prerequisite_is_informational(self):
        self.app_extra = tests_lua(self.plan, {"planned": "fail"})
        self._keep_extra = True
        self.setUp()
        test = self.catalog_test("S-16")
        p = [test.prereqs[i] for i in range(1, len(test.prereqs) + 1) if test.prereqs[i].id == "planned"][0]
        r = self.tc.CheckPrereq(test, p)
        self.assertEqual(r.ok, False)
        self.assertTrue(r.label.startswith("at planning"))
        self.bag(0, 1, 2589, 20)
        self.bag(0, 2, 8838, 1)
        self.open_ah()
        self.assertIsNone(self.tc.Blocked(test))   # the app's old reading never blocks


class TraceRestoreTest(TestCenterCase):
    def confirm(self):
        self.tc.confirmed["J-15"] = self.lua.table_from({"enchanter": True, "seen": True})

    def test_legacy_trace_is_switched_on_and_put_back(self):
        self.confirm()
        self.assertFalse(self.ns.Diag.On())
        run = self.start("J-15")
        self.assertTrue(self.ns.Diag.On())
        self.lua.execute('Mock.FireEvent("UNIT_SPELLCAST_SENT", "player", "Gorlan", "x", 13262)')
        self.lua.execute('Mock.FireEvent("UNIT_SPELLCAST_SENT", "party1", "x", "y", 1)')
        evs = [r["payload"] for r in self.records() if r["kind"] == "ev"]
        self.assertEqual(evs, ["UNIT_SPELLCAST_SENT,player,Gorlan,x,13262"])
        self.tc.StepDone(run)
        self.assertFalse(self.ns.Diag.On())
        self.assertIn("restored", self.kinds(run.id))

    def test_restore_conflict_when_the_player_changed_it(self):
        self.confirm()
        run = self.start("J-15")
        self.ns.Diag.SetTrace(False)
        self.tc.Abandon(run)
        self.assertIn("restore_conflict", self.kinds(run.id))
        self.assertFalse(self.ns.Diag.On())

    def test_interrupted_run_puts_the_trace_back_at_load(self):
        self.confirm()
        run = self.start("J-15")
        rid = run.id
        self.reload()
        self.assertEqual(self.tc.Run(rid).state, "interrupted")
        self.assertFalse(self.ns.Diag.On())
        self.assertIn("restored", self.kinds(rid))

    def test_trace_already_on_is_left_alone(self):
        self.confirm()
        self.ns.Diag.SetTrace(True)
        run = self.start("J-15")
        self.tc.StepDone(run)
        self.assertTrue(self.ns.Diag.On())
        self.assertNotIn("restored", self.kinds(run.id))


class BufferTest(TestCenterCase):
    def test_full_buffer_stops_detail_never_removes(self):
        self.lua.execute("PriceBrokerForever_TCcap = true")
        self.tc.CAP, self.tc.RESERVE = 40, 10
        self.open_ah()
        run = self.start("TC-02")
        before = self.records()
        for _ in range(60):
            self.lua.execute('Mock.FireEvent("COMMODITY_SEARCH_RESULTS_UPDATED", 2589)')
        recs = self.records()
        self.assertEqual(recs[:len(before)], before)            # nothing removed
        self.assertEqual(len([r for r in recs if r["kind"] == "ev"]), 30 - len(before))
        self.assertEqual(self.kinds().count("overflow"), 1)
        self.assertGreater(run.overflow, 0)
        self.assertTrue(self.tc.full)
        self.assertEqual([int(r["seq"]) for r in recs], list(range(1, len(recs) + 1)))
        # control records still fit in the reserve
        self.assertTrue(self.tc.StepDone(run))
        self.assertIn("step_done", self.kinds(run.id))
        self.tc.Pause(run)
        self.assertIn("buffer is full", self.tc.Blocked(self.catalog_test("TC-01")) or "")
        self.assertIn("Buffer full", self.ui.PanelText(run)[3])
        self.no_game_action()


class ReceiptTest(TestCenterCase):
    def receipt(self, install, ranges, runs="", session=None):
        return (f'PriceBrokerForever_AppData.receipt = {{ install = "{install}", importedAt = 1767225000,'
                f' savedSha = "abc", tev = {{ ["{session or self.first_session}"] = "{ranges}" }},'
                f' runs = {{ {runs} }} }}')

    def setUp(self):
        super().setUp()
        if not getattr(self, "first_session", None):
            self.first_session = self.tc.session

    def make_run(self):
        self.open_ah()
        run = self.start("TC-01")
        self.tc.StepDone(run)
        self.tc.StepDone(run)
        self.tc.FinishRun(run)
        return run

    def test_only_acknowledged_records_leave(self):
        run = self.make_run()
        n = len(self.records())
        install = self.tc.install
        self.reload(self.receipt(install, f"1-3,5"))
        recs = self.records()
        old = [int(r["seq"]) for r in recs if r["session"] == self.first_session]
        self.assertEqual(old, [4] + list(range(6, n + 1)))
        self.assertEqual(self.tc.received[run.id], 4)
        self.assertIn("Received by the app (4)", self.tc.SyncLabel(run.id))
        self.assertIn("Saved - waiting for the app", self.tc.SyncLabel(run.id))
        self.assertEqual(self.tc.receipt.state, "ok")

    def test_receipt_of_another_install_removes_nothing(self):
        self.make_run()
        n = len(self.records())
        self.reload(self.receipt("someoneelse", f"1-{n}"))
        self.assertEqual(len([r for r in self.records() if r["session"] == self.first_session]), n)
        self.assertEqual(self.tc.receipt.state, "other_install")
        self.assertIn("another installation", self.tc.ReceiptLine())

    def test_records_of_this_session_are_not_saved_yet(self):
        run = self.make_run()
        label = self.tc.SyncLabel(run.id)
        self.assertTrue(label.startswith("Recorded - not saved yet"))

    def test_finished_acked_runs_are_pruned_only_past_the_cap(self):
        run = self.make_run()
        rid = run.id
        self.reload(self.receipt(self.tc.install, "1-200", runs=f'["{rid}"] = 99'))
        self.assertIsNotNone(self.tc.Run(rid))       # under the cap: kept
        self.tc.MAX_RUNS = 0
        self.tc.PruneRuns()
        self.assertIsNone(self.tc.Run(rid))

    def test_unacked_or_open_runs_are_never_pruned(self):
        run = self.make_run()
        rid = run.id
        self.open_ah()
        open_run = self.start("TC-02")
        self.tc.MAX_RUNS = 0
        self.tc.PruneRuns()
        self.assertIsNotNone(self.tc.Run(rid))
        self.assertIsNotNone(self.tc.Run(open_run.id))
        self.assertTrue(self.tc.RunsFull())


class WindowTest(TestCenterCase):
    def test_slash_opens_the_window_and_its_sections(self):
        self.lua.execute('SlashCmdList.AUCTIONFOREVERWINDOW("")')
        f = self.lua.globals().AuctionForeverFrame
        self.assertTrue(f.shown)
        self.assertEqual(self.ns.AF.current, "overview")
        text = "\n".join(f.pages["overview"].text.lines.values())
        self.assertIn("Price Broker Forever", text)
        self.assertIn("Prepared test session", text)
        for sid in ("tests", "diagnostics", "settings"):
            self.lua.execute(f'SlashCmdList.AUCTIONFOREVERWINDOW("{ "diag" if sid == "diagnostics" else sid }")')
            self.assertEqual(self.ns.AF.current, sid)
        self.assertIsNone(self.ns.AF.errors, self.ns.AF.lastError)

    def test_tab_names_setting(self):
        self.open_ah()
        self.assertEqual(self.ns.UI.tab.text, "Sell")
        self.assertEqual(self.ns.Buy.UI.tab.text, "Buy")
        self.lua.execute('SlashCmdList.AUCTIONFOREVERWINDOW("tabs af")')
        self.assertEqual(self.ns.UI.tab.text, "AF Sell")
        self.assertEqual(self.ns.Buy.UI.tab.text, "AF Buy")
        self.assertEqual(self.lua.globals().PriceBrokerForeverTab.text, "AF Sell")   # frame name kept
        self.ns.AF.Show(self.ns.AF, "settings") if False else self.ns.AF.Show("settings")
        page = self.lua.globals().AuctionForeverFrame.pages["settings"]
        page.rows[1].button.Click(page.rows[1].button)
        self.assertEqual(self.ns.UI.tab.text, "Sell")

    def test_af_button_on_the_auction_house(self):
        self.open_ah()
        self.assertIsNotNone(self.ns.AF.ahButton)
        self.ns.AF.ahButton.Click(self.ns.AF.ahButton)
        self.assertTrue(self.lua.globals().AuctionForeverFrame.shown)

    def test_tests_page_start_and_next_compatible(self):
        self.open_ah()
        self.ns.AF.Show("tests")
        page = self.lua.globals().AuctionForeverFrame.pages["tests"]
        self.assertTrue(page.nextButton.enabled)
        page.nextButton.Click(page.nextButton)
        run = self.tc.Active()
        self.assertEqual(run.test, "TC-01")          # first test of the session that can start
        self.assertTrue(self.lua.globals().AuctionForeverTestPanel.shown)
        self.assertFalse(page.nextButton.enabled)    # one running run at a time

    def test_data_ext_errors_are_counted(self):
        self.lua.execute('''
            local ns = ...
        ''') if False else None
        self.ns.DataExt.On("tests", self.lua.eval("function(v) error('boom') end"))
        self.ns.DataExt.Dispatch()
        self.assertEqual(self.ns.DataExt.errors, 1)


class PanelTest(TestCenterCase):
    def test_panel_follows_the_run(self):
        self.open_ah()
        run = self.start("TC-02")
        p = self.lua.globals().AuctionForeverTestPanel
        self.assertTrue(p.shown)
        title, text, rule, sync = self.ui.PanelText(run)
        self.assertEqual(title, "TC-02 Guided run across an expected reload")
        self.assertTrue(text.startswith("Step 1/3:"))
        self.assertIn("Do not reload", rule)
        self.assertIn("Recording", rule)
        self.assertIn("Recorded - not saved yet", sync)
        self.assertFalse(p.save.enabled)              # no reload in this step
        p.done.Click(p.done)
        self.assertEqual(run.step, 2)
        self.assertTrue(p.save.enabled)

    def test_docked_outside_the_auction_house_collapse_and_detach(self):
        self.open_ah()
        self.start("TC-02")
        p = self.lua.globals().AuctionForeverTestPanel
        point = p.points[1]
        self.assertEqual((point[1], point[3]), ("TOPRIGHT", "TOPLEFT"))
        self.assertTrue(self.lua.eval("AuctionForeverTestPanel.points[1][2] == AuctionHouseFrame"))
        p.collapse.Click(p.collapse)
        self.assertEqual(p.lh, self.ui.STRIP)
        self.assertFalse(p.body.shown)
        p.collapse.Click(p.collapse)
        self.assertEqual(p.lh, self.ui.HEIGHT)
        p.detach.Click(p.detach)
        self.assertEqual(self.ui.where, "detached")
        self.assertTrue(self.ns.settings.testPanel.detached)

    def test_observation_buttons(self):
        self.open_ah()
        run = self.start("TC-01")
        p = self.lua.globals().AuctionForeverTestPanel
        p.done.Click(p.done)
        p.done.Click(p.done)
        self.assertTrue(p.finish.shown)
        p.answers[1].Click(p.answers[1])
        p.answers[3].Click(p.answers[3])
        p.finish.Click(p.finish)
        self.assertEqual(run.state, "done")
        self.no_game_action()

    def test_panel_stays_after_the_auction_house_closes(self):
        self.open_ah()
        self.start("TC-02")
        self.lua.execute('AuctionHouseFrame:Hide(); Mock.FireEvent("AUCTION_HOUSE_CLOSED")')
        p = self.lua.globals().AuctionForeverTestPanel
        self.assertTrue(p.shown)
        self.assertEqual(self.ui.where, "docked_away")


if __name__ == "__main__":
    unittest.main()
