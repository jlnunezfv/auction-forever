"""10G.2-F1 golden behaviour test: the Sell tab redesign must not change what
is suggested or posted.

For a fixed set of sell scenarios this records what the tab fills in
(price, quantity, duration) and every Post call and post log record, and
compares them with sell_golden.json, written from the code before the
redesign (main 44b8eb9, Price Broker 2.11.0).

Regenerate only on purpose:  GOLDEN_WRITE=1 python -m unittest addon/tests/test_sell_golden.py
"""
import json
import os
import unittest
from pathlib import Path

import test_price_broker as tpb

GOLDEN = Path(__file__).resolve().parent / "sell_golden.json"

# Fields of a post log record that do not depend on the clock.
LOG_FIELDS = ("itemID", "quantity", "unitPrice", "deposit", "suggested", "appPrice", "duration", "status",
              "lowest", "others", "ahState", "sellWithin", "priceMode", "market", "commodity", "seq")
POST_FIELDS = ("kind", "duration", "quantity", "price", "bid")

LIVE = """Mock.results[2589] = {
    { unitPrice = 950, quantity = 40, owners = {"Bob"}, numOwnerItems = 0, containsOwnerItem = false, timeLeftSeconds = 3600 },
    { unitPrice = 990, quantity = 10, owners = {"Me"}, numOwnerItems = 10, containsOwnerItem = true },
    { unitPrice = 1200, quantity = 5, owners = {"Ann"}, numOwnerItems = 0, containsOwnerItem = false } }
    Mock.FireEvent("COMMODITY_SEARCH_RESULTS_UPDATED", 2589)"""
UNDER_FLOOR = """Mock.results[2589] = { { unitPrice = 700, quantity = 5, owners = {"Bob"},
    numOwnerItems = 0, containsOwnerItem = false } }
    Mock.FireEvent("COMMODITY_SEARCH_RESULTS_UPDATED", 2589)"""


def plain(v):
    if v is None or isinstance(v, (bool, int, float, str)):
        return v
    return str(v)


class SellGoldenTest(tpb.BrokerTestCase):
    def setUp(self):
        tpb.BrokerTestCase.setUp(self)
        self.bag(0, 1, 2589, 20, name="Linen Cloth")
        self.bag(0, 2, 2589, 7, name="Linen Cloth")
        self.bag(1, 3, 2592, 4, name="Wool Cloth")
        self.bag(1, 4, 6948, 1, bound=True, name="Hearthstone")
        self.bag(2, 1, 1234, 1, name="Old Sword")
        self.lua.execute("Mock.classes[1234] = 2; Mock.commodity[2589] = true; Mock.commodity[2592] = true")
        self.open_ah()
        self.ui = self.ns.UI
    select = tpb.FlowTest.select

    def state(self):
        ui = self.ui
        d = ui.d
        sel = ui.selected
        return {
            "money": d.money.Get(d.money),
            "qty": d.qty.GetText(d.qty),
            "suggested": ui.suggested,
            "wait": bool(ui.waitSuggested),
            "duration": ui.PostDurationIndex(ui, sel) if sel else None,
        }

    def posted(self):
        db = self.lua.globals().PriceBrokerForeverDB
        logs = []
        for i in range(1, len(db.postLog) + 1):
            r = db.postLog[i]
            logs.append({k: plain(r[k]) for k in LOG_FIELDS})
        posts = []
        for i in range(1, len(self.mock.posts) + 1):
            p = self.mock.posts[i]
            posts.append({k: plain(p[k]) for k in POST_FIELDS})
        confirms = [plain(self.mock.confirms[i].price) for i in range(1, len(self.mock.confirms) + 1)]
        return {"log": logs, "posts": posts, "confirms": confirms}

    def post(self):
        self.ui.DoPost(self.ui)

    # -- scenarios: each returns a JSON-able record ---------------------------

    def sc_default_commodity(self):
        self.select("Linen Cloth")
        before = self.state()
        self.post()
        return {"before": before, **self.posted()}

    def sc_live_undercut(self):
        self.select("Linen Cloth")
        self.lua.execute(LIVE)
        before = self.state()
        self.ui.d.qty.SetText(self.ui.d.qty, "5")
        self.post()
        return {"before": before, **self.posted()}

    def sc_wait_then_typed(self):
        self.ns.SetSetting("respectFloor", True)
        self.select("Linen Cloth")
        self.lua.execute(UNDER_FLOOR)
        before = self.state()
        self.post()   # no price: nothing is sent
        mid = self.posted()
        self.ui.SetPrice(self.ui, 900, None, True)
        self.post()
        return {"before": before, "mid": mid, **self.posted()}

    def sc_override_price(self):
        self.select("Linen Cloth")
        self.lua.execute(LIVE)
        self.ui.SetPrice(self.ui, 1100, None, True)
        self.ui.d.qty.SetText(self.ui.d.qty, "7")
        self.post()
        return self.posted()

    def sc_duration_override(self):
        self.select("Linen Cloth")
        self.ui.durationOverride = 3
        self.ui.RefreshDetail(self.ui)
        before = self.state()
        self.ui.d.qty.SetText(self.ui.d.qty, "10")
        self.post()
        return {"before": before, **self.posted()}

    def sc_item_with_dialog(self):
        self.mock.needsConfirmation = True
        self.select("Old Sword")
        before = self.state()
        self.ui.SetPrice(self.ui, 25000, None, True)
        self.post()
        self.lua.execute("StaticPopupDialogs.AUCTION_HOUSE_POST_WARNING.OnAccept()")
        return {"before": before, **self.posted()}

    def sc_mode_app(self):
        self.ns.SetSetting("priceMode", "app")
        self.select("Linen Cloth")
        self.lua.execute(LIVE)
        before = self.state()
        self.post()
        return {"before": before, **self.posted()}

    def sc_mode_undercut_pct(self):
        self.ns.SetSetting("priceMode", "undercut")
        self.ns.SetSetting("undercutPercent", 5)
        self.select("Linen Cloth")
        self.lua.execute(LIVE)
        before = self.state()
        self.post()
        return {"before": before, **self.posted()}

    def sc_sell_within_24(self):
        self.ns.SetSetting("sellWithin", 24)
        self.select("Wool Cloth")
        before = self.state()
        self.post()
        return {"before": before, **self.posted()}

    def sc_settings_duration_2h(self):
        self.ns.SetSetting("duration", 1)
        self.select("Linen Cloth")
        before = self.state()
        self.post()
        return {"before": before, **self.posted()}

    SCENARIOS = ("default_commodity", "live_undercut", "wait_then_typed", "override_price", "duration_override",
                 "item_with_dialog", "mode_app", "mode_undercut_pct", "sell_within_24", "settings_duration_2h")

    def run_scenario(self, name):
        self.ui.tab.Click(self.ui.tab)
        return getattr(self, "sc_" + name)()

    def test_golden(self):
        # every scenario on a fresh addon: the base class setUp runs once per test, so
        # scenarios are run by sub-tests that each rebuild the addon
        results = {}
        for name in self.SCENARIOS:
            self.setUp()
            results[name] = json.loads(json.dumps(self.run_scenario(name)))
        if os.environ.get("GOLDEN_WRITE"):
            GOLDEN.write_text(json.dumps(results, indent=1, sort_keys=True) + "\n")
            return
        want = json.loads(GOLDEN.read_text())
        for name in self.SCENARIOS:
            with self.subTest(scenario=name):
                self.assertEqual(results[name], want[name])


if __name__ == "__main__":
    unittest.main()
