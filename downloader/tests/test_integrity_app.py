"""PR E0: regression harness for the integrity of economic decisions (report 45,
app side). The addon side is addon/tests/test_integrity_addon.py.

Each test reproduces one finding of report 45 (docs/audit/45_INTEGRIDAD_DECISIONES,
repro/repro_app.py) against a temporary, fictitious database and asserts the
DESIRED behaviour of the product owner's decisions (report 45, section 16).
A test that fails on main today is a strict xfail whose reason names the
finding and the PR that fixes it: "E0:<id> fixed by PR <pr>". The PR that fixes
it removes the marker (a strict xfail that passes fails the suite). Tests
without a marker are guards: they pin behaviour that is correct today.

Matrix (test id -> finding -> fixing PR):

  E0:A              queue price exported, overrides the live analysis   A1  (decision 9)
  E0:A-b-rows       Today bulk button queues Repost lower / Priced low /
                    Let it expire / Alert rows                          A1  (decision 11)
  E0:A-b-price      Today bulk button sends the holding's 24 h price    A1  (decision 9)
  E0:A-b-overwrite  Today bulk button overwrites an earlier decision    A1
  E0:A-b-confirm    Today bulk button changes the queue without a
                    summary / confirmation                              A1  (decision 11)
  E0:A-b-double     Today bulk button adds the first row twice          A1
  E0:F2             Today right-click on an Alert / Buy row queues the
                    item at the alert or buy price                      A1  (decision 9)
  E0:E              queue upsert overwrites price/units, keeps
                    position/added_at                                   A1
  E0:E2             re-adding an item already posted never reaches
                    the addon                                           A1
  E0:F7             "Clear the queue" without confirmation              A1
  E0:market         queue entry saved for the shown market, not the
                    row's market                                        A1  (decision 14)
  E0:B-default      automatic buy list ON by default                    B1  fixed
  E0:B-filter       automatic buy list exports every flip_ok of every
                    market, confidence B/C included                     B1  fixed
  E0:B-guarantees   automatic buy list exports a flip with data older
                    than 6 h / without recent support / over budget     B1  fixed
  E0:D              deleted manual entry reappears as an automatic flip
                    with a larger max price / more units                B1  fixed
  E0:B1-notice      methodology does not say the automatic list is off
                    by default                                          B1  fixed
  E0:C-sq-remove    sell queue remove does not re-export                C1  fixed
  E0:C-sq-clear     sell queue clear does not re-export                 C1  fixed
  E0:C-bl-remove    buy list remove does not re-export                  C1  fixed
  E0:C-bl-add       manual buy list add does not export                 C1  fixed
  E0:F3-budget      manual Send writes Data.lua without the budget      C1  fixed
  E0:F4             late write lands after the export, never re-sent    C1  fixed
  E0:LW-order       LateWrites.pending() ignores the write in flight    C1  fixed
  E0:LW-done        LateWrites.done() also runs after a discarded write C1  fixed
  E0:F9-reexport    data age: re-export                                 A0 (fixed, now a guard)
  E0:F9-recompute   data age: recompute over the same scans             A0 (fixed, now a guard)
  E0:F9-download    data age: download without recompute               A0 (fixed, now a guard)
  E0:F9-other       data age: another market's update                   A0 (fixed, now a guard)
  E0:F9-unknown     data age: unknown provenance is not shown as recent A0 (fixed, now a guard)

Guards (pass today): PR #148 keeps an Earthroot-like flip off the buy list;
craft reagents are not blocked by the flip checks; a manual entry is exported
instead of the automatic flip of the same key; a queue entry without a price
travels without a price; Settings store only the values that differ from the
default (why existing users with the automatic list ON cannot be told apart).
"""

from __future__ import annotations

import re
import time
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from auction_forever import (background, broker_export as be, buylist, dbfiles, flipping,
                             flipsupport, listsync, methodology, sellqueue, tuning)
from auction_forever.history import HistoryDB

from auction_forever.market import WatchlistStore


@pytest.fixture
def unlocked(monkeypatch):
    """Report 45 §18: automatic flips are locked (autoflip_lock.LOCKED). These
    tests check the rules that apply once the lock is lifted, so they lift it
    here, for the test only."""
    from auction_forever import autoflip_lock
    monkeypatch.setattr(autoflip_lock, "LOCKED", False)

REGION, HOME, OTHER = "eu", "pve_horde", "pvp_alliance"
NOW = 1_797_700_000
T0 = NOW - 3 * 86400
H = 3600


def e0(id_: str, pr: str):
    """A known failure of report 45: strict, so the fixing PR must remove it."""
    return pytest.mark.xfail(strict=True, reason=f"E0:{id_} fixed by PR {pr}")


# -- fixtures -----------------------------------------------------------------------------
@pytest.fixture(autouse=True)
def _defaults(monkeypatch):
    # every test states the automatic buy list it needs; never leak a change
    monkeypatch.setattr(flipping, "AUTO_BUY_LIST", flipping.AUTO_BUY_LIST)


