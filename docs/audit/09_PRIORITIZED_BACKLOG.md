# 09 — Prioritized Backlog (revised)

Phase 0 audit, 13-12-2026; **revised after the user's external review**. Scale: impact **H / M / L / –**; effort **S** (< ½ day), **M** (1–2 days), **L** (> 2 days); confidence that the finding is real (**H/M/L**); implementation risk (**H/M/L**). Priority: **P0** before anything else, **P1** next, **P2** when convenient, **P3** parked. Type per 08 §2.

Kinds of change (user's review, point 1):
* **CF — correctness fix**: a confirmed defect; fixed with regression and integration tests, no A/B; closed only after the in-game case passes when game mechanics are uncertain.
* **EC — economic change**: changes strategy, demand or labels in production; built behind a flag (default = today), measured offline first (04 §8), switched on alone with the user's approval (roadmap PR 10).
* **M — measurement / infrastructure**: changes no decision.

Gold impacts are not quantified unless measured: "H" means "can lose or misdirect gold on ordinary use".

## P0 — Safety, honest display, records that can be trusted

| # | Finding(s) | What | Kind | Sev | Econ | Reliab | DQ | UX | Effort | Conf | Risk | Depends | PR |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | A5-01, A4-11 | Broker Buy respects the unit limit of every entry kind | CF | Critical | H | – | – | M | S | H | L | in-game B-07 to close | 2 |
| 2 | A5-02, A4-12 | Commodity buy guard: refuse Confirm when total > limit × qty or qty > units under the limit | CF (defensive) | Critical if confirmed | H | – | – | M | M | M | L (can only block) | B-03 to close | 2 |
| 3 | A5-03, A4-13 | Refuse a stale or re-quoted quote | CF (defensive) | High if confirmed | M | – | – | L | M | M | L | B-05 to close | 2 |
| 4 | A5-15, A2-32 | Good backups / addon copies never rotated out by bad ones; integrity_check; restore test | CF | High | – | H | H | – | M | H | L | I-07 | 2 |
| 5 | — | Minimal diagnostics for 1–3: `/pbf mark`, buy-event ring | M | – | – | M | M | – | S | – | L | – | 2 |
| 6 | — | Diagnostics: `/pbf diag`, `/afs diag`, `/pbf diag post`, Data.lua parse/constant check before replace | M | – | – | H | M | L | M | – | L | – | 3 |
| 7 | A1-02, A1-31 | Never show a probability not estimated for the shown price (remove hard-coded 80 %) | CF | High | M | – | – | H | S | H | L | – | 4 |
| 8 | A1-12 | AH cut by effective market (15 % neutral) in every Lua computation | CF | High | M (neutral houses) | – | – | M | S | H | L | S-03 neutral | 4 |
| 9 | A5-04, A2-25 | Auction id attached FIFO, not LIFO | CF | High | – | M | H | – | S | H | L | S-21 | 4 |
| 10 | A1-28 | No NaN/inf in Data.lua | CF | Medium | – | M | – | – | S | H | L | – | 4 |
| 11 | A3-01…A3-05 | Rules A/B labelled "pilot — descriptive" with n and interval | CF (display) | Medium | – | – | – | M | S | H | L | – | 4 |

## P1 — Measurement, then data-bias corrections behind flags

| # | Finding(s) | What | Kind | Sev | Econ | Reliab | DQ | UX | Effort | Conf | Risk | Depends | PR |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 12 | A4-35 | Ledger keeps the session over `/reload`; AH/mail open-close times | CF | Medium | – | – | M | M | S | H | L | – | 5 |
| 13 | A4-17 | Keep the buy source on import | CF | Medium | – | – | H | M | S | H | L | – | 5 |
| 14 | A2-27, A5-12, A5-16 | Detect truncation; salvage good rows of a file with a bad row | CF | Medium | – | M | H | L | M | H | L | – | 5 |
| 15 | A3-14 | Backtest computes the reserve floor before "current settings" | CF | High | – (evaluation) | – | H | – | S | H | L | – | 5 |
| 16 | — | Daily item-KPI snapshots for point-in-time replay | M | – | – | – | H | – | S | – | L | – | 5 |
| 17 | A3-01, A3-03 | Decision Journal MVP (06) | M | High | – | – | H | – | L | H | M | 9, 14, I-04 | 6 |
| 18 | A3-15…A3-18, A3-45 | Point-in-time replay + correction replay harness (04 §8.2) | M | High | – | – | H | – | L | H | M | 16 | 7 |
| 19 | A3-01 | Decision Journal full coverage (WAIT/VENDOR/DE/NONE, dedupe, overflow) | M | High | – | – | H | – | M | H | M | 17 | 8 |
| 20 | A2-23, A2-24, A3-28 | One post↔mail pairing with suffix; versioned outcomes; cost basis; INGPAH | M | High | – | – | H | – | L | H | M | 13, 19 | 9 |
| 21 | A2-01 | Step 1: re-open reappearing auctions (20,369 phantom sales) | EC (flag) | High | M | – | H | – | M | H | M | 18 | 10 |
| 22 | A2-28, A5-04 (history) | Step 2: duplicates and reconciliation of the historical truth set | EC (flag) | High | – | – | H | – | M | H | M | 20 | 10 |
| 23 | A3-06, A3-37 | Step 3: own-calibration selection bias (sold-only cases, cancellations as failures) | EC (flag) | High | M | – | H | – | S | H | M | 22 | 10 |
| 24 | A2-02, A2-06–A2-09, A2-14 | Step 4: sale / cancellation / expiry labels re-estimated on clean L1 | EC (flag) | High | M | – | H | M | M | M | M | 23 | 10 |
| 25 | A2-03–A2-05, A2-17 | Step 5: global demand factors (sale-check, hidden flow) recomputed or off | EC (flag) | High | M | – | H | M | S | H | M | 24 | 10 |
| 26 | A3-20–A3-22, A3-27 | Step 6: probability recalibration with one censoring rule and embargo | EC (flag) | Medium | – | – | H | M | M | H | M | 25 | 10 |

## P2 — Economic strategy (not before PR 10, each with approval) and secondary correctness

| # | Finding(s) | What | Kind | Sev | Effort | Conf | PR |
|---|---|---|---|---|---|---|---|
| 27 | A1-10, A1-26 | Gear plan: value of unsold items, chance by listing length | EC | High | M | H | 10 |
| 28 | A1-24, A3-07, A3-12, A3-13 | Stop the old objective A/B | EC | Medium | S | H | 10 |
| 29 | A1-14, A1-15, A1-19 | One carry/wait cost; limit consecutive waits | EC | Medium | M | M | 10 |
| 30 | A4-01, A4-02, A4-06, A4-07 | Flips: keep off by default; fix selector; null-simulation test | EC | Medium | M | H | later |
| 31 | A1-29, A2-42, A2-31 | fsync + checksum for Data.lua; cross-file publish marker | CF | Medium | S | H | later |
| 32 | A4-20…A4-23 | Crafting value: expectation vs liquidation, deposits, held reagents per market | EC | Medium | M | H | later |
| 33 | A4-30…A4-33 | Portfolio: suffix FIFO key, lot origin, cash labelled as cash | CF | Medium | M | H | later |
| 34 | A1-18, A4-05 | One residual/liquidation value | EC | Medium | M | H | later |
| 35 | A2-11, A2-12, A2-13 | `sales_hourly.sold` without cancellations; velocity hours without gaps | EC (flag) | Medium | M | H | later |
| 36 | L-03, A2-20 | Item metadata backfill (42 % of items without class) | M | Medium | M | H | later |
| 37 | 12_PARAMETER_REVIEW | Consolidate the 23 redundant parameters (no behaviour change), then hide internal ones, then automate 25 calibrations | M / EC | Medium | M | H | later |
| 38 | A1-20, A1-35 | Remove `pricing.py`; hide `sellplan.py` output | M | Low | S | H | later |
| 39 | A3-31, A3-43, A2-38, A2-39, A5-21, A1-32, A1-33 | Reproducible validation scripts; documentation corrections | M | Medium | M | H | later |
| 40 | A5-22, A5-23 | Data.lua minimum version; atomic addon install with restore | CF | Medium | M | H | later |

## P3 — Parked

| # | What | Why parked |
|---|---|---|
| 41 | New predictive models | No validated ground truth yet; out of Phase 0 scope |
| 42 | Matching of identical stacks (user backlog 05-12) | After the Decision Journal |
| 43 | Cloud, Retail | Out of scope by instruction |

## Items that need in-game evidence before they are classified

A5-02, A5-03, A5-05, A5-06, A5-07, A5-08, A5-10, A5-11, A5-17, A5-25, A5-26 (05). They remain **Potential defects** until the listed test is executed; the defensive guards of #2 and #3 are built anyway because they can only block a purchase.
