# 26 — PR 10G: forecast validation readiness gate

Phase 0, after PR 10F (report 25) and the D1 safety change (report 25A).

**Status:** version 3, after the final independent review of 16-12-2026 (§13), which authorised the merge once its three corrections, the regression tests, a repeated real analysis and green CI were in place. The review approved the NOT READY conclusion and the decision not to recalibrate. Merge is not operational acceptance, activation or deployment. Nothing is fitted, recalibrated, activated or deployed. Sections 1-11 describe version 1, §12 version 2 and §13 version 3; a later section prevails.

**Objective.** Find out whether the probabilities the app recorded match the events they claim. Valid prospective evidence is needed before anyone decides whether recalibration is necessary. This PR builds the gate and the preregistered evaluation. It does not fit a model to complete the roadmap.

**Verdict on the real backup (20261213-130333): NOT READY.**

- The Decision Journal holds no decision on this backup. (Correction in §12.1: the prospective journal was introduced by PR 6 in Price Broker 2.8.0; 2.10.0 introduced record version 2 and broader decision coverage.)
- Even at the upper bound of what the journal could record at the observed posting activity, the minimum sample takes:
  - at least 21 weeks at 8 h;
  - at least 55 weeks at 24 h;
  - forever at 2 h, because no post uses "Sell within 2 h".
- Gear-specific probabilities (Track D) can never be evaluated as things stand: they are never recorded per decision.
- Evidence coverage, not model complexity, is the binding limit.

## 1. What was built

`downloader/auction_forever/readiness10g.py` runs offline, on a migrated throwaway copy of a backup. It reuses the reconciliation of PR 9 (`accounting.Book`) and the target rules of PR 10D (`selectionbias.outcome`).

| Part | Function | What it gives |
|---|---|---|
| Versioned semantics | `FORECAST_SEMANTICS`, `OUTCOME_RULES` (`10g-semantics-v1`) | What each recorded forecast claims; how its outcome is decided |
| Tracks A-E | `TRACKS`, `track_status` | One estimand, evidence and metric set per track, never pooled |
| Track A Reconfigure review | `RECONFIGURE_REVIEW`, `reconfigure_review` | Every rule of `reconfigure.BUILDERS`: what it changes, what it rests on, the evidence needed first |
| Journal funnel | `journal_funnel` | 13 steps per horizon x family, with outcome states and clusters |
| Legacy funnel | `legacy_funnel` | `rec_journal` 8 h forecasts with a heuristic link: **exploratory only** |
| Outcome | `target_b`, `timing_sensitivity` | Target B, full stack; timing-uncertain bounds; "any unit" disagreement |
| Metrics | `brier`, `auc`, `reliability`, `metrics` | Brier, calibration-in-the-large, reliability / ECE, AUC, item-cluster bootstrap |
| Evidence needed | `requirements`, `prospective`, `horizon_usage`, `planning_projection` | Missing observations, items, days and weeks per stratum |
| Preregistration | `PREREGISTRATION`, `prereg_sha256` | The frozen design and its hash |
| Evaluation | `evaluate` | Fail-closed: `not_evaluable` with every reason, unless every condition holds |
| CLI | `python -m auction_forever.readiness10g <backups> <stamp> --work W --out O [--settings S]` | `readiness.json`, `preregistration.json`; refuses to write over or into the backups |

Tests: `tests/test_readiness10g.py` (27). The full suite has 1089 tests, all passing. ruff and mypy are clean; the module is added to the mypy file list.

## 2. Forecast and outcome semantics (version `10g-semantics-v1`)

### 2.1 Recorded forecasts

**General full-stack chance (Track C).** This is the app's `c<h>` for the item (`item_kpis.rec_prob_<h>h`, chance source `cs` model / market / market+own).

It claims the following: a listing at the recommended price, of the app's usual stack, at least h hours long, sells every unit within h hours.

The journal records it (fields `p` / `ph`) only under these conditions (`Data.ChanceFor`):

- the posted price equals the recommended price;
- the quantity equals the chance's basis;
- the listing is at least h;
- and only for the "Sell within" horizon of that moment. There is one horizon per decision.

**Gear variant chance (Track D).** This is the historical sold share of an item + suffix (`cs variant…`). It is not a chance at a price. `Data.ChanceFor` never returns it, so **it is never recorded as a decision forecast**.

**The model family is not recorded.** The decision record does not hold `cs`. The family is therefore *inferred*: every recorded chance is general full-stack, because the addon never records a variant chance. Its sub-source (model / market / market+own) is unknown.

**Legacy forecasts.** `rec_journal.rec_prob_8h` is written at each export for held, listed or posted items. Its limits:

- 8 h only;
- `at` is the statistics time, not the export time;
- the stack basis and the model version are not stored;
- it is linked to a post heuristically (`ownresults.journal_promises`: the newest row in the 24 h before the post, price within 2 %).

### 2.2 Outcome rules

