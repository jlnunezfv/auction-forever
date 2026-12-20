"""PR A2a (report 45, decision 12 and observation F10): the flip's resale price.

The resale price a flip was bought for (Broker Buy's purchase log, else the
app's buy list) is the ORIGINAL TARGET of the investment: a historical
reference. It is the recommended price (flip price mode) only while the app's
evidence says it still sells: the recent-support check of PR #148
(flipsupport.py), exported per market + item + suffix as fs (state), fsR (the
resale price checked) and fsAt (the newest scan it read). Otherwise, or when it
cannot be checked (an older app, old evidence), the item gets the current
Smart recommendation with its floors and Wait, and the reason, the Sell tab
and the decision journal say so. The "Flip price" button stays as a conscious
manual choice, recorded in the journal (USER_FLIP_TARGET).

Run from the repository root:  python -m unittest discover -s addon/tests
"""
import unittest

import test_price_broker as tpb

NOW = 1767225600   # Mock.now

# Linen Cloth in PvE Horde: app 8 h price 1000c, floor 800c, with the
# recent-support evidence of the app (fs, fsR, fsAt) set per test.
APP = """
PriceBrokerForever_AppData = {
  formatVersion = 1, generatedAt = Mock.now - 1800, region = "eu", homeMarket = "pve_horde",
  realms = {}, suffixes = {},
  fields = { "p2", "p8", "p24", "floor", "p50", "max", "grade", "vel", "stack", "fs", "fsR", "fsAt" },
  markets = { pve_horde = { name = "PvE Horde", dataAt = Mock.now - 1800, items = {
      [2589] = { 1200, 1000, 900, 800, 1000, 1500, "A", 12.5, 20 } }, variants = {} } },
  shopping = {},
}
"""


def evidence(state, price=1400, age_h=0.5):
    """The app's recent-support evidence of Linen Cloth (nil state: none)."""
    if state is None:
        return "local e = PriceBrokerForever_AppData.markets.pve_horde.items[2589]; e[10], e[11], e[12] = nil"
    return ("local e = PriceBrokerForever_AppData.markets.pve_horde.items[2589];"
            f' e[10], e[11], e[12] = "{state}", {price}, Mock.now - {int(age_h * 3600)}')


class FlipResaleCase(tpb.BrokerTestCase):
    """20 Linen Cloth bought in Broker Buy an hour ago to resell at 1350c."""
    app_data = APP

    def setUp(self):
        super().setUp()
        self.bag(0, 1, 2589, 20, name="Linen Cloth")
        self.lua.execute("Mock.commodity[2589] = true")
        self.lua.execute("""PriceBrokerForeverDB.buyLog[1] = { at = time() - 3600, itemID = 2589,
            quantity = 20, unitPrice = 800, resell = 1350, market = "pve_horde" }""")
        self.open_ah()
        self.ui = self.ns.UI
        self.data = self.ns.Data

    def flip_mode(self):
        self.lua.globals().PriceBrokerForeverDB.settings.priceMode = "flip"

    def check(self, state, price=1400, age_h=0.5, target=1350):
        self.lua.execute(evidence(state, price, age_h))
        _price, _source, check = self.data.FlipPrice(self.data, 2589, "", "pve_horde")
        self.assertEqual(_price, target)
        return check

    def select_linen(self):
        ui = self.ui
        ui.tab.Click(ui.tab)
        tpb.FlowTest.select(type("S", (), {"ui": ui})(), "Linen Cloth")
        return ui

    def live(self, price=1200):
        """The live auctions of Linen Cloth answer: 50 at 1200c, so the Smart
        fallback (commodity wall rule) is just under them, 1199c."""
        self.lua.execute(tpb_live(2589, price))

    def last_record(self):
        """The newest decision record as {field: value}."""
        db = self.lua.globals().PriceBrokerForeverDB
        ring = db.dj and db.dj.ring
        self.assertTrue(ring and len(ring))
        names = list(self.ns.Journal.FIELDS.values())
        return dict(zip(names, ring[len(ring)].split("|")))


