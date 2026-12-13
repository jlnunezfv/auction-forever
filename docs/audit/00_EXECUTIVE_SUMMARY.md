# 00 — Executive Summary: Phase 0 Stabilization Audit

Auction Forever (app + Scanner 1.8.0 + Price Broker Forever 2.4.0), audited 12–13 December 2026.

## How the audit was done

* Both context documents (the technical report and the external "Auditoría integral") were read in full and treated as claims to check, not as facts. 01 §7 lists where they are wrong or out of date.
* Five specialist code reviews (pricing chain; sales inference and data; evaluation and experiments; buy/craft/portfolio; addons in game) produced 204 findings with file, function and lines (`specialist/`). The lead re-verified every P0/P1 finding in code and, where possible, in data, and overruled four (01 §8).
* All automated checks were run: 450 app tests, 199 addon tests, ruff, mypy, coverage 85 %.
* Real data was analysed **only on read-only backup copies** (`*-20261212-121944.db`, immutable mode); the live databases were never opened. A new read-only tool, `dataquality.py`, makes the data checks repeatable.
* No in-game test was executed (none can be run from here); 64 test cases are written for the player (05), all "Not executed".
* Nothing was merged, no economic rule was changed, no database was modified.

## The team (12 roles) and where they disagreed

CPO, statistician, quant/microstructure, game theory, operations research, econometrician/causal, data engineer, software architect, WoW addon expert (Forever ≠ Retail), QA/reliability, portfolio/risk, UX. Recorded disagreements:

1. **Rules A/B**: statistician and econometrician wanted to stop it (cannot conclude); CPO and quant to keep it as a pilot to 27-12 (plumbing and variance). *Decision: keep, label as pilot, do not act on its result* (04 §7).
2. **Where pricing logic lives**: architect wanted one Python implementation; addon expert keeps the final decision in Lua because only the game sees the live book. *Decision: Lua decides, Python keeps a reference implementation for replay, contract tests feed both* (08 §7).
3. **Wall rule exploitability**: game theory says a competitor can bait it; quant says the P75 cap limits it. *Unresolved; measure in shadow mode.*
4. **286 settings**: CPO wants fewer; statistician wants auditability. *Decision: keep, group under "Advanced" later.*
5. **Sale-check factor**: data engineer would delete it; statistician would recompute it with weights and an interval. *Decision: default off until recomputed (needs approval).*
6. **Reloads in the ledger** (lead overrule of A4-35): the specialist estimated a 6× error in hours; the data shows ≈ 21 %.

## Answers to the fifteen questions

**1. How much can the system be trusted today?**
The data pipeline is operational (99.1 % of hourly snapshots, 1 % job failures after 03-12), and the commodity selling path works: own commodity posts sold 74 % (2 h) to 99 % (24 h). But most of what the app *says* rests on inferred labels: half of all ended auctions are labelled probabilistically (unknown, relist, undercut), and checked against the user's own posts these labels are often wrong (relist 8/10 wrong, unknown weight 0.33 vs 2/48 observed). The shown chances under-promise by 2–20 points, so they are conservative. **Trust the commodity prices; treat the probabilities, gear advice, flips and backtests as unvalidated.**

**2. Which features have proven economic value?**
Only one with L1 evidence: Smart selling of commodities at cheapest − 1c through Price Broker (11 §3: 53.69 g net in 60 days, 74 % sell-through). The gold ledger and mail import are proven *as accounting* (97.7 % agreement), not as gold makers. No feature has a measured *incremental* gain over a simple baseline, because no baseline is logged.

**3. Which features are sophisticated without demonstrated value?**
The gold-per-hour objective and its A/B (no treatment in Smart mode), the sellplan dynamic program (never exported), flips with Kalman z-scores, half-life, FDR, Kelly and CVaR (random walks pass the gate; 2 real buys), the hidden-flow factor, the material risk model (validation exists only as text), and the settings backtest (compares identical policies).

**4. Which errors can lose gold today?**
Confirmed: Broker Buy never lowers the unit cap of flip and buy-list entries, so the same flip can be bought again (A5-01); the gear plan uses a 5 % cut on neutral houses (15 %) and values unsold items at zero, so it sends to vendor too early (A1-12, A1-10); the SELL line shows a hard-coded 80 % chance (A1-02), which can mislead a manual price. Potential, to be confirmed in game: commodity buys checked on the average quote price and not capped by quantity (A5-02), re-quotes ignored (A5-03), a confirmed post reusing a bag slot captured up to 120 s earlier (A5-06), the game's confirmation popup overwritten (A5-07).

**5. Which data are unreliable?**
Unknown endings counted as sales (≈ 34 % of model demand), the relist rule, the sale-check factor (1.42 applied market-wide; ≈ 0.85 when recomputed), 20,369 phantom sales from auctions that reappear, own "API-seen" cases that are only ever sold, session hours (−21 %), buy sources (all purchases become "buy tab"), item classes (42 % missing), and auction ids on quick consecutive posts (LIFO). Fast sales are invisible: ≈ 72 % of the player's own sales never appear in an hourly snapshot.

**6. What should be simplified?**
One price rule per item type with one shown chance for the final price; one carry/wait cost instead of four; one residual value instead of six; one post↔mail pairing instead of two; settings grouped so that ≈ 15 are player-facing.