- **Target B**, the estimand approved in PR 10D: the contracted listing is at least h hours. A shorter listing is outside the population, whatever its outcome.
- **Unit: full stack.** Every posted unit must sell within h. "Any unit" is computed as a semantics sensitivity, and the disagreements (partial sales) are counted.
- **Sale time.** A sale happened at or before its mail, and never after its listing ended. The primary rule takes the mail time, which is the latest possible sale time.
- **Timing uncertainty.** If a sale may have happened up to 1 h before its mail (reference lag), an observation whose sale may fall on either side of h is *timing-uncertain*:
  - it is kept in the primary score at its mail-time value;
  - it is bounded by 0 and 1 in the sensitivity;
  - lags of 1, 2, 4 and 8 h are reported.
- **Cancellation.** A cancellation before h, without a complete sale by then, is censored: counted, outside the primary population, and scored as 0 in a sensitivity.
- **Identity.** An ambiguous mail-to-post identity is never an outcome. Confirmed API identity is **not** required for own-post evaluation: the forecast-to-post link (journal) and the mail-to-post link (reconciliation) are established independently.
- **Completeness and maturity.** The outcome must be complete, from exact or unique evidence, or already decided by a complete sale. The decision must satisfy decision + h + 24 h ≤ the cutoff, a rule that does not depend on the outcome.

## 3. The five tracks

| Track | Estimand | Evidence required | Metrics | Status on this backup |
|---|---|---|---|---|
| A | Classification truth of market events; unknown-outcome weights; for each Reconfigure rule, whether its change improves its own target | An independently confirmed truth set of *market* events; a preregistered per-rule comparison on later data | Confusion tables with denominators and grades; the metric each rule claims to move, with a CI | not evaluable |
| B | Market units sold per day and its corrections (D1 neutral, D4 off) | Identified market sales, including identified hidden intrahour sales | Relative error of units per day by segment | not evaluable |
| C | P(every unit sold within h \| listing ≥ h at the recommended price, usual stack) | Recorded journal forecasts passing the funnel | Brier (primary), calibration-in-the-large, reliability, ECE, AUC | not evaluable (0 decisions) |
| D | The gear plan's chance on its own semantics (variant share, not price-conditioned) | A recorded gear forecast per decision | As C, on its own population | **blocked:** never recorded |
| E | The outcome of the listing actually chosen (target A); gold per decision against a champion | Recommendation and action, outcomes, linked costs, a built champion | Paired economic differences with CIs | not evaluable (10A readiness_10h) |

Target B calibration (C) is not classification truth (A). C and D are never pooled. The economic policy (E) is never scored with a calibration metric.

## 4. Readiness funnels

### 4.1 Decision Journal (confirmatory source), per horizon x family

The 13 steps are listed in `J_STEPS`:

1. post decisions;
2. forecast recorded;
3. model version recorded (addon version and exported model blocks);
4. temporal provenance (computed ≤ published ≤ loaded ≤ decision; snapshot ≤ computed; recommendation ≤ decision);
5. recommendation recorded;
6. action compatible (POST at the recommended price, quantity and duration; listing ≥ h);
7. execution not contradicted (confirmed executions are counted apart);
8. one consistent linked post;
9. no conflict;
10. target B listing;
11. mature;
12. outcome complete and unambiguous;
13. event decided without timing uncertainty.

Strata are `2h|8h|24h` × `general_full_stack` (gear items with a general chance form their own stratum, `|gear_item`) plus `gear_variant`, which is always 0 by construction. Clusters are reported per stratum: items, variants, days, the largest item's share, the item ICC and the design effect.

**Real backup:** 0 decisions in every stratum.

### 4.2 Legacy recorded forecasts (exploratory only, 8 h)

| Step | Posts |
|---|---|
| posts (01-12 to 13-12) | 430 |
| a `rec_journal` row of the item in the 24 h before | 87 |
| price within 2 % of it (heuristic link) | 41 |
| listing ≥ 8 h (target B) | 13 |
| mature | 10 |
| outcome complete and unambiguous | 10 |
| decided without timing uncertainty (1 h lag) | 10 |

`rec_journal` starts on 05-12, so the posts of 01-12 to 04-12 have none. The median forecast age at posting is 0.65 h.

Exploratory metrics, **not evidence**:

- 8 non-gear posts: mean forecast 0.48, event rate 0.63, Brier 0.232, "any unit" Brier 0.222 (1 partial sale);
- 2 gear-item posts.

No cluster interval is possible with fewer than 20 items, and no reliability bins with fewer than 30 observations. These numbers cannot support any statement about calibration.

## 5. Prospective observations and operational status

- **Journal:** 0 decisions in the backup, so the first and last prospective dates are unknown. The journal exists from Price Broker 2.8.0 (PR 6, record version 1); 2.10.0 (PR 8, record version 2) was installed on 14-12 and its in-game checks were partly run. A backup taken after that date will contain its decisions.
- **Operational acceptance:** `validationbaseline.JOURNAL_OPERATIONALLY_ACCEPTED = False`. The PR 8 acceptance is pending, and VENDOR / DE are not validated. `evaluate` refuses while this is False.
- **Confirmatory start:** set at approval, and never before 2026-12-17 00:00 UTC (`PREREG_NOT_BEFORE`). Every decision before it is exploratory.
- **A backup after 20-12 does not make the evidence sufficient by itself.** Its decisions count only when they pass the funnel and the stratum reaches its minimums.

