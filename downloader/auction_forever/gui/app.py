"""Starts the window and the tray icon, and connects them to the downloader."""

from __future__ import annotations

import sqlite3
import dataclasses
import logging
import sys
import time
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon

from .. import (addonjob, background, backup, compact, dbfiles, fmt, freshness,
                homehouse, listsync, preview, statsjob)
from .. import settings as settings_paths
from .. import tuning
from ..background import JobProcess, Runner, WorkGate
from ..config import save_config
from ..worker import ProcessDownloader
from ..prefs import Prefs
from ..scheduler import Scheduler
from . import host
from .core import Shared, UiLogHandler
from .main_window import MainWindow
from .theme import apply_theme, is_dark

log = logging.getLogger("auction_forever")


def make_icon() -> QIcon:
    """A gold coin, drawn (no image file needed)."""
    icon = QIcon()
    for size in (16, 32, 64, 256):
        pix = QPixmap(size, size)
        pix.fill(Qt.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.Antialiasing)
        s = size / 64
        p.setPen(QPen(QColor(120, 80, 0), 4 * s))
        p.setBrush(QColor(212, 160, 23))
        p.drawEllipse(QRectF(4 * s, 4 * s, 56 * s, 56 * s))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(120, 80, 0))
        p.drawRect(QRectF(27 * s, 16 * s, 10 * s, 32 * s))
        p.drawEllipse(QPointF(32 * s, 16 * s), 5 * s, 3 * s)
        p.end()
        icon.addPixmap(pix)
    return icon


# The pages an in-game import changes (holdings, posts, purchases). "today" is
# the new window's Today (UX N-20), which replaces "home" there: the classic
# window has no "today" page and the new one no "home" (nav.REPLACED).
IMPORT_PAGES = ("portfolio", "home", "today", "gold")


def refresh_after_import(window) -> bool:
    """After an in-game import: read the current page again if it shows what
    the import changed. True when it did."""
    pages = [window.pages.get(k) for k in IMPORT_PAGES]
    current = window.current_page()
    if current is not None and any(current is p for p in pages if p is not None):
        window.refresh_current()
        return True
    return False


def restart_command(argv: list[str]) -> list[str]:
    """The arguments to start the app again (Move data..., the switch of
    interface): the same ones without --classic (it would override the
    interface chosen, UX plan 25 §1.3); in preview with --preview <folder>
    kept (the child also inherits AUCTION_FOREVER_PREVIEW)."""
    args = preview.restart_args(host.drop_classic_flag(argv))
    if getattr(sys, "frozen", False):
        return args
    return ["-m", "auction_forever", *args]


def make_window(shared: Shared, prefs, force_classic: bool = False):
    """The window of the interface chosen (preference ui_shell, UX N-10):
    (window, why the new one failed to start, "" when it did not). If the new
    window raises while it is built, the classic window opens instead, the
    reason is logged and kept in prefs.json, and the choice goes back to
    classic (the window says so once)."""
    if host.shell_choice(prefs, force_classic) != host.NEW:
        return MainWindow(shared), ""
    try:
        from .shell import ShellWindow
        window = ShellWindow(shared)
    except Exception as exc:   # emergency rollback (plan 25 §5)
        log.exception("The new layout failed to start; opening the classic window")
        broken = shared.window
        shared.window = None
        if broken is not None:
            import shiboken6
            try:
                drop_page_loads(broken)
                broken.hide()
                shiboken6.delete(broken)   # its timers and connections go with it
            except RuntimeError:
                pass
        reason = f"{type(exc).__name__}: {exc}"[:300]
        prefs[host.FALLBACK_PREF] = reason
        prefs[host.PREF] = host.CLASSIC
        return MainWindow(shared), reason
    if prefs[host.FALLBACK_PREF]:   # it starts now: the old reason is stale
        prefs[host.FALLBACK_PREF] = ""
    return window, ""


def drop_page_loads(window) -> None:
    """The page loads a window started still run in the pool: make their
    results be dropped (Page.load_async keeps only the newest token of each
    channel), so none of them touches the window once it is deleted."""
    from .page import Page

    pages = {id(p): p for p in window.findChildren(Page)}
    pages.update({id(p): p for p in getattr(window, "pages", {}).values()})
    for page in pages.values():
        tokens = page.__dict__.get("_load_tokens")
        for channel in list(tokens or ()):
            tokens[channel] += 1


def preview_path_problem(new_cfg, old_cfg, base: Path) -> str:
    """In preview (N-05): a folder setting of `new_cfg` that changed from
    `old_cfg` (the settings in use) or leads outside the copy in `base` ("" =
    none; always "" when preview is off). Saving and reloading the settings
    (run_gui's save_settings / reload_settings) refuse them with this text.
    A module function, not a closure of run_gui, so that reload_settings and
    save_settings only need the settings in use (state["cfg"]) and `base`,
    and run on their own in a test (test_eco_f459_region) as in the app."""
    if not preview.active():
        return ""
    changed = [k for k in preview.CONFIG_PATH_KEYS
               if k not in preview.GAME_PATH_KEYS
               and getattr(new_cfg, k, "") != getattr(old_cfg, k, "")]
    problems = preview.config_problems(new_cfg, base)
    if changed:
        problems.insert(0, f"{', '.join(changed)}: folders cannot be changed.")
    return f"{preview.DISABLED}: " + " ".join(problems) if problems else ""


