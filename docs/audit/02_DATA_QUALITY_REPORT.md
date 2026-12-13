# 02 — Data Quality Report

Phase 0 audit, 13-12-2026. Workstream C. Read-only.

## 1. Source and method

| Item | Value |
|---|---|
| Data analysed | The app's own daily backup set `backups/{history,stats,addon}-20261212-121944.db` (VACUUM INTO copies, `quick_check` ok). Taken 12-12-2026 11:20 UTC. |
| Why a backup | Live files are written every few minutes (WAL); an immutable read of a live WAL database gives an inconsistent picture. The backup is a consistent copy. The live databases were not opened. |
| Access mode | `mode=ro&immutable=1`, `PRAGMA temp_store=memory`; no write of any kind. |
| Coverage | Home house 114 (Horde, PvE, EU), API snapshots 29-11-2026 12:44 → 12-12-2026 10:39 UTC (12.9 days). Own posts 01-12 → 12-12, mails 30-11 → 12-12, gold ledger 06-12 → 12-12. |
| Important limit | The backup predates the app update that installed PRs #91–#96 (12-12, ~12:47 UTC: suffix mail fix, gear plan, wall rule, fill table, rules A/B). **No data from the new rules or the rules A/B exists in this backup.** Gear mail results still carry the suffix bug (30 sold mails without item). |
| Reproducible | `python -m auction_forever.dataquality <backups folder> 20261212-121944` (new, read-only, this PR) reproduces sections 2–7; the remaining SQL is in `docs/audit/evidence/queries.sql` and in this file. |
| Other sources | `auction_forever.log` (+ `.1`, 29-11 → 13-12), `work/job-runs.jsonl` (02-12 → 13-12), the live `PriceBrokerForever_Data/Data.lua` (read-only), `latest/`. |

Every number below is **measured** unless it is marked *estimate*.

## 2. Completeness and freshness

| Metric | Value | Reading |
|---|---|---|
| API snapshots, house 114 | 308 in 309.9 h | 99.1 % hourly coverage |
| Median interval | 60.6 min | Blizzard refresh ≈ hourly, as documented |
| Gaps > 2 h | 2 (4.0 h total) | Excluded from statistics by design |
| Snapshots where > 30 % of auctions vanished | 4 | All four follow a 1.7–2.0 h gap; plausible, not corruption |
| Last good download in the live app | 13-12 11:31 UTC | Fresh |
| In-game scans | 100 complete, 5 failed, 3 aborted (30-11 → 12-12) | ≈ 8 complete scans/day |
| Items without metadata class | 3,331 of 7,915 (42 %) | **Gap**: 3.65 M ended auctions (19.7 %) have no item class, of which 2.25 M are suffix (gear) auctions. Anything keyed by class (gear detection, class rates) is blind for them. |
| Item grades (`item_kpis`, home market) | A 0 · B 1,557 · C 53,024 of 54,581 rows (97 % C) | Confirms the report: almost everything is low-confidence |
| Liquidity (`velocity_per_hour`) | ≥ 1/h: 3,353 · 0.1–1/h: 17,793 · < 0.1/h: 33,435 (61 %) | Most item/variant rows are illiquid |

## 3. How disappearances are labelled (the ground-truth bottleneck)

18,492,992 ended auctions, 219.8 M units.

| Label | Auctions | Units | Note |
|---|---|---|---|
| sold (genuine) | 4,289,513 | 68.5 M | |
| sold → relabelled `relist` (cancellation) | 3,004,556 | 14.8 M | |
| sold → relabelled `undercut` (cancellation) | 101,781 | 8.6 M | |
| expired | 4,886,691 | 50.3 M | |
| unknown | 6,210,451 | 77.6 M | weighted as a sale by `p_sold` |
| still open | 465,495 | 5.5 M | |

Derived:

* **Unknown share**: 33.6 % of ended auctions, 35.3 % of ended units.
* **Unknown weight**: the p_sold-weighted unknown units are 35.4 M; **≈ 34 % of the demand the models use comes from unknown endings** (35.4 M / (68.5 M + 35.4 M)). Mean p_sold of unknowns 0.425 per auction, ≈ 0.50 per unit. 567,278 unknowns have no clock (fallback weight).
* **Cancellation relabelling**: 25.5 % of "vanished before expiry" units are relabelled as cancellations and removed from demand.
* **Integrity**: 20,369 ended auctions were seen again after their end (`last_seen ≥ ended_at`), 722 have `sold_quantity > start_quantity`. Small (0.11 %) but they are permanent phantom sales (finding A2-01, now **confirmed on real data**).

### 3.1 Ground truth against these labels (own posts with a game auction id)

The only Level-1 truth is the mailbox. The app's stored sale check (`kpi_checks`, 144 own auctions, 30 days):

| API label → mail truth | sold | expired |
|---|---|---|
| sold | 23 | 1 |
| relist (cancellation) | **8** | 2 |
| unknown | **2** | **46** |
| expired | 1 | 61 |

