# 39 — 10G.2-G App Accuracy 2.0 and the Scientific Dashboard: audit, information architecture, mockups, dependencies and roadmap

Workstream 10G.2-G, opened by the Product Owner on 16-12-2026 (programme message §7). Branch `claude/10g2g-app-accuracy`, baseline `main` 44b8eb9 (PR 126 merged). Report number 39 and mockup folder `docs/audit/ux/g/` assigned by the programme coordinator (report 29 / 31).

**This is the first deliverable only: an audit and a design proposal.** Nothing in the app changes in this PR. No model, price, economic policy, calibration, correction factor or setting is changed or proposed for activation. D1 stays neutral (applied factor 1, report 25A); D4 stays disabled. The mockups are illustrative and are not evidence that anything improves (programme §8). The PR stays unmerged until independent review and explicit Product Owner approval.

---

## 1. Mandate and boundaries

The Product Owner asked this workstream to:

1. audit the current *App accuracy* page, `checks_guide.py`, `checks.py`, `reconfigure.py` and the scientific analysis modules built during the Phase 0 audit (PR 7A – PR 10G);
2. identify scientific capabilities that exist but are not exposed in the app;
3. identify Reconfigure advice that is obsolete or insufficiently supported;
4. distinguish exploratory analysis from confirmatory validation;
5. propose a redesigned App Accuracy dashboard in five areas (Market Data Accuracy, Forecast Accuracy, Strategy Accuracy, Economic Performance, Model Lab — Champion vs Challenger);
6. reuse the existing engines rather than duplicate them, show unavailable metrics honestly, and keep the Validation Center and App Accuracy distinct.

Out of scope, and untouched: the six other 10G.2 workstreams (C, D, E, F1, F2, F3), the addons, the shared shell (`AFWindow.lua`, `Style.lua`), the PR 129 corrections, and every number the app uses to price, buy or sell.

Files read for this audit (no file outside `docs/` is modified):

| Area | Files |
|---|---|
| Page | `gui/page_checks.py` (490 lines), `gui/reconfigure_window.py` (252), `gui/main_window.py` (destinations) |
| Readings | `checks_guide.py` (909), `checks.py` (290), `reconfigure.py` (396), `market.py` `checks()` |
| Engines feeding the page | `backtest.py`, `holdout.py`, `survival.py`, `rulesab.py`, `intrahour.py`, `ownresults.promised`, `sellresults.by_mode` |
| Phase 0 scientific modules | `pitbacktest.py` (7A), `correctionimpact.py` (7B), `decisionjournal.py` (8), `outcomes.py` + `accounting.py` (9), `validationbaseline.py` (10A), 10B reappearance in `correctionimpact`, `truthset.py` (10C), `selectionbias.py` (10D), `labelintegrity.py` + `labelimpact.py` (10E), `demandfactors.py` (10F), `readiness10g.py` (10G), `dataquality.py`, `kpisnapshot.py`, `codeidentity.py` |
| Validation Center | `validationcenter.py`, `gui/page_validation.py`, `evidence.py`, `testhistory.py` |
| Audit reports | 02, 04, 07, 16 – 26, 25A, 27, 28, 31 (on the PR 129 branch) |

---

## 2. What the page is today

**Navigation.** Results › *App accuracy* in the sidebar (`main_window.py` DESTINATIONS); the page itself is titled *Checks of the method* (`page_checks.py:177`). One long scroll page.

**Data path.** `MarketData.checks(market)` (`market.py:448`) reads, for the market in view:

| Key | Source | Written by | Window |
|---|---|---|---|
| `sale_check` | `kpi_checks` kind `sale_check` | `checks.sale_check_diagnostic` (D1) | 30 days of own Price Broker posts |
| `hidden_flow` | `kpi_checks` kind `hidden_flow` | `checks.hidden_flow` (D4) | 30 days of in-game scans |
| `backtest` | `kpi_checks` kind `backtest` | `backtest.run` (T5) | ≤ 200 market moments, at most daily |
| `ab` | `kpi_checks` kind `ab` | old objective A/B (`backtest.ab_arm`, 20 % arm B weekly) | own posts |
| `abr` | `kpi_checks` kind `abr` | new rules A/B pilot (`rulesab.py`, 14 days) | own posts |
| `holdout` | `holdout.report` | daily replay of market auctions, newest 30 % kept aside | `kpi_calib_cases` |
| `intrahour` | `intrahour.stats` | in-game scans vs API pictures | all time + last pass |
| `promised` | `ownresults.promised` | own posts, promised vs sold in time | all own posts per horizon; the weekly rows cover the last 8 weeks |
| `by_mode` | `sellresults.by_mode` | own posts per Price Broker price button | all |