**7. What should be kept?**
The download/statistics/import architecture with sandboxed publish; Smart commodity selling; mail and ledger import; the Lua mock test harness; Checks of the method (with corrected labels); the in-game scanner; the recommendation journal (as the app-side half of the Decision Journal).

**8. What should be replaced or retired?**
Retire `pricing.py` and the old objective A/B; hide `sellplan.py` output; freeze flips until a null-simulation test passes; replace the A/B "net per post" metric with value per opportunity; replace the hash-derived arm with an arm logged at decision time. No production pricing algorithm is replaced by this audit.

**9. What must be validated in game?**
The 64 cases of 05. Critical go/no-go list: S-12 and S-14 (confirmation dialog and bag slot), B-01, B-03, B-05, B-07 (buy guards), I-03 (real Data.lua loads within the constant limit).

**10. What should start being measured now?**
Every decision, not only posts: opportunity, candidates, shown chance, reason, arm, action, outcome (Decision Journal v2, 06). AH-active time per character. Buy source. Label quality per evidence level on each backup (`dataquality.py`).

**11. What is the North Star and can it be computed?**
Incremental Net Gold per Active Player Hour (07). Not yet: it needs the journal's baseline candidate, AH-active time and cost of goods. A cash proxy exists (0.27–0.35 g per hour) and is **not** incremental.

**12. Is the rules A/B due on 27-12 valid?**
No. It is a pilot: it needs ≈ 356 posts per arm for a 10-point sell-rate difference and will have tens; the metric conditions on posting; the arm is not stored. Read it descriptively only (04 §4).

**13. What are the ten most valuable improvements?**
1 Broker Buy unit cap (A5-01). 2 Read-only diagnostics in the addons. 3 FIFO auction id (A5-04). 4 Honest SELL line (A1-02). 5 Backups that never drop good copies + restore test (A5-15, A2-32). 6 Ledger sessions and buy source (A4-35, A4-17). 7 Backtest floor order (A3-14). 8 Decision Journal v2. 9 Sale-check factor off until recomputed (approval). 10 Own results without sold-only cases (approval).

**14. In what exact order should PRs be made?**
PR 1 this audit + `dataquality.py`; PR 2 diagnostics; PR 3 Broker Buy safety; PR 4 truthful records and display; PR 5 measurement integrity; PRs 6–9 Decision Journal v2; then E1–E7, one economic rule at a time with approval (10).

**15. What are the pending risks?**
SavedVariables and Data.lua growth towards Lua's 262,143-constant limit (27 % used); untested restore; addon behaviour that mocks cannot prove (event order, taint, quotes); the rules A/B result being read as a decision; the ≈ 13-day history window (309.9 h of snapshots) (short for any seasonal or weekly effect); the analysis used a backup from before PRs #91–#96, so the newest rules have no data yet.

## Consolidated team recommendation

Stop adding features for one stage. First make the tool safe and honest (PRs 2–5: diagnostics, buy guard, auction ids, truthful chance, backups, ledger, backtest order), then make every decision measurable (PRs 6–9), then correct the known data biases one at a time with the user's approval and a fixed reading (E1–E7). Keep Smart commodity selling as the baseline everything must beat.

**Alternatives discarded:** replacing the pricing engine now (no ground truth to show a new one is better); stopping the rules A/B today (loses its only useful outputs); a big-bang fix of all data biases (cannot attribute effects); deleting the hard-coded factors immediately (changes displayed chances everywhere without a reading); a cloud move or Retail version (out of scope).

**First five PRs:** 1 audit + read-only data-quality tool (this PR, not merged); 2 read-only diagnostics; 3 Broker Buy safety; 4 truthful records and display; 5 measurement integrity. Details and exit criteria in 10.

**Approval needed from the user:** (a) the roadmap order; (b) each of E1–E7 individually when its turn comes; (c) the in-game sessions of 05, executed by the player.

## Document map

| File | Content |
|---|---|
| 01_TECHNICAL_AUDIT.md | architecture, functional status, verified defect register, tech debt, test results, corrections to context docs |
| 02_DATA_QUALITY_REPORT.md | quantitative data quality, evidence levels L1–L4, biases, schema proposal |
| 03_MODEL_INVENTORY.md | 30 models with 13 attributes and a recommendation each |
| 04_EXPERIMENTATION_AUDIT.md | backtest and both A/B tests; power; common evaluation framework; baselines |
| 05_IN_GAME_TEST_PLAN.md | 64 manual cases in 6 sessions, diagnostics |
| 06_DECISION_JOURNAL_V2_DESIGN.md | design only: contract, schema, reconciliation, retention, tests, PR split |
| 07_METRICS_FRAMEWORK.md | North Star, secondary metrics, guardrails, instrumentation |
| 08_DEVELOPMENT_FRAMEWORK.md | change types, gates 0–6, review matrix, definition of done, proposed CLAUDE.md text |
| 09_PRIORITIZED_BACKLOG.md | 39 items with severity, impact, effort, confidence, risk, dependencies, P0–P3 |
| 10_IMPLEMENTATION_ROADMAP.md | stages A–D, PR order, exit criteria |
| 11_BASELINE_REPORT.md | the numbers before any fix |
| specialist/ | five detailed specialist reports (204 findings) |
| evidence/ | throwaway scripts and queries used for the evidence |
