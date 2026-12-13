# 14 — PR 5 Measurement Integrity: post identity (migration 22), reconciliation, losses

## 1. Identity

`my_posts` is now keyed by (region, character, posted_at, item_id, quantity, unit_price, **ident**).

- **ident** is `s<seq>.<k>` for posts with the addon's post number (Price Broker 2.6.0+), or `n.<k>` for older posts.
- `k` is the post's place among the posts of the key that share that number (`ownresults._ident`).
- **Why the post number is not enough on its own:**
  - Each account folder (installation) keeps its own counter.
  - A restored backup of the saved file counts again from an older number.
  - A counter reset starts again from 1.
- **How posts are kept apart (`ownresults.store_posts`):**
  - The **character** is in the key, so posts of two characters never meet.
  - The **realm** is compared too (review P0-13): two characters with the same name on two realms are two posts, even with the same second, item, units and price. A post without a realm (older logs) is compatible with any realm.
  - A post with the **same number** but another listing time, deposit, suffix or auction id is **another post**: it gets `.1`, `.2`, and so on.
- **When a logged post is matched to a stored post:**

| Logged post vs stored posts of the key | Result |
|---|---|
| Identical (suffix, listing time, deposit, auction id, post number) | Nothing changes |
| Exactly one stored post can be it, and that post lacks the id or number | The id or number is filled in |
| Exactly one stored post can be it, and that post knows more | Nothing changes |
| Several stored posts can be it | Kept whole as evidence in `my_post_collisions` ("identity uncertain"), never as a post |
| No stored post can be it | A new post |

**Order independence (review P0-13).** `store_posts` works in two passes over each key:

1. **Exact matches first.** Every logged post identical to a stored post (all identifying fields equal) is matched to it. The rows of a key are taken in a fixed order (by number, listing time, deposit, suffix, auction id), never in file order.
2. **Partial matches only when unique on both sides.** A logged post that only *can* be a stored post (fields missing on one side) is matched only when it has exactly one candidate and that candidate is claimed by no other logged post. Otherwise the reading is kept whole as evidence ("may be any of N stored posts, or another logged post may also be").

So the result of one file does not depend on the order of its entries (tested on all permutations), and reading a file again changes nothing.

**Trust of an auction id (review P0-13).**
- `collided` now counts only the posts of the key that could be confused with this one: a different ident, and the post number and realm equal or unknown on either side, plus unresolved evidence. Two posts with two different numbers are not confused.
- The post number alone never makes a collided id trusted: an id is trusted only when `id_match` is single / same / legacy **and** `collided` is 0.
- A `legacy` id (given before 2.6.0) is downgraded to `lifo` when a later import reveals another post of the character within 60 s. It is never upgraded back.

**Identities that cannot be told apart.** Two posts of one character in the same second with the same item, units, price, suffix, listing time, deposit, no auction id and no number are indistinguishable. They are stored as two posts when the log lists them twice, both flagged `collided`, neither with a trusted id. Whether an old addon logged one post twice cannot be known.

**Residual limit (across files).** When two different files (for example two overlapping backups) each hold a reading of the same key that is only partly known, which reading becomes the post and which stays evidence can depend on which file is read first. The set of readings kept (posts + evidence) is the same in every order, no id is trusted in that case, and re-reading changes nothing (`test_overlapping_backups_keep_every_reading_in_every_order`).

Tests (`downloader/tests/test_auction_ids.py`) cover:
- two characters with the same number;
- a restored backup (same number with another id or deposit);
- three old posts of one key with different ids from three files, read again in another order;
- a late id, both filled in (one candidate) and uncertain (several candidates);
- every permutation of a file's entries, overlapping backups in every order, a later import that downgrades a legacy id, one character name on two realms;
- migration 22 on a database as PR 4 left it.

## 2. Migration 22

