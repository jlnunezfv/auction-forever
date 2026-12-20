"""Runs Price Broker Forever's Lua code against a fake WoW API (needs
`pip install lupa`).

Run from the repository root:  python -m unittest discover -s addon/tests
"""

import unittest
from pathlib import Path

from lupa import lua51

ADDON = Path(__file__).resolve().parents[1] / "PriceBrokerForever"
HERE = Path(__file__).resolve().parent

APP_DATA = """
PriceBrokerForever_AppData = {
  formatVersion = 1, generatedAt = 1767225600 - 7200, region = "eu",
  homeMarket = "pve_horde",
  realms = { ["Pvprealm"] = "pvp" },
  suffixes = { [12722] = "of the Bear" },
  fields = { "p2", "p8", "p24", "floor", "p50", "max", "grade", "vel", "stack" },
  markets = {
    pve_horde = { name = "PvE Horde", items = {
        [2589] = { 1200, 1000, 900, 800, 1000, 1500, "A", 12.5, 20 },
        [2592] = { nil, nil, 3000, nil, 2800, nil, "C", 0.2, 1 },
      }, variants = { [15000] = { ["of the Bear"] = { 50000, 40000, 30000, 25000, 40000, 60000, "B", 0.1, 1 } } } },
    pvp_horde = { name = "PvP Horde", items = { [2589] = { 2200, 2000, 1900, 1800, 2000, 2500, "A", 3, 20 } } },
    pve_neutral = { name = "PvE Neutral", items = { [2589] = { 700, 600, 500, 400, 600, 900, "B", 1, 20 } } },
  },
}
"""


def toc(field=None):
    files, meta = [], {}
    for line in (ADDON / "PriceBrokerForever.toc").read_text().splitlines():
        line = line.strip()
        if line.startswith("##"):
            k, _, v = line[2:].partition(":")
            meta[k.strip()] = v.strip()
        elif line and not line.startswith("#"):
            files.append(line)
    return files, meta


class BrokerTestCase(unittest.TestCase):
    app_data = APP_DATA
    # Report 45 §18: automatic flips are locked in the addon (Buy.AUTO_FLIPS_LOCKED).
    # Most tests drive the buy mechanics with automatic ("flip") entries and check
    # the rules that apply once the lock is lifted, so the lock is lifted for them
    # after loading. test_autoflip_lock.py keeps the real value (False here) and
    # checks the lock itself.
    lift_auto_flip_lock = True

    def setUp(self):
        self.lua = lua51.LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute((HERE / "broker_mock.lua").read_text())
        self.lua.execute("math.randomseed(4242)")   # same installation ids in every run
        if getattr(self, "extra_mock", None):  # more fakes, before the addon's files load
            self.lua.execute(self.extra_mock)
        if self.app_data:
            self.lua.execute(self.app_data)
        if getattr(self, "app_extra", None):  # more app data, kept across reload()
            self.lua.execute(self.app_extra)
        if getattr(self, "saved", None):  # SavedVariables of an earlier session (reload)
            self.lua.execute(self.saved)
        self.ns = self.lua.table()
        files, _meta = toc()
        for name in files:
            chunk = self.lua.eval("function(code, name) return assert(loadstring(code, name)) end")(
                (ADDON / name).read_text(), name)
            chunk("PriceBrokerForever", self.ns)
        self.mock = self.lua.globals().Mock
        if self.lift_auto_flip_lock and self.ns.Buy:
            self.ns.Buy.AUTO_FLIPS_LOCKED = False
        self.lua.execute('Mock.FireEvent("ADDON_LOADED", "PriceBrokerForever")')
        if self.lift_auto_flip_lock and self.ns.Intent:
            self.allow_auto_spend()

    def allow_auto_spend(self, cap=10 ** 12, window_h=24):
        """Report 45 B2a: an automatic flip is bought only within the app's
        spending limit (AppData.autoSpend) and on the installation it names.
        Tests of the buy mechanics behind the lock get a limit that fits every
        purchase, for this installation (test_intent_b2a.py checks the limit)."""
        self.lua.execute(f"""local app = PriceBrokerForever_AppData
            if app then app.autoSpend = app.autoSpend or {{ cap = {cap}, windowH = {window_h},
              install = '{self.ns.Intent.Install()}' }} end""")

    def run_lua(self, code):
        return self.lua.execute(code)

    def bag(self, bag, slot, item_id, count=1, link=None, bound=False, name=None):
        link = link or f"|cffffffff|Hitem:{item_id}::::::::60:::::|h[Item {item_id}]|h|r"
        self.lua.execute(
            f"Mock.bags[{bag}] = Mock.bags[{bag}] or {{}};"
            f"Mock.bags[{bag}][{slot}] = {{ itemID = {item_id}, stackCount = {count},"
            f" hyperlink = [[{link}]], itemName = [[{name or f'Item {item_id}'}]], iconFileID = 1,"
            f" quality = 1, isBound = {'true' if bound else 'false'} }}")

    def open_ah(self):
        self.lua.execute("""
            Mock.CreateAuctionHouseFrame()
            Mock.FireEvent("ADDON_LOADED", "Blizzard_AuctionHouseUI")
            Mock.FireEvent("AUCTION_HOUSE_SHOW")
        """)

    def suggest(self, entry_lua, auctions_lua="{}", flip="nil", flip_from="nil", check="nil",
                **settings):
        s = {"sellWithin": 8, "priceMode": "smart", "undercutPercent": 0, "respectFloor": True}
        s.update(settings)
        fields = ", ".join(f"{k} = {self.lua_value(v)}" for k, v in s.items())
        price, reason, *_ = self.lua.eval(f"(function() return ns_Data.Suggest({entry_lua}, {auctions_lua},"
                                          f" {{ {fields} }}, {flip}, {flip_from}, nil, nil, nil,"
                                          f" {check}) end)()")
        return price, reason

    @staticmethod
    def lua_value(v):
        if isinstance(v, bool):
            return "true" if v else "false"
        if isinstance(v, str):
            return f'"{v}"'
        return str(v)


