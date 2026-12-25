# The recommendation journal (rec_journal) and window exports

Status: analysis written **before** the fix (product owner request of 24-12-2026), then the fix
(branch `claude/eco-rec-journal`, draft PR). ⚠ Economic/data change: it changes which rows the
app records in `rec_journal`; it needs a specific independent review. It changes no price, no
statistic and no byte of `Data.lua`.

## 1. The problem

Every export of the **window** (the Send buttons, the automatic list synchronisation of
`listsync.py`, and the last export when the app quits) opens a **read-only** connection
(`dbfiles.connect_ro`) and calls `broker_export.export`. After `Data.lua` is written, `export`
calls `broker_export.journal`, which writes `rec_journal` in `dbtx.addon_tx`. On the read-only
connection that write fails:

```
WARNING auction_forever.broker_export: The recommendation journal could not be written:
attempt to write a readonly database
```

The warning is caught (the prices did reach the addon), so `Data.lua` is correct and the
export is reported as a success, but **no window export has ever written a journal row**.

Reproduced on 24-12-2026, fictitious database (`tests/test_broker_export.make_db`), item
2589 listed (`my_listed_units = 3`, `rec_price = 990`, `rec_prob_8h = 0.8`):

| Branch | Path | Layout | Data.lua | rec_journal rows |
|---|---|---|---|---|
| `main` beec461 | `connect_ro` + `broker_export.export` (= `SettingsPage._export_job`) | split (addon.db apart) | written | **0** + the warning |
| `main` beec461 | same | not split (one history.db) | written | **0** + the warning |
| `claude/ux-phase1-integration` bbc276e | `listexport.work_for` (N-06) | split | written (`ok, "written"`) | **0** + the warning |
| `claude/ux-phase1-integration` bbc276e | same | not split | written | **0** + the warning |

The integration SHA is the one of the analysis (24-12-2026); the integration branch is now
`d4136af` and the fix applies and passes there too (independent review 1).

The export after a download (`statsjob.run` → `broker_export.export_after_download`) uses the
statistics job's own read-write connection (`HistoryDB.conn`), so it **does** write the journal.

## 2. Since when

* `rec_journal` and `broker_export.journal` were added in **d10e065** (PR #51 "Broker review:
  all 5 phases", 2026-12-05 11:31 +0100; `git log -S"def journal(" -- broker_export.py`).
* The window export already used `dbfiles.connect_ro` then: it was introduced in **828d5c1**
  (PR #16 "One addon reader, more CI checks, ...", 2026-12-02 10:49 +0100;
  `git log -S"connect_ro" -- gui/page_settings.py`). The journal call was added to an export
  that was already read-only.

So the bug exists **since the journal exists (05-12-2026)**: the window exports never wrote a
row. It became more frequent with **d17f86a** (C1, report 45, 2026-12-20): since then every
saved change of a list or setting exports from the window, and an export of the statistics job
whose settings became older during its run is left out (`listsync.StaleExport`) and replaced by
a window export.

## 3. The two journals

| | Recommendation journal (T3) | Decision Journal (PR 6 / PR 8) |
|---|---|---|
| Written by | the app, at each export (`broker_export.journal`) | the addon Price Broker Forever 2.8.0+ (`Journal.lua`, in its SavedVariables), imported by the app (`decisionjournal.import_journal`, addon import, read-write connection) |
| Table(s) | `rec_journal` (addon.db; history.db when not split) | `dj_decision`, `dj_execution`, `dj_opportunity`, `dj_gap`, `dj_install`, `dj_conflict` (addon.db) |
| One row is | the app's advice for one item and market **at one data time** (`at` = `item_kpis.computed_at`): `rec_price`, `rec_prob_8h`, `price_8h`, `sell_floor`, `min_now`, `p50`, `sell_when`, `flip_ok` | one decision taken in the game: the recommendation as observed when it was shown, what you did (POST / OVERRIDE / VENDOR / DISENCHANT, inferred WAIT / NONE, UNRESOLVED), the post call's result, data and settings provenance; execution records later |
| Items covered | items held, listed, posted in the last 30 days or that may flip | every opportunity looked at in the addon's tab |
| Key / idempotency | `(region, market, at, item_id, suffix)`, `INSERT OR IGNORE`: one row per item and data time, the first export of a data time wins | record id; a record already stored is skipped; conflicts kept apart |
| Link to a post | heuristic: the newest row of the item in the 24 h before the post, price within 2 % (`ownresults.JOURNAL_MATCH`) | explicit (`my_posts.decision_id`) or recovered |
| Kept | `rec_journal_days` (90 days, Settings) | its own rules (`decisionjournal.py`), not `rec_journal_days` |
| Role | legacy, exploratory evidence (report 26) | primary evidence for 10G readiness, outcomes (PR 9), accounting |

**The Decision Journal is not affected by this bug**: its rows come from the addon and are
written by the addon import on a read-write connection. The export only *reads* it
(`decisionjournal.provenance`, `market_provenance`, `ack_ranges` → `prov`, `journalAck` in
`Data.lua`), which works on a read-only connection.

## 4. What information is missing

A journal row records what the app advised at a data time. Rows are keyed by the data time, so
an export of the window between two statistics runs repeats the data time of the statistics
job's export; it would add a row only where that export wrote none. What was **not recorded**
since 05-12-2026:

1. **Items that entered the journal's set after the statistics job's export**, with the same
   statistics: items bought, received or posted after it (an addon import updates
   `my_inventory` and `my_posts`, and the next window export reads them). The advice the addon
   showed for them until the next statistics run was never recorded.
2. **Whole data times**, when the statistics job did not export them and the window did: the
   statistics job's export left out because the settings changed during its run (C1,
   `StaleExport`, since 20-12-2026), or failed for another reason (the window's next export is
   then the only one for that data time).
3. **Exports when the app quits** (`export_now`) and **list-sync exports**: the same as 1 and 2.

What is **not** missing: every data time exported by the statistics job (after each download)
has its rows for the items in the set at that moment. Exports made with the journal off
(`rec_journal` setting) record nothing by design.

The lost rows **cannot be rebuilt**: `item_kpis` keeps only the newest statistics, and the set
of items held or posted at a past moment is not kept as it was. The daily point-in-time
snapshot (`kpi_snapshots`, PR 5) holds only the first run of each day and is a different record;
it must not be used to fill `rec_journal`. This fix does **not** rebuild
or invent any past row; only exports after it are recorded.

How much is missing in the product owner's data is **not measured here** (only fictitious data
is used). In his backup report 26 found `rec_journal` from 05-12 and 87 of 430 posts with a row
in the 24 h before; this bug may explain part of the posts without a row, together with the
item set (only held, listed, posted or flip items) and the 24 h link window. It is not claimed
as the cause.

