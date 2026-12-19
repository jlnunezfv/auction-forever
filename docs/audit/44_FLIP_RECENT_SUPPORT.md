# 44 — Flip resale price without recent support (Earthroot, December 2026)

Status: PR open, **not merged, not released** (the product owner's authorization is
required before merging or publishing). Scope: the flip recommendation that feeds the
Buy list only. The 30-day fair value, the calibration, Sell prices and the buy limits
are unchanged.

Evidence and scripts: `docs/audit/evidence/44_flipsupport/`. Every database was read
read-only (`?immutable=1`, daily backups or the live file); nothing was written.

## 1. The question

On 18 Dec 2026 the app listed Earthroot (2449) as a clear flip: buy about 4,300 units
under 59c and post them at 1s 46c. The player bought 4,302 at 37c and posted them at
1s 46c. Earthroot had not sold near 1s 46c for days. Was the advice wrong, and why?

Answer: yes. The resale price came from sales of before the herb crash of 15-18 Dec,
and no part of the flip checked that the price had sold recently.

## 2. Reconstruction of the recommendation the player acted on

| What | Value |
|---|---|
| Market | PvE Horde, house 114 (region eu) |
| Statistics run | `1797621462-d39dd695306f`, settings hash `d39dd695306f` |
| App | 2.0.550 (`model_versions` 1/2.0.550/35ca17f8/...). The flip, analysis, sellmodel, survival, holdout, ownresults, kpis, broker_export and filltable code is identical in 2.0.550 and `aa6e945` (2.0.567) |
| Newest scan read | 1797621439 = 18 Dec 19:17 UTC |
| Data.lua (PriceBrokerForever_Data) | generatedAt 1797621817 = 19:23:37 UTC; loaded by Price Broker 2.12.0 at 20:09 (settings hash eb7d1c14) |
| Buy (`my_buys` 6, `my_buy_tries`) | 20:12 UTC, 4,302 units at 37c average, max price 59c, target 1s 46c, purpose flip, data of 1797621510 |
| Posts (`dj_decision`, `my_posts`) | 11 posts of 402-420 units at 1s 46c, 2 h, 20:13-20:20 UTC; reasons USER_MODE, FLIP_RESALE; the search screen showed 19,726 units below and a cheapest of 39-40c |
| `rec_journal` | Earthroot flip_ok 1, resale 1s 46c, without a break from 18 Dec 01:24 to 19 Dec |

Code path: `kpis.compute_kpis` → `analysis.market_v2` → `flipping.is_candidate`
(buy price far under the fair value) → `flipping.analyse` (sweep of the cheap listings,
resale price, chance, profit, FDR) → `item_kpis.flip_*` → `broker_export.shopping`
(AUTO_BUY_LIST: every `flip_ok = 1`) → Data.lua `shopping` → Price Broker Buy tab.

The point-in-time rebuild at the 19:17 scan (`claude-pit.py`, live history, the
hazard model of the 13:25 run) gives **4,302 units, max buy 59c** (exact), daily
demand q50 14,342.4 (exact), resale 1s 45c (stored 1s 46c: P90 rounding), chance
0.942, fair value 96c, z −13.8. The method was validated against the exact 13:25 run
of the 18 Dec backup: percentiles, fair value, buy VWAP and flip 4,103 / 87c / 1s 46c
identical, chance 0.9439 vs 0.9440 (`pit-val.json`). Known approximations: auction
outcomes and cancellation signs are read as they are now, partly bought auctions with
their units left now, the hazard model of another run, gold read now.

The runs of 18 Dec 13:25 (backup, app 2.0.535) and 19 Dec 07:28 (live, app 2.0.567,
`1797665271-99e732f3a600`) were reproduced **exactly** from the stored state
(`claude-recon.py`, `recon-2449.json`): 4,103 / 87c / 1s 46c / 0.944 and
4,266 / 57c / 1s 45c / 0.905.

## 3. Where each number came from

### Fair value 92c (19 Dec) / 96c (18 Dec 19:17)

