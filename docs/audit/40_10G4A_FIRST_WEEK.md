# 40 — 10G.4-A: the first week of real use (operational acceptance reading)

## Status

- Engineering proposal by Claude. Not reviewed or accepted until the independent review and the Product Owner say so.
- Code: `downloader/auction_forever/opsacceptance.py` (read only), the card "First week of real use" on Data & health > Sync & health, the CLI `python -m auction_forever.opsacceptance`, tests `downloader/tests/test_opsacceptance.py`, methodology section 45.
- No migration, no addon change, no change to pricing, calibration, objective, posting, buying, scanning, receipts or acknowledgements.
- Plan: `PLAN_10G4_G2.md` (PO decision 18-12-2026 07:13, decision 3). The PO approved the order: 10G.4-A and G2 in parallel, then 10G.4-B, then the day-7 reading, then 10G.3 (journal v3) before 10G.5.

## 1. The question and the window

For every record the addons make during normal play, the report answers:
- was it saved;
- did it reach the app;
- was it stored once, unchanged;
- did the game get its acknowledgement back;
- where the result is unknown, why.

**Baseline cut-off:** `BASELINE_CUTOFF = 1797578047` = **18-12-2026 07:14:07 UTC**, the merge of PR 140 (main `d6a86699`), which published Price Broker 2.12.0 and Scanner 1.10.0. Everything the game files held up to that instant is the baseline. The week runs from the cut-off for 7 days (`WINDOW_DAYS`).

**Release combination of the week:** app 2.0.535, Price Broker 2.12.0, Scanner 1.10.0 (report 38).

## 2. The read-only baseline

**Inputs:** copies made on 18-12-2026 at about 07:00 UTC of the PO's files. They were read from the device folders granted read-only; nothing was written there.

| File | sha256 |
|---|---|
| `PriceBrokerForever.lua` | `77bcfe2f18f3ae53db17aa4da37190d0e633dd49b269819e399f18bd367b88fe` |
| `AuctionForeverScanner.lua` | `3bcb0a57d793198d7378bb796c849fce7a2ff87779e686bf08a3704794619dd2` |
| `PriceBrokerForever_Data/Data.lua` (generatedAt 1797577135, 06:58:55 UTC) | `2cd176d4e12c770ec57056f441291627475ea4bdd30d0fe27a2381d0111471b3` |

The app database was not read: no copy of it was available. So every criterion that needs it (C1, C2, C3, C4) is "not evaluable" in the baseline.

**Result** (report `docs/audit/evidence/10g4_baseline_20261218.json`, report_sha256 `5817bb4217bbed3f63fb2691a2ed6097f121c2a2be067bb17247846046d0518e`, identical in two runs; the hash covers the window, the input hashes, every state, the criteria and the baseline block):

| Measure | Value | Rule (how it is counted) |
|---|---|---|
| Decision Journal records in the game ring | **423** (36 decisions v1, 266 decisions v2, 36 executions E1, 85 executions E2) | every ring line that reads (`decisionjournal.parse` / `parse_exec`); 0 did not read |
| …acknowledged in the Data.lua read | **423** | the record's seq is in `journalAck[install][session]` |
| Pending / lost as detected / duplicates / conflicts | 0 / 0 / 0 / 0 | §3 |
| Sessions with journal records or acknowledgements | 32 | session ids start with the hex time of the load |
| Decisions sent to the auction house | **118** (111 posts, as recommended or overridden; 7 vendor sales) | decision records with dispatch `sent`: 111 POST/OVERRIDE + 7 VENDOR |
| …execution status by the app's rule | **115 confirmed, 2 unknown, 1 reversed** | `decisionjournal.exec_status`: records that disagree make the status unknown (never the better of them); a confirmed vendor sale bought back is reversed. Every one of the 118 has at least one `confirmed` record; for 2 a later `unknown` record disagrees, and 1 was bought back. |
| Scanner scans kept | 100: **96 complete and acknowledged** (`rowsImported`), **4 aborted** | all 4 with the Scanner's reason "The auction house was closed during the scan." |
| Scanner mail results kept | 523: 298 sold, 182 expired, 1 cancelled, all acknowledged; **42 won, not imported** | `imported` flag; won mails 05-12-2026 22:19 to 15-12-2026 14:56 UTC |
| Not recorded by design | 1 overflow line `unsupported:DISENCHANT` covering **48** disenchant captures (one session); 1 journal interruption (journal switched off once) | overflow lines and `interruptions` |

