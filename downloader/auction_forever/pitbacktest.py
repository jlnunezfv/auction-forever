"""Point-in-time backtesting (Phase 0 PR 7A, docs/audit/16_PR7_POINT_IN_TIME_BACKTEST.md).

Replays pricing policies on your own past posts, each priced only with what
was available when the post was made, and scores them on what really
happened. It is an offline, read-only tool: it never writes to the app's
databases, never changes a price, a setting or a rule, and declares no policy
better than another (simulated results are not evidence of superiority,
04 §4.6).

    python -m auction_forever.pitbacktest <data>/backups 20261214-030000 \\
        --now 1797220000 --days 30 [--out report.json]
    python -m auction_forever.pitbacktest <data>/backups 20261214-030000 \\
        --now 1797220000 --days 30 --extract-to <dir> [--budget 150]

Unit of the replay: an **opportunity** = one of your own posts (my_posts)
whose observed result is complete (every unit came back by mail: sold or
expired) at `now`. Every policy is priced on the same opportunities.

Policies (none optimised here):

* ``observed``  the price you posted (what really happened);
* ``champion``  cheapest other auction minus the minimum valid decrement
  (1 copper): from the Price Broker search on screen at the post (``lowest``,
  when that search had answered: written by the addon at that moment), else,
  in the approximate replay only, from the API picture of the house;
* ``app_rec``   the app's recommended price of the newest daily statistics
  picture published in the app before the post (kpi_snapshots,
  available_at <= t; PR 5).

Two replays, never mixed (review P0-23):

* **strict**: only what is known to have been available at t. The database
  stores when an API picture was *taken* (taken_at, the data time), not when
  the app downloaded it, so no API picture is ever available in the strict
  replay: the champion comes from the search on screen or has no decision.
* **approximate**: an API picture is assumed available ``delay`` seconds after
  it was taken, for each delay of DELAYS (sensitivity). Its cheapest price is
  the picture's own per-item minimum (item_snapshots / variant_snapshots:
  exactly the auctions in that picture); only when those were not kept is the
  book rebuilt from first and last sightings, which assumes the auction was
  listed in between (counted and reported as ``reconstructed``).

A decision never reads an auction's end, outcome, units left, cancel signal or
p_sold, which are known only later.

Outcomes, kept apart by evidence level:

* ``observed``   the policy's price is exactly the posted price (review
  P1-26: one copper is another action): the mailbox result (L1), with how the
  mails were tied to the post: confirmed (same auction id), unique (no other
  post could take them) or heuristic;
* ``simulated``  another price, commodities only, in the house the item was
  posted in: all the stack sells within the post's listing time when at least
  its units were bought at a higher unit price in (t, t + listing time] from
  auctions not identified as your own (the pricing-redesign rule); the
  deposit is lost on what does not sell;
* ``censored``   the listing time ends after `now`: not known yet, never a
  failure (review P0-24);
* ``not_simulated`` gear (no rule), no listing time, or the house unknown.

The same rule on the observed price gives the ``inferred`` outcome, validated
against the observed one (confusion matrix and errors, review P1-27).

Data-bias corrections (04 §8.1), each a flag of the replay, default off; the
baseline S0 runs with every flag off, S1 / S2 alone, S3 both; the app never
reads these flags:

* ``reappear`` (A2-01): an auction seen again at or after its end is no sale;
* ``cap_units``: no sale counts more units than were listed.

Reproducibility: the report holds the inputs (a hash of every table the
replay reads, now, window, flags, effective settings, code commit and file
hashes) and a SHA-256 of its results; the same inputs give the same bytes.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import sqlite3
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import markets
from . import sellmodel as sm
from . import sellresults

REPORT_VERSION = 2
POLICIES = ("observed", "champion", "app_rec")
CORRECTIONS = ("reappear", "cap_units")
SCENARIOS = (("S0", ()), ("S1", ("reappear",)), ("S2", ("cap_units",)),
             ("S3", ("reappear", "cap_units")))
DELAYS = (0, 300, 900, 3600)  # approximate replay: picture available this long after taken_at
DECREMENT = 1                 # minimum valid decrement of a price (copper)
BOOTSTRAP = 1000              # item-cluster bootstrap draws for the paired differences
SEED = 20261214               # fixed: the same inputs give the same report
SCORED = ("observed", "simulated")
CODE_FILES = ("pitbacktest", "sellresults", "ownresults", "markets", "sellmodel",
              "kpisnapshot", "homehouse")
EXTRACT_STAMP = "pit"         # file names of an extract: history-pit.db ...


def modes() -> list[str]:
    return ["strict"] + [f"approx:{d}" for d in DELAYS]


@dataclass
class Opportunity:
    key: str
    character: str
    realm: str
    market: str
    item_id: int
    suffix: str
    quantity: int
    posted_at: int
    duration_h: int | None
    deposit: int
    commodity: bool
    unit_price: int
    lowest: int | None
    ah_state: str | None
    cut: float
    house: int | None = None
    house_source: str = "unknown"
    observed: dict = field(default_factory=dict)


class Context:
    """What a replay reads once: market houses, your house, your auction ids
    and characters, and the caches of one report."""

    def __init__(self, conn, region: str, now: int):
        self.conn = conn
        self.region = region
        self.now = int(now)
        self.houses_of = market_houses(conn, region)
        self.home = home_houses(conn, region)
        self.own_ids, self.own_chars = own_identity(conn, region, self.now)
        self.raw_sales: dict = {}
        self.has_aggregate: dict = {}

    def house_of(self, market: str) -> tuple[int | None, str]:
        """The house a post of this market was made in, when it can be told:
        your house for that faction (in-game scans / Settings), else the only
        house of the market with API data. Never several houses together."""
        houses = self.houses_of.get(market, [])
        faction = markets.faction_of(market) if markets.is_market(market) else None
        h = self.home.get(faction) if faction else None
        if h is not None and h in houses:
            return h, "home_house"
        if len(houses) == 1:
            return houses[0], "only_market_house"
        return None, "unknown"


# -- opening a consistent copy ------------------------------------------------------------
def open_backup(folder: Path, stamp: str) -> sqlite3.Connection:
    """The three parts of a backup, immutable and read-only (dataquality)."""
    from .dataquality import open_backup as _open
    return _open(Path(folder), stamp)


def _rows(conn, sql: str, args=()) -> list:
    try:
        return conn.execute(sql, args).fetchall()
    except sqlite3.OperationalError:     # a table this database does not have
        return []


# -- what was available at t ---------------------------------------------------------------
def market_houses(conn, region: str) -> dict[str, list[int]]:
    rows = conn.execute(
        f"SELECT DISTINCT s.house_id, {markets.MARKET_SQL} FROM snapshots s"
        " LEFT JOIN houses h ON h.region = s.region AND h.house_id = s.house_id"
        " WHERE s.region = ? ORDER BY s.house_id", (region,)).fetchall()
    out: dict[str, list[int]] = {}
    for house, market in rows:
        out.setdefault(market, []).append(int(house))
    return out


def home_houses(conn, region: str) -> dict[str, int]:
    from . import homehouse
    try:
        found = homehouse.detect(conn, region)
        found.update({f: h for f, h in homehouse.stored_home(conn, region).items()
                      if f not in found})
        return found
    except sqlite3.OperationalError:
        return {}


def own_identity(conn, region: str, now: int) -> tuple[set, set]:
    """Auction ids known to be yours (sure ids of your posts made before now,
    auctions your mails received by now were matched to) and your
    characters' names (lower case). Cut at now by the time of the post or
    mail; how sure an id is (id_match) and which API auction a mail was
    matched to are the backup's final state: retrospective evidence."""
    from .ownresults import trusted_id
    ids: set = set()
    chars: set = set()
    cur = None
    try:
        cur = conn.execute("SELECT * FROM my_posts WHERE region = ? AND posted_at < ?",
                           (region, now))
    except sqlite3.OperationalError:
        pass
    if cur is not None:
        names = [d[0] for d in cur.description]
        for r in cur:
            p = dict(zip(names, r))
            chars.add(_name(p["character"]))
            a = trusted_id(p)
            if a:
                ids.add(int(a))
    for character, aid in _rows(conn, "SELECT character, auction_id FROM my_auction_results"
                                " WHERE region = ? AND received_at <= ?", (region, now)):
        chars.add(_name(character))
        if aid:
            ids.add(int(aid))
    chars.discard("")
    return ids, chars