class DataTest(BrokerTestCase):
    def setUp(self):
        super().setUp()
        self.lua.globals().ns_Data = self.ns.Data

    def test_toc(self):
        files, meta = toc()
        self.assertEqual(meta["Interface"], "16001")
        self.assertEqual(meta["SavedVariables"], "PriceBrokerForeverDB, PriceBrokerForeverGold")
        self.assertEqual(meta["OptionalDeps"], "PriceBrokerForever_Data")
        for name in files:
            self.assertTrue((ADDON / name).is_file(), name)

    def test_loaded_message_and_defaults(self):
        self.lua.execute('SlashCmdList.PRICEBROKERFOREVER("")')
        printed = "\n".join(self.mock.printed.values())
        # 2.0.0: one load line, the same shape as the other addons'. PR A0: this
        # file (no snapshotTimes, an app before PR A0) only says when it was
        # written, and the line says so (addon/tests/test_data_age_a0.py: the scan's age)
        self.assertEqual(self.mock.printed[1], "|cff4fc3f7Price Broker Forever|r vtest (build dev) loaded - prices exported 2.0 h ago"
                         " (PvE Horde) - sell queue empty - buy list 0 - Smart, 8 h, duration Auto - tabs AF-Sell / AF-Buy - /pbf for details.")
        self.assertIn("vtest (build dev) loaded", printed)
        self.assertIn("exported 2025-12-31 22:00 (2.0 h ago), region eu", printed)
        self.assertIn("Items with a price: 5 (PvE Horde 3, PvE Neutral 1, PvP Horde 1)", printed)
        self.assertIn("Realm Testrealm: PvE server (the app's My auction house)", printed)
        self.assertIn("Home market: PvE Horde", printed)
        self.assertNotIn("more than a day old", printed)
        db = self.lua.globals().PriceBrokerForeverDB
        self.assertEqual(db.settings.sellWithin, 8)
        self.assertEqual(db.settings.priceMode, "smart")

    def test_saved_settings_are_kept(self):
        self.lua.execute("PriceBrokerForeverDB = { settings = { sellWithin = 24 },"
                         " lastPrices = { ['2589'] = { price = 5 } } }")
        self.ns.InitDB()
        db = self.lua.globals().PriceBrokerForeverDB
        self.assertEqual(db.settings.sellWithin, 24)
        self.assertEqual(db.settings.priceMode, "smart")
        self.assertEqual(db.lastPrices["2589"].price, 5)

    def test_market_auto_from_home_market_and_npc(self):
        key, how = self.ns.Data.CurrentMarket(self.ns.Data)
        self.assertEqual((key, how), ("pve_horde", "home"))
        self.mock.npcFaction = None
        key, _ = self.ns.Data.CurrentMarket(self.ns.Data)
        self.assertEqual(key, "pve_neutral")

    def test_market_from_realm_and_manual(self):
        self.mock.realm = "Pvprealm"
        self.assertEqual(self.ns.Data.CurrentMarket(self.ns.Data)[0], "pvp_horde")
        self.ns.SetSetting("market", "pve_neutral")
        self.assertEqual(tuple(self.ns.Data.CurrentMarket(self.ns.Data)), ("pve_neutral", "manual"))

    def test_market_names(self):
        self.assertEqual(self.ns.Data.MarketName("pve_horde"), "PvE Horde")
        self.assertEqual(self.ns.Data.MarketName("rp_pvp_alliance"), "RP-PvP Alliance")
        self.assertEqual(list(self.ns.Data.MarketKeys(self.ns.Data).values()),
                         ["pve_horde", "pve_neutral", "pvp_horde"])

    def test_entry_and_suffix(self):
        e = self.ns.Data.Entry(self.ns.Data, 2589, "", "pve_horde")
        self.assertEqual((e.p2, e.p8, e.p24, e.floor, e.grade), (1200, 1000, 900, 800, "A"))
        link = "|cff1eff00|Hitem:15000::::::::60::::1:12722:::|h[Ring of the Bear]|h|r"
        self.assertEqual(self.ns.Data.SuffixOf(self.ns.Data, link), "of the Bear")
        e = self.ns.Data.EntryForLink(self.ns.Data, 15000, link, "pve_horde")
        self.assertEqual(e.p8, 40000)
        self.assertEqual(self.ns.Data.SuffixOf(self.ns.Data, "|Hitem:2589::::::::60:::::|h"), "")
        self.assertIsNone(self.ns.Data.Entry(self.ns.Data, 99999, "", "pve_horde"))

    def test_app_price_falls_back_to_other_horizon(self):
        e = self.ns.Data.Entry(self.ns.Data, 2592, "", "pve_horde")
        self.assertEqual(tuple(self.ns.Data.AppPrice(e, 2)), (3000, 24))
        self.assertEqual(tuple(self.ns.Data.AppPrice(e, 8)), (3000, 24))

    def test_suggest_app_mode(self):
        e = "{ p2 = 1200, p8 = 1000, p24 = 900, floor = 800 }"
        price, reason = self.suggest(e, "{ { unitPrice = 950, quantity = 5 } }", priceMode="app")
        self.assertEqual(price, 1000)
        self.assertIn("8 h", reason)
        price, _ = self.suggest(e, priceMode="app", sellWithin=2)
        self.assertEqual(price, 1200)

    def test_suggest_smart_undercuts_cheaper_auction(self):
        e = "{ p2 = 1200, p8 = 1000, p24 = 900, floor = 800 }"
        price, reason = self.suggest(e, "{ { unitPrice = 950, quantity = 5 }, { unitPrice = 900, quantity = 2, mine = true } }")
        self.assertEqual(price, 949)   # own auctions are ignored
        self.assertIn("undercut", reason)
        # Cheaper auctions sold since the download: follow the market up.
        price, reason = self.suggest(e, "{ { unitPrice = 1100, quantity = 5 } }")
        self.assertEqual(price, 1099)
        self.assertIn("above the app price", reason)
        # ... by at most maxRaisePercent (a lone dear listing).
        price, reason = self.suggest(e, "{ { unitPrice = 5000, quantity = 1 } }")
        self.assertEqual(price, 1500)
        self.assertIn("50 %", reason)
        price, _ = self.suggest(e, "{ { unitPrice = 1100, quantity = 5 } }", maxRaisePercent=0)
        self.assertEqual(price, 1000)
        price, _ = self.suggest(e, "{ { unitPrice = 1100, quantity = 5 } }",
                                neverBelowCheapest=False)
        self.assertEqual(price, 1000)

    def test_suggest_never_below_cheapest_in_app_mode(self):
        # The reported case: app 8 h price 5g99s99c (its download still saw a
        # 6g auction), cheapest auction on sale now 7g.
        e = "{ p8 = 59999, p24 = 69999, floor = 59997 }"
        now = "{ { unitPrice = 70000, quantity = 1 }, { unitPrice = 78800, quantity = 1 } }"
        price, reason = self.suggest(e, now, priceMode="app")
        self.assertEqual(price, 69999)
        self.assertIn("never below the cheapest", reason)
        price, _ = self.suggest(e, now, priceMode="app", neverBelowCheapest=False)
        self.assertEqual(price, 59999)

    def test_suggest_respects_floor(self):
        e = "{ p8 = 1000, floor = 800 }"
        # the floor above the cheapest other auction: wait (no price)
        price, reason = self.suggest(e, "{ { unitPrice = 500, quantity = 5 } }")
        self.assertIsNone(price)
        self.assertIn("Wait", reason)
        price, reason = self.suggest(e, "{ { unitPrice = 500, quantity = 5 } }",
                                     waitAboveCheapest=False)
        self.assertEqual(price, 800)
        self.assertIn("floor", reason)
        # the floor under the cheapest: raised to the floor as before
        price, reason = self.suggest("{ p8 = 700, floor = 800 }",
                                     "{ { unitPrice = 900, quantity = 5 } }", priceMode="app",
                                     neverBelowCheapest=False)
        self.assertEqual(price, 800)
        price, _ = self.suggest(e, "{ { unitPrice = 500, quantity = 5 } }", respectFloor=False)
        self.assertEqual(price, 499)

    def test_suggest_undercut_percent_and_silver_step(self):
        e = "{ p8 = 100000 }"
        price, _ = self.suggest(e, "{ { unitPrice = 50000, quantity = 1 } }", priceMode="undercut",
                                undercutPercent=5)
        self.assertEqual(price, 47500)
        self.mock.copper = False
        price, _ = self.suggest(e, "{ { unitPrice = 50050, quantity = 1 } }", priceMode="undercut")
        self.assertEqual(price, 50000)
        price, _ = self.suggest(e, "{ { unitPrice = 50000, quantity = 1 } }", priceMode="undercut")
        self.assertEqual(price, 49900)

    def test_suggest_flip_mode(self):
        entry = "{ p8 = 1000, floor = 800 }"
        ok = '{ ok = true, status = "supported" }'      # Data:FlipCheck: still selling (decision 12)
        price, reason = self.suggest(entry, flip=1300, flip_from='"bought"', check=ok, priceMode="flip")
        self.assertEqual(price, 1300)
        self.assertIn("flip resale price the app calculated when you bought it", reason)
        # cheaper auctions do not pull a flip price down ...
        price, _ = self.suggest(entry, "{ { unitPrice = 1100 } }", flip=1300, check=ok, priceMode="flip")
        self.assertEqual(price, 1300)
        # ... but it is never far below the cheapest auction on sale
        price, reason = self.suggest(entry, "{ { unitPrice = 1500 } }", flip=1300, check=ok,
                                     priceMode="flip")
        self.assertEqual(price, 1499)
        self.assertIn("above the flip resale price", reason)
        # not a flip: the smart price
        price, reason = self.suggest(entry, "{ { unitPrice = 950 } }", priceMode="flip")
        self.assertEqual(price, 949)
        # other modes ignore the flip price
        price, _ = self.suggest(entry, flip=1300, priceMode="app")
        self.assertEqual(price, 1000)

    def test_suggest_without_anything(self):
        price, reason = self.suggest("nil")
        self.assertIsNone(price)
        self.assertIn("type a price", reason)
        price, reason = self.suggest("nil", "{ { unitPrice = 700, quantity = 1 } }", priceMode="app")
        self.assertEqual(price, 699)

    def test_duration_index(self):
        d = self.ns.Data.DurationIndex
        self.assertEqual(d(self.lua.eval("{ sellWithin = 2, duration = 0 }")), 1)
        self.assertEqual(d(self.lua.eval("{ sellWithin = 8, duration = 0 }")), 2)
        self.assertEqual(d(self.lua.eval("{ sellWithin = 24, duration = 0 }")), 3)
        self.assertEqual(d(self.lua.eval("{ sellWithin = 2, duration = 3 }")), 3)

    def test_duration_index_follows_the_app(self):
        d = self.ns.Data.DurationIndex
        entry = self.lua.eval("{ p8 = 1000, l8 = 24 }")
        self.assertEqual(d(self.lua.eval("{ sellWithin = 8, duration = 0 }"), entry), 3)
        # a duration chosen by hand wins
        self.assertEqual(d(self.lua.eval("{ sellWithin = 8, duration = 1 }"), entry), 1)
        # no listing from the app: shortest that covers "sell within"
        self.assertEqual(d(self.lua.eval("{ sellWithin = 8, duration = 0 }"),
                           self.lua.eval("{ p8 = 1000 }")), 2)

    def test_timing_text(self):
        t = self.ns.Data.TimingText
        self.assertIsNone(t(None, 8, 1000))
        self.assertIn("Sell now", t(self.lua.eval("{ when = 'now' }"), 8, 1000))
        text = t(self.lua.eval("{ when = 'later', at = 1000 + 6 * 3600, gain = 0.07 }"), 8, 1000)
        self.assertIn("Wait 6 h", text)
        self.assertIn("+7 %", text)
        # the wait is over
        self.assertIn("is over", t(self.lua.eval("{ when = 'later', at = 900 }"), 8, 1000))
        text = t(self.lua.eval("{ when = 'stuck', unsold = 3, expired = 2, cancelled = 1 }"),
                 8, 1000)
        self.assertIn("3 of your auctions", text)
        self.assertIn("0 sold, 2 expired, 1 cancelled, 3 unsold in a row", text)

    def test_every_wait_has_a_time(self):
        """2.1.0: a floor Wait counts the live units under the floor / sales per hour."""
        e = "{ p8 = 1000, floor = 800, vel = 10 }"
        auctions = "{ { unitPrice = 500, quantity = 30 }, { unitPrice = 700, quantity = 20 }," \
                   " { unitPrice = 900, quantity = 99 }, { unitPrice = 600, quantity = 7, mine = true } }"
        price, reason, est = self.lua.eval(
            f"(function() return ns_Data.Suggest({e}, {auctions}, {{ sellWithin = 8,"
            f" priceMode = 'smart', undercutPercent = 0, respectFloor = true }}, nil, nil, nil, 1000) end)()")
        self.assertIsNone(price)
        self.assertTrue(reason.startswith("Wait: the app's floor"))
        self.assertIn("50 units are listed under", reason)   # own units left out
        self.assertEqual(est.source, "live")
        self.assertEqual(est.hours, 5)                        # 50 units / 10 an hour
        self.assertEqual(est.at, 1000 + 5 * 3600)
        self.assertIn("Wait about 5 h, until", self.ns.Data.WaitHeadline(est))

    def test_wait_without_a_rate_rechecks(self):
        est = self.ns.Data.WaitEstimate(self.lua.eval("{ floor = 800 }"),
                                        self.lua.eval("{ { unitPrice = 500, quantity = 3 } }"), 800, 1000)
        self.assertEqual(est.source, "recheck")
        self.assertEqual(est.hours, 6)
        # capped at waitMaxH (72 h) and said so
        est = self.ns.Data.WaitEstimate(self.lua.eval("{ vel = 0.01 }"),
                                        self.lua.eval("{ { unitPrice = 500, quantity = 300 } }"), 800, 1000)
        self.assertTrue(est.long)
        self.assertIn("more than 3 days", self.ns.Data.WaitHeadline(est))

    def test_queue_wait_never_turns_into_sell_now(self):
        """Before 2.1.0 a queue advice with no time (at = download time) said Sell now."""
        t = self.ns.Data.Timing
        advice = t(self.lua.eval("{ when = 'queue', waitH = 0, at = 900, floor = 800 }"), 8, 1000)[0]
        self.assertEqual(advice.tone, "wait")
        self.assertIn("Wait about 6 h", advice.text)
        # live auctions: counted again; none left under the floor = sell now
        live = self.lua.eval("{ { unitPrice = 500, quantity = 40 } }")
        advice = t(self.lua.eval("{ when = 'queue', floor = 800, vel = 20 }"), 8, 1000, live)[0]
        self.assertIn("Wait about 2 h", advice.text)
        live = self.lua.eval("{ { unitPrice = 900, quantity = 40 } }")
        advice = t(self.lua.eval("{ when = 'queue', floor = 800, vel = 20 }"), 8, 1000, live)[0]
        self.assertEqual(advice.tone, "now")
        # 2.10.1: a done live search with nothing on sale (or only your own) = sell now
        for live in ("{}", "{ { unitPrice = 500, quantity = 1, mine = true } }"):
            advice = t(self.lua.eval("{ when = 'queue', floor = 800, vel = 20 }"), 8, 1000,
                       self.lua.eval(live))[0]
            self.assertEqual(advice.tone, "now")
            self.assertNotIn("too many units", advice.text)
        # a later advice without `at` still has a time
        advice = t(self.lua.eval("{ when = 'later', waitH = 3 }"), 8, 1000)[0]
        self.assertIn("Wait 3 h", advice.text)

    def test_money_text(self):
        self.assertEqual(self.ns.MoneyText(123456), "12g 34s 56c")
        self.assertEqual(self.ns.MoneyText(10005), "1g 0s 5c")
        self.assertEqual(self.ns.MoneyText(0), "0c")


    def test_bag_price_column(self):
        """2.1.0: the bag list shows the same app price as the tab, and says what it is."""
        ui = self.ns.UI
        settings = self.lua.eval("{ sellWithin = 8 }")
        text, note = ui.BagPriceText(self.lua.eval("{ p8 = 1000 }"), settings, 1000)
        self.assertNotIn("|cff", text)
        self.assertIn("within 8 h", note)
        # only the usual sale price (the app has no price above its floor): grey
        text, note = ui.BagPriceText(self.lua.eval("{ p50 = 26, floor = 47, when = 'queue' }"), settings, 1000)
        self.assertTrue(text.startswith("|cff9d9d9d"))
        self.assertIn("usual sale price", note)
        self.assertIn("Wait about", note)
        # a price, but the app says wait: orange
        text, note = ui.BagPriceText(self.lua.eval("{ p8 = 1000, when = 'later', at = 1000 + 7200 }"),
                                     settings, 1000)
        self.assertTrue(text.startswith("|cfff0a030"))
        self.assertIn("Wait 2 h", note)
        text, _ = ui.BagPriceText(None, settings, 1000)
        self.assertIn("no price", text)

    def test_no_auctions_always_fills_a_price(self):
        """With nothing on sale the floor never makes it Wait: the field is filled."""
        price, _ = self.suggest("{ p50 = 26, floor = 47, when = 'queue' }")
        self.assertEqual(price, 47)


class NoAppDataTest(BrokerTestCase):
    app_data = None

    def test_problem_and_suggestion_without_data(self):
        self.assertIn("No prices", self.ns.Data.Problem(self.ns.Data))
        printed = "\n".join(self.mock.printed.values())
        self.assertIn("No prices", printed)
        self.assertIn("vtest (build dev) loaded", printed)
        self.assertEqual(self.ns.Data.CurrentMarket(self.ns.Data)[0], "pve_horde")


