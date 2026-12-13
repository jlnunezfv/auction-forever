# 15 — PR 6 Decision Journal MVP: identity, storage, failures, evidence

Scope: the approved design in `06_DECISION_JOURNAL_V2_DESIGN.md` §3, POST and OVERRIDE actions only.

- **Built:** migration 23, the addon journal (Price Broker Forever 2.8.0, `Journal.lua`), and the app importer (`decisionjournal.py`).
- **Not built here:**
  - outcome engine (PR 9; `dj_outcome` is created empty);
  - WAIT / VENDOR / DISENCHANT / NONE decisions (PR 8);
  - any new model or pricing rule.
- **No economic behaviour changes.** The journal only records:
  - it never changes a price, a recommendation, a duration or a quantity;
  - it never blocks or delays a post;
  - every error inside it is caught and counted.

## 1. The 20 MVP fields and where they live

| # | 06 §3 field | Lua key(s) | `dj_decision` column(s) | Source / rule |
|---|---|---|---|---|
| 1 | Opportunity ID | `o`, `op`, `oat`, `orv` | `opportunity_id` (+ `dj_opportunity`) | `<install>:<session>:o<n>`, opened at the first recommendation for (character, market, item, suffix); parent = rest of a partly posted stack |
| 2 | Decision ID | `d` | `decision_id`, `install`, `session`, `seq` | §2 below |
| 3 | Timestamp | `t` | `at` | `time()` at the click on Post |
| 4 | Data availability | `ta`, `ts`, `tc`, `tp`, `tl` | `data_generated_at`, `data_snapshot_at`, `data_computed_at`, `data_published_at`, `data_loaded_at` | §3 below |
| 5 | Market, item, variant | `m`, `i`, `s` | `market`, `item_id`, `suffix` | |
| 6 | Quantity | `aq` | `action_qty` | |
| 7 | Baseline candidate | `b` | `baseline_price` | cheapest other auction − one step, only from the search on screen, when it had answered |
| 8 | Final recommendation | `rk`, `rp`, `rd` | `rec_kind`, `rec_price`, `rec_duration_h` | captured when shown (`UI.journalRec`), never overwritten by your edits |
| 9 | Player action | `a`, `ap`, `aq`, `ad` | `action`, `action_price`, `action_qty`, `action_duration_h` | OVERRIDE when no recommended price, another price or another listing time |
| — | Execution result | `ex`, `ps` | `exec_result`, `post_seq` | posted / error:<text> / cancelled / expired / replaced; the post log number |
| 10 | Shown probability | `p`, `ph` | `shown_chance`, `shown_chance_h` | `Data.ChanceFor` for this exact decision (PR 4 rule), else empty. Price-unconditioned gear rates are never written here |
| 11 | Reason codes | `rc` | `reasons` | ≤ 3 from the closed list (06 §5 + `FLOOR_RAISE`, `FLIP_RESALE`, `APP_QUEUE_PRICE`, `NEVER_BELOW`, added by appending) |
| 12 | Policy / config version | `av`, `ah` | `addon_version`, `settings_hash` | hash of the addon's pricing settings at the recommendation |
| 13 | Experiment arm | `x` | `arms` | `rules:old` / `rules:new` from the Data.lua entry |
| 14 | Execution reference | (via post link) | `post_link`, `post_*`, `auction_id`, `auction_id_method` | from the linked `my_posts` row only (§4) |
| 15 | Outcome reference | app | `dj_outcome` | PR 9 |
| 16 | Units below rec price | `ub` | `units_below` | search on screen only, other sellers |
| 17 | Units at rec price | `ue`, `uo` | `units_same`, `units_own_same` | own units counted apart |
| 18 | Daily demand | `dd` | `daily_demand` | Data.lua `d24`, else empty |
| 19 | Data age | `ag`, `sa` | `data_age_s`, `search_age_s` | `t − ts`; search age |
| 20 | Model / parameter versions | `mv` | `model_versions` | `formatVersion / appVersion / hash(wall, gear, cut, objective) / statistics run settings hash` |

Two rules apply to every field:

- **Unknown values are empty strings in Lua and NULL in SQLite, never 0.** The app parser keeps an empty field as `None`.
- **Nothing in the journal triggers a search or a computation.** The search figures come only from `ns.Search.current` when it has answered for the same item.

## 2. Identity: `<install>:<session>:<seq>`

- **install:** a random 12-hex id created once in the saved file.
- **session:** a new one at every addon load (login or /reload). It is `"%x-%x-%02x"` of:
  - the load time;
  - a persisted load counter (mod 4096);
  - a random byte.
- **seq:** counts that session's decisions from 1.

How each collision case of the review is handled:

