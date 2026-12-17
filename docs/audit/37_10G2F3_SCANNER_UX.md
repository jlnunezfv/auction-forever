# 37 — 10G.2-F3 Auction Forever Scanner UX redesign

## Status (brief §63)

| Field | Value |
|---|---|
| Workstream | 10G.2-F3 Scanner UX redesign |
| Branch | `claude/10g2f3-scanner-ux` |
| Baseline | `main` 44b8eb9 (PR 126 merged) |
| Status | **Awaiting independent review** of the corrections P1-113 and P1-114 (§13); architecture and UX direction approved 17-12; merge not authorized; not tried in game |
| Scope completed | Audit, design, mockups, PO decisions (§6), implementation (§12), 26 new tests, report |
| Remaining | Independent review; release PR 38 assigns the Scanner version; in-game acceptance (§9) |
| Dependencies | Design system: cherry-picked the coordinator's shell commits 40b862f, 9c9fc12, a2549f5, 4821686 (PR 129; identical, so they merge cleanly whichever lands first). No dependency on F1/D/E code: they code against the API v2 contract. |
| Shared-file changes | None outside `addon/AuctionForeverScanner/*`, `addon/tests/test_scanner_ux.py`, the four Scanner window tests in `addon/tests/test_addon.py` (updated to the new window) and docs. The cherry-picked commits are the coordinator's. |
| Decisions requiring coordination | Contracts in §5 (agreed with F1, D, E on 16-12) |
| CI | Addon tests 485 OK locally on main c518144 + this branch (34 in test_scanner_ux.py) |
| Operational acceptance | Not started |

Mockups: `docs/audit/ux/f3/f3_scanner_mockups.html` rendered to `f3_00…f3_10*.png`. They are **prototypes, not game screenshots**; values are illustrative and frame sizes approximate.

## 1. Strategic objective

The player must know at a glance: can I scan, is a scan running, did it work, and does the app have it. The Scanner is a first-class component, consistent with Price Broker Forever, and still works alone.

## 2. Current state (Scanner 1.9.0, read from code)

