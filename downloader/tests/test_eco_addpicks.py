"""ECO PR: "Add selected / Add all to the buy list" of the Flips budget picker
write only rows of the market and region actually shown, and only while that
context is still the active market and region (pre-existing bug found by
review n04_review_3, P3-1: during the reload after a market switch the picks
of the previous market were written to the buy list of the new one).

The page's loader is replaced by a fake that returns fixed flips per market
and can be held (slow reload), made to fail or released out of order, so the
races are deterministic. Fictitious data only (temp dirs)."""

from __future__ import annotations

import os
import threading
import time
from types import SimpleNamespace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)

from PySide6.QtWidgets import QApplication  # noqa: E402

from auction_forever import dbfiles  # noqa: E402
from auction_forever.config import Config  # noqa: E402
from auction_forever.gui.core import Shared  # noqa: E402
from auction_forever.gui.main_window import MainWindow  # noqa: E402
from auction_forever.prefs import Prefs  # noqa: E402
from test_market import make_db  # noqa: E402

G = 10000
A, B = "pve_alliance", "pve_horde"

# Flips per market: the same item ids, other prices and units, so a row
# written for the wrong market is visible in every saved column.
FLIPS = {
    A: [{"item_id": 2589, "suffix": "", "name": "Linen Cloth", "flip_ok": 1, "flip_units": 10,
         "flip_cost": 50 * G, "flip_max_buy": 5 * G, "flip_resell": 8 * G,
         "flip_profit": 20 * G, "flip_prob": 0.9, "flip_exit_h": 3.0, "grade": "A"},
        {"item_id": 4306, "suffix": "", "name": "Silk Cloth", "flip_ok": 1, "flip_units": 4,
         "flip_cost": 80 * G, "flip_max_buy": 20 * G, "flip_resell": 30 * G,
         "flip_profit": 25 * G, "flip_prob": 0.8, "flip_exit_h": 12.0, "grade": "A"}],
    B: [{"item_id": 2589, "suffix": "", "name": "Linen Cloth", "flip_ok": 1, "flip_units": 3,
         "flip_cost": 21 * G, "flip_max_buy": 7 * G, "flip_resell": 11 * G,
         "flip_profit": 9 * G, "flip_prob": 0.85, "flip_exit_h": 4.0, "grade": "A"}],
}
# region "us" has other prices again
FLIPS_US = {A: [{**FLIPS[A][0], "flip_units": 6, "flip_max_buy": 6 * G, "flip_cost": 36 * G,
                 "flip_resell": 9 * G}]}


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


class Loader:
    """The fake OpportunitiesPage._load: rows of the market and region it is
    asked for; hold(market) makes the next loads of it wait, fail(market)
    makes them raise."""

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
        source = FLIPS_US if region == "us" else FLIPS
        flips = [dict(r) for r in source.get(market, [])]
        return flips, [], [], SimpleNamespace(flips=[], summary={})


@pytest.fixture
def env(app, tmp_path):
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
    opp = w.pages["opportunities"]
    loader = Loader(shared.data)
    opp._load = loader
    w.go("opportunities")
    wait(lambda: opp.loading.isHidden())
    opp.budget.setValue(200)   # every flip of A fits: 2 picks
    env = SimpleNamespace(window=w, shared=shared, opp=opp, loader=loader,
                          db=data.db_path, folder=addons / "PriceBrokerForever_Data")
    yield env
    for gate in list(loader.gates.values()):
        gate.set()
    wait(lambda: opp.loading.isHidden(), fail=False)
    w.close()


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
    wait(lambda: env.opp.loading.isHidden())


def bought(env) -> list[tuple]:
    """Every buy-list entry saved, every region and market."""
    conn = dbfiles.connect_ro(env.db)
    try:
        return sorted(tuple(r) for r in conn.execute(
            "SELECT region, market, item_id, suffix, max_price, units, resell, note"
            " FROM my_shopping").fetchall())
    finally:
        conn.close()


def lists_rev(env) -> int:
    from auction_forever import listsync
    conn = dbfiles.connect_ro(env.db)
    try:
        return int(listsync.state(conn).get("lists_rev", 0))
    finally:
        conn.close()


def picks_of(env) -> list[tuple]:
    return [(r["item_id"], r["pick_units"], r["flip_max_buy"]) for r in env.opp.picks.rows()]


def select_all(env):
    env.opp.picks.view.selectAll()
    assert env.opp.picked_rows()


