"""Entry point: the window with a tray icon (default), or console mode with --no-tray / --once."""

from __future__ import annotations

import sqlite3
import argparse
import logging
import os
import subprocess
import sys
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path

from . import __version__
from .config import Config, ConfigError, app_dir, config_path, load_config
from .downloader import Downloader
from .scheduler import Scheduler

log = logging.getLogger("auction_forever")


def setup_logging(base: Path) -> None:
    handlers: list[logging.Handler] = [
        RotatingFileHandler(base / "auction_forever.log", maxBytes=1_000_000,
                            backupCount=2, encoding="utf-8")
    ]
    if sys.stderr is not None:  # the windowed .exe has no console
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.INFO, handlers=handlers,
                        format="%(asctime)s %(levelname)s %(message)s")


def open_path(path: Path) -> None:
    """Open a file or folder with the default program."""
    if sys.platform.startswith("win"):
        os.startfile(path)  # noqa: S606 - local, user-owned path
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


def load_valid_config(cfg_file: Path):
    try:
        cfg, created = load_config(cfg_file)
    except ConfigError as exc:
        log.error("Config problem: %s", exc)
        return Config(), [f"{exc} Fix the file (or delete it to start again)."]
    if created:
        log.info("Created %s with default settings.", cfg_file)
    problems = cfg.validate()
    for p in problems:
        log.error("Config problem: %s", p)
    return cfg, problems


def run_window(base: Path, cfg_file: Path, classic: bool = False) -> int:
    """The window plus a tray icon (PySide6). Closing the window keeps the app in the tray.
    classic: --classic, the classic window whatever interface was chosen."""
    from .gui.app import run_gui

    return run_gui(base, cfg_file, load_valid_config, open_path, classic=classic)


def run_console(base: Path, cfg_file: Path, once: bool) -> int:
    from . import listsync

    # report 45 C1: the settings revision is read before the settings and kept
    # with them: this process's exports never pass for newer settings
    cfg, problems, settings_rev = listsync.load_settings(
        load_valid_config, cfg_file, lambda c: c.data_path(base) / "history.db")
    if problems:
        print(f"Please edit {cfg_file} and run again.")
        return 2
    from . import statsjob

    db_path = cfg.data_path(base) / "history.db"
    from . import backup, compact, migrations

    try:  # before any database file is opened, split or created
        migrations.require_complete()
    except RuntimeError as exc:
        log.error("%s", exc)
        print(exc)
        return 3

    for step in (compact.upgrade, compact.give_space_back):  # first start of the compact table
        try:
            text = step(db_path, lambda text, done=None, total=None: log.info("Database: %s", text))
        except (sqlite3.Error, RuntimeError, OSError) as exc:
            log.exception("Database upgrade failed")
            text = f"The auctions table was not made smaller ({exc}); tried again at the next start."
        if text:
            print(text)

    text = backup.split_database(  # first start of the version with stats.db / addon.db
        db_path, backup.backup_folder(cfg.data_path(base), cfg.backup_dir),
        lambda text, done=None, total=None: log.info("Database: %s", text))
    if text:
        print(text)

    def statistics() -> None:
        """The console has no separate processes: the statistics run here."""
        try:
            statsjob.run(lambda text, done=None, total=None: log.info("Statistics: %s", text),
                         lambda: False, str(db_path), cfg, str(base),
                         settings_rev=settings_rev)
        except Exception:
            log.exception("Statistics failed")

    def after(text: str) -> None:
        if text.startswith("Last run ") and scheduler.last_result is not None \
                and scheduler.last_result.houses_saved:
            statistics()

    scheduler = Scheduler(lambda: Downloader(cfg, base_dir=base), cfg.interval_minutes,
                          on_status=after)
    if once:
        result = scheduler.run_once()
        return 0 if result and not result.errors else 1
    scheduler.start()
    print(f"Downloading every {cfg.interval_minutes} minutes. Press Ctrl+C to stop.")
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        scheduler.stop()
    return 0


PREVIEW_REFUSED = 4   # exit code: preview did not start (preview.py)


def refuse_preview(text: str) -> int:
    """Says why preview does not start (a message box: the windowed .exe has
    no console) and returns the exit code. Nothing is written."""
    if sys.stderr is not None:
        print(text, file=sys.stderr)
    if os.environ.get("QT_QPA_PLATFORM") != "offscreen":
        try:
            from PySide6.QtWidgets import QApplication, QMessageBox
            app = QApplication.instance() or QApplication(sys.argv)
            QMessageBox.critical(None, "Auction Forever: preview", text)
            del app
        except Exception:   # noqa: BLE001 - no window possible: the text was printed
            pass
    return PREVIEW_REFUSED


def start_preview(args) -> int:
    """--preview FOLDER (or a parent's AUCTION_FOREVER_PREVIEW): turns the
    safe test mode on before anything is written, and refuses to start
    (PREVIEW_REFUSED) when the folder or a setting could lead outside it.
    0 = go on (in preview or not)."""
    from . import preview, settings

    try:
        folder = preview.requested(args.preview)
        if not folder:
            return 0
        if args.config:   # read from where it was given, not from the copy (chdir)
            args.config = Path(os.path.abspath(args.config))
        problem = preview.installation_problem(folder, app_dir())   # before preview is on
        if problem:
            return refuse_preview(f"Auction Forever did not start in preview: {problem}")
        root = preview.activate(folder, clean_tmp=True)
    except (preview.PreviewError, OSError) as exc:
        return refuse_preview(f"Auction Forever did not start in preview: {exc}")
    if args.once or args.no_tray:
        return refuse_preview("Preview runs only with the window (no --once or --no-tray):"
                              " the console mode downloads.")
    cfg_file = args.config or config_path(root)
    problems = preview.settings_problems(root, cfg_file, settings.prefs_path(root))
    if problems:
        return refuse_preview(preview.refusal_text(problems))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Auction Forever downloader " + __version__)
    parser.add_argument("--once", action="store_true", help="download once and exit")
    parser.add_argument("--no-tray", action="store_true", help="run in the console, no tray icon")
    parser.add_argument("--config", type=Path, help="path to config.json")
    parser.add_argument("--preview", metavar="FOLDER",
                        help="safe test mode on a COPY of the app folder: nothing is written"
                             " outside FOLDER (no import, export, download, backup or addon"
                             " install)")
    parser.add_argument("--classic", action="store_true",
                        help="open the classic window, whatever layout was chosen (a restart"
                             " of the app drops this option)")
    args = parser.parse_args(argv)

    refused = start_preview(args)
    if refused:
        return refused
    base = app_dir()
    cfg_file = args.config or config_path(base)
    setup_logging(base)
    log.info("Auction Forever downloader %s, settings: %s", __version__, cfg_file)
    if args.once or args.no_tray:
        return run_console(base, cfg_file, args.once)
    if args.classic:
        return run_window(base, cfg_file, classic=True)
    return run_window(base, cfg_file)


if __name__ == "__main__":
    sys.exit(main())
