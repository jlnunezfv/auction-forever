"""ECO-F4/F5/F9: actions on rows read for one region never write to another
(audit docs/audit/eco-addpicks/AUDIT_STALE_CONTEXT.md, F4, F5 and F9).

Every way the region changes (Settings saved, config.json reloaded, settings
imported) goes through Shared.set_region, which emits region_changed: every
page reads again. Until a page shows the rows of the new region, its actions
that write (Sell queue Remove / Clear, Add to sell queue on Today, My
auctions and In your bags, buy-list removals) refuse the rows shown, so the
rows of one region are never written to the other.

The pages' loaders are wrapped: they read the real (fictitious) database,
add fictitious holdings and auctions of the region read, and can be held
(slow reload) or made to fail for a region. Fictitious data only."""

from __future__ import annotations

import ast
import dataclasses
import os
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)

from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox  # noqa: E402

from auction_forever import dbfiles, myauctions  # noqa: E402
from auction_forever.config import Config  # noqa: E402
from auction_forever.gui import core  # noqa: E402
from auction_forever.gui.core import Shared  # noqa: E402
from auction_forever.gui.main_window import MainWindow  # noqa: E402
from auction_forever.prefs import Prefs  # noqa: E402
from test_market import make_db  # noqa: E402
from qt_cleanup import delete_window  # noqa: E402

G = 10000
A, B = "pve_alliance", "pve_horde"
LINEN, SILK = 2589, 4306
QUEUE_TEXT = "Add to sell queue (Price Broker)"
# what each region holds and has listed (fictitious): other items and units
WOOL = 2592
HELD = {"eu": [{"item_id": WOOL, "suffix": "", "name": "Wool Cloth", "units": 5,
                "sell_market": A, "value": 100 * G, "price": 20 * G}],
        "us": [{"item_id": SILK, "suffix": "", "name": "Silk Cloth", "units": 8,
                "sell_market": A, "value": 300 * G, "price": 40 * G}]}
LISTED = {"eu": [{"item_id": LINEN, "suffix": "", "name": "Linen Cloth", "quantity": 3,
                  "market_key": B, "advice": "Keep", "unit_price": 20 * G, "tone": "green",
                  "character": "Tester"}],
          "us": [{"item_id": SILK, "suffix": "", "name": "Silk Cloth", "quantity": 6,
                  "market_key": B, "advice": "Keep", "unit_price": 40 * G, "tone": "green",
                  "character": "Tester"}]}
# the lists before each test: the same keys in both regions, other units/prices
QUEUE_BEFORE = [("eu", A, LINEN, "", 5), ("us", A, LINEN, "", 7)]
SHOP_BEFORE = [("eu", A, SILK, "", 20 * G, 4), ("us", A, SILK, "", 30 * G, 2)]


def set_region(shared, region):
    """Shared.set_region; on main (the regression run) what app.apply_config
    did there: the region assigned, no signal."""
    if hasattr(shared, "set_region"):
        shared.set_region(region)
    else:
        shared.data.region = region


def button(page, text):
    from PySide6.QtWidgets import QPushButton
    return next(b for b in page.findChildren(QPushButton) if b.text().startswith(text))


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


class Gates:
    """hold(region) makes the next loads of that region wait, fail(region)
    makes them raise (every wrapped page loader). hold_before(page) holds
    the next load of a page before its loader reads anything (the region
    included), hold_after(page) once it has read everything, before its
    rows are shown (review 1, P1-1)."""

    def __init__(self):
        self.gates: dict[str, threading.Event] = {}
        self.failing: set[str] = set()
        self.calls: list[tuple] = []
        self.before: dict[str, threading.Event] = {}
        self.after: dict[str, threading.Event] = {}
        self.waiting: set[str] = set()   # "before:<page>" / "after:<page>" now held
        self.read: list[tuple] = []      # (page, region) the loader really read

    def hold(self, region):
        self.gates[region] = threading.Event()

    def release(self, region):
        self.gates.pop(region).set()

    def hold_before(self, page):
        self.before[page] = threading.Event()

    def hold_after(self, page):
        self.after[page] = threading.Event()

    def release_before(self, page):
        self.before.pop(page).set()

    def release_after(self, page):
        self.after.pop(page).set()

    def _wait(self, where, page, gates):
        gate = gates.get(page)
        if gate is not None:
            self.waiting.add(f"{where}:{page}")
            gate.wait(10)
            self.waiting.discard(f"{where}:{page}")

    def start(self, page):
        self._wait("before", page, self.before)

    def done(self, page):
        self._wait("after", page, self.after)

    def enter(self, page, region):
        self.calls.append((page, region))
        gate = self.gates.get(region)
        if gate is not None:
            gate.wait(10)
        if region in self.failing:
            raise RuntimeError("database is locked")


