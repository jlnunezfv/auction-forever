"""Entry point: system tray app (default), or console mode with --no-tray / --once."""

from __future__ import annotations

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


def make_icon_image():
    from PIL import Image, ImageDraw

    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.ellipse((4, 4, 60, 60), fill=(212, 160, 23, 255), outline=(120, 80, 0, 255), width=4)
    draw.rectangle((26, 16, 38, 48), fill=(120, 80, 0, 255))  # simple coin mark
    return img


def run_tray(base: Path, cfg_file: Path) -> int:
    """Dashboard window plus tray icon. Closing the window keeps the app in the tray."""
    import tkinter as tk

    import pystray

    from .ui import Dashboard

    cfg, problems = load_valid_config(cfg_file)
    scheduler = Scheduler(lambda c=cfg: Downloader(c, base_dir=base), cfg.interval_minutes)
    data_dir = cfg.data_path(base)

    root = tk.Tk()
    icon = pystray.Icon("auction_forever", make_icon_image(), "Auction Forever")

    def show_window():
        root.deiconify()
        root.lift()
        root.focus_force()

    def open_data_folder():
        data_dir.mkdir(parents=True, exist_ok=True)
        open_path(data_dir)

    def reload_settings():
        new_cfg, new_problems = load_valid_config(cfg_file)
        if new_problems:
            ui.set_status("Settings problem: " + " ".join(new_problems))
            return
        scheduler.reload(lambda c=new_cfg: Downloader(c, base_dir=base),
                         new_cfg.interval_minutes)
        ui.wowhead_seconds = new_cfg.wowhead_seconds  # also for a running lookup
        scheduler.start()

    def quit_app():
        scheduler.stop()
        icon.stop()
        root.destroy()

    def clear_database():
        def work():
            try:
                scheduler.clear_history(data_dir / "history.db")
                text = "Database cleared. The next download starts a new history."
            except Exception as exc:
                log.exception("Clearing the database failed")
                text = f"Clearing the database failed: {exc}"
            ui.post(lambda: (ui.set_status(text), ui.refresh()))

        threading.Thread(target=work, name="clear-db", daemon=True).start()

    def unify_database():
        """'Unify by faction': combine all stored downloads by faction."""
        db_path = data_dir / "history.db"

        def find():
            try:
                if db_path.exists():
                    found = scheduler.find_duplicates(db_path)
                    scans = scheduler.count_scans(db_path)
                else:
                    found, scans = [], 0
            except Exception as exc:
                log.exception("Preparing Unify by faction failed")
                message = f"Unify by faction failed: {exc}"
                ui.post(lambda: ui.set_status(message))
                return
            ui.post(lambda: ui.confirm_unify(scans, found, run))

        def run(ids):
            def work():
                try:
                    deleted, written, updated, rows = scheduler.unify_factions(
                        db_path, ids,
                        status=lambda text: ui.post(lambda: ui.set_status(text)))
                    text = (f"Unify by faction: done, {written:,} faction-hours combined,"
                            f" {updated:,} auction result(s) updated, statistics for"
                            f" {rows:,} market(s)"
                            + (f", {deleted:,} duplicate scan(s) removed." if deleted else "."))
                except Exception as exc:
                    log.exception("Unify by faction failed")
                    text = f"Unify by faction failed: {exc}"
                ui.post(lambda: (ui.set_status(text), ui.refresh()))

            threading.Thread(target=work, name="unify", daemon=True).start()

        ui.set_status("Unify by faction: checking the stored downloads "
                      "(waits for a running download to finish)...")
        threading.Thread(target=find, name="unify-find", daemon=True).start()

    ui = Dashboard(root, data_dir / "history.db", {
        "unify": unify_database,
        "clear_db": clear_database,
        "download": scheduler.run_now,
        "data_folder": open_data_folder,
        "settings": lambda: open_path(cfg_file),
        "reload": reload_settings,
        "progress": scheduler.progress_snapshot,
    })
    ui.wowhead_seconds = cfg.wowhead_seconds

    def on_status(text: str) -> None:  # called from the download thread
        icon.title = f"Auction Forever\n{text}"[:127]
        ui.post(lambda: (ui.set_status(text), ui.refresh()))

    scheduler.on_status = on_status
    # Closing the window only hides it; Quit is in the tray menu.
    root.protocol("WM_DELETE_WINDOW", root.withdraw)

    # Tray menu callbacks run on the tray thread, so hand them to the UI thread.
    def on_ui(fn):
        return lambda: ui.post(fn)

    icon.menu = pystray.Menu(
        pystray.MenuItem(lambda _item: scheduler.last_status[:120], None, enabled=False),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Open window", on_ui(show_window), default=True),
        pystray.MenuItem("Download now", lambda: scheduler.run_now()),
        pystray.MenuItem("Open data folder", on_ui(open_data_folder)),
        pystray.MenuItem("Edit settings", on_ui(lambda: open_path(cfg_file))),
        pystray.MenuItem("Reload settings", on_ui(reload_settings)),
        pystray.MenuItem("Open log", on_ui(lambda: open_path(base / "auction_forever.log"))),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Quit", on_ui(quit_app)),
    )

    def backfill_totals():
        """Complete totals of scans saved by older versions (in the background)."""
        from .history import HistoryDB

        db_path = data_dir / "history.db"
        if not db_path.exists():
            return
        try:
            with scheduler.run_lock:
                db = HistoryDB(db_path)
                try:
                    fixed = db.backfill_totals()
                    if db.needs_unify():
                        ui.post(lambda: ui.set_status(
                            "Combining the stored downloads by faction (first start of"
                            " this version)..."))
                        fixed += db.unify_factions()
                    if db.needs_kpis():
                        ui.post(lambda: ui.set_status(
                            "Computing the selling statistics of every item (first start"
                            " of this version)..."))
                        fixed += db.compute_kpis()
                finally:
                    db.close()
            if fixed:
                log.info("Computed missing totals for %d scan(s)", fixed)
                ui.post(ui.refresh)
        except Exception:
            log.exception("Computing missing totals failed")

    threading.Thread(target=backfill_totals, name="backfill", daemon=True).start()
    ui.refresh()
    if problems:
        ui.set_status("Settings problem: " + " ".join(problems) +
                      " Then click 'Reload settings'.")
        open_path(cfg_file)
    else:
        scheduler.start()
    icon.run_detached()
    root.mainloop()
    return 0


def run_console(base: Path, cfg_file: Path, once: bool) -> int:
    cfg, problems = load_valid_config(cfg_file)
    if problems:
        print(f"Please edit {cfg_file} and run again.")
        return 2
    scheduler = Scheduler(lambda: Downloader(cfg, base_dir=base), cfg.interval_minutes)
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Auction Forever downloader " + __version__)
    parser.add_argument("--once", action="store_true", help="download once and exit")
    parser.add_argument("--no-tray", action="store_true", help="run in the console, no tray icon")
    parser.add_argument("--config", type=Path, help="path to config.json")
    args = parser.parse_args(argv)

    base = app_dir()
    cfg_file = args.config or config_path(base)
    setup_logging(base)
    log.info("Auction Forever downloader %s, settings: %s", __version__, cfg_file)
    if args.once or args.no_tray:
        return run_console(base, cfg_file, args.once)
    return run_tray(base, cfg_file)


if __name__ == "__main__":
    sys.exit(main())
