"""UX N-10: the new interface (gui/shell.py ShellWindow), the window protocol
(gui/host.py WindowHost), the ui_shell preference, the switch and its
rollback (plan 25 §1.3, §2.1, §5 and §12, advisor condition 4).

* Inventory: every sub page of the new tree opens in the new window with the
  page and inner tabs of §2.1 (the classic window keeps its own tree:
  tests/test_nav_inventory.py).
* PO decision D-04: the costs and profit band on Results › Overview / Profit
  / Trades and Sell › Inventory, no realised-profit or capital-at-cost card
  on any hosted page of Today, Sell and Results in the new window, Cash flow
  explained; since 23-12 the classic window too (tests/test_d04.py).
* "Auction house shown now" works in both windows and never writes
  home_market; the switch warns about unsaved Settings edits.
* Advisor condition 4, one test each: switching does not duplicate timers,
  downloads, imports or tray connections; a pending list change is exported
  exactly as at a normal quit; budgets, the auction house and the lists do
  not change; nothing is exported when nothing is pending; the preferences
  stay compatible; the classic window opens when the new one fails to start;
  preview stays on across the switch.

Offscreen, fictitious data only (tmp_path)."""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import os
import sqlite3
import sys
import time
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)

import shiboken6  # noqa: E402
from PySide6.QtCore import SIGNAL, Qt, QTimer, qInstallMessageHandler  # noqa: E402
from PySide6.QtGui import QShortcut  # noqa: E402
from PySide6.QtWidgets import (QApplication, QMessageBox, QSystemTrayIcon,  # noqa: E402
                               QTabWidget)

from auction_forever import autoflip_lock, buylist, dbfiles, listsync, preview  # noqa: E402
from auction_forever import settings as settings_paths  # noqa: E402
from auction_forever.config import Config  # noqa: E402
from auction_forever.gui import app as gui_app  # noqa: E402
from auction_forever.gui import d04, host, nav, shell  # noqa: E402
from auction_forever.gui.core import Shared  # noqa: E402
from auction_forever.gui.main_window import MainWindow  # noqa: E402
from auction_forever.gui.shell import ShellWindow  # noqa: E402
from auction_forever.history import HistoryDB  # noqa: E402
from auction_forever.prefs import Prefs  # noqa: E402
from test_market import make_db  # noqa: E402

SIGNALS = ("context_changed()", "data_changed()", "status(QString)", "alerts_changed()",
           "tasks_changed()", "log_added(QString)", "my_auctions_changed()")
FIND_DIRECT = Qt.FindDirectChildrenOnly
LIST_TABLES = ("my_sell_queue", "my_shopping", "watchlist", "craft_queue", "buy_exclusions")


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    from auction_forever import wowhead
    monkeypatch.setattr(wowhead, "fetch_name", lambda *a, **k: None)


def wait(cond, timeout: float = 20.0) -> None:
    """Process events until cond() (monotonic clock: some tests freeze time.time)."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        QApplication.processEvents()
        if cond():
            return
        time.sleep(0.01)
    raise AssertionError("timed out")


def settled(window) -> None:
    wait(lambda: all(p.loading.isHidden() for p in window.pages.values()))


def build(tmp_path: Path, cls=ShellWindow, **prefs_values):
    data = make_db(tmp_path)
    prefs = Prefs(tmp_path / "prefs.json")
    prefs.values[buylist.PREF_KEY] = True     # the B1 notice was seen
    for key, value in prefs_values.items():
        prefs.values[key] = value
    prefs.save()
    shared = Shared(data.db_path, prefs)
    cfg = Config(client_id="id", client_secret="secret")
    shared.actions.update({"config": lambda: cfg, "save_config": lambda c: "",
                           "interval": lambda: 15, "progress": lambda: None})
    return cls(shared)


def dispose(window) -> None:
    """The process of a window ends: the window and its timers go."""
    shared = window.shared
    with contextlib.suppress(AssertionError, RuntimeError):
        settled(window)                     # no page load ends after the window
    window.close()
    shared.heartbeat.stop()
    if shiboken6.isValid(window):
        shiboken6.delete(window)
    QApplication.processEvents()


@pytest.fixture
def window(qapp, tmp_path):
    w = build(tmp_path)
    yield w
    dispose(w)


@pytest.fixture
def classic(qapp, tmp_path):
    w = build(tmp_path, MainWindow)
    yield w
    dispose(w)


def census(window) -> dict:
    """What a window runs: its active timers, the connections to the shared
    signals, the window actions it registers."""
    shared = window.shared
    timers = sorted(t.interval() for t in window.findChildren(QTimer)   # repeating ones
                    if t.isActive() and not t.isSingleShot())
    return {"timers": timers,
            "receivers": {s: shared.receivers(SIGNAL(s)) for s in SIGNALS},
            "heartbeat": shared.heartbeat.isActive(),
            "actions": sorted(shared.actions)}


# == the protocol and the inventory ============================================================
def test_both_windows_are_window_hosts(window):
    assert isinstance(window, host.WindowHost)
    assert window.shared.window is window
    hosted = {h.page for s in nav.NEW_ROUTES.values() for h in s.hosts}
    assert set(window.pages) == hosted | set(nav.DETAIL_PAGES)
    assert issubclass(ShellWindow, MainWindow)   # one implementation of everything else


def test_classic_window_is_a_window_host_and_shows_the_switch(classic):
    assert isinstance(classic, host.WindowHost)
    assert classic.shell_switch.text() == "Try the new layout"
    # not in the classic top bar (review P2-3): Settings › Window, row "Interface"
    settings = classic.pages["settings"]
    assert settings.isAncestorOf(classic.shell_switch)
    assert classic.search.parentWidget() is not classic.shell_switch.parentWidget()
    classic.go("settings")
    settings.set_view(1)
    tab = next(i for i in range(settings.tabs.count()) if settings.tabs.tabText(i) == "Window")
    settings.tabs.setCurrentIndex(tab)
    classic.show()
    QApplication.processEvents()
    assert classic.shell_switch.isVisible()
    # the classic window stores its own route ("page"), never the new window's
    classic.go("buy/watchlist")
    assert classic.shared.prefs.values["page"] == "buy/watchlist"
    assert classic.shared.prefs.values[host.PAGE_PREF] == ""


def test_settings_simple_view_offers_the_new_layout_too(qapp, tmp_path, monkeypatch):
    """RC1 UX review 1, P3-1: Settings opens in its Simple view, so "Try the
    new layout" is there too (the same switch: it asks, then calls the app's
    switch). The new window's Simple view has no such row (it has its own)."""
    w = build(tmp_path, MainWindow)
    try:
        settings = w.pages["settings"]
        w.go("settings")
        settings.set_view(0)
        w.show()
        QApplication.processEvents()
        button = settings.simple.shell_switch
        assert button is not None and button.text() == "Try the new layout"
        assert settings.simple.isAncestorOf(button) and button.isVisible()
        asked, called = [], []
        w.shared.actions["switch_shell"] = lambda t: called.append(t) or True
        monkeypatch.setattr(QMessageBox, "question", staticmethod(
            lambda *a, **k: (asked.append(a[1]), QMessageBox.Yes)[1]))
        button.click()
        assert asked == ["Try the new layout"] and called == [host.NEW]
    finally:
        dispose(w)
    (tmp_path / "new").mkdir()
    n = build(tmp_path / "new", ShellWindow)
    try:
        assert n.pages["settings"].simple.shell_switch is None
    finally:
        dispose(n)


