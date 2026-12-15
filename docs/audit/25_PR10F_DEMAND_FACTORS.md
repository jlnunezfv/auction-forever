# 25 — PR 10F: Global demand correction factors

Phase 0, PR 10F, audit items A2-03, A2-04, A2-05 and A2-17.

Everything here runs offline, on throwaway copies of a backup:

- **Factor analysis:** `python -m auction_forever.demandfactors analyse <backups> <backup> <workdir> <out>` reproduces the stored factors, then evaluates every variant under the 10E label scenarios and on a second copy with the actual A2-01 repair.
- **Engine runs:** `python -m auction_forever.demandfactors run ... --scenario F1|FH|FW|FD4|FC2H|FC2W` recomputes the statistics through the unchanged PR 7B engine under one factor mode.
- **Impact report:** `python -m auction_forever.demandfactors impact ... --engine-code <tree>` compares those runs.

Nothing in the app changes. The live databases, statistics, export, pricing and settings are untouched. No factor is activated, frozen, recalibrated or replaced, no consumer is migrated and no model is fitted.

**Unmerged until independent review and explicit approval.**

**Baseline.** The 10E results are used as an explicitly versioned exploratory baseline: labelintegrity v2, labelimpact v3, results `0b0f2b71…`. They are recorded in the output header and are not approved rules.

**Inputs.** Backup 20261213-130333, house 114 (EU, PvE Horde). The stored statistics run is at 1797161449, and the check window is its 30 days.

**Reproducibility.** Two analysis runs on fresh copies gave identical results: `results_sha256` 24701e4b…. The engine runs and their impact report are in §8.

Outputs are in `/mnt/project-files/phase0/pr10f/real-20261213/`.

## 1. Inventory: where the global factors come from and where they act

`analysis.market_v2` applies one global multiplier to every market row of a scope:

```
demand factor = (sale factor or 1) x (hidden factor or 1)
miss          = 1 - (1 - item re-post miss rate) x demand factor
velocity_per_hour *= 1 - miss
days_of_supply = listed / (velocity x 24)
```

| Factor | Code | Default | Formula | Sample |
|---|---|---|---|---|
| D1 sale check | `checks.sale_check` | **on** (`SALE_CHECK_CORRECT`), with at least 30 auctions | true sales / auctions the app counted as sold, clamped to [0.5, 2] | your Price Broker posts of the last 30 days that have a recorded auction id (`ownresults.trusted_id`), are completed (sold, expired or cancelled) and are joined to an ended API auction by id and house |
| D4 hidden flow | `checks.hidden_flow` | off (`HIDDEN_FLOW`) | 1 + hidden units × 0.5 / scans / units sold per hour | in-game scans whose listing (item, suffix, stack, unit price) has no API auction first seen within 2 h |
| 12.4 re-post miss | `analysis.miss_rates` | on | (k + MISS_K × market rate) / (n + MISS_K) per item | items with known sellers (none on this realm) |

**Consumers.** The factor changes `velocity_per_hour`, which is exported as `vel`, and `days_of_supply`. It is also stored as `miss_rate`, and `analysis._scaled` multiplies the hourly demand series of the sell-time model by `1 - miss_rate`. So the demand percentiles, sale chances, recommended prices, flip figures and everything derived from them move with it too. The engine runs confirm this (§8): `demand_24h_p50` moves by exactly the factor.

**Unit mismatch.** The factor is a ratio of auction counts, but it is applied to a unit rate.

## 2. Reproduction of the stored factors

### 2.1 D1 sale check

The backup stores factor **1.3333** for pve_horde: 60 true sales over 45 counted sold, on 189 auctions. That gives `item_kpis.miss_rate` = −0.3333 on all 54,667 pve_horde rows, so every velocity was multiplied by 1.333.

Running the current production code on the copy gives **3 auctions and no factor**. Below `SALE_CHECK_MIN` the factor is 1, so this copy applies none.

