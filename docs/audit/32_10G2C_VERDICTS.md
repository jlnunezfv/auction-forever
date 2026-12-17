# 32 — 10G.2-C Assertions, Verdicts and Evidence Packages

## Status (programme brief §63)

| Field | Value |
|---|---|
| Workstream | 10G.2-C Assertions, Verdicts and Evidence Packages (Thread 1) |
| Branch | `claude/10g2c-verdicts` |
| Baseline commit | `44b8eb9` (main after PR #126, 10G.2-B); main merged in at `a39b411` (PR 129, `c518144`) |
| Current status | **Awaiting independent review** of the corrections to the 17-12 consolidated review (P0-104, P0-105, P0-106, P1-107, C1–C4; §17). Mockups C1–C4 approved by the PO on 17-12. |
| Scope completed | assertion engine with per-assertion coverage; six verdict dimensions; immutable evidence packages; PO review/acceptance records; contamination classes; preregistration v4; catalog J-14 v4; Validation Center verdict view and buttons; in-game read-only Results page; methodology §42 |
| Remaining work | 15 catalog assertions not implemented (§12.3); real-data run of the contamination classes; in-game acceptance (§14) |
| Dependencies | B corrections `a2549f5` and `c1733bf` (cherry-picked here as `0ee151c`, `f35e61b`; also in coordinator PR #129); D (journal receipt history) for `dj.acked_ranges_cover_imports`; Decision Journal v3 for explicit test context |
| Shared-file changes | `validationcenter.py` (append-only section + 3 one-line hooks, approved), `gui/page_validation.py` (3 buttons, owned by C), `market.py` (3 store methods, append-only), `broker_export.py` (`verdicts` field, approved), `schema.py`/`migrations.py`/`dbfiles.py` (migration 29, reserved for C), `PriceBrokerForever.toc` (one appended line), `tests/flag_off_scenario.py` (3 additive tables skipped) |
| Decisions requiring coordination | migration number 29 and report number 32 at merge; Style tokens (`ns.Style`) used when the shared shell is loaded, plain marks otherwise |
| CI status | green on dae2dd2 (test: 1236 passed, 0 skipped; addon OK); corrections head: see the PR |
| PR link | see the PR opened from this branch |
| Operational acceptance status | **Not operationally validated.** Nothing in this delivery was run in Forever. Every run in the tests and in the example package comes from the real addon code under the offline Lua mock. |

## 1. Executive summary

The app now evaluates the evidence of every guided Test Center run with a
versioned assertion engine (`assertions.py`, engine `10g2c-2` after §17). Each
assertion declares the evidence it needs and establishes its own coverage; a
negative assertion ("no post was sent", "no record was written", "no record is
missing") never passes because something is absent. The run's result is shown
as six separate dimensions (execution, evidence, technical, player
observation, independent review, Product Owner acceptance; `verdicts.py`).
**Passed** exists only when all six agree and the review and the acceptance are
bound to the current immutable evidence package (`evidencepkg.py`). Journal
decisions are classified ordinary / test / possibly contaminated / unknown
(`contamination.py`), and preregistration v4 makes "test contamination" a
confirmatory check. The app never records a review or an acceptance by itself.

## 2. Strategic objective

Turn "the player did the steps" into a reproducible technical verdict that an
independent reviewer can check from one package, and keep test activity out of
the forecast-validation sample (10G.5) without discarding unrelated play.

## 3. Current-state findings (before this PR)

* B reported `assertion_coverage: not_evaluated` and `no_capture_problem_detected`;
  neither is coverage (B review P0-100b).
* **C-1**: generic completeness cannot decide a negative assertion: a run with
  no capture problem can still lack the window an assertion needs (a step that
  never captured `calls`).
* **C-2**: TC-03 deliberately reloads where the step forbids it; B records that
  as a deviation, which must not turn its assertions into failures.
* **C-3** (reported to the coordinator, fixed in B by `a2549f5`): when the game
  lacks *one* hooked function, `capture_on` said only `calls:partial`, so "no
  post sent" was undecidable for every run on such a client. `capture_on` now
  names the missing functions; the assertion is decided when none it needs is
  missing.
* **C-4**: J-14 ("no journal record for this key") had no prerequisite proving
  the journal was recording, so its negative assertion could never be
  established. Fixed by catalog `2026.12.16-3`, J-14 v4 (prerequisite
  `journal_capture_on`, origin game).
* **C-5**: the Decision Journal has no field that says a decision was made
  during a test; contamination can only be inferred from Test Center evidence.

## 4. Implemented solution

* **Assertion contract** (`assertions.REGISTRY`): id, kind
  (structural/positive/negative), version, record kinds, capture families,
  functions needed, and an evaluator returning `pass | fail | inconclusive |
  not_applicable` with reasons, the records used and the coverage. Exceptions,
  unknown ids and unimplemented assertions return *inconclusive* (never pass,
  never skipped). `evaluate()` downgrades any negative pass whose coverage is
  not established.
* **Coverage of a window** (`window_coverage`): every step that captures the
  family was entered and ended; a `capture_on` exists in each session spanned;
  every seq is stored; no overflow, loss or capture error; capability full, or
  partial with the missing functions named and none needed. Each missing piece
  is listed.
* Implemented (12): `tc.run_record_complete`, `tc.checkpoint_at_expected_reload`,
  `tc.no_seq_gap` (neg), `tc.no_post_sent` (neg; a post in the run's span in
  `my_posts` fails it even with incomplete coverage),
  `tc.interrupted_after_unallowed_reload`, `tc.capture_restored`,
  `tc.receipt_matches_install`, `tc.acked_records_removed`,
  `tc.spell_sent_and_succeeded_seen`, `dj.no_record_for_key` (neg),
  `ledger.vendor_sale_recorded`, `dj.no_new_record_while_off` (neg).
* **Verdict** (`verdicts.run_verdict`): the six dimensions, versions (addon,
  engine, verdict, each assertion), scope (current or historical for the
  installed release), package state, earlier decisions, historical results
  (project reference, never an acceptance), and a display-only label.
  Expected deviations per test (TC-03) and per type (across characters) are
  allowed; any other deviation, or execution not done, turns a technical pass
  into inconclusive. Abandoned/expired/interrupted runs are never passed.
  Review required when observation and technical result disagree.
* **PO records** (`review_args`, `acceptance_args`): reviewer and source
  required; findings approved / changes requested / rejected; decisions
  accepted / accepted with known failure (only for a technical fail, reason
  required) / rejected / not applicable (reason required). A technical fail
  can never be accepted as passed.
* **Evidence package**: §6.
* **Contamination**: §6.3.

## 5. Architectural changes

New modules `assertions.py`, `verdicts.py`, `evidencepkg.py`,
`contamination.py` (all in the mypy list). `readiness10g.py`: readiness
version 4, check `test_contamination`. New addon file `TestVerdicts.lua`
(read-only Results section, order 25, via `ns.AF.RegisterSection` and
`ns.DataExt.On("verdicts")`). No new frame outside the AF window, no new
saved variable.

## 6. Data-contract changes

### 6.1 Database (migration 29, additive, addon.db)

`tc_package(package_sha PK, run_id, run_rev, created_at, folder, engine,
supersedes, technical, manifest)`, `tc_review(package_sha, recorded_at,
run_id, reviewer, source, finding, note)`, `tc_acceptance(package_sha,
recorded_at, run_id, decision, reason)`. Rows are only inserted; nothing is
updated or deleted.

### 6.2 Evidence package (layout 1)

`<data>/evidence/runs/<run>/<sha16>/`: `raw/records.json`,
`raw/run_revisions.json`, `raw/receipts.json`, `raw/conflicts.json`,
`raw/sources.json` (file name + sha256 only), `raw/definition.txt` (exact
packed definition); `derived/assertions.json`, `derived/verdict.json`,
`derived/evidence.json`; `summary.md`; `manifest.json` (test, catalog sha,
run identity + revision, event identities, source fingerprints, addon/app
versions, Data.lua generation loaded at start, effective settings at start,
engine and assertion versions, results, observations, conflicts, known gaps,
`evidence_fingerprint`, `supersedes`, every file with its sha256). Identity =
sha256 of the canonical manifest (no build time in it). Written to a temporary
folder then renamed; never overwritten; same evidence → same package.
`evidencepkg.verify()` checks every file. Example:
`docs/audit/evidence/10g2c_example/` (mock run, **not Forever evidence**).
Reviews and acceptances are bound to a package; when the evidence changes the
next package supersedes the previous one and earlier decisions are kept, shown
and not carried over.

### 6.3 Contamination classes (`10g2c-contamination-1`)

| Class | Rule |
|---|---|
| test | decision time inside an active step interval of a run of the same installation (step start / resume / continuation until done, pause, interrupt, stop, expiry, abandonment) |
| possibly_contaminated | item of a test opportunity opened during an active step; item named by an item prerequisite of an open run of the same character; item bought during a run within 7 days before |
| unknown | no Test Center tables; addon < 2.11.0; test evidence of the installation not imported after the decision; a gap in the session's test evidence |
| ordinary | otherwise |

Waiting and paused steps are not active, so a long test does not exclude
unrelated play. No historical test identity is invented. Every decision made
with an addon before 2.11.0 is *unknown* (C-5).

### 6.4 Preregistration v4

`READINESS_VERSION = 4`; `CONFIRMATORY_CHECKS` gains `test_contamination`
after `instrument`; populations text added; `PREREG_DESIGN_SHA256 =
38f5d31e…`; draft manifest `docs/audit/evidence/10g_preregistration_v4.json`
(level draft; no approved manifest).

### 6.5 Data.lua

Optional field `verdicts = { v = 1, engine, at, runs = { [run] =
"label|execution|evidence|technical|observation|review|acceptance|pkg12|id=P;…" } }`,
newest 30 runs, one constant per run. Its builder catches every error; the
golden test shows prices and every other field byte-identical with and without
it.

### 6.6 Catalog

`2026.12.16-3`: J-14 v4 adds the `journal` prerequisite
(`journal_capture_on`, game, required).

## 7. UX changes

Mockups first (PROTOTYPE, `docs/audit/ux/c/`, copies in
`/mnt/project-files/phase0/pr10g2c/`): C1 Validation Center verdict table, C2
record review, C3 acceptance of a technical fail, C4 in-game Results page.
Implemented: Validation Center "Test verdicts" section (six columns with mark +
word, package state, per-assertion reasons and coverage), buttons *Build
evidence package*, *Record independent review*, *Record acceptance*; in-game
Results page (read-only; `ns.Style.StatusText` when the shared shell is
present, plain `[ok]/[X]/[?]/[-]` otherwise; never colour alone). Sell, Buy,
Scanner, Settings, Diagnostics and Sync layouts untouched.

## 8. Evidence supporting the implementation

All runs below are produced by the real `TestCenter.lua` under the offline Lua
mock, saved, imported by the real importer and evaluated:

* TC-02 clean run: 4/4 assertions pass with established coverage; label
  "Technically passed — evidence package to build"; after package + approved
  review + acceptance: Passed.
* A posting call captured during TC-02: `tc.no_post_sent` fails, observation
  "as expected" → review required.
* Overflow / missing capture window / lost records: inconclusive with the
  missing pieces listed; `tc.no_seq_gap` fails on a real gap.
* Changed evidence after acceptance: Passed is withdrawn; a new package
  supersedes the old one; earlier decisions shown, not carried over.
* TC-03 deliberate reload: its deviations are expected, assertions pass; a
  login instead of the expected reload fails the checkpoint assertion.
* J-14: inconclusive without journal installation evidence; pass with it;
  fail when a decision for the key exists.

## 9. Regression tests

Superseded by §17.6 (the first local count missed the GUI tests: see there).
At the corrections head: app **1252 passed, 0 skipped** locally with the GUI
tests (QT_QPA_PLATFORM=offscreen), addon **457 OK**. ruff clean, mypy clean (57 files). Golden flag-off /
economic-equivalence test (`test_flag_off_equivalence`, `test_d1_safety`)
passes with the three new tables skipped as additive.

## 10. Integration tests

`downloader/tests/test_verdicts.py` (27 tests) drives the addon through lupa →
SavedVariables → `testcenter.import_saved_file` → assertions → verdict →
package → store → Validation Center HTML → Data.lua → `TestVerdicts.lua`
(`addon/tests/test_test_verdicts.py`, 5 tests).

## 11. Performance measurements

On a 33-record TC-02 run (this container): evaluate_run 0.4 ms, run_verdict
0.9 ms, Validation Center summary 2.8 ms, Data.lua verdicts 1.0 ms, package
build 2.7 ms. Not measured on the real database; the contamination pass is
linear in journal decisions × runs and should be measured on a backup before
10G.5.

## 12. Expected discoveries and actual findings

1. *Some tests remain inconclusive despite successful execution*: **confirmed**
   (missing capture window, partial capability without names, J-14 before v4).
2. *Assertion coverage exposes limits generic checks miss*: **confirmed**
   (C-1, C-3, C-4).
3. *Packages reduce manual inspection*: **plausible, not measured**; the
   summary.md lists every assertion with reasons and coverage, but no review
   has yet used one.
4. *Historical evidence useful but insufficient*: **confirmed by design**;
   shown as project reference, never as acceptance.
5. *Some tests need revised procedures*: **confirmed** (J-14 v4).
6. *A player-confirmed event may not satisfy a technical assertion*:
   **confirmed** (statements are observations; `step_done` basis
   `player_statement` never satisfies a capture).

Contrary finding: none of the implemented TC-01..TC-05 assertions needed a
procedure change; TC-01 is visual and has no technical assertion (it is
decided by the observation, the review and the acceptance).

### 12.3 Not implemented (reported as inconclusive "not implemented")

`tc.slot_emptied_seen`, `dj.wait_inferred_after_6h`,
`dj.post_record_from_queue`, `dj.next_queue_item_not_posted`,
`dj.unresolved_left_bags`, `dj.disenchant_attempt_recorded`,
`dj.disenchant_attempt_failed`, `dj.move_never_confirms_disenchant`,
`dj.units_returned_not_new`, `dj.acked_ranges_cover_imports` (needs journal
receipt history, 10G.2-D), `dj.waiting_records_kept`,
`buy.quote_guard_respected`, `buy.unit_limit_respected` (need quote/limit
evidence), `file.constants_within_budget` (I-04 file measure),
`backup.restore_integrity_ok` (desktop RESTORE).

## 13. Remaining limitations

* Content hashes inside the game (`TC.Hash`) are not cryptographic; package
  identities are sha256 of the app's own files, which proves the package was
  not changed after it was built, not that the game's records are authentic.
* Contamination is inferred, not recorded (Decision Journal v3 dependencies:
  test run field `tr`, forecast source, quantity basis, model family).
* Not run on the real database.
* 15 assertions not implemented (§12.3).

## 14. In-game acceptance plan

After merge and deployment (PO order): TC-01, TC-04, TC-02, TC-03, TC-05 with
the 2.11.0 guide, then: import, build a package per run, give the package and
its `summary.md` to the independent reviewer, record the review with its
source, then record the PO decision. Check in Forever that `capture_on`
names no missing posting function (C-3) and that the Results page shows the
verdicts after the next reload.

## 15. Deployment and rollback

Migration 29 is additive (three new tables); rolling back the app leaves them
unused. Older addons ignore `verdicts`; an older app sends none and the Results
page says so. Packages are plain folders under `<data>/evidence` and can be
deleted by hand; nothing in the app deletes them. No addon or app version
bump in this PR.

## 16. What has not changed

Prices, posting, buying, pricing models, economic policy, fitting,
calibration, D1 (neutral), D4 (disabled), experimental corrections, Sell/Buy/
Scanner/Settings/Diagnostics/Sync layouts, the Test Center's recording and
acknowledgement (except the cherry-picked B corrections), the readiness
thresholds other than the new contamination check, and the approved-manifest
list (still empty). No review or acceptance was recorded by Claude.

## 17. Corrections after the consolidated independent review (17-12)

The review inspected `8522edf`. Each finding is answered below with
Confirmed / Partially confirmed / Refuted, the code evidence, the
reproduction, the correction, the regression tests and what remains.
Commits: `361df2f` (P0-104), `88c6861` (P0-105), `3c1c3bd` (P0-106),
`3d0bed8` (P1-107), then C1–C4, the upgrade test and this report.

### 17.1 P0-104 Assertion-specific capture coverage: **Confirmed**

Evidence at `8522edf`: `window_coverage()` took the *first* `capture_on` of a
step in each session and counted seqs from it to the step's end; it never
looked at `capture_off`, at the families named by the window, at pauses,
resumes or continuations, and `_capability` logic only handled `partial`:
`calls:unknown` and `calls:none` (both written by `TC.CoverageOf`) passed.
`a_no_post_sent` checked the post log over the whole run span, including
long waits, and any market.

Reproduction (tests below, real addon code under lupa, records rewritten):
an early `capture_off`, a missing `capture_on`, a window naming only `ah`,
and `calls:unknown` / `calls:none` / partial without names each gave
**pass** at `8522edf`.

Correction: `capture_intervals()` rebuilds, per session and in seq order,
every interval in which a step capturing the family was active (step running,
resume to running, continuation "continued" → step done, pause, interrupted,
end, a non-continuing continuation, or the end of the session at a load, which
needs a later stored session). Each interval needs a `capture_on` of that step
naming the family, no `capture_off` before its end, no detail record before
the window, a sufficient capability (unknown/none never; partial only with the
missing names recorded and none needed), all seqs stored, no overflow; the run
must be finished. Coverage carries `scope` and the `intervals`. The post log
only counts posts of the run's character and market inside the active
intervals; others are reported as not attributed. `tc.no_seq_gap` states its
scope as the whole run and that it says nothing about families. Engine
`10g2c-2`.

Tests: `test_early_capture_off_is_an_unexplained_interruption`,
`test_missing_capture_on_and_wrong_family`,
`test_unknown_or_absent_capability_is_never_enough`,
`test_a_call_whose_function_name_is_cut_is_not_evidence_of_absence`,
`test_post_log_scope_is_the_active_intervals_of_the_runs_market`,
`test_paused_and_resumed_capture_is_covered_and_the_pause_is_outside_the_scope`
(a real pause + resume: two intervals, both covered; without the resumed
window: inconclusive).

Residual: the interval start is the record that made the step run; between a
load and the continuation record the step is held and outside the scope (the
player cannot post before entering the world, but this is an assumption about
the game, stated in the scope). Arguments other than the function name are
not read by the implemented negative assertions.

### 17.2 P0-105 Conservative contamination attribution: **Confirmed**

Evidence at `8522edf`: `classify()` called a decision ordinary when
`tc_file_state.last_ok_at` (the app's *import* time) of the install was after
the decision; a newer import of an older restored file satisfied it. Overflow,
rejected rows, conflicts and lost control records were not considered;
opportunities were traced only within the decision's session; purchases were
followed for a fixed 7 days; settings changes and open state-changing runs
were ignored; counts had no per-reason breakdown.

Correction (`10g2c-contamination-2`): *ordinary* now requires the decision's
session to be in the stored Test Center evidence and **closed by a later
stored session of the same install** (the file written at its end then holds
every record of it; a restored old file closes nothing), with no missing,
unreadable, conflicting or dropped record and no run with lost control
records in it; otherwise *unknown*. Opportunities opened in an active step of
any session; items named by a run stay possibly contaminated after the run;
test purchases follow the item with no carry period; open runs whose
declared risk is not "none" and that name no item make concurrent decisions
possibly contaminated; settings that differ from the last decision before a
run, until they return, likewise. Waiting/paused steps stay inactive, so
unrelated play is ordinary only when its session is established and none of
these links exists. `reason_counts` and `decisions` keep the original
denominator; `evidence_as_of` is the newest record time of a closed session
(not the import time). Preregistration v4 re-pinned
(`PREREG_DESIGN_SHA256 = 39814c84…`, draft manifest regenerated); it stays a
**draft**: `APPROVED_MANIFESTS` is empty, so no confirmatory window opens.

Tests: `test_contamination_classes` (closed vs newest session, session not
in the evidence, re-import of an older copy, a gap), 
`test_followed_item_and_test_purchase_are_possibly_contaminated` (40 days
later still followed), `test_opportunity_settings_and_open_risky_runs`.

Residual: "closed" is decided per install from stored sessions; a session
whose client crashed (no file written) has no records at all, so its
decisions are *unknown* by construction. Settings drift needs a decision
before the run; without one no drift is detectable (stated). Until Decision
Journal v3 records the test run explicitly, most real decisions will be
*unknown* or *possibly contaminated*: expected discovery 2 confirmed by
design.

### 17.3 P0-106 Reproducible evidence packages: **Confirmed**

Evidence at `8522edf`: the fingerprint covered the run's records, revisions,
definition, conflicts and only `(id, version, status, reasons)` of the
results; the post log, journal, ledger, receipt and file-state rows the
assertions read were neither in the fingerprint nor in the package; the
evaluation and the package contents were read in separate statements;
`verify()` did not check the manifest identity, unsafe paths, or a missing
folder; reuse did not verify; Passed did not depend on the folder.

Correction: every database read of the engine goes through a `Source`; the
live one keeps each query with its exact rows, written to
`raw/inputs.json` (the query is the scope and provenance). The fingerprint
hashes all inputs and the complete assertion output. `build()` evaluates and
assembles inside one read transaction. `verify(folder, sha)` checks the
folder, the canonical manifest, its identity against the recorded package and
the folder name, safe relative paths, each file's sha256 and unlisted files.
Reuse verifies and reports damage. `reproduce()` replays the engine on
`raw/inputs.json` alone and compares with `derived/assertions.json`.
`run_verdict` verifies the current package's folder under
`<database folder>/evidence`; Passed needs `integrity == "verified"`; a
recorded acceptance on a damaged/unverifiable package is labelled as such.
Hashes are described as change detection, not authenticity.

Tests: `test_package_is_reproduced_from_its_inputs_alone`,
`test_a_damaged_or_missing_package_is_never_passed`,
`test_verify_refuses_unsafe_paths_and_unlisted_files`,
`test_an_external_evidence_change_withdraws_passed_without_changing_the_label`
(a post outside the intervals changes the inputs: the technical result stays
pass, the acceptance is not carried over: expected discovery 3 confirmed).

### 17.4 P1-107 Required player observations: **Partially confirmed**

Confirmed: answers were parsed without validating the index range, codes or
duplicates, without checking the game's observation record, and a
technically passed run with missing answers could reach Passed. Release scope
was only text.

Not applicable as stated: the catalog has no optional question; every
question of a definition is therefore required (documented). Adding optional
questions needs a catalog/addon contract change and is not proposed.

Correction: `_observation()` counts an answer only when its index names a
question of the exact definition, once, with code a/n/u, and the last
observation record for it has the same question text and answer; the rest
is listed as not counted. Values: as_expected / not_as_expected / unsure /
missing / not_required (no question: nothing manufactured). Passed needs the
required answers as expected. `passed_for_installed` and the label separate
acceptance on the installed release from a historical one ("Passed on Price
Broker X (not the installed release Y)" / "(installed release not known)").
`next_action` names the one step that moves the run on. Unimplemented
assertions stay inconclusive.

Tests: `test_observations_are_validated_against_the_definitions_questions`,
`test_a_technically_passed_run_without_its_answer_is_not_passed` (expected
discovery 4 confirmed), `test_an_answer_without_its_matching_observation_record_does_not_count`,
release-scope assertions in `test_review_and_acceptance_of_the_exact_package_reach_passed`.

### 17.5 C1–C4 refinements (PO decision 5, approved)

* C1 Validation Center: Next action column; execution "done" shown as "steps
  done, not a verdict"; package state (verified / damaged / not verified /
  outdated); release line (installed vs historical); evidence gaps, answers
  not counted, and the number of not-implemented assertions shown per run;
  historical rows labelled "not an acceptance".
* C2 Record review: the full package identity (read-only, copyable), *Copy
  package identity*, *Open evidence folder*; reviewer and source still
  mandatory; earlier reviews kept per package.
* C3 Record acceptance: wording "your own decision… the app never infers it";
  known failure needs reason, **scope** and **limitation** (new columns of
  migration 29's `tc_acceptance`, unmerged so far); N/A needs a reason and is
  never Passed; technical fail preserved. GUI test
  `test_record_dialogs_show_the_package_identity_and_refuse_incomplete_decisions`.
* C4 In-game Results: `verdicts` v 2 adds test code, title, run revision,
  addon version, package state and next action; the page shows the code and
  title before the run id, "Results published by the app at …", a
  `Style.StatusText` warning line when the run changed since (revision), the
  run was made on another release, or the package is outdated/damaged.
  v 1 lines still parse. Addon test
  `test_v2_shows_test_title_first_publication_time_and_stale_results`.

### 17.6 Test counts and reproducibility

The earlier "1192 passed, 4 skipped" was a local run in a container without
`libEGL.so.1`: `PySide6.QtWidgets` could not be imported, so four GUI test
modules were skipped **as modules** (`test_gui.py`, `test_checks_page.py`,
`test_freshness.py`, `test_reconfigure.py`; each skip hid all its tests).
The 1208 of PR 126 and the 1236 of CI on `dae2dd2` include them. With the
system libraries installed (`libegl1 libgl1 libxkbcommon0 libfontconfig1
libdbus-1-3`) and `QT_QPA_PLATFORM=offscreen`, the corrections head runs
**1252 passed, 0 skipped** (1236 + 16 new tests); addon 457 OK. Green CI is
not claimed as regression equivalence by itself: the golden flag-off tests
(`test_flag_off_equivalence`, `test_d1_safety`) pass unchanged.

### 17.7 Migrations 29/30

C keeps 29, D 30; merge order C then D (coordinator; PR 135 adds a gap
check). `test_upgrade_from_v28_keeps_every_record_and_runs_once` upgrades a
v28 database with Test Center evidence, and a copy restored from it, to the
latest version: every row of `tc_event`, `tc_run`, `tc_run_rev`, `tc_def`,
`tc_file_state`, `my_posts`, `dj_decision` unchanged, the three new tables
empty, and a second start runs no step.

### 17.8 Expected discoveries, challenged

1. Continuous seqs insufficient for negative assertions: **confirmed** (an
   early `capture_off` with contiguous seqs passed at `8522edf`).
2. Some ordinary play unattributable: **confirmed** (the newest session of an
   install is always unknown until a later session is imported; every
   pre-2.11.0 decision is unknown).
3. External evidence can change the basis without changing the label:
   **confirmed** (§17.3 test).
4. Technically correct runs pending for missing observations: **confirmed**
   (§17.4 test).

Contrary evidence looked for: the paused-and-resumed TC-02 run passes with
two covered intervals, so the stricter rules do not make every interrupted
procedure inconclusive; contamination keeps waiting-period play ordinary
when the session is closed and no link exists.

### 17.9 Not changed by the corrections

Prices, posting, buying, models, D1/D4, Sell/Buy/Scanner layouts, the Test
Center's recording, the receipt contract, the approved-manifest list (empty).
Nothing was run in Forever; no review or acceptance was recorded by Claude.

### 17.10 Follow-up review of `fed0f7c` (coordinator's reviewer): B1–B3

P0-105 and P0-106 were found closed; P0-104 and P1-107 partially closed.

* **B1 (P0-104), crashed session: Confirmed.** A session whose saved file was
  never written (a crash) leaves no Test Center record, so the intervals of
  the stored sessions were "established" and a post made in the lost session
  was "not attributed". Correction: `missing_sessions()` looks, between
  consecutive stored sessions of the install inside the run, for evidence
  that the game was played (a post, a gold ledger row or a journal decision
  of the run's character); any such gap is "a session is missing", which
  makes the coverage of every capture-family assertion and of
  `tc.no_seq_gap` not established, and a post of the run's character and
  market there fails `tc.no_post_sent`. Test:
  `test_a_crashed_session_inside_the_run_is_never_covered`. Residual: a
  crashed session with no external trace at all cannot be seen by any part
  of the system.
* **B3 (P1-107), release scope by substring: Confirmed.** `2.11.10` matched
  `2.11.1`. `same_release()` now compares parsed components (2.11 equals
  2.11.0; an unparsable version only equals the same text). Test:
  `test_release_scope_compares_parsed_versions`.
* **B2 (P1-107), repeated answers: Confirmed.** A third repetition re-added
  the answer. Any question answered more than once now counts for nothing
  (listed as not counted), whatever the answers. Test: in
  `test_observations_are_validated_against_the_definitions_questions`.
* **Pending (not a blocker): optional questions.** Supporting them needs a
  per-question `required` flag in the catalog (`docs/audit/tests/catalog.json`),
  the packed addon definition (`O` lines, TestCenter.lua) and
  `verdicts._observation()`. No current scenario is affected: every catalog
  question is required today.