@pytest.mark.parametrize("cls,target", [(MainWindow, host.NEW), (ShellWindow, host.CLASSIC)])
def test_the_switch_button_asks_then_calls_the_apps_switch(qapp, tmp_path, monkeypatch, cls,
                                                           target):
    w = build(tmp_path, cls)
    try:
        assert w.shell_switch.text() == host.SWITCH_TEXT[target]
        w.shell_switch.click()                    # not in the running app: says so
        assert "running app" in w.status_text.text()
        asked, called = [], []
        w.shared.actions["switch_shell"] = lambda t: called.append(t) or True
        answer = {"value": QMessageBox.No}
        monkeypatch.setattr(QMessageBox, "question", staticmethod(
            lambda *a, **k: (asked.append(a[1]), answer["value"])[1]))
        w.shell_switch.click()
        assert asked == [host.SWITCH_TEXT[target]] and called == []   # No: nothing
        answer["value"] = QMessageBox.Yes
        w.shell_switch.click()
        assert called == [target]
    finally:
        dispose(w)


def test_every_new_sub_page_opens_in_the_new_window(window):
    window.set_dev_tools(True)
    for rid, sub in nav.NEW_ROUTES.items():
        window.go(rid)
        if not sub.visible:   # Sell › Positions waits for ECO-01
            assert window.route == nav.migrate_page_pref(rid, True) == "sell/auctions"
            continue
        assert window.route == rid
        page = window.current_page()
        first = sub.hosts[0]
        assert page.key == first.page, rid
        inner = getattr(page, "tabs", None)
        if first.tabs and isinstance(inner, QTabWidget):
            shown = [inner.tabText(i) for i in range(inner.count()) if inner.isTabVisible(i)]
            assert shown == [t for t in (inner.tabText(i) for i in range(inner.count()))
                             if t in first.tabs], rid
            assert inner.tabText(inner.currentIndex()) in first.tabs
        dest = rid.partition("/")[0]
        assert window.nav.item(window.nav.currentRow()).data(0x0100) == dest
        if window.subnav_holder.isVisibleTo(window):
            assert window.subnav.tabData(window.subnav.currentIndex()) == rid
        assert window.hostbar_holder.isVisibleTo(window) == (len(sub.hosts) > 1)
        assert window.shared.prefs.values[host.PAGE_PREF] == rid
        # every inner tab named in the route opens with its page and tab
        for anchor, (key, tab) in nav.route_tabs(rid).items():
            window.go(f"{rid}#{anchor}")
            assert window.current_page().key == key, (rid, anchor)
            if tab:
                tabs = window.current_page().tabs
                assert tabs.tabText(tabs.currentIndex()) == tab
        settled(window)
        assert "Could not show" not in window.status_text.text(), rid


def test_the_pages_links_and_every_classic_key_open_a_shown_route(window):
    keys = (set(nav.CLASSIC_ROUTES) | {d.key for d in nav.CLASSIC + nav.NEW}
            | {s.page for s in nav.CLASSIC_ROUTES.values()} | set(nav.ROUTE_ALIASES))
    for key in sorted(keys):
        route = window.resolve_route(key)
        assert route is not None, key
        lab = nav.migrate_page_pref(key, True).startswith("lab/") or key == "lab"
        assert (route == "") == lab, key
        if route:
            assert nav.shown(route, False), key
            window.go(key)
            assert window.route == route
    with pytest.raises(KeyError):
        window.go("nowhere")
    # the links of the pages (shared.go) and the tray
    for key, want in (("settings", "settings/essentials"), ("downloads", "data/downloads"),
                      ("watchlist", "market/watchlist"), ("crafting", "craft/recipes"),
                      ("methodology", "help/formulas"), ("sell/bags", "sell/inventory"),
                      ("results/profit", "results/profit"), ("results", "results/overview"),
                      ("data", "data/status"), ("help", "help/start")):
        window.shared.go(key)
        assert window.route == want, key


def test_lab_is_shown_only_with_the_developer_tools(window):
    lab_row = window.nav_row("lab/accuracy")
    assert window.nav.item(lab_row).isHidden()
    window.go("market/items")
    window.go("validation")        # the Checks page's link: not shown, says where it is
    assert window.route == "market/items"
    assert "Show developer tools" in window.status_text.text()
    window.dev_check.setChecked(True)
    assert window.shared.prefs[host.DEV_TOOLS_PREF] is True and window.dev_action.isChecked()
    assert not window.nav.item(lab_row).isHidden()
    window.go("validation")
    assert window.route == "lab/validation" and window.current_page().key == "validation"
    window.dev_action.setChecked(False)          # turned off on a Lab page: back to Today
    assert window.route == "today/today" and window.nav.item(lab_row).isHidden()
    assert window.shared.prefs.values[host.PAGE_PREF] == "today/today"
    assert all(not r.startswith("lab/") for r in window.history)


def test_new_window_keys(window):
    keys = [s.key().toString() for s in window.findChildren(QShortcut) if s.parent() is window]
    allowed = set(nav.SHELL_KEYS) | {d.shortcut for d in nav.NEW if d.shortcut}
    assert set(keys) <= allowed and len(keys) == len(set(keys))
    by_key = {s.key().toString(): s for s in window.findChildren(QShortcut)
              if s.parent() is window}
    for n, dest in enumerate(("today", "sell", "buy", "craft", "results", "market", "data",
                              "settings"), 1):
        by_key[f"Ctrl+{n}"].activated.emit()
        assert window.route.partition("/")[0] == dest
    by_key["F1"].activated.emit()
    assert window.route == "help/formulas"
    by_key["Ctrl+/"].activated.emit()
    assert window.route == "help/shortcuts" and window.panels["help/shortcuts"].isVisibleTo(
        window)


def test_back_and_forward(window):
    window.go("today/today")
    window.go("buy/flips")
    window.show_item(2589)
    window.back()
    assert window.route == "buy/flips"
    window.back()
    assert window.route == "today/today" and not window.back_button.isEnabled()
    window.forward()
    assert window.route == "buy/flips"
    window.forward()
    assert window.current_page().key == "item" and not window.forward_button.isEnabled()


THEME_SCRIPT = """
import sys
sys.path.insert(0, sys.argv[1])
from pathlib import Path
from PySide6.QtWidgets import QApplication
app = QApplication([])
from test_shell import build, dispose
from auction_forever.gui.theme import apply_theme
w = build(Path(sys.argv[2]))
w.go("results/overview")
for mode in ("light", "dark", "light"):
    apply_theme(app, mode)
    app.processEvents()
assert w.band.isVisibleTo(w) and w.route == "results/overview"
dispose(w)
print("theme ok")
"""


