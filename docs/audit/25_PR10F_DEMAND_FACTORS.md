# 25 — PR 10F: Global demand correction factors

Phase 0, PR 10F, audit items A2-03, A2-04, A2-05 and A2-17.

Everything here runs offline, on throwaway copies of a backup:

- **Factor analysis:** `python -m auction_forever.demandfactors analyse <backups> <backup> <workdir> <out>` reproduces the stored factors, then evaluates every variant under the 10E label scenarios and on a second copy with the actual A2-01 repair.
- **Engine runs:** `python -m auction_forever.demandfactors run ... --scenario F1|FH|FW|FD4|FC2H|FC2W` recomputes the statistics through the unchanged PR 7B engine under one factor mode.
- **Impact report:** `python -m auction_forever.demandfactors impact ... --engine-code <tree>` compares those runs.

Nothing in the app changes. The live databases, statistics, export, pricing and settings are untouched. No factor is activated, frozen, recalibrated or replaced, no consumer is migrated and no model is fitted.

**Status:** version 3, after the final review of 16-12-2026 (§17), which authorised the merge after the two corrections of §17. Factor 1 is the experimental reference, not a statistically proven optimal factor. Nothing is activated.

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

- **The factor is dormant today, not removed.** It returns silently, with the same formula, once the check accepts 30 or more joined posts inside 30 days (exact condition in §13.1). That count is not a count of confirmed API identities.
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

**Sensitivity, not a bound.** 1.00 to 1.22 is what the current formula gives for sold shares 0 to 1 (2 h window). It is a conditional sensitivity of that formula, not an unconditional bound on hidden sales: the formula's numerator counts inventory observations, not sales (§13.3). The stale-cache value 1.177 lies above the recount's 0.5 point (1.108).

**Window behaviour.** The window changes the result little (1–3 h within 0.03), so the range comes from the sold share.

### Overlap and double counting

- **D1 and D4 read different samples:** D1 sees only API-seen auctions of your posts, and D4 counts market listings no API picture matched. This does not show that they measure disjoint economic events. A listing counted hidden by D4 may also be one that D1's label errors concern (for example a relist the API saw as a new auction with another key), and no evidence separates the two (review P0-79).
- **D1 is not a hidden-flow correction** (§3).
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
| Hidden intrahour activity | not in the sample by construction | D4 sensitivity 1.00–1.22 under the current formula | no (sold share; inventory, not sales) |
| Selection and coverage | 28 % of sales / 72 % of expiries reach the check | own posts barely cover 20+ stacks | no |

## 8. Total effect through the unchanged engine (version 1; version 2 in §13.5)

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
| D4 measures hidden sales | hidden units exist (7.8 M per 2 h window over 109 scans) | sold share unidentified; stale cache; the counts are inventory observations, 11 % already seen in the previous scan (§13.3) | **Not identified** (conditional sensitivity only) |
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
   - for D4, no range should be shown as extra demand: 1.00–1.22 is a sensitivity of a formula whose numerator counts inventory, not sales (§13.3).
10. **What prospective evidence is needed before activation?**
    - sure auction ids for every post (Price Broker ≥ 2.6.0, at least 30 per segment in 30 days);
    - recorded forecasts from the journal (10G), so a factor can be scored against L1 outcomes;
    - the unknown-outcome weights validated on their own event (did an auction whose ending the pictures did not see sell, and how many units), apart from the target B sale probability (§15);
    - a relist rule validated on sure ids;
    - for D4, evidence of what happened to unseen listings (sale mails matched to in-game listings, or seller-side data).

## 11. Recommendations for 10G (not implemented)