**Layout.** At a glance (10 tiles, ● ▲ ■ ○) → *Before you read: six ideas* → five groups of blocks (*How much really sells?*, *What if other settings had been used?*, *Can you trust the chances?*, *The only real experiment*, *The game clock and the kept promise*) → *What to do: decision guide* (13 rows, ▶ when a rule applies) → *Weekly routine* → *Glossary*. Each block has (i) with a long explanation and, when the verdict is orange or red and the check has a builder, a **Reconfigure** button that opens a non-modal window with proposed Settings changes (`reconfigure.plan`).

**Strengths worth keeping.** The explanations are excellent teaching material (worked examples, the weather-forecaster idea, censoring, Brier, Platt). Every block already says what it cannot tell in its (i). The D1 safety change (25A) is already reflected in the sale-check block and its Reconfigure plan. The (i) dialogs, the tile grid and the "no data yet" state are honest about missing data.

---

## 3. Audit findings

Classes: **OB** obsolete (contradicts a later recorded decision), **US** insufficiently supported (advice stronger than its evidence), **EX** exploratory evidence presented without its status, **UX** presentation, **GAP** capability not exposed. Severity follows the Phase 0 convention (P0 must fix before the page is trusted, P1 should, P2 polish).

### 3.1 Advice that is obsolete or insufficiently supported

| # | Sev | Class | Where | Finding |
|---|---|---|---|---|
| G-01 | P0 | OB | `checks_guide.DECISIONS` `sale_high`, `sale_low` | The decision guide says "**Keep the correction on**". Since PR 118 (25A) the D1 factor is never applied and no setting switches it on. The row recommends a control that no longer exists. |
| G-02 | P0 | OB | `DECISIONS` `hidden_high`; `BLOCKS["hidden_flow"]` (i) "What to do" | Both say turning the hidden flow on "makes sense" / "consider turning it on". Reports 25 and 25A, `reconfigure._hidden_flow` (INVESTIGATE_ONLY) and `readiness10g.RECONFIGURE_REVIEW["hidden_flow"]` all say the bought share is not identified and **D4 stays off**. The guide contradicts the Reconfigure window opened from the same block. |
| G-03 | P1 | US | `checks_guide.sale_check` tones | A diagnostic that is never applied is drawn **red** with "the app counts phantom sales, its chances are inflated", or orange with "its prices lean prudent". Report 25 found the factor depends on identity rules (3 sure ids today), selection (sold 28 % vs expired 72 % reach the check) and weighting (weighted 0.946, CI 0.81 – 1.11). A red tile asserts a consequence the evidence does not identify. Neutral "diagnostic" status and the interval belong here; red/green does not. |
| G-04 | P0 | US | `reconfigure._backtest`, `DECISIONS` `bt_variant` | Proposes the best variant's Settings at once, from **one day's** replay, best of **nine** variants (winner's curse, no interval, no multiple-comparison control, scored on the data that chose it). The caution text asks for "several days" but nothing counts days. Remaining limits A3-15 (look-ahead: today's P50 and demand scale), A3-16 (circular labels), A3-17 (Python engine, not the deployed Lua policy: wall, gear plan, craft floor), A3-18 (survivors), A3-19 (arbitrary wait/unsold constants). A3-14 was fixed in PR 5. Report 04: "until fixed, the backtest is a smoke test, not evidence". `RECONFIGURE_REVIEW["backtest"]` already requires Track E (preregistered paired comparison, CI excluding 0) before any change. |
| G-05 | P0 | US | `reconfigure._holdout`, `_tiers` | Proposes `calib_method`, `survival_mode`, `calibration_cases` (calibration changes) from Brier/ECE of **reconstructed** chances on market replays with production labels (10E), short-listing selection (10D) and ECE binning limits. A worse score does not say which setting helps. The 10G programme fits and recalibrates nothing before its tracks are evaluable (report 26). `RECONFIGURE_REVIEW` requires Track C on recorded forecasts first. |
| G-06 | P0 | US | `reconfigure._promised`, `DECISIONS` `promise_red` | Proposes `own_weight` ×2, `recalibrate_on_own_results`, `sell_target` +5 points and `objective` (calibration **and** economic policy) from promised vs achieved, which scores the 8 h `rec` chance rather than the chance shown (A3-27), uses target C (production) mixing short listings (10D: the 24 h gap is mostly selection) and mail-time outcomes. On the 13-12 backup the app **under-promised** by 2 – 20 points (report 04 §5), so the red branch was not the situation observed on that backup (one backup only). The proposals are conditional in the code: `own_weight` and `recalibrate_on_own_results` on orange or red, `sell_target` only on red, `objective` only when it is 1. `sell_target` and `objective` change prices. |
| G-07 | P1 | US | `DECISIONS` `ab_clear`; block `ab` | "Make it the target in Settings" when |z| > 2. Report 04 §3: the old objective A/B has a treatment contrast of about 0 in Smart mode (A1-24), its "gold per hour" omits deposits (A3-12), and green at any look gives about 28 % false positives by simulation (A3-11). Audit recommendation: stop it. The block calls it "the only real experiment". |
| G-08 | P1 | US | `ROUTINE`, decision guide header | "Change a setting only when two signals point the same way for several days" is an unregistered stopping rule applied to diagnostics that are not independent (backtest, holdout and promised share labels and demand). It invites the forking-paths problem the preregistration (26) was built to avoid. |
| G-09 | P2 | US | `checks_guide.holdout` green text | "the chances can be trusted" on a market-replay score. What is shown is the reconstructed chance on market auctions, not the chance the player saw. |
| G-10 | P1 | US | `reconfigure._intrahour` | Proposes `ingame_timing` and `lag_scans`. These are data/operational inputs, not price or calibration. `RECONFIGURE_REVIEW` classifies them as "data / operational". They can stay, labelled as operational. |

