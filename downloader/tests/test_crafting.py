from pathlib import Path

import pytest

from auction_forever import broker_export as be
from auction_forever import crafting, ownresults, tsm_data, tuning
from auction_forever.history import HistoryDB
from auction_forever.scan_reader import parse_saved_variables

# What Price Broker Forever writes (Crafting.lua), as WoW saves it.
BROKER_FILE = """
PriceBrokerForeverDB = {
  ["version"] = 1,
  ["recipes"] = {
    [2963] = { ["profession"] = "Tailoring", ["professionID"] = 197, ["name"] = "Bolt of Linen Cloth",
               ["category"] = "Materials", ["item"] = 2996, ["min"] = 1, ["max"] = 1,
               ["reagents"] = { { 2589, 2 } }, ["seenAt"] = 1767220000 },
    [2385] = { ["profession"] = "Tailoring", ["name"] = "Brown Linen Vest", ["item"] = 2568,
               ["min"] = 1, ["max"] = 1, ["reagents"] = { { 2996, 1 }, { 2320, 1 } } },
    [7418] = { ["profession"] = "Enchanting", ["name"] = "Enchant Bracer", ["min"] = 1,
               ["max"] = 1, ["reagents"] = { { 10940, 1 } } },
  },
  ["known"] = {
    ["Tester-Firemaw"] = { ["Tailoring"] = { ["rank"] = 50, ["maxRank"] = 75,
                                             ["scannedAt"] = 1767220000,
                                             ["recipes"] = { [2963] = true } } },
  },
  ["vendorPrices"] = { [2320] = { ["price"] = 10, ["stack"] = 1, ["at"] = 1767220000 } },
  ["items"] = {
    [2568] = { ["name"] = "Brown Linen Vest", ["quality"] = 2, ["level"] = 10, ["classID"] = 4,
               ["subclassID"] = 1, ["sellPrice"] = 15, ["bind"] = 2,
               ["equipLoc"] = "INVTYPE_CHEST" },
    [2996] = { ["name"] = "Bolt of Linen Cloth", ["quality"] = 1, ["level"] = 10,
               ["classID"] = 7, ["sellPrice"] = 40, ["bind"] = 0 },
    [2589] = { ["name"] = "Linen Cloth", ["quality"] = 1, ["level"] = 5, ["classID"] = 7,
               ["sellPrice"] = 13, ["bind"] = 0 },
    [2320] = { ["name"] = "Coarse Thread", ["quality"] = 1, ["level"] = 5, ["classID"] = 7,
               ["sellPrice"] = 2, ["bind"] = 0 },
  },
}
"""

DISENCHANT = '''
local Disenchant = LibTSMData:Init("Disenchant")
DATA.Vanilla = {
	["i:10940"] = { sourceInfo = {
		{class = Disenchant.ITEM_CLASSES.ARMOR, quality = 2, minItemLevel = 5, maxItemLevel = 15, matRate = 0.8, minAmount = 1, maxAmount = 2, amountOfMats = 9.0},
	} },
}
DATA.Forever = {
	-- Dust
	["i:10940"] = { -- Strange Dust
		minLevel = 1,
		sourceInfo = {
			{class = Disenchant.ITEM_CLASSES.ARMOR, quality = 2, minItemLevel = 5, maxItemLevel = 15, matRate = 0.800, minAmount = 1, maxAmount = 2, amountOfMats = 1.200},
			{class = Disenchant.ITEM_CLASSES.WEAPON, quality = 2, minItemLevel = 5, maxItemLevel = 15, matRate = 0.200, minAmount = 1, maxAmount = 2, amountOfMats = 0.300},
		},
	},
	["i:10938"] = { -- Lesser Magic Essence
		sourceInfo = {
			{class = Disenchant.ITEM_CLASSES.ARMOR, quality = 2, minItemLevel = 5, maxItemLevel = 15, matRate = 0.200, minAmount = 1, maxAmount = 2, amountOfMats = 0.300},
		},
	},
}
DATA.BCC = {}
'''
VENDOR = '''
VendorSell.Classic = {
	["i:2320"] = 99,
}
VendorSell.Retail = {
	["i:2320"] = 12, -- Coarse Thread
	["i:2678"] = 10, -- Mild Spices
}
'''
NOT_DE = '''
NonDisenchantable.All = {
	["i:38"] = true,
}
'''


