# N-05: write paths of the desktop app and how `--preview` handles them

UX plan 25 §7.4 and §12 "N-05 (adviser's condition 3)". This list is **kept up
to date**: `tests/test_preview.py::test_every_write_path_of_the_code_is_in_the_inventory`
scans the code and fails when a write is added, removed or moved to another
function and this file was not updated.

## What preview is

`AuctionForever.exe --preview D:\AF-prueba-ux` (or `python -m auction_forever
--preview <folder>`) runs the app on a **copy** of the app folder. Nothing may
be written outside that folder (the *preview root*). It is enforced in layers;
each one alone stops the write:

| Layer | Where | What it does |
|---|---|---|
| L1 Start check | `preview.activate`, `preview.settings_problems`, `app.start_preview` | The root must be a real folder: not a link/junction/reparse point (nor reached through one), not a drive root, no `#`, `?` or `%` in its path (hand-built SQLite URIs such as `f"file:{path}?mode=ro"` would open another file), not the home folder or one containing it, no World of Warcraft folder in its path or in its first two levels, **no other installation of the app below it** (`config.json`, `AuctionForever.exe` or `data/history.db` in a subfolder, three levels deep), **not the folder or the configured data folder of the installation that is started** (nor inside or containing them; read before preview is on, `preview.installation_problem`; the `.exe` of the copy itself is fine), and it must hold the **marker file `AF-PREVIEW-COPY.txt`** that the PO creates by hand in the copy (a regular file, not a link; the refusal says how to make it). `--config`, `config.json` and `prefs.json` must be inside it, readable, and **every** folder setting of both files (`data_dir`, `backup_dir`, `archive_dir`, `wow_addons_path`, `wow_savedvariables_path`, `broker_data_path`, `addon_export_path`, `tsm_path`, `prefs.old_data_dir`, and any future key named `*dir/*path/*folder/*file`) must resolve inside it (relative paths checked from the app folder **and** the working folder, links and junctions followed). Otherwise the app refuses to start (exit code 4, message box naming each setting). `--once`/`--no-tray` are refused. |
| L2 Features off | entry points (below) | Import, export to the game, downloads, backups, archive, deletions, addon install/version check, scanner note, Move data, Delete old copy, setup wizard, Import settings, folder editing: "Disabled in preview". The four game folders are emptied in the loaded settings (`preview.sanitize_config` in `config.load_config`). |
| L3 Explicit checks | `preview.check_write` | Where SQLite writes a file Python does not see (`dbfiles.attach` read-write, `backup._copy` VACUUM INTO). |
| L4 Audit hook | `preview._hook` (`sys.addaudithook`), `preview._guarded_connect` | In **every process** of the app: refuses `open` in a write mode / `os.open` with write flags, `os.remove/rmdir/mkdir/rename/replace/link/symlink/truncate/chmod/utime`, `shutil.copy*/move/rmtree/make_archive/unpack_archive`, `tempfile.mkstemp/mkdtemp`, Windows `_winapi.CopyFile2` (what `shutil.copy/copy2/copyfile` use on Windows, without an `open` event) and `_winapi.CreateJunction`, **every** `sqlite3.connect` of a file outside (read-only and `immutable` included: SQLite may create the `-wal`/`-shm` files of a WAL database next to it; a `file:` URI is read as SQLite reads it: the path ends at the first `?` **or `#`**, `%HH` is decoded in the path and the query, and it counts as memory only when every `mode=` is `memory`), SQLite `ATTACH`/`VACUUM INTO` (statement check on every connection + authorizer; the authorizer also denies an `ATTACH ?` whose statement was not checked, e.g. through a raw `sqlite3.Cursor(conn)`), `os.startfile` outside, `os.system`, programs started without the preview variable, and any change or removal of `AUCTION_FOREVER_PREVIEW`. `os.devnull` (`/dev/null`, `NUL`) is allowed (nothing is written there). Raises `PreviewWriteBlocked` (a `PermissionError`, so existing `OSError` handling shows a message). The hook cannot be removed and no app code can turn preview off (`_deactivate_for_tests` refuses outside pytest). |
| L5 Window | `gui/preview_ui.py` | Red band "PREVIEW · nothing is written to the game" with the copy's path; disabled buttons stay visible with the tooltip "Disabled in preview" and are disabled again if a page enables them; folder fields read-only; disabled `shared.actions` only say "Disabled in preview"; save/folder dialogs open in the copy and refuse a place outside it. |

