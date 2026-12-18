"""Runs the addon's Lua code against a fake WoW API (needs `pip install lupa`).

Run from the repository root:  python -m unittest discover -s addon/tests
"""

import sys
import unittest
from pathlib import Path

from lupa import lua51

ADDON = Path(__file__).resolve().parents[1] / "AuctionForeverScanner"
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ADDON.parent / "reader"))

import scan_reader  # noqa: E402


def toc_files():
    files = []
    for line in (ADDON / "AuctionForeverScanner.toc").read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            files.append(line)
    return files


def toc_version():
    for line in (ADDON / "AuctionForeverScanner.toc").read_text().splitlines():
        if line.startswith("## Version:"):
            return line.split(":", 1)[1].strip()
    return None


class AddonTestCase(unittest.TestCase):
    """Loads the addon into a fresh Lua state with the fake WoW API."""

    def setUp(self):
        self.lua = lua51.LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute((HERE / "wow_mock.lua").read_text())
        self.lua.globals().Mock.metadata = self.lua.table_from({"Version": toc_version()})
        self.ns = self.lua.table()
        for name in toc_files():
            chunk = self.lua.eval(
                "function(code, name) return assert(loadstring(code, name)) end"
            )((ADDON / name).read_text(), name)
            chunk("AuctionForeverScanner", self.ns)
        self.mock = self.lua.globals().Mock
        self.lua.execute('Mock.FireEvent("ADDON_LOADED", "AuctionForeverScanner")')

    def db(self):
        return self.lua.globals().AuctionForeverScannerDB


