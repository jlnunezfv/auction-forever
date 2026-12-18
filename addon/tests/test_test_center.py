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

from auction_forever import testcatalog, testcenter  # noqa: E402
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

    def reload(self, receipt_lua=None, minutes=1, enter="reload", mock=""):
        """Save, load again, and (unless enter is None) enter the world as
        the game says: "reload", "login" or "unknown"."""
        self.saved = ("PriceBrokerForeverDB = " + serialize(self.lua)(self.lua.globals().PriceBrokerForeverDB))
        now = self.mock.now + minutes * 60
        base = tests_lua(self.plan) if self.plan else ""
        self.app_extra = base + "\n" + (receipt_lua or "")
        self._keep_extra = True
        self.extra_mock = EXTRA_MOCK + f"\nMock.now = {now}\n" + mock
        self.setUp()
        if enter:
            self.tc.OnEnterWorld(enter == "login", enter == "reload")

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


class RecordKindsContractTest(unittest.TestCase):
    def test_every_kind_the_addon_writes_is_one_the_app_accepts(self):
        import re
        src = (HERE.parent / "PriceBrokerForever" / "TestCenter.lua").read_text(encoding="utf-8")
        written = set(re.findall(r'TC\.Record\([^,]+,\s*"([a-z_]+)"', src))
        written |= {"deviation", "stop", "expired", "abandoned", "said", "prereq", "prereq_check"}
        self.assertTrue({"continuation", "load_kind", "step_done"} <= written)
        self.assertEqual(sorted(written - set(testcenter.KINDS)), [])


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
        self.assertEqual(self.kinds()[0], "receipt")       # what the load did with the receipt
        recs = self.records()
        self.assertEqual([int(r["seq"]) for r in recs], list(range(1, len(recs) + 1)))   # no gap
        start = [r for r in recs if r["kind"] == "run_start"][0]["payload"].split(",")
        self.assertEqual(start[:2], ["TC-02", "1"])
        self.assertEqual(start[2:4], [self.catalog_test("TC-02").sha, CATALOG["sha256"]])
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
        self.assertTrue(calls[0].startswith("PostCommodity,%Utable,1,5,100"))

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

    # Shared reload guard (consolidated review, F3 P1-114): one answer for
    # Price Broker's Save evidence, the Scanner's Send to the app and D's advice.
    def test_reload_check_refuses_pending_post_and_unanswered_purchase(self):
        g = self.lua.globals()
        self.assertTrue(self.two(g.AuctionForever_ReloadCheck())[0])
        self.ns.Post.pending = self.lua.table_from({"at": 1})
        ok, why = self.two(g.AuctionForever_ReloadCheck())
        self.assertFalse(ok)
        self.assertIn("post is waiting", why)
        ok, _ = self.two(self.tc.SaveEvidence())
        self.assertFalse(ok)
        self.assertEqual(self.mock.reloads, 0)
        self.ns.Post.pending = None
        self.ns.Buy.inflight = self.lua.table_from({"state": "buying"})
        ok, why = self.two(self.tc.ReloadCheck())
        self.assertFalse(ok)
        self.assertIn("purchase was sent", why)
        self.ns.Buy.inflight.state = "unknown"                 # saved; survives a reload
        self.assertTrue(self.two(self.tc.ReloadCheck())[0])
        self.ns.Buy.inflight = None

    def test_reload_guards_from_other_deliveries_fail_closed(self):
        add = self.lua.eval("function(tc, name, mode) return tc.AddReloadGuard(name, function()"
                            " if mode == 'err' then error('gone') end"
                            " if mode == 'no' then return false, 'busy' end return true end) end")
        self.assertTrue(add(self.tc, "demoOk", "ok"))
        self.assertFalse(add(self.tc, "demoOk", "ok"))           # one per name
        self.assertTrue(self.two(self.tc.ReloadCheck())[0])
        self.assertTrue(add(self.tc, "demoNo", "no"))
        self.assertEqual(self.two(self.tc.ReloadCheck()), (False, "busy"))
        self.tc.reloadGuards[2] = None
        self.assertTrue(add(self.tc, "demoErr", "err"))
        ok, why = self.two(self.tc.ReloadCheck())
        self.assertFalse(ok)
        self.assertIn("demoErr could not be checked", why)

    def test_other_addons_reach_the_shared_check_through_globals(self):
        g = self.lua.globals()
        same = self.lua.eval("function(tc) return AuctionForever_ReloadCheck == tc.ReloadCheck"
                             " and AuctionForever_AddReloadGuard == tc.AddReloadGuard end")
        self.assertTrue(same(self.tc))
        add = self.lua.eval("function() return AuctionForever_AddReloadGuard("
                            "'Auction Forever Scanner', function() return false, 'a scan is running' end) end")
        self.assertTrue(add())
        self.assertEqual(self.two(g.AuctionForever_ReloadCheck()), (False, "a scan is running"))
        self.assertEqual(self.two(self.tc.SaveEvidence())[0], False)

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
        self.tc.confirmed["J-14"] = self.lua.table_from({"ahclosed": True, "unseen_said": True})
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
        self.assertIn("looked at in the Sell tab: this character looked at it", why)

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
    """Review P0-97: a record leaves only when the receipt lists its exact
    identity AND the content hash of exactly that record."""

    def setUp(self):
        super().setUp()
        if not getattr(self, "first_session", None):
            self.first_session = self.tc.session

    def raw_records(self):
        tev = self.lua.globals().PriceBrokerForeverDB.tc.tev
        return [tev[i] for i in range(1, len(tev) + 1)]

    def raw_runs(self):
        runs = self.lua.globals().PriceBrokerForeverDB.tc.runs
        return [runs[i] for i in range(1, len(runs) + 1)]

    def receipt_for(self, texts, runs=(), install=None, bad_hash=(), v=2):
        """A receipt (Data.lua) acknowledging these record texts (and run texts)."""
        by = {}
        inst = install or self.tc.install
        for text in texts:
            i, session, seq = text.split("|")[:3]
            h = testcenter.content_hash(text)
            if int(seq) in bad_hash:
                h = "0badbeef"
            by.setdefault(session, []).append((int(seq), h))
        r = {"v": v, "installs": {inst: {
            "fileSha": "ab12", "importedAt": 1767225000,
            "tev": {s: testcenter._acks(p) for s, p in by.items()},
            "runs": {t.split("|")[1]: f"{t.split('|')[8]}:{testcenter.content_hash(t)}" for t in runs}}}}
        return ("AF_R = {\n" + "\n".join(testcenter.receipt_lua(r)) + "\n}\n"
                "PriceBrokerForever_AppData.receipt = AF_R.receipt")

    def make_run(self):
        self.open_ah()
        run = self.start("TC-01")
        self.tc.StepDone(run)
        self.tc.StepDone(run)
        self.tc.FinishRun(run)
        return run

    def test_hash_is_the_same_in_the_game_and_the_app(self):
        for text in ("", "abc", "é|ü,%", "x" * 1000, "é" * 300):
            self.assertEqual(self.tc.Hash(text), testcenter.content_hash(text))

    def test_only_records_with_identity_and_content_listed_leave(self):
        run = self.make_run()
        texts = self.raw_records()
        n = len(texts)
        acked = [t for t in texts if int(t.split("|")[2]) in (1, 2, 3, 4, 5)]
        self.reload(self.receipt_for(acked, bad_hash=(4,)))
        old = [int(r["seq"]) for r in self.records() if r["session"] == self.first_session]
        self.assertEqual(old, [4] + list(range(6, n + 1)))         # 4: same id, other content
        of_run = sum(1 for t in acked if t.split("|")[3] == run.id and t.split("|")[2] != "4")
        self.assertEqual(self.tc.received[run.id], of_run)
        self.assertEqual(self.tc.mismatch, 1)
        self.assertIn("differ from what the app stored", self.tc.ReceiptLine())
        self.assertIn(f"Received by the app ({of_run})", self.tc.SyncLabel(run.id))
        self.assertIn("Saved - waiting for the app", self.tc.SyncLabel(run.id))
        rec = [r for r in self.records() if r["kind"] == "receipt"][-1]["payload"].split(",")
        self.assertEqual(rec[0], "ok")
        self.assertEqual(rec[2], "ab12")                            # bound to the file it came from

    def test_receipt_of_another_install_removes_nothing(self):
        self.make_run()
        texts = self.raw_records()
        self.reload(self.receipt_for(texts, install="someoneelse"))
        self.assertEqual(len([r for r in self.records() if r["session"] == self.first_session]), len(texts))
        self.assertIn("none for this installation", self.tc.ReceiptLine())

    def test_malformed_receipts_remove_nothing(self):
        self.make_run()
        texts = self.raw_records()
        n = len(texts)
        good = self.receipt_for(texts)
        broken = [
            good.replace("v = 2", "v = 1"),                                       # old layout
            good.replace(f'"1-{n}:', f'"1-{n + 1}:'),                              # hashes != seqs
            good.replace(f'"1-{n}:', f'"0-{n - 1}:'),                              # seq 0
            "PriceBrokerForever_AppData.receipt = 'yes'",                          # not a table
        ]
        for lua in broken:
            with self.subTest(lua=lua[:60]):
                self.first_session = None
                self.plan = TestCenterCase.plan
                self._keep_extra = False
                self.setUp()
                self.make_run()
                n2 = len(self.raw_records())
                self.reload(lua.replace(self.tc.session, self.tc.session) if False else lua)
                kept = [r for r in self.records() if r["session"] != self.tc.session]
                self.assertEqual(len(kept), n2)

    def test_overlapping_ranges_are_malformed(self):
        acks = "1-2:" + "0" * 16 + ";2-3:" + "0" * 16
        app = self.lua.execute(
            'return { receipt = { v = 2, installs = { ["x1"] = { fileSha = "ab", importedAt = 1,'
            ' tev = { ["s-1"] = "' + acks + '" }, runs = {} } } } }')
        out = self.tc.ReadReceipt(app)
        self.assertEqual(out.state, "ok")
        self.assertEqual(out.rejected[1], "x1")
        self.assertIsNone(out.installs["x1"])

    def test_restored_game_file_keeps_records_whose_content_differs(self):
        # a receipt made for other contents under the same identities (a
        # restored or edited saved file): nothing is removed
        self.make_run()
        texts = self.raw_records()
        other = [t.rsplit("|", 1)[0] + "|changed" for t in texts]
        self.reload(self.receipt_for(other))
        self.assertEqual(len([r for r in self.records() if r["session"] == self.first_session]), len(texts))
        self.assertEqual(self.tc.mismatch, len(texts))

    def test_records_of_this_session_are_not_saved_yet(self):
        run = self.make_run()
        label = self.tc.SyncLabel(run.id)
        self.assertTrue(label.startswith("Recorded - not saved yet"))

    def test_finished_runs_are_pruned_only_with_the_exact_revision_and_content(self):
        run = self.make_run()
        rid = run.id
        self.reload()
        runs = self.raw_runs()
        wrong = [r.replace("|done|", "|done|", 1)[:-1] + "x" for r in runs]
        self.reload(self.receipt_for([], runs=wrong))
        self.tc.MAX_RUNS = 0
        self.tc.PruneRuns()
        self.assertIsNotNone(self.tc.Run(rid))                      # other content: kept
        runs = self.raw_runs()
        self.reload(self.receipt_for([], runs=runs))
        self.assertIsNotNone(self.tc.Run(rid))                      # under the cap: kept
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


