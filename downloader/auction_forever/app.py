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
from .config import app_dir, config_path, load_config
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
    cfg, created = load_config(cfg_file)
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
    import pystray

    cfg, problems = load_valid_config(cfg_file)
    if problems:
        # Show the settings file so the user can fill it in, then keep the
        # tray open so they can reload it.
        open_path(cfg_file)

    def factory(c=cfg):
        return Downloader(c, base_dir=base)

    scheduler = Scheduler(factory, cfg.interval_minutes)
    icon = pystray.Icon("auction_forever", make_icon_image(), "Auction Forever")

    def on_status(text: str) -> None:
        icon.title = f"Auction Forever\n{text}"[:127]
        icon.update_menu()

    scheduler.on_status = on_status
    if problems:
        scheduler.last_status = "Fix config.json, then choose 'Reload settings'"

    def reload_settings(_icon=None, _item=None):
        new_cfg, new_problems = load_valid_config(cfg_file)
        if new_problems:
            on_status("Config problem: " + new_problems[0])
            return
        scheduler.reload(lambda c=new_cfg: Downloader(c, base_dir=base),
                         new_cfg.interval_minutes)
        scheduler.start()

    def quit_app(_icon, _item):
        scheduler.stop()
        icon.stop()

    data_dir = cfg.data_path(base)
    icon.menu = pystray.Menu(
        pystray.MenuItem(lambda _item: scheduler.last_status[:120], None, enabled=False),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Download now", lambda: scheduler.run_now(), default=True),
        pystray.MenuItem("Open data folder",
                         lambda: (data_dir.mkdir(parents=True, exist_ok=True),
                                  open_path(data_dir))),
        pystray.MenuItem("Edit settings", lambda: open_path(cfg_file)),
        pystray.MenuItem("Reload settings", reload_settings),
        pystray.MenuItem("Open log", lambda: open_path(base / "auction_forever.log")),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Quit", quit_app),
    )
    if not problems:
        scheduler.start()
    icon.run()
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
