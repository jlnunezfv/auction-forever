"""tools/ui_index.py: the static HTML index of the UI captures and its
source-tagged checks (PO decisions 1 and 6 of 23-12). Pure Python: synthetic
reports in the shape tools/ui_matrix.py writes, no Qt."""
import json
import re
import sys
from pathlib import Path

DOWNLOADER = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(DOWNLOADER / "tools"))

import ui_index  # noqa: E402

EVIL = '</script><img src=x onerror="alert(1)">'


def _capture(page, size="1280x720@150", theme="light", window=(837, 393), **extra):
    c = {"size": size, "theme": theme, "page": page, "label": page.title(),
         "available": [853, 432], "frame": [16, 39], "actual_window": list(window),
         "fits": window[0] <= 837 and window[1] <= 393, "outside": [], "clipped": [],
         "covered": [], "truncated": [], "hscroll": [], "png": "x.png", "png_px": list(window),
         "switch_ms": 12, "first_visit": False, "loaded": True, "app_errors": []}
    c.update(extra)
    return c


def _report(shell, platform, captures, dialogs=(), scaling="logical"):
    meta = {"generated": "2026-12-23 08:00 UTC", "platform": platform, "scaling": scaling,
            "pages": 2, "themes": "light,dark"}
    if shell:
        meta["shell"] = shell
        meta["pairs"] = {"settings/settings": "settings/essentials"} if shell == "new" else {}
    screen = {"geometry": [0, 0, 1280, 720], "available": [0, 0, 1280, 672],
              "device_pixel_ratio": 1.5, "logical_dpi": 96.0}
    runs = [{"theme": t, "process": "1.5", "platform": platform, "screen": screen,
             "build_ms": 900, "startup_ms": 3000, "default_window": [1000, 600],
             "minimum_window": [800, 380], "frame": [16, 39], "frame_source": "measured"}
            for t in ("light", "dark")]
    return {"meta": meta, "captures": list(captures), "dialogs": list(dialogs), "runs": runs}


def _write(folder: Path, report: dict) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "report.json").write_text(json.dumps(report), encoding="utf-8")
    for c in report["captures"]:
        png = folder / "captures" / c["size"] / c["theme"] / (c["page"].replace("/", "_")
                                                             + ".png")
        png.parent.mkdir(parents=True, exist_ok=True)
        png.write_bytes(b"\x89PNG fake")


def test_three_kinds_of_overflow():
    """PO decision 1: window, page and inner table overflow are told apart."""
    window = ui_index.overflow(_capture("a/b", window=(1413, 425)))
    assert window == {"window_px": [576, 32], "page_px": 0, "tables": []}
    page = ui_index.overflow(_capture("a/b", shell={"page_hscroll_px": 40}, hscroll=[
        {"class": "QScrollArea", "name": "", "kind": "area", "range_px": 25},
        {"class": "QTableView", "name": "Flips", "kind": "table", "range_px": 675}]))
    assert page == {"window_px": [0, 0], "page_px": 40,
                    "tables": [{"name": "Flips", "px": 675}]}
    assert ui_index.overflow(_capture("a/b", hscroll=[
        {"class": "QTextEdit", "name": "", "kind": "text", "range_px": 9}]))["page_px"] == 9


def test_hidden_buttons_are_outside_cut_or_covered_buttons():
    c = _capture("a/b", outside=[{"class": "QPushButton", "text": "Save"},
                                 {"class": "QLabel", "text": "x"}],
                 clipped=[{"class": "QToolButton", "text": "", "name": "More"}],
                 covered=[{"class": "QPushButton", "text": "Queue"}])
    assert ui_index.hidden_buttons(c) == [{"text": "Save", "why": "outside"},
                                          {"text": "More", "why": "cut"},
                                          {"text": "Queue", "why": "covered"}]


def test_source_tags():
    assert ui_index.source_of("windows") == "Windows real"
    assert ui_index.source_of("offscreen") == "offscreen"
    assert ui_index.source_of(None) == "offscreen"
    assert ui_index.source_of("xcb").startswith("xcb")


