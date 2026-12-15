"""PR 10D (Phase 0): own-calibration selection bias, an offline diagnosis.

docs/audit/23_PR10D_SELECTION_BIAS.md, methodology section 36. Audit items
A3-06 (sold-only API cases) and A3-37 (cancellations counted as failures).

Question: do the own results that calibrate the sale chances represent the
events the chances predict? Nothing in the app changes: no consumer is
moved, no statistic or price is written, no model is fitted or recalibrated.
The module reads a throwaway copy of a backup (PR 10C `truthset._on_copy`)
and reports:

* the production calibration inventory, reproduced as production runs it:
  the item filter applied BEFORE pairing (`cases(keys=set(models))`, review
  P0-65), on the evidence available at the run time (posts and mails
  imported later are removed inside a savepoint that is always rolled back,
  P0-66), with current-consumer fidelity kept apart from the match with the
  aggregates the historical run stored (totals only: equal totals never
  prove the same observations), unique observation ids (an API case is its
  house, auction AND mail), the model set labelled as reconstructed;
* one common eligible population (market, window, evidence available at the
  cutoff, no unresolved import collision or decision conflict, missing
  inputs never clean) shared by both pairings, with every excluded post and
  its reason;
* the predicted event (P0-67): the model's raw chance is the share of past
  H-hour windows in which the WHOLE stack would have sold while listed for
  H hours. Three targets are kept apart: A, a sale within h under the
  listing actually chosen (an expiry before h is a failure); B, a sale
  within h for listings exposed at least h (the model's own event); C, the
  production rule (Case.outcome: a shorter listing enters only when it
  sold). Any unit, the full stack and the fraction sold are separate;
  cancellations follow the estimand; sale timing (mail time is an upper
  bound) and the maturity margin get sensitivities;
* a factorial of selection scenarios (pairing A or U, API cases all /
  without possible overlaps / none, maturity off or on, target C / B / A),
  one-factor and leave-one-out differences with paired cluster bootstrap
  intervals by base item and by variant (valid draws and coverage recorded,
  'not evaluable' when they fall short), and the Shapley split, only when
  every ordered path is complete;
* inclusion conditional on the outcome, API linkability by stratum, the lag
  of the sale mail behind the API disappearance, bounds with conflicted or
  unidentifiable outcomes unknown, dependence by item and by variant.

Every figure is descriptive and exploratory on one historical backup;
intervals are nominal. Model outputs (Brier, ECE, fitted offsets of other
scenarios) are not evaluable: the chances shown at posting were not
recorded, and rebuilding them from statistics computed afterwards is not
allowed. A descriptive change of a rate is never a predictive improvement.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
from collections import defaultdict
from contextlib import contextmanager
from dataclasses import astuple, dataclass, field
from itertools import permutations
from pathlib import Path

from . import correctionimpact as ci
from . import outcomes as oc
from . import ownresults as orr
from . import truthset as ts
from . import validationbaseline as vb

SELECTIONBIAS_VERSION = 2
REGION = "eu"
HORIZONS = (2, 8, 24)
MAIL_LAG_H = 8.0        # planning margin: a sale within h has mailed by h + this (PR 9 D-1)
MATURITY_MARGINS = (0.0, 2.0, 4.0, 8.0, 12.0)    # sensitivity of that margin (P0-67)
SALE_SHIFTS = (0.0, 1.0, 2.0, 4.0)   # the sale took place this long before its mail
EDGE_H = 0.25           # the quarter hour ownresults.Case.outcome allows around h
BOOTSTRAP = 1000
SEED = 20261215
MIN_COVERAGE = 0.95     # fewer valid bootstrap draws than this share: not evaluable
TTS_BUCKETS = ((0.0, 1.0), (1.0, 2.0), (2.0, 8.0), (8.0, 24.0), (24.0, 1e9))
TARGETS = ("C", "B", "A")
TARGET_TEXT = {
    "C": "production rule (ownresults.Case.outcome): sold within h = 1; sold later or listed"
         " at least h unsold = 0; a listing shorter than h counts only when it sold",
    "B": "the model's event: sale within h among listings exposed at least h hours (shorter"
         " listings left out whatever the outcome)",
    "A": "sale within h under the listing actually chosen: an expiry before h is a failure"}
UNITS = ("full", "any", "fraction")
FACTORS = ("api", "pairing", "maturity", "target")   # Shapley players, D0 -> full set
STEP = {"api": ("all", "none"), "pairing": ("A", "U"), "maturity": ("off", "on"),
        "target": ("C", "B")}
API_LEVELS = ("all", "without_possible_overlaps", "none")
EXCLUSIONS = ("other_market", "outside_window", "posted_after_cutoff",
              "evidence_after_cutoff", "import_time_unknown", "no_evidence_row",
              "journal_conflict", "import_collision", "mail_import_time_unknown")
TIMING_LAGS = (1.0, 2.0, 4.0, 8.0)   # a sale may precede its mail by up to this (sensitivity)
CONFLICTS = ("journal_conflict", "import_collision")


# -- observations ----------------------------------------------------------------------------
@dataclass
class Obs:
    """One calibration observation (a post or an API case): its evidence,
    not an outcome; outcome() derives the outcome per target, horizon and
    unit rule. sales: [(hours after posting of the sale mail, units)]."""
    uid: str
    source: str                 # post / api
    item: int                   # base item (cluster)
    variant: tuple              # (item, suffix)
    posted_at: int
    weight: float
    quantity: int
    listing: int | None         # listing hours (None: not known)
    sales: list = field(default_factory=list)
    end_h: float | None = None  # the latest return (expiry or cancellation) mail
    cancel_h: float | None = None
    complete: bool = True       # every unit resolved by the evidence
    segment: str = "other"
    duration: str = "unknown"
    liquidity: str = "not_in_statistics"
    price_mode: str = "none"
    model: int = 1
    mail: str = ""              # API cases: their sale mail
    available_at: int = 0       # when its evidence was imported (0: not known)
    excluded: str | None = None  # common population: None, else the reason
    ambiguous: bool = False     # identity of the evidence ambiguous (never an outcome)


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


def _window(t: float, shift: float, lag: float | None, cap: int | None) -> tuple:
    """What the evidence says about when one sale took place, as an interval
    (earliest, latest) in hours after posting (review P0-67b). Its mail came
    at t: the sale took place at or before t (moved `shift` hours earlier
    for the sensitivity) and, when the listing is known (cap), no later than
    the end of that listing: a sale mailed after the listing ended still
    happened during it. lag None: the mail-time convention (the latest
    possible time, labelled as such); lag L: the sale may have taken place
    up to L hours before its mail, and the interval says so. No exact
    timestamp is made up."""
    hi = max(0.0, t - shift)
    if cap is not None:
        hi = min(hi, float(cap))
    lo = hi if lag is None else max(0.0, min(hi, t - shift - lag))
    return lo, hi


def _met_at(o: Obs, unit: str, shift: float = 0.0, lag: float | None = None,
            cap: int | None = None) -> tuple | None:
    """When the unit rule was met, as (earliest, latest): the first sale
    (any) or the sale of the last unit (full); None when it was not met."""
    ws = [_window(t, shift, lag, cap) for t, _u in o.sales]
    if not ws:
        return None
    if unit == "any":
        return min(w[0] for w in ws), min(w[1] for w in ws)
    if sum(u for _t, u in o.sales) < o.quantity:
        return None
    return max(w[0] for w in ws), max(w[1] for w in ws)


def outcome(o: Obs, target: str, h: int, unit: str = "full", shift: float = 0.0,
            lag: float | None = None) -> float | None:
    """The outcome of one observation for an estimand (reviews P0-67 and
    P0-67b): target C / B / A (TARGET_TEXT), unit full / any / fraction.
    None = not defined: censored, left out by the target, unresolved,
    ambiguous identity, or (lag given) a sale whose time relative to the
    horizon the evidence cannot establish.

    * C is production's rule on the mail time, unchanged (the comparator).
    * B and A read a sale as happening during its listing (never after the
      contracted duration, whenever the mail came). B needs a contracted
      listing of at least h; A uses the effective horizon min(h, listing):
      an expiry before h is a failure of the policy.
    * A cancellation before the effective horizon is censored under A and
      B; under C it is what production does (an end like an expiry).
    * An ambiguous identity is never an outcome, whatever positive evidence
      it has; an incomplete but unambiguous post can still establish a sale
      ('any', or 'full' once every unit sold)."""
    if unit == "fraction" and target == "C":
        raise ValueError("the production rule has no fraction")
    if o.ambiguous:
        return None
    if target == "C":
        met = _met_at(o, unit, shift)
        if met is None and not o.complete:
            return None
        return case_outcome(met[1] if met else None, o.end_h, h)
    exposure = o.listing
    if target == "B" and (exposure is None or exposure < h - EDGE_H):
        return None
    eff = float(h) if target == "B" or exposure is None else float(min(h, exposure))
    full = _met_at(o, "full" if unit == "fraction" else unit, shift, lag, exposure)
    if full is not None and full[1] <= eff + EDGE_H:
        return 1.0
    if full is not None and full[0] <= eff + EDGE_H:
        return None          # the sale may or may not fall inside the horizon
    if o.cancel_h is not None and o.cancel_h < eff - EDGE_H:
        return None
    if not o.complete:
        return None
    if unit == "fraction":
        sold = 0
        for t, u in o.sales:
            lo, hi = _window(t, shift, lag, exposure)
            if hi <= eff + EDGE_H:
                sold += u
            elif lo <= eff + EDGE_H:
                return None
        return round(sold / o.quantity, 6) if o.quantity else None
    return 0.0


def mature_for(posted_at: int, h: int, cutoff: int, margin: float = MAIL_LAG_H) -> bool:
    """Outcome-independent maturity of the event 'sold within h hours': a
    sale inside h would have mailed by h + margin (a planning assumption,
    MATURITY_MARGINS gives its sensitivity). A positive known earlier is NOT
    counted mature earlier, or fast sales would be selected."""
    return cutoff >= posted_at + int((h + margin) * 3600)


def semantics(post: oc.Post, links: list, mail_of: dict) -> dict:
    """The evidence of one post under the unified engine, every definition
    kept apart. links: [(mail key, units)] of the post."""
    q = post.quantity
    sales, back_t, cancel_t = [], [], []
    sold = back = cancelled = 0
    for mk, u in links:
        m = mail_of[mk]
        hrs = max(0.0, (m.received_at - post.posted_at) / 3600)
        if m.outcome == "sold":
            sold += u
            sales.append((hrs, u))
        elif m.outcome == "cancelled":
            cancelled += u
            cancel_t.append(hrs)
        else:
            back += u
            back_t.append(hrs)
    complete = sold + back + cancelled == q
    return {"sales": sales, "end_h": max(back_t + cancel_t) if back_t or cancel_t else None,
            "cancel_h": min(cancel_t) if cancel_t else None, "complete": complete,
            "any_units_sold": int(sold > 0), "all_units_sold": int(sold == q),
            "fraction_sold": round(sold / q, 4) if q else None,
            "complete_non_sale": int(complete and sold == 0 and cancelled == 0),
            "partial_sale": int(complete and 0 < sold < q),
            "cancellation": int(cancelled > 0), "unresolved": int(not complete),
            "first_sale_h": min(t for t, _u in sales) if sales else None}


# -- the evidence available at a cutoff (review P0-66) ---------------------------------------
@contextmanager
def at_vintage(conn, region: str, cutoff: int):
    """The posts and mails as they were available at `cutoff`: rows imported
    or happening after it are removed inside a savepoint that is ALWAYS
    rolled back (the copy is unchanged afterwards). Rows without an import
    time are kept and counted (their availability is unknown). Other
    tables (auction history, collisions, journal) keep the backup's final
    state: no full database versioning."""
    def n(sql: str) -> int:
        return int(conn.execute(sql, (region, cutoff)).fetchone()[0] or 0)
    counts = {
        "posts_imported_after": n("SELECT COUNT(*) FROM my_posts WHERE region=? AND"
                                  " imported_at > ?"),
        "posts_posted_after": n("SELECT COUNT(*) FROM my_posts WHERE region=? AND"
                                " posted_at > ?"),
        "mails_imported_after": n("SELECT COUNT(*) FROM my_auction_results WHERE region=?"
                                  " AND imported_at > ?"),
        "mails_received_after": n("SELECT COUNT(*) FROM my_auction_results WHERE region=?"
                                  " AND received_at > ?"),
        "posts_without_import_time": n("SELECT COUNT(*) FROM my_posts WHERE region=? AND"
                                       " imported_at IS NULL AND ? IS NOT NULL"),
        "mails_without_import_time": n("SELECT COUNT(*) FROM my_auction_results WHERE"
                                       " region=? AND imported_at IS NULL AND ? IS NOT NULL")}
    conn.execute("SAVEPOINT vintage")
    try:
        conn.execute("DELETE FROM my_posts WHERE region=? AND (imported_at > ? OR posted_at > ?)",
                     (region, cutoff, cutoff))
        conn.execute("DELETE FROM my_auction_results WHERE region=? AND (imported_at > ? OR"
                     " received_at > ?)", (region, cutoff, cutoff))
        yield counts
    finally:
        conn.execute("ROLLBACK TO vintage")
        conn.execute("RELEASE vintage")


# -- production inventory --------------------------------------------------------------------
def production_run(conn, region: str, scope: str) -> dict:
    """What the production statistics run stored in the backup: its time
    (kpi_own_offsets), the RECONSTRUCTED items with a model (analysis'
    active rule on the stored item_kpis: p50 and enough sold units; the set
    the run used is not stored), and its own-case aggregates (kpi_recal own
    cases per horizon, the market offset's weighted cases and sales, A/B
    arms, promised, fill table)."""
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
            "model_set": "reconstructed: item_kpis rows with p50 > 0 and sold_units >="
                         f" {analysis.MIN_ENGINE_UNITS} (analysis' active items) as stored;"
                         " the set the run used is not stored",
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


def case_uids(pa: dict) -> list[str]:
    """A unique id per production case: the post key, or the API auction
    with its sale mail (house, auction AND mail: review P0-65)."""
    api_mail = iter(a["mail"] for a in pa["api_cases"])
    return [f"{k}|{next(api_mail)}" if k.startswith("api:") else k for k in pa["case_keys"]]


def ess(weights: list[float]) -> float:
    """Kish effective sample size (sum w)^2 / sum w^2."""
    s2 = sum(w * w for w in weights)
    return round(sum(weights) ** 2 / s2, 2) if s2 else 0.0


def consumers(pa: dict, pa_all: dict, began: int | None) -> dict:
    """The populations each production consumer takes (code references in
    report 23 §2). pa: cases(keys=set(models)) as the calibration, promised
    and A/B call it (the filter before pairing); pa_all: cases() without
    keys, as the rules A/B and the fill table call it."""
    from . import rulesab
    cal = list(zip(pa["uids"], pa["cases"]))
    per_h = {}
    for h in HORIZONS:
        obs = [(c.weight, y) for _k, c in cal if (y := c.outcome(h)) is not None]
        per_h[h] = {"observations": len(obs), "weighted": round(sum(w for w, _ in obs), 4),
                    "weighted_sold": round(sum(w * y for w, y in obs), 4),
                    "sold": int(sum(y for _w, y in obs)), "ess_kish": ess([w for w, _ in obs]),
                    "api": sum(1 for _k, c in cal if c.source == "api"
                               and c.outcome(h) is not None)}
    ab = [c for _k, c in cal if (c.sold_after if c.sold_after is not None
                                 else (c.ended_after or c.listing))]
    rab = [c for c in pa_all["cases"] if began is not None and began <= c.posted_at
           < began + rulesab.DAYS * 86400 and (c.sold_after is not None
                                                or c.ended_after is not None)]
    cases = pa["cases"]
    return {
        "cases": {"total": len(cases), "posts": sum(1 for c in cases if c.source == "post"),
                  "api": sum(1 for c in cases if c.source == "api"),
                  "unkeyed_total": len(pa_all["cases"]),
                  "weights": {"sum": round(sum(c.weight for c in cases), 4),
                              "min": round(min((c.weight for c in cases), default=0), 4),
                              "max": round(max((c.weight for c in cases), default=0), 4),
                              "ess_kish": ess([c.weight for c in cases])}},
        "calibration": {"code": "ownresults.correct: cases(conn, region, houses, now,"
                                " set(models)) -> pair_cases skips posts of items without a"
                                " model BEFORE pairing; raw_chances per horizon with a"
                                " defined outcome; weight OWN_WEIGHT x decay",
                        "per_horizon": per_h},
        "promised": {"code": "ownresults.write_promised: the calibration's stamps (same"
                             " population, unweighted share sold)",
                     "per_horizon": {h: {"cases": v["observations"], "sold": v["sold"],
                                         "achieved": round(v["sold"] / v["observations"], 4)
                                         if v["observations"] else None}
                                     for h, v in per_h.items()}},
        "ab_arms": {"code": "backtest.ab_rows on the calibration's cases with a positive time"
                            " (sold, ended or listing hours); sold = sold_after set: an API"
                            " case is always a sale, a cancellation always a failure (A3-37)",
                    "cases": len(ab), "sold": sum(1 for c in ab if c.sold_after is not None),
                    "api": sum(1 for c in ab if c.source == "api")},
        "rules_ab": {"code": "rulesab.rows: cases() WITHOUT keys posted inside the test window"
                             " with an end; sold = sold_after set (cancellation = failure)",
                     "began": began, "cases": len(rab),
                     "api": sum(1 for c in rab if c.source == "api")},
        "fill_table": {"code": "filltable.own_offset: cases() WITHOUT keys; no suffix, not"
                               " gear, outcome(8) defined, market book with daily demand > 0;"
                               " its own (daily) run time",
                       "note": "population-count fidelity in fidelity.fill_table"}}


def pre_vs_post_filter(pa: dict, pa_all: dict, models: set) -> dict:
    """Review P0-65: the item filter before pairing (production) against the
    same filter after an unfiltered pairing. A post of an item without a
    model takes no mail in production, so a competing post can take it."""
    pre = dict(zip(pa["uids"], pa["cases"]))
    post_f = {u: c for u, c in zip(pa_all["uids"], pa_all["cases"])
              if (c.item_id, c.suffix) in models}
    other_mail = sorted(k for k, v in pa["post_cases"].items()
                        if k in pa_all["post_cases"] and pa_all["post_cases"][k] != v)
    return {"filter_before_pairing": len(pre), "filter_after_pairing": len(post_f),
            "only_before": sorted(set(pre) - set(post_f)),
            "only_after": sorted(set(post_f) - set(pre)),
            "same_post_other_mail": other_mail,
            "identical": set(pre) == set(post_f) and not other_mail}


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


def explain_by_one_removal(pa: dict, stored: dict) -> list:
    """When the reproduction differs from the stored aggregates: the single
    cases whose removal makes every stored figure (observations per horizon,
    weighted cases and sales) match exactly. Evidence of what the run did
    not count, not of why; equal totals do not prove equal observations."""
    off = stored.get("market_offset")
    if not off:
        return []
    want = ({h: stored["own_cases_per_horizon"].get(h) for h in HORIZONS},
            round(off["weighted_cases"], 4), round(off["weighted_sold"], 4))
    full = _totals(pa["cases"])
    out = []
    for k, c in zip(pa["uids"], pa["cases"]):
        one = _totals([c])
        got = ({h: full[0][h] - one[0][h] for h in HORIZONS}, round(full[1] - one[1], 4),
               round(full[2] - one[2], 4))
        if got[0] == want[0] and abs(got[1] - want[1]) < 1e-3 and abs(got[2] - want[2]) < 1e-3:
            out.append({"case": k, "source": c.source, "item": [c.item_id, c.suffix],
                        "posted_or_first_seen": c.posted_at, "weight": round(c.weight, 4)})
    return out


def fill_population(conn, region: str, scope: str, houses, now: int) -> dict:
    """filltable.own_offset's population at its own run time, counts only
    (population-count fidelity: the fill offset itself needs the books and
    statistics of that day): cases() without keys on the evidence imported
    by then, no suffix, an item in the market's statistics without a gear
    rate, an 8 h outcome and daily demand > 0. The statistics read are the
    stored ones (a later run: a proxy)."""
    from . import filltable as ft
    kpis = {(i, s or ""): g for i, s, g in conn.execute(
        "SELECT item_id, suffix, gear_rate FROM item_kpis WHERE region=? AND scope=?",
        (region, scope))}
    with at_vintage(conn, region, now) as later:
        cases = orr.cases(conn, region, houses, now)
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
    return {"cases": n, "sold": sold, "now": now, "kind": "population-count fidelity",
            "api": sum(1 for c in cases if c.source == "api"),
            "left_out_by_vintage": later}


# -- the common eligible population (review P0-66) -------------------------------------------
def population(posts: list, pa_all: dict, cutoff: int, row_of: dict,
               mail_unknown: set | frozenset = frozenset()) -> dict:
    """post key -> None (in the common eligible population) or the first
    reason it is out (EXCLUSIONS order). The same population for both
    pairings; missing inputs are never clean. mail_unknown: posts whose
    unified evidence includes a mail without an import time (review
    P0-66b: availability unknown, never clean)."""
    out = {}
    for p in posts:
        r = row_of.get(p.key)
        if p.posted_at < pa_all["since"]:
            why = "outside_window"
        elif p.key not in pa_all["population"]:
            why = "other_market"
        elif p.posted_at > cutoff:
            why = "posted_after_cutoff"
        elif p.imported_at is None:
            why = "import_time_unknown"
        elif p.imported_at > cutoff:
            why = "evidence_after_cutoff"
        elif r is None:
            why = "no_evidence_row"
        elif r.get("journal_conflict"):
            why = "journal_conflict"
        elif r.get("import_collision") == 1:
            why = "import_collision"
        elif p.key in mail_unknown:
            why = "mail_import_time_unknown"
        else:
            why = None
        out[p.key] = why
    return out


# -- building observations -------------------------------------------------------------------
def _attrs(conn, region: str, market: str, posts: list, prow: list) -> tuple:
    """Per post key: (segment, duration, liquidity, price mode); and a
    function giving an API case (no post of its own) its item's attributes."""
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
    return post_attr, item_attr


