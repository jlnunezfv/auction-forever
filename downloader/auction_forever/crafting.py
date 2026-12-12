"""Crafting: which recipes pay at the current auction house prices.

Where the data comes from:
* recipes, reagents, who knows each recipe, vendor prices seen at vendors and
  item details: the Price Broker Forever addon records them in the game
  (Crafting.lua) and the app imports them with the rest of its file
  (import_game, called by ownresults.check);
* disenchanting tables and a list of vendor prices: your own TradeSkillMaster
  install, read at run time (tsm_data.py); nothing of TSM is shipped;
* prices: the order book of the latest download (open auctions of every
  auction house of the market) and the selling statistics (item_kpis).

For each recipe (section "Crafting" of Formulas & methodology):
  cost        = sum over reagents of the cheapest way to get them: the vendor
                price when a vendor sells it (and it is cheaper), else the
                cheapest units of the order book (walked unit by unit for the
                quantity needed);
  AH          = units made x the app's price that sells within SELL_HOURS
                with the target chance (P50 of sales, then the lowest price
                now when there is none) x (1 - auction house cut);
  vendor      = units made x what a vendor pays;
  disenchant  = sum over materials of (average units an item of its class,
                quality and item level gives) x the material's AH value
                (same price and cut);
  best        = the highest of the three (AH only when the item can be sold
                there: not bind on pickup);
  profit      = best - cost, margin = profit / cost;
  competing   = units of the item listed now at or below the AH price (they
                sell first), sell_days = (competing + units) / sales a day.

Price risk (section 20, matrisk.py): every reagent and crafted item also
gets its usual price and volatility from the daily prices of the last days;
expected_cost, chance (of a profit), profit_conf (profit reached with the
confidence of the settings), vs_usual and buy_timing come from them.

Every number is per craft in the table; materials() walks the book for any
number of crafts, and the craft list (craft_queue) turns into the buy list
of the Broker Buy tab (shopping_entries).
"""

from __future__ import annotations

import logging
import math
import sqlite3
import time
from dataclasses import dataclass, field

from . import markets, matrisk

log = logging.getLogger(__name__)

# -- settings (tuning.py, group "craft") --------------------------------------------------
SELL_HOURS = 8          # value crafted items at the price that sells within 2, 8 or 24 h
BUY_SLACK = 0.05        # buy list limit = price of the last unit needed x (1 + this)
USE_VENDOR = True       # buy reagents from a vendor when it is cheaper
SUBTRACT_HELD = True    # craft list: buy only what your characters do not hold
MIN_PROFIT = 0          # profit filter "gold": profit per craft at least this (copper)
MIN_MARGIN = 0.10       # profit filter "%": profit / material cost at least this
DEPOSIT_RATE = 0.15     # deposit when your posts do not tell it: share of the vendor
                        # sell price per unit and 12 hours of listing
COUNT_DISENCHANT = True  # include the disenchanting value in "best use"
# quant review 10
HELD_AT_SELL_VALUE = True  # reagents you hold cost what they would sell for (after the cut)
BATCH = True             # find the best number of crafts (each next craft sells for less)
BATCH_MAX = 20           # most crafts tried
OUTPUT_BOOK = True       # value crafted items behind the units listed now at or below your price
TRAINER_IF_NO_ITEM = True  # an unknown recipe with no recipe item counts as taught by trainers

# Recipe items name what they teach after a prefix: "Pattern: Brown Linen Vest".
RECIPE_PREFIXES = {
    "recipe": ("Alchemy", "Cooking"), "pattern": ("Tailoring", "Leatherworking"),
    "plans": ("Blacksmithing",), "formula": ("Enchanting",), "schematic": ("Engineering",),
    "design": ("Jewelcrafting",), "manual": ("First Aid",), "technique": ("Inscription",),
}

QUALITY_NUMBERS = {"POOR": 0, "COMMON": 1, "UNCOMMON": 2, "RARE": 3, "EPIC": 4,
                   "LEGENDARY": 5, "ARTIFACT": 6, "HEIRLOOM": 7}
NOT_DISENCHANTABLE_SLOTS = {"INVTYPE_BODY", "INVTYPE_TABARD"}
BIND_ON_PICKUP = 1


# -- import from the Price Broker Forever file --------------------------------------------
def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _list(v) -> list:
    if isinstance(v, list):
        return v
    if isinstance(v, dict):
        return [v[k] for k in sorted(k for k in v if isinstance(k, int))]
    return []


def import_game(conn: sqlite3.Connection, db: dict, now: float | None = None) -> int:
    """Stores the recipes, learned recipes, vendor prices and item details of
    a PriceBrokerForeverDB table. Returns the number of recipes in it."""
    now = int(now or time.time())
    recipes = db.get("recipes") if isinstance(db.get("recipes"), dict) else {}
    rrows, reagents, ids = [], [], []
    for rid, r in recipes.items():
        if not isinstance(rid, int) or not isinstance(r, dict) or not r.get("profession"):
            continue
        item = _num(r.get("item"))
        rrows.append((rid, str(r["profession"]), _num(r.get("professionID")), r.get("name"),
                      r.get("category"), int(item) if item else None,
                      int(_num(r.get("min")) or 1), int(_num(r.get("max")) or _num(r.get("min"))
                                                        or 1),
                      "game", int(_num(r.get("seenAt")) or now)))
        ids.append(rid)
        for pair in _list(r.get("reagents")):
            pair = _list(pair)
            if len(pair) >= 2 and _num(pair[0]) and _num(pair[1]):
                reagents.append((rid, int(pair[0]), int(pair[1])))
    known = []
    for char, profs in (db.get("known") or {}).items() if isinstance(db.get("known"), dict) \
            else []:
        if not isinstance(profs, dict):
            continue
        for prof, info in profs.items():
            if not isinstance(info, dict):
                continue
            learned = info.get("recipes") if isinstance(info.get("recipes"), dict) else {}
            for rid, yes in learned.items():
                if isinstance(rid, int) and yes:
                    known.append((str(char), str(prof), rid, _num(info.get("rank")),
                                  _num(info.get("maxRank")),
                                  int(_num(info.get("scannedAt")) or now)))
    vendor = []
    for item, v in (db.get("vendorPrices") or {}).items() if isinstance(
            db.get("vendorPrices"), dict) else []:
        if isinstance(item, int) and isinstance(v, dict) and _num(v.get("price")):
            vendor.append((item, float(v["price"]), int(_num(v.get("at")) or now)))
    items = []
    for item, v in (db.get("items") or {}).items() if isinstance(db.get("items"), dict) else []:
        if isinstance(item, int) and isinstance(v, dict):
            items.append((item, v.get("name"), _num(v.get("quality")), _num(v.get("level")),
                          _num(v.get("classID")), _num(v.get("subclassID")),
                          _num(v.get("sellPrice")), _num(v.get("bind")), v.get("equipLoc"),
                          int(_num(v.get("at")) or now)))
    trainer = []
    for prof, by_name in (db.get("trainerRecipes") or {}).items() if isinstance(
            db.get("trainerRecipes"), dict) else []:
        if not isinstance(by_name, dict):
            continue
        for name, v in by_name.items():
            if isinstance(name, str) and isinstance(v, dict):
                trainer.append((str(prof), name, _num(v.get("cost")), _num(v.get("skill")),
                                v.get("npc"), int(_num(v.get("at")) or now)))
    if not (rrows or vendor or items or trainer):
        return 0
    from .history import addon_tx
    with addon_tx(conn):  # addon.db only
        conn.executemany("INSERT OR REPLACE INTO recipes VALUES (?,?,?,?,?,?,?,?,?,?)", rrows)
        if ids:
            marks = ",".join("?" * len(ids))
            conn.execute(f"DELETE FROM recipe_reagents WHERE recipe_id IN ({marks})", ids)
        conn.executemany("INSERT OR REPLACE INTO recipe_reagents VALUES (?,?,?)", reagents)
        chars = {k[0] for k in known}
        for char in chars:  # the file holds each character's whole list
            profs = {k[1] for k in known if k[0] == char}
            for prof in profs:
                conn.execute("DELETE FROM recipe_known WHERE character = ? AND profession = ?",
                             (char, prof))
        conn.executemany("INSERT OR REPLACE INTO recipe_known VALUES (?,?,?,?,?,?)", known)
        conn.executemany("INSERT OR REPLACE INTO vendor_prices VALUES (?, 'game', ?, ?)", vendor)
        conn.executemany("INSERT OR REPLACE INTO game_items VALUES (?,?,?,?,?,?,?,?,?,?)", items)
        conn.executemany("INSERT OR REPLACE INTO recipe_trainer VALUES (?,?,?,?,?,?)", trainer)
        remove_duplicates(conn)
    return len(rrows)


