# Independent review: PR #137 (10G.2-G, G1 "Honest advice")

- Reviewed SHA: `8113c37015e79f3b005d186e678b8fb1ce5fdb09` (branch `claude/10g2g-g1-honest-advice`), base `main` c518144
- Date: 2026-12-17
- Reviewer: independent Claude subagent (did not author PR 137)
- Mandate: report 39 §10 (Product Owner decisions Q1, Q5, Q6 of 17-12-2026), G1 scope only

## Verdict: Changes requested (one small blocking finding)

The core mechanics are right and well defended: none of the four rules (backtest, holdout, tiers, promised) can produce or apply a Settings change, the operational in-game timing rule still proposes and saves, D1 and D4 advice is corrected, and the weekly routine is now a record. Scope is clean. One blocker: the new "What would settle this?" window shows the player text from `readiness10g` that became false with this PR, and sends the player to a Readiness gate line that is now false too. The mandate requires texts that claim nothing false. The fix is a few lines.

## Blocking findings

### B1: the window and the Readiness gate it points to show statements that G1 made false

The window's content comes verbatim from `readiness10g.RECONFIGURE_REVIEW`, which this PR deliberately leaves untouched (its PR body says "Not touched: readiness10g.py"). Three things then show up wrong in the real app:

1. **Backtest, "Why that is not enough"**: `downloader/auction_forever/readiness10g.py:236-240` (`RECONFIGURE_REVIEW["backtest"]["concern"]`) ends "*the caution asks for several days but the plan proposes the change at once*". After G1 the plan proposes nothing, so the window contradicts its own "Careful" text (`reconfigure.NO_CHANGE`). It reaches the window through `reconfigure.py:354` (`insufficient=review["concern"]`) and `gui/reconfigure_window.py:150`.
2. **"Before 17-12-2026 this window proposed: …"** (`gui/reconfigure_window.py:156-159`, fed by `reconfigure.py:356`) prints `RECONFIGURE_REVIEW[...]["changes"]` as-is: "*the variant's settings (reconfigure.VARIANT_SETTINGS)*" (`readiness10g.py:235`), which names a code symbol that this PR deletes, plus raw keys (`calib_method`, `survival_mode`, `calibration_cases`, `own_weight`, `recalibrate_on_own_results`, `sell_target`, `objective`) instead of the Settings labels.
3. **Where the evidence stands**: `reconfigure.py:352-353` tells the player "*Validation Center > Readiness gate shows its state*". That section exists (`gui/main_window.py:67`, `validationcenter.py:358`), but its Track A line is `readiness10g.track_status` (`readiness10g.py:1636-1638` at this SHA; :1671-1673 on current main), which reads "*4 Reconfigure rules propose calibration or economic changes without evidence this gate accepts*". After G1 that is false. It still counts `economic_or_calibration_proposals`, which comes from the historical `changes` lists.

