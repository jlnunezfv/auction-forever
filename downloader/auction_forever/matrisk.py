"""Material price risk: how much the prices of reagents (and of what you make)
swing, and what that does to the profit of crafting and of the Crafting
Shuffle (section 20 of Formulas & methodology).

The prices of crafting materials move a lot from day to day. Measured on the
home auction house (14 days, December 2026): the lowest price of a reagent
moves about 17 % from one day to the next (median), the lowest price of a
day is often half of its highest, and the moves come back: 95 % of the
reagents of known recipes have a negative day-to-day autocorrelation, and a
gap to the usual price (in log terms) keeps about 71 % of its size after a
day. A profit worked
out with today's cheapest units is therefore one draw: a third of the
shuffles that paid on the last day paid on fewer than half of the days.

For every item the app reads the daily lowest prices of the last DAYS days
(kpi_price_daily, the auction houses of your market: your home house) and
keeps:

  usual price  m     = median of the daily prices (each day: geometric mean
                       of the lowest price of every scan of the day)
  volatility   sigma = 1.4826 x median |ln(daily price / m)|   (robust
                       standard deviation of the log price around m), at
                       least MIN_VOL; DEFAULT_VOL when it has fewer than
                       MIN_DAYS days
  gap          g     = ln(lowest price now / m)

Prices drift back to m: after t days a gap g is expected to be REVERSION^t x g
and the spread of the price around that is sigma x sqrt(1 - REVERSION^(2 t))
(an AR(1) process of the log price). With t = BUY_DAYS for the reagents
(the time until you have bought them) and t = SELL_DAYS for what you make
(the time until it is sold):

  expected cost of a reagent  = cost now x exp((REVERSION^BUY_DAYS - 1) x g)
  its spread (gold)           = expected cost x sigma x sqrt(1 - REVERSION^(2 BUY_DAYS))
  cost spread  sd_C           = sqrt(sum sd_i^2 + MAT_CORR x sum_{i != j} sd_i sd_j)
  value spread sd_V           = value x sigma_out x sqrt(1 - REVERSION^(2 SELL_DAYS))
  expected profit             = value - expected cost
  profit spread               = sqrt(sd_V^2 + sd_C^2 - 2 rho sd_V sd_C)
  chance of a profit          = Phi(expected profit / profit spread)
  profit at CONFIDENCE        = expected profit - z(CONFIDENCE) x profit spread

rho is VALUE_CORR for crafting (selling the item) and SHUFFLE_CORR for the
Crafting Shuffle (disenchanting materials move with the reagents more).
Reagents bought from a vendor and reagents you hold have no price risk.
"""

from __future__ import annotations

import math
import sqlite3
from dataclasses import dataclass
from statistics import NormalDist, median

# -- settings (tuning.py, group "craft") --------------------------------------------------
ENABLED = True          # show the price risk (profit at the confidence, chance, buy timing)
DAYS = 14               # days of daily prices read for the usual price and the volatility
MIN_DAYS = 5            # days an item needs for its own volatility
DEFAULT_VOL = 0.15      # volatility of an item with fewer days (measured median 0.14)
MIN_VOL = 0.02          # lowest volatility used for an item with history
REVERSION = 0.70        # share of today's gap to the usual price left after one day
BUY_DAYS = 1.0          # days until the reagents are bought (0 = bought now at the book)
SELL_DAYS = 2.0         # days until what you make is sold
MAT_CORR = 0.15         # correlation of the price moves of two reagents
VALUE_CORR = 0.30       # correlation of the reagents' cost and the crafted item's price
SHUFFLE_CORR = 0.45     # correlation of the reagents' cost and the disenchanting materials
CONFIDENCE = 0.80       # "profit at 80 %": the profit reached with this chance
BAND = 0.10             # now vs usual beyond +/- this: cheap now / expensive now
CAP_BUY = True          # Broker Buy limit of a reagent at most its usual price x (1 + CAP)
CAP = 0.15


@dataclass
class Vol:
    """The price history of one item."""
    usual: float | None      # m: median daily price
    sigma: float             # volatility of the log price around m
    days: int                # days with a price
    own: bool                # sigma from the item's own history (else DEFAULT_VOL)