def test_theme_toggle_with_the_new_window(tmp_path):
    """Ctrl+L with the new window (in its own process: a global restyle of the
    test process's QApplication also reaches widgets left by other test files,
    which crashes Qt there with or without this window)."""
    import subprocess
    import sys
    here = Path(__file__).resolve().parent
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen",
               PYTHONPATH=os.pathsep.join([str(here.parent), os.environ.get("PYTHONPATH", "")]))
    out = subprocess.run([sys.executable, "-c", THEME_SCRIPT, str(here), str(tmp_path)],
                         capture_output=True, text=True, timeout=300, env=env, cwd=here.parent)
    assert out.returncode == 0 and "theme ok" in out.stdout, out.stderr[-2000:]


def test_hosted_pages_of_a_sub_page(window):
    window.go("data/downloads")
    assert window.current_page().key == "downloads"
    assert [window.hostbar.tabText(i) for i in range(window.hostbar.count())] == \
        ["Downloads", "Download history"]
    window._hostbar_clicked(1)
    assert window.current_page().key == "auctions"
    assert window.route == "data/downloads#download-history"
    window.go("market/items")
    window.go("data/downloads")        # the hosted page shown last is kept
    assert window.current_page().key == "auctions"
    window.go("results/trades")
    assert window.current_page().key == "opportunities"
    window._hostbar_clicked(1)
    page = window.current_page()
    assert page.key == "portfolio" and page.tabs.tabText(page.tabs.currentIndex()) == \
        "Paper trades"


def test_sidebar_rail_and_overlay(window, monkeypatch):
    assert [window.side_mode_for(w) for w in (1920, 1440, 1439, 960, 959, 853)] == \
        ["expanded", "expanded", "rail", "rail", "overlay", "overlay"]
    monkeypatch.setattr(window, "width", lambda: 1366)
    window._update_side_mode()
    assert window.sidebar.width() == shell.RAIL_WIDTH and not window.tiles.isVisibleTo(window)
    texts = [window.nav.item(i).text() for i in range(window.nav.count())
             if not window.nav.item(i).isHidden()]
    assert texts[0] == "\u2302" and all(len(t) <= 2 for t in texts)
    window.toggle_sidebar()                        # ☰: expanded on demand
    assert window.sidebar.width() == shell.SIDEBAR_WIDTH and window.tiles.isVisibleTo(window)
    window.toggle_sidebar()
    assert window.sidebar.width() == shell.RAIL_WIDTH
    monkeypatch.setattr(window, "width", lambda: 853)
    window._update_side_mode()
    assert window.sidebar.isHidden()
    window.toggle_sidebar()                        # opens over the page
    assert window.sidebar.isVisibleTo(window) and window._overlay_open
    assert window.body.layout().indexOf(window.sidebar) < 0
    window._nav_clicked("buy")                     # a destination closes it
    assert window.route == "buy/flips" and window.sidebar.isHidden()
    monkeypatch.setattr(window, "width", lambda: 1920)
    window._side_choice = None
    window._update_side_mode()
    assert window.body.layout().indexOf(window.sidebar) == 0
    assert window.sidebar.width() == shell.SIDEBAR_WIDTH and window.sidebar.isVisibleTo(window)


def test_help_and_provisional_pages(window, monkeypatch):
    opened = []
    monkeypatch.setattr(window.pages["settings"], "open_setup", lambda: opened.append(1))
    window.go("help/start")
    panel = window.panels["help/start"]
    assert panel.isVisibleTo(window) and window.current_page().key == "methodology"
    next(b for b in panel.findChildren(shell.QPushButton)
         if b.text() == "Open First-time setup").click()
    assert opened == [1]
    window.go("help/workflow")
    assert window.panels["help/workflow"].isVisibleTo(window)
    window._panel_link("go:help/releases")
    assert window.route == "help/releases"
    window.go("help/glossary")
    page = window.current_page()
    assert page.key == "checks" and page.tabs.tabText(page.tabs.currentIndex()) == "Learn"
    window.go("data/status")   # N-12: its own page, no provisional panel
    assert "data/status" not in window.panels and window.current_page().key == "status"
    window.go("settings/preferences")
    assert window.panels["settings/preferences"].isVisibleTo(window)
    window.go("settings/essentials")
    assert not window.panel_area.isVisibleTo(window)


# == PO decision D-04 ============================================================================
def test_band_and_hidden_cards_in_the_new_window(window):
    for route in ("results/overview", "results/profit", "results/trades", "sell/inventory"):
        window.go(route)
        assert window.band.isVisibleTo(window), route
        assert window.band.text.text().startswith(d04.WARNING), route
    window.go("results/trades")
    assert "Money won / lost" in window.band.text.text()
    window.go("sell/inventory")
    assert "Not yet made" in window.band.text.text() and "Cost" in window.band.text.text()
    for route in ("results/gold", "today/today", "sell/auctions", "sell/queue"):
        window.go(route)
        assert not window.band.isVisibleTo(window), route
    mine = window.pages["opportunities"].mine_cards
    assert mine["net"].isHidden() and mine["profitability"].isHidden()
    assert not mine["attempted"].isHidden()
    portfolio = window.pages["portfolio"]
    window.go("results/overview")
    settled(window)
    assert portfolio.cards["realized"].isHidden() and portfolio.cards["unrealized"].isHidden()
    assert portfolio.cards["cash"].isVisibleTo(window)
    assert portfolio.cards["cash"].toolTip() == d04.CASH_FLOW_TIP
    # N-20: the new window's own Today shows the cash flow as a KPI
    assert "home" not in window.pages
    kpi = window.pages["today"].kpis.kpis[0]
    assert (kpi.label, kpi.nature, kpi.tooltip) == ("Cash flow, 7 d", "CASH FLOW",
                                                    d04.CASH_FLOW_7D_TIP)
    texts = " ".join(c.title.text() for c in portfolio.cards.values() if not c.isHidden())
    assert "Profit made" not in texts and "Not yet made" not in texts


def _routes_of(dests: tuple[str, ...]):
    """Every hosted page (and inner tab) of these destinations, as a route."""
    for dest in nav.NEW:
        if dest.key not in dests:
            continue
        for sub in dest.subs:
            if not sub.visible:
                continue
            base = f"{dest.key}/{sub.key}"
            for h in sub.hosts:
                if h.as_tab:
                    yield base + "#" + nav.anchor(h.as_tab)
                    continue
                for tab in h.tabs or (None,):
                    yield base + ("#" + nav.anchor(tab) if tab else "")


def test_d04_on_every_hosted_page_of_today_sell_and_results(qapp, window):
    """PO decision D-04 (review P1-2): no card of net realised profit or of
    capital at cost on any page of Today, Sell and Results; a table with a
    FIFO cost column shows the costs and profit band."""
    from auction_forever.gui.ui.kpi import KpiStrip
    from auction_forever.gui.widgets import Card, DataTable
    window.resize(1600, 1000)
    window.show()
    seen_routes, banded = [], []
    for route in _routes_of(("today", "sell", "results")):
        window.go(route)
        settled(window)
        QApplication.processEvents()
        cards = [c.title.text() for c in window.findChildren(Card) if c.isVisible()]
        cards += [k.label for s in window.findChildren(KpiStrip) if s.isVisible()
                  for k in s.kpis]                      # Today of the new window (N-20)
        assert cards or route.startswith("sell/queue"), route   # not vacuous
        for label in d04.HIDDEN_LABELS:
            assert label not in cards, (route, label)
        columns = [c.title for t in window.findChildren(DataTable) if t.isVisible()
                   for i, c in enumerate(t.cols) if not t.view.isColumnHidden(i)]
        if set(columns) & set(d04.BANDED_COLUMNS):
            assert window.band.isVisible(), (route, columns)
            banded.append(route)
        seen_routes.append(route)
    assert {"today/today", "sell/inventory#holdings", "results/trades#my-flips",
            "results/profit#profit-by-item"} <= set(seen_routes)
    assert {"sell/inventory#holdings", "results/trades#my-flips",
            "results/overview#profit-by-item"} <= set(banded)


