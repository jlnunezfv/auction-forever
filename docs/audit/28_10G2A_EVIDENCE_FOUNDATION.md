# 28 — 10G.2-A Evidence Foundation

**Status:** implementation for independent review, 16-12-2026. Not merged; merge only after independent technical review, passing tests and the Product Owner's explicit approval. Design: `27_10G2_UX_DESIGN.md` §17.2, §17.7, §17.9, §17.11.

**Scope (only 10G.2-A).** App side only, no addon change. No pricing, strategy, calibration, correction flag, journal contract or setting change. D1 neutral, D4 disabled. The Test Center (B), verdicts / packages / contamination (C) and the other deliveries are not in this PR.

## 1. What changed

| Area | Change | Files |
|---|---|---|
| Trace import | Each time the app reads a changed `PriceBrokerForever.lua`, it imports both diagnostic rings (`buyTrace`, `eventTrace`) in a savepoint of their own. A failure never stops the import of posts, the journal or the ledger. | `evidence.py`, `ownresults.py` |
| Storage | Additive tables in addon.db: `ev_trace`, `ev_trace_import`, `ev_trace_conflict`, `test_result_hist`. Migration 27 seeds the historical results; it changes no existing row (tested). | `schema.py`, `dbfiles.py`, `migrations.py`, `history.py` |
| Historical results | 32 in-game results recorded before the Test Center (P0 parts A/B, Journal 2.8.0, Journal 2.10.0 v3), each with its source document and provenance. | `testhistory.py` |
| Validation Center | New page, Data & health › Validation Center. It is read-only and shows: a summary of problems; historical test results; imported evidence and possible losses; journal coverage over 7 days; versions; and the readiness gate on demand. | `validationcenter.py`, `gui/page_validation.py`, `gui/main_window.py` |
| Methodology | Section 40 "Test evidence and the Validation Center". | `methodology.py`, `docs/methodology.md` |

## 2. Identity and provenance (verified in the code, not assumed)

* Rows of both rings are `{ at, t, ev, … }`. `at` is the wall time in seconds and `t` is `GetTime()`, which restarts with the client. The rows have **no install, session or sequence id** (`Diag.Record`, `Buy.Trace`). When a ring passes 300 rows, it drops its oldest row with `table.remove(log, 1)`.
* Each imported row therefore gets a **content fingerprint**: the SHA-256 of (account folder, ring, `at`, `t`, event, canonical JSON of the other fields). Each row is stored with provenance `legacy_ring` and identity `content`. No install, session or sequence column exists, so none can be filled with an invented value (tested).
* **Known limit:** two identical events in the same second, with the same `GetTime()` and the same values, merge into one row. The import counts them as `merged_rows` and names the cause in the import detail.

## 3. Idempotency, conflicts, losses

| Case | Behaviour | Test |
|---|---|---|
| The same file content imported again | nothing added (one `ev_trace_import` per content and ring) | `test_rows_import_once_and_again_idempotently` |
| A later file that repeats earlier rows | rows counted as repeated, not stored twice | same |
| Same `at`, `t` and event, but different values | both rows kept, one conflict recorded | `test_conflicting_payloads_are_kept_and_reported` |
| Malformed rows | counted, not stored | `test_malformed_rows_are_counted_not_stored` |
| Ring full at the first import | `before_first_import` (earlier rows unknown) | `test_full_ring_at_first_import_…` |
| Ring full, nothing in common with the previous import | `gap` (rows may have been dropped unseen) | `test_gap_between_imports_…` |
| Newest row older than the previous import's newest | `older_file` | `test_older_file_and_inconsistent_are_flagged` |
| Ring not full, but nothing in common with the previous import | `inconsistent` | same |
| Two accounts | kept apart (source = account folder) | `test_sources_are_kept_apart` |

A loss is reported and never repaired. **Undetectable:** rows captured after the game last wrote SavedVariables (a crash or power loss) leave no trace.

## 4. Historical results