# -- duplicate recipes --------------------------------------------------------------------
def _same_key(profession, name, item) -> tuple:
    return (*_key(profession, name), item)


def duplicate_map(recipes: list[dict], reagents: dict, known: dict) -> dict[int, int]:
    """Copies of one recipe: {copy recipe_id: kept recipe_id}.

    The game names a recipe by its spell id and Battle.net by its own recipe id,
    so a recipe read both ways is stored twice. Recipes with the same profession,
    name and crafted item are one recipe; the kept copy is the one a character
    knows, else the one seen in the game, else the lowest id. Two copies from the
    game are only merged when their reagents are the same too (ranks of a recipe
    can share a name)."""
    groups: dict[tuple, list[dict]] = {}
    for r in recipes:
        if r.get("name"):
            groups.setdefault(_same_key(r.get("profession"), r["name"], r.get("item_id")),
                              []).append(r)
    out: dict[int, int] = {}
    for rows in groups.values():
        if len(rows) < 2:
            continue
        rows = sorted(rows, key=lambda r: (not known.get(r["recipe_id"]),
                                           r.get("origin") != "game", r["recipe_id"]))
        keep = rows[0]
        mats = sorted(reagents.get(keep["recipe_id"], []))
        for r in rows[1:]:
            if (r.get("origin") != "game" or keep.get("origin") != "game"
                    or sorted(reagents.get(r["recipe_id"], [])) == mats):
                out[r["recipe_id"]] = keep["recipe_id"]
    return out


def _recipe_rows(conn: sqlite3.Connection) -> tuple[list[dict], dict, dict]:
    recipes = [dict(zip(("recipe_id", "profession", "name", "item_id", "origin"), r))
               for r in conn.execute("SELECT recipe_id, profession, name, item_id, source"
                                     " FROM recipes")]
    reagents: dict[int, list] = {}
    for rid, item, qty in conn.execute("SELECT recipe_id, item_id, quantity FROM"
                                       " recipe_reagents"):
        reagents.setdefault(rid, []).append((item, qty))
    known: dict[int, bool] = {rid: True for (rid,) in conn.execute(
        "SELECT DISTINCT recipe_id FROM recipe_known")}
    return recipes, reagents, known


def remove_duplicates(conn: sqlite3.Connection) -> int:
    """Deletes the extra copies of each recipe (see duplicate_map) with their
    reagents; a copy on the craft list moves to the kept one. Call it inside
    the addon.db transaction. Returns the number of copies removed."""
    dup = duplicate_map(*_recipe_rows(conn))
    if not dup:
        return 0
    for old, new in dup.items():
        conn.execute("INSERT OR IGNORE INTO craft_queue SELECT region, market, ?, crafts,"
                     " added_at FROM craft_queue WHERE recipe_id = ?", (new, old))
    ids = list(dup)
    for start in range(0, len(ids), 500):
        chunk = ids[start:start + 500]
        marks = ",".join("?" * len(chunk))
        for table in ("craft_queue", "recipe_reagents", "recipe_known", "recipes"):
            conn.execute(f"DELETE FROM {table} WHERE recipe_id IN ({marks})", chunk)
    return len(dup)


# -- prices ---------------------------------------------------------------------------------
def house_ids(conn: sqlite3.Connection, region: str, market: str) -> list[int]:
    return [h for (h,) in conn.execute(
        f"SELECT h.house_id FROM houses h WHERE h.region = ? AND {markets.MARKET_SQL} = ?",
        (region, market))]


def books(conn: sqlite3.Connection, region: str, houses: list[int],
          item_ids) -> dict[int, list[tuple[int, int]]]:
    """{item_id: [(unit_price, quantity), ...] cheapest first}: the open
    auctions of the latest download of every house of the market."""
    out: dict[int, list[tuple[int, int]]] = {}
    ids = sorted({int(i) for i in item_ids if i})
    if not ids or not houses:
        return out
    for start in range(0, len(ids), 400):
        chunk = ids[start:start + 400]
        marks = ",".join("?" * len(chunk))
        for house in houses:
            for item, price, qty in conn.execute(
                    "SELECT item_id, unit_price, quantity FROM auctions"
                    " INDEXED BY ix_auctions_open_item WHERE region = ? AND house_id = ?"
                    f" AND item_id IN ({marks}) AND ended_at IS NULL AND unit_price > 0",
                    (region, house, *chunk)):
                out.setdefault(item, []).append((int(price), int(qty or 1)))
    for rows in out.values():
        rows.sort()
    return out


@dataclass
class Walk:
    units: int = 0          # units bought from the book
    cost: int = 0           # their cost
    last: int | None = None  # price of the last unit bought
    short: int = 0          # units the book could not give

    @property
    def average(self) -> float | None:
        return self.cost / self.units if self.units else None


