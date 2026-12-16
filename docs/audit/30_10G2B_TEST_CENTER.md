# 30 — 10G.2-B Guided Test Center MVP: implementation report

Delivery B of 10G.2 (design: report 27 §8 and §17, which prevails; branch plan: report 29). Price Broker Forever **2.11.0**, app database **migration 28**. One pull request, as the Product Owner chose on 16-12-2026.

**Status: implemented and tested off-line only.** No in-game test of this delivery has been executed. Nothing here is operationally validated, and completing a test's steps never passes a test. The PR stays unmerged until an independent review and the Product Owner's explicit approval.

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
| Persistent checkpoints | up to 8 per run, at each finished step and expected reload (§3.5) |
| Pause/resume and expected reload handling | run states and reload rules (§3.5) |
| Dedicated bounded test evidence buffer | `PriceBrokerForeverDB.tc.tev`, 2,000 records (§3.6) |
| Minimum reliable acknowledgement | Data.lua `receipt`, exact ranges per install and session (§4.3) |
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

A reload and a logout cannot be told apart by the addon; both are treated the same.

**Checkpoints:** at most 8 per run, written at every finished step and every expected or allowed reload. Each holds step, time, session, the seq of its record and the kind (`step`, `expected_reload`, `reload`). The newest replaces the eighth when there are more.

### 3.6 Evidence buffer (report 27 §17.2)

* **Where:** `PriceBrokerForeverDB.tc.tev`, apart from `eventTrace` and `buyTrace`, which are not enlarged and not otherwise touched.
* **Record format:** `install|session|seq|run|kind|at|t|payload`. The payload is a list of values separated by commas; `%`, `,`, `|` and new lines are percent-encoded; a value is cut to 120 characters ("~" marks the cut) and an event keeps at most 8 values.
* **Kinds:** `run_start`, `prereq`, `said`, `step`, `step_done`, `checkpoint`, `capture_on`, `capture_off`, `ev`, `call`, `buy`, `mark`, `screenshot`, `observation`, `observing`, `pause`, `resume`, `save_requested`, `reload_seen`, `session`, `interrupted`, `expired`, `abandoned`, `stop`, `overflow`, `trace_on`, `restored`, `restore_conflict`.
* **Capture families:**
  * `ah`: the diagnostics' auction house events;
  * `calls`: the game's post, buy, bid and cancel functions, watched with `hooksecurefunc`;
  * `buy`: Broker Buy's own steps, through a `BUY_TRACE` callback added to `Buy.Trace`;
  * `merchant`, `bags`, `mail`;
  * `spell`: the player's casts only;
  * `money`.

  Only the families of the current step are recorded, and only while the run is running.
* **Bound:** at most 2,000 records wait for the app. Detail records (`ev`, `call`, `buy`) stop at 1,950: the run then gets one `overflow` record and counts what it did not capture (`run.overflow`). The last 50 places are kept for control records (steps, checkpoints, stop). A control record that still does not fit is counted in `run.lost`. Nothing is ever removed to make room. Starting a new run is refused while the buffer is full; the reason says to save and let the app import.
* **Removal:** a record leaves only at a load, when the Data.lua receipt lists its exact install, session and seq (§4.3).
* **Event trace:** a step with `legacyTrace` switches the old event trace on, records `trace_on`, and switches it off again when that step's capture ends (`restored`). If the player switched it off by hand meanwhile, it writes `restore_conflict` and changes nothing. An interrupted or expired run puts it back at the next load.
* **Markers:** Start and stop (or abandon, expire) write `tc start|stop <run> <test>` markers into both legacy rings, through `ns.Mark`, the same path as `/pbf mark`. The app counts marks once, from `buyTrace`, as 10G.2-A requires. The panel's Mark button writes only to the run's own evidence.

### 3.7 Run records

`PriceBrokerForeverDB.tc.runs`: one string per run (22 percent-encoded fields: id, test, test version, catalog sha, state, step, revision, times, character, market, `generatedAt` of the loaded Data.lua, trace flag, reloads, overflow, lost, deadline, pending save, ad-hoc, reason, title, checkpoints). The revision grows on every change.

At most 60 runs are kept. A run is removed only past that cap, only when it is finished, and only when the receipt holds its current revision. An open or unacknowledged run is never removed: a new run is then refused instead.

### 3.8 What the addon never does

It never posts, buys, bids, cancels, changes a price or a setting other than the event trace switch of §3.6. It records no verdict. "Steps done" (`done`) is an execution state only. The questions are recorded as statements of the player.

## 4. App side

### 4.1 Import (`testcenter.py`, migration 28)

Migration 28 is additive. It adds seven empty tables to addon.db:

* `tc_event`: records keyed by install, session, seq;
* `tc_run`: the latest revision of each run;
* `tc_run_rev`: every revision seen;
* `tc_conflict`;
* `tc_rejected`;
* `tc_file_state`: the processing state per saved file;
* `tc_plan`: the prepared sessions.

How a saved file is imported:

* The import runs next to the 10G.2-A evidence import, with its own processing state, savepoint and retry (at most 3 attempts per file version). A failure never stops the other imports.
* It is idempotent: the same identity with the same content is a duplicate.
* The same identity with other content is a **conflict**: it is kept apart, the first stored content is never replaced, and the record is never acknowledged.
* Malformed records and unknown kinds are rejected with the reason.
* Sequence gaps per session are reported.