* "sold" is precise (23/24 = 96 %) but misses sales: recall 23/34 = 68 %.
* **The relist rule was wrong in 8 of 10 cases on own auctions**: real sales labelled as cancellations. Market-wide this rule removes 14.8 M units from demand. *Caveat*: n = 10, own posts only (a player who reposts identical stacks triggers the rule), so the market error rate is unknown — but the direction is clear and it must be measured before it is trusted.
* **Unknowns are mostly expiries**: 2 of 48 sold (4 %), while the model weights them at a mean p_sold of **0.33** (53 own unknown posts). On own posts the unknown weight is ≈ 8× too high. *Caveat*: own posts are a selected sample (priced at the cheapest, MEDIUM-bucket disappearances near expiry).
* **Never seen by the API**: of 295 own posts with an auction id, **110 never appeared in any hourly snapshot**; 91 of those sold (they were bought within the hour). Of ≈ 127 own sales with an id, **≈ 72 % were invisible to the API**. Hourly snapshots structurally miss the fastest sales.

**Consequence (two biases with opposite signs):** unknowns and the relist rule push measured demand up and down respectively, and fast sales are invisible. The app then multiplies all demand by the sale-check factor **1.42** (default on), computed only on the 144 auctions the API did see and ignoring the unknown weights it already counted. Re-doing that ratio with the weights the app actually uses gives ≈ 34 true sales vs ≈ 24 + 48 × 0.33 ≈ 40 counted, i.e. a factor ≈ **0.85, not 1.42** (*estimate*, same sample). **Market demand level is not identified by the current data; the 1.42 correction is not supported by the evidence and may point the wrong way.**

## 4. In-game ↔ API matching

| Metric | Value |
|---|---|
| Complete scans matched to house 114 | 100 |
| Scan rows 1:1 matched | 28.6 % |
| Ambiguous (identical stacks) | 69.7 % |
| Not found in API | 1.8 % |
| Matched share **by units** | 67.6 % |
| Rows with a seller (own) | 910 |

The 26 %/73 % in the report is confirmed (28.6 %/69.7 % on the current data). Ambiguity is concentrated in small identical stacks; two thirds of units are matched. Effects: own-auction attribution, hidden flow and intra-hour bounds rely on the minority of 1:1 rows.

## 5. Mail and post reconciliation

