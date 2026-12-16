# 30 — 10G.2-B Guided Test Center MVP: implementation report

Delivery B of 10G.2 (design: report 27 §8 and §17, which prevails; branch plan: report 29). Price Broker Forever **2.11.0**, app database **migration 28**. One pull request, as the Product Owner chose on 16-12-2026.

**Status: implemented and tested off-line only.** No in-game test of this delivery has been executed. Nothing here is operationally validated, and completing a test's steps never passes a test. The PR stays unmerged until an independent review and the Product Owner's explicit approval.

**Revision 2 (16-12-2026):** the independent review of PR 126 (findings P0-96 to P1-101) is answered in §13. The sections below describe revision 2; where §13 and an earlier wording differ, §13 prevails.

**Revision 3 (16-12-2026):** the final review (P0-100b, P1-101b, P0-98b) is answered in §14, which prevails over §13 and earlier sections where they differ. In particular the app no longer has a `coverage_established` indicator.

## 1. What was asked and where it is

| Priority (Product Owner, 16-12) | Where |
|---|---|
| First visible in-game UX changes | Sell / Buy tabs, AF button, Auction Forever window (§2) |
| Auction Forever window | `AFWindow.lua` (§2) |
| Guided Test Center | `TestCenter.lua` (engine), `TestUI.lua` (Tests page, panel) (§3) |
| Compact, collapsible and detachable test panel | `TestUI.lua` panel (§2.3) |
| Versioned test catalog | `docs/audit/tests/catalog.json`, `testcatalog.py` (§3.1) |
| Live prerequisites | `TestCenter.CHECKS`, origins (§3.3) |
| Stable test run and evidence identities | run `install:session:r<n>`, record `install|session|seq` (§3.4) |
| Persistent checkpoints | the newest 8 per run, lossless, at each finished step and reload; older ones counted (§3.5, §13.1) |
| Pause/resume and expected reload handling | run states and reload rules (§3.5) |
| Dedicated bounded test evidence buffer | `PriceBrokerForeverDB.tc.tev`, 2,000 records (§3.6) |
| Minimum reliable acknowledgement | Data.lua `receipt`: exact identity **and content hash** per record, per install (§4.3, §13.2) |
| No silent eviction of unacknowledged evidence | only acknowledged records leave; full buffer stops detail capture (§3.6) |
| The addon captures evidence, never approves | no verdict anywhere; steps done ≠ pass (§3.8) |
| Economics and posting/buying safety unchanged | §7 |

## 2. What changes in the game (visible)

### 2.1 Tabs

The auction house tabs are now **Sell** and **Buy** (they were "Price Broker" and "Broker Buy"). The frame names do not change (`PriceBrokerForeverTab`, `PriceBrokerForeverBuyTab`), so other addons and macros that refer to them keep working. If, in real play, the short names are mistaken for Blizzard's tabs or another addon's (report 27 §17.1), the fallback is **AF Sell / AF Buy**: `/af tabs af`, or Settings in the Auction Forever window. The test **TC-01** in the catalog asks the player exactly this.

### 2.2 The Auction Forever window

A movable window (closed with Esc), opened by:

* `/af` or `/auctionforever` (`/af tests`, `/af diag`, `/af settings`, `/af panel`, `/af test status`);
* a small **AF** button at the top right of the auction house window;
* Options › AddOns › Auction Forever (only where the client offers `Settings.RegisterCanvasLayoutCategory`; otherwise skipped without error).

Pages:

* **Overview:** version, age and market of the app's prices, the tab names and selling settings, the prepared test session, open runs, the evidence state, the receipt, the next test that can start now, the journal and the event trace, and a reminder that the game saves only at a reload or logout.
* **Tests:** §2.4.
* **Diagnostics:** `/pbf diag` and the Test Center status, read-only. Controls that change state (trace on/off, resolve a purchase) stay `/pbf` commands until delivery E, as the branch plan says.
* **Settings:** settings registered with `ns.SettingsRegistry.Register`. B registers only the tab names; delivery E adds the rest from its own file.

Later deliveries plug in without editing this file: `ns.AF.RegisterSection`, `ns.SettingsRegistry.Register`, `ns.DataExt.On(field, fn)` (report 29 §2).

### 2.3 The test panel

The panel follows the run in progress, as in mockup `ux/07_test_panel_compact.png`:

* title (test and step), the step text, its reload rule ("Do not reload or log out during this step", "A reload is allowed", "A reload is part of this step"), "Recording." while capture is on, and the evidence line (§5);
* buttons **Done**, **Pause/Resume**, **Mark**, **Shot** (screenshot), **Save evidence (Reload UI)** (with the tooltip of report 27 §17.6), **Stop**;
* after the last step, the test's questions with **As expected / Not as expected / Unsure**, then **Finish**;
* **collapse** to its title strip, **detach** (then it can be dragged; the position is kept), **x** hides it for this session (`/af panel` shows it again).

Docked, it sits **outside the auction house frame, to its left** (`TOPRIGHT` of the panel on `TOPLEFT` of the auction house), so it never covers Post, Buy or Confirm. It is clamped to the screen and parented to the game's main frame, so it stays visible at a vendor or the mailbox.

**Save evidence** is disabled inside a step that does not allow a reload, with the reason in its tooltip: pause first, or finish the step.

### 2.4 The Tests page

The prepared session (§4.2) as a list, each test with its state: ready, blocked, or the state of its run. The detail shows:

* type, effort, gold at risk, "needs another player", "cannot be finished in one session", risk;
* each prerequisite marked OK / NO / ?, with its origin and why it fails;
* the steps with their reload rule and waits;
* the questions that will be asked;
* a reminder that doing the steps never passes the test.

"You said" prerequisites have a check box ("I confirm: …").

Buttons:

* **Start**, disabled with the reason ("Cannot start: …");
* **Resume**;
* **Run next compatible test**: the first test of the session that can start now;
* **Ad-hoc run**, with a title the player types; it yields evidence but can never be passed;
* **Save evidence (Reload UI)**.

