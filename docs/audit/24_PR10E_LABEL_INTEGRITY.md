# 24 — PR 10E: Outcome classification and label integrity

Phase 0, PR 10E. Everything here runs offline, on copies of a backup:

- **Diagnosis:** `python -m auction_forever.labelintegrity <backups> <backup> <workdir> <out>` runs the diagnosis on one copy and the actual A2-01 repair on a second copy.
- **Label scenarios:** the PR 7B engine runs each one on its own copy, with `python -m auction_forever.correctionimpact ... --scenario LS|LU|LZ|LN|C1|C2|…`.
- **10E.2 report:** `python -m auction_forever.labelintegrity impact ...`.

Nothing in the app changes: not the live databases, the statistics, the export, the pricing or any setting. No rule is activated, no consumer is migrated, no model is fitted, and no global demand factor is touched. A2-01 (`reappear_fix`) stays off in production.

Status: version 2, after the independent review of 15-12-2026 (§13). The review split the work in two:

- **10E.1, corrected diagnosis and evidence integrity:** §1–§12.
- **10E.2, full offline correction impact:** §14.

**Unmerged until independent review and explicit approval.**

**Inputs**

- Backup 20261213-130333, house 114 (EU, PvE Horde).
- Analysis window: the 7 days before the stored statistics cutoff (1796556649 to 1797161449). 9,923,483 auctions ended in the window; 293,797 were still listed at the cutoff.
- Input fingerprint `14947c4be7dc06c2`. It is identical on both copies, and before and after the run.
- PR 10D's main hash inside this run is 271c77df, which is the merged 10D v3.

**Reproducibility**

Two runs on fresh copies, with code 4336db9 frozen, gave identical hashes: `main_analysis_sha256` fce43a91… and `report_sha256` 517b1e84….

Outputs are in `/mnt/project-files/phase0/pr10e/real-20261213-v2/`.

## 1. Three layers

| Layer | What it is | Where it lives |
|---|---|---|
| 1. Market observations | API pictures (identity, first and last sighting, time left, quantity, disappearance, reappearance), in-game sightings, mails | `auctions`, `addon_*`, mails |
| 2. Event classification | sold / expired / cancelled / unknown per auction; in this PR also **uncertain** (neither a sale nor a cancellation is supported) | `history.record`, `saleclock`, `kpis._UNITS` |
| 3. Label eligibility | target, horizon, contracted duration, full vs any, maturity, identity and timing confidence, conflicts, forecast agreement | `selectionbias.outcome` (10D), `target_b_level` (§9) |

A layer-2 class never becomes a layer-3 label by itself.

## 2. Classifier inventory and consumers

| Rule | Code | What it does | Issue |
|---|---|---|---|
| Disappearance | `history.guess_outcome` | Compares the time left with the gap since the last picture to call the auction sold, expired or unknown. With `EXPIRY_CLOCK`, an auction gone before the latest lower bound of its end is sold. | Timing comes from buckets: SHORT 0–0.5 h, MEDIUM 0.5–2 h, LONG 2–12 h, VERY_LONG 12–48 h. |
| Exact clock | `saleclock.p_sold` | Gives each unknown a sale probability; at 0.999 or more the unknown becomes sold. | Model-based, not observed. |
| Relist | `history.record` | A sale becomes a cancellation when a new auction in the same picture has the same item, suffix and remaining quantity, at the same or a lower price. | No seller identity. "New" also takes in reappearing auctions (A2-01). |
| Undercut | `history.record` | A sale becomes a cancellation when an auction listed before and after it is at most 0.95 × its price. | Two constants for the same threshold (A2-06), both 0.95 today. |
| Units | `kpis._UNITS` | Cancelled sales: their remaining units are cancelled. Unknowns: quantity × `COALESCE(p_sold, _W)` counts as sold, with no cancellation check (A2-02). Gaps over 2 h are left out. | A2-02 inconsistency. |

**Consumers of these classes** (also in the output, as `consumers`)

| Consumer | Covered by the 7B recompute? |
|---|---|
| `kpis` rollups and `sales_hourly` | Yes |
| `analysis.market_v2` (statistics and export; the relist share comes from `addon_sellers`) | Yes |
| `filltable` | Yes |
| `ownresults` | Yes |
| `backtest` | Only when it is on |
| Survival / sellmodel holdout | No |
| `cancellations._signals` (writes the signal) | No |
| `intrahour.refine` (writes `p_sold`) | No |
| Portfolio, accounting, dashboard, checks, the 7A replay | No: display or replay only |

**Labels in the window (auctions)**

| | expired | sold, no signal | sold, relist | sold, undercut | unknown |
|---|---:|---:|---:|---:|---:|
| gear | 843,839 | 604,121 | 285,210 | 3,814 | 929,091 |
| non-gear | 1,884,808 | 1,670,242 | 1,332,152 | 49,167 | 2,321,039 |

Relist turns 41 % of the auctions **first inferred as sold** into cancellations: 32 % of gear, 44 % of non-gear. These are inferred sales, not independently confirmed ones.

**S0 fidelity.** The S0 rebuilt here equals `kpis._units_sql()` run on the same copy, window and `EXACT_CLOCK`: 0 of 54,135 item/suffix rows differ. Totals:

