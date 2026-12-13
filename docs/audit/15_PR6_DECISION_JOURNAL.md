# 15 — PR 6 Decision Journal MVP: identity, storage, failures, evidence

Scope: the approved design in `06_DECISION_JOURNAL_V2_DESIGN.md` §3, POST and OVERRIDE actions only.

- **Built:** migration 23, the addon journal (Price Broker Forever 2.8.0, `Journal.lua`), and the app importer (`decisionjournal.py`).
- **Revised after the independent review of 13-12-2026** (findings P0-17, P0-18, P0-19, P1-20, P1-21, P1-22, and the non-blocking rollback note), then after the final review (P0-17b, P0-18b, ack residual risk). §13 answers each finding. The sections below describe the code as it is now.
- **Not built here:**
  - outcome engine (PR 9; `dj_outcome` is created empty);
  - WAIT / VENDOR / DISENCHANT / NONE decisions (PR 8);
  - any new model, pricing rule, dependency or execution engine.
- **No economic behaviour changes.** The journal only records:
  - it never changes a price, a recommendation, a duration or a quantity;
  - it never blocks or delays a post;
  - every error inside it is caught and counted.

## 1. The 20 MVP fields and where they live

| # | 06 §3 field | Lua key(s) | `dj_decision` column(s) | Source / rule |
|---|---|---|---|---|
| 1 | Opportunity ID | `o`, `op`, `oat`, `orv` | `opportunity_id` (+ `dj_opportunity`) | `<install>:<session>:o<n>`, opened at the first recommendation for (character, market, item, suffix); parent = rest of a partly posted stack |
| 2 | Decision ID | `d` | `decision_id`, `install`, `session`, `seq` | §2. Made **before** the post is sent and written into the post log entry |
| 3 | Timestamp | `t` | `at` | `time()` at the click on Post |
| 4 | Data availability | `ta`, `ts`, `tc`, `tp`, `tl` | `data_generated_at`, `data_snapshot_at`, `data_computed_at`, `data_published_at`, `data_loaded_at` | §3 |
| 5 | Market, item, variant | `m`, `i`, `s` | `market`, `item_id`, `suffix` | |
| 6 | Quantity | `rq`, `aq` | `rec_qty`, `action_qty` | `rq` only when the recommendation really has a quantity (sell queue entry); otherwise empty, never invented |
| 7 | Baseline candidate | `b` | `baseline_price` | cheapest other auction − one step, only from the search on screen, when it had answered |
| 8 | Final recommendation | `rt`, `rk`, `rp`, `rd`, `rm`, `rh` | `rec_at`, `rec_kind`, `rec_price`, `rec_duration_h`, `rec_mode`, `rec_settings_hash` | one immutable observation made when the recommendation is produced (§4) |
| 9 | Player action | `a`, `ap`, `aq`, `ad`, `am`, `ah` | `action`, `action_price`, `action_qty`, `action_duration_h`, `action_mode`, `settings_hash` | taken at the click. OVERRIDE rule in §4 |
| — | Dispatch | `ex`, `ps` | `dispatch`, `post_seq` | `sent` / `error:<text>` / `cancelled` / `expired` / `replaced`; the post log number |
| — | Execution evidence | E records | `dj_execution`, `exec_status`, `exec_auction_id` | §5 |
| 10 | Shown probability | `p`, `ph` | `shown_chance`, `shown_chance_h` | `Data.ChanceFor` for this exact decision (PR 4 rule), else empty. Price-unconditioned gear rates are never written here |
| 11 | Reason codes | `rc` | `reasons` | from the closed list (06 §5 + `FLOOR_RAISE`, `FLIP_RESALE`, `APP_QUEUE_PRICE`, `NEVER_BELOW`, `USER_DURATION`, `USER_QUANTITY`, `SETTINGS_CHANGED`, added by appending) |
| 12 | Policy / config version | `av`, `rh`, `ah`, `mv` | `addon_version`, `rec_settings_hash`, `settings_hash`, `model_versions` | §3 |
| 13 | Experiment arm | `x` | `arms` | `rules:old` / `rules:new` from the Data.lua entry |
| 14 | Execution reference | `ps` + post log `decision` | `link_method`, `post_character`, `post_posted_at`, `post_ident` | §6 |
| 15 | Outcome reference | app | `dj_outcome` | PR 9 |
| 16 | Units below rec price | `ub` | `units_below` | search on screen only, other sellers |
| 17 | Units at rec price | `ue`, `uo` | `units_same`, `units_own_same` | own units counted apart |
| 18 | Daily demand | `dd` | `daily_demand` | Data.lua `d24`, else empty |
| 19 | Data age | `ag`, `sa` | `data_age_s`, `search_age_s` | `t − ts`; search age |
| 20 | Model / parameter versions | `mv` | `model_versions` | `formatVersion / appVersion / hash(wall, gear, cut, objective) / market run settings hash / market run id` |

