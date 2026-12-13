# 09 — Prioritized Backlog

Phase 0 audit, 13-12-2026. Scale: impact **H / M / L / –**; effort **S** (< ½ day), **M** (1–2 days), **L** (> 2 days); confidence that the finding is real (**H/M/L**); implementation risk (**H/M/L**). Priority: **P0** fix before any economic change, **P1** next, **P2** when convenient, **P3** park. Type per 08 §2. Rows marked **(approval)** change economic behaviour and need the user's explicit approval (08 Gate 0). Gold impacts are not quantified unless measured: "H" means "can lose or misdirect gold on ordinary use", not an estimate.

## P0 — Safety, truth of records, honest display

| # | Finding(s) | What | Type | Sev | Econ | Reliab | DQ | UX | Effort | Conf | Risk | Depends | PR |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | — | Read-only diagnostics (`/pbf diag`, trace, mark, `/afs diag`, `/pbf diag post`; Data.lua constant check before replace) | T2 | – | – | H | M | L | M | – | L | – | 2 |
| 2 | A5-01, A4-11 | Broker Buy: decrease the unit cap of flip and buy-list entries by units bought (export `since` for them) | T3 | Critical | H | – | – | M | S | H | L | in-game B-07 | 3 |
| 3 | A5-02, A4-12 | Broker Buy commodity: cap quantity to units under the limit; check the marginal, not average, price | T3 | Critical (if confirmed) | H | – | – | M | M | M | M | in-game B-03/B-04 first | 3 |
| 4 | A5-03, A4-13 | Re-quote after Confirm and quote expiry | T3 | High (if confirmed) | M | – | – | L | M | M | M | B-05 | 3 |
| 5 | A5-04, A2-25 | Auction id attached FIFO by (item, qty, price) instead of LIFO | T3 | High | – | M | H | – | S | H | L | S-21 | 4 |
| 6 | A1-02, A1-31 | SELL line: show the chance of the final price (or "not estimated"), remove hard-coded 80 % | T4 | High | M | – | – | H | S | H | L | – | 4 |
| 7 | A3-01…A3-05 | Label the rules A/B "pilot — underpowered" in Checks; show n and interval | T4 | Medium | – | – | – | M | S | H | L | – | 4 |
| 8 | A4-35 | Ledger: `/reload` keeps the session (no logout without login) | T3 | Medium | – | – | M | M | S | H | L | – | 5 |
| 9 | A4-17 | Keep the buy source (flip/list/craft) on import | T3 | Medium | – | – | H | M | S | H | L | – | 5 |
| 10 | A5-15, A2-32 | Backups/addon copies: never rotate out good copies for a failed one; `integrity_check` on the new backup; documented restore test | T3 | High | – | H | H | – | M | H | L | – | 5 |
| 11 | A2-27, A5-12, A5-16 | Detect truncation by log caps and warn; salvage good rows of a file with one bad row | T3 | Medium | – | M | H | L | M | H | L | – | 5 |
| 12 | A3-14 | Backtest: compute the reserve floor before replaying "current settings" | T3 | High | M (via Reconfigure) | – | H | – | S | H | L | – | 5 |
| 13 | A3-03, A3-01 | Decision Journal v2: arm, reason, shown chance, non-post decisions (06) | T7 | High | – | – | H | – | L | H | M | 1, 5 | 6–9 |

## P1 — Data that feeds every model, and the most suspicious economic rules (one at a time)