1. `my_posts` is copied into the new table, every column unchanged. The ident is `s<seq>.0`, or `n.0` when there is no number.
2. The copy is counted against the original. Only when the counts match is the old table dropped and the new one renamed.
3. Every post that PR 4 kept in `my_post_collisions` becomes a post, built from all of its saved fields. The collision row stays, marked `reconciled = 1`.
4. Rows marked "identity uncertain" stay as evidence only.
5. `collided` is recounted as the confusable posts of the key plus the unresolved evidence. An auction id is never trusted on a collided post.
6. The counts are stored in `meta.posts_v22_report`.
7. Review P0-14: `addon_scans` gains `import_state`, `rows_expected` and `rows_rejected`. Before PR 5 a scan was imported whole or not at all, so a scan with rows is `complete` and one without is `summary`. No row is changed otherwise.

## 3. Run on a copy of the real database (2026-12-13; repeated after the review)

The source was the verified backup `addon-20261213-130333.db` (database version 20) and `history-20261213-130333.db` (meta only). Both were opened read-only (`immutable`).

Scratch copy: `<data>\work\p5\p5-posts.db`. Script: `claude-p5-migrate.py`. Report: `/mnt/project-files/phase0/pr5-migration22-real-copy.json`.

| | Before | After 21 + 22 | After importing the real saved file (×3) |
|---|---|---|---|
| Posts | 430 | 430 | 442 |
| Distinct old keys | 430 | 430 | 440 |
| Characters | 2 | 2 | 2 |
| Posts with an auction id | 323 | 323 | 333 |
| Collision rows | 0 | 0 | 0 |
| Distinct identities (key + ident) | — | 430 | 442 |
| Unresolved evidence | 0 | 0 | 0 |
| Collided posts | — | 0 | 4 |
| Indistinguishable posts (all identifying fields equal) | 0 | 0 | 4 (2 pairs) |
| Trusted auction ids | — | 5 | 6 |

Repeated with the review's code (report `/mnt/project-files/phase0/pr5-migration22-real-copy-v2.json`):
- the same counts as the first run; 0 of 430 rows changed;
- the saved file read in reverse order gives exactly the same posts (idents, ids, numbers, marks) and the same evidence count;
- the 4 collided posts are the 2 recovered same-second pairs; nothing is unrecoverable among the stored posts;
- scans: 109 `complete` (31,367,607 rows), 8 `summary` (3 aborted and 5 failed scans with no rows); none partial.

- **Rows changed by the migration:** 0 of 430. `id_match` was newly set and nothing else changed.
- **Marks on the old ids:** 318 `lifo` (another post of the character within 60 s) and 5 `legacy`.
  - So since PR 4, 318 of the 323 old ids no longer pair a post with its mail.
  - Those posts are paired by time, units and price.
- **The saved file** (WITCHKINGEVIL, `postLog` 442 entries):
  - It covers 2026-12-01 14:42 to 2026-12-13 14:29 UTC.
  - Its oldest entry is the first post in the database, so the 500-entry cap has not yet dropped anything not imported. It is at 442/500.
  - It has no `seq` (posts made before 2.6.0).
  - Two of its entries shared an old key with another entry: 2026-12-01 19:35 (item 4461, 2 × 224) and 2026-12-02 07:04 (item 15524 "of Fire Protection", 1 × 7200).
- **Import results:**
  - The first import added 12 posts: 10 newer than the backup, plus the 2 that the old key had dropped.
  - The two later imports added 0 posts, filled in 0 ids and added 0 evidence.

## 4. Losses that cannot be recovered, and uncertainties

- **Posts dropped by the old key whose log entry is gone.** They cannot be recovered.
  - Today none are known: the log still reaches back to the first post.
  - On other installations, any entry older than their `postLog` is lost for good.
- **The two recovered same-second pairs have nothing to tell them apart** (no deposit, no auction id, no number).
  - The log lists them twice, so they are stored as two posts.
  - Whether an old addon logged one post twice cannot be told. Both are flagged `collided`, and neither has an id.