Two rules apply to every field:

- **Unknown values are empty strings in Lua and NULL in SQLite, never 0.** The app parser keeps an empty field as `None`.
- **Nothing in the journal triggers a search or a computation.** The search figures come only from `ns.Search.current` when it has answered for the same item.

## 2. Identity: `<install>:<session>:<seq>`

- **install:** a random 12-hex id created once in the saved file.
- **session:** a new one at every addon load (login or /reload). It is `"%x-%x-%02x"` of:
  - the load time;
  - a persisted load counter (mod 4096);
  - a random byte.
- **seq:** counts that session's records from 1. Decisions and execution records share it, so the gap logic covers both.

How each collision case is handled:

| Collision case | Why ids stay distinct |
|---|---|
| Same character name on two realms | The character (`Name-Realm`) is stored, and ids are per session, not per character |
| Two installations (two account folders, two PCs) | Different random install ids |
| Counter reset (seq back to 1) | seq is per session, and every load starts a new session |
| SavedVariables restored from a backup | The restored file starts a **new** session at load, so old ids are never reissued. Its post numbers (`postSeq`) may repeat: the link does not depend on them (§6) |
| Two sessions in the same second | Load counter + random byte (tested: 6 loads in the same mocked second give 6 sessions) |
| /reload during an open opportunity | The opportunity is persisted (`dj.open`) and continues with the same id. The decision gets the new session's id |
| Auction id | Never part of the identity: it is evidence, attached later (§5) |

If two copies of one id ever carry different content, every distinct content is kept (§7).

## 3. Effective data and policy versions

These timestamps are kept distinct, and none of them is filled retroactively:

| Moment | Field | Source |
|---|---|---|
| Statistics of this market computed | `tc` / `data_computed_at` | `markets[key].computedAt`: the market's own run (`kpi_market_runs`) |
| Those statistics published in the app | `tp` / `data_published_at` | `markets[key].publishedAt`: the same run |
| Price file written | `ta` / `data_generated_at` | `generatedAt` |
| Newest statistics of the market in the file | `ts` / `data_snapshot_at` | `markets[key].dataAt` |
| File loaded by the addon | `tl` / `data_loaded_at` | session start (WoW loads the data addon once per session) |
| Recommendation produced | `rt` / `rec_at` | `UI:ApplySuggestion` |
| Decision | `t` / `at` | click on Post |

**Per-market provenance (review P1-22).**

- Every statistics publish now records, in the same transaction, which markets that run computed: `kpi_market_runs (region, scope, run_id, computed_at, published_at)` via `kpisnapshot.record_publication`. A market the run did not compute keeps its older run.
- The run's row in `kpi_snapshot_runs` (PR 5) keeps its start, app version, settings hash and **full settings**.
- The price file gives each market `runId`, `computedAt`, `publishedAt` and `settingsHash`, found by the market's own `dataAt` (`decisionjournal.market_provenance`). The global `kpis_v2_run` meta of the first PR 6 build is gone.
- **Unknown stays unknown.** A market published before this record existed, or whose run has been pruned, gets none of these fields: never the newest run of another market or region.
- `prov` now only carries the app version writing the file.