def walk(book: list[tuple[int, int]], need: int) -> Walk:
    """Buys `need` units from the cheapest auctions up."""
    w = Walk()
    left = max(0, int(need))
    for price, qty in book or []:
        if left <= 0:
            break
        take = min(qty, left)
        w.units += take
        w.cost += take * price
        w.last = price
        left -= take
    w.short = left
    return w


def vendor_prices(conn: sqlite3.Connection, item_ids=None) -> dict[int, float]:
    """What a vendor asks per unit (game prices win over TSM's)."""
    out: dict[int, float] = {}
    for item, source, price in conn.execute(
            "SELECT item_id, source, price FROM vendor_prices ORDER BY source = 'game'"):
        out[item] = price  # 'game' rows come last and win
    if item_ids is not None:
        keep = set(item_ids)
        out = {k: v for k, v in out.items() if k in keep}
    return out


def sell_hours() -> int:
    """SELL_HOURS snapped to the horizons the app prices: 2, 8 or 24."""
    return min((2, 8, 24), key=lambda h: abs(h - float(SELL_HOURS)))


def _price_column() -> str:
    return f"price_{sell_hours()}h_80"


def sell_stats(conn: sqlite3.Connection, region: str, market: str,
               item_ids) -> dict[int, dict]:
    """{item_id: {price, how, vel, grade, min_now, listed}} from item_kpis
    (all modifiers of the item: the plain one when there is one)."""
    ids = sorted({int(i) for i in item_ids if i})
    out: dict[int, dict] = {}
    col = _price_column()
    for start in range(0, len(ids), 400):
        chunk = ids[start:start + 400]
        marks = ",".join("?" * len(chunk))
        try:
            rows = conn.execute(
                f"SELECT item_id, suffix, {col}, p50, min_price_now, velocity_per_hour, grade,"
                " listed_units, sell_floor FROM item_kpis WHERE region = ? AND scope = ?"
                f" AND item_id IN ({marks}) ORDER BY suffix != ''", (region, market, *chunk))
            rows = rows.fetchall()
        except sqlite3.OperationalError:  # older statistics without the 2/8/24 h prices
            rows = [(i, s, None, p, m, v, g, l, None) for i, s, p, m, v, g, l in conn.execute(
                "SELECT item_id, suffix, p50, min_price_now, velocity_per_hour, grade,"
                " listed_units FROM item_kpis WHERE region = ? AND scope = ?"
                f" AND item_id IN ({marks}) ORDER BY suffix != ''", (region, market, *chunk))]
        for item, _sfx, p_h, p50, min_now, vel, grade, listed, floor in rows:
            if item in out:
                continue
            if p_h:
                price, how = p_h, f"sells in {sell_hours()} h"
            elif p50:
                price, how = p50, "usual sale price"
            elif min_now:
                price, how = min_now, "lowest listed"
            else:
                price, how = None, ""
            out[item] = {"price": price, "how": how, "vel": vel, "grade": grade,
                         "min_now": min_now, "listed": listed, "floor": floor}
    return out


def item_details(conn: sqlite3.Connection, item_ids) -> dict[int, dict]:
    """{item_id: {name, quality, level, klass, sub, sell_price, bind, equip}}
    from the game (addon) first, then the Battle.net item data."""
    ids = sorted({int(i) for i in item_ids if i})
    out: dict[int, dict] = {}
    for start in range(0, len(ids), 400):
        chunk = ids[start:start + 400]
        marks = ",".join("?" * len(chunk))
        for row in conn.execute(
                "SELECT item_id, name, quality, item_level, item_class, item_subclass,"
                f" sell_price, bind_type, equip_loc FROM game_items WHERE item_id IN ({marks})",
                chunk):
            out[row[0]] = dict(zip(("item_id", "name", "quality", "level", "klass", "sub",
                                    "sell_price", "bind", "equip"), row))
        try:
            api = conn.execute(
                "SELECT i.item_id, i.name, i.quality, i.item_level, i.item_class,"
                " i.item_subclass, i.sell_price, w.name FROM items i LEFT JOIN wowhead_names w"
                f" ON w.item_id = i.item_id WHERE i.item_id IN ({marks})", chunk).fetchall()
        except sqlite3.OperationalError:
            api = []
        for item, name, quality, level, klass, sub, sell, wname in api:
            d = out.setdefault(item, {"item_id": item})
            if not d.get("name"):
                d["name"] = name or wname
            if d.get("quality") is None and quality is not None:
                d["quality"] = QUALITY_NUMBERS.get(str(quality).upper())
            for key, value in (("level", level), ("klass", klass), ("sub", sub),
                               ("sell_price", sell)):
                if d.get(key) is None and value is not None:
                    d[key] = value
    return out


def disenchant_rules(conn: sqlite3.Connection) -> list[tuple]:
    try:
        return conn.execute("SELECT mat_item_id, item_class, quality, min_level, max_level,"
                            " amount FROM disenchant_rules").fetchall()
    except sqlite3.OperationalError:
        return []


def not_disenchantable(conn: sqlite3.Connection) -> set[int]:
    try:
        return {i for (i,) in conn.execute("SELECT item_id FROM tsm_not_disenchantable")}
    except sqlite3.OperationalError:
        return set()


def disenchant_yield(info: dict, rules: list[tuple], blocked: set[int]) -> list[tuple[int, float]]:
    """[(material, average units)] one item gives, [] when it cannot be disenchanted."""
    if not info or info.get("item_id") in blocked or info.get("equip") in \
            NOT_DISENCHANTABLE_SLOTS:
        return []
    q, lvl, klass = info.get("quality"), info.get("level"), info.get("klass")
    if q is None or lvl is None or klass is None or q < 2 or q > 4:
        return []
    return [(mat, amount) for mat, k, rq, lo, hi, amount in rules
            if k == klass and rq == q and lo <= lvl <= hi]


# -- the analysis -------------------------------------------------------------------------------
@dataclass
class Prices:
    """Everything a crafting analysis of a market needs, read once."""
    region: str
    market: str
    cut: float
    books: dict
    vendor: dict
    stats: dict
    details: dict
    rules: list
    blocked: set
    deposits: dict = field(default_factory=dict)   # item -> deposit per unit and hour (posts)
    recipes: list = field(default_factory=list)
    reagents: dict = field(default_factory=dict)   # recipe_id -> [(item, qty)]
    known: dict = field(default_factory=dict)      # recipe_id -> [character]
    skills: dict = field(default_factory=dict)     # (character, profession) -> (skill, max)
    held: dict = field(default_factory=dict)       # item -> units your characters hold
    trainer: dict = field(default_factory=dict)    # (profession, name) -> {cost, skill, npc}
    recipe_items: dict = field(default_factory=dict)  # (profession, name) -> [item_id]
    on_ah: set = field(default_factory=set)        # recipe items seen in auctions (tradable)
    risk: dict = field(default_factory=dict)       # item -> matrisk.Vol (price history)

    def net(self, item: int) -> float | None:
        s = self.stats.get(item)
        if not s or not s.get("price"):
            return None
        return s["price"] * (1 - self.cut)


