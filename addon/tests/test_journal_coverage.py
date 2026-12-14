"""Price Broker Forever: full decision coverage of the journal (Phase 0 PR 8).

The opportunity lifecycle (Journal.lua): one opportunity per character,
market, item and suffix across ordinary UI interactions; WAIT / NONE only
inferred (held units, timeout); VENDOR from the merchant sell click with the
gold as its execution; DISENCHANT from the spell sent on the item with the
cast's result as its execution; UNRESOLVED when units leave the bags with no
action seen; quantities kept; parent and previous links; no silent loss.
Needs lupa.
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_journal import JournalCase  # noqa: E402
from test_ledger import LEDGER_MOCK  # noqa: E402

SPELL_MOCK = """
Mock.targeting = false
function SpellIsTargeting() return Mock.targeting end
C_Container.PickupContainerItem = function() end
local spells = { [13262] = "Disenchant", [7411] = "Enchanting", [99] = "Disenchant" }
function GetSpellInfo(id) return spells[id] end
Mock.buyback = {}
function GetBuybackItemLink(i) return Mock.buyback[i].link end
function GetBuybackItemInfo(i) local b = Mock.buyback[i]; return "x", 1, b.price, b.count end
function BuybackItem(i) end
"""

HOURS = 3600


class CoverageCase(JournalCase):
    extra_mock = LEDGER_MOCK + SPELL_MOCK

    def setUp(self):
        super().setUp()
        self.lua.execute('Mock.FireEvent("PLAYER_ENTERING_WORLD", true, false)')

    # -- helpers -------------------------------------------------------------------------

    def dj(self):
        return self.lua.globals().PriceBrokerForeverDB.dj

    def open_entries(self):
        return {k: v for k, v in self.dj().open.items()}

    def opp(self, item_id):
        (text,) = [v for k, v in self.dj().open.items() if f"|{item_id}|" in k]
        names = self.j.OPEN_FIELDS
        return dict(zip([names[i] for i in range(1, len(names) + 1)], text.split("|")))

    def refresh(self):
        self.ui.RefreshBags(self.ui)

    def close_ah(self):
        self.lua.execute('Mock.FireEvent("AUCTION_HOUSE_CLOSED")')

    def reopen_ah(self):
        self.lua.execute('Mock.FireEvent("AUCTION_HOUSE_SHOW")')
        self.ui.tab.Click(self.ui.tab)

    def take(self, bag, slot):
        self.lua.execute(f"Mock.bags[{bag}][{slot}] = nil")

    def set_count(self, bag, slot, count):
        self.lua.execute(f"Mock.bags[{bag}][{slot}].stackCount = {count}")

    def bags_changed(self):
        self.lua.execute('Mock.FireEvent("BAG_UPDATE_DELAYED")')

    def gold(self, amount):
        self.lua.execute(f'Mock.money = Mock.money + ({amount}); Mock.FireEvent("PLAYER_MONEY")')

    def vendor(self, bag, slot, sell_price, gold=None, remove=True):
        """Sells the stack at (bag, slot) at an open merchant: the game takes it
        from the bags (`remove`), then `gold` arrives (None: none)."""
        self.lua.execute(f'Mock.FireEvent("MERCHANT_SHOW"); Mock.sellPrice = {sell_price};'
                         f" C_Container.UseContainerItem({bag}, {slot})")
        if remove:
            self.take(bag, slot)
            self.bags_changed()
        if gold is not None:
            self.gold(gold)

    def click_target(self, bag, slot):
        self.lua.execute(f"Mock.targeting = true; C_Container.PickupContainerItem({bag}, {slot});"
                         " Mock.targeting = false")

    def disenchant(self, bag, slot, result="UNIT_SPELLCAST_SUCCEEDED", sent=True, spell=13262,
                   guid="Cast-1", consume=True):
        """Disenchants the item at (bag, slot); a success takes it from the bags
        (`consume`) after the success event, as the game does."""
        self.click_target(bag, slot)
        if sent:
            self.lua.execute(f'Mock.FireEvent("UNIT_SPELLCAST_SENT", "player", "", "{guid}", {spell})')
        if result:
            self.lua.execute(f'Mock.FireEvent("{result}", "player", "{guid}", {spell})')
        if result == "UNIT_SPELLCAST_SUCCEEDED" and consume:
            self.take(bag, slot)
            self.bags_changed()

    def check_units(self, r):
        """Quantity conservation of one record: open + added + returned - gone = at the end."""
        if r["oq0"] and r["oq"]:
            self.assertEqual(int(r["oq0"]) + int(r["qa"] or 0) + int(r["qr"] or 0)
                             - int(r["bl"] or 0), int(r["oq"]), r)

    def all_records(self):
        rs = self.records()
        for r in rs:
            self.assertEqual(r["v"], "2")
            self.assertEqual(r["ev"], {"POST": "explicit", "OVERRIDE": "explicit",
                                       "VENDOR": "explicit", "DISENCHANT": "explicit",
                                       "WAIT": "inferred", "NONE": "inferred",
                                       "UNRESOLVED": "unknown"}[r["a"]], r)
            self.check_units(r)
        return rs


class IdentityTest(CoverageCase):
    """Ordinary UI interactions never make a new opportunity."""

    def test_repeated_selection_refresh_tab_and_ah_reopen_are_one_opportunity(self):
        self.select("Linen Cloth")
        first = self.opp(2589)
        for _ in range(3):
            self.select("Wool Cloth")
            self.select("Linen Cloth")
        self.answer()                                              # search refresh: 949
        self.answer()                                              # the same answer again
        buy = self.ns.Buy.UI
        buy.tab.Click(buy.tab)                                     # Broker Buy tab and back
        self.ui.tab.Click(self.ui.tab)
        self.select("Linen Cloth")
        self.close_ah()
        self.later(HOURS)
        self.reopen_ah()
        self.select("Linen Cloth")
        now = self.opp(2589)
        self.assertEqual(now["id"], first["id"])
        self.assertEqual(now["at"], first["at"])
        self.assertGreaterEqual(int(now["rev"]), 1)                # price changes: revisions only
        self.assertEqual(int(now["seen"]), int(first["at"]) + HOURS)
        self.assertEqual(self.records(), [])                       # nothing ended

    def test_reload_and_restart_keep_the_opportunity(self):
        self.select("Linen Cloth")
        opp = self.opp(2589)["id"]
        self.reload()
        self.later(2 * HOURS)
        self.reload()                                              # a restart: the file again
        self.select("Linen Cloth")
        self.assertEqual(self.opp(2589)["id"], opp)
        self.post("5")
        (r,) = self.posts()
        self.assertEqual(r["o"], opp)
        self.assertNotIn(self.j.session, opp)                      # opened in an earlier session

    def test_multiple_stacks_of_an_item_are_one_opportunity_with_all_units(self):
        self.bag(3, 2, 2589, 15, name="Linen Cloth")
        self.refresh()
        self.select("Linen Cloth")
        o = self.opp(2589)
        self.assertEqual((o["q0"], o["q"]), ("35", "35"))
        self.assertEqual(len(self.open_entries()), 1)

    def test_two_characters_have_their_own_opportunities(self):
        self.select("Linen Cloth")
        self.lua.execute('function UnitName() return "Alt" end')
        self.select("Linen Cloth")
        keys = sorted(self.open_entries())
        self.assertEqual([k.split("|")[0] for k in keys], ["Alt-Testrealm", "Tester-Testrealm"])
        ids = {v.split("|")[0] for v in self.open_entries().values()}
        self.assertEqual(len(ids), 2)

    def test_an_item_with_another_suffix_is_another_opportunity(self):
        items = self.lua.eval("""{ { itemID = 1234, suffix = "", count = 1 },
                                  { itemID = 1234, suffix = "17", count = 1 },
                                  { itemID = 1234, suffix = "17", count = 1 } }""")
        for i in (1, 2, 3):
            self.j.Evaluated(items[i], 500, None, "POST")
        keys = sorted(k for k in self.open_entries() if "|1234|" in k)
        self.assertEqual(keys, ["Tester-Testrealm|pve_horde|1234|", "Tester-Testrealm|pve_horde|1234|17"])


class QuantityTest(CoverageCase):
    def test_a_partial_post_opens_the_rest_as_a_child(self):
        self.select("Linen Cloth")
        parent = self.opp(2589)["id"]
        self.post("5")
        self.set_count(0, 1, 15)                                   # the game takes the 5
        self.refresh()
        self.select("Linen Cloth")
        child = self.opp(2589)
        self.assertEqual((child["parent"], child["ob"]), (parent, parent))
        self.assertEqual((child["q0"], child["q"], child["qa"], child["bl"]), ("15", "15", "0", "0"))
        self.post("15")
        a, b = self.all_records()
        self.assertEqual((a["o"], a["aq"], a["oq"]), (parent, "5", "20"))
        self.assertEqual((b["o"], b["op"], b["ob"], b["aq"], b["oq0"]), (child["id"], parent, parent,
                                                                          "15", "15"))

    def test_bags_not_caught_up_after_a_post_are_not_new_units(self):
        self.select("Linen Cloth")
        self.post("5")
        self.select("Linen Cloth")                                 # the bags still show 20
        child = self.opp(2589)
        # review P0-37: the 5 still showing are the attempt's units (qr), not new
        self.assertEqual((child["q0"], child["q"], child["qa"], child["qr"], child["qp"]),
                         ("15", "20", "0", "5", "5"))

    def test_units_gone_or_added_while_open_are_counted(self):
        self.select("Linen Cloth")
        self.set_count(0, 1, 12)                                   # 8 mailed away (not seen)
        self.refresh()
        self.select("Linen Cloth")
        self.set_count(0, 1, 30)                                   # 18 looted
        self.refresh()
        self.select("Linen Cloth")
        o = self.opp(2589)
        self.assertEqual((o["q0"], o["q"], o["qa"], o["bl"]), ("20", "30", "18", "8"))
        self.post("10")
        (r,) = self.posts()
        self.assertEqual((r["oq0"], r["oq"], r["qa"], r["bl"], r["aq"]), ("20", "30", "18", "8", "10"))
        self.check_units(r)


class InferenceTest(CoverageCase):
    def test_wait_followed_by_post_after_the_window(self):
        self.select("Linen Cloth")
        self.j.Evaluated(self.ui.selected, None, None, "WAIT")     # the tab shows "Wait: ..."
        self.assertEqual(self.opp(2589)["rk"], "WAIT")
        first = self.opp(2589)["id"]
        self.close_ah()
        self.later(7 * HOURS)
        self.reopen_ah()                                           # the sweep: held, inferred
        (w,) = self.records()
        self.assertEqual((w["a"], w["ev"], w["em"], w["rk"], w["aq"], w["o"]),
                         ("WAIT", "inferred", "timeout", "WAIT", "20", first))
        self.assertEqual(w["ols"], w["oat"])                       # looked at once
        self.select("Linen Cloth")
        self.post("20")
        w2, p = self.all_records()
        self.assertEqual((p["a"], p["ob"], p["op"]), ("POST", first, ""))   # previous, not parent

    def test_a_post_within_the_window_leaves_no_wait(self):
        self.select("Linen Cloth")
        self.close_ah()
        self.later(5 * HOURS)
        self.reopen_ah()
        self.select("Linen Cloth")
        self.post("20")
        self.assertEqual([r["a"] for r in self.records()], ["POST"])

    def test_looked_at_again_keeps_it_open_but_not_beyond_a_day(self):
        self.select("Linen Cloth")
        first = self.opp(2589)["id"]
        for _ in range(5):                                         # every 5 h: 25 h in all
            self.later(5 * HOURS)
            self.select("Linen Cloth")
        rs = self.records()
        self.assertEqual([(r["a"], r["o"]) for r in rs], [("WAIT", first)])
        self.assertNotEqual(self.opp(2589)["id"], first)

    def test_no_recommendation_held_is_none_and_gone_is_unresolved(self):
        self.select("Old Sword")                                   # no app price: kind NONE
        self.select("Wool Cloth")
        self.close_ah()
        self.take(1, 3)                                            # the wool leaves the bags (mail?)
        self.later(7 * HOURS)
        self.reopen_ah()
        by_item = {r["i"]: r for r in self.all_records()}
        self.assertEqual((by_item["1234"]["a"], by_item["1234"]["ev"], by_item["1234"]["rk"]),
                         ("NONE", "inferred", "NONE"))
        wool = by_item["2592"]
        self.assertEqual((wool["a"], wool["ev"], wool["em"], wool["bl"], wool["aq"]),
                         ("UNRESOLVED", "unknown", "left_bags", "4", ""))
        self.assertNotIn("VENDOR", [r["a"] for r in self.records()])   # never called a sale

    def test_bags_that_do_not_read_infer_nothing(self):
        self.select("Linen Cloth")
        self.close_ah()
        self.lua.execute("Mock.bags = {}")                         # not loaded yet
        self.later(7 * HOURS)
        self.reopen_ah()
        self.assertEqual(self.records(), [])
        self.assertEqual(len(self.open_entries()), 1)

    def test_another_characters_opportunity_ends_unresolved_after_days(self):
        self.lua.execute('function UnitName() return "Alt" end')
        self.select("Linen Cloth")
        self.lua.execute('function UnitName() return "Tester" end')
        self.later(7 * HOURS)
        self.reopen_ah()                                           # not Alt's bags: still open
        self.assertEqual(self.records(), [])
        self.reload()                                              # (the clock starts again)
        self.later(7 * 24 * HOURS + 8 * HOURS)
        self.reopen_ah()
        (r,) = self.all_records()
        self.assertEqual((r["a"], r["ev"], r["em"], r["c"]),
                         ("UNRESOLVED", "unknown", "expired", "Alt-Testrealm"))

    def test_open_entries_of_pr6_still_read_and_end(self):
        key = "Tester-Testrealm|pve_horde|2589|"
        self.lua.execute(f'PriceBrokerForeverDB.dj.open["{key}"] = "abc:s1:o7|{self.mock.now}|2||1000"'
                         f'; PriceBrokerForeverDB.dj.rest = {{ ["{key.replace("2589", "2592")}"] = "abc:s1:o3" }}')
        self.reload()
        self.assertIsNone(self.dj().rest)
        self.later(7 * HOURS)
        self.reopen_ah()
        (r,) = self.records()
        # review P0-39: what PR 6 kept never says the units were watched
        self.assertEqual((r["o"], r["orv"], r["rp"], r["a"], r["rk"], r["em"], r["oc"]),
                         ("abc:s1:o7", "2", "1000", "UNRESOLVED", "", "interrupted", "interrupted"))
        # review P0-37: the PR 6 parent link is kept, its rest is unknown (never 1)
        key2 = key.replace("2589", "2592")
        self.assertEqual(self.dj().closed[key2].split("|")[2], "?")
        self.select("Wool Cloth")
        self.assertEqual(self.opp(2592)["parent"], "abc:s1:o3")


class VendorTest(CoverageCase):
    def test_a_vendor_sale_confirmed_by_the_exact_gold(self):
        self.select("Wool Cloth")
        self.vendor(1, 3, 25, gold=100)
        (r,) = self.all_records()
        self.assertEqual((r["a"], r["ev"], r["em"], r["aq"], r["ap"], r["ex"], r["oq"]),
                         ("VENDOR", "explicit", "merchant", "4", "25", "sent", "4"))
        self.assertEqual(r["rk"], "POST")                          # what was shown, kept apart
        (e,) = self.execs()
        self.assertEqual((e["d"], e["r"], e["mt"], e["id"]), (r["d"], "confirmed", "ledger_exact", ""))

    def test_other_gold_or_no_gold_is_unknown(self):
        self.select("Wool Cloth")
        self.vendor(1, 3, 25, gold=90)                             # not the expected 100
        self.select("Linen Cloth")
        self.vendor(0, 1, 13, remove=False)                        # no gold at all: the sale failed
        self.later(61)
        self.lua.execute('Mock.FireEvent("MERCHANT_SHOW")')
        self.assertEqual(sorted((e["r"], e["mt"]) for e in self.execs()),
                         [("unknown", "ledger_inexact"), ("unknown", "timeout")])

    def test_a_partial_vendor_sale_leaves_a_child(self):
        self.bag(3, 2, 2589, 15, name="Linen Cloth")
        self.refresh()
        self.select("Linen Cloth")
        parent = self.opp(2589)["id"]
        self.vendor(3, 2, 13, gold=195)
        self.take(3, 2)
        self.refresh()
        self.select("Linen Cloth")
        child = self.opp(2589)
        self.assertEqual((child["parent"], child["q0"]), (parent, "20"))

    WOOL = "|cffffffff|Hitem:2592::::::::60:::::|h[Wool Cloth]|h|r"

    def buyback(self, count=4, price=100, gold=True, back=(1, 3)):
        """Buys back `count` wool at `price`: the gold goes (`gold`), the units come back to `back`."""
        self.lua.execute(f'Mock.buyback[1] = {{ link = "{self.WOOL}", price = {price}, count = {count} }};'
                         " BuybackItem(1)")
        if back:
            self.bag(back[0], back[1], 2592, count, name="Wool Cloth")
            self.bags_changed()
        if gold:
            self.gold(-price)

    def test_a_buyback_reverses_the_sale(self):
        self.select("Wool Cloth")
        self.vendor(1, 3, 25, gold=100)
        self.buyback()
        self.assertEqual([e["r"] for e in self.execs()], ["confirmed", "reversed"])

    def test_two_sales_that_fit_one_buyback_are_both_unknown(self):
        self.bag(3, 2, 2592, 4, name="Wool Cloth")
        self.refresh()
        self.select("Wool Cloth")
        self.vendor(1, 3, 25, gold=100)
        self.vendor(3, 2, 25, gold=100)
        self.buyback()
        results = [(e["r"], e["mt"]) for e in self.execs()]
        self.assertEqual(results.count(("unknown", "buyback_ambiguous")), 2)
        vendors = [r for r in self.records() if r["a"] == "VENDOR"]
        self.assertEqual(vendors[1]["op"], vendors[0]["o"])        # the second stack: the rest

    def test_an_item_never_evaluated_is_not_recorded(self):
        self.vendor(2, 1, 50, gold=50)                             # Old Sword, never looked at
        self.assertEqual(self.records(), [])
        self.assertEqual(self.mock.money, 100000 + 50)             # the sale happened as always

    def test_journal_off_records_no_vendor_sale(self):
        self.select("Wool Cloth")
        self.lua.globals().SlashCmdList.PRICEBROKERFOREVER("journal off")
        self.vendor(1, 3, 25, gold=100)
        self.assertEqual(self.records(), [])

    def test_a_journal_error_never_stops_the_sale_or_the_ledger(self):
        self.select("Wool Cloth")
        self.lua.execute("PriceBrokerForever_Broken = true")
        self.ns.Journal.Record = None                               # building any record fails
        self.vendor(1, 3, 25, gold=100)
        rows = self.lua.globals().PriceBrokerForeverGold.chars["Tester-Testrealm"].rows
        self.assertIn(";vendor_sell;100;", rows[len(rows)])
        self.assertTrue(self.overflow()[0].endswith("|serialize:VENDOR"))


class DisenchantTest(CoverageCase):
    def test_a_disenchant_confirmed_by_the_spell(self):
        self.j.DE_CONFIRM = True                                   # off by default until J-15
        self.select("Old Sword")
        self.disenchant(2, 1)
        (r,) = self.all_records()
        self.assertEqual((r["a"], r["ev"], r["em"], r["aq"], r["ex"]),
                         ("DISENCHANT", "explicit", "spell", "1", "sent"))
        (e,) = self.execs()
        self.assertEqual((e["r"], e["mt"]), ("confirmed", "spellcast"))

    def test_an_interrupted_disenchant_fails_and_later_events_change_nothing(self):
        self.select("Old Sword")
        self.disenchant(2, 1, result="UNIT_SPELLCAST_INTERRUPTED")
        self.lua.execute('Mock.FireEvent("UNIT_SPELLCAST_INTERRUPTED", "player", "Cast-1", 13262)')
        self.lua.execute('Mock.FireEvent("UNIT_SPELLCAST_SUCCEEDED", "player", "Cast-1", 13262)')
        self.assertEqual([(e["r"], e["dt"]) for e in self.execs()],
                         [("failed", "UNIT_SPELLCAST_INTERRUPTED")])

    def test_no_result_is_unknown(self):
        self.select("Old Sword")
        self.disenchant(2, 1, result=None)
        self.later(61)
        self.close_ah()
        self.assertEqual([(e["r"], e["mt"]) for e in self.execs()], [("unknown", "timeout")])

    def test_a_success_without_the_sent_event_is_not_attributed(self):
        # review P0-36: the target cannot be told: counted, never recorded
        self.select("Old Sword")
        self.disenchant(2, 1, sent=False)
        self.assertEqual(self.records(), [])
        self.assertTrue(any(line.endswith("|unsupported:DISENCHANT") for line in self.overflow()))

    def test_other_spells_or_no_target_record_nothing(self):
        self.select("Old Sword")
        self.disenchant(2, 1, spell=7411)                          # another spell on the item
        self.lua.execute('Mock.FireEvent("UNIT_SPELLCAST_SENT", "player", "", "Cast-9", 13262)')
        self.lua.execute('Mock.FireEvent("UNIT_SPELLCAST_SUCCEEDED", "player", "Cast-9", 13262)')
        self.assertEqual(self.records(), [])                       # no item was clicked for it

    def test_the_spell_is_matched_by_name_too(self):
        self.select("Old Sword")
        self.disenchant(2, 1, spell=99)                            # another id, same name
        self.assertEqual([r["a"] for r in self.records()], ["DISENCHANT"])

    def test_a_target_clicked_long_before_is_not_used(self):
        self.select("Old Sword")
        self.lua.execute("Mock.targeting = true; C_Container.PickupContainerItem(2, 1); Mock.targeting = false")
        self.later(30)
        self.lua.execute('Mock.FireEvent("UNIT_SPELLCAST_SENT", "player", "", "Cast-2", 13262)')
        self.assertEqual(self.records(), [])


class CapacityTest(CoverageCase):
    def test_a_full_table_of_open_opportunities_evicts_with_a_record(self):
        self.j.MAX_OPEN = 2
        self.select("Linen Cloth")
        self.later(10)
        self.select("Wool Cloth")
        self.later(10)
        self.select("Old Sword")
        (r,) = self.all_records()
        self.assertEqual((r["a"], r["ev"], r["em"], r["i"]), ("UNRESOLVED", "unknown", "evicted", "2589"))
        self.assertEqual(len(self.open_entries()), 2)

    def test_a_full_journal_counts_inferred_records_by_action(self):
        self.j.CAP = 0
        self.select("Linen Cloth")
        self.close_ah()
        self.later(7 * HOURS)
        self.reopen_ah()
        self.assertEqual(self.records(), [])
        (line,) = self.overflow()
        self.assertTrue(line.endswith("|1|full:WAIT"), line)
        self.assertEqual(self.open_entries(), {})                 # ended, counted, never silently

    def test_an_unreadable_open_entry_is_counted_not_dropped_unseen(self):
        self.lua.execute('PriceBrokerForeverDB.dj.open["x|y|1|"] = "garbage"')
        self.reload()
        self.assertTrue(any(line.endswith("|capture:UNRESOLVED") for line in self.overflow()))

    def test_closed_links_are_bounded(self):
        self.j.MAX_CLOSED = 1
        self.select("Linen Cloth")
        self.post("20")
        self.select("Wool Cloth")
        self.post("4")
        self.j.PruneClosed(self.dj(), self.mock.now)
        self.assertEqual(len(list(self.dj().closed.keys())), 1)


if __name__ == "__main__":
    unittest.main()
