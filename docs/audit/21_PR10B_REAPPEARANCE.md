# 21 — PR 10B: A2-01, auctions listed again after they ended (phantom sales)

Phase 0, 14/15-12-2026. Code: `downloader/auction_forever/lifecycle.py`, the hook in `history.HistoryDB.record`, `kpis.redo_reopened_days`, migration 26 (additive table `auction_reopenings`), setting `reappear_fix` (**off by default**), methodology section 34, tests in `tests/test_lifecycle.py` and `tests/test_flag_off_equivalence.py`. Revised after the independent review of PR 110 (§9–§12) and after its final review (§13: backup identity and maintenance boundary, retention completeness, activation baseline).

The final review authorized the **technical merge** once the three localized corrections of §13 pass with green CI. Merging activates nothing: `reappear_fix` stays **off** and no historical repair is run in production. Merging, switching prevention on and running the historical repair are **three separate** approvals; only the first is given. The guardrail thresholds (§8) stay pending the activation review. Every figure comes from **one backup (20261213-130333, house 114, pve_horde)** and is not generalized.

## 1. Question and answer in short

* **Why can an auction be ended and then appear again?** The ingestion ends every auction missing from a picture. When a later picture lists it again, the old code never re-opens it (§2).
* **Duplicate endings or phantom sold units?**
  * No duplicate terminal row: the primary key allows one row per auction.
  * **Phantom sales**: all 29,751 reappeared auctions were first ended as "sold". Their first ends counted **1,782,013 units** (gross units taken back by the repair). After the repair re-ends them, the **net** change of hourly sold units is **−1,408,499** (§5). These are two different quantities and are reported apart.
  * The real end is never recorded; purchases after the reappearance are added to `sold_quantity` on top (the 933 auctions that look as if they sold more than they listed) but **never** to `sales_hourly` (78,428 units: `sold_quantity` and `sales_hourly` disagree by exactly that before the repair and agree after it).
* **Which layer?** Lifecycle persistence in the ingestion, combined with API pictures that leave some listed auctions out. The error flows into `sales_hourly` and the daily rollups; the statistics only read it.
* **How much does correcting it change?** 46,914 of 109,334 statistics rows; **343** rows change exported fields above the analytical thresholds (327 commodity, 16 gear; 326 direct, 17 indirect); 59 decision-field flips (45 on a statistics change under 5 %). **337 of the 343 do not depend** on the hourly-attribution assumption (§9 Q2).
* **Is cap_units redundant?** In this backup only: S3 attributes 0 rows to it. It stays a defensive invariant.
* **Reconstructed, not confirmed.** Every new end of the historical repair is a label reconstructed by the app's own rule (`guess_outcome`), never confirmed by the game. Only the removal of the first end's units is exact.

## 2. Root cause (mechanism first)

`history.HistoryDB.record`, steps 2–3 (unchanged with the flag off):

1. `previous` holds only the auctions still listed (`ended_at IS NULL`).
2. An auction in `previous` missing from the new picture is ended there; `guess_outcome(time_left, gap)` labels it (hourly pictures: LONG / VERY_LONG = sold). Its units go to `sold_quantity` and to the hour's `sales_hourly`.
3. A later picture listing it again treats it as new: `INSERT … ON CONFLICT` meets the stored row and updates only quantity, time left, last sighting and `sold_quantity += old − new`. Nothing resets the end, its label, its units or its hourly row; the re-sighting's **item, price and variant are dropped** (the first ones stay).
4. From then on it is never in `previous`: its real end is never seen; each later picture counts it as new, so it can be the re-post reference of another auction's cancellation check (§9 Q7); purchases go to `sold_quantity` only.

**What the stored data can and cannot show (review P0-57, corrected).** The earlier version of this report said that unchanged item and price showed the ids were not re-used. That was wrong: the upsert keeps the first item, price and variant and stores nothing of the re-sighting, so the stored rows **cannot** distinguish a missed observation from an id re-used for another auction, nor from replenishment. What remains as evidence (§9 Q4–Q6):

* the stored quantities are consistent with one auction in every row (no row implies more units after the end than at it: 0 of 29,751);
* the first ends fall in **80 of 332 pictures**, in three runs of consecutive pictures on three days; at those pictures the auction count is normal (median 1.00 of the neighbouring pictures, 2 of 80 below 0.9) and the time since the previous picture is ordinary (median 1.01 h, as for all other pictures);
* they are last seen a median 5.5 h after the first end; 2,009 are still listed at the backup.

