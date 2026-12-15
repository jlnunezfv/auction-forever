"""PR 10D (Phase 0): own-calibration selection bias, an offline diagnosis.

docs/audit/23_PR10D_SELECTION_BIAS.md, methodology section 36. Audit items
A3-06 (sold-only API cases) and A3-37 (cancellations counted as failures).

Question: do the own results that calibrate the sale chances represent the
events the chances predict? Nothing in the app changes: no consumer is
moved, no statistic or price is written, no model is fitted or recalibrated.
The module reads a throwaway copy of a backup (PR 10C `truthset._on_copy`)
and reports:

* the production calibration inventory: the cases `ownresults.cases` returns
  at the statistics run time, which of them each consumer really uses
  (calibration and promised: items with a model; A/B arms: a positive time;
  rules A/B: the test window; fill table: commodities with an 8 h outcome
  and a market book), case weights and effective sample sizes, checked
  against the figures the production run stored in the backup;
* the outcome semantics kept apart per post (any units sold, all sold,
  fraction sold, sold before h, complete non-sale, partial, cancellation,
  unresolved), and a maturity per predicted event: a sale within h hours
  is known once its mail could have arrived (h + MAIL_LAG_H), independent of
  the outcome, never the 168 h accounting horizon;
* a factorial of selection scenarios on the same frozen inputs (pairing
  A or U, API cases all / without the possible overlaps / none, maturity off
  or on), the one-factor and leave-one-out differences with item-cluster
  bootstrap intervals, and the order-averaged (Shapley) split of the total
  change, never attributed to one correction by order;
* inclusion rates conditional on the outcome, by stratum; the API-link
  selection by stratum (Mantel-Haenszel) and against the API pictures taken
  before the sale; bounds for unknown outcomes; dependence between repeated
  listings of an item.

Every figure is descriptive and exploratory on one historical backup.
Model outputs (Brier, ECE, the fitted offsets of other scenarios) are not
evaluable: the chances shown at posting were not recorded, and rebuilding
them from statistics computed afterwards is not allowed.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
from collections import defaultdict
from dataclasses import dataclass, field
from itertools import permutations
from pathlib import Path

from . import correctionimpact as ci
from . import outcomes as oc
from . import ownresults as orr
from . import truthset as ts
from . import validationbaseline as vb

SELECTIONBIAS_VERSION = 1
REGION = "eu"
HORIZONS = (2, 8, 24)
MAIL_LAG_H = 8.0        # a sale within h hours has mailed by h + this (PR 9 D-1: up to 7.6 h)
EDGE_H = 0.25           # the quarter hour ownresults.Case.outcome allows around h
BOOTSTRAP = 1000
SEED = 20261215
TTS_BUCKETS = ((0.0, 1.0), (1.0, 2.0), (2.0, 8.0), (8.0, 24.0), (24.0, 1e9))
FACTORS = ("api", "pairing", "maturity", "listing")   # Shapley players, D0 -> full set
API_LEVELS = ("all", "without_possible_overlaps", "none")


# -- observations ----------------------------------------------------------------------------
@dataclass
class Obs:
    """One calibration observation (a post or an API case) with its outcome
    per horizon: 1 sold within h, 0 not, None censored or not defined."""
    uid: str
    source: str                 # post / api
    item: tuple
    posted_at: int
    weight: float
    y: dict
    segment: str
    duration: str
    liquidity: str
    price_mode: str
    mature: dict = field(default_factory=dict)
    time_to_sale_h: float | None = None
    partial: int = 0
    cancelled: int = 0
    model: int = 1
    mail: str = ""
    listing: int | None = None


def case_outcome(sold_after: float | None, ended_after: float | None, h: int) -> float | None:
    """ownresults.Case.outcome, verbatim semantics: 1 sold within h, 0 sold
    later or listed the whole h hours unsold, None ended before h (censored)."""
    if sold_after is not None and sold_after <= h + EDGE_H:
        return 1.0
    if sold_after is not None:
        return 0.0
    if ended_after is not None and ended_after >= h - EDGE_H:
        return 0.0
    return None


def mature_for(posted_at: int, h: int, cutoff: int) -> bool:
    """Outcome-independent maturity of the event 'sold within h hours': a
    sale inside h would have mailed by h + MAIL_LAG_H. A positive known
    earlier is NOT counted mature earlier, or fast sales would be selected."""
    return cutoff >= posted_at + int((h + MAIL_LAG_H) * 3600)


def semantics(post: oc.Post, links: list, mail_of: dict) -> dict:
    """The outcome of one post under the unified engine, every definition
    kept apart (review 10D §6). links: [(mail key, units)] of the post."""
    q = post.quantity
    sold_t, back_t, cancel_t = [], [], []
    sold = back = cancelled = 0
    for mk, u in links:
        m = mail_of[mk]
        hrs = max(0.0, (m.received_at - post.posted_at) / 3600)
        if m.outcome == "sold":
            sold += u
            sold_t.append(hrs)
        elif m.outcome == "cancelled":
            cancelled += u
            cancel_t.append(hrs)
        else:
            back += u
            back_t.append(hrs)
    resolved = sold + back + cancelled
    complete = resolved == q
    out = {"any_units_sold": int(sold > 0), "all_units_sold": int(sold == q),
           "fraction_sold": round(sold / q, 4) if q else None,
           "complete_non_sale": int(complete and sold == 0 and cancelled == 0),
           "partial_sale": int(complete and 0 < sold < q),
           "cancellation": int(cancelled > 0),
           "unresolved": int(not complete),
           "first_sale_h": min(sold_t) if sold_t else None,
           "last_sale_h": max(sold_t) if sold_t and sold == q else None,
           "end_h": max(back_t + cancel_t) if back_t or cancel_t else None,
           "cancel_h": min(cancel_t) if cancel_t else None}
    y: dict = {}
    last_sale = max(sold_t) if sold_t else 0.0
    cancel_h = min(cancel_t) if cancel_t else None
    end_h = max(back_t + cancel_t) if back_t or cancel_t else None
    for h in HORIZONS:
        if not complete:
            y[h] = None
        elif sold == q:
            y[h] = 1.0 if last_sale <= h + EDGE_H else 0.0
        elif cancelled and cancel_h is not None and cancel_h < h - EDGE_H:
            y[h] = None          # A3-37: a cancellation is not a natural failure to sell
        elif end_h is not None and end_h >= h - EDGE_H:
            y[h] = 0.0           # listed the whole h hours, not all units sold
        else:
            y[h] = None          # ended before h (listing shorter than h): censored
    out["sold_before_h"] = y
    return out


# -- production inventory --------------------------------------------------------------------
def production_run(conn, region: str, scope: str) -> dict:
    """What the production statistics run stored in the backup: its time
    (kpi_own_offsets), the items with a model (analysis' active rule on the
    stored item_kpis: p50 and enough sold units; checked by fidelity), and its own-case
    figures (kpi_recal own cases per horizon, the market offset's weighted
    cases and sales, A/B arms, promised, fill table)."""
    row = conn.execute("SELECT computed_at, cases, sold, expected, delta FROM kpi_own_offsets"
                       " WHERE region=? AND scope=? AND item_id=-1", (region, scope)).fetchone()
    t_end = int(row[0]) if row else int(conn.execute(
        "SELECT MAX(taken_at) FROM snapshots WHERE region=?", (region,)).fetchone()[0] or 0)
    from . import analysis
    models = {(i, s or "") for i, s in conn.execute(
        "SELECT item_id, suffix FROM item_kpis WHERE region=? AND scope=? AND p50 > 0"
        " AND COALESCE(sold_units, 0) >= ?", (region, scope, analysis.MIN_ENGINE_UNITS))}
    own_cases = dict(conn.execute("SELECT horizon, own_cases FROM kpi_recal WHERE region=? AND"
                                  " scope=?", (region, scope)).fetchall())
    checks = {(k, p): (n, v, v2, at) for k, p, n, v, v2, at in conn.execute(
        "SELECT kind, part, cases, value, value2, computed_at FROM kpi_checks WHERE region=?"
        " AND scope=? AND kind IN ('ab', 'promised', 'fill', 'abr')", (region, scope))}
    return {"t_end": t_end, "models": models,
            "stored": {"market_offset": None if not row else
                       {"weighted_cases": row[1], "weighted_sold": row[2],
                        "weighted_expected": row[3], "delta": row[4]},
                       "own_cases_per_horizon": {int(h): n for h, n in own_cases.items()},
                       "ab_cases": {p: n for (k, p), (n, *_r) in checks.items() if k == "ab"},
                       "promised": {p: {"cases": n, "promised": v, "achieved": v2}
                                    for (k, p), (n, v, v2, _a) in checks.items()
                                    if k == "promised"},
                       "fill_own": next(({"cases": n, "offset": v, "sold": v2,
                                          "computed_at": at}
                                         for (k, p), (n, v, v2, at) in checks.items()
                                         if k == "fill" and p == "own"), None),
                       "rules_ab": {p: n for (k, p), (n, *_r) in checks.items()
                                    if k == "abr"}}}


def ess(weights: list[float]) -> float:
    """Kish effective sample size (sum w)^2 / sum w^2."""
    s2 = sum(w * w for w in weights)
    return round(sum(weights) ** 2 / s2, 2) if s2 else 0.0


def consumers(pa: dict, models: set, began: int | None) -> dict:
    """The populations each production consumer takes from ownresults.cases
    (code references in report 23 §2), with weights."""
    from . import rulesab
    cases, keys = pa["cases"], pa["case_keys"]
    cal = [(k, c) for k, c in zip(keys, cases) if (c.item_id, c.suffix) in models]
    per_h = {}
    for h in HORIZONS:
        obs = [(c.weight, y) for _k, c in cal if (y := c.outcome(h)) is not None]
        per_h[h] = {"observations": len(obs), "weighted": round(sum(w for w, _ in obs), 4),
                    "weighted_sold": round(sum(w * y for w, y in obs), 4),
                    "sold": int(sum(y for _w, y in obs)), "ess_kish": ess([w for w, _ in obs]),
                    "api": sum(1 for k, c in cal if k.startswith("api:")
                               and c.outcome(h) is not None)}
    ab = [c for _k, c in cal if (c.sold_after if c.sold_after is not None
                                 else (c.ended_after or c.listing))]
    rab = [c for c in cases if began is not None and began <= c.posted_at
           < began + rulesab.DAYS * 86400 and (c.sold_after is not None
                                                or c.ended_after is not None)]
    return {
        "cases": {"total": len(cases), "posts": sum(1 for k in keys if not k.startswith("api:")),
                  "api": sum(1 for k in keys if k.startswith("api:")),
                  "weights": {"sum": round(sum(c.weight for c in cases), 4),
                              "min": round(min((c.weight for c in cases), default=0), 4),
                              "max": round(max((c.weight for c in cases), default=0), 4),
                              "ess_kish": ess([c.weight for c in cases])}},
        "calibration": {"code": "ownresults.correct: cases(keys=set(models)) -> raw_chances"
                                " per horizon with a defined outcome; weight OWN_WEIGHT x decay",
                        "cases_with_model": len(cal),
                        "cases_without_model": len(cases) - len(cal),
                        "per_horizon": per_h},
        "promised": {"code": "ownresults.write_promised: the calibration's stamps (same"
                             " population, unweighted share sold)",
                     "per_horizon": {h: {"cases": v["observations"], "sold": v["sold"],
                                         "achieved": round(v["sold"] / v["observations"], 4)
                                         if v["observations"] else None}
                                     for h, v in per_h.items()}},
        "ab_arms": {"code": "backtest.ab_rows on the calibration's cases (items with a model)"
                            " with a positive time (sold, ended or listing hours); sold ="
                            " sold_after set: an API case is always a sale, a cancellation"
                            " always a failure (A3-37)",
                    "cases": len(ab), "sold": sum(1 for c in ab if c.sold_after is not None),
                    "api": sum(1 for c in ab if c.source == "api")},
        "rules_ab": {"code": "rulesab.rows: cases posted inside the test window with an end;"
                             " sold = sold_after set (cancellation = failure, A3-37)",
                     "began": began, "cases": len(rab),
                     "api": sum(1 for c in rab if c.source == "api")},
        "fill_table": {"code": "filltable.own_offset: no suffix, not gear, outcome(8) defined,"
                               " market book with daily demand > 0; its own (daily) run time",
                       "note": "reproduced at its stored run time in fill_fidelity"}}


def _totals(cases: list) -> tuple:
    n = {h: 0 for h in HORIZONS}
    w = ws = 0.0
    for c in cases:
        for h in HORIZONS:
            y = c.outcome(h)
            if y is not None:
                n[h] += 1
                w += c.weight
                ws += c.weight * y
    return n, round(w, 4), round(ws, 4)


def explain_by_one_removal(pa: dict, models: set, stored: dict) -> list:
    """When the reproduction differs from the stored run: the single cases
    whose removal makes every stored figure (observations per horizon,
    weighted cases and sales) match exactly. Evidence of what the run did
    not have, not of why."""
    off = stored.get("market_offset")
    if not off:
        return []
    want = ({h: stored["own_cases_per_horizon"].get(h) for h in HORIZONS},
            round(off["weighted_cases"], 4), round(off["weighted_sold"], 4))
    cal = [(k, c) for k, c in zip(pa["case_keys"], pa["cases"])
           if (c.item_id, c.suffix) in models]
    full = _totals([c for _k, c in cal])
    out = []
    for i, (k, c) in enumerate(cal):
        one = _totals([c])
        got = ({h: full[0][h] - one[0][h] for h in HORIZONS}, round(full[1] - one[1], 4),
               round(full[2] - one[2], 4))
        if got[0] == want[0] and abs(got[1] - want[1]) < 1e-3 and abs(got[2] - want[2]) < 1e-3:
            out.append({"case": k, "source": c.source, "item": [c.item_id, c.suffix],
                        "posted_or_first_seen": c.posted_at, "weight": round(c.weight, 4)})
    return out


def fill_population(conn, region: str, scope: str, houses, now: int) -> dict:
    """filltable.own_offset's population at its own run time: cases with no
    suffix, an item in the market's statistics without a gear rate, an 8 h
    outcome and daily demand > 0 in the market book. The statistics read are
    the stored ones (a later run than the fill table's: a proxy)."""
    from . import filltable as ft
    kpis = {(i, s or ""): g for i, s, g in conn.execute(
        "SELECT item_id, suffix, gear_rate FROM item_kpis WHERE region=? AND scope=?",
        (region, scope))}
    # the evidence the fill table had: posts and mails imported by its run
    # time (removed inside a savepoint that is always rolled back)
    conn.execute("SAVEPOINT fill_vintage")
    try:
        later = (conn.execute("SELECT COUNT(*) FROM my_posts WHERE region=? AND imported_at > ?",
                              (region, now)).fetchone()[0],
                 conn.execute("SELECT COUNT(*) FROM my_auction_results WHERE region=? AND"
                              " imported_at > ?", (region, now)).fetchone()[0])
        conn.execute("DELETE FROM my_posts WHERE region=? AND imported_at > ?", (region, now))
        conn.execute("DELETE FROM my_auction_results WHERE region=? AND imported_at > ?",
                     (region, now))
        cases = orr.cases(conn, region, houses, now)
    finally:
        conn.execute("ROLLBACK TO fill_vintage")
        conn.execute("RELEASE fill_vintage")
    books: dict = {}
    n = sold = 0
    for c in cases:
        if c.suffix or (c.item_id, "") not in kpis or kpis[(c.item_id, "")] is not None:
            continue
        y = c.outcome(8)
        if y is None:
            continue
        if c.item_id not in books:
            books[c.item_id] = ft.ItemBook(ft._rows(conn, region, houses, c.item_id,
                                                    c.posted_at - 8 * 86400))
        if books[c.item_id].daily(c.posted_at) <= 0:
            continue
        n += 1
        sold += int(y)
    return {"cases": n, "sold": sold, "now": now,
            "api": sum(1 for c in cases if c.source == "api"),
            "imported_later_left_out": {"posts": later[0], "mails": later[1]}}


# -- building observations -------------------------------------------------------------------
def _attrs(conn, region: str, market: str, posts: list, prow: list) -> tuple[dict, dict]:
    """Per post key: (segment, duration, liquidity, price mode); per item:
    the segment, liquidity of an API case (no post of its own)."""
    row_of = {r["post_key"]: r for r in prow}
    liq = vb._liquidity(conn, region)
    gear = vb._gear_items(conn)
    com_items: dict = {}
    for r in prow:
        com_items.setdefault((r["item_id"], r["suffix"]), set()).add(r["segment"])
    post_attr = {}
    for p in posts:
        r = row_of.get(p.key, {})
        post_attr[p.key] = (r.get("segment", "other"), str(p.duration_h or "unknown"),
                            str(r.get("liquidity") or "not_in_statistics"),
                            str(r.get("price_mode") or "none"))
    def item_attr(item: int, sfx: str) -> tuple:
        segs = com_items.get((item, sfx), set())
        seg = ("gear" if sfx or item in gear else
               "commodity" if "commodity" in segs else "other")
        return (seg, "api", liq.get(f"{market}|{item}|{sfx}", "not_in_statistics"), "api")
    return post_attr, {"fn": item_attr}


def obs_a(pa: dict, models: set, attr: dict, item_attr, cutoff: int) -> list[Obs]:
    """Pairing A: the production cases themselves (ownresults.Case)."""
    out = []
    api_mail = {f"api:{a['house_id']}:{a['auction_id']}": a["mail"] for a in pa["api_cases"]}
    for k, c in zip(pa["case_keys"], pa["cases"]):
        api = k.startswith("api:")
        seg, dur, liq, mode = item_attr(c.item_id, c.suffix) if api else attr.get(
            k, ("other", str(c.listing), "not_in_statistics", "none"))
        out.append(Obs(k, "api" if api else "post", (c.item_id, c.suffix), c.posted_at,
                       c.weight, {h: c.outcome(h) for h in HORIZONS}, seg, dur, liq, mode,
                       {h: mature_for(c.posted_at, h, cutoff) for h in HORIZONS},
                       c.sold_after, 0, 0, int((c.item_id, c.suffix) in models),
                       api_mail.get(k, ""), c.listing))
    return out


def obs_u(posts: list, sem: dict, clean: dict, pa: dict, models: set, attr: dict, item_attr,
          now: int, cutoff: int, u_given: set) -> list[Obs]:
    """Pairing U: every post the unified engine resolves completely and
    without ambiguity, decision conflict or import collision (clean[key]),
    with the same weight rule as production; plus the production API cases
    whose mail the engine gives to no post (none is moved or merged)."""
    out = []
    for p in posts:
        s = sem.get(p.key)
        if s is None or s["unresolved"] or not clean.get(p.key):
            continue
        seg, dur, liq, mode = attr[p.key]
        out.append(Obs(p.key, "post", (p.item_id, p.suffix or ""), p.posted_at,
                       orr._weight(p.posted_at, now), dict(s["sold_before_h"]), seg, dur, liq,
                       mode, {h: mature_for(p.posted_at, h, cutoff) for h in HORIZONS},
                       s["last_sale_h"], s["partial_sale"], s["cancellation"],
                       int((p.item_id, p.suffix or "") in models), "", p.duration_h))
    for a, c in zip([k for k in pa["case_keys"] if k.startswith("api:")],
                    [c for k, c in zip(pa["case_keys"], pa["cases"]) if k.startswith("api:")]):
        api = next(x for x in pa["api_cases"] if f"api:{x['house_id']}:{x['auction_id']}" == a)
        if api["mail"] in u_given:
            continue
        seg, dur, liq, mode = item_attr(c.item_id, c.suffix)
        out.append(Obs(a, "api", (c.item_id, c.suffix), c.posted_at, c.weight,
                       {h: c.outcome(h) for h in HORIZONS}, seg, dur, liq, mode,
                       {h: mature_for(c.posted_at, h, cutoff) for h in HORIZONS},
                       c.sold_after, 0, 0, int((c.item_id, c.suffix) in models), api["mail"],
                       None))
    return out


# -- scenarios -------------------------------------------------------------------------------
def scenario_name(api: str, pairing: str, maturity: str, listing: str = "asymmetric") -> str:
    return f"pairing={pairing}|api={api}|maturity={maturity}|listing={listing}"


LABELS = {scenario_name("all", "A", "off"): "D0 production baseline",
          scenario_name("none", "A", "off"): "D1 without sold-only API cases",
          scenario_name("without_possible_overlaps", "A", "off"):
          "D2 without the 2 possible overlaps (sensitivity)",
          scenario_name("all", "U", "off"): "D3 unified reconciliation",
          scenario_name("all", "A", "on"): "D4 maturity per event",
          scenario_name("all", "A", "off", "symmetric"):
          "D4b listings shorter than h left out whatever the outcome",
          scenario_name("none", "U", "on", "symmetric"): "full: D1 + D3 + D4 + D4b"}


def select(obs: list[Obs], api: str, maturity: str, overlaps: set, h: int,
           listing: str = "asymmetric") -> list[Obs]:
    """The observations of one scenario at horizon h (calibration consumer:
    items with a model only). listing 'asymmetric' is production's
    Case.outcome: a post listed for less than h counts when it sold and is
    censored when it expired; 'symmetric' leaves every known listing shorter
    than h out, whatever the outcome."""
    out = []
    for o in obs:
        if not o.model or o.y.get(h) is None:
            continue
        if listing == "symmetric" and o.listing is not None and o.listing < h - EDGE_H:
            continue
        if o.source == "api" and (api == "none" or (api == "without_possible_overlaps"
                                                    and o.mail in overlaps)):
            continue
        if maturity == "on" and not o.mature[h]:
            continue
        out.append(o)
    return out


def _rate_h(sel: list[Obs], h: int, weighted: bool = True) -> float | None:
    if weighted:
        w = sum(o.weight for o in sel)
        return sum(o.weight * o.y[h] for o in sel) / w if w else None
    return sum(o.y[h] for o in sel) / len(sel) if sel else None


def _median(xs: list) -> float | None:
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    n = len(xs)
    return round(xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2, 3)


def describe(sel: list[Obs], h: int, all_defined: int) -> dict:
    """Population, outcomes, weights and composition of one scenario at h."""
    pos = sum(1 for o in sel if o.y[h] == 1)
    by_item: dict = defaultdict(list)
    for o in sel:
        by_item[o.item].append(int(o.y[h]))
    rho = vb.icc(by_item)
    d = vb.deff([len(v) for v in by_item.values()], rho)
    comp = {f: dict(sorted(_count(sel, f).items())) for f in
            ("segment", "duration", "liquidity", "price_mode", "source")}
    wr = _rate_h(sel, h)
    return {"n": len(sel), "positive": pos, "negative": len(sel) - pos,
            "partial_posts": sum(o.partial for o in sel),
            "coverage_of_defined": round(len(sel) / all_defined, 4) if all_defined else None,
            "weighted_sell_rate": round(wr, 4) if wr is not None else None,
            "unweighted_sell_rate": round(pos / len(sel), 4) if sel else None,
            "wilson_nominal": vb.wilson(pos, len(sel)),
            "weight_sum": round(sum(o.weight for o in sel), 4),
            "ess_kish": ess([o.weight for o in sel]), "items": len(by_item),
            "icc_item": round(rho, 4) if rho is not None else None,
            "design_effect_item": round(d, 3),
            "ess_items": round(len(sel) / d, 1) if d else None,
            "median_hours_to_sale": _median([o.time_to_sale_h for o in sel if o.y[h] == 1]),
            "composition": comp,
            "rate_by": {f: {k: {"n": len(g), "weighted_sell_rate":
                                round(r, 4) if (r := _rate_h(g, h)) is not None else None}
                            for k in sorted({str(getattr(o, f)) for o in sel})
                            for g in [[o for o in sel if str(getattr(o, f)) == k]]}
                        for f in ("segment", "duration")}}


def _count(rows: list, f: str) -> dict:
    out: dict = defaultdict(int)
    for r in rows:
        out[str(getattr(r, f))] += 1
    return out


def scenarios(obs: dict, overlaps: set) -> dict:
    """The full factorial (pairing x API cases x maturity) at every horizon."""
    out = {}
    for pairing in ("A", "U"):
        for api in API_LEVELS:
            for mat in ("off", "on"):
                for lst in ("asymmetric", "symmetric"):
                    name = scenario_name(api, pairing, mat, lst)
                    per_h = {}
                    for h in HORIZONS:
                        defined = sum(1 for o in obs[pairing]
                                      if o.model and o.y.get(h) is not None)
                        sel = select(obs[pairing], api, mat, overlaps, h, lst)
                        per_h[h] = describe(sel, h, defined)
                        per_h[h]["ids_sha256"] = ts.sha("\n".join(sorted(o.uid for o in sel)))
                    out[name] = {"label": LABELS.get(name, ""), "per_horizon": per_h}
    return out


def _boot_diff(a: list[Obs], b: list[Obs], h: int, draws: int = BOOTSTRAP,
               seed: int = SEED) -> dict:
    """Weighted rate difference b - a with a paired item-cluster bootstrap
    (the same items drawn for both scenarios)."""
    items = sorted({o.item for o in a} | {o.item for o in b}, key=str)
    ga: dict = defaultdict(list)
    gb: dict = defaultdict(list)
    for o in a:
        ga[o.item].append(o)
    for o in b:
        gb[o.item].append(o)
    ra, rb = _rate_h(a, h), _rate_h(b, h)
    point = None if ra is None or rb is None else round(rb - ra, 4)
    if len(items) < vb.MIN_CLUSTERS or point is None:
        return {"difference": point, "interval": None, "items": len(items)}
    rng = random.Random(seed)
    diffs = []
    for _ in range(draws):
        pick = [items[rng.randrange(len(items))] for _ in items]
        sa = [o for i in pick for o in ga.get(i, ())]
        sb = [o for i in pick for o in gb.get(i, ())]
        x, y = _rate_h(sa, h), _rate_h(sb, h)
        if x is not None and y is not None:
            diffs.append(y - x)
    diffs.sort()
    n = len(diffs)
    return {"difference": point, "interval": [round(diffs[int(0.025 * n)], 4),
                                              round(diffs[int(0.975 * n) - 1], 4)],
            "items": len(items), "draws": draws, "seed": seed}


STEP = {"api": ("all", "none"), "pairing": ("A", "U"), "maturity": ("off", "on"),
        "listing": ("asymmetric", "symmetric")}


def _sel(obs: dict, overlaps: set, levels: dict, h: int) -> list[Obs]:
    return select(obs[levels["pairing"]], levels["api"], levels["maturity"], overlaps, h,
                  levels["listing"])


def effects(obs: dict, overlaps: set) -> dict:
    """One-factor differences from D0, leave-one-out differences from the
    full set, the D2 sensitivity, and the Shapley (order-averaged) split of
    the full change: an order-dependent cumulative step is never given to
    one correction alone."""
    base = {"api": "all", "pairing": "A", "maturity": "off", "listing": "asymmetric"}
    full = {"api": "none", "pairing": "U", "maturity": "on", "listing": "symmetric"}
    out: dict = {}
    for h in HORIZONS:
        d0 = _sel(obs, overlaps, base, h)
        one = {f: _boot_diff(d0, _sel(obs, overlaps, {**base, f: STEP[f][1]}, h), h)
               for f in FACTORS}
        one["possible_overlaps_only"] = _boot_diff(
            d0, _sel(obs, overlaps, {**base, "api": "without_possible_overlaps"}, h), h)
        fs = _sel(obs, overlaps, full, h)
        loo = {f: _boot_diff(_sel(obs, overlaps, {**full, f: STEP[f][0]}, h), fs, h)
               for f in FACTORS}
        r: dict = {}
        for order in permutations(FACTORS):
            lv = dict(base)
            prev = _rate_h(_sel(obs, overlaps, lv, h), h)
            path = []
            for f in order:
                lv[f] = STEP[f][1]
                cur = _rate_h(_sel(obs, overlaps, lv, h), h)
                path.append((f, None if prev is None or cur is None else cur - prev))
                prev = cur
            r["->".join(order)] = {f: round(v, 4) if v is not None else None for f, v in path}
        shap = {f: round(sum(p[f] for p in r.values() if p[f] is not None) / len(r), 4)
                for f in FACTORS}
        total = _boot_diff(d0, fs, h)
        spread = {f: [min(v), max(v)] if (v := [p[f] for p in r.values() if p[f] is not None])
                  else None for f in FACTORS}
        out[h] = {"one_factor_from_d0": one, "leave_one_out_from_full": loo,
                  "total_d0_to_full": total, "shapley": shap,
                  "step_range_over_orders": spread, "paths": r,
                  "directions": {f: _direction(one[f], loo[f]) for f in FACTORS}}
    return out


def _direction(one: dict, loo: dict) -> str:
    """'up' / 'down' only when both the one-factor and the leave-one-out
    intervals exclude 0 on the same side; else 'not_established'."""
    def side(d):
        iv = d.get("interval")
        if not iv:
            return None
        return "up" if iv[0] > 0 else "down" if iv[1] < 0 else None
    a, b = side(one), side(loo)
    return a if a and a == b else "not_established"


def short_listings(obs: list[Obs]) -> dict:
    """Production's Case.outcome for a listing shorter than h: a sale within
    h counts as 1, an expiry is censored. Per horizon: how many observations
    of short listings enter, by outcome, and how many are censored, among
    items with a model (outcome-dependent inclusion)."""
    out = {}
    for h in HORIZONS:
        short = [o for o in obs if o.model and o.listing is not None
                 and o.listing < h - EDGE_H]
        out[h] = {"short_listings": len(short),
                  "entered_as_sale": sum(1 for o in short if o.y.get(h) == 1),
                  "entered_as_non_sale": sum(1 for o in short if o.y.get(h) == 0),
                  "censored": sum(1 for o in short if o.y.get(h) is None)}
    return out


# -- inclusion, API linkability, bounds, dependence -------------------------------------------
def inclusion(posts: list, sem: dict, clean: dict, attr: dict, pa: dict, models: set) -> dict:
    """Among posts with a complete, clean unified outcome: the share that
    reaches the production calibration (an A post case on an item with a
    model), by outcome (all units sold or not) and stratum."""
    a_keys = set(pa["post_cases"])
    rows = []
    for p in posts:
        s = sem.get(p.key)
        if s is None or s["unresolved"] or not clean.get(p.key):
            continue
        seg, dur, liq, mode = attr[p.key]
        rows.append({"sold": s["all_units_sold"], "in": int(p.key in a_keys and (
            p.item_id, p.suffix or "") in models), "in_a": int(p.key in a_keys),
                     "segment": seg, "duration": dur, "liquidity": liq, "price_mode": mode,
                     "partial": s["partial_sale"]})
    def block(rs):
        out = {}
        for lab, v in (("sold", 1), ("not_sold", 0)):
            g = [r for r in rs if r["sold"] == v]
            k = sum(r["in"] for r in g)
            out[lab] = {"posts": len(g), "included": k,
                        "rate": round(k / len(g), 4) if g else None,
                        "wilson_nominal": vb.wilson(k, len(g))}
        a, b = out["sold"]["rate"], out["not_sold"]["rate"]
        out["ratio_sold_vs_not"] = round(a / b, 3) if a is not None and b else None
        return out
    strata = {f: {str(v): block([r for r in rows if r[f] == v])
                  for v in sorted({r[f] for r in rows}, key=str)}
              for f in ("segment", "duration", "liquidity", "price_mode")}
    excl: dict = defaultdict(int)
    for r in rows:
        if not r["in_a"]:
            excl["no_a_post_case:" + ("partial" if r["partial"] else
                                      "sold" if r["sold"] else "not_sold")] += 1
        elif not r["in"]:
            excl["no_model"] += 1
    return {"universe": "posts with a complete, clean unified outcome", "posts": len(rows),
            "overall": block(rows), "strata": strata, "exclusions": dict(sorted(excl.items()))}


def mantel_haenszel(tables: list[tuple]) -> float | None:
    """Pooled odds ratio over 2x2 tables (a, b, c, d): a = exposed & event."""
    num = den = 0.0
    for a, b, c, d in tables:
        n = a + b + c + d
        if n:
            num += a * d / n
            den += b * c / n
    return round(num / den, 3) if den else None


def snapshots_between(times: list[int], start: int, end: int) -> int:
    from bisect import bisect_left, bisect_right
    return bisect_right(times, end) - bisect_left(times, start)


def linkability(conn, region: str, posts: list, sem: dict, clean: dict, attr: dict,
                houses) -> dict:
    """D5: own outcomes vs the heuristic API-linkable subset (outcomes.api_links,
    unique). By outcome, within strata (Mantel-Haenszel pooled odds ratio of a
    link for a sold post), and for sold posts against the API pictures
    taken between posting and the sale mail (an upper bound of the sale time:
    the mail can lag the sale, PR 9 D-1)."""
    links = oc.api_links(conn, region, posts)
    times = sorted(t for (t,) in conn.execute(
        "SELECT taken_at FROM snapshots WHERE region=? AND house_id IN ({})".format(
            ",".join("?" * len(houses))), (region, *houses)))
    rows = []
    for p in posts:
        s = sem.get(p.key)
        if s is None or s["unresolved"] or not clean.get(p.key):
            continue
        link = links.get(p.key, ("none", None, None, ()))[0]
        seg, dur, liq, _m = attr[p.key]
        first = s["first_sale_h"]
        snaps = None
        if first is not None:
            snaps = snapshots_between(times, p.posted_at + oc.API_FIRST_SEEN_S[0],
                                      p.posted_at + int(first * 3600))
        rows.append({"sold": s["all_units_sold"], "linked": int(link == "unique"),
                     "class": link, "segment": seg, "duration": dur, "liquidity": liq,
                     "snapshots_before_sale_mail": snaps, "first_sale_h": first})
    def rate_by(rs):
        out = {}
        for lab, v in (("sold", 1), ("not_sold", 0)):
            g = [r for r in rs if r["sold"] == v]
            k = sum(r["linked"] for r in g)
            out[lab] = {"posts": len(g), "linked": k,
                        "rate": round(k / len(g), 4) if g else None,
                        "wilson_nominal": vb.wilson(k, len(g))}
        return out
    strata_tables = {}
    for f in ("segment", "duration", "liquidity"):
        tabs, per = [], {}
        for v in sorted({r[f] for r in rows}, key=str):
            g = [r for r in rows if r[f] == v]
            a = sum(1 for r in g if r["sold"] and r["linked"])
            b = sum(1 for r in g if r["sold"] and not r["linked"])
            c = sum(1 for r in g if not r["sold"] and r["linked"])
            d = sum(1 for r in g if not r["sold"] and not r["linked"])
            tabs.append((a, b, c, d))
            per[str(v)] = {**rate_by(g), "odds_ratio": mantel_haenszel([(a, b, c, d)])}
        strata_tables[f] = {"per_stratum": per, "mantel_haenszel_or": mantel_haenszel(tabs)}
    a = sum(1 for r in rows if r["sold"] and r["linked"])
    b = sum(1 for r in rows if r["sold"] and not r["linked"])
    c = sum(1 for r in rows if not r["sold"] and r["linked"])
    d = sum(1 for r in rows if not r["sold"] and not r["linked"])
    sold = [r for r in rows if r["sold"]]
    by_snap: dict = {}
    for lab, lo, hi in (("no_picture_before_sale_mail", 0, 0), ("one_picture", 1, 1),
                        ("two_or_more", 2, 10 ** 9)):
        g = [r for r in sold if r["snapshots_before_sale_mail"] is not None
             and lo <= r["snapshots_before_sale_mail"] <= hi]
        k = sum(r["linked"] for r in g)
        by_snap[lab] = {"posts": len(g), "linked": k, "rate": round(k / len(g), 4) if g
                        else None, "wilson_nominal": vb.wilson(k, len(g))}
    by_tts = {}
    for blo, bhi in TTS_BUCKETS:
        g = [r for r in sold if r["first_sale_h"] is not None and blo <= r["first_sale_h"] < bhi]
        k = sum(r["linked"] for r in g)
        by_tts[f"{blo:g}-{bhi:g}h" if bhi < 1e8 else f"{blo:g}h+"] = {
            "posts": len(g), "linked": k, "rate": round(k / len(g), 4) if g else None}
    gaps = [b_ - a_ for a_, b_ in zip(times, times[1:])]
    return {"universe": "posts with a complete, clean unified outcome", "posts": len(rows),
            "overall": rate_by(rows), "crude_odds_ratio": mantel_haenszel([(a, b, c, d)]),
            "strata": strata_tables, "sold_by_pictures_before_sale_mail": by_snap,
            "sold_by_hours_to_first_sale_mail": by_tts,
            "link_classes": dict(sorted(_countd(rows, "class").items())),
            "link_classes_by_outcome": {
                lab: dict(sorted(_countd([r for r in rows if r["sold"] == v], "class").items()))
                for lab, v in (("sold", 1), ("not_sold", 0))},
            "pictures": {"count": len(times), "median_gap_h": _median([g / 3600 for g in gaps]),
                         "max_gap_h": round(max(gaps) / 3600, 2) if gaps else None},
            "note": "association only: the mechanism is not established"}


def _countd(rows: list, f: str) -> dict:
    out: dict = defaultdict(int)
    for r in rows:
        out[str(r[f])] += 1
    return out


def bounds(posts: list, sem: dict, attr: dict, population: set) -> dict:
    """Worst / best case (Manski) for 'all units sold' over every post of the
    production window and market, unknown outcomes set to 0 then 1. No
    missing-at-random assumption."""
    def b(keys):
        known = [sem[k]["all_units_sold"] for k in keys if k in sem and not sem[k]["unresolved"]]
        unknown = len(keys) - len(known)
        n = len(keys)
        return {"posts": n, "known": len(known), "unknown": unknown,
                "observed_rate": round(sum(known) / len(known), 4) if known else None,
                "lower": round(sum(known) / n, 4) if n else None,
                "upper": round((sum(known) + unknown) / n, 4) if n else None}
    keys = [p.key for p in posts if p.key in population]
    out = {"all": b(keys)}
    for seg in sorted({attr[k][0] for k in keys}):
        out[seg] = b([k for k in keys if attr[k][0] == seg])
    return out


def dependence(obs: list[Obs], h: int = 8) -> dict:
    """Repeated listings of one item: ICC, design effect and the share of the
    calibration weight held by each segment and by the top items."""
    sel = [o for o in obs if o.model and o.y.get(h) is not None]
    by_item: dict = defaultdict(list)
    wt: dict = defaultdict(float)
    for o in sel:
        by_item[o.item].append(int(o.y[h]))
        wt[o.item] += o.weight
    total = sum(wt.values()) or 1.0
    seg_w: dict = defaultdict(float)
    seg_n: dict = defaultdict(int)
    for o in sel:
        seg_w[o.segment] += o.weight
        seg_n[o.segment] += 1
    top = sorted(wt.values(), reverse=True)
    rho = vb.icc(by_item)
    return {"horizon": h, "observations": len(sel), "items": len(by_item),
            "listings_per_item_max": max((len(v) for v in by_item.values()), default=0),
            "icc_item": round(rho, 4) if rho is not None else None,
            "design_effect": round(vb.deff([len(v) for v in by_item.values()], rho), 3),
            "weight_share_by_segment": {k: round(v / total, 4) for k, v in sorted(seg_w.items())},
            "observation_share_by_segment": {k: round(v / len(sel), 4) if sel else None
                                             for k, v in sorted(seg_n.items())},
            "weight_share_top_5_items": round(sum(top[:5]) / total, 4),
            "weight_share_top_20_items": round(sum(top[:20]) / total, 4)}


# -- the whole report ------------------------------------------------------------------------
def parameters() -> dict:
    from . import rulesab
    return {"selectionbias": {"version": SELECTIONBIAS_VERSION, "MAIL_LAG_H": MAIL_LAG_H,
                              "EDGE_H": EDGE_H, "BOOTSTRAP": BOOTSTRAP, "SEED": SEED,
                              "HORIZONS": list(HORIZONS)},
            "ownresults": {"OWN_DAYS": orr.OWN_DAYS, "OWN_WEIGHT": orr.OWN_WEIGHT,
                           "OWN_HALF_LIFE_D": orr.OWN_HALF_LIFE_D,
                           "MATCH_SLACK_H": orr.MATCH_SLACK_H},
            "rulesab": {"DAYS": rulesab.DAYS},
            "outcomes": {"engine": oc.ENGINE, "API_FIRST_SEEN_S":
                         list(oc.API_FIRST_SEEN_S)},
            "truthset": ts.parameters()["truthset"]}


def compute(conn, region: str = REGION) -> dict:
    """The whole diagnosis on an open copy (nothing written)."""
    t0 = ts.compute(conn, region)
    prow = t0.pop("_post_rows")
    stats_now = int(t0["statistics_time"])
    market = t0["production"]["primary_market"]
    houses, _t = next((h, t) for m, h, t in ts.scopes(conn, region) if m == market)
    run = production_run(conn, region, market)
    t_end, models = run["t_end"], run["models"]
    posts, mails = oc.load(conn, region)
    rec = oc.reconcile(posts, mails)
    u = ts.u_links(rec)
    mail_of = {m.key: m for m in mails}
    sem = {p.key: semantics(p, u.get(p.key, []), mail_of) for p in posts}
    amb = rec.ambiguous_posts()
    row_of = {r["post_key"]: r for r in prow}
    for k in amb:
        if k in sem:
            sem[k]["unresolved"] = 1
            sem[k]["sold_before_h"] = {h: None for h in HORIZONS}
    clean = {k: int(not r["journal_conflict"] and r["import_collision"] != 1)
             for k, r in row_of.items()}
    attr, ia = _attrs(conn, region, market, posts, prow)
    item_attr = ia["fn"]
    pa = ts.production_a(conn, region, houses, t_end)
    # fidelity: the reproduction against ownresults.cases and the stored run
    from dataclasses import astuple
    real = [astuple(c) for c in orr.cases(conn, region, houses, t_end)]
    began = None
    abr = run["stored"]["rules_ab"]
    from . import rulesab
    began = rulesab.start(conn, region, market, t_end) if abr else None
    inv = consumers(pa, models, began)
    fill_at = (run["stored"]["fill_own"] or {}).get("computed_at")
    fill = fill_population(conn, region, market, houses, int(fill_at)) if fill_at else None
    stored: dict = run["stored"]
    cal = inv["calibration"]["per_horizon"]
    fid: dict = {
        "cases_identical_to_ownresults_cases": [astuple(c) for c in pa["cases"]] == real,
        "own_cases_per_horizon": {h: [cal[h]["observations"],
                                      stored["own_cases_per_horizon"].get(h)]
                                  for h in HORIZONS},
        "market_offset_weighted": None if not stored["market_offset"] else {
            "reproduced": [round(sum(cal[h]["weighted"] for h in HORIZONS), 4),
                           round(sum(cal[h]["weighted_sold"] for h in HORIZONS), 4)],
            "stored": [round(stored["market_offset"]["weighted_cases"], 4),
                       round(stored["market_offset"]["weighted_sold"], 4)]},
        "ab_cases": [inv["ab_arms"]["cases"], sum(stored["ab_cases"].values())],
        "fill_table": None if not fill else [fill["cases"], fill["sold"],
                                             stored["fill_own"]["cases"],
                                             stored["fill_own"]["sold"]],
        "model_keys": "item_kpis rows with p50 and sold_units >= MIN_ENGINE_UNITS (analysis'"
                      " active items), checked against the stored run"}
    fid["calibration_reproduced"] = all(a == b for a, b in fid["own_cases_per_horizon"]
                                        .values()) and (fid["market_offset_weighted"] is None
                                                        or fid["market_offset_weighted"]
                                                        ["reproduced"] == fid[
                                                            "market_offset_weighted"]["stored"])
    fid["explained_by_removing_one_case"] = [] if fid["calibration_reproduced"] else \
        explain_by_one_removal(pa, models, stored)
    overlaps = {r["mail"] for r in t0["api_cases"]["records"]
                if r["class"] in ("possible_overlap", "duplicate_supported")}
    u_given = {mk for ls in u.values() for mk, _n in ls}
    cutoff = t_end
    obs = {"A": obs_a(pa, models, attr, item_attr, cutoff),
           "U": obs_u(posts, sem, clean, pa, models, attr, item_attr, t_end, cutoff, u_given)}
    sc = scenarios(obs, overlaps)
    eff = effects(obs, overlaps)
    semantics_counts = {k: sum(1 for p in posts if p.key in pa["population"]
                               and sem[p.key][k] == 1)
                        for k in ("any_units_sold", "all_units_sold", "complete_non_sale",
                                  "partial_sale", "cancellation", "unresolved")}
    sold_before = {h: {str(v): sum(1 for p in posts if p.key in pa["population"]
                                   and sem[p.key]["sold_before_h"][h] == v)
                       for v in (1.0, 0.0, None)} for h in HORIZONS}
    result = {
        "version": SELECTIONBIAS_VERSION, "region": region, "market": market,
        "houses": list(houses), "statistics_time": stats_now, "run_time": t_end,
        "event_cutoff": cutoff,
        "vintage": {**t0["vintage"], "label": "exploratory, retrospective: one historical"
                    " backup; outcomes as stored, event cutoff = the production run time"},
        "inputs_hash": t0["inputs_hash"], "truthset_main_analysis": t0["main_analysis_sha256"],
        "production": {"stored": _jsonable(stored), "consumers": inv, "fidelity": fid,
                       "posts_in_window": pa["posts_in_window"],
                       "posts_in_market": len(pa["population"]),
                       "post_cases": len(pa["post_cases"]), "api_cases": pa["api_cases"],
                       "fill_population": fill},
        "outcome_semantics": {"posts_in_market": len(pa["population"]),
                              "counts": semantics_counts, "sold_before_h": sold_before,
                              "cancellation_mails": sum(1 for m in mails
                                                        if m.outcome == "cancelled")},
        "possible_overlap_mails": sorted(overlaps),
        "scenarios": sc, "effects": eff,
        "short_listings": {"A": short_listings(obs["A"]), "U": short_listings(obs["U"])},
        "inclusion": inclusion(posts, sem, clean, attr, pa, models),
        "linkability": linkability(conn, region, posts, sem, clean, attr, houses),
        "bounds": bounds(posts, sem, attr, pa["population"]),
        "dependence": {"A": dependence(obs["A"]), "U": dependence(obs["U"])},
        "not_evaluable": {
            "model_output": "the chances shown at posting were not recorded for these posts;"
                            " rebuilding them from statistics computed afterwards is not"
                            " allowed, so the fitted offsets of other scenarios are not"
                            " reported",
            "brier_ece": "no recorded forecast per own case (journal absent in this backup;"
                         " 'promised' uses replayed chances)",
            "promised_vs_achieved": "only the achieved side changes with the sample; the"
                                    " promised side needs the model (stored D0 values kept)"},
        "parameters": parameters()}
    result["main_analysis_sha256"] = ts.sha(json.dumps(result, sort_keys=True, default=str))
    return result


def _jsonable(x):
    return json.loads(json.dumps(x, default=str))


class SelectionBiasError(Exception):
    pass


def run(folder: Path, stamp: str, work: Path, out: Path) -> dict:
    folder, work, out = Path(folder), Path(work), Path(out)
    for x in (work, out):
        if ci._overlap(folder, x):
            raise SelectionBiasError(f"{x} may not overlap the backup folder")
    if out.exists() and any(out.iterdir()):
        raise SelectionBiasError(f"{out} is not empty: never written over")
    files = ci.source_files(folder, stamp)
    work.mkdir(parents=True, exist_ok=True)
    started = int(time.time())
    before, result = ts._on_copy(folder, stamp, work, "selectionbias", files,
                                 lambda c: compute(c, REGION))
    if before != result["inputs_hash"]:
        raise SelectionBiasError("the copy changed while it was read")
    result["input_identity"] = {"inputs_hash": before,
                                "files": {k: {"name": v["name"], "sha256": v["sha256"],
                                              "bytes": v["bytes"]}
                                          for k, v in sorted(files.items())}}
    result["report_sha256"] = ts.report_sha256(result)
    result["run"] = {"backup": stamp, "code": ci.code_hash(), "started_at": started,
                     "finished_at": int(time.time()),
                     "volatile": "run metadata: not part of any deterministic hash"}
    out.mkdir(parents=True, exist_ok=True)
    (out / "selectionbias.json").write_text(json.dumps(result, indent=1, sort_keys=True,
                                                       default=str), encoding="utf-8")
    return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m auction_forever.selectionbias")
    ap.add_argument("backups")
    ap.add_argument("stamp")
    ap.add_argument("work")
    ap.add_argument("out")
    a = ap.parse_args(argv)
    try:
        res = run(Path(a.backups), a.stamp, Path(a.work), Path(a.out))
    except (SelectionBiasError, ts.TruthSetError, ci.ImpactError) as exc:
        print(json.dumps({"refused": str(exc)}))
        return 2
    print(json.dumps({"fidelity": res["production"]["fidelity"],
                      "main_analysis_sha256": res["main_analysis_sha256"],
                      "report_sha256": res["report_sha256"]}, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
