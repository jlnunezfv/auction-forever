# 22 — PR 10C: duplicates and truth-set reconciliation

Phase 0, 15-12-2026. Roadmap step 2 of 04 §8.1 (A5-04, A2-23, A2-24, A2-28, A3-28). Code: `downloader/auction_forever/truthset.py` (offline), `outcomes.legacy_links` (the two old pairings as a pure function, now also used by `compare_legacy`), methodology section 35, tests `tests/test_truthset.py`.

The PR stays **unmerged** until an independent review and explicit approval. **Nothing in the app changes:** no consumer is moved to the unified engine, no setting is added and no stored row is written. The module reads a copy of a backup, which it deletes afterwards. A2-01 is not activated; its interaction is measured only in an isolated scenario on that throwaway copy (§7).

Every figure below comes from **one backup (20261213-130333, house 114, 430 posts, 459 mails)** and is not generalized. The figures were rerun after the PR #114 review (§11). Outputs are in `/mnt/project-files/phase0/pr10c/real-20261213-v2/`: `truthset.json`, `truth_posts.csv`, `truth_mails.csv`. The first version is kept in `real-20261213/`. The rerun was repeated twice with identical results:
* content SHA-256 `1e506295…` (the whole result except the volatile `run` block);
* posts SHA-256 `3c9edef1…`;
* mails SHA-256 `c6981703…`;
* inputs hash `14947c4be7dc06c2`, plus the SHA-256 and size of each backup file in `run.files`;
* code (whole package) `414f6984…`.

The main reading, the re-import and the A2-01 scenario each run on a fresh copy of the backup, so none can contaminate another (§11.5).

## 1. Answer in short

