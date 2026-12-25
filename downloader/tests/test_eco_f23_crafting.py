"""ECO-F2/F3: the craft list is written only for the region and market of the
recipes and craft list shown, and only while that context is still the
active region and market (audit docs/audit/eco-addpicks/AUDIT_STALE_CONTEXT.md,
F2 and F3: during the reload after a market switch, Add to craft list, Set,
Remove and Clear wrote the rows of the previous market to the new one).
Clear names the region and the market and asks first.

The page's loader is wrapped: it reads the real (fictitious) database, can be
held (slow reload) or made to fail, and gives each market its own Best batch
so a row written for the wrong market is visible. Fictitious data only."""

from __future__ import annotations

import os
import threading
import time
from types import SimpleNamespace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)

from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from auction_forever import crafting, dbfiles  # noqa: E402
from auction_forever.config import Config  # noqa: E402
from auction_forever.gui.core import Shared  # noqa: E402
from auction_forever.gui.main_window import MainWindow  # noqa: E402
from auction_forever.history import HistoryDB  # noqa: E402
from auction_forever.prefs import Prefs  # noqa: E402
from test_market import make_db  # noqa: E402
from qt_cleanup import delete_window  # noqa: E402

A, B = "pve_alliance", "pve_horde"
LINEN_BOLT, SOMETHING = 2963, 3001
# the Best batch of each recipe row, per region and market
BATCH = {("eu", A): 9, ("eu", B): 4, ("us", A): 6}


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


class Loader:
    """Wraps CraftingPage._load: hold(market) makes the next loads of it
    wait, fail(market) makes them raise; each row gets the Best batch of the
    region and market loaded."""

    def __init__(self, load):
        self.load = load
        self.gates: dict[str, threading.Event] = {}
        self.failing: set[str] = set()
        self.calls: list[tuple] = []

    def hold(self, market):
        self.gates[market] = threading.Event()

    def release(self, market):
        self.gates.pop(market).set()

    def __call__(self, params):
        market, region = params[0], params[1]
        self.calls.append((region, market))
        gate = self.gates.get(market)
        if gate is not None:
            gate.wait(10)
        if market in self.failing:
            raise RuntimeError("database is locked")
        result = self.load(params)
        for r in result[1]:
            r["batch_crafts"] = BATCH.get((region, market))
        return result


@pytest.fixture
def env(app, tmp_path):
    data = make_db(tmp_path)
    db = HistoryDB(data.db_path)
    crafting.import_game(db.conn, {
        "recipes": {LINEN_BOLT: {"profession": "Tailoring", "name": "Bolt of Linen Cloth",
                                 "item": 2996, "min": 1, "max": 1, "reagents": [[2589, 2]]},
                    SOMETHING: {"profession": "Cooking", "name": "Something", "item": 4000,
                                "reagents": [[2589, 1]]}},
        "known": {"Tester-Realm": {"Tailoring": {"recipes": {LINEN_BOLT: True}}}},
        "items": {2996: {"name": "Bolt of Linen Cloth", "quality": 1, "sellPrice": 40}}})
    db.close()
    addons = tmp_path / "_forever_" / "Interface" / "AddOns"
    addons.mkdir(parents=True)
    prefs = Prefs(tmp_path / "prefs.json")
    prefs["market"] = A
    shared = Shared(data.db_path, prefs)
    # the craft list of each market before the test: the same recipe, other counts
    shared.store.set_craft("eu", A, LINEN_BOLT, 2)
    shared.store.set_craft("eu", B, LINEN_BOLT, 4)
    cfg = Config(client_id="id", client_secret="secret", wow_addons_path=str(addons))
    shared.actions.update({"config": lambda: cfg, "save_config": lambda c: "",
                           "interval": lambda: 15, "progress": lambda: None})
    w = MainWindow(shared)
    page = w.pages["crafting"]
    loader = Loader(page._load)
    page._load = loader
    w.go("crafting")
    wait(lambda: page.loading.isHidden())
    env = SimpleNamespace(window=w, shared=shared, page=page, loader=loader,
                          db=data.db_path, folder=addons / "PriceBrokerForever_Data")
    yield env
    for gate in list(loader.gates.values()):
        gate.set()
    wait(lambda: page.loading.isHidden(), fail=False)
    delete_window(w)   # now, not at the end of the run (qt_cleanup)


