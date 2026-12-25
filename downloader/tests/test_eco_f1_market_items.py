"""ECO-F1: the row actions of Market items that write ("Add to the buy
list...", "Record a purchase...") write only rows of the market and region
actually shown, and only while that context is still the active one (audit
F1 of docs/audit/eco-addpicks/AUDIT_STALE_CONTEXT.md: a pve_alliance row,
right-clicked during the reload of pve_horde, was written to pve_horde).

The same guarantees as the budget picker of Buy, Flips (PR #180,
tests/test_eco_addpicks.py, whose fixture pattern is reused): the page's
loader is a fake that returns fixed rows per market and region and can be
held (slow reload), made to fail or released out of order. Fictitious data
only (temp dirs)."""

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

G = 10000
A, B = "pve_alliance", "pve_horde"


def item(item_id, name, min_price, quantity):
    return {"item_id": item_id, "suffix": "", "full_name": name, "base_name": name,
            "wowhead_name": "", "auctions": 1, "quantity": quantity, "min_price": min_price,
            "total_value": min_price * quantity}


# Rows per (region, market): the same item ids with other prices, so a row
# written for the wrong context is visible in every saved column.
ROWS = {("eu", A): [item(4306, "Silk Cloth", 20 * G, 4), item(2589, "Linen Cloth", 5 * G, 10)],
        ("eu", B): [item(2589, "Linen Cloth", 7 * G, 3)],
        ("us", A): [item(2589, "Linen Cloth", 6 * G, 6)]}


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


class Loader:
    """The fake MarketPage._load: rows of the market and region asked for;
    hold(market) makes the next loads of it wait, failing makes them raise."""

    def __init__(self, data):
        self.data = data
        self.gates: dict[str, threading.Event] = {}
        self.failing: set[str] = set()
        self.calls: list[tuple] = []

    def hold(self, market):
        self.gates[market] = threading.Event()

    def release(self, market):
        self.gates.pop(market).set()

    def __call__(self, params):
        market = params[0].market
        region = self.data.region
        self.calls.append((region, market))
        gate = self.gates.get(market)
        if gate is not None:
            gate.wait(10)
        if market in self.failing:
            raise RuntimeError("database is locked")
        rows = [dict(r) for r in ROWS.get((region, market), [])]
        return rows, len(rows)


@pytest.fixture
def env(app, tmp_path, monkeypatch):
    from auction_forever.gui import page_portfolio
    data = make_db(tmp_path)
    addons = tmp_path / "_forever_" / "Interface" / "AddOns"
    addons.mkdir(parents=True)
    prefs = Prefs(tmp_path / "prefs.json")
    prefs["market"] = A
    shared = Shared(data.db_path, prefs)
    cfg = Config(client_id="id", client_secret="secret", wow_addons_path=str(addons))
    shared.actions.update({"config": lambda: cfg, "save_config": lambda c: "",
                           "interval": lambda: 15, "progress": lambda: None})
    w = MainWindow(shared)
    page = w.pages["market"]
    loader = Loader(shared.data)
    page._load = loader
    opened: list = []

    def accept(dialog):              # the trade dialog, accepted as prefilled
        opened.append(dialog)
        return QDialog.Accepted
    monkeypatch.setattr(page_portfolio.TradeDialog, "exec", accept)
    w.go("market")
    wait(lambda: page.loading.isHidden())
    env = SimpleNamespace(window=w, shared=shared, page=page, loader=loader, opened=opened,
                          db=data.db_path, folder=addons / "PriceBrokerForever_Data")
    yield env
    for gate in list(loader.gates.values()):
        gate.set()
    wait(lambda: page.loading.isHidden(), fail=False)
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
    wait(lambda: env.page.loading.isHidden())


def query(env, sql) -> list[tuple]:
    conn = dbfiles.connect_ro(env.db)
    try:
        return sorted(tuple(r) for r in conn.execute(sql).fetchall())
    finally:
        conn.close()


def shopping(env) -> list[tuple]:
    return query(env, "SELECT region, market, item_id, suffix, max_price, units FROM my_shopping")


def purchases(env) -> list[tuple]:
    return query(env, "SELECT region, market, item_id, quantity, unit_price, paper FROM my_buys")