**Root cause.** Since PR 4 (#101), `ownresults.trusted_id` keeps only a recorded id that is sure. The stored run used every recorded id. On this backup, 186 of the 189 ids were LIFO guesses made for quick consecutive posts, and 3 were legacy.

**Exact reproduction.** With the pre-PR 4 rule patched in on the copy (identity mode "historical"), the production function returns **1.3333 on 189 auctions, with the same nine cells**:

| Cell | Count |
|---|---|
| expired -> expired | 69 |
| unknown -> expired | 57 |
| sold -> sold | 44 |
| relist -> sold | 11 |
| unknown -> sold | 4 |
| relist -> expired | 2 |
| expired -> sold | 1 |
| sold -> expired | 1 |

**Item check.** Every one of the 189 guessed ids points to an API auction of the posted item (0 disagreements). Agreement on the item is still not confirmed identity (report 22).

**Consequences:**

- **The factor is dormant today, not removed.** It returns silently, with the same formula, once 30 or more posts with a sure id (Price Broker ≥ 2.6.0) fall inside 30 days.
- **It explains the 10E baseline.** The constant 25 % / 33 % difference between the 10E S0 runs and the stored statistics comes from this: the stored rows carry × 1.333, and S0 recomputed with the current code carries × 1.

**Where 1.42 and 0.85 come from.** Audit 01/11 read 1.4167 (34 / 24 on 144 auctions) from an earlier database, and recomputed about 0.85 with a flat 0.33 weight for unknowns. That database is not in this backup, so the 1.42 cannot be reproduced. The 1.3333 here is the same formula, the same sample rule and the same mechanism on a later window. §3 gives the 0.85 analogue on this backup.

### 2.2 D4 hidden flow

The stored value is **1.1770** (hidden 12,841,157 of 306,677,046 seen units over 109 scans; sold per hour 332,754). It is computed but not applied.

The production function on the copy reproduces 1.1770 exactly when it uses the per-scan units it caches (`kpi_checks` kind `hidden_scan`).

**Stale cache.** Recounting the same scans from the current data gives **1.1076** (hidden 7,802,437 of 177,796,577 seen units). 48 of the 108 cached scans no longer match a recount: they carry 5.0 M more hidden units and 128.9 M more seen units. The cache keeps units counted before later changes to the stored in-game listings and is never refreshed. That is a second, separate reproducibility defect.

## 3. What the sale factor estimates (questions 1, 3, 5)

The engine counts an auction's units as follows:

| Class | Units counted |
|---|---|
| sold | all units |
| unknown | units bought while listed + the rest × its sale weight (`p_sold`, or `kpis._W` by time left) |
| cancelled (relist / undercut) and expired | only units bought while listed |

The production factor's denominator counts **only** auctions classed sold. Unknowns count 0 there, even though the engine already counts them with a weight.

**Variants**, all on the same 189 auctions and all `true / x`:

- **production:** x = auctions classed sold (what production uses).
- **weighted (A2-03):** x = sold + unknown weights, i.e. the app's own expected sales.
- **units:** your sold units / the units the engine counts for these auctions.
- **classification only:** restricted to classified rows (sold, cancelled, expired).

Intervals are 95 % item-cluster bootstrap, 2,000 draws, 87 items, every draw valid.

| Label rules (10E) | production | weighted | units | classification only |
|---|---|---|---|---|
| S0 existing | **1.333** [1.14, 1.61] | **0.946** [0.81, 1.11] | 1.069 [0.87, 1.39] | 1.244 |
| LS strict relist | 1.034 [0.93, 1.17] | 0.785 [0.69, 0.88] | 0.899 [0.76, 1.05] | 0.966 |
| LU strict else uncertain | 1.333 | 0.789 [0.69, 0.88] | 0.902 | 1.000 |
| LZ unknown weight 0 with relist candidate | 1.333 | 1.154 [0.99, 1.36] | 1.252 | 1.244 |
| LN unknown never a sale (lower bound) | 1.333 | 1.333 | 1.506 | 1.244 |
| C1x cumulative | 1.034 | 0.923 [0.83, 1.02] | 1.026 | 0.966 |
| C2x cumulative | 1.333 | 0.928 [0.84, 1.03] | 1.029 | 1.000 |
| A2-01 actual repair (own copy) | 1.333 | 0.946 | 1.069 | 1.244 |
| C1 / C2 on the repaired copy | 1.034 / 1.333 | 0.923 / 0.928 | 1.026 / 1.029 | — |

### Decomposition of 1.333 on this sample

| Step | Ratio | What changes |
|---|---|---|
| Production | 60 / 45 = 1.333 | — |
| Fix the relist misclassification (LS) | 60 / 58 = 1.03 | 11 of your true sales were labelled relist cancellations; they now count as sold |
| Instead, add the unknown weights | 60 / 63.4 = 0.95 | 61 unknown auctions add 18.4 expected sales, but only 4 of them sold |
| Both | 60 / 76.4 = 0.79 | — |

**What production measures.** Production therefore measures two label errors with opposite signs, not hidden volume:

- the relist rule loses real sales (A2-08, report 24);
- the denominator leaves out the unknown weights the engine already counts (A2-03).

Applying it to the engine's velocity counts the unknowns twice. On these auctions, true / engine-counted is 0.95, and the production factor raises that to 1.333 / 0.946 ≈ **1.41 times the app's own expectation**.

The unknowns of your posts sold far less often (4 / 61 = 6.6 %) than their weights assume (18.4 / 61 = 0.30 on average). This is a calibration question for the unknown weights (10G), not one for a global multiplier.

**Question 5.** The D1 factor compensates classification error. It cannot measure hidden volume. Its sample holds only auctions the API saw, and a sale the hourly pictures never saw (≈ 72 % of your sales, audit 02) never enters it.

**Question 3.** How the factor moves under each label treatment:

- **Production:** 1.333 → 1.03 as soon as relist is made strict; unchanged by the uncertain class, the unknown policies and the A2-01 repair.
- **Weighted:** follows the unknown policy (0.79 to 1.33).
- **What stays stable:** none of the variants is stable across label rules, so any multiplier fitted now would encode the current label rules.

## 4. Coverage and selection (A2-04, questions 4 and 7)

| Completed posts in the window | sold | expired |
|---|---|---|
| All (sellresults) | 212 | 180 |
| Reaching the check (historical ids) | 60 (28.3 %) | 129 (71.7 %) |
| Reaching the check (sure ids, current rule) | 1 | 2 |

**Inclusion depends strongly on the outcome.** A sale reaches the check less than half as often as an expiry, because a fast sale is never in an API picture. This is the same mechanism as the 10D linkability odds ratio of 0.15–0.20.

**Reweighting.** Weighting by the inverse of the inclusion share by outcome gives production 1.35 and weighted 1.11. This is a sensitivity, not a correction. The selection may also depend on item, stack, time and price, which outcome weights do not capture.

**Question 4.** Without a confirmed API identity, 186 of the 189 auctions rest on a LIFO guess. The sure-id sample has 3. The factor is therefore **not identifiable today**. The guess is plausible (the item agrees for all 189), but quick consecutive posts of the same item can swap ids. Within one item that changes which auction is checked, not the item.

## 5. Heterogeneity (A2-05, question 6)

95 % intervals, 500 draws per segment.

| Segment | n | production | weighted [95 %] |
|---|---|---|---|
| Commodity | 115 | 1.54 [1.26, 2.06] | 1.03 [0.85, 1.25] |
| Gear | 74 | 1.10 [0.91, 1.41] | 0.84 [0.65, 1.04] |
| Stack 1 | 153 | 1.26 | 0.91 [0.76, 1.08] |
| Stack 2–19 | 35 | 1.60 | 1.06 [0.79, 1.51] |
| Stack 20+ | 1 | — | — |
| Price low / mid / high (cuts 788 / 7,999 c) | 64 / 63 / 62 | 1.41 / 1.35 / 1.18 | 0.94 / 1.06 / 0.81 |
| Liquidity q1 / q2 / q3 / q4 (lowest to highest) | 61 / 53 / 34 / 41 | 1.50 / 0.95 / 1.36 / 2.14 | 0.86 / 0.84 / 0.99 / 1.17 |
| Snapshot gap ≤ 1 h / 1–2 h / > 2 h | 10 / 172 / 7 | 1.00 / 1.39 / 1.50 | 0.86 / 0.94 / 1.50 |

**Heterogeneity in production.** The production factor differs strongly by kind (commodity 1.54 against gear 1.10, intervals barely overlapping) and by liquidity. This follows where the relist rule fires: commodities with dense same-price stacks.

**Weighted variant.** Every segment interval contains 1, except liquidity q2 (0.69–0.95) and high price (0.57–1.09, borderline).

**Coverage of the market.** Stacks of 20 or more and the most liquid markets, which carry most of the market's units, have almost no own posts. One global number is applied to a market the sample does not cover.

## 6. Hidden intrahour activity (D4, A2-17)

| Window | hidden units (recount) | factor at sold share 0 / 0.25 / 0.5 / 0.75 / 1 |
|---|---|---|
| 1 h | 8,631,878 | 1.00 / 1.06 / 1.12 / 1.18 / 1.24 |
| 2 h (production) | 7,802,437 | 1.00 / 1.05 / 1.11 / 1.16 / 1.22 |
| 3 h | 7,704,663 | 1.00 / 1.05 / 1.11 / 1.16 / 1.21 |

**By stack (2 h window):** 20+ holds 6,852,459 units, 2–19 holds 847,871, and 1 holds 102,107. The hidden units are almost all commodity stacks.

**Not identifiable.** The sold share (0.5 by assumption) cannot be identified. An in-game listing that no API picture holds may have been bought, cancelled, or simply listed and then matched to another stack. The data has no evidence that separates these.

**Bounds.** The defensible statement is a bound of 1.00 to 1.22 for the 2 h window, with the stale-cache value 1.177 lying outside the recount's 0.5 point (1.108).

**Window behaviour.** The window changes the result little (1–3 h within 0.03), so the bound comes from the sold share.

### Overlap and double counting

- **D1 and D4 do not overlap by construction.** D1 sees only API-seen auctions; D4 counts only listings the API never saw.
- **D1 is not a hidden-flow correction.** Multiplying both does not double count hidden volume, but D1 is not a hidden-flow correction to begin with (§3).
- **Where double counting does arise (§3):**
  - D1 with the engine's unknown weights (unknowns counted twice);
  - D1 together with a relist label repair (C2 / LS), which would correct the same lost sales twice if the factor were left on.

## 7. Six evidence layers kept apart

| Layer | Own sample (189 auctions) | Market | Identified? |
|---|---|---|---|
| Observed market evidence (API pictures) | 189 auctions seen ending | 54,667 market rows | yes |
| Inferred terminal sales (labels) | 45 classed sold, 13 relist, 70 expired, 61 unknown | report 24 | heuristic, error measured in §3 |
| Observed quantity reductions (partial purchases) | included in units, never moved by a label | report 24 §5 | yes |
| Unknown-outcome contributions | 18.4 expected / 4 actual sales | 34.9 % of counted demand units (39.3 M of 112.7 M, 7B window) | weight not validated |
| Hidden intrahour activity | not in the sample by construction | D4 bound 1.00–1.22 | no (sold share) |
| Selection and coverage | 28 % of sales / 72 % of expiries reach the check | own posts barely cover 20+ stacks | no |

## 8. Total effect through the unchanged engine

Six runs on their own copies, made with code 63ba19b frozen by `git archive`. Each rebuilds every rollup and recomputes under one factor mode:

| Run | Factor mode | Labels |
|---|---|---|
| F1 | none | — |
| FH | production formula, historical ids | — |
| FW | weighted variant | — |
| FD4 | hidden flow on as production would apply it (stale cache) | — |
| FC2H | production formula, historical ids | 10E C2 |
| FC2W | weighted variant | 10E C2 |

**Checks.**

- **F1 is identical to the 10E S0r run**, row for row on all 109,334 statistics rows and the export. On this backup, the 10E baseline therefore had no sale factor.
- **Identity.** The impact report checked each run's execution identity: the closure is unchanged, the only listed change is `methodology.sections`, and compatibility is true.
- **Reproducibility.** The report ran twice with identical results: `results_sha256` b73e2939….

**What each pair changes.** Market rows are 54,667 and export entries 54,436. "Direct" is the velocity ratio per market row (b / a). "Total" counts the market rows whose export changes by more than its threshold.

| Pair | Direct, velocity × (median) | Market rows above export threshold | Rec. price changed (rows, median rel.) | rec_prob_8h changed (rows, median abs. points) | demand_24h_p50 (median rel.) |
|---|---|---|---|---|---|
| F1 → FH historical | 1.333 (all rows) | 24,517 (44.8 %) | 1,460, 16.8 % | 5,360, 4.7 | 33.3 % |
| F1 → FW weighted | 0.946 (all rows) | 8,582 (15.7 %) | 3,407, 17.7 % | 13,543, 3.0 | 5.4 % |
| FW → FH | 1.409 (all rows) | 29,643 (54.2 %) | 1,907, 21.1 % | 5,568, 7.6 | 41 % |
| F1 → FD4 hidden | 1.177 (all rows) | 20,577 (37.6 %) | 1,631, 13.0 % | 6,800, 3.4 | 17.7 % |
| FH → FC2H C2 labels, historical factor | 1.00 (p95 1.11) | 44,540 (81.5 %) | 17,066, 1.0 % | 29,285, 5.5 | 9.9 % |
| FW → FC2W C2 labels, weighted factor | 0.980 (p95 1.09) | 44,811 (82.0 %) | 21,193, 1.4 % | 39,939, 3.7 | 2.0 % |
| F1 → FC2W | 0.928 | 45,521 (83.3 %) | 21,780, 1.5 % | 39,179, 3.6 | 7.2 % |

**Reading.**

- **The direct effect is a uniform multiplier.** It moves every market row by the same ratio. The total effect is not uniform: recommended prices move on few rows but by a lot (median 17 %, p90 above 80 %), sale chances move on many rows by a few points, and the flip figures move by about 30 %.
- **How much the stored factor does.** FH against FW, i.e. production against the same check with the unknowns counted once, moves 54 % of market rows above the export threshold. That is how much the A2-03 double counting alone does through the engine.
- **The factor does not see the C2 labels.** Under C2 the historical factor stays at **1.3333** (60 / 45). The relist cases become "uncertain", which still counts 0 in its denominator. Keeping D1 on while repairing relist labels would apply both corrections to the same lost sales.
- **The weighted variant does see them.** It moves from 0.946 to 0.928 under C2.
- **The label effect dominates.** C2 moves 82 % of market rows above threshold, whichever factor is used. That is far more than any factor alone (15.7–44.8 %).

**Not evaluated.** Predictive accuracy and economic value: there are no recorded forecasts, and no factor is proposed.

## 9. Hypotheses and contrary evidence

| Hypothesis | Evidence for | Evidence against | Verdict |
|---|---|---|---|
| The stored factor corrects hidden sales | — | its sample holds only API-seen auctions; it falls to 1.03 when only the relist rule changes | **Refuted** |
| It compensates classification error | 11 relist→sold cells; LS gives 1.03 | the decomposition depends on unvalidated weights; a different identity assignment could move cells | **Supported** (on this sample) |
| It double counts unknowns | denominator excludes 18.4 expected sales the engine counts | — | **Confirmed** (code + data) |
| The weighted variant is about 0.85 | audit: 0.85 (flat 0.33, earlier database) | here 0.946 [0.81, 1.11] with the actual weights | **Partially**: below or near 1, not established below 1 |
| The demand level needs a factor at all | — | weighted S0 interval contains 1; units 1.07 [0.87, 1.39] | **Not established** |
| One factor fits all segments | weighted segment intervals mostly include 1 | production: commodity 1.54 vs gear 1.10; sample barely covers the market's units | **Refuted** for production; untestable for most of the market |
| D4 measures hidden sales | hidden units exist (7.8 M per 2 h window over 109 scans) | sold share unidentified; stale cache | **Bound only** |
| The current factor is safe because it is off | sure-id sample is 3 → factor 1 | the code re-activates it at 30 sure ids, with the same formula | **Refuted**: dormant, not off |

## 10. Ten questions

1. **What does it estimate?** The ratio of your true sales to the auctions the label rules call sold. The sample is your API-seen, id-linked posts. It is a classification-error ratio in auction counts; it is not a demand or volume correction.
2. **Is the historical value reproducible?** Yes, exactly (1.3333, same cells), with the pre-PR 4 identity rule. With the current rule it is 3 auctions and no factor. The 1.42 of an earlier database cannot be reproduced from this backup. D4 1.177 is reproducible only from its stale cache; a recount gives 1.108.
3. **How does it change after each label treatment?** See §3. Production goes to 1.03 with strict relist and does not move with the other rules. The weighted variant ranges from 0.79 to 1.33 with the unknown policy.
4. **Is it identifiable without confirmed API identity?** No. 186 of 189 ids are LIFO guesses, and the sure-id sample has 3 auctions.
5. **Does it correct hidden volume or compensate classification error?** Classification error (relist) plus the unknowns left out of its denominator. Hidden volume cannot enter its sample.
6. **How heterogeneous is it?** Strongly for production (commodity 1.54 vs gear 1.10; liquidity 0.95–2.14). The weighted variant's segment intervals mostly contain 1. The sample barely covers the large commodity stacks that carry most of the market's units.
7. **Are the alternatives robust to timing and unknowns?**
   - Not to unknowns: the weighted variant ranges from 0.79 to 1.33 across unknown policies.
   - Snapshot gap: 172 of 189 auctions are in 1–2 h, so gap effects cannot be estimated.
   - D4 is robust to its window (±0.03) but not to the sold share (1.00–1.22).
8. **Which recommendations change?** The figures are in §8. In outline:
   - Removing the historical factor (F1 against FH) moves 44.8 % of market rows above the export threshold, 1,460 recommended prices (median 17 %) and 5,360 eight-hour chances (median 4.7 points).
   - Replacing it with the weighted variant moves 54.2 %.
   - D4 as production would apply it moves 37.6 %.
   - The C2 labels move about 82 % whatever the factor.
   - No recommendation is shown to be better or worse: no forecast was recorded.
9. **Can uncertainty be represented more honestly than with a point multiplier?** Yes:
   - no multiplier, i.e. factor 1, with the label errors fixed where they arise (10E, 10G);
   - for display, an interval per segment;
   - for D4, a bound (1.00–1.22) shown as a range of possible extra demand, never multiplied in.
10. **What prospective evidence is needed before activation?**
    - sure auction ids for every post (Price Broker ≥ 2.6.0, at least 30 per segment in 30 days);
    - recorded forecasts from the journal (10G), so a factor can be scored against L1 outcomes;
    - unknown weights calibrated on target B outcomes (10D);
    - a relist rule validated on sure ids;
    - for D4, evidence of what happened to unseen listings (sale mails matched to in-game listings, or seller-side data).

## 11. Recommendations for 10G (not implemented)

1. **Neutralise D1 by explicit decision, before it re-activates by itself.** For example, `SALE_CHECK_CORRECT` off, or a minimum of sure-id auctions per segment. This is an economic decision for the user, behind a flag, and is not done here.
2. **Fix the stale D4 scan cache** (recount when the in-game listings change). Keep D4 off.
3. **Do not fit a replacement multiplier.** Calibrate where the errors arise:
   - the relist rule (10E strict-else-uncertain);
   - the unknown weights, against target B outcomes;
   - then score demand forecasts on recorded journal forecasts.
4. **Units, not auctions.** If any ratio is kept for monitoring, compute it in units by segment, and show it with its interval and n.
5. **Champion–Challenger (10H)** only after 1–4, with a pre-registered metric and a 14-day guardrail.

## 12. Tests

`tests/test_demandfactors.py` (11 tests) covers:

- the production formula and the weighted, units and classification-only variants on a synthetic sample;
- label rules moving the factor;
- unit conservation of each class (partial purchases never move);
- `production_cells` following `checks._guess`;
- the identity patch restored, also after an error;
- `factor_mode` restoring production after every mode, and refusing an unknown mode;
- the off mode recording itself;
- the bootstrap: deterministic, item clusters, undefined draws counted;
- inventory consistency, and factor runs and pairs consistent.
