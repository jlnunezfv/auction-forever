"""Smoke test of tools/demo_new_ui.py (UX phase 1 demo): the fictitious
installation it prepares, and the real app started on it in preview with the
new layout (offscreen, in a child process that is stopped afterwards)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[1] / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import demo_new_ui  # noqa: E402

from auction_forever import preview  # noqa: E402
from auction_forever.config import load_config  # noqa: E402


@pytest.fixture(scope="module")
def demo(tmp_path_factory) -> Path:
    folder = tmp_path_factory.mktemp("demo") / "af-demo"
    assert demo_new_ui.main(["--prepare-only", "--folder", str(folder), "--hours", "24"]) == 0
    return Path(os.path.realpath(folder))


def test_prepare_only_builds_a_fictitious_preview_copy(demo, capsys):
    assert (demo / preview.MARKER).is_file()
    assert json.loads((demo / demo_new_ui.STAMP).read_text(encoding="utf-8"))["fictitious"]
    assert (demo / "data" / "history.db").is_file()
    cfg, created = load_config(demo / "config.json")
    assert not created and cfg.data_dir == "data"
    for key in preview.GAME_PATH_KEYS + ("tsm_path", "backup_dir", "archive_dir"):
        assert getattr(cfg, key) == "", key
    prefs = json.loads((demo / "prefs.json").read_text(encoding="utf-8"))
    assert prefs["ui_shell"] == "new" and prefs["setup_done"] is True
    # preview would start on it: no refusal of the folder or of a setting
    assert preview.installation_problem(str(demo), demo_new_ui.DOWNLOADER) == ""
    assert preview.settings_problems(demo, demo / "config.json", demo / "prefs.json") == []
    # the commands printed: Python and the .exe, both with --preview <folder>
    commands = demo_new_ui.describe(demo, classic=True)
    assert f'--preview "{demo}" --classic' in commands and "AuctionForever.exe" in commands
    assert demo_new_ui.app_command(demo)[-2:] == ["--preview", str(demo)]


def test_a_used_or_app_folder_is_refused(tmp_path):
    used = tmp_path / "used"
    used.mkdir()
    (used / "something.txt").write_text("x")
    with pytest.raises(demo_new_ui.DemoError):
        demo_new_ui.prepare(used)
    with pytest.raises(demo_new_ui.DemoError):
        demo_new_ui.prepare(demo_new_ui.DOWNLOADER / "demo-inside")
    with pytest.raises(demo_new_ui.DemoError):
        demo_new_ui.check_prepared(used)
    assert not (demo_new_ui.DOWNLOADER / "demo-inside").exists()


def test_the_app_starts_in_preview_with_the_new_layout(demo):
    env = demo_new_ui.app_env()
    env["QT_QPA_PLATFORM"] = "offscreen"
    process = subprocess.Popen(demo_new_ui.app_command(demo), cwd=str(demo_new_ui.DOWNLOADER),
                               env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    prefs: dict = {}
    try:
        end = time.monotonic() + 120
        while time.monotonic() < end and process.poll() is None:
            try:
                prefs = json.loads((demo / "prefs.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                prefs = {}
            if prefs.get("shell_page"):   # written only by the new window
                break
            time.sleep(0.5)
        alive = process.poll() is None
    finally:
        process.terminate()
        try:
            _out, err = process.communicate(timeout=20)
        except subprocess.TimeoutExpired:
            process.kill()
            _out, err = process.communicate()
    assert alive, err.decode(errors="replace")[-2000:]
    assert prefs.get("shell_page") == "today/today"
    assert prefs.get("ui_shell") == "new" and prefs.get("ui_shell_fallback") == ""
    assert (demo / preview.TMP_NAME).is_dir()          # preview made its own temp folder
    assert (demo / "auction_forever.log").is_file()    # the log stays in the copy
    sync = prefs.get("sync_state") or {}
    assert sync.get("stage") != "loaded"                # never green without a receipt


def test_the_demo_documents_the_preview_sync_state_and_the_simulated_scenarios(demo):
    """UX N-12 (PO 23-12): in preview Data.lua is never written, so the demo says
    "Preview · Game sync disabled" (not "Data.lua not written — Retry") and how to
    open the simulated scenarios; D-04 is in the classic window too."""
    from auction_forever.gui import page_status
    from auction_forever.gui.ui import sync as S
    assert demo_new_ui.PREVIEW_SYNC == S.PREVIEW_SHORT == "Preview \u00b7 Game sync disabled"
    assert demo_new_ui.SCENARIOS_ENV == page_status.DEMO_ENV
    for classic in (False, True):
        text = demo_new_ui.describe(demo, classic)
        assert S.PREVIEW_SHORT in text and "Data › Status › Simulate" in text
        assert "Show developer tools" in text and f"{page_status.DEMO_ENV}=1" in text
        assert "D-04" in text and "Retry" not in text.replace("no Retry", "")
        assert "not written" not in text
    assert demo_new_ui.app_env(sync_scenarios=True)[page_status.DEMO_ENV] == "1"
    assert page_status.DEMO_ENV not in demo_new_ui.app_env() or \
        os.environ.get(page_status.DEMO_ENV) == demo_new_ui.app_env()[page_status.DEMO_ENV]


def test_the_comparison_captures_show_preview_as_the_demo_does():
    import demo_captures
    names = [s[0] for s in demo_captures.SCREENS]
    assert len(set(names)) == len(names) and names == sorted(names)
    preview_screen = next(s for s in demo_captures.SCREENS if s[4] == "preview")
    assert "Preview · Game sync disabled" in preview_screen[1]
    assert not [s for s in demo_captures.SCREENS if "not written" in s[1]]
    assert set(demo_captures.STAGES) == {s[4] for s in demo_captures.SCREENS} - {"no_card", "card"}