Per Reconfigure rule (all seven in `reconfigure.BUILDERS`):

| Rule | Proposes today | Kind (`RECONFIGURE_REVIEW`) | Evidence required before any change | Proposed treatment in App Accuracy 2.0 |
|---|---|---|---|---|
| sale_check | nothing (25A) | informational | Track A truth set; Track B demand error | Keep informational. Fix G-01, G-03. |
| hidden_flow | nothing | informational | identified hidden sales (Track B) | Keep informational. Fix G-02. |
| backtest | variant settings | economic policy | Track E, preregistered, CI | **Informational only**: show "what would be needed", no Settings proposal. |
| holdout | calib_method, survival_mode, calibration_cases | calibration | Track C confirmatory miscalibration, then preregistered challenger | **Informational only**. |
| tiers | calibration_cases | calibration | Track C per tier with n and CI | **Informational only**. |
| promised | own_weight, recalibrate, sell_target, objective | calibration + economic | Track C (target B) + Track E | **Informational only**. |
| intrahour | ingame_timing, lag_scans | data / operational | repeated odd lag readings | Keep, labelled *operational*. |

Making a rule informational only changes what the window **proposes**; it changes no setting and no default. The Reconfigure window remains, renamed *What would settle this?*, and lists: what was observed, why it is not enough, which track and which evidence would settle it, and the current state of that evidence (from `readiness10g`). The first implementation PR (G1, §9) does this; (roadmap §8) it needed Product Owner approval because it removes advice the player sees today: given as Q1, §10.

### 3.2 Evidence status is not shown

| # | Sev | Class | Finding |
|---|---|---|---|
| G-11 | P0 | EX | The page mixes five different kinds of evidence in one visual language (● ▲ ■ ○): an applied production input (intrahour lag), never-applied diagnostics (D1, D4), market replays (backtest, holdout, tiers), descriptive own-post summaries (promised, by_mode), and two A/B designs of very different quality (`ab`, `abr`). Nothing on the tile says which is which. Report 07 §5 requires every number to show its status (Measured / Estimated / Needs instrumentation) and evidence level. |
| G-12 | P1 | EX | Only the rules A/B (`abr`) shows n and an interval. Report 07 §5: "every rate shows n and a 95 % interval". Holdout, tiers, promised, by_mode and the sale check show n but no interval. |
| G-13 | P1 | UX | Vintage is not shown: only the backtest prints `computed_at`. Windows differ silently (30 days, 8 weeks, all time, daily replay). A stale row and a fresh row look the same. |
| G-14 | P1 | UX | Green means "fine" on a diagnostic. On a never-applied diagnostic there is no "fine": the question is whether it is measured, and how precisely. |
| G-15 | P2 | UX | Names: sidebar *App accuracy*, page *Checks of the method*, help text "the app's report card". |
| G-16 | P2 | UX | One scroll page of 10 blocks + guide + glossary; the six ideas sit before the checks every visit. Teaching content and live status compete. |
| G-17 | P1 | EX | D4: the page shows the stored `hidden_flow` row. Report 25 found the stored 1.177 came from a stale `hidden_scan` cache (48 of 108 scans); the recount gave 1.108, sensitivity 1.00 – 1.22. The stale-cache fix is a separate design (25 §13.3, §11 item 2); until then the page should say the value is a cached estimate. |

### 3.3 Overlap with the Validation Center

The Validation Center (`validationcenter.py`, 10G.2-A) already shows the **readiness gate** (`readiness10g`), journal coverage, imported evidence and test history. The readiness gate is a scientific statement (can the probabilities be checked?), while the rest of the Validation Center is operational (is the instrumentation working?). Today a player who asks "is the app right?" must visit both pages, and neither links to the other. §6 proposes the boundary.

---

## 4. Scientific capabilities that exist but are not exposed

Most modules below are offline: they run from the command line on a **throwaway copy of a backup**, never on the live databases, and write a JSON report with input hashes and code identity. Three exceptions run inside the app today: `outcomes.plan` / `outcomes.write` run in the addon import job on the live history database (`addonjob.py`, PR 9), while the Results pages still read the older pairings; `readiness10g.compute` runs on the live database from the Validation Center, on demand, labelled display-only (`validationcenter.py`); `decisionjournal.coverage` is shown in the Validation Center. `kpisnapshot` is written daily and never shown.

