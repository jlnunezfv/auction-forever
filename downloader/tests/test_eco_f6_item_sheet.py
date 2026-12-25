"""ECO-F6: the economic actions of the item sheet ("Add to sell queue" and
"Buy / track ▾": buy list, paper trade, purchase) are off while the data
shown is of an older load: another auction house, region, item or modifier
(audit F6 of docs/audit/eco-addpicks/AUDIT_STALE_CONTEXT.md: during the
reload after a market switch the sheet still showed the old market's data
and "Add to sell queue" wrote the entry for the new active market). They
come back once the data of the active context shows.

The sheet's background read is held per market with a gate (slow reload) or
made to fail, so the races are deterministic. Fictitious data only (temp
dirs); the Wowhead name lookup is stubbed (no network)."""

from __future__ import annotations

import os
import threading
import time
from types import SimpleNamespace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)

from PySide6.QtWidgets import QApplication, QDialog  # noqa: E402

from auction_forever import dbfiles  # noqa: E402
from auction_forever.config import Config  # noqa: E402
from auction_forever.gui.core import Shared  # noqa: E402
from auction_forever.gui.main_window import MainWindow  # noqa: E402
from auction_forever.prefs import Prefs  # noqa: E402
from test_market import make_db  # noqa: E402
from qt_cleanup import delete_window  # noqa: E402

A, B = "pve_alliance", "pve_horde"
SILK, LINEN = 4306, 2589


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


class Gate:
    """Wraps MarketData.velocity (read only by the sheet's background load):
    hold(market) makes the next loads of it wait, failing makes them raise."""

    def __init__(self, real):
        self.real = real
        self.gates: dict[str, threading.Event] = {}
        self.failing: set[str] = set()

    def hold(self, market):
        self.gates[market] = threading.Event()

    def release(self, market):
        self.gates.pop(market).set()

    def __call__(self, item_id, ctx, suffix=None):
        gate = self.gates.get(ctx.market)
        if gate is not None:
            gate.wait(10)
        if ctx.market in self.failing:
            raise RuntimeError("database is locked")
        return self.real(item_id, ctx, suffix)


@pytest.fixture
def env(app, tmp_path, monkeypatch):
    from auction_forever import wowhead
    from auction_forever.gui import page_portfolio
    monkeypatch.setattr(wowhead, "fetch_name", lambda _i: None)
    data = make_db(tmp_path)
    addons = tmp_path / "_forever_" / "Interface" / "AddOns"
    addons.mkdir(parents=True)
    prefs = Prefs(tmp_path / "prefs.json")
    prefs["market"] = A
    shared = Shared(data.db_path, prefs)
    cfg = Config(client_id="id", client_secret="secret", wow_addons_path=str(addons))
    shared.actions.update({"config": lambda: cfg, "save_config": lambda c: "",
                           "interval": lambda: 15, "progress": lambda: None})
    gate = Gate(shared.data.velocity)
    shared.data.velocity = gate
    opened: list = []

    def accept(dialog):              # the trade dialog, accepted as prefilled
        opened.append(dialog)
        return QDialog.Accepted
    monkeypatch.setattr(page_portfolio.TradeDialog, "exec", accept)
    status: list = []
    shared.status.connect(status.append)
    w = MainWindow(shared)
    item = w.pages["item"]
    w.go("item")
    item.show_item(SILK)
    wait(lambda: item.loading.isHidden())
    env = SimpleNamespace(window=w, shared=shared, item=item, gate=gate, db=data.db_path,
                          opened=opened, status=status,
                          folder=addons / "PriceBrokerForever_Data")
    yield env
    for g in list(gate.gates.values()):
        g.set()
    wait(lambda: item.loading.isHidden(), fail=False)
    delete_window(w)   # now, not at the end of the run (qt_cleanup)


def wait(cond, timeout=10.0, fail=True):
    end = time.time() + timeout
    while time.time() < end:
        QApplication.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    if fail:
        raise AssertionError("timed out")
    return False


def loaded(env):
    wait(lambda: env.item.loading.isHidden())


