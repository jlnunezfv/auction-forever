"""My flips: the flips you really tried and how they ended (Formulas &
methodology, 11, "My flips").

A flip is a real purchase (table my_buys, paper = 0: the Broker Buy tab of
Price Broker Forever, typed by hand or recorded from Opportunities). Purchases
of the same item and character close in time (GROUP_MINUTES) are one flip,
because Broker Buy buys several listings in a row.

Each flip's units are followed first in, first out with the mailbox results of
that item after the purchase (my_auction_results, from the scanner addon):

* a sale takes units of the oldest open flip; its money after the cut is
  spread per unit,
* an expired or cancelled auction charges its lost deposit to the oldest open
  flip and counts as one return (expired ones count towards failure).

Outcome:

* every unit sold: "profit" when result >= MIN_ROI x cost, else "loss",
* units left and the flip is older than FAIL_DAYS or came back expired
  MAX_EXPIRIES times: "unsold" (failed); the units left are valued at the
  24 h price after the cut (UNSOLD_VALUE of it) to give an estimated result,
* otherwise "pending".

result = sales after the cut + value of the units left (unsold only)
         - cost - lost deposits
"""

from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass, field

from . import markets
from . import sellmodel as sm

# Settings, Flipping (tuning.py).
GROUP_MINUTES = 60      # purchases of one item this close together are one flip
FAIL_DAYS = 7           # units still unsold after this many days: failed
MAX_EXPIRIES = 3        # or after this many expired auctions
MIN_ROI = 0.0           # a sold flip succeeds when result / cost is above this
UNSOLD_VALUE = 1.0      # unsold units are worth this share of the 24 h price after the cut
HISTORY_DAYS = 90       # flips shown: bought in the last N days (0 = all)
ONLY_PLANNED = False    # only purchases with a planned resale price
# PR 5: the section of the Broker Buy list a purchase came from (my_buys.buy_for)
BUY_FOR_TEXT = {"flip": "Flips", "list": "Buy list", "craft": "Crafting",
                None: "Not recorded"}

STATUS_TEXT = {"profit": "Sold with profit", "loss": "Sold at a loss",
               "unsold": "Unsold (failed)", "pending": "Pending"}


def _rows(conn, sql: str, args=()) -> list[dict]:
    try:
        cur = conn.execute(sql, args)
    except sqlite3.OperationalError:
        return []
    names = [d[0] for d in cur.description]
    return [dict(zip(names, r)) for r in cur]


@dataclass
class FlipResults:
    flips: list = field(default_factory=list)
    summary: dict = field(default_factory=dict)


def group_buys(buys: list[dict], minutes: float) -> list[dict]:
    """One flip per run of purchases of the same item (and suffix, market and
    character) at most `minutes` apart. buys need bought_at, quantity,
    unit_price, item_id, suffix, market, character, target_price."""
    out: list[dict] = []
    last: dict = {}
    for b in sorted(buys, key=lambda b: b["bought_at"]):
        key = (b["item_id"], b.get("suffix") or "", b.get("market") or "",
               b.get("character") or "")
        f = last.get(key)
        if f is not None and b["bought_at"] - f["last_at"] <= minutes * 60:
            f["units"] += b["quantity"]
            f["cost"] += b["quantity"] * b["unit_price"]
            f["last_at"] = b["bought_at"]
            f["buys"] += 1
            if b.get("target_price"):
                f["target"] = b["target_price"]
            continue
        f = {"item_id": b["item_id"], "suffix": b.get("suffix") or "",
             "market": b.get("market") or "", "character": b.get("character") or "",
             "bought_at": b["bought_at"], "last_at": b["bought_at"],
             "units": b["quantity"], "cost": b["quantity"] * b["unit_price"],
             "target": b.get("target_price"), "buys": 1, "source": b.get("source") or "",
             "buy_for": BUY_FOR_TEXT.get(b.get("buy_for"), BUY_FOR_TEXT[None])}
        last[key] = f
        out.append(f)
    return out


