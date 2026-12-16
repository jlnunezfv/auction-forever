# 28 — 10G.2-A Evidence Foundation

**Status:** revised after two independent reviews (16-12-2026). Answers to the first review are in §10; the localized corrections of the final review (P0-92b, P0-91b, P1-95b) are in §11. The Product Owner authorized the merge after these corrections, passing tests, this report and green CI. **Merge approval is not deployment acceptance:** see the deployment checklist in §12. Design: `27_10G2_UX_DESIGN.md` §17.2, §17.7, §17.9 and §17.11.

**Scope (10G.2-A only).**
* App side only; no addon change.
* No change to pricing, strategy, calibration, correction flags, the journal contract or settings.
* D1 stays neutral and D4 stays disabled.
* Not in this PR:
  * B: the Test Center and the `tev` buffer.
  * C: verdicts, packages and contamination.
  * D, E and F.

**Purpose (review §1).** This is the persistence and provenance layer of the future Test Center. It must be able to say:
* what evidence was received, and from which file;
* what may be missing;
* whether the import succeeded;
* which exact observations support a later verdict.

Legacy traces cannot provide exact event identity or complete continuity. This document says so wherever that matters.

## 1. What changed

| Area | Change | Files |
|---|---|---|
| Trace import | Each saved `PriceBrokerForever.lua` is one **observation** of each ring (`buyTrace`, `eventTrace`). For each one the app keeps: the ordered membership, the rejected rows, the structural anomalies, and a continuity verdict against the ring's head (by membership). | `evidence.py` |
| Processing state | The evidence import has its own state per saved file (`ev_file_state`), independent of the other imports. A failure is retried on the same file without a reload in game; a new import version imports again. | `evidence.py`, `ownresults.py` |
| Storage | Additive addon.db tables: `ev_trace`, `ev_trace_import`, `ev_trace_members`, `ev_trace_rejected`, `ev_trace_collision`, `ev_file_state`, `test_result_hist`. Migration 27 seeds the historical results and changes no existing row (tested). | `schema.py`, `dbfiles.py`, `migrations.py`, `history.py` |
| Historical results | 34 recorded results, checked against their source documents. Each is marked as project reference data, with its coverage and the follow-up it still owes. None is an acceptance. | `testhistory.py` |
| Validation Center | Data & health › Validation Center, read-only. Evidence states: unavailable, not imported, failed, imported. Readiness states: not computed, failed, other region, stale, current. | `validationcenter.py`, `gui/page_validation.py`, `gui/page.py` (`on_error`) |
| Methodology | Section 40 rewritten for the revised behaviour. | `methodology.py`, `docs/methodology.md` |

## 2. Identity and provenance (verified in the code, not assumed)

**What a legacy row is.** Both rings hold rows `{ at, t, ev, … }`:
* `at` is the wall time in seconds, from `time()`.
* `t` is `GetTime()`, which restarts with the client.
* `Diag.Record` and `Buy.Trace` write **no install, session or sequence id**.
* New rows are appended at the end; past 300 rows the oldest is removed with `table.remove(log, 1)`.

**Fingerprint.** Each distinct row gets a **content fingerprint**: SHA-256 of (source, ring, `at`, `t`, event, canonical JSON of the other fields).
* It is stored with provenance `legacy_ring` and identity `content`.
* A short local number, `ev_trace.id`, is used only to store memberships compactly.
* No install, session or sequence column exists, so none can be filled with an invented value (tested).

**Source.** The source is the full path of the WTF account folder, so two installations or two accounts never mix. A file outside `…/WTF/Account/<account>/SavedVariables/` has no established account or installation. It gets the source `unknown:<file sha>` (kind `unknown`) and is never merged with another copy.

**Four identifiers, kept distinct:**
* the file's SHA-256 (`file_sha256`);
* the ring;
* the content fingerprint;
* the import (`import_id` = sha of source, ring and file sha).