class FlowTest(BrokerTestCase):
    def setUp(self):
        super().setUp()
        self.bag(0, 1, 2589, 20, name="Linen Cloth")
        self.bag(0, 2, 2589, 7, name="Linen Cloth")
        self.bag(1, 3, 2592, 4, name="Wool Cloth")
        self.bag(1, 4, 6948, 1, bound=True, name="Hearthstone")
        self.bag(2, 1, 1234, 1, name="Old Sword")
        self.lua.execute("Mock.classes[1234] = 2; Mock.commodity[2589] = true; Mock.commodity[2592] = true")
        self.open_ah()
        self.ui = self.ns.UI

    def test_prints_market_when_ah_opens(self):
        self.assertIn("Auction house open: using PvE Horde prices (automatic)",
                      "\n".join(self.mock.printed.values()))

    def test_tabs_go_after_other_addons_tabs(self):
        # Another addon (like Auctionator) adds its tabs after the game's,
        # in its own holder frame, after we were built.
        self.lua.execute("""
            local holder = CreateFrame("Frame", nil, AuctionHouseFrame)
            for i = 1, 4 do
                local t = CreateFrame("Button", "OtherAddonTab" .. i, holder)
                t.cx, t.cy, t.w, t.h = 250 + i * 100, 101, 96, 32
            end
            local hidden = CreateFrame("Button", "OtherHidden", holder)
            hidden.cx, hidden.cy, hidden.w, hidden.h = 1200, 100, 96, 32
            hidden.shown = false
            local far = CreateFrame("Button", "NotATab", AuctionHouseFrame)
            far.cx, far.cy, far.w, far.h = 1500, 400, 96, 32
            Mock.RunTimers()
        """)
        self.assertEqual(self.ui.tab.points[1][2].name, "OtherAddonTab4")
        self.assertEqual(self.ui.tab.points[1][4], 2)
        # Our own tabs are never used as the anchor, even once placed.
        self.ui.tab.cx, self.ui.tab.cy, self.ui.tab.w, self.ui.tab.h = 800, 100, 90, 32
        self.ui.PlaceTabs(self.ui)
        self.assertEqual(self.ui.tab.points[1][2].name, "OtherAddonTab4")

    def other_addon_tabs(self, n):
        self.lua.execute(f"""
            local holder = CreateFrame("Frame", nil, AuctionHouseFrame)
            for i = 1, {n} do
                local t = CreateFrame("Button", "OtherAddonTab" .. i, holder)
                t.cx, t.cy, t.w, t.h = 250 + i * 100, 101, 96, 32
            end
        """)

    def test_full_tab_row_moves_our_tabs_to_a_second_row(self):
        self.lua.execute("AuctionHouseFrame.cx, AuctionHouseFrame.w = 400, 800")  # right edge 800
        self.ui.tab.w = 110
        self.ns.Buy.UI.tab.w = 100
        self.other_addon_tabs(5)            # right-most ends at 798
        self.lua.execute("Mock.RunTimers()")
        self.lua.globals().ns_UI = self.ui
        self.assertTrue(self.lua.eval("ns_UI.tab.points[1][2] == AuctionHouseFrame.Tabs[1]"))
        self.assertEqual(self.ui.tab.points[1][1], "TOPLEFT")
        self.assertEqual(self.ui.tab.points[1][3], "BOTTOMLEFT")
        self.assertTrue(self.ui.secondRow)
        buy_point = self.ns.Buy.UI.tab.points[1]
        self.assertEqual(buy_point[2].name, "PriceBrokerForeverTab")
        # With room on the row, they stay on it.
        self.lua.execute("AuctionHouseFrame.w = 2000")
        self.ui.PlaceTabs(self.ui)
        self.assertFalse(self.ui.secondRow)
        self.assertEqual(self.ui.tab.points[1][2].name, "OtherAddonTab5")

    def test_other_addon_tab_click_hides_our_page_and_ours_covers_theirs(self):
        self.other_addon_tabs(2)
        self.lua.execute("Mock.RunTimers()")
        self.ui.tab.Click(self.ui.tab)
        self.assertTrue(self.ui.panel.shown)
        self.assertTrue(self.ui.panel.solid is not None)
        other = self.lua.globals().OtherAddonTab2
        other.Click(other)
        self.assertFalse(self.ui.panel.shown)
        self.assertFalse(self.ui.tab.selected)
        buy = self.ns.Buy.UI
        buy.tab.Click(buy.tab)
        self.assertTrue(buy.panel.shown)
        other.Click(other)
        self.assertFalse(buy.panel.shown)

    def test_tabs_follow_game_tabs_without_other_addons(self):
        self.lua.execute("Mock.RunTimers()")
        ah = self.lua.globals().AuctionHouseFrame
        self.lua.globals().ns_UI = self.ui
        self.assertTrue(self.lua.eval("ns_UI.tab.points[1][2] == AuctionHouseFrame.Tabs[3]"))
        self.assertEqual(self.ui.tab.points[1][4], -15)

    def test_tab_is_added_without_touching_blizzard_tabs(self):
        ah = self.lua.globals().AuctionHouseFrame
        self.assertEqual(len(ah.Tabs), 3)
        self.assertEqual(self.ui.tab.text, "AF-Sell")   # PO 17-12: AF- prefix (10G.2-B: "Sell")
        self.assertFalse(self.ui.panel.shown)
        self.ui.tab.Click(self.ui.tab)
        self.assertTrue(self.ui.panel.shown)
        self.lua.globals().ns_UI = self.ui
        self.assertTrue(self.lua.eval("AuctionHouseFrame.displayMode == ns_UI.DISPLAY_MODE"))
        self.assertEqual(ah.selectedTab, 0)
        self.assertTrue(self.ui.tab.selected)
        ah.SetDisplayMode(ah, "Buy")
        self.assertFalse(self.ui.panel.shown)
        self.assertFalse(self.ui.tab.selected)

    def test_bags_grouped_by_class(self):
        self.ui.tab.Click(self.ui.tab)
        rows = self.ui.bagList.data
        kinds = []
        for i in range(1, len(rows) + 1):
            r = rows[i]
            kinds.append(("H", r.text or r.group.name) if r.header else (r.item.name, r.item.count))
        # 2.0.0: no sell queue from the app: the items with the most gold expected first
        # (27 x 1000c, 4 x 3000c), then every bag item by class, open
        self.assertEqual(kinds, [("H", "Best to sell now"), ("Linen Cloth", 27), ("Wool Cloth", 4),
                                 ("H", "Other bag items"),
                                 ("H", "Trade Goods"), ("Linen Cloth", 27), ("Wool Cloth", 4),
                                 ("H", "Weapon"), ("Old Sword", 1)])

    def test_hide_items_without_app_price_and_collapse(self):
        self.ui.tab.Click(self.ui.tab)
        self.ns.SetSetting("hideNoData", True)
        self.assertEqual(len(self.ui.bagList.data), 7)   # best 2 + "Other bag items" + 3
        header = self.ui.bagList.rows[5]
        header.Click(header)
        self.assertEqual(len(self.ui.bagList.data), 5)
        others = self.ui.bagList.rows[4]
        self.assertEqual(others.entry.text, "Other bag items")
        others.Click(others)                             # fold the rest of the bags
        self.assertEqual(len(self.ui.bagList.data), 4)

    def select(self, name):
        rows = self.ui.bagList.data
        for i in range(1, len(rows) + 1):
            if rows[i].item and rows[i].item.name == name:
                self.ui.SelectItem(self.ui, rows[i].item)
                return rows[i].item
        raise AssertionError(name)

    def test_select_searches_and_fills_price(self):
        self.ui.tab.Click(self.ui.tab)
        self.select("Linen Cloth")
        self.assertEqual(len(self.mock.searches), 1)
        self.assertEqual(self.mock.searches[1].itemKey.itemID, 2589)
        self.assertEqual(self.ui.d.money.Get(self.ui.d.money), 1000)   # app 8 h price
        self.assertEqual(self.ui.d.qty.text, "27")
        self.lua.execute("""Mock.results[2589] = {
            { unitPrice = 950, quantity = 40, owners = {"Bob"}, numOwnerItems = 0, containsOwnerItem = false, timeLeftSeconds = 3600 },
            { unitPrice = 990, quantity = 10, owners = {"Me"}, numOwnerItems = 10, containsOwnerItem = true } }
            Mock.FireEvent("COMMODITY_SEARCH_RESULTS_UPDATED", 2589)""")
        self.assertEqual(len(self.ui.auctionList.data), 2)
        self.assertEqual(self.ui.d.money.Get(self.ui.d.money), 949)
        self.assertIn("50 on sale", self.ui.d.state.text)

    def test_user_price_is_not_overwritten_by_results(self):
        self.ui.tab.Click(self.ui.tab)
        self.select("Linen Cloth")
        m = self.ui.d.money
        m.gold.SetText(m.gold, "2")
        m.gold.scripts.OnTextChanged(m.gold, True)
        self.lua.execute("""Mock.results[2589] = { { unitPrice = 950, quantity = 40, owners = {"Bob"}, numOwnerItems = 0 } }
            Mock.FireEvent("COMMODITY_SEARCH_RESULTS_UPDATED", 2589)""")
        self.assertEqual(m.Get(m), 21000)  # 2g + the 1000 copper that was there -> 2g 10s 0c
        self.ui.SetPrice(self.ui, 1234, None, True)
        self.assertEqual(m.Get(m), 1234)

    def test_waits_for_throttle(self):
        self.mock.throttleReady = False
        self.ui.tab.Click(self.ui.tab)
        self.select("Wool Cloth")
        self.assertEqual(len(self.mock.searches), 0)
        self.mock.throttleReady = True
        self.lua.execute('Mock.FireEvent("AUCTION_HOUSE_THROTTLED_SYSTEM_READY")')
        self.assertEqual(len(self.mock.searches), 1)

    def test_post_commodity(self):
        self.ui.tab.Click(self.ui.tab)
        self.select("Linen Cloth")
        self.ui.d.qty.SetText(self.ui.d.qty, "10")
        self.ui.d.postButton.Click(self.ui.d.postButton)
        post = self.mock.posts[1]
        self.assertEqual((post.kind, post.quantity, post.price, post.duration), ("commodity", 10, 1000, 2))
        db = self.lua.globals().PriceBrokerForeverDB
        self.assertEqual(db.lastPrices["2589"].price, 1000)
        log = db.postLog[1]
        self.assertEqual((log.itemID, log.quantity, log.unitPrice, log.market, log.status),
                         (2589, 10, 1000, "pve_horde", "posted"))
        self.assertEqual(log.deposit, 15 * 10 * 2)   # the mock deposit of 10 units, 8 h
        # PR 4 (P1-11): every post has its own number, and our own post is not "foreign"
        self.assertEqual(log.seq, db.postSeq)
        self.assertTrue(self.ns.Post.NoteAuctionID(55))
        self.assertEqual(log.idMatch, "single")
        self.assertFalse(self.ns.Post.ownCall)
        # no search answer yet: the cheapest other auction is not known
        self.assertEqual(log.ahState, "searching")
        self.assertIsNone(log.lowest)
        self.assertEqual((log.appPrice, log.sellWithin, log.priceMode), (1000, 8, "smart"))
        self.assertTrue(log.commodity)

    def test_post_duration_chosen_in_the_post_box(self):
        """2.9.0, 10G.2-F1: the ticket's duration buttons change the duration of one post only."""
        self.ui.tab.Click(self.ui.tab)
        self.select("Linen Cloth")
        d = self.ui.d
        auto, h2, h8, h24 = (d.durButtons[i] for i in range(1, 5))
        self.assertEqual([b.text for b in (auto, h2, h8, h24)], ["Auto", "2 h", "8 h", "24 h"])
        self.assertTrue(auto.locked)
        self.assertIn("Duration 8 h", d.totals.text)
        h24.Click(h24)
        self.assertEqual(self.ui.durationOverride, 3)
        self.assertIn("Duration 24 h (your choice)", d.totals.text)
        self.assertTrue(h24.locked)
        self.assertFalse(auto.locked)
        h2.Click(h2)
        self.assertIn("Duration 2 h (your choice)", d.totals.text)
        auto.Click(auto)                                    # back to the Settings duration
        self.assertIsNone(self.ui.durationOverride)
        self.assertIn("Duration 8 h", d.totals.text)
        h24.Click(h24)
        d.qty.SetText(d.qty, "10")
        d.postButton.Click(d.postButton)
        post = self.mock.posts[1]
        self.assertEqual((post.quantity, post.duration), (10, 3))
        self.assertEqual(self.ns.settings.duration, 0)     # Settings untouched
        # another item starts again from the Settings duration
        self.select("Wool Cloth")
        self.assertIsNone(self.ui.durationOverride)
        self.assertTrue(auto.locked)

    def test_post_records_the_cheapest_other_auction(self):
        self.ui.tab.Click(self.ui.tab)
        self.select("Linen Cloth")
        self.lua.execute("""Mock.results[2589] = {
            { unitPrice = 950, quantity = 40, owners = {"Bob"}, numOwnerItems = 0, containsOwnerItem = false, timeLeftSeconds = 3600 },
            { unitPrice = 900, quantity = 10, owners = {"Me"}, numOwnerItems = 10, containsOwnerItem = true },
            { unitPrice = 1200, quantity = 5, owners = {"Ann"}, numOwnerItems = 0, containsOwnerItem = false } }
            Mock.FireEvent("COMMODITY_SEARCH_RESULTS_UPDATED", 2589)""")
        self.ui.SetPrice(self.ui, 1100, None, True)
        self.ui.d.qty.SetText(self.ui.d.qty, "5")
        self.ui.d.postButton.Click(self.ui.d.postButton)
        log = self.lua.globals().PriceBrokerForeverDB.postLog[1]
        self.assertEqual((log.unitPrice, log.lowest, log.others, log.ahState), (1100, 950, 45, "done"))
        self.assertEqual(log.suggested, 949)

    def test_post_item_with_confirmation_dialog(self):
        self.mock.needsConfirmation = True
        self.ui.tab.Click(self.ui.tab)
        self.select("Old Sword")
        self.assertIsNone(self.ui.d.money.Get(self.ui.d.money))  # no app price, no auctions
        self.ui.SetPrice(self.ui, 25000, None, True)
        self.ui.d.postButton.Click(self.ui.d.postButton)
        self.assertEqual(self.mock.posts[1].kind, "item")
        self.assertEqual(self.mock.posts[1].price, 25000)
        self.assertEqual(len(self.mock.confirms), 0)
        self.assertEqual(len(self.lua.globals().PriceBrokerForeverDB.postLog), 0)
        self.lua.execute("StaticPopupDialogs.AUCTION_HOUSE_POST_WARNING.OnAccept()")
        self.assertEqual(self.mock.confirms[1].price, 25000)
        self.assertEqual(len(self.lua.globals().PriceBrokerForeverDB.postLog), 1)
        self.assertFalse(self.mock.blizzardAccepted)
        # With nothing of ours pending, the game's own Sell tab still works.
        self.lua.execute("StaticPopupDialogs.AUCTION_HOUSE_POST_WARNING.OnAccept()")
        self.assertTrue(self.mock.blizzardAccepted)

    # -- Phase 0 PR 3: diagnostics only read ---------------------------------

    MUTATING = ("PostItem", "PostCommodity", "ConfirmPostItem", "ConfirmPostCommodity",
                "StartCommoditiesPurchase", "ConfirmCommoditiesPurchase", "CancelCommoditiesPurchase",
                "PlaceBid", "CancelAuction", "SendSearchQuery", "SendBrowseQuery")

    def count_mutating_calls(self):
        """Wraps every function of the game that changes something at the
        auction house; returns a function giving how many were called."""
        self.lua.execute("Mock.mutating = {}")
        for name in self.MUTATING:
            self.lua.execute(f"""
                local old = C_AuctionHouse.{name} or function() end
                C_AuctionHouse.{name} = function(...) table.insert(Mock.mutating, "{name}") return old(...) end
            """)
        return lambda: len(self.lua.globals().Mock.mutating)

    def printed(self):
        return "\n".join(self.mock.printed.values())

    def test_diag_reports_and_calls_nothing(self):
        self.ui.tab.Click(self.ui.tab)
        self.select("Linen Cloth")
        calls = self.count_mutating_calls()
        self.lua.execute('SlashCmdList.PRICEBROKERFOREVER("diag")')
        out = self.printed()
        self.assertIn("Versions: Price Broker Forever", out)
        self.assertIn("App data: format", out)
        self.assertIn("Market: PvE Horde (automatic)", out)
        self.assertIn("Post waiting for the game's dialog: none", out)
        self.assertIn("Buy: quote none; purchase open none", out)
        self.assertIn("posts 0/500", out)
        self.assertIn("event trace 0/300", out)
        self.assertEqual(calls(), 0)

    def test_diag_post_is_a_dry_run(self):
        self.ui.tab.Click(self.ui.tab)
        self.select("Linen Cloth")
        self.ui.d.qty.SetText(self.ui.d.qty, "10")
        calls = self.count_mutating_calls()
        self.lua.execute('SlashCmdList.PRICEBROKERFOREVER("diag post")')
        out = self.printed()
        self.assertIn("Post dry run (nothing sent): PostCommodity", out)
        self.assertIn("10 x", out)
        self.assertIn("duration index 2 (8 h)", out)
        self.assertEqual(calls(), 0)
        self.assertIsNone(self.mock.posts[1])
        self.assertEqual(len(self.lua.globals().PriceBrokerForeverDB.postLog), 0)
        # the real Post sends exactly what the dry run showed
        plan = self.ns.Diag.PostPlan()
        self.ui.d.postButton.Click(self.ui.d.postButton)
        post = self.mock.posts[1]
        self.assertEqual((post.quantity, post.price, post.duration), (plan.quantity, plan.unitPrice, plan.duration))
        # nothing selected: says why
        self.ui.selected = None
        self.lua.execute('SlashCmdList.PRICEBROKERFOREVER("diag post")')
        self.assertIn("nothing would be sent: Select an item", self.printed())

    def test_event_trace_records_events_and_calls_when_on(self):
        db = self.lua.globals().PriceBrokerForeverDB
        self.lua.execute('Mock.FireEvent("COMMODITY_PRICE_UPDATED", 10, 100)')
        self.assertIsNone(db.eventTrace)                       # off by default
        self.lua.execute('SlashCmdList.PRICEBROKERFOREVER("trace on")')
        self.assertTrue(db.settings.eventTrace)
        self.lua.execute('Mock.FireEvent("COMMODITY_PRICE_UPDATED", 10, 100)')
        # by anyone (Blizzard tab, other addon): the bag slot is kept, not the object
        self.lua.execute('C_AuctionHouse.PostCommodity(ItemLocation:CreateFromBagAndSlot(0, 3), 2, 5, 900)')
        self.lua.execute('C_AuctionHouse.PostItem({}, 2, 1, nil, 900)')
        self.lua.execute('Mock.FireEvent("AUCTION_HOUSE_POST_WARNING")')
        self.lua.execute('SlashCmdList.PRICEBROKERFOREVER("mark S-14")')
        evs = [db.eventTrace[i].ev for i in range(1, len(db.eventTrace) + 1)]
        self.assertEqual(evs, ["trace on", "COMMODITY_PRICE_UPDATED", "call PostCommodity",
                               "call PostItem", "AUCTION_HOUSE_POST_WARNING", "mark"])
        row = db.eventTrace[2]
        self.assertEqual((row.a[1], row.a[2], row.n), (10, 100, 2))
        self.assertEqual(db.eventTrace[3].a[1], "bag 0 slot 3")
        self.assertEqual(db.eventTrace[4].a[1], "<table>")
        self.lua.execute('SlashCmdList.PRICEBROKERFOREVER("events")')
        self.assertIn("COMMODITY_PRICE_UPDATED 10, 100", self.printed())
        for _ in range(400):
            self.lua.execute('Mock.FireEvent("AUCTION_HOUSE_THROTTLED_SYSTEM_READY")')
        self.assertEqual(len(db.eventTrace), self.ns.Diag.MAX_EVENTS)   # a ring: never grows past its cap
        self.lua.execute('SlashCmdList.PRICEBROKERFOREVER("trace off")')
        n = len(db.eventTrace)
        self.lua.execute('Mock.FireEvent("COMMODITY_PRICE_UPDATED", 10, 100)')
        self.assertEqual(len(db.eventTrace), n)

    def test_post_needs_price_and_open_ah(self):
        self.ui.tab.Click(self.ui.tab)
        item = self.select("Old Sword")
        ok, msg = self.ns.Post.Post(self.ns.Post, item, 1, None, 1)
        self.assertFalse(ok)
        self.lua.execute('Mock.FireEvent("AUCTION_HOUSE_CLOSED")')
        ok, msg = self.ns.Post.Post(self.ns.Post, item, 1, 100, 1)
        self.assertFalse(ok)
        self.assertIn("closed", msg)

    def test_market_change_reloads_prices(self):
        self.ui.tab.Click(self.ui.tab)
        self.select("Linen Cloth")
        self.ns.SetSetting("market", "pvp_horde")
        self.assertEqual(self.ui.selected.entry.p8, 2000)
        self.assertEqual(self.ui.d.money.Get(self.ui.d.money), 2000)
        self.assertIn("PvP Horde", self.ui.controls.market.text)

    def test_market_button_cycles(self):
        self.ui.tab.Click(self.ui.tab)
        b = self.ui.controls.market
        seen = []
        for _ in range(4):
            b.Click(b)
            seen.append(self.ns.settings.market)
        self.assertEqual(seen, ["pve_horde", "pve_neutral", "pvp_horde", "auto"])

    def test_layout_lists_fit_their_height_and_labels_are_cut(self):
        """1.14.0: lists show only the rows that fit, texts are cut, not overlapped."""
        self.ui.tab.Click(self.ui.tab)
        lst = self.ui.auctionList
        self.assertEqual(lst.visible, 14)          # not laid out yet: every row
        lst.h = 5 * 18 + 7
        lst.scripts.OnSizeChanged(lst)
        self.assertEqual(lst.visible, 5)
        self.lua.execute("""Mock.results[2589] = {}
            for i = 1, 9 do Mock.results[2589][i] = { unitPrice = 900 + i, quantity = 1, owners = {"Bob"},
              numOwnerItems = 0, containsOwnerItem = false } end""")
        self.select("Linen Cloth")
        self.lua.execute('Mock.FireEvent("COMMODITY_SEARCH_RESULTS_UPDATED", 2589)')
        shown = [lst.rows[i].shown for i in range(1, 15)]
        self.assertEqual(shown, [True] * 5 + [False] * 9)
        self.assertEqual(lst.bar.max, 4)           # scrolls through the other 4
        # the bag list row: name between the icon and the count column
        row = self.ui.bagList.rows[2]
        name_ends_at_count = self.lua.eval("""function(row)
            for _, p in ipairs(row.name.points) do
                if p[1] == "RIGHT" and p[2] == row.count then return true end
            end
            return false end""")
        self.assertTrue(name_ends_at_count(row))

    def test_duration_labels_are_short(self):
        self.lua.execute('AUCTION_DURATION_TWO = "8 Hours"')
        self.assertEqual(self.ui.DurationLabel(2), "8 h")
        self.assertEqual(self.ui.DurationLabel(3), "24 h")


