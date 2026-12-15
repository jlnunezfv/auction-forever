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

**Revision after the review of 15-12-2026 (§13).** §1–§12 are the first version (v1). §13 answers the review finding by finding and gives the v2 figures (`/mnt/project-files/phase0/pr10d/real-20261213-v2/selectionbias.json`, main analysis `80e7ebb0…`, report `4de3c4d2…`, twice identical). Where §13 differs, §13 wins; §14 (final corrections, v3: `real-20261213-v3/`, main `271c77df…`, report `21971680…`) supersedes the target A and B figures of §13 at 2 h and 8 h. In particular:
* the "exact reproduction" of §1–§2 is a match of **aggregate totals** only, which does not prove the same observations;
* the "short listings" mechanism of v1 is restated as a choice of **target** (§13.3);
* the closeness of 74.3 % promised and 72.9 % achieved at 24 h is **not** evidence of calibration: the populations differ.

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
## 13. Review of 15-12-2026: findings, corrections and v2 figures

The review did not authorize the merge. Each finding gets a verdict (Confirmed / Partially / Refuted), the code evidence, the reproduction, the minimal correction, the regression tests and what is left. Code: `selectionbias.py` v2 (`SELECTIONBIAS_VERSION = 2`), `truthset.production_a(..., keys)`. Tests: `tests/test_selectionbias.py` (24 tests; suite 948 passed, ruff and mypy clean).

**Reproduction (v2).** `python -m auction_forever.selectionbias <backups> 20261213-130333 <work> <out>` (about 60 s). Two runs gave identical results:
* main analysis `80e7ebb018dc129b28532d3ac60d63e551008113c2bc1bacf1bf58ad170a6179`;
* report `4de3c4d2528d133f0570c0eaf611fc260d97c77d7fc2005f71d794d6eba42f17`;
* inputs hash `14947c4be7dc06c2`, the same before and after the analysis (`source_check`), at the cutoff and retrospectively;
* parameters in `parameters` (horizons, margins, shifts, bootstrap 1,000 draws, seed 20261215, minimum coverage 95 %, minimum 20 clusters).

Output: `/mnt/project-files/phase0/pr10d/real-20261213-v2/selectionbias.json`. All figures are measured on one backup, are exploratory, and use nominal intervals.

### 13.1 P0-65 — Production fidelity and the historical baseline

**Verdict: Confirmed.** v1 reproduced `ownresults.cases` without keys and filtered the items with a model *after* pairing. Production calls `cases(conn, region, houses, now, set(models))`: `pair_cases` skips a post of an item without a model before pairing, so its mail stays free for a competing post, and the API cases are filtered too. v1 also presented a match of stored totals as an exact reproduction.

**Correction.**
* `truthset.production_a(conn, region, houses, now, keys)` applies the keys as production does (in `pair_cases` and in the API loop). The calibration, promised and A/B populations use the keyed reproduction. The rules A/B and the fill table use the unkeyed one, as their code does.
* Fidelity is split:
  * `current_consumer`: the reproduction equals today's `ownresults.cases(keys=set(models))` case by case (`astuple`) on the same evidence. Measured: **identical, 381 cases**.
  * `historical_aggregates`, labelled "aggregate totals only: equal totals do not prove the same observations". Reproduced 381 / 353 / 231 observations, weighted 3,943.1962 / 2,050.2057, A/B 380. Stored 380 / 352 / 230, 3,928.7004 / 2,040.5418, 379. Removing exactly one case, `api:114:586040066|<its mail>` (Lunar Handwraps), matches every stored total. The cause is **unknown**: the mails were imported before the run.
  * `model_set`: "reconstructed" (stored `item_kpis`, p50 > 0 and sold units ≥ 5); the run's own set is not stored.
  * `pre_vs_post_pairing_filter`: before 381, after 381, no post gets another mail. **On this backup the filter order changes nothing.** The defect is real in the reproduction code and would matter when a post without a model competes for a mail.
  * `fill_table`: "population-count fidelity": 245 cases, 151 sold, both reproduced and stored. These are counts, not the offset.
  * Unique ids: an API case is `api:<house>:<auction>|<mail>`; `unique_ids` true.
