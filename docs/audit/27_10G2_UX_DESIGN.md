# 27 — 10G.2 Addon UX Redesign and Operational Validation Experience: design proposal

**Status:** version 2, 16-12-2026. Version 1 (f3aa98c) was reviewed by the Product Owner the same day: the architecture was approved in general, with decisions and corrections now in **§17, which prevails over §1-16 wherever they differ**. **Nothing is implemented.** No code, pricing, strategy, calibration, correction flag, journal contract or setting is changed by this document. D1 stays neutral, D4 stays disabled. Implementation starts only after the Product Owner's explicit approval of this proposal (or of a revised version).

**Scope.** Price Broker Forever 2.10.1 and Auction Forever Scanner 1.9.0 (Interface 16001), the desktop app at `main` 35775ac (PR 120 merged). Forever UI facts checked against `Gethe/wow-ui-source`, branch `forever`, build 1.60.1 (71427, 14-12-2026).

**Visual mockups:** `docs/audit/ux/` (PNG renders of `docs/audit/ux/mockups.html`). They are layout proposals drawn in HTML, **not** game screenshots.

Contents

1. Method and specialist panel
2. Current-state UX audit
3. Prioritized usability findings
4. Hypotheses: confirmed, refuted, open
5. Proposed information architecture
6. User journeys and interaction flows
7. Wireframes and visual mockups
8. Test Center design (in game)
9. Desktop Validation Center design
10. Technical feasibility assessment
11. Measurement and usability acceptance criteria
12. Implementation PR breakdown (quick vs contract-changing)
13. Migration and compatibility strategy
14. Updated roadmap
15. Disagreements and how they were resolved
16. What this proposal does not do
17. Version 2: review decisions and corrections (prevails)

---

## 1. Method and specialist panel

The audit was done by reading the code of both addons and the app (not their documentation), the in-game test plan (05), the PR 6/8 test sheets and their recorded results (`P0_results.md`, `J_pruebas_en_juego_2.10.0.md` v3), and the PR 10G readiness report (26 §13). Every finding names its evidence. Where a statement is a judgement rather than an observation it says so.

| Role | Main question asked of the design |
|---|---|
| Senior UX/UI designer | What does the player need to see first, and what can be removed? |
| Game interface designer | Does it fit the auction house window and the rhythm of play (short sessions, many clicks)? |
| WoW Forever addon specialist | Can Forever actually do it (API, templates, SavedVariables, taint, protected calls)? |
| Product manager | Which user need does each feature serve, and what is the smallest version that serves it? |
| QA / operational testing | Can a test be executed without missed steps, and is the evidence unambiguous? |
| Data engineer | Where does evidence live, how does it reach the app, how is it identified and hashed? |
| Software architect | Which component owns which responsibility; what is the contract between them? |
| Statistician / experimental design | Can the UX itself bias the evidence or break the preregistered protocol? |

Evidence labels used below: **[code]** read in the source at 35775ac; **[run]** observed in a recorded test session; **[api]** verified in the Forever UI source; **[judgement]** an expert opinion, not an observation; **[unverified]** must be checked in game before it is relied on.

---

## 2. Current-state UX audit

### 2.1 Inventory of surfaces

**Price Broker Forever 2.10.1** — 16 Lua files, ~10,800 lines [code].

| Surface | Where | What it does |
|---|---|---|
| "Price Broker" AH tab | `UI.lua` | Settings bar (2 rows: `Settings` button + one-line summary + price age; scanner strip with `Scan now` and `Send to the app (reloads the game UI)`), collapsible settings box (market, sell within 2/8/24 h, duration Auto/2/8/24, price mode Smart/App/Undercut/Flip, undercut %, never below floor, never below cheapest, scanner house), bag list grouped by class with the sell queue on top, item detail (app price card: tiles, chances, notes, floor/max grid, timing banner, own-auction history), current auctions list (click to undercut), post box (quantity, money input, duration button, totals, SELL/WAIT decision line, "Why:" line, Post). |
| "Broker Buy" AH tab | `Buy.lua` (BuyUI) | Buy list in 3 sections (your buy list, craft materials, flips found by the app), budget header, entry detail (limits, units still wanted, info blocks), Buy → quote → Confirm/Cancel, statuses ("not listed", "no answer"), next entry after purchase. |
| Gear plan | `Data.GearPlan` → sell card | Post-or-not plan for gear (price, hours, variant history), rendered inside the sell card and decision line. |
| Crafting | `Crafting.lua`, `CraftCost.lua` | No window. Records recipes when a profession window opens; prints a craft-list reminder in chat; craft cost floor shown in the sell card rows. |
| Gold ledger | `Ledger.lua` | No window. `/pbf gold` prints session gold by source in chat. |
| Decision Journal | `Journal.lua` | No window. `/pbf journal` prints two dense status lines; the load line shows a journal part only at ≥75 % full. |
| Diagnostics | `Diag.lua` | No window. `/pbf diag`, `/pbf diag post`, `/pbf trace on|off`, `/pbf events`, `/pbf trace` (buy trace), `/pbf mark <test>`. |
| Chat | 52 `Print` calls | Load line (version, price age, market, queue, buy list, settings summary, journal part), AH-open line, command answers. |
| Slash commands | `Core.lua` | 19 sub-commands. Five behaviours are reachable **only** by slash command: `floorwait`, `craftfloor on|off`, `tsm on|off|auto|<market>`, `journal on|off`, `trace on|off`; plus `buy bought|failed` (resolve an UNKNOWN purchase). |
| Settings | `ns.DEFAULTS` | 19 top-level keys; some per character (`db.charSettings`). No entry in the game's Options window. |

**Auction Forever Scanner 1.9.0** — 6 files, ~1,560 lines [code].

| Surface | Where | What it does |
|---|---|---|
| Own window 580×480 | `UI.lua` | Shown only when Price Broker is absent (`PriceBrokerForever_ScannerStrip`). House button, `Scan all auctions`, `Send to the app`, recent scans list (Started, Took, Auctions, House, Status), colored message box, cooldown line. |
| Strip in Price Broker | `API.lua` + PB `UI.lua` | One line of status + `Scan now` + `Send to the app`; tooltip with details. |
| Slash | `/afs`, `/afs scan [force]`, `/afs diag` | `diag` prints cooldown, last scan expected/saved/holes, saved counts, "not yet written to disk". |
| Mail reading | `Mail.lua` | Silent; results appear in the app after import. |

**Desktop app (validation-related)** [code].

| Surface | What it shows | What it lacks |
|---|---|---|
| Sidebar sync tiles + addon version buttons | Download API / Import in-game with HH:MM and freshness dot; Scanner / Price Broker installed version and one-click update. | Whether the last import contained journal records, test markers or errors. |
| Data & health › In-game scans | Scans, auctions of a scan, API matching. | Journal, traces, test evidence. |
| Data & health › Log | App log and profiling reports. | Addon-side events. |
| Results › App accuracy ("Checks of the method") | Calibration and method checks with tiles, explanations, Reconfigure windows. | Readiness gate, operational acceptance, coverage by horizon/family. |
| Command-line engines | `readiness10g`, `validationbaseline`, `dataquality`, `pitbacktest`, `labelintegrity`, `selectionbias`, `truthset`, `demandfactors`, `correctionimpact`, `holdout` … | **No GUI at all.** Each run is done by Claude on a backup copy in the device VM; reports are JSON files in project folders. |
| Decision Journal import | `decisionjournal.py`: coverage, opportunity coverage, conflicts, ack ranges written back as `journalAck` in Data.lua. | Visible only through CLI reports. |

### 2.2 How a test is executed today (observed)

Reconstructed from the P0 part A/B, J-01..J-11 (2.8.0) and the 2.10.0 v3 sessions [run]:

1. Claude writes a Spanish Markdown test sheet in project files, using the player's **bags read from the last saved file** (sheet v3 had to be rewritten because the bags had changed: "Usé las bolsas de ayer").
2. The player reads the sheet outside the game, types `/pbf mark <ID>` by hand, performs the steps, and must remember hidden rules ("do not look at any of Jhul's items until 21:35", "an interrupted opportunity closes only after 6 h unseen").
3. The player does `/reload` (or logs out) so the game writes SavedVariables, and reports "ok" in the thread.
4. Claude obtains a **read-only copy** of `WTF\Account\<acc>\SavedVariables\PriceBrokerForever.lua` through the device connection, imports it with the app's code into a **scratch database** (`work\p5\claude-j-check.py`), reads `buyTrace`, `postLog`, `dj` and the ledger, and writes the verdict into `P0_results.md`.
5. The device shell limit (180 s) prevented parts of the restore test; the device being offline blocked J-19 verification for hours.

Consequences: verification depends on Claude, a device connection and a scratch import; the player cannot see a verdict in game; evidence lives in hand-written Markdown with no hash; a single planning mistake (J-20 `journal off` mid-session) invalidated three other cases (S-10, S-16, J-17).

### 2.3 Data synchronization today

