"""PR 10G: forecast validation readiness gate (docs/audit/26).

Can the probabilities the app showed be checked against the events they
claim? This module answers that before any model is fitted or recalibrated:

* the versioned semantics of every recorded forecast and of its outcome
  (FORECAST_SEMANTICS, OUTCOME_RULES): target B, full stack, per horizon;
* what each version of the Decision Journal can and cannot record
  (JOURNAL_HISTORY, INSTRUMENTS);
* five tracks kept apart (TRACKS, A-E), each with its own estimand, evidence
  and metrics; Track A also reviews the Reconfigure advice
  (RECONFIGURE_REVIEW);
* per decision, historical compatibility (a lenient funnel) kept apart from
  strict confirmatory eligibility (every reason counted), per horizon and
  model family (journal_funnel), with clusters by item, variant and day;
* outcomes identified from the evidence alone (unconditional bounds), with
  the sale-to-mail lags as conditional sensitivities (identify);
* the legacy recorded forecasts (rec_journal, 8 h, heuristic link) as an
  EXPLORATORY, descriptive funnel only (legacy_funnel);
* the prospective observation dates and the evidence still missing
  (prospective, requirements, planning_projection);
* the preregistered evaluation design (PREREGISTRATION, its hash pinned in
  PREREG_DESIGN_SHA256 and in an approval manifest) and a fail-closed
  evaluation of recorded forecasts (evaluate).

Nothing here fits, recalibrates or activates anything. Offline only, on a
migrated throwaway copy of a backup (run): the live databases are never
opened, and the backup files are checked unchanged after the run.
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
from . import pitbacktest
from . import selectionbias as sb
from . import validationbaseline as vb

READINESS_VERSION = 4
SEMANTICS_VERSION = "10g-semantics-v2"
REGION = "eu"
HORIZONS = (2, 8, 24)
FAMILIES = ("general_full_stack", "gear_variant")
PREREG_NOT_BEFORE = 1797465600     # 2026-12-17 00:00 UTC: no confirmatory decision before
LAGS_H = (1.0, 2.0, 4.0, 8.0)      # CONDITIONAL sale-to-mail lag sensitivities (assumed)
POST_WINDOW_S = 300                # a post logged within this after its decision click
SEED = 20261216
BOOTSTRAP = 2000
MIN_COVERAGE = 0.95                # valid bootstrap draws below this share: no interval
PLANNING_RHO = (0.02, 0.05, 0.10)  # planning ICCs when the design effect is unidentified


class ReadinessError(Exception):
    """A backup, work folder, manifest or output the tool refuses to use."""


# -- the journal's history and what each version can record (review §2, P0-86) -----------------
JOURNAL_HISTORY = {
    1: {"addon": "2.8.0", "pr": "PR 6",
        "introduced": "the prospective Decision Journal: one record per post made from the"
                      " Price Broker tab, the shown chance (p / ph), the recommendation, the"
                      " action, the data times (ta ts tc tp tl), model versions (mv), the"
                      " explicit post link and execution records"},
    2: {"addon": "2.10.0", "pr": "PR 8",
        "introduced": "record version 2: broader decision coverage (every opportunity ends"
                      " with one record: POST / OVERRIDE / VENDOR / DISENCHANT / WAIT / NONE /"
                      " UNRESOLVED), evidence class and units"}}
JOURNAL_MIN_ADDON = (2, 8, 0)      # the journal exists from here (record version 1)
# What a confirmatory forecast observation needs from the instrument.
CONFIRMATORY_REQUIRES = ("forecast_value", "forecast_horizon", "forecast_source",
                         "forecast_quantity_basis", "model_versions", "provenance_times",
                         "explicit_post_link", "execution_records")
_V1 = ("forecast_value", "forecast_horizon", "model_versions", "provenance_times",
       "explicit_post_link", "execution_records")
_NOT_RECORDED = ["forecast_source (cs: model family and sub-source)",
                 "forecast_quantity_basis (Data.ChanceQuantity)",
                 "forecasts at the other horizons", "actual-action forecasts",
                 "gear variant forecasts"]
INSTRUMENTS = {1: {"provides": _V1, "not_recorded": _NOT_RECORDED},
               2: {"provides": _V1, "not_recorded": _NOT_RECORDED}}


def instrument_gaps(journal_version) -> list[str]:
    """What a record of this version cannot provide for confirmatory use
    (an unknown version provides nothing that can be trusted)."""
    try:
        inst = INSTRUMENTS.get(int(journal_version))
    except (TypeError, ValueError):
        inst = None
    if inst is None:
        return ["unknown_record_version"]
    return [k for k in CONFIRMATORY_REQUIRES if k not in inst["provides"]]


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
        "forecast_kinds": {
            "recommendation_as_executed": "action POST: the recommendation's forecast, and"
                                          " the action is the recommendation",
            "recommendation_terms_override": "action OVERRIDE at the recommended price and"
                                             " quantity: the shown chance is still the"
                                             " recommendation's forecast",
            "actual_action": "a forecast at the action's own terms: never recorded"},
        "family_recorded": False,
        "family_note": "the chance source (cs) is not written in the decision record:"
                       " the family is INFERRED for compatibility (Data.ChanceFor never"
                       " returns a gear variant chance); confirmatory use requires it"
                       " recorded"},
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
    "unit": "full: every posted unit sold within h, matching the forecast's event; 'any"
            " unit' is computed as a semantics sensitivity and disagreements are counted",
    "sale_time_evidence": "a sale took place after the posting and at or before its mail,"
                          " and never after its listing ended (a sale mailed after the"
                          " contracted end happened within the listing); no transaction"
                          " timestamp is made up",
    "primary_identification": "UNCONDITIONAL: an event is identified when every sale mail"
                              " arrived by h; a non-event when a unit never sold (expired,"
                              " or cancelled after h); a full sale with a mail after h is"
                              " timing-uncertain (unidentified, never a failure), bounded by"
                              " 0 and 1",
    "conditional_sensitivities": "sale-to-mail lags of 1, 2, 4 and 8 h are ASSUMPTIONS, not"
                                 " established bounds: reported apart, never the primary"
                                 " rule",
    "cancellation": "a cancellation took place at or before its return mail. Cancelled by h"
                    " (mail by h) without every unit sold: censored. Mail after h: the"
                    " cancellation may be before or after h, so the censoring is timing-"
                    "uncertain. Censoring may be informative (a listing is cancelled when"
                    " it is not selling): every censored case is reported, and a"
                    " sensitivity scores them as failures",
    "identity": "an ambiguous mail-to-post identity is never an outcome; confirmed API"
                " identity is NOT required (the forecast-to-post link and the mail-to-post"
                " link are established independently)",
    "completeness": "a non-event needs a complete outcome (every unit resolved); an event"
                    " is identified by its sale mails alone",
    "maturity": "decision time + h + outcomes.MATURE_H (24 h) <= the evidence event cutoff,"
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
# "changes": what each rule's Reconfigure window proposed before 17-12-2026. Since
# then (report 39 §10, G1) the economic and calibration rules propose nothing and
# show "What would settle this?"; only the data / operational rule proposes changes.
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
        "changes": ["the winning variant's settings (chance aimed at, undercut, bait skip,"
                    " floors)"],
        "kind": "economic policy",
        "rests_on": "one day's replay of a few hundred moments, best of several variants",
        "concern": "winner of several comparisons on one day (selection, no CI, replayed on"
                   " the data that chose it), with today's inputs and the Python engine"
                   " rather than the deployed Lua rules",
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
        "concern": "operational: changes timing inputs, not a probability or a price"
                   " policy; reviewed separately from the economic and calibration rules",
        "evidence_before_any_change": "repeated lag measurements outside the usual range",
        "track": "B"},
    "promised": {
        "changes": ["own_weight", "recalibrate_on_own_results", "sell_target", "objective"],
        "kind": "calibration + economic policy",
        "rests_on": "promised vs achieved on own posts (rec_journal 2 % heuristic link,"
                    " production target C)",
        "concern": "target C mixes short listings (10D: the 24 h gap is mostly selection),"
                   " mail-time outcomes and an unknown model version; the chance aimed at"
                   " and the objective change prices, not the calibration",
        "evidence_before_any_change": "Track C confirmatory miscalibration on target B with a"
                                      " CI; Track E for the chance aimed at and the objective",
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
            "economic_or_calibration_proposals": sorted(
                k for k, v in RECONFIGURE_REVIEW.items()
                if v["changes"] and v["kind"] != "data / operational"),
            "operational_proposals": sorted(
                k for k, v in RECONFIGURE_REVIEW.items()
                if v["changes"] and v["kind"] == "data / operational"),
            "finding": "no rule that proposes a calibration or economic change rests on"
                       " evidence this gate accepts: until its track is evaluable its plan"
                       " should stay informational; the intrahour timing advice is an"
                       " operational data setting, reviewed separately, not an economic"
                       " policy change (proposal for 10G.2, nothing changed here)"}




# -- the preregistered design (frozen by its hash; changed only with a new version) ------------
PREREGISTRATION: dict = {
    "version": 4,
    "semantics_version": SEMANTICS_VERSION,
    "objective": "do recorded probabilities correspond to the events they claim, per horizon"
                 " and family, on a valid population; no correction is chosen on the"
                 " confirmatory data",
    "populations": {
        "primary": "journal POST decisions (recommendation_as_executed) that pass every"
                   " confirmatory eligibility check (CONFIRMATORY_CHECKS), made between the"
                   " approved start and the reading date",
        "strata": "horizon (2 / 8 / 24) x family; gear items with a general chance apart;"
                  " every stratum declared in the approval manifest is reported, also with"
                  " zero observations; never pooled",
        "separate": "recommendation_terms_override forecasts: their own population, never"
                    " pooled with the primary one",
        "exploratory": "every decision before the start, the legacy rec_journal forecasts, and"
                       " every backup examined in PRs 10A-10F",
        "cohorts": "before any scoring every observation is put in exactly one cohort:"
                   " exploratory (before the start), out_of_window (at or after the reading"
                   " date, immature, or without a horizon), incompatible (fails a"
                   " confirmatory eligibility check) or confirmatory; each count is reported"
                   " against the original denominator; only the confirmatory cohort is"
                   " scored, so old incompatible records never block a valid cohort, and an"
                   " invalid observation passed to the evaluation explicitly fails it",
        "test_contamination": "10G.2-C (contamination.py, 10g2c-contamination-2): before"
                              " any cohort, every journal decision is ordinary, test,"
                              " possibly_contaminated or unknown; identity (install, session)"
                              " before time; only ordinary decisions can be confirmatory"
                              " (check test_contamination; reasons test_activity,"
                              " possible_test_contamination, test_attribution_unknown);"
                              " ordinary means ESTABLISHED ordinary play: the decision's"
                              " session is in the stored Test Center evidence, closed by a"
                              " later stored session of the install, with no missing,"
                              " unreadable, conflicting or dropped record and no run with"
                              " lost control records; otherwise unknown; items named by a"
                              " run or bought in a test stay possibly contaminated (no carry"
                              " period); settings that differ from those before a run until"
                              " they return, and open runs that can change the game state"
                              " without naming an item, make decisions possibly"
                              " contaminated; decisions of addons without the Test Center"
                              " (before 2.11.0) are unknown; counts per class and per reason"
                              " against the original denominator; the classification is"
                              " derived, versioned and frozen with the reading's snapshot,"
                              " never written into the journal; journal v3 (10G.3) adds an"
                              " explicit test context",
        "forecast_identity": "decision | horizon | kind; one decision may carry several"
                             " horizons, but a forecast identity, or one post within one"
                             " stratum, appears at most once"},
    "outcome_rules": OUTCOME_RULES,
    "minimum_sample": {
        "per_stratum": 385,
        "rule": "estimation precision: a calibration rate within +-0.05 at p 0.5 (95 %),"
                " multiplied by the two-way design effect (items, days; unequal sizes);"
                " not the power of a paired Brier comparison",
        "items": 20, "days": 14, "max_item_share": 0.10,
        "max_timing_uncertain_share": 0.10, "events": 20, "non_events": 20},
    "metrics": {
        "primary": "Brier score of the recorded forecast on the identified outcomes"
                   " (brier_identified), reported apart from its full-population bounds"
                   " (brier_bounds_full: per-observation bounds over the timing-uncertain"
                   " ones)",
        "secondary": ["calibration-in-the-large: citl_identified on identified outcomes;"
                      " citl_bounds_full = mean forecast - event_rate_bounds_full (upper and"
                      " lower swapped), so it is consistent with the event-rate bounds",
                      "reliability table on equal-count bins (at most 10, at least 30 per"
                      " bin)", "ECE on those bins, reported only with at least 5 bins",
                      "AUC (discrimination), only with at least 20 events and 20 non-events",
                      "Brier skill against the exploratory base rate"],
        "intervals": "two-way bootstrap resampling items and days independently (2000"
                     " draws, seed fixed), reported only with at least 95 % valid draws;"
                     " item-only and day-only intervals as sensitivities",
        "bounds": "per observation: the smaller and the larger feasible squared error of an"
                  " unidentified outcome, then averaged; 'any unit' semantics; conditional"
                  " lags (state counts)",
        "cancellation_as_failure": "sensitivity on the compatible censored population: the"
                                   " primary population plus the censored cancellations"
                                   " (and censorings with uncertain timing) of the same"
                                   " stratum, every censored one scored as a non-event;"
                                   " Brier, event-rate and CITL bounds",
        "outputs": "PROTOCOL_OUTPUTS lists each preregistered output as implemented,"
                   " restricted, partial or not implemented"},
    "holdout": {
        "temporal": "confirmatory = decisions at or after the approved start and before the"
                    " reading date; the start is never before PREREG_NOT_BEFORE",
        "embargo": "an exploratory observation whose outcome window (decision + h + 24 h)"
                   " reaches the confirmatory start is dropped from the reference",
        "item_holdout": "the PR 10A frozen item split is reported as a secondary check"},
    "predictive_champion": "the recorded production forecast, as shown",
    "economic_champion": "NOT this protocol: the approved baseline trading policy of PR 10H",
    "challengers": "none fitted in 10G; a 10H challenger must be preregistered with its"
                   " training data (exploratory only) and the power of the paired Brier"
                   " comparison before the confirmatory window opens",
    "comparison_power": "paired Brier difference: (z 0.975 + z 0.8) x sd(differences) x"
                        " sqrt(deff / n); sd from exploratory data at the challenger's"
                        " preregistration, never assumed from the 385 precision reference",
    "approval": {
        "levels": "draft (approved false) / structurally_valid (every field and the pinned"
                  " hash correct) / independently_approved (structurally valid, its"
                  " acceptance document verified against its sha256 in the evidence folder,"
                  " and its manifest identity recorded in APPROVED_MANIFESTS by a reviewed"
                  " commit); only the last is evaluable",
        "identity": "sha256 of the complete canonical manifest (dates, versions, strata,"
                    " acceptance evidence); reported in every evaluation output",
        "model_versions": "allowed_model_versions must list explicit versions; an empty list"
                          " authorizes nothing",
        "caller_claims": "a name, hash or boolean supplied by a caller is never evidence"},
    "preflight": "blocking: the production temporal preflight must be ok and the evidence"
                 " must be available at or after the outcome event cutoff; a missing or"
                 " refused preflight makes the evaluation not evaluable",
    "not_evaluable_when": [
        "the approval manifest is missing, not approved, or its pinned hash differs",
        "the manifest identity is not recorded in APPROVED_MANIFESTS",
        "the acceptance document is missing, outside the evidence folder, or does not"
        " match its recorded sha256",
        "allowed_model_versions is empty",
        "the temporal preflight is missing or refused",
        "a forecast identity is missing or duplicated",
        "the operational acceptance evidence is missing or later than the start",
        "a stratum is below its minimum sample, items, days or class counts",
        "the design effect cannot be estimated (fewer than 2 clusters with variation)",
        "one item holds more than the maximum share",
        "timing-uncertain observations exceed the maximum share",
        "an observation is not confirmatory-eligible, duplicated, reconstructed, outside the"
        " window, immature, of an undeclared stratum or of a version the manifest does not"
        " allow",
        "valid bootstrap draws fall below 95 %"],
}


def canonical(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def prereg_sha256() -> str:
    return sha256(canonical(PREREGISTRATION))


# Pinned independently of the design above: a change to the design without a
# new version and a new pin fails the tests and every evaluation.
PREREG_DESIGN_SHA256 = "39814c84b9a7f85515a9a3f9b1c4103aab82ca9c111790cb1e1f0b407d889ce5"
MANIFEST_FILE = "10g_preregistration_v4.json"     # docs/audit/evidence


# -- outcome identification (review P0-87) -----------------------------------------------------
def _sale_window(t: float, cap: int | None, lag: float | None) -> tuple:
    """When one sale took place, as (earliest, latest) hours after posting:
    at or before its mail (t), never after the contracted end (cap). lag
    None: no assumption (earliest = the posting); lag L: an assumed
    sale-to-mail lag of at most L hours (a conditional sensitivity)."""
    hi = max(0.0, t)
    if cap is not None:
        hi = min(hi, float(cap))
    lo = 0.0 if lag is None else max(0.0, min(hi, t - lag))
    return lo, hi


def identify(o: sb.Obs, h: int, lag: float | None = None) -> dict:
    """The target B full-stack outcome at h. lag None = the primary,
    unconditional identification. state: event / non_event /
    timing_uncertain / censored_cancellation / censoring_timing_uncertain /
    listing_shorter_than_horizon / ambiguous_identity / outcome_incomplete.
    value None unless identified; lo / hi the feasible outcome range."""
    out: dict = {"state": None, "value": None, "lo": None, "hi": None}
    edge = sb.EDGE_H
    if o.ambiguous:
        out["state"] = "ambiguous_identity"
        return out
    if o.listing is None or o.listing < h - edge:
        out["state"] = "listing_shorter_than_horizon"
        return out
    cap = o.listing
    sold = sum(u for _t, u in o.sales)
    if o.quantity and sold >= o.quantity:
        ws = [_sale_window(t, cap, lag) for t, _u in o.sales]
        lo, hi = max(w[0] for w in ws), max(w[1] for w in ws)
        if hi <= h + edge:
            out.update(state="event", value=1.0, lo=1.0, hi=1.0)
        elif lo > h + edge:
            out.update(state="non_event", value=0.0, lo=0.0, hi=0.0)
        else:
            out.update(state="timing_uncertain", lo=0.0, hi=1.0)
        return out
    if not o.complete:
        out["state"] = "outcome_incomplete"
        return out
    if o.cancel_h is not None:
        c_hi = o.cancel_h
        c_lo = 0.0 if lag is None else max(0.0, c_hi - lag)
        if c_hi <= h - edge:
            out["state"] = "censored_cancellation"
        elif c_lo >= h - edge:
            out.update(state="non_event", value=0.0, lo=0.0, hi=0.0)
        else:
            out["state"] = "censoring_timing_uncertain"
        return out
    out.update(state="non_event", value=0.0, lo=0.0, hi=0.0)
    return out


def outcome_record(o: sb.Obs, h: int) -> dict:
    """The primary identification, the 'any unit' reading and the
    conditional lag sensitivities of one observation."""
    res = identify(o, h)
    anyv = sb.outcome(o, "B", h, "any") if res["state"] not in (
        "ambiguous_identity", "listing_shorter_than_horizon") else None
    res["any_unit"] = anyv
    res["semantics_disagree"] = (anyv is not None and res["value"] is not None
                                 and anyv != res["value"])
    res["by_lag"] = {f"{lag:g}h": identify(o, h, lag)["state"] for lag in LAGS_H}
    res["cancelled"] = o.cancel_h is not None
    return res


def observation(book: acc.Book, p: oc.Post) -> sb.Obs:
    """The evidence of a post in this reconciliation (selectionbias.Obs)."""
    links = [(mk, u) for _pk, mk, u, _m, _b in book.links.get(p.key, [])]
    s = sb.semantics(p, links, book.mail_of)
    return sb.Obs(p.key, "post", p.item_id, (p.item_id, p.suffix or ""), p.posted_at, 1.0,
                  p.quantity, p.duration_h, list(s["sales"]), s["end_h"], s["cancel_h"],
                  bool(s["complete"]), ambiguous=bool(book.ambiguous.get(p.key)))


# -- versions and provenance -------------------------------------------------------------------
def addon_version(text) -> tuple | None:
    try:
        v = tuple(int(x) for x in str(text).split(".")[:3])
    except (TypeError, ValueError):
        return None
    return v if len(v) == 3 else None


def version_recorded(r: dict) -> bool:
    """The decision names the addon and the exported model blocks it used."""
    return addon_version(r.get("addon_version")) is not None and bool(r.get("model_versions"))


PROVENANCE_ORDER = ("data_snapshot_at", "data_computed_at", "data_published_at",
                    "data_generated_at", "data_loaded_at", "rec_at", "at")


def provenance_partial(r: dict) -> bool:
    """Historical compatibility (PR 10A rule): computed <= published <= the
    decision; the other times checked only when present."""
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


def provenance_strict(r: dict) -> str | None:
    """Confirmatory: every time present and in order (newest statistics <=
    computed <= published <= file written <= loaded <= recommendation <=
    decision). None when sufficient, else the reason."""
    vals = [r.get(k) for k in PROVENANCE_ORDER]
    missing = [k for k, v in zip(PROVENANCE_ORDER, vals) if v is None]
    if missing:
        return "provenance_missing:" + ",".join(missing)
    ints = [int(v) for v in vals if v is not None]
    if any(a > b for a, b in zip(ints, ints[1:])):
        return "provenance_out_of_order"
    return None


def _person(name: str | None, realm: str | None = None) -> tuple:
    n, _sep, r = (name or "").partition("-")
    return n, (r or realm or "")


def identity_problems(r: dict, p: oc.Post) -> list[str]:
    """Decision vs post: character, market, item, suffix, quantity, duration,
    price and times. Unknown market or realm on either side is a problem for
    confirmatory use (cannot be checked)."""
    bad = []
    dn, dr = _person(r.get("character"))
    pn, pr = _person(p.character, p.realm)
    if dn != pn:
        bad.append("identity_character")
    if not dr or not pr:
        bad.append("identity_realm_unknown")
    elif dr != pr:
        bad.append("identity_realm")
    if r.get("market") is None or p.market is None:
        bad.append("identity_market_unknown")
    elif r["market"] != p.market:
        bad.append("identity_market")
    if r["item_id"] != p.item_id or (r.get("suffix") or "") != (p.suffix or ""):
        bad.append("identity_item")
    if (p.unit_price, p.quantity, p.duration_h) != (r.get("action_price"), r.get("action_qty"),
                                                    r.get("action_duration_h")):
        bad.append("identity_terms")
    if not r["at"] <= p.posted_at <= r["at"] + POST_WINDOW_S:
        bad.append("identity_time")
    if r.get("post_posted_at") is not None and r["post_posted_at"] != p.posted_at:
        bad.append("identity_post_time")
    return bad


def _gear(conn) -> set:
    return vb._gear_items(conn)


def _day(t: int) -> int:
    return int(t) // 86400


# -- the Decision Journal: historical compatibility vs confirmatory eligibility (P0-86) -------
H_STEPS = ("post_decisions", "forecast_recorded", "horizon_and_probability_valid",
           "model_version_recorded", "temporal_provenance_partial", "recommendation_recorded",
           "action_compatible", "execution_not_contradicted", "one_consistent_post",
           "no_conflict", "target_b_listing", "mature", "outcome_identified_or_bounded",
           "outcome_identified_unconditionally")
PRIMARY_STATES = ("event", "non_event", "timing_uncertain")
CENSORED_STATES = ("censored_cancellation", "censoring_timing_uncertain")
SCORABLE_STATES = PRIMARY_STATES + CENSORED_STATES
CONFIRMATORY_CHECKS = (
    "instrument", "test_contamination", "horizon_supported", "probability_finite", "model_version",
    "provenance_strict", "forecast_kind", "execution_confirmed", "execution_unambiguous",
    "explicit_link", "one_post", "identity", "no_journal_conflict", "no_import_collision",
    "availability_known", "target_b_listing", "mature", "outcome_identifiable")


def _executions(conn, region: str) -> dict:
    out: dict = defaultdict(int)
    try:
        for r in acc._rows(conn, "SELECT decision_id, COUNT(*) n FROM dj_execution WHERE"
                           " region=? AND result='confirmed' GROUP BY 1", (region,)):
            out[r["decision_id"]] = r["n"]
    except sqlite3.OperationalError:
        pass
    return out


def _collisions(conn, region: str) -> set:
    try:
        return {(c, at, item, q, unit) for c, at, item, q, unit in conn.execute(
            "SELECT character, posted_at, item_id, quantity, unit_price FROM"
            " my_post_collisions WHERE region=? AND COALESCE(reconciled, 0) = 0", (region,))}
    except sqlite3.OperationalError:
        return set()


def _stratum(r: dict, gear: set) -> tuple:
    c, h = r.get("shown_chance"), r.get("shown_chance_h")
    is_gear = r["item_id"] in gear or bool(r.get("suffix"))
    hh: int | None
    try:
        hh = int(h) if h is not None else None
    except (TypeError, ValueError):
        hh = None
    hs = f"{hh}h" if hh in HORIZONS else "unsupported_horizon"
    try:
        ok = c is not None and math.isfinite(float(c)) and 0 <= float(c) <= 1
    except (TypeError, ValueError):
        ok = False
    return f"{hs}|general_full_stack" + ("|gear_item" if is_gear else ""), hh, ok, is_gear


def journal_funnel(conn, region: str, times: dict, gear: set | None = None) -> dict:
    """Per stratum: the lenient historical-compatibility funnel (H_STEPS)
    and, apart, strict confirmatory eligibility with every failed check
    counted (CONFIRMATORY_CHECKS). Decisions with no recorded chance have
    no horizon: counted as post_decisions_without_forecast."""
    cut, avail = times["outcome_event_cutoff"], times["evidence_available_by"]
    gear = _gear(conn) if gear is None else gear
    book = acc.Book(conn, region, cut, avail)
    post_of: dict = defaultdict(list)
    for q in book.posts:
        if q.decision_id:
            post_of[q.decision_id].append(q)
    from . import decisionjournal
    conflicts = decisionjournal.decision_conflicts(conn, region)
    from . import contamination
    contam = contamination.classify(conn, region)
    confirmed = _executions(conn, region)
    collisions = _collisions(conn, region)
    funnel: dict = defaultdict(lambda: {k: 0 for k in H_STEPS})
    reasons: dict = defaultdict(lambda: defaultdict(int))
    first: dict = defaultdict(lambda: defaultdict(int))
    eligible: dict = defaultdict(int)
    states: dict = defaultdict(lambda: defaultdict(int))
    overrides: dict = defaultdict(int)
    instruments: dict = defaultdict(int)
    obs: list = []
    no_forecast = 0
    rows = acc._rows(conn, "SELECT * FROM dj_decision WHERE region=? AND at <= ? AND"
                     " imported_at <= ? AND action IN ('POST', 'OVERRIDE') ORDER BY"
                     " decision_id", (region, cut, avail))
    for r in rows:
        if r.get("shown_chance") is None:
            no_forecast += 1
            continue
        key, h, finite, is_gear = _stratum(r, gear)
        instruments[str(r.get("journal_version"))] += 1
        f = funnel[key]
        f["post_decisions"] += 1
        f["forecast_recorded"] += 1
        why: list = [f"instrument:{g}" for g in instrument_gaps(r.get("journal_version"))]
        cls = (contam["by_decision"].get(r["decision_id"]) or {"class": "unknown"})["class"]
        if cls != "ordinary":
            why.append(contamination.REASON[cls])
        if h not in HORIZONS:
            why.append("horizon_supported")
        if not finite:
            why.append("probability_finite")
        if not version_recorded(r):
            why.append("model_version")
        strict = provenance_strict(r)
        if strict:
            why.append(strict)
        kind = ("recommendation_as_executed" if r["action"] == "POST" else
                "recommendation_terms_override")
        if kind != "recommendation_as_executed":
            overrides[key] += 1
            why.append("forecast_kind:" + kind)
        st = r.get("exec_status")
        if st != "confirmed" or r.get("exec_compatible") == 0:
            why.append("execution_confirmed")
        if confirmed.get(r["decision_id"], 0) > 1:
            why.append("execution_unambiguous")
        if r.get("link_method") != "explicit":
            why.append("explicit_link")
        if r["decision_id"] in conflicts:
            why.append("no_journal_conflict")
        found = post_of.get(r["decision_id"], [])
        p: oc.Post | None = found[0] if len(found) == 1 else None
        if p is None:
            why.append("one_post")
        else:
            why.extend(identity_problems(r, p))
            if (p.character, p.posted_at, p.item_id, p.quantity, p.unit_price) in collisions:
                why.append("no_import_collision")
            mails = [book.mail_of[mk] for _pk, mk, _u, _m, _b in book.links.get(p.key, [])]
            if p.imported_at is None or any(m.imported_at is None for m in mails):
                why.append("availability_known")
        # the historical, lenient funnel (steps in order; a decision stops at its first
        # failed step)
        aq, ad = r.get("action_qty"), r.get("action_duration_h")
        listing_ok = p is not None and h is not None and (p.duration_h or 0) >= h
        if not listing_ok:
            why.append("target_b_listing")
        mature = h is not None and r["at"] + (h + oc.MATURE_H) * 3600 <= cut
        if not mature:
            why.append("mature")
        hsteps = [
            ("horizon_and_probability_valid", h in HORIZONS and finite),
            ("model_version_recorded", version_recorded(r)),
            ("temporal_provenance_partial", provenance_partial(r)),
            ("recommendation_recorded", r.get("rec_kind") == "POST"
             and r.get("rec_price") is not None),
            ("action_compatible", r["action"] == "POST"
             and r.get("action_price") == r.get("rec_price") and aq is not None
             and ad is not None and h is not None and ad >= h
             and (r.get("rec_qty") is None or aq == r["rec_qty"])
             and (r.get("rec_duration_h") is None or ad == r["rec_duration_h"])),
            ("execution_not_contradicted", st not in ("not_sent", "call_failed", "failed")
             and r.get("exec_compatible") != 0),
            ("one_consistent_post", p is not None
             and (p.unit_price, p.quantity, p.duration_h) == (r.get("action_price"), aq, ad)
             and r.get("link_method") not in ("ambiguous", "none", "not_sent")),
            ("no_conflict", r["decision_id"] not in conflicts),
            ("target_b_listing", listing_ok),
            ("mature", mature)]
        pre_ok = all(bool(ok) for _n, ok in hsteps)
        res = None
        if p is not None and h in HORIZONS and listing_ok and mature:
            res = outcome_record(observation(book, p), h)
            if res["state"] not in SCORABLE_STATES:
                why.append("outcome_identifiable:" + res["state"])
        hsteps += [("outcome_identified_or_bounded", res is not None and res["state"] in (
                       "event", "non_event", "timing_uncertain")),
                   ("outcome_identified_unconditionally",
                    res is not None and res["value"] is not None)]
        hist_ok = True
        for name, ok in hsteps:
            hist_ok = hist_ok and bool(ok)
            if hist_ok:
                f[name] += 1
        if res is not None and pre_ok:
            states[key][res["state"]] += 1
        for w in sorted(set(why)):
            reasons[key][w] += 1
        if why:
            first[key][min((_check_of(w) for w in why), key=CONFIRMATORY_CHECKS.index)] += 1
        else:
            eligible[key] += 1
        state = res["state"] if res is not None else None
        obs.append({"key": key, "horizon": h, "family": "general_full_stack",
                    "forecast_kind": kind, "gear_item": is_gear,
                    "forecast_id": f"{r['decision_id']}|{h}|{kind}",
                    "forecast": float(r["shown_chance"]) if finite else None,
                    "value": res["value"] if res else None,
                    "lo": res["lo"] if res else None, "hi": res["hi"] if res else None,
                    "state": state,
                    "any_unit": res["any_unit"] if res else None,
                    "semantics_disagree": bool(res and res["semantics_disagree"]),
                    "by_lag": res["by_lag"] if res else {}, "item": r["item_id"],
                    "variant": f"{r['item_id']}:{r.get('suffix') or ''}",
                    "day": _day(r["at"]), "at": r["at"],
                    "holdout": vb.holdout(r["item_id"], r.get("suffix") or ""),
                    "recorded": True, "decision": r["decision_id"],
                    "post": p.key if p else None,
                    "addon_version": r.get("addon_version"),
                    "model_versions": r.get("model_versions"),
                    "journal_version": r.get("journal_version"),
                    "contamination": cls,
                    "historically_compatible": hist_ok,
                    "scorable": state in SCORABLE_STATES,
                    "confirmatory_eligible": not why,
                    "confirmatory_reasons": sorted(set(why))})
    for h in HORIZONS:          # Track D: never recorded, by construction
        funnel[f"{h}h|gear_variant"]
    keys = sorted(funnel)
    return {"steps": list(H_STEPS), "confirmatory_checks": list(CONFIRMATORY_CHECKS),
            "historical_funnel": {k: funnel[k] for k in keys},
            "confirmatory": {k: {"eligible": eligible.get(k, 0),
                                 "ineligible_by_reason": dict(sorted(reasons[k].items())),
                                 "ineligible_by_first_reason": dict(sorted(first[k].items()))}
                             for k in keys},
            "outcome_states": {k: dict(sorted(v.items())) for k, v in sorted(states.items())},
            "override_forecasts": dict(sorted(overrides.items())),
            "record_versions": dict(sorted(instruments.items())),
            "post_decisions_without_forecast": no_forecast,
            "post_decisions": len(rows),
            "contamination": {"version": contam["version"],
                              "evidence_as_of": contam["evidence_as_of"],
                              "imported_at": contam.get("imported_at"),
                              "decisions": contam.get("decisions"),
                              "counts": contam["counts"],
                              "reason_counts": contam.get("reason_counts", {})},
            "clusters": clusters([x for x in obs if x["state"] in PRIMARY_STATES]),
            "_obs": obs}


def _check_of(reason: str) -> str:
    """The confirmatory check a reason belongs to."""
    if reason.startswith("provenance"):
        return "provenance_strict"
    if reason.startswith("identity_"):
        return "identity"
    if reason in ("test_activity", "possible_test_contamination", "test_attribution_unknown"):
        return "test_contamination"
    return reason.split(":")[0]


# -- clusters and dependence (review P1-90) ----------------------------------------------------
def deff_unequal(sizes: list[int], rho: float | None) -> float | None:
    """Design effect with unequal cluster sizes: 1 + ((1 + cv^2) m - 1) rho
    (Kish / Eldridge); None when rho is unidentified."""
    if rho is None or not sizes:
        return None
    m = sum(sizes) / len(sizes)
    var = sum((s - m) ** 2 for s in sizes) / len(sizes)
    cv2 = var / (m * m) if m else 0.0
    return 1 + ((1 + cv2) * m - 1) * rho


def two_way_deff(xs: list) -> dict:
    """Item and day design effects of the identified outcomes and their
    two-way combination (item + day - 1, the additive approximation of
    crossed random effects). None where an ICC cannot be estimated."""
    ident = [x for x in xs if x["value"] is not None]
    out: dict = {}
    for name in ("item", "day"):
        groups: dict = defaultdict(list)
        for x in ident:
            groups[x[name]].append(x["value"])
        rho = vb.icc(groups)
        sizes = [len(v) for v in groups.values()]
        out[name] = {"clusters": len(groups), "icc": None if rho is None else round(rho, 4),
                     "design_effect": None if rho is None else
                     round(deff_unequal(sizes, rho) or 1.0, 4)}
    di, dd = out["item"]["design_effect"], out["day"]["design_effect"]
    out["two_way_design_effect"] = None if di is None or dd is None else round(di + dd - 1, 4)
    out["identified"] = out["two_way_design_effect"] is not None
    return out


def clusters(obs: list) -> dict:
    """Items, variants and days per stratum, the largest item's share and
    the two-way design effect."""
    by: dict = defaultdict(list)
    for x in obs:
        by[x["key"]].append(x)
    out = {}
    for k, xs in sorted(by.items()):
        counts: dict = defaultdict(int)
        for x in xs:
            counts[x["item"]] += 1
        out[k] = {"observations": len(xs), "items": len({x["item"] for x in xs}),
                  "variants": len({x["variant"] for x in xs}),
                  "days": len({x["day"] for x in xs}),
                  "largest_item_share": round(max(counts.values()) / len(xs), 4),
                  "dependence": two_way_deff(xs)}
    return out


# -- the legacy recorded forecasts (exploratory, descriptive only) -----------------------------
L_STEPS = ("posts", "rec_journal_row_in_24h", "price_within_2pct", "target_b_listing",
           "mature", "outcome_identified_or_bounded", "outcome_identified_unconditionally")
LEGACY_H = 8
LEGACY_STATUS = ("exploratory and descriptive: heuristic forecast-to-post link, model version"
                 " and stack basis unknown, forecast time = statistics time (export time not"
                 " stored), data already examined in PRs 10A-10F; never confirmatory")


def _sell_within(conn, region: str) -> dict:
    out = {}
    for row in acc._rows(conn, "SELECT character, posted_at, item_id, suffix, quantity,"
                         " unit_price, sell_within, app_price FROM my_posts WHERE region=?",
                         (region,)):
        out[(row["character"], row["posted_at"], row["item_id"], row["suffix"] or "",
             row["quantity"], row["unit_price"])] = (row["sell_within"], row["app_price"])
    return out


def _rec_row(conn, region: str, p: oc.Post):
    try:
        return conn.execute(
            "SELECT rec_price, rec_prob_8h, at FROM rec_journal WHERE region=? AND item_id=?"
            " AND suffix=? AND at <= ? AND at >= ? ORDER BY at DESC LIMIT 1",
            (region, p.item_id, p.suffix or "", p.posted_at, p.posted_at - 86400)).fetchone()
    except sqlite3.OperationalError:
        return None


def legacy_funnel(conn, region: str, times: dict, gear: set | None = None) -> dict:
    from .ownresults import JOURNAL_MATCH
    cut, avail = times["outcome_event_cutoff"], times["evidence_available_by"]
    gear = _gear(conn) if gear is None else gear
    book = acc.Book(conn, region, cut, avail)
    sw = _sell_within(conn, region)
    f = {k: 0 for k in L_STEPS}
    states: dict = defaultdict(int)
    lag_states: dict = defaultdict(lambda: defaultdict(int))
    obs = []
    for p in sorted(book.posts, key=lambda q: q.key):
        f["posts"] += 1
        row = _rec_row(conn, region, p)
        if not row or row[0] is None or row[1] is None:
            continue
        f["rec_journal_row_in_24h"] += 1
        if abs(p.unit_price - row[0]) > JOURNAL_MATCH * row[0]:
            continue
        f["price_within_2pct"] += 1
        if p.duration_h is None or p.duration_h < LEGACY_H:
            continue
        f["target_b_listing"] += 1
        if p.posted_at + (LEGACY_H + oc.MATURE_H) * 3600 > cut:
            continue
        f["mature"] += 1
        res = outcome_record(observation(book, p), LEGACY_H)
        states[res["state"]] += 1
        for lag, st in res["by_lag"].items():
            lag_states[lag][st] += 1
        if res["state"] not in SCORABLE_STATES:
            continue
        if res["state"] in PRIMARY_STATES:
            f["outcome_identified_or_bounded"] += 1
        if res["value"] is not None:
            f["outcome_identified_unconditionally"] += 1
        is_gear = p.item_id in gear or bool(p.suffix)
        within, _app = sw.get((p.character, p.posted_at, p.item_id, p.suffix or "", p.quantity,
                               p.unit_price), (None, None))
        obs.append({"key": f"{LEGACY_H}h|legacy" + ("|gear_item" if is_gear else ""),
                    "horizon": LEGACY_H, "family": "legacy_rec_journal", "gear_item": is_gear,
                    "forecast": float(row[1]), "value": res["value"], "lo": res["lo"],
                    "hi": res["hi"], "state": res["state"], "any_unit": res["any_unit"],
                    "semantics_disagree": res["semantics_disagree"], "by_lag": res["by_lag"],
                    "item": p.item_id, "variant": f"{p.item_id}:{p.suffix or ''}",
                    "day": _day(p.posted_at), "at": p.posted_at,
                    "holdout": vb.holdout(p.item_id, p.suffix or ""), "recorded": True,
                    "decision": None, "post": p.key,
                    "forecast_age_h": round((p.posted_at - row[2]) / 3600, 2),
                    "sell_within": within})
    ages = sorted(x["forecast_age_h"] for x in obs)
    return {"status": LEGACY_STATUS, "horizon_h": LEGACY_H, "steps": list(L_STEPS),
            "funnel": f, "outcome_states": dict(sorted(states.items())),
            "outcome_states_by_conditional_lag": {k: dict(sorted(v.items()))
                                                  for k, v in sorted(lag_states.items())},
            "forecast_age_h": {"median": ages[len(ages) // 2] if ages else None,
                               "max": ages[-1] if ages else None},
            "clusters": clusters([x for x in obs if x["state"] in PRIMARY_STATES]),
            "_obs": obs}


# -- metrics (review P0-88, P1-90) -------------------------------------------------------------
def brier(pairs: list) -> float | None:
    return sum((c - e) ** 2 for c, e in pairs) / len(pairs) if pairs else None


def brier_bounds(xs: list) -> list | None:
    """Per observation, the smaller and the larger feasible squared error
    (identified: its own; unidentified binary: min / max of c^2 and
    (1 - c)^2), averaged: the exact range of the Brier score over every
    assignment of the unidentified outcomes."""
    if not xs:
        return None
    lo = hi = 0.0
    for x in xs:
        c = x["forecast"]
        if x["value"] is not None:
            e = (c - x["value"]) ** 2
            lo, hi = lo + e, hi + e
        else:
            a, b = c * c, (1 - c) ** 2
            lo, hi = lo + min(a, b), hi + max(a, b)
    return [round(lo / len(xs), 6), round(hi / len(xs), 6)]


def rate_bounds(xs: list) -> list | None:
    if not xs:
        return None
    k = sum(x["value"] for x in xs if x["value"] is not None)
    u = sum(1 for x in xs if x["value"] is None)
    return [round(k / len(xs), 6), round((k + u) / len(xs), 6)]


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
        bins.append({"n": len(part),
                     "mean_forecast": round(sum(c for c, _ in part) / len(part), 4),
                     "event_rate": round(sum(e for _, e in part) / len(part), 4)})
    ece = sum(b["n"] * abs(b["mean_forecast"] - b["event_rate"]) for b in bins) / n
    return {"bins": bins, "ece": round(ece, 4) if k >= 5 else None,
            "note": None if k >= 5 else "fewer than 5 bins: ECE not reported"}


def _wbrier(ws):
    tot = sum(w for w, _c, _e in ws)
    return sum(w * (c - e) ** 2 for w, c, e in ws) / tot


def _wcitl(ws):
    tot = sum(w for w, _c, _e in ws)
    return sum(w * (c - e) for w, c, e in ws) / tot


def bootstrap(xs: list, stat, mode: str = "two_way", draws: int = BOOTSTRAP,
              seed: int = SEED, min_items: int = vb.MIN_CLUSTERS, min_days: int = 2) -> dict:
    """Percentile 95 % interval of a weighted statistic of the identified
    observations. two_way: items and days resampled independently, each
    observation weighted by the product of its item's and its day's counts
    (pigeonhole bootstrap); item / day: one way. A draw with no weight is
    invalid; below MIN_COVERAGE valid draws, no interval."""
    ident = [x for x in xs if x["value"] is not None]
    items = sorted({x["item"] for x in ident})
    days = sorted({x["day"] for x in ident})
    if len(items) < min_items or (mode != "item" and len(days) < min_days):
        return {"interval": None, "coverage": None,
                "limitation": f"too few clusters ({len(items)} items, {len(days)} days)"}
    rng = random.Random(seed)
    vals, valid = [], 0
    for _ in range(draws):
        wi: dict = defaultdict(int)
        wd: dict = defaultdict(int)
        if mode in ("two_way", "item"):
            for _k in items:
                wi[items[rng.randrange(len(items))]] += 1
        if mode in ("two_way", "day"):
            for _k in days:
                wd[days[rng.randrange(len(days))]] += 1
        ws = []
        for x in ident:
            w = (wi[x["item"]] if mode != "day" else 1) * (wd[x["day"]] if mode != "item"
                                                           else 1)
            if w:
                ws.append((w, x["forecast"], x["value"]))
        if not ws:
            continue
        valid += 1
        vals.append(stat(ws))
    coverage = valid / draws
    if coverage < MIN_COVERAGE:
        return {"interval": None, "coverage": round(coverage, 4),
                "limitation": f"valid draws below {MIN_COVERAGE:.0%}"}
    vals.sort()
    return {"interval": [round(vals[int(0.025 * len(vals))], 4),
                         round(vals[int(0.975 * len(vals)) - 1], 4)],
            "coverage": round(coverage, 4), "draws": draws, "seed": seed, "mode": mode}


def citl_bounds(xs: list) -> list | None:
    """Calibration-in-the-large over the whole primary population, bounded
    consistently with the event-rate bounds: mean forecast minus the upper
    and the lower event rate."""
    rb = rate_bounds(xs)
    if rb is None:
        return None
    mf = sum(x["forecast"] for x in xs) / len(xs)
    return [round(mf - rb[1], 6), round(mf - rb[0], 6)]


def metrics(xs: list, descriptive: bool = False) -> dict:
    """The preregistered metrics of one stratum. The primary population is
    the event / non-event / timing-uncertain observations: '_identified'
    scores use the identified ones only, '_bounds_full' the exact range
    over the whole primary population. Censored cancellations are outside
    it and enter only the cancellation-as-failure sensitivity (scored 0).
    descriptive: counts, point values and bounds only (no interval, no
    reliability, no AUC): a small or exploratory sample is never evidence."""
    prim = [x for x in xs if x["state"] in PRIMARY_STATES]
    cens = [x for x in xs if x["state"] in CENSORED_STATES]
    ident = [x for x in prim if x["value"] is not None]
    pairs = [(x["forecast"], x["value"]) for x in ident]
    out: dict = {"n": len(prim), "identified": len(ident),
                 "timing_uncertain": len(prim) - len(ident),
                 "censored": len(cens), "descriptive_only": descriptive}
    if not prim:
        return out
    events = sum(int(e) for _, e in pairs)
    b = brier(pairs)
    any_unit = [(x["forecast"], x["any_unit"]) for x in prim if x["any_unit"] is not None]
    b_any = brier(any_unit)
    as_fail = prim + [dict(x, value=0.0) for x in cens]
    out.update({
        "events": events, "non_events": len(pairs) - events,
        "mean_forecast": round(sum(x["forecast"] for x in prim) / len(prim), 4),
        "event_rate_identified": round(events / len(pairs), 4) if pairs else None,
        "event_rate_bounds_full": rate_bounds(prim),
        "brier_identified": round(b, 4) if b is not None else None,
        "brier_bounds_full": brier_bounds(prim),
        "citl_identified": round(_wcitl([(1, c, e) for c, e in pairs]), 4) if pairs else None,
        "citl_bounds_full": citl_bounds(prim),
        "cancellation_as_failure": {
            "population": "primary + censored cancellations (both kinds) scored 0",
            "n": len(as_fail), "brier_bounds_full": brier_bounds(as_fail),
            "event_rate_bounds_full": rate_bounds(as_fail),
            "citl_bounds_full": citl_bounds(as_fail)},
        "brier_any_unit": round(b_any, 4) if b_any is not None else None,
        "semantics_disagree": sum(1 for x in prim if x["semantics_disagree"]),
        "states_by_conditional_lag": {
            f"{lag:g}h": dict(sorted(_count(x["by_lag"].get(f"{lag:g}h") for x in prim)
                                     .items()))
            for lag in LAGS_H}})
    if descriptive or not pairs:
        return out
    area = auc(pairs)
    hold = {}
    for flag in (0, 1):
        hp = [(x["forecast"], x["value"]) for x in ident if x.get("holdout", 0) == flag]
        hb = brier(hp)
        hold["holdout_items" if flag else "other_items"] = {
            "identified": len(hp), "brier_identified": round(hb, 4) if hb is not None else None}
    out.update({
        "brier_ci_two_way": bootstrap(prim, _wbrier),
        "brier_ci_item": bootstrap(prim, _wbrier, "item"),
        "brier_ci_day": bootstrap(prim, _wbrier, "day", min_items=0),
        "citl_ci_two_way": bootstrap(prim, _wcitl),
        "reliability": reliability(pairs),
        "auc": round(area, 4) if area is not None else None,
        "item_holdout_secondary": hold})
    return out


def _count(values) -> dict:
    out: dict = defaultdict(int)
    for v in values:
        out[v] += 1
    return out


def paired_brier_mde(sd_diff: float, n: int, deff: float = 1.0) -> float | None:
    """The smallest paired Brier difference detectable (two-sided 5 %, power
    80 %) given the SD of per-observation differences (P1-90)."""
    if n <= 0 or sd_diff is None:
        return None
    return round((vb.Z_A + vb.Z_B) * sd_diff * math.sqrt(deff / n), 6)


def paired_brier_n(sd_diff: float, delta: float, deff: float = 1.0) -> int | None:
    if not delta or sd_diff is None:
        return None
    return math.ceil(((vb.Z_A + vb.Z_B) * sd_diff / delta) ** 2 * deff)


# -- readiness and requirements ----------------------------------------------------------------
def requirements(clus: dict | None, n_eligible: int, weeks_observed: float | None) -> dict:
    """What one stratum still needs for estimation precision (not comparison
    power): observations with the two-way design effect when identified,
    else planning values at PLANNING_RHO; items, days; weeks at the observed
    rate (None: no rate)."""
    m = PREREGISTRATION["minimum_sample"]
    dep = (clus or {}).get("dependence") or {}
    d = dep.get("two_way_design_effect")
    base = m["per_stratum"]
    need = math.ceil(base * max(1.0, d)) if d is not None else None
    rate = n_eligible / weeks_observed if weeks_observed else None
    missing = max(0, need - n_eligible) if need is not None else None
    sizes_m = max(1.0, (n_eligible / max(1, (clus or {}).get("items", 1))))
    planning = {f"rho_{r:g}": math.ceil(base * (1 + (sizes_m - 1) * r)) for r in PLANNING_RHO}
    return {"precision_reference_n": base,
            "design_effect": d, "design_effect_identified": d is not None,
            "needed_observations": need, "planning_needed_if_unidentified": planning,
            "eligible": n_eligible, "missing": missing,
            "items": {"have": (clus or {}).get("items", 0), "need": m["items"]},
            "days": {"have": (clus or {}).get("days", 0), "need": m["days"]},
            "eligible_per_week": round(rate, 2) if rate else None,
            "weeks_to_minimum": (math.ceil(missing / rate) if rate and missing
                                 else (0 if missing == 0 else None)),
            "comparison_power": "not computable: no challenger preregistered (needs the SD of"
                                " paired Brier differences from exploratory data)"}


def prospective(conn, region: str, cut: int) -> dict:
    """The journal's prospective observations: dates, addon and record
    versions, horizons recorded, and operational acceptance."""
    rows = acc._rows(conn, "SELECT at, addon_version, journal_version, shown_chance,"
                     " shown_chance_h, action FROM dj_decision WHERE region=? AND at <= ?",
                     (region, cut))
    j = [r for r in rows if (addon_version(r["addon_version"]) or (0, 0, 0))
         >= JOURNAL_MIN_ADDON]
    ats = sorted(r["at"] for r in j)
    span_days = (ats[-1] - ats[0]) / 86400 if len(ats) > 1 else 0.0
    by_h: dict = defaultdict(int)
    for r in j:
        if r["shown_chance"] is not None and r["action"] in ("POST", "OVERRIDE"):
            by_h[str(r["shown_chance_h"])] += 1
    versions: dict = defaultdict(int)
    records: dict = defaultdict(int)
    for r in rows:
        versions[str(r["addon_version"])] += 1
        records[str(r["journal_version"])] += 1
    return {"decisions": len(rows), "decisions_journal": len(j),
            "journal_history": JOURNAL_HISTORY,
            "first": ats[0] if ats else None, "last": ats[-1] if ats else None,
            "span_days": round(span_days, 2),
            "weeks_observed": round(span_days / 7, 3) if span_days else None,
            "addon_versions": dict(sorted(versions.items())),
            "record_versions": dict(sorted(records.items())),
            "post_decisions_with_chance_by_horizon_h": dict(sorted(by_h.items())),
            "confirmatory_start_not_before": PREREG_NOT_BEFORE,
            "operational_acceptance": "not recorded: an approval manifest must carry its"
                                      " evidence (validationbaseline flag"
                                      f" {vb.JOURNAL_OPERATIONALLY_ACCEPTED})",
            "instruments": {str(k): {"gaps": instrument_gaps(k), **v}
                            for k, v in INSTRUMENTS.items()},
            "note": "every record version so far lacks the forecast source and quantity"
                    " basis: none of its decisions can be confirmatory evidence"}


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
    """Conditional, optimistic planning estimates per horizon (never
    evidence): the posts a week a journal could record with a chance at h.
    current: one horizon ('Sell within' = h); all_horizons: a chance at
    every horizon recorded (the 10G.2 proposal). Two proxies of 'posted at
    the recommended price': the post's recorded app price (which is the
    'Sell within' price, not always the recommended one), and an exact
    match with the newest rec_journal price (only where rec_journal
    covers). Quantity basis, linking, maturity and completeness losses are
    not applied, so rates are upper bounds and weeks lower bounds."""
    rows = acc._rows(conn, "SELECT character, posted_at, item_id, suffix, unit_price,"
                     " app_price, sell_within, duration_h FROM my_posts WHERE region=?",
                     (region,))
    if len(rows) < 2:
        return {"posts": len(rows), "note": "too few posts"}
    weeks = (max(r["posted_at"] for r in rows) - min(r["posted_at"] for r in rows)) / 86400 / 7
    need = PREREGISTRATION["minimum_sample"]["per_stratum"]
    rec_ok = {}
    covered = []
    for r in rows:
        p = oc.Post("", r["character"], r["posted_at"], r["item_id"], r["suffix"] or "", 0,
                    r["unit_price"], r["duration_h"])
        row = _rec_row(conn, region, p)
        if row and row[0] is not None:
            covered.append(r["posted_at"])
            rec_ok[(r["character"], r["posted_at"], r["item_id"])] = row[0] == r["unit_price"]
    cweeks = (max(covered) - min(covered)) / 86400 / 7 if len(covered) > 1 else None

    def per(k, w):
        rate = k / w if w else None
        return {"posts": k, "per_week_upper_bound": round(rate, 2) if rate else 0,
                "weeks_to_385_lower_bound": math.ceil(need / rate) if rate else None}
    out = {}
    for h in HORIZONS:
        app = [r for r in rows if r["app_price"] is not None
               and r["unit_price"] == r["app_price"] and (r["duration_h"] or 0) >= h]
        rec = [r for r in rows if rec_ok.get((r["character"], r["posted_at"], r["item_id"]))
               and (r["duration_h"] or 0) >= h]
        out[h] = {"app_price_proxy": {
                      "current": per(sum(1 for r in app if r["sell_within"] == h), weeks),
                      "all_horizons": per(len(app), weeks)},
                  "exact_rec_journal_proxy": {
                      "current": per(sum(1 for r in rec if r["sell_within"] == h), cweeks),
                      "all_horizons": per(len(rec), cweeks)}}
    return {"posts": len(rows), "weeks_of_posts": round(weeks, 2),
            "posts_covered_by_rec_journal": len(covered),
            "weeks_covered_by_rec_journal": round(cweeks, 2) if cweeks else None,
            "by_horizon_h": out,
            "note": "conditional optimistic planning projections, not evidence: upper bounds"
                    " of recordable forecasts before the quantity-basis, linking, maturity,"
                    " identity and timing losses; the 385 is the precision reference before"
                    " the design effect"}


# -- the approval manifest and the fail-closed evaluation (reviews P0-89, P0-89b, P0-89c) -----
MANIFEST_FIELDS = ("design_sha256", "design", "approval")
APPROVAL_FIELDS = ("status", "approved_by", "approved_at", "confirmatory_start",
                   "reading_date", "allowed_addon_versions", "allowed_record_versions",
                   "allowed_model_versions", "strata", "operational_acceptance")
# The identity (sha256 of the canonical JSON) of every independently approved
# manifest, each added by a reviewed commit with its approval record. A
# manifest that is structurally valid but not listed here authorises nothing.
APPROVED_MANIFESTS: dict[str, dict] = {}
MANIFEST_LEVELS = ("invalid", "draft", "structurally_invalid", "structurally_valid",
                   "independently_approved")


def draft_manifest() -> dict:
    """The manifest as committed: the design and its hash, approval empty."""
    return {"design_sha256": prereg_sha256(), "design": PREREGISTRATION,
            "approval": {"status": "draft", "approved_by": None, "approved_at": None,
                         "confirmatory_start": None, "reading_date": None,
                         "allowed_addon_versions": [], "allowed_record_versions": [],
                         "allowed_model_versions": [],
                         "strata": [f"{h}h|general_full_stack" for h in HORIZONS]
                         + [f"{h}h|general_full_stack|gear_item" for h in HORIZONS]
                         + [f"{h}h|gear_variant" for h in HORIZONS],
                         "operational_acceptance": None}}


def manifest_identity(manifest) -> str | None:
    """The complete manifest's identity: dates, versions, strata and the
    acceptance evidence all included."""
    return sha256(canonical(manifest)) if isinstance(manifest, dict) else None


def manifest_problems(manifest: dict | None, cutoff: int) -> list[str]:
    """Every structural reason the manifest cannot authorise a reading
    (approval identity and evidence verification: manifest_status)."""
    if not isinstance(manifest, dict):
        return ["no approval manifest"]
    bad = [f"manifest field missing: {k}" for k in MANIFEST_FIELDS if k not in manifest]
    if bad:
        return bad
    if manifest["design_sha256"] != PREREG_DESIGN_SHA256:
        bad.append("manifest hash differs from the pinned PREREG_DESIGN_SHA256")
    if sha256(canonical(manifest["design"])) != PREREG_DESIGN_SHA256:
        bad.append("manifest design does not hash to the pinned hash")
    if prereg_sha256() != PREREG_DESIGN_SHA256:
        bad.append("the code's design differs from the pinned hash")
    a = manifest["approval"] or {}
    bad += [f"approval field missing: {k}" for k in APPROVAL_FIELDS if k not in a]
    if bad:
        return bad
    if a["status"] != "approved" or not a["approved_by"] or not a["approved_at"]:
        bad.append("not approved")
    start, reading = a["confirmatory_start"], a["reading_date"]
    if not isinstance(start, int) or start < PREREG_NOT_BEFORE:
        bad.append(f"no valid confirmatory start (not before {PREREG_NOT_BEFORE})")
    if isinstance(a["approved_at"], int) and isinstance(start, int) \
            and a["approved_at"] > start:
        bad.append("approved after the confirmatory start")
    if not isinstance(reading, int) or not isinstance(start, int) or reading <= start:
        bad.append("no valid reading date after the start")
    elif cutoff < reading + (max(HORIZONS) + oc.MATURE_H) * 3600:
        bad.append("evidence cutoff before the reading date plus maturity")
    for k in ("allowed_addon_versions", "allowed_record_versions", "allowed_model_versions",
              "strata"):
        if not a[k]:          # an empty list never means "every one"
            bad.append(f"no {k.replace('_', ' ')}")
    oa = a["operational_acceptance"]
    if not isinstance(oa, dict) or not oa.get("accepted_at") or not oa.get("evidence") \
            or not (oa.get("evidence") or {}).get("document") \
            or not (oa.get("evidence") or {}).get("sha256"):
        bad.append("operational acceptance evidence missing (document and its sha256)")
    elif not isinstance(start, int) or oa["accepted_at"] > start:
        bad.append("operational acceptance later than the confirmatory start")
    return bad


def verify_acceptance(manifest: dict | None, evidence_root: Path | None) -> list[str]:
    """The operational acceptance document is read and its SHA-256 compared
    with the recorded one. A name and a hash string alone verify nothing."""
    oa = (((manifest or {}).get("approval") or {}).get("operational_acceptance") or {})
    ev = oa.get("evidence") or {} if isinstance(oa, dict) else {}
    doc, want = ev.get("document"), ev.get("sha256")
    if not doc or not want:
        return ["operational acceptance document not given"]
    if evidence_root is None:
        return ["operational acceptance document not verified (no evidence folder)"]
    root = Path(evidence_root).resolve()
    path = (root / doc).resolve()
    if root != path and root not in path.parents:
        return ["operational acceptance document outside the evidence folder"]
    if not path.is_file():
        return ["operational acceptance document not found"]
    if ci.file_sha256(path) != want:
        return ["operational acceptance document does not match its recorded sha256"]
    return []


def manifest_status(manifest: dict | None, cutoff: int,
                    evidence_root: Path | None = None) -> dict:
    """draft / structurally invalid / structurally valid / independently
    approved (structurally valid, its acceptance document verified and its
    identity recorded in APPROVED_MANIFESTS), with every problem."""
    ident = manifest_identity(manifest)
    structural = manifest_problems(manifest, cutoff)
    if not isinstance(manifest, dict):
        return {"identity": None, "level": "invalid", "problems": structural}
    status = ((manifest.get("approval") or {}).get("status"))
    evidence = verify_acceptance(manifest, evidence_root)
    pinned = ident in APPROVED_MANIFESTS
    problems = structural + evidence + ([] if pinned else [
        "manifest identity not recorded in APPROVED_MANIFESTS"])
    if status == "draft":
        level = "draft"
    elif structural:
        level = "structurally_invalid"
    elif evidence or not pinned:
        level = "structurally_valid"
    else:
        level = "independently_approved"
    return {"identity": ident, "level": level, "problems": problems,
            "acceptance_document_verified": not evidence, "identity_recorded": pinned}


def preflight_problems(preflight: dict | None) -> list[str]:
    """The prospective preflight (review P1-90b), blocking: the production
    temporal preflight must be 'ok' (no input after the statistics time, one
    vintage), and the evidence availability must reach the event cutoff
    (evidence of events up to the cutoff had time to be imported)."""
    if not isinstance(preflight, dict):
        return ["no preflight"]
    bad = []
    prod = (preflight.get("production") or {}).get("preflight") or {}
    if prod.get("status") != "ok":
        bad.append("production temporal preflight refused or missing")
    times = preflight.get("times") or {}
    cut, avail = times.get("outcome_event_cutoff"), times.get("evidence_available_by")
    if not isinstance(cut, int) or not isinstance(avail, int) or avail < cut:
        bad.append("evidence availability before the event cutoff")
    return bad


COHORTS = ("exploratory", "out_of_window", "incompatible", "confirmatory")


def cohorts(obs: list, manifest: dict | None, cutoff: int) -> dict:
    """Every journal forecast observation in exactly one cohort, before any
    scoring: exploratory (no approved window, or before its start),
    out_of_window (at or after the reading date, or immature), incompatible
    (in the window but not confirmatory-eligible), confirmatory. The
    original denominator is kept per stratum."""
    a = ((manifest or {}).get("approval") or {}) if isinstance(manifest, dict) else {}
    start, reading = a.get("confirmatory_start"), a.get("reading_date")
    window = isinstance(start, int) and isinstance(reading, int)
    out: dict = {c: [] for c in COHORTS}
    counts: dict = defaultdict(lambda: {"all": 0, **{c: 0 for c in COHORTS}})
    for x in obs:
        if not window or x["at"] < start:
            c = "exploratory"
        elif x["at"] >= reading or x["horizon"] is None \
                or x["at"] + (x["horizon"] + oc.MATURE_H) * 3600 > cutoff:
            c = "out_of_window"
        elif not x.get("confirmatory_eligible"):
            c = "incompatible"
        else:
            c = "confirmatory"
        out[c].append(x)
        counts[x["key"]]["all"] += 1
        counts[x["key"]][c] += 1
    return {"window": {"start": start, "reading_date": reading} if window else None,
            "counts": {k: counts[k] for k in sorted(counts)},
            "total": len(obs), **out}


def _observation_problems(x: dict, a: dict, cutoff: int) -> list[str]:
    bad = []
    if not x.get("recorded"):
        bad.append("reconstructed forecast")
    if not x.get("confirmatory_eligible"):
        bad.append("not confirmatory-eligible")
    if x.get("state") not in SCORABLE_STATES:
        bad.append("outcome not scorable")
    if x["key"] not in a["strata"]:
        bad.append("undeclared stratum")
    if x["at"] < a["confirmatory_start"] or x["at"] >= a["reading_date"]:
        bad.append("outside the confirmatory window")
    if x["horizon"] is None or x["at"] + (x["horizon"] + oc.MATURE_H) * 3600 > cutoff:
        bad.append("immature")
    if str(x.get("addon_version")) not in map(str, a["allowed_addon_versions"]):
        bad.append("addon version not allowed")
    if str(x.get("journal_version")) not in map(str, a["allowed_record_versions"]):
        bad.append("record version not allowed")
    if x.get("model_versions") not in a["allowed_model_versions"]:
        bad.append("model version not allowed")
    return bad


PROTOCOL_OUTPUTS = {
    "brier_identified_and_full_bounds": "implemented",
    "calibration_in_the_large_identified_and_full_bounds": "implemented",
    "event_rate_bounds": "implemented",
    "cancellation_as_failure_sensitivity": "implemented (bounds)",
    "any_unit_semantics_sensitivity": "implemented (Brier point value)",
    "two_way_item_day_intervals": "implemented (Brier, calibration-in-the-large)",
    "item_and_day_interval_sensitivities": "implemented (Brier)",
    "reliability_and_ece": "implemented on identified outcomes only (no bounds over"
                           " timing-uncertain outcomes)",
    "auc": "implemented on identified outcomes only",
    "brier_skill_vs_exploratory_base_rate": "implemented",
    "item_holdout_secondary_check": "implemented (Brier on identified outcomes)",
    "conditional_lag_sensitivities": "partial: outcome states per assumed lag; no metrics"
                                     " recomputed per lag",
    "override_population_evaluation": "not implemented: declared as a separate population,"
                                      " not yet scored",
    "paired_challenger_comparison_and_power": "not implemented: no challenger (10H)",
}


def evaluate(obs: list, manifest: dict | None, cutoff: int,
             reference: list | None = None, *, preflight: dict | None = None,
             evidence_root: Path | None = None) -> dict:
    """Score the CONFIRMATORY cohort (cohorts()) per declared stratum, only
    when the manifest is independently approved, its acceptance document
    verified, the preflight passes and every preregistered condition holds;
    otherwise 'not_evaluable' with every reason. An invalid observation
    explicitly included makes its stratum fail. Every declared stratum is
    reported, with zero observations too. reference: exploratory
    observations for the base rate (embargoed, never in the window).
    Project readiness = every declared stratum evaluated."""
    mstat = manifest_status(manifest, cutoff, evidence_root)
    reasons_all = list(mstat["problems"]) + preflight_problems(preflight)
    a = (manifest or {}).get("approval") or {} if isinstance(manifest, dict) else {}
    declared = list(a.get("strata") or [])
    for x in obs:
        if x["key"] not in declared:
            declared.append(x["key"])
    ids = _count(x.get("forecast_id") for x in obs)
    posts = _count((x.get("post"), x["key"]) for x in obs)
    if any(not x.get("forecast_id") for x in obs) or any(n > 1 for n in ids.values()) \
            or any(p[0] and n > 1 for p, n in posts.items()):
        reasons_all.append("forecast identity not unique or missing (decision, horizon, kind;"
                           " post per stratum)")
    m = PREREGISTRATION["minimum_sample"]
    by: dict = defaultdict(list)
    for x in obs:
        by[x["key"]].append(x)
    strata = {}
    for key in sorted(declared):
        xs = by.get(key, [])
        reasons = list(reasons_all)
        if key.endswith("gear_variant"):
            reasons.append("never recorded by any record version")
        if not xs:
            reasons.append("no observations")
            strata[key] = {"status": "not_evaluable", "reasons": reasons, "n": 0}
            continue
        if not reasons_all:
            for x in xs:
                reasons += [f"observation: {w}" for w in _observation_problems(x, a, cutoff)]
        reasons = sorted(set(reasons), key=reasons.index)
        prim = [x for x in xs if x.get("state") in PRIMARY_STATES]
        clus = clusters(prim).get(key, {}) if prim else {}
        d = (clus.get("dependence") or {}).get("two_way_design_effect")
        if d is None:
            reasons.append("design effect unidentified")
        need = math.ceil(m["per_stratum"] * max(1.0, d or 1.0))
        if len(prim) < need:
            reasons.append(f"{len(prim)} observations < {need}")
        if clus.get("items", 0) < m["items"]:
            reasons.append(f"{clus.get('items', 0)} items < {m['items']}")
        if clus.get("days", 0) < m["days"]:
            reasons.append(f"{clus.get('days', 0)} days < {m['days']}")
        if (clus.get("largest_item_share") or 0) > m["max_item_share"]:
            reasons.append("one item above the maximum share")
        unc = sum(1 for x in prim if x["value"] is None) / len(prim) if prim else 1.0
        if unc > m["max_timing_uncertain_share"]:
            reasons.append(f"timing-uncertain share {unc:.2f} above"
                           f" {m['max_timing_uncertain_share']}")
        ev = sum(int(x["value"]) for x in prim if x["value"] is not None)
        nev = sum(1 for x in prim if x["value"] == 0)
        if ev < m["events"] or nev < m["non_events"]:
            reasons.append("too few events or non-events")
        res = metrics(xs) if not reasons else None
        if res is not None and ((res["brier_ci_two_way"] or {}).get("interval") is None):
            reasons.append("two-way bootstrap interval not valid")
        if reasons:
            strata[key] = {"status": "not_evaluable", "reasons": reasons, "n": len(prim)}
            continue
        assert res is not None
        start = a["confirmatory_start"]
        ref = [y for y in (reference or []) if y["key"] == key and y["value"] is not None
               and y.get("state") in PRIMARY_STATES and y.get("recorded")
               and y["at"] + (y["horizon"] + oc.MATURE_H) * 3600 < start
               and y.get("forecast_id") not in ids]
        if ref:
            base = sum(y["value"] for y in ref) / len(ref)
            ident = [(x["forecast"], x["value"]) for x in prim if x["value"] is not None]
            bref = brier([(base, e) for _c, e in ident]) or 0
            res["brier_skill_vs_exploratory_base_rate"] = (
                round(1 - (res["brier_identified"] or 0) / bref, 4) if bref else None)
            res["reference_n"] = len(ref)
        strata[key] = {"status": "evaluated", "metrics": res}
    evaluated = [k for k, s in strata.items() if s["status"] == "evaluated"]
    return {"design_sha256": prereg_sha256(), "pinned_sha256": PREREG_DESIGN_SHA256,
            "manifest": mstat, "strata": strata, "global_reasons": reasons_all,
            "strata_evaluated": evaluated,
            "project_status": "evaluated" if strata and len(evaluated) == len(strata)
            else "not_evaluable",
            "protocol_outputs": PROTOCOL_OUTPUTS,
            "note": "readiness per stratum is not readiness of the project; no correction is"
                    " chosen on these observations"}


# -- the report ----------------------------------------------------------------------------------
def track_status(jf: dict, evaluation: dict, review: dict) -> dict:
    eligible = sum(v["eligible"] for v in jf["confirmatory"].values())
    return {
        "A": {"status": "not_evaluable", "why": "no independent truth set of market events;"
              f" {len(review['economic_or_calibration_proposals'])} Reconfigure rules that"
              " proposed calibration or economic changes are read-only (since 17-12-2026,"
              " report 39) until this gate accepts evidence for them"},
        "B": {"status": "not_evaluable", "why": "no identified market sales beyond the API"
              " pictures; D1 neutral, D4 off (reports 25, 25A)"},
        "C": {"status": evaluation["project_status"], "confirmatory_eligible": eligible,
              "why": "no record version provides the forecast source and quantity basis;"
                     " see the funnels, cohorts and evaluation reasons"},
        "D": {"status": "not_evaluable", "why": "gear variant chances are never recorded per"
              " decision (Data.ChanceFor); a recorded gear forecast is needed first"},
        "E": {"status": "not_evaluable", "why": "economic champion (the approved baseline"
              " trading policy, 10H) not built, costs not linked, journal not operationally"
              " accepted (validationbaseline.readiness_10h)"}}


def compute(conn, region: str, times: dict, provenance: dict | None = None,
            manifest: dict | None = None, evidence_root: Path | None = None) -> dict:
    gear = _gear(conn)
    cut = times["outcome_event_cutoff"]
    jf = journal_funnel(conn, region, times, gear)
    lf = legacy_funnel(conn, region, times, gear)
    pro = prospective(conn, region, cut)
    jobs, lobs = jf.pop("_obs"), lf.pop("_obs")
    eligible_by: dict = defaultdict(int)
    for x in jobs:
        if x["confirmatory_eligible"]:
            eligible_by[x["key"]] += 1
    reqs = {}
    for key in sorted(jf["historical_funnel"]):
        reqs[key] = requirements(jf["clusters"].get(key), eligible_by.get(key, 0),
                                 pro["weeks_observed"])
        if key.endswith("gear_variant"):
            reqs[key]["blocked"] = "never recorded: no amount of time fills it"
        else:
            reqs[key]["blocked"] = ("the record versions seen lack the forecast source and"
                                    " quantity basis: no decision can become confirmatory"
                                    " until a record version provides them")
    lby: dict = defaultdict(list)
    for x in lobs:
        lby[x["key"]].append(x)
    review = reconfigure_review()
    man = manifest if manifest is not None else draft_manifest()
    coh = cohorts(jobs, man, cut)
    preflight = {"production": (provenance or {}).get("temporal_preflight"), "times": times}
    evaluation = evaluate(coh["confirmatory"], man, cut, reference=coh["exploratory"],
                          preflight=preflight, evidence_root=evidence_root)
    report: dict = {
        "header": {"readiness_version": READINESS_VERSION, "semantics_version": SEMANTICS_VERSION,
                   "region": region, "times": times,
                   "preregistration_sha256": prereg_sha256(),
                   "pinned_sha256": PREREG_DESIGN_SHA256, "provenance": provenance},
        "semantics": {"forecast": FORECAST_SEMANTICS, "outcome": OUTCOME_RULES},
        "tracks": TRACKS,
        "track_status": track_status(jf, evaluation, review),
        "reconfigure_review": review,
        "journal": jf,
        "cohorts": {"window": coh["window"], "counts": coh["counts"], "total": coh["total"],
                    "note": "every journal forecast observation is in exactly one cohort;"
                            " only the confirmatory one is scored"},
        "legacy_exploratory": {**lf, "metrics": {k: metrics(v, descriptive=True)
                                                 for k, v in sorted(lby.items())}},
        "prospective": pro, "horizon_usage": horizon_usage(conn, region),
        "planning_projection": planning_projection(conn, region),
        "requirements": reqs,
        "evaluation": evaluation,
        "gate": {"project_ready": evaluation["project_status"] == "evaluated",
                 "strata_ready": evaluation["strata_evaluated"],
                 "fitting": "pending: no model is fitted, no correction chosen",
                 "confirmatory_evaluation": "pending until an independently approved manifest"
                                            " opens a window and a stratum is evaluable"}}
    report["header"]["report_sha256"] = sha256(canonical(report))
    return report


def _fingerprints(folder: Path, stamp: str) -> dict:
    return ci.source_files(folder, stamp)


def run(folder: Path, stamp: str, work: Path, out: Path, settings: dict | None = None,
        manifest_path: Path | None = None, event_cutoff: int | None = None,
        available_by: int | None = None, keep_copy: bool = False) -> dict:
    """The reproducible entry point (readiness, and the confirmatory
    evaluation when an approved manifest is given): copies the backup,
    migrates the copy, records source fingerprints (checked unchanged at
    the end), effective settings, code identity, the three times and the
    temporal preflight."""
    folder, work, out = Path(folder), Path(work), Path(out)
    for a, b in ((folder, work), (folder, out)):
        if ci._overlap(a, b):
            raise ReadinessError(f"{b} may not overlap the backup folder")
    if out.exists() and any(out.iterdir()):
        raise ReadinessError(f"{out} is not empty: never written over")
    manifest = None
    if manifest_path is not None:
        manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    files = _fingerprints(folder, stamp)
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
            times = vb.times_of(stored["now"], event_cutoff, available_by)
            effective = ci.effective_settings(stored["settings"] or {})
            prov = {"backup": {"stamp": stamp, "files": files},
                    "statistics_run": {k: stored[k] for k in ("now", "run_id", "basis",
                                                               "settings_hash")},
                    "settings_source": "given" if settings is not None else "backup",
                    "effective_settings_sha256": sha256(pitbacktest.canonical(effective)),
                    "code": {**pitbacktest.code_version(), "package_sha256": ci.code_hash()},
                    "temporal_preflight": vb.temporal_checks(conn, REGION, times),
                    "schema_after_migration": ci.schema_of(conn),
                    "times_note": "the evidence event cutoff, the import availability and"
                                  " the statistics computation time are kept apart"}
            rep = compute(conn, REGION, times, prov, manifest,
                          Path(manifest_path).resolve().parent if manifest_path else None)
        finally:
            conn.close()
    finally:
        if not keep_copy:
            shutil.rmtree(copy, ignore_errors=True)
    if _fingerprints(folder, stamp) != files:
        raise ReadinessError("the backup files changed during the run")
    out.mkdir(parents=True, exist_ok=True)
    (out / "readiness.json").write_text(json.dumps(rep, indent=1, sort_keys=True, default=str),
                                        encoding="utf-8")
    (out / "preregistration.json").write_text(
        json.dumps(draft_manifest(), indent=1, sort_keys=True), encoding="utf-8")
    if manifest is not None:
        (out / "evaluation.json").write_text(
            json.dumps(rep["evaluation"], indent=1, sort_keys=True, default=str),
            encoding="utf-8")
    return rep


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("backups")
    ap.add_argument("stamp")
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--settings", help="a JSON file of the statistics settings (when the"
                                       " backup does not record them)")
    ap.add_argument("--manifest", help="an approved preregistration manifest: also runs the"
                                       " confirmatory evaluation (evaluation.json)")
    ap.add_argument("--event-cutoff", type=int, help="the outcome event cutoff (default: the"
                                                     " statistics time)")
    ap.add_argument("--available-by", type=int, help="evidence imported by then (default:"
                                                     " the event cutoff)")
    args = ap.parse_args(argv)
    try:
        settings = (json.loads(Path(args.settings).read_text(encoding="utf-8"))
                    if args.settings else None)
        rep = run(Path(args.backups), args.stamp, Path(args.work), Path(args.out), settings,
                  Path(args.manifest) if args.manifest else None, args.event_cutoff,
                  args.available_by)
    except (ReadinessError, ci.ImpactError, sqlite3.Error, json.JSONDecodeError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({"report_sha256": rep["header"]["report_sha256"],
                      "project_ready": rep["gate"]["project_ready"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
