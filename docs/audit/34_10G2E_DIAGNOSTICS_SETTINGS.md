# 34 — 10G.2-E Diagnostics and Settings: audit, design and implementation

**Status:** implemented 16-12-2026 after the Product Owner approved mockups E1–E8 with rules (§11). UNMERGED: awaits independent review and explicit PO merge approval. Nothing has been run in Forever: mock-client tests only (§13).
**Branch:** `claude/10g2e-settings`, baseline `44b8eb9` (PR 126 merged), main merged in after PR 129 (`c518144`).
**Report number:** 34, assigned by the programme coordinator (doc 29). Design system: report 31.
**Brief:** programme brief Part IV (§24–§30), doc 27 §17.9 (Diagnostics approved with changes; Settings mockups required), doc 29 §2 (E owns `DiagUI.lua`, `SettingsUI.lua`).

What this delivery does not do: it changes no price, no default, no economic rule, no posting or buying behaviour, no journal semantics; D1 stays neutral, D4 disabled, experimental corrections inactive. It moves existing settings and diagnostics from slash commands into the Auction Forever window.

---

## 1. Current-state audit

### 1.1 Settings inventory and proposed classification

Source: `PriceBrokerForever/Core.lua` `ns.DEFAULTS`, `AFWindow.lua` registry, `Diag.lua`, `CraftCost.lua`, `Ledger.lua`, `Journal.lua`; `AuctionForeverScanner/Core.lua` `DEFAULTS`, `API.lua`.

Classes (brief §27): **E** everyday · **A** advanced trading · **D** diagnostic · **X** experimental · **I** internal, not exposed · **R** shown read only.

| Key | Where it is changed today | Scope | Class | Proposed control |
|---|---|---|---|---|
| `sellWithin` (2/8/24) | Sell tab Settings | character | E | Basic, 3-way |
| `priceMode` (app/smart/undercut/flip) | Sell tab Settings | character | E | Basic, 4-way |
| `undercutPercent` | Sell tab Settings | character | E | Basic, number 0–50 |
| `duration` (0 Auto/1/2/3) | Sell tab Settings | account | E | Basic, 4-way |
| `market` | Sell tab Settings | character | E | Basic, list |
| `autoNext` | Sell tab Settings | account | E | Basic, toggle |
| `rememberPrices` | Sell tab Settings | account | E | Basic, toggle |
| `hideNoData` | bag list | account | E | Basic, toggle |
| `showDetails` | Sell tab Details | account | E | Basic, toggle |
| `tabLabels` | AF window, `/af tabs` | account | E | Basic, 2-way |
| Scanner `houseOverride` | Sell strip button, Scanner | Scanner file | E | Basic, 4-way (via Scanner API) |
| `journalCapture` | `/pbf journal on|off` only | account | D | Basic shows state; turning off asks (Advanced) |
| `neverBelowCheapest` | Sell tab Settings | account | A | Advanced, toggle |
| `maxRaisePercent` | Sell tab Settings | account | A | Advanced, number 0–100 |
| `respectFloor` | Sell tab Settings | account | A | Advanced, toggle |
| `waitAboveCheapest` | `/pbf floorwait` only | account | A | Advanced, Wait / Post at floor |
| `craftFloor` | `/pbf craftfloor` only | account | A | Advanced, toggle |
| `flipPriceDays` | Sell tab Settings | account | A | Advanced, number 1–60 |
| `tsmPrices` | `/pbf tsm on|off` only | account | A | Advanced, toggle, needs /reload |
| `tsmMarket` | `/pbf tsm <key>` only | account | A | Advanced, list, needs /reload |
| `eventTrace` | `/pbf trace on|off` only | account | D | Advanced + Diagnostics control |
| Scanner `keepFullScans` | none (file only) | Scanner file | A | Advanced, number (via Scanner API) |
| Scanner `cooldownSeconds`, `retrySeconds`, `maxWaitSeconds`, `reuseSeconds`, `keepHistory` | none | Scanner file | R | Advanced, read only (server limit) |
| Crafting cost rules (`enabled`, `recorded`, `recordDays`, `current`, `buyDays`, `margin`, `deposit`, `wait`) | the app (Settings › Crafting) | app | R | Advanced, read only, "change in the app" |
| `Journal.DE_CONFIRM` | code constant (off until J-15) | build | X | read only "off until in-game case J-15" |
| `collapsed`, `testPanel` | UI state | account | I | not exposed |
| Ledger `keepDays`, `maxRows`, `matchSeconds` | code defaults | Ledger file | I | not exposed |