SHOPPING = """
PriceBrokerForever_AppData.shopping = {
  { market = "pve_horde", itemID = 2589, suffix = "", maxPrice = 900, units = 30, resell = 1200,
    name = "Linen Cloth", source = "flip" },
  { market = "pve_horde", itemID = 2592, suffix = "", maxPrice = 2000, units = nil, resell = nil,
    name = "Wool Cloth", source = "list" },
  { market = "pvp_horde", itemID = 2589, suffix = "", maxPrice = 1500, units = 5, resell = 2000,
    name = "Linen Cloth", source = "flip" },
  { market = "pve_horde", itemID = 15000, suffix = "of the Bandit", maxPrice = 10000, units = 1,
    resell = 31494, name = "Pathfinder Hat", source = "list" },
}
-- review R-02: the buy list of a current app states the scan time of each
-- market (PR A0), which the automatic flips' age limit needs
PriceBrokerForever_AppData.snapshotTimes = true
PriceBrokerForever_AppData.markets.pve_horde.marketSnapshotAt = 1767225600 - 1800
PriceBrokerForever_AppData.markets.pvp_horde.marketSnapshotAt = 1767225600 - 1800
"""


class BuyAndInventoryTest(BrokerTestCase):
    app_data = APP_DATA + SHOPPING

    def setUp(self):
        super().setUp()
        self.bag(0, 1, 2589, 20, name="Linen Cloth")
        self.bag(1, 4, 6948, 1, bound=True, name="Hearthstone")
        self.lua.execute("Mock.commodity[2589] = true; Mock.commodity[2592] = true")
        self.open_ah()
        self.buy = self.ns.Buy
        self.ui = self.buy.UI

    def results(self, item_id, rows):
        self.lua.execute(f"Mock.results[{item_id}] = {{ {rows} }}")
        self.lua.execute(f'Mock.FireEvent("COMMODITY_SEARCH_RESULTS_UPDATED", {item_id})')

    def test_load_report_and_toc(self):
        self.lua.execute('SlashCmdList.PRICEBROKERFOREVER("")')
        printed = "\n".join(self.mock.printed.values())
        self.assertIn("Buy list: 3 here (4 in every market)", printed)
        _files, meta = toc()
        self.assertEqual(meta["Version"], "2.13.0")

    def test_buy_tab_list_and_flow(self):
        self.assertEqual(self.ui.tab.text, "AF-Buy")   # PO 17-12: AF- prefix (10G.2-B: "Buy")
        self.ui.tab.Click(self.ui.tab)
        self.assertTrue(self.ui.panel.shown)
        self.assertFalse(self.ns.UI.panel.shown)
        rows = self.ui.list.data
        # two sections, each under its header: what you added, then the app's flips
        self.assertEqual([(rows[i].header, rows[i].text, rows[i].count) for i in (1, 4)],
                         [(True, "Your buy list", 2), (True, "Flips found by the app", 1)])
        self.assertEqual([rows[i].name for i in (2, 3, 5)],
                         ["Pathfinder Hat", "Wool Cloth", "Linen Cloth"])
        self.assertIn("(3)", self.ui.title.text)
        self.buy.Select(self.buy, rows[5])
        self.results(2589, "{ unitPrice = 800, quantity = 12 }, { unitPrice = 900, quantity = 10 },"
                           " { unitPrice = 1000, quantity = 50 }")
        self.assertIn("22 units", self.ui.d.market.text)
        self.assertEqual(self.ui.d.qty.text, "22")
        self.ui.d.buy.Click(self.ui.d.buy)
        self.assertEqual(self.mock.purchases[1].step, "start")
        self.lua.execute('Mock.FireEvent("COMMODITY_PRICE_UPDATED", 845, 22 * 845)')
        self.assertTrue(self.ui.d.confirm.shown)
        self.ui.d.confirm.Click(self.ui.d.confirm)
        self.assertEqual(self.mock.purchases[2].step, "confirm")
        self.lua.execute('Mock.FireEvent("COMMODITY_PURCHASE_SUCCEEDED")')
        log = self.lua.globals().PriceBrokerForeverDB.buyLog[1]
        self.assertEqual((log.itemID, log.quantity, log.unitPrice, log.market, log.character),
                         (2589, 22, 845, "pve_horde", "Tester"))

    def test_sell_tab_info_card(self):
        sell = self.ns.UI
        sell.tab.Click(sell.tab)
        rows = sell.bagList.data
        sell.SelectItem(sell, next(rows[i].item for i in range(1, len(rows) + 1)
                                   if rows[i].item and rows[i].item.name == "Linen Cloth"))
        card = sell.d.stats
        for part in ("App prices (PvE Horde)", "Within 2 h: M(1200)",
                     "Within 8 h: M(1000)", "Usual: M(1000)", "Sold / h: 12.5", "Confidence: A",
                     "Floor (lowest worth posting): M(800)", "Max (rarely sells above): M(1500)"):
            self.assertIn(part, card.text)
        tiles = card.blocks[2].tiles
        self.assertEqual([bool(tiles[i].highlight) for i in range(1, 4)], [False, True, False])
        self.assertEqual(tiles[6].color, "green")              # grade A
        self.assertGreater(card.height, 50)
        self.assertGreater(card.nTextures, 6)                  # tiles, lines: drawn, not text only

    def test_sell_card_timing_banner_and_history(self):
        blocks = self.ns.UI.SellBlocks(self.lua.eval(
            "{ p8 = 1000, when = 'stuck', unsold = 3, sold = 1, expired = 2, cancelled = 1 }"),
            self.lua.eval("{ sellWithin = 8 }"), "pve_horde", 8, 1000)
        kinds = {blocks[i].kind: blocks[i] for i in range(1, len(blocks) + 1)}
        self.assertEqual(kinds["banner"].tone, "stuck")
        self.assertIn("3 of your auctions", kinds["banner"].text)
        seg = kinds["segments"]
        self.assertEqual([seg.parts[i].count for i in range(1, 4)], [1, 2, 1])
        self.assertIn("1 sold, 2 expired, 1 cancelled, 3 unsold in a row", seg.value)
        blocks = self.ns.UI.SellBlocks(self.lua.eval("{ p8 = 1000, when = 'now' }"),
                                       self.lua.eval("{ sellWithin = 8 }"), "pve_horde", 8, 1000)
        kinds = {blocks[i].kind: blocks[i] for i in range(1, len(blocks) + 1)}
        self.assertEqual(kinds["banner"].tone, "now")
        self.assertNotIn("segments", kinds)

    def test_card_draws_every_kind_and_reuses_its_parts(self):
        card = self.lua.eval("function(ns) return ns.Card.New(nil, 400) end")(self.ns)
        blocks = self.lua.eval("""{
            { kind = "header", text = "Title", right = "right", icon = "coins" },
            { kind = "tiles", tiles = { { label = "A", value = "1", highlight = true }, { label = "B", value = "2", weight = 2 } } },
            { kind = "grid", columns = 2, rows = { { label = "x", value = "1" }, { label = "y", value = "2" }, { label = "z", value = "3" } } },
            { kind = "range", lo = 100, hi = 200, loLabel = "floor", loText = "100", hiLabel = "max", hiText = "200",
              marks = { { value = 150, label = "Usual", text = "150", color = "gold" }, { value = 900, label = "Far", text = "900" } } },
            { kind = "meter", label = "Speed", value = "fast", fraction = 0.5 },
            { kind = "chances", label = "Chance", items = { { label = "2 h", value = "40 %", fraction = 0.4 },
              { label = "8 h", value = "80 %", fraction = 0.8, color = "green" } } },
            { kind = "segments", label = "Mine", value = "1/2", parts = { { count = 1, color = "green" }, { count = 2 } } },
            { kind = "banner", text = "Sell now", tone = "now" },
            { kind = "note", text = "note" },
            { kind = "space", height = 5 },
        }""")
        card.Render(card, blocks)
        for part in ("Title (right)", "A: 1   ·   B: 2", "x: 1   ·   y: 2   ·   z: 3", "floor: 100",
                     "Usual: 150", "Speed: fast", "Chance: 2 h: 40 %   ·   8 h: 80 %", "Mine: 1/2", "Sell now", "note"):
            self.assertIn(part, card.text)
        fonts, textures, height = card.nFonts, card.nTextures, card.height
        self.assertGreater(height, 150)
        card.Render(card, blocks)
        self.assertEqual((len(card.fonts), len(card.textures)), (fonts, textures))   # reused
        card.Clear(card)
        self.assertEqual(card.text, "")
        self.assertFalse(card.fonts[1].shown)
        self.assertFalse(card.textures[1].shown)
        position = self.ns.Card.Position
        self.assertEqual((position(150, 100, 200), position(900, 100, 200), position(1, 100, 200)), (0.5, 1, 0))
        self.assertEqual(self.ns.Card.Hex("gold"), "ffffd100")

    def test_flip_resale_price_reaches_the_sell_tab(self):
        data, sell = self.ns.Data, self.ns.UI
        now = self.lua.eval("time()")
        def flip_price(item, suffix, market):
            out = data.FlipPrice(data, item, suffix, market)
            return out[:2] if out else out
        # on the app's buy list: its resale price, per market
        self.assertEqual(flip_price(2589, "", "pve_horde"), (1200, "list"))
        self.assertEqual(flip_price(2589, "", "pvp_horde"), (2000, "list"))
        self.assertIsNone(flip_price(2592, "", "pve_horde"))      # no resale price
        self.assertEqual(flip_price(15000, "of the Bandit", "pve_horde"), (31494, "list"))
        # bought in Broker Buy: the price of that purchase, also once off the list
        self.lua.execute(f"""PriceBrokerForeverDB.buyLog[1] = {{ at = {now} - 3600, itemID = 2589,
            quantity = 5, unitPrice = 800, resell = 1350, market = "pve_horde" }}
            PriceBrokerForever_AppData.shopping = {{}}""")
        self.assertEqual(flip_price(2589, "", "pve_horde"), (1350, "bought"))
        self.assertIsNone(flip_price(2589, "", "pvp_horde"))
        # report 45 decision 12: the app's evidence says the target still sells
        self.lua.execute(f"""local app = PriceBrokerForever_AppData
            app.fields[10], app.fields[11], app.fields[12] = "fs", "fsR", "fsAt"
            local e = app.markets.pve_horde.items[2589]
            e[10], e[11], e[12] = "supported", 1400, {now} - 1800""")
        # the sell tab: the Flip price button and the Flip mode
        sell.tab.Click(sell.tab)
        rows = sell.bagList.data
        item = next(rows[i].item for i in range(1, len(rows) + 1)
                    if rows[i].item and rows[i].item.name == "Linen Cloth")
        sell.SelectItem(sell, item)
        self.assertEqual(sell.d.money.Get(sell.d.money), 1000)          # smart: app 8 h price
        self.assertIn("Original target of the flip: M(1350)|r (bought in Broker Buy; selling recently)",
                      sell.d.owned.text)
        self.assertTrue(sell.d.flipButton.enabled)
        sell.d.flipButton.Click(sell.d.flipButton)
        self.assertEqual(sell.d.money.Get(sell.d.money), 1350)
        # 10G.2-F1: a price you chose is named in the ticket; the recommendation stays
        self.assertIn("original target of the flip", sell.d.vsApp.text)
        self.assertIn("vs the suggestion M(1000)", sell.d.vsApp.text)
        self.lua.globals().PriceBrokerForeverDB.settings.priceMode = "flip"
        sell.priceEdited = False
        sell.ApplySuggestion(sell)
        self.assertEqual(sell.d.money.Get(sell.d.money), 1350)
        # too old: no longer offered
        self.lua.execute(f"PriceBrokerForeverDB.buyLog[1].at = {now} - 15 * 86400")
        self.assertIsNone(flip_price(2589, "", "pve_horde"))
        sell.RefreshDetail(sell)
        self.assertFalse(sell.d.flipButton.enabled)

    def test_quote_over_the_limit_is_cancelled(self):
        self.ui.tab.Click(self.ui.tab)
        entry = self.ui.list.data[5]
        self.buy.Select(self.buy, entry)
        self.results(2589, "{ unitPrice = 800, quantity = 5 }")
        ok, _msg = self.buy.Start(self.buy, 5)
        self.assertTrue(ok)
        self.lua.execute('Mock.FireEvent("COMMODITY_PRICE_UPDATED", 950, 5 * 950)')
        self.assertEqual(self.mock.purchases[2].step, "cancel")
        self.assertIsNone(self.buy.pending)
        self.assertIn("over your limit", self.buy.lastMessage)
        self.assertEqual(len(self.lua.globals().PriceBrokerForeverDB.buyLog), 0)

    # -- Phase 0 PR 2: unit limits and purchase guards (audit A5-01, A5-02, A5-03) --

    def linen(self, rows):
        self.ui.tab.Click(self.ui.tab)
        entry = self.ui.list.data[5]
        self.assertEqual((entry.itemID, entry.source), (2589, "flip"))
        self.buy.Select(self.buy, entry)
        self.results(2589, rows)
        return entry

    def buy_linen(self, qty, unit):
        ok, msg = self.buy.Start(self.buy, qty)
        self.assertTrue(ok, msg)
        self.lua.execute(f'Mock.FireEvent("COMMODITY_PRICE_UPDATED", {unit}, {qty} * {unit})')
        ok, msg = self.buy.Confirm(self.buy)
        self.assertTrue(ok, msg)
        self.lua.execute('Mock.FireEvent("COMMODITY_PURCHASE_SUCCEEDED")')

    def test_flip_units_go_down_after_a_purchase(self):
        # A5-01: a flip carries no `since`; before 2.4.1 its units never went down
        entry = self.linen("{ unitPrice = 800, quantity = 40 }")
        remaining = self.lua.eval("function(ns, e) return ns.Buy.Remaining(e) end")
        self.assertEqual(remaining(self.ns, entry), 30)
        self.buy_linen(22, 800)
        self.assertEqual(remaining(self.ns, entry), 8)
        self.linen("{ unitPrice = 800, quantity = 18 }")
        ok, msg = self.buy.Start(self.buy, 10)
        self.assertFalse(ok)
        self.assertIn("Only 8 still wanted", msg)
        self.assertEqual(self.ui.d.qty.text, "8")  # the box offers what is still wanted
        self.buy_linen(8, 800)
        self.assertEqual(remaining(self.ns, entry), 0)
        self.assertIn("Bought 30/30", self.lua.eval("function(ns, e) return ns.Buy.Status(e) end")(self.ns, entry))
        # the same flip on another market is a separate entry with its own units
        other = self.lua.eval("PriceBrokerForever_AppData.shopping[3]")
        self.assertEqual(remaining(self.ns, other), 5)

    def test_remaining_counts_purchases_since_added_same_suffix_and_market(self):
        # crafting materials keep the counter per start time (report 45 B2a, Q3), seeded
        # from the log; resale entries count per intent (test_intent_b2a.py)
        self.lua.execute("""
            PriceBrokerForeverDB.buyLog = {
              { at = 1767225600 - 50, itemID = 2592, quantity = 2, source = "craft", market = "pve_horde" },
              { at = 1767225600 - 500, itemID = 2592, quantity = 3, source = "craft", market = "pve_horde" },
              { at = 1767225600 - 40, itemID = 2592, quantity = 1, source = "craft", suffix = "of the Bear" },
              { at = 1767225600 - 30, itemID = 2592, quantity = 4, source = "craft", market = "pvp_horde" },
              { at = 1767225600 - 20, itemID = 2592, quantity = 1, source = "craft" },
            }
        """)
        e = self.lua.eval('{ market = "pve_horde", itemID = 2592, suffix = "", units = 10, source = "craft",'
                          ' since = 1767225600 - 100 }')
        self.assertEqual(self.lua.eval("function(ns, e) return ns.Buy.Remaining(e) end")(self.ns, e), 7)

    def test_first_seen_of_flips_dropped_when_the_flip_is_gone(self):
        self.lua.execute("""
            PriceBrokerForeverDB.buyFirstSeen = { ["pve_horde:1:: flip"] = 5, ["pve_horde:2589::flip"] = 7 }
        """)
        self.ns.Buy.PruneFirstSeen()
        seen = self.lua.globals().PriceBrokerForeverDB.buyFirstSeen
        self.assertIsNone(seen["pve_horde:1:: flip"])
        self.assertEqual(seen["pve_horde:2589::flip"], 7)

    def test_quantity_above_units_under_the_limit_is_refused(self):
        # B-03: 5 units at 800 (limit 900), then 1000: 10 units would buy 5 above the limit
        self.linen("{ unitPrice = 800, quantity = 5 }, { unitPrice = 1000, quantity = 20 }")
        ok, msg = self.buy.Start(self.buy, 10)
        self.assertFalse(ok)
        self.assertIn("Only 5 listed at or under your limit", msg)
        self.assertIsNone(self.mock.purchases[1])
        trace = self.lua.globals().PriceBrokerForeverDB.buyTrace
        self.assertEqual((trace[1].ev, trace[1].why), ("refused", "underLimit"))

    def test_quote_dearer_than_the_search_is_refused_even_under_the_limit(self):
        # cheaper units gone between the search and the quote: average 880 is under
        # the limit (900) but some units may cost more than 900
        self.linen("{ unitPrice = 800, quantity = 5 }, { unitPrice = 850, quantity = 20 }")
        ok, _msg = self.buy.Start(self.buy, 10)
        self.assertTrue(ok)
        self.lua.execute('Mock.FireEvent("COMMODITY_PRICE_UPDATED", 880, 8800)')
        self.assertEqual(self.mock.purchases[2].step, "cancel")
        self.assertIsNone(self.buy.pending)
        self.assertIn("cheaper units are gone", self.buy.lastMessage)

    def test_new_price_after_the_quote_must_be_confirmed_again(self):
        self.linen("{ unitPrice = 800, quantity = 5 }, { unitPrice = 850, quantity = 20 }")
        self.assertTrue(self.buy.Start(self.buy, 10)[0])
        self.lua.execute('Mock.FireEvent("COMMODITY_PRICE_UPDATED", 825, 8250)')
        self.lua.execute('Mock.FireEvent("COMMODITY_PRICE_UPDATED", 820, 8200)')  # re-quote, cheaper
        self.assertEqual(self.buy.pending.state, "quoted")
        self.assertEqual(self.buy.pending.total, 8200)
        self.assertIn("price changed", self.buy.lastMessage)
        evs = self.lua.globals().PriceBrokerForeverDB.buyTrace
        self.assertEqual([evs[i].ev for i in range(1, len(evs) + 1)], ["quote?", "quote", "requote"])

    def test_stale_quote_is_not_confirmed(self):
        self.linen("{ unitPrice = 800, quantity = 5 }")
        self.assertTrue(self.buy.Start(self.buy, 5)[0])
        self.lua.execute('Mock.FireEvent("COMMODITY_PRICE_UPDATED", 800, 4000)')
        self.lua.execute("Mock.now = Mock.now + 31")
        ok, msg = self.buy.Confirm(self.buy)
        self.assertFalse(ok)
        self.assertIn("click Ask price again", msg)
        steps = [self.mock.purchases[i].step for i in range(1, len(self.mock.purchases) + 1)]
        self.assertEqual(steps, ["start", "cancel"])

    def test_requote_over_the_limit_while_buying_is_cancelled(self):
        self.linen("{ unitPrice = 800, quantity = 5 }")
        self.assertTrue(self.buy.Start(self.buy, 5)[0])
        self.lua.execute('Mock.FireEvent("COMMODITY_PRICE_UPDATED", 800, 4000)')
        self.assertTrue(self.buy.Confirm(self.buy)[0])
        self.lua.execute('Mock.FireEvent("COMMODITY_PRICE_UPDATED", 950, 4750)')
        steps = [self.mock.purchases[i].step for i in range(1, len(self.mock.purchases) + 1)]
        self.assertEqual(steps, ["start", "confirm", "cancel"])
        self.assertIsNone(self.buy.pending)

    # -- review of PR 2, finding 1: unit counters independent of the purchase log --

    def reload(self):
        """/reload: the SavedVariables written as text and read by a new session."""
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

    def remaining(self, entry):
        return self.lua.eval("function(ns, e) return ns.Buy.Remaining(e) end")(self.ns, entry)

    def flood_log(self, n):
        log = self.lua.eval("function(ns, n) local other = { market = 'pve_horde', itemID = 4306, suffix = '',"
                            " source = 'list' } for i = 1, n do ns.Buy.Log(other, 1, 1) end"
                            " return #PriceBrokerForeverDB.buyLog end")(self.ns, n)
        self.assertEqual(log, self.buy.MAX_LOG)

    ENTRIES = {
        "list": '{ market = "pve_horde", itemID = 2592, suffix = "", units = 10, source = "list", added = %d,'
                ' intentId = "intent-1" }',
        "craft": '{ market = "pve_horde", itemID = 2592, suffix = "", units = 10, source = "craft", since = %d }',
    }

    def test_unit_cap_outlives_the_purchase_log(self):
        # flip: bought in full through the tab, then more than MAX_LOG other purchases
        entry = self.linen("{ unitPrice = 800, quantity = 40 }")
        self.buy_linen(30, 800)
        self.assertEqual(self.remaining(entry), 0)
        # list and craft entries bought in full the same way (counter + log)
        now = self.lua.eval("time()")
        for source, lua in self.ENTRIES.items():
            e = self.lua.eval(lua % (now - 100))
            self.lua.eval("function(ns, e) ns.Buy.Count(e, 10); ns.Buy.Log(e, 10, 1) end")(self.ns, e)
            self.assertEqual(self.remaining(e), 0, source)
        self.flood_log(self.buy.MAX_LOG + 20)
        log = self.lua.globals().PriceBrokerForeverDB.buyLog
        # report 45 B2a: the flip's purchase has an id the app has not stored yet: kept;
        # the rows without an id (legacy, here the flood) are dropped first
        items = [log[i].itemID for i in range(1, len(log) + 1)]
        self.assertEqual(items.count(2589), 1)
        self.assertEqual(len(log), self.buy.MAX_LOG)
        self.assertEqual(self.remaining(entry), 0)
        self.reload()
        self.ui.tab.Click(self.ui.tab)
        self.assertEqual(self.remaining(self.ui.list.data[5]), 0)    # the flip, after /reload
        for source, lua in self.ENTRIES.items():
            self.assertEqual(self.remaining(self.lua.eval(lua % (now - 100))), 0, source)

    def test_unit_counter_lifecycle(self):
        now = self.lua.eval("time()")
        count = self.lua.eval("function(ns, e, n) ns.Buy.Count(e, n) end")
        for source, lua in self.ENTRIES.items():
            e = self.lua.eval(lua % (now - 100))
            count(self.ns, e, 4)
            self.assertEqual(self.remaining(e), 6, source)
            e.units = 15                                   # updated by the app: same entry
            self.assertEqual(self.remaining(e), 11, source)
            again = self.lua.eval(lua % (now - 10))         # removed and added again: new start
            if source == "list":                           # B2a: a new intent from the app
                again.intentId = "intent-2"
            again.units = 15
            self.assertEqual(self.remaining(again), 15, source)
            count(self.ns, again, 2)
            self.assertEqual(self.remaining(again), 13, source)
        # report 45 B2a: a flip that left the list and came back keeps what it bought
        # (its intent, E0:D-flipback); its old first-seen counter is still pruned
        entry = self.linen("{ unitPrice = 800, quantity = 40 }")
        self.buy_linen(30, 800)
        self.flood_log(self.buy.MAX_LOG)
        self.lua.execute("Mock.now = Mock.now + 60")
        db = self.lua.globals().PriceBrokerForeverDB
        self.lua.execute("PriceBrokerForever_AppData.shopping[1].hidden = true;"
                         " table.remove(PriceBrokerForever_AppData.shopping, 1)")
        self.buy.PruneFirstSeen()
        self.assertIsNone(db.buyFirstSeen["pve_horde:2589::flip"])
        self.assertEqual(self.remaining(entry), 0)
        self.lua.execute("Mock.now = Mock.now + 31 * 86400")
        self.buy.PruneFirstSeen()
        self.assertIsNone(db.buyCount["pve_horde:2589::flip"])
        self.assertEqual(db.intents["pve_horde:2589::resale"].n, 30)

    # -- review of PR 2, finding 3: the answer of the game goes to the purchase sent --

    def send_linen(self, qty, unit=800):
        """Buy and Confirm, with no answer from the game yet."""
        self.assertTrue(self.buy.Start(self.buy, qty)[0])
        self.lua.execute(f'Mock.FireEvent("COMMODITY_PRICE_UPDATED", {unit}, {qty} * {unit})')
        ok, msg = self.buy.Confirm(self.buy)
        self.assertTrue(ok, msg)

    def evs(self):
        t = self.lua.globals().PriceBrokerForeverDB.buyTrace
        return [t[i].ev for i in range(1, len(t) + 1)]

    def test_late_success_after_choosing_another_item_is_logged(self):
        entry = self.linen("{ unitPrice = 800, quantity = 40 }")
        self.send_linen(10)
        self.assertEqual(self.remaining(entry), 20)              # counted when sent
        self.buy.Select(self.buy, self.ui.list.data[3])          # Wool Cloth
        ok, msg = self.buy.Start(self.buy, 1)
        self.assertFalse(ok)
        self.assertIn("still waiting", msg)
        self.buy.Refresh(self.buy)
        self.lua.execute('Mock.FireEvent("COMMODITY_PURCHASE_SUCCEEDED")')
        log = self.lua.globals().PriceBrokerForeverDB.buyLog
        self.assertEqual((log[1].itemID, log[1].quantity), (2589, 10))
        self.assertIsNone(self.buy.inflight)
        self.assertEqual(self.remaining(entry), 20)              # not counted twice
        self.assertEqual(self.buy.current.entry.itemID, 2592)    # the tab stays on Wool

    def test_success_after_the_auction_house_closed_is_logged(self):
        entry = self.linen("{ unitPrice = 800, quantity = 40 }")
        self.send_linen(5)
        self.lua.execute('Mock.FireEvent("AUCTION_HOUSE_CLOSED")')
        self.lua.execute('Mock.FireEvent("COMMODITY_PURCHASE_SUCCEEDED")')
        self.assertEqual(len(self.lua.globals().PriceBrokerForeverDB.buyLog), 1)
        self.assertEqual(self.remaining(entry), 25)

    def test_cancel_while_buying_does_not_assume_nothing_was_bought(self):
        entry = self.linen("{ unitPrice = 800, quantity = 40 }")
        self.send_linen(10)
        self.buy.Cancel(self.buy)
        self.assertEqual(self.mock.purchases[3].step, "cancel")
        self.assertEqual(self.remaining(entry), 20)              # still counted
        self.lua.execute('Mock.FireEvent("COMMODITY_PURCHASE_SUCCEEDED")')  # the server had bought them
        self.assertEqual(len(self.lua.globals().PriceBrokerForeverDB.buyLog), 1)
        trace = self.lua.globals().PriceBrokerForeverDB.buyTrace
        self.assertTrue(trace[len(trace)].cancelAsked)
        # the other outcome: the cancel worked and the game says it failed
        self.linen("{ unitPrice = 800, quantity = 40 }")
        self.send_linen(10)
        self.buy.Cancel(self.buy)
        self.lua.execute('Mock.FireEvent("COMMODITY_PURCHASE_FAILED")')
        self.assertEqual(self.remaining(entry), 20)              # its 10 units given back
        self.assertEqual(len(self.lua.globals().PriceBrokerForeverDB.buyLog), 1)

    # -- second review of PR 2, P0-07: one unresolved purchase at a time --------

    def db(self):
        return self.lua.globals().PriceBrokerForeverDB

    def test_timeout_is_unknown_and_blocks_the_next_purchase(self):
        entry = self.linen("{ unitPrice = 800, quantity = 40 }")
        self.send_linen(10)
        self.lua.execute("Mock.RunTimers()")                     # INFLIGHT_WAIT passes: A has no answer
        self.assertEqual(self.buy.inflight.state, "unknown")     # not failed, not released
        self.assertEqual(self.remaining(entry), 20)
        self.assertEqual(self.db().buyOpen.unknown, "no answer from the game")
        ok, msg = self.buy.Start(self.buy, 1)                    # purchase B
        self.assertFalse(ok)
        self.assertIn("UNKNOWN", msg)
        self.assertFalse(self.ui.d.buy.enabled)
        self.lua.execute("Mock.RunTimers()")                     # more timeouts change nothing
        self.assertEqual(self.evs().count("unknown"), 1)
        self.assertEqual(len(self.mock.purchases), 2)            # start + confirm of A only
        # delayed success of A: nothing else was sent, so it can only be A
        self.lua.execute('Mock.FireEvent("COMMODITY_PURCHASE_SUCCEEDED")')
        trace = self.db().buyTrace
        self.assertEqual((trace[len(trace)].ev, trace[len(trace)].late), ("bought", True))
        self.assertEqual(len(self.db().buyLog), 1)
        self.assertIsNone(self.db().buyOpen)
        self.assertEqual(self.remaining(entry), 20)
        self.linen("{ unitPrice = 800, quantity = 40 }")
        self.assertTrue(self.buy.Start(self.buy, 1)[0])          # B may start now

    def test_delayed_failure_of_an_unknown_purchase_gives_the_units_back(self):
        entry = self.linen("{ unitPrice = 800, quantity = 40 }")
        self.send_linen(10)
        self.lua.execute("Mock.RunTimers()")
        self.lua.execute('Mock.FireEvent("COMMODITY_PURCHASE_FAILED")')
        self.assertEqual(self.remaining(entry), 30)
        self.assertIsNone(self.db().buyOpen)
        self.assertEqual(len(self.db().buyLog), 0)

    def test_unknown_purchase_survives_closing_the_auction_house_and_reload(self):
        entry = self.linen("{ unitPrice = 800, quantity = 40 }")
        self.send_linen(10)
        self.lua.execute('Mock.FireEvent("AUCTION_HOUSE_CLOSED")')
        self.open_ah()
        entry = self.linen("{ unitPrice = 800, quantity = 40 }")
        self.assertFalse(self.buy.Start(self.buy, 1)[0])         # still waiting for A
        self.reload()                                            # no answer can come now
        printed = "\n".join(self.mock.printed.values())
        self.assertIn("has no known outcome: 10 x Linen Cloth", printed)
        entry = self.linen("{ unitPrice = 800, quantity = 40 }")
        self.assertEqual(self.remaining(entry), 20)
        ok, msg = self.buy.Start(self.buy, 1)
        self.assertFalse(ok)
        self.assertIn("/pbf buy bought or /pbf buy failed", msg)
        self.lua.execute('SlashCmdList.PRICEBROKERFOREVER("buy failed")')
        # report 45 B2a (third review P2-2): it frees part of the automatic
        # spending limit, so the before/after is shown and must be confirmed
        self.assertEqual(self.remaining(entry), 20)
        self.assertIsNotNone(self.db().buyOpen)
        self.lua.execute('SlashCmdList.PRICEBROKERFOREVER("buy failed confirm")')
        self.assertEqual(self.remaining(entry), 30)
        self.assertIsNone(self.db().buyOpen)
        self.assertTrue(self.buy.Start(self.buy, 1)[0])

    def test_resolving_as_bought_logs_it_once(self):
        entry = self.linen("{ unitPrice = 800, quantity = 40 }")
        self.send_linen(10)
        self.lua.execute('SlashCmdList.PRICEBROKERFOREVER("buy bought")')   # too early: game may answer
        self.assertIsNotNone(self.db().buyOpen)
        self.lua.execute("Mock.RunTimers()")
        self.lua.execute('SlashCmdList.PRICEBROKERFOREVER("buy bought")')
        self.assertIsNone(self.db().buyOpen)
        log = self.db().buyLog
        self.assertEqual((len(log), log[1].itemID, log[1].quantity), (1, 2589, 10))
        self.assertEqual(self.remaining(entry), 20)
        self.lua.execute('Mock.FireEvent("COMMODITY_PURCHASE_SUCCEEDED")')  # nothing open: not logged
        self.assertEqual(len(self.db().buyLog), 1)
        self.assertEqual(self.evs()[-1], "bought?")

    def test_purchase_by_the_blizzard_tab_makes_the_answer_ambiguous(self):
        entry = self.linen("{ unitPrice = 800, quantity = 40 }")
        self.send_linen(10)
        # the Blizzard tab or another addon buys a commodity meanwhile
        self.lua.execute("C_AuctionHouse.StartCommoditiesPurchase(2592, 3)")
        self.assertEqual(self.buy.inflight.state, "unknown")
        self.lua.execute('Mock.FireEvent("COMMODITY_PURCHASE_SUCCEEDED")')  # A's or the other's?
        self.assertEqual(len(self.db().buyLog), 0)               # never attributed
        self.assertEqual(self.evs()[-1], "bought?")
        self.assertEqual(self.remaining(entry), 20)              # still counted
        self.assertIsNotNone(self.db().buyOpen)
        # a purchase of an unrelated tab with nothing open is ignored
        self.lua.execute('SlashCmdList.PRICEBROKERFOREVER("buy failed confirm")')
        self.lua.execute("C_AuctionHouse.ConfirmCommoditiesPurchase(2592, 3)")
        self.lua.execute('Mock.FireEvent("COMMODITY_PURCHASE_SUCCEEDED")')
        self.assertEqual(len(self.db().buyLog), 0)
        self.assertEqual(self.remaining(entry), 30)

    def test_own_cancel_does_not_make_the_answer_ambiguous(self):
        self.linen("{ unitPrice = 800, quantity = 40 }")
        self.send_linen(10)
        self.buy.Cancel(self.buy)                                # our own CancelCommoditiesPurchase
        self.assertEqual(self.buy.inflight.state, "buying")
        self.lua.execute('Mock.FireEvent("COMMODITY_PURCHASE_SUCCEEDED")')
        self.assertEqual(len(self.db().buyLog), 1)

    # -- second review of PR 2, P0-06: counters start from the 2.4.0 log -------

    MIGRATION_APP = """
        table.insert(PriceBrokerForever_AppData.shopping,
          { market = "pve_horde", itemID = 2592, suffix = "", maxPrice = 2000, units = 10, name = "Wool Cloth",
            source = "list", added = 1767225600 - 5000 })
        table.insert(PriceBrokerForever_AppData.shopping,
          { market = "pve_horde", itemID = 2589, suffix = "", maxPrice = 900, units = 10, name = "Linen Cloth",
            source = "craft", since = 1767225600 - 5000 })
    """
    MIGRATION = """
        PriceBrokerForeverDB = { buyLog = {
          { at = 1767225600 - 4000, itemID = 2589, quantity = 4, source = "flip", market = "pve_horde" },
          { at = 1767225600 - 4000, itemID = 2592, quantity = 4, source = "list", market = "pve_horde" },
          { at = 1767225600 - 9000, itemID = 2592, quantity = 7, source = "list", market = "pve_horde" },
          { at = 1767225600 - 4000, itemID = 2589, quantity = 4, source = "craft", market = "pve_horde" },
        } }
    """

    def migrated_entries(self):
        shopping = self.lua.globals().PriceBrokerForever_AppData.shopping
        return {"flip": shopping[1], "list": shopping[5], "craft": shopping[6]}

    def test_migration_from_2_4_0_carries_the_logged_purchases(self):
        self.app_extra = self.MIGRATION_APP
        self.saved = self.MIGRATION        # as saved by 2.4.0: a log, no counters, no first-seen times
        self.setUp()
        entries = self.migrated_entries()
        units = {"flip": 30, "list": 10, "craft": 10}
        for source, e in entries.items():
            # 4 bought before the upgrade (the list's 7 are older than its `added`: not counted)
            self.assertEqual(self.remaining(e), units[source] - 4, source)
            self.assertEqual(self.db().buyCount[self.buy.EntryKey(e)].seeded, 4, source)
        count = self.lua.eval("function(ns, e, n) ns.Buy.Count(e, n); ns.Buy.Log(e, n, 1) end")
        for source, e in entries.items():  # bought after the upgrade: counted once, not twice
            count(self.ns, e, 3)
            self.assertEqual(self.remaining(e), units[source] - 7, source)
        self.lua.eval("function(ns, e) ns.Buy.Count(e, -2) end")(self.ns, entries["list"])  # failed later
        self.assertEqual(self.remaining(entries["list"]), 5)
        self.flood_log(self.buy.MAX_LOG + 10)                    # every old row evicted
        self.reload()
        for source, e in self.migrated_entries().items():
            self.assertEqual(self.remaining(e), units[source] - 7 + (2 if source == "list" else 0), source)

    def test_migration_finishes_a_partly_bought_entry(self):
        # limit 10, 4 bought with 2.4.0, 6 after: 0 left, also once the old rows are gone
        self.app_extra, self.saved = self.MIGRATION_APP, self.MIGRATION
        self.setUp()
        e = self.migrated_entries()["list"]
        self.lua.eval("function(ns, e) ns.Buy.Count(e, 6); ns.Buy.Log(e, 6, 1) end")(self.ns, e)
        self.assertEqual(self.remaining(e), 0)
        self.flood_log(self.buy.MAX_LOG + 10)
        self.reload()
        self.assertEqual(self.remaining(self.migrated_entries()["list"]), 0)

    def test_mark_and_trace_commands(self):
        self.lua.execute('SlashCmdList.PRICEBROKERFOREVER("mark B-07 first try")')
        self.lua.execute('SlashCmdList.PRICEBROKERFOREVER("trace")')
        printed = "\n".join(self.mock.printed.values())
        self.assertIn("Marked: b-07 first try", printed)
        self.assertIn("mark - b-07 first try", printed)

    def hat(self):
        self.ui.tab.Click(self.ui.tab)
        entry = self.ui.list.data[2]
        self.assertEqual(entry.itemID, 15000)
        self.buy.Select(self.buy, entry)
        self.assertIn("Searching the auction house", self.ui.d.market.text)
        self.assertFalse(self.ui.d.buy.enabled)
        return entry

    def item_results(self, key_lua, rows):
        self.lua.execute(f"Mock.itemResults[15000] = {{ {rows} }}")
        self.lua.execute(f'Mock.FireEvent("ITEM_SEARCH_RESULTS_UPDATED", {key_lua})')

    def test_suffix_gear_found_by_name_and_bought_out(self):
        self.hat()
        # The search by item ID finds nothing: the item is looked up by name.
        self.item_results("{ itemID = 15000, itemLevel = 0, itemSuffix = 0 }", "")
        self.assertEqual(self.mock.browses[1].searchString, "Pathfinder Hat")
        self.assertIn("by name", self.ui.d.market.text)
        self.lua.execute("""Mock.browseResults = {
            { itemKey = { itemID = 15000, itemLevel = 30, itemSuffix = 7 } },
            { itemKey = { itemID = 99, itemLevel = 30, itemSuffix = 0 } } }""")
        self.lua.execute('Mock.FireEvent("AUCTION_HOUSE_BROWSE_RESULTS_UPDATED")')
        self.assertEqual(self.mock.searches[2].itemKey.itemSuffix, 7)
        self.item_results(
            "{ itemID = 15000, itemLevel = 30, itemSuffix = 7 }",
            "{ auctionID = 11, quantity = 1, buyoutAmount = 9000, itemLink = '|Hitem:15000|h[Pathfinder Hat of the Monkey]|h' },"
            " { auctionID = 12, quantity = 1, buyoutAmount = 9500, itemLink = '|Hitem:15000|h[Pathfinder Hat of the Bandit]|h' },"
            " { auctionID = 13, quantity = 1, buyoutAmount = 20000, itemLink = '|Hitem:15000|h[Pathfinder Hat of the Bandit]|h' }")
        self.assertIn("1 units", self.ui.d.market.text)
        self.assertTrue(self.ui.d.buy.enabled)
        self.assertFalse(self.ui.d.qty.shown)
        self.ui.d.buy.Click(self.ui.d.buy)
        self.assertTrue(self.ui.d.confirm.shown)
        self.assertIn("Buy out 1", self.ui.d.confirm.text)
        self.ui.d.confirm.Click(self.ui.d.confirm)
        self.assertEqual((self.mock.purchases[1].step, self.mock.purchases[1].auctionID,
                          self.mock.purchases[1].amount), ("bid", 12, 9500))
        self.lua.execute('Mock.FireEvent("AUCTION_HOUSE_PURCHASE_COMPLETED", 12)')
        log = self.lua.globals().PriceBrokerForeverDB.buyLog[1]
        self.assertEqual((log.itemID, log.quantity, log.unitPrice), (15000, 1, 9500))
        self.assertIn("Bought 1 x Pathfinder Hat", self.buy.lastMessage)

    def test_item_not_listed_says_so(self):
        self.hat()
        self.mock.RunTimers()          # no answer to the search by item ID
        self.assertEqual(len(self.mock.browses), 1)
        self.lua.execute('Mock.browseResults = {}; Mock.FireEvent("AUCTION_HOUSE_BROWSE_RESULTS_UPDATED")')
        self.assertIn("Not listed in this auction house", self.ui.d.market.text)
        self.assertFalse(self.ui.d.buy.enabled)

    def test_other_variants_are_left_out_and_named(self):
        self.hat()
        self.item_results("{ itemID = 15000, itemLevel = 0, itemSuffix = 0 }", "")
        # 12722 is "of the Bear" for the app: not the variant wanted, never searched
        self.lua.execute("""Mock.browseResults = {
            { itemKey = { itemID = 15000, itemLevel = 30, itemSuffix = 12722 } } }""")
        self.lua.execute('Mock.FireEvent("AUCTION_HOUSE_BROWSE_RESULTS_UPDATED")')
        self.assertEqual(len(self.mock.searches), 1)
        self.assertIn('No "of the Bandit" listed right now (other variants', self.ui.d.market.text)

    def test_wanted_variant_is_searched_first_among_many(self):
        self.lua.execute('PriceBrokerForever_AppData.suffixes[500] = "of the Bandit"')
        self.hat()
        self.item_results("{ itemID = 15000, itemLevel = 0, itemSuffix = 0 }", "")
        keys = ", ".join(f"{{ itemKey = {{ itemID = 15000, itemLevel = 30, itemSuffix = {n} }} }}"
                         for n in list(range(1, 30)) + [500])
        self.lua.execute(f"Mock.browseResults = {{ {keys} }}")
        self.lua.execute('Mock.FireEvent("AUCTION_HOUSE_BROWSE_RESULTS_UPDATED")')
        self.assertEqual(self.mock.searches[2].itemKey.itemSuffix, 500)
        self.assertEqual(len(self.mock.searches), 1 + self.buy.MAX_KEYS)
        # a listing without a link under the wanted key is the wanted variant
        self.item_results("{ itemID = 15000, itemLevel = 30, itemSuffix = 500 }",
                          "{ auctionID = 21, quantity = 1, buyoutAmount = 9000 }")
        self.assertEqual(self.buy.current.auctions[1].auctionID, 21)

    def test_info_box_shows_what_the_app_knows(self):
        self.lua.execute("""
            local app = PriceBrokerForever_AppData
            app.fields[#app.fields + 1] = "minNow"
            app.fields[#app.fields + 1] = "listed"
            app.markets.pve_horde.items[2589][10] = 850
            app.markets.pve_horde.items[2589][11] = 340
            app.shopping[2].added = time() - 3 * 86400""")
        self.ui.tab.Click(self.ui.tab)
        rows = self.ui.list.data
        self.buy.Select(self.buy, rows[5])                     # Linen Cloth, a flip
        info = self.ui.d.info.text
        for part in ("What the app knows", "PvE Horde", "Cheapest listed: M(850)", "Units listed: 340",
                     "Usual sale price: M(1000)", "floor: M(800)", "max: M(1500)", "8 h: M(1000)",
                     "Sales per hour: 12.50", "Confidence: A", "flip found by the app",
                     "Pay at most: M(900)", "Target resale: M(1200)", "M(240) (+27 %)"):
            self.assertIn(part, info)
        self.assertNotIn("did not see it", info)
        self.buy.Select(self.buy, rows[3])                     # Wool Cloth, added by hand
        info = self.ui.d.info.text
        self.assertIn("you added it to the buy list, added 3 days ago", info)
        self.assertIn("Cheapest listed: none", info)
        self.assertIn("The app did not see it at or under your limit", info)
        self.buy.Select(self.buy, rows[2])                     # no data for this variant
        self.assertIn("No price data for this item", self.ui.d.info.text)

    def test_no_answer_never_stays_searching(self):
        self.hat()
        self.mock.RunTimers()
        self.mock.RunTimers()          # the search by name gets no answer either
        self.assertIn("did not answer", self.ui.d.market.text)
        self.ui.d.refresh.Click(self.ui.d.refresh)
        self.assertIn("Searching the auction house", self.ui.d.market.text)

    def test_listings_over_the_limit_keep_buy_off_with_a_reason(self):
        self.hat()
        self.item_results("{ itemID = 15000, itemLevel = 0, itemSuffix = 0 }",
                          "{ auctionID = 13, quantity = 1, buyoutAmount = 20000 }")
        self.assertFalse(self.ui.d.buy.enabled)
        self.assertIn("costs more than your limit", self.ui.d.message.text)

    def test_inventory_bags_bank_and_mail(self):
        self.lua.execute('Mock.FireEvent("BAG_UPDATE_DELAYED")')
        self.mock.RunTimers()
        self.lua.execute("Mock.bags[-1] = { [1] = { itemID = 2592, stackCount = 3, hyperlink = 'x',"
                         " itemName = 'Wool Cloth', isBound = false } }")
        self.lua.execute('Mock.FireEvent("BANKFRAME_OPENED")')
        self.lua.execute("Mock.inbox = { { [1] = { name = 'Linen Cloth', itemID = 2589, count = 5 } } }")
        self.lua.execute('Mock.FireEvent("MAIL_INBOX_UPDATE")')
        inv = self.lua.globals().PriceBrokerForeverDB.inventory["Tester-Testrealm"]
        items = {(it.location, it.itemID): it.count for it in inv["items"].values()}
        self.assertEqual(items, {("bags", 2589): 20, ("bank", 2592): 3, ("mail", 2589): 5})
        self.assertEqual(inv.market, "pve_horde")
        # the bank is not read again once closed (it may be unreadable then)
        self.lua.execute('Mock.FireEvent("BANKFRAME_CLOSED"); Mock.bags[-1] = nil')
        self.lua.execute('Mock.FireEvent("PLAYER_LOGOUT")')
        inv = self.lua.globals().PriceBrokerForeverDB.inventory["Tester-Testrealm"]
        self.assertIn(("bank", 2592), {(it.location, it.itemID) for it in inv["items"].values()})

    def test_unreadable_bags_keep_the_last_reading(self):
        self.mock.RunTimers()   # the login reading, with its chat line
        printed = "\n".join(self.mock.printed.values())
        self.assertIn("Inventory: 1 item(s) that can be sold in your bags (20 units", printed)
        self.lua.execute("Mock.bags = {}")   # logging out: nothing can be read
        self.lua.execute('Mock.FireEvent("PLAYER_LOGOUT")')
        inv = self.lua.globals().PriceBrokerForeverDB.inventory["Tester-Testrealm"]
        self.assertEqual([(it.location, it.itemID, it.count) for it in inv["items"].values()],
                         [("bags", 2589, 20)])
        self.lua.globals().SlashCmdList.PRICEBROKERFOREVER("inventory")
        printed = "\n".join(self.mock.printed.values())
        self.assertIn("the bags could not be read now", printed)