def lists_rev(env) -> int:
    from auction_forever import listsync
    conn = dbfiles.connect_ro(env.db)
    try:
        return int(listsync.state(conn).get("lists_rev", 0))
    finally:
        conn.close()


MENU = {"shopping": "Add to the buy list...", "buy": "Record a purchase..."}


def act(env, item_id, kind):
    """Right-click the row of item_id in Market items and choose the action."""
    row = next(r for r in env.page.table.rows() if r["item_id"] == item_id)
    dict(env.page._menu(row))[MENU[kind]](row)


def written(env, kind):
    return shopping(env) if kind == "shopping" else purchases(env)


def refused(env, rev):
    """No write, no list revision, no Data.lua, no dialog."""
    assert shopping(env) == [] and purchases(env) == []
    assert lists_rev(env) == rev
    assert not (env.folder / "Data.lua").exists()
    assert env.opened == []


def expect(kind, region, market, item_id, price):
    """The entry written from a Market items row: its lowest price, and 1
    unit (trade() prefills 1 when the row has no flip units)."""
    if kind == "shopping":
        return [(region, market, item_id, "", price, 1)]
    return [(region, market, item_id, 1, price, 0)]


KINDS = ["shopping", "buy"]


# -- market change --------------------------------------------------------------------
@pytest.mark.parametrize("kind", KINDS)
def test_repro_row_action_during_a_market_switch_writes_nothing(env, kind):
    """The bug (F1): a row of A, right-clicked while B reloads, was written
    to B with A's price (#180 audit: ('eu', 'pve_horde', 4306, '', 200000, 4...))."""
    rev = lists_rev(env)
    env.loader.hold(B)
    env.shared.set_context(B)        # the reload of B is in flight
    act(env, 4306, kind)
    refused(env, rev)
    assert "wait" in env.page.count.text().lower()
    env.loader.release(B)
    loaded(env)
    act(env, 2589, kind)
    assert written(env, kind) == expect(kind, "eu", B, 2589, 7 * G)


@pytest.mark.parametrize("kind", KINDS)
def test_market_switch_while_another_page_is_shown(env, kind):
    rev = lists_rev(env)
    row = next(r for r in env.page.table.rows() if r["item_id"] == 4306)
    env.window.go("home")
    env.loader.hold(B)
    env.shared.set_context(B)
    dict(env.page._menu(row))[MENU[kind]](row)
    refused(env, rev)
    env.loader.release(B)
    env.window.go("market")
    loaded(env)
    act(env, 2589, kind)
    assert [r[:3] for r in written(env, kind)] == [("eu", B, 2589)]


# -- region change --------------------------------------------------------------------
@pytest.mark.parametrize("kind", KINDS)
def test_region_change_without_reload_refuses_and_reloads(env, kind):
    rev = lists_rev(env)
    env.loader.hold(A)
    env.shared.data.region = "us"    # reload_settings / import_settings: no reload
    calls = len(env.loader.calls)
    act(env, 4306, kind)
    refused(env, rev)
    assert env.loader.calls[calls:] == [("us", A)]   # one reload, of the new region
    assert "region changed" in env.page.count.text().lower()
    act(env, 2589, kind)             # still loading: refused, no second reload
    assert env.loader.calls[calls:] == [("us", A)]
    refused(env, rev)
    env.loader.release(A)
    loaded(env)
    act(env, 2589, kind)
    assert [r[:3] for r in written(env, kind)] == [("us", A, 2589)]
    if kind == "shopping":
        assert shopping(env) == [("us", A, 2589, "", 6 * G, 1)]


# -- fast A -> B -> A, slow, failed and out-of-order reloads --------------------------
@pytest.mark.parametrize("kind", KINDS)
def test_fast_a_b_a_writes_the_rows_of_a_to_a(env, kind):
    env.loader.hold(B)
    env.shared.set_context(B)
    env.shared.set_context(A)        # back before B showed
    loaded(env)                      # A's reload shows; B's result is dropped later
    env.loader.release(B)
    wait(lambda: False, 0.3, fail=False)
    assert [r["item_id"] for r in env.page.table.rows()] == [4306, 2589]
    act(env, 4306, kind)
    assert [r[:3] for r in written(env, kind)] == [("eu", A, 4306)]


