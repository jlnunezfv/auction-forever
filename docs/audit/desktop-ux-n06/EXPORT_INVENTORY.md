# UX N-06: inventory of every Data.lua export path (before the extraction)

Plan reference: `docs/audit/desktop-ux/25_PLAN_IMPLEMENTACION.md` §0 (protected symbols),
§1.3 ("Export outside the GUI (N-06)") and §12 (D-11, advisor condition 2).
Base commit: `main` at `beec461`. Line numbers are those of that commit.

This document is step 1 of N-06. Step 2 is the behaviour reference
(`downloader/tests/test_export_reference.py` and the golden files in
`downloader/tests/data/export_reference/`), committed on unchanged code before
the refactor. Step 3 moves the window's export job to `auction_forever/listexport.py`.

Method: `grep -rn` over the whole `downloader/auction_forever` package for
`broker_export.export`, `export(`, `write(`, `save_status`, `status_path`,
`export_after_download`, `send_broker_prices`, `export_now`, `_export_job`,
`_send_lists`, `DATA_ADDON`, `PriceBrokerForever_Data`, `Data.lua`,
`broker_data_path`, plus every caller of each hit.

## 1. The writers

There are exactly **two** functions that write the price data addon's files and
**one** that writes the export status file. Everything else calls them.

| Writer | File:line | Writes | Notes |
|---|---|---|---|
| `broker_export.write(folder, data, guard)` | `broker_export.py:702` | `PriceBrokerForever_Data/Data.lua` and `PriceBrokerForever_Data.toc` (temp files, then `os.replace` under `guard`, Data.lua last) | Only called by `export()` (`broker_export.py:769`). Refuses a bad folder (`check_folder`) and a file Lua cannot load (`luacheck`). |
| `broker_export.export(conn, region, folder, preferred_home, now, budget, settings_rev)` | `broker_export.py:735` | through `write()`; also `sync_publish_log` (`synchealth.record_publication`, written / failed), `list_sync.written_*` (`listsync.commit_guard`), `rec_journal` (`journal()`, only when `JOURNAL`), and prunes posted sell-queue entries (`_prune_queue`, a write: fails silently on a read-only connection) | "The one export function of the app". Reads the stamp (`listsync.read_stamp`) then the data (`collect`) in one read transaction; raises `ExportError`, `OSError`, `sqlite3.Error` or `listsync.StaleExport`. |
| `broker_export.save_status(data_dir, result, error)` | `broker_export.py:840` | `<data dir>/price-broker-export.json` (`status_path`, `broker_export.py:836`) | Read by Settings (`page_settings.py:549`) and Today (`page_home.py:246`). A failure keeps the last good folder/markets/items/generated_at. |

Not export writers (checked):

* `addon_install.install` (`addon_install.py:295`) replaces the addon's own folder
  (`PriceBrokerForever`, `AuctionForever`), never `PriceBrokerForever_Data`
  (`addon_install.py:297`); `check_folder` refuses the addon's own folder as the
  data folder (`broker_export.py:159-161`).