**Correction.** The plan of 18-12 (`PLAN_10G4_G2.md` §0) and the PO's decision of 07:13 named "117 posts with a confirmed execution". The reproducible figures are: **118** decisions sent (111 POST/OVERRIDE, 7 VENDOR); by the app's own status rule **115 confirmed, 2 unknown, 1 reversed**. The 117 was a manual count that this code does not reproduce. It is replaced by these figures, and the 2 unknown and 1 reversed are named results (C5), not losses. The plan also said "1 overflow line"; that line counts 48 captures.

### 2.1 How to reproduce every count (read only)

```
cd downloader
python -m auction_forever.opsacceptance --baseline \
  --pbf    <copy of PriceBrokerForever.lua> \
  --scanner <copy of AuctionForeverScanner.lua> \
  --data   <copy of PriceBrokerForever_Data/Data.lua> \
  --out baseline.json
```

- Run it on copies, never on the files the game writes. The command reads the three files, writes only `--out`, and prints `report_sha256` plus the criteria states.
- The input hashes in the output are the sha256 of the files' bytes: compare them with the table above.
- Field by field: `baseline.*` gives the table, `game.journal`, `game.scanner` and `game.mails` give each state with its denominator, and `detectors` gives the rule of each one.
- The week: the same command without `--baseline`, with `--since 1797578047` (default) and `--until`, and `--db <history file of a copy of the app database>` to add the app's side. The history file and its addon and stats files (next to it, `addon.db`/`stats.db` or `addon-<time>.db`/`stats-<time>.db` for a backup) are opened read-only (`mode=ro`); a copy whose split files are missing is refused (§7).

## 3. States and detectors

| State | Definition |
|---|---|
| Acknowledged | the record's seq is in the Data.lua's `journalAck` for its install and session |
| Pending | in the game ring, not acknowledged; its age is measured at the Data.lua's `generatedAt`. Over 3 h (Sync & health's receipt limit): pending too long |
| Lost (detected) | a seq missing inside a session, neither in the ring nor acknowledged, while a later seq exists; or an app `dj_gap` with cause `unknown`, unresolved |
| Lost with a counted cause | a missing seq covered by an overflow line of its session (`full`, `serialize`, `capture`). Folded lines have no session and cover no particular seq (see below). |
| Not recorded by design | overflow `unsupported:*` (a capture the client cannot attribute) and journal interruptions (journal off) |
| Duplicate / conflict | the same id twice with the same content / with another content (`dj_conflict` in the app) |
| Unknown result | (each with its cause in `sent.not_confirmed_by_cause`: in the baseline the 2 unknown are "confirmed, then an ambiguous buyback record disagrees", the 1 reversed is "confirmed, then bought back") a sent decision whose status by the app's rule (`decisionjournal.exec_status`, reproduced by `opsacceptance.exec_class` and tested against it) is not confirmed: awaiting evidence, unknown (records disagree), failed, reversed; a scan aborted or failed, with the Scanner's reason |

What each detector measures, and what it cannot see (`opsacceptance.DETECTORS`):

