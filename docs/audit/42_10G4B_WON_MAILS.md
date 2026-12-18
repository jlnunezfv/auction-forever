# 42. 10G.4-B (1 of 2): won auction mails as purchase evidence

Status: **implementation PR, unmerged.** It merges only after an independent review and the
Product Owner's authorization of the exact SHA, and after 10G.4-A (report 40).

PO decision (18-12, decision 4): store the won auction mails as evidence of purchases with
migration 31, in a separate PR; keep their provenance; no duplicates when the same file is
imported again; check which historical mails are still in SavedVariables (the 42 found) and
recover the ones that can be imported with the same logic; link a mail to a purchase only when
unambiguous, otherwise keep it unlinked with a visible reason; never create purchases or change
budgets, limits or prices; test the upgrade from v30 with data, repeated import, second start,
and exact, ambiguous and missing matches.

Plan reference: `/mnt/project-files/phase0/pr10g4/PLAN_10G4_G2.md` §2.4 (gap A-1) and §4.

## 1. The gap

The Scanner reads every auction house mail into `mailResults`, including "Auction won"
invoices (`outcome = "won"`, Mail.lua: `invoiceType == "buyer"`). The app imported only
`ingame.MAIL_OUTCOMES = ("sold", "expired", "cancelled")`. Won mails were never stored and
never listed in the Scanner's acknowledgement (`AuctionForeverScanner_Imported.mails`), so:

* there was no second source for purchases: the only purchase record was Price Broker's own
  `buyLog` (`my_buys`), so a purchase it failed to log could not be detected;
* the 42 won mails of the real file (05-12 to 15-12, count from the 10G.4 plan) stayed whole in
  `AuctionForeverScanner.lua` until the 5,000-result cap.

## 2. What changes

| Part | Change |
|---|---|
| Schema | New table `my_won_mails` in addon.db (`dbfiles.ADDON_TABLES`). Primary key `(region, character, mail_key)`. Columns: mail time, house, realm, item id + suffix + name, quantity, gross (invoice bid), unit price, seller, **`source_sha256`, `source_path`** (the file the mail was first read from), `imported_at`, `link_state`, `link_reason`, `buy_id`, `candidates`, `checked_at`. |
| Migration 31 | Additive only: the table comes with the schema and starts empty. No existing row is changed. |
| `wonmails.py` (new) | `import_won` (store + provenance + dedupe), `relink` (link rule below), `recover` (one-time read of the historical files), `summary` (counts + unlinked list). |
| `ingame.check` | Collects the won mails of each file read with that file's SHA-256 and path; stores them after the other mails; relinks at every check (a purchase imported later may fit); runs `recover` once per database. `CheckResult` reports the new won mails. |
| `ingame._MailIndex` | Also knows the won mails, so a second read of a won mail by a Scanner before 1.7.0 goes to `my_mail_skipped`, as for other mails. |
| `scanner_note.collect` | The acknowledgement lists the stored won mails, so the Scanner may free them (Imported.lua is unchanged: it trims any listed key). |
| Sync & health | New "Won auction mails (purchase evidence)" block: total, period, linked / not linked, counts per reason, newest 50 unlinked mails with their reason; an *info* issue while any mail is unlinked. |
| Settings (tuning, group "work") | `won_mail_window_hours` (3.0) and `won_mail_price_tolerance` (1 copper). Not economic: they are left out of the pinned defaults digest and checked by value, like the 10G.2-D sync thresholds. |
| Methodology | Section 46 (and docs/methodology.md; 44 = G2, 45 = 10G.4-A). |

Nothing reads `my_won_mails` for a statistic, an export, a budget, a cost basis or a price. The
flag-off equivalence scenario lists it with the other additive history tables.

## 3. Link rule

A purchase **fits** a mail when all of these hold:

* same region; `my_buys.paper = 0` (a paper trade never fits);
* same item id and suffix;
* same character (case-insensitive), or the purchase has no character (typed by hand);
* same quantity;
* unit price within `won_mail_price_tolerance` copper of `gross / quantity`;
* bought within `won_mail_window_hours` of the mail's estimated time.