## 6. Evidence still needed

| Stratum | Needed (× design effect) | Have | Items / days needed | Projection (planning only) |
|---|---|---|---|---|
| 2 h general | 385 | 0 | 20 / 14 | none: no post uses "Sell within 2 h" |
| 8 h general | 385 | 0 | 20 / 14 | ≤ 18.9 recordable posts a week, so **≥ 21 weeks** |
| 24 h general | 385 | 0 | 20 / 14 | ≤ 7.1 a week, so **≥ 55 weeks** |
| any h, gear variant | 385 | 0 | 20 / 14 | **blocked**: never recorded |

How the projection is computed (`planning_projection`): from the 430 posts over 1.7 weeks, count the posts the journal *could* have recorded at h. These are posts at the app's price with "Sell within" = h and a listing ≥ h. Only 69 of the 430 posts (16 %) were posted at the app's price, and 44 of those met the listing condition. "Sell within" was 8 h for 51 % of the posts, 24 h for 27 %, never 2 h, and unrecorded for 22 %.

The projection is an upper bound. The quantity basis, maturity, linking and completeness losses are not applied. The design effect is 1 until an item ICC can be estimated; with clustering the targets grow.

## 7. Track A: review of the Reconfigure advice

| Rule | Proposes | Kind | Rests on | Concern | Evidence before any change |
|---|---|---|---|---|---|
| sale_check | nothing (25A) | informational | D1 paired ids | cannot identify hidden sales or validate a setting | Track A truth set; Track B demand error |
| hidden_flow | nothing (25A) | informational | D4 scan-only listings | bought share not identified; D4 off | identified hidden sales (B) |
| backtest | the winning variant's settings | economic policy | one day's replay, best of several variants | multiple comparisons, no CI, chosen and judged on the same data; the caution asks for several days, but the plan proposes at once | Track E: preregistered paired comparison on a later window, CI excluding 0 |
| holdout | calib_method, survival_mode, calibration_cases | calibration | Brier / ECE of reconstructed chances | reconstructed forecasts, production labels (10E), short-listing selection (10D), ECE binning; a bad score does not say which setting helps | Track C on recorded forecasts, then a preregistered challenger |
| tiers | calibration_cases | calibration | per-tier grades | a grade C may only mean few examples; more cases cannot fix a label problem | Track C per tier with n and CI |
| intrahour | ingame_timing, lag_scans | data / operational | measured API delay | low risk; timing inputs, not a probability | repeated out-of-range measurements |
| promised | own_weight, recalibrate_on_own_results, sell_target, objective | calibration + economic | promised vs achieved (2 % heuristic link, target C) | target C mixes short listings (10D: the 24 h gap is mostly selection); mail-time outcomes; unknown model version; sell_target / objective change prices, not calibration | Track C confirmatory miscalibration on target B with CI; Track E for sell_target / objective |

Five rules propose changes. None rests on evidence this gate accepts. A test fails if a rule is added to `reconfigure.BUILDERS` without a review entry. Nothing in the app is changed here. The recommendation for 10H is §11.

## 8. The working hypotheses

| Hypothesis | Status on this backup |
|---|---|
| Historical apparent underestimation comes partly from incorrect outcome definitions | Supported by 10D/10E (target C vs B, label rules), **not confirmed here** on recorded forecasts. The 8 legacy observations (forecast 0.48, event rate 0.63) are too few to say anything. |
| Removing short-listing selection reduces the 24 h discrepancies | Shown in 10D (24 h: 89.5 % → 71.3 % target B, mostly gear) on reconstructed cases; **not testable here** (no recorded 24 h forecast). |
| 2 h validation is limited by sale-timing uncertainty | Plausible (10D: 2 h not identifiable). But here 2 h is limited first by **coverage**: no post uses "Sell within 2 h", so no 2 h chance would ever be recorded. |
| Evidence coverage, not model complexity, is the limit | **Supported:** 0 journal decisions; at most 16 % of posts at the app's price; ≥ 21 weeks (8 h) and ≥ 55 weeks (24 h) at the upper bound; gear never recorded. |
| Existing probabilities are adequate on a valid population | **Not testable**, and not rejected. No valid population exists yet. |
| General full-stack and gear plan calibrate differently | **Not testable:** gear forecasts are never recorded. |
| Label corrections improve or worsen accuracy | **Not testable on recorded forecasts.** 10E measured their effect on labels and exports, not on the accuracy of recorded forecasts. |
| A simpler model may be better | **Not assumed and not tested.** It needs a preregistered challenger trained on exploratory data and evaluated on a later window (10H). |

## 9. Preregistered evaluation design

