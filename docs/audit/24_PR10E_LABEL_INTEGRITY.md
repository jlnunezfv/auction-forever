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
7. **How do the candidate rules affect statistics and export projections?** Strongly for every label rule (62.6–96.4 % of market rows above an export threshold), and little for the actual A2-01 repair (0.63 %) (§14.8).
8. **Which decisions are robust?** See §14.7–§14.8.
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
| The engine amplifies local changes through market-level figures | about 7,100 items relabelled change 75,000–108,000 statistics rows; 15,758–31,505 rows change without own-input change (§14.5) | The calibration is not separated from other market-level inputs; the actual A2-01 repair stays small (343 entries above threshold) | Supported descriptively |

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

- the same inputs, effective settings and code identity for every run of a set (the engine refuses a run file bound to anything else);
- the label rule is applied to the stored labels of the engine window plus 2 days (30 days), then the rollups are added up again and the unchanged engine recomputes the statistics and the export projection;
- full-rebuild runs (made by commit 4336db9): S0 (stored rollups), S0r (all rollups rebuilt: the baseline of every comparison), S1 (actual A2-01 repair), LS (strict relist, else sold), LU (strict relist, else uncertain), LZ (unknown weight 0 with a relist candidate), LN (unknowns add no terminal sale), C1 / C2 cumulative and their leave-one-out runs;
- retention-safe runs (made by commit d2ee6ba, §14.6): R0, RLS, RLZ, RC2;
- about 7–12 minutes per run. The report is `labelimpact.impact_report` (§14.9).

**Denominators.** Every count below names its population:

- 109,334 statistics rows: 54,667 market rows plus 54,667 region rows; region rows are never exported;
- 54,436 projected export entries in S0r: the market rows whose Data.lua entry the export would write (231 market rows have no entry). This is a projection of `broker_export.FIELDS`, never the historical Data.lua file;
- gear and commodity: 48,743 and 5,924 market rows;
- a "median change" is over the rows where that field changed; its n is given.

**Terms.**

- An exported chance is an input the addon would read. It is not a forecast shown to the player.
- A changed decision field (when, duration, reason) is a changed export input. It is not a changed player decision, which also depends on the live auction house.

### 14.1 Acceptance and code identity (review P0-71b)

| Comparison | Result | Meaning |
|---|---|---|
| S0 (current code, stored rollups) against the stored statistics | not identical: 108,942 rows beyond rounding; demand percentiles differ by a constant 25 % or 33 % | the stored results were made by older code; they are a historical reference only (as in 10A v3) |
| S0 against S0r (all rollups rebuilt) | 2,556 statistics rows change; 17 export entries above threshold | rebuilding the rollups alone moves little |
| R0 (complete days rebuilt, §14.6) against S0r | identical (0 rows) | see §14.6 |
| Day status in the engine window | 14 complete, 16 unknown | the stored rollups cover 15 of those days |

**Engine identity apart from report identity.** The scenario files record the hash of the whole package that made them, and that record is never rewritten. The report is made by newer code, so it reads a run set only after two checks (`labelimpact.run_set_identity`):

1. **Provenance.** The tree named as the engine hashes to the code hash every run of the set records. `git archive 4336db9` gives `b633a91d…`, the hash of the 14 full-rebuild runs. Commit d2ee6ba gives `33a8fb14…`, the hash of the 4 retention-safe runs.
2. **Execution compatibility** (`codeidentity.require_compatible`):
   - Each module is split into top-level definitions, hashed from the syntax tree.
   - The execution closure is every definition reachable from the scenario roots (`correctionimpact.run_scenario`, `load_scenario`, `content_sha256`, plus `labelintegrity.run_retention_scenario` for the retention set), together with every import-time statement of a reached module. The 7B closure holds 1,545 definitions; the retention closure holds 1,768.
   - Every definition in the closure must be identical in both trees, and so must every non-Python file of the package.
   - Changes outside the closure are listed:
     - full-rebuild set: `labelintegrity.impact_report` and `labelintegrity.main` changed; 61 definitions added in new modules;
     - both sets: two new inert constants, `RETENTION_RUNS` and `RETENTION_PAIRS`. They are new names that no engine definition uses, and their values make no call.
   - A change to scenario generation is refused. Tests change a reached function, `LABEL_RUNS`, the content hash, an import-time statement and a migration file.
   - Limit: the resolution is static. `getattr` and `globals()` lookups are not followed.