def wrap_loaders(shared, window, gates, monkeypatch):
    """The holdings and auctions are fictitious: each read gives those of the
    region of the data object it reads through (MarketData.region of that
    object, read when the read runs), as the real reads do. The page
    loaders are wrapped to hold or fail them."""
    from auction_forever.market import MarketData
    real_portfolio = MarketData.portfolio

    def portfolio(self, *a, **k):
        gates.read.append(("data.portfolio", self.region))
        result = real_portfolio(self, *a, **k)
        result.holdings = [dict(h) for h in HELD.get(self.region, [])]
        return result

    def my_auctions(self, progress=None):
        gates.read.append(("data.my_auctions", self.region))
        return myauctions.MyAuctions(listed=[dict(r) for r in LISTED.get(self.region, [])],
                                     summary={"listed": len(LISTED.get(self.region, []))})

    monkeypatch.setattr(MarketData, "portfolio", portfolio)
    monkeypatch.setattr(MarketData, "my_auctions", my_auctions)
    home, pf, mya = window.pages["home"], window.pages["portfolio"], window.pages["myauctions"]
    home_load, pf_load = home._load, pf._load
    mya_load = getattr(mya, "_load", None)   # none before review 1

    # before review 1 the loaders took no region (it was read in the thread):
    # the region active when they start, for the regression run
    def home_wrapped(params):
        gates.start("home")
        gates.enter("home", params[1] if isinstance(params, tuple) else shared.data.region)
        d = home_load(params)
        gates.done("home")
        return d

    def pf_wrapped(params):
        gates.start("portfolio")
        gates.enter("portfolio", params[3] if len(params) == 4 else shared.data.region)
        result = pf_load(params)
        gates.done("portfolio")
        return result

    def mya_wrapped(report, region):
        gates.start("myauctions")
        gates.enter("myauctions", region)
        result = mya_load(report, region)
        gates.done("myauctions")
        return result

    home._load = home_wrapped
    pf._load = pf_wrapped
    if mya_load is not None:
        mya._load = mya_wrapped


@pytest.fixture
def env(app, tmp_path, monkeypatch):
    data = make_db(tmp_path)
    addons = tmp_path / "_forever_" / "Interface" / "AddOns"
    addons.mkdir(parents=True)
    prefs = Prefs(tmp_path / "prefs.json")
    prefs["market"] = A
    shared = Shared(data.db_path, prefs)
    store = shared.store
    for region, market, item, suffix, units in QUEUE_BEFORE:
        store.add_to_sell_queue(region, market, item, suffix, units)
    for region, market, item, suffix, price, units in SHOP_BEFORE:
        store.add_shopping(region, market, item, suffix, price, units)
    state = {"cfg": Config(client_id="id", client_secret="secret", region="eu",
                           wow_addons_path=str(addons))}
    applied: list[str] = []

    def apply_config(new_cfg):
        """What app.apply_config does with the region (the rest needs the
        scheduler and the job processes)."""
        state["cfg"] = new_cfg
        applied.append(new_cfg.region)
        set_region(shared, new_cfg.region)

    file_region = {"region": "us"}   # what config.json / the imported file hold

    def save_config(c):
        apply_config(c)
        return ""

    def reload_settings():
        apply_config(dataclasses.replace(state["cfg"], region=file_region["region"]))

    def import_settings(_path):
        reload_settings()
        return ""

    shared.actions.update({"config": lambda: state["cfg"], "save_config": save_config,
                           "reload": reload_settings, "import_settings": import_settings,
                           "interval": lambda: 15, "progress": lambda: None})
    w = MainWindow(shared)
    gates = Gates()
    settle(SimpleNamespace(window=w, shared=shared))   # the first load of Today
    wrap_loaders(shared, w, gates, monkeypatch)
    w.dirty = set(w.pages)    # every page reads through the wrapped loaders
    monkeypatch.setattr(QFileDialog, "getOpenFileName",
                        lambda *a, **k: (str(tmp_path / "settings.json"), ""))
    asked: list = []

    def question(_parent, title, text, *_a, **_k):
        asked.append((title, text))
        return QMessageBox.Yes
    monkeypatch.setattr(QMessageBox, "question", question)
    for name in ("warning", "information"):   # never a modal box in a test
        monkeypatch.setattr(QMessageBox, name, staticmethod(
            lambda *a, **_k: asked.append(a[1:3]) or QMessageBox.Yes))
    env = SimpleNamespace(window=w, shared=shared, gates=gates, db=data.db_path,
                          folder=addons / "PriceBrokerForever_Data", state=state,
                          applied=applied, file_region=file_region, asked=asked)
    yield env
    for gate in list(gates.gates.values()):
        gate.set()
    settle(env, fail=False)
    shared.quit_check = lambda *_a: True   # no last export at the end of a test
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


def settle(env, fail=True):
    pages = env.window.pages
    wait(lambda: all(p.loading.isHidden() for p in pages.values())
         and not env.shared.busy("Analysing my auctions"), fail=fail)


def show(env, key):
    env.window.go(key)
    settle(env)
    return env.window.pages[key]


def queue(env) -> list[tuple]:
    conn = dbfiles.connect_ro(env.db)
    try:
        return sorted(tuple(r) for r in conn.execute(
            "SELECT region, market, item_id, suffix, units FROM my_sell_queue").fetchall())
    finally:
        conn.close()