`FAIR_SOURCE = 1`: the daily average price of the **inferred** sales (auctions that
disappeared before their end, `sales_hourly` sold_value / sold) of the last 30 days,
through a Hampel filter (window 3, k 3) and a Kalman local level whose drift is about
1 standard deviation a week. Daily averages (19 Dec run):

| Day | 14 Dec | 15 Dec | 16 Dec | 17 Dec | 18 Dec | 19 Dec (to 07:27) |
|---|---|---|---|---|---|---|
| Average sale (fair-value input) | 1s 53c | 81c | 89c | 1s 07c | 82c | 30c |
| Units in that average | 17,820 | 14,538 | 16,890 | 9,599 | 23,751 | 3,743 |
| Genuine sales VWAP (cancellations removed) | — | 78c | 83c | 1s 01c | 63c | 29c |
| Genuine units | — | 10,831 | 12,125 | 7,036 | 14,818 | 2,831 |

The filter replaced the 30c of 19 Dec by 85c (the neighbours' median: a lone low day
looks like bait), and the level moved only to 92c. Its sigma is 0.036 (3.6 %), so a
buy at 57c gives z = −28.9: "extremely cheap" against a value of the past.

### Resale target 1s 46c

The highest price whose chance to sell the whole lot in 24 h is at least 0.85, among
candidates capped at the **P90 of 14 days of genuine sales** (1s 45c-1s 46c). The
chance comes from the survival model chosen by the holdout (lowest Brier score; hazard
coefficients `b_need −0.125`, `b_price −1.05`, 881 cases). Its features are the units
ahead and the lot against the **daily demand of 28 days** (q50 ~14,000-15,700 units a
day, mostly sold above 1s): the price term is weak, so the chance stays at 0.90-0.94
from 60c to 1s 60c. The queue-window model (the other candidate) gave 0.0 at 92c
and above. 

### The "recent" 29c-30c

The 19 Dec partial-day average of inferred sales (29.8c, 3,743 units) and the
cheapest listing (28c, 161 units). It reached the fair value only through the filter
above (replaced by 85c).

### Listed, confirmed and inferred

| Kind | Source | Earthroot |
|---|---|---|
| Listed | scans (`auctions` alive in the newest scan) | 19 Dec 07:27: 15,557 units, cheapest 28c; 3,999 units ≤ 57c, 14,034 < 92c, 15,501 < 1s 45c |
| Inferred sales | API disappearances, outcome sold, no cancellation sign | daily VWAP 1s 44c (29 Nov) → ~1s 30c → 99c (11 Dec) → 78c (15 Dec) → 63c (18 Dec) → 29c (19 Dec); last 24 h at 07:27: 13,964 units in 847 sales, median 44c, **0 at 1s 45c or more** |
| Confirmed sales | your mailbox | 130c and 139c (before the crash); the 37c buys appear as won mails (unlinked) |

Over 30 days about 155,000 genuine units sold at 90c or more and about 10,000 under
60c: the 30-day statistics were right about the past and wrong about the present.

### Quantity and demand

Units = DEMAND_SHARE 0.30 × the 24 h demand median (q50 14,221 at 07:28; 14,342 at
19:17) = 4,266 / 4,302, from 53 windows of 24 h (effective n 41.6) over the 28-day
engine window, i.e. mostly pre-crash demand at pre-crash prices.

## 4. Why the regime detector did not fire