@pytest.fixture
def env(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    addons = tmp_path / "_forever_" / "Interface" / "AddOns"
    addons.mkdir(parents=True)
    yield NS(db=db, conn=db.conn, path=db.path, folder=addons / be.DATA_ADDON, root=tmp_path)
    db.close()


def kpi(conn, item, scope=HOME, suffix="", grade="A", computed_at=None, **cols):
    base = {"region": REGION, "scope": scope, "item_id": item, "suffix": suffix,
            "computed_at": computed_at or T0, "window_hours": 168, "grade": grade}
    base.update(cols)
    conn.execute(f"INSERT OR REPLACE INTO item_kpis ({','.join(base)}) VALUES"
                 f" ({','.join('?' * len(base))})", tuple(base.values()))
    conn.commit()


def lua_entry(block: str, item: int) -> str:
    """The line of one item in a list of Data.lua ("" when absent)."""
    return next((line for line in block.splitlines() if f"itemID = {item}," in line), "")


def lua_block(folder: Path, name: str) -> str:
    """The text of one list of Data.lua ("" when empty or not written)."""
    path = folder / "Data.lua"
    if not path.exists():
        return ""
    m = re.search(rf"\n  {name} = \{{\n(.*?)\n?  \}},", path.read_text(), re.S)
    return (m.group(1) if m else "").strip()


def queue_rows(conn):
    return [(r["market"], r["item_id"], r["units"], r["price"], r["position"], r["added_at"],
             r["posted"]) for r in sellqueue.entries(conn, REGION)]


def settings_stub(env, sends: list, prefs: dict | None = None):
    """The real SettingsPage.send_broker_prices, without a window: the task runs
    at once (shared.run_task) and every call is counted in `sends`."""
    from auction_forever.gui.page_settings import SettingsPage
    s = NS(_broker_folder=lambda: env.folder, broker_status=NS(setText=lambda _t: None),
           prefs={"home_market": HOME, **(prefs or {})}, data=NS(db_path=env.path),
           _show_broker=lambda: None)
    s.shared = NS(busy=lambda *_a: False, actions={"config": lambda: NS(region=REGION)},
                  run_task=lambda _title, work, done, _broke, text="": done(work(None)))

    def send(on_done=None):
        sends.append(time.time())
        SettingsPage.send_broker_prices(s, on_done)
    s.send_broker_prices = send
    s._export_job = lambda *a, **k: SettingsPage._export_job(s, *a, **k)
    s.export_now = lambda: SettingsPage.export_now(s)
    return s


def shared_stub(env, sends: list, market=HOME, prefs: dict | None = None):
    """core.Shared with only what the pages below use; queue_to_sell is the real one."""
    from auction_forever.gui import core
    store = WatchlistStore(env.path)
    settings = settings_stub(env, sends, prefs)
    window = NS(pages={"settings": settings}, current_page=lambda: None,
                refresh_current=lambda: None)
    from auction_forever.market import MarketData
    sh = NS(store=store, data=MarketData(env.path, REGION), ctx=NS(market=market),
            window=window, status=NS(emit=lambda t: sh.said.append(t)), said=[],
            mark_dirty=lambda *_p: None, prefs={})
    for name in ("queue_to_sell", "queue_plan", "apply_queue", "send_queue", "settings_changed"):
        setattr(sh, name, (lambda fn: lambda *a, **k: fn(sh, *a, **k))(getattr(core.Shared, name)))
    # the window's list synchronisation (report 45 C1), with no wait: each
    # export runs as soon as it is asked for (deterministic); a retry after a
    # failure is only recorded (sh.retries)
    sh.retries = []
    sh.sync = core.make_list_sync(sh, lambda seconds, fn: fn() if seconds < listsync.RETRY_SECONDS
                                  else sh.retries.append(fn))
    # the Settings page exports with the window's settings revision (as in the app)
    settings.shared.sync = sh.sync
    return sh


def manual_send(env):
    """What Settings > Send does in its thread: a read-only connection."""
    conn = dbfiles.connect_ro(env.path, timeout=30)
    try:
        return be.export(conn, REGION, env.folder, HOME)
    finally:
        conn.close()


@pytest.fixture
def no_dialogs(monkeypatch):
    """Every confirmation the app could ask is answered No / Cancel; the
    questions asked are recorded."""
    from PySide6.QtWidgets import QDialog, QMessageBox
    asked: list = []

    def refuse(*a, **_k):
        asked.append(a)
        return QMessageBox.No

    for name in ("question", "warning", "information"):
        monkeypatch.setattr(QMessageBox, name, staticmethod(refuse))
    monkeypatch.setattr(QMessageBox, "exec", lambda *a, **_k: (asked.append(a),
                                                               QMessageBox.Cancel)[1])
    monkeypatch.setattr(QDialog, "exec", lambda *a, **_k: (asked.append(a), 0)[1])
    return asked


@pytest.fixture
def yes_dialogs(monkeypatch):
    """Every confirmation is answered Yes; the questions asked are recorded."""
    from PySide6.QtWidgets import QMessageBox
    asked: list = []
    monkeypatch.setattr(QMessageBox, "question", staticmethod(
        lambda *a, **_k: (asked.append(a), QMessageBox.Yes)[1]))
    return asked


# -- A / A-b / E: the sell queue ----------------------------------------------------------
def today_rows():
    """Today rows as page_home.actions builds them (held at the 24 h price)."""
    from auction_forever.gui import page_home
    held = [{"item_id": 2449, "name": "Earthroot", "units": 4302, "price": 145, "value": 59000,
             "sell_market": HOME},
            {"item_id": 765, "name": "Silverleaf", "units": 20, "price": 45, "value": 900,
             "sell_market": HOME}]
    listed = [
        {"item_id": 2772, "name": "Iron Ore", "quantity": 5, "advice": "Let it expire, then repost",
         "tone": "amber", "suggested": 610, "market_key": OTHER, "character": "Alt"},
        {"item_id": 2770, "name": "Copper Ore", "quantity": 20, "advice": "Repost lower",
         "tone": "red", "suggested": 90, "market_key": HOME, "character": "Main"},
        {"item_id": 2771, "name": "Tin Ore", "quantity": 20, "advice": "Priced low",
         "tone": "amber", "suggested": 300, "market_key": HOME, "character": "Main"}]
    flips = [{"item_id": 3818, "name": "Fadeleaf", "flip_units": 900, "flip_max_buy": 300,
              "flip_resell": 590, "flip_profit": 200000}]
    alerts = [{"item_id": 2447, "name": "Peacebloom", "price": 12, "reason": "below 15c"}]
    return page_home.actions(listed, held, flips, alerts)


def queue_all(env, sends, rows=None):
    from auction_forever.gui import page_home
    sh = shared_stub(env, sends)
    stub = NS(table=NS(rows=lambda: rows if rows is not None else today_rows()), shared=sh,
              data=NS(region=REGION))
    page_home.HomePage._queue_all(stub)      # the real button handler
    sh.store.late.wait(10)
    return sh


def test_A_queue_price_is_kept_but_not_exported(env):
    """Decision 9: the app stops sending the queue prices (Live); they stay in
    the database, neither deleted nor converted."""
    kpi(env.conn, 765, price_24h_80=45, price_8h_80=44, p50=44)
    sellqueue.add(env.conn, REGION, HOME, 765, "", None, 50, now=T0)
    manual_send(env)
    assert [r[3] for r in queue_rows(env.conn)] == [50]          # kept in the database
    assert "itemID = 765" in lua_block(env.folder, "sellQueue")
    assert "price = nil" in lua_block(env.folder, "sellQueue")


def test_Ab_today_bulk_button_queues_only_sell_rows(env, yes_dialogs):
    """Decision 11: the bulk button leaves out Buy, Alert, Repost lower, Priced
    low, "Let it expire, then repost": only inventory to sell."""
    kpi(env.conn, 2449, price_24h_80=145, p50=120)
    kpi(env.conn, 765, price_24h_80=45, p50=44)
    queue_all(env, [])
    assert sorted(r[1] for r in queue_rows(env.conn)) == [765, 2449]


def test_Ab_today_bulk_button_does_not_send_the_holding_price(env, yes_dialogs):
    """Decision 9: rows queued by the button go to the addon without a frozen
    price (the holding's price_24h_80); the addon decides live."""
    kpi(env.conn, 2449, price_24h_80=145, p50=120, rec_price=60, sell_when="later")
    queue_all(env, [], rows=[r for r in today_rows() if r["decision"] == "Sell"])
    block = lua_block(env.folder, "sellQueue")
    assert "itemID = 2449" in block
    assert "price = 145" not in block and "price = 45," not in block
    assert "price = nil" in lua_entry(block, 2449)          # Live, no other frozen price


def test_Ab_today_bulk_button_keeps_an_earlier_decision(env, yes_dialogs):
    """An entry chosen earlier (765 at 50 from My auctions) is not silently
    overwritten by the bulk button (45 = the holding's 24 h price)."""
    kpi(env.conn, 765, price_24h_80=45, p50=44)
    sellqueue.add(env.conn, REGION, HOME, 765, "", 10, 50, now=T0)
    queue_all(env, [], rows=[r for r in today_rows() if r["item_id"] == 765])
    (row,) = queue_rows(env.conn)
    assert (row[2], row[3]) == (10, 50)


def test_Ab_today_bulk_button_asks_before_changing_the_queue(env, no_dialogs):
    """Decision 11: a summary (new, kept, left out, in conflict) before any
    change; answering No changes nothing."""
    kpi(env.conn, 2449, price_24h_80=145, p50=120)
    queue_all(env, [], rows=[r for r in today_rows() if r["decision"] == "Sell"])
    assert no_dialogs, "no confirmation was asked"
    assert queue_rows(env.conn) == []


def test_Ab_today_bulk_button_adds_the_first_row_once(env, yes_dialogs):
    from auction_forever.gui import page_home
    calls: list = []
    sh = shared_stub(env, [])
    real = sh.store.add_to_sell_queue
    sh.store.add_to_sell_queue = lambda *a, **k: (calls.append(a[2]), real(*a, **k))
    rows = [r for r in today_rows() if r["decision"] == "Sell"]
    page_home.HomePage._queue_all(NS(table=NS(rows=lambda: rows), shared=sh,
                                     data=NS(region=REGION)))
    assert sorted(calls) == sorted(r["item_id"] for r in rows)


def today_menu(monkeypatch, sh) -> object:
    """The right-click menu of Today's table, as HomePage builds it: the page
    is built until its "today_actions" table (no window shown)."""
    from PySide6.QtCore import QObject, Signal
    from PySide6.QtWidgets import QApplication
    from auction_forever.gui import page_home

    class Built(Exception):
        pass

    class Signals(QObject):
        my_auctions_changed = Signal()

    QApplication.instance() or QApplication([])
    real, menu = page_home.DataTable, {}

    def table(name, *a, **k):
        if name == "today_actions":
            menu["fn"] = k.get("row_menu")
            raise Built
        return real(name, *a, **k)

    monkeypatch.setattr(page_home, "DataTable", table)
    monkeypatch.setattr(page_home.HomePage, "_fill_push", lambda _self: None)
    signals = Signals()
    sh.my_auctions_changed = signals.my_auctions_changed
    sh.go = sh.open_item = lambda *_a, **_k: None
    try:
        page_home.HomePage(sh)
    except Built:
        pass
    return menu["fn"]


def test_F2_today_alert_or_buy_row_is_not_queued_at_its_price(env, monkeypatch):
    """Report 45 F2: right-click "Add to sell queue" on an Alert row of Today
    queued the item at the alert's price (the price now, 12c), and on a Buy
    row at the flip's buy side. These rows are nothing you hold: no sell queue
    entry at all, never one at an alert or buy price (decision 9)."""
    sh = shared_stub(env, [])
    sh.prefs = {}
    menu_for = today_menu(monkeypatch, sh)
    for row in (r for r in today_rows() if r["decision"] in ("Alert", "Buy")):
        action = dict(menu_for(row)).get("Add to sell queue (Price Broker)")
        if action:
            action(row)
    sh.store.late.wait(10)
    assert queue_rows(env.conn) == []


def test_E_adding_again_does_not_silently_overwrite(env):
    """Report 45 E: the upsert replaced price and units and kept position and
    added_at. A second add of a pending entry keeps the user's decision."""
    sellqueue.add(env.conn, REGION, HOME, 2449, "", 100, 145, now=T0)
    sellqueue.add(env.conn, REGION, HOME, 2449, "", 4302, 46, now=T0 + 3600)
    (row,) = queue_rows(env.conn)
    assert (row[2], row[3]) == (100, 145)


def test_E2_readding_an_item_already_posted_reaches_the_addon(env):
    """The entry was posted (my_posts after added_at): re-adding it is a new
    decision that must reach Data.lua, not stay 'done' and be pruned."""
    kpi(env.conn, 2449, price_24h_80=145, p50=120)
    sends: list = []
    sh = shared_stub(env, sends)
    sh.queue_to_sell(2449, "", market=HOME)
    # added an hour ago and posted 5 s later (no sleep: the clock of the
    # posts and of the queue has a resolution of one second)
    env.conn.execute("UPDATE my_sell_queue SET added_at = added_at - 3600")
    env.conn.commit()
    added = env.conn.execute("SELECT added_at FROM my_sell_queue").fetchone()[0]
    env.conn.execute("INSERT INTO my_posts (region, character, posted_at, item_id, suffix,"
                     " quantity, unit_price, imported_at, market) VALUES (?,?,?,?,?,?,?,?,?)",
                     (REGION, "Main-Realm", added + 5, 2449, "", 400, 145, added + 10, HOME))
    env.conn.commit()
    manual_send(env)
    assert "itemID = 2449" not in lua_block(env.folder, "sellQueue")   # done: left out
    sh.queue_to_sell(2449, "", market=HOME)    # sell the 3,902 left
    sh.store.late.wait(10)
    assert "itemID = 2449" in lua_block(env.folder, "sellQueue")


def test_F7_clearing_the_queue_asks_first(env, no_dialogs):
    from auction_forever.gui.page_sellqueue import SellQueuePage
    sellqueue.add(env.conn, REGION, HOME, 2449, "", None, None, now=T0)
    sh = shared_stub(env, [])
    SellQueuePage._clear(NS(shared=sh, data=NS(region=REGION), refresh=lambda: None))
    sh.store.late.wait(10)
    assert no_dialogs and len(queue_rows(env.conn)) == 1


def test_market_queue_entry_belongs_to_the_row_market(env):
    """Decision 14: a My auctions row of an Alliance character (market_key
    pvp_alliance) queued while the app shows PvE Horde."""
    from auction_forever.gui.page_myauctions import MyAuctionsPage
    sh = shared_stub(env, [], market=HOME)
    row = {"item_id": 2772, "suffix": "", "suggested": 610, "market_key": OTHER}
    menu = dict(MyAuctionsPage._menu(NS(shared=sh, _open=lambda _r: None), row))
    menu["Add to sell queue (Price Broker)"](row)
    sh.store.late.wait(10)
    assert [r[0] for r in queue_rows(env.conn)] == [OTHER]


def test_guard_queue_entry_without_price_travels_without_price(env):
    """Guard: an entry queued from the item sheet (price None) is Live in Data.lua."""
    kpi(env.conn, 2449, price_24h_80=145, p50=120)
    sellqueue.add(env.conn, REGION, HOME, 2449, "", None, None, now=T0)
    manual_send(env)
    block = lua_block(env.folder, "sellQueue")
    assert "itemID = 2449" in block and "price = nil" in block


# -- B / D: the automatic buy list --------------------------------------------------------
def fresh_markets(conn, at=NOW - H):
    """Both markets scanned at `at` (the data age of the automatic flips)."""
    for house, faction, kind in ((1, "horde", "pve"), (2, "alliance", "pvp")):
        conn.execute("INSERT OR REPLACE INTO houses (region, house_id, name, faction,"
                     " server_type) VALUES (?,?,?,?,?)", (REGION, house, f"H{house}", faction,
                                                          kind))
        conn.execute("INSERT INTO snapshots (region, house_id, taken_at, auctions)"
                     " VALUES (?,?,?,1)", (REGION, house, at))
    conn.commit()


def flips(conn, earthroot_grade="C"):
    """Three clear flips with recent support, computed after a scan of an hour
    ago: an Earthroot-like lot (grade C by default), a B of another market and
    an A of the home market."""
    fresh_markets(conn)
    at = NOW - H // 2
    # the run read the scan of an hour ago (item_kpis.snapshot_at, PR A0)
    kpi(conn, 2449, grade=earthroot_grade, price_24h_80=145, p50=120, flip_ok=1,
        flip_max_buy=59, flip_units=4302, flip_resell=146, flip_profit=400000,
        flip_support="supported", computed_at=at, snapshot_at=NOW - H)
    kpi(conn, 3818, scope=OTHER, grade="B", price_24h_80=600, p50=580, flip_ok=1,
        flip_max_buy=300, flip_units=900, flip_resell=590, flip_profit=200000,
        flip_support="supported", computed_at=at, snapshot_at=NOW - H)
    kpi(conn, 2447, grade="A", price_24h_80=20, p50=18, flip_ok=1, flip_max_buy=10,
        flip_units=50, flip_resell=19, flip_profit=4000, flip_support="supported",
        computed_at=at, snapshot_at=NOW - H)


@pytest.fixture
def auto_on(monkeypatch, unlocked):
    """The automatic list turned on, with a budget that fits every flip, and
    the lock of report 45 §18 lifted (these tests check the rules behind it)."""
    monkeypatch.setattr(flipping, "AUTO_BUY_LIST", True)
    monkeypatch.setattr(buylist, "AUTO_BUDGET", 10**9)
    monkeypatch.setattr(flipsupport, "ENABLED", True)


def exported(conn, source=None):
    return [(r["market"], r["itemID"], r["maxPrice"], r["units"], r["source"])
            for r in be.shopping(conn, REGION, HOME, NOW)
            if source is None or r["source"] == source]


def test_B_automatic_buy_list_is_off_by_default():
    """Decision 2: off by default, also in existing installations (a config
    without the key, see the guard below, gets the default)."""
    assert tuning.defaults()["flip_auto_buy_list"] is False
    assert tuning.clean({})["flip_auto_buy_list"] is False


def test_B_automatic_buy_list_when_on_takes_only_home_market_confidence_A(env, auto_on, unlocked):
    """Decision 2: when turned on, only what passes every guarantee at once:
    own market, confidence A, flip_ok, recent support, fresh data, budget. The
    three flips are supported and fresh: market and confidence decide."""
    flips(env.conn)
    assert [(m, i) for m, i, *_ in exported(env.conn, "flip")] == [(HOME, 2447)]


@pytest.mark.parametrize("missing", ["data older than 6 h", "no recent support", "over budget"])
def test_B_automatic_buy_list_holds_back_a_flip_missing_one_guarantee(env, auto_on,
                                                                      monkeypatch, missing):
    """Decisions 2 and 5: a home-market, confidence A flip that misses a single
    guarantee is not sent: market data older than 6 h, resale price without
    recent support (PR #148), or beyond the budget of automatic flips."""
    scanned = NOW - 7 * H if missing == "data older than 6 h" else NOW - H
    fresh_markets(env.conn, at=scanned)
    kpi(env.conn, 2447, grade="A", price_24h_80=20, p50=18, flip_ok=1, flip_max_buy=10,
        flip_units=50, flip_resell=19, flip_profit=4000, computed_at=NOW - H // 2,
        snapshot_at=scanned,
        flip_support="low_volume" if missing == "no recent support" else "supported")
    if missing == "over budget":
        monkeypatch.setattr(buylist, "AUTO_BUDGET", 10 * 50 - 1)   # costs 10c x 50
    assert exported(env.conn, "flip") == []


def test_D_deleted_manual_entry_does_not_come_back_as_a_flip(env, auto_on, unlocked):
    """Decision 10: deleting an entry means 'I no longer want this trade':
    the automatic flip of the same key does not reappear (59c x 4,302 after a
    manual 40c x 100). The flip is confidence A, supported and fresh here, and
    it IS exported before the manual entry, so only the exclusion can keep it
    away."""
    flips(env.conn, earthroot_grade="A")
    assert (HOME, 2449, 59, 4302, "flip") in exported(env.conn)
    store = WatchlistStore(env.path)
    store.add_shopping(REGION, HOME, 2449, "", 40, 100, 80, note="my decision")
    assert (HOME, 2449, 40, 100, "list") in exported(env.conn)
    store.remove_shopping(REGION, HOME, 2449, "")
    assert not [r for r in exported(env.conn) if r[1] == 2449]


def test_guard_manual_entry_wins_over_the_flip_of_the_same_key(env, auto_on):
    """Guard (decision 10): while the manual entry exists the flip never widens it."""
    flips(env.conn, earthroot_grade="A")
    WatchlistStore(env.path).add_shopping(REGION, HOME, 2449, "", 40, 100, 80)
    assert [r for r in exported(env.conn) if r[1] == 2449] == [(HOME, 2449, 40, 100, "list")]


def test_B1_methodology_says_the_automatic_list_is_off_by_default():
    """Decisions 2 and 13: the methodology explains the change where it
    describes the flips sent to the buy list."""
    paragraphs = [" ".join(p.lower().split()) for p in methodology.markdown().split("\n\n")]
    assert any("flip" in p and "buy list" in p and "off by default" in p for p in paragraphs)


def test_guard_settings_store_only_values_that_differ_from_the_default():
    """Guard (independent review, B1): config.json keeps only non-default
    values, so a user with the automatic list ON today has no stored value and
    cannot be told apart from one who never chose: B1 changes the default for
    everybody (decision 2)."""
    from auction_forever.gui.page_settings import SettingsPage
    values = dict(tuning.defaults())
    stub = NS(analysis_tabs=[NS(values=lambda: values)])
    assert SettingsPage.analysis_values(stub) == {}
    flipped = {**values, "flip_auto_buy_list": not values["flip_auto_buy_list"]}
    stub = NS(analysis_tabs=[NS(values=lambda: flipped)])
    assert SettingsPage.analysis_values(stub) == {
        "flip_auto_buy_list": flipped["flip_auto_buy_list"]}


def test_guard_pr148_keeps_an_earthroot_like_flip_off_the_buy_list(env, monkeypatch):
    """Guard (PR #148): a resale price without recent volume turns the flip off
    and the automatic list does not send it."""
    monkeypatch.setattr(flipping, "AUTO_BUY_LIST", True)
    for name, value in (("ENABLED", True), ("HOURS", 24), ("SHARE", 1.0), ("MIN_SALES", 5),
                        ("MIN_COVERAGE", 0.5), ("MAX_AGE_H", 6.0)):
        monkeypatch.setattr(flipsupport, name, value)
    t_end = NOW
    sales = [(t_end - (i % 24) * H - 60, 60 + i % 13, 15_009 / 873) for i in range(873)]
    sales.append((t_end - 5 * H, 146, 225.0))
    scans = [t_end - i * H for i in range(24)]
    f = flipping.Flip(units=4302, max_buy=59, resell=146, prob=0.94, profit=220_000, ok=True)
    flipsupport.apply(f, flipsupport.evaluate(sales, scans, t_end, t_end, 4302, 146))
    fields = flipping.to_fields(f, None, None)
    assert fields["flip_ok"] == 0
    kpi(env.conn, 2449, grade="B", price_24h_80=145, p50=66, flip_ok=fields["flip_ok"],
        flip_max_buy=59, flip_units=4302, flip_resell=146)
    assert exported(env.conn, "flip") == []


def test_guard_craft_reagents_are_not_blocked_by_flip_checks(tmp_path, monkeypatch):
    """Guard (decision 7): the flip checks do not apply to crafting materials."""
    from test_crafting import make_db
    from auction_forever import crafting
    monkeypatch.setattr(flipping, "AUTO_BUY_LIST", True)
    db = make_db(tmp_path)
    c = db.conn
    crafting.set_queue(c, REGION, HOME, 2963, 4, now=1767225000)
    c.execute("UPDATE item_kpis SET flip_ok = 0, flip_why = 'Not enough recent volume',"
              " flip_max_buy = 90, flip_units = 500, flip_resell = 150"
              " WHERE region = 'eu' AND scope = ? AND item_id = 2589", (HOME,))
    c.commit()
    linen = [r for r in be.shopping(c, REGION) if r["itemID"] == 2589]
    assert [r["source"] for r in linen] == ["craft"]
    db.close()


# -- C: every change reaches the addon ----------------------------------------------------
def sent_lists(env):
    return lua_block(env.folder, "sellQueue"), lua_block(env.folder, "shopping")


def test_C_removing_from_the_sell_queue_reexports(env):
    from auction_forever.gui.page_sellqueue import SellQueuePage
    kpi(env.conn, 2449, price_24h_80=145, p50=120)
    sh = shared_stub(env, [])
    sh.queue_to_sell(2449, "", None, market=HOME)
    assert "itemID = 2449" in sent_lists(env)[0]
    SellQueuePage._remove(NS(shared=sh, data=NS(region=REGION), refresh=lambda: None),
                          {"market": HOME, "item_id": 2449, "suffix": ""}, refresh=False)
    sh.store.late.wait(10)
    assert queue_rows(env.conn) == []
    assert "itemID = 2449" not in sent_lists(env)[0]


def test_C_clearing_the_sell_queue_reexports(env, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    from auction_forever.gui.page_sellqueue import SellQueuePage
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *_a, **_k: QMessageBox.Yes))
    kpi(env.conn, 2449, price_24h_80=145, p50=120)
    sh = shared_stub(env, [])
    sh.queue_to_sell(2449, "", None, market=HOME)
    SellQueuePage._clear(NS(shared=sh, data=NS(region=REGION), refresh=lambda: None))
    sh.store.late.wait(10)
    assert queue_rows(env.conn) == []
    assert "itemID = 2449" not in sent_lists(env)[0]