* Production defects are preserved: the reproduction *is* production's pairing and rule (target C, §13.3).
* **D0 without the one discrepancy** (`historical_sensitivity`), weighted rate and target effect at 8 h: 55.0 % (vs 55.2 %), target C→B −4.9 points (vs −5.0), Shapley target −5.2 (vs −5.2). At 24 h: target −18.1 (vs −18.2). The conclusions do not depend on that case.

**Tests.**
* `test_the_item_filter_before_pairing_changes_who_gets_the_mail`: two posts, one mail. Unkeyed, the post without a model takes the mail. Keyed, the other post gets it, which matches `orr.cases(keys)`, and `pre_vs_post_filter` reports the difference.
* `test_api_case_ids_carry_their_mail`.
* `test_one_missing_case_is_found_exactly`.

**Residual.** The model set is reconstructed, not historical. Why the stored run lacked one API case stays unknown.

### 13.2 P0-66 — Temporal and population integrity

**Verdict: Partially confirmed.** v1 applied the evidence vintage only to the fill table. It built the unified pairing (U) from the backup's final state, and A and U had different populations: A had no conflict filter, while U excluded conflicts silently.

**Correction.**
* `at_vintage(conn, region, cutoff)`: inside a savepoint that is always rolled back, posts imported or posted after the cutoff and mails imported or received after it are removed. Rows without an import time are kept and counted. The production reproduction, the unified engine and the API links all run on that evidence.
* `population()`: one common eligible population for both pairings, with a reason for each excluded post, in this order:
  * `outside_window`
  * `other_market`
  * `posted_after_cutoff`
  * `import_time_unknown`
  * `evidence_after_cutoff`
  * `no_evidence_row`
  * `journal_conflict`
  * `import_collision`
* A missing row is never clean.
* The bounds count conflicted and unidentifiable outcomes as unknown, with reasons.
* The source evidence hash is checked before and after; a change raises.
* Labels: "retrospective"; other tables (auction history, collision and journal flags) are in their final state, which is not exact historical knowledge.

**Measured.**
* Nothing was imported or happened after the cutoff: 0 posts, 0 mails, 0 rows without an import time. The evidence at the cutoff equals the retrospective one (same inputs hash).
* All 430 posts of the market are in the common population: this backup has no unresolved collision, and it predates the journal. No A case falls outside it.
* Bounds: 389 known, 41 unknown (37 unresolved, 4 ambiguous, 0 conflicts), 48.4–57.9 %.

**Tests.**
* `test_the_vintage_removes_later_evidence_and_never_changes_the_copy`: a future import and a later mail.
* `test_the_common_population_gives_every_reason`: old posts, other market, future import, missing import time, conflict, collision, missing row, post after the cutoff.
* `test_conflicts_are_unknown_in_the_bounds`.

**Residual.** No full database versioning. On a backup with the journal or with collisions, the population will differ; the code handles that, but it is not exercised by real data here.

### 13.3 P0-67 — The predicted event, censoring and timing

**Verdict: Confirmed.** v1 treated "listings shorter than h" as one more selection factor. It is a choice of estimand.

**What the model forecasts (code).**
* `sellmodel.raw_prob(price, qty, H)` is the weighted share of past H-hour windows in which demand minus cheaper new posts covered the units ahead plus **the whole stack**: a full-stack sale within H, **while listed for H**.
* The app's advice keeps exposure ≥ H: `listing_hours(H)`, exported as `l2 / l8 / l24`.
* Price Broker shows the chance for its `sellWithin` setting at the app price. It fills in a listing from `Data.DurationIndex`: the user's duration, the gear plan's hours, the wall hours, else the app's `l<H>`. That listing can be shorter than H.
* Measured: 95 of 430 posts were listed shorter than the horizon of their own shown chance:
  * 8 h chance on a 2 h listing: 38;
  * 24 h chance on a 2 h listing: 40;
  * 24 h chance on an 8 h listing: 17.

  For 95 more posts the horizon of the shown chance is not recorded.