def shopping(env) -> list[tuple]:
    conn = dbfiles.connect_ro(env.db)
    try:
        return sorted(tuple(r) for r in conn.execute(
            "SELECT region, market, item_id, suffix, max_price, units FROM my_shopping"
        ).fetchall())
    finally:
        conn.close()


def lists_rev(env) -> int:
    from auction_forever import listsync
    conn = dbfiles.connect_ro(env.db)
    try:
        return int(listsync.state(conn).get("lists_rev", 0))
    finally:
        conn.close()


def unchanged(env):
    assert queue(env) == QUEUE_BEFORE
    assert shopping(env) == SHOP_BEFORE


# -- the ways the region changes ----------------------------------------------------
def change_region(env, path, region="us"):
    """Change the region the way the user does: Settings saved, config.json
    reloaded or settings imported. The page shown is kept."""
    shown = env.window.current_page().key
    settings = env.window.pages["settings"]
    env.file_region["region"] = region
    if path == "save":
        settings.refresh()
        settings.fields["region"].setCurrentText(region)
        assert settings.save()
    elif path == "reload":
        reload = next(b for b in settings.findChildren(type(settings.simple_button))
                      if b.text() == "Reload config.json")
        reload.click()
    elif path == "import":
        settings._import_settings()
    elif path == "direct":
        set_region(env.shared, region)
    else:
        raise ValueError(path)
    assert env.shared.data.region == region
    if env.window.current_page().key != shown:
        env.window.go(shown)


PATHS = ["save", "reload", "import"]


# -- each action ------------------------------------------------------------------------
def row_menu_action(table, row, text=QUEUE_TEXT):
    return dict(table.row_menu(row))[text]


def act_sellqueue_remove(env):
    page = env.window.pages["sellqueue"]
    rows = page.table.rows()
    assert rows
    row_menu_action(page.table, rows[0], "Remove from the queue")(rows[0])


def act_sellqueue_remove_selected(env):
    page = env.window.pages["sellqueue"]
    page.table.view.selectAll()
    assert page.table.selected()
    remove = button(page, "Remove selected")
    remove.click() if remove.isEnabled() else page._remove_selected()


def act_sellqueue_clear(env):
    env.window.pages["sellqueue"]._clear()


def act_today_queue(env):
    page = env.window.pages["home"]
    sells = [r for r in page.table.rows() if r["decision"] == "Sell"]
    assert sells
    row_menu_action(page.table, sells[0])(sells[0])


def act_today_queue_all(env):
    page = env.window.pages["home"]
    assert any(r["decision"] == "Sell" for r in page.table.rows())
    page._queue_all()


def act_myauctions_queue(env):
    page = env.window.pages["myauctions"]
    rows = page.listed.rows()
    assert rows
    row_menu_action(page.listed, rows[0])(rows[0])


def act_bags_queue(env):
    page = env.window.pages["portfolio"]
    rows = page.holdings.rows()
    assert rows
    row_menu_action(page.holdings, rows[0])(rows[0])


def act_buylist_remove(env):
    page = env.window.pages["portfolio"]
    page.shopping.set_all_checked(True)
    assert page.shopping.checked()
    page._remove_checked()


def act_buylist_clear(env):
    page = env.window.pages["portfolio"]
    assert page.shopping.rows()
    page._clear_shopping()


ACTIONS = {
    "sellqueue_remove": ("sellqueue", act_sellqueue_remove),
    "sellqueue_remove_selected": ("sellqueue", act_sellqueue_remove_selected),
    "sellqueue_clear": ("sellqueue", act_sellqueue_clear),
    "today_queue": ("home", act_today_queue),
    "today_queue_all": ("home", act_today_queue_all),
    "myauctions_queue": ("myauctions", act_myauctions_queue),
    "bags_queue": ("portfolio", act_bags_queue),
    "buylist_remove": ("portfolio", act_buylist_remove),
    "buylist_clear": ("portfolio", act_buylist_clear),
}


def expected(action, region):
    """The sell queue and the buy list after a valid action on the rows of
    `region` (the other region untouched)."""
    if action.startswith("sellqueue"):
        return [q for q in QUEUE_BEFORE if q[0] != region], SHOP_BEFORE
    if action.startswith("buylist"):
        return QUEUE_BEFORE, [x for x in SHOP_BEFORE if x[0] != region]
    if action == "myauctions_queue":
        row = LISTED[region][0]
        return sorted(QUEUE_BEFORE + [(region, B, row["item_id"], "", row["quantity"])]), \
            SHOP_BEFORE
    row = HELD[region][0]
    return sorted(QUEUE_BEFORE + [(region, A, row["item_id"], "", row["units"])]), \
        SHOP_BEFORE