* **Duplicate representations exist, but they are few and mostly legitimate.**
  * **Mails.** The import already kept 62 second reads of a mail apart (`my_mail_skipped`). No taken read is stored. There are 12 clusters of identical mails within 10 minutes (29 mails), and every one is *feasible*: each mail can go whole to a post that fits it without any post going over its units (checked mail by mail, §11.3). That is consistent with repeated sales, but it **does not prove** the mails are distinct. 48 identities repeat further apart.
  * **Posts.** No two posts share a key or an id, and there is no collision evidence.
  * **Calibration.** Pairing A adds 8 API-seen sales as "posted without Price Broker" cases. 6 have no post at all. The other 2 are *possible overlaps*: in both, one sale mail is stored twice (once without the buyer's name, once with it), A pairs one copy with a post and turns the other into an API case. For one of them the post's own API listing is the same auction. Neither is a *demonstrated* duplicate, because the unified engine keeps both mails ambiguous (§11.2).
  * **No duplicate shown is not the same as no duplicate.** Mails whose second read cannot be told from a repeated sale stay possible.
* **The differences concentrate in split sales and gear, not in suffixes or repeated listings.**
  * A vs unified: 14 posts differ. 12 are posts sold in several mails, which A cannot pair because it needs the same quantity; 10 of the 14 are gear.
  * B vs unified: 4 posts differ, all mails that the engine keeps ambiguous and B gives by first in, first out.
  * Suffix: 1 difference out of 107 suffix posts. Repeated identical listings: 0.
* **The unified engine does not shrink the sample against A. It grows it.**
  * Resolved posts: A 379, unified 389, B 393.
  * The engine loses 4 posts against B (7 mails left ambiguous). Those mails are evidence the engine refuses to force, not duplicates.
  * Integrity: **none** of the three pairings violates conservation on this backup: no mail on two posts, no mail or post beyond its units, no sale money attributed twice. "The unified engine improves integrity" is therefore **not supported here** as a measured effect. What it adds is that it never forces an ambiguous pairing, and it records why.
* **The effect on calibration inputs is small (descriptive).** Sell-through of resolved posts:

  | | A | B | Unified |
  |---|---|---|---|
  | All | 53.3 % | 54.2 % | 53.7 % |
  | Gear | 33.7 % | 36.4 % | 35.8 % |
  | Commodity | 71.1 % | 71.4 % | 71.3 % |

  The largest gap is gear, A vs unified (2.1 points, about 2 posts). Sale money attributed to posts: A 70.5 %, B 89.7 %, unified 88.8 % of all sale mail gross.
* **Imports are idempotent.** Storing all 430 posts and 459 mails again through the app's own import adds 0 rows and changes none of the 4 tables.

## 2. Inventory of consumers (`truthset.CONSUMERS`)

| Consumer | Code | Pairing | Feeds | Tells suffix variants apart |
|---|---|---|---|---|
| calibration_cases | `ownresults.cases` | A: one mail per post, same quantity, 24 h + 2 h; plus API-seen sales not used by a post | own calibration (`own_*` offsets), promise checks | no |
| fill_table | `filltable` via `ownresults.cases` | A | fill table | no |
| rules_ab | `rulesab` via `ownresults.cases` | A | A/B rule comparison | no |
| selling_results | `sellresults.pair` | B: units first in, first out per character and item, 48 h + 2 h | Selling results page, by-mode summary | no |
| pit_backtest | `pitbacktest` via `sellresults.pair` | B | PR 7A L1 labels | no |
| unified_outcomes | `outcomes.reconcile` | U: exact / unique / ambiguous / unknown, never forced | `dj_outcome` versions, accounting (PR 9), validation dataset (PR 10A) | yes |
| flip_results | `flipresults` | F: purchases followed first in, first out with the item's mails | My flips | only through the mail's API auction |
| my_auctions_totals | `myauctions` | mail rows counted | totals, sell-through by item | no |
| unsold_streaks | `selltiming.unsold_counts` | mail rows counted | unsold in a row, sell now / wait | no |
| gear_own_results | `gearprice.own_results` | mail rows counted | gear post-or-not | yes |
| portfolio | `portfolio` | mail rows counted | Gold / portfolio | no |
| item_detail | `analysis` | mail rows counted | item detail, deposit estimate | no |

The consumers that count mail rows directly (the last five) are affected by a duplicate mail one for one. On this backup none is a possible duplicate (§3).

## 3. Duplicates (A2-28, A5-04 history)

**Mails** (`duplicates.mails`):
* stored: 459;
* second reads kept apart at import: 62;
* stored taken reads: 0;
* identical mails in the same read, marked "+": 4;
* API auction id on two mails: 0.

Mails of one character with the same identity (outcome, subject, bid, buyout, other player) within `SAME_MAIL_SECONDS` form a cluster. Each cluster is judged against the unified engine and never decided by deletion. The four possible classes are:
* *legitimate_repeat*: every mail given to a post of its own;
* *absorbable_repeat*: every mail fits posts that can hold all the units;
* *possible_duplicate*: more units than the posts that fit;
* *no_post_to_judge*.

Result: **12 feasible clusters** of 29 mails (classes after the review: feasible, feasible with reallocation, infeasible, unknown, no post to judge; §11.3). A second read cannot be ruled out for them, but nothing indicates one.

A cluster only groups mails with the same identity, other player included. The two mail pairs of §11.2 differ only in the other player (empty in one read, filled in the other), so no cluster sees them.

**Posts** (`duplicates.posts`):
* posts sharing a stored key: 0;
* client id on two posts: 0;
* collision evidence: 0;
* `id_match`: 318 `lifo`, 5 `legacy`, 107 without an id.

The 318 `lifo` ids are the A5-04 history: ids attached newest first, before Price Broker 2.6.0. They are not trusted (`ownresults.TRUSTED_ID`) and no pairing uses them. The 5 `legacy` ids are trusted by A's "own auction id first" rule. Post ids and mail ids are not one namespace, so that rule never fires here.

**Calibration API cases (A3-28, A3-06):** `ownresults.cases` adds every sale mail with an API auction that pairing A did not use. There are 8 such cases: 6 API only (no post fits their mail), 0 of a post A never paired, 2 possible overlaps with a post A paired, 0 demonstrated duplicates (§11.2). All 8 are sales (sold-only), so they push the calibration yardstick up; that is 10D's subject.

## 4. The three pairings on identical inputs

**Mail classes in the unified engine:**

| Class | Mails |
|---|---|
| unique, by price | 222 |
| unique, by expiry time | 184 |
| ambiguous, several posts | 7 |
| ambiguous, contended | 4 |
| unknown, window | 30 |
| unknown, no post | 7 |
| unknown, expiry time | 5 |

The 37 unknown sales include mails that arrived more than 2 h after the listing ended (PR 9 discovery D-1). All three pairings use the same 2 h slack, so all three lose them alike.

**Evidence grades** of the truth set (one row per post):

| Grade | Posts |
|---|---|
| confirmed | 0 (no shared id namespace) |
| heuristic complete | 389 |
| heuristic partial | 0 |
| ambiguous | 4 |
| unresolved | 37 |

**Conservation per pairing:** zero violations for A, B and U. Mail units used: A 1,073, B 1,119, U 1,105, out of 1,429.

**Differences** (`differences`, `legacy_vs_unified`; every one explained, 0 unexplained):
* **A vs U, 14 posts.**
  * Reason "old: needs the same quantity": 12 posts (9 gear, 2 commodity, 1 other). These posts were sold in several mails (flag *split*), which A leaves unresolved.
  * Reason "new: ambiguous, contended": 2 posts. A gave one of two contending mails to a post.
  * Transitions: unresolved → sold 8, → not sold 3, → partial 1; sold → unresolved 2.
* **B vs U, 4 posts.** B gave 9 mails (14 units) that the engine keeps ambiguous: 7 among several posts, 2 contended. Transitions: sold → unresolved 4.
* **Unified gives, A does not:** 29 mails. **Unified gives, B does not:** 0.

**Where the unified engine may lose legitimate evidence:** the 9 mails B gives and U does not. B's first-in, first-out choice may be right. The engine cannot know, so it leaves 4 posts unresolved instead of guessing. This is the only place where B has more evidence; it is a choice, not an error of either side.

## 5. Effects (descriptive, no test)

| | A | B | U |
|---|---|---|---|
| posts resolved | 379 | 393 | 389 |
| with a sale | 202 | 213 | 209 |
| units sold / come back | 801 / 272 | 840 / 279 | 826 / 279 |
| gear resolved, sell-through | 101, 33.7 % | 110, 36.4 % | 109, 35.8 % |
| commodity resolved, sell-through | 166, 71.1 % | 168, 71.4 % | 167, 71.3 % |
| sale gross attributed | 70.5 % | 89.7 % | 88.8 % |

**Impact on the validation sample (PR 10A):** none. The 10A dataset already uses the unified engine: 389 full observations, the same posts as here.

The calibration consumers (A) see 379 post cases plus 8 API cases. Moving them to the engine would resolve 12 more posts and unresolve 2 (net +10 resolved, +7 with a sale), and would remove the 2 API cases that possibly overlap a post. More resolved posts is more **coverage**, not more **precision**: the 12 recovered posts are split sales the engine pairs by a heuristic (§11.4). That move is not made here (§8).

**Residual selection bias:** 41 posts stay out of every clean sample: 37 unresolved and 4 ambiguous. They are spread evenly: commodity 17 of 184, gear 10 of 119, other 14 of 127. Unresolved posts are mostly those whose sale mail came after the 2 h slack, or that had no mail yet, so leaving them out may favour expiries over late-mailed sales. The size of that effect cannot be measured without an independent outcome.

## 6. Hypotheses: for and against

| Hypothesis | Verdict on this backup | Evidence |
|---|---|---|
| duplicate representations exist | **partly supported**: few, mostly handled already; none demonstrated | 62 second reads kept apart at import; 12 feasible clusters; 2 sale mails stored twice (with and without the buyer), each a possible overlap of an A API case; 0 post duplicates |
| differences concentrate in partials, suffixes, repeated listings | **partly supported**: in split sales (12/14) and gear (10/14); **not** in suffixes (1 of 107) or repeated listings (0) | §4 |
| the unified engine shrinks the sample but improves integrity | **refuted vs A** (+10 resolved), **supported vs B** (−4); integrity gain **not measured**: no pairing violates conservation here | §4, §5 |
| calibration may shift | **small**: at most 2.7 points for gear between pairings, 0.4 points overall between A and U | §5 |
| effects differ for commodities vs gear | **supported**: gear moves 2–3 points, commodity under 0.5 | §5 |
| some apparent duplicates are legitimate | **consistent, not proven**: every same-identity cluster is feasible mail by mail; 48 identities repeat further apart | §3, §11.3 |

## 7. A2-01 interaction (isolated offline scenario)

This scenario ran on the throwaway copy after everything else. It repaired the copy with `lifecycle.repair` (29,751 rows: 28,818 exact, 933 estimated). It is **not** an activation and changes nothing in production.

* The unified pairing is unchanged: it does not read API auctions, because ids are not one namespace. This was checked, not assumed.
* Mail → API auction re-matching (`ingame._mail_auction`, which reads `ended_at`): 50 of 270 sale mails are found both before and after the repair, and 0 mails change auction.
* Re-matching from scratch differs from the stored ids on 8 mails even before the repair, because the stored ids were matched incrementally at import. That is a property of the matcher, not of A2-01.
* Post → API link (`outcomes.api_links`): no class changes. One uniquely linked post's API outcome changes from sold to unknown.

For 10D and 10E: A2-01 does not touch own outcomes. It moves the API label of 1 linked post on this backup.

## 8. Proposal: controlled migration (not done)

1. Move the A consumers (calibration, fill table, A/B rules) to the engine's mature outcomes (`outcomes.clean_outcomes`), behind a setting that is off by default. Drop the API cases that the engine links to a post, or report them separately.
2. Move Selling results and the 7A backtest (B) to the engine. Ambiguous mails are shown as ambiguous; their units are not given.
3. The mail-count consumers keep counting mail rows. A cluster classed *possible_duplicate* would be listed on the Checks page and never deleted.
4. Acceptance per step: this module's comparison on the same frozen inputs, every changed post listed with its reason, and the page figures changing only on those posts.

Each step is its own PR and approval.

## 9. Consequences for 10D and 10E, and limits

* **10D (own-calibration selection bias):**
  * the sold-only API cases (8 here, 2 possible overlaps) bias A's yardstick upward;
  * A also misses 12 split sales: two errors in the same direction for sales, opposite for pairing coverage;
  * 10D should be measured on the unified outcomes, with the API cases kept apart.
* **10E (labels):** unchanged by 10C. The API link of own posts is unaffected by the choice of pairing.
* **Limits that need instrumentation:**
  * no shared id namespace, so nothing is confirmed (0 exact);
  * late sale mails beyond 2 h;
  * mails whose second read cannot be told from a repeated sale. The addon could record the mail's index and the read session, or the game client's auction id in the mail. That would allow real identity, but it is not available today.

## 10. Acceptance

| Criterion | Evidence | Result |
|---|---|---|
| idempotent imports | `reimport` on the real copy: 0 new posts, 0 new mails, 0 tables changed; test | holds |
| mail and post quantity conservation | `conservation` A / B / U: 0 violations; `unified_conservation` ok | holds |
| no silent overwrite or forced pairing | the module writes nothing; the engine keeps 11 ambiguous mails ungiven | holds |
| no duplicated economic outcomes | no mail attributed above its gross under any pairing; a split allocation is counted apart and is not double counting; 2 A API cases are possible overlaps, 0 demonstrated | holds for the pairings; flagged for A's API cases |
| every material old/new difference explained | 14 + 4, 0 unexplained | holds |
| suffix variants and repeated identical listings | tests (suffix, identical listings ambiguous); real: 1 suffix difference, 0 repeated | holds |
| explicit evidence grades | 5 grades per post, class and reason per mail | holds |
| reproducible truth set | two runs and four input orders (test): identical SHA-256; content hash apart from volatile metadata; inputs fingerprinted | holds |
| consumers reproduced exactly | `fidelity`: 387 A cases and 430 Selling results posts identical to the production functions | holds on this backup |
| flag-off equivalence | no consumer, setting or stored row changes; `compare_legacy` refactor covered by its tests | holds by construction |
| no unsupported claim of API identity | `ID_NAMESPACES_EQUIVALENT = False`; 0 confirmed | holds |

**Not in scope:** migrating consumers, activation, pricing, recalibration, trading, corrections 10D–10H.

## 11. Review of PR #114 (15-12-2026) and answers

The review found the work scientifically favourable and did not authorize the merge. Each finding below gives a verdict, the code evidence, the reproduction, the minimal correction, the regression tests and what remains open. The PR stays **unmerged**. No consumer is migrated and nothing is activated, recalibrated or priced. 10D–10H are not started.

**Findings preserved from the first version**, unchanged by the rerun:
* U resolves 10 more posts than A (net) and 4 fewer than B, because it keeps ambiguous mails ungiven.
* Most differences are split sales and gear.
* Sale money attributed rises from 70.5 % (A) to 88.8 % (U).
* The descriptive effect on sell-through is small.
* This backup does not support a widespread duplicate problem.
* A2-01 does not change own pairing in the scenario studied.

Two cautions apply to every figure. Coverage is not precision: more posts paired does not mean better paired. And finding no demonstrated duplicate is not proof that there are none.

### 11.1 P0-60 — consumer fidelity and stable post identity: **Confirmed**

* **Code evidence.** `outcomes.legacy_links` mapped each tuple returned by `ownresults.pair_cases` back to a post with `next()` over its values. Two identical posts (same character, second, item, suffix, quantity, price, duration, no id) were therefore the same post, so both mails landed on the first one. Separately, the comparison ran A and B on the normalized universe (all posts and mails of the backup). It did not use the production functions' own windows, market filters, API additions or ordering.
* **Correction.**
  * `legacy_links` keeps one tuple object per post and maps it back by object identity, so one-to-one identity holds.
  * `truthset.production_a` reproduces `ownresults.cases` exactly:
    * the 60-day window from the statistics time;
    * the market's houses (`markets.MARKET_SQL`, `houses_of_char` from addon_scans);
    * mails of those houses or with no house;
    * posts ordered by time;
    * the API cases not used by a post.
  * `truthset.production_b` reproduces `sellresults.load` the same way: 30 days, mails from 10 minutes before the window, pairing per character and item.
  * `fidelity` compares each reproduction with the real production function, case by case (`ownresults.cases`) and post by post (`sellresults.load`), per market.
  * `normalized_vs_production` lists posts and population differences between the normalized comparison and production. Production consumers are unchanged.
* **Reproduction (real, v2).**
  * Market pve_horde, house 114. A: 387 cases (379 posts + 8 API) identical to `ownresults.cases`. Selling results: 430 posts identical to `sellresults.load`.
  * Normalized vs production: identical on this backup. A has 430 posts in its window (379 with a case); B has 393 posts with units on a page of 430.
  * They coincide because every post is in one market and inside both windows. With older posts or several markets they would differ, and the report would list each difference.
  * The identity bug did not move any figure here: no two posts on this backup are identical.
* **Tests.**
  * `test_two_identical_posts_keep_their_own_mail`.
  * `test_the_reproductions_equal_the_consumers`, parametrized over 3 input orders. It covers a character in another house (mixed markets), a post older than the windows, equal timestamps and differing input order.
  * `test_the_old_pairings_are_unchanged_by_the_refactor`.
* **Residual.**
  * Fidelity is shown on one backup and one market.
  * The B reproduction uses the statistics time as "now". The page uses the clock, so its window moves by the time between statistics and viewing.

### 11.2 P0-61 — API overlap is not necessarily duplicate calibration: **Confirmed**

* **Code evidence.** The first version counted an API case as "may duplicate a post" whenever its mail was an engine candidate of any post. The old test asserted double counting with 0 post cases and 1 API case, which is impossible by construction.
* **Correction.** `classify_api_cases` uses A's real cases (`production_a`). It checks the full identity region + house + auction and keeps one evidence record per case: mail, candidates, A's post case and mail, the engine's class and reason. The classes are:
  * `api_only`: no post fits the mail;
  * `api_of_post_absent_from_a`: posts fit, but A has no case for any of them;
  * `possible_overlap`: a fitting post has an A case;
  * `duplicate_supported`: the engine links the mail uniquely to a post that has an A case, **and** that post's own API listing is the same (house, auction).

  An ambiguous attribution is never forced.
* **Reproduction (real, v2).** 6 api_only, 0 absent from A, 2 possible overlaps, 0 supported. Answer to question 1: **0 of the 2 are demonstrated; both are probable overlaps.** Record by record:
  * **Lunar Handwraps of the Sorcerer** (auction 586040066).
    * The sale mail is stored twice at the same second with the same money: once without the buyer, once with "Drogath Urzula".
    * A pairs the read without the buyer with the post. The read with the buyer becomes the API case.
    * The post's own API listing is this same auction.
    * The engine keeps both reads ambiguous (contended): one post of 1 unit cannot hold two sales.
    * Strong evidence of one sale counted twice by A, but not demonstrated under the rule.
  * **Raptor Flesh ×6** (auction 590308961).
    * Same pattern: two reads, the second with "Old Skipper".
    * The post has no API listing of its own, a commodity, so the listing evidence is missing.
    * Weaker evidence of the same thing.
  * **New observation.** These are the only two sale mails stored twice with and without the buyer. The import's second-read filter keys on the identity including the other player, so it did not catch them, and the clusters of §3 do not see them either. This is noted, not fixed: the engine already refuses to give either read.
* **Tests.**
  * `test_an_api_case_of_a_post_a_never_paired_is_not_a_duplicate`.
  * `test_an_api_case_contending_with_a_post_case_is_only_a_possible_overlap`.
  * `test_a_duplicate_needs_two_independent_links_to_one_listing`.
* **Residual.**
  * Commodity posts rarely have their own API listing, so `duplicate_supported` is out of reach for them.
  * Mail and post ids are not one namespace, so no case can be *confirmed*.

### 11.3 P0-62 — duplicate-cluster feasibility: **Confirmed**

* **Code evidence.** The first version judged a cluster *absorbable* when the posts' total room covered the cluster's total units. Total room is not an allocation: two mails can compete for one post that only holds one of them.
* **Correction.**
  * Each mail's candidates come from `outcomes.why_not` (same character, realm, market, item, suffix, window and price). Each post's room is its quantity minus the units the engine already gave to mails outside the cluster.
  * Clusters that share a post are joined (union-find) and judged together.
  * A backtracking search places each mail whole on one candidate. If that fails, a second search also lets the other mails already given to those posts move.
  * The result is one of five classes:
    * feasible;
    * feasible with reallocation;
    * infeasible;
    * unknown (search limit of 200,000 steps, or a mail without a candidate);
    * no post to judge.
  * Nothing is deleted or merged. A feasible cluster is described as *consistent with distinct sales*, never as proven distinct.
* **Reproduction (real, v2).** Question 3: **12 of 12 clusters (29 mails) are feasible** with fixed room. None needs reallocation, none is infeasible, none is unknown. Two clusters (Red Linen Bag, 6 mails, two posts of 4 and 3) share posts and were judged jointly.
* **Tests.**
  * `test_identical_mails_close_together_are_classified_never_deleted`: feasible, infeasible and no post to judge.
  * `test_enough_total_room_is_not_enough`: total room suffices, but two mails compete for one post that is too small.
  * `test_a_feasible_cluster_may_need_another_mail_to_move`.
* **Residual.**
  * Feasible is not distinct.
  * Reads that differ only in the other player are outside the clusters (§11.2).

### 11.4 P0-63 — truth-set eligibility guarantees: **Partially confirmed**

* **Code evidence.** The first version had one grade per post. It did not reuse the 10A temporal and conflict guarantees, and it exported only the unified links.
* **Correction.**
  * The truth set reads the 10A row of each post (`validationbaseline.build_dataset`, horizon 168 h, event cutoff = statistics time, only evidence imported by then). From it, the truth set keeps these columns apart:
    * any matched units;
    * complete outcome;
    * mature;
    * full sale;
    * partial sale;
    * complete non-sale;
    * conflict-free binary;
    * forecast eligibility (0, with the reason).
  * It also carries:
    * decision conflicts;
    * import collisions;
    * mail and API identity levels;
    * evidence available at;
    * each mail's candidates;
    * the A, B and U allocations, with A's and B's production results next to the normalized ones.
  * The 10A dataset is not replaced; it stays the stricter sample. The vintage is labelled *retrospective*: historical availability before `imported_at` cannot be recovered.
* **Why only partially.** The guarantees did not exist in the first version, so that part of the finding is confirmed. But there was no leakage to correct: on this backup the outcomes are the same as 10A's.
* **Reproduction (real, v2).**
  * Counts per column:

    | Column | Posts |
    |---|---|
    | any matched units | 389 |
    | complete | 389 |
    | mature | 107 |
    | full sale | 208 |
    | partial sale | 1 |
    | complete non-sale | 180 |
    | conflict-free binary | 388 |
    | forecast eligible | 0 (the backup predates the decision journal) |
    | import collisions | 0 |

  * **389 complete vs 388 binary in 10A** is one post, `Jhul|1796581919|2728|3|761`. It is a partial sale: complete, but neither all sold nor none sold, so not binary. Every other post agrees with 10A.
  * **Split allocations.** A mail given to several posts is counted apart (`split_allocations`, 0 here). It is not double counting as long as units and money are conserved.
* **Answer to question 4.** The 12 posts U resolves and A's production does not:
  * all 12 complete;
  * 11 conflict-free binary (8 full sales, 3 complete non-sales);
  * 1 partial sale;
  * **0 mature**, and 0 forecast eligible.

  They are recent split sales. They are not usable for calibration yet. They become usable only when they mature, and only if no conflict appears.
* **Tests.** `test_grades_are_explicit` (now with the eligibility columns), `test_the_truth_set_is_reproducible_whatever_the_order` and the suffix test, which also asserts the A allocation.
* **Residual.**
  * Maturity is measured at the statistics time of an old backup.
  * Forecast eligibility needs the decision journal, which this backup does not have.

### 11.5 §9 — reproducibility and process

* The main reading, the re-import and the A2-01 scenario each run on a fresh copy (`_on_copy`). Each records the inputs hash before it runs (all `14947c4be7dc06c2`).
* The full input fingerprints are kept: SHA-256 and size of each backup file, the code hash and every effective parameter (`parameters`). The vintage records the last post, mail, picture and import times.
* `content_sha256` covered the main analysis only; see §12.2 for the final hashes. The volatile run metadata sits in `run`, outside every hash.

### 11.6 Question 2 — normalized vs production

They are identical on this backup (§11.1). The difference that matters is between consumers, not between normalized and production:
* A's calibration sees 379 post cases + 8 API cases;
* Selling results sees 393 posts with units;
* U resolves 389.

### 11.7 Question 5 — sample composition (descriptive)

| Population | Posts | Gear | Commodity | Other | 2 h | 8 h | 24 h |
|---|---|---|---|---|---|---|---|
| all posts | 430 | 119 | 184 | 127 | 82 | 260 | 88 |
| A production post cases | 379 | 101 | 166 | 112 | 57 | 241 | 81 |
| B production with units | 393 | 110 | 168 | 115 | 66 | 244 | 83 |
| U any units | 389 | 109 | 167 | 113 | 66 | 242 | 81 |
| U conflict-free binary | 388 | 109 | 166 | 113 | 66 | 241 | 81 |
| recovered by U vs A | 12 | 9 | 2 | 1 | 9 | 1 | 2 |

* All 12 recovered posts are in liquidity quartile q4 and recommendation mode *smart*.
* A under-represents gear (85 % of gear posts vs 90 % of commodities) and 2-hour listings (70 % vs 93 % of 8-hour ones). U and B narrow both gaps.

This supports the hypothesis that pairing changes **composition** more than aggregate sell-through. It is descriptive only: no causal claim, and no test of the effect on the calibration.

### 11.8 Question 6 — biases 10D can study without API identity

* **Split sales under-represented in A** (12 posts, mostly gear, mostly 2 h): measurable from own posts and mails alone.
* **Late sale mails beyond the 2 h slack** (30 unknown by window): bias toward expiries; measurable from mail times against listing ends.
* **Maturity and censoring**: only 107 of 389 complete posts are mature at the cutoff. The recent ones lean toward fast outcomes.
* **Ambiguous contention** (4 posts, 11 mails): small, and kept apart.

These need API identity and stay out of reach:
* the sold-only API cases (upward bias);
* the outcome-dependent linkability found in 10A (sold 27.4 % vs unsold 69.4 % linkable).

### 11.9 Hypotheses of the review: verdict on this backup

| Hypothesis | Verdict | Evidence |
|---|---|---|
| pairing affects coverage and composition more than aggregate sell-through | **supported** (descriptive) | sell-through 53.3 / 54.2 / 53.7 %; gear and 2 h shares move (§11.7) |
| some apparent duplicates are legitimate repeated transactions | **consistent, not proven** | 12 clusters feasible mail by mail; 48 identities repeat further apart |
| split sales are under-represented in the current calibration | **supported** | 12 of the 14 A vs U differences are split sales A cannot pair |
| sold-only API cases may bias upward | **plausible, not measured** | 8 sold-only cases; 2 probable overlaps would count a sale twice |
| other selection mechanisms may bias downward | **plausible, not measured** | late mails (30) are lost as unknown, which leans toward expiries |
| migration changes consumers' samples differently | **supported** | A +10 net, B −4, different composition (§11.7) |

## 12. Final review (15-12-2026): P0-63b and P1-64

The final review approved the architecture, the consumer reproductions, the identity preservation and the feasibility analysis. It authorized the merge after two localized corrections. Nothing else changes: no consumer migration, no activation, no model change.

**Findings preserved:**
* 387 calibration cases and 430 Selling results posts reproduced exactly.
* 12 feasible clusters, not shown to be distinct transactions.
* 6 API only, 2 possible overlaps, 0 demonstrated duplicates.
* The new mechanism: one sale mail stored with and without the buyer.
* 389 complete outcomes vs 388 binary.
* The 12 posts U recovers are not mature under the horizon studied.
* The coverage bias by duration, category, liquidity and recommendation mode.

Additional coverage is not additional evidence eligible for calibration.

**Backlog (not fixed in production):** make mail identity independent of the buyer field, so a read without the buyer and a read with it are recognised as the same mail. This is evidence for 10D's sensitivity analysis (D2), not a correction.

### 12.1 P0-63b — clean eligibility: **Confirmed**

* **Code evidence.** `eligibility` took `conflict_free_binary` from 10A's `clean` flag alone. That flag does not look at `my_post_collisions`, so a fully reconciled binary post with unresolved import collision evidence counted as clean.
* **Correction (`truthset.eligibility`, `eligibility_summary`).** These columns are kept apart:
  * `binary`;
  * `ten_a_binary`: PR 10A's own test, kept for the comparison;
  * `conflict_free_binary`: binary, 10A-clean, no decision conflict and no unresolved import collision;
  * `clean_cohort`: the per-post intersection complete AND mature AND binary AND conflict-free.

  The summary reports marginal counts and, separately, the intersection counted post by post. It states that this is historical outcome eligibility, not forecast eligibility. `reconcile_with_10a` compares against `ten_a_binary` and lists the 10A-binary posts that are not conflict-free.
* **Real (v3).**

  | Count | Posts |
  |---|---|
  | complete (marginal) | 389 |
  | mature (marginal) | 107 |
  | binary (marginal) | 388 |
  | conflict-free (marginal) | 388 |
  | complete + mature (post by post) | **95** |
  | + binary + conflict-free | **95** |

  * The marginal counts would wrongly suggest about 107 eligible posts. 12 of the mature posts are not complete, so the real intersection is 95.
  * 0 binary posts are excluded by a journal conflict or an import collision. The 10A comparison is unchanged: 388 both, 1 partial sale.
  * Of the 12 posts recovered by U: 11 binary, **0 in the clean cohort**.
* **Tests.**
  * `test_an_unresolved_import_collision_is_never_a_clean_binary_observation`: a fully reconciled binary post with collision evidence; the same post with a decision conflict; the same post while still young.
  * `test_the_eligible_intersection_is_counted_post_by_post`: every column is reached by two posts, but no post reaches all of them.
* **Residual.** Maturity is the 168 h accounting horizon. 10D must use the maturity of each predicted event instead.

### 12.2 P1-64 — deterministic report identity: **Confirmed**

* **Code evidence.** `content_sha256` was computed inside `compute`, before the re-import and A2-01 results were attached in `run`.
* **Correction.**
  * The analysis hash is renamed `main_analysis_sha256`.
  * `report_sha256` is computed in `run` after every scenario is attached. It covers the main analysis, the re-import, the A2-01 scenario and the input identity, and leaves out the volatile `run` block.
  * `run` refuses to finish unless the three copies have the same inputs hash. It records them under `input_identity`, together with the SHA-256, name and size of each backup file (deterministic), so the full source fingerprint is still in the manifest.
* **Real (v3, twice identical).**
  * main analysis `af4a1b2a…`;
  * report `4650a703…`;
  * the three copies all `14947c4be7dc06c2`.

  Outputs: `/mnt/project-files/phase0/pr10c/real-20261213-v3/`.
* **Test.** `test_the_report_hash_covers_every_scenario_but_not_the_run_metadata`: a material change to the A2-01 scenario or to the re-import changes the report hash; a change in `run` does not.