### 14.2 What each run changes (against S0r)

Shares are of the 54,667 market rows. The share of the 54,436 export entries is within 0.4 points of it in every run.

| Run | Items touched (rows relabelled) | Statistics rows changed (of 109,334) | Export entries above threshold | Share of market rows | Export entries removed | Decision-field changes | Rows changed with no own-input change | Sold units positive → 0 |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| S1 actual A2-01 | 1,124 (29,751) | 46,914 | 343 | 0.63 % | 0 | 59 | 43,068 | 0 |
| LS strict relist, else sold | 7,103 (3.01 M) | 75,583 | 34,380 | 62.9 % | 0 | 22,800 | 31,505 | 0 |
| LU strict relist, else uncertain | 7,103 (3.01 M) | 75,583 | 34,303 | 62.7 % | 0 | 22,785 | 31,530 | 0 |
| LZ unknown weight 0 with a candidate | 7,461 (4.12 M) | 91,244 | 50,375 | 92.1 % | 3 | 9,003 | 16,975 | 6 |
| LN unknowns add no terminal sale | 7,726 (6.43 M) | 107,856 | 52,704 | 96.4 % | 1,898 | 16,476 | 1,371 | 3,796 |
| C1 = A2-01 + LS + LZ | — | 92,611 | 45,493 | 83.2 % | 3 | 8,256 | 15,758 | 6 |
| C1 without A2-01 | — | 92,611 | 45,233 | 82.7 % | 3 | 7,178 | 15,759 | 6 |
| C1 without relist | — | 91,244 | 50,431 | 92.3 % | 3 | 8,998 | 16,977 | 6 |
| C1 without unknown | — | 75,597 | 34,278 | 62.7 % | 0 | 22,521 | 31,508 | 0 |
| C2 = A2-01 + LU + LZ | — | 92,611 | 45,395 | 83.0 % | 3 | 7,615 | 15,758 | 6 |
| C2 without A2-01 | — | 92,611 | 44,984 | 82.3 % | 3 | 5,514 | 15,762 | 6 |
| C2 without unknown | — | 75,597 | 34,219 | 62.6 % | 0 | 22,524 | 31,533 | 0 |

No run adds an export entry, and no run moves any item from zero to positive demand.

S1 reproduces report 21 exactly: 343 export entries above threshold (326 direct, 17 indirect; 327 commodity, 16 gear).

**Own sale-mail recognition** (`labelimpact.sale_mail_recognition`).

- Every scored own auction has a sale mail. The score counts how many mailed sales the labels recognise as sold.
- It is not a classifier accuracy or precision: no confirmed expiry or cancellation is scored (0 non-sales).

| Run | Mailed sales scored | Labelled sold | Labelled not sold | Unknown | Decided (coverage) | Recognised among decided |
|---|---:|---:|---:|---:|---|---:|
| S0r, S1, LZ, LN, C1 without relist | 54 | 37 | 11 | 6 | 48 (88.9 %) | 77.1 % |
| LS, C1, C1 without A2-01, C1 without unknown | 54 | 45 | 3 | 6 | 48 (88.9 %) | 93.8 % |
| LU, C2 and its leave-one-out runs | 54 | 37 | 3 | 14 | 40 (74.1 %) | 92.5 % |

Under LU, 8 mailed sales become uncertain rather than sold. Their uncertain units still count in demand, with the engine's unknown weight.

### 14.3 Key fields (median change among rows where the field changed)

