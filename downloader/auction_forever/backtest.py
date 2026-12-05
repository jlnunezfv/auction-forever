"""T5 backtest of the price settings (2026-12 review, Formulas & methodology
section 15, "Backtest of the settings").

Which settings would have made more gold in the last weeks? The backtest
replays real moments of the market and prices them again with the current
settings and with a few variants, each changing one setting:

1. Cases: up to BACKTEST_CASES auctions posted in the market in the last
   ENGINE_DAYS days (as the calibration of 12.3 picks them), at least
   BACKTEST_HOURS before now. Each gives a moment (the hour it was posted),
   an item and a stack size.
2. The model of that moment: the item's history up to that hour only (no
   later data) and the order book of that moment (the auctions listed then,
   rebuilt from the auction history).
3. Each variant chooses its price for BACKTEST_HOURS hours with the normal
   price engine (sellmodel.sell_prices). A variant may also wait (nothing
   worth posting).
4. What happened next: the hours after the moment, as they really came. A
   stack at price p sold in time when the units bought in those hours, less
   the units posted cheaper in them, cover every unit listed before it plus
   the stack (the same queue rule as the model, 13.1, on the real hours
   instead of past windows).
5. Per variant: share of the posted stacks that sold in time, gold earned per
   case (sold stacks x price after the AH cut; an unsold stack earns 0 and is
   charged UNSOLD_COST x its value at the moment's P50 for the deposit and
   the time lost) and the average price against the current settings.

Rows go to kpi_checks (kind 'backtest', part = variant). Known limits: the
floor of the moment uses today's reserve / min price, and your own auctions
of that moment are counted as competition.
"""

from __future__ import annotations

import json
import random
import sqlite3

from . import sellmodel as sm

# Settings (tuning.py, Calibration and my results)
BACKTEST = True          # run the backtest with the statistics
BACKTEST_CASES = 200     # moments replayed per market
BACKTEST_HOURS = 8       # horizon priced and checked (hours)
BACKTEST_EVERY_H = 20    # at most once in this many hours
UNSOLD_COST = 0.05       # share of the stack's P50 value lost when it does not sell

# (name, settings changed, target)
VARIANTS = (
    ("current settings", {}, None),
    ("chance 70 %", {}, 0.70),
    ("chance 90 %", {}, 0.90),
    ("undercut 2 %", {"MAX_UNDERCUT": 0.02}, None),
    ("undercut 5 %", {"MAX_UNDERCUT": 0.05}, None),
    ("no bait skip", {"BAIT_SKIP": 0.0}, None),
    ("bait skip 25 %", {"BAIT_SKIP": 0.25}, None),
    ("no floor", {"FLOOR_RULE": False, "RESERVE_RULE": False}, None),
    ("min price floor", {"FLOOR_RULE": True, "RESERVE_RULE": False}, None),
    ("no market floor", {"MARKET_FLOOR": False}, None),
)


def _in(houses) -> str:
    return f"IN ({','.join('?' * len(houses))})"


def sold_in_time(series: sm.Series, p50: float, start: int, hours: int, price: int,
                 ahead: float, qty: float) -> bool | None:
    """Step 4: did a stack posted at `price` at hour `start` sell within
    `hours`, on the real hours that followed? None when they are not all
    known yet."""
    end = start + hours
    if end > series.now_hour:
        return None
    rb = sm.r_bucket(price, p50)
    bought = sum(series.demand.get(h, 0.0) for h in range(start, end))
    cheaper = sum(u for h in range(start, end)
                  for b, u in series.posts.get(h, {}).items() if b < rb)
    return bought - cheaper >= ahead + qty


class _Settings:
    """Changes settings of sellmodel for one variant, then puts them back."""

    def __init__(self, change: dict):
        self.change, self.old = change, {}

    def __enter__(self):
        for name, v in self.change.items():
            self.old[name] = getattr(sm, name)
            setattr(sm, name, v)

    def __exit__(self, *exc):
        for name, v in self.old.items():
            setattr(sm, name, v)


def _book_then(conn, region: str, houses, item: int, sfx: str, at: int) -> dict:
    rows = conn.execute(
        "SELECT unit_price, SUM(quantity) FROM auctions INDEXED BY ix_auctions_item"
        f" WHERE region=? AND house_id {_in(houses)} AND item_id=?"
        " AND COALESCE(suffix, '')=? AND first_seen < ? AND last_seen >= ?"
        " AND unit_price IS NOT NULL GROUP BY unit_price",
        (region, *houses, item, sfx, at, at)).fetchall()
    return {int(p): int(u or 0) for p, u in rows}


