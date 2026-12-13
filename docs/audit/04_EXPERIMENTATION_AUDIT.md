# 04 — Experimentation and Backtesting Audit

Phase 0 audit, 13-12-2026. Detailed evidence: `specialist/A3_EVALUATION_AND_EXPERIMENTS.md` (45 findings, power and peeking simulations in `evidence/power.py`, `peek.py`, hash tests in `hash.py`, `hash2.py`).

## 1. Verdict in one paragraph

The project has three evaluation devices: the settings **backtest** (T5), the **old objective A/B** (20 % arm B, since 05-12) and the **new rules A/B** (wall rule + gear plan vs old rules, 50 %, 14 days, since 12-12 ≈ 13:00). None of them can today establish that a rule earns more gold. The backtest runs the "current settings" variant without the reserve floor (confirmed in data: identical rows to "no floor"), replays the Python engine instead of the deployed Lua policy, and uses look-ahead inputs. The objective A/B has almost no treatment in Smart mode. The rules A/B is **a pilot**: its metric conditions on posting, the arm is not logged, the decision rule is not implemented, and it has roughly one tenth of the sample it needs. The result due ≈ 27-12-2026 must be read descriptively.

## 2. Settings backtest (T5)

| # | Finding | Class | Evidence |
|---|---|---|---|
| A3-14 | "current settings" runs without the reserve floor: `backtest.run` is called (`analysis.py:703-707`) before `reserve_price` is computed (`:777`) | CD | `kpi_checks` on the backup: "current settings" = "no floor" = 131 cases, .5115, 3,742.83 |
| A3-17 | Replays the Python engine, not Lua (wall, gear plan, Wait, craft floor, cheapest − 1c) | CMW | code |
| A3-15 / A3-23 | Look-ahead: today's P50, today's demand scale (sale-check, miss rate), today's active items | CMW | code |
| A3-16 | Labels are inferred (L2+L3) by the same inference the engine uses → circular | CMW | code |
| A3-18 | Replayed moments are survivors | CMW | code |
| A3-19 | Wait/unsold valued with arbitrary constants; best variant chosen on the same data | CMW | code |

**Consequence:** Reconfigure (`reconfigure.py`) can change settings from readings that compare identical policies. Until fixed, the backtest is a smoke test, not evidence.

## 3. Old objective A/B (backtest.ab_arm)

* Assignment: hash of `item:ISO-week`, 20 % arm B (objective 0), re-drawn weekly (A3-13).
* Treatment only changes the app's `rec`; in Smart mode the posted price is cheapest − 1c in both arms (A1-24). Treatment contrast ≈ 0.
* Arm sizes on the backup: A 243, B 70 cases. "gold per hour" omits deposits although documented as net (A3-12). Green when |z| ≥ 2 at any look → ≈ 28 % false positives by simulation (A3-11).
* **Recommendation: stop it** (it adds noise and interferes with the rules A/B as an unplanned 2×2 factorial, A3-07).

## 4. New rules A/B (rulesab.py, PB 2.4.0) — pilot

### 4.1 Design as implemented

Unit (item, suffix); `crc32("item:suffix:began") < share`; 50 % old for 14 days; old arm (`abOld=1` in Data.lua) skips `GearPlan` and `WallPrice`; everything else is shared. Per post the addon logs price, deposit, mode, lowest, auction id, **not** the arm, the rule that fired, nor the decision when nothing is posted (Vendor/Disenchant/Wait). Analysis re-derives the arm from the hash at read time; rows are rewritten each run.

### 4.2 Why it cannot conclude

| Issue | Finding | Effect |
|---|---|---|
| Metric "net per post" conditions on a post-treatment decision; non-posted opportunities not logged | A3-01 | biased comparison, direction unidentified |
| Arm not stored; re-derived from mutable settings | A3-03 | history re-labelled silently by any change of SHARE/DAYS/start |
| Documented rule ("2 margins for the whole test, ≥ 30 posts") not implemented; no SE shown; no history | A3-02 | no decision rule exists in code |
| Reposts and same-item posts treated as independent | A3-04 | CIs too narrow |
| Own API-seen sales enter as sold-only cases | A3-06 | sell rate ↑ in both arms |
| Undercut/flip/typed-price posts included; materials identical across arms unless the wall fires | A3-08 | dilution |
| CRC32 is affine: systematic alternation, predictable | A3-10 | variance formula not exact; no bias by itself |
| Old objective A/B crossed with it | A3-07 | unplanned factorial |

