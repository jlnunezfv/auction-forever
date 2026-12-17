# Independent re-review: PR #137 (10G.2-G, G1 "Honest advice"), round 2

- Reviewed SHA: `0f2dd18586f5222d00fb72caa5edc2e7bd79a840` (branch `claude/10g2g-g1-honest-advice`). The fix commit sits on 191bd0b, which merges main 1267a24 (PR 130 and PR 135) into the branch. The whole PR is `git diff 1267a24 0f2dd18`.
- Date: 2026-12-17
- Reviewer: independent Claude subagent (did not author PR 137)
- Previous round: `REVIEW_G1_independent.md` (SHA 8113c37, Changes requested, blocker B1)

## Verdict: Approve with remarks

B1 is resolved. No new blocking finding. The remarks below are wording leftovers outside the window, plus follow-ups. None of them shows the player a false statement about what the windows do.

## B1 status: resolved

The fix (`0f2dd18`, 4 files, +47/-13) does the following:

1. **Backtest concern** (`readiness10g.py:241-244`). The clause "the plan proposes the change at once" is gone. The new text says the backtest runs with today's inputs on the Python engine rather than the deployed Lua rules. That is true: see the `backtest.py` module docstring (today's calibration and reserve floor) and audit 04, A3-17 ("Replays the Python engine, not Lua"). The same claim already appears in `checks_guide.py:258`.
2. **"Before 17-12-2026 this window proposed: …"**
   - Backtest's `changes` now reads "the winning variant's settings (chance aimed at, undercut, bait skip, floors)" (`readiness10g.py:238-239`). That matches the deleted `VARIANT_SETTINGS` at 1267a24 (sell_target, max_undercut, bait_skip, floor_rule/reserve_rule, market_floor).
   - `reconfigure.settle()` now maps keys through `tuning.BY_KEY[k].label` (`reconfigure.py:354`). The window therefore shows, for example, "Correction of the chances; Hazard model of the time to sell; Auctions checked per day" and "Weight of my results; Recalibrate after new sales of yours; Chance to sell aimed at; Recommended price aims for". I checked all seven labels against `tuning`.
   - No code symbol is left in any text the window shows.
3. **Promised concern** (`readiness10g.py:278-282`). The raw keys `sell_target` and `objective` became "the chance aimed at" and "the objective" in both `concern` and `evidence_before_any_change`.
4. **Track A in the Validation Center** (`readiness10g.py:1675-1678`). The text now says "N Reconfigure rules that proposed calibration or economic changes are read-only (since 17-12-2026, report 39) until this gate accepts evidence for them". That is true after G1. The count still comes from the historical `changes` lists (4). A new comment at `readiness10g.py:220-222` says these lists record what each rule proposed before 17-12-2026, so the count keeps its meaning.

I read every text the read-only and informational windows show at 0f2dd18. That covers `settle.insufficient`, the track names, `evidence`, `state`, `used_to_propose`, the problem/matters/steps of each builder, `NO_CHANGE`, `INVESTIGATE_ONLY` and `window_title` for backtest, holdout, tiers, promised, sale_check and hidden_flow. None of them claims a proposal, names deleted code or shows a raw settings key. The references they make all exist: Validation Center > Readiness gate, Formulas & methodology section 15, and Tracks B/C/E in `TRACKS`. The routine and the hidden-flow (i) text now name the "What would settle this?" window (`checks_guide.py:203, 539-540`), which closes round-1 remark 2.

## readiness10g.py: display strings only

`git diff 191bd0b 0f2dd18 -- downloader/auction_forever/readiness10g.py` changes the following and nothing else:
- one comment;
- the backtest `changes` string (still one non-empty entry, so `proposing_changes` and `economic_or_calibration_proposals` are unchanged);
- the backtest and promised `concern` / `evidence_before_any_change` strings;
- the Track A `why` f-string.

No constant, `kind`, `track`, `PREREGISTRATION`, `PREREG_DESIGN_SHA256` or logic changed. `RECONFIGURE_REVIEW` is outside the pinned design hash. `test_readiness10g.py` passes.

## New tests: real proofs

- `test_what_would_settle_this_says_nothing_stale` checks six keys. It asserts that the window texts contain no "proposes the change", no "reconfigure.", and no `snake_case` token that is a `tuning` key, and that the Track A `why` says "read-only" and not "rules propose".
- `test_plan_turns_a_refused_proposal_into_no_change` uses a rogue builder that calls `change()` for backtest. The test asserts that `plan()` returns `changes == []`, a `settle`, and the builder's `problem`. Because `settle` is set only after the builder has run, the test cannot pass through the early return.
- **Negative check.** I ran both tests against the pre-fix tree 191bd0b (`git archive` to /tmp, new test file copied in): 7 failed. The four read-only keys failed on stale text, raw keys and Track A. The two informational keys failed on the Track A assertion. The refused-proposal test failed with an uncaught `PermissionError`. Both tests are therefore real proofs.
- Limit: the raw-key regex catches only keys with an underscore. A one-word key such as `objective` would pass, but in plain prose it reads as a normal word. Acceptable.