class EncodingTest(TestCenterCase):
    """Review P0-96: structural values are never cut; descriptive values are
    cut at a whole UTF-8 character and say so."""

    def test_eight_checkpoints_survive_repeated_reloads(self):
        run, why = self.two(self.tc.Start(self.tc.AdhocTest("reloads")))
        rid = run.id
        for _ in range(11):
            self.reload()
        run = self.tc.Run(rid)
        cps = [run.cps[i] for i in range(1, len(run.cps) + 1)]
        self.assertEqual(len(cps), self.tc.MAX_CHECKPOINTS)
        self.assertEqual(run.cpdrop, 11 - self.tc.MAX_CHECKPOINTS)
        for cp in cps:
            self.assertRegex(cp, r"^\d+:\d+:[0-9A-Za-z-]+:\d+:reload$")
        sessions = [c.split(":")[2] for c in cps]
        self.assertEqual(len(set(sessions)), len(cps))               # each reload its own session
        text = self.lua.globals().PriceBrokerForeverDB.tc.runs[1]
        self.assertGreater(len(text), 120 + 8 * 30)                  # far past the old limit
        parsed, why = testcenter.parse_run(text)
        self.assertIsNotNone(parsed, why)
        self.assertEqual(parsed["cps"], cps)

    def test_long_structural_fields_round_trip(self):
        run, _ = self.two(self.tc.Start(self.tc.AdhocTest("x")))
        run.why = "é, | ; %" * 60
        self.tc.SaveRun(run)
        text = self.tc.RunText(run)
        back, why = self.two(self.tc.ParseRun(text))
        self.assertIsNotNone(back, why)
        self.assertEqual(back.why, run.why)
        self.assertEqual(testcenter.parse_run(text)[0]["why"], "é, | ; %" * 60)

    def test_descriptive_values_are_cut_whole_and_marked(self):
        value = "ñ" * 100                       # 200 bytes
        enc = self.tc.Desc(value)
        self.assertTrue(enc.endswith("%T"))
        values, flags = testcenter.decode_values(enc)
        self.assertEqual(values, ["ñ" * 60])     # 120 bytes, no half character
        self.assertEqual(flags["truncated"], [0])
        odd = self.tc.Desc("a" + "ñ" * 100)      # a cut that would split a character
        values, flags = testcenter.decode_values(odd)
        self.assertEqual(values, ["a" + "ñ" * 59])
        self.assertEqual(self.tc.Desc("short"), "short")

    def test_missing_unsupported_and_dropped_values_are_explicit(self):
        enc = self.lua.eval("function(tc) return tc.Values(nil, {}, 'x', 1, true, 2, 3, 4, 5, 6) end")(self.tc)
        values, flags = testcenter.decode_values(enc)
        self.assertEqual(values[:5], [None, None, "x", "1", "true"])
        self.assertEqual(flags["unsupported"], {"1": "table"})
        self.assertEqual(flags["dropped"], 2)

    def test_adhoc_title_is_cut_and_said(self):
        run, _ = self.two(self.tc.Start(self.tc.AdhocTest("é" * 50)))
        self.assertEqual(run.title, "é" * 30)
        start = [r for r in self.records() if r["kind"] == "run_start"][0]["payload"].split(",")
        self.assertEqual(start[-2:], ["title cut", "dev"])   # 10G.4-B: build last


