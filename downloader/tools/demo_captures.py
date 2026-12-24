"""Comparison captures of the UX phase 1 demo: classic window vs new layout.

FICTITIOUS data only (tools/ui_fake_data.py, built in a temporary folder;
the network is off in the capture processes, as in tools/ui_matrix.py).
Each window is captured in a process of its own (only one window exists in a
process, gui/host.py), then each pair is composed side by side (classic on
the left, new on the right) with a caption, one PNG per screen and size, plus
INDEX.md.

Screens: Today, the "What moved" card, Sell queue, Flips, Results › Overview
(PO decision D-04 in both windows: the ECO-01 band, no realised-profit cards),
Data › Status as the demo shows it in preview ("Preview · Game sync disabled":
Data.lua is never written there), Data › Status at three sync stages outside
preview (Loaded with a receipt, loaded: unknown, error) and Help › Shortcuts.
The classic window has no Data › Status: its Data & health › Sync & health is
shown beside it. The capture processes are not in preview; the preview screen
only switches the window's sync display to its preview mode, and the three
stages are set by giving the window invented reads of the app's records (the
same way tests/test_status_n12.py does): nothing is exported. In the demo
itself the stages are seen with Data › Status › Simulate (DEMO.md).

    QT_QPA_PLATFORM=offscreen python tools/demo_captures.py --out <folder>
        [--sizes 1920x1032,1366x720,853x432] [--theme dark|light]
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
DOWNLOADER = HERE.parent
for _path in (DOWNLOADER, HERE):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

SIZES = "1920x1032,1366x720,853x432"

# (name, title, classic route, new route, new-window setup)
SCREENS = (
    ("01_today", "Today", "today/today", "today/today", "no_card"),
    ("02_what_moved", "Today with the \"What moved\" card (new layout, first start)",
     "today/today", "today/today", "card"),
    ("03_sell_queue", "Sell queue", "sell/queue", "sell/queue", "no_card"),
    ("04_flips", "Flips", "buy/flips", "buy/flips", "no_card"),
    ("05_results_overview", "Results › Overview (D-04 in both windows: ECO-01 band, no"
     " realised-profit cards)", "results/profit", "results/overview", "no_card"),
    ("06_status_preview", "Data › Status in preview (the demo): \"Preview · Game sync"
     " disabled\", neutral, no Retry", "data/synchealth", "data/status", "preview"),
    ("07_status_loaded", "Data › Status, outside preview: Loaded ✓ with the addon's receipt",
     "data/synchealth", "data/status", "loaded"),
    ("08_status_unknown", "Data › Status, outside preview: loaded: unknown (\"I typed /reload\", no receipt)",
     "data/synchealth", "data/status", "unknown"),
    ("09_status_error", "Data › Status, outside preview: error (write failed)",
     "data/synchealth", "data/status", "error"),
    ("10_help_shortcuts", "Help › Shortcuts (classic: Help › Formulas & methodology)",
     "help/methodology", "help/shortcuts", "no_card"),
)

STAGES = ("preview", "loaded", "unknown", "error")


# -- one window, in its own process --------------------------------------------------------
def _set_stage(window, stage: str) -> None:
    """Invented reads of the app's records (nothing is written or exported)."""
    from PySide6.QtWidgets import QApplication

    from auction_forever import syncstatus
    from auction_forever.gui.ui import sync as S

    tracker = window.sync_tracker
    if stage == "preview":
        # Display only, as the app in preview shows it (page_status.SyncTracker:
        # Data.lua is never written, nothing is read or kept).
        tracker.preview = True
        window._sync_changed()
        QApplication.processEvents()
        return
    tracker.preview = False
    end = time.monotonic() + 10
    while tracker.busy and time.monotonic() < end:
        QApplication.processEvents()
        time.sleep(0.01)
    now = time.time()
    tracker.observer.model = S.SyncModel(clock=lambda: now)
    window._sync_changed()

    def reading(side, receipts=()):
        def read(_snap, _db, _region="", full=False, **_k):
            return syncstatus.Reading(True, side, full, None, tuple(receipts) if full else ())
        syncstatus.read = read
        tracker.poll(full=True)
        QApplication.processEvents()

    written = syncstatus.AppSide(written_gen=2, written_at=now - 90)
    if stage == "loaded":
        reading(written, [S.LoadReceipt(2, now - 30)])
    elif stage == "unknown":
        reading(written)
        window.pages["status"].reload_button.click()
        QApplication.processEvents()
    elif stage == "error":
        reading(syncstatus.AppSide(written_gen=1, written_at=now - 600, problem=(
            "Data.lua could not be written: the AddOns folder is read-only (fictitious)")))


