"""Auction duration and the best moment to sell (Formulas & methodology
(methodology.py) section 13).

Three answers for every item, next to its 2 / 8 / 24 h prices (sellmodel.py):

1. Duration (13.1). For a price p, each listing time L of the game
   (sellmodel.LISTINGS) is a cycle that is repeated until the stack sells.
   With P_L = chance to sell within L at p (the sell-time model):

       expected re-posts      E_L = (1 - P_L) / P_L
       expected cost          C_L = E_L x (d L + c p)
       duration               argmin_L C_L, the shortest within DURATION_TIE x p

   d = deposit per unit and listing hour (lost when it expires; the game
   gives it back with a sale), c = REPOST_COST (the effort of collecting and
   posting again, and the risk of a stale price). A longer listing always
   sells more often at the same price, so the shorter one wins only when the
   difference is small (it keeps the price fresh).

2. Sell now or wait (13.2). The price of the plan horizon (PLAN_HORIZON,
   8 h by default: the price that sells within 8 h with the chance aimed
   at) is searched again as if the auction were posted later today: the
   model is run with past windows that start at that hour of the day (busy
   hours bring buyers and sellers, both counted). Days ahead use the daily
   lowest price: the return toward its usual level (half-life of the gaps,
   flipping.py) or, without it, a damped 7-day trend, plus the weekday
   effect when it repeats. Each option is worth

       gain(t) = ln(p_t / p_now) - WAIT_COST_DAY x t / 24 h

   and waiting is advised when the best gain is at least WAIT_MIN_GAIN.
   When nothing sells above the min price now, the advice is to wait until
   the cheaper units ahead are bought (units / sales per hour).

3. Your unsold auctions (13.3). Per item, the mailbox results (sold /
   expired / cancelled) of the last OWN_DAYS days: how many auctions came
   back unsold, and how many in a row since the last sale. From STUCK_AFTER
   in a row the advice is to sell now at the faster (2 h) price instead of
   waiting again.
"""

from __future__ import annotations

import math
import sqlite3
from dataclasses import dataclass, field

from . import sellmodel as sm

# Settings (tuning.py, tab "Duration and timing")
PLAN_HORIZON = 8          # hours: the price the timing advice is about
REPOST_COST = 0.01        # share of the price: effort and risk of posting again
DURATION_TIE = 0.005      # share of the price: costs this close count as equal
TIMING = True             # give the sell now / wait advice
WAIT_MIN_GAIN = 0.05      # wait only for at least this gain (log price, ~5 %)
WAIT_COST_DAY = 0.01      # cost of waiting a day (gold tied up, the market may move)
SLOT_STEP_H = 3           # later today: starts tried every this many hours
MAX_WAIT_DAYS = 3         # days ahead looked at
TREND_TRUST = 0.5         # share of the 7-day trend expected to go on
WEEKDAY_WEEKS = 4         # weeks of daily prices needed for a weekday effect
WEEKDAY_AGREE = 0.75      # share of those weeks with the same sign
WEEKDAY_MIN = 0.03        # smallest weekday effect used
STUCK_AFTER = 2           # unsold auctions in a row before "sell faster"
QUEUE_MAX_H = 72          # longest wait for the cheaper units to be bought
QUEUE_RECHECK_H = 6       # wait shown when the time cannot be counted (no sales rate,
                          # or nothing listed under the floor): check again then
OWN_DAYS = 60             # days of mailbox results counted
RESERVE_DAYS = 3          # P4: days of holding looked at for the reserve price
RESERVE_CARRY_DAY = 0.02  # P4: cost of holding an item a day (share of its price)
RESERVE_SALES_ANCHOR = True  # P4: the usual level is the sales fair value, not the usual
                             # cheapest listing (a lone dear listing is not a price)
RESERVE_CAP_Q = 75        # P4: reserve at most this percentile of the sales (or the
                          # price now when higher); 0 = no cap


# ---------------------------------------------------------------- 13.1 duration
@dataclass
class ListingChoice:
    hours: int                                    # recommended listing time
    prob: float | None = None                     # chance to sell within it
    reposts: float | None = None                  # expected re-posts until sold
    cost: float | None = None                     # expected cost per unit (copper)
    options: dict = field(default_factory=dict)   # L -> (P_L, E_L, C_L)


