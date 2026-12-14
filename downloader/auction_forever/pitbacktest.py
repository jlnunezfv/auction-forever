"""Point-in-time backtesting (Phase 0 PR 7, docs/audit/16_PR7_POINT_IN_TIME_BACKTEST.md).

Replays pricing policies on your own past posts, each priced only with what
was available when the post was made, and scores them on what really
happened. It is an offline, read-only tool: it never writes to the app's
databases, never changes a price, a setting or a rule, and declares no policy
better than another (simulated results are not evidence of superiority,
04 §4.6).

    python -m auction_forever.pitbacktest <data>/backups 20261214-030000 \\
        --now 1797220000 --days 30 [--out report.json]

The report always holds the baseline S0 (every correction off) and one
scenario per correction (S1 = reappear on), each compared with S0.

Unit of the replay: an **opportunity** = one of your own posts (my_posts) whose
observed result is complete (every unit came back by mail: sold, expired) at
`now`. Every policy is priced on the same opportunities.

Policies (none optimised here):

* ``observed``  the price you posted (what really happened);
* ``champion``  cheapest other auction minus the minimum valid decrement
  (1 copper): from the Price Broker search on screen at the post (``lowest``,
  when that search had answered), else from the API order book of the newest
  snapshot at or before the post;
* ``app_rec``   the app's recommended price of the newest daily statistics
  picture available at the post (kpi_snapshots, available_at <= t; PR 5).

Point in time. A decision at time t reads only:

* the post's own fields (written by the addon at t);
* the order book of each market house at S = the newest snapshot with
  taken_at <= t: auctions with first_seen <= S and last_seen >= S;
* kpi_snapshots rows with available_at <= t.

It never reads an auction's end, outcome, cancel signal or p_sold, which are
known only later. ``truncate`` rebuilds a database as it was at T, and the
invariance test checks that every decision at t <= T is the same on it.

Outcomes, kept apart by evidence level:

* ``observed``   the policy's price is the posted price (within the
  selling-results tolerance): the mailbox result (L1);
* ``simulated``  another price, commodities only: all the stack sells within
  the post's listing time when at least its units were bought by others at a
  higher unit price in (t, t + listing time] (the pricing-redesign rule,
  validated at 89.5 % on own posts); the deposit is lost on what does not sell;
* ``not_simulated`` gear (no rule), or no listing time known.

The same rule applied to the observed price gives the ``inferred`` outcome,
reported against the observed one (how good the simulator is).

Data-bias corrections (04 §8.1), each behind its own flag of the replay,
default off (the baseline S0 runs with every flag off; the app's own
statistics never read these flags):

* ``reappear`` (A2-01): an auction seen again after it was ended
  (last_seen >= ended_at) is not a sale, and a sale never counts more units
  than were listed. It changes only the simulated outcomes.

Reproducibility: the report holds the inputs (database fingerprint, now,
window, flags, settings hash, app version, code commit) and a SHA-256 of its
results; the same inputs give the same bytes.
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
from dataclasses import dataclass, field
from pathlib import Path

from . import markets
from . import sellmodel as sm
from . import sellresults

REPORT_VERSION = 1
POLICIES = ("observed", "champion", "app_rec")
CORRECTIONS = ("reappear",)
DECREMENT = 1                 # minimum valid decrement of a price (copper)
BOOTSTRAP = 1000              # item-cluster bootstrap draws for the paired differences
SEED = 20261214               # fixed: the same inputs give the same report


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
    observed: dict = field(default_factory=dict)


# -- opening a consistent copy ------------------------------------------------------------
def open_backup(folder: Path, stamp: str) -> sqlite3.Connection:
    """The three parts of a backup, immutable and read-only (dataquality)."""
    from .dataquality import open_backup as _open
    return _open(Path(folder), stamp)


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


def snapshot_at(conn, region: str, house: int, t: int) -> int | None:
    """The newest snapshot of a house taken at or before t (data time; the
    download time is not stored, so this is optimistic by the API delay)."""
    row = conn.execute("SELECT MAX(taken_at) FROM snapshots WHERE region=? AND house_id=?"
                       " AND taken_at <= ?", (region, house, int(t))).fetchone()
    return int(row[0]) if row and row[0] is not None else None


def book_at(conn, region: str, houses, item: int, suffix: str, t: int) -> tuple[dict, list]:
    """{unit price: units} listed in each house's newest snapshot at or
    before t, and those snapshot times. Reads first_seen, last_seen and the
    units first listed (start_quantity): the units left at a later sighting
    are known only later, so a partly sold stack counts whole (only the
    cheapest price is used by the policies)."""
    book: dict[int, int] = {}
    seen = []
    for house in houses:
        s = snapshot_at(conn, region, house, t)
        if s is None:
            continue
        seen.append(s)
        for price, units in conn.execute(
                "SELECT unit_price, SUM(start_quantity) FROM auctions WHERE region=? AND house_id=?"
                " AND item_id=? AND COALESCE(suffix, '')=? AND first_seen <= ? AND last_seen >= ?"
                " AND unit_price IS NOT NULL GROUP BY unit_price",
                (region, house, item, suffix, s, s)):
            book[int(price)] = book.get(int(price), 0) + int(units or 0)
    return book, sorted(seen)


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


def decide(conn, region: str, opp: Opportunity, houses) -> dict:
    """Every policy's decision for one opportunity, from data available at
    its time only. {policy: {"price": int | None, "source": str, ...}}."""
    t = opp.posted_at
    out = {"observed": {"price": opp.unit_price, "source": "post"}}
    if opp.ah_state == "done" and opp.lowest and opp.lowest > DECREMENT:
        out["champion"] = {"price": opp.lowest - DECREMENT, "source": "ingame_search"}
    else:
        book, seen = book_at(conn, region, houses, opp.item_id, opp.suffix, t)
        if book:
            out["champion"] = {"price": max(1, min(book) - DECREMENT), "source": "api_book",
                               "snapshots": seen}
        else:
            out["champion"] = {"price": None, "source": "no_book" if not seen else "empty_book"}
    rec = app_rec_at(conn, region, opp.market, opp.item_id, opp.suffix, t)
    out["app_rec"] = ({"price": rec["price"], "source": "kpi_snapshot", "run_id": rec["run_id"],
                       "available_at": rec["available_at"]} if rec
                      else {"price": None, "source": "no_snapshot"})
    return out


# -- what happened ---------------------------------------------------------------------------
def sales_after(conn, region: str, houses, item: int, suffix: str, a: int, b: int,
                fix_reappear: bool) -> list[tuple[int, int]]:
    """(unit price, units) of the API sales of an item ended in (a, b]:
    outcome 'sold' with no cancellation sign. With the reappear correction
    (A2-01) an auction seen after its end is no sale and no sale counts
    more units than were listed."""
    sql = ("SELECT unit_price, sold_quantity, start_quantity, last_seen, ended_at FROM auctions"
           f" WHERE region=? AND house_id IN ({','.join('?' * len(houses))}) AND item_id=?"
           " AND COALESCE(suffix, '')=? AND ended_at > ? AND ended_at <= ? AND outcome='sold'"
           " AND COALESCE(cancel_signal, '')='' AND unit_price IS NOT NULL"
           " ORDER BY unit_price, ended_at")
    out = []
    for price, sold, start, last_seen, ended in conn.execute(
            sql, (region, *houses, item, suffix, a, b)):
        units = int(sold or 0)
        if fix_reappear:
            if last_seen is not None and ended is not None and last_seen >= ended:
                continue
            units = min(units, int(start or 0))
        if units > 0:
            out.append((int(price), units))
    return out


def simulate(sales: list[tuple[int, int]], price: int, qty: int) -> int:
    """Units sold by a stack of `qty` at `price`: all when others bought at
    least `qty` units at a higher unit price in the window, else none."""
    above = sum(u for p, u in sales if p > price)
    return qty if above >= qty else 0


def _net(opp: Opportunity, price: int, sold: int) -> float:
    unsold = opp.quantity - sold
    return sold * price * (1 - opp.cut) - opp.deposit * unsold / max(1, opp.quantity)


def outcome(conn, region: str, opp: Opportunity, houses, price: int | None,
            fix_reappear: bool, cache: dict) -> dict:
    if price is None:
        return {"evidence": "no_decision"}
    tol = max(1, opp.unit_price * sellresults.PRICE_TOLERANCE)
    if abs(price - opp.unit_price) <= tol:
        o = opp.observed
        return {"evidence": "observed", "sold": o["sold"], "net": o["net"]}
    if not opp.commodity or not opp.duration_h:
        return {"evidence": "not_simulated"}
    sales = _sales(conn, region, opp, houses, fix_reappear, cache)
    sold = simulate(sales, price, opp.quantity)
    return {"evidence": "simulated", "sold": sold, "net": round(_net(opp, price, sold), 4)}


def _sales(conn, region, opp, houses, fix_reappear, cache):
    key = (opp.key, fix_reappear)
    if key not in cache:
        end = opp.posted_at + int(opp.duration_h or 0) * 3600
        cache[key] = sales_after(conn, region, houses, opp.item_id, opp.suffix, opp.posted_at,
                                 end, fix_reappear)
    return cache[key]


def inferred(conn, region: str, opp: Opportunity, houses, fix_reappear: bool,
             cache: dict) -> int | None:
    """The simulator applied to the posted price (to compare with what was observed)."""
    if not opp.commodity or not opp.duration_h:
        return None
    return simulate(_sales(conn, region, opp, houses, fix_reappear, cache), opp.unit_price,
                    opp.quantity)


# -- opportunities ---------------------------------------------------------------------------
def opportunities(conn, region: str, since: int, now: int) -> tuple[list[Opportunity], dict]:
    """Your posts in [since, now) with a complete observed result at now
    (mails received after now are not read). Cancelled units are censored:
    a post with any cancelled unit is left out (A3-37)."""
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
    for k in sorted(by_key):
        sellresults.pair(*by_key[k])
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
        key = post_key(p)
        out.append(Opportunity(
            key=key, character=p["character"], realm=p.get("realm") or "", market=market,
            item_id=int(p["item_id"]), suffix=p.get("suffix") or "",
            quantity=int(p["quantity"] or 1), posted_at=int(p["posted_at"]),
            duration_h=int(p["duration_h"]) if p.get("duration_h") else None,
            deposit=int(p.get("deposit") or 0), commodity=bool(p.get("commodity")),
            unit_price=int(p["unit_price"]), lowest=p.get("lowest"),
            ah_state=p.get("ah_state"), cut=cut,
            observed={"sold": int(p["sold"]), "net": round(float(p["net"]), 4),
                      "status": p["status"]}))
    out.sort(key=lambda o: (o.posted_at, o.key))
    return out, counts


def post_key(p: dict) -> str:
    return "|".join(str(x) for x in (p["character"], p.get("realm") or "", p["posted_at"],
                                     p["item_id"], p.get("suffix") or "", p.get("ident"),
                                     p["quantity"], p["unit_price"]))


def todays_numbers(conn, region: str, now: int, days: int, rows: list[dict]) -> dict:
    """The observed results of the replay against the app's own Selling
    results (sellresults.load) for the same posts: S0 must reproduce them.
    The app reads mails up to the newest one in the database, the replay up
    to `now` only: on a backup taken at `now` the two are the same."""
    res = sellresults.load(conn, region, now=now, days=days)
    app = {post_key(p): p for p in res.posts}
    same = 0
    net_app = 0.0
    differ = []
    for r in rows:
        p = app.get(r["key"])
        o = r["outcomes"]["observed"]
        if p is not None:
            net_app += float(p["net"])
        if p is not None and int(p["sold"]) == o["sold"] and abs(float(p["net"]) - o["net"]) < 1e-6:
            same += 1
        else:
            differ.append(r["key"])
    return {"posts": len(rows), "same": same, "differ": differ[:20],
            "net_app": round(net_app, 4),
            "net_replay": round(sum(r["outcomes"]["observed"]["net"] for r in rows), 4)}


# -- the replay ------------------------------------------------------------------------------
def replay(conn, region: str, since: int, now: int, flags: dict | None = None) -> dict:
    """One scenario: every opportunity, every policy's decision and outcome."""
    flags = {name: bool((flags or {}).get(name)) for name in CORRECTIONS}
    houses_of = market_houses(conn, region)
    opps, counts = opportunities(conn, region, since, now)
    cache: dict = {}
    rows = []
    for o in opps:
        houses = houses_of.get(o.market, [])
        dec = decide(conn, region, o, houses)
        res = {pol: outcome(conn, region, o, houses, dec[pol]["price"], flags["reappear"],
                            cache) for pol in POLICIES}
        inf = inferred(conn, region, o, houses, flags["reappear"], cache)
        rows.append({"key": o.key, "item_id": o.item_id, "market": o.market,
                     "posted_at": o.posted_at, "quantity": o.quantity,
                     "commodity": o.commodity, "duration_h": o.duration_h,
                     "decisions": dec, "outcomes": res,
                     "observed_sold": o.observed["sold"], "inferred_sold": inf})
    return {"flags": flags, "opportunities": counts, "rows": rows,
            "summary": summarize(rows)}


