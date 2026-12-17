# Independent review of report 39 (10G.2-G App Accuracy 2.0) and its seven mockups

- Reviewed commit: `a90783b4ef299d3bd2b17a629e6e97431d88fcd6` (branch `claude/10g2g-app-accuracy`, PR #133, docs only), verified with `git rev-parse HEAD`.
- Date: 17-12-2026
- Reviewer: independent Claude subagent (did not author report 39)
- Scope: `docs/audit/39_10G2G_APP_ACCURACY.md`, `docs/audit/ux/g/g01`–`g07` PNGs and `mockups.html`. I checked them against the code at the same commit (`downloader/auction_forever/…`) and against reports 04, 07, 23, 25, 25A and 26. The repository was not modified.

All `file:line` references below are at `a90783b`. Paths are relative to `downloader/auction_forever/` unless they start with `docs/`.

---

## 1. Findings: verdicts

| Finding | Sev (39) | Verdict | Evidence |
|---|---|---|---|
| **G-01** D1: "Keep the correction on" | P0 | **Confirmed** | `checks_guide.py:498-501`: rows `sale_high` and `sale_low` both say "Keep the correction on". There is no such control. `checks.py:57-59` describes `D1_APPLIED = 1.0` as "Fixed, not a setting". `tuning.py:489-491` records that the former "Sale check: correct the demand" switch is gone. 25A §2 (table) lists that setting as "**removed**". 25A §7 says the Checks page verdict rules were deliberately left unchanged: "They label the tile; they change no setting". So the row is a residue that 25A knowingly left behind, not a regression. `gui/page_checks.py:316-324` always renders all 13 DECISIONS rows; ▶ only marks the ones that apply. The advice is therefore visible on every visit, even while D1 is dormant (n = 3 < 30, 25A §1). On severity: the advice cannot trigger a harmful action, because no control exists. P0 is still justified because it contradicts 25A's containment goal and PO decision Q1. |
| **G-02** D4: "turn the hidden flow on" | P0 | **Confirmed, and the inventory is incomplete** | `checks_guide.py:504-505` (`hidden_high`) says "Consider turning the hidden flow on in Settings". `checks_guide.py:197-203` ((i) "What to do") says turning it on "makes sense". Unlike D1, the control exists: `tuning.py:499-503` (`hidden_flow`, default False), and `checks.py:54` `HIDDEN_FLOW = False` is consumed by `checks.py:244`. The player can act on this advice, and acting changes demand and prices, so P0 is well founded. The advice contradicts all of the following: 25 §11 item 2 ("Keep D4 off", line 299); 25 §13.3 stale-cache design ("D4 stays off", line 475); 25 §9 (line 264, the sold share is "**Not identified**"); 25A §2 / §9.1 (hidden-flow plan "proposes no setting", "D1 is no longer used as evidence"); `reconfigure.py:231-233`; `readiness10g.py:231` (`RECONFIGURE_REVIEW["hidden_flow"]`, "D4 stays off"); and `readiness10g.py:195` (Track B, "D1 neutral, D4 off"). **Missed instances** that G1 must also fix: `checks_guide.py:488` (GROUPS: "Only the hidden flow can change it, when switched on."); `:202` ("Do not turn both corrections on", which treats D1 as a correction you can switch on); `:640-641` (reader: "Watch it for weeks together with the Sale check"); `:642-644` and `:504` (the `hidden_high` rule uses Sale check > 1, i.e. D1, as evidence for D4, contrary to 25A §9.1). |
| **G-03** D1 tones red/orange | P1 | **Confirmed (latent)** | `checks_guide.py:607-615`: orange "its prices lean prudent", red "counts phantom sales, its chances are inflated"; the same wording appears in (i) at `:162-164`. The tone only appears at n ≥ `SALE_CHECK_MIN` (`:588-593`), and today 3 ids pass (25 line 265; 25A §1), so the defect is latent. The cited numbers match report 25: weighted 0.946 [0.81, 1.11] (line 107); 28 % of sales vs 72 % of expiries reach the check (line 211). |
| **G-04** Backtest Reconfigure | P0 | **Confirmed** | `reconfigure.py:236-258`: the best variant's settings are proposed at once, with the caution "several days in a row" and no counter of days. `backtest.py:60-71` has 9 variants plus current. `backtest.py:49` replays 200 moments per market. The reader uses the latest stored run only (`checks_guide.py:648-669`). A3-14 was fixed in PR 5 (`backtest.py:29`). 04 §2 lists A3-15 to A3-19 as stated. 04 §2 says "Until fixed, the backtest is a smoke test, not evidence" (the quote is correct). `readiness10g.py:234-243` requires Track E. Other instances G1 must cover: `checks_guide.py:665` (reader: "Change it only if it keeps winning several days in a row"); `:257-259` ((i): "wait until the same variant wins several days in a row before changing Settings"); `:506-507` (`bt_variant`: "Change that setting in Settings"). |
| **G-05** Holdout / tiers Reconfigure | P0 | **Confirmed** | `reconfigure.py:283-293` proposes `calib_method`, `survival_mode` and `calibration_cases` in **both** branches (Brier bad and ECE bad). `reconfigure.py:309-311` (`_tiers`) proposes `calibration_cases`. `readiness10g.py:244-260` classifies both as "calibration" and requires Track C. Minor: the sentence "Calibration changes are outside the current programme" has no source in the report; cite one or drop it. |
| **G-06** Promised Reconfigure | P0 | **Confirmed; one statement overstated** | `reconfigure.py:355-368`. The proposals are conditional, which the report does not say: `own_weight` ×2 and `recalibrate_on_own_results` on orange or red; `sell_target` +5 points only on red; `objective` only when it is 1. A3-27 matches 04 §5 (line 101). `readiness10g.py:269-280`: target C, 10D selection, "sell_target and objective change prices". The statement "the red branch has never been the observed situation" is **overstated**. 04 §5 (line 105) covers one backup (13-12), which shows under-promising by 2–20 points; it should read "was not the situation on the 13-12 backup". Under-promising is green (`checks_guide.py:841-846`, asymmetric `promise_tone`), so no Reconfigure button appears in that case. `checks_guide.py:521-522` (`promise_red`, "meanwhile aim for higher chances") is an economic Settings instruction, and G1 must remove it. |
| **G-07** Objective A/B "Make it the target in Settings" | P1 | **Confirmed** | `checks_guide.py:516-517`; reader `:762-765` ("make its target the one in Settings if it holds for weeks"); (i) `:360-364`; "The only real experiment" at `:333` and `:492`. Each cited 04 §3 point checks out: A1-24 (contrast ≈ 0), A3-12 (deposits omitted), A3-11 (≈ 28 % false positives) and "Recommendation: stop it". See §3: under Q5 this is still an economic Settings instruction, while the PO's G1 scope excludes the objective A/B. |
| **G-08** "Two signals for several days" | P1 | **Confirmed** | `checks_guide.py:526-529` (ROUTINE). The decision-guide header is in `gui/page_checks.py:242-244`: "two pointing the same way for several days are a reason to change a setting". The finding's file column does not name `page_checks.py`. G1 must change both. |
| **G-10** Intrahour = operational | P1 | **Confirmed** | `reconfigure.py:317-342`: `ingame_timing` only when no scans were used, otherwise `lag_scans`. `readiness10g.py:261-268`: kind "data / operational". This is a labelling item, not a defect. |
| **G-11** Evidence classes not shown | P0 | **Confirmed** | `gui/page_checks.py:205-207`: the only legend is "● fine, ▲ worth a look, ■ a problem, ○ no data yet", which carries no evidence class or status. 07 §5 (line 57): "Every number shows its status … and evidence level". The five kinds listed in the finding match the sources: `checks.py:54,59`, `backtest.py`, `holdout`, `ownresults.promised`, `ab`/`abr`. P0 is defensible for the target dashboard. G2 fixes it, not G1. |

## 2. Factual errors and imprecisions

1. **Tile and block count.** §2 says "11 tiles" and G-16 says "11 blocks". There are **10**: `checks_guide.BLOCKS` and `READERS` (`:892-894`) have 10 keys, and `gui/page_checks.py:210-214` draws one tile per GROUPS key (2+1+2+2+3 = 10).
2. **§4, first paragraph** ("Every module below is offline … never on the live databases … None is reachable from the app today except `readiness10g` … and `kpisnapshot`") is wrong on three points:
   - `outcomes.plan`/`outcomes.write` run **inside the app**, in the addon job, on the live history database (`addonjob.py:65-85`, "Outcomes (PR 9)").
   - `decisionjournal.coverage` is shown in the Validation Center (`validationcenter.py:66-67`). The table row itself says so, which contradicts the sentence.
   - `readiness10g.compute` runs on the **live database** from the Validation Center (`validationcenter.py:198-208`, provenance "live database (display only, not the reproducible backup run)"), not on a backup copy.

   The outcomes row's "Exposure today" should say the app already writes reconciled outcome versions while the Results pages still read the older pairings. This does not affect G1. It does affect the G3/G4 design (Q4's "light read-only diagnostics keep their scope").
