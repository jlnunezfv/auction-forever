"""Report 45 §18 (product owner decision of 20-12): automatic flips are locked
until the phase 2 protections are accepted and the product owner lifts the
lock (autoflip_lock.LOCKED, a constant of the code, not a setting).

Every way a setting can turn them on, and every way the buy list reaches the
game, is checked with the lock on; each test also lifts the lock for a moment
(the control) to show the same setup WOULD send the flip, so a pass is not
an accident of the fixture. The addon side is addon/tests/test_autoflip_lock.py.
"""

from __future__ import annotations

import json
import os
import time

import pytest

from auction_forever import autoflip_lock, buylist, flipping, flipsupport, prefs, tuning
from auction_forever import broker_export as be
from auction_forever.config import Config, load_config, parse_config_text, save_config
from auction_forever.history import HistoryDB
from auction_forever.market import WatchlistStore
from test_broker_export import addons
from test_buylist_b1 import HOME, REGION, H, flip, scan

ON = {"flip_auto_buy_list": True, "flip_auto_budget": 10**9, "flip_auto_max_age": 6.0,
      "flip_support": True}


@pytest.fixture
def env(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    yield db
    db.close()


@pytest.fixture
def settings_on():
    """The automatic list turned on in the settings (tuning.apply is what every
    process runs with the stored settings: window, download, statistics,
    addon import, backup restore)."""
    tuning.apply(ON)
    assert flipping.AUTO_BUY_LIST is True and flipsupport.ENABLED is True
    yield
    tuning.apply({})


def now_flip(db, item=10, now=None):
    """A flip that passes every guarantee at `now` (default: the real clock,
    for the paths that do not take a time)."""
    now = int(now or time.time())
    scan(db.conn, now - 2 * H)
    flip(db.conn, item, computed_at=now - H)
    return now


def flips_in(rows):
    return [r["itemID"] for r in rows if r.get("source") == "flip"]


def lua_flips(lua: str) -> int:
    block = lua.split("  shopping = {", 1)[1].split("\n  },", 1)[0]
    return block.count('source = "flip"')


def unlocked(monkeypatch):
    monkeypatch.setattr(autoflip_lock, "LOCKED", False)


# -- the lock itself --------------------------------------------------------------------
def test_the_lock_is_on_and_is_not_a_setting():
    assert autoflip_lock.LOCKED is True
    assert autoflip_lock.allowed(True) is False and autoflip_lock.allowed(False) is False
    # no setting, preference or config key can reach it
    assert not any("autoflip_lock" in p.key or p.key.endswith("_locked") for p in tuning.PARAMS)
    assert not any("autoflip_lock" in k or k.endswith("_locked") for k in prefs.DEFAULTS)
    assert "LOCKED" not in {attr for p in tuning.PARAMS for (_mod, attr, _s) in p.targets}


def test_the_setting_and_its_value_are_kept():
    """Not removed: the setting is still there, with its default, and a stored
    ON stays stored (only its effect is locked)."""
    assert tuning.BY_KEY["flip_auto_buy_list"].default is False
    assert tuning.clean({"flip_auto_buy_list": True})["flip_auto_buy_list"] is True


# -- every source of an ON setting ------------------------------------------------------
@pytest.mark.parametrize("how", ["advanced settings", "imported or restored settings",
                                 "old stored setting kept after the B1 switch"])
def test_on_from_any_settings_path_sends_no_flip(env, how, monkeypatch):
    analysis = dict(ON)
    if how == "old stored setting kept after the B1 switch":
        analysis, changed = buylist.migrate(analysis, prefs_done=True)
        assert changed is False and analysis["flip_auto_buy_list"] is True
    try:
        tuning.apply(analysis)
        now = now_flip(env, now=1_797_700_000)
        rows, held = buylist.plan(env.conn, REGION, HOME, now)
        assert flips_in(rows) == []
        assert [b["reason"] for b in held] == [autoflip_lock.LOCKED_REASON]
        unlocked(monkeypatch)                                         # control
        assert flips_in(buylist.plan(env.conn, REGION, HOME, now)[0]) == [10]
    finally:
        tuning.apply({})


def test_on_written_straight_into_config_json_sends_no_flip(env, tmp_path, monkeypatch):
    path = tmp_path / "config.json"
    save_config(Config(region=REGION), path)
    raw = parse_config_text(path.read_text(encoding="utf-8-sig"))
    raw["analysis"] = dict(ON)                                 # edited by hand
    path.write_text(json.dumps(raw), encoding="utf-8")
    try:
        cfg, _created = load_config(path)
        assert cfg.analysis["flip_auto_buy_list"] is True and flipping.AUTO_BUY_LIST is True
        now = now_flip(env, now=1_797_700_000)
        assert flips_in(be.shopping(env.conn, REGION, HOME, now)) == []
        unlocked(monkeypatch)                                         # control
        assert flips_in(be.shopping(env.conn, REGION, HOME, now)) == [10]
    finally:
        tuning.apply({})


# -- every way the buy list reaches the game -------------------------------------------
def test_list_generation_holds_every_candidate_back_with_the_lock(env, settings_on):
    now = now_flip(env, now=1_797_700_000)
    flip(env.conn, 11, computed_at=now - H, grade="B")
    view = buylist.prepared(env.conn, REGION, HOME, now)
    assert view["locked"] is True and view["auto"] is False and view["auto_setting"] is True
    assert view["groups"]["flip"] == []
    assert {b["itemID"]: b["reason"] for b in view["groups"]["blocked"]} == {
        10: autoflip_lock.LOCKED_REASON, 11: autoflip_lock.LOCKED_REASON}


def test_manual_export_writes_no_flip_and_says_locked(env, tmp_path, settings_on, monkeypatch):
    """Send to addon, Send buttons and every list or setting change call
    broker_export.export (listsync.py)."""
    folder = addons(tmp_path) / be.DATA_ADDON
    folder.mkdir()
    now = now_flip(env)
    be.export(env.conn, REGION, folder, HOME, now=now, budget=10**6)
    lua = (folder / "Data.lua").read_text()
    assert lua_flips(lua) == 0
    assert "  autoFlip = { maxAgeH = 6, locked = true, }," in lua.splitlines()
    unlocked(monkeypatch)                                             # control
    be.export(env.conn, REGION, folder, HOME, now=now)
    assert lua_flips((folder / "Data.lua").read_text()) == 1


def test_automatic_export_after_download_writes_no_flip(env, tmp_path, settings_on, monkeypatch):
    """The background and headless path: the download and statistics
    processes call export_after_download with the stored settings."""
    folder = addons(tmp_path)
    (tmp_path / "prefs.json").write_text(json.dumps({"home_market": HOME,
                                                     "flip_budget": 10**6}))
    cfg = Config(region=REGION, wow_addons_path=str(folder))
    now_flip(env)
    assert be.export_after_download(env.conn, cfg, tmp_path, tmp_path) is not None
    assert lua_flips((folder / be.DATA_ADDON / "Data.lua").read_text()) == 0
    unlocked(monkeypatch)                                             # control
    assert be.export_after_download(env.conn, cfg, tmp_path, tmp_path) is not None
    assert lua_flips((folder / be.DATA_ADDON / "Data.lua").read_text()) == 1


def test_the_lua_writer_drops_an_automatic_entry_by_itself(env):
    """A second guard: whatever reaches to_lua, an automatic entry is not
    written while locked (your own and crafting entries are)."""
    data = be.collect(env.conn, REGION, HOME, 1_797_700_000)
    data["shopping"] = [
        {"market": HOME, "itemID": 10, "suffix": "", "maxPrice": 100, "units": 5,
         "resell": 200, "source": "flip", "name": "a"},
        {"market": HOME, "itemID": 13, "suffix": "", "maxPrice": 40, "units": 100,
         "resell": 80, "source": "list", "name": "b"},
        {"market": HOME, "itemID": 14, "suffix": "", "maxPrice": 40, "units": 10,
         "resell": None, "source": "craft", "name": "c"}]
    lua = be.to_lua(data)
    assert lua_flips(lua) == 0
    assert "itemID = 13," in lua and "itemID = 14," in lua and "itemID = 10," not in lua


# -- what keeps working -----------------------------------------------------------------
def test_your_entries_crafting_and_accepted_flips_are_still_sent(env, settings_on):
    now = now_flip(env, now=1_797_700_000)
    flip(env.conn, 12, computed_at=now - H)
    store = WatchlistStore(env.path)
    store.add_shopping(REGION, HOME, 13, "", 40, 100, note="mine")
    # a flip you accept yourself from Buy, Flips is your own entry ("Add to the buy list")
    store.add_shopping(REGION, HOME, 12, "", 100, 10, resell=200, note="accepted flip")
    rows = be.shopping(env.conn, REGION, HOME, now)
    assert sorted((r["itemID"], r["source"]) for r in rows) == [(12, "list"), (13, "list")]


def test_crafting_reagents_still_go_through_the_plan(env, settings_on, monkeypatch):
    from auction_forever import crafting
    craft = {"market": HOME, "itemID": 20, "suffix": "", "maxPrice": 50, "units": 8,
             "resell": None, "source": "craft"}
    monkeypatch.setattr(crafting, "shopping_entries", lambda conn, region: ([dict(craft)], []))
    now = now_flip(env, now=1_797_700_000)
    rows = be.shopping(env.conn, REGION, HOME, now)
    assert [(r["itemID"], r["source"]) for r in rows] == [(20, "craft")]


def test_the_budget_picker_still_reaches_the_game(env, tmp_path, settings_on):
    """The manual budget picker (Buy, Flips) only sets the Broker Buy header
    budget; it is written as before and adds no automatic entry."""
    folder = addons(tmp_path) / be.DATA_ADDON
    folder.mkdir()
    now = now_flip(env)
    be.export(env.conn, REGION, folder, HOME, now=now, budget=123456)
    lua = (folder / "Data.lua").read_text()
    assert "  budget = 123456," in lua.splitlines() and lua_flips(lua) == 0


def test_an_automatic_entry_is_never_turned_into_your_own(env, settings_on):
    """Nothing copies a held-back automatic flip into your buy list: it stays
    a held-back flip, and my_shopping only has what you added."""
    now = now_flip(env, now=1_797_700_000)
    buylist.plan(env.conn, REGION, HOME, now)
    be.collect(env.conn, REGION, HOME, now)
    assert env.conn.execute("SELECT COUNT(*) FROM my_shopping").fetchone()[0] == 0
    assert [b["source"] for b in buylist.plan(env.conn, REGION, HOME, now)[1]] == ["flip"]


# -- Settings ---------------------------------------------------------------------------
def test_settings_show_the_option_disabled_with_the_reason():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)
    from PySide6.QtWidgets import QApplication, QLabel

    from auction_forever.gui.settings_analysis import AnalysisTab
    app = QApplication.instance() or QApplication([])
    tab = AnalysisTab("flip", "Flipping.")
    try:
        w = tab.editors["flip_auto_buy_list"]
        assert w.isEnabled() is False
        texts = [lb.text() for lb in tab.findChildren(QLabel) if lb.objectName() == "autoflip_locked"]
        assert texts[0] == autoflip_lock.LOCKED_TEXT and len(texts) == 3
        assert not tab.editors["flip_auto_budget"].isEnabled()     # inert while locked
        assert not tab.editors["flip_auto_max_age"].isEnabled()
        assert "flip_auto_buy_list" not in tab.notes   # no "turn that check on to use it"
        tab.set_values({"flip_auto_buy_list": True, "flip_auto_budget": 5000})
        vals = tab.values()
        assert vals["flip_auto_buy_list"] is True and vals["flip_auto_budget"] == 5000  # kept
        assert tab.editors["flip_exclude_days"].isEnabled()   # the rest stays editable
    finally:
        tab.deleteLater()
        app.processEvents()