def _name(s) -> str:
    return (s or "").split("-")[0].strip().lower()


def available_snapshot(conn, region: str, house: int, t: int, mode: str):
    """(id, taken_at) of the newest API picture of a house available at t,
    or None. Strict: none (no download time is stored). Approximate with
    delay d: taken_at + d <= t."""
    if mode == "strict":
        return None
    delay = int(mode.split(":")[1])
    row = conn.execute("SELECT id, taken_at FROM snapshots WHERE region=? AND house_id=?"
                       " AND taken_at <= ? ORDER BY taken_at DESC LIMIT 1",
                       (region, house, int(t) - delay)).fetchone()
    return (int(row[0]), int(row[1])) if row else None


def book_min(ctx: Context, house: int, item: int, suffix: str, snap: tuple):
    """(cheapest unit price | None, membership) of an item in one API picture.
    'snapshot_aggregate': the picture's own per-item minimum (exactly its
    auctions); 'reconstructed': the per-item rows of that picture were not
    kept, so the auctions first seen at or before it and last seen at or
    after it are used (assumes they were listed in between)."""
    conn = ctx.conn
    sid, taken = snap
    if sid not in ctx.has_aggregate:
        ctx.has_aggregate[sid] = bool(_rows(conn, "SELECT 1 FROM item_snapshots WHERE"
                                            " snapshot_id = ? LIMIT 1", (sid,)))
    if ctx.has_aggregate[sid]:
        variants = _rows(conn, "SELECT suffix, min_price FROM variant_snapshots"
                         " WHERE snapshot_id = ? AND item_id = ?", (sid, item))
        if variants:
            price = next((p for s, p in variants if s == suffix), None)
        elif suffix:
            price = None          # no suffixed auction of the item in the picture
        else:
            row = _rows(conn, "SELECT min_price FROM item_snapshots WHERE snapshot_id = ?"
                        " AND item_id = ?", (sid, item))
            price = row[0][0] if row else None
        return (int(price) if price else None), "snapshot_aggregate"
    row = conn.execute(
        "SELECT MIN(unit_price) FROM auctions WHERE region=? AND house_id=? AND item_id=?"
        " AND COALESCE(suffix, '')=? AND first_seen <= ? AND last_seen >= ?"
        " AND unit_price IS NOT NULL", (ctx.region, house, item, suffix, taken, taken)).fetchone()
    return (int(row[0]) if row and row[0] else None), "reconstructed"


def app_rec_at(conn, region: str, market: str, item: int, suffix: str, t: int) -> dict | None:
    from . import kpisnapshot
    try:
        row = kpisnapshot.known_at(conn, region, market, item, t, suffix)
    except sqlite3.OperationalError:     # a database from before PR 5
        return None
    if not row or not row.get("rec_price"):
        return None
    return {"price": int(row["rec_price"]), "run_id": row.get("run_id"),
            "available_at": row.get("available_at")}


def decide(ctx: Context, opp: Opportunity, mode: str) -> dict:
    """Every policy's decision for one opportunity, from data available at
    its time only. {policy: {"price": int | None, "source": str, ...}}."""
    t = opp.posted_at
    out: dict = {"observed": {"price": opp.unit_price, "source": "post"}}
    if opp.ah_state == "done" and opp.lowest and opp.lowest > DECREMENT:
        out["champion"] = {"price": opp.lowest - DECREMENT, "source": "ingame_search"}
    elif opp.house is None:
        out["champion"] = {"price": None, "source": "house_unknown"}
    elif mode == "strict":
        out["champion"] = {"price": None, "source": "api_availability_unknown"}
    else:
        snap = available_snapshot(ctx.conn, ctx.region, opp.house, t, mode)
        if snap is None:
            out["champion"] = {"price": None, "source": "no_snapshot"}
        else:
            low, membership = book_min(ctx, opp.house, opp.item_id, opp.suffix, snap)
            out["champion"] = ({"price": max(1, low - DECREMENT), "source": "api_book",
                                "snapshot": snap[1], "membership": membership}
                               if low else {"price": None, "source": "empty_book",
                                            "snapshot": snap[1], "membership": membership})
    rec = app_rec_at(ctx.conn, ctx.region, opp.market, opp.item_id, opp.suffix, t)
    out["app_rec"] = ({"price": rec["price"], "source": "kpi_snapshot", "run_id": rec["run_id"],
                       "available_at": rec["available_at"]} if rec
                      else {"price": None, "source": "no_snapshot"})
    return out