3. **"25 §16"** (G-17 and §7.2) is the wrong section. The stale-cache design is in 25 §13.3 (line 475, "Stale-cache correction design (separate PR; D4 stays off)") and in recommendation §11 item 2. 25 §16 is "Working hypotheses".
4. **§3.1, last paragraph:** "(G1, §9)" should point to §8 (roadmap). §9 is "Expected discoveries".
5. **§6.4:** the paragraph "Every number in the mockups is invented …" sits inside the Markdown table. It breaks the table, and the `mockups.html` row is left orphaned.
6. **G-06:** "never been the observed situation" is overstated (see the table).
7. **G-06 / §3.1 table:** the promised proposals are listed as unconditional. In the code they are conditional (see the table).
8. **§2 data table:** "promised … 8 weeks" is imprecise. The horizon rows cover all own auctions, and the last 8 weeks apply only to the weekly rows (`checks_guide.py:440-444`).
9. **G-12:** "show point values only" is imprecise. Holdout, tiers and promised do show n (cases), so what is missing is the interval.
10. **Mockup g06:** "Settings › Pricing" names a group that does not exist. The group is "Price algorithm" (`tuning.py:56-57`), and the current window writes "Settings > Advanced > {group}" (`gui/reconfigure_window.py:45`). This matters for the PO's check that the texts point to existing controls.