def test_C_removing_from_the_buy_list_reexports(env):
    from auction_forever.gui.page_portfolio import PortfolioPage
    kpi(env.conn, 765, price_24h_80=45, p50=44)
    sh = shared_stub(env, [])
    sh.store.add_shopping(REGION, HOME, 765, "", 40, 100, 80)
    manual_send(env)
    assert "itemID = 765" in sent_lists(env)[1]
    PortfolioPage._remove_entries(NS(shared=sh, data=NS(region=REGION), refresh=lambda: None,
                                     shop_info=NS(setText=lambda _t: None)),
                                  [{"market": HOME, "item_id": 765, "suffix": ""}])
    sh.store.late.wait(10)
    assert "itemID = 765" not in sent_lists(env)[1]


def test_C_manual_buy_list_add_is_exported(env, monkeypatch):
    """Add to the buy list (page_portfolio.trade, kind 'shopping') reaches Data.lua."""
    from auction_forever.gui import page_portfolio
    from PySide6.QtWidgets import QDialog

    class Accept:
        def __init__(self, *_a, **_k):
            pass

        def exec(self):
            return QDialog.Accepted

        def values(self):
            return 100, 40, 80

    monkeypatch.setattr(page_portfolio, "TradeDialog", Accept)
    kpi(env.conn, 765, price_24h_80=45, p50=44)
    sends: list = []
    sh = shared_stub(env, sends)
    manual_send(env)
    page = NS(shared=sh, data=NS(region=REGION))
    assert page_portfolio.trade(page, {"item_id": 765, "name": "Silverleaf"}, "shopping")
    sh.store.late.wait(10)
    assert "itemID = 765" in sent_lists(env)[1]


