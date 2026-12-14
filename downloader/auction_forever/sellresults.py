"""Selling results: what your posts made with Price Broker Forever earned,
what the auction house kept, and the extra margin over the cheapest auction
that the app's prices brought (Formulas & methodology, 9, "Selling results").

Every post made in the Price Broker tab (table my_posts, from the addon's
postLog) records since addon version 1.8.0 the cheapest unit price of the
other sellers at that moment (`lowest`, read from the tab's own search of the
item; `ah_state` = "done" when that search had answered).

The posts of one character and item are paired with the mailbox results of
that item (my_auction_results, from the scanner addon), in time order, first
in first out, by units (a commodity stack can sell in several parts):

* a sale takes units of the oldest open post sold at the same unit price
  (within PRICE_TOLERANCE) and posted before the mail, at most its listing
  time plus MATCH_SLACK_H earlier;
* an expired or cancelled auction takes units of the oldest open post in the
  same window, whatever its price.

Per post (deposit D for Q units):

    deposit recovered = D x units sold / Q          (returned with the sale)
    deposit lost      = D x units back / Q          (expired or cancelled)
    cut               = the cut of the sale mails (gross x cut rate when unknown)
    net               = gross - cut - deposit lost
    baseline          = lowest x (1 - BASELINE_UNDERCUT)
    extra margin      = (unit price - baseline) x units sold x (1 - cut rate)

The extra margin is counted only for sales whose post knew the cheapest other
auction; a post with no other seller is "nothing to compare with".
"""

from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass, field

from . import markets
from . import sellmodel as sm

# Settings, My auctions and alerts (tuning.py).
HISTORY_DAYS = 30          # posts of the last N days (0 = all)
BASELINE_UNDERCUT = 0.0    # the price you would have used without the app: lowest x (1 - this)
PRICE_TOLERANCE = 0.002    # a sale matches a post when its unit price is this close
MATCH_SLACK_H = 2.0        # a mail can arrive this long after the listing time ends

STATUS_TEXT = {"sold": "Sold", "partly": "Partly sold", "expired": "Expired",
               "cancelled": "Cancelled", "back": "Came back unsold", "listed": "Listed",
               "waiting": "Waiting for the mail"}


@dataclass
class SellResults:
    posts: list = field(default_factory=list)
    summary: dict = field(default_factory=dict)
    by_mode: list = field(default_factory=list)   # T2: summary per price mode
    promised: list = field(default_factory=list)  # T1: ownresults.promised rows


def _rows(conn, sql: str, args=()) -> list[dict]:
    try:
        cur = conn.execute(sql, args)
    except sqlite3.OperationalError:
        return []
    names = [d[0] for d in cur.description]
    return [dict(zip(names, r)) for r in cur]


def _window_end(post: dict) -> float:
    return post["posted_at"] + (post.get("duration_h") or 48) * 3600 + MATCH_SLACK_H * 3600