| Module (PR, report) | What it answers | Run cost (real backup) | Exposure today | Area | Reuse proposal |
|---|---|---|---|---|---|
| `dataquality.py` (Phase 0, 02) | Snapshot coverage, label mix L1–L4, reappearances, scan matching, mail reconciliation, own posts never seen by the API | seconds | none (CLI Markdown) | Market Data | **Can run in app** on the daily backup copy (read-only, fast). Phase G3. |
| `kpisnapshot.py` (PR 5, 27) | What the app said about each item on each past day, with settings hash and app version | written daily | none | Forecast, Model Lab | Read directly: "what did the app say then" timeline per item. Phase G4. |
| `pitbacktest.py` (7A, 16) | Point-in-time replay of observed / champion / app_rec prices on own posts, scored on what happened | minutes | none | Strategy | Import the stored report (study viewer). Never declares a winner (its own rule). |
| `correctionimpact.py` (7B, 17) | Effect of each A2-01 correction on statistics and exported decisions, item by item | tens of minutes, large memory | none | Market Data, Model Lab | Study viewer only. |
| `outcomes.py` + `accounting.py` (9, 19) | One post↔mail reconciliation with match classes; cash flow, realized, unknown kept apart | seconds | Results pages use the older `sellresults` / `portfolio` pairings | Economic Performance | **Run in app**, read-only, on the daily backup copy like `dataquality` (to be confirmed in G4 design). Phase G4. |
| `validationbaseline.py` (10A, 20) | Validation dataset + manifest, frozen baseline, evidence quality and selection report, feasibility matrix | minutes | none | Model Lab | Study viewer; its feasibility matrix feeds the Model Lab "what can be tested" table. |
| `correctionimpact` reappear (10B, 21) | Reappearing auctions | — | none (fix off) | Market Data | Study viewer. |
| `truthset.py` (10C, 22) | Duplicates, three pairings compared, reproducible truth set with evidence grades | minutes | none | Market Data | Study viewer; truth-set hash shown with every own-post metric. |
| `selectionbias.py` (10D, 23) | Do own results represent what the chances predict? Targets A / B / C | minutes | none | Forecast | Study viewer; its finding qualifies Promised vs achieved. |
| `labelintegrity.py` + `labelimpact.py` (10E, 24) | Classifier inventory, relist evidence, label layers, retention-safe scenarios | minutes – hour | none | Market Data | Study viewer. |
| `demandfactors.py` (10F, 25) | D1/D4 reproduction, bounds, heterogeneity, engine impact | minutes – hour | none | Market Data | Study viewer; gives the sale check its interval (G-03). |
| `readiness10g.py` (10G, 26) | Can recorded forecasts be validated? Tracks A–E, preregistration v3, fail-closed `evaluate` | ~15 s | Validation Center, on demand | Forecast, Model Lab | Show in Model Lab and Forecast; one engine, one stored result (§6). |
| `RECONFIGURE_REVIEW` (in 10G) | Which Reconfigure rules propose economic/calibration changes and what evidence each needs | instant | none (dict in code) | Strategy | Drives the informational Reconfigure (§3.1). |
| `decisionjournal.coverage` (8, 18) | Share of eligible posts linked, gaps | instant | Validation Center | Forecast (denominator) | Link only. |

**Principle: the app never re-implements an engine.** Two reuse paths:

1. **In-app, read-only, fast** (`dataquality`, `outcomes`/`accounting`, `kpisnapshot`, `readiness10g` summary, existing `kpi_checks` rows): called through the existing `load_async` worker on a consistent copy (the daily backup) or with the read-only queries they already use.
2. **Study viewer** for heavy offline engines: the player (or Claude) runs the module from the command line on a backup, as today; the app imports the JSON report it wrote and shows it as an **Exploratory study** card with its identity: module, report version, backup name, `now`, window, input hashes, code identity (`codeidentity`), report hash, and "run twice identical" when the report says so. A hash recorded inside a report cannot vouch for the report itself. Per Q4 the viewer checks the report's SHA-256 against an **independent reference** of the verified bytes, kept outside the report (for example the hash written in the reviewed evidence manifest under `docs/audit/evidence/`, or in the PR that published the run), shows which reference matched, refuses altered reports and unsupported report versions, and never re-scores anything. No migration is needed if reports are kept as files in `<data>/studies/`; a small index table would need migration approval (§8).

---

## 5. Exploratory versus confirmatory

Every number on App Accuracy 2.0 carries exactly one **evidence class** badge, decided by rules in code (not by the page):