**Not claimed.**
* Two identical events in the same second, with the same `GetTime()` and values, have one fingerprint. Their multiplicity is kept as positions in the membership (`duplicate_positions`); no identity is invented.
* Same source, ring, `at`, `t` and event but different values: both are kept and recorded as a **possible content collision**. A confirmed conflict needs exact event identities, which only the B buffer will have.

## 3. Observations, membership and continuity

**Membership.** Each observation keeps its membership in `ev_trace_members`: Lua positions and content ids, as two JSON arrays.
* Rejected rows go to `ev_trace_rejected`: position, reason, and at most 300 characters of text plus a hash.
* What any saved file contained can be rebuilt with `evidence.membership(conn, import_id)`.
* Two observations with the same membership share one stored copy (`same_membership_as`).

**Ring states.**
* `absent`: nil.
* `malformed`: not a table.
* `empty`.
* `rows`.

Lua array order is numeric. Missing indexes are counted as holes; non-array keys are an anomaly.

**Row validation.**
* `at` must be a finite whole number between 2004 and 2100. A fractional `at` is rejected, never truncated.
* `t` must be finite.
* The payload must be JSON-safe (no nan or inf).
* A bad row never drops the valid rows of the same file.

**Continuity.** The observation's ordered content ids are compared with the ring's **head**, the newest accepted observation:

| Continuity | Meaning | Possible loss | Becomes head |
|---|---|---|---|
| `first` / `first_full` | first observation; if full, earlier rows may have been evicted before any import | no / **yes** | yes |
| `identical` | same rows as the head | no | yes |
| `appended` | the head's rows, then new rows | no | yes |
| `appended_with_eviction` | full ring: the head minus rows evicted at the front (already imported), then new rows | no | yes |
| `partial_disappearance` | rows left the front of a ring that is not full, but newer rows follow (anomaly) | no (they were imported) | yes |
| `ambiguous_subset` | only some of the head's rows, in order, and nothing newer: a partial or restored file looks the same | no | **no** |
| `no_overlap_full` | full ring, nothing in common with the head: rows between may be missing | **yes** | yes |
| `no_overlap` | not full yet nothing in common (reset, other file, loss) | **yes** | yes |
| `ring_emptied` | empty ring whose head had rows (a reset, or a partial or restored file) | **yes** | **no** |
| `refilled_after_empty` | new rows after an observed empty ring; the possible loss was flagged at the emptying | no | yes |
| `older_or_restored` | an older or restored file: its last rows start the head, or every row was seen before | no | **no** |
| `reordered` | shares rows with the head but not as a continuation | no | **no** |
| `clock_ambiguous` | nothing in common and older by the wall clock | no | **no** |
| `unavailable` | ring absent or not a table (an anomaly if an earlier observation had rows) | no | no |

**What each observation also records.**
* `repeated_any`: contents already stored by **any** earlier import.
* `overlap_head`: positions shared, in order, with the **head**.
* New rows older by the wall clock than the head's newest row are recorded as an anomaly.

**Limits.**
* A possible loss is a flag, never a count of lost events.
* A full ring means the game was evicting rows; it says nothing about how many.
* **No possible loss found does not mean the evidence is complete.**
* Rows written after the game last saved its file cannot be seen at all.

## 4. Processing state and recovery

`ev_file_state` keeps, per saved file path:
* `mtime_ns`, `file_sha256` and `import_version`;
* `status`: `ok`, `error` or `gave_up`;
* `attempts`, `error`, `last_attempt_at` and `completed_at`.

**Commit.** The evidence rows and the `ok` state are written in the same savepoint, inside the caller's transaction. `BEGIN` is issued first, so `RELEASE` does not commit. `ownresults._import_evidence` then commits them. A "complete" state therefore never exists without its rows (tested by rolling back before the commit).

**When a file is imported (`evidence.due(path, mtime)`).** It is true when:
* the file was never processed;
* the file changed;
* the import version changed;
* the last read of the file failed;
* an earlier attempt on the same file failed fewer than `MAX_ATTEMPTS` (3) times.

