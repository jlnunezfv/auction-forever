# 20 — PR 10A: Experimental Readiness and Validation Baseline

Phase 0, 14-12-2026; revised the same day after the two reviews of PR #109 (§11–§15). Offline and read-only: `downloader/auction_forever/validationbaseline.py`, tests in `tests/test_validationbaseline.py`, methodology section 33. Nothing here changes a price, a setting, a statistic or anything in game, and no correction is activated. The baseline is built from **one backup (20261213-130333, market pve_horde, 01-12 → 13-12)**. Its findings are not generalized to other markets or periods.

## 1. Purpose and what this is not

The aim is a trustworthy yardstick before any statistical model or economic policy changes. A correction must be judged by what it improves, not by how much it changes the statistics. This PR therefore builds four things:

* the evidence a correction can be scored on (the validation dataset, with separate evidence axes);
* a frozen record of today's behaviour (the baseline);
* a measure of how far each evidence subset is from the whole (selection bias);
* a pre-registered protocol and a feasibility verdict for each planned step.

It does **not** apply a correction, fit a model, change a price, propose a stop-relisting rule, or claim an economic effect.

## 2. The validation dataset (`build_dataset`)

**Rows.** There is one row per own post made by the outcome event cutoff and imported by the evidence-availability time. That is the whole eligible universe of 430 posts, not a sample. Every row comes from one reconciliation (`accounting.Book(cutoff, available_by)`, PR 9), with the outcome taken at the 168 h horizon (the final outcome: every listing has ended).

**Five times** (`times_of`, review P0-49), recorded in the manifest and never merged:

| Time | Meaning | Real copy |
|---|---|---|
| statistics computed at | the stored statistics' clock | 1797161539 |
| decision time | per row: the post's `posted_at` (journal: the decision's `at`) | per row |
| outcome event cutoff | the last post / mail / API ending counted | 1797161539 (default: the statistics time) |
| evidence available by | rows imported later are ignored (posts, mails, journal) | 1797161539 |
| retrospective vintage | the API's auctions table is its final state at the backup | labelled, see below |

**Temporal checks** (`temporal_checks`): the PR 7B preflight is reused (no input row after the statistics time, one statistics vintage). If it fails, the production baseline is **refused**, never filtered. The checks also count posts, mails, API endings and snapshots after the cutoff, and imports after the availability time. Real copy: all zero, preflight ok, one vintage.

**API state at the cutoff** (`api_state`): an API auction that ended after the cutoff, or has not ended, is `open_at_cutoff` and has no label. An ended one has `ended_retrospective_label`: its label is the API's final one, which no decision could have seen at the time. It is used only to describe the API classifier, never as a point-in-time input.

**Separate evidence axes** (review P0-50; the old single "grade" is gone):

| Axis | Values | Real copy |
|---|---|---|
| `mail_identity` (mail-to-post) | exact / unique / ambiguous / unknown / pending | unique 389, unknown 31, pending 7, ambiguous 3, exact 0 |
| `api_identity` (post-to-API) | heuristic_unique / ambiguous / none (`confirmed` only if `API_IDENTITY_CONFIRMED`) | heuristic_unique 204, ambiguous 96, none 130, confirmed **0** |
| `completeness` | complete / censored / unresolved | 389 / 7 / 34 |
| `outcome_class` | sold_all / none_sold / partial (complete only) | 208 / 180 / 1 |
| `status` | clean / conflict | 430 clean |
| `validation` | no_journal / journal / operationally_unvalidated | 430 no_journal |

The API identity is always the triple **region + house_id + auction_id** (`outcomes.api_links` now returns `(house_id, auction_id)`; `accounting._api_rows` and `api_state` read by all three). An auction id is never looked up alone, so the same id in another house is never read.

**Binary observation** (`sold_all`): 1 for a full sale, 0 for a full non-sale, only when the mail identity is exact or unique and the outcome is complete. A partial sale is a full observation but not a binary one.

**Holdout:** a keyed hash of item and suffix (`pr10a-holdout-20261214`) puts 1 item in 5 in the holdout: 39 of 177 items here. The split is frozen in the code and recorded in the manifest.

**Manifest** (`manifest.json`):
* inputs: the SHA-256 of every byte of the three backup files; the hashes of posts, mails and journal;
* code: the whole-package hash (`correctionimpact.code_hash`) and per-file hashes;
* the pairing parameters, the accounting policy, the statistics run with its settings hash and source;
* the **full effective settings** (289 values, defaults filled in, `correctionimpact.effective_settings`) and their SHA-256;
* the five times and the temporal checks;
* the identity key and whether confirmed identity exists (`false`);
* the holdout, the universe, the analysis status (exploratory) and the dataset's own SHA-256.

**Real copy (v2):**
* dataset SHA-256 `dc4ff07a…c82c`, byte-identical on two runs (all five output files identical);
* about 70 s per run;
* the copy is made and deleted by the tool and never overlaps the backups.

## 3. The frozen baseline (`baseline.json`)

Four different things are kept apart (review P0-51).

