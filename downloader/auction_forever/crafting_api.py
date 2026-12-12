"""Recipes from the Battle.net Game Data API (Profession API), for the
Crafting page (crafting.py).

The API lists every profession, its skill tiers (an expansion's part of the
profession), the recipes of each tier and, per recipe, what it makes and its
reagents. It is documented for retail; whether WoW: Forever's static
namespace (static-forever-<region>) serves it can only be learnt by asking,
so fetch() reports clearly when it does not (HTTP 404 on the index).

Recipes read here are stored with source 'api'. A recipe the Price Broker
Forever addon saw in the game (source 'game') is never overwritten: the game
is the reference for Forever. Requests are optional ones of the rate limiter,
so they never take the place of the auction downloads.
"""

from __future__ import annotations

import logging
import sqlite3
import time
from dataclasses import dataclass, field

from .api import ApiError, BattleNetClient, BudgetError

log = logging.getLogger(__name__)


@dataclass
class FetchResult:
    supported: bool = True
    professions: int = 0
    recipes: int = 0
    new: int = 0
    skipped_game: int = 0
    failed: int = 0
    problem: str = ""
    names: list = field(default_factory=list)
    recipe_items: int = 0       # recipe items whose binding was read

    def text(self) -> str:
        if not self.supported:
            return ("Battle.net does not offer the profession data for WoW: Forever"
                    f" ({self.problem}). Open the profession windows in the game instead:"
                    " Price Broker Forever records them.")
        if self.problem and not self.recipes:
            return f"Recipes from Battle.net failed: {self.problem}"
        out = (f"Recipes from Battle.net: {self.recipes:,} read from {self.professions}"
               f" professions ({self.new:,} new")
        if self.skipped_game:
            out += f", {self.skipped_game:,} kept as seen in the game"
        out += ")."
        if self.recipe_items:
            out += f" Binding of {self.recipe_items:,} recipe items read."
        if self.failed:
            out += f" {self.failed} could not be read ({self.problem}); run it again later."
        return out


def _name(v) -> str:
    if isinstance(v, dict):
        return str(v.get("en_US") or next(iter(v.values()), "") or "")
    return str(v or "")


def _id(v) -> int | None:
    if isinstance(v, dict) and isinstance(v.get("id"), int):
        return v["id"]
    return None


def parse_recipe(doc: dict) -> dict:
    """What a /data/wow/recipe/{id} document makes and needs."""
    item = (_id(doc.get("crafted_item")) or _id(doc.get("horde_crafted_item"))
            or _id(doc.get("alliance_crafted_item")))
    qty = doc.get("crafted_quantity") or {}
    lo = qty.get("value") or qty.get("minimum") or 1
    hi = qty.get("value") or qty.get("maximum") or lo
    reagents = []
    for r in doc.get("reagents") or []:
        rid = _id(r.get("reagent"))
        if rid and isinstance(r.get("quantity"), int) and r["quantity"] > 0:
            reagents.append((rid, r["quantity"], _name((r.get("reagent") or {}).get("name"))))
    crafted_name = _name((doc.get("crafted_item") or doc.get("horde_crafted_item")
                          or doc.get("alliance_crafted_item") or {}).get("name"))
    return {"id": doc.get("id"), "name": _name(doc.get("name")), "item": item,
            "item_name": crafted_name, "min": int(lo), "max": int(hi), "reagents": reagents}