**Read failures (P0-91b).** When a saved file cannot be read (missing, locked, permissions), the failure is stored on that file's state (`read_error`, `read_error_at`). The last successful import is kept separately (`last_ok_at`, `last_ok_sha256`, `last_ok_version`), and the Validation Center says that the evidence shown comes from that import, not from the current file. A file whose evidence was imported before but is no longer found is recorded the same way. The next successful read clears the failure. Each file is isolated from the others and from the other import engines.

**Import version.** The import version is part of the observation's identity, so a new version really interprets the current saved file again: it creates a new observation, compared with the head. Earlier observations keep the version that made them and are never rewritten. Saved files that are no longer on disk cannot be reinterpreted. **Retrying a file** (same version) and **reinterpreting evidence** (new version, current files only) are different things.

**In `ownresults.check`.**
* An unchanged file whose evidence is due is read again and imports **only** its evidence. Posts, journal, inventory and ledger are not imported again.
* For a changed file, the evidence runs after the other imports have committed, in its own transaction. It runs even if they failed, as long as the file could be parsed.
* A file that cannot be parsed records an evidence error.
* A failed main import is rolled back, so nothing half-imported is committed with the evidence. Its mtime is not stored, so the whole file is read again at the next check.
* After an upgrade, files that an older app already processed by mtime get their evidence imported at the next check.

## 5. Historical results: project reference data, not acceptance

The 34 rows come from `P0_results.md` and `J_pruebas_en_juego_2.10.0.md` v3. They were checked line by line against those documents; the corrections are in §10, P1-94.

**Each row carries:**
* `scope = project_reference`: seeded in every database, never run on this installation.
* `coverage`: full, partial or none.
* `followup`: what still needs operational verification. Examples:
  * J-19: the app's import check is still pending.
  * J-20: closure not yet seen.
  * J-12, J-13 and J-13b: VENDOR/DE stay unvalidated until J-14 to J-16 pass.
  * J-01 to J-11: the journal's 7-day acceptance is separate and not passed.

**How the Validation Center uses them.**
* Every attempt is shown. A later incomplete attempt never hides an earlier conclusive one (`latest_conclusive`, tested).
* A test needs verification when any of these holds:
  * it has no conclusive result;
  * its coverage is not full;
  * it has a follow-up;
  * it has no result recorded for the installed Price Broker version.
* `current_acceptance` is always empty; acceptance belongs to delivery C.
* With the installed version 2.10.1, 26 of the 34 distinct test ids need verification.
* Results are never upgraded, and seeding never overwrites a row.
* The 15-12 marks without a recorded result get no verdict.

## 6. Validation Center

**Evidence state.**
* `unavailable`: no tables.
* `not_imported`: no file processed yet; not the same as zero rows.
* `failed`: at least one file failed. It is listed by path even when other sources succeeded.
* `imported`.

"No evidence problem found" appears only when the state is `imported` and nothing was found, with the note that this does not mean the evidence is complete.

**Problems listed.**
* file errors and files that gave up;
* malformed rows, holes, possible collisions;
* observations with a possible loss, unreadable rings;
* the latest continuity anomalies;
* journal gaps and conflicts, or the journal being unavailable.

**Readiness.** The result carries its region, computation time and a data stamp: row counts, last row ids and import status of the tables it reads. It is shown as:
* **no change detected**: a lightweight check of row counts, last row ids and import status found no change. It is not a verified identity of the input, and edits in place can go unseen;
* **stale**: a change was detected;
* **for another region**;
* **failed**;
* **not computed**.

The button is restored on success and on failure (`Page.load_async(on_error=…)`, tested in the GUI). An older asynchronous result never looks current, because a result from another region or with another stamp is labelled.

Limit: the stamp sees new and removed rows. An edit in place that keeps counts and last ids may not be seen; the computation time is always shown.

**Other rules.**
* "Zero eligible posts" is shown as zero observations, not as a coverage.
* The page reads only (a test checks that `total_changes` does not move).
* Readiness stays a display on live data and fail-closed, as before.