| Metric | Value |
|---|---|
| Mail results | 248 sold, 170 expired, 0 cancelled, 62 skipped |
| Mails linked to an API auction id | 35 of 418 (**8.4 %**; 0 of 170 expired) |
| Sold mails without item id | 30 (suffix bug, fixed by PR #91 *after* this backup — to re-check on the next backup) |
| Own posts (12 days) | 402 (291 Smart, 95 before mode logging, 8 App, 8 Undercut) |
| Posts with a game auction id | 295 (73 %; addon < 1.10.0 had none) |
| Post outcome after pairing (`sellresults`) | sold 164 · expired 161 · **"waiting" 58 (ended, no mail found: 14 %)** · listed 17 · partly 2 |
| Ledger vs mails, 06-12 → 12-12 | AH sale rows 155 vs sold mails 151 (97.4 %); gross 69.75 g vs 68.13 g (97.7 %); posts 235 = deposit rows 235 |
| Possible duplicate mails (same char, item, qty, gross, ≤ 10 min) | 50 pairs — **not distinguishable** from genuine repeated sales of 1-unit items (e.g. 8 × "Red Linen Bag" in minutes). The key has no auction id. |

Reconciliation of cash is good (≈ 97–100 %). Reconciliation of *which auction* a mail belongs to is weak (8 %), and 14 % of posts end with no mail.

## 6. Ground-truth evidence levels (proposal applied to today's data)

| Level | Definition | Today's sources | Volume (12 days) |
|---|---|---|---|
| L1 Observed truth | Reconciled game event: mail result paired to a post by auction id or unique pairing; ledger AH rows | `my_auction_results` + `my_posts` (+ ledger) | ≈ 325 resolved own posts; 0 market auctions |
| L2 Strong inference | API disappearance with an unambiguous clock and no competing explanation (e.g. VERY_LONG/LONG gone well before expiry, no relist candidate; in-game scan bounds) | `auctions` outcome='sold', signal '' + intra-hour bounds | ≈ 4.3 M auctions, *precision 96 % on own posts, recall unknown market-wide* |
| L3 Probabilistic | Disappearance that may be sale, cancel or expiry; relist/undercut heuristics | `unknown` (p_sold), `relist`, `undercut` | ≈ 9.3 M auctions (≈ 50 % of ended) |
| L4 Unknown | Gap > 2 h, no clock, posts never seen by the API with no mail | gap rows, p_sold NULL, "waiting" posts | ≈ 0.6 M auctions + 58 posts |

**Proposal (no destructive change):** add, never overwrite.

* `auctions`: keep `outcome`; add nullable `evidence_level INTEGER`, `inference_version TEXT`, `p_cancel REAL`, `p_expire REAL` filled by a new idempotent pass. Old rows stay as they are; the new columns are derived and can be recomputed.
* `my_posts`/`my_auction_results`: outcome rows are L1 by construction; add `pair_method` and `pair_confidence` so the two pairing algorithms (A2-24) can be compared.
* Every model that trains or validates must declare which levels it uses; L3 must be reported separately and never promoted to L1 in a metric.

## 7. Distribution by item class (ended auctions)

| Class | Auctions | Genuine sold units | Cancel-relabelled units | Unknown auctions |
|---|---|---|---|---|
| 7 Trade goods | 5.77 M | 29.2 M | 10.3 M | 1.66 M |
| no class (metadata missing) | 3.65 M | 1.7 M | 0.6 M | 1.31 M |
| 0 Consumables | 3.62 M | 8.9 M | 3.8 M | 1.22 M |
| 4 Armor | 2.26 M | 0.40 M | 0.39 M | 0.81 M |
| 9 Recipes | 1.13 M | 0.13 M | 0.16 M | 0.46 M |
| 12 Quest | 0.82 M | 1.45 M | 0.65 M | 0.28 M |
| 15 Misc | 0.46 M | 0.89 M | 0.31 M | 0.17 M |
| 2 Weapons | 0.33 M | 0.05 M | 0.04 M | 0.13 M |
| 6 Projectiles | 0.06 M | **25.7 M** | 7.1 M | 0.02 M |

* Unit-weighted figures are dominated by ammunition (class 6: 1 % of auctions, 37 % of genuine units). Any unit-weighted KPI must be stratified.
* Gear (armor + weapons + no-class suffix items) has the worst label quality: per genuine sale there are ≈ 2 unknowns and ≈ 1 cancellation.

## 8. Systematic biases (ranked by likely impact)

| # | Bias | Direction | Evidence | Affects |
|---|---|---|---|---|
| B1 | Unknown endings weighted as sales (p_sold ≈ 0.33–0.50) | demand ↑ | 2/48 own unknowns sold | velocity, P25–P90, fill table labels, flips fair value, crafting sell time |
| B2 | Fast sales invisible to hourly snapshots | demand ↓ | 91 of ≈127 own sales never in API | same as B1, especially liquid items |
| B3 | Relist rule labels real sales as cancellations | demand ↓ | 8/10 on own posts | commodities with repeated identical stacks |
| B4 | Sale-check factor 1.42 applied to all items | demand ↑ | computed on the in-API subset, ignores B1 weights | every item of the market |
| B5 | Own results are a selected sample (what the player chose to post, at the cheapest) | calibration offsets | by design; plus sold-only API cases (A3-06) | promised vs achieved, fill-table offset, both A/B |
| B6 | Missing item class for 42 % of items | gear/class rates | §2 | gearprice class layer, item-class pooling |
| B7 | Unit weighting dominated by ammunition | aggregate KPIs | §7 | any pooled unit metric |
| B8 | Event vs availability time not stored (API ingest time, Data.lua load time) | look-ahead in replays | A2-36 | backtests, promise check |

## 9. Impact on decisions (where the data allows)

* **Pricing (commodities)**: the live price is "cheapest − 1c" in ≈ 99 % of cases, so demand errors mostly change the *displayed* chance, the Wait/sell-now advice, the "post fewer" warning and the floors — not the posted price. Own commodity results are good (§11 Baseline: 74–99 % sell-through by duration).
* **Pricing (gear)**: labels are worst here (B1, B3, B6) and the economic stakes are deposits. Not measurable on this backup (suffix bug).
* **Flipping**: fair value uses `sales_hourly.sold` (includes cancellations, A2-11) and min listings; 2 real buys in the DB — no evidence either way.
* **Crafting / portfolio**: sell-time and liquidation values inherit B1–B4; no realized crafting P&L exists to measure the effect.

**Quantification that is not possible today:** the market-wide precision of the relist/undercut rules and of unknown weights (needs labelled market events, e.g. own posts deliberately left to expire, or in-game scans at higher frequency on a sample of items).

## 10. Operational reliability (logs)

| Job (02-12 → 13-12) | Runs | Failed | Median s | p95 s | Max s |
|---|---|---|---|---|---|
| statistics | 422 | 37 (33 on 02–03-12 "database is locked", before the file split) | 153 | 493 | 5,249 |
| download | 548 | 4 | 18.6 | 170 | 1,352 |
| addon import | 3,313 | 1 | 3.4 | 20.7 | 932 |
| backup | 9 | 0 | 127 | 1,083 | 1,083 |

Since 04-12: 3 statistics failures (one crash on 07-12; two `WinError 32` on `work/stats-work.db` locked by another process on 12-12), 1 download 502 from Battle.net, 1 download crash. Backups: daily, `quick_check` ok, ≈ 5.3 GB per set, **restore never tested**.

Live `Data.lua`: 13.3 MB, 69,849 distinct constants = **27 % of Lua's 262,143 per-function constant limit** (A5-13 measured: not an immediate risk, needs a guard). Its `realms` table is empty (market Auto falls back on the auctioneer's faction; verify in game).