def obs_a(pa: dict, models: set, attr: dict, item_attr, pop: dict, imported: dict,
          mail_avail: dict) -> list[Obs]:
    """Pairing A: the production cases themselves (ownresults.Case): one
    mail per post, a sale counts the whole stack."""
    out = []
    api_mail = {u: a["mail"] for u, a in zip([u for u in pa["uids"] if u.startswith("api:")],
                                             pa["api_cases"])}
    for uid, k, c in zip(pa["uids"], pa["case_keys"], pa["cases"]):
        api = c.source == "api"
        seg, dur, liq, mode = item_attr(c.item_id, c.suffix) if api else attr.get(
            k, ("other", str(c.listing), "not_in_statistics", "none"))
        cancelled = not api and pa["post_cases"][k][1] == "cancelled"
        mail = api_mail.get(uid, "")
        out.append(Obs(uid, "api" if api else "post", c.item_id, (c.item_id, c.suffix),
                       c.posted_at, c.weight, c.quantity, c.listing,
                       [(c.sold_after, c.quantity)] if c.sold_after is not None else [],
                       c.ended_after, c.ended_after if cancelled else None, True, seg, dur,
                       liq, mode, int((c.item_id, c.suffix) in models), mail,
                       (mail_avail.get(mail) or 0) if api else imported.get(k, 0),
                       (None if mail_avail.get(mail) else "mail_import_time_unknown") if api
                       else _a_reason(pop.get(k, "no_evidence_row"),
                                      mail_avail.get(pa["post_cases"][k][0]))))
    return out


