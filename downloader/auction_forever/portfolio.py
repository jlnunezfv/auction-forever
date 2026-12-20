"""Portfolio and profit (Formulas & methodology, 12.14).

* Holdings: what your characters carry (bags, bank, mail; saved by Price
  Broker Forever, table my_inventory), valued at the 24 h price of their
  auction house after the cut (mark to market).
* Cost basis: purchases (table my_buys: the Buy tab of Price Broker
  Forever, typed by hand, or flips followed on paper) matched first in,
  first out with the units sold (mailbox results). Units with no purchase
  (farmed, crafted) have no cost.
* Profit and loss per day: sales after the cut, deposits lost on expired and
  cancelled auctions, money spent on purchases.
* Paper trades: a flip followed without spending gold. It closes after the
  flip's listing time (HORIZON) or 48 h: sold when the market really bought
  at least that many units at the planned resale price or more in that time,
  else it is valued at the lowest price then.
"""

from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass, field

from . import markets
from . import sellmodel as sm

PAPER_HOURS = 48


def _rows(conn, sql: str, args=()) -> list[dict]:
    try:
        cur = conn.execute(sql, args)
    except sqlite3.OperationalError:
        return []
    names = [d[0] for d in cur.description]
    return [dict(zip(names, r)) for r in cur]


def capital(conn, region: str, market: str, cut: float) -> int:
    """F2: the flip capital taken from your Portfolio: the gold of your
    characters (Price Broker Forever 1.10.0+) plus what they hold of the
    market's items at their liquidation value (F3). 0 when nothing is known."""
    gold = sum(r["money"] or 0 for r in _rows(
        conn, "SELECT money FROM my_gold WHERE region = ?", (region,)))
    held = 0.0
    for r in _rows(conn, "SELECT i.item_id, i.suffix, SUM(i.count) AS n, k.price_24h_80,"
                   " k.p50, k.floor_price, k.demand_24h_p50 FROM my_inventory i"
                   " JOIN item_kpis k ON k.region = i.region AND k.scope = ? AND"
                   " k.item_id = i.item_id AND k.suffix = i.suffix"
                   " WHERE i.region = ? GROUP BY 1, 2", (market, region)):
        price = r["price_24h_80"] or r["p50"]
        if price:
            held += sm.liquidation_value(r["n"] or 0, price, r["floor_price"],
                                         r["demand_24h_p50"], cut)
    return int(gold + held)


def fifo_costs(buys: list[tuple[int, int, int]], sales: list[tuple[int, int]]
               ) -> tuple[dict, list]:
    """buys: (time, units, unit price); sales: (time, units). Returns
    ({sale index: cost of its units}, remaining lots [(units, unit price)])."""
    lots = [[u, p] for _t, u, p in sorted(buys)]
    out = {}
    events = sorted([(t, 0, i, u) for i, (t, u, _p) in enumerate(sorted(buys))]
                    + [(t, 1, i, u) for i, (t, u) in enumerate(sales)])
    open_lots: list = []
    for _t, kind, i, units in events:
        if kind == 0:
            open_lots.append(lots[i])
            continue
        cost = 0
        left = units
        while left > 0 and open_lots:
            lot = open_lots[0]
            take = min(left, lot[0])
            cost += take * lot[1]
            lot[0] -= take
            left -= take
            if lot[0] <= 0:
                open_lots.pop(0)
        out[i] = cost
    return out, [(u, p) for u, p in open_lots if u > 0]


@dataclass
class Portfolio:
    holdings: list = field(default_factory=list)
    characters: list = field(default_factory=list)   # who holds something, A-Z
    days: list = field(default_factory=list)
    items: list = field(default_factory=list)
    paper: list = field(default_factory=list)
    summary: dict = field(default_factory=dict)


