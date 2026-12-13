# 10 — Implementation Roadmap

Phase 0 audit, 13-12-2026. **This is a plan for the user's approval.** Nothing after PR 1 has been started. Each PR is small, reversible, on its own branch, and goes through the gates of 08. PRs 2–9 change no economic rule. PRs E1–E7 each change one economic rule and need explicit approval, one at a time, with a baseline and a reading date fixed before they ship.

## Stage A — Stabilise and see (no economic change)

| PR | Content | Backlog # | Type | Gates | Exit criterion |
|---|---|---|---|---|---|
| **1** | Phase 0 audit documents (`docs/audit/`), read-only data-quality tool `dataquality.py` + tests | — | T1/T2 | 3 | Reviewed by the user (this PR) |
| **2** | Read-only diagnostics: `/pbf diag`, `/pbf trace`, `/pbf mark`, `/afs diag`, `/pbf diag post` (dry run, no API call); app "Addon diagnostics" view; Data.lua constant/parse check before replacing the file | 1, 26 | T2 | 3, 5 (session 1) | In-game session 1 executed with the tools |
| **3** | Broker Buy safety: unit cap decreases for flip and buy-list entries (A5-01); commodity quantity cap + marginal price check (A5-02) and re-quote handling (A5-03) only if B-03/B-05 confirm them | 2–4 | T3 | 1, 3, 5 (B-01…B-07) | B-07 passes; no purchase above limit in B-03/B-05 |
| **4** | Truthful records and display: FIFO auction id (A5-04); SELL line shows the final price's chance or "not estimated" (A1-02); rules A/B marked "pilot" with n and interval | 5–7 | T3/T4 | 1, 3, 5 (S-01, S-21) | S-21 ids correct; no hard-coded 80 % left |
| **5** | Measurement integrity: ledger `/reload` sessions (A4-35) + AH/mail open-close times; buy source kept on import (A4-17); backups never drop good copies + `integrity_check` + restore test (A5-15, A2-32); truncation warnings and partial salvage (A2-27, A5-16); backtest floor order (A3-14) | 8–12 | T3 | 1, 3, 5 (I-05…I-09) | Session hours match activity within 5 %; restore test documented |

## Stage B — Decision Journal v2 (measure every decision)

| PR | Content | Gates |
|---|---|---|
| 6 | Migration 21 (`dj_decision`, `dj_candidate`, `dj_outcome`, `my_posts.decision_id`) + importer + tests; tables empty | 1, 3 |
| 7 | Addon: journal for POST/OVERRIDE with arm, reason, shown chance, policy version (PB 2.5.0) | 1, 3, 5 |
| 8 | Addon: WAIT / VENDOR / DISENCHANT / SKIP + candidates, constant-bounded ring | 1, 3, 5 |
| 9 | App: outcome job (L1 first), read-only "Decisions" table in Checks; one pairing algorithm (backlog 21) | 1, 3 |

Exit: ≥ 14 days of journal with ≥ 95 % of posts carrying a decision row and the seq-gap check silent.

## Stage C — One economic change at a time (each needs approval)

Recommended order (largest expected correction of a known bias first, smallest blast radius first):

| PR | Change | Baseline / metric | Reading |
|---|---|---|---|
| E1 | Sale-check factor default 1.0 (off) until recomputed with weights and interval | displayed chance calibration on own posts | 14 days, promise check on journal chances |
| E2 | Own results without sold-only API cases | calibration Brier on L1 own posts | next statistics run (offline) |
| E3 | Re-open reappearing auctions | demand change on affected items; no own-post regression | offline replay |
| E4 | Unknown weights from measured own rate, L3 reported separately | calibration and fill-table Brier | offline + 14 days |
| E5 | Gear plan with residual value and market cut | gear net gold per opportunity vs baseline (vendor/DE/AH) | journal, ≥ the sample from the pilot's variance estimate |
| E6 | Undercut/relist thresholds unified and measured | own-post label accuracy | offline |
| E7 | Stop the old objective A/B | — | immediate |

The **wall rule** and the **gear plan** are not switched off or on by this roadmap: the rules A/B pilot runs to ≈ 27-12-2026, its result is read descriptively (04 §4.4), and the next step for each rule (proper test or shadow mode) is decided with the user afterwards.

## Stage D — Later (after Stage C readings)

Crafting value and residual unification (backlog 27, 29), portfolio accounting (28), item metadata backfill (31), settings grouping (39), removal of obsolete code (32), match-rate improvement (37).

## Out of scope (by instruction)

New commercial features, new complex predictive models, automatic replacement of pricing algorithms, cloud migration, Retail version, destructive database changes, deletion of history, credential changes, higher API call limits, merging to main without review, simultaneous changes of several economic rules, any automatic in-game action.

## Timeline (indicative, working days of development; in-game sessions depend on the player)

| Stage | PRs | Dev effort |
|---|---|---|
| A | 1–5 | ≈ 5–7 days |
| B | 6–9 | ≈ 5–6 days |
| C | E1–E7 | ≈ 1–2 days each + reading windows of up to 14 days, sequential |