The design is frozen in `PREREGISTRATION`, version 1. Its sha256 is `004933633a4f643a18c409fe616dc4d62e9b62ec88d440b7b29ab46008a39bcd`. Any change changes the hash, and `evaluate` refuses a different hash.

- **Populations.** Primary: journal POST decisions passing every funnel step. Strata: horizon × family (gear items apart), never pooled. Exploratory: everything before the confirmatory start, the legacy forecasts, and every backup examined in 10A-10F.
- **Outcome rules.** §2.2.
- **Minimum per stratum.**
  - 385 × design effect: a rate within ±0.05 at p 0.5, at 95 %;
  - ≥ 20 items and ≥ 14 days;
  - no item above 10 % of the stratum;
  - timing-uncertain observations ≤ 10 %;
  - ≥ 20 events and ≥ 20 non-events.
- **Primary metric.** Brier score of the recorded forecast.
- **Secondary metrics.**
  - calibration-in-the-large;
  - reliability on equal-count bins (at most 10, at least 30 per bin);
  - ECE only with ≥ 5 bins;
  - AUC only with ≥ 20 events and ≥ 20 non-events;
  - Brier skill against the exploratory base rate.
- **Intervals.** Percentile 95 % bootstrap resampling items (2000 draws, seed 20261216); days as a sensitivity.
- **Sensitivity bounds.** Timing-uncertain observations at 0 and at 1; censored cancellations as 0; "any unit" semantics.
- **Holdout.** Temporal. Confirmatory decisions are those at or after the start set at approval. Embargo: an exploratory observation whose outcome window (decision + h + 24 h) reaches the start is dropped from the reference. The PR 10A frozen item split is reported as a secondary check.
- **Champion and challengers.** The champion is the recorded production forecast. No challenger is fitted in 10G. A 10H challenger must be preregistered, with its training data (exploratory only), before the confirmatory window opens.
- **MDE.** Calibration-in-the-large: (z 0.975 + z 0.8) × sqrt(p(1−p) × deff / n). Brier differences are paired on the same observations.
- **Not evaluable when:**
  - a minimum is not met;
  - a reconstructed forecast is present;
  - an observation is before the start or immature;
  - the hash differs;
  - the journal is not operationally accepted.

## 10. Reproducibility

- **Real run:** backup 20261213-130333, statistics time 1797161539, run twice. Both runs gave identical `readiness.json` files: report sha256 `4173c89d886eb56553aee738b2af59181c4b0d4393c7f87fb5d1f60dcb786027`.
- **Outputs:** `/mnt/project-files/phase0/pr10g/real-20261213/`.
- **Command:** `python -m auction_forever.readiness10g <backups> 20261213-130333 --work W --out O --settings analysis.json` (about 15 s). The copy is deleted after the run, and an existing output folder is never written over.

## 11. Findings and recommendations for 10H

1. **Do not fit or recalibrate now.** No stratum is evaluable, and the legacy forecasts are exploratory, heuristic and already examined.
2. **Record what evaluation needs (journal record v3; a proposal, not implemented here):**
   - the chance source `cs`, the model family;
   - the chances at all three horizons, not only "Sell within";
   - the quantity basis of the chance;
   - for gear decisions, the variant chance with its own semantics.

   Recording all three horizons lets 2 h and 24 h fill in parallel with 8 h at no extra posting. Recording the gear chance is the only way Track D becomes evaluable.
3. **Operational acceptance of the journal first.** Finish the PR 8 in-game checks and the app import check. Then set the confirmatory start at approval. Until then, every decision is exploratory.
4. **Reconfigure.** The plans of backtest, holdout, tiers and promised should show their observations without proposing settings until their track is evaluable, as was done for sale_check and hidden_flow in 25A. sell_target and objective are economic policy (Track E), not calibration.
5. **Coverage.** At most 16 % of posts are at the app's price, and only those can carry a recorded chance. Whether that share should change is the user's trading decision, not a validation decision. The weeks in §6 assume it stays as it is.
6. **Read a later backup through the gate.** Rerun this tool on each backup after the confirmatory start. The confirmatory evaluation runs only when `evaluate` returns `evaluated` for a stratum.

**Restrictions kept.** No production recalibration, no label correction activation, no replacement demand multiplier, no automatic trading, no economic optimisation, no PR 10H. D4 stays off. C2 and the weighted-factor scenarios stay exploratory.

## 12. Independent review of 16-12-2026 (version 2)

The review approved the conclusion (NOT READY) and the decision not to recalibrate. It kept these findings: the frozen backup has no journal prediction; the legacy forecasts are exploratory only; forecast coverage is limited; the week estimates are conditional, optimistic planning projections; gear-specific forecasts are absent; tracks A-E need different evidence and metrics; no fitting or activation is justified. It asked for the corrections below before any merge.

### 12.1 Journal history (corrected)