**Retention.** `kpi_market_runs` keeps 30 days (`MARKET_RUN_DAYS`). A run row is kept while a market run or a snapshot names it. A decision keeps the settings hash and run id it was made with for good; the run's full settings can be read back only while the run row is kept.

## 4. The recommendation and the action (review P1-20)

- **Captured once.** `Journal.Recommend` builds the recommendation when `UI:ApplySuggestion` produces it: time, kind, price, recommended listing hours (worked out with the settings of that moment), quantity only when a sell-queue entry gives one, price mode, pricing-settings hash, reason codes, data versions (§3). The table is frozen: any write to it raises an error (tested).
- **The action is separate.** At the click, `Journal.Capture` copies the recommendation fields and adds what you did: price, units, hours, price mode, settings hash.
- **OVERRIDE** when any of these hold, otherwise POST:
  - no recommended price, or the recommendation was not POST;
  - another price (`USER_PRICE`);
  - other listing hours (`USER_DURATION`);
  - other units, **only** when the recommendation had a quantity (`USER_QUANTITY`); without one, the units are never compared;
  - the pricing settings or price mode changed between recommendation and click (`SETTINGS_CHANGED`).

## 5. Execution evidence (review P0-17)

The record now separates five states. A dispatch is never shown as an observed listing.

| State | Where | Meaning |
|---|---|---|
| captured | decision record exists | the decision was taken (id made before anything is sent) |
| `sent` → `awaiting` | `ex = sent`, `exec_status = awaiting` | the post call returned without error. **Not** a listing seen |
| `confirmed` | E record `r = confirmed`, `mt = single` | `AUCTION_HOUSE_AUCTION_CREATED` arrived while this was the only post waiting and nothing else posted; carries the auction id |
| `failed` | E record `r = failed`, `mt = error` | `AUCTION_HOUSE_SHOW_ERROR` while this was the only post waiting, with no purchase in flight and no foreign post in the window |
| `unknown` | E record `r = unknown` | a creation event that could be another post (`same`, `fifo`, `foreign`), no event within `Post.ID_WINDOW` = 60 s (`timeout`), or a /reload first (`reload`) |
| `not_sent` / `call_failed` | `ex` | dialog cancelled, expired or replaced; or the call itself raised an error |

- The app derives `exec_status` from the evidence only. Two E records that disagree make it `unknown`, never the better one.
- `exec_auction_id` is set only for `confirmed` with exactly one auction id. Two confirmations naming different auctions make it `unknown` with no reference (P0-17b).
- **Identical consecutive posts (P0-17b).** When two identical posts wait and two creation events arrive, both get `same`: after the first event only one post waits, but an identical post was just given an id, so either id could be either post. The second is never `single`, so neither is confirmed. (For pairing a post with its sale mail, PR 4 still treats `same` ids as usable: the posts are identical, so a swap changes no result.)

## 6. Decision → post identity (review P0-18)

- **Explicit.** The decision id is made before the post is sent and written into the post log entry (`postLog[n].decision`, plus `journal = 1|0`). The app stores it in `my_posts.decision_id` (only ever the explicit id) and links by it: `link_method = explicit`.
- **Recovery only** (a post log entry without the id: an older addon or a lost entry): `recovered` when exactly one post fits — character, realm, post number, item, suffix, units, unit price, posted 5 s before to 30 min after — that post names no decision, and no other decision fits it. Otherwise `ambiguous` (several posts, or several decisions for one post) or `none`.
- **Never final until explicit.** Every link is worked out again at each import from all the evidence, in any import order. A later candidate turns `recovered` into `ambiguous`. An explicit link is never moved by a fitting post. A recovered link is never written into `my_posts`.
- **Post reconciliation keeps decisions apart (P0-18b).** `ownresults.store_posts` matches a logged post with a stored one exactly only when the decision id is also equal, and as compatible only when the decision ids do not differ (an unknown one is compatible). Two posts identical in every other way (character, realm, second, item, suffix, units, price, listing time, deposit, post number, no auction id) but naming two different decisions are two posts, whatever the file and import order. If both name the **same** auction id, that is a contradiction: the logged one is kept whole as evidence in `my_post_collisions`, never as a post and never merged.