def choose_listing(model: sm.Model, price: int, qty: float, deposit_h: float = 0.0,
                   listings=None) -> ListingChoice:
    """13.1: the listing time with the lowest expected cost of re-posting."""
    listings = tuple(listings or sm.LISTINGS)
    options = {}
    for L in listings:
        p = model.prob(price, qty, L)
        if p <= 0.01:
            options[L] = (p, None, None)
            continue
        e = (1 - p) / p
        options[L] = (p, e, e * (deposit_h * L + REPOST_COST * price))
    usable = {L: o for L, o in options.items() if o[2] is not None}
    if not usable:
        L = listings[-1]
        return ListingChoice(L, options[L][0], None, None, options)
    best = min(o[2] for o in usable.values())
    L = min(L for L, o in usable.items() if o[2] <= best + DURATION_TIE * price)
    p, e, c = usable[L]
    return ListingChoice(L, p, e, c, options)


# ---------------------------------------------------------------- 13.2 when
@dataclass
class Timing:
    code: str = "now"            # now / later / days / queue / stuck / none
    wait_h: float = 0.0          # hours to wait (0 = now)
    gain: float | None = None    # expected price change of waiting (0.06 = +6 %)
    price_now: int | None = None
    price_then: int | None = None
    reason: str = ""


def shifted(model: sm.Model, hours_ahead: int) -> sm.Model:
    """The model of an auction posted `hours_ahead` hours from now: past
    windows that start at that hour of the day, the order book of now, the
    same corrections. Only history before now is used."""
    s = model.series
    k = hours_ahead % 24
    anchor = s.now_hour - 24 + k if k else s.now_hour
    out = sm.Model(sm.Series(s.demand, s.posts, s.covered, anchor, s.first_hour, s.memo),
                   model.book, model.p50)
    out.recal, out.offset = model.recal, model.offset
    out.survival = model.survival
    out.fixed_low = sm.market_low(model)
    return out


def weekday_effects(daily: dict, last_day: int) -> dict[int, float]:
    """{weekday (0 = Monday): effect on ln price} for the weekdays whose effect
    repeats: the daily centre against the median of the 7 days around it, by
    week; kept when at least WEEKDAY_WEEKS weeks have it, WEEKDAY_AGREE of
    them agree on the sign and the median is at least WEEKDAY_MIN."""
    logs = {d: math.log(v) for d, v in daily.items() if v and d > last_day - 91}
    resid: dict[int, list[float]] = {}
    for d, y in logs.items():
        around = [logs[x] for x in range(d - 3, d + 4) if x in logs]
        if len(around) < 5:
            continue
        wd = (d + 3) % 7          # 1970-01-01 was a Thursday
        resid.setdefault(wd, []).append(y - sm.median(around))
    out = {}
    for wd, vals in resid.items():
        if len(vals) < WEEKDAY_WEEKS:
            continue
        m = sm.median(vals)
        same = sum(1 for v in vals if (v > 0) == (m > 0)) / len(vals)
        if abs(math.exp(m) - 1) >= WEEKDAY_MIN and same >= WEEKDAY_AGREE:
            out[wd] = m
    return out


def day_change(k: dict, days: float, weekday_fx: dict, today: int) -> float:
    """Expected change of ln(price) over `days` days (13.2)."""
    change = 0.0
    vs, hl = k.get("price_vs_normal"), k.get("half_life_h")
    if vs is not None and vs > -0.99 and hl and hl > 0:
        gap = -math.log(1 + vs)               # > 0 when the price is under its usual level
        change += gap * (1 - 0.5 ** (days * 24 / hl))
    elif k.get("trend_7d") is not None and k["trend_7d"] > -0.99:
        change += TREND_TRUST * math.log(1 + k["trend_7d"]) * days / 7
    if weekday_fx:
        # days since 1970 -> weekday (0 = Monday): 1970-01-01 was a Thursday
        change += (weekday_fx.get((today + int(days) + 3) % 7, 0.0)
                   - weekday_fx.get((today + 3) % 7, 0.0))
    return change


def sales_per_hour(k: dict) -> float:
    """Units bought an hour: the smoothed rate, else a usual day of sales / 24
    (else a usual 8 h / 8), else 0."""
    for key, hours in (("velocity_per_hour", 1), ("demand_24h_p50", 24), ("demand_8h_p50", 8)):
        v = k.get(key)
        if v and v > 0:
            return float(v) / hours
    return 0.0


