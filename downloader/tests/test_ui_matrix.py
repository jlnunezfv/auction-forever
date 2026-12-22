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
            for key in ("outside", "clipped", "truncated", "hscroll"):
                assert isinstance(report[key], list)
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
    with zipfile.ZipFile(out / "ui_matrix.zip") as z:
        names = z.namelist()
    assert "SUMMARY.md" in names and "captures/1280x720@150/dark/buy_flips.png" in names