# -- region change by each path, each action ----------------------------------------------
@pytest.mark.parametrize("path", PATHS)
@pytest.mark.parametrize("action", sorted(ACTIONS))
def test_region_change_never_writes_the_old_rows(env, path, action):
    key, act = ACTIONS[action]
    show(env, key)
    env.gates.hold("us")             # the reload of us stays in flight
    change_region(env, path)
    if key == "sellqueue":
        # read at once (no thread): the rows shown are those of us already
        assert {r["units"] for r in env.window.pages[key].table.rows()} == {7}
    act(env)                         # main wrote the eu rows to us here (F4, F5, F9)
    if key == "sellqueue":
        assert (queue(env), shopping(env)) == expected(action, "us")
        return
    unchanged(env)
    env.gates.release("us")
    settle(env)
    act(env)                         # the rows of us now: written to us
    assert (queue(env), shopping(env)) == expected(action, "us")


@pytest.mark.parametrize("path", PATHS)
def test_every_path_marks_every_page_and_reads_the_page_shown(env, path):
    show(env, "portfolio")
    env.window.dirty.clear()
    before = len(env.gates.calls)
    change_region(env, path)
    assert env.applied[-1] == "us"
    assert env.window.dirty >= set(env.window.pages) - {"portfolio"}
    settle(env)
    assert ("portfolio", "us") in env.gates.calls[before:]


def test_set_region_signals_only_a_change(env):
    seen = []
    env.shared.region_changed.connect(lambda: seen.append(env.shared.data.region))
    assert not env.shared.set_region("eu")
    assert env.shared.set_region("us")
    assert not env.shared.set_region("us")
    assert seen == ["us"]


# -- a region set with no signal (a path not found yet): refused at click time ------------
@pytest.mark.parametrize("action", sorted(ACTIONS))
def test_a_region_set_without_signal_is_refused_at_click_time(env, action):
    key, act = ACTIONS[action]
    show(env, key)
    env.shared.data.region = "us"    # what main's app.apply_config did
    act(env)                         # main wrote the eu rows to us here
    unchanged(env)
    settle(env)                      # the refusal read the page again: rows of us
    act(env)
    assert (queue(env), shopping(env)) == expected(action, "us")


# -- fast eu -> us -> eu, slow and failed reloads ------------------------------------------
@pytest.mark.parametrize("action", ["today_queue", "myauctions_queue", "bags_queue",
                                    "buylist_remove"])
def test_fast_eu_us_eu_writes_the_eu_rows_to_eu(env, action):
    key, act = ACTIONS[action]
    show(env, key)
    env.gates.hold("us")
    set_region(env.shared, "us")
    set_region(env.shared, "eu")      # back before us showed
    settle_eu = wait(lambda: env.window.pages[key].loading.isHidden(), fail=False)
    assert settle_eu or key == "myauctions"
    env.gates.release("us")
    settle(env)
    act(env)
    assert (queue(env), shopping(env)) == expected(action, "eu")


@pytest.mark.parametrize("action", ["today_queue", "bags_queue", "buylist_remove"])
def test_slow_reload_keeps_the_actions_off(env, action):
    key, act = ACTIONS[action]
    page = show(env, key)
    env.gates.hold("us")
    set_region(env.shared, "us")
    for _ in range(20):
        QApplication.processEvents()
        time.sleep(0.01)
    if key == "home":
        assert not button(page, "Queue the Sell rows").isEnabled()
    else:
        page.shopping.set_all_checked(True)
        assert not any(page.shop_buttons[k].isEnabled()
                       for k in ("selected", "unlisted", "clear"))
    act(env)
    unchanged(env)
    env.gates.release("us")
    settle(env)
    if key == "home":
        assert button(page, "Queue the Sell rows").isEnabled()
    else:
        assert page.shop_buttons["clear"].isEnabled()


@pytest.mark.parametrize("action", ["today_queue", "bags_queue", "buylist_remove",
                                    "myauctions_queue"])
def test_failed_reload_keeps_the_old_rows_refused(env, action):
    key, act = ACTIONS[action]
    show(env, key)
    env.gates.failing.add("us")
    set_region(env.shared, "us")
    settle(env)                      # the reload failed: the eu rows are still shown
    act(env)
    unchanged(env)
    env.gates.failing.clear()
    settle(env)
    env.window.pages[key].refresh()
    settle(env)
    act(env)
    assert (queue(env), shopping(env)) == expected(action, "us")


# -- review 1, P1-1: the region changes while a loader has not read it yet ------------------
OTHER = "methodology"    # a page that writes nothing and reads no region
LOADED = [a for a in sorted(ACTIONS) if not a.startswith("sellqueue")]


def shown(env, action) -> list[tuple]:
    """What identifies the rows an action acts on (item, units)."""
    key = ACTIONS[action][0]
    page = env.window.pages[key]
    if key == "home":
        return [(r["item_id"], r["units"]) for r in page.table.rows()
                if r["decision"] == "Sell"]
    if key == "myauctions":
        return [(r["item_id"], r["quantity"]) for r in page.listed.rows()]
    if key == "sellqueue":
        return [(r["item_id"], r["units"]) for r in page.table.rows()]
    if action.startswith("buylist"):
        return [(r["item_id"], r["units"]) for r in page.shopping.rows()]
    return [(r["item_id"], r["units"]) for r in page.holdings.rows()]


