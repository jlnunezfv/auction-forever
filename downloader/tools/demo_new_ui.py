"""Demo of the new interface (UX phase 1) on a FICTITIOUS installation.

One command for the product owner's review of phase 1 (plan 25 §12, "Al
terminar la fase 1"): it builds a fictitious installation in a NEW folder and
starts the real app on it in preview (``--preview``, N-05) with the new
interface (preference ``ui_shell`` = new). Nothing of a real installation is
read or written:

* the folder is new (a fresh temporary folder unless ``--folder`` names a new
  or empty one), never the app folder or a folder below it;
* the database is the invented one of tools/ui_fake_data.py (every number,
  name and auction is made up), built for the current hour so it shows as
  fresh;
* config.json has fictitious API keys and EMPTY game folders (no AddOns, no
  SavedVariables, no Data.lua), and every other folder setting is inside the
  demo folder;
* the folder holds the marker AF-PREVIEW-COPY.txt, without which preview
  refuses to start; in preview the app writes nothing outside the folder
  (no download, import, export, backup or addon install: "Disabled in
  preview").

    python tools/demo_new_ui.py                 # new interface
    python tools/demo_new_ui.py --classic       # the classic window, same data
    python tools/demo_new_ui.py --prepare-only  # only build the folder and print
                                                # the commands (also for AuctionForever.exe)
    python tools/demo_new_ui.py --folder <demo folder>   # start again on a folder
                                                # this tool prepared before

Requirements: Python 3.12 or newer and ``pip install -r requirements.txt``
(run from the ``downloader`` folder). On Windows, tools/demo_new_ui.bat does
the same with a double click. The demo folder stays after the app is closed
(it holds what you changed during the demo); delete it when you are done.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
DOWNLOADER = HERE.parent
for _path in (DOWNLOADER, HERE):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

# Written in the demo folder next to the marker: a folder this tool prepared
# (so --folder starts again only on one of them).
STAMP = "AF-DEMO-FICTITIOUS.json"
MARKER_TEXT = (
    "Auction Forever preview marker (AF-PREVIEW-COPY.txt).\n"
    "This folder is a FICTITIOUS demo installation made by tools/demo_new_ui.py:\n"
    "every number, name and auction in it is invented. Nothing here comes from\n"
    "or goes to a real installation or the game. Delete the folder when done.\n")
FICTITIOUS_KEY = "fictitious-demo-key"


class DemoError(RuntimeError):
    """The demo folder cannot be used (the message says why)."""


def _check_new_folder(folder: Path) -> None:
    """A new or empty folder, outside the app's own folder."""
    real = Path(os.path.realpath(folder))
    app = Path(os.path.realpath(DOWNLOADER))
    if real == app or app in real.parents:
        raise DemoError(f"{folder} is inside the app folder ({app}): choose a folder elsewhere.")
    if real.exists() and (not real.is_dir() or any(real.iterdir())):
        raise DemoError(f"{folder} is not a new or empty folder: the demo makes its own.")


def prepare(folder: Path | None = None, hours: int = 120, theme: str = "dark",
            end: datetime | None = None) -> Path:
    """Build the fictitious installation in `folder` (new or empty; default a
    new temporary folder). Returns the folder (absolute, links followed)."""
    import ui_fake_data

    from auction_forever import buylist, preview
    from auction_forever.config import Config, save_config
    from auction_forever.gui import host
    from auction_forever.prefs import Prefs

    if folder is None:
        folder = Path(tempfile.mkdtemp(prefix="af-demo-ui-"))
    else:
        _check_new_folder(folder)
        folder.mkdir(parents=True, exist_ok=True)
    folder = Path(os.path.realpath(folder))
    (folder / preview.MARKER).write_text(MARKER_TEXT, encoding="utf-8")
    end = end or datetime.now(timezone.utc).replace(minute=0)
    ui_fake_data.build(folder / "data", hours=hours, end=end)
    cfg = Config(client_id=FICTITIOUS_KEY, client_secret=FICTITIOUS_KEY,
                 region=ui_fake_data.REGION, data_dir="data")
    cfg = preview.sanitize_config(cfg)   # the game folders are empty
    save_config(cfg, folder / "config.json")
    prefs = Prefs(folder / "prefs.json")
    prefs.values.update({
        "market": ui_fake_data.MARKET, "theme": theme, "setup_done": True,
        buylist.PREF_KEY: True, host.PREF: host.NEW})
    prefs.save()
    (folder / STAMP).write_text(json.dumps({
        "made_by": "tools/demo_new_ui.py", "fictitious": True,
        "data_end": end.isoformat(), "hours": hours}, indent=2), encoding="utf-8")
    return folder