if __name__ == "__main__":
    unittest.main()


CRAFT_FOR = """
PriceBrokerForever_AppData.shopping = {
  { market = "pve_horde", itemID = 2589, suffix = "", maxPrice = 900, units = 30,
    name = "Linen Cloth", source = "craft", since = 1, chars = {"Tester-Testrealm"} },
  { market = "pve_horde", itemID = 2592, suffix = "", maxPrice = 2000, units = 4,
    name = "Wool Cloth", source = "craft", since = 1, chars = {"Other-Testrealm"} },
  { market = "pve_horde", itemID = 2320, suffix = "", maxPrice = 50, units = 2,
    name = "Coarse Thread", source = "craft", since = 1 },
}
"""


class AuctionHouseTabNamesTest(BrokerTestCase):
    """PO 17-12-2026: every Auction Forever tab on the auction house tab row
    reads AF-<usual name>, in full; Blizzard's and other addons' tabs keep
    their own names."""

    THIRD_PARTY = {"AuctionatorShoppingTab": "Shopping", "AuctionatorSellingTab": "Selling",
                   "AuctionatorCancellingTab": "Cancelling", "AuctionatorConfigTab": "Auctionator",
                   "TSMAuctionHouseTab": "TSM4"}

    def setUp(self):
        super().setUp()
        # The game's PanelTemplates_TabResize(tab, padding, absoluteSize,
        # minWidth, maxWidth): with no absoluteSize / maxWidth the tab is made
        # as wide as its whole text (about 6 px a letter in the tab font).
        self.lua.execute("""
            Mock.tabResizes = {}
            function PanelTemplates_TabResize(tab, padding, absoluteSize, minWidth, maxWidth)
                table.insert(Mock.tabResizes, { name = tab:GetName(), text = tab:GetText(),
                    absolute = absoluteSize, maxWidth = maxWidth })
                local w = #(tab:GetText() or "") * 6 + (padding or 0) + 20
                tab.w = absoluteSize or math.max(w, minWidth or 0)
            end
        """)
        self.open_ah()
        self.lua.execute("""
            local blizz = { "Buy", "Sell", "Auctions" }
            for i, tab in ipairs(AuctionHouseFrame.Tabs) do tab:SetText(blizz[i]) end
        """)
        lua_names = ", ".join(f'{{ "{k}", "{v}" }}' for k, v in self.THIRD_PARTY.items())
        self.lua.execute(f"""
            local holder = CreateFrame("Frame", nil, AuctionHouseFrame)
            for i, nt in ipairs({{ {lua_names} }}) do
                local t = CreateFrame("Button", nt[1], holder)
                t:SetText(nt[2])
                t.cx, t.cy, t.w, t.h = 250 + i * 100, 101, 96, 32
            end
            Mock.RunTimers()
        """)

    def test_our_tabs_read_af_prefix_and_usual_name(self):
        self.assertEqual(self.ns.TabLabel("sell"), "AF-Sell")
        self.assertEqual(self.ns.TabLabel("buy"), "AF-Buy")
        g = self.lua.globals()
        self.assertEqual(g.PriceBrokerForeverTab.GetText(g.PriceBrokerForeverTab), "AF-Sell")
        self.assertEqual(g.PriceBrokerForeverBuyTab.GetText(g.PriceBrokerForeverBuyTab), "AF-Buy")

    def test_labels_are_sized_to_their_full_text(self):
        resizes = {r.name: r for r in self.mock.tabResizes.values()}
        for name, label in (("PriceBrokerForeverTab", "AF-Sell"), ("PriceBrokerForeverBuyTab", "AF-Buy")):
            r = resizes[name]
            self.assertEqual(r.text, label)        # the text was set before the tab was sized
            self.assertIsNone(r.absolute)          # no fixed width
            self.assertIsNone(r.maxWidth)          # no cut: the game shows the whole name
            tab = self.lua.globals()[name]
            self.assertGreaterEqual(tab.w, len(label) * 6 + 20)

    def test_blizzard_and_other_addon_tabs_keep_their_names(self):
        self.ns.UI.tab.Click(self.ns.UI.tab)
        self.ns.Buy.UI.tab.Click(self.ns.Buy.UI.tab)
        self.ns.UI.PlaceTabs(self.ns.UI)
        g = self.lua.globals()
        for name, label in self.THIRD_PARTY.items():
            self.assertEqual(g[name].GetText(g[name]), label)
        texts = [t.GetText(t) for t in g.AuctionHouseFrame.Tabs.values()]
        self.assertEqual(texts, ["Buy", "Sell", "Auctions"])
        resized = {r.name for r in self.mock.tabResizes.values()}
        self.assertEqual(resized, {"PriceBrokerForeverTab", "PriceBrokerForeverBuyTab"})   # only ours
        # ours go after the right-most third-party tab, never over it
        self.assertEqual(self.ns.UI.tab.points[1][2].name, "TSMAuctionHouseTab")

    def test_selecting_each_tab_still_works(self):
        sell, buy = self.ns.UI.tab, self.ns.Buy.UI.tab
        sell.Click(sell)
        self.assertTrue(sell.selected)
        self.assertTrue(self.ns.UI.panel.shown)
        buy.Click(buy)
        self.assertTrue(buy.selected)
        self.assertFalse(sell.selected)
        self.assertFalse(self.ns.UI.panel.shown)
        other = self.lua.globals().AuctionatorSellingTab
        other.Click(other)                     # a third-party tab hides ours
        self.assertFalse(buy.selected)
        self.assertEqual(other.GetText(other), "Selling")

    def test_full_row_moves_the_whole_labels_to_a_second_row(self):
        self.lua.execute("AuctionHouseFrame.cx, AuctionHouseFrame.w = 400, 800")   # right edge 800
        self.ns.UI.PlaceTabs(self.ns.UI)
        self.assertTrue(self.ns.UI.secondRow)
        self.assertEqual(self.ns.UI.tab.GetText(self.ns.UI.tab), "AF-Sell")
        self.assertEqual(self.ns.Buy.UI.tab.GetText(self.ns.Buy.UI.tab), "AF-Buy")


