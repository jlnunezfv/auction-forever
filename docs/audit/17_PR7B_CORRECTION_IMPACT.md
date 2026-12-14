# 17 — PR 7B Correction Impact Engine: A2-01 on the item statistics

**Status:** Phase 0, offline, read-only for production. PR open and **not merged** until the user's independent review and explicit approval.
**Tool:** `downloader/auction_forever/correctionimpact.py`. Methodology section 30.
**Review:** the user's independent review of 14-12 (P0-30 to P1-34, section 9) is answered in this version; per-finding answers in `/mnt/project-files/phase0/PR106_review_response.md`.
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
- **The backup is only copied.** It never opens the app's files or Data.lua. The tool refuses:
  - a backup with a `-wal` file;
  - a work folder that is the backup folder, lies inside it, or holds it (review P0-32);
  - a work folder that holds files and was not made by the tool (no `.correctionimpact` marker);
  - a second run in the same work folder while one is running (`.lock`, created exclusively with the pid and host). Review P0-32b: a lock already there is **always refused**, even when its process seems gone, because taking it over could race with another run; the message says whether the process still runs, and recovery is explicit: check that no run is active, then delete the lock file;
  - a report that is not a `.json` file, or is written into the backup folder or the work folder.
- **Copies.** Each scenario's copy is a new folder made by the tool inside the work folder (`copy-<name>-<random>`), deleted afterwards. Each file is hashed while it is copied and must match the input manifest. Each copy folder holds a `.correctionimpact-copy` marker written when it is made. While the lock is held, only demonstrably tool-owned leftovers are removed: marked `copy-*` folders and `<scenario>.json.part` files. Anything else (an unmarked `copy-*` folder, another `.part` file) is left alone.
- **Resumable, never mixed (review P0-30).**
  - A work folder records its inputs in `inputs.json`: the **SHA-256 of every byte of the three backup files** (with name and size), stamp, region, the stored run's time, the recorded settings hash and the hash of the **effective settings** (every parameter, defaults included), the engine window and the label window, backup identity, the **code fingerprint** (review P0-30b: the SHA-256 of every file of the whole `auction_forever` package, all modules, migrations, `gui/` and auxiliary files, by relative path, compiled caches excluded; the same fingerprint for the `--stored-code` tree), **environment** (Python, platform, SQLite), migration and stored code.
  - A later call with any other input is refused: a changed auction, rollup or stored statistic changes the fingerprint even when the stamp and `source_identity` do not.
  - Each scenario file holds its inputs and a canonical **content hash** (`content_sha256`, all fields except the elapsed time), written atomically. It is checked before the scenario is reused or compared: a scenario whose results were edited is refused.
  - The report header gives both the canonical hash and the hash of the file's bytes. Two identical runs have the same canonical hash; their files differ by the elapsed time.
  - The report also re-checks the backup's fingerprint after it is built.
