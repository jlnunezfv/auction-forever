# A3 — Independent audit of the evaluation machinery (experiments, backtests, calibration, holdout)

Repository: `/home/user/auction-forever` (app `downloader/auction_forever`, addon `addon/PriceBrokerForever`).
Mode: read-only. No repository file was changed. Throwaway scripts: `docs/audit/evidence/power.py`, `hash.py`, `hash2.py`, `peek.py`.
Context documents (Spanish, treated as data): `informe_tecnico` §7.4–7.6, 7.9, 9, 17, 20, 21; `Auditoria_Integral` §05. Their claims were checked against the code; where a claim is only text (no code reproduces it), this is stated.

Classification legend: **CD** Confirmed defect · **CMW** Confirmed methodological weakness · **PD** Potential defect · **UA** Unvalidated assumption · **TD** Technical debt · **IO** Improvement opportunity · **DI** Documentation inconsistency. Confidence = confidence that the finding is real as described (not that the impact is large). No finding below asserts that a result is wrong unless the code path proves it; where impact is a hypothesis it says so.

---

## 0. Executive summary

1. **The new-rules A/B (`rulesab.py` + `Data.lua abOld`) cannot deliver a valid confirmatory conclusion by 27-12-2026 and must be labelled a pilot.** Main reasons: (a) the metric "net per post" conditions on a post-treatment decision (the new gear rule refuses to post when Vendor/Disenchant is better, Wait rules refuse to post) and nothing is logged for non-posted opportunities (A3-01); (b) the documented decision rule ("2 margins, holding for the whole test, ≥ 30 posts per arm") is not implemented: no margin is computed for `abr`, the rows are overwritten each run, so "for the whole test" cannot be checked (A3-02); (c) the arm is never logged at post time; it is re-derived later from a hash, so any settings change or reset silently re-labels history (A3-03); (d) power: 60 % vs 70 % sell rate needs ≈ 355 independent posts per arm (≈ 400–640 with clustering), while 14 days will plausibly yield tens per arm-type cell; for net gold the minimum detectable effect at 100 posts/arm is of the order of 1–2× the mean net per post (A3-05); (e) own "sales seen through the API" enter the arm statistics as sold-only cases (A3-06).
2. **Selection on the outcome in the "own results" truth set** (`ownresults.cases`, lines 395–413): auctions not posted with Price Broker are added only when they *sold*; unsold ones are never added. These cases feed the calibration map (×5 weight), the market/item log-odds offsets, the fill-table offset, both A/B tests and the promise check. Confirmed defect, high confidence; size depends on how many non-PB own auctions exist.
3. **The T5 backtest "current settings" variant runs without the reserve floor** although `RESERVE_RULE=True` in production: `backtest.run` is called (analysis.py:703–707) before `reserve_price` is computed for the items (analysis.py:777), so `sell_floor(floor_k)` sees no reserve price. "no floor" and "current settings" are then effectively the same policy for most items. The docstring and §21 say the backtest uses "today's reserve floor"; in code it uses none (A3-14). Also the backtest replays the Python engine only, not the deployed Lua rules (wall, gear plan, Wait, craft floor) (A3-17).
4. **Calibration labels mishandle censoring**: `analysis.case_label` labels an auction that *expired* before the horizon as 0 (not sold) even when its listing (2 h / 8 h) ended before the horizon (8 h / 24 h). Own cases (`Case.outcome`) correctly treat that as censored. The two label sets used together in the same calibration fit are therefore defined differently (A3-20).
5. **"Out of sample" is overstated** in several places: the promise check uses a calibration map fitted *including* the very own auctions it scores (A3-27); the holdout lets own cases from the test period enter the training fit (A3-21) and reuses the same kept set to choose the method, decide the hazard model, report the score and grade items (A3-22); replays use today's P50, today's demand scaling (sale-check factor, miss rate) and the current set of active items (A3-18, A3-23).
6. Many headline validation numbers (fill table 254 posts / Brier 0.184 vs 0.237; gear 166,353 test auctions / +0.45 g on 110 posts; wall +3.5 %; matrisk "a third of shuffles…") exist only as text in `methodology.py`; no code in the repository reproduces them (A3-31, A3-38, A3-41).
7. A common evaluation framework is proposed in §4: opportunity-level logging, explicit simple baselines, point-in-time replay of the *deployed* policy, walk-forward with embargo, a frozen final holdout, shadow mode, pre-registered prospective experiments with cluster-robust intervals and guardrails.

---

## 1. Deep dive — new-rules A/B (`rulesab.py`, `Data.lua`)

### 1.1 Design as implemented

| Aspect | Implementation | Evidence |
|---|---|---|
| Unit of assignment | (item_id, suffix); gear variants randomised separately | `rulesab.py:arm:42-48` (`crc32(f"{item}:{suffix}:{began}")`) |
| Share / length | SHARE 0.50 old, DAYS 14 (both editable in Settings) | `rulesab.py:26-28`, `tuning.py:923-936` |
| Start | first statistics run with the test on; `start` row in `kpi_checks` | `rulesab.py:start:32-39`, `write:85-110` |
| Delivery to addon | `k["rules_arm"]` → `broker_export` field `abOld=1` only for "old" | `rulesab.py:91-92`, `broker_export.py:99-100,223-224` |
| Treatment in game | `newRules = not (entry and entry.abOld == 1)`; old arm skips GearPlan and WallPrice; everything else (app price, never-below-cheapest, floor + Wait, craft floor + Wait) applies to both arms | `Data.lua:Suggest:646-800` |
| What is logged per post | at, item, suffix, qty, unit price, duration, suggested, deposit, market, lowest, others, appPrice, sellWithin, priceMode, auctionID — **no arm, no rule that fired, no reason** | `Post.lua:Log:64-80` |
| Non-posted decisions | Vendor / Disenchant / Wait return `nil` price; **nothing is logged** | `Data.lua:629, 656-660, 760, 780`; `Post.lua:Log` only on confirm (`:96`) |
| Analysis population | `ownresults.cases(...)` (PB posts paired to mails + **API-seen own sales**), posted in [began, began+14 d) | `rulesab.py:rows:60-82`, `write:93-98` |
| Arm at analysis | recomputed by hash at read time from `c.posted_at` | `rulesab.py:69` |
| Metric | per (arm, type): (Σ sold qty×price×(1−cut) − Σ deposits of unsold) / posts; share sold | `rulesab.py:71-81` |
| Type | "gear" if suffix or item has `gear_rate` *now* | `rulesab.py:68,90` |
| Reading | `checks_guide.abr`: shows gap in net per post if both arms ≥ 30 posts; **no margin, no persistence rule** | `checks_guide.py:abr:747-764`; `gui/page_checks.py:_data_abr:425-436` |
| Storage | all `abr` rows deleted and rewritten each run (no history) | `rulesab.py:99-108` |