def summarize(rows: list[dict]) -> dict:
    """Per policy and evidence level; the equivalent set; simulator check."""
    per: dict = {}
    for pol in POLICIES:
        acc: dict = {}
        for r in rows:
            o = r["outcomes"][pol]
            a = acc.setdefault(o["evidence"], {"n": 0, "net": 0.0, "sold_units": 0,
                                               "units": 0})
            a["n"] += 1
            if "net" in o:
                a["net"] = round(a["net"] + o["net"], 4)
                a["sold_units"] += o["sold"]
                a["units"] += r["quantity"]
        per[pol] = acc
    scored = {"observed", "simulated"}
    common = [r for r in rows if all(r["outcomes"][p]["evidence"] in scored for p in POLICIES)]
    equivalent: dict = {"n": len(common), "items": len({r["item_id"] for r in common})}
    for pol in POLICIES:
        equivalent[pol] = {
            "net": round(sum(r["outcomes"][pol]["net"] for r in common), 4),
            "observed": sum(r["outcomes"][pol]["evidence"] == "observed" for r in common),
            "simulated": sum(r["outcomes"][pol]["evidence"] == "simulated" for r in common)}
    for pol in POLICIES:
        if pol != "champion":
            equivalent[f"{pol}_minus_champion"] = paired(common, pol, "champion")
    # each policy against the champion on the opportunities where both are
    # scored (a policy without a decision somewhere does not empty the others)
    pairs = {}
    for pol in POLICIES:
        if pol == "champion":
            continue
        both = [r for r in rows if r["outcomes"][pol]["evidence"] in scored
                and r["outcomes"]["champion"]["evidence"] in scored]
        pairs[f"{pol}_vs_champion"] = {
            "n": len(both), "items": len({r["item_id"] for r in both}),
            pol: round(sum(r["outcomes"][pol]["net"] for r in both), 4),
            "champion": round(sum(r["outcomes"]["champion"]["net"] for r in both), 4),
            "simulated": {p: sum(r["outcomes"][p]["evidence"] == "simulated" for r in both)
                          for p in (pol, "champion")},
            "difference": paired(both, pol, "champion")}
    check = [r for r in rows if r["inferred_sold"] is not None]
    agree = sum((r["inferred_sold"] > 0) == (r["observed_sold"] > 0) for r in check)
    return {"by_policy": per, "equivalent": equivalent, "pairs": pairs,
            "simulator_vs_observed": {"n": len(check), "agree": agree,
                                      "share": round(agree / len(check), 6) if check else None},
            "note": "simulated outcomes are counterfactual estimates, not observed results:"
                    " no policy is declared better from them (04 §4.6)"}