**Correction: three targets** (`outcome(o, target, h, unit, shift)`), kept apart:
* **A**: sale within h under the listing actually chosen; an expiry before h is a failure, and a relist is a new post, not the same exposure.
* **B**: sale within h for listings exposed ≥ h; shorter listings are left out whatever happened. This is the model's event.
* **C**: production's `Case.outcome`.

Unit rules are separate: `full` (production and the model), `any`, `fraction`. A cancellation before the event is decided is censored under A and B; under C it is what production does.

The maturity margin (h + 8 h) is labelled a planning assumption, with sensitivities 0 / 2 / 4 / 8 / 12 h. Sale timing has sensitivities 0 / 1 / 2 / 4 h: the mail is an upper bound of the sale.

**Measured** (weighted rate, items with a model, common population, API cases all, maturity off):

| Pairing, target | 2 h | 8 h | 24 h | n at 8 h / 24 h |
|---|---|---|---|---|
| A (production pairing), C | 26.1 % | 55.2 % | 89.5 % | 353 / 231 |
| A, B | 26.1 % | 50.1 % | 71.3 % | 316 / 79 |
| A, A | 26.1 % | 50.7 % | 54.8 % | 381 / 381 |
| U (unified), C | 27.0 % | 55.4 % | 89.8 % | 360 / 237 |
| U, B | 27.0 % | 49.6 % | 71.3 % | 317 / 79 |
| U, A | 27.0 % | 50.6 % | 55.0 % | 391 / 391 |

* **Units** (U, target B, 8 h): full 49.6 %, fraction 50.0 %, any 50.3 %. There is 1 partial sale in the whole population (2 partial by 8 h), so the unit rule hardly matters here.
* **Cancellations:** 0 cancellation mails, so no effect on this backup. A3-37 stays a code defect (A/B and rules A/B count a cancellation as a failure).
* **Sale timing** (A pairing; target C, then target B, then target A at 8 h), moving each sale 0 / 1 / 2 / 4 h before its mail:

  | Target, horizon | 0 h | 1 h | 2 h | 4 h |
  |---|---|---|---|---|
  | C, 2 h | 26.1 % | 35.3 % | 40.4 % | 47.7 % |
  | C, 8 h | 55.2 % | 57.0 % | 58.4 % | 58.7 % |
  | C, 24 h | 89.5 % | 89.5 % | 89.5 % | 89.9 % |
  | B, 8 h | 50.1 % | 52.2 % | 53.5 % | 53.9 % |
  | A, 8 h | 50.7 % | 52.4 % | 53.7 % | 54.0 % |

  **The 2 h estimand is dominated by when the sale happened relative to its mail**; 8 h moves 2 to 4 points; 24 h does not move.
* **Mail lag** (58 sold posts uniquely linked to an API auction, a selected subset), mail time minus disappearance from the pictures: median −0.3 h, p90 4.5 h, maximum 6.5 h; 24 % over 1 h, 10 % over 4 h. The minimum, −14.3 h, is an auction still seen after its sale mail, consistent with A2-01 reappearance; it was not investigated. The 8 h margin covers every positive lag seen.
* **Maturity margin** (A pairing): C at 8 h 54.7 % (margin 0, n 350) to 55.1 % (12 h, n 348); C at 24 h 89.1 % (n 223) to 89.7 % (n 206); B at 24 h 69.6–70.0 %. The margin barely matters.
* **Horizon-aligned vs listing-policy population** (U, 24 h): B keeps 79 posts (the 24 h listings: 31 commodity, 22 gear, 26 other); A keeps all 391; C keeps 237 (124 commodity, 49 gear, 64 other). B is also a selected population: the posts listed for 24 h.
* **Short listings under C:** at 8 h, 29 of 57 enter, all as sales, and 28 are censored; at 24 h, 144 of 294 enter as sales and 150 are censored (pairing A). Under U: 35 of 82, and 150 of 338.

**Tests.**
* `test_target_c_is_production_s_own_rule`
* `test_the_three_targets_on_a_short_listing`
* `test_any_full_and_fraction_stay_apart`
* `test_a_cancellation_follows_the_estimand`
* `test_an_unresolved_post_is_never_a_failure`
* `test_sale_timing_shift_moves_only_sales`
* `test_maturity_does_not_depend_on_the_outcome_and_has_a_margin`
* `test_separate_denominators`