def check_prepared(folder: Path) -> Path:
    """A folder this tool prepared before (--folder): its marker and stamp."""
    from auction_forever import preview

    folder = Path(os.path.realpath(folder))
    if not (folder / STAMP).is_file() or not (folder / preview.MARKER).is_file():
        raise DemoError(f"{folder} was not prepared by this tool (no {STAMP} or "
                        f"{preview.MARKER}): run it without --folder to make a new one.")
    return folder


def app_command(folder: Path, classic: bool = False) -> list[str]:
    """The command that starts the real app in preview on the folder."""
    command = [sys.executable, "-m", "auction_forever", "--preview", str(folder)]
    return command + (["--classic"] if classic else [])


def exe_command(folder: Path, classic: bool = False, exe: str = "AuctionForever.exe") -> str:
    """The same with the built .exe (its own folder must be another one)."""
    return f'"{exe}" --preview "{folder}"' + (" --classic" if classic else "")


def app_env() -> dict:
    """The environment of the app: the package found from any folder (preview
    works from the demo folder, and a restart of the app, e.g. the switch of
    interface, starts ``python -m auction_forever`` again from there)."""
    env = dict(os.environ)
    paths = [str(DOWNLOADER)] + [p for p in env.get("PYTHONPATH", "").split(os.pathsep) if p]
    env["PYTHONPATH"] = os.pathsep.join(paths)
    return env


def launch(folder: Path, classic: bool = False, wait: bool = True) -> subprocess.Popen:
    process = subprocess.Popen(app_command(folder, classic), cwd=str(DOWNLOADER), env=app_env())
    if wait:
        process.wait()
    return process


def describe(folder: Path, classic: bool) -> str:
    python = subprocess.list2cmdline(app_command(folder, classic)) if os.name == "nt" \
        else " ".join(app_command(folder, classic))
    return "\n".join([
        f"Fictitious demo installation: {folder}",
        "  (invented data; empty game folders; preview marker AF-PREVIEW-COPY.txt)",
        "",
        "Start it with Python (from the downloader folder, PYTHONPATH set to it):",
        f"  {python}",
        "Or with a built AuctionForever.exe (kept in ANOTHER folder than this one):",
        f"  {exe_command(folder, classic)}",
        "Add --classic to either to open the classic window on the same data.",
        "Delete the folder when you are done.",
    ])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--classic", action="store_true",
                        help="open the classic window (same data) to compare")
    parser.add_argument("--prepare-only", action="store_true",
                        help="build the folder, print the commands (Python and .exe), start nothing")
    parser.add_argument("--folder", type=Path,
                        help="a new or empty folder for the demo, or one this tool prepared"
                             " before (then it is started again as it is)")
    parser.add_argument("--theme", default="dark", choices=("dark", "light", "system"))
    parser.add_argument("--hours", type=int, default=120, help="hours of invented history")
    args = parser.parse_args(argv)

    if sys.version_info < (3, 12):
        print("The demo needs Python 3.12 or newer.", file=sys.stderr)
        return 2
    try:
        import PySide6  # noqa: F401
    except ImportError:
        print("PySide6 is missing: run  pip install -r requirements.txt  in the downloader"
              " folder.", file=sys.stderr)
        return 2
    try:
        if args.folder is not None and (Path(args.folder) / STAMP).is_file():
            folder = check_prepared(args.folder)
        else:
            print("Building the fictitious installation (a few seconds)...", flush=True)
            folder = prepare(args.folder, hours=args.hours, theme=args.theme)
    except (DemoError, FileExistsError, OSError) as exc:
        print(f"Demo not started: {exc}", file=sys.stderr)
        return 2
    print(describe(folder, args.classic), flush=True)
    if args.prepare_only:
        return 0
    print("\nStarting Auction Forever in preview... (close it from the tray icon or with"
          " Ctrl+Q; switching the layout restarts it by itself)", flush=True)
    return launch(folder, args.classic).returncode


if __name__ == "__main__":
    sys.exit(main())