The rows are transcribed from `P0_results.md` and `J_pruebas_en_juego_2.10.0.md` v3 as they were recorded: pass, n/a, not_executed, not_verified, deferred, pending, repeat, partial, n/a_repeat. Provenance is either `hand_recorded` (the player's report) or `sv_copy_checked_by_claude`. Every row carries the limit "no run id, no package identity, no independent review or acceptance recorded by the app". The import never upgrades a result. Seeding is idempotent and never overwrites a row.

## 5. Validation Center (skeleton)

* The page computes no metric of its own. Its sources are `evidence.summary`, `testhistory.rows`, `decisionjournal.coverage` (7 days), `addonupdate.installed_version` and, when **Compute readiness** is pressed, `readiness10g.compute` on the live database.
* The readiness shown on this page is labelled as a display on live data, not the reproducible backup run. It has no temporal preflight, so the evaluation stays fail-closed.
* Readiness, operational acceptance and experiment progress are shown in separate sections, never as one percentage.
* The page reads only: a test checks that `total_changes` does not move.

## 6. Tests and checks

* New: `tests/test_evidence.py` (14) and `test_validation_center_shows_historical_tests_and_readiness` (GUI).
* Updated: three tests that list the migrations run now include 27. The flag-off golden scenario skips the four additive evidence tables, which no statistic or export reads.
* ruff clean; mypy clean (the three new modules were added to its list).

## 7. Real data

Read-only copies of the player's `PriceBrokerForever.lua` (saved 2026-12-16 15:38 UTC, 1,909,174 bytes, sha256 `cc5ae24c…`) and of the game's own `.bak` (15:22 UTC, sha256 `81deadf4…`) were imported into a new scratch database in the container. Nothing was written in the game folder (the folder access is read-only). The account folder name is replaced by `ACC` in the report.

## 8. Real-copy result

Report: `/mnt/project-files/phase0/pr10g2a/real-copy-20261216.json`; script `real_copy_check.py` beside it. Two full runs give the same result hash `d4077988…` (1.2 s each).

| | eventTrace | buyTrace |
|---|---|---|
| rows in the file | 19 | 77 |
| span (UTC) | 13-12 18:47 to 15-12 05:51 | 13-12 14:15 to 15-12 14:56 |
| ring full (300) | no | no |
| malformed / conflicts / merged / order anomalies | 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0 |
| loss flagged | none | none |

* Import order `.bak` -> current -> current again: the `.bak` adds all rows; the current file has the same rows (repeated 19 / 77, new 0) because no trace row was written between the two saves; the third import is recognised as already imported. Idempotency holds on real data.
* buyTrace events: mark 19, quote? 13, quote 13, refused 12, cancel 11, confirm 3, bought 3, bought? 2, pick 1. eventTrace holds only the 19 marks.
* **Discovery:** every `/pbf mark` is written to both rings (`{note=…}` in eventTrace, `{a={…}, n=1}` in buyTrace). The 38 mark rows are 19 marks. A Test Center counting marks must use one ring (or pair them by `at`), never both. Recorded for 10G.2-B.
* The 19 marks are the hand-typed test labels j-start, j-0x (twice), s-01, s-01b, j-12, j-13, j-13b, j-14 (twice), s-16 (twice), s-10 (twice), s-10b, j-17, j-20, a-0. The 15-12 session (a-0, j-14, s-10, s-10b, s-16) has marks but no result in the historical sheet: the app shows the marks, not a verdict. No test result is inferred from a mark.
* No ring has reached its cap, so no loss can yet be measured on real data; the loss rules are covered by the tests only.
* The Validation Center summary on that database made 0 changes (`total_changes`). Historical results seeded: 32.

## 9. Not in this PR

Test Center, `tev` buffer, run lifecycle, receipts (10G.2-B); assertions, six dimensions, evidence packages, contamination classes, preregistration update (10G.2-C); synchronization dashboard (D); diagnostics UI (E); Player UX (F).
