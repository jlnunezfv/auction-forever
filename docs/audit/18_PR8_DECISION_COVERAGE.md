# 18 — PR 8: Decision Journal, full decision coverage

Phase 0, roadmap PR 8 (docs/audit/10), design docs/audit/06. Price Broker Forever **2.10.0**, journal record **version 2**, database **version 24**.

**Status:** code, tests and documents done; the independent review of 14-12-2026 (P0-35 to P0-39, P1-40, measurement semantics) is answered in §17 and in `/mnt/project-files/phase0/PR107_review_response.md`. **Not merged**: it waits for explicit approval. **None of the in-game cases below has been run**; VENDOR and DISENCHANT are **not validated** until the Forever cases J-12 to J-16 run. The PR 6 seven-day operational acceptance (until 20-12-2026 18:38) is separate and is not affected by this PR.

What this PR does **not** do: no pricing change, no strategy change, no automatic action in game, no outcome or value model, no cost basis or INGPAH (PR 9), no corrections 2–6. No economic behaviour was changed to make the journal easier: the hooks only watch (they never change a click, a sale or a spell), and every journal error is caught and counted.

## 1. Why

PR 6 recorded an opportunity only when it ended in a post. That is a selected sample: items looked at and then held, sold to a vendor, disenchanted, mailed away or forgotten were invisible, and PR 6 even **dropped open opportunities silently after 24 h** (`Journal.Start`, PR 6 report §16). PR 8 makes every opportunity looked at in the tab end with exactly one record, and keeps what was recommended, what you did, what the game confirmed, what is only inferred and what stays unresolved apart.

## 2. The opportunity state model

One opportunity per **(character, market, item id, suffix)**, holding all units of that item in the bags (several stacks are one holding).

```
                 first look in the tab (Journal.Evaluated)
                               │
                               ▼
   ┌────────────────────── OPEN ───────────────────────┐
   │  same opportunity: re-select, search refresh, tab  │
   │  switch, AH close/reopen, /reload, restart          │
   │  revision when the recommended price or kind changes│
   │  units: q0 (open), qa (added), bl (gone, no action) │
   └───┬──────────┬──────────┬──────────┬──────────┬────┘
       │          │          │          │          │
  POST/OVERRIDE  VENDOR   DISENCHANT  timeout,    timeout, units gone /
  (sent)       (merchant  (spell      units held  other character unseen 7 d /
       │        click)     sent)          │        evicted (table full)
       ▼          ▼          ▼            ▼          ▼
    explicit   explicit   explicit     inferred    unknown
                                     WAIT / NONE  UNRESOLVED
       │          │          │
       └── rest of the units > 0 ──► a new OPEN opportunity, parent = this one
```

Every new opportunity also names the **previous** opportunity of the same key (`ob`), kept 7 days.

**An explicit end is an attempt, not a disposition** (review P0-37). The opportunity ends when the action is sent, because the decision was made then; whether the game carried it out is the attempt's execution (`exec_status`: awaiting, confirmed, failed, unknown, reversed), kept apart. The units of the attempt stay explainable: the next opportunity of the key carries them as `qp` (with the attempt's decision `pd`) until the attempt is confirmed, and units that show in the bags again count as **returned** (`qr`), never as new inventory (`qa`). A confirmed attempt's units are consumed: more units after it are new. Opportunities whose observation was interrupted (journal off, an older addon loaded) carry `ic = 1` and can never end inferred (review P0-39).

### 2.1 Timings: design 06, MVP (PR 6), PR 8

| | 06 design | PR 6 MVP | PR 8 |
|---|---|---|---|
| Opens | first recommendation | first evaluation | first evaluation (unchanged) |
| Same opportunity | reselect, tab, refresh, reload, AH reopen within 6 h | any interaction within 24 h of **opening** | any interaction while open; ends after **6 h without a look** or **24 h since opening** |
| POST / OVERRIDE | closes | closes at `sent` | closes at `sent` (unchanged) |
| VENDOR / DE | ledger hooks | not recorded | merchant sell click / Disenchant cast sent, closes; gold / cast result = execution |
| WAIT | 6 h without action | not recorded | inferred: 6 h without a look, units still held, a recommendation was shown |
| NONE | 6 h after AH close | not recorded | inferred: as WAIT, but no recommendation could be given |
| Not acted, units gone | — | silently forgotten after 24 h | UNRESOLVED `left_bags` |
| Other character | — | silently forgotten after 24 h | UNRESOLVED `expired` after 7 days unseen |
| Partial post | remainder with `parent` | `dj.rest` link, no expiry | closed-entry link with the remaining units, 7 days |

**Differences from 06, and why.** (a) The 6 h clock starts at the **last look at that item**, not at the AH close: the AH close says nothing about which items were considered, and a look is per item. (b) The 24 h ceiling stops an item that is looked at every few hours from staying one opportunity for days. (c) Inference needs **a reading of the bags**. It happens only when the auction house opens or closes or a merchant opens, never at load, because the bags may not be loaded yet. If the bags read as empty, nothing is inferred (tested). (d) WAIT and NONE are both "held". Their difference is only whether a recommendation existed, never a stated intention.

## 3. Evidence semantics

