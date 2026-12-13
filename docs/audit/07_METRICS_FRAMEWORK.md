# 07 — Metrics Framework

Phase 0 audit, 13-12-2026. Every metric states whether it is **Measured** (computed from L1 events today), **Estimated** (computed today from inference or proxies, with its bias), or **Needs instrumentation** (cannot be computed until something is logged).

## 1. North Star

**Incremental Net Gold per Active Player Hour (INGPAH)**

```
INGPAH = (Net AH gold with the tool − Net AH gold of the baseline policy on the same opportunities)
         / hours the player spent at the auction house and mailbox
```

* *Net AH gold* = AH sales − AH cut − deposits lost − cost of goods bought for resale or crafting (FIFO) + vendor / disenchant value of items the tool sent there.
* *Baseline policy* = the **Champion** (04 §4.6, §6): commodities at cheapest − minimum valid decrement, 24 h; gear at max(vendor, DE, AH at cheapest same-suffix − 1c); no flips; no crafting advice.
* *Active hour*: time with the AH or mailbox open, plus time in the app's Sell/Buy pages (not logged-in time; A4-36).

**Status: Needs instrumentation.** Three missing pieces: (1) the counterfactual needs the Decision Journal's per-opportunity baseline candidate (06); (2) AH-active time needs `AUCTION_HOUSE_SHOW/CLOSED` and `MAIL_SHOW/CLOSED` timestamps per character; (3) cost of goods needs the buy source kept on import (A4-17) and lot origin. Until then, report the **proxy** in §2 and label it as such.

## 2. Proxy North Star available today (Estimated)

`Net AH cash per logged-in hour` = gold-ledger AH sources (ah_sale + ah_cut + ah_deposit + ah_deposit_back + ah_buy + ah_cancel) / ledger session hours.

On the backup (06-12 → 12-12): AH net cash = 69.7 − 3.5 − 18.2 + 8.1 − 41.0 = **15.1 g** over ledger sessions of **43.6 h** → **0.35 g/h**; with the activity proxy (55.4 h) → 0.27 g/h. Biases: session hours undercounted by ≈ 21 % (A4-35 `/reload` bug); purchases include materials consumed by crafting (cash, not profit); logged-in time includes questing (vendor_sell 93.1 g and quest 41.1 g are larger than AH sales). **No incremental claim is possible from this number.**

## 3. Secondary metrics

| Metric | Definition | Status | Source today | Missing |
|---|---|---|---|---|
| Net realized AH profit | sales − cut − deposits lost − FIFO cost | Estimated | `my_auction_results`, `my_buys`, ledger | buy source (A4-17), lot origin, craft costs import |
| Sell-through by type × duration | posts sold / posts resolved | **Measured** | `my_posts` + mails (L1) | suffix pairing fix for gear (A2-23) |
| Deposits lost per post and per gold sold | Σ deposits of expired/cancelled / posts, / gross | **Measured** | mails, ledger | — |
| Time to sell | sale time − post time | Estimated | mail time minus estimated delay (A2-22) | in-game sale time or invoice delay offset |
| Price vs cheapest at post | unit price / cheapest other | **Measured** | `my_posts.lowest` | — |
| Promise calibration | shown chance vs achieved, by horizon | Estimated | `kpi_checks` promise check (scores `rec` chance, not the shown one, A3-27) | journal shown chance (06) |
| Recommendation acceptance | posts at the suggested price / posts | **Measured** (posts only) | `my_posts.suggested`, `price_mode` | non-post decisions (06) |
| Gold per AH-active minute | net AH gold / AH-open minutes | Needs instrumentation | — | AH/mail open-close events |
| Capital at risk | holdings at liquidation + listed + active deposits | Estimated (current only) | portfolio, myauctions | daily snapshots |
| Inventory turnover | COGS / average inventory value | Needs instrumentation | — | daily inventory snapshots |
| ROI of flips | flip profit / capital used | Estimated | `flipresults` | A4-17/A4-18 fixes; volume (2 buys) |
| Data freshness | age of newest snapshot, scan, mail import | **Measured** | `freshness.py` | — |
| Job reliability | failures, p95 duration per job | **Measured** | `work/job-runs.jsonl` | alerting |
| Label quality | share of endings at L1/L2/L3/L4 | **Measured** (new) | `dataquality.py` | — |

## 4. Guardrails (must not get worse when a rule changes)

1. Deposits lost per day (7-day rolling).
2. Unsold inventory value held > 7 days.
3. Median time to sell by type.
4. Share of decisions shown on stale data (Data.lua older than 24 h, search incomplete).
5. Job failures per day and statistics p95 duration.

A change is rolled back if a guardrail deteriorates beyond its pre-registered bound with a 95 % cluster-bootstrap interval excluding zero.

## 5. Reporting rules

* Every number shows its status (Measured / Estimated / Needs instrumentation) and evidence level (02 §6).
* Every rate shows *n* and a 95 % interval (two-way cluster bootstrap by item and day for own posts).
* No metric mixes L3 inference with L1 outcomes without showing both parts.
* No "gold earned by the tool" figure is shown until INGPAH is measurable; until then the UI says "gold from AH sales" (cash).
* Metrics are computed by one module (proposed `metrics.py`) and stored with `policy_version` so that before/after comparisons use the same code.

## 6. Instrumentation backlog (from this framework)

| # | Instrument | Unblocks | PR (10) |
|---|---|---|---|
| I1 | Decision Journal v2 (06) | INGPAH counterfactual, acceptance, calibration of shown chance | PR 6, 8, 9 |
| I2 | AH/mailbox open-close timestamps per character (Ledger.lua) | active hours | with PR 5 |
| I3 | Ledger session fix on `/reload` (A4-35) | session hours | PR 5 |
| I4 | Buy source kept on import (A4-17) | cost of goods, flip ROI | PR 5 |
| I5 | Daily snapshot of inventory and listed value | turnover, capital at risk | later |
| I6 | `dataquality.py` run on every backup, results in `kpi_checks` | label-quality trend | later |
