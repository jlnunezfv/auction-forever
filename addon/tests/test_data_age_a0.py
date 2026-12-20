"""PR A0 (report 45 F9): the age of the app's prices in Price Broker Forever.

The age is that of the newest auction scan behind a market's prices
(markets[m].marketSnapshotAt). A file of an app before PR A0 (no
snapshotTimes) only says when it was written: that old behaviour is kept,
labelled "exported ... ago". A file that states scan times but not this
market's, or a market without a statistics time, has an unknown age: never
shown as fresh.

Run from the repository root:  python -m unittest discover -s addon/tests
"""
import unittest

import test_price_broker as tpb

NOW = "Mock.now"
DAY = 86400

NEW_FILE = """
PriceBrokerForever_AppData = {
  formatVersion = 1, generatedAt = Mock.now - 60, snapshotTimes = true, region = "eu",
  homeMarket = "pve_horde", realms = {}, suffixes = {},
  fields = { "p2", "p8", "p24", "floor", "p50", "max", "grade", "vel", "stack" },
  markets = {
    pve_horde = { name = "PvE Horde", dataAt = Mock.now - 120, marketSnapshotAt = Mock.now - 3 * 86400,
      computedAt = Mock.now - 120, publishedAt = Mock.now - 100,
      items = { [2589] = { 1200, 1000, 900, 800, 1000, 1500, "A", 10, 20 } }, variants = {} },
    pvp_horde = { name = "PvP Horde", dataAt = Mock.now - 120, marketSnapshotAt = Mock.now - 600,
      items = { [2589] = { 2200, 2000, 1900, 1800, 2000, 2500, "A", 3, 20 } }, variants = {} },
    pve_alliance = { name = "PvE Alliance", dataAt = Mock.now - 120,
      items = { [2589] = { 700, 600, 500, 400, 600, 900, "B", 1, 20 } }, variants = {} },
  },
}
"""


class AgeCase(tpb.BrokerTestCase):
    app_data = NEW_FILE

    def age(self, market, app="PriceBrokerForever_AppData"):
        return self.lua.eval(f"function() local a, k, at = PriceBrokerForever_NS_Data.MarketAgeOf({app},"
                             f" '{market}', Mock.now) return a, k, at end")()

    def setUp(self):
        super().setUp()
        self.lua.globals().PriceBrokerForever_NS_Data = self.ns.Data
        self.now = self.lua.eval(NOW)

    def bar(self, market=None):
        app = self.lua.eval("PriceBrokerForever_AppData")
        return self.ns.UI.DataAgeText("M", app, None, self.now, market)


class NewFileTest(AgeCase):
    def test_age_is_the_scan_not_the_run_nor_the_file(self):
        self.assertEqual(self.age("pve_horde"), (3 * DAY, "scan", self.now - 3 * DAY))
        self.assertEqual(self.age("pvp_horde"), (600, "scan", self.now - 600))

    def test_old_scans_are_stale_whatever_the_file_and_run_times(self):
        self.assertIn("[!] prices 3 days old", self.bar("pve_horde"))
        self.assertEqual(self.bar("pvp_horde"), "M  ·  prices 10 min old")

    def test_a_market_without_its_scan_time_is_unknown_not_fresh(self):
        self.assertEqual(self.age("pve_alliance"), (None, "unknown", None))
        self.assertIn("[?] prices of unknown age", self.bar("pve_alliance"))
        self.assertEqual(self.age("pve_neutral"), (None, "unknown", None))   # not in the file

    def test_load_line_uses_the_current_markets_scan(self):
        self.assertIn("loaded - |cffff8040prices 3 days old (PvE Horde)|r", self.mock.printed[1])

    def test_pbf_report_shows_each_time_apart(self):
        self.lua.execute('SlashCmdList.PRICEBROKERFOREVER("")')
        printed = "\n".join(self.mock.printed.values())
        self.assertIn("Data of PvE Horde: newest scan ", printed)
        self.assertIn("(3 days ago); statistics computed ", printed)
        self.assertIn("(2 min ago), published ", printed)
        self.assertIn("; file written ", printed)
        self.assertIn("; loaded ", printed)
        self.assertIn("The prices are more than a day old", printed)

    def test_diag_warns_on_old_scans_even_with_a_new_file(self):
        out = self.ns.DiagUI.Issues()
        issues = {out[i].id: out[i] for i in range(1, len(out) + 1)}
        self.assertIn("appdata.stale", issues)
        self.assertIn("3 days old", issues["appdata.stale"].what)

    def test_buy_tab_header_uses_the_entrys_market(self):
        entry = self.lua.table_from
        blocks = self.ns.Buy.InfoBlocks(entry({"itemID": 2589, "suffix": "", "market": "pvp_horde"}),
                                        self.now)
        self.assertEqual(blocks[1].right, "PvP Horde, data 10 min old")
        blocks = self.ns.Buy.InfoBlocks(entry({"itemID": 2589, "suffix": "", "market": "pve_alliance"}),
                                        self.now)
        self.assertEqual(blocks[1].right, "PvE Alliance, data age ?")

    def test_ticket_note_for_unknown_age(self):
        _notes, text = self.ns.UI.TicketNotes(self.lua.table_from({"ageKnown": False, "quantity": 1,
                                                            "settings": self.ns.settings}))
        self.assertIn("[?] The age of the app's prices is unknown", text)