@pytest.fixture
def answers(monkeypatch):
    """QMessageBox.question answers Yes (or what `answers.reply` says); the
    texts asked are kept."""
    asked = SimpleNamespace(texts=[], reply=QMessageBox.Yes, during=None)

    def question(_parent, title, text, *_a, **_k):
        asked.texts.append((title, text))
        if asked.during is not None:
            asked.during()
        return asked.reply
    monkeypatch.setattr(QMessageBox, "question", question)
    return asked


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


def crafts(env) -> list[tuple]:
    """Every craft-list entry saved, every region and market."""
    conn = dbfiles.connect_ro(env.db)
    try:
        return sorted(tuple(r) for r in conn.execute(
            "SELECT region, market, recipe_id, crafts FROM craft_queue").fetchall())
    finally:
        conn.close()


def lists_rev(env) -> int:
    from auction_forever import listsync
    conn = dbfiles.connect_ro(env.db)
    try:
        return int(listsync.state(conn).get("lists_rev", 0))
    finally:
        conn.close()


BEFORE = [("eu", A, LINEN_BOLT, 2), ("eu", B, LINEN_BOLT, 4)]


def select_recipe(env, recipe_id=LINEN_BOLT):
    page = env.page
    rows = page.table.rows()
    page.table.view.selectRow(next(i for i, r in enumerate(rows)
                                   if r["recipe_id"] == recipe_id))
    assert [r["recipe_id"] for r in page.table.selected()] == [recipe_id]


def select_plan(env, recipe_id=LINEN_BOLT):
    page = env.page
    rows = page.plan.rows()
    page.plan.view.selectRow(next(i for i, r in enumerate(rows)
                                  if r["recipe_id"] == recipe_id))
    assert page.plan.current()["recipe_id"] == recipe_id


def btn(page, key):
    """A button of the craft list (by its text on main, which has no
    plan_buttons: the regression tests run there too)."""
    buttons = getattr(page, "plan_buttons", None)
    if buttons is not None:
        return buttons[key]
    from PySide6.QtWidgets import QPushButton
    text = {"set": "Set", "remove": "Remove", "clear": "Clear"}[key]
    return next(b for b in page.findChildren(QPushButton) if b.text() == text)


def plan_of(env) -> list[tuple]:
    return sorted((r["recipe_id"], r["crafts"]) for r in env.page.plan.rows())


def every_action(env, answers, expected=BEFORE):
    """Add to craft list (button and row menu), Set, Remove and Clear, also
    called directly; the craft list must stay `expected` after each one."""
    page = env.page
    page.how_many.setCurrentIndex(page.how_many.findData("batch"))
    row = page.table.current()
    page.plan_crafts.setValue(7)
    for action in (page.add_button.click, page._add_to_list,
                   lambda: row is not None and page._menu(row)[0][1](row),
                   btn(page, "set").click, page._set_plan_crafts,
                   btn(page, "remove").click, page._remove,
                   btn(page, "clear").click, page._clear):
        action()
        assert crafts(env) == expected


def buttons_off(env) -> bool:
    page = env.page
    return not any(b.isEnabled() for b in (page.add_button, btn(page, "set"),
                                           btn(page, "remove"),
                                           btn(page, "clear")))


# -- a market switch -------------------------------------------------------------
def test_every_action_during_a_market_switch_writes_nothing(env, answers):
    page = env.page
    assert plan_of(env) == [(LINEN_BOLT, 2)]
    select_recipe(env)
    select_plan(env)
    assert page.add_button.isEnabled()
    rev = lists_rev(env)
    env.loader.hold(B)
    env.shared.set_context(B)        # the reload of B is in flight
    assert not page.loading.isHidden()
    every_action(env, answers)       # main wrote A's rows to B here (F2, F3)
    assert crafts(env) == BEFORE
    assert buttons_off(env)
    assert lists_rev(env) == rev
    assert answers.texts == []       # Clear did not even ask
    assert "wait" in page.plan_info.text().lower()
    env.loader.release(B)
    loaded(env)
    assert plan_of(env) == [(LINEN_BOLT, 4)]
    assert btn(page, "remove").isEnabled()
    select_recipe(env)
    page.how_many.setCurrentIndex(page.how_many.findData("batch"))
    page.add_button.click()
    loaded(env)
    assert crafts(env) == [("eu", A, LINEN_BOLT, 2), ("eu", B, LINEN_BOLT, 4)]   # B's batch: 4
    select_recipe(env, SOMETHING)
    page.add_button.click()
    loaded(env)
    assert ("eu", B, SOMETHING, 4) in crafts(env)
    assert ("eu", A, SOMETHING, 4) not in crafts(env)