### 1.2 Interference with the older objective A/B

`backtest.ab_arm` (`backtest.py:251-257`) hashes `item:ISO-week`, 20 % arm B, re-drawn weekly, item-level (not suffix). The rules A/B hashes `item:suffix:began`. Empirically (scratch `hash.py`, 40,000 item ids, several start times and weeks) the two assignments are orthogonal: P(B | old) = P(B | new) = 0.200 ± 0.0004, φ ≈ 0.000. So the two tests form an **unplanned, unbalanced 2×2 factorial** (20/80 × 50/50), and each reading marginalises over the other factor. Contamination is limited because (i) arm B only changes the app's `rec` price, which in Smart mode is almost always overridden by "cheapest − 1c" in both rules arms, and (ii) the gear plan ignores `rec`. But the objective arm re-draws weekly (an item can switch objective inside the 14-day rules test), and the interaction (objective × rules) is neither estimated nor reported. See A3-07/A3-13.

CRC32 is affine over GF(2): consecutive item ids are assigned to the same arm only 25 % of the time (instead of 50 %), every block of 5,000 consecutive ids is exactly 50/50, and every last digit is exactly 50/50 (scratch `hash2.py`). This is systematic alternation rather than randomisation. It does not create bias by itself (it behaves like stratification over id order) but variance formulas that assume simple randomisation are not exact, and the assignment is fully predictable (A3-10).

### 1.3 Does "net per post" favour an arm that avoids posting?

Yes, mechanically. In the new arm, `Data.GearPlan` sets `plan.post=false` when vendor/disenchant ≥ expected AH gold (`Data.lua:629`) and `Suggest` returns no price (`:650-660`). Those opportunities (the gear with the lowest expected AH value, i.e. the posts most likely to lose their deposit) disappear from the new arm's denominator, while in the old arm the same kind of item is posted and counted. The vendor or disenchant proceeds are not recorded anywhere, so the new arm is not credited for them either. Net per post therefore compares two differently *selected* populations (post-treatment selection). The direction of the net bias is not identifiable: removing low-EV posts raises net per post for the new arm; ignoring the vendor/DE gold understates its total value. The quantity of interest — value per eligible opportunity (item in bag that the user looked at), including non-AH outcomes and the inventory left unsold — is not measurable with the current logging. (A3-01)

Additional issues: reposts of the same item are counted as independent posts (A3-04); posts made in Undercut/Flip mode or at a typed price are in the arm statistics although the rules could not apply (dilution, A3-08); for materials the arms differ only when the wall condition fires, so most material posts are identical across arms (A3-08).

### 1.4 Decision rule

Documented (§9.3, methodology section 24, `checks_guide["abr"]` text): "a gap of two margins or more, in favour of the same arm for the whole test, with ≥ 30 posts in each arm of the type". Implemented: `checks_guide.abr` prints only the signed gap of net per post when min(n_old, n_new) ≥ 30. No standard error is computed or shown (the guide text says "the margin shown is one standard error of the gap" — no margin is shown), and because the rows are deleted every run there is no stored path to verify "for the whole test". Even if implemented, the margin `sqrt(pA(1−pA)/nA + pB(1−pB)/nB)` (`checks_guide.ab_margin`) is a margin for a *share*, not for net gold, and treats posts as independent.

Simulation (scratch `peek.py`, null 60 % vs 60 %, 14 daily looks, 5 posts/arm/day): a "green when |z| ≥ 2 at any look" rule (what `checks_guide.ab` effectively does for the objective A/B) gives **28 % false positives**; a final look only gives 4.8 %; "final |z| ≥ 2 and same sign at every look" gives 2.4 % (conservative) but power for 60→70 % at 70 posts/arm is only 13 % (23 % for a single final look; 56 % vs 78 % at 350/arm).

### 1.5 Power (assumptions stated)

Sell rate, two-sided α = 0.05, power 0.80, independent posts:

- 60 % vs 70 %: **n ≈ 356 per arm** (pooled-variance formula; unpooled 353; arcsine 2((zα+zβ)/h)² ≈ 355). This matches the ≈ 355 of Auditoría Integral §05.
- With clustering (m posts per item, ICC ρ): design effect 1 + (m−1)ρ → 374 (m=2, ρ=0.05) … 498 (m=5, ρ=0.1) … 641 (m=5, ρ=0.2) per arm.
- Minimum detectable difference in sell rate around 65 %: 34 points at 30/arm, 24 at 60, 19 at 100, 15 at 150.

Net gold per post (gear; assumptions taken from the documented own gear history: 119 posts, 40 % sold, 31.9 g gross, 10.1 g deposits lost → mean gross per sale ≈ 0.67 g, mean deposit lost per unsold ≈ 0.14 g; sale value log-normal with CV 1.0–2.0; deposit CV 0.5): mean net/post ≈ 0.18 g, SD ≈ 0.58–0.92 g. MDE (80 % power) = 0.42–0.66 g at 30/arm (230–365 % of the mean), 0.23–0.36 g at 100/arm (126–200 %). Detecting a +20 % relative improvement needs ≈ 4,000–10,000 posts per arm.