def history(conn: sqlite3.Connection, region: str, houses: list[int], item_ids,
            days: int | None = None) -> dict[int, list[float]]:
    """{item_id: [daily price, oldest first]} of the last `days` days: each day
    the geometric mean of the lowest price of every scan, the houses
    together (plain items, suffix '')."""
    days = int(days or DAYS)
    ids = sorted({int(i) for i in item_ids if i})
    out: dict[int, list[float]] = {}
    if not ids or not houses:
        return out
    hs = ",".join(str(int(h)) for h in houses)
    try:
        last = conn.execute(f"SELECT MAX(day) FROM kpi_price_daily WHERE region = ? AND"
                            f" house_id IN ({hs})", (region,)).fetchone()[0]
    except sqlite3.OperationalError:  # no statistics yet
        return out
    if last is None:
        return out
    since = last - days + 1
    acc: dict[int, dict[int, list]] = {}
    for start in range(0, len(ids), 400):
        chunk = ids[start:start + 400]
        marks = ",".join("?" * len(chunk))
        for item, day, sum_log, n in conn.execute(
                "SELECT item_id, day, sum_log, n FROM kpi_price_daily WHERE region = ?"
                f" AND house_id IN ({hs}) AND suffix = '' AND day >= ? AND item_id IN ({marks})",
                (region, since, *chunk)):
            if not n:
                continue
            a = acc.setdefault(item, {}).setdefault(day, [0.0, 0])
            a[0] += sum_log
            a[1] += n
    for item, by_day in acc.items():
        out[item] = [math.exp(s / n) for _d, (s, n) in sorted(by_day.items()) if n]
    return out


def vol(prices: list[float] | None) -> Vol:
    """Usual price and volatility of a list of daily prices."""
    prices = [p for p in prices or [] if p and p > 0]
    if not prices:
        return Vol(None, DEFAULT_VOL, 0, False)
    m = median(prices)
    if len(prices) < MIN_DAYS:
        return Vol(m, DEFAULT_VOL, len(prices), False)
    mad = median(abs(math.log(p / m)) for p in prices)
    return Vol(m, max(MIN_VOL, 1.4826 * mad), len(prices), True)


def load(conn: sqlite3.Connection, region: str, houses: list[int], item_ids) -> dict[int, Vol]:
    return {item: vol(prices) for item, prices in history(conn, region, houses,
                                                          item_ids).items()}


def left(days: float) -> float:
    """Share of a gap to the usual price left after `days` days."""
    return REVERSION ** max(0.0, float(days))


def spread(days: float) -> float:
    """Spread (as a share of sigma) of a price `days` days ahead."""
    return math.sqrt(max(0.0, 1 - REVERSION ** (2 * max(0.0, float(days)))))


def z(conf: float | None = None) -> float:
    c = min(0.999, max(0.5, float(conf if conf is not None else CONFIDENCE)))
    return NormalDist().inv_cdf(c)


def gap(now: float | None, v: Vol | None) -> float | None:
    """ln(price now / usual price), None without both."""
    if not now or not v or not v.usual:
        return None
    return math.log(now / v.usual)


def reagent(cost_now: float, now: float | None, v: Vol | None,
            days: float | None = None) -> tuple[float, float]:
    """(expected cost, spread in gold) of a reagent bought from the auction
    house `days` days from now (BUY_DAYS), its cost now `cost_now` and its
    cheapest unit now `now`."""
    days = BUY_DAYS if days is None else days
    sigma = v.sigma if v else DEFAULT_VOL
    g = gap(now, v)
    expected = cost_now * math.exp((left(days) - 1) * g) if g is not None else cost_now
    return expected, expected * sigma * spread(days)


def combine(sds: list[float], corr: float | None = None) -> float:
    """Spread of a sum of amounts with spreads `sds` and one correlation."""
    corr = MAT_CORR if corr is None else corr
    total = sum(sds)
    squares = sum(s * s for s in sds)
    var = squares + corr * (total * total - squares)
    return math.sqrt(max(0.0, var))


@dataclass
class Risk:
    expected_cost: float
    cost_sd: float
    value: float
    value_sd: float
    profit: float            # expected profit
    sd: float                # profit spread
    chance: float            # chance the profit is above 0
    at_conf: float           # profit reached with chance CONFIDENCE


def profit(value: float, value_sd: float, expected_cost: float, cost_sd: float,
           corr: float) -> Risk:
    e = value - expected_cost
    var = value_sd ** 2 + cost_sd ** 2 - 2 * corr * value_sd * cost_sd
    sd = math.sqrt(max(0.0, var))
    if sd > 0:
        chance = NormalDist().cdf(e / sd)
    else:
        chance = 1.0 if e > 0 else 0.0
    return Risk(expected_cost, cost_sd, value, value_sd, e, sd, chance, e - z() * sd)


def advice(g: float | None) -> str:
    """Buy timing of a reagent from its gap to the usual price."""
    if g is None:
        return ""
    rel = math.exp(g) - 1
    if rel <= -BAND:
        return "Cheap now: buy"
    if rel >= BAND:
        return "Expensive now: wait"
    return "Usual price"


def half_life() -> float | None:
    """Days until half of a gap to the usual price is gone."""
    if not 0 < REVERSION < 1:
        return None
    return math.log(0.5) / math.log(REVERSION)


def cap(v: Vol | None) -> float | None:
    """Most to pay for a reagent in Broker Buy (CAP_BUY): the usual price plus
    CAP, for an item with its own history; None = no cap."""
    if not CAP_BUY or not v or not v.own or not v.usual:
        return None
    return v.usual * (1 + CAP)