## 3. The Test Center as built

### 3.1 Catalog

`docs/audit/tests/catalog.json`, catalog version `2026.12.16-1`, sha256 `70eb5647…` (16 tests):

* **New tests that accept this delivery:**
  * TC-01 tab names (visual)
  * TC-02 run across an expected reload
  * TC-03 interruption by a reload that a step does not allow
  * TC-04 panel collapse, detach and placement (visual)
  * TC-05 receipt round trip
* **Pending tests of the journal plan:** J-14, S-10, S-16, J-17, J-15, J-16, J-10, J-20.
* **Other pending tests:** B-05 (needs a second player), I-04 (across logout, measured by the app), RESTORE (desktop only).

`testcatalog.validate` is strict. It refuses:

* an unknown type, check, capture family, field or origin;
* texts with a tab, a new line or "|";
* a waiting step that captures anything or forbids a reload;
* more than 8 steps;
* conflicts with unknown tests;
* an external-participant test without `needsOtherPlayer`.

Assertions are only named (for example `tc.checkpoint_at_expected_reload`); they are implemented in 10G.2-C.

The Windows app is one file without the docs folder, so the exact text is embedded in `testcatalog_data.py` (`python -m auction_forever.testcatalog --embed`). A test keeps the two byte-identical.

Execution types (report 27 §17.3, plus `manual_visual` for §17.7): `immediate`, `multi_step`, `reload_expected`, `across_logout`, `across_characters`, `wait_event`, `wait_maturity`, `desktop_only`, `external_participant`, `manual_visual`. Only `across_logout` and `desktop_only` are never sent to the game.

### 3.2 Packing

One string per test (one Lua constant). It holds tab-separated lines:

* `T`: the test;
* `P`: each prerequisite, with the planning result and time for the app's checks;
* `S`: each step: reload rule, capture families, legacy-trace flag, wait;
* `O`: each question;
* `A`: each assertion name;
* `R`: the risk.

The Lua parser (`TestCenter.ParseTest`) rejects malformed tests: it counts them, never guesses. The addon tests pack the catalog with the app's own `testcatalog.pack`, so both sides are tested on the same format.

### 3.3 Prerequisites and their origin (report 27 §17.4)

