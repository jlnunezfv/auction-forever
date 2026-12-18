"""Price Broker Forever: the decision journal (Journal.lua, Phase 0 PR 6). Needs lupa."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_price_broker import BrokerTestCase  # noqa: E402


def unescape(text):
    return text.replace("%7C", "|").replace("%0A", "\n").replace("%0D", "\r").replace("%25", "%")


class JournalCase(BrokerTestCase):
    """The journal's helpers (the tests of PR 6 below, of PR 8 in test_journal_coverage.py)."""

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
            if raw.startswith("E"):
                continue
            parts = raw.split("|")
            self.assertEqual(len(parts), len(names), raw)
            out.append({k: unescape(v) for k, v in zip(names, parts)})
        return out

    def posts(self):
        """The POST / OVERRIDE decisions (PR 8 adds the other actions)."""
        return [r for r in self.records() if r["a"] in ("POST", "OVERRIDE")]

    def execs(self):
        f = self.j.EXEC_FIELDS
        names = [f[i] for i in range(1, len(f) + 1)]
        out = []
        for raw in self.ring():
            if raw.startswith("E"):
                parts = raw.split("|")
                self.assertEqual(len(parts), len(names), raw)
                out.append({k: unescape(v) for k, v in zip(names, parts)})
        return out

    def later(self, seconds):
        self.lua.execute(f"Mock.now = Mock.now + {seconds}")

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