Processes: the root travels in `AUCTION_FOREVER_PREVIEW` (set before anything
else; inherited by `JobProcess` / download worker children and by a restart)
and in `--preview <root>` on a restart (`preview.restart_args`). Importing the
package activates preview from the variable (`auction_forever/__init__.py`)
before any code of the child can write, and re-checks the folder; a variable
that cannot be used makes the child exit, and so does a frozen exe
(`AuctionForever.exe`) that is not in the copy (the real installation started
by a program that inherited the variable, e.g. Explorer opened from preview:
`preview.frozen_outside_problem`). Preview also works from the root
(`chdir`) and keeps temporary files in `<root>/preview-tmp` (`TMP`, `TEMP`,
`TMPDIR`, `SQLITE_TMPDIR`, `tempfile.tempdir`), emptied when the app starts
in preview (not when a child process activates: it shares the folder). A
`preview-tmp` that is a link, junction or other reparse point, or not a
folder, is refused at activation (SQLite writes its own temporary files there
without an audit event).

What preview **allows**: writes inside the copy — its database (schema
migration, statistics, Wowhead names, recipes), `config.json`/`prefs.json`
(no folder changes), the log, profiling, exports to files the user chooses
inside the copy. Reading outside (for example the game folders, if they were
set) is not a write; the game folders are emptied anyway.

Without `--preview` and without the variable nothing of this runs: every
guard is `if preview.active()`, the hook is not installed, `app_dir()` and
`load_config()` are unchanged (`test_nothing_changes_without_preview`).

## How the product owner runs it (only when authorised, D-07)

1. Copy (never move) the whole app folder, data included, e.g. to
   `D:\AF-prueba-ux`. If the data folder was moved elsewhere, copy it into the
   copy too and set `data_dir` to `data` in the copy's `config.json`.
2. In the **copy** (never in the real folder), create an empty text file named
   `AF-PREVIEW-COPY.txt` (Explorer: right-click > New > Text document; check
   the name does not end in `.txt.txt`). Preview refuses a folder without it.
   Put the test version's `AuctionForever.exe` directly in the copy (or in a
   folder outside both the copy and the real installation), not in a
   subfolder of the copy.
3. Start `D:\AF-prueba-ux\AuctionForever.exe --preview D:\AF-prueba-ux`
   (a shortcut with that target).
4. If a setting of the copy leads outside it, a message lists each one (for
   example `config.json › wow_addons_path`): empty it in the copy's
   `config.json`/`prefs.json` and start again. Nothing was written.
5. The window shows the red band with the copy's path. Imports, exports to
   the addon, downloads, backups, addon installs and folder changes say
   "Disabled in preview".

## Inventory

27 families (W-00 … W-26). Code sites found by the scanner: **252 write
primitives in 123 functions** (appendix). Every family is guarded and has at
least one test (named in each section; checked by
`test_every_inventory_family_is_tested_here`).

### W-00 The preview folder and the start
`app.main` → `app.start_preview` → `preview.activate` / `preview.settings_problems`.
Refusals: missing folder, link or junction (also on Windows, `mklink /J`),
drive root, `#`/`?`/`%` in the path, a `preview-tmp` that is a link or not a
folder, a frozen exe outside the copy that inherited the variable, home
folder, WoW nearby, no `AF-PREVIEW-COPY.txt` marker, another
installation below the folder, the started installation's folder or data
folder, a second different root, `--preview` and
the inherited variable naming different folders, settings files outside,
unreadable `config.json`/`prefs.json`, any folder setting outside (absolute,
relative with `..`, a `data` folder that is a link to outside), console mode.
Tests: `test_root_refusals`, `test_argument_and_inherited_folder_must_agree`,
`test_a_second_root_is_refused`, `test_preview_refuses_to_start_when_a_setting_leads_outside`,
`test_preview_refuses_a_data_folder_that_is_a_link_to_outside`,
`test_preview_refuses_to_start_on_doubt`, `test_windows_junction_as_preview_folder_is_refused`,
`test_the_copy_needs_the_marker_file`, `test_a_folder_holding_another_installation_is_refused`,
`test_a_root_with_hash_question_mark_or_percent_is_refused`, `test_sqlite_target_reads_uris_as_sqlite_does`,
`test_the_installation_started_from_is_never_the_preview_folder`,
`test_preview_cannot_be_turned_off_outside_the_tests`.