## 7. Import, conflicts, acknowledgement, retry

`ownresults.check` imports posts, then the journal, then crafting and gold.

**Journal import (`decisionjournal.import_journal`).** One addon.db transaction, committed with `PRAGMA synchronous=FULL` (back to NORMAL afterwards):

1. Each ring string is parsed (decision or E record, versioned). Anything that does not read becomes a `malformed` gap with the raw text.
2. New ids are inserted. A byte-identical record is a duplicate.
3. **Conflicts (review P0-19).** Any other content under a stored id goes to `dj_conflict` keyed by (region, record id, sha1 of the content): every distinct content is kept, the first stored stays in `dj_decision`/`dj_execution` and is never overwritten. Repeating a conflicting content adds nothing.
4. Opportunities, the install's first activation (`dj_install`), overflow lines and unknown gaps are recorded; an unknown gap filled later gets `resolved_at` and is never deleted.
5. Execution statuses and links are recomputed (§5, §6).

**Acknowledgement.**

- `journalAck` in the next Data.lua lists `{install = {session = "1-57,59"}}` from committed rows (decisions and E records) of sessions imported in the last 180 days.
- **An id with an unresolved conflict is left out**, so the addon keeps it. It acknowledges an id, not a content.
- The addon removes a record only if its exact id is listed, and only beyond the newest 500 acknowledged records or once those are older than 7 days.
- **Residual risk: the ack names ids, not contents.** An ack issued **before** a conflicting payload was detected (the app had stored only the first content) still lists that id. If the addon then holds a different content under it, it may drop that content once the keep window passes, without the app having seen it. Leaving conflicts out of the ack protects only conflicts the app has already detected. Binding the ack to content fingerprints would close this; it is not part of the MVP.

| Ack situation | Effect |
|---|---|
| Old, delayed or repeated ack | Lists fewer or the same. Nothing lost |
| Another install's ack | Does not match the install. Nothing removed |
| Ack from a restored (older) DB | Lists fewer. Records still in game are re-imported |
| **Newer ack already in game, DB restored to before it** | Records the addon already dropped (older than the 500 / 7-day keep) are **lost to the restored DB**. They show as `unknown` gaps only when later numbers of the same session were imported (tested). The ack cannot protect against this; only the app's backups can |
| Lost ack (no new Data.lua) | Records stay. Worst case: the journal fills and overflows. Posts still work |

**Retry (review P1-21).** A failed journal import stores nothing, acks nothing, and records the file's time under `journal_retry_mtime:<file>`. The next check imports the journal again from the **unchanged** file; posts, crafting and gold are not imported twice. The key is cleared once the journal import succeeds (tested end to end through `ownresults.check`).

## 8. Storage and the constant budget

- **One string per record.** Fields are `|`-separated. `%`, `|`, CR and LF are `%XX`-escaped. The layout is versioned by field 1.
- **Cap and warnings:** cap = 2,000 unacknowledged records; yellow line at 75 %; red line on the load line and at every AH open when full.
- **When full:** the post goes through as always; no waiting record is removed; the decision is counted in an overflow string `<session>|<from>|<to>|<n>|full`. `serialize` and `capture` failures are counted the same way. Beyond 500 overflow strings, the oldest two are folded into `*|0|0|<n>|folded`.
- **Measured on the real `PriceBrokerForever.lua`** (read-only, saved 17:03 on 13-12-2026, `docs/audit/evidence/pr6_real_copy_report.json`, rerun after the review):