def paired(rows: list[dict], a: str, b: str) -> dict:
    """Mean paired net difference a - b per opportunity, with an item-cluster
    bootstrap 95 % interval (fixed seed)."""
    if not rows:
        return {"n": 0, "mean": None, "low": None, "high": None}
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
    return {"n": n, "items": len(items), "mean": round(mean, 4),
            "low": round(means[int(0.025 * (BOOTSTRAP - 1))], 4),
            "high": round(means[int(0.975 * (BOOTSTRAP - 1))], 4)}


def corrections(base: dict, scenario: dict) -> dict:
    """What one correction changed against the baseline (S0)."""
    changed = {pol: 0 for pol in POLICIES}
    delta = {pol: 0.0 for pol in POLICIES}
    for r0, r1 in zip(base["rows"], scenario["rows"]):
        for pol in POLICIES:
            o0, o1 = r0["outcomes"][pol], r1["outcomes"][pol]
            if o0 != o1:
                changed[pol] += 1
            delta[pol] = round(delta[pol] + o1.get("net", 0.0) - o0.get("net", 0.0), 4)
    return {"outcomes_changed": changed, "net_delta": delta,
            "simulator_share": [base["summary"]["simulator_vs_observed"]["share"],
                                scenario["summary"]["simulator_vs_observed"]["share"]]}