def load(conn: sqlite3.Connection, region: str, market: str) -> Prices:
    from . import sellmodel

    recipes = [dict(zip(("recipe_id", "profession", "name", "category", "item_id", "out_min",
                         "out_max", "seen_at", "origin"), r))
               for r in conn.execute("SELECT recipe_id, profession, name, category, item_id,"
                                     " out_min, out_max, seen_at, source FROM recipes")]
    reagents: dict[int, list] = {}
    for rid, item, qty in conn.execute("SELECT recipe_id, item_id, quantity FROM"
                                       " recipe_reagents"):
        reagents.setdefault(rid, []).append((item, qty))
    known: dict[int, list] = {}
    skills: dict[tuple, tuple] = {}
    for char, rid, prof, skill, top in conn.execute(
            "SELECT character, recipe_id, profession, skill, max_skill FROM recipe_known"
            " ORDER BY character"):
        known.setdefault(rid, []).append(char)
        skills[(char, prof)] = (skill, top)
    dup = duplicate_map(recipes, reagents, known)  # until the next import removes them
    if dup:
        recipes = [r for r in recipes if r["recipe_id"] not in dup]
        for old, new in dup.items():
            for char in known.pop(old, []):
                if char not in known.setdefault(new, []):
                    known[new].append(char)
    rules = disenchant_rules(conn)
    trainer = trainer_recipes(conn)
    teaching = recipe_items(conn)
    teach_ids = {i for ids in teaching.values() for i in ids}
    outputs = {r["item_id"] for r in recipes if r["item_id"]}
    mats = {i for rows in reagents.values() for i, _ in rows}
    de_mats = {r[0] for r in rules}
    houses = house_ids(conn, region, market)
    risk = (matrisk.load(conn, region, houses, mats | outputs | de_mats) if matrisk.ENABLED
            else {})
    return Prices(risk=risk, region=region, market=market,
                  cut=sellmodel.cut_of(markets.faction_of(market)),
                  books=books(conn, region, houses, mats | outputs | teach_ids),
                  vendor=vendor_prices(conn, mats),
                  stats=sell_stats(conn, region, market, outputs | de_mats | mats),
                  details=item_details(conn, outputs | mats | de_mats | teach_ids),
                  rules=rules, blocked=not_disenchantable(conn),
                  deposits=_deposits(conn, region),
                  recipes=recipes, reagents=reagents, known=known,
                  skills=skills, held=held(conn, region) if HELD_AT_SELL_VALUE else {},
                  trainer=trainer, recipe_items=teaching, on_ah=seen_on_ah(conn, teach_ids))


def _key(profession, name) -> tuple[str, str]:
    return (str(profession or "").strip().lower(), str(name or "").strip().lower())


def trainer_recipes(conn: sqlite3.Connection) -> dict:
    """{(profession, recipe name): {cost, skill, npc}} of the recipes Price
    Broker Forever saw at profession trainers (lowercase keys; profession ""
    when the trainer did not say)."""
    out: dict = {}
    try:
        rows = conn.execute("SELECT profession, name, cost, skill, npc FROM recipe_trainer")
        for prof, name, cost, skill, npc in rows:
            key = _key(prof if prof != "?" else "", name)
            old = out.get(key)
            if old is None or (cost is not None and (old["cost"] is None or cost < old["cost"])):
                out[key] = {"cost": cost, "skill": skill, "npc": npc}
    except sqlite3.OperationalError:
        pass
    return out


def recipe_items(conn: sqlite3.Connection) -> dict:
    """{(profession, recipe name): [item_id]}: the items that teach a recipe,
    found by their name ("Pattern: Brown Linen Vest" teaches Brown Linen
    Vest of Tailoring or Leatherworking) among every item name the app knows
    (Blizzard's, Wowhead's and the game's)."""
    out: dict = {}
    for table in ("items", "wowhead_names", "game_items"):
        try:
            rows = conn.execute(f"SELECT item_id, name FROM {table} WHERE name LIKE '%: %'")
            rows = rows.fetchall()
        except sqlite3.OperationalError:
            continue
        for item, name in rows:
            prefix, _, taught = str(name or "").partition(": ")
            profs = RECIPE_PREFIXES.get(prefix.strip().lower())
            if not profs or not taught:
                continue
            for prof in profs:
                ids = out.setdefault(_key(prof, taught), [])
                if item not in ids:
                    ids.append(item)
    return out


def seen_on_ah(conn: sqlite3.Connection, item_ids) -> set[int]:
    """The items of `item_ids` the downloads have seen in auctions (named in
    the items table, which only holds items seen at the auction house)."""
    ids = sorted({int(i) for i in item_ids if i})
    out: set[int] = set()
    for start in range(0, len(ids), 400):
        chunk = ids[start:start + 400]
        try:
            out.update(i for (i,) in conn.execute(
                f"SELECT item_id FROM items WHERE item_id IN ({','.join('?' * len(chunk))})",
                chunk))
        except sqlite3.OperationalError:
            break
    return out


LEARN_KINDS = {"trainer": "Trainer", "ah": "Recipe sold on the AH",
               "bop": "Soulbound recipe", "unknown": "Unknown"}


def learn(p: Prices, recipe: dict) -> dict:
    """How to learn a recipe (learn_kind):
    "trainer" - Price Broker Forever saw it at a trainer (with its cost), or
                TRAINER_IF_NO_ITEM and no item teaches it;
    "ah"      - a recipe item that can be sold at the auction house (seen in
                auctions or not bound on pickup), priced at its cheapest
                auction now when one is listed;
    "bop"     - only soulbound (bind on pickup) recipe items teach it;
    "unknown" - a recipe item whose binding is not known yet.
    {learn_kind, learn_from, learn_cost, learn_item, learn_listed, trainer}"""
    key = _key(recipe.get("profession"), recipe.get("name"))
    out = {"learn_kind": "unknown", "learn_from": "", "learn_cost": None, "learn_item": None,
           "learn_listed": 0, "trainer": False}
    seen = p.trainer.get(key) or p.trainer.get(("", key[1]))
    items = p.recipe_items.get(key) or []
    if seen:
        cost = seen.get("cost")
        out.update(learn_kind="trainer", trainer=True, learn_cost=cost,
                   learn_from="Trainer" + (f" (skill {seen['skill']})" if seen.get("skill")
                                           else ""))
        return out
    if items:
        tradable, soulbound = [], []
        for item in items:
            bind = (p.details.get(item) or {}).get("bind")
            if item in p.on_ah or p.books.get(item) or (bind is not None and bind != 1):
                tradable.append(item)
            elif bind == 1:
                soulbound.append(item)
        if tradable:
            best = None
            for item in tradable:
                book = p.books.get(item) or []
                units = sum(q for _price, q in book)
                if book and (best is None or book[0][0] < best[1]):
                    best = (item, book[0][0], units)
            if best:
                out.update(learn_kind="ah", learn_from="Recipe on the AH now",
                           learn_item=best[0], learn_cost=best[1], learn_listed=best[2])
            else:
                out.update(learn_kind="ah", learn_from="Recipe sold on the AH (none listed now)",
                           learn_item=tradable[0])
        elif soulbound:
            out.update(learn_kind="bop", learn_from="Soulbound recipe (drop, quest or"
                       " reputation)", learn_item=soulbound[0])
        else:
            out.update(learn_from="Recipe item (binding not known: Settings, Download recipes"
                       " from Battle.net)", learn_item=items[0])
        return out
    if TRAINER_IF_NO_ITEM:
        out.update(learn_kind="trainer", trainer=True,
                   learn_from="Trainer (likely: no recipe item known)")
    else:
        out["learn_from"] = "Unknown source"
    return out