| Class | Definition | Today's examples | May back a Settings proposal? |
|---|---|---|---|
| **Confirmatory** | Preregistered design with an approved manifest (`readiness10g.APPROVED_MANIFESTS`), fail-closed evaluation passed, observations after `PREREG_NOT_BEFORE`, independent review recorded by the PO | **none** (journal decisions: 0; approved manifests: empty) | Only through a separate, PO-approved change. Never automatic. |
| **Monitoring** | Recurring descriptive measure on L1 evidence with n and interval, fixed definition | sell-through by type, deposits lost, promised vs achieved (as description), journal coverage | No. Describes, never decides. |
| **Diagnostic** | Computed to find problems, known not to identify the quantity it is named after | D1 sale check, D4 hidden flow, intrahour lag | No (D1 neutral, D4 off). |
| **Exploratory** | Offline study or replay on one backup / one window, possibly many comparisons | T5 backtest, holdout/tiers, PIT backtest, 7B, 10A–10F reports | No. May suggest a hypothesis to preregister. |
| **Pilot** | Randomised but underpowered or flawed design, read descriptively | rules A/B (`abr`), old objective A/B (`ab`) | No. |
| **Operational** | An input the app uses that is a measurement of the data pipeline, not a model claim | API delay (`lag_scans`), in-game timing | Yes, operational only (G-10). |

Status words follow doc 31 §3.4 adapted to the app: `[OK] Measured`, `[i] Estimated`, `[...] Collecting`, `[!] Attention`, `[X] Failed`, `[?] Unknown / not measurable`, `[-] Off`. Rules:

- **No data is never green.** A metric that cannot be computed says `[?] Not measurable yet` and names what is missing and the earliest date it could exist (`readiness10g.planning_projection`).
- **Stale is visible.** Every card shows *computed at*, *window*, *data cutoff*; past the card's freshness limit it shows `[!] Stale` with the age.
- **No single score.** The dashboard never combines areas into one percentage (Validation Center rule §10.5 of 27, kept).
- **n and interval** on every rate where the engine provides one; where it does not, the card says "no interval computed" rather than showing a bare point.
- **Never colour alone** (doc 31 §3.4): word + mark + colour.

---

## 6. Proposed information architecture

### 6.1 Boundary with the Validation Center

| | Validation Center (Data & health) | App Accuracy (Results) |
|---|---|---|
| Question | Is the software and its instrumentation working and accepted? | Are the app's numbers right about the market, and do its recommendations earn? |
| Contents | in-game tests and verdicts (C), evidence import, journal coverage (operational criterion), sync & health (D), versions | data accuracy, forecast accuracy, strategy evaluation, economic performance, champion vs challenger |
| Readiness gate | Shows the **journal coverage** criterion and links to App Accuracy › Model Lab | Owns the display of `readiness10g` (scientific), one stored result, recomputed on demand as today |
| Acceptance | operational acceptance, reviewer acceptance recorded by the PO | never records acceptance; shows the evidence class only |

Both pages read the same engines; no number is computed twice. Moving the readiness display is a PO decision (Q3) and touches `validationcenter.py`, which C also changes in PR 130: sequenced through the coordinator, not in this workstream's first PRs.

### 6.2 Page structure

Results › **App accuracy** (one name everywhere). Top: a **status strip**, then five tabs, then *Learn* (the six ideas, glossary and (i) texts, moved out of the main flow, unchanged).

**Status strip** (always visible): last statistics run, data cutoff, market in view; *Recorded forecasts: 0 (journal)*; *Confirmatory evaluations: none*; *Readiness: NOT READY — earliest 8 h evaluation ≥ 21 weeks*; link *Validation Center*.

| Tab | Question | Cards (source engine) | Evidence classes present today |
|---|---|---|---|
| **1. Market data** | Does the app see the market correctly? | Data completeness & label mix L1–L4 (`dataquality`); Sale check D1 with interval and status (`checks`, `demandfactors` study); Hidden flow D4 (off, cached estimate); In-game timing & API delay (`intrahour`); Reappearing auctions, truth set, label integrity (studies 10B, 10C, 10E) | Diagnostic, Operational, Exploratory, Monitoring |
| **2. Forecasts** | Are the chances right? | Recorded forecasts (journal → Track C/D, `readiness10g`): `[?] Not measurable yet` with funnel; Market replay scores holdout + tiers (`holdout`, Exploratory); Promised vs achieved on own posts (`ownresults.promised`, Monitoring, target C, with the 10D note); Selection bias study (10D) | Exploratory, Monitoring, Unknown |
| **3. Strategy** | Would other rules have done better? | Settings replay T5 (`backtest`, Exploratory "smoke test"); Point-in-time replay (7A study); Correction impact (7B study); Rules A/B pilot (`abr`, Pilot); Objective A/B (`ab`, Pilot, audit recommends stopping); By price mode (`by_mode`, self-selected); **Reconfigure review**: the seven rules with their kind and required evidence (`RECONFIGURE_REVIEW`) | Exploratory, Pilot, Monitoring |
| **4. Economic performance** | What did trading actually produce? | Cash flow by source (`accounting`, ledger time); Realized AH contribution, with unknowns kept apart (`outcomes.reconcile`); Proxy north star "net AH cash per logged-in hour", labelled Estimated (07 §2); Guardrails (07 §4): deposits lost/day, unsold > 7 days, median time to sell, decisions on stale data, job failures; INGPAH: `[?] Needs instrumentation` with the three missing pieces | Measured, Estimated, Unknown |
| **5. Model Lab** | What is the champion, what challenges it, and what would decide? | Champion card (production policy: code version, settings hash from `kpisnapshot`, D1 neutral, D4 off); Challengers (studies and pilots, each with its track A–E and state: idea / exploratory / preregistered / running / evaluated); Tracks A–E with estimand, evidence, blocking requirement; Preregistration (v3 design hash, approved manifests: none); Feasibility (`validationbaseline` matrix) | Read-only registry |