def query(env, sql) -> list[tuple]:
    conn = dbfiles.connect_ro(env.db)
    try:
        return sorted(tuple(r) for r in conn.execute(sql).fetchall())
    finally:
        conn.close()


def queued(env):
    return query(env, "SELECT region, market, item_id, suffix FROM my_sell_queue")


def shopping(env):
    return query(env, "SELECT region, market, item_id FROM my_shopping")


def buys(env):
    return query(env, "SELECT region, market, item_id, paper FROM my_buys")


def lists_rev(env) -> int:
    from auction_forever import listsync
    conn = dbfiles.connect_ro(env.db)
    try:
        return int(listsync.state(conn).get("lists_rev", 0))
    finally:
        conn.close()


def on(env) -> bool:
    i = env.item
    return i.queue_button.isEnabled() and i.trade_button.isEnabled()


def off(env) -> bool:
    i = env.item
    return not i.queue_button.isEnabled() and not i.trade_button.isEnabled()


def try_all(env):
    """Every economic action, also called directly (a disabled button is
    not enough: a shortcut or a menu kept open could still fire)."""
    env.item.queue_button.click()
    env.item._queue()
    for kind in ("shopping", "paper", "buy"):
        env.item._trade(kind)


def nothing_written(env, rev):
    assert queued(env) == [] and shopping(env) == [] and buys(env) == []
    assert lists_rev(env) == rev
    assert not (env.folder / "Data.lua").exists()
    assert env.opened == []


# -- market change --------------------------------------------------------------------
def queue_button(env):
    """The "Add to sell queue" button, found the way main has it too."""
    from PySide6.QtWidgets import QPushButton
    return next(b for b in env.item.findChildren(QPushButton) if b.text() == "Add to sell queue")


def test_repro_main_queued_the_old_sheet_for_the_new_market(env):
    """Through the widgets of main only: A's sheet shown, the switch to B
    held, "Add to sell queue" clicked. main wrote ('eu', 'pve_horde', 4306)
    while the sheet still showed PvE Alliance's data."""
    env.gate.hold(B)
    env.shared.set_context(B)
    queue_button(env).click()
    assert queued(env) == []
    env.gate.release(B)
    loaded(env)
    queue_button(env).click()
    assert queued(env) == [("eu", B, SILK, "")]


def test_repro_sell_queue_during_a_market_switch_writes_nothing(env):
    """The bug (F6): A's sheet still shown while B reloads; main queued the
    item for B ('eu', 'pve_horde', 4306)."""
    rev = lists_rev(env)
    assert on(env)
    env.gate.hold(B)
    env.shared.set_context(B)        # the sheet reloads for B (held)
    assert not env.item.loading.isHidden()
    env.item._queue()
    assert queued(env) == []
    try_all(env)
    nothing_written(env, rev)
    assert off(env)
    env.gate.release(B)
    loaded(env)
    assert on(env)
    env.item.queue_button.click()
    assert queued(env) == [("eu", B, SILK, "")]


@pytest.mark.parametrize("kind", ["shopping", "paper", "buy"])
def test_buy_track_actions_during_a_market_switch_write_nothing(env, kind):
    rev = lists_rev(env)
    env.gate.hold(B)
    env.shared.set_context(B)
    env.item._trade(kind)
    nothing_written(env, rev)
    env.gate.release(B)
    loaded(env)
    env.item._trade(kind)
    assert len(env.opened) == 1
    rows = shopping(env) if kind == "shopping" else buys(env)
    assert [r[:3] for r in rows] == [("eu", B, SILK)]


# -- item and modifier change ---------------------------------------------------------
def test_another_item_loading_keeps_the_actions_off(env):
    rev = lists_rev(env)
    env.gate.hold(A)
    env.item.show_item(LINEN)        # Linen's data is read; Silk's still shown
    assert off(env)
    try_all(env)
    nothing_written(env, rev)
    env.gate.release(A)
    loaded(env)
    assert on(env)
    env.item.queue_button.click()
    assert queued(env) == [("eu", A, LINEN, "")]