def run_gui(base: Path, cfg_file: Path, load_valid_config, open_path,
            classic: bool = False) -> int:
    """The window plus a tray icon. Closing the window keeps the app in the tray.
    classic: --classic, the classic window whatever the preference (UX N-10)."""
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("Auction Forever")
    app.setQuitOnLastWindowClosed(False)
    icon = make_icon()
    app.setWindowIcon(icon)

    state = {}
    # report 45 C1: the settings revision is read before the settings and kept
    # with them (listsync.load_settings)
    state["cfg"], state["problems"], settings_rev = listsync.load_settings(
        load_valid_config, cfg_file, lambda c: c.data_path(base) / "history.db")
    cfg = state["cfg"]
    # Three independent background jobs, each in its own process
    # (background.py): downloads, statistics, addon import.
    gate = WorkGate()
    # Named, not passed: the processes import them (imported here too, so the
    # .exe build includes them).
    perf_dir = cfg.data_path(base)  # performance history (perflog.py)
    stats_job = JobProcess("statistics", f"{statsjob.__name__}:run", perf_dir)
    addon_job = JobProcess("addon import", f"{addonjob.__name__}:run", perf_dir)
    backup_job = JobProcess("backup", f"{backup.__name__}:run", perf_dir)
    runners: dict[str, Runner] = {}
    work_state = freshness.WorkState()  # for the data status light of every page

    def stats_wanted() -> None:  # a download was saved (called in the scheduler's thread)
        if "stats" in runners:
            runners["stats"].request()

    def make_downloader(c):
        return lambda: ProcessDownloader(c, base_dir=base, on_saved=stats_wanted)

    scheduler = Scheduler(make_downloader(cfg), cfg.interval_minutes, gate=gate)
    data_dir = cfg.data_path(base)
    db_path = data_dir / "history.db"
    prefs = Prefs(settings_paths.prefs_path(base))
    apply_theme(app, prefs["theme"])

    tray_ok = QSystemTrayIcon.isSystemTrayAvailable()
    shared = Shared(db_path, prefs, region=cfg.region, settings_rev=settings_rev)
    logging.getLogger("auction_forever").addHandler(UiLogHandler(shared))  # the Log page
    shared.wowhead_seconds = cfg.wowhead_seconds
    window: MainWindow | None = None   # or the new ShellWindow (a MainWindow, UX N-10)
    tray = QSystemTrayIcon(icon) if tray_ok else None

    def status(text: str) -> None:
        shared.status.emit(text)

    def open_data_folder():
        data_dir.mkdir(parents=True, exist_ok=True)
        open_path(data_dir)

    def set_profiling(on: bool):
        """The Log page's "Activate profiling" button (profiling.py)."""
        from .. import background, profiling
        folder = profiling.folder_of(data_dir)
        if on:
            folder.mkdir(parents=True, exist_ok=True)
        background.set_profiling(folder if on else None)
        return folder

    def open_profiling_folder():
        from .. import profiling
        folder = profiling.folder_of(data_dir)
        folder.mkdir(parents=True, exist_ok=True)
        open_path(folder)

    def apply_config(new_cfg) -> None:
        folder_changed = (new_cfg.wow_addons_path, new_cfg.wow_savedvariables_path) != \
            (state["cfg"].wow_addons_path, state["cfg"].wow_savedvariables_path)
        home_changed = getattr(new_cfg, "home_houses", None) != \
            getattr(state["cfg"], "home_houses", None)
        state["cfg"] = new_cfg
        state["problems"] = []
        tuning.apply(new_cfg.analysis)
        # report 45 B2a (Q7): a change of the automatic spending limit is audited
        shared.store.note_auto_spend(new_cfg.region)
        # report 45 C1: Data.lua is written with these settings now; an export
        # made with the ones before (a statistics run started earlier) never
        # replaces it
        shared.settings_changed()
        shared.set_log_seconds(background.LOG_SECONDS)
        scheduler.reload(make_downloader(new_cfg), new_cfg.interval_minutes)
        shared.wowhead_seconds = new_cfg.wowhead_seconds
        # every page reads again; their actions refuse the rows of the old
        # region until they show (ECO-F4/F5/F9)
        shared.set_region(new_cfg.region)
        scheduler.start()
        if folder_changed:
            check_ingame()
        if home_changed and "stats" in runners:
            runners["stats"].request()  # your auction house changed: markets again

    def reload_settings():
        new_cfg, new_problems = load_valid_config(cfg_file)
        if new_problems:
            state["problems"] = new_problems
            status("Settings problem: " + " ".join(new_problems))
            return
        outside = preview_path_problem(new_cfg, state["cfg"], base)
        if outside:   # N-05: a folder edited in config.json while the app runs
            status(f"Settings not reloaded: {outside}")
            return
        apply_config(new_cfg)
        status("Settings reloaded.")

    def save_settings(new_cfg) -> str:
        from .. import archive

        if preview.active():
            new_cfg = preview.sanitize_config(new_cfg)   # the game folders stay empty
            problem = preview_path_problem(new_cfg, state["cfg"], base)
            if problem:
                return problem

        # a new archive folder is checked (an old one is refused when archiving)
        problem = new_cfg.archive_dir != state["cfg"].archive_dir and \
            archive.archive_root_problem(
                new_cfg.data_path(base),
                archive.archive_folder(new_cfg.data_path(base), new_cfg.archive_dir, base))
        if problem:
            return "Archive folder: " + problem
        try:
            save_config(new_cfg, cfg_file)
        except OSError as exc:
            return str(exc)
        if new_cfg.data_path(base) != data_dir:
            QMessageBox.information(window, "Data folder",
                                    "The new data folder is used after you restart the app.")
        apply_config(new_cfg)
        status("Settings saved.")
        return ""

    def export_settings(path: str) -> str:
        """Both settings files into one file (settings.py). Returns a problem or ""."""
        from .. import settings
        try:
            settings.save_bundle(base, path)
        except OSError as exc:
            return str(exc)
        status(f"Settings exported to {path} (without the API client secret).")
        return ""

    def import_settings(path: str) -> str:
        from .. import settings
        try:
            written = settings.restore_bundle(base, path)
        except (settings.BundleError, OSError) as exc:
            return str(exc)
        prefs.reload()  # the window keeps saving its preferences: from the new ones
        reload_settings()
        status(f"Settings imported ({', '.join(written)}; the previous ones are kept as .bak)."
               " Restart the app to see every window setting.")
        return ""

    def clear_database():
        status("Clearing the database...")

        def work(report):
            scheduler.clear_history(db_path, report)
            return "Database cleared. The next download starts a new history."

        shared.run_task("Clearing the database", work,
                        lambda text: (status(text), shared.data_changed.emit()))

    def delete_downloads(scan_ids: list[int]):
        """Database management > Delete selected... (PO review 20-12): a preview of the
        real scope (raw files in the data folder, already archived, missing), two
        confirmations, then download by download: its raw file archived and checked
        BEFORE its rows are removed (scheduler.delete_downloads)."""
        from .. import archive

        title = "Delete downloads"
        root = archive.archive_folder(data_dir, state["cfg"].archive_dir, base)

        def find(report):
            if not db_path.exists():
                return None
            report("checking the raw files of the selected downloads")
            return scheduler.preview_delete_downloads(db_path, scan_ids, data_dir, root)

        def ask(preview):
            if preview is not None:
                # downloads no longer in the database: an interrupted run had finished them
                archive.forget_pending(data_dir, preview.not_found_ids)
            if preview is None or preview.empty:
                status(f"{title}: nothing to delete.")
                QMessageBox.information(window, title, preview.text() if preview is not None
                                        else "There is no database yet.")
                return
            if preview.problem:
                status(f"{title}: refused, {preview.problem}")
                QMessageBox.warning(window, title, preview.text())
                return
            if QMessageBox.warning(
                    window, title, preview.text() + "\n\nDelete these downloads?",
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
                status(f"{title}: cancelled, nothing deleted.")
                return
            if QMessageBox.warning(
                    window, f"{title}: are you sure?",
                    f"The prices of up to {len(preview.scans):,} download(s) are removed from"
                    " the database for good (restoring their raw files later does not bring"
                    " these records back).\n\nReally delete them?",
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
                status(f"{title}: cancelled, nothing deleted.")
                return

            def work(report):
                _n, result = scheduler.delete_downloads(db_path, preview.ids, data_dir, report,
                                                        archive_root=root, preview=preview)
                return result.text()

            status(f"Deleting {len(preview.scans):,} download(s)...")
            shared.run_task(f"Deleting {len(preview.scans):,} download(s)", work,
                            lambda text: (status(text), shared.data_changed.emit()))

        shared.run_task("Checking downloads to delete", find, ask,
                        lambda message: status(f"{title}: {message}"))

    def delete_other_houses():
        """Manual deletion of the other houses of your factions (UX-PO-05): a
        preview first, one confirmation, then exactly what the preview listed."""
        cfg = state["cfg"]
        title = "Remove other auction houses from the database"

        def find(report):
            if not db_path.exists():
                return None
            report("listing what would be deleted")
            return homehouse.preview_other_houses(db_path, cfg.region, cfg.home_houses,
                                                  backup_dir())

        def ask(preview):
            if preview is None or preview.empty:
                text = preview.text() if preview is not None else "There is no database yet."
                status(f"{title}: nothing to delete.")
                QMessageBox.information(window, title, text)
                return
            # one confirmation (PO 20-12): the rows can be restored from the checked
            # backup and the raw downloads are kept, so no typed confirmation here
            if QMessageBox.warning(
                    window, title, preview.text() + "\n\nRemove these rows from the database?",
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
                status(f"{title}: cancelled, nothing deleted.")
                return

            def work(report):
                with scheduler.locked(report):
                    return homehouse.delete_other_houses(db_path, preview, cfg.home_houses,
                                                         backup_dir(), confirmed=True,
                                                         progress=report)

            shared.run_task("Deleting other auction houses", work,
                            lambda text: (status(text), shared.data_changed.emit()))

        shared.run_task("Listing other auction houses", find, ask,
                        lambda message: status(f"{title}: {message}"))

    def archive_market_data(older_than_days: int = 0):
        """Archive of the other houses' raw downloads (PO 20-12, action B): an exact
        preview first, one confirmation, then copy + check + manifest before each
        original is removed. The database is not touched."""
        from .. import archive

        cfg = state["cfg"]
        title = "Archive historical market data"
        root = archive.archive_folder(data_dir, cfg.archive_dir, base)

        def find(report):
            if not db_path.exists():
                return None
            report("listing the raw downloads to archive")
            return archive.preview_archive(db_path, cfg.region, cfg.home_houses, root,
                                           older_than_days)

        def ask(preview):
            if preview is None or preview.empty:
                text = preview.text() if preview is not None else "There is no database yet."
                status(f"{title}: nothing to archive.")
                QMessageBox.information(window, title, text)
                return
            if preview.problem:
                status(f"{title}: refused, {preview.problem}")
                QMessageBox.warning(window, title, preview.text())
                return
            if not preview.enough_space:
                status(f"{title}: not enough free space in {root}.")
                QMessageBox.warning(window, title, preview.text())
                return
            if QMessageBox.question(
                    window, title, preview.text() + "\n\nArchive these files?",
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
                status(f"{title}: cancelled, nothing moved.")
                return

            def work(report):
                with scheduler.locked(report):
                    result = archive.archive_market_data(db_path, preview, cfg.home_houses,
                                                         confirmed=True, progress=report)
                return result.text(str(root))

            shared.run_task("Archiving market data", work,
                            lambda text: (status(text), shared.data_changed.emit()))

        shared.run_task("Listing raw downloads to archive", find, ask,
                        lambda message: status(f"{title}: {message}"))

    def restore_archive(houses: str = "", from_date: str = "", to_date: str = ""):
        """Copies archived raw downloads back (archive.restore): a preview first, one
        confirmation, then exactly the previewed files, alone (scheduler.locked)."""
        from .. import archive

        cfg = state["cfg"]
        title = "Restore from archive"
        root = archive.archive_folder(data_dir, cfg.archive_dir, base)
        flt, problem = archive.restore_filter(cfg.region, houses, from_date, to_date)
        if problem:
            QMessageBox.warning(window, title, problem)
            return

        def find(report):
            return archive.preview_restore(root, data_dir, flt, report)

        def ask(preview):
            text = preview.text()
            if preview.empty:
                status(f"{title}: nothing to restore.")
                QMessageBox.information(window, title, text)
                return
            if cfg.keep_snapshots_days > 0:
                text += (f"\n\nNote: 'Archive raw downloads after' is {cfg.keep_snapshots_days}"
                         f" day(s): restored files stay in the data folder for"
                         f" {archive.RESTORED_GRACE_DAYS} days; after that, those older than"
                         f" {cfg.keep_snapshots_days} day(s) go back to the archive after the"
                         " next download. Set it to 0 (keep in the data folder) to keep them"
                         " there.")
            if QMessageBox.question(
                    window, title, text + "\n\nCopy these files back?",
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
                status(f"{title}: cancelled, nothing copied.")
                return

            def work(report):
                with scheduler.locked(report):
                    return archive.restore(root, data_dir, flt, report,
                                           expected=preview.to_restore).text()

            shared.run_task("Restoring from archive", work,
                            lambda text: (status(text), shared.data_changed.emit()))

        shared.run_task("Listing archived files", find, ask,
                        lambda message: status(f"{title}: {message}"))

    def verify_archive():
        """Checks the archive against its manifest; reads only."""
        from .. import archive

        root = archive.archive_folder(data_dir, state["cfg"].archive_dir, base)

        def work(report):
            with scheduler.locked(report):  # not while an archive run writes to it
                return archive.verify(root, report)

        def done(result):
            status(result.text())
            show = QMessageBox.information if result.clean else QMessageBox.warning
            show(window, "Verify archive", f"{root}\n\n{result.text()}")

        shared.run_task("Verifying the archive", work, done,
                        lambda message: status(f"Verify archive: {message}"))

    def unify_database():
        status("Unify auction houses: checking the stored downloads (waits for a running"
               " download to finish)...")

        def find(report):
            if not db_path.exists():
                return 0, []
            scans = scheduler.count_scans(db_path, report)
            report("looking for duplicate scans")
            return scans, scheduler.find_duplicates(db_path, report)

        def ask(result):
            scans, duplicates = result
            if not scans:
                status("Unify auction houses: there are no downloads stored yet.")
                QMessageBox.information(window, "Unify auction houses",
                                        "There are no downloads stored yet.")
                return
            text = (f"Combine the {scans:,} stored download(s) into auction houses?\n\n"
                    "For every hour, the latest scan of each house is taken and all houses of"
                    " the same server type and faction are added up (PvE Horde...). New downloads are combined automatically."
                    "\n\nIt also checks every stored auction again for cancellations and"
                    " recalculates the selling statistics of every item. With a big database"
                    " this can take a few minutes.")
            if duplicates:
                text += (f"\n\nIt will also delete {len(duplicates):,} duplicate scan(s): newer"
                         " copies identical to the previous scan of the same house.")
            if QMessageBox.question(window, "Unify auction houses", text,
                                    QMessageBox.Yes | QMessageBox.No,
                                    QMessageBox.No) != QMessageBox.Yes:
                status("Unify auction houses cancelled.")
                return
            status("Unify auction houses: combining the stored downloads...")

            def work(report):
                deleted, written, updated, rows = scheduler.unify_factions(
                    db_path, duplicates, status=report)
                return (f"Unify auction houses: done, {written:,} faction-hours combined,"
                        f" {updated:,} auction result(s) updated, statistics for {rows:,}"
                        f" market(s)" + (f", {deleted:,} duplicate scan(s) removed."
                                         if deleted else "."))

            shared.run_task("Unify auction houses", work,
                            lambda t: (status(t), shared.data_changed.emit()))

        shared.run_task("Unify auction houses", find, ask, text="counting the stored downloads")

    # -- statistics: their own process, after every saved download (statsjob.py) --
    stats_state = {"report": None}

    def stats_start() -> None:
        stats_state["report"] = shared.thread_task("Statistics", "starting")
        work_state.started("stats")

    def stats_progress(text, done=None, total=None) -> None:
        report = stats_state["report"]
        work_state.step("stats", text)
        if report is not None:
            report(text, done, total)

    def stats_work(cancel):
        # report 45 C1: the revision first, then the settings (a change saved in
        # between makes the run's export older, never newer, than it is)
        settings_rev = shared.sync.settings_rev
        return stats_job.run({"db_path": str(db_path), "cfg": state["cfg"],
                              "base_dir": str(base), "settings_rev": settings_rev},
                             progress=stats_progress, cancel=cancel)

    def stats_done(result, error: str) -> None:
        report = stats_state["report"]
        if report is not None:
            report.end()
        work_state.done("stats", error)
        shared.post(lambda: stats_finished(result, error))

    def stats_finished(result, error: str) -> None:
        if error:
            status(f"Statistics: {error}. They are computed again after the next download.")
            return
        if not result.ran:
            return
        status(result.text())
        if result.more_pending:
            runners["stats"].request()
        # report 45 C1: its export may have been left out (settings changed
        # meanwhile) or have failed: the window sends what Data.lua misses
        shared.sync.check()
        shared.data_changed.emit()  # the new statistics are published: read them again
        notify_flips_and_alerts()

    runners["stats"] = Runner("stats", gate, stats_work, stats_done,
                              min_gap=lambda: background.STATS_MIN_GAP_MINUTES * 60,
                              on_start=stats_start)

    # -- in-game scans: the addon files, their own process (addonjob.py) -----------
    watch = {"busy": False, "next": 0.0, "problem": "", "files": True, "step": "",
             "pending": False, "manual": False}

    def broker_imported() -> None:
        """New holdings, posts or purchases: Portfolio and Today read them again."""
        shared.mark_dirty("portfolio", "home", "gold")
        if window is not None:
            refresh_after_import(window)

    def addon_folders():
        return state["cfg"].wow_addons_path, state["cfg"].wow_savedvariables_path

    def check_ingame(manual: bool = False, after_download: bool = False) -> None:
        if preview.active():   # N-05: the game folders are never read or changed
            if manual:
                status(preview.disabled_text("Import in-game"))
            return
        folder, saved = addon_folders()
        if not (folder or saved):
            if manual:
                status("In-game scans: choose the AddOns or the SavedVariables folder in"
                       " Settings first.")
            return
        if watch["busy"]:
            if manual:
                status("In-game scans: a check is already running"
                       + (f" ({watch['step']})." if watch["step"] else "."))
            return
        watch["manual"] = watch["manual"] or manual
        if manual:
            status("In-game scans: looking for a new addon file...")
        runners["addon"].request()

    addon_state = {"report": None}

    def addon_start() -> None:
        watch["busy"] = True
        watch["step"] = "looking for a new addon file"
        addon_state["report"] = shared.thread_task("In-game scans", watch["step"])
        work_state.started("addon", watch["step"])
        shared.post(lambda: window is not None and window.ingame_busy_changed())

    def addon_progress(text, done=None, total=None) -> None:
        watch["step"] = text
        work_state.step("addon", text)
        report = addon_state["report"]
        if report is not None:
            report(text, done, total)
        shared.post(lambda: window is not None and window.ingame_busy_changed())

    def addon_work(cancel):
        if preview.active():
            return None
        folder, saved = addon_folders()
        if not (folder or saved):
            return None
        return addon_job.run({"addons_path": folder, "saved_path": saved,
                              "data_dir": str(data_dir), "db_path": str(db_path),
                              "region": state["cfg"].region,
                              "analysis": state["cfg"].analysis,
                              "tsm_path": state["cfg"].tsm_path,
                              "free_imported": getattr(state["cfg"],
                                                       "scanner_free_imported", True)},
                             progress=addon_progress, cancel=cancel)

    def addon_done(result, error: str) -> None:
        watch["next"] = time.time() + background.ADDON_CHECK_MINUTES * 60
        report = addon_state["report"]
        if report is not None:
            report.end()
        work_state.done("addon", error)
        shared.post(lambda: addon_finished(result, error))

    def addon_finished(result, error: str) -> None:
        manual = watch["manual"]
        watch.update(busy=False, step="", manual=False, pending=False)
        if error:
            watch["problem"] = error
            status(f"In-game scans failed: {error}")
        if result is None or result.check is None:
            if window is not None:
                window.ingame_busy_changed()
            return
        if result.broker_line:
            shared.add_log(f"{time.strftime('%H:%M:%S')}  {result.broker_line}")
            broker_imported()
            shared.mark_dirty("crafting")
            shared.mark_dirty("shuffle")
        shared.sync.check()   # the import changed a list (report 45 C1): send it
        if getattr(result, "note_line", ""):
            shared.add_log(f"{time.strftime('%H:%M:%S')}  {result.note_line}")
        if getattr(result, "tsm_line", ""):
            shared.add_log(f"{time.strftime('%H:%M:%S')}  {result.tsm_line}")
            shared.mark_dirty("crafting")
            shared.mark_dirty("shuffle")
        if getattr(result, "own_results", 0) and statsjob.RECALIBRATE_ON_OWN_RESULTS:
            runners["stats"].request()  # recalibrate with the new results of your auctions
        elif result.check.new_scans:
            runners["stats"].request()  # a new scan may show your auction house (homehouse.py)
        check = result.check
        watch["problem"] = check.problem
        watch["files"] = bool(check.files) or bool(shared.data.ingame_status()["last_copy_at"])
        if manual or check.copied or check.problem:
            status(check.text())
        if check.new_scans or check.rematched:
            shared.data_changed.emit()
        elif window is not None:
            if check.copied:
                window.refresh_ingame()  # the time of the last copy
            window.ingame_busy_changed()
        if check.new_scans and tray is not None:
            tray.showMessage("Auction Forever: in-game scan",
                             f"{check.new_scans} new in-game scan(s) read from the addon"
                             " file and matched with the API.",
                             QSystemTrayIcon.Information, 10000)

    runners["addon"] = Runner("addon", gate, addon_work, addon_done,
                              interval=lambda: background.ADDON_CHECK_MINUTES * 60,
                              on_start=addon_start)

    # -- backups: their own process, when due or asked (backup.py) ---------------
    backup_state = {"report": None, "force": False}

    def backup_dir() -> Path:
        return backup.backup_folder(data_dir, state["cfg"].backup_dir)

    def backup_work(cancel):
        force, backup_state["force"] = backup_state["force"], False
        if preview.active():   # N-05: no backups in preview
            return None
        if not force and not backup.due(backup_dir()):
            return None
        backup_state["report"] = shared.thread_task("Backup", "starting")
        return backup_job.run({"db_path": str(db_path), "folder": str(backup_dir()),
                               "force": True, "analysis": state["cfg"].analysis,
                               "settings_base": str(base)},
                              progress=lambda *a: backup_state["report"](*a), cancel=cancel)

    def backup_done(result, error: str) -> None:
        report, backup_state["report"] = backup_state["report"], None
        if report is not None:
            report.end()
        if error:
            log.warning("Backup failed: %s", error)
        if result is not None or error:
            shared.post(lambda: (status(result.text() if result else f"Backup failed: {error}"),
                                 window is not None and window.pages["settings"].refresh()))

    def backup_now() -> None:
        backup_state["force"] = True
        status("Backup: starting (it runs in the background)...")
        runners["backup"].request()

    runners["backup"] = Runner("backup", gate, backup_work, backup_done,
                               interval=lambda: 3600)

    def open_ingame_folder():
        folder = data_dir / "addon-files"
        folder.mkdir(parents=True, exist_ok=True)
        open_path(folder)

    def set_theme(mode: str) -> None:
        prefs["theme"] = mode
        apply_theme(app, mode)
        if window is not None:
            window.data_changed()

    def toggle_theme() -> None:
        set_theme("light" if is_dark(prefs["theme"]) else "dark")

    # -- data folder (Settings) ---------------------------------------------
    def data_usage():
        """(folder, usage, old folder or None, its size), read in a thread."""
        from .. import datamove

        old = prefs["old_data_dir"]
        old_path = Path(old) if old else None
        if old_path is not None and (not old_path.exists()
                                     or old_path.resolve() == data_dir.resolve()):
            old_path = None
        old_size = datamove.folder_usage(old_path)["total"] if old_path else 0
        return data_dir, datamove.folder_usage(data_dir), old_path, old_size

    def move_data(target: Path):
        from .. import datamove

        if shared.busy("Moving the data"):
            return
        usage = datamove.folder_usage(data_dir)
        problem = datamove.target_problem(data_dir, target, usage["total"])
        if problem:
            QMessageBox.warning(window, "Move data", problem)
            return
        if QMessageBox.question(
                window, "Move data",
                f"Copy all the data ({datamove.size_text(usage['total'])}) from\n{data_dir}\n"
                f"to\n{target}\n\nDownloads wait until it is done. The copy is checked, then"
                " the app uses the new folder after a restart. The old folder is kept until"
                " you delete it.\n\nMove the data now?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        def work(report):
            # Alone: the download, the statistics and the addon import wait.
            with scheduler.locked(report):
                result = datamove.move_data(data_dir, target, report)
                new_cfg = dataclasses.replace(state["cfg"], data_dir=str(target))
                save_config(new_cfg, cfg_file)
                state["cfg"] = new_cfg
                stop_background()  # nothing into the old folder before the restart
            return result

        def done(result):
            prefs["old_data_dir"] = str(data_dir)
            log.info("Data moved to %s: %d files, %s in %.0f s", target, result["files"],
                     datamove.size_text(result["bytes"]), result["seconds"])
            QMessageBox.information(
                window, "Move data",
                f"The data was copied to {target} and checked.\n\nThe app restarts now to"
                " use it. The old folder is kept: delete it in Settings (Delete old copy...)"
                " once you have checked that everything is there.")
            restart()

        def failed(message):
            QMessageBox.warning(window, "Move data",
                                f"The data was not moved; the app goes on with the current"
                                f" folder.\n\n{message}")

        shared.run_task("Moving the data", work, done, failed)

    def delete_old_data():
        from .. import datamove

        old = prefs["old_data_dir"]
        if not old or not Path(old).exists() or shared.busy("Deleting the old data"):
            return
        from .. import archive

        also_keep = [archive.archive_folder(data_dir, state["cfg"].archive_dir, base),
                     backup_dir()]
        problem = datamove.delete_problem(Path(old), data_dir, also_keep)
        if problem:
            QMessageBox.warning(window, "Delete old copy", problem)
            return
        size = datamove.size_text(datamove.folder_usage(Path(old))["total"])
        for text in (f"Delete the old data folder\n{old}\n({size})?\n\nThe app uses"
                     f" {data_dir} now.",
                     f"Really delete {old} and everything in it? This cannot be undone."):
            if QMessageBox.warning(window, "Delete old copy", text,
                                   QMessageBox.Yes | QMessageBox.No,
                                   QMessageBox.No) != QMessageBox.Yes:
                return

        def done(freed):
            prefs["old_data_dir"] = ""
            status(f"Old data folder deleted ({datamove.size_text(freed)} freed).")
            window.pages["settings"].refresh()

        shared.run_task("Deleting the old data", lambda report: datamove.delete_folder(
            Path(old), data_dir, report, also_keep=also_keep), done,
            lambda message: QMessageBox.warning(window, "Delete old copy", message))

    def restart():
        from PySide6.QtCore import QProcess

        QProcess.startDetached(sys.executable, restart_command(sys.argv[1:]))
        quit_app()

    def switch_restart():
        """The layout switch (UX N-10): the quit check already ran
        (host.switch_shell); the background jobs end BEFORE the new process
        starts, so downloads and imports never run twice at once."""
        from PySide6.QtCore import QProcess

        shut_down()
        QProcess.startDetached(sys.executable, restart_command(sys.argv[1:]))
        app.quit()

    def stop_background() -> None:
        """End the download, the statistics and the addon import (their
        processes too). A job stopped half way published nothing."""
        scheduler.stop()
        for runner in runners.values():
            runner.stop()
        for job in (stats_job, addon_job, backup_job):
            job.stop()

    def quit_app():
        # report 45 C1: changes still being saved or not sent yet: flush or ask
        if not shared.quit_check(window):
            return
        shut_down()
        app.quit()

    def shut_down():
        stop_background()
        if shared.crawler is not None:
            shared.crawler.stop()
        if window is not None:
            prefs["window"] = bytes(window.saveGeometry().toBase64()).decode()
        if tray is not None:
            tray.hide()

    def show_window():
        window.showNormal()
        window.raise_()
        window.activateWindow()

    def jobs_now() -> dict:
        """What each background job is doing, for the data status light."""
        jobs = {"download": freshness.download_state(scheduler.progress_snapshot())}
        for name in ("stats", "addon"):
            state = work_state.get(name)
            state.pending = runners[name].pending() if name in runners else False
            jobs[name] = state
        return jobs

    shared.actions.update({
        "work_state": jobs_now,
        "download": scheduler.run_now,
        "download_error": lambda: (scheduler.last_status.split(": ", 1)[-1]
                                   if scheduler.last_status.startswith("Last run failed")
                                   else ""),
        "progress": scheduler.progress_snapshot,
        "interval": lambda: state["cfg"].interval_minutes,
        "problems": lambda: state["problems"],
        "config": lambda: state["cfg"],
        "save_config": save_settings,
        "reload": reload_settings,
        "edit_config": lambda: open_path(cfg_file),
        "export_settings": export_settings,
        "import_settings": import_settings,
        "base": lambda: base,
        "data_folder": open_data_folder,
        "open_log": lambda: open_path(base / "auction_forever.log"),
        "profiling": set_profiling,
        "open_profiling": open_profiling_folder,
        "data_usage": data_usage,
        "move_data": move_data,
        "delete_old_data": delete_old_data,
        "clear_db": clear_database,
        "delete_downloads": delete_downloads,
        "delete_other_houses": delete_other_houses,
        "archive_market_data": archive_market_data,
        "restore_archive": restore_archive,
        "verify_archive": verify_archive,
        "unify": unify_database,
        "theme": set_theme,
        "toggle_theme": toggle_theme,
        "quit": quit_app,
        "hide_on_close": lambda: tray is not None,
        "ingame_check": lambda manual=True: check_ingame(manual),
        "ingame_state": lambda: dict(watch),
        "ingame_folder": open_ingame_folder,
        "backup_now": backup_now,
        "backup_status": lambda: backup.status_text(backup_dir()),
        # UX N-10: Try the new layout / Back to the classic layout
        "switch_shell": lambda target: host.switch_shell(shared, prefs, target,
                                                         switch_restart),
    })
    if preview.active():   # N-05: the actions that are off only say so
        from . import preview_ui
        preview_ui.wrap_actions(shared.actions, status)
        preview_ui.guard_dialogs()
    window, fallback = make_window(shared, prefs, classic)
    if preview.active():
        preview_ui.apply(window)

    def after_download(text: str) -> None:
        status(text)
        if tray is not None:
            tray.setToolTip(f"Auction Forever\n{text}"[:120])
        result = scheduler.last_result
        if result is not None and result.houses_saved:
            shared.data_changed.emit()  # new data: the pages read it again
        elif window is not None:
            window.refresh_status()  # nothing new: no page is read again
        if result is not None and result.houses_saved:
            check_ingame(after_download=True)  # match the in-game scans with the new data

    def notify_flips_and_alerts() -> None:
        """After new statistics: the flips and the watchlist price alerts."""
        flips = shared.check_flip_notices()
        if flips and tray is not None:
            lines = [f"{f['name']}: buy {f['units']:,} up to {fmt.format_money(f['max_buy'])},"
                     f" profit {fmt.format_money(f['profit'])}" for f in flips[:5]]
            more = f"\n... and {len(flips) - 5} more" if len(flips) > 5 else ""
            tray.showMessage("Auction Forever: flips", "\n".join(lines) + more,
                             QSystemTrayIcon.Information, 15000)
        alerts = shared.check_alerts()
        if alerts and tray is not None:
            lines = [f"{a.name}: {fmt.format_money(a.price)} ({a.reason})" for a in alerts[:5]]
            more = f"\n... and {len(alerts) - 5} more" if len(alerts) > 5 else ""
            tray.showMessage("Auction Forever: price alert", "\n".join(lines) + more,
                             QSystemTrayIcon.Information, 15000)

    # called from the download thread
    scheduler.on_status = lambda text: shared.post(lambda: after_download(text))

    if tray is not None:
        menu = QMenu()
        menu.addAction("Open window", show_window)
        for text, fn in (("Download now", scheduler.run_now),
                         ("Check in-game scans now", lambda: check_ingame(True))):
            act = menu.addAction(text, fn)
            if preview.active():
                act.setEnabled(False)
                act.setText(f"{text} ({preview.DISABLED})")
        menu.addAction("Open data folder", open_data_folder)
        # The switch (plan 25 §5): the classic window has it here and in
        # Settings › Window, the new one in its top bar too.
        other = host.CLASSIC if window.SHELL == host.NEW else host.NEW
        menu.addAction("Open classic interface" if other == host.CLASSIC
                       else host.SWITCH_TEXT[host.NEW],
                       lambda: (show_window(), window.switch_layout(other)))
        menu.addSeparator()
        menu.addAction("Quit", quit_app)
        tray.setContextMenu(menu)
        tray.setToolTip("Auction Forever")
        tray.activated.connect(lambda reason: show_window() if reason in (
            QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick) else None)
        tray.messageClicked.connect(lambda: (show_window(), window.go("watchlist")))
        tray.show()
    else:
        app.setQuitOnLastWindowClosed(True)
        app.aboutToQuit.connect(stop_background)

    def backfill(report):
        """Complete what scans saved by older versions miss (in the background).
        Statistics never computed are left to the statistics job."""
        from ..history import HistoryDB

        from .. import migrations

        if not db_path.exists():
            return 0
        try:  # before the database is compacted, split or opened (review of PR 138)
            migrations.require_complete()
        except RuntimeError as exc:
            log.error("%s", exc)
            shared.post(lambda t=str(exc): status(t))
            return 0
        with scheduler.locked(report):
            # First start of the version with the compact auctions table
            # (compact.py): rebuilt in place, then the file is shrunk.
            if compact.needs_upgrade(db_path):
                shared.post(lambda: status("Making the auctions table smaller (first start of"
                                           " this version, 15 to 30 minutes)..."))
                try:
                    text = compact.upgrade(db_path, report)
                except (sqlite3.Error, RuntimeError, OSError) as exc:
                    log.exception("Compacting the auctions table failed")
                    text = (f"The auctions table was not made smaller ({exc}); it is unchanged"
                            " and is tried again at the next start.")
                log.info(text)
                shared.post(lambda t=text: status(t))
            if compact.vacuum_pending(db_path):
                text = compact.give_space_back(db_path, report)
                if text:
                    log.info(text)
                    shared.post(lambda t=text: status(t))
            # First start of the version with stats.db or addon.db: split the
            # database (after a checked backup), alone. Takes a while on a big one;
            # after the compact table above, so the backup is small.
            if any(dbfiles.needs_split(db_path, p) for p in dbfiles.PARTS):
                shared.post(lambda: status("Splitting the database into separate files"
                                           " (first start of this version, backup first)..."))
                text = backup.split_database(db_path, backup_dir(), report)
                log.info(text)
                shared.post(lambda: status(text))
            # "Download only my house" never deletes anything here (UX-PO-05): it only
            # filters the downloads. Deleting the other houses is a manual action
            # with a preview (Maintenance, homehouse.delete_other_houses).
            db = HistoryDB(db_path)
            try:
                report("checking the stored totals")
                fixed = db.backfill_totals()
                if db.needs_unify():
                    shared.post(lambda: status("Combining the stored downloads into auction houses"
                                               " (first start of this version)..."))
                    report("combining the stored downloads into auction houses")
                    fixed += db.unify_factions()
            finally:
                db.close()
        return fixed

    def backfilled(fixed) -> None:
        if fixed:
            shared.data_changed.emit()
        shared.sync.check()   # changes saved before the last quit and not sent
        # Statistics left by a download that was stopped, or never computed.
        runners["stats"].request()

    shared.run_task("Preparing the database", backfill, backfilled,
                    lambda _message: runners["stats"].request())
    for runner in runners.values():
        runner.start()
    QTimer.singleShot(3000, check_ingame)
    # report 45 B2a, third review P2-5: a limit changed outside Settings (config
    # edited by hand) is audited at start too, not only at the next save
    QTimer.singleShot(5000, lambda: shared.store.note_auto_spend(state["cfg"].region))
    QTimer.singleShot(60_000, runners["backup"].request)  # one is due? (then every hour)
    window.show()
    if fallback:   # said once: the choice went back to classic
        shared.add_log(f"{time.strftime('%H:%M:%S')}  The new layout failed to start: {fallback}")
        box = QMessageBox(QMessageBox.Warning, "Auction Forever",
                          host.FALLBACK_TEXT.format(reason=fallback), QMessageBox.Ok, window)
        box.setAttribute(Qt.WA_DeleteOnClose)
        box.open()
    if state["problems"]:
        status("Settings problem: " + " ".join(state["problems"]))
        window.go("settings")
    elif preview.active():
        status(f"{preview.BAND_TEXT}: downloads, in-game import, exports to the addon and"
               f" backups are off. Copy: {preview.root()}")
    else:
        status("Starting the downloads...")
        scheduler.start()
    return app.exec()