| | Constants |
|---|---|
| Real file (postLog 448, buyLog 4, buyTries 15, gold ledger) | 11,472 |
| + full journal: 2,500 ring strings (2,062 decisions, 438 execution records), 500 overflow lines, 300 open opportunities | 15,083 (+3,611) |
| Lua limit | 262,143 |
| Headroom | 247,060 |

- Journal bytes at that size: ≈ 0.91 MB (44 decision fields). The app's Lua counter accepts the file.
- The importer read the 2,500 synthetic strings (0 malformed) and 500 overflow lines; a re-import added 0. Its 499 unknown gaps are an artefact of the synthetic file: its overflow lines name sessions that hold no records.

## 9. Migration 23 on a copy of the real data

Run on the v22 scratch copy made in PR 5 from backup `20261213-130333` (`docs/audit/evidence/pr6_real_copy_check.py`):

- `[23]` ran, version 22 → 23; a second apply ran nothing.
- `my_posts` 442 → 442, every row identical, `decision_id` and `journal` NULL everywhere. `my_post_collisions`, `my_auction_results`, `addon_scans`, `my_buys` unchanged.
- `dj_install`, `dj_opportunity`, `dj_decision`, `dj_execution`, `dj_conflict`, `dj_outcome`, `dj_gap` and `kpi_market_runs` created empty.
- The installed addon is 2.7.x, so the real file has no journal yet: 0 records, no warnings.

## 10. Rollback

- `/pbf journal off` stops **new** captures only (`journalCapture`, default on). It never deletes waiting records; their import, ack handling, overflow counting and the execution sweep keep working. The load line and `/pbf diag` show `Decision journal OFF`. `/pbf journal on` resumes.
- Posts made while it is off carry `journal = 0` in the post log and are counted apart in the coverage report.
- A full rollback is reinstalling Price Broker 2.7.x: the tables stay and are ignored by it.

## 11. Failure matrix (tests)

