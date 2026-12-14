# 21 — PR 10B: A2-01, auctions listed again after they ended (phantom sales)

Phase 0, 14-12-2026. Code: `downloader/auction_forever/lifecycle.py`, the hook in `history.HistoryDB.record`, `kpis.redo_reopened_days`, migration 26, setting `reappear_fix` (**off by default**), methodology section 34, tests in `tests/test_lifecycle.py`. The PR stays **unmerged** until independent review. Merging and switching the flag on in production are **separate** approvals. Every figure comes from **one backup (20261213-130333, house 114, pve_horde)** and is not generalized.

## 1. Question and answer in short

* **Why can an auction be ended and then appear again?** The ingestion ends every auction missing from a picture. When a later picture lists it again, the code never re-opens it (§2).
* **Does that produce duplicate endings or phantom sold units?**
  * There is no duplicate terminal row: the primary key allows one row per auction.
  * There are **phantom sales**: every one of the 29,751 reappeared auctions was first ended as "sold". That is 1,782,013 units counted then and never taken back.
  * The real end is never recorded.
  * Purchases made after the reappearance are added on top. This is what makes 933 auctions look as if they sold more units than they listed.
* **Which layer?** Ingestion is where it starts (lifecycle persistence). The error then flows into the hourly sales (`sales_hourly`) and into the daily rollups (`kpi_daily`, `kpi_hours`, `kpi_to_sell`). The statistics only read it.
* **How much does correcting it change?**
  * 46,914 of 109,334 statistics rows change; 2,246 of them are directly touched.
  * 343 rows change exported fields above the analytical thresholds: 327 commodities and 16 gear.
  * Almost all of those are in the top liquidity quartile (332).
* **Is cap_units redundant after the correction?** In this backup, yes: S3 attributes 0 rows to `cap_units`. All 933 over-sold auctions are reappeared ones. It stays useful as a **defensive invariant** (`sold_more_than_listed`), not as a correction.
* **Does it prevent future inconsistencies?** Yes, with the flag on: prevention runs in the ingestion, separately from the historical repair (§3).

## 2. Root cause (mechanism first)

The relevant code is `history.HistoryDB.record`, steps 2–3. The flag-off code is unchanged.

1. `previous` holds only the auctions still listed (`ended_at IS NULL`).
2. An auction in `previous` that is missing from the new picture is ended at that picture. Its outcome comes from `guess_outcome(time_left, gap)`: with hourly pictures, LONG or VERY_LONG means "sold". Its listed units are added to `sold_quantity` and to the hour's `sales_hourly.sold`.
3. When a later picture lists it again, it is not in `previous`, so it is treated as a new auction. The `INSERT … ON CONFLICT` meets the stored row and updates only the quantity, time left, last sighting and partial purchases. Nothing resets `ended_at`, `outcome`, `sold_quantity`, the cancellation signal, or the hourly sale.
4. From then on it is never in `previous` again:
   * its real end is never seen;
   * each later picture treats it as "new";
   * that makes it a possible re-post reference for the cancellation check of other auctions. It was the reference of 3,756 of 3.13 M relist signals (0.12 %).
   * Purchases while it is listed again are added to a `sold_quantity` that already holds the phantom sale.

**What the data show about the cause of the absence** (read-only on the backup):

* **Missing, not re-used:**
  * the reappeared rows have the same item and price; the row keeps both, so a re-use with another item would have to show there as a contradiction, and none can be seen;
  * they are last seen a median 5.5 h after their first end (P10 4.5 h, P90 21 h, maximum 22.5 h);
  * their last time-left bucket is mostly SHORT or MEDIUM;
  * 2,009 are still listed at the backup.

  This is the profile of an auction that was absent from one or a few pictures and then ran its course, not of a new auction under an old id.
* **Bursts:**
  * the first ends fall in 80 of 332 pictures, 72 % in 20 of them;
  * they come in runs of consecutive pictures (for example 1797112355–1797123267, 1796766468–1796779201, 1796162582–1796176131);
  * in those pictures they are at most 2.5 % of the endings;
  * the pictures' auction counts are normal, so they are not truncated downloads.
* **Picture gaps:** pictures taken 1.2–2 h after the previous one show more reappearances per picture (149 vs 85). When the picture after the end is late, the rate is 266 vs 69 per picture.