def rows_of(action, region) -> list[tuple]:
    key = ACTIONS[action][0]
    if key == "myauctions":
        return [(r["item_id"], r["quantity"]) for r in LISTED[region]]
    if key == "sellqueue":
        return [(q[2], q[4]) for q in QUEUE_BEFORE if q[0] == region]
    if action.startswith("buylist"):
        return [(x[2], x[5]) for x in SHOP_BEFORE if x[0] == region]
    return [(h["item_id"], h["units"]) for h in HELD[region]]


def loaded(env, key):
    page = env.window.pages[key]
    wait(lambda: page.loading.isHidden() and not env.shared.busy("Analysing my auctions"))
    return page


def load_with_change_before_read(env, key, back: str | None):
    """One load of `key` (not shown) started at eu, held before its loader
    reads anything; the region changes to us; the loader then reads (with us
    active) and is held again before its rows show; the region changes to
    `back` (None: stays us); the rows show."""
    page = show(env, key)
    show(env, OTHER)
    env.gates.hold_before(key)
    env.gates.hold_after(key)
    page.refresh()                         # stamped eu
    wait(lambda: f"before:{key}" in env.gates.waiting)
    set_region(env.shared, "us")           # not shown: only marked to read again
    assert key in env.window.dirty
    reads = len(env.gates.read)
    env.gates.release_before(key)          # the loader reads now, us active
    wait(lambda: f"after:{key}" in env.gates.waiting)
    if back:
        set_region(env.shared, back)       # eu again before its rows show
    else:
        env.gates.hold("us")               # any read of us now stays in flight
    calls = len(env.gates.calls)
    env.gates.release_after(key)
    if key == "myauctions" and not back:
        # its rows are of a region no longer active: it reads us at once
        wait(lambda: ("myauctions", "us") in env.gates.calls[calls:])
    else:
        loaded(env, key)
    return page, env.gates.read[reads:]


@pytest.mark.parametrize("action", LOADED)
def test_eu_us_eu_before_the_loader_reads_shows_and_writes_eu_rows(env, action):
    """The reviewer's sequence: main showed the rows of us stamped eu and
    wrote them to eu (Today queued us units in eu, the buy list deleted the
    eu entry). The loader reads the region stamped, so they are eu rows."""
    key, act = ACTIONS[action]
    page, reads = load_with_change_before_read(env, key, back="eu")
    assert page._shown_region == "eu"
    assert shown(env, action) == rows_of(action, "eu")
    assert reads and all(region == "eu" for _what, region in reads)
    if key == "home":
        assert button(page, "Queue the Sell rows").isEnabled()
    if action.startswith("buylist"):
        assert page.shop_buttons["clear"].isEnabled()
    env.gates.hold("eu")                   # back to the page: it reads again (in flight)
    env.window.go(key)
    act(env)                               # on the eu rows shown, during that reload
    assert (queue(env), shopping(env)) == expected(action, "eu")
    env.gates.release("eu")
    settle(env)


@pytest.mark.parametrize("action", LOADED)
def test_eu_us_before_the_loader_reads_refuses_the_eu_rows(env, action):
    """The region changes once while the loader has not read it: it still
    reads eu (the region stamped), those rows are refused in us."""
    key, act = ACTIONS[action]
    page, reads = load_with_change_before_read(env, key, back=None)
    assert page._shown_region == "eu"
    assert shown(env, action) == rows_of(action, "eu")
    assert all(region == "eu" for _what, region in reads)
    if key == "home":
        assert not button(page, "Queue the Sell rows").isEnabled()
    if action.startswith("buylist"):
        assert not page.shop_buttons["clear"].isEnabled()
    act(env)
    unchanged(env)
    env.gates.release("us")
    env.window.go(key)
    settle(env)                            # the rows of us now
    assert page._shown_region == "us"
    assert shown(env, action) == rows_of(action, "us")
    act(env)
    assert (queue(env), shopping(env)) == expected(action, "us")


@pytest.mark.parametrize("hidden", [False, True])
@pytest.mark.parametrize("action", [a for a in sorted(ACTIONS) if a.startswith("sellqueue")])
def test_sell_queue_eu_us_eu_shows_and_writes_eu_rows(env, action, hidden, monkeypatch):
    """The Sell queue reads with no thread, through the region it stamps:
    after eu -> us -> eu (shown or not) its rows and its writes are eu."""
    from auction_forever.market import MarketData
    reads = []
    real = MarketData.sell_queue

    def sell_queue(self, market=None):
        reads.append(self.region)
        return real(self, market)
    monkeypatch.setattr(MarketData, "sell_queue", sell_queue)
    key, act = ACTIONS[action]
    page = show(env, key)
    if hidden:
        show(env, OTHER)
    set_region(env.shared, "us")
    if not hidden:
        assert page._shown_region == "us"
        assert shown(env, action) == rows_of(action, "us")
    set_region(env.shared, "eu")
    if hidden:
        show(env, key)
    assert page._shown_region == "eu" and reads[-1] == "eu"
    assert shown(env, action) == rows_of(action, "eu")
    act(env)
    assert (queue(env), shopping(env)) == expected(action, "eu")