### 4.3 Sample size depends on the metric (no universal number)

The figure "≈ 356 posts per arm" (also in Auditoría §05) is only the size for one specific question: a sell-rate difference of 60 % → 70 %. It is **not** the size of a test of economic value, and the decision metric is economic (§6): net gold per eligible opportunity, against the Champion. The size per arm is

`n = 2 (z₀.₉₇₅ + z₀.₈₀)² σ² DEFF / δ²`, with `DEFF = 1 + (m − 1) ICC` for m opportunities per item, and σ replaced by `σ √(1 − ρ)` in a paired/crossover design (same item in both arms on alternating days, within-item correlation ρ).

Inputs that must be **measured, not assumed**, before a real test is planned: σ of the metric (from the pilot and the Decision Journal), ICC by item and by day, opportunities per item m, and δ, the minimum effect worth the player's time (a business decision, not a statistical one). The table below (`evidence/sample_size.py`) uses the best assumptions available today (gear σ from the user's own gear history; commodity σ assumed) to show the order of magnitude:

| Metric | Mean | SD | Effect (rel.) | m | ICC | n per arm (independent) | n per arm (clustered) | Paired, rho 0.5 | Note |
|---|---|---|---|---|---|---|---|---|---|
| Commodity: net gold per opportunity / (qty x P50) | 0.8 | 0.3 | 3.5% | 5 | 0.1 | 1,803 | 2,523 | 1,262 | backtested wall effect +3.5 % |
| Commodity: same, sigma 0.50 | 0.8 | 0.5 | 3.5% | 5 | 0.1 | 5,006 | 7,008 | 3,504 |  |
| Commodity: same, effect +10 % | 0.8 | 0.3 | 10.0% | 5 | 0.1 | 221 | 310 | 155 |  |
| Gear: net gold per opportunity (g) | 0.18 | 0.58 | 20.0% | 3 | 0.1 | 4,075 | 4,890 | 2,445 | own gear history, CV low |
| Gear: same, sigma 0.92 | 0.18 | 0.92 | 20.0% | 3 | 0.1 | 10,252 | 12,303 | 6,152 | CV high |
| Gear: same, effect +50 % | 0.18 | 0.75 | 50.0% | 3 | 0.1 | 1,091 | 1,309 | 655 |  |
| Gear: deposits lost per opportunity (g) | 0.085 | 0.12 | 30.0% | 3 | 0.1 | 348 | 418 | 209 | guardrail, -30 % |

Reference only (sell rate 60 % -> 70 %): 354 per arm

Reading:

* A material rule whose expected gain is the back-tested +3.5 % needs **≈ 1,300–7,000 opportunities per arm**; at the observed volume (tens of material posts per week) that is months. Such a rule is evaluated in **shadow mode** (both prices computed and logged on every opportunity, the Champion posted) plus offline replay, not by an A/B.
* A gear rule needs ≈ 650–1,300 opportunities per arm even for a +50 % effect, because net gold per gear post is very noisy. Paired designs halve the size.
* Guardrails are cheaper to monitor than value: a 30 % change in deposits lost per gear opportunity needs ≈ 200–420 per arm.
* Expected volume: the backup holds 402 own posts in total; 14 days plausibly gives tens of posts per arm × type cell. The running rules A/B therefore stays a **descriptive pilot** whose main output is σ, ICC and m for this calculation.

### 4.4 What the pilot *can* deliver by 27-12

1. Plumbing check: `abOld` delivered, posts paired, deposits recorded, both arms receive posts.
2. Variance components (SD of net per post, ICC by item) to size a real test.
3. A guardrail: gross harm (e.g. new arm deposits lost per post > 2× old with non-overlapping cluster-bootstrap intervals).
4. A descriptive table with cluster-robust intervals and the label **"pilot — underpowered, not a decision"**.