Materials (assumption: post value log-normal with σ_log 0.8–1.6, 88 % sold): detecting the backtested +3.5 % gold effect needs ≈ 15,000–170,000 posts per arm; at 100 posts/arm the MDE is 43–143 % of the mean. A difference in *gold per post* for materials is dominated by which items and stack sizes happened to be posted; without a per-unit or per-item-normalised metric (e.g. log price ratio vs cheapest competitor) and stratification by item, the test has essentially no power for the effect the backtest predicts.

Expected sample: the documented own history is ~250–300 posts with results over several weeks (§20: 254 commodity posts with 8 h result; 119 gear posts; 138 mail results in 60 days on 5-12). Fourteen days will plausibly give tens of posts per arm×type cell, i.e. near the 30-post floor and an order of magnitude below the required size.

### 1.6 Verdict

**The new-rules A/B is a pilot.** It can check that the plumbing works (assignment delivered to the addon, posts paired, deposits recorded), estimate variance components and ICC for a proper sample-size calculation, and flag gross harm (guardrail). It cannot establish that the new rules earn more, for either type, by 27-12-2026. Any reading must be presented as descriptive with cluster-robust intervals and an explicit "underpowered" label.

---

## 2. Findings register

### A — New-rules A/B and objective A/B

**A3-01 · Net per post conditions on a post-treatment decision; non-posted opportunities are not recorded**
- Class: CMW · Confidence: high
- Where: `Data.lua:GearPlan:579-631` (`plan.post=false` at 629), `Data.lua:Suggest:650-660, 755-787` (Vendor/Disenchant/Wait return nil); `Post.lua:Log:64-80` (logs confirmed posts only); `rulesab.py:rows:60-82`.
- Evidence: the treatment changes whether a post happens; the metric's denominator is posts; vendor/DE/Wait outcomes and the value of items kept are never logged.
- Impact: arms are compared on differently selected populations; the gear rule (whose purpose is to post less) is evaluated on a metric it changes mechanically. Direction of total bias not identifiable.
- Fix: log every *opportunity* (item selected in Price Broker or present in the sell queue) with arm, decision (POST/WAIT/VENDOR/DE/SKIP), suggested price, EV, alt value, reason; record vendor/DE actions (merchant sale / disenchant events, or at least "followed advice" flags); primary metric = realised value per eligible opportunity over a fixed horizon (gross after cut − deposits lost + vendor/DE proceeds + end-of-horizon inventory valued with one rule), analysed by intention to treat.
- Test: unit test that a Vendor decision in the new arm produces an opportunity record; replay test that an arm that never posts cannot win.

**A3-02 · Documented decision rule not implemented; results not persisted**
- Class: CD (reporting) / DI · Confidence: high
- Where: `checks_guide.py:abr:747-764`; `gui/page_checks.py:_data_abr:425-436`; `rulesab.py:write:99-108`; text in `checks_guide.py:361-383`, `methodology.py` section 24, informe §9.3/§17.
- Evidence: no margin computed for `abr`; guide says "the margin shown is one standard error of the gap"; rows are DELETE+INSERT each run, so "holds for the whole test" cannot be evaluated.
- Impact: the user will read a raw gap; any decision taken from it is unprotected against noise.
- Fix: persist daily snapshots (append-only `kpi_checks_history`), pre-register one final analysis date, compute a cluster-robust (item) CI or a cluster bootstrap; show "underpowered" when CI width > the effect of interest.
- Test: test that two runs keep two snapshots; test that the verdict is "inconclusive" when CI includes 0.

**A3-03 · Arm not logged at post time; re-derived by hash from mutable settings**
- Class: PD · Confidence: medium-high (mechanism certain; frequency unknown)
- Where: `rulesab.py:arm:42-48, rows:69`; `Post.lua:Log:64-80`; `tuning.py:929-936` (`rules_ab_share`, `rules_ab_days` editable 0–1 / 1–90).
- Evidence: posts between `began` (first stats run) and the next `/reload` were priced with new rules for every item but are hashed into "old" half the time; items whose entry is missing in Data.lua get new rules in game but may be hashed "old"; changing SHARE or DAYS mid-test re-labels all past posts; losing the `start` row (stats DB rebuild/maintenance) changes `began` and therefore the whole randomisation.
- Impact: misclassification biases toward the null and can create spurious differences after a settings change.
- Fix: write `abArm` (and `abTestId`) into each postLog entry from `entry.abOld`; freeze SHARE/DAYS per test id; analyse by logged arm (as-treated) and by hashed arm (ITT) separately.
- Test: change SHARE between two runs and assert past arms unchanged.

**A3-04 · Posts treated as independent; reposts and same-item posts cluster**
- Class: CMW · Confidence: high
- Where: `rulesab.py:rows:71-81` (simple counts); `checks_guide.ab_margin`.
- Evidence: unit of randomisation is the item/variant but the unit of analysis is the post; reposts of an unsold stack, sequential stacks of the same commodity, and the gear step-down streak are correlated within item.
- Impact: standard errors too small; "30 posts" may be 5 items.
- Fix: analyse at item level (item-level means, or GEE/cluster-robust SE, or cluster bootstrap by item and by day); report number of distinct items per arm.
- Test: simulation with ICC > 0 verifying coverage of the interval.

**A3-05 · Test length and threshold give negligible power**
- Class: CMW · Confidence: high (computation); assumptions stated in §1.5
- Where: `rulesab.py:26-28`; `checks_guide.AB_MIN_B=30`.
- Evidence: §1.5: 356/arm for 60→70 %; MDE in net gold 1–3.6× the mean at 30–100 posts/arm; materials effect +3.5 % requires 10⁴–10⁵ posts.
- Impact: a null or positive reading on 27-12 is uninformative.
- Fix: label as pilot; use pilot variance to plan; switch materials to a per-unit, item-normalised metric (log(price/cheapest-competitor) and time-to-sell) and stratify by item; consider a within-item crossover (alternating rule by day with washout) for commodities, which removes between-item variance.
- Test: n/a (planning).

