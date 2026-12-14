# 17 — PR 7B Correction Impact Engine: A2-01 on the item statistics

**Status:** Phase 0, offline, read-only for production. PR open and **not merged** until the user's independent review and explicit approval.
**Tool:** `downloader/auction_forever/correctionimpact.py`. Methodology section 30.
**Scope (roadmap 10 §PR 7B):** recompute the item statistics in independent copies of one backup, for S0 and each A2-01 correction (`reappear`, `cap_units`, both), and compare them item by item. Nothing here activates a correction, recalibrates a model or optimises a strategy. Corrections 2–6 are not included.

## 1. How to run it

```
cd downloader
A='<backups> 20261213-130333 --work <work> [--settings analysis.json] [--stored-code <downloader folder of the stored run's commit>]'
python -m auction_forever.correctionimpact $A --scenario S0c      # only with --stored-code
python -m auction_forever.correctionimpact $A --scenario S0       # then S0r, S1, S2, S3
python -m auction_forever.correctionimpact $A --out report.json
```

- **One scenario per call.** Each call makes its own copy of the backup's three files, runs the scenario and deletes the copy. A real scenario takes 2–8 minutes on 5.6 GB.
- **The backup is only copied.** The tool refuses:
  - a backup with a `-wal` file;
  - a work folder inside the backup folder;
  - a report written into the backup folder or over a `.db` or `.lua` file.

  It never opens the app's files or Data.lua.
- **Resumable, never mixed.**
  - A work folder records its inputs in `inputs.json`: stamp, region, window, the stored run's time, settings hash, backup identity, code hash, migration and stored code.
  - A later call with any other input is refused.
  - A scenario already computed with the same inputs is kept.
  - Each scenario file holds its inputs and is written atomically.
  - The report refuses a missing scenario or one computed from other inputs.
- **Settings and clock.**
  - Settings come from the stored run (`kpi_snapshot_runs`, migration 22+). For an older backup they come from `--settings`, a file of the `analysis` values of the backup's `settings-<stamp>.json` (no other key, no secret).
  - Every recompute runs with those settings (`tuning.trial`) and with `time.time()` frozen at the stored run's `computed_at`.
- **Schema.**
  - An older backup is brought to the current schema in each copy, by the app's own migrations (`HistoryDB`). The migration is identical for every scenario and recorded as `migrated_from`.
  - `S0c` is the exception: it runs the stored run's own code on the unmigrated copy, in its own process.

## 2. Scenarios

| Run | Rollups | Correction | Role |
|---|---|---|---|
| `S0c` | as stored | none | **Baseline acceptance**: the code that made the stored statistics (`--stored-code`) |
| `S0` | as stored | none | This code on the same inputs. Against the stored statistics it measures the **code drift** |
| `S0r` | ended-auction sums added up again | none | Baseline of every correction: a correction needs the rebuild, so the rebuild's own effect is never blamed on it |
| `S1` | rebuilt | `reappear` | An auction seen again after its end (`last_seen >= ended_at`) is re-opened |
| `S2` | rebuilt | `cap_units` | `sold_quantity <= start_quantity` |
| `S3` | rebuilt | both | `reappear`, then `cap_units` |

**How `reappear` re-opens an auction.**
- Its first end is undone: the outcome, the units counted then, the cancel signal and the chance of a sale.
- It then ends at the first API picture of its house after its last sighting.
- It is labelled by the app's own rule (`history.guess_outcome`) on the time left last seen.
- Units sold = the partial purchases while listed (`start − quantity`), plus the quantity if the new label is sold.
- With no picture after its last sighting, it is still listed.

**Limits of the definition.**
- The re-opened end gets no relist or undercut check: the label is "sold" with no signal.
- It gets no exact sale clock (`p_sold`): the uniform weight is used.

## 3. Real data: backup 20261213-130333

**Inputs.**
- Schema 20, migrated to 23 in each copy.
- 109,334 statistics rows; stored run at `computed_at` 1797161539 (13-12-2026 12:32 local time).
- Settings: the three non-default `analysis` values of the backup's settings file; hash `d93591ecd1c9`.
- `source_identity` `b14eda7b…`.
- Code hash `81667430…`; stored code: commit `88c9f24` (main when the stored statistics were computed).
- No snapshot, auction, mail, post or scan after `computed_at`.

**Where it ran.** On a copy in this PR's work machine, because the device shell's 180 s limit cannot hold one scenario.
- The backup files were compressed on the device and copied across.
- Their SHA-256 values matched the originals.
- Results hash `2cc98741…`; scenario hashes in the report header. Report: `/mnt/project-files/phase0/pr7b/correction-impact-real-20261213.json`.