# -- region change --------------------------------------------------------------------
def test_region_change_without_reload_refuses_and_reloads(env):
    rev = lists_rev(env)
    env.gate.hold(A)
    env.shared.data.region = "us"    # reload_settings / import_settings: no reload
    assert on(env)                   # no signal for the region: still on
    env.item.queue_button.click()
    nothing_written(env, rev)
    assert not env.item.loading.isHidden()   # the reload of the new region started
    assert off(env)
    assert any("loading" in s for s in env.status)
    env.gate.release(A)
    loaded(env)
    assert on(env)
    env.item.queue_button.click()
    assert queued(env) == [("us", A, SILK, "")]


# -- fast A -> B -> A, slow and failed reloads ----------------------------------------
def test_fast_a_b_a_turns_the_actions_on_for_a_only(env):
    env.gate.hold(B)
    env.shared.set_context(B)
    env.shared.set_context(A)        # back before B showed
    loaded(env)                      # A shows; B's older result is dropped
    assert on(env)
    env.gate.release(B)
    wait(lambda: False, 0.3, fail=False)
    assert on(env)
    env.item.queue_button.click()
    assert queued(env) == [("eu", A, SILK, "")]


def test_slow_reload_keeps_the_actions_off_until_it_shows(env):
    rev = lists_rev(env)
    env.gate.hold(B)
    env.shared.set_context(B)
    for _ in range(20):
        wait(lambda: False, 0.01, fail=False)
        assert off(env)
        env.item.queue_button.click()
    nothing_written(env, rev)
    env.gate.release(B)
    loaded(env)
    assert on(env)


def test_failed_reload_keeps_the_actions_off(env):
    rev = lists_rev(env)
    env.gate.failing.add(B)
    env.shared.set_context(B)
    loaded(env)                      # failed: A's data is still shown
    assert off(env)
    try_all(env)
    nothing_written(env, rev)
    env.gate.failing.discard(B)
    env.item.refresh()
    loaded(env)
    assert on(env)


def test_a_switch_while_another_page_is_shown(env):
    rev = lists_rev(env)
    env.window.go("home")
    env.gate.hold(B)
    env.shared.set_context(B)        # the sheet is hidden: nothing reloads it yet
    assert off(env)
    try_all(env)
    nothing_written(env, rev)
    env.gate.release(B)
    env.window.go("item")
    loaded(env)
    assert on(env)


# -- double click, saved fields, Data.lua, rejected actions ---------------------------
def test_double_click_queues_once_and_saves_the_fields(env):
    env.item.queue_button.click()
    env.item.queue_button.click()
    assert query(env, "SELECT region, market, item_id, suffix, units, price FROM"
                      " my_sell_queue") == [("eu", A, SILK, "", None, None)]


def test_data_lua_in_the_success_path(env):
    settings = env.window.pages["settings"]
    settings.fields["wow_addons_path"].setText(str(env.folder.parent))
    env.item.queue_button.click()
    ok, text, _kind = settings.export_now()
    assert ok, text
    lua = (env.folder / "Data.lua").read_text()
    assert "sellQueue" in lua
    section = lua.split("sellQueue = {", 1)[1].split("\n  },", 1)[0]
    assert f'market = "{A}"' in section and f"itemID = {SILK}" in section
    assert B not in section


def test_a_refused_action_makes_no_write_and_no_export(env):
    sent = []
    env.shared.sync.lists_saved = lambda *a, **k: sent.append(a)
    env.shared.store.on_lists_saved = env.shared.sync.lists_saved
    rev = lists_rev(env)
    env.gate.hold(B)
    env.shared.set_context(B)
    try_all(env)
    nothing_written(env, rev)
    assert sent == []


def test_follow_and_alert_stay_on_while_loading(env):
    """The watchlist is not per market (audit F10): Follow stays on."""
    env.gate.hold(B)
    env.shared.set_context(B)
    assert env.item.follow.isEnabled() and env.item.alert_button.isEnabled()