def _deposits(conn: sqlite3.Connection, region: str) -> dict:
    try:
        from . import ownresults
        return ownresults.deposit_per_hour(conn, region)
    except Exception:  # no posts table yet
        return {}


def deposit_per_unit(p: Prices, item: int, sell_price: int | None) -> tuple[float, str]:
    """(deposit of one unit listed for the listing time that covers the sell
    horizon, where it comes from)."""
    from . import sellmodel

    hours = sellmodel.listing_hours(sell_hours())
    per_hour = p.deposits.get(item)
    if per_hour:
        return per_hour * hours, "your posts"
    if sell_price:
        return sell_price * DEPOSIT_RATE * hours / 12, "vendor price"
    return 0.0, "unknown"


def reagent_cost(p: Prices, item: int, need: int, use_held: bool = True) -> dict:
    """The cheapest way to get `need` units of a reagent. Quant review 10:
    with HELD_AT_SELL_VALUE the units you hold come first, each at what it
    would sell for after the cut (what crafting gives up), the rest is bought."""
    have = min(need, int(p.held.get(item, 0))) if use_held and HELD_AT_SELL_VALUE else 0
    worth = p.net(item) if have else None
    if have and worth is None:
        have = 0
    if have:
        rest = need - have
        row = reagent_cost(p, item, rest, False) if rest else {
            "item_id": item, "need": 0, "vendor_price": p.vendor.get(item), "ah_units": 0,
            "ah_average": None, "ah_last": None, "short": 0, "source": "held",
            "unit_price": None, "cost": 0, "risky_cost": 0}
        row["cost"] = (row.get("cost") or 0) + have * worth
        row.setdefault("risky_cost", 0)  # units you hold have no price risk
        row.update(need=need, held_used=have, unit_price=row["cost"] / need,
                   source="held" if not rest else row["source"] + " + held")
        return row
    w = walk(p.books.get(item, []), need)
    vendor = p.vendor.get(item)
    ah_avg = w.average
    use_vendor = USE_VENDOR and vendor is not None and (
        ah_avg is None or w.short > 0 or vendor <= ah_avg)
    row = {"item_id": item, "need": need, "vendor_price": vendor, "ah_units": w.units,
           "ah_average": ah_avg, "ah_last": w.last, "short": w.short}
    if use_vendor:
        row.update(source="vendor", unit_price=vendor, cost=vendor * need, short=0,
                   risky_cost=0)
    elif w.units:
        missing = w.short
        fallback = (p.stats.get(item) or {}).get("price") or w.last or 0
        row.update(source="auction house", unit_price=(w.cost + missing * fallback) / need,
                   cost=w.cost + missing * fallback, risky_cost=w.cost + missing * fallback)
    else:
        fallback = (p.stats.get(item) or {}).get("price")
        row.update(source="no price" if not fallback else "not listed now",
                   unit_price=fallback, cost=(fallback or 0) * need,
                   risky_cost=(fallback or 0) * need)
    return row


def value(p: Prices, recipe: dict) -> dict:
    """What one craft is worth: AH, vendor, disenchant and the best of them."""
    item = recipe.get("item_id")
    made = ((recipe.get("out_min") or 1) + (recipe.get("out_max") or recipe.get("out_min")
                                             or 1)) / 2
    info = p.details.get(item) or {}
    stats = p.stats.get(item) or {}
    out = {"made": made, "ah_unit": stats.get("price"), "price_how": stats.get("how", ""),
           "ah": None, "ah_fees": None, "deposit": None, "vendor": None, "disenchant": None, "bop": info.get("bind") ==
           BIND_ON_PICKUP, "velocity": stats.get("vel"), "grade": stats.get("grade"),
           "listed": stats.get("listed"), "quality": info.get("quality"),
           "item_level": info.get("level"), "lowest_now": None, "competing": None,
           "sell_days": None}
    if not item:
        out["best"], out["best_use"] = None, "no item"
        return out
    book = p.books.get(item) or []
    if book:
        out["lowest_now"] = book[0][0]
    if stats.get("price"):
        out["competing"] = competing(p, item, stats["price"])
        out["sell_days"] = sell_days(out["competing"], made, stats.get("vel"))
    if stats.get("price") and not out["bop"]:
        from . import sellmodel

        dep, how = deposit_per_unit(p, item, info.get("sell_price"))
        # the deposit is lost only when the auction does not sell (chance 1 - target)
        lost = (1 - sellmodel.TARGET) * dep
        out["ah_fees"] = (stats["price"] * p.cut + lost) * made
        out["deposit"] = dep * made
        out["deposit_how"] = how
        out["ah"] = stats["price"] * made - out["ah_fees"]
    if info.get("sell_price"):
        out["vendor"] = info["sell_price"] * made
    de = disenchant_yield(info, p.rules, p.blocked)
    if de:
        mats_value = [p.net(mat) for mat, _ in de]
        if any(v is not None for v in mats_value):
            out["disenchant"] = sum((v or 0) * amount for v, (_m, amount) in
                                    zip(mats_value, de)) * made
    out["de_vol"] = _de_vol(p, de) if de else None
    choices = [("auction house", out["ah"]), ("vendor", out["vendor"])]
    if COUNT_DISENCHANT:
        choices.append(("disenchant", out["disenchant"]))
    choices = [(k, v) for k, v in choices if v is not None]
    if choices:
        out["best_use"], out["best"] = max(choices, key=lambda kv: kv[1])
    else:
        out["best_use"], out["best"] = "no price", None
    return out


def _vol(p: Prices, item) -> matrisk.Vol | None:
    return p.risk.get(item) if p.risk else None