### 4.2 Session preparation

Validation Center › **Prepare test session** lists the in-game tests of the catalog with effort, gold at risk, "needs another player" and "more than one session", and the conflicts in the tooltip.

* The app refuses unknown tests, tests with nothing to do in the game, and conflicting pairs.
* It runs its planning checks now and stores the session in `tc_plan`.
* The newest session goes to the game in the next Data.lua (`tests = { catalogVersion, catalogSha, preparedAt, plan = { … } }`).
* A session prepared with another catalog version is not sent; the page says to prepare it again.

This is the only thing the Validation Center writes.

### 4.3 Receipt (report 27 §17.6, minimum version)

`receipt = { install, importedAt, savedSha, tev = { [session] = "1-57,59" }, runs = { [runId] = rev } }` in Data.lua.

* **Content:** the exact stored ranges, for sessions imported in the last 30 days, and the latest stored revision of each run. Records and runs with a conflict are left out.
* **One install per receipt:** the install of the newest successful import. With a second WoW account, its records wait; they are never acknowledged wrongly.
* **A file that mixes installs** (not expected) gets no receipt at all.
* **In the game:** a receipt of another install acknowledges nothing and the game says so. An older receipt lists only fewer records, so it can never remove one the app has not stored.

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
| Test Center part at its worst case (60 runs × 8 checkpoints, buffer full: 1,956 records), serialized as the game does, counted with the app's `luacheck` (`docs/audit/evidence/10g2b_budget.py`) | **2,022 constants, 308 KB** (estimate in 27 §17.2: 2,540 constants, about 360 KB) |
| Real `PriceBrokerForever.lua` (read-only copy, 16-12 15:58 save, 1.9 MB) | 12,660 constants |
| Real file + the full Test Center part, as one file | **14,680 constants**, 2.1 MB |
| Worst case also with a full decision journal (+3,611 constants, measured in PR 6) | about 18,300 constants; project limit 150,000, Lua limit 262,143 |
| App import of a full buffer (1,956 records, 60 runs) | 20 ms; the same file again 10 ms (all duplicates); receipt 1.6 ms, 2.6 KB in Data.lua |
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
    * the status line that names the tabs and `/af`.
  * `.toc`: version 2.11.0 and the three new files.
* **Tests that prove the Test Center makes no game action:** several, including the full-buffer test and the panel test, check that no post, confirm or purchase call was made.
* **Journal:** its contract, records and semantics are unchanged. The Test Center only reads `dj.install`, `dj.open` and `dj.closed`.

## 8. Tests

* **Addon:** 39 new (`addon/tests/test_test_center.py`): catalog parsing and identity; start, prerequisites and blocking; capture per family; expected, allowed and not-allowed reloads; pause and resume across a reload; questions and finish; expiry; conflicts; one running run; "you said"; the bounded 7-day check; the informational planning check; trace switch, restore and conflict; full buffer; receipt (exact, another install, records of this session, pruning of runs); window, slash, tabs, AF button, Tests page; DataExt errors; panel placement, collapse, detach, answers, and staying after the auction house closes. All 390 addon tests pass.
* **App:** 19 new (`downloader/tests/test_testcenter.py`): catalog identity and strict validation, packing, conflicts, preparation, the plan in Data.lua, import (identity, idempotency, conflicts, rejections, revisions, gaps, failure and retry), the receipt, migration 28, the Validation Center. It includes an **end-to-end test** with the real addon code: run → saved file → the app's reader → import → receipt in Data.lua → reload → exactly the saved records leave the buffer and the run is at its next step. All 1,186 app tests pass; ruff and mypy are clean.
* **Dialog:** the session-preparation dialog was exercised off-screen. It refuses J-14 with J-20 and stores TC-01, TC-02, J-14.

## 9. Limits and what is not in B

* **No in-game execution yet.** The window and panel layout, and templates new to this addon (`UIPanelScrollFrameTemplate`, `UIPanelCloseButton`), are untested in the Forever client. The tab names need the TC-01 check in real play.
* **No technical result.** Assertions, verdicts, the six dimensions, evidence packages, the contamination classes and the preregistration update are delivery C. Until C, runs have execution and evidence state only.
* **Temporary settings other than the event trace** (report 27 §17.4) are not implemented; no catalog test needs one yet.
* **Substitutes** ("any cheap commodity") are not implemented. Catalog prerequisites name one item, and the text says "or another …" where the plan allows it.
* **A crash or power loss** before the game writes the file loses the records since the last write, with no trace. The app can only see a run with a start and no later record.
* **One install per receipt** (§4.3).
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

The journal tests can follow in later sessions; J-20 never shares a session with the others.

## 12. Expected discoveries (to be tested, not assumed)

* The panel's docked position may need adjusting at some UI scales or with other addons' frames.
* Some events may be too frequent for the 2,000-record buffer in a long step (for example browse results). If so, the overflow count will show it, and the catalog should narrow that step's capture.
* The short tab names may or may not be clear next to Auctionator and TSM (TC-01).
* Players may type `/reload` instead of pressing Save evidence; the run treats both the same.
