# 18 — PR 8: Decision Journal, full decision coverage

Phase 0, roadmap PR 8 (docs/audit/10), design docs/audit/06. Price Broker Forever **2.10.0**, journal record **version 2**, database **version 24**.

**Status:** code, tests and documents done. **Not merged**: it waits for an independent review and explicit approval. **None of the in-game cases below has been run.** The PR 6 seven-day operational acceptance (until 20-12-2026 18:38) is separate and is not affected by this PR.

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
| Inferred disposition | `a` ∈ WAIT, NONE with `ev = inferred`, `em = timeout` | nobody acted in the window and the units were still in the bags | that you decided to wait |
| Unresolved | `a = UNRESOLVED`, `ev = unknown` (`left_bags`, `expired`, `evicted`), and opportunities still open | no attribution is possible | a sale, a vendor sale or a disenchant |

The app **refuses** any record whose evidence class does not match its action (WAIT `explicit`, VENDOR `inferred`, …; tested): nothing is upgraded on the way.

### 3.1 Attribution rules per action

| Action | Recorded when | Execution confirmed only when | Unknown / failed when |
|---|---|---|---|
| POST / OVERRIDE | post from the tab, as PR 6 | as PR 6 (single creation event) | as PR 6 |
| VENDOR | `UseContainerItem` at an open merchant (the ledger's existing hook) on an item of an opportunity, item with a vendor price | `PLAYER_MONEY` delta = exactly the expected amount (`ledger_exact`) | other amount (`ledger_inexact`), no gold within 60 s (`timeout`), /reload (`reload`). **Reversed** when the same item and units are bought back; several fitting sales: each `unknown` (`buyback_ambiguous`) |
| DISENCHANT | `UNIT_SPELLCAST_SENT` of Disenchant within 10 s of an item clicked while a spell was targeting (hooks of `UseContainerItem` / `PickupContainerItem`), item of an opportunity | `UNIT_SPELLCAST_SUCCEEDED` of that cast | `FAILED` / `FAILED_QUIET` / `INTERRUPTED` of that cast = failed; no result in 60 s = unknown. Another spell sent clears the clicked item |
| WAIT / NONE | timeout, units still held | — (no execution) | — |
| UNRESOLVED | units gone / another character unseen 7 d / evicted | — | — |

What is **never** called a vendor sale or a disenchant: mail, bank, trade, crafting, destroying, bag moves, a sale at a merchant of an item never looked at in the tab, gold that does not match. The Disenchant spell is matched by id 13262, or else by the name of that spell. Whether the clicked item reaches the hook in Forever, and whether `UNIT_SPELLCAST_SENT` fires there, is checked by in-game case J-15. If `SENT` is missing, a `SUCCEEDED` with a recent clicked item still records the decision and confirms it (tested).

## 4. Identity and deduplication

- The key decides identity. An opportunity keeps its id `<install>:<session>:o<n>` across later sessions: reload and restart are tested. Ids are never made from the UI state.
- **Not new opportunities:** repeated selection, search refresh (also the same answer twice), Broker Buy tab and back, AH close/reopen, /reload, restart. These are tested together; only price or kind changes count as revisions.
- **Distinct opportunities:** another character, another suffix, another market. These are tested. Several stacks of one item are **one** holding with all their units (tested). Distinct holdings are separated by key, not by stack.
- **Existing explicit identifiers are kept:** decision ids, post-log `decision`, `journalAck`, the execution record's `d`.

### 4.1 Test matrix (addon: `addon/tests/test_journal_coverage.py`, 34 tests; app: `downloader/tests/test_decision_journal_coverage.py`, 24 tests)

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

- Every record of version 2 carries `oq0` (units when opened; for a child, the units the parent's action left), `qa` (added while open), `bl` (gone while open with no action seen) and `oq` (at the record, before the action). Conservation is `oq0 + qa − bl = oq`. The coverage report counts the records where it fails (`units_not_adding_up`) and the actions above the units held (`action_units_above_held`).
- After an explicit action on part of the units, the rest (`oq − aq`) is the child's `oq0`. For 60 s after the action, a **higher** bag count is taken as the bags not having caught up with the action, not as new units. This guards against a false "added 5" right after posting 5 (tested).
- WAIT/NONE: `aq` = the units held. UNRESOLVED `left_bags`: `aq` empty and `bl` = all units.
- VENDOR: `aq` = the stack sold. `ap` = the vendor price of one unit (from the ledger, the price the game reports). DISENCHANT: `aq` = 1.

## 6. Persistence and safety (PR 6 guarantees preserved)

| Guarantee | PR 8 |
|---|---|
| Durable ack, exact id ranges | unchanged; disposition records and execution records use the same seq numbers |
| Conflicts kept, id left out of the ack | unchanged |
| Idempotent import, any order | records unchanged; open entries: insert once, the newest `last_seen` wins, **a closed opportunity is never reopened by an older file** (tested) |
| Buffer capacity 2,000, warning at 75 % | unchanged; inferred and unresolved records count like the rest |
| Overflow evidence | unchanged plus **by action**: `<cause>:<ACTION>` (`full:WAIT`); report `overflow_by_action` |
| Gap detection | unchanged seq gaps, plus **opportunity numbers never seen** (neither a record nor an open entry) |
| Unknown execution | unchanged for posts; vendor and disenchant follow the same rule (no evidence → unknown) |
| Journal off / on | off = no new opportunity, no new VENDOR/DE. Existing open opportunities still end with their records, which is evidence about captures made while it was on. Waiting records are still imported |
| Never blocks | every journal call in the ledger hook, spell events and sweeps runs under `pcall`. A broken record builder still lets the vendor sale and its ledger row through (tested) |
| Never silent | the open table is capped at 400: the opportunity seen longest ago ends `UNRESOLVED/evicted` **with its record**. Unreadable open entries are counted as overflow `capture:UNRESOLVED`. Closed links (7 days, 400 keys) are links only, never records |
| No complete loss detection claimed | a session lost whole before the game saved it leaves no gap (06 §6.1); opportunity numbers after the last one seen cannot be told |

Vendor and disenchant decisions wait in a table of their own (`dj.pending`), not with the posts (`dj.waiting`). Sharing the table would have let an auction house error be attributed to a vendor sale: `AuctionError` gives "failed" only when exactly one post waits.

## 7. Record format, import and database

- **Record version 2** = the 44 version 1 fields plus `ev`, `em`, `oq0`, `oq`, `qa`, `bl`, `ob`, `ols` (52). Execution records `E2` use the same layout, plus the result `reversed`. Version 1 records still read: they are explicit posts. A newer layout is read for the known fields.
- **App** (`decisionjournal.py`): `parse` checks the action against its class, method, links and non-negative units; `parse_exec` allows a confirmation without an auction only for `ledger_exact` and `spellcast`; `parse_open` reads both open layouts; the import stores open opportunities (`state='open'`); `exec_status` gives `reversed` for confirmed + reversed; `link_posts` touches posts only (others `not_a_post`); `coverage` adds `opportunity_coverage`. No gold, sale or value is computed.
- **Migration 24** (additive): 8 nullable columns in `dj_decision` (`evidence`, `method`, `opp_units_open`, `opp_units`, `opp_units_added`, `opp_units_gone`, `prev_opportunity_id`, `opp_last_seen`) and 11 in `dj_opportunity` (`prev_id`, `state`, `close_decision_id`, `close_evidence`, `last_seen`, `rec_kind`, `units_open`, `units`, `units_added`, `units_gone`, `snapshot_at`). Version 1 decisions become `explicit/post`, stored opportunities `closed`/`open`. Row counts are checked. Tested from a v23 database holding journal rows: every old column is unchanged and the step runs once.
- Methodology section 31 (the app's last page) and the addon README describe it.

## 8. Migration 24 on a copy of the real data

Run on a copy of backup `20261213-130333`, the same one used in PR 7A/7B (version 20, before the journal). Script: `docs/audit/evidence/pr8_real_copy_check.py`; result: `docs/audit/evidence/pr8_real_copy_report.json`. The copy was first brought to version 23 by the app's own open with the steps before PR 8. Every row of every table was then hashed, step 24 was run alone, and everything except the new journal columns was compared.

| | Result |
|---|---|
| Backup version | 20 (history `schema_version`); steps 21–23 by the app's open in 0.6 s |
| Step 24 | ran alone, version 23 → 24, < 0.1 s; a second apply ran nothing |
| Tables compared (every row hashed, SHA-256) | 70; **0 changed** except `meta.schema_version` and the new columns |
| New columns | `dj_decision` 8, `dj_opportunity` 11 (all present, nullable) |
| Journal rows | 0 (the backup predates the journal: 2.8.0 was installed at 18:38 that day) |
| Untouched counts (addon.db) | `my_posts` 430, `my_auction_results` 459, `addon_scans` 117, `my_buys` 2 |
| `quick_check` | ok on history, addon and stats |

**Not done here.** The real saved file with real PR 6 records and open entries is on the user's computer, which was offline. The check that those records and open entries read under the version 2 app, and their real constant count, is listed as case J-19 (§11).

## 9. Buffer and Lua constant budget

Measured with the app's own Lua counter (`luacheck`) on a full version 2 journal (`pr8_real_copy_check.py`, and the unit test `test_a_full_journal_with_open_opportunities_fits_the_lua_budget`):

| | Value |
|---|---|
| Ring | 2,500 strings (2,000 waiting + 500 kept), every action, 52 fields |
| Overflow lines | 500 (`full:<ACTION>`) |
| Open opportunities | 400 (the cap) |
| Closed links | 400 (the cap) |
| Journal constants | **4,606** (PR 6 full journal: 3,611) |
| Journal bytes | ≈ 1.10 MB (PR 6: ≈ 0.91 MB) |
| Real file of 13-12 (PR 6 measure) + full v2 journal | 11,472 + 4,606 = **16,078** |
| Lua limit / headroom | 262,143 / 246,065 |

Each open or closed entry costs two constants (key and value); `pending` and `waiting` are bounded by the 60 s window. The real file's own count with real records is case J-19.

## 10. Hypotheses (not acceptance criteria)

PR 8 only makes these **measurable**. It measures none of them: that is PR 9's work, on real data, with the opposite finding equally valid.

| Hypothesis | What PR 8 records for it | Opposite finding would mean | Alternative explanations to rule out | Definitions to challenge |
|---|---|---|---|---|
| Value is lost by waiting unnecessarily | WAIT records with `rk = POST` (held against a sell recommendation), the held time `t − ols`, the previous/next links (`ob`) to a later POST | holding pays (later prices higher) or is neutral | price moves unrelated to the decision; holding for crafting or another character; the 6 h window is too short or too long for some items | "unnecessary" needs the counterfactual (PR 9); WAIT is held, not chosen |
| The player evaluates more opportunities than POST shows | opportunities by close kind and the opportunities still open, against posts | most looked-at items are posted | auto-selection (sell queue, first item) opens opportunities the player never considered | a look is an evaluation only if the item was really considered; the sell-queue auto-open may inflate it |
| VENDOR / DISENCHANT preferable for some classes | VENDOR/DE records with their recommendation and units; class via item id | AH beats them everywhere | the vendor/DE choice may come from bag space or time, not price | only items looked at in the tab are covered; DE value needs PR 9 prices |
| Repeated evaluations should not count independently | revisions (`orv`) and last look (`ols`) inside one opportunity | one look per opportunity is the norm | one opportunity that spans several real decisions (looked at, left, came back within 6 h) | the 6 h / 24 h windows define "one evaluation" |
| Recommendation changes ≠ action changes | `orv` and the recommendation at the end vs the action | actions follow every change | the recommendation shown at the end is the only one recorded in the record; earlier ones count only as revisions | earlier recommendations are not stored, only counted |
| A meaningful share stays unresolved | UNRESOLVED by method, open opportunities, numbers not seen | almost all resolve | bank and mail moves are normal storage, not lost decisions | `left_bags` mixes storage and real disposals |

## 11. In-game validation plan (none executed)

Extended cases from docs/audit/05 and new ones. Each one passes only on the evidence named; a case that cannot be reached is N/A, never a pass.

| Id | Steps | Pass when (after Import in-game) |
|---|---|---|
| S-01 ext | Commodity ×40, look at it, re-select, refresh, Broker Buy tab and back, close and reopen the AH, /reload, then post 40 | One opportunity (same id), revisions only for price changes, one POST, `oq0 = 40`, `oq = 40` |
| S-01b | As S-01, post 15 of 40, then look again and post the rest | Two records, the second `op` = the first opportunity, `oq0 = 25`, no `qa`/`bl` |
| S-10 ext | Item whose floor is above the cheapest (WAIT shown), do nothing, come back to the AH after more than 6 h | One `WAIT`, `ev = inferred`, `em = timeout`, `rk = WAIT`, units held; never explicit |
| S-10b | As S-10, then post the item | `WAIT` then `POST`, the POST's `ob` = the WAIT's opportunity |
| S-16 ext | Sell queue with ≥2 items, post the first, the next opens | The second item's opportunity opens with the queue's recommendation and is not posted by itself; if left, it ends WAIT/NONE later |
| J-12 VENDOR | Look at a cheap item, sell the whole stack at a merchant | `VENDOR`, explicit, `aq` = stack, execution `confirmed` `ledger_exact`; ledger row unchanged |
| J-13 VENDOR partial + buyback | Two stacks: sell one, buy it back | First `VENDOR` then `reversed`; the rest opens as a child |
| J-14 not evaluated | Sell at a merchant an item never looked at in the tab | No journal record; ledger row as before |
| J-15 DISENCHANT | Look at a green weapon in the tab, disenchant it | `DISENCHANT`, explicit, execution `confirmed` `spellcast`. If nothing is recorded, check `/pbf journal` and report whether Forever fires `UNIT_SPELLCAST_SENT`, and the Disenchant spell id |
| J-16 interrupted DE | Start Disenchant on the item and move | `DISENCHANT` with `failed` (`spellcast`, `UNIT_SPELLCAST_INTERRUPTED`) |
| J-17 left bags | Look at an item, mail it to an alt, come back > 6 h later | `UNRESOLVED`, `left_bags`, never VENDOR |
| J-18 other character | Look at an item on an alt, play another character 7+ days | `UNRESOLVED`, `expired`, character = the alt |
| J-19 real file | With 2.10.0 installed: import, then `/pbf journal`, `/pbf diag` | Real PR 6 records and open entries import with 0 malformed; constants well under 262,143 |
| J-20 rollback | `/pbf journal off`, look at items, sell one at a vendor, `/pbf journal on` | No new opportunity or VENDOR while off; open ones still end later |

## 12. Discoveries and unexpected findings

1. **PR 6 lost opportunities silently.** After 24 h, open opportunities were deleted at load without a record. This is the selection bias PR 8 exists to remove. It is fixed: every opportunity now ends with a record, an overflow count or an eviction record.
2. **The ledger already saw vendor sales**: rows with the item and count, through the merchant hook. They were never tied to an opportunity. PR 8 reuses that hook. It does not add a second detector, which could disagree with it.
3. **No disenchant detection existed anywhere** (CraftCost only listens to recipe casts). This is the least certain part of PR 8 and needs J-15 in game.
4. **One shared waiting table would have been wrong.** Vendor decisions waiting next to posts could have taken an auction house error as theirs. They now wait apart.
5. **The bags lag behind actions.** Right after a post, the bags still show the posted units. Without the 60 s guard, every partial post would have recorded false "added" units.
6. **"Several stacks" is one holding.** Bags:Scan already groups by item and suffix, so the opportunity is the holding, not the stack. Selling one stack at a vendor is a partial action with a child.
7. **The same units can sit in two markets' opportunities.** One character at the faction and the neutral auction house can have both open for the same units. This is kept as two opportunities, because they are two markets, and reported here as a double-count risk for PR 9.
8. **The PR 6 revision count ignored kind changes.** A change from WAIT to POST at the same price was not a revision. It now is.

## 13. Limitations

- Inference needs a reading of the bags at the AH or a merchant. An opportunity can stay open longer than 6 h until then. Its record uses the real last-look time (`ols`), so the delay is visible.
- `left_bags` cannot tell storage (bank, alt mail) from disposal. The bank's last reading is not consulted.
- VENDOR/DE are covered only for items looked at in the tab within 7 days. Other disposals stay in the gold ledger only.
- Only the last recommendation is in the record. Earlier ones are counted as revisions, not stored.
- Disenchant detection depends on client events not yet seen in Forever (J-15).
- A vendor sale of an item with no vendor price is never confirmed (no expected amount).
- Buyback attribution is per session: a buyback after a /reload is not linked.
- Quantities rely on the bag reading at each look. A change between two looks is attributed only as "added" or "gone".

## 14. Rollback

`/pbf journal off` (new captures only), or reinstall Price Broker 2.9.0: version 2 records already waiting stay in the file and the 2.9.0 addon keeps them. Migration 24 only adds nullable columns; an older app ignores them.

## 15. Acceptance status

| Criterion | Status |
|---|---|
| Correct identity in controlled tests | Met in mock tests; in game pending (S-01 ext) |
| No duplicate opportunities from ordinary UI | Met in mock tests; in game pending |
| Correct attribution of each supported action, observed vs inferred explicit | Met in mock tests; VENDOR/DE in game pending (J-12..J-16) |
| No fabricated VENDOR/DE/WAIT; quantity conservation | Met in mock tests and enforced by the app parser |
| No unexplained gaps in controlled scenarios | Met (end-to-end test: 0 gaps, 0 malformed, 0 numbers not seen) |
| No regression of PR 6 POST/OVERRIDE | Met (all PR 6 tests pass; 4 updated for the intended changes) |
| No silent loss under overflow | Met in mock tests (overflow by action, eviction with record, unreadable entries counted) |
| In-game plan S-01, S-10, S-16 extended + every new kind | Written (§11), not executed |
| PR 6 seven-day operational acceptance | Separate, running until 20-12-2026 18:38 |
