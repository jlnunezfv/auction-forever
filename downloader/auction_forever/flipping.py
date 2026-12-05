"""Flipping: buying listings below their fair value to post them again
(Formulas & methodology, 12.12).

For one item in one market, given its sell-time model (sellmodel.Model, with
its corrections), its order book and its price history:

1. Fair value (local-level Kalman filter on the log of the lowest price per
   hour, or per day for items with a suffix): the level mu and its spread
   sigma. z = (ln buy price - mu) / sigma, buy price = average price of the
   few cheapest units (no bait).
2. Mean reversion: an AR(1) on the gaps to the fair value gives the
   half-life of a gap, -ln 2 / ln phi. Prices that do not come back (half-life
   too long, or a falling price: regime change down) are no deal.
3. Book sweep: buy the cheapest price levels one by one while the expected
   profit grows, never more than DEMAND_SHARE of a usual day of sales nor
   more money than the capital limits allow. The resale price is the price
   that sells the whole lot within HORIZON hours with the target chance,
   computed with the bought units removed from the queue.
4. Risk: the past windows of the model are the scenarios; the bad case
   (CVaR) is the mean result of the worst CVAR_Q of them. Size: a fraction of
   the Kelly bet, f = KELLY_FRACTION (p g - (1 - p) l) / (g l).
5. Score: expected profit per hour of exit, halved when one seller holds more
   than CONCENTRATION of the units listed (walls get reset).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from . import sellmodel as sm

# Settings (tuning.py)
Z_MIN = 2.0
MIN_ROI = 0.10
MIN_PROFIT = 10000
MAX_HALF_LIFE_H = 48.0
HORIZON = 24
DEMAND_SHARE = 0.30
CAPITAL = 0
KELLY_FRACTION = 0.25
MAX_ITEM_SHARE = 0.25
CVAR_Q = 0.10
CONCENTRATION = 0.50
FAIR_DAYS = 30
UNSOLD_VALUE = 0.85
VENDOR_MIN_PROFIT = 100
SPREAD_MIN_ROI = 0.15
EXCLUDE_EVENTS = True
AUTO_BUY_LIST = True

MAX_LEVELS = 40       # price levels of the book tried in the sweep
# 2026-12 review
CAPITAL_AUTO = True   # F2: capital 0 = your gold + holdings (Portfolio), when known
AUTO_CAPITAL = 0      # F2: that amount, set at each statistics run (copper)
FILL = True           # F1: weigh flips by the share still there when you came to buy
FILL_PRIOR = 4.0      # F1: weight (tries) of the share of every flip of the market
FILL_DAYS = 30        # F1: days of Broker Buy searches counted
FAIR_ROBUST = True    # F4: drop one-off bait dips before the fair value (Hampel filter)
FAIR_HAMPEL_WINDOW = 3  # F4: neighbours each side compared
FAIR_HAMPEL_K = 3.0   # F4: robust deviations that count as a dip


def capital() -> int:
    """F2: the flip capital in use: the one typed in Settings, else (with
    CAPITAL_AUTO) your gold and holdings from the Portfolio, else 0 (no limit)."""
    if CAPITAL:
        return int(CAPITAL)
    return int(AUTO_CAPITAL) if CAPITAL_AUTO else 0


# ---------------------------------------------------------------- fair value
@dataclass
class Fair:
    level: float          # ln price
    sigma: float          # sd of one observation around the level (ln)
    half_life_h: float | None
    points: int

    @property
    def price(self) -> int:
        return int(round(math.exp(self.level)))

    def z(self, price: float) -> float | None:
        if not price or self.sigma <= 0:
            return None
        return (math.log(price) - self.level) / self.sigma


DRIFT_HOURS = 168.0   # the fair value may drift by one noise sd in about a week


def kalman_level(series: list[float], step_hours: float = 1.0
                 ) -> tuple[list[float], float, float, float]:
    """Local-level model y_t = mu_t + e (var R), mu_t = mu_{t-1} + n (var Q).
    R from the robust spread of y around its rolling median (1.4826 MAD), Q =
    R x step / DRIFT_HOURS: the level follows lasting moves (days) but not
    the hourly noise or the short dips a flipper buys. Returns (filtered
    levels, last variance P, Q, R)."""
    n = len(series)
    if n < 3:
        return list(series), 0.0, 0.0, 0.0
    half = max(2, int(round(12 / step_hours)) if step_hours < 12 else 2)
    resid = [series[i] - sm.median(series[max(0, i - half): i + half + 1]) for i in range(n)]
    r = max((1.4826 * (sm.mad(resid) or 0.0)) ** 2, 1e-6)
    q = r * step_hours / DRIFT_HOURS
    mu, p = sm.median(series[: min(2 * half + 1, n)]), r
    out = []
    for y in series:
        p += q
        k = p / (p + r)
        mu += k * (y - mu)
        p *= 1 - k
        out.append(mu)
    return out, p, q, r


def ar1_half_life(gaps: list[float], step_hours: float) -> float | None:
    """Half-life (hours) of the gaps to the fair value: gap_t = phi gap_t-1 + e."""
    if len(gaps) < 8:
        return None
    x, y = gaps[:-1], gaps[1:]
    sxx = sum(v * v for v in x)
    if sxx <= 0:
        return None
    phi = sum(a * b for a, b in zip(x, y)) / sxx
    if phi <= 0:
        return step_hours / 2      # gone within one step
    if phi >= 1:
        return math.inf
    return -math.log(2) / math.log(phi) * step_hours


def hampel(ys: list[float], half: int, k: float) -> list[float]:
    """F4: replace a point that is more than k robust deviations (1.4826 MAD)
    away from the median of its neighbours (half points each side) by that
    median. A bait listing that held the lowest price for an hour or two
    no longer pulls the fair value down."""
    if half <= 0 or k <= 0 or len(ys) < 3:
        return list(ys)
    out = list(ys)
    n = len(ys)
    for i in range(n):
        w = sorted(ys[max(0, i - half):min(n, i + half + 1)])
        med = w[len(w) // 2] if len(w) % 2 else (w[len(w) // 2 - 1] + w[len(w) // 2]) / 2
        dev = sorted(abs(v - med) for v in w)
        mad = dev[len(dev) // 2] * 1.4826
        if abs(ys[i] - med) > k * max(mad, 0.02):
            out[i] = med
    return out


def fair_value(points: list[tuple[int, float]], step_hours: float) -> Fair | None:
    """points: (time index, price) in order (hours or days)."""
    ys = [math.log(p) for _, p in points if p and p > 0]
    if len(ys) < 5:
        return None
    if FAIR_ROBUST:
        ys = hampel(ys, FAIR_HAMPEL_WINDOW, FAIR_HAMPEL_K)
    levels, p_last, q, r = kalman_level(ys, step_hours)
    gaps = [y - m for y, m in zip(ys, levels)]
    sigma = math.sqrt(p_last + q + r)
    return Fair(levels[-1], sigma, ar1_half_life(gaps, step_hours), len(ys))


# ---------------------------------------------------------------- the sweep
@dataclass
class Flip:
    units: int = 0
    max_buy: int | None = None
    cost: int = 0
    resell: int | None = None
    prob: float | None = None
    profit: int = 0
    roi: float | None = None
    exit_h: float | None = None
    cvar: int | None = None
    kelly: float | None = None
    score: float | None = None
    fill: float | None = None       # F1: share still there when you came to buy
    ok: bool = False
    why: list = field(default_factory=list)


def _resale(model: sm.Model, qty: int, bought: dict, cands: list[int], target: float,
            floor_after: int) -> tuple[int | None, float]:
    above = [c for c in cands if c > floor_after]
    return model.best_price(qty, HORIZON, above, target, exclude=bought)


def _outcome(model: sm.Model, price: int, qty: int, bought: dict, cost: int, cut: float,
             unsold_unit: float, deposit: float) -> tuple[list, float]:
    """Per window (scenario): (profit, weight); and the raw share sold."""
    ws = model.windows(HORIZON)
    need = model.book.ahead(price, bought) + qty
    left = model.left(HORIZON, sm.r_bucket(price, model.p50))
    sold_value = qty * price * (1 - cut) - cost
    unsold_value = qty * unsold_unit - deposit - cost
    # sold: units bought - units posted cheaper >= need (the model's own lists)
    return [(sold_value if x >= need else unsold_value, w)
            for x, w in zip(left, ws.weights)], 0.0


def cvar(outcomes: list[tuple[float, float]], q: float) -> float | None:
    if not outcomes:
        return None
    total = sum(w for _, w in outcomes)
    if total <= 0:
        return None
    acc = s = 0.0
    for v, w in sorted(outcomes):
        take = min(w, q * total - acc)
        if take <= 0:
            break
        acc += take
        s += v * take
    return s / acc if acc else None


def kelly(p: float, gain: float, loss: float) -> float | None:
    """Kelly fraction of a bet that wins `gain` (share of the stake) with
    chance p and loses `loss` otherwise."""
    if gain <= 0 or loss <= 0:
        return None
    return (p * gain - (1 - p) * loss) / (gain * loss)


def sweep(model: sm.Model, book: dict, pct: dict, k: dict, cut: float,
          target: float, deposit_h: float = 0.0, cap_money: float | None = None) -> Flip:
    """The best number of the cheapest units to buy and post again."""
    f = Flip()
    demand = model.demand_quantiles(HORIZON)[1] or 0
    max_units = max(1, int(DEMAND_SHARE * demand)) if demand else 0
    if not max_units:
        f.why.append("no usual demand")
        return f
    floor = k.get("floor_price") or pct.get("p25") or 0
    day_demand = model.demand_quantiles(24)[1] if model.windows(24) else None
    p24 = k.get("price_24h_80") or k.get("p50") or floor

    def unsold_per_unit(units: int) -> float:
        # F3: the liquidation value of the lot, per unit (UNSOLD_VALUE of it)
        return UNSOLD_VALUE * sm.liquidation_value(units, p24, floor, day_demand, cut) \
            / max(1, units)
    cands = sm.candidates(model.book, list(pct.values()), pct.get("p90"))
    levels = sorted(p for p, u in book.items() if u > 0)[:MAX_LEVELS]
    bought: dict = {}
    units = cost = 0
    best = None
    for price in levels:
        take = min(book[price], max_units - units)
        if take <= 0:
            break
        if cap_money is not None and cost + take * price > cap_money:
            take = int((cap_money - cost) // price)
            if take <= 0:
                break
        bought[price] = bought.get(price, 0) + take
        units += take
        cost += take * price
        resell, prob = _resale(model, units, bought, cands, target, price)
        if resell is None:
            continue
        if price > resell * (1 - cut) / (1 + MIN_ROI):
            break  # the units of this level would not pay their return: stop
        dep = deposit_h * HORIZON * units
        unsold_unit = unsold_per_unit(units)
        profit = prob * units * resell * (1 - cut) + (1 - prob) * (units * unsold_unit - dep) \
            - cost
        if best is None or profit > best[0]:
            best = (profit, dict(bought), units, cost, price, resell, prob)
        if take < book[price]:
            break  # limit reached inside this level
    if best is None:
        f.why.append("no price sells the lot in time")
        return f
    profit, bought, units, cost, max_buy, resell, prob = best
    unsold_unit = unsold_per_unit(units)
    f.units, f.cost, f.max_buy, f.resell, f.prob = units, int(cost), max_buy, resell, prob
    f.profit = int(round(profit))
    f.roi = profit / cost if cost else None
    f.exit_h = model.eta(resell, units, HORIZON) or float(HORIZON)
    outs, _ = _outcome(model, resell, units, bought, cost, cut, unsold_unit,
                       deposit_h * HORIZON * units)
    c = cvar(outs, CVAR_Q)
    f.cvar = int(round(c)) if c is not None else None
    gain = (units * resell * (1 - cut) - cost) / cost if cost else 0
    loss = -(units * unsold_unit - deposit_h * HORIZON * units - cost) / cost if cost else 0
    kf = kelly(prob, gain, loss)
    f.kelly = KELLY_FRACTION * kf if kf is not None else None
    return f


def analyse(model: sm.Model, book: dict, pct: dict, k: dict, cut: float, target: float,
            fair: Fair | None, top1_share: float | None, deposit_h: float = 0.0,
            fill: float | None = None) -> Flip:
    """The whole check of one item (fills k-ready fields through to_fields).
    fill: F1, the share of this item's flips still there when you came to buy."""
    cap = None
    money = capital()
    if money:
        cap = MAX_ITEM_SHARE * money
    f = sweep(model, book, pct, k, cut, target, deposit_h, cap)
    if money and f.kelly is not None and f.units:
        size = max(0.0, f.kelly) * money
        if size < f.cost:
            f2 = sweep(model, book, pct, k, cut, target, deposit_h, min(cap or size, size))
            if f2.units:
                f2.why = f.why
                f2.kelly = f.kelly
                f = f2
            else:
                f.why.append("Kelly size too small for one unit")
    buy = k.get("buy_vwap") or k.get("min_price_now")
    z = fair.z(buy) if fair and buy else None
    why = list(f.why)
    if z is None:
        why.append("no fair value yet")
    elif z > -Z_MIN:
        why.append(f"only {z:.1f} sd under fair value")
    if fair and fair.half_life_h is not None and fair.half_life_h > MAX_HALF_LIFE_H:
        why.append("price gaps do not close fast" if math.isfinite(fair.half_life_h)
                   else "price does not come back")
    if k.get("regime_change") == -1:
        why.append("falling price (regime change)")
    if f.units:
        if f.profit < MIN_PROFIT:
            why.append("profit too small")
        if f.roi is None or f.roi < MIN_ROI:
            why.append("return too small")
    penalty = 0.5 if top1_share is not None and top1_share > CONCENTRATION else 0.0
    if penalty:
        why.append("one seller holds most units")
    f.fill = fill if FILL and fill is not None else None
    if f.units and f.exit_h:
        f.score = f.profit / max(1.0, f.exit_h) * (1 - penalty) * (f.fill if f.fill else 1.0)
    f.ok = bool(f.units) and not [w for w in why if w != "one seller holds most units"]
    f.why = why
    return f