def test_classic_window_applies_d04_too(classic):
    """PO decision 23-12: D-04 in the classic window as well (tests/test_d04.py
    checks that both windows match route by route)."""
    classic.go("results/profit")
    settled(classic)
    portfolio = classic.pages["portfolio"]
    assert portfolio.cards["realized"].isHidden() and portfolio.cards["unrealized"].isHidden()
    assert not portfolio.cards["cash"].isHidden()
    mine = classic.pages["opportunities"].mine_cards
    assert mine["net"].isHidden() and mine["profitability"].isHidden()
    assert classic.pages["home"].cards["profit"].title.text() == d04.CASH_FLOW_7D
    assert classic.band.isVisibleTo(classic)


def _settings_window_tab(win):
    """Settings, Advanced view, the Window tab, shown."""
    settings = win.pages["settings"]
    win.go("settings")
    settings.set_view(1)
    tab = next(i for i in range(settings.tabs.count()) if settings.tabs.tabText(i) == "Window")
    settings.tabs.setCurrentIndex(tab)
    win.show()
    QApplication.processEvents()
    return settings


@pytest.mark.parametrize("cls", [MainWindow, ShellWindow])
def test_auction_house_shown_now_works_and_never_writes_home_market(qapp, tmp_path, cls):
    """Review P1-1: "Auction house shown now" is visible in Settings › Window
    in both windows; picking a house changes the market the pages show
    (shared.ctx, prefs "market"), never "My auction house" (home_market)."""
    w = build(tmp_path, cls, market="pve_horde")   # the data is pve_alliance: two houses
    try:
        _settings_window_tab(w)
        assert w.market.count() >= 2
        assert w.market.isVisible() and w.pages["settings"].isAncestorOf(w.market)
        shared, prefs = w.shared, w.shared.prefs
        home = prefs["home_market"]
        exported: list = []
        shared.sync.settings_changed = lambda *a: exported.append(a)
        before = shared.ctx.market
        other = next(i for i in range(w.market.count()) if w.market.itemData(i) != before)
        w.market.setCurrentIndex(other)
        QApplication.processEvents()
        assert shared.ctx.market == w.market.itemData(other) != before
        assert prefs["market"] == shared.ctx.market
        assert prefs["home_market"] == home and exported == []
        if cls is ShellWindow:
            assert w.market_chip.text() == shared.ctx.name
            w.go("today/today")
            w.market_chip.click()                # the chip finds the setting
            QApplication.processEvents()
            assert w.route.startswith("settings/") and w.market.isVisible()
            assert prefs["home_market"] == home
    finally:
        dispose(w)


@pytest.mark.parametrize("cls,target", [(MainWindow, host.NEW), (ShellWindow, host.CLASSIC)])
def test_the_switch_warns_about_unsaved_settings(qapp, tmp_path, monkeypatch, cls, target):
    """Review P2-4: Settings edits not saved are lost by the restart: the
    switch says so first and Cancel keeps them."""
    w = build(tmp_path, cls)
    try:
        assert "not saved yet are lost" in host.SWITCH_TIP[target]
        assert host.switch_tip(target) == host.SWITCH_TIP[target]   # off preview
        assert "not saved yet are lost" in host.SWITCH_TIP_PREVIEW[target]
        settings = w.pages["settings"]
        w.go("settings")
        settled(w)
        box = settings.fields["wowhead_seconds"]
        box.setValue(box.value() + 7)
        assert w.unsaved_settings()
        called, warned, asked = [], [], []
        w.shared.actions["switch_shell"] = lambda t: called.append(t) or True
        answer = {"value": QMessageBox.Cancel}
        monkeypatch.setattr(QMessageBox, "warning", staticmethod(
            lambda *a, **k: (warned.append(a[2]), answer["value"])[1]))
        monkeypatch.setattr(QMessageBox, "question", staticmethod(
            lambda *a, **k: (asked.append(a[1]), QMessageBox.Yes)[1]))
        assert w.switch_layout(target) is False and called == []
        assert warned == [host.UNSAVED_SETTINGS_TEXT] and asked == []
        assert w.unsaved_settings()                    # the edit is still there
        answer["value"] = QMessageBox.Yes
        assert w.switch_layout(target) is True and called == [target]
        settings.draft_guard.clean()
        assert not w.unsaved_settings()
        assert w.switch_layout(target) is True and asked == [host.SWITCH_TEXT[target]]
    finally:
        dispose(w)


def test_the_quit_check_says_switch_during_a_switch(qapp, tmp_path, monkeypatch):
    """Review P3-1: the dialog of a list change not sent names the switch."""
    w = build(tmp_path, MainWindow)
    try:
        shared = w.shared
        monkeypatch.setattr(shared.sync, "flush", lambda *_a, **_k: ["Lists not sent (test)."])
        seen: list = []
        monkeypatch.setattr(QMessageBox, "warning", staticmethod(
            lambda _p, title, text, *_a: (seen.append((title, text)), QMessageBox.Cancel)[1]))
        restarted: list = []
        assert host.switch_shell(shared, shared.prefs, host.NEW,
                                 lambda: restarted.append(1)) is False
        assert restarted == [] and shared.prefs[host.PREF] == host.CLASSIC
        assert seen[-1][0] == "Switch the layout" and seen[-1][1].endswith("Switch anyway?")
        assert shared.quit_check(w) is False
        assert seen[-1][0] == "Quit Auction Forever" and seen[-1][1].endswith("Quit anyway?")
    finally:
        dispose(w)


def test_a_good_start_of_the_new_window_clears_the_old_failure(qapp, tmp_path):
    """Review P3-2: ui_shell_fallback keeps only the reason of the last start."""
    data = make_db(tmp_path)
    prefs = Prefs(tmp_path / "prefs.json")
    prefs["ui_shell"] = "new"
    prefs[host.FALLBACK_PREF] = "RuntimeError: an old failure"
    prefs.values[buylist.PREF_KEY] = True
    shared = Shared(data.db_path, prefs)
    shared.actions.update({"config": lambda: Config(client_id="i", client_secret="s"),
                           "interval": lambda: 15, "progress": lambda: None})
    win, reason = gui_app.make_window(shared, prefs)
    try:
        assert type(win) is ShellWindow and reason == ""
        assert prefs[host.FALLBACK_PREF] == "" and prefs[host.PREF] == host.NEW
    finally:
        dispose(win)