def _a_reason(why: str | None, mail_imported: int | None) -> str | None:
    """A post case of pairing A whose own mail has no import time: its
    evidence availability is unknown, so it is out of the clean scenarios
    (the legacy reproduction keeps it: common=False)."""
    return why if why is not None or mail_imported else "mail_import_time_unknown"


def obs_u(posts: list, sem: dict, amb: dict, pa: dict, models: set, attr: dict, item_attr,
          now: int, pop: dict, u_given: set, mail_avail: dict) -> list[Obs]:
    """Pairing U: every post of the window the unified engine resolves
    (ambiguous or incomplete: complete=False), with the production weight
    rule; plus the production API cases whose mail the engine gives to no
    post (none is moved or merged). The common population travels as
    Obs.excluded."""
    out = []
    for p in posts:
        s = sem[p.key]
        if p.key not in pop:
            continue
        seg, dur, liq, mode = attr[p.key]
        out.append(Obs(p.key, "post", p.item_id, (p.item_id, p.suffix or ""), p.posted_at,
                       orr._weight(p.posted_at, now), p.quantity, p.duration_h,
                       list(s["sales"]), s["end_h"], s["cancel_h"], bool(s["complete"]),
                       seg, dur, liq, mode, int((p.item_id, p.suffix or "") in models), "",
                       p.imported_at or 0, pop[p.key], bool(amb.get(p.key))))
    api_uids = [u for u in pa["uids"] if u.startswith("api:")]
    api_cases = [c for c in pa["cases"] if c.source == "api"]
    for uid, a, c in zip(api_uids, pa["api_cases"], api_cases):
        if a["mail"] in u_given:
            continue
        seg, dur, liq, mode = item_attr(c.item_id, c.suffix)
        out.append(Obs(uid, "api", c.item_id, (c.item_id, c.suffix), c.posted_at, c.weight,
                       c.quantity, None, [(c.sold_after, c.quantity)], None, None, True, seg,
                       dur, liq, mode, int((c.item_id, c.suffix) in models), a["mail"],
                       mail_avail.get(a["mail"]) or 0,
                       None if mail_avail.get(a["mail"]) else "mail_import_time_unknown"))
    return out


# -- scenarios -------------------------------------------------------------------------------
def scenario_name(api: str, pairing: str, maturity: str, target: str = "C") -> str:
    return f"pairing={pairing}|api={api}|maturity={maturity}|target={target}"


