"""Crafting Shuffle: craft an item, disenchant it, sell the materials.

For every recipe that makes an item (the same recipes, reagent prices and
item details as the Crafting page, crafting.py):

  craft cost       = the reagents of N crafts bought the cheapest way
                     (crafting.reagent_cost: vendor when cheaper, else the
                     order book walked unit by unit; reagents you hold at
                     what they would sell for)
  disenchant value = u x N x sum over materials m of
                     (average units of m one item gives) x value of m
                     value of m = the app's price of m that sells within the
                     Crafting hours, x (1 - auction house cut) when
                     AFTER_CUT (you sell the materials)
  shuffle margin   = disenchant value - craft cost
  margin %         = shuffle margin / craft cost

u is the average number of items one craft makes. The average units come
from the disenchanting table of your own TradeSkillMaster install
(LibTSMData, DATA.Forever: class, quality and item level of the item ->
material and average units), read at run time by tsm_data.py; nothing of
TSM is shipped. Items that cannot be disenchanted (not armor or weapon, not
uncommon to epic, shirts, tabards and TSM's exceptions) have no disenchant
value.

Price risk (section 20, matrisk.py): the reagents' cost is expected to drift
back to their usual price by the time you buy them and both sides swing;
margin_conf is the margin reached with the confidence of the settings,
chance the chance of any margin.

Each material also gets "sells in (days)": the units N crafts give divided
by its sales a day, so a margin that needs weeks to sell shows it.
"""

from __future__ import annotations

import math

from . import crafting, matrisk

# -- settings (tuning.py, group "craft") --------------------------------------------------
AFTER_CUT = True        # value the materials after the auction house cut (you sell them)
MIN_PROFIT = 0          # "Only profitable": shuffle margin per craft at least this (copper)
MIN_MARGIN = 0.0        # "Only profitable": margin % at least this
SLOW_DAYS = 3.0         # a material is slow when N crafts give more than this many days of
                        # its sales
ONLY_ROBUST = True      # "Only profitable" also needs the margin at the confidence above 0


def mat_value(p: crafting.Prices, item: int) -> float | None:
    """What one unit of a disenchanting material is worth."""
    s = p.stats.get(item)
    if not s or not s.get("price"):
        return None
    return s["price"] * ((1 - p.cut) if AFTER_CUT else 1)


def made(recipe: dict) -> float:
    lo = recipe.get("out_min") or 1
    return (lo + (recipe.get("out_max") or lo)) / 2


def de_materials(p: crafting.Prices, recipe: dict, crafts: int = 1) -> list[dict]:
    """The materials `crafts` crafts give when everything they make is
    disenchanted: [{item_id, name, per_item, units, unit_value, value, velocity,
    sell_days}]; [] when the item cannot be disenchanted."""
    info = p.details.get(recipe.get("item_id")) or {}
    items = made(recipe) * crafts
    out = []
    for mat, amount in crafting.disenchant_yield(info, p.rules, p.blocked):
        unit = mat_value(p, mat)
        units = amount * items
        vel = (p.stats.get(mat) or {}).get("vel")
        v = p.risk.get(mat) if p.risk else None
        g = matrisk.gap(crafting.now_price(p, mat), v)
        out.append({"usual_price": v.usual if v else None,
                    "volatility": v.sigma if v else matrisk.DEFAULT_VOL,
                    "vs_usual": math.exp(g) - 1 if g is not None else None,
                    "item_id": mat,
                    "name": (p.details.get(mat) or {}).get("name") or f"Item {mat}",
                    "per_item": amount, "units": units, "unit_value": unit,
                    "value": unit * units if unit is not None else None,
                    "velocity": vel,
                    "sell_days": units / (vel * 24) if vel and vel > 0 else None})
    return out