# == advisor condition 4 =========================================================================
def test_switching_does_not_duplicate_timers_or_connections(qapp, tmp_path):
    """Per process (a switch is a restart), each window runs the same timers
    and connections; a window replaced leaves none behind."""
    classic = build(tmp_path / "a", MainWindow)
    settled(classic)
    before = census(classic)
    dispose(classic)
    new = build(tmp_path / "b")
    settled(new)
    after = census(new)
    assert after == before
    assert own_timers(new) == own_timers_expected()
    dispose(new)


def own_timers(window) -> list[int]:
    return sorted(t.interval() for t in window.findChildren(QTimer, options=FIND_DIRECT)
                  if t.isActive() and not t.isSingleShot())


def own_timers_expected() -> list[int]:
    """The window's own: status (30 s), tasks (0.5 s), data light, addon versions."""
    from auction_forever import freshness
    return sorted([30_000, 500, int(freshness.LIGHT_REFRESH_SECONDS * 1000),
                   MainWindow._addon_check_ms()])


# -- the whole app (run_gui) with the background jobs recorded ---------------------------------
class Recorder:
    """Fakes of the scheduler, the job runners and the job processes: every
    start and stop is recorded with the order of events."""

    def __init__(self):
        self.events: list[str] = []
        self.made = {"scheduler": 0, "runner": 0, "job": 0}
        rec = self

        class Scheduler:
            def __init__(self, *_a, **_k):
                rec.made["scheduler"] += 1
                self.last_status, self.last_result, self.on_status = "", None, None

            def start(self):
                rec.events.append("scheduler start")

            def stop(self):
                rec.events.append("scheduler stop")

            def run_now(self):
                rec.events.append("download")

            def progress_snapshot(self):
                return None

            def reload(self, *_a):
                pass

            def locked(self, _report):
                return contextlib.nullcontext()

        class Runner:
            def __init__(self, name, *_a, **_k):
                rec.made["runner"] += 1
                self.name = name

            def start(self):
                rec.events.append(f"{self.name} start")

            def stop(self):
                rec.events.append(f"{self.name} stop")

            def request(self):
                pass

            def pending(self):
                return False

            def is_running(self):
                return False

        class JobProcess:
            def __init__(self, name, *_a, **_k):
                rec.made["job"] += 1
                self.name = name

            def stop(self):
                rec.events.append(f"{self.name} process stop")

        class Tray(QSystemTrayIcon):
            made: list = []

            @staticmethod
            def isSystemTrayAvailable():   # noqa: N802 - Qt name
                return True

            def __init__(self, *a):
                super().__init__(*a)
                Tray.made.append(self)
                self.menu = None

            def setContextMenu(self, menu):   # noqa: N802 - Qt name
                self.menu = menu    # kept alive with the tray (run_gui returns in tests)
                super().setContextMenu(menu)

        self.Scheduler, self.Runner, self.JobProcess, self.Tray = \
            Scheduler, Runner, JobProcess, Tray


def make_base(base: Path, **prefs) -> Path:
    (base / "data").mkdir(parents=True, exist_ok=True)
    addons = base / "wow" / "AddOns"
    addons.mkdir(parents=True, exist_ok=True)
    (base / "config.json").write_text(json.dumps({
        "client_id": "fake-id", "client_secret": "fake-secret", "region": "eu",
        "data_dir": "data", "wow_addons_path": str(addons)}), encoding="utf-8")
    HistoryDB(base / "data" / "history.db").close()
    values = {buylist.PREF_KEY: True, "setup_done": True, **prefs}
    (settings_paths.prefs_path(base)).write_text(json.dumps(values), encoding="utf-8")
    return base


def run_app(base: Path, monkeypatch, drive, classic: bool = False) -> dict:
    """One process of the app: run_gui with the background faked; drive(win,
    rec) runs instead of the event loop. Returns what was seen."""
    from PySide6.QtCore import QProcess
    from auction_forever import app as app_module
    rec = Recorder()
    monkeypatch.setattr(gui_app, "Scheduler", rec.Scheduler)
    monkeypatch.setattr(gui_app, "Runner", rec.Runner)
    monkeypatch.setattr(gui_app, "JobProcess", rec.JobProcess)
    monkeypatch.setattr(gui_app, "QSystemTrayIcon", rec.Tray)
    # Not the theme: a global restyle of the test process's QApplication reaches
    # widgets left by other test files and crashes Qt (also without this window);
    # test_theme_toggle_with_the_new_window covers the theme in its own process.
    monkeypatch.setattr(gui_app, "apply_theme", lambda *_a: None)
    started: list = []
    monkeypatch.setattr(QProcess, "startDetached", lambda *a: (
        rec.events.append("restart"), started.append(a))[1] is None)
    made: list = []
    real = gui_app.make_window
    monkeypatch.setattr(gui_app, "make_window",
                        lambda *a: made.append(real(*a)) or made[-1])
    seen: dict = {"rec": rec, "started": started}

    def loop(_self=None):
        win = made[-1][0]
        wait(lambda: not win.shared.busy("Preparing the database"))
        seen["window"] = win
        seen["fallback"] = made[-1][1]
        seen["result"] = drive(win, rec, seen)
        return 0

    monkeypatch.setattr(QApplication, "exec", loop)
    handlers = list(logging.getLogger("auction_forever").handlers)
    qapp = QApplication.instance()
    try:
        seen["code"] = gui_app.run_gui(base, base / "config.json", app_module.load_valid_config,
                                       lambda _p: None, classic=classic)
    finally:
        logging.getLogger("auction_forever").handlers = handlers
        qapp.setQuitOnLastWindowClosed(True)
        win = seen.get("window")
        for tray in rec.Tray.made:
            tray.hide()
            menu = tray.menu
            shiboken6.delete(tray)
            if menu is not None:
                shiboken6.delete(menu)
        if win is not None:
            seen["alive_after"] = shiboken6.isValid(win)
            dispose(win)
    return seen


def app_census(win, rec, seen) -> dict:
    tray = rec.Tray.made[-1]
    return {**census(win), "made": dict(rec.made),
            "events": list(rec.events),
            "tray_menu": [a.text() for a in tray.contextMenu().actions() if a.text()],
            "tray_activated": tray.receivers(SIGNAL(
                "activated(QSystemTrayIcon::ActivationReason)")),
            "tray_message": tray.receivers(SIGNAL("messageClicked()")),
            "windows": [w for w in QApplication.topLevelWidgets()
                        if isinstance(w, MainWindow) and shiboken6.isValid(w)
                        and w.isVisible()]}