The prospective Decision Journal was introduced by **PR 6 in Price Broker 2.8.0** (record version 1: the shown chance, the recommendation, the action, the data times, the model versions, the explicit post link and the execution records). **2.10.0 (PR 8)** introduced record version 2 and broader decision coverage. Journal inception is not 2.10.0. Code: `JOURNAL_HISTORY`, `JOURNAL_MIN_ADDON = (2, 8, 0)`; `prospective()` counts the journal from 2.8.0 and reports the record versions seen.

### 12.2 P0-86: strict confirmatory eligibility — Confirmed, corrected

**Evidence.** Version 1 had one lenient funnel: absent loaded, snapshot or recommendation times passed; the model family was only inferred; execution "not contradicted" was enough; the post had to match price, quantity and duration only; unknown import times were not checked.

**Correction.** `journal_funnel` now keeps two things apart for every decision with a recorded chance:

- the **historical-compatibility funnel** (`H_STEPS`, the lenient rule, used only to describe history);
- **confirmatory eligibility**: every check of `CONFIRMATORY_CHECKS` is evaluated and every failed reason is counted (`ineligible_by_reason`, and the first failed check per decision in `ineligible_by_first_reason`).

The confirmatory checks:

| Check | Rule |
|---|---|
| instrument | the record version must provide every field of `CONFIRMATORY_REQUIRES`; versions 1 and 2 lack the **forecast source (cs)** and the **forecast quantity basis**, an unknown version provides nothing (`INSTRUMENTS`, `instrument_gaps`) |
| horizon_supported / probability_finite | horizon in 2 / 8 / 24; a finite probability in [0, 1] (a decision with an unsupported horizon has its own stratum, `unsupported_horizon`) |
| model_version | addon version parseable and model versions recorded |
| provenance_strict | every time present and in order: newest statistics ≤ computed ≤ published ≤ file written ≤ loaded ≤ recommendation ≤ decision (`provenance_missing:<fields>` / `provenance_out_of_order`) |
| forecast_kind | only `recommendation_as_executed` (POST); `recommendation_terms_override` (OVERRIDE at the recommended price and quantity) is its own population, never pooled; actual-action forecasts are never recorded |
| execution_confirmed / execution_unambiguous | exec status confirmed and compatible; more than one confirmed execution record = ambiguous |
| explicit_link / one_post | link method explicit; exactly one post |
| identity | character and realm, market, item, suffix, quantity, duration, price; the post within `POST_WINDOW_S` (300 s) after the decision and equal to the recorded post time; an unknown realm or market cannot be checked and fails |
| no_journal_conflict / no_import_collision | decision conflicts (decisionjournal) and unreconciled import collisions of the post |
| availability_known | the post and every linked mail have an import time |
| target_b_listing / mature / outcome_identifiable | as §2.2, with censored or incomplete outcomes reasons of their own |

Confirmed API identity is not required. Regression tests: missing provenance (loaded; snapshot + recommendation), out-of-order provenance, invalid horizon, non-finite probability, unparseable version, conflicting character / realm / market, unknown realm / market, unknown record version, unknown availability, two confirmed execution records, unconfirmed execution, recovered link, journal conflict, overrides, and a clean decision eligible under a hypothetical complete instrument.

**Result on the real backup:** no decision at all. On any backup of record versions 1 or 2 **no decision can be confirmatory evidence** (instrument), whatever the time collected: this is now an explicit finding, not a hidden assumption.

**Residual limitation.** The instrument table is declared in code from the addon's record definition (Journal.lua), not read from the records. A new record version must be declared before its decisions can qualify.

### 12.3 P0-87: temporal outcome identification — Confirmed, corrected

**Evidence.** Version 1 scored a full sale mailed after h at its mail-time value (a failure) and called the 1 h lag a "reference"; that is an assumption, not an established bound. Cancellation timing was taken at the mail time.

**Correction.** `identify(o, h, lag=None)` is the primary, **unconditional** identification. A sale happened after the posting and at or before its mail, and never after the contracted end (a sale mailed after the end happened within the listing). No transaction time is invented.

- event: every sale mail by h;
- non-event: a unit never sold (expired; or cancelled when the cancellation is known to be after h);
- **timing-uncertain**: a full sale with a mail after h. It is unidentified (value None), never a failure, and bounded by 0 and 1;
- **censored_cancellation**: cancellation mail by h without every unit sold;
- **censoring_timing_uncertain**: cancellation mail after h (the cancellation may be before or after h);
- an incomplete post whose every unit sold is still an identified event.

The lags 1 / 2 / 4 / 8 h are **conditional sensitivities** (`by_lag`, `states_by_conditional_lag`), never the primary rule. Censoring may be informative; every censored case is counted per stratum (`outcome_states`), and the preregistration keeps the "censored as failure" sensitivity.

**Result on the real backup (legacy, exploratory):** 10 posts reach the outcome step: 6 events, 3 non-events and **1 timing-uncertain** under the unconditional rule. Under any assumed lag of 1 to 8 h the same post is a non-event. On this small sample the unconditional uncertainty is already larger than the 1 h convention suggests (1 in 10 against 0 in 10).