def test_F3_manual_send_keeps_the_budget(env):
    """The automatic export writes the budget of the budget picker; Settings >
    Send (and every send of the GUI) must not drop it."""
    kpi(env.conn, 2449, price_24h_80=145, p50=120)
    (env.root / "prefs.json").write_text('{"flip_budget": 500000}')
    be.export(env.conn, REGION, env.folder, HOME, budget=500000)    # statistics job path
    assert "budget = 500000" in (env.folder / "Data.lua").read_text()
    settings_stub(env, [], prefs={"flip_budget": 500000}).send_broker_prices()
    assert "budget = 500000" in (env.folder / "Data.lua").read_text()


def lock_lists(path: Path):
    """Another writer (statistics job, import) holding addon.db's write lock."""
    blocker = dbfiles.connect(path, timeout=1)
    blocker.execute("BEGIN IMMEDIATE")
    blocker.execute("INSERT INTO addon.my_sell_queue (region, market, item_id, suffix, position,"
                    " added_at) VALUES ('zz', 'x', 1, '', 1, 1)")
    return blocker


def test_F4_a_late_write_still_reaches_the_addon(env, monkeypatch):
    """The window's write waits (database busy) while the export runs at once:
    once the write lands, the change must be exported."""
    monkeypatch.setattr(background, "WINDOW_WRITE_SECONDS", 0.2)
    kpi(env.conn, 2449, price_24h_80=145, p50=120)
    env.db.close()
    blocker = lock_lists(env.path)
    sh = shared_stub(env, [])
    sh.queue_to_sell(2449, "", 50, market=HOME)
    assert "itemID = 2449" not in sent_lists(env)[0]            # exported before the write
    blocker.rollback()
    blocker.close()
    assert sh.store.late.wait(15)
    deadline = time.monotonic() + 5
    while "itemID = 2449" not in sent_lists(env)[0] and time.monotonic() < deadline:
        time.sleep(0.05)
    assert "itemID = 2449" in sent_lists(env)[0]


