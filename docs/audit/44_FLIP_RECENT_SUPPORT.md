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
candidates capped at the **P90 of 14 days of genuine (inferred) sales** (1s 45c-1s 46c). The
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

Over 30 days about 155,000 genuine (inferred) units sold at 90c or more and about 10,000 under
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
at the resale price or above?

All the sales it reads are **inferred** from the API scans; the game confirms none.
Only **units bought** count, by the rule of `demandfactors.unknown_share`: all the
units of an auction gone before its end with no cancellation sign (`sold_quantity`),
the part bought before a cancellation (`sold_quantity − quantity`), and the part bought
of an auction expired, unknown or still listed (`sold_quantity`, inferred partial
purchases); timed when the auction ended, else when it was last seen. **Listings never
count**, so one cheap listing (the bargain itself) cannot hide or fake the support.

| State (`flip_support`) | When | Why not text | Automatic flip |
|---|---|---|---|
| `stale` | checked first: the newest scan is older than MAX_AGE_H when computed (the listings the flip buys may be gone) | "Data out of date: newest scan N h old" | off |
| `supported` | inferred units bought at ≥ resale ≥ SHARE × lot | — | kept |
| `stale` | not supported and less than MIN_COVERAGE of the window's hours (counted from its start) have a scan | "Data out of date: only X% of the last 24 h scanned" | off |
| `low_activity` | fewer inferred units bought than SHARE × lot, or fewer than MIN_SALES auctions with units bought | "Too little recent activity: last 24 h, N inferred units bought in A auctions, Y at R or more, lot of U" | off |
| `low_volume` | enough activity, but fewer than SHARE × lot at the resale price or above | "Not enough recent volume at the resale price: last 24 h, Y inferred units bought at R or more, lot of U (N bought in all, median M)" | off |

`low_volume` does not say the price fell: the same result comes from a crash
(Earthroot) and from a stable market whose buyers pay less than the resale price. The
rule only shows that the recent volume at the target does not back the lot.

Scope (product owner, 19 Dec): the check applies to the **automatic** flip
recommendation only (`flip_ok`, and so `broker_export.shopping` with AUTO_BUY_LIST).
A flip it turns off stays in Flips with the near misses ("Show near misses"), with
the state, the inferred units bought at the resale price ("Bought at resale"), the lot
("Buy units") and the reason in Why not (the low-activity and low-volume texts repeat the
units at the resale price and the lot; the stale texts give the age or the coverage). What the player adds to the buy list
(`my_shopping`) and the crafting reagents are not affected. The check never makes up a
new resale price: the flip keeps its numbers. `low_activity` blocks too (product owner
decision, 19 Dec).

New columns: `flip_support`, `flip_support_units`, `flip_recent_units`,
`flip_recent_median` (Flips table: "Recent support", "Bought at resale", "Recent sales
at"). Settings (Settings → Flipping; methodology section 8): `flip_support` on,
`flip_support_hours` 0 (= horizon), `flip_support_share` 1.0, `flip_support_min_sales`
5, `flip_support_coverage` 0.5, `flip_support_max_age` 6 h (unchanged since `cabd9f4`).

Why these values (design runs, §7): W = 24 h is the time the flip itself promises; a
48 h window kept Fadeleaf and Silversage on 19 Dec. SHARE 1.0 asks the market to have
absorbed one whole lot at the target in the time the flip needs; a 5-10 % tolerance
under the target changed nothing. MIN_SALES 5 separates a one-off gear item that sold
once or twice (low activity) from a market with volume elsewhere. The scans of house
114 had one gap over 6 h (9.6 h on 16 Dec), never at a statistics run: stale is
validated on synthetic data only. Coverage assumes hourly downloads (the default): with
downloads every 3 h it is 33 %, under the 50 % limit, and every unsupported flip shows
as "data out of date" instead of the other two reasons (it stays off either way).

## 7. Results

**Market indicator.** For each proposal: did inferred sales in the 24 h after the run
take at least its lot's units above its resale price (the pricing back-test rule,
89.5 % agreement with own posts)? This is an indicator of the market, not of the
player's result: it says the observed price and volume threshold was reached, not
that the player's own lot would have sold. Runs whose 24 h are not over are censored.
All proposals with units (1,006 over 7 runs, all items, recommended or not), computed
with the PR's own code (`claude-eval2.py`; state names relabelled in `final2.json`,
logic unchanged). The 19 Dec run is the newest live run at the time of the measurement
(08:29 UTC, scan 08:28).

**Design** (runs 11, 12, 13 Dec, used to choose the rule): 378 proposals, 86 reached
the threshold.

| | Proposals | Reached the threshold in 24 h |
|---|---:|---:|
| supported (kept) | 88 | 68 (77 %) |
| blocked | 290 | 18 (6 %) |
| — low_volume | 44 | 5 |
| — low_activity | 246 | 13 |

**Test** (runs 16, 17, 18 Dec and 19 Dec, not looked at while designing; the other
three herbs): 312 uncensored proposals.

| | Proposals | Reached the threshold in 24 h |
|---|---:|---:|
| supported (kept) | 33 | 22 (67 %) |
| blocked | 279 | 18 (6 %) |
| — low_volume | 58 | 7 |
| — low_activity | 221 | 11 |