| Collision case | Why ids stay distinct |
|---|---|
| Same character name on two realms | The character (`Name-Realm`) is stored, and ids are per session, not per character. Post linking compares the realm |
| Two installations (two account folders, two PCs) | Different random install ids |
| Counter reset (seq back to 1) | seq is per session, and every load starts a new session |
| SavedVariables restored from a backup | The restored file starts a **new** session at load, so old ids are never reissued with new content |
| Two sessions in the same second | Load counter + random byte (tested: 6 loads in the same mocked second give 6 sessions) |
| /reload during an open opportunity | The opportunity is persisted (`dj.open`) and continues across the reload with the same id. The decision gets the new session's id (tested) |
| Auction id | Never part of the identity: it is attached later, through the post link |

If two copies of the same id ever carry different content (for example a hand-copied SV file), the first stored copy is kept. The second is stored whole as a `conflict` gap, never over the first.

## 3. Effective data and policy versions

These timestamps are kept distinct, and none of them is filled retroactively:

| Moment | Field | Source |
|---|---|---|
| Statistics computed (app) | `tc` / `data_computed_at` | `prov.computedAt` = newest `item_kpis.computed_at` of the region when the file was written |
| Statistics published in the app | `tp` / `data_published_at` | `prov.publishedAt` = meta `kpis_v2_computed_at` |
| Price file written | `ta` / `data_generated_at` | `generatedAt` |
| Newest statistics of the market in the file | `ts` / `data_snapshot_at` | `markets[key].dataAt` |
| File loaded by the addon | `tl` / `data_loaded_at` | session start (WoW loads the data addon once per session) |
| Decision | `t` / `at` | click on Post |

- **Settings hash of the statistics run.** `statsjob` now stores `kpis_v2_run` (run id, start, settings hash, app version) in the same transaction that publishes the statistics. The price file sends it as `prov.settingsHash`.
- **Statistics published before PR 6 have no run record.** The field is then left out and the decision gets an empty value: never the current settings.
- **The decision carries only what the addon had loaded.** A later export cannot change a stored decision.

## 4. Import, deduplication, linking

`ownresults.check` imports in this order: posts, then journal, then crafting and gold.

**Journal import (`decisionjournal.import_journal`):**

1. **Parse.** Each ring string is parsed (versioned layout). Rules:
   - a record of a newer layout is read for the known fields;
   - anything that does not read becomes a `malformed` gap with the raw text, and is never dropped silently.
2. **Store.** Everything runs in one addon.db transaction, committed with `PRAGMA synchronous=FULL` (back to NORMAL afterwards):
   - `INSERT` of new ids;
   - a byte-identical record already stored is a duplicate (no change);
   - a different record under a stored id becomes a `conflict` gap;
   - opportunities are upserted (revisions = max seen; closed by the first posted decision);
   - overflow lines become gaps with their cause;
   - for every touched session, missing seq numbers not covered by a known cause become `unknown` gaps;
   - an unknown gap that a later import fills gets `resolved_at` and is never deleted.
3. **Link.** A posted decision is linked to `my_posts` only when **exactly one** post fits and it has no decision yet. A post fits when all of these match:
   - character and realm;
   - post seq (`ps` = `my_posts.seq`, part of the migration-22 ident `s<seq>.<k>`);
   - item, suffix, units and unit price;
   - posted between 5 s before and 30 min after the click.

   Otherwise the decision gets `ambiguous` or `none` and is retried at every later import. A decision that did not post is marked `not_posted`.
4. **Errors never stop the other imports.** A journal error is logged and reported in the status warnings. Posts, crafting and gold are still imported, and no ack is produced for anything not committed.

## 5. Acknowledgement and retention

- **What the ack lists.** `journalAck` in the next Data.lua lists `{install = {session = "1-57,59"}}`. It is computed from **committed** rows of `dj_decision`, covering sessions imported in the last 180 days.
- **When the addon removes a record:**
  - only if its exact (install, session, seq) is listed;
  - and only beyond the newest 500 acknowledged records, or once those are older than 7 days.
- **The addon never decides from the highest seq alone.** A record inside a gap is never removed by a range it is not in.

| Ack situation | Effect |
|---|---|
| Old / delayed ack | Lists fewer records, so fewer are removed. Nothing is lost |
| Repeated ack | Same as before |
| Another install's ack | Does not match the install. Nothing is removed (tested) |
| Ack from a restored (older) DB | Lists fewer. Kept records (500 / 7 days) are re-imported by the next import (tested) |
| Lost ack (no new Data.lua) | Records stay. Worst case: the journal fills and overflows. Posts still work |

## 6. Storage and the constant budget