class FlipCheckTest(FlipResaleCase):
    """Data:FlipCheck: no statistics in Lua, only the app's evidence."""

    def test_supported_fresh_evidence_at_or_above_the_target(self):
        c = self.check("supported", price=1400)
        self.assertTrue(c.ok)
        self.assertEqual(c.status, "supported")
        self.assertTrue(self.check("supported", price=1350).ok)     # checked at the target itself

    def test_support_at_a_lower_price_does_not_validate_the_target(self):
        c = self.check("supported", price=1200)
        self.assertFalse(c.ok)
        self.assertEqual(c.status, "unsupported")
        self.assertEqual(c.text, "not selling recently")

    def test_low_volume_and_low_activity_are_not_selling_recently(self):
        for state in ("low_volume", "low_activity"):
            c = self.check(state)
            self.assertFalse(c.ok)
            self.assertEqual(c.status, "unsupported")

    def test_app_data_out_of_date_cannot_be_checked(self):
        c = self.check("stale")
        self.assertFalse(c.ok)
        self.assertEqual(c.status, "unknown")
        self.assertIn("cannot be checked", c.text)

    def test_no_evidence_old_app_cannot_be_checked(self):
        """An app before PR A2a sends no fs / fsR / fsAt: not validated (safe)."""
        c = self.check(None)
        self.assertFalse(c.ok)
        self.assertEqual(c.status, "unknown")
        self.assertIn("cannot be checked", c.text)

    def test_old_evidence_cannot_be_checked(self):
        c = self.check("supported", age_h=7)        # default limit 6 h
        self.assertFalse(c.ok)
        self.assertEqual(c.status, "unknown")
        self.assertIn("7 h old", c.text)

    def test_the_apps_setting_sets_the_age_limit(self):
        self.lua.execute("PriceBrokerForever_AppData.flipTarget = { maxAgeH = 12 }")
        self.assertTrue(self.check("supported", age_h=7).ok)
        self.lua.execute("PriceBrokerForever_AppData.flipTarget = { maxAgeH = 2 }")
        self.assertFalse(self.check("supported", age_h=3).ok)

    def test_buy_list_price_gets_the_same_check(self):
        self.lua.execute("""PriceBrokerForeverDB.buyLog = {}
            PriceBrokerForever_AppData.shopping = { { market = "pve_horde", itemID = 2589,
              suffix = "", maxPrice = 900, units = 30, resell = 1300, source = "flip" } }""")
        c = self.check("supported", price=1400, target=1300)
        self.assertTrue(c.ok)
        c = self.check("low_volume", target=1300)
        self.assertFalse(c.ok)
        c = self.check(None, target=1300)
        self.assertFalse(c.ok)

    def test_evidence_of_another_market_does_not_count(self):
        """Each market's own evidence: a buy in PvP Horde is not checked with PvE's."""
        self.lua.execute("""PriceBrokerForeverDB.buyLog[1].market = "pvp_horde"
            PriceBrokerForever_AppData.markets.pvp_horde = { name = "PvP Horde", items = {
              [2589] = { 2200, 2000, 1900, 1800, 2000, 2500, "A", 3, 20 } }, variants = {} }""")
        self.lua.execute(evidence("supported"))
        _p, _s, c = self.data.FlipPrice(self.data, 2589, "", "pvp_horde")
        self.assertFalse(c.ok)
        self.assertEqual(c.status, "unknown")


class FlipModeTest(FlipResaleCase):
    def test_supported_target_is_the_recommendation(self):
        self.lua.execute(evidence("supported"))
        self.flip_mode()
        ui = self.select_linen()
        self.assertEqual(ui.d.money.Get(ui.d.money), 1350)
        self.assertIn("still selling recently", ui.d.reason.text)

    def test_unsupported_target_falls_back_to_the_current_recommendation(self):
        self.lua.execute(evidence("low_volume"))
        self.flip_mode()
        ui = self.select_linen()
        self.live()                                                    # review R-01
        self.assertEqual(ui.d.money.Get(ui.d.money), 1199)            # the Smart price
        self.assertIn("original target of the flip (M(1350)) not used: not selling recently",
                      ui.d.reason.text)

    def test_without_evidence_the_reason_says_it_cannot_be_checked(self):
        self.flip_mode()
        ui = self.select_linen()
        self.live()                                                    # review R-01
        self.assertEqual(ui.d.money.Get(ui.d.money), 1199)
        self.assertIn("not used: cannot be checked", ui.d.reason.text)

    def test_fallback_keeps_the_floor_wait(self):
        """The current recommendation keeps its protections: the floor above the
        cheapest auction is a Wait, never the original target."""
        self.lua.execute(evidence("low_volume"))
        self.flip_mode()
        ui = self.select_linen()
        self.lua.execute(tpb_live(2589, 500))
        self.assertTrue(ui.waitSuggested)
        self.assertIsNone(ui.d.money.Get(ui.d.money))
        self.assertIn("original target of the flip", ui.d.reason.text)

    def test_other_modes_never_use_the_target(self):
        self.lua.execute(evidence("supported"))
        ui = self.select_linen()                                    # smart
        self.assertEqual(ui.d.money.Get(ui.d.money), 1000)
        self.assertNotIn("original target", ui.d.reason.text)

    def test_live_queue_entry_with_a_supported_target(self):
        """A Live queue entry (no price) in flip mode: the supported target."""
        self.lua.execute(evidence("supported"))
        self.lua.execute('PriceBrokerForever_AppData.sellQueue = { { market = "pve_horde",'
                         ' itemID = 2589, suffix = "", added = Mock.now - 600, name = "Linen Cloth" } }')
        self.flip_mode()
        ui = self.ui
        ui.tab.Click(ui.tab)
        self.assertTrue(ui.selectedQueue)
        self.assertEqual(ui.d.money.Get(ui.d.money), 1350)