### W-01 config.json (and .bak/.tmp)
`config.load_config` (completes the file), `config.save_config` /
`settings.write_atomic` (Settings > Save, `gui/app.py save_settings`),
`settings.restore_bundle` (Import settings). Preview: the file must be inside
the copy (L1); Save refuses any change of `data_dir`/`backup_dir`/`archive_dir`/`tsm_path`
and any folder outside, and keeps the game folders empty (`preview_path_problem`
in `gui/app.py`); Reload config.json after a hand edit that leads outside is
not applied; Import settings is off. Tests: `test_w01_w02_settings_files_are_written_in_the_copy`,
`test_the_app_in_preview_end_to_end`.

### W-02 prefs.json
`prefs.Prefs.save` → `settings.write_atomic` (window state, columns, theme;
`old_data_dir` after Move data). Preview: inside the copy (L1), `old_data_dir`
checked at the start. Tests: `test_w01_w02_settings_files_are_written_in_the_copy`,
`test_preview_refuses_to_start_when_a_setting_leads_outside`.

### W-03 Log file
`app.setup_logging` (`RotatingFileHandler`, `<app folder>/auction_forever.log`,
rollover renames). Preview: the app folder is the copy (`config.app_dir`
returns the root), set up only after the start checks passed. Tests:
`test_preview_starts_with_safe_settings_and_empties_the_game_folders`,
`test_preview_refuses_to_start_when_a_setting_leads_outside` (no log when refused).

### W-04 The data folder (databases and files of the copy)
`history.HistoryDB`, `dbfiles.connect/attach/split`, `compact`, `sandbox`
(statistics sandbox + publish), `listsync.commit_guard`, `wowhead.save_name`,
`kpis` cache, read-only opens (`dashboard_data`, `dataquality`, `lifecycle`).
Allowed inside the copy (the copy's database may change: plan §7.4). Preview:
`data_dir` must resolve inside and cannot change while running (L1, W-01);
`ATTACH`/`VACUUM INTO` of a file outside refused (L3, L4); any open of a
database outside, read-only included, refused (L4). Tests:
`test_w04_database_parts_outside_are_refused`,
`test_preview_refuses_a_data_folder_that_is_a_link_to_outside`,
`test_the_audit_hook_refuses_every_write_outside`, `test_writes_inside_the_copy_work`.

### W-05 Downloads (scheduler)
`scheduler.Scheduler` (timer, "Download now" button, sidebar tile, tray menu),
`worker.ProcessDownloader` → `downloader._run/_stage`, `storage.save_snapshot`,
the automatic archive after a download (`archive.archive_old_downloads`).
Preview: `Scheduler.start/run_now/run_once` do nothing; the `download` action
says "Disabled in preview"; the tile, button and tray entry are disabled.
Tests: `test_w05_downloads_never_start`, `test_disabled_actions_only_say_so`,
`test_the_app_in_preview_end_to_end`.

### W-06 Backups (hourly timer, Back up now, first-start split)
`backup.run` (JobProcess) → `make_backup`, `_copy` (VACUUM INTO), `_remove`,
`restore_check`, `_write_json`. Preview: `backup_work` in `gui/app.py` and
`backup.run` return without a backup; `backup_now` off; `_copy` checks its
target (L3); `backup_dir` must be inside (L1). The one-time database split of
an old installation (`backup.split_database`, first start of a newer version)
still runs, inside the copy. Tests:
`test_w06_backups_are_off_and_vacuum_into_outside_is_refused`,
`test_disabled_actions_only_say_so`.

### W-07 Archive (archive, restore, verify, delete downloads)
`archive.*` (manifest, README, archive id, locks, copies, `os.rmdir` of empty
day folders). Preview: actions `archive_market_data`, `restore_archive`,
`delete_downloads` off (Verify archive only reads); automatic archive runs
only after a download (off); `archive_dir` must be inside (L1); L4. Tests:
`test_w07_archive_outside_is_refused`, `test_the_app_in_preview_end_to_end`.

### W-08 Deletions in the database
Clear database (`history.clear_history_file`), Remove other auction houses
(`homehouse.delete_other_houses`), Unify auction houses (deletes duplicate
scans), Delete selected downloads. Preview: actions off (plan §7.4 point 3,
"el borrado"). Tests: `test_disabled_actions_only_say_so`,
`test_the_app_in_preview_end_to_end`.

### W-09 In-game import and deletion of the original SavedVariables
`gui/app.py check_ingame` (3 s after the start, every 5 min, after each
download, button, tile, tray) → `addonjob.run` (JobProcess) → `ingame.check`
(copies to `data/addon-files`, `_keep_newest`, **deletes the source in WTF**
at `ingame.py:904`). Preview: `check_ingame` and `addon_work` return at once,
`addonjob.run` returns an empty result, the source is never deleted even if
`ingame.check(delete_source=True)` were called, game folders emptied, L4.
Tests: `test_w09_ingame_import_and_source_deletion_are_off`,
`test_the_app_in_preview_end_to_end`.

### W-10 Scanner note (AuctionForeverScanner_Imported in AddOns)
`addonjob` → `scanner_note.write` / `_write_atomic`. Preview: `write` returns
"" before anything; game folders emptied; L4. Tests: `test_w10_scanner_note_is_off`.

### W-11 Data.lua for Price Broker Forever (start, quit, manual, after download)
`broker_export.export` / `write` / `_write_atomic` / `_write_temp`, called by
the list synchronisation (`listsync`, re-sync at the start, flush at quit),
the Send buttons (Settings, Sell queue, Crafting) and
`broker_export.export_after_download` in the statistics JobProcess (statsjob).
Preview: `export` and `write` raise `ExportError("Disabled in preview…")` in
every process; the window's send function answers "setup" once (no retry
loop, `gui/core._send_lists`); `quit_check` does not flush; Send buttons
disabled; game folders emptied; L4. Tests:
`test_w11_data_lua_export_is_never_written`,
`test_list_changes_are_not_sent_and_not_retried`,
`test_the_window_shows_the_band_and_disables_the_features`.

