"""UX N-06: listexport.py, the window's Data.lua export without UI.

The behaviour (the bytes of Data.lua, the tuples, the texts) is pinned by
tests/test_export_reference.py, recorded before the extraction. These tests
only check the shape of the new module: no Qt, and the Settings page is a
thin wrapper around it."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace as NS

from auction_forever import broker_export, listexport, listsync

ROOT = Path(__file__).resolve().parents[1]


def addons(root: Path) -> Path:
    path = root / "_forever_" / "Interface" / "AddOns"
    path.mkdir(parents=True)
    return path


def test_listexport_imports_no_qt():
    code = ("import sys; import auction_forever.listexport;"
            " print(any(m.startswith('PySide6') for m in sys.modules))")
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True,
                         text=True, check=True)
    assert out.stdout.strip() == "False"


def test_refusals_keep_the_texts_and_kinds(tmp_path):
    no_folder = listexport.export_job(None, tmp_path / "history.db", {})
    assert isinstance(no_folder, listexport.Refusal)
    assert no_folder.result[0] is False and no_folder.result[2] == listsync.SETUP
    assert no_folder.shown == no_folder.result[1]
    folder = addons(tmp_path) / "PriceBrokerForever_Data"
    busy = listexport.export_job(folder, tmp_path / "history.db", {},
                                 busy=lambda title: title == "Preparing the database")
    assert isinstance(busy, listexport.Refusal)
    assert busy.result == (False, listexport.BUSY_TEXT, listsync.BUSY)
    assert busy.shown == listexport.BUSY_SHOWN


def test_the_settings_revision_is_read_when_the_job_is_built(tmp_path):
    folder = addons(tmp_path) / "PriceBrokerForever_Data"
    seen = []

    class Sync:
        @property
        def settings_rev(self):
            seen.append("read")
            return 7

    job = listexport.export_job(folder, tmp_path / "history.db",
                                {"home_market": "", "flip_budget": "x"}, sync=Sync())
    assert callable(job) and seen == ["read"]
    assert listexport.budget_of({"flip_budget": "x"}) == 0
    assert listexport.budget_of({"flip_budget": None}) == 0
    assert listexport.budget_of({}) == 0
    assert listexport.budget_of({"flip_budget": 12.5}) == 12


def test_settings_page_delegates_to_listexport(monkeypatch, tmp_path):
    from auction_forever.gui.page_settings import SettingsPage
    calls = []

    def fake(folder, db_path, prefs, busy, config, sync, journal_wait):
        calls.append((folder, db_path, prefs, busy, config, sync, journal_wait))
        return listexport.Refusal((False, "no", listsync.SETUP), "shown")
    monkeypatch.setattr(listexport, "export_job", fake)
    shown = []
    config = object()
    page = NS(_broker_folder=lambda: "F", data=NS(db_path="D"), prefs={"p": 1},
              broker_status=NS(setText=shown.append),
              shared=NS(busy="B", actions={"config": config}, sync="S"))
    assert SettingsPage._export_job(page) == (False, "no", listsync.SETUP)
    assert shown == ["shown"]
    # the recommendation journal's wait (#181): the default one, 1 s at quit
    assert calls == [("F", "D", {"p": 1}, "B", config, "S",
                      broker_export.JOURNAL_WAIT_SECONDS)]
    calls.clear()
    SettingsPage._export_job(page, broker_export.JOURNAL_WAIT_AT_QUIT_SECONDS)
    assert calls[0][-1] == broker_export.JOURNAL_WAIT_AT_QUIT_SECONDS
