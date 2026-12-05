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
   flip win over a risky one that promises the same gold. With RISK_WEIGHT,
   the value also loses RISK_WEIGHT x the loss of the bad case (the average
   of the worst outcomes, CVaR, when it is a loss): two flips that make the
   same gold on average are ranked by how much they can lose.
3. No flip takes more than ITEM_SHARE of the budget. A flip that costs more
   is bought in part (ALLOW_PARTIAL): fewer units, paid at most "Pay at
   most" each, with its profit in proportion to the units (the cheapest
   units are the best ones, so this does not overstate it).
4. The set with the highest total value whose cost fits the budget is found
   with a 0/1 knapsack (dynamic programming over the budget in BUCKETS
   steps, costs rounded up so the budget is never exceeded). Gold left over
   is then filled with the best remaining flips by value per gold, whole
   first and in part last.
5. Few flips: buying and posting many small flips is work. Of the
   selections that keep at least 1 - FEW_ITEMS_LOSS of that best total value,
   the one with the fewest flips is taken (0 = off). It is found by making
   every flip pay a fixed penalty in the knapsack and raising the penalty
   (bisection) while the value kept is enough.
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
FEW_ITEMS_LOSS = 0.10
RISK_WEIGHT = 0.5     # F5: gold of value taken off per gold of bad case loss (CVaR)

SEARCH_STEPS = 10     # bisection steps of the search for the fewest flips
SEARCH_BUCKETS = 400  # budget steps of the knapsack during that search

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


def value(profit: float, prob: float | None, bad: float | None = None) -> float:
    """What a flip is worth to the picker: profit weighted by its chance,
    less RISK_WEIGHT x the loss of its bad case (F5)."""
    p = min(max(prob if prob is not None else 0.0, 0.0), 1.0)
    out = profit * (p ** PROB_WEIGHT if PROB_WEIGHT > 0 else 1.0)
    if RISK_WEIGHT > 0 and bad is not None and bad < 0:
        out -= RISK_WEIGHT * -bad
    return out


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
               pick_value=value(profit, row.get("flip_prob"), _bad(row, units)))
    return out


def _bad(row: dict, units: int) -> float | None:
    """The flip's bad case (CVaR) for `units` of its units."""
    bad, all_units = row.get("flip_cvar"), int(row.get("flip_units") or 0)
    if bad is None or all_units <= 0:
        return None
    return bad * units / all_units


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


def _knapsack(items: list[dict], budget: int, penalty: float = 0.0,
              buckets: int = BUCKETS) -> list[dict]:
    """The items (pick dicts) with the highest total value whose cost fits.
    penalty: value every item taken must pay (fewer, bigger flips)."""
    items = [i for i in items if i["pick_value"] > penalty]
    if not items:
        return []
    if sum(i["pick_cost"] for i in items) <= budget:
        return list(items)
    step = max(1, math.ceil(budget / buckets))
    cap = budget // step
    weights = [math.ceil(i["pick_cost"] / step) for i in items]
    best = [0.0] * (cap + 1)
    take = [bytearray(cap + 1) for _ in items]
    for n, (item, w) in enumerate(zip(items, weights)):
        v = item["pick_value"] - penalty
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


def _density(p: dict) -> float:
    return p["pick_value"] / p["pick_cost"]


def _solve(items: list[dict], budget: int, limit: int, penalty: float = 0.0,
           buckets: int = BUCKETS) -> list[dict]:
    """Knapsack, then the gold left filled with the flips worth more than
    the penalty: whole ones first, then a part of the best that did not fit."""
    chosen = _knapsack(items, budget, penalty, buckets)
    spent = sum(p["pick_cost"] for p in chosen)
    have = {flip_key(p) for p in chosen}
    rest = sorted((i for i in items if flip_key(i) not in have), key=_density, reverse=True)
    for p in rest:
        if p["pick_cost"] <= budget - spent and p["pick_value"] > penalty:
            chosen.append(p)
            have.add(flip_key(p))
            spent += p["pick_cost"]
    if ALLOW_PARTIAL:
        for p in rest:
            if flip_key(p) in have:
                continue
            part = _part(p, min(limit, budget - spent))
            if part is not None and part["pick_value"] > penalty:
                chosen.append(part)
                have.add(flip_key(part))
                spent += part["pick_cost"]
    return chosen


def _total(picks: list[dict]) -> float:
    return sum(p["pick_value"] for p in picks)


def _fewest(items: list[dict], budget: int, limit: int, base: list[dict]) -> list[dict]:
    """The selection with the fewest flips that keeps at least 1 - FEW_ITEMS_LOSS
    of the value of `base` (the best selection). Every flip taken must pay a
    fixed penalty; the highest penalty that still keeps that value is found by
    bisection, which swaps many small flips for a few big ones."""
    need = (1 - min(max(FEW_ITEMS_LOSS, 0.0), 1.0)) * _total(base)
    best = base
    lo, hi = 0.0, max(i["pick_value"] for i in items)
    for _ in range(SEARCH_STEPS):
        mid = (lo + hi) / 2
        trial = _solve(items, budget, limit, mid, SEARCH_BUCKETS)
        if trial and _total(trial) >= need:
            lo = mid
            if (len(trial), -_total(trial)) < (len(best), -_total(best)):
                best = trial
        else:
            hi = mid
    if best is not base and lo > 0:
        fine = _solve(items, budget, limit, lo)     # same penalty, full precision
        if fine and _total(fine) >= need and \
                (len(fine), -_total(fine)) < (len(best), -_total(best)):
            best = fine
    return best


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
    chosen = _solve(items, budget, limit)
    if FEW_ITEMS_LOSS > 0 and len(chosen) > 1:
        chosen = _fewest(items, budget, limit, chosen)
    chosen.sort(key=lambda p: p["pick_value"], reverse=True)
    sel.picks = chosen
    sel.cost = sum(p["pick_cost"] for p in chosen)
    sel.profit = sum(p["pick_profit"] for p in chosen)
    return sel