### 4.5 Recommendation (no code change before approval)

* Keep it running to 27-12 as a pilot (stopping now loses the plumbing check; changing it now re-labels history).
* Immediately (non-economic, approved scope of Phase 0 PRs): log the arm and the decision for every opportunity (Decision Journal v2, 06), and show "pilot" in Checks.
* After 27-12: decide with the user whether to (a) run a proper gear test with opportunity-level logging and a pre-registered rule, (b) evaluate the wall rule in **shadow mode** first (compute both prices for every commodity post, log, no action), because its expected effect (+3.5 %) is far below what an A/B can detect.

### 4.6 Champion and Challengers

* **Champion (baseline in production):** commodities at cheapest − minimum valid decrement (1 copper unless S-19/A1-27 show a larger step on the client), as Smart does today; gear at max(vendor, disenchant net of cut, AH at cheapest same-suffix − 1c). The Champion has favourable *absolute* evidence (74–99 % commodity sell-through, 11 §3) but **no evidence of incremental value** over alternatives, because none has been compared on the same opportunities.
* **Challengers:** wall rule, gear plan by suffix, fill-table chances, reserve/Wait rules, craft floor. Each is compared with the Champion on **real economic outcome per eligible opportunity** (net gold including vendor/DE value and inventory still held at the horizon), never only on sell-through or profit per post.
* **Shadow mode (approved 13-12-2026 for the wall rule):** both the Champion's and the Challenger's price are computed and logged on every eligible opportunity; only the Champion is posted. Shadow output is **estimated counterfactual evidence** (what the Challenger *would* have earned, inferred from the book and later sales); the Champion's results are **observed economic outcomes**. Reports keep the two in separate columns with their evidence level, and no strategy is declared superior from simulated or counterfactual results alone.
* **Evidence ladder for a Challenger:** (1) shadow log shows where it differs from the Champion and by how much; (2) offline point-in-time replay of both on the same history; (3) prospective test sized by §4.3, only if (1)–(2) show an effect large enough to be detectable; (4) promotion to Champion only on **observed** outcomes, with an interval that excludes zero and no guardrail breach.

## 5. Calibration, holdout and "promised vs achieved"

| # | Finding | Fix |
|---|---|---|
| A3-20 | Market labels mark "expired before horizon" as not sold; own labels treat it as censored | one censoring rule |
| A3-21 / A3-22 | Own test-period cases enter training; one holdout used for selection, gating, reporting and grading | embargo ≥ 24 h + listing; separate final block |
| A3-27 | Promise check uses a map fitted including the posts it scores; scores the 8 h `rec` chance, not the chance shown | score the journal's shown chance |
| A3-31 | Fill-table, gear, wall and matrisk validation numbers exist only as text | reproducible scripts in repo |
| A3-37 | Cancelled gear posts counted as failures | treat as censored |

Observed on the backup (own posts, `kpi_checks`): promised 2 h .19 → achieved .21; 8 h .41 → .49 (297 cases); 24 h .69 → .89; journal 8 h (16 cases) .465 → .81. The app **under-promises**, consistently, by 2–20 points — the shown chances are conservative, not optimistic.

## 6. Common evaluation framework (adopted proposal)

1. **Unit = opportunity**, not post: every eligible item the player looked at, with all candidate rules' outputs and the decision (POST / WAIT / VENDOR / DISENCHANT / SKIP / OVERRIDE). Implemented by the Decision Journal v2 (06).
2. **Baselines, always reported**:
   * Commodities: whole stack at **cheapest − minimum valid decrement** (1 copper on Forever commodity listings unless the in-game test S-19 shows otherwise), 24 h, repost on expiry.
   * Gear: **max(vendor, disenchant value net of cut, AH at cheapest same-suffix − 1c with EV from a mailbox-calibrated rate minus deposit)**; vendor and disenchant are arms, not missing data.
   * Hold (do nothing) with inventory valued at one common liquidation rule.
