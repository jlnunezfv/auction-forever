# 33 — 10G.2-D Synchronization and System Health

## Status (§63)

| Field | Value |
|---|---|
| Workstream | 10G.2-D Synchronization and System Health |
| Branch | `claude/10g2d-sync` |
| Baseline | main `44b8eb9` (PR 126 merged) + shared shell of PR 129 (head `10b9c02`: `c1733bf`, `40b862f`, `9c9fc12`, `a2549f5`, `4821686`) |
| Current status | **Awaiting independent review** of the corrections to the 17-12 review (P0-108, P1-109; §R below). Design approved by the PO 16-12 19:04. |
| Scope completed | App history of imports and publications (migration 30), seven-state run view, `sync` field in Data.lua, app page *Sync & health*, addon section *Sync & health* (`SyncUI.lua`), mockups (normal + 9 exceptional states), methodology section 43, tests, overhead measurement |
| Remaining work | Independent review; consolidated PO design review; rebase after PR 129 and C (migration 29) merge; in-game acceptance (§14) |
| Dependencies | PR 129 (shell: `AF.AddOverviewLines`, `AF.RegisterCommand`, `ns.Style`). F3 for the Scanner's own sync wording. E reads `ns.Sync.Issues()/Summary()/Show()`. |
| Shared-file changes | `PriceBrokerForever.toc` (+1 line, append), `broker_export.py` (sync field appended after the receipt, publication logged), `ownresults.py` (import logged), `schema.py`/`migrations.py`/`dbfiles.py` (two new tables, migration 30), `main_window.py` (+1 page), `freshness.py` (+1 entry), `tuning.py` (+4 settings), `methodology.py` (+section 43, number assigned by the coordinator: C = 42), `addon/tests/test_test_center.py` (example id `sync` → `demo`, see §5) |
| Decisions requiring coordination | Migration number 30 (reserved for D); test ids in the coordinator's shell tests; Data.lua writer additions (approved by the coordinator 18:43) |
| Findings | §3, §12. Main finding: of the seven states the game can see only 1 and 7; 2 is inferred; 3–6 are only visible in the app. The empty `tc.defs` bug (found here, fixed by the coordinator in `c1733bf`) was a real failure that looked like corruption. |
| Expected discoveries tested | All five, §12 |
| Contrary findings | §12: "better feedback reduces reloads" is not testable off-line; "pending vs failure" was confirmed but one apparent corruption was a real bug |
| Tests executed | After B1/B2: addon 478 OK; app 1,242 passed, 0 skipped (GUI included; was 1,226 before the 13 new review tests); ruff and mypy clean. Local C+D merge: app 1,266 passed. |
| CI status | See PR |
| PR link | See PR |
| Known limitations | §13 |
| Operational acceptance status | **Not started.** Nothing has been run in WoW Forever. |

## R. Independent review 17-12 (inspected head `6a91221`): response

### P0-108 Exact receipt publication and load identity: **Confirmed**

**Evidence.** At `6a91221`, `run_states()` set state 7 from any loaded `receipt` record of the run's installation with `generated_at >= published` (`synchealth.py`, the `hits = [... (x["generated_at"] or 0) >= published]` line). A later Data.lua that no longer listed the run, or another publication written in the same second with a different receipt, was therefore taken as proof. `receipt_digest()` also kept only the run revision, not its content hash, so state 6 did not prove which content was listed.

**Reproduction.** `test_a_newer_data_lua_without_the_receipt_is_not_state_7`: publish at +100, write a +200 Data.lua whose entry lists no run, and have the game load +200. The old code reported state 7. The new code reports "not established: the receipts the game loaded later did not list this revision".

**Minimal correction.** The receipt v2 contract is unchanged. All of the following are app-side checks on existing data:
- `receipt_digest` now keeps each run's revision and content hash (`{"rev", "hash"}`).
- State 6 is the first publication listing the run's current revision and the content hash stored in `tc_run_rev`.
- `receipt_load_identity()` maps a game `receipt` record to exactly one publication. Its generation must be in the history. Every publication of that generation must carry the same entry for this installation (several may share a second). That entry's `fileSha` and `importedAt` must equal the values the game reports. A malformed receipt, a rejected entry, or a receipt with no entry for this installation is never acknowledgement.
- State 7 is `established` only when that publication lists the run's revision and hash. Otherwise it is `not_established` with the reason, or `not_published`.
- Receipt loaded is kept apart from records acknowledged. The page shows the game's own counts for that load (`received`, `kept`, `mismatch`) and never claims which records left.