**Marks.** Counted once, from `buyTrace`, which has held marks since 2.4.1. The `eventTrace` copies are kept and reported as copies, never paired by time.

## 7. Tests and checks

**`tests/test_evidence.py` (28 tests).**
* Identity and sources: unknown copies, installations kept apart.
* Idempotency; no invented ids.
* Membership with positions and multiplicity; possible collisions.
* Row validation: fractional, nan, inf, range, JSON-safety.
* Ring states and holes.
* Continuity:
  * first_full;
  * eviction vs gap;
  * partial disappearance;
  * reordering that clocks miss;
  * a restored file never becomes the head;
  * clock ambiguity.
* Recovery:
  * an already processed file after an upgrade, without importing posts again;
  * a transient failure retried with no mtime change;
  * a permanent failure that gives up, then is retried at a new version;
  * an unreadable file;
  * a state that is not complete before the commit;
  * one failing source not hidden by another.
* Historical results: reference data, latest conclusive kept, no acceptance.
* Validation Center: truthful states, readiness bound to region and data, marks counted once.
* Migration 27 on an existing v26 database changes no row.

**GUI.**
* The Validation Center test now also checks that the button comes back.
* A new test checks that a readiness failure restores the button and shows the failure.

**Totals.** Full suite 1,149 passed, 18 skipped (after the final corrections, §11); ruff and mypy clean.

## 8. Real data (read-only copies)

**Input.** Read-only copies of the player's `PriceBrokerForever.lua` (saved 16-12 15:38 UTC, sha256 `cc5ae24c…`) and of the game's `.bak` (15:22 UTC, sha256 `81deadf4…`). Nothing was written in the game folder. The account folder is shown as `ACC`.

**Output.** Report `/mnt/project-files/phase0/pr10g2a/real-copy-20261216-v2.json`, script `real_copy_check_v2.py`. Two runs give the same result hash, `61a873fa…` (timings excluded).

| | eventTrace | buyTrace |
|---|---|---|
| positions / valid rows | 19 / 19 | 77 / 77 |
| span (UTC) | 13-12 18:47 to 15-12 05:51 | 13-12 14:15 to 15-12 14:56 |
| ring full (300) | no | no |
| malformed / holes / collisions / repeated positions | 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0 |
| `.bak` → current → current | first → identical → already imported | first → identical → already imported |

**Upgrade path.** An app that had already processed the file (mtime stored) imports its evidence at the next `ownresults.check`. It takes 0.4 s, without importing posts again (my_posts 0 rows); a second check does nothing.

**Shared membership.** The `.bak` and the current file share one stored membership, because no trace row was written between those saves. The evidence tables take 94 KB.

**Marks.** 19 in `buyTrace` and 19 copies in `eventTrace`.
* Correction to the first version of this report: the shapes were swapped. `buyTrace` holds `{note=…}` (`Buy.Trace("mark", {note})`) and `eventTrace` holds `{a={…}, n=1}` (`Diag.Record("mark", note)`).
* The 15-12 marks (a-0, j-14, s-10, s-10b, s-16) have no recorded result and get no verdict.

**Validation Center on that database.**
* 0 changes.
* Evidence `imported`, no problem found, and no completeness claimed.
* 26 tests need verification.

**Migration.** Re-checked on a v26 database: no existing row changed (test). Migration on a copy of the real 2–3 GB databases was not repeated, because they cannot be copied into this session (the device copy limit is 400 MB per file). Migration 27 is additive: new tables plus the seed of `test_result_hist`. The real-file import above ran on a database that went through the same schema.

**Growth and speed (400 synthetic saves built from the real rows).** Every save is a different file. Half of them add 1–40 rows to each ring; the other half leave the rings unchanged.

| Measure | Result |
|---|---|
| distinct rows | 8,190 |
| observations | 800 |
| memberships stored | 400 (400 shared) |
| evidence tables | **6.1 MB** (members 1.85 MB, rows 2.4 MB, plus indexes) |
| import time per saved file | median 5.3 ms, p95 9 ms, max 15 ms |
| continuity | `appended` / `appended_with_eviction` / `identical`; no false possible loss |