def make_db(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    c = db.conn
    c.executemany("INSERT INTO houses (region, house_id, name, faction, server_type)"
                  " VALUES ('eu', ?, ?, ?, ?)", [(1, "Horde", "horde", "pve"),
                                                  (2, "Horde2", "horde", "pve"),
                                                  (3, "Horde", "horde", "pvp")])
    auctions = [  # house, id, item, unit price, quantity, ended
        (1, 1, 2589, 100, 5, None), (2, 2, 2589, 120, 10, None), (1, 3, 2589, 50, 50, 1),
        (3, 4, 2589, 10, 100, None),   # other market
        (1, 5, 2996, 400, 3, None), (1, 6, 2320, 30, 100, None),
        (1, 7, 10940, 200, 20, None),
    ]
    c.executemany("INSERT INTO auctions (region, house_id, auction_id, item_id, unit_price,"
                  " start_quantity, quantity, first_seen, last_seen, ended_at)"
                  " VALUES ('eu', ?, ?, ?, ?, ?, ?, 1, 1, ?)",
                  [(h, a, i, p, q, q, e) for h, a, i, p, q, e in auctions])
    kpis = [  # item, p8, p50, min_now, vel, grade
        (2996, 500, 450, 400, 3.0, "A"), (2568, 3000, 2800, 2500, 0.5, "B"),
        (10940, 250, 240, 200, 5.0, "A"), (2589, 110, 100, 100, 20.0, "A"),
    ]
    c.executemany("INSERT INTO item_kpis (region, scope, item_id, suffix, computed_at,"
                  " window_hours, price_8h_80, p50, min_price_now, velocity_per_hour, grade)"
                  " VALUES ('eu', 'pve_horde', ?, '', 1, 336, ?, ?, ?, ?, ?)", kpis)
    c.commit()
    db.close()
    db = HistoryDB(tmp_path / "history.db")
    crafting.import_game(db.conn, parse_saved_variables(BROKER_FILE)["PriceBrokerForeverDB"],
                         now=1767225600)
    return db


@pytest.fixture(autouse=True)
def defaults():
    tuning.apply({})
    yield
    tuning.apply({})


def tsm_folder(tmp_path):
    base = tmp_path / "AddOns" / "TradeSkillMaster" / "LibTSMData"
    (base / "Destroy").mkdir(parents=True)
    (base / "Item").mkdir(parents=True)
    (base / "Destroy" / "Disenchant.lua").write_text(DISENCHANT)
    (base / "Item" / "VendorSell.lua").write_text(VENDOR)
    (base / "Item" / "NonDisenchantable.lua").write_text(NOT_DE)
    return tmp_path / "AddOns"


def test_import_game(tmp_path):
    db = make_db(tmp_path)
    c = db.conn
    assert c.execute("SELECT COUNT(*) FROM recipes").fetchone()[0] == 3
    assert c.execute("SELECT item_id FROM recipes WHERE recipe_id = 7418").fetchone()[0] is None
    assert c.execute("SELECT item_id, quantity FROM recipe_reagents WHERE recipe_id = 2963"
                     ).fetchall() == [(2589, 2)]
    assert c.execute("SELECT character, recipe_id, skill FROM recipe_known").fetchall() == [
        ("Tester-Firemaw", 2963, 50)]
    assert crafting.vendor_prices(c) == {2320: 10}
    assert crafting.professions(c) == ["Enchanting", "Tailoring"]


def test_duplicate_recipes_removed(tmp_path):
    """A recipe read from the game (spell id) and from Battle.net (its own
    recipe id) is one recipe: only the game's copy stays."""
    db = make_db(tmp_path)
    c = db.conn
    # Battle.net copies of "Brown Linen Vest" and "Bolt of Linen Cloth" with other ids
    c.executemany("INSERT INTO recipes VALUES (?,?,?,?,?,?,?,?,'api',1)",
                  [(900, "Tailoring", 197, "Brown Linen Vest", "Armor", 2568, 1, 1),
                   (901, "Tailoring", 197, "Bolt of Linen Cloth", "Materials", 2996, 1, 1),
                   (902, "Tailoring", 197, "Linen Bag", "Bags", 4238, 1, 1)])
    c.executemany("INSERT INTO recipe_reagents VALUES (?,?,?)",
                  [(900, 2996, 1), (900, 2320, 1), (901, 2589, 2), (902, 2996, 3)])
    c.execute("INSERT INTO craft_queue VALUES ('eu', 'pve_horde', 900, 2, 1)")
    c.commit()
    # the app shows each recipe once even before the next import cleans the table
    p = crafting.load(c, "eu", "pve_horde")
    names = [r["name"] for r in crafting.analyze(p)]
    assert sorted(names) == ["Bolt of Linen Cloth", "Brown Linen Vest", "Enchant Bracer",
                             "Linen Bag"]
    assert p.known.get(2963) == ["Tester-Firemaw"]
    # the next import deletes the copies and moves the craft list entry
    crafting.import_game(c, parse_saved_variables(BROKER_FILE)["PriceBrokerForeverDB"],
                         now=1767225600)
    assert sorted(r for (r,) in c.execute("SELECT recipe_id FROM recipes")) == [
        902, 2385, 2963, 7418]
    assert c.execute("SELECT COUNT(*) FROM recipe_reagents WHERE recipe_id IN (900, 901)"
                     ).fetchone()[0] == 0
    assert c.execute("SELECT recipe_id, crafts FROM craft_queue").fetchall() == [(2385, 2)]


def test_duplicate_map_keeps_ranks():
    """Two game recipes with one name but other reagents (ranks) both stay;
    the copy a character knows is the one kept."""
    recipes = [{"recipe_id": 1, "profession": "Alchemy", "name": "Elixir", "item_id": 5,
                "origin": "game"},
               {"recipe_id": 2, "profession": "Alchemy", "name": "Elixir", "item_id": 5,
                "origin": "game"},
               {"recipe_id": 3, "profession": "alchemy", "name": "elixir ", "item_id": 5,
                "origin": "api"}]
    reagents = {1: [(10, 1)], 2: [(11, 1)], 3: [(10, 1)]}
    assert crafting.duplicate_map(recipes, reagents, {2: ["A"]}) == {3: 2}
    reagents[2] = [(10, 1)]
    assert crafting.duplicate_map(recipes, reagents, {2: ["A"]}) == {1: 2, 3: 2}


def test_tsm_tables(tmp_path):
    db = make_db(tmp_path)
    addons = tsm_folder(tmp_path)
    line = tsm_data.refresh(db.conn, str(addons))
    assert "3 disenchanting rules" in line
    assert tsm_data.refresh(db.conn, str(addons)) == ""  # unchanged files: not read again
    rules = sorted(crafting.disenchant_rules(db.conn))
    assert (10940, 4, 2, 5, 15, 1.2) in rules and (10940, 2, 2, 5, 15, 0.3) in rules
    assert all(r[5] != 9.0 for r in rules)  # the Vanilla table is not used
    # game prices win over TSM's
    assert crafting.vendor_prices(db.conn) == {2320: 10, 2678: 10}
    assert crafting.not_disenchantable(db.conn) == {38}
    assert "3 disenchanting rules" in tsm_data.status_text(db.conn)


def test_tsm_missing(tmp_path):
    db = make_db(tmp_path)
    assert tsm_data.refresh(db.conn, str(tmp_path / "nothing")) == ""
    assert "not found" in tsm_data.status_text(db.conn)


def test_walk():
    w = crafting.walk([(100, 5), (120, 10)], 8)
    assert (w.units, w.cost, w.last, w.short) == (8, 860, 120, 0)
    w = crafting.walk([(100, 5)], 8)
    assert (w.units, w.short) == (5, 3)


def test_analyze(tmp_path):
    db = make_db(tmp_path)
    tsm_data.refresh(db.conn, str(tsm_folder(tmp_path)))
    p = crafting.load(db.conn, "eu", "pve_horde")
    # the book of the market: both pve horde houses, open auctions only
    assert p.books[2589] == [(100, 5), (120, 10)]
    rows = {r["recipe_id"]: r for r in crafting.analyze(p)}
    assert 7418 in rows and rows[7418]["best_use"] == "no item"
    bolt = rows[2963]
    assert bolt["cost"] == 200                        # 2 x 100
    assert bolt["ah"] == pytest.approx(500 * 0.95 - 0.2 * 4)  # cut, expected deposit loss
    assert bolt["vendor"] == 40
    assert bolt["disenchant"] is None                 # trade goods
    assert bolt["profit"] == pytest.approx(474.2 - 200)
    assert bolt["known"] and bolt["known_by"] == "Tester"
    assert bolt["known_tip"] == "Known by:\n  Tester (Firemaw), Tailoring 50/75"
    assert crafting.characters(list(rows.values())) == ["Tester-Firemaw"]
    vest = rows[2385]
    # Bolt from the book (400), thread from the vendor (10 < 30)
    assert vest["cost"] == 410
    assert vest["vendor_reagents"] == 1
    assert vest["ah"] == pytest.approx(3000 * 0.95 - 0.2 * 1.5)
    # disenchanting: 1.2 Strange Dust x 250 x 0.95 (the essence has no price)
    assert vest["disenchant"] == pytest.approx(1.2 * 250 * 0.95)
    assert vest["best_use"] == "auction house"
    assert not vest["known"] and vest["known_chars"] == []
    assert vest["known_tip"].startswith("None of your characters")


def test_settings_change_the_analysis(tmp_path):
    db = make_db(tmp_path)
    tsm_data.refresh(db.conn, str(tsm_folder(tmp_path)))
    tuning.apply({"craft_use_vendor": False, "craft_sell_hours": 30})
    p = crafting.load(db.conn, "eu", "pve_horde")
    vest = next(r for r in crafting.analyze(p) if r["recipe_id"] == 2385)
    assert vest["cost"] == 430                       # thread from the auction house
    assert vest["ah"] == pytest.approx(2800 * 0.95 - 0.2 * 4.5)  # no 24 h price: P50
    assert vest["price_how"] == "usual sale price"


def test_bind_on_pickup_has_no_ah_value(tmp_path):
    db = make_db(tmp_path)
    db.conn.execute("UPDATE game_items SET bind_type = 1 WHERE item_id = 2568")
    db.conn.commit()
    p = crafting.load(db.conn, "eu", "pve_horde")
    vest = next(r for r in crafting.analyze(p) if r["recipe_id"] == 2385)
    assert vest["ah"] is None and vest["bop"]
    assert vest["best_use"] == "vendor"


def test_materials_walk_the_book(tmp_path):
    db = make_db(tmp_path)
    p = crafting.load(db.conn, "eu", "pve_horde")
    mats = crafting.materials(p, 2963, 4)   # 8 linen: 5 at 100, 3 at 120
    assert mats[0]["need"] == 8 and mats[0]["cost"] == 860 and mats[0]["ah_last"] == 120
    mats = crafting.materials(p, 2963, 10)  # 20 linen, only 15 listed
    assert mats[0]["short"] == 5
    assert mats[0]["cost"] == 500 + 1200 + 5 * 110  # the missing ones at the 8 h price


def test_craft_list_to_broker_buy(tmp_path):
    db = make_db(tmp_path)
    c = db.conn
    crafting.set_queue(c, "eu", "pve_horde", 2963, 4, now=1767225000)
    crafting.set_queue(c, "eu", "pve_horde", 2385, 2, now=1767225100)
    c.execute("INSERT INTO my_inventory (region, character, item_id, suffix, location, count,"
              " updated_at) VALUES ('eu', 'Tester', 2589, '', 'bags', 3, 1)")
    c.commit()
    mats = {m["item_id"]: m for m in crafting.list_materials(c, "eu", "pve_horde")}
    linen = mats[2589]
    assert (linen["total"], linen["held"], linen["to_buy"]) == (8, 3, 5)
    assert linen["max_price"] == 105                 # last unit 100 + 5 %
    assert mats[2320]["source"] == "vendor" and mats[2320]["max_price"] is None
    entries, vendor = crafting.shopping_entries(c, "eu")
    by_item = {e["itemID"]: e for e in entries}
    assert by_item[2589]["units"] == 5 and by_item[2589]["source"] == "craft"
    assert by_item[2589]["since"] == 1767225100
    assert by_item[2996]["units"] == 2
    assert vendor == [{"market": "pve_horde", "itemID": 2320, "name": "Coarse Thread",
                       "units": 2, "price": 10}]
    data = be.collect(c, "eu", now=1767225600)
    assert any(s["source"] == "craft" and s["itemID"] == 2589 for s in data["shopping"])
    lua = be.to_lua(data)
    assert 'source = "craft", since = 1767225100' in lua
    assert "craftVendor = {" in lua and "itemID = 2320, units = 2" in lua
    craft = {e["recipeID"]: e for e in crafting.craft_entries(c, "eu")}
    assert craft[2963]["crafts"] == 4 and craft[2963]["profession"] == "Tailoring"
    assert craft[2963]["itemID"] == 2996 and craft[2963]["market"] == "pve_horde"
    assert [e["recipeID"] for e in data["craftList"]] == sorted(craft, key=lambda r: (
        craft[r]["profession"], craft[r]["name"]))
    assert ('{ market = "pve_horde", recipeID = 2963, crafts = 4, itemID = 2996,'
            ' name = "Bolt of Linen Cloth", profession = "Tailoring" }') in lua
    assert lua.index("craftList = {") > lua.index("craftVendor = {")
    assert crafting.craft_entries(c, "us") == []
    crafting.set_queue(c, "eu", "pve_horde", 2963, 0)
    assert [q["recipe_id"] for q in crafting.queue(c, "eu")] == [2385]


def test_ownresults_imports_recipes(tmp_path):
    db = make_db(tmp_path)
    db.close()
    saved = tmp_path / "SavedVariables"
    saved.mkdir()
    text = BROKER_FILE.replace('["name"] = "Bolt of Linen Cloth"', '["name"] = "Bolt"', 1)
    (saved / "PriceBrokerForever.lua").write_text(text)
    ownresults.check("", str(saved), tmp_path / "history.db", "eu")
    db = HistoryDB(tmp_path / "history.db")
    assert db.conn.execute("SELECT name FROM recipes WHERE recipe_id = 2963").fetchone()[0] \
        == "Bolt"


def test_crafting_lua_matches_the_importer():
    """The fields Crafting.lua writes are the ones import_game reads."""
    lua = (Path(__file__).resolve().parents[2] / "addon" / "PriceBrokerForever"
           / "Crafting.lua").read_text()
    for name in ("profession", "professionID", "category", "reagents", "seenAt", "sellPrice",
                 "classID", "subclassID", "equipLoc", "maxRank", "scannedAt"):
        assert name in lua


class FakeClient:
    """Answers the Profession API paths from a dict (404 for the rest)."""

    def __init__(self, docs):
        self.docs = docs
        self.calls = []

    def get(self, path, namespace=None, optional=False, **_kw):
        from auction_forever.api import ApiError

        self.calls.append((path, namespace, optional))
        if path not in self.docs:
            raise ApiError(f"HTTP 404 for {path}", 404)
        return self.docs[path], {}


API_DOCS = {
    "/data/wow/profession/index": {"professions": [{"id": 197, "name": "Tailoring"},
                                                   {"id": 999, "name": "Empty"}]},
    "/data/wow/profession/197": {"skill_tiers": [{"id": 2540, "name": "Tailoring"}]},
    "/data/wow/profession/999": {"skill_tiers": []},
    "/data/wow/profession/197/skill-tier/2540": {"categories": [
        {"name": "Materials", "recipes": [{"id": 2963}, {"id": 5000}]},
        {"name": "Armor", "recipes": [{"id": 5001}]}]},
    "/data/wow/recipe/5000": {
        "id": 5000, "name": "Bolt of Woolen Cloth",
        "crafted_item": {"id": 2997, "name": "Bolt of Woolen Cloth"},
        "crafted_quantity": {"value": 1},
        "reagents": [{"reagent": {"id": 2592, "name": "Wool Cloth"}, "quantity": 3}]},
    # 5001 is missing: counted as failed
}


def test_recipes_from_battle_net(tmp_path):
    from auction_forever import crafting_api

    db = make_db(tmp_path)
    client = FakeClient(API_DOCS)
    res = crafting_api.fetch(client, db.conn, "eu")
    assert all(ns == "static-forever-eu" and opt for _p, ns, opt in client.calls)
    assert (res.professions, res.recipes, res.new, res.skipped_game, res.failed) == \
        (1, 1, 1, 1, 1)
    assert "/data/wow/recipe/2963" not in [c[0] for c in client.calls]  # seen in the game
    c = db.conn
    assert c.execute("SELECT profession, category, item_id, source FROM recipes WHERE"
                     " recipe_id = 5000").fetchone() == ("Tailoring", "Materials", 2997, "api")
    assert c.execute("SELECT item_id, quantity FROM recipe_reagents WHERE recipe_id = 5000"
                     ).fetchall() == [(2592, 3)]
    assert c.execute("SELECT name FROM game_items WHERE item_id = 2592").fetchone()[0] == \
        "Wool Cloth"
    assert c.execute("SELECT source FROM recipes WHERE recipe_id = 2963").fetchone()[0] == "game"
    assert "1 read from 1 professions" in res.text()


def test_recipes_from_battle_net_not_offered(tmp_path):
    from auction_forever import crafting_api

    db = make_db(tmp_path)
    res = crafting_api.fetch(FakeClient({}), db.conn, "eu")
    assert not res.supported
    assert "does not offer" in res.text()


def test_parse_recipe_quantity_range():
    from auction_forever import crafting_api

    r = crafting_api.parse_recipe({"id": 1, "name": {"en_US": "X"},
                                   "horde_crafted_item": {"id": 7},
                                   "crafted_quantity": {"minimum": 2, "maximum": 4}})
    assert (r["name"], r["item"], r["min"], r["max"]) == ("X", 7, 2, 4)


def test_deposit_and_profit_filter(tmp_path):
    from auction_forever import sellmodel

    db = make_db(tmp_path)
    p = crafting.load(db.conn, "eu", "pve_horde")
    vest = next(r for r in crafting.analyze(p) if r["recipe_id"] == 2385)
    # no post of yours: deposit = 15 % of the vendor price (15) per 12 h, 8 h listing
    dep = 15 * 0.15 * sellmodel.listing_hours(8) / 12
    assert vest["deposit"] == pytest.approx(dep)
    assert vest["ah"] == pytest.approx(3000 - 3000 * 0.05 - (1 - sellmodel.TARGET) * dep)
    # deposits you really paid win
    db.conn.execute("INSERT INTO my_posts (region, character, posted_at, item_id, quantity,"
                    " unit_price, duration_h, deposit, imported_at) VALUES"
                    " ('eu', 'T', 1, 2568, 2, 3000, 8, 160, 1)")
    db.conn.commit()
    p = crafting.load(db.conn, "eu", "pve_horde")
    vest = next(r for r in crafting.analyze(p) if r["recipe_id"] == 2385)
    assert vest["deposit"] == pytest.approx(80) and vest["deposit_how"] == "your posts"
    row = {"profit": 500, "margin": 0.05}
    tuning.apply({"craft_min_profit": 400, "craft_min_margin": 0.10})
    assert crafting.passes(row, "gold") and not crafting.passes(row, "pct")
    assert crafting.passes(row, "")
    assert not crafting.passes({"profit": -1, "margin": -0.1}, "gold")
    assert not crafting.passes({"profit": None, "margin": None}, "pct")


def test_buy_list_names_fall_back_to_wowhead_and_game(tmp_path):
    db = make_db(tmp_path)
    c = db.conn
    c.execute("INSERT INTO wowhead_names VALUES (867, 'Gloom Reaper', 1)")
    c.execute("INSERT OR REPLACE INTO game_items (item_id, name, seen_at) VALUES (868, 'Ritual', 1)")
    c.commit()
    names = be.item_names(c)
    assert names[867] == "Gloom Reaper" and names[868] == "Ritual"
    assert names[2589] == "Linen Cloth"   # Blizzard's name wins when there is one


def test_output_book_competition(tmp_path):
    db = make_db(tmp_path)
    p = crafting.load(db.conn, "eu", "pve_horde")
    rows = {r["recipe_id"]: r for r in crafting.analyze(p)}
    bolt = rows[2963]
    # Bolt of Linen Cloth: 3 units listed at 400, price used 500
    assert bolt["lowest_now"] == 400 and bolt["competing"] == 3
    assert bolt["sell_days"] == pytest.approx((3 + 1) / (3.0 * 24))
    with_book = crafting.batch_value(p, bolt, 10)
    tuning.apply({"craft_output_book": False})
    without = crafting.batch_value(p, bolt, 10)
    assert with_book <= without
    assert crafting.sell_days(None, 5, None) is None


def test_craft_buyers(tmp_path):
    db = make_db(tmp_path)
    c = db.conn
    c.execute("INSERT INTO my_inventory (region, character, item_id, suffix, location, count,"
              " updated_at) VALUES ('eu', 'Alt-Firemaw', 2589, '', 'bags', 3, 1)")
    c.commit()
    assert crafting.my_characters(c, "eu") == ["Alt-Firemaw", "Tester-Firemaw"]
    crafting.set_queue(c, "eu", "pve_horde", 2963, 4, now=1767225000)
    entries, _vendor = crafting.shopping_entries(c, "eu")
    assert entries and all(e["chars"] == [] for e in entries)
    assert "chars =" not in be.to_lua(be.collect(c, "eu", now=1767225600))
    crafting.set_buyers(c, "eu", ["Tester-Firemaw"])
    assert crafting.buyers(c, "eu") == ["Tester-Firemaw"]
    entries, _vendor = crafting.shopping_entries(c, "eu")
    assert all(e["chars"] == ["Tester-Firemaw"] for e in entries)
    assert 'chars = {"Tester-Firemaw"}' in be.to_lua(be.collect(c, "eu", now=1767225600))
    crafting.set_buyers(c, "eu", [])
    assert crafting.buyers(c, "eu") == []


def test_how_to_learn_unknown_recipes(tmp_path):
    db = make_db(tmp_path)
    c = db.conn
    crafting.import_game(c, {"trainerRecipes": {"Tailoring": {
        "Bolt of Linen Cloth": {"cost": 50, "skill": 1, "at": 1767225600, "npc": "Trainer"}}}},
        now=1767225600)
    # recipe items seen at the auction house (Blizzard names): one listed now
    c.executemany("INSERT INTO items (item_id, name, quality, fetched_at) VALUES (?, ?, 'COMMON', 1)",
                  [(5000, "Pattern: Brown Linen Vest"), (5001, "Pattern: Brown Linen Vest"),
                   (5002, "Plans: Brown Linen Vest")])   # Plans = Blacksmithing: no match
    c.execute("INSERT INTO auctions (region, house_id, auction_id, item_id, unit_price,"
              " start_quantity, quantity, first_seen, last_seen) VALUES ('eu', 1, 99, 5000,"
              " 700, 2, 2, 1, 1)")
    c.commit()
    assert crafting.recipe_items(c)[("tailoring", "brown linen vest")] == [5000, 5001]
    p = crafting.load(c, "eu", "pve_horde")
    rows = {r["recipe_id"]: r for r in crafting.analyze(p)}
    bolt, vest, enchant = rows[2963], rows[2385], rows[7418]
    assert bolt["learn_kind"] == "trainer" and bolt["learn_cost"] == 50
    assert bolt["learn_from"] == "Trainer (skill 1)"
    assert bolt["payback"] is None                    # known: nothing to learn
    assert vest["learn_kind"] == "ah" and vest["learn_from"] == "Recipe on the AH now"
    assert (vest["learn_item"], vest["learn_cost"], vest["learn_listed"]) == (5000, 700, 2)
    assert vest["payback"] == -(-700 // vest["profit"])
    assert enchant["learn_kind"] == "trainer" and enchant["learn_from"].startswith(
        "Trainer (likely")
    tuning.apply({"craft_trainer_if_no_item": False})
    p = crafting.load(c, "eu", "pve_horde")
    enchant = next(r for r in crafting.analyze(p) if r["recipe_id"] == 7418)
    assert enchant["learn_kind"] == "unknown" and enchant["learn_from"] == "Unknown source"
    tuning.apply({})
    # a soulbound formula (bind on pickup, known from the game or Battle.net)
    c.execute("INSERT INTO game_items (item_id, name, bind_type, seen_at) VALUES"
              " (6000, 'Formula: Enchant Bracer', 1, 1)")
    # the vest pattern not listed now: still sold on the AH
    c.execute("UPDATE auctions SET ended_at = 2 WHERE auction_id = 99")
    c.commit()
    p = crafting.load(c, "eu", "pve_horde")
    rows = {r["recipe_id"]: r for r in crafting.analyze(p)}
    assert rows[7418]["learn_kind"] == "bop" and rows[7418]["learn_item"] == 6000
    assert rows[2385]["learn_kind"] == "ah" and rows[2385]["learn_cost"] is None
    assert rows[2385]["learn_listed"] == 0
    c.execute("UPDATE game_items SET bind_type = NULL WHERE item_id = 6000")
    c.commit()
    p = crafting.load(c, "eu", "pve_horde")
    enchant = next(r for r in crafting.analyze(p) if r["recipe_id"] == 7418)
    assert enchant["learn_kind"] == "unknown" and "binding not known" in enchant["learn_from"]
    assert crafting.status(c)["trainer"] == 1


def test_recipe_item_binding_from_battle_net(tmp_path):
    from auction_forever import crafting_api

    db = make_db(tmp_path)
    c = db.conn
    c.execute("INSERT INTO wowhead_names (item_id, name, imported_at) VALUES"
              " (6000, 'Formula: Enchant Bracer', 1)")
    c.execute("INSERT INTO items (item_id, name, quality, fetched_at) VALUES"
              " (5000, 'Pattern: Brown Linen Vest', 'COMMON', 1)")   # seen on the AH
    c.commit()
    docs = dict(API_DOCS)
    docs["/data/wow/search/item?item_class.id=9&orderby=id&_pageSize=1000&_page=1"] = {
        "pageCount": 1, "results": [{"data": {"id": 6100, "name": {"en_US": "Recipe: Thing"},
                                              "item_class": {"id": 9},
                                              "item_subclass": {"id": 5}}}]}
    docs["/data/wow/item/6000"] = {"id": 6000, "name": "Formula: Enchant Bracer",
                                   "item_class": {"id": 9}, "item_subclass": {"id": 8},
                                   "preview_item": {"binding": {"type": "ON_ACQUIRE"}}}
    docs["/data/wow/item/6100"] = {"id": 6100, "name": "Recipe: Thing"}
    res = crafting_api.fetch(FakeClient(docs), c, "eu")
    assert res.recipe_items == 2
    assert c.execute("SELECT bind_type, item_class FROM game_items WHERE item_id = 6000"
                     ).fetchone() == (1, 9)
    assert c.execute("SELECT name, bind_type FROM game_items WHERE item_id = 6100"
                     ).fetchone() == ("Recipe: Thing", 0)
    assert "Binding of 2 recipe items read" in res.text()
    assert crafting_api.parse_item({"id": 1})["bind"] == 0


def test_craft_floor_today_costs(tmp_path):
    from auction_forever import craftfloor
    db = make_db(tmp_path)
    p = crafting.load(db.conn, "eu", "pve_horde")
    items, mats = craftfloor.unit_costs(p)
    # only the recipe a character knows: bolt = 2 linen at 100 (the book)
    assert items == {2996: 200}
    assert mats == {2589: 100}
    data = craftfloor.collect(db.conn, "eu", "pve_horde")
    assert data["settings"]["cut"] == pytest.approx(0.05)
    assert data["settings"]["enabled"] and data["settings"]["wait"]
    assert data["markets"]["pve_horde"]["items"] == {2996: 200}
    lua = "\n".join(craftfloor.to_lua(data))
    assert '["pve_horde"] = {' in lua
    assert "items = { [2996] = 200 }," in lua
    assert "mats = { [2589] = 100 }," in lua
    assert "recordDays = 30" in lua and "margin = 0.0" in lua and "deposit = true" in lua


def test_craft_floor_settings_reach_the_export(tmp_path):
    from auction_forever import craftfloor
    db = make_db(tmp_path)
    tuning.apply({"craft_floor_margin": 0.1, "craft_floor_wait": False,
                  "craft_floor_days": 14})
    s = craftfloor.collect(db.conn, "eu", "pve_horde")["settings"]
    assert s["margin"] == pytest.approx(0.1) and s["wait"] is False and s["recordDays"] == 14
    tuning.apply({"craft_floor": False})
    data = craftfloor.collect(db.conn, "eu", "pve_horde")
    assert data["settings"]["enabled"] is False and data["markets"] == {}


def test_craft_floor_in_broker_export(tmp_path):
    db = make_db(tmp_path)
    data = be.collect(db.conn, "eu")
    assert data["craftFloor"]["markets"]["pve_horde"]["items"] == {2996: 200}
    assert "craftFloor = {" in be.to_lua(data)