def item_sigma(p: Prices, item) -> float:
    """Volatility of an item's price (section 20): its own, else the default."""
    v = _vol(p, item)
    return v.sigma if v else matrisk.DEFAULT_VOL


def _de_vol(p: Prices, de: list[tuple[int, float]]) -> float | None:
    """Volatility of the disenchanting value of one item: the materials'
    spreads (value x sigma) added with the reagents' correlation, over the
    value."""
    parts = [((p.net(mat) or 0) * amount, item_sigma(p, mat)) for mat, amount in de]
    total = sum(v for v, _s in parts)
    if total <= 0:
        return None
    return matrisk.combine([v * s for v, s in parts]) / total


def value_sigma(p: Prices, item, use: str, v: dict | None = None) -> float:
    """Volatility of the value of the best use: the crafted item's price
    (auction house), the materials' (disenchant) or none (vendor)."""
    if use == "auction house":
        return item_sigma(p, item)
    if use == "disenchant":
        return (v or {}).get("de_vol") or matrisk.DEFAULT_VOL
    return 0.0


def now_price(p: Prices, item) -> float | None:
    """The cheapest unit listed now, else the item's sell price."""
    book = p.books.get(item) or []
    if book:
        return book[0][0]
    return (p.stats.get(item) or {}).get("price")


def annotate(p: Prices, m: dict) -> dict:
    """Adds the price history of a reagent row (reagent_cost): usual price,
    now vs usual, volatility, days of history, buy advice, and its
    expected cost and spread when bought BUY_DAYS from now (section 20)."""
    item = m["item_id"]
    v = _vol(p, item)
    risky = m.get("risky_cost") or 0
    now = now_price(p, item)
    g = matrisk.gap(now, v) if risky else None
    m["usual_price"] = v.usual if v else None
    m["vs_usual"] = math.exp(g) - 1 if g is not None else None
    m["volatility"] = (v.sigma if v else matrisk.DEFAULT_VOL) if risky else None
    m["history_days"] = v.days if v else 0
    m["advice"] = (matrisk.advice(g) if risky else
                   "Vendor: fixed price" if m.get("source") == "vendor" else
                   "You hold it" if m.get("source") == "held" else "")
    if risky:
        exp, sd = matrisk.reagent(risky, now, v)
        m["expected_cost"] = (m.get("cost") or 0) - risky + exp
        m["cost_sd"] = sd
    else:
        m["expected_cost"] = m.get("cost") or 0
        m["cost_sd"] = 0.0
    return m


def recipe_risk(p: Prices, mats: list[dict], value: float | None, value_sigma_: float,
                corr: float) -> dict:
    """Section 20 for one recipe: expected cost, profit spread, chance of a
    profit, profit at the confidence, materials now vs usual and buy timing.
    `mats` are reagent_cost rows; `value` what the crafts are worth."""
    out = {"expected_cost": None, "cost_sd": None, "profit_sd": None, "chance": None,
           "profit_conf": None, "margin_conf": None, "vs_usual": None, "buy_timing": "",
           "cost_risk": None}
    if not matrisk.ENABLED or not mats:
        return out
    for m in mats:
        if "expected_cost" not in m:
            annotate(p, m)
    now_sum = usual_sum = 0.0
    for m in mats:
        if m.get("risky_cost") and m.get("usual_price") and m.get("vs_usual") is not None:
            usual = m["usual_price"] * (m.get("need") or 0)
            usual_sum += usual
            now_sum += usual * (1 + m["vs_usual"])
    if usual_sum > 0:
        out["vs_usual"] = now_sum / usual_sum - 1
        out["buy_timing"] = matrisk.advice(math.log(now_sum / usual_sum))
    exp_cost = sum(m["expected_cost"] for m in mats)
    cost_sd = matrisk.combine([m["cost_sd"] for m in mats])
    out.update(expected_cost=exp_cost, cost_sd=cost_sd,
               cost_risk=cost_sd / exp_cost if exp_cost else None)
    if value is None or any(m.get("source") == "no price" for m in mats):
        return out
    value_sd = value * value_sigma_ * matrisk.spread(matrisk.SELL_DAYS)
    r = matrisk.profit(value, value_sd, exp_cost, cost_sd, corr)
    out.update(profit_sd=r.sd, chance=r.chance, profit_conf=r.at_conf,
               margin_conf=r.at_conf / exp_cost if exp_cost else None)
    return out


def competing(p: Prices, item: int, price: float) -> int:
    """Units of the item listed now (the order book of the market) at or
    below `price`: they sell before yours."""
    return sum(q for unit, q in p.books.get(item) or [] if unit <= price)


def sell_days(ahead: int | None, units: float, per_hour: float | None) -> float | None:
    """Days until `units` new units sell at the usual pace, behind `ahead`
    units listed at or below the same price."""
    if not per_hour or per_hour <= 0:
        return None
    return ((ahead or 0) + units) / (per_hour * 24)


def known_tip(p: Prices, r: dict) -> str:
    """Who knows a recipe, with their skill, for the tooltip of the dot."""
    chars = p.known.get(r["recipe_id"], [])
    if not chars:
        return ("None of your characters knows this recipe (as last seen by Price Broker"
                " Forever in the profession window).")
    lines = ["Known by:"]
    for c in chars:
        name, _, realm = c.partition("-")
        skill, top = p.skills.get((c, r.get("profession")), (None, None))
        lines.append(f"  {name}" + (f" ({realm})" if realm else "")
                     + (f", {r.get('profession')} {skill}/{top}" if skill is not None else ""))
    return "\n".join(lines)


def characters(rows: list[dict]) -> list[str]:
    """Every character that knows at least one of the recipes, sorted."""
    return sorted({c for r in rows for c in r.get("known_chars") or []})