def _both(tmp_path: Path) -> Path:
    classic = [_capture("today/today", window=(1413, 925)),
               _capture("today/today", theme="dark", window=(1413, 925)),
               _capture("settings/settings", label=EVIL,
                        truncated=[{"class": "QLabel", "text": EVIL}])]
    new = [_capture("today/today", hscroll=[{"class": "QTableView", "name": "T",
                                            "kind": "table", "range_px": 50}],
                    shell={"page_hscroll_px": 0, "destinations": 10,
                           "destinations_visible": 10}, overlaps=[]),
           _capture("today/today", theme="dark", shell={"page_hscroll_px": 0,
                    "destinations": 10, "destinations_visible": 9},
                    overlaps=[{"a": {"class": "QLabel", "text": "A"},
                               "b": {"class": "QPushButton", "text": "B"}, "px": [5, 5]}]),
           _capture("settings/essentials", shell={"destinations": 10,
                                                  "destinations_visible": 10}, overlaps=[])]
    dialogs = [{"name": "auction", "theme": "light", "title": "Auction", "size": [700, 720],
                "per_size": {"1280x720@150": {"fits": True, "buttons_visible": True,
                                              "size": [820, 390]}}}]
    out = tmp_path / "out"
    _write(out / "classic", _report("classic", "windows", classic, scaling="qt"))
    _write(out / "new", _report("new", "windows", new, dialogs, scaling="qt"))
    png = out / "new" / "captures" / "dialogs" / "1280x720@150" / "light" / "auction.png"
    png.parent.mkdir(parents=True)
    png.write_bytes(b"\x89PNG fake")
    return out


def test_index_of_both_windows_is_self_contained_and_tagged(tmp_path):
    out = _both(tmp_path)
    (out / "windows_screen.json").write_text(
        '\ufeff{"bounds": [0, 0, 1920, 1080], "working_area": [0, 0, 1920, 1040]}',
        encoding="utf-8")                   # PowerShell writes a BOM
    page = ui_index.build(out).read_text(encoding="utf-8")
    # no external URL, no external script / style / font
    assert not re.search(r"https?://", page)
    markup = re.sub(r'<script type="application/json" id="data">.*?</script>', "", page,
                    flags=re.S)
    assert "<link" not in markup and not re.search(r"<\w+[^>]*\ssrc=", markup)
    assert "@import" not in markup and "url(" not in markup
    # report texts never reach the page as markup: the data block has no "<"
    assert EVIL not in page and page.count("<img") == 0
    assert markup.count("<script") == 1
    data = json.loads(re.search(r'<script type="application/json" id="data">(.*?)</script>',
                                page, re.S).group(1))
    # filters: window (side by side), resolution, scaling, theme, page
    for f in ("f-shell", "f-res", "f-scale", "f-theme", "f-page"):
        assert f'id="{f}"' in page
    assert {c["shell"] for c in data["captures"]} == {"classic", "new"}
    assert data["pairs"] == {"settings/settings": "settings/essentials"}
    assert {c["png"] for c in data["captures"]} >= {
        "classic/captures/1280x720@150/light/today_today.png",
        "new/captures/1280x720@150/dark/today_today.png"}
    assert data["dialogs"][0]["png"] == "new/captures/dialogs/1280x720@150/light/auction.png"
    # every check row has one of the three sources
    assert {r["source"] for r in data["checks"]} == {"Windows real", "manual"}
    by = {(r["check"], r["shell"]): r for r in data["checks"]}
    assert by[("window_overflow", "classic")]["status"] == "warn"
    assert "576 px wide" in by[("window_overflow", "classic")]["detail"]
    assert by[("window_overflow", "new")]["status"] == "ok"
    assert by[("table_overflow", "new")]["result"] == "1 of 3 captures"
    assert by[("overlaps", "classic")]["status"] == "n/a"     # older tool: not measured
    assert by[("overlaps", "new")]["result"] == "1 of 3 captures"
    assert by[("destinations", "new")]["status"] == "warn"
    assert by[("truncated", "classic")]["status"] == "warn"
    assert sum(r["source"] == "manual" for r in data["checks"]) == len(ui_index.MANUAL)
    # theme differences: the new window's Today differs (destinations do not
    # count; the overlap and the table do)
    diffs = {(d["shell"], d["page"]): d["diff"] for d in data["theme_diffs"]}
    assert set(diffs) == {("new", "today/today")}
    assert diffs[("new", "today/today")]["overlaps"] == [0, 1]
    # the screen: physical = logical x devicePixelRatio, taskbar at the bottom
    s = data["screens"][0]
    assert s["physical"] == [1920, 1080] and s["logical"] == [1280, 720]
    assert s["taskbar"]["side"] == "bottom" and s["taskbar"]["px"] == 48
    assert s["effective_scale"] == "150 %" and s["source"] == "Windows real"
    assert data["windows_screen"]["working_area"] == [0, 0, 1920, 1040]
    assert data["performance"]["switch_by_size"]["1280x720@150"] == {"classic": 12, "new": 12}
    assert json.loads((out / "checks.json").read_text(encoding="utf-8"))["checks"]
    md = ui_index.checks_markdown(out)
    assert md.startswith("| Source | Window |") and "| manual | both | manual |" in md