A first layout with one row per position took 18.9 MB for memberships alone. Packing each membership into one row cut that by 10×.

Real use is much lighter: 96 rows in three days.

**Retention.**
* Nothing is deleted automatically.
* The sizes are shown in the Validation Center.
* A pruning rule for reviewed evidence is left to D/C. It must never delete unreviewed evidence.

## 9. Not in this PR

* **B:** Test Center; `tev` buffer with stable run and event identities; run lifecycle, checkpoints, receipts and minimum acknowledgement. The two legacy rings stay independent of that buffer.
* **C:** assertions, six dimensions, evidence packages, contamination classes, preregistration update.
* **D:** synchronization dashboard.
* **E:** diagnostics UI.
* **F:** Player UX.

## 10. Answers to the first independent review (16-12-2026)

### P0-91 Independent evidence import recovery — **Confirmed**

**Code evidence.**
* `ownresults.check` stored `broker_file_mtime` once the main import succeeded.
* `_import_evidence` swallowed its own failure in a savepoint.
* An unchanged mtime then skipped the file, so the evidence was never retried.
* After an upgrade, the mtimes stored by older apps skipped the evidence too.

**Reproduction.** `test_transient_failure_is_retried_on_the_same_file` and `test_upgrade_imports_evidence_of_a_file_already_processed` fail on the first version: there was no state and no retry path.

**Minimal correction.**
* `ev_file_state` per path: mtime, sha, import version, status, attempts.
* `evidence.due` and `evidence.import_saved_file`: rows and state in one savepoint, inside the caller's transaction.
* `ownresults.check` gets an evidence-only path for unchanged files; for changed files the evidence runs after the main commit.
* The main import is rolled back on failure.

**Regression tests.**
* upgrade of an already processed file;
* transient failure;
* retry without an mtime change;
* permanent failure: gives up after 3, retried at a new import version;
* unreadable file;
* state not complete before commit;
* multiple sources.

**Residual limitations.** After 3 failures on one unchanged file, the evidence waits for a new file or a new import version. It stays visible as `gave_up` in the Validation Center.

### P0-92 Loss detection and legacy trace limitations — **Confirmed**

**Code evidence.**
* `_loss` compared only `newest_at` and `oldest_at` with the previous import, ordered by wall time.
* `_list` sorted keys without counting holes.
* `parse_row` truncated a fractional `at` with `int()` and accepted nan, inf and non-JSON payloads.
* Absent, malformed and empty rings were all `[]`.

**Reproduction.**
* `test_membership_finds_what_timestamps_miss`: head `[a,b,c]`, new file `[a,c,d]`. The old rule saw no loss (oldest ≤ previous newest). The new rule reports `reordered` and does not move the head.
* `test_older_or_restored_file_never_becomes_the_head`: the old "previous import" (chosen by `newest_at`) could be a restored file.

**Minimal correction.**
* `read_ring` states and holes.
* Strict `parse_row`, with reasons.
* The ordered membership is compared with the head (`classify`). The head is updated only by continuations or by newer observations that do not overlap.
* `repeated_any` and `overlap_head` kept apart.
* Anomalies listed per observation.

**Regression tests.** The continuity and validation groups in §7.

**Residual limitations.**
* No exact continuity and no counts of lost events.
* A full ring is evidence of eviction, not of a number of lost rows.
* A ring cleared and refilled with identical content would look like a continuation.
* Nothing can be seen after the last save.

### P0-93 Import membership and evidence provenance — **Confirmed**

**Code evidence.**
* The first version kept only the first import of each fingerprint, plus counters for later imports.
* So it lost which rows belonged to which file, their positions and multiplicity, and the malformed input.
* The source was the account folder name only, so a copy anywhere was treated as that account.

**Correction.**
* `ev_trace_members`: positions and content ids per observation, shared by `membership_sha`.
* `ev_trace_rejected`: position, reason, bounded text.
* File path and mtime on each observation; four distinct identifiers (§2).
* Possible collisions renamed and labelled as such.
* Sources keyed by the full account folder path; unknown copies isolated.
* Measured growth (§8). No automatic deletion.