def reappear_rows(conn, region: str, since: int, now: int) -> dict:
    """A2-01 in the window: auctions seen again after their end."""
    row = conn.execute(
        "SELECT COUNT(*), SUM(outcome='sold'), SUM(sold_quantity > start_quantity) FROM auctions"
        " WHERE region=? AND ended_at > ? AND ended_at <= ? AND last_seen >= ended_at",
        (region, since, now)).fetchone()
    return {"reappeared": int(row[0] or 0), "as_sold": int(row[1] or 0),
            "sold_over_listed": int(row[2] or 0)}


# -- traceability ----------------------------------------------------------------------------
def fingerprint(conn, region: str, now: int) -> dict:
    """What the replay read: counts, newest times and a digest of the own
    posts and mails (the yardstick), as at the backup."""
    def one(sql, args=()):
        try:
            return conn.execute(sql, args).fetchone()[0]
        except sqlite3.OperationalError:
            return None
    digest = hashlib.sha256()
    for table in ("my_posts", "my_auction_results"):
        try:
            # sorted whole rows: the same on every schema version and row order
            rows = sorted(repr(r) for r in conn.execute(
                f"SELECT * FROM {table} WHERE region=?", (region,)))
        except sqlite3.OperationalError:
            rows = [f"no {table}"]
        for r in rows:
            digest.update(r.encode())
    return {"schema_version": one("SELECT value FROM meta WHERE key='schema_version'"),
            "snapshots": one("SELECT COUNT(*) FROM snapshots WHERE region=?", (region,)),
            "newest_snapshot": one("SELECT MAX(taken_at) FROM snapshots WHERE region=?",
                                   (region,)),
            "auctions": one("SELECT COUNT(*) FROM auctions WHERE region=?", (region,)),
            "my_posts": one("SELECT COUNT(*) FROM my_posts WHERE region=?", (region,)),
            "mails": one("SELECT COUNT(*) FROM my_auction_results WHERE region=?", (region,)),
            "kpi_snapshots": one("SELECT COUNT(*) FROM kpi_snapshots WHERE region=?", (region,)),
            "yardstick_sha256": digest.hexdigest(),
            "data_after_now": one("SELECT COUNT(*) FROM snapshots WHERE region=? AND taken_at > ?",
                                  (region, now))}