This **fits** pictures that leave out a small share of listed auctions for a few hours (a partial server picture or replica lag) **better** than id re-use, but it does not prove it. The earlier claim that late pictures (1.2–2 h gaps) show more reappearances is **not confirmed** by the per-picture rate: the gap before the affected pictures is the same as before the others.

**Prospectively** the question becomes measurable: with prevention on, any id listed again with another item, suffix, variant, price or more units is an **identity conflict**, recorded per episode and never merged.

## 3. The correction: two operations, controlled separately

| Operation | Where | What it does | Rollback |
|---|---|---|---|
| **Prevention** | `lifecycle.reopen`, in `record` before the comparison, only with `reappear_fix` on | An auction ended at a previous picture and listed again with the **same identity** (item, suffix, variant, unit price, units ≤ last seen), **not seen since its end**, is re-opened: end, label, cancellation signal, sale chance undone; its counted units taken back from `sold_quantity` and from the hourly row (checked to hold them). It then ends normally; purchases meanwhile are counted in the hour of the picture that saw them. Another identity → `identity_conflict` episode, never merged; an id with a conflict on record is never re-opened. A row already seen again by the old code, or whose hourly row no longer holds the units, is recorded as `skipped` and left to the old code | **Not restorable from its record** (it changes how the whole picture was compared: other auctions' cancellation references, new-auction counts, purchases noticed later). Rollback = setting off; for the old database, the verified pre-activation backup (§8) |
| **Historical repair** | `lifecycle.repair`, run only by the explicit command `python -m auction_forever.lifecycle repair` (needs a VERIFIED backup holding every picture of the database); also the 7B engine's `reappear` | Rows ended and seen again, **only where the first end's units are known** (`first_end`) and the hourly row still holds them, never a known conflict: the first end undone; new end at the first picture after the last sighting (`guess_outcome`, reconstructed; cancellation left unchecked, NULL) or still listed. Units bought after the first end go to the hour of the new end (an **imputation**, §4). The others are recorded as `skipped` and left alone | `lifecycle.restore` of the whole run: **exact or refused before any change** (§6) |
| Rollups | `kpis.redo_reopened_days` in `prepare_kpis` | Days of every changed end (re-openings, repairs, **restores**) added up again from a watermark; days that may have lost auctions to retention keep their stored sums (`reopen_days_kept`) | the same mechanism (a restore is a record of its own) |

`auction_reopenings` keeps every change with the **whole row before and after** and the exact hourly deltas, a batch per repair run, and the evidence class. It is append-only except `seen_last` (end of a conflict / skip episode) and `restored_at`.

## 4. Historical evidence classes (review P0-56)

`sold_quantity = (start − q_end) bought before + q_end counted at a "sold" end + (q_end − quantity) bought after`, so for a **sold** first end `q_end = sold − start + quantity` exactly. Another first end added nothing to `sold_quantity`: its units are known only when nothing was ever bought (`quantity = start`), else they lie anywhere in `[quantity, start]`.

| Class | Rule | Treatment | Real backup |
|---|---|---|---|
| exact | first end's units known, nothing bought after it | repaired | **28,818** |
| estimated | units known; units bought after the first end known in number, **not in hour** | repaired; those units put in the hour of the new end (or last sighting) | **933** (78,428 units) |
| unrecoverable: units_at_first_end_unknown | unknown / expired first end and later purchases | not repaired, recorded, hourly evidence kept | 0 |
| unrecoverable: units_inconsistent | stored quantities contradict one auction | not repaired | 0 |
| unrecoverable: hourly_evidence_missing | the hourly row no longer holds the units | not repaired (never negative) | 0 |
| unrecoverable: identity_conflict | a known conflict | not repaired | 0 |

The 933 estimated rows are exactly the 933 "sold more than listed" auctions. The imputed hour is tested by sensitivity (S1u leaves those units out of `sales_hourly`, as the old code did): §9 Q2. No new sale-timing model.

## 5. Real copy: repair, conservation, rollups

`/mnt/project-files/phase0/pr10b/v2/repair-rollback-real-20261213-v2.json` (script `repair-rollback-check.py` next to it; code 6576759; a copy of the backup's history and stats files, deleted afterwards; 20 min).

* **Invariants** before → after repair: `ended_then_seen_again` 29,751 → 0; `sold_more_than_listed` 933 → 0; open with outcome, conflicts, negative hourly rows 0 → 0.
* **Gross vs net:** units removed from first ends 1,782,013 (all "sold"); units added: 78,428 bought after the first end, 295,086 sold at the new end, 671,790 unknown, 628,260 expired. **Net hourly sold −1,408,499**; `sold_quantity` −1,486,927.
* **Conservation** (all hold): every hourly column and `sold_quantity` change by exactly the recorded deltas; after the repair `SUM(sold_quantity) = SUM(sales_hourly.sold)` = 100,410,487 (before they differed by the 78,428 untimed units).
* **New labels:** expired 11,421, unknown 11,504, sold 4,817, still listed 2,009 (reconstructed).
* **Idempotent:** a second repair finds 0 rows.
* **Rollups:** after the repair, the incremental path (redo changed days + update) gives **the same** `kpi_daily`, `kpi_hours`, `kpi_to_sell` as a full rebuild. Retention: nothing pruned is detected in this backup (oldest end 0.8 h after the first picture), no day kept.
* **Write lock:** the repair of 29,751 rows held the write lock **5.6 s**; the restore 6.5 s.

## 6. Rollback (review P0-54, P0-55)

`lifecycle.restore(batch)` undoes **one repair run exactly or not at all**. It refuses before any change when the batch is unknown, already restored or a prevention record; when the **maintenance boundary** recorded by the repair has moved (any picture downloaded, thinned or deleted, or any change of the hourly sales totals since the repair; §13 P0-54b); when any repaired row is gone (retention) or differs in any column from what the repair left (a later picture listed, bought from or ended it; a later re-opening or repair touched it); or when reversing the hourly deltas would take a row below zero. Otherwise rows get their values back and every delta is reversed: that is exactly the database without that repair, because later pictures cannot have depended on rows they never changed. Each undone record gets a `restored` record (a new id, so the rollup days are added up again even after the watermark passed the repair) and `restored_at`. One transaction: a crash leaves the database as before, and the restore can be run again.

**Real copy:**
* a repaired row touched afterwards (one column) → restore **refused**, nothing changed;
* dry run → 29,751 would be restored;
* restore → **the same SHA-256** of `auctions` and `sales_hourly` as before the repair (`9370dd52…` / `bc1fd278…`); the rollups after the restore equal a full rebuild and equal the rebuild before the repair;
* a second restore → refused ("restored already").

**Limits, stated plainly:**
* Prevention is **never** restored from its record. Its rollback is the setting off plus, for the old database, the verified backup made before activation. Pictures downloaded since that backup are lost in that case (the API serves only the current picture); addon data are in their own file and not affected.
* A repair run is restorable only **before the next download** (maintenance boundary, enforced in code: a later picture refuses the restore even when it changed none of the repaired rows) and while none of its rows has changed. Rebuilding the rollups (stats.db) does not move the boundary: a restore right after a statistics run or a full rollup rebuild is allowed. Several repairs are restored newest first. **No exact rollback after 14 days is claimed.** After that the recovery is the verified pre-repair backup, with the same loss of later pictures.
* A rollup day is re-added from the stored auctions only when it is **known complete** (`kpis.day_status`, §13 P0-55b). Days known incomplete (before the deletion boundary `prune_auctions` now records) and days of unknown completeness (a database pruned before the boundary was recorded) keep their stored sums, are listed with their status in `meta.reopen_days_kept` and are reported by `check` as `rollup_days_not_redone`; their rollups can stay inconsistent with the auctions until the window drops them. They are unresolved, never a pass.

## 7. Deterministic acceptance

| Invariant | Evidence | Result |
|---|---|---|
| one lifecycle per auction identity | `test_with_the_flag_the_auction_has_one_lifecycle`, `…missing_twice…`; real 29,751 → 0 | holds |
| no duplicate terminal accounting | the first end's units taken back from `sold_quantity` and the hourly row; real conservation checks | holds |
| sold ≤ listed | real 933 → 0 | holds |
| no obsolete sales in rollups | incremental = full rebuild after repair and after restore (tests and real copy); restores are new records | holds |
| partial sales | prevention counts them in the hour seen; repair counts them once (estimated hour) | holds |
| idempotent | repeated / older pictures refused; repair twice; restore once; skips recorded once; redo after a crash before the watermark | holds |
| houses and regions isolated | keys always region + house + auction; `test_houses_are_isolated` | holds |
| restart / backup restore | restart between pictures; restore interrupted half-way then run again | holds |
| flag-off equivalence | **old vs new**: golden digests of the previous main commit fd7a9a2 on frozen inputs (every table, rollups, statistics, Data.lua projection) equal this code's; real backup: fd7a9a2 vs this code, S0 and S0r: statistics, export and labels identical (only the new setting's key differs) | holds |
| identity re-use never forced | conflict episodes; variant; compatible after a conflict not re-opened; repair skips known conflicts | holds |
| no negative hourly row | checked before every change; `NegativeHourly` rolls back | holds |
| pre-existing vs new violations | activation baseline (`lifecycle baseline`, `check --baseline`): pre-existing, worsened, new, resolved per kind, plus skips, unrecoverable cases, preventions and identity-conflict episodes since; negative hourly rows included; no baseline = not measurable | ready (§13 P0-59) |

## 8. Activation and guardrails (not done; for later separate approvals)

**Before activation (either operation):**
1. App closed. Make a backup and check it (Settings → backups; `backup.state` must be VERIFIED). For the repair the command checks, in the same write transaction as the repair, that the backup **represents this database** (§13 P0-54b) and refuses otherwise.
2. `python -m auction_forever.lifecycle baseline <history.db>`: record every pre-existing violation as the activation baseline (here 29,751 ended-then-seen / 933 sold more than listed); daily afterwards `check <history.db> --baseline <id>`.

**Prevention:** Settings → Calibration and my results → "Re-open auctions listed again after they ended (A2-01)". Ingestion overhead: none measurable (60,000 auctions per picture, 1 % missed each time: median 0.58 s vs 0.60 s per picture; `v2/ingestion-overhead.json`).

**Historical repair (independent of prevention):** `python -m auction_forever.lifecycle repair <history.db> --backup <folder> <stamp>` (`--dry-run` first). Then the next statistics run adds the changed days up again. `batches` lists runs; `restore --batch` undoes one within the limits of §6.

**Guardrails for 14 days.** Baseline: the 14 days before activation (KPI snapshots, doc 07; journal). The thresholds are report 20's starting points **for review, not approved**.

| Guardrail (doc 07) | Measure | Proposed trigger | Not measurable when |
|---|---|---|---|
| deposits lost | 7-day mean per day (PR 9) | > 25 % above baseline | < 20 own expiries in the window |
| aged inventory | units held > 7 days | > 25 % above baseline | journal acceptance pending (proxy from posts, labelled) |
| time to sell | median post → sale mail | > 25 % longer | < 30 sales |
| sell-through | binary full observations (doc 20) | > 10 points below, outside the item-cluster interval | < 100 observations |
| stale data | decisions on data older than 2 h | > 20 % | no journal (app log age instead, labelled) |
| job reliability | downloads, statistics runs, imports finished / started; ingestion lock time | any failure caused by the flag; lock > 2× baseline | always |
| invariants | `check --baseline <id>` daily: **new** and **worsened** violations (an auction first seen and ended before activation that reappears after it counts as new; a pre-existing excess that grows counts as worsened), new skips / unrecoverable cases | any new or worsened `ended_then_seen_again`, `sold_more_than_listed`, `open_with_outcome` or negative hourly row; any new unrecoverable case to be investigated | no baseline recorded (not measurable, never a pass) |
| rollup days not redone | `check`: `rollup_days_not_redone` (incomplete / unknown) | any: reported as unresolved | always |
| identity conflicts | episodes per day / re-openings | > 0.5 % of re-openings: investigate (not a rollback by itself) | always |

**Alerts and rollback:** a breached guardrail turns prevention off the same day; the repair is restored only if still restorable (§6), else the decision to go back to the verified backup is taken separately with what it loses. **A guardrail that cannot be measured is reported as "not measurable" and is never a pass**; if a guardrail stays unmeasurable the observation is extended 7 days and activation is not confirmed. Pre-existing violations never trigger anything.

## 9. Scientific questions (review §9; descriptive only)

1. **Exact / estimated / not identifiable:** 28,818 exact, 933 estimated (hour of 78,428 units imputed), 0 not repairable. Every new end is reconstructed, none confirmed by the game.
2. **Sensitivity of the 343 rows to the hourly attribution** (S1u: units bought after the first end left out of `sales_hourly`): S1u has 346 rows above threshold; **337 are common**, 6 only in S1, 9 only in S1u. S1u vs S1 changes 499 rows, 14 above threshold. The finding does not hinge on these two attributions of the hour. S1 and S1u are **two** attributions (the new end's hour vs none): they are **not** proof of independence from every possible hourly distribution of those units.
3. **Net reduction by the first end's label** (gross units removed / net hourly sold units):

   | First end | Rows | Gross | Net sold |
   |---|---|---|---|
   | sold, genuine | 9,216 | 1,255,251 | −983,205 |
   | sold, relist-labelled | 15,519 | 105,043 | −86,789 |
   | sold, undercut-labelled | 5,016 | 421,719 | −338,505 |

   Raw sales (`sales_hourly.sold`) fall by all three; the rollups' genuine sales by the genuine row and the "bought before" part of the cancelled ones; cancellation-labelled units lose the 20,535 rows that the relist / undercut check had re-labelled for a reason that was itself the missing observation.
4. **Concentration:** one house (114; the only house stored). 80 of 332 pictures; the top 10 hold 52 % and the top 20 72 % of the reappearances; these 80 pictures hold 25 % of all endings.
5. **After normalizing** by endings: 0.16 % of all endings overall; median 0.29 % in the affected pictures, P90 1.9 %, maximum 2.5 %. The 10 pictures with the highest rate hold 52 % of the reappearances, the same pictures as by raw count: **the concentration remains**. Neither the auction count (median 1.00 of the neighbours) nor the time since the previous picture (1.01 h) explains it.
6. **Missing observation vs id re-use with the stored evidence:** **no**. The re-sighting's item, price, variant and first time are not stored. Only consistency checks are possible (0 contradictions). Prospectively, prevention records conflicts.
7. **cancel_ref to a reappeared auction:** 6,971 relist-labelled and 1,314 undercut-labelled auctions point at 2,658 and 486 reappeared auctions (0.23 % and 1.4 % of all relist / undercut references). The repair does not re-check them (no cancellation re-classification here). These references are **not** necessarily wrong classifications: the reappeared auction may still have been relisted or undercut; they are references whose basis is now uncertain. This supersedes the earlier figure of 3,756 (a different query, not reproduced).
8. **Uncertainty left until 10E / 10F:** the reconstructed labels inherit `guess_outcome` (10E labels); those 8,285 cancellation references stay; global calibration spreads small changes to 44,668 untouched rows (10F); the effect on probability accuracy is not measured (no independent validation: 0 L1 label changes).

**Contrary or unexpected:** most re-labelled ends are not sales (4,817 of 29,751); the hourly layer moves more export rows than 7B showed (343 vs 207); the picture-gap explanation proposed earlier is not supported.

## 10. Impact (PR 7B engine, corrected report)

* Report `/mnt/project-files/phase0/pr10b/v2/correction-impact-10b-real-20261213-v2.json` (results SHA-256 `6bb84c42…`), code 6576759, settings given (`analysis.json`), windows 14 d. S1 run twice: identical content (`b5bff660…`). S1's statistics, export and labels are identical to the first version (code 0ff1e5d): the new evidence rules exclude nothing in this backup.
* **Baselines apart:** S0c (stored code 88c9f24) = stored statistics (rounding only); S0 = current code (drift on every row, documented in 7B); S0r = rollups rebuilt (2,556 rows differ from S0, never attributed to the correction). Flag-off equivalence: against the previous main commit (§7), not against S0c.
* **10A baseline** recomputed against this report: compatible on every check (`v2/baseline-10a/`, dataset `dc4ff07a…`).

| | S1 vs S0r |
|---|---|
| rows re-opened / items | 29,751 / 1,124 |
| statistics rows changed | 46,914 (direct 2,246; market-wide 44,668) |
| exported fields changed / above threshold | 3,342 / **343** (326 direct, 17 indirect) |
| decision-field flips | 59 (45 under 5 % statistics change) |
| commodity / gear above threshold | 327 / 16 |
| liquidity q4 / q3 / q2 / q1 above threshold | 332 / 4 / 5 / 2 |
| relative change, median / P95: sold units, demand 24 h P50, P50, recommended price | 0.4 % / 2.8 %; 1.2 % / 9.8 %; 0.9 % / 8.1 %; 3.6 % / 40 % |
| sell probability 8 h / 24 h, absolute, median (max) | 0.0011 (0.054) / 0.0007 (0.108) |

## 11. Prevention vs historical repair

| | Prevention | Historical repair |
|---|---|---|
| purchases while listed again | counted in the hour of the picture that saw them | number known, hour imputed (new end) |
| real end | observed (ordinary comparison, its picture's gap) | the first picture after the last sighting |
| cancellation signal at the real end | checked in real time | left unchecked (NULL) |
| sale chance of an unknown end (`p_sold`) | from the exact expiry clock when on | NULL (uniform weight) |
| other auctions' cancellation references | the re-opened auction is never a "new" re-post reference | stay as stored (§9 Q7) |
| information no longer available | — | re-sighting identity, first re-sighting time, per-picture quantities |
| rollback | setting off + verified backup | exact restore while unchanged |

## 12. Review of PR 110: answer per finding

| Finding | Verdict | Code evidence | Correction | Tests | Residual |
|---|---|---|---|---|---|
| **P0-54** rollback after later ingestion | **Confirmed**: restore reversed recorded deltas over later partial purchases and ends (reproduction: 5 sold, re-opened, 2 bought, 3 at the end → restore gave 10) | old `lifecycle.restore` | restore per repair run, exact or refused before any change; prevention never restored; pruned / changed rows, later repairs, negative hourly rows refused; one transaction | `test_the_reviewers_case_never_leaves_ten_units_sold`, `…prevention_record_is_never_restored`, `…after_a_later_ending…`, `…after_unrelated_ingestion_is_exact`, `…several_repairs…`, `…flag_off_and_refuses_a_pruned_row`, `…interrupted_half_way…`, `…dry_restore…` | exact rollback only before the next download; afterwards the verified backup (loses later pictures) |
| **P0-55** restore invisible to the rollup watermark | **Confirmed** (`restored_at` update on an old id) | old `changed_days` | a `restored` record with a new id; retention days kept (`_complete_from`); crash before the watermark only redoes the days | `test_repair_then_restore_keeps_the_rollups_equal_to_a_full_rebuild`, `…after_an_earlier_statistics_run`, `…crash_before_the_watermark…`, `…lost_auctions_to_retention…`; real: incremental = full rebuild after repair and restore | retention detection is a rule (oldest end > first picture + 48 h); a kept day stays inconsistent until it leaves the window |
| **P0-56** historical quantity and hour | **Confirmed** for non-sold first ends (last quantity used as if exact) and for the imputed hour; not triggered in this backup (all first ends sold) | old `counted_at_end` | `first_end` classes exact / estimated / unrecoverable; unrecoverable and short hourly rows skipped and recorded; `NegativeHourly`; gross and net reported | `test_first_end_separates…`, `…unknown_end_followed_by_purchases…`, `…never_bought_from_is_exact`, `…missing_or_short_hourly_row…`, `test_sales_delta_refuses_a_negative_row`, `…fails_half_way_changes_nothing` | the hour of 78,428 units is imputed (sensitivity §9 Q2) |
| **P0-57** identity conflicts | **Confirmed**: the report's evidential claim was wrong; variant not compared; conflicts collapsed into one record; repair ignored conflicts | old `reopen`, report §2 | report corrected; variant in identity; episodes; no re-opening after a conflict; conflicts removed from the lifecycle, kept in the conflict log; repair skips them | `…another_identity_is_never_merged`, `…gap_starts_a_new_conflict_episode`, `…another_variant…`, `…compatible_observation_after_a_conflict…`, `…repair_never_touches_a_known_identity_conflict` | historical id re-use cannot be ruled out (§9 Q6) |
| **P1-58** equivalence was determinism | **Confirmed** | old `test_the_flag_off_changes_nothing_byte_for_byte` | golden digests of fd7a9a2 on frozen inputs (`tests/flag_off_scenario.py`, `docs/audit/evidence/pr10b_flag_off_golden.py`); real backup fd7a9a2 vs this code; flag-on story: incremental = full rebuild | `test_flag_off_equivalence.py` (3) | the golden must be regenerated if a later PR intentionally changes ingestion |

**Suite after the first review:** 890 tests (was 862), ruff and mypy clean. **Not in scope:** activation, pricing, recalibration, trading, corrections 10C–10H.

## 13. Final review of PR 110: the three localized corrections

The final review approved the architecture and asked for three corrections before merge. Deterministic lifecycle correction does **not** show a predictive or economic improvement; nothing here claims one.

| Finding | Verdict | Correction | Tests | Residual |
|---|---|---|---|---|
| **P0-54b** backup identity and maintenance boundary | **Confirmed**: the backup was accepted on the newest picture time alone; the parts and their integrity were not checked at use; restore relied on unchanged rows only, so a later download that changed other auctions left a restore that was claimed exact but not established | `lifecycle.backup_matches`: VERIFIED record, every part the database has (main, stats, addon) present and passing `PRAGMA quick_check` now, and the same evidence (picture universe: id, house, time, content hash; whole candidate rows; first-end hourly rows; audit records). The command runs it inside the repair's write transaction and refuses atomically (exit 2, nothing written). `repair` records the maintenance boundary (all pictures + hourly totals) in `meta`; `restore` refuses when it moved. Conservative by design: any later download refuses the restore. No event-sourced rollback | `test_backup_identity_is_the_evidence_not_the_newest_picture` (same MAX(taken_at), other universe; same universe, other rows; other hourly rows), `test_a_backup_with_a_missing_or_broken_part_is_refused`, `test_restore_after_unrelated_ingestion_is_refused`, `test_an_immediate_restore_after_a_rollup_rebuild_is_allowed`, `test_restore_after_a_later_ending_is_refused`, CLI test with a full backup | a restore after a cancellation re-check of every auction ("Unify by faction") is refused if it touched a repaired row |
| **P0-55b** retention completeness | **Confirmed**: completeness was inferred by a rule (oldest end vs first picture + 48 h) and could take a pruned database for complete | `prune_auctions` records the actual deletion boundary per house when it deletes rows (`meta auctions_pruned_before:<region>:<house>`); migration 26 marks whether the boundary is known from the start (`auctions_prune_tracked`: 1 for a database without auctions, 0 for an older one). `kpis.day_status`: complete / incomplete / unknown; only complete days are re-added; kept days with their status in `meta.reopen_days_kept`; `check` reports them | `test_a_partly_pruned_day_keeps_its_stored_sums`, `test_a_prune_that_deletes_nothing_moves_no_boundary`, `test_an_old_database_without_a_watermark_is_unknown_not_complete` (incl. empty surviving history and a later prune), `test_a_new_database_tracks_retention_from_the_start` | on an old database the day of the oldest surviving end and earlier days stay unknown. In the real backup no reappeared first or new end falls on such a day (oldest end day per house: 0 of 29,751 rows), so the real figures of §5 are unchanged |
| **P0-59** new violations after activation | **Confirmed**: `invariants(since)` used the first sighting, so an auction first seen before activation and reappearing after it was missed, and a growing pre-existing excess was invisible; negative hourly rows were not split | table `lifecycle_baseline` (additive, migration 26) and `record_baseline` / `compare_baseline`: per kind pre-existing, worsened, new, resolved (`ended_then_seen_again`, `sold_more_than_listed`, `open_with_outcome`, `negative_hourly_sales`), plus skips / unrecoverable cases, identity-conflict episodes and preventions since the baseline. No baseline = not measurable; a skipped re-sighting of a pre-existing violation is "worsened", never a pass | `test_no_baseline_is_not_measurable`, `test_the_baseline_splits_pre_existing_worsened_new_and_resolved`, `test_an_auction_ended_before_activation_and_seen_again_after_is_new` (flag off: new; flag on: prevented), `test_a_skipped_case_after_the_baseline_is_reported` | thresholds for the guardrails stay pending the activation review |

**Findings preserved (this backup only):** 28,818 exact repairs, valid only under the stated identity assumptions (§2, §9 Q6); 933 repairs with time imputation; 78,428 units whose sale hour cannot be recovered; 337 of the 343 rows above threshold are above it in S1u too (two attributions, not every possible distribution); 8,285 auctions whose cancellation references point at reappeared auctions (not necessarily wrong); the concentration persists after normalization; the snapshot-gap hypothesis is not supported.

**Suite after the final review:** 899 tests, ruff and mypy clean. **Not in scope:** activation, historical repair in production, pricing, recalibration, trading, corrections 10C–10H.
