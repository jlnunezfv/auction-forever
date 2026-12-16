# 26 — PR 10G: forecast validation readiness gate

Phase 0, after PR 10F (report 25) and the D1 safety change (report 25A).

**Status:** version 1, unmerged until independent review and explicit approval. Nothing is fitted, recalibrated, activated or deployed.

**Objective.** Find out whether the probabilities the app recorded match the events they claim. Valid prospective evidence is needed before anyone decides whether recalibration is necessary. This PR builds the gate and the preregistered evaluation. It does not fit a model to complete the roadmap.

**Verdict on the real backup (20261213-130333): NOT READY.**

- The Decision Journal holds no decision. The backup predates Price Broker 2.10.0, the first version with the prospective journal.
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

- **Journal:** 0 decisions in the backup, so the first and last prospective dates are unknown. Price Broker 2.10.0 (record version 2) was installed on 14-12 and its in-game checks were partly run. A backup taken after that date will contain its decisions.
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