Of the candidates blocked for low recent activity, **11 of 221** (test; 13 of 246 in
design) would have reached the observed price and volume threshold in the following
24 h by this market indicator. None of them was a recommended flip.

**Recommended flips that change** (flip_ok 1, all 7 runs): 26 recommended, **4 kept,
22 blocked**. Kept: Black Diamond 13 Dec (reached the threshold), Silverleaf, Purple
Lotus and Mountain Silversage 18 Dec 13:25. Blocked: Earthroot, Briarthorn and Fadeleaf
on 18 Dec, Earthroot, Briarthorn and Mountain Silversage on 19 Dec (Fadeleaf was no
longer recommended at 08:29), 14 crafting writs / crates / gems with 0-7 recent units
at the target, two one-unit items. Of the uncensored recommended ones (16-17 Dec, 9
flips) none reached the threshold; the one blocked recommended flip that later reached
it is item 15662 (1 unit, 18 Dec, censored).

Counting the parts bought of auctions (review finding, §11) adds 2-4 % units to the
herbs' windows and changed no design result. The test runs went from 30 kept (21
reached) to 33 kept (22 reached), partly because the 19 Dec run measured is a newer one.

**Blocked candidates that reached the threshold** (none was recommended): design 18,
test 18. A sample: Sealed Expert's Writ 13 Dec (247 units at 10s 94c, 85 bought above
it in the day before), Sealed Artisan's Writ 16 Dec (588 at 3s 90c, 12 above), Undeath
Engine 11 Dec (71 at 79s, 0 of 337 above), Waylaid Crates 17 Dec (low volume with 0-294
units above), and one-unit gear (Worn Dagger, items 6337, 15501, 12027) bought once or
never in the day before. They are near misses or illiquid items where "it sold at this
price recently" is not known; the rule cannot tell them from the herbs and hides them
from the automatic list (they stay in Flips with the near misses).

**Earthroot before and after**, read with the PR's code (`claude-fs-check.py`, the
window ends at the run's scan, only what the scans had shown by then):

| Run | Before | After | Last 24 h (inferred) |
|---|---|---|---|
| 18 Dec 13:25 | flip 4,103 at ≤ 87c → 1s 46c | low_volume | 13,130 units bought, median 74c, 225 at ≥ 1s 46c |
| 18 Dec 19:17 (bought) | flip 4,302 at ≤ 59c → 1s 46c | low_volume | 15,234 units bought, median 66c, 225 at ≥ 1s 46c |
| 19 Dec 07:27 | flip 4,266 at ≤ 57c → 1s 45c | low_volume | 14,506 units bought, median 44c, 0 at ≥ 1s 45c |

The Why not text at 19:17 (`pit1917.json`, head code): "Not enough recent volume at the
resale price: last 24 h, 225 inferred units bought at 1s 46c or more, lot of 4,302
(15,234 bought in all, median 66c)". The unit test `test_earthroot_at_19_17_stays_blocked`
keeps this case with the same totals (15,234 units in 874 auctions, 225 at the target,
median 66c, 23 of 24 hours scanned; the individual prices are synthetic) and checks the
same text.

**Normal path after the update** (`claude-e2e.py`, `e2e-before.json`,
`e2e-after.json`): on the real databases (read-only, the settings of the app's latest
run `1797672548-99e732f3a600`, app 2.0.567), the statistics were computed aside in a
sandbox as the statistics job does (`kpis.compute_kpis(prepare=False)`), then the Price
Broker Data.lua was written from them (`broker_export.collect` + `write`) into a
scratch AddOns folder and its automatic buy list read back. Same data, same code, two
runs a few minutes apart: with the check on, and with the check off (`claude-e2e.py ...
off`, which sets `flip_support` False on top of the run's settings; the recorded run set
the same value by overriding its default, before the switch was added to the script):

| | Earthroot | Briarthorn | Fadeleaf | Mountain Silversage | Data.lua `shopping`, source flip |
|---|---|---|---|---|---|
| check off | flip_ok 1 | flip_ok 1 | flip_ok 1 | flip_ok 1 | 2449, 2450, 3818, 13465 |
| check on | low_volume, 0 of 4,166 at 1s 45c | low_volume, 0 of 3,901 | low_volume, 0 of 2,577 | low_volume, 0 of 2,107 | none |

