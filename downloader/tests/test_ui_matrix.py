"""tools/ui_matrix.py (PR N-00) keeps working: one size x two pages, offscreen,
on the fictitious database of tools/ui_fake_data.py."""
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)

DOWNLOADER = Path(__file__).resolve().parent.parent
TOOLS = DOWNLOADER / "tools"
sys.path.insert(0, str(TOOLS))

import ui_fake_data  # noqa: E402
import ui_matrix  # noqa: E402

PROTOTYPE = (DOWNLOADER.parent / "docs" / "audit" / "desktop-ux" / "maquetas" / "v2_3_1"
             / "resultados")


def test_the_nine_sizes_of_plan_3_2():
    """Available space = physical / scaling - 48 px taskbar (plan §3.2, 22-12)."""
    assert [(s.id, s.available) for s in ui_matrix.SIZES] == [
        ("1280x720@100", (1280, 672)), ("1280x720@125", (1024, 528)),
        ("1280x720@150", (853, 432)),
        ("1366x768@100", (1366, 720)), ("1366x768@125", (1093, 566)),
        ("1366x768@150", (911, 464)),
        ("1920x1080@100", (1920, 1032)), ("1920x1080@125", (1536, 816)),
        ("1920x1080@150", (1280, 672))]
    assert ui_matrix.SIZE_BY_ID["1366x768@150"].logical == (911, 512)
    assert min(s.available for s in ui_matrix.SIZES) == (853, 432)
    assert set(ui_matrix.PROTOTYPE_V231) == set(ui_matrix.SIZE_BY_ID)


@pytest.mark.skipif(not PROTOTYPE.is_dir(), reason="the prototype's results are not here")
def test_prototype_numbers_match_their_files():
    assert ui_matrix.read_prototype(PROTOTYPE) == ui_matrix.PROTOTYPE_V231


def test_fake_data_is_deterministic(tmp_path):
    import sqlite3

    sums = []
    for name in ("a", "b"):
        path = ui_fake_data.build(tmp_path / name, hours=6)
        conn = sqlite3.connect(path)
        sums.append(conn.execute("SELECT COUNT(*), SUM(unit_price), MAX(last_seen)"
                                 " FROM auctions").fetchone())
        conn.close()
    assert sums[0] == sums[1] and sums[0][0] > 0
    assert sums[0][2] <= int(ui_fake_data.FIXED_END.timestamp())
    with pytest.raises(FileExistsError):   # never over an existing database
        ui_fake_data.build(tmp_path / "a", hours=6)


def test_one_size_two_pages(tmp_path):
    out = tmp_path / "out"
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    env.pop("QT_SCALE_FACTOR", None)
    subprocess.run([sys.executable, str(TOOLS / "ui_matrix.py"), "--out", str(out),
                    "--sizes", "1280x720@150", "--pages", "today/today,buy/flips",
                    "--hours", "12"], env=env, check=True, cwd=str(DOWNLOADER), timeout=600)
    for theme in ("light", "dark"):
        for page in ("today_today", "buy_flips"):
            stem = out / "captures" / "1280x720@150" / theme / page
            assert (stem.with_suffix(".png")).stat().st_size > 1000
            report = json.loads(stem.with_suffix(".json").read_text(encoding="utf-8"))
            assert report["available"] == [853, 432]
            assert report["requested_window"] == [853 - 16, 432 - 39]
            assert report["frame_source"] == "assumed"
            assert report["fits"] == (report["overflow_px"] == [0, 0])
            assert report["checked"] > 10 and report["switch_ms"] >= 0
            for key in ("outside", "clipped", "covered", "truncated", "hscroll"):
                assert isinstance(report[key], list)
            # the classic window's minimum is larger than 837x393: Qt keeps the
            # minimum (size differs), nothing else changed it (not clamped)
            assert report["size_differs"] is True and report["runner_clamped"] is False
            assert report["actual_window"][0] >= report["expected_window"][0]
            assert report["actual_window"][1] >= report["expected_window"][1]
    full = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert len(full["captures"]) == 4 and len(full["runs"]) == 2
    assert all(r["startup_ms"] > 0 for r in full["runs"])
    opened = [d for d in full["dialogs"] if "per_size" in d]
    skipped = [d for d in full["dialogs"] if "skipped" in d]
    assert {d["name"] for d in opened} >= {"setup_wizard", "trade_buy", "price_alert"}
    assert skipped and all(d["skipped"] for d in skipped)
    summary = (out / "SUMMARY.md").read_text(encoding="utf-8")
    assert "FICTITIOUS DATA" in summary and "| 1280x720@150 | 853×432 |" in summary
    assert "prototype v2.3.1" in summary
    assert "## Key results" in summary and "- 1280x720@150: does NOT fit" in summary
    assert "(light)" in summary or "(dark)" in summary          # theme in first visits
    for d in opened:
        for entry in d["per_size"].values():
            assert {"position", "on_available", "off_px", "covered"} <= set(entry)
    with zipfile.ZipFile(out / "ui_matrix.zip") as z:
        names = z.namelist()
    assert "SUMMARY.md" in names and "captures/1280x720@150/dark/buy_flips.png" in names