def test_slow_reload_keeps_the_actions_refused_until_it_shows(env):
    rev = lists_rev(env)
    env.loader.hold(B)
    env.shared.set_context(B)
    for _ in range(20):              # 0.2 s: still loading
        wait(lambda: False, 0.01, fail=False)
        act(env, 4306, "shopping")
    refused(env, rev)
    env.loader.release(B)
    loaded(env)
    act(env, 2589, "shopping")
    assert shopping(env) == [("eu", B, 2589, "", 7 * G, 1)]


@pytest.mark.parametrize("kind", KINDS)
def test_failed_reload_keeps_the_old_rows_refused(env, kind):
    rev = lists_rev(env)
    env.loader.failing.add(B)
    env.shared.set_context(B)
    loaded(env)                      # the load failed: A's rows are still shown
    assert [r["item_id"] for r in env.page.table.rows()] == [4306, 2589]
    act(env, 4306, kind)
    refused(env, rev)
    env.loader.failing.discard(B)
    env.page.refresh()
    loaded(env)
    act(env, 2589, kind)
    assert [r[:3] for r in written(env, kind)] == [("eu", B, 2589)]


def test_results_out_of_order_never_write_the_older_market(env):
    env.loader.hold(B)
    first = env.loader.gates[B]
    env.shared.set_context(B)        # load 1 (B), held
    env.shared.set_context(A)        # load 2 (A)
    loaded(env)
    env.loader.hold(B)
    third = env.loader.gates[B]
    env.shared.set_context(B)        # load 3 (B), held
    act(env, 4306, "shopping")
    assert shopping(env) == []
    third.set()                      # the newer load answers first
    loaded(env)
    first.set()                      # the older one answers last: dropped
    wait(lambda: False, 0.3, fail=False)
    act(env, 2589, "shopping")
    assert shopping(env) == [("eu", B, 2589, "", 7 * G, 1)]


# -- double click, saved fields, Data.lua, rejected actions ---------------------------
def test_double_action_writes_one_buy_list_entry(env):
    act(env, 4306, "shopping")
    act(env, 4306, "shopping")
    assert shopping(env) == [("eu", A, 4306, "", 20 * G, 1)]


def test_value_equal_copies_of_rows_are_refused(env):
    rev = lists_rev(env)
    row = dict(env.page.table.rows()[0])          # a copy: not a row of the table
    env.page._trade(row, "shopping")
    refused(env, rev)
    assert "list shown" in env.page.count.text()


def test_saved_fields_and_data_lua_in_the_success_path(env):
    act(env, 4306, "shopping")
    act(env, 2589, "shopping")
    assert shopping(env) == [("eu", A, 2589, "", 5 * G, 1), ("eu", A, 4306, "", 20 * G, 1)]
    settings = env.window.pages["settings"]
    settings.fields["wow_addons_path"].setText(str(env.folder.parent))
    ok, text, _kind = settings.export_now()
    assert ok, text
    lua = (env.folder / "Data.lua").read_text()
    section = lua.split("shopping = {", 1)[1].split("\n  },", 1)[0]
    lines = [ln.strip() for ln in section.splitlines() if ln.strip()]
    assert len(lines) == 2
    assert any(f'market = "{A}", itemID = 4306' in ln and f"maxPrice = {20 * G}" in ln
               and "units = 1," in ln for ln in lines)
    assert any(f'market = "{A}", itemID = 2589' in ln and f"maxPrice = {5 * G}" in ln
               and "units = 1," in ln for ln in lines)
    assert B not in section


def test_a_refused_action_makes_no_write_and_no_export(env):
    sent = []
    env.shared.sync.lists_saved = lambda *a, **k: sent.append(a)
    env.shared.store.on_lists_saved = env.shared.sync.lists_saved
    rev = lists_rev(env)
    env.loader.hold(B)
    env.shared.set_context(B)
    for kind in KINDS:
        act(env, 4306, kind)
    refused(env, rev)
    assert sent == []


def test_follow_watchlist_and_navigation_stay_available_while_loading(env):
    """Follow (watchlist) is not per market (audit F10) and opening the item
    sheet writes nothing: they are not refused."""
    env.loader.hold(B)
    env.shared.set_context(B)
    row = next(r for r in env.page.table.rows() if r["item_id"] == 4306)
    dict(env.page._menu(row))["Follow (watchlist)"](row)
    assert query(env, "SELECT item_id FROM watchlist") == [(4306,)]
