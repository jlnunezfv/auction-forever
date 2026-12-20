"""[Reproducido] Hallazgos A, B, C, D, E y relacionados, con el código real de la app
(main e010d83) contra una base de datos TEMPORAL y FICTICIA creada aquí. Nada del repo ni de
datos reales se toca. Ejecutar:
    QT_QPA_PLATFORM=offscreen PYTHONDONTWRITEBYTECODE=1 python3 repro_app.py
Los métodos de la GUI se llaman "sin ventana" (función de la clase con un objeto mínimo que
tiene sólo los atributos que esa función usa): el código ejecutado es el del repo.
"""
from __future__ import annotations

import re
import shutil
import sqlite3
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace as NS

sys.dont_write_bytecode = True
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[4] / "downloader"))

from auction_forever import broker_export as be, sellqueue, dbfiles  # noqa: E402
from auction_forever.history import HistoryDB  # noqa: E402
from auction_forever.market import WatchlistStore  # noqa: E402
from auction_forever.gui import page_home, page_sellqueue, core  # noqa: E402
from auction_forever.gui.page_portfolio import PortfolioPage  # noqa: E402

REGION, HOME = "eu", "pve_horde"
T0 = int(time.time()) - 3 * 86400
OUT: list[str] = []


def say(*a):
    line = " ".join(str(x) for x in a)
    OUT.append(line)
    print(line)


def fresh():
    root = Path(tempfile.mkdtemp(prefix="ri-", dir=Path(__file__).parent))
    db = HistoryDB(root / "history.db")
    addons = root / "Interface" / "AddOns"
    addons.mkdir(parents=True)
    return root, db, addons / be.DATA_ADDON


def kpi(conn, item, scope=HOME, suffix="", grade="A", computed_at=None, **cols):
    base = {"region": REGION, "scope": scope, "item_id": item, "suffix": suffix,
            "computed_at": computed_at or T0, "window_hours": 168, "grade": grade}
    base.update(cols)
    keys = ",".join(base)
    conn.execute(f"INSERT OR REPLACE INTO item_kpis ({keys}) VALUES ({','.join('?' * len(base))})",
                 tuple(base.values()))
    conn.commit()


def queue_rows(conn):
    return [(r["market"], r["item_id"], r["units"], r["price"], r["position"], r["added_at"] - T0,
             r["posted"]) for r in sellqueue.entries(conn, REGION)]


def lua_block(folder: Path, name: str) -> str:
    text = (folder / "Data.lua").read_text()
    m = re.search(rf"\n  {name} = \{{\n(.*?)\n?  \}},", text, re.S)
    return (m.group(1) if m else "").strip() or "(empty)"


def manual_send(db_path: Path, folder: Path):
    """What Settings.send_broker_prices does in its thread (gui/page_settings.py:589-601):
    read-only connection, export() WITHOUT budget."""
    conn = dbfiles.connect_ro(db_path, timeout=30)
    try:
        return be.export(conn, REGION, folder, HOME)
    finally:
        conn.close()


def shared_stub(db_path: Path, folder: Path, sends: list, market=HOME):
    store = WatchlistStore(db_path)
    settings = NS(send_broker_prices=lambda cb=None: (sends.append(time.time()),
                                                       manual_send(db_path, folder)))
    window = NS(pages={"settings": settings}, current_page=lambda: None, dirty=set(),
                refresh_current=lambda: None)
    sh = NS(store=store, data=NS(region=REGION), ctx=NS(market=market), window=window,
            status=NS(emit=lambda t: None), mark_dirty=lambda *p: None)
    sh.queue_to_sell = lambda *a, **k: core.Shared.queue_to_sell(sh, *a, **k)
    return sh