def load(conn, region: str, home_market: str, now: float | None = None,
         days: int = 30, character: str | None = None) -> Portfolio:
    """character: only that character's holdings (None = every character).
    Profit, cash flow and paper trades stay account-wide."""
    now = int(now or time.time())
    out = Portfolio()
    since = now - days * 86400
    prices = {}
    for r in _rows(conn, "SELECT scope, item_id, suffix, price_24h_80, p50, floor_price,"
                   " demand_24h_p50 FROM item_kpis WHERE region = ?", (region,)):
        prices[(r["scope"], r["item_id"], r["suffix"])] = r
    names = {r["item_id"]: r["name"] for r in _rows(conn, "SELECT item_id, name FROM items")}
    # purchases and sales per item (FIFO)
    buys: dict = {}
    for b in _rows(conn, "SELECT item_id, suffix, bought_at, quantity, unit_price FROM my_buys"
                   " WHERE region = ? AND paper = 0", (region,)):
        buys.setdefault((b["item_id"], b["suffix"]), []).append(
            (b["bought_at"], b["quantity"], b["unit_price"]))
    sales: dict = {}
    for s in _rows(conn, "SELECT item_id, received_at, quantity, net FROM my_auction_results"
                   " WHERE region = ? AND outcome = 'sold' AND item_id IS NOT NULL"
                   " ORDER BY received_at", (region,)):
        sales.setdefault((s["item_id"], ""), []).append(s)
    realized: dict = {}
    remaining: dict = {}
    for key in set(buys) | set(sales):
        sl = sales.get(key, [])
        costs, lots = fifo_costs(buys.get(key, []),
                                 [(s["received_at"], s["quantity"] or 0) for s in sl])
        remaining[key] = lots
        for i, s in enumerate(sl):
            if s["received_at"] >= since:
                r = realized.setdefault(key, [0, 0, 0])
                r[0] += s["net"] or 0
                r[1] += costs.get(i, 0)
                r[2] += s["quantity"] or 0
    # holdings
    out.characters = sorted({r["character"] for r in _rows(
        conn, "SELECT DISTINCT character FROM my_inventory WHERE region = ?", (region,))
        if r["character"]}, key=str.lower)
    inv: dict = {}
    who: dict = {}
    sql = ("SELECT item_id, suffix, character, market, location, SUM(count) AS n, MAX(name)"
           " AS name, MAX(updated_at) AS at FROM my_inventory WHERE region = ?")
    args: tuple = (region,)
    if character:
        sql += " AND character = ?"
        args += (character,)
    for r in _rows(conn, sql + " GROUP BY 1, 2, 3, 4, 5", args):
        key = (r["item_id"], r["suffix"])
        h = inv.setdefault(key, {"item_id": r["item_id"], "suffix": r["suffix"],
                                 "name": names.get(r["item_id"]) or r["name"] or
                                 f"Item {r['item_id']}", "bags": 0, "bank": 0, "mail": 0,
                                 "market": r["market"] or home_market, "updated_at": r["at"]})
        h[r["location"] if r["location"] in ("bags", "bank", "mail") else "bags"] += r["n"]
        h["updated_at"] = max(h["updated_at"] or 0, r["at"] or 0)
        h.setdefault("_markets", set()).add(r["market"] or "")
        per = who.setdefault(key, {})
        per[r["character"]] = per.get(r["character"], 0) + (r["n"] or 0)
    for key, h in inv.items():
        h["characters"] = ", ".join(f"{c} {n:,}" for c, n in sorted(
            who.get(key, {}).items(), key=lambda cn: (-cn[1], str(cn[0]).lower())))
    total_value = total_cost = 0
    for key, h in inv.items():
        units = h["bags"] + h["bank"] + h["mail"]
        market = h["market"] if markets.is_market(h["market"] or "") else home_market
        k = prices.get((market, key[0], key[1])) or {}
        price = k.get("price_24h_80") or k.get("p50")
        cut = sm.cut_of(markets.faction_of(market))
        # F3: the liquidation value: more units than the market buys in a few
        # days are worth less than the 24 h price
        value = int(sm.liquidation_value(units, price, k.get("floor_price"),
                                         k.get("demand_24h_p50"), cut)) if price else None
        lots = remaining.get(key, [])
        in_lots = min(units, sum(u for u, _p in lots))
        cost = 0
        left = in_lots
        for u, p in reversed(lots):     # the units still held are the newest bought
            take = min(left, u)
            cost += take * p
            left -= take
        # Report 45 (PO decision 14): the market to sell these units in, only
        # when every character holding them is in the same known market (the
        # sell queue refuses an unknown one; `market` above falls back to home)
        held_in = h.pop("_markets")
        sell_market = next(iter(held_in)) if len(held_in) == 1 else ""
        h.update(units=units, price=price, value=value, cost=cost or None,
                 sell_market=sell_market if markets.is_market(sell_market) else None,
                 unrealized=(value - cost) if value is not None and cost else None,
                 market_name=markets.name(market))
        total_value += value or 0
        total_cost += cost
        out.holdings.append(h)
    out.holdings.sort(key=lambda h: -(h["value"] or 0))
    # profit and loss per day
    day_rows: dict = {}

    def day(t):
        return time.strftime("%Y-%m-%d", time.localtime(t))

    for r in _rows(conn, "SELECT received_at, outcome, net, deposit FROM my_auction_results"
                   " WHERE region = ? AND received_at >= ?", (region, since)):
        d = day_rows.setdefault(day(r["received_at"]), {"day": day(r["received_at"]),
                                                       "sales": 0, "deposits": 0, "bought": 0})
        if r["outcome"] == "sold":
            d["sales"] += r["net"] or 0
        else:
            d["deposits"] += r["deposit"] or 0
    for r in _rows(conn, "SELECT bought_at, quantity, unit_price FROM my_buys WHERE region = ?"
                   " AND paper = 0 AND bought_at >= ?", (region, since)):
        d = day_rows.setdefault(day(r["bought_at"]), {"day": day(r["bought_at"]),
                                                     "sales": 0, "deposits": 0, "bought": 0})
        d["bought"] += r["quantity"] * r["unit_price"]
    for d in day_rows.values():
        d["cash"] = d["sales"] - d["deposits"] - d["bought"]
    out.days = sorted(day_rows.values(), key=lambda d: d["day"], reverse=True)
    for key, (net, cost, units) in realized.items():
        out.items.append({"item_id": key[0], "suffix": key[1],
                          "name": names.get(key[0]) or f"Item {key[0]}", "units": units,
                          "sales": net, "cost": cost or None,
                          "profit": net - cost if cost else None,
                          "roi": (net - cost) / cost if cost else None})
    out.items.sort(key=lambda r: -(r["profit"] if r["profit"] is not None else r["sales"]))
    out.paper = paper_trades(conn, region, now)
    sales_total = sum(d["sales"] for d in out.days)
    out.summary = {
        "value": total_value, "cost": total_cost, "unrealized": sum(h["unrealized"] or 0 for h in out.holdings),
        "sales": sales_total, "deposits": sum(d["deposits"] for d in out.days),
        "bought": sum(d["bought"] for d in out.days),
        "cash": sum(d["cash"] for d in out.days),
        "realized": sum(r["profit"] or 0 for r in out.items),
        "paper_open": sum(1 for p in out.paper if p["status"] == "open"),
        "paper_result": sum(p["result"] or 0 for p in out.paper if p["status"] != "open"),
        "days": days,
    }
    return out