def test_region_view_reads_its_region_and_leaves_the_data_alone(env):
    data = env.shared.data
    view = core.region_view(data, "us")
    set_region(env.shared, "eu")
    assert view.region == "us" and data.region == "eu"
    assert view.db_path == data.db_path
    assert [(r["item_id"], r["units"]) for r in view.sell_queue(A)] == [(LINEN, 7)]
    assert [(r["item_id"], r["units"]) for r in data.sell_queue(A)] == [(LINEN, 5)]


# -- double clicks, a market change, Clear, the values saved, Data.lua ---------------------
def test_double_click_queues_once_and_removes_once(env):
    page = show(env, "portfolio")
    row = page.holdings.rows()[0]
    add = row_menu_action(page.holdings, row)
    add(row)
    add(row)                         # already queued: kept as it is
    assert queue(env) == sorted(QUEUE_BEFORE + [("eu", A, WOOL, "", 5)])
    sq = show(env, "sellqueue")
    row = next(r for r in sq.table.rows() if r["item_id"] == LINEN)
    sq._remove(row)
    sq._remove(row)
    assert queue(env) == sorted([("eu", A, WOOL, "", 5), ("us", A, LINEN, "", 7)])


def test_clear_names_region_and_market(env):
    sq = show(env, "sellqueue")
    sq._clear()
    title, text = env.asked[-1]
    assert title == "Clear the sell queue"
    assert "PvE Alliance (EU)" in text
    assert queue(env) == [("us", A, LINEN, "", 7)]


def test_market_change_on_the_sell_queue_reads_that_market(env):
    sq = show(env, "sellqueue")
    env.shared.set_context(B)
    settle(env)
    assert sq.table.rows() == []
    sq._clear()                       # nothing in eu B: nothing asked, nothing written
    assert env.asked == []
    unchanged(env)


def test_values_saved_and_data_lua_after_region_changes(env):
    """eu -> us -> eu by Settings: the rows of eu are queued in eu, and the
    Data.lua of eu holds them (the fictitious database has statistics for
    eu only)."""
    show(env, "portfolio")
    change_region(env, "save", "us")
    settle(env)
    change_region(env, "save", "eu")
    settle(env)
    page = env.window.pages["portfolio"]
    row = page.holdings.rows()[0]
    assert row["item_id"] == WOOL
    row_menu_action(page.holdings, row)(row)
    assert queue(env) == sorted(QUEUE_BEFORE + [("eu", A, WOOL, "", 5)])
    settings = env.window.pages["settings"]
    settings.fields["wow_addons_path"].setText(str(env.folder.parent))
    ok, text, _kind = settings.export_now()
    assert ok, text
    lua = (env.folder / "Data.lua").read_text()
    block = lua.split("sellQueue = {", 1)[1].split("\n  },", 1)[0]
    lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
    assert len(lines) == 2
    assert any(f'market = "{A}", itemID = {LINEN}' in ln and "units = 5," in ln
               for ln in lines)
    assert any(f'market = "{A}", itemID = {WOOL}' in ln and "units = 5," in ln
               for ln in lines)
    assert "units = 7," not in block and f"itemID = {SILK}" not in block   # nothing of us


def test_a_refused_action_makes_no_write_and_no_export(env):
    sent = []
    env.shared.sync.lists_saved = lambda *a, **k: sent.append(a)
    env.shared.store.on_lists_saved = env.shared.sync.lists_saved
    rev = lists_rev(env)
    # one action of the sell queue: it reads again at once after a refusal
    chosen = [a for a in ACTIONS if not a.startswith("sellqueue")] + ["sellqueue_remove"]
    for action in chosen:
        show(env, ACTIONS[action][0])
    env.gates.hold("us")
    env.shared.data.region = "us"     # no signal: the pages still show eu rows
    for action in chosen:
        key, act = ACTIONS[action]
        env.window.stack.setCurrentWidget(env.window.pages[key])   # no reload on show
        act(env)
    unchanged(env)
    assert lists_rev(env) == rev
    assert sent == []
    assert not (env.folder / "Data.lua").exists()


# -- the wiring of app.py: every region change goes through Shared.set_region --------------
APP = Path(core.__file__).with_name("app.py")
SRC = Path(core.__file__).parents[1]


def test_app_changes_the_region_only_through_set_region():
    tree = ast.parse(APP.read_text(encoding="utf-8"))
    funcs = {n.name: n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}

    def calls(fn):
        return {c.func.id if isinstance(c.func, ast.Name) else
                getattr(c.func, "attr", "") for c in ast.walk(funcs[fn])
                if isinstance(c, ast.Call)}
    assert "set_region" in calls("apply_config")
    assert "apply_config" in calls("save_settings")
    assert "apply_config" in calls("reload_settings")
    assert "reload_settings" in calls("import_settings")