`sellmodel.regime_change` flags a day when the median of its last 3 days leaves the
band of the previous 7 days ± 3 MAD, and needs **the last two days** flagged. On
19 Dec: day 19 Dec flagged −1 (median 55c < limit 69c), day 18 Dec not flagged
(76c vs limit 72c, because 17 Dec's 1s 02c sat in its 3-day window). The drop was
jagged (regime input 15-19 Dec: 72c, 76c, 1s 02c, 55c, 28c), so two flags in a row never
happened → 0.

## 5. The other herbs (19 Dec 07:49 statistics, scan 07:27)

| Herb | Lot | Max buy | Resale | Fair | z | Filter replaced 18 Dec | Regime 19/18 Dec | Genuine VWAP 17 → 18 → 19 Dec |
|---|---:|---:|---:|---:|---:|---|---|---|
| Earthroot | 4,266 | 57c | 1s 45c | 92c | −28.9 | no (19 Dec replaced) | −1 / 0 → 0 | 1s 01c → 63c → 29c |
| Briarthorn | 4,015 | 62c | 1s 91c | 1s 00c | −10.4 | yes | −1 / 0 → 0 | 1s 30c → 85c → 45c |
| Fadeleaf | 2,568 | 3s 04c | 4s 52c | 4s 43c | −6.1 | yes | −1 / 0 → 0 | 5s 97c → 3s 39c → 2s 05c |
| Mountain Silversage | 2,335 | 4s 30c | 5s 76c | 9s 23c | −44.8 | yes | −1 / 0 → 0 | 12s 86c → 5s 73c → 3s 67c |

The same cause holds for all four: a resale price from pre-crash sales, a fair value
the filter and the slow level keep high, a regime test that needs two flagged days.
(Silversage was rebuilt approximately: 2,335 / 4s 30c.)

## 6. The rule

`flipsupport.py`, after `flipping.analyse`, for every flip with units and a resale
price: in the last **W hours** before the newest scan (W = the flip's own listing
time, `flipping.HORIZON` = 24 h), did buyers take at least **SHARE × the lot's units**
at the resale price or above? Only genuine sales count (outcome sold, no cancellation
sign, `sold_quantity` units, the same definition as the fill table); **listings never
count**, so one cheap listing (the bargain itself) cannot hide or fake the support.

| State | When | Flip |
|---|---|---|
| supported | units sold at ≥ resale ≥ SHARE × lot | kept |
| stale ("data out of date") | the newest scan is older than MAX_AGE_H when computed, or less than MIN_COVERAGE of the window's hours have a scan | off |
| insufficient ("too few recent sales") | fewer units sold than SHARE × lot, or fewer than MIN_SALES sales | off |
| fall ("price fell") | enough recent sales, but under the resale price | off |

The check never makes up a new resale price: the flip keeps its numbers, is shown
with `flip_ok = 0` and the reason in Why not, and so stays off the buy list. New
columns: `flip_support`, `flip_support_units`, `flip_recent_units`,
`flip_recent_median` (Flips table: "Recent support", "Recent sales at").

Settings (Settings → Flipping; methodology section 8): `flip_support` on,
`flip_support_hours` 0 (= horizon), `flip_support_share` 1.0, `flip_support_min_sales`
5, `flip_support_coverage` 0.5, `flip_support_max_age` 6 h.

Why these values (design runs, §7): W = 24 h is the time the flip itself promises; a
48 h window kept Fadeleaf and Silversage on 19 Dec. SHARE 1.0 asks the market to have
absorbed one whole lot at the target in the time the flip needs; a 5-10 % tolerance
under the target changed nothing. MIN_SALES 5 separates a one-off gear item that sold
once or twice (insufficient) from a real price fall. The scans of house 114 had one
gap over 6 h (9.6 h on 16 Dec), never at a statistics run: stale is validated on
synthetic data only.

## 7. Results

Labels: a proposal "reached" when at least its units of genuine sales happened above
its resale price in the 24 h after the run (the pricing back-test rule, 89.5 %
agreement with own posts); runs whose 24 h are not over are censored. All proposals
with units (1,009 over 7 runs, all items, recommended or not).

**Design** (runs 11, 12, 13 Dec, used to choose the rule): 378 proposals, 86 reached.

| | Proposals | Reached |
|---|---:|---:|
| supported (kept) | 88 | 68 (77 %) |
| blocked | 290 | 18 (6 %) |
| — fall | 44 | 5 |
| — insufficient | 246 | 13 |

**Test** (runs 16, 17, 18 Dec and 19 Dec, not looked at while designing; the other
three herbs): 312 uncensored proposals.

| | Proposals | Reached |
|---|---:|---:|
| supported (kept) | 30 | 21 (70 %) |
| blocked | 282 | 19 (7 %) |
| — fall | 61 | 8 |
| — insufficient | 221 | 11 |

**Recommended flips that change** (flip_ok 1, all 7 runs): 28 recommended, **5 kept,
23 blocked**. Kept: Black Diamond 13 Dec (reached), Silverleaf, Purple Lotus and
Mountain Silversage 18 Dec 13:25, Waylaid Crate: Artisan Textiles 19 Dec. Blocked:
the four herbs on 18 Dec (Silversage only from 19 Dec), all 19 Dec herbs, 13 crafting
writs / crates / gems with 0-3 recent sales (insufficient), two one-unit items. Of
the uncensored recommended ones (16-17 Dec, 10 flips) none reached; the one blocked
recommended flip that later reached is item 15662 (1 unit, 18 Dec, censored).

**Hidden legitimate flips** (blocked, reached; none was recommended): design 18, test
19. A sample: Sealed Expert's Writ 13 Dec (247 units at 10s 94c, 85 sold above it in
the day before), Sealed Artisan's Writ 16 Dec (588 at 3s 90c, 0 above), Undeath Engine
11 Dec (71 at 79c, 0 of 330 above), Waylaid Crates 17 Dec (fall with 0-292 units above),
and one-unit gear (Worn Dagger, items 6337, 15501, 12027) that sold once or never in
the day before. They are near misses or illiquid items where "it sold before" is not
known; the rule cannot tell them from the herbs and hides them.