def test_the_switch_restarts_once_without_duplicating_jobs_or_tray(qapp, tmp_path, monkeypatch):
    """Classic -> new -> classic through run_gui: one scheduler, three job
    runners and three job processes per process, the same window timers and
    connections, one tray connection each; the old process stops its
    downloads and imports BEFORE the new one starts; --classic is dropped."""
    base = make_base(tmp_path / "app")
    monkeypatch.setattr("sys.argv", ["auction-forever", "--classic", "--config", "c.json"])

    def switch_to(target):
        def drive(win, rec, seen):
            seen["census"] = app_census(win, rec, seen)
            assert win.shared.actions["switch_shell"](target) is True
            return None
        return drive

    first = run_app(base, monkeypatch, switch_to(host.NEW))
    assert type(first["window"]) is MainWindow
    second = run_app(base, monkeypatch, switch_to(host.CLASSIC))
    assert type(second["window"]) is ShellWindow
    third = run_app(base, monkeypatch, lambda w, r, s: app_census(w, r, s))
    assert type(third["window"]) is MainWindow
    one, two, three = first["census"], second["census"], third["result"]
    for c in (one, two, three):
        assert c["made"] == {"scheduler": 1, "runner": 3, "job": 3}
        assert c["tray_activated"] == 1 and c["tray_message"] == 1
        assert len(c["windows"]) == 1          # never two windows at once
    for key in ("timers", "receivers", "heartbeat", "actions"):
        assert one[key] == two[key] == three[key], key
    # the classic window's switch is in the tray menu (and Settings), not its top bar
    assert one["tray_menu"][-2:] == [host.SWITCH_TEXT[host.NEW], "Quit"]
    assert "Open classic interface" not in one["tray_menu"]
    assert two["tray_menu"] == one["tray_menu"][:-2] + ["Open classic interface", "Quit"]
    assert three["tray_menu"] == one["tray_menu"]
    for run in (first, second):
        events = run["rec"].events
        assert events.count("restart") == 1
        stops = [i for i, e in enumerate(events) if e.endswith(" stop")]
        assert stops and max(stops) < events.index("restart")   # stopped before the restart
        assert events.index("restart") == len(events) - 1
        (exe, args), = run["started"]
        assert "--classic" not in args and args[-2:] == ["--config", "c.json"]
    prefs = Prefs(settings_paths.prefs_path(base))
    assert prefs[host.PREF] == host.CLASSIC and prefs[host.FALLBACK_PREF] == ""


def test_classic_flag_forces_the_classic_window(qapp, tmp_path, monkeypatch):
    base = make_base(tmp_path / "app", ui_shell="new")
    seen = run_app(base, monkeypatch, lambda w, r, s: None, classic=True)
    assert type(seen["window"]) is MainWindow
    assert Prefs(settings_paths.prefs_path(base))[host.PREF] == host.NEW   # choice kept
    from auction_forever import app as app_module
    got = []
    monkeypatch.setattr(app_module, "run_window", lambda b, c, classic=False: got.append(
        classic) or 0)
    monkeypatch.setattr(app_module, "setup_logging", lambda _b: None)
    assert app_module.main(["--classic"]) == 0 and got == [True]
    assert app_module.main([]) == 0 and got == [True, False]
    assert host.shell_choice({"ui_shell": "new"}, True) == host.CLASSIC
    assert host.shell_choice({"ui_shell": "new"}) == host.NEW
    assert host.shell_choice({"ui_shell": "anything"}) == host.CLASSIC
    assert gui_app.restart_command(["--classic", "--x"]) == ["-m", "auction_forever", "--x"]


def test_new_window_fails_at_start_the_classic_opens(qapp, tmp_path, monkeypatch):
    """Emergency rollback (plan 25 §5): the classic window, the reason logged
    and kept, the choice back to classic, said once; nothing of the broken
    window is left running and the B1 notice is shown once, by the classic."""
    def broken(self):
        raise RuntimeError("shell test failure")

    monkeypatch.setattr(ShellWindow, "_apply_d04", broken)
    base = make_base(tmp_path / "app", ui_shell="new")
    prefs_file = settings_paths.prefs_path(base)
    values = json.loads(prefs_file.read_text())
    values[buylist.PREF_KEY] = False        # the B1 notice is still due
    prefs_file.write_text(json.dumps(values))
    boxes: list = []
    real_open = QMessageBox.open
    monkeypatch.setattr(QMessageBox, "open", lambda self: (boxes.append(self.text()),
                                                           real_open(self))[1])

    # Review P2-2: the page loads the broken window started end in the pool
    # after it was deleted; none may touch it (PySide reports an error raised
    # in a callback through sys.excepthook, Qt its warnings to the handler).
    errors: list = []
    monkeypatch.setattr(sys, "excepthook",
                        lambda kind, value, tb: errors.append(f"{kind.__name__}: {value}"))
    previous = qInstallMessageHandler(
        lambda _mode, _ctx, text: errors.append(text) if "deleted" in text else None)

    def drive(win, rec, seen):
        wait(lambda: len(boxes) >= 2)
        QApplication.processEvents()
        seen["census"] = app_census(win, rec, seen)
        seen["log"] = list(win.shared.log_lines)
        settled(win)
        end = time.time() + 3          # every load of both windows has ended
        while time.time() < end:
            QApplication.processEvents()
            time.sleep(0.02)
        return None

    try:
        seen = run_app(base, monkeypatch, drive)
    finally:
        qInstallMessageHandler(previous)
    assert errors == []
    win = seen["window"]
    assert type(win) is MainWindow and win.shared.window is win
    assert seen["fallback"] == "RuntimeError: shell test failure"
    prefs = Prefs(prefs_file)
    assert prefs[host.PREF] == host.CLASSIC
    assert prefs[host.FALLBACK_PREF] == "RuntimeError: shell test failure"
    assert any("new layout failed to start" in line for line in seen["log"])
    fallback = [t for t in boxes if "could not open" in t]
    b1 = [t for t in boxes if t == buylist.NOTICE_TEXT]
    assert len(fallback) == 1 and "shell test failure" in fallback[0]
    assert len(b1) == 1 and prefs[buylist.PREF_KEY] is True
    assert len(seen["census"]["windows"]) == 1
    # the same timers and connections as a classic start
    clean = run_app(make_base(tmp_path / "clean"), monkeypatch,
                    lambda w, r, s: app_census(w, r, s))["result"]
    for key in ("timers", "receivers", "actions", "made", "tray_activated", "tray_message"):
        assert seen["census"][key] == clean[key], key


def test_fallback_when_the_build_fails_inside_the_classic_part(qapp, tmp_path, monkeypatch):
    """A failure while the sidebar is built (before any timer starts)."""
    monkeypatch.setattr(ShellWindow, "_sidebar", lambda self: 1 / 0)
    data = make_db(tmp_path)
    prefs = Prefs(tmp_path / "prefs.json")
    prefs["ui_shell"] = "new"
    prefs.values[buylist.PREF_KEY] = True
    shared = Shared(data.db_path, prefs)
    shared.actions.update({"config": lambda: Config(client_id="i", client_secret="s"),
                           "interval": lambda: 15, "progress": lambda: None})
    win, reason = gui_app.make_window(shared, prefs)
    try:
        assert type(win) is MainWindow and shared.window is win
        assert reason.startswith("ZeroDivisionError") and prefs["ui_shell"] == "classic"
    finally:
        dispose(win)


# -- pending changes, economic decisions and needless exports ---------------------------------
HOME = "pve_horde"