def pair(posts: list[dict], mails: list[dict], links: list | None = None) -> None:
    """Pairs the posts of ONE character and item with the mailbox results of
    that character and item. Fills on every post: sold, back, expired,
    cancelled (units), gross, cut (copper, None parts when unknown).
    links: when given, every (post, mail, units) taken is appended to it (PR 9
    compares this pairing with the unified engine, outcomes.py)."""
    posts.sort(key=lambda p: p["posted_at"])
    mail_ids = {m.get("auction_id") for m in mails if m.get("auction_id")}
    for p in posts:
        p.update(left=p["quantity"], sold=0, back=0, expired=0, cancelled=0, gross=0,
                 cut=0, cut_known=True, last_result_at=None)
    by_id = {p["auction_id"]: p for p in posts if p.get("auction_id")}
    for m in sorted(mails, key=lambda m: m["received_at"]):
        qty = m.get("quantity") or 0
        if qty <= 0:
            continue
        at = m["received_at"]
        sold = m["outcome"] == "sold"
        unit = m.get("unit_price") or ((m.get("gross") or 0) // qty if qty else 0)
        left = qty
        # T4: the mail of the very auction of a post (same auction id) goes to
        # that post; the others are paired by time, units and price
        own = by_id.get(m.get("auction_id")) if m.get("auction_id") else None
        for p in ([own] if own is not None else []) + posts:
            if left <= 0:
                break
            if p["left"] <= 0 or p["posted_at"] > at + 600 or at > _window_end(p):
                continue
            if p is not own and p.get("auction_id") and p["auction_id"] in mail_ids:
                continue   # its own mail is known: not paired by guess
            if p is not own and sold and unit and abs(unit - p["unit_price"]) > max(
                    1, p["unit_price"] * PRICE_TOLERANCE):
                continue
            take = min(left, p["left"])
            if links is not None:
                links.append((p, m, take))
            p["left"] -= take
            left -= take
            p["last_result_at"] = at
            if sold:
                p["sold"] += take
                gross = m.get("gross") or unit * qty
                p["gross"] += gross * take / qty
                if m.get("cut") is not None:
                    p["cut"] += m["cut"] * take / qty
                else:
                    p["cut_known"] = False
            else:
                p["back"] += take
                if m["outcome"] == "cancelled":
                    p["cancelled"] += take
                else:
                    p["expired"] += take


def account(p: dict, now: int, cut_rate: float) -> None:
    """Deposits, cut, net, extra margin and status of one paired post."""
    q = p["quantity"] or 1
    dep = p.get("deposit") or 0
    if not p["cut_known"]:
        p["cut"] = p["gross"] * cut_rate
    rate = p["cut"] / p["gross"] if p["gross"] else cut_rate
    p["deposit_recovered"] = dep * p["sold"] / q
    p["deposit_lost"] = dep * p["back"] / q
    p["deposit_pending"] = dep - p["deposit_recovered"] - p["deposit_lost"]
    p["net"] = p["gross"] - p["cut"] - p["deposit_lost"]
    lowest = p.get("lowest")
    p["comparable"] = bool(lowest and lowest > 0 and p.get("ah_state") == "done")
    if p["comparable"]:
        baseline = lowest * (1 - BASELINE_UNDERCUT)
        p["baseline"] = int(round(baseline))
        p["vs_lowest"] = p["unit_price"] / baseline - 1 if baseline else None
        p["extra_gross"] = (p["unit_price"] - baseline) * p["sold"]
        p["extra"] = p["extra_gross"] * (1 - rate)
    else:
        p["baseline"] = None
        p["vs_lowest"] = None
        p["extra_gross"] = None
        p["extra"] = None
    p["followed"] = bool(p.get("suggested")) and p["unit_price"] == p.get("suggested")
    if p["left"] > 0:
        if p["sold"]:
            p["status"] = "partly"
        else:
            p["status"] = "listed" if now <= _window_end(p) else "waiting"
    elif p["sold"] == q:
        p["status"] = "sold"
    elif p["sold"]:
        p["status"] = "partly"
    else:
        p["status"] = ("cancelled" if p["cancelled"] == p["back"] else
                       "expired" if p["expired"] == p["back"] else "back")
    if p["status"] == "partly":
        p["status_text"] = ("Partly sold, rest came back" if p["left"] <= 0 else
                            "Partly sold, rest listed" if now <= _window_end(p) else
                            "Partly sold, rest waiting for the mail")
    else:
        p["status_text"] = STATUS_TEXT[p["status"]]
    for k in ("gross", "cut", "deposit_recovered", "deposit_lost", "deposit_pending", "net",
              "extra_gross", "extra"):
        if p.get(k) is not None:
            p[k] = int(round(p[k]))


def summarize(posts: list[dict]) -> dict:
    sold = [p for p in posts if p["sold"]]
    compared = [p for p in sold if p["comparable"]]
    gross = sum(p["gross"] for p in posts)
    cut = sum(p["cut"] for p in posts)
    lost = sum(p["deposit_lost"] for p in posts)
    ended_units = sum(p["sold"] + p["back"] for p in posts)
    units_sold = sum(p["sold"] for p in posts)
    extra = sum(p["extra"] for p in compared)
    base_value = sum(p["baseline"] * p["sold"] for p in compared)
    return {
        "posts": len(posts), "units": sum(p["quantity"] for p in posts),
        "listed_units": sum(p["left"] for p in posts if p["status"] in ("listed", "partly")),
        "waiting_units": sum(p["left"] for p in posts if p["status"] == "waiting"),
        "sales": len(sold), "units_sold": units_sold,
        "units_back": sum(p["back"] for p in posts),
        "sell_through": units_sold / ended_units if ended_units else None,
        "deposits": sum(p.get("deposit") or 0 for p in posts),
        "deposits_unknown": sum(1 for p in posts if not p.get("deposit")),
        "deposit_recovered": sum(p["deposit_recovered"] for p in posts),
        "deposit_lost": lost,
        "deposit_pending": sum(p["deposit_pending"] for p in posts),
        "gross": gross, "cut": cut, "cut_share": cut / gross if gross else None,
        "net": gross - cut - lost, "ah_kept": cut + lost,
        "extra": extra, "extra_gross": sum(p["extra_gross"] for p in compared),
        "extra_share": (sum(p["extra_gross"] for p in compared) / base_value
                        if base_value else None),
        "compared": len(compared), "not_compared": len(sold) - len(compared),
        "followed": sum(1 for p in compared if p["followed"]),
        "extra_followed": sum(p["extra"] for p in compared if p["followed"]),
        "above": sum(1 for p in compared if p["extra_gross"] > 0),
    }


def load(conn, region: str, now: float | None = None, days: int | None = None) -> SellResults:
    now = int(now or time.time())
    days = HISTORY_DAYS if days is None else days
    since = now - days * 86400 if days else 0
    posts = _rows(conn, "SELECT * FROM my_posts WHERE region = ? AND posted_at >= ?",
                  (region, since))
    if not posts:
        return SellResults(summary=summarize([]))
    from .ownresults import trusted_id
    for p in posts:
        p["auction_id"] = trusted_id(p)   # PR 4: a guessed id never pairs a mail
    mails = _rows(conn, "SELECT character, received_at, outcome, item_id, quantity,"
                  " unit_price, gross, cut, auction_id FROM my_auction_results WHERE region = ?"
                  " AND item_id IS NOT NULL AND received_at >= ?", (region, since - 600))
    by_key: dict = {}
    for p in posts:
        p.setdefault("lowest", None)
        p.setdefault("ah_state", None)
        by_key.setdefault((p["character"].lower(), p["item_id"]), ([], []))[0].append(p)
    for m in mails:
        key = ((m["character"] or "").lower(), m["item_id"])
        if key in by_key:
            by_key[key][1].append(m)
    for ps, ms in by_key.values():
        pair(ps, ms)
    names = {r["item_id"]: r["name"] for r in _rows(conn, "SELECT item_id, name FROM items")}
    out = SellResults()
    for p in posts:
        market = p.get("market") or ""
        rate = sm.cut_of(markets.faction_of(market)) if markets.is_market(market) \
            else sm.CUT_FACTION
        account(p, now, rate)
        p["name"] = p.get("name") or names.get(p["item_id"]) or f"Item {p['item_id']}"
        p["market_name"] = markets.name(market) if markets.is_market(market) else market
        p["total"] = p["unit_price"] * p["quantity"]
        out.posts.append(p)
    out.posts.sort(key=lambda p: -p["posted_at"])
    out.summary = summarize(out.posts)
    out.summary["days"] = days
    out.by_mode = by_mode(out.posts)
    return out


MODE_NAMES = {"app": "App", "smart": "Smart", "undercut": "Undercut", "flip": "Flip",
              None: "Unknown (addon before 1.8.0)"}


def by_mode(posts: list[dict]) -> list[dict]:
    """T2: the summary of the posts made with each price mode of Price
    Broker Forever (App, Smart, Undercut, Flip), plus the gold per hour:
    net / hours the units were listed until they sold or came back."""
    groups: dict = {}
    for p in posts:
        groups.setdefault(p.get("price_mode"), []).append(p)
    rows = []
    for mode, ps in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        s = summarize(ps)
        hours = 0.0
        for p in ps:
            end = p.get("last_result_at")
            if end and p["left"] <= 0:
                hours += max(0.0, (end - p["posted_at"]) / 3600)
        s.update(mode=mode, mode_name=MODE_NAMES.get(mode, str(mode)),
                 gold_per_hour=(s["net"] / hours) if hours > 0 else None)
        rows.append(s)
    return rows
