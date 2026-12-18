"""Tests for freeing what the app imported (Imported.lua). Needs `pip install lupa`."""

import sys
import unittest
from pathlib import Path

from lupa import lua51

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_addon import ADDON, HERE, toc_files, toc_version  # noqa: E402

DAY = 86400

SAVED = """
AuctionForeverScannerDB = {
  formatVersion = 2,
  settings = {},
  scans = {
    { id = "300-Horde", house = "Horde", startedAt = 300, auctionCount = 2,
      auctionChunks = { "1;item:1;1;1;1;1;0;2;1;1;A;0\\n2;item:2;1;1;1;1;0;2;1;1;B;0" } },
    { id = "200-Horde", house = "Horde", startedAt = 200, auctionCount = 1,
      auctionChunks = { "1;item:1;1;1;1;1;0;2;1;1;A;0" } },
    { id = "100-Horde", house = "Horde", startedAt = 100, auctionCount = 1, rowsDropped = true },
  },
  mailResults = {
    { mailKey = "K1", signature = "S1", receivedAt = NOW - 2 * 86400, character = "Jose",
      realm = "R", region = "eu", outcome = "sold", money = 900, itemName = "Linen" },
    { mailKey = "K2", signature = "S2", receivedAt = NOW - 40 * 86400, character = "Jose",
      realm = "R", region = "eu", outcome = "expired", itemName = "Wool" },
    { mailKey = "K3", signature = "S3", receivedAt = NOW - 1 * 86400, character = "Jose",
      realm = "R", region = "eu", outcome = "sold", money = 50, itemName = "Silk" },
    { mailKey = "K1", signature = "S1", receivedAt = NOW - 2 * 86400, character = "Other",
      realm = "R", region = "eu", outcome = "won", itemName = "Linen" },
  },
}
"""

NOTE = """
AuctionForeverScanner_Imported = {
  formatVersion = 1, writtenAt = NOW - 60, prune = PRUNE,
  scans = { "300-Horde", "100-Horde", "999-Alliance" },
  mails = { ["Jose"] = { "K1", "K2" } },
}
"""


class ImportedTest(unittest.TestCase):
    def setUp(self):
        pass

    def load(self, saved=True, note=True, prune="true", version=1):
        lua = lua51.LuaRuntime(unpack_returned_tuples=True)
        self.lua = lua
        lua.execute((HERE / "wow_mock.lua").read_text())
        lua.globals().Mock.metadata = lua.table_from({"Version": toc_version()})
        lua.execute("NOW = time()")
        if saved:
            lua.execute(SAVED)
        if note:
            lua.execute(NOTE.replace("PRUNE", prune).replace("formatVersion = 1",
                                                             f"formatVersion = {version}"))
        self.ns = lua.table()
        for name in toc_files():
            chunk = lua.eval("function(code, name) return assert(loadstring(code, name)) end")(
                (ADDON / name).read_text(), name)
            chunk("AuctionForeverScanner", self.ns)
        self.mock = lua.globals().Mock
        lua.execute('Mock.FireEvent("ADDON_LOADED", "AuctionForeverScanner")')
        return lua.globals().AuctionForeverScannerDB

    def printed(self):
        return list(self.mock.printed.values())

    def test_frees_imported_scans_and_mails(self):
        db = self.load()
        scans = db.scans
        self.assertIsNone(scans[1].auctionChunks)        # imported
        self.assertTrue(scans[1].rowsImported)
        self.assertEqual(scans[1].auctionCount, 2)       # the summary stays
        self.assertIsNotNone(scans[2].auctionChunks)     # not imported yet: whole
        self.assertIsNone(scans[3].rowsImported)         # had no rows: untouched
        mails = list(db.mailResults.values())
        self.assertEqual(len(mails), 3)                  # K2 (40 days old) removed
        k1 = mails[0]
        self.assertTrue(k1.imported)
        self.assertEqual((k1.mailKey, k1.signature, k1.character, k1.realm), ("K1", "S1", "Jose", "R"))
        self.assertIsNone(k1.outcome)                    # details dropped
        self.assertIsNone(k1.money)
        self.assertEqual(mails[1].mailKey, "K3")         # not imported: whole
        self.assertEqual(mails[1].money, 50)
        self.assertEqual(mails[2].character, "Other")    # same key, other character: whole
        self.assertEqual(mails[2].outcome, "won")
        text = "\n".join(self.printed())
        self.assertIn("the auctions of 1 scans, 1 mail results trimmed, 1 removed", text)
        # The load line counts what is left.
        self.assertIn("loaded - 3 scans saved (1 with every auction), 3 mail results - Freed", text)
        self.assertIn("v" + toc_version() + " (build dev) loaded", text)

    def test_stub_is_removed_once_its_mail_is_gone(self):
        db = self.load()
        self.lua.execute("""
            AuctionForeverScanner_Imported = nil
            Mock.clock = Mock.clock + 40 * 86400
        """)
        result = self.ns.Imported.Prune(self.ns.Imported, db)
        self.assertEqual(result.mailsRemoved, 1)
        self.assertEqual([m.mailKey for m in db.mailResults.values()], ["K3", "K1"])

    def test_trimmed_mail_is_not_recorded_again(self):
        db = self.load()
        k1 = db.mailResults[1]
        # A mailbox visit sees the K1 mail again: the stub recognises it.
        self.assertTrue(self.ns.Mail.HasKey(self.ns.Mail, "K1"))
        self.assertEqual(k1.signature, "S1")
        self.assertEqual(k1.receivedAt, self.lua.globals().NOW - 2 * DAY)

    def test_no_note_keeps_everything(self):
        db = self.load(note=False)
        self.assertIsNotNone(db.scans[1].auctionChunks)
        self.assertEqual(len(list(db.mailResults.values())), 4)
        self.assertIn("Nothing freed yet", "\n".join(self.printed()))

    def test_switched_off_in_the_app(self):
        db = self.load(prune="false")
        self.assertIsNotNone(db.scans[1].auctionChunks)
        self.assertEqual(db.mailResults[1].outcome, "sold")
        self.assertIn("switched off", "\n".join(self.printed()))

    def test_note_from_a_newer_app(self):
        db = self.load(version=2)
        self.assertIsNotNone(db.scans[1].auctionChunks)
        self.assertIn("update Auction Forever Scanner", "\n".join(self.printed()))

    def test_second_load_has_nothing_new(self):
        self.load()
        db = self.lua.globals().AuctionForeverScannerDB
        result = self.ns.Imported.Prune(self.ns.Imported, db)
        self.assertEqual((result.scans, result.mailsTrimmed, result.mailsRemoved), (0, 0, 0))
        self.assertIn("Nothing new to free", self.ns.Imported.LoadText(self.ns.Imported, result))

    def test_toc_loads_the_note_first(self):
        toc = (ADDON / "AuctionForeverScanner.toc").read_text()
        self.assertIn("## OptionalDeps: AuctionForeverScanner_Imported", toc)


if __name__ == "__main__":
    unittest.main()