def capture(shell: str, out: Path, sizes: str, theme: str, end: str, hours: int) -> int:
    from PySide6.QtWidgets import QApplication

    import ui_fake_data
    from ui_matrix import _block_network, _pump, _settle

    _block_network()
    from auction_forever import buylist
    from auction_forever.config import Config
    from auction_forever.gui.core import Shared
    from auction_forever.gui.theme import apply_theme
    from auction_forever.prefs import Prefs

    app = QApplication.instance() or QApplication([sys.argv[0]])
    work = Path(tempfile.mkdtemp(prefix="demo_captures_"))
    shots: dict = {}
    try:
        ui_fake_data.build(work, hours=hours, end=datetime.fromisoformat(end))
        prefs = Prefs(work / "prefs.json")
        prefs.values.update({"market": ui_fake_data.MARKET, "theme": theme, "setup_done": True,
                             buylist.PREF_KEY: True})
        prefs.save()
        apply_theme(app, theme)
        shared = Shared(work / "history.db", prefs, region=ui_fake_data.REGION)
        cfg = Config(client_id="fictitious", client_secret="fictitious")
        shared.actions.update({"config": lambda: cfg, "save_config": lambda _c: "",
                               "interval": lambda: 15, "progress": lambda: None})
        if shell == "new":
            from auction_forever.gui.shell import ShellWindow
            window = ShellWindow(shared)
        else:
            from auction_forever.gui.main_window import MainWindow
            window = MainWindow(shared)
        window.show()
        _settle(app, window)
        out.mkdir(parents=True, exist_ok=True)
        for size in sizes.split(","):
            w, h = (int(v) for v in size.split("x"))
            window.resize(w, h)
            _pump(app, 0.2)
            for name, _title, classic_route, new_route, setup in SCREENS:
                route = new_route if shell == "new" else classic_route
                if shell == "new":
                    if setup == "card":
                        window.what_moved.setVisible(True)
                    elif setup == "no_card" or setup in STAGES:
                        window.what_moved.setVisible(False)
                window.go(route)
                _settle(app, window, [window.current_page()])
                if shell == "new" and setup in STAGES:
                    _set_stage(window, setup)
                _pump(app, 0.2)
                file = out / f"{shell}_{name}_{w}x{h}.png"
                window.grab().save(str(file))
                shots[file.name] = {"route": route, "asked": [w, h],
                                    "got": [window.width(), window.height()]}
        window.close()
    finally:
        shutil.rmtree(work, ignore_errors=True)
    (out / f"{shell}_shots.json").write_text(json.dumps(shots, indent=2), encoding="utf-8")
    return 0