| Class | Units |
|---|---:|
| Genuine sold | 38,806,032 |
| Cancelled | 11,879,077 |
| Expired | 26,284,899 |
| Unknown counted as sold | 19,309,678.8 |

## 3. Relist and undercut evidence (P0-69)

The relist test is run at two pictures:

- **E** is the picture where the auction disappeared. A *candidate* there is a new auction with the same item, suffix and remaining quantity, at the same or a lower price.
- **L** is the last picture where the auction was still listed, so nothing can have been taken back yet.

An auction seen in only one picture has **no prior-picture evidence**. That is a state of its own; it is never read as "no candidate".

**These counts describe how often the test fires by chance. They do not estimate relist precision.**

### 3.1 Conditioned on the classifier

The relist labels were selected *because* they had a candidate at E, so their E+ share is 1 by construction.

| class (non-gear) | auctions | E+L+ | E+L− | E−L+ | E−L− | E+ no prior | E− no prior |
|---|---:|---:|---:|---:|---:|---:|---:|
| sold, relist | 1,332,152 | 36.4 % | 7.0 % | 0.0 % | 0.0 % | **56.6 %** | 0.0 % |
| sold, no signal | 1,670,242 | 0 | 0 | 28.1 % | 16.9 % | 0 | 55.0 % |
| expired | 1,884,808 | 67.4 % | 8.6 % | 10.3 % | 13.0 % | 0.5 % | 0.3 % |
| unknown | 2,321,039 | 52.7 % | 6.2 % | 8.8 % | 10.3 % | 11.0 % | 11.0 % |

Gear relist labels: E+L+ 33.8 %, E+L− 15.6 %, E+ with no prior picture 50.7 %. **More than half of all relist labels have no prior-picture evidence.**

### 3.2 Independent of the signal

Here every disappearance is grouped by the classifier's first inference (sold whatever its signal, expired, unknown). The grouping is never conditioned on the signal under investigation. Among auctions with a prior picture, the table gives the share with a candidate at E and at L, then the discordant pairs (E+L− against E−L+).

| segment, inference | E+ / L+ | E+L− : E−L+ | ratio |
|---|---|---|---:|
| non-gear, sold | 42.0 % / 70.4 % | 93,683 : 483,761 | 0.19 |
| non-gear, expired | 76.6 % / 78.2 % | 161,552 : 193,106 | 0.84 |
| non-gear, unknown | 75.5 % / 78.8 % | 144,163 : 204,465 | 0.71 |
| gear base, sold | 48.9 % / 73.8 % | 20,535 : 75,504 | 0.27 |
| gear suffix, sold | 12.8 % / 13.2 % | 23,871 : 24,758 | 0.96 |
| gear suffix, expired | 27.3 % / 23.8 % | 74,892 : 59,840 | 1.25 |

By liquidity:

- **Most liquid quartile (q4, 99 % of units):** a new candidate is *less* frequent at the disappearance than one picture earlier, in every class (ratios 0.19–0.86).
- **Thin markets:** the ratio is above 1 in every class. In q1:

| q1 | sold | expired |
|---|---:|---:|
| non-gear | 4.2 | 2.1 |
| gear suffix | 2.6 | 2.0 |
| gear base | 25 (n = 223) | 4.7 |

**Reading**

- In dense markets the relist test fires at the coincidence rate or below it. A stack that disappears is no more likely to be followed by a matching new one than the market's background suggests.
- In thin markets a new matching stack follows an end more often than chance. That holds after expiries too, where sellers often repost, and the excess among sales is larger in some segments.
- That is compatible with some real relists in thin markets, but it does not identify them. A cheaper new stack also lowers the chance of a purchase, so no comparison here is a clean placebo for sales.

### 3.3 Multiplicity and the strict rule

The strict rule needs all of these:

- exactly one candidate at E;
- prior-picture evidence;
- no candidate at L;
- a gap of 2 h or less.

| Relist labels with exactly one candidate | 300,798 |
|---|---:|
| Candidate absent at the last picture | 64,884 |
| … of which gap over 2 h | 630 |
| … **strict** | **64,254** |
| Candidate already present at the last picture | 81,232 |
| No prior-picture evidence | 154,682 |

Version 1 counted the 154,682 labels with no prior picture as strict. That was a defect; it is now fixed and tested.

Multiplicity (end × last, non-gear): 933,558 relist labels had 3 or more candidates at the end, and 536,517 of those had no prior picture.

### 3.4 Reappearing references (A2-01)

- 2,788 relist references were not new in their picture.
- Of those, 760 labels have no other new candidate and lose their only evidence; 2,028 keep another candidate.
- 5,061 references reappear at some time. A later reappearance is not evidence against the relist.

### 3.5 Seller identity

The check uses the full API identity on both sides: region, house and auction. An in-game row counts only when it was matched to that API auction and scanned while the auction was listed. Client ids are never compared with API ids.

| Evidence | Count |
|---|---:|
| `addon_sellers` rows | 208 |
| In-game rows | 17,849,281 |
| … with a seller | 994 |
| Relist labels with a seller on their own side | 10 |
| Relist pairs with a seller on both sides | **0** |
| Pairs with the same seller | 0 |

