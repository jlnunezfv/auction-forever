"""Tests for the mailbox reader (Mail.lua). Needs `pip install lupa`."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_addon import AddonTestCase  # noqa: E402

import scan_reader  # noqa: E402

DAY = 86400


class MailTest(AddonTestCase):
    def set_mails(self, lua_list):
        self.lua.execute("Mock.mails = " + lua_list)

    def open_mailbox(self):
        self.lua.execute(
            'Mock.FireEvent("MAIL_SHOW"); Mock.FireEvent("MAIL_INBOX_UPDATE"); Mock.RunTimers()'
        )

    def results(self):
        return list(self.db().mailResults.values())

    SAMPLE = """{
        { sender = "Horde Auction House", subject = "Auction successful: Linen Cloth (20)",
          money = 9550, daysLeft = 29.5,
          invoice = { type = "seller", item = "Linen Cloth", player = "Buyerone",
                      bid = 0, buyout = 10000, deposit = 50, cut = 500, count = 20 } },
        { sender = "Horde Auction House", subject = "Auction expired: Copper Ore",
          daysLeft = 28, itemCount = 1, firstItemQuantity = 10,
          firstItemLink = "|cffffffff|Hitem:2770::::::::|h[Copper Ore]|h|r" },
        { sender = "Horde Auction House", subject = "Auction cancelled: Wool Cloth",
          daysLeft = 30, itemCount = 1, firstItemQuantity = 5,
          firstItemLink = "|cffffffff|Hitem:2592::::::::|h[Wool Cloth]|h|r" },
        { sender = "Blackwater Auction House", subject = "Outbid on Silk Cloth", money = 300, daysLeft = 30 },
        { sender = "Horde Auction House", subject = "Auction won: Mageweave Cloth",
          daysLeft = 29, itemCount = 1, firstItemQuantity = 1,
          firstItemLink = "|cffffffff|Hitem:4338::::::::|h[Mageweave Cloth]|h|r",
          invoice = { type = "buyer", item = "Mageweave Cloth", player = "Sellerx",
                      bid = 0, buyout = 700, deposit = 0, cut = 0, count = 1 } },
        { sender = "Thrall", subject = "Hi", money = 0, daysLeft = 30 },
        { sender = "Horde Auction House", subject = "Sale Pending: Linen Cloth", daysLeft = 30,
          invoice = { type = "seller_temp_invoice", item = "Linen Cloth", buyout = 10000 } },
    }"""

    def test_records_each_auction_mail_type(self):
        self.set_mails(self.SAMPLE)
        self.open_mailbox()
        results = {r.outcome: r for r in self.results()}
        self.assertEqual(sorted(results), ["cancelled", "expired", "outbid", "sold", "won"])
        sold = results["sold"]
        self.assertEqual(sold.buyout, 10000)
        self.assertEqual(sold.cut, 500)
        self.assertEqual(sold.deposit, 50)
        self.assertEqual(sold.money, 9550)
        self.assertEqual(sold.quantity, 20)
        self.assertEqual(sold.otherPlayer, "Buyerone")
        self.assertEqual(sold.house, "Horde")
        self.assertEqual(sold.receivedAt, self.mock.clock - DAY // 2)
        self.assertEqual(results["expired"].itemID, 2770)
        self.assertEqual(results["expired"].quantity, 10)
        self.assertEqual(results["cancelled"].itemID, 2592)
        self.assertEqual(results["outbid"].house, "Blackwater")
        self.assertEqual(results["outbid"].money, 300)
        self.assertEqual(results["won"].otherPlayer, "Sellerx")
        self.assertIn("Mailbox: recorded 5 new auction results", list(self.mock.printed.values())[-1])

    def test_same_mail_is_recorded_once(self):
        self.set_mails(self.SAMPLE)
        self.open_mailbox()
        # Later: the clock moved and the days left went down by the same amount.
        self.lua.execute("""
            Mock.clock = Mock.clock + 3600
            for _, m in ipairs(Mock.mails) do m.daysLeft = (m.daysLeft or 30) - 3600 / 86400 end
        """)
        self.open_mailbox()
        self.assertEqual(len(self.results()), 5)

    def test_identical_mails_get_their_own_record(self):
        mail = """{ sender = "Horde Auction House", subject = "Auction successful: Linen Cloth",
          money = 950, daysLeft = 29,
          invoice = { type = "seller", item = "Linen Cloth", player = "B", bid = 0,
                      buyout = 1000, deposit = 0, cut = 50, count = 1 } }"""
        self.set_mails("{" + mail + "," + mail + "}")
        self.open_mailbox()
        self.open_mailbox()
        results = self.results()
        self.assertEqual(len(results), 2)
        self.assertNotEqual(results[0].mailKey, results[1].mailKey)

    def test_taking_the_gold_or_items_does_not_record_the_mail_again(self):
        self.set_mails(self.SAMPLE)
        self.open_mailbox()
        # The gold of the sale and the items of the expired / cancelled mails taken.
        self.lua.execute("""
            for _, m in ipairs(Mock.mails) do
                m.money = 0; m.itemCount = 0; m.firstItemQuantity = nil; m.firstItemLink = nil
            end
        """)
        self.open_mailbox()
        self.assertEqual(len(self.results()), 5)

    def test_commodity_sale_price_is_the_bid(self):
        # WoW Forever: the buyout field of a commodity invoice holds the unit count.
        mail = """{ sender = "Horde Auction House", subject = "Auction successful: Wool Cloth (7)",
          money = 1270, daysLeft = 29,
          invoice = { type = "seller", item = "Wool Cloth", player = "B", bid = 1288,
                      buyout = 7, deposit = 46, cut = 64, count = 7 } }"""
        self.set_mails("{" + mail + "}")
        self.open_mailbox()
        text = "AuctionForeverScannerDB = " + self.lua.eval("Mock.Serialize(AuctionForeverScannerDB)") + "\n"
        sold = scan_reader.load_mail_results_from_text(text)[0]
        self.assertEqual((sold.gross, sold.net, round(sold.unit_price)), (1288, 1224, 184))

    def test_reader_loads_mail_results(self):
        self.set_mails(self.SAMPLE)
        self.open_mailbox()
        text = "AuctionForeverScannerDB = " + self.lua.eval("Mock.Serialize(AuctionForeverScannerDB)") + "\n"
        results = scan_reader.load_mail_results_from_text(text)
        self.assertEqual(len(results), 5)
        sold = next(r for r in results if r.outcome == "sold")
        self.assertEqual(sold.gross, 10000)
        self.assertEqual(sold.net, 9500)
        self.assertEqual(sold.unit_price, 500)
        self.assertEqual(sold.character, "Tester")
        expired = next(r for r in results if r.outcome == "expired")
        self.assertIsNone(expired.gross)


if __name__ == "__main__":
    unittest.main()
