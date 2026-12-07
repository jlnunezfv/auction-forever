"""Crafting cost floor: Price Broker Forever never suggests selling an item you
craft below what it cost to make plus the auction house costs.

Two costs, chosen per item by the addon (the "mixed" rule):
* the cost recorded when you crafted it: Price Broker Forever (CraftCost.lua)
  sees every craft (TRADE_SKILL_ITEM_CRAFTED_RESULT), takes the recipe's
  reagents and prices each one at what you paid for it in the Broker Buy tab
  (purchases of the last BUY_DAYS days), else at the material price below,
  else at the vendor price seen in the game; it keeps the crafts of the last
  RECORD_DAYS days and uses their average cost per unit;
* today's material cost (current), sent by the app here: for every recipe one
  of your characters knows, the cheapest way to get its reagents now (vendor,
  else the order book walked for one craft) divided by the units it makes.
  Used for items with no recorded craft (made before this feature, or
  traded to you) when USE_CURRENT is on. Several recipes: the cheapest.

floor per unit = (cost x (1 + MARGIN) + deposit of one unit) / (1 - cut)

The addon applies it after every other rule of the suggested price; when the
floor is above the cheapest other auction it suggests Wait (WAIT_ABOVE_CHEAPEST)
or the floor itself. Section "Crafting" of Formulas & methodology.
"""

from __future__ import annotations

import json
import logging
import sqlite3

log = logging.getLogger(__name__)

# -- settings (tuning.py, group "craft") --------------------------------------------------
ENABLED = True              # Price Broker never suggests less than the crafting floor
USE_RECORDED = True         # use the cost recorded when the item was crafted
USE_CURRENT = True          # else today's material cost (items one of your characters crafts)
RECORD_DAYS = 30            # crafts of the last N days make the recorded average cost
BUY_DAYS = 30               # reagents bought in Broker Buy in the last N days count at the price paid
MARGIN = 0.0                # minimum profit over the cost (0.10 = 10 %)
INCLUDE_DEPOSIT = True      # add the deposit of one unit (lost when the auction does not sell)
WAIT_ABOVE_CHEAPEST = True  # floor above the cheapest other auction: Wait instead of the floor


def settings(cut: float) -> dict:
    """The addon's rules (Data.lua craftFloor)."""
    return {"enabled": bool(ENABLED), "recorded": bool(USE_RECORDED),
            "current": bool(USE_CURRENT), "recordDays": int(RECORD_DAYS),
            "buyDays": int(BUY_DAYS), "margin": round(float(MARGIN), 4),
            "deposit": bool(INCLUDE_DEPOSIT), "wait": bool(WAIT_ABOVE_CHEAPEST),
            "cut": round(float(cut), 4)}


def unit_costs(p) -> tuple[dict[int, int], dict[int, int]]:
    """(cost of one unit of every item made by a recipe one of your characters
    knows, price of one unit of each of their reagents) in copper, from today's
    prices `p` (crafting.Prices). Recipes with a reagent with no price are left
    out; several recipes of one item: the cheapest."""
    from . import crafting
    outputs: dict[int, int] = {}
    mats: dict[int, int] = {}
    for r in p.recipes:
        item = r.get("item_id")
        reagents = p.reagents.get(r["recipe_id"]) or []
        if not item or not reagents or not p.known.get(r["recipe_id"]):
            continue
        total, complete = 0.0, True
        for mat, qty in reagents:
            row = crafting.reagent_cost(p, mat, qty, use_held=False)
            if row["source"] == "no price" or not row.get("cost"):
                complete = False
                break
            total += row["cost"]
            unit = int(round(row["cost"] / qty))
            if unit > 0:
                mats[mat] = min(mats.get(mat, unit), unit)
        if not complete:
            continue
        made = ((r.get("out_min") or 1) + (r.get("out_max") or r.get("out_min") or 1)) / 2
        unit = int(round(total / made)) if made > 0 else 0
        if unit > 0:
            outputs[item] = min(outputs.get(item, unit), unit)
    return outputs, mats


def collect(conn: sqlite3.Connection, region: str, market: str) -> dict:
    """Data.lua craftFloor: the rules and, for `market`, today's costs."""
    from . import crafting, markets, sellmodel
    out = {"settings": settings(sellmodel.cut_of(markets.faction_of(market))), "markets": {}}
    if not ENABLED:
        return out
    try:
        p = crafting.load(conn, region, market)
        outputs, mats = unit_costs(p)
        out["settings"]["cut"] = round(float(p.cut), 4)
    except Exception as exc:  # noqa: BLE001 - the prices must reach the addon anyway
        log.warning("Crafting costs could not be read: %s", exc)
        return out
    if outputs or mats:
        out["markets"][market] = {"items": outputs, "mats": mats}
    return out


def to_lua(data: dict) -> list[str]:
    """Lines of Data.lua for `data` (collect)."""
    s = data.get("settings") or {}
    lines = ["  craftFloor = {",
             "    settings = { " + ", ".join(
                 f"{k} = {('true' if v else 'false') if isinstance(v, bool) else repr(v)}"
                 for k, v in sorted(s.items())) + " },",
             "    markets = {"]
    for market, m in sorted((data.get("markets") or {}).items()):
        lines.append(f"      [{json.dumps(market)}] = {{")
        for name in ("items", "mats"):
            values = ", ".join(f"[{int(i)}] = {int(c)}" for i, c in sorted(m.get(name, {}).items()))
            lines.append(f"        {name} = {{ {values} }},")
        lines.append("      },")
    lines += ["    },", "  },"]
    return lines