Everything else I checked is accurate: the line counts in §1, `market.py:448`, `page_checks.py:177`, DECISIONS = 13 rows, the `RECONFIGURE_REVIEW` row by row against the §3.1 per-rule table (kinds, proposals, tracks and required evidence all match `readiness10g.py:220-280` and 26 §7), PR 118 = D1 safety change (`git log`: 9bb283b), D4 numbers (1.177 / 1.108 / 48 of 108 / 1.00–1.22: 25 lines 78-82, 190), readiness numbers (0 decisions, ≥ 21 weeks at 8 h, ≥ 55 weeks at 24 h: 26 §6 / §12.7), `PREREG_NOT_BEFORE` = 2026-12-17 00:00 UTC, and the preregistration hash prefix `c6f9b443` (`readiness10g.py:433`).

## 3. §10 fidelity to the Product Owner's decisions

Overall the record is **faithful**: all six decisions appear with their substance, and the "authorize no merge" clause is recorded. I could not verify the cited message id from the repository. Points to fix or clarify:

- **Q1, wording.** The PO kept the "avisos operativos de timing" (operational timing *notices*). §10 Q1 says "The in-game timing **proposals** stay", while §10 Q5 says "notices". The reading in §10 Q1 is consistent with `RECONFIGURE_REVIEW` (kind "data / operational") and with Q5, which restricts only economic and calibration proposals. However, it keeps two Settings proposals (`ingame_timing`, `lag_scans`) with their "Put in Settings" action. The G1 PR should say this explicitly so the PO approves that reading. Not a blocker.
- **Q1, all other parts:** faithful. That covers the four rules becoming read-only with observed / why insufficient / track and evidence / current state, the removal of proposals and actions, D1 neutral and D4 off, and unchanged values, defaults and economic policy.
- **Q2:** faithful. The mockup strip says "Confirmatory evaluations **none yet**" instead of the required "Confirmatory evaluations: none" (see §4).
- **Q3:** faithful, including that the PR 130 dependency applies only to the move and that G1 proceeds separately.
- **Q4: §10 is faithful, but the body is not updated.** §4 reuse path 2 still says "The viewer refuses a report whose recorded hash does not match its bytes", which is a self-referential check. Q4 requires "an independent reference of the verified bytes", and a hash stored inside the report cannot serve as that reference. §8 G3 ("tampered report refused") should also name the independent reference. This affects G3, not G1.
- **Q5:** faithful. The PO's "seguimiento" is rendered as "monitoring". One consequence is not recorded: after G1, the objective A/B advice (`checks_guide.py:517, 764, 363`: "make that target the one in Settings") and `ab_few` ("raise the arm B share in Settings", `:519, :750, :364`) would still be Settings instructions backed by pilot evidence, contrary to Q5's rule. The PO excluded the objective A/B from G1. The report should record either that these texts wait for the A/B decision or that the PO allows G1 to neutralise the **text** only, without touching the A/B itself.
- **Q6:** faithful.
- **Added scope: none in §10.** However, **§8's G1 row contradicts §10.1 and the PO's G1 scope.** It still lists "Fix G-01, G-02, G-03, G-07, G-08, G-09 texts", and G-07 is the objective A/B, which the PO explicitly left out. G-03 (tones) and G-09 (holdout green text) are also outside the PO's G1 list. §8 should be aligned with §10.1 before PR 133 is merged.
- **§7.3 vs G1:** `readiness10g.py` is marked "never edited". After G1, `RECONFIGURE_REVIEW[...]["changes"]` (for backtest, holdout, tiers and promised) would describe proposals the code no longer makes, and `reconfigure_review()["proposing_changes"]` (`readiness10g.py:289`) would then be stale. G1 should decide whether to keep these as historical ("proposed before G1") or update them, and should say so.