| Situation | Behaviour | Test |
|---|---|---|
| Sent, no creation event | `unknown` (`timeout`) after 60 s; never confirmed | Lua `test_a_sent_post_without_a_creation_event_becomes_unknown` |
| Delayed confirmation | `confirmed` in a later import | Lua `test_a_delayed_creation_event_confirms_the_only_post_waiting`; app `test_a_delayed_confirmation_arrives_in_a_later_import` |
| Asynchronous rejection | `failed` only when attributable | Lua `test_an_auction_house_error_fails_the_only_post_waiting`, `test_an_error_during_a_purchase_is_not_the_posts` |
| Ambiguous / foreign events | `unknown` (`fifo`, `foreign`) | Lua `test_events_that_could_be_another_post_never_confirm`, `test_a_foreign_post_in_the_window_makes_the_event_unknown`; app `test_the_execution_status_comes_only_from_evidence` |
| Dialog cancelled | `not_sent`, no evidence | Lua `test_a_cancelled_dialog_waits_for_no_evidence`; app `test_posts_not_sent_or_refused_at_the_call` |
| Two identical posts | Each linked to the decision it names | `test_two_identical_posts_each_link_to_the_decision_they_name` |
| Identical posts, full old key equal, two SV files, repeated and reversed | Two posts, each its own decision | `test_identical_posts_of_two_saved_files_stay_two_posts_by_their_decisions` |
| Two decisions naming one auction id | Contradiction kept as evidence | `test_two_decisions_on_one_auction_id_are_a_contradiction_kept_as_evidence` |
| Two identical posts, two creation events | Both `same` → `unknown`, never confirmed | Lua `test_two_identical_posts_never_get_an_individual_id` |
| Two confirmations, different auction ids | `unknown`, no reference | app `test_the_execution_status_comes_only_from_evidence` |
| Two decisions competing for one post | Both `ambiguous`, post unlinked | `test_two_decisions_competing_for_one_post_link_to_none_of_it` |
| Late candidate | `recovered` → `ambiguous` | `test_a_recovered_link_is_reconsidered_when_a_later_candidate_arrives` |
| Reversed import order | Same links | `test_the_journal_before_its_posts_links_once_they_arrive` |
| Restored SV, reused postSeq | Explicit ids still distinct | `test_two_identical_posts…` (same post number) |
| Missing record / missing post log entry | Listed in coverage / link `none` | `test_a_missing_record_or_a_missing_post_log_entry` |
| Conflicting contents | All kept; id out of the ack until resolved | `test_every_distinct_conflicting_record…`, `test_an_id_in_conflict_is_left_out_of_the_ack…` |
| DB restored with a newer ack in game | Restored DB names the lost range as `unknown` | `test_a_restored_database_with_a_newer_ack_already_in_game` |
| Journal import fails once | Retried on the unchanged file; other imports not repeated | `test_a_failed_journal_import_is_retried_on_the_unchanged_file` |
| Another region recomputed with other settings | Each market keeps its own run | `test_each_market_names_its_own_run_never_the_newest_global_one` |
| Changes between recommendation and click | Recommendation frozen; OVERRIDE with codes | Lua `test_the_recommendation_is_kept_as_it_was_shown`, `test_quantity_overrides_only_when_the_recommendation_had_one` |
| Journal off / on | Ring kept, still imported and acked | Lua `test_journal_off_records_nothing_new_and_keeps_what_waits` |
| Crash, import failure, journal full, malformed lines, /reload, Blizzard tabs | As in the first PR 6 build | Lua and app tests of the same names |
| Addon → app → addon | Real addon records imported, 2/2 explicit, coverage 100 %, ack read back | `test_records_written_by_the_addon_import_link_and_are_acknowledged` |

## 12. Coverage and losses (review P1-21)

**Coverage (`decisionjournal.coverage`).** The denominator does not depend on any journal record: the eligible posts are the post log entries in the period that say the journal was recording (`my_posts.journal = 1`). It reports:

- eligible, linked (explicit), linked share;
- unmatched, split into posts naming a decision never stored and posts naming none;
- posts with the journal off, and posts of an older addon after the install's first activation (`dj_install.activated_at`);
- decisions by link method (ambiguous counted), by execution status (`awaiting` + `unknown` = unknown execution);
- overflow records, malformed lines, unresolved conflicts, unexplained gaps;
- a note: **zero unexplained gaps does not prove that nothing was lost.**

**Undetectable from the journal itself:**

- a whole session lost before the game saved it (client crash, power cut). Its posts may reach the app later and appear as unmatched;
- decisions after the last saved number of a session;
- the session of folded overflow lines;
- records dropped in game after an ack, when the app database is then restored to before that import (§7);
- a post whose post log entry was itself lost (post log > 500 between saves).

**No report may claim complete coverage.**

## 13. Answers to the independent review (13-12-2026)

