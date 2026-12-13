# 03 — Model Inventory

Phase 0 audit, 13-12-2026. Scope: every statistical, economic or decision rule in the app (`downloader/auction_forever`) and the addons (`addon/`) that turns data into a number a player acts on. Nothing here changes a production algorithm; the column "Recommendation" is a proposal for 09/10.

Evidence levels (from 02 §6): **L1** observed truth (own post paired to its mail / ledger row), **L2** strong inference (API sale with an unambiguous clock), **L3** probabilistic (unknown, relist, undercut), **L4** unknown. Finding IDs (A1-xx … A5-xx) refer to `specialist/`.

## 1. Attributes recorded for every model

1. ID and name 2. Purpose (question it answers) 3. Decision it drives (or "display only") 4. Inputs and their evidence level 5. Method 6. Key assumptions 7. Code location 8. Consumers 9. Validation that exists (and whether code reproduces it) 10. Calibration / uncertainty shown to the user 11. Known defects and weaknesses 12. Economic exposure (what gold is at stake if it is wrong) 13. Recommendation: **Keep / Fix / Simplify / Freeze / Retire / Validate first**.

## 2. Inventory

### Data-layer models (they create the "truth" every other model uses)

| ID | Name / purpose | Decision | Inputs (level) | Method | Key assumptions | Code | Consumers | Validation | Uncertainty shown | Defects | Exposure | Rec. |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| M01 | Sales inference: label each disappearance sold / expired / unknown / relist / undercut | none directly; feeds all demand | hourly API snapshots (raw) | rules on time-left bucket, relist by item+suffix+qty, undercut threshold 0.95 | hourly snapshots see most sales; a new identical stack = cancel+relist | `history.py:record`, `cancellations.py` | M02–M13, flips, crafting | 96 % precision of "sold" on own posts (02 §3.1); recall ≈ 28 % on own sales (fast sales invisible) | none | A2-01 (no reopen, 20,369 rows), A2-06 (hard-coded 0.95), A2-07/08 (relist 8/10 wrong on own posts), A2-34 | indirect, all demand-based numbers | **Fix** (A2-01, A2-06), then measure relist rule |
| M02 | Sale clock p_sold for unknowns | none directly | snapshots + listing duration (L3) | exact expiry window → probability sold | uniform hazard inside window | `saleclock.py` | kpis `_UNITS` weights | own unknowns: 2/48 sold vs mean weight 0.33 | none | A2-02 (no cancel check), A2-09, A2-14 | demand ↑ ≈ 34 % of model demand is weighted unknowns | **Fix**: report L3 separately; weight from measured own rate with interval |
| M03 | Intra-hour bounds + API lag | none | in-game scans (L2) | bound sale time between scans; lag from price matching | scans representative | `intrahour.py` | M02, timing | lag ≈ 3 min (memory, PR #69); unvalidated estimator (A2-16) | none | A2-15, A2-16 | low | **Keep**, add test |
| M04 | In-game ↔ API matching | seller attribution, own auctions | scans, API rows | key match + tie rules | identical stacks interchangeable | `ingame.py` | M03, own results | 28.6 % 1:1, 69.7 % ambiguous (02 §4) | none | A2-19 | low–medium | **Keep**; group-matching later (user backlog) |
| M05 | Sale-check factor | scales demand market-wide | own posts in API (L1 vs L3, selected) | true/counted sales ratio | own subset represents market | `checks.py:sale_check:110-132`; `analysis.py:634-662` | all demand | stored 1.42; recomputed with weights ≈ 0.85 | none | A2-03, A2-04, A2-05, A3-34 | demand ±40 %; mostly display/advice in Smart mode | **Freeze at 1.0 by default** (needs approval, economic) |
| M06 | Hidden-flow factor | scales demand when on (`hidden_flow`, **off by default**) | scans vs API (L2) | stock/flow ratio | scans at random times | `kpis.py` D4 | demand | none reproducible | none | A2-17, A2-18, A3-35 | medium (multiplies with M05) | **Validate first**; report separately |
| M07 | Own results / pairing (post ↔ mail) | truth set | `my_posts`, mails (L1) + API-seen own sales | exact qty 24 h (cases) vs unit FIFO 48 h (sellresults) | mail time ≈ sale time | `ownresults.py`, `sellresults.py` | calibration ×5, offsets, fill table, both A/B, Checks | 97 % cash agreement with ledger (02 §5) | none | A3-06 (sold-only API cases), A2-23 (suffix), A2-24/A3-28 (two algorithms), A5-04 (LIFO ids) | all calibration | **Fix**: one pairing, drop sold-only cases, pair_method column |

### Pricing models (sell side)

| ID | Name / purpose | Decision | Inputs (level) | Method | Key assumptions | Code | Consumers | Validation | Uncertainty shown | Defects | Exposure | Rec. |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| M08 | Queue / sell model: P(sell by h at price p) | app `rec`, chances, eta | M01–M06 demand (L2+L3), book | units ahead / demand rate per horizon | Poisson-like demand, FIFO queue by price | `sellmodel.py` | M09–M12, UI | holdout Brier raw .184 (`kpi_checks`) | chance %, no interval | A1-07 (quantity ignored), A1-09 (own units), A1-17 | Smart overrides price (≈ 99 % cheapest − 1c); exposure = displayed chance & Wait advice | **Keep, simplify**: one chance per final price |
| M09 | Calibration (Platt / isotonic / auto) + hazard survival | recalibrates M08 | own + market cases (L1+L3) | logistic / isotonic on holdout; IRLS hazard | holdout independent | `holdout.py`, `survival.py` | M08 output, grades | survival Brier .151, ECE .055 (`kpi_checks`) | grades | A3-20 (censoring), A3-21/22 (leakage, reuse), A3-26 | display + grades | **Fix** evaluation (embargo, censoring); keep method |
| M10 | Objective and `rec` selection (gold per listed hour, OBJECTIVE 2 with min chances) | app price | M08/M09 | argmax over price grid | gold/listed hour = utility | `kpis.py`, `analysis.py` | Data.lua `rec`, objective A/B | none for utility | none | A1-16 (wrong utility for finite stock), A1-24 (A/B near-null) | low in Smart mode | **Simplify** to "cheapest − min step unless rule says Wait"; stop old A/B |
| M11 | Reserve floor / sell floor | Wait | P50 trend, 2 %/day | max over d of discounted future price | patient seller, no probability | `analysis.py` reserve_price; `Data.lua` floors | Wait, craft floor | none; backtest ran without it (A3-14) | none | A1-14 (vs timing 1 %/day), A1-15 (wait loops), A1-32 | lost sales from waits (frequency unmeasured) | **Validate first** (log every Wait) |
| M12 | Sell timing (sell now / wait, duration) | duration, wait | M08, trends | thresholds 1 %/day, 5 % | — | `selltiming.py` | UI card | none | text | A1-14, A1-06 (`recL` unused) | low–medium | **Merge with M11** into one rule |
| M13 | Sellplan DP | none (never exported) | M08 | dynamic programming price/duration/wait | — | `sellplan.py` | Checks only | none | none | A1-20 | none | **Freeze / retire** from UI until exported or removed |
| M14 | Fill table (measured probabilities) | displayed chance | API outcomes (L2+L3) + own offset | empirical table by queue position x | a higher sale implies ours sold | `filltable.py` | `meas_prob_*`, UI | text-only (Brier .184 vs .237, A3-31) | chance | A1-08 (x denominators), A1-37, A3-32/33 | display | **Keep**, reproduce validation in code |
| M15 | Smart mode (Lua) | **the posted price** | Data.lua, live book (L1 at post) | cheapest − 1c, floors, Wait, craft floor | undercut is optimal for commodities | `Data.lua:Suggest:646-800` | every post | **own outcomes: 74–99 % sell-through commodities** (11 §3) | SELL line (A1-02 wrong) | A1-02, A1-03, A1-04, A1-05, A1-27 | all commodity gold | **Keep as baseline**; fix the shown chance |
| M16 | Wall rule (commodities) | posted price | live book, P75, daily sales | wall ≥ 25 % of day → wall − 1c, cap P75 | competitor walls persist | `wallrule.py`, `Data.lua:WallPrice` | Smart (new arm) | back-test +3.5 % (text + scratch, not in repo) | reason text | A3-41/A3-31 | ≈ 3.5 % of commodity value (estimated, not measured) | **Validate first** (shadow log) |
| M17 | Gear price + gear plan EV | post / vendor / DE, duration | item+suffix hierarchy (L2/L3), own Beta offset | P × 0.95 × price − (1−P) × deposit | chance independent of price; unsold = 0 | `gearprice.py`, `Data.lua:GearPlan:609` | gear posts | back-test +0.45 g on 110 posts (text) | plan line | A1-10 (no residual), A1-11, A1-12 (5 % cut), A1-26, A1-30 | deposits ≈ 1/3 of gross gear revenue | **Fix** residual + cut, then validate |
| M18 | Craft floor | Wait / raise | CraftCost (L1 cost) | never below cost + deposit + cut | sunk cost should bind | `craftfloor.py`, `CraftCost.lua` | Smart | none | Wait text | A1-13, A4-28 | crafted stock held | **Simplify**: show cost as info, not a hard floor (needs approval) |

### Buy, craft, portfolio and accounting models

| ID | Name / purpose | Decision | Inputs (level) | Method | Key assumptions | Code | Consumers | Validation | Uncertainty shown | Defects | Exposure | Rec. |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| M19 | Flip signal | buy list | `sales_hourly` (L2+L3), min listings | Kalman residual z, AR(1) half-life, BH FDR | Gaussian, mean reversion | `flipping.py` | flip list, budget | none; simulation shows random walks pass (A4-06) | prob, Kelly | A4-06, A4-07, A4-08, A3-39 | low today (2 real buys) | **Freeze** (keep off by default) |
| M20 | Flip budget selector + Kelly/CVaR | quantities | M19 | knapsack on P × profit | P calibrated | `flipbudget.py` | Broker Buy | none | — | A4-01, A4-02, A4-03, A4-04, A3-40 | low today | **Freeze** with M19 |
| M21 | Crafting profitability + shuffle | what to craft | prices, M08 sell time, TSM yields | value − cost | sell value = expectation | `crafting.py`, `shuffle.py` | Crafting page, buy list | none of realized P&L | — | A4-20, A4-21, A4-22, A4-23 | medium (materials bought) | **Keep**, fix A4-20/21; measure realized P&L |
| M22 | Material price risk | buy timing, cap | price history | normal VaR, fixed r = 0.70 | normal, fixed correlation | `matrisk.py` | Crafting, Broker Buy cap | text only | 80 % profit | A4-26, A4-27, A3-41 | low | **Validate first** |
| M23 | Portfolio FIFO / capital | display | my_buys, results | FIFO lots | lots single-origin | `portfolio.py` | Portfolio page | none | — | A4-30, A4-31, A4-32, A4-33 | display only | **Fix** keys; label as cash |
| M24 | Gold ledger & gold per hour | display; North Star candidate | Ledger.lua (L1) | sum by source; sessions | login/logout pairs | `goldledger.py`, `Ledger.lua` | Gold page | 97 % cash agreement with mails | — | A4-35 (−21 % hours), A4-36, A4-37 | metric validity | **Fix** A4-35; add AH-active time |

### Evaluation models

| ID | Name / purpose | Decision | Inputs | Method | Key assumptions | Code | Consumers | Validation | Uncertainty | Defects | Exposure | Rec. |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| M25 | Settings backtest (T5) | Reconfigure | replayed books, inferred labels (L2+L3) | replay Python engine | Python engine = deployed policy | `backtest.py`, `analysis.py:703-707` | Checks, Reconfigure | "current settings" identical to "no floor" (data) | none | A3-14, A3-15, A3-16, A3-17 | settings changes | **Fix** order + replay Lua policy |
| M26 | Objective A/B (20 %) | none (near-null treatment) | own cases | hash item:week | — | `backtest.py:ab_arm` | Checks | — | margin text | A1-24, A3-12, A3-13 | none | **Retire** |
| M27 | Rules A/B (50 %, 14 days) | wall + gear rules on/off | own cases | crc32 item:suffix:began | net per post is valid | `rulesab.py`, `Data.lua abOld` | Checks | none possible yet | none | A3-01…A3-11 | rules evaluation | **Re-label as pilot**; log arm at decision |
| M28 | Reconfigure | changes settings | Checks readings | thresholds | single reading reliable | `reconfigure.py` | Settings | none | — | A3-42 | all settings | **Require two readings + CI**; manual approval stays |
| M29 | Item grades | display, filters | holdout scores | tiers | holdout independent | `holdout.py` | UI | — | grade | A3-22, A3-26 | display | **Keep**, add intervals |
| M30 | `pricing.py` legacy | none | — | — | — | `pricing.py` | none | — | — | A1-35 | none | **Retire** |

## 3. Ten review questions applied to the inventory

1. **Does the model change what the player does?** Only M15 (Smart), M16, M17, M18, M11 (Wait) and M20 (quantities) change actions. M08–M10, M13, M14 mostly change what is *shown*, because Smart re-prices to cheapest − 1c (A1-03).
2. **Is there an outcome-based validation that code reproduces?** Only for M15 (own commodity sell-through, 11 §3) and M09 holdout scores (stored in `kpi_checks`, but with leakage, A3-21). M14, M16, M17, M22 validations exist only as text (A3-31).
3. **Is the probability shown to the user the probability of the action taken?** No (A1-01, A1-02): the chance comes from `rec`, the price comes from Lua; a hard-coded 80 % appears.
4. **Does a simpler baseline do as well?** For commodities, yes so far: cheapest − 1c is what runs and it sells 74–99 %. For gear, the baseline (vendor/DE/AH) has never been computed.
5. **Are training labels clean?** No: L3 labels make ≈ 50 % of endings (02 §3); relist rule wrong on 8/10 own cases; unknowns over-weighted (2/48).
6. **Is there look-ahead?** Yes in replays (A3-15, A3-23: today's P50, today's factors).
7. **Is uncertainty shown?** Never as an interval; chances and grades are point estimates.
8. **Are assumptions duplicated across Python and Lua?** Yes (cut, deposits, floors, residuals; A1-18, A3-44).
9. **Is the model monitored after deployment?** Partly (promised vs achieved, Checks); no alert, no per-version tracking, no decision log.
10. **What is the cost of keeping it?** M13, M26, M30 cost maintenance with no decision value; M19/M20 carry risk without evidence.

## 4. Summary verdict

* **Proven value (L1 outcomes):** M15 Smart for commodities; M24 ledger cash flows; M07 own results (once fixed).
* **Sophisticated without demonstrated value:** M10 objective, M13 sellplan, M19/M20 flips with Kelly/CVaR/FDR, M26 objective A/B, M06 hidden flow.
* **Unvalidated but plausible:** M16 wall rule, M17 gear plan (after fixing residual and cut), M14 fill table.
* **Wrong inputs that leak into many models:** M01 (A2-01), M02 (unknown weights), M05 (sale-check factor), M07 (sold-only cases).

No production algorithm is replaced by this audit. The fixes proposed are in 09_PRIORITIZED_BACKLOG.md; any change to M05, M11, M15–M18 changes economic behaviour and needs the user's approval, one rule at a time (08 Gate 0).