class FreshScanTest(AgeCase):
    app_extra = "PriceBrokerForever_AppData.markets.pve_horde.marketSnapshotAt = Mock.now - 1800"

    def test_a_recent_scan_is_not_stale(self):
        self.assertEqual(self.bar(), "M  ·  prices 30 min old")
        self.assertIn("loaded - prices 30 min old (PvE Horde) - ", self.mock.printed[1])
        out = self.ns.DiagUI.Issues()
        self.assertNotIn("appdata.stale", [out[i].id for i in range(1, len(out) + 1)])


class UnknownCurrentMarketTest(AgeCase):
    app_extra = "PriceBrokerForever_AppData.markets.pve_horde.marketSnapshotAt = nil"

    def test_unknown_is_flagged_on_load_and_in_diag(self):
        self.assertIn("|cffff8040prices of unknown age (PvE Horde)|r", self.mock.printed[1])
        out = self.ns.DiagUI.Issues()
        self.assertIn("appdata.stale", [out[i].id for i in range(1, len(out) + 1)])
        self.lua.execute('SlashCmdList.PRICEBROKERFOREVER("")')
        printed = "\n".join(self.mock.printed.values())
        self.assertIn("newest scan unknown", printed)
        self.assertIn("The age of the prices of PvE Horde is unknown", printed)


class OldFileTest(AgeCase):
    """A Data.lua of an app before PR A0: no snapshotTimes, no marketSnapshotAt."""
    app_data = tpb.APP_DATA

    def test_old_behaviour_kept_and_labelled(self):
        self.assertEqual(self.age("pve_horde"), (7200, "file", self.now - 7200))
        self.assertEqual(self.bar(), "M  ·  prices exported 2.0 h ago")
        self.assertIn("loaded - prices exported 2.0 h ago (PvE Horde)", self.mock.printed[1])

    def test_old_file_stale_as_before(self):
        self.lua.execute("Mock.now = Mock.now + 3 * 86400")
        self.now = self.lua.eval(NOW)
        self.assertIn("[!] prices exported 3 days ago", self.bar())

    def test_old_file_market_without_statistics_time_is_unknown(self):
        self.lua.execute("PriceBrokerForever_AppData.markets.pve_horde.dataAt = 0")
        self.assertEqual(self.age("pve_horde"), (None, "unknown", None))


if __name__ == "__main__":
    unittest.main()


class DiagReportTest(AgeCase):
    def test_report_line_names_the_age_in_full_words(self):
        """Review of PR A0, P2-1: the third value of MarketAge (the time) no
        longer reaches AgeWords' `short` parameter."""
        report = self.ns.DiagUI.Report(self.now)
        self.assertIn("prices of PvE Horde 3 days old.", report)
        self.assertNotIn("data 3 days old", report)