### W-12 Extra .lua file (`addon_export_path`)
`storage._write_atomic` after a download; Settings "Browse..." save dialog.
Preview: downloads off, setting emptied, must be inside at the start, field
read-only, L4. Tests: `test_w12_w19_exports_to_files_outside_are_refused`,
`test_preview_refuses_to_start_when_a_setting_leads_outside`.

### W-13 Addon install / update and version check
`addon_install.install` (TemporaryDirectory in AddOns, `shutil.move`, backups),
`addonupdate.install` (sidebar tiles, Settings, Simple view) and
`addonupdate.check` (hourly GitHub check). Preview: all three refuse with
"Disabled in preview" (no network call); buttons and tiles disabled. Tests:
`test_w13_addon_install_update_and_version_check_are_off`.

### W-14 GitHub token
`addon_install.save_token` into the app folder (the copy). Tests:
`test_w14_github_token_is_kept_in_the_copy`.

### W-15 Move data…
`gui/app.py move_data` → `datamove.move_data` (copy, check, `save_config`
with the new `data_dir`, restart). Preview: action off, `datamove.move_data`
raises `PreviewWriteBlocked`, button disabled, the folder dialog refuses
outside. Tests: `test_w15_w16_move_data_and_delete_old_copy_are_off`,
`test_the_app_in_preview_end_to_end`.

### W-16 Delete old copy… (`prefs.old_data_dir`, `rmtree`)
`gui/app.py delete_old_data` → `datamove.delete_folder`. Preview: action off,
`delete_folder` raises, button disabled, `old_data_dir` must be inside at the
start (a moved installation points to a real folder). Tests:
`test_w15_w16_move_data_and_delete_old_copy_are_off`,
`test_preview_refuses_to_start_when_a_setting_leads_outside`.

### W-17 First-time setup wizard (`find_addons_dirs` finds the real WoW)
`SettingsPage.first_run_check` / `open_setup`, `setup_wizard`. Preview: not
opened by itself, the button is disabled and `open_setup` refuses. Tests:
`test_the_window_shows_the_band_and_disables_the_features`.