**A3-06 · Own "API-seen" auctions enter every own-results consumer as sold-only cases**
- Class: CD · Confidence: high (code); impact size medium-unknown
- Where: `ownresults.py:cases:395-413` (`WHERE r.outcome='sold'`); consumers: `ownresults.correct:509-583` (calibration obs ×5, offsets), `filltable.own_offset:230-256`, `rulesab.write:94-98`, `backtest.ab_rows:265-283`, `ownresults.promised_rows` via stamps.
- Evidence: own auctions not posted with Price Broker are added only when the mail says sold; expired/cancelled ones never are.
- Impact: upward bias in own sell rates → calibration map, own market/item offsets, fill-table offset (+0.09 documented), A/B sell rates and net per post, promise check.
- Fix: include all outcomes of those auctions (sold, expired, cancelled), or exclude the "api" source from estimation and use it only descriptively.
- Test: fixture with one API-seen expired own auction; assert it appears as a case with sold_after=None.

**A3-07 · Interference: unplanned factorial with the objective A/B and shared learning across arms**
- Class: CMW · Confidence: medium
- Where: `backtest.py:ab_arm:251-262`, `analysis.py:815-817`; shared estimators: `ownresults.correct` market offset, `filltable.own_offset`, `gearprice.fields:234-251` (own gear offset pooled over all variants), `checks.sale_check` (demand factor).
- Evidence: hashes orthogonal (φ≈0, §1.2) → 2×2 factorial analysed marginally; the objective arm re-draws weekly; outcomes of old-arm posts move the offsets that price new-arm items (and vice versa).
- Impact: small SUTVA violation; mostly dilution; interaction unestimated.
- Fix: make experiments mutually exclusive (one layer) or an explicit factorial with interaction reported; freeze learned offsets during a test or fit them per arm.
- Test: assert that during a test the offsets used for pricing do not change with in-test outcomes (or are arm-specific).

**A3-08 · Treatment contrast diluted; "old" arm is not "just under the cheapest"**
- Class: CMW · Confidence: high
- Where: `Data.lua:Suggest:646-800`; `rulesab.py:rows` (all own cases, all price modes).
- Evidence: wall applies only in Smart and only when `atWall`; gear plan only in Smart/App; floor-Wait and craft-floor apply in both arms; Undercut/Flip/typed prices and API-seen posts are counted in an arm.
- Impact: most posts are identical across arms → effect diluted, power lower than §1.5.
- Fix: record `rule_fired` per post; report ITT plus "complier" subset (posts where the arms would have differed — computable by evaluating both rules at post time in shadow).
- Test: shadow evaluation unit test: for each opportunity store both arms' suggested prices.

**A3-09 · Deposit and type attribution by fragile keys**
- Class: PD · Confidence: medium
- Where: `rulesab.py:_deposits:51-57` (key item, posted_at, unit_price), `:76` (missing → 0); `:68,90` (type from current `gear_rate`).
- Evidence: unsold posts without a matched deposit contribute 0 loss; "gear" defined by today's gear set.
- Impact: net per post biased upward where deposits are missing; type misclassification possible.
- Fix: carry deposit on the Case; freeze type at post time.
- Test: unsold case without deposit → flagged, not silently 0.

**A3-10 · CRC32 assignment is systematic, not random**
- Class: UA / IO · Confidence: high (measured)
- Where: `rulesab.py:47`, `backtest.py:257`.
- Evidence: scratch `hash2.py`: P(same arm for consecutive ids) = 0.253; per-100-id block SD 0.008 vs 0.05 binomial.
- Impact: unbiased in expectation unless id order correlates with outcome; classical SEs are not exact (likely conservative); predictable assignment.
- Fix: use a keyed cryptographic hash (e.g. SHA-256 of test id + item + suffix) and store the assignment table at test start.
- Test: chi-square/runs test on assignment.

**A3-11 · Continuous monitoring (peeking) without correction**
- Class: CMW · Confidence: high
- Where: `checks_guide.py:ab:715-744` (green at any run with z ≥ 2 and gold winner), `reconfigure.py` (proposes changes), `abr` re-shown every run.
- Evidence: simulated 28 % false positives for 14 looks (§1.4).
- Fix: fixed-horizon analysis or a sequential design (alpha spending / mSPRT / always-valid CIs).
- Test: simulation in CI that the verdict's false-positive rate under the null ≤ 5 %.

**A3-12 · Objective A/B "gold per hour" omits deposits although documented as net**
- Class: DI · Confidence: high
- Where: `backtest.py:ab_rows:265-283` (adds only `qty×price×(1−cut)`); guide `checks_guide.py:330-331` ("net gold after the cut / hours listed").
- Impact: arms that post more often and lose deposits are flattered.
- Fix: subtract deposits lost; or rename the metric.
- Test: unit test with an unsold post with deposit.

**A3-13 · Objective A/B design: weekly re-randomisation, near-null treatment, boundary misassignment**
- Class: CMW · Confidence: medium-high
- Where: `backtest.py:ab_arm:251-257`; `analysis.py:815-817`; informe §20 (engine price = cheapest − 1c for 99.6 % of items).
- Evidence: arm recomputed by ISO week of `posted_at`, while the price used was exported at the last stats run (possibly previous week); items switch arms weekly (carry-over: floor, unsold streaks); in Smart mode the addon overrides `rec` with the undercut almost always.
- Impact: very low power; misclassification at week boundaries.
- Fix: retire or redesign with fixed item-level assignment, logged arm, and a primary metric at opportunity level.
- Test: post on Monday 00:30 with Sunday's export → assert arm from log, not week hash.

### B — Backtest of the settings (T5, `backtest.py`)