def test_LW_a_write_in_flight_counts_as_pending(env, monkeypatch):
    """Independent review 2.4: pending() is qsize(), 0 while the thread runs the
    write it took: a later change goes straight to the database and can overtake it."""
    monkeypatch.setattr(background, "BUSY_SECONDS", 0.5)
    env.db.close()
    blocker = lock_lists(env.path)
    late = background.LateWrites()
    late.put(env.path, sellqueue.REMOVE_SQL, (REGION, HOME, 2449, ""))
    deadline = time.monotonic() + 5
    while late._queue.qsize() and time.monotonic() < deadline:
        time.sleep(0.01)
    try:
        assert late._queue.unfinished_tasks == 1                # taken, still running
        assert late.pending()
    finally:
        blocker.rollback()
        blocker.close()
        late.wait(15)


def test_LW_done_does_not_report_a_discarded_write_as_saved(env, monkeypatch):
    """Independent review 2.4: after 5 failed tries the write is dropped but
    done() runs as after a success; C1 must tell them apart."""
    monkeypatch.setattr(background, "BUSY_SECONDS", 0.05)
    env.db.close()
    blocker = lock_lists(env.path)
    calls: list = []
    late = background.LateWrites(done=lambda *a, **k: calls.append((a, k)))
    late.put(env.path, sellqueue.REMOVE_SQL, (REGION, HOME, 2449, ""))
    try:
        assert late.wait(20)
    finally:
        blocker.rollback()
        blocker.close()
    # done() must run (an empty list would pass vacuously) and say "not saved"
    assert calls, "done() was never called"
    assert all(False in a or k.get("ok") is False for a, k in calls), calls