| Run | Sold units / daily demand: relative (n) | P25 / P50 / P75 / P90 relative | Probability 2 h / 8 h / 24 h: absolute points (n at 8 h) | Same, relative | Recommended price relative (n) |
|---|---|---|---|---|---|
| S1 | 0.4 % (2,198) | 1.0 / 0.9 / 1.2 / 1.3 % | 0.003 / 0.004 / 0.005 (13,795) | ≈0.01 % | 3.6 % (98) |
| LS | 8.4 % (42,186) | 1.8 / 2.4 / 3.3 / 5.1 % | 3.0 / 4.0 / 4.2 (13,220) | 14.1 / 11.7 / 10.7 % | 0.9 % (17,280) |
| LU | 8.3 % (42,186) | 1.8 / 2.4 / 3.3 / 5.0 % | 3.0 / 4.0 / 4.2 (13,222) | 14.1 / 11.7 / 10.7 % | 0.9 % (17,248) |
| LZ | 6.7 % (73,456) | 2.5 / 3.9 / 6.2 / 10.0 % | 4.3 / 5.5 / 5.6 (13,291) | 21.1 / 15.9 / 14.2 % | 2.8 % (24,083) |
| LN | 34.3 % (106,458) | 3.2 / 7.0 / 14.3 / 24.9 % | 6.1 / 7.6 / 7.6 (11,132) | 27.8 / 20.5 / 18.1 % | 9.9 % (27,935) |
| C1 | 5.2 % (76,078) | 1.8 / 3.2 / 5.3 / 8.7 % | 1.2 / 1.6 / 1.6 (13,245) | 5.5 / 4.7 / 4.3 % | 1.4 % (20,577) |
| C2 | 5.2 % (76,080) | 1.9 / 3.2 / 5.3 / 8.7 % | 1.2 / 1.5 / 1.5 (13,256) | 5.2 / 4.5 / 4.1 % | 1.4 % (20,580) |

- Daily demand is `velocity_per_hour` × 24, so it moves exactly like sold units.
- The absolute probability changes are a few points at the median. The relative changes look larger because many chances are small.
- The cancellation share changes on about 42,000 rows under LS and LU (median 76 % and 72 %): relist cancellations collapse.
- The recommended duration changes on 1,300–2,600 rows per run.

### 14.4 Gear, commodities and liquidity

- **Gear against commodities.** Gear is most of the rows above threshold in every label run (for example LS: 30,741 gear, 3,639 commodity). The shares above threshold are similar: under LS, 63.1 % of the 48,743 gear market rows and 61.4 % of the 5,924 commodity market rows. Gear dominates the counts because it has many variant rows per item.
- **Liquidity** (market rows above threshold):
  - LS: 56–66 % in every quartile;
  - C1: 94 % in low-frequency and q1 markets, against 73 % in q4;
  - LN: 95–98 % everywhere.

  The thin markets move most under the cumulative candidates.
- **Direct against indirect.** Almost every market row belongs to an item the rules touch (LS: 53,144 direct, 1,523 indirect). The indirect rows that still cross the threshold (LS 607, C1 161) do so only through market-level figures.

### 14.5 Rows that move with no change in their own inputs

- Some rows change although their own labels, demand and percentiles did not: 31,505 in LS, 16,975 in LZ and 15,758 in C1. They move through market-level figures that the unchanged engine recomputes on every copy.
- `own_offset` alone moves on about 45,400 rows in every label run (median 34 % in LS, 46 % in LZ, 71 % in LN).
- This report does not separate the calibration from the other market-level inputs. Only 3 rows in C1 change through calibration or probability columns alone; the rest change several groups at once.
- **Verdict on "market-level offsets amplify local label changes": supported in its descriptive form.** Relabelling about 7,100 items changes 75,000–108,000 statistics rows. A specific attribution to calibration is not established.

### 14.6 Retention-safe sensitivity (review P0-74)

- **What the runs do** (`labelintegrity.run_retention_scenario`): the same corrections, then `kpis.redo_rollup_days` on the days of established completeness only. The stored sums of every other day are kept.
- **Days.** Of the 15 stored rollup days, 14 are complete and 1 is unknown. The unknown day is the day of the oldest surviving end. Unknown completeness means the stored sums cannot be checked; it does not mean rows were deleted.
- **Baseline.** R0 equals S0r on all 109,334 rows. On this backup, rebuilding the one unknown day from the surviving rows changes no statistic, so the full rebuild gives the same baseline as the retention-safe one.