class AddonTest(AddonTestCase):
    # helpers -------------------------------------------------------------

    def set_auctions(self, count, missing_every=0):
        self.lua.execute(
            f"""
            Mock.auctions = {{}}
            for i = 1, {count} do
                Mock.auctions[i] = {{
                    itemID = 1000 + i, count = 2, buyout = 500 * i, minBid = 100,
                    owner = "Seller" .. i,
                    hasAllInfo = not ({missing_every} > 0 and i % {missing_every} == 0),
                }}
            end
            """
        )

    def open_ah(self):
        self.lua.execute('Mock.FireEvent("AUCTION_HOUSE_SHOW"); Mock.RunTimers()')

    def tick(self, seconds, times=1):
        for _ in range(times):
            self.lua.execute(f"Mock.Tick({seconds})")

    def db(self):
        return self.lua.globals().AuctionForeverScannerDB

    def run_scan(self, count=50, missing_every=0):
        self.set_auctions(count, missing_every)
        self.open_ah()
        self.assertTrue(self.ns.Scanner.Start(self.ns.Scanner, False))
        self.tick(1)
        self.lua.execute('Mock.FireEvent("REPLICATE_ITEM_LIST_UPDATE")')
        self.tick(1, times=400)

    # tests ---------------------------------------------------------------

    def test_full_scan_saves_every_auction(self):
        self.run_scan(count=50)
        scans = self.db().scans
        self.assertEqual(len(scans), 1)
        scan = scans[1]
        self.assertEqual(scan.status, "complete")
        self.assertEqual(scan.auctionCount, 50)
        self.assertEqual(scan.house, "Alliance")
        self.assertEqual(scan.region, "eu")
        self.assertEqual(self.mock.replicateCalls, 1)
        rows = scan.auctionChunks[1].split("\n")
        self.assertEqual(len(rows), 50)
        self.assertEqual(rows[0], "1001;item:1001::::::12722;2;100;1;500;0;2;1;10;Seller1;0")
        self.assertGreaterEqual(scan.finishedAt, scan.startedAt)

    def test_rows_are_read_in_batches(self):
        self.set_auctions(100)
        self.open_ah()
        self.ns.Scanner.Start(self.ns.Scanner, False)
        self.lua.execute('Mock.FireEvent("REPLICATE_ITEM_LIST_UPDATE")')
        self.tick(1, times=2)  # settle
        self.tick(0.016)       # first reading frame
        self.assertEqual(self.ns.Scanner.state, "reading")
        self.assertLess(self.ns.Scanner.nextIndex, 100)

    def printed(self):
        return list(self.mock.printed.values())

    def test_load_message_has_name_and_version(self):
        # 2.0.0: one line: loaded + version + what is saved + what was freed (Imported.lua).
        self.assertEqual(len(self.printed()), 1)
        self.assertIn("Auction Forever Scanner|r v" + toc_version() + " (build dev) loaded - 0 scans saved",
                      self.printed()[0])
        self.assertIn("Nothing freed yet", self.printed()[0])

    def test_console_shows_start_progress_and_end(self):
        self.run_scan(count=200)
        lines = self.printed()[1:]
        self.assertIn("Scan started for the Alliance auction house", lines[0])
        self.assertIn("Received 200 auctions", lines[1])
        progress = [line for line in lines if "Scan progress:" in line]
        # At most one line per 10% step (a big batch can skip a step).
        self.assertTrue(1 <= len(progress) <= 9)
        percents = [int(line.split("progress: ")[1].split("%")[0]) for line in progress]
        self.assertEqual(percents, sorted(percents))
        self.assertEqual(len({p // 10 for p in percents}), len(percents))
        self.assertIn("Scan saved: 200 auctions", lines[-1])
        self.assertIn("Send it to the app now?", lines[-1])

    def test_diag_reports_scan_and_asks_the_server_nothing(self):
        # Phase 0 PR 3: /afs diag only reads (no ReplicateItems, no new scan).
        self.run_scan(count=50)
        calls = self.mock.replicateCalls
        scans = len(self.db().scans)
        before = len(self.printed())
        self.lua.execute('SlashCmdList.AUCTIONFOREVERSCANNER("diag")')
        lines = self.printed()[before:]
        text = "\n".join(lines)
        self.assertIn("Diagnostics (reads only", lines[0])
        self.assertIn("Version " + toc_version() + " (build dev), saved file format 2.", text)
        self.assertIn("Auction house open (Alliance house)", text)
        self.assertIn("Scanner: idle. Full scan available in 8:", text)
        self.assertIn("The game holds 50 full scan rows now.", text)
        self.assertIn(": complete, Alliance house", text)
        self.assertIn("Last scan rows: 50 expected, 50 saved, 0 unreadable, 0 without full item data.", text)
        self.assertIn("Saved: 1 scans (1 with every auction, limit 3), 0 mail results (limit 5000).", text)
        self.assertIn("Not yet written to disk: 1 scans, 0 mail results", text)
        self.assertEqual(self.mock.replicateCalls, calls)
        self.assertEqual(len(self.db().scans), scans)
        self.assertEqual(self.db().scans[1].expected, 50)
        self.assertEqual(self.db().scans[1].holes, 0)

    def test_diag_with_nothing_saved_and_closed_house(self):
        self.lua.execute('SlashCmdList.AUCTIONFOREVERSCANNER("diag")')
        text = "\n".join(self.printed()[1:])
        self.assertIn("Auction house closed.", text)
        self.assertIn("No scan saved.", text)
        self.assertNotIn("full scan rows now", text)
        self.assertEqual(self.mock.replicateCalls, 0)

    def test_cooldown_blocks_second_scan(self):
        self.run_scan(count=5)
        self.assertFalse(self.ns.Scanner.Start(self.ns.Scanner, False))
        self.assertEqual(self.mock.replicateCalls, 1)
        self.tick(15 * 60)
        self.assertTrue(self.ns.Scanner.Start(self.ns.Scanner, False))
        self.assertEqual(self.mock.replicateCalls, 2)

    def test_scan_needs_open_auction_house(self):
        self.set_auctions(5)
        self.assertFalse(self.ns.Scanner.Start(self.ns.Scanner, False))
        self.assertEqual(self.mock.replicateCalls, 0)

    def test_closing_auction_house_aborts(self):
        self.set_auctions(5)
        self.open_ah()
        self.ns.Scanner.Start(self.ns.Scanner, False)
        self.lua.execute('Mock.FireEvent("AUCTION_HOUSE_CLOSED")')
        scan = self.db().scans[1]
        self.assertEqual(scan.status, "aborted")
        self.assertIsNone(scan.auctionChunks)
        self.assertEqual(self.ns.Scanner.state, "idle")

    def test_no_answer_asks_again_then_times_out(self):
        self.set_auctions(5)
        self.open_ah()
        self.ns.Scanner.Start(self.ns.Scanner, False)
        self.tick(1, times=130)
        # Still waiting after 2 minutes, and the request was repeated.
        self.assertEqual(self.ns.Scanner.state, "waiting")
        self.assertEqual(self.mock.replicateCalls, 3)
        self.tick(10, times=90)
        scan = self.db().scans[1]
        self.assertEqual(scan.status, "failed")
        self.assertIn("Auctionator", scan.reason)
        # A failed request does not start the 15 minutes.
        self.assertEqual(self.ns.CooldownLeft(), 0)

    def test_late_answer_after_retries_is_saved(self):
        self.set_auctions(0)
        self.open_ah()
        self.ns.Scanner.Start(self.ns.Scanner, False)
        self.tick(1, times=200)
        self.set_auctions(30)  # the server answers, no event needed
        self.tick(1, times=50)
        scan = self.db().scans[1]
        self.assertEqual(scan.status, "complete")
        self.assertEqual(scan.auctionCount, 30)
        self.assertGreater(self.ns.CooldownLeft(), 14 * 60)

    def test_trigger_is_saved_and_printed(self):
        self.set_auctions(5)
        self.open_ah()
        self.ns.Scanner.Start(self.ns.Scanner, False, "the /afs scan command")
        self.assertIn("Scan started by the /afs scan command", self.printed()[-1])
        self.lua.execute('Mock.FireEvent("REPLICATE_ITEM_LIST_UPDATE")')
        self.tick(1, times=50)
        self.assertEqual(self.db().scans[1].trigger, "the /afs scan command")

    def test_other_addon_full_scan_is_detected_and_reused(self):
        self.set_auctions(0)
        self.open_ah()
        # Another addon (e.g. Auctionator) gets a full scan.
        self.set_auctions(40)
        self.lua.execute('Mock.FireEvent("REPLICATE_ITEM_LIST_UPDATE")')
        self.assertIn("Another addon", self.printed()[-1])
        self.assertGreater(self.ns.CooldownLeft(), 14 * 60)
        # Item cache events with the same count are not a new scan.
        before = len(self.printed())
        self.lua.execute('Mock.FireEvent("REPLICATE_ITEM_LIST_UPDATE")')
        self.assertEqual(len(self.printed()), before)
        self.tick(60)
        self.assertTrue(self.ns.Scanner.Start(self.ns.Scanner, False))
        self.assertEqual(self.mock.replicateCalls, 0)
        self.tick(1, times=50)
        scan = self.db().scans[1]
        self.assertEqual(scan.status, "complete")
        self.assertEqual(scan.auctionCount, 40)
        self.assertEqual(scan.dataSource, "other addon")
        # The same data is not saved twice.
        self.assertFalse(self.ns.Scanner.Start(self.ns.Scanner, False))

    def test_old_other_addon_scan_is_not_reused(self):
        self.set_auctions(0)
        self.open_ah()
        self.set_auctions(40)
        self.lua.execute('Mock.FireEvent("REPLICATE_ITEM_LIST_UPDATE")')
        self.tick(6 * 60)
        self.assertFalse(self.ns.Scanner.Start(self.ns.Scanner, False))
        self.assertIn("Another addon", self.printed()[-1])

    def test_missing_item_data_is_retried(self):
        self.set_auctions(20, missing_every=5)
        self.open_ah()
        self.ns.Scanner.Start(self.ns.Scanner, False)
        self.lua.execute('Mock.FireEvent("REPLICATE_ITEM_LIST_UPDATE")')
        self.tick(1, times=10)
        self.assertEqual(self.ns.Scanner.state, "resolving")
        # The game finishes loading the items.
        self.lua.execute("for _, a in ipairs(Mock.auctions) do a.hasAllInfo = true end")
        self.tick(1, times=3)
        scan = self.db().scans[1]
        self.assertEqual(scan.status, "complete")
        self.assertEqual(scan.missingInfoCount, 0)
        self.assertEqual(scan.auctionChunks[1].split("\n")[4], "1005;item:1005::::::12722;2;100;1;2500;0;2;1;10;Seller5;0")

    def test_neutral_auctioneer_is_blackwater(self):
        self.lua.execute("Mock.npcFaction = nil")
        self.run_scan(count=3)
        self.assertEqual(self.db().scans[1].house, "Blackwater")

    def test_manual_house_override(self):
        self.db().settings.houseOverride = "Horde"
        self.run_scan(count=3)
        self.assertEqual(self.db().scans[1].house, "Horde")
        self.assertEqual(self.db().scans[1].houseSource, "manual")

    def test_old_scans_keep_only_summary(self):
        self.db().settings.keepFullScans = 2
        self.db().settings.keepHistory = 3
        for _ in range(4):
            self.run_scan(count=3)
            self.lua.execute('Mock.FireEvent("AUCTION_HOUSE_CLOSED")')
            self.tick(15 * 60)
        scans = self.db().scans
        self.assertEqual(len(scans), 3)
        self.assertIsNotNone(scans[1].auctionChunks)
        self.assertIsNotNone(scans[2].auctionChunks)
        self.assertIsNone(scans[3].auctionChunks)
        self.assertTrue(scans[3].rowsDropped)

    def test_rows_are_packed_in_chunks(self):
        # One string per row made files the game could not load (Lua allows
        # 262,143 different constants per chunk): rows are packed instead.
        self.ns.CHUNK_ROWS = 40
        self.run_scan(count=100)
        chunks = self.db().scans[1].auctionChunks
        self.assertEqual([len(chunks[i].split("\n")) for i in (1, 2, 3)], [40, 40, 20])
        self.assertIsNone(chunks[4])
        self.assertEqual(self.db().formatVersion, 2)

    def test_default_keeps_three_full_scans(self):
        self.assertEqual(self.db().settings.keepFullScans, 3)

    def reload(self, db, check=None):
        """Starts the addon again with these saved variables (as after /reload)."""
        g = self.lua.globals()
        g.AuctionForeverScannerDB = db
        g.AuctionForeverScannerCheck = check
        self.ns.InitDB()

    def test_old_format_scans_are_packed_and_old_default_lowered(self):
        old = self.lua.eval("""{
            formatVersion = 1, settings = { keepFullScans = 10, cooldownSeconds = 900 },
            scans = { { id = "1-Horde", status = "complete", auctions = { "a", "b", "c" } } },
            mailResults = {} }""")
        self.reload(old)
        scan = self.db().scans[1]
        self.assertIsNone(scan.auctions)
        self.assertEqual(scan.auctionChunks[1], "a\nb\nc")
        self.assertEqual(self.db().settings.keepFullScans, 3)
        self.assertFalse(self.ns.loadFailed)

    def test_lost_saved_data_is_reported(self):
        self.run_scan(count=3)
        self.lua.execute('Mock.FireEvent("PLAYER_LOGOUT")')
        check = self.lua.globals().AuctionForeverScannerCheck
        self.assertEqual(check.savedScans, 1)
        # The game could not read the account file: the addon starts empty.
        self.reload(None, check)
        self.assertTrue(self.ns.loadFailed)
        self.assertEqual(len(self.db().scans), 0)
        # A new character (no check yet) with no data: nothing to report.
        self.reload(None, None)
        self.assertFalse(self.ns.loadFailed)

    def test_window_lists_scans(self):
        self.run_scan(count=7)
        frame = self.lua.globals().AuctionForeverScannerFrame
        self.assertTrue(frame.shown)
        # 10G.2-F3: the history is in the expanded view.
        self.ns.UI.Show(self.ns.UI, True)
        row = frame.rows[1]
        self.assertEqual(row.cells[3].text, "7")
        self.assertIn("[OK] Complete", row.cells[4].text)
        self.assertIn("[!] Not sent", row.cells[5].text)

    def test_window_shows_failed_scan_readably(self):
        self.open_ah()
        self.ns.Scanner.scan = self.lua.table_from({"startedAt": 1, "house": "Horde", "status": "running"})
        self.ns.Scanner.rows = self.lua.table()
        self.ns.Scanner.missing = self.lua.table()
        self.ns.Scanner.total = 0
        self.ns.Scanner.Finish(self.ns.Scanner, "failed", "The server sent no data.")
        self.assertEqual(self.ns.Scanner.messageKind, "error")
        self.ns.UI.Show(self.ns.UI, True)
        frame = self.lua.globals().AuctionForeverScannerFrame
        self.assertIn("[X] Failed", frame.rows[1].cells[4].text)
        self.assertIn("Nothing to import", frame.rows[1].cells[5].text)
        self.assertIn("[X] Failed", str(frame.status.text))

    def test_api_for_price_broker_strip(self):
        """2.0.0: Price Broker shows the scanner as a strip through this API."""
        api = self.lua.globals().AuctionForeverScanner_API
        status = api.Status()
        self.assertIsNone(status.lastFullAt)
        self.assertFalse(status.unsent)
        self.run_scan(count=7)
        status = api.Status()
        self.assertEqual((status.lastFullCount, status.lastFullHouse), (7, "Alliance"))
        self.assertTrue(status.unsent)
        self.assertGreater(status.cooldownLeft, 0)
        self.assertFalse(status.busy)
        self.assertEqual(api.CycleHouse(), "Alliance")
        self.assertEqual(api.Status().houseSource, "manual")
        self.assertTrue(api.SendToApp())
        self.assertTrue(self.mock.reloaded)

    def test_no_window_when_price_broker_shows_the_strip(self):
        self.lua.execute("PriceBrokerForever_ScannerStrip = true")
        self.open_ah()
        frame = self.lua.globals().AuctionForeverScannerFrame
        self.assertTrue(frame is None or not frame.shown)
        self.lua.execute('SlashCmdList.AUCTIONFOREVERSCANNER("")')   # /afs still opens it
        self.assertTrue(self.lua.globals().AuctionForeverScannerFrame.shown)

    def test_send_button_is_named_for_the_app(self):
        # 10G.2-F3: offered only when something waits in game memory.
        self.run_scan(count=3)
        frame = self.lua.globals().AuctionForeverScannerFrame
        texts = self.lua.eval("""(function() local o = {}
            for _, f in ipairs(Mock.frames) do
              local t = rawget(f, "text")
              if type(t) == "string" then o[#o + 1] = t end
            end
            return table.concat(o, "|") end)()""").split("|")
        self.assertIn("Send to the app", texts)
        self.assertNotIn("Write file (reload UI)", texts)
        self.assertTrue(frame.shown)

    def test_saved_file_round_trip(self):
        self.run_scan(count=30)
        text = "\nAuctionForeverScannerDB = " + self.lua.eval(
            "Mock.Serialize(AuctionForeverScannerDB)") + "\n"
        scans = scan_reader.load_scans_from_text(text)
        self.assertEqual(len(scans), 1)
        scan = scans[0]
        self.assertTrue(scan.is_complete)
        self.assertEqual(scan.auction_count, 30)
        self.assertEqual(len(scan.auctions), 30)
        first = scan.auctions[0]
        self.assertEqual(first.item_id, 1001)
        self.assertEqual(first.unit_buyout, 250)
        self.assertEqual(first.owner, "Seller1")


if __name__ == "__main__":
    unittest.main()