Because every link is decided again, a linked mail whose purchase was deleted or no longer
fits goes back to unlinked with `purchase_removed`. This matters because `my_buys.id` has no
AUTOINCREMENT, so a deleted purchase's id can be given to a new purchase. Only rows whose state,
reason, purchase or candidate count change are written.

The links are **decided again from scratch** at every check, from the mails and purchases
stored at that moment and with the current `won_mail_window_hours` / `won_mail_price_tolerance`
(PO 18-12). Which purchase a mail is linked to, or whether it is linked at all, therefore does
not depend on the order in which mails or purchases were imported: two compatible mails in one
file, or in two imports in either order, end the same way. The *reason* on an unlinked mail can
still reflect history: a mail that was linked and whose purchase was then deleted says
`purchase_removed`, while the same mail made ambiguous first says `no_purchase` once the
purchase is gone. The item and suffix of a mail are resolved when it is stored, so a mail stored
before its item name was known stays `item_unknown`. Links are refreshed at each in-game import;
Sync & health shows the state of the last one.

A mail is **linked** only when all of these hold:

* exactly one purchase fits it;
* that purchase fits no other mail;
* that purchase names its character.

A purchase typed by hand without a character could be anyone's, so it is never attributed. A
link is undone when a second mail that also fits arrives, or when the purchase is deleted or no
longer fits. Every other mail stays **unlinked** with one reason:

| Reason | Meaning |
|---|---|
| `one_purchase` | (linked) exactly one purchase fits this mail and no other mail |
| `no_purchase` | no purchase of this item by this character near the mail's time |
| `purchase_differs` | purchases of this item near this time, but none with the same quantity and unit price |
| `several_purchases` | several purchases fit this mail |
| `purchase_shared` | the one purchase that fits also fits another mail |
| `purchase_without_character` | the one purchase that fits was typed by hand without a character |
| `item_unknown` | the mail tells neither the item's link nor a known item name |
| `no_quantity_or_price` | the mail has no quantity or no price |
| `purchase_removed` | the purchase it was linked to was deleted or no longer fits it (kept while nothing else fits) |

The rule never picks "the closest" purchase: identical purchases with identical mails stay
unlinked (`several_purchases` / `purchase_shared`). That is deliberate: a wrong link would
attribute a mail to another purchase.

Expected limitation (to be measured on real data): a commodity bought in one click from
several sellers may arrive as several mails of part of the quantity, while the buy log holds
one purchase of the whole quantity. Those mails end as `purchase_differs`, not linked.

## 4. Provenance and duplicates

* `source_sha256` / `source_path` are those of the first file that held the mail. The same
  mail key read again from the same file or a later one adds nothing (`INSERT OR IGNORE` on
  the primary key, plus an in-memory set of stored keys).
* The Scanner's mail key is stable since 1.7.0 (`Mail.StableSignature`); identical purchases
  get distinct keys (`+` per identical mail), so they are kept apart.

## 5. Historical mails (recovery)

Won mails were never acknowledged, so the Scanner should still hold all of them. At the first
in-game import after the update, `wonmails.recover` reads, **once** (meta `won_mails_recovered`)
and read only:

* the Scanner's saved files the import already finds (`ingame.saved_variables_files`);
* the copies the app keeps in `data/addon-files` (up to 10 per account, plus the one `.bad`
  copy).

Their won mails go through `import_won` with the same logic; a file that cannot be read is
counted and skipped (it is not tried again: the recovery runs once). Scans already stored are
parsed without their auctions. Any error of the recovery is logged and never stops the import;
the recovery is then tried again at the next check. The provenance of a recovered mail is the file it was found in.

### 5.1 Real-data check

Evidence script (read only): `docs/audit/evidence/pr10g4b_won_mails_check.py --scanner <file>
[--scanner <copy> ...] --db <history.db>`. It opens the database with `immutable=1`, copies the
purchases and item names into a scratch database in a temporary folder and runs `import_won`
twice there (first import, repeated import).