### W-18 Folder settings edited after the start
Settings fields and Browse…/Find buttons (`_browse_*`, `_find_*`), Simple view
AddOns field, Reload config.json, Import settings. Preview: fields read-only,
buttons disabled, save refused (W-01), reload not applied, import off, dialogs
refuse outside. Tests: `test_the_window_shows_the_band_and_disables_the_features`,
`test_the_app_in_preview_end_to_end`, `test_dialogs_propose_the_copy_and_refuse_outside`.

### W-19 Exports with a dialog
Ctrl+E / table menu (`widgets.export_dialog` → `export.write_csv/xlsx`, proposed
in the home folder), Formulas & methodology "Save as HTML…", Export settings
(`settings.save_bundle`), evidence package (`evidencepkg.build` into
`<data>/evidence`). Preview: dialogs open in the copy and refuse a place
outside (L5); a write outside is refused anyway (L4: the table export shows
"Could not save the file"). Tests: `test_dialogs_propose_the_copy_and_refuse_outside`,
`test_a_dialog_without_the_guard_is_still_refused_by_the_hook`,
`test_w12_w19_exports_to_files_outside_are_refused`.

### W-20 Profiling and performance history
`profiling`, `perflog.record`, `gui/app.py set_profiling/open_profiling_folder`
in `<data>/profiling` and the data folder: inside the copy. Tests:
`test_the_app_in_preview_end_to_end`.

### W-21 Opening files and folders
`app.open_path` (`os.startfile` / `xdg-open` / `open`), `open_data_folder`,
`open_ingame_folder` (create the folder first), `gui/page_validation.open_folder`
(`QDesktopServices.openUrl`, not audited by Python: a folder of the copy),
Wowhead links (`webbrowser.open` in `page_item`/`page_auctions`: a web page,
nothing is written). Inside the copy; `os.startfile` of a path outside is
refused (L4). Tests: `test_the_app_in_preview_end_to_end`,
`test_the_audit_hook_refuses_every_write_outside`.

### W-22 Restart (Move data…, and the switch of interface N-10 that re-launches with `sys.argv`)
`gui/app.py restart` and `switch_restart` (N-10: the layout switch, after the
normal quit check; the background jobs stop first) → `restart_command` →
`preview.restart_args`: `--preview <root>` is always in the new command line
(`--classic` is dropped) and the variable is inherited; the new process checks
everything again (W-00). Tests: `test_restart_keeps_preview`; the switch in
preview: `tests/test_shell.py`.

### W-23 Child processes
`background.JobProcess` (statistics `statsjob`, addon import `addonjob`,
backup), `worker.ProcessDownloader`, any `subprocess`. Preview: the variable
is inherited, the child activates preview when it imports the package (before
its job runs) and has its own audit hook; a child with an unusable variable
exits; a program started with an environment without the variable is
refused. Tests: `test_a_child_process_inherits_preview_and_is_refused`,
`test_background_job_processes_are_in_preview`,
`test_a_child_with_an_unusable_variable_does_not_run`,
`test_a_frozen_exe_outside_the_copy_does_not_take_the_variable`,
`test_the_app_in_preview_end_to_end` (the real statistics process),
`test_children_inherit_preview_on_every_platform` (not skipped on Windows:
the variable, preview and the temp folder reach a `JobProcess` and a plain
`python` child).

### W-24 Temporary files
`tempfile` (mkstemp in exports, notes, restore checks) and SQLite's own
temporary files. Preview: `<root>/preview-tmp`, emptied at the start.
`compact.give_space_back` points `TMP`/`TEMP`/`SQLITE_TMPDIR` and `PRAGMA
temp_store_directory` at `<data>/work` (inside) and restores them. Tests:
`test_preview_works_from_the_copy`, `test_preview_tmp_is_emptied_at_the_start_only`,
`test_preview_tmp_that_is_a_link_is_refused`,
`test_devnull_is_allowed`.

