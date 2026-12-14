# 20 — PR 10A: Experimental Readiness and Validation Baseline

Phase 0, 14-12-2026. Offline and read-only: `downloader/auction_forever/validationbaseline.py`, tests in `tests/test_validationbaseline.py`, methodology section 33. Nothing here changes a price, a setting, a statistic or anything in game, and no correction is activated. The baseline is built from **one backup (20261213-130333, market pve_horde, 01-12 → 13-12)**. Its findings are not generalized to other markets or periods.

## 1. Purpose and what this is not

The aim is a trustworthy yardstick before any statistical model or economic policy changes. A correction must be judged by what it improves, not by how much it changes the statistics. This PR therefore builds four things:

* the evidence a correction can be scored on (the validation dataset, with its grades);
* a frozen record of today's behaviour (the baseline);
* a measure of how far each evidence subset is from the whole (selection bias);
* a pre-registered protocol and a feasibility verdict for each planned step.

It does **not** apply a correction, fit a model, change a price, propose a stop-relisting rule, or claim an economic effect.

## 2. The validation dataset (`build_dataset`)

**Rows.** There is one row per own post up to the evaluation cutoff. That is the whole eligible universe of 430 posts, not a sample. Every row comes from one reconciliation at the common cutoff (`accounting.Book`, PR 9), with the outcome taken at the 168 h horizon (the final outcome: every listing has ended).

**Outcome kinds** (never merged):
* `full_sale`, `partial_sale`;
* `full_expiry`, `residual_expiry` (sold in part, the rest expired), `partial_expiry`;
* `cancellation`, `mixed`;
* `censored` (still listed at the cutoff), `unresolved` (past its listing time with no mail).

**Evidence grade** (mail side, one per post):

| Grade | Meaning | Real copy |
|---|---|---|
| `confirmed_identity` | every unit resolved by exact evidence (one id namespace, `ID_NAMESPACES_EQUIVALENT`) | **0** |
| `unique_mail` | every unit resolved, each mail tied to this post alone | 389 posts / 1,105 units |
| `ambiguous` | a unit without a mail while a mail could be this post's | 3 / 8 |
| `unresolved` | units past their listing time with no mail | 31 / 118 |
| `censored` | units still listed at the cutoff | 7 / 12 |

**API link** (`api_grade`). This is a second, independent axis: heuristic_unique / ambiguous / none / no_house, from `outcomes.api_links` over all 430 posts (PR 9 rules). Each linked row also carries the API's raw outcome, its cancellation signal, and the label the classifier gives (`api_label`: sold with a relist or undercut signal becomes cancelled). A heuristic link is never treated as confirmed identity: the level `L3_confirmed_identity` is empty.

**Journal.** Each row also records:
* the decision behind the post, its action, and whether the action is operationally unvalidated (VENDOR, DISENCHANT);
* its conflict state (`decisionjournal.decision_conflicts`). Conflicted rows have `clean = 0` and stay out of clean evaluation.

Decisions that are not posts are counted per action (`decisions_without_posts`).

**Binary observation** (`sold_all`): 1 for a full sale and 0 for a full non-sale, and only on `confirmed_identity` / `unique_mail` rows. A partial, censored or unresolved row is never a binary observation.