**Concrete fix** (any one of these is enough; (a) is the smallest and keeps C's module semantics):
- (a) In `readiness10g.py`, change only display text, which is outside the pinned design hash. `PREREG_DESIGN_SHA256` covers `PREREGISTRATION` only (`readiness10g.py:311, 427-433`), and `RECONFIGURE_REVIEW` is not part of it. Edits:
  - drop the clause "the caution asks for several days but the plan proposes the change at once" from the backtest `concern`, or reword it as history ("until G1 the plan proposed it at once");
  - write `changes` for backtest as plain words ("the winning variant's settings (chance, undercut, bait skip, floors)");
  - Track A `why`: "N Reconfigure rules proposed calibration or economic changes until G1 (17-12-2026); they are read-only now and none rests on evidence this gate accepts".
  
  Coordinate the wording with C (PR 130 is merged and also touches `readiness10g.py`, but not these lines; a test merge is clean).
- (b) Without touching `readiness10g.py`, in `reconfigure.settle()`: map `used_to_propose` through `tuning.BY_KEY[k].label` (with a plain-words entry for the backtest variant) and strip the stale clause from `insufficient`. Also stop citing the Readiness gate's Track A line, or say that its count is historical. Option (b) leaves the Validation Center line false, so (a) is preferred.
- Add a test: no text shown in a read-only window (`settle.*`, caution) contains "proposes the change", "reconfigure.", or a raw `tuning` key. Also add a test that `track_status(...)["A"]["why"]` does not say rules "propose" changes.

## Non-blocking remarks

1. **The `PermissionError` guard is not caught by `plan()`** (`reconfigure.py:139-141` raises, and `reconfigure.py:377` catches only `KeyError, TypeError, ValueError, ZeroDivisionError`). Today no read-only builder calls `change()`, so this cannot fire. If a future builder did, the exception would escape `show_checks`/`open_reconfigure` (`gui/page_checks.py:285, 316`) as an uncaught error in a Qt slot, not as a clean refusal. Failing loudly is a defensible choice, but say so in a comment, or catch it in `plan()` and log it with `changes = []`.
2. **The routine names the old button** (`checks_guide.py:538-539`): it says "Each check's Reconfigure window", but for these checks the button and window are now "What would settle this?". Use the new name.
3. **"Prices and economic recommendations preserved" is shown only structurally.** The tests pin the `tuning.defaults()` hash, check that `tuning.current()` is unchanged, check that `D1_APPLIED == 1`, `D1_POLICY == "neutral"` and D4 is off, and check that the Qt windows save nothing. No test compares pricing output before and after. I accept this because the diff touches no pricing, statistics, `checks.py`, `analysis.py` or `tuning.py` code (verified from the file list), and the existing pricing tests pass unchanged. A golden-price check would make the claim explicit.
4. **The defaults-hash test is meaningful.** I recomputed it independently on c518144: 289 settings, `f833ca1b…b4b3a5`, which equals `DEFAULTS_SHA256`. It still passes after a test merge onto current main 1267a24. Note that it will (correctly) fail on any future PR that legitimately changes a default, and the constant then has to be re-pinned with a reason.
5. **The "existing controls/tracks" test is partial.** `test_texts_drop_the_obsolete_advice_and_name_existing_things` checks only `Track X` letters. It does not check "Validation Center > Readiness gate", "Formulas & methodology, section 15" or "Settings > Advanced > …". I verified by hand that these exist. A cheap assertion against `main_window` page titles and `validationcenter.SECTIONS` would close the gap.
6. **The kind mapping is tied to historical data.** `test_rule_kinds_match_the_readiness_review` asserts `READ_ONLY == economic_or_calibration_proposals`, a list derived from the pre-G1 `changes`. That works today but couples the two meanings. Revisit it when B1(a) is applied.
7. **The "no confirmatory evaluation exists yet" state is hardcoded** (`reconfigure.py:352`) and not read from a computed source. This agrees with Q5 ("Confirmatory evaluations: none"), but it should come from the shared readiness computation once Model Lab (Q3) lands.
8. **The A/B advice still says "Make it the target in Settings"** (`checks_guide.py:526`, and the `ab` (i) text at :363-366). This is correctly left out by the PO's mandate (objective A/B excluded from G1) and is recorded here only so a later G item picks it up.
9. **The hidden_high rule change is correct.** `checks_guide.hidden_flow` now adds `hidden_high` whenever the factor is 1.2 or more, never conditioned on the Sale check, and the decision row says nothing should change. This matches 25 §11 / 25A (D1 is not evidence; D4 stays off: `25_PR10F_DEMAND_FACTORS.md:299`, `25A_D1_SAFETY_CHANGE.md:39`). It is covered by `test_hidden_flow_reading_never_uses_d1`.
10. **The base is stale but merges cleanly.** Main is now 1267a24 (PR 135 and PR 130 merged after c518144). A test merge has no conflicts. On the merged tree, 1272 tests pass and ruff and mypy are clean.

## Correctness checks performed

- **Settings paths.** `ChangeRow`, `put_all`, `save_button` and `put()` all act on `self.rows`, which is filled only in the `elif plan.changes` branch. That branch is unreachable for read-only and informational plans, because `plan.settle` is set and `plan()` forces `p.changes = []` for every non-operational key (`reconfigure.py:383`). `put_all` and `save` are hidden when there are no rows. No other module calls `reconfigure.plan` or `ReconfigureWindow`; the only callers are `gui/page_checks.py:285, 316`.
- **Removed names.** `VARIANT_SETTINGS`, `VARIANT_WHY`, `TARGET_STEP`, `TARGET_MAX`, `OWN_WEIGHT_FACTOR` and `CASES_FACTOR` are not imported anywhere. The only remaining mention is the string at `readiness10g.py:235` (see B1).
- **Operational timing.** `ingame_timing` is proposed when it is off, and `lag_scans` becomes max(current, 30). Both are within range. The Qt test checks put, the Settings form value, the save, and that the open window follows new data.
- **Tests are not tautological.** They drive 4 result sets × 5 settings sets that hit every old proposal branch (objective 1, calibration off, low own weight, red promise, Brier bad, larger backtest win), and the `_Builder` guard is tested directly. The `settle` contents are compared with `RECONFIGURE_REVIEW`; that is a consistency check, not a check that the text is true (hence B1).

## Test results (run by the reviewer)

| What | Where | Result |
|---|---|---|
| `pytest tests/test_reconfigure.py tests/test_checks_page.py tests/test_readiness10g.py` | PR SHA 8113c37 | 104 passed |
| Same three files | test merge of 8113c37 onto main 1267a24 | 104 passed |
| `ruff check auction_forever tests run.py` | PR SHA, merged tree | All checks passed |
| `mypy` | PR SHA (53 files), merged tree (57 files) | no issues |
| Full suite `pytest tests` | PR SHA | 1225 passed (136 s) |
| Full suite `pytest tests` | merged onto 1267a24 | 1272 passed (130 s) |
| GitHub CI on 8113c37 | `test` | success (`windows-exe` skipped) |
| Independent recomputation of `tuning.defaults()` hash on c518144 | | 289 settings, matches `DEFAULTS_SHA256` |

## Scope check

Changed files: `checks_guide.py`, `gui/page_checks.py`, `gui/reconfigure_window.py`, `methodology.py`, `reconfigure.py`, `docs/methodology.md` and `tests/test_reconfigure.py`. Untouched: prices, pricing and statistics modules, `tuning.py` (defaults and ranges), `checks.py` (D1/D4 constants), `analysis.py`, the addons, the objective A/B texts, the D4 cache, journal v3, and G2–G5 (no dashboard redesign). The methodology section 15 rewrite is the documentation that must accompany the behaviour change. **In scope.**

## Real-app checks: pending

- [ ] Open App accuracy (page "Checks of the method") with real data. Each orange or red check among backtest, kept aside, grades and promised shows "What would settle this?", with no Put or Save buttons, and Settings is untouched after closing.
- [ ] Sale check and Hidden flow windows: informational text, with no proposal and no Settings button.
- [ ] In-game timing (0 scans or an odd delay): "Reconfigure (operational)", the operational note, Show / Put in Settings, Save, and the saved value persisted in config.json.
- [ ] Decision guide: the D1/D4 rows read "Nothing to change", the header and routine show the new wording, and ▶ marks correct.
- [ ] Validation Center > Compute readiness: the Track A text (see B1) is consistent with the read-only windows.
- [ ] Formulas & methodology, section 15, renders the new text.
- [ ] config.json and the prices Price Broker receives are unchanged before and after opening every window.