def follow(flips: list[dict], results: list[dict]) -> None:
    """Walks the flips of one item and its mailbox results in time order
    (first in, first out) and fills sold, revenue, deposits, expiries,
    returns, last_sale_at of every flip."""
    for f in flips:
        f.update(left=f["units"], sold=0, revenue=0, deposits=0, expiries=0, returns=0,
                 last_sale_at=None)
    events = sorted([(f["bought_at"], 0, i) for i, f in enumerate(flips)]
                    + [(r["received_at"], 1, i) for i, r in enumerate(results)])
    open_: list[dict] = []
    for _t, kind, i in events:
        if kind == 0:
            open_.append(flips[i])
            continue
        r = results[i]
        open_ = [f for f in open_ if f["left"] > 0]
        if not open_:
            continue
        qty = r.get("quantity") or 0
        if r["outcome"] == "sold":
            per_unit = (r.get("net") or 0) / qty if qty else 0
            left = qty
            for f in open_:
                if left <= 0:
                    break
                take = min(left, f["left"])
                f["left"] -= take
                f["sold"] += take
                f["revenue"] += per_unit * take
                f["last_sale_at"] = r["received_at"]
                left -= take
        else:
            f = open_[0]
            f["deposits"] += r.get("deposit") or 0
            f["returns"] += 1
            if r["outcome"] == "expired":
                f["expiries"] += 1


def classify(f: dict, now: int, unit_value: float | None) -> None:
    """Sets status and result of one followed flip."""
    cost = f["cost"]
    if f["left"] <= 0:
        result = f["revenue"] - cost - f["deposits"]
        f["status"] = "profit" if result > MIN_ROI * cost else "loss"
        f["closed_at"] = f["last_sale_at"]
    elif (FAIL_DAYS and now - f["bought_at"] >= FAIL_DAYS * 86400) or \
            (MAX_EXPIRIES and f["expiries"] >= MAX_EXPIRIES):
        held = f["left"] * (unit_value or 0) * UNSOLD_VALUE
        f["held_value"] = int(held)
        result = f["revenue"] + held - cost - f["deposits"]
        f["status"] = "unsold"
        f["closed_at"] = None
    else:
        f["status"] = "pending"
        f["result"] = None
        f["roi"] = None
        f["status_text"] = STATUS_TEXT["pending"]
        return
    f["result"] = int(round(result))
    f["roi"] = result / cost if cost else None
    f["status_text"] = STATUS_TEXT[f["status"]]


def summarize(flips: list[dict]) -> dict:
    closed = [f for f in flips if f["status"] != "pending"]
    won = [f for f in closed if f["status"] == "profit"]
    failed = [f for f in closed if f["status"] != "profit"]
    gains = sum(f["result"] for f in closed if f["result"] > 0)
    losses = sum(f["result"] for f in closed if f["result"] < 0)
    cost = sum(f["cost"] for f in closed)
    net = gains + losses
    return {
        "attempted": len(flips), "closed": len(closed), "succeeded": len(won),
        "failed": len(failed), "pending": len(flips) - len(closed),
        "sold_at_loss": sum(1 for f in closed if f["status"] == "loss"),
        "unsold": sum(1 for f in closed if f["status"] == "unsold"),
        "won": gains, "lost": losses, "net": net, "cost": cost,
        "profitability": net / cost if cost else None,
        "success_rate": len(won) / len(closed) if closed else None,
        "pending_cost": sum(f["cost"] for f in flips if f["status"] == "pending"),
    }