class CraftBuyersTest(BrokerTestCase):
    """Craft materials go to the Broker Buy tab of the chosen characters only."""
    app_data = APP_DATA + CRAFT_FOR

    def test_only_my_entries(self):
        items = [e.itemID for e in self.ns.Buy.List("pve_horde").values()]
        self.assertEqual(sorted(items), [2320, 2589])
        self.assertEqual(self.ns.Buy.ForOthers("pve_horde"), 1)
        self.lua.execute('SlashCmdList.PRICEBROKERFOREVER("")')
        printed = "\n".join(self.mock.printed.values())
        self.assertIn("Buy list: 2 here (3 in every market)", printed)
        self.assertIn("Craft materials: 1 entry is for your other characters", printed)


class ReviewTest(BrokerTestCase):
    """2026-12 review: recommended price and its chances (P3 / P5), stack
    warning (P6), Broker Buy search results (F1), auction id of a post (T4)."""

    def setUp(self):
        super().setUp()
        self.lua.globals().ns_Data = self.ns.Data

    def test_app_price_follows_the_objective(self):
        e = self.lua.eval("{ p2 = 900, p8 = 1000, p24 = 1100, rec = 1250 }")
        self.assertEqual(tuple(self.ns.Data.AppPrice(e, 8)), (1000, 8))
        self.assertEqual(tuple(self.ns.Data.AppPrice(e, 8, "chance")), (1000, 8))
        self.assertEqual(tuple(self.ns.Data.AppPrice(e, 8, "gold per hour")), (1250, "rec"))

    def test_chances_one_price_and_stack_warning(self):
        e = self.lua.eval("{ p2 = 990, p8 = 990, p24 = 990, rec = 990, c2 = 0.4, c8 = 0.8,"
                          " c24 = 0.95, d24 = 12 }")
        self.assertTrue(self.ns.Data.OnePrice(e))
        chances = self.ns.Data.Chances(e)
        self.assertEqual([chances[i][2] for i in (1, 2, 3)], [0.4, 0.8, 0.95])
        self.assertIsNone(self.ns.Data.StackWarning(e, 10))
        self.assertIn("more than the 12 units", self.ns.Data.StackWarning(e, 20))
        self.assertIsNone(self.ns.Data.Chances(self.lua.eval("{ p8 = 5 }")))

    def test_sell_card_shows_one_price_and_chances(self):
        blocks = self.ns.UI.SellBlocks(
            self.lua.eval("{ p2 = 990, p8 = 990, p24 = 990, rec = 990, c2 = 0.4, c8 = 0.8,"
                          " c24 = 0.95, p50 = 1000, up = 1, mine = 3 }"),
            self.lua.eval("{ sellWithin = 8 }"), "pve_horde", 8, 0)
        kinds = [blocks[i].kind for i in range(1, len(blocks) + 1)]
        self.assertEqual(kinds.count("chances"), 1)
        chances = next(blocks[i] for i in range(1, len(blocks) + 1) if blocks[i].kind == "chances")
        self.assertEqual([chances["items"][i].value for i in (1, 2, 3)], ["40 %", "80 %", "95 %"])
        self.assertEqual(chances["items"][3].color, "green")
        # PR 4: the price, quantity and source the chances belong to
        self.assertIn("Chance to sell 1 at M(990) (source not stated by the app)", chances.label)
        self.assertEqual(blocks[2].tiles[1].label, "Recommended")
        notes = " ".join(blocks[i].text for i in range(1, len(blocks) + 1)
                         if blocks[i].kind == "note")
        self.assertIn("dearer than every recent sale", notes)
        self.assertIn("You have 3 listed", notes)

    def test_buy_search_results_are_logged(self):
        self.ns.InitDB()
        buy = self.ns.Buy
        s = self.lua.eval("{ entry = { itemID = 2589, maxPrice = 850, source = 'flip' },"
                          " auctions = { { unitPrice = 900, quantity = 3 } } }")
        self.assertEqual(buy.TryResult(s), "above")
        s.auctions[1].unitPrice = 800
        self.assertEqual(buy.TryResult(s), "there")
        buy.LogTry(s)
        s2 = self.lua.eval("{ entry = { itemID = 2590, maxPrice = 1 }, auctions = {} }")
        self.assertEqual(buy.TryResult(s2), "gone")
        s2.noAnswer = True
        self.assertEqual(buy.TryResult(s2), "none")
        tries = self.lua.globals().PriceBrokerForeverDB.buyTries
        self.assertEqual((tries[1].itemID, tries[1].result, tries[1].kind), (2589, "there", "flip"))

    def test_auction_id_is_kept_with_the_post(self):
        # PR 4 (A5-04): FIFO, the oldest post waiting gets the id (two posts < 1 s apart)
        self.ns.InitDB()
        self.lua.execute("PriceBrokerForeverDB.postLog = {"
                         " { at = 1000, status = 'posted', itemID = 1, quantity = 5, unitPrice = 10 },"
                         " { at = 1000, status = 'posted', itemID = 2, quantity = 5, unitPrice = 10 } }")
        self.ns.InitDB()
        self.assertTrue(self.ns.Post.NoteAuctionID(777, 1001))
        log = self.lua.globals().PriceBrokerForeverDB.postLog
        self.assertEqual((log[1].auctionID, log[1].idMatch), (777, "fifo"))
        self.assertIsNone(log[2].auctionID)
        self.assertTrue(self.ns.Post.NoteAuctionID(778, 1001))
        # the second is only as sure as the guess before it
        self.assertEqual((log[2].auctionID, log[2].idMatch), (778, "fifo"))
        self.assertFalse(self.ns.Post.NoteAuctionID(778, 5000))   # too late: no post

    def test_auction_id_match_says_how_sure_it_is(self):
        self.ns.InitDB()
        log = lambda: self.lua.globals().PriceBrokerForeverDB.postLog
        self.lua.execute("PriceBrokerForeverDB.postLog = { { at = 1000, status = 'posted', itemID = 1,"
                         " quantity = 5, unitPrice = 10 } }")
        self.ns.InitDB()
        self.ns.Post.NoteAuctionID(1, 1002)
        self.assertEqual(log()[1].idMatch, "single")
        # consecutive posts of the same item, quantity and price: the facts are the same
        self.lua.execute("PriceBrokerForeverDB.postLog = {"
                         " { at = 2000, status = 'posted', itemID = 1, quantity = 5, unitPrice = 10 },"
                         " { at = 2000, status = 'posted', itemID = 1, quantity = 5, unitPrice = 10 } }")
        self.ns.InitDB()
        self.ns.Post.NoteAuctionID(2, 2001)
        self.ns.Post.NoteAuctionID(3, 2001)
        # PR 6 review P0-17b: the second is "same" too (either id could be either post)
        self.assertEqual([(log()[i].auctionID, log()[i].idMatch) for i in (1, 2)],
                         [(2, "same"), (3, "same")])
        # a post by the Blizzard tab (or another addon) in the window: uncertain
        self.lua.execute("PriceBrokerForeverDB.postLog = { { at = 3000, status = 'posted', itemID = 1,"
                         " quantity = 5, unitPrice = 10 } }")
        self.ns.InitDB()
        self.lua.execute("Mock.now = 3000; C_AuctionHouse.PostCommodity(nil, 2, 3, 900)")
        self.ns.Post.NoteAuctionID(4, 3001)
        self.assertEqual(log()[1].idMatch, "foreign")
        self.assertIsNone(self.ns.Post.ownCall)  # never left on