**A3-14 · "Current settings" variant runs without the reserve floor**
- Class: CD · Confidence: high (call order); impact medium (affects every T5 reading and Reconfigure proposals)
- Where: `analysis.py:market_v2` — `backtest.run(..., house_k, ...)` at 703-707, before the per-item loop that sets `k["reserve_price"]` at 777-779; `kpis.py:_finals` (≈ 911-925) builds fresh dicts without `reserve_price`; `sellmodel.py:sell_floor:814-823` reads `k.get("reserve_price")`; `RESERVE_RULE=True`, `FLOOR_RULE=False` (`sellmodel.py:60-61`).
- Evidence: at backtest time `floor_k` has `floor_price` but no `reserve_price`; with default settings `sell_floor` returns None. "current settings" and "no floor" then coincide; "min price floor" adds the P25 floor that production does not use. The docstring (`backtest.py:28-30`) and informe §21 say the backtest uses today's reserve floor.
- Impact: T5 evaluates a policy that is not deployed; Reconfigure may propose floor changes based on it.
- Fix: run the backtest after the floor is computed — and, better, compute the floor point-in-time for each replayed moment.
- Test: assert `sell_floor(floor_k)` is not None for an item with a reserve price at backtest time; assert "current settings" ≠ "no floor" when reserve is binding.

**A3-15 · Look-ahead in the replay inputs**
- Class: CMW (partly documented) · Confidence: high
- Where: `backtest.py:run:226-234` (`model.p50`, `pcts.get(key)`, `house_k.get(key)` = current), `:169` (unsold cost uses current P50); demand scaled by current miss rate and sale-check factor (`analysis.py:631-663, 696`); `_book_then:105-112` includes own auctions.
- Evidence: P25–P90 candidates, P50 reference, floor, demand scaling all come from the 14–28-day window ending *now*.
- Impact: optimistic and policy-dependent bias; variants relying on percentiles benefit from future information.
- Fix: point-in-time feature store (daily snapshots of item_kpis/percentiles) and replay with snapshot as of the moment.
- Test: replay the same moment with data truncated at that moment vs. full data; differences must be zero.

**A3-16 · Labels for the backtest are inferred, not observed (circular)**
- Class: CMW · Confidence: high
- Where: `backtest.py:real_outcome:115-129`, `sold_in_time:74-86`; `analysis.case_label:871-887`; `history.guess_outcome:60-83`.
- Evidence: "sold" is inferred from hourly snapshots (time_left buckets), the queue rule uses demand from the same inference, unknown ends use `p_sold`. The sale check itself measured a factor 1.5 (informe §20). Monotonicity (sold at p_real ⇒ sold at p ≤ p_real) is assumed.
- Impact: model and truth share error; backtest agreement overstated.
- Fix: validate the backtest proxy only on mailbox-truth posts (as the wall backtest did: 89.5 % agreement, ≈ 9 points optimistic) and carry that bias as an explicit correction/interval.
- Test: confusion matrix of proxy vs mailbox on own posts, refreshed.

**A3-17 · The backtest replays the Python engine, not the deployed Lua policy**
- Class: CMW / TD · Confidence: high
- Where: `backtest.py:evaluate:146-148` (`sm.sell_prices`); deployed rules in `Data.lua:Suggest`.
- Evidence: wall, gear plan, never-below-cheapest, Wait, craft floor and duration rules live in Lua and are not replayed.
- Impact: T5 says which *engine* settings would earn more, while 99.6 % of engine prices are overridden by the addon.
- Fix: single policy implementation callable from replay (port the Lua decision to Python or run it under the existing Lua test harness) and replay that.
- Test: golden tests that Python replay and Lua produce the same price for a set of snapshots.

**A3-18 · Survivorship / selection of replayed moments**
- Class: CMW · Confidence: high
- Where: `backtest.py:216` (`rows if key in models`), `analysis.calibrate:906-913` (`JOIN temp.kpi_active`), active = items with ≥ 5 genuine units and P50 *now* (`analysis.py:665-667`).
- Evidence: only items active today are replayed.
- Impact: items that stopped selling are excluded → optimistic sell rates and calibration.
- Fix: sample moments from all items with listings at that time; define eligibility point-in-time.
- Test: an item active 3 weeks ago and inactive now must be eligible.

**A3-19 · Wait and unsold valuation and variant selection**
- Class: CMW · Confidence: medium-high
- Where: `backtest.py:evaluate:149-151, 169, 177` (`value2 = gold / n`, waits = 0, unsold = −5 % P50); `checks_guide.backtest:625-646` (best of 9 variants, ≥ 10 % → orange); `reconfigure._backtest:278-300` (proposes the winner).
- Evidence: no continuation value for waiting or for unsold inventory; max over 9 noisy, paired variants with no paired CI; consecutive days reuse overlapping 21-day windows so "wins several days" is not replication.
- Impact: winner's curse; floors/Wait penalised by construction.
- Fix: value unsold/waited items at a common continuation value (e.g. replay the next decision or a liquidation value); paired bootstrap CI of variant − current by item/day; multiplicity control (Holm or max-T).
- Test: simulation with identical variants → orange rate ≤ 5 %.

### C — Calibration, holdout, hazard model

**A3-20 · Inconsistent censoring: expiry before the horizon labelled "not sold"**
- Class: CD · Confidence: high (code); impact depends on the share of 2 h/8 h listings
- Where: `analysis.py:case_label:871-887` (`if in_time: return 0.0`), used by `calibrate:937-946` and `backtest.run:233`; contrast `ownresults.py:Case.outcome:326-334` (ended before h ⇒ None).
- Evidence: a 2 h listing that expired is labelled 0 at 8 h and 24 h, though it could not sell after expiry; the model's `prob(price, qty, h)` assumes a listing long enough for h. API cases and own cases are combined in the same fit (`holdout.choose:217,257`) under different definitions. Cancellations before h are dropped (informative censoring: cancellations correlate with being undercut).
- Impact: downward bias of y at 8/24 h in API cases; hazard (8–24 h) underestimated; calibration maps distorted.
- Fix: censor at listing end (infer duration from first time_left bucket); model cancellation as a competing risk or at least censor at cancellation time within the interval.
- Test: unit test: expired 2 h auction → y8 = None.