Sellers are only kept for the scans the addon retained (between 1796065214 and 1797159059). **The stored data cannot identify a relist by its seller.**

### 3.6 Undercut

52,981 auctions (4.2 M units, mostly large commodity stacks) carry an undercut label. None of your linked posts has one, so its accuracy has no own evidence. Whether Forever buyers take the cheapest stack first is not known, and this report does not claim it.

### 3.7 Limitations

- The quantity compared is the units left at the last sighting; a change between the last picture and the disappearance is not seen.
- A candidate can belong to anyone.
- Pictures older than the retention are pruned, so windows longer than 7 days are not comparable.

## 4. Unknown outcomes and timing

**Market unknowns.** 3.25 M auctions (39.5 M units) in 7 days; 99 % have an exact-clock probability.

- The production weighting counts 19.3 M of those units as sold: 33 % of the S0 demand proxy (58.1 M).
- Weight bins (auctions): 0.2–0.4: 2.11 M; 0.4–0.6: 0.35 M; 0.6–0.8: 0.10 M; 0.8–1.0: 0.68 M.

**Own evidence.** This sample is selected and is not extrapolated to the market.

| Population | Unknowns on confirmed expiries | Unknowns on all-sold posts |
|---|---|---|
| Clean | 57, Σp_sold 15.6 | 4, Σp_sold 3.8 |
| Retrospective | 57, Σp_sold 15.6 | 5, Σp_sold 4.1 |

The weights are ordered correctly (mean 0.27 against 0.95), but their absolute calibration looks poor here: about 19 expected sales where 4 happened.

**Three clocks: sale, API disappearance and mail**

- On 58 linked posts, the sale mail arrived a median 0.33 h before the next picture showed the auction gone (p90 +4.5 h).
- The minimum, −14.3 h, points to a heuristic link error. Such posts are now flagged as temporally uncertain (§6).
- The mail-lag sample is selected and is no universal maximum.
- Sales mailed after the listing ended: 8 of 29 two-hour listings and 11 of 115 eight-hour listings. The 2 h horizon is treated separately (§9).

## 5. Label scenarios (P0-70)

The event class and the weight used for sold units are now separate.

- **Partial purchases** (units bought while the auction was listed, 3.93 M) are evidence and never move. Only the terminal units change class.
- **Conservation:** every scenario conserves units and has no negative class (0 of 54,135 items fail). This is also tested.

**Relist rules**

| Rule | A relist label without enough evidence becomes |
|---|---|
| existing | — (the current rule) |
| new_reference | sold, unless a genuinely new candidate exists |
| strict, else sold | sold: the disappearance inference |
| strict, else **uncertain** | uncertain, neither a sale nor a cancellation. Its point estimate uses the engine's unknown weight; its bounds are 0 and 1. |
| off | sold, always |

**Unknown weights** (this changes the weight, not the class)

| Rule | Weight |
|---|---|
| weighted | production |
| relist_zero | 0 when a relist candidate exists. **A heuristic policy choice, not a proven correction.** |
| no_terminal | 0: the lower bound |

| scenario | cancelled | uncertain | genuine | unknown as sold | demand point | demand bounds | items ±10 % (↓/↑) | zero→pos / pos→zero |
|---|---:|---:|---:|---:|---:|---|---|---|
| S0 existing | 11.88 M | 0 | 38.81 M | 19.31 M | 58.12 M | 38.8–78.3 M | — | — |
| S1x A2-01 exclusion approximation | 11.49 M | 0 | 37.59 M | 19.31 M | 56.90 M | 37.6–77.1 M | 26 / 0 | 0 / 0 |
| A2-01 actual repair (§7) | 11.50 M | 0 | 38.02 M | 19.64 M | 57.66 M | 38.0–78.0 M | 6 / 2 | 0 / 0 |
| E1 new reference | 11.87 M | 0 | 38.82 M | 19.31 M | 58.13 M | — | 0 / 0 | 0 / 0 |
| E2 strict, else sold | 5.53 M | 0 | 45.15 M | 19.31 M | 64.46 M | 45.2–84.7 M | 0 / 9,933 | 0 / 0 |
| **E2u strict, else uncertain** | 5.53 M | 6.35 M | 38.81 M | 19.31 M | 64.30 M | 38.8–84.7 M | 0 / 9,797 | 0 / 0 |
| E3 relist off | 4.20 M | 0 | 46.48 M | 19.31 M | 65.79 M | — | 0 / 15,325 | 4 / 0 |
| E4 undercut off | 7.68 M | 0 | 43.01 M | 19.31 M | 62.32 M | — | 0 / 833 | 0 / 0 |
| E5 unknown relist_zero | 11.88 M | 0 | 38.81 M | 15.28 M | 54.09 M | — | 12,070 / 0 | 0 / 11 |
| E6 unknown no_terminal | 11.88 M | 0 | 38.81 M | 0 | 38.81 M | — | 47,686 / 0 | 0 / 3,465 |
| C1 (A2-01 approximation + E2 + E5) | 5.19 M | 0 | 43.88 M | 15.28 M | 59.17 M | 43.9–83.4 M | 6,271 / 4,581 | 0 / 11 |
| C2 (A2-01 approximation + E2u + E5) | 5.19 M | 6.30 M | 37.58 M | 15.28 M | 59.00 M | 37.6–83.4 M | 6,345 / 4,465 | 0 / 11 |
| C2 without reappeared | 5.53 M | 6.35 M | 38.81 M | 15.28 M | 60.27 M | — | 6,262 / 4,501 | 0 / 11 |
| C2 without relist rule | 11.50 M | 0 | 37.58 M | 15.28 M | 52.86 M | — | 12,244 / 0 | 0 / 11 |
| C2 without unknown rule | 5.19 M | 6.30 M | 37.58 M | 19.31 M | 63.03 M | — | 11 / 9,741 | 0 / 0 |