# -- what happened ---------------------------------------------------------------------------
def raw_sales(ctx: Context, opp: Opportunity) -> list[tuple]:
    """Every API sale of the item in the post's house ended in its listing
    window: (auction id, unit price, sold units, listed units, last seen,
    ended at, attribution). The window ends at or before now (evaluation
    horizon), but outcome, sold units, last seen and cancel signal are read
    as the backup holds them (evidence vintage): a later picture may have
    revised them after now (review P0-24b). Those revisions are counted
    (evidence_vintage); no historical version of a label is stored, so the
    outcome is not an exact reconstruction of what was known at now. A
    decision never reads these fields."""
    key = opp.key
    if key in ctx.raw_sales:
        return ctx.raw_sales[key]
    a, b = opp.posted_at, opp.posted_at + int(opp.duration_h or 0) * 3600
    rows = ctx.conn.execute(
        "SELECT auction_id, unit_price, sold_quantity, start_quantity, last_seen, ended_at"
        " FROM auctions WHERE region=? AND house_id=? AND item_id=? AND COALESCE(suffix, '')=?"
        " AND ended_at > ? AND ended_at <= ? AND outcome='sold'"
        " AND COALESCE(cancel_signal, '')='' AND unit_price IS NOT NULL"
        " ORDER BY unit_price, ended_at, auction_id",
        (ctx.region, opp.house, opp.item_id, opp.suffix, a, b)).fetchall()
    out = []
    for aid, price, sold, start, last_seen, ended in rows:
        out.append((int(aid), int(price), int(sold or 0), int(start or 0), last_seen, ended,
                    attribution(ctx, opp.house, int(aid))))
    ctx.raw_sales[key] = out
    return out


def attribution(ctx: Context, house: int | None, aid: int) -> str:
    """own (one of your sure auction ids, or a seller of yours seen in game),
    external (a seller seen in game who is not you) or unknown (the API has
    no seller)."""
    if aid in ctx.own_ids:
        return "own"
    row = _rows(ctx.conn, "SELECT seller FROM addon_sellers WHERE region=? AND house_id=?"
                " AND auction_id=? AND seen_at <= ?", (ctx.region, house, aid, ctx.now))
    if not row or not row[0][0]:
        return "unknown"
    return "own" if _name(row[0][0]) in ctx.own_chars else "external"


def sales(raw: list[tuple], flags: tuple) -> list[tuple[int, int, str]]:
    """(unit price, units, attribution) under the correction flags."""
    out = []
    for _aid, price, sold, start, last_seen, ended, who in raw:
        if "reappear" in flags and last_seen is not None and ended is not None \
                and last_seen >= ended:
            continue
        units = min(sold, start) if "cap_units" in flags else sold
        if units > 0:
            out.append((price, units, who))
    return out


def simulate(sale_list: list[tuple[int, int, str]], price: int, qty: int) -> int:
    """Units sold by a stack of `qty` at `price`: all when others (auctions not
    identified as yours) bought at least `qty` units at a higher unit price in
    the window, else none."""
    above = sum(u for p, u, who in sale_list if p > price and who != "own")
    return qty if above >= qty else 0


def _net(opp: Opportunity, price: int, sold: int) -> float:
    unsold = opp.quantity - sold
    return sold * price * (1 - opp.cut) - opp.deposit * unsold / max(1, opp.quantity)


def gate(ctx: Context, opp: Opportunity) -> str | None:
    """Why the simulator cannot score this opportunity (None: it can)."""
    if not opp.commodity:
        return "gear"
    if not opp.duration_h:
        return "no_duration"
    if opp.house is None:
        return "house_unknown"
    if opp.posted_at + opp.duration_h * 3600 > ctx.now:
        return "censored"
    return None


def outcome(ctx: Context, opp: Opportunity, price: int | None, flags: tuple) -> dict:
    if price is None:
        return {"evidence": "no_decision"}
    if price == opp.unit_price:
        o = opp.observed
        return {"evidence": "observed", "sold": o["sold"], "net": o["net"],
                "method": o["method"]}
    why = gate(ctx, opp)
    if why == "censored":
        return {"evidence": "censored", "reason": "listing time ends after now"}
    if why:
        return {"evidence": "not_simulated", "reason": why}
    sold = simulate(sales(raw_sales(ctx, opp), flags), price, opp.quantity)
    return {"evidence": "simulated", "sold": sold, "net": round(_net(opp, price, sold), 4)}


def inferred(ctx: Context, opp: Opportunity, flags: tuple) -> dict:
    """The simulator applied to the posted price, to compare with what was observed."""
    why = gate(ctx, opp)
    if why:
        return {"state": why}
    sold = simulate(sales(raw_sales(ctx, opp), flags), opp.unit_price, opp.quantity)
    return {"state": "checked", "sold": sold,
            "net": round(_net(opp, opp.unit_price, sold), 4)}


# -- opportunities ---------------------------------------------------------------------------
def post_key(p: dict) -> str:
    return "|".join(str(x) for x in (p["character"], p.get("realm") or "", p["posted_at"],
                                     p["item_id"], p.get("suffix") or "", p.get("ident"),
                                     p["quantity"], p["unit_price"]))


def _pair_method(p: dict, group: list[dict], mail_ids: set) -> str:
    """How the mails were tied to this post: confirmed (its sure auction id is
    on a mail), unique (no other post of the character and item could take
    them: listing windows do not overlap) or heuristic (time, units, price)."""
    if p.get("auction_id") and p["auction_id"] in mail_ids:
        return "confirmed"
    a, b = p["posted_at"], sellresults._window_end(p)
    for q in group:
        if q is not p and q["posted_at"] <= b and sellresults._window_end(q) >= a:
            return "heuristic"
    return "unique"


def opportunities(ctx: Context, since: int) -> tuple[list[Opportunity], dict]:
    """Your posts in [since, now) with a complete observed result at now
    (mails received after now are not read). Cancelled units are censored:
    a post with any cancelled unit is left out (A3-37)."""
    conn, region, now = ctx.conn, ctx.region, ctx.now
    posts = sellresults._rows(conn, "SELECT * FROM my_posts WHERE region=? AND posted_at >= ?"
                              " AND posted_at < ?", (region, since, now))
    from .ownresults import trusted_id
    for p in posts:
        p["auction_id"] = trusted_id(p)
    mails = sellresults._rows(
        conn, "SELECT character, received_at, outcome, item_id, quantity, unit_price, gross,"
        " cut, auction_id FROM my_auction_results WHERE region=? AND item_id IS NOT NULL"
        " AND received_at >= ? AND received_at <= ?", (region, since - 600, now))
    by_key: dict = {}
    for p in posts:
        by_key.setdefault((p["character"].lower(), p["item_id"]), ([], []))[0].append(p)
    for m in mails:
        k = ((m["character"] or "").lower(), m["item_id"])
        if k in by_key:
            by_key[k][1].append(m)
    method = {}
    for k in sorted(by_key):
        group, group_mails = by_key[k]
        sellresults.pair(group, group_mails)
        ids = {m.get("auction_id") for m in group_mails if m.get("auction_id")}
        for p in group:
            method[id(p)] = _pair_method(p, group, ids)
    counts = {"posts": len(posts), "incomplete": 0, "cancelled": 0, "used": 0}
    out = []
    for p in posts:
        market = p.get("market") or ""
        cut = sm.cut_of(markets.faction_of(market)) if markets.is_market(market) \
            else sm.CUT_FACTION
        sellresults.account(p, now, cut)
        if p["left"] > 0:
            counts["incomplete"] += 1
            continue
        if p["cancelled"]:
            counts["cancelled"] += 1
            continue
        counts["used"] += 1
        house, source = ctx.house_of(market)
        out.append(Opportunity(
            key=post_key(p), character=p["character"], realm=p.get("realm") or "",
            market=market, item_id=int(p["item_id"]), suffix=p.get("suffix") or "",
            quantity=int(p["quantity"] or 1), posted_at=int(p["posted_at"]),
            duration_h=int(p["duration_h"]) if p.get("duration_h") else None,
            deposit=int(p.get("deposit") or 0), commodity=bool(p.get("commodity")),
            unit_price=int(p["unit_price"]), lowest=p.get("lowest"),
            ah_state=p.get("ah_state"), cut=cut, house=house, house_source=source,
            observed={"sold": int(p["sold"]), "net": round(float(p["net"]), 4),
                      "status": p["status"], "method": method[id(p)]}))
    out.sort(key=lambda o: (o.posted_at, o.key))
    return out, counts