| State | Where it lives | Means | Never means |
|---|---|---|---|
| Recommendation | `rk`, `rp`, `rt` (frozen at the time it was shown) | what the tab showed | what you did |
| Explicit action | `a` ∈ POST, OVERRIDE, VENDOR, DISENCHANT with `ev = explicit` | the addon saw you do it (post call, merchant sell click, Disenchant cast sent on that item) | that the game carried it out |
| Observed execution | execution records `E2` | confirmed / failed / unknown / reversed from game events | more than the event shows |
| Attempt vs disposition | the explicit record (attempt) and its `exec_status` (disposition, once confirmed) | the attempt: what was sent | that the units were consumed (only `confirmed` says that, and `reversed` undoes it) |
| Inferred disposition | `a` ∈ WAIT, NONE with `ev = inferred`, `em = timeout` (count unchanged) or `timeout_changed` (units came or went meanwhile: a qualified inference) | nobody acted in the window, observation was continuous, and units were still in the bags | that you decided to wait; that the units held are the same units (counts, not units) |
| Unresolved | `a = UNRESOLVED`, `ev = unknown` (`left_bags`, `interrupted`, `expired`, `evicted`), and opportunities still open | no attribution is possible | a sale, a vendor sale or a disenchant; a holding across an unobserved interval |

The app **refuses** any record whose evidence class or method does not match its action (WAIT `explicit`, VENDOR `inferred`, WAIT `interrupted`, UNRESOLVED `timeout`, VENDOR `spell`, …; tested): nothing is upgraded on the way. Execution evidence must fit the action too (§7).

### 3.1 Attribution rules per action

| Action | Recorded when | Execution confirmed only when | Unknown / failed when |
|---|---|---|---|
| POST / OVERRIDE | post from the tab, as PR 6 | as PR 6 (single creation event) | as PR 6 |
| VENDOR | `UseContainerItem` at an open merchant (the ledger's existing hook) on an item of an opportunity, item with a vendor price: the **attempt** | all of: the gold came in exactly the expected amount; **no other pending operation** (vendor sale, mail, anything the ledger expects) expected that amount; the merchant window was **really open** (not its grace period); and the bags then show the units gone (`ledger_exact`). Gold first and bags later, or the other way round, both work | several operations expected the amount: each attempt among them `unknown` (`ledger_ambiguous`: the order they were sent in is no proof); other amount `ledger_inexact`; gold after the merchant closed `merchant_closed`; gold but the units still in the bags after 60 s `bags_unchanged`; no attributable gold in 60 s `timeout`; /reload `reload` |
| Buyback of a confirmed VENDOR | the `BuybackItem` hook records an attempt only (nothing reversed at the hook); each attempt has its own token (`B:<session>:<n>`), never time-based | the buyback's gold, unique and exact, with the merchant open, **and** the units back in the bags; the candidate sales are recomputed **at settlement** (not kept from the click); one confirmed, not reversed, not doubted sale of the same key and count fits: `reversed` (`buyback`). A sale is reversed at most once; one return of units in the bags settles at most the attempts it can explain (evidence consumed once, the other attempts' baselines move) | several sales fit (variants of one item id, identical stacks): each `unknown` (`buyback_ambiguous`); gold not attributable `buyback_unattributed`; gold but no units back `buyback_unconfirmed`; no gold: the buyback failed, nothing reversed, nothing recorded |
| DISENCHANT | `UNIT_SPELLCAST_SENT` of Disenchant within 10 s of **one** item clicked while a spell was targeting (hooks of `UseContainerItem` / `PickupContainerItem`), item of an opportunity: the attempt, with the target's bag, slot and link | `UNIT_SPELLCAST_SUCCEEDED` of that cast **and** the target slot no longer holds that item (`spellcast`). Target identity and cast execution are separate evidence | `FAILED` / `FAILED_QUIET` / `INTERRUPTED` of that cast = failed (a failure after the success is ignored; repeated events change nothing); success with the item still there after 60 s `target_still_there`; no result in 60 s `timeout`. **Not recorded, counted as `unsupported:DISENCHANT`**: no clicked item, a stale one (> 10 s), two different items clicked, a success with no `SENT` seen. Another spell sent clears the clicked item. **`Journal.DE_CONFIRM` is `false` by default (review P0-35b safeguard) until J-15 passes**: every success stays `unknown` (`attribution_off`). With it on, a success also needs the item count of the key to have fallen by one: moving the item to another bag never confirms |
| WAIT / NONE | timeout, observation continuous, units still held | — (no execution) | — |
| UNRESOLVED | units gone / observation interrupted / another character unseen 7 d / evicted | — | — |

What is **never** called a vendor sale or a disenchant: mail, bank, trade, crafting, destroying, bag moves, a sale at a merchant of an item never looked at in the tab, gold that does not match. The Disenchant spell is matched by id 13262, or else by the name of that spell. **J-15 must establish the real Forever event sequence and the target attribution** (whether the click reaches the hooks, whether `UNIT_SPELLCAST_SENT` fires, the order of `SUCCEEDED` and the bag update). Confirmed DISENCHANT ships **off** (`DE_CONFIRM = false`); it is switched on (a one-line change, reviewed) only if J-15 shows reliable target attribution. Until J-12..J-16 pass, VENDOR and DISENCHANT evidence is **operationally unvalidated**: `/pbf journal` says so and the app's coverage lists both in `operationally_unvalidated_actions`.

The ledger's own behaviour is unchanged: `TakePending` picks the same operation as before (it now also returns the list of exact candidates), and the same ledger row is written. Only the journal's judgement of its own attempts changed.

## 4. Identity and deduplication

- The key decides identity. An opportunity keeps its id `<install>:<session>:o<n>` across later sessions: reload and restart are tested. Ids are never made from the UI state.
- **Not new opportunities:** repeated selection, search refresh (also the same answer twice), Broker Buy tab and back, AH close/reopen, /reload, restart. These are tested together; only price or kind changes count as revisions.
- **Distinct opportunities:** another character, another suffix, another market. These are tested. Several stacks of one item are **one** holding with all their units (tested). Distinct holdings are separated by key, not by stack.
- **Existing explicit identifiers are kept:** decision ids, post-log `decision`, `journalAck`, the execution record's `d`.