Totals: 11 everyday (+1 journal state), 9 advanced trading, 2 diagnostic, 1 experimental read only, 13 read only from other owners, 5 internal.

### 1.2 Diagnostic and control commands

| Command | What it does | Kind | E target |
|---|---|---|---|
| `/pbf` (status) | load line, data report, queue, crafting, craft cost, TSM, ledger | read | Diagnostics status cards |
| `/pbf diag` | `Diag.Lines()` | read | Diagnostics status cards + issues |
| `/pbf diag post` | Post dry run | read | Diagnostics › Tools |
| `/pbf events` | last 15 event-trace rows | read | Tools › Last 15 events |
| `/pbf trace` | last 10 buy-trace rows | read | Tools › Last purchase steps |
| `/pbf journal` | journal status | read | Decision journal card |
| `/pbf gold`, `/pbf inventory`, `/pbf crafting` | reports | read | out of scope (everyday reports, F1) |
| `/pbf trace on|off` | sets `eventTrace` | **changes state** | Controls box + Advanced |
| `/pbf journal on|off` | sets `journalCapture` | **changes state** | Controls box (confirm to turn off) |
| `/pbf floorwait` | toggles `waitAboveCheapest` | **changes state** | Advanced setting |
| `/pbf craftfloor on|off` | sets `craftFloor` | **changes state** | Advanced setting |
| `/pbf tsm on|off|<market>` | sets `tsmPrices`/`tsmMarket` | **changes state** | Advanced settings |
| `/pbf buy bought|failed` | resolves an UNKNOWN purchase | **changes state** | Diagnostics control (F2 owns the Buy-tab flow) |
| `/pbf mark <note>` | writes a marker | **changes state** (evidence) | stays a command; Test Center has its own Mark |
| `/pbf reset` | wipes shared settings | **changes state** | "Reset all settings…" with confirmation; since PO decision 17-12 (review P1-B) `/pbf reset` only explains what would be reset, `/pbf reset confirm` does it |
| `/afs diag` | Scanner diagnostics | read | Scanner card (via Scanner API) |
| `/afs scan [force]` | asks the server | **game action** | not in Diagnostics (Scanner owns it) |

Every slash command stays as an alias.

### 1.3 Findings in the code (to be confirmed by tests before relying on them)

* **F-E1 `/pbf reset` does not reset per-character settings.** It clears `db.settings`, but `InitDB` re-applies `db.charSettings[<char>]`, so `sellWithin`, `priceMode`, `undercutPercent` and `market` survive a reset for the current character. **PO decision 16-12 18:40:** Reset (page and `/pbf reset`) also resets the current character's four settings; other characters keep theirs. Implemented (§12).
* **F-E2 `/pbf tsm` changes settings without `SETTINGS_CHANGED`.** The Sell tab and any open page do not refresh; harmless today because TSM reads at load, but the Settings page must not rely on the event for these keys.
* **F-E3 `/pbf floorwait` fires `SETTINGS_CHANGED` without a key**, so key-specific listeners (tab labels) cannot tell what changed. SettingsUI writes through `ns.SetSetting(key, …)`.
* **F-E4 `eventTrace` is not in `ns.DEFAULTS`** (nil = off). Correct, but the registry must treat nil as Off, and "changed from default" must not flag it.
* **F-E5 The AF window's built-in Diagnostics page says controls "move here in the Diagnostics & Settings delivery"**: E must replace that page, not add a second one.
* **F-E6 No runtime estimate of SavedVariables size or constants exists.** Budgets are estimated offline (report 30). A bounded on-demand estimate (count of strings and numbers under `PriceBrokerForeverDB`) is feasible; it is an estimate, labelled as such.
* **F-E7 Addon memory:** whether `UpdateAddOnMemoryUsage`/`GetAddOnMemoryUsage` answer in Forever is unknown (doc 27 §17.10). Shown as "not available" until seen working in game.
* **F-E8 Crafting floor rules live in the app.** The addon can only show them; the toggle `craftFloor` is the only addon-side control.

