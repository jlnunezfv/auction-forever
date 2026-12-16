# 34 — 10G.2-E Diagnostics and Settings: audit and design (draft)

**Status:** audit and design, 16-12-2026. Awaiting Product Owner design feedback on the mockups (`ux/e/`). No Lua written yet.
**Branch:** `claude/10g2e-settings`, baseline `44b8eb9` (PR 126 merged).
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
| `maxRaisePercent` | Sell tab Settings | account | A | Advanced, number 0–200 |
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
| `/pbf reset` | wipes shared settings | **changes state** | "Reset all settings…" with confirmation |
| `/afs diag` | Scanner diagnostics | read | Scanner card (via Scanner API) |
| `/afs scan [force]` | asks the server | **game action** | not in Diagnostics (Scanner owns it) |

Every slash command stays as an alias.

### 1.3 Findings in the code (to be confirmed by tests before relying on them)

* **F-E1 `/pbf reset` does not reset per-character settings.** It clears `db.settings`, but `InitDB` re-applies `db.charSettings[<char>]`, so `sellWithin`, `priceMode`, `undercutPercent` and `market` survive a reset for the current character. The UI must say what Reset covers, or Reset must also clear the character's entries (a behaviour change: proposal only, PO decision).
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
* **Confirmations** for: turning the journal off; resolving an UNKNOWN purchase (two steps, F2's words); Reset; turning on the event trace outside a test (says it fills in minutes).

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