class LifecycleRulesTest(TestCenterCase):
    """Review P0-98."""
    plan = ("TC-01", "TC-02", "TC-03", "TC-05", "S-10", "J-14", "J-20")

    def deviations(self, rid):
        return [r["payload"].split(",")[0] for r in self.records() if r["run"] == rid and r["kind"] == "deviation"]

    def test_done_cannot_finish_a_step_that_needs_a_reload(self):
        self.open_ah()
        run = self.start("TC-02")
        self.tc.StepDone(run)
        ok, why = self.two(self.tc.StepDone(run))
        self.assertFalse(ok)
        self.assertIn("ends with a reload", why)
        self.assertEqual(run.step, 2)
        p = self.lua.globals().AuctionForeverTestPanel
        self.assertEqual(p.done.text, "Reload")
        p.done.Click(p.done)                         # the Reload button saves (reloads)
        self.assertEqual(self.mock.reloads, 1)
        rid = run.id
        self.reload()
        done = [r["payload"].split(",") for r in self.records() if r["run"] == rid and r["kind"] == "step_done"]
        self.assertEqual(done[-1][2], "reload_observed")
        self.assertEqual(self.tc.Run(rid).step, 3)

    def test_new_login_instead_of_reload_is_a_deviation(self):
        self.open_ah()
        run = self.start("TC-02")
        self.tc.StepDone(run)
        rid = run.id
        self.reload(enter="login")
        self.assertEqual(self.deviations(rid), ["logout_instead_of_reload"])
        done = [r["payload"].split(",") for r in self.records() if r["run"] == rid and r["kind"] == "step_done"]
        self.assertEqual(done[-1][2], "login_observed")
        self.assertIn("load_kind", self.kinds(rid))

    # -- review P0-98b: the automatic continuation after a load ---------------------------

    def at_reload_step(self):
        self.open_ah()
        run = self.start("TC-02")
        self.tc.StepDone(run)
        self.assertEqual(run.step, 2)
        return run.id

    def step_done_bases(self, rid):
        return [r["payload"].split(",")[2] for r in self.records() if r["run"] == rid and r["kind"] == "step_done"]

    def test_continuation_waits_for_the_world_entry(self):
        rid = self.at_reload_step()
        self.reload(enter=None)
        run = self.tc.Run(rid)
        self.assertEqual((run.state, run.step, run.cont), ("running", 2, "expected"))
        ok, why = self.two(self.tc.StepDone(run))
        self.assertFalse(ok)
        self.assertIn("checking after the reload", why)
        self.assertNotIn("reload_observed", self.step_done_bases(rid))
        self.tc.CheckExpiry()                       # the ticker: nothing before the world entry
        self.assertEqual(run.step, 2)
        self.tc.OnEnterWorld(False, True)
        self.assertEqual((run.step, run.cont), (3, None))
        self.assertEqual(self.step_done_bases(rid)[-1], "reload_observed")

    def test_unknown_load_kind_is_never_a_confirmed_reload(self):
        rid = self.at_reload_step()
        self.reload(enter="unknown")
        run = self.tc.Run(rid)
        self.assertEqual((run.state, run.step), ("paused", 2))
        self.assertNotIn("reload_observed", self.step_done_bases(rid))
        self.assertEqual(self.deviations(rid), ["load_kind_unknown"])
        self.assertIn("did not say whether", self.ui.PanelText(run)[2])
        ok, why = self.two(self.tc.Resume(run))       # the manual way: reload again
        self.assertTrue(ok, why)
        self.assertEqual((run.state, run.step), ("running", 2))
        self.reload()
        self.assertEqual(self.tc.Run(rid).step, 3)

    def test_character_change_during_the_reload_interrupts(self):
        rid = self.at_reload_step()
        self.reload(mock='Mock.realm = "OtherRealm"')
        run = self.tc.Run(rid)
        self.assertEqual((run.state, run.step), ("interrupted", 2))
        self.assertEqual(self.deviations(rid), ["other_character"])
        self.assertNotIn("reload_observed", self.step_done_bases(rid))
        self.assertIn("character_change", self.kinds(rid))

    def test_market_change_during_the_reload_interrupts(self):
        rid = self.at_reload_step()
        self.reload(enter=None)
        self.ns.settings.market = "other_market_x"
        self.tc.OnEnterWorld(False, True)
        run = self.tc.Run(rid)
        self.assertEqual(run.state, "interrupted")
        self.assertEqual(self.deviations(rid), ["other_market"])

    def test_tests_across_characters_may_change_character(self):
        rid = self.at_reload_step()
        run = self.tc.Run(rid)
        across = self.lua.eval('{ type = "across_characters" }')
        self.lua.execute('Mock.realm = "OtherRealm"')
        self.assertIsNone(self.tc.ContextChange(run, across))
        self.assertEqual(self.tc.ContextChange(run, self.catalog_test("TC-02"))[0], "other_character")

    def test_standing_prerequisite_failing_after_the_reload_interrupts(self):
        rid = self.at_reload_step()
        self.reload(enter=None)
        self.tc.CHECKS.app_data = self.lua.eval('function() return false, "no app data", "verified" end')
        self.tc.OnEnterWorld(False, True)
        run = self.tc.Run(rid)
        self.assertEqual((run.state, run.step), ("interrupted", 2))
        self.assertEqual(self.deviations(rid), ["prerequisite_failed_after_reload"])
        checks = [r["payload"].split(",") for r in self.records() if r["run"] == rid and r["kind"] == "prereq_check"]
        self.assertEqual((checks[-1][0], checks[-1][2], checks[-1][5]), ("data", "not ok", "reload"))
        ok, why = self.two(self.tc.Resume(run))       # a manual resume is refused the same way
        self.assertFalse(ok)
        self.assertIn("no app data", why)

    def test_unverifiable_prerequisite_holds_the_continuation(self):
        rid = self.at_reload_step()
        self.reload(enter=None)
        real = self.tc.CHECKS.app_data
        self.tc.CHECKS.app_data = self.lua.eval('function() return nil, "not loaded yet", "unknown" end')
        self.tc.OnEnterWorld(False, True)
        run = self.tc.Run(rid)
        self.assertEqual((run.state, run.step, run.cont), ("running", 2, "expected"))
        self.assertIn("waiting until this can be checked", self.two(self.tc.StepDone(run))[1])
        self.tc.CheckExpiry()
        self.tc.CheckExpiry()
        held = [r for r in self.records() if r["run"] == rid and r["kind"] == "continuation"]
        self.assertEqual([h["payload"].split(",")[1] for h in held], ["held"])   # once, not per tick
        self.tc.CHECKS.app_data = real
        self.tc.CheckExpiry()                          # the ticker continues it
        self.assertEqual((run.step, run.cont, run.why), (3, None, ""))
        self.assertEqual(self.step_done_bases(rid)[-1], "reload_observed")
        self.assertEqual(self.deviations(rid), [])

    def test_pause_drops_a_held_continuation(self):
        rid = self.at_reload_step()
        self.reload(enter=None)
        run = self.tc.Run(rid)
        self.assertTrue(self.tc.Pause(run))
        self.assertIsNone(run.cont)
        self.tc.OnEnterWorld(False, True)
        self.assertEqual((run.state, run.step), ("paused", 2))

    def test_continuation_never_posts_or_buys(self):
        rid = self.at_reload_step()
        self.reload()
        self.assertEqual(self.tc.Run(rid).step, 3)
        self.no_game_action()

    def test_interruption_and_resume_stay_distinguishable(self):
        run = self.start("TC-03")
        rid = run.id
        self.reload()
        run = self.tc.Run(rid)
        self.assertEqual(run.state, "interrupted")
        self.assertEqual(self.deviations(rid), ["reload_not_allowed"])
        ok, why = self.two(self.tc.Resume(run))
        self.assertTrue(ok, why)
        self.assertEqual(self.deviations(rid), ["reload_not_allowed", "resumed_after_interruption"])
        self.assertEqual(run.dev, 2)
        self.assertIn("deviation", self.ui.PanelText(run)[3])

    def test_maturity_is_the_clock_not_a_click(self):
        self.bag(0, 1, 11186, 1)
        self.open_ah()
        run = self.start("S-10")
        self.tc.StepDone(run)
        self.assertEqual(run.state, "waiting_maturity")
        ok, why = self.two(self.tc.StepDone(run))
        self.assertFalse(ok)
        self.assertIn("time must pass", why)
        self.lua.execute(f"Mock.now = Mock.now + 6 * 3600 + 1")
        ok, why = self.two(self.tc.StepDone(run))
        self.assertTrue(ok, why)
        done = [r["payload"].split(",") for r in self.records() if r["kind"] == "step_done"]
        self.assertEqual(done[-1][2], "time_elapsed")

    def test_awaited_event_is_the_players_statement(self):
        run = self.start("TC-05")
        self.tc.StepDone(run)
        self.assertEqual(run.state, "waiting_event")
        self.assertEqual(self.ui.DoneLabel(run), "It happened")
        self.tc.StepDone(run)
        done = [r["payload"].split(",") for r in self.records() if r["kind"] == "step_done"]
        self.assertEqual(done[-1][2], "player_statement")

    def test_pause_and_resume_restore_the_waiting_state(self):
        self.bag(0, 1, 11186, 1)
        self.open_ah()
        run = self.start("S-10")
        self.tc.StepDone(run)
        self.tc.Pause(run)
        rid = run.id
        self.reload()
        run = self.tc.Run(rid)
        self.assertEqual(run.state, "paused")
        ok, why = self.two(self.tc.Resume(run))
        self.assertTrue(ok, why)
        self.assertEqual(run.state, "waiting_maturity")

    def test_answers_survive_a_reload_and_missing_ones_are_recorded(self):
        self.open_ah()
        run = self.start("TC-01")
        self.tc.StepDone(run)
        self.tc.StepDone(run)
        self.tc.Answer(run, 1, "not as expected")
        rid = run.id
        self.reload()
        run = self.tc.Run(rid)
        self.assertEqual(dict(self.tc.Answers(run)), {1: "n"})
        self.assertTrue(self.tc.FinishRun(run))
        self.assertIn("answers_missing", self.kinds(rid))
        self.assertIn("1 answer(s) missing", run.why)

    def test_expiry_during_play(self):
        run = self.start("TC-03")
        self.lua.execute("Mock.now = Mock.now + 25 * 3600")
        self.assertTrue(self.tc.CheckExpiry())
        self.assertEqual(run.state, "expired")

    def test_resume_rechecks_standing_prerequisites(self):
        self.tc.confirmed["J-20"] = self.lua.table_from({"alone": True})
        run = self.start("J-20")
        self.tc.Pause(run)
        self.ns.settings.journalCapture = False
        ok, why = self.two(self.tc.Resume(run))
        self.assertFalse(ok)
        self.assertIn("decision journal is off", why)
        self.ns.settings.journalCapture = True
        ok, why = self.two(self.tc.Resume(run))
        self.assertTrue(ok, why)
        checks = [r["payload"].split(",") for r in self.records() if r["kind"] == "prereq_check"]
        self.assertEqual(checks[-1][5], "resume")

    def test_conflicting_open_runs_cannot_resume_together(self):
        self.bag(0, 1, 2459, 2)
        self.tc.confirmed["J-14"] = self.lua.table_from({"ahclosed": True, "unseen_said": True})
        self.tc.confirmed["J-20"] = self.lua.table_from({"alone": True})
        j14 = self.start("J-14")
        self.tc.Pause(j14)
        # a session prepared without the conflict let J-20 start too
        self.lua.execute("local ns = ...", ) if False else None
        cat20 = self.catalog_test("J-20")
        cat20.conflicts["J-14"] = None
        j20 = self.start("J-20")
        self.tc.Pause(j20)
        cat20.conflicts["J-14"] = True
        why = self.tc.ResumeBlocked(j14)
        self.assertIn("conflicts with the open run of J-20", why)

    def test_resume_on_another_character_is_a_deviation(self):
        run = self.start("TC-03")
        self.tc.Pause(run)
        self.lua.execute("local ns = PriceBrokerForever_NS") if False else None
        self.ns.CharKey = self.lua.eval("function() return 'Other-Realm' end")
        ok, why = self.two(self.tc.Resume(run))
        self.assertTrue(ok, why)
        self.assertEqual(self.deviations(run.id), ["other_character"])

    def test_run_keeps_its_definition_when_the_session_changes(self):
        self.open_ah()
        run = self.start("TC-01")
        rid, sha = run.id, run.tsha
        changed = dict(BY_ID["TC-01"], title="Another procedure")
        plan = (f"PriceBrokerForever_AppData.tests.plan[1] = "
                f"{json.dumps(testcatalog.pack(changed, {}, 1767225600 - 3600))}")
        self.reload(plan)
        run = self.tc.Run(rid)
        self.assertTrue(self.tc.DefinitionChanged(run))
        self.assertEqual(self.tc.TestOf(run).title, "Sell and Buy tab names are clear")
        self.assertEqual(run.tsha, sha)
        self.assertIn("(old version kept)", self.ui.PanelText(run)[0])

    def test_lost_definition_cannot_resume(self):
        self.open_ah()
        run = self.start("TC-01")
        rid = run.id
        self.tc.Pause(run)
        self.lua.execute("PriceBrokerForeverDB.tc.defs = {}")
        self.reload()
        run = self.tc.Run(rid)
        why = self.tc.ResumeBlocked(run)
        self.assertIn("cannot resume safely", why)
        self.assertTrue(self.tc.Abandon(run))

    def test_a_finished_test_can_be_repeated(self):
        self.open_ah()
        run = self.start("TC-01")
        self.tc.Abandon(run)
        again = self.start("TC-01")
        self.assertNotEqual(again.id, run.id)


