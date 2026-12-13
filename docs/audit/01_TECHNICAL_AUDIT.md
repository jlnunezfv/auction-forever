# 01 — Technical Audit

Phase 0 audit, 13-12-2026, `main` at 88c9f24 (PR #96). Workstream A (with the code parts of B, D and E).

## 0. How this audit was done

* Five independent read-only specialist reviews, each with its own brief and no shared conclusions:
  A1 pricing chain, A2 sales inference and data engineering, A3 evaluation and experiments, A4 buy/craft/portfolio economics, A5 addons and in-game reliability. Full reports with every finding, file:function:lines, evidence, fix and test: `docs/audit/specialist/A1…A5_*.md` (204 findings). Throwaway demonstrations: `docs/audit/evidence/`.
* The lead auditor re-checked the most important claims in the code and on the real data (02_DATA_QUALITY_REPORT.md) and **overruled specialists where the data disagreed** (section 8).
* All automated checks were run (section 6).
* Both context documents were treated as claims. Where they are wrong, it is said (section 7).

Classification used everywhere: **CD** Confirmed defect · **CMW** Confirmed methodological weakness · **PD** Potential defect · **UA** Unvalidated assumption · **TD** Technical debt · **IO** Improvement opportunity · **DI** Documentation inconsistency. "Verified" = re-checked by the lead in code (**code**) or on the real backup (**data**).

## 1. Architecture and dependencies

```
Battle.net API ──hourly──> download (process) ──> history.db ──> statistics (sandbox process) ──> stats.db ──> broker_export ──> Data.lua
                                                       ▲                                                                       │
In game: Scanner (scans, mails) + Price Broker (posts, buys, inventory, recipes, ledger) ──SavedVariables──> addon import ──> addon.db
                                                                                                                               │
Price Broker (Lua) re-prices live with the order book: Data.Suggest / GearPlan / WallPrice / floors / Wait ◄────────────────────┘
TSM ◄── OribosExchange bridge ◄── Price Broker
```

* App: 81 Python modules (29,829 lines incl. GUI), PySide6 only, no numpy; three SQLite files (WAL, ATTACHed); 20 migrations; 286 tunable parameters (`tuning.py`, count verified).
* Addons: Scanner 1.8.0, Price Broker Forever 2.4.0, OribosExchange bridge 1.1.0, all `## Interface: 16001` (verified in the .toc files). App 2.0.<build>.
* The pricing decision is split across **three engines** (A1-01, verified code): the Python queue model chooses `p2/p8/p24/rec`; the fill table supplies the displayed chances `c2/c8/c24`; Lua `Data.Suggest` overrides the price live. This is the single most important architectural fact of the project.
* Critical external dependencies: undocumented Blizzard Forever endpoints; `C_AuctionHouse` behaviour on the Forever client (not equal to Retail); TSM's Oribos Exchange hook; the user's local TSM install read at runtime (licence-constrained); GitHub Actions artefacts for updates.

## 2. Functional status

| Area | Status | Evidence |
|---|---|---|
| API download, retention, backup | **Operational** | 548 downloads, 4 failures since 02-12; daily backups ok |
| Statistics in sandbox | **Operational**, slow (p95 8 min, max 87 min) | job-runs.jsonl |
| In-game scan import and matching | **Operational**; 28.6 % 1:1 | 02 §4 |
| Mail import | **Operational**; cash reconciles ≈ 97 % with the ledger | 02 §5 |
| Commodity selling via Price Broker (cheapest − 1c) | **Operational and validated by outcomes**: 74 % (2 h) to 99 % (24 h) sell-through, ≈ 0.2 g deposits lost in 12 days | 11 §3 |
| Gear selling | **Operational, economically weak**: deposits ≈ 1/3 of gross (report §9.1); not measurable on the backup (suffix bug) | 02 §5 |
| Displayed probabilities | **Implemented, partly wrong** for the final price (A1-02); under-promise by 2–20 points on own posts | 04 |
| Gear plan by suffix (PB 2.2), wall rule (2.3), fill table (2.4 app), rules A/B (2.4) | **Implemented, not validated in game, no outcome data yet** | report §21; backup predates install |
| Broker Buy | **Implemented, barely used** (2 buys recorded), guards incomplete (A5-01, A4-12) | 02 §5 |
| Flipping | **Implemented, no evidence of value** (0 valid flips on 05-12; 2 real buys) | |
| Crafting / Shuffle / material risk | **Implemented, partially validated** (backtests in text only, A3-41); no realized crafting P&L | A4-20…A4-29 |
| Portfolio / Gold ledger | **Operational with accounting defects** (A4-30, A4-35) | |
| Checks of the method, Reconfigure | **Operational, overstated** ("out of sample" claims, backtest variant mismatch) | A3-14, A3-21, A3-27 |
| Old objective A/B (20 % arm B) | **Running, almost no treatment** in Smart mode (A1-24) | |
| Rules A/B | **Running since 12-12 ~13:00, cannot conclude** (pilot) | 04 §3 |
| TSM bridge | **Implemented, not validated in game** | report §21 |
| `pricing.py` | **Obsolete** (unreferenced, A1-35) | |
| `sellplan.py` (DP plan) | **Computed but never exported** to the addon (A1-20) | |

## 3. Confirmed defects and weaknesses that matter most

Priority per 09_PRIORITIZED_BACKLOG.md. All rows below were re-verified by the lead.

| ID | Class | Finding | Where | Verified |
|---|---|---|---|---|
| A5-01 / A4-11 | CD | Broker Buy unit cap never decreases for flip and buy-list entries (`since` only exported for craft entries) → the same flip can be re-bought | `Buy.lua:Buy.Remaining:530-541`; `crafting.py:1103-1125`; `broker_export.py:464` | code |
| A5-04 / A2-25 | CD | Created auction id attached to the **newest** unassigned post (LIFO) → swapped ids on quick posts, corrupts post↔mail truth | `Post.lua:Post.NoteAuctionID:184-200` | code |
| A1-02 | CD | SELL line shows the chance of `rec` for any lower price and a **hard-coded 80 %** for prices between `rec` and `p_h` | `UI.lua:UI.Decision:1315-1329` | code |
| A1-12 | CD | Gear plan uses a hard-coded 5 % cut (neutral AH takes 15 %) | `UI.lua:1404` | code |
| A3-06 | CD | Own "API" cases added only when **sold** → biased truth set used by calibration (×5), offsets, fill-table offset, both A/B | `ownresults.py:cases:395-413` | code |
| A3-14 | CD | Settings backtest runs **without the reserve floor**: "current settings" == "no floor" | `analysis.py:703-707` vs `:777` | code + **data** (identical rows in `kpi_checks`) |
| A2-01 | CD | Auction that vanishes and comes back is never reopened → permanent phantom sale | `history.py:record:612-618,707-714` | **data**: 20,369 rows |
| A2-03 / A2-04 | CD / CMW | Sale-check factor ignores the unknown weights already counted and is measured on a selected subset; applied by default to all demand | `checks.py:sale_check:110-132`; `analysis.py:634-662` | code + **data** (factor 1.42 vs ≈ 0.85 recomputed) |
| A2-06 | CD | Online cancellation threshold hard-coded (`history.CANCEL_UNDERCUT=0.95`); the Settings value only affects the batch re-check | `history.py:100,670` | code |
| A4-17 | CD | Buy source (flip/list/craft) dropped on import: every purchase becomes "buy tab" → craft materials appear as failed flips | `ownresults.py:143-151` | code |
| A4-35 | CD | `/reload` writes a logout row but no login row → session hours undercounted | `Ledger.lua:395-435`; `goldledger.py:sessions:270-298` | **data**: 115 logouts vs 91 logins; 43.6 h vs 55.4 h activity proxy (−21 %) |
| A3-03 | CMW | Rules-A/B arm never logged at post time; re-derived by hash later (re-labels history on any settings change) | `Post.lua:Log:64-80`; `rulesab.py:69` | code + schema (`my_posts` has no arm) |
| A3-01 | CMW | A/B metric "net per post" conditions on posting; Vendor/Disenchant/Wait decisions not logged | `rulesab.py:71-81`; `Data.lua:629,656` | code |
| A1-10 | CMW | Gear EV omits the value of the unsold item (vendor/DE later) → sends to vendor too early (threshold 44 % vs ≈ 23 % in the realistic example) | `Data.lua:GearPlan:609` | code |
| A1-01 / A1-03 / A1-05 | CMW | Price chosen by one model, chance shown by another; Smart ≡ undercut; Python `rec` can become Wait in Lua | `filltable.py:264-304`; `Data.lua:725-766` | code |
| A2-02 | CMW | Unknowns weighted as sales without the cancellation checks | `kpis.py:_UNITS:266-278` | **data**: 2/48 own unknowns sold vs weight 0.33 |
| A1-18 / A4-05 | CMW | Six inconsistent residual/liquidation values across modules | see A4 §2 table | code |
| A4-01 | CMW | Flip selector multiplies an expected profit by P again (plus CVaR) | `flipbudget.py:value:78-85` | code |
| A4-06 / A4-07 | CMW | Flip half-life gate passes random walks; sigma under-estimated → BH p-values invalid | `flipping.py` | simulation (evidence/sim_*.py) |
| A5-15 | CD | A bad SavedVariables file is copied every 5 min and rotates the good copies out (KEEP 10) | `ingame.py:check` | specialist (not re-run) |
| A2-32 | CMW | Backups rotate even if the new one fails its check; quick_check only; restore never tested | `backup.py` | specialist + logs |
| A2-27 / A5-12 | CMW | Silent truncation by addon log caps (500 posts/buys, 5,000 mails, 3 scans) | addon + import | specialist |

Potential defects that need the in-game tests before anyone calls them defects (05_IN_GAME_TEST_PLAN.md): A5-02/A4-12 commodity buy guard uses the quote's (likely average) unit price and does not cap quantity; A5-03 re-quote ignored; A5-06 confirmed post reuses a bag slot captured up to 120 s earlier; A5-07 the addon overwrites the game's confirmation StaticPopup; A5-05 posts logged before server confirmation; A5-11 a partial scan saved as complete; A5-10 unattended `ReplicateItems` retries.

## 4. Contradictory rules and redundant parameters

* Smart mode rule 4 (`min(undercut, appPrice)`) is undone by rule 5 (never below undercut) → Smart ≡ Undercut whenever undercut ≤ 1.5 × app price (A1-03).
* Python's bait skip vs Lua undercutting the bait (A1-04).
* Reserve floor (2 %/day, no probability) vs timing advice (1 %/day, 5 % threshold) give opposite advice on the same card (A1-14).
* Four carry/wait costs (1 %/day ×2, 2 %/day, implied ≈ 5.6 %/day in the gold-per-hour objective) and three different 0.85 haircuts (A1-19, A1-36).
* Two "post fewer" rules (d24 vs vel × wallHours) (A1-31).
* Two post↔mail pairing algorithms with different rules (`ownresults.cases` exact quantity 24 h vs `sellresults.pair` unit FIFO 48 h) (A2-24, A3-28).
* `FLOOR_RULE` and `RESERVE_RULE` both feed the floor; `STRICT_TARGET` inert once recalibration is on (A1-36).
* Two separate 5 % undercut constants (A2-06).

## 5. Technical debt, duplicated and obsolete code

* Rules duplicated in Python and Lua (pricing, cuts, deposits, cancellation, faction maps, mail dedupe) — the main source of divergence (A3-44, A2-40).
* Obsolete: `pricing.py` (A1-35), `delete_source` path that would delete a SavedVariables file before mails are imported (A2-41), legacy circular listing-time inference in migration 18.
* Cross-file atomicity: `sandbox.publish` and migrations 19/20 write two WAL files in one "transaction" (not atomic on crash) (A2-31).
* No fsync on Data.lua replace (A1-29/A2-42), Data.lua has `formatVersion` but no checksum or minimum version (A5-22).
* Addon install not atomic; backups in `data/addon-backup` but no restore path (A5-23).
* 286 user-editable parameters, most of which are engineering constants (Auditoría §10 agrees).

## 6. Tests and static checks (run 13-12-2026)

| Check | Result |
|---|---|
| App tests (`pytest`, Qt offscreen) | **450 passed**, 0 failed (4 GUI tests skip without `libEGL`; with it installed, all run) |
| Addon tests (lupa, `unittest`) | **199 passed** |
| ruff | clean |
| mypy (listed modules) | clean |
| Line coverage (app) | **85 %**; core models 92–100 % (sellmodel 97 %, saleclock 100 %, wallrule 100 %, filltable 87 %, ownresults 76 %, cancellations 69 %, sellplan 70 %); `gui/app.py` 0 % |
| Network in tests | Some tests try to reach `www.wowhead.com` (blocked here; they still pass) — tests should not touch the network |

What the tests **do not** prove (A5-30): Blizzard behaviour (click restrictions, taint, real dialog flow, event order, quote semantics, throttling, partial pages, suffix item keys, mail behaviour, SavedVariables writer, /reload and disconnect). There are no point-in-time/leakage tests (A3-45), no tests that one shared fixture produces the same price in Python and Lua, and several tests assert the current (wrong) behaviour (e.g. `test_price_broker.py:1082` for LIFO ids).

## 7. Corrections to the context documents

Technical report (informe técnico):
* `rec_journal` is in **addon.db**, `kpi_own_offsets` in **stats.db**, `auction_bounds` in **history.db** (report §3.3 says otherwise) — verified in the backup schema.
* §8.3 reserve = max over d = 0..D; the code uses d = 1..D (A1-32).
* §10.2 omits that rule 5 erases rule 4 (Smart ≡ undercut) (A1-34).
* §10.4 "sin pasar de las unidades pendientes" is true only for craft materials (A5-01).
* §4.1 "after a long gap almost everything stays unknown" — VERY_LONG listings become sold, SHORT/MEDIUM expired (A2-34).
* §21 "the backtests use today's reserve floor" — they use **no** reserve floor (A3-14).
* §4.6 "52 auctions, factor 1.5": the stored check now has 144 auctions and 1.42; the formula itself is biased (A2-03).
* The validation figures for the fill table (254 posts, Brier 0.184), gear (166,353 auctions, +0.45 g) and the wall (+3.5 %) are **not reproducible from the repository**; they exist only as text (A3-31, A3-38). The fill-table offset was fitted on the same posts it was scored on.

External review (Auditoría integral):
* "Data.lua posicional es frágil": positions are resolved by name through the `fields` list sent in the same file; the real gaps are no checksum/minimum version and silent load failure (A5-21).
* Its gear example (10 g, P 20 %, vendor 2 g) is reproduced exactly by the real `Data.GearPlan` (A1-10) — the review was right.
* Its power figure (≈ 355 per arm for 60 % vs 70 %) is confirmed (A3-05).
* Its "sold/expired confusion" concern is confirmed and quantified (02 §3.1).

## 8. Where the lead overruled or qualified a specialist

* **A4-35 (ledger /reload)**: the specialist's replay showed a 6× inflation of gold/hour. On the real ledger the undercount of hours is **≈ 21 %** overall (43.6 h vs 55.4 h activity proxy; one character −46 %). Defect confirmed, impact smaller.
* **A5-13 (Data.lua constant limit)**: mechanism confirmed in lupa, but the real file has 69,849 distinct constants = 27 % of the limit. Priority lowered to P2 (add a guard).
* **A2-03**: the specialist's synthetic example gave 1.40 vs 1.08. The real sample gives 1.42 stored vs ≈ 0.85 recomputed — the bias is real and larger in effect (it flips the direction).
* **A2-28 (duplicate mails)**: 50 candidate pairs exist, but they cannot be told apart from genuine repeated 1-unit sales; kept as UA, not CD.
* **Relist rule (new, lead)**: 8 of 10 own auctions labelled `relist` were real sales (02 §3.1). Not in any specialist report; added as **L-01**.
* **Fast sales invisible (new, lead)**: 72 % of own sales with an id never appeared in an API snapshot. Added as **L-02**.
* **Item metadata (new, lead)**: 42 % of items have no class. Added as **L-03**.

## 9. Execution environment limits

* Single user, single PC; statistics take 2.5–8 min per run; the VM used for audits has 2 CPUs and ≈ 100 MB free disk (analysis must read the backup files in place, read-only).
* Game ↔ app exchange only at `/reload` or logout; prices up to ≈ 1 h old plus reload delay.
* No way to observe Blizzard behaviour except by the player executing tests (05).
* GitHub Actions budget is small (Windows minutes count double): CI runs Linux tests on PRs only.
