"""[Reproducido] Hallazgo D (seguimiento de unidades) en el addon real (lupa + mock del repo).

Una entrada manual (source list, units 100, added T) ya está comprada entera (100 en buyLog
con source "list", vía Buy.Log + Buy.Count, como hace Confirm). Después el usuario la borra en
la app; en el siguiente Data.lua el mismo objeto llega como flip automático (source flip,
units 4302). ¿Cuántas unidades le quedan por comprar según el addon?
También: re-guardar la entrada manual (INSERT OR REPLACE -> added nuevo) y un flip que
desaparece en un Data.lua y vuelve en otro (tras /reload).
Ejecutar: PYTHONDONTWRITEBYTECODE=1 python3 repro_addon_buycount.py
"""
import sys
sys.dont_write_bytecode = True
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[4] / "addon" / "tests"))
import test_price_broker as tpb  # noqa: E402


class G(tpb.BrokerTestCase):
    def runTest(self):
        pass


g = G()
g.setUp()
L = g.lua
L.execute("""
Mock.now = Mock.now or time()
PriceBrokerForever_AppData.shopping = {
  { market = "pve_horde", itemID = 2589, suffix = "", maxPrice = 40, units = 100, resell = 80,
    source = "list", added = time() - 3600 } }
""")
ns = g.ns
L.globals().ns_ = ns
manual = L.eval("PriceBrokerForever_AppData.shopping[1]")
print("manual entry: remaining before buying =", ns.Buy.Remaining(manual))
L.execute("ns_.Buy.Log(PriceBrokerForever_AppData.shopping[1], 100, 37);"
          " ns_.Buy.Count(PriceBrokerForever_AppData.shopping[1], 100)")
print("manual entry: remaining after buying 100 =", ns.Buy.Remaining(manual))

# next Data.lua (after /reload): the manual entry was removed, the flip of the same key is exported
L.execute("""PriceBrokerForever_AppData.shopping = {
  { market = "pve_horde", itemID = 2589, suffix = "", maxPrice = 59, units = 4302, resell = 146,
    source = "flip" } }""")
flip = L.eval("PriceBrokerForever_AppData.shopping[1]")
print("same item now as flip: remaining =", ns.Buy.Remaining(flip), "(units already bought of this item: 100)")

# manual entry saved again in the app (INSERT OR REPLACE writes a new added_at)
L.execute("""PriceBrokerForever_AppData.shopping = {
  { market = "pve_horde", itemID = 2589, suffix = "", maxPrice = 40, units = 100, resell = 80,
    source = "list", added = time() + 1 } }""")
again = L.eval("PriceBrokerForever_AppData.shopping[1]")
print("manual entry re-saved (new added): remaining =", ns.Buy.Remaining(again))

# a flip leaves the list at one load and comes back at the next one
L.execute("""PriceBrokerForever_AppData.shopping = {
  { market = "pve_horde", itemID = 2592, suffix = "", maxPrice = 500, units = 50, resell = 900, source = "flip" } }""")
f2 = L.eval("PriceBrokerForever_AppData.shopping[1]")
L.execute("ns_.Buy.Log(PriceBrokerForever_AppData.shopping[1], 50, 450); ns_.Buy.Count(PriceBrokerForever_AppData.shopping[1], 50)")
print("flip 2592 after buying its 50: remaining =", ns.Buy.Remaining(f2))
L.execute("PriceBrokerForever_AppData.shopping = {}; ns_.Buy.PruneFirstSeen()")   # load without it
L.execute("""PriceBrokerForever_AppData.shopping = {
  { market = "pve_horde", itemID = 2592, suffix = "", maxPrice = 500, units = 50, resell = 900, source = "flip" } }""")
L.execute("Mock.now = (Mock.now or 0) + 60")
import time as _t; _t.sleep(1.1)
L.execute("ns_.Buy.PruneFirstSeen()")                                              # next load with it
f3 = L.eval("PriceBrokerForever_AppData.shopping[1]")
print("flip 2592 back at the next load: remaining =", ns.Buy.Remaining(f3))
