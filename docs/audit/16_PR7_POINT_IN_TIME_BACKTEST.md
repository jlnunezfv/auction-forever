# 16 — PR 7A Point-in-Time Backtesting: replay foundation

Scope: roadmap 10 §PR 7A and 04 §8.2. The priorities the user set on 14-12-2026, in order:

1. deterministic reproducibility;
2. no look-ahead bias or data leakage;
3. truncation invariance;
4. the context that was really available at each decision;
5. the reappearing-auctions correction behind a flag that is off by default;
6. policies compared on equivalent opportunities;
7. traceability of data, configuration, code and results;
8. observed, inferred and simulated results kept apart.

**Revised after the user's independent review of 14-12-2026** (P0-23, P0-24, P0-25, P1-26, P1-27, P1-28 and the traceability notes). §12 answers each finding. The sections below describe the code as it is now.

- **Built:**
  - `downloader/auction_forever/pitbacktest.py`, an offline command-line tool;
  - `downloader/tests/test_pitbacktest.py`, 28 tests;
  - the golden file `downloader/tests/data/pit_golden_results.json`.
- **No production change.** The tool only reads a backup or an extract of one. It adds no setting. It changes no price, rule, model or addon. It declares no policy better (04 §4.6).
- **PR 7A only** (roadmap 10). Not built here:
  - **PR 7B:** the isolated recomputation of the item statistics, and the A2-01 impact engine;
  - **corrections 2–6 of 04 §8.1:** come after PR 8 / PR 9.

## 1. How to run it

```
cd downloader
# a whole backup
python -m auction_forever.pitbacktest "<data>/backups" 20261213-130333 --now 1797161449 --days 14 --out report.json
# a backup too large to read within a time limit: build an extract first (resumable), then run on it
python -m auction_forever.pitbacktest "<data>/backups" 20261213-130333 --now 1797161449 --days 14 --extract-to "<data>/work/p7b"
python -m auction_forever.pitbacktest "<data>/work/p7b" pit --now 1797161449 --days 14 --out report.json
```

- The tool opens the three files of the backup immutable and read-only (`dataquality.open_backup`). It refuses a backup that still has a `-wal` file.
- `--out` is refused in the source folder and over any database file. `--extract-to` is refused in the source folder.
- **Extract integrity (P0-29).** An extract is resumed only from the same backup and window: its manifest holds the source, region, `now`, `days` and a `source_identity` hash (schema version, API pictures, your posts and mails, in-game scans, stored home house). A different value is refused (`refused: …`, exit code 2), and a folder that holds another database is never turned into an extract. A report on an extract is refused while items are still to copy, when its manifest is incomplete, when it was made for another region, `now` or `days`, or when its content no longer has its source's identity. Exit code 3 means "extract not finished yet: run again".
- The same inputs always give the same results and the same SHA-256 (§7).

## 2. Opportunities

An opportunity is one of your own posts (`my_posts`) made in `[now − days, now)` whose observed result is complete at `now`, meaning every unit came back by mail as sold or expired.

- Mails received after `now` are not read.
- Posts still listed are counted as `incomplete` and left out.
- Posts with a cancelled unit are counted as `cancelled` and left out (censored, A3-37).
- Every policy is priced on the same opportunities.
- **House.** Each opportunity gets the house it was posted in:
  - your house for that faction (in-game scans, `meta home_houses_<region>`); or
  - the only house of the market with API data.

  Never several houses together. Without a house, nothing is simulated and the API book is not used.

## 3. Policies

| Policy | Price | Source |
|---|---|---|
| `observed` | the price you posted | the post |
| `champion` | cheapest other auction − 1 copper | the Price Broker search on screen at the click (`lowest`, only when it had answered; written by the addon at that moment). Only in the approximate replay: the cheapest price of the newest API picture available, in your house |
| `app_rec` | the app's recommended price | the newest daily statistics picture with `available_at <= t` (`kpi_snapshots`, PR 5). `available_at` is when the app published it; the addon saw it later, after the price file was written and loaded |

None of these is tuned or optimised here.