@pytest.fixture
def fixed_clock(monkeypatch):
    """time.time() fixed (the Data.lua of two runs can be compared byte for byte)."""
    now = 1_797_700_000.0
    real_gmtime, real_strftime = time.gmtime, time.strftime
    monkeypatch.setattr(time, "time", lambda: now)
    monkeypatch.setattr(time, "localtime", lambda secs=None: real_gmtime(
        now if secs is None else secs))
    monkeypatch.setattr(time, "strftime", lambda fmt, t=None: real_strftime(
        fmt, real_gmtime(now) if t is None else t))
    from auction_forever import tuning
    tuning.apply({})
    yield now
    tuning.apply({})


def export_env(root: Path):
    """A fictitious installation with statistics and an AddOns folder."""
    from test_export_reference import seed
    root.mkdir(parents=True)
    db = HistoryDB(root / "history.db")
    seed(db.conn)
    addons = root / "_forever_" / "Interface" / "AddOns"
    addons.mkdir(parents=True)
    from auction_forever import broker_export as be
    env = NS(db=db, conn=db.conn, path=db.path, folder=addons / be.DATA_ADDON, root=root)
    prefs_file = root / "prefs.json"
    prefs_file.write_text(json.dumps({"home_market": HOME, "flip_budget": 30000,
                                      "flip_budget_hours": 8, buylist.PREF_KEY: True}))
    prefs = Prefs(prefs_file)
    from test_integrity_app import REGION
    shared = Shared(env.path, prefs, region=REGION)
    cfg = Config(region=REGION, client_id="id", client_secret="secret",
                 wow_addons_path=str(env.folder.parent))
    shared.actions.update({"config": lambda: cfg, "save_config": lambda c: "",
                           "interval": lambda: 15, "progress": lambda: None})
    return env, shared, prefs


def open_window(cls, shared, env):
    win = cls(shared)
    win.go("settings")                                   # the page loads the settings
    settings = win.pages["settings"]
    wait(lambda: settings._broker_folder() == env.folder)
    return win


def lists(env) -> dict:
    conn = sqlite3.connect(env.path)
    try:
        dbfiles.attach_all(conn, env.path)
        out = {}
        for table in LIST_TABLES:
            try:
                out[table] = [list(r) for r in conn.execute(f"SELECT * FROM {table} ORDER BY 1")]
            except sqlite3.OperationalError:
                out[table] = None
        out["publications"] = conn.execute("SELECT COUNT(*) FROM sync_publish_log").fetchone()[0]
        return out
    finally:
        conn.close()


def decisions(prefs, env) -> dict:
    """The economic decisions a switch must not change."""
    return {"prefs": {k: prefs[k] for k in ("flip_budget", "flip_budget_hours", "home_market",
                                            "market")},
            "lists": {k: v for k, v in lists(env).items() if k != "publications"},
            "locked": autoflip_lock.LOCKED}


def lua(env):
    path = env.folder / "Data.lua"
    return path.read_bytes() if path.exists() else None