def evaluate(cases: list[dict], cut: float, hours: int = 0) -> list[dict]:
    """Steps 3 to 5 on prepared cases: {model, series, p50, pct, floor_k,
    qty, start, book}. One result row per variant."""
    hours = hours or BACKTEST_HOURS
    base_price: dict = {}
    out = []
    for name, change, target in VARIANTS:
        posted = sold = waited = 0
        gold = 0.0
        ratios = []
        with _Settings(change):
            for i, c in enumerate(cases):
                model = c["model"]
                model._low = None
                res = sm.sell_prices(model, c["qty"], c["pct"], sm.sell_floor(c["floor_k"]),
                                     c["pct"].get("p90"), cut, target or sm.TARGET,
                                     horizons=(hours,), light=True)[hours]
                if res.price is None:
                    waited += 1
                    continue
                book = model.book
                ok = sold_in_time(c["series"], c["p50"], c["start"], hours, res.price,
                                  book.ahead(res.price), c["qty"])
                if ok is None:
                    continue
                posted += 1
                if ok:
                    sold += 1
                    gold += c["qty"] * res.price * (1 - cut)
                else:
                    gold -= c["qty"] * c["p50"] * UNSOLD_COST
                if name == VARIANTS[0][0]:
                    base_price[i] = res.price
                elif base_price.get(i):
                    ratios.append(res.price / base_price[i])
        n = len(cases)
        out.append({"part": name, "cases": posted,
                    "value": sold / posted if posted else None,
                    "value2": gold / n if n else None,
                    "detail": {"waited": waited, "replayed": n,
                               "price_vs_current": (sum(ratios) / len(ratios)) if ratios else None,
                               "hours": hours}})
    return out


def run(conn, region: str, scope: str, houses, models: dict, pcts: dict, house_k: dict,
        cut: float, t_end: int, seed: int | None = None, force: bool = False) -> list[dict]:
    """Steps 1 to 5 for one market, at most once every BACKTEST_EVERY_H hours."""
    if not BACKTEST or not models:
        return []
    houses = tuple(houses)
    if not force:
        try:
            last = conn.execute("SELECT MAX(computed_at) FROM kpi_checks WHERE region=?"
                                " AND scope=? AND kind='backtest'", (region, scope)).fetchone()[0]
        except sqlite3.OperationalError:
            last = None
        if last and t_end - last < BACKTEST_EVERY_H * 3600:
            return []
    first = t_end - (sm.ENGINE_DAYS - 7) * 86400
    latest = t_end - BACKTEST_HOURS * 3600
    rng = random.Random(seed if seed is not None else t_end)
    try:
        rows = conn.execute(
            "SELECT item_id, COALESCE(suffix, ''), first_seen, start_quantity FROM auctions"
            f" WHERE region=? AND house_id {_in(houses)} AND first_seen BETWEEN ? AND ?"
            " AND unit_price IS NOT NULL", (region, *houses, first, latest)).fetchall()
    except sqlite3.OperationalError:
        return []
    rows = [r for r in rows if (r[0], r[1]) in models]
    if len(rows) > BACKTEST_CASES:
        rows = rng.sample(rows, BACKTEST_CASES)
    cases = []
    for item, sfx, first_seen, qty in rows:
        key = (item, sfx)
        model = models[key]
        hour = first_seen // 3600
        series = sm.Series(model.series.demand, model.series.posts, model.series.covered, hour,
                           model.series.first_hour, model.series.memo)
        book = _book_then(conn, region, houses, item, sfx, first_seen)
        past = sm.Model(series, sm.Book.of(book), model.p50)
        cases.append({"model": past, "series": model.series, "p50": model.p50,
                      "pct": pcts.get(key) or {}, "floor_k": house_k.get(key) or {},
                      "qty": max(1, int(qty or 1)), "start": hour})
    result = evaluate(cases, cut)
    try:
        with conn:
            conn.execute("DELETE FROM kpi_checks WHERE region=? AND scope=? AND kind='backtest'",
                         (region, scope))
            conn.executemany(
                "INSERT INTO kpi_checks (region, scope, kind, part, cases, value, value2,"
                " detail, computed_at) VALUES (?,?,?,?,?,?,?,?,?)",
                [(region, scope, "backtest", r["part"], r["cases"], r["value"], r["value2"],
                  json.dumps(r["detail"]), t_end) for r in result])
    except sqlite3.OperationalError:
        pass
    return result