# ---------------------------------------------------------------------------------------
def scenario_A_E():
    say("\n=== A/E: Today 'Add the Sell rows to the sell queue' over existing entries ===")
    root, db, folder = fresh()
    c = db.conn
    # 2449: held, app says WAIT (sell_when later), rec_price 60, 24 h price 145, floor 82
    kpi(c, 2449, price_24h_80=145, price_8h_80=140, p50=120, rec_price=60, floor_price=82,
        sell_floor=82, sell_when="later", sell_wait_h=30, min_price_now=40)
    # 765: held, an entry chosen earlier from My auctions at its suggested price 50
    kpi(c, 765, price_24h_80=45, price_8h_80=44, p50=44, rec_price=43, min_price_now=41)
    sends: list = []
    sh = shared_stub(db.path, folder, sends)
    # T0: the player queues 2449 from the item sheet (price None = live suggestion) and
    # 765 from My auctions at 50 (page_myauctions.py:408), each sent at once
    sellqueue.add(c, REGION, HOME, 2449, "", None, None, now=T0)
    sellqueue.add(c, REGION, HOME, 765, "", None, 50, now=T0 + 60)
    say("before :", queue_rows(c), "(market, item, units, price, position, added-T0 s, posted)")
    # Today rows as page_home.actions builds them (held at the 24 h price, portfolio.py:161)
    held = [{"item_id": 2449, "name": "Earthroot", "units": 4302, "price": 145, "value": 59000},
            {"item_id": 765, "name": "Silverleaf", "units": 20, "price": 45, "value": 900}]
    listed = [{"item_id": 2772, "name": "Iron Ore", "quantity": 5, "advice": "Let it expire, then repost",
               "tone": "amber", "suggested": 610, "market_key": "pvp_alliance", "character": "Alt"}]
    rows = page_home.actions(listed, held, [], [])
    say("Today rows:", [(r["decision"], r["item_id"], r["units"], r["price"]) for r in rows])
    stub = NS(table=NS(rows=lambda: rows), shared=sh, data=NS(region=REGION))
    page_home.HomePage._queue_all(stub)           # the real button handler
    after = queue_rows(c)
    say("after  :", after)
    say("exports triggered by the button:", len(sends))
    say("Data.lua sellQueue:\n   " + lua_block(folder, "sellQueue").replace("\n", "\n   "))
    shutil.rmtree(root)
    return after


def scenario_E_posted():
    say("\n=== E2: re-adding an item already posted (added_at kept) ===")
    root, db, folder = fresh()
    c = db.conn
    kpi(c, 2449, price_24h_80=145, p50=120)
    sends: list = []
    sh = shared_stub(db.path, folder, sends)
    sh.queue_to_sell(2449, "", None, 145)          # T_now: queued and sent
    added = c.execute("SELECT added_at FROM my_sell_queue").fetchone()[0]
    # the addon then posts 400 units (my_posts imported from the SavedVariables)
    c.execute("INSERT INTO my_posts (region, character, posted_at, item_id, suffix, quantity,"
              " unit_price, imported_at, market) VALUES (?,?,?,?,?,?,?,?,?)",
              (REGION, "Main-Realm", added + 5, 2449, "", 400, 145, added + 10, HOME))
    c.commit()
    manual_send(db.path, folder)                   # read-only: prune_posted cannot delete
    say("queue in DB after a manual send:", queue_rows(c))
    say("Data.lua sellQueue:", lua_block(folder, "sellQueue"))
    # days later the player decides again: sell the 3,902 left at 46c
    sh.queue_to_sell(2449, "", None, 46)
    say("after re-adding at 46c:", queue_rows(c), "-> is_done:",
        [sellqueue.is_done(r) for r in sellqueue.entries(c, REGION)])
    say("Data.lua sellQueue after the re-add (sent):", lua_block(folder, "sellQueue"))
    shutil.rmtree(root)


def scenario_C():
    say("\n=== C: remove / clear in the Sell queue and the Buy list do not re-send Data.lua ===")
    root, db, folder = fresh()
    c = db.conn
    kpi(c, 2449, price_24h_80=145, p50=120)
    kpi(c, 765, price_24h_80=45, p50=44)
    sends: list = []
    sh = shared_stub(db.path, folder, sends)
    sh.queue_to_sell(2449, "", None, 145)
    sh.store.add_shopping(REGION, HOME, 765, "", 40, 100, 80)   # gui/page_portfolio.py:75
    say("sends after add_shopping (manual buy list add):", len(sends) - 1, "(0 = not sent)")
    manual_send(db.path, folder)
    before = (lua_block(folder, "sellQueue"), lua_block(folder, "shopping"))
    pg = NS(shared=sh, data=NS(region=REGION), refresh=lambda: None)
    page_sellqueue.SellQueuePage._remove(pg, {"market": HOME, "item_id": 2449, "suffix": ""},
                                         refresh=False)
    pf = NS(shared=sh, data=NS(region=REGION), refresh=lambda: None,
            shop_info=NS(setText=lambda t: None))
    PortfolioPage._remove_entries(pf, [{"market": HOME, "item_id": 765, "suffix": ""}])
    sends_before = len(sends)
    say("DB after remove:", queue_rows(c), c.execute("SELECT COUNT(*) FROM my_shopping").fetchone())
    say("exports triggered by the removals:", len(sends) - sends_before)
    after = (lua_block(folder, "sellQueue"), lua_block(folder, "shopping"))
    say("Data.lua unchanged after removal:", before == after)
    say("  sellQueue:", after[0])
    say("  shopping :", after[1])
    shutil.rmtree(root)