* **Window** (`UI.lua`, 580×480, docked right of the AH, not clamped to the screen). Shown automatically at the AH only when Price Broker is absent (`PriceBrokerForever_ScannerStrip`); `/afs` toggles it. Contents: house line + "Change house" (cycles Auto/Alliance/Horde/Blackwater per click), "Scan all auctions" (Shift-click = ignore the addon's cooldown), "Send to the app (reloads the game UI)", a 3-line message box (latest message only), a cooldown line, and a table of up to 100 scans (Started, Took, Auctions, House, Status) with details in tooltips.
* **Scan states** (`Scanner.lua`): `idle`, `waiting` (asks `ReplicateItems` every 60 s, gives up after 16 min → `failed`), `settling` (count stable 1.5 s), `reading` (8 ms/frame, chat progress every 10 %), `resolving` (up to 20 s for item data). Results: `complete` (rows kept, with `expected`, `holes`, `missingInfoCount`), `aborted` (AH closed), `failed`. Only `complete` keeps rows.
* **Server limit**: the addon estimates 15 min per account from the last full scan data it saw (its own or another addon's, `lastReplicateBy = "other"`; it cannot tell which addon). Another addon's data can be saved without a request within 5 min ("reuse").
* **Persistence**: `ns.unsent = true` after a complete scan, a session-only flag (lost at reload). Mail results are also unsaved until a reload but the UI never says so.
* **App import**: the app imports every 5 min and writes `AddOns\AuctionForeverScanner_Imported` listing the exact scan ids it stored with rows (`scanner_note.py`, `rows_stored > 0`, last 30 days) and the mail keys. The addon uses it only to free memory (`Imported.lua`), never to tell the player.
* **With Price Broker**: a strip in the Sell tab (`PriceBrokerForever/UI.lua` `UI.ScannerLine`) built from `AuctionForeverScanner_API.Status()`; its own texts, which differ from the window's.
* **Diagnostics**: `/afs diag` prints read-only lines in chat.

## 3. Findings (problems)

| Id | Finding | Evidence | Effect |
|---|---|---|---|
| S1 | "Send to the app" is always enabled, even with nothing unsaved. | `UI.lua` (no enable rule) | Reloads for nothing. |
| S2 | "Scan all auctions" stays enabled during the cooldown and refuses only after the click; PB's strip disables it in the same state. | `RefreshCooldown` vs PB `RefreshScanner` | Wasted click; two behaviours for one state. |
| S3 | A complete scan with unreadable rows or rows without item data is shown as green "Complete". | `STATUS_LOOK`, counts only in tooltip/diag | An incomplete scan looks complete (brief §52). |
| S4 | One message box: the newest message replaces older ones, long texts are cut at 3 lines. | `SetMessage`, `SetMaxLines(3)` | A failure can disappear behind an info message. |
| S5 | An aborted scan does not say what was kept (nothing), what the app keeps using, or that the server's 15 min may already be spent (data arrived before the abort). | `Finish("aborted")`, `MarkReplicate` at settling | Player retries and hits the cooldown. |
| S6 | One click on "Change house" silently relabels every later scan; no visible warning when not Auto. | `houseButton` | Mislabelled scans. |
| S7 | No scan says whether the app has it, although the app's note gives exact ids. | `Imported.lua` | Player cannot confirm the round trip without the app. |
| S8 | Diagnostics only in chat via `/afs diag`. | `Core.lua` | Needs a slash command (brief Objective A). |
| S9 | The window is 580×480 and not clamped; on small resolutions or high UI scale it can leave the screen. | `UI.lua` | Hard to reach. |

**Not a problem (contrary finding).** The main journey (open AH → Scan → wait → Send to the app) is already 2 clicks. The redesign does **not** claim fewer clicks there; it targets fewer *wasted* clicks (S1, S2, S5 retries) and states readable without hovering.

## 4. Research questions, hypotheses and alternatives

| Expected discovery (brief §53) | Falsifiable hypothesis | Alternative explanation / how it could be false | Result so far |
|---|---|---|---|
| Readiness and sync are unclear | H1: in the current UI the player cannot tell "saved", "on disk" and "imported" apart. | The player may rely on the app's sidebar, not the Scanner. | **Confirmed by code** (S1, S7); in-game confirmation needs the usability session. |
| Fewer technical details needed | H2: the compact view answers ≥ 90 % of everyday visits without opening details. | Players who scan rarely may want the history every time. | Untested; measured in acceptance (§9). |
| Incomplete scans need prominence | H3: complete-with-gaps and aborted scans are currently indistinguishable from good ones at a glance. | Gaps may be so rare that a warning state adds noise. | Confirmed for display (S3); frequency unknown → measure `holes`/`missingInfoCount` in real files before tuning. |
| Compact UI reduces clutter | H4: a 340-px compact window covers less of the screen with no loss of decisions. | Players may prefer the table always visible. | Mockups only; PO feedback. |
| Shared conventions without shared code | H5: tokens copied into the Scanner give consistency without a code dependency. | Copies drift. | Accepted by coordinator (own `Style.lua` copy); drift covered by a test comparing token tables. |

Mockups are not validated interfaces; none of H2–H4 is established by them.

## 5. Proposed solution

### 5.1 Information architecture

* **Compact window (default, 340 px wide, clamped, docked right of the AH):** title bar (title, house chip, expand ▾, close), **one status line** (glyph + state word + sentence), one optional second line, a progress bar only while progress is known, **one primary action** and at most one secondary.
* **Expanded window (580 px):** adds Recent scans with a new **App** column, and **Details** (the `/afs diag` lines, read-only) with "Copy report". The choice is remembered.
* **With Price Broker:** no Scanner window; Price Broker's Sell strip shows the same state from `StripLine()` (F1 places it). Clicking the strip opens the expanded Scanner window.
* **Settings:** the house switch leaves the Scanner window and Price Broker's strip; it lives in Settings (E) via the API. The house chip turns orange "set by you" when not Auto.

### 5.2 States (frozen wording, shared with F1 and D)

Priority of the main line: active scan > last result of this session if not complete (until the next scan starts) > something in game memory > reuse offer > ready > cooldown.

| State | Glyph / word | Primary action |
|---|---|---|
| Ready | ✓ Ready | Scan all auctions |
| Cooldown | ◷ Wait · next full scan in about N min | "Scan in m:ss" disabled (Shift-click as today) |
| Reuse offer | ↓ Save it | Save this scan |
| Waiting for the server | … Asking the server | (proposal: Stop asking, Q2) |
| Receiving / Reading / Finishing | … Receiving / Scanning N % / Finishing | none |
| Complete, in memory | ↻ Not sent | Send to the app ⟳ |
| Complete with gaps | ! Complete with gaps · n of m read | Send to the app ⟳ |
| Stopped (AH closed) | ✖ Stopped at N % | Scan / Scan in m:ss |
| Failed | ✖ Failed | Try again |
| Not enabled (PB strip only) | – Scanner not enabled | none |

Sync labels (agreed with D, identical on both sides, always "as of the last reload"): **In game memory - not saved yet**, **Saved - waiting for the app**, **Imported by the app** (+ note time), **Nothing to import**, **Import status unknown**. Source: the Scanner's own `AuctionForeverScanner_Imported` note (exact scan id), never Price Broker's data.

### 5.3 Contracts (API.lua, `apiVersion = 2`, all optional for callers)

* `StripLine(now)` → `{ state, kind = ok|busy|action|warn|error|off, text, tip, progress, action = { id = scan|send|stop|nil, label, enabled } }` and `Run(actionId)` → `ok, message` (F1). Text carries the state word so it never depends on colour.
* `SyncState(scanId)` → `state, writtenAt` (D, and the window's App column).
* `GetSettings()`, `SetSetting(key, value)` → `ok, err` (only `houseOverride` and `keepFullScans` 1..3 editable; the cap protects the SavedVariables constant limit), `DiagLines()`, `Issues()` → `{ severity, text, action, checkedAt }` (E).
* `Status()`, `Scan`, `SendToApp`, `CycleHouse`, `OpenWindow` stay unchanged for older Price Broker versions.

A caller that finds no Scanner, or `apiVersion < 2`, keeps its current behaviour.

## 6. Product Owner decisions (16-12-2026, [message](#cmsg_01E4tuuNyf1FK3jDDgwceAGZVSdkVJV8zbnnUeNsqD275o))

* **Q1** Compact by default with expandable history: **yes**.
* **Q2** "Stop asking" while waiting for the server: **no** (not added; behaviour unchanged).
* **Q3** Time estimate while reading: **yes** (display only, labelled "estimate").

## 7. Acceptance criteria

1. Every state in §5.2 is reachable in the test mock and renders its glyph, word and action.
2. No incomplete scan (aborted, failed, holes > 0, missingInfoCount > 0) is ever shown with ✓ or green.
3. "Send to the app" is offered only when a scan or mail result is in game memory; `/reload` and `/afs` commands behave as before.
4. The Scan button is disabled exactly when `Scanner:CanStart(false)` would refuse; Shift-click still forces.
5. Scan file format, row format, chunking, `keepFullScans`, history limit, reuse window, retry/give-up timings and the app import are byte-for-byte unchanged (golden test on a saved file produced by a mocked scan).
6. `StripLine()` and the window produce the same state for the same inputs (shared function, tested).
7. No new SavedVariables fields except the UI preference (`settings.expanded`), so file growth is nil.
8. The window is clamped to the screen and usable at UI scale 0.64–1.15 and 1366×768.

## 8. Risks

| Risk | Mitigation |
|---|---|
| UI change alters scan behaviour | Presentation-only modules; `Scanner.lua` gets only read accessors (phase, progress) and, if approved, Stop; golden tests. |
| Wrong "Imported" claim | Only exact id match in the app's note; otherwise "Saved - waiting" or "Unknown"; always "as of the last reload". |
| Old Price Broker + new Scanner (or reverse) | `apiVersion` checks; old functions kept. |
| Per-second refresh cost | Refresh only while visible, at 1 Hz, as today; measured. |
| Token drift with Price Broker | Copy of `ns.Style` tokens with a test comparing both tables. |

## 9. Tests and in-game acceptance plan

* Automated (Lua mock, `addon/tests`): state machine → `StripLine` table for each state; priority rules; enable rules; `SyncState` against note fixtures (none, newer format, prune off, listed, not listed); settings validation; golden saved-file comparison; load line unchanged in shape.
* Performance: refresh time and Lua memory with 100 history rows in the mock.
* In game (PO, short session): (1) open AH without Price Broker → Ready; scan → Scanning N % → Not sent → Send; after reload "Saved - waiting"; after the app imports and a reload "Imported by the app". (2) Close the AH during reading → Stopped, cooldown shown. (3) Let Auctionator scan first → Save it. (4) With Price Broker → strip matches the window. Record clicks, reloads and any wrong state.

## 10. Residual limitations

* The 15-minute limit is the addon's estimate; the server decides (shown as "about").
* The Scanner learns about imports only after a reload, and only for scans the app stored with rows (last 30 days).
* The addon cannot tell which other addon consumed the account's scan.
* A crash before the game writes SavedVariables loses the scan; this cannot be detected afterwards.

## 11. What does not change

Scan requests and rate handling, reuse rules, file format 2 and its chunking, history and row retention, the Imported pruning, mail reading, the app import and every economic use of scan data, the `/afs`, `/afs scan`, `/afs scan force`, `/afs diag` commands, the one-line load message. No protected action is started without a click.

## 12. Implementation (after the PO decisions)

| File | Change |
|---|---|
| `Style.lua` | The coordinator's shared tokens (identical copy, first TOC line). |
| `Status.lua` (new) | `Status:Model()` — the one source of the status line (state, Style kind, word, text, detail, progress, action, secondary); `Sync`/`SyncText` (exact scan id in the app's note, `rowsImported`, 30-day and trimmed-scan limits → unknown); `Result` for the history; `Issues`; `GetSettings`/`SetSetting` (only house and keepFullScans 1..3); `Run`. Reads only. |
| `UI.lua` | Rewritten: compact 340×172 (title, house chip with `[!] … set by you` when manual, status dot + `[mark] word · text`, detail, progress bar only when known, primary + secondary button), expanded 580×512 (Recent scans with Result and App columns, Details = `/afs diag` lines, Copy report box, house button for players without Price Broker). Clamped to the screen; expanded choice in `db.ui.expanded`. |
| `API.lua` | `apiVersion = 2`: `StripLine`, `Run`, `SyncState`, `GetSettings`, `SetSetting`, `DiagLines`, `Issues` (with `checkedAt`), `OpenDetails`. Version 1 functions unchanged. |
| `Scanner.lua` | Read accessor `Scanner:Progress()` (phase, waited, asks, read/total, time-left estimate); `readStartedAt`; `ns.lastResult` (this session's result, cleared when a scan starts); `ns.sessionScans` marks complete scans of this session. No change to requests, timings, reading, `Finish` statuses or storage. |
| `Mail.lua` | One line: counts mail results recorded this session (`ns.unsentMail`). |
| `Core.lua` | `ns.DEFAULTS`, session tables, `db.ui`; `/afs diag` lists unsaved scans and mail results and the last scan's app state; `/afs house auto|alliance|horde|neutral`. |
| `.toc` | `Style.lua` first (coordinator), `Status.lua` before `UI.lua`. Version not changed (release PR 38). |

**Differences from the mockups (deliberate).**
* Marks are the design system's ASCII marks (`[OK]`, `[...]`, `[!]`, `[X]`, `[?]`, `[-]`) plus the dot textures, not the Unicode glyphs drawn in the prototypes: the game font has no dependable symbol glyphs (doc 31 §3.4).
* "Not sent" is a warning (`[!]`, orange) as the design system reserves gold for the primary action.
* A disabled button cannot receive a Shift-click in WoW, so the cooldown hint says `/afs scan force: ask anyway` instead of "Shift-click". The force path itself is unchanged.
* The house switch stays reachable without Price Broker: a "House: …" button in the expanded Details and `/afs house`. With Price Broker it is in Settings (E) through `SetSetting`.

**Tests** (`addon/tests/test_scanner_ux.py`, 26): every state of §5.2 from real scanner runs in the mock (ready, AH closed, waiting, reading with progress and estimate, not sent, gaps never shown complete, stopped with the spent 15 minutes, failed → Try again, a new scan replaces a failure, mail-only, reuse offer, cooldown after reload); sync states (memory, unknown without note, saved, imported with note time, newer note → unknown, rowsImported, older than 30 days → unknown, aborted → nothing to import); API v2 (StripLine plain text equals the window's line, Run refuses Send during a scan, settings validation, Issues, DiagLines); window (compact default, expanded remembered, Scan disabled in cooldown with its hint, house chip warning, Copy report); **golden**: the scan record's fields and the settings keys are exactly as before, the only new saved key is `ui`. Four old window tests were updated to the new window (same facts: count, Complete/Failed, Send button name).

**Performance (mock, lupa on a PC — not the game):** compact refresh 0.008 ms, expanded with 100 scans 0.38 ms, at most once a second while the window is shown; about 1 KB of garbage per refresh. Nothing runs while the window is hidden except what ran before. Saved file growth: one small `ui` table.

**What still needs the game (§9):** layout at the real UI scale, text fit in 340 px, the dot textures, the Copy box, and a real scan → reload → app import → reload round trip.

## 13. Independent review response (consolidated review of 17-12-2026, head 968a9e1)

### P1-113 — Last scan versus last imported scan: **Confirmed**

**Evidence.** `Status.lua` `KeepsUsing()` said "The app keeps using the full scan of HH:MM" for the newest scan with status `complete` (`LastComplete()`), whatever the app's note said. `LastLine()` put the local and app views in one phrase and dropped the gap counts. `SyncText` showed the note time as `HH:MM` only, so a note from an earlier day looked current.

**Reproduction.** Scan A, reload, the app's note lists A. Scan B, reload, B not yet imported. The old line for B's failure, or for a later stopped scan, said the app "keeps using B". Test: `test_p1_113_last_scan_is_not_called_the_apps_scan`.

**Correction.**
* `AppHas()` replaces `KeepsUsing()`. It names only the newest scan whose id the app's note lists (`Status:LastImported()`), with the note's date and time and "as of the last reload". When there is none it says so: "No scan listed here is confirmed imported by the app." Nothing claims what the app is using now.
* The last complete scan is shown in two separate parts. "In game:" is the Scanner's own view (`Status:Local()`: in game memory, saved on disk with every auction, rows freed after the app's import, rows dropped, did not finish). "App:" is the note's view (`SyncText`). The newest imported scan is added when it is another scan.
* Gaps stay in the line after the session: "with gaps (n unreadable, m without item data)".
* Note times show the date when they are not from today (`Status.Stamp`).
* The four scans the review names are now separate: last received (status line, `lastResult`), last complete (`LastComplete`), last saved (`Local` = saved on disk) and last imported (`LastImported`).

### P1-114 — Pending evidence and retention: **Confirmed**

**Evidence.**
1. `Model()` gave a failed or stopped scan priority over an earlier scan still in game memory. Send to the app disappeared until the next scan started.
2. `Unsaved()` counted every id in `ns.sessionScans`, also when `Scanner:Store()` had since dropped that scan's rows (more than `keepFullScans` scans between two reloads). Lost rows were counted as waiting.
3. `Sync()` returned "unknown" for any scan with `rowsDropped`, so a loss looked like ordinary uncertainty.
4. Lowering `keepFullScans` through `SetSetting` could drop unconfirmed rows at the next scan without a word.

**Correction.** Retention policy itself is unchanged: same limit, same trimming order, same fields.
* A failure or stop line keeps any pending scan or mail results in its detail ("Still in game memory, not saved yet: …"), and keeps Send to the app as the secondary button.
* `Unsaved()` counts only session scans whose rows the game still holds.
* `Store()` records each scan whose rows it drops before the app's note listed it (`ns.droppedUnconfirmed`: id, time, never written to disk or not). It prints one red chat line and removes the scan from the pending set. `Issues()` reports it as an error.
* New sync state **dropped**, "Rows dropped before the app confirmed them". It is shown in the App column and returned by `SyncState`, and the label was sent to D. The app already detects the same loss on its side (`ingame.file_warnings`). Older history scans in that state give one warning in `Issues()`.
* `SetSetting("keepFullScans", lower)` is refused while any full scan that the next scan would drop is not confirmed imported. The refusal says what to do. Raising the limit is always allowed.
* Send to the app still refuses while a scan runs. It now also asks the optional global `AuctionForever_ReloadCheck()` (pcall), proposed to the programme coordinator for the Test Center's `CanSave()` and pending posts and purchases. A refusal is shown with its reason, and without that addon nothing changes.

**Tests** (8 new, `test_scanner_ux.py`): last scan versus imported scan; nothing confirmed; gaps after the session; failure keeps pending scan and Send; rows dropped before saving (not counted, reported, chat line, `dropped` state); imported rows dropped are not reported lost; limit cannot be lowered over unconfirmed rows; reload check honoured. Two earlier assertions were updated to the new wording.

**Expected discoveries.**
* "The latest scan is not always the latest imported scan": **confirmed** (see the test above).
* "A failure after a successful scan can obscure earlier pending evidence": **confirmed** for the status line. The evidence itself was never lost by a failure: `Finish("failed")` does not touch earlier scans.
* "A clearer status model improves usability without changing scanning behaviour": the behaviour part is **confirmed** by tests (requests, timings, file fields unchanged; the golden test still passes). The usability part is **not established** until in-game use.
* Contrary finding: the real risk of loss is retention between reloads, not failures. Four full scans in one session with the default limit of 3 lose the first one's rows before they ever reach disk. The Scanner now says so. Whether to change the limit is a separate decision, not made here.

**Residual limitations.**
* The Scanner sees the app's note only after a reload. An "imported" state is a past confirmation, and the app may have imported more since.
* `ns.droppedUnconfirmed` lives for one session. After a reload, history scans in the dropped state are still shown, but not the moment of loss.
* A dropped scan the app imported before its note was rewritten shows as dropped until the next note lists it.
* `AuctionForever_ReloadCheck` only helps once Price Broker defines it. A check that errors is ignored, so a broken addon cannot block saving.

### Follow-up review of ad49da8 (P2 items B1–B3)

* **B1, confirmed.** An `AuctionForever_ReloadCheck` that errors or returns nil let the reload through (fail open). Now it refuses with "Not now: the reload check failed." Only a missing check (not a function) falls back to the Scanner's own active-scan guard. Test: `test_b1_reload_check_that_fails_refuses`. Residual §13 item 4 ("a check that errors is ignored") is withdrawn.
* **B2, confirmed.** `Sync()` tested `rowsDropped` before the 30-day note window, so scans older than 30 days were reported as lost. The window is now checked first, with or without a note. Test: `test_b2_old_dropped_scan_is_unknown_not_lost`.
* **B3, confirmed.** The dropped state appeared only in the history's App column and in `Issues()`. Now `Model()` opens the detail with "[!] The rows of the scan of HH:MM (and n older) were dropped before the app confirmed them." whenever no scan runs. `DiagLines()` (also shown as the window's Details and `/afs diag`) adds "Rows dropped before the app confirmed them: scans started …". Test: `test_b3_dropped_scan_is_named_in_window_and_details`.
* **Shared reload check.** At `PLAYER_LOGIN`, after every addon has loaded, the Scanner registers an active-scan guard through the optional global `AuctionForever_AddReloadGuard(name, fn)` when Price Broker provides it. Price Broker's buttons and D's reload advice then say "Not now" during a scan. It registers once and does nothing without Price Broker. Test: `test_active_scan_guard_joins_price_brokers_check`. Price Broker has to expose `TC.AddReloadGuard` under that global name, since its `ns` is private (asked of the coordinator).

Addon suite: 489 OK.
