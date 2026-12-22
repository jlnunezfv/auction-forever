"""Screenshots of the new interface (ShellWindow, UX N-10) on FICTITIOUS data.

Builds the fake database of tools/ui_fake_data.py in a temporary folder
(nothing of a real installation is read or written; the network is off, as
in tools/ui_matrix.py), opens the new window and saves a QWidget.grab() PNG
of each route asked at each window size.

    QT_QPA_PLATFORM=offscreen python tools/ui_shell_shots.py --out <folder>
        [--routes today/today,sell/auctions,...] [--sizes 1920x1032,853x432]
        [--theme dark|light] [--classic]
"""
from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
DOWNLOADER = HERE.parent
for _path in (DOWNLOADER, HERE):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

ROUTES = "today/today,sell/auctions,results/overview,data/status"
SIZES = "1920x1032,1366x720,853x432"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--routes", default=ROUTES)
    parser.add_argument("--sizes", default=SIZES)
    parser.add_argument("--theme", default="dark")
    parser.add_argument("--hours", type=int, default=72)
    parser.add_argument("--classic", action="store_true", help="the classic window instead")
    args = parser.parse_args(argv)

    from PySide6.QtWidgets import QApplication

    import ui_fake_data
    from ui_matrix import _block_network, _pump, _settle

    _block_network()
    from auction_forever import buylist
    from auction_forever.config import Config
    from auction_forever.gui.core import Shared
    from auction_forever.gui.main_window import MainWindow
    from auction_forever.gui.shell import ShellWindow
    from auction_forever.gui.theme import apply_theme
    from auction_forever.prefs import Prefs

    app = QApplication.instance() or QApplication([sys.argv[0]])
    work = Path(tempfile.mkdtemp(prefix="ui_shell_shots_"))
    try:
        ui_fake_data.build(work, hours=args.hours)
        prefs = Prefs(work / "prefs.json")
        prefs["market"] = ui_fake_data.MARKET
        prefs["theme"] = args.theme
        prefs["setup_done"] = True
        prefs[buylist.PREF_KEY] = True
        apply_theme(app, args.theme)
        shared = Shared(work / "history.db", prefs, region=ui_fake_data.REGION)
        cfg = Config(client_id="fictitious", client_secret="fictitious")
        shared.actions.update({"config": lambda: cfg, "save_config": lambda _c: "",
                               "interval": lambda: 15, "progress": lambda: None})
        window = (MainWindow if args.classic else ShellWindow)(shared)
        window.show()
        _settle(app, window)
        args.out.mkdir(parents=True, exist_ok=True)
        for size in args.sizes.split(","):
            w, h = (int(v) for v in size.split("x"))
            window.resize(w, h)
            _pump(app, 0.1)
            for route in args.routes.split(","):
                window.go(route)
                _settle(app, window, [window.current_page()])
                _pump(app, 0.1)
                name = f"{'classic' if args.classic else 'new'}_{route.replace('/', '_')}" \
                       f"_{w}x{h}.png"
                window.grab().save(str(args.out / name))
                print(args.out / name)
        window.close()
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