**A3-21 · Holdout leakage and absence of embargo**
- Class: CMW · Confidence: high (mechanism), impact small-medium
- Where: `holdout.py:choose:217` (`fit_on = _flat(train,h) + own.get(h)`), `split:174-182`.
- Evidence: own cases from the test period (weight 5) enter the training fit used to score the test; API sample includes your own auctions (`calibrate` samples all market auctions) so the same auction can be in test (API) and train (own). No gap between train and test (outcome windows up to 24 h overlap; same items on both sides).
- Fix: split own cases by the same time cut; embargo ≥ 24 h (max horizon); group split by item as a secondary check.
- Test: assert no auction id/time overlap between train and test sets.

**A3-22 · Single holdout reused for selection, gating, reporting and grading**
- Class: CMW · Confidence: high
- Where: `holdout.py:choose:229-270`; `holdout.write`; `analysis.py:757-761` (grades); `checks_guide.holdout`.
- Evidence: the kept 30 % chooses among raw/isotonic/Platt, decides survival, and its score of the *chosen* method is shown as "out of sample", and grades A/B/C are computed on it. Re-done daily on an overlapping rolling sample.
- Impact: optimistic reported accuracy (selection on test), especially with few kept cases (HOLDOUT_MIN 40).
- Fix: three-way split (fit / select / report) or nested time-series CV; report the frozen final-period score separately.
- Test: simulation with pure-noise methods → reported Brier of winner should not beat truth.

**A3-23 · Replay features use today's P50 and scaled demand**
- Class: CMW · Confidence: high (P50, demand); PD for rollup rebuild
- Where: `analysis.calibrate:927-935` (`model.p50`, `r = price/model.p50`), `ownresults.raw_chances:429-449`; `sellmodel.r_bucket:78-80` vs `kpis._rollup_posted:599-627` (posts bucketed with the P50 of *their* time; a rebuild re-buckets the whole window with the current P50).
- Evidence: the survival x_price feature and the r-bucket comparison use current P50; demand scaled by current factors.
- Fix: store P50 snapshots per day; use the P50 as of the case time.
- Test: replay invariance test (A3-15).

**A3-24 · Replay book differs from the live book (train/serve skew)**
- Class: CMW · Confidence: high
- Where: `analysis.calibrate:922-930` and `ownresults.raw_chances` (ahead = all auctions ≤ price, own included, one aggregated level); live: `analysis.py:641-652` (`OWN_OUT_OF_BOOK`, `without_own`).
- Impact: calibration learned on a different feature definition than served.
- Fix: one function to build the book at time t, used by both.
- Test: same snapshot → same `ahead` in replay and live.

**A3-25 · Soft labels and features from the same inference (circular)**
- Class: CMW · Confidence: high
- Where: `case_label:880-881` (`p_sold`), `survival.py:18-19, 82-103`; demand in `kpis.py:487-492` (`genuine + unk_sold`).
- Impact: calibration partially fits the inference model to itself.
- Fix: report calibration on mailbox-truth only as the primary metric; API cases as secondary.
- Test: n/a.

**A3-26 · Dependence and missing uncertainty in holdout scores and grades**
- Class: CMW · Confidence: high
- Where: `holdout.choose:229-233` (horizon 0 pools 3 rows per auction), `ece:124-134`, `grade_of:145-150`.
- Fix: cluster bootstrap CIs (item × day) for Brier/ECE; grade on the CI bound.
- Test: n/a.

### D — Own results (`ownresults.py`)

**A3-27 · "Promised vs achieved" is only partly out of sample and not the promise shown**
- Class: CMW / DI · Confidence: high
- Where: `ownresults.correct:524-530, 559-560`; `promised_rows:640-676`; `offsets_before:620-637`; informe §7.6 ("fuera de muestra").
- Evidence: the market offset is fitted on prior results only, but the calibration map `calibrated(h,p)` is fitted on *all* cases including these own auctions (weight 5); `p` is the replayed raw chance with today's P50/demand, not the value shown at posting; the per-item offset used live is omitted. Only the "8h journal" row is a genuine prospective promise.
- Impact: the gap is biased toward 0 (in-sample map), reducing the chance of detecting optimism.
- Fix: make the journal (`rec_journal`) the primary promise; log the exact shown probability with each post (`c8` at post time) and compare against that.
- Test: promise of a post must equal the logged value.

**A3-28 · Two different pairing algorithms define "truth"**
- Class: PD / TD · Confidence: medium
- Where: `ownresults.cases:342-394` (first-fit by char,item,qty); `sellresults.pair:74-122` (FIFO by units, partial sales).
- Evidence: partial commodity sales (mail qty ≠ post qty) do not match in `ownresults.cases` (dropped or mispaired); `sellresults` handles them.
- Fix: one pairing module; carry auction_id; treat partial fills explicitly.
- Test: 20-unit post sold as 5+15 → identical outcome in both modules.

**A3-29 · Mail time used as sale time**
- Class: UA · Confidence: medium
- Where: `ownresults.py:384-389` (`hours = received_at − posted_at`).
- Evidence: if the game delays sale mail (classic WoW delays sale proceeds), sold_after is overstated and 2 h outcomes biased down. Not verified for WoW: Forever.
- Fix: measure delay with in-game scans or auction-disappearance time; subtract.
- Test: compare mail time with API disappearance time on matched auctions.

**A3-30 · Own outcomes reused many times; selection of what the user posts**
- Class: CMW · Confidence: high
- Where: calibration map ×5 (`OWN_WEIGHT`), market+item offsets (`fit_offset`), fill-table offset, gear offset + Beta-Binomial (`gearprice.py:235-264`), sale-check factor, promise check, both A/Bs.
- Evidence: same ~250–300 outcomes enter 6+ estimators; the posts are the user's chosen items/times (mostly cheapest − 1c commodities).
- Impact: overconfidence; corrections extrapolated to the market.
- Fix: declare one owner estimator per correction; propagate uncertainty; keep an untouched own-results holdout for evaluation only.
- Test: n/a.

### E — Fill table (`filltable.py`)

