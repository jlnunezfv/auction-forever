"""Real screenshots of the Auction Forever window (current main), run offscreen
with the FICTITIOUS database of make_fake_db.py. Nothing of the user's is used.

python shoot.py <db_dir> <out_dir> <width> <height> <theme> [prefix]
"""
from __future__ import annotations

import os
import shutil
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, "/home/user/auction-forever/downloader")

from PySide6.QtWidgets import QApplication  # noqa: E402

from auction_forever.config import Config  # noqa: E402
from auction_forever.gui.core import Shared  # noqa: E402
from auction_forever.gui.main_window import SUBS, MainWindow  # noqa: E402
from auction_forever.gui.theme import apply_theme  # noqa: E402
from auction_forever.prefs import Prefs  # noqa: E402


def settle(w, timeout=20.0):
    end = time.time() + timeout
    while time.time() < end:
        QApplication.processEvents()
        if all(p.loading.isHidden() for p in w.pages.values()):
            break
        time.sleep(0.02)
    for _ in range(20):
        QApplication.processEvents()
        time.sleep(0.01)


def main():
    src, out, width, height, theme = sys.argv[1], Path(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]), sys.argv[5]
    prefix = sys.argv[6] if len(sys.argv) > 6 else ""
    only = set(sys.argv[7].split(",")) if len(sys.argv) > 7 else None
    out.mkdir(parents=True, exist_ok=True)
    work = Path("/tmp/afshot") / f"{prefix}{width}x{height}{theme}"
    if work.exists():
        shutil.rmtree(work)
    shutil.copytree(src, work)
    app = QApplication.instance() or QApplication([])
    prefs = Prefs(work / "prefs.json")
    prefs["market"] = "pve_horde"
    prefs["theme"] = theme
    prefs["setup_done"] = True
    if "pro" in prefix:
        prefs["pro_columns"] = True
    apply_theme(app, theme)
    shared = Shared(work / "history.db", prefs)
    cfg = Config(client_id="id", client_secret="secret")
    shared.actions.update({"config": lambda: cfg, "save_config": lambda c: "",
                           "interval": lambda: 15, "progress": lambda: None})
    w = MainWindow(shared)
    w.resize(width, height)
    w.show()
    settle(w)

    def snap(name):
        settle(w)
        path = out / f"{prefix}{name}.png"
        w.grab().save(str(path))
        print(path)

    for sid in SUBS:
        name = sid.replace("/", "_")
        if only and name not in only:
            continue
        w.go(sid)
        snap(name)
    if only is None or "item" in ",".join(only):
        for item_id, label in ((2449, "earthroot"), (8836, "arthas")):
            w.show_item(item_id)
            page = w.pages["item"]
            for i in range(page.tabs.count()):
                page.tabs.setCurrentIndex(i)
                settle(w)
                snap(f"item_{label}_{i}_{page.tabs.tabText(i).split()[0].lower()}")
        # near misses on Flips
        w.go("buy/flips")
        page = w.pages["opportunities"]
        if hasattr(page, "near"):
            page.near.setChecked(True)
            snap("buy_between_ah")  # lands on the Between auction houses tab, not near misses
        # settings advanced
        w.go("settings/settings")
        sp = w.pages["settings"]
        if hasattr(sp, "set_view"):
            sp.set_view(1)
            snap("settings_advanced")
        # first-time setup
        wiz = sp.open_setup()
        settle(w)
        wiz.grab().save(str(out / f"{prefix}dialog_setup_wizard.png"))
        wiz.close()
    w.close()


if __name__ == "__main__":
    main()