- **One string per record.** Fields are `|`-separated. `%`, `|`, CR and LF are `%XX`-escaped. The layout is versioned by field 1.
- **Cap and warnings:**
  - cap = 2,000 unacknowledged records;
  - yellow load line at 75 %;
  - red line on the load line and at every AH open when full.
- **When full:**
  - the post goes through as always;
  - no waiting record is removed;
  - the decision is counted in an overflow string `<session>|<from>|<to>|<n>|full`.
- **Other overflow causes:** `serialize` (a record that could not be built) and `capture` (the decision-time capture failed) are counted the same way.
- **Long overflow lists.** Beyond 500 overflow strings, the oldest two are folded into one `*|0|0|<n>|folded` line. The count is kept, the sessions are not.
- **Measured on the real `PriceBrokerForever.lua`** (read-only copy, saved 14:39 on 13-12-2026, `docs/audit/evidence/pr6_real_copy_report.json`):

| | Constants |
|---|---|
| Real file today (postLog 442, buyLog 4, buyTries 15, gold ledger) | 11,427 |
| + full journal: 2,500 records (2,000 waiting + 500 kept), 500 overflow lines, 300 open opportunities | 15,036 (+3,609) |
| Lua limit | 262,143 |
| Headroom | 247,107 |

- **Size and parse check.**
  - Journal bytes at that size: ≈ 0.96 MB, about 380 B per record. This is larger than 06 §4's estimate, because each record carries 39 fields.
  - The app's Lua counter accepts the file (`ok`).
  - The importer read all 2,500 synthetic records and 500 overflow lines.
  - A re-import added 0.
- **Unit test.** `test_a_full_journal_costs_about_one_constant_per_record` checks the cost at about one constant per record.

## 7. Migration 23 on a copy of the real data

Run on the v22 scratch copy made in PR 5 from backup `20261213-130333`, with the real SavedVariables read-only (`docs/audit/evidence/pr6_real_copy_check.py`, report as above):

- **Steps:** `[23]` ran, version 22 → 23, and a second apply ran nothing.
- **Rows:**
  - `my_posts`: 442 → 442, every row identical, `decision_id` NULL everywhere;
  - `my_post_collisions`, `my_auction_results`, `addon_scans` and `my_buys` counts unchanged;
  - the four `dj_*` tables were created empty.
- **Real file import:** the installed addon is 2.7.x, so the file has no journal yet. The importer reported 0 records and no warnings.

## 8. Failure matrix (tests)

| Situation | Behaviour | Test |
|---|---|---|
| /reload | Opportunity kept, new session, ids continue distinct | Lua `test_reload_keeps_the_opportunity…`, `test_two_loads_in_the_same_second…` |
| Crash before SV save | The session's records are lost with the rest of the unsaved file. Detectable only through other evidence (posts in the API or mail without a decision: §9) | Documented (cannot be simulated in the mock) |
| Crash or error during import | One transaction: nothing stored, nothing acked, synchronous restored | `test_a_failed_import_stores_nothing_and_acks_nothing` |
| Partial import / file read again | Idempotent, order-free | `test_import_is_idempotent_and_order_free` |
| Lost or delayed ack | Nothing removed without its exact id | Lua `test_an_ack_of_another_install…`, `test_only_decisions_the_app_stored_are_removed` |
| Backup restore (app DB) | Ack shrinks; kept records re-imported | `test_a_restored_database_acks_less_and_reimports`, Lua `test_stored_decisions_stay_a_while` |
| Journal full | Overflow counted with seq range; post sent; nothing removed | Lua `test_full_journal_counts_overflow_and_never_blocks`, `test_warning_at_three_quarters`; app `test_overflow_covers_a_gap…` |
| Serialization failure | Overflow `serialize`; post sent | Lua `test_a_record_that_cannot_be_built_is_counted` |
| Capture failure | Overflow `capture`; post sent | Lua `test_a_capture_error_never_stops_the_post` |
| Failed post (game error) | Recorded `error:<text>`, the post fails exactly as before | Lua `test_a_failed_post_is_recorded…` |
| Malformed records / overflow lines | Kept as `malformed` gaps with the raw text; the rest imported | `test_malformed_lines_are_kept_as_gaps…`, `test_malformed_records_are_refused` |
| Conflicting copies of one id | First kept, second stored as evidence | `test_a_different_record_under_a_stored_id_never_replaces_it` |
| Simultaneous posts (same second, same item) | Distinct seq and post numbers; one link each | Lua `test_quick_posts_have_their_own_numbers`; app `test_never_a_link_when_several_posts_fit` |
| Dialog cancelled / expired / replaced | Recorded, `not_posted`, not linked | Lua `test_a_post_waiting_for_the_dialog`; app `test_decisions_that_did_not_post_are_not_linked` |
| Blizzard AH tabs | Not decisions (no record) | Lua `test_posts_of_the_blizzard_tabs_are_not_decisions` |
| Addon → app → addon | Real addon records imported, linked 2/2, ack read back by `Journal.IsAcked` | `test_records_written_by_the_addon_import_link_and_are_acknowledged` |