## 4. Two replays: strict and approximate (P0-23)

**What the database knows.** It stores when an API picture was *taken* (`snapshots.taken_at`, the data time). It does not store when the app downloaded it:

- `api_requests` counts calls per minute with no house;
- `last_modified` is the API's own data time.

No download time is invented.

| | Strict | Approximate (`approx:<delay>`) |
|---|---|---|
| API picture available at t | **never** (its availability cannot be established) | when `taken_at + delay <= t`, for each delay in 0, 5, 15, 60 minutes (sensitivity) |
| Champion without the search on screen | no decision (`api_availability_unknown`) | cheapest price of that picture |
| Search on screen, statistics pictures | used (their time is recorded) | used |

**Snapshot membership.** In the approximate replay, the cheapest price is the picture's own per-item minimum (`item_snapshots`, or `variant_snapshots` by suffix). That is exactly the auctions in that picture, so an auction missing from an intermediate picture is not counted (membership `snapshot_aggregate`).

Only when the per-item rows of that picture were not kept is the book rebuilt from first and last sightings. This assumes continuous listing in between, and the decision is marked `reconstructed`. On the real backup, no decision needed it.

**Assumptions recorded per decision:**
- the source;
- the picture's time;
- the membership.

**Per replay mode:** counts by source (`decision_sources`). The report gives every mode separately. Results are never mixed across modes.

Decisions never read these columns, which are known only later:
- `ended_at`;
- `outcome`;
- `sold_quantity`;
- `quantity`;
- `cancel_signal` / `cancel_ref`;
- `p_sold`.

## 5. Outcomes, evidence and horizons

| Level | Meaning |
|---|---|
| `observed:confirmed` | the policy's price is **exactly** the posted price (P1-26: one copper is another action), and a mail carries the post's sure auction id |
| `observed:unique` | exact price; no other post of the character and item had an overlapping listing window, so the mails could only be this post's |
| `observed:heuristic` | exact price; the mails were tied by time, units and price among several candidate posts |
| `simulated` | another price, commodities only, in the post's house. The pricing-redesign rule: the whole stack sells when at least its units were bought at a higher unit price in `(t, t + listing time]` from auctions **not identified as yours**; otherwise nothing sells and the deposit is lost |
| `censored` | the listing window ends after `now` (P0-24): the result is not known yet, and it is never counted as unsold |
| `not_simulated` | gear, no listing time, or the house unknown |
| `no_decision` | the policy had no price |

**Matured horizons (P0-24).**
- A simulated outcome needs `t + listing time <= now`. Its sales ended in the window, and "ended" means a picture taken at or before the window end no longer had the auction.
- The cancel signals are set from that same picture.
- So nothing after `now` is read, and adding data after `now` changes no result. A test adds pictures, sales, a mail and a statistics picture after `now`, and the results stay identical.

**Attribution (P0-25).** Every sale of a window is one of:
- `own`: one of your sure auction ids, an auction your mail was matched to, or a seller of yours seen in game (`addon_sellers`);
- `external`: a seller seen in game who is not you;
- `unknown`: the API has no seller.

Own sales never count for the simulator. Units by attribution are reported (`sale_units`). Sales in other houses of the market are never read.

**Inferred.** The same rule applied to the posted price, validated against what was observed (§6).

**Three different times (P0-24b).**

| Concept | What it guarantees | Where |
|---|---|---|
| Decision-time integrity | a decision reads only what was available at the post (§4); no field learnt later (end, outcome, sold units, last seen, cancel signal, `p_sold`) is ever read by a decision | `header.integrity.decision_time`; tests §8 |
| Evaluation horizon | an outcome is scored only when its listing window ended at or before `now`; later windows are censored | `header.integrity.evaluation_horizon` |
| Evidence vintage | the labels used to **score** windows (`outcome`, `sold_quantity`, `last_seen`, `cancel_signal`) are the source's **final state**, not the values known at `now`. The database keeps no historical version of a label, so the replay does **not** claim an exact as-of-now reconstruction of outcomes | `header.integrity.evidence_vintage` (source and its newest picture); `results.evidence_vintage` |