| Origin | Label in game | How |
|---|---|---|
| game | "checked now" | rechecked whenever the page refreshes and again at Start: `ah_open`, `merchant_open`, `mailbox_open`, `app_data`, `app_data_age_max_h`, `addon_version_min`, `journal_capture_on`, `item_in_bags`, `gold_min`, `no_open_purchase`, `key_not_seen_7d` |
| app | "at planning HH:MM" | `item_in_last_import` (any character's bags in the last import), frozen when the session was prepared; informational only, never blocks a start (it may be old) |
| player | "you said" | check box; recorded as a statement (`said` record), never as an observed fact |
| none | "not verifiable" | never counted as satisfied |

Notes on the checks:

* **`key_not_seen_7d`** reads the journal's open and closed keys. Its failure text says "in the last 7 days": an older history cannot be checked, so the check never claims that an item was "never looked at".
* **Conflicts** are symmetric. The app refuses to prepare conflicting tests together, and the game refuses to start a test while a conflicting run is open.
* **One running run at a time.** Others can be paused or waiting.

### 3.4 Identities

* **Install:** the decision journal's install id (`dj.install`), so test evidence and journal records share one identity scope (report 27 §17.5: identity before time). The Test Center has its own id only if the journal has none.
* **Session:** the journal's session of this load.
* **Run:** `install:session:r<n>`, fixed when the run starts and kept across reloads, logouts and characters.
* **Record:** `install|session|seq`; seq grows by one per record within the session, from 1.

### 3.5 Run lifecycle

States: `running ⇄ paused`, `waiting_event`, `waiting_maturity`, `interrupted`, and the terminal states `done` (steps done), `expired` and `abandoned`.

* `prepared` / `ready` / `blocked` are states of a test before a run exists.
* `evaluating` belongs to the app (10G.2-C).
* A step with a `wait` puts the run in the matching waiting state, with no capture.

At each load (the moment the game wrote the saved file), every open run gets a `session` record and `reloads + 1`. Then:

| Run state, step rule | What happens |
|---|---|
| deadline passed | `expired`, trace put back |
| running, reload **expected** | checkpoint `expected_reload`, the step is done, next step |
| running, reload **allowed** | checkpoint `reload`, same step |
| running, reload **not allowed** | `interrupted` (reason recorded), trace put back; **Resume** continues the same step if the test is resumable |
| paused / waiting | `reload_seen` only |

Whether the load was a reload or a new login is recorded afterwards from `PLAYER_ENTERING_WORLD` (`load_kind`); a new login where a reload was expected is a deviation (§13.3). A step that ends with a reload is finished only by the reload, never by Done; a maturity wait only after its `minHours` by the game's clock; an awaited event by "It happened", recorded as the player's statement.

**Checkpoints:** written at every finished step and every expected or allowed reload. Each holds step, time, session, the seq of its record and the kind (`step`, `expected_reload`, `reload`). The run keeps the newest 8, without loss; older ones are counted in `cpdrop` (every checkpoint is also a record of the buffer).

### 3.6 Evidence buffer (report 27 §17.2)

* **Where:** `PriceBrokerForeverDB.tc.tev`, apart from `eventTrace` and `buyTrace`, which are not enlarged and not otherwise touched.
* **Record format:** `install|session|seq|run|kind|at|t|payload`. The payload is a list of values separated by commas, percent-encoded without loss (`%`, `,`, `|`, `;` and control characters). Only captured, descriptive values are bounded: at most 120 bytes, cut at a whole UTF-8 character and marked `%T`; `%Z` is a missing value, `%U<type>` a value of a type that is not kept, `%M<n>` says n more values were dropped (an event keeps 8).
* **Kinds:** `run_start`, `prereq`, `said`, `prereq_check`, `step`, `step_done`, `checkpoint`, `capture_on`, `capture_off`, `ev`, `call`, `buy`, `mark`, `screenshot`, `observation`, `observing`, `answers_missing`, `pause`, `resume`, `save_requested`, `reload_seen`, `session`, `load_kind`, `character_change`, `interrupted`, `deviation`, `expired`, `abandoned`, `stop`, `overflow`, `trace_on`, `restored`, `restore_conflict`, `capture_error`, `error`, `receipt`, `run_unreadable`.
* **Capture families:**
  * `ah`: the diagnostics' auction house events;
  * `calls`: the game's post, buy, bid and cancel functions, watched with `hooksecurefunc`;
  * `buy`: Broker Buy's own steps, through a `BUY_TRACE` callback added to `Buy.Trace`;
  * `merchant`, `bags`, `mail`;
  * `spell`: the player's casts only;
  * `money`.

  Only the families of the current step are recorded, and only while the run is running.
* **Bound:** at most 2,000 records wait for the app. Detail records (`ev`, `call`, `buy`) stop at 1,950: the run then gets one `overflow` record and counts what it did not capture (`run.overflow`). The last 50 places are kept for control records (steps, checkpoints, stop). A control record that still does not fit is counted in `run.lost`. Nothing is ever removed to make room. Starting a new run is refused while the buffer is full; the reason says to save and let the app import.
* **Removal:** a record leaves only at a load, when the Data.lua receipt lists its exact install, session and seq **and** the content hash of exactly that record (§4.3, §13.2).
* **Event trace:** a step with `legacyTrace` switches the old event trace on, records `trace_on`, and switches it off again when that step's capture ends (`restored`). If the player switched it off by hand meanwhile, it writes `restore_conflict` and changes nothing. An interrupted or expired run puts it back at the next load.
* **Markers:** Start and stop (or abandon, expire) write `tc start|stop <run> <test>` markers into both legacy rings, through `ns.Mark`, the same path as `/pbf mark`. The app counts marks once, from `buyTrace`, as 10G.2-A requires. The panel's Mark button writes only to the run's own evidence.

### 3.7 Run records

`PriceBrokerForeverDB.tc.runs`: one string per run, layout 2, 30 losslessly encoded fields: layout, id, test, test version, **test definition hash**, catalog sha, state, step, revision, times, character, market, `generatedAt` of the loaded Data.lua, trace flag, reloads, overflow, lost, **capture errors**, deadline, pending save, ad-hoc, reason, title (ad-hoc, at most 60 bytes), checkpoints, **checkpoints dropped**, **answers**, **deviations**, **step start**, **capture coverage**. Any change of contents raises the revision (one revision, one content). The id, test, version, definition hash, catalog sha, start, character, market, Data.lua time, deadline, ad-hoc flag and title never change after the start.

`PriceBrokerForeverDB.tc.defs`: the exact packed definition each kept run started with, by its content hash. A run follows that definition even when the app prepares a changed one; without it, it cannot resume.

At most 60 runs are kept. A run is removed only past that cap, only when it is finished, and only when the receipt holds its current revision with the hash of exactly its text. An open or unacknowledged run is never removed: a new run is then refused instead.

### 3.8 What the addon never does

It never posts, buys, bids, cancels, changes a price or a setting other than the event trace switch of §3.6. It records no verdict. "Steps done" (`done`) is an execution state only. The questions are recorded as statements of the player.

## 4. App side

### 4.1 Import (`testcenter.py`, migration 28)

Migration 28 is additive. It adds eight empty tables to addon.db:

* `tc_event`: records keyed by install, session, seq, with decoded values, their flags (cut, unsupported, dropped) and content hash;
* `tc_run`: the latest revision of each run;
* `tc_run_rev`: every revision seen;
* `tc_def`: the test definitions runs started with, by content hash;
* `tc_conflict` (records, run revisions, contradictory run metadata, definitions; with the run concerned);
* `tc_rejected`;
* `tc_file_state`: the processing state per saved file;
* `tc_plan`: the prepared sessions.

How a saved file is imported:

* The import runs next to the 10G.2-A evidence import, with its own processing state, savepoint and retry (at most 3 attempts per file version). A failure never stops the other imports.
* It is idempotent: the same identity with the same content is a duplicate.
* The same identity with other content is a **conflict**: it is kept apart, the first stored content is never replaced, and the record is never acknowledged.
* Strict contract (§13.6): malformed records, run strings and definitions, unknown kinds, non-whole or non-finite numbers are rejected with the reason, the file and the array position. A missing `tc` part (`absent`) and an unreadable one (`malformed`) are told apart. Read failures and missing files are recorded as for 10G.2-A (P0-91b).
* Sequence gaps per session are reported.

### 4.2 Session preparation

Validation Center › **Prepare test session** lists the in-game tests of the catalog with effort, gold at risk, "needs another player" and "more than one session", and the conflicts in the tooltip.

* The app refuses unknown tests, tests with nothing to do in the game, and conflicting pairs.
* It runs its planning checks now and stores the session in `tc_plan`.
* The newest session goes to the game in the next Data.lua (`tests = { catalogVersion, catalogSha, preparedAt, plan = { … } }`).
* A session prepared with another catalog version is not sent; the page says to prepare it again.

This is the only thing the Validation Center writes.

### 4.3 Receipt (report 27 §17.6, minimum version)

`receipt = { v = 2, installs = { [install] = { fileSha, importedAt, tev = { [session] = "1-57:<57 hashes>;59-59:<hash>" }, runs = { [runId] = "rev:hash" } } } }` in Data.lua (revision 2, §13.2).

* **Content:** per install, from the newest successfully read file that held that install: each record of that file the app stored with the same content, as its seq and 8-digit content hash; each run revision likewise. Records and runs with a conflict are left out. No time window.
* **Several installs:** up to 8, each from its own newest file; a newer file without Test Center records, or of another account, never hides one.
* **In the game:** a record leaves only if identity and hash match; a match of identity with another hash keeps the record and is counted and shown. A malformed receipt, or the malformed entry of one install, removes nothing. Each load writes a `receipt` record with what it did and the file and Data.lua it came from.

### 4.4 Validation Center

A new section, **Guided Test Center**, shows:

* the catalog and the prepared session;
* per saved file, the import state;
* records, conflicts, unreadable records, and sessions with missing records;
* what the receipt holds;
* a table of runs: execution state, step, character, records, checkpoints, and the evidence problems found ("not finished", "N detail records not captured", "conflicting revision").

"No problem found" is labelled "not a verdict". The summary's problem list includes gaps, conflicts and unreadable records. Methodology section 41 describes all of this, and `docs/methodology.md` is regenerated.

## 5. Synchronization as the player sees it

The panel, the Tests page and the Overview show, per run and in total:

* **"Recorded - not saved yet (n)"**: records of this session (state 1 of report 27 §17.2);
* **"Saved - waiting for the app (n)"**: records of an earlier session not acknowledged yet (state 2, inferred from the reload);
* **"Received by the app (n)"**: records acknowledged at this load (state 7).

The receipt line says when the app imported and which Data.lua brought it. States 3–6 (waiting for import, imported, verified, receipt published) are only visible in the app. Their detailed history is delivery D.

## 6. Measurements

| What | Result |
|---|---|
| Test Center part at its worst case, revision 2 (60 runs × 8 complete checkpoints, title at its limit, answers, coverage notes, 60 kept definitions of the longest test, buffer full: 1,958 records), serialized as the game does, counted with the app's `luacheck` (`docs/audit/evidence/10g2b_budget.py`) | **2,147 constants, 391 KB** (revision 1: 2,022 constants, 308 KB; estimate in 27 §17.2: 2,540 constants) |
| Same, every captured event with 8 values at the 120-byte limit (`--max-values`, the byte worst case) | 2,147 constants, **1.97 MB** |
| Real `PriceBrokerForever.lua` (read-only copy, 16-12 15:58 save, 1.8 MB) | 12,660 constants |
| Real file + the full Test Center part, as one file | **14,805 constants**, 2.2 MB (3.8 MB with `--max-values`) |
| Worst case also with a full decision journal (+3,611 constants, measured in PR 6) | about 18,400 constants; project limit 150,000, Lua limit 262,143 |
| App import of a full buffer, revision 2 (1,958 records, 60 runs, 61 definitions, strict parsing and content hashes) | 79 ms; the same file again 71 ms (all duplicates); receipt 5.8 ms, 19 KB in Data.lua (revision 1: 20 ms, 10 ms, 1.6 ms, 2.6 KB) |
| App import of the real file (no `tc` yet) | ok, 0 records, 1.9 ms |

The 44 records of the reserve that this measurement did not fill add at most 44 constants.

## 7. Safety: what did not change

* **Economics:** no change to prices, recommendations, the wall rule, gear, D1 (neutral) or D4 (disabled). `test_flag_off_equivalence` and `test_d1_safety` still pass. The Test Center tables are added to the list of tables that no statistic or export reads.
* **Posting and buying:** no change to the post or buy code.
* **Lines changed in shared files:**
  * `Buy.lua`: the tab label, and one `ns.Fire("BUY_TRACE", ev, row)` line in `Buy.Trace`.
  * `UI.lua`: the tab label.
  * `Core.lua`:
    * `ns.Mark`, shared by `/pbf mark` with the same behaviour;
    * the defaults `tabLabels` and `testPanel`;
    * the status line that names the tabs and `/af`;
    * `ns.RegisterEvent` now returns whether the game accepted the event (revision 2, §13.5); callers that ignore it behave as before.
  * `.toc`: version 2.11.0 and the three new files.
* **Tests that prove the Test Center makes no game action:** several, including the full-buffer test and the panel test, check that no post, confirm or purchase call was made.
* **Journal:** its contract, records and semantics are unchanged. The Test Center only reads `dj.install`, `dj.open` and `dj.closed`.

## 8. Tests

* **Revision 2:** see §13.8 (addon 426 tests, app 1,200).
* **Addon (revision 1):** 39 new (`addon/tests/test_test_center.py`): catalog parsing and identity; start, prerequisites and blocking; capture per family; expected, allowed and not-allowed reloads; pause and resume across a reload; questions and finish; expiry; conflicts; one running run; "you said"; the bounded 7-day check; the informational planning check; trace switch, restore and conflict; full buffer; receipt (exact, another install, records of this session, pruning of runs); window, slash, tabs, AF button, Tests page; DataExt errors; panel placement, collapse, detach, answers, and staying after the auction house closes. All 390 addon tests pass.
* **App:** 19 new (`downloader/tests/test_testcenter.py`): catalog identity and strict validation, packing, conflicts, preparation, the plan in Data.lua, import (identity, idempotency, conflicts, rejections, revisions, gaps, failure and retry), the receipt, migration 28, the Validation Center. It includes an **end-to-end test** with the real addon code: run → saved file → the app's reader → import → receipt in Data.lua → reload → exactly the saved records leave the buffer and the run is at its next step. All 1,186 app tests pass; ruff and mypy are clean.
* **Dialog:** the session-preparation dialog was exercised off-screen. It refuses J-14 with J-20 and stores TC-01, TC-02, J-14.

## 9. Limits and what is not in B

* **No in-game execution yet.** The window and panel layout, and templates new to this addon (`UIPanelScrollFrameTemplate`, `UIPanelCloseButton`), are untested in the Forever client. The tab names need the TC-01 check in real play.
* **No technical result.** Assertions, verdicts, the six dimensions, evidence packages, the contamination classes and the preregistration update are delivery C. Until C, runs have execution and evidence state only.
* **Temporary settings other than the event trace** (report 27 §17.4) are not implemented; no catalog test needs one yet.
* **Substitutes** ("any cheap commodity") are not implemented. Catalog prerequisites name one item, and the text says "or another …" where the plan allows it.
* **A crash or power loss** before the game writes the file loses the records since the last write, with no trace. The app can only see a run with a start and no later record.
* **Receipt hash** is a content check (8 hex digits, a polynomial hash modulo a prime below 2^32), not a cryptographic one (§13.2).
* **Mockups:** none was added. The panel follows `ux/07`. The mockups that report 27 §17.9 still requires (evidence waiting for synchronization; independent review and acceptance) belong to D and C.
* **Data.lua:** the session reaches the game only with the next price file and a `/reload`, like the prices.

## 10. Before using it (deployment, not part of the merge)

The deployment checklist of report 28 §12 applies, with migration 28 instead of 27:

1. Verify a recoverable backup.
2. Record the schema version and counts.
3. Update the app (migrations 27 and 28 run).
4. Check integrity.
5. Confirm that the evidence import works and that the Validation Center loads.
6. Install Price Broker Forever 2.11.0.
7. In the app, prepare a session (for example TC-01 … TC-05).
8. Send the prices to the addon, then `/reload`.

Merging is not deployment acceptance. No destructive test is done on the live database.

## 11. In-game acceptance of this delivery (proposed order)

1. **TC-01:** tab names.
2. **TC-04:** the panel's placement, collapse and detach.
3. **TC-02:** guided run across an expected reload.
4. **TC-03:** interruption and resume.
5. **TC-05:** receipt round trip; needs one app import and one more reload.

Within these, as the review asks: the AH window placement at the player's real UI scale; other installed addons; panel access at a vendor and a mailbox; no protected action button covered; long instructions and several prerequisite check boxes; evidence visible after a reload; the distinction between recorded, saved, imported and acknowledged; no change in pricing, posting or buying. A clamped frame is not proof of no overlap, and mock or off-line GUI results are not Forever compatibility evidence.

The journal tests can follow in later sessions; J-20 never shares a session with the others.

## 12. Expected discoveries (to be tested, not assumed)

* The panel's docked position may need adjusting at some UI scales or with other addons' frames.
* Some events may be too frequent for the 2,000-record buffer in a long step (for example browse results). If so, the overflow count will show it, and the catalog should narrow that step's capture.
* The short tab names may or may not be clear next to Auctionator and TSM (TC-01).
* Players may type `/reload` instead of pressing Save evidence; the run treats both the same.

## 13. Independent review of PR 126 (16-12-2026): answers per finding

The review (commit bc48be8, report 30, branch plan 29, the Lua and Python code, the catalog, migration and tests) approved the architecture and the UX direction and did not authorize the merge. Each finding is answered below with: verdict, code evidence (at bc48be8), reproduction, minimal correction, regression tests and residual limitations. All six are **confirmed**. Nothing in this revision changes prices, economic policy, models, corrections, D1, D4, the journal's contract or the purchase and posting code. No verdict engine was added (delivery C).

### 13.1 P0-96 — Checkpoint serialization truncation: confirmed

* **Evidence.** `Enc()` cut every value to 120 characters and appended "~"; `RunText()` passed the joined checkpoint field (`cps`, joined with ";") through `Enc()`; `Checkpoint()` overwrote the eighth checkpoint when more came.
* **Reproduction.** A checkpoint such as `1:1767225600:6955b900-1-e9:6:step` has 33 characters. Four of them joined are 135 characters, so from the fourth checkpoint the saved field was cut: the fourth was truncated, later ones lost, and the "~" left a malformed last entry. The same cut applied to `why` and `title`.
* **Correction.**
  * Two encodings: `Enc` (structural, lossless: `%`, `,`, `|`, `;` and control characters percent-encoded, never cut) and `Desc` (descriptive, at most 120 bytes, cut at a whole UTF-8 character, explicit `%T` marker). Identities, numbers, states, checkpoints and every run field use `Enc`; only captured event values, notes and question texts use `Desc`. The ad-hoc title is bounded at the start (60 bytes, whole characters) and the start record says `title cut`.
  * Checkpoints are written unencoded inside the field, each validated against `step:at:session:seq:kind` on both sides; the run keeps the newest 8 and counts older ones in `cpdrop` (each checkpoint is also a buffer record).
  * Run layout 2 starts with its layout number; a run string that does not parse is kept as it is (`broken`), recorded (`run_unreadable`) and never overwritten.
* **Tests.** `EncodingTest`: eleven reloads of one run (8 checkpoints kept, 3 counted, every checkpoint parses in the game and in the app, the string is far longer than the old limit); a 480-character `why` with accents and separators round-trips in Lua and Python; 100 two-byte characters are cut to 60 whole characters with `%T`; a cut that would split a character backs off one byte; nil, unsupported and dropped values; the ad-hoc title cut.
* **Budget.** Repeated with complete structural records (§6): 2,147 constants, 391 KB (1.97 MB with every captured value at its limit).
* **Limits.** The checkpoint list on the run is bounded (8); the complete history is in the records, which the app keeps.

### 13.2 P0-97 — Receipt content integrity and recovery: confirmed

* **Evidence.** `IsAcked()` compared install, session and seq only; `RunAcked()` accepted any receipt revision `>=` the run's; `receipt()` listed sessions imported in the last 30 days, used only the install of the newest successful file, and returned nothing when that file held no install or two.
* **Reproduction.** (a) A receipt for the same identities with other contents (a restored or edited saved file, a stale Data.lua) removed the records. (b) A newer file without Test Center records (another account's file, read later) made the receipt empty for every install: starvation. (c) A record older than 30 days in the file was never acknowledged and blocked the buffer for ever. (d) A receipt revision higher than the run's pruned a run whose current text the app had never seen.
* **Correction (the smallest that is safe with Forever's Lua).**
  * A content hash, the same in both programs (`TC.Hash`, `testcenter.content_hash`): a polynomial hash of the bytes modulo the prime 4,294,967,291, exact in Lua 5.1 numbers, 8 hex digits. It is a content check, not a cryptographic hash; no hash API of the game is assumed (none was verified, so none is used).
  * The app stores, per imported file, what it held (identities with hashes, run revisions with hashes). The receipt, per install, comes from the newest good file that held that install and lists only records whose stored content has the same hash, in ranges with one hash per seq; runs as `rev:hash`. Conflicts are left out. No time window; at most 8 installs. Its size is bounded by what the game still holds (at most 2,000 records and 60 runs per install, about 20 KB in Data.lua).
  * The game parses the receipt strictly (layout, ranges ascending and not overlapping, exactly 8 hex digits per seq, run `rev:hash`). A malformed receipt removes nothing; a malformed install entry is rejected by name. A record leaves only if identity **and** hash match; identity with another hash is kept, counted and shown in the receipt line. A run is pruned only with the exact revision and the hash of its exact current text.
  * Each load records what it did with the receipt (`receipt`: state, Data.lua `generatedAt`, the file's sha and import time, removed, kept, mismatches, rejected installs).
* **Tests.** Game: the hash equals the app's for ASCII, accents and 1,000 bytes; identity-and-content removal with one wrong hash kept; another install removes nothing; four malformed receipts and overlapping ranges remove nothing; a receipt for other contents under the same identities (restored file) removes nothing; runs pruned only with the exact revision and text. App: receipt per install with hashes; a newer file without records does not starve an install; no time window; records the app lost (restored database) are not acknowledged; mixed installs each acknowledged; conflicts excluded. The end-to-end lupa test (game → saved file → import → receipt → reload) passes with the new format.
* **Limits.** If the app database is restored to a copy older than a receipt the game already applied, the records removed in between exist only in the backups of the saved file (report 28 §12 checklist: verified backup first). A deliberate forgery of the receipt is out of scope (the hash is not cryptographic).

### 13.3 P0-98 — Run lifecycle and resume conditions: confirmed

* **Evidence.** `StepDone()` accepted Done on a step whose rule is "reload expected"; `Resume()` set every resumed run to `running` (a waiting step lost its waiting state) and accepted waiting runs; it rechecked neither prerequisites nor conflicts; answers lived in session memory (`TC.answers`) and were lost at a reload; `FinishRun()` did not note missing answers; expiry was checked only at a load; a click on Done ended a maturity wait.
* **Correction.**
  * A step that ends with a reload is finished only by the reload (`step_done` with basis `reload_observed`); Done is refused with the reason and the panel's button becomes **Reload** (Save evidence).
  * The kind of load is recorded at `PLAYER_ENTERING_WORLD` (`load_kind`: reload or login); a new login where a reload was expected is the deviation `logout_instead_of_reload`.
  * Deviations are explicit records with a code and are counted on the run (`dev`) and shown in the panel: `reload_not_allowed`, `logout_instead_of_reload`, `resumed_after_interruption`, `other_character` (except in tests across characters).
  * `step_done` records its basis: `player_done`, `player_statement` (an awaited event: the button says "It happened"), `time_elapsed` (a maturity wait, only after the catalog's new `minHours` by the game's clock), `reload_observed`.
  * Resume (paused or interrupted runs only): refused while another run runs, while a conflicting run is open (both directions, by the kept definitions and the prepared session), when the definition is not kept, after an interruption of a non-resumable test, or when a standing prerequisite fails (journal capture, open purchase, the 7-day check, app data, addon version). Situational ones (auction house open, items in bags) are recorded again (`prereq_check`) and do not block. The run returns to the state of its step (a waiting step waits again).
  * Answers are kept on the run (`ans`) and survive reloads; Finish records `answers_missing` and the reason says how many are missing. Expiry is checked on every action, at each refresh and every 60 seconds.
  * Step completion stays an execution state: the stop record says "steps done (not a verdict)". Abandon and repeat remain possible.
* **Tests.** `LifecycleRulesTest` (14): Done refused on a reload step and the Reload button; new login instead of reload; interruption then resume (two deviations, panel warning); maturity refused before 6 h and accepted after by the clock; "It happened" as statement; pause and resume keep `waiting_maturity` across a reload; answers across a reload and missing answers; expiry without a load; standing prerequisite blocks resume; conflicting open runs cannot resume; another character is a deviation; a changed session keeps the run's definition; a lost definition cannot resume; a finished test can be repeated.
* **Limits.** Whether the player really did a step stays the player's statement. Tests that interrupt on purpose (TC-03, J-20) still record the deviation: it is what happened, and C decides what the test expected.

### 13.4 P0-99 — Honest prerequisite coverage: confirmed

* **Evidence.** `SeenRecently()` returned false when no key matched, and `key_not_seen_7d` then said "ok", although `Journal.PruneClosed()` keeps at most 400 closed keys and the journal does not know when capture was off; it also matched any character's key.
* **Correction.** `TC.JournalMemory(item)` answers `seen` (a key of this character and market is kept: verified), `not_found` (bounded history: not proof) or `unknown` (journal younger than 7 days, capture off now, memory unreadable), with the basis (closed keys kept of the maximum, other characters' keys). Checks now return a coverage (`verified`, `bounded`, `unknown`). A bounded or unknown answer is never "ok" alone: the catalog must name a player statement (`assist`) that completes it, labelled "not found in the kept history + you said" or "the game cannot check it + you said". The catalog validator requires `assist` for bounded checks. J-14 (version 3) has the statement "I have not looked at this item in the Sell tab on this character in the last 7 days". Results, coverage and basis are recorded at start, at each later step and at resume.
* **Tests.** `PrerequisiteCoverageTest` (8): young journal unknown; old journal bounded; the statement completes it with its label; this character's key blocks; another character's key does not count but is reported; capture off unknown; a full history names the eviction; the recorded result.
* **Limits.** A genuinely unevaluated item cannot be proven by the game without a journal change (out of scope); the statement is the player's.

### 13.5 P0-100 — Persistent capture completeness: confirmed

* **Evidence.** In `Record()`, a full buffer increased `overflow` and `lost` and saved the run without a new revision, so one revision could have two contents; `Guard()` counted callback errors only in memory; registration results were thrown away (`pcall` result ignored in `ns.RegisterEvent`) and a missing `C_AuctionHouse` function was skipped silently; `<table>` and a trailing "~" were ambiguous with real values; gaps were reported per session only.
* **Correction.**
  * `SaveRun` compares the run's contents (all fields but revision and time) with the last saved and raises the revision on any change.
  * A failing callback is counted on the capturing run (`cerr`) and recorded (`capture_error`, with the error text) and so survives a reload.
  * `ns.RegisterEvent` returns whether the game accepted the event (Core.lua, one line); the Test Center records per family how many events or functions are available; `capture_on` and the run (`cov`) carry `family:none|partial|unknown`, shown in the panel.
  * Explicit value markers `%Z`, `%U<type>`, `%M<n>`, `%T`; the app stores them as flags per record.
  * App `run_evidence()`: per run, every known reason the evidence may be incomplete or contradictory: overflow, lost, capture errors, capability, gaps inside the run's own records per session, conflicts of its records or revisions, records after its end, missing start or end record, missing definition, deviations not stored. Revision 2 had a `coverage_established` indicator (no problem and finished); it was removed in revision 3 (§14.1): it is not the coverage a negative assertion needs.
* **Tests.** Game: one content per revision during overflow; a callback failure persisted on the run across a reload; a family without capability recorded and shown; every family's capability known; overflow kept across a reload. App: a run with overflow, error, capability gap, a gap inside its records, a conflicting record after it finished, records after its end and no definition lists all seven problems; a clean run is only "no problem detected".
* **Limits.** A crash before the game writes the file loses records without a gap the app can see (report 30 §9). Memory, CPU and file size stay bounded by the same caps (§6).

### 13.6 P1-101 — Contract and catalog identity: confirmed

* **Evidence.** `parse_record()` accepted any characters in install and session and `float("nan")` as the time; `parse_run()` used `int(float(v))`, so "1.5" became 1 and "inf" raised an exception that failed the whole file's import; a missing `tc` and a broken one were the same; a run was bound only to test id and version (`TestOf` looked up the prepared session), so a changed procedure with the same id and version would have been followed; a file that could not be read was not recorded for the Test Center.
* **Correction.**
  * Strict grammar on both sides: identities (`[0-9A-Za-z]`, sessions also `-`), seq from 1, whole times, client time decimal only, a known kind, the run id of the record's install, each payload value in the encoding (no raw separators, valid escapes, valid UTF-8). Runs: layout 2, 30 fields, whole numbers only, known state, run id, definition hash, checkpoints, answers, ad-hoc 0 or 1.
  * `section` = `absent`, `ok` or `malformed`; rejected parts are kept with the file's sha, its path and the array position (0 for the section).
  * Run metadata set at the start is immutable; a later revision that changes it is a `run_meta` conflict, the stored run is not updated, and the run is not acknowledged.
  * The definition: `tsha` = hash of the exact packed test the run started with, kept in `tc.defs`, imported into `tc_def`; the run follows it even when the app prepares another; without it the run cannot resume and says so.
  * Read failures and missing files go to `tc_file_state.read_error` as in P0-91b; parsing stays in its own savepoint and never touches the journal, inventory, posting or buying imports.
* **Tests.** App: ten malformed record forms (nan, 0, fractional, inf, bad install, foreign run, raw separator, bad escape, unknown marker) and ten malformed run forms rejected; markers decoded; absent vs malformed; positions with file; definitions stored only under their own hash; contradictory metadata; read failure. Game: the run keeps its definition when the session changes; a lost definition cannot resume.
* **Limits.** No new economic or journal contract. The Data.lua provenance of each load is in the `session` and `receipt` records.

### 13.7 Expected discoveries (review §10), as found off-line

* Structural records exceed the descriptive limit: yes (a run string with 8 checkpoints is about 700 bytes).
* A complete lifecycle needs more than Start, Done and Stop: yes (reload-only steps, clock-only waits, statements, deviations, standing rechecks).
* A bounded journal cannot establish a negative prerequisite: yes; now only with the player's statement.
* Capture failures without a sequence gap: yes; now recorded per run.
* Stronger receipts prevent incorrect deletion: yes, tested with restored and conflicting content.
* Contradictory evidence: none found off-line. Whether the panel simplifies real testing without changing trading behaviour can only be shown in the game (§11).

### 13.8 Tests and measurements of revision 2

* Addon: **426** tests pass (36 new for this revision, 7 adapted). App: **1,200** pass (14 new, 7 adapted), ruff and mypy clean.
* Budget repeated (§6): 2,147 constants worst case; real file plus worst case 14,805 constants.
* Catalog 2026.12.16-2 (schema 2: `minHours`, `assist`): TC-05 v2, S-10 v3, J-10 v3, J-14 v3.
* Methodology section 41 updated. PR 126 stays open until independent review and explicit merge approval.

## 14. Final review of PR 126 (16-12-2026): the three final adjustments

The Product Owner's final review accepted the six corrections of §13 and made the merge conditional on three localized adjustments. The content hash stays a non-cryptographic check for accidental mismatch in the local-use threat model: no cryptographic integrity or collision-free identity is claimed. The limitation on restoring the app database after an acknowledgement was already applied (§9) is unchanged.

### 14.1 P0-100b — Capture coverage is not the absence of detected problems: confirmed

* **Evidence.** `run_evidence()` set `coverage_established = not problems and state in TERMINAL`: an abandoned or expired run counted; a run whose file kept only its start, one detail record and its stop (no step records, no capture window, no step completions) counted as established, because nothing checked which records and windows the run's own definition requires; values cut or of unsupported type were counted in one number and did not affect the indicator.
* **Reproduction.** `test_finished_run_with_too_few_records_is_not_clean`: the old indicator accepted that run.
* **Correction.**
  * `coverage_established` is removed. `no_capture_problem_detected` says only that no known problem was found; the note says "not coverage, not sufficient evidence; assertion coverage not evaluated".
  * `assertion_coverage` is always `not_evaluated` in 10G.2-B, with the reason: each negative assertion in delivery C must establish its own required records, capture windows and values and may not rely on any field of B.
  * Problems by class: `missing_capture_windows` (a step entered running whose definition captures families and that has no `capture_on`; detail records not captured; callback errors; families the game could not capture), `missing_control_records` (start, a step record for each step reached, `step_done` for each step passed, end, deviation records; control records lost), `missing_records` (seqs missing inside the run's span, kind unknown), `values_unavailable` (records with flags, and counts of truncated, unsupported and dropped values; the per-record flags stay stored), `contradictions` (conflicts, a definition hash shared by other text, records after the end), `run_end` (abandoned or expired: never a completed run).
  * The Validation Center shows "assertion coverage: not evaluated (10G.2-C)" on every run.
* **Tests.** App: a complete clean TC-02 run is only "no problem detected" with assertion coverage not evaluated; a finished run with too few records is not clean; a missing window and a missing step completion are told apart; abandoned and expired runs are flagged; value flags counted per kind.
* **Contract for C.** The verdict engine must define, per assertion, the steps and families whose windows must exist, the control records, and the argument values that must be present and not cut; it must treat deviations, contradictions and `run_end` explicitly. Nothing in B authorizes a negative assertion.

### 14.2 P1-101b — Conflicts reach every affected run: confirmed

* **Evidence.** `_conflict()` stored one row with one `run_id` (`rec.run_id or stored_run`), so when two payloads with the same identity named different runs only the incoming payload's run saw the conflict, and which one depended on the import order. A definition conflict was stored with no run. A file holding the same record twice produced `5-5:h;5-5:h` in the receipt.
* **Correction.**
  * `tc_conflict` has one row per affected run (key `part, key, other_sha256, run_id`, '' when none is known); a tev conflict links both the stored record's run and the other payload's run.
  * A definition conflict is linked to the runs that name the definition at that time, and `run_evidence()` looks definition conflicts up by the run's definition hash, so runs imported later see it too. The stored definition is never replaced; the other text is kept in the conflict.
  * Counts in the summary count distinct conflicts, not rows.
  * `_acks()` lists each seq once; a seq present with two different contents is left out of the receipt (never acknowledged), and conflicting identities stay out as before.
* **Tests.** Two runs whose records share an identity, imported in both orders: both runs show the conflict, both contents are kept, nothing is acknowledged; a definition conflict is shown on a run imported before, with and after it; repeated identical positions make one range; one file with two contents for one identity acknowledges neither.

### 14.3 P0-98b — Context changes during the automatic continuation after a reload: confirmed

* **Evidence.** `AfterLoad()` (called at `ADDON_LOADED`) completed an expected-reload step at once: before the load kind was known, without checking character or market, and without the standing prerequisites that a manual resume checks. `OnEnterWorld()` only added a deviation afterwards for a login; an unknown load kind (the game saying neither) was treated as the expected reload.
* **Correction.**
  * At load, a running run on a reload step is only marked for continuation (`run.cont`, kept in memory) and Done is blocked ("checking after the reload"); an allowed reload still gets its checkpoint; a not-allowed reload still interrupts at once.
  * At `PLAYER_ENTERING_WORLD` the load kind is recorded (`reload`, `login`, `unknown`) and `TC.ContinueAfterLoad` decides, with a `continuation` record (`continued`, `held`, `paused` or `interrupted`, the load kind and the reason):
    * unknown load kind on an expected-reload step: never a confirmed reload; the run is paused with the deviation `load_kind_unknown`; resume and reload again;
    * another character or market (except tests across characters): interrupted with `other_character` or `other_market`; a deliberate manual resume continues and records the deviation, as before;
    * a standing prerequisite that fails: interrupted with `prerequisite_failed_after_reload` and the checks recorded (moment `reload`); a manual resume is refused the same way;
    * a standing prerequisite the game cannot answer yet: the continuation is held (recorded once), Done stays blocked, and the 60-second ticker and every panel refresh try again until it can be checked (for an assisted one, the player's confirmation on the Tests page completes it);
    * otherwise the step is completed with basis `reload_observed`, or `login_observed` plus the deviation `logout_instead_of_reload`.
  * Pausing drops a held continuation (the step needs its reload again); a deadline still expires the run.
  * The manual resume now also records `other_market`.
  * A contract test checks that every record kind TestCenter.lua writes is one the app accepts (`continuation` added).
* **Tests.** `LifecycleRulesTest` (+9): no continuation before the world entry; unknown load kind pauses and a later reload continues; character change interrupts; market change interrupts; tests across characters may change character; a failing standing prerequisite interrupts and blocks the manual resume too; an unverifiable one holds (recorded once) and the ticker continues it; pause drops a held continuation; the continuation never posts or buys.
* **Limits.** The continuation state lives in memory for the session: if the game is reloaded again while a continuation is held, the next load starts the same checks again. Whether Forever always passes `isInitialLogin` / `isReloadingUi` is checked in the game (TC-02). No change to economic strategies, posting, buying or the Decision Journal contract.

### 14.4 Expected discoveries (final review §5), as found off-line

* A finished run without detected errors is not necessarily sufficient evidence: yes, a finished TC-02 run with only start, one record and stop was accepted by the old indicator.
* All runs affected by conflicting evidence are identified the same way in both import orders: yes, after the change; before it, only one run saw the conflict.
* The automatic continuation now has the same procedural checks as a manual resume, plus the load kind.
* No posting, buying, pricing or ordinary gameplay change: the addon's full suite passes unchanged outside the Test Center, and the continuation test checks no post, confirm or purchase happens.
* Contradictory evidence: none found besides the three defects above.

### 14.5 Tests of revision 3

Addon: **436** tests pass (10 new). App: **1,208** pass (8 new, 2 adapted), ruff and mypy clean. Record and run layouts are unchanged (the new record kind is small), so the storage budget of §13.8 stands.