* **Production behaviour** (refused if the temporal checks fail):
  * the stored statistics: 109,334 rows, SHA-256 `0b55e14b…`;
  * an **exported projection**: 54,436 rows, SHA-256 `018d6abc…`. It is today's export code applied to the stored statistics. It is **not** the Data.lua bytes written then, nor what the addon loaded: neither is in the backup;
  * for the 177 item rows you posted, every stored value the protocols use;
  * the API label mix of those items over the 14-day label window (retrospective labels): sold 739,260; cancelled 653,215; unknown 661,173; expired 435,480.
* **PR 7A price replay** (limited: commodity price only, cheapest other auction minus the minimum decrement; gear not simulated). A 7A report names its backup but carries no byte hashes of it, so its compatibility **cannot be established**: it is kept as a **historical reference**. Its other checks are reported: content hash ok, region ok, backup named, window ok (its clock is 90 s before the cutoff with 0 events in between), universe ok.
* **Full economic Champion** (04 §4.6 / 07 §1: commodities at cheapest − step for 24 h with repost; gear max(vendor, disenchant net, AH); hold): **not implemented**. It must be built and validated before 10H.
* **PR 7B correction impact:** content hash, region, backup bytes of all three files, statistics time, recorded settings hash, **effective** settings SHA-256 (defaults included), engine window (14 d) and label window (14 d) all match, and the temporal preflight passes here. But the settings this tool uses were **taken from the 7B report's own header** (the backup does not record them): their agreement is circular, not an independent verification. The report is therefore a **historical reference**, not the same experimental baseline (`settings_independently_verified = false`). It would bind only on a backup that records its statistics settings (`kpi_market_runs`, PR 6 onward) or with settings given independently (`--settings`).

**Settings.** The backup does not record the settings of its statistics run (no `kpi_market_runs` row: it predates PR 6). The tool takes the settings PR 7B was given (`settings_source = pr7b_report_header`, hash `d93591ecd1c9`); `--settings` overrides them. The effective settings, defaults included, are written in full.

## 4. Evidence quality and selection bias (`evidence_quality.json`)

**Denominators** (never mixed): 430 posts; 389 complete outcomes; 388 binary full observations (208 full sales, 180 full negatives); 1 partial sale; 7 censored; 34 unresolved. Units: 826 sold, 279 failed, 138 unresolved or pending. The unit sell-through is 74.8 % on resolved units, and between 66.4 % and 77.6 % if the unresolved units were all unsold or all sold.

**Selection.** Each subset against the whole universe by standardized mean difference (SMD; above 0.1 noticeable, above 0.25 large). Intervals: nominal Wilson (independence assumed) and item-cluster bootstrap (168 items, 2,000 draws, seed 20261214).

| Subset | Posts | Sell-through | Nominal 95 % | Item-cluster 95 % | Gear SMD | 2 h SMD | High-liquidity SMD | log price SMD |
|---|---|---|---|---|---|---|---|---|
| full observations | 389 | 53.6 % | [48.6, 58.5] | [45.8, 61.7] | < 0.1 | < 0.1 | < 0.1 | < 0.1 |
| API heuristic-unique | 204 | 31.3 % | [25.0, 38.4] | [24.1, 40.7] | **+0.32** | **−0.30** | −0.24 | +0.21 |
| binary API validation sample | 182 | 31.3 % | [25.0, 38.4] | [24.1, 40.7] | **+0.34** | **−0.38** | **−0.25** | **+0.27** |

**Gear vs commodities** (L2, heuristic links):

| Segment | Posts | Binary full obs. | Sell-through (nominal) | API-unique share | False sales / decided negatives | Missed sales / decided positives |
|---|---|---|---|---|---|---|
| commodity | 311 | 279 | 60.6 % [54.7, 66.1] | 37.6 % | 0 / 37 | 8 / 29 |
| gear | 119 | 109 | 35.8 % [27.4, 45.1] | 73.1 % | 1 / 31 | 2 / 23 |

**API label at nested identity levels** (`api_label_by_identity_level`; `nested = true` is checked):

| Level | Posts | Own negatives | API decided | Open at cutoff | API unknown | False sales | Own positives decided | Missed sales |
|---|---|---|---|---|---|---|---|---|
| L0 mail exact/unique + API heuristic-unique | 183 | 125 | 68 | 0 | 57 | 1 (1.5 %, nominal [0.3, 7.9]) | 52 | 10 (19 %, nominal [10.8, 31.9]) |
| L1 + complete binary | 182 | 125 | 68 | 0 | 57 | 1 | 52 | 10 |
| L2 + clean | 182 | 125 | 68 | 0 | 57 | 1 | 52 | 10 |
| L3 + confirmed post-to-API identity | **0** | — | — | — | — | — | — | — |

L0 → L1 drops the one partial sale. L1 = L2 because this backup has no journal conflicts. L3 is empty by construction until an in-game identity exists.

**Cancellation signal:** of 53 API "sold" endings at L2, 10 carry the relist signal (0 undercut). 9 are posts you sold (8 commodity, 1 gear). 1 expired: the signal is right there. One more own negative is called sold with no signal.

**Availability** (`availability_lags`): complete evidence arrived a median 7.0 h after the post, P95 24.4 h, P99 28.0 h, maximum 30.8 h. The embargo derived from it is **52 h** = max(P99, longest listing 24 h + sale slack 2 h) + maturity 24 h.