3. **Point-in-time replay** of the *deployed* policy (Lua rules, or a single shared implementation), reading only snapshots ≤ decision time. Invariance test: truncating the DB at decision time does not change any replayed decision.
4. **Walk-forward with embargo** (≥ max horizon + listing duration); a frozen final block reported once per model version.
5. **Independent holdout** of 20 % of items with a keyed hash, untouched by Reconfigure.
6. **Shadow mode** before any A/B.
7. **Prospective experiments**: pre-registered protocol (01 metric, unit, strata, arm stored at decision, fixed analysis date or proper sequential design, ITT primary).
8. **Uncertainty**: two-way cluster bootstrap (item, day) for every metric; MDE reported with every null.
9. **Guardrails**: deposits lost/day, unsold inventory value, time to sell.
10. **Calibration track** on own posts first (L1), market replays secondary and labelled with their evidence level.

## 7. Specialist disagreement recorded

* Statistician / econometrician: stop the rules A/B now because it cannot conclude. **Quant / CPO**: keep it to 27-12 as a pilot, because its only real outputs (plumbing check, variance) need the full window and stopping costs nothing extra to learn. *Team decision: keep as pilot, label it, do not act on its result.*
* Game-theory specialist: the wall rule is exploitable by a competitor who places a bait wall; quant: P75 cap limits it. *Unresolved; measured in shadow mode.*

## 8. Order of the data-bias corrections and the offline replay that measures each one

### 8.1 Order (revised after the user's review)

| Step | Correction | Findings | Why here |
|---|---|---|---|
| 1 | Reappearing auctions and phantom sales | A2-01 | Mechanical (the same auction id comes back); needs no yardstick; 20,369 rows |
| 2 | Duplicates and reconciliation of the truth set | A5-04, A2-23, A2-24, A2-28, A3-28 | Own posts paired to mails are the L1 yardstick for every later step; LIFO ids, unpaired suffix mails and two pairing rules distort it |
| 3 | Selection bias in own-auction calibration | A3-06, A3-37 | The sold-only API cases and cancellations-as-failures bias the same yardstick; must be clean **before** labels are re-weighted from it |
| 4 | Sale, cancellation and expiry labels | A2-02, A2-06, A2-07, A2-08, A2-09, A2-14 | Unknown weights and the relist rule are re-estimated on the clean yardstick (today: relist 8/10 wrong, unknown 2/48 sold) |
| 5 | Global demand correction factors | A2-03, A2-04, A2-05, A2-17 | The sale-check factor is a ratio of true to counted sales; it is only meaningful once steps 1–4 changed what "counted" means (1.42 stored vs ≈ 0.85 recomputed today) |
| 6 | Probability recalibration | A3-20, A3-21, A3-22, A3-27 | Calibration maps absorb every upstream bias; refit last, with one censoring rule and an embargo |

The user's proposed order put labels (4) before own-calibration selection (3); steps 3 and 4 are swapped here because step 4 estimates its weights from the own outcomes that step 3 corrects.

### 8.2 Offline replay (reproducible, one correction at a time)

Purpose: measure the separate effect of each step before anything reaches production. Implemented in roadmap PR 7 (point-in-time backtesting), on backups only.

1. **Inputs fixed**: one backup stamp, a fixed `now`, the code commit, the settings file; all recorded in the report header.
2. **Each correction behind its own flag** in `tuning.py`, default off (old behaviour). Production stays unchanged until the user approves switching one flag.
3. **Cumulative runs** S0 (today) → S1 → … → S6 in the order of 8.1, plus a leave-one-out run for each step, in a sandbox copy (`sandbox.open_sandbox`, as in the statistics benchmark recipe), splitting items in quarters to fit the device's 180 s limit.
4. **Outputs compared per step**: label mix by evidence level; per-item demand, P25–P90, chances at 2/8/24 h, `rec`, Wait flags and the Data.lua fields the addon reads (count of items whose exported price or decision changes, and by how much).
5. **Scored against L1 truth**: own posts with a game id or a unique pairing — label accuracy table (as 02 §3.1), Brier and ECE of the chances with censoring, promised vs achieved; two-way cluster bootstrap intervals.
6. **Report**: one table per step with Δ outputs and Δ scores; a step whose score does not improve (interval includes zero) is not proposed for production.
7. **Production**: one flag at a time, each with its own approval and a 14-day guardrail watch (07 §4).