def test_new_shell_at_the_smallest_size_and_the_comparison(tmp_path):
    """UX N-13: --shell new at 853x432 (1280x720@150): the window fits, Today /
    Flips / Sell queue do not scroll sideways, every destination is visible,
    the sub page tabs are whole, the real dialogs fit with their buttons
    visible; --compare writes SIZES.md from a classic and a new run."""
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    env.pop("QT_SCALE_FACTOR", None)
    new, classic, docs = tmp_path / "new", tmp_path / "classic", tmp_path / "docs"
    pages = "today/today,buy/flips,sell/queue,settings/essentials"
    subprocess.run([sys.executable, str(TOOLS / "ui_matrix.py"), "--out", str(new),
                    "--sizes", "1280x720@150", "--pages", pages, "--themes", "dark",
                    "--hours", "12", "--shell", "new", "--no-zip"],
                   env=env, check=True, cwd=str(DOWNLOADER), timeout=600)
    report = json.loads((new / "report.json").read_text(encoding="utf-8"))
    assert report["meta"]["shell"] == "new"
    row = report["per_size"]["1280x720@150"]
    assert row["fits"] and row["window"] == "837×393"
    assert row["with_outside"] == 0 and row["with_clipped"] == 0
    assert row["side_mode"] == ["overlay"] and row["destinations_ok"] and row["tabs_ok"]
    assert row["page_hscroll"] == [] and row["top_bar_cut"] == 0
    assert row["truncated"] == 0
    for c in report["captures"]:
        assert c["shell"]["destinations_visible"] == c["shell"]["destinations"] == 10
        if c["page"] != "settings/essentials":
            assert c["shell"]["page_hscroll_px"] == 0, c["page"]
            assert not [h for h in c["hscroll"] if h["kind"] != "table"], c["page"]
    settings = next(c for c in report["captures"] if c["page"] == "settings/essentials")
    assert settings["shell"]["folded"]                   # its header buttons fold into ⋯
    opened = {d["name"]: d for d in report["dialogs"] if "per_size" in d}
    assert {"setup_wizard", "auction", "order_book", "check_info", "trade_buy",
            "price_alert"} <= set(opened)
    for name, d in opened.items():
        e = d["per_size"]["1280x720@150"]
        assert e["fits"] and e["on_available"] and e["buttons_visible"], name
        assert e["outside"] == [] and e["clipped"] == [], name
        assert e["size"][0] <= 853 - 16 and e["size"][1] <= 432 - 39, name
    assert opened["auction"]["size"][1] > 432           # 720 high: made to fit

    subprocess.run([sys.executable, str(TOOLS / "ui_matrix.py"), "--out", str(classic),
                    "--sizes", "1280x720@150", "--pages", "today/today", "--themes", "dark",
                    "--hours", "12", "--no-zip", "--no-dialogs"],
                   env=env, check=True, cwd=str(DOWNLOADER), timeout=600)
    subprocess.run([sys.executable, str(TOOLS / "ui_matrix.py"), "--out", str(docs),
                    "--compare", f"{classic},{new}"], env=env, check=True,
                   cwd=str(DOWNLOADER), timeout=120)
    sizes = (docs / "SIZES.md").read_text(encoding="utf-8")
    assert "FICTITIOUS DATA" in sizes and "| 1280x720@150 | 853×432 | **no**" in sizes
    assert "| 837×393 | yes |" in sizes and "## Dialogs" in sizes