| Retention-safe run | Export entries above threshold (against R0) | Share of market rows | Above threshold in both rebuilds | Full rebuild only | Retention-safe only | Jaccard | Decision-field changes | Probability 8 h: points (n) |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| RLS (against LS) | 34,179 | 62.5 % | 34,178 | 202 | 1 | 0.994 | 22,445 | 3.9 (13,227) |
| RLZ (against LZ) | 50,349 | 92.1 % | 50,348 | 27 | 1 | 0.999 | 8,873 | 5.4 (13,293) |
| RC2 (against C2) | 45,241 | 82.8 % | 45,232 | 163 | 9 | 0.996 | 6,568 | 1.4 (13,269) |

- **Verdict: the large downstream effects survive the retention-safe comparison.** In each pair at least 99.4 % of the rows above threshold are the same.
- The small differences come from the corrected labels on the one unknown day. The full rebuild adds them into that day's sums; the retention-safe run keeps the day's stored sums.

### 14.7 Cross-scenario robustness (review P1-76)

**Method** (`labelimpact.Robustness`).

- One run at a time is compared with S0r, keeping a compact state for each of the 54,667 market rows.
- There are three dimensions, each judged with the 7B analytical thresholds:
  - **price:** an exported price moved by 1 % or more;
  - **chance:** an exported chance moved by 5 points or more;
  - **recommendation:** a decision field changed (when, duration, reason).
- The direction comes from the representative field: `rec` for price, `c8` for chance.

**Classes, across the 12 tested runs:**

| Class | Meaning |
|---|---|
| stable | never above threshold |
| relist only | changed only in a relist run (LS, LU) |
| unknown only | changed only in an unknown run (LZ, LN) |
| both | changed in both kinds of run |
| cumulative / A2-01 only | changed only in S1 or a cumulative run |
| value appears or disappears | the price or chance exists under one assumption and not under another |
| missing entry | the export entry is absent in the baseline or in a run |
| offsetting (flag) | in LS and LZ (or LU and LZ), both components cross the threshold in opposite directions, while their cumulative run (C1 or C2) does not cross it |

This is descriptive robustness across the tested assumptions. It is not a proof that any value is right. LN is the extreme lower bound, so the table also shows the classes without it.

**Market rows by class.** The columns are stable / relist only / unknown only / both / cumulative or A2-01 only / appears or disappears / missing entry, then offsetting.

| Dimension | All 12 runs | Without LN |
|---|---|---|
| Price | 3,713 / 1,101 / 19,536 / 15,313 / 59 / 12,816 / 2,129; offsetting 1,266 | 12,996 / 4,998 / 10,992 / 13,036 / 650 / 11,761 / 234; offsetting 1,358 |
| Chance | 5,054 / 333 / 33,237 / 930 / 168 / 12,816 / 2,129; offsetting 180 | 10,753 / 498 / 30,098 / 826 / 497 / 11,761 / 234; offsetting 186 |
| Recommendation | 20,046 / 16,546 / 9,577 / 6,213 / 156 / 0 / 2,129; offsetting 1,072 | 25,003 / 20,210 / 6,396 / 2,604 / 220 / 0 / 234; offsetting 1,076 |
| Stable in all three | 441 | 2,047 |
| Price stable while chance is not | 3,100 | 10,143 |