def timing(model: sm.Model | None, k: dict, qty: float, pct: dict, cut: float,
           target: float, daily: dict | None = None, last_day: int | None = None,
           unsold_streak: int = 0) -> Timing:
    """13.2: sell now, later today or in a few days, for the price of PLAN_HORIZON."""
    t = Timing()
    if model is None or not TIMING:
        t.code = "none"
        return t
    h = PLAN_HORIZON if PLAN_HORIZON in sm.HORIZONS else sm.listing_hours(PLAN_HORIZON)
    floor = sm.sell_floor(k)
    cap = pct.get("p90")
    now = sm.sell_prices(model, qty, pct, floor, cap, cut, target, horizons=(h,),
                         light=True)[h]
    t.price_now = now.price
    if unsold_streak >= STUCK_AFTER:
        fast = sm.sell_prices(model, qty, pct, floor, cap, cut, target, horizons=(2,),
                              light=True)[2]
        t.code, t.price_then = "stuck", fast.price or now.price
        t.reason = (f"{unsold_streak} of your auctions in a row came back unsold: sell now at"
                    " the 2 h price instead of waiting again")
        return t
    if now.price is None:
        # nothing sells above the min price: wait for the cheaper units to go
        vel = sales_per_hour(k)
        ahead = model.book.ahead((floor or 1) - 1) if floor else None
        t.code = "queue"
        if ahead and vel > 0:
            # every Wait has a time (2026-12-10): at least 1 h, at most QUEUE_MAX_H
            t.wait_h = max(1.0, min(QUEUE_MAX_H, ahead / vel))
            t.reason = ("too many units are listed under the lowest price worth posting at;"
                        f" wait until buyers take them (about {t.wait_h:.0f} h)")
        else:
            t.wait_h = max(1.0, float(QUEUE_RECHECK_H))
            t.reason = ("nothing sells above the lowest price worth posting at now; check"
                        f" again in about {t.wait_h:.0f} h")
        return t
    best_gain, best_h, best_price = 0.0, 0, now.price
    # later today: the same search with windows starting at that hour
    step = max(1, int(SLOT_STEP_H))
    for ahead in range(step, 24, step):
        r = sm.sell_prices(shifted(model, ahead), qty, pct, floor, cap, cut, target,
                           horizons=(h,), light=True)[h]
        if r.price and not r.queue_top:
            g = math.log(r.price / now.price) - WAIT_COST_DAY * ahead / 24
            if g > best_gain:
                best_gain, best_h, best_price = g, ahead, r.price
    # days ahead: usual level, trend and weekday
    if daily is not None and last_day is not None:
        fx = weekday_effects(daily, last_day)
        for d in range(1, int(MAX_WAIT_DAYS) + 1):
            g = day_change(k, d, fx, last_day) - WAIT_COST_DAY * d
            if g > best_gain:
                best_gain, best_h = g, d * 24
                best_price = int(now.price * math.exp(g + WAIT_COST_DAY * d))
    t.gain = math.exp(best_gain) - 1 if best_h else None
    if best_h and best_gain >= WAIT_MIN_GAIN:
        t.code = "later" if best_h < 24 else "days"
        t.wait_h, t.price_then = float(best_h), best_price
        t.reason = (f"about {t.gain:+.0%} in {best_h} h" if best_h < 24 else
                    f"about {t.gain:+.0%} in {best_h // 24} day(s)")
        return t
    t.code, t.price_then = "now", now.price
    fall = day_change(k, 1, {}, last_day or 0) if daily is not None else 0.0
    t.reason = ("the price is expected to fall" if fall < -WAIT_MIN_GAIN / 2 else
                "no later hour or day pays enough more")
    return t


WHEN_TEXT = {"now": "Sell now", "later": "Wait", "days": "Wait", "queue": "Wait",
             "stuck": "Sell now, faster", "none": ""}


def when_text(code: str | None, wait_h: float | None, at: int | None = None,
              local=None) -> str:
    """Short text of the advice: "Sell now", "Wait 6 h (18:00)", "Wait 2 days (Sat)"."""
    if not code:
        return ""
    base = WHEN_TEXT.get(code, "")
    if code in ("later", "days", "queue") and wait_h:
        if wait_h >= 24:
            days = round(wait_h / 24)
            base = f"Wait {days} day{'s' if days != 1 else ''}"
        else:
            base = f"Wait {wait_h:.0f} h"
        if at:
            from datetime import datetime
            when = datetime.fromtimestamp(at, local)
            base += f" ({when:%a %H:00})" if wait_h >= 24 else f" ({when:%H:00})"
    return base


