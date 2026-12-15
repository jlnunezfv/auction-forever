# 10 — Implementation Roadmap (revised)

Phase 0 audit, 13-12-2026; **revised after the user's external review**. **Approved by the user on 13-12-2026** with the order below (Decision Journal MVP before point-in-time backtesting) and the precisions recorded in 04 §4.6 (shadow mode), 06 (journal context fields, limits of loss detection) and 08 §2b (acceptance criteria by kind of change). PRs after #97 are reviewed by the user before merge.

## 1. Rules that shape the order

1. **Three kinds of change with different acceptance criteria** (08 §2b): correctness fixes, statistical improvements, economic strategy changes. **Correctness fixes are not economic changes.** A confirmed defect (a guard that does not guard, a wrong game fact, a probability shown for a price it was not computed for, a backup policy that can destroy good copies) is fixed with regression and integration tests, without an A/B. Where the game's real mechanics are uncertain, the defect is closed only after the in-game case passes.
2. **Economic strategy does not change** in PRs 1–9: no change to the gear strategy, the wall rule, the predictive models, demand factors or label rules in production. Corrections of data biases are built behind flags that default to the current behaviour and are measured offline (04 §8); PR 10 switches them one at a time with approval.
3. **Safety is not delayed by infrastructure.** The few diagnostics the safety fixes need go inside the safety PR.
4. Every PR is small, on its own branch, reversible, and passes 08 Gates 1, 3 (and 5 if it touches an addon). None is merged without the user's review during Phase 0.

## 2. Sequence