**Regression tests.**
* `test_each_file_membership_is_kept_with_positions_and_multiplicity`
* `test_source_is_the_account_folder_and_copies_stay_unknown`
* `test_same_time_different_values_is_a_possible_collision_both_kept`
* `test_sources_are_kept_apart`

**Residual limitations.**
* A file renamed or moved to another installation path becomes a new source.
* A pruning rule for reviewed evidence is not defined yet (D/C).

### P1-94 Historical results are not current acceptance — **Confirmed**

**Code evidence.**
* `tests_section` kept only the latest row per test ("the last one wins").
* The page listed only results other than pass or N/A as needing action.
* Seeded rows were not distinguished from local evidence.
* J-19's partial coverage was only in free text.

**Transcription check against the documents: two errors found, both corrected.**
* The I-04 re-measure was recorded as "Price Broker 2.7.0". The file was saved at 14:39, while 2.4.1 rc was installed, and the document itself asks for a later re-measure with 2.7.0.
* Two P0 rows were missing: "Blizzard tab during a pending Broker Buy purchase" (not executed) and the restore test (partial).

B-01 and B-07 are one row in the source; their evidence now says so.

**Correction.**
* `scope`, `coverage` and `followup` columns.
* Every attempt kept, with `latest_conclusive` and `latest_attempt`.
* `needs_verification` reasons, including "no result for the installed version".
* `current_acceptance` always empty.
* The page heading says "project reference data (not run on this installation)".

**Regression tests.**
* `test_historical_results_are_reference_data_seeded_once_and_never_upgraded`
* `test_a_pass_is_not_a_current_acceptance_and_is_not_hidden`

**Residual limitations.** Version matching is by text; the verdict engine stays in C.

### P1-95 Truthful Validation Center state — **Confirmed**

**Code evidence.**
* `compute_readiness` passed no failure callback to `load_async`, so the button stayed disabled after an error.
* The readiness result had no region or data binding, so after a region change or an import it still looked current.
* "No evidence problem found" was printed when nothing had been imported or the tables were missing.
* A journal zero was shown like a coverage.

**Correction.**
* `Page.load_async(on_error=…)`.
* Readiness carries its region and `data_stamp`; `readiness_state` returns current, stale, other_region, failed or not_computed.
* Evidence states and problem lists as in §6.
* Zero observations shown as zero observations.

**Regression tests.**
* `test_validation_center_states_are_truthful`
* `test_readiness_result_is_bound_to_region_and_data`
* GUI `test_validation_center_readiness_failure_restores_the_button`

**Residual limitations.** The stamp may miss edits in place that keep counts and last ids (§6). The UI was not redesigned.

### Expected discoveries (review §8), tested

| Expected | Result |
|---|---|
| A failed import recovers without losing events | Confirmed in tests: the rows stay in the saved file and the retry imports them all. It never failed on the real data. |
| Existing installations import trace evidence right after upgrading | Confirmed on the real file: 96 rows at the first check, posts not imported again. |
| Membership exposes anomalies that timestamps miss | Confirmed in tests (reordering, restored file). Nothing to expose in the real data: the rings are small, not full, and unchanged between the two saves. |
| A saved file's evidence can be rebuilt without exact identities | Confirmed. |
| Historical results stay useful without becoming acceptance | Confirmed. **Unexpected:** checking them against the documents found two transcription errors. |
| The Validation Center tells stale, unavailable and imported apart | Confirmed. |

**Other unexpected findings.**
* The mark shapes were swapped in the first report.
* The first membership layout would have grown about 47 KB per changed ring observation, ten times the packed layout.

### Preparation for 10G.2-B (review §9)

* Marks are written to both rings. They are counted once, from `buyTrace`; both original rows are kept and never paired by time.
* The Test Center will get its own run and event identities, bounded storage, persistent checkpoints and minimum acknowledgement in the `tev` buffer.
* The two legacy rings stay independent of that buffer.