**Earthroot before and after**, read with the PR's code (`claude-fs-check.py`, the
window ends at the run's scan, no later observation):

| Run | Before | After | Last 24 h |
|---|---|---|---|
| 18 Dec 13:25 | flip 4,103 at ≤ 87c → 1s 46c | price fell | 12,692 units, median 72c, 221 at ≥ 1s 46c |
| 18 Dec 19:17 (bought) | flip 4,302 at ≤ 59c → 1s 46c | price fell | 14,781 units, median 65c, 221 at ≥ 1s 46c |
| 19 Dec 07:27 | flip 4,266 at ≤ 57c → 1s 45c | price fell | 13,964 units, median 44c, 0 at ≥ 1s 45c |

The Why not text at 19:17: "resale price not backed: price fell (last 24 h: 14,781
units sold, median 65c; 221 at 1s 46c or more, lot of 4,302)".

Scenarios (unit tests `tests/test_flipsupport.py`): crash with recent sales → fall;
gradual decline (1c an hour) → fall at 1s 45c, supported at a target its buyers still
paid; isolated cheap sale and listing in a stable market → supported; two sales of one
unit → insufficient; newest scan 10 h old or 5 of 24 hours scanned → stale; cancelled,
expired, other item / variant / house and out-of-window sales do not count; through
the statistics, an unsupported flip is stored with flip_ok 0 and is not on the buy
list, a supported one is.

## 8. Discarded recommendations

Earthroot, Briarthorn, Fadeleaf and Mountain Silversage are registered as discarded
flips with the 19 Dec data (all four "price fell"):
`/mnt/project-files/flipsupport/DISCARDED_FLIPS.md` (project files). The app's
databases were not changed.

## 9. Limitations

* The rule looks back. It cannot see a crash that has not happened (Silversage on
  18 Dec 13:25 was really supported) and blocks flips whose price comes back (the
  hidden legitimate flips above).
* It blocks most illiquid items (insufficient), including some that would have sold.
  This is the intended answer when "it sold at this price recently" is unknown.
* Genuine sales are inferred from the API; their outcomes and cancellation signs
  are read as they are now (§2).
* Not changed here, and still the root of the wrong fair value: the 30-day Kalman
  fair value and its narrow sigma, the Hampel filter on the newest days, the
  two-day regime test, and the resale-chance model's demand from before a crash.
  Those belong to separate changes.

## 10. Reproduce

```
claude-recon.py <code> <data> 2449 <computed_at>        exact rebuild of a stored run
claude-pit.py <code> <data> 2449 <cut> <run_id>          point-in-time rebuild (19:17)
claude-eval.py <label> <stats> <evid hist> <live hist> <out>   proposals + evidence + 24 h outcome
claude-final.py                                         the rule on the 7 runs (final.json)
claude-fs-check.py <history.db> <cut> <now> item:units:resell ...   the PR's check at a cut
```