- `results.evidence_vintage` counts the window sales whose `last_seen` is after `now` (an auction seen again or updated after `now`) and their units. These are **valid retrospective revisions** of the evaluation evidence: they may move a scored outcome. They are never **forbidden future information** for a decision: no decision reads them, and a test that revises an existing auction after `now` (seen again, fewer units sold) shows every decision unchanged in every mode.
- **Attribution is cut at `now` where a time exists**: your posts count from `posted_at < now`, your mails from `received_at <= now`, sellers seen in game from `seen_at <= now`. Two parts remain retrospective and are stated as such: how sure a post's auction id is (`id_match`), and which API auction a mail was matched to (both as the source holds them).
- No historical auction-versioning system is built here (out of scope).

## 6. Comparisons and simulator validation (P1-27)

- **Per policy and evidence level:** counts, net, units (observed split by tie method).
- **`equivalent`:** only the opportunities where every policy is observed or simulated.
- **`pairs`:** each policy against the champion, on the opportunities where both are. Each pair holds:
  - totals for each side, with how many of them are simulated;
  - `<policy>_minus_champion`: the mean paired difference, **policy minus champion**, in copper per opportunity, with an item-cluster bootstrap 95 % interval. This is sampling uncertainty only;
  - `simulator_uncertainty`: the simulated outcomes behind the pair and the simulator's own validation error, which is **not** in the interval.
- **`simulator_validation`:** on the opportunities the simulator can score at the posted price ("positive" = at least one unit sold):
  - confusion matrix;
  - accuracy, precision, recall and specificity;
  - majority-class baseline;
  - partial sales (the rule sells all or nothing);
  - sold-units mean absolute error, and net mean error and mean absolute error;
  - coverage, with the states that were not checked (censored, gear…).
- A fixed note: simulated outcomes are counterfactual estimates, and no policy is declared better from them.

## 7. Reproducibility and traceability

The report header holds:

| Field | Content |
|---|---|
| `report_version`, `region`, `now`, `days`, `since`, `modes`, `policies`, `corrections` | the inputs |
| `source`, `source_kind` | `full_backup`, or `extract` with its manifest: source backup, `source_identity`, region, now, days, houses, item count and scope (validated before any result, P0-29) |
| `integrity` | decision time, evaluation horizon and evidence vintage (§5) |
| `code` | commit; whether the working copy differs from it; SHA-256 of every module the replay runs (`pitbacktest`, `sellresults`, `ownresults`, `markets`, `sellmodel`, `kpisnapshot`, `homehouse`) |
| `settings` | every value the replay computes with: decrement, seed, bootstrap draws, delays, scenarios, cut rates, exact match, mail-pairing slack and tolerance, hash of the process settings |
| `backup_settings_sha256` | the `settings-<stamp>.json` saved with the backup |
| `database` | row count and SHA-256, table by table, of every row the replay can read (houses, snapshots, `item_snapshots` and `variant_snapshots` of the items, their auctions and sellers, `kpi_snapshots` and runs, posts, mails, stored home house, `addon_scans`); one `inputs_sha256` over all of them; pictures after `now` |

**Home house (P0-29).** The house a post is replayed in comes from `homehouse.detect` (the in-game scans, `addon_scans`) and the stored mapping (`meta home_houses_<region>`). Both are copied whole into an extract and both are in the fingerprint, so an extract resolves the same mapping as its backup (tested with a mapping that comes only from the scans). The mapping is reported in `results.home_houses` with its basis: it uses **all** scans of the source, also those after the decisions, so it is **retrospective**, not necessarily the mapping known at decision time.
| `production_unchanged: true` | the replay changed nothing in the app |

- The results are hashed over canonical JSON. The bootstrap seed is fixed.
- **Tests:**
  - the same report twice is byte-identical;
  - a copy gives the same hash;
  - one changed input row changes the fingerprint;
  - an extract gives exactly the results and `inputs_sha256` of the whole backup, also when the home house comes only from the in-game scans;
  - an extract is not resumed with another backup, `now` or `days`; an unfinished, incomplete, changed or mismatched extract gives no report;
  - the golden file pins every number (`AF_UPDATE_GOLDEN=1` regenerates it, only on purpose).