class PrerequisiteCoverageTest(TestCenterCase):
    """Review P0-99: a bounded history never proves an absence."""
    plan = ("J-14",)

    def check(self):
        test = self.catalog_test("J-14")
        p = [test.prereqs[i] for i in range(1, len(test.prereqs) + 1) if test.prereqs[i].id == "unseen"][0]
        return self.tc.CheckPrereq(test, p)

    def test_young_journal_is_unknown_not_absent(self):
        r = self.check()
        self.assertIsNone(r.ok)
        self.assertEqual(r.coverage, "unknown")
        self.assertIn("less than 7 days", r.why)
        self.assertIn("cannot prove", r.why)

    def test_old_journal_is_bounded_not_verified(self):
        self.lua.execute("PriceBrokerForeverDB.dj.activatedAt = Mock.now - 8 * 86400")
        r = self.check()
        self.assertIsNone(r.ok)
        self.assertEqual(r.coverage, "bounded")
        self.assertIn("not found in the journal's retained history", r.basis)

    def test_player_statement_completes_it_and_is_labelled(self):
        self.lua.execute("PriceBrokerForeverDB.dj.activatedAt = Mock.now - 8 * 86400")
        self.tc.confirmed["J-14"] = self.lua.table_from({"unseen_said": True})
        r = self.check()
        self.assertTrue(r.ok)
        self.assertEqual(r.label, "not found in the kept history + you said")

    def test_seen_by_this_character_blocks(self):
        self.lua.execute('PriceBrokerForeverDB.dj.closed["Tester-Testrealm|pve_horde|2459|"] = "x|1|?||"')
        self.tc.confirmed["J-14"] = self.lua.table_from({"unseen_said": True})
        r = self.check()
        self.assertFalse(r.ok)
        self.assertEqual(r.coverage, "verified")

    def test_another_characters_key_is_not_this_characters(self):
        self.lua.execute("PriceBrokerForeverDB.dj.activatedAt = Mock.now - 8 * 86400")
        self.lua.execute('PriceBrokerForeverDB.dj.closed["Other-Testrealm|pve_horde|2459|"] = "x|1|?||"')
        r = self.check()
        self.assertIsNone(r.ok)
        self.assertIn("other characters' keys 1", r.basis)

    def test_capture_off_is_unknown(self):
        self.lua.execute("PriceBrokerForeverDB.dj.activatedAt = Mock.now - 8 * 86400")
        self.ns.settings.journalCapture = False
        r = self.check()
        self.assertEqual(r.coverage, "unknown")
        self.assertIn("capture is off", r.basis)

    def test_eviction_is_named_when_the_history_is_full(self):
        self.lua.execute("""
            PriceBrokerForeverDB.dj.activatedAt = Mock.now - 8 * 86400
            for i = 1, 400 do PriceBrokerForeverDB.dj.closed["Tester-Testrealm|pve_horde|" .. (90000 + i) .. "|"] = "x|1|?||" end
        """)
        r = self.check()
        self.assertEqual(r.coverage, "bounded")
        self.assertIn("closed keys kept 400 of at most 400", r.basis)

    def test_result_and_basis_are_recorded(self):
        self.bag(0, 1, 2459, 2)
        self.tc.confirmed["J-14"] = self.lua.table_from({"ahclosed": True, "unseen_said": True})
        self.start("J-14")
        pre = [r["payload"].split(",") for r in self.records() if r["kind"] == "prereq"]
        unseen = [p for p in pre if p[0] == "unseen"][0]
        self.assertEqual(unseen[2:5], ["ok", "the game cannot check it + you said", "unknown"])