## 5. Clustering and feasibility (`feasibility.json`)

**Clustering:** 388 binary full observations; 168 items; 13 days. ICC by item 0.28 (design effect 1.37); ICC by day 0.05 (design effect **2.32**, since a day holds about 30 posts); the larger is used. The sell rate's item-cluster interval [45.8, 61.7] is wider than the nominal one [48.6, 58.5]. With 13 days, no day-cluster interval is computed (fewer than 20 clusters); the limitation is stated instead. About 230 full observations a week in this period.

| Step | Design | Needs confirmed API identity | Sample now | Power / precision | Verdict (computed) |
|---|---|---|---|---|---|
| 10B | paired (same own negatives before / after) | yes, for the label part | 68 decided negatives | exact binomial: **undetectable at any effect** (P(0 events \| 1.5 %) = 0.37); McNemar floor 6 discordant pairs | deterministic part now; label effect not detectable |
| 10C | not statistical | no | 430 posts | equality on frozen inputs | evaluable now |
| 10D | descriptive bias, then independent holdout | no | 388 | MDE two halves 21.6 points; 906 per group for 10 points (≈ 6.2 weeks) | bias measurable now |
| 10E | paired (same endings re-labelled) | yes | 68 neg. / 52 pos.; 57 negatives without an API ending | false sale [0.3, 7.9] %, missed [10.8, 31.9] % (nominal) | not evaluable confirmatorily |
| 10F | ratio, cluster bootstrap | yes | 120 | — | after 10B–10E |
| 10G | paired, holdout | no | **0** eligible at every horizon (funnel §12) | per horizon: precision 385, improvement 785 | not evaluable |
| 10H | shadow, paired on the same opportunities | no | 0 eligible opportunities | readiness §12 (fail-closed) | not ready |

The verdicts are computed from the data given (tested on synthetic later backups), never fixed to this one. The MDEs and sizes are **planning estimates**, not evidence that a correction works. The reference effect of 10 points is an assumption; the effect worth acting on is the user's choice (04 §4.3).

## 6. Pre-registered protocols (prepared, not implemented)

These rules are common to every protocol (review P1-53).

**Status.** Every figure in this document comes from a backup that has already been examined: it is **exploratory**. It may suggest hypotheses and plan sample sizes; it cannot confirm a correction. A confirmatory test runs on a **prospective sample**: posts made after the protocol is frozen, read on a date fixed in advance.