def tpb_live(item, price, quantity=50):
    return (f"Mock.results[{item}] = {{ {{ unitPrice = {price}, quantity = {quantity},"
            " owners = {'Bob'}, numOwnerItems = 0, containsOwnerItem = false,"
            f" timeLeftSeconds = 3600 }} }} Mock.FireEvent('COMMODITY_SEARCH_RESULTS_UPDATED', {item})")


class FlipScreenTest(FlipResaleCase):
    def test_line_is_green_only_when_supported(self):
        self.lua.execute(evidence("supported"))
        ui = self.select_linen()
        self.assertIn("|cff40ff40Original target of the flip: M(1350)|r", ui.d.owned.text)
        self.lua.execute(evidence("low_volume"))
        ui.RefreshDetail(ui)
        self.assertNotIn("|cff40ff40", ui.d.owned.text)
        self.assertIn("Original target of the flip: M(1350) (bought in Broker Buy; not selling recently)",
                      ui.d.owned.text)
        self.lua.execute(evidence(None))
        ui.RefreshDetail(ui)
        self.assertIn("(bought in Broker Buy; cannot be checked)", ui.d.owned.text)

    def test_history_shows_the_target_as_a_reference(self):
        check = self.check("low_volume")
        blocks = self.ui.HistoryBlocks(self.lua.table(), None, 1350, "bought", check)
        row = blocks[2].rows[1]
        self.assertEqual(row.label, "Original flip target (bought in Buy)")
        self.assertEqual(row.value, "M(1350) (not selling recently)")
        self.assertEqual(row.color, "gray")
        row = self.ui.HistoryBlocks(self.lua.table(), None, 1350, "bought",
                                    self.check("supported"))[2].rows[1]
        self.assertEqual((row.value, row.color), ("M(1350) (selling recently)", "purple"))

    def test_button_stays_available_and_names_the_original_target(self):
        self.lua.execute(evidence("low_volume"))
        ui = self.select_linen()
        self.live()                                                    # review R-01
        self.assertTrue(ui.d.flipButton.enabled)
        ui.d.flipButton.Click(ui.d.flipButton)
        self.assertEqual(ui.d.money.Get(ui.d.money), 1350)
        self.assertIn("From the original target of the flip (bought in Broker Buy; not selling recently)",
                      ui.d.vsApp.text)
        self.assertIn("vs the suggestion M(1199)", ui.d.vsApp.text)