### 3.1 Baseline (criterion 2)

| Check | Result |
|---|---|
| **S0c vs stored** (same code, same inputs) | 6,626 of 109,334 rows differ, **all** within floating-point rounding (largest relative difference 1.3 × 10⁻¹³); **0** exported Data.lua entries differ. Cause: another platform's maths library (the app runs on Windows, the recompute on Linux, Python 3.13). The difference is not hidden: those rows are counted apart, and they are not "identical" |
| S0c run twice on one copy | identical (the engine is a fixed point on its own state tables) |
| **S0 (today's code) vs stored** | every row differs; 54,243 exported entries change, 24,535 of them "relevant". This is the **code drift** since 13-12 12:32 (PRs 97–104, including the migration to schema 23 and PR 4's changes to chances and gear). It is not a correction effect, and it is the reason S0c exists. The corrections below are measured with today's code, against `S0r` |
| **S0r vs S0** (rollups rebuilt) | 2,556 rows change (17 relevant). 1,456 rows belong to the 1,124 items with reappearing auctions: their units and last sighting keep changing after the end was added up, which the incremental sums never see. Of the other 1,100 rows, 441 are rounding only (sums added in a different order), 647 differ only in `velocity_smoothed` (the item-class prior of the Gamma-Poisson smoothing, which pools the class's items, including those with reappearing auctions), 7 differ by 1 copper in a percentile, and **1 item (10213 of the Elder, 2 rows; elasticity −0.606 → −0.667) is not explained** |

### 3.2 What the corrections touch

| Run | Rows changed in the copy | Items | Notes |
|---|---|---|---|
| S1 `reappear` | 29,751 auctions re-opened | 1,124 | New labels: expired 11,421, unknown 11,504, sold 4,817, still listed 2,009. "Still listed" means the auction is in the newest picture: S0 does not count them as listed now |
| S2 `cap_units` | 933 auctions | 518 | 78,428 units removed |
| S3 both | 29,751 re-opened, then 0 capped | 1,124 | every auction that sold more units than it listed had reappeared |

### 3.3 Impact against S0r (criterion 3)

| | S1 reappear | S2 cap_units | S3 both |
|---|---|---|---|
| Rows changed / 109,334 | 46,914 | 46,223 | 46,914 (identical to S1) |
| Statistics only (Data.lua entry unchanged) | 43,573 | 44,774 | = S1 |
| Recommendation changed below the thresholds | 3,134 | 1,422 | = S1 |
| **Recommendation changed, economically relevant** (price ≥ 1 %, chance ≥ 5 pts, or a decision) | **207** | **27** | = S1 |
| Unchanged | 62,420 | 63,111 | = S1 |
| Attribution | 2,246 rows of touched items; 44,668 market-wide | 1,036 direct; 45,187 market-wide | 46,911 = S1 alone; 3 equal to both; 0 interaction |

**Market-wide rows.** These are almost entirely `own_offset` (45,705 rows, relative change 0.03 %). It is the market-level correction learnt from your own results, and every item of the market shares it. Through it, tiny changes reach the expected values (`evh_*`, `net_*`, 43,195 rows, median 0.016 %) and the chances (35,661 rows, median 0.012 %).

**Per column, S1 vs S0r.** Relative change: median / P90 / P95 / maximum.

| Column | Rows | Median | P90 | P95 | Max |
|---|---|---|---|---|---|
| sold units (= velocity) | 2,198 | 0.36 % | 2.0 % | 2.8 % | 27.9 % |
| cancel share | 2,238 | 1.3 % | 5.7 % | 8.1 % | 73 % |
| 24 h demand P50 | 618 | 1.2 % | 7.2 % | 9.8 % | 39 % |
| P50 | 294 | 0.9 % | 5.2 % | 8.1 % | 36 % |
| floor price (P25) | 216 | 1.0 % | 4.8 % | 10 % | 29 % |
| max price | 282 | 2.3 % | 19 % | 34 % | 162 % |
| recommended price | 91 | 1.8 % | 23 % | 30 % | 53 % |
| chance to sell in 8 h (classic) | 2,198 | 0.24 % | 1.4 % | 2.2 % | 26 % |

**S2 is an order of magnitude smaller:**
- sold units: median 0.12 %, max 2.9 %;
- recommended price: 18 rows, median 1.2 %, max 37.5 %.

**Exported fields that changed (S1).**
- The most frequent: `vel` 1,098; `c8` 718; `c24` 698; `c2` 654; `d24` 586; `listed` 521; `gde` 413; `waitH` 255; `p75` 178; `p50` 147; `max` 141.
- `rec` changed in 103 entries; the decision `when` changed in 13.
- The 20 most affected items, with before and after values, are in the report (`corrections.<run>.top`). The largest: item 255720 max 50 → 131 c; item 5374 max 90 → 199 c; 279979 now "queue" instead of "days" with its 2/8/24 h prices removed.

**Statistics vs effective recommendations.**
- Most changed rows (93 %) change only figures that the addon does not receive, or does not act on.
- What the addon acts on changes in 3,341 entries (S1), of which **207** by the stated thresholds.

### 3.4 Validation (criterion 4)

**Evidence.** Your 54 auctions with a mail matched to an API auction id (sold, expired or cancelled), read up to the stored run's time.

**Separation.**
- *Training:* the API labels, which the corrections change.
- *Calibration:* the engine's own step in every recompute, run unchanged with the stored settings. Your mails enter it through `kpi_own_offsets` and `kpi_recal`. This tool re-fits no method or parameter.
- *Evaluation:* the label of each mailed auction against its mail. The labelling rule never reads mails, so this is out of sample.

**Label score.** The same in every scenario:
- 48 decided: 37 sold correctly, 11 sold but labelled not sold, 0 false sales;
- 6 unknown;
- accuracy 0.77.

**No mailed auction is touched by either correction** (label changes 0 / 0 / 0). The L1 evidence therefore can neither confirm nor refute A2-01's corrections. This is declared, not interpreted.

**Probabilities (Brier, ECE): not scored.**
- The recomputed statistics hold everything up to the backup, so scoring the chances shown at past decisions with them would use later information.
- The chances actually shown are the stored daily pictures (`kpi_snapshots`, from 13-12 only), and no correction changes them retroactively.
- Scoring a correction's chances needs a point-in-time recompute per decision day. That is not built here.

### 3.5 Reproducibility (criterion 5)

- **Fingerprints.**
  - Inputs: backup identity, settings hash, code hash, migration, stored code commit and hash.
  - Each scenario's SHA-256, and the results' SHA-256.
- **Resume.** A work folder bound to other inputs, a scenario from other inputs and a missing scenario are all refused (tests).
- **Two equivalent runs.**
  - Fixture: the same bytes.
  - Real data: S1 computed again in a second work folder gives the same hash (§3.6).

### 3.6 Determinism on real data

S1 was run a second time from scratch, in another work folder: scenario hash `c585b035…` both times, so the two runs are byte-identical.

## 4. Reading

- **Defect confirmed.** A2-01 is real and larger on this backup than measured in 02: 29,751 ended auctions were seen again, and 933 auctions sold more units than listed, worth 78,428 phantom units. Re-opening them changes the label mix of 1,121 items.
- **Recommendations: small and concentrated.**
  - 207 of 109,334 rows change what the addon is told in a way that counts.
  - The reappear correction explains all of S3; capping adds nothing once auctions are re-opened.
- **Statistics: diffuse but tiny.** Through your market-level own-results offset, nearly every item moves by a few hundredths of a percent.
- **No economic claim.** Whether the corrected recommendations earn more is unknown. That needs the replay on equivalent opportunities and a controlled experiment, one flag at a time (PR 10).
- **Production unchanged.** No correction is active anywhere. The app's statistics, Data.lua and databases are untouched.
- **Code drift.** Today's code already gives different statistics from those the app published on 13-12. That follows from the Phase 0 PRs, not from A2-01. A backup made by today's app would let S0 itself be the acceptance test, with no S0c.

## 5. Tests

`tests/test_correctionimpact.py` (12 tests):
- S0 equals the stored statistics (fixture);
- the rollup rebuild alone changes nothing on the fixture;
- each correction in its own copy, with its counts;
- measures, classes and attribution;
- the label scored on a mail (the phantom sale becomes expired, as the mail says);
- effective-change thresholds;
- two runs give the same bytes;
- resume without mixing (other window, tampered scenario, busy folder);
- guards;
- a stored difference is reported, not hidden;
- rounding is counted apart, never as equal;
- S0c with a code tree in its own process.

## 6. Limits

- One backup, one stored run. The impact on other days is not measured.
- The re-opened label is the app's own time-left rule, without relist or undercut checks or the exact sale clock.
- Corrections are measured with today's code; the stored statistics were made by `88c9f24`.
- One rebuild difference (item 10213 of the Elder) is not explained.
- L1 evidence does not overlap the corrected auctions.
- No probability score (§3.4).

## 7. Still open (not affected by this PR)

- In-game: B-05; a Blizzard-tab purchase while a purchase is pending; PR 99 diagnostics; J-06, J-09 (deferred), J-10; full backup restore.
- Decision Journal operational acceptance until 20-12-2026 18:38.
- Corrections 2–6 after PR 8 / PR 9.