* `storage.py:257` writes `AuctionForeverData.lua` (another addon's summary, not
  Price Broker Forever's data).
* `testcenter.py` (receipt, `tests`), `verdicts.py`, `craftfloor.py`,
  `buylist.py`, `sellqueue.py`, `wallrule.py`, `goldledger.py` only build parts of
  the dict that `collect()` puts into Data.lua; they write no file.
* `page_synchealth.py:52` and `opsacceptance.py:1395` only read Data.lua.
* `gui/widgets.py:640-644` (`DataTable.export`) exports a table to CSV/XLSX, not Data.lua.

## 2. Who calls `export()` (every caller)

| # | Caller | File:line | Thread / process | Inputs it reads | Outcomes |
|---|---|---|---|---|---|
| A | `SettingsPage._export_job().work` (built by `_export_job`, `page_settings.py:631-675`) | `page_settings.py:663` | **work** runs in a `Shared.run_task` thread (`send_broker_prices`) or on the window's thread (`export_now`); the job is **built** on the window's thread | folder = `broker_export.data_folder(fields["broker_data_path"], fields["wow_addons_path"])` (`_broker_folder`, `page_settings.py:521`; the form fields, i.e. the settings loaded in the page); busy = `shared.busy("Preparing the database")`; region = `shared.actions["config"]().region` (default `"eu"` when no action); home = `prefs["home_market"]`; budget = `int(prefs["flip_budget"] or 0)` (0 when unreadable); `settings_rev = shared.sync.settings_rev` read on the window's thread when the job is built (None without `sync`); `db_path = data.db_path`; connection = `dbfiles.connect_ro(db_path, timeout=30)` | `(True, result.text(), "written")` + `save_status(result)`; `(False, str(exc), "stale")` / `"stale_settings"` on `StaleExport` (no status written); `(False, str(exc), "failed")` + `save_status(None, error)` on `ExportError`/`OSError`/`sqlite3.Error`; before the job: `(False, problem, "setup")` (folder) and `(False, "the app is still preparing…", "busy")` |
| B | `broker_export.export_after_download(conn, cfg, base, data_dir, settings_rev)` | `broker_export.py:919` | the **statistics process** (`statsjob.run`, a `JobProcess`, spawn) — or the console app's own process (`auction_forever/app.py:105`) | `cfg.broker_enabled` (False: nothing), folder = `data_folder(cfg.broker_data_path, cfg.wow_addons_path)` (None: nothing, not an error), `cfg.region`, home = `preferred_home(base)` (prefs.json `home_market`), budget = `flip_budget(base)` (prefs.json `flip_budget`, `max(0, int(...))`, 0 when unreadable), `settings_rev` given by the run (the window's `sync.settings_rev` read before the run started, `gui/app.py:475`; the console's `listsync.load_settings`), `conn` = the run's own `HistoryDB` connection (read-write) | returns `ExportResult` + `save_status(result)`; `None` on `StaleExport` (logged, no status); `None` + `save_status(None, error)` on `ExportError`/`OSError`/`sqlite3.Error`; `None` when disabled or not set up. Never raises. |

There is no other caller of `export()` or `write()` in the package.

## 3. Who reaches caller A (the window's export)

All of them go through `SettingsPage`, found as `shared.window.pages["settings"]`.

| Entry point | File:line | Reaches | Thread | Notes |
|---|---|---|---|---|
| Settings > "Send prices now" button | `page_settings.py:495` | `send_broker_prices()` (on_done = the button's `checked` bool, falsy) | window | |
| `SettingsPage.send_broker_prices(on_done)` | `page_settings.py:593-619` | `_export_job()`, then `shared.run_task("Sending prices to Price Broker Forever", job, done, broke, text="writing the prices")` | build: window; work: task thread; done/broke: window | `broker_status`: "Writing the prices...", then `_show_broker()`; "Not sent: <text>" when not ok; on a job exception `broke(message)` → `broker_status = message`, `on_done(False, message, "failed")` (message = "Sending prices to Price Broker Forever failed: <exc>", `Shared.background`) |
| `SettingsPage.export_now()` | `page_settings.py:621-629` | `_export_job()` then `job(None)` on the caller's thread, `_show_broker()` | window | the export before quitting |
| `core._send_lists(shared, on_done)` | `gui/core.py:77-85` | `send_broker_prices(on_done)` | window | `(False, "the window is not ready yet.", "busy")` when there is no window or no settings page |
| `ListSync.send` = `_send_lists` (`core.make_list_sync`) | `gui/core.py:99` | via `ListSync._fire` (`listsync.py:441`) | window (QTimer) | Triggered by: `store.on_lists_saved` (every saved list change, `market.py:760`), `late.done`, `settings_changed()` (`core.py:352`: budget picker `page_lists.py:281`, `settings_simple.py:199`, "My auction house" `page_settings.py:1112`, Settings saved `gui/app.py:132`), `sync.check()` at start (`gui/app.py:960`), after a statistics run (`gui/app.py:498`) and after the addon import (`gui/app.py:591`); retries after BUSY/FAILED (`RETRY_SECONDS`) and after STALE (`_after_stale`) |
| `Shared.quit_check(parent)` | `gui/core.py:354-370` | `sync.flush(settings.export_now)` (`listsync.py:504`) | window | quit allowed without a settings page; asks (QMessageBox.warning) when something is not saved or not sent. Called by `quit_app` (`gui/app.py:782`) |
| Sell queue > Send | `page_sellqueue.py:114-119` | `send_broker_prices(cb)` | window | page note "Sent: Data.lua written; …" / "Not sent: <text>"; nothing without a settings page |
| Craft list > Send | `page_crafting.py:674-689` | `send_broker_prices(done)` | window | plan_info texts; nothing without a settings page |

`Shared.queue_to_sell` / `apply_queue` / `send_queue` (`core.py:294-345`) do not
export directly: the list synchronisation does, after the change is saved.

## 4. Who decides when exports run: `listsync.py`

`ListSync` (`listsync.py:298`) never builds an export itself: it calls `send`
(= `_send_lists`) and reacts to the `kind` of the tuple:
`written` (say "Your lists are sent …"), `stale` (check again after
`DELAY_SECONDS`, warn after `STALE_WARN_AFTER`), `stale_settings` (say restart),
`setup` (say once), `busy`/`failed` (say, retry after `RETRY_SECONDS`).
`commit_guard` (`listsync.py:197`) refuses an older export (lists, settings or
statistics revision) under addon.db's write lock and records `written_*`.
N-06 does not change `listsync.py`.

## 5. The extraction (step 3) and what is left where it is

* New `auction_forever/listexport.py` (no Qt): `export_job(...)` builds exactly
  what `SettingsPage._export_job` built (folder check, busy check, region,
  home market, budget from prefs, `settings_rev` read on the caller's thread,
  the `work(report)` closure with `connect_ro`, the `StaleExport` mapping and
  `save_status`), returning the same tuples; plus the two status texts.
* `SettingsPage.send_broker_prices`, `export_now` and `_export_job` stay, as thin
  wrappers with the same `broker_status` texts, so every caller of §3 keeps
  working unchanged. `_export_job` passes the same inputs it read before
  (`_broker_folder()`, `shared.busy`, `shared.actions`, `prefs`, `shared.sync`,
  `data.db_path`).
* `core._send_lists` and `Shared.quit_check` are **left as they are** (they
  still reach the page): changing them would change the "window is not ready
  yet" case and the quit behaviour without a settings page; a Shared-level
  export for the new shell is for N-10, which can call `listexport` directly.
* `broker_export.export_after_download` (caller B) is **left where it is**: it
  runs in the statistics process with its own read-write connection, reads its
  inputs from `prefs.json` and the `cfg` given to the run, and has different
  outcomes (returns `None`, never raises). Moving it would change no behaviour
  but would touch the statistics process, outside N-06's scope. It is covered by
  the reference (cases 2a/2b) so a later move can be checked against it.

## 6. The behaviour reference (step 2): cases and coverage

Every case drives only entry points that existed before the extraction and
records: Data.lua sha256 (and the file, `tests/data/export_reference/lua/`),
the .toc sha256, `price-broker-export.json`, `listsync.state`, the
`sync_publish_log` rows, the `(ok, text, kind)` tuples, the texts shown
(broker_status, status bar, page labels, quit dialog), the files of the addon
folder and of the data folder, and the keys of `prefs.json` the export reads
(`home_market`, `flip_budget`, `flip_budget_hours`; the window also writes its
layout there, e.g. `column_widths` from the machine's fonts, which is not
recorded). Fixed clock: `time.time` is fixed and `time.localtime` /
`time.strftime` return UTC times (patched functions, not `TZ` + `time.tzset`,
which is Unix-only), so the reference gives the same result on Linux and
Windows, on Python 3.12 (CI) and 3.13. Paths are recorded as `<ROOT>/...` with
`/` separators on every OS, and `tests/data/export_reference/.gitattributes`
keeps the golden files byte for byte on checkout (no CRLF conversion).
Default settings (`tuning.apply({})`), fictitious items.

| Case (plan §12) | Test | Entry points driven |
|---|---|---|
| Manual export | `test_manual_export` | `send_broker_prices` (with / without on_done), `export_now`, `_export_job` |
| Automatic export after download + recompute | `test_automatic_export_after_download_and_recompute`, `test_export_after_download_outcomes` | `statsjob.run` (in-process: it is the function the statistics process runs) on a fictitious download; `export_after_download` (written, older settings, no folder, disabled, bad folder) |
| Add / edit / remove / clear lists | `test_lists_buy_list`, `test_lists_sell_queue`, `test_lists_craft`, `test_lists_bulk_change_is_one_export` | `WatchlistStore` list writes, `Shared.queue_to_sell`, `PortfolioPage._remove_entries`, `SellQueuePage._remove/_clear/_send`, `CraftingPage._clear/_send`, `ListSync.batch` |
| Export at start | `test_export_at_start_resync` | a new window's `ListSync.check()` (what `gui/app.py:960` runs) |
| Export at quit | `test_export_at_quit`, `test_real_window` | `Shared.quit_check` (nothing pending, export in flight, write failure Cancel/Yes, success, no window) |
| Market change | `test_market_change` | `SettingsPage._home_market_picked` |
| Budget change | `test_budget_change` | `OpportunitiesPage._budget_changed` (budget picker), unreadable budget |
| Concurrent exports | `test_concurrent_exports`, `test_change_during_an_export_is_sent_after_it` | two `send_broker_prices` in two threads, both past the read; a change while an export is in flight |
| Export during a config change | `test_export_during_a_settings_change` | job built, then `Shared.settings_changed`, the new export first, the old one refused (`stale_settings`) |
| Older export finishing after a newer one | `test_older_export_finishing_after_a_newer_one` | export A reads, export B writes, A refused (`stale`), B's file kept; ListSync after the refusal |
| Write failure and recovery | `test_write_failure_and_recovery` | `OSError` on the write (Send and ListSync), retry succeeds; an unexpected exception of the job (`broke`) |
| Incomplete / invalid config | `test_incomplete_or_invalid_config[none / wrong_name / addon_itself]` | Send, `export_now`, `_export_job`, ListSync (said once); Send while "Preparing the database" (the folder is checked first: SETUP, not BUSY) |
| Busy database | `test_busy_database` | "Preparing the database" (BUSY, then retry), `_send_lists` without window/page (BUSY), addon.db locked by another writer (FAILED: "database is locked"), then unlocked |
| Auto-flip lock | `test_autoflip_lock` | Send and `export_now` with the automatic list ON in the settings: no flip, `locked = true`; the control lifts `autoflip_lock.LOCKED` **in the test only** (monkeypatch, as `tests/test_autoflip_lock.py`) |
| The real window | `test_real_window` | real `Shared` + `MainWindow` + `SettingsPage` (offscreen): the "Send prices now" button, `core._send_lists`, a list change through ListSync, `Shared.quit_check` |
| Region (review 1, P2-1) | `test_region` | Send with the settings' region `us` (us statistics), with no `config` action (fallback `eu`), `export_now` without it, and `eu` |
| Read-only connection (review 1, P2-2) | `test_window_export_reads_through_a_read_only_connection` | a sell-queue entry whose units were all posted survives Send, `export_now` and `_export_job` (the prune inside `export()` fails quietly on the read-only connection); the control prunes it through a read-write connection |
| Inputs read when the job is built (review 1, P2-3) | `test_inputs_are_read_when_the_job_is_built` | job built (mode "later"), then home market, budget and region changed, then run: Data.lua has the build-time `region` / `homeMarket` / `budget`; the next Send has the new ones |

Cases that cannot be driven exactly, and the nearest equivalent used:

* **Export at start of the whole app** (`gui/app.py` `main`: starts processes,
  the scheduler, the tray): not deterministic in a test. The reference drives what
  the start runs for the export: a new window's `ListSync` with the settings
  revision read as at start (`listsync.read_settings_rev`) and `sync.check()`.
* **The statistics process** (`JobProcess`, spawn): the reference runs
  `statsjob.run` in the test's process (the same function, with the same
  arguments the window gives, `gui/app.py:476`); the process boundary only adds
  pickling of the arguments.
* **"database is locked"**: the lock of another writer is real
  (`test_integrity_app.lock_lists`). `listsync.GUARD_SECONDS = 0.2` shortens
  only listsync's own wait for addon.db's write lock; the case still takes
  about 30 s, because the read-only connection waits for its sqlite busy
  timeout (`dbfiles.connect_ro(..., timeout=30)`) before "database is locked".
  The timeout is part of the behaviour recorded, so it is not shortened.
* **Write failure**: `broker_export._write_temp` raises `OSError` (a full disk
  or a locked file cannot be made deterministic on every OS).

Reference v2 (after independent review 1 of PR #168) was recorded on the
unchanged code of 89b2575 (the production code of main beec461) and then run,
unchanged, on the extraction.

Reference v3 (release candidate RC1, branch `claude/release-rc1`): the economic
PRs merged before #178 change what Data.lua holds (#165 B2a: `autoSpend` and
the buy-list entries' `intentId`; #181: the journal fields of
`price-broker-export.json`). It was recorded on 3841165 (main beec461 + #165,
#182, #180, #183, #184, #186, #185, #181: the export still in the Settings page,
before the extraction) with this test file, and then run unchanged on the RC1
integration (the extraction plus those PRs): every case gives the same bytes.
Two test-side changes made that possible, both applied before recording: the
B2a intent ids are fixed like the clock (`intent_ids` fixture; otherwise eight
random hex digits per addition), and the craft-list Clear case answers #185's
new confirmation (ECO-F3) with Yes on a page stub that shows the one recipe
left. The difference from v2 is only those fields (checked by diffing the
goldens), plus one consequence of B2a: the market header lines of the Lua
goldens carry a new `runId` / `settingsHash` (`028055c1ba4e` -> `754d1340a4af`).
`kpisnapshot.settings_hash()` hashes `tuning.current()`, and B2a adds two
analysis parameters (`flip_auto_spend_cap` 0, `flip_auto_spend_window` 1);
no existing parameter changed value (310 -> 312 keys). The JSON goldens change
only in `journal_rows` / `journal_error`, `data_lua_sha256`, the Lua constant
counts and the Lua file names (RC1 economic review 1, F-2).

Outside N-06's scope, noted for completeness: `datamove.py` moves or deletes
the data folder, `price-broker-export.json` included (a mover, not a writer of
Data.lua); and `export_after_download` clamps a negative budget
(`max(0, ...)` in `flip_budget`) while the window's export passes it on as
read (`broker_export.collect` clamps it again for Data.lua's `budget`), a
pre-existing asymmetry that the extraction keeps.

To record the reference again (only from code whose behaviour is the
reference): `AF_UPDATE_EXPORT_REFERENCE=1 python -m pytest -q tests/test_export_reference.py`
(delete `tests/data/export_reference/` first so that no unused file stays).