def test_markdown_lists_the_largest_flagged_captures_of_every_warning(tmp_path):
    """The job's summary names the captures of each warning (window, size,
    theme, page and the measure), the largest first, at most TOP_FLAGGED,
    so the warnings can be read without downloading the ZIP."""
    caps = [_capture(f"p/{i:02d}", shell={"page_hscroll_px": i, "destinations": 10,
                                          "destinations_visible": 10 - (i == 3)})
            for i in range(1, 26)]
    caps.append(_capture("p/evil", label=EVIL, shell={"page_hscroll_px": 0},
                         truncated=[{"class": "QLabel", "text": EVIL}]))
    out = tmp_path / "out"
    _write(out, _report("new", "windows", caps, scaling="qt"))
    md = ui_index.checks_markdown(out)
    head, _, rest = md.partition("\n\n")
    assert head.startswith("| Source | Window |")
    block = rest.split("**Windows real · new · Page overflow")[1].split("\n\n**")[0]
    rows = [r for r in block.splitlines() if r.startswith("| new |")]
    assert len(rows) == ui_index.TOP_FLAGGED
    assert rows[0] == "| new | 1280x720@150 | light | p/25 | 25 px sideways |"
    assert rows[-1].startswith("| new | 1280x720@150 | light | p/06 |")
    assert "... and 5 more" in block
    assert "| new | 1280x720@150 | light | p/03 | 9 of 10 destinations visible |" in md
    assert "&lt;/script&gt;" in md and EVIL not in md       # report texts are escaped
    assert "Dialogs" not in rest                             # only the warnings


def test_index_of_one_classic_run_of_the_n00_tool(tmp_path):
    """A report without "shell" (tools/ui_matrix.py of N-00), offscreen."""
    out = tmp_path / "one"
    _write(out, _report(None, "offscreen", [_capture("buy/flips"),
                                            _capture("buy/flips", theme="dark")]))
    assert ui_index.main([str(out)]) == 0
    page = (out / "index.html").read_text(encoding="utf-8")
    data = json.loads(re.search(r'id="data">(.*?)</script>', page, re.S).group(1))
    assert {c["shell"] for c in data["captures"]} == {"classic"}
    assert data["captures"][0]["png"] == "captures/1280x720@150/light/buy_flips.png"
    assert {r["source"] for r in data["checks"]} == {"offscreen", "manual"}
    assert data["theme_diffs"] == [] and data["windows_screen"] is None


def test_p1_visible_check_of_columnfit_tables(tmp_path):
    """UX N-25 (design 30 §2.6): "P1 columns visible" counts the captures whose
    ColumnFit tables show every P1 column; n/a while no page uses ColumnFit."""
    def fitted(missing):
        return {"page_hscroll_px": 0, "fit_tables": [
            {"table": "flips_inbox", "p1": 7, "p1_missing": missing, "hscroll_px": 0,
             "hidden": 5, "all_columns": False}]}
    caps = [_capture("buy/flips", shell=fitted([])),
            _capture("buy/flips", theme="dark", shell=fitted(["flip_prob"])),
            _capture("sell/queue", shell={"page_hscroll_px": 0})]
    out = tmp_path / "out"
    _write(out, _report("new", "windows", caps, scaling="qt"))
    assert ui_index.main([str(out)]) == 0
    data = json.loads((out / "checks.json").read_text(encoding="utf-8"))
    by = {r["check"]: r for r in data["checks"] if r["shell"] == "new"}
    assert by["p1_visible"]["status"] == "warn"
    assert by["p1_visible"]["result"] == "1 of 2 captures"
    assert by["p1_visible"]["detail"] == "buy/flips"
    md = ui_index.checks_markdown(out)
    assert "| new | 1280x720@150 | dark | buy/flips | 1 of 1 tables hide a P1 column |" in md
    # no ColumnFit table in any capture: not measured, and said why
    plain = tmp_path / "plain"
    _write(plain, _report("new", "windows", [caps[2]], scaling="qt"))
    assert ui_index.main([str(plain)]) == 0
    rows = json.loads((plain / "checks.json").read_text(encoding="utf-8"))["checks"]
    row = next(r for r in rows if r["check"] == "p1_visible")
    assert row["status"] == "n/a" and "N-20" in row["result"]