def fetch(client: BattleNetClient, conn: sqlite3.Connection, region: str,
          progress=None, cancelled=None) -> FetchResult:
    """Reads every recipe of every profession and stores it."""
    ns = f"static-forever-{region}"
    say = progress or (lambda *_a: None)
    stop = cancelled or (lambda: False)
    res = FetchResult()
    try:
        index, _ = client.get("/data/wow/profession/index", namespace=ns, optional=True)
    except ApiError as exc:
        res.problem = str(exc)
        res.supported = exc.status not in (403, 404)
        return res
    profs = [p for p in (index or {}).get("professions") or [] if _id(p)]
    if not profs:
        res.supported, res.problem = False, "the profession list is empty"
        return res
    game = {r for (r,) in conn.execute("SELECT recipe_id FROM recipes WHERE source = 'game'")}
    known = {r for (r,) in conn.execute("SELECT recipe_id FROM recipes")}
    todo: list[tuple[int, str, int, str]] = []   # recipe, profession, profession id, category
    for n, p in enumerate(profs, 1):
        pname, pid = _name(p.get("name")), p["id"]
        say(f"reading the professions ({n} of {len(profs)}: {pname})", n, len(profs))
        try:
            doc, _ = client.get(f"/data/wow/profession/{pid}", namespace=ns, optional=True)
        except ApiError as exc:
            res.failed += 1
            res.problem = str(exc)
            continue
        tiers = [t for t in (doc or {}).get("skill_tiers") or [] if _id(t)]
        if tiers:
            res.professions += 1
            res.names.append(pname)
        for t in tiers:
            if stop():
                return res
            try:
                tdoc, _ = client.get(f"/data/wow/profession/{pid}/skill-tier/{t['id']}",
                                     namespace=ns, optional=True)
            except ApiError as exc:
                res.failed += 1
                res.problem = str(exc)
                continue
            for cat in (tdoc or {}).get("categories") or []:
                for r in cat.get("recipes") or []:
                    if _id(r):
                        todo.append((r["id"], pname, pid, _name(cat.get("name"))))
    now = int(time.time())
    rows, reagents, names = [], [], {}
    for n, (rid, pname, pid, cat) in enumerate(todo, 1):
        if stop():
            break
        if rid in game:
            res.skipped_game += 1
            continue
        if n % 25 == 0 or n == len(todo):
            say(f"reading the recipes ({n:,} of {len(todo):,})", n, len(todo))
        try:
            doc, _ = client.get(f"/data/wow/recipe/{rid}", namespace=ns, optional=True)
        except BudgetError as exc:
            res.failed += len(todo) - n + 1
            res.problem = str(exc)
            break
        except ApiError as exc:
            res.failed += 1
            res.problem = str(exc)
            continue
        r = parse_recipe(doc or {})
        rows.append((rid, pname, pid, r["name"], cat, r["item"], r["min"], r["max"], "api",
                     now))
        reagents += [(rid, item, qty) for item, qty, _nm in r["reagents"]]
        for item, _qty, nm in r["reagents"]:
            if nm:
                names[item] = nm
        if r["item"] and r["item_name"]:
            names[r["item"]] = r["item_name"]
        res.recipes += 1
        res.new += rid not in known
    if rows:
        from .history import addon_tx
        with addon_tx(conn):  # addon.db only
            conn.executemany("INSERT OR REPLACE INTO recipes VALUES (?,?,?,?,?,?,?,?,?,?)", rows)
            ids = [r[0] for r in rows]
            for start in range(0, len(ids), 500):
                chunk = ids[start:start + 500]
                conn.execute("DELETE FROM recipe_reagents WHERE recipe_id IN"
                             f" ({','.join('?' * len(chunk))})", chunk)
            conn.executemany("INSERT OR REPLACE INTO recipe_reagents VALUES (?,?,?)", reagents)
            # names only for items the game has not described yet
            conn.executemany("INSERT OR IGNORE INTO game_items (item_id, name, seen_at)"
                             " VALUES (?,?,?)", [(i, nm, now) for i, nm in names.items()])
            # Battle.net ids are not the game's: drop the copies of game recipes
            from .crafting import remove_duplicates
            remove_duplicates(conn)
    if not stop():
        fetch_recipe_items(client, conn, region, res, say, stop)
    return res


# Battle.net binding types -> the game's bind type (GetItemInfo): 1 = bind on
# pickup (soulbound: cannot be sold at the auction house).
BINDINGS = {"ON_ACQUIRE": 1, "ON_EQUIP": 2, "ON_USE": 3, "QUEST": 4, "TO_ACCOUNT": 7,
            "TO_BNETACCOUNT": 8}
