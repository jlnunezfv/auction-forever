# 23 — PR 10D: own-calibration selection bias

Phase 0, 15-12-2026. Roadmap step 3 of 04 §8.1. Audit items: A3-06 (sold-only API cases) and A3-37 (cancellations counted as failures). Builds on docs/audit/04, 07, 20 and 22.

Code:
* `downloader/auction_forever/selectionbias.py` (offline);
* additive helpers in `truthset.py` (`production_a` returns each case's key; `compute` hands its post rows to 10D in memory only);
* methodology section 36;
* tests `tests/test_selectionbias.py`.

The PR stays **unmerged** until an independent review and explicit approval. **Nothing in the app changes:**
* no consumer is moved;
* no price, statistic, offset or setting is written;
* no model is fitted or recalibrated;
* A2-01 stays off;
* nothing from 10E–10H is implemented.

The module reads a throwaway copy of a backup. It writes to that copy only inside a savepoint that is always rolled back (§2.3). The inputs hash is checked before and after the run.

**Status of the evidence.** Everything below is exploratory and descriptive. It comes from **one historical backup** (20261213-130333, house 114, market pve_horde). The event cutoff is the production statistics run time (1797161449). The labels are retrospective: outcomes are taken as stored.

**Reproduction.** Outputs are in `/mnt/project-files/phase0/pr10d/real-20261213/selectionbias.json`. The run was repeated twice with identical results:
* main analysis `e71419de…`;
* report `30b08e0e…`;
* inputs hash `14947c4be7dc06c2`, plus the SHA-256 of each backup file in `input_identity`.

Every number below says whether it is **measured** (counted on the data), **inferred** (a reading of measured numbers) or **unknown**.

## 1. Answer in short

* **The production sample is reproduced exactly.**
  * At the run time, `ownresults.cases` returns 387 cases: 379 posts and 8 API-seen sales.
  * The calibration and the promised check use the 381 cases on items with a model.
  * The stored run had exactly **one case fewer**: the API case of the Lunar Handwraps (auction 586040066), one of PR 10C's two possible overlaps. Removing that one case reproduces every stored figure to four decimals: observations per horizon 380 / 352 / 230, weighted cases 3,928.7004, weighted sales 2,040.5418, A/B arms 379.
  * The fill table is reproduced exactly at its own run time (245 cases, 151 sold), using only the posts and mails imported by then.
  * Why the run lacked that case is **unknown**. The backup does not record when a mail's API auction id was set.
* **The largest selection mechanism found is not the sold-only API cases. It is how production treats listings shorter than the horizon (measured).**
  * `Case.outcome(h)` counts a 2 h or 8 h listing that sold within h as a success.
  * The same listing, if it expired, is *censored* (left out).
  * So short listings can only enter a longer horizon as sales:
    * at 8 h, 29 of the 57 short listings enter, all as sales, and 28 are censored;
    * at 24 h, 144 of 294 enter, all as sales, and 150 are censored.
  * Leaving short listings out whatever their outcome changes the weighted sell rate:
    * 8 h: from 55.2 % to 50.8 % (−4.3 points, item-cluster 95 % interval −6.2 to −2.8);
    * 24 h: from 89.5 % to 72.9 % (−16.6 points, −24.2 to −10.3).
  * Leave-one-out from the full set gives −5.5 and −20.3 points, with the same sign.
* **The sold-only API cases (A3-06) have a small effect here, and its direction is not established (measured).**
  * Dropping all 8 changes the 8 h rate by −0.5 points (−1.3 to +0.2).
  * Dropping only the 2 possible overlaps changes it by −0.3 points (−0.7 to 0.0).
  * They are 2 % of the calibration's observations, and every one of them is a sale.
* **The unified pairing (D3) and outcome-independent maturity (D4) move the rates by less than 1 point (measured).**
  * D3: +0.3 points at 8 h, interval crossing 0.
  * D4: −0.5 points at 8 h, crossing 0. At 2 h it is +0.7 points (+0.3 to +1.2), because the immature recent cases at 2 h are all non-sales.
  * This contradicts the hypothesis that recent incomplete cohorts over-represent fast sales: at 2 h they over-represent non-sales, and at 8 h and 24 h the effect is not established.
* **Inclusion in the production calibration does not depend on the outcome overall (measured), but it does within gear and 2 h listings.**
  * Overall: of the posts with a complete, clean unified outcome, 95.2 % of sold posts and 95.6 % of unsold posts reach the calibration.
  * Gear: 79.5 % of sold posts vs 90.0 % of unsold (split sales A cannot pair).
  * 2 h listings: 82.9 % vs 90.3 %.
  * So the aggregate hides segment effects.
* **API linkability depends strongly on the outcome, and the dependence persists within every stratum (measured).**
  * A unique API link exists for 27.4 % of sold posts and 69.6 % of unsold posts (crude odds ratio 0.165).
  * Mantel–Haenszel odds ratio within strata: 0.20 by segment, 0.15 by duration, 0.18 by liquidity.
  * Sold posts mostly have **no** API candidate at all (114 of 208); unsold posts almost always have one (only 4 of 181 have none).
  * The mechanism is **not established** (§6).
* **The mechanisms do not simply add up (measured).** At 8 h the total change D0 → full is −6.2 points (−8.2 to −4.1). Its order-averaged (Shapley) split:

  | Factor | Points |
  |---|---|
  | listings shorter than the horizon | −4.9 |
  | API cases | −0.6 |
  | maturity | −0.5 |
  | pairing | −0.1 |

  The pairing's step ranges from −0.6 to +0.3 depending on order, so it is order dependent and is not credited to one correction.

## 2. The production calibration inventory (§4 of the brief)

### 2.1 Selection flow (measured, run time 1797161449)

| Step | Count |
|---|---|
| posts in the 60-day window | 430 |
| … in the market's houses | 430 |
| paired by A (one mail, same quantity, own auction id first, else first mail in window) | 379 post cases |
| API-seen sales whose auction no post used (`ownresults.cases` second loop) | 8 API cases |
| **cases returned by `ownresults.cases`** | **387** (weights 3.28–4.97, sum 1,582.9, Kish ESS 383.2) |
| cases on items with a model (analysis' active rule: p50 and ≥ 5 sold units) | 381 (6 without a model) |
| observations with a defined outcome, 2 h / 8 h / 24 h | 381 / 353 / 231 (8 API each) |
| weighted observations, 2 h / 8 h / 24 h | 1,557.5 / 1,431.9 / 953.8 |
| sold, 2 h / 8 h / 24 h | 97 / 190 / 207 |
| Kish ESS, 2 h / 8 h / 24 h | 377.2 / 349.7 / 228.8 |
| item-cluster ESS at 8 h (ICC 0.26, design effect 1.30, 163 items) | 271 |

Posts that never reach the calibration (the universe is the posts with a complete, clean unified outcome):

| Reason | Posts |
|---|---|
| no A post case, sold (split sales) | 8 |
| no A post case, not sold | 3 |
| no A post case, partial | 1 |
| no model for the item | 6 |

### 2.2 Who consumes what (code, measured)

| Consumer | Code | Population | Weights | Outcome rule |
|---|---|---|---|---|
| calibration (isotonic choice + offsets) | `ownresults.correct` | cases on items with a model, each horizon with a defined `Case.outcome(h)` | `OWN_WEIGHT` 5 × half-life 21 d | sold within h = 1; sold later = 0; ended ≥ h unsold = 0; ended before h = censored |
| promised vs achieved | `ownresults.write_promised` | the calibration's stamps | unweighted share | same |
| A/B arms | `backtest.ab_rows` (on the calibration's `own`) | cases with a positive time: 380 here (379 stored) | none | **sold = `sold_after` set**: every API case is a sale; a cancellation is a failure (A3-37) |
| rules A/B | `rulesab.rows` | cases posted in the test window with an end: 22 here, 1 API | none | sold = `sold_after` set; a cancellation is a failure (A3-37) |
| fill table offset | `filltable.own_offset` (its own daily run) | no suffix, an item in the statistics without a gear rate, `outcome(8)` defined, market book with daily demand > 0: 245 | 1 | `outcome(8)` |

The 387 cases of `ownresults.cases` are therefore not what every model consumes. The calibration and promised check see 381; the A/B arms see 379 in the stored run; rules A/B see 22; the fill table, on another day, sees 245.

### 2.3 Fidelity to the stored run (measured)

| Figure | Reproduced | Stored | After removing `api:114:586040066` |
|---|---|---|---|
| observations 2 / 8 / 24 h | 381 / 353 / 231 | 380 / 352 / 230 | equal |
| weighted cases | 3,943.1962 | 3,928.7004 | equal |
| weighted sales | 2,050.2057 | 2,040.5418 | equal |
| A/B arm cases | 380 | 379 | equal |
| fill table (its run time 1797079209) | 245 cases, 151 sold | 245, 151 | — |

* `explain_by_one_removal` tries every single case. Only this one makes every stored figure match.
* The fill table needed the evidence vintage. Posts and mails imported after its run (28 posts, 31 mails) are removed inside a savepoint that is always rolled back. Without that step the reproduction gave 258 cases.
* That the reproduction is exact supports the analysis' active rule as the proxy for "items with a model": it reproduces the 381.

**What this shows:** the stored calibration did **not** contain one of the two possible overlaps of PR 10C, but the same code on the same backup does now. A consumer's sample can depend on when a mail's API auction was matched (inferred; the cause is unknown).

### 2.4 Model availability and forecast semantics

* The calibration fits offsets on `raw_chances`: the model of the run, replayed at the posting hour.
* The chance actually shown at posting was **not recorded** for these posts (the decision journal starts after this backup). The "8 h journal" promise covers 21 cases.
* Rebuilding shown forecasts from statistics computed afterwards is not allowed (brief §6). So the fitted offsets, Brier and ECE of the other scenarios are **not evaluable**, and they are not reported.

## 3. Outcome semantics (§6, measured on the 430 posts of the market)

| Definition | Posts |
|---|---|
| any units sold | 209 |
| all units sold | 208 |
| complete non-sale | 180 |
| partial sale | 1 |
| cancellation | **0** (no cancellation mail in this backup) |
| unresolved or ambiguous | 41 |

**Sold before h (all units, the last sale mail within h + ¼ h):**

| Horizon | 1 | 0 | Unknown or censored |
|---|---|---|---|
| 2 h | 101 | 288 | 41 |
| 8 h | 190 | 168 | 72 |
| 24 h | 208 | 23 | 199 |

**Rules applied:**
* A cancellation before h is **censored**, never a failure (A3-37). The calibration's `Case.outcome` already does this. The A/B arms and rules A/B do not: they count a cancellation as unsold.
* **A3-37 is therefore present in code, but has no effect on this backup:** there are 0 cancellation mails.
* **Maturity per event.** "Sold within h" is mature once `posted_at + h + 8 h ≤ cutoff`. The 8 h is the longest sale-mail lag seen (PR 9 D-1: up to 7.6 h). The rule does not depend on the outcome, so fast sales are not admitted earlier. This replaces the 168 h accounting horizon for 2 / 8 / 24 h forecasts.

## 4. Scenarios (§5)

**Factors.** The brief's order D1 → D6 is kept for naming. A fourth factor was added *before* running the comparisons, because the inventory (§2.2) showed that production's outcome rule censors short listings depending on their outcome:
* **D4b, listings:** `asymmetric` is production (a short listing counts if it sold, is censored if it expired); `symmetric` leaves every known listing shorter than h out, whatever the outcome.

**Why the order is not fixed.** The mechanisms are not independent:
* U pairs different posts, so it changes which short listings exist;
* API cases have no listing, so the listing factor never touches them.

So all 24 combinations are computed, and effects are reported in three ways:
* one factor from D0;
* leave one out from the full set;
* Shapley averages over all 24 orders.

Intervals are a paired item-cluster bootstrap (1,000 draws, seed 20261215, 164 items). They are nominal, for a descriptive comparison of overlapping samples, and are not a test.

**Weighted sell rate (calibration consumer, items with a model):**

| Scenario | 2 h | 8 h | 24 h | n at 8 h | Kish ESS at 8 h |
|---|---|---|---|---|---|
| D0 production | 26.1 % | 55.2 % | 89.5 % | 353 | 349.7 |
| D1 without sold-only API cases | 26.1 % | 54.6 % | 89.5 % | 345 | 341.9 |
| D2 without the 2 possible overlaps | 26.0 % | 54.8 % | 89.4 % | 351 | 347.8 |
| D3 unified (ambiguous, conflicts and collisions out) | 27.0 % | 55.4 % | 89.8 % | 360 | 356.8 |
| D4 maturity per event | 26.8 % | 54.7 % | 89.7 % | 350 | 346.9 |
| D4b short listings out whatever the outcome | 26.1 % | 50.8 % | 72.9 % | 324 | 321.0 |
| full (D1 + D3 + D4 + D4b) | 27.7 % | 49.0 % | 70.0 % | 314 | 311.4 |

**Effects in points (difference, 95 % item-cluster interval):**

| h | Factor | One factor from D0 | Leave one out | Shapley | Direction |
|---|---|---|---|---|---|
| 2 | API cases | −0.05 (−0.7, +0.6) | −0.01 | −0.03 | not established |
| 2 | pairing | +0.9 (−0.2, +2.3) | +0.9 | +0.9 | not established |
| 2 | maturity | +0.7 (+0.3, +1.2) | +0.7 (+0.3, +1.3) | +0.7 | up |
| 2 | listings | 0 | 0 | 0 | none (no listing shorter than 2 h) |
| 8 | API cases | −0.5 (−1.3, +0.2) | −0.7 (−1.7, +0.2) | −0.6 | not established |
| 8 | pairing | +0.3 (−0.8, +1.5) | −0.6 (−1.4, +0.2) | −0.1 | not established; order dependent |
| 8 | maturity | −0.5 (−1.1, 0.0) | −0.6 (−1.3, 0.0) | −0.5 | not established |
| 8 | listings | −4.3 (−6.2, −2.8) | −5.5 (−7.4, −3.4) | −4.9 | **down** |
| 24 | API cases | 0.0 (−0.5, +0.8) | −1.1 (−3.7, +1.4) | −0.6 | not established |
| 24 | pairing | +0.3 (−0.1, +0.7) | +1.1 (0.0, +2.8) | +0.5 | not established |
| 24 | maturity | +0.2 (−1.5, +2.2) | −1.3 (−5.9, +4.6) | −0.8 | not established |
| 24 | listings | −16.6 (−24.2, −10.3) | −20.3 (−29.9, −11.7) | −18.7 | **down** |

**Totals D0 → full:**
* 2 h: +1.6 points (−0.1, +3.4);
* 8 h: −6.2 (−8.2, −4.1);
* 24 h: −19.6 (−29.3, −9.8).

**Contrary evidence and caution for the listings factor:**
* Within the 8 h horizon, the rates of 8 h listings (44.8 %) and of 24 h listings (65.1 %) do not change. The whole drop comes from the 2 h listings, which are 100 % sold at 8 h **by construction**: only their sales can enter.
* At 24 h the symmetric rule keeps only 24 h listings (87). That is a different population (composition change), not only a bias removed.
* Whatever the target event, the production rule cannot be unbiased:
  * "sold within h when listed at least h": an expired short listing is censored and only short sales enter, so the rate is inflated;
  * "sold within h with its own listing": an expired short listing is a true 0 that is dropped, so the rate is inflated even more.

  The *direction* (production's rate too high) therefore holds under both targets (inferred). The *size* depends on the target.
* A changed average does not mean a bias is removed (brief §8).

**Segments at 8 h (weighted, D0 → full):**

| Segment | D0 | Full |
|---|---|---|
| commodity | 76.2 % | 70.5 % |
| gear | 33.2 % | 29.2 % |
| other | 42.3 % | 36.7 % |

## 5. Inclusion conditional on the outcome (§7, measured)

Universe: 389 posts with a complete, clean unified outcome. "Included" means it reaches the production calibration (an A post case on an item with a model).

| Stratum | Sold: included | Not sold: included |
|---|---|---|
| all | 198 / 208 (95.2 %) | 173 / 181 (95.6 %) |
| gear | 31 / 39 (79.5 %) | 63 / 70 (90.0 %) |
| commodity | 117 / 118 (99.2 %) | 48 / 49 (98.0 %) |
| 2 h listings | 29 / 35 (82.9 %) | 28 / 31 (90.3 %) |
| 8 h listings | 115 / 115 (100 %) | 122 / 127 (96.1 %) |
| liquidity q1 | 1 / 2 | 18 / 22 |
| liquidity q4 | 180 / 188 (95.7 %) | 128 / 132 (97.0 %) |
| smart mode | 153 / 163 (93.9 %) | 120 / 128 (93.8 %) |

* Inference: legacy pairing under-includes **sold gear and sold 2 h listings** (split sales).
* It does **not** under-include smart mode differently by outcome.
* The hypothesis "legacy pairing disproportionately excludes two-hour, gear and Smart-mode observations" is supported for 2 h and gear, and **not** for Smart.

## 6. API-link selection (D5, §8 questions 5–6)

* **Overall (measured):**
  * linked: 57 / 208 sold (27.4 %) vs 126 / 181 not sold (69.6 %);
  * crude odds ratio 0.165.
* **Within strata (measured):**
  * Mantel–Haenszel OR: segment 0.20, duration 0.15, liquidity 0.18;
  * per stratum: commodity 0.10, gear 0.33, other 0.28; 2 h 0.37, 8 h 0.12, 24 h 0.17.

  The imbalance **persists within category, duration and liquidity** (Q5: yes).
* **Link classes by outcome:**

  | Class | Sold | Not sold |
  |---|---|---|
  | unique | 57 | 126 |
  | ambiguous | 37 | 51 |
  | none | **114** | **4** |

  Sold posts mostly have no API candidate at all.
* **API pictures before the sale mail** (house 114: 332 pictures, median gap 1.0 h, max 2.0 h):

  | Pictures before the sale mail | Sold posts linked |
  |---|---|
  | none | 3 / 20 (15 %) |
  | one | 8 / 25 (32 %) |
  | two or more | 46 / 163 (28 %) |

  Linking by hours to the first sale mail:

  | Hours to the first sale mail | Linked |
  |---|---|
  | 0–1 h | 7 / 35 (20 %) |
  | 1–2 h | 8 / 55 (15 %) |
  | 2–8 h | 34 / 99 (34 %) |
  | 8–24 h | 8 / 19 (42 %) |
* **Question 6: is the imbalance consistent with sales disappearing before the next picture?** Only partly (inferred):
  * sold posts with no picture before their sale mail are rarely linked;
  * but sold posts with two or more pictures are still linked far less often than unsold posts (28 % vs 70 %);
  * the mail lags the sale by up to hours (D-1), so "pictures before the sale mail" overstates how long the auction was visible.

  The mechanism stays **not established**, and it is 10E's subject. The association does not establish a cause (§7 of the brief).

## 7. Unknown outcomes: bounds (measured)

Worst and best cases for "all units sold" over the 430 posts, with unknown outcomes set to 0 or 1 (no missing-at-random assumption):

| Group | Observed (known only) | Bounds | Unknown |
|---|---|---|---|
| all | 53.5 % | 48.4 %–57.9 % | 41 |
| commodity | 70.7 % | 64.1 %–73.4 % | 17 |
| gear | 35.8 % | 32.8 %–41.2 % | 10 |
| other | 45.1 % | 40.2 %–51.2 % | 14 |

## 8. Repeated listings and weights (Q7, measured, 8 h)

* **Dependence:** ICC by item 0.26, design effect 1.30, up to 17 listings of one item. 353 observations are worth about 271 independent ones.
* **Weights vs observations:** the weights barely change the segment shares (commodity 45.1 % of the weight vs 43.6 % of the observations), because all cases are recent (weights 3.3–5.0).
* **Concentration:** the top 5 items hold 15.8 % of the weight; the top 20, 39.1 %.

## 9. Answers to the brief's questions (§8)

1. **After removing the 8 sold-only API cases:** 8 fewer observations per horizon. Weighted rate −0.05 / −0.5 / 0.0 points at 2 / 8 / 24 h, intervals crossing 0. Measured, small; direction not established.
2. **The 2 suspected duplicates:** −0.15 / −0.3 / −0.1 points, intervals touching 0. One of them was not in the stored run at all (§2.3).
3. **Unified pairing vs the mature eligible population:**
   * The calibration's defined observations at 8 h rise from 353 (A) to 360 (U).
   * With maturity and symmetric short listings: 314 (full, U) vs 313 (A with the same rules).
   * PR 10C's 168 h clean cohort (95) is the wrong maturity for 2 / 8 / 24 h events and is not used here.
4. **Under-represented groups:** sold gear (−10.5 points of inclusion vs unsold gear) and sold 2 h listings (−7.4 points). Short listings that expired are always out of the longer horizons.
5. **API-link imbalance within strata:** yes. The Mantel–Haenszel OR is 0.15–0.20 in every stratification.
6. **Sales disappearing before the next picture:** only partly consistent; not established (§6).
7. **Weighting and repeated listings:**
   * weighting moves little: Kish ESS 349.7 of 353;
   * repeated listings matter more: item ESS 271 of 353;
   * the top 20 items carry 39 % of the weight.
8. **What can be investigated now:** the stored promised-vs-achieved gap at 24 h is 74.3 % promised vs 89.6 % achieved. The achieved side falls to 72.9 % when short listings are left out symmetrically. The promised side would change as well, and it cannot be recomputed without the model of that run. So part of the 24 h gap **may** be a measurement artifact of the outcome rule (inferred, not measured). At 8 h the same rule moves the achieved side by 4.3 points.
9. **Not identifiable without prospective data:**
   * the shown forecast at posting (Brier, ECE, real promise);
   * the counterfactual of a short listing over a longer horizon;
   * the cause of outcome-dependent API linkability;
   * when a mail's API id is set.
10. **Reinforce or offset:**
    * at 8 and 24 h, API cases, maturity and short listings all point down (their removal lowers the rate), but only short listings are established;
    * pairing is near 0 and order dependent;
    * at 2 h, maturity points up;
    * nothing offsets the short-listing effect on this backup.

## 10. Hypotheses of the brief: verdict on this backup

| Hypothesis | Verdict | Evidence |
|---|---|---|
| sold-only API cases bias upward | **direction consistent, not established** (−0.5 points at 8 h, interval crosses 0) | §4 |
| outcome-dependent API linkability biases downward | **supported for an API-linked yardstick** (OR 0.15–0.20 in strata); the production calibration does not use API linkability | §6 |
| the 2 suspected duplicates contribute to overestimation | **negligible here**; one was not in the stored run | §2.3, §4 |
| legacy pairing excludes 2 h, gear and Smart | **supported for 2 h and gear (sold posts); refuted for Smart** | §5 |
| recent incomplete cohorts over-represent fast sales | **refuted at 2 h** (they were non-sales); not established at 8 / 24 h | §4 |
| missing late sale mails over-represent negatives | **not measurable in the calibration**: a post without a mail is not a case. In the full universe, the bounds are 48.4–57.9 % | §7 |
| mechanisms partly offset | **not observed**; the established one dominates | §4 |
| the aggregate conceals segment effects | **supported**: inclusion by outcome differs in gear and 2 h but not overall | §5 |
| a simpler calibration with better evidence could beat a complex one with biased evidence | **not evaluable** without recorded forecasts | §2.4 |
| *(found)* short listings are included only when they sold | **established** at 8 h and 24 h | §4 |

## 11. Recommendations (not implemented)

* **10E (labels):**
  * define the predicted event per horizon explicitly (listing ≥ h, or the sale-within-h of the actual listing) before any relabelling;
  * treat the asymmetric short-listing rule as a label defect of the same family as A3-37;
  * study why sold posts have no API candidate (114 / 208) before using API-linked labels.
* **10F (global factors):** none of these effects is global. They are per horizon and per segment, so global demand factors should not absorb them.
* **10G (recalibration):**
  * only on a sample with an explicit event definition, outcome-independent maturity and symmetric censoring;
  * the forecast must be recorded at posting (journal) and evaluated on prospective data;
  * nothing here justifies recalibrating now.
* **Backlog:**
  * the moment a mail's API auction id is set should be recorded, so a consumer's sample can be reconstructed;
  * A/B arms and rules A/B should censor cancellations (A3-37) once cancellations occur.

## 12. Reproduction and limits

* **Command:** `python -m auction_forever.selectionbias <backups> 20261213-130333 <work> <out>` (about 40 s).
* **Recorded with the result:** input fingerprints, effective parameters (`parameters`), vintage, event cutoff, code hash, and a SHA-256 of every scenario's observation ids.
* **Limits:**
  * one backup, about 2 weeks of own posts;
  * 0 cancellations;
  * no recorded forecasts;
  * the backup predates the decision journal.

  The post-20-12 backup does not by itself make recalibration viable. Confirmatory evaluation needs prospective data that was not looked at here.
EOF
echo done