### 4.1 Test matrix (addon: `addon/tests/test_journal_coverage.py` 34 and, after the reviews, `addon/tests/test_journal_attempts.py` 50; app: `downloader/tests/test_decision_journal_coverage.py` 25 and `downloader/tests/test_decision_journal_integrity.py` 39)

The review's own cases are listed per finding in §17.

| Scenario (user list) | Tests |
|---|---|
| Repeated selection, search refresh, tab switching, AH close/reopen | `test_repeated_selection_refresh_tab_and_ah_reopen_are_one_opportunity` |
| Reload / restart | `test_reload_and_restart_keep_the_opportunity`, PR 6 `test_reload_keeps_the_opportunity_and_starts_a_new_session` |
| Multiple stacks | `test_multiple_stacks_of_an_item_are_one_opportunity_with_all_units`, `test_a_partial_vendor_sale_leaves_a_child` |
| Partial publication | `test_a_partial_post_opens_the_rest_as_a_child`, `test_bags_not_caught_up_after_a_post_are_not_new_units` |
| Inventory quantity changes | `test_units_gone_or_added_while_open_are_counted`, `test_no_recommendation_held_is_none_and_gone_is_unresolved` |
| Multiple characters | `test_two_characters_have_their_own_opportunities`, `test_another_characters_opportunity_ends_unresolved_after_days` |
| Interrupted or failed actions | `test_an_interrupted_disenchant_fails_and_later_events_change_nothing`, `test_other_gold_or_no_gold_is_unknown`, `test_no_result_is_unknown`, PR 6 cancelled/failed post tests |
| WAIT followed by POST | `test_wait_followed_by_post_after_the_window`, `test_a_post_within_the_window_leaves_no_wait`, `test_looked_at_again_keeps_it_open_but_not_beyond_a_day` |
| VENDOR / DE then contradictory or delayed event | `test_a_buyback_reverses_the_sale`, `test_two_sales_that_fit_one_buyback_are_both_unknown`, interrupted then `SUCCEEDED` ignored, `test_a_target_clicked_long_before_is_not_used`, `test_other_spells_or_no_target_record_nothing` |
| No fabricated VENDOR / DE / WAIT | `test_an_item_never_evaluated_is_not_recorded`, `test_records_that_claim_more_than_the_evidence_do_not_read`, `left_bags` never VENDOR, empty bags infer nothing |
| Overflow / gaps / never blocks | `test_a_full_journal_counts_inferred_records_by_action`, `test_a_full_table_of_open_opportunities_evicts_with_a_record`, `test_an_unreadable_open_entry_is_counted_not_dropped_unseen`, `test_a_journal_error_never_stops_the_sale_or_the_ledger`, coverage `opportunity_numbers_not_seen` |
| End to end (addon → saved file → app) | `test_the_lifecycle_written_by_the_addon_imports` (POST, VENDOR, DISENCHANT, WAIT, open; 0 malformed, 0 gaps, units add up) |
| PR 6 regressions | all 30 PR 6 addon tests and 68 app tests still pass; 4 PR 6 tests were updated because their expectations changed: an old opportunity now ends with an inferred record instead of vanishing, and overflow lines name the action (`full:POST`) |

## 5. Quantities