1. **Neutralise D1 by explicit decision, before it re-activates by itself.** For example, `SALE_CHECK_CORRECT` off, or a minimum of sure-id auctions per segment. This is an economic decision for the user, behind a flag, and is not done here.
2. **Fix the stale D4 scan cache** (recount when the in-game listings change). Keep D4 off.
3. **Do not fit a replacement multiplier.** Calibrate where the errors arise:
   - the relist rule (10E strict-else-uncertain);
   - the unknown weights, against their own event (not target B's labels, §15);
   - then score demand forecasts on recorded journal forecasts.
4. **Units, not auctions.** If any ratio is kept for monitoring, compute it in units by segment, and show it with its interval and n.
5. **Champion–Challenger (10H)** only after 1–4, with a pre-registered metric and a 14-day guardrail.

## 12. Tests

`tests/test_demandfactors.py` (version 1: 11 tests; version 2: 22, §13) covers:

- the production formula and the weighted, units and classification-only variants on a synthetic sample;
- label rules moving the factor;
- unit conservation of each class (partial purchases never move);
- `production_cells` following `checks._guess`;
- the identity patch restored, also after an error;
- `factor_mode` restoring production after every mode, and refusing an unknown mode;
- the off mode recording itself;
- the bootstrap: deterministic, item clusters, undefined draws counted;
- inventory consistency, and factor runs and pairs consistent.

## 13. Response to the review of 15-12-2026 (version 2)

The review kept the merge closed and asked for P0-77 to P1-81. Each finding is answered with a verdict, the code evidence, the reproduction on the real backup, the minimal correction, its regression tests and what remains open.

**Version 2 reproduction.** `python -m auction_forever.demandfactors analyse ... --baseline <10E impact-10e.json>` was run twice on fresh copies, with code 27ce8b1. Both runs gave identical results: `results_sha256` afc95609…. The preflight passed (nothing in the backup after the stored run, one statistics vintage). The 10E report was verified against its recorded hash (0b0f2b71…) rather than trusted from the constant.

### 13.1 P0-77 — Identity, selection and automatic reactivation: **Confirmed**

**Code evidence.** `checks._post_rows` joins `my_posts.auction_id` (through `ownresults.trusted_id`) to `auctions` by id and house only. Nothing compares item, suffix, quantity, price or timing. Two posts recording one id would both count.

**Identity standards (real backup).** 323 posts of the window record an id. The houses searched were all six of the region (114, 116, 117, 119, 121, 125), not only yours.

| Client id class | Sure client id | API evidence | Posts |
|---|---|---|---|
| legacy | yes | compatible | 3 |
| legacy | yes | no API row | 2 |
| lifo | no | compatible | 197 |
| lifo | no | conflict (quantity) | 6 |
| lifo | no | no API row | 115 |

- No id is held by two houses (0 ambiguous cross-house candidates).
- No id is recorded by two posts.
- The only conflict is quantity (6 posts, all LIFO).

**Check rows under each standard** (the rows `sale_check` would count):

| Standard | Check rows | Reactivates? |
|---|---|---|
| historical (every recorded id; the stored run) | 189 | yes |
| API-compatible (any recorded id, compatible API evidence) | 184 | yes |
| trusted (sure client id, current rule) | 3 | no |
| sure client id and API-compatible | 3 | no |

- "API-compatible" is not confirmed identity: the API has no seller, and a LIFO swap between two posts of the same item, quantity and price is invisible to it.
- The 189 historical observations stay exploratory.

**Mail pairing (question 2).** The identity rule also feeds `sellresults.pair` (a post's own mail by id; posts whose mail is known are not paired by guess). Under the historical rule, **0 of 430 posts** change their status or sold units on this backup, and so do 0 of the 189 check rows. On this backup, the identity rule changes which posts reach the API join, not the truth they are scored against. This is an observation on one backup, not a guarantee.

**Exact reactivation condition.** `checks.sale_check` returns a factor that `analysis.market_v2` applies when all of the following hold:

- `SALE_CHECK_CORRECT` is on (the default);
- n ≥ `SALE_CHECK_MIN` (30);
- counted_sold > 0.

Here n counts the `my_posts` rows that meet all of these:

- posted in the last 30 days;
- status sold, expired or cancelled after the mail pairing (not partly sold, listed or waiting);
- `trusted_id` (id_match single, same or legacy, and not collided) is the id of an ended API auction of one of your houses.

n counts accepted joins, not confirmed identities. Reaching 30 sure client ids does **not** guarantee 30 confirmed API observations: nothing checks item, suffix, quantity, price or timing, and duplicates would count twice. The same text is stored in the output (`identity.reactivation_condition`).

**Clean-population guarantees.** No additional validation sample is built in this PR. The sure-and-compatible standard has 3 observations. Any future validation sample must take the 10A–10D guarantees (clean cohort, evidence available at the run time, no import collision or journal conflict, maturity per event) before it is read.

**Minimal correction.** `api_identity`, `identity_audit`, `identity(mode, allowed)` with the API standards, `pairing_effect`, and `REACTIVATION`. The historical reproduction is unchanged (1.3333 on 189, same cells).

**Tests:** compatible; the same id in two houses (ambiguous); incompatible suffix (variant), item, quantity, price and timing conflicts; no API row; duplicate observations (two posts, one id); API identity modes refuse without the compatible set and restore `trusted_id`; post keys.

**Residual limitations:**

- The timing tolerance (first seen from 10 minutes before to 3 hours after the post) is a choice.
- An API-compatible LIFO id may still be swapped with another post of the same key.

### 13.2 P0-78 — Denominator fidelity and units: **Partially confirmed**

**Code evidence.** Version 1's weighted and units variants rebuilt the engine's contributions from labels (`_contrib`). Three things differed from the engine:

- they used `p_sold` whatever `EXACT_CLOCK` said;
- they did not apply the 9.1 gap rule (`ended_at - last_seen ≤ MAX_GAP_H`) or the valid-price rule;
- they clamped negative partials.

**Correction.** `engine_row` runs `kpis._units_sql()` itself (the effective unknown weight, gap and price rules, unclamped) restricted to one auction, and names the reason when the engine leaves an auction out. `engine_variants` keeps auction counts apart from unit volumes, and terminal sales, partial purchases and weighted unknowns apart.

**Reconciliation on the real backup.**

- 182 of 189 auctions agree exactly with the label reconstruction.
- The 7 others are auctions **the engine leaves out**: gap over 2 h (3 true sales, 4 expiries). The production check reads them; the statistics never count them.
- `EXACT_CLOCK` is on, so v1's weight was the engine's.
- No negative partial and no partial purchase occurs in this sample (partial units 0).

| Population | n | count, production | count, weighted (engine) | units (engine) |
|---|---|---|---|---|
| Historical check (v1 label reconstruction) | 189 | 1.333 | 0.946 | 1.069 |
| Historical check, engine-exact (7 left out by the engine) | 182 | 1.326 | **0.928** | **1.061** |
| + API-compatible identity | 177 | 1.279 | 0.910 | 0.951 |
| + quantity matches the API stack | 177 | 1.279 | 0.910 | 0.951 |
| + ended in the 14-day velocity window | 177 | 1.279 | 0.910 | 0.951 |
| C2 as the engine applies it (own copy, `correctionimpact.correct`) | 182 | 1.326 | 0.924 | 1.029 |

- **The denominator mismatch is deterministic and survives the exact engine.** Production 1.326 against weighted 0.928 on the same 182 auctions.
- **Counts and units differ.** 0.928 (counts) against 1.061 (units) on the same auctions. Your sold stacks are larger than the engine's average counted unit.
- **The clean volume-compatible population** removes the 5 posts whose API evidence conflicts or is missing. Its units ratio is 0.951.
- **Window:** all 189 check rows ended inside the 14-day velocity window. The check's 30-day window and the engine's 14-day window give the same population on this backup.
- **C2 in the engine:**
  - 11 relist cancellations become unknown with weights (15 unknown → sold);
  - the production ratio stays 1.333 under the historical identity (checked by running `checks.sale_check` on the C2 copy);
  - the engine-exact weighted ratio is 0.924, against 0.928 for the v1 label reconstruction C2x.

**Partial sales (question 4).**

- Partly sold posts never enter the check (status `partly`).
- In the window there is 1 such post. Under the historical rule it is linked to an ended API auction (2 sold, 1 back); the engine counts 0 units for that auction.
- With one observation, the effect of partial sales on the units ratio cannot be estimated.

**Wording.** The weighted ratio is not an identified global demand correction. It describes how far the engine's own expectation on these selected auctions differs from your mails.

**Tests:**

- `engine_row` against `kpis._units_sql` totals on a synthetic table (relist partial, unknown with `p_sold`, gap over 2 h left out, no row);
- `engine_variants` (counts, units, partial, unknown, exclusions; negative partials kept, never clamped);
- `reconcile` naming exclusions and clamped partials.

**Residual limitations:**

- The units ratio compares mailed sold units with engine units of the same auctions. It is a volume ratio of one selected sample, not of the market.

### 13.3 P0-79 — D4 observation and flow semantics: **Confirmed**

`hidden_semantics` on the 109 scans of the window.

| Quantity | Units |
|---|---|
| Observed in scans (matched, ambiguous, not found) | 177,796,577 |
| Hidden, production set rule | 7,802,437 |
| Hidden, multiset rule (listings beyond the API auctions that fit) | 7,825,639 |
| Hidden, scans with a complete 2 h follow-up (108 of 109) | 7,559,009 |
| Hidden and already in the previous scan (the same inventory again) | 872,807 (11.2 %) |
| Hidden and new since the previous scan | 6,929,630 |
| Unique hidden keys over the window (item, suffix, stack, price; 162,753 keys) | 6,490,311 |
| Hidden listings sharing a key with an identical listing | 147,964 listings; 7,737 keys also had some API match |

**Hours between scans:** median 1.7, p10 0.28, p90 7.8, max 11.6. Production divides by the number of scans, which reads every scan as one hour of new flow whatever the interval. With scans as irregular as this, that normalisation is not defensible as a rate.

**The same formula on narrower counts**, at sold share 0.5 / 1:

| Count used | Factor at 0.5 | Factor at 1 |
|---|---|---|
| Set rule (production recount) | 1.108 | 1.215 |
| Complete follow-up only | 1.104 | 1.208 |
| New since the previous scan | 1.096 | 1.191 |
| Unique keys | 1.090 | 1.179 |

**What the counts are.** They are inventory observations and new listings that the API never matched, not terminal sales. Nothing observed tells whether an unseen listing was bought, cancelled, still listed or matched under another key. No hidden-sale rate is estimated.

**What remains identifiable without seller-side evidence (question 6):**

- that such listings exist;
- their units by stack (almost all 20+ commodity stacks);
- how often the same key is seen again.

The share that sold is not identifiable.

**Not shown to be disjoint events.** D1 and D4 read different samples, but no evidence shows they are disjoint economic events (§6, amended).

**Stale-cache correction design** (separate PR; D4 stays off). A kept per-scan count (`kpi_checks` kind `hidden_scan`) is valid only for the inputs it was computed from. Key each kept row by:

1. the scan's content fingerprint (row count and a hash of item, suffix, stack, price and match status);
2. the scan's matching state (`api_checked_at`, matched / ambiguous / unmatched counts);
3. the API evidence of its window (the newest snapshot at or after the scan + `HIDDEN_WINDOW`, and the count of auctions first seen in that window);
4. the configuration (`HIDDEN_WINDOW`);
5. an algorithm version constant.

A row whose key differs is recounted. A row whose window is not yet complete is never kept. Old rows without a key are recounted once. Tests: content change, re-matching, late API picture, window setting change, version bump; each forces a recount; an unchanged key reuses the row.

**Tests** for D4 semantics are covered by the real run, not by unit tests. The design above lists the tests the cache PR must carry.

### 13.4 Separate safety change proposal (not implemented)

**Goal.** D1 never changes demand by itself. Proposed as a separate, minimal PR, to be approved on its own.

**Design:**

- **Applied factor stays neutral.** `analysis.market_v2` uses `applied = 1.0` for D1 unless a new explicit setting `sale_check_apply` (default off) is on. `SALE_CHECK_CORRECT` keeps its meaning only for the diagnostic.
- **Diagnostic unchanged.** `checks.sale_check` still computes and writes its rows (cells, total, factor).
- **Three values recorded on the total row:**
  - `calculated` (the ratio, clamped);
  - `applied` (1.0, or the calculated value when explicitly switched on);
  - `status`: `below_minimum`, `computed_not_applied` or `applied_by_setting`.
  The Checks of the method page reads them.
- **No automatic activation.** Reaching `SALE_CHECK_MIN` changes `status` from `below_minimum` to `computed_not_applied`, never to applied.
- **D4 untouched** (off, with its current rows).

**Tests:**

- at 29, 30 and 31 check rows, the calculated value appears from 30 on, and the applied value is 1.0 in all three;
- with the explicit setting on, the applied value equals the calculated value;
- D4 rows and state are unchanged;
- golden test: flag-off statistics identical to main on the 7B fixture.

**Effect.**

- On this backup today: none (the factor is already dormant, 3 rows). The stored statistics carry × 1.333 from the older run and would lose it only at the next recompute (as they already do with current code).
- After the change: a recompute never multiplies by D1, so velocity, `days_of_supply`, `miss_rate`, the demand series and everything derived stay as F1 (§8), and the export follows F1.
- Without the change: the first recompute after the 30th accepted join applies whatever ratio the check then computes.

### 13.5 P0-80 — Complete factor impact scenarios: **Confirmed**

**Runs.** Eight full-rebuild runs and four retention-safe runs, each on its own copy, made with code 27ce8b1 frozen by `git archive`. Every run sets D1 and D4 explicitly and records the settings as they stood inside the factor context.

| Run | Labels | D1 | D4 |
|---|---|---|---|
| F1 | — | off | off |
| FH | — | historical | off |
| FW | — | weighted (engine-exact, 0.928) | off |
| FD4 | — | off | stale counts (1.177) |
| FD4R | — | off | recounted (1.108) |
| FC2N | C2 | off | off |
| FC2H | C2 | historical (stays 1.333) | off |
| FC2W | C2 | weighted (0.924) | off |
| RF1, RFH, RFW, RFC2N | as F1, FH, FW, FC2N | | |

The retention-safe runs add up only the summary days of known completeness and keep the stored sums of the others.

**Checks.**

- F1 is identical to the 10E S0r run: 109,334 of 109,334 rows and the export.
- Execution identity is compatible for both run sets; the only listed change is `methodology.sections`.
- The impact report ran twice with identical results: `results_sha256` fc227796….

**Decomposition** (54,667 market rows):

- **Direct:** the velocity ratio per row. Rows that are not a ratio are counted apart: 231 rows have zero velocity in the base (234 under C2), 3 go to zero under C2, and none are missing or undefined.
- **Indirect engine effects:** the market rows whose change reaches prices, chances, durations or decision fields. For every factor-only pair, 8,962 market rows change only in direct fields; all the others also change downstream fields. The comparison shows downstream changes, not whether they come from a deterministic derivation or a re-estimated parameter (§17.2). (Version 2 called these refits.)
- **Total:** the market rows whose export changes above threshold.

| Pair | Direct (median) | Price rows | Probability rows | Duration rows | Decision rows | Above export threshold |
|---|---|---|---|---|---|---|
| F1 → FH historical D1 | 1.333 | 15,916 | 44,412 | 25,737 | 10,083 | 24,517 (44.8 %) |
| F1 → FW weighted D1 | 0.928 | 8,186 | 44,399 | 8,420 | 3,550 | 9,321 (17.1 %) |
| FW → FH | 1.436 | 19,392 | 44,415 | 29,531 | 12,740 | 29,932 (54.8 %) |
| F1 → FD4 stale counts | 1.177 | 12,901 | 44,411 | 21,267 | 6,778 | 20,577 (37.6 %) |
| F1 → FD4R recounted | 1.108 | 6,502 | 44,406 | 10,698 | 2,902 | 10,599 (19.4 %) |
| FD4R → FD4 (stale against recounted) | 1.063 | 7,756 | 44,402 | 13,975 | 3,979 | 13,614 (24.9 %) |
| F1 → FC2N C2 labels, both neutral | 1.000 | 44,496 | 54,515 | 10,703 | 4,272 | **45,395 (83.0 %)** |
| FC2N → FC2H | 1.333 | 14,819 | 44,038 | 23,199 | 11,443 | 22,872 (41.8 %) |
| FC2N → FC2W | 0.924 | 10,155 | 44,021 | 12,497 | 4,916 | 13,223 (24.2 %) |
| FH → FC2H | 1.000 | 44,001 | 54,515 | 7,727 | 5,781 | 44,540 (81.5 %) |
| FW → FC2W | 0.996 | 44,070 | 54,515 | 6,520 | 3,029 | 44,896 (82.1 %) |
| F1 → FC2W | 0.924 | 44,720 | 54,515 | 9,415 | 3,934 | 45,554 (83.3 %) |

**Key fields, factor-only pairs** (rows changed; median absolute change):

| Pair | Recommended price | 8 h recommended chance | 24 h ETA |
|---|---|---|---|
| F1 → FH | 1,460 rows, 16.8 % | 5,360 rows, 4.7 points | 2,500 rows, 2 h |
| F1 → FW | 3,697 rows, 18.6 % | 13,629 rows, 3.3 points | 2,239 rows, 3 h |
| F1 → FD4R | 1,876 rows, 8.1 % | 11,304 rows, 1.8 points | 1,486 rows, 1 h |
| F1 → FC2N | 20,580 rows, 1.4 % | 37,603 rows, 3.9 points | 2,101 rows, 2 h |

**Segments, rows above the export threshold:**

- F1 → FH: gear 21,815, commodity 2,702; liquidity q1–q4: 5,164 / 7,659 / 6,499 / 5,195.
- F1 → FC2N: gear 41,320, commodity 4,075; liquidity q1–q4: 11,829 / 11,060 / 9,856 / 9,204; low-frequency 3,446.

**Retention-safe against full rebuild** (rows above the export threshold):

| Pair | Retention-safe | Full rebuild | Jaccard |
|---|---|---|---|
| RF1 → RFH | 24,517 | 24,517 | 1.000 |
| RF1 → RFW | 9,321 | 9,321 | 1.000 |
| RF1 → RFC2N | 45,241 | 45,395 | 0.996 |

The factor effects are untouched by completeness: a multiplier does not depend on the summary days. The label effect survives the retention-safe comparison.

**Answers to questions 7 to 9:**

- **Question 7 (stale against reconstructed cache).** The recounted D4 (1.108) moves 19.4 % of market rows above threshold, against 37.6 % for the stale counts. Stale against recounted alone moves 24.9 %.
- **Question 8 (is C2 dominant with both factors neutral?).** Yes: C2 with both factors neutral moves 83.0 % of market rows above threshold, more than any factor alone (17.1–44.8 %). Probabilities move on 54,515 rows.
- **Question 9 (robust to completeness limits?).** Yes for these runs: the factor pairs are identical with retention-safe rollups, and C2 agrees at Jaccard 0.996.

**Indirect engine effects.** Most of a factor's total effect is not the multiplier itself. Only 8,962 market rows change in direct fields alone; chances change on about 44,400 rows. The sell-time model reads the scaled demand series, which is the likely path, but the comparison itself only shows that the fields changed. No replacement multiplier is fitted.


### 13.6 P1-81 — Reproducibility and scientific claims: **Partially confirmed**

**What was missing and is now in place:**

- **Preflight.** `analyse` now runs `correctionimpact.preflight` (no row after the stored run, one vintage), as the engine runs already did.
- **Evidence vintage** is covered by the same preflight (posts, mails, scans and API rows after the run time refuse the backup).
- **Binding.** The output header records the source fingerprints, the effective settings (`tuning.clean`), the preflight counts and the code hash. Each engine run records its factor settings as they stood inside the factor context.
- **10E baseline.** Verified from its file (`--baseline`): the results hash is recomputed and compared with the recorded hash and the constant. F1 is compared row by row with the 10E S0r run (`--baseline-run`); version 3 verifies that run's provenance first (§17.1).
- **Identities.** Scenario execution identity and report aggregation identity are kept apart (`codeidentity`, as in 10E). The engine runs are made from a `git archive` of 27ce8b1.
- **No overwrite.** `analyse` and `impact` refuse an existing output file.
- **Intervals.** An interval is reported only with at least 95 % valid draws and 20 item clusters; otherwise it is marked not reported, with the reason. Segments with fewer than 30 auctions or 10 items are marked unsupported (stack 20+, snapshot gap ≤ 1 h and > 2 h here).
- **Selection.** §4 reports the observed inclusion by outcome (28 % against 72 %). The mechanism (fast sales never in a picture) is a proposed explanation, not established.

**What was already in place:** source fingerprints, identical double runs, frozen engine code.

**Residual limitation:** one backup, one realm.

## 14. Answers to the review's questions

1. **Defensible observations per identity standard:**

   | Standard | Check rows |
   |---|---|
   | Historical | 189 |
   | API-compatible | 184 |
   | Sure client id | 3 |
   | Sure and API-compatible | 3 |

   None is confirmed identity.
2. **Does historical identity alter the mailbox pairing?** Not on this backup: 0 of 430 posts change status or sold units.
3. **Does the weighted denominator reproduce the engine exactly?** Yes for 182 of 189 auctions. The 7 others are left out by the engine's gap rule; the production check counts them.
4. **How do partial sales change the units ratio?** In the check sample, partial purchases contribute 0 units. One partly sold post is outside the check, so the effect is not estimable here.
5. **How much D4 evidence is affected by incomplete follow-up and repeated scans?**
   - incomplete follow-up: 1 scan, 3 % of hidden units;
   - already seen in the previous scan: 11 %;
   - unique keys: 17 % fewer units than the per-scan sum.
6. **What remains identifiable about hidden flow without seller-side evidence?** That such listings exist, their size and stack, and their repetition. Not the share that sold.
7. **How different are stale-cache and reconstructed-cache engine results?** 37.6 % against 19.4 % of market rows above the export threshold; stale against recounted alone moves 24.9 % (§13.5).
8. **Does C2 remain dominant when both factors are neutral?** Yes: 83.0 % of market rows above the export threshold (§13.5).
9. **Are the main conclusions robust to historical completeness limitations?** For these runs, yes: the factor pairs are identical, and C2 has Jaccard 0.996 (§13.5).
10. **What can support a deterministic safety change, and what needs prospective validation?**
    - **Deterministic, supportable now:**
      - D1's denominator ignores weights the engine counts (code fact, reproduced exactly);
      - D1 reactivates by count, not identity;
      - D4's cache is stale;
      - D4's per-scan normalisation ignores scan intervals.
    - **Needs prospective validation:**
      - any non-neutral demand level;
      - the relist and unknown-weight rules;
      - any hidden-sale share;
      - any segment factor.

## 15. Preparation for 10G (not implemented)

**Kept apart**, each with its own event and population:

- **A. Market event classification.** Sold / cancelled / expired / unknown per auction. Evidence: sure-id own auctions with mails (target: was this auction bought?).
- **B. Market quantity and demand.** Units per hour by market. No direct label exists; only own-sample volume ratios and engine consistency.
- **C. Full-stack sale probability at a horizon** (target B, approved in 10D).
- **D. Gear-specific probability semantics** (variant share, 10D decision).
- **E. Economic policy outcomes** (actual listings, prices and returns).

**The unknown-outcome weight belongs to A and B.** It asks whether an auction whose ending the pictures missed sold, and how many units. Target B (C) asks whether a full stack sells within h of being listed. These are different events, with different validation requirements:

- **Unknown weight:** sure-id own auctions whose API ending is unknown, matched to their mails; the outcome is sold units by the time of the API disappearance; the weight is scored per time-left bucket and `p_sold` decile, with the exact clock's version recorded.
- **Target B:** posts with contracted duration ≥ h, journal-recorded forecasts, maturity h + mail lag, clean cohort.

A and B are not calibrated on C's labels without showing the events are compatible.

**10G starts with an evidence-readiness gate, not a refit.** Each item is verified and reported before any model work:

- recorded forecasts (journal), action compatibility (sellWithin vs listing), model version;
- temporal availability (forecast made before the outcome);
- outcome maturity;
- identity quality (sure ids, API compatibility);
- uncertainty (valid bootstrap and cluster counts).

A backup taken after 20 December does not by itself make recalibration possible.

## 16. Working hypotheses of the review: support and refutation

| Hypothesis (review §9) | Result | Evidence |
|---|---|---|
| Some of the historical factor's apparent effectiveness comes from unreliable identities | **Partially supported** | 186 of 189 ids are LIFO guesses. Restricting to API-compatible ids changes production only from 1.326 to 1.279 (182 → 177). Unreliable identity makes the factor unidentified more than it explains its size. |
| The denominator mismatch remains a deterministic defect after reproducing the exact engine | **Confirmed** | Engine-exact: 1.326 (production) against 0.928 (the engine's own weights) on the same 182 auctions. |
| A volume-compatible ratio may differ from the auction-count ratio | **Confirmed** | 0.928 in counts against 1.061 in units (0.910 / 0.951 in the API-compatible population). |
| The hidden-flow range may narrow or widen once scan repetition and follow-up are considered | **Supported (narrows)** | Factor at share 0.5: 1.108 → 1.096 (new listings only) → 1.090 (unique keys). The irregular scan intervals make any per-hour reading doubtful. |
| The corrected D4 cache has a smaller downstream effect than the stale cache | **Confirmed** | 19.4 % against 37.6 % of market rows above threshold. |
| Neutral factors may be more defensible than a new correction | **Supported** | The weighted and units intervals include 1. Every non-neutral value depends on the label rules, the identity standard and the population. |
| The main label effects survive the retention-safe comparison | **Confirmed** | Jaccard 0.996 (C2), 1.000 (factors). |
| A single universal factor may be inappropriate even if its aggregate value is close to one | **Partially supported** | Production differs by kind (1.54 against 1.10). Weighted segment intervals mostly include 1, so heterogeneity of the weighted ratio is not established. The market's large commodity stacks are uncovered. |

**Contrary evidence kept:**

- Historical identity does **not** change the mail pairing on this backup.
- API-compatible ids reproduce almost all of the historical sample (184 of 189). LIFO guesses are mostly consistent with the API evidence available, even though they are not confirmed.


## 17. Final review of 16-12-2026 (version 3)

The final review approved the architecture, the scientific analysis, the reproduction of the historical factor, the additional scenarios and the retention-safe sensitivity. It authorised the merge after two localised corrections. **Factor 1 is approved as the experimental reference, not as a statistically proven optimal factor.** No evidence here establishes an optimal non-neutral global factor.

**Reproduction.** Code 924a5aa, frozen with `git archive`:

- **Analysis:** run twice on fresh copies, identical, `results_sha256` 7bd4c644…. Every number of §13 is unchanged; the only addition is the market scope of §17.2.
- **Impact report:** run twice, identical, `results_sha256` 1c963c69….
- **Engine runs:** the twelve runs of §13.5 are read as they are, not repeated. Execution identity against 27ce8b1 is compatible with nothing changed in the closure. The names the runs saw (`DEMANDFACTORS_VERSION`, `LABEL_BASELINE`, `FIELD_GROUPS`) are kept; the report-only additions are new inert constants (`DEMANDFACTORS_REPORT_VERSION` 3, `S0R_CONTENT_SHA256`, `REPORT_FIELD_GROUPS`, …).

### 17.1 P1-81b — Baseline provenance and equality: **Confirmed**

**Finding.** Version 2 compared F1 with any file given as `--baseline-run`. It checked neither the file's provenance nor rows present on one side only (it counted F1's rows found identical in the baseline). An unverified comparison could therefore read as an acceptance success.

**Correction.** The comparison now has exactly one of four states:

| State | Meaning | Acceptance evidence |
|---|---|---|
| `verified_identical` | provenance verified; rows and export identical in both directions | yes |
| `verified_different` | provenance verified; some row or export entry missing, added or different | no |
| `not_supplied` | no baseline run given | no |
| `unverifiable` | unreadable, not a run file, or a provenance check failed (listed) | no |

**Provenance checks:**

- the content hash recomputed from the file equals the file's own;
- it equals the S0r hash listed in the run manifest of the verified 10E report (5645cfd5…, pinned as `S0R_CONTENT_SHA256`);
- scenario identity: name S0r, no label flag, full rebuild;
- inputs equal to F1's except the engine trees (`code_sha256`, `stored_code`), each verified by its own execution identity;
- effective settings equal.

**Equality** is compared in both directions for the statistics rows and the export entries: only in F1, only in the baseline, shared identical, shared different.

**Real backup:** `verified_identical`. 109,334 rows and 54,436 export entries on each side, none only on one side, none different.

**Factor semantics.** S0r ran the production D1, dormant under the PR 4 identity rule (3 accepted joins, fewer than 30), and D4 off. F1 sets both off explicitly. The two agree only while D1 stays dormant.

**Tests:** not supplied; verified identical; verified different with rows missing on each side, an extra row and a changed export entry; missing rows alone make it different; unverifiable for a wrong own hash, label flags, another scenario name, a retention run, other settings, another backup stamp, a hash not listed in the 10E report, an unreadable or missing file; different engine trees allowed.

**Residual limitation:** the 10E report's run manifest is in its header, which its results hash does not cover. The S0r hash is therefore pinned in the code as well.

### 17.2 P1-82 — Market scope and attribution: **Confirmed (no numerical change on this backup)**

**Finding.** Version 2 passed every house with snapshots in the region to the check, while the scope written is `pve_horde`. Production (`kpis` → `analysis.market_v2`) passes only the houses of one market: houses with snapshots grouped by server type and faction (`markets.MARKET_SQL`).

**Correction.** The check now uses the production market houses of `pve_horde` (`pitbacktest.market_houses`). `market_scope` reports each population apart:

| Population | Houses (real backup) | Use |
|---|---|---|
| Production market houses (`pve_horde`) | 114 | the check, the factor, the reproduction |
| Every house with snapshots (version 2) | 114 | none now; reported for comparison |
| Identity search (every house with auctions) | 114, 116, 117, 119, 121, 125 | the identity audit only, wider on purpose: cross-house ambiguity is only visible there |

On this backup the region has snapshots for house 114 only, so the historical reproduction and every figure are unchanged. On a database with more houses, version 2 would have mixed markets.

**Not reproduced:** production also drops a market house whose statistics it cannot read (`house_market` None). That is not reproduced here.

**Attribution.** "Refit" is no longer used for what the comparison shows. The field groups are now:

- **multiplier:** the fields `market_v2` scales deterministically by the factor (`miss_rate`, `velocity_per_hour`, the demand series via `_scaled`);
- **derived:** arithmetic on them (`days_of_supply` = listed units / velocity);
- **indirect engine effects:** price, probability, duration and decision fields that changed downstream.

The comparison shows that downstream fields changed. It does not show whether through a deterministic derivation or a re-estimated parameter. **Actual parameter refits are not measured.**

| Pair | Direct only | Direct and indirect | Indirect only | Market rows changed |
|---|---|---|---|---|
| Factor-only pairs (F1 → FH, FW, FD4, FD4R; FW → FH; FD4R → FD4) | 8,962 | 45,705 | 0 | 54,667 |
| Factor pairs under C2 (FC2N → FC2H, FC2W) | 9,177 | 45,490 | 0 | 54,667 |
| F1 → FC2N (labels, factors neutral) | 0 | 38,356 | 16,161 | 54,517 |
| FH → FC2H | 0 | 38,444 | 16,073 | 54,517 |

A factor never reaches a downstream field without changing a direct field, as expected of a multiplier. The label rules change downstream fields on 16,161 rows whose direct fields stay the same.

**Tests:** the check's houses are the market houses; `market_scope` reports the version-2 population and the wider identity search apart; field groups separate multiplier, derived and indirect, with no group called a refit.

### 17.3 Findings preserved

- Historical D1 1.3333 reproduced; the 189 historical observations remain exploratory.
- 184 API-compatible, 182 engine-included, 177 both.
- 3 reliable client ids compatible with API evidence, but no confirmed client-to-API identity.
- No change in mail pairing on this backup under the historical identity rule.
- Engine-exact weighted ratio 0.928 and units ratio 1.061; API-compatible units ratio 0.951.
- C2 remains dominant with neutral factors.
- D4 measures inventory observations, not identified hidden sales. Irregular scan intervals rule out a simple per-scan to per-hour reading.
- Retention-safe effects agree closely with the full rebuild.

**Next:** a separate, minimal D1 safety PR (neutral applied D1, diagnostics kept), then PR 10G's readiness gate. Nothing is activated.