# ---------------------------------------------------------------- P4 reserve
def reserve_price(k: dict, price_now: int | None, daily: dict | None,
                  last_day: int | None, usual: float | None = None) -> int | None:
    """P4 (13.4): what holding the item is worth, as a price: the best of
    the cheapest price now moved by the expected change of the next
    RESERVE_DAYS days (return to its usual level, trend, weekday: 13.2),
    less RESERVE_CARRY_DAY a day of holding. Posting under it earns less
    than keeping the item and selling later.
    usual: the fair value of the sales; with RESERVE_SALES_ANCHOR the price
    returns to it instead of to the usual cheapest listing (which a lone
    dear listing can hold far above every sale). The result is at most the
    RESERVE_CAP_Q percentile of the sales, or the price now when higher."""
    if not price_now or price_now <= 0:
        return None
    if RESERVE_SALES_ANCHOR and usual and usual > 0:
        k = dict(k, price_vs_normal=price_now / usual - 1)
    fx = weekday_effects(daily, last_day) if daily and last_day is not None else {}
    best = None
    for d in range(1, max(1, int(RESERVE_DAYS)) + 1):
        g = day_change(k, d, fx, last_day or 0) - RESERVE_CARRY_DAY * d
        v = price_now * math.exp(g)
        if best is None or v > best:
            best = v
    q = next((q for q in (25, 50, 75, 90) if q >= RESERVE_CAP_Q), 90) if RESERVE_CAP_Q else None
    cap = k.get(f"p{q}") if q else None
    if best and cap:
        best = min(best, max(cap, price_now))
    return int(best) if best else None


# ---------------------------------------------------------------- 13.3 unsold
@dataclass
class Unsold:
    sold: int = 0
    expired: int = 0
    cancelled: int = 0
    streak: int = 0          # unsold in a row since the last sale (newest first)
    last_sold_at: int | None = None


def unsold_counts(conn: sqlite3.Connection, region: str, since: int,
                  houses=None) -> dict[int, Unsold]:
    """13.3: {item_id: Unsold} from the mailbox results since `since` (every
    house when houses is None, else those houses and results without one)."""
    sql = ("SELECT item_id, outcome, received_at FROM my_auction_results WHERE region = ?"
           " AND item_id IS NOT NULL AND received_at >= ?")
    args: tuple = (region, since)
    if houses:
        houses = tuple(houses)
        sql += f" AND (house_id IN ({','.join('?' * len(houses))}) OR house_id IS NULL)"
        args += houses
    out: dict[int, Unsold] = {}
    try:
        rows = conn.execute(sql + " ORDER BY item_id, received_at DESC", args).fetchall()
    except sqlite3.OperationalError:
        return {}
    for item, outcome, at in rows:
        u = out.get(item)
        if u is None:
            u = out[item] = Unsold()
            open_streak = True
        else:
            open_streak = u.sold == 0
        if outcome == "sold":
            u.sold += 1
            if u.last_sold_at is None:
                u.last_sold_at = at
        elif outcome in ("expired", "cancelled"):
            if outcome == "expired":
                u.expired += 1
            else:
                u.cancelled += 1
            if open_streak:
                u.streak += 1
    return out


def fields(model: sm.Model | None, k: dict, qty: float, pct: dict, cut: float,
           targets: dict, deposit_h: float, daily: dict | None, last_day: int | None,
           now_ts: int, unsold: Unsold | None) -> dict:
    """The item_kpis columns of section 13 for one item."""
    out: dict = {}
    u = unsold or Unsold()
    if unsold is not None:
        out.update(my_sold=u.sold, my_expired=u.expired, my_cancelled=u.cancelled,
                   my_unsold_streak=u.streak)
    if model is None:
        return out
    for h in sm.HORIZONS:
        price = k.get(f"price_{h}h_80")
        if price:
            out[f"listing_{h}h"] = choose_listing(model, price, qty, deposit_h).hours
    target = targets.get(PLAN_HORIZON, sm.TARGET) if targets else sm.TARGET
    t = timing(model, k, qty, pct, cut, target, daily, last_day, u.streak)
    if t.code != "none":
        out.update(sell_when=t.code, sell_wait_h=t.wait_h,
                   sell_at=int(now_ts + t.wait_h * 3600) if t.wait_h else int(now_ts),
                   sell_gain=t.gain, sell_price_then=t.price_then, sell_reason=t.reason)
    return out
