"""Tests for the gold ledger of Price Broker Forever (Ledger.lua). Needs lupa."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_price_broker import BrokerTestCase  # noqa: E402

# Extra fakes: gold, vendors, mail, loot, quests.
LEDGER_MOCK = """
Mock.money = 100000
Mock.gametime = 500
function GetMoney() return Mock.money end
function GetTime() return Mock.gametime end
function GetRealZoneText() return "Durotar" end
function UnitClass() return "Warrior", "WARRIOR" end
function UnitLevel() return 42 end
Mock.merchant = { [1] = { link = "|cffffffff|Hitem:159::::::::|h[Water]|h|r", price = 25, stack = 5 } }
function GetMerchantItemLink(i) return Mock.merchant[i].link end
function GetMerchantItemInfo(i) local m = Mock.merchant[i]; return "x", 1, m.price, m.stack end
function BuyMerchantItem(i, q) end
Mock.repairCost = 0
function GetRepairAllCost() return Mock.repairCost, Mock.repairCost > 0 end
function RepairAllItems() end
function InRepairMode() return Mock.repairMode end
C_Container.UseContainerItem = function() end
C_Item.GetItemInfo = function(link) return "n", link, 1, 1, 1, "t", "s", 20, "", 1, Mock.sellPrice or 0 end
Mock.mails = {}
function GetInboxHeaderInfo(i)
    local m = Mock.mails[i]
    return nil, nil, m.sender, m.subject, m.money or 0, m.cod or 0
end
function GetInboxInvoiceInfo(i)
    local inv = Mock.mails[i].invoice
    if not inv then return nil end
    return inv.type, inv.item, inv.player, inv.bid, inv.buyout, inv.deposit, inv.cut, 0, 0, 0, inv.count