def test_remove_during_a_market_switch_keeps_both_lists(env):
    page = env.page
    select_plan(env)
    env.loader.hold(B)
    env.shared.set_context(B)
    page._remove()                  # main deleted B's 2963 x4 and kept A's x2 here
    page._set_plan_crafts()
    assert crafts(env) == BEFORE
    env.loader.release(B)
    loaded(env)
    select_plan(env)
    page._remove()
    loaded(env)
    assert crafts(env) == [("eu", A, LINEN_BOLT, 2)]


# -- Clear -------------------------------------------------------------------------
def test_clear_names_region_and_market_and_asks_first(env, answers):
    page = env.page
    answers.reply = QMessageBox.Cancel
    btn(page, "clear").click()
    assert crafts(env) == BEFORE
    title, text = answers.texts[-1]
    assert title == "Clear the craft list"
    assert "1 recipe(s)" in text and "PvE Alliance" in text and "(EU)" in text
    assert "not changed" in page.plan_info.text()
    answers.reply = QMessageBox.Yes
    btn(page, "clear").click()
    loaded(env)
    assert crafts(env) == [("eu", B, LINEN_BOLT, 4)]    # only the list shown
    assert plan_of(env) == []
    btn(page, "clear").click()                  # empty: nothing to ask
    assert len(answers.texts) == 2
    assert "already empty" in page.plan_info.text()


def test_clear_refused_when_the_context_changes_while_it_asks(env, answers):
    page = env.page
    env.loader.hold(B)
    answers.during = lambda: env.shared.set_context(B)
    btn(page, "clear").click()
    assert len(answers.texts) == 1
    assert crafts(env) == BEFORE
    env.loader.release(B)
    loaded(env)


# -- a region change -----------------------------------------------------------------
def test_region_change_refuses_and_reloads_for_the_new_region(env, answers):
    page = env.page
    select_recipe(env)
    select_plan(env)
    env.shared.data.region = "us"    # what app.apply_config does on a Settings change
    every_action(env, answers)       # main wrote to ('us', A) here
    assert crafts(env) == BEFORE
    assert answers.texts == []
    assert ("us", A) in env.loader.calls       # the refusal started the reload
    loaded(env)
    assert plan_of(env) == []                  # the craft list of us
    select_recipe(env)
    page.how_many.setCurrentIndex(page.how_many.findData("batch"))
    page.add_button.click()
    loaded(env)
    assert crafts(env) == sorted(BEFORE + [("us", A, LINEN_BOLT, 6)])


# -- fast switches, slow and failed reloads ----------------------------------------
def test_fast_a_b_a_writes_the_rows_of_a_to_a(env):
    page = env.page
    env.loader.hold(B)
    env.shared.set_context(B)
    env.shared.set_context(A)        # back before B showed
    loaded(env)
    env.loader.release(B)
    wait(lambda: True)
    select_recipe(env, SOMETHING)
    page.how_many.setCurrentIndex(page.how_many.findData("batch"))
    page.add_button.click()
    loaded(env)
    assert crafts(env) == sorted(BEFORE + [("eu", A, SOMETHING, 9)])


def test_slow_reload_keeps_the_actions_off_until_it_shows(env):
    page = env.page
    select_recipe(env)
    env.loader.hold(B)
    env.shared.set_context(B)
    for _ in range(20):
        QApplication.processEvents()
        time.sleep(0.01)
    assert buttons_off(env)
    env.loader.release(B)
    loaded(env)
    assert all(btn(page, k).isEnabled() for k in ("set", "remove", "clear"))


