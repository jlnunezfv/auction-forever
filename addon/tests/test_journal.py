"""Price Broker Forever: the decision journal (Journal.lua, Phase 0 PR 6). Needs lupa."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_price_broker import BrokerTestCase  # noqa: E402


def unescape(text):
    return text.replace("%7C", "|").replace("%0A", "\n").replace("%0D", "\r").replace("%25", "%")


class JournalTest(BrokerTestCase):
    def setUp(self):
        super().setUp()
        self.bag(0, 1, 2589, 20, name="Linen Cloth")
        self.bag(1, 3, 2592, 4, name="Wool Cloth")
        self.bag(2, 1, 1234, 1, name="Old Sword")
        self.lua.execute("Mock.classes[1234] = 2; Mock.commodity[2589] = true; Mock.commodity[2592] = true")
        self.open_ah()
        self.ui = self.ns.UI
        self.j = self.ns.Journal
        self.ui.tab.Click(self.ui.tab)

    # -- helpers -----------------------------------------------------------------------

    def fields(self):
        f = self.j.FIELDS
        return [f[i] for i in range(1, len(f) + 1)]

    def ring(self):
        dj = self.lua.globals().PriceBrokerForeverDB.dj
        return [dj.ring[i] for i in range(1, len(dj.ring) + 1)]

    def records(self):
        names = self.fields()
        out = []
        for raw in self.ring():
            parts = raw.split("|")
            self.assertEqual(len(parts), len(names), raw)
            out.append({k: unescape(v) for k, v in zip(names, parts)})
        return out

    def overflow(self):
        dj = self.lua.globals().PriceBrokerForeverDB.dj
        return [dj.overflow[i] for i in range(1, len(dj.overflow) + 1)]

    def select(self, name):
        rows = self.ui.bagList.data
        for i in range(1, len(rows) + 1):
            if rows[i].item and rows[i].item.name == name:
                self.ui.SelectItem(self.ui, rows[i].item)
                return rows[i].item
        raise AssertionError(name)

    def post(self, qty="5"):
        self.ui.d.qty.SetText(self.ui.d.qty, qty)
        self.ui.d.postButton.Click(self.ui.d.postButton)

    def answer(self, lua_rows="{ unitPrice = 950, quantity = 40, owners = {\"Bob\"}, numOwnerItems = 0 }"):
        self.lua.execute(f"""Mock.results[2589] = {{ {lua_rows} }}
            Mock.FireEvent("COMMODITY_SEARCH_RESULTS_UPDATED", 2589)""")

    def reload(self):
        dump = self.lua.eval("""function(v)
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
        self.saved = "PriceBrokerForeverDB = " + dump(self.lua.globals().PriceBrokerForeverDB)
        self.setUp()

    # -- what a decision records ------------------------------------------------------------

    def test_a_post_at_the_recommendation(self):
        self.select("Linen Cloth")
        self.post("5")
        self.assertEqual(len(self.mock.posts), 1)
        (r,) = self.records()
        db = self.lua.globals().PriceBrokerForeverDB
        install, session, seq = r["d"].split(":")
        self.assertEqual((install, session, seq), (db.dj.install, self.j.session, "1"))
        self.assertEqual((r["v"], r["a"], r["rk"], r["rp"], r["ap"], r["aq"], r["ex"]),
                         ("1", "POST", "POST", "1000", "1000", "5", "posted"))
        self.assertEqual(r["c"], "Tester-" + str(self.mock.realm))
        self.assertEqual((r["m"], r["i"], r["s"]), ("pve_horde", "2589", ""))
        self.assertEqual(r["ps"], str(db.postSeq))                 # the post it made
        self.assertEqual(r["rd"], r["ad"])
        self.assertIn("APP_PRICE", r["rc"].split(","))
        # no chance was estimated for this decision (no rec in the app data): empty, never 0
        self.assertEqual((r["p"], r["ph"]), ("", ""))
        # search not answered: nothing taken from it, nothing searched for it
        self.assertEqual((r["b"], r["ub"], r["ue"], r["uo"], r["sa"]), ("", "", "", "", ""))
        self.assertEqual(r["ta"], str(self.lua.globals().PriceBrokerForever_AppData.generatedAt))
        self.assertEqual(r["tl"], str(self.j.loadedAt))
        self.assertEqual(r["ts"], "")                              # the app sent no dataAt
        self.assertEqual(r["av"], "test")
        self.assertEqual(len(r["ah"]), 8)
        self.assertTrue(r["mv"].startswith("1/"))

    def test_an_override_keeps_the_recommendation_and_the_search_counts(self):
        self.select("Linen Cloth")
        self.answer('{ unitPrice = 900, quantity = 10, owners = {"Me"}, numOwnerItems = 10, containsOwnerItem = true },'
                    ' { unitPrice = 940, quantity = 7, owners = {"Bob"}, numOwnerItems = 0 },'
                    ' { unitPrice = 949, quantity = 3, owners = {"Ann"}, numOwnerItems = 0 },'
                    ' { unitPrice = 1200, quantity = 5, owners = {"Cy"}, numOwnerItems = 0 }')
        rec = self.ui.suggested
        self.ui.SetPrice(self.ui, 1100, None, True)                # you type another price
        self.post("5")
        (r,) = self.records()
        self.assertEqual((r["a"], r["rp"], r["ap"]), ("OVERRIDE", str(rec), "1100"))
        self.assertEqual(r["rc"].split(",")[0], "USER_PRICE")
        self.assertEqual(r["b"], "939")                            # cheapest other - one step
        below = sum(q for p, q in ((940, 7), (949, 3), (1200, 5)) if p < rec)
        same = sum(q for p, q in ((940, 7), (949, 3), (1200, 5)) if p == rec)
        self.assertEqual((r["ub"], r["ue"], r["uo"]), (str(below), str(same), "0"))
        self.assertEqual(r["sa"], "0")

    def test_reselecting_is_one_opportunity_and_a_price_change_a_revision(self):
        self.select("Linen Cloth")
        self.select("Wool Cloth")
        self.select("Linen Cloth")                                 # same price: same opportunity
        dj = self.lua.globals().PriceBrokerForeverDB.dj
        key = [k for k in dj.open.keys() if "|2589|" in k][0]
        before = dj.open[key]
        self.answer()                                              # the search answers: 949
        after = dj.open[key]
        self.assertEqual(before.split("|")[0], after.split("|")[0])
        revisions = after.split("|")[2]
        self.assertGreaterEqual(int(revisions), 1)
        self.post("5")
        (r,) = self.records()
        self.assertEqual((r["o"], r["orv"]), (before.split("|")[0], revisions))
        self.assertIsNone(dj.open[key])                            # closed by the post

    def test_reload_keeps_the_opportunity_and_starts_a_new_session(self):
        self.select("Linen Cloth")
        first_session = self.j.session
        dj = self.lua.globals().PriceBrokerForeverDB.dj
        opp = [v for v in dj.open.values()][0].split("|")[0]
        install = dj.install
        self.reload()
        self.assertNotEqual(self.j.session, first_session)
        self.select("Linen Cloth")
        self.post("5")
        (r,) = self.records()
        self.assertEqual(r["o"], opp)
        self.assertEqual(r["d"], f"{install}:{self.j.session}:1")

    def test_two_loads_in_the_same_second_never_share_a_session(self):
        sessions = {self.j.session}
        for _ in range(5):
            self.reload()
            sessions.add(self.j.session)
        self.assertEqual(len(sessions), 6)

    def test_quick_posts_have_their_own_numbers(self):
        self.select("Linen Cloth")
        self.post("5")
        self.select("Linen Cloth")                                 # the rest of the stack
        self.post("5")                                             # same second, same item
        a, b = self.records()
        self.assertEqual(a["i"], b["i"])
        self.assertEqual((a["d"].split(":")[2], b["d"].split(":")[2]), ("1", "2"))
        self.assertNotEqual(a["ps"], b["ps"])
        self.assertEqual(b["op"], a["o"])                          # the rest of the stack

    def test_a_post_waiting_for_the_dialog(self):
        self.mock.needsConfirmation = True
        self.select("Old Sword")
        self.ui.SetPrice(self.ui, 25000, None, True)
        self.ui.d.postButton.Click(self.ui.d.postButton)
        self.assertEqual(self.records(), [])                       # not posted yet
        self.lua.execute("StaticPopupDialogs.AUCTION_HOUSE_POST_WARNING.OnCancel()")
        (r,) = self.records()
        self.assertEqual((r["ex"], r["a"], r["rk"], r["ps"]), ("cancelled", "OVERRIDE", "NONE", ""))
        self.ui.d.postButton.Click(self.ui.d.postButton)
        self.lua.execute("StaticPopupDialogs.AUCTION_HOUSE_POST_WARNING.OnAccept()")
        self.assertEqual(self.records()[1]["ex"], "posted")
        self.ui.d.postButton.Click(self.ui.d.postButton)
        self.lua.execute('Mock.FireEvent("AUCTION_HOUSE_CLOSED")')
        self.assertEqual(self.records()[2]["ex"], "expired")
        self.assertEqual([r["d"].split(":")[2] for r in self.records()], ["1", "2", "3"])

    def test_a_failed_post_is_recorded_and_still_fails_as_before(self):
        self.select("Linen Cloth")
        self.lua.execute("C_AuctionHouse.PostCommodity = function() error('server busy') end")
        with self.assertRaises(Exception):
            self.post("5")
        (r,) = self.records()
        self.assertTrue(r["ex"].startswith("error:") and "server busy" in r["ex"])

    def test_posts_of_the_blizzard_tabs_are_not_decisions(self):
        self.lua.execute("C_AuctionHouse.PostItem(nil, 2, 1, nil, 100)")
        self.assertEqual(self.ring(), [])

    def test_escaping_keeps_one_field_per_value(self):
        esc = self.j.Escape
        self.assertEqual(esc("a|b%c\nd"), "a%7Cb%25c%0Ad")
        self.assertEqual(esc(None), "")
        self.assertEqual(esc(0.62), "0.6200")
        self.assertEqual(esc(12), "12")

    # -- the buffer: never a post blocked, never an unimported record lost --------------

    def test_full_journal_counts_overflow_and_never_blocks(self):
        self.j.CAP = 2
        self.select("Linen Cloth")
        for _ in range(4):
            self.post("1")
        self.assertEqual(len(self.mock.posts), 4)                  # every post went out
        self.assertEqual(len(self.ring()), 2)
        self.assertEqual(self.overflow(), [f"{self.j.session}|3|4|2|full"])
        printed = "\n".join(self.mock.printed.values())
        self.assertIn("decision journal", printed)
        self.assertIn("full", self.j.LoadPart())

    def test_warning_at_three_quarters(self):
        self.j.CAP = 4
        self.select("Linen Cloth")
        for _ in range(3):
            self.post("1")
        self.assertIn("75 % full", self.j.LoadPart())

    def test_a_record_that_cannot_be_built_is_counted(self):
        self.select("Linen Cloth")
        self.lua.globals().PBF_J = self.j
        self.lua.execute("PBF_J.Record = function() error('boom') end")
        self.post("1")
        self.assertEqual(len(self.mock.posts), 1)
        self.assertEqual(self.ring(), [])
        self.assertEqual(self.overflow(), [f"{self.j.session}|1|1|1|serialize"])

    def test_a_capture_error_never_stops_the_post(self):
        self.select("Linen Cloth")
        self.lua.globals().PBF_J = self.j
        self.lua.execute("PBF_J.SettingsHash = function() error('bad entry') end")
        self.post("1")
        self.assertEqual(len(self.mock.posts), 1)
        self.assertEqual(self.overflow(), [f"{self.j.session}|1|1|1|capture"])

    # -- acknowledgement -----------------------------------------------------------------

    def ack(self, ranges_by_session, install=None, days_later=0):
        install = install or self.lua.globals().PriceBrokerForeverDB.dj.install
        inner = ", ".join(f'["{s}"] = "{r}"' for s, r in ranges_by_session.items())
        self.app_extra = (f'PriceBrokerForever_AppData.journalAck = {{ ["{install}"] = {{ {inner} }} }}'
                          f'; Mock.now = Mock.now + {days_later * 86400}')

    def test_only_decisions_the_app_stored_are_removed(self):
        self.select("Linen Cloth")
        for _ in range(3):
            self.post("1")
        session = self.j.session
        ids = [r["d"] for r in self.records()]
        self.ack({session: "1,3"}, days_later=8)                   # 2 not stored; past KEEP_ACKED_DAYS
        self.reload()
        self.assertEqual([r["d"] for r in self.records()], [ids[1]])
        self.assertEqual(self.j.unacked, 1)

    def test_stored_decisions_stay_a_while(self):
        self.select("Linen Cloth")
        for _ in range(2):
            self.post("1")
        self.ack({self.j.session: "1-2"})
        self.reload()
        self.assertEqual(len(self.ring()), 2)                      # kept for a restored database
        self.assertEqual(self.j.unacked, 0)

    def test_an_ack_of_another_install_or_session_removes_nothing(self):
        self.select("Linen Cloth")
        self.post("1")
        self.ack({self.j.session: "1-99"}, install="otherinstall", days_later=8)
        self.reload()
        self.assertEqual(len(self.ring()), 1)
        self.ack({"another-session": "1-99"}, days_later=8)
        self.reload()
        self.assertEqual(len(self.ring()), 1)

    def test_diag_shows_the_journal(self):
        self.select("Linen Cloth")
        self.post("1")
        lines = self.ns.Diag.Lines()
        text = "\n".join(lines[i] for i in range(1, len(lines) + 1))
        self.assertIn("Decision journal: 1 waiting for import of 2000", text)


if __name__ == "__main__":
    unittest.main()