**Residual.**
* An API case's listing is unknown, so target B leaves the 8 API cases out. Moving to B therefore also removes them: at 2 h the target effect equals the API effect (−0.05 points). The factors are not independent.
* No survival model and no recalibration were attempted (out of scope).

### 13.4 P1-68 — Statistical robustness

**Verdict: Confirmed.** v1 computed intervals on whatever draws were valid without recording how many. It averaged Shapley steps over defined steps only. It clustered by item only and pooled the outcome classes.

**Correction.**
* `boot_diff` records the draws, the valid draws and the coverage. It is `not_evaluable` when there are fewer than 20 clusters, fewer than 95 % valid draws, or an undefined rate; otherwise it is `nominal_exploratory`. Clusters are base items and variants.
* `shapley` returns `not_evaluable: incomplete paths` with the list, unless all 24 orders are complete.
* `outcome_classes` puts every observation in exactly one class per horizon: full sale, partial sale, cancelled before h, unresolved, short listing without sale, no sale.
* `complete_vs_binary` gives the 389 vs 388 reconciliation.
* `dependence` reports ICC and design effect by item and by variant, and states that time dependence is not modelled.

**Measured.**
* Every reported interval: 1,000 of 1,000 draws valid, coverage 1.0. All Shapley paths are complete at every horizon.
* Variants (163) vs items (159): ICC 0.258 vs 0.251, design effect 1.30 vs 1.31. Item and variant intervals agree to within 0.4 points.
* 389 complete posts = 388 binary (all or none sold) + 1 partial sale; 0 with a cancellation.
* Outcome classes at 8 h, U: full sale 189, partial 2, no sale 161, short listing without sale 31, unresolved 41; API: 6 sold within 8 h, 2 later.

**Effects** (A pairing, common population; one-factor from D0 with the item interval; Shapley over api, pairing, maturity, target C→B):

| | 8 h | 24 h |
|---|---|---|
| target C→B | −5.0 (−7.1 to −3.2) | −18.2 (−26.0 to −10.8) |
| target C→A | −4.5 (−6.9 to −2.6) | −34.7 (−40.2 to −28.5) |
| API none | −0.5 (−1.3 to +0.2) | 0.0 (−0.5 to +0.8) |
| possible overlaps only | −0.3 (−0.7 to 0.0) | −0.1 (−0.3 to 0.0) |
| pairing U | +0.3 (−0.7 to +1.5) | +0.3 (−0.1 to +0.8) |
| maturity | −0.5 (−1.0 to 0.0) | +0.2 (−1.4 to +2.5) |
| total D0→full | −6.2 (−8.3 to −4.2) | −19.6 (−28.6 to −10.1) |
| Shapley target / maturity / API / pairing | −5.2 / −0.5 / −0.3 / −0.1 | −19.4 / −0.7 / 0.0 / +0.5 |

At 2 h, only maturity has an established direction (+0.7, +0.3 to +1.3, up in both one-factor and leave-one-out); the total is +1.6 (−0.1 to +3.4).

**By segment** (Shapley, point):
* Commodity: target −3.7 at 8 h and −4.3 at 24 h; the pairing gives −1.3 at 8 h.
* Gear: target −5.0 at 8 h and −22.5 at 24 h; **the pairing gives +4.4 at 2 h and +1.7 at 8 h** (split gear sales A cannot pair).

The 24 h effect comes mostly from gear and other items.

**Residual.** Uncertainty is nominal; days are not clusters, and time dependence is not modelled.

**Why each comparison is meaningful.**
* C vs B: same cases, different label for listings shorter than h. This isolates the outcome-dependent admission.
* C vs A: the policy outcome against the production label.
* A vs U: same common population and evidence, different pairing.
* API: same population with and without sold-only cases.
* Maturity: the same cases restricted by an outcome-independent rule.

None of them compares a model's predictions; they compare samples and labels.

### 13.5 The eight questions of the review