**A3-31 · Published validation not reproducible; offset fitted on the scored posts**
- Class: UA / DI · Confidence: high (absence of code)
- Where: `methodology.py:1337-1340` / informe §7.9, §20; `filltable.own_offset:230-256`.
- Evidence: no code computes the 254-post Brier 0.184 vs 0.237; the offset (+0.09) is fitted on the same own posts; the "constant" 0.237 ≈ 0.61×0.39 = in-sample base rate; own posts include API sold-only cases (A3-06); the table is built on the same 14 days.
- Fix: scripted, versioned validation with time split (table and offset fitted before each post), cluster-bootstrap CI.
- Test: reproducible notebook/test that regenerates the figure.

**A3-32 · Train/serve skew in x**
- Class: PD · Confidence: medium-high
- Where: training `tries:133-147` (x = (ahead incl. own + 1)/7-day mean inferred sales); own offset `:251` (+quantity); serving `fields:287-296` (`demand_24h_p50`, book without own, `stack_size`).
- Impact: the bucket served may not be the bucket measured.
- Fix: one x definition and one daily-demand estimator.
- Test: compute x both ways on the same snapshot.

**A3-33 · Proxy label, dependent tries, survivorship in item choice**
- Class: CMW · Confidence: high
- Where: `tries:133-147` (one sale above p ⇒ sold; 5 levels per hour per item), `build:206-227` (top 300 items by *current* sales), sale time = (last_seen + ended)/2.
- Fix: cluster by item-hour; CIs; point-in-time item eligibility.
- Test: n/a.

### F — Checks (`checks.py`)

**A3-34 · Sale-check factor from a selected sample applied market-wide, no CI**
- Class: CMW · Confidence: high
- Where: `checks.sale_check:104-137`; applied in `analysis.py:633-663`.
- Evidence: ratio true/counted on own PB posts that were seen by the API (auctions bought within the hour are excluded, because they never become ended API auctions); ratio of counts depends on the base rate when misclassification is not purely multiplicative.
- Fix: estimate sensitivity/specificity (confusion matrix) and correct with a misclassification model; bootstrap CI; stratify by item liquidity.
- Test: n/a.

**A3-35 · Hidden-flow denominator includes skipped scans**
- Class: PD · Confidence: medium
- Where: `checks.hidden_flow:167-182` (`n = len(scans)` while scans with `units is None` are skipped).
- Fix: count only scans with units.
- Test: fixture with a failing scan.

### G — Selling results (`sellresults.py`)

**A3-36 · "Extra margin" counted on sales only; by-mode comparison confounded**
- Class: CMW · Confidence: high
- Where: `sellresults.account:136-148`, `summarize:182-203`, `by_mode:252-270`.
- Evidence: extra = (price − lowest) × units sold; unsold posts contribute no negative counterfactual; the counterfactual assumes the baseline would have sold the same units at the same time. by_mode is self-selected (acknowledged in UI text); gold/hour adds gross of partly-sold posts but no hours.
- Fix: counterfactual = baseline price × baseline fill probability (from mailbox-validated fill model), including unsold posts; per-mode comparison only within randomised arms.
- Test: n/a.

### H — Gear (`gearprice.py`)

**A3-37 · Own gear: cancellations counted as failures; double use**
- Class: PD · Confidence: medium
- Where: `gearprice.own_results:101-126` (cancelled in n, not sold), vs market `counts:87-90` (cancelled excluded); offset + Beta-Binomial on the same results (`:242-264`).
- Fix: same censoring rule for own and market; one shrinkage step.
- Test: own cancelled auction does not lower the rate.

**A3-38 · Gear chance model and published validations**
- Class: UA · Confidence: medium
- Where: `gearprice.py:226-233, 284-285` (chance(L) = rate × share of sales within L); `methodology.py:1259-1266`.
- Evidence: `share` is a conditional time-to-sale distribution measured on market listings of mixed durations; `rate` is an all-duration sale rate; product is not a calibrated P(sold within L). The 166,353-auction validation and "+0.45 g on 110 posts (7 skipped)" are text only; the decision rule was chosen on those same 110 posts and +0.45 g is within noise (A3-05 numbers).
- Fix: fit P(sold within L | listing L) directly with censoring; validate prospectively in shadow mode.

### I — Flipping and material risk

**A3-39 · Benjamini–Hochberg on Φ(z) assumes calibrated Gaussian z**
- Class: UA · Confidence: medium
- Where: `flipping.fdr_cut:192-205`, `apply_fdr:434-455`, `fair_value:164-176`, `Fair.z:94-97`.
- Evidence: z = (ln buy − level)/σ with σ from a Kalman/MAD model on hourly lows or daily sale averages (`FAIR_SOURCE=1`), compared with a current *listing* price; heavy tails (bait listings) and scale mismatch make Φ(z) not a valid p-value; m includes every item with a z. Hampel is centred (uses future neighbours of past points): harmless live, but would leak in any replay.
- Fix: calibrate p-values empirically (distribution of z on non-flip days, or permutation); validate on realised flips.
- Test: under no-dip simulated series, share of "flips" ≤ FDR.

**A3-40 · Kelly and CVaR rest on the uncalibrated queue probability**
- Class: UA · Confidence: medium
- Where: `flipping.sweep:279-339` (prob from `model.best_price`; Wilson lower bound with `n_eff`), `cvar:254-267` over overlapping windows; `UNSOLD_VALUE=0.85` assumption.
- Fix: use a calibrated fill model; track realised flip P&L vs predicted (flipresults) before sizing.

**A3-41 · Material mean-reversion parameters estimated with short-sample bias**
- Class: UA · Confidence: medium
- Where: `matrisk.py:1-45` (docstring claims), `REVERSION=0.70`, `vol:121-131`.
- Evidence: 14 daily points, demeaned by the window median (centring with future data); Kendall bias −(1+3φ)/n ≈ −0.2 to −0.27 for n=14; negative autocorrelation of differences is also produced mechanically by listing-noise (bounce). "A third of shuffles…" is text only.
- Fix: estimate on longer history across items (pooled/hierarchical AR), bias-corrected, out-of-sample check of predicted vs realised cost.

### J — Reconfigure, guide texts, cross-cutting

