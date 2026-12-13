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
  - A post with the **same number** but another listing time, deposit, suffix or auction id is **another post**: it gets `.1`, `.2`, and so on.
- **When a logged post is matched to a stored post:**

| Logged post vs stored posts of the key | Result |
|---|---|
| Identical (suffix, listing time, deposit, auction id, post number) | Nothing changes |
| Exactly one stored post can be it, and that post lacks the id or number | The id or number is filled in |
| Exactly one stored post can be it, and that post knows more | Nothing changes |
| Several stored posts can be it | Kept whole as evidence in `my_post_collisions` ("identity uncertain"), never as a post |
| No stored post can be it | A new post |

Each import matches a stored post at most once, so a file read again is idempotent, whatever order its entries come in.

Tests (`downloader/tests/test_auction_ids.py`) cover:
- two characters with the same number;
- a restored backup (same number with another id or deposit);
- three old posts of one key with different ids from three files, read again in another order;
- a late id, both filled in (one candidate) and uncertain (several candidates);
- migration 22 on a database as PR 4 left it.

## 2. Migration 22

1. `my_posts` is copied into the new table, every column unchanged. The ident is `s<seq>.0`, or `n.0` when there is no number.
2. The copy is counted against the original. Only when the counts match is the old table dropped and the new one renamed.
3. Every post that PR 4 kept in `my_post_collisions` becomes a post, built from all of its saved fields. The collision row stays, marked `reconciled = 1`.
4. Rows marked "identity uncertain" stay as evidence only.
5. `collided` is recounted as the other posts of the key plus the unresolved evidence. An auction id is not trusted on a collided post without a post number.
6. The counts are stored in `meta.posts_v22_report`.

## 3. Run on a copy of the real database (2026-12-13)

The source was the verified backup `addon-20261213-130333.db` (database version 20) and `history-20261213-130333.db` (meta only). Both were opened read-only (`immutable`).

Scratch copy: `<data>\work\p5\p5-posts.db`. Script: `claude-p5-migrate.py`. Report: `/mnt/project-files/phase0/pr5-migration22-real-copy.json`.

| | Before | After 21 + 22 | After importing the real saved file (×3) |
|---|---|---|---|
| Posts | 430 | 430 | 442 |
| Distinct old keys | 430 | 430 | 440 |
| Characters | 2 | 2 | 2 |
| Posts with an auction id | 323 | 323 | 333 |
| Collision rows | 0 | 0 | 0 |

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
| AH / mailbox minutes (A4-36) | `ah_open` / `ah_close` / `mail_open` / `mail_close` rows (2.7.0); a missing close ends at the next login, logout or resume, capped at 30 min | Nothing before 2.7.0 (shown as 0: unknown, not idle) |
| Purchase source (A4-17) | `my_buys.buy_for` = flip / craft / list from the buyLog, filled in on old rows when their buyLog entry is read again | Purchases whose buyLog entry was already gone (more than 500 newer purchases) stay "Not recorded" and are still listed as flips |
| Truncation (A2-27, A5-12, A5-16) | Warnings when a full log starts after the newest import or a scan lost its rows; bad rows, scans and mails are skipped and counted; a cut file is salvaged | Entries that the addon dropped before an import cannot be rebuilt; the warning only says that it happened |
| Backtest order (A3-14) | Runs after the reserve prices; its models now carry today's calibration, as deployed | The floor is still today's, not the one of the replayed moment (PR 7) |
| Daily snapshot | `kpi_snapshots`: the day's first published run, never changed, 400 days | There are no snapshots before PR 5, and none are rebuilt: past days are never reconstructed with later data. Size on the real market: about 21,000 items/day (pve_horde: 21,364 with a recommended price and ≥ 1 unit/day, backup 2026-12-13) |