The script opens the database read only with `mode=ro` (WAL included; `immutable=1` only as a
fallback) and resolves mail item names the way the app does (`items`, `game_items`,
`wowhead_names`, and the base name of a random-suffix item).

**Which file.** The Scanner writes two kinds of `AuctionForeverScanner.lua` under
`WTF\Account\<account>\`:

* one per character (`<account>\<realm id>\<character>\SavedVariables\`, about 108 bytes
  each, 8 on the PO's computer), holding only `AuctionForeverScannerCheck`, with no mail;
* one per account (`<account>\SavedVariables\`), holding `AuctionForeverScannerDB` with
  `mailResults`. This is the file the app imports, and the only one with won mails.

The count below was run on a **copy** of the account file, made read only in the container.
Nothing was written on the device. The count is evidence about the PO's data only; it is kept
apart from the migration 31 tests (§6), which use their own fixtures and never this file.

**Result on the PO's real data (18-12, 17:10 UTC).**

* Account Scanner file: 22,022,700 bytes, SHA-256
  `a29f3072c0459447082784afe00b5eb90a421ebc11a9257c886eb0710225adb6`.
* Purchases: the app's `addon.db` opened with `mode=ro`, WAL included. `my_buys` holds 5
  purchases, all from the Buy tab, none paper. These are the same 5 as at 08:05.
* Item names for the mails without an item link: from the real `history.db` (`items`,
  `wowhead_names`).
* Code: `wonmails` link logic of commit `064899a` (run first at 17:10 UTC on the working tree that
  became it, then again on the same copy after the commit: identical result), in a scratch
  database holding only those rows.

| Measure | Value |
|---|---|
| Mail results in the file | 531: 484 already-imported stubs, 3 sold, 2 expired, 42 won |
| Won mails | 42, 05-12 22:19 to 15-12 14:56 UTC, from 3 characters |
| Won mails without an item id | 2, resolved by name |
| First import: new | 42 |
| Repeated import: new | 0 |
| Stored | 42, 42 distinct keys |
| Linked (`one_purchase`) | **5**: each of the 5 Buy-tab purchases has exactly one won mail |
| Unlinked, `no_purchase` | **37** |
| Ambiguous (`several_purchases`, `purchase_shared`, `purchase_without_character`) | 0 |

Earlier counts gave the same 42 / 42 / 0 / 5 / 37:

* 08:05 UTC, copy SHA-256 `dc3dee7f…951c`, 523 mail results;
* the programme thread, copy of 07:00 UTC, `3bcb0a57…19dd2`, without a database.

**Reading.**

* Every historical won mail is still in the Scanner's file and is recovered with the same logic.
  A repeated import adds nothing.
* Every purchase of the Buy tab is confirmed by exactly one mail. The match is on item, suffix,
  quantity, unit price (±1 copper), character and a 3-hour window.
* 37 won mails have no link to a purchase of the journal's Buy log. Their purchase channel is not
  proven (PO record 18-12-2026): the standard auction house window, another addon and a lost Buy
  record look the same. Among them are 12 identical bags on one day and 8 gear items on another.
  * The buy log covers only Buy-tab purchases. The won mails are the only record of the others.
  * This is the independent detector the 10G.4 plan asked for (criterion C4).
* An earlier check by the programme thread (copy of 07:00 UTC, SHA-256 `3bcb0a57…19dd2`, no
  database) gave the same 42 / 42 / 0 counts.

## 6. Tests

`downloader/tests/test_won_mails.py`:

| Test | Covers |
|---|---|
| `test_table_lives_in_addon_db_and_migration_31_is_registered` | table placement, no migration gap |
| `test_upgrade_from_v30_keeps_every_existing_row` | a v30 database with purchases and results: migration 31 runs, every other table's content hash unchanged; second start runs nothing |
| `test_exact_match_links_and_changes_no_purchase` | exact match linked, provenance stored, no other table changed |
| `test_ambiguous_and_missing_matches_stay_unlinked_with_a_reason` | several purchases, one purchase for two identical mails, no purchase, purchase differs, paper trade ignored; no other table changed |
| `test_a_purchase_imported_later_links_and_a_second_purchase_makes_it_ambiguous` | relink after a later buy-log import; a second identical purchase undoes the link (`several_purchases`) |
| `test_two_compatible_mails_end_the_same_whatever_the_import_order` | two compatible mails together, A then B, B then A: identical result, both `purchase_shared`, none linked |
| `test_a_purchase_typed_by_hand_without_character_is_never_attributed` | `purchase_without_character`; with a second purchase, `several_purchases` |
| `test_removed_purchase` | `purchase_removed` |
| `test_a_reused_purchase_id_never_keeps_the_link` | a deleted purchase's id given to a purchase that does not fit: `purchase_removed`, no stale link |
| `test_a_suffix_mismatch_is_reported_as_differs` | same item, other suffix: `purchase_differs` |
| `test_repeated_import_and_provenance_of_the_first_file` | repeated import adds nothing; provenance stays the first file; other outcomes / regions ignored |
| `test_scanner_acknowledgement_lists_won_mails` | the Scanner is told it may free them |
| `test_check_imports_won_mails_once_across_restarts_and_recovers_copies` | full `ingame.check`: file import, recovery from a kept copy (provenance = the copy), second start with a changed file adds nothing, Sync & health block and issue |

Existing tests updated: migration lists end at 31; `test_scanner_note` now expects the won mail
to be acknowledged (it asserted the old behaviour, "the won mail is never imported"); the
pinned defaults test lists the two new settings by value; flag-off scenario skips the new table.

App suite: 1,299 passed, 13 skipped (local, after merging main); ruff and mypy clean.

## 7. Independent review

Review of 903d79f by a fresh agent: `/mnt/project-files/phase0/pr10g4/reviews/pr144_review.md`.
0 P0, 1 P1, 10 P2.

| Finding | Resolution |
|---|---|
| P1-1 a link survived when its purchase was deleted and the id reused | fixed: every link is now decided again from scratch against the purchases' content (`_fits`); test `test_a_reused_purchase_id_never_keeps_the_link` |
| P2-1 recovery parsed every scan's auctions | fixed: scans already stored are parsed without auctions |
| P2-2 recovery errors not contained | fixed: any exception is logged, the import goes on, the recovery is retried next check |
| P2-3 unreadable kept copies never retried | kept as is (documented in §5): the recovery is one-time by design |
| P2-4 `purchase_removed` overwritten | fixed: kept while nothing fits |
| P2-5 writes on every check | fixed: only changed rows are written |
| P2-6 dead `in_tx` parameter | removed |
| P2-7 truthset `second_reads_kept_apart` counted won second reads | fixed: won keys excluded |
| P2-8 suffix mismatch reported as `no_purchase` | fixed: `purchase_differs`; test added |
| P2-9 evidence script: WAL ignored, report pending | documented (§5.1); real-data result pending |
| P2-10 provenance path of a kept copy may later be deleted | accepted: the SHA-256 identifies the content |

Second review, after the order-independent rework (`064899a`, reviews/pr144_review2.md): 0 P0,
0 P1, 8 P2. Six orders of three identical mails and two purchases, and of two mails and one
purchase, end identically; a hand-typed purchase (empty or NULL character) is never linked.

| Finding | Outcome |
|---|---|
| P2-1 the reason (not the link) on an unlinked mail can reflect history | documented (§3) |
| P2-2 stale docstring and `checked_at` comment | fixed |
| P2-3 methodology: "typed by hand", missing reason, "3 h hours" | fixed |
| P2-4 test table and P1-1 note out of date | fixed |
| P2-5 real-data recount not pinned to a commit | re-run after `064899a`, same result; commit named (§5.1) |
| P2-6 `purchase_differs` text omits the suffix | fixed |
| P2-7 item resolved only when the mail is stored | documented (§3) |
| P2-8 links follow the current settings, refreshed at each import | documented (§3, docstring, methodology) |

## 8. Not in this PR

* No addon change, no version bump.
* Build identity in the addons and the journal ack-load record: second 10G.4-B PR.
* Using won mails in accounting or in the 10G.4-A week report: a later decision; report 40 may
  read `my_won_mails` as a detector once both are merged.