# -- the pairs ------------------------------------------------------------------------------
def compose(raw: Path, out: Path, sizes: str) -> list[dict]:
    from PySide6.QtCore import QRect, Qt
    from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter

    _app = QGuiApplication.instance() or QGuiApplication([sys.argv[0]])
    meta = {shell: json.loads((raw / f"{shell}_shots.json").read_text(encoding="utf-8"))
            for shell in ("classic", "new")}
    rows = []
    gap, caption = 24, 56
    for size in sizes.split(","):
        for name, title, classic_route, new_route, _setup in SCREENS:
            left = QImage(str(raw / f"classic_{name}_{size}.png"))
            right = QImage(str(raw / f"new_{name}_{size}.png"))
            got = {s: meta[s][f"{s}_{name}_{size}.png"]["got"] for s in meta}
            width = left.width() + gap + right.width()
            height = caption + max(left.height(), right.height())
            image = QImage(width, height, QImage.Format_RGB32)
            image.fill(QColor("#202124"))
            p = QPainter(image)
            font = QFont()
            font.setPixelSize(18)
            p.setFont(font)
            p.setPen(QColor("#f1f3f4"))
            for x, w, shell, route in ((0, left.width(), "classic", classic_route),
                                       (left.width() + gap, right.width(), "new", new_route)):
                g = got[shell]
                note = "" if f"{g[0]}x{g[1]}" == size else f"; window {g[0]}x{g[1]}, minimum size"
                label = (f"{'CLASSIC' if shell == 'classic' else 'NEW'} · {route} · asked "
                         f"{size}{note}")
                p.drawText(QRect(x + 8, 4, w - 16, 24), Qt.AlignLeft | Qt.AlignVCenter, label)
            p.setPen(QColor("#fbbc04"))
            p.drawText(QRect(8, 28, width - 16, 24), Qt.AlignLeft | Qt.AlignVCenter,
                       f"{title} · FICTITIOUS data")
            p.drawImage(0, caption, left)
            p.drawImage(left.width() + gap, caption, right)
            p.end()
            file = f"{name}_{size}.png"
            image.save(str(out / file))
            rows.append({"file": file, "title": title, "size": size, "classic": classic_route,
                         "new": new_route, "got": got})
    return rows


def write_index(out: Path, rows: list[dict], sizes: str, end: str) -> None:
    lines = [
        "# Phase 1 demo: comparison captures (classic vs new)",
        "",
        "Made by `downloader/tools/demo_captures.py` (offscreen, Qt `QWidget.grab()`), on the",
        f"FICTITIOUS database of `tools/ui_fake_data.py` (newest invented scan {end}).",
        "Every number, name and auction is invented. Left: the classic window; right: the new",
        "layout. Dark theme, scale 1 (logical pixels). The window sizes are the inside of the",
        "window (plan 25 §3.2): " + ", ".join(sizes.split(",")) + ".",
        "",
        "When the classic window cannot be as small as asked, its caption says the size it",
        "kept (its minimum size): it does not fit that screen.",
        "",
        "| File | Screen | Size | Classic route | New route |",
        "|---|---|---|---|---|",
    ]
    for r in rows:
        lines.append(f"| [{r['file']}]({r['file']}) | {r['title']} | {r['size']} | "
                     f"`{r['classic']}` | `{r['new']}` |")
    lines += ["", "In preview (the demo) Data › Status shows the neutral \"Preview · Game sync",
              "disabled\": Data.lua is never written there, so there is no error and no Retry.",
              "The stages outside preview are set with invented reads of the app's records",
              "(as tests/test_status_n12.py does); nothing was exported. Only the one with the",
              "addon's receipt shows \"Loaded ✓\" in green (D-06). In the demo, the stages are",
              "seen with Data › Status › Simulate (Show developer tools on, or",
              "AF_DEMO_SYNC_SCENARIOS=1), labelled \"Simulated\".", ""]
    (out / "INDEX.md").write_text("\n".join(lines), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--sizes", default=SIZES)
    parser.add_argument("--theme", default="dark")
    parser.add_argument("--hours", type=int, default=72)
    parser.add_argument("--end", help=argparse.SUPPRESS)
    parser.add_argument("--shell", choices=("classic", "new"), help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.shell:   # a worker process: one window
        return capture(args.shell, args.out, args.sizes, args.theme, args.end, args.hours)

    end = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0).isoformat()
    raw = Path(tempfile.mkdtemp(prefix="demo_captures_raw_"))
    try:
        env = dict(os.environ, QT_QPA_PLATFORM=os.environ.get("QT_QPA_PLATFORM", "offscreen"))
        for shell in ("classic", "new"):
            subprocess.run([sys.executable, str(Path(__file__).resolve()), "--out", str(raw),
                            "--sizes", args.sizes, "--theme", args.theme, "--hours",
                            str(args.hours), "--end", end, "--shell", shell],
                           check=True, env=env, cwd=str(DOWNLOADER))
        args.out.mkdir(parents=True, exist_ok=True)
        rows = compose(raw, args.out, args.sizes)
        write_index(args.out, rows, args.sizes, end)
    finally:
        shutil.rmtree(raw, ignore_errors=True)
    print(f"{len(rows)} pairs in {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