**Manifest** (`manifest.json`):
* inputs: the SHA-256 of every byte of the three backup files; the hashes of posts, mails and journal (`outcomes.inputs_hash`, `journal_hash`);
* code: the commit and the whole-package hash (`correctionimpact.code_hash`);
* parameters: the pairing parameters (`outcomes.PARAMS`), the accounting policy, and the statistics run with its settings hash and where those settings came from;
* the evaluation cutoff (the stored statistics' clock: production and evidence share one cutoff);
* the evidence vintage (newest import used) and the universe;
* the dataset's own SHA-256.

**Real copy:**
* dataset SHA-256 `29469b42…d552`, byte-identical on two runs (all five output files identical);
* about 90 s per run;
* the copy is made and deleted by the tool and never overlaps the backups.

## 3. The frozen baseline (`baseline.json`)

Two different things are kept apart.

* **Production behaviour:**
  * the stored statistics: 109,334 rows, SHA-256 `0b55e14b…`;
  * the Data.lua entries the addon reads: 54,436 rows, SHA-256 `018d6abc…`;
  * for the 177 item rows you posted, every stored value the protocols use: chances 8 h / 24 h, P25–P90, velocity, demand P50, ended auctions, auctions with a sale, sold units, recommended price and its chances, 8 h price, grade;
  * the API label mix of those items over the 14-day label window: sold 739,260; cancelled 653,215; unknown 661,173; expired 435,480.
* **Predefined Champion policy** (04 §4.6): the cheapest other auction minus 1 copper, replayed point in time by PR 7A, not production. The replay's report SHA-256, results SHA-256 and code are recorded, with its strict S0 summary: on 241 equivalent opportunities, observed minus Champion is +8.6 c per opportunity, 95 % interval −73 to +100 c; the simulator's accuracy is .84.
* **PR 7B correction impact:** report SHA-256 and header (the A2-01 baseline: S0c equal to the stored statistics up to rounding).
* **Sample sizes and exclusions:**
  * 430 posts; 389 full observations, all clean (0 conflicted);
  * excluded: censored 7, unresolved 31, ambiguous 3.

**Settings.** The backup does not record the settings of its statistics run (no `kpi_market_runs` row: it predates PR 6). The tool takes the settings PR 7B was given (`settings_source = pr7b_report_header`, hash `d93591ecd1c9`), and `--settings` overrides them.

## 4. Evidence quality and selection bias (`evidence_quality.json`)

**Coverage.** 90.5 % of posts are full observations. The unit sell-through is 74.8 % on resolved units, and between 67.1 % and 77.3 % if the 118 unresolved units were all unsold or all sold.

**Selection.** Each validation subset is compared with the whole universe by standardized mean difference (SMD; above 0.1 is noticeable, above 0.25 large):

| Subset | Posts | Share | Sell-through (full obs.) | Gear SMD | 2 h duration SMD | High-liquidity SMD | log price SMD |
|---|---|---|---|---|---|---|---|
| full observations | 389 | 90.5 % | 53.6 % [48.6, 58.5] | +0.01 | −0.06 | −0.01 | +0.04 |
| API heuristic-unique | 204 | 47.4 % | 31.3 % [25.0, 38.4] | **+0.32** | **−0.30** | −0.24 | +0.21 |
| binary API validation sample | 182 | 42.3 % | 31.3 % [25.0, 38.4] | **+0.34** | **−0.38** | **−0.25** | **+0.27** |

The full observations represent the universe well. **The sample on which the API labels can be validated does not.** It is gear-heavy, has fewer 2 h posts, has lower liquidity, and has a sell-through 22 points below the universe. Any API label accuracy measured on it describes that subset, not your posts in general.

**Gear vs commodities:**

| Segment | Posts | Full obs. | Sell-through | API-unique share | API false sales (decided negatives) | API missed sales (decided positives) |
|---|---|---|---|---|---|---|
| commodity | 311 | 279 | 60.6 % [54.7, 66.1] | 37.6 % | 0 / 37 | 8 / 29 (28 %) |
| gear | 119 | 109 | 35.8 % [27.4, 45.1] | 73.1 % | 1 / 31 | 2 / 23 |

**How the API label accuracy depends on the identity required** (`api_label_by_identity_level`):

| Level | Posts | Own negatives | API decided (sold / expired / cancelled) | False sales (classifier label) | Own positives decided | Missed sales |
|---|---|---|---|---|---|---|
| L0 API unique, mail evidence exact/unique | 183 | 125 | 68 | 1 (1.5 %, [0.3, 7.9]) | 52 | 10 (19 %, [10.8, 31.9]) |
| L1 + full observation | 182 | 125 | 68 | 1 | 52 | 10 |
| L2 + clean (no conflict) | 182 | 125 | 68 | 1 | 52 | 10 |
| L3 confirmed identity | 0 | 0 | — | — | — | — |

**Cancellation signal** (`cancel_signal_check`): of the 53 API "sold" endings on full observations, 10 carry a relist or undercut signal.
* 9 of those 10 are posts you **sold** (all mails say sold). The signal turns them into cancellations: wrong.
* 1 of the 10 is a post that expired. Its re-labelling is right: it is one of the two raw false sales of PR 9 (P0-48).
* The other raw false sale has no signal.

## 5. Clustering and feasibility (`feasibility.json`)

**Clustering:**
* 388 binary full observations: 279 commodity, 109 gear; 168 items; 13 days;
* sell rate 53.6 %;
* ICC by item **0.28** (design effect 1.37);
* ICC by day 0.05, which gives a design effect of **2.32** because a day holds about 30 posts. The larger effect is used (too few clusters for a two-way estimate);
* about 230 full observations a week in this period.

| Step | Correction | Kind | Verifiable now | Sample now | Precision / MDE (α .05, power .8) | Verdict |
|---|---|---|---|---|---|---|
| 10B | A2-01 reappearing auctions, phantom sales | deterministic, then empirical label effect | yes, mechanically (PR 7B: 29,751 re-opened rows) | 68 decided own negatives | false-sale rate 1.5 % [0.3, 7.9]; MDE 4.1 points | deterministic part now; label effect **not detectable** |
| 10C | duplicates, truth-set reconciliation, migration of old pairing consumers | deterministic | yes (PR 9 conservation, one pairing, legacy diffs explained) | 430 posts | equality on frozen inputs | **evaluable now, no statistical sample needed** |
| 10D | own-calibration selection bias (A3-06, A3-37) | empirical | as a bias estimate (§4) | 388 | MDE between two halves 21.6 points; 906 per group for 10 points (≈ 6 weeks) | bias measurable now; correction effect needs ≈ 6 weeks of posts |
| 10E | sale / cancellation / expiry labels | empirical | partly | 68 negatives, 52 positives (heuristic links) | false sale [0.3, 7.9] %, missed sale [10.8, 31.9] % | relist signal error measurable; unknown endings (57 of 125 negatives) **not identifiable** |
| 10F | global demand factors (sale check) | empirical | no | 120 | — | after 10B–10E only (its meaning changes with each) |
| 10G | probability recalibration | empirical | no | **0** journal decisions with a shown chance (this backup predates the journal) | — | **not evaluable**; collect prospectively |
| 10H | Champion–Challenger economics | economic | no | 388 | 04 §4.3: hundreds to thousands per arm | **not evaluable**; shadow mode and replay only |

The reference effect of 10 points is an **assumption**. The minimum effect worth acting on is the user's business choice (04 §4.3).

## 6. Pre-registered protocols (prepared, not implemented)

These rules are common to every protocol.

**Data and code:**
* the frozen dataset, manifest and baseline of this PR, or a new frozen baseline made by the same tool on a later backup (recorded, never silently replaced);
* one correction per run, behind its own flag, default off (04 §8.2);
* corrections cumulative S0 → S1 … in the order of 04 §8.1, plus leave-one-out.

**Separation:**
* items are split by a keyed hash: 20 % holdout, never used for fitting, selection or gating (04 §6.5);
* within the rest, walk-forward by day: fit or calibrate on days ≤ d, evaluate on days > d + embargo;
* embargo = the longest listing (24 h) + the sale-mail slack (2 h) + the maturity of an outcome (24 h) = 50 h.

**Censoring:** a row is used only if it is a full observation at its own cutoff. Censored, unresolved and ambiguous rows are reported as bounds (best / worst), never as failures.

**Uncertainty:**
* two-way cluster bootstrap (item, day), 2,000 draws, seed 20261214;
* Wilson intervals for single rates;
* every null result reported with its MDE.

**Decision rule:** a correction is proposed for production only if:
* its primary metric improves with an interval that excludes zero, on the holdout;
* no guardrail is breached;
* the deterministic checks pass.

A correction that merely changes statistics is not an improvement. No economic claim is made from Brier, ECE, label accuracy or exported prices.

**Activation:** each correction is a separate PR, separately reviewed and approved, with a 14-day guardrail observation period (07 §4). Rollback = its flag back to the default.

### 10B — A2-01 reappearing auctions and phantom sales
* **Hypothesis:** auctions that end and are seen again are counted as ended (and partly sold) twice; re-opening them reduces phantom sales in the labels, demand and probabilities.
* **Alternatives:**
  * the reappearance is an API artefact with no effect on own outcomes;
  * a genuine relist with the same id.
* **Population:** API auctions of the items in the statistics window; own posts with a heuristic-unique API link, for the label part.
* **Primary metric:**
  * deterministic: invariants (no auction ends twice; sold ≤ listed; S0r identical to S0 without the flag);
  * empirical: API false-sale rate on own full negatives (L2).
* **MDE now:** 4.1 points on a 1.5 % rate (68 negatives). Detecting a halving of the rate would need roughly 2,000 decided negatives. **Not feasible empirically**: it is judged on the deterministic invariants and the 7B impact (where and how much the statistics move), with no claim of label improvement.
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
* **Uncertainty:** cluster bootstrap.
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
* **Population:** journal decisions with a shown chance (`shown_chance`, PR 6) and a full outcome at the chance's horizon, censoring-aware.
* **Primary metric:** Brier and ECE by horizon on the holdout, against the identity map.
* **Feasibility:** **0** such decisions in this backup. Needs a later backup, after the journal's 7-day acceptance (20-12), and several hundred decisions per horizon (estimating a calibration error within ±5 points needs about 400 at p ≈ 0.5).
* **Guardrails:** promised vs achieved; share of decisions shown on stale data.

### 10H — Champion–Challenger economic experiments
* **Hypothesis:** a Challenger rule earns more net gold per eligible opportunity than the Champion.
* **Population:** journal opportunities (PR 8), not posts.
* **Primary metric:** net gold per eligible opportunity, including deposits lost and vendor / disenchant value once validated. INGPAH stays not computable until the counterfactual, cost and time coverage exist; the 07 §2 cash-flow proxy is reported alongside, labelled.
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
| Outcome-evidence uncertainty may dominate some corrections' effects | **Supported**: false-sale rate 1.5 % with interval 0.3–7.9 %; 57 of 125 negatives have no API ending |
| The 125 negatives shrink under stricter identity | **Contradicted at L1 / L2** (125 → 125: all are full, clean observations); **supported at L3** (0 with confirmed identity). Under the classifier's own label, the raw false sales are 1, not 2 (one carries the relist signal) |
| Results differ between commodities and gear | **Supported**: sell-through 60.6 % vs 35.8 %; API link coverage 38 % vs 73 %; missed sales concentrate in commodities (8 of 10) |
| Errors concentrate in particular liquidity cohorts | **Not evaluable here**: 354 of 430 posts are in the top liquidity quartile, so the cohorts do not separate; the stored chances are computed after the outcomes, so scoring them would leak |
| Existing evidence is insufficient for several changes | **Supported**: 10E (unknown endings), 10F, 10G and 10H are not evaluable now |

## 9. Findings, contradictory evidence and unanswered questions

**Findings** (this backup only):
1. The full observations are a faithful sample of the universe (all |SMD| < 0.07). The API-linkable subset is not: gear +0.34, 2 h posts −0.38, liquidity −0.25, sell-through 31 % vs 54 %.
2. The relist / undercut cancellation signal is wrong on 9 of 10 own posts it flagged. All 9 were sold, 8 of them commodities. This agrees with the earlier finding "relist wrong 8/10" (02).
3. Outcomes cluster strongly by item (ICC 0.28) and moderately by day; posts per day make the day effect the larger (×2.3).
4. No observation has confirmed in-game identity: every API validation is heuristic.
5. The backup predates the journal: 0 journal-linked posts. PR 6 / PR 8 observations remain operationally unvalidated and are not in this baseline.

**Contradictory evidence kept:**
* The API rarely calls a true non-sale a sale (1 of 68 decided). The bigger label error is the opposite: sales called cancellations.
* 10C needs no sample, so not every step is blocked by data.

**Unanswered:**
* whether the 9 flagged sales are relists that the API saw as the same auction id;
* how the API's picture gaps distribute around expiry times;
* the minimum effect worth acting on, per metric (a business choice);
* whether a later backup with the journal changes the selection picture.

## 10. Tests, reproduction, rollback, not in scope

* **Tests** (`tests/test_validationbaseline.py`, 14):
  * kinds and grades kept apart; ambiguous grade; conflicted evidence not clean; unvalidated journal actions;
  * the API link as a separate heuristic axis; independence of input order;
  * the selection report; the cancel-signal check and segments;
  * ICC, design effect, MDE and sample size; Wilson and SMD;
  * feasibility never forcing a conclusion;
  * the manifest bound to its inputs (new evidence, new hashes);
  * refusal to write over an output or inside the backups.
* **Reproduce:** `python -m auction_forever.validationbaseline <backups> 20261213-130333 --work <dir> --out <dir> --pit-report pit-report-real-20261213-v2.json --impact-report correction-impact-real-20261213-v3.json`. Outputs are in `/mnt/project-files/phase0/pr10a/`.
* **Rollback:** delete the module, its tests and this document; nothing else reads them.
* **Not in scope (kept):** pricing changes, activation of any correction, new models, stop-relisting, liquidation / inventory / capital optimisation, automatic trading, causal claims.