## 9. Losses: detectable and undetectable

**Detectable (always reported):**

- overflow (`full`, `serialize`, `capture`, `folded`), with seq ranges;
- unreadable records (`malformed`);
- conflicting copies (`conflict`);
- missing numbers inside a session (`unknown`);
- posts without a decision. This is the indirect measure, `decisionjournal.coverage`: linked posts over posts made since the journal began for that character, with the list of unmatched posts.

**Undetectable from the journal itself:**

- **A whole session lost before the game saved it** (client crash, power cut). Its posts may still reach the app through the post log of a later save, the mail or the API. If so, they appear as unmatched posts.
- **Decisions after the last saved number of a session.** No later number reveals them.
- **Folded overflow lines.** The count is kept, the session is not.
- **Records removed in game after an ack, if the app database is then restored to a state older than 7 days / 500 records.** The restored DB shows them as `unknown` gaps when later numbers of the same session exist.

**No report may claim complete coverage.**

## 10. Acceptance status

**Technical criteria:**

| Criterion | Status |
|---|---|
| Migration 23 additive, no historical loss | Met: tests + real copy (§7) |
| Import idempotent | Met: tests |
| Stable identities | Met: tests (§2) |
| No unexplained gaps in controlled tests | Met: the end-to-end test shows 0 unknown gaps, 0 malformed |
| Nothing deleted before a durable ack | Met: the ack is computed from committed rows after a `synchronous=FULL` commit; the addon removes only exact ids |
| No economic behaviour change | Met: the full Lua and Python suites pass unchanged apart from the version strings |
| Constant budget verified | Met: §6 |

**Operational criteria (NOT passed, not started).** They need 2.8.0 installed and 7 days of play:

- **≥ 95 % of eligible posts linked.**
  - Eligible = posts made from the Price Broker tab since the journal began for that character.
  - Report the denominator, the unmatched posts, the overflows and the unexplained gaps.
- **Zero unexplained gaps** in the period.
- **SavedVariables within budget** (Diag `/pbf diag` + app luacheck).

## 11. In-game test plan (pending, none executed)

| Id | Steps | Pass when |
|---|---|---|
| J-01 | Install 2.8.0, /reload, `/pbf journal` | Load line shows no journal warning. Session id shown, 0 waiting |
| J-02 | Post one stack at the recommendation | `/pbf journal` 1 waiting. After /reload + Import in-game: 1 decision `POST`, linked `unique` |
| J-03 | Change the price, post | Decision `OVERRIDE`, `rec_price` = the price shown before your edit |
| J-04 | Post the same item twice in a few seconds | Two decisions, two posts, both linked uniquely, distinct seq |
| J-05 | Open the confirmation dialog, cancel | Decision `cancelled`, `not_posted`, no post |
| J-06 | Post from a Blizzard AH tab | No decision |
| J-07 | /reload mid-evaluation (item selected, not posted), then post | Same opportunity id, new session id |
| J-08 | After import, app exports, /reload | Acknowledged records leave the waiting count. Kept count ≤ 500 |
| J-09 | Two characters (same account) post | Both journals in one ring, linked to their own posts |
| J-10 | `/pbf diag` with the journal filled by 1–2 days of play | SavedVariables constants well under 262,143 (app log on import) |

## 12. Limitations and deviations from 06

- **`dj_gap` primary key.** It is `(region, install, session, seq_from, cause)`, with `install` / `session` instead of `character` / `session_start`. Sessions are not per character, and two causes can share a start.
- **Opportunity identity.**
  - PR 6 persists open opportunities for 24 h (06 says 6 h after AH close, which is PR 8's life cycle).
  - WAIT / NONE closings are not recorded yet.
- **No `journal off` setting.** The roadmap's rollback switch was not added, because the review asked to keep the safety mechanism on. Rollback = reinstall Price Broker 2.7.x. The tables are ignored by older apps.
- **The execution reference comes only from the post link.** The auction id and its method are those of the linked `my_posts` row (`id_match`), filled later if the post gets its id later.
- **Linking needs the post log entry.** Posts dropped from a full post log (> 500 between /reloads) cannot be linked.
- **Journal size.** ≈ 380 B per record (about 0.96 MB at full size). This is larger than the 06 estimate, but the constant cost is about one per record.
- **Session start.** The session starts at the addon load, so `tl` (file loaded) is the session start. If a future build reloads Data.lua without a /reload, this field must change.