**No control on any tab changes a model, price, policy, calibration or factor.** The Model Lab has no "promote" button; promotion of a challenger is a code change through a reviewed PR with PO approval (10H).

### 6.3 Card anatomy (desktop app, existing theme)

```
┌──────────────────────────────────────────────────────────────┐
│ Sale check (D1)                          [DIAGNOSTIC]  (i)   │
│ Does the app guess right whether an auction sold?            │
│ [i] 64 % right on 41 auctions · ratio 1.13 (0.86 – 1.41 ¹)    │
│ Never applied: the demand factor used is 1 (D1 neutral).     │
│ Computed 16-12 14:02 · window 30 days · market Horde (114)   │
│ ▸ Details   ▸ What would settle this?   ▸ Source              │
└──────────────────────────────────────────────────────────────┘
¹ illustrative numbers in the mockups; real values come from the engines
```

- Header: title, evidence-class badge, (i).
- Question in one line.
- Status line: word + mark + headline + n (+ interval).
- One line of meaning, written for the class (a Diagnostic never says "fine").
- Vintage line: computed at, window, scope.
- Expanders (closed by default): Details (today's tables), *What would settle this?* (the Reconfigure replacement), Source (module, report, hashes).

Colours: the app's existing `theme.py` tokens (green, orange, red, blue, muted), with the doc 31 rule that status is never colour alone. Badges are neutral (border + text), so that "Exploratory" is never read as a warning.

### 6.4 Mockups

`docs/audit/ux/g/` (PROTOTYPE, illustrative values, not real data):

| File | Shows |
|---|---|
| `g01_overview.png` | Status strip + Market data tab |
| `g02_forecasts.png` | Forecasts tab: recorded forecasts not measurable yet, market replay (Exploratory), promised vs achieved (Monitoring) |
| `g03_strategy.png` | Strategy tab with the Reconfigure review table |
| `g04_economic.png` | Economic performance: measured, estimated and unknown kept apart |
| `g05_model_lab.png` | Model Lab: champion, challengers, tracks A–E, preregistration |
| `g06_settle.png` | *What would settle this?* window replacing Reconfigure for the backtest rule |
| `g07_card_states.png` | One card in each state: measured, estimated, collecting, stale, not measurable, off, failed |

| `mockups.html` | Source of all of the above |

Every number in the mockups is illustrative: it shows layout and states, and each frame carries the label "PROTOTYPE · illustrative values" (Q2). Some illustrative numbers are taken from reports 04, 23, 25 and 26 (backup 20261213); none is a current reading. Revision 2 of the mockups (17-12) applies the independent review: the strip says "Confirmatory evaluations: none", the *What would settle this?* window no longer invites a Settings change, operational timing is shown neutral rather than green, and Promised vs achieved shows "no interval computed" (the engine computes none).

---

## 7. Dependency matrix

### 7.1 With the other 10G.2 workstreams

| Workstream | G needs from it | It needs from G | Conflict risk | Sequencing |
|---|---|---|---|---|
| C — verdicts, evidence packages (PR 130) | Nothing for G1–G3. Later: verdict states shown as context in Model Lab | Nothing | `validationcenter.py` (C appends) | G touches it only for Q3, after PR 130, via coordinator |
| D — sync & health (PR 131) | Data freshness/receipt state for the status strip (optional) | Nothing | none (separate page) | Any order |
| E — settings, diagnostics | Settings keys and their Basic/Advanced level for *What would settle this?* links | The list of Reconfigure proposals removed (G1) so E does not surface them as advice | Low | G1 should land before or with E's Advanced settings page |
| F1 / F2 / F3 — Sell, Buy, Scanner UX | Nothing | Nothing | none (addon) | Independent |
| Coordinator — doc 31, shell, numbers | Status-word convention; report/mockup numbers | Row in plan 29 / dashboard | none | done |

### 7.2 With the scientific roadmap

| Dependency | Blocks | Until then G shows |
|---|---|---|
| 10G.3 journal v3 (forecast source, quantity basis, c2/c8/c24, gear chance) | Forecast tab Track C/D real metrics | `[?] Not measurable yet` + funnel + projection |
| 10G.4 operational acceptance of the journal | any confirmatory class | "Confirmatory evaluations: none" |
| 10G.5 prospective validation (preregistration v3 approved) | first Confirmatory card | prereg state in Model Lab |
| 10H champion–challenger economics (Track E, INGPAH instrumentation) | Economic incremental claims, Strategy decisions | Estimated proxy only, clearly labelled |
| D4 stale-cache fix (25 §13.3, §11 item 2) | an honest current D4 value | "cached estimate" label |
| Old objective A/B stop decision (04 §3) | — | Pilot badge + audit note (stopping it changes prices: separate PO decision, not this workstream) |

### 7.3 Files

| File | G1 | G2 | G3 | G4 | G5 | Owner / note |
|---|---|---|---|---|---|---|
| `checks_guide.py` | edit (texts, classes) | edit | – | – | – | G |
| `reconfigure.py` | edit (informational mode) | – | – | – | – | G |
| `gui/reconfigure_window.py` | edit | – | – | – | – | G |
| `gui/page_checks.py` | small | rewrite into tabs | – | – | – | G |
| new `accuracy.py` (registry of cards: class, status, vintage) | – | new | edit | edit | edit | G |
| new `studies.py` (report import, hash check) | – | – | new | – | – | G |
| `dataquality.py`, `accounting.py`, `outcomes.py`, `kpisnapshot.py`, `readiness10g.py`, `demandfactors.py` | – | – | read | read | read | unchanged; called, never edited |
| `validationcenter.py`, `gui/page_validation.py` | – | – | – | – | Q3 only | C appends; via coordinator |
| `methodology.py` | section update | new section | edit | edit | edit | G (standing rule: methodology always updated) |
| migrations | none | none | none (files) / ask if index table | none | none | coordinator assigns |
| `checks.py`, `analysis.py`, `tuning.py`, Lua | never | never | never | never | never | out of scope |

---

## 8. Implementation roadmap

Each step is a separate PR on its own branch from `main`, independently reviewable, unmerged until independent review and explicit PO approval. No version bump in feature PRs (programme rule).

| PR | Content | Changes advice the player sees? | Tests |
|---|---|---|---|
| **G1 — Honest advice** (scope set by the PO, §10.1) | Fix the D1 and D4 advice (G-01, G-02) and the weekly routine (G-08); backtest, holdout, tiers and promised Reconfigure → *What would settle this?* driven by `RECONFIGURE_REVIEW` (no Settings proposal, G-04..G-06); intrahour labelled operational (G-10). G-03, G-07 and G-09 are later PRs; test that every rule with `kind` economic/calibration proposes no change; test that `RECONFIGURE_REVIEW` covers `BUILDERS` (exists) and that DECISIONS never names a control that does not exist | **Yes** (removes advice) → needs Q1 | unit tests on plans; golden texts |
| **G2 — Dashboard shell** | Status strip, five tabs, card anatomy, evidence-class badge, vintage line, Learn section; existing `kpi_checks` data only; every card's class and freshness from one registry (`accuracy.py`) | layout only | registry tests (every card has class, source, freshness rule; no-data never green); Qt smoke test |
| **G3 — Market data + studies** | `dataquality` in app (read-only, on backup copy); study viewer for 7A/7B/10A–10F reports (SHA-256 checked against an independent reference of the verified bytes, read-only) | adds information | report-identity tests (tampered report, missing reference and unsupported version refused), dataquality on fixture |
| **G4 — Economic performance** | `accounting` / `outcomes` read-only views; proxy north star labelled Estimated; guardrails; INGPAH `[?]` | adds information | numbers equal the engines' own outputs on fixtures |
| **G5 — Model Lab** | Champion card from `kpisnapshot` runs; challenger registry (static data in repo, reviewed like code); tracks A–E and preregistration status from `readiness10g`; Q3 move if approved | adds information | registry/consistency tests |
| G6 (after 10G.5) | First confirmatory results on the Forecasts tab | — | per preregistration |

Minimum to be useful: **G1 + G2**. G1 is small and could go first on its own.

Effort (indicative): G1 S, G2 M, G3 M, G4 M, G5 S.

---

## 9. Expected discoveries and what would contradict them

| Expectation | Contrary finding to look for |
|---|---|
| Labelling the evidence class reduces over-reading of tiles | The player ignores badges and still acts on colour → test in the real app with the PO (think-aloud on G2) |
| Removing Settings proposals for unsupported rules loses nothing useful | A rule's proposal was in fact backed by later evidence (check each against `readiness10g` before G1 merges) |
| Most "accuracy" questions cannot be answered confirmatorily before 10G.5 | A Track (e.g. B demand error) turns out measurable now from existing L1 data → promote it to Monitoring |
| Offline studies are useful to the player once visible | They are too technical → keep them under Source / Learn, not in the first line |
| Economic tab shows small, noisy numbers | It shows a misleading large number (e.g. cash including crafting materials) → keep layers apart (PR 9 rule) |

Mockups are not evidence of improvement; usability is judged in the real app by the PO.

---

## 10. Product Owner decisions (recorded 17-12-2026)

The questions below were put to the Product Owner in the first version of this report. The Product Owner answered all six on 17-12-2026 05:37 UTC (project thread, message `cmsg_01E4tuuNyf1FK3jDDgwceAGZ6PYJBdjqCFdwoaJccPPkaq`). The answers approve the direction of the design. They authorize no merge: every PR of this workstream, this one included, needs the Product Owner's explicit authorization.

| # | Question | Decision |
|---|---|---|
| Q1 | Reconfigure for backtest, holdout (market replays), tiers and promised vs achieved | **Approved.** These four rules become read-only information under *What would settle this?*. For each rule the window explains what was observed, why the evidence is insufficient, which track and which evidence would decide, and its current state from `readiness10g.RECONFIGURE_REVIEW`. Every proposal and action that would change Settings through these four rules is removed. The in-game timing proposals stay, labelled **operational**. The D1 and D4 advice is corrected to reports 25 and 25A: D1 neutral, D4 off. Current values, defaults and economic policy are unchanged. |
| Q2 | Name, status strip, five tabs | **Approved.** One name, *App accuracy*. Status strip and the five tabs of §6.2 (Market data, Forecasts, Strategy, Economic performance, Model Lab). The strip shows the computation time, the data cutoff, the market, and the state of the evidence and of readiness. Cards show source, class, n, interval and date when available and applicable. Missing data is named explicitly and is never green. Every invented number in the mockups is marked illustrative. |
| Q3 | Readiness gate location | **Approved after PR 130 merges.** App accuracy › Model Lab is where the readiness gate is consulted. The Validation Center keeps the operational journal coverage and links to the Model Lab. Coordinated with workstream C; both surfaces use the same readiness computation. The PR 130 dependency applies to this move only; G1 proceeds separately. |
| Q4 | Heavy engines | **Approved.** The engines of 7A, 7B and 10A–10F run outside the app on a backup copy. The app only imports and shows their JSON reports, read-only. It checks the report's hash against an independent reference of the verified bytes, shows the study's identity, and refuses altered reports and unsupported formats. The light read-only diagnostics of §4 keep their scope. |
| Q5 | Evidence classes | **Approved.** The six classes of §5: confirmatory, monitoring, diagnostic, exploratory, pilot and operational. Proposing an economic or calibration change in Settings requires confirmatory evidence **and** a separate Product Owner decision; nothing is ever applied automatically. The approved operational timing notices stay visible with their own label. The page shows "Confirmatory evaluations: none" while the current sources credit no confirmatory evaluation. |
| Q6 | Weekly routine | **Approved.** The "two signals for several days" rule is replaced by a record of the values, their date, window, sample size and source where they exist. The routine leads to the Model Lab to see which evidence is missing and which evaluation would decide. Every instruction to change Settings because signals accumulate is removed. |

Not decided here (other owners): stopping the old objective A/B (changes prices: an economic decision), the D4 cache fix, journal v3. G1 leaves them out.

Readings recorded with the decisions (independent review of a90783b, `/mnt/project-files/phase0/pr10g2g/REVIEW_39_independent.md`):

- **Q1, operational timing.** "Keep the operational timing notices" is read as: the in-game timing plan keeps its two Settings proposals (`ingame_timing` when no scan was used, `lag_scans` when the API delay looks odd), labelled *operational*. They change data inputs, not a price, a probability or a policy (`RECONFIGURE_REVIEW["intrahour"]` kind "data / operational").
- **Q5 and the objective A/B.** After G1 the objective A/B block (`ab_clear`, `ab_few`, its reader and its (i)) would still tell the player to change Settings on pilot evidence. The PO left the objective A/B out of G1, so G1 does not touch it; the conflict with Q5 is put to the PO with the A/B decision.
- **`RECONFIGURE_REVIEW["changes"]`.** G1 does not edit `readiness10g.py` (its constants are part of the pinned 10G design). The field keeps its meaning "what the rule proposed before G1"; G1 adds its own test that the four rules now propose nothing, and the Strategy tab shows the field as "used to propose".

### 10.1 Consequences for the roadmap (§8)

- **G1 (Honest advice)** is unblocked by Q1, Q5 and Q6, once the independent review of this report finds no blocker. Scope: correct the D1 and D4 advice; make the four Reconfigure rules read-only (*What would settle this?*); keep and label the operational timing proposals; replace the weekly routine. Out of G1: G2–G5, the objective A/B, the D4 cache, journal v3.
- **G2** follows Q2 and Q5 (strip, tabs, card anatomy, classes).
- **G3** follows Q4 (study viewer with independent hash reference).
- **G5**'s readiness move waits for PR 130 (Q3).

## 11. Limits of this deliverable

- Desk audit of code and recorded reports; no new run on real data. Numbers quoted come from reports 04, 07, 23, 25, 26 (backup 20261213-130333) and are not re-verified here.
- Mockup values are invented to show layout and states.
- Nothing was tested in the app or in the game.