1. **What event does the model forecast?** A sale of the whole stack within H while listed for H (target B, unit full): `raw_prob` counts windows where demand covers the units ahead plus the stack. This is measured from the code.
2. **What does the displayed chance represent?** The same event for Price Broker's `sellWithin` H at the app price, after calibration and the own-results offset. It assumes exposure ≥ H; the listing filled in may be shorter (95 of 430 posts here).
3. **Is the short-listing rule inconsistent with it?** **Yes.** C admits a listing shorter than h only when it sold, which no target defines. Against the model's event B, C adds only successes: 29 at 8 h, 144 at 24 h.
4. **How large is the difference under each target?** At 8 h: C 55.2 %, B 50.1 %, A 50.7 %. At 24 h: 89.5 %, 71.3 %, 54.8 % (pairing A). B and A answer different questions; neither was chosen because it is close to an old promised value. The stored promised 74.3 % at 24 h was computed on C's population with replayed chances, so its closeness to B's 71.3 % (or to v1's 72.9 %) is **not** calibration evidence.
5. **How sensitive is it to mail lag and maturity?** Maturity margins move rates by under 1 point. A sale earlier than its mail by 1–4 h moves 2 h by +9 to +22 points, 8 h by +2 to +4, and 24 h by under 0.5. The C→B gap at 8 h stays at 4.8–5.0 points under every shift (C 57.0 vs B 52.2 at 1 h; 58.7 vs 53.9 at 4 h).
6. **Does it survive the missing-case sensitivity?** Yes: −4.9 vs −5.0 at 8 h and −18.1 vs −18.2 at 24 h without the one discrepancy.
7. **Is the dominant mechanism dominant by class and horizon?**
   * At 8 h and 24 h, the target is dominant in both commodity and gear.
   * At 24 h it is mainly gear and other items (commodity −4.3 vs gear −22.5).
   * At 2 h no mechanism is large. Maturity is +0.7; for gear, the pairing is +4.4.
8. **Which defects are deterministic, and which need prospective evaluation?**
   * **Deterministic (code):**
     * C's asymmetric censoring;
     * sold-only API cases;
     * cancellations counted as failures in A/B and rules A/B;
     * the model set of a run not being stored;
     * different populations per consumer (keyed calibration vs unkeyed rules A/B and fill table).
   * **Need prospective evaluation:**
     * any effect on predictions (Brier, ECE, offsets): the shown chance, its horizon and the listing must be recorded per post (journal);
     * the sale time against the mail time;
     * the mechanism of the API-link selection;
     * whether a label change improves decisions.

**Contradictory evidence and alternatives checked.**
* *Target population change:* yes. B is the 24 h listings only (79 posts at 24 h), a population of its own, so C vs B mixes outcome-dependent admission with a different case mix. A has no admission issue but measures the listing policy.
* *Different forecast semantics:* the gear plan shows a chance for its own plan hours, so for gear the shown horizon may equal the listing. This is not recorded per post: unknown.
* *Mail delay:* large for 2 h only (above).
* *Duration as an action vs a filter:* under A the short listing is a deliberate action (gear plan, wall, setting), and its expiry is a real failure of the policy, not of the forecast.
* *Larger item-level API effects:* the 8 API cases sit on 8 items. Item rates change by up to +13.7 points (item 2740: 20.5 → 34.2 %) and −31.9 points (item 4232: 100 → 68.1 %); 4 of the items have no post at all. The aggregate stays −0.5 points.
* *Pre-pairing filter:* no effect on this backup (§13.1).

### 13.6 Design decision for 10E and 10G (prepared, not implemented)

**Options for the calibration label (10E):**
1. **Target B** (the model's event): consistent with `raw_prob` and the advice; no new model. It loses short listings: n at 24 h goes from about 230 to about 80, and B is itself a selected population. API cases need a known listing, or they are left out.
2. **Target A with duration-specific forecasts:** forecast p(sale within min(h, listing)) for the listing actually chosen. This needs the shown chance, H and the listing recorded at posting (journal), and the model evaluated per listing.
3. **Competing risks** (sale vs expiry vs cancellation, censored at the listing end): the most faithful option, but a new model. Out of Phase 0.

**Recommendation:** option 1 for the calibration label, with:
* cancellations censored;
* API cases only with a known listing;
* the change measured, never activated, with one economic rule changed at a time.

10G then evaluates the shown chances recorded by the journal (forecast-eligible posts only) per horizon and per listing, which also gives the A view, and decides on option 2 only with that evidence.

**Interaction of label and demand corrections:** both refit the same offset. Changed together, their effects cannot be attributed, so the label correction is evaluated first on recorded forecasts, then the demand corrections (7B), each against the same frozen baseline.

**Decisions for you:**
* Which target the calibration should use (recommendation B).
* Whether the gear plan's chance is judged on its own listing hours.

Nothing here is implemented: no consumer was moved, nothing was recalibrated, and 10E–10H are not started.

## 14. Final review of 15-12-2026: P0-66b and P0-67b (v3)

The final review approved the design (target B is the primary calibration estimand for the general horizon model, defined by the **contracted** listing duration at posting; A stays the economic-policy outcome; C stays the historical comparator and is never activated; competing-risk models are deferred; gear plan chances are evaluated on their own semantics). It authorized the merge after two localized corrections.

**Reproduction (v3).** Twice identical: main analysis `271c77df60094aec9f311a53f11d08e606120e5ae4a7ca17f9361ca6aef15c46`, report `21971680e7edd8c283301eebec9ffcd4a046480e2cd69acaff5aaf732d27b61c`, inputs hash `14947c4be7dc06c2`. Output `/mnt/project-files/phase0/pr10d/real-20261213-v3/selectionbias.json`. Tests: 30 in `test_selectionbias.py`; suite 954 passed; ruff and mypy clean.

### 14.1 P0-66b — Clean evidence eligibility

**Verdict: Confirmed.** v2 folded an ambiguous identity into "incomplete" (`complete = complete and not ambiguous`), so an ambiguous post with a sale could still establish "any unit sold" under A and B. A mail without an import time was treated as available.

**Correction.**
* `Obs.ambiguous` is separate from `Obs.complete`. `outcome()` returns None for an ambiguous identity under every target and unit, whatever positive evidence it has.
* An incomplete but unambiguous post can still establish a sale: "any" once one unit sold, "full" once every unit sold. It is never a failure.
* A post whose unified evidence includes a mail without an import time is out of the clean population as `mail_import_time_unknown`. The same holds for an A post case whose own mail has no import time, and for an API case whose mail has none. The legacy reproduction (`common=False`) keeps them, so it stays exact.
* Conflicts (journal, import collision) stay separate exclusion reasons and are unknown in the bounds.
* `outcome_classes` has an `ambiguous_identity` class.

**Measured.** 4 ambiguous posts (U, 8 h); 0 mails without an import time; the common population is still all 430 posts. Bounds unchanged: 48.4–57.9 % (37 unresolved, 4 ambiguous).

**Tests.**
* `test_ambiguous_positive_evidence_is_never_an_outcome`
* `test_a_legitimate_observed_partial_sale_establishes_any_but_not_full`
* `test_unknown_mail_import_time_is_never_clean`

### 14.2 P0-67b — Actual-listing outcome semantics

**Verdict: Confirmed, and it changes a v2 conclusion.** v2 read every sale at its mail time under A and B. A sale cannot happen after its listing ended, but its mail can arrive later. Measured: 8 of 29 sales of 2 h listings and 11 of 115 of 8 h listings were mailed after the listing ended, by 0.4–1.6 h (median 0.9 h and 1.2 h). These gaps are consistent with a delivery delay of about an hour; that is inferred, not proven. v2 counted those sales as "after h" at h = the listing, so it understated A and B at 2 h and 8 h.

**Correction.**
* For each sale, the evidence gives an interval, not a timestamp: at the latest its mail time, and never after the end of the contracted listing. With `lag = L` (a sensitivity), the sale may also have happened up to L hours before its mail.
* Target A uses the effective horizon min(h, listing). Target B uses h with a contracted listing ≥ h.
* A sale is within the horizon when the interval's end is inside it. It is "undetermined" (None) when the interval straddles the horizon. No exact time is made up.
* C (production) keeps reading the mail time: it is the comparator.
* Full, any and fraction were checked: fraction is None when any sale is undetermined.
* `timing_uncertainty` gives, per target, unit, L ∈ {1, 2, 4, 8} h and horizon: the established outcomes, the undetermined ones, the rate among the established ones, and bounds counting the undetermined as non-sales and then as sales.
* L is a sensitivity, not a measured maximum delay.

**Measured** (weighted rate, items with a model, common population, API all, mail-time convention capped at the listing end):

| Pairing, target | 2 h | 8 h | 24 h |
|---|---|---|---|
| A, C (production) | 26.1 % | 55.2 % | 89.5 % |
| A, B | 28.3 % | 53.2 % | 71.3 % |
| A, A | 28.3 % | 53.2 % | 54.8 % |
| U, C | 27.0 % | 55.4 % | 89.8 % |
| U, B (full / fraction / any) | 29.2 / 29.5 / 29.7 % | 52.7 / 53.1 / 53.4 % | 71.3 % |
| U, A (full) | 29.1 % | 53.1 % | 55.0 % |

**Effects** (A pairing; one-factor from D0, item clusters; all 1,000 draws valid; all Shapley paths complete):

| | 2 h | 8 h | 24 h |
|---|---|---|---|
| target C→B | +2.2 (+0.4 to +4.5) | −1.9 (−4.9 to +0.9) | −18.2 (−26.0 to −10.8) |
| leave-one-out target | +2.2 (+0.8 to +4.2) | −2.3 (−5.1 to +0.5) | −20.3 (−29.0 to −11.6) |
| total D0→full | +3.8 | −3.0 | −19.6 (−28.6 to −10.1) |
| Shapley target | +2.2 | −2.1 | −19.4 |
| direction of target | up | not established | down |

**What changes from §13 (contrary evidence kept).**
* At **24 h** the short-listing mechanism still dominates (−19.4 of −19.6 points; gear −22.5, commodity −4.3).
* At **8 h** the target effect is about −2 points and its direction is **not established**. v2's −5.0 was mostly the mail-after-end artefact.
* At **2 h** production's rule *understates* sales: C reads a sale mailed after a 2 h listing ended as "sold later".
* So "the short-listing mechanism dominates the observed rate changes" holds at 24 h, and among the mechanisms studied at 8 h. At 8 h, however, it is no longer distinguishable from zero.
* **Timing at 2 h** (U, target B, full), with the sale up to L hours before its mail:

  | L | Undetermined (of 383) | Rate among established | Bounds |
  |---|---|---|---|
  | 1 h | 25 | 31.2 % | 29.2–35.6 % |
  | 2 h | 41 | 32.7 % | 29.2–40.1 % |
  | 4 h | 68 | 35.5 % | 29.2–47.1 % |
  | 8 h | 92 | 38.2 % | 29.2–52.9 % |

  At 8 h and 24 h at most 3 outcomes are undetermined (bounds within 1 point). **The 2 h estimand cannot be identified without the sale time.**
* **Recorded mismatches:** 95 posts have a recorded sellWithin longer than their listing (38: 8 h on 2 h; 40: 24 h on 2 h; 17: 24 h on 8 h). They are labelled `recorded_sellwithin_longer_than_listing`, a possible forecast/action consistency issue. They are **not** confirmed wrong shown chances: the shown chance is not in this backup, and gear plans show their own hours.
* **Gear plan semantics (code):** `Data.GearPlan` shows, for the listing hours of the best expected value, the share of the item + suffix that sold within those hours in its history (`gearprice`, `Data.VariantText`). It is not conditioned on the price, and it is not `raw_prob`. It must be evaluated on its own semantics, variant, model version and listing. A historical variant sale rate is not a price-conditioned forecast.

**Tests.**
* `test_target_a_uses_the_effective_horizon_and_the_listing_end`
* `test_sale_timing_uncertainty_is_kept_not_made_up`
* `test_mails_after_the_listing_end_are_counted`
* the earlier target, unit and cancellation tests, unchanged

**Backlog.** Forecast/action consistency: the shown chance's horizon (sellWithin) and the listing filled in can differ (95 recorded mismatches here). Record both with the shown chance in the journal, and decide in 10G which forecast an action is evaluated against. No production change.

**Residual.**
* The sale time itself is never observed.
* The capping at the listing end assumes the recorded duration is the contracted one.
* Nothing is activated, migrated or recalibrated.

