"""Sell queue safety (report 45, PR A1; PO decisions 9, 11 and 14): no price
sent, no silent overwrite, re-arming of an entry already posted, the row's
own market and units, the Today button's summary and the confirmation of
Clear. The scenarios of report 45 itself are in test_integrity_app.py."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from auction_forever import dbfiles, migrations, portfolio, sellqueue
from auction_forever.history import HistoryDB
import test_integrity_app as harness
from test_integrity_app import (HOME, OTHER, REGION, T0, kpi, lua_block, queue_all, queue_rows,
                                shared_stub, today_rows)

ADDON = Path(__file__).resolve().parents[2] / "addon" / "PriceBrokerForever"

# the fixtures of the report 45 harness
env, no_dialogs, yes_dialogs = harness.env, harness.no_dialogs, harness.yes_dialogs


def post(conn, item, quantity, at, market=HOME, suffix=""):
    conn.execute("INSERT INTO my_posts (region, character, posted_at, item_id, suffix,"
                 " quantity, unit_price, imported_at, market) VALUES (?,?,?,?,?,?,?,?,?)",
                 (REGION, "Main-Realm", at, item, suffix, quantity, 100, at + 10, market))
    conn.commit()


def entry(conn, item, market=HOME):
    return next(r for r in sellqueue.entries(conn, REGION) if r["item_id"] == item
                and r["market"] == market)


# -- sellqueue.py -------------------------------------------------------------------------
def test_adding_again_keeps_units_price_position_and_date(env):
    sellqueue.add(env.conn, REGION, HOME, 2449, "", 100, 145, now=T0)
    sellqueue.add(env.conn, REGION, HOME, 765, "", None, None, now=T0 + 1)
    sellqueue.add(env.conn, REGION, HOME, 2449, "", None, None, now=T0 + 3600)
    first = entry(env.conn, 2449)
    assert (first["units"], first["price"], first["position"], first["added_at"],
            first["armed_at"]) == (100, 145, 1, T0, T0)


def test_an_entry_already_posted_is_rearmed_and_reaches_the_addon(env):
    sellqueue.add(env.conn, REGION, HOME, 2449, "", 100, None, now=T0)
    sellqueue.add(env.conn, REGION, HOME, 765, "", None, None, now=T0 + 1)
    post(env.conn, 2449, 100, T0 + 60)
    assert sellqueue.is_done(entry(env.conn, 2449))
    sellqueue.add(env.conn, REGION, HOME, 2449, "", 50, None, now=T0 + 7200)
    e = entry(env.conn, 2449)
    # a new decision: the new units, at the end, posts counted from now; the
    # original date is kept
    assert (e["units"], e["position"], e["added_at"], e["armed_at"], e["posted"]) == \
        (50, 3, T0, T0 + 7200, 0)
    out = {r["itemID"]: r for r in sellqueue.export_entries(env.conn, REGION)}
    assert out[2449]["added"] == T0 + 7200 and out[2449]["units"] == 50
    post(env.conn, 2449, 20, T0 + 7300)
    assert entry(env.conn, 2449)["posted"] == 20
    assert not sellqueue.is_done(entry(env.conn, 2449))


def test_rearm_keeps_a_stored_price_in_the_database_but_never_sends_it(env):
    sellqueue.add(env.conn, REGION, HOME, 2449, "", 10, 145, now=T0)
    post(env.conn, 2449, 10, T0 + 5)
    sellqueue.add(env.conn, REGION, HOME, 2449, "", 10, 99, now=T0 + 600)
    assert entry(env.conn, 2449)["price"] == 145
    assert [r["price"] for r in sellqueue.export_entries(env.conn, REGION)] == [None]


def test_only_posts_of_the_entrys_own_market_count(env):
    """Investigation of report 45 A1: a post of another market, or one whose
    market is unknown, no longer marks an entry done."""
    sellqueue.add(env.conn, REGION, HOME, 2449, "", None, None, now=T0)
    post(env.conn, 2449, 5, T0 + 5, market=OTHER)
    post(env.conn, 2449, 5, T0 + 6, market=None)
    post(env.conn, 2449, 5, T0 - 60)                  # before it was added
    assert entry(env.conn, 2449)["posted"] == 0
    assert sellqueue.prune_posted(env.conn, REGION) == 0
    post(env.conn, 2449, 5, T0 + 7)
    assert sellqueue.prune_posted(env.conn, REGION) == 1


def test_update_is_the_explicit_edit_of_the_units(env):
    sellqueue.add(env.conn, REGION, HOME, 2449, "", 100, None, now=T0)
    sellqueue.update(env.conn, REGION, HOME, 2449, "", 40)
    assert entry(env.conn, 2449)["units"] == 40


def test_plan_sorts_new_rearm_kept_conflict_and_skipped(env):
    sellqueue.add(env.conn, REGION, HOME, 1, "", 10, None, now=T0)
    sellqueue.add(env.conn, REGION, HOME, 2, "", 10, None, now=T0)
    sellqueue.add(env.conn, REGION, HOME, 3, "", None, 500, now=T0)
    sellqueue.add(env.conn, REGION, HOME, 4, "", 10, None, now=T0)
    post(env.conn, 4, 10, T0 + 5)
    rows = sellqueue.entries(env.conn, REGION)
    plan = sellqueue.plan(rows, [
        {"item_id": 1, "units": 10, "market": HOME},          # same units: kept
        {"item_id": 2, "units": 99, "market": HOME},          # other units: conflict
        {"item_id": 3, "units": None, "market": HOME},        # stored price: conflict
        {"item_id": 4, "units": 5, "market": HOME},           # posted: re-armed
        {"item_id": 5, "units": None, "market": HOME},        # new
        {"item_id": 5, "units": None, "market": HOME},        # twice
        {"item_id": 1, "units": 10, "market": OTHER},         # other market: new
        {"item_id": 6, "units": 1, "market": None},           # market not known
        {"item_id": 7, "units": 1, "market": HOME, "skip": "Buy"}])
    ids = {k: [(r["item_id"], r.get("market")) for r in v] for k, v in plan.items()}
    assert ids == {"new": [(5, HOME), (1, OTHER)], "rearm": [(4, HOME)],
                   "kept": [(1, HOME)], "conflict": [(2, HOME), (3, HOME)],
                   "skipped": [(5, HOME), (6, None), (7, HOME)]}
    assert [r["why"] for r in plan["skipped"]] == ["twice in the list",
                                                   "auction house not known", "Buy"]


def test_migration_32_adds_armed_at_and_keeps_every_entry_and_price(tmp_path):
    path = tmp_path / "history.db"
    db = HistoryDB(path)
    sellqueue.add(db.conn, REGION, HOME, 2449, "", 100, 145, now=T0)
    db.close()
    conn = dbfiles.connect(path)
    conn.execute("ALTER TABLE my_sell_queue DROP COLUMN armed_at")
    conn.execute("UPDATE meta SET value='31' WHERE key='schema_version'")
    conn.commit()
    conn.close()
    db = HistoryDB(path)
    assert migrations.version(db.conn) == migrations.latest() >= 32
    (row,) = queue_rows(db.conn)
    assert row[:6] == (HOME, 2449, 100, 145, 1, T0)
    assert entry(db.conn, 2449)["armed_at"] == T0         # NULL = added_at
    db.close()


# -- the row's own market (decision 14) and the app's messages ----------------------------
def test_unknown_market_adds_nothing_and_says_why(env):
    sh = shared_stub(env, [])
    text = sh.queue_to_sell(2449, "", 10, market=None)
    assert queue_rows(env.conn) == [] and "not known" in text


def test_adding_an_item_already_queued_says_so(env):
    sends: list = []
    sh = shared_stub(env, sends)
    sh.queue_to_sell(2449, "", 10, market=OTHER)
    assert len(sends) == 1
    text = sh.queue_to_sell(2449, "", 4302, market=OTHER)
    assert "Already in the sell queue" in text and len(sends) == 1
    assert [(r[0], r[2]) for r in queue_rows(env.conn)] == [(OTHER, 10)]


def test_holdings_know_their_market_only_when_it_is_one(env):
    inv = ("INSERT INTO my_inventory (region, character, realm, market, item_id, suffix,"
           " location, count, name, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)")
    env.conn.executemany(inv, [
        (REGION, "A", "R", HOME, 1, "", "bags", 5, "One", T0),
        (REGION, "B", "R", HOME, 1, "", "bank", 5, "One", T0),
        (REGION, "A", "R", HOME, 2, "", "bags", 5, "Two", T0),
        (REGION, "C", "R", OTHER, 2, "", "bags", 5, "Two", T0),
        (REGION, "D", "R", None, 3, "", "bags", 5, "Three", T0)])
    env.conn.commit()
    pf = portfolio.load(env.conn, REGION, HOME)
    got = {h["item_id"]: h["sell_market"] for h in pf.holdings}
    assert got == {1: HOME, 2: None, 3: None}


# -- Today (decision 11) ------------------------------------------------------------------
def test_today_rows_carry_their_market():
    rows = {r["item_id"]: r for r in today_rows()}
    assert (rows[2449]["market"], rows[2772]["market"], rows[2447].get("market")) == \
        (HOME, OTHER, None)


def test_today_menu_offers_the_queue_only_on_rows_you_can_sell(env):
    from auction_forever.gui import page_home
    sh = shared_stub(env, [], market=OTHER)          # the window shows another market
    offered = {}
    for r in today_rows():
        menu = dict(page_home.row_menu(sh, r))
        offered[r["decision"]] = "Add to sell queue (Price Broker)" in menu
        if r["item_id"] == 2449:
            menu["Add to sell queue (Price Broker)"](r)
    assert offered == {"Repost lower": False, "Let it expire, then repost": False,
                       "Priced low": False, "Alert": False, "Sell": True, "Buy": False}
    assert [(r[0], r[1], r[2], r[3]) for r in queue_rows(env.conn)] == [
        (HOME, 2449, 4302, None)]                       # the row's market and units


def test_listed_auction_rows_lead_to_my_auctions_instead_of_the_queue(env):
    """Decision 11 (review of PR A1, P2-1): an auction still up (Repost lower,
    Priced low, "Let it expire, then repost") is not queued from a right-click
    in Today or in My auctions; Today leads to My auctions instead."""
    from auction_forever.gui import page_home
    from auction_forever.gui.page_myauctions import MyAuctionsPage
    sh = shared_stub(env, [])
    went: list = []
    sh.go = went.append
    for r in (r for r in today_rows() if r["go"] == "auctions"):
        menu = dict(page_home.row_menu(sh, r))
        assert "Add to sell queue (Price Broker)" not in menu
        menu["Open in My auctions"](r)
    assert went == ["sell/auctions"] * 3
    page = NS(shared=sh, _open=lambda _r: None)
    for advice, offered in (("Repost lower", False), ("Priced low", False),
                            ("Let it expire, then repost", False), ("Keep", True),
                            ("Wait", True)):
        row = {"item_id": 2772, "suffix": "", "quantity": 5, "advice": advice,
               "market_key": OTHER}
        menu = dict(MyAuctionsPage._menu(page, row))
        assert ("Add to sell queue (Price Broker)" in menu) is offered, advice
    assert queue_rows(env.conn) == []


def test_the_message_of_the_add_names_where_the_item_went(env):
    """Review of PR A1, P2-3: the add says which auction house's queue the
    item went to. Since PR C1 every list is sent by the list synchronisation,
    whose message ("Your lists are sent...") is about all the lists."""
    kpi(env.conn, 2449, price_24h_80=145, p50=120)
    sh = shared_stub(env, [])
    sh.queue_to_sell(2449, "", 10, market=OTHER)
    assert any(t.startswith("Added to the sell queue of PvP Alliance,") for t in sh.said), \
        sh.said


def test_a_stored_price_is_never_put_on_a_rearmed_entry(env):
    """Review of PR A1, P2-5: `price` is for a new entry only."""
    sellqueue.add(env.conn, REGION, HOME, 2449, "", 10, None, now=T0)
    post(env.conn, 2449, 10, T0 + 5)
    sellqueue.add(env.conn, REGION, HOME, 2449, "", 10, 99, now=T0 + 600)
    assert entry(env.conn, 2449)["price"] is None


def addon_queue(lua_text: str, post_log: list[tuple[int, int]]):
    """The real Queue.lua of Price Broker Forever on the exported Data.lua,
    with `post_log` = (time, quantity) posts of the addon."""
    lupa = pytest.importorskip("lupa")
    lua = lupa.lua51.LuaRuntime(unpack_returned_tuples=True)
    lua.execute(lua_text)
    lua.execute("""
        ns = { db = { postLog = {} } }
        ns.Data = {}
        function ns.Data:App() return PriceBrokerForever_AppData end
        function ns.Data:CurrentMarket() return "pve_horde" end
    """)
    source = (ADDON / "Queue.lua").read_text(encoding="utf-8")
    lua.eval("function(src) return assert(loadstring(src, 'Queue.lua')) end")(source)(
        "PriceBrokerForever", lua.globals().ns)
    log = lua.globals().ns.db.postLog
    for i, (at, qty) in enumerate(post_log, 1):
        log[i] = lua.table_from({"itemID": 2449, "suffix": "", "at": at, "quantity": qty,
                                 "status": "posted", "market": HOME})
    return lua.globals().ns.Queue, lua.globals().PriceBrokerForever_AppData.sellQueue


def test_posted_units_are_counted_once_by_app_and_addon(env):
    """Review of PR A1, P1-1: the app sent the units LEFT with the original
    `added`, and Queue.lua subtracted the same posts again (10 queued, 4
    posted: the addon showed 2 left and took the entry as done after 6). Now
    the app sends the total and the addon subtracts once."""
    from auction_forever import broker_export as be
    sellqueue.add(env.conn, REGION, HOME, 2449, "", 10, None, now=T0)
    post(env.conn, 2449, 4, T0 + 60)                  # imported from the addon's file
    (sent,) = sellqueue.export_entries(env.conn, REGION)
    assert (sent["units"], sent["added"]) == (10, T0)
    lua_text = be.to_lua(be.collect(env.conn, REGION, HOME, now=T0 + 120))
    queue, entries = addon_queue(lua_text, [(T0 + 60, 4)])
    assert queue.UnitsLeft(entries[1]) == 6
    assert not queue.IsDone(entries[1])
    queue, entries = addon_queue(lua_text, [(T0 + 60, 4), (T0 + 200, 2)])
    assert (queue.UnitsLeft(entries[1]), queue.IsDone(entries[1])) == (4, False)
    queue, entries = addon_queue(lua_text, [(T0 + 60, 4), (T0 + 200, 6)])
    assert (queue.UnitsLeft(entries[1]), queue.IsDone(entries[1])) == (0, True)
    # the app agrees: done after 10, not before
    post(env.conn, 2449, 2, T0 + 200)
    assert not sellqueue.is_done(entry(env.conn, 2449))
    assert sellqueue.export_entries(env.conn, REGION)[0]["units"] == 10
    post(env.conn, 2449, 4, T0 + 300)
    assert sellqueue.is_done(entry(env.conn, 2449))


def test_today_button_summary_names_every_group(env, yes_dialogs):
    sellqueue.add(env.conn, REGION, HOME, 765, "", 10, 50, now=T0)
    queue_all(env, [])
    (question,) = yes_dialogs
    text = question[2]
    for part in ("Queue 1 item(s) at Price Broker's live price", "New: 1 (Earthroot)",
                 "other units or a stored price, kept as they are: 1 (Silverleaf)",
                 "Left out: 5", "Let it expire, then repost 1", "Repost lower 1",
                 "Priced low 1", "Alert 1", "Buy 1", "Sell, My auctions"):
        assert part in text, part
    assert sorted((r[1], r[2], r[3]) for r in queue_rows(env.conn)) == [
        (765, 10, 50), (2449, 4302, None)]


def test_today_button_leaves_out_held_rows_of_an_unknown_market(env, yes_dialogs):
    rows = [dict(r, market=None) if r["item_id"] == 765 else r for r in today_rows()
            if r["decision"] == "Sell"]
    queue_all(env, [], rows=rows)
    assert "auction house not known 1" in yes_dialogs[0][2]
    assert [r[1] for r in queue_rows(env.conn)] == [2449]


def test_today_button_with_nothing_new_asks_nothing(env, no_dialogs):
    sellqueue.add(env.conn, REGION, HOME, 2449, "", 4302, None, now=T0)
    sellqueue.add(env.conn, REGION, HOME, 765, "", 20, None, now=T0)
    sh = queue_all(env, [], rows=[r for r in today_rows() if r["decision"] == "Sell"])
    assert no_dialogs == [] and "Nothing to add" in sh.said[-1]


def test_today_button_sends_the_queue_once(env, yes_dialogs):
    kpi(env.conn, 2449, price_24h_80=145, p50=120)
    kpi(env.conn, 765, price_24h_80=45, p50=44)
    sends: list = []
    queue_all(env, sends)
    assert len(sends) == 1
    assert "price = nil" in lua_block(env.folder, "sellQueue")


# -- Clear (F7) ---------------------------------------------------------------------------
def test_clear_names_the_count_and_clears_on_yes(env, yes_dialogs):
    from auction_forever.gui.page_sellqueue import SellQueuePage
    sellqueue.add(env.conn, REGION, HOME, 2449, "", None, None, now=T0)
    sellqueue.add(env.conn, REGION, HOME, 765, "", None, None, now=T0)
    sellqueue.add(env.conn, REGION, OTHER, 765, "", None, None, now=T0)
    sh = shared_stub(env, [])
    SellQueuePage._clear(NS(shared=sh, data=NS(region=REGION), refresh=lambda: None))
    sh.store.late.wait(10)
    assert "Remove all 2 item(s)" in yes_dialogs[0][2]
    assert [r[0] for r in queue_rows(env.conn)] == [OTHER]    # the market shown only


def test_methodology_describes_the_queue_behaviour():
    from auction_forever import methodology
    text = " ".join(methodology.markdown().split())
    for part in ("without prices", "kept in the app's database but not sent or used for now",
                 "never to the auction house the window happens to show",
                 "keeps the entry as it is", "an entry already posted is queued again",
                 "Queue the Sell rows (live price)", "asks before anything changes",
                 "the addon does not record which posts came from the queue"):
        assert part in text, part
