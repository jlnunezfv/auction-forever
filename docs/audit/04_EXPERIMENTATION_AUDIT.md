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

### 4.3 Power (two-sided α 0.05, power 0.80)

* Sell rate 60 % → 70 %: **≈ 356 posts per arm** (agrees with Auditoría §05's ≈ 355); 374–641 per arm with clustering (m = 2–5 posts per item, ICC 0.05–0.2).
* Gear net gold per post (mean ≈ 0.18 g, SD 0.58–0.92 g from the user's gear history): MDE 0.23–0.36 g at 100 posts/arm, i.e. 126–200 % of the mean. A +20 % improvement needs ≈ 4,000–10,000 posts per arm.
* Materials: the back-tested +3.5 % effect needs ≈ 15,000–170,000 posts per arm with a gold-per-post metric.
* Expected volume: the backup holds 402 own posts in total; 14 days plausibly gives tens of posts per arm × type cell.

### 4.4 What the pilot *can* deliver by 27-12

1. Plumbing check: `abOld` delivered, posts paired, deposits recorded, both arms receive posts.
2. Variance components (SD of net per post, ICC by item) to size a real test.
3. A guardrail: gross harm (e.g. new arm deposits lost per post > 2× old with non-overlapping cluster-bootstrap intervals).
4. A descriptive table with cluster-robust intervals and the label **"pilot — underpowered, not a decision"**.

### 4.5 Recommendation (no code change before approval)

* Keep it running to 27-12 as a pilot (stopping now loses the plumbing check; changing it now re-labels history).
* Immediately (non-economic, approved scope of Phase 0 PRs): log the arm and the decision for every opportunity (Decision Journal v2, 06), and show "pilot" in Checks.
* After 27-12: decide with the user whether to (a) run a proper gear test with opportunity-level logging and a pre-registered rule, (b) evaluate the wall rule in **shadow mode** first (compute both prices for every commodity post, log, no action), because its expected effect (+3.5 %) is far below what an A/B can detect.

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