end
function TakeInboxMoney(i) end
function SendMail(name) end
function GetSendMailMoney() return Mock.sendMoney or 0 end
function GetSendMailPrice() return 30 end
function TakeTaxiNode(slot) end
function TaxiNodeCost() return 150 end
function TaxiNodeName() return "Orgrimmar" end
Mock.loot = {}
function GetNumLootItems() return #Mock.loot end
function GetLootSlotType(i) return Mock.loot[i].type end
function GetLootSourceInfo(i) return Mock.loot[i].guid, 1 end
Enum.LootSlotType = { None = 0, Item = 1, Money = 2 }
"""


def rows(char):
    """Every row of a character, oldest first, as lists of fields."""
    out = []
    chunks = char.chunks
    for i in range(1, len(chunks) + 1):
        out += chunks[i].split("\n")
    for i in range(1, len(char.rows) + 1):
        out.append(char.rows[i])
    return [r.split(";") for r in out]


class LedgerTest(BrokerTestCase):
    def money(self, delta):
        self.lua.execute(f'Mock.money = Mock.money + ({delta}); Mock.FireEvent("PLAYER_MONEY")')

    def char(self):
        return self.lua.globals().PriceBrokerForeverGold.chars["Tester-Testrealm"]

    def sources(self):
        return [(r[2], int(r[3])) for r in rows(self.char())]


# The fakes have to exist before the addon's files load (the hooks are set
# at load).
def _setup_with_ledger_mock(self):
    from lupa import lua51

    from test_price_broker import ADDON, HERE, toc

    self.lua = lua51.LuaRuntime(unpack_returned_tuples=True)
    self.lua.execute((HERE / "broker_mock.lua").read_text())
    self.lua.execute(LEDGER_MOCK)
    if self.app_data:
        self.lua.execute(self.app_data)
    self.ns = self.lua.table()
    files, _meta = toc()
    for name in files:
        chunk = self.lua.eval("function(code, name) return assert(loadstring(code, name)) end")(
            (ADDON / name).read_text(), name)
        chunk("PriceBrokerForever", self.ns)
    self.mock = self.lua.globals().Mock
    self.lua.execute('Mock.FireEvent("ADDON_LOADED", "PriceBrokerForever")')
    self.lua.execute('Mock.FireEvent("PLAYER_ENTERING_WORLD", true, false)')


LedgerTest.setUp = _setup_with_ledger_mock


class LedgerBasics(LedgerTest):
    def test_load_message_and_login_row(self):
        self.lua.execute('SlashCmdList.PRICEBROKERFOREVER("")')
        printed = "\n".join(self.mock.printed.values())
        # 2.0.0: the ledger's status is in /pbf (the load line is one line)
        self.assertIn("Gold ledger: 1 character(s), 1 gold changes saved", printed)
        self.assertIn("Gold ledger: 1 character(s), 1 gold changes saved",
                      self.ns.Ledger.LoadReport())
        char = self.char()
        self.assertEqual(char.money, 100000)
        self.assertEqual(char["class"], "WARRIOR")
        self.assertEqual(char.level, 42)
        self.assertEqual(char.faction, "Horde")
        r = rows(char)[0]
        self.assertEqual(r[2], "login")
        self.assertEqual(r[4], "100000")
        self.assertEqual(r[7], "Durotar")

    def test_unknown_change_is_other(self):
        self.money(-500)
        self.assertEqual(self.sources()[-1], ("other", -500))
        self.assertEqual(rows(self.char())[-1][4], "99500")

    def test_loot_from_a_mob(self):
        self.lua.execute("""
            Mock.loot = { { type = 2, guid = "Creature-0-1-2-3-4567-0000" } }
            Mock.FireEvent("LOOT_OPENED")
        """)
        self.money(321)
        self.lua.execute('Mock.FireEvent("LOOT_CLOSED")')
        self.assertEqual(self.sources()[-1], ("loot_mob", 321))
        # a moment after the window closed it still counts ...
        self.lua.execute("Mock.gametime = Mock.gametime + 3")
        self.money(5)
        self.assertEqual(self.sources()[-1], ("loot_mob", 5))
        # ... but not long after
        self.lua.execute("Mock.gametime = Mock.gametime + 60")
        self.money(5)
        self.assertEqual(self.sources()[-1], ("other", 5))

    def test_loot_from_a_chest_and_a_lockbox(self):
        self.lua.execute("""
            Mock.loot = { { type = 1 }, { type = 2, guid = "GameObject-0-1-2-3-99-0" } }
            Mock.FireEvent("LOOT_OPENED")
        """)
        self.money(10)
        self.lua.execute("""
            Mock.FireEvent("LOOT_CLOSED"); Mock.gametime = Mock.gametime + 30
            Mock.loot = { { type = 2, guid = "Item-0-1-2-3" } }
            Mock.FireEvent("LOOT_OPENED")
        """)
        self.money(20)
        self.assertEqual(self.sources()[-2:], [("loot_object", 10), ("loot_item", 20)])

    def test_quest_reward_before_or_after_the_money(self):
        self.lua.execute('Mock.FireEvent("QUEST_TURNED_IN", 123, 500, 4000)')
        self.money(4000)
        self.assertEqual(self.sources()[-1], ("quest", 4000))
        self.assertEqual(rows(self.char())[-1][8], "quest 123")
        self.lua.execute("Mock.gametime = Mock.gametime + 60")
        self.money(700)
        self.lua.execute('Mock.FireEvent("QUEST_TURNED_IN", 124, 0, 700)')
        self.assertEqual(self.sources()[-1], ("quest", 700))
        session = self.ns.Ledger.session
        self.assertEqual(session.quest, 4700)
        self.assertFalse(session.other)

    def test_vendor_buy_sell_and_repair(self):
        self.lua.execute('Mock.FireEvent("MERCHANT_SHOW"); BuyMerchantItem(1, 10)')
        self.money(-50)
        self.assertEqual(self.sources()[-1], ("vendor_buy", -50))
        self.assertEqual(rows(self.char())[-1][5:7], ["159", "10"])
        self.bag(0, 1, 2589, 20)
        self.lua.execute("Mock.sellPrice = 13; C_Container.UseContainerItem(0, 1)")
        self.money(260)
        self.assertEqual(self.sources()[-1], ("vendor_sell", 260))
        self.assertEqual(rows(self.char())[-1][5:7], ["2589", "20"])
        self.lua.execute("Mock.repairCost = 1234; RepairAllItems()")
        self.money(-1234)
        self.assertEqual(self.sources()[-1], ("repair", -1234))
        self.lua.execute("Mock.repairMode = true")
        self.money(-99)
        self.assertEqual(self.sources()[-1], ("repair", -99))
        self.lua.execute("Mock.repairMode = false")
        self.money(-7)  # no action seen at the merchant: a purchase
        self.assertEqual(self.sources()[-1], ("vendor_buy", -7))

    def test_auction_sale_mail_is_split(self):
        self.lua.execute("""
            Mock.FireEvent("MAIL_SHOW")
            Mock.mails = { { sender = "Horde Auction House", subject = "Auction successful: Linen Cloth (20)",
                money = 9550, invoice = { type = "seller", item = "Linen Cloth", player = "Buyerone",
                bid = 10000, buyout = 10000, deposit = 50, cut = 500, count = 20 } } }
            TakeInboxMoney(1)
        """)
        self.money(9550)
        self.assertEqual(self.sources()[-3:], [("ah_sale", 10000), ("ah_cut", -500),
                                               ("ah_deposit_back", 50)])
        last = rows(self.char())[-1]
        self.assertEqual(last[4], "109550")  # balance after the last part
        self.assertEqual(last[6], "20")
        self.assertEqual(last[8], "Buyerone")

    def test_mail_send_and_player_money(self):
        self.lua.execute("""
            Mock.FireEvent("MAIL_SHOW")
            Mock.sendMoney = 10000; SendMail("Alt")
        """)
        self.money(-10030)
        self.assertEqual(self.sources()[-2:], [("mail", -10000), ("postage", -30)])
        self.lua.execute("""
            Mock.mails = { { sender = "Friend", subject = "gift", money = 777 } }
            TakeInboxMoney(1)
        """)
        self.money(777)
        self.assertEqual(self.sources()[-1], ("mail", 777))

    def test_auction_deposit_and_flight(self):
        self.open_ah()
        self.bag(0, 1, 2589, 20)
        self.lua.execute("C_Item.GetItemID = function(loc) return 2589 end;"
                         " C_AuctionHouse.PostCommodity({ bag = 0, slot = 1 }, 1, 20, 100)")
        self.money(-300)
        self.assertEqual(self.sources()[-1], ("ah_deposit", -300))
        self.lua.execute('Mock.FireEvent("AUCTION_HOUSE_CLOSED"); Mock.gametime = Mock.gametime + 60;'
                         ' Mock.FireEvent("TAXIMAP_OPENED"); TakeTaxiNode(3)')
        self.money(-150)
        self.assertEqual(self.sources()[-1], ("flight", -150))
        self.assertEqual(rows(self.char())[-1][8], "Orgrimmar")

    def test_untracked_at_login_and_packing(self):
        self.lua.execute('Mock.FireEvent("PLAYER_LOGOUT")')
        char = self.char()
        self.assertEqual(len(char.rows), 0)
        self.assertEqual(len(char.chunks), 1)
        # next session: gold changed while the addon was off
        self.ns.Ledger.money = None
        self.lua.execute('Mock.money = 150000; Mock.FireEvent("PLAYER_ENTERING_WORLD", true, false)')
        src = self.sources()
        self.assertEqual(src[-2:], [("untracked", 50000), ("login", 0)])
        seqs = [int(r[0]) for r in rows(self.char())]
        self.assertEqual(seqs, list(range(1, len(seqs) + 1)))

    def test_a_reload_writes_resume_after_its_logout(self):
        # PR 5 (A4-35): the game writes a logout at /reload; 2.7.0 adds "resume"
        self.lua.execute('Mock.FireEvent("PLAYER_LOGOUT")')
        self.ns.Ledger.money = None
        self.lua.execute('Mock.FireEvent("PLAYER_ENTERING_WORLD", false, true)')
        self.assertEqual(self.sources()[-2:], [("logout", 0), ("resume", 0)])
        # entering the world again in the same session (a portal): no row
        self.lua.execute('Mock.FireEvent("PLAYER_ENTERING_WORLD", false, false)')
        self.assertEqual(self.sources()[-1], ("resume", 0))

    def test_auction_house_and_mailbox_open_and_close_rows(self):
        # PR 5 (A4-36): when the windows opened and closed, as rows of no gold
        self.lua.execute('Mock.FireEvent("AUCTION_HOUSE_SHOW"); Mock.FireEvent("AUCTION_HOUSE_SHOW")')
        self.lua.execute('Mock.FireEvent("AUCTION_HOUSE_CLOSED"); Mock.FireEvent("MAIL_SHOW")')
        self.lua.execute('Mock.FireEvent("MAIL_CLOSED"); Mock.FireEvent("MAIL_CLOSED")')
        self.assertEqual(self.sources()[-4:], [("ah_open", 0), ("ah_close", 0),
                                               ("mail_open", 0), ("mail_close", 0)])
        self.assertEqual(rows(self.char())[-1][4], "100000")
        # a gold change with the mailbox open is still "mail"
        self.lua.execute('Mock.FireEvent("MAIL_SHOW")')
        self.money(700)
        self.assertEqual(self.sources()[-2:], [("mail_open", 0), ("mail", 700)])

    def test_logout_keeps_the_gold_when_getmoney_answers_zero(self):
        # Forever: GetMoney() already answers 0 at PLAYER_LOGOUT
        self.money(-2000)
        self.lua.execute('Mock.money = 0; Mock.FireEvent("PLAYER_LOGOUT")')
        char = self.char()
        self.assertEqual(char.money, 98000)
        last = rows(char)[-1]
        self.assertEqual((last[2], last[4]), ("logout", "98000"))
        # next session with the same gold: nothing untracked
        self.ns.Ledger.money = None
        self.lua.execute('Mock.money = 98000; Mock.FireEvent("PLAYER_ENTERING_WORLD", true, false)')
        self.assertEqual(self.sources()[-1], ("login", 0))
        self.assertNotIn("untracked", [s for s, _ in self.sources()])

    def test_login_after_a_logout_saved_with_zero_gold(self):
        # files written by 1.11-1.13.0: logout row and money = 0
        self.money(-2000)
        self.lua.execute('Mock.money = 0; Mock.FireEvent("PLAYER_LOGOUT")')
        char = self.char()
        char.money = 0
        last = char.chunks[len(char.chunks)]
        char.chunks[len(char.chunks)] = last.rsplit("\n", 1)[0] + "\n" + ";".join(
            last.rsplit("\n", 1)[1].split(";")[:4] + ["0"] + last.rsplit("\n", 1)[1].split(";")[5:])
        self.ns.Ledger.money = None
        self.lua.execute('Mock.money = 99000; Mock.FireEvent("PLAYER_ENTERING_WORLD", true, false)')
        # only the real 10s changed while the addon was off
        self.assertEqual(self.sources()[-2:], [("untracked", 1000), ("login", 0)])

    def test_old_rows_are_dropped(self):
        self.lua.execute('PriceBrokerForeverGold.settings.maxRows = 3')
        for _ in range(5):
            self.money(1)
        self.lua.execute("PriceBrokerForeverGold.settings.matchSeconds = 10")
        self.ns.Ledger.Pack(self.char())
        # chunks are dropped whole; one chunk of 6 rows stays (never the last)
        self.assertEqual(len(self.char().chunks), 1)
        self.lua.execute("Mock.now = Mock.now + 500 * 86400")
        self.ns.Ledger.Pack(self.char())
        self.assertEqual(len(self.char().chunks), 0)

    def test_app_settings_win(self):
        self.lua.execute("PriceBrokerForever_AppData = PriceBrokerForever_AppData or {};"
                         " PriceBrokerForever_AppData.ledger = { matchSeconds = 30, keepDays = 90,"
                         " maxRows = 5000 }")
        self.ns.Ledger.InitDB()
        settings = self.lua.globals().PriceBrokerForeverGold.settings
        self.assertEqual((settings.matchSeconds, settings.keepDays, settings.maxRows),
                         (30, 90, 5000))

    def test_session_report(self):
        self.money(-200)
        self.lua.execute('Mock.FireEvent("QUEST_TURNED_IN", 1, 0, 1000)')
        self.money(1000)
        self.lua.execute('SlashCmdList.PRICEBROKERFOREVER("gold")')
        printed = "\n".join(self.mock.printed.values())
        self.assertIn("Gold this session: +10s earned, -2s spent, net +8s. Balance 10g 8s.",
                      printed)
        self.assertIn("quests: +10s", printed)


if __name__ == "__main__":
    unittest.main()