def test_both_windows_index_and_zip(tmp_path):
    """PO decision 6 (23-12): --shell both runs the classic window in OUT/classic
    and the new one in OUT/new, then writes SIZES.md, SUMMARY.md (checks tagged
    with their source), index.html and the ZIP with everything in OUT."""
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    env.pop("QT_SCALE_FACTOR", None)
    out = tmp_path / "both"
    subprocess.run([sys.executable, str(TOOLS / "ui_matrix.py"), "--out", str(out),
                    "--sizes", "1366x768@150", "--pages", "today/today,settings/settings",
                    "--themes", "light", "--hours", "6", "--no-dialogs", "--shell", "both"],
                   env=env, check=True, cwd=str(DOWNLOADER), timeout=600)
    classic = json.loads((out / "classic" / "report.json").read_text(encoding="utf-8"))
    new = json.loads((out / "new" / "report.json").read_text(encoding="utf-8"))
    assert classic["meta"]["shell"] == "classic" and new["meta"]["shell"] == "new"
    assert {c["page"] for c in classic["captures"]} == {"today/today", "settings/settings"}
    assert {c["page"] for c in new["captures"]} == {"today/today"}   # settings/settings: classic
    assert new["meta"]["pairs"]["settings/settings"] == "settings/essentials"
    assert all("overlaps" in c for c in classic["captures"] + new["captures"])
    screen = new["runs"][0]["screen"]
    assert {"geometry", "available", "device_pixel_ratio", "logical_dpi",
            "physical_dpi"} <= set(screen)
    summary = (out / "SUMMARY.md").read_text(encoding="utf-8")
    assert "| offscreen | classic |" in summary and "| offscreen | new |" in summary
    assert "| manual | both | manual |" in summary
    assert (out / "SIZES.md").is_file()
    page = (out / "index.html").read_text(encoding="utf-8")
    assert "new/captures/1366x768@150/light/today_today.png" in page
    assert "classic/captures/1366x768@150/light/today_today.png" in page
    with zipfile.ZipFile(out / "ui_matrix.zip") as z:
        names = set(z.namelist())
    assert {"index.html", "SUMMARY.md", "SIZES.md", "checks.json",
            "classic/captures/1366x768@150/light/today_today.png",
            "new/captures/1366x768@150/light/today_today.png"} <= names


# -- analyse() on deliberately broken widgets (review P2-5) ----------------------
@pytest.fixture
def qt():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    yield app
    for w in app.topLevelWidgets():
        w.close()
        w.deleteLater()
    app.processEvents()


def _names(items):
    return sorted(i["text"] for i in items)


def test_analyse_reports_every_kind_of_fault(qt):
    """Each check finds the widget broken on purpose for it, and nothing else."""
    from PySide6.QtCore import QRect
    from PySide6.QtWidgets import QFrame, QLabel, QPushButton, QScrollArea, QWidget

    root = QWidget()
    root.resize(800, 600)
    QPushButton("Fine", root).setGeometry(10, 10, 120, 30)
    QPushButton("Off window", root).setGeometry(900, 10, 120, 30)      # outside / window
    QPushButton("Below available", root).setGeometry(10, 560, 120, 30)  # outside / window
    QPushButton("Half", root).setGeometry(740, 50, 120, 30)             # clipped / window
    box = QFrame(root)
    box.setGeometry(10, 100, 100, 40)
    QPushButton("Inner", box).setGeometry(60, 5, 80, 30)                # clipped / parent
    QPushButton("Behind parent", box).setGeometry(200, 5, 80, 30)       # outside / parent
    cut = QLabel("A very long label that cannot fit in its place", root)
    cut.setGeometry(10, 160, 60, 20)                                     # truncated
    covered = QPushButton("Covered", root)
    covered.setGeometry(10, 200, 120, 30)
    lid = QLabel("Lid", root)                                            # drawn over it
    lid.setGeometry(0, 195, 200, 40)
    lid.setAutoFillBackground(True)
    lid.raise_()
    wide = QScrollArea(root)                                             # h-scroll + scroll needed
    wide.setGeometry(300, 200, 200, 150)
    content = QWidget()
    content.resize(600, 500)
    QPushButton("Below the fold", content).setGeometry(10, 400, 120, 30)
    wide.setWidget(content)
    root.show()
    qt.processEvents()

    out = ui_matrix.analyse(root, QRect(0, 0, 800, 520))
    outside = {(i["text"], i["cut_by"]) for i in out["outside"]}
    assert outside == {("Off window", "window"), ("Below available", "window"),
                       ("Behind parent", "parent")}
    assert {(i["text"], i["cut_by"]) for i in out["clipped"]} == {("Half", "window"),
                                                                  ("Inner", "parent")}
    assert "A very long label that cannot fit in its place"[:60] in _names(out["truncated"])
    assert "Fine" not in _names(out["truncated"])
    assert _names(out["covered"]) == ["Covered"]
    assert out["covered"][0]["covered_by"]["text"] == "Lid"
    assert out["scroll_needed"] == 1
    assert [h["kind"] for h in out["hscroll"]] == ["area"]
    assert out["vscroll_px"] > 0
    # overlaps (PO decision 6): the lid is drawn over the button, nothing else
    assert [sorted((o["a"]["text"], o["b"]["text"])) for o in out["overlaps"]] == [
        ["Covered", "Lid"]]
    # nothing reported for the fine button
    every = out["outside"] + out["clipped"] + out["covered"]
    assert "Fine" not in _names(every)


