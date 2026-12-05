"""Quant review 9: price, listing time and waiting decided together by
dynamic programming (Formulas & methodology, section 16).

For an item you hold or sell, time runs in steps of STEP_H hours up to
HORIZON_H. At each step you either post the stack at a price p for a
listing time L, or wait one step. The value of holding the stack at time t:

    V(T)  = salvage (SALVAGE x the sell floor, after the cut)
    post  = P_t(p, L) x p (1 - cut) x (1 - c t_sold)
            + (1 - P_t(p, L)) x [V(t + L) (1 - c L) - d L]
    wait  = V(t + STEP_H) (1 - c STEP_H)
    V(t)  = max(wait, best post)

P_t is the chance of the sell-time model for a post made t hours from now
(past windows that start at that hour of the day: busy and quiet hours),
c = CARRY_RATE_DAY / 24 the cost of an hour of holding (gold tied up, risk),
d the deposit per unit and listing hour (lost when it does not sell), t_sold
about half the listing. The plan is the first post on the best path:
dp_price, dp_listing, dp_wait_h (hours to wait before it, 0 = now) and
dp_value (V(0) per unit). Run for the items you hold, list or posted in the
last 30 days (SCOPE 1) or for every item (SCOPE 2, slow).
"""

from __future__ import annotations

from dataclasses import dataclass

from . import sellmodel as sm

# Settings (tuning.py, Duration and timing)
SCOPE = 1                # 0 off, 1 your items, 2 every item
HORIZON_H = 72           # hours planned ahead
STEP_H = 2               # hours between two decisions
CARRY_RATE_DAY = 0.01    # cost of holding a day (share of the value)
SALVAGE = 0.85           # value left at the end: this share of the sell floor


@dataclass
class Plan:
    price: int | None
    listing: int | None
    wait_h: int
    value: float


def plan(models_at, qty: float, prices: list[int], cut: float, deposit_h: float,
         salvage_unit: float) -> Plan | None:
    """models_at(hours_ahead) -> sellmodel.Model of a post made then (the
    caller caches them by hour of the day). Values are per unit."""
    prices = sorted({int(p) for p in prices if p and p > 0})
    if not prices:
        return None
    c = CARRY_RATE_DAY / 24
    steps = list(range(0, int(HORIZON_H) + 1, int(STEP_H)))
    end = steps[-1]
    value = {end: salvage_unit}
    action: dict = {end: None}
    for t in reversed(steps[:-1]):
        nxt = t + STEP_H
        best_v = value[nxt] * (1 - c * STEP_H)
        best_a = None
        model = models_at(t)
        for L in sm.LISTINGS:
            after = value.get(t + L, salvage_unit) if t + L <= end else salvage_unit
            for p in prices:
                prob = model.prob(p, qty, L)
                v = (prob * p * (1 - cut) * (1 - c * L / 2)
                     + (1 - prob) * (after * (1 - c * L) - deposit_h * L))
                if v > best_v:
                    best_v, best_a = v, (p, L)
        value[t], action[t] = best_v, best_a
    t = 0
    while t < end and action.get(t) is None:
        t += STEP_H
    first = action.get(t)
    if first is None:
        return Plan(None, None, end, value[0])
    return Plan(first[0], first[1], t, value[0])


def fields(model: sm.Model, k: dict, qty: float, prices: list[int], cut: float,
           deposit_h: float) -> dict:
    """The dp_* columns of one item."""
    from .selltiming import shifted
    cache: dict = {}

    def at(hours: int) -> sm.Model:
        key = hours % 24
        m = cache.get(key)
        if m is None:
            m = cache[key] = model if key == 0 else shifted(model, key)
        return m
    floor = k.get("sell_floor") or k.get("p25") or k.get("p50") or 0
    low = sm.market_low(model)
    bound = max(k.get("sell_floor") or 0, low or 0)
    cands = [p for p in prices if p and p >= bound] or [p for p in prices if p]
    p = plan(at, qty, cands, cut, deposit_h, SALVAGE * floor * (1 - cut))
    if p is None:
        return {}
    return {"dp_price": p.price, "dp_listing": p.listing, "dp_wait_h": p.wait_h,
            "dp_value": p.value}