**What stays uncertain:**
* why the API leaves a listed auction out of a picture. The candidates are a server-side partial picture or a replica lag;
* whether some reappearances are an id re-used for another lifecycle. The old code overwrote nothing that would show it. With the flag on, any id listed again with another item, suffix, price or more units is recorded as an **identity conflict** and never merged, so future data will measure this.

**Contrary evidence and alternatives kept:**
* It is not "delayed observations": no picture older than the newest is ever stored (`taken_at <= newest` is refused).
* It is not "out of order": the same rule applies.
* It is not "replenishment": a re-sighting never shows more units than the last sighting in the stored rows. The check now enforces it.

## 3. The correction (A2-01 only, flag `reappear_fix`, default off)

**Three parts, kept apart:**

| Part | Where | What it does | Persistent state |
|---|---|---|---|
| Prevention | `lifecycle.reopen`, called in `record` before the comparison | An ended auction listed again with the same identity (item, suffix, unit price, units ≤ last seen) is re-opened: first end, outcome, cancellation signal and sale chance undone; the phantom units taken back from `sold_quantity` and from the hour's `sales_hourly`. It then ends normally. Another identity → `identity_conflict`, left alone, recorded once | `auctions`, `sales_hourly`, `auction_reopenings` (append-only, values before + deltas) |
| Historical repair | `lifecycle.repair` (also the 7B engine's `reappear`, one implementation) | The same undo for rows already stored (`last_seen >= ended_at`); the new end at the first picture after the last sighting, labelled by `guess_outcome`; still listed if none. Purchases while listed again and the new end are added to the hourly sales of the new end's hour | same |
| Rollups | `kpis.redo_reopened_days` in `prepare_kpis` | The days of every changed end (before and after) are added up again (`redo_rollup_days`), from a watermark in `meta` | stats rollups; idempotent |

**The units counted at the first end** are recovered exactly for a "sold" end. The relation is `sold_quantity = (start − q_end) + q_end + (q_end − qty)`, so `q_end = sold − start + qty`. For another outcome the last quantity seen is used; this is exact only when nothing was bought later. All 29,751 rows in this backup were "sold" ends.

**Not destructive.** No row is deleted. `auction_reopenings` keeps each row's values before the change and every hourly delta.

**Activation** (a separate approval after this PR is merged; not done):
1. Make a backup; check it (`backup_check`).
2. Turn on Settings → Calibration and my results → "Re-open auctions listed again after they ended (A2-01)". Prevention applies from the next download.
3. Optional and separate: run the historical repair (`lifecycle.repair`) on the database, then let the next statistics run add up the changed days.
4. Watch the guardrails (§6) for 14 days.

**Rollback:**
* Flag off: no new re-openings.
* `lifecycle.restore` puts every recorded row back to its values before the change, reverses the hourly deltas, and marks the record restored. It runs once; a second call restores nothing. The rollup days are added up again from the same record.
* For prevention re-openings, the restore puts back the recorded first end; the database then holds what the old code would have kept for that auction.
* **Real copy:**
  * the repair of 29,751 rows, then the restore, gives the **same SHA-256** of `auctions` and `sales_hourly` as before (`9370dd52…` / `bc1fd278…`);
  * the second repair finds 0 rows;
  * 215 s on the 3 GB copy.

## 4. Deterministic acceptance

| Invariant | Evidence | Result |
|---|---|---|
| one active lifecycle per auction identity | `test_with_the_flag_the_auction_has_one_lifecycle`, `test_an_auction_missing_twice_still_has_one_lifecycle`; real repair: `ended_then_seen_again` 29,751 → 0 | holds |
| no duplicate terminal accounting | phantom hourly sale taken back (synthetic: 10 → 5 units); real: 1,782,013 phantom units taken back | holds |
| sold ≤ reliably listed units | real `sold_more_than_listed` 933 → 0; synthetic 7 → 5 | holds |
| no obsolete sales left in rollups | rollup days of every changed end added up again (`test_the_rollup_days…`); 7B rebuild in S1 | holds |
| partial sales | purchases before the gap, during the absence and after the reappearance are each counted once (synthetic) | holds |
| idempotent | repeated picture and re-run of repair change nothing; restore runs once; redo watermark | holds |
| repeated, missing, delayed, out-of-order pictures | same picture refused; older picture refused; double gap | holds |
| houses and regions isolated | every read and write by region + house + auction; `test_houses_are_isolated` | holds |
| restart / backup restore | restart between pictures gives the same database; real restore round trip identical | holds |
| identical behaviour with the flag off | flag-off runs byte-identical, `auction_reopenings` empty; 7B S0 and S0r unaffected by this code (S0c vs stored: 0 differences) | holds |
| identity re-use never forced | another item / price / more units → `identity_conflict`, not merged | holds (0 in this backup's stored rows; measurable prospectively) |

## 5. Impact (PR 7B engine, real backup)

**Run:**
* report `/mnt/project-files/phase0/pr10b/correction-impact-10b-real-20261213.json` (results SHA-256 `2684c12c…`);
* code `0ff1e5d` (this PR's code; the later commits change only text);
* settings given (`analysis.json`), engine and label windows 14 d;
* S1 run twice with an identical content hash (`8f6d947c…`).

**Baselines kept apart:**
* **Historical-code reproduction** S0c (code 88c9f24) equals the stored statistics: 0 differences.
* **Current-code baseline** S0 differs from S0c by documented code drift on every row. Flag-off equivalence is therefore demonstrated against the **same current code and inputs** (S0 / S0r, and the flag-off tests), not against S0c.
* **Rebuilt-rollup baseline** S0r: 2,556 rows differ from S0 because the rollups are added up again; that is not attributed to the correction.

**The 10A baseline** (`/mnt/project-files/phase0/pr10b/baseline-10a/`, same dataset `dc4ff07a…`) is **compatible** with this report on every check, including `settings_independently_verified`. The settings come from `analysis.json`, independently of the report. That S0c reproduces the stored statistics exactly with them is the evidence that they are the run's settings, not a proof.

| | S1 reappear vs S0r |
|---|---|
| auctions re-opened / items | 29,751 / 1,124 |
| their first ends (all "sold": 9,216 genuine, 15,519 relist, 5,016 undercut) re-labelled | expired 11,421; unknown 11,504; sold 4,817; still listed 2,009 |
| phantom units taken back | 1,782,013 (hourly sold units net −1,408,499) |
| statistics rows changed | 46,914 (direct 2,246; market-wide 44,668) |
| exported fields changed / above threshold | 3,342 / **343** (direct 326, indirect 17) |
| decision-field flips | 59 (45 on a statistics change under 5 %) |
| commodity / gear above threshold | 327 / 16 |
| liquidity q4 / q3 / q2 / q1 above threshold | 332 / 4 / 5 / 2 |

**Changes by quantity** (rows changed; median, P95 and maximum of the relative change):

| Quantity | Rows | Median | P95 | Maximum |
|---|---|---|---|---|
| sold units | 2,198 | 0.4 % | 2.8 % | — |
| cancelled units | 1,952 | 2.0 % | 9.7 % | — |
| demand 24 h P50 | 618 | 1.2 % | 9.8 % | — |
| demand 8 h P50 | 419 | 2.3 % | 17 % | — |
| P50 | 294 | 0.9 % | 8.1 % | — |
| recommended price | 98 | 3.6 % | 40 % | — |
| sell probability 8 h (absolute) | 2,198 | 0.0011 | 0.0093 | 0.054 |
| sell probability 24 h (absolute) | 2,198 | 0.0007 | 0.0081 | 0.108 |
| shown chances 2 / 8 / 24 h (absolute) | ≈ 13,300 | < 0.0001 (global calibration) | < 0.0001 | 0.40 / 0.37 / 0.24 |

**Against PR 7B v3**, which repaired the auctions only, the same rows change (46,914). Rows above the export threshold rise from 207 to **343**: taking the phantom units out of `sales_hourly` too moves the sales-based fair value and the flip fields. Part of A2-01's impact was invisible to 7B.

**cap_units:** S2 alone changes 933 rows; in S3, 0 rows are attributed to it (interaction 0). It is redundant in this backup.

## 6. Hypotheses: supported, contradicted, open

| Hypothesis (brief) | Result |
|---|---|
| reappearances produce invalid ended states and overstated sold quantities | **supported**: 29,751 ended-then-seen rows, 1.78 M phantom units, 933 over-sold |
| largest direct effects in high-turnover commodities | **supported**: 327 of 343 above threshold are commodities; 332 in q4 |
| many corrected rows, few material recommendation changes | **supported**: 46,914 rows, 343 above threshold, 98 recommended prices |
| global calibration propagates small changes to unaffected items | **supported**: 44,668 indirect rows, median change 0.03 %; 17 above threshold |
| some reappearances are API gaps, delayed observations or id re-use | **gaps supported**, delayed / out-of-order **ruled out** by the ingestion rule, re-use **not observed** (checked prospectively) |
| cap_units redundant here, useful as a defensive invariant | **supported** |
| predictive performance may move either way | **open**: not measured. The API-linked own-outcome sample is exploratory and heuristic (doc 20), and the exact power test cannot detect a label effect there |
| fewer phantom sales reduce demand, interacting with opposite biases | **partly supported**: sold units and demand fall (median 0.4 % / 1.2 %); the interaction with sold-only and outcome-dependent selection biases (doc 20 §9) is not measured |

**Contrary or unexpected:**
* The re-labelled ends are mostly **not sales**. Of the 29,751 first "sold" ends, only 4,817 end as sold; 11,421 expire and 11,504 are unknown. The earlier relist / undercut signal had already turned 20,535 of them into cancellations, so part of the phantom sale was "cancelled" for the wrong reason.
* The hourly-sales layer matters more than 7B showed: 136 more rows above threshold.

No improvement in label accuracy, prediction or economics is claimed.

## 7. 14-day guardrail protocol (for a later activation decision; not approved)

The thresholds are the starting points proposed in report 20 §6, **for review**. They are not approved production thresholds. The baseline is the 14 days before activation, from the KPI snapshots (doc 07) and the journal.

| Guardrail (doc 07) | Measure | Proposed rollback trigger | When it cannot be measured / too small |
|---|---|---|---|
| deposits lost | 7-day mean of deposits lost per day (PR 9 accounting) | > 25 % above baseline | fewer than 20 own expiries in the window: report "not measurable", no trigger, observation extended 7 days |
| aged inventory | units held > 7 days (journal WAIT / bags) | > 25 % above baseline | journal acceptance pending: proxy from posts only, labelled |
| time to sell | median hours post → sale mail, own posts | > 25 % longer | fewer than 30 sales: not measurable, extend |
| sell-through | binary full observations (doc 20) | > 10 points below baseline, outside its item-cluster interval | fewer than 100 observations: not measurable |
| promised vs achieved | doc 04 §5 | gap widens > 5 points | fewer than 100: not measurable |
| stale data | share of decisions on data older than 2 h | > 20 % | no journal: snapshot age from the app log |
| job reliability | downloads, statistics runs and imports finished / started; `identity_conflicts` per day | any failed job caused by the flag; conflicts > 0.5 % of re-openings | always measurable |
| invariants | `lifecycle.invariants` daily | any `ended_then_seen_again` (excluding conflicts), `sold_more_than_listed` or negative hourly sales > 0 | always measurable |

A guardrail that cannot be measured is reported as such and is never read as a pass. If a guardrail is breached, the flag goes off and `restore` is decided separately.

## 8. Tests, reproduction, not in scope

* **Tests** (`tests/test_lifecycle.py`, 14):
  * old behaviour reproduced; one lifecycle with the flag;
  * idempotent on repeated and older pictures; identity conflict never merged, recorded once; more units = not the same auction;
  * houses isolated; flag off byte-identical;
  * repair and restore round trip; repair = prevention; repair with no later picture;
  * rollup days; units counted at the end; restart between pictures; double gap.

  The 7B tests use the shared repair. The migration lists include 26.
* **Reproduce:**
  * `python -m auction_forever.correctionimpact <backups> 20261213-130333 --work <dir> --stored-code <88c9f24 downloader> --settings analysis.json --scenario S0c|S0|S0r|S1|S2|S3`, then `--out`;
  * the repair / rollback check script is documented in this PR's comment.
* **Not in scope:** activation, pricing, recalibration, trading, corrections 10C–10G.
