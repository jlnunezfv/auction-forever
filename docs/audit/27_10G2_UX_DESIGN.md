# 27 — 10G.2 Addon UX Redesign and Operational Validation Experience: design proposal

**Status:** design proposal for independent review, 16-12-2026. **Nothing is implemented.** No code, pricing, strategy, calibration, correction flag, journal contract or setting is changed by this document. D1 stays neutral, D4 stays disabled. Implementation starts only after the Product Owner's explicit approval of this proposal (or of a revised version).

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

1. Approve "layers, not modes" (D1)?
2. Tab names **Sell** / **Buy** instead of Price Broker / Broker Buy?
3. Who is the independent reviewer recorded in the Validation Center (you only, or a named second person)?
4. Approve the PR order A → B → C (instrumentation first), D/E/F after?
