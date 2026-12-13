# 08 — Development Framework

Phase 0 audit, 13-12-2026. A permanent way of working for every future change. To be copied into `CLAUDE.md` (or an equivalent contributor guide) **after** the user approves it; this PR does not edit `CLAUDE.md`.

## 1. Principles

1. Simplicity first: a rule that cannot beat the baseline on measured outcomes is removed, not tuned.
2. Measure before optimising: no economic change without a metric, a baseline and a way to read the result.
3. A Challenger must beat the Champion (cheapest − minimum step; 04 §4.6) on real economic value per eligible opportunity, not on sell-through or profit per post.
4. Real outcomes over inferred ones: L1 evidence (own posts and mails) decides; L3 inference informs.
5. One economic rule changes at a time, behind a setting, reversible.
6. Player time counts as much as gold (North Star per active hour, 07).
7. Reliability before features: no new feature while a P0 defect is open in the same area.

## 2. Change types

| Type | Examples | Economic? |
|---|---|---|
| T1 Docs / tests only | methodology text, new tests | no |
| T2 Diagnostics / read-only tools | `/pbf diag`, `dataquality.py` | no |
| T3 Reliability / data integrity | backups, imports, atomic writes, pairing | no (but may change measured numbers) |
| T4 Display | shown chance, labels, Checks page | no (but changes what the player believes) |
| T3c Correctness fix of a confirmed defect | a guard that does not guard, a wrong game fact (AH cut), a probability shown for a price it was not computed for, backups that destroy good copies | no: regression + integration tests, **no A/B**; closed only after the in-game case passes when game mechanics are uncertain |
| T5 Economic rule | prices, floors, Wait, gear strategy, wall rule, demand factors, label rules, predictive models | **yes**: behind a flag defaulting to today, offline replay first, one at a time, user approval |
| T6 Experiment | A/B, shadow mode | yes (assignment) |
| T7 Schema / contract | migrations, Data.lua / SavedVariables fields | no, but high risk |

## 2b. Acceptance criteria by kind of change (user decision, 13-12-2026)

| Kind | Examples | Accepted when |
|---|---|---|
| **Correctness fix** (T3c, and data-integrity fixes) | buy limits, AH cut by market, no unestimated probability, backups, phantom sales from reappearing auctions, duplicate pairing | The defect is demonstrated (code path, data or in-game case), a regression test fails before and passes after, integration tests pass, and the in-game case passes where game mechanics are uncertain. **It does not need a statistically significant predictive or economic improvement.** If it feeds models (e.g. A2-01), it ships behind a flag and its offline replay is reported for transparency, not as a gate |
| **Statistical improvement** | recalibration, censoring rule, embargo, unknown weights, automated parameter fitting | Out-of-sample improvement on L1 truth (Brier/ECE/log-loss) with a two-way cluster-bootstrap interval excluding zero, no regression on any guardrail, point-in-time replay clean |
| **Economic strategy change** (T5/T6) | wall rule, gear plan, Wait/reserve rules, craft floor, flips | Demonstrated value against the **Champion** on **observed** net gold per eligible opportunity (04 §4.6), sized per 04 §4.3, with guardrails; shadow or simulated evidence only qualifies it for a test, never for promotion |

## 3. Gates

| Gate | Name | Required for | Pass criteria |
|---|---|---|---|
| **0** | Problem and approval | T5, T6, T7 (T3c: problem statement only, no approval of the strategy needed) | Written problem statement with evidence (file:line, data query, or in-game test), expected effect and how it will be measured; **explicit user approval** for T5/T6 |
| **1** | Design review | T3–T7 | Specialists per §4 sign off; disagreements recorded in the PR |
| **2** | Baseline and metric | T5, T6 | Baseline computed on current data; primary metric, guardrails, MDE and analysis date written before coding |
| **3** | Tests | all code | New unit tests for the change; regression test for every fixed defect; full app + addon suites green; ruff + mypy clean; Lua contract tests updated for T7 |
| **4** | Offline validation | T5, T6 | Point-in-time replay of the *deployed* policy, walk-forward with embargo, cluster-bootstrap intervals; or shadow-mode log for ≥ 7 days |
| **5** | In-game verification | anything touching addons | Relevant cases of 05 executed by the player and recorded (Actual + Pass/Fail); never assumed |
| **6** | Post-release monitoring | T5, T6, T7 | Guardrails watched for 14 days; result written back to the PR / docs; rollback if a guardrail is breached |

## 4. Who reviews what (the twelve roles)

| Role | T1 | T2 | T3 | T4 | T5 | T6 | T7 |
|---|---|---|---|---|---|---|---|
| CPO (value, scope) | | | | ✓ | ✓ | ✓ | |
| Statistician | | | | ✓ | ✓ | ✓ | |
| Quant / microstructure | | | | | ✓ | ✓ | |
| Game theory | | | | | ✓ (competitor response) | | |
| Operations research | | | | | ✓ (optimisers) | | |
| Econometrician / causal | | | | | | ✓ | |
| Data engineer | | ✓ | ✓ | | | ✓ | ✓ |
| Software architect | | ✓ | ✓ | | ✓ | | ✓ |
| WoW addon expert (Forever ≠ Retail) | | ✓ (addon) | ✓ (addon) | ✓ (addon) | ✓ | ✓ | ✓ |
| QA / reliability | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| Portfolio / risk | | | | | ✓ (buy, craft, capital) | ✓ | |
| UX | | | | ✓ | ✓ (how it is shown) | | |

## 5. Definition of done

* Code, tests, `methodology.py` "Formulas & methodology" section and Settings updated together (standing project rule).
* Every new behaviour setting is configurable in Settings with its default documented.
* Every addon change keeps the one-line load message with version and data status (standing rule).
* Every number shown to the player says whether it is measured or estimated.
* No `print` of `config.json`; no credentials in logs, tests or docs.
* Data analysis only on backups or read-only copies; never on the live DB in place.
* For T5: the change ships behind a setting whose default is the old behaviour until Gate 4 passes, then the default flips in a separate PR.

## 6. Proposed text for `CLAUDE.md` (not applied)

```markdown
## How we change Auction Forever

- Classify the change: T1 docs/tests, T2 diagnostics, T3 reliability, T4 display,
  T5 economic rule, T6 experiment, T7 schema/contract (docs/audit/08_DEVELOPMENT_FRAMEWORK.md).
- T5/T6 need the user's explicit approval before coding (Gate 0) and one economic
  rule per PR, behind a setting that defaults to the old behaviour.
- Every fixed defect gets a regression test. App: pytest, ruff, mypy. Addons: Lua mock harness.
- Addon changes are not "done" until the matching in-game cases in
  docs/audit/05_IN_GAME_TEST_PLAN.md were executed by the player and recorded.
- Analyse data on backups only (`<data>/backups/*-<stamp>.db`, read-only, immutable).
- Report every metric as Measured / Estimated / Needs instrumentation, with n and an interval.
- Keep methodology.py, Settings and the addon load line in step with the code.
```

## 7. Disagreements recorded

* Software architect: move every pricing rule into one implementation (Python generates a Lua table of decisions) to end Python/Lua drift (A3-44). WoW addon expert: the live book is only known in game, so the final decision must stay in Lua. *Agreed compromise*: rules stay in Lua, but Python ships a reference implementation used only for replay, and a contract test feeds the same cases to both.
* CPO: 286 settings are too many for a beginner. Statistician: hiding them removes auditability. *Agreed*: keep them, group engineering constants under "Advanced", show only ≈ 15 player-facing settings by default (later UX PR, not Phase 0).