**Regression tests** (`test_synchealth.py`): a newer Data.lua without the receipt; same-second publications with different receipts (not established); with the same receipt (established); another installation; malformed, rejected and absent entries; contents that differ from the published receipt; a revision with other content (not state 6).

**Residual limitation.** The game reports `fileSha` and `importedAt` of the entry it loaded, not a hash of the whole receipt. Two publications in the same second with identical entries for this installation are indistinguishable, and are treated as the same receipt. That is sufficient for this run's acknowledgement.

### P1-109 Truthful synchronization diagnostics: **Confirmed**

**Evidence.**
1. `_write_publication()` ended with `conn.commit()`, and `record_publication()` called `conn.rollback()` on failure. Both act on the caller's connection, so logging could commit or roll back unrelated work of `broker_export.export`'s caller.
2. `record_import()` relied on the caller to commit.
3. A failed history write left no trace, and the page then said "not published" as if nothing had happened.
4. Truncated or unsupported argument values (`run_evidence()["values_unavailable"]`) were not in the stage-5 summary.
5. Times were mixed: one "seen" time for state 7.

**Minimal correction.**
- History rows are written in a `SAVEPOINT` of their own (`_own_rows`). This never commits or rolls back the caller's transaction. With no transaction open, the release commits only these rows.
- Both writers never raise. A failure is counted and written as a `history_gap` row at the next successful write.
- `history_state()` reports where the history starts, recorded gaps, successful imports the history lacks (`tc_file_state.last_ok_at` without a matching row), and whether the Data.lua in AddOns is a publication the history knows. When any of these is missing, the page shows `history_incomplete` ("a missing row is not proof that nothing happened").
- Stage 5 counts records with values cut or unsupported, in the app and in the game (`sync` runs `rev:ok|pN` + optional `vM`).
- The run table shows three kinds of time: the data generation and write time (6), the game's event time, and the app's observation time (7).
- Reload advice in the game respects the shared reload check (`TC.ReloadCheck`, PR 135; `TC.CanSave` until it lands). When a reload is not safe, the advice ends with "Not now: <why>". The check fails closed.
- Economic and export equivalence: the golden test (Data.lua without `sync` is byte-identical) still passes. Logging is outside the export's data.

**Regression tests:** logging does not commit the caller's work (publication and import); a failed write keeps the caller's work and shows as a gap; an unknown Data.lua and a missing import row make the history incomplete; values cut appear in the integrity summary and the `sync` field; `ReloadGuardTest` (unsafe, failing check, safe).

**Residual limitations.** A history row written inside a caller's transaction that the caller later rolls back is lost. It then shows as an incomplete history, not silently. The failure counter lives in the process that failed and is written at its next successful write. If that process ends first, the gap is found only through the structural checks.

### Follow-up review of `b086aa7` (separate reviewer): B1 and B2, **both confirmed and fixed**

The reviewer closed P0-108 (every identity case gives "not established"; receipt v2 untouched) and the transaction check (the logger never commits or rolls back the caller; Data.lua byte-identical apart from `sync`). It found two new blockers:

- **B1 (P1).** `run_states` looked publications up through `_publications()`, which returns the newest 200 rows, while the history keeps 90 days. After 200 later publications, an established run fell back to "not published yet". **Fix:** the per-run lookups no longer have a cap:
  - publications naming the run (`instr(receipt, run_id)`), then the exact match;
  - publications of the loaded generation;
  - every game `receipt` record of the installation.
  When no publication lists the run and the publication history starts after the run's import, or there is no history at all, stage 6/7 is `unknown` ("the publication history does not reach back"), not `not_published`.
  Tests: `test_an_established_run_stays_established_after_200_later_publications` (250 later publications) and `test_a_history_that_does_not_reach_back_is_unknown_not_unpublished`.