LABELS = {scenario_name("all", "A", "off"): "D0 production rule",
          scenario_name("none", "A", "off"): "D1 without sold-only API cases",
          scenario_name("without_possible_overlaps", "A", "off"):
          "D2 without the possible overlaps (sensitivity)",
          scenario_name("all", "U", "off"): "D3 unified reconciliation",
          scenario_name("all", "A", "on"): "D4 maturity per event",
          scenario_name("all", "A", "off", "B"): "D4b target B (exposure >= h)",
          scenario_name("all", "A", "off", "A"): "D4c target A (actual listing)",
          scenario_name("none", "U", "on", "B"): "full: D1 + D3 + D4 + target B"}
PRINCIPAL = tuple(LABELS)


def select(obs: list[Obs], h: int, target: str = "C", api: str = "all",
           maturity: str = "off", overlaps: frozenset | set = frozenset(), cutoff: int = 0,
           margin: float = MAIL_LAG_H, unit: str = "full", shift: float = 0.0,
           common: bool = True, lag: float | None = None) -> list[tuple]:
    """The (observation, outcome) pairs of one scenario at horizon h, for
    the calibration consumer (items with a model). common: only the common
    eligible population (False: production as it ran)."""
    out = []
    for o in obs:
        if not o.model or (common and o.excluded is not None):
            continue
        if o.source == "api" and (api == "none" or (api == "without_possible_overlaps"
                                                    and o.mail in overlaps)):
            continue
        if maturity == "on" and not mature_for(o.posted_at, h, cutoff, margin):
            continue
        y = outcome(o, target, h, unit, shift, lag)
        if y is not None:
            out.append((o, y))
    return out


def timing_uncertainty(obs: list[Obs]) -> dict:
    """Review P0-67b: a sale may have taken place up to L hours before its
    mail (and never after its listing ended). Per target A / B, unit and
    horizon: how many outcomes the evidence establishes, how many it cannot
    place relative to the horizon, the rate among the established ones and
    bounds with the undetermined ones counted as non-sales then as sales.
    L is a sensitivity, not a measured maximum delay."""
    out: dict = {}
    for target in ("B", "A"):
        for unit in ("full", "any"):
            for lag in TIMING_LAGS:
                per = {}
                for h in HORIZONS:
                    known = select(obs, h, target, unit=unit, lag=lag)
                    conv = {o.uid for o, _y in select(obs, h, target, unit=unit)}
                    undecided = len(conv) - len(known)
                    kn = {x.uid for x, _y in known}
                    w_und = sum(o.weight for o in obs if o.uid in conv and o.uid not in kn)
                    wk = sum(o.weight for o, _y in known)
                    ws = sum(o.weight * y for o, y in known)
                    tot = wk + w_und
                    per[h] = {"established": len(known), "undetermined": undecided,
                              "rate_established": _r4(ws / wk) if wk else None,
                              "lower": _r4(ws / tot) if tot else None,
                              "upper": _r4((ws + w_und) / tot) if tot else None}
                out[f"{target}|{unit}|lag<={lag:g}h"] = per
    return out


def _rate(sel: list[tuple], weighted: bool = True) -> float | None:
    if weighted:
        w = sum(o.weight for o, _y in sel)
        return sum(o.weight * y for o, y in sel) / w if w else None
    return sum(y for _o, y in sel) / len(sel) if sel else None


def _r4(x: float | None) -> float | None:
    return round(x, 4) if x is not None else None


def _median(xs: list) -> float | None:
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    n = len(xs)
    return round(xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2, 3)


def _quantiles(xs: list) -> dict:
    xs = sorted(xs)
    if not xs:
        return {"n": 0}
    q = lambda p: round(xs[min(len(xs) - 1, int(p * len(xs)))], 3)  # noqa: E731
    return {"n": len(xs), "min": round(xs[0], 3), "p10": q(0.1), "p25": q(0.25),
            "median": _median(xs), "p75": q(0.75), "p90": q(0.9), "max": round(xs[-1], 3)}


def _count(rows: list, f: str) -> dict:
    out: dict = defaultdict(int)
    for r in rows:
        out[str(getattr(r, f))] += 1
    return dict(sorted(out.items()))


def describe(sel: list[tuple]) -> dict:
    """Population, outcomes, weights and composition of one selection."""
    pos = sum(1 for _o, y in sel if y == 1)
    by_item: dict = defaultdict(list)
    by_var: dict = defaultdict(list)
    for o, y in sel:
        by_item[o.item].append(int(y))
        by_var[o.variant].append(int(y))
    rho = vb.icc(by_item)
    d = vb.deff([len(v) for v in by_item.values()], rho)
    obs = [o for o, _y in sel]
    return {"n": len(sel), "positive": pos, "negative": len(sel) - pos,
            "weighted_sell_rate": _r4(_rate(sel)),
            "unweighted_sell_rate": _r4(_rate(sel, False)),
            "wilson_nominal": vb.wilson(pos, len(sel)),
            "weight_sum": round(sum(o.weight for o in obs), 4),
            "ess_kish": ess([o.weight for o in obs]), "items": len(by_item),
            "variants": len(by_var), "icc_item": _r4(rho), "design_effect_item": round(d, 3),
            "ess_items": round(len(sel) / d, 1) if d else None,
            "ids_sha256": ts.sha("\n".join(sorted(o.uid for o in obs))),
            "composition": {f: _count(obs, f) for f in
                            ("segment", "duration", "liquidity", "price_mode", "source")},
            "rate_by": {f: {k: {"n": len(g), "weighted_sell_rate": _r4(_rate(g))}
                            for k in sorted({str(getattr(o, f)) for o in obs})
                            for g in [[(o, y) for o, y in sel if str(getattr(o, f)) == k]]}
                        for f in ("segment", "duration")}}


def scenarios(obs: dict, overlaps: set, cutoff: int) -> dict:
    """The full factorial (pairing x API cases x maturity x target) at every
    horizon, on the common eligible population."""
    out = {}
    for pairing in ("A", "U"):
        for api in API_LEVELS:
            for mat in ("off", "on"):
                for target in TARGETS:
                    name = scenario_name(api, pairing, mat, target)
                    out[name] = {"label": LABELS.get(name, ""), "per_horizon": {
                        h: describe(select(obs[pairing], h, target, api, mat, overlaps,
                                           cutoff)) for h in HORIZONS}}
    return out


def principal(obs: dict, overlaps: set, cutoff: int, common: bool) -> dict:
    """The principal scenarios' rates (D0 .. full) per horizon."""
    out = {}
    for name in PRINCIPAL:
        lv = dict(zip(("pairing", "api", "maturity", "target"),
                      (x.split("=")[1] for x in name.split("|"))))
        per = {}
        for h in HORIZONS:
            sel = select(obs[lv["pairing"]], h, lv["target"], lv["api"], lv["maturity"],
                         overlaps, cutoff, common=common)
            per[h] = {"n": len(sel), "positive": sum(1 for _o, y in sel if y == 1),
                      "weighted_sell_rate": _r4(_rate(sel)),
                      "unweighted_sell_rate": _r4(_rate(sel, False))}
        out[LABELS[name]] = per
    return out


# -- uncertainty (review P1-68) --------------------------------------------------------------
def boot_diff(a: list[tuple], b: list[tuple], by: str = "item", draws: int = BOOTSTRAP,
              seed: int = SEED) -> dict:
    """Weighted rate difference b - a with a paired cluster bootstrap (the
    same clusters drawn for both selections), clusters = base item or
    variant. The valid draws (both rates defined) and their coverage are
    recorded; fewer clusters than vb.MIN_CLUSTERS or a coverage under
    MIN_COVERAGE: not evaluable. Nominal and exploratory either way: the
    time dependence between listings is not modelled."""
    key = (lambda o: o.item) if by == "item" else (lambda o: o.variant)
    clusters = sorted({key(o) for o, _y in a} | {key(o) for o, _y in b}, key=str)
    ga: dict = defaultdict(list)
    gb: dict = defaultdict(list)
    for o, y in a:
        ga[key(o)].append((o, y))
    for o, y in b:
        gb[key(o)].append((o, y))
    ra, rb = _rate(a), _rate(b)
    point = None if ra is None or rb is None else round(rb - ra, 4)
    base = {"difference": point, "clusters": len(clusters), "cluster": by,
            "n": [len(a), len(b)]}
    if point is None:
        return {**base, "interval": None, "status": "not_evaluable: a rate is undefined"}
    if len(clusters) < vb.MIN_CLUSTERS:
        return {**base, "interval": None,
                "status": f"not_evaluable: fewer than {vb.MIN_CLUSTERS} clusters"}
    rng = random.Random(seed)
    diffs = []
    for _ in range(draws):
        pick = [clusters[rng.randrange(len(clusters))] for _ in clusters]
        x = _rate([p for c in pick for p in ga.get(c, ())])
        y = _rate([p for c in pick for p in gb.get(c, ())])
        if x is not None and y is not None:
            diffs.append(y - x)
    diffs.sort()
    n = len(diffs)
    cov = n / draws
    out = {**base, "draws": draws, "valid_draws": n, "coverage": round(cov, 4), "seed": seed}
    if cov < MIN_COVERAGE or n < 40:
        return {**out, "interval": None,
                "status": f"not_evaluable: valid draws {n}/{draws} below {MIN_COVERAGE:.0%}"}
    return {**out, "interval": [round(diffs[int(0.025 * n)], 4),
                                round(diffs[int(0.975 * n) - 1], 4)],
            "status": "nominal_exploratory"}