53,633 items with demand were compared.

**The uncertain class's point weight is close to 1.** These rows disappeared with time left, so the engine's uniform weight `_W` is about 0.97 (for gear, 256,448 of 261,155 units). With the engine's existing weighting, preserving uncertainty gives almost the same point estimate as restoring the sale. What changes is the class and the bounds, which widen from 0 to all units. A different weight for uncertain units would be a new statistical treatment, and is not proposed here.

**The cumulative candidates move total demand by +1.5 % (C2) or +1.8 % (C1), but about 10,800 items move by 10 % or more, in both directions.** Removing weak relist cancellations raises demand, and zeroing the unknowns that have a relist candidate lowers it.

## 6. Own validation (P0-72)

**Universe.** Your posts with a unique heuristic API link. Uniqueness is judged over every post of the backup: 204 unique, 96 ambiguous, 130 with no link.

**Evidence grade.** A heuristic post-to-API link plus the unified engine's mail-to-post pairing. It is never a confirmed identity. The sample is not representative: sold posts are linked far less often (10A, 10D).

Each linked post is tagged with its state in the PR 10D population (evidence available at the run time, no import collision or decision conflict):

| State | Posts |
|---|---:|
| Clean | 177 |
| Incomplete | 20 |
| Not mature | 4 |
| Temporally uncertain (sale mail before the API's last sighting) | 2 |
| Ambiguous identity | 1 |
| Excluded by 10D | 0 |

**Truth classes**

- all sold;
- partial;
- confirmed expiry: a complete non-sale whose returns are all expiries;
- confirmed cancellation (none in this backup);
- cancellation with sale;
- unresolved;
- ambiguous.

**Clean population** (truth at the 10D vintage). Rows are rule sets; the columns give the classes each truth group received.

| rule set | all sold (n = 54) | confirmed expiry (n = 123) |
|---|---|---|
| S0 | sold 40, **cancelled 9**, expired 1, unknown 4 | expired 64, unknown 57, **sold 1**, cancelled 1 |
| S1x | sold 40, cancelled 8, left out 1, expired 1, unknown 4 | unchanged |
| E2 | sold 49, expired 1, unknown 4 | expired 64, unknown 57, **sold 2** |
| E2u | sold 40, **uncertain 9**, expired 1, unknown 4 | expired 64, unknown 57, sold 1, uncertain 1 |
| E5 | as S0; 1 unknown at weight 0 | 37 of the 57 unknowns at weight 0 |
| C2 | sold 40, uncertain 8, left out 1, expired 1, unknown 4 (1 at weight 0) | expired 64, sold 1, uncertain 1, unknown 57 (37 at weight 0) |

**Retrospective population** (204 posts, truth from the whole backup): all sold 57, confirmed expiry 125, unresolved 20, partial 1, ambiguous 1. It gives the same picture: 9 of 57 sales labelled cancelled.

**E2 against E2u**

- E2 corrects the 9 apparent false cancellations but adds 1 apparent false sale. The errors move.
- E2u removes the 9 apparent false cancellations without adding a sale: the 10 cases (9 sales and 1 expiry) become uncertain.

Every case a candidate rule changes has an evidence record in the output (`changed_by_rule`): E2/E2u/E3 11, E5 43, E6 70, C1/C2 54.

**Sale mails by auction id** (54 clean): sold 37, cancelled 9, expired 2, unknown 6. Expiry mails carry no auction id.

## 7. Actual A2-01 repair against the exclusion approximation (P0-71)

`lifecycle.repair` (PR 10B) ran on its own copy.

- **Rows repaired:** 29,751 reappeared rows. Evidence grades: exact 28,818, estimated 933, unrecoverable 0.
- **New labels:** expired 11,421, unknown 11,504, sold 4,817, still listed 2,009.
- **Phantom units taken back:** 1,782,013 over the whole history.

Effect in the 7-day window, against S0:

| | S0 | Actual repair |
|---|---:|---:|
| Genuine | 38.81 M | 38.02 M |
| Unknown counted as sold | 19.31 M | 19.64 M |
| Demand point | 58.12 M | 57.66 M |

8 items move by 10 % or more (at most 12.8 %).

The exclusion approximation (S1x) leaves the reappeared auctions out instead of re-ending them, and re-checks the other auctions' references. On its own it moves 26 items down by 10 % or more. It differs from the actual repair by 10 % or more on 8 items (at most 21 %).

**The actual repair does not re-check the relist signals of other auctions.** After it, 2,781 references are still not new, and 755 labels rest only on them. So the two scenarios are not interchangeable. The A2-01 interaction with relist is a separate and small issue (760 labels).

## 8. Ten questions (version 2)

1. **Does relist carry information beyond coincidence?**
   - In dense markets (q4, about 99 % of units), no: candidates are less frequent at the disappearance than one picture earlier, in every class.
   - In thin markets a new matching stack follows an end more often than chance. That holds after expiries too, and more strongly after sales in some segments. It is compatible with some real relists there, but they are not identified.
2. **What can be identified without a seller?** That a candidate exists, how many, and whether one existed before; whether the reference was new; and the coincidence rate by class, segment and liquidity. Which candidate, if any, belongs to the same seller cannot be identified.
3. **How many strict relist cases rely on missing prior evidence?** 154,682 of the 219,566 labels that version 1 counted as strict (one candidate, none known before). With the fix, 64,254 are strict.
4. **What changes if weak cancellation evidence becomes unknown rather than sold?**
   - The classes: 6.35 M units become uncertain instead of 6.35 M more genuine sales.
   - The bounds widen.
   - The point estimate barely moves with the engine's existing weight (about 0.97 on these rows).
   - In your own sample, no false sale is added (E2u against E2).
5. **How much does the actual A2-01 repair differ from the exclusion approximation?** By 10 % or more on 8 items (at most 21 %). Totals: genuine 38.02 M against 37.59 M; unknown counted as sold 19.64 M against 19.31 M.
6. **Do unknown weights still look overestimated under the clean requirements?** Yes, in the clean own sample: Σp 19.4 against 4 sales. The sample is small and selected, and this is not extrapolated.
7. **How do the candidate rules affect statistics and export projections?** Strongly, for every label rule; little for the actual A2-01 repair (§14.6).
8. **Which decisions are robust?** The A2-01 repair, zero-to-positive demand (never), and largely the recommended prices. Chances, durations and decision fields are not (§14.6).
9. **Which findings support deterministic corrections?**
   - the A2-02 inconsistency (the same evidence treated differently for sold and unknown auctions);
   - the reference that was not new (760 labels);
   - A2-06 (two constants);
   - the strict-rule bookkeeping (no prior picture is not an absence).

   These are implementation findings. Choosing the correct statistical treatment (for example a weight of 0) is not deterministic.
10. **Which rules need new prospective evidence?** Every relist alternative (E2, E2u), any unknown weight change (E5, E6), and undercut. They need confirmed own auction ids at posting time and journal-recorded forecasts.

## 9. Target B (P0-73), version 2

Each observation is placed at one level per horizon:

1. **Structurally ineligible:** outside the common population, ambiguous identity, or a contracted duration that is unknown or shorter than h.
2. **Identified from the evidence alone:**
   - a sale mailed by h (it happened before its mail, and never after the contracted end);
   - a complete non-sale with no cancellation.
3. **Identified only under an assumption:**
   - the mail-time convention, or a sale at most L h before its mail;
   - a cancellation read as happening when it was mailed.
4. **Unknown or censored:** not mature (h + 8 h, itself an assumption), cancelled before h, unresolved, or indeterminate.
5. **Forecast eligibility:** 0 in this backup, because no recorded forecast exists.

| h | production C | level 1 | level 2 | level 3 | level 4 | unconditional bounds | conditional (lag ≤ 1 h / 2 h / 8 h) |
|---|---:|---:|---:|---:|---:|---|---|
| 2 | 391 | 12 | 281 | 94 | 45 | 29.1–54.1 % | 31.1 / 32.3 / 38.1 % (bounds 29.1–35.7 / 29.1–39.2 / 29.1–52.8 %) |
| 8 | 360 | 94 | 308 | 6 | 24 | 51.6–53.5 % | 51.8 / 51.8 / 52.1 % |
| 24 | 237 | 348 | 66 | 0 | 18 | 69.7 % | 69.7 % |

- Level 1 is 4 with ambiguous identity and 8 with unknown duration, plus the listings shorter than h: 82 at 8 h and 336 at 24 h.
- The rates are unweighted shares of the eligible set; the weighted 10D rates are in report 23.
- **Lag None is a convention, not the sale time.** At 2 h the unconditional evidence leaves 94 observations open.
- Gear plan chances remain separate. This report makes no Brier or ECE claim on this backup.

## 10. Hypotheses (review §9): support and refutation

| Hypothesis | Support | Against / limits | Verdict |
|---|---|---|---|
| Coincidences explain much of the relist signal | Dense markets: E+ at or below L+ in every class; over half of relist labels have no prior picture | Thin markets show an excess | Supported for dense markets |
| Relist useful in low-density or rare-variant markets | q1–q3 ratios above 1; sold above expired in some segments | Also above 1 for expiries; small n; no seller | Weakly supported, not identified |
| Removing cancellations can overstate sales | E2 adds 1 own false sale; the uncertain rows' weight is about 0.97 | — | Supported |
| Preserving uncertainty may be safer | E2u adds no own false sale; the bounds are explicit | The point barely differs with the engine's weight | Supported as a representation, not as a better point estimate |
| The unknown correction offsets relist removal | C1/C2 total +1.5 to +1.8 %, while E2/E2u alone give +11 % | — | Supported in aggregate |
| Large item changes under a small market change | about 10,800 items ±10 % in C2 | — | Supported |
| Gear and commodities need different treatment | Gear suffix coincidence ≈13 % (sold) against ≈70 % for non-gear; own false cancellations 1/23 gear against 5/19 commodity (S0) | Small own n | Supported |
| Actual A2-01 differs from exclusion | 8 items ±10 %; the totals differ | Both effects are small | Supported |
| The engine amplifies local changes through market-level calibration | about 7,100 items relabelled change 75,000–108,000 rows; 16,000–31,500 rows change without input change (§14.5) | Market-level refit only; the actual A2-01 repair stays small (343 rows above threshold) | Supported |

## 11. Activation

**No activation is authorized or proposed.** E5 is not proposed first: it corrects an inconsistency, but with a policy weight of 0, which is a statistical choice.

A production proposal needs all of these:

- a compatible baseline;
- the reproducible impact (§14);
- appropriate prospective evidence;
- separate flags per rule;
- safe persisted rollups: switching a flag back must never leave mixed-version rollups, so a rule change must redo every rollup day it touched, versioned;
- a verified backup and rollback procedure;
- guardrails and monitoring.

## 12. Tests

`tests/test_labelintegrity.py` has 17 tests:

- a missing prior picture is never an absence and never strict;
- candidate multiplicity;
- quantity changes (partials never move);
- identical auction ids across houses, for references and for sellers;
- seller identity on both sides;
- conservation and no negatives in every scenario, with lower ≤ point ≤ upper;
- the uncertain class;
- S0 against `kpis._UNITS`;
- the `label_of` rules;
- truth classes (expiry, cancellation, cancellation with sale);
- the 10D population: future imports, import collisions, ambiguous identity, immature and temporally uncertain posts;
- target B levels and bounds;
- `apply_rules` on a copy: targets chosen on the stored labels, two relist rules refused;
- the 7B runs are unchanged by the label runs.

Full suite: 971 tests. Ruff and mypy are clean.

## 13. Response to the review of 15-12-2026

**P0-69 — Relist evidence and placebo interpretation: Confirmed.**

- **Code evidence:**
  - v1 `relist_evidence` reported only stored-label groups, in three states.
  - `m_last` was 0, not NULL, when there was no prior picture, so the strict rule counted 154,682 labels without prior evidence as "absent before".
  - The seller check joined in-game rows by auction id only, without house or match status.
- **Reproduction:** §3.3.
- **Correction:**
  - `m_last` is NULL when there is no prior picture; `STATES` has six states; the strict rule needs `has_last` and `gap_ok`.
  - The conditioned and independent populations are reported separately, with multiplicity (end × last).
  - `seller_identity` uses region, house and auction on both sides, with match status and scan timing.
  - A compound-select precedence bug found in the new seller query is fixed and tested.
  - The limitations are stated, and no precision is claimed.
- **Tests:** missing prior picture, multiplicity, quantity changes, ids across houses, seller identity.
- **Residual:** there is no seller identity, so individual relists cannot be identified.

**P0-70 — Removing cancellation evidence is not proof of a sale: Confirmed.**

- **Code evidence:** E2 returned sold whenever the strict rule failed.
- **Correction:**
  - E2 is kept, as "restore the disappearance inference".
  - E2u (uncertain) is added, and the current rule stays as the comparator.
  - The class and the weight are separate; uncertain units carry a point estimate and bounds.
  - relist_zero is labelled a heuristic, and no_terminal is the lower bound.
  - Partials are fixed; every scenario conserves units with no negatives.
- **Tests:** conservation, bounds, the uncertain class, quantity changes.
- **Residual:** uncertain units use the engine's existing weight (about 0.97 here). A better treatment needs evidence.

**P0-71 — Production fidelity and the actual A2-01 repair: Confirmed.**

- **Correction:**
  - S1x is renamed the exclusion approximation.
  - `a201_actual` runs `lifecycle.repair` on its own copy (exact 28,818, estimated 933, unrecoverable 0) and is compared with S1x (§7).
  - S0 equals `kpis._UNITS` (0 of 54,135 rows differ).
  - The consumer inventory is in §2.
  - §14 keeps three things apart: the historical stored results (S0 against stored), the rebuilt-rollup baseline (S0 against S0r), and the runs (each against S0r).
- **Tests:** S0 fidelity, `apply_rules`.
- **Residual:** the actual repair does not re-check other auctions' relist signals.

**P0-72 — Preserve the validation guarantees: Confirmed.**

- **Code evidence:** v1 rebuilt the truth from the whole backup and ignored the 10D population.
- **Correction:**
  - Every linked post carries its 10D state.
  - The clean population (177) uses the truth at the 10D vintage; the retrospective population (204) is reported separately.
  - Expiries, cancellations, unresolved and ambiguous posts are kept apart.
  - Link uniqueness is judged over every post.
  - Every denominator is explicit, and changed cases have evidence records.
- **Tests:** future import, collision, ambiguous identity, immature, temporally uncertain, known cancellation.
- **Residual:** a small selected sample, with heuristic links.

**P0-73 — Target B eligibility and timing: Confirmed.**

- **Correction:**
  - `target_b_level` places each observation at levels 1–5.
  - Unconditional evidence bounds are kept apart from conditional lag sensitivity.
  - A cancellation mailed after h is not read as having happened after h.
  - The maturity margin is stated as an assumption.
  - Forecast eligibility is 0, and the requirements for 10G are written down.
- **Tests:** levels and bounds.
- **Residual:** the sale time is not observed, so the 2 h rate stays wide (29–54 %).

**§8 — Full correction impact.** Done as 10E.2 inside this PR (§14), through the PR 7B engine with label flags. No second engine was built.

## 14. 10E.2 — Correction impact through the statistics engine

**How it was run.** The PR 7B engine (`correctionimpact`) gained versioned label flags (`labelintegrity.LABEL_FLAGS`); no second engine was written. Each run is one isolated copy of backup 20261213-130333:

- the same inputs, effective settings and code hash for every run (the engine refuses a run file bound to anything else);
- the label rule is applied to the stored labels of the engine window plus 2 days (30 days), then the rollups are rebuilt and the unchanged engine recomputes the statistics and the export projection;
- runs: S0 (stored rollups), S0r (rebuilt rollups: the baseline of every comparison), S1 (actual A2-01 repair), LS (strict relist, else sold), LU (strict relist, else uncertain), LZ (unknown weight 0 with a relist candidate), LN (unknowns add no terminal sale), C1 / C2 cumulative and their leave-one-out runs;
- about 11 minutes per run; outputs `impact-10e.json` (results hash `82973fde…`).

The figures are counts of rows of the 7B comparison: 109,334 rows (54,667 market rows, which make the export projection, plus their region rows); 97,486 gear and 11,848 non-gear.

### 14.1 Acceptance: three baselines kept apart

| Comparison | Result | Meaning |
|---|---|---|
| S0 (current code, stored rollups) against the stored statistics | not identical: 108,942 rows beyond rounding; demand percentiles differ by a constant 25 % or 33 % | the stored results were made by older code; they are a historical reference only (as in 10A v3) |
| S0 against S0r (rollups rebuilt) | 2,556 rows change, 17 export rows above threshold | rebuilding the rollups alone moves little |
| Day status in the engine window | 14 complete, 16 unknown | see the residual limit below |

Every run is compared with S0r, so the rule is the only difference. **Residual limit:** 7B rebuilds all rollups from the surviving auctions, including the 16 days whose completeness is unknown. That is acceptable for a like-for-like comparison on a throwaway copy, but a production rule must redo only complete days and keep the stored sums of the others (`kpis.redo_reopened_days` already does this for A2-01).

### 14.2 What each run changes (against S0r)

| Run | Items touched (rows relabelled) | Statistics rows changed | Export rows changed | Export above threshold | Decision-field flips | Rows changed only by the refit | Sold units positive → 0 | Own sale mails: accuracy (missed sales) |
|---|---|---:|---:|---:|---:|---:|---:|---|
| S0r | — | — | — | — | — | — | — | 77.1 % (11) |
| S1 actual A2-01 | 1,124 (29,751) | 46,914 | 3,342 | 343 | 59 | 43,068 | 0 | 77.1 % (11) |
| LS strict relist, else sold | 7,103 (3.01 M) | 75,583 | 54,154 | 34,380 | 22,800 | 31,505 | 0 | 93.8 % (3) |
| LU strict relist, else uncertain | 7,103 (3.01 M) | 75,583 | 54,153 | 34,303 | 22,785 | 31,530 | 0 | 92.5 % (3) |
| LZ unknown weight 0 with a candidate | 7,461 (4.12 M) | 91,244 | 54,249 | 50,375 | 9,003 | 16,975 | 6 | 77.1 % (11) |
| LN unknowns add no terminal sale | 7,726 (6.43 M) | 107,856 | 54,404 | 52,704 | 16,476 | 1,371 | 3,796 | 77.1 % (11) |
| C1 = A2-01 + LS + LZ | — | 92,611 | 54,256 | 45,493 | 8,256 | 15,758 | 6 | 93.8 % (3) |
| C1 without A2-01 | — | 92,611 | 54,250 | 45,233 | 7,178 | 15,759 | 6 | 93.8 % (3) |
| C1 without relist | — | 91,244 | 54,249 | 50,431 | 8,998 | 16,977 | 6 | 77.1 % (11) |
| C1 without unknown | — | 75,597 | 54,162 | 34,278 | 22,521 | 31,508 | 0 | 93.8 % (3) |
| C2 = A2-01 + LU + LZ | — | 92,611 | 54,253 | 45,395 | 7,615 | 15,758 | 6 | 92.5 % (3) |
| C2 without A2-01 | — | 92,611 | 54,247 | 44,984 | 5,514 | 15,762 | 6 | 92.5 % (3) |
| C2 without unknown | — | 75,597 | 54,161 | 34,219 | 22,524 | 31,533 | 0 | 92.5 % (3) |

- No run moves any item from zero to positive demand.
- The S1 run reproduces report 21 exactly: 343 export rows above threshold (326 direct, 17 indirect; 327 non-gear, 16 gear).
- "Own sale mails" is the 7B label score against your 54 sale mails. It only says that the strict rule stops labelling 8 of your sales as cancellations; it is not a precision measure for the market.

### 14.3 Key fields (median relative change among rows that change)

| Run | sold units / daily demand (rows) | P25 / P50 / P75 / P90 | prob 2 h / 8 h / 24 h | recommended price (rows) | cancel share (rows) |
|---|---|---|---|---|---|
| S1 | 0.4 % (2,198) | 1.0 / 0.9 / 1.2 / 1.3 % | ≈0.01 % | 3.6 % (98) | 1.3 % (2,238) |
| LS | 8.4 % (42,186) | 1.8 / 2.4 / 3.3 / 5.1 % | 14.1 / 11.7 / 10.7 % | 0.9 % (17,280) | 76 % (42,186) |
| LU | 8.3 % (42,186) | 1.8 / 2.4 / 3.3 / 5.0 % | 14.1 / 11.7 / 10.7 % | 0.9 % (17,248) | 72 % (42,116) |
| LZ | 6.7 % (73,456) | 2.5 / 3.9 / 6.2 / 10.0 % | 21.1 / 15.9 / 14.2 % | 2.8 % (24,083) | — |
| LN | 34.3 % (106,458) | 3.2 / 7.0 / 14.3 / 24.9 % | 27.8 / 20.5 / 18.1 % | 9.9 % (27,935) | — |
| C1 | 5.2 % (76,078) | 1.8 / 3.2 / 5.3 / 8.7 % | 5.5 / 4.7 / 4.3 % | 1.4 % (20,577) | 76 % (42,210) |
| C2 | 5.2 % (76,080) | 1.9 / 3.2 / 5.3 / 8.7 % | 5.2 / 4.5 / 4.1 % | 1.4 % (20,580) | 72 % (42,140) |

Daily demand is `velocity_per_hour` × 24, so it moves exactly like sold units. The recommended duration (`rec_listing`) changes on 1,300–2,600 rows per run.

### 14.4 Gear, commodities and liquidity

- Gear rows are most of the rows above threshold in every label run (for example LS 30,741 gear against 3,639 non-gear). The shares above threshold are similar (LS 31.5 % of gear rows, 30.7 % of non-gear rows), because gear has many variant rows per item.
- Liquidity (market rows above threshold): LS 56–66 % in every quartile; C1 94 % in low-frequency and q1 markets against 73 % in q4; LN 95–98 % everywhere. The thin markets move most under the cumulative candidates.
- Direct against indirect market rows: almost every market row belongs to an item the rules touch (LS 53,144 direct, 1,523 indirect). The indirect rows that still cross the threshold (LS 607, C1 161) do so only through market-level figures.

### 14.5 The engine's incidental refit (hypothesis "the engine amplifies local changes")

- The unchanged engine refits market-level figures (the own-results offset and the calibration) on every copy. `own_offset` moves on about 45,400 rows in every label run (median 34 % in LS, 46 % in LZ, 71 % in LN).
- Rows whose inputs did not change but whose statistics did: 31,505 in LS, 16,975 in LZ, 15,758 in C1. Of these, only 3 in C1 change through calibration or probability alone; the rest move through other market-level inputs.
- **Verdict: supported.** Relabelling about 7,100 items changes about 75,000–108,000 statistics rows. A rule cannot be judged by the rows it relabels; its impact must be read through the engine.

### 14.6 Answers to questions 7 and 8

**7. Effect on statistics and export.**

- The actual A2-01 repair is small: 343 export rows above threshold and 59 decision-field flips.
- Every label rule is large, because it acts on millions of relabelled rows in 30 days. Between 31 % and 48 % of all rows cross an export threshold, and decision fields flip on 5,500–22,800 rows.
- LN is the largest: it removes 34 % of sold units at the median, and 3,796 rows lose all sales.
- The cumulative candidates offset each other in aggregate (C1 +1.8 % total demand, §6), but not per item: 45,000 rows still cross a threshold.

**8. Which decisions are robust?**

- Robust: the A2-01 repair (only 343 rows), and zero-to-positive demand (never in any run).
- Recommended prices are fairly robust: median change 0.9–2.8 % for the relist and unknown-candidate rules, 9.9 % under LN.
- Displayed chances are not robust: they move 10–28 % at the median under every single rule, and about 4–6 % under C1 or C2, where the rules offset each other.
- Durations and decision fields are not robust under any label rule.
- Leave-one-out: removing the unknown part of C1 or C2 increases the decision flips from about 8,000 to about 22,500. The two corrections offset each other, so neither should be judged alone.
- Not computed: the per-item intersection of rows unchanged across all runs. It would need every run in memory at once, which the 16 GB machine cannot hold.

**Not evaluated** (7B policy): predictive accuracy and economic improvement. No recorded forecast exists, and a changed exported field is not a changed decision.

### 14.7 Reproducibility

- The 14 engine runs were made from code frozen at commit 4336db9 (a `diff -r` check found it identical), and then stayed unchanged.
- The first `impact` command ran out of memory because it loaded all 14 result files (428 MB each) at once. The report was then made by the same computations loading one run at a time. That streaming version is now the code of `impact_report`, so the package hash of the runs is unchanged.
- The report was run twice, with the same results hash.
