"""The TSM bridge: Price Broker Forever's TSM.lua and the OribosExchange
addon that hands its prices to TradeSkillMaster as OERealm / OERegion.

Run from the repository root:  python -m unittest discover -s addon/tests
"""

import unittest
from pathlib import Path

from test_price_broker import BrokerTestCase

BRIDGE = Path(__file__).resolve().parents[1] / "OribosExchange"
LINK = "|cffffffff|Hitem:%d::::::::60:::::|h[Item]|h|r"


def bridge_toc():
    files, meta = [], {}
    for line in (BRIDGE / "OribosExchange.toc").read_text().splitlines():
        line = line.strip()
        if line.startswith("##"):
            k, _, v = line[2:].partition(":")
            meta[k.strip()] = v.strip()
        elif line and not line.startswith("#"):
            files.append(line)
    return files, meta


class TsmBridgeTest(BrokerTestCase):
    def setUp(self):
        super().setUp()
        files, _meta = bridge_toc()
        for name in files:
            chunk = self.lua.eval("function(code, name) return assert(loadstring(code, name)) end")(
                (BRIDGE / name).read_text(), name)
            chunk("OribosExchange", self.lua.table())

    def info(self, item_id, reuse=False):
        code = "local t = {market = 1, region = 2}; return OEMarketInfo([[%s]], %s)" % (
            LINK % item_id, "t" if reuse else "nil")
        result = self.lua.execute(code)
        return result.market, result.region

    def test_toc(self):
        files, meta = bridge_toc()
        self.assertEqual(files, ["Bridge.lua"])
        self.assertEqual(meta["Interface"], "16001")
        self.assertEqual(meta["Dependencies"], "PriceBrokerForever")
        self.assertTrue(meta["Version"])

    def test_app_price_and_floor(self):
        # pve_horde 2589: p8 = 1000, floor = 800; default "Sell within" 8 h.
        self.assertEqual(self.info(2589), (1000, 800))

    def test_sell_within_setting(self):
        self.run_lua("PriceBrokerForeverDB.settings.sellWithin = 2")
        self.assertEqual(self.info(2589)[0], 1200)

    def test_unknown_item_clears_reused_table(self):
        self.assertEqual(self.info(999999, reuse=True), (None, None))

    def test_no_floor(self):
        # 2592 has only p24 and no floor.
        self.assertEqual(self.info(2592), (3000, None))

    def test_own_faction_not_auctioneer(self):
        # At a neutral auctioneer TSM still gets the player's faction market
        # (TSM caches values for the whole session).
        self.run_lua('Mock.npcFaction = nil; Mock.npcExists = true')
        self.assertEqual(self.info(2589), (1000, 800))

    def test_manual_market_and_off(self):
        SlashCmd = "SlashCmdList.PRICEBROKERFOREVER(%r)"
        self.run_lua(SlashCmd % "tsm pvp_horde")
        self.assertEqual(self.info(2589), (2000, 1800))
        self.run_lua(SlashCmd % "tsm off")
        self.assertEqual(self.info(2589), (None, None))
        self.run_lua(SlashCmd % "tsm on")
        self.run_lua(SlashCmd % "tsm auto")
        self.assertEqual(self.info(2589), (1000, 800))
        printed = "\n".join(self.mock.printed.values())
        self.assertIn("TSM prices: OERealm = app price, OERegion = app floor, PvE Horde market.",
                      printed)

    def test_load_message(self):
        self.run_lua('Mock.FireEvent("PLAYER_LOGIN")')
        printed = "\n".join(self.mock.printed.values())
        self.assertIn("Price Broker TSM bridge|r v", printed)
        self.assertIn("loaded - ", printed)
        self.assertIn("TradeSkillMaster is not loaded", printed)

    def test_no_price_broker(self):
        self.run_lua("PriceBrokerForever_TSM = nil")
        self.assertEqual(self.info(2589), (None, None))


if __name__ == "__main__":
    unittest.main()