def to_fields(f: Flip, fair: Fair | None, z: float | None) -> dict:
    return {
        "fair_value": fair.price if fair else None,
        "fair_sigma": fair.sigma if fair else None,
        "flip_z": z,
        "half_life_h": (fair.half_life_h if fair and fair.half_life_h is not None
                        and math.isfinite(fair.half_life_h) else None),
        "flip_units": f.units or None, "flip_max_buy": f.max_buy, "flip_cost": f.cost or None,
        "flip_resell": f.resell, "flip_prob": f.prob, "flip_profit": f.profit if f.units else None,
        "flip_roi": f.roi, "flip_exit_h": f.exit_h, "flip_cvar": f.cvar, "flip_kelly": f.kelly,
        "flip_score": f.score, "flip_ok": int(f.ok), "flip_why": "; ".join(f.why),
        "flip_fill": f.fill,
    }


def is_candidate(k: dict, fair: Fair | None) -> bool:
    """Cheap first test before the sweep: the buy price is under the fair
    value by at least half the z needed, or under the min price (P25)."""
    buy = k.get("buy_vwap") or k.get("min_price_now")
    if not buy:
        return False
    if fair is not None:
        z = fair.z(buy)
        if z is not None and z <= -Z_MIN / 2:
            return True
    floor = k.get("floor_price")
    return bool(floor and buy < floor)