## Scope

The fix touches only `checks_guide.py` (two strings), `readiness10g.py` (display strings), `reconfigure.py` (label mapping and the `PermissionError` catch) and `tests/test_reconfigure.py`. The whole PR against 1267a24 has the same eight files as round 1 (checks_guide, gui/page_checks, gui/reconfigure_window, methodology, readiness10g, reconfigure, docs/methodology.md, tests). It does not touch prices, defaults, `tuning.py`, `checks.py`, `analysis.py`, economic logic, the objective A/B, the D4 cache, journal v3 or the dashboard (G2–G5). **In scope.**

## New blocking findings

None.

## Non-blocking remarks

1. **Stale `finding` string in the readiness report** (`readiness10g.py:305-309`). The text says rules "should stay informational … (proposal for 10G.2, nothing changed here)". The Validation Center does not show this string; it only goes into the `reconfigure_review` part of the readiness10g report JSON (`readiness10g.py:1730`). After G1 it is outdated. Suggested text: "… these plans are read-only since 17-12-2026 (G1, report 39)". Coordinate the wording with C, since this is C's module.
2. **Track A estimand wording** (`readiness10g.py:185-186`, "whether its proposed change improves its own target"). The Validation Center does not show this either, and it reads correctly as the historical or hypothetical question Track A would evaluate. Only consider it if C revises TRACKS.
3. **Methodology section 39** (`methodology.py:2165-2167`). It still says "The Reconfigure advice of the backtest, holdout, tiers and promised checks rests on evidence this check does not yet accept". This is not false, but "advice" could now point to section 15 ("read-only since 17-12-2026"). It is a small wording item.
4. **`PermissionError` handling.** Round-1 remark 1 is resolved by the new catch at `reconfigure.py:378-380`. A refused proposal becomes no change and keeps the observation. The silent catch has no log line. That is acceptable because the defence-in-depth `p.changes = []` follows, and the new test covers it.
5. **Round-1 remarks still open and still non-blocking:**
   - (3) there is no golden-price before/after test, although the diff touches no pricing code;
   - (5) the "existing controls" test checks only Track letters;
   - (6) `READ_ONLY` is tied to the historical `changes` list;
   - (7) "no confirmatory evaluation exists yet" is hardcoded until Model Lab (Q3);
   - (8) the A/B "Make it the target in Settings" text is out of G1 scope by mandate.
6. **Network during the test run.** The full suite tried www.wowhead.com 7 times, and the sandbox proxy refused each attempt (403). The suite still passed, so these calls are optional or mocked. This predates the PR and is noted only for reproducibility.

## Test results (run by the reviewer at 0f2dd18)

| What | Result |
|---|---|
| `pytest -q tests/test_reconfigure.py tests/test_checks_page.py tests/test_readiness10g.py` | 111 passed (17.9 s) |
| `ruff check auction_forever tests run.py` | All checks passed |
| `mypy` | Success: no issues found in 57 source files |
| Full suite `pytest -q tests` | 1279 passed (141.6 s) |
| New tests on the pre-fix tree 191bd0b | 7 failed (as expected: the tests discriminate) |
| GitHub CI check-runs on 0f2dd18 | `test` completed / success; `windows-exe` completed / skipped |

## Real-app checks: still pending (none run)

- [ ] Open App accuracy (page "Checks of the method") with real data. Each orange or red check among backtest, kept aside, grades and promised shows "What would settle this?", with no Put or Save buttons, and with readable setting labels on the "Before 17-12-2026 this window proposed" line. Settings is untouched after closing.
- [ ] Sale check and Hidden flow windows: informational text only, with no proposal and no Settings button.
- [ ] In-game timing (0 scans or an odd delay): "Reconfigure (operational)" shows the operational note, Show / Put in Settings and Save. The saved value persists in config.json.
- [ ] Decision guide: the D1/D4 rows read "Nothing to change", the routine names "What would settle this?", and the ▶ marks are correct.
- [ ] Validation Center > Compute readiness: the Track A line reads "… are read-only (since 17-12-2026, report 39) …".
- [ ] Formulas & methodology, section 15, renders the new text.
- [ ] config.json and the prices Price Broker receives are unchanged before and after opening every window.