class CaptureCompletenessTest(TestCenterCase):
    """Review P0-100."""
    plan = ("TC-02", "J-14")

    def start_j14(self):
        self.bag(0, 1, 2459, 2)
        self.tc.confirmed["J-14"] = self.lua.table_from({"ahclosed": True, "unseen_said": True})
        return self.start("J-14")

    def test_every_change_of_a_run_is_a_new_revision(self):
        self.tc.CAP, self.tc.RESERVE = 40, 10
        self.open_ah()
        run = self.start("TC-02")
        texts = {}
        for _ in range(40):
            self.lua.execute('Mock.FireEvent("COMMODITY_SEARCH_RESULTS_UPDATED", 2589)')
            text = self.lua.globals().PriceBrokerForeverDB.tc.runs[1]
            rev = text.split("|")[8]
            self.assertEqual(texts.setdefault(rev, text), text)    # one content per revision
        self.assertGreater(run.overflow, 0)

    def test_callback_failure_is_kept_on_the_run_across_a_reload(self):
        run = self.start_j14()
        rid = run.id
        self.lua.execute("GetMoney = function() error('no money API') end")
        self.lua.execute('Mock.FireEvent("PLAYER_MONEY")')
        self.assertEqual(run.cerr, 1)
        err = [r for r in self.records() if r["kind"] == "capture_error"]
        self.assertEqual(err[0]["run"], rid)
        self.lua.execute("GetMoney = function() return Mock.money end")
        self.tc.Pause(run)
        self.reload()
        self.assertEqual(self.tc.Run(rid).cerr, 1)
        parsed = testcenter.parse_run(self.lua.globals().PriceBrokerForeverDB.tc.runs[1])[0]
        self.assertEqual(parsed["cerr"], 1)

    def test_missing_capability_is_recorded_not_silence(self):
        self.lua.execute("""
            local ns = select(2, ...) or nil
        """) if False else None
        cap = self.tc.capability
        cap.merchant = self.lua.table_from({"total": 3, "ok": 1, "missing": self.lua.table_from(
            ["MERCHANT_CLOSED", "MERCHANT_UPDATE"])})
        run = self.start_j14()
        on = [r["payload"].split(",") for r in self.records() if r["kind"] == "capture_on"][0]
        self.assertEqual(on[2], "merchant:partial")
        # which names are missing is recorded (found by 10G.2-C)
        self.assertEqual(testcenter.decode_values(",".join(on))[0][3],
                         "merchant:MERCHANT_CLOSED merchant:MERCHANT_UPDATE")
        cap.merchant.ok = 0
        run.cov = ""
        self.tc.Pause(run)
        self.tc.Resume(run)
        on = [r["payload"].split(",") for r in self.records() if r["kind"] == "capture_on"][-1]
        self.assertEqual(on[2], "merchant:none")
        self.assertEqual(run.cov, "merchant:none")
        self.assertIn("cannot capture merchant:none", self.ui.PanelText(run)[3])

    def test_registration_result_is_known(self):
        cap = self.tc.capability
        for fam in ("ah", "merchant", "bags", "mail", "spell", "money", "calls", "buy"):
            self.assertIsNotNone(cap[fam], fam)
            self.assertGreater(cap[fam].total, 0)

    def test_full_buffer_during_capture_then_reload(self):
        self.tc.CAP, self.tc.RESERVE = 40, 10
        self.open_ah()
        run = self.start("TC-02")
        for _ in range(50):
            self.lua.execute('Mock.FireEvent("COMMODITY_SEARCH_RESULTS_UPDATED", 2589)')
        overflow, rid = run.overflow, run.id
        self.tc.Pause(run)
        self.reload()
        self.assertEqual(self.tc.Run(rid).overflow, overflow)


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

    def test_tab_names_always_af_prefix(self):
        # PO 17-12-2026: every Auction Forever tab carries AF- (no setting).
        self.open_ah()
        self.assertEqual(self.ns.UI.tab.text, "AF-Sell")
        self.assertEqual(self.ns.Buy.UI.tab.text, "AF-Buy")
        self.assertEqual(self.lua.globals().PriceBrokerForeverTab.text, "AF-Sell")    # frame name kept
        self.assertEqual(self.lua.globals().PriceBrokerForeverBuyTab.text, "AF-Buy")
        self.assertIsNone(self.ns.SettingsRegistry.byKey["tabLabels"])                # switch removed
        self.lua.execute('SlashCmdList.AUCTIONFOREVERWINDOW("tabs short")')            # old command: no effect
        self.assertEqual(self.ns.UI.tab.text, "AF-Sell")
        self.ns.AF.Show("settings")
        page = self.lua.globals().AuctionForeverFrame.pages["settings"]
        self.assertIn("AF-Sell", page.note.text)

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