- Every record of version 2 carries `oq0` (units when opened; for a child, the units the parent's action left), `qa` (added while open), `qr` (returned: units of the previous attempt of the key that showed in the bags again), `bl` (gone while open with no action seen) and `oq` (at the record, before the action). Conservation is **`oq0 + qa + qr − bl = oq`**. The coverage report counts the records where it fails (`units_not_adding_up`) and the actions above the units held (`action_units_above_held`).
- After an explicit action on part (or all) of the units, the rest (`oq − aq`) is the next opportunity's `oq0`, and the action's units are explainable (`qp`) until it is confirmed. A **higher** bag count is first those units (`qr`, up to `qp`), then new units (`qa`); a lower count first takes returned units out again. This replaces the 60 s bag-lag guard of the first version: time is no evidence, the attempt's result is. A failed, unknown or reversed attempt keeps its units explainable; a confirmed one ends that (tested: failed partial and full post, failed partial vendor sale, failed disenchant, sale bought back, new loot right after a confirmed post).
- **Confirmation before the bags refresh (review P0-37b).** The game can confirm an action before the bag count changes. A closed link stays explainable until the bags have been **seen** at or below its rest (`gone`, set by `Journal.NoteBags` on each `BAG_UPDATE_DELAYED`); until then the successor's `qp` keeps the attempt's units, so a count still showing them is `qr` (returned/not yet gone), never `qa`, and the later drop takes them out again. Example: 20 held, 5 posted and confirmed while the bags still show 20: successor `q0 15, q 20, qr 5, qa 0`; bags then 15: `q 15, qr 0, qa 0, bl 0`. Units truly looted before any bag reading cannot be told from units not yet gone: they stay `qr` (unresolved attribution), never new inventory. No time rule and no unit-level accounting.
- A PR 6 parent link (`dj.rest`) kept only the id: its rest is **unknown** (`?`), never 1, and the parent link is kept.
- WAIT/NONE: `aq` = the units held. UNRESOLVED: `aq` empty; `left_bags` has `bl` = all units.
- VENDOR: `aq` = the stack sold. `ap` = the vendor price of one unit (the price the game reports). DISENCHANT: `aq` = 1.
- **Counts, not units.** Equal counts do not prove the same units, and a higher count while an attempt is pending can be new loot counted as returned. No unit-level inventory accounting is built (review P0-37: not wanted).

## 6. Persistence and safety (PR 6 guarantees preserved)

| Guarantee | PR 8 |
|---|---|
| Durable ack, exact id ranges | unchanged; disposition records and execution records use the same seq numbers |
| Conflicts kept, id left out of the ack | unchanged |
| Idempotent import, any order | records unchanged. Only **canonical** records (the first content under an id, or the same content again) make or end an opportunity; other content stays in `dj_conflict` and changes no state. Two records that end one opportunity: both kept (`dj_conflict`, kind `closure`), the earlier end shown, state `conflict`. Open entries: only a later `last_seen` replaces the figures; equal `last_seen` with other figures leaves them unknown (`snapshot_conflict = 1`); **a closed opportunity is never reopened by an older file**. Every import order gives the same state (tested over all orders of three files) |
| Buffer capacity 2,000, warning at 75 % | unchanged; inferred and unresolved records count like the rest |
| Overflow evidence | unchanged plus **by action**: `<cause>:<ACTION>` (`full:WAIT`); report `overflow_by_action` |
| Gap detection | unchanged seq gaps, plus **opportunity numbers never seen** (neither a record nor an open entry) |
| Unknown execution | unchanged for posts; vendor and disenchant follow the same rule (no evidence → unknown) |
| Journal off / on | off = no new opportunity, no new VENDOR/DE, and every open opportunity is marked interrupted: it later ends `UNRESOLVED/interrupted` (with `oc = interrupted`), never WAIT/NONE, because what happened while off was not observed. An older addon loaded in between (its load counter moved without this version) interrupts the same way. Waiting records are still imported |
| Never blocks | every journal call in the ledger hook, spell events and sweeps runs under `pcall`. A broken record builder still lets the vendor sale and its ledger row through (tested) |
| Never silent | the open table is capped at 400: the opportunity seen longest ago ends `UNRESOLVED/evicted` **with its record**. Unreadable open entries are counted as overflow `capture:UNRESOLVED`. Closed links (7 days, 400 keys) are links only, never records |
| No complete loss detection claimed | a session lost whole before the game saved it leaves no gap (06 §6.1); opportunity numbers after the last one seen cannot be told |

Vendor and disenchant decisions wait in a table of their own (`dj.pending`), not with the posts (`dj.waiting`). Sharing the table would have let an auction house error be attributed to a vendor sale: `AuctionError` gives "failed" only when exactly one post waits.

## 7. Record format, import and database

- **Record version 2** = the 44 version 1 fields plus `ev`, `em`, `oq0`, `oq`, `qa`, `bl`, `ob`, `ols`, `qr`, `oc` (54). Execution records `E2` use the same layout, plus the result `reversed`. Version 1 records still read: they are explicit posts. A newer layout is read for the known fields. Open entries are `%`-escaped and hold 31 fields: the identity and units, the previous attempt (`qp`, `pd`, `pc`), the interruption flag (`ic`) and the recommendation as shown (`rd`, `rq`, `rm`, `rh`, `rc`, `x`, `ta`, `ts`, `tc`, `tp`, `tl`, `mv`, `dd`; review P1-40). Closed links are `id|at|rest(? = unknown)|units|decision|state`.
- **App** (`decisionjournal.py`): `parse` checks the action against its class and method (`METHODS_OF`), links and non-negative units; `parse_exec` allows a confirmation without an auction only for `ledger_exact` and `spellcast`; `parse_open` reads both open layouts; `_store` returns new / duplicate / conflict and only canonical records reach `_opportunity`; `_opportunity` detects contradictory closures; `_open_opportunities` orders snapshots by `last_seen` and leaves equal-time disagreements unknown; `exec_compatible` refuses evidence of another kind of action (a spellcast or ledger method for a post, a buyback or an auction id for a disenchant, a reversal of anything but a vendor sale) and makes the execution `unknown` (`exec_compatible = 0`); `link_posts` touches posts only (others `not_a_post`); `coverage` adds `opportunity_coverage` (§10). No gold, sale or value is computed.
- **Migration 24** (additive): 11 nullable columns in `dj_decision` (`evidence`, `method`, `opp_units_open`, `opp_units`, `opp_units_added`, `opp_units_gone`, `prev_opportunity_id`, `opp_last_seen`, `opp_units_returned`, `continuity`, `exec_compatible`) and 13 in `dj_opportunity` (`prev_id`, `state`, `close_decision_id`, `close_evidence`, `last_seen`, `rec_kind`, `units_open`, `units`, `units_added`, `units_gone`, `snapshot_at`, `units_returned`, `snapshot_conflict`). Version 1 decisions become `explicit/post`, stored opportunities `closed`/`open`. Row counts are checked. Tested from a v23 database holding journal rows: every old column is unchanged and the step runs once.
- Methodology section 31 (the app's last page) and the addon README describe it.

## 8. Migration 24 on a copy of the real data

Run on a copy of backup `20261213-130333`, the same one used in PR 7A/7B (version 20, before the journal). Script: `docs/audit/evidence/pr8_real_copy_check.py`; result: `docs/audit/evidence/pr8_real_copy_report.json`. The copy was first brought to version 23 by the app's own open with the steps before PR 8. Every row of every table was then hashed, step 24 was run alone, and everything except the new journal columns was compared.

| | Result |
|---|---|
| Run | re-run after the review fixes (new columns), same backup and script |
| Backup version | 20 (history `schema_version`); steps 21–23 by the app's open in 1.6 s |
| Step 24 | ran alone, version 23 → 24, < 0.1 s; a second apply ran nothing |
| Tables compared (every row hashed, SHA-256) | 70; **0 changed** except `meta.schema_version` and the new columns |
| New columns | `dj_decision` 11, `dj_opportunity` 13 (all present, nullable) |
| Journal rows | 0 (the backup predates the journal: 2.8.0 was installed at 18:38 that day) |
| Untouched counts (addon.db) | `my_posts` 430, `my_auction_results` 459, `addon_scans` 117, `my_buys` 2 |
| `quick_check` | ok on history, addon and stats |

**Not done here.** The real saved file with real PR 6 records and open entries is on the user's computer, which was offline. The check that those records and open entries read under the version 2 app, and their real constant count, is listed as case J-19 (§12).

## 9. Buffer and Lua constant budget

Measured with the app's own Lua counter (`luacheck`) on a full version 2 journal (`pr8_real_copy_check.py`, and the unit test `test_a_full_journal_with_open_opportunities_fits_the_lua_budget`):

| | Value |
|---|---|
| Ring | 2,500 strings (2,000 waiting + 500 kept), every action, 54 fields; all parse |
| Overflow lines | 500 (`full:<ACTION>`) |
| Open opportunities | 400 (the cap), every one with the full recommendation (31 fields, ≤ 350 bytes each); all parse |
| Closed links | 400 (the cap), each naming its attempt |
| Journal constants | **4,606** (PR 6 full journal: 3,611): the review's additions are longer strings, not more of them |
| Journal bytes | ≈ 1.22 MB (first PR 8 version ≈ 1.10 MB; PR 6 ≈ 0.91 MB) |
| Real file of 13-12 (PR 6 measure) + full v2 journal | 11,472 + 4,606 = **16,078** |
| Lua limit / headroom | 262,143 / 246,065 |

Each open or closed entry costs two constants (key and value); `pending` and `waiting` are bounded by the 60 s window. The real file's own count with real records is case J-19.

## 10. Measurement semantics (review §10)

Five different things, never to be added up as one:

| Concept | Where | Unit of count |
|---|---|---|
| Inventory holding | the bags, read at each look and at inference (`oq0`, `qa`, `qr`, `bl`, `oq`) | units of one item and suffix of one character, as **counts** |
| Market opportunity | `dj_opportunity` (character, market, item, suffix) | one per key while open |
| Decision attempt | an explicit record (POST, OVERRIDE, VENDOR, DISENCHANT) | one per action sent |
| Confirmed execution | `exec_status = confirmed` from execution records only | one per attempt confirmed |
| Economic outcome | **not here** (PR 9: cost basis, outcomes, INGPAH) | — |

**Not independent observations.** The same inventory can appear in several markets (one character at the faction and the neutral auction house) and in sequential attempts (a failed post then another, a partial post then its child, a WAIT then a POST). These are linked (`op` parent, `ob` previous, `pd` the attempt whose units return) and must be analysed as linked: counting each as a separate opportunity inflates every rate built on them.

**Coverage cohorts.** `opportunity_coverage` reports three cohorts with their own denominators:

1. *Opportunities opened* in the window, by how they ended (`opportunities`, by close kind or open), plus `opportunities_in_conflict` and `snapshot_conflicts`.
2. *Records made* in the window, by action and evidence class (`decisions_by_action`), `records_after_interruption`, `units_not_adding_up`, `action_units_above_held`.
3. *Attempts' executions*: `attempt_closures_by_execution` (the opportunities of cohort 1 ended by an attempt, by its execution status, **clean only**), `clean_attempt_closures_by_action` (the same per action) and `attempt_closures_excluded` (counted apart: `conflicting_closure`, `conflicting_decision`, `conflicting_execution`, `incompatible_execution`), `execution_evidence_incompatible`.

**Conflicts never reach clean counts (review P0-38b).** A contradicted opportunity is counted as `conflict` in cohort 1, never as the ending it shows; the ending shown (the earliest) is a deterministic **display convention**, not an economic conclusion. An opportunity whose ending is contradicted, whose closing decision or one of its execution records has an unresolved conflicting copy, or whose execution evidence does not fit the action is left out of every clean aggregate and counted apart. All the evidence stays in `dj_decision`, `dj_execution` and `dj_conflict`; the canonical-record policy is unchanged. Tested for all three conflict kinds imported in either order: the clean counts are the same.

What coverage measures: that every opportunity looked at in the tab reaches a record, that the record's class matches what was seen, and how far the attempts are confirmed. What it cannot measure: opportunities never looked at in the tab; sessions lost whole before the game saved; whether an inferred WAIT was a choice; anything about value. The PR 6 post coverage (`linked_share` over posts the post log says were journaled) is a fourth, separate denominator and is unchanged.

**Folded overflow loses detail.** When more than 500 overflow lines accumulate, the oldest two are folded into one `*|0|0|<n>|folded` line: its count survives, its action and session do not (`overflow_by_action` then shows them as `unnamed`). No cost basis, outcome or INGPAH is computed (PR 9).

## 11. Hypotheses (not acceptance criteria)

PR 8 only makes these **measurable**. It measures none of them: that is PR 9's work, on real data, with the opposite finding equally valid. For each, look first for the evidence that contradicts it.

| Hypothesis | What PR 8 records for it | Opposite finding would mean | Contradicting evidence / alternative explanations to rule out | Limitations |
|---|---|---|---|---|
| Value lies outside pricing: selection, unnecessary waiting, low rotation, VENDOR/DE, failed or repeated attempts, multiple evaluations | every end with its recommendation (P1-40), WAIT held time `t − ols`, attempts and their execution, revisions `orv`, previous/next links | value is mostly in the price itself | holding for crafting or another character; bag space or time deciding VENDOR/DE; repeated attempts caused by the game (errors), not by the player | value needs PR 9 outcomes; only items looked at in the tab |
| Value is lost by waiting unnecessarily | WAIT records with `rk = POST`, held time, `ob` link to a later POST | holding pays or is neutral | price moves unrelated to the decision; the 6 h window too short or too long for some items | "unnecessary" needs the counterfactual (PR 9); WAIT is held, not chosen |
| Apparently distinct opportunities are alternatives for the same asset | the same units in two markets, sequential attempts (`pd`, `op`, `ob`), returned units `qr` | opportunities are mostly one asset, one decision | a character that really sells in both markets; restocking between attempts | counts, not units: a link says "same key", not "same units" |
| Observation interruptions inflate WAIT/NONE | `UNRESOLVED/interrupted`, `oc`, `records_after_interruption`, `dj.interruptions` | interruptions are rare and do not change the WAIT share | an older addon that never had a journal cannot be detected; offline time is not an interruption (the bags are re-read at inference) | the load-counter check only sees journal-aware versions |
| The player evaluates more opportunities than POST shows | opportunities by close kind and still open, against posts | most looked-at items are posted | auto-selection (sell queue, first item) opens opportunities the player never considered | a look is an evaluation only if the item was really considered |
| VENDOR / DISENCHANT preferable for some classes | VENDOR/DE records with their recommendation and units | AH beats them everywhere | vendor/DE chosen for bag space or time | DE value needs PR 9 prices; DE attribution unproven in Forever (J-15) |
| Recommendation changes ≠ action changes | `orv` and the recommendation at the end vs the action | actions follow every change | only the last recommendation is stored | earlier recommendations are counted, not stored |
| A meaningful share stays unresolved | UNRESOLVED by method, open opportunities, numbers not seen | almost all resolve | bank and mail moves are storage, not lost decisions | `left_bags` mixes storage and disposals |

## 12. In-game validation plan (none executed)

Extended cases from docs/audit/05 and new ones. Each one passes only on the evidence named; a case that cannot be reached is N/A, never a pass. **J-19 stays pending and must not be reported as passed until it runs on the real file. VENDOR and DISENCHANT are not validated until J-12 to J-16 run in Forever.**

| Id | Steps | Pass when (after Import in-game) |
|---|---|---|
| S-01 ext | Commodity ×40, look at it, re-select, refresh, Broker Buy tab and back, close and reopen the AH, /reload, then post 40 | One opportunity (same id), revisions only for price changes, one POST, `oq0 = 40`, `oq = 40` |
| S-01b | As S-01, post 15 of 40, then look again and post the rest | Two records, the second `op` = the first opportunity, `oq0 = 25`, `qa = 0` (bags lagging shows as `qr`, never `qa`) |
| S-10 ext | Item whose floor is above the cheapest (WAIT shown), do nothing, come back to the AH after more than 6 h | One `WAIT`, `ev = inferred`, `em = timeout`, `rk = WAIT`, units held, the recommendation's `rd`/`rh`/`mv` filled; never explicit |
| S-10b | As S-10, then post the item | `WAIT` then `POST`, the POST's `ob` = the WAIT's opportunity |
| S-16 ext | Sell queue with ≥2 items, post the first, the next opens | The second item's opportunity opens with the queue's recommendation and is not posted by itself; if left, it ends WAIT/NONE later |
| J-12 VENDOR | Look at a cheap item, sell the whole stack at a merchant | `VENDOR`, explicit, `aq` = stack, execution `confirmed` `ledger_exact` only after the stack left the bags; ledger row unchanged. Record also whether `PLAYER_MONEY` or the bag update came first |
| J-13 VENDOR partial + buyback | Two stacks: sell one, buy it back | First `VENDOR` `confirmed`, then `reversed` only after the gold went and the stack is back; the next look shows those units as `qr`, not `qa`. Also: try a buyback with full bags (it fails): no reversal |
| J-14 not evaluated | Sell at a merchant an item never looked at in the tab | No journal record; ledger row as before |
| J-15 DISENCHANT sequence | Look at a green weapon in the tab, disenchant it, with `/pbf trace on` | **Establishes the Forever event sequence and target attribution**: whether the clicked item reaches the hooks, whether `UNIT_SPELLCAST_SENT` fires (and its spell id), the order of `SUCCEEDED` and the bag update. With 2.10.0 (`DE_CONFIRM` off) the record must read `DISENCHANT`, explicit, `unknown` `attribution_off`, and the trace must show `SENT` for the clicked item, then `SUCCEEDED`, then the slot emptied and the count down by one. Pass = that sequence seen; only then a reviewed one-line change turns confirmation on, and J-15 is repeated expecting `confirmed` `spellcast`. If `SENT` is missing or the target cannot be tied to the cast, confirmation stays off and it is reported; that is not a pass |
| J-16 interrupted DE | Start Disenchant on the item and move | `DISENCHANT` with `failed` (`spellcast`, `UNIT_SPELLCAST_INTERRUPTED`); the next look shows the item as `qr = 1` |
| J-17 left bags | Look at an item, mail it to an alt, come back > 6 h later | `UNRESOLVED`, `left_bags`, never VENDOR |
| J-18 other character | Look at an item on an alt, play another character 7+ days | `UNRESOLVED`, `expired`, character = the alt |
| J-19 real file | With 2.10.0 installed: import, then `/pbf journal`, `/pbf diag` | Real PR 6 records and open entries import with 0 malformed; PR 6 open entries end `UNRESOLVED/interrupted`; PR 6 rest links show `?`; constants well under 262,143. **Pending** |
| J-20 rollback / interruption | `/pbf journal off`, look at items, sell one at a vendor, `/pbf journal on`, come back > 6 h later | No new opportunity or VENDOR while off; the opportunities open when it went off end `UNRESOLVED/interrupted`, never WAIT; `/pbf journal` shows the interruption |
| J-21 failed post | Post with an auction house error (e.g. not enough gold for the deposit) | POST `failed`; the next look shows the units as `qr`, not new |

## 13. Discoveries and unexpected findings

1. **PR 6 lost opportunities silently.** After 24 h, open opportunities were deleted at load without a record. This is the selection bias PR 8 exists to remove. Every opportunity now ends with a record, an overflow count or an eviction record.
2. **Explicit, inferred and unknown are three classes,** and the review added a fourth distinction inside explicit: an **attempt** is not a **disposition**.
3. **POST confirmations and VENDOR/DE confirmations are different kinds of evidence.** A post has the game's creation event with an auction id; a vendor sale has only gold and bags; a disenchant has only the cast and the bags. None of them is proof alone.
4. **The ledger already saw vendor sales** through the merchant hook; PR 8 reuses it. Its first-exact-match choice (FIFO) is fine for an accounting row but is **no proof of attribution**: the journal now refuses it when another operation expected the same gold.
5. **The merchant grace period is no proof**: gold arriving just after the window closed can be anything.
6. **No disenchant detection existed anywhere** (CraftCost only listens to recipe casts). A successful cast does not identify its item; the first version's fallback (a recent clicked item with no `SENT`) could misattribute and was removed.
7. **The bags lag behind actions**, and a time window cannot tell lag from new loot. The attempt's result can: units of an unconfirmed attempt are returned, after a confirmation they are new.
8. **One shared waiting table would have been wrong**: vendor decisions next to posts could have taken an auction house error as theirs. They wait apart.
9. **"Several stacks" is one holding**, and **the same units can sit in two markets' opportunities** (double-count risk for PR 9, §10).
10. **The PR 6 revision count ignored kind changes.** A change from WAIT to POST at the same price is now a revision.
11. **The first PR 8 version set a PR 6 link's rest to 1**, an invented number; it is now unknown.

## 14. Limitations

- Inference needs a reading of the bags at the AH or a merchant. An opportunity can stay open longer than 6 h until then; its record uses the real last-look time (`ols`).
- `left_bags` cannot tell storage (bank, alt mail) from disposal.
- VENDOR/DE are covered only for items looked at in the tab within 7 days.
- Only the last recommendation is in the record; earlier ones are counted as revisions.
- **Disenchant attribution is unproven in Forever** (J-15). If it fails there, confirmed DISENCHANT is switched off.
- Two vendor sales expecting the same gold both stay `unknown`, even when both really sold: ambiguity is preserved, not resolved.
- A vendor sale of an item with no vendor price is never confirmed (no expected amount).
- Buyback attribution is per session: a buyback after a /reload is not linked. Variants that the addon cannot tell apart (no suffix data) keep a buyback ambiguous.
- Quantities are counts read at each look: equal counts are not the same units; while an attempt is pending, new loot can be counted as returned.
- Interruption detection sees `/pbf journal off` and journal-aware older versions (2.8.0+); an addon version without any journal leaves no trace.
- Open entries grew from 13 to 31 fields (≈ 340 bytes at most, measured); the constant count per entry is unchanged.

## 15. Rollback

`/pbf journal off` (new captures only; open ones end `UNRESOLVED/interrupted`), or reinstall Price Broker 2.9.0: version 2 records already waiting stay in the file and the 2.9.0 addon keeps them; going back to 2.10.0 later interrupts the open opportunities (detected by the load counter). Migration 24 only adds nullable columns; an older app ignores them.

## 16. Acceptance status

| Criterion | Status |
|---|---|
| Correct identity in controlled tests | Met in mock tests; in game pending (S-01 ext) |
| No duplicate opportunities from ordinary UI | Met in mock tests; in game pending |
| Attempts kept apart from confirmed dispositions; attribution of each supported action | Met in mock tests; **VENDOR/DE operationally unvalidated** until J-12..J-16 run in Forever; confirmed DISENCHANT off until J-15 |
| Conflicts excluded from clean economic counts | Met in tests (three kinds, either import order) |
| No fabricated VENDOR/DE/WAIT; quantity conservation | Met in mock tests and enforced by the app parser |
| Canonical opportunity state, any import order | Met in tests (all orders of three files; conflicts, closures, snapshots) |
| No unexplained gaps in controlled scenarios | Met (end-to-end test: 0 gaps, 0 malformed, 0 numbers not seen) |
| No regression of PR 6 POST/OVERRIDE, acks and conflicts | Met (all PR 6 tests pass; expectations changed only where the review asked) |
| No silent loss under overflow | Met in mock tests (overflow by action, eviction with record, unreadable entries and unattributable captures counted) |
| In-game plan S-01, S-10, S-16 extended + every new kind | Written (§12), not executed; J-19 pending |
| PR 6 seven-day operational acceptance | Separate, running until 20-12-2026 18:38 |

**Merging is not operational acceptance.** The merge (authorized by the final review of 14-12-2026 after P0-35b, P0-37b and P0-38b) closes the technical review only; every in-game case of §12 stays pending until executed.

## 17. Independent review of 14-12-2026 (PR 107)

Per finding: verdict, minimal correction and regression tests. Code evidence, reproduction and residual limitations for each are in `/mnt/project-files/phase0/PR107_review_response.md` and the PR comment.

| Finding | Verdict | Correction | Regression tests |
|---|---|---|---|
| P0-35 vendor and buyback attribution | Confirmed | `Ledger.TakePending` also returns every exact candidate (its own choice unchanged); `Journal.LedgerMoney`: several candidates → each attempt `unknown` (`ledger_ambiguous`), merchant not really open → `merchant_closed`, otherwise the gold is noted and `Journal.Resolve` confirms only when the bags show the units gone (`BAG_UPDATE_DELAYED`, sweep); buyback = attempt token, reversed only after unique exact gold **and** units back; ambiguous fits stay `unknown` | `test_journal_attempts.py::VendorAttributionTest` (13): same expected gold, unrelated gold, another operation expecting it, merchant closed, failed sale, gold first/bags later, bags too late, buyback before evidence, failed buyback, successful buyback, units never back, variants of one item id, buyback of another count |
| P0-36 disenchant target identity | Confirmed | target kept with bag/slot/link; two different items clicked → ambiguous; no / stale / ambiguous target or success without `SENT` → `unsupported:DISENCHANT` overflow, no record; success confirms only when the slot no longer holds the item; failure after success ignored; `DE_CONFIRM` switch | `DisenchantTargetTest` (9) + updated coverage tests: stale target, two items, another targeting spell, delayed bag update, target still there, repeated events, failure after success, attribution off, interrupted, missing `SENT` |
| P0-37 attempts, failed execution, quantity continuity | Confirmed | closed links carry the attempt (units, decision, state); `Evidence` updates them (`AttemptResult`); `qp`/`qr` replace the 60 s lag; reversal returns units; PR 6 rest = `?` with the parent kept | `ContinuityTest` (8): failed partial and full post, cancelled then another attempt, failed partial vendor sale, failed disenchant, confirmed sale bought back, new loot right after a confirmed post, confirmation after the child opened; PR 6 migration test updated |
| P0-38 canonical decision / opportunity integrity | Confirmed | `_store` status; only canonical records reach `_opportunity`; contradictory closures → `dj_conflict` kind `closure`, earliest end shown, state `conflict`; equal-time snapshots that disagree → figures unknown, `snapshot_conflict`; `exec_compatible` | `test_decision_journal_integrity.py` (31): same id other opportunity, same id other terminal action, repeated conflicting imports, two closures, all 6 import orders, cancelled then sent, equal-time snapshots, same snapshot twice, either-order snapshots, 6 incompatible evidence cases, 2 compatible, cohorts, returned units and interruptions, methods vs actions, unsupported overflow; PR 6 ack tests unchanged |
| P0-39 observation continuity | Confirmed | `Journal.Interrupt` (journal off, older addon via the load counter) sets `ic`; such opportunities end `UNRESOLVED/interrupted` with `oc`; changes while open → `timeout_changed` | `ObservationTest` (5): off → sell → reacquire → on → timeout, partial changes then additions, unchanged count, older addon, plain reload not an interruption; PR 6 journal-off test updated |
| P1-40 recommendation context for all dispositions | Confirmed | open entries keep the frozen recommendation (`KeepRec`): duration, quantity, mode, settings hash, reasons, arm, data and market provenance, demand; every record that ends the opportunity copies it; unknown stays empty; `ag` from the kept `ts` | `RecommendationContextTest` (4): inferred WAIT and VENDOR keep it after a settings change, PR 6 entry stays empty, entry size; budget test with full entries |
| P0-35b buyback identity and evidence reuse (final review) | Confirmed | token `B:<session>:<n>` per attempt; candidate sales recomputed at settlement (not reversed, not doubted, same key and count); `Journal.Reverse` never reverses a sale twice; attempts grouped per key: one return of units settles only what it explains, consumed evidence moves the other attempts' baselines; several paid attempts or shared fits stay `unknown` (`buyback_ambiguous`); vendor sales sharing one bag change confirm only if the bags show all their units gone. Gold ledger unchanged | `BuybackIdentityTest` (7): two buybacks in one second, one return never settles two, two buybacks fitting the same sales, repeated calls reverse once, stale candidate dropped, two sales with one bag change, two sales whose units both left |
| P0-37b confirmation before bag refresh (final review) | Confirmed | closed link `gone` flag (`Journal.NoteBags` on `BAG_UPDATE_DELAYED`); successor keeps `qp` until the bags were seen at the rest; no time rule | `ContinuityTest` +2: confirmation before the bags refresh is not new inventory; loot before any bag reading stays unresolved (`qr`), not new; the earlier new-loot test now refreshes the bags first |
| P0-38b conflicts out of clean economic evidence (final review) | Confirmed | cohort 1 counts contradicted opportunities as `conflict`; clean aggregates exclude contradicted closures, conflicting decision / execution copies and incompatible evidence, counted apart; display convention noted | `test_decision_journal_integrity.py` +8: three conflict kinds × two import orders, contradicted opportunity not counted as its shown end, incompatible execution excluded |
| Safeguards (final review) | — | `DE_CONFIRM = false` by default; moving the item between bags never confirms; VENDOR/DE marked operationally unvalidated (`/pbf journal`, coverage) | `DisenchantDefaultTest`, `test_moving_the_item_to_another_bag_never_confirms`; end-to-end import test expects DISENCHANT `unknown` |