def analyze(p: Prices, crafts: int = 1) -> list[dict]:
    """One row per recipe that makes an item: value, cost and profit of
    `crafts` crafts (the book walked for that many)."""
    rows = []
    for r in p.recipes:
        mats = [reagent_cost(p, item, qty * crafts) for item, qty in p.reagents.get(
            r["recipe_id"], [])]
        cost = sum(m["cost"] for m in mats)
        missing = [m for m in mats if m["source"] == "no price"]
        v = value(p, r)
        info = p.details.get(r["item_id"]) or {}
        row = dict(r)
        row.update({k: (x * crafts if isinstance(x, (int, float)) and k in
                        ("ah", "ah_fees", "deposit", "vendor", "disenchant", "best") else x)
                    for k, x in v.items()})
        row.update(
            name=r.get("name") or info.get("name") or f"Recipe {r['recipe_id']}",
            item_name=info.get("name") or (f"Item {r['item_id']}" if r["item_id"] else ""),
            crafts=crafts, cost=cost if mats else None,
            cost_complete=not missing, reagents=len(mats),
            vendor_reagents=sum(1 for m in mats if m["source"] == "vendor"),
            short=sum(m["short"] for m in mats if m["source"] != "vendor"),
            known_by=", ".join(c.split("-")[0] for c in p.known.get(r["recipe_id"], [])),
            known_chars=list(p.known.get(r["recipe_id"], [])),
            known=bool(p.known.get(r["recipe_id"])),
            known_tip=known_tip(p, r))
        row.update(learn(p, r))
        if row["best"] is not None and mats and not missing:
            row["profit"] = row["best"] - cost
            row["margin"] = row["profit"] / cost if cost else None
        else:
            row["profit"] = row["margin"] = None
        row.update(recipe_risk(p, mats, row["best"] if mats else None,
                               value_sigma(p, r.get("item_id"), row.get("best_use") or "", v),
                               matrisk.VALUE_CORR))
        row["batch_crafts"], row["batch_profit"] = (batch(p, r) if BATCH and row["profit"]
                                                    and row["profit"] > 0 else (None, None))
        row["payback"] = (math.ceil(row["learn_cost"] / row["profit"])
                          if not row["known"] and row["learn_cost"] and row["profit"]
                          and row["profit"] > 0 else None)
        row["batch_days"] = (sell_days(row["competing"], row["made"] * row["batch_crafts"],
                                       row["velocity"]) if row["batch_crafts"] else None)
        rows.append(row)
    rows.sort(key=rank)
    return rows


def rank(x: dict) -> tuple:
    """Best first: by the profit at the confidence (section 20) when known,
    else by the profit."""
    key = x.get("profit_conf") if x.get("profit_conf") is not None else x.get("profit")
    return (x.get("profit") is None, -(key or 0))


def batch_value(p: Prices, recipe: dict, units: float) -> float | None:
    """What `units` crafted units are worth sold over the next days: the
    liquidation value of sellmodel (a few days of usual sales at the sell
    price, the units beyond at a share of the floor), or the vendor price
    when that is more."""
    from . import sellmodel
    item = recipe.get("item_id")
    stats = p.stats.get(item) or {}
    info = p.details.get(item) or {}
    vendor = (info.get("sell_price") or 0) * units
    if not stats.get("price") or info.get("bind") == BIND_ON_PICKUP:
        return float(vendor) if vendor else None
    daily = (stats.get("vel") or 0) * 24
    floor = stats.get("floor") or stats["price"]

    def lv(n):
        return sellmodel.liquidation_value(n, stats["price"], floor, daily or None, p.cut)

    if OUTPUT_BOOK and daily:
        # the units listed now at or below the price sell first: yours take
        # the demand that is left after them
        ahead = competing(p, item, stats["price"])
        ah = lv(ahead + units) - lv(ahead)
    else:
        ah = lv(units)
    return max(ah, float(vendor))


def batch(p: Prices, recipe: dict) -> tuple[int | None, float | None]:
    """Quant review 10: the number of crafts n (at most BATCH_MAX) with the
    most profit when each next craft is worth its marginal value: value(n
    crafts) - value(n - 1) from batch_value, against the marginal cost of its
    reagents (the order book walked further; held units first). Stops when
    a craft no longer pays. Returns (n, total profit) or (None, None)."""
    made = ((recipe.get("out_min") or 1) + (recipe.get("out_max") or recipe.get("out_min")
                                             or 1)) / 2
    reagents = p.reagents.get(recipe["recipe_id"], [])
    if not reagents:
        return None, None
    best_n, best, total = 0, 0.0, 0.0
    prev_cost, prev_value = 0.0, 0.0
    for n in range(1, BATCH_MAX + 1):
        mats = [reagent_cost(p, item, qty * n) for item, qty in reagents]
        if any(m["source"] == "no price" for m in mats):
            break
        cost = sum(m["cost"] for m in mats)
        val = batch_value(p, recipe, made * n)
        if val is None:
            break
        gain = (val - prev_value) - (cost - prev_cost)
        if gain <= 0:
            break
        total += gain
        prev_cost, prev_value = cost, val
        if total > best:
            best_n, best = n, total
    return (best_n, best) if best_n else (None, None)


def materials(p: Prices, recipe_id: int, crafts: int) -> list[dict]:
    """The reagents of `crafts` crafts of a recipe, priced with the book."""
    out = []
    for item, qty in p.reagents.get(recipe_id, []):
        row = reagent_cost(p, item, qty * crafts)
        row["per_craft"] = qty
        info = p.details.get(item) or {}
        row["name"] = info.get("name") or f"Item {item}"
        if matrisk.ENABLED:
            annotate(p, row)
        out.append(row)
    return out


# -- the craft list -----------------------------------------------------------------------------
def queue(conn: sqlite3.Connection, region: str, market: str | None = None) -> list[dict]:
    sql = "SELECT market, recipe_id, crafts, added_at FROM craft_queue WHERE region = ?"
    args: list = [region]
    if market:
        sql += " AND market = ?"
        args.append(market)
    return [dict(zip(("market", "recipe_id", "crafts", "added_at"), r))
            for r in conn.execute(sql, args)]


def set_queue(conn: sqlite3.Connection, region: str, market: str, recipe_id: int,
              crafts: int, now: float | None = None) -> None:
    from .history import addon_tx
    with addon_tx(conn):  # addon.db only
        if crafts <= 0:
            conn.execute("DELETE FROM craft_queue WHERE region = ? AND market = ? AND"
                         " recipe_id = ?", (region, market, recipe_id))
        else:
            conn.execute("INSERT OR REPLACE INTO craft_queue VALUES (?,?,?,?,?)",
                         (region, market, recipe_id, int(crafts), int(now or time.time())))


def buyers(conn: sqlite3.Connection, region: str) -> list[str]:
    """The characters whose Broker Buy tab gets the craft materials ([] = every
    character)."""
    try:
        return [c for (c,) in conn.execute("SELECT character FROM craft_buyers WHERE region = ?"
                                           " ORDER BY character", (region,))]
    except sqlite3.OperationalError:
        return []


def set_buyers(conn: sqlite3.Connection, region: str, chars) -> None:
    from .history import addon_tx
    with addon_tx(conn):  # addon.db only
        conn.execute("DELETE FROM craft_buyers WHERE region = ?", (region,))
        conn.executemany("INSERT OR IGNORE INTO craft_buyers VALUES (?, ?)",
                         [(region, str(c)) for c in chars])


