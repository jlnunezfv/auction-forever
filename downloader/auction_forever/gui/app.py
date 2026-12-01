"""Starts the window and the tray icon, and connects them to the downloader."""

from __future__ import annotations

import logging
import sys
import time
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon

from .. import broker_export, fmt, ingame
from ..config import save_config
from ..worker import ProcessDownloader
from ..prefs import Prefs
from ..scheduler import Scheduler
from .core import Shared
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


def run_gui(base: Path, cfg_file: Path, load_valid_config, open_path) -> int:
    """The window plus a tray icon. Closing the window keeps the app in the tray."""
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("Auction Forever")
    app.setQuitOnLastWindowClosed(False)
    icon = make_icon()
    app.setWindowIcon(icon)

    state = {}
    state["cfg"], state["problems"] = load_valid_config(cfg_file)
    cfg = state["cfg"]
    scheduler = Scheduler(lambda c=cfg: ProcessDownloader(c, base_dir=base), cfg.interval_minutes)
    data_dir = cfg.data_path(base)
    db_path = data_dir / "history.db"
    prefs = Prefs(base / "prefs.json")
    apply_theme(app, prefs["theme"])

    tray_ok = QSystemTrayIcon.isSystemTrayAvailable()
    shared = Shared(db_path, prefs, region=cfg.region)
    shared.wowhead_seconds = cfg.wowhead_seconds
    window: MainWindow | None = None
    tray = QSystemTrayIcon(icon) if tray_ok else None

    def status(text: str) -> None:
        shared.status.emit(text)

    def open_data_folder():
        data_dir.mkdir(parents=True, exist_ok=True)
        open_path(data_dir)

    def apply_config(new_cfg) -> None:
        folder_changed = (new_cfg.wow_addons_path, new_cfg.wow_savedvariables_path) != \
            (state["cfg"].wow_addons_path, state["cfg"].wow_savedvariables_path)
        state["cfg"] = new_cfg
        state["problems"] = []
        scheduler.reload(lambda c=new_cfg: ProcessDownloader(c, base_dir=base),
                         new_cfg.interval_minutes)
        shared.wowhead_seconds = new_cfg.wowhead_seconds
        shared.data.region = new_cfg.region
        scheduler.start()
        if folder_changed:
            check_ingame()

    def reload_settings():
        new_cfg, new_problems = load_valid_config(cfg_file)
        if new_problems:
            state["problems"] = new_problems
            status("Settings problem: " + " ".join(new_problems))
            return
        apply_config(new_cfg)
        status("Settings reloaded.")

    def save_settings(new_cfg) -> str:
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

    def clear_database():
        status("Clearing the database...")

        def work(report):
            scheduler.clear_history(db_path, report)
            return "Database cleared. The next download starts a new history."

        shared.run_task("Clearing the database", work,
                        lambda text: (status(text), shared.data_changed.emit()))

    def delete_downloads(scan_ids: list[int]):
        status(f"Deleting {len(scan_ids):,} download(s)...")

        def work(report):
            scans, files = scheduler.delete_downloads(db_path, scan_ids, data_dir, report)
            return (f"Deleted {scans:,} download(s)"
                    + (f" and {files:,} raw file(s)." if files else "."))

        shared.run_task(f"Deleting {len(scan_ids):,} download(s)", work,
                        lambda text: (status(text), shared.data_changed.emit()))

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

    # -- in-game scans: the addon file, checked every 5 minutes (ingame.py) --
    watch = {"busy": False, "next": 0.0, "problem": "", "files": True, "step": "",
             "pending": False}

    def check_ingame(manual: bool = False, after_download: bool = False) -> None:
        folder = state["cfg"].wow_addons_path
        saved = state["cfg"].wow_savedvariables_path
        watch["next"] = time.time() + ingame.CHECK_MINUTES * 60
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
        watch["busy"] = True
        watch["step"] = "looking for a new addon file"
        if manual:
            status("In-game scans: looking for a new addon file...")
        region = state["cfg"].region
        if window is not None:
            window.ingame_busy_changed()
        report = shared.start_task("In-game scans", watch["step"])

        def set_step(text: str) -> None:
            watch["step"] = text
            report(text)
            shared.post(lambda: (status(f"In-game scans: {text}..."),
                                 window is not None and window.ingame_busy_changed()))

        def work():
            # Never wait for a running download (it can take minutes): the
            # check runs again as soon as the download ends.
            if not scheduler.run_lock.acquire(blocking=False):
                return None
            try:
                return ingame.check(folder, data_dir, db_path, region, saved_path=saved,
                                    log_step=set_step)
            finally:
                scheduler.run_lock.release()

        def finished(result, error: str = "") -> None:
            report.end()
            watch["busy"] = False
            watch["step"] = ""
            if error:
                watch["problem"] = error
                status(f"In-game scans failed: {error}")
            elif result is None:
                watch["pending"] = True
                if manual:
                    status("In-game scans: a download is running; checked when it ends.")
            if result is None:
                if window is not None:
                    window.ingame_busy_changed()
                return
            done(result)

        def done(result) -> None:
            watch["problem"] = result.problem
            watch["files"] = bool(result.files) or bool(shared.data.ingame_status()["last_copy_at"])
            if manual or result.copied or result.problem:
                status(result.text())
            if result.new_scans or result.rematched:
                shared.data_changed.emit()
            elif window is not None:
                if result.copied:
                    window.refresh_ingame()  # the time of the last copy
                window.ingame_busy_changed()
            if result.new_scans and tray is not None:
                tray.showMessage("Auction Forever: in-game scan",
                                 f"{result.new_scans} new in-game scan(s) read from the addon"
                                 " file and matched with the API.",
                                 QSystemTrayIcon.Information, 10000)

        def run():
            try:
                result = work()
            except Exception as exc:  # shown, and the button never stays on "Checking..."
                log.exception("In-game scans failed")
                message = str(exc) or type(exc).__name__
                shared.post(lambda: finished(None, message))
                return
            shared.post(lambda: finished(result))

        import threading

        threading.Thread(target=run, name="in-game scans", daemon=True).start()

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

    def quit_app():
        scheduler.stop()
        if shared.crawler is not None:
            shared.crawler.stop()
        if window is not None:
            prefs["window"] = bytes(window.saveGeometry().toBase64()).decode()
        if tray is not None:
            tray.hide()
        app.quit()

    def show_window():
        window.showNormal()
        window.raise_()
        window.activateWindow()

    shared.actions.update({
        "download": scheduler.run_now,
        "progress": scheduler.progress_snapshot,
        "interval": lambda: state["cfg"].interval_minutes,
        "problems": lambda: state["problems"],
        "config": lambda: state["cfg"],
        "save_config": save_settings,
        "reload": reload_settings,
        "edit_config": lambda: open_path(cfg_file),
        "base": lambda: base,
        "data_folder": open_data_folder,
        "open_log": lambda: open_path(base / "auction_forever.log"),
        "clear_db": clear_database,
        "delete_downloads": delete_downloads,
        "unify": unify_database,
        "theme": set_theme,
        "toggle_theme": toggle_theme,
        "quit": quit_app,
        "hide_on_close": lambda: tray is not None,
        "ingame_check": lambda manual=True: check_ingame(manual),
        "ingame_state": lambda: dict(watch),
        "ingame_folder": open_ingame_folder,
    })
    window = MainWindow(shared)

    def after_download(text: str) -> None:
        status(text)
        if tray is not None:
            tray.setToolTip(f"Auction Forever\n{text}"[:120])
        result = scheduler.last_result
        if result is not None and result.houses_saved:
            shared.data_changed.emit()  # new data: the pages read it again
        elif window is not None:
            window.refresh_status()  # nothing new: no page is read again
        watch["pending"] = False
        check_ingame(after_download=True)  # match the in-game scans with the new data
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
        menu.addAction("Download now", scheduler.run_now)
        menu.addAction("Check in-game scans now", lambda: check_ingame(True))
        menu.addAction("Open data folder", open_data_folder)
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
        app.aboutToQuit.connect(scheduler.stop)

    def backfill(report):
        """Complete what scans saved by older versions miss (in the background)."""
        from ..history import HistoryDB

        if not db_path.exists():
            return 0
        with scheduler.locked(report):
            db = HistoryDB(db_path)
            try:
                report("checking the stored totals")
                fixed = db.backfill_totals()
                if db.needs_unify():
                    shared.post(lambda: status("Combining the stored downloads into auction houses"
                                               " (first start of this version)..."))
                    report("combining the stored downloads into auction houses")
                    fixed += db.unify_factions()
                if db.needs_kpis():
                    shared.post(lambda: status("Computing the selling statistics of every"
                                               " item (first start of this version)..."))
                    fixed += db.compute_kpis(progress=lambda done, total: report(
                        "computing the selling statistics house by house", done, total))
                    # New statistics: send them to Price Broker Forever at once.
                    report("sending prices to Price Broker Forever")
                    broker_export.export_after_download(db.conn, state["cfg"], base,
                                                        db_path.parent)
            finally:
                db.close()
        return fixed

    shared.run_task("Preparing the database", backfill,
                    lambda fixed: fixed and shared.data_changed.emit())
    ingame_timer = QTimer(app, interval=ingame.CHECK_MINUTES * 60 * 1000)
    ingame_timer.timeout.connect(check_ingame)
    ingame_timer.start()
    QTimer.singleShot(3000, check_ingame)
    window.show()
    if state["problems"]:
        status("Settings problem: " + " ".join(state["problems"]))
        window.go("settings")
    else:
        status("Starting the downloads...")
        scheduler.start()
    return app.exec()
