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

## 5. Workstreams (revision 3)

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

## 9. Programme dashboard (16-12-2026, 19:10 UTC)

Grounded in the branches and messages of the workstreams at that time; statuses use the taxonomy of brief §63. All Product Owner design decisions on the mockups are taken (16-12 18:46, 18:48 and 19:04); every workstream may implement.

| Workstream | Status | Branch | PR | Next |
|---|---|---|---|---|
| Coordination | Merge authorized after P1-102/P1-103 and green CI | `claude/project-thread-dsxrnd` | #129 | merge |
| C — Assertions | Awaiting independent review | `claude/10g2c-verdicts` | #130 | review; migration 29 |
| D — Synchronization | Awaiting independent review; design approved 19:04 | `claude/10g2d-sync` | #131 | review; migration 30 |
| E — Diagnostics & Settings | Implementation; E1–E4 approved 19:04 | `claude/10g2e-settings` | not yet | – |
| F1 — Sell UX | Implementation; layout B, Post in advice colour, WAIT orange, Scanner footer | `claude/project-thread-wo3pv9` | not yet | – |
| F2 — Buy UX | Awaiting independent review; layout A, budget information, Confirm dimmed at 30 s | `claude/10g2f2-buy-ux` | #128 | review |
| F3 — Scanner UX | Awaiting independent review; compact default, no "Stop asking", reading estimate kept | `claude/10g2f3-scanner-ux` | #127 | review |
| G — App Accuracy | Audit and design | `claude/10g2g-app-accuracy` | not yet | – |

Migration numbers: 29 = C, 30 = D; whichever merges second adds the other's number to the migration-list tests. G needs none for its first deliverable.

No workstream is operationally validated. The Test Center itself (B) waits for the in-game session TC-01, TC-04, TC-02, TC-03, TC-05.
