# A2 — Data engineering and inference audit: Auction Forever

Scope: how sales, expiries and cancellations are inferred from hourly API snapshots and reconciled with in-game data (scanner scans, mailbox results, Price Broker posts). The audit was **read-only**: no repo file was modified. Throwaway reproductions are in `docs/audit/evidence/`:
- `reappear.py`: reproduces A2-01.
- `salecheck.py`: reproduces A2-03.
- `queries.sql`: every query in the "Queries to run" section. Each one passed `EXPLAIN` against a database built by `HistoryDB` with `stats.db` and `addon.db` attached.

All paths below are relative to `/home/user/auction-forever/downloader/auction_forever/` unless they start with `addon/`. Line numbers are those of the audited tree.

Classes used: **CD** Confirmed defect, **CMW** Confirmed methodological weakness, **PD** Potential defect, **UA** Unvalidated assumption, **TD** Technical debt, **IO** Improvement opportunity, **DI** Documentation inconsistency.

The two context documents (Spanish) were treated as claims to verify. Where they disagree with the code, the code wins, and the finding says so.

---

## 0. Answers to the six questions (short form)

### Q1. How is each disappearance labelled? Which fractions are hard-coded? Where does "unknown" become a sale?

**Labelling.** `history.py:guess_outcome:60-83` uses the `time_left` bucket (`TIME_LEFT_HOURS:42-47`, i.e. SHORT 0–0.5 h, MEDIUM 0.5–2 h, LONG 2–12 h, VERY_LONG 12–48 h) and the gap since the house's previous stored snapshot:
- gap ≤ bucket low → `sold`
- gap ≥ bucket high → `expired`
- D2 expiry floor (`expires_lo`, the lowest possible end from every sighting) not yet reached → `sold`
- otherwise → `unknown`

Then `history.py:record:655-660` turns an unknown into `sold` when the saleclock gives p_sold ≥ 0.999. Every `sold` with a price gets a cancellation check (`record:663-672`):
- `relist`: a new auction of the same item, suffix and quantity at ≤ the price.
- `undercut`: a listing ≥ 5 % cheaper that was there before and still is.

A quantity drop on a listed auction is a partial purchase (`record:691-692`).

**Hard-coded fractions:**
- `saleclock.LAST_SHARE = 0.20`
- `checks.HIDDEN_SOLD_SHARE = 0.5`
- `history.CANCEL_UNDERCUT = 0.95` and `kpis.UNDERCUT = 0.95` (two separate constants, see A2-06)
- `checks.FACTOR_LIMITS = (0.5, 2.0)`
- `checks.SALE_CHECK_MIN = 30` (not 52: 52 was the real sample on 7-12-2026)
- `kpis.MAX_GAP_H = 2`, `saleclock.MAX_POST_GAP_H = 2`
- the bucket bounds above, and `LISTED_BY_TIME_LEFT = {SHORT/MEDIUM: 2, LONG: 8, VERY_LONG: 24}`
- `intrahour` lag clamp of 0–60 min, `n ≥ 50` new prices, median of 10 scans
- `ingame` time windows: `MAX_API_GAP` 3 h and `MAIL_MATCH_BEFORE/AFTER` ±3 h

**Where unknown becomes a sale.** In `kpis._UNITS:266-278`, `unk_sold = quantity × COALESCE(p_sold, _W)`. Every statistic then uses `genuine + unk_sold`:
- velocity, P25–P90 price percentiles, the price curve, the floor, the hours table
- `kpi_daily.sold_value` and `with_sale` (`kpis._add_ended:479-491`, `finalize:879-947`)

**Is any unknown systematically converted into a confirmed sale?** Yes, in four places:
- **A2-02.** An unknown is weighted as a sale with weight ≥ 0.20 (p_sold ≥ LAST_SHARE), but never goes through the cancellation checks. The saleclock docstring itself says p_sold is "bought **or taken back**".
- **A2-13.** Every unknown with weight > 0 counts as an "auction with a sale" (`with_sale`).
- **A2-03.** The sale-check factor counts unknown→sold cases as missed sales. The app had already counted them fractionally, so the factor is inflated and then applied to the whole demand.
- **A2-01.** A missed-then-reappearing auction stays `sold` forever.

### Q2. Which timestamps exist? Can a model use information that was not available at decision time?

See section 2. Summary:
- There is **no ingestion or availability time** for API data. `snapshots.taken_at` is the `Last-Modified` data time, and the download time is not stored.
- All auction times are observation times on the API clock.
- Mail times are estimates (and for sales probably delayed, A2-22).
- Post times are on the client clock.

Look-ahead or leakage was found in:
- calibration and own-case replay, which use today's P50 (A2-36a)
- the `ahead` book at a post, which needs `last_seen ≥ posted_at` (A2-36b)
- the "promised vs achieved" check, whose isotonic map is fitted on the evaluated own cases (A2-36c) and whose offsets use event time instead of import time (A2-36d)
- the journal promise, which uses data time and not the time Price Broker actually had the data (A2-36e)
- `kpi_posted`, which uses today's P50 when first back-filled (A2-36f)

### Q3. Matching (ingame.py)

Key: (item, suffix, stack, buyout per unit) against API auctions that may have been listed between the bracketing API snapshots (`_api_auctions:194-206`). Rules:
- **Tie-break by time-left bucket.** A pair that is alone in its bucket is `matched`.
- **Identical stacks of one seller.** If the scan holds N rows from one named seller and the API holds N candidates, all N are paired in order (`_pick:166-170`).
- **House choice.** The house with the most matches wins (`match_scan:244-246`), among all houses of the faction; the realm is not used.

The weaknesses are in A2-19 and A2-20:
- A 1:1 match never checks that the API auction was alive at scan time.
- The same-seller rule can attach a seller to another player's identical stack.
- Seller attribution feeds `own_books` (your units removed from the order book), `miss_rates` (12.4) and home-house detection.

"Not in the API" rows feed the hidden flow through `checks._scan_units:190-222` (A2-17, A2-20).

### Q4. Mail handling

- **Duplicate detection (scanner 1.7.0).** The stable signature without money or quantity works in the addon (`addon/AuctionForeverScanner/Mail.lua:Signature/StableSignature/ScanInbox`). In the app, `_MailIndex.is_second_read` (`ingame.py:522-533`) handles only reads made after the gold or items were taken. An untaken re-read with a different `receivedAt` (addon record lost) would be imported twice (A2-28).
- **Commodity invoice quirk.** Handled by `gross = bid or buyout` (`scan_reader.py:395-401`) and migration 19, with an edge case when bid = 0 (A2-29).
- **Partial sales.** Handled by unit-FIFO in `sellresults.pair`, but `ownresults.cases` needs an exact quantity match (A2-24). Partly sold posts are dropped from the sale check (A2-04).
- **receivedAt.** Estimated as now − (30 − daysLeft) days. For sales it is the arrival of the final invoice, which comes after the temporary invoice. No delay offset is applied (A2-22).
- **Suffix fix (migration 20).** The suffix is now stored, but neither pairing algorithm uses it (A2-23).

### Q5. Data-loss and corruption risks

- **Cross-file transactions.** `sandbox.publish` and migrations 19/20 write both history.db and an attached WAL file in one transaction, which is not atomic across files (A2-31).
- **Backups.** The checksum check is quick_check only. Rotation runs even when the new backup fails its check. The three files are copied in separate read transactions. Restore is never tested (A2-32).
- **SavedVariables parsing.** A partial or corrupt file is skipped and retried, which is correct. But a single malformed row blocks the whole file, mails included (A2-30).
- **Log caps.** Truncation of not-yet-imported data is not detected: 500 posts, 500 buys, 5000 mails, 3 full scans (A2-27).
- **Retention.** Auctions kept 30 days, the same as `CHECK_DAYS`. Own "api" cases need 60 days. Raw JSON is kept 3 days. Restoring a backup while the addon has already freed imported data loses that data for good (A2-37).
- **Downloads.** All-or-nothing saving works, but the "house looks bad" rules miss partial data (A2-33).
- **Idempotency.** Posts, mails, buys and scans use INSERT OR IGNORE or keys. `my_posts` primary key can collapse two genuine posts (A2-26).

### Q6. Is the Sale check factor applied by default? With what selection bias?

**Yes.** `checks.SALE_CHECK_CORRECT = True` and `SALE_CHECK_MIN = 30` (`checks.py:47-48`). In `analysis.market_v2:634-662` the factor becomes `miss = 1 − (1 − miss) × factor`, which scales `velocity_per_hour`, `days_of_supply` and the engine demand series (`_scaled:852-855`, used at `analysis.py:719,1118`). It applies to **every item of the market**, including items you never sold.