# -- the replay ------------------------------------------------------------------------------
def replay(ctx: Context, opps: list[Opportunity], decisions: dict, flags: tuple) -> list[dict]:
    """One scenario of one replay mode: every policy's outcome per opportunity."""
    rows = []
    for o in opps:
        dec = decisions[o.key]
        rows.append({"key": o.key, "item_id": o.item_id, "market": o.market,
                     "house": o.house, "house_source": o.house_source,
                     "posted_at": o.posted_at, "quantity": o.quantity,
                     "commodity": o.commodity, "duration_h": o.duration_h,
                     "decisions": dec,
                     "outcomes": {pol: outcome(ctx, o, dec[pol]["price"], flags)
                                  for pol in POLICIES},
                     "observed": o.observed, "inferred": inferred(ctx, o, flags)})
    return rows


def summarize(rows: list[dict]) -> dict:
    """Per policy and evidence level; equivalent opportunities; simulator check."""
    per: dict = {}
    for pol in POLICIES:
        acc: dict = {}
        for r in rows:
            o = r["outcomes"][pol]
            level = o["evidence"] + (f":{o['method']}" if o["evidence"] == "observed" else "")
            a = acc.setdefault(level, {"n": 0, "net": 0.0, "sold_units": 0, "units": 0})
            a["n"] += 1
            if "net" in o:
                a["net"] = round(a["net"] + o["net"], 4)
                a["sold_units"] += o["sold"]
                a["units"] += r["quantity"]
        per[pol] = acc
    check = validation(rows)
    common = [r for r in rows if all(r["outcomes"][p]["evidence"] in SCORED for p in POLICIES)]
    equivalent: dict = {"n": len(common), "items": len({r["item_id"] for r in common})}
    for pol in POLICIES:
        equivalent[pol] = _totals(common, pol)
    pairs = {}
    for pol in POLICIES:
        if pol == "champion":
            continue
        both = [r for r in rows if r["outcomes"][pol]["evidence"] in SCORED
                and r["outcomes"]["champion"]["evidence"] in SCORED]
        pairs[f"{pol}_vs_champion"] = {
            "n": len(both), "items": len({r["item_id"] for r in both}),
            pol: _totals(both, pol), "champion": _totals(both, "champion"),
            f"{pol}_minus_champion": paired(both, pol, "champion"),
            "simulator_uncertainty": {
                "simulated_outcomes": sum(r["outcomes"][p]["evidence"] == "simulated"
                                          for r in both for p in (pol, "champion")),
                "validation_net_mae": check["net_mae"],
                "validation_accuracy": check["accuracy"],
                "note": "the interval above is sampling uncertainty only; the simulator's"
                        " own error (validation) is not in it"}}
    return {"by_policy": per, "equivalent": equivalent, "pairs": pairs,
            "simulator_validation": check,
            "note": "simulated outcomes are counterfactual estimates, not observed results:"
                    " no policy is declared better from them (04 §4.6)"}


def _totals(rows, pol) -> dict:
    return {"net": round(sum(r["outcomes"][pol]["net"] for r in rows), 4),
            "observed": sum(r["outcomes"][pol]["evidence"] == "observed" for r in rows),
            "simulated": sum(r["outcomes"][pol]["evidence"] == "simulated" for r in rows)}


def validation(rows: list[dict]) -> dict:
    """The simulator on the posted price against what was observed (review
    P1-27). Positive = at least one unit sold."""
    states: dict = {}
    for r in rows:
        s = r["inferred"]["state"]
        states[s] = states.get(s, 0) + 1
    checked = [r for r in rows if r["inferred"]["state"] == "checked"]
    tp = fp = fn = tn = partial = 0
    qty_err = net_err = net_abs = 0.0
    for r in checked:
        pred = r["inferred"]["sold"] > 0
        real = r["observed"]["sold"] > 0
        tp += pred and real
        fp += pred and not real
        fn += (not pred) and real
        tn += (not pred) and (not real)
        partial += 0 < r["observed"]["sold"] < r["quantity"]
        qty_err += abs(r["inferred"]["sold"] - r["observed"]["sold"])
        d = r["inferred"]["net"] - r["observed"]["net"]
        net_err += d
        net_abs += abs(d)
    n = len(checked)

    def ratio(a, b):
        return round(a / b, 6) if b else None
    commodity = sum(1 for r in rows if r["commodity"])
    return {"n": n, "commodity_opportunities": commodity,
            "coverage": ratio(n, commodity), "states": dict(sorted(states.items())),
            "confusion": {"tp": tp, "fp": fp, "fn": fn, "tn": tn},
            "accuracy": ratio(tp + tn, n), "precision": ratio(tp, tp + fp),
            "recall": ratio(tp, tp + fn), "specificity": ratio(tn, tn + fp),
            "majority_baseline": ratio(max(tp + fn, fp + tn), n),
            "partial_sales": partial,
            "sold_units_mae": ratio(qty_err, n),
            "net_mean_error": ratio(net_err, n), "net_mae": ratio(net_abs, n),
            "definition": "positive = at least one unit sold; net error = simulated minus"
                          " observed, copper per post; the simulator sells all or nothing"}