def paper_trades(conn, region: str, now: int) -> list[dict]:
    """The paper flips with their simulated result (closed after PAPER_HOURS)."""
    from . import flipping
    out = []
    names = {r["item_id"]: r["name"] for r in _rows(conn, "SELECT item_id, name FROM items")}
    for b in _rows(conn, "SELECT * FROM my_buys WHERE region = ? AND paper = 1"
                   " ORDER BY bought_at DESC LIMIT 200", (region,)):
        market = b["market"] or ""
        houses = [h for (h,) in conn.execute(
            f"SELECT h.house_id FROM houses h WHERE h.region = ? AND {markets.MARKET_SQL} = ?",
            (region, market))] if markets.is_market(market) else []
        end = b["bought_at"] + max(flipping.HORIZON, 1) * 3600
        end = min(end, b["bought_at"] + PAPER_HOURS * 3600)
        cut = sm.cut_of(markets.faction_of(market)) if market else 0.05
        cost = b["quantity"] * b["unit_price"]
        target = b["target_price"] or 0
        status, result = "open", None
        sold = 0
        if houses and target:
            marks = ",".join("?" * len(houses))
            sold = conn.execute(
                "SELECT COALESCE(SUM(sold_quantity), 0) FROM auctions"
                " INDEXED BY ix_auctions_item WHERE region = ?"
                f" AND house_id IN ({marks}) AND item_id = ? AND COALESCE(suffix, '') = ?"
                " AND outcome = 'sold' AND COALESCE(cancel_signal, '') = '' AND ended_at > ?"
                " AND ended_at <= ? AND unit_price >= ?",
                (region, *houses, b["item_id"], b["suffix"], b["bought_at"], end,
                 target)).fetchone()[0]
        if now >= end:
            if sold >= b["quantity"]:
                status, result = "sold", int(b["quantity"] * target * (1 - cut) - cost)
            else:
                low = conn.execute(
                    "SELECT min_price_now FROM item_kpis WHERE region = ? AND scope = ? AND"
                    " item_id = ? AND suffix = ?", (region, market, b["item_id"],
                                                   b["suffix"])).fetchone()
                value = (low[0] if low and low[0] else b["unit_price"]) * b["quantity"] * (1 - cut)
                status, result = "not sold", int(value - cost)
        out.append({"id": b["id"], "item_id": b["item_id"], "suffix": b["suffix"],
                    "name": names.get(b["item_id"]) or f"Item {b['item_id']}",
                    "market_name": markets.name(market) if market else "",
                    "bought_at": b["bought_at"], "quantity": b["quantity"],
                    "unit_price": b["unit_price"], "target": target, "cost": cost,
                    "sold_at_target": sold, "status": status, "result": result,
                    "ends_at": end})
    return out