**Stable shares by segment** (without LN, share of the segment's market rows):

| Segment | n | Price | Chance | Recommendation |
|---|---:|---:|---:|---:|
| Commodity | 5,924 | 24.1 % | 39.1 % | 54.0 % |
| Gear | 48,743 | 23.7 % | 17.3 % | 44.7 % |
| Liquidity: low frequency | 3,677 | 24.5 % | 7.6 % | 99.7 % |
| Liquidity: q1 | 12,690 | 26.8 % | 7.1 % | 53.3 % |
| Liquidity: q2 | 12,689 | 27.1 % | 11.1 % | 29.1 % |
| Liquidity: q3 | 12,690 | 24.2 % | 24.1 % | 34.5 % |
| Liquidity: q4 | 12,690 | 17.2 % | 40.2 % | 51.3 % |
| Model family: market + own | 3,195 | 18.7 % | 37.3 % | 53.6 % |
| Model family: model | 13,175 | 4.0 % | 3.6 % | 13.5 % |
| Model family: variant + own | 25,348 | 31.6 % | 25.2 % | 45.3 % |
| Model family: none | 12,949 | 29.9 % | 20.8 % | 77.4 % |

**What it shows:**

- **Stable price recommendations: a minority, but real.** Without LN, 12,996 market rows (23.8 %) keep every exported price within 1 % under every tested assumption, and 2,047 (3.7 %) are stable in all three dimensions. With LN, only 3,713 and 441 remain.
- **Chances are moved by the unknown treatment, durations by relist.**
  - 30,098 rows (without LN) change their chance only under an unknown rule, and only 498 only under a relist rule.
  - For recommendation fields it is the other way round: 20,210 relist only against 6,396 unknown only.
- **Opposing effects explain only a small part of the apparent stability.** Offsetting rows number 1,358 for price, 186 for chance and 1,076 for recommendation (without LN). Most rows that look stable in C1 or C2 are stable in every component too.
- **Values that appear or disappear: 11,761 rows (without LN).** The price and the chance appear or disappear together. The model family "model" holds 8,735 of them: whether the engine produces a recommendation at all depends on the label assumption.
- **Liquidity and model family matter.**
  - Chances are most stable in the deepest markets (q4: 40.2 %) and least stable in thin ones (7–11 %).
  - Recommendation fields are stable in low-frequency markets (99.7 %): the engine rarely gives them a recommendation that could change.
  - The "model" family is the least stable in every dimension.

### 14.8 Answers to questions 7 and 8, and the working hypotheses

**7. Effect on statistics and export.**

- The actual A2-01 repair is small: 343 export entries above threshold (0.63 % of market rows) and 59 decision-field changes.
- Every label rule is large, because it acts on millions of relabelled rows in 30 days. Between 62.6 % and 96.4 % of market rows cross an export threshold, and decision fields change on 5,500–22,800 rows.
- LN is the largest. It removes 34 % of sold units at the median, 3,796 statistics rows lose all sales, and 1,898 export entries disappear.
- The cumulative candidates offset each other in aggregate (C1 +1.8 % total demand, §6), but not per row: 45,000 entries still cross a threshold.

**8. Which decisions are robust?** See §14.7. Robust across the tested assumptions:

- the A2-01 repair;
- zero-to-positive demand (never seen);
- a minority of recommended prices: 23.8 % of market rows without LN, 6.8 % with LN.

Chances are mostly moved by the unknown treatment and durations by relist, so neither is robust. Every statement is across the tested assumptions only.

**Working hypotheses of the final review:**

| Hypothesis | Finding | Verdict |
|---|---|---|
| Some large downstream effects survive the retention-safe comparison | At least 99.4 % of the rows above threshold are the same with complete days only (§14.6) | Supported |
| A subset of items has genuinely stable price recommendations | 12,996 market rows (23.8 %) keep every exported price within 1 % across all tested runs but LN; 3,713 with LN (§14.7) | Supported for a minority |
| Apparent stability of other items comes from opposing label effects | Offsetting rows: 1,358 price, 186 chance, 1,076 recommendation; most rows stable in C1/C2 are stable in every component (§14.7) | Weakly supported: a small share |
| Preserving uncertainty improves representation more than the current point estimate | LU and LS give almost the same statistics (the engine weighs uncertain units at about 0.97). LU keeps 8 mailed sales undecided instead of calling them sold: honest bounds, not a better point estimate | Partially supported: a representation gain, not a point-estimate gain |
| Changes in market-level offsets amplify local label changes | 15,758–31,505 rows move with no own-input change; calibration not separated (§14.5) | Supported descriptively; attribution to calibration not established |
| The label effects differ by liquidity and model family | Chance stability 7–11 % in thin quartiles against 40 % in q4; the "model" family is least stable in every dimension (§14.4, §14.7) | Supported |

**Not evaluated** (7B policy): predictive accuracy and economic improvement. No recorded forecast exists.

### 14.9 Reproducibility

- The 14 full-rebuild runs were made by `git archive 4336db9`; the 4 retention-safe runs by `git archive d2ee6ba`. Their files and content hashes are unchanged.
- The first all-at-once report ran out of memory. The report now loads one run at a time.
- The final report command, from a checkout of this PR:

```
python -m auction_forever.labelintegrity impact <backups> 20261213-130333 \
  --work <7B work folder> --settings <analysis.json> \
  --engine-code <git archive 4336db9>/downloader/auction_forever --engine-commit 4336db9 \
  --retention-work <retention work folder> \
  --retention-code <git archive d2ee6ba>/downloader/auction_forever --retention-commit d2ee6ba \
  --out impact-10e.json
```

- The report was run twice, from `git archive acfef86`, with the same results hash: `0b0f2b71…` (`impact-10e.json` in the PR 10E project folder).
- The later commits of this PR change only methodology text and documents. `codeidentity` confirms they are outside both execution closures.

## 15. Response to the final review of 15-12-2026

**P0-71b — Scenario code identity and reproducibility: Confirmed.**

- **Code evidence:** `correctionimpact.code_hash` is the hash of the whole package, and `load_scenario` requires it to be equal. The 4336db9 runs were therefore readable only by a byte-identical package. Report 24 v2 met this by running the new report from the frozen tree, which did not establish compatibility.
- **Correction:**
  - `codeidentity` splits the package into definitions and computes the execution closure from the scenario roots.
  - `labelimpact.run_set_identity` checks provenance (the engine tree hashes to the recorded code hash) and execution compatibility. It then reads the runs with the engine's own verified hash.
  - Report-only changes, and inert new constants, are listed; any change to scenario generation is refused.
  - Old manifests and hashes are untouched (§14.1, §14.9). No scenario was repeated.
- **Tests:** identical trees; report-only changes; refused changes (reached function, run table, content hash, import-time statement, migration file); comments and layout; retention roots; the real package's closure; inert constants.
- **Residual:** the resolution is static (no `getattr` or `globals()`). The roots must name every entry point.

**P0-74 — Historical completeness sensitivity: Confirmed.**

- **Correction:** retention-safe runs R0, RLS, RLZ and RC2, through `kpis.redo_rollup_days`, with the same inputs, settings and evidence vintage.
- **Result (§14.6):**
  - R0 equals S0r.
  - At least 99.4 % of the rows above threshold are the same as with the full rebuild.
  - The large effects survive.
- **Tests:** a day of unproven completeness keeps its stored sums while a complete day is added up again; the retention runs pair with their full-rebuild runs.
- **Residual:** on this backup only 1 stored day has unknown completeness, so the sensitivity is narrow. Unknown completeness is not evidence of deletion.

**P1-75 — Impact denominators and metric terminology: Confirmed.**

- **Correction:**
  - Every count names its population: 109,334 statistics rows, 54,667 market rows, 54,436 projected export entries, entries added and removed.
  - Shares are of market rows; the reviewer's percentages are reproduced.
  - Probability changes are given in absolute points and in relative terms, with the n of each median.
  - The L1 score is renamed sale-mail recognition (labelled sold, labelled not sold, unknown, decided coverage; 0 non-sales scored).
  - Exported chances and decision fields are described as export inputs.
- **Tests:** denominators, and sale-mail recognition.

**P1-76 — Cross-scenario robustness: Confirmed.**

- **Correction:** `labelimpact.Robustness`, streamed with one run in memory at a time. It gives:
  - stable, relist only, unknown only, both, cumulative or A2-01 only, value appears or disappears, missing entry, and an offsetting flag;
  - the price, chance and recommendation dimensions;
  - the market as a whole, commodity and gear, liquidity and model family;
  - every result with and without LN (§14.7).
- **Tests:** categories and offsets, missing entries, values that appear or disappear.
- **Residual:** descriptive across the tested assumptions only.

**Working hypotheses:** answered in §14.8, contrary findings included (offsetting explains little; preserving uncertainty is a representation gain, not a point-estimate gain).

**Merge and activation.** The PR merges after green CI, as authorized. Every production correction stays off: `reappear_fix` and no label flag reach the app. 10F starts on a separate branch, with this report as an explicitly versioned exploratory baseline (labelintegrity v2, labelimpact v3, results hash in §14.9).