def test_failed_reload_keeps_the_old_rows_refused(env, answers):
    page = env.page
    select_recipe(env)
    select_plan(env)
    env.loader.failing.add(B)
    env.shared.set_context(B)
    loaded(env)
    assert plan_of(env) == [(LINEN_BOLT, 2)]   # still A's rows on screen
    every_action(env, answers)
    assert crafts(env) == BEFORE
    assert buttons_off(env)
    env.loader.failing.clear()
    page.refresh()
    loaded(env)
    assert plan_of(env) == [(LINEN_BOLT, 4)]
    assert btn(page, "remove").isEnabled()


def test_a_reload_of_the_same_context_keeps_the_actions(env):
    page = env.page
    select_plan(env)
    env.loader.hold(A)
    page.refresh()                   # the reload after a change, same market
    assert btn(page, "set").isEnabled()
    page.plan_crafts.setValue(5)
    btn(page, "set").click()
    assert crafts(env) == [("eu", A, LINEN_BOLT, 5), ("eu", B, LINEN_BOLT, 4)]
    env.loader.release(A)
    loaded(env)


# -- double clicks, the values saved, Data.lua, a refusal ------------------------------
def test_double_click_writes_one_entry_per_recipe(env):
    page = env.page
    select_recipe(env, SOMETHING)
    page.crafts.setValue(3)
    page.add_button.click()
    page.add_button.click()
    loaded(env)
    assert crafts(env) == sorted(BEFORE + [("eu", A, SOMETHING, 3)])
    select_plan(env, SOMETHING)
    btn(page, "remove").click()
    btn(page, "remove").click()
    loaded(env)
    assert crafts(env) == BEFORE


def test_saved_values_and_data_lua(env):
    page = env.page
    select_recipe(env)
    page.table.view.selectAll()
    page.crafts.setValue(3)
    page.add_button.click()
    loaded(env)
    assert crafts(env) == [("eu", A, LINEN_BOLT, 3), ("eu", A, SOMETHING, 3),
                           ("eu", B, LINEN_BOLT, 4)]
    settings = env.window.pages["settings"]
    settings.fields["wow_addons_path"].setText(str(env.folder.parent))
    ok, text, _kind = settings.export_now()
    assert ok, text
    lua = (env.folder / "Data.lua").read_text()
    block = lua.split("craftList = {", 1)[1].split("\n  },", 1)[0]
    lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
    assert sorted(lines) == sorted([
        f'{{ market = "{A}", recipeID = {LINEN_BOLT}, crafts = 3, itemID = 2996,'
        ' name = "Bolt of Linen Cloth", profession = "Tailoring" },',
        f'{{ market = "{A}", recipeID = {SOMETHING}, crafts = 3, itemID = 4000,'
        ' name = "Something", profession = "Cooking" },',
        f'{{ market = "{B}", recipeID = {LINEN_BOLT}, crafts = 4, itemID = 2996,'
        ' name = "Bolt of Linen Cloth", profession = "Tailoring" },'])


def test_a_refused_action_makes_no_write_and_no_export(env, answers):
    sent = []
    env.shared.sync.lists_saved = lambda *a, **k: sent.append(a)
    env.shared.store.on_lists_saved = env.shared.sync.lists_saved
    select_recipe(env)
    select_plan(env)
    rev = lists_rev(env)
    env.loader.hold(B)
    env.shared.set_context(B)
    every_action(env, answers)
    assert crafts(env) == BEFORE
    assert lists_rev(env) == rev
    assert sent == []
    assert not (env.folder / "Data.lua").exists()


def test_value_equal_copies_of_the_rows_are_refused(env):
    page = env.page
    select_plan(env)
    copy = dict(page.plan.current())
    page.plan.current = lambda: copy          # a row that is not one of those shown
    page._remove()
    assert crafts(env) == BEFORE
    assert "craft list shown" in page.plan_info.text()


def test_market_switch_while_another_page_is_shown(env, answers):
    select_recipe(env)
    select_plan(env)
    env.window.go("home")
    env.shared.set_context(B)        # the crafting page is only marked to reload
    every_action(env, answers)
    assert crafts(env) == BEFORE
    assert buttons_off(env)