| Detector | Measures | Blind to |
|---|---|---|
| journal_seq_gap | a missing seq inside a session | records lost after the last seq of a session (a crash before the save, I-2); sessions never saved |
| journal_overflow | records the addon could not write, with a cause | nothing the addon did not count |
| journal_duplicate | the same id twice; another content under an id | a copy under another id (ids are unique by construction) |
| journal_pending | not acknowledged, with its age | whether the game loaded the acknowledgement (I-1); without the database, imported-but-not-published vs not-imported |
| execution_unknown | sent decisions without a confirmation | game side: decisions already released from the ring (the app side covers them) |
| scan_state | each kept scan: acknowledged, waiting, aborted/failed with reason | scans the Scanner no longer keeps (newest 100) |
| mail_state | each kept mail: acknowledged, waiting, won not imported | mails never read (mailbox not opened) |
| own_auction_without_post (app) | an own auction in a scan with no Price Broker post of the same character, item, stack, unit price in the 48 h before it (+15 min) | posts made with another addon or the default UI look the same: listed with examples, never counted as a journal loss (C1); in C4 they count until explained, so C4 can fail on them and the PO decides whether the explanation holds |
| sale_without_post (app) | a sold mail whose latest reconciliation is `unknown` | sales of auctions posted outside Price Broker |
| purchase_without_buy_record | a won mail with no Buy record | not measured until A-1 (10G.4-B) |
| tev_receipt (app) | Test Center stages 4-7 | see Sync & health (report 33) |

Two more rules:
- **Only this file's installs.** Data.lua is shared by every game account; its acknowledgements of other installs are ignored for this file (they would look like gaps). The Sync & health card reads every account's saved file, one report each.
- **Folded or unreadable overflow lines** (`*|0|0|n|folded`, after 500 lines) have no session or window. They are counted apart (`overflow_window_unknown`), and while any exists a missing seq cannot be told from a lost record: C1 is then not evaluable.

## 4. The 42 won mails are not journal losses

- The 42 won mails are purchase results the Scanner read. The app does not import them yet (`ingame.MAIL_OUTCOMES` = sold, expired, cancelled), so the Scanner never frees them. They are counted as `won_not_imported_by_design`, in the mail family.
- They are **not** evidence that a journal record is missing. The Decision Journal records sell-side decisions (post, vendor, disenchant, wait). Purchases are in the Buy log, not in the journal.
- A journal record is shown to be missing only by the journal's own sequence numbers (§3, journal_seq_gap). In the baseline there are **0** such cases.
- Linking a won mail to a purchase is 10G.4-B's first PR (migration 31). Until it is deployed, "purchase without a buy record" is **not measured**: it is neither a pass nor a fail.

## 5. Criteria C1-C7: today, missing evidence, day 7

The criteria are fixed by the approved plan and are not app settings: a reader cannot relax them. Each one reads pass, fail, not evaluable (the evidence it needs is missing) or not enough data. **A criterion is never a pass without every piece of evidence its rule needs** (the list is in `needs`), and an empty window is "not enough data". The report never says "accepted". The baseline's criteria describe the history up to the cut-off; they are not the week's reading.

| # | Rule | Baseline today | Evidence missing today | Day 7 (25-12-2026 07:14 UTC) |
|---|---|---|---|---|
| C1 | 0 journal or tev records lost as detected (each session and seq counted once, game and app sides joined) | **not evaluable**; game side: 0 lost | database copy (`dj_gap`, `tc_event` seq gaps); records lost after a session's last seq (I-2) can never be seen | game files + database copy |
| C2 | 0 unresolved conflicts, 0 records stored twice | **not evaluable**; game side: 0 | database copy (`dj_conflict`) | game files + database copy |
| C3 | ≥ 95 % imported within 24 h (denominator: records imported + ring records never imported and older than 24 h); every imported record acknowledged 3 h after its import; nothing pending over 3 h; Test Center stage 7 for every run imported in the window | **not evaluable**; game side: 0 pending over 3 h | database copy with its journal and Test Center tables; the game recording which journalAck it loaded (I-1, 10G.4-B): until I-1 is published C3 cannot pass | measured with the database copy; not evaluable until I-1 is deployed |
| C4 | own auctions in scans have a post (or an explanation); sold mails pair with a post (none unpaired or not reconciled) | **not evaluable** | database copy; purchases need A-1 (10G.4-B): until A-1 is published C4 cannot pass | own auctions and sold mails measured; not evaluable until A-1 is deployed |
| C5 | every unknown result, aborted scan and overflow has a cause | **pass** (history): 4 aborted scans with reason; 2 unknown and 1 reversed executions, named; 0 unreadable records or lines | – | re-measured |
| C6 | no pricing, posting, buying or scanning change in the week | **not evaluable from data** | the list of PRs merged in the week and their golden tests | checked on the code: list of merges |
| C7 | ≥ 3 play sessions and ≥ 30 journal decisions in the week | **pass** (history): 32 sessions, 302 decisions | – | re-measured for the week only (game ring and app joined, so records released from the ring still count); below the threshold reads "not enough data" |