def scenario_D():
    say("\n=== D: removing a manual buy entry lets the automatic flip of the same key reappear ===")
    root, db, folder = fresh()
    c = db.conn
    # grade C flip in the home market and a flip in a market the player never looks at
    kpi(c, 2449, grade="C", price_24h_80=145, p50=120, flip_ok=1, flip_max_buy=59,
        flip_units=4302, flip_resell=146, flip_profit=400000)
    kpi(c, 3818, scope="pvp_alliance", grade="B", price_24h_80=600, p50=580, flip_ok=1,
        flip_max_buy=300, flip_units=900, flip_resell=590, flip_profit=200000)
    store = WatchlistStore(db.path)
    store.add_shopping(REGION, HOME, 2449, "", 40, 100, 80, note="my decision")
    for r in be.shopping(c, REGION):
        say("  with manual  :", {k: r[k] for k in ("market", "itemID", "maxPrice", "units", "resell", "source")})
    store.remove_shopping(REGION, HOME, 2449, "")
    for r in be.shopping(c, REGION):
        say("  after remove :", {k: r[k] for k in ("market", "itemID", "maxPrice", "units", "resell", "source")})
    app_list = c.execute("SELECT COUNT(*) FROM my_shopping").fetchone()[0]
    say("  app Buy list rows (my_shopping):", app_list, "| exported shopping rows:", len(be.shopping(c, REGION)))
    shutil.rmtree(root)


def scenario_budget_and_market():
    say("\n=== Budget line and market of queue entries ===")
    root, db, folder = fresh()
    c = db.conn
    kpi(c, 2449, price_24h_80=145, p50=120)
    be.export(c, REGION, folder, HOME, budget=500000)           # statsjob path (with budget)
    say("after automatic export, 'budget =' in Data.lua:", "budget =" in (folder / "Data.lua").read_text())
    manual_send(db.path, folder)                                 # Settings / Sell queue button
    say("after manual send, 'budget =' in Data.lua:", "budget =" in (folder / "Data.lua").read_text())
    sends: list = []
    sh = shared_stub(db.path, folder, sends, market="pve_horde")
    # My auctions row of an Alliance character (market_key pvp_alliance), right-click > Add
    row = {"item_id": 2772, "suffix": "", "suggested": 610, "market_key": "pvp_alliance"}
    sh.queue_to_sell(row["item_id"], row.get("suffix") or "", None, row.get("suggested"))
    say("queue entry stored for the auction of pvp_alliance:", queue_rows(c))
    shutil.rmtree(root)


def scenario_race():
    say("\n=== Race: a list change queued as a late write, export runs first ===")
    root, db, folder = fresh()
    c = db.conn
    kpi(c, 2449, price_24h_80=145, p50=120)
    db.close()
    blocker = dbfiles.connect(root / "history.db", timeout=1)
    blocker.execute("BEGIN IMMEDIATE")                # another writer (stats job, import...)
    blocker.execute("UPDATE meta SET value = value WHERE key = 'x'")
    blocker.execute("INSERT INTO addon.my_sell_queue (region, market, item_id, suffix, position,"
                    " added_at) VALUES ('zz', 'x', 1, '', 1, 1)")   # holds addon.db's write lock
    sends: list = []
    sh = shared_stub(root / "history.db", folder, sends)
    sh.queue_to_sell(2449, "", 50, 145)              # write deferred (LateWrites), export runs
    say("late writes unfinished:", sh.store.late._queue.unfinished_tasks, "| Data.lua sellQueue:",
        lua_block(folder, "sellQueue"))
    blocker.rollback()
    blocker.close()
    sh.store.late.wait(15)
    ro = dbfiles.connect_ro(root / "history.db")
    say("DB after the late write landed:", [(r["item_id"], r["price"]) for r in sellqueue.entries(ro, REGION)],
        "| new exports:", len(sends) - 1)
    ro.close()
    shutil.rmtree(root)


if __name__ == "__main__":
    scenario_A_E()
    scenario_E_posted()
    scenario_C()
    scenario_D()
    scenario_budget_and_market()
    scenario_race()
    (Path(__file__).parent / "out_app.txt").write_text("\n".join(OUT) + "\n")