class JournalTest(JournalCase):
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
                         ("2", "POST", "POST", "1000", "1000", "5", "sent"))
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
        self.assertEqual(self.records()[1]["ex"], "sent")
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
        self.assertEqual(self.overflow(), [f"{self.j.session}|3|4|2|full:POST"])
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
        # 8 days later the opportunity looked at but never posted (Wool Cloth)
        # ends inferred at the auction house: not a post
        self.assertEqual([r["d"] for r in self.posts()], [ids[1]])
        # the 3 posts had no evidence before the /reload: 3 execution records "unknown"
        self.assertEqual([(e["d"], e["r"], e["mt"]) for e in self.execs()],
                         [(i, "unknown", "reload") for i in ids])
        self.assertEqual(self.j.unacked, 5)

    def test_each_load_records_the_receipt_it_applied(self):
        # 10G.4-B (I-1): one ack-load line per load, never a journal record
        self.select("Linen Cloth")
        for _ in range(3):
            self.post("1")
        before = len(self.ring())
        self.ack({self.j.session: "1,3"}, days_later=8)
        self.reload()
        dj = self.lua.globals().PriceBrokerForeverDB.dj
        loads = [dj.ackLoads[i] for i in range(1, len(dj.ackLoads) + 1)]
        f = loads[-1].split("|")
        gen = int(self.lua.globals().PriceBrokerForever_AppData.generatedAt)
        self.assertEqual(f[0], "L")
        self.assertEqual(f[1], self.j.session)
        self.assertEqual(int(f[3]), gen)
        self.assertEqual((int(f[4]), int(f[5])), (2, 2))         # 2 acknowledged, both released
        self.assertEqual((int(f[6]), int(f[7])), (before, before - 2))
        self.assertEqual(f[9], "dev")
        self.assertEqual(f[10], "applied")
        self.assertTrue(all(not str(r).startswith("L|") for r in self.ring()))
        self.assertIn("2 record(s) acknowledged, 2 released", self.j.AckLoadText())

    def last_ack_load(self):
        dj = self.lua.globals().PriceBrokerForeverDB.dj
        return dj.ackLoads[len(dj.ackLoads)].split("|")

    def test_ack_load_states_tell_data_ack_and_matches_apart(self):
        # PO 18-12: loading Data.lua, a valid ack with no match, an applied ack
        self.select("Linen Cloth")
        self.post("1")
        self.reload()                                      # app data, no journalAck at all
        self.assertEqual(self.last_ack_load()[10], "no_ack")
        self.assertIn("holds no acknowledgement", self.j.AckLoadText())
        self.ack({"another-session": "1-99"})              # valid, for this install, no match
        self.reload()
        f = self.last_ack_load()
        self.assertEqual((f[10], f[4], f[5]), ("no_match", "0", "0"))
        self.assertIn("named none", self.j.AckLoadText())
        install = self.lua.globals().PriceBrokerForeverDB.dj.install
        self.app_extra = (f'PriceBrokerForever_AppData.journalAck = {{ ["{install}"] = "1-9" }}')
        self.reload()
        self.assertEqual(self.last_ack_load()[10], "ack_invalid")
        self.app_extra = ('PriceBrokerForever_AppData.journalAck = { ["otherinstall"] = {} }')
        self.reload()
        self.assertEqual(self.last_ack_load()[10], "no_ack")

    def test_stored_decisions_stay_a_while(self):
        self.select("Linen Cloth")
        for _ in range(2):
            self.post("1")
        self.ack({self.j.session: "1-2"})
        self.reload()
        self.assertEqual(len(self.records()), 2)                   # kept for a restored database
        self.assertEqual(self.j.unacked, 2)                        # the 2 new "unknown" records

    def test_an_ack_of_another_install_or_session_removes_nothing(self):
        self.select("Linen Cloth")
        self.post("1")
        self.ack({self.j.session: "1-99"}, install="otherinstall", days_later=8)
        self.reload()
        self.assertEqual(len(self.posts()), 1)
        self.ack({"another-session": "1-99"}, days_later=8)
        self.reload()
        self.assertEqual(len(self.posts()), 1)

    def test_diag_shows_the_journal(self):
        self.select("Linen Cloth")
        self.post("1")
        lines = self.ns.Diag.Lines()
        text = "\n".join(lines[i] for i in range(1, len(lines) + 1))
        self.assertIn("Decision journal on: 1 waiting for import of 2000", text)


    # -- review P0-17: what is known of the execution ----------------------------------

    def created(self, auction_id):
        self.lua.execute(f'Mock.FireEvent("AUCTION_HOUSE_AUCTION_CREATED", {auction_id})')

    def test_a_sent_post_without_a_creation_event_becomes_unknown(self):
        self.select("Linen Cloth")
        self.post("5")
        (r,) = self.records()
        self.assertEqual(r["ex"], "sent")                          # never "posted" or confirmed
        self.assertEqual(self.execs(), [])
        self.later(61)
        self.lua.execute('Mock.FireEvent("AUCTION_HOUSE_CLOSED")')
        (e,) = self.execs()
        self.assertEqual((e["d"], e["r"], e["mt"], e["id"]), (r["d"], "unknown", "timeout", ""))
        self.assertEqual(e["e"].split(":")[2], "2")                # its own number in the session

    def test_a_delayed_creation_event_confirms_the_only_post_waiting(self):
        self.select("Linen Cloth")
        self.post("5")
        self.later(20)
        self.created(777)
        (e,) = self.execs()
        self.assertEqual((e["r"], e["id"], e["mt"]), ("confirmed", "777", "single"))
        self.later(61)
        self.lua.execute('Mock.FireEvent("AUCTION_HOUSE_CLOSED")')
        self.assertEqual(len(self.execs()), 1)                     # nothing more

    def test_an_auction_house_error_fails_the_only_post_waiting(self):
        self.select("Linen Cloth")
        self.post("5")
        self.lua.execute('Mock.FireEvent("AUCTION_HOUSE_SHOW_ERROR", 3)')
        (e,) = self.execs()
        self.assertEqual((e["r"], e["mt"]), ("failed", "error"))
        self.assertIn("AUCTION_HOUSE_SHOW_ERROR 3", e["dt"])

    def test_events_that_could_be_another_post_never_confirm(self):
        self.select("Linen Cloth")
        self.post("5")
        self.select("Wool Cloth")
        self.post("2")
        self.lua.execute('Mock.FireEvent("AUCTION_HOUSE_SHOW_ERROR", 3)')   # which post? none told
        self.assertEqual(self.execs(), [])
        self.created(901)                                          # two different posts waiting
        (e,) = self.execs()
        self.assertEqual((e["r"], e["mt"]), ("unknown", "fifo"))
        self.later(61)
        self.lua.execute('Mock.FireEvent("AUCTION_HOUSE_CLOSED")')
        self.assertEqual([x["r"] for x in self.execs()], ["unknown", "unknown"])

    def test_two_identical_posts_never_get_an_individual_id(self):
        """Review P0-17b: two identical posts sent before either creation
        event; after the first event only one post waits, but either id could
        be either post: neither is confirmed."""
        self.select("Linen Cloth")
        self.post("5")
        self.select("Linen Cloth")
        self.post("5")
        self.created(901)
        self.created(902)
        self.assertEqual([(x["r"], x["mt"]) for x in self.execs()],
                         [("unknown", "same"), ("unknown", "same")])
        log = self.lua.globals().PriceBrokerForeverDB.postLog
        n = len(log)
        self.assertEqual([log[n - 1].idMatch, log[n].idMatch], ["same", "same"])
        self.later(61)
        self.lua.execute('Mock.FireEvent("AUCTION_HOUSE_CLOSED")')
        self.assertEqual(len(self.execs()), 2)                     # nothing more

    def test_a_foreign_post_in_the_window_makes_the_event_unknown(self):
        self.select("Linen Cloth")
        self.lua.execute("C_AuctionHouse.PostItem(nil, 2, 1, nil, 100)")   # Blizzard tab
        self.post("5")
        self.created(902)
        (e,) = self.execs()
        self.assertEqual((e["r"], e["mt"]), ("unknown", "foreign"))

    def test_an_error_during_a_purchase_is_not_the_posts(self):
        self.select("Linen Cloth")
        self.post("5")
        self.ns.Buy.inflight = self.lua.table(kind="item", quantity=1, entry=self.lua.table())
        self.lua.execute('Mock.FireEvent("AUCTION_HOUSE_SHOW_ERROR", 3)')
        self.assertEqual([e["r"] for e in self.execs()], [])

    def test_a_cancelled_dialog_waits_for_no_evidence(self):
        self.mock.needsConfirmation = True
        self.select("Old Sword")
        self.ui.SetPrice(self.ui, 25000, None, True)
        self.ui.d.postButton.Click(self.ui.d.postButton)
        self.lua.execute("StaticPopupDialogs.AUCTION_HOUSE_POST_WARNING.OnCancel()")
        self.later(61)
        self.lua.execute('Mock.FireEvent("AUCTION_HOUSE_CLOSED")')
        self.assertEqual(self.execs(), [])
        self.assertEqual(self.records()[0]["ex"], "cancelled")

    # -- review P0-18: the decision id is in the post log -------------------------------

    def test_the_post_log_names_its_decision(self):
        self.select("Linen Cloth")
        self.post("5")
        (r,) = self.records()
        log = self.lua.globals().PriceBrokerForeverDB.postLog
        self.assertEqual((log[1].decision, log[1].journal), (r["d"], 1))

    def test_journal_off_records_nothing_new_and_keeps_what_waits(self):
        self.select("Linen Cloth")
        self.post("1")
        self.lua.globals().SlashCmdList.PRICEBROKERFOREVER("journal off")
        self.select("Linen Cloth")
        self.post("1")
        self.assertEqual(len(self.mock.posts), 2)
        self.assertEqual(len(self.records()), 1)                   # the first one stays
        log = self.lua.globals().PriceBrokerForeverDB.postLog
        self.assertEqual((log[2].decision, log[2].journal), (None, 0))
        self.assertIn("off", self.j.LoadPart())
        self.later(61)
        self.lua.execute('Mock.FireEvent("AUCTION_HOUSE_CLOSED")')
        self.assertEqual(len(self.execs()), 1)                     # evidence of the first still recorded
        self.ack({self.j.session: "1-2"}, days_later=8)
        self.reload()                                              # and the import still clears it
        self.assertEqual(self.posts() + self.execs(), [])
        # PR 8 (review P0-39): an opportunity open when it went off still ends,
        # with its record, but never inferred held across the unobserved gap
        self.assertEqual([(r["a"], r["ev"], r["em"], r["oc"], r["i"]) for r in self.records()],
                         [("UNRESOLVED", "unknown", "interrupted", "interrupted", "2592")])
        self.lua.globals().SlashCmdList.PRICEBROKERFOREVER("journal on")
        self.select("Linen Cloth")
        self.post("1")
        self.assertEqual(len(self.posts()), 1)

    # -- review P1-20: the recommendation as one observation -----------------------------

    def test_the_recommendation_is_kept_as_it_was_shown(self):
        self.select("Linen Cloth")
        rec = self.ui.journalRec
        changed = self.lua.eval("function(r) return pcall(function() r.rp = 1 end) end")(rec)
        self.assertFalse(changed[0] if isinstance(changed, tuple) else changed)   # read-only
        shown = (rec.rt, rec.rp, rec.rd, rec.rm, rec.rh)
        self.later(30)
        self.ns.settings.priceMode = "undercut"                   # settings change before the click
        self.ns.settings.duration = 1                             # 2 h instead of the advice
        self.post("5")
        (r,) = self.records()
        self.assertEqual((r["rt"], r["rp"], r["rd"], r["rm"], r["rh"]),
                         tuple(str(v) for v in shown))
        self.assertEqual((r["am"], r["ad"], r["a"]), ("undercut", "2", "OVERRIDE"))
        self.assertNotEqual(r["ah"], r["rh"])
        self.assertEqual(r["rc"].split(",")[:2], ["USER_DURATION", "SETTINGS_CHANGED"])
        self.assertEqual(int(r["t"]) - int(r["rt"]), 30)

    def test_quantity_overrides_only_when_the_recommendation_had_one(self):
        self.select("Linen Cloth")
        self.assertIsNone(self.ui.journalRec.rq)
        self.post("3")                                             # 3 of 20: still POST
        self.assertEqual(self.records()[0]["a"], "POST")
        self.assertEqual(self.records()[0]["rq"], "")
        item = self.select("Linen Cloth")
        self.ui.journalRec = self.j.Recommend(item, self.lua.table(kind="POST", price=1000, quantity=10))
        self.post("4")
        r = self.records()[1]
        self.assertEqual((r["rq"], r["aq"], r["a"]), ("10", "4", "OVERRIDE"))
        self.assertIn("USER_QUANTITY", r["rc"])


if __name__ == "__main__":
    unittest.main()