def test_no_other_code_sets_the_region_of_the_data():
    """The only assignments of a MarketData's region: its constructor and
    Shared.set_region (a new way to change the region must use it)."""
    found = []
    for path in SRC.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, (ast.Assign, ast.AugAssign, ast.AnnAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                for t in targets:
                    if (isinstance(t, ast.Attribute) and t.attr == "region"
                            and isinstance(t.value, ast.Attribute)
                            and t.value.attr == "data"):
                        found.append(f"{path.name}:{node.lineno}")
    assert found == [f"core.py:{_set_region_line()}"]


def _set_region_line() -> int:
    tree = ast.parse((SRC / "gui" / "core.py").read_text(encoding="utf-8"))
    fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)
              and n.name == "set_region")
    return next(n.lineno for n in ast.walk(fn) if isinstance(n, ast.Assign))


def _app_function(name: str, namespace: dict):
    """A function of app.run_gui, run on its own: its source is compiled with
    app.py's module names (its imports and module functions, such as
    preview_path_problem) plus `namespace` as what it finds around it in
    run_gui."""
    import textwrap

    from auction_forever.gui import app as app_module
    source = APP.read_text(encoding="utf-8")
    tree = ast.parse(source)
    node = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)
                and n.name == name)
    names = dict(vars(app_module))
    names.update(namespace)
    namespace.clear()
    namespace.update(names)
    exec(compile(textwrap.dedent(ast.get_source_segment(source, node)), str(APP), "exec"),
         namespace)
    return namespace[name]


@pytest.mark.parametrize("path", ["apply_config", "reload_settings"])
def test_app_apply_config_changes_the_region_at_run_time(env, path):
    """Review 1, P3: the real apply_config (and reload_settings) of app.py run
    with the window: the region changes through Shared.set_region, every
    page is marked to read again and the page shown reads the new region.
    The scheduler, the jobs and the export are stand-ins."""
    shared = env.shared
    show(env, "portfolio")
    env.window.dirty.clear()
    audited = []   # report 45 B2a (Q7): a change of the spending limit is audited
    stand_in = SimpleNamespace(settings_changed=lambda: None,
                               set_log_seconds=lambda _s: None,
                               set_region=shared.set_region, wowhead_seconds=0,
                               store=SimpleNamespace(note_auto_spend=audited.append))
    new_cfg = dataclasses.replace(env.state["cfg"], region="us")
    said = []
    namespace = {
        "base": Path("."),   # preview is off here: no folder is checked
        "state": {"cfg": env.state["cfg"], "problems": []},
        "tuning": SimpleNamespace(apply=lambda _a: None),
        "shared": stand_in,
        "background": SimpleNamespace(LOG_SECONDS=1.0),
        "scheduler": SimpleNamespace(reload=lambda *_a: None, start=lambda: None),
        "make_downloader": lambda _c: None,
        "check_ingame": lambda *_a, **_k: None,
        "runners": {},
        "load_valid_config": lambda _f: (new_cfg, []),
        "cfg_file": None,
        "status": said.append,
    }
    apply_config = _app_function("apply_config", namespace)
    if path == "apply_config":
        apply_config(new_cfg)
    else:
        _app_function("reload_settings", namespace)()
        assert said == ["Settings reloaded."]
    assert shared.data.region == "us"
    assert audited == ["us"]
    assert env.window.dirty >= set(env.window.pages) - {"portfolio"}
    page = loaded(env, "portfolio")
    assert page._shown_region == "us"
    assert shown(env, "bags_queue") == rows_of("bags_queue", "us")
    seen = []
    shared.region_changed.connect(lambda: seen.append(1))
    apply_config(new_cfg)                  # the same region: nothing read again
    assert seen == []


# -- review 2, P2-1: the region changes while a confirmation box is open ------------------
def _box_unlisted(page):
    for r in page.shopping.rows():   # every entry not for sale at the last download
        r["for_sale"] = "no"
    page._remove_unlisted()


BOXED = {"sellqueue_clear": ("sellqueue", lambda page: page._clear()),
         "buylist_clear": ("portfolio", lambda page: page._clear_shopping()),
         "buylist_unlisted": ("portfolio", _box_unlisted)}


def act_with_region_change_in_box(env, monkeypatch, action, regions, reload_done):
    """Shows the page of `action` (eu), then acts; while its confirmation box
    is open the region changes through `regions` (reload_done: the page's
    reload ends before the box closes) and the box is answered Yes."""
    key, act = BOXED[action]
    page = show(env, key)
    assert page._shown_region == "eu"
    boxes = []

    def question(_parent, title, text, *_a, **_k):
        boxes.append(title)
        for region in regions:
            set_region(env.shared, region)
            if reload_done:
                settle(env)
        return QMessageBox.Yes
    monkeypatch.setattr(QMessageBox, "question", question)
    act(page)
    assert len(boxes) == 1
    return page