## 8. Truncation invariance and leakage tests

`truncate(conn, T, delay=None)` rebuilds a **copy** as it was at `T`:
- it deletes later pictures (with their per-item rows), auctions, posts, mails and statistics pictures;
- it undoes what was learnt later about the remaining auctions.

With `delay`, it deletes the pictures taken less than `delay` before `T`. Availability is then applied by deletion, independently of the replay's own filter.

| Test | What it proves |
|---|---|
| `test_truncation_invariance` (4 cut times × 5 replay modes) | same decisions on the truncated copy |
| `test_availability_applied_by_truncation_matches_the_replay` (every post × 4 delays) | the copy cut with that delay, replayed with "everything left is available", decides exactly as `approx:<delay>` on the full database |
| `test_picture_taken_before_the_decision_but_downloaded_after_it` | a picture 2 minutes before the post is used at delay 0, not at 5 minutes, never in strict |
| `test_an_auction_absent_from_an_intermediate_picture_is_not_in_its_book` | the picture's own rows exclude it; the rebuilt book includes it and is marked `reconstructed` |
| `test_the_invariance_test_catches_a_leak` | negative control: a policy that reads a statistics picture published later is caught |
| `test_future_fields_change_no_decision` | end, outcome, units left, `p_sold`, sold units and signals rewritten to nonsense: no decision moves, in any mode |
| `test_data_after_now_changes_no_completed_result` | P0-24 |
| `test_a_window_ending_after_now_is_censored_not_unsold` | P0-24 |
| `test_only_your_own_sales_never_make_a_simulated_sale`, `test_sales_in_another_house_never_count`, `test_the_house_must_be_known` | P0-25 |
| `test_one_copper_is_another_action`, `test_how_each_observed_result_was_tied_to_its_post` | P1-26 |
| `test_simulator_validation_and_directional_labels` | P1-27 |
| `test_each_correction_alone_and_both` | P1-28 |

## 9. Corrections, kept apart from the baseline (P1-28)

| Scenario | Flags | Meaning |
|---|---|---|
| S0 | none | baseline |
| S1 | `reappear` | an auction seen again at or after its end is not a sale (A2-01) |
| S2 | `cap_units` | no sale counts more units than were listed |
| S3 | both | combined |

- Each scenario is reported against S0 of the same replay mode: outcomes changed per policy, net change, inferred outcomes changed, and units removed from the windows (`sale_units`).
- The flags are parameters of the replay only. They are not settings in `tuning.py`, and nothing in the app reads them.
- **These scenarios change only the simulated sale units of the windows.** They do not recompute the item statistics, the recommendations or the exported decisions. An unchanged simulated outcome therefore says nothing about A2-01's effect on demand, percentiles, probabilities or recommended prices: that is PR 7B.

## 10. Limitations

