"""Tests for addon/reader/scan_reader.py (no dependencies)."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "reader"))

import scan_reader  # noqa: E402

SAMPLE = r'''
AuctionForeverScannerDB = {
	["formatVersion"] = 1,
	["lastRequestAt"] = 1767225600,
	["rowFormat"] = "itemID;itemString;count;minBid;minIncrement;buyout;bidAmount;timeLeft;quality;level;owner;saleStatus",
	["scans"] = {
		{
			["auctionCount"] = 2,
			["auctions"] = {
				"2589;item:2589::::::;20;400;20;600;0;3;1;5;Jos\195\169-Forever;0", -- [1]
				"6268;item:6268::::::12722;1;9000;100;0;9500;1;2;22;;0", -- [2]
			},
			["character"] = "Tester",
			["finishedAt"] = 1767225700,
			["house"] = "Blackwater",
			["houseSource"] = "auctioneer",
			["id"] = "1767225600-Blackwater",
			["missingInfoCount"] = 0,
			["region"] = "eu",
			["startedAt"] = 1767225600,
			["status"] = "complete",
		}, -- [1]
		{
			["auctionCount"] = 0,
			["house"] = "Horde",
			["id"] = "1767220000-Horde",
			["reason"] = "The auction house was closed during the scan.",
			["startedAt"] = 1767220000,
			["status"] = "aborted",
		}, -- [2]
	},
	["settings"] = {
		["cooldownSeconds"] = 900,
		["houseOverride"] = "auto",
	},
}
'''


class ScanReaderTest(unittest.TestCase):
    def test_reads_scans_newest_first(self):
        scans = scan_reader.load_scans_from_text(SAMPLE)
        self.assertEqual([s.status for s in scans], ["complete", "aborted"])
        first = scans[0]
        self.assertEqual(first.house, "Blackwater")
        self.assertEqual(first.started_at, 1767225600)
        self.assertEqual(len(first.auctions), 2)
        self.assertIsNone(scans[1].auctions)

    def test_parses_rows(self):
        auctions = scan_reader.load_scans_from_text(SAMPLE)[0].auctions
        cloth = auctions[0]
        self.assertEqual(cloth.item_id, 2589)
        self.assertEqual(cloth.count, 20)
        self.assertEqual(cloth.unit_buyout, 30)
        self.assertEqual(cloth.owner, "José-Forever")
        bid_only = auctions[1]
        self.assertEqual(bid_only.item_string, "item:6268::::::12722")
        self.assertIsNone(bid_only.unit_buyout)
        self.assertEqual(bid_only.bid_amount, 9500)
        self.assertEqual(bid_only.owner, "")

    def test_rejects_unknown_format_version(self):
        with self.assertRaises(ValueError):
            scan_reader.load_scans_from_text(SAMPLE.replace('["formatVersion"] = 1', '["formatVersion"] = 99'))

    def test_reads_packed_rows_of_format_2(self):
        packed = SAMPLE.replace('["formatVersion"] = 1', '["formatVersion"] = 2').replace(
            '''["auctions"] = {
				"2589;item:2589::::::;20;400;20;600;0;3;1;5;Jos\\195\\169-Forever;0", -- [1]
				"6268;item:6268::::::12722;1;9000;100;0;9500;1;2;22;;0", -- [2]
			},''',
            '''["auctionChunks"] = {
				"2589;item:2589::::::;20;400;20;600;0;3;1;5;Jos\\195\\169-Forever;0\\n6268;item:6268::::::12722;1;9000;100;0;9500;1;2;22;;0", -- [1]
			},''')
        self.assertIn("auctionChunks", packed)
        auctions = scan_reader.load_scans_from_text(packed)[0].auctions
        self.assertEqual([a.item_id for a in auctions], [2589, 6268])
        self.assertEqual(auctions[0].owner, "José-Forever")

    def test_missing_variable_gives_no_scans(self):
        self.assertEqual(scan_reader.load_scans_from_text("OtherAddonDB = {}\n"), [])


if __name__ == "__main__":
    unittest.main()
