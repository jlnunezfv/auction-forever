"""PR 10G: forecast validation readiness gate (docs/audit/26).

Can the probabilities the app showed be checked against the events they
claim? This module answers that before any model is fitted or recalibrated:

* the versioned semantics of every recorded forecast and of its outcome
  (FORECAST_SEMANTICS, OUTCOME_RULES): target B, full stack, per horizon;
* five tracks kept apart (TRACKS, A-E), each with its own estimand, evidence
  and metrics; Track A also reviews the Reconfigure advice
  (RECONFIGURE_REVIEW);
* the readiness funnels of the Decision Journal per horizon and model family
  (journal_funnel), with clusters by item, variant and day;
* the legacy recorded forecasts (rec_journal, 8 h, heuristic link) as an
  EXPLORATORY funnel only (legacy_funnel);
* the prospective observation dates and the evidence still missing
  (prospective, requirements);
* the preregistered evaluation design (PREREGISTRATION, frozen by its hash)
  and a fail-closed evaluation of recorded forecasts (evaluate).

Nothing here fits, recalibrates or activates anything. Offline only, on a
migrated throwaway copy of a backup (run): the live databases are never
opened.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import shutil
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

from . import accounting as acc
from . import correctionimpact as ci
from . import outcomes as oc
from . import selectionbias as sb
from . import validationbaseline as vb

READINESS_VERSION = 1
SEMANTICS_VERSION = "10g-semantics-v1"
REGION = "eu"
HORIZONS = (2, 8, 24)
FAMILIES = ("general_full_stack", "gear_variant")
JOURNAL_MIN_ADDON = (2, 10, 0)     # PR 8 record version 2: the prospective journal
PREREG_NOT_BEFORE = 1797465600     # 2026-12-17 00:00 UTC: no confirmatory decision before
REF_LAG_H = 1.0                    # reference sale-to-mail lag of the primary timing rule
SEED = 20261216
BOOTSTRAP = 2000


class ReadinessError(Exception):
    """A backup, work folder or output the tool refuses to use."""


# -- versioned semantics -------------------------------------------------------------------------
FORECAST_SEMANTICS: dict = {
    "version": SEMANTICS_VERSION,
    "general_full_stack": {
        "source": "the app's c<h> for the item (item_kpis rec_prob_<h>h; cs model / market /"
                  " market+own), exported to Price Broker",
        "event": "a listing at the recommended price, of the app's usual stack"
                 " (Data.ChanceQuantity), at least h hours long, sells EVERY unit within h"
                 " hours of posting",
        "recorded_when": "Data.ChanceFor: only when the posted price equals the recommended"
                         " price, the quantity equals the chance's basis and the listing is"
                         " at least h hours; only for the 'Sell within' horizon of that"
                         " moment (one horizon per decision, Journal.lua field p / ph)",
        "family_recorded": False,
        "family_note": "the chance source (cs) is not written in the decision record:"
                       " the family is INFERRED (Data.ChanceFor never returns a gear variant"
                       " chance, so every recorded chance is general full-stack); its"
                       " sub-source (model / market / market+own) is unknown"},
    "gear_variant": {
        "source": "the share of this item + suffix's history sold within h (cs variant...)",
        "event": "not a chance at a price: the variant's historical sold share",
        "recorded_when": "never as a decision chance (Data.ChanceFor returns nothing for"
                         " it); shown only as text",
        "family_recorded": False},
    "legacy_rec_journal": {
        "source": "rec_journal.rec_prob_8h (addon.db), written at each export for held,"
                  " listed or posted items",
        "event": "as general_full_stack, 8 h only",
        "recorded_when": "at the export; 'at' is the statistics time, not the export time;"
                         " the stack basis and the model version are not stored",
        "link": "heuristic (ownresults.journal_promises): the newest row of the item in the"
                " 24 h before the post with a price within 2 % of the post's"},
}

OUTCOME_RULES = {
    "version": SEMANTICS_VERSION,
    "target": "B (approved estimand, PR 10D): the contracted listing is at least h hours;"
              " a shorter listing is outside the population whatever its outcome",
    "unit": "full: every posted unit sold within h; 'any unit' is computed as a semantics"
            " sensitivity and disagreements (partial sales) are counted",
    "sale_time": "a sale took place at or before its mail and never after its listing ended"
                 " (selectionbias._window); primary rule: the mail time (the latest possible"
                 " sale time)",
    "timing_uncertainty": f"with the sale up to {REF_LAG_H:g} h before its mail, an"
                          " observation whose sale may fall on either side of h is"
                          " timing-uncertain: kept in the primary score at its mail-time value"
                          " and bounded by 0 and 1 in the sensitivity (lags 1, 2, 4, 8 h)",
    "cancellation": "a cancellation before h with no complete sale by then is censored:"
                    " outside the primary population, counted, and scored as 0 in a"
                    " sensitivity",
    "identity": "an ambiguous mail-to-post identity is never an outcome; confirmed API"
                " identity is NOT required (the forecast and the mail-to-post link are"
                " established independently)",
    "completeness": "the outcome must be complete (every unit resolved by exact or unique"
                    " mail evidence) or already decided by a complete sale",
    "maturity": "decision time + h + outcomes.MATURE_H (24 h) <= the evidence cutoff,"
                " outcome-independent",
}


# -- the five tracks (each its own estimand; never pooled) -------------------------------------
TRACKS: dict = {
    "A": {"name": "market-event classification, unknown-outcome weights and Reconfigure advice",
          "estimand": "classification truth of market events (sold / expired / cancelled /"
                      " relisted) and the weight of unknown outcomes; for each Reconfigure"
                      " rule, whether its proposed change improves its own target",
          "evidence": "an independently confirmed truth set of market events (not own"
                      " posts), API identity where the event is the API auction's; for"
                      " Reconfigure, a preregistered comparison per rule on later data",
          "metrics": "confusion tables with denominators and evidence grades; per rule:"
                     " the metric it claims to move, with a CI",
          "not_this": "target B calibration is not classification truth"},
    "B": {"name": "market volume and demand",
          "estimand": "units sold per day of an item in the market (demand), and its"
                      " correction factors (D1 neutral, D4 off)",
          "evidence": "market observations with identified sales; hidden intrahour sales"
                      " identified, not assumed",
          "metrics": "relative error of predicted vs observed units per day, by segment"},
    "C": {"name": "general full-stack forecast probability (target B)",
          "estimand": "P(every unit sold within h | listing >= h at the recommended price,"
                      " usual stack), per horizon",
          "evidence": "recorded journal forecasts linked to one consistent post, mature,"
                      " complete outcome, no conflict",
          "metrics": "Brier (primary), calibration-in-the-large, reliability, ECE, AUC"},
    "D": {"name": "gear-specific probabilities",
          "estimand": "the gear plan's chance on its own semantics (variant historical share,"
                      " not price-conditioned; PR 10D decision)",
          "evidence": "a recorded gear forecast per decision: none exists (never recorded)",
          "metrics": "as C, on its own population; never pooled with C"},
    "E": {"name": "economic policy outcomes (target A)",
          "estimand": "the outcome of the listing actually chosen (an expiry before h is a"
                      " failure); gold per decision against a champion policy",
          "evidence": "recorded recommendation and action, outcomes, linked acquisition"
                      " costs, a built economic champion (validationbaseline readiness_10h)",
          "metrics": "paired economic differences with CIs; never a calibration metric"},
}


# -- Track A: the Reconfigure rules (reconfigure.BUILDERS) under review ------------------------
RECONFIGURE_REVIEW: dict = {
    "sale_check": {
        "changes": [], "kind": "informational",
        "rests_on": "D1 sale check (paired ids, auctions vs units)",
        "concern": "cannot identify hidden sales nor validate a setting (reports 25, 25A)",
        "evidence_before_any_change": "Track A truth set of market events; Track B demand"
                                      " error with and without the change",
        "track": "A/B"},
    "hidden_flow": {
        "changes": [], "kind": "informational",
        "rests_on": "D4 scan-only listings",
        "concern": "the bought share of unseen listings is not identified; D4 stays off",
        "evidence_before_any_change": "identified hidden sales (Track B), interval-normalised",
        "track": "B"},
    "backtest": {
        "changes": ["the variant's settings (reconfigure.VARIANT_SETTINGS)"],
        "kind": "economic policy",
        "rests_on": "one day's replay of a few hundred moments, best of several variants",
        "concern": "winner of several comparisons on one day (selection, no CI, replayed on"
                   " the data that chose it); the caution asks for several days but the plan"
                   " proposes the change at once",
        "evidence_before_any_change": "Track E: a preregistered paired comparison over a"
                                      " later window with a CI excluding 0",
        "track": "E"},
    "holdout": {
        "changes": ["calib_method", "survival_mode", "calibration_cases"],
        "kind": "calibration",
        "rests_on": "Brier / ECE of reconstructed chances on held-out market auctions",
        "concern": "reconstructed forecasts, production labels (10E), short-listing"
                   " selection (10D) and ECE binning limits; a worse score does not say which"
                   " setting helps",
        "evidence_before_any_change": "Track C on recorded forecasts: champion miscalibration"
                                      " established, then a preregistered challenger",
        "track": "C"},
    "tiers": {
        "changes": ["calibration_cases"],
        "kind": "calibration",
        "rests_on": "per-liquidity-tier grades",
        "concern": "a grade C may be few examples; more cases cannot fix a label problem",
        "evidence_before_any_change": "Track C per tier with its sample size and CI",
        "track": "C"},
    "intrahour": {
        "changes": ["ingame_timing", "lag_scans"],
        "kind": "data / operational",
        "rests_on": "the measured API delay from in-game scans (PR 69)",
        "concern": "low risk; changes timing inputs, not a probability",
        "evidence_before_any_change": "repeated lag measurements outside the usual range",
        "track": "B"},
    "promised": {
        "changes": ["own_weight", "recalibrate_on_own_results", "sell_target", "objective"],
        "kind": "calibration + economic policy",
        "rests_on": "promised vs achieved on own posts (rec_journal 2 % heuristic link,"
                    " production target C)",
        "concern": "target C mixes short listings (10D: the 24 h gap is mostly selection),"
                   " mail-time outcomes and an unknown model version; sell_target and"
                   " objective change prices, not the calibration",
        "evidence_before_any_change": "Track C confirmatory miscalibration on target B with a"
                                      " CI; Track E for sell_target / objective",
        "track": "C/E"},
}


def reconfigure_review() -> dict:
    """The Reconfigure rules under Track A, checked against the code: a rule
    added to reconfigure.BUILDERS without a review entry is reported."""
    from . import reconfigure
    built = set(reconfigure.BUILDERS)
    reviewed = set(RECONFIGURE_REVIEW)
    proposing = sorted(k for k, v in RECONFIGURE_REVIEW.items() if v["changes"])
    return {"rules": RECONFIGURE_REVIEW,
            "missing_review": sorted(built - reviewed),
            "stale_review": sorted(reviewed - built),
            "proposing_changes": proposing,
            "validated_by_recorded_evidence": [],
            "finding": "no rule that proposes a change rests on evidence this gate accepts;"
                       " until its track is evaluable, its plan should stay informational"
                       " (recommendation for 10H, nothing changed here)"}


# -- the preregistered design (frozen by its hash; changed only with a new version) ------------
PREREGISTRATION: dict = {
    "version": 1,
    "semantics_version": SEMANTICS_VERSION,
    "objective": "do recorded probabilities correspond to the events they claim, per horizon"
                 " and family, on a valid population; no correction is chosen on the"
                 " confirmatory data",
    "populations": {
        "primary": "journal POST decisions (as recommended) with a recorded chance, a"
                   " recorded model version, temporal provenance, a compatible execution,"
                   " one consistent linked post, no conflict, target B listing, mature,"
                   " complete unambiguous outcome",
        "strata": "horizon (2 / 8 / 24) x family; gear items with a general chance reported"
                  " apart; never pooled across horizons or families",
        "exploratory": "every decision before the confirmatory start, the legacy rec_journal"
                       " forecasts, and every backup examined in PRs 10A-10F"},
    "outcome_rules": OUTCOME_RULES,
    "minimum_sample": {"per_stratum": 385, "rule": "a calibration rate within +-0.05 at p 0.5"
                       " (95 %), multiplied by the design effect of item clustering",
                       "items": 20, "days": 14, "max_item_share": 0.10,
                       "max_timing_uncertain_share": 0.10, "events": 20, "non_events": 20},
    "metrics": {
        "primary": "Brier score of the recorded forecast",
        "secondary": ["calibration-in-the-large (mean forecast - event rate)",
                      "reliability table on equal-count bins (at most 10, at least 30 per"
                      " bin)", "ECE on those bins, reported only with at least 5 bins",
                      "AUC (discrimination), only with at least 20 events and 20 non-events",
                      "Brier skill against the exploratory base rate"],
        "intervals": "percentile 95 % bootstrap resampling items (2000 draws, seed fixed);"
                     " days as a sensitivity",
        "bounds": "timing-uncertain observations at 0 and at 1; censored cancellations as 0;"
                  " 'any unit' semantics"},
    "holdout": {
        "temporal": "confirmatory = decisions at or after the confirmatory start; the start"
                    " is set at approval and never before PREREG_NOT_BEFORE",
        "embargo": "an exploratory observation whose outcome window (decision + h + 24 h)"
                   " reaches the confirmatory start is dropped from the reference",
        "item_holdout": "the PR 10A frozen item split is reported as a secondary check"},
    "champion": "the recorded production forecast, as shown",
    "challengers": "none fitted in 10G; a 10H challenger must be preregistered with its"
                   " training data (exploratory only) before the confirmatory window opens",
    "mde": "calibration-in-the-large: (z 0.975 + z 0.8) x sqrt(p(1-p) x deff / n); Brier"
           " differences paired on the same observations",
    "not_evaluable_when": [
        "the stratum is below its minimum sample, items, days or class counts",
        "one item holds more than the maximum share",
        "timing-uncertain observations exceed the maximum share",
        "any observation is a reconstructed (not recorded) forecast",
        "any observation is before the confirmatory start or immature at the cutoff",
        "the preregistration hash differs from the one frozen",
        "the journal is not operationally accepted"],
}


def canonical(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def prereg_sha256() -> str:
    return sha256(canonical(PREREGISTRATION))


# -- outcome of one observation ----------------------------------------------------------------
def observation(book: acc.Book, p: oc.Post) -> sb.Obs:
    """The evidence of a post in this reconciliation (selectionbias.Obs)."""
    links = [(mk, u) for _pk, mk, u, _m, _b in book.links.get(p.key, [])]
    s = sb.semantics(p, links, book.mail_of)
    return sb.Obs(p.key, "post", p.item_id, (p.item_id, p.suffix or ""), p.posted_at, 1.0,
                  p.quantity, p.duration_h, list(s["sales"]), s["end_h"], s["cancel_h"],
                  bool(s["complete"]), ambiguous=bool(book.ambiguous.get(p.key)))


def target_b(o: sb.Obs, h: int, lag: float = REF_LAG_H) -> dict:
    """The target B full-stack outcome of one observation at horizon h:
    state (event / non_event / timing_uncertain / censored_cancellation /
    listing_shorter_than_horizon / ambiguous_identity / outcome_incomplete),
    the mail-time value and its bounds, and whether 'any unit' disagrees."""
    out: dict = {"state": None, "value": None, "lo": None, "hi": None, "any_unit": None,
           "semantics_disagree": False}
    if o.ambiguous:
        out["state"] = "ambiguous_identity"
        return out
    if o.listing is None or o.listing < h - sb.EDGE_H:
        out["state"] = "listing_shorter_than_horizon"
        return out
    point = sb.outcome(o, "B", h, "full")
    if point is None:
        if o.cancel_h is not None and o.cancel_h < h - sb.EDGE_H:
            out["state"] = "censored_cancellation"
        else:
            out["state"] = "outcome_incomplete"
        return out
    lagged = sb.outcome(o, "B", h, "full", lag=lag)
    out["value"] = point
    if lagged is None:
        out.update(state="timing_uncertain", lo=0.0, hi=1.0)
    else:
        out.update(state="event" if point else "non_event", lo=point, hi=point)
    anyv = sb.outcome(o, "B", h, "any")
    out["any_unit"] = anyv
    out["semantics_disagree"] = anyv is not None and anyv != point
    return out


def timing_sensitivity(o: sb.Obs, h: int) -> dict:
    """The value at each sale-to-mail lag: None = timing-uncertain there."""
    return {f"{lag:g}h": sb.outcome(o, "B", h, "full", lag=lag) for lag in sb.TIMING_LAGS}


# -- versions ----------------------------------------------------------------------------------
def addon_version(text) -> tuple | None:
    try:
        return tuple(int(x) for x in str(text).split(".")[:3])
    except (TypeError, ValueError):
        return None


def version_recorded(r: dict) -> bool:
    """The decision names the addon and the exported model blocks it used."""
    v = addon_version(r.get("addon_version"))
    return v is not None and bool(r.get("model_versions"))


def _gear(conn) -> set:
    return vb._gear_items(conn)


def _day(t: int) -> int:
    return int(t) // 86400


# -- the Decision Journal funnel ---------------------------------------------------------------
J_STEPS = ("post_decisions", "forecast_recorded", "model_version_recorded",
           "temporal_provenance", "recommendation_recorded", "action_compatible",
           "execution_not_contradicted", "one_consistent_post", "no_conflict",
           "target_b_listing", "mature", "outcome_complete_unambiguous",
           "event_decided_without_timing_uncertainty")


def _provenance_ok(r: dict) -> bool:
    at = r["at"]
    comp, pub, loaded = r.get("data_computed_at"), r.get("data_published_at"), \
        r.get("data_loaded_at")
    snap, rec_at = r.get("data_snapshot_at"), r.get("rec_at")
    if comp is None or pub is None or not comp <= pub <= at:
        return False
    if loaded is not None and not pub <= loaded <= at:
        return False
    if snap is not None and snap > comp:
        return False
    return rec_at is None or rec_at <= at


def journal_funnel(conn, region: str, times: dict, gear: set | None = None) -> dict:
    """Per horizon x family, step by step (J_STEPS); the observations that
    pass every step but the last carry their outcome (timing-uncertain ones
    kept with bounds). Decisions with no recorded chance have no horizon:
    they are counted under 'no_forecast'."""
    cut, avail = times["outcome_event_cutoff"], times["evidence_available_by"]
    gear = _gear(conn) if gear is None else gear
    book = acc.Book(conn, region, cut, avail)
    post_of: dict = defaultdict(list)
    for p in book.posts:
        if p.decision_id:
            post_of[p.decision_id].append(p)
    from . import decisionjournal
    conflicts = decisionjournal.decision_conflicts(conn, region)
    funnel: dict = defaultdict(lambda: {k: 0 for k in J_STEPS})
    states: dict = defaultdict(lambda: defaultdict(int))
    obs: list = []
    no_forecast = 0
    exec_confirmed: dict = defaultdict(int)
    rows = acc._rows(conn, "SELECT * FROM dj_decision WHERE region=? AND at <= ? AND"
                     " imported_at <= ? AND action IN ('POST', 'OVERRIDE') ORDER BY"
                     " decision_id", (region, cut, avail))
    for r in rows:
        c, h = r.get("shown_chance"), r.get("shown_chance_h")
        if c is None or h is None or not 0 <= c <= 1:
            no_forecast += 1
            continue
        h = int(h)
        is_gear = r["item_id"] in gear or bool(r.get("suffix"))
        key = f"{h}h|general_full_stack" + ("|gear_item" if is_gear else "")
        f = funnel[key]
        f["post_decisions"] += 1
        f["forecast_recorded"] += 1
        if not version_recorded(r):
            continue
        f["model_version_recorded"] += 1
        if not _provenance_ok(r):
            continue
        f["temporal_provenance"] += 1
        if r.get("rec_kind") != "POST" or r.get("rec_price") is None:
            continue
        f["recommendation_recorded"] += 1
        aq, ad = r.get("action_qty"), r.get("action_duration_h")
        if not (r["action"] == "POST" and r.get("action_price") == r["rec_price"]
                and aq is not None and ad is not None and ad >= h
                and (r.get("rec_qty") is None or aq == r["rec_qty"])
                and (r.get("rec_duration_h") is None or ad == r["rec_duration_h"])):
            continue
        f["action_compatible"] += 1
        if r.get("exec_status") in ("not_sent", "call_failed", "failed") \
                or r.get("exec_compatible") == 0:
            continue
        f["execution_not_contradicted"] += 1
        if r.get("exec_status") == "confirmed":
            exec_confirmed[key] += 1
        found = post_of.get(r["decision_id"], [])
        if len(found) != 1 or r.get("link_method") in ("ambiguous", "none", "not_sent"):
            continue
        p = found[0]
        if (p.unit_price, p.quantity, p.duration_h) != (r["action_price"], aq, ad):
            continue
        f["one_consistent_post"] += 1
        if r["decision_id"] in conflicts:
            continue
        f["no_conflict"] += 1
        if p.duration_h is None or p.duration_h < h:
            continue
        f["target_b_listing"] += 1
        if r["at"] + (h + oc.MATURE_H) * 3600 > cut:
            continue
        f["mature"] += 1
        o = observation(book, p)
        res = target_b(o, h)
        states[key][res["state"]] += 1
        if res["value"] is None:
            continue
        f["outcome_complete_unambiguous"] += 1
        if res["state"] != "timing_uncertain":
            f["event_decided_without_timing_uncertainty"] += 1
        obs.append({"key": key, "horizon": h, "family": "general_full_stack",
                    "gear_item": is_gear, "forecast": float(c), "value": res["value"],
                    "lo": res["lo"], "hi": res["hi"], "state": res["state"],
                    "any_unit": res["any_unit"], "semantics_disagree": res["semantics_disagree"],
                    "timing": timing_sensitivity(o, h), "item": r["item_id"],
                    "variant": f"{r['item_id']}:{r.get('suffix') or ''}", "day": _day(r["at"]),
                    "at": r["at"], "holdout": vb.holdout(r["item_id"], r.get("suffix") or ""),
                    "recorded": True, "decision": r["decision_id"]})
    for h in HORIZONS:          # Track D: never recorded, by construction
        funnel[f"{h}h|gear_variant"]
    return {"steps": list(J_STEPS),
            "funnel": {k: funnel[k] for k in sorted(funnel)},
            "outcome_states": {k: dict(sorted(v.items())) for k, v in sorted(states.items())},
            "execution_confirmed": dict(sorted(exec_confirmed.items())),
            "post_decisions_without_forecast": no_forecast,
            "post_decisions": len(rows),
            "clusters": clusters(obs), "_obs": obs}


def clusters(obs: list) -> dict:
    """Items, variants and days per stratum, the largest item's share and
    the item ICC of the (decided) events."""
    by: dict = defaultdict(list)
    for x in obs:
        by[x["key"]].append(x)
    out = {}
    for k, xs in sorted(by.items()):
        items: dict = defaultdict(list)
        for x in xs:
            if x["state"] != "timing_uncertain":
                items[x["item"]].append(x["value"])
        counts: dict = defaultdict(int)
        for x in xs:
            counts[x["item"]] += 1
        rho = vb.icc(items)
        out[k] = {"observations": len(xs), "items": len({x["item"] for x in xs}),
                  "variants": len({x["variant"] for x in xs}),
                  "days": len({x["day"] for x in xs}),
                  "largest_item_share": round(max(counts.values()) / len(xs), 4),
                  "item_icc": None if rho is None else round(rho, 4),
                  "design_effect": round(vb.deff(list(counts.values()), rho), 4)}
    return out


# -- the legacy recorded forecasts (exploratory only) ------------------------------------------
L_STEPS = ("posts", "rec_journal_row_in_24h", "price_within_2pct", "target_b_listing",
           "mature", "outcome_complete_unambiguous", "event_decided_without_timing_uncertainty")
LEGACY_H = 8
LEGACY_STATUS = ("exploratory: heuristic forecast-to-post link, model version and stack basis"
                 " unknown, forecast time = statistics time (export time not stored), data"
                 " already examined in PRs 10A-10F; never confirmatory")


def _sell_within(conn, region: str) -> dict:
    out = {}
    for row in acc._rows(conn, "SELECT character, posted_at, item_id, suffix, quantity,"
                         " unit_price, sell_within, app_price FROM my_posts WHERE region=?",
                         (region,)):
        out[(row["character"], row["posted_at"], row["item_id"], row["suffix"] or "",
             row["quantity"], row["unit_price"])] = (row["sell_within"], row["app_price"])
    return out


def legacy_funnel(conn, region: str, times: dict, gear: set | None = None) -> dict:
    cut, avail = times["outcome_event_cutoff"], times["evidence_available_by"]
    gear = _gear(conn) if gear is None else gear
    book = acc.Book(conn, region, cut, avail)
    sw = _sell_within(conn, region)
    f = {k: 0 for k in L_STEPS}
    states: dict = defaultdict(int)
    obs = []
    app_price_equal = 0
    for p in sorted(book.posts, key=lambda q: q.key):
        f["posts"] += 1
        try:
            row = conn.execute(
                "SELECT rec_price, rec_prob_8h, at FROM rec_journal WHERE region=? AND"
                " item_id=? AND suffix=? AND at <= ? AND at >= ? ORDER BY at DESC LIMIT 1",
                (region, p.item_id, p.suffix or "", p.posted_at,
                 p.posted_at - 86400)).fetchone()
        except sqlite3.OperationalError:
            row = None
        if not row or row[0] is None or row[1] is None:
            continue
        f["rec_journal_row_in_24h"] += 1
        from .ownresults import JOURNAL_MATCH
        if abs(p.unit_price - row[0]) > JOURNAL_MATCH * row[0]:
            continue
        f["price_within_2pct"] += 1
        within, app = sw.get((p.character, p.posted_at, p.item_id, p.suffix or "", p.quantity,
                              p.unit_price), (None, None))
        if app is not None and app == p.unit_price:
            app_price_equal += 1
        if p.duration_h is None or p.duration_h < LEGACY_H:
            continue
        f["target_b_listing"] += 1
        if p.posted_at + (LEGACY_H + oc.MATURE_H) * 3600 > cut:
            continue
        f["mature"] += 1
        o = observation(book, p)
        res = target_b(o, LEGACY_H)
        states[res["state"]] += 1
        if res["value"] is None:
            continue
        f["outcome_complete_unambiguous"] += 1
        if res["state"] != "timing_uncertain":
            f["event_decided_without_timing_uncertainty"] += 1
        is_gear = p.item_id in gear or bool(p.suffix)
        obs.append({"key": f"{LEGACY_H}h|legacy" + ("|gear_item" if is_gear else ""),
                    "horizon": LEGACY_H, "family": "legacy_rec_journal", "gear_item": is_gear,
                    "forecast": float(row[1]), "value": res["value"], "lo": res["lo"],
                    "hi": res["hi"], "state": res["state"], "any_unit": res["any_unit"],
                    "semantics_disagree": res["semantics_disagree"],
                    "timing": timing_sensitivity(o, LEGACY_H), "item": p.item_id,
                    "variant": f"{p.item_id}:{p.suffix or ''}", "day": _day(p.posted_at),
                    "at": p.posted_at, "holdout": vb.holdout(p.item_id, p.suffix or ""),
                    "recorded": True, "forecast_age_h": round((p.posted_at - row[2]) / 3600, 2),
                    "sell_within": within})
    ages = sorted(x["forecast_age_h"] for x in obs)
    return {"status": LEGACY_STATUS, "horizon_h": LEGACY_H, "steps": list(L_STEPS),
            "funnel": f, "outcome_states": dict(sorted(states.items())),
            "posted_at_app_price": app_price_equal,
            "forecast_age_h": {"median": ages[len(ages) // 2] if ages else None,
                               "max": ages[-1] if ages else None},
            "clusters": clusters(obs), "_obs": obs}


# -- metrics -----------------------------------------------------------------------------------
def brier(pairs: list) -> float | None:
    return sum((c - e) ** 2 for c, e in pairs) / len(pairs) if pairs else None


def auc(pairs: list) -> float | None:
    """Mann-Whitney AUC with ties counted half."""
    pos = [c for c, e in pairs if e == 1]
    neg = [c for c, e in pairs if e == 0]
    if not pos or not neg:
        return None
    ranked = sorted([(c, 1) for c in pos] + [(c, 0) for c in neg])
    rank_sum, i = 0.0, 0
    while i < len(ranked):
        j = i
        while j < len(ranked) and ranked[j][0] == ranked[i][0]:
            j += 1
        avg = (i + 1 + j) / 2
        rank_sum += avg * sum(1 for k in range(i, j) if ranked[k][1] == 1)
        i = j
    return (rank_sum - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg))


def reliability(pairs: list, max_bins: int = 10, min_per_bin: int = 30) -> dict:
    """Equal-count bins (at most max_bins, at least min_per_bin each); ECE
    only with at least 5 bins (PREREGISTRATION)."""
    n = len(pairs)
    k = min(max_bins, n // min_per_bin)
    if k < 1:
        return {"bins": [], "ece": None, "note": f"fewer than {min_per_bin} observations"}
    srt = sorted(pairs)
    bins = []
    for b in range(k):
        part = srt[b * n // k:(b + 1) * n // k]
        bins.append({"n": len(part), "mean_forecast": round(sum(c for c, _ in part) / len(part),
                                                            4),
                     "event_rate": round(sum(e for _, e in part) / len(part), 4)})
    ece = sum(b["n"] * abs(b["mean_forecast"] - b["event_rate"]) for b in bins) / n
    return {"bins": bins, "ece": round(ece, 4) if k >= 5 else None,
            "note": None if k >= 5 else "fewer than 5 bins: ECE not reported"}


def _boot(xs: list, stat, draws: int = BOOTSTRAP, seed: int = SEED) -> list | None:
    groups: dict = defaultdict(list)
    for x in xs:
        groups[x["item"]].append((x["forecast"], x["value"]))
    gs = [groups[k] for k in sorted(groups)]
    if len(gs) < vb.MIN_CLUSTERS:
        return None
    rng = random.Random(seed)
    vals = []
    for _ in range(draws):
        pick = [p for _ in gs for p in gs[rng.randrange(len(gs))]]
        vals.append(stat(pick))
    vals.sort()
    return [round(vals[int(0.025 * draws)], 4), round(vals[int(0.975 * draws) - 1], 4)]


def _citl(pairs):
    return sum(c for c, _ in pairs) / len(pairs) - sum(e for _, e in pairs) / len(pairs)


def metrics(xs: list) -> dict:
    """The preregistered metrics of one stratum (no minimum checked here:
    evaluate() decides whether they may be read as confirmatory)."""
    pairs = [(x["forecast"], x["value"]) for x in xs]
    if not pairs:
        return {"n": 0}
    lo = [(x["forecast"], x["lo"]) for x in xs]
    hi = [(x["forecast"], x["hi"]) for x in xs]
    any_unit = [(x["forecast"], x["any_unit"]) for x in xs if x["any_unit"] is not None]
    timing = {}
    for lag in sb.TIMING_LAGS:
        k = f"{lag:g}h"
        timing[k] = sum(1 for x in xs if x["timing"][k] is None)
    events = sum(int(e) for _, e in pairs)
    b_any, area = brier(any_unit), auc(pairs)
    return {"n": len(pairs), "events": events, "non_events": len(pairs) - events,
            "mean_forecast": round(sum(c for c, _ in pairs) / len(pairs), 4),
            "event_rate": round(events / len(pairs), 4),
            "brier": round(brier(pairs) or 0, 4),
            "brier_ci_items": _boot(xs, brier),
            "calibration_in_the_large": round(_citl(pairs), 4),
            "citl_ci_items": _boot(xs, _citl),
            "brier_bounds_timing": [round(min(brier(lo) or 0, brier(hi) or 0), 4),
                                    round(max(brier(lo) or 0, brier(hi) or 0), 4)],
            "brier_any_unit": round(b_any, 4) if b_any is not None else None,
            "semantics_disagree": sum(1 for x in xs if x["semantics_disagree"]),
            "timing_uncertain_by_lag": timing,
            "reliability": reliability(pairs),
            "auc": round(area, 4) if area is not None else None}


# -- readiness and requirements ----------------------------------------------------------------
def requirements(clus: dict, n_eligible: int, weeks_observed: float | None) -> dict:
    """What one stratum still needs: observations (with the design effect),
    items, days; and the weeks at the observed rate (None: no rate)."""
    m = PREREGISTRATION["minimum_sample"]
    d = (clus or {}).get("design_effect") or 1.0
    need = math.ceil(m["per_stratum"] * max(1.0, d))
    rate = n_eligible / weeks_observed if weeks_observed else None
    missing = max(0, need - n_eligible)
    return {"needed_observations": need, "eligible": n_eligible, "missing": missing,
            "design_effect": d,
            "items": {"have": (clus or {}).get("items", 0), "need": m["items"]},
            "days": {"have": (clus or {}).get("days", 0), "need": m["days"]},
            "eligible_per_week": round(rate, 2) if rate else None,
            "weeks_to_minimum": (math.ceil(missing / rate) if rate and missing
                                 else (0 if not missing else None))}


def prospective(conn, region: str, cut: int) -> dict:
    """The journal's prospective observations: dates, addon versions, the
    horizons recorded, and operational acceptance (validationbaseline)."""
    rows = acc._rows(conn, "SELECT at, addon_version, shown_chance, shown_chance_h, action"
                     " FROM dj_decision WHERE region=? AND at <= ?", (region, cut))
    v2 = [r for r in rows if (addon_version(r["addon_version"]) or (0,)) >= JOURNAL_MIN_ADDON]
    ats = sorted(r["at"] for r in v2)
    span_days = (ats[-1] - ats[0]) / 86400 if len(ats) > 1 else 0.0
    by_h: dict = defaultdict(int)
    for r in v2:
        if r["shown_chance"] is not None and r["action"] in ("POST", "OVERRIDE"):
            by_h[int(r["shown_chance_h"] or 0)] += 1
    versions: dict = defaultdict(int)
    for r in rows:
        versions[str(r["addon_version"])] += 1
    return {"decisions": len(rows), "decisions_journal_v2": len(v2),
            "first": ats[0] if ats else None, "last": ats[-1] if ats else None,
            "span_days": round(span_days, 2),
            "weeks_observed": round(span_days / 7, 3) if span_days else None,
            "addon_versions": dict(sorted(versions.items())),
            "post_decisions_with_chance_by_horizon_h": dict(sorted(by_h.items())),
            "confirmatory_start_not_before": PREREG_NOT_BEFORE,
            "operationally_accepted": vb.JOURNAL_OPERATIONALLY_ACCEPTED,
            "note": "observations before the confirmatory start are exploratory; a later"
                    " backup adds evidence only when its decisions pass the funnel"}


def horizon_usage(conn, region: str) -> dict:
    """The 'Sell within' of the posts: the journal records one chance per
    decision, at that horizon only, so it sets which horizons can fill."""
    rows = acc._rows(conn, "SELECT sell_within, COUNT(*) n FROM my_posts WHERE region=?"
                     " GROUP BY sell_within", (region,))
    total = sum(r["n"] for r in rows) or 0
    return {"posts": total,
            "by_sell_within_h": {str(r["sell_within"]): r["n"] for r in rows},
            "share": {str(r["sell_within"]): round(r["n"] / total, 4) for r in rows}
            if total else {}}


def planning_projection(conn, region: str) -> dict:
    """A planning estimate per horizon (never evidence): posts a week that
    the journal COULD record with a chance at h, from the posts of the
    backup (price = the app's price, 'Sell within' = h, listing >= h). The
    quantity basis is not stored on posts, so the rate is an upper bound
    and the weeks a lower bound."""
    rows = acc._rows(conn, "SELECT posted_at, unit_price, app_price, sell_within, duration_h"
                     " FROM my_posts WHERE region=?", (region,))
    if len(rows) < 2:
        return {"posts": len(rows), "by_horizon_h": {}, "note": "too few posts"}
    weeks = (max(r["posted_at"] for r in rows) - min(r["posted_at"] for r in rows)) / 86400 / 7
    need = PREREGISTRATION["minimum_sample"]["per_stratum"]
    out = {}
    for h in HORIZONS:
        k = sum(1 for r in rows if r["sell_within"] == h and r["app_price"] is not None
                and r["unit_price"] == r["app_price"] and (r["duration_h"] or 0) >= h)
        rate = k / weeks if weeks else None
        out[h] = {"recordable_posts": k, "per_week_upper_bound": round(rate, 2) if rate else 0,
                  "weeks_to_minimum_lower_bound": math.ceil(need / rate) if rate else None}
    return {"posts": len(rows), "weeks_of_posts": round(weeks, 2), "by_horizon_h": out,
            "note": "upper bound of recordable forecasts: quantity basis, maturity, linking"
                    " and completeness losses not applied"}


# -- the fail-closed evaluation ----------------------------------------------------------------
def evaluate(obs: list, *, confirmatory_from: int | None, cutoff: int,
             reference: list | None = None, prereg_hash: str | None = None,
             operationally_accepted: bool | None = None) -> dict:
    """Score recorded forecasts per stratum, only when every preregistered
    condition holds; otherwise 'not_evaluable' with every reason. reference:
    exploratory observations for the base rate (embargoed)."""
    reasons_all = []
    if prereg_hash != prereg_sha256():
        reasons_all.append("preregistration hash differs from the frozen design")
    if confirmatory_from is None or confirmatory_from < PREREG_NOT_BEFORE:
        reasons_all.append("no valid confirmatory start (set at approval, not before"
                           f" {PREREG_NOT_BEFORE})")
    accepted = vb.JOURNAL_OPERATIONALLY_ACCEPTED if operationally_accepted is None \
        else operationally_accepted
    if not accepted:
        reasons_all.append("the Decision Journal is not operationally accepted")
    m = PREREGISTRATION["minimum_sample"]
    by: dict = defaultdict(list)
    for x in obs:
        by[x["key"]].append(x)
    strata = {}
    for key in sorted(by):
        xs = by[key]
        reasons = list(reasons_all)
        if any(not x.get("recorded") for x in xs):
            reasons.append("reconstructed forecasts present")
        if confirmatory_from is not None and any(x["at"] < confirmatory_from for x in xs):
            reasons.append("observations before the confirmatory start")
        if any(x["at"] + (x["horizon"] + oc.MATURE_H) * 3600 > cutoff for x in xs):
            reasons.append("immature observations")
        clus = clusters(xs).get(key, {})
        need = math.ceil(m["per_stratum"] * max(1.0, clus.get("design_effect") or 1.0))
        if len(xs) < need:
            reasons.append(f"{len(xs)} observations < {need}")
        if clus.get("items", 0) < m["items"]:
            reasons.append(f"{clus.get('items', 0)} items < {m['items']}")
        if clus.get("days", 0) < m["days"]:
            reasons.append(f"{clus.get('days', 0)} days < {m['days']}")
        if (clus.get("largest_item_share") or 0) > m["max_item_share"]:
            reasons.append("one item above the maximum share")
        unc = sum(1 for x in xs if x["state"] == "timing_uncertain") / len(xs)
        if unc > m["max_timing_uncertain_share"]:
            reasons.append(f"timing-uncertain share {unc:.2f} above"
                           f" {m['max_timing_uncertain_share']}")
        ev = sum(int(x["value"]) for x in xs)
        if ev < m["events"] or len(xs) - ev < m["non_events"]:
            reasons.append("too few events or non-events")
        if reasons:
            strata[key] = {"status": "not_evaluable", "reasons": reasons, "n": len(xs)}
            continue
        res = metrics(xs)
        base = None
        if reference and confirmatory_from is not None:
            ref = [y for y in reference if y["key"] == key
                   and y["at"] + (y["horizon"] + oc.MATURE_H) * 3600 < confirmatory_from]
            if ref:
                base = sum(y["value"] for y in ref) / len(ref)
        if base is not None:
            bref = brier([(base, x["value"]) for x in xs]) or 0
            res["brier_skill_vs_exploratory_base_rate"] = round(1 - res["brier"] / bref, 4) \
                if bref else None
        strata[key] = {"status": "evaluated", "metrics": res}
    return {"preregistration_sha256": prereg_sha256(), "strata": strata,
            "status": "evaluated" if strata and all(
                s["status"] == "evaluated" for s in strata.values()) else "not_evaluable",
            "global_reasons": reasons_all,
            "note": "no correction is chosen on these observations"}


# -- the report ----------------------------------------------------------------------------------
def track_status(jf: dict, evaluation: dict, review: dict) -> dict:
    general = {k: v for k, v in jf["funnel"].items() if "general" in k}
    eligible = sum(v["outcome_complete_unambiguous"] for v in general.values())
    return {
        "A": {"status": "not_evaluable", "why": "no independent truth set of market events;"
              f" {len(review['proposing_changes'])} Reconfigure rules propose changes without"
              " evidence this gate accepts"},
        "B": {"status": "not_evaluable", "why": "no identified market sales beyond the API"
              " pictures; D1 neutral, D4 off (reports 25, 25A)"},
        "C": {"status": evaluation["status"], "eligible_observations": eligible,
              "why": "see funnel and evaluation reasons"},
        "D": {"status": "not_evaluable", "why": "gear variant chances are never recorded per"
              " decision (Data.ChanceFor); a recorded gear forecast is needed first"},
        "E": {"status": "not_evaluable", "why": "economic champion not built, costs not linked,"
              " journal not operationally accepted (validationbaseline.readiness_10h)"}}


def compute(conn, region: str, times: dict, backup: dict | None = None) -> dict:
    gear = _gear(conn)
    cut = times["outcome_event_cutoff"]
    jf = journal_funnel(conn, region, times, gear)
    lf = legacy_funnel(conn, region, times, gear)
    pro = prospective(conn, region, cut)
    usage = horizon_usage(conn, region)
    jobs, lobs = jf.pop("_obs"), lf.pop("_obs")
    by: dict = defaultdict(list)
    for x in jobs:
        by[x["key"]].append(x)
    reqs = {}
    for key in sorted(set(jf["funnel"]) | set(by)):
        reqs[key] = requirements(jf["clusters"].get(key), len(by.get(key, [])),
                                 pro["weeks_observed"])
        if key.endswith("gear_variant"):
            reqs[key]["blocked"] = "never recorded: no amount of time fills it"
    lby: dict = defaultdict(list)
    for x in lobs:
        lby[x["key"]].append(x)
    span = (max(x["at"] for x in lobs) - min(x["at"] for x in lobs)) / 86400 / 7 \
        if len(lobs) > 1 else None
    legacy_proj = {k: requirements(lf["clusters"].get(k), len(v), span)
                   for k, v in sorted(lby.items())}
    evaluation = evaluate(jobs, confirmatory_from=None, cutoff=cut,
                          prereg_hash=prereg_sha256())
    review = reconfigure_review()
    report: dict = {
        "header": {"readiness_version": READINESS_VERSION, "semantics_version": SEMANTICS_VERSION,
                   "region": region, "times": times,
                   "preregistration_sha256": prereg_sha256(), "backup": backup},
        "semantics": {"forecast": FORECAST_SEMANTICS, "outcome": OUTCOME_RULES},
        "tracks": TRACKS,
        "track_status": track_status(jf, evaluation, review),
        "reconfigure_review": review,
        "journal": jf,
        "legacy_exploratory": {**lf, "metrics": {k: metrics(v) for k, v in sorted(lby.items())},
                               "projection_if_journal_matched_legacy_rate": legacy_proj},
        "prospective": pro, "horizon_usage": usage,
        "planning_projection": planning_projection(conn, region),
        "requirements": reqs,
        "evaluation": evaluation,
        "gate": {"ready": evaluation["status"] == "evaluated",
                 "fitting": "pending: no model is fitted, no correction chosen",
                 "confirmatory_evaluation": "pending until every stratum is evaluable"}}
    report["header"]["report_sha256"] = sha256(canonical(report))
    return report


def run(folder: Path, stamp: str, work: Path, out: Path, settings: dict | None = None,
        keep_copy: bool = False) -> dict:
    folder, work, out = Path(folder), Path(work), Path(out)
    for a, b in ((folder, work), (folder, out)):
        if ci._overlap(a, b):
            raise ReadinessError(f"{b} may not overlap the backup folder")
    if out.exists() and any(out.iterdir()):
        raise ReadinessError(f"{out} is not empty: never written over")
    files = ci.source_files(folder, stamp)
    work.mkdir(parents=True, exist_ok=True)
    copy = work / f"readiness10g-{stamp}"
    if copy.exists():
        raise ReadinessError(f"{copy} exists: remove it first")
    copy.mkdir()
    (copy / ci.COPY_MARKER).write_text("readiness10g\n")
    try:
        history = ci.make_copy(folder, stamp, copy, files)
        ci.migrate_copy(history)
        conn = ci.connect_copy(history)
        try:
            stored = ci.stored_run(conn, REGION, settings)
            rep = compute(conn, REGION, vb.times_of(stored["now"]),
                          {"stamp": stamp, "files": files})
        finally:
            conn.close()
    finally:
        if not keep_copy:
            shutil.rmtree(copy, ignore_errors=True)
    out.mkdir(parents=True, exist_ok=True)
    (out / "readiness.json").write_text(json.dumps(rep, indent=1, sort_keys=True, default=str),
                                        encoding="utf-8")
    (out / "preregistration.json").write_text(
        json.dumps({"sha256": prereg_sha256(), "design": PREREGISTRATION}, indent=1,
                   sort_keys=True), encoding="utf-8")
    return rep


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("backups")
    ap.add_argument("stamp")
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--settings", help="a JSON file of the statistics settings (when the"
                                       " backup does not record them)")
    args = ap.parse_args(argv)
    try:
        settings = (json.loads(Path(args.settings).read_text(encoding="utf-8"))
                    if args.settings else None)
        rep = run(Path(args.backups), args.stamp, Path(args.work), Path(args.out), settings)
    except (ReadinessError, ci.ImpactError, sqlite3.Error) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({"report_sha256": rep["header"]["report_sha256"],
                      "ready": rep["gate"]["ready"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