def _levels(levels: dict) -> tuple:
    return levels["pairing"], levels["api"], levels["maturity"], levels["target"]


def _sel(obs: dict, overlaps: set, levels: dict, h: int, cutoff: int,
         common: bool = True) -> list[tuple]:
    pairing, api, mat, target = _levels(levels)
    return select(obs[pairing], h, target, api, mat, overlaps, cutoff, common=common)


BASE = {"api": "all", "pairing": "A", "maturity": "off", "target": "C"}
FULL = {"api": "none", "pairing": "U", "maturity": "on", "target": "B"}


def shapley(obs: dict, overlaps: set, h: int, cutoff: int, common: bool = True) -> dict:
    """Order-averaged split of the D0 -> full change. Only when every step
    of every ordered path is defined; else 'not_evaluable' (an average over
    the complete paths alone would not add up to the change)."""
    paths: dict = {}
    for order in permutations(FACTORS):
        lv = dict(BASE)
        prev = _rate(_sel(obs, overlaps, lv, h, cutoff, common))
        path = []
        for f in order:
            lv[f] = STEP[f][1]
            cur = _rate(_sel(obs, overlaps, lv, h, cutoff, common))
            path.append((f, None if prev is None or cur is None else round(cur - prev, 6)))
            prev = cur
        paths["->".join(order)] = dict(path)
    incomplete = sorted(k for k, p in paths.items() if any(v is None for v in p.values()))
    if incomplete:
        return {"status": "not_evaluable: incomplete paths", "incomplete_paths": incomplete,
                "paths": paths}
    return {"status": "complete", "values": {f: round(sum(p[f] for p in paths.values())
                                                      / len(paths), 4) for f in FACTORS},
            "step_range_over_orders": {f: [min(p[f] for p in paths.values()),
                                           max(p[f] for p in paths.values())]
                                       for f in FACTORS},
            "paths": paths}


def effects(obs: dict, overlaps: set, cutoff: int, common: bool = True) -> dict:
    """One-factor differences from D0 (clusters by base item and by
    variant), leave-one-out differences from the full set, the overlap
    sensitivity, target A, and the Shapley split: an order-dependent
    cumulative step is never given to one correction alone."""
    out: dict = {}
    for h in HORIZONS:
        d0 = _sel(obs, overlaps, BASE, h, cutoff, common)
        one = {f: {by: boot_diff(d0, _sel(obs, overlaps, {**BASE, f: STEP[f][1]}, h, cutoff,
                                          common), by) for by in ("item", "variant")}
               for f in FACTORS}
        one["possible_overlaps_only"] = {by: boot_diff(d0, _sel(
            obs, overlaps, {**BASE, "api": "without_possible_overlaps"}, h, cutoff, common),
            by) for by in ("item", "variant")}
        one["target_A"] = {by: boot_diff(d0, _sel(obs, overlaps, {**BASE, "target": "A"}, h,
                                                  cutoff, common), by)
                           for by in ("item", "variant")}
        fs = _sel(obs, overlaps, FULL, h, cutoff, common)
        loo = {f: boot_diff(_sel(obs, overlaps, {**FULL, f: STEP[f][0]}, h, cutoff, common),
                            fs) for f in FACTORS}
        out[h] = {"one_factor_from_d0": one, "leave_one_out_from_full": loo,
                  "total_d0_to_full": {by: boot_diff(d0, fs, by) for by in ("item", "variant")},
                  "shapley": shapley(obs, overlaps, h, cutoff, common),
                  "directions": {f: _direction(one[f]["item"], loo[f]) for f in FACTORS}}
    return out


def effects_by_segment(obs: dict, overlaps: set, cutoff: int) -> dict:
    """Question 7: is the dominant mechanism dominant in each class? Point
    one-factor differences and the Shapley split per segment and horizon."""
    out: dict = {}
    for seg in ("commodity", "gear"):
        sub = {k: [o for o in v if o.segment == seg] for k, v in obs.items()}
        out[seg] = {}
        for h in HORIZONS:
            d0 = _rate(_sel(sub, overlaps, BASE, h, cutoff))
            ones = {f: _r4(None if d0 is None or (r := _rate(_sel(
                sub, overlaps, {**BASE, f: STEP[f][1]}, h, cutoff))) is None else r - d0)
                for f in FACTORS}
            sh = shapley(sub, overlaps, h, cutoff)
            out[seg][h] = {"d0_n": len(_sel(sub, overlaps, BASE, h, cutoff)),
                           "one_factor_point": ones,
                           "shapley": sh.get("values", sh["status"])}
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


# -- outcome semantics, censoring and timing (review P0-67) ----------------------------------
def outcome_classes(obs: list[Obs], h: int) -> dict:
    """Separate denominators (P1-68): each observation of the common
    population with a model in exactly one class at horizon h, and which
    classes each target counts."""
    cls: dict = defaultdict(int)
    for o in obs:
        if not o.model or o.excluded is not None:
            continue
        by_h = sum(u for t, u in o.sales if t <= h + EDGE_H)
        if o.ambiguous:
            c = "ambiguous_identity"
        elif by_h >= o.quantity:
            c = "full_sale_by_h"
        elif by_h > 0:
            c = "partial_sale_by_h"
        elif o.cancel_h is not None and o.cancel_h < h - EDGE_H:
            c = "cancelled_before_h"
        elif not o.complete:
            c = "unresolved"
        elif o.listing is not None and o.listing < h - EDGE_H:
            c = "listing_shorter_than_h_no_sale_by_h"
        else:
            c = "no_sale_by_h"
        cls[f"{o.source}:{c}"] += 1
    return dict(sorted(cls.items()))


def semantics_table(obs: dict, cutoff: int) -> dict:
    """Targets x unit rules, sale-timing shifts and maturity margins (items
    with a model, common population, API cases all, maturity off unless
    stated). Each is a different estimand: none of them is 'the' rate."""
    out: dict = {}
    for pairing in ("A", "U"):
        o = obs[pairing]
        t: dict = {}
        for target in TARGETS:
            for unit in UNITS:
                if unit == "fraction" and target == "C":
                    continue
                t[f"{target}|{unit}"] = {h: {"n": len(s := select(o, h, target, unit=unit)),
                                             "weighted_rate": _r4(_rate(s))}
                                         for h in HORIZONS}
        shifts = {f"{target}|shift={sh:g}h": {h: {"n": len(s := select(
            o, h, target, shift=sh)), "weighted_rate": _r4(_rate(s))} for h in HORIZONS}
            for target in TARGETS for sh in SALE_SHIFTS}
        margins = {f"{target}|margin={m:g}h": {h: {"n": len(s := select(
            o, h, target, maturity="on", cutoff=cutoff, margin=m)),
            "weighted_rate": _r4(_rate(s))} for h in HORIZONS}
            for target in ("C", "B") for m in MATURITY_MARGINS}
        out[pairing] = {"targets_x_units": t, "sale_timing_shift": shifts,
                        "sale_timing_uncertainty": timing_uncertainty(o),
                        "maturity_margin": margins,
                        "outcome_classes": {h: outcome_classes(o, h) for h in HORIZONS}}
    return out


def mail_after_listing_end(obs: list[Obs]) -> dict:
    """Sales whose mail came after the listing had ended (review P0-67b):
    the sale happened during the listing, the mail later. Production's rule
    reads the mail time, so at h = the listing such a sale counts as 'sold
    later'; targets A and B read it as a sale within the listing."""
    out: dict = defaultdict(lambda: {"sales": 0, "after_end": 0, "hours_after_end": []})
    for o in obs:
        if o.excluded is not None or o.listing is None:
            continue
        for t, _u in o.sales:
            r = out[str(o.listing)]
            r["sales"] += 1
            if t > o.listing + EDGE_H:
                r["after_end"] += 1
                r["hours_after_end"].append(t - o.listing)
    return {k: {"sales": v["sales"], "mailed_after_listing_end": v["after_end"],
                "hours_after_end": _quantiles(v["hours_after_end"])}
            for k, v in sorted(out.items())}