- **B2 (P2).** The failed-write counter was reset as soon as its marker row was written, even inside a caller's transaction that could still be rolled back. **Fix:** the marker is written only when no caller transaction is open, so our own release commits it. The counter goes down only after that commit (`_settle`).
  Test: `test_the_gap_marker_is_not_lost_with_a_callers_rollback`.

Tests after B1/B2: addon 478 OK; app 1,242 passed (1,239 + 3); ruff and mypy clean. `for_game` takes 8.3 ms and `report` 9.2 ms at 60 runs (unchanged).

### Migration 30 vs 29 (Part VII): **Confirmed**

**Evidence.** `migrations.apply()` runs only the steps newer than the stamped version. A database stamped 30 by a build without 29 never runs C's step 29.

**Reproduction** (`/tmp` script, three builds: main `c518144` = v28, C `dae2dd2` = v29, D = v30, and C+D merged locally):

| Path | Result |
|---|---|
| v28 → C+D, restart, then the v28 backup restored and upgraded again | v30, all C and D tables, rows kept, second start runs nothing |
| v28 → C (v29) → C+D | v29, then v30, rows kept |
| v28 → **D alone** (v30) → C+D | v30 stamped without 29. C's tables still appear, because the schema's `CREATE TABLE IF NOT EXISTS` runs at every open and C's step only checks them. A step that changed data would have been skipped silently. |

