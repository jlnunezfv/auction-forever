# 29 — 10G.2 coordinated branch plan (B to F)

**Revision 2 (16-12-2026): the parallel programme.** B is merged (`44b8eb9`). The Product Owner's programme brief splits the rest of 10G.2 into six parallel workstreams. §5 to §9 below prevail over §1 to §4 where they differ.

**Status:** proposal, 16-12-2026, for the Product Owner. It follows the roadmap in `27_10G2_UX_DESIGN.md` §17.11.

**Goal.** Delivery B starts now. The plan lets Diagnostics & Settings (E) and the Player UX (F) move forward alongside Assertions & Verdicts (C) and Synchronization (D), without conflicting Lua changes. The Product Owner also gets the redesigned interfaces as early as possible.

**Unchanged rules.**
* One delivery per PR, each on its own branch.
* Each PR is independently reviewed and merged only with explicit approval.
* No economic changes; purchase and posting safety unchanged.
* The addon captures evidence and never approves.

## 1. Where conflicts would come from

Price Broker Forever is 16 Lua files. Every delivery touches the addon, so without a rule they would collide in the same files.

| File | Touched by |
|---|---|
| `Core.lua` (slash commands, load, settings defaults) | B, C, D, E, F |
| `UI.lua` (Sell tab, 2,000 lines) | B (tab label), F (layout) |
| `Buy.lua` (Buy tab, 1,600 lines) | B (tab label), F (layout) |
| `Diag.lua` (diagnostics) | E |
| `Data.lua` (reads the app's Data.lua) | nobody in B (B reads its fields itself); C and D through `ns.DataExt` |
| `.toc` and the version string | every release |

## 2. Rule: a shared shell first, then each delivery owns its own files

**B1 (first PR of B) ships the shell that the others plug into.**

1. **`AFWindow.lua`**, the Auction Forever window (`/af`, an AF button on the auction house window, the Options › AddOns entry). It has a **section registry**: `ns.AF.RegisterSection(id, title, order, buildFn, refreshFn)`. Overview, Tests, Diagnostics and Settings are sections. A later delivery adds its own section from its own file, so it never edits another delivery's file.
2. **`ns.SettingsRegistry`** (in `AFWindow.lua`): `ns.SettingsRegistry.Register{ key, label, kind, default, help, section }`. E moves every slash-only setting into the UI by registering it from `SettingsUI.lua`, and `Core.lua` keeps its defaults table.
3. **`ns.DataExt` reader** (in `AFWindow.lua`, so `Data.lua` is not edited): optional top-level fields of the app's Data.lua (`tests`, `receipt`, later `verdicts`, `sync`) are handed to whoever registered for them with `ns.DataExt.On(field, fn)`. C and D add fields without editing `Data.lua` again.
4. **Visible changes:** the tabs become **Sell** and **Buy**, with an **AF Sell / AF Buy** fallback (`/af tabs short|af` and in Settings). Only the label lines in `UI.lua` and `Buy.lua` change; the internal frame names stay. The window shows Overview (versions, data age, journal state) at once.

**Then each delivery owns its files:**

| Delivery | Owns (new files) | Touches in shared files | Can start |
|---|---|---|---|
| **B2 Guided Test Center** | `TestCenter.lua` (runs, checkpoints, `tev`, `runs`), `TestUI.lua` (strip, panel, Tests section) | reads Data.lua `tests` and `receipt` itself; `/af tests`, `/af test status` | after B1 |
| **C Assertions & verdicts** | app side (assertions, verdicts, packages, preregistration); `TestVerdicts.lua` (verdict mirror in the Tests section) | `DataExt.On("verdicts")` | after B2 is reviewed (its run/evidence ids are its input) |
| **D Synchronization** | app side (receipt history, freshness); `SyncUI.lua` (Overview sync block) | `DataExt.On("sync")` | after B2 (it extends B2's minimum receipt) |
| **E Diagnostics & Settings** | `DiagUI.lua`, `SettingsUI.lua` (sections) | reads `Diag.lua` functions; registers settings | **right after B1**, alongside B2 |
| **F Player UX** | `UI.lua`, `Card.lua`, `Buy.lua` layout (their only owner after B1) | none in the others | **right after B1**, alongside B2 |

**Shared-file etiquette.**
* `Core.lua`, `.toc` and `Data.lua` get only one-line, append-only additions: a TOC line, a registration, a slash alias.
* The addon version is not changed in feature PRs. A **release PR** (version, changelog, zip, in-game checklist) gathers the merged features for each in-game test session.
* Two releases can be made in a day if needed.

**App side.** C (assertions, packages), D (sync) and the B2 import of `tev` touch different Python modules. They meet only in `schema.py`/`migrations.py`, so each PR takes the next migration number at merge time, by rebasing; that is a mechanical conflict only.

## 3. Order and timing

```
B1 shell + Sell/Buy + AF window ──► (review, merge, release 2.11.0, check tab names in game)
   ├── B2 Test Center (tev, runs, checkpoints, receipt) ──► C verdicts ──► (C before any confirmatory start)
   │                                                     └► D synchronization
   ├── E Diagnostics & Settings   (parallel with B2)
   └── F Player UX                (parallel with B2)
```

* The Product Owner sees new interfaces with B1 (tabs, window, Overview), and with E and F, which do not wait for C or D.
* The minimum A + B + C needed to collect better evidence keeps its order: B2 then C.
* The 8 missing-journey mockups (doc 27 §17.9) are made before the component that needs them: those for E and F go into E and F; those for B2 and C go into B2 and C.

## 4. Decision

Claude recommended splitting B into two PRs (B1 shell, B2 Test Center). On 2026-12-16 the Product Owner chose **one PR for all of B**. B1 and B2 are therefore delivered together on one branch (`claude/10g2b-test-center`) and reviewed as one PR (report 30). E and F start after B merges; the file ownership in §2 still applies, so they need no Lua changes in B's files.

## 5. Workstreams (revision 4)

| Workstream | Scope | Branch | Report | Mockups |
|---|---|---|---|---|
| Coordination | programme, ownership, shared shell, design system, releases, consolidated visual review | `claude/project-thread-dsxrnd` | 31 | `docs/audit/ux/31_*` |
| C | assertions, verdicts, evidence packages, contamination, preregistration v4 | `claude/10g2c-verdicts` | 32 | `docs/audit/ux/c/` |
| D | synchronization and system health | `claude/10g2d-sync` | 33 | `docs/audit/ux/d/` |
| E | diagnostics and settings | `claude/10g2e-settings` | 34 | `docs/audit/ux/e/` |
| F1 | Sell UX | `claude/10g2f1-sell-ux` (the thread can push only to `claude/project-thread-wo3pv9`, which stands in for it) | 35 | `docs/audit/ux/f1/` |
| F2 | Buy UX | `claude/10g2f2-buy-ux` | 36 | `docs/audit/ux/f2/` |
| F3 | Scanner UX | `claude/10g2f3-scanner-ux` | 37 | `docs/audit/ux/f3/` |
| Release | integrated release candidate(s) | `claude/project-thread-dsxrnd` (later) | 38 | – |
| G | App Accuracy & Scientific Dashboard (added by the PO 16-12-2026 19:04): audit, information architecture, mockups, dependency matrix, roadmap; no model, pricing, policy, calibration or correction change | `claude/10g2g-app-accuracy` | 39 | `docs/audit/ux/g/` |

Each workstream is a separate Claude thread with its own container and git checkout. That is the isolation the brief asks for: no two workstreams share a working tree. Each has one branch and one PR. Each PR stays open until independent review, green CI and the Product Owner's explicit merge approval. Each report opens with the status block of brief §63.

## 6. Ownership matrix (one accountable owner per shared component)

| Component | Owner | Others may |
|---|---|---|
| `Style.lua` (both addons, identical copies) | Coordination | ask for a token; never add local colours |
| `AFWindow.lua` (shell, section registry, SettingsRegistry, DataExt, `/af`) | Coordination | use the contracts of report 31 §2; ask for a new extension point; no wrappers |
| `TestCenter.lua`, `TestUI.lua` (Test Center, test panel, `TestUI.StripLine()`) | Coordination | read; report defects (C and D did) |
| `UI.lua`, `Card.lua` (Sell, the shared item card) | F1 | F2 asks F1 for shared card changes and keeps Buy presentation in `Buy.lua` / new `Buy*.lua` |
| `Buy.lua`, new `BuyUI.lua` / `Buy*.lua` | F2 | E reads `ns.BuyUI.RESOLVE` / `CanResolve()` (agreed) |
| `AuctionForeverScanner/*` | F3 | D and E use F3's published API (`StripLine()`, `GetSettings` / `SetSetting` / `DiagLines` / `Issues`, API version 2); F1 shows `StripLine()` when the Scanner is installed |
| `DiagUI.lua`, `SettingsUI.lua` | E | – |
| `Diag.lua` | E (reads; semantics unchanged) | – |
| `SyncUI.lua`, `synchealth.py`, `gui/page_synchealth.py` | D | E shows D's `ns.Sync.Issues()` / `Summary()` as a card with a link |
| `TestVerdicts.lua`, assertion / verdict / package modules, `gui/page_validation.py` buttons | C | – |
| `docs/audit/tests/catalog.json` (test catalog) | C | other workstreams send their in-game acceptance tests to C |
| Preregistration (`readiness10g.py` PREREGISTRATION, `docs/audit/evidence/10g_preregistration_v*.json`) | C | – |
| `testcenter.py`, `testcatalog.py` (B's import, receipt protocol v2) | Coordination | D extends without replacing; C reads `run_evidence()` |
| `validationcenter.py` | Coordination | C and D add append-only section functions, announced |
| `broker_export.py` (Data.lua writer) | Coordination | C (`verdicts`) and D (`sync`) add append-only fields; golden test: Data.lua byte-identical without them |
| `ownresults.py` import loop | Coordination | D adds one `synchealth.record_import` call per branch, guarded |
| `Core.lua`, `.toc` files, `Data.lua` (addon) | Coordination | one-line, append-only additions (a TOC line, a registration) |
| `schema.py`, `migrations.py` | Coordination (numbers) | migration 29 = C, 30 = D; E and F ask first |
| Addon and app version numbers | Coordination (release PR) | no bump in feature PRs |
| `methodology.py` | each workstream its own section | new section numbers assigned at merge |

## 7. Frozen contracts

These contracts are frozen. A change needs coordination and is announced to every workstream:

- The record and run layouts of B: tev records `install|session|seq|run|kind|at|t|payload`, run layout 2 with 30 fields.
  - The only addition so far is a 4th value of `capture_on`, carrying the missing names.
  - No other format change.
- Receipt v2 (`receipt` in Data.lua): extended only by new optional fields.
- The shell contracts of report 31 §2.
- `TestUI.StripLine()`.
- Style version 1.
- Scanner API version 2 (F3).
- Every economic, posting, buying, scanning and journal behaviour: no workstream changes them (brief §61). Golden behaviour-equivalence tests guard Sell (F1) and Buy (F2).

## 8. Integration and release

- **Merge order** follows approvals, not a fixed sequence.
- **After each merge:**
  - the coordinator records the new baseline in §9;
  - the coordinator asks open workstreams to rebase;
  - migration and methodology numbers are re-checked.
- **Integration test:** the full addon and app suites run on the rebased combination of the approved PRs, plus the golden Data.lua and behaviour-equivalence tests.
- **Release candidates** gather approved merges into one install. A release candidate states:
  - the versions;
  - the PRs and commits;
  - the migrations;
  - changed interfaces and settings;
  - the deployment and rollback steps;
  - the in-game checklist (brief §59; report 38).
- Merge approval, deployment acceptance and operational acceptance stay three different things.

**Corrections to B found by the workstreams.** They are made by the coordinator, on the coordination branch, as separate commits. Workstreams that need them cherry-pick them.

| Commit | Correction | Found by |
|---|---|---|
| `c1733bf` | An empty `tc.defs` table was rejected as a malformed section. | D |
| `a2549f5` | `capture_on` did not name the functions the game lacks, so "no post sent" could not be decided. | C |

## 9. Programme dashboard (17-12-2026, 05:00 UTC)

Baseline: `main` c518144 (PB 2.11.0 Test Center + PR 129 shared shell). The consolidated independent review (17-12 04:50) approved the architecture and the UX direction and granted no merge of PRs 127, 128, 130, 131 and 132. Every workstream answers its own findings in its report.

| Workstream | Findings | PR | Status |
|---|---|---|---|
| Coordination | Part I (decision 5), Part VII | this revision (PR 135) | open until review + approval |
| C — Assertions | P0-104, P0-105, P0-106, P1-107 | #130 | corrections in progress (report 32) |
| D — Synchronization | P0-108, P1-109 | #131 | corrections in progress (report 33) |
| E — Diagnostics & Settings | – (E1–E4 approved) | not yet | implementation |
| F1 — Sell UX | P0-110, P1-111 | #132 | corrections in progress (report 35) |
| F2 — Buy UX | P0-112 | #128 | corrections in progress (report 36) |
| F3 — Scanner UX | P1-113, P1-114 | #127 | both confirmed and corrected (ad49da8); awaiting focused review |
| G — App Accuracy | – | not yet | audit and design (report 39) |

The live copy is `/mnt/project-files/phase0/pr10g2/DASHBOARD.md`. No delivery is operationally validated.

## 10. Consolidated review of 17-12: coordination answers (Part VII)

### 10.1 PR 129 — Confirmed for the inspected head, already corrected in the merge

The review inspected `0d61e91`. P1-102 and P1-103 were done in the next commit, `af688ec` (`Registry.Get` returns `value, state, why` and keeps `false`; strict toggles, numbers, choices; PR description and doc 31 rewritten), and PR 129 was merged as `c518144` after both workflows passed on `af688ec`. The inspected head therefore still had the defect; `main` does not (`AFWindow.lua` `Registry.Get` ends `return v, "ok"`; tests `test_registry_false_missing_and_failed_reads`, `test_registry_strict_numbers_and_definitions`, `test_registry_choices_failure_and_owner_refusal_keep_value`). The superseded wording (WAIT blue, neutral button) survives only in doc 31 §6 as the record of what the Product Owner overruled.

Feature branches: F1 (#132) and C (#130) merged `main` in; F2 (#128) and F3 (#127) rebased onto it. The duplicated shell commits dropped out in all four. D (#131) and E rebase or merge `main` before their next push.

### 10.2 Migrations 29 (C) and 30 (D) — Confirmed risk, guarded

`migrations.apply()` runs every step whose number is above the database's `schema_version` and stamps the number of the last one run. A build holding step 30 without 29 would stamp v30; when 29 arrived later, `29 <= 30` and it would be skipped for ever. The engine did not support a missing preceding step.

Correction (this revision): `migrations.gaps()` lists versions missing between `BASELINE` and `latest()`. `HistoryDB` refuses to open the file before building any table (the focused review found that the schema build, which runs before `apply()`, would otherwise add the newer step's empty tables and stamp a brand-new database with the latest version), and `apply()` refuses on its own as well. Tests: `test_the_steps_have_no_gap`, `test_a_build_with_a_missing_step_refuses_to_update` (v13 file, steps 14 and 16: nothing runs, the file is byte-identical and stays v13; a new database is not created at all).

Consequence: **C (migration 29) merges before D (migration 30).** D's branch, once rebased on a `main` with this guard and without 29, fails its migration tests: that is the intended signal. If D is approved first, it waits for C or C's migration alone is merged first; D is never renumbered silently.

Upgrade tests for the integration branch (report 38), run on the rebased combination of C and D:
1. v28 file → integrated schema (29 then 30), every pre-existing table and row count unchanged;
2. v29 file (C merged alone) → v30;
3. backup restore of a v28 copy, then startup → v30;
4. repeated startup: no step runs twice;
5. a copy of the real database (read-only source, scratch copy), as for earlier migrations.

### 10.2b Methodology section numbers

Main ends at section 41 (Test Center). Assigned, in merge order: **42 = C** (verdicts), **43 = D** (sync & health), 44 = E, 45 = F1, 46 = F2, 47 = F3, 48 = G. A workstream that needs no methodology section leaves its number unused; numbers are not reassigned.

### 10.3 Test counts — reconciled

| Head | App tests | Skipped | Source |
|---|---|---|---|
| PR 126 merged (`44b8eb9`) | 1208 collected | 0 | local, same environment as below |
| `main` `c518144` | 1209 passed | 0 | local (Linux, Python 3, PySide6 with `QT_QPA_PLATFORM=offscreen`, GUI tests included) and CI |
| C `dae2dd2` | 1236 passed | 0 | CI log of PR 130 |
| D `eb44c31` | 1226 passed | 0 | CI log of PR 131 |
| This revision | 1211 | 0 | local |

+1 on `main` is `c1733bf`'s regression test; +2 here are the migration-gap tests. The "1192 passed, 4 skipped" in report 32 was C's local run of its branch before `main` was merged in, in C's own container; the CI run of the same suite on C's head has 1236 passed and no skips. The 4 local skips were whole GUI modules (`test_gui`, `test_checks_page`, `test_freshness`, `test_reconfigure`) skipped because C's container lacked libEGL; with the system libraries and offscreen Qt, C's corrected head gives 1252 passed, 0 skipped (report 32 §17). CI uses the same command as the local runs (`python -m pytest -q tests`, Qt offscreen), so GUI tests are included in both. A green CI is not claimed as regression equivalence: the economic golden tests (Data.lua byte-identical, sell/buy behaviour scenarios) are named in each report.

### 10.4 Shared reload guard (from F3's P1-114)

`TC.ReloadCheck()` in `TestCenter.lua`, also exported as the global `AuctionForever_ReloadCheck() -> ok, why`, is the single answer to "may the UI reload now?". It refuses while a Test Center step forbids a reload, while a post waits for the game's confirmation dialog (`Post.pending`), and while a purchase was sent without an answer (`Buy.inflight.state == "buying"`). An UNKNOWN purchase is saved and survives a reload, so it does not block. Other deliveries add guards with `TC.AddReloadGuard(name, fn)`; a guard that errors refuses. Price Broker's Save evidence button and panel use it; the Scanner's Send to the app calls it under `pcall` and keeps its own active-scan guard when Price Broker is absent; D's reload advice should call it before recommending a reload. Tests: `test_reload_check_refuses_pending_post_and_unanswered_purchase`, `test_reload_guards_from_other_deliveries_fail_closed`.

### 10.5 Integrated in-game release (report 38)

After the corrected PRs are approved and merged, one release candidate (Price Broker 2.12.0, Scanner next minor version, app build from `main`) with deployment and rollback steps. In-game acceptance in short, separate sessions, in the Product Owner's priority order, never mixing conflicting prerequisites:

| Session | Content | Prerequisites | Uses the Test Center? |
|---|---|---|---|
| S1 | TC-01, TC-04, TC-02, TC-03, TC-05 | AH open; one character; no pending purchase | is under test itself |
| S2 | Sell: order ticket, Post colours, manual post, post status attribution (F1 P0-110) | items in bags; no purchase in flight | yes, once S1 passes |
| S3 | Buy: quote, expiry dim at 30 s, confirmation, UNKNOWN two-step resolution (F2 P0-112) | gold; a cheap commodity; separate from S2 | yes, once S1 passes |
| S4 | Scanner: cooldown, complete and incomplete scans, saved/imported, Send to the app refused during a scan | Scanner installed; scan cooldown free | yes |
| S5 | Settings and Diagnostics (E) | none special; no active test | yes |
| S6 | Sync & health stages and verdict presentation (D, C) | an app import between two reloads | yes |

Each session states its expected evidence (journal, buyTrace, tev, receipt) before it starts. Mock and offline results are never reported as in-game evidence.