* **Addon → app:** only when the game writes SavedVariables (`/reload`, logout, crash-safe points). The app imports every 5 min [code: `addonjob`].
* **App → addon:** Data.lua in `AddOns\PriceBrokerForever_Data`, read at load. It already carries `journalAck` (exact acknowledged seq ranges) [code: `broker_export.py:352`].
* **Not imported at all:** `PriceBrokerForeverDB.eventTrace` and `buyTrace` (no Python reference to either key) [code]. Test evidence therefore never reaches the app's database.
* The player has no in-game view of "what the app has already seen": acknowledgement is visible only as the journal's "waiting for import" count in `/pbf journal`.

### 2.4 Screen space

The AH frame is shared with Blizzard's own tabs and other addons' tabs (second tab row when it overflows, PR 34). Price Broker already removed rows (auctions list 9 → 7, `FitRows`) and fixed overlapping text (PR 65) [code]. The settings box pushes the bag list and detail down when open. There is no room to add a permanent test panel inside the tab without removing something [judgement, backed by the PR 65 history].

### 2.5 Terminology (Python vs Lua vs docs)

| Concept | Addon (Lua UI) | App (Python UI) | Docs / code |
|---|---|---|---|
| Neutral auction house | "Blackwater" (scanner house button) | "Neutral" | `neutral`, Blackwater |
| Price horizon | "Sell within 2/8/24 h" | "horizon", "Within N h" | `p2/p8/p24`, `h` |
| Method checks page | — | sidebar "App accuracy", page title "Checks of the method" | `checks` |
| Diagnostics | `/pbf diag`, "Diagnostics" | "Data & health" | Diag, dataquality |
| Journal actions | POST / OVERRIDE / WAIT / NONE / VENDOR / DISENCHANT / UNRESOLVED only in chat lines | not shown | `a`, `rk` |
| Buy feature | "Broker Buy" tab, "buy list" | "Buy list", "Flips" | `my_shopping` |
| Recommendation | "SELL / WAIT" decision line | "Decision" column (verb + reason) | `rk`, `rec` |
| Market | "Market" (Auto / pve_horde …) | "Auction house shown now" | market key |

---

## 3. Prioritized usability findings

Severity: **P0** blocks reliable evidence; **P1** causes errors or large effort; **P2** friction; **P3** polish. "Fix type": **Q** quick (no contract change), **C** needs a Decision Journal / data contract change (10G.3).

| ID | Finding | Evidence | Severity | Fix type |
|---|---|---|---|---|
| UX-01 | Test evidence (`eventTrace`, `buyTrace`, marks) is never imported by the app; every verdict needs Claude to copy and parse the SavedVariables by hand. | [code] no Python reads these keys; [run] P0/J sessions | P0 | Q |
| UX-02 | A test is started by typing `/pbf mark <ID>`; there is no "end of test", no run id, no link between a mark and the result. A forgotten or mistyped mark makes the evidence ambiguous. | [code] `Core.lua` mark; [run] sheets | P0 | Q |
| UX-03 | Test prerequisites are checked by a human against stale bag data; hidden state rules (6 h staleness, 7-day "looked at", `journal off` interrupts every open opportunity) are not visible in game. | [run] sheet v3 "mis errores"; [code] `Journal.Interrupt`, `Stale` | P0 | Q (visibility) |
| UX-04 | The player cannot see in game whether the app has received and accepted the data of a test (ack, import errors, conflicts). | [code] ack only as a count in `/pbf journal` | P1 | Q |
| UX-05 | Five behaviours and the event trace are reachable only by slash command; diagnostics require remembering 8 commands. | [code] `Core.lua` | P1 | Q |
| UX-06 | `/pbf journal` and `/pbf diag` print dense multi-clause lines (one line holds 11 numbers). | [code] `Journal.StatusLines` | P1 | Q |
| UX-07 | The validation engines (readiness gate, validation baseline, data quality, coverage) have no GUI; the player cannot see readiness, coverage or operational acceptance without Claude. | [code] CLI only | P1 | Q |
| UX-08 | No in-game answer to "which addon / data / app versions are compatible right now?" beyond the load line. | [code] | P2 | Q |
| UX-09 | Settings are split across the tab's settings box, per-character settings, slash commands and the app's Settings, with no single place to see effective values. | [code] | P2 | Q |
| UX-10 | The sell card shows many numbers (tiles, chances, grid, banner, history) before the decision; the decision line sits in the post box at the bottom. | [code] `SellBlocks`, `Decision` | P2 | Q |
| UX-11 | Gold ledger, inventory and crafting have chat output only. | [code] | P3 | Q |
| UX-12 | Terminology differs between addon, app and docs (§2.5). | [code] | P2 | Q |
| UX-13 | Decisions made while executing a test are indistinguishable, in the journal, from ordinary decisions; a test can therefore contaminate an evaluation cohort. | [code] record v2 has no test field | P0 for 10G.5 | Interim Q (time intervals), final C |
| UX-14 | The journal records one chance at the "Sell within" horizon and no model family (`cs`), so no UI can show forecast coverage by horizon/family from journal data. | [code] 26 §5, readiness real run | P1 | C |
| UX-15 | Scanner status is a single line; scan failures and "not yet written to disk" need `/afs diag`. | [code] | P2 | Q |
| UX-16 | Version updates are possible from the app, but an addon/Data.lua mismatch is detected only by the player reading the load line. | [code] `addonupdate.py`, `LoadReport` | P2 | Q |

---

## 4. Hypotheses: confirmed, refuted, open

