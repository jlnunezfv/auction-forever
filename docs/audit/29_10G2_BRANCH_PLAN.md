# 29 — 10G.2 coordinated branch plan (B to F)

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