Bias:
- An upward formula bias (A2-03).
- A sample that is your Price Broker posts only, seen by the API, fully resolved and not partly sold: it excludes the fast-sale cohort (about 60 sales by the report's own count) and every partial sale.
- App-priced (cheapest) listings, whose misclassification profile differs from the market's.
- Pooled across items, with no confidence interval.
- A possible double correction with the 12.4 miss rate (A2-05).

---

## 1. Findings

### A2-01 — An auction that disappears and reappears is never reopened
- **Class:** CD
- **Where:**
  - `history.py:HistoryDB.record:612-618` ("previous" reads only `ended_at IS NULL`)
  - `history.py:HistoryDB.record:707-714` (the upsert for a re-seen auction updates quantity, time_left, last_seen and expires_lo, but not ended_at, outcome, cancel_signal, cancel_ref or p_sold)
  - `sales_hourly` update at `history.py:HistoryDB.record:727-732`
- **Evidence:** `scratch/reappear.py`. Auction 2 is missing in one snapshot and present in the next two. Final row: `(2, 'sold', ended_at=t2, last_seen=t4, sold_quantity=1, 'undercut')`. Both `snapshots.new_auctions` after it count it as new (3→1→**2** with only one real new auction), and `sales_hourly` keeps the sale.
- **Impact:**
  - **Pricing.** Phantom sale (or cancel) in `sales_hourly` and `kpi_daily`. The auction disappears from every query on `ix_auctions_open_item` / `ended_at IS NULL`: `own_books`, intrahour `_new_at`, ingame `_api_auctions` (first half) and order-book reads that rely on open auctions. A live competitor is therefore missing from the queue, and sell probabilities come out optimistic.
  - **Cancellation checks.** It is treated as "new" at every later snapshot (`reposted` dict, `record:639-646`), so it can create false `relist` signals for any vanished auction with the same item, suffix and quantity at a price ≥ its own.
  - **If it later really sells,** nothing is recorded.
  - **Flipping.** The fair value (FAIR_SOURCE 1) reads `sales_hourly`.
- **Trigger:** any snapshot that omits live auctions (truncated or inconsistent API response, see A2-33). Frequency unknown: run Q1.
- **Confidence:** high (code and reproduction).
- **Fix:**
  - In the ON CONFLICT branch, set `ended_at = NULL, outcome = NULL, cancel_signal = NULL, cancel_ref = NULL, p_sold = NULL`, subtract the earlier contribution from `sales_hourly`, and mark the day for `kpis.redo_rollup_days`.
  - Alternatively, defer finalising an outcome by one snapshot (keep "vanished once" as a pending state).
  - Also count re-seen auctions separately from new ones.
- **Test:** the scratch scenario A–B–A–B: assert that auction 2 is open, has no outcome, is absent from `sales_hourly`, and `new_auctions` = 0 for the re-sighting.

### A2-02 — Unknown disappearances count as sales without any cancellation check
- **Class:** CMW
- **Where:**
  - `history.py:record:663` (cancel checks only for `outcome == "sold"`)
  - `kpis.py:_UNITS:272-273` and `_units_sql:281-287`
  - `saleclock.py` docstring lines 15-20 ("bought (or taken back)")
  - `cancellations._TODO:111-112` (only `outcome='sold'`)
- **Evidence:**
  - p_sold = p_after + (1 − p_after) × 0.2 is the chance the auction vanished before it could expire, which includes cancellations.
  - The report itself measured "37-61 % of 'sold' commodity units were cancellations" (§4.2).
  - The weight still goes straight into `unk_sold`, which feeds velocity, price percentiles, the floor, the curve and `kpi_hours`.
- **Impact:** demand and sale prices are inflated wherever unknowns are common (MEDIUM buckets, 2 h listings, gaps). This affects pricing (velocity, queue ceiling), crafting (demand for crafted outputs) and flipping (fair value through `kpi_daily.sold_value`).
- **Confidence:** high that the checks are skipped; the magnitude is unknown (Q2, Q7).
- **Fix:** run the relist and undercut checks on unknowns too, and multiply p_sold by (1 − P(cancel | signal)). Alternatively, keep three probabilities: P(sale), P(cancel), P(expire).
- **Test:** an unknown auction with a same-quantity relist in the vanishing snapshot must not add `unk_sold`.

### A2-03 — The sale-check factor counts unknown→sold as missed sales although the app already counted them fractionally
- **Class:** CD (the code does not match its own definition "true sales / sales the app counted")
- **Where:** `checks.py:sale_check:118-130`: `counted_sold += guess == "sold"` excludes unknowns, while `true_sold` includes unknown→sold.
- **Evidence:** `scratch/salecheck.py`, with:
  - 20 sold→sold
  - 10 unknown (8 truly sold)
  - 22 expired→expired

  The code gives **factor 1.40**. With the fractional count the app really uses (20 + 10 × ~0.6 = 26), the unbiased ratio is 28/26 = **1.08**.
- **Impact:** the factor (1.5 on 52 auctions in the report) may be largely an artefact, and it multiplies the demand of every item in the market. Expect over-pricing, under-estimated days of supply and over-confident flips and crafts.
- **Confidence:** high on the mechanism; size on the real data unknown (Q8: read the `unknown -> *` rows of `kpi_checks`).
- **Fix:** in the denominator, count each unknown with its own `p_sold` (or `_W`), and each relist or undercut as 0. Report a Wilson or bootstrap confidence interval and apply the factor only if the interval excludes 1.
- **Test:** the scratch case; the factor must equal 28 / (20 + Σ p_sold).

### A2-04 — The sale check is applied by default, with strong selection bias
- **Class:** CMW
- **Where:**
  - `checks.py:47-48` (settings)
  - `checks.py:_post_rows:79-101`
  - `analysis.py:market_v2:631-662`
  - `sellresults.account:150-161` (status)
- **Evidence:** the sample is only the user's Price Broker posts that meet all of the following:
  - they have a game auction id (addon 1.10.0+)
  - the id exists as an **ended API auction**, which excludes sales inside the hour (the report counts about 60 such sales, against the 52 cases checked)
  - their status is exactly sold, expired or cancelled, which excludes `partly`, `back` (mixed), `waiting` and `listed`
  - they were posted in the last 30 days

  In addition:
  - Own posts are priced by the app, usually at the cheapest price, so the `undercut` rule rarely fires on them, unlike on the market.
  - The factor is computed on auction counts but applied to unit demand.
  - It is pooled across items and applied to every item in the scope.
  - The only safeguard is a clamp to 0.5–2: no interval and no out-of-sample test.
- **Impact:** a market-wide multiplier estimated on a non-representative and small sample. It shifts pricing (velocity, queue ceiling), the portfolio (days of supply) and crafting.
- **Confidence:** high.
- **Fix:**
  - Compute separate factors for visible sales and for captured cohorts, stratified by liquidity and stack.
  - Include partial sales.
  - Shrink toward 1 with a prior, apply only when the interval excludes 1, and validate out of sample (holdout weeks).
  - Default to off until validated.
- **Test:** a synthetic market where own posts are always cheapest. The factor must not move demand for items without own posts beyond its interval.

### A2-05 — The sale check and the 12.4 repost miss-rate are combined multiplicatively
- **Class:** UA
- **Where:** `analysis.py:market_v2:656-662`
- **Evidence:** `miss_rates` already removes "genuine" sales whose seller re-posted within the next scan. The sale check's truth already includes relist misclassification for own posts. `miss = 1 − (1 − miss) × factor` stacks both. Whether the two corrections are independent was never tested.
- **Impact:** risk of double correction in either direction.
- **Fix:** estimate a single joint correction, or apply D1 only to the residual after 12.4 (compute D1 with the miss rate already applied to the guesses).
- **Test:** a simulation with a known repost rate and a known true sale rate.

### A2-06 — The online cancellation threshold is hard-coded; the tunable setting changes only the batch re-check
- **Class:** CD
- **Where:**
  - `history.py:100` `CANCEL_UNDERCUT = 0.95`, used at `record:670`
  - `tuning.py:339-341` writes `kpis.UNDERCUT`, which only `cancellations._signals:85` reads
  - `methodology.py:850-853` / `reconfigure` propose "a looser or stricter cancellation check"
  - `history.cancel_reason:111-115` text says "5 %"
- **Evidence:** grep shows no code path from `kpis.UNDERCUT` to `history.CANCEL_UNDERCUT`. The batch re-check runs only on unchecked rows (`cancel_signal IS NULL`), or on everything only through the "Unify by faction" button (`scheduler.py:178-182`).
- **Impact:** changing the setting, or accepting a Reconfigure suggestion, has no effect on new auctions. The user thinks the method changed, but it did not (pricing and flipping).
- **Confidence:** high.
- **Fix:** read one constant (`kpis.UNDERCUT`) in `record`. When the setting changes, trigger `reclassify_auctions(everything=True)` and `reset_rollups`.
- **Test:** set UNDERCUT = 0.80, record a vanish with a 10 % cheaper listing that stayed, and assert `cancel_signal == ''`.

### A2-07 — The undercut rule ignores stack size and buyer preferences
- **Class:** UA
- **Where:** `history.py:record:645-646,669-671`; `cancellations._signals:73-85`
- **Evidence:** "stayed" is the cheapest listing of the same item and suffix, whatever its stack size. On a stack-based AH a buyer may well buy a 20-stack at a higher unit price than a 1-stack. The rule then labels a genuine sale as a cancellation.
- **Impact:** demand is under-estimated for items sold in large stacks and for gear (random suffix variants that are otherwise different).
- **Fix:** condition on stack size, or on the units available below the price (`stayed units ≥ the vanished quantity`). Validate precision with own mails (the sale check already exposes "undercut -> sold").
- **Test / measure:** Q26 (how often the reference listing has a different stack size).

### A2-08 — The relist rule is by item, suffix and quantity only
- **Class:** UA
- **Where:** `history.py:record:647-650,665-667`; `cancellations._signals:54-66`
- **Evidence:** any new auction of the same item and quantity at ≤ the price, from any seller, is taken as a repost. On a market with repeated standard stacks (20 × herb), an unrelated seller's new post marks a genuine sale as cancelled.
- **Impact:** under-counted demand on liquid commodities.
- **Fix:** require the seller (when known from scans), or a time-left consistent with a fresh post. Estimate precision on own data.
- **Test:** two sellers, a genuine sale and a coincidental identical post: expect a sale.

### A2-09 — Inconsistent sale weights near expiry
- **Class:** CMW (contradictory rules)
- **Where:**
  - `history.guess_outcome:73-77` (`expired` ⇒ weight 0)
  - `saleclock.p_sold:72-81` (LAST_SHARE 0.2 for auctions that "could have run out")
  - `kpis._W:263` (uniform fallback without LAST_SHARE)
- **Evidence:** LAST_SHARE models auctions that were bought in the last minutes although they could also have run out. That situation is exactly an `expired` SHORT auction, which gets 0. A MEDIUM unknown with p_after = 0 gets 0.2. When `p_sold` is NULL (first snapshot, posting gap over 2 h, legacy rows), the fallback `_W` drops the 20 % share altogether.
- **Impact:** discontinuous, label-dependent demand. Items that are often sniped near expiry are biased low.
- **Fix:** one formula for every vanish where expiry was possible: p = p_after + (1 − p_after) × s, including `expired` and the fallback.
- **Test:** hourly snapshots, SHORT at last sight, vanished: the weight should follow the same rule as a MEDIUM unknown with p_after = 0.

### A2-10 — Hard-coded behavioural fractions and bounds (summary)
- **Class:** UA

| Constant | Where | What it assumes | Validation available? |
|---|---|---|---|
| LAST_SHARE = 0.20 | saleclock.py:31 | 20 % of could-have-expired vanishes were bought | none in code; tunable |
| HIDDEN_SOLD_SHARE = 0.5 | checks.py:51 | half of the hidden listings were bought | none |
| FACTOR_LIMITS 0.5–2 | checks.py:52 | clamp for D1 and D4 | none |
| CANCEL_UNDERCUT / UNDERCUT 0.95 | history.py:100, kpis.py:47 | buyers take a listing ≥ 5 % cheaper first | the sale check shows "undercut -> sold" |
| MAX_GAP_H = 2 | kpis.py:43 | ended auctions after a longer gap are left out | – |
| MAX_POST_GAP_H = 2 | saleclock.py:32 | listing time is trusted only when the posting interval ≤ 2 h | – |
| TIME_LEFT_HOURS | history.py:42-47 | API bucket bounds; LONG 2–12, VERY_LONG 12–48 (A2-35) | unverified for the WoW Forever API |
| LISTED_BY_TIME_LEFT | saleclock.py:35 | listing durations are 2/8/24 h and the first sighting's bucket identifies them | unverified |
| MAIL_MATCH ±3 h, SAME_MAIL_SECONDS 600 | ingame.py:439-442 | mail time vs API end; re-read jitter | – |
| API lag clamp 0–60 min, n ≥ 50 | intrahour.py:112-121 | uniform posting inside the API interval | – |
| MATCH_SLACK_H 2 h, PRICE_TOLERANCE 0.2 % | ownresults.py:63, sellresults.py:45-46 | mail within listing time + 2 h | – |

- **Fix:** propagate low, central and high scenarios to the recommendations, and fit LAST_SHARE and the undercut precision on own mail truth.

### A2-11 — `sales_hourly.sold` includes cancellations and gap disappearances, and is read as "units really sold"
- **Class:** CMW
- **Where:**
  - `history.py:record:661` (`add(item_id, outcome…)` before the cancel check), `:691-692`, `:727-732`
  - consumers: `analysis.sales_daily_all:561-575` → `fair_of:578-590` with `flipping.FAIR_SOURCE = 1` (default, flipping.py:67); `market.sales_history:248-257`; `dashboard_data.py:770`; `schema.py` views
- **Evidence:**
  - `kpis` removes relist/undercut (`_CANCELLED`) and gaps over 2 h (`_UNITS` WHERE clause).
  - `sales_hourly` does neither.
  - The scratch reproduction shows an `undercut` auction with `sales_hourly.sold = 1`.
- **Impact:**
  - **Flipping.** The flip fair value is the "average price of units really sold per day", and it includes cancelled listings. Those cancellations are biased toward over-priced listings (a cheaper listing stayed), so the fair value is biased up and false flip signals follow.
  - **Charts.** After a PC-off gap, all VERY_LONG vanishes land in one hour (A2-34).
- **Fix:** add `cancelled` (and `gap`) columns to `sales_hourly`, or have flipping read `kpi_daily`.
- **Test:** an undercut vanish must not raise `sales_hourly.sold`.

### A2-12 — Velocity is divided by calendar hours that include gaps whose sales were excluded
- **Class:** CMW
- **Where:** `kpis.py:house_market:718` (`window_hours = t_end − max(t_first, window start)`); `finalize:885` (`velocity = sold / window_hours`); exclusion at `_UNITS:277`. Exposure handles gaps correctly (`dur = 0` at `:568`), velocity does not.
- **Evidence:** code.
- **Impact:** with x % of the window in gaps over 2 h, `velocity_per_hour` is biased down by about x %. That affects days of supply, the queue ceiling (`_queue_max` uses velocity), buy-unit sizes, the hidden-flow denominator and the D1 scaling target. A PC that is off at night (around 30 %) gives roughly 30 % less demand.
- **Fix:** divide by covered hours (the sum of scan durations ≤ MAX_GAP_H, which is already computed for `kpi_listed`).
- **Test:** 14 days with a 4-hour nightly gap and a constant sale rate: velocity must equal the true rate.
- **Measure:** Q24.

### A2-13 — `kpi_daily.with_sale` counts every unknown auction as "with a sale"
- **Class:** CD
- **Where:** `kpis.py:_add_ended:481` `SUM(genuine + unk_sold > 0)`. With EXACT_CLOCK, `unk_sold ≥ 0.2 × qty > 0` for every unknown that has a clock.
- **Impact:** `auctions_with_sale` (k) is inflated, so `_grade` (`kpis.py:787-797`, k ≥ 30 / 10) gives A or B grades more easily. The UI over-states reliability.
- **Fix:** count `genuine > 0` plus the expected count `Σ w` (a fractional k), or only `genuine`.
- **Test:** one unknown auction with p_sold 0.2 must give `with_sale` of 0 (or 0.2).

### A2-14 — An unknown with p_sold = 1 after in-game refinement stays "unknown"
- **Class:** CMW (contradictory rules) / DI
- **Where:** `history.py:record:659-660` promotes p ≥ 0.999 to `sold` (so it gets cancel checks and enters `kpi_to_sell` and the sale-check guess). `intrahour._apply:355-392` only updates `p_sold`.
- **Evidence:** code. The report (§4.3, "p_sold ≥ 0,999 es venta") does not distinguish the two paths.
- **Impact:** the same evidence gives different labels depending on timing. Refined sales skip the cancellation checks and `kpi_to_sell`, and remain "unknown" in the sale check.
- **Fix:** promote in `_apply` too, run the cancel check, and redo the rollup day.
- **Test:** bounds that force p = 1 must give `outcome = 'sold'` and a cancel check.

### A2-15 — Contradictory in-game bounds resolve to "sold"
- **Class:** PD
- **Where:** `saleclock.p_after:59-69` (`lo = max(lo, alive_to)`, then `gone_by ≤ lo` → 1.0); `intrahour._apply:371-373` (`max(last, alive_to)`, `min(ended, gone_by)`).
- **Evidence:** if a lag error, or a partial or mis-matched scan, gives alive_to ≥ gone_by, the auction is scored as certainly sold.
- **Impact:** a systematic push of unknowns toward sales whenever the lag estimate is off.
- **Fix:** when alive_to ≥ gone_by, ignore the bounds (keep p_sold) and count the conflict.
- **Test:** alive_to > gone_by must leave p_sold unchanged.
- **Measure:** Q23.

### A2-16 — The API-lag estimator is unvalidated
- **Class:** UA
- **Where:** `intrahour.scan_lag:107-113`, `lag_of_scan:199-211`, `lag_seconds:98-104`
- **Evidence:** delay = f(T1 − T0) − (s − T0) assumes posts are uniform in time. It also absorbs client-clock skew, since started_at is the client's time(). It is clamped to 0–60 min and uses the median of 10 samples. The report says a previous estimator was noise for weeks.
- **Impact:** every bound (A2-15) depends on it.
- **Fix:** keep the sample spread, and refuse bounds when the interquartile range is too wide. Record client-clock skew separately (scan time vs API Last-Modified of an unchanged house).
- **Test:** synthetic posts with a known lag, uniform and bursty.

### A2-17 — The hidden-flow factor mixes a stock with a flow, and is sampled at user-chosen times
- **Class:** CMW (off by default: `HIDDEN_FLOW = False`)
- **Where:** `checks.hidden_flow:140-187`, `_scan_units:190-222`
- **Evidence:**
  - `per_scan` = hidden units **present at one instant**, while `sold_per_hour` is a **rate**. By Little's law, the units present ≈ rate × mean life, so for listings that live less than 1 h the factor is under-stated.
  - Scans happen when the user is at the AH, often right after posting.
  - `not_found` also includes rows that failed to match for matching reasons (A2-20).
  - The 50 % bought share is assumed.
  - `n = len(scans)` also counts scans skipped when `_scan_units` returns None (`:171-176`), which dilutes the factor (minor PD).
- **Impact:** the size of the missing demand is unknown. Together with A2-04, the corrections are inconsistent: D1 is on, D4 is off.
- **Fix:** estimate the hidden arrival rate from consecutive in-game scans (listings born and dead between them). Exclude own listings. Model the hidden share through Little's law.
- **Test:** a simulated market with a known intra-hour sale rate.

### A2-18 — Hidden-flow denominator counts skipped scans
- **Class:** PD (low impact)
- **Where:** `checks.py:hidden_flow:171-180`
- **Fix:** count only the scans whose units were added.

### A2-19 — Matching can attribute a seller or an own auction falsely
- **Class:** CMW / UA
- **Where:** `ingame.py:_pick:144-174`, `_api_auctions:194-206`, `match_scan:226-246`; `addon_sellers` upsert at `:268-273`
- **Evidence:**
  - The candidates are every API auction seen at or after the previous snapshot and first seen at or before the next one. A single candidate gives `matched` even if that API auction ended before the scan, or was posted after it, while the scanned listing itself was never in the API (posted and sold inside the hour).
  - The same-seller rule pairs N scanned rows with N API candidates whenever the counts are equal. It does not check that those API auctions were alive at s, so another player's identical stack can get the seller.
  - The house is chosen by the most matches among all houses of the faction. A small scan can pick the wrong house, and `homehouse.detect` (`homehouse.py:73-96`) accepts any scan with `matched > 0` as a vote.
- **Impact:**
  - **Portfolio and pricing.** `own_books` (`analysis.py:978-1000`) removes "your" units from the book; a wrong seller removes a real competitor, so prices and probabilities come out optimistic.
  - **Demand.** `miss_rates` uses `addon_sellers`.
  - **Data.** The home-house choice drives "keep only my house", which **deletes** the data of the other houses (after a backup).
- **Confidence:** the mechanism is certain; the rate is unknown (Q18, Q19).
- **Fix:**
  - Require time-left consistency (the scanned rank must be compatible with the API bucket at the nearest snapshot, after ageing).
  - Use auction-id monotonicity as a soft check.
  - Keep a match confidence, and use only high-confidence matches for seller attribution and own-book removal.
  - Require a minimum number of matched rows for a house vote.
- **Test:** an API auction gone before the scan plus an identical scanned listing that was never in the API: expect `ambiguous` or `not_found`, not `matched`.

### A2-20 — Scanned rows with missing item data lose their suffix
- **Class:** PD
- **Where:** `addon/AuctionForeverScanner/Scanner.lua:ReadRow/RetryMissing` (rows still incomplete after 20 s are kept, and the report says they are stored as `item:<id>`); `ingame.suffix_of_item_string:117-137`; hidden-flow key `checks._scan_units:205-221`
- **Evidence:** a suffixed item stored without its suffix gets key suffix '' and fails to match. It then counts as `not_found`, and so as "hidden" units.
- **Impact:** inflated hidden flow and lower match rates for gear.
- **Fix:** mark these rows (`missingInfoCount` exists but is not stored per row) and exclude them from matching and from the hidden flow.
- **Measure:** Q17.

### A2-21 — A sale mail is linked to any seller's identical auction that ended within ±3 h
- **Class:** CMW
- **Where:** `ingame.py:_mail_auction:444-461` (used by `import_mails:569-572`, `match_mails:585-610`, migrations 19 and 20 with `since = 0`)
- **Evidence:** item, start quantity and unit price ±1 copper must match, and the candidate must be unique. The seller is not checked, nor whether the post was ever seen by the API. If your auction sold inside the hour (never in the API) and another seller's identical stack ended within ±3 h, the mail gets their auction.
- **Impact:**
  - `sellresults.pair:93-100` gives that mail priority to a post with the same id.
  - `ownresults.cases:394-412` creates "api" cases from mail→auction links, timed by the wrong auction's `first_seen`.
  - `flipresults.py:192` joins on it.

  This distorts own calibration (offsets, isotonic map) and flip results.
- **Fix:** link only when the seller is known (scan) or when the post's game id equals the API id; otherwise keep the candidates with a confidence.
- **Measure:** Q12, Q13.

### A2-22 — `receivedAt` of a sale is the arrival of the final invoice, and no delay offset is applied
- **Class:** UA
- **Where:**
  - `addon/AuctionForeverScanner/Mail.lua:ReadMail:99-124` (the `seller_temp_invoice` is skipped; the time comes from the final mail's daysLeft)
  - `ownresults.cases:391` (`sold_after = received − posted`)
  - `sellresults.pair`
- **Evidence:** the addon comment says the final "seller" mail comes after the temporary invoice. On Classic-family clients that delay is about 1 h; on WoW Forever it is unverified. Nothing in the app subtracts it.
- **Impact:** hours-to-sell biased by roughly +delay. At the 2 h horizon, a sale at 1.5 h is labelled "not sold in 2 h" (`Case.outcome` uses h + 0.25). The own offsets and the "promised vs achieved" check are then biased toward "optimistic". Price Broker's 2 h prices are biased low.
- **Fix:** measure the delay with Q15 (mail time minus API vanish time, on posts with a game id) and subtract it. Alternatively, record the time of the temporary invoice in the addon.
- **Test:** a known post, sale and invoice sequence.

### A2-23 — Post↔mail pairing ignores the suffix stored by migration 20
- **Class:** CD (the gap left by the fix)
- **Where:**
  - `ownresults.cases:350-359,366-371` (key = char, item, qty; the mails query does not select `suffix`)
  - `sellresults.load:212-229` (key = char, item_id)
  - migration `_v20:213-237` stores `my_auction_results.suffix`, and grep shows no reader
- **Impact:** for gear, a mail of "X of the Owl" can pair with the post of "X of the Bear". Expired or cancelled mails pair whatever their price (A2-24). Own calibration per (item, suffix) and the selling results by suffix are wrong.
- **Fix:** add the suffix to both pairing keys (fall back to '' only when either side is unknown).
- **Test:** two suffix variants of one item, one sold and one expired, must pair correctly.
- **Measure:** Q29.

### A2-24 — Two different pairing algorithms with contradictory rules
- **Class:** CMW / TD (duplicated code)
- **Where:** `ownresults.cases:337-413` vs `sellresults.pair:74-125`
- **Differences:**

| | ownresults.cases | sellresults.pair |
|---|---|---|
| Quantity | exact match, no partial sales | unit-level FIFO, partial sales allowed |
| Default listing time | 24 h | 48 h |
| Choice of mail | first eligible mail in rowid order, greedy | FIFO by `received_at` |

  In both, expired or cancelled mails ignore the price: two identical-quantity posts at different prices can swap their expiry and sale.
- **Impact:** the same post can be "sold" for calibration and "expired" for the sale check and the money ledger. Price-response calibration takes its key covariate (price) from the wrong post.
- **Fix:** one shared pairing module that uses the game auction id first, then minimum-cost assignment with price, quantity and suffix.
- **Test:** post A at 10 g (24 h) and post B at 12 g, one sale at 12 g and one expiry: B must be sold and A expired in both consumers.

### A2-25 — Price Broker attaches the created auction id to the newest post without one
- **Class:** PD
- **Where:** `addon/PriceBrokerForever/Post.lua:NoteAuctionID:183-205`
- **Evidence:** the loop goes from the end of the log and gives the id to the first "posted" entry without an id from the last 60 s. If two posts happen before the first `AUCTION_HOUSE_AUCTION_CREATED` event, their ids are swapped. An auction created by another UI or addon within 60 s of a Price Broker post is taken for it.
- **Impact:** the sale check (`_post_rows` looks up the wrong API auction), the T4 pairing and the promised check.
- **Fix:** match the event to the pending post by item, quantity and price (FIFO), or use the post callback.
- **Measure:** Q14 (posts whose API auction has a different item, price or stack).

### A2-26 — The `my_posts` primary key can collapse genuine duplicate posts
- **Class:** PD
- **Where:** `schema.py:376-402` (PK region, character, posted_at, item_id, quantity, unit_price); `ownresults.import_broker:126-133` (INSERT OR IGNORE)
- **Evidence:** two identical stacks posted in the same second (fast repeated clicks, or a scripted multi-post) are stored as one. `auction_id` exists but is not in the key.
- **Impact:** under-counted posts, so mails go unpaired.
- **Fix:** add `auction_id`, or a sequence number from the log, to the key.
- **Measure:** Q20 (posts in the same second; collisions cannot be seen after the fact).

### A2-27 — Truncation by the addon log caps is not detected
- **Class:** PD for the loss itself (it depends on user behaviour); the absence of detection is confirmed
- **Where:**
  - `addon/PriceBrokerForever/Core.lua:24` `MAX_LOG = 500` (postLog, `Post.lua:Log:77-79`), `Buy.lua:28,383,523`
  - `addon/AuctionForeverScanner/Mail.lua:22,233-235` (`KEEP_RESULTS = 5000`; drops the oldest whether imported or not)
  - `Core.lua:40` `keepFullScans = 3` (`Scanner.lua:Store:386-404` sets `rowsDropped`)
  - app side: `ingame.import_scans:295-332` stores a scan with `rows_stored = 0` silently; `ownresults.import_broker` never checks whether the oldest log entry is newer than the newest imported one
- **Impact:** more than 500 posts, or more than 3 full scans, between two /reloads silently loses posts or whole scans. The selling results, calibration and sale check are then biased. Mail stubs dropped by the 5000 cap can cause re-recording (A2-28).
- **Fix:**
  - The app warns when `min(at in file) > max(imported posted_at)` for a character, or when a complete scan has `auction_count > 0` and no rows.
  - The addons keep imported stubs separately from the cap.
- **Measure:** Q16, Q21.

### A2-28 — App-side mail dedupe relies on exact keys for untaken reads
- **Class:** PD
- **Where:** `ingame.py:import_mails:534-582`, `_MailIndex.is_second_read:522-533`; `addon/AuctionForeverScanner/Mail.lua:ScanInbox:181-237`
- **Evidence:**
  - The key is `floor(receivedAt):signature`, and receivedAt is recomputed at each read from a float daysLeft.
  - If the addon's record is gone (the 5000 cap, a lost SavedVariables file, a new account folder), the same unread mail is recorded again with a receivedAt that may differ by a second, which gives a new key.
  - `is_second_read` only handles reads made after the gold or items were taken.
- **Impact:** duplicated sales in the selling results and own calibration.
- **Fix:** also dedupe on (character, stable identity, |Δt| ≤ SAME_MAIL_SECONDS) for untaken reads.
- **Measure:** Q11.

### A2-29 — `gross = bid or buyout` falls back to a field that may hold a unit count
- **Class:** PD (edge case)
- **Where:** `scan_reader.py:MailResult.gross:395-401`; migration `_v19`
- **Evidence:** the comment says the commodity invoice's `buyout` holds the unit count. If `bid` is 0 or None, the gross becomes that count.
- **Fix:** for commodities, never fall back to `buyout`; use `money + cut − deposit`.
- **Measure:** Q10 (`no_gross` and implausible unit prices).

### A2-30 — One malformed scan row rejects the whole SavedVariables file, mails included
- **Class:** PD
- **Where:** `scan_reader.parse_row:298-310` raises; `ingame.load_file:335-351`; `check:675-682` skips the file
- **Impact:** a single bad row blocks all imports until the addon drops that scan (after 3 newer full scans). A partial write is retried correctly (the mtime and hash metas are not set).
- **Fix:** skip and count bad rows per scan, and parse mails independently of scans.

### A2-31 — Transactions over several attached WAL files are not atomic across files
- **Class:** PD (low probability)
- **Where:**
  - `sandbox.py:publish:134-173`: stats.db tables plus history.db `meta` (`statsjob.finish`: `stats_pending`, `OWN_RESULTS_KEY`, `kpis_v2_computed_at`)
  - `migrations.apply:64-80`: steps 19 and 20 update addon.db (`my_auction_results`, `my_mail_skipped`) together with history.db `schema_version`
  - `ingame.check` imports the mails (addon.db) and then `mark_own_results` (history.db) in two transactions
- **Evidence:** SQLite documents that a commit across attached databases in WAL mode is atomic per file but not as a set.
- **Impact:**
  - Most likely and benign: a pending marker cleared while the stats publish failed, which the next run recomputes.
  - Worse: `schema_version` bumped without the addon.db fixes. The step never re-runs, and mails stay mis-priced or duplicated.
- **Fix:** a version or marker per file (meta in each file), or an idempotent "repair if needed" check at start-up.
- **Test:** fault injection between the per-file commits.

### A2-32 — Backups: rotation regardless of check result, quick_check only, three separate snapshots, restore never tested
- **Class:** CD (rotation) + IO
- **Where:** `backup.py:make_backup:135-219`
- **Evidence:**
  - The `for old in backups(folder)[max(1, keep):]` loop (`:204-214`) runs even when `result.check != "ok"`. Three consecutive bad backups would remove every good one.
  - Each file is copied by its own `VACUUM INTO` (`:174-177`), so the history, stats and addon copies are not one consistent point in time. Cross-file ids can dangle (`my_auction_results.auction_id`, `addon_sellers` → `auctions`).
  - `quick_check` skips index and content checks. There is no row-count comparison and no trial restore.
  - `homehouse.keep_only_yours:277-314` deletes other houses' data after a backup that passed only that check.
- **Fix:**
  - Rotate only after a good check, and never delete the newest good backup.
  - Use `integrity_check` and compare row counts per table.
  - Run a monthly restore drill (open the copy, run the read paths).
  - Use one read transaction for all three files (a single connection with all of them attached, then `VACUUM main/stats/addon INTO` inside BEGIN).

### A2-33 — The download sanity rules miss partial data
- **Class:** CMW (validation gap)
- **Where:** `downloader.py:_save_house:587-598`
- **Evidence:** a house "looks bad" only when it returns 0 auctions after having some, or when more than 1 % of rows are malformed. A response with, say, 60 % of the usual auctions is saved. Its missing auctions become `sold` (LONG / VERY_LONG) or `unknown`, and they come back next hour (A2-01).
- **Impact:** phantom sales bursts in pricing and flipping.
- **Fix:** reject, or hold for one cycle, when `ended_auctions / previous auctions` or `auctions / previous` leave a robust band (median ± k·MAD per house and hour).
- **Measure:** Q6.

### A2-34 — Behaviour after a gap differs from the docstring and the report
- **Class:** DI + CMW
- **Where:** `history.guess_outcome` docstring `:69-71` ("most become unknown"); report §4.1 ("casi todo queda unknown")
- **Evidence:**
  - With a gap of g < 12 h, every VERY_LONG vanish is `sold`.
  - With g ≥ 0.5 or 2 h, SHORT and MEDIUM vanishes are `expired`.
  - With g ≥ 12, LONG vanishes are `expired`.
  - Only the middle band is unknown.
  - `sales_hourly` books all of them in the noticing hour (A2-11). `kpis` excludes them (gap > 2 h), and `calibrate.case_label` does not filter gaps, so it labels gap-expired auctions y = 0.
- **Fix:** label every vanish after a gap longer than MAX_GAP_H as `gap`, and exclude it everywhere, including `case_label` and `sales_hourly`.

### A2-35 — Time-left bucket bounds are not verified for the WoW Forever API
- **Class:** UA
- **Where:** `history.TIME_LEFT_HOURS:42-47` (LONG 2–12, VERY_LONG 12–48); `saleclock.LISTED_BY_TIME_LEFT:35`
- **Evidence:** retail buckets are SHORT < 30 min, MEDIUM 30 min–2 h, LONG 2–12 h, VERY_LONG > 12 h. Classic clients use 2–8 h and 8–24 h. With listings of 2, 8 and 24 h, a VERY_LONG low bound of 12 h is wrong if the server reports VERY_LONG from 8 h.
- **Impact:** D2's `expires_lo` and the "sold" rule (`gap ≤ low`) would over-call sales after gaps; `listed_hours` would mis-identify durations.
- **Fix:** check empirically. For VERY_LONG auctions, the distribution of `last_seen − first_seen` before the bucket changes should cap near the true boundary (Q25 variant).

### A2-36 — Look-ahead and availability leaks
- **Class:** PD (a, b, d, e, f), CMW (c)
- **(a)** `analysis.calibrate:925-934` and `ownresults.raw_chances:428-450` use `model.p50` from the window ending at `t_end`. `sellmodel.Model._raw_prob` then uses `r_bucket(price, self.p50)` (`sellmodel.py:528-537,630`) for past cases.
- **(b)** The `ahead` book at an own post (`ownresults.raw_chances:436-441`) requires `last_seen ≥ posted_at`. That keeps only competitors that survived to the next snapshot and drops those sold right after the post: selection on the future.
- **(c)** `holdout.choose:204-218` adds own cases to every fit and never keeps them aside. The "promised vs achieved" check (`ownresults.promised_rows:640-690`, `PROMISE_OUT_OF_SAMPLE = True`) evaluates an isotonic map fitted on those same own cases (weight 5).
- **(d)** `ownresults.offsets_before:620-638` treats a result as known at its event time (`end < posted`), not when it was imported (after /reload; `imported_at` exists).
- **(e)** `rec_journal.at` is the **data time** (`schema.py:478-494`), not export or load time. Data.lua is read only at /reload, but `journal_promises:585-602` takes any journal row with `at ≤ posted_at`.
- **(f)** `kpis._rollup_posted:599-630` uses the P50 of today's `item_kpis` for posts up to 29 days back on the first run.
- **Impact:** optimistic calibration diagnostics (the T1 tile, the A/B or backtest wording) and slight optimism in the replays.
- **Fix:**
  - Store P50 per day and use the one as of the case.
  - Book `ahead` = listed at the last snapshot ≤ the post.
  - Hold out own cases by time.
  - Use `imported_at` for availability.
  - Log export time and load time (Price Broker can record the `generatedAt` it loaded).
- **Test:** build a case dataset with a known future price shift and assert that p does not change.

### A2-37 — Retention removes data that audits and models still read
- **Class:** CMW
- **Where:**
  - `config.py:89-103` (auctions 30 d, in-game scans 7 d, scan summaries 30 d, raw JSON 3 d)
  - `history.prune_auctions:1081-1106`, `prune_ingame:1108-1130`
  - `ownresults.OWN_DAYS = 60` ("api" cases join `auctions`), `checks.CHECK_DAYS = 30`
- **Evidence:**
  - Own "api" cases of 30–60 days ago silently vanish.
  - Sale-check posts near the 30-day edge lose their API row.
  - Hidden-flow units for scans older than 7 days survive only in the `kpi_checks` cache (rows with `kind='hidden_scan'`). A reset recomputes them only from rows with a seller.
  - Raw JSON for 3 days makes it impossible to reprocess after fixing A2-01 or A2-33.
  - `scanner_note` lets the addon free imported scans and mails. Restoring a backup older than that note loses them permanently (only the 10 copies in `data/addon-files` remain).
- **Fix:** align the retention periods with the longest consumer. Keep a compact evidence log per auction. Warn before a restore that predates the latest note.
- **Measure:** Q22.

### A2-38 — Table locations in the report are wrong
- **Class:** DI
- **Evidence:**
  - `dbfiles.py:51-64`: `STATS_TABLES` contains `kpi_own_offsets`; `ADDON_TABLES` contains `rec_journal`.
  - `auction_bounds` is created by `intrahour.BOUNDS_SQL` without a schema prefix on the history.db connection.
  - Checked empirically (scratch database): `main: auction_bounds, meta`; `stats: kpi_own_offsets, kpi_checks`; `addon: rec_journal`.
  - The report §3.3 says `rec_journal` and `auction_bounds` are in stats.db and `kpi_own_offsets` in addon.db: all three are wrong.
- **Consequence:**
  - `rec_journal` is user data and is backed up with addon.db (good), but the report calls it rebuildable.
  - `kpi_own_offsets` is rebuildable, but the report says it is irreplaceable.
  - `auction_bounds` lives in history.db, which is backed up and pruned with the raw data.
- **Fix:** correct the report. Add a test asserting `dbfiles` membership against the documentation table.

### A2-39 — Other documentation inconsistencies
- **Class:** DI
- The report says "Con ≥ 30 subastas" (correct, `SALE_CHECK_MIN = 30`). The audit document's "factor global 1,5 sobre 52" is a data point, not a rule.
- The report §4.3 says "todos los resúmenes cuentan una desaparición incierta con su p_sold". That is true for `kpis`, false for `sales_hourly` (A2-11) and for the sale check (A2-03).
- The report §4.6 says "el id de subasta del juego coincide con el de la API". This is asserted but untested in code (`_post_rows` simply looks it up). Measure with Q14.
- The report §11 says mails are "sin abrirlo ni tomarlo" (never opened or taken), yet the 1.7.0 fix exists precisely because the **user** takes them. Correct, but the duplicate risk A2-28 remains.

### A2-40 — Duplicated code
- **Class:** TD
- Cancellation checks: `history.record:638-672` (online) and `cancellations._signals:44-87` (batch), with two constants (A2-06).
- Time-left bounds: `history.TIME_LEFT_HOURS` and the SQL `_LO` / `_HI` CASE expressions (`kpis.py:261-262`) and `TIME_LEFT_RANK` (`ingame.py:50`).
- Pairing: `ownresults.cases` and `sellresults.pair` (A2-24). `MATCH_SLACK_H` is defined twice (ownresults:63, sellresults:46).
- House label → faction: `ingame.HOUSE_FACTION:48` and `homehouse.LABEL_FACTION:38`.
- `_meta` helpers: `intrahour.py:75`, `kpis.py:997`, `homehouse.py:50`. `_in`: `checks.py:56`, `analysis.py:49`.
- Atomic writes: `_write_atomic` in `broker_export.py:514` and `scanner_note.py:146`.
- Mail dedupe logic exists in Lua (`StableSignature`) and Python (`mail_identity`, `_MailIndex`, migration 19).

### A2-41 — Obsolete code and legacy paths
- **Class:** TD
- `ingame.check(delete_source=…)` (`:630,697-702`) is never called with True (grep). It is dead code, and if enabled it would delete the file after the scans were committed but **before** the mails were imported.
- The `intrahour_lags` meta key is left unused (`intrahour.py:57-59`).
- `saleclock.listed_hours_from_life` (only migration 18, `migrations.py:126-153`) infers the listing time from the auction's own life. That is circular: the label is chosen to fit the outcome, which biases toward "ran out".
- `HistoryDB._remove_repeated_snapshots`, `_remove_empty_snapshots` and the `_migrate` branches for versions below 13 are kept forever.
- `cancellations.BACKFILL_KEY` path and `explain_auction`'s "not checked yet" text are for pre-check auctions.

### A2-42 — Export files are written without fsync, as two files
- **Class:** IO
- **Where:** `broker_export._write_atomic:514-522`, `write:525-534`; `scanner_note._write_atomic:146-152`
- **Evidence:** temp file then `os.replace`, with no fsync of the file or the directory. On power loss the file can be zero-length (filesystem dependent). Data.lua and the .toc are replaced separately.
- **Fix:** fsync before replace. Add a payload checksum and `generatedAt` that the addon verifies, and keep the last good file.

### A2-43 — User writes queued in memory can be lost
- **Class:** PD (outside the core scope)
- **Where:** `background.LateWrites:446-512`
- **Evidence:** the queue lives in memory in a daemon thread. After 5 busy retries it only logs a warning, and it is lost if the app exits.
- **Fix:** persist the queue, or block on exit until it drains.

### A2-44 — Event timing resolution is not stored, which biases the hour-of-day and time-to-sell figures
- **Class:** CMW / IO
- **Where:** `kpis._add_ended:487-499` (`kpi_hours` uses the `ended_at` hour; `kpi_to_sell` uses `ended_at − first_seen`)
- **Evidence:**
  - `ended_at` is the snapshot that noticed the vanish (data time), so the real event is in `(last_seen, ended_at]`.
  - `first_seen` is after the real post.
  - "Best hours" is shifted by about +0.5 h plus the lag. Time to sell mixes two interval-censored ends.
- **Fix:** store an interval (`event_lo = last_seen`, `event_hi = ended_at`) and use mid-points or a censored-likelihood estimate.

### A2-45 — Mails without a known house enter every market's own cases
- **Class:** PD
- **Where:** `ownresults.cases:349-353` (`house_id IN (...) OR house_id IS NULL`); `ingame._mail_house:356-369` returns None when the character never scanned
- **Impact:** with several markets (factions or houses), the offsets of one market get cases from another.
- **Fix:** derive the house from `my_posts.market` or the mail sender, and exclude unknown-house mails.

---

## 2. Timestamps per table (event / observed / ingested / available)

| Table (file) | Columns | Clock | Meaning | Missing |
|---|---|---|---|---|
| snapshots (history) | taken_at | API `Last-Modified` (falls back to download time if the header is missing, `downloader._stage:556-560`) | data time of the picture | download time, saved time; `last_modified` text duplicates taken_at |
| auctions (history) | first_seen, last_seen, ended_at, posted_after, expires_lo | snapshot data times | observation bounds; event ∈ (last_seen, ended_at] | no ingest time; re-sighting does not reopen the row (A2-01) |
| sales_hourly (history) | hour | hour of the **noticing** snapshot | not the event hour | – |
| auction_bounds (history) | posted_by, alive_to, gone_by | client scan time + measured lag | bounds on the API clock | deleted after use (no audit trail) |
| item_snapshots / variant_snapshots | via snapshot_id | data time | – | – |
| addon_scans (addon) | started_at, finished_at (client `time()`), imported_at, api_taken_at, api_checked_at | client / app | scan observation; import = availability | client-clock skew not stored |
| addon_auctions | none (scan's) | – | – | – |
| addon_sellers | seen_at | client | – | – |
| my_auction_results | received_at (estimated, A2-22), imported_at | client estimate | event ≈ final mail arrival | addon `recordedAt` is parsed but not stored |
| my_posts | posted_at (client), imported_at | client | decision time | the time Data.lua was loaded |
| my_buys / my_buy_tries | bought_at / tried_at, data_at | client / data time | – | – |
| rec_journal (addon) | at = data time | API | **not** when Price Broker had it (A2-36e) | export time, load time |
| kpi_* (stats) | computed_at | app | – | the data watermark used (`t_end`) is not stored on most rows |

Models that can see unavailable information: A2-36 (a–f). Labels refined after the fact (intrahour) are acceptable for training labels, but the replay then uses refined labels with an un-refined feature set. The effect is minor.

---

## 3. Queries to run (read-only; checked against schema.py and dbfiles.py)

Open `history.db` and attach the other two files: `ATTACH 'stats.db' AS stats; ATTACH 'addon.db' AS addon;`. Unqualified names resolve correctly after that. All queries passed `EXPLAIN` on a freshly created three-file database (`docs/audit/evidence/queries.sql`).

```sql
-- Q1 (A2-01) auctions ended but seen again later
SELECT region, house_id, COUNT(*) AS n, SUM(outcome='sold') AS as_sold
FROM auctions WHERE ended_at IS NOT NULL AND last_seen >= ended_at GROUP BY 1,2;

-- Q2 (A2-02/09) outcome mix and unknown weights
SELECT region, house_id, outcome, COUNT(*) AS auctions, SUM(quantity) AS units,
       AVG(p_sold) AS mean_p_sold, SUM(p_sold IS NULL AND outcome='unknown') AS no_clock
FROM auctions WHERE ended_at IS NOT NULL GROUP BY 1,2,3;

-- Q3 (A2-13) with_sale vs genuine
SELECT region, house_id, SUM(with_sale) AS with_sale, SUM(ended) AS ended,
       SUM(genuine) AS genuine, SUM(unk_sold) AS unk_sold FROM kpi_daily GROUP BY 1,2;

-- Q4 (A2-34) endings excluded as gaps and 'sold' units inside them
SELECT region, house_id, COUNT(*) AS ended, SUM(ended_at - last_seen > 7200) AS gap_excluded,
       SUM(CASE WHEN ended_at - last_seen > 7200 AND outcome='sold' THEN sold_quantity ELSE 0 END) AS gap_sold_units
FROM auctions WHERE ended_at IS NOT NULL GROUP BY 1,2;

-- Q5 longest snapshot gaps
SELECT s.region, s.house_id, s.taken_at,
       s.taken_at - (SELECT MAX(p.taken_at) FROM snapshots p WHERE p.region=s.region
                     AND p.house_id=s.house_id AND p.taken_at < s.taken_at) AS gap_s,
       s.auctions, s.new_auctions, s.ended_auctions
FROM snapshots s ORDER BY gap_s DESC LIMIT 50;

-- Q6 (A2-33) suspicious mass disappearances / count drops
SELECT s.region, s.house_id, s.taken_at, s.auctions,
       (SELECT p.auctions FROM snapshots p WHERE p.region=s.region AND p.house_id=s.house_id
        AND p.taken_at < s.taken_at ORDER BY p.taken_at DESC LIMIT 1) AS prev_auctions,
       s.ended_auctions
FROM snapshots s WHERE s.ended_auctions > 0.3 * s.auctions;

-- Q7 (A2-11) cancellation-flagged units that sales_hourly still counts as sold
SELECT a.region, a.house_id, SUM(a.sold_quantity) AS sold_units_flagged_cancel
FROM auctions a WHERE a.outcome='sold' AND a.cancel_signal IN ('relist','undercut') GROUP BY 1,2;

-- Q8 (A2-03/04/36) stored check results (look at the 'unknown -> sold' rows of sale_check)
SELECT kind, part, cases, value, value2, detail, computed_at FROM kpi_checks
WHERE kind IN ('sale_check','hidden_flow','promised') ORDER BY kind, cases DESC;

-- Q9 (A2-04) own posts with a game id never seen by the API (fast sales excluded from D1)
SELECT COUNT(*) AS posts_with_id, SUM(a.auction_id IS NULL) AS never_in_api
FROM my_posts p LEFT JOIN auctions a ON a.region = p.region AND a.auction_id = p.auction_id
WHERE p.auction_id IS NOT NULL;

-- Q10 (A2-21/29/45/23) mail quality
SELECT outcome, COUNT(*) AS n, SUM(auction_id IS NULL) AS no_api_auction,
       SUM(COALESCE(gross,0)=0) AS no_gross, SUM(item_id IS NULL) AS no_item,
       SUM(house_id IS NULL) AS no_house, SUM(suffix != '') AS with_suffix
FROM my_auction_results GROUP BY outcome;

-- Q11 (A2-28) possible duplicate mails
SELECT a.character, a.mail_key, b.mail_key, a.received_at - b.received_at AS dt
FROM my_auction_results a JOIN my_auction_results b
  ON a.region=b.region AND a.character=b.character AND a.outcome=b.outcome
 AND a.item_name IS b.item_name AND a.quantity IS b.quantity AND a.gross IS b.gross
 AND a.mail_key < b.mail_key AND ABS(a.received_at - b.received_at) <= 600;

-- Q12 (A2-21) sale mails linked to an API auction whose known seller is not the mail's character
SELECT r.character, r.mail_key, r.auction_id, s.seller
FROM my_auction_results r JOIN addon_sellers s
  ON s.region=r.region AND s.house_id=r.house_id AND s.auction_id=r.auction_id
WHERE LOWER(s.seller) NOT LIKE LOWER(r.character) || '%';

-- Q13/Q14 (A2-25) posts whose game id points to a different item/price/stack (id swap or id-space mismatch)
SELECT p.character, p.posted_at, p.item_id, a.item_id AS api_item, p.unit_price,
       a.unit_price AS api_unit, p.quantity, a.start_quantity, a.first_seen - p.posted_at AS first_seen_lag_s
FROM my_posts p JOIN auctions a ON a.region=p.region AND a.auction_id=p.auction_id
WHERE a.item_id != p.item_id OR a.unit_price != p.unit_price OR a.start_quantity != p.quantity;

-- Q15 (A2-22) delay of the sale mail vs the API vanish
SELECT COUNT(*) AS n, AVG(r.received_at - a.last_seen)/3600.0 AS mail_after_last_seen_h,
       AVG(a.ended_at - r.received_at)/3600.0 AS api_end_after_mail_h,
       SUM(r.received_at > a.ended_at) AS mail_after_api_end
FROM my_auction_results r JOIN auctions a
  ON a.region=r.region AND a.house_id=r.house_id AND a.auction_id=r.auction_id
WHERE r.outcome='sold';
-- same restricted to posts identified by game id
SELECT COUNT(*) AS n, AVG(r.received_at - p.posted_at)/3600.0 AS h_post_to_mail,
       AVG(a.ended_at - p.posted_at)/3600.0 AS h_post_to_api_end
FROM my_posts p JOIN my_auction_results r ON r.region=p.region AND r.auction_id=p.auction_id AND r.outcome='sold'
JOIN auctions a ON a.region=p.region AND a.auction_id=p.auction_id;

-- Q16 (A2-27) complete scans whose rows were dropped before import
SELECT status, COUNT(*) AS scans, SUM(auction_count > 0 AND COALESCE(rows_stored,0)=0) AS rows_lost,
       SUM(api_final) AS final FROM addon_scans GROUP BY status;

-- Q17 (A2-20) match outcomes and rows lacking item info
SELECT match, COUNT(*) AS rows_, SUM(quantity) AS units,
       SUM(item_string IS NULL OR instr(substr(item_string,6), ':') = 0) AS no_item_info,
       SUM(seller != '') AS with_seller
FROM addon_auctions GROUP BY match;

-- Q18 (A2-19) 1:1 matches inconsistent with time left or API life
SELECT COUNT(*) AS matched,
       SUM((CASE a.time_left WHEN 'SHORT' THEN 0 WHEN 'MEDIUM' THEN 1 WHEN 'LONG' THEN 2
            WHEN 'VERY_LONG' THEN 3 END) != x.time_left) AS tl_disagree,
       SUM(a.first_seen > s.started_at + 3600) AS api_first_seen_after_scan,
       SUM(a.last_seen < s.started_at - 3600) AS api_last_seen_before_scan
FROM addon_auctions x JOIN addon_scans s ON s.scan_id = x.scan_id
JOIN auctions a ON a.region = s.region AND a.house_id = s.api_house_id AND a.auction_id = x.auction_id
WHERE x.match = 'matched';

-- Q19 (A2-19) the same API auction given different sellers by different scans
SELECT x.auction_id, COUNT(DISTINCT x.seller) AS sellers FROM addon_auctions x
WHERE x.match='matched' AND x.seller != '' GROUP BY 1 HAVING COUNT(DISTINCT x.seller) > 1;

-- Q20 (A2-26) several posts in the same second (collision risk)
SELECT character, posted_at, COUNT(*) AS posts_same_second FROM my_posts GROUP BY 1,2 HAVING COUNT(*) > 1;

-- Q21 (A2-27) sale mails with no Price Broker post (log truncation or posts made elsewhere), and busiest posting days
SELECT COUNT(*) AS sold_mails_without_post FROM my_auction_results r
WHERE r.outcome='sold' AND NOT EXISTS (SELECT 1 FROM my_posts p WHERE p.region=r.region
  AND LOWER(p.character)=LOWER(r.character) AND p.item_id=r.item_id
  AND p.posted_at BETWEEN r.received_at - 26*3600 AND r.received_at + 600);
SELECT date(posted_at,'unixepoch') AS day, character, COUNT(*) AS posts FROM my_posts
GROUP BY 1,2 ORDER BY posts DESC LIMIT 20;

-- Q22 (A2-37) recent posts whose API auction has already been pruned
SELECT COUNT(*) AS posts_with_id_pruned FROM my_posts p
WHERE p.auction_id IS NOT NULL AND p.posted_at >= strftime('%s','now') - 30*86400
  AND NOT EXISTS (SELECT 1 FROM auctions a WHERE a.region=p.region AND a.auction_id=p.auction_id);

-- Q23 (A2-14/15) unknowns pushed to certainty
SELECT COUNT(*) AS unknown_n, SUM(p_sold >= 0.999) AS p_one, SUM(p_sold IS NULL) AS no_clock,
       AVG(COALESCE(p_sold,-1)) AS avg_p FROM auctions WHERE outcome='unknown';

-- Q24 (A2-12) share of the 14-day window lost in gaps > 2 h (velocity bias)
SELECT region, house_id, SUM(CASE WHEN gap > 7200 THEN gap ELSE 0 END)/3600.0 AS gap_hours,
       (MAX(taken_at) - MIN(taken_at))/3600.0 AS span_hours
FROM (SELECT region, house_id, taken_at,
             taken_at - LAG(taken_at) OVER (PARTITION BY region, house_id ORDER BY taken_at) AS gap
      FROM snapshots WHERE taken_at >= (SELECT MAX(taken_at) FROM snapshots) - 14*86400)
GROUP BY 1,2;

-- Q25 (A2-09/35) label by last time-left bucket (non-gap endings)
SELECT time_left, outcome, COUNT(*) AS n, SUM(quantity) AS units FROM auctions
WHERE ended_at IS NOT NULL AND ended_at - last_seen <= 7200 GROUP BY 1,2;

-- Q26 (A2-07) undercut flags whose reference listing is another stack size
SELECT COUNT(*) AS undercut_flags, SUM(r.start_quantity != a.start_quantity) AS other_stack_size,
       SUM(r.start_quantity = 1 AND a.start_quantity > 1) AS ref_single
FROM auctions a JOIN auctions r ON r.region=a.region AND r.house_id=a.house_id AND r.auction_id=a.cancel_ref
WHERE a.cancel_signal='undercut';

-- Q29 (A2-23) characters posting several suffixes of one item (pairing ambiguity)
SELECT character, item_id, COUNT(DISTINCT suffix) AS suffixes FROM my_posts GROUP BY 1,2 HAVING COUNT(DISTINCT suffix) > 1;

-- Q30 (A2-38) where the disputed tables really live
SELECT 'main' AS file, name FROM main.sqlite_master WHERE name IN ('rec_journal','kpi_own_offsets','auction_bounds')
UNION ALL SELECT 'stats', name FROM stats.sqlite_master WHERE name IN ('rec_journal','kpi_own_offsets','auction_bounds')
UNION ALL SELECT 'addon', name FROM addon.sqlite_master WHERE name IN ('rec_journal','kpi_own_offsets','auction_bounds');

-- Q31 (A2-36e) journal rows used as "the promise in force" vs post time
SELECT r.at, r.item_id, r.rec_price, p.posted_at, p.posted_at - r.at AS age_s
FROM rec_journal r JOIN my_posts p ON p.region=r.region AND p.item_id=r.item_id AND p.suffix=r.suffix
 AND r.at <= p.posted_at AND r.at >= p.posted_at - 86400 LIMIT 50;
```

---

## 4. What is sound (for balance)

- **Downloads.** Every house is staged to disk before one write transaction, with `mark_stats_pending` inside it (`downloader._run:411-430`). The `Last-Modified` time is used as data time.
- **Statistics.** They are computed in a sandbox and published in one transaction, so the window never sees a mix (`sandbox.py`).
- **Exclusions in `kpis`.** Gaps over 2 h are excluded, and so are relist/undercut auctions. Exposure is computed with gap-aware durations.
- **SavedVariables handling.** The file is never edited. A partial or corrupt file is retried. Copies are kept (10 per account). The import note frees only what the database holds.
- **Migrations.** One transaction per step, each tested from the previous version. The only caveat is cross-file atomicity (A2-31).
- **Mail dedupe.** The 1.7.0 stable signature in the addon plus `_MailIndex` in the app address the known taken-mail duplicates.
- **Repeat-safe imports.** Imports use INSERT OR IGNORE or primary keys (posts, mails, buys through `ix_my_buys_key`, tries, scans by `scan_id`), so importing the same file twice adds nothing (apart from A2-26).