| # | Finding(s) | What | Type | Sev | Econ | Reliab | DQ | UX | Effort | Conf | Risk | Depends | PR |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 14 | A2-03, A2-04, A2-05, A3-34 | Sale-check factor: default off (1.0) until recomputed with weights and an interval **(approval)** | T5 | High | M | – | H | M | S | H | M | 13 helpful | E1 |
| 15 | A3-06 | Own results: drop sold-only API cases (or add the unsold ones symmetrically) **(approval: changes calibration and offsets)** | T5 | High | M | – | H | – | S | H | M | – | E2 |
| 16 | A2-01 | Re-open an auction that reappears (20,369 phantom sales) **(approval: changes demand)** | T3 | High | M | – | H | – | M | H | M | – | E3 |
| 17 | A2-02, A2-09, A2-14 | Unknown endings: weight from measured own rate with interval; report L3 separately **(approval)** | T5 | High | M | – | H | M | M | M | M | 15 | E4 |
| 18 | A1-10, A1-12, A1-26 | Gear plan: add residual value of unsold items, cut by market (5 %/15 %) **(approval)** | T5 | High | H | – | – | M | M | H | M | in-game S-03 | E5 |
| 19 | A2-06, A2-07, A2-08 | Undercut/relist rules: one tunable threshold; measure the relist rule on own posts (8/10 wrong) before changing **(approval)** | T5 | Medium | M | – | H | – | M | M | M | 13 | E6 |
| 20 | A1-24, A3-07, A3-12, A3-13 | Stop the old objective A/B (near-null treatment, interferes) **(approval)** | T6 | Medium | L | – | M | L | S | H | L | — | E7 |
| 21 | A2-23, A2-24, A3-28 | One post↔mail pairing algorithm, with suffix and `pair_method` | T3 | High | – | – | H | – | M | H | M | 5 | after 9 |
| 22 | A3-20, A3-21, A3-22, A3-27 | Calibration/holdout: one censoring rule, embargo, separate final block; promise check scores the shown chance | T3 | Medium | – | – | H | M | M | H | M | 13 | after 9 |
| 23 | A1-14, A1-15, A1-19 | One carry/wait cost; limit consecutive waits; log every Wait **(approval)** | T5 | Medium | M | – | – | M | M | M | M | 13 | later |
| 24 | A4-01, A4-02, A4-06, A4-07 | Flips: keep off by default; fix selector double P; null-simulation test before re-enabling **(approval)** | T5 | Medium | M | – | – | L | M | H | M | — | later |
| 25 | A1-29, A2-42, A2-31 | fsync + checksum for Data.lua; cross-file publish marker | T3 | Medium | – | M | – | – | S | H | L | — | later |
| 26 | A5-13, A5-14 | Constant-count guard for Data.lua and SavedVariables (27 % used today) | T3 | Medium | – | H | – | – | S | M | L | 1 | later |

## P2 — Correctness of secondary pages and documentation

| # | Finding(s) | What | Type | Sev | Effort | Conf | PR |
|---|---|---|---|---|---|---|---|
| 27 | A4-20, A4-21, A4-22, A4-23 | Crafting value: expectation vs liquidation, deposits, held reagents per market | T5 (approval) | Medium | M | H | later |
| 28 | A4-30, A4-31, A4-32, A4-33 | Portfolio: suffix FIFO key, lot origin, label cash as cash | T4 | Medium | M | H | later |
| 29 | A1-18, A4-05 | One residual/liquidation value used everywhere | T5 (approval) | Medium | M | H | later |
| 30 | A2-11, A2-12, A2-13 | `sales_hourly.sold` excludes cancellations; velocity hours exclude gaps | T3 | Medium | M | H | later |
| 31 | L-03 (01 §8), A2-20 | Item metadata: 42 % of items without class; backfill from in-game item info | T3 | Medium | M | H | later |
| 32 | A1-20, A1-35 | Remove `pricing.py`; hide or remove `sellplan.py` output | T1 | Low | S | H | later |
| 33 | A3-31, A3-43 | Reproducible scripts for the published validations; methodology overclaims corrected | T1 | Medium | M | H | later |
| 34 | A2-38, A2-39, A5-21, A1-32, A1-33 | Documentation inconsistencies listed in 01 §7 | T1 | Low | S | H | later |
| 35 | A5-22, A5-23 | Data.lua minimum version; atomic addon install with restore | T3 | Medium | M | H | later |

## P3 — Parked

| # | What | Why parked |
|---|---|---|
| 36 | New predictive models (survival per item, hierarchical demand) | No validated ground truth yet; Phase 0 forbids |
| 37 | Matching group-of-identical-stacks (user backlog, 05-12) | Useful but not blocking; after Decision Journal |
| 38 | Cloud, Retail version | Out of scope by instruction |
| 39 | 286 settings → grouped "Advanced" | UX phase, after P0/P1 |

## Items that need in-game evidence before they are classified

A5-02, A5-03, A5-05, A5-06, A5-07, A5-08, A5-10, A5-11, A5-17, A5-25, A5-26 (see 05). They remain **Potential defects** until the listed test is executed.
