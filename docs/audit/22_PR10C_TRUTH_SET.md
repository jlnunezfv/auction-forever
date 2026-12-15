# 22 — PR 10C: duplicates and truth-set reconciliation

Phase 0, 15-12-2026. Roadmap step 2 of 04 §8.1 (A5-04, A2-23, A2-24, A2-28, A3-28). Code: `downloader/auction_forever/truthset.py` (offline), `outcomes.legacy_links` (the two old pairings as a pure function, now also used by `compare_legacy`), methodology section 35, tests `tests/test_truthset.py`.

The PR stays **unmerged** until an independent review and explicit approval. **Nothing in the app changes:** no consumer is moved to the unified engine, no setting is added and no stored row is written. The module reads a copy of a backup, which it deletes afterwards. A2-01 is not activated; its interaction is measured only in an isolated scenario on that throwaway copy (§7).

Every figure below comes from **one backup (20261213-130333, house 114, 430 posts, 459 mails)** and is not generalized. Outputs are in `/mnt/project-files/phase0/pr10c/real-20261213/`: `truthset.json`, `truth_posts.csv`, `truth_mails.csv`. The run was repeated twice with identical results:
* posts SHA-256 `43993da7…`;
* mails SHA-256 `ee3539bf…`;
* inputs hash `14947c4be7dc06c2`;
* code (whole package) `9fc408ad…`.

## 1. Answer in short

* **Duplicate representations exist, but they are few and mostly legitimate.**
  * **Mails.** The import already kept 62 second reads of a mail apart (`my_mail_skipped`). No taken read is stored. There are 12 clusters of identical mails within 10 minutes (29 mails), and every one is *absorbable*: the posts that fit can hold all their units, which is consistent with repeated sales. None is a possible duplicate. 48 identities repeat further apart (repeated sales).
  * **Posts.** No two posts share a key or an id, and there is no collision evidence.
  * **Calibration.** Pairing A adds 8 API-seen sales as "posted without Price Broker" cases. Two of them belong, ambiguously, to a Price Broker post: the same sale may be counted twice.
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

Result: **12 absorbable clusters** of 29 mails. A second read cannot be ruled out for them, but nothing indicates one.

**Posts** (`duplicates.posts`):
* posts sharing a stored key: 0;
* client id on two posts: 0;
* collision evidence: 0;
* `id_match`: 318 `lifo`, 5 `legacy`, 107 without an id.

The 318 `lifo` ids are the A5-04 history: ids attached newest first, before Price Broker 2.6.0. They are not trusted (`ownresults.TRUSTED_ID`) and no pairing uses them. The 5 `legacy` ids are trusted by A's "own auction id first" rule. Post ids and mail ids are not one namespace, so that rule never fires here.

**Calibration API cases (A3-28, A3-06):** `ownresults.cases` adds every sale mail with an API auction that pairing A did not use. There are 8 such cases: 6 have no post, and 2 are ambiguous candidates of a Price Broker post. All 8 are sales (sold-only), so they push the calibration yardstick up; that is 10D's subject.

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

The calibration consumers (A) see 379 post cases plus 8 API cases. Moving them to the engine would resolve 12 more posts and unresolve 2 (net +10 resolved, +7 with a sale), and would remove the 2 API cases that may duplicate a post. That move is not made here (§8).

**Residual selection bias:** 41 posts stay out of every clean sample: 37 unresolved and 4 ambiguous. They are spread evenly: commodity 17 of 184, gear 10 of 119, other 14 of 127. Unresolved posts are mostly those whose sale mail came after the 2 h slack, or that had no mail yet, so leaving them out may favour expiries over late-mailed sales. The size of that effect cannot be measured without an independent outcome.

## 6. Hypotheses: for and against

| Hypothesis | Verdict on this backup | Evidence |
|---|---|---|
| duplicate representations exist | **partly supported**: few, mostly handled already | 62 second reads kept apart at import; 12 absorbable clusters; 2 API cases that may duplicate a post; 0 post duplicates |
| differences concentrate in partials, suffixes, repeated listings | **partly supported**: in split sales (12/14) and gear (10/14); **not** in suffixes (1 of 107) or repeated listings (0) | §4 |
| the unified engine shrinks the sample but improves integrity | **refuted vs A** (+10 resolved), **supported vs B** (−4); integrity gain **not measured**: no pairing violates conservation here | §4, §5 |
| calibration may shift | **small**: at most 2.7 points for gear between pairings, 0.4 points overall between A and U | §5 |
| effects differ for commodities vs gear | **supported**: gear moves 2–3 points, commodity under 0.5 | §5 |
| some apparent duplicates are legitimate | **supported**: every same-identity cluster is absorbable; 48 identities repeat further apart | §3 |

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
  * the sold-only API cases (8 here, 2 possibly double) bias A's yardstick upward;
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
| no duplicated economic outcomes | no mail attributed above its gross under any pairing; 2 A API cases flagged | holds for the pairings; flagged for A's API cases |
| every material old/new difference explained | 14 + 4, 0 unexplained | holds |
| suffix variants and repeated identical listings | tests (suffix, identical listings ambiguous); real: 1 suffix difference, 0 repeated | holds |
| explicit evidence grades | 5 grades per post, class and reason per mail | holds |
| reproducible truth set | two runs and four input orders (test): identical SHA-256 | holds |
| flag-off equivalence | no consumer, setting or stored row changes; `compare_legacy` refactor covered by its tests | holds by construction |
| no unsupported claim of API identity | `ID_NAMESPACES_EQUIVALENT = False`; 0 confirmed | holds |

**Not in scope:** migrating consumers, activation, pricing, recalibration, trading, corrections 10D–10H.