**Correction.** D is not renumbered. The coordinator's gap guard (PR 135) makes a build with 30 and without 29 refuse to migrate. D therefore merges after C, and D's migration tests are expected to fail on main with the guard until C is in. On the local C+D merge (conflicts in the TOC, migration lists, `ADDON_TABLES`, `SKIP_TABLES`, `broker_export` and methodology resolved by keeping both, with D's section renumbered 43), the full suites pass: addon OK, app 1,266 passed.

**Expected discoveries (D), 17-12:**
- "A later Data.lua generation will not always establish receipt identity": **confirmed** (above).
- "Some states can only be inferred conservatively": **confirmed**. Game stage 2 is inferred. App stages 1 and 2 are not visible. Stage 7 is late and is established only by exact identity.
- "Better provenance prevents unnecessary reloads and wrong claims": **partly**. Wrong claims are now prevented in code (tests). Fewer reloads can only be measured in game.

## PO decisions (16-12 19:04, PR 129 review §1 "D": approved)

Recorded as approved: Sync & health stays in both the game and the app, and the seven stages are kept (recorded in game memory, saved to disk, waiting for import, imported by the app, integrity checks performed, receipt published, receipt loaded by the addon). How PR 131 meets each requirement:

| Requirement | Where |
|---|---|
| Observed, inferred, unknown and unavailable are kept apart | `Sync.Stages()` (game) and `synchealth._stages` (app) label each stage. The game marks 2 *inferred* and 3 *not visible in game*. The app marks 1 and 2 *not visible to the app* and 7 *unknown* until the game reports it. |
| Integrity checks never equal test acceptance | Stage 5 is named "Integrity checks performed". Both views say "integrity checks are not test acceptance". Verdicts are C's. |
| Game view puts the next action first | `Sync.Lines()` line 2 is "Next: …" (the action of the most severe issue). The Overview adds a "Next:" line. |
| Desktop view shows detailed history | App page: stages table, import and publication history. |
| No real-time claim from an older Data.lua | "As of this load, not real time". The app's part carries the time the app observed it. |
| No reload advice while no new receipt exists | `records_waiting`, `buffer_filling` and `buffer_full` say to reload only after the app has published a new receipt. Tested by `StagesTest.test_no_reload_advice_while_no_new_receipt_exists`. |

The mockups 08a–08c predate the stages block and the "Next:" line. The implementation follows the decisions above.

## 0. Scientific front matter (§8)

**Current-state audit.** Before this delivery:

- The app kept only the *last* state of each SavedVariables file (`ev_file_state`, `tc_file_state`). It kept no history of imports, so "was it imported at 14:05 and failed at 14:10?" could not be answered.
- Nothing recorded when a receipt was written into Data.lua or which run revisions it listed. Receipt v2 (report 30 §14) existed, but the app could not tell whether a given run's receipt had been *published*.
- The game knew only what is in its own memory and in the last Data.lua it loaded. Each load writes a `receipt` tev record (B), but nobody read it back as proof of state 7.
- Status was spread over the Validation Center, the Test Center strip and `/pbf` chat lines. No single place told the player "what is waiting for what".
- Data.lua is written only after a price update or by *Send to addon*, so a receipt reaches the game with the next price update, not right after an import.

**Problem definition.** The player cannot tell whether evidence is in memory, saved, imported, checked, acknowledged or lost. They tend to reload "to make it sync", which does not help after the first save.

**Research questions.**
1. Which of the seven states can each side (game, app) observe, and when?
2. Which current "failures" are only pending work?
3. Can version and market mismatches be shown with one actionable line?
4. Which guarantees cannot be established because of how the client persists data?
5. What does truthful status cost (Data.lua size, constants, import time, Lua time)?

**Falsifiable hypotheses.**
- H1: at least two of the seven states look identical to the player today. *Falsified if* the existing UI already separates them.
- H2: a state-7 observation can be bound to a specific Data.lua generation. *Falsified if* the addon's receipt record cannot be matched to a publication.
- H3: the sync field adds under 5 % to Data.lua constants with 60 runs and 12 sessions. *Falsified by* measurement (§11).
- H4: the game can tell records still in memory from records that the app has already seen, without any new ack. *Falsified if* `seen` cannot be bound to the generation.

**Alternative explanations considered.** A record that "never arrives" may be a missing save (crash), a file the app could not read, an import that failed, a run that conflicts, or simply no price update since. Each has its own issue id, so the player is not told "sync failed" for what is really "waiting".

**Proposed solution.** §4.

**Acceptance criteria.**
- Each state 3–7 is shown with the time the app observed it, never as "live".
- Nothing in D removes a record from the buffer. Only receipt v2 does that, and it is unchanged.
- The `sync` field is strictly validated. If it is absent, newer, malformed or bound to another generation, it is ignored and the issue says so.
- Removing the `sync` block from Data.lua gives a byte-identical file to the one without D (golden test).
- Every issue says what, why, what it affects and what to do. Missing information, detected failure, pending work and success are distinct.

**Risk.** Medium-low. D is read-only towards evidence and does not touch pricing, posting, buying or the journal. The main risks are wording (players over-trusting "no problem detected") and Data.lua growth (§11).

**Tests.** §9 and §10. **Residual limitations.** §13.

## 1. Executive summary

D makes synchronization visible and truthful on both sides. The app now keeps a history of every evidence import and every receipt it writes (migration 30). From that history it shows, per Test Center run, when each step was observed: imported (4), checked (5), receipt published (6) and receipt loaded by the addon (7). A new app page, *Sync & health*, lists what needs the player, with an action for each. The app also writes a small `sync` field into Data.lua, bound to that file's generation. With it the addon's new *Sync & health* section (`/af sync`, Overview lines) can tell records still waiting from records the app has already seen. The receipt protocol is unchanged. No pricing, posting, buying or journal behaviour changed. Nothing has been tested in game.

## 2. Strategic objective

The player should know, without opening files, whether evidence and market data are current, saved, imported, acknowledged or unavailable, and what to do next. The status must never claim more than either side can establish.

## 3. Current-state findings

Who can observe each state (the core finding):

| # | State | Game sees | App sees | Notes |
|---|---|---|---|---|
| 1 | Recorded in game memory | yes | no | tev buffer |
| 2 | Saved to disk | **inferred only** | no (indistinguishable from 3) | The client saves on reload/logout/exit. The addon cannot read the file. A record is presumed saved once a later session started. |
| 3 | Waiting for import | no | yes | File mtime newer than the last import |
| 4 | Imported by the app | via `sync.installs.seen` (next Data.lua) | yes | import log |
| 5 | Integrity checks performed | via `runs` `ok`/`pN` | yes | "No problem detected" is not completeness (B P0-100b); never test acceptance |
| 6 | Receipt published | yes, when loaded | yes | publication log lists run revisions |
| 7 | Receipt loaded by the addon | yes (now) | **late**: only from the addon's next saved `receipt` record | bound to `generatedAt` |

Other findings:
- F-1 (H1 confirmed): to the player, states 2–6 all looked like "not acknowledged yet". Nothing separated "the app never saw it" from "the app saw it, no price update since".
- F-2: the receipt reaches the game only with the next Data.lua (price update or *Send to addon*). Reloading before that cannot change anything. Every waiting message now says so.
- F-3: an apparent failure was a real one. The SavedVariables parser turns an empty Lua table into a list, so `tc.defs = {}` made the whole Test Center section "malformed" and blocked imports. Found by D while testing; fixed by the coordinator in `c1733bf` (credited "found by 10G.2-D").
- F-4: no version/layout check spanned app and addon. Now the app writes `compat` (minimum addon version, Test Center layout, receipt version) and both sides report a mismatch as an error with the fix ("update Price Broker", "update the app").
- F-5: market identity. A freshness stamp (`generatedAt`) proves which Data.lua was loaded. It does not prove that the inputs were the player's current market. The addon reports `market_missing` when the loaded data has no entry for the character's market, and the app lists the houses whose scans it has.

## 4. Implemented solution

**App (`synchealth.py`)**
- `record_import` writes one row per check of a SavedVariables file: outcome (ok, read_error, missing, failed), counts, runs, installs. A repeated identical read error is not duplicated.
- `record_publication` writes one row per Data.lua write (ok or failed) with the receipt it carried and its SHA-256. It never raises. If the connection is read-only (*Send to addon*), it opens a writable connection.
- `run_states` computes states 4–7 per run with the time each was observed.
- `report` builds the issue list (ids: `file_unreadable`, `import_failed`, `import_waiting`, `receipt_not_published`, `publication_failed`, `conflicts`, `rejected`, `buffer_filling`, `mismatch`, `receipt_unreadable`, `version`, `scan_incomplete`, `journal_conflicts`), sorted by severity. Each issue has what, why, affects, action and checked_at.
- `for_game` / `sync_lua` write the `sync` field.
- `prune` keeps 90 days but always the newest row per file and the newest successful publication.

**App page *Sync & health*** (footer, after Validation): *What needs you*, saved files, receipt, runs (4–7), import and publication history, Scanner, Decision Journal, versions.

**Addon (`SyncUI.lua`, section *Sync & health*, order 20)**
- `Sync.Read` validates the field strictly. Bad installs are rejected one by one, not the whole field.
- `Sync.Records` counts records in memory, waiting, already seen by the app but not yet acknowledged, missing (the app's file is newer than the save, but the record is not in it), received and mismatched.
- `Sync.Issues` / `Summary` / `Lines` / `Show`; Overview lines via `AF.AddOverviewLines("sync", …)`; `/af sync` via `AF.RegisterCommand`.
- Status uses `ns.Style` marks: `[OK] Ready`, `[...] Waiting`, `[!] Attention`, `[X] Blocked`, `[?] Unknown`. Colour is never the only signal.

## 5. Architectural changes

- New module `SyncUI.lua` (D-owned), loaded last in the TOC. It only reads `PriceBrokerForeverDB.tc` and the loaded app data and never writes either.
- Uses the shell hooks from PR 129. The earlier wrappers around `AF.OverviewLines`/`AF.Slash` were removed at the coordinator's request.
- `addon/tests/test_test_center.py` (coordinator-owned): the shell tests used `sync` as an example id/word, which now collides with D's real registration. They use `demo` instead. No assertion changed.
- New app module `synchealth.py` and page `page_synchealth.py`. `freshness.SCREEN_INPUTS["synchealth"] = ("addon", "stats")`.

## 6. Data-contract changes

- **Migration 30** (additive): `sync_import_log`, `sync_publish_log`, both in `ADDON_TABLES` (addon.db). C holds 29. Lists in `test_auction_ids.py` and `test_mail_results.py` jump 28 → 30 and will need 29 added when C lands (mechanical).
- **Data.lua**: new field `sync = { v = 1, gen, app, compat{addonMin, tcLayout, receipt}, limits{dataOldHours, bufferWarn}, installs{<install>: {importedAt, fileSha (16 hex), fileAt, seen{<session>: maxSeq}, runs{<id>: "rev:ok|pN" + optional "vM"}}}, scanner{<house>: {scanAt, status, count, stored, importedAt}}, journal{<install>: lastImport} }`. It is appended after `receipt`. `gen` must equal `generatedAt`, or the field is ignored. The number of runs and sessions is capped (60 and 12).
- **Receipt v2: unchanged.** `seen` is information only. It never removes a record, and only the receipt's exact-seq + hash acknowledgement does.
- Settings (group *work*): `sync_import_wait_minutes` (15), `sync_receipt_wait_hours` (3), `sync_data_old_hours` (24), `sync_buffer_warn_share` (75 %). They are display thresholds only.

## 7. UX changes

Mockups (PROTOTYPE, not in-game screenshots), `docs/audit/ux/d/`:
- `08a_sync_health_game.png`: addon section, normal and waiting.
- `08b_sync_health_app.png`: app page.
- `08c_sync_states.png`: normal, pending evidence, stale data, failed import, missing file, incompatible versions, market mismatch, receipt mismatch, Scanner data pending import.

Wording rules: every step shows the time it was observed ("as of this load", "seen 14:05"). "Waiting" is info (blue), not a warning. No message says or implies that a reload completes sync. The ok line ends "no problem detected is not proof that every record arrived". The Scanner state shows the app's last import of each house. F3 owns the Scanner's own sync wording. D does not edit Scanner files.

## 8. Evidence supporting the implementation

- State-transition tests run the real import (`testcenter.import_saved_file`) and the real export (`broker_export.export`) on a temporary database. They show 4 → 6 → 7 with the observed times, and that an older generation's receipt record is not state 7.
- The addon tests load the field produced by the app's own `sync_lua`, so both sides are tested against one format.
- Golden equivalence: `to_lua` with the `sync` block removed is byte-identical to `to_lua` without it, and the receipt is unchanged.

## 9. Regression tests

- `downloader/tests/test_synchealth.py` (15): migration 30, states 4–7, older generation, later revision, waiting/missing file, failure and retry, receipt_not_published info → warning, failed write recorded, read-only connection recorded, conflicts/versions, Lua parses and is bound to the generation, golden equivalence, empty database, prune, `ownresults.check` writes history.
- `addon/tests/test_sync_ui.py` (19): no field / absent / newer / malformed / other generation; records in memory, waiting, seen, missing, mismatched; version and layout errors; data old; market missing; buffer filling/full; **safety: no test sees a record leave the buffer because of `sync`**.
- `tests/test_gui.py`: the page shows states and actions.
- `flag_off_scenario.py` skips the two log tables. The flag-off golden digests are unchanged.

Results at `47bd85a`: addon 466 OK, app 1,225 passed, ruff clean, mypy clean.

## 10. Integration tests

- Rebased on PR 129's head (shell + design system + E/C test fixes): all suites green, as above.
- **Still to do:** the rebased combination with C (migration 29) and E/F once they exist. The migration-list tests will flag the 29 gap mechanically.

## 11. Performance measurements

Measured off-line with 1,812 tev records, 60 runs and 12 sessions (`/tmp` scripts; numbers from one desktop-class container run):

| Measure | Value |
|---|---|
| Test Center import (existing B code, for scale) | 33 ms |
| `record_import` | 0.25 ms per check |
| `for_game` | 8 ms |
| `report` (app page) | 9 ms |
| Data.lua growth from `sync` | +2,039 bytes (60 runs, 12 sessions) |
| Data.lua constants | +37 (410 → 447 in the test file; limit 262,143) |
| Publication log | ~1.2 KB per publication (receipt JSON). With hourly price updates for 90 days, about 2.6 MB in addon.db. |
| Import log | about 100 bytes per check. Every 5 minutes for 90 days is about 26,000 rows, a few MB. |
| Addon `Sync.Lines()` on a full 2,000-record buffer (lupa) | 13 ms per call; `Summary()` 7 ms |
| Lua heap in the test harness | 1.4 MB total (not a game measure) |

H3 is confirmed for the test file. Real Data.lua is larger (14,805 constants per report 30), so the relative growth is smaller.

`Sync.Lines`/`Summary` run only when the section, the Overview or `/af sync` is shown. There is no OnUpdate and no event handler, so normal trading is not touched. Each call scans the buffer once (O(n)). Real in-game time, memory and frame cost are **not measured**: lupa on a server CPU is not the WoW client.

## 12. Expected discoveries and actual findings

| Expected (§22) | Result |
|---|---|
| Several states are indistinguishable to the player | **Confirmed** (F-1). Even with D, state 2 is only inferred and 3 is invisible in game. |
| Some apparent failures are merely pending imports | **Confirmed, with a counter-example.** "Not acknowledged" was mostly "no price update yet". But the `defs = {}` "malformed" section was a real bug (F-3). |
| Better feedback will reduce unnecessary reloads | **Not testable off-line.** The messages now say when a reload does not help. Whether players reload less can only be measured in game (§56). |
| Version and market mismatches can be made easier to diagnose | **Partly confirmed.** Versions: yes, one error line with the fix. Market: the addon can say "no data for this market". It cannot prove the data came from the right inputs (F-5). |
| Some guarantees cannot be established because of the client's persistence model | **Confirmed.** See §13. |

## 13. Remaining limitations

- State 2 is inferred: the addon cannot read its own SavedVariables. A crash before the save loses records with no trace, and the app sees them only as `records_missing` later.
- State 7 is late: the app learns that the addon loaded a receipt only from the next saved file.
- Receipt and `sync` reach the game only with the next Data.lua (price update or *Send to addon*).
- `TC.Hash` is not cryptographic (unchanged from B). The SHA-256 in the publication log is the app's own record and is not checked by the game.
- Restoring a backup of addon.db rewinds both logs. Rows then look older than the files. A restore is detected as "waiting" or "missing", not explained.
- `seen` is per session max seq: a gap inside a session is not visible in game; the app's import catches it.
- Scanner status uses the app's last import per house (`addon_scans`). In-game Scanner state belongs to F3.
- The thresholds are display defaults, not measured values.

## 14. In-game acceptance plan

After merge and deployment, within the PO's order (TC-01, TC-04, TC-02, TC-03, TC-05), as part of TC-05 (evidence and receipt round trip):
1. Fresh load with no Data.lua update: *Sync & health* shows records "waiting". It says a reload does not help before the next price update.
2. `/reload`, then let the app import (≤ 5 min): the app page shows state 4 with the time.
3. Price update or *Send to addon*: the app shows state 6. In game after `/reload`, the records are acknowledged and state 7 shows "as of this load".
4. Next import: the app shows state 7 with the load time.
5. Negative checks: old Price Broker (version error), app data older than 24 h (data old), character on another market (market missing).
6. Check: no pricing, posting or buy change; panel does not cover protected buttons; Overview lines readable at the real UI scale.

Record: UI scale, other addons, times, screenshots. Nothing here is operational validation until the PO runs it.

## 15. Deployment and rollback

- Back up history.db/addon.db (verify it can be opened) before migration 30.
- Migration 30 only adds tables. Rolling back the app leaves two unused tables. An older app ignores them.
- An older addon ignores the `sync` field (unknown key). A newer field (`v` > 1) is shown as "newer than this Price Broker understands" and ignored.
- No addon version bump in D. The coordinator sets the release version.

## 16. What has not changed

- Receipt v2 protocol, ack rule (exact seq + content hash), tev buffer bounds and eviction rules.
- Pricing, selling recommendations, durations, probabilities, D1 (neutral), D4 (disabled), experimental corrections (inactive).
- Posting, buying, purchase caps, UNKNOWN lock, journal semantics.
- Sell, Buy and Scanner layouts and files (UI.lua, Buy.lua, Card.lua, Scanner addon).
- Test Center run semantics. D does not accept, pass or verdict any test.
- Raw evidence: nothing is deleted or rewritten by D. Only D's own logs are pruned.

## Commits

- `f8af135` sync and system health (app history, sync field, page, SyncUI.lua)
- `2b3d6f5` shell hooks and Style tokens, methodology section 43, page test
- `47bd85a` PROTOTYPE mockups for the sync states
- Builds on PR 129 (`c1733bf` defs fix found by D, `40b862f` shell, `9c9fc12`, `a2549f5`, `4821686`, `10b9c02`)
