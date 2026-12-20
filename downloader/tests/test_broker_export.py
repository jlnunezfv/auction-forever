import json
from pathlib import Path

import pytest

from auction_forever import broker_export as be
from auction_forever.config import Config
from auction_forever.history import HistoryDB

ADDON_DIR = Path(__file__).resolve().parents[2] / "addon" / "PriceBrokerForever"


def make_db(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    c = db.conn
    c.executemany("INSERT INTO houses (region, house_id, name, faction, server_type)"
                  " VALUES ('eu', ?, ?, ?, ?)",
                  [(1, "Horde", "horde", "pve"), (2, "Horde", "horde", "pvp"),
                   (3, "Blackwater", "neutral", "pve")])
    rows = [
        # scope, item, suffix, p2, p8, p24, floor, p50, max, grade, vel, stack, min
        ("pve_horde", 2589, "", 1200, 1000, 900.4, 800, 1000, 1500, "A", 12.5, 20, 950),
        ("pve_horde", 15000, "of the Bear", 50000, 40000, 30000, 25000, 40000, 60000, "B", 0.1, 1,
         None),
        ("pve_horde", 777, "", None, None, None, None, None, 10, "C", None, None, None),
        ("pvp_horde", 2589, "", 2200, 2000, 1900, 1800, 2000, 2500, "A", 3, 20, 2100),
        ("all", 2589, "", 1, 1, 1, 1, 1, 1, "A", 1, 1, 1),
        ("house:1", 2589, "", 1, 1, 1, 1, 1, 1, "A", 1, 1, 1),
    ]
    c.executemany(
        "INSERT INTO item_kpis (region, scope, item_id, suffix, computed_at, window_hours,"
        " price_2h_80, price_8h_80, price_24h_80, floor_price, p50, max_price, grade,"
        " velocity_per_hour, stack_size, min_price_now) VALUES ('eu', ?, ?, ?, 1767220000, 336,"
        " ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
    c.executemany("INSERT INTO addon_scans (scan_id, region, realm, house_label, started_at,"
                  " api_house_id) VALUES (?, 'eu', ?, 'Horde', ?, ?)",
                  [("a", "Firemaw", 100, 2), ("b", "Nethergarde", 200, 1)])
    c.commit()
    return db


def addons(tmp_path):
    path = tmp_path / "World of Warcraft" / "_forever_" / "Interface" / "AddOns"
    path.mkdir(parents=True)
    return path


def test_collect(tmp_path):
    db = make_db(tmp_path)
    data = be.collect(db.conn, "eu", now=1767225600)
    assert sorted(data["markets"]) == ["pve_horde", "pvp_horde"]
    m = data["markets"]["pve_horde"]
    assert m["name"] == "PvE Horde"
    entry = dict(zip(data["fields"], m["items"][2589]))
    assert m["items"][2589][:10] == [1200, 1000, 900, None, 1000, 1500, "A", 12.5, 20, 950]
    # the floor is the lowest price worth posting at (sell_floor, P4); the
    # min price (P25 of the sales) travels apart
    assert entry["p25"] == 800 and entry.get("floor") is None
    assert data["objective"] == "balanced"
    assert 777 not in m["items"]  # no price at all
    assert m["variants"][15000]["of the Bear"][1] == 40000
    assert data["realms"] == {"Firemaw": "pvp", "Nethergarde": "pve"}
    assert data["homeMarket"] == "pve_horde"  # latest in-game scan
    assert be.collect(db.conn, "eu", "pvp_horde")["homeMarket"] == "pvp_horde"
    assert data["suffixes"][12722] == "of the Bear"


def test_collect_duration_and_timing(tmp_path):
    db = make_db(tmp_path)
    db.conn.execute("UPDATE item_kpis SET listing_8h = 24, sell_when = 'later', sell_wait_h = 6,"
                    " sell_at = 1767247200, sell_gain = 0.0712, my_unsold_streak = 2"
                    " WHERE scope = 'pve_horde' AND item_id = 2589")
    data = be.collect(db.conn, "eu", now=1767225600)
    entry = dict(zip(data["fields"], data["markets"]["pve_horde"]["items"][2589]))
    assert entry["l8"] == 24 and entry["when"] == "later" and entry["waitH"] == 6.0
    assert entry["at"] == 1767247200 and entry["gain"] == 0.071 and entry["unsold"] == 2
    assert data["timingHours"] == 8
    lua = be.to_lua(data)
    assert "timingHours = 8," in lua and '"later"' in lua


def test_folder_rules(tmp_path):
    folder = addons(tmp_path)
    assert be.data_folder("", str(folder)) == folder / be.DATA_ADDON
    assert be.data_folder("", "") is None
    assert be.data_folder(str(tmp_path / "x"), str(folder)) == tmp_path / "x"
    assert be.check_folder(None)
    assert "own folder" in be.check_folder(folder / be.ADDON)
    assert "named" in be.check_folder(tmp_path / "Other")
    saved = tmp_path / "_forever_" / "WTF" / "Account" / "X" / "SavedVariables"
    saved.mkdir(parents=True)
    assert "not inside an AddOns folder" in be.check_folder(saved / be.DATA_ADDON)
    assert "does not exist" in be.check_folder(tmp_path / "x" / "Interface" / "AddOns"
                                               / be.DATA_ADDON)
    assert be.check_folder(folder / be.DATA_ADDON) == ""


def test_export_writes_only_its_files(tmp_path):
    db = make_db(tmp_path)
    folder = addons(tmp_path)
    (folder / be.ADDON).mkdir()
    (folder / be.ADDON / f"{be.ADDON}.toc").write_text("## Interface: 16002\n## Version: 1\n")
    target = folder / be.DATA_ADDON
    target.mkdir()
    (target / "keep.txt").write_text("mine")
    result = be.export(db.conn, "eu", target, now=1767225600)
    assert (result.markets, result.items) == (2, 3)
    assert sorted(p.name for p in target.iterdir()) == ["Data.lua", f"{be.DATA_ADDON}.toc",
                                                         "keep.txt"]
    toc = (target / f"{be.DATA_ADDON}.toc").read_text()
    assert "## Interface: 16002" in toc and toc.strip().endswith("Data.lua")
    lua = (target / "Data.lua").read_text()
    assert lua.startswith("-- Written by the Auction Forever desktop app")
    assert '["pve_horde"]' in lua
    # the addon's own SavedVariables are elsewhere and never written
    assert not list(tmp_path.rglob("PriceBrokerForever.lua"))


def test_export_after_download_records_status(tmp_path):
    db = make_db(tmp_path)
    folder = addons(tmp_path)
    (tmp_path / "prefs.json").write_text(json.dumps({"home_market": "pvp_horde"}))
    cfg = Config(region="eu", wow_addons_path=str(folder))
    result = be.export_after_download(db.conn, cfg, tmp_path, tmp_path)
    assert result is not None
    assert "2 market(s)" in result.text()
    assert 'homeMarket = "pvp_horde"' in (folder / be.DATA_ADDON / "Data.lua").read_text()
    assert be.load_status(tmp_path)["items"] == 3
    # turned off, or not set up: nothing happens
    assert be.export_after_download(db.conn, Config(broker_enabled=False,
                                                    wow_addons_path=str(folder)), None,
                                    tmp_path) is None
    assert be.export_after_download(db.conn, Config(), None, tmp_path) is None
    # a bad folder is remembered as an error, never raised
    bad = Config(wow_addons_path=str(folder), broker_data_path=str(folder / be.ADDON))
    assert be.export_after_download(db.conn, bad, None, tmp_path) is None
    assert "own folder" in be.status_text(be.load_status(tmp_path))


def test_lua_is_read_by_the_addon(tmp_path):
    """The exported file loads in Lua and the addon finds the prices in it."""
    lupa = pytest.importorskip("lupa")
    db = make_db(tmp_path)
    data = be.collect(db.conn, "eu", now=1767225600)
    lua = lupa.lua51.LuaRuntime(unpack_returned_tuples=True)
    lua.execute((ADDON_DIR.parent / "tests" / "broker_mock.lua").read_text())
    lua.execute(be.to_lua(data))
    ns = lua.table()
    for name in ("Core.lua", "Data.lua"):
        chunk = lua.eval("function(code, name) return assert(loadstring(code, name)) end")(
            (ADDON_DIR / name).read_text(), name)
        chunk("PriceBrokerForever", ns)
    lua.execute('Mock.FireEvent("ADDON_LOADED", "PriceBrokerForever")')
    assert ns.Data.Problem(ns.Data) is None
    entry = ns.Data.Entry(ns.Data, 2589, "", "pve_horde")
    assert (entry.p2, entry.p8, entry.p24, entry.p25, entry.grade, entry.minNow) == \
        (1200, 1000, 900, 800, "A", 950)
    link = "|Hitem:15000::::::::60::::1:12722:::|h[Ring]|h"
    assert ns.Data.EntryForLink(ns.Data, 15000, link, "pve_horde").p8 == 40000
    lua.globals().Mock.realm = "Firemaw"
    assert ns.Data.CurrentMarket(ns.Data)[0] == "pvp_horde"


def test_no_statistics_keeps_previous_prices(tmp_path):
    db = make_db(tmp_path)
    folder = addons(tmp_path) / be.DATA_ADDON
    be.export(db.conn, "eu", folder, now=1767225600)
    before = (folder / "Data.lua").read_text()
    db.conn.execute("DELETE FROM item_kpis")
    db.conn.commit()
    with pytest.raises(be.ExportError, match="no selling statistics yet"):
        be.export(db.conn, "eu", folder)
    assert (folder / "Data.lua").read_text() == before


def test_push_line_and_failed_try_keeps_last_push(tmp_path):
    assert be.push_line({}) == "Prices sent to the addon: never yet."
    result = be.ExportResult(tmp_path, 1, 1234, 1_000_000)
    be.save_status(tmp_path, result)
    be.save_status(tmp_path, None, "folder is read only")
    info = be.load_status(tmp_path)
    assert be.last_push(info) == 1_000_000 and info["error"]
    line = be.push_line(info, now=1_000_000 + 5 * 60 + 10)
    assert "(5 min ago)" in line and "1,234 item(s)" in line
    assert "Last try failed: folder is read only" in line
    assert be.ago_text(30) == "just now"
    assert be.ago_text(2 * 3600 + 300) == "2 h 05 min ago"
    assert be.ago_text(3 * 86400) == "3 days ago"


def test_buy_list_entries_carry_resale_and_when_added(tmp_path):
    db = make_db(tmp_path)
    c = db.conn
    c.execute("UPDATE item_kpis SET listed_units = 340 WHERE scope = 'pve_horde' AND"
              " item_id = 2589")
    c.execute("INSERT INTO my_shopping (region, market, item_id, suffix, max_price, units,"
              " resell, note, added_at) VALUES ('eu', 'pve_horde', 15000, 'of the Bear', 9000,"
              " 1, 31494, '', 1767000000)")
    c.commit()
    data = be.collect(db.conn, "eu", now=1767225600)
    assert "listed" in data["fields"]
    entry = dict(zip(data["fields"], data["markets"]["pve_horde"]["items"][2589]))
    assert entry["listed"] == 340 and entry["minNow"] == 950
    (row,) = [s for s in data["shopping"] if s["itemID"] == 15000]
    assert (row["source"], row["resell"], row["added"]) == ("list", 31494, 1767000000)
    assert "added = 1767000000" in be.to_lua(data)


def test_new_fields_and_journal(tmp_path):
    db = make_db(tmp_path)
    db.conn.execute("UPDATE item_kpis SET sell_floor = 850, rec_price = 990, rec_listing = 8,"
                    " rec_prob_2h = 0.41234, rec_prob_8h = 0.8, rec_prob_24h = 0.93,"
                    " rec_why = 'chance', followed_up = 0, my_listed_units = 3,"
                    " demand_24h_p50 = 41.27, reserve_price = 840"
                    " WHERE scope = 'pve_horde' AND item_id = 2589")
    db.conn.commit()
    data = be.collect(db.conn, "eu", now=1767225600)
    entry = dict(zip(data["fields"], data["markets"]["pve_horde"]["items"][2589]))
    assert entry["floor"] == 850 and entry["rec"] == 990 and entry["c2"] == 0.412
    assert entry["mine"] == 3 and entry["d24"] == 41.3 and entry["res"] == 840
    assert 'objective = "balanced",' in be.to_lua(data)
    # T3: the items you list are written to the journal, once per data time
    assert be.journal(db.conn, "eu", now=1767225600) == 1
    be.journal(db.conn, "eu", now=1767225600)
    rows = db.conn.execute("SELECT item_id, rec_price, rec_prob_8h FROM rec_journal").fetchall()
    assert rows == [(2589, 990, 0.8)]


def test_gold_ledger_settings_go_to_the_addon(monkeypatch):
    from auction_forever import goldledger
    monkeypatch.setattr(goldledger, "ADDON_MATCH_SECONDS", 15)
    data = {"formatVersion": 1, "generatedAt": 1, "region": "eu", "homeMarket": "pve_horde",
            "realms": {}, "suffixes": {}, "fields": [], "markets": {}, "shopping": [],
            "ledger": be.ledger_settings()}
    text = be.to_lua(data)
    assert "ledger = { keepDays = 400, matchSeconds = 15, maxRows = 60000 }," in text


def test_sell_queue_goes_to_the_addon_in_order_and_leaves_once_posted(tmp_path):
    from auction_forever import dbfiles, sellqueue
    from auction_forever.market import MarketData, WatchlistStore

    db = make_db(tmp_path)
    assert "my_sell_queue" in dbfiles.ADDON_TABLES
    store = WatchlistStore(tmp_path / "history.db")
    store.add_to_sell_queue("eu", "pve_horde", 2589, "", 40)
    store.add_to_sell_queue("eu", "pve_horde", 15000, "of the Bear")
    store.add_to_sell_queue("eu", "pvp_horde", 2589)
    store.add_to_sell_queue("eu", "pve_horde", 2589, "", 20)   # already queued: kept as it is
    md = MarketData(tmp_path / "history.db")
    queue = md.sell_queue("pve_horde")
    assert [(r["item_id"], r["units"]) for r in queue] == [(2589, 40), (15000, None)]
    assert md.in_sell_queue("pve_horde", 15000, "of the Bear")
    assert len(md.sell_queue()) == 3

    data = be.collect(db.conn, "eu", now=1767225600, budget=50_000_000)
    assert [(r["market"], r["itemID"]) for r in data["sellQueue"]] == [
        ("pve_horde", 2589), ("pve_horde", 15000), ("pvp_horde", 2589)]
    lua = be.to_lua(data)
    assert "sellQueue = {" in lua and "budget = 50000000," in lua

    # Price Broker posted the 40 Linen Cloth after it was queued: it leaves the queue
    added = queue[0]["added_at"]
    db.conn.execute("INSERT INTO my_posts (region, character, posted_at, item_id, suffix,"
                    " quantity, unit_price, market, imported_at) VALUES ('eu', 'Me', ?, 2589,"
                    " '', 40, 950, 'pve_horde', ?)", (added + 5, added + 5))
    db.conn.commit()
    data = be.collect(db.conn, "eu", now=1767225600)
    assert [(r["market"], r["itemID"]) for r in data["sellQueue"]] == [
        ("pve_horde", 15000), ("pvp_horde", 2589)]
    assert "budget" not in be.to_lua(data)
    assert len(sellqueue.entries(db.conn, "eu")) == 2
    store.remove_from_sell_queue("eu", "pve_horde", 15000, "of the Bear")
    store.clear_sell_queue("eu", "pvp_horde")
    assert md.sell_queue() == []


def test_sell_queue_is_read_by_the_addon(tmp_path):
    lupa = pytest.importorskip("lupa")
    from auction_forever import sellqueue
    db = make_db(tmp_path)
    sellqueue.add(db.conn, "eu", "pve_horde", 2589, "", 10, 990, now=1767225000)
    data = be.collect(db.conn, "eu", now=1767225600, budget=10_000)
    lua = lupa.lua51.LuaRuntime(unpack_returned_tuples=True)
    lua.execute(be.to_lua(data))
    q = lua.globals().PriceBrokerForever_AppData.sellQueue
    # a price stored by an earlier version is kept in the database, never sent
    # (report 45, PO decision 9): the addon decides it live
    assert (q[1].itemID, q[1].units, q[1].price, q[1].added) == (2589, 10, None, 1767225000)
    assert sellqueue.entries(db.conn, "eu")[0]["price"] == 990
    assert lua.globals().PriceBrokerForever_AppData.budget == 10_000


def test_flip_budget_comes_from_prefs(tmp_path):
    from auction_forever.settings import prefs_path
    assert be.flip_budget(None) == 0
    assert be.flip_budget(tmp_path) == 0
    prefs_path(tmp_path).write_text(json.dumps({"flip_budget": 5_000_000}))
    assert be.flip_budget(tmp_path) == 5_000_000