@pytest.mark.parametrize("how", ["classic quit", "switch from classic", "switch from new"])
def test_a_pending_list_change_is_exported_as_at_quit(qapp, tmp_path, monkeypatch, fixed_clock,
                                                      how):
    """The change still waiting to be sent when the switch is pressed is
    written by the quit check, exactly as at a normal quit: the same Data.lua
    bytes, list sync state and publications (reference: tests/data/
    shell_switch_export.json, recorded from the classic quit)."""
    monkeypatch.setattr(listsync, "DELAY_SECONDS", 3600.0)   # still pending at the switch
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *_a, **_k: QMessageBox.Yes))
    env, shared, prefs = export_env(tmp_path / "env")
    win = open_window(ShellWindow if how == "switch from new" else MainWindow, shared, env)
    try:
        assert lua(env) is None
        shared.queue_to_sell(2449, "", None, market=HOME)
        shared.store.late.wait(10)
        assert shared.sync.dirty and lua(env) is None          # pending, not sent yet
        before = decisions(prefs, env)
        restarted: list = []
        if how == "classic quit":
            assert shared.quit_check(win) is True
        else:
            target = host.NEW if how == "switch from classic" else host.CLASSIC
            assert host.switch_shell(shared, prefs, target, lambda: restarted.append(1))
            assert restarted == [1] and prefs[host.PREF] == target
        wait(lambda: not shared.tasks)
        raw = lua(env)
        assert raw is not None and not shared.sync.dirty
        from test_integrity_app import lua_block
        assert "itemID = 2449" in lua_block(env.folder, "sellQueue")   # the change is in it
        result = {"data_lua_sha256": hashlib.sha256(raw).hexdigest(),
                  "listsync": listsync.read_state(env.path),
                  "publications": lists(env)["publications"]}
        after = decisions(prefs, env)
        assert after == before                     # the switch changes no decision
    finally:
        dispose(win)
        env.db.close()
    ref = Path(__file__).resolve().parent / "data" / "shell_switch_export.json"
    if os.environ.get("AF_UPDATE_SHELL_REFERENCE") == "1" and how == "classic quit":
        ref.write_text(json.dumps(result, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    assert json.loads(ref.read_text(encoding="utf-8")) == json.loads(json.dumps(result))


@pytest.mark.parametrize("cls", [MainWindow, ShellWindow])
def test_a_switch_with_nothing_pending_writes_nothing(qapp, tmp_path, monkeypatch, fixed_clock,
                                                     cls):
    env, shared, prefs = export_env(tmp_path / "env")
    win = open_window(cls, shared, env)
    try:
        before = (lua(env), lists(env), decisions(prefs, env))
        restarted: list = []
        target = host.CLASSIC if cls is ShellWindow else host.NEW
        assert host.switch_shell(shared, prefs, target, lambda: restarted.append(1))
        wait(lambda: not shared.tasks)
        assert restarted == [1]
        assert (lua(env), lists(env), decisions(prefs, env)) == before
        assert lua(env) is None and not (env.folder / "Data.lua").exists()
    finally:
        dispose(win)
        env.db.close()


def test_a_switch_the_quit_check_stops_changes_nothing(qapp, tmp_path, monkeypatch):
    """Quit check says stay (a write failed and the player chose Cancel): no
    restart and the choice is not saved."""
    env, shared, prefs = export_env(tmp_path / "env")
    try:
        monkeypatch.setattr(shared, "quit_check", lambda _w=None, **_k: False)
        restarted: list = []
        assert host.switch_shell(shared, prefs, host.NEW, lambda: restarted.append(1)) is False
        assert restarted == [] and prefs[host.PREF] == host.CLASSIC
        with pytest.raises(ValueError):
            host.switch_shell(shared, prefs, "other", lambda: None)
    finally:
        shared.heartbeat.stop()
        env.db.close()


def test_the_new_window_changes_no_economic_decision(qapp, tmp_path, fixed_clock, monkeypatch):
    """Every route of the new window visited, the developer tools on and off:
    the budget, the auction houses, the lists and the lock are as before, and
    nothing was exported (nor asked to be: an export the list sync would only
    start after its delay counts too)."""
    env, shared, prefs = export_env(tmp_path / "env")
    # The player's list, saved before this window opens. Saved through the
    # store it would ask the list sync for its own export DELAY_SECONDS later
    # (listsync.py): not a navigation, but it landed in the middle of the walk
    # whenever the walk took longer than that (a slower run, other tests first).
    shared.store.on_lists_saved, saved = (lambda: None), shared.store.on_lists_saved
    try:
        shared.store.add_shopping("eu", HOME, 2449, "", 3, 120, note="mine")
    finally:
        shared.store.on_lists_saved = saved
    asked: list[str] = []
    request = shared.sync.request
    monkeypatch.setattr(shared.sync, "request", lambda: (asked.append("request"), request())[1])
    from auction_forever import broker_export
    export = broker_export.export
    monkeypatch.setattr(broker_export, "export",
                        lambda *a, **k: (asked.append("export"), export(*a, **k))[1])
    before = decisions(prefs, env), lists(env)["publications"]
    assert shared.sync.pending() == []
    win = ShellWindow(shared)
    try:
        win.set_dev_tools(True)
        for rid in nav.NEW_ROUTES:
            win.go(rid)
            settled(win)
        win.set_dev_tools(False)
        win.market_chip.click()                 # the chip opens Settings, writes nothing
        assert win.route == "settings/preferences"
        assert (decisions(prefs, env), lists(env)["publications"]) == before
        assert lua(env) is None and autoflip_lock.LOCKED is True
        assert asked == [] and shared.sync.pending() == []
    finally:
        dispose(win)
        env.db.close()


# -- preferences ------------------------------------------------------------------------------
def test_preferences_stay_compatible_after_a_round_trip(qapp, tmp_path):
    """classic -> new -> classic: the classic window opens on its own last
    page, the new window on its own (or the classic one migrated), and a Lab
    route is never stored as "" nor opened without the developer tools."""
    data = make_db(tmp_path)
    prefs_file = tmp_path / "prefs.json"

    def start(cls):
        prefs = Prefs(prefs_file)
        prefs.values[buylist.PREF_KEY] = True
        shared = Shared(data.db_path, prefs)
        shared.actions.update({"config": lambda: Config(client_id="i", client_secret="s"),
                               "interval": lambda: 15, "progress": lambda: None})
        return cls(shared), prefs

    classic, prefs = start(MainWindow)
    classic.go("buy/watchlist")
    prefs.save()
    dispose(classic)
    new, prefs = start(ShellWindow)            # first start: the classic page, migrated
    assert new.route == nav.migrate_page_pref("buy/watchlist") == "market/watchlist"
    new.go("craft/shuffle")
    new.set_dev_tools(True)
    new.go("lab/profiling")
    prefs.save()
    saved = json.loads(prefs_file.read_text())
    assert saved["page"] == "buy/watchlist" and saved[host.PAGE_PREF] == "lab/profiling"
    dispose(new)
    classic, prefs = start(MainWindow)          # the classic window: its own page
    assert classic.current_sub == "buy/watchlist"
    dispose(classic)
    raw = json.loads(prefs_file.read_text())
    raw[host.DEV_TOOLS_PREF] = False            # developer tools off: never Lab, never ""
    prefs_file.write_text(json.dumps(raw))
    new, prefs = start(ShellWindow)
    assert new.route == "market/watchlist"     # Lab not shown: the classic page migrated
    new.show_item(2589)
    prefs.save()
    stored = json.loads(prefs_file.read_text())[host.PAGE_PREF]
    assert stored == "market/watchlist"         # a shown route: never "", never Lab
    new.go("results/gold")
    prefs.save()
    assert json.loads(prefs_file.read_text())[host.PAGE_PREF] == "results/gold"
    dispose(new)
    for value in ("", "lab", "lab/accuracy", "results/accuracy", "validation"):
        assert nav.migrate_page_pref(value, False) == ""
    # an old version ignores the new keys; the classic window never reads them
    assert {host.PREF, host.PAGE_PREF, host.DEV_TOOLS_PREF, host.FALLBACK_PREF} <= set(
        Prefs(prefs_file).values)


def test_item_sheet_is_never_the_start_page(qapp, tmp_path):
    w = build(tmp_path, ShellWindow, shell_page="item", page="item")
    try:
        assert w.route == "today/today"
    finally:
        dispose(w)


# -- preview ----------------------------------------------------------------------------------
def test_preview_stays_on_across_the_switch(tmp_path, monkeypatch):
    """The restart keeps --preview <folder> (and drops --classic); the new
    window gets the preview band and its disabled buttons like the classic."""
    copy = tmp_path / "copy"
    (copy / "data").mkdir(parents=True)
    (copy / preview.MARKER).write_text("", encoding="utf-8")
    (copy / "config.json").write_text(json.dumps({"client_id": "x", "client_secret": "y",
                                                  "region": "eu", "data_dir": "data"}))
    monkeypatch.chdir(tmp_path)
    preview.activate(copy)
    try:
        assert gui_app.restart_command(["--classic", "--preview", str(copy)]) == \
            ["-m", "auction_forever", "--preview", str(copy)]
        QApplication.instance() or QApplication([])
        from auction_forever.gui import preview_ui
        from PySide6.QtWidgets import QAbstractButton, QLabel
        w = build(copy / "data", ShellWindow)
        try:
            preview_ui.apply(w)
            band = w.findChild(QLabel, "PreviewBand")
            assert band is not None and preview.BAND_TEXT in band.text()
            assert "[PREVIEW]" in w.windowTitle()
            for name in preview_ui.DISABLED_TILES:
                assert not getattr(w, name).isEnabled()
            assert w.shell_switch.isEnabled()          # the switch works in preview
            # delta review 24-12, P2-2: no "list changes ... are sent first" in preview
            for target in host.SHELLS:
                assert "sent first" not in host.switch_tip(target)
                assert "Nothing is sent to the addon in preview" in host.switch_tip(target)
            tips = [b.toolTip() for b in w.findChildren(QAbstractButton)]
            assert host.switch_tip(host.CLASSIC) in tips
            assert not [t for t in tips if "sent first" in t]
            assert w.shared.quit_check(w) is True      # nothing exported in preview
        finally:
            dispose(w)
    finally:
        preview._deactivate_for_tests()
        from auction_forever.gui import preview_ui
        preview_ui._unguard_dialogs_for_tests()


def _bar_texts(bar) -> list[str]:
    return [bar.tabText(i) for i in range(bar.count())]


def test_an_ampersand_in_a_tab_label_is_shown_not_taken_as_a_mnemonic(classic, window):
    """RC1 UX review 1, P3-2: QTabBar reads "&" as a keyboard mnemonic, so
    "Sync & health" showed as "Sync _health" (or "Sync  health" on Windows).
    The tab texts double it: Qt shows one "&", and the accessible name, which
    Qt takes from the text without mnemonics, is the label itself."""
    classic.go("data/synchealth")
    assert "Sync && health" in _bar_texts(classic.subnav)
    assert "Sync & health" not in _bar_texts(classic.subnav)
    window.go("settings/files")
    assert "Files && addons" in _bar_texts(window.subnav)
    window.go("help/formulas")
    assert "Formulas && methodology" in _bar_texts(window.subnav)
    for bar in (classic.subnav, window.subnav, window.hostbar):
        for text in _bar_texts(bar):   # never a single "&" left (a mnemonic)
            assert "&" not in text.replace("&&", "")
    assert nav.tab_text("Sync & health") == "Sync && health"