**Frozen before any evaluation** (recorded in the correction's PR before it reads any outcome):
* the item split: the keyed hash `pr10a-holdout-20261214`, 1 item in 5 in the holdout, never used for fitting, selection or gating;
* the fitting protocol: walk-forward by day on the non-holdout items, fit on days ≤ d, evaluate on days > d + embargo;
* the embargo and maturity, **from actual availability**: embargo = max(P99 availability lag, longest listing + sale slack) + maturity = **52 h** on this backup (§4), recomputed on the backup used and never shorter than 50 h;
* the reading date: the first date the prospective sample reaches the planned size, fixed in the PR, read once;
* the primary metric, the MDE assumed and the guardrail thresholds (below).

**Data and code:**
* a frozen dataset, manifest and baseline made by this tool (recorded, never silently replaced);
* one correction per run, behind its own flag, default off (04 §8.2);
* corrections cumulative S0 → S1 … in the order of 04 §8.1, plus leave-one-out.

**Denominators:** rates at post level use binary full observations (partial sales excluded, and counted apart); unit rates use resolved units, with unresolved and pending units as best / worst bounds; censored, unresolved and ambiguous rows are never failures. Each report states which denominator it uses.

**Uncertainty:**
* single rates: Wilson intervals, labelled **nominal** (independence assumed);
* clustered estimates: item-cluster bootstrap (2,000 draws, seed 20261214) where at least 20 clusters exist; a day-cluster or two-way bootstrap once 20 or more days exist; otherwise the limitation is reported;
* rare events (false sales, phantom sales): exact binomial power, or simulation, never the normal approximation;
* designs kept apart: **paired** (the same observations before / after a correction: McNemar or paired bootstrap) and **independent** (two groups: two-sample comparison with the design effect);
* every null result reported with its MDE.

**Acceptance, kept apart:**
* **deterministic** (invariants, equality on frozen inputs): pass or fail, no sample;
* **empirical** (labels, calibration): the primary metric improves on the holdout with an interval that excludes zero, on the prospective sample;
* **economic** (10H only): 04 §4.3.

A correction that merely changes statistics is not an improvement. No economic claim is made from Brier, ECE, label accuracy or exported prices.

**Guardrails, defined before activation** (07 §4, thresholds fixed here; any change is a new review):

| Guardrail | Threshold for rollback (14-day observation) |
|---|---|
| deposits lost per day (7-day mean) | more than 25 % above the frozen baseline period |
| sell-through of full observations | more than 10 points below the baseline, outside its item-cluster interval |
| promised vs achieved (04 §5) | the gap widens by more than 5 points |
| exported decisions changed | outside the 7B attribution of that correction |
| data age at decision (journal) | share of decisions on data older than 2 h above 20 % |

**Activation:** each correction is a separate PR, separately reviewed and approved, with a 14-day guardrail observation period. Rollback = its flag back to the default.

### 10B — A2-01 reappearing auctions and phantom sales
* **Hypothesis:** auctions that end and are seen again are counted as ended (and partly sold) twice; re-opening them reduces phantom sales in the labels, demand and probabilities.
* **Alternatives:**
  * the reappearance is an API artefact with no effect on own outcomes;
  * a genuine relist with the same id.
* **Population:** API auctions of the items in the statistics window; own posts with a heuristic-unique API link, for the label part.
* **Primary metric:**
  * deterministic: invariants (no auction ends twice; sold ≤ listed; S0r identical to S0 without the flag);
  * empirical: API false-sale rate on own full negatives (L2).
* **Power now:** exact one-sided binomial on 68 decided negatives at a 1.5 % rate: even 0 false sales after the correction would not be significant (P = 0.37). **Not detectable empirically at any effect.** It is judged on the deterministic invariants and the 7B impact (where and how much the statistics move), with no claim of label improvement. The paired McNemar floor is 6 discordant pairs in one direction.
* **Needs confirmed API identity** for the label part; the deterministic part does not.
* **Guardrails:** exported decisions changed above the 7B thresholds stay within the 7B attribution; deposits lost per day (07 §4).
* **Rollback:** flag off.

### 10C — Duplicates and truth-set reconciliation (A5-04, A2-23, A2-24, A2-28, A3-28)
* **Hypothesis:** the two old pairings (calibration, Selling results) differ from the unified engine on a few posts, and moving their consumers to the engine removes those differences without changing anything else.
* **Population:** all posts and mails.
* **Primary metric:** equality of each consumer's output with the engine on frozen inputs; every remaining difference listed with its reason (PR 9 legacy diffs: A 14, B 4, all explained); conservation (every mail unit once).
* **Sample:** not statistical.
* **Guardrails:** the pages' figures change only on the listed posts.
* **Rollback:** the consumer's previous pairing.

### 10D — Own-calibration selection bias (A3-06, A3-37)
* **Hypothesis:** sold-only API cases and cancellations counted as failures bias the own-outcome yardstick upward or downward.
* **Alternative:** the bias is explained by the gear/commodity mix of the linked subset (§4).
* **Population:** all full observations; the API-linked subset; strata gear / commodity.
* **Primary metric:** difference in sell rate between the yardstick as built today and the full-observation universe, by stratum; then the calibration error of `own_*` columns on the holdout.
* **MDE now:** 21.6 points between two halves; 906 per group for 10 points (≈ 6 weeks at the observed volume).
* **Uncertainty:** item-cluster bootstrap; independent design.
* **Needs:** own mail-to-post outcomes only, no API identity.
* **Guardrails:** promised vs achieved (04 §5) does not worsen.
* **Rollback:** flag off.

### 10E — Sale, cancellation and expiry labels (A2-02, A2-06–09, A2-14)
* **Hypotheses:**
  * the relist / undercut cancellation signal re-labels genuine sales as cancellations (9 of 10 flagged here);
  * unknown endings hide both sales and expiries.
* **Alternatives:**
  * the 9 are relisted copies of sold stacks (a sale and a relist at once);
  * the heuristic link chose the wrong auction.
* **Population:** own full observations with a heuristic-unique API link; strata gear / commodity.
* **Primary metric:**
  * the relist signal's precision against own outcomes;
  * the share of unknown endings by own outcome.
* **Now:**
  * signal precision 1 of 10 (descriptive, n = 10);
  * unknown endings: 57 of 125 own negatives and 5 of 57 own positives.
  * Re-weighting unknown endings needs a model of the API's picture gaps that this sample cannot identify.
* **Requirement:** confirmed in-game identity (none today), or at least 100 flagged endings.
* **Guardrails:** label mix change per item within the 7B-style attribution.
* **Rollback:** flag off.

### 10F — Global demand correction factors (A2-03–05, A2-17)
* **Hypothesis:** the sale-check factor (true / counted sales) is near 1 once 10B–10E are applied.
* **Population:** own sales with a heuristic-unique API link.
* **Primary metric:** the factor with a cluster-bootstrap interval, before and after each upstream step.
* **Feasibility:** only after 10B–10E. Today's 120 decided links give a wide interval; no factor is changed from it.

### 10G — Probability recalibration (A3-20–22, A3-27)
* **Hypothesis:** the shown chances are conservative (04 §5: under-promise by 2–20 points).
* **Population:** the eligibility funnel of §12 (shown chance with its horizon, action = recommendation, recommendation provenance, one linked post, mature at the chance's horizon, complete binary outcome, exact / unique and clean).
* **Primary metric:** Brier and ECE by horizon on the holdout, against the identity map.
* **Feasibility:** **0** such decisions in this backup. Needs a later backup, after the journal's 7-day acceptance (20-12), and several hundred decisions per horizon (estimating a calibration error within ±5 points needs about 400 at p ≈ 0.5 against a fixed value, 785 for the planning helper's two-sided 80 % power).
* **Guardrails:** promised vs achieved; share of decisions shown on stale data.

### 10H — Champion–Challenger economic experiments
* **Hypothesis:** a Challenger rule earns more net gold per eligible opportunity than the Champion.
* **Population:** journal opportunities (PR 8), not posts.
* **Primary metric:** net gold per eligible opportunity, including deposits lost and vendor / disenchant value once validated. INGPAH stays not computable until the counterfactual, cost and time coverage exist; the 07 §2 cash-flow proxy is reported alongside, labelled.
* **Readiness first** (§12): opportunity identity, Champion and Challenger candidates, economic outcome, acquisition cost, activity time and operational validation must each reach their threshold. The full economic Champion must exist.
* **Feasibility:** 04 §4.3 sizes (≈ 1,300–7,000 per arm for a +3.5 % commodity effect; ≈ 650–1,300 for +50 % on gear) against about 230 full observations a week. **Shadow mode and point-in-time replay only**; no live A/B.
* **Guardrails:** 07 §4.

## 7. Economic evaluation and the instrumentation it still needs

INGPAH is not computable:
* there is no counterfactual on the same opportunities;
* acquisition cost is 0 % attributed (PR 9);
* the AH-open time has no observed rows in this backup.

What is missing for future economic experiments:
1. Shadow logging of the Challenger's price on every eligible opportunity (04 §4.6), with the Champion's price, in the journal.
2. Lot origin on purchases (a lot id that travels with the items), or at least the character and realm on every `my_buys` row.
3. AH / mailbox open–close rows (I2) across a full period.
4. In-game confirmed identity for a sample of auctions (an id the API also shows). It would turn `heuristic_unique` into `confirmed_identity` and make 10B / 10E measurable.
5. Validated VENDOR / DISENCHANT outcomes (J-12..J-17) and vendor prices for every item.
6. A later backup that holds the journal (PR 6 / PR 8 operational acceptance pending until 20-12) for 10G and 10H.

## 8. The brief's working hypotheses

| Hypothesis | Result |
|---|---|
| Some deterministic defects can be verified without a large sample | **Supported**: 10B invariants and 10C equality need no statistical sample |
| Outcome-evidence uncertainty may dominate some corrections' effects | **Supported**: false-sale rate 1.5 % (nominal 0.3–7.9 %); 57 of 125 negatives have no API ending; the 10B label effect is undetectable at any size on 68 negatives |
| The 125 negatives shrink under stricter identity | **Contradicted at L1 / L2** (125 → 125); **supported at L3** (0 with confirmed identity) |
| Results differ between commodities and gear | **Supported**: sell-through 60.6 % vs 35.8 %; API link coverage 38 % vs 73 %; missed sales 8 of 10 in commodities |
| Errors concentrate in particular liquidity cohorts | **Not evaluable here**: 354 of 430 posts are in the top liquidity quartile |
| Existing evidence is insufficient for several changes | **Supported**: 10E, 10F, 10G and 10H are not evaluable now |

## 9. Findings, contradictory evidence and unanswered questions

**Findings kept** (this backup only, exploratory):
1. **0 %** of posts have a confirmed post-to-API identity: every API validation is heuristic, and L3 is empty.
2. The full observations represent the universe (all |SMD| < 0.1). The API-linkable subset does not: gear +0.34, 2 h posts −0.38, liquidity −0.25, sell-through 31 % vs 54 %.
3. Commodities and gear differ in sell-through, API link coverage and in where the API's errors fall.
4. The relist signal re-labels **9 own sales** as cancellations (8 commodity, 1 gear) and is right once.
5. **Missed sales are more common than false sales**: 10 of 52 decided positives against 1 of 68 decided negatives.
6. Posts of the same item are dependent (ICC 0.28); days add a larger design effect (×2.3).
7. Several corrections have low or no power (10B label effect undetectable; 10D needs ≈ 6 weeks for 10 points).
8. Deterministic evaluation (10B invariants, 10C) and empirical evaluation are separate, and the deterministic one is possible now.
9. The backup predates the journal: 0 journal-linked posts, 0 eligible 10G observations, 10H not ready.

**Outcome-dependent selection** (the review's restatement, verified on the dataset): among the 388 clean binary full observations, **57 of 208 sold posts (27.4 %)** have a heuristic-unique API link against **125 of 180 unsold posts (69.4 %)**: a link is 2.53 times more frequent on unsold posts. This suggests that the chance of being linked depends on the outcome; it does **not** show the mechanism. Two questions stay open for 10D / 10E: whether fast sales vanish between snapshots before a unique link forms, and how this downward bias of API-linked samples interacts with the upward bias of sold-only API cases (A3-06). Correcting one is **not** assumed to improve global calibration.

**Contradictory evidence kept:**
* The gear mix is **not** the main reason the linked subset sells less: it explains 15 % of the gap, gear and duration together 21 % (§13). Within every commodity stratum the linked posts sell far less. The likelier reason is that **linkability depends on the outcome itself** (an unsold auction stays listed for its whole duration and is seen in more snapshots; a commodity that sells fast may vanish before a unique link forms). This is a hypothesis from descriptive data, not a proven mechanism.
* The relist signal fired on sales 1.5–5 h into an 8 h listing; the one correct flag ended at the listing's end (§14). Closeness to expiry separates them here (n = 10).
* 10C needs no sample, so not every step is blocked by data.

**Unanswered:**
* whether the 9 flagged sales are relists the API saw under the same auction id;
* how the API's snapshot gaps distribute around these endings (not in the dataset; needs the snapshot times per house);
* the minimum effect worth acting on, per metric (a business choice);
* whether a later backup with the journal changes the selection picture.

## 10. Tests, reproduction, rollback, not in scope

* **Tests** (`tests/test_validationbaseline.py`, 29; suite 848):
  * axes: kinds and axes kept apart; ambiguous mail identity; conflicts as a status; unvalidated actions;
  * API identity: confirmed mail with a heuristic API link never reaches L3; the same auction id in another house never read; partial outcomes out of the binary levels; nested levels and conflicts leaving L2;
  * time: an API ending after the cutoff is open at the cutoff; evidence imported after the availability time is ignored; a future snapshot or a second statistics vintage refuses the production baseline;
  * provenance: a 7B report from another backup, statistics time, recorded or effective settings, window, a failed preflight or circular settings is a historical reference; a tampered 7B report is invalid; a 7A report never binds and an incompatible window is shown; compute records times, effective settings and the projection basis;
  * eligibility: the per-horizon 10G funnel on a synthetic later journal (no shown chance, action ≠ recommendation, other quantity, listing shorter than the horizon, data published after the decision, immature, conflict, decided after the horizon, uncertain sale time); 10H stays not ready with complete proxies and with every flag on; feasibility verdicts per horizon change with the data;
  * statistics: exact rare-event power and McNemar floor; cluster bootstrap seeded and refused below 20 clusters; ICC, design effect, MDE, Wilson, SMD; the frozen holdout split;
  * descriptive questions; the cancel-signal check; input-order independence; refusal to write over an output or inside the backups.
* **Reproduce:** `python -m auction_forever.validationbaseline <backups> 20261213-130333 --work <dir> --out <dir> --pit-report pit-report-real-20261213-v2.json --impact-report correction-impact-real-20261213-v3.json`. Outputs: `/mnt/project-files/phase0/pr10a/real-20261213-v3/` (final review; v2 before it) (run from a clean export of the branch, twice, byte-identical).
* **Rollback:** delete the module, its tests and this document; revert the `api_links` return value to the auction id alone (`outcomes.py`, `accounting.py`). Nothing else reads them.
* **Not in scope (kept):** pricing changes, activation of any correction, new models, stop-relisting, liquidation / inventory / capital optimisation, automatic trading, causal claims.

## 11. Review of PR #109: answers per finding

| Finding | Status | Code evidence | Correction | Tests | Residual limitation |
|---|---|---|---|---|---|
| **P0-49** temporal integrity | **Confirmed** | v1 used one cutoff for everything, read the API's final `outcome` with no check against the cutoff, used journal rows whatever their import time, and did not run the 7B preflight | `times_of` (five times); `temporal_checks` reuses `correctionimpact.preflight` and refuses the production baseline on later data or mixed vintages; `api_state` marks endings after the cutoff `open_at_cutoff` and labels the rest `ended_retrospective_label`; `Book(cutoff, available_by)` and journal reads filtered by `imported_at` | `test_an_api_ending_after_the_cutoff…`, `test_evidence_imported_after_the_availability_time…`, `test_later_data_or_mixed_vintages…` | the API table is a final state: an auction's state at an earlier time is reconstructed from `ended_at` only; no table is versioned (by instruction) |
| **P0-50** API identity | **Confirmed** | `outcomes.api_links` returned the auction id alone and `accounting._api_rows` / v1 looked it up by `auction_id` only; one "grade" mixed mail identity, completeness and censoring; levels were not checked for nesting | `api_links` returns `(house_id, auction_id)`; all reads use region + house + auction; four separate axes (§2); L0 → L3 nested and checked (`nested`); L3 needs `api_identity = confirmed`, which stays empty | `test_duplicate_auction_ids_in_other_houses…`, `test_confirmed_mail_identity_with_a_heuristic_api_link…`, `test_partial_outcomes…`, `test_the_levels_are_nested…` | confusion tables recalculated: unchanged (1 / 68, 10 / 52) because this backup has one house per market; still heuristic |
| **P0-51** provenance | **Confirmed** | v1 attached the 7A / 7B reports without checking backup, window or settings; called the reconstructed export "the Data.lua entries"; called the 7A replay "the Champion"; recorded only a settings hash | `compat_7b` / `compat_7a` (content hash, region, backup bytes, statistics time, settings, window, universe) → compatible / historical_reference / invalid; 7A always historical (no byte hashes); `exported_basis` = reconstructed projection; Champion split into `pr7a_price_replay` and `full_economic_champion` (not implemented); full effective settings + SHA-256 in the manifest | `test_a_7b_report_from_another_backup…`, `test_a_7a_report_never_binds…`, `test_compute_records_effective_settings…` | the Data.lua the addon loaded then is not in any backup and cannot be checked; 7A could bind only if its reports carried the backup's byte hashes |
| **P0-52** eligibility | **Confirmed** | v1 counted journal-linked posts as 10G-eligible, treated 10H readiness as a sample size, and its verdicts were text fixed to this backup | `eligibility_10g` (funnel of 8 steps, by horizon); `readiness_10h` (7 coverage components with thresholds, blocking list, full Champion not implemented); verdicts computed from the data | `test_the_10g_funnel…`, `test_10h_readiness_blocks…`, `test_feasibility_is_computed_from_the_data…` | a backup after 20-12 is **not** automatically sufficient: it must pass the funnel and readiness; thresholds are a proposal for review |
| **P1-53** protocols | **Confirmed** | v1 called Wilson intervals plain intervals, used the normal approximation for a 1.5 % rate, mixed paired and independent designs, and fixed no split, reading date or guardrail threshold | nominal labels; `exact_mde_decrease`, `mcnemar_min_discordant`; `cluster_bootstrap` (item clusters; refused below 20 clusters); designs per step; frozen keyed holdout; embargo from availability (52 h); exploratory status; guardrail thresholds; denominators (§6) | `test_exact_power…`, `test_cluster_bootstrap…`, `test_the_holdout_split_is_frozen`, `test_selection_report…denominators` | no two-way (item × day) bootstrap: 13 days only; MDEs remain planning estimates |

**Final review (19:25 UTC):**

| Finding | Status | Correction | Tests |
|---|---|---|---|
| **P0-51b** effective baseline compatibility | **Confirmed** | `compat_7b` also checks the effective settings SHA-256, the engine and label windows, the temporal preflight here, and whether the settings were verified independently of the report; settings taken from the report header are circular → historical reference with a note; the manifest records `settings_source` | compatible only with every check; other effective settings, label window, engine window, failed preflight, circular settings → historical reference; tampered → invalid |
| **P0-52b** forecast eligibility | **Confirmed** | per-horizon funnel and readiness (no pooling); price, quantity, duration and temporal provenance consistent across forecast, recommendation, action and post; event semantics not assumed (both readings must agree); a listing open at the horizon decided later kept apart; uncertain sale time ineligible; precision target vs improvement size | `test_the_10g_funnel_is_per_horizon…` (12 synthetic decisions over 8 h / 24 h) and the per-horizon feasibility verdict |
| **P0-52c** fail-closed 10H | **Confirmed** | eligible opportunities as denominator; validated coverage only for components that exist; proxies apart; blocking reasons | `test_10h_stays_not_ready_with_superficially_complete_proxies`, `test_10h_fails_closed_even_when_every_flag_is_on` |

Residual: the 7B baseline can be bound only on a backup that records its settings; the chance's event semantics should be settled in the model's documentation before 10G; the readiness thresholds remain a proposal.

**Reproduction of every finding:** run the command of §10 on backup 20261213-130333; the axes, levels, compatibility verdicts, funnel and readiness are in `evidence_quality.json`, `baseline.json` and `feasibility.json`.

## 12. 10G eligibility and 10H readiness

**10G funnel, per horizon** (`eligibility_10g`; review P0-52b). Journal POST / OVERRIDE decisions made by the cutoff and imported by the availability time, step by step **for each chance horizon apart**:
1. a shown chance in [0, 1] with its horizon;
2. the action is the recommendation (POST at the recommended price);
3. quantity and duration consistent: action quantity = recommended quantity (when recorded), listing ≥ the horizon and = the recommended listing (when recorded);
4. temporal provenance: data computed ≤ published ≤ decision (and loaded in between when recorded);
5. exactly one linked post with the same price, quantity and listing;
6. mature at the chance's horizon (+24 h);
7. final outcome complete, exact or unique, and no conflict;
8. the predicted event decided.

**The predicted event.** The shown chance is the app's `c<h>` = `rec_prob_<h>h` (measured fill table, methodology 23): at the recommended price, for the usual stack, within h hours of a listing at least h long. The documentation does **not** establish whether it means every unit or at least one unit sold. Only observations on which both readings agree are eligible: no unit ever sold (0), or every unit sold with every sale mail received by h (1). A partial sale, or a sale whose mail arrived after h (a mail can lag its sale, PR 9 D-1), is **uncertain and ineligible**. A listing still open at h is decided later when it expires with no sale (`decided_after_horizon`), kept apart from `decided_at_horizon`.

**Targets, never pooled:** a precision target (a calibration rate within ±5 points at p 0.5, 95 %: 385 per horizon) and the size to detect a 5-point improvement (two-sided 5 %, power 80 %: 785 per horizon) are reported apart for each horizon. **Real copy: 0 decisions at every step and every horizon** (no journal in this backup).

**10H readiness, fail-closed** (`readiness_10h`; review P0-52c). The denominator is the **eligible opportunities** (journal opportunities with no conflicted decision). Validated coverage is given only for a component that exists; otherwise it is empty and blocks:

| Component | Threshold | Exists today | Proxy reported apart (never coverage) |
|---|---|---|---|
| opportunity identity | 95 % | yes (opportunity ids) | decisions with an opportunity id |
| Champion candidate | 95 % | **no**: the full Champion is not built | opportunities with a baseline price |
| Challenger candidate | 95 % | **no**: Challenger recommendations are not recorded | opportunities with an arms field (not a Challenger forecast) |
| economic outcome | 80 % | **no**: needs linked acquisition costs | opportunities with a complete linked outcome |
| acquisition cost | 80 % | **no**: FIFO estimates are not linked costs | sold units with a FIFO estimate |
| activity time | 80 % | **no**: coverage cannot be established | observed AH-open minutes |
| operational validation | 100 % | **no**: journal acceptance pending, VENDOR / DE unvalidated | opportunities with an unvalidated action |

These facts are constants in the code (`FULL_CHAMPION_IMPLEMENTED`, `CHALLENGER_FORECASTS_RECORDED`, `LINKED_ACQUISITION_COST`, `ACTIVITY_TIME_ESTABLISHED`, `JOURNAL_OPERATIONALLY_ACCEPTED`), changed only by the PR that builds or validates each one. A synthetic journal whose proxies are all 100 % stays **not ready**; with every flag on, it is still blocked by activity time. **Real copy: 0 eligible opportunities; not ready.**

## 13. The review's §9 questions (descriptive only, no model)

Among 388 clean binary full observations: 182 linked (heuristic-unique API link), 206 unlinked.

1. **How much of the imbalance does the gear mix explain?** Linked 31.3 % vs unlinked 73.3 % (gap −42 points). Within gear strata the gap is −35.7 points: the gear mix explains **15 %**.
2. **Does it remain within category and duration strata?** Yes: −33.0 points within gear × duration (21 % explained). In every commodity stratum the linked posts sell 34–48 points less (2 h 22 % vs 57 %; 8 h 33 % vs 81 %; 24 h 46 % vs 86 %).
3. **Missed sales: relist vs undercut.** 10 missed: 9 by the relist signal, 0 undercut, 1 the API called expired.
4. **Linked vs unlinked characteristics** (SMD): gear +0.70, high liquidity −0.56, 2 h duration −0.55, log price +0.43, 24 h −0.23, app/smart price −0.15, price vs lowest +0.13, quantity −0.05.
5. **Direction of calibration bias.** A yardstick built on API-linked posts would show a sell rate **far below** your posts' (31 % vs 54 %); a probability calibrated on it would be biased **downward**, and the bias is not removed by re-weighting gear or duration. The sold-only API cases (A3-06) push the other way; their net size is what 10D measures.
6. **Which experiments need confirmed API identity?** 10B (label part), 10E and 10F: they score the API's label against your own outcome on the same auction.
7. **Which can use mail-to-post outcomes alone?** 10C (deterministic), 10D (bias against your own full observations), 10G (shown chance vs your own outcome) and 10H (net gold per opportunity from mails and the ledger).

## 14. The review's new hypotheses

| Hypothesis | Evidence here | Status |
|---|---|---|
| Commodity turnover reduces API identifiability | commodity link share 38 % vs gear 73 %; linked commodities sell far less than unlinked ones in every duration | **Supported descriptively**; mechanism not shown |
| The calibration sample's composition explains part of the errors | composition (gear, duration) explains 15–21 % of the linked / unlinked gap | **Partially supported**: most of the gap is outcome-dependent linkability, not composition |
| The relist signal depends on item type, snapshot gap and closeness to expiry | 9 of 10 flags on commodities; the 9 wrong flags ended 1.5–5.0 h into the listing (8 h or 24 h), the right one at 8.3 h of 8 h | **Supported for type and closeness to expiry** (n = 10); snapshot gap **not measured** |
| Missed sales matter more than false sales | 10 / 52 vs 1 / 68 | **Supported** on heuristic links |
| An apparent calibration gain may vanish prospectively | the sample is exploratory and outcome-selected | **Not testable yet**; handled by the prospective confirmatory rule (§6) |
| The journal raises coverage but does not solve API identity | the journal links decisions to posts, not posts to API auctions (`api_identity` is independent of `journal_action`) | **Supported by design**; to be measured on a later backup |
| Deterministic fixes have value without detectable economics | 10B / 10C deterministic checks are possible now; no economic effect is detectable | **Supported** |

## 15. 10B preparation (prepared, not implemented, not activated)

* **Already available:** the PR 7B engine (`correctionimpact.py`, S1 reappear) measures where and how much A2-01 moves the statistics on a frozen copy; this PR provides the frozen baseline and the own-outcome yardstick.
* **Deterministic acceptance** (no sample): no API auction ends twice; sold ≤ listed; S0 with the flag off identical to the stored statistics (7B S0c); every changed row attributed to the correction (7B); no Data.lua change with the flag off.
* **Empirical part:** reported descriptively only (paired, same 68 negatives); no claim, since the exact test cannot detect any effect on this sample. It becomes testable only with confirmed API identity.
* **What a 10B PR would contain:** the flag (default off), the invariant tests, a 7B report on the latest backup, this tool's baseline on the same backup (compatible only if its settings are independently recorded), and the guardrail thresholds of §6. It would stay unmerged until review and would not be activated without a separate approval.
