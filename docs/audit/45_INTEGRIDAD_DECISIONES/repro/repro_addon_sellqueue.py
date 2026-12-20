"""[Reproducido] Hallazgo A en el addon (Lua real de PriceBrokerForever vía lupa, mock de WoW del repo).

Escenario ficticio: Linen Cloth (2589) en pve_horde, app p8 = 1000c, floor = 800c.
En vivo hay 50 unidades de otros a 500c (bajo el suelo) -> Data.Suggest dice "Wait: the app's floor".
Caso 1: sin cola -> WAIT, precio vacío.
Caso 2: cola con price = 1450 (precio antiguo enviado por "Add the Sell rows") -> POST a 1450.
Caso 3: cola con price = 600 (bajo el suelo) -> POST a 600, el Wait del suelo desaparece.
Se publica y se lee el registro del Decision Journal (dj.ring) que el addon guarda.
Ejecutar: PYTHONDONTWRITEBYTECODE=1 python3 repro_addon_sellqueue.py
"""
import sys
sys.dont_write_bytecode = True
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[4] / "addon" / "tests"))
import test_price_broker as tpb  # noqa: E402

APP = """
PriceBrokerForever_AppData = {
  formatVersion = 1, generatedAt = Mock and (Mock.now - 3600) or 0, region = "eu", homeMarket = "pve_horde",
  realms = {}, suffixes = {},
  fields = { "p2", "p8", "p24", "floor", "p50", "max", "grade", "vel", "stack" },
  markets = { pve_horde = { name = "PvE Horde", dataAt = 0, items = {
      [2589] = { 1200, 1000, 900, 800, 1000, 1500, "A", 10, 20 } }, variants = {} } },
}
"""


def run(queue_price, app=APP, live_price=500):
    class Case(tpb.BrokerTestCase):
        app_data = app + (
            "" if queue_price is None else
            f'PriceBrokerForever_AppData.sellQueue = {{ {{ market = "pve_horde", itemID = 2589,'
            f' suffix = "", price = {queue_price}, added = Mock.now - 86400*2, name = "Linen Cloth" }} }}')

        def runTest(self):
            pass
    c = Case()
    c.setUp()
    c.bag(0, 1, 2589, 27, name="Linen Cloth")
    c.lua.execute("Mock.commodity[2589] = true")
    c.open_ah()
    ui = c.ns.UI
    ui.tab.Click(ui.tab)
    if queue_price is None:   # without a queue the item is opened by hand
        tpb.FlowTest.select(type("S", (), {"ui": ui})(), "Linen Cloth")
    # with a queue the Price Broker tab opens the first queue entry by itself
    c.lua.execute("Mock.results[2589] = { { unitPrice = %d, quantity = 50, owners = {'Bob'},"
                  " numOwnerItems = 0, containsOwnerItem = false, timeLeftSeconds = 3600 } }"
                  " Mock.FireEvent('COMMODITY_SEARCH_RESULTS_UPDATED', 2589)" % live_price)
    out = {"queue_price": queue_price, "selectedQueue": bool(ui.selectedQueue), "suggested": ui.suggested, "waitSuggested": bool(ui.waitSuggested),
           "box_price": ui.d.money.Get(ui.d.money), "reason_line": ui.d.reason.text,
           "postTone": ui.postTone, "button": ui.d.postButton.text}
    if ui.suggested:
        ui.DoPost(ui)
        db = c.lua.globals().PriceBrokerForeverDB
        ring = db.dj and db.dj.ring
        out["journal_last"] = ring[len(ring)] if ring and len(ring) else None
        out["posts_sent"] = len(c.mock.posts)
    return out


# Caso 4/5: el app dice WAIT por tiempo (sell_when = later, 12 h) y el mercado en vivo está a 950c.
APP_WAIT = APP.replace('"fields = { "p2", "p8", "p24", "floor", "p50", "max", "grade", "vel", "stack" }', '')
APP_WAIT = APP.replace('"grade", "vel", "stack" }', '"grade", "vel", "stack", "minNow", "l2", "l8", "l24", "when", "waitH", "at", "gain", "then" }').replace(
    '{ 1200, 1000, 900, 800, 1000, 1500, "A", 10, 20 }',
    '{ 1200, 1000, 900, 800, 1000, 1500, "A", 10, 20, 950, 2, 8, 24, "later", 12, Mock.now + 43200, 0.2, 1200 }')

if __name__ == "__main__":
    cases = [(None, APP, 500), (1450, APP, 500), (600, APP, 500), (None, APP_WAIT, 950), (700, APP_WAIT, 950)]
    for qp, app, live in cases:
        print("CASE queue_price=%s app=%s live=%s" % (qp, "WAIT_TIMING" if app is APP_WAIT else "FLOOR", live))
        r = run(qp, app, live)
        for k, v in r.items():
            print(f"  {k}: {v}")
        print("-" * 60)
