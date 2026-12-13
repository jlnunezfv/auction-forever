"""Gear prices by item and random suffix (Formulas & methodology, section 21).

Gear (weapons, armour and every item with a random suffix) sells one piece
at a time and far less often than materials: the sell-time model of the
materials (sellmodel.py) has too few sales to work on most of it, and the
same item sells differently with each suffix ("of the Gorilla" sells, "of
Fire Protection" hardly does). Here every (item, suffix) of a market gets:

* its chance to sell, from three layers pulled toward each other (shrinkage):
  the item's class, the item (every suffix together) plus the measured effect
  of the suffix, and the variant's own auctions; then your own mailbox results
  of the variant (Beta-Binomial) and of all your gear (a log-odds offset);
* the chance to sell within a 2, 8 and 24 h listing: that chance times the
  share of the gear sales that happen within that time after the post;
* a price: just under the cheapest auction of the same suffix, never above a
  cap (the variant's P75 of sales) and not following a dump far below the
  usual price of the variant; stepping down after auctions came back unsold;
* what the piece is worth without the auction house: vendor price and the
  value of its disenchanting materials.

Price Broker Forever adds the real deposit of each listing time (the game
tells it) and posts only when the expected gold beats the vendor or
disenchanting value (Data.GearPlan).
"""

from __future__ import annotations

import logging
import math
import sqlite3

log = logging.getLogger(__name__)

ENABLED = True            # gear prices by item + suffix (Settings, Price algorithm)
VARIANT_WEIGHT = 5.0      # auctions of the variant worth as much as its prior
ITEM_WEIGHT = 10.0        # auctions of the item worth as much as its class rate
SUFFIX_STRENGTH = 50.0    # auctions before a suffix effect counts fully
PRICE_WEIGHT = 5.0        # sales of the variant worth as much as item price x factor
OWN_WEIGHT = 10.0         # prior weight against your own results of the variant
OWN_MARKET_WEIGHT = 20.0  # your gear auctions before your offset counts fully
OWN_DAYS = 60             # mailbox results read
DUMP = 0.80               # never follow a cheapest auction below this share of the usual price
CAP_RATIO = 1.25          # cap when the variant has no P75: usual price x this
STEP_AFTER = 2            # auctions back unsold in a row before the price steps down
STEP = 0.10               # each step down
MIN_MARGIN = 0            # copper the expected gold must beat the vendor / DE value by
VENDOR_ADVICE = True      # Price Broker says Vendor / Disenchant when posting does not pay
GEAR_CLASSES = (2, 4)     # weapon, armour
HOURS = (2, 8, 24)

COLUMNS = {
    "gear_price": "INTEGER", "gear_ref": "INTEGER", "gear_cap": "INTEGER",
    "gear_rate": "REAL", "gear_chance_2h": "REAL", "gear_chance_8h": "REAL",
    "gear_chance_24h": "REAL", "gear_sfx_effect": "REAL", "gear_sfx_factor": "REAL",
    "gear_own_sold": "INTEGER", "gear_own_n": "INTEGER", "gear_streak": "INTEGER",
    # PR 4 (review P1-10): what the chance is: "variant" = the sell rate of the
    # item + suffix in its history (all its auctions, at whatever price) times
    # the share of gear sales made within the hours; NOT a chance at a price.
    # "+own": adjusted to your own gear results; "+default-timing": the share
    # within the hours is a rough default (too little history), not measured.
    "gear_chance_src": "TEXT",
    "gear_vendor": "INTEGER", "gear_de": "INTEGER", "gear_why": "TEXT",
}


def _clip(p: float) -> float:
    return min(max(p, 0.005), 0.995)


def _logit(p: float) -> float:
    p = _clip(p)
    return math.log(p / (1 - p))


def _expit(x: float) -> float:
    return 1 / (1 + math.exp(-x))