- **Temporal preflight (review P0-31).** Refused when the backup holds any row after the stored statistics' `computed_at` in: snapshots, auctions (first seen, last seen, end), mails (received, imported), your posts, in-game scans, or the daily rollups; and when the stored statistics have more than one `computed_at` (mixed vintages across scopes). The tool never filters later data out, because it cannot show that every reader of every table would have.
- **Settings and clock.**
  - Settings come from the stored run (`kpi_snapshot_runs`, migration 22+). For an older backup they come from `--settings`, a file of the `analysis` values of the backup's `settings-<stamp>.json` (no other key, no secret).
  - Those settings are in effect (`tuning.trial`) for the **correction, the rollup rebuild, the recompute and the export alike** (review P0-31). Before, only the recompute had them, so a non-default `expiry_clock` or `exact_clock` would have been ignored by the correction and the rebuild. On the real backup this changed nothing: its three non-default values (`calibration_cases`, `craft_min_margin`, `undercut`) are not read by either. `time.time()` is frozen at the stored run's `computed_at` during the recompute.
  - The label-mix window defaults to the engine's window in effect (`window_days`); both are recorded and reported.
  - S0c reports the effective settings of the stored code; the report lists the keys that differ between the two code versions.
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
- Code: the real run used commit `a7f8d5a`, whose code fingerprint covered 14 statistics modules. The final code (P0-30b, P0-32b) changes only the fingerprint (now the whole package) and lock handling, not any computation, so the results below stand; a new run would differ only in the code fingerprint in the inputs.
- Stored code: commit `88c9f24` (main when the stored statistics were computed).
- Preflight passed: no snapshot, auction, mail, post, scan or rollup day after `computed_at`; one vintage (both scopes, `all` and `pve_horde`, at 1797161539).
- Input manifest: history 2,984,038,400 bytes `7faedfc7…`, stats 508,514,304 bytes `75f0f86c…`, addon 2,170,290,176 bytes `dad06182…` (full SHA-256 in the report header).
- Effective settings: the stored code (`88c9f24`) and this code differ only in three keys this code adds (`kpi_snapshot`, `kpi_snapshot_days`, `kpi_snapshot_min_demand`, the daily KPI snapshot of PR 5); no shared key has a different value.
- Engine window and label window: 14 days.

**Where it ran.** On a copy in this PR's work machine, because the device shell's 180 s limit cannot hold one scenario.
- The backup files were compressed on the device and copied across.
- Their SHA-256 values matched the originals.
- Report (after the review): `/mnt/project-files/phase0/pr7b/correction-impact-real-20261213-v3.json`; results hash and scenario hashes in §3.6. The headline numbers are the same as in the first report (`…-20261213.json`).

### 3.1 Baseline (criterion 2)