def paired(rows: list[dict], a: str, b: str) -> dict:
    """Mean paired net difference a MINUS b per opportunity (copper), with an
    item-cluster bootstrap 95 % interval (fixed seed): sampling uncertainty."""
    label = f"{a} minus {b}, copper per opportunity"
    if not rows:
        return {"definition": label, "n": 0, "mean": None, "low": None, "high": None}
    diffs: dict = {}
    for r in rows:
        diffs.setdefault(r["item_id"], []).append(r["outcomes"][a]["net"] - r["outcomes"][b]["net"])
    items = sorted(diffs)
    n = sum(len(v) for v in diffs.values())
    mean = sum(sum(v) for v in diffs.values()) / n
    rng = random.Random(SEED)
    means = []
    for _ in range(BOOTSTRAP):
        pick = [diffs[items[rng.randrange(len(items))]] for _ in items]
        k = sum(len(v) for v in pick)
        means.append(sum(sum(v) for v in pick) / k)
    means.sort()
    return {"definition": label, "n": n, "items": len(items), "mean": round(mean, 4),
            "low": round(means[int(0.025 * (BOOTSTRAP - 1))], 4),
            "high": round(means[int(0.975 * (BOOTSTRAP - 1))], 4)}


def corrections(base: list[dict], scenario: list[dict]) -> dict:
    """What one scenario changed against S0 of the same replay mode."""
    changed = {pol: 0 for pol in POLICIES}
    delta = {pol: 0.0 for pol in POLICIES}
    inferred_changed = 0
    for r0, r1 in zip(base, scenario):
        for pol in POLICIES:
            o0, o1 = r0["outcomes"][pol], r1["outcomes"][pol]
            if o0 != o1:
                changed[pol] += 1
            delta[pol] = round(delta[pol] + o1.get("net", 0.0) - o0.get("net", 0.0), 4)
        inferred_changed += r0["inferred"] != r1["inferred"]
    return {"outcomes_changed": changed, "net_delta_s_minus_s0": delta,
            "inferred_changed": inferred_changed}


def sale_units(ctx: Context, opps: list[Opportunity]) -> dict:
    """Units sold in the simulated windows, by attribution and correction,
    each window counted once (what the corrections remove)."""
    out: dict = {}
    for name, flags in SCENARIOS:
        acc = {"own": 0, "external": 0, "unknown": 0, "windows": 0}
        for o in opps:
            if gate(ctx, o):
                continue
            acc["windows"] += 1
            for _p, units, who in sales(raw_sales(ctx, o), flags):
                acc[who] += units
        out[name] = acc
    return out


def evidence_vintage(ctx: Context, opps: list[Opportunity]) -> dict:
    """How much of the evaluation evidence the backup holds in a state that
    was revised after now: window sales last seen after now (reappeared or
    still updated later). Valid retrospective evidence for scoring
    outcomes; never used by a decision."""
    rows = units = revised = revised_units = 0
    for o in opps:
        if gate(ctx, o):
            continue
        for _aid, _p, sold, _start, last_seen, _ended, _who in raw_sales(ctx, o):
            rows += 1
            units += sold
            if last_seen is not None and last_seen > ctx.now:
                revised += 1
                revised_units += sold
    return {"window_sales": rows, "window_units": units,
            "last_seen_after_now": revised, "units_last_seen_after_now": revised_units,
            "labels": "outcome, sold units, last seen and cancel signal as the backup holds"
                      " them; no historical label versions exist"}


def regression_check(ctx: Context, days: int, rows: list[dict]) -> dict:
    """S0's observed results against the app's own Selling results
    (sellresults.load) for the same posts. A regression test of the replay's
    pairing (the same algorithm), NOT an independent L1 validation. The app
    reads every mail in the database, the replay only those up to now."""
    res = sellresults.load(ctx.conn, ctx.region, now=ctx.now, days=days)
    app = {post_key(p): p for p in res.posts}
    same = 0
    net_app = 0.0
    differ = []
    for r in rows:
        p = app.get(r["key"])
        o = r["observed"]
        if p is not None:
            net_app += float(p["net"])
        if p is not None and int(p["sold"]) == o["sold"] and abs(float(p["net"]) - o["net"]) < 1e-6:
            same += 1
        else:
            differ.append(r["key"])
    return {"posts": len(rows), "same": same, "differ": differ[:20],
            "net_app": round(net_app, 4),
            "net_replay": round(sum(r["observed"]["net"] for r in rows), 4),
            "kind": "regression (same pairing algorithm), not independent validation"}


def reappear_rows(conn, region: str, since: int, now: int) -> dict:
    """A2-01 in the window, every item: auctions seen again after their end."""
    row = conn.execute(
        "SELECT COUNT(*), SUM(outcome='sold'), SUM(sold_quantity > start_quantity) FROM auctions"
        " WHERE region=? AND ended_at > ? AND ended_at <= ? AND last_seen >= ended_at",
        (region, since, now)).fetchone()
    return {"reappeared": int(row[0] or 0), "as_sold": int(row[1] or 0),
            "sold_over_listed": int(row[2] or 0)}


def decision_sources(decisions: dict) -> dict:
    out: dict = {}
    for dec in decisions.values():
        for pol in POLICIES:
            d = dec[pol]
            k = d["source"] + (f":{d['membership']}" if "membership" in d else "")
            out.setdefault(pol, {})
            out[pol][k] = out[pol].get(k, 0) + 1
    return {p: dict(sorted(v.items())) for p, v in sorted(out.items())}


# -- traceability ----------------------------------------------------------------------------
def _digest(conn, sql: str, args=()) -> dict:
    h = hashlib.sha256()
    n = 0
    try:
        rows = sorted(repr(r) for r in conn.execute(sql, args))
    except sqlite3.OperationalError:
        return {"rows": None, "sha256": None}
    for r in rows:
        h.update(r.encode())
        h.update(b"\n")
        n += 1
    return {"rows": n, "sha256": h.hexdigest()}