def load(conn, region: str, home_market: str, now: float | None = None,
         days: int | None = None) -> FlipResults:
    now = int(now or time.time())
    days = HISTORY_DAYS if days is None else days
    buys = _rows(conn, "SELECT item_id, suffix, market, character, bought_at, quantity,"
                 " unit_price, target_price, source, buy_for FROM my_buys"
                 " WHERE region = ? AND paper = 0", (region,)) or _rows(
        conn, "SELECT item_id, suffix, market, character, bought_at, quantity, unit_price,"
        " target_price, source FROM my_buys WHERE region = ? AND paper = 0", (region,))
    # PR 5 (A4-17): reagents bought for crafting are not flips (they are used up)
    crafts = [b for b in buys if b.get("buy_for") == "craft"]
    buys = [b for b in buys if b.get("buy_for") != "craft"]
    if ONLY_PLANNED:
        buys = [b for b in buys if b.get("target_price")]
    if not buys:
        return FlipResults(summary=summarize([]))
    flips = group_buys(buys, GROUP_MINUTES)
    results: dict = {}
    for r in _rows(conn, "SELECT r.item_id, r.received_at, r.outcome, r.quantity, r.net,"
                   " r.deposit, a.suffix FROM my_auction_results r LEFT JOIN auctions a"
                   " ON a.region = r.region AND a.house_id = r.house_id"
                   " AND a.auction_id = r.auction_id WHERE r.region = ? AND r.item_id IS NOT NULL"
                   " ORDER BY r.received_at", (region,)) or _rows(
            conn, "SELECT item_id, received_at, outcome, quantity, net, deposit"
            " FROM my_auction_results WHERE region = ? AND item_id IS NOT NULL"
            " ORDER BY received_at", (region,)):
        results.setdefault(r["item_id"], []).append(r)
    by_item: dict = {}
    for f in flips:
        by_item.setdefault(f["item_id"], {}).setdefault(f.get("suffix") or "", []).append(f)
    for item, groups in by_item.items():
        rs = results.get(item, [])
        if len(groups) == 1:
            follow(next(iter(groups.values())), rs)
            continue
        # T4: random-suffix gear: a mail whose API auction is known goes to the
        # flips of its suffix; one without goes to the flips without a suffix
        for sfx, fl in groups.items():
            follow(fl, [r for r in rs if (r.get("suffix") or "") == sfx])
    prices = {}
    for r in _rows(conn, "SELECT scope, item_id, suffix, price_24h_80, p50, min_price_now,"
                   " floor_price, demand_24h_p50 FROM item_kpis WHERE region = ?", (region,)):
        prices[(r["scope"], r["item_id"], r["suffix"])] = r
    names = {r["item_id"]: r["name"] for r in _rows(conn, "SELECT item_id, name FROM items")}
    since = now - days * 86400 if days else 0
    out = FlipResults()
    for f in flips:
        if f["bought_at"] < since:
            continue
        market = f["market"] if markets.is_market(f["market"]) else home_market
        k = prices.get((market, f["item_id"], f["suffix"])) or \
            prices.get((market, f["item_id"], "")) or {}
        price = k.get("price_24h_80") or k.get("p50") or k.get("min_price_now")
        cut = sm.cut_of(markets.faction_of(market)) if market else sm.CUT_FACTION
        # F3: the units left at their liquidation value, per unit
        left = max(1, f["units"] - (f.get("sold") or 0)) if "sold" in f else f["units"]
        unit_value = (sm.liquidation_value(left, price, k.get("floor_price"),
                                           k.get("demand_24h_p50"), cut) / left
                      if price else None)
        classify(f, now, unit_value)
        f["name"] = names.get(f["item_id"]) or f"Item {f['item_id']}"
        f["unit_price"] = f["cost"] // f["units"] if f["units"] else 0
        f["market_name"] = markets.name(market) if market else ""
        f["revenue"] = int(round(f["revenue"]))
        f["age_days"] = (now - f["bought_at"]) / 86400
        out.flips.append(f)
    out.flips.sort(key=lambda f: -f["bought_at"])
    out.summary = summarize(out.flips)
    out.summary["days"] = days
    out.summary["craft_buys_left_out"] = len(crafts)   # PR 5: bought for crafting
    return out