# -- F9: the age of the data --------------------------------------------------------------
def house(conn, house_id, faction, server_type="pve"):
    conn.execute("INSERT OR REPLACE INTO houses (region, house_id, name, faction, server_type)"
                 " VALUES (?, ?, ?, ?, ?)", (REGION, house_id, f"H{house_id}", faction,
                                             server_type))


def scan(conn, house_id, taken_at):
    conn.execute("INSERT INTO snapshots (region, house_id, taken_at, auctions) VALUES (?,?,?,1)",
                 (REGION, house_id, taken_at))


def run(conn, scope, computed_at, started_at=None):
    """A statistics run that published this market (kpi_snapshot_runs, kpi_market_runs)."""
    run_id = f"{started_at or computed_at}-abc"
    conn.execute("INSERT OR IGNORE INTO kpi_snapshot_runs (run_id, started_at, computed_at,"
                 " published_at, settings_hash, settings, scopes, status) VALUES"
                 " (?, ?, ?, ?, 'abc', '{}', '[]', 'published')",
                 (run_id, started_at or computed_at, computed_at, computed_at + 60))
    conn.execute("INSERT OR REPLACE INTO kpi_market_runs (region, scope, run_id, computed_at,"
                 " published_at) VALUES (?, ?, ?, ?, ?)",
                 (REGION, scope, run_id, computed_at, computed_at + 60))