def fingerprint(ctx: Context, opps: list[Opportunity]) -> dict:
    """A hash of every row the replay can read, table by table (sorted whole
    rows: the same on every row order), and the data after now."""
    conn, region = ctx.conn, ctx.region
    items = sorted({o.item_id for o in opps})
    houses = sorted({h for hs in ctx.houses_of.values() for h in hs})
    iq = ",".join("?" * len(items)) or "NULL"
    hq = ",".join("?" * len(houses)) or "NULL"
    snaps = (f"SELECT id FROM snapshots WHERE region = ? AND house_id IN ({hq})")
    out = {
        "houses": _digest(conn, "SELECT * FROM houses WHERE region = ?", (region,)),
        "snapshots": _digest(conn, "SELECT * FROM snapshots WHERE region = ?", (region,)),
        "item_snapshots": _digest(conn, f"SELECT * FROM item_snapshots WHERE item_id IN ({iq})"
                                  f" AND snapshot_id IN ({snaps})", (*items, region, *houses)),
        "variant_snapshots": _digest(conn, "SELECT * FROM variant_snapshots WHERE item_id IN"
                                     f" ({iq}) AND snapshot_id IN ({snaps})",
                                     (*items, region, *houses)),
        "auctions": _digest(conn, f"SELECT * FROM auctions WHERE region = ? AND house_id IN"
                            f" ({hq}) AND item_id IN ({iq})", (region, *houses, *items)),
        "addon_sellers": _digest(conn, "SELECT s.* FROM addon_sellers s JOIN auctions a ON"
                                 " a.region = s.region AND a.house_id = s.house_id AND"
                                 f" a.auction_id = s.auction_id WHERE s.region = ? AND"
                                 f" a.item_id IN ({iq})", (region, *items)),
        "kpi_snapshots": _digest(conn, f"SELECT * FROM kpi_snapshots WHERE region = ? AND"
                                 f" item_id IN ({iq})", (region, *items)),
        "kpi_snapshot_runs": _digest(conn, "SELECT * FROM kpi_snapshot_runs"),
        "my_posts": _digest(conn, "SELECT * FROM my_posts WHERE region = ?", (region,)),
        "my_auction_results": _digest(conn, "SELECT * FROM my_auction_results WHERE region = ?",
                                      (region,)),
        "home_meta": _digest(conn, "SELECT * FROM meta WHERE key LIKE 'home_houses_%'"),
        "addon_scans": _digest(conn, "SELECT * FROM addon_scans WHERE region = ?", (region,)),
    }
    one = conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
    newest = conn.execute("SELECT MAX(taken_at) FROM snapshots WHERE region=?",
                          (region,)).fetchone()
    after = conn.execute("SELECT COUNT(*) FROM snapshots WHERE region=? AND taken_at > ?",
                         (region, ctx.now)).fetchone()
    all_ = hashlib.sha256(json.dumps(out, sort_keys=True).encode()).hexdigest()
    return {"schema_version": one[0] if one else None, "newest_snapshot": newest[0],
            "snapshots_after_now": after[0], "tables": out, "inputs_sha256": all_}


def code_version() -> dict:
    """The commit, whether the working copy differs from it, and a hash of
    every module the replay runs."""
    here = Path(__file__).resolve().parent
    files = {name: hashlib.sha256((here / f"{name}.py").read_bytes()).hexdigest()
             for name in CODE_FILES}
    commit = os.environ.get("AF_CODE_COMMIT")
    dirty = None
    if not commit:
        try:
            commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=here, capture_output=True,
                                    text=True, timeout=10, check=False).stdout.strip() or None
            status = subprocess.run(["git", "status", "--porcelain", "--", "."], cwd=here,
                                    capture_output=True, text=True, timeout=10, check=False)
            dirty = bool(status.stdout.strip()) if status.returncode == 0 else None
        except (OSError, subprocess.SubprocessError):
            commit = None
    return {"commit": commit or "unknown", "dirty": dirty, "files_sha256": files}


def effective_settings() -> dict:
    """Every value the replay computes with."""
    from . import kpisnapshot
    return {"decrement": DECREMENT, "bootstrap": BOOTSTRAP, "seed": SEED,
            "delays_s": list(DELAYS), "scenarios": {n: list(f) for n, f in SCENARIOS},
            "cut_faction": sm.CUT_FACTION, "cut_neutral": sm.CUT_NEUTRAL,
            "observed_match": "exact unit price",
            "mail_match_slack_h": sellresults.MATCH_SLACK_H,
            "mail_price_tolerance": sellresults.PRICE_TOLERANCE,
            "process_settings_hash": kpisnapshot.settings_hash()}


def ctx_newest(conn, region: str):
    row = conn.execute("SELECT MAX(taken_at) FROM snapshots WHERE region=?", (region,)).fetchone()
    return row[0] if row else None


class ExtractError(Exception):
    """An extract that does not match its source or is not finished."""


MANIFEST_KEYS = ("source", "region", "now", "days", "houses", "items", "scope",
                 "source_identity")


def source_identity(conn, region: str) -> str:
    """A hash of what identifies a backup for the replay: schema version,
    API pictures, your posts and mails, in-game scans (home house). The
    same on the backup and on a complete extract of it (copied whole)."""
    parts = {"schema": _digest(conn, "SELECT value FROM meta WHERE key='schema_version'"),
             "snapshots": _digest(conn, "SELECT * FROM snapshots WHERE region = ?", (region,)),
             "my_posts": _digest(conn, "SELECT * FROM my_posts WHERE region = ?", (region,)),
             "mails": _digest(conn, "SELECT * FROM my_auction_results WHERE region = ?",
                              (region,)),
             "addon_scans": _digest(conn, "SELECT * FROM addon_scans WHERE region = ?",
                                    (region,)),
             "home_meta": _digest(conn, "SELECT * FROM meta WHERE key LIKE 'home_houses_%'")}
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()