def code_commit() -> str:
    if os.environ.get("AF_CODE_COMMIT"):
        return os.environ["AF_CODE_COMMIT"]
    try:
        out = subprocess.run(["git", "rev-parse", "HEAD"], cwd=Path(__file__).resolve().parent,
                             capture_output=True, text=True, timeout=10, check=False)
        return out.stdout.strip() or "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def canonical(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def report(conn, region: str, now: int, days: int, source: str = "",
           commit: str | None = None) -> dict:
    """S0 (every correction off) and one run per correction (S1 = reappear),
    each against S0, with the inputs that reproduce them."""
    from . import __version__, kpisnapshot
    now = int(now)
    since = now - int(days) * 86400
    base = replay(conn, region, since, now, {})
    scenarios = {"S0": base}
    deltas = {}
    for i, name in enumerate(CORRECTIONS, 1):
        sc = replay(conn, region, since, now, {name: True})
        scenarios[f"S{i}"] = sc
        deltas[f"S{i} {name}"] = corrections(base, sc)
    results = {"scenarios": scenarios, "corrections": deltas,
               "todays_numbers": todays_numbers(conn, region, now, days, base["rows"]),
               "a2_01_in_window": reappear_rows(conn, region, since, now)}
    header = {"report_version": REPORT_VERSION, "region": region, "now": now, "days": days,
              "since": since, "source": source, "app_version": __version__,
              "code_commit": commit or code_commit(),
              "settings_hash": kpisnapshot.settings_hash(),
              # the app's own statistics are not changed by any correction here
              "production_unchanged": True,
              "policies": list(POLICIES), "corrections": list(CORRECTIONS),
              "database": fingerprint(conn, region, now)}
    return {"header": header, "results": results,
            "results_sha256": hashlib.sha256(canonical(results).encode()).hexdigest()}