## 5. What reads rec_journal (can be affected)

| Reader | What it shows | Effect of the missing rows |
|---|---|---|
| `ownresults.journal_promises` → `write_promised` (statistics job) → `kpi_checks` kind `promised`, part **"8h journal"** | "Promised vs achieved" (My auctions > Selling results, Checks tile, App accuracy card `promised`, `checks_guide.promised`) | fewer posts in the "8h journal" row (only posts with a row in the 24 h before at the same price); its promised chance is the mean over a selected subset |
| `readiness10g.legacy_funnel` (`_rec_row`) | Readiness report, legacy family `legacy_rec_journal` (exploratory only, report 26) | the step "a rec_journal row in the 24 h before" drops posts; fewer legacy observations |
| `readiness10g.planning_projection` | `exact_rec_journal_proxy`, `posts_covered_by_rec_journal`, `weeks_covered_by_rec_journal` | coverage looks lower than an export of every advice would give |
| `validationcenter.data_stamp` | fingerprint that marks a stored readiness result as stale | counts change when rows are added (after the fix, a window export can make a result "stale": correct) |
| Methodology text (section of the recommendation journal) | "every export to Price Broker stores the recommended price" | was not true for window exports |

No price, statistic, budget, flip or `Data.lua` value reads `rec_journal`.

## 6. The fix

1. `export` reads the journal rows **in its read transaction**, the same snapshot as
   `Data.lua` (before: a separate read after the write, possibly of newer statistics). The rows
   are what the file was made from.
2. Only after `Data.lua` was replaced (the commit guard of `listsync` passed and recorded the
   stamp) and the publication was recorded, the rows are written in **their own short write
   transaction** (`dbtx.addon_tx`: addon.db's lock only when split; history.db's when not). On
   a read-only connection a short-lived read-write connection to the same database is opened for
   it (the same pattern as `synchealth.record_publication`), waiting at most
   `JOURNAL_WAIT_SECONDS` (10 s; these exports run in a worker thread). The last export when
   the app quits (`SettingsPage.export_now`) runs on the **window's thread**, so it waits at
   most `JOURNAL_WAIT_AT_QUIT_SECONDS` (1 s): a busy database cannot freeze the window for
   longer; the miss is logged ("could not be recorded (waited at most 1 s) ... The next export
   of the same data time records it"), kept in the status file and completed by the next export
   of the same data time (point 3). Both are technical timeouts, not behaviour choices, so they
   are constants (`broker_export.py`) and not settings; the methodology text names them.
3. **No duplicates**: the key `(region, market, at, item_id, suffix)` with `INSERT OR IGNORE`;
   `at` is the data time of the statistics, so exporting the same statistics again (window,
   list sync, quit) adds nothing; a failed journal write is completed by the next export of the
   same data time. The count returned is the rows actually added.
4. **The export never fails because of the journal**: any error of the journal (read or write)
   is caught after the export succeeded (database and disk errors as such; any other error is a
   bug and is logged with its traceback, still without failing the export). `ExportResult` carries `journal_rows` (rows added,
   None when the journal is off or was not written) and `journal_error`; the log says "Data.lua
   was written" and, apart, whether the journal was recorded; the status file
   (`price-broker-export.json`) keeps both, and the window's status line adds, only on a journal
   failure, "The prices reached the addon, but the recommendation journal was not recorded:
   ...".
5. Nothing is journalled when `Data.lua` was not written: no statistics, a check failed, a
   newer file there (`StaleExport`), a write error.
6. **Preview** (N-05, on the integration branch): `broker_export.export` refuses at its start
   (`Disabled in preview`), before anything is read or written. Decision: in preview **the
   journal is not written at all**, because no advice reached the addon (the journal records
   what the app told the addon). A test (skipped on `main`, which has no preview module) checks
   that no row is written in preview, including the database inside the copy.
7. `Data.lua` is byte-identical: `collect` and `to_lua` are unchanged; a test compares the file
   written with the journal on and off and from read-only and read-write connections.

Not changed: the item set, the columns, the retention, the stamp and stale-export rules, the
Decision Journal, `listsync.py`, the pages.