def test_dialog_size_and_position_are_checked(qt):
    """A dialog too large for a size does not fit; a small dialog moved off
    the available space does not fit either and its controls are outside
    (review P2-4); a small one placed by Qt fits."""
    from PySide6.QtWidgets import QDialog, QPushButton, QWidget

    window = QWidget()
    window.resize(1000, 700)
    window.show()
    size = ui_matrix.SIZE_BY_ID["1280x720@150"]          # available 853x432
    frame = ui_matrix.FRAME
    big = QDialog(window)
    big.resize(900, 700)
    QPushButton("Big OK", big).setGeometry(800, 650, 80, 30)
    small = QDialog(window)
    small.resize(300, 200)
    QPushButton("Small OK", small).setGeometry(200, 160, 80, 30)
    moved = QDialog(window)
    moved.resize(300, 200)
    QPushButton("Moved OK", moved).setGeometry(200, 160, 80, 30)
    for d in (big, small, moved):
        d.show()
    moved.move(window.pos().x() + 5000, window.pos().y() + 5000)
    qt.processEvents()
    hint = small.minimumSizeHint()
    e_big = ui_matrix._dialog_entry(big, window, size, frame, big.minimumSizeHint())
    e_small = ui_matrix._dialog_entry(small, window, size, frame, hint)
    e_moved = ui_matrix._dialog_entry(moved, window, size, frame, hint)
    assert not e_big["fits"] and e_big["overflow_px"] != [0, 0]
    assert "Big OK" in _names(e_big["outside"])
    assert e_small["fits"] and e_small["on_available"] and not e_small["moved"]
    assert e_small["outside"] == [] and e_small["clipped"] == []
    assert e_moved["moved"] and not e_moved["on_available"] and not e_moved["fits"]
    assert e_moved["overflow_px"] == [0, 0]              # its size alone would fit
    assert e_moved["off_px"][2] > 0 and e_moved["off_px"][3] > 0
    assert "Moved OK" in _names(e_moved["outside"])
    for d in (big, small, moved):
        d.close()


def test_min_size_uses_the_explicit_minimum_first(qt):
    """N-00 review 2 P3-2: Qt enforces an explicit minimumSize(), which can differ
    from minimumSizeHint() in either direction."""
    from PySide6.QtWidgets import QPushButton, QVBoxLayout, QWidget

    w = QWidget()
    QVBoxLayout(w).addWidget(QPushButton("A button with a fairly long text"))
    hint = w.minimumSizeHint()
    assert ui_matrix.min_size(w) == (hint.width(), hint.height())
    w.setMinimumSize(hint.width() + 300, hint.height() + 200)        # larger than the hint
    assert ui_matrix.min_size(w) == (hint.width() + 300, hint.height() + 200)
    w.setMinimumSize(10, 0)                                         # smaller width, no height
    assert ui_matrix.min_size(w) == (10, hint.height())
    assert ui_matrix.min_size(QWidget()) == (0, 0)                  # no hint, no minimum