# -- truncation (invariance test) -----------------------------------------------------------
def truncate(conn, t: int) -> None:
    """Rebuilds, on a writable COPY, the database as it was at t: later
    snapshots, auctions, posts, mails and statistics pictures removed, and
    what was learnt after t about the remaining auctions undone (end,
    outcome, signals, p_sold; last seen moved back to the newest snapshot at
    or before t). Never run it on the app's files."""
    c = conn.execute
    c("DELETE FROM snapshots WHERE taken_at > ?", (t,))
    c("DELETE FROM auctions WHERE first_seen > ?", (t,))
    for region, house in c("SELECT DISTINCT region, house_id FROM auctions").fetchall():
        s = snapshot_at(conn, region, house, t)
        c("UPDATE auctions SET last_seen = ? WHERE region=? AND house_id=? AND last_seen > ?",
          (s if s is not None else t, region, house, t))
    c("UPDATE auctions SET ended_at = NULL, outcome = NULL, cancel_signal = NULL,"
      " cancel_ref = NULL, p_sold = NULL, sold_quantity = 0 WHERE ended_at > ?", (t,))
    c("UPDATE auctions SET cancel_signal = NULL, cancel_ref = NULL WHERE cancel_ref IN"
      " (SELECT auction_id FROM auctions a WHERE a.first_seen > ?)", (t,))
    c("UPDATE auctions SET p_sold = NULL")
    c("DELETE FROM my_posts WHERE posted_at > ?", (t,))
    c("DELETE FROM my_auction_results WHERE received_at > ?", (t,))
    try:
        c("DELETE FROM kpi_snapshots WHERE available_at > ?", (t,))
    except sqlite3.OperationalError:
        pass
    conn.commit()


def decisions_at(conn, region: str, since: int, t: int) -> list:
    """Every policy's decision for the posts made in [since, t], whatever
    their outcome (what the invariance test compares)."""
    houses_of = market_houses(conn, region)
    out = []
    posts = sellresults._rows(conn, "SELECT * FROM my_posts WHERE region=? AND posted_at >= ?"
                              " AND posted_at <= ?", (region, since, t))
    posts.sort(key=lambda p: (p["posted_at"], p["character"], p["item_id"],
                              str(p.get("ident")), p["unit_price"], p["quantity"]))
    for p in posts:
        o = Opportunity(key=post_key(p),
                        character=p["character"], realm=p.get("realm") or "",
                        market=p.get("market") or "", item_id=int(p["item_id"]),
                        suffix=p.get("suffix") or "", quantity=int(p["quantity"] or 1),
                        posted_at=int(p["posted_at"]),
                        duration_h=int(p["duration_h"]) if p.get("duration_h") else None,
                        deposit=int(p.get("deposit") or 0), commodity=bool(p.get("commodity")),
                        unit_price=int(p["unit_price"]), lowest=p.get("lowest"),
                        ah_state=p.get("ah_state"), cut=0.0)
        out.append((o.key, decide(conn, region, o, houses_of.get(o.market, []))))
    return out


# -- command line ----------------------------------------------------------------------------
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("folder", help="the backups folder")
    ap.add_argument("stamp", help="the backup stamp, e.g. 20261214-030000")
    ap.add_argument("--region", default="eu")
    ap.add_argument("--now", type=int, required=True, help="unix time the replay stands at")
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--out", help="write the JSON report here (default: stdout)")
    args = ap.parse_args(argv)
    conn = open_backup(Path(args.folder), args.stamp)
    try:
        rep = report(conn, args.region, args.now, args.days,
                     source=f"backup {args.stamp}")
    finally:
        conn.close()
    # the settings saved with the backup (the replay itself prices nothing with them)
    saved = Path(args.folder) / f"settings-{args.stamp}.json"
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