| Check | Result |
|---|---|
| **S0c vs stored** (same code, same inputs) | 6,626 of 109,334 rows differ, **all** within floating-point rounding (largest relative difference 1.3 × 10⁻¹³); **0** entries of the exported projection differ (per-item Data.lua fields, §3.3). Cause: another platform's maths library (the app runs on Windows, the recompute on Linux, Python 3.13). The difference is not hidden: those rows are counted apart, and they are not "identical" |
| S0c run twice on one copy | identical (the engine is a fixed point on its own state tables) |
| **S0 (today's code) vs stored** | every row differs; 54,243 exported entries change, 24,535 of them "relevant". This is the **code drift** since 13-12 12:32 (PRs 97–104, including the migration to schema 23 and PR 4's changes to chances and gear). It is not a correction effect, and it is the reason S0c exists. The corrections below are measured with today's code, against `S0r` |
| **S0r vs S0** (rollups rebuilt) | 2,556 rows change (17 relevant). 1,456 rows belong to the 1,124 items with reappearing auctions: their units and last sighting keep changing after the end was added up, which the incremental sums never see. Of the other 1,100 rows, 441 are rounding only (sums added in a different order), 647 differ only in `velocity_smoothed` (the item-class prior of the Gamma-Poisson smoothing, which pools the class's items, including those with reappearing auctions), 7 differ by 1 copper in a percentile, and **1 item (10213 of the Elder, 2 rows; elasticity −0.606 → −0.667) is now explained** (§3.7): a one-ulp difference in a float sum flips a rounding tie onto a bucket edge |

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
| Statistics only (exported projection unchanged) | 43,573 | 44,774 | = S1 |
| Exported fields changed below the analytical thresholds | 3,134 | 1,422 | = S1 |
| **Exported fields changed above the analytical thresholds** (price ≥ 1 %, chance ≥ 5 pts, or a when / duration / reason field) | **207** | **27** | = S1 |
| Actual policy decisions changed | not measured | not measured | not measured |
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

**Four layers (review P1-33).**
- *Statistics changed:* 46,914 rows (S1). Most (93 %) change only figures that the addon does not receive.
- *Exported fields changed:* 3,341 entries (S1).
- *Exported fields changed above the analytical thresholds:* 207 (S1). These thresholds are a reporting convention of this report, not a decision rule.
- *Actual policy decisions changed:* **not measured**. The exported fields are inputs to the addon's decision, which also reads the live auction house (its Lua pricing logic, not reimplemented here). A changed decision needs that decision replayed with evidence (PR 7A replay, Decision Journal).
- *What "export" means:* the per-item projection `broker_export.FIELDS` of the market rows computed from `item_kpis`, never the whole historical Data.lua file (its top-level tables, timing, gear, wall and provenance fields, and the file the addon actually loaded, are not compared). The same holds for "0 exported entries differ" in §3.1.

### 3.4 Validation (criterion 4)

**Evidence (review P1-34).** Mails are grouped per auction (house, auction id); before, a second mail of the same auction silently overwrote the first. Only the clean subset is scored: one mail, one auction of one house, a whole result. Excluded, by reason: ambiguous house, conflicting houses, no API auction, conflicting results, duplicated results, partial sale.

On this backup: **54 mailed auctions, 54 clean, 0 excluded** (no overwrite happened here). But all 54 are **sales**: of 459 mails, the 189 expiry mails and 216 of the 270 sale mails carry no auction id, so they cannot be matched. The truth set therefore holds no expired or cancelled auction, and **a false sale (the error A2-01 makes) cannot be observed at all** (`can_see_false_sales: false`).

**Separation.**
- *Training:* the API labels, which the corrections change.
- *Calibration:* the engine's own step in every recompute, run unchanged with the stored settings. Your mails enter it through `kpi_own_offsets` and `kpi_recal`. This tool re-fits no method or parameter.
- *Evaluation:* the label of each mailed auction against its mail. The labelling rule never reads mails, so this is out of sample.

**Label score.** The same in every scenario:
- 48 decided: 37 sold correctly, 11 sold but labelled not sold, 0 false sales;
- 6 unknown;
- accuracy 0.77.

**No mailed auction is touched by either correction** (label changes 0 / 0 / 0; `independent_validation: false`). The L1 evidence can neither confirm nor refute A2-01's corrections, and on this backup it is structurally unable to: it contains sales only. This is declared, not interpreted. The 11 sales labelled "not sold" (9 as cancelled by a relist or undercut signal, 2 expired) are a different error (missed sales), outside A2-01.

**Probabilities (Brier, ECE): not scored.**
- The recomputed statistics hold everything up to the backup, so scoring the chances shown at past decisions with them would use later information.
- The chances actually shown are the stored daily pictures (`kpi_snapshots`, from 13-12 only), and no correction changes them retroactively.
- Scoring a correction's chances needs a point-in-time recompute per decision day. That is not built here.

### 3.5 Reproducibility (criterion 5)

- **Fingerprints.**
  - Inputs: full SHA-256 of the three backup files, backup identity, recorded and effective settings hashes, both windows, whole-package code fingerprint, environment, migration, stored code commit and package fingerprint.
  - Each scenario's canonical content hash (checked on reuse and in the report) and its file hash; the results' SHA-256.
- **Resume.** A work folder bound to other inputs, a changed backup row, a scenario from other inputs, an edited scenario and a missing scenario are all refused (tests).
- **Two equivalent runs.**
  - Fixture: the same bytes.
  - Real data: S1 computed again in a second work folder gives the same hash (§3.6).

### 3.6 Determinism on real data

S1 was run a second time from scratch, in another work folder, with the final code: the canonical content hash is the same both times (§3.6 hashes below). The same check on the first post-review run gave `9eb66ea4…` twice.

| Item | SHA-256 (first 8) |
|---|---|
| results | `521462d9` |
| S0c / S0 / S0r | `99d0d3a2` / `88020e55` / `c6e15dc8` |
| S1 (both runs) / S2 / S3 | `a4c6cfca` / `e309e2d9` / `a55be9bc` |
| backup files history / stats / addon | `7faedfc7` / `75f0f86c` / `dad06182` |

### 3.7 Item 10213 "of the Elder" (targeted diagnostic)

The only rebuild difference left unexplained in the first report. Script and output: `/mnt/project-files/phase0/pr7b/elder.py`, `elder.json` (a copy of the backup, its stored rollups against a rebuild).

- Of the item's 1,235 stored daily cells, **one** differs after the rebuild, and only in `sold_value`: 13858.8 stored, 13858.800000000001 rebuilt (the same auctions added in another order). `kpi_hours`, `kpi_to_sell` and `kpi_listed` are identical.
- The engine turns that cell into an average sale price, `round(sold_value / 0.8 units)`: 17323.499999999996 → **17323** stored, 17323.5 → **17324** rebuilt (Python rounds a tie to even).
- The item's P50 is exactly **17324**. The price-response curve puts a sale in the bucket of r = price / P50: 0.99994 falls in [0.95, 1.00), 1.0 in [1.00, 1.05).
- Elasticity reads the buckets [1.00, 1.05) and [1.10, 1.20), so moving 0.8 units across the r = 1.0 edge changes it from −0.606 to −0.667.

**Verdict: explained.** It is not a data change and not an A2-01 effect: a one-ulp floating-point difference meets a rounding tie exactly on a bucket edge. It is quantified (2 rows, 1 field, not exported), preserved in the report as a rebuild difference, and not corrected (no model change in this PR). It shows that the engine has **discontinuities** where an infinitesimal input change moves a statistic by about 10 %.

### 3.8 Where the impact is, and why (review section 9)

All numbers are S1 vs S0r unless said otherwise; the report's `results.analysis` holds the same for S2 and S3. Liquidity is measured in the baseline S0r: *zero sale* (no auction with a sale in the window), *low frequency* (1–4), then quartiles of units sold among the rest (q4 above 40.7 units in 14 days).

**Market rows vs region rows.** The 54,667 region-level rows (scope `all`) are never exported. They change only for the 1,122 directly touched items (statistics only). All 3,341 export changes and all 207 above threshold are market rows.

**By cohort (market rows).**

| Cohort | Rows | Changed | Export changed | Above threshold | Share above |
|---|---|---|---|---|---|
| zero sale | 231 | 1 | 0 | 0 | 0 % |
| low frequency | 3,677 | 36 | 20 | 0 | 0 % |
| q1 | 12,690 | 7,686 | 503 | 2 | 0.02 % |
| q2 | 12,689 | 12,689 | 648 | 5 | 0.04 % |
| q3 | 12,690 | 12,690 | 529 | 4 | 0.03 % |
| q4 | 12,690 | 12,690 | 1,641 | 196 | 1.5 % |
| directly touched | 1,124 | 1,124 | 1,105 | 190 | 16.9 % |
| not touched | 53,543 | 44,668 | 2,236 | 17 | 0.03 % |
| gear (weapon / armour class or suffix) | 48,743 | 40,187 | 2,190 | 16 | 0.03 % |
| not gear | 5,924 | 5,605 | 1,151 | 191 | 3.2 % |

- **Every directly touched item is in q4, and all but one is not gear** (trade goods, consumables: item class 0 for 110 and 7 for 57 of the 207 above threshold). Reappearing auctions exist only in very liquid commodities on this backup: the least liquid touched item sold 87 units in the window, the median one 19,871.
- **Within the touched items** (ad hoc, `direct_liq.py` / `direct_liq.json`): the share above threshold is flat across liquidity quartiles (15 %, 17 %, 21 %, 15 %), but grows with the item's **phantom share** (re-opened auctions / ended auctions in the window): 5.7 %, 12.8 %, 18.9 %, 30.2 % by quartile, and the median statistics change from 0.03 % to 1.0 %.
- **Concentration.** One market only (`pve_horde`), so concentration by market cannot be tested. The 207 rows are 207 different items (no item dominates); 193 are base items and 14 suffix variants.

**Global path.** 43,068 of the 46,914 changed rows (92 %) changed with no change in their own inputs (labels, demand, percentiles): only through market-wide figures, mostly `own_offset` (median relative change 0.03 %). Of these, 2,051 changed an exported field and **16** crossed a threshold.

**Near thresholds.** Of the 207 rows above threshold, 37 flipped a decision field (when, duration or reason) and 170 moved a price or chance (median export change 6.9 %). **29 of the 37 flips** happened with a median statistics change below 5 %; several with 0.014 % (e.g. 14254 of Intellect, 15255 of the Eagle, 3836: only the global calibration moved, and the recommended duration flipped). In S2 all 7 flips had a median change below 5 % (median 0.009 %).

### 3.9 Hypotheses (review section 9)

| Hypothesis | Verdict on this backup | Evidence |
|---|---|---|
| Phantom sales distort low-liquidity items more | **Not supported; cannot be tested as stated** | No low-liquidity or zero-sale item has a reappearing auction (all 1,124 touched items are in q4). Within the touched items, impact does not vary with liquidity; it grows with the phantom share. Alternative explanation: reappearance is a property of high-churn commodity listings, not of thin markets |
| Global effects are small but important for specific items | **Supported** | 44,668 market-wide rows, median change 0.03 %; 17 of them (S1) and 9 (S2) cross a threshold, all through decision fields sitting at a boundary |
| Items near decision thresholds are sensitive | **Supported** | 29 / 37 decision flips (S1) and 7 / 7 (S2) with a median statistics change < 5 %, many < 0.02 %; item 10213 shows the same at the level of a single bucket edge (§3.7) |
| Global calibration changes explain many affected items without changing policy | **Supported for statistics and exported fields; policy not measured** | 92 % of changed rows change only through market-wide figures; 95 % of those leave the export unchanged and 99.96 % stay below threshold. Whether a decision changes is not measured (P1-33) |
| Impact concentrated by family, market, variant or liquidity | **Partially supported** | Concentrated in non-gear commodities (191 / 207), in the q4 liquidity cohort (196 / 207) and in base items (193 / 207); by market: not testable (one market); not concentrated in a few items (207 distinct) |
| cap_units is redundant after reappear | **Supported on this backup only** | S3 = S1 on every row; every auction that sold more than it listed had reappeared (0 capped after re-opening). Mechanism: `sold_quantity` grows when a re-sighted auction is counted again. Not generalisable without other backups |

## 4. Reading

**What we discovered.**
- A2-01 is real and larger on this backup than measured in 02: 29,751 ended auctions were seen again; 933 auctions sold more units than they listed (78,428 phantom units).
- Its effect on what the addon is told is **small and specific**: 207 of 54,667 market rows cross the analytical thresholds; 190 of them are items whose own auctions reappeared.
- The impact follows the **phantom share** of an item, not its liquidity, and it lives in very liquid non-gear commodities.
- Most of the 46,914 changed rows change only through one market-wide figure (`own_offset`), by hundredths of a percent.
- Decision fields can flip on near-zero input changes: the engine has thresholds and edges where tiny differences matter (§3.7, §3.8).

**Unexpected findings.**
- The L1 truth holds **sales only**: no expiry or cancellation mail carries an auction id, so the evidence is blind to false sales, the very error A2-01 makes.
- The only unexplained rebuild difference was a floating-point tie on a bucket edge, not data.
- Reappearance never touches a thin market here; the premise of the first hypothesis did not hold.

**Open questions.**
- Does the same picture hold on other backups and days (phantom share, q4 concentration, cap_units redundancy)?
- How many of the 37 decision-field flips would change an actual posting decision with the live auction house? (Needs the PR 7A replay or the Decision Journal.)
- Can expiry mails be tied to auction ids (PR 9 reconciliation), so that L1 can see false sales?
- Should the engine's bucket edges and rounding be made robust to one-ulp differences? (A correctness question for a later PR, not changed here.)

**Implications for future work.**
- A2-01 should be judged per item by its phantom share, on very liquid commodities; a market-wide average hides it.
- Any decision-level claim needs the replay with evidence; the thresholds here are only a reporting convention.
- Validation of A2-01 needs non-sale truth (expiry and cancellation mails matched to auction ids); until then, it has no independent validation.
- Near-threshold sensitivity argues for reporting decision flips with the size of the input change, as done here, before any economic experiment (PR 10).
- **No economic claim.** Whether corrected statistics earn more is unknown.
- **Production unchanged.** No correction is active anywhere; the app's statistics, Data.lua and databases are untouched.
- **Code drift.** Today's code already gives different statistics from those the app published on 13-12 (S0 vs stored: every row; 54,243 exported entries change, 24,535 above threshold). That follows from the Phase 0 PRs, not from A2-01; S0c is the acceptance baseline.

## 5. Tests

`tests/test_correctionimpact.py` (28 tests). Before the review:
- S0 equals the stored statistics; the rollup rebuild alone changes nothing on the fixture;
- each correction in its own copy, with its counts; measures, classes and attribution;
- the label scored on a mail; analytical thresholds;
- two runs give the same canonical hashes; resume without mixing; guards;
- a stored difference is reported, not hidden; rounding counted apart; S0c in its own process.

Added for the review:
- P0-30: a changed auction, rollup or stored statistic after S0 refuses the next scenario and the report; an edited scenario file is refused, and one that differs only in its elapsed time is accepted; the inputs hold the full file hashes, environment and effective settings;
- P0-31: a snapshot after the stored run is refused; mixed vintages are refused; with `expiry_clock` and `exact_clock` off and a 10-day window, the correction, the rebuild and the recompute all run with those values, and the values in use come back afterwards;
- P0-32: work folder = backup folder or holding it is refused; a foreign non-empty folder is refused and left untouched; a live, stale or unreadable lock refuses the run (P0-32b) and the run goes on only after the lock is deleted by hand; then only the marked copy folder and the scenario `.part` file are removed, while an unmarked `copy-*` folder and another `.part` file are kept;
- P0-30b: the package fingerprint includes `markets.py` and `gui/` and ignores compiled caches; changing `markets.py` (not in the old list) after S0 refuses the next scenario; the stored-code tree is fingerprinted the same way;
- P1-33: the four classes and layers, policy decisions `None`, the projection note;
- P1-34: clean, conflicting, duplicate, partial, ambiguous-house, conflicting-house and no-API-auction mails; no clean evidence means no independent validation;
- section 9: cohorts cover every row; liquidity cohorts.

## 6. Limits

- One backup, one stored run, one market. The impact on other days and markets is not measured.
- The re-opened label is the app's own time-left rule, without relist or undercut checks or the exact sale clock.
- Corrections are measured with today's code; the stored statistics were made by `88c9f24`.
- L1 evidence holds sales only and does not overlap the corrected auctions: no independent validation.
- No probability score (§3.4). No decision-level measure (§3.3).
- The liquidity cohorts use the baseline's own figures, which include the phantom sales; on this backup that cannot move a touched item out of q4 (largest change of units sold 28 %).
- Data after the stored run is refused, never filtered: a backup taken long after its statistics cannot be used.

## 7. Still open (not affected by this PR)

- In-game: B-05; a Blizzard-tab purchase while a purchase is pending; PR 99 diagnostics; J-06, J-09 (deferred), J-10; full backup restore.
- Decision Journal operational acceptance until 20-12-2026 18:38.
- Corrections 2–6 after PR 8 / PR 9.