## 2. Problem definition

The player must remember 14 `/pbf` and 2 `/afs` command forms to see the state of the addons and to change five behaviours. Diagnostics print internal counters in chat without saying what is wrong or what to do. Read-only information and controls that change state are mixed in the same commands.

## 3. Research questions

1. Which settings does the player actually change in ordinary play? (Measured: settings changed from default in the real saved file; in-game session.)
2. Can every diagnostic be expressed as a problem with an action, or are some only informative?
3. Which operations need a deliberate confirmation beyond today's?
4. Can the two addons share settings and diagnostics without a hard dependency?
5. Does a page that refreshes every few seconds cost noticeable frame time?

## 4. Expected discoveries and falsifiable hypotheses

| # | Expectation (brief §29) | Falsified if |
|---|---|---|
| H1 | Most players need a small fraction of the settings | the real saved file shows more than 5 non-default Advanced settings, or the PO changes Advanced ones in the in-game session |
| H2 | Some slash commands leave normal workflows | the in-game session still needs a slash command for a task covered by E |
| H3 | Some settings have unclear or overlapping semantics | no ambiguity found; candidates: `respectFloor` vs `waitAboveCheapest` vs `craftFloor` (three floors), `market` vs `tsmMarket`, `duration` Auto vs Sell-tab per-item duration |
| H4 | Diagnostics read better as actionable problems | the PO cannot say what to do for a shown issue without help |
| H5 | Some safety-critical operations need more deliberate confirmation | the existing single command is already adequate (e.g. resolve UNKNOWN is already refused while in flight) |

Alternative explanations to keep open: slash commands may be preferred by an experienced player (keep aliases); a dense chat dump may be faster for Claude-assisted debugging (keep Copy report).

## 5. Proposed solution