## 4. Mockups

- **Labels:** all seven PNGs carry "PROTOTYPE · illustrative values · 10G.2-G report 39". `mockups.html` has 8 occurrences.
- **No-data state is never green:** confirmed in every frame. `[?] Not measurable yet`, `[?] Unknown · not zero` and `[-] Off` are grey; Collecting and Estimated are blue; Stale is orange; Failed is red. Green is used only for `[OK] Measured`, `[OK] hash` and `[OK] proposals kept`. The last one (g03, In-game timing) reads like an endorsement; a neutral "operational, kept" would be safer. Minor.
- **Consistency with the report and the decisions:** generally consistent (D1 neutral, D4 off, Reconfigure review table = `RECONFIGURE_REVIEW`, Model Lab read-only, the Track C/D states, no "promote" control). Remarks, all non-blocking:
  - g06 "YOUR SETTINGS": "If you want to try a setting anyway, it is in Settings › Pricing". The group name is wrong (§2 item 10). The phrase "try a setting anyway" also invites the very change that Q1 removes. G1 should name the existing control neutrally or drop the sentence.
  - g01 strip: "none yet" should be "Confirmatory evaluations: none" (Q5).
  - g01 Sale check: "41 auctions" next to "Only 3 ids confirmed" is internally confusing, even for illustrative values.
  - g02 Promised vs achieved shows a 95 % interval (43–55). `ownresults.promised` computes none, so G2 would need a new computation or should show "no interval computed", per the report's own §5 rule.
  - g05 Champion lists "wall (materials), post-or-not EV (gear)" as production sell rules, while the Challengers table lists "New sell rules … pilot running". Check which policy is actually the champion (04 §4: the rules A/B compares the wall rule and gear plan against the old rules).
  - Several "illustrative" numbers are in fact real values from reports 04, 23, 25 and 26 (297 posts, 41 → 49 %, 0.946 [0.81–1.11], 1.177 / 1.108, ≥ 21 weeks). That is acceptable under the label, but report §6.4 says "every number … is invented". Say "illustrative; some taken from reports 04/23/25/26" instead.