def aged_market(conn, scan_at, computed_at, scope=HOME, house_id=1, item=2589):
    """A market whose statistics run (computed_at) read scans up to scan_at;
    the run records that scan in its rows (item_kpis.snapshot_at, PR A0)."""
    faction = scope.split("_")[1]
    house(conn, house_id, faction, scope.split("_")[0])
    scan(conn, house_id, scan_at)
    kpi(conn, item, scope=scope, computed_at=computed_at, price_8h_80=1000, p50=1000,
        snapshot_at=scan_at)
    run(conn, scope, computed_at)
    conn.commit()


def snapshot_at(conn, scope=HOME, now=NOW):
    return be.collect(conn, REGION, HOME, now=now)["markets"][scope].get("marketSnapshotAt")


def test_F9_reexport_does_not_make_the_data_younger(env):
    """Report 45 F9: the market's age is the scan its statistics used; writing
    Data.lua again changes generatedAt only."""
    aged_market(env.conn, scan_at=T0 - 600, computed_at=T0)
    first = be.collect(env.conn, REGION, HOME, now=NOW - 3600)
    again = be.collect(env.conn, REGION, HOME, now=NOW)
    assert first["generatedAt"] != again["generatedAt"]
    assert first["markets"][HOME].get("marketSnapshotAt") == T0 - 600
    assert again["markets"][HOME].get("marketSnapshotAt") == T0 - 600