def analyze(p: crafting.Prices, crafts: int = 1) -> list[dict]:
    """One row per recipe that makes an item, best shuffle margin first.
    Money columns are for `crafts` crafts (the reagents walked for that many)."""
    rows = []
    crafts = max(1, int(crafts))
    for r in p.recipes:
        item = r.get("item_id")
        if not item:
            continue
        info = p.details.get(item) or {}
        mats = [crafting.reagent_cost(p, i, q * crafts)
                for i, q in p.reagents.get(r["recipe_id"], [])]
        cost = sum(m["cost"] for m in mats) if mats else None
        missing = any(m["source"] == "no price" for m in mats)
        de = de_materials(p, r, crafts)
        priced = [d for d in de if d["value"] is not None]
        de_value = sum(d["value"] for d in priced) if priced else None
        known = p.known.get(r["recipe_id"], [])
        row = {
            "recipe_id": r["recipe_id"], "item_id": item,
            "name": r.get("name") or info.get("name") or f"Recipe {r['recipe_id']}",
            "item_name": info.get("name") or f"Item {item}",
            "profession": r.get("profession"), "category": r.get("category"),
            "made": made(r), "crafts": crafts,
            "quality": info.get("quality"), "item_level": info.get("level"),
            "disenchantable": bool(de), "cost": cost, "cost_complete": bool(mats) and not missing,
            "disenchant": de_value, "de_complete": bool(de) and len(priced) == len(de),
            "materials": ", ".join(f"{d['per_item'] * made(r):g} {d['name']}" for d in de),
            "known": bool(known), "known_chars": list(known),
            "known_by": ", ".join(c.split("-")[0] for c in known),
            "known_tip": crafting.known_tip(p, r),
        }
        slow = [d["sell_days"] for d in de if d["sell_days"] is not None]
        row["mat_days"] = max(slow) if slow else None
        row["slow"] = row["mat_days"] is not None and row["mat_days"] > SLOW_DAYS
        if de_value is not None and cost is not None and not missing:
            row["shuffle"] = de_value - cost
            row["margin"] = row["shuffle"] / cost if cost else None
        else:
            row["shuffle"] = row["margin"] = None
        # section 20: the margin with the price swings of the reagents and materials
        sigma = (matrisk.combine([d["value"] * d["volatility"] for d in priced]) / de_value
                 if de_value else 0.0)
        risk = crafting.recipe_risk(p, mats, de_value if not missing else None, sigma,
                                    matrisk.SHUFFLE_CORR) if mats else {}
        row.update({"expected_cost": risk.get("expected_cost"),
                    "margin_sd": risk.get("profit_sd"), "chance": risk.get("chance"),
                    "margin_conf": risk.get("profit_conf"),
                    "margin_conf_pct": risk.get("margin_conf"),
                    "vs_usual": risk.get("vs_usual"), "buy_timing": risk.get("buy_timing", ""),
                    "cost_risk": risk.get("cost_risk")})
        row["robust"] = row["margin_conf"] is None or row["margin_conf"] > 0
        # selling the item itself instead (the Crafting page's AH value)
        v = crafting.value(p, r)
        row["ah"] = v["ah"] * crafts if v["ah"] is not None else None
        row["de_beats_ah"] = (de_value is not None and (row["ah"] is None
                                                       or de_value > row["ah"]))
        rows.append(row)
    rows.sort(key=lambda x: (x["shuffle"] is None, -((x["margin_conf"] if x.get("margin_conf")
                                                      is not None else x["shuffle"]) or 0)))
    return rows


def passes(row: dict) -> bool:
    """"Only profitable": a shuffle margin above 0, at least MIN_PROFIT per
    craft and a margin % of at least MIN_MARGIN; with ONLY_ROBUST also a
    margin at the confidence above 0 (section 20)."""
    s = row.get("shuffle")
    if s is None or s <= 0:
        return False
    if ONLY_ROBUST and row.get("margin_conf") is not None and row["margin_conf"] <= 0:
        return False
    per_craft = s / max(1, row.get("crafts") or 1)
    if per_craft < MIN_PROFIT:
        return False
    return row.get("margin") is None or row["margin"] >= MIN_MARGIN