**A3-42 · Reconfigure turns single noisy readings into setting changes**
- Class: CMW · Confidence: high
- Where: `reconfigure.py:_backtest:278-300`, `_promised:387-410` (+5 points target, ×2 own weight), `checks_guide.promise_tone:797-803` (no sample-size condition; one-sided: only optimism flagged).
- Impact: manual overfitting loop over 286 parameters; no log of which settings were active when each outcome happened.
- Fix: require CI-based triggers; log settings version with every post/opportunity; change one parameter at a time with a scheduled evaluation.

**A3-43 · Guide/methodology overclaims**
- Class: DI · Confidence: high
- Where: `methodology.py` section 24 ("the arms are alike in everything but the rule"), `checks_guide.py:328,478` ("The only real experiment"), "out of sample" labels (A3-21, A3-22, A3-27), `backtest.py:28-30` ("uses today's reserve", A3-14).
- Fix: align texts with A3-02, A3-07, A3-14, A3-27.

**A3-44 · Policy split between Python and Lua prevents end-to-end evaluation**
- Class: TD · Confidence: high
- Where: `Data.lua:Suggest`, `sellmodel.py`, `backtest.py`.
- Fix: see A3-17.

**A3-45 · No tests for leakage/point-in-time correctness**
- Class: IO · Confidence: high
- Where: `downloader/tests/` (only functional tests; `test_filltable.py:73-91` checks arm balance and arithmetic).
- Fix: add invariance tests (replay with truncated DB == replay with full DB), censoring tests, and analysis-order tests (A3-14).

---

## 3. Mapping to the requested checks

| Bias / issue | Findings |
|---|---|
| Look-ahead / future information | A3-14, A3-15, A3-23, A3-39 (Hampel in replay), A3-41 (centring) |
| Data leakage | A3-21, A3-27, A3-31 |
| Survivorship | A3-18, A3-33 |
| Selection / sample-selection | A3-01, A3-06, A3-30, A3-34, A3-36 |
| Overfitting / holdout reuse | A3-19, A3-22, A3-38, A3-42 |
| Multiple testing | A3-11, A3-19, A3-39 |
| Dependence | A3-04, A3-26, A3-33 |
| Censoring | A3-20, A3-37, A3-38 |
| Attribution | A3-03, A3-08, A3-09, A3-12, A3-28, A3-29 |
| Current parameters for historical decisions | A3-14, A3-15, A3-23 |
| Circular labels | A3-16, A3-25, A3-34 |
| Current reserve floor / own auctions in backtests | A3-14 (floor is actually absent), A3-15 (own auctions in book) |

---

## 4. Proposed common evaluation framework

**1. Unit of analysis = the opportunity.** Every time an item is eligible (selected in Price Broker, in the sell queue, or in bags at a daily check), log: time, item/suffix, quantity, arm/test id, policy version and settings hash, book snapshot id, every candidate rule's output (old, new, baseline), the decision (POST/WAIT/VENDOR/DISENCHANT/SKIP/USER-OVERRIDE), suggested price, shown probability and EV. Outcomes are attached by joining mail results, vendor/disenchant events and the inventory at the horizon.

**2. Simple baselines, always reported.**
- Commodities: post the whole stack at one minimum valid decrement below the cheapest competitor (1c, or the game's minimum bid step), 24 h listing, repost on expiry.
- Gear: explicit policy per piece = max(vendor price, disenchant value after cut, AH post at cheapest same-suffix − 1c with expected value from a mailbox-calibrated fill rate minus deposit). Vendor and disenchant are first-class arms of the baseline, not "missing".
- Also report "do nothing" (hold) with inventory at a common liquidation rule.

**3. Point-in-time replay.** Daily snapshots of item KPIs (P25–P90, P50, demand, reserve floor, offsets, calibration maps, settings). Replays must read only snapshots ≤ decision time and books reconstructed at that time, *excluding the user's own auctions consistently with production*. Replay the deployed policy (one implementation shared by app and addon, or the Lua code under the existing test harness). Invariance test: truncating the DB at the decision time must not change any replayed decision.

**4. Walk-forward with embargo.** Rolling origin: fit on [t−W, t−e), embargo e ≥ max horizon (24 h) plus listing duration, evaluate on [t, t+Δ). Model/variant selection on an inner validation fold; one frozen final period (e.g. last 2 weeks of each month) reported only once per model version.

**5. Independent holdout.** Keep a random 20 % of items (hash with a secret key) and a final time block untouched by any tuning, including the user's manual Reconfigure changes; own mailbox outcomes split by the same time cut.

**6. Shadow mode.** Before an A/B, compute all candidate rules for every opportunity and log them without acting; this gives the complier set (where rules differ), the expected effect size and the variance for planning, at zero cost.

**7. Prospective experiments.** Pre-registered protocol: one primary metric (value per eligible opportunity over a fixed horizon, including vendor/DE/inventory), unit = item (or item×day crossover for commodities), stratified randomisation by type × liquidity × price band, keyed hash stored at start, arm logged at decision time, mutually exclusive layers or explicit factorial, fixed analysis date or a proper sequential design, ITT primary + as-treated secondary, guardrails.

**8. Uncertainty.** Cluster bootstrap by item and by day (two-way) for every reported metric (Brier, ECE, sell rate, net gold, backtest differences); paired bootstrap for variant comparisons; multiplicity control across variants; report MDE with every null result.

**9. Risk guardrails.** Stop/alert if deposits lost per day, unsold inventory value or time-to-sell deteriorate beyond pre-set bounds with ≥ 95 % posterior/CI evidence; cap per-item exposure during tests.

**10. Calibration as a separate, mailbox-first track.** Primary calibration metrics on own posts with the probability actually shown at post time (journal), censoring at listing end and at cancellation, offsets fitted strictly on prior data; API replays only as secondary evidence with known proxy bias.

---

## 5. Items for memory (from this audit; not from user memory)

- The new-rules A/B is a pilot; results due 27-12-2026 should be read descriptively (source: this audit, §1).
- `ownresults.cases` adds API-seen own auctions only when sold (source: code, ownresults.py:395-413).
- T5 backtest runs before `reserve_price` is computed (source: code, analysis.py:703 vs 777).