@pytest.mark.parametrize("reload_done", [False, True])
@pytest.mark.parametrize("action", sorted(BOXED))
def test_region_change_while_the_box_is_open_writes_nothing(env, monkeypatch, action,
                                                            reload_done):
    """Review 2 P2-1: the user confirmed the eu rows; the region is us when
    the box closes. Main wrote them anyway (the Sell queue cleared eu while us
    was active, the buy list deleted the eu keys in us). Nothing is written,
    nothing is exported, and the page reads us."""
    rev = lists_rev(env)
    page = act_with_region_change_in_box(env, monkeypatch, action, ["us"], reload_done)
    unchanged(env)
    assert lists_rev(env) == rev
    settle(env)
    assert page._shown_region == "us"
    which = "sellqueue_clear" if action == "sellqueue_clear" else "buylist_clear"
    assert shown(env, which) == rows_of(which, "us")


@pytest.mark.parametrize("reload_done", [False, True])
@pytest.mark.parametrize("action", sorted(BOXED))
def test_eu_us_eu_while_the_box_is_open_writes_the_eu_rows_to_eu(env, monkeypatch, action,
                                                                 reload_done):
    """eu -> us -> eu while the box is open: the eu rows confirmed are
    removed from eu, and us is untouched."""
    act_with_region_change_in_box(env, monkeypatch, action, ["us", "eu"], reload_done)
    settle(env)
    which = "sellqueue_clear" if action == "sellqueue_clear" else "buylist_clear"
    assert (queue(env), shopping(env)) == expected(which, "eu")


# -- RC1 review (conflicts P2-1): B2a's three spending buttons ------------------------------
SPEND_SHOWN = {"install": "", "installs": ["inst-eu"], "conflicts": ["inst-eu:7"],
               "incident": {"amount": 10000, "char": "Fakechar", "at": 1767225600}}

SPEND_ACTIONS = {"install": "_choose_install", "conflicts": "_check_conflicts",
                 "incident": "_ack_incident"}


def spend_spy(env, monkeypatch):
    """The store's three spending writes, faked: each asks for confirmation
    first (as a change that makes more buying possible does) and records the
    region it would write when confirmed."""
    from auction_forever import autospend
    writes: list[tuple[str, str]] = []

    def fake(kind):
        def write(region, *args, confirmed=False):
            if not confirmed:
                raise autospend.NeedsConfirmation("before", "after")
            writes.append((kind, region))
            return True
        return write
    store = env.shared.store
    monkeypatch.setattr(store, "set_auto_install", fake("install"))
    monkeypatch.setattr(store, "check_auto_conflicts", fake("conflicts"))
    monkeypatch.setattr(store, "ack_auto_incident", fake("incident"))
    from PySide6.QtWidgets import QInputDialog
    monkeypatch.setattr(QInputDialog, "getItem",
                        staticmethod(lambda *a, **k: ("inst-eu", True)))
    return writes


@pytest.mark.parametrize("reload_done", [False, True])
@pytest.mark.parametrize("action", sorted(SPEND_ACTIONS))
def test_spend_buttons_write_nothing_when_the_region_changes_in_the_box(
        env, monkeypatch, action, reload_done):
    """Conflicts review 1 P2-1: Portfolio shows eu; the user picks the eu
    installation (or acknowledges eu's conflicts / incident); while the
    confirmation box is open the region becomes us. Before the fix the
    permissive change was written to us, whose state the user never saw."""
    writes = spend_spy(env, monkeypatch)
    page = show(env, "portfolio")
    assert page._shown_region == "eu"
    page._spend = dict(SPEND_SHOWN)
    boxes = []

    def question(_parent, title, *_a, **_k):
        boxes.append(title)
        set_region(env.shared, "us")
        if reload_done:
            settle(env)
        return QMessageBox.Yes
    monkeypatch.setattr(QMessageBox, "question", question)
    getattr(page, SPEND_ACTIONS[action])()
    assert len(boxes) == 1
    assert writes == []


@pytest.mark.parametrize("action", sorted(SPEND_ACTIONS))
def test_spend_buttons_write_the_region_shown(env, monkeypatch, action):
    """No change: the write goes to the region of the rows shown, explicitly."""
    writes = spend_spy(env, monkeypatch)
    page = show(env, "portfolio")
    page._spend = dict(SPEND_SHOWN)
    getattr(page, SPEND_ACTIONS[action])()
    assert writes == [(action, "eu")]


def test_spend_buttons_go_off_while_the_rows_are_of_another_region(env, monkeypatch):
    page = show(env, "portfolio")
    page._spend = dict(SPEND_SHOWN)
    page._spend_buttons()
    assert page.spend_install.isEnabled()
    assert page.spend_conflicts.isEnabled() and page.spend_incident.isEnabled()
    env.gates.hold("us")             # the reload of us does not end yet
    set_region(env.shared, "us")
    QApplication.processEvents()
    assert not page.spend_install.isEnabled()
    assert not page.spend_conflicts.isEnabled()
    assert not page.spend_incident.isEnabled()
    env.gates.release("us")
