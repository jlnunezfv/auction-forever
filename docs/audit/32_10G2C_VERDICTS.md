# 32 — 10G.2-C Assertions, Verdicts and Evidence Packages

## Status (programme brief §63)

| Field | Value |
|---|---|
| Workstream | 10G.2-C Assertions, Verdicts and Evidence Packages (Thread 1) |
| Branch | `claude/10g2c-verdicts` |
| Baseline commit | `44b8eb9` (main after PR #126, 10G.2-B) |
| Current status | **Awaiting independent review** (and Product Owner design feedback on the mockups in `docs/audit/ux/c/`) |
| Scope completed | assertion engine with per-assertion coverage; six verdict dimensions; immutable evidence packages; PO review/acceptance records; contamination classes; preregistration v4; catalog J-14 v4; Validation Center verdict view and buttons; in-game read-only Results page; methodology §42 |
| Remaining work | 15 catalog assertions not implemented (§12.3); real-data run of the contamination classes; in-game acceptance (§14) |
| Dependencies | B corrections `a2549f5` and `c1733bf` (cherry-picked here as `0ee151c`, `f35e61b`; also in coordinator PR #129); D (journal receipt history) for `dj.acked_ranges_cover_imports`; Decision Journal v3 for explicit test context |
| Shared-file changes | `validationcenter.py` (append-only section + 3 one-line hooks, approved), `gui/page_validation.py` (3 buttons, owned by C), `market.py` (3 store methods, append-only), `broker_export.py` (`verdicts` field, approved), `schema.py`/`migrations.py`/`dbfiles.py` (migration 29, reserved for C), `PriceBrokerForever.toc` (one appended line), `tests/flag_off_scenario.py` (3 additive tables skipped) |
| Decisions requiring coordination | migration number 29 and report number 32 at merge; Style tokens (`ns.Style`) used when the shared shell is loaded, plain marks otherwise |
| CI status | to be reported on the PR |
| PR link | see the PR opened from this branch |
| Operational acceptance status | **Not operationally validated.** Nothing in this delivery was run in Forever. Every run in the tests and in the example package comes from the real addon code under the offline Lua mock. |

## 1. Executive summary

The app now evaluates the evidence of every guided Test Center run with a
versioned assertion engine (`assertions.py`, engine `10g2c-1`). Each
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

App: **1192 passed, 4 skipped** (full suite; was 1164 on the baseline). Addon:
**441 OK** (was 436). ruff clean, mypy clean (57 files). Golden flag-off /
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