**Residual limitation.** A full sale mailed after h can never be identified as a non-event without a timing assumption; if such sales are frequent, the confirmatory rule (at most 10 % timing-uncertain per stratum) will keep strata closed until the instrument records the sale time (for example from the game's own sale event) or an approved, separately validated lag bound exists.

### 12.4 P0-88: Brier bounds — Confirmed, corrected

**Evidence.** `metrics()` took the minimum and maximum of two whole assignments (every uncertain outcome at 0, every one at 1). With forecasts 0.2 and 0.8 both unknown that gives [0.34, 0.34]; the true range is [0.04, 0.64].

**Correction.** `brier_bounds`: for each observation, the smaller and the larger feasible squared error (identified: its own; unidentified binary: min and max of c² and (1 − c)²), averaged. This is the exact range over every assignment. `rate_bounds` does the same for the event rate. The point Brier is computed on the identified observations only and labelled so. Tests: 0.2 / 0.8 → [0.04, 0.64]; 0.5 unknown (degenerate) → [0.25, 0.25]; fixed outcomes only; mixed fixed and uncertain; empty.

Real (legacy 8 h, 8 non-gear posts, descriptive only): Brier on the 7 identified 0.224, bounds [0.222, 0.232]; event rate bounds [0.625, 0.75] against a mean forecast of 0.48.

### 12.5 P0-89: confirmatory protocol integrity — Confirmed, corrected

**Evidence.** Version 1 accepted a caller-supplied boolean for operational acceptance and a caller-supplied start; it reported only strata that had observations; it did not check observation identity or uniqueness; the design hash was not pinned independently.

**Correction.**

- **Pinned design.** `PREREGISTRATION` version 2 (sha256 `0b37cd5c…`) is pinned in `PREREG_DESIGN_SHA256`, separately from the design, and in the committed manifest `docs/audit/evidence/10g_preregistration_v2.json`. A test fails if the design, the pin or the committed manifest differ.
- **Approval manifest.** The manifest binds the approval (status, approver, date), the confirmatory start (never before 17-12-2026 00:00 UTC; approval before it), the reading date (after the start; the evidence cutoff must cover it plus maturity), the allowed addon, record and model versions, the declared strata, and the operational acceptance evidence (date not after the start, a document and its sha256). The committed manifest is a draft: `manifest_problems` lists every reason it cannot authorise a reading.
- **No caller boolean.** `evaluate(obs, manifest, cutoff, reference)` has no acceptance argument; a test checks that one is refused.
- **Entry point.** `python -m auction_forever.readiness10g <backups> <stamp> --work W --out O --manifest approved.json` runs the readiness report and the confirmatory evaluation (`evaluation.json`) on a copy of a backup; `--event-cutoff` and `--available-by` set those times.
- **Windows.** Confirmatory = start ≤ decision < reading date; the base-rate reference must be recorded, before the start with its outcome window embargoed, and disjoint from the confirmatory decisions.
- **Strata.** Every declared stratum is reported, with zero observations too ("no observations"; gear variant "never recorded"); an observation of an undeclared stratum is refused. Readiness per stratum (`strata_evaluated`) is kept apart from the project's (`project_status`: every declared stratum evaluated).
- **Identity.** Every observation needs a decision id; decision and post ids must be unique.
- **Champions.** The predictive champion is the recorded production forecast. The economic Champion of PR 10H is the approved baseline trading policy; the two are named apart in the design.

### 12.6 P1-90: statistical design and reproducibility — Confirmed, corrected

- **Precision vs power.** 385 is a precision reference for one proportion, multiplied by the design effect; it is not the power of a paired Brier comparison. `paired_brier_mde` / `paired_brier_n` give the paired comparison's MDE and n from the SD of per-observation differences (for example SD 0.2 and a 0.02 difference need 785, and 385 detects only about 0.029). It is reported as "not computable" until a challenger is preregistered with that SD from exploratory data.
- **Two-way dependence.** Item and day ICCs with the unequal-cluster design effect 1 + ((1 + cv²) m̄ − 1) ρ, combined as item + day − 1 (`two_way_deff`). When an ICC is unidentified the needed sample is "unidentified" and planning values at ρ = 0.02 / 0.05 / 0.10 are shown; a confirmatory stratum with an unidentified design effect is not evaluable.
- **Bootstrap.** Two-way (pigeonhole) bootstrap resampling items and days independently, with item-only and day-only sensitivities; a draw with no weight is invalid, and below 95 % valid draws no interval is given.
- **Small samples.** Exploratory and small samples are descriptive only: counts, point values and bounds, no interval, no reliability, no AUC (`metrics(descriptive=True)`, used for the legacy forecasts).
- **Provenance.** The report records the backup files' sizes and sha256 (checked unchanged after the run), the statistics run and the effective-settings hash, the code identity, the schema after migration, the temporal preflight (status ok on this backup), and the three times kept apart (evidence event cutoff, import availability, statistics computation).

### 12.7 Real readiness analysis repeated

Backup 20261213-130333, run twice; both `readiness.json` files are identical (report sha256 `8dc3b4a9…`). Outputs: `/mnt/project-files/phase0/pr10g/real-20261213-v2/`.

- **Project: not ready; no stratum ready.** The evaluation refuses with the draft manifest (not approved, no start, no reading date, no allowed versions, no acceptance evidence).
- Journal: 0 decisions; confirmatory-eligible 0.
- Legacy (exploratory): 430 posts → 87 with a rec_journal row → 41 within 2 % → 13 listed ≥ 8 h → 10 mature → 10 identified or bounded → 9 identified unconditionally.

Planning projections per horizon are conditional and optimistic, not evidence. They give upper bounds of recordable posts per week, so the weeks are lower bounds:

| Horizon | Proxy | One horizon per decision (today) | All horizons recorded (10G.2 proposal) |
|---|---|---|---|
| 2 h | app price | none (no "Sell within 2 h") | 40.8 / week, ≥ 10 weeks |
| 8 h | app price | 18.9 / week, ≥ 21 weeks | 29.0 / week, ≥ 14 weeks |
| 24 h | app price | 7.1 / week, ≥ 55 weeks | 8.9 / week, ≥ 44 weeks |
| 2 h | exact recommended price | none | 18.5 / week, ≥ 21 weeks |
| 8 h | exact recommended price | 1.8 / week, ≥ 219 weeks | 4.4 / week, ≥ 88 weeks |
| 24 h | exact recommended price | none | 0.9 / week, ≥ 437 weeks |

The app-price proxy is the post's recorded "Sell within" price, which equals the recommended price only under some objectives. The exact proxy (the newest rec_journal price) covers only 87 posts over 1.1 weeks. The two bracket a wide range, and both are before the quantity-basis, linking, maturity, identity and timing losses and before the design effect.

### 12.8 Expected discoveries, checked

| Expected | Found |
|---|---|
| Some historical journal observations cannot qualify for confirmatory evaluation | Stronger: **none of record versions 1-2 can qualify** (no forecast source, no quantity basis) |
| Unconditional timing uncertainty is greater than the 1 h convention suggests | On the small legacy sample, 1 of 10 is timing-uncertain unconditionally and 0 under any assumed lag; direction confirmed, size not estimable |
| Improved instrumentation can materially accelerate evidence collection | Supported as a projection: recording all horizons opens 2 h and shortens 8 h / 24 h; the forecast source and quantity basis are preconditions, not accelerators |
| Different horizons and families require different sample sizes | Each stratum has its own design effect and minimums; the gear variant needs a recorded forecast first |
| A closed gate need not block unrelated engineering | The gate is an offline report; nothing in the app depends on it |

**Not done here (as asked):** no fitting, recalibration, economic change or activation. PR 10G.2 (forecast coverage and Decision Journal design) waits until these corrections are accepted.

## 13. Final independent review of 16-12-2026 (version 3)

The review approved the scientific conclusion, the methodological corrections of §12 and the architecture, and authorised the merge after three localised corrections. Version 3 changes the evaluation design, so the preregistration is now **version 3**, pinned as `PREREG_DESIGN_SHA256 = c6f9b443…`, with the draft manifest `docs/audit/evidence/10g_preregistration_v3.json`. The v2 file is kept unchanged. No confirmatory window has started: the manifest is a draft, and `APPROVED_MANIFESTS` is empty.

### 13.1 P0-89b: approval and evidence integrity — Confirmed, corrected

- **The acceptance document is verified.** `verify_acceptance` reads it relative to the evidence folder (the folder of the manifest given with `--manifest`) and compares its SHA-256 with the one recorded in the manifest. It refuses in four cases: no evidence folder, a path outside that folder, a missing file, or a hash that does not match. A document name and a hash string supplied by a caller verify nothing.
- **Model versions are explicit.** An empty `allowed_model_versions` is a structural problem. The check is a plain membership test, with no "empty means every version" shortcut.
- **Approval identity.** `manifest_identity` = SHA-256 of the complete canonical manifest: design, dates, versions, strata and acceptance evidence. A manifest authorises a reading only when this identity is listed in `APPROVED_MANIFESTS`, added by a reviewed commit with its approval record. Changing any field, such as the reading date, gives a different identity.
- **Three levels, kept apart.** `manifest_status` returns `draft`, `structurally_invalid`, `structurally_valid` (every field and the pin correct) or `independently_approved` (structurally valid, document verified and identity recorded). Only the last level is evaluable. Every evaluation output records the identity, the level, `acceptance_document_verified`, `identity_recorded` and every problem.
- **Tests.** Edited document, missing document, no evidence folder, path outside the folder, empty model versions, a structurally valid manifest that is not recorded, the draft level, a changed date giving a new identity, and the caller boolean still refused.

### 13.2 P0-89c: cohort separation — Confirmed, corrected

- **Cohorts before scoring.** `cohorts()` puts every journal forecast observation into exactly one cohort before anything is scored:
  - exploratory: no approved window, or before its start;
  - out_of_window: at or after the reading date, immature, or without a horizon;
  - incompatible: in the window but not confirmatory-eligible;
  - confirmatory.
- **Denominators.** Each count is reported per stratum against the original denominator (`all`), together with the total.
- **Only the confirmatory cohort is evaluated.** The exploratory cohort is the embargoed reference. Old incompatible records therefore cannot block a valid cohort. A test puts 900 old record-v1 observations, 40 incompatible and 10 late ones next to a valid cohort, and the valid cohort is still evaluated.
- **Explicitly included invalid observations fail.** `evaluate` stays fail-closed when an invalid observation is passed to it explicitly: reconstructed, not eligible, outside the window, version not allowed, or outcome not scorable. Every reason is reported.
- **Forecast identity.** Every journal forecast now carries `forecast_id = decision | horizon | kind`. Uniqueness is checked on that identity and on (post, stratum). One decision may carry 2 h, 8 h and 24 h forecasts (tested). A duplicated or missing identity is refused. The new journal format is not implemented.

### 13.3 P1-90b: protocol and metric consistency — Confirmed, corrected

- **Blocking preflight.** `preflight_problems` defines the prospective preflight. The production temporal preflight must be `ok`, and evidence must be available at or after the outcome event cutoff. A missing or refused preflight makes the evaluation `not_evaluable`. `compute` passes the run's own preflight, which is `ok` on the real backup.
- **Identified scores and full-population bounds, named apart:**
  - on identified outcomes: `brier_identified`, `citl_identified`, `event_rate_identified`;
  - over the full population: `brier_bounds_full`, `event_rate_bounds_full`, `citl_bounds_full`.
- **CITL bounds** = mean forecast − event-rate bounds, upper and lower swapped. They are consistent with the event-rate bounds by construction (tested).
- **Cancellation as failure.** This sensitivity is computed on the compatible censored population: the primary population of the stratum plus its censored cancellations (both kinds), each scored as a non-event. It gives Brier, event-rate and CITL bounds. The journal funnel now keeps censored observations for this purpose, and they no longer fail eligibility. Ambiguous and incomplete outcomes stay out.
- **Preregistered outputs not implemented** (`PROTOCOL_OUTPUTS`, reported in every evaluation):
  - the override population (declared, not scored);
  - the paired challenger comparison and its power (no challenger before 10H);
  - partial: conditional-lag sensitivities (state counts only, no metrics recomputed per lag);
  - restricted: reliability, ECE and AUC are computed on identified outcomes only, with no bounds.

### 13.4 Real readiness analysis repeated

Backup 20261213-130333, run twice; both `readiness.json` files are byte-identical (report sha256 `241af731…`). Outputs are in `/mnt/project-files/phase0/pr10g/real-20261213-v3/`.

- **Verdict: NOT READY.** No stratum is ready.
- **Manifest.** The draft manifest is at level `draft` (identity `7853895c…`). It is refused for: not approved, no start, no reading date, no allowed versions, no acceptance evidence, and identity not recorded.
- **Preflight passes.** The refusal comes from the manifest, not from the data times.
- **Cohorts.** 0 journal observations, so every cohort is empty and the window is none.
- **Legacy, exploratory and descriptive.** The funnel is unchanged from v2: 430 → 87 → 41 → 13 → 10 → 10 → 9 identified unconditionally. At 8 h, for the 8 non-gear posts:
  - `brier_identified` 0.224; `brier_bounds_full` [0.222, 0.232];
  - event rate [0.625, 0.75]; CITL bounds [−0.268, −0.143];
  - no censored cancellation, so the cancellation-as-failure sensitivity equals the primary bounds.
- **Planning projections** are unchanged (§12.7).

### 13.5 Expected discoveries, checked

| Expected | Found |
|---|---|
| Historical data cannot contaminate a valid prospective cohort | Confirmed by construction and by test: history goes to the exploratory or incompatible cohort, counted, never scored |
| An unverified acceptance document cannot authorise evaluation | Confirmed: an edited, missing or out-of-folder document, or no evidence folder, leaves the manifest `structurally_valid` and the evaluation `not_evaluable` |
| Metrics match their definitions | CITL bounds equal mean forecast − event-rate bounds; identified scores and full bounds are named apart; cancellation-as-failure uses the censored population |
| The 13-12 backup verdict stays NOT READY | Confirmed, twice identical |

### 13.6 Roadmap amendment

The 10G sequence is now:

- 10G.1 Readiness Gate (this PR)
- 10G.2 Addon UX Redesign and Operational Validation Experience
- 10G.3 Forecast Coverage and Decision Journal expansion
- 10G.4 Operational Acceptance
- 10G.5 Prospective Forecast Validation
- 10H Champion–Challenger Economics

The forecast-coverage proposals of §12 (journal record v3: forecast source, all horizons, quantity basis, gear chance) belong to 10G.3. They are not started under 10G.2, whose UX design brief follows separately after this PR merges.

**Not done here (as asked):** no fitting, recalibration, production activation or economic policy change; no new journal format.