- **Ids that may be swapped.** 318 old ids were given while another post was waiting within a minute (newest-first before 2.6.0). They stay stored but are not trusted. No correction is possible.
- **Fields missing from old posts.** Deposit, market state and commodity flag are missing on posts made before the addon recorded them. They are not invented.
- **This copy is the 13:03 backup.** Posts made after it were covered here only through the saved file. The live database is migrated by the app itself, at its next start after updating.

## 5. The other PR 5 workstreams: what they cannot recover

| Workstream | What it does now | What stays lost or uncertain |
|---|---|---|
| Sessions (A4-35) | A `resume` row (Price Broker 2.7.0), or any row within 5 min of a logout, continues the session | Before 2.7.0, a /reload is inferred only from the 5 min gap. A reload followed by more than 5 min of no gold change starts the next session at its first row, which undercounts that idle time. |
| AH / mailbox minutes (A4-36, review P1-15) | `ah_open` / `ah_close` / `mail_open` / `mail_close` rows (2.7.0). Time with a known close (close or logout row) is **observed** and never capped. A missing close (next row a login, resume or another open, or none) is **estimated**, ending at that row but at most 30 min after the open, and counted in `unknown_closes` | Nothing before 2.7.0 (shown as 0: unknown, not idle). This is time the window was open, not active economic time |
| Purchase source (A4-17) | `my_buys.buy_for` = flip / craft / list from the buyLog, filled in on old rows when their buyLog entry is read again | Purchases whose buyLog entry was already gone (more than 500 newer purchases) stay "Not recorded" and are still listed as flips |
| Packed format 2 (review P0-14, final) | Each chunk of `auctionChunks` holds 500 rows, so chunk i places its rows at (i-1)×500 onwards; a missing or unreadable chunk leaves a gap and the other rows keep their places. `auctionCount` (= rows kept, Scanner `Finish`) is the number expected: a scan is complete only when every place is filled. If places cannot be told for sure (a chunk of the wrong size, a chunk past the count, more rows than the count) the scan is `unplaced`: evidence only, no rows stored, not used; the file stays as the `-last.bad` copy. Damage is checked (structure and field count) even for scans already stored, so a damaged file never becomes a good copy | The rows of an `unplaced` scan are not kept in the database (only in the bad copy, which the next damaged file replaces) until a complete copy arrives. Real data: all 109 complete scans have rows = auctionCount |
| Truncation (A2-27, A5-12, A5-16, review P0-14) | Warnings when a full log starts after the newest import or a scan lost its rows; bad rows, scans and mails are skipped and counted; a cut file is salvaged. A scan read only in part is stored as `partial` (rows keep their place in the file) and filled from a later complete copy; only `complete` imports are used as a full picture (intra-hour timing, hidden flow, seller shares). A file counts as read only after its mails are stored; a damaged file is never a good copy and its source is never deleted | Entries that the addon dropped before an import cannot be rebuilt; the warning only says that it happened. A scan cut before its id cannot be told apart and is lost. A partial scan never filled within the intra-hour wait (`WAIT_FINAL_H`) is left out of that pass |
| Backtest order (A3-14) | Runs after the reserve prices; its models now carry today's calibration, as deployed | The floor is still today's, not the one of the replayed moment (PR 7) |
| Daily snapshot (review P1-16) | `kpi_snapshots`: the day's first published run, never changed, 400 days. Only the markets the run computed; each row names its run (`kpi_snapshot_runs`: start, compute and publish times, app version, every setting read at the start) and `available_at`; `at(..., as_of)` / `known_at` never return a row before it was published; written in a savepoint of the publish transaction | There are no snapshots before PR 5, and none are rebuilt: past days are never reconstructed with later data. The captured settings are the analysis parameters as the statistics process applied them at its start (a separate spawned process: a change in Settings during the run does not reach it); the data, the house and the code (only its version) are not captured, so they document the run but do not guarantee an identical rerun. `available_at` is availability in the app, not in Price Broker: the data file is written after the publish and the addon reads it at the next login or /reload; which version the addon really used is for the Decision Journal to record (not built). Size on the real market: about 21,000 items/day (pve_horde: 21,364 with a recommended price and ≥ 1 unit/day, backup 2026-12-13) |