def _p(prices: dict, q: float) -> float | None:
    """Quantity-weighted percentile of {price: units}."""
    items = sorted((p, u) for p, u in prices.items() if u > 0)
    total = sum(u for _, u in items)
    if total <= 0:
        return None
    cum = 0.0
    for price, units in items:
        cum += units
        if cum >= q * total - 1e-9:
            return float(price)
    return float(items[-1][0])


def counts(acc) -> tuple[float, float]:
    """(auctions with a sale, auctions that ended without being cancelled)."""
    n = max(0, (acc.ended or 0) - (acc.cancelled or 0))
    return float(min(acc.with_sale or 0, n)), float(n)


def sold_share(to_sell: dict, hours: float) -> float | None:
    """Share of the sales {seconds after the post: auctions} done within `hours`."""
    total = sum(to_sell.values())
    if total <= 0:
        return None
    return sum(n for s, n in to_sell.items() if s <= hours * 3600) / total


def own_results(conn: sqlite3.Connection, region: str, since: int, houses=()) -> dict:
    """{(item_id, suffix): (sold, ended, unsold in a row)} from your mailbox."""
    sql = ("SELECT item_id, suffix, outcome FROM my_auction_results WHERE region = ?"
           " AND item_id IS NOT NULL AND received_at >= ? AND outcome IN"
           " ('sold', 'expired', 'cancelled')")
    args: tuple = (region, since)
    houses = tuple(houses or ())
    if houses:
        sql += f" AND (house_id IN ({','.join('?' * len(houses))}) OR house_id IS NULL)"
        args += houses
    out: dict = {}
    try:
        rows = conn.execute(sql + " ORDER BY item_id, suffix, received_at DESC", args).fetchall()
    except sqlite3.OperationalError:
        return {}
    for item, sfx, outcome in rows:
        key = (item, sfx or "")
        sold, n, streak, open_ = out.get(key, (0, 0, 0, True))
        n += 1
        if outcome == "sold":
            sold += 1
            open_ = False
        elif open_:
            streak += 1
        out[key] = (sold, n, streak, open_)
    return {k: v[:3] for k, v in out.items()}


def de_value(info: dict | None, rules, blocked, mat_price: dict, cut: float) -> int | None:
    """What the disenchanting materials of one piece sell for, after the cut."""
    if not info:
        return None
    from .crafting import disenchant_yield
    total = 0.0
    for mat, amount in disenchant_yield(info, rules, blocked):
        price = mat_price.get(mat)
        if not price:
            return None
        total += amount * price * (1 - cut)
    return int(round(total)) if total > 0 else None