def entry(region, market, flip, units=None):
    return (region, market, flip["item_id"], "", flip["flip_max_buy"],
            units if units is not None else flip["flip_units"], flip["flip_resell"],
            "budget picker")


def refused(env, before_rev):
    """No buy-list write, no list revision, no Data.lua."""
    assert bought(env) == []
    assert lists_rev(env) == before_rev
    assert not (env.folder / "Data.lua").exists()


# -- the market switch ---------------------------------------------------------
@pytest.mark.parametrize("button", ["add_selected", "add_all"])
def test_add_during_a_market_switch_writes_nothing(env, button):
    opp = env.opp
    assert [p[0] for p in picks_of(env)] == [4306, 2589]
    select_all(env)
    rev = lists_rev(env)
    env.loader.hold(B)
    env.shared.set_context(B)        # the reload of B is in flight
    assert not opp.loading.isHidden()
    getattr(opp, button).click()     # main wrote A's picks for B here (n04_review_3 P3-1)
    assert bought(env) == []
    opp._add_picks(list(opp.picks.rows()))   # even called directly: refused
    refused(env, rev)
    assert not opp.add_selected.isEnabled() and not opp.add_all.isEnabled()
    assert opp.picked_rows() == []   # the earlier selection is gone
    assert "wait" in opp.pick_done.text().lower()
    env.loader.release(B)
    loaded(env)
    assert picks_of(env) == [(2589, 3, 7 * G)]
    assert opp.add_all.isEnabled()
    if button == "add_selected":
        select_all(env)
    getattr(opp, button).click()
    assert bought(env) == [entry("eu", B, FLIPS[B][0])]


def test_region_change_refuses_until_the_rows_of_the_new_region_show(env):
    opp = env.opp
    select_all(env)
    env.shared.data.region = "us"    # Settings saved with another region (app.py)
    opp.add_selected.click()
    opp.add_all.click()
    assert bought(env) == []
    assert not opp.add_all.isEnabled() and opp.picked_rows() == []
    env.loader.hold(A)
    opp.refresh()
    opp.add_all.click()
    assert bought(env) == []
    env.loader.release(A)
    loaded(env)
    opp.add_all.click()
    assert bought(env) == [entry("us", A, FLIPS_US[A][0])]


def test_budget_and_horizon_changes_redo_the_picks_and_drop_the_selection(env):
    opp = env.opp
    select_all(env)
    opp.budget.setValue(60)          # only Linen (50 g) fits now
    assert picks_of(env) == [(2589, 10, 5 * G)]
    assert opp.picked_rows() == []
    opp.add_selected.click()
    assert bought(env) == [] and "Select" in opp.pick_done.text()
    opp.horizon.setCurrentIndex(opp.horizon.findData(2))
    opp._budget_changed()            # no flip sells within 2 hours
    assert picks_of(env) == [] and not opp.add_all.isEnabled()
    opp.add_all.click()
    assert bought(env) == []
    opp.horizon.setCurrentIndex(opp.horizon.findData(8))
    opp._budget_changed()
    opp.add_all.click()
    assert bought(env) == [entry("eu", A, FLIPS[A][0])]


def test_fast_a_b_a_writes_the_rows_of_a_to_a(env):
    opp = env.opp
    select_all(env)
    env.loader.hold(B)
    env.shared.set_context(B)
    env.shared.set_context(A)        # back before B showed
    assert opp.picked_rows() == []   # the selection made before the switch is gone
    loaded(env)                      # A's reload shows; B's result is dropped later
    env.loader.release(B)
    wait(lambda: False, 0.3, fail=False)
    assert [p[0] for p in picks_of(env)] == [4306, 2589]
    opp.add_all.click()
    assert bought(env) == sorted([entry("eu", A, FLIPS[A][0]),
                                  entry("eu", A, FLIPS[A][1])])


def test_slow_reload_keeps_the_actions_off_until_it_shows(env):
    opp = env.opp
    env.loader.hold(B)
    env.shared.set_context(B)
    for _ in range(20):              # 0.2 s: still loading
        wait(lambda: False, 0.01, fail=False)
        assert not opp.add_all.isEnabled()
        opp.add_all.click()
    assert bought(env) == []
    env.loader.release(B)
    loaded(env)
    assert opp.add_all.isEnabled()