| # | PR | Depends on | Economic change? |
|---|---|---|---|
| 1 | Phase 0 Audit and Data Quality Tool (#97) | — | no |
| 2 | Critical Safety and Backup Protection | 1 | no (guards) |
| 3 | Minimum Viable Diagnostics | 1 | no |
| 4 | Correctness and Truthful Display | 2 (shared Buy/Post code), 3 helpful | no (correctness) |
| 5 | Measurement Integrity | 1 | no |
| 6 | Decision Journal MVP | 4 (FIFO auction id), 5 (gap/truncation plumbing) | no |
| 7 | Point-in-Time Backtesting and correction replay | 5 (daily KPI snapshots) | no |
| 8 | Decision Journal Full Decision Coverage | 6 | no |
| 9 | Unified Outcomes and Economic Accounting | 5, 8 | no |
| 10 | Controlled Economic Experiments | 7, 9, user approval per change | **yes, one at a time** |

**Difference from the user's proposed order:** the Decision Journal MVP moves before point-in-time backtesting (6 ↔ 7). The two do not depend on each other, but a decision that is not logged today can never be recovered, while the replay can run later on backups; the rules A/B pilot ends ≈ 27-12 and the next comparison needs opportunity-level logs from as early as possible. To keep the replay possible, PR 5 starts saving the daily KPI snapshots it needs. If the user prefers the original order, nothing else changes.

## 3. PR details

### PR 1 — Phase 0 Audit and Data Quality Tool (#97, open)
* **Scope:** `docs/audit/00–13`, specialist reports, evidence scripts; `dataquality.py` (read-only, immutable backups) + tests.
* **Acceptance:** the user's review; CI green (done).
* **Tests:** 3 new tests; full suites green (450 app, 199 addon).
* **Rollback:** revert the PR (documents and a standalone tool only).

### PR 2 — Critical Safety and Backup Protection
* **Scope:**
  - Broker Buy: every entry kind (flip, buy list, craft) respects its unit limit — bought units since the entry's `since` are subtracted (A5-01/A4-11).
  - Commodity buy guard, defensive and independent of how the game reports the quote: refuse Confirm when `total > limit × quantity` or when quantity exceeds the units listed under the limit at the last search; refuse Confirm on a quote older than 30 s or after a new `COMMODITY_PRICE_UPDATED` (A5-02, A5-03). These guards can only block purchases, never buy more.
  - Backups and addon file copies: a failed or corrupt copy never rotates good copies out; `integrity_check` on the new backup; keep the newest verified copy always (A5-15, A2-32). Documented restore test.
  - Minimal diagnostics needed to verify these: `/pbf mark <id>` and a ring of buy events (quote, confirm, result) in SavedVariables.
* **Depends on:** PR 1.
* **Acceptance:** B-07 passes in game; B-03 never offers Confirm above the limit; B-01 still passes; a corrupt test file does not remove a verified backup (I-07); restore test done on a copy.
* **Tests:** Lua mocks for each entry kind, quote above limit, stale and re-quoted quotes; Python tests for backup rotation with a failing check; integration test restoring a backup into a temp folder.
* **Rollback:** addon: reinstall 2.4.0 from `data/addon-backup`; app: revert; guards are additive (worst case they refuse a purchase).

### PR 3 — Minimum Viable Diagnostics
* **Scope:** `/pbf diag` (versions, Data.lua age and counts, market, pending post/buy, log sizes vs caps), `/afs diag`, `/pbf diag post` (dry run, no API call), the full event trace ring, and a Data.lua parse and constant-count check in the app before replacing the file (keeps the old file if the new one fails).
* **Depends on:** PR 1 (uses PR 2's `mark` if merged first; otherwise ships its own).
* **Acceptance:** I-03 and I-04 measurable from the tools; no protected API call in any diag path (code review + mock assert).
* **Tests:** Lua mocks assert no `C_AuctionHouse` mutating call from diag; Python test for the Data.lua guard with a file over the limit.
* **Rollback:** revert; diagnostics have no effect on behaviour.
* **Status (2026-12-13):** built — Price Broker 2.5.0 (`/pbf diag`, `/pbf diag post`, `/pbf trace on|off`, `/pbf events`), Scanner 1.9.0 (`/afs diag`, scans record rows expected and unreadable), app `luacheck.py` refuses a Data.lua that does not parse or holds more than 262,143 different values (count checked against Lua 5.1 at the limit) and keeps the last good file. Methodology section 25. Merged as PR #99.
* **Review follow-up (P1-08, P2-09, I-04):** the Data.lua check is a parser of a strict data subset of Lua 5.1 (assignments of literals and table constructors), so a file it accepts compiles; it refuses anything outside the subset, and regression tests compare its answers with a real Lua 5.1. Non-finite numbers (nan, inf) stop the export before any file is written. The trace also records `AUCTION_HOUSE_POST_WARNING` and an ItemLocation argument as its bag and slot. The Data.lua count is not the SavedVariables budget: I-04 was measured on a read-only copy of the real `PriceBrokerForever.lua` (11,278 constants, docs/audit/05 results).
* **Still pending in game (not passed until executed):** PR 98 B-05; PR 98 full restore test on copies of the real backups (integrity check of history and addon parts); PR 98 detection of a foreign purchase (Blizzard tab) in the real client; PR 99 the new diagnostic commands (`/pbf diag`, `/pbf diag post`, `/pbf trace`, `/pbf events`, `/afs diag`); I-04 to be measured again before the Decision Journal capacity is set.

### PR 4 — Correctness and Truthful Display
* **Scope:**
  - The SELL line never shows a probability that was not estimated for the price shown: remove the hard-coded 80 % and the reuse of `rec`'s chance for other prices; show "chance not estimated for this price" instead (A1-02, A1-31).
  - AH cut by effective market (5 % faction, 15 % neutral) sent from the app's settings to Lua and used by the gear plan and every Lua cut (A1-12).
  - Auction id attached FIFO by (item, quantity, price) (A5-04).
  - Non-finite numbers never written to Data.lua (A1-28).
  - Checks page labels the rules A/B "pilot — descriptive, underpowered" with n and an interval.
* **Depends on:** PR 2 (same Lua files; avoids conflicts).
* **Acceptance:** S-21 ids correct; S-03 on a neutral AH uses 15 %; no SELL line shows a chance without a source; snapshot tests of the decision text.
* **Tests:** Lua mocks: cut per market, FIFO with two posts < 1 s, decision text for prices above/below `rec`; Python: Data.lua export with NaN/inf.
* **Rollback:** reinstall previous addon; revert app commit. The gear-cut fix changes gear advice on neutral houses only (the user's market is a faction house).
* **Status (2026-12-13):** built, Price Broker 2.6.0 + app (database version 21), awaiting the user's review (not merged). Chances only for the decision they were estimated for (price = rec, quantity = usual stack / one piece of gear, listing ≥ Sell within), otherwise "Chance not estimated"; source field `cs` (model / market / market+own); no fixed 80 % anywhere. Cut by market via `Data.Cut` (app sends `cut`). Auction ids FIFO with `idMatch` (single / same / fifo / foreign; old near-post ids marked `lifo`), guessed ids never pair mails. Rules A/B labelled a descriptive pilot with group sizes and 95 % intervals, no winner. Non-finite values: covered by PR #100 plus luacheck on every path (tests). Methodology section 26.
* **Review of PR #101 (2026-12-13):** P1-10 confirmed: gear chances are the item + suffix's sale history (rate x share of sales by then), not conditioned on price; now source `variant` [`+own`] [`+default-timing`] and shown as history, never as a chance at a price (SELL line, gear plan, cards); old-arm gear keeps `model` at its price and stack; gear model and strategy unchanged. P1-11 confirmed: `my_posts` key has 1-second resolution and no suffix / duration / deposit / id, so `INSERT OR IGNORE` dropped distinct posts; minimal safeguard: addon post number `seq`, colliding posts saved whole in `my_post_collisions` with the kept post flagged `collided` (its id untrusted), re-imports idempotent, a later import only fills in an id, NULL `id_match` untrusted, old ids classified `lifo` / `legacy`; nothing deleted, merged or overwritten. **Full post identity (key rebuilt on `seq`) is deferred to PR 5**, which owns import integrity and needs a table rebuild. Final review: a collision row keeps every field of the logged post (`detail.post`); its fingerprint is suffix | duration | deposit | auction id | seq # n-th identical one, so old posts with different ids from different files never collapse; a colliding post that later gets its id is filled in when exactly one stored post can be it, else kept beside them marked uncertain for PR 5. P2-12 done: pilot intervals labelled approximate, not adjusted for clustering by item + suffix, with distinct item variants per group.
* **Still pending in game (not passed until executed):** S-21 ids on two quick posts (and `seq` in the saved file); S-03 on a neutral AH (15 %); the SELL line at rec / below / above rec and for a gear item (history text, no chance at a price); plus everything carried from PR 98 / PR 99 (B-05, full restore, Blizzard-tab purchase detection, diagnostics in the client, I-04 re-measure).

### PR 5 — Measurement Integrity
* **Migrations:** 21 is taken by PR 4 (auction-id evidence, `seq`, `my_post_collisions`); PR 5 uses **22**, the Decision Journal MVP (PR 6) **23**, later PRs from 24 on.
* **Scope:** full post identity (migration 22: my_posts key rebuilt on the addon's `seq`, the collisions kept by PR 4 reconciled into it from the full post fields saved in `my_post_collisions`, uncertain ones kept as evidence; additive, history kept); ledger `/reload` keeps the session and records AH/mailbox open-close times (A4-35, 07 I2); buy source kept on import (A4-17); detect truncation by log caps and salvage the good rows of a file with one bad row (A2-27, A5-12, A5-16); backtest computes the reserve floor before "current settings" (A3-14); daily snapshot of item KPIs needed for point-in-time replay (small table, kept 400 days).
* **Depends on:** PR 1.
* **Acceptance:** session hours within 5 % of the activity proxy on a test file; purchase sources visible in My flips; a truncated fixture raises a warning; backtest variants differ when the floor binds.
* **Tests:** Python fixtures for reload sequences, truncated SavedVariables, mixed buy sources; regression test for A3-14 order.
* **Rollback:** revert; the snapshot table is additive (can be dropped without affecting anything else).
* **Status (2026-12-13):** built on branch `claude/pr5-measurement-*`, Price Broker 2.7.0 + app (database version 22), awaiting the user's independent review (not merged). Report and reconciliation: `docs/audit/14_PR5_POST_IDENTITY.md` (migration 22 run on a copy of the real backup: 430 → 430 rows unchanged; the real saved file recovers the 2 posts the old key had dropped; 3 imports, 0 changes after the first). Session hours on the A4-35 sequence: 3.0 h (activity proxy 3.0 h). Craft purchases left out of My flips with the source shown. Truncation warnings and salvage of cut files. Backtest after the reserve price. Daily snapshot in `kpi_snapshots`.
* **Still pending in game (not passed until executed):** a /reload writes `resume` and the AH / mailbox rows appear (`/pbf` ledger); a craft purchase reaches My flips as left out; plus everything carried from PR 98 / 99 / 100 / 101 (B-05, full restore, Blizzard-tab purchase detection, diagnostics in the client, I-04 re-measure, S-21, S-03 neutral 15 %, SELL display tests).

### PR 6 — Decision Journal MVP (06 §11)
* **Scope:** migration 23 (`dj_opportunity`, `dj_decision`, `dj_outcome`, `dj_gap`, `my_posts.decision_id`), importer with gap detection; addon writes POST / OVERRIDE decisions with the MVP fields as one string per record.
* **Depends on:** PR 4 (FIFO id), PR 5 (truncation plumbing), I-04 measured.
* **Acceptance:** ≥ 95 % of posts over 7 days have a decision row; zero uncovered seq gaps; constant count of the SavedVariables file stays under the budget set by I-04.
* **Tests:** 06 §10.
* **Rollback:** addon setting `journal off`; tables are additive and ignored by older versions.
* **Status (2026-12-13):** built on branch `claude/pr6-decision-journal-*`, Price Broker 2.8.0 + app (database version 23), not merged. Report: `docs/audit/15_PR6_DECISION_JOURNAL.md`.
  * Revised after the user's independent review (P0-17 execution evidence, P0-18 explicit decision id in the post log, P0-19 conflicts kept and left out of the ack, P1-20 frozen recommendation, P1-21 independent coverage denominator and journal import retry, P1-22 per-market statistics run), then the final review (P0-17b identical consecutive posts, P0-18b decision id in post reconciliation, ack-by-id residual risk). Answers in 15 §13. Merge approved by the user once CI is green.
  * Migration 23 on a copy of the real data: my_posts 442 → 442 unchanged.
  * Constant budget: the real file has 11,472 constants; 15,083 with a full journal (2,500 ring strings, 500 overflow lines), limit 262,143.
  * Rollback: `/pbf journal off` stops new captures only (waiting records kept and still imported); full rollback = reinstall Price Broker 2.7.x.
  * Operational acceptance (≥ 95 % of eligible posts linked over 7 days, zero unexplained gaps, which is still not proof of no loss) has not started: it needs 2.8.0 in game. In-game cases J-01 to J-11 are pending.

### PR 7A — Point-in-Time replay foundation (04 §6, §8)
* **Scope:** replay of the observed price, the Champion and the app's recommendation on your own complete posts, reading only data available at decision time, in a **strict** replay (only data whose availability time is recorded: no API picture, since no download time is stored) and an **approximate** one (API picture available a stated delay after it was taken, sensitivity 0 / 5 / 15 / 60 min); evidence levels observed (exact price; confirmed / unique / heuristic pairing), simulated (commodities, the post's own house, own sales left out), censored (window after `now`), not simulated; simulator validation; replay flags for A2-01 split into `reappear` and `cap_units` (S1, S2, S3 against S0), default off, read by nothing in the app.
* **Depends on:** PR 5 (snapshots).
* **Acceptance:** invariance tests pass (strict, approximate, availability by independent truncation, real subset); report reproducible from (backup stamp, `now`, commit) with a full input fingerprint; S0 reproduces the Selling results (a regression test, not L1 validation).
* **Tests:** leakage tests (A3-45), golden file on a fixture DB, horizon, attribution, house, exact evidence, validation.
* **Rollback:** revert; production unaffected.
* **Status (2026-12-14):** PR #105 **merged** after the user's final review (P0-24b evidence vintage, P0-29 extract integrity). Report: `docs/audit/16_PR7_POINT_IN_TIME_BACKTEST.md`. Real backup 20261213-130333 (extract built by the tool): 393 opportunities, S0 = Selling results 393/393; S1 / S2 / S3 change 0 simulated outcomes (which says nothing about their effect on the statistics: PR 7B).

### PR 7B — Isolated statistics recomputation and A2-01 impact engine
* **Scope:** recompute the item statistics in a sandbox copy for S0 and for each A2-01 correction (`reappear`, `cap_units`, both), and compare label mix, demand, percentiles, probabilities, recommended prices and the exported decisions (Data.lua fields), item by item, scored on L1 truth where it exists.
* **Depends on:** PR 7A (merged 2026-12-14, PR #105).
* **User criteria (2026-12-14):** independent copies of the same backup per scenario; code, settings, item universe and horizon constant; the existing statistics engine; S0 checked against the stored statistics with any difference explained, never forced; absolute and relative changes per item with median, P90, P95 and maximum, the 20 most affected items, unchanged vs economically relevant, statistics vs effective recommendations; validation on confirmed own evidence with training / calibration / evaluation separated, no historical probability scored with later information, Brier / ECE declared when not possible; fingerprints of inputs, settings, code and results, resumable runs that never mix scenarios, two equivalent runs identical; no recalibration, no strategy optimisation, no production activation, no corrections 2–6, no economic claim from statistics alone.
* **Acceptance:** S0 recomputation identical to the stored statistics of the backup (or every difference explained); every difference attributed to one correction; no production change.
* **Status (2026-12-14):** PR 7B open, unmerged until the user's independent review. Tool `correctionimpact.py`, report `docs/audit/17_PR7B_CORRECTION_IMPACT.md`, methodology section 30.
* **Review (2026-12-14, user, merge not authorised):** P0-30 full input and scenario integrity (file SHA-256, effective settings, environment, scenario content hash checked on reuse); P0-31 temporal preflight (no data after the stored run, one vintage), engine vs label window, the same settings for correction, rebuild, recompute and export; P0-32 scratch safety (tool-owned work folder, lock, overlap both ways, temporary copies); P1-33 exported-field changes above analytical thresholds vs actual decisions (not measured); P1-34 L1 evidence grouped per auction, clean subset only; section 9 cohort analysis and hypotheses. All answered in report 17 (§1, §3.3–§3.9, §4). Strategic aim: where A2-01 has impact, how much and why, not that it improves economic results.
* **Final review (2026-12-14 12:51, user):** results and method approved; merge authorised after P0-30b (code fingerprint = the whole `auction_forever` package, current and stored code) and P0-32b (an existing lock is always refused; explicit recovery; cleanup only of tool-marked copies). Done; no correction is active in production. Findings hold for backup 20261213-130333 only; near-threshold changes are evidence of sensitivity, not causal proof or measured decisions.
* **Follow-ups found by the review (not in this PR):** expiry and cancellation mails carry no auction id, so L1 cannot see false sales (PR 9 reconciliation); the engine's bucket edges and rounding ties make some statistics jump on one-ulp differences (a correctness question for a later PR); decision-level impact of the flips needs the replay or the Decision Journal (PR 8).

### Corrections 2–6 of 04 §8.1
* After the dependencies of PR 8 (full decision coverage) and PR 9 (unified pairing, outcomes), each evaluated alone in the replay before any production activation (PR 10).

### PR 8 — Decision Journal Full Decision Coverage
* **Scope:** opportunity life cycle and dedupe; WAIT / VENDOR / DISENCHANT / NONE; overflow path and warnings (06 §2, §6).
* **Depends on:** PR 6.
* **Acceptance:** dedupe cases pass in mocks and in game (S-01, S-10, S-16 extended); no silent loss in the overflow test.
* **Rollback:** `journal off` or reinstall the PR 6 addon.
* **Built (14-12-2026, PR 8 branch, unmerged until review):** Price Broker 2.10.0, record version 2, DB version 24 (docs/audit/18). One opportunity per character, market, item and suffix ends with one record: explicit POST / OVERRIDE / VENDOR (merchant click; exact gold confirms, buyback reverses) / DISENCHANT (cast sent; cast result); inferred WAIT / NONE (units held, 6 h without a look or 24 h open); UNRESOLVED (units gone, other character 7 d, evicted from 400 open). Parent and previous links, units kept and checked (opened + added − gone = at the end), overflow by action, open opportunities imported, opportunity numbers never seen reported. The PR 6 silent 24 h forgetting is removed. 34 addon + 24 app tests; migration 24 on a real copy (doc 18 §8). In game: S-01/S-10/S-16 extended and J-12..J-20, none executed.
* **After the independent review (14-12-2026, P0-35..P0-39, P1-40; doc 18 §17):** an explicit end is an attempt, its execution a separate status; vendor gold confirms only when unique, exact, with the merchant open and the units gone from the bags; a buyback reverses only after its gold and the units back; disenchant needs one clicked item and the item gone from its slot (else counted as unsupported, `DE_CONFIRM` switch for J-15); returned units (`qr`) instead of the 60 s lag; PR 6 rest unknown; interruptions (journal off, older addon) end `UNRESOLVED/interrupted`; the frozen recommendation kept for every end; app state only from canonical records, contradictory closures and equal-time snapshots flagged, execution evidence checked against the action; coverage in three cohorts. +39 addon, +32 app tests. J-19 and VENDOR/DE validation stay pending.
* **For PR 9 from PR 8:** the opportunity is the unit of analysis (not the post), and linked opportunities (markets, sequential attempts) are not independent; an attempt is not a disposition until confirmed; WAIT is "held", never a choice; `left_bags` mixes storage and disposal; earlier recommendations of an opportunity are counted, not stored; opportunities, records and executions are different cohorts (doc 18 §10).

### PR 9 — Unified Outcomes and Economic Accounting
* **Scope:** one post↔mail pairing algorithm with suffix and `pair_method` (A2-23, A2-24); versioned `dj_outcome` with late reconciliation; cost basis with buy source; the North Star proxy and INGPAH (07) computed by one module with `policy_version`.
* **Depends on:** PR 5, PR 8.
* **Acceptance:** the two old pairing outputs reconciled on the backup (differences listed and explained); INGPAH computable for the journal period; outcome versions append-only.
* **Rollback:** revert; old pages keep their previous computation until switched.
* **Built (14-12-2026, PR 9 branch, unmerged until review):** DB version 25, docs/audit/19, methodology 32. One engine (`outcomes.py`) ties every mail to posts by character, item and suffix with a class (exact / unique / ambiguous / unknown) and the failing rule; versioned append-only outcomes per post at 24 / 72 / 168 h, point in time, frozen at horizon + 7 days; `dj_outcome` filled from the journal (vendor only when confirmed, disenchant never valued); `accounting.py` report (unknown cost never 0, own transfers out, concentration, independence, vendor vs relisting, negative evidence; INGPAH not computable, proxies labelled). Real copy: expiry mails 97.4 % reliable (184 tied to their post, new negative evidence), sales 82.2 %; old pairings differ on 14 / 4 posts, all explained. Old pages unchanged.
* **After the independent review (14-12-2026, P0-41..P0-46, P1-47; doc 19 §15):** client and API auction ids are not one namespace (no exact match from equal numbers; exact needs one namespace and no contradiction, competing exact mails never first fit); realm and house checked; a sale without price is weaker evidence; full vs residual expiries; per-post horizon outcomes never summed: the accounting reconciles once at a common cutoff with a conservation check; provisional / mature / frozen states (a late run never freezes provisional figures), late imports counted, execution evidence by the cutoff (a later buyback never changes an earlier horizon), run manifest with the journal and parameters; one lot ledger over all history (lots used once, never for units posted before the purchase, craft consumed, per character; all costs estimated); unknown gross / cut / deposit never zero, money in layers with coverage; PR 8 conflicts excluded, VENDOR / DE unvalidated; North Star proxy of 07 §2 restored; per-attempt vendor comparison; permutation reference for repeated posts; post-to-API-auction links measured apart. Reconciliation planned outside the write lock.

* **Merged 14-12-2026 (#108)** after the final review (P0-44b, P0-45b, P0-48, §5; doc 19 §18).

### PR 10A — Experimental Readiness and Validation Baseline (docs/audit/20)
* **Scope:** versioned validation dataset with separate evidence axes (mail-to-post identity, post-to-API identity by region + house + auction, outcome completeness, conflict / validation status); five separate times with the 7B preflight; manifest with full effective settings; frozen baseline (production statistics, a reconstructed export projection, the limited 7A price replay and the not-yet-built full Champion kept apart; 7A / 7B reports bound only when compatible); evidence quality and selection-bias report; 10G eligibility funnel and 10H readiness; feasibility matrix and pre-registered protocols for 10B–10H. Offline, read-only, nothing activated.
* **Built (14-12-2026, branch claude/pr10a-validation-*, unmerged until independent review):** `validationbaseline.py`, methodology 33. Revised after the PR #109 review (P0-49–P0-52, P1-53; docs/audit/20 §11–§15; final review P0-51b, P0-52b, P0-52c). Real copy (backup 20261213-130333): 430 posts, 388 binary full observations, 0 confirmed API identity (L3 empty); the API-linkable subset sells 31 % vs 54 % and the gear mix explains only 15 % of that gap; the relist signal re-labels 9 own sales; missed sales 10 / 52 vs false sales 1 / 68; ICC item 0.28; 7A and 7B historical references (7B settings circular: taken from its own header); 10B label effect undetectable at any size; 10G 0 eligible at every horizon, 10H not ready (fail-closed).
* **Next steps prepared, not implemented:** 10B A2-01 (deterministic acceptance prepared, §15); 10C truth set and migration of the old pairing consumers; 10D own-calibration selection bias; 10E labels; 10F global factors; 10G recalibration; 10H Champion–Challenger. Each a separate PR, review and approval, confirmatory only on a prospective sample, with a 14-day guardrail period after any activation.

### PR 10B — A2-01 auctions listed again after they ended (docs/audit/21)
* **Scope:** root cause of reappearing auctions (an auction missing from one picture is ended, a later sighting only updated the row); prevention in `history.record` behind `reappear_fix` (default off); historical repair and exact rollback through the `auction_reopenings` audit table (`lifecycle.py`, migration 26, additive); kpi rollups of touched days redone; deterministic invariants; impact through the 7B engine against the 10A baseline; 14-day guardrail protocol.
* **Built (14-12-2026, branch claude/pr10b-reappear-*, unmerged until independent review; merge != activation):** prevention (setting) and historical repair (explicit command, verified backup) as separate operations; restore exact or refused; evidence classes exact / estimated / unrecoverable; identity-conflict episodes. Revised after the PR #110 review (P0-54–P0-57, P1-58; docs/audit/21 §12). Real copy (backup 20261213-130333): 28,818 exact + 933 estimated repairs, 0 not repairable; invariants 29,751 / 933 -> 0; gross 1,782,013 units removed, net hourly sold -1,408,499; conservation holds; incremental rollups = full rebuild; restore byte-identical, refused once a row changed; impact 343 exported rows above threshold (337 independent of the imputed hour); flag off identical to the previous main commit (frozen inputs and real backup). Not activated. Final review (15-12, docs/audit/21 §13): P0-54b backup identity (all parts, integrity at use, evidence equality, refused atomically) and maintenance boundary (restore only before the next download; rollup rebuilds allowed), P0-55b retention boundary recorded by `prune_auctions` and day status complete / incomplete / unknown, P0-59 activation baseline (pre-existing / worsened / new / resolved; no baseline = not measurable). Merge authorized after these; `reappear_fix` stays off, no production repair; prevention and historical repair need separate approvals; guardrail thresholds pending the activation review.

### PR 10C — Duplicates and truth-set reconciliation (docs/audit/22)
* **Scope:** A5-04, A2-23, A2-24, A2-28, A3-28: inventory of every pairing consumer; the three pairings (A calibration, B Selling results, U unified engine) on identical frozen inputs; duplicate mails and posts; conservation and attributed proceeds per pairing; a reproducible truth set with evidence grades; import idempotency; A2-01 interaction only in an isolated offline scenario. No consumer moved.
* **Built (15-12-2026, branch claude/pr10c-duplicates-*, unmerged until independent review):** `truthset.py` (offline, copy of a backup), `outcomes.legacy_links`. Real copy (backup 20261213-130333, twice identical): 0 conservation violations in any pairing; 12 identical-mail clusters, all absorbable; 62 second reads already kept apart; 2 calibration API cases that may duplicate a post; A vs U 14 posts (12 split sales, 10 gear), B vs U 4 (ambiguous kept); sell-through A 53.3 / B 54.2 / U 53.7 %; re-import adds nothing; A2-01 changes no own pairing. Migration of consumers proposed (doc 22 §8), not done. Revised after the PR #114 review (15-12, doc 22 §11): P0-60 stable post identity in `legacy_links` and exact reproductions of `ownresults.cases` and `sellresults.load` (387 A cases and 430 Selling results posts identical); P0-61 API cases classed api_only 6 / absent from A 0 / possible overlap 2 / demonstrated 0 (both possible overlaps are one sale mail stored with and without the buyer); P0-62 clusters feasible mail by mail (12 of 12); P0-63 separate eligibility columns from the 10A row (389 complete, 388 binary: the difference is 1 partial sale; the 12 posts U recovers vs A are complete but none mature); separate copies, input fingerprints, content hash. Still unmerged.

### PR 10 — Controlled Economic Experiments (each a separate PR and approval)
* **Order:** the six data-bias steps of 04 §8.1, each switched on alone only if its offline replay improved L1 scores; then Challenger rules via shadow mode (wall rule) and properly sized tests (gear), against the Champion, on economic value per opportunity (04 §4.3, §4.6).
* **Acceptance per change:** pre-registered metric, MDE, reading date; guardrails (07 §4) not breached for 14 days.
* **Rollback per change:** its flag back to the old default.

## 4. What the user needs to do

1. ~~Review PR #97 and approve this sequence~~ — done 13-12-2026.
2. Run the **P0 go/no-go list** of 05 §2 (≈ 40 minutes, cheap items) — on 2.4.0 now for B-03, B-05, S-12, S-14, I-03, I-04, and again for B-07/B-03/B-05 after PR 2 is installed.
3. Decide each PR 10 change individually when its replay report is ready.

## 5. Out of scope (by instruction)

New commercial features, new complex predictive models, automatic replacement of pricing algorithms, cloud migration, Retail version, destructive database changes, deletion of history, credential changes, higher API call limits, merging to main without review, simultaneous changes of several economic rules, any automatic in-game action, and (until approved) changes to the gear strategy, the wall rule or the predictive algorithms.