| Finding | Verdict | Correction | Residual limitation |
|---|---|---|---|
| P0-17 Sent is not confirmed | Confirmed | `sent`/`awaiting` vs E records confirmed / failed / unknown (§5) | Attribution is conservative: with several posts in flight most outcomes stay `unknown`. A SHOW_ERROR not caused by the post (e.g. another AH action through a UI we do not see) while exactly one post waits would be read as `failed` |
| P0-18 Persistent decision-to-post identity | Confirmed | decision id in the post log before dispatch; explicit link; recovery recomputed with confidence levels (§6) | Posts of 2.7.x or with a lost post log entry can only be recovered or stay unmatched |
| P0-19 Ack and conflicting content | Confirmed | `dj_conflict` keeps every content; conflicting ids out of the ack (§7) | Restore limit and ack-by-id risk in §7; conflicts are resolved only by hand (`resolved_at`) |
| P1-20 Immutable recommendation | Partially confirmed (price and hours were kept; duration, quantity and settings were not captured at production) | Frozen recommendation; OVERRIDE rule (§4) | The recommended hours are those the UI showed; a recommendation without a quantity has no quantity comparison |
| P1-21 Coverage and retry | Confirmed | independent denominator; journal retry on unchanged file (§7, §12) | Coverage still depends on the post log entry being saved |
| P0-17b Identical consecutive posts (final review) | Confirmed | earlier `same` assignments count as guesses; contradictory confirmed ids → unknown (§5) | `same` ids still pair sale mails (identical posts, no effect on results) |
| P0-18b Explicit identity in post reconciliation (final review) | Confirmed | decision id in exact and compatible matching; same-auction contradictions kept as evidence (§6) | Posts without a decision id still match as before |
| Ack residual risk (final review) | Documented | §7 | An ack issued before a conflict was detected names the id |
| P1-22 Market provenance | Confirmed | `kpi_market_runs` + per-market fields (§3) | Markets published before this build carry no run; full settings kept 30 days unless snapshotted |

## 14. Acceptance status

**Technical criteria:** migration 23 additive (tests + real copy); import idempotent and order-free; stable identities; explicit links; no unexplained gaps in controlled tests; nothing deleted before a durable ack of an unconflicted id; no economic behaviour change; constant budget verified (§8). Full Python and Lua suites, ruff and mypy pass.

**Operational criteria (NOT passed, not started).** They need 2.8.0 installed and 7 days of play:

- ≥ 95 % of eligible posts linked explicitly, with the full coverage report (§12);
- zero unexplained gaps in the period (which still does not prove no loss);
- SavedVariables within budget (`/pbf diag` + app luacheck).

## 15. In-game test plan (pending, none executed)

| Id | Steps | Pass when |
|---|---|---|
| J-01 | Install 2.8.0, /reload, `/pbf journal` | Load line shows the journal on, 0 waiting |
| J-02 | Post one stack at the recommendation | After import: 1 decision `POST`, link `explicit`, then `confirmed` with the auction id, or `unknown` with its reason (never confirmed without the event) |
| J-03 | Change the price (or the listing time), post | `OVERRIDE`; `rec_price` / `rec_duration_h` = what was shown before the edit |
| J-04 | Post the same item twice in a few seconds | Two decisions, both `explicit` to their own posts; execution `unknown` (`fifo`/`same`) is acceptable |
| J-05 | Open the confirmation dialog, cancel | `not_sent`, no post, no execution record |
| J-06 | Post from a Blizzard AH tab | No decision |
| J-07 | /reload mid-evaluation, then post | Same opportunity id, new session id; posts waiting at the /reload get `unknown` (`reload`) |
| J-08 | After import, app exports, /reload | Acknowledged records leave the waiting count. Kept count ≤ 500 |
| J-09 | Two characters (same account) post | Both linked to their own posts |
| J-10 | `/pbf diag` after 1–2 days of play | SavedVariables constants well under 262,143 |
| J-11 | `/pbf journal off`, post, `/pbf journal on` | No record for that post; post log `journal = 0`; earlier waiting records still imported |

## 16. Limitations and deviations from 06

- **`dj_gap` primary key** is `(region, install, session, seq_from, cause)`: sessions are not per character. Conflicts moved from `dj_gap` to `dj_conflict`.
- **Opportunity identity:** open opportunities persist 24 h (06 says 6 h after AH close, PR 8's life cycle); WAIT / NONE closings are not recorded yet.
- **Execution evidence** is limited to what the game's events allow without an execution engine (§5).
- **Linking needs the post log entry.** Posts dropped from a full post log (> 500 between saves) cannot be linked.
- **Session start** = addon load, so `tl` is the session start. If a future build reloads Data.lua without a /reload, this field must change.