def test_failed_reload_keeps_the_old_rows_refused(env):
    opp = env.opp
    rev = lists_rev(env)
    env.loader.failing.add(B)
    env.shared.set_context(B)
    loaded(env)                      # the load failed: A's picks are still shown
    assert [p[0] for p in picks_of(env)] == [4306, 2589]
    assert not opp.add_all.isEnabled() and not opp.add_selected.isEnabled()
    opp.add_all.click()
    opp._add_picks(list(opp.picks.rows()))
    refused(env, rev)
    env.loader.failing.discard(B)
    opp.refresh()
    loaded(env)
    opp.add_all.click()
    assert bought(env) == [entry("eu", B, FLIPS[B][0])]


def test_results_out_of_order_never_write_the_older_market(env):
    """Load 1 (B) is asked first and answers last; load 3 (B again, after a
    trip to A) answers first. Nothing is written while a load of another
    market is in flight; the old answer never replaces the newer one."""
    opp = env.opp
    env.loader.hold(B)
    first = env.loader.gates[B]
    env.shared.set_context(B)        # load 1 (B), held
    env.shared.set_context(A)        # load 2 (A)
    loaded(env)
    env.loader.hold(B)
    third = env.loader.gates[B]
    env.shared.set_context(B)        # load 3 (B), held
    assert not opp.add_all.isEnabled()
    opp.add_all.click()
    assert bought(env) == []
    third.set()                      # the newer load answers first
    loaded(env)
    first.set()                      # the older one answers last: dropped
    wait(lambda: False, 0.3, fail=False)
    assert picks_of(env) == [(2589, 3, 7 * G)]
    opp.add_all.click()
    assert bought(env) == [entry("eu", B, FLIPS[B][0])]


def test_a_stale_result_arriving_after_a_newer_one_is_dropped(env):
    """A result older than the one shown never replaces it (the page's load
    token), so the context shown stays the newer one."""
    opp = env.opp
    env.loader.hold(B)
    env.shared.set_context(B)        # old load of B, held
    env.shared.set_context(A)
    loaded(env)                      # A shown
    env.loader.release(B)            # B's old result arrives now: dropped
    wait(lambda: False, 0.3, fail=False)
    assert [p[0] for p in picks_of(env)] == [4306, 2589]
    assert env.shared.ctx.market == A
    opp.add_all.click()
    assert {r[1] for r in bought(env)} == {A}


def test_double_click_writes_one_entry_per_pick_with_its_units(env):
    opp = env.opp
    opp.add_all.click()
    opp.add_all.click()
    assert bought(env) == sorted([entry("eu", A, FLIPS[A][0]), entry("eu", A, FLIPS[A][1])])
    select_all(env)
    opp.add_selected.click()
    opp.add_selected.click()
    assert len(bought(env)) == 2


def test_saved_units_prices_market_region_and_data_lua(env):
    opp = env.opp
    opp.budget.setValue(100)         # Silk whole (80 g), Linen part: 4 units of 10
    assert picks_of(env) == [(4306, 4, 20 * G), (2589, 4, 5 * G)]
    opp.add_all.click()
    assert bought(env) == sorted([entry("eu", A, FLIPS[A][1]),
                                  entry("eu", A, FLIPS[A][0], units=4)])
    settings = env.window.pages["settings"]
    settings.fields["wow_addons_path"].setText(str(env.folder.parent))
    ok, text, _kind = settings.export_now()
    assert ok, text
    lua = (env.folder / "Data.lua").read_text()
    shopping = lua.split("shopping = {", 1)[1].split("\n  },", 1)[0]
    lines = [ln.strip() for ln in shopping.splitlines() if ln.strip()]
    assert len(lines) == 2
    assert any(f'market = "{A}", itemID = 4306' in ln and f"maxPrice = {20 * G}" in ln
               and "units = 4," in ln and f"resell = {30 * G}" in ln for ln in lines)
    assert any(f'market = "{A}", itemID = 2589' in ln and f"maxPrice = {5 * G}" in ln
               and "units = 4," in ln and f"resell = {8 * G}" in ln for ln in lines)
    assert B not in shopping


def test_a_refused_action_makes_no_write_and_no_export(env):
    opp = env.opp
    sent = []
    env.shared.sync.lists_saved = lambda *a, **k: sent.append(a)
    env.shared.store.on_lists_saved = env.shared.sync.lists_saved
    rev = lists_rev(env)
    env.loader.hold(B)
    env.shared.set_context(B)
    opp.add_all.click()
    opp.add_selected.click()
    opp._add_picks(list(opp.picks.rows()))
    refused(env, rev)
    assert sent == []