## 6. Since when each instrument has data

| Instrument | Since | Used by |
|---|---|---|
| Journal ring, ids, overflow | journal activation 13-12-2026 18:46:58 UTC (`activatedAt`) | C1, C2, C5, C7 |
| journalAck in Data.lua | journal activation | C1, C3 |
| Test Center evidence + receipt v2 | first load of Price Broker 2.11.0 | C1, C3 |
| Scanner scans + note | always | C5 |
| Scanner sold/expired/cancelled mails + note | always | C4, C5 |
| Won mails as purchase evidence (A-1) | **not yet** (10G.4-B, PR 1) | C4 purchases |
| Build identity in the addons (A-2) | **not yet** (10G.4-B, PR 2) | which build made each record |
| Game records the journalAck it loaded (I-1) | **not yet** (10G.4-B, PR 2) | C3 journal stage 7 |

- `opsacceptance.instruments_since(snap, deployed)` takes the deployment times of the 10G.4-B instruments once they are published.
- A criterion part that needs an instrument that is not yet there says so (`instruments_missing`). It is never a pass.

## 7. The day-7 reading (step 4 of the plan)

1. Close the game first, then copy the three game files together, and the app database, on 25-12-2026 after 07:14 UTC. Settings > Back up now gives a verified copy as three files, `history-<time>.db`, `addon-<time>.db` and `stats-<time>.db`; keep them together in one folder. Prefer that backup: a hand copy of the live `history.db`, `addon.db` and `stats.db` is only safe with the app closed, because records still in their `-wal` files would be missing. Opening a copy read-only may create empty `-wal`/`-shm` files next to it; the data is unchanged. The CLI does not check the backup's `check-<time>.json`: use a backup the app reported as verified.
2. Run the CLI with `--db <folder>/history-<time>.db` and `--until 1798182847` (cut-off + 7 days). The CLI opens the history file read-only and attaches its addon and stats files read-only; it refuses a copy where any file the history file says was split from it (addon or stats) is missing; the names must keep the same suffix (`history-X.db` with `addon-X.db` and `stats-X.db`). The app's side is limited to the saved file's own installs (journal and Test Center); scans, own auctions and mails are the region's.
3. Record the input hashes and `report_sha256`, and list the PRs merged in the week (C6).
4. Send it to independent review, then to the PO. Only the PO can decide the operational acceptance of the Decision Journal for record version 2 (the approval manifest that `readiness10g` requires).

## 8. Limits

- "Saved" is inferred: the addon cannot read its own file. A record exists for the report only once a save wrote it.
- A crash before a save loses records that no sequence number reveals (I-2). The independent detectors are the only check.
- The import time of a record is compared with the record's own time. That is an upper bound of save-to-import, because the save time is not recorded.
- The own-auction detector cannot tell a lost post record from a post made with another addon. It counts each auction once (by auction id, else seller, item, stack and price), with the number seen as its denominator.
- Two sources of false "lost" are known and must be checked by hand when a gap appears: a capture dropped by a /reload before its record was written, and a Data.lua older than the one the game loaded (its acknowledgements are behind).
- On day 7 records released from the ring are only in the app's database: without the database copy the game side alone undercounts the week.
- CLI guards: `--baseline` refuses `--db`, `--since` and `--until`; `--out` may not be an input; `--until` defaults to the cut-off + 7 days; the database path is passed as a proper file URI, read-only.
