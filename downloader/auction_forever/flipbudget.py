"""Budget picker: which flips to buy with a given amount of gold
(Formulas & methodology, 8. Flipping, "Budget picker").

The Flips list of the Opportunities page says what each flip costs and makes.
With a budget you cannot buy them all, so this module picks the set that
makes the most of it:

1. Candidates: the flips with units to buy, a chance to sell of at least
   MIN_PROB, an exit time within the chosen horizon (2, 8 or 24 hours; 0 =
   any) and, with ONLY_CLEAR, only the flips that pass every check.
2. Value of a flip = expected net profit x (chance to sell) ^ PROB_WEIGHT.
   The profit is already an expected value; the extra weight makes a sure
   flip win over a risky one that promises the same gold.
3. No flip takes more than ITEM_SHARE of the budget. A flip that costs more
   is bought in part (ALLOW_PARTIAL): fewer units, paid at most "Pay at
   most" each, with its profit in proportion to the units (the cheapest
   units are the best ones, so this does not overstate it).
4. The set with the highest total value whose cost fits the budget is found
   with a 0/1 knapsack (dynamic programming over the budget in BUCKETS
   steps, costs rounded up so the budget is never exceeded). Gold left over
   is then filled with the best remaining flips by value per gold, whole
   first and in part last.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

# Settings (tuning.py)
MIN_PROB = 0.50
PROB_WEIGHT = 1.0
ITEM_SHARE = 1.0
ALLOW_PARTIAL = True
ONLY_CLEAR = True

BUCKETS = 2000        # steps the budget is cut into for the knapsack
HORIZONS = (2, 8, 24, 0)   # hours offered in the window (0 = any)


@dataclass
class Selection:
    picks: list[dict] = field(default_factory=list)   # flip rows with the pick_* keys
    budget: int = 0
    cost: int = 0
    profit: int = 0
    candidates: int = 0      # flips that passed the filters

    @property
    def left(self) -> int:
        return max(0, self.budget - self.cost)

    @property
    def roi(self) -> float | None:
        return self.profit / self.cost if self.cost else None

    def keys(self) -> set[tuple]:
        return {flip_key(p) for p in self.picks}


def flip_key(row: dict) -> tuple:
    return row.get("item_id"), row.get("suffix") or ""


def value(profit: float, prob: float | None) -> float:
    """What a flip is worth to the picker: profit weighted by its chance."""
    p = min(max(prob if prob is not None else 0.0, 0.0), 1.0)
    return profit * (p ** PROB_WEIGHT if PROB_WEIGHT > 0 else 1.0)


def _whole(row: dict) -> dict | None:
    units, cost = int(row.get("flip_units") or 0), int(row.get("flip_cost") or 0)
    profit = row.get("flip_profit") or 0
    if units <= 0 or cost <= 0 or profit <= 0:
        return None
    return _pick(row, units, cost, int(profit), False)


def _pick(row: dict, units: int, cost: int, profit: int, partial: bool) -> dict:
    out = dict(row)
    out.update(pick_units=units, pick_cost=cost, pick_profit=profit,
               pick_roi=profit / cost if cost else None, pick_partial=partial,
               pick_note="part of the flip" if partial else "",
               pick_value=value(profit, row.get("flip_prob")))
    return out


def _part(row: dict, money: int) -> dict | None:
    """The flip cut down to what `money` buys: units paid at most the flip's
    highest price each, profit in proportion to the units."""
    units, price = int(row.get("flip_units") or 0), int(row.get("flip_max_buy") or 0)
    profit = row.get("flip_profit") or 0
    if units <= 1 or price <= 0 or profit <= 0:
        return None
    n = min(units - 1, money // price)
    if n <= 0:
        return None
    return _pick(row, n, n * price, int(profit * n / units), True)


def candidates(rows: list[dict], horizon_h: float = 0) -> list[dict]:
    out = []
    for r in rows:
        if ONLY_CLEAR and not r.get("flip_ok"):
            continue
        if not (r.get("flip_units") and r.get("flip_cost") and (r.get("flip_profit") or 0) > 0):
            continue
        prob = r.get("flip_prob")
        if prob is None or prob < MIN_PROB:
            continue
        exit_h = r.get("flip_exit_h")
        if horizon_h and (exit_h is None or exit_h > horizon_h):
            continue
        out.append(r)
    return out


def _knapsack(items: list[dict], budget: int) -> list[dict]:
    """The items (pick dicts) with the highest total value whose cost fits."""
    if not items:
        return []
    if sum(i["pick_cost"] for i in items) <= budget:
        return list(items)
    step = max(1, math.ceil(budget / BUCKETS))
    cap = budget // step
    weights = [math.ceil(i["pick_cost"] / step) for i in items]
    best = [0.0] * (cap + 1)
    take = [bytearray(cap + 1) for _ in items]
    for n, (item, w) in enumerate(zip(items, weights)):
        v = item["pick_value"]
        for c in range(cap, w - 1, -1):
            if best[c - w] + v > best[c]:
                best[c] = best[c - w] + v
                take[n][c] = 1
    chosen, c = [], cap
    for n in range(len(items) - 1, -1, -1):
        if take[n][c]:
            chosen.append(items[n])
            c -= weights[n]
    chosen.reverse()
    return chosen


def select(rows: list[dict], budget: int, horizon_h: float = 0) -> Selection:
    """Pick flips for `budget` (copper). horizon_h: only flips expected to be
    sold within that many hours (0 = any)."""
    budget = max(0, int(budget or 0))
    pool = candidates(rows, horizon_h)
    sel = Selection(budget=budget, candidates=len(pool))
    if budget <= 0 or not pool:
        return sel
    limit = max(1, int(budget * min(max(ITEM_SHARE, 0.0), 1.0)))
    items = []
    for r in pool:
        whole = _whole(r)
        if whole is None:
            continue
        if whole["pick_cost"] <= limit:
            items.append(whole)
        elif ALLOW_PARTIAL:
            part = _part(r, limit)
            if part is not None:
                items.append(part)
    chosen = _knapsack(items, budget)
    spent = sum(p["pick_cost"] for p in chosen)
    have = {flip_key(p) for p in chosen}

    def density(p: dict) -> float:
        return p["pick_value"] / p["pick_cost"]

    # Gold left (rounding of the knapsack steps): whole flips first.
    for p in sorted((i for i in items if flip_key(i) not in have), key=density, reverse=True):
        if p["pick_cost"] <= budget - spent:
            chosen.append(p)
            have.add(flip_key(p))
            spent += p["pick_cost"]
    # Then a part of the best flip that did not fit.
    if ALLOW_PARTIAL:
        rest = sorted((i for i in items if flip_key(i) not in have), key=density, reverse=True)
        for p in rest:
            part = _part(p, min(limit, budget - spent))
            if part is not None:
                chosen.append(part)
                have.add(flip_key(part))
                spent += part["pick_cost"]
    chosen.sort(key=lambda p: p["pick_value"], reverse=True)
    sel.picks = chosen
    sel.cost = spent
    sel.profit = sum(p["pick_profit"] for p in chosen)
    return sel