def my_characters(conn: sqlite3.Connection, region: str) -> list[str]:
    """Every character Price Broker Forever has seen ("Name-Realm"): the ones
    with recipes, an inventory or gold."""
    out: set[str] = set()
    for sql, args in (("SELECT DISTINCT character FROM recipe_known", ()),
                      ("SELECT DISTINCT character FROM my_inventory WHERE region = ?", (region,)),
                      ("SELECT DISTINCT character FROM my_gold WHERE region = ?", (region,))):
        try:
            out.update(c for (c,) in conn.execute(sql, args) if c and "-" in c)
        except sqlite3.OperationalError:
            pass
    return sorted(out, key=str.lower)


def held(conn: sqlite3.Connection, region: str) -> dict[int, int]:
    """Units of each item your characters hold (bags, bank, mail)."""
    try:
        return {i: int(n) for i, n in conn.execute(
            "SELECT item_id, SUM(count) FROM my_inventory WHERE region = ? GROUP BY item_id",
            (region,))}
    except sqlite3.OperationalError:
        return {}


def list_materials(conn: sqlite3.Connection, region: str, market: str,
                   prices: Prices | None = None) -> list[dict]:
    """The reagents of the whole craft list of a market, after what you hold:
    need, held, to_buy, source, unit_price, cost and max_price (the buy limit)."""
    rows = queue(conn, region, market)
    if not rows:
        return []
    p = prices or load(conn, region, market)
    need: dict[int, int] = {}
    for q in rows:
        for item, qty in p.reagents.get(q["recipe_id"], []):
            need[item] = need.get(item, 0) + qty * q["crafts"]
    have = held(conn, region) if SUBTRACT_HELD else {}
    out = []
    for item, n in sorted(need.items()):
        buy = max(0, n - have.get(item, 0))
        row = reagent_cost(p, item, buy, use_held=False) if buy else {
            "item_id": item, "need": 0, "source": "held", "unit_price": None, "cost": 0,
            "short": 0, "ah_last": None, "vendor_price": p.vendor.get(item)}
        info = p.details.get(item) or {}
        row.update(item_id=item, name=info.get("name") or f"Item {item}", total=n,
                   held=min(n, have.get(item, 0)), to_buy=buy)
        last = row.get("ah_last")
        row["capped"] = False
        if row["source"] == "auction house" and last:
            row["max_price"] = int(math.ceil(last * (1 + BUY_SLACK)))
            # section 20: never chase a spike, wait for the usual price
            top = matrisk.cap(_vol(p, item)) if matrisk.ENABLED else None
            if top is not None and top < row["max_price"]:
                row["max_price"] = max(1, int(math.ceil(top)))
                row["capped"] = True
        else:
            row["max_price"] = None
        row["limit_note"] = "Capped at usual" if row["capped"] else ""
        if matrisk.ENABLED and buy:
            annotate(p, row)
        out.append(row)
    return out


def shopping_entries(conn: sqlite3.Connection, region: str) -> tuple[list[dict], list[dict]]:
    """(buy list entries, vendor list) of every market's craft list, for
    Data.lua: AH reagents become entries with source "craft" (units to buy,
    most to pay, `since` = when the list last changed, so the addon counts
    what you bought since); vendor reagents go to the vendor list."""
    entries, vendor = [], []
    chars = buyers(conn, region)
    try:
        mkts = [m for (m,) in conn.execute("SELECT DISTINCT market FROM craft_queue WHERE"
                                           " region = ?", (region,))]
    except sqlite3.OperationalError:
        return [], []
    for market in mkts:
        since = conn.execute("SELECT MAX(added_at) FROM craft_queue WHERE region = ? AND"
                             " market = ?", (region, market)).fetchone()[0] or 0
        for m in list_materials(conn, region, market):
            if not m["to_buy"]:
                continue
            if m["source"] == "vendor":
                vendor.append({"market": market, "itemID": m["item_id"], "name": m["name"],
                               "units": m["to_buy"], "price": round(m["unit_price"] or 0)})
            elif m.get("max_price"):
                entries.append({"market": market, "itemID": m["item_id"], "suffix": "",
                                "name": m["name"], "maxPrice": m["max_price"],
                                "units": m["to_buy"], "resell": None, "source": "craft",
                                "since": int(since), "chars": list(chars)})
    return entries, vendor


def passes(row: dict, rule: str) -> bool:
    """The profit filter of the page: rule "gold" (profit per craft at least
    MIN_PROFIT, and above 0), "pct" (margin at least MIN_MARGIN), "conf" (the
    profit at the confidence of section 20 above 0 and at least MIN_PROFIT)
    or "" (all). The profit already counts the cut and the deposit."""
    if not rule:
        return True
    if row.get("profit") is None or row["profit"] <= 0:
        return False
    if rule == "gold":
        return row["profit"] >= MIN_PROFIT
    if rule == "conf":
        # section 20: the profit holds with the confidence (CONFIDENCE)
        return (row.get("profit_conf") is not None and row["profit_conf"] > 0
                and row["profit_conf"] >= MIN_PROFIT)
    return row.get("margin") is not None and row["margin"] >= MIN_MARGIN


def craft_entries(conn: sqlite3.Connection, region: str) -> list[dict]:
    """What to craft, for Data.lua: one entry per recipe of every market's
    craft list (the addon names them when the profession window opens)."""
    try:
        rows = conn.execute(
            "SELECT q.market, q.recipe_id, q.crafts, r.name, r.profession, r.item_id"
            " FROM craft_queue q LEFT JOIN recipes r ON r.recipe_id = q.recipe_id"
            " WHERE q.region = ? ORDER BY q.market, r.profession, r.name", (region,)).fetchall()
    except sqlite3.OperationalError:
        return []
    return [{"market": m, "recipeID": rid, "crafts": int(n), "name": name or "",
             "profession": prof or "", "itemID": item} for m, rid, n, name, prof, item in rows]


def professions(conn: sqlite3.Connection) -> list[str]:
    try:
        return [p for (p,) in conn.execute("SELECT DISTINCT profession FROM recipes"
                                           " ORDER BY profession")]
    except sqlite3.OperationalError:
        return []


def status(conn: sqlite3.Connection) -> dict:
    """Counts for the page header."""
    def one(sql):
        try:
            return conn.execute(sql).fetchone()[0] or 0
        except sqlite3.OperationalError:
            return 0
    return {"recipes": one("SELECT COUNT(*) FROM recipes"),
            "professions": one("SELECT COUNT(DISTINCT profession) FROM recipes"),
            "known": one("SELECT COUNT(DISTINCT recipe_id) FROM recipe_known"),
            "characters": one("SELECT COUNT(DISTINCT character) FROM recipe_known"),
            "vendor_game": one("SELECT COUNT(*) FROM vendor_prices WHERE source = 'game'"),
            "vendor_tsm": one("SELECT COUNT(*) FROM vendor_prices WHERE source = 'tsm'"),
            "rules": one("SELECT COUNT(*) FROM disenchant_rules"),
            "trainer": one("SELECT COUNT(*) FROM recipe_trainer")}