## 5. G1 blockers: **none**

Nothing in report 39 or the mockups blocks starting G1 within the PO's scope: correct the D1/D4 advice, make backtest / holdout / tiers / promised read-only, keep and label operational timing, and replace the weekly routine. The P0 findings relevant to G1 (G-01, G-02, G-04, G-05, G-06) are confirmed against the code and against reports 25, 25A and 26.

**Inventory G1 must cover** (so that its tests are complete, derived from this review):

1. **D1/D4 texts:** `checks_guide.py:497-505` (sale_high, sale_low, hidden_high), `:197-203`, `:202`, `:488`, `:640-641`, plus the D1-as-evidence condition of `hidden_high` (`:642-644`; 25A §7 had deliberately left it in place).
2. **Backtest texts:** `:506-507`, `:665`, `:257-259`.
3. **Promised text:** `:521-522` ("meanwhile aim for higher chances").
4. **Reconfigure:** `reconfigure.py:236-311` and `:345-368` must produce no `Change` for the four rules. `gui/reconfigure_window.py` "Show/Put in Settings", "Put all in Settings" and "Save settings" must not appear for them.
5. **Routine:** `checks_guide.py:526-529` and `gui/page_checks.py:242-244`.
6. **Methodology and tests:** `methodology.py:900-915` (Reconfigure section, standing rule). The existing tests `tests/test_reconfigure.py:101-123` (backtest variant → settings; promised/holdout/tiers proposals) and `:133-175` (window fills Settings from the backtest) assert the old behaviour and must be rewritten, not deleted silently.
7. **Unchanged values:** prove that no setting value, default, export or price changes. For example, compare `tuning.defaults()` and `tuning.current()` before and after, and check that `checks.py`, `analysis.py` and `tuning.py` are untouched, as §7.3 states.
8. **Existing controls and tracks:** every control and track named in the new texts must exist (`tuning.BY_KEY`, `readiness10g.TRACKS`). Avoid "Settings › Pricing".

## 6. Non-blocking remarks (fix in PR 133 before merge, or carry into later PRs)

1. Align §8's G1 row with §10.1 and the PO's scope: remove G-03, G-07 and G-09 from G1, or mark them as later PRs.
2. Fix the factual errors listed in §2 (10 tiles; the §4 offline/live statement; 25 §13.3 instead of §16; §8 instead of §9; the broken §6.4 table; the G-06 wording).
3. Rewrite §4 path 2 and §8 G3 to the Q4 rule: hash checked against an **independent** reference of the verified bytes.
4. Record what happens to the objective A/B Settings instructions under Q5 (§3 above).
5. Use the word "notices" consistently in Q1, or state that the intrahour Settings proposals are kept (§3 above).
6. Decide whether G1 updates `RECONFIGURE_REVIEW["changes"]`, and say so; §7.3 currently says "never edited".
7. Mockups: change "none yet" to "none"; replace "Settings › Pricing"; reconsider "[OK] proposals kept" in green; remove the interval on Promised vs achieved, or plan its computation; resolve the champion/challenger sell-rules ambiguity; say which "illustrative" values come from real reports.
8. G-05: source or remove "Calibration changes are outside the current programme".
9. Real-app checks: none were executed by this review. Usability is still to be judged in the real app by the PO (report §9).