* **`SettingsUI.lua`**: replaces the built-in Settings page. Basic / Advanced switch; groups as in mockups E1/E2; badges for scope (per character), needs /reload, changed from default, changed by a test; numbers typed and range-checked (refused with a reason, never clamped silently); read-only rows for values owned by the app or the Scanner; Reset with an explicit list of what is reset.
* **`DiagUI.lua`**: replaces the built-in Diagnostics page. An issue list built from **providers** `{ id, severity, what, why, affects = {…}, action, checkedAt }` (same shape as D's `ns.Sync.Issues()`), sorted by severity; read-only status cards; a separate **Controls that change something** box; read-only Tools; Copy report (selected text box). Severity has a word and a dot, never colour alone.
* **Providers** (E): app data missing/stale/problem; versions; journal off / waiting / errors / overflow; UNKNOWN purchase; post waiting; event trace left on; setting changed by a test and not restored; rings full; storage estimate; AF window / DataExt errors; TSM bridge missing while on. From D (`ns.Sync`) when present: sync issues. From the Scanner API when present: scan incomplete, cooldown, not yet on disk.
* **Confirmations** as decided by the PO (§11.2); the earlier draft also confirmed safety-limit changes, which the PO did not ask for: those rows show their consequence inline instead.

## 6. Acceptance criteria

Automated (mock client): every setting in §1.1 classes E/A/D is reachable in the UI and writes the same value as its slash command; no button calls a posting, buying, bidding or cancelling function (hook test, as Diag.lua's); golden test that the effective settings and the Sell-tab suggested price are identical before and after opening and closing the pages without changes; each issue provider has a positive and a negative test; Copy report contains no account name, character list or prices.

In game (TC session, not a mock): the PO finds and changes each of the five former slash-only settings without help; each shown issue's action is understood; the window does not cover protected buttons; frame rate with the page open vs closed (measured, not assumed).

## 7. Risks

* Two writers of the same keys (Sell-tab gear and Settings page): both go through `ns.SetSetting`; test that each reflects the other.
* Scanner coupling: only through its public API; absent API = grey "not loaded".
* A setting change during a test run: recorded in the run's evidence by the Test Center already (temporary settings); E must not bypass it.

## 8. Residual limitations

Mockups are prototypes, not game screenshots. Memory and constant figures are estimates until measured in Forever. Usability claims need the in-game session.

## 9. Contracts agreed with the other workstreams (16-12-2026)

| With | Contract | E's use |
|---|---|---|
| D (Sync) | `ns.Sync.Issues()` → `{ id, severity = error/warning/info, what, why, affects = {…}, action, checkedAt }`; `ns.Sync.Summary()` → `{ state, line, appDataAt, receiptAt }`; `ns.Sync.Show()` | sync issues and the Sync card; fallback `TestCenter.ReceiptLine()` / `Journal.unacked` when `ns.Sync` is nil |
| F2 (Buy) | `ns.BuyUI.RESOLVE` (texts: "It arrived" / "Yes, it arrived", "It did not arrive" / "Yes, it did not arrive"), `ns.BuyUI.CanResolve()` | Diagnostics keeps its own Resolve control (useful at the mailbox, where the Buy tab is closed); calls only `ns.Buy.Resolve("bought"|"failed")`; shows "opened before a reload" when there is no `Buy.inflight`; same strings hard-coded until F2's file exists |
| F3 (Scanner) | `AuctionForeverScanner_API` `apiVersion = 2`: `GetSettings()`, `SetSetting(key, value)` → ok, err (only `houseOverride`, `keepFullScans` 1–3), `DiagLines()`, `Issues()` | Scanner rows of Settings and the Scanner card/issues; "Scanner not loaded / older Scanner" when absent |
| F1 (Sell) | Sell-tab Settings button stays the quick settings; both write through `ns.SetSetting`; F1 registers any new key itself | Settings page lists every key |
| Coordinator | report number, design-system tokens, how the built-in Diagnostics/Settings pages of `AFWindow.lua` are replaced | pending |

## 10. Mockups

`ux/e/` (prototypes, not game screenshots): E1 Settings Basic · E2 Settings Advanced · E3 Diagnostics overview · E4 UNKNOWN purchase resolution and journal-off confirmation · E5 Scanner incomplete scan and Copy report · E6 Diagnostic details · E7 Critical warnings · E8 Confirmation of consequential changes and Reset.

## 11. Product Owner decisions (16-12-2026)

Relayed by the coordinator from the PR 129 consolidated review (19:04) and the Reset decision card (18:40). Mockups E1/E2, E3, E4 approved; design system 31 approved; "proceed with implementation".

### 11.1 Settings
Basic = everyday preferences; Advanced = pricing constraints, crafting, integrations, diagnostics, technical. Journal status visible in Basic. Effective values shown. Scope shown (this character / all characters / Scanner / set in the app). Settings that differ from their default are identified; "Show only changed" kept. Settings that need /reload say so. All defaults and economic semantics preserved. No internal experimental parameter exposed without approval (DE confirmation is read-only).

### 11.2 Confirmations
Required for: disabling the Decision Journal; resolving an UNKNOWN purchase; Reset Basic settings; Reset all settings; manually enabling the event trace. Not required for: ordinary visual preferences, re-enabling the journal, disabling the event trace (unless a running test turned it on). Each dialog says what changes, for how long and how to undo; the confirm button names the action (never "OK").

### 11.3 UNKNOWN purchases
Existing protections kept; explicit two-step resolution; identity, quantity, cost and uncertainty shown; consequences of both answers explained; "Not now" at each step; identity and state revalidated at the final confirmation; no inference from bag counts; nothing resolved, retried or bought automatically.

### 11.4 Reset
Shows the affected settings and scope; never deletes evidence, journal records, purchase history, purchase counters, the open purchase or operational records; keeps safety constraints; refused while a test run is active (so no setting silently changes under a test).

### 11.5 Event trace
The confirmation explains the bounded ring (300 rows), that the oldest rows are dropped and why it is meant for a test step or a bug hunt; manual vs test-managed activation is distinguished (a row tag "managed by a test", and the off confirmation only when the running test turned it on); the Test Center's own save/restore of the previous state is unchanged and never asks.

## 12. Implementation

| File | What |
|---|---|
| `SettingsUI.lua` (new) | Definitions of every setting through `ns.SettingsRegistry` (kinds toggle/choice/number/readonly, level, scope, `reload`, `consequence`); groups per level; `Confirmation(def, value)` = §11.2; `Reset(level)` = §11.4 (`RESET_KEEP` journal switch, event trace, test panel place; character entries of the current character only); `/pbf reset` only prints what would be reset and how to confirm (changes nothing), `/pbf reset confirm` goes through `Reset("all")` with the page's rules (refused during a test run; other characters and records kept) — PO decision 17-12, review P1-B; the page (Basic/Advanced, Show only changed, count of changed settings, tags as words, numbers typed and refused with the registry's reason, refusals shown on a status line, Reload now when needed); the shared confirmation `Dialog` (optional second choice). Replaces the built-in page with `AF.ReplaceSection("settings", …)`. |
| `DiagUI.lua` (new) | Issue providers (§5) sorted by severity, a failing provider shown as "Not available"; each issue block: severity word and mark, what, why it matters, affects, what to do, when and from what it was checked; Details (technical lines); Status (read only) incl. saved-file constant estimate and addon memory ("Not available" when the client does not answer); Controls that change something (trace, journal, resolve, save and send), tagged "changes behaviour", using the Settings confirmations; Tools (read only): Post dry run, last 15 events, last purchase steps; Copy report (no character, realm or item names, no gold); refresh every 5 s while shown. Two-step UNKNOWN resolution (§11.3): `Snapshot`, `Identity`, `ResolveStep1/2`, `Resolve(outcome, snapshot)` refuses without a snapshot, passes `ns.Buy.OpenId` to `ns.Buy.Resolve(outcome, expectedId)` when F2's Buy offers it (review P0-112), when the open purchase is not the one shown, or while the game may answer. Replaces the built-in page. |
| `Diag.lua` | Post dry run uses the Sell tab's per-post duration (`UI:PostDurationIndex`), found by F1. |
| `.toc` | `SettingsUI.lua`, `DiagUI.lua` appended. |

Every reload button of E (Diagnostics "Save and send (reload)", Settings "Reload now") goes through the shared reload check (`TC.SaveEvidence`, else `TC.ReloadCheck`/`TC.CanSave`/`AuctionForever_ReloadCheck`; fail closed) and shows "Not now: <reason>" when refused (review P1-A). Slash commands keep working unchanged (`/pbf trace on` stays a deliberate typed command without a dialog; the confirmation applies to the window's control). No addon version bump; no change to `Core.lua`, `UI.lua`, `Buy.lua`, `Card.lua` or Scanner files.

## 13. Tests (mock client, lupa)

`addon/tests/test_diag_settings.py`: registry kinds and refusals (strict P1-102 contract); slash-only settings reachable; confirmations exactly §11.2; every default unchanged; Scanner settings with and without API v2; Reset (character settings, other characters, trace and records kept, refused during a test); issue providers positive/negative incl. external Sync/Scanner mapping and a failing check; storage estimate; Post dry run duration; two-step resolution (texts, "Not now" at each step, revalidation on changed identity, refusal while the game answers); Diagnostics page (quiet install says what was checked and shows memory as not available, issue block fields, Details, trace control confirmation, read-only tools, Copy report without names/gold/colour codes); golden test: opening both pages, switching levels, filters, tools and Copy report leave `PriceBrokerForeverDB` identical and call nothing that posts, buys, bids or cancels. Full addon suite after merging main (17-12): 638 tests OK, incl. the shared reload check cases (review P1-A) and /pbf reset confirm (P1-B).

## 14. In-game acceptance (to be done by the PO in Forever; not claimed here)

1. Open `/af settings`: find and change each former slash-only setting (floor wait, craft floor, TSM prices, journal, trace) without help; check the scope and "changed" tags; Show only changed; Reset Basic with the list shown; confirm another character keeps its settings.
2. Turn the journal off (dialog), on again (no dialog); turn the trace on (dialog) and off.
3. `/af diag` with no problem: summary says what was checked; memory value or "Not available".
4. With an UNKNOWN purchase (e.g. reload during a purchase): two steps, "Not now", then resolve; Buy works again.
5. Copy report: select, Ctrl+C, paste: no character/realm names, no gold.
6. Window placement does not cover protected buttons; frame rate with Diagnostics open vs closed.