def test_F9_recompute_over_the_same_scans_does_not_make_the_data_younger(env):
    """The statistics computed now (computed_at = now) from scans 3 days old."""
    aged_market(env.conn, scan_at=T0 - 600, computed_at=NOW - 60)
    assert be.collect(env.conn, REGION, HOME, now=NOW)["markets"][HOME]["dataAt"] == NOW - 60
    assert snapshot_at(env.conn) == T0 - 600


def test_F9_download_without_recompute_does_not_make_the_data_younger(env):
    """A scan downloaded after the run is not the run's: never the newest scan
    of the database when it is newer than the run."""
    aged_market(env.conn, scan_at=T0 - 600, computed_at=T0)
    scan(env.conn, 1, NOW - 300)                         # downloaded, not computed yet
    env.conn.commit()
    assert snapshot_at(env.conn) == T0 - 600


def test_F9_another_market_update_does_not_make_this_market_younger(env):
    aged_market(env.conn, scan_at=T0 - 600, computed_at=T0, scope=HOME, house_id=1)
    aged_market(env.conn, scan_at=NOW - 900, computed_at=NOW - 300, scope=OTHER, house_id=2,
                item=2590)
    assert snapshot_at(env.conn, HOME) == T0 - 600
    assert snapshot_at(env.conn, OTHER) == NOW - 900


def test_F9_unknown_provenance_is_not_shown_as_recent(env):
    """Report 45 section 16.2, F9 "unknown provenance": statistics rows that do
    not say which scan they used (rows written before the fix, no
    kpi_market_runs, no scan at or before the run) and a scan downloaded
    later: the age is unknown, never the newest scan of the database. The
    other market, whose run is known, keeps its own scan (so the export does
    carry marketSnapshotAt where it is known)."""
    aged_market(env.conn, scan_at=NOW - 900, computed_at=NOW - 300, scope=OTHER, house_id=2,
                item=2590)
    house(env.conn, 1, "horde", "pve")
    kpi(env.conn, 2589, scope=HOME, computed_at=T0, price_8h_80=1000, p50=1000)
    scan(env.conn, 1, NOW - 600)                   # downloaded after the run, not its scan
    env.conn.commit()
    assert snapshot_at(env.conn, OTHER) == NOW - 900
    assert snapshot_at(env.conn, HOME) is None


def test_guard_dataAt_is_per_market_and_stable_on_reexport(env):
    """Guard: the per-market dataAt (max computed_at) does not move on a re-export."""
    aged_market(env.conn, scan_at=T0 - 600, computed_at=T0)
    a = be.collect(env.conn, REGION, HOME, now=NOW - 3600)["markets"][HOME]["dataAt"]
    b = be.collect(env.conn, REGION, HOME, now=NOW)["markets"][HOME]["dataAt"]
    assert a == b == T0