### W-25 Analysis and research tools (command line)
`correctionimpact`, `demandfactors`, `labelintegrity`, `opsacceptance`,
`pitbacktest`, `readiness10g.run`, `selectionbias`, `truthset`,
`validationbaseline`, `testcatalog.embed`: not reachable from the window
(the window's "Compute readiness" only reads). Run in a shell that has the
variable they are in preview like any process (L4). Tests:
`test_a_child_process_inherits_preview_and_is_refused`,
`test_the_audit_hook_refuses_every_write_outside`.

### W-26 Quit
`gui/app.py quit_app`: `shared.quit_check` (Data.lua flush: skipped in
preview, nothing to send), `stop_background`, window geometry into
`prefs.json` (inside). Tests: `test_the_window_shows_the_band_and_disables_the_features`,
`test_the_app_in_preview_end_to_end`.

### W-27 Network (Wowhead names, Battle.net, GitHub)
Preview uses no network at all (delta review 24-12, P2-4). The item page and
the auction details do not ask Wowhead for a missing name (the auction shows
"Not fetched in preview"), "Get all Wowhead names" is disabled,
`wowhead.fetch_name` and the Battle.net login (`api.BattleNetClient`) stop
before any request, and the addon version check is off (W-13). Behind them
the audit hook refuses every `socket.connect` / `sendto` / `sendmsg` to an
internet address, loopback included (a proxy on this computer would pass the
request on), and every name lookup (`socket.getaddrinfo`, `gethostbyname`
...) that would ask a name server. Local sockets (AF_UNIX) stay allowed.
Opening a web page with the "Wowhead" button is the user's own action in
their browser (see Known limits). Tests: `test_preview_opens_no_network_connection`,
`test_item_and_auction_pages_do_not_ask_wowhead_in_preview`,
`test_network_is_untouched_without_preview`.

## Known limits (not writes of the app)

* Files the operating system or libraries write on their own, outside Python:
  the PyInstaller bootstrap (if the exe is one-file it unpacks to the system
  temp folder before any app code runs), Qt/Windows caches and the Windows
  registry entries of the native file dialogs (recent folders). They do not
  touch the game or the app's data.
* A native file dialog lets the user create or rename folders himself; the
  app then refuses to use a place outside the copy.
* An external program opened by the app (Explorer, Notepad for config.json,
  `xdg-open`/`open` on Linux/macOS, a browser) is the user's own action; a
  program that is not Python does not honour preview even though it inherits
  the variable.
* POSIX only: `os.open(name, ..., dir_fd=fd)` / `open(..., opener=...)` with a
  relative name and a folder descriptor outside is not seen (the `open` audit
  event carries no `dir_fd`). The app never uses `dir_fd` or `opener=` for
  writes; Windows has no `dir_fd` for `open`. (`unlink`/`mkdir`/`rename`
  with `dir_fd` are checked.)
* `TMP`/`TEMP`/`TMPDIR`/`SQLITE_TMPDIR` can be changed by code in preview
  (only `AUCTION_FOREVER_PREVIEW` is protected); the files are still checked
  where they are written. `compact.give_space_back` changes them on purpose,
  inside the copy.
* The hook object cannot be removed, but Python code in the same process
  could clear `preview._root`; no app code touches `preview._*`.
* The marker file is the **only** guard when the folder given is the folder
  of the exe that is started (by design: the copy's own exe on itself must
  work). A marker created by mistake in the real app folder, or copied back
  into it when a copy is restored over the real folder, makes
  `--preview <real folder>` start normally on the real data: game writes are
  still blocked, but list edits and settings then change the real database
  and config, which the next normal start exports. Never create
  `AF-PREVIEW-COPY.txt` in the real folder, and delete it from a copy before
  restoring that copy over the real folder.

## Appendix: write primitives found in the code (machine-checked)

`module` · `function` · number of write primitives (`open` in a write mode,
`write_text/bytes`, `mkdir`, `unlink`, `rename/replace`, `shutil.*`,
`tempfile.*`, `sqlite3.connect`, `ATTACH`, `VACUUM INTO`, `subprocess`,
`QProcess`, save/folder dialogs…) · family. Read-only SQLite opens are listed
too (they are checked by the hook: a database outside the copy is refused,
read-only included). The scan also counts log file handlers,
`temp_store_directory`, `openUrl` and `webbrowser.open`.

| Module | Function | Primitives | Family |
|---|---|---|---|
| `addon_install.py` | `save_token` | 1 | W-14 |
| `addon_install.py` | `install` | 7 | W-13 |
| `app.py` | `setup_logging` | 1 | W-03 |
| `app.py` | `open_path` | 3 | W-21 |
| `archive.py` | `_ensure_archive_id` | 4 | W-07 |
| `archive.py` | `_fsync_dir` | 1 | W-07 |
| `archive.py` | `backup_manifest` | 4 | W-07 |
| `archive.py` | `_append_manifest` | 1 | W-07 |
| `archive.py` | `_write_readme` | 4 | W-07 |
| `archive.py` | `_copy_verified` | 5 | W-07 |
| `archive.py` | `archive_file` | 2 | W-07 |
| `archive.py` | `_restore_items` | 1 | W-07 |
| `archive.py` | `_file_lock` | 1 | W-07 |
| `archive.py` | `archive_lock` | 1 | W-07 |
| `archive.py` | `archive_in_use` | 1 | W-07 |
| `archive.py` | `_remove_empty` | 1 | W-07 |
| `archive.py` | `_pending` | 1 | W-07 |
| `archive.py` | `_write_json` | 3 | W-07 |
| `archive.py` | `_log_deleted` | 1 | W-07 |
| `backup.py` | `_write_json` | 2 | W-06 |
| `backup.py` | `make_backup` | 4 | W-06 |
| `backup.py` | `_remove` | 3 | W-06 |
| `backup.py` | `restore_check` | 5 | W-06 |
| `backup.py` | `_split` | 1 | W-06 |
| `backup.py` | `_copy` | 4 | W-06 |
| `backup.py` | `copy` | 1 | W-06 |
| `broker_export.py` | `_write_atomic` | 4 | W-11 |
| `broker_export.py` | `_write_temp` | 3 | W-11 |
| `broker_export.py` | `write` | 4 | W-11 |
| `compact.py` | `needs_upgrade` | 1 | W-04 |
| `compact.py` | `vacuum_pending` | 1 | W-04 |
| `compact.py` | `upgrade` | 1 | W-04 |
| `compact.py` | `give_space_back` | 3 | W-04 |
| `config.py` | `load_config` | 4 | W-01 |
| `correctionimpact.py` | `make_copy` | 2 | W-25 |
| `correctionimpact.py` | `claim_work` | 2 | W-25 |
| `correctionimpact.py` | `new_copy_dir` | 2 | W-25 |
| `correctionimpact.py` | `work_lock` | 5 | W-25 |
| `correctionimpact.py` | `_run_stored_code` | 1 | W-25 |
| `correctionimpact.py` | `bind_work` | 1 | W-25 |
| `correctionimpact.py` | `_save` | 2 | W-25 |
| `correctionimpact.py` | `<module>` | 1 | W-25 |
| `correctionimpact.py` | `code_identity` | 1 | W-25 |
| `correctionimpact.py` | `run_stored_code` | 1 | W-25 |
| `correctionimpact.py` | `run_scenario` | 1 | W-25 |
| `correctionimpact.py` | `main` | 1 | W-25 |
| `dashboard_data.py` | `_connect` | 1 | W-04 |
| `datamove.py` | `_copy_file` | 3 | W-15 |
| `datamove.py` | `move_data` | 3 | W-15 |
| `datamove.py` | `count` | 1 | W-15 |
| `datamove.py` | `_check_database` | 1 | W-15 |
| `datamove.py` | `delete_folder` | 2 | W-16 |
| `dataquality.py` | `open_backup` | 3 | W-04 |
| `dbfiles.py` | `attach` | 2 | W-04 |
| `dbfiles.py` | `connect` | 1 | W-04 |
| `dbfiles.py` | `connect_ro` | 1 | W-04 |
| `dbfiles.py` | `needs_split` | 1 | W-04 |
| `dbfiles.py` | `split` | 3 | W-04 |
| `demandfactors.py` | `_on_copy` | 1 | W-25 |
| `demandfactors.py` | `run` | 3 | W-25 |
| `demandfactors.py` | `_factor_run` | 1 | W-25 |
| `demandfactors.py` | `main` | 1 | W-25 |
| `downloader.py` | `_run` | 4 | W-05 |
| `downloader.py` | `_stage` | 1 | W-05 |
| `evidencepkg.py` | `build` | 5 | W-19 |
| `export.py` | `write_csv` | 1 | W-19 |
| `export.py` | `write_xlsx` | 1 | W-19 |
| `gui/app.py` | `open_data_folder` | 1 | W-21 |
| `gui/app.py` | `set_profiling` | 1 | W-20 |
| `gui/app.py` | `open_profiling_folder` | 1 | W-20 |
| `gui/app.py` | `open_ingame_folder` | 1 | W-21 |
| `gui/app.py` | `restart` | 1 | W-22 |
| `gui/app.py` | `switch_restart` | 1 | W-22 |
| `gui/page_methodology.py` | `_save` | 2 | W-19 |
| `gui/page_settings.py` | `_browse_broker_dir` | 1 | W-18 |
| `gui/page_settings.py` | `_browse_tsm_dir` | 1 | W-18 |
| `gui/page_settings.py` | `_browse_addons_dir` | 1 | W-18 |
| `gui/page_settings.py` | `_browse_saved_dir` | 1 | W-18 |
| `gui/page_settings.py` | `_move_data` | 1 | W-15 |
| `gui/page_settings.py` | `_browse_backup` | 1 | W-18 |
| `gui/page_settings.py` | `_browse_archive` | 1 | W-18 |
| `gui/page_settings.py` | `_export_settings` | 1 | W-19 |
| `gui/page_settings.py` | `_browse_addon` | 1 | W-12 |
| `gui/setup_wizard.py` | `_browse` | 1 | W-17 |
| `gui/widgets.py` | `export_dialog` | 1 | W-19 |
| `gui/page_auctions.py` | `__init__` | 1 | W-21 |
| `gui/page_item.py` | `__init__` | 1 | W-21 |
| `gui/page_validation.py` | `open_folder` | 1 | W-21 |
| `history.py` | `__init__` | 2 | W-04 |
| `history.py` | `clear_history_file` | 1 | W-08 |
| `homehouse.py` | `delete_other_houses` | 1 | W-08 |
| `ingame.py` | `_keep_newest` | 1 | W-09 |
| `ingame.py` | `check` | 5 | W-09 |
| `kpis.py` | `put` | 3 | W-04 |
| `labelintegrity.py` | `run_retention_scenario` | 1 | W-25 |
| `labelintegrity.py` | `run` | 3 | W-25 |
| `labelintegrity.py` | `main` | 1 | W-25 |
| `lifecycle.py` | `backup_matches` | 2 | W-04 |
| `listsync.py` | `commit_guard` | 1 | W-04 |
| `opsacceptance.py` | `open_db_ro` | 2 | W-25 |
| `opsacceptance.py` | `main` | 1 | W-25 |
| `perflog.py` | `record` | 4 | W-20 |
| `pitbacktest.py` | `code_version` | 2 | W-25 |
| `pitbacktest.py` | `make_extract` | 3 | W-25 |
| `pitbacktest.py` | `_run` | 1 | W-25 |
| `profiling.py` | `finish` | 1 | W-20 |
| `profiling.py` | `_write` | 3 | W-20 |
| `profiling.py` | `prune` | 1 | W-20 |
| `readiness10g.py` | `run` | 8 | W-25 |
| `sandbox.py` | `_remove` | 1 | W-04 |
| `sandbox.py` | `open_sandbox` | 3 | W-04 |
| `sandbox.py` | `publish` | 2 | W-04 |
| `scanner_note.py` | `_write_atomic` | 4 | W-10 |
| `scanner_note.py` | `write` | 1 | W-10 |
| `selectionbias.py` | `run` | 3 | W-25 |
| `settings.py` | `write_atomic` | 3 | W-01, W-02 |
| `settings.py` | `restore_bundle` | 1 | W-01, W-02 |
| `storage.py` | `save_snapshot` | 2 | W-05 |
| `storage.py` | `_write_atomic` | 3 | W-05, W-12 |
| `testcatalog.py` | `embed` | 1 | W-25 |
| `truthset.py` | `_on_copy` | 3 | W-25 |
| `truthset.py` | `run` | 5 | W-25 |
| `validationbaseline.py` | `run` | 7 | W-25 |
| `wowhead.py` | `save_name` | 1 | W-04 |