def populations_by_target(obs: list[Obs]) -> dict:
    """The horizon-aligned population (target B: listings of at least h)
    against the listing-policy population (target A: every listing), and
    production's C, by composition."""
    out: dict = {}
    for h in HORIZONS:
        out[h] = {}
        for target in TARGETS:
            s = select(obs, h, target)
            ob = [o for o, _y in s]
            out[h][target] = {"n": len(s), "weighted_rate": _r4(_rate(s)),
                              "segment": _count(ob, "segment"),
                              "duration": _count(ob, "duration")}
    return out


def short_listings(obs: list[Obs]) -> dict:
    """Production's rule for a listing shorter than h: a sale within h
    counts as 1, an expiry is censored (outcome-dependent inclusion)."""
    out = {}
    for h in HORIZONS:
        short = [o for o in obs if o.model and o.excluded is None and o.listing is not None
                 and o.listing < h - EDGE_H]
        ys = [outcome(o, "C", h) for o in short]
        out[h] = {"short_listings": len(short),
                  "entered_as_sale": sum(1 for y in ys if y == 1),
                  "entered_as_non_sale": sum(1 for y in ys if y == 0),
                  "censored": sum(1 for y in ys if y is None)}
    return out


def model_semantics(conn, region: str, posts: list, pop: dict) -> dict:
    """What the chance shown at posting forecast (question 1-3), from the
    code and the posts: the horizon the chance was shown for (sell_within,
    Price Broker's setting) against the listing chosen (duration_h)."""
    keys = {p.key for p in posts if pop.get(p.key) is None}
    rows: dict = defaultdict(int)
    shorter: dict = defaultdict(int)
    for c, at_, item, q, unit, idn, sw, dur in conn.execute(
            "SELECT character, posted_at, item_id, quantity, unit_price, ident, sell_within,"
            " duration_h FROM my_posts WHERE region=?", (region,)):
        if oc.post_key(c, at_, item, q, unit, idn) not in keys:
            continue
        rows[f"sell_within={sw}|listing={dur}"] += 1
        if sw is not None and dur is not None and dur < sw:
            shorter[f"{sw}h_chance_on_{dur}h_listing"] += 1
    return {
        "raw_chance": "sellmodel.Model.raw_prob(price, qty, H): the weighted share of past"
                      " H-hour windows in which demand minus cheaper new posts covered the"
                      " units ahead plus the WHOLE stack: a full-stack sale within H while"
                      " listed for H hours (target B, unit full)",
        "recommended_listing": "sellmodel.listing_hours(H): the shortest listing that lasts"
                               " H (exported as l2/l8/l24): the app's own advice keeps"
                               " exposure >= H",
        "displayed_chance": "Price Broker shows the chance for its sellWithin setting at"
                            " the app price; the listing it fills in can differ"
                            " (Data.DurationIndex: user duration, gear plan hours, wall"
                            " hours, else the app's l<H>)",
        "gear_plan_chance": "a different quantity (Data.GearPlan, gearprice): the share of"
                            " this item + suffix that sold within 2 / 8 / 24 h in its"
                            " history, not conditioned on the price; the plan lists for the"
                            " hours of the best expected value and shows that share for"
                            " those hours. It is not raw_prob and is evaluated on its own"
                            " semantics, variant, model version and listing",
        "posts_in_population": len(keys),
        "sell_within_x_listing": dict(sorted(rows.items())),
        "recorded_sellwithin_longer_than_listing": dict(sorted(shorter.items())),
        "mismatch_meaning": "recorded sellWithin / listing mismatches: a possible"
                            " forecast/action consistency issue, NOT confirmed wrong shown"
                            " chances (the shown chance is not in this backup; gear plans"
                            " show their own hours)",
        "note": "sell_within is not known for posts imported before it was recorded"}


def mail_lag(conn, region: str, posts: list, sem: dict, links: dict, pop: dict) -> dict:
    """How late the sale mail is (questions 5): for sold posts of the common
    population uniquely linked to an API auction, mail time minus the
    auction's disappearance from the pictures (ended_at; pictures about
    hourly, so the disappearance itself can lag the sale)."""
    ends = {}
    for house, aid, ended in conn.execute(
            "SELECT house_id, auction_id, ended_at FROM auctions WHERE region=? AND"
            " ended_at IS NOT NULL", (region,)):
        ends[(house, aid)] = ended
    lags = []
    for p in posts:
        s = sem[p.key]
        cls, ident, _o, _c = links.get(p.key, ("none", None, None, ()))
        if pop.get(p.key) is not None or cls != "unique" or not s["sales"] or ident is None:
            continue
        end = ends.get(tuple(ident))
        if end is None:
            continue
        first = p.posted_at + int(min(t for t, _u in s["sales"]) * 3600)
        lags.append((first - end) / 3600)
    return {"hours_mail_after_disappearance": _quantiles(lags),
            "share_over_1h": _r4(sum(1 for x in lags if x > 1) / len(lags)) if lags else None,
            "share_over_4h": _r4(sum(1 for x in lags if x > 4) / len(lags)) if lags else None,
            "note": "linked posts only (a selected subset, see linkability); negative values"
                    " = the mail came before the next picture"}


def api_item_effects(obs: list[Obs], h: int = 8) -> list:
    """The items that hold API cases: their rate with and without them (an
    item-level view of the sold-only API cases)."""
    by: dict = defaultdict(list)
    for o in obs:
        if o.model and o.excluded is None:
            by[o.variant].append(o)
    out = []
    for v, os_ in sorted(by.items(), key=lambda kv: str(kv[0])):
        if not any(o.source == "api" for o in os_):
            continue
        all_ = [(o, y) for o in os_ if (y := outcome(o, "C", h)) is not None]
        posts = [(o, y) for o, y in all_ if o.source == "post"]
        out.append({"item": list(v), "posts": len(posts), "api": len(all_) - len(posts),
                    "weight_api": round(sum(o.weight for o, _y in all_ if o.source == "api"),
                                        4),
                    "rate_with": _r4(_rate(all_)), "rate_without": _r4(_rate(posts))})
    return out


# -- inclusion, API linkability, bounds, dependence -------------------------------------------
def inclusion(posts: list, sem: dict, amb: dict, pop: dict, attr: dict, pa: dict,
              models: set) -> dict:
    """Among posts of the common population with a complete, unambiguous
    unified outcome: the share that reaches the production calibration
    (a keyed A case), by outcome (all units sold or not) and stratum."""
    a_keys = set(pa["post_cases"])
    rows = []
    for p in posts:
        s = sem[p.key]
        if pop.get(p.key) is not None or s["unresolved"] or amb.get(p.key):
            continue
        seg, dur, liq, mode = attr[p.key]
        has_model = (p.item_id, p.suffix or "") in models
        rows.append({"sold": s["all_units_sold"], "in": int(p.key in a_keys),
                     "model": int(has_model), "segment": seg, "duration": dur,
                     "liquidity": liq, "price_mode": mode, "partial": s["partial_sale"]})

    def block(rs):
        out = {}
        for lab, v in (("sold", 1), ("not_sold", 0)):
            g = [r for r in rs if r["sold"] == v]
            k = sum(r["in"] for r in g)
            out[lab] = {"posts": len(g), "included": k, "rate": _r4(k / len(g)) if g else None,
                        "wilson_nominal": vb.wilson(k, len(g))}
        a, b = out["sold"]["rate"], out["not_sold"]["rate"]
        out["ratio_sold_vs_not"] = round(a / b, 3) if a is not None and b else None
        return out
    strata = {f: {str(v): block([r for r in rows if r[f] == v])
                  for v in sorted({r[f] for r in rows}, key=str)}
              for f in ("segment", "duration", "liquidity", "price_mode")}
    excl: dict = defaultdict(int)
    for r in rows:
        if not r["model"]:
            excl["no_model"] += 1
        elif not r["in"]:
            excl["no_a_case:" + ("partial" if r["partial"] else
                                 "sold" if r["sold"] else "not_sold")] += 1
    return {"universe": "common population, complete unambiguous unified outcome",
            "posts": len(rows), "with_model": sum(r["model"] for r in rows),
            "overall": block(rows), "overall_with_model": block([r for r in rows
                                                                  if r["model"]]),
            "strata": strata, "exclusions": dict(sorted(excl.items()))}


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


