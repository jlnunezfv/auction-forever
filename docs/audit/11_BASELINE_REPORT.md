# 11 — Baseline Report

Phase 0 audit, 13-12-2026. The state of the system **before** any Phase 0 fix, so that every later change can be compared against it. All numbers come from the read-only backup `history-/stats-/addon-20261212-121944.db` (taken 12-12-2026 ≈ 11:20 UTC), house 114 (PvE Horde), via `dataquality.py` and the queries in `evidence/`. The backup predates the install of PRs #91–#96 (≈ 12:47 UTC), so it contains **no data from the wall rule, gear plan by suffix, fill table or rules A/B**, and still has the suffix mail bug (30 sold mails of suffix items with no item id).

Status labels follow 07: **Measured** (L1), **Estimated** (inference or proxy).

## 1. Data coverage (Measured)

| Metric | Value |
|---|---|
| API snapshots | 308 in 309.9 h (99.1 %), median interval 60.6 min, 2 gaps > 2 h (max 4.0 h), 4 mass disappearances |
| Ended auctions | 18,492,992 |
| — sold (clean signal) | 4,289,513 (68.5 M units) |
| — relist | 3,004,556 (14.8 M units) |
| — undercut | 101,781 (8.6 M units) |
| — expired | 4,886,691 (50.3 M units) |
| — unknown | 6,210,451 (77.6 M units; mean p_sold .425; weighted ≈ 35.4 M units ≈ 34 % of model demand) |
| Open auctions | 465,495 |
| Reappeared after ending (A2-01) | 20,369 |
| Unknown with no clock | 567,278 |
| Items without item class | 3,331 / 7,915 (42 %); 3.65 M ended auctions without class |
| In-game scans (complete) | 100; 28.6 % matched 1:1, 69.7 % ambiguous, 1.8 % not found (67.6 % matched by units) |

## 2. Own activity and reconciliation (Measured)

| Metric | Value |
|---|---|
| Posts recorded (`my_posts`) | 402 (291 Smart, 95 unknown mode, 8 app, 8 undercut) |
| Posts with a game auction id | 295 |
| Posts never seen by the API | 110, of which 91 sold → ≈ 72 % of own sales invisible to hourly snapshots |
| Mails | 248 sold, 170 expired, 0 cancelled; 62 skipped; 35 / 418 linked to an API auction (8.4 %) |
| Possible duplicate mail pairs | 50 (indistinguishable from genuine repeats) |
| Ledger vs mails | 155 vs 151 sales; 69.75 g vs 68.13 g (≈ 97.7 % agreement) |
| Posts vs deposits in ledger | 235 = 235 |
| Real purchases (`my_buys`) | 2; buy tries 3 |
| Recommendation journal rows | 45,112 |

## 3. Selling results, last 60 days (Measured, `sellresults`)

| Metric | Value |
|---|---|
| Gross | 69.55 g |
| AH cut | 3.47 g |
| Deposits lost | 12.39 g (+ 8.49 g still pending on listed posts) |
| **Net** | **53.69 g** |
| Sell-through | 74.1 % |
| Status of posts | sold 164, expired 161, waiting 58, listed 17, partly sold 2 |
| Extra margin of Smart vs cheapest | 4.1 % of gross |

Commodities by listing duration:

| Duration | Posts | Sell-through | Net |
|---|---|---|---|
| 2 h | 37 | 73.8 % | 3.12 g |
| 8 h | 102 | 83.9 % | 12.59 g |
| 24 h | 28 | 99.4 % | 6.12 g |

Gear: **not measurable on this backup** (suffix pairing bug). The earlier memo figure (119 gear posts, 40 % sold, 31.9 g gross, 10.1 g deposits lost) came from a corrected script outside the repo and is not reproduced here.

## 4. Label quality against own outcomes (Measured on own posts with an id)

| API label | → real outcome |
|---|---|
| sold | 23 sold |
| expired | 61 expired |
| relist | 8 sold, 2 expired (rule wrong 8/10) |
| unknown | 2 sold, 46 expired (mean weight 0.333 vs 0.04 observed) |

Stored sale-check factor 1.4167 (true 34 / counted 24); recomputed with unknown weights ≈ 0.85.

## 5. Model scores stored by the app (Estimated; leakage caveats in 04 §5)

| Check | Value |
|---|---|
| Holdout survival model | Brier .1507, ECE .055 (raw .1844) |
| Promised → achieved (own posts) | 2 h .19 → .21; 8 h .41 → .49 (n = 297); 24 h .69 → .89 |
| Journal 8 h (n = 16) | .465 → .8125 |
| Settings backtest | "current settings" = "no floor" (131 cases, .5115, 3,742.83) — A3-14 |
| Objective A/B | arm A 243, arm B 70 cases |
| Item grades | A 0, B 1,557, C 53,024; velocity < 0.1/h for 61 % of items |

## 6. Gold ledger, 06-12 → 12-12 (Measured cash; hours Estimated)

| Source | Gold |
|---|---|
| vendor_sell | +93.1 |
| ah_sale | +69.7 |
| quest | +41.1 |
| loot | +23.5 |
| ah_deposit_back | +8.1 |
| ah_cut | −3.5 |
| ah_deposit | −18.2 |
| vendor_buy | −24.3 |
| ah_buy | −41.0 |
| training | −46.0 |

Logins 91 vs logouts 115 (A4-35). Session hours 43.6 h vs activity proxy 55.4 h (−21 %). Proxy North Star (07 §2): AH net cash 15.1 g → 0.35 g per ledger hour (0.27 g per activity hour). **Not an incremental measure.**

## 7. Operations (Measured, `work/job-runs.jsonl`, 02-12 → 13-12)

| Job | Runs | Failed | Median s | p95 s | Max s |
|---|---|---|---|---|---|
| statistics | 422 | 37 (33 "database is locked" on 02–03-12) | 153 | 493 | 5,249 |
| download | 548 | 4 | 18.6 | 170 | 1,352 |
| addon import | 3,313 | 1 | 3.4 | 20.7 | 932 |
| backup | 9 | 0 | 127 | 1,083 | 1,083 |

Other: 12-12 WinError 32 on `work/stats-work.db`; live Data.lua 13.3 MB with 69,849 distinct constants (27 % of Lua's 262,143 limit); `realms = {}` empty; `fields` includes `abOld`.

## 8. Automated quality (Measured, 13-12-2026)

App tests 450 passed; addon tests 199 OK; ruff clean; mypy clean (36 files); line coverage 85 % (sellmodel 97 %, saleclock 100 %, wallrule 100 %, filltable 87 %, ownresults 76 %, cancellations 69 %, sellplan 70 %, GUI 0 %).

## 9. How to refresh this baseline

```
python -m auction_forever.dataquality "<data>\backups" <stamp>
```

Run on a backup stamp taken after each stage of 10; compare sections 1–7. The rules A/B pilot and the new rules need a backup taken after ≈ 27-12-2026.