def canonical(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def source_kind(conn, region: str | None = None, now: int | None = None,
                days: int | None = None) -> dict:
    """A whole backup, or a COMPLETE extract made by make_extract whose
    manifest is valid, whose content still has its source's identity and
    whose region, now and days are those asked (review P0-29)."""
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if "pit_extract" not in tables:
        return {"kind": "full_backup"}
    manifest = dict(_rows(conn, "SELECT key, value FROM pit_extract"))
    missing = [k for k in MANIFEST_KEYS if k not in manifest]
    if missing or "pit_extract_items" not in tables:
        raise ExtractError(f"extract manifest incomplete: {missing or 'no item list'}")
    left = conn.execute("SELECT COUNT(*) FROM pit_extract_items WHERE done = 0").fetchone()[0]
    if left:
        raise ExtractError(f"unfinished extract: {left} items still to copy")
    for key, want in (("region", region), ("now", now), ("days", days)):
        if want is not None and manifest[key] != str(want):
            raise ExtractError(f"extract made for {key}={manifest[key]}, asked {want}")
    if source_identity(conn, manifest["region"]) != manifest["source_identity"]:
        raise ExtractError("extract content no longer matches its source identity")
    return {"kind": "extract", **dict(sorted(manifest.items()))}


def report(conn, region: str, now: int, days: int, source: str = "",
           commit: str | None = None) -> dict:
    """Every replay mode (strict, approximate per delay), each with S0 and the
    correction scenarios against it, and the inputs that reproduce them."""
    from . import __version__
    now = int(now)
    since = now - int(days) * 86400
    kind = source_kind(conn, region, now, days)     # refuses a bad or unfinished extract
    ctx = Context(conn, region, now)
    opps, counts = opportunities(ctx, since)
    results: dict = {"opportunities": counts,
                     "houses": {o.house_source: 0 for o in opps}, "modes": {}}
    for o in opps:
        results["houses"][o.house_source] += 1
    for mode in modes():
        decisions = {o.key: decide(ctx, o, mode) for o in opps}
        runs = {name: replay(ctx, opps, decisions, flags) for name, flags in SCENARIOS}
        results["modes"][mode] = {
            "decision_sources": decision_sources(decisions),
            "rows": runs["S0"],
            "scenarios": {name: {"flags": list(flags), "summary": summarize(runs[name])}
                          for name, flags in SCENARIOS},
            "corrections": {f"{name} vs S0": corrections(runs["S0"], runs[name])
                            for name, _f in SCENARIOS[1:]}}
    base = results["modes"]["strict"]["rows"]
    results["sale_units"] = sale_units(ctx, opps)
    results["evidence_vintage"] = evidence_vintage(ctx, opps)
    results["home_houses"] = {"mapping": dict(sorted(ctx.home.items())),
                              "basis": "in-game scans and Settings as stored in the source"
                                       " (all scans, also those after the decisions):"
                                       " retrospective, not necessarily what was known at"
                                       " decision time"}
    results["regression_check"] = regression_check(ctx, days, base)
    results["a2_01_in_window"] = reappear_rows(conn, region, since, now)
    code = code_version()
    if commit:
        code["commit"] = commit
    header = {"report_version": REPORT_VERSION, "region": region, "now": now, "days": days,
              "since": since, "source": source, "source_kind": kind,
              "app_version": __version__, "code": code, "settings": effective_settings(),
              # nothing in the app reads this module or its flags
              "production_unchanged": True,
              "integrity": {
                  "decision_time": "decisions read only data available at the post (strict:"
                                   " recorded availability; approximate: stated delay); no"
                                   " field known only later",
                  "evaluation_horizon": f"outcomes need a listing window ending at or before"
                                        f" now ({now}); later windows are censored",
                  "evidence_vintage": f"labels as held by the source, newest picture"
                                      f" {ctx_newest(conn, region)}; revisions after now are"
                                      " counted in results.evidence_vintage, not undone;"
                                      " not an exact as-of-now reconstruction"},
              "modes": modes(),
              "policies": list(POLICIES), "corrections": list(CORRECTIONS),
              "database": fingerprint(ctx, opps)}
    return {"header": header, "results": results,
            "results_sha256": hashlib.sha256(canonical(results).encode()).hexdigest()}


# -- truncation (invariance tests) ------------------------------------------------------------
def truncate(conn, t: int, delay: int | None = None) -> None:
    """Rebuilds, on a writable COPY, the database as it was at t. With
    `delay`, an API picture counts as there only once delay seconds have
    passed since it was taken (taken_at + delay <= t), independently of the
    replay's own rule. Later pictures (and their per-item rows), auctions,
    posts, mails and statistics pictures are removed, and what was learnt
    later about the remaining auctions is undone (end, outcome, signals,
    p_sold, sold units; last seen moved back to the newest picture kept).
    Never run it on the app's files."""
    c = conn.execute
    cut = t if delay is None else t - int(delay)
    gone = "SELECT id FROM snapshots WHERE taken_at > ?"
    for table in ("item_snapshots", "variant_snapshots"):
        c(f"DELETE FROM {table} WHERE snapshot_id IN ({gone})", (cut,))
    c("DELETE FROM snapshots WHERE taken_at > ?", (cut,))
    c("DELETE FROM auctions WHERE first_seen > ?", (cut,))
    for region, house in c("SELECT DISTINCT region, house_id FROM auctions").fetchall():
        row = c("SELECT MAX(taken_at) FROM snapshots WHERE region=? AND house_id=?",
                (region, house)).fetchone()
        s = row[0] if row and row[0] is not None else cut
        c("UPDATE auctions SET last_seen = ? WHERE region=? AND house_id=? AND last_seen > ?",
          (s, region, house, s))
    c("UPDATE auctions SET ended_at = NULL, outcome = NULL, cancel_signal = NULL,"
      " cancel_ref = NULL, p_sold = NULL, sold_quantity = 0 WHERE ended_at > ?", (cut,))
    c("UPDATE auctions SET p_sold = NULL")
    c("DELETE FROM my_posts WHERE posted_at > ?", (t,))
    c("DELETE FROM my_auction_results WHERE received_at > ?", (t,))
    try:
        c("DELETE FROM kpi_snapshots WHERE available_at > ?", (t,))
    except sqlite3.OperationalError:
        pass
    conn.commit()


def decisions_at(conn, region: str, since: int, t: int, mode: str) -> list:
    """Every policy's decision for the posts made in [since, t], whatever
    their outcome (what the invariance tests compare)."""
    ctx = Context(conn, region, t)
    posts = sellresults._rows(conn, "SELECT * FROM my_posts WHERE region=? AND posted_at >= ?"
                              " AND posted_at <= ?", (region, since, t))
    posts.sort(key=lambda p: (p["posted_at"], p["character"], p["item_id"],
                              str(p.get("ident")), p["unit_price"], p["quantity"]))
    out = []
    for p in posts:
        market = p.get("market") or ""
        house, source = ctx.house_of(market)
        o = Opportunity(key=post_key(p), character=p["character"], realm=p.get("realm") or "",
                        market=market, item_id=int(p["item_id"]),
                        suffix=p.get("suffix") or "", quantity=int(p["quantity"] or 1),
                        posted_at=int(p["posted_at"]),
                        duration_h=int(p["duration_h"]) if p.get("duration_h") else None,
                        deposit=int(p.get("deposit") or 0), commodity=bool(p.get("commodity")),
                        unit_price=int(p["unit_price"]), lowest=p.get("lowest"),
                        ah_state=p.get("ah_state"), cut=0.0, house=house, house_source=source)
        out.append((o.key, decide(ctx, o, mode)))
    return out


# -- extract (a backup too large to read whole within a time limit) ---------------------------
EXTRACT_WHOLE = ("houses", "snapshots", "meta", "my_posts", "my_auction_results",
                 "kpi_snapshots", "kpi_snapshot_runs", "addon_scans")
EXTRACT_PER_ITEM = ("auctions", "item_snapshots", "variant_snapshots", "addon_sellers")


def make_extract(src, out_dir: Path, region: str, now: int, days: int, source: str,
                 budget_s: float = 150.0) -> dict:
    """Copies, into out_dir/history-pit.db, every table the replay reads,
    whole, and the per-item rows (auctions, API picture rows, sellers) of the
    items of the opportunities, item by item. Resumable: run it again until
    'done'. The extract is a new file; the backup is only read."""
    start = time.monotonic()
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    dst = sqlite3.connect(out_dir / f"history-{EXTRACT_STAMP}.db")
    try:
        dst.execute("PRAGMA journal_mode=DELETE")
        have = {r[0] for r in dst.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        identity = source_identity(src, region)
        if have and "pit_extract" not in have:
            raise ExtractError("the extract folder holds another database")
        if "pit_extract" in have:
            manifest = dict(dst.execute("SELECT key, value FROM pit_extract"))
            asked = {"source": source, "region": region, "now": str(now), "days": str(days),
                     "source_identity": identity}
            differ = [k for k, v in asked.items() if manifest.get(k) != v]
            if differ:
                raise ExtractError("this extract was made from another source or window:"
                                   f" {', '.join(differ)} differ")
        else:
            ctx = Context(src, region, now)
            opps, _ = opportunities(ctx, now - days * 86400)
            items = sorted({o.item_id for o in opps})
            houses = sorted({h for hs in ctx.houses_of.values() for h in hs})
            for name in EXTRACT_WHOLE + EXTRACT_PER_ITEM:
                sql = _table_sql(src, name)
                if sql is None:
                    continue
                dst.execute(sql)
                if name in EXTRACT_WHOLE:
                    _copy(dst, name, src.execute(f"SELECT * FROM {name}"))
            for sql in ("CREATE INDEX ix_auctions_item ON auctions (region, house_id, item_id,"
                        " first_seen)",
                        "CREATE INDEX ix_snapshots_house ON snapshots (region, house_id, taken_at)"):
                dst.execute(sql)
            dst.execute("CREATE TABLE pit_extract (key TEXT PRIMARY KEY, value TEXT)")
            dst.execute("CREATE TABLE pit_extract_items (item_id INTEGER PRIMARY KEY,"
                        " done INTEGER NOT NULL DEFAULT 0)")
            dst.executemany("INSERT INTO pit_extract VALUES (?, ?)", [
                ("source", source), ("source_identity", identity),
                ("region", region), ("now", str(now)),
                ("days", str(days)), ("houses", json.dumps(houses)),
                ("items", str(len(items))),
                ("scope", "whole: " + ", ".join(EXTRACT_WHOLE) + "; for the items of the"
                 " opportunities and the market houses: " + ", ".join(EXTRACT_PER_ITEM))])
            dst.executemany("INSERT INTO pit_extract_items (item_id) VALUES (?)",
                            [(i,) for i in items])
            dst.commit()
        houses = json.loads(dst.execute("SELECT value FROM pit_extract WHERE key='houses'")
                            .fetchone()[0])
        hq = ",".join("?" * len(houses)) or "NULL"
        tables = {r[0] for r in dst.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        todo = [r[0] for r in dst.execute("SELECT item_id FROM pit_extract_items WHERE done = 0"
                                          " ORDER BY item_id")]
        for item in todo:
            if time.monotonic() - start > budget_s:
                break
            _copy(dst, "auctions", src.execute(
                f"SELECT * FROM auctions WHERE region = ? AND house_id IN ({hq}) AND item_id = ?",
                (region, *houses, item)))
            snaps = f"SELECT id FROM snapshots WHERE region = ? AND house_id IN ({hq})"
            for name in ("item_snapshots", "variant_snapshots"):
                if name in tables:
                    _copy(dst, name, src.execute(
                        f"SELECT * FROM {name} WHERE item_id = ? AND snapshot_id IN ({snaps})",
                        (item, region, *houses)))
            if "addon_sellers" in tables:
                _copy(dst, "addon_sellers", src.execute(
                    "SELECT s.* FROM auctions a JOIN addon_sellers s ON s.region = a.region AND"
                    " s.house_id = a.house_id AND s.auction_id = a.auction_id WHERE a.region = ?"
                    f" AND a.house_id IN ({hq}) AND a.item_id = ?", (region, *houses, item)))
            dst.execute("UPDATE pit_extract_items SET done = 1 WHERE item_id = ?", (item,))
        dst.commit()          # one transaction per call: items and their rows together
        left = dst.execute("SELECT COUNT(*) FROM pit_extract_items WHERE done = 0").fetchone()[0]
        total = dst.execute("SELECT COUNT(*) FROM pit_extract_items").fetchone()[0]
    finally:
        dst.close()
    for part in ("stats", "addon"):
        path = out_dir / f"{part}-{EXTRACT_STAMP}.db"
        if not path.exists():
            sqlite3.connect(path).close()
    return {"items": total, "left": left, "done": left == 0}


def _table_sql(src, name: str) -> str | None:
    for schema in ("main", "stats", "addon"):
        row = _rows(src, f"SELECT sql FROM {schema}.sqlite_master WHERE type='table'"
                    " AND name = ?", (name,))
        if row:
            return row[0][0]
    return None


def _copy(dst, name: str, cur) -> None:
    rows = cur.fetchall()
    if rows:
        dst.executemany(f"INSERT OR IGNORE INTO {name} VALUES ({','.join('?' * len(rows[0]))})",
                        rows)


# -- command line ----------------------------------------------------------------------------
def _refuse_out(out: Path, folder: Path, stamp: str) -> str | None:
    """Why --out may not be written (None: it may): never into the source
    folder, never over a database file."""
    o = out.resolve()
    if o.parent == folder.resolve():
        return "the report may not be written into the backup folder"
    if o.suffix.lower() in (".db", ".db-wal", ".db-shm") or o.name.endswith(("-wal", "-shm")):
        return "the report may not be written over a database file"
    return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("folder", help="the backups folder (or an extract folder, stamp 'pit')")
    ap.add_argument("stamp", help="the backup stamp, e.g. 20261214-030000")
    ap.add_argument("--region", default="eu")
    ap.add_argument("--now", type=int, required=True, help="unix time the replay stands at")
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--out", help="write the JSON report here (default: stdout)")
    ap.add_argument("--extract-to", help="build (or resume) an extract of the backup here")
    ap.add_argument("--budget", type=float, default=150.0,
                    help="seconds per extract call (it resumes)")
    args = ap.parse_args(argv)
    folder = Path(args.folder)
    if args.out:
        why = _refuse_out(Path(args.out), folder, args.stamp)
        if why:
            print(f"refused: {why}", file=sys.stderr)
            return 2
    conn = open_backup(folder, args.stamp)
    try:
        return _run(args, folder, conn)
    except ExtractError as e:
        print(f"refused: {e}", file=sys.stderr)
        return 2
    finally:
        conn.close()


def _run(args, folder: Path, conn) -> int:
    if args.extract_to:
        if Path(args.extract_to).resolve() == folder.resolve():
            print("refused: the extract may not be written into the backup folder",
                  file=sys.stderr)
            return 2
        state = make_extract(conn, Path(args.extract_to), args.region, args.now, args.days,
                             source=f"backup {args.stamp}", budget_s=args.budget)
        print(json.dumps(state))
        return 0 if state["done"] else 3
    rep = report(conn, args.region, args.now, args.days, source=f"backup {args.stamp}")
    saved = folder / f"settings-{args.stamp}.json"
    rep["header"]["backup_settings_sha256"] = (
        hashlib.sha256(saved.read_bytes()).hexdigest() if saved.exists() else None)
    text = json.dumps(rep, indent=1, sort_keys=True)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
        print(rep["results_sha256"])
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