RECIPE_CLASS = 9


def parse_item(doc: dict) -> dict:
    """Name, class, subclass and bind type (0 = not bound) of an item document."""
    preview = doc.get("preview_item") if isinstance(doc.get("preview_item"), dict) else {}
    binding = preview.get("binding") or doc.get("binding") or {}
    kind = binding.get("type") if isinstance(binding, dict) else None
    return {"id": doc.get("id"), "name": _name(doc.get("name")),
            "klass": _id(doc.get("item_class")), "sub": _id(doc.get("item_subclass")),
            "bind": BINDINGS.get(str(kind), 0) if kind else 0}


def fetch_recipe_items(client: BattleNetClient, conn: sqlite3.Connection, region: str,
                       res: FetchResult, say, stop) -> None:
    """Every recipe item (item class 9) the item search offers, then the
    binding of each recipe item the app knows by name and has never seen on
    the auction house (crafting.recipe_items): soulbound or tradable."""
    from . import crafting
    from .history import addon_tx

    ns = f"static-forever-{region}"
    now = int(time.time())
    found: dict[int, dict] = {}
    page = 1
    while not stop() and page <= 20:
        try:
            doc, _ = client.get(f"/data/wow/search/item?item_class.id={RECIPE_CLASS}"
                                f"&orderby=id&_pageSize=1000&_page={page}", namespace=ns,
                                optional=True)
        except ApiError:
            break   # no search for Forever: the names the app knows are used
        results = (doc or {}).get("results") or []
        for r in results:
            d = parse_item(r.get("data") or {})
            if isinstance(d["id"], int) and d["name"]:
                found[d["id"]] = d
        if page >= int((doc or {}).get("pageCount") or 1):
            break
        page += 1
    if found:
        with addon_tx(conn):  # addon.db only
            conn.executemany(
                "INSERT INTO game_items (item_id, name, item_class, item_subclass, seen_at)"
                " VALUES (?,?,?,?,?) ON CONFLICT (item_id) DO UPDATE SET"
                " name = COALESCE(game_items.name, excluded.name),"
                " item_class = COALESCE(game_items.item_class, excluded.item_class),"
                " item_subclass = COALESCE(game_items.item_subclass, excluded.item_subclass)",
                [(i, d["name"], d["klass"], d["sub"], now) for i, d in found.items()])
    on_ah = set()
    try:
        on_ah = {i for (i,) in conn.execute("SELECT item_id FROM items WHERE name != ''")}
    except sqlite3.OperationalError:
        pass
    bound = {i: b for i, b in conn.execute("SELECT item_id, bind_type FROM game_items")}
    todo = sorted({i for ids in crafting.recipe_items(conn).values() for i in ids
                   if i not in on_ah and bound.get(i) is None})
    rows = []
    for n, item in enumerate(todo, 1):
        if stop():
            break
        if n % 25 == 0 or n == len(todo):
            say(f"reading the recipe items ({n:,} of {len(todo):,})", n, len(todo))
        try:
            doc, _ = client.get(f"/data/wow/item/{item}", namespace=ns, optional=True)
        except BudgetError as exc:
            res.failed += len(todo) - n + 1
            res.problem = str(exc)
            break
        except ApiError as exc:
            res.failed += 1
            res.problem = str(exc)
            continue
        d = parse_item(doc or {})
        rows.append((item, d["name"], d["klass"], d["sub"], d["bind"], now))
    if rows:
        with addon_tx(conn):  # addon.db only
            conn.executemany(
                "INSERT INTO game_items (item_id, name, item_class, item_subclass, bind_type,"
                " seen_at) VALUES (?,?,?,?,?,?) ON CONFLICT (item_id) DO UPDATE SET"
                " name = COALESCE(game_items.name, excluded.name),"
                " item_class = COALESCE(game_items.item_class, excluded.item_class),"
                " item_subclass = COALESCE(game_items.item_subclass, excluded.item_subclass),"
                " bind_type = excluded.bind_type", rows)
    res.recipe_items = len(rows)
