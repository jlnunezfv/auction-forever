"""Release candidate RC1: what only shows once the PRs meet.

- app.preview_path_problem (#178 N-05 preview with #186 ECO-F4/F5/F9 and
  #165 B2a in app.apply_config): a module function, so the real
  reload_settings and save_settings of app.run_gui run with nothing but the
  settings in use and the base folder (the NameError seen when #186's test
  of reload_settings met N-05).
- listexport.export_job (#178 N-06) keeps the recommendation journal's waits
  of #181: 10 s for the exports of the window, 1 s for the export at quit.
- The new Today (#188) writes the sell queue only for the region its rows
  were read for (#186 ECO-F5): the stamped region goes to queue_to_sell /
  apply_queue and its queue buttons go off when the region changes.

Fictitious data only (tmp_path, test_market.make_db)."""

from __future__ import annotations

import ast
import dataclasses
import os
import textwrap
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from auction_forever import broker_export, listexport, listsync, preview  # noqa: E402
from auction_forever.config import Config  # noqa: E402
from auction_forever.gui import app as app_module  # noqa: E402

APP = Path(app_module.__file__)


def _cfg(**kw) -> Config:
    return Config(client_id="fake", client_secret="fake", **kw)


@pytest.fixture
def copy(tmp_path, monkeypatch):
    """Preview on for a fictitious copy (the marker file says it is one)."""
    folder = tmp_path / "copy"
    (folder / "data").mkdir(parents=True)
    (folder / "config.json").write_text('{"client_id": "fake", "client_secret": "fake",'
                                        ' "region": "eu", "data_dir": "data"}',
                                        encoding="utf-8")
    (folder / "prefs.json").write_text("{}", encoding="utf-8")
    (folder / preview.MARKER).write_text("", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    preview.activate(folder)
    try:
        yield folder
    finally:
        preview._deactivate_for_tests()


# -- preview_path_problem --------------------------------------------------------------
def test_preview_path_problem_is_empty_without_preview(tmp_path):
    assert not preview.active()
    assert app_module.preview_path_problem(_cfg(data_dir="elsewhere"), _cfg(data_dir="data"),
                                           tmp_path) == ""


def test_preview_path_problem_refuses_a_changed_or_outside_folder(copy, tmp_path):
    old = _cfg(data_dir="data")
    assert app_module.preview_path_problem(old, old, copy) == ""
    changed = app_module.preview_path_problem(_cfg(data_dir="other"), old, copy)
    assert changed.startswith(preview.DISABLED) and "data_dir" in changed
    outside = app_module.preview_path_problem(_cfg(data_dir="data",
                                                   archive_dir=str(tmp_path / "out")),
                                              old, copy)
    assert outside.startswith(preview.DISABLED) and "archive_dir" in outside


def _run_gui_function(name: str, around: dict):
    """A function of app.run_gui, compiled on its own with app.py's module
    names plus `around` (what it finds in run_gui)."""
    source = APP.read_text(encoding="utf-8")
    node = next(n for n in ast.walk(ast.parse(source))
                if isinstance(n, ast.FunctionDef) and n.name == name)
    namespace = dict(vars(app_module))
    namespace.update(around)
    exec(compile(textwrap.dedent(ast.get_source_segment(source, node)), str(APP), "exec"),
         namespace)
    return namespace[name]


def test_reload_settings_needs_no_closure_for_the_preview_check(copy):
    """The real reload_settings in preview: a folder changed in config.json
    is refused with preview_path_problem's text and nothing is applied; the
    same folders are applied. No NameError: it only needs run_gui's state,
    base, the loader, status and apply_config."""
    old = _cfg(data_dir="data", region="eu")
    loaded = {"cfg": dataclasses.replace(old, data_dir="moved")}
    said, applied = [], []
    reload_settings = _run_gui_function("reload_settings", {
        "state": {"cfg": old, "problems": []}, "base": copy, "cfg_file": None,
        "load_valid_config": lambda _f: (loaded["cfg"], []),
        "status": said.append, "apply_config": applied.append})
    reload_settings()
    assert applied == [] and len(said) == 1
    assert said[0].startswith("Settings not reloaded: " + preview.DISABLED)
    assert "data_dir" in said[0]
    loaded["cfg"] = dataclasses.replace(old, region="us")
    reload_settings()
    assert [c.region for c in applied] == ["us"] and said[-1] == "Settings reloaded."


def test_save_settings_in_preview_refuses_a_changed_folder(copy):
    old = _cfg(data_dir="data")
    saved = []
    save_settings = _run_gui_function("save_settings", {
        "state": {"cfg": old, "problems": []}, "base": copy, "cfg_file": None,
        "save_config": lambda c, _f: saved.append(c), "apply_config": saved.append,
        "status": lambda _t: None, "data_dir": copy / "data", "window": None})
    problem = save_settings(dataclasses.replace(old, data_dir="moved"))
    assert problem.startswith(preview.DISABLED) and "data_dir" in problem
    assert saved == []


# -- listexport keeps the journal's waits (#181 with #178 N-06) ---------------------------
def _settings_page_stub(seen):
    def export(conn, region, folder, home, budget=0, settings_rev=None,
               journal_wait=broker_export.JOURNAL_WAIT_SECONDS, **_kw):
        seen.append(journal_wait)
        raise broker_export.ExportError("stand-in")
    return export


@pytest.mark.parametrize("wait", [None, broker_export.JOURNAL_WAIT_AT_QUIT_SECONDS])
def test_export_job_passes_the_journal_wait(tmp_path, monkeypatch, wait):
    from auction_forever import dbfiles
    seen: list[float] = []
    monkeypatch.setattr(broker_export, "export", _settings_page_stub(seen))
    monkeypatch.setattr(broker_export, "check_folder", lambda _f: "")
    monkeypatch.setattr(broker_export, "save_status", lambda *_a, **_k: None)
    monkeypatch.setattr(dbfiles, "connect_ro",
                        lambda *_a, **_k: SimpleNamespace(close=lambda: None))
    prefs = {"home_market": "", "flip_budget": 0}
    kw = {} if wait is None else {"journal_wait": wait}
    job = listexport.export_job(tmp_path, tmp_path / "history.db", prefs, **kw)
    assert callable(job)
    ok, _text, kind = job(None)
    assert not ok and kind == listsync.FAILED
    assert seen == [broker_export.JOURNAL_WAIT_SECONDS if wait is None else wait]


def test_the_quit_export_of_settings_uses_the_short_journal_wait():
    """SettingsPage.export_now (the export at quit) asks _export_job for the
    short wait, and _export_job hands it to listexport.export_job."""
    from auction_forever.gui import page_settings
    source = Path(page_settings.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)
    fns = {n.name: n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
    now = ast.get_source_segment(source, fns["export_now"])
    assert "self._export_job(broker_export.JOURNAL_WAIT_AT_QUIT_SECONDS)" in now
    job = ast.get_source_segment(source, fns["_export_job"])
    assert "journal_wait=journal_wait" in job and "listexport.export_job(" in job


# -- the classic window stays the default; the new one is chosen in Settings -------------
def test_a_new_installation_opens_the_classic_window(tmp_path):
    from auction_forever.gui import host
    from auction_forever.prefs import Prefs
    prefs = Prefs(tmp_path / "prefs.json")       # no prefs.json yet: a new installation
    assert prefs[host.PREF] == host.CLASSIC
    assert host.shell_choice(prefs) == host.CLASSIC
    # an installation of 2.0.619 has no ui_shell key: also the classic window
    (tmp_path / "old.json").write_text('{"theme": "dark", "market": "pve_horde"}',
                                       encoding="utf-8")
    assert host.shell_choice(Prefs(tmp_path / "old.json")) == host.CLASSIC
    assert host.SWITCH_TEXT[host.NEW] == "Try the new layout"


def test_methodology_explains_the_rc1_writes_and_the_new_today():
    """RC1 UX review 1, P2-1 (the rule that Formulas & methodology is updated
    with every change): the acquisition market of a manual purchase (#182),
    the shown market and region of every write (#180, #183-#186), the craft
    list's Clear (#185) and the new Today (#188) are explained; the D-04
    notice and the B2a limit wording are kept (the limit is never called a
    guarantee)."""
    import re

    from auction_forever import methodology

    by_anchor = {a: (t, b) for a, t, b in methodology.sections()}
    _t, writes = by_anchor["writes"]
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", writes))
    for phrase in ("Known", "Suggested", "Asked", "first in, first out cost",
                   "nothing was written", "before a confirmation box",
                   "Clearing the craft list", "not a guarantee"):
        assert phrase in text, phrase
    _t, today = by_anchor["today"]
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", today))
    for phrase in ("Next safe action", "Recover", "Priority actions", "Postponed",
                   "3 rows", "5 rows", "8 rows", "lower than 500 px", "two lines",
                   "Try the new layout", "classic window stays the default"):
        assert phrase in text, phrase
    page = methodology.html()
    assert "What the limit does not guarantee" in page             # B2a section kept
    assert "While the accounting fix is not finished" in page      # D-04 kept
    assert "Cash flow, 7 d" in page
    assert not re.search(r"limit (is|as) a guarantee", page)