class FlipJournalTest(FlipResaleCase):
    """The journal tells the original target from the current exit recommendation."""

    def post(self, ui):
        ui.DoPost(ui)
        self.assertEqual(len(self.mock.posts), 1)
        return self.last_record()

    def test_supported_target_followed_is_flip_resale(self):
        self.lua.execute(evidence("supported"))
        self.flip_mode()
        r = self.post(self.select_linen())
        self.assertEqual((r["a"], r["rp"], r["ap"]), ("POST", "1350", "1350"))
        self.assertIn("FLIP_RESALE", r["rc"])
        self.assertNotIn("FLIP_TARGET_UNSUPPORTED", r["rc"])

    def test_unsupported_target_records_the_current_recommendation(self):
        self.lua.execute(evidence("low_volume"))
        self.flip_mode()
        ui = self.select_linen()
        self.live()                                                    # review R-01
        r = self.post(ui)
        self.assertEqual((r["a"], r["rp"], r["ap"]), ("POST", "1199", "1199"))
        self.assertIn("FLIP_TARGET_UNSUPPORTED", r["rc"])
        self.assertNotIn("FLIP_RESALE", r["rc"])

    def test_manual_original_target_is_a_recorded_intervention(self):
        self.lua.execute(evidence("low_volume"))
        ui = self.select_linen()
        self.live()                                                    # review R-01
        ui.d.flipButton.Click(ui.d.flipButton)
        r = self.post(ui)
        self.assertEqual((r["a"], r["rp"], r["ap"]), ("OVERRIDE", "1199", "1350"))
        codes = r["rc"].split(",")
        self.assertIn("USER_PRICE", codes)
        self.assertIn("USER_FLIP_TARGET", codes)
        self.assertNotIn("FLIP_RESALE", codes)

    def test_a_typed_price_after_the_button_is_not_the_target(self):
        self.lua.execute(evidence("low_volume"))
        ui = self.select_linen()
        ui.d.flipButton.Click(ui.d.flipButton)
        ui.SetPrice(ui, 1300, None, True)                  # e.g. a click on an auction
        r = self.post(ui)
        self.assertNotIn("USER_FLIP_TARGET", r["rc"])

    def test_reason_codes_of_the_sentences(self):
        codes = self.ns.Journal.Codes
        self.assertEqual(codes("app price for selling within 8 h; original target of the flip"
                               " (M(1350)) not used: not selling recently"),
                         "FLIP_TARGET_UNSUPPORTED,APP_PRICE")
        self.assertEqual(codes("flip resale price the app calculated when you bought it,"
                               " still selling recently"), "FLIP_RESALE")
        self.assertIn("FLIP_RESALE", codes("the cheapest auction now is above the flip resale"
                                           " price: undercut it (never below the cheapest)"))


if __name__ == "__main__":
    unittest.main()


EARTHROOT = """
PriceBrokerForever_AppData = {
  formatVersion = 1, generatedAt = Mock.now - 1800, region = "eu", homeMarket = "pve_horde",
  realms = {}, suffixes = {},
  fields = { "p2", "p8", "p24", "floor", "p50", "max", "grade", "vel", "stack", "fs", "fsR", "fsAt" },
  markets = { pve_horde = { name = "PvE Horde", dataAt = Mock.now - 1800, items = {
      [2449] = { 145, 145, 145, 82, 66, 200, "B", 36, 200, "low_volume", 145, Mock.now - 1800 } },
      variants = {} } },
  shopping = {},
}
"""


class EarthrootRegressionTest(tpb.BrokerTestCase):
    """Report 45 section 9.4 (independent review of PR A2a, P2-6): the
    Earthroot lot bought to resell at 1s46c (146c), whose resale price had no
    recent support (low_volume, checked at 145c), app floor 82c, cheapest
    auction 50c. In flip price mode the addon must not post at 146c: it waits
    (floor above the cheapest) and says the original target is not used."""
    app_data = EARTHROOT

    def setUp(self):
        super().setUp()
        self.bag(0, 1, 2449, 200, name="Earthroot")
        self.lua.execute("Mock.commodity[2449] = true")
        self.lua.execute("""PriceBrokerForeverDB.buyLog[1] = { at = time() - 3600, itemID = 2449,
            quantity = 4302, unitPrice = 59, resell = 146, market = "pve_horde" }""")
        self.open_ah()
        self.ui = self.ns.UI
        self.lua.globals().PriceBrokerForeverDB.settings.priceMode = "flip"

    def test_flip_mode_waits_and_never_posts_at_the_unsupported_target(self):
        _price, _source, check = self.ns.Data.FlipPrice(self.ns.Data, 2449, "", "pve_horde")
        self.assertEqual(_price, 146)
        self.assertEqual(check.status, "unsupported")
        ui = self.ui
        ui.tab.Click(ui.tab)
        tpb.FlowTest.select(type("S", (), {"ui": ui})(), "Earthroot")
        self.lua.execute(tpb_live(2449, 50))
        self.assertTrue(ui.waitSuggested)
        self.assertNotEqual(ui.d.money.Get(ui.d.money), 146)
        self.assertIn("original target of the flip (M(146)) not used: not selling recently",
                      ui.d.reason.text)
        self.assertIn("FLIP_TARGET_UNSUPPORTED", self.ns.Journal.Codes(ui.d.reason.text))