def fill_rates(conn, region: str, market: str, now: int) -> dict:
    """F1: {(item_id, suffix): share of the Broker Buy searches of the item
    that found it still for sale under the limit}, each item pulled toward
    the share of the whole market with FILL_PRIOR searches of weight.
    Searches of the last FILL_DAYS days; 'none' (no answer) is left out."""
    try:
        rows = conn.execute(
            "SELECT item_id, suffix, SUM(result IN ('there', 'bought')), COUNT(*) FROM my_buy_tries"
            " WHERE region=? AND (market=? OR market IS NULL) AND tried_at >= ?"
            " AND result != 'none' GROUP BY 1, 2",
            (region, market, now - int(FILL_DAYS * 86400))).fetchall()
    except Exception:
        return {}
    hits = sum(r[2] or 0 for r in rows)
    tries = sum(r[3] for r in rows)
    if not tries:
        return {}
    base = hits / tries
    out = {(item, sfx or ""): ((h or 0) + FILL_PRIOR * base) / (n + FILL_PRIOR)
           for item, sfx, h, n in rows}
    out[None] = base   # the market's share: items never searched
    return out


def vendor(book: dict, sell_price: int | None) -> tuple[int, int]:
    """(units, profit) of the listings below what a vendor pays (each unit
    bought at p and sold to a vendor at sell_price)."""
    if not sell_price:
        return 0, 0
    units = profit = 0
    for p in sorted(book):
        gain = sell_price - p
        if gain < VENDOR_MIN_PROFIT:
            break
        units += book[p]
        profit += book[p] * gain
    return units, profit