- **The strict replay has no API book.** 120 of 393 real opportunities have no champion in strict mode. The approximate replay fills them under a stated delay.
- **Own auctions in the API picture.** The book (the picture's own minimum) includes your own auctions, because the API has no seller. The search on screen excludes them.
- **Attribution is mostly unknown.** On the real data, 99.97 % of window units have no seller. Only identified own sales are left out, so the simulator may still count some of your sales as demand.
- **Partial purchases.** A window counts an ended auction's sold units, including those bought before the post. It misses partial purchases in the window of auctions still listed at its end. This is not changed here (no simulator change in this PR).
- **The pairing is the app's.** The S0 check against the Selling results is a regression test of the same algorithm, not an independent L1 validation. On this backup (schema 20) no post has a sure auction id, so no observed result is `confirmed`.
- **Statistics pictures (`kpi_snapshots`) exist from 13-12-2026.** The 13-12 backup gives `app_rec` no decision.
- **Labels are the source's final state.** Outcomes are scored on the backup's last values (§5, evidence vintage); no historical label versions exist, so an exact as-of-now outcome reconstruction is not claimed.
- **The home-house mapping is retrospective** (§7).
- **Gear is not simulated.** Unsold stock is valued at 0.
- **The truncation test on real data uses a subset.** It ran on 32 items and 104 posts of the extract: a truncated copy of the whole extract (2.2 million auctions) does not fit the device's 180 s per call.

## 11. Real data: backup 20261213-130333, rerun

The rerun used:
- `now` = 13-12-2026 11:30:49 UTC, 14 days;
- the extract built by the tool itself (`--extract-to`): 165 items, 2,223,431 auctions, 54,735 per-item picture rows, 193,652 per-suffix rows, 205 sellers;
- report `/mnt/project-files/phase0/pr7/pit-report-real-20261213-v2.json`.

The report took 51 s, on code commit `98a1e5a`. Two runs gave byte-identical files, with results hash `cdc30929…` and inputs hash in the header.

| | Before (d82aac0) | Now: strict | Now: approx 0 / 5 / 15 / 60 min |
|---|---|---|---|
| Opportunities (incomplete 37, cancelled 0) | 393 | 393 | 393 |
| S0 vs Selling results (regression) | 393/393 | 393/393 | same |
| Champion from search on screen / API book / no book | 273 / 91 / 29 | 273 / **0** / 120 (availability unknown) | 273 / 91·96·96·98 / 29·24·24·22 |
| Champion outcome observed | 194 (0.2 % tolerance) | **166** (exact price: 109 unique, 57 heuristic) | 178 / 178 / 179 / 175 |
| Champion simulated / censored | 75 / — | 75 / **2** | 75 / 2 |
| Pair, observed **minus** champion | n 269, +8.5 c (−64 … +86) | n 241, +8.6 c (−73 … +100) | n 253, +8.2 c (−70 … +92) at 0 min; 254, +8.2 at 15 min; 250, +8.3 at 60 min |
| Simulator vs observed | 141/168 agree (84.0 %) | 137/163 (84.0 %); majority baseline 70.6 %; precision 0.92, recall 0.84, specificity 0.83; tp 97, fp 8, fn 18, tn 40; 1 partial sale; sold-units MAE 0.41; net error −182 c mean, 264 c MAE; 5 censored | same |
| Window sale units (163 windows) | 420,029, all counted | own 108 (left out), external 15, unknown 408,968 | same |
| S1 reappear / S2 cap / S3 both: units removed | 5,618 (reappear+cap together) | 5,618 / 608 / 5,618 | same |
| Outcomes changed by S1 / S2 / S3 | 0 | **0 / 0 / 0**, in every mode | |

**Why the numbers moved:**
- the exact price (28 champion outcomes are no longer counted as observed);
- the strict replay dropping every API-book decision;
- 5 windows ending after `now` are now censored;
- own sales left out of the windows;
- the house restriction (no effect here: only house 114 has data).

**What did not move:**
- S0's observed results;
- the opportunities;
- that no difference between your price and the champion can be read (the interval spans zero in every mode).

**Reading the corrections.** On these 163 windows, removing the reappearing "sales" (1.4 % of units) or capping units (0.15 %) changes no simulated outcome, because the units sold above the price are far more than the stack either way. This says nothing about A2-01's effect on the item statistics, which is PR 7B.

**Truncation on real data** (subset: 32 items, 104 posts, 113,983 auctions):
- cut at 11, 7 and 3 days before `now` and at `now`, in all 5 modes: decisions identical (7, 34, 85 and 104 posts);
- availability truncation for 2 posts that use the API book: identical at every delay tried. The champion moved from 64,999 to 65,098 c, and from 182 to 194 c, between 0 and 60 minutes.

## 12. Answers to the review of 14-12-2026

| Finding | Verdict | Evidence | Correction | Tests | Residual |
|---|---|---|---|---|---|
| P0-23 availability | **Confirmed** | `snapshot_at` used `taken_at` (data time). `book_at` assumed membership between first and last sighting. No download time exists (`api_requests` is per minute, with no house) | strict replay (no API picture) and approximate replay per delay, kept apart; per-picture minimum from `item_snapshots` / `variant_snapshots`; `reconstructed` only when those rows are missing, and marked | picture downloaded after the decision; absent auction; availability by independent truncation (every post × 4 delays); real subset | the book includes your own auctions; the delay is an assumption |
| P0-24 horizon | **Confirmed** | `_sales` used `t + listing time` even after `now` | `censored` when the window ends after `now`; ends and signals come from pictures before the window end | early observed sale + later counterfactual; data after now changes nothing | partial purchases (§10) |
| P0-25 own sales / market | **Confirmed** | `sales_after` read every house of the market and every seller | only the post's house (your house, else the only house with data, else not simulated); own / external / unknown attribution; own left out | own-only window; another house; unknown house | 99.97 % of units have no seller |
| P1-26 exact evidence | **Confirmed** | `outcome` reused the observed result within 0.2 % | exact price; tie method confirmed / unique / heuristic; the S0 check renamed a regression | one copper; tie methods | no sure ids before schema 21 |
| P1-27 validation | **Partially confirmed**: the key was already `observed_minus_champion`, but the text and the message wrote "champion vs your price" | | `definition` on every difference; confusion matrix and metrics; sampling and simulator uncertainty kept apart | validation and labels | the simulator is unchanged on purpose |
| P1-28 scope | **Confirmed** | S1 changed only sale units and mixed two corrections | S1 reappear, S2 cap, S3 both; roadmap split into 7A / 7B; no claim on economic impact | each alone and both | PR 7B |
| P0-24b label vintage (final review) | **Confirmed** | `raw_sales` scores windows on final-state fields (`outcome`, `sold_quantity`, `last_seen`, `cancel_signal`); `own_identity` read posts and mails with no time cut | decision time / horizon / evidence vintage stated in the header; `results.evidence_vintage` counts revisions after `now`; posts, mails and in-game sellers cut at `now`; id certainty and mail matching declared retrospective | auction updated and seen again after `now`: decisions unchanged in every mode, revision counted; later post, mail and seller make no sale yours | no historical label versions (not built) |
| P0-29 extract integrity (final review) | **Confirmed** | a resume did not check its source or window; a report ran on an unfinished extract; `addon_scans` (home house) was not in the extract or the fingerprint | `source_identity` + region / now / days checked on resume and on report; unfinished, incomplete or changed extracts refused (exit 2); `addon_scans` copied whole and fingerprinted; mapping reported as retrospective | resume with another backup, `now` or `days`; unfinished extract; changed content; missing manifest key; backup vs extract with the home house from scans only | the source identity covers the tables copied whole; per-item rows are covered by the fingerprint |
| Traceability | **Confirmed** | the fingerprint covered only posts and mails | hash per input table; code file hashes and dirty flag; effective settings; extract manifest; `--out` and `--extract-to` guards | fingerprint change; extract equals backup; CLI guards | |

## 13. Acceptance (roadmap 10 §PR 7A)

| Criterion | Status |
|---|---|
| Invariance test passes | **Pass**: fixture (strict, approximate, availability by independent truncation) and real subset |
| Report reproducible from (backup stamp, `now`, commit) | **Pass**: same hash twice; header has the full input fingerprint |
| S0 reproduces today's numbers | **Pass** (393/393), as a regression test |
| Leakage tests, golden file | **Pass** |
| Flags for 04 §8.1 | step 1 split into S1 / S2 / S3; steps 2–6 after PR 8 / PR 9 |
| Rollback | revert; nothing in production reads this module |

## 14. Still open (not affected by this PR)

- In-game validations:
  - B-05;
  - a Blizzard-tab purchase while another purchase is pending;
  - PR 99 diagnostics in the client;
  - J-06, J-09 (deferred by the user), J-10;
  - full backup restore.
- Decision Journal operational acceptance: until 20-12-2026 18:38.
- PR 7B: only after PR 105 is approved.