The user's current Data.lua (written 08:37 by app 2.0.567) still lists Earthroot,
Briarthorn and Mountain Silversage as flips. Limits of this run: to fit the 180 s per
command of the test machine only 6 items were computed (Earthroot, Briarthorn,
Fadeleaf, Mountain Silversage, Silverleaf, Purple Lotus), so market-wide figures and
some resale prices differ from a full run; `prepare_kpis` was not run (rollups as of the
app's 09:30 run); the four new columns were added to the sandbox's table the way
`history.HistoryDB` adds them when the app opens the database.

Scenarios (unit tests `tests/test_flipsupport.py`): crash with recent sales →
low_volume; **stable market with enough activity but not enough volume at the target**
(95c-1s 05c every hour, 200 of 2,400 units at 1s 05c, lot 2,000) → low_volume, off the
automatic list, supported at a target its buyers pay; gradual decline (1c an hour) →
low_volume at 1s 45c, supported at a target its buyers still paid; isolated cheap sale
and listing in a stable market → supported; two sales of one unit → low_activity;
newest scan 10 h old → stale even for a supported target; 5 of 24 hours scanned →
stale unless supported; coverage counted in the window's own hours; the inferred parts
bought of cancelled, expired and still listed auctions count, the rest of those
auctions, other items / variants / houses and out-of-window sales do not; Earthroot at
19:17; through the statistics, an unsupported flip is stored with flip_ok 0, stays in
Flips with the near misses with its units and reason, and is not on the automatic buy
list, a supported one is.

## 8. Discarded recommendations

Earthroot, Briarthorn, Fadeleaf and Mountain Silversage are registered as discarded
flips with the 19 Dec data (all four "not enough recent volume at the resale price"):
`docs/audit/evidence/44_flipsupport/DISCARDED_FLIPS.md` (also in the project files). The
app's databases were not changed.

## 9. Limitations

* The rule looks back. It cannot see a crash that has not happened (Silversage on
  18 Dec 13:25 was really supported) and blocks flips whose price comes back (the
  blocked candidates that reached the threshold, §7).
* It blocks most illiquid items (low_activity) from the automatic list, including some that reached the threshold (§7).
  This is the intended answer when "it sold at this price recently" is unknown.
* Sales are inferred from the API; their outcomes and cancellation signs are read as
  they are now (§2). A part bought of an auction is known only between two scans and is
  timed when the auction ended or was last seen, so it can be counted up to a listing's
  length (48 h) late.
* "Data out of date" from low coverage assumes hourly downloads (§6).
* Not changed here, and still the root of the wrong fair value: the 30-day Kalman
  fair value and its narrow sigma, the Hampel filter on the newest days, the
  two-day regime test, and the resale-chance model's demand from before a crash.
  Those belong to separate changes.

## 10. Reproduce

```
claude-recon.py <code> <data> 2449 <computed_at>        exact rebuild of a stored run
claude-pit.py <code> <data> 2449 <cut> <run_id>          point-in-time rebuild (19:17)
claude-eval.py <label> <stats> <evid hist> <live hist> <out>   design study: windows 6-48 h, tolerances
claude-eval2.py <label> <stats> <evid hist> <live hist> <out>  the PR's check on every proposal (final2.json)
claude-fs-check.py <history.db> <cut> <now> item:units:resell ...   the PR's check at a cut
(claude-eval2.py and claude-fs-check.py load downloader/auction_forever/flipsupport.py
copied next to them as claude-flipsupport-mod.py.)
```

## 11. Independent review

An independent review of `b3095b9` approved with remarks (no blocker). Changes made:

| # | Finding | Resolution |
|---|---|---|
| 1 (major) | Parts bought of auctions still listed, expired or cancelled were missed | Counted by the `demandfactors.unknown_share` rule (§6); measurement redone (§7) |
| 2 | SQL errors were swallowed and turned into states | Errors now raise, like the other per-item queries of the statistics |
| 3 | Out-of-date data still kept a supported flip | The age test comes first; low coverage only blocks unsupported flips |
| 4 | Coverage counted clock hours (could pass 100 %) | Hours counted from the window's start; download-interval dependence documented |
| 5 | Text said "fewer units than the lot" | Text says SHARE × lot |
| 6 | Whether "too few recent sales" should block | Product owner approved blocking (19 Dec), §12 |
| 7 | 48 h listing assumption in the `first_seen` bound | Bound widened to window + 72 h |
| 8 | New economic settings listed as "not economic" in the test | Own `ADDED_KEYS` dict in `test_reconfigure.py` |
| 9 | The golden scenario has no flip | Noted; the new path is covered by `test_flipsupport.py` |
| 10 | Methodology rendered "in the last 0 h" | Text names the effective window |

## 12. Product owner decisions (19 Dec 2026)

* Low recent activity blocks the automatic flip recommendation in Buy; the candidates
  stay visible in Flips → Why not with the inferred units at the resale price, the lot
  and the reason. Thresholds of `cabd9f4` kept; manual and crafting buy-list entries
  unchanged.
* "Price fell" replaced by "Not enough recent volume at the resale price" (the rule
  also fires in stable markets); separate texts for low activity and out-of-date data;
  API sales named as inferred, inferred partial purchases included.
* Tests added: stable market with enough activity but not enough volume at the target;
  Earthroot at 19:17. Normal path checked (§7).

Focused review of `93a2ff5` (independent): approve with remarks, no blocker. Fixed in
the next commit: the Earthroot 19:17 test now uses the real totals and coverage and
checks the full text; the e2e script has its on/off switch; the docs say which texts
carry the units and the lot; "genuine" wording in two docstrings; register paths; a
test that an entry you add to the buy list stays there while the automatic flip of the
same item is blocked. Kept as is: a busy market whose total bought is just under the
lot reads "too little recent activity" (the numbers are in the text).