def fields(conn: sqlite3.Connection, region: str, houses, market, house_k: dict, books: dict,
           cut: float, now: int) -> int:
    """Adds the gear_* columns to the KPI dicts of the gear of one market (in
    place). Returns how many variants got a price."""
    if not ENABLED:
        return 0
    from . import crafting
    items = {key[0] for key in house_k}
    details = crafting.item_details(conn, items) if items else {}
    has_suffix = {key[0] for key in house_k if key[1]}
    gear = [key for key in house_k
            if key[1] or key[0] in has_suffix
            or (details.get(key[0]) or {}).get("klass") in GEAR_CLASSES]
    if not gear:
        return 0
    accs = {key: market.items[key] for key in gear if key in market.items}
    # -- layer 1: the class rate ---------------------------------------------------------
    cls_k: dict = {}
    item_kn: dict = {}
    for key, acc in accs.items():
        k, n = counts(acc)
        klass = (details.get(key[0]) or {}).get("klass")
        a, b = cls_k.get(klass, (0.0, 0.0))
        cls_k[klass] = (a + k, b + n)
        a, b = item_kn.get(key[0], (0.0, 0.0))
        item_kn[key[0]] = (a + k, b + n)
    all_k = sum(v[0] for v in cls_k.values())
    all_n = sum(v[1] for v in cls_k.values())
    base = all_k / all_n if all_n else 0.3
    cls_rate = {c: (k + ITEM_WEIGHT * base) / (n + ITEM_WEIGHT) for c, (k, n) in cls_k.items()}
    # -- layer 2: the item, and the effect of each suffix within an item -----------------
    item_rate = {}
    for item, (k, n) in item_kn.items():
        prior = cls_rate.get((details.get(item) or {}).get("klass"), base)
        item_rate[item] = (k + ITEM_WEIGHT * prior) / (n + ITEM_WEIGHT)
    eff_sum: dict = {}
    for (item, sfx), acc in accs.items():
        if not sfx:
            continue
        k, n = counts(acc)
        if n <= 0 or item_kn[item][1] <= n:
            continue   # the only variant of its item says nothing about the suffix
        # the item without this variant: the suffix compared with its siblings
        ok, on = item_kn[item][0] - k, item_kn[item][1] - n
        diff = k / n - ok / on
        s, w = eff_sum.get(sfx, (0.0, 0.0))
        eff_sum[sfx] = (s + diff * n, w + n)
    effect = {sfx: s / (w + SUFFIX_STRENGTH) for sfx, (s, w) in eff_sum.items()}
    # -- price factor of each suffix (per class, toward all classes) ----------------------
    item_prices: dict = {}
    for (item, _sfx), acc in accs.items():
        d = item_prices.setdefault(item, {})
        for p, u in acc.prices.items():
            d[p] = d.get(p, 0) + u
    item_p50 = {item: _p(d, 0.5) for item, d in item_prices.items()}
    item_p75 = {item: _p(d, 0.75) for item, d in item_prices.items()}

    def siblings(item: int, acc, q: float) -> float | None:
        """Percentile of the sales of the item's other suffixes (None: no other sale)."""
        rest = {p: u - acc.prices.get(p, 0) for p, u in item_prices[item].items()}
        return _p(rest, q)

    lr_all: dict = {}
    lr_cls: dict = {}
    for (item, sfx), acc in accs.items():
        sold = sum(acc.prices.values())
        p50, ip50 = _p(acc.prices, 0.5), siblings(item, acc, 0.5)
        if not sfx or not sold or not p50 or not ip50:
            continue
        lr = math.log(p50 / ip50)
        klass = (details.get(item) or {}).get("klass")
        for d, key in ((lr_all, sfx), (lr_cls, (klass, sfx))):
            s, w = d.get(key, (0.0, 0.0))
            d[key] = (s + lr * sold, w + sold)
    f_all = {sfx: s / (w + SUFFIX_STRENGTH) for sfx, (s, w) in lr_all.items()}

    def factor(item: int, sfx: str) -> float:
        if not sfx:
            return 1.0
        g = f_all.get(sfx, 0.0)
        s, w = lr_cls.get(((details.get(item) or {}).get("klass"), sfx), (0.0, 0.0))
        return math.exp((s + SUFFIX_STRENGTH * g) / (w + SUFFIX_STRENGTH))

    # -- the time a sale takes after the post (all the gear together) ---------------------
    to_sell: dict = {}
    for acc in accs.values():
        for s, n in acc.to_sell.items():
            to_sell[s] = to_sell.get(s, 0) + n
    share = {h: sold_share(to_sell, h) for h in HOURS}
    default_timing = any(v is None for v in share.values())
    if default_timing:
        share = {2: 0.15, 8: 0.40, 24: 0.75}   # no history yet: a rough default
    # -- your own results: per variant and an offset for all your gear --------------------
    own = own_results(conn, region, now - OWN_DAYS * 86400, houses)
    prior: dict = {}
    for key, acc in accs.items():
        item, sfx = key
        k, n = counts(acc)
        top = _clip(item_rate.get(item, base) + effect.get(sfx, 0.0))
        prior[key] = (k + VARIANT_WEIGHT * top) / (n + VARIANT_WEIGHT)
    own_k = own_n = exp_k = 0.0
    for key, (sold, n, _streak) in own.items():
        if key in prior:
            own_k += sold
            own_n += n
            exp_k += n * prior[key]
    offset = 0.0
    if own_n and exp_k:
        raw = _logit(own_k / own_n) - _logit(exp_k / own_n)
        offset = raw * own_n / (own_n + OWN_MARKET_WEIGHT)
    # -- vendor and disenchanting values -------------------------------------------------
    rules = crafting.disenchant_rules(conn)
    blocked = crafting.not_disenchantable(conn)
    mats = {r[0] for r in rules}
    mat_price = {m: house_k[(m, "")].get("p50") for m in mats if (m, "") in house_k}
    priced = 0
    for key, acc in accs.items():
        item, sfx = key
        k = house_k[key]
        rate = _expit(_logit(prior[key]) + offset)
        sold, n, streak = own.get(key, (0, 0, 0))
        if n:
            rate = (OWN_WEIGHT * rate + sold) / (OWN_WEIGHT + n)
        info = details.get(item) or {}
        fac = factor(item, sfx)
        v_sold = sum(acc.prices.values())
        v_p50 = _p(acc.prices, 0.5)
        ip50 = siblings(item, acc, 0.5) or item_p50.get(item)
        ref = None
        if ip50 and v_p50:
            ref = math.exp((v_sold * math.log(v_p50) + PRICE_WEIGHT * math.log(ip50 * fac))
                           / (v_sold + PRICE_WEIGHT))
        elif ip50:
            ref = ip50 * fac
        elif v_p50:
            ref = v_p50
        out = {"gear_rate": round(rate, 4), "gear_sfx_effect": round(effect.get(sfx, 0.0), 4)
               if sfx else None, "gear_sfx_factor": round(fac, 4) if sfx else None,
               "gear_own_sold": sold if n else None, "gear_own_n": n or None,
               "gear_streak": streak if n else None,
               "gear_chance_src": "variant" + ("+own" if (n or offset) else "")
               + ("+default-timing" if default_timing else ""),
               "gear_vendor": info.get("sell_price") or None,
               "gear_de": de_value(info, rules, blocked, mat_price, cut)}
        for h in HOURS:
            out[f"gear_chance_{h}h"] = round(rate * share[h], 4)
        if ref:
            v_p75 = _p(acc.prices, 0.75) if v_sold >= 3 else None
            ip75 = siblings(item, acc, 0.75) or item_p75.get(item)
            if v_p75 is None and ip50 and ip75:
                v_p75 = ref * ip75 / ip50
            cap = max(v_p75 or ref * CAP_RATIO, ref)
            book = books.get(key) if books is not None else acc.book
            cheapest = min((p for p, u in (book or {}).items() if u > 0), default=None)
            if cheapest is None:
                price, why = ref, "no other auction of this suffix: its usual price"
            elif cheapest - 1 < DUMP * ref:
                price, why = ref, "the cheapest auction is a dump far below the usual price"
            elif cheapest - 1 > cap:
                price, why = cap, "the cheapest auction is above the cap (P75 of sales)"
            else:
                price, why = cheapest - 1, "just under the cheapest auction of this suffix"
            if streak >= STEP_AFTER and STEP > 0:
                steps = streak - STEP_AFTER + 1
                low = DUMP * ref
                stepped = max(price * (1 - STEP) ** steps, min(low, price))
                if stepped < price:
                    price = stepped
                    why += f"; {steps} step(s) down after {streak} unsold in a row"
            out.update(gear_price=int(round(price)), gear_ref=int(round(ref)),
                       gear_cap=int(round(cap)), gear_why=why)
            priced += 1
        k.update(out)
    log.info("Gear prices: %d variants, %d priced, own offset %.2f (%d of your auctions)",
             len(accs), priced, offset, own_n)
    return priced