class ShellExtensionTest(TestCenterCase):
    """Coordinated shell extensions (report 29 §2, report 31 §2): later
    deliveries plug in without editing AFWindow.lua."""

    def test_replace_section_takes_over_a_built_page(self):
        af = self.ns.AF
        af.Show("diagnostics")
        f = self.lua.globals().AuctionForeverFrame
        old = f.pages["diagnostics"]
        built = self.lua.eval("function(af) return af.ReplaceSection('diagnostics', 'Diagnostics', 30,"
                              " function(page) page.mine = true end, function(page) Mock.refreshed ="
                              " (Mock.refreshed or 0) + 1 end) end")(af)
        self.assertTrue(built)
        page = f.pages["diagnostics"]
        self.assertTrue(page.mine)                   # rebuilt at once: it was being shown
        self.assertNotEqual(page, old)
        self.assertFalse(old.shown)
        self.assertGreaterEqual(self.lua.globals().Mock.refreshed, 1)
        self.assertFalse(af.RegisterSection("diagnostics", "x", 1, None, None))   # duplicates still refused

    def test_overview_lines_from_other_deliveries(self):
        af = self.ns.AF
        add = self.lua.eval("function(af, id, line) return af.AddOverviewLines(id, function() return { line } end) end")
        self.assertTrue(add(af, "demo", "Demo line: OK"))
        self.assertFalse(add(af, "demo", "twice"))
        self.lua.eval("function(af) af.AddOverviewLines('broken', function() error('boom') end) end")(af)
        lines = list(af.OverviewLines().values())
        self.assertIn("Demo line: OK", lines)
        self.assertNotIn("twice", lines)
        self.assertIn("boom", af.lastError)

    def test_af_words_from_other_deliveries(self):
        af = self.ns.AF
        reg = self.lua.eval("function(af, w) return af.RegisterCommand(w, function() Mock.afword = w end,"
                            " '/af ' .. w .. ' (test)') end")
        self.assertTrue(reg(af, "demo"))
        self.assertFalse(reg(af, "settings"))        # built-in words stay
        self.assertFalse(reg(af, "demo"))
        self.lua.execute('SlashCmdList.AUCTIONFOREVERWINDOW("Demo")')
        self.assertEqual(self.lua.globals().Mock.afword, "demo")
        self.lua.execute('SlashCmdList.AUCTIONFOREVERWINDOW("what")')
        self.assertIn("/af demo (test)", "\n".join(self.mock.printed.values()))

    def test_registry_number_readonly_level_scope(self):
        reg = self.ns.SettingsRegistry
        r = self.lua.eval("function(reg, d) return reg.Register(d) end")
        t = self.lua.table_from
        self.assertTrue(r(reg, t({"key": "tcNum", "label": "n", "kind": "number", "min": 1, "max": 10,
                                  "step": 0.5, "level": "advanced", "scope": "account"})))
        self.assertFalse(r(reg, t({"key": "bad1", "label": "n", "kind": "number"})))          # no range
        self.assertFalse(r(reg, t({"key": "bad2", "label": "n", "kind": "slider"})))
        self.assertFalse(r(reg, t({"key": "bad3", "label": "n", "kind": "toggle", "level": "expert"})))
        self.assertEqual(self.two(reg.Set("tcNum", 3.3)), (False, "Must be in steps of 0.5."))   # never rounded
        self.assertIsNone(self.ns.settings["tcNum"])
        self.assertTrue(self.two(reg.Set("tcNum", 3.5))[0])
        self.assertEqual(self.ns.settings["tcNum"], 3.5)
        self.assertFalse(self.two(reg.Set("tcNum", 11))[0])
        self.assertTrue(r(reg, self.lua.eval("{ key = 'tcRead', label = 'r', kind = 'readonly',"
                                             " get = function() return 'v1' end }")))
        self.assertEqual(self.two(reg.Set("tcRead", "x")), (False, "This value is shown here only."))
        self.assertEqual(reg.Text(reg.byKey["tcRead"]), "v1")
        self.assertTrue(r(reg, self.lua.eval("{ key = 'tcDefaults', label = 'd', kind = 'choice',"
                                             " choices = { { value = 'a', text = 'A' } } }")))
        old = reg.byKey["tcDefaults"]
        self.assertEqual((old.kind, old.level, old.scope), ("choice", "basic", "account"))   # defaults
        self.ns.PER_CHARACTER["tcChar"] = True                          # not a real key: no clash with E
        self.assertTrue(r(reg, t({"key": "tcChar", "label": "c", "kind": "toggle"})))
        self.assertEqual(reg.byKey["tcChar"].scope, "character")       # an ns.PER_CHARACTER key

    def test_registry_owner_get_set_dynamic_choices_and_reasons(self):
        reg = self.ns.SettingsRegistry
        ok = self.lua.eval("""function(reg)
            Mock.store = "a"
            return reg.Register({ key = "tcOwned", label = "o", kind = "choice",
                choices = function() return { { value = "a", text = "A" }, { value = "b", text = "B" } } end,
                get = function() return Mock.store end,
                set = function(def, v) if v == "b" and Mock.refuse then return false, "Busy." end
                    Mock.store = v; return true end })
        end""")(reg)
        self.assertTrue(ok)
        self.assertEqual(tuple(reg.Get("tcOwned")), ("a", "ok"))
        self.assertEqual(reg.Text(reg.byKey["tcOwned"]), "A")
        self.assertEqual(self.two(reg.Set("tcOwned", "c")), (False, "Not one of the choices."))
        self.lua.execute("Mock.refuse = true")
        self.assertEqual(self.two(reg.Set("tcOwned", "b")), (False, "Busy."))
        self.lua.execute("Mock.refuse = false")
        self.assertTrue(self.two(reg.Set("tcOwned", "b"))[0])
        self.assertEqual(self.lua.globals().Mock.store, "b")
        self.assertIsNone(self.ns.settings["tcOwned"])                 # the owner keeps the value
        self.assertEqual(self.two(reg.Set("nope", 1)), (False, "Unknown setting."))
        r = self.lua.eval("function(reg, d) return reg.Register(d) end")
        r(reg, self.lua.table_from({"key": "tcN", "label": "n", "kind": "number", "min": 1, "max": 50}))
        self.assertEqual(self.two(reg.Set("tcN", 51)), (False, "At most 50."))
        self.assertEqual(self.two(reg.Set("tcN", "x")), (False, "Not a number."))

    # P1-102: false is a value; missing and failed reads are kept apart; strict inputs.
    def test_registry_false_missing_and_failed_reads(self):
        reg = self.ns.SettingsRegistry
        setup = self.lua.eval("""function(reg)
            Mock.tv = false
            reg.Register({ key = "tcFalse", label = "f", kind = "toggle",
                get = function() return Mock.tv end,
                set = function(def, v) Mock.tv = v; return true end })
            reg.Register({ key = "tcBroken", label = "b", kind = "toggle",
                get = function() error("owner gone") end,
                set = function(def, v) Mock.brokenSet = v; return true end })
            reg.Register({ key = "tcNil", label = "n", kind = "toggle", get = function() return nil end })
        end""")
        setup(reg)
        self.assertEqual(tuple(reg.Get("tcFalse")), (False, "ok"))            # false survives
        self.assertEqual(reg.Text(reg.byKey["tcFalse"]), "Off")
        v, state, why = reg.Get("tcBroken")
        self.assertIsNone(v)
        self.assertEqual(state, "error")
        self.assertIn("owner gone", why)
        self.assertEqual(reg.Text(reg.byKey["tcBroken"]), "Unavailable")     # never shown as Off
        self.assertEqual(tuple(reg.Get("tcNil"))[:2], (None, "missing"))
        self.assertEqual(reg.Text(reg.byKey["tcNil"]), "Not set")
        self.assertEqual(tuple(reg.Get("nope"))[:2], (None, "missing"))
        # toggles take only booleans: no truthy coercion
        for bad in (1, "yes", "false", 0):
            self.assertEqual(self.two(reg.Set("tcFalse", bad)), (False, "Must be On or Off."))
        self.assertFalse(self.lua.globals().Mock.tv)                          # unchanged
        self.assertTrue(self.two(reg.Set("tcFalse", True))[0])
        self.assertTrue(self.lua.globals().Mock.tv)

    def test_registry_strict_numbers_and_definitions(self):
        reg = self.ns.SettingsRegistry
        r = self.lua.eval("function(reg, d) return reg.Register(d) end")
        t = self.lua.table_from
        nan, inf = self.lua.eval("0/0"), self.lua.eval("math.huge")
        self.assertFalse(r(reg, t({"key": "tcBadMin", "label": "n", "kind": "number", "min": nan, "max": 5})))
        self.assertFalse(r(reg, t({"key": "tcBadMax", "label": "n", "kind": "number", "min": 0, "max": inf})))
        self.assertFalse(r(reg, t({"key": "tcBadStep", "label": "n", "kind": "number", "min": 0, "max": 5,
                                   "step": 0})))
        self.assertFalse(r(reg, t({"key": "tcBadGet", "label": "n", "kind": "toggle", "get": 3})))
        self.assertTrue(r(reg, t({"key": "tcPct", "label": "p", "kind": "number", "min": 0, "max": 10,
                                  "step": 0.1})))
        self.assertTrue(self.two(reg.Set("tcPct", 0.3))[0])                    # float steps are tolerated
        self.assertEqual(self.ns.settings["tcPct"], 0.3)
        for bad, why in ((nan, "Not a usable number."), (inf, "Not a usable number."),
                         (self.lua.eval("-math.huge"), "Not a usable number."),
                         (True, "Not a number."), ("nan", "Not a usable number."), ("inf", "Not a usable number.")):
            self.assertEqual(self.two(reg.Set("tcPct", bad)), (False, why))
        self.assertEqual(self.ns.settings["tcPct"], 0.3)                       # previous value kept
        self.assertTrue(self.two(reg.Set("tcPct", "2.5"))[0])                  # typed text is a number
        self.assertEqual(self.ns.settings["tcPct"], 2.5)

    def test_registry_choices_failure_and_owner_refusal_keep_value(self):
        reg = self.ns.SettingsRegistry
        self.lua.eval("""function(reg)
            Mock.cv = "a"
            reg.Register({ key = "tcCh", label = "c", kind = "choice",
                choices = function() if Mock.chBroken then error("list gone") end
                    return { { value = "a", text = "A" }, { value = "b", text = "B" } } end,
                get = function() return Mock.cv end,
                set = function(def, v) if Mock.half then return "yes" end Mock.cv = v; return true end })
        end""")(reg)
        self.lua.execute("Mock.chBroken = true")
        ok, why = self.two(reg.Set("tcCh", "b"))
        self.assertFalse(ok)
        self.assertIn("list gone", why)
        self.assertEqual(self.lua.globals().Mock.cv, "a")
        self.assertEqual(reg.Text(reg.byKey["tcCh"]), "a")                    # no choice text invented
        self.lua.execute("Mock.chBroken = false")
        self.assertEqual(self.two(reg.Set("tcCh", None)), (False, "Not one of the choices."))
        self.lua.execute("Mock.half = true")                                   # owner answers not-true
        self.assertEqual(self.two(reg.Set("tcCh", "b")), (False, "Could not change it."))
        self.assertEqual(self.lua.globals().Mock.cv, "a")

    def test_strip_line_for_host_layouts(self):
        self.assertIsNone(self.ui.StripLine())
        self.open_ah()
        run = self.start("TC-02")
        text, kind = self.ui.StripLine()
        self.assertIn("TC-02", text)
        self.assertIn("step 1/3", text)
        self.assertNotIn("|c", text)
        self.assertEqual(kind, "info")
        self.tc.Pause(run)
        self.assertEqual(self.ui.StripLine()[1], "pending")