| Hypothesis (brief §7) | Verdict | Evidence and nuance |
|---|---|---|
| Operational testing requires too many manual steps. | **Confirmed** | 5-step loop in §2.2 including a hand-made scratch import per session; three cases spoiled by one planning error. |
| Diagnostics are more extensive than their accessibility suggests. | **Confirmed** | 8 diagnostic slash commands, a 300-row event ring, a buy trace, 10+ CLI engines; none has a window. |
| A guided test workflow reduces missed steps and ambiguous evidence. | **Plausible, not demonstrated** | The failure modes observed (stale bags, forgotten rules, mid-session `journal off`) are exactly what prerequisite checks and run ids prevent. The reduction must be measured (§11), not assumed. |
| A consistent information architecture can simplify both addons. | **Partly confirmed** | Duplicated controls exist (market in two places, scanner house in the PB settings box, settings in slash commands). But the two addons must stay separate programs (failure isolation, SavedVariables size, the scanner's constant-overflow history, PR 54). Simplify the *UI*, not the *architecture*. |
| Separating Player, Testing and Diagnostics modes reduces cognitive load. | **Partly refuted as stated** | Hard modes that replace the sell tab would force mode switches *during* tests, which run inside ordinary play (sell, vendor, mail). Recommended instead: one Player UI always, plus a Testing *layer* (strip + side panel) and a Diagnostics *window*. See §15 D1. |
| Better UX may improve evidence collection during ordinary gameplay. | **Two-sided** | It can improve *completeness and integrity* (fewer gaps, interruptions, unacknowledged records). It must **not** aim to raise the share of posts at the recommended price: that would change the behaviour the journal measures (only 69/430 posts were at the app price, 26 §8) and is a policy intervention, not a UX fix. See §15 D4. |
| Some functionality should be consolidated rather than expanded. | **Confirmed** | §12 removes or merges more controls than it adds in Player Mode. |
| Forever UI, event and SavedVariables constraints may require alternative designs. | **Confirmed** | No clipboard for addons (restricted), SavedVariables written only at reload/logout, constant budget, TOC read only at client start, no Post confirmation dialog in Forever (S-12/S-14 N/A). Each changed the design (§10). |
| Contrary: the problem is the journal contract, not the UX. | **Confirmed for forecast coverage** | Coverage by horizon and family (UX-14) cannot be fixed by UI; it needs 10G.3. The Validation Center will show it as "not recorded" until then. |

---

## 5. Proposed information architecture

### 5.1 Principles

1. **One home per job.** Selling, buying, testing and diagnosing each have exactly one place.
2. **Decision first, numbers on demand.** The Player UI leads with what to do and why; the numbers stay one click away.
3. **Layers, not modes.** Testing and Diagnostics add surfaces; they never replace or alter the Player UI or what it recommends.
4. **Observed / inferred / unavailable** are always visually distinct (solid, outlined, grey "not recorded").
5. **The app decides verdicts; the addon captures evidence.** The addon never shows "Passed" on its own.
6. **Every protected action stays a player click** (Post, Buy, Confirm, Cancel). The redesign adds no automation.

### 5.2 In-game structure (Price Broker hosts the shared hub)

```
Auction house window
├── Tab "Sell"          (was "Price Broker")      Player
├── Tab "Buy"           (was "Broker Buy")        Player
└── (no new AH tab)

Testing layer (only while Testing is on)
├── Test strip          one line above the tab content: active test, step n/m, Stop
└── Test Center panel   side panel docked to the right of the AH frame (also opens outside the AH)

Auction Forever window  (/af, minimap-free button on the Sell tab, Options › AddOns entry)
├── Overview            versions, data age, sync/ack state, warnings (Player can read it)
├── Tests               = Test Center (catalog, runs, history)            Testing
├── Diagnostics         versions, identity, export, freshness, scanner,   Diagnostics
│                       journal, pending, conflicts, budget, sync, trace
└── Settings            every addon setting incl. today's slash-only ones
```

The Scanner keeps its own addon, data file and `/afs` commands. Its UI is the strip in the Sell tab (as today) plus a "Scanner" section in Diagnostics; its own window stays only for players without Price Broker.

Names: the tab labels become **Sell** and **Buy** (shorter, they fit the shared tab row better); the window is **Auction Forever**; the neutral house is shown as **Neutral (Blackwater)** everywhere.

### 5.3 Desktop structure

The existing 5 destinations stay. One sub page is added under **Data & health**: **Validation Center**. "Results › App accuracy" keeps the method checks and links to the Validation Center for readiness. No second statistical or accounting engine is introduced: every number on the new page comes from an existing module (§9.3).

---

## 6. User journeys and interaction flows

### J1 — Sell an item (Player, everyday)

```
Open AH → Sell tab (queue first) → click item
   → decision header: "SELL at 1g 20s · 8 h" or "WAIT · cheapest is below your floor"
   → [Post] (one click, unchanged protected call) → next item from the queue
```
Changes: decision header at the top of the detail; tiles/grid/history collapsed under "Details"; settings box replaced by a compact chip row ("Smart · 8 h · Auto") that opens the Settings page. No pricing change.

### J2 — Buy from the list (Player)

Unchanged flow (select → Buy → quote → Confirm). Changes: the guard messages ("Only N listed at or under your limit", "price asked more than 30 s ago") move from the bottom line to a coloured banner next to Confirm; an UNKNOWN purchase shows a banner with two buttons "It arrived" / "It did not arrive" (same as `/pbf buy bought|failed`, still a player decision), plus a reminder to `/reload` afterwards.

### J3 — Run a test (Testing)

```
App: Validation Center › Tests › "Prepare session"  ─┐ (catalog + bags from the last import)
                                                     ▼
Data.lua carries the session plan (test ids, items found in bags, order, blocked reasons)
                                                     ▼
Game: /reload → Auction Forever › Tests → session "A, 16-12"
   → test J-12 card: prerequisites (auto-checked ✓/✗, player-confirmed ☐), steps
   → [Start test]  (writes run record + start marker, turns the trace on for the run)
   → player follows steps; strip shows "J-12 · step 2/3 · Stop"
   → [Stop test] → observation questions (Yes / No / Not sure + note)
   → run state: "Evidence captured — waiting for the app"
   → [Send to the app] (reload)                                 
App: import → assertions engine → technical result per assertion
   → run shown "Technical: PASS / FAIL / INCONCLUSIVE · Player: observed OK"
   → reviewer (Product Owner) accepts or rejects → "Accepted" / "Rejected"
Game (next /reload): the Tests list shows the app's result for J-12
```

### J4 — Something looks wrong (Diagnostics)

Player opens Auction Forever › Diagnostics → the top card is the worst problem ("Data.lua is 31 h old", "3 journal records waiting for the app since 2 days", "scanner: 1 scan not yet written to disk"). Each card has a one-line meaning and the action ("Open the app and press Import in-game", "Send to the app"). "Copy report" selects a text box with the full report for Ctrl+C (addons cannot write the clipboard, §10).

### J5 — Operational acceptance review (desktop, 10G.4)

Validation Center › Operational acceptance: criteria list with live status (observation window, linked share, unexplained gaps, required in-game cases), each criterion linked to its evidence; "Build evidence package" writes a folder with a manifest and SHA-256 of every file; the reviewer's decision is recorded separately (§9.4). The package's SHA-256 is what the 10G manifest's `operational_acceptance.evidence` points to (verified by `readiness10g.verify_acceptance`).

---

## 7. Wireframes and visual mockups

Rendered mockups (HTML → PNG, not game screenshots): `docs/audit/ux/`.

| File | Shows |
|---|---|
| `ux/01_sell_player.png` | Sell tab, Player: decision header, collapsed details, chip row, scanner strip |
| `ux/02_sell_testing.png` | Same tab with the Testing layer: test strip and docked Test Center panel |
| `ux/03_test_center.png` | Auction Forever window › Tests: session plan, test card, run states |
| `ux/04_diagnostics.png` | Auction Forever window › Diagnostics: problem cards and sections |
| `ux/05_validation_center.png` | Desktop Validation Center |
| `ux/06_sell_states.png` | (v2) Sell detail in six states: SELL, WAIT, override, no app data, stale data, chance for another quantity/horizon |
| `ux/07_test_panel_compact.png` | (v2) Test panel collapsed, detached at a vendor, and a paused multi-session run |

### 7.1 Sell tab, Player (wireframe)

```
┌ Sell ─ Buy ─ (Blizzard tabs …) ───────────────────────────────────────────────────────┐
│ Smart · 8 h · Auto duration · PvE Horde        prices 2 h old ●   [⚙]                   │
│ Scanner: last scan 14:02 complete · next in 6 min   [Scan now] [Send to the app]        │
├──────────────────────────┬──────────────────────────────────────────────────────────────┤
│ SELL QUEUE (3)           │ Linen Cloth ×60                                              │
│ ▸ Linen Cloth     21c    │ ┌──────────────────────────────────────────────────────────┐ │
│   Sungrass        1s 4c  │ │ SELL  at 21c each · 8 h        why: app price, 80 % in 8 h│ │
│ TRADE GOODS              │ └──────────────────────────────────────────────────────────┘ │
│   Wildvine        WAIT   │ Current auctions (7)            [Details ▾ app prices, history]│
│   Red Power Crystal WAIT │  21c ×200  22c ×40  …                                        │
│ CONSUMABLES …            │ ┌ Qty [20] Price [0g 0s 21c] Duration [8 h]  Deposit 3c ┐   │
│                          │ │                                       [ Post ]          │   │
└──────────────────────────┴──────────────────────────────────────────────────────────────┘
```

### 7.2 Testing layer (wireframe)

```
┌ AH frame (Sell tab, unchanged) ────────────────────────────┐┌ Test Center ─────────────┐
│ ▣ TEST J-12 · step 2 of 3 · trace on · 01:42   [Stop test] ││ Session A · 16-12        │
│ … the Sell tab exactly as in Player …                      ││ J-12 Vendor sale    ▶ run │
│                                                             ││  ✓ journal on            │
│                                                             ││  ✓ Stag Meat ×7 in bags  │
│                                                             ││  ☐ merchant open (you)   │
│                                                             ││ Steps                    │
│                                                             ││  1 ✓ look at it in Sell  │
│                                                             ││  2 ▶ sell all 7 to vendor│
│                                                             ││  3 ○ /reload (button)    │
│                                                             ││ Then the app checks:     │
│                                                             ││  · VENDOR record confirmed│
│                                                             ││  · ledger exact 2s 10c   │
└─────────────────────────────────────────────────────────────┘└──────────────────────────┘
```

### 7.3 Diagnostics (wireframe)

```
┌ Auction Forever ─ Overview · Tests · Diagnostics · Settings ──────────────────────────┐
│ ▲ 3 journal records waiting for the app since 14-12 21:40   → Send to the app       │
│ ● Data.lua 2 h old, format 1, 4,812 items, loads OK                                  │
│ ● Versions: Price Broker 2.11.0 · Scanner 1.10.0 · Data 2026.12.16.1302 · app 2.0.x  │
├ Identity ─ Data & export ─ Scanner ─ Journal ─ Pending ─ Storage ─ Sync ─ Trace ──────┤
│ Journal   on · 2 waiting / 2000 · 0 overflow · 27 open (max 400) · 0 errors           │
│           interrupted: 0 · VENDOR/DE: operationally unvalidated                      │
│ Storage   PriceBrokerForever.lua ≈ 1.7 MB at last save · est. 15,100 constants       │
│           of 150,000 project limit (262,143 hard)          ▓▓░░░░░░░░ 10 %           │
│ [Copy report]  [Trace: off ▸ on]  [Dry run of Post]                                   │
└───────────────────────────────────────────────────────────────────────────────────────┘
```

---

## 8. Test Center design (in game)

### 8.1 Catalog

* **Source of truth:** `docs/audit/tests/catalog.json` in the repository (new), generated from the approved plan (05 and the PR 6/8 sheets). Each test: `id` (e.g. `J-12`), `title`, `version`, `area`, `severity`, `prereqs[]`, `steps[]`, `observations[]` (questions for the player), `assertions[]` (ids of app-side technical checks), `acceptance` (which kinds of evidence a Pass needs), `risk` (gold at risk), `conflicts` (tests that must not run in the same session, e.g. anything with `journal off`).
* **Delivery to the game:** the app writes the catalog subset needed for the next session into Data.lua (`tests = { catalogVersion, catalogSha, plan = {...} }`), one packed string per test to respect the constant budget. Old addons ignore the field.
* **Fallback:** if Data.lua has no tests, the Test Center shows "No test session prepared in the app" and still allows a free **ad-hoc run** (title typed by the player), which yields evidence but can never be Passed (no assertions).

### 8.2 Prerequisites

Three kinds, shown differently:

| Kind | Example | Shown as |
|---|---|---|
| Auto-checked in game | addon version ≥ 2.11.0; journal capture on; item X ≥ 7 in bags; AH open; trace on; key not looked at in the last 7 days | ✓ / ✗ with reason; Start disabled while a required one is ✗ |
| Checked by the app when preparing | item present in last import; no conflicting test in the session; Data.lua fresh | ✓ / ✗ printed in the plan |
| Player-confirmed | "a second person is ready to list cheaper" (B-05) | ☐ checkbox; recorded as player statement, not as a fact |

Hidden state rules become explicit prerequisites (UX-03): e.g. "not looked at in the last 7 days" is computed from `dj.closed` / `dj.open` in game.

### 8.3 Run lifecycle and states

```
not_run → ready (prereqs ok) → running → captured → (reload) → imported
       → technical: pass | fail | inconclusive | blocked
       → player observation: ok | not_ok | unsure | none
       → acceptance: accepted | rejected | pending
```

Final displayed status (app computes it; the addon only mirrors the app's answer):

| Status | Rule |
|---|---|
| **Not run** | no run record |
| **Blocked** | a required prerequisite failed, or the run was stopped with a blocking reason (e.g. no second player) |
| **Inconclusive** | evidence missing or ambiguous (trace gap, conflicting records, run interrupted by `/reload` mid-step without markers, test window overlapped another run) |
| **Fail** | any required technical assertion failed, **or** the player observed a failure that the assertions did not cover (flagged for review) |
| **Pass (technical)** | every required assertion passed and the player observation is not "not_ok" |
| **Passed** | Pass (technical) **and** independent acceptance recorded by the reviewer |
| **N/A** | the reviewer records that the mechanism does not exist in Forever (as S-12/S-14), with a note |

Completing the steps never changes the status by itself. A test with no automatable assertion (e.g. visual layout) can reach at most "Player observed OK — awaiting acceptance".

### 8.4 Evidence captured in game (no journal contract change)

* **Run record** in `PriceBrokerForeverDB.testRuns` (ring of 60, one packed string each): `runId` (install:session:n), `testId`, `catalogSha`, `startedAt/GetTime`, `stoppedAt`, prerequisites snapshot (auto results), player answers, addon versions, character, market, `traceWasOn`, `reloadsDuring`.
* **Markers:** Start/Stop write `mark` rows into the existing event ring and buy trace (as `/pbf mark` does today) with the run id. The trace is switched on for the run and restored afterwards.
* **Trace import:** the app starts importing `eventTrace` and `buyTrace` (UX-01) into new evidence tables keyed by install/session/seq; read-only for the engines.
* **Screenshots (optional):** a "Screenshot" button calls the game's `Screenshot()` (unrestricted in Forever [api]); the run records the time so the app can match the file in `Screenshots\` by timestamp. Optional evidence, never required for a technical Pass.

### 8.5 Contamination guard (statistics)

Until 10G.3 adds an explicit field, the app derives **test windows** from run Start/Stop markers. Any journal decision whose time falls inside a test window, or whose opportunity was touched inside one, is tagged `in_test_window` by the import and assigned to the **exploratory** cohort by `readiness10g.cohorts()` (one new exclusion reason; denominator kept). 10G.3 replaces this with an explicit `tr` (test run id) field in the record. The tagging rule is part of the preregistration update (version bump + new pinned hash) because it changes cohort assignment.

### 8.6 Evidence packaging

The app, not the addon, builds packages: `<data>\evidence\<session>\` with the SavedVariables copy used, Data.lua, the imported rows of the run (JSON), assertion results, the reviewer decision, and `manifest.json` listing every file with SHA-256. This is the same folder convention `readiness10g.verify_acceptance` already reads (document + sha256 inside the evidence root).

---

## 9. Desktop Validation Center design

### 9.1 Placement

Data & health › **Validation Center**, one page with a left list of sections and a summary bar ("Readiness: NOT READY · Operational acceptance: not passed · 7 tests pending").

### 9.2 Sections

| Section | Content | Source (existing engine) |
|---|---|---|
| Summary | worst problems first; links | all below |
| In-game tests | catalog with status per test (§8.3), runs history, evidence, assertion details, "Prepare session" (writes the plan into the next Data.lua), "Record review" | new `testcenter.py` (catalog + assertions only; assertions query existing tables: `my_posts`, journal tables, `goldledger`, `my_buys`, mail results, imported traces) |
| Operational acceptance | criteria (7-day window, ≥95 % linked, 0 unexplained gaps, required cases), status, evidence package builder | `decisionjournal.coverage`, `opportunity_coverage`; test statuses |
| Journal coverage | decisions by action, linked / unlinked, conflicts, overflow, waiting for ack | `decisionjournal.coverage`, `opportunity_coverage` |
| Forecast coverage | by horizon (2/8/24 h) and family (`cs`): "not recorded in journal record v1/v2" until 10G.3 | `readiness10g.journal_funnel`, `horizon_usage` |
| Readiness gate | track status, funnels, cohorts with exclusions and denominators, manifest status (draft / structurally valid / independently approved), protocol outputs implemented / not | `readiness10g.compute`, `manifest_status`, `PROTOCOL_OUTPUTS` |
| Outcomes | pending vs mature outcomes, identified vs bounds | `outcomes`, `readiness10g.identify` |
| Experiment progress | windows, counts against preregistered requirements, projections labelled "planning projection, not a statistical bound" | `readiness10g.requirements`, `planning_projection` |
| Guardrails and anomalies | data quality flags, timing-uncertain share, duplicates, conflicts | `dataquality`, `validationbaseline` |
| Version compatibility | installed addons, Data.lua format, app series, record versions present, allowed versions of the manifest | `addonupdate`, `codeidentity`, manifest |

### 9.3 Rules

* **One engine.** The page calls existing functions; it never re-implements a metric. If an output is not implemented the page says "not implemented" (as `PROTOCOL_OUTPUTS` does).
* **Read-only, background.** Runs in the statistics process (PR #12 architecture) on the published DBs, with progress, never on the live write path. The heavy readiness compute (~15 s on the real backup) runs on demand and is cached with its input hashes.
* **Provenance on every number:** run id, input hashes, code hash (`codeidentity`).
* **No buttons that change strategy, pricing, flags or calibration.**

### 9.4 Independent acceptance

The reviewer's decision ("Accepted", "Rejected", "N/A", note, date) is stored in a separate table with the evidence package's SHA-256, and is the only way a test reaches **Passed**. In this project the reviewer is the Product Owner; Claude never records it.

---

## 10. Technical feasibility assessment

| Need | Forever capability | Verdict / design consequence |
|---|---|---|
| Window outside the AH | Plain frames work (scanner window) [code] | Feasible |
| Options › AddOns entry | `Settings.RegisterCanvasLayoutCategory` / `RegisterAddOnCategory` present [api] | Feasible; the Settings page is also reachable from the tab |
| Scrolling lists | `ScrollBox` linear view present [api]; PB uses its own `ScrollList` [code] | Keep own list (proven); ScrollBox optional |
| Copy report to clipboard | `CopyToClipboard` has `HasRestrictions = true` [api] | Treat as unavailable: selectable EditBox + "press Ctrl+C" |
| Compact evidence strings | `C_EncodingUtil` (CompressString, Base64, CBOR) present [api] | Feasible; optional; one string per record keeps the constant budget (as the journal) |
| Screenshot evidence | `Screenshot()` unrestricted [api] | Feasible as optional player-triggered evidence |
| Addon → app | SavedVariables only at reload/logout [code, known WoW behaviour] | "Send to the app" stays a reload; strip shows "not yet written" |
| App → addon | Data.lua read at load; a new file in the `_Data` TOC needs a client restart [unverified] | Put tests and receipts **inside Data.lua**, never in a new file |
| Constant budget | 262,143 per chunk; real PB file ≈ 15,100 with full journal [run]; project limit 150,000 | Test runs: ring 60 × 1 string ≈ 60–200 constants. Trace ring unchanged (300). Budget shown in Diagnostics |
| Data.lua size | checked by `luacheck.py` before replacing the file [code] | Catalog plan ≤ 40 tests × 1 string |
| Protected actions | Post/Buy/Confirm need hardware clicks | Unchanged; Test Center never calls them |
| Post confirmation dialog | Forever posts without it (S-12/S-14 N/A) [run] | The Post button is the explicit confirmation; keep it a deliberate click, never auto-next-post |
| Taint | Hooks are `hooksecurefunc` only [code] | New panels are insecure frames; no secure templates needed |
| AH tab row | Shared with other addons (second row logic) [code] | No new AH tab; testing is a side panel |
| Bag reading for prerequisites | Already read at AH/merchant show [code] | Feasible; computed on demand only (no polling) |

Performance: prerequisites and Diagnostics are computed when the panel opens or once per second while visible (as the scanner strip). No change to load time beyond parsing a small Data.lua field.

---

## 11. Measurement and usability acceptance criteria

With one player, usability evidence is **within-subject and descriptive**: before/after counts on the same kinds of tasks, no inferential claims (statistician). The baseline is the recorded P0/J sessions.

### 11.1 Operational testing (primary)

| Measure | Baseline (observed) | Target | How measured |
|---|---|---|---|
| Slash commands needed per test | ≥ 1 (`/pbf mark`) plus diagnostics commands | 0 | catalog run with the Test Center |
| Manual SavedVariables inspection by Claude per session | 1 scratch import per session | 0 | Validation Center imports traces |
| Runs with complete evidence (start + stop markers, run record imported, trace covering the window) | not measurable | ≥ 95 % of runs | app, run records |
| Runs ending Inconclusive for missing/ambiguous evidence | 3 of 11 cases in session v3 had to be repeated because of planning errors | ≤ 10 % | app |
| Prerequisite violations reaching the run | ≥ 3 in session v3 (stale bags, looked-at item, journal off) | 0 for auto-checkable rules | prereq snapshot vs post-hoc check |
| Time from "Send to the app" to technical result visible in the app | hours (needs Claude + device) | ≤ 10 min | timestamps |
| Technical result visible in game | never | after the next reload | Data.lua receipt |
| A test marked Passed without independent acceptance | n/a | 0 (enforced by code and tests) | regression test |

### 11.2 Player Mode (secondary, must not regress)

| Measure | Target |
|---|---|
| Clicks to post the next queue item | ≤ current (select + Post) |
| Settings reachable without slash commands | 100 % |
| Sell decisions shown identical to current for the same inputs | 100 % (golden tests on `UI.Decision` / `SellBlocks` inputs) |
| Load line | one line, ≤ current length |
| Frame-rate impact while AH open | no measurable change (OnUpdate ≤ 1 Hz) |

### 11.3 Scientific integrity (blocking)

* Recommended prices, decisions, chances and journal records are byte-identical before/after the Player UI change for the same inputs (golden tests).
* The UI change ships as an addon version **declared before** any confirmatory start; the manifest's allowed addon versions include it; no UI change during a confirmatory window (protocol deviation otherwise).
* No UI element encourages following the recommendation (no streaks, scores, "follow the app" prompts).
* Decisions inside test windows are tagged and excluded from confirmatory cohorts (§8.5) with exclusion counts reported.

---

## 12. Implementation PR breakdown

Ordered by "minimum operational UX that starts better evidence collection first". Each PR: separate branch, regression tests, CI green, independent review, explicit approval.

| PR | Title | Content | Contract change? | Size |
|---|---|---|---|---|
| **10G.2-A** | Test evidence import | App imports `eventTrace`, `buyTrace`, marks into evidence tables (migration, additive); Validation Center skeleton (summary, journal coverage, readiness gate, versions) reading existing engines | No (reads keys already saved) | M |
| **10G.2-B** | In-game Test Center MVP | PB 2.11.0: Auction Forever window (Tests + Diagnostics), Start/Stop with run ids, auto prerequisites, observations, test strip, `testRuns` ring; catalog JSON v1 (P0 + J cases still pending); Data.lua `tests` field; ad-hoc runs | No (new SV key, new optional Data.lua field) | L |
| **10G.2-C** | Assertions and verdicts | `testcenter.py`: assertions per test id on existing tables, status rules of §8.3, reviewer decision table, evidence package builder with manifest + SHA-256; test-window tagging + `cohorts()` exclusion reason + preregistration v4 pin | No journal change; **preregistration change** | M |
| **10G.2-D** | Sync receipt | Data.lua `receipt` (last import time, acked ranges, run results); Diagnostics "what the app has seen"; Overview warnings | No (optional field) | S |
| **10G.2-E** | Diagnostics in the UI | All `/pbf` and `/afs` diagnostics as sections; Copy report; trace toggle; dry-run Post; storage budget estimate; scanner section; slash commands kept as aliases | No | M |
| **10G.2-F** | Player Mode polish | Decision header, collapsed details, chip row, Settings page (incl. today's slash-only toggles), Buy banners and UNKNOWN buttons, tab names, terminology unification (glossary shared by app and addons) | No; golden tests prove identical decisions | M |
| 10G.3 (next phase) | Journal v3 | explicit `tr` test run id, UI version, `cs`, multi-horizon chances, quantity basis, forecast identity per stratum | **Yes** | — |

Quick (no contract change): A, B, D, E, F. Preregistration-affecting: C. Journal-contract: only the 10G.3 items (UX-13 final form, UX-14).

Minimum to start collecting better evidence: **A + B + C** (D/E/F can follow in parallel). Rough effort: A ≈ 1 day, B ≈ 2 days, C ≈ 1–2 days of implementation, plus review cycles [judgement].

---

## 13. Migration and compatibility strategy

* **Additive data only.** New SavedVariables key `testRuns`; new optional Data.lua fields `tests`, `receipt`; Data.lua `formatVersion` unchanged. Older addons ignore unknown fields; older apps ignore unknown SavedVariables keys (they import named keys only).
* **Slash commands stay** as aliases for at least one release series; their output text is unchanged so earlier test sheets stay valid.
* **Journal semantics unchanged** in 10G.2: no field, id or ack rule changes; historical records keep their meaning. Test-window tagging is an app-side derived label, reversible and recomputable.
* **Version matrix** shown in Diagnostics and the Validation Center: addon versions, Data.lua format, record versions present, app series; a mismatch is a warning card with the update action (existing `addonupdate`).
* **Rollback:** the previous addon zip is kept by the existing installer backup; the migration is additive and can be ignored by the older app.
* **Tab rename** ("Price Broker" → "Sell"): the frame names (`PriceBrokerForeverTab`, `PriceBrokerForeverPanel`) stay so other addons' hooks and our own tests keep working.
* **Confirmatory protocol:** the 10G.2 addon versions must be installed and listed as allowed in the manifest **before** the confirmatory start (10G.5); otherwise they are a protocol deviation.

---

## 14. Updated roadmap

| Phase | Content | Depends on |
|---|---|---|
| 10G.1 | Readiness gate (PR 120) | **merged** 16-12 (35775ac) |
| **10G.2** | This proposal → review → PRs 10G.2-A … F | approval of this document |
| 10G.3 | Forecast coverage and Decision Journal v3 (`tr`, UI version, `cs`, multi-horizon, quantity basis, forecast identity) | 10G.2-A/B/C (so v3 is tested with the Test Center) |
| 10G.4 | Operational acceptance: run the catalog with the Test Center, 7-day observation, evidence package, reviewer decision | 10G.2-A/B/C, 10G.3 installed |
| 10G.5 | Prospective forecast validation (approved manifest, confirmatory window) | 10G.4 accepted; UI frozen and declared |
| 10H | Champion–Challenger economics | 10G.5 running; infrastructure may be developed in parallel where it does not change what the player sees |

10G.2-D/E/F may run in parallel with 10G.3 as long as they land before the 10G.5 freeze.

---

## 15. Disagreements and how they were resolved

| # | Disagreement | Positions | Resolution |
|---|---|---|---|
| D1 | Hard modes vs layers | UX designer: three exclusive modes reduce load. Game designer + QA: tests happen *during* selling, vending and mailing; a mode switch mid-test causes missed steps. | **Layers.** Player UI always on; Testing adds a strip + side panel; Diagnostics is a window. The word "mode" stays only as a toggle name. |
| D2 | Where the test catalog lives | Addon specialist: hardcode in Lua (works offline). Data engineer + architect: one versioned source in the repo, delivered by the app, hash recorded in each run. | **Repo JSON, delivered via Data.lua**, with an ad-hoc fallback in the addon that can never Pass. |
| D3 | Can the addon show "Passed"? | Product manager: players want immediate feedback. QA + statistician: completion ≠ pass; verdicts need the imported evidence and independent acceptance. | Addon shows "Evidence captured" and later mirrors the **app's** result (receipt); "Passed" requires the reviewer. |
| D4 | Should UX raise evidence volume? | Product manager: make following the recommendation easier to grow the journal. Statistician: that changes the behaviour being measured and the cohort composition. | **Optimise integrity, not volume.** No nudges; Player Mode golden tests prove identical decisions; volume comes from 10G.3 (multi-horizon recording), not from steering the player. |
| D5 | Merge the Scanner into Price Broker | UX designer: one addon. Architect + addon specialist: separate SavedVariables protect each file's constant budget and isolate failures (PR 54 overflow). | Keep two addons; one shared UI home (strip + Diagnostics section). |
| D6 | Test-window contamination now or in 10G.3 | Statistician: must exist before any confirmatory data. Architect: no journal contract change in 10G.2. | App-side interval tagging now (10G.2-C, preregistration bump); explicit record field in 10G.3. |
| D7 | Visual redesign scope | UX designer: full restyle of both tabs. Product manager: must not delay instrumentation. | Instrumentation PRs (A–C) first; Player polish (F) after, and only the changes of §6 J1/J2. |
| D8 | Clipboard export | Data engineer wanted one-click copy. Addon specialist: `CopyToClipboard` is restricted in Forever. | Selectable text box + Ctrl+C; the canonical evidence path is SavedVariables → app anyway. |

---

## 16. What this proposal does not do

No change to economic strategies, pricing algorithms, the wall rule, gear plan, recalibration, correction flags (D1 neutral, D4 disabled), automatic purchases/sales/posts, journal record format, historical journal semantics, or the readiness gate verdict (NOT READY stands). No evidence is fabricated: every "Pass" in the new design requires imported evidence plus independent acceptance; everything not recorded is shown as "not recorded".

### Open questions for the Product Owner

Answered in the review of 16-12-2026: see §17.1.

---

## 17. Version 2: review decisions and corrections (prevails)

Product Owner review of version 1 (commit f3aa98c), 16-12-2026: the architecture is approved in general. This section records the decisions and the corrections that the review asked for. Where it differs from §1-16, this section prevails. The design is still a proposal: nothing here is implemented.

### 17.0 Strategic objective (restated)

1. Make Auction Forever easier and faster to use in ordinary play.
2. Make operational testing, evidence collection and diagnosis possible for the player without technical knowledge or external instructions.
3. Build reliable, traceable validation infrastructure for the remaining phases.

The **Test Center** and the **Validation Center** are permanent capabilities. They will serve future releases, operational acceptance (10G.4), forecast validation (10G.5) and economic experiments (10H), not only this phase.

### 17.1 Answers to the open questions

| Question | Decision |
|---|---|
| Layers or modes (D1) | **Layers, approved.** The Player UI stays available during tests. Testing adds a strip and the Test Center panel. Diagnostics is a separate window. No mutually exclusive modes. |
| Tab names | **Sell / Buy, approved.** Internal frame names stay (`PriceBrokerForeverTab`, `PriceBrokerForeverPanel`, the Buy frames). Before release, a check in game: the labels must be clearly told apart from Blizzard's tabs and from the other addons installed (Auctionator, TSM). If they are ambiguous in real play, the fallback is **AF Sell / AF Buy**. |
| Reviewer | Three roles, kept apart in data and in the UI. **Claude:** engineering, implementation, technical tests, evidence preparation and proposed conclusions. **ChatGPT:** independent technical and methodological review. **José-Luis:** Product Owner and player; runs the in-game tests, gives final acceptance and authorizes changes. Claude never records an independent review or an acceptance of its own work. The Product Owner records a ChatGPT review by hand or imports it, with its source and the identity of the evidence package it reviewed. No review is shown unless it really took place. No other human reviewer is needed. |
| Order | **A → B → C, then D/E/F, approved in principle**, with one change: the minimum reliable acknowledgement of evidence ships **with** the Test Center MVP (B). It is not postponed to the synchronization dashboard (D). |

### 17.2 UX-17 (P0): evidence lifecycle

**Findings checked in the code (35775ac).**

* `eventTrace` rows are `{ at, t, ev, a, n }`: wall time in seconds, `GetTime()`, event name and up to 8 values. `buyTrace` rows are `{ at, t, ev, … }` plus free fields. **Neither ring has an install, session or sequence id.** Both drop their oldest row with `table.remove(log, 1)` when they pass 300 rows, without telling anyone (`Diag.Record`, `Buy.Trace`).
* `GetTime()` is the client's uptime and restarts with the client. Within one client run, `(at, t)` orders rows; across client restarts it does not.
* Journal records carry `install`, `session` and `seq` and are acknowledged by exact ranges (`journalAck`). They also record the `generatedAt` of the Data.lua they were made with (`ta`).
* A test can produce more than 300 events (a busy AH search sends many `*_RESULTS_UPDATED`). Several tests can run before the game writes SavedVariables.

**Lifecycle (every new evidence record goes through these states):**

| # | State | Where it is decided | Shown to the player as |
|---|---|---|---|
| 1 | Captured in memory | addon | "Recorded (not saved yet)" |
| 2 | Written to SavedVariables | addon, inferred: a reload or logout happened after capture | "Saved to disk" |
| 3 | Available for import | app: the file's modification time and hash have changed | (app only) |
| 4 | Imported | app: rows stored, idempotent | "Imported" (after the receipt) |
| 5 | Verified complete | app: no sequence gap, no overflow, no conflict for the run | "Complete" / "Gaps found" |
| 6 | Acknowledged | app: exact ranges written in the next Data.lua | (addon may now evict it) |
| 7 | Archived | app: an immutable snapshot in the evidence store | (app only) |
| 8 | Reviewed | the Product Owner records a review (ChatGPT) | "Reviewed" |
| 9 | Accepted | the Product Owner records acceptance | "Accepted" |

State 2 is inferred, never observed by the addon: Lua cannot tell whether the write succeeded. A crash before the write loses the data with no trace (see the end of this section).

**Design.**

* **A dedicated test evidence buffer** (`PriceBrokerForeverDB.tev`), separate from the diagnostic rings, used only while a run needs active capture. Each record is one packed string (one Lua constant, like the journal): `install|session|seq|run|kind|at|t|payload`. `seq` grows by one per record within a session, so the app can see gaps.
* **No silent eviction of unacknowledged evidence.** Acknowledged records may be evicted (oldest first). When the buffer is full of unacknowledged records, capture of new detail rows **stops**: the run gets an `overflow` record with a counter, its evidence becomes **incomplete**, and the strip tells the player to save and let the app import before continuing. The general trace rings are not enlarged.
* **Capture scope per test.** The catalog says which events a test needs (for example: `COMMODITY_*` and the purchase calls for B tests; merchant and bag events for VENDOR tests). Only those events are written, which keeps the buffer small and makes "event not seen" meaningful.
* **Negative assertions.** A test that needs to prove that something did **not** happen ("no journal record", "no second purchase") needs proof that capture was active and complete for the whole window: a `capture_on` record, a `capture_off` record, consecutive `seq` numbers in between, and no overflow. Without that proof the assertion is **inconclusive**. Missing evidence never counts as a negative result.
* **Trace settings restored.** At Start the run stores the previous trace setting. At Stop, at expiry, or at the first load after an interruption, the addon restores it and writes a `restored` record. If it cannot restore it (for example, the player changed the setting by hand during the run), it writes `restore_conflict` and Diagnostics shows the current value with a button to put it back.
* **Run completeness.** A run is complete only if all of these hold: its record exists; start and stop (or an expected checkpoint) records exist; the `seq` range of each session it spans has no gap; there was no overflow; the import of every session it spans succeeded; and each required evidence item of the catalog is present. Start and stop markers alone are not enough.
* **Importing old traces (10G.2-A).** Rows of `eventTrace` and `buyTrace` saved before this design are imported with provenance **`legacy_ring`**. Their identity is a **content fingerprint**: SHA-256 of `(file account, ring name, at, t, ev, canonical payload)`. It is labelled "content identity, not exact event identity": two identical events in the same second with the same `t` would merge. Repeated imports of the same saved file are idempotent through that fingerprint. Ring truncation is reported (the oldest row of a newer save is later than the newest row of the previous save → possible lost rows), but it is never "repaired". No install, session or sequence id is invented for these rows.

**Storage and Lua constant budget (estimates; measured in 10G.2-B).**

| Store | Bound | Constants (max) | Size (max) |
|---|---|---|---|
| Existing eventTrace (unchanged) | 300 rows | ≈ 300 × 6 = 1,800 | ≈ 60 KB |
| Existing buyTrace (unchanged) | 300 rows | ≈ 300 × 6 = 1,800 | ≈ 60 KB |
| New test evidence buffer `tev` | 2,000 records, unacknowledged ones never evicted | 2,000 | ≈ 300 KB (≈ 150 B each) |
| New run and checkpoint records `truns` | 60 runs × (1 + up to 8 checkpoints) | 540 | ≈ 60 KB |
| Today's file with the full journal (measured, PR 8) | — | ≈ 15,100 | ≈ 1.7 MB |
| **Total at the worst case** | | **≈ 21,200** (project limit 150,000; Lua hard limit 262,143) | **≈ 2.2 MB** |

These numbers are estimates from the record shapes. 10G.2-B must measure the worst case on a filled file (the existing `luacheck` count) before release.

**Losses that cannot be detected.** If the client crashes or the computer loses power before SavedVariables is written, everything captured since the last write is lost. Nothing is left behind to show it. The app can only see that a run has a start and no later record. It shows such a run as **interrupted, evidence lost**, never as a run that did not happen. A file that the game writes but that is damaged is detected by the existing parse and constant checks (`luacheck`, salvage of the scanner file).

### 17.3 UX-18 (P0): multi-session and long-running tests

**Execution types in the catalog.**

| Type | Example | Capture |
|---|---|---|
| Immediate | B-15 stale quote | active for the run |
| Multi-step | S-16 sell queue | active for the run |
| Across reload (expected) | J-08 acknowledgement | active; the reload is a planned step |
| Across logout | I-04 saved-file budget | none in game; the app measures |
| Across characters | J-15 disenchant on Gorlan, J-18 | active on each character for its steps |
| Waiting for an external event | mail arrives; a second player lists (B-05) | off while waiting |
| Waiting for outcome maturity | S-10 WAIT, then evaluated ≥ 6 h later; journal 7-day window | off while waiting; the app evaluates |
| Desktop only | backup and restore, I-05 … I-09 | none in game |
| External participant needed | B-05 second player | active only during that step |

**Run states.** `prepared → ready → running ⇄ paused → waiting_event | waiting_maturity → evaluating → done`, plus `interrupted` (an unplanned reload, logout or crash in a step that does not allow it), `expired` (the deadline in the catalog passed) and `abandoned` (the player stopped it). Each step in the catalog says whether a reload or logout is **expected**, **allowed** or **not allowed**. An expected reload creates a checkpoint and does not make the run inconclusive. Only a reload that is not allowed makes the run `interrupted`. The player can then resume it if the catalog allows that, or start it again.

**Checkpoints.** A checkpoint is written at every finished step and at every expected reload: run id, step, time, character, session, and the active capture state. At load, the Test Center reads the open runs and shows **Resume** with the next step and the resume condition (for example: "on Gorlan", "after 21:35", "when the mail has arrived"). The instructions stay visible in the detachable panel (§17.9) outside the AH, at a vendor or at the mailbox.

**Active capture only where needed.** The catalog sets a capture window per step. While a run waits (for an event or for maturity), capture is off and the trace is back at its previous setting. Long-running runs never keep the trace on for days.

### 17.4 UX-19 (P1): session planning and live prerequisites

Each prerequisite shows one of four origins, with its own label:

| Origin | Label | Example |
|---|---|---|
| Satisfied when the session was prepared (app, last import) | "at planning, 13:02" | Stag Meat ×7 was in the bags |
| Verified now in game (rechecked when Start is pressed) | "checked now" | Stag Meat ×7 is in the bags now |
| Player confirmation | "you said" | the merchant window is open; a second player is ready |
| Cannot be verified | "not verifiable" | the item was never looked at earlier than the journal's 7-day window |

Rules:

* All in-game prerequisites are checked again when Start is pressed. A test does not start on prepared data alone.
* The catalog can list **substitutes** (for example, "any cheap commodity with ≥ 5 units and an app price"). The Test Center offers one that is in the bags now.
* When a test cannot start, the card says **why** in one line and offers **Run next compatible test** (the next test whose prerequisites hold and that conflicts with nothing open). The planned order is a suggestion, not a requirement.
* **Conflicts** are declared in the catalog (for example: any test that turns `journal off` conflicts with every test that has an open journal observation). The planner never puts them in one session, and Start refuses while a conflicting run is open.
* **Temporary settings.** A test that needs a setting stores the original value in its run record and changes it only after a click from the player. The original comes back at the end, at expiry or after an interruption. If it cannot be restored automatically, Diagnostics shows "Setting X was changed by test J-20 and not restored" with a **Restore** button.
* Each card shows the **gold at risk**, the **materials needed**, the **estimated active effort** in minutes, and whether it **needs another player** or **cannot be finished in this session**.
* A player confirmation is recorded as a statement and never as an observed fact. The absence of an item from a bounded journal history is shown as "not verifiable", never as "never looked at".

### 17.5 UX-20 (P0): test contamination

The approach of §8.5 (time intervals only) is replaced. The import classifies every journal decision and every opportunity into one of four classes:

| Class | Meaning | Cohort |
|---|---|---|
| `ordinary` | confirmed ordinary play: no open run with active capture shares its identity scope, and none of its inputs were touched by a test | eligible, if the other rules allow it |
| `test` | explicit test activity: the decision was made during an active step of a run, with the same install, character and market | excluded, reason `test_activity` |
| `possibly_contaminated` | not made in a test step, but affected by one: the opportunity was opened or changed during a run; the units come from a test purchase; a test setting was active; evidence of a run arrived late and overlaps it | excluded, reason `possible_test_contamination` |
| `unknown` | attribution cannot be decided: a run with no stop and no checkpoint; clock or session overlap that cannot be resolved; a crash gap | excluded, reason `test_attribution_unknown` |

Rules:

* **Identity before time.** Matching uses install, session, character and market first. Time is used only inside one session (`at` together with `GetTime()`). A run on Gorlan does not mark Jhul's decisions.
* **Runs that wait are not active.** A run that is `waiting_event` or `waiting_maturity` has no active steps, so ordinary play in that period stays `ordinary`, except for the opportunities that the run itself is following.
* **Effects that carry forward.** Units bought during a test and test settings are followed until they are sold or restored. Decisions that depend on them are `possibly_contaminated`.
* **Late evidence.** A classification can change when later evidence arrives (a missing stop, a delayed mail). Every classification keeps its version and the time of the evidence it used. A confirmatory reading uses a frozen snapshot.
* **Fail closed.** `unknown` and `possibly_contaminated` never fall into the confirmatory cohort. The denominator of the whole population and each exclusion reason are kept and reported, as `readiness10g.cohorts()` already does.
* **Protocol.** These are new cohort eligibility rules. They need a new preregistration version and a pinned identity **before** the confirmatory window starts (10G.2-C). Journal v3 (10G.3) adds an explicit test context and the forecast identity to new records. Historical records are never rewritten: their class is derived, versioned and can be recomputed.

### 17.6 UX-21 (P0): truthful synchronization

The interface uses the seven states of the review, and never suggests real time:

| # | State | Addon label (to be tested with the player) |
|---|---|---|
| 1 | In addon memory | "Recorded — not saved yet" |
| 2 | Written to disk (inferred after a reload) | "Saved — waiting for the app" |
| 3 | Waiting for the app to import | "Waiting for app import" |
| 4 | Import completed | "Imported" |
| 5 | Evidence verified | "Imported — complete" or "Imported — gaps found" |
| 6 | Receipt published in Data.lua | (app) "Receipt ready: reload to see it" |
| 7 | Receipt loaded by the addon | "App result available" |

The button "Send to the app (reloads the game UI)" becomes **Save evidence (Reload UI)**. Its tooltip says that the app imports within about 5 minutes and that the result appears after the **next** reload.

**Receipt binding (minimum version in 10G.2-B).** Data.lua gains an optional field `receipt` with: install id; per session, the exact acknowledged `seq` ranges of `tev` and of the runs; the SHA-256 of the saved file that was imported; the import time; the `generatedAt` of this Data.lua. A receipt applies only to records whose install, session and seq fall inside its ranges. A receipt for another install, or an older one, cannot mark newer evidence as imported. Records captured after the file was saved stay at state 1 or 2, whatever the receipt says. The richer synchronization view (history, timings, per-store details) is 10G.2-D.

### 17.7 UX-22 (P0): verdicts and acceptance

The single "status" of §8.3 is replaced by **six separate dimensions**. The app stores and shows each one on its own:

| Dimension | Values |
|---|---|
| Execution | not run, running, paused, waiting, interrupted, expired, abandoned, done |
| Evidence completeness | complete, incomplete (with the gaps), lost |
| Technical assertions | pass, fail, inconclusive, not applicable (per required assertion, with its version) |
| Player observation | as expected, not as expected, unsure, none |
| Independent review (ChatGPT) | none, recorded (source, date, package identity, finding) |
| Product Owner acceptance | none, accepted, rejected, N/A (with reason) |

A summary label is derived only for display (for example "Technically passed — awaiting independent review"). Rules:

* The catalog **names the required assertions** of each test. Only those decide the technical result.
* Missing evidence makes an assertion **inconclusive**, never a pass (negative assertions included, §17.2).
* A technical **fail** stays a fail. Acceptance cannot turn it into "Passed". The Product Owner can record "accepted with known failure", which is shown as such.
* When the player's observation and the technical result disagree, the run is flagged **review required**.
* **Visual and manual-only tests** (layout, readability) have an explicit path: the player's observation, plus a screenshot if wanted, plus Product Owner acceptance. They never get a technical pass.
* **N/A** needs a recorded reason and the Product Owner's approval.
* Each run keeps its **catalog version**, **test definition version** and **assertion implementation version**.
* A review or acceptance refers to the **exact evidence package identity** (its SHA-256). If the evidence changes (late import, re-import, a new assertion version), a new package is built. The earlier review is kept but does not carry over to the new package.
* **Version scope.** A result applies to the addon and app versions it was run on. When a release changes the components a test covers (by file hashes or a declared list), the result becomes **historical for the new release**. It counts toward operational acceptance only for its own version.
* **Historical results.** The P0, J and S results already recorded (`P0_results.md`, the test sheets) are imported as **historical evidence**, with their source (hand-recorded, verified from a SavedVariables copy by Claude) and their limits. They are never discarded and never upgraded to "complete" provenance.

### 17.8 UX-23 (P1): evidence packages

The package manifest (§8.6) is extended with: catalog version and test definition version; run id; addon versions; app version; the **Data.lua generation loaded during the test** (its `generatedAt`, recorded by the addon in the run record at start, as journal records already do with `ta`; a Data.lua copied after the test is not proof of what was loaded); the relevant settings (the effective values at start, and the temporary changes); fingerprints of the source evidence (SHA-256 of the saved file and of the rows used); assertion engine version; assertion results; player observations; the reference of the independent review; Product Owner acceptance; known gaps.

* **Immutable snapshots.** A package is written once, into a new folder, and never changed. A correction is a new package that links the earlier one.
* **Raw kept apart from derived.** `raw/` holds the copied evidence rows and file fingerprints. `derived/` holds the assertion results and reports.
* **Data minimisation.** No credentials and no account name beyond the folder name already in the paths. Only the rows of the run's own characters and time windows. No mail contents other than the fields the tests use.
* **Two outputs.** A readable `summary.md` for independent review, and machine-readable JSON for detailed checks. Most tests can then be reviewed without access to the player's computer and without rebuilding an import from SavedVariables.

### 17.9 Mockup review and corrections

| Mockup | Decision | Changes |
|---|---|---|
| Sell, Player | Approved as a visual direction | The recommendation and the actual posting terms are shown apart. Unit price, total, quantity, duration, deposit and warnings are visible before Post. A chance is shown only where it was estimated, and labelled when it is for another quantity, horizon or price. Nothing critical is hidden in Details. Market evidence and own history stay one click away. WAIT and override semantics are unchanged. Golden tests prove that posting behaviour is unchanged. New mockup of the states: `ux/06_sell_states.png` (SELL, WAIT, override, no app data, stale data, chance for another quantity). |
| Sell, Testing | Approved as a concept | The panel can be collapsed, detached and moved; it stays visible outside the AH; it never covers the Post, Buy or Confirm buttons (anchored outside the AH frame, clamped to the screen); it handles UI scale and resolution; Scanner and save controls stay reachable; it shows the next action without automating anything. New mockup: `ux/07_test_panel_compact.png` (collapsed strip, detached panel at a vendor, paused run). |
| Test Center | Approved | Adds **Run next compatible test**, **Resume**, filters (priority, area, status), estimated active effort, prerequisites with their origin, "why blocked", evidence availability, and the separate dimensions of §17.7. Technical ids and metrics only in the detail view. |
| Diagnostics | Approved | Each issue shows: what happened; why it matters; whether it affects **trading**, **testing** or **evidence**; what the player can do; when it was last checked. Read-only sections are kept apart from **controls that change state** (trace on/off, restore a setting, resolve an UNKNOWN purchase), and the window is not called read-only. Resolving an UNKNOWN purchase stays a deliberate, recorded action with today's guarantees (counted, one in flight, `/reload` advice). |
| Validation Center | Approved: the central validation workspace | The first view answers: what to test next; which tests need the player; which have complete evidence; which wait for independent review; what blocks operational acceptance; how much valid prospective evidence is being collected. The **current release** is shown apart from **historical results**. Readiness, operational acceptance and experiment progress are never merged into one percentage. |

**Mockups still required before the corresponding component is built** (they do not delay 10G.2-A): Broker Buy quote and Confirm; UNKNOWN purchase and stale quote; Scanner with an incomplete scan or cooldown; Settings, compact and advanced; test session preparation in the Windows app; a paused or multi-session test (first version in `ux/07`); evidence waiting for synchronization; independent review and Product Owner acceptance.

### 17.10 Usability and performance measurement (refines §11)

**Time is split** into: active player time; waiting for a game event; waiting for SavedVariables to be written (until the next reload or logout); waiting for the import; waiting for independent review. Only active time is a usability measure. The waits are system or process measures.

**Descriptive measures on comparable real tasks** (the same test ids, before and after): clicks; slash commands; active time; external instructions needed (sheets, messages); missing evidence; repeated tests; prerequisite mistakes; manual interventions by Claude (SavedVariables copies, scratch imports). With one player these are descriptive, within-subject numbers. No claim that usability improved is made from code inspection alone.

**Performance** is measured in game, not assumed from a 1 Hz refresh: frame rate with the AH open and the panels visible (`GetFramerate()` is in the Forever API documentation), sampled with and without the panels; addon memory (the Forever API documentation lists the addon memory functions in `PerformanceDocumentation.lua`; whether they answer for addons is checked in game, else marked not available); SavedVariables size and constant count at the **maximum** configuration (`tev` full, 60 runs, full trace rings, full journal); load time with the largest Data.lua. Each item is verified in Forever before it is claimed.

### 17.11 Revised implementation roadmap (replaces §12 and §14)

Small PRs, each on its own branch, each reviewed independently and approved before merge.

| PR | Scope | Notes |
|---|---|---|
| **10G.2-A Evidence Foundation** | versioned import of the existing `eventTrace` and `buyTrace` (provenance `legacy_ring`, content identity, idempotent, truncation and gap reports, payload conflicts); additive evidence tables (migration); historical evidence provenance (import of the recorded P0/J/S results as historical rows); read-only Validation Center skeleton (summary, journal coverage, readiness, versions) using the existing engines | no addon change; no invented identities |
| **10G.2-B Guided Test Center MVP** | versioned test catalog (`docs/audit/tests/catalog.json`) with execution types and capture windows; session preparation in the app; run identity and lifecycle that survives reloads (checkpoints, pause, resume, expected reload); live prerequisites; guided steps; `tev` buffer with bounded storage and overflow; **minimum receipt and acknowledgement** (§17.6); detachable panel | Price Broker 2.11.0 |
| **10G.2-C Assertions, verdicts and evidence** | versioned assertions; six dimensions; evidence packages; Product Owner records for review and acceptance; contamination classes (§17.5); **preregistration update with a new pinned identity** | before any confirmatory start |
| **10G.2-D Synchronization and system health** | detailed receipts and history; version compatibility; evidence freshness; import diagnostics; actionable warnings | |
| **10G.2-E Diagnostics and Settings** | every `/pbf` and `/afs` diagnostic in the UI; Scanner diagnostics; effective settings; advanced settings; controls that change state shown apart | slash commands kept as aliases |
| **10G.2-F Player UX** | Sell / Buy names (checked in game); decision-first layout; compact settings; warnings; Buy execution and UNKNOWN resolution UX; visual consistency; in-game usability and regression tests | golden tests: posting behaviour unchanged |
| **10G.3 Forecast coverage** | journal v3: forecasts for several horizons, explicit forecast source, quantity basis, forecasts for the recommendation and for the actual action, gear forecast semantics, test context, forecast identity | coordinated with the B/C UI; not delayed by D/E/F |
| **10G.4 Operational acceptance** | the new instrumentation and guided tests validated in real play | |
| **10G.5 Prospective validation** | confirmatory collection only after operational acceptance, a frozen instrument version and an approved protocol | |
| **10H Champion–Challenger** | economic evaluation infrastructure when its dependencies allow; no challenger promoted without valid evidence | |

The minimum to start collecting better evidence is **A + B + C**. Minimum acknowledgement is part of B.

**Roadmap update after the first review of 10G.2-A (PR 125, 16-12-2026; report 28 §10).**
* A now also includes:
  * an evidence processing state per saved file, with retry;
  * observation membership per saved file;
  * continuity judged by membership instead of clocks;
  * project-reference historical results that are never an acceptance;
  * truthful Validation Center states.
* B inherits two rules:
  * marks are written to both legacy rings; count them once (from `buyTrace`) and never pair them by time;
  * keep the two legacy rings independent of the new `tev` buffer.
* D/C must define a pruning rule for reviewed evidence that never deletes unreviewed evidence.

### 17.12 Expected discoveries (to be tested, not assumed)

Each is a hypothesis for 10G.2-A … C. Contrary evidence counts as much as supporting evidence.

* Test evidence can be collected and reviewed without repeated manual inspection of SavedVariables. (Checked by counting manual interventions by Claude per session.)
* The existing trace retention is too small for some test workloads. (10G.2-A reports truncation found in the real saved files.)
* Guided testing reduces missed steps. This must be shown with the measures of §17.10.
* Some tests need state that lasts across sessions rather than a single start and stop.
* Better feedback on synchronization reduces needless reloads and repeated tests.
* Operational readiness can be followed without showing the player too much technical detail.
* Historical evidence stays useful even with weaker provenance.
* Test contamination can be controlled without excluding unrelated ordinary play.
* The UX improvements need no change to economic recommendations (golden tests).

The approved architecture is a starting point, not proof that it is the best one.

### 17.13 Restrictions (unchanged)

No pricing or economic policy changes; no model fitting or recalibration; no experimental correction activated (D1 neutral, D4 disabled); no autonomous protected game actions; historical journal semantics never rewritten; no change to the safety guarantees for purchases and posting; no claim of operational validation without real evidence.