## 11. Final review corrections (16-12-2026)

### P0-92b Ambiguous partial observations must not replace the head — **Confirmed**

`classify` checked the forward continuation before the subset case, so `[A,B,C]` then `[B,C]` became `partial_disappearance` and replaced the head.

**Correction.**
* A contiguous part of the head with nothing newer is now `ambiguous_subset`. It is reported as an anomaly ("ambiguous … the head is kept") and does not become the head.
* Only a demonstrated continuation (head rows followed by **new** rows) replaces the head.
* An empty ring (`ring_emptied`, possible loss) no longer becomes the head either.
* The next fill after it is `refilled_after_empty` (no second break claimed). An empty first observation followed by rows is an ordinary `appended`.
* All observations are stored as found.

**Tests.**
* `test_a_contraction_never_replaces_the_head`: `[B,C]`, `[A,B]` and `[B]` are all ambiguous; the full head is kept and the next continuation is compared with it.
* `test_refilling_after_an_empty_ring_is_not_a_second_break`.

### P0-91b Source-file read failures — **Confirmed**

**Before.** An `OSError` on stat or read only reached the log.

**Correction.**
* `record_read_failure` stores the failure on the file's state, apart from the last successful import, which is kept.
* `due()` stays true until the file is read again, so the file recovers automatically.
* Files no longer found are recorded too.
* The Validation Center reports "could not be read … not verified from the current file" and the evidence state `failed`.
* Unreadable content is never marked imported.

**Import version.** The import version is now part of the observation identity, so a new version reinterprets the current file instead of returning the earlier result (§4).

**Tests.**
* `test_read_failures_are_shown_apart_from_the_last_import`: locked file, isolation between two accounts, recovery, missing file.
* `test_a_new_import_version_really_reinterprets_the_file`.

### P1-95b Honest readiness freshness — **Confirmed**

**Correction.**
* The state `current` is renamed `no_change_detected`.
* The page says the check is lightweight and not a verified identity of the input.
* It shows the calculation time.
* It distinguishes "a change was detected" (stale) from "no change detected".
* It states that the only confirmatory evaluation is the reproducible run on a backup. The display stays fail-closed.
* No database-wide hashing was added.

**Test.** `test_readiness_result_is_bound_to_region_and_data`.

### Expected discoveries

| Expected | Result |
|---|---|
| Ambiguous snapshots cannot replace a more complete reference | Confirmed (tests). |
| File access failures cannot hide behind an earlier import | Confirmed (tests). |
| The player can tell unavailable evidence, stale calculations and successful observations apart | Confirmed. |
| The real-copy result is unchanged | Confirmed: 96 rows (19 + 77); `.bak` → current → current gives first → identical → already imported. The upgrade path does not import posts again. Validation Center: 0 changes, no problem. Result hash `3339ca6b…`, identical in two runs. It differs from `61a873fa…` only because import ids now include the import version. Report `/mnt/project-files/phase0/pr10g2a/real-copy-20261216-v3.json`. |

Growth and speed are unchanged: 400 synthetic saves, 6.1 MB, median 5.3 ms per file.

## 12. Deployment acceptance (before deploying the new app version)

Merging is not deployment acceptance. Before the version with migration 27 is used on the real databases, do each step and record the result. Do not run any destructive test on the live database.

1. Make a backup and verify that it can be restored (the app's backup check: VERIFIED).
2. Record the schema version before migration, and the row counts of `my_posts`, `dj_decision`, `dj_execution`, `my_auction_results`, `snapshots` and `meta`.
3. Start the new version so that migration 27 runs.
4. Run `PRAGMA integrity_check` (or quick_check) on history.db, addon.db and stats.db, and compare the counts from step 2: they must be unchanged.
5. Confirm that the evidence of the existing `PriceBrokerForever.lua` is imported: in the Validation Center, the file shows as `ok` and 19 + 77 rows or more.
6. Confirm that the Validation Center loads, and that Compute readiness finishes or reports its failure.