def linkability(conn, region: str, posts: list, sem: dict, amb: dict, pop: dict, attr: dict,
                links: dict, houses) -> dict:
    """D5: own outcomes vs the heuristic API-linkable subset (outcomes.api_links,
    unique) on the common population. By outcome, within strata
    (Mantel-Haenszel), and for sold posts against the API pictures taken
    between posting and the first sale mail (an upper bound of the sale)."""
    times = sorted(t for (t,) in conn.execute(
        "SELECT taken_at FROM snapshots WHERE region=? AND house_id IN ({})".format(
            ",".join("?" * len(houses))), (region, *houses)))
    rows = []
    for p in posts:
        s = sem[p.key]
        if pop.get(p.key) is not None or s["unresolved"] or amb.get(p.key):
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
            out[lab] = {"posts": len(g), "linked": k, "rate": _r4(k / len(g)) if g else None,
                        "wilson_nominal": vb.wilson(k, len(g))}
        return out

    def table(g):
        return (sum(1 for r in g if r["sold"] and r["linked"]),
                sum(1 for r in g if r["sold"] and not r["linked"]),
                sum(1 for r in g if not r["sold"] and r["linked"]),
                sum(1 for r in g if not r["sold"] and not r["linked"]))
    strata_tables = {}
    for f in ("segment", "duration", "liquidity"):
        tabs, per = [], {}
        for v in sorted({r[f] for r in rows}, key=str):
            g = [r for r in rows if r[f] == v]
            tabs.append(table(g))
            per[str(v)] = {**rate_by(g), "odds_ratio": mantel_haenszel([table(g)])}
        strata_tables[f] = {"per_stratum": per, "mantel_haenszel_or": mantel_haenszel(tabs)}
    sold = [r for r in rows if r["sold"]]
    by_snap: dict = {}
    for lab, lo, hi in (("no_picture_before_sale_mail", 0, 0), ("one_picture", 1, 1),
                        ("two_or_more", 2, 10 ** 9)):
        g = [r for r in sold if r["snapshots_before_sale_mail"] is not None
             and lo <= r["snapshots_before_sale_mail"] <= hi]
        k = sum(r["linked"] for r in g)
        by_snap[lab] = {"posts": len(g), "linked": k, "rate": _r4(k / len(g)) if g else None,
                        "wilson_nominal": vb.wilson(k, len(g))}
    by_tts = {}
    for blo, bhi in TTS_BUCKETS:
        g = [r for r in sold if r["first_sale_h"] is not None and blo <= r["first_sale_h"] < bhi]
        k = sum(r["linked"] for r in g)
        by_tts[f"{blo:g}-{bhi:g}h" if bhi < 1e8 else f"{blo:g}h+"] = {
            "posts": len(g), "linked": k, "rate": _r4(k / len(g)) if g else None}
    gaps = [b_ - a_ for a_, b_ in zip(times, times[1:])]
    return {"universe": "common population, complete unambiguous unified outcome",
            "posts": len(rows), "overall": rate_by(rows),
            "crude_odds_ratio": mantel_haenszel([table(rows)]),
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


def bounds(posts: list, sem: dict, amb: dict, pop: dict, attr: dict) -> dict:
    """Worst / best case (Manski) for 'all units sold' over every post of
    the market and window whose evidence was available (the common
    population plus the conflicted posts): unresolved, ambiguous AND
    conflicted (import collision, decision conflict) outcomes are unknown,
    set to 0 then 1. No missing-at-random assumption."""
    keys = [p.key for p in posts if pop.get(p.key) is None or pop.get(p.key) in CONFLICTS]
    why: dict = defaultdict(int)

    def known(k):
        if pop.get(k) in CONFLICTS:
            return None
        if sem[k]["unresolved"] or amb.get(k):
            return None
        return sem[k]["all_units_sold"]

    def b(ks):
        kn = [x for k in ks if (x := known(k)) is not None]
        n, unknown = len(ks), len(ks) - len(kn)
        return {"posts": n, "known": len(kn), "unknown": unknown,
                "observed_rate": _r4(sum(kn) / len(kn)) if kn else None,
                "lower": _r4(sum(kn) / n) if n else None,
                "upper": _r4((sum(kn) + unknown) / n) if n else None}
    for k in keys:
        if known(k) is None:
            why[pop.get(k) or ("ambiguous" if amb.get(k) else "unresolved")] += 1
    out = {"all": b(keys), "unknown_reasons": dict(sorted(why.items()))}
    for seg in sorted({attr[k][0] for k in keys}):
        out[seg] = b([k for k in keys if attr[k][0] == seg])
    return out


def dependence(obs: list[Obs], h: int = 8) -> dict:
    """Repeated listings: ICC and design effect by base item and by
    variant, the share of the calibration weight by segment and top items.
    Listings close in time also share market conditions: that time
    dependence is not modelled (a stated limitation)."""
    sel = select(obs, h)
    by_item: dict = defaultdict(list)
    by_var: dict = defaultdict(list)
    wt: dict = defaultdict(float)
    for o, y in sel:
        by_item[o.item].append(int(y))
        by_var[o.variant].append(int(y))
        wt[o.item] += o.weight
    total = sum(wt.values()) or 1.0
    seg_w: dict = defaultdict(float)
    for o, _y in sel:
        seg_w[o.segment] += o.weight
    top = sorted(wt.values(), reverse=True)
    ri, rv = vb.icc(by_item), vb.icc(by_var)
    return {"horizon": h, "observations": len(sel), "items": len(by_item),
            "variants": len(by_var),
            "listings_per_item_max": max((len(v) for v in by_item.values()), default=0),
            "icc_item": _r4(ri), "icc_variant": _r4(rv),
            "design_effect_item": round(vb.deff([len(v) for v in by_item.values()], ri), 3),
            "design_effect_variant": round(vb.deff([len(v) for v in by_var.values()], rv), 3),
            "weight_share_by_segment": {k: round(v / total, 4) for k, v in sorted(seg_w.items())},
            "weight_share_top_5_items": round(sum(top[:5]) / total, 4),
            "weight_share_top_20_items": round(sum(top[:20]) / total, 4),
            "time_dependence": "not modelled: listings of one day share demand; intervals"
                               " are nominal"}


def complete_vs_binary(obs_u_: list[Obs]) -> dict:
    """Question 388 vs 389 (P1-68): complete unified posts against those
    with a binary full-stack outcome (all or none sold)."""
    posts = [o for o in obs_u_ if o.source == "post" and o.excluded is None]
    complete = [o for o in posts if o.complete]
    sold = [sum(u for _t, u in o.sales) for o in complete]
    partial = sum(1 for o, s in zip(complete, sold) if 0 < s < o.quantity)
    return {"posts": len(posts), "complete": len(complete), "partial_sale": partial,
            "binary_all_or_none": len(complete) - partial,
            "with_cancellation": sum(1 for o in complete if o.cancel_h is not None),
            "note": "a partial sale is complete but not binary for the full stack: it is a"
                    " full-stack failure under 'full', a success under 'any', and its own"
                    " value under 'fraction'"}


# -- the whole report ------------------------------------------------------------------------
def parameters() -> dict:
    from . import rulesab
    return {"selectionbias": {"version": SELECTIONBIAS_VERSION, "MAIL_LAG_H": MAIL_LAG_H,
                              "MATURITY_MARGINS": list(MATURITY_MARGINS),
                              "SALE_SHIFTS": list(SALE_SHIFTS), "EDGE_H": EDGE_H,
                              "BOOTSTRAP": BOOTSTRAP, "SEED": SEED,
                              "MIN_COVERAGE": MIN_COVERAGE, "MIN_CLUSTERS": vb.MIN_CLUSTERS,
                              "HORIZONS": list(HORIZONS), "TARGETS": TARGET_TEXT},
            "ownresults": {"OWN_DAYS": orr.OWN_DAYS, "OWN_WEIGHT": orr.OWN_WEIGHT,
                           "OWN_HALF_LIFE_D": orr.OWN_HALF_LIFE_D,
                           "MATCH_SLACK_H": orr.MATCH_SLACK_H},
            "rulesab": {"DAYS": rulesab.DAYS},
            "outcomes": {"engine": oc.ENGINE, "API_FIRST_SEEN_S":
                         list(oc.API_FIRST_SEEN_S)},
            "truthset": ts.parameters()["truthset"]}


def _with_uids(pa: dict) -> dict:
    pa["uids"] = case_uids(pa)
    return pa


def compute(conn, region: str = REGION, keep_obs: bool = False) -> dict:
    """The whole diagnosis on an open copy (nothing written; the vintage
    savepoints are rolled back and the source evidence is checked before
    and after)."""
    source_before = oc.inputs_hash(*oc.load(conn, region))
    t0 = ts.compute(conn, region)
    prow = t0.pop("_post_rows")
    stats_now = int(t0["statistics_time"])
    market = t0["production"]["primary_market"]
    houses, _t = next((h, t) for m, h, t in ts.scopes(conn, region) if m == market)
    run = production_run(conn, region, market)
    t_end, models = run["t_end"], run["models"]
    stored: dict = run["stored"]
    cutoff = t_end
    row_of = {r["post_key"]: r for r in prow}
    from . import rulesab
    # the production reproduction and the unified engine on the evidence
    # available at the run time (P0-66)
    with at_vintage(conn, region, cutoff) as vintage:
        pa = _with_uids(ts.production_a(conn, region, houses, t_end, set(models)))
        pa_all = _with_uids(ts.production_a(conn, region, houses, t_end))
        real = [astuple(c) for c in orr.cases(conn, region, houses, t_end, set(models))]
        began = rulesab.start(conn, region, market, t_end) if stored["rules_ab"] else None
        posts, mails = oc.load(conn, region)
        rec = oc.reconcile(posts, mails)
        links = oc.api_links(conn, region, posts)
        mail_avail = {m.key: m.imported_at for m in mails}
    retro_posts, retro_mails = oc.load(conn, region)
    u = ts.u_links(rec)
    mail_of = {m.key: m for m in mails}
    sem = {p.key: semantics(p, u.get(p.key, []), mail_of) for p in posts}
    amb = rec.ambiguous_posts()
    mail_unknown = {k for k, ls in u.items() if any(not mail_avail.get(mk) for mk, _n in ls)}
    pop = population(posts, pa_all, cutoff, row_of, mail_unknown)
    imported = {p.key: p.imported_at or 0 for p in posts}
    attr, item_attr = _attrs(conn, region, market, posts, prow)
    inv = consumers(pa, pa_all, began)
    fill_at = (stored["fill_own"] or {}).get("computed_at")
    fill = fill_population(conn, region, market, houses, int(fill_at)) if fill_at else None
    cal = inv["calibration"]["per_horizon"]
    hist: dict = {"kind": "aggregate totals only: equal totals do not prove the same observations",
            "own_cases_per_horizon": {h: [cal[h]["observations"],
                                          stored["own_cases_per_horizon"].get(h)]
                                      for h in HORIZONS},
            "market_offset_weighted": None if not stored["market_offset"] else {
                "reproduced": [round(sum(cal[h]["weighted"] for h in HORIZONS), 4),
                               round(sum(cal[h]["weighted_sold"] for h in HORIZONS), 4)],
                "stored": [round(stored["market_offset"]["weighted_cases"], 4),
                           round(stored["market_offset"]["weighted_sold"], 4)]},
            "ab_cases": [inv["ab_arms"]["cases"], sum(stored["ab_cases"].values())]}
    hist["matches"] = all(a == b for a, b in hist["own_cases_per_horizon"].values()) and (
        hist["market_offset_weighted"] is None or hist["market_offset_weighted"]["reproduced"]
        == hist["market_offset_weighted"]["stored"])
    hist["explained_by_removing_one_case"] = [] if hist["matches"] else \
        explain_by_one_removal(pa, stored)
    fid = {"current_consumer": {
               "kind": "the reproduction against today's ownresults.cases(keys=set(models))"
                       " on the same evidence",
               "identical": [astuple(c) for c in pa["cases"]] == real, "cases": len(real)},
           "historical_aggregates": hist,
           "model_set": run["model_set"],
           "pre_vs_post_pairing_filter": pre_vs_post_filter(pa, pa_all, models),
           "fill_table": None if not fill else {
               "kind": "population-count fidelity (counts, not the offset)",
               "reproduced": [fill["cases"], fill["sold"]],
               "stored": [stored["fill_own"]["cases"], stored["fill_own"]["sold"]]},
           "unique_ids": len(set(pa["uids"])) == len(pa["uids"])}
    overlaps = {r["mail"] for r in t0["api_cases"]["records"]
                if r["class"] in ("possible_overlap", "duplicate_supported")}
    u_given = {mk for ls in u.values() for mk, _n in ls}
    obs = {"A": obs_a(pa, models, attr, item_attr, pop, imported, mail_avail),
           "U": obs_u(posts, sem, amb, pa, models, attr, item_attr, t_end, pop, u_given,
                      mail_avail)}
    missing = [x["case"] for x in hist["explained_by_removing_one_case"]]
    hist_sens = None
    if len(missing) == 1:
        without = {"A": [o for o in obs["A"] if o.uid != missing[0]],
                   "U": [o for o in obs["U"] if o.uid != missing[0]]}
        hist_sens = {"left_out": missing[0],
                     "principal_production": principal(without, overlaps, cutoff, False),
                     "effects_production": _point_effects(without, overlaps, cutoff, False)}
    excluded: dict = defaultdict(int)
    for why in pop.values():
        excluded[str(why) if why else "in_common_population"] += 1
    a_excl: dict = defaultdict(int)
    for o in obs["A"]:
        if o.excluded:
            a_excl[o.excluded] += 1
    result = {
        "version": SELECTIONBIAS_VERSION, "region": region, "market": market,
        "houses": list(houses), "statistics_time": stats_now, "run_time": t_end,
        "event_cutoff": cutoff,
        "vintage": {**t0["vintage"], "left_out_at_cutoff": vintage,
                    "label": "exploratory, retrospective: one historical backup; the evidence"
                             " available at the cutoff by import time; other tables in their"
                             " final state (not exact historical knowledge)"},
        "inputs_hash": t0["inputs_hash"],
        "inputs_hash_at_cutoff": oc.inputs_hash(posts, mails),
        "inputs_hash_retrospective": oc.inputs_hash(retro_posts, retro_mails),
        "truthset_main_analysis": t0["main_analysis_sha256"],
        "production": {"stored": _jsonable(stored), "consumers": inv, "fidelity": fid,
                       "posts_in_window": pa_all["posts_in_window"],
                       "posts_in_market": len(pa_all["population"]),
                       "post_cases": len(pa["post_cases"]), "api_cases": pa["api_cases"],
                       "fill_population": fill,
                       "principal": principal(obs, overlaps, cutoff, False),
                       "effects_point": _point_effects(obs, overlaps, cutoff, False)},
        "historical_sensitivity": hist_sens,
        "common_population": {"posts": dict(sorted(excluded.items())),
                              "a_cases_out_of_it": dict(sorted(a_excl.items())),
                              "excluded_posts": sorted([k, w] for k, w in pop.items() if w)},
        "model_semantics": model_semantics(conn, region, posts, pop),
        "possible_overlap_mails": sorted(overlaps),
        "principal": principal(obs, overlaps, cutoff, True),
        "scenarios": scenarios(obs, overlaps, cutoff),
        "effects": effects(obs, overlaps, cutoff),
        "effects_by_segment": effects_by_segment(obs, overlaps, cutoff),
        "semantics": semantics_table(obs, cutoff),
        "populations_by_target": {"A": populations_by_target(obs["A"]),
                                  "U": populations_by_target(obs["U"])},
        "short_listings": {"A": short_listings(obs["A"]), "U": short_listings(obs["U"])},
        "mail_after_listing_end": {"A": mail_after_listing_end(obs["A"]),
                                   "U": mail_after_listing_end(obs["U"])},
        "complete_vs_binary": complete_vs_binary(obs["U"]),
        "mail_lag": mail_lag(conn, region, posts, sem, links, pop),
        "api_item_effects": api_item_effects(obs["A"]),
        "inclusion": inclusion(posts, sem, amb, pop, attr, pa, models),
        "linkability": linkability(conn, region, posts, sem, amb, pop, attr, links, houses),
        "bounds": bounds(posts, sem, amb, pop, attr),
        "dependence": {"A": dependence(obs["A"]), "U": dependence(obs["U"])},
        "not_evaluable": {
            "model_output": "the chances shown at posting were not recorded for these posts;"
                            " rebuilding them from statistics computed afterwards is not"
                            " allowed, so the fitted offsets of other scenarios are not"
                            " reported",
            "brier_ece": "no recorded forecast per own case (journal absent in this backup;"
                         " 'promised' uses replayed chances)",
            "promised_vs_achieved": "different populations: a close promised and achieved"
                                    " value is not evidence of calibration"},
        "parameters": parameters()}
    source_after = oc.inputs_hash(*oc.load(conn, region))
    if source_after != source_before:
        raise SelectionBiasError("the source evidence changed during the analysis")
    result["source_check"] = {"before": source_before, "after": source_after}
    result["main_analysis_sha256"] = ts.sha(json.dumps(result, sort_keys=True, default=str))
    if keep_obs:          # for PR 10E, in memory only (never hashed or written)
        result["_obs"], result["_attr"] = obs, attr
    return result


def _point_effects(obs: dict, overlaps: set, cutoff: int, common: bool) -> dict:
    """Point one-factor differences and the Shapley split (no bootstrap)."""
    out = {}
    for h in HORIZONS:
        d0 = _rate(_sel(obs, overlaps, BASE, h, cutoff, common))
        out[h] = {"d0": _r4(d0), "one_factor_point": {
            f: _r4(None if d0 is None or (r := _rate(_sel(
                obs, overlaps, {**BASE, f: STEP[f][1]}, h, cutoff, common))) is None
                else r - d0) for f in FACTORS},
            "shapley": (s := shapley(obs, overlaps, h, cutoff, common)).get(
                "values", s["status"])}
    return out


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
    print(json.dumps({"fidelity": res["production"]["fidelity"]["historical_aggregates"],
                      "current_consumer": res["production"]["fidelity"]["current_consumer"],
                      "main_analysis_sha256": res["main_analysis_sha256"],
                      "report_sha256": res["report_sha256"]}, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
