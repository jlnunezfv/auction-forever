# 37 — 10G.2-F3 Auction Forever Scanner UX redesign

## Status (brief §63)

| Field | Value |
|---|---|
| Workstream | 10G.2-F3 Scanner UX redesign |
| Branch | `claude/10g2f3-scanner-ux` |
| Baseline | `main` 44b8eb9 (PR 126 merged) |
| Status | **Awaiting Product Owner design feedback** (audit and design done; no Lua changed) |
| Scope completed | Current-state audit, problem definition, hypotheses, 10 required states mocked (+ before), contracts agreed with F1, D, E |
| Remaining | PO feedback → lock layout → implementation (Scanner `UI.lua`, `API.lua`, small state additions in `Scanner.lua`) → tests → in-game acceptance |
| Dependencies | Design system doc 31 / `Style.lua` tokens (coordinator; the Scanner gets its own copy). No hard dependency on any other workstream. |
| Shared-file changes | None. All F3 files are `addon/AuctionForeverScanner/*` and `docs/audit/ux/f3/*`. |
| Decisions requiring coordination | Contracts in §5 (agreed with F1, D, E on 16-12) |
| CI | docs only |
| Operational acceptance | Not started (nothing to test in game yet) |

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

## 6. Questions for the Product Owner

* **Q1** Layout: compact by default with expandable history (recommended), or always the full window?
* **Q2** "Stop asking" while waiting for the server: new behaviour (ends the scan as aborted, "stopped by you", before any data arrived). Add it, or keep today's behaviour (wait up to 16 min or close the AH)? Default: not added.
* **Q3** Time estimate while reading ("about 1:30 left", display only): keep or drop?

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
