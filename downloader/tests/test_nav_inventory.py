"""The table of routes (gui/nav.py, UX plan 25 §1.3 / N-01).

* The classic window's tree, derived from nav.py, is exactly today's.
* Inventory: every button, action, inner tab, shortcut and row menu entry
  found on the classic window has a home in the new tree (a route hosting its
  page, and its inner tab). The list is read from the widgets, not written
  by hand, and compared with a frozen golden list, tests/data/nav_inventory.json
  ((page, kind, inner tab, name) -> route): any element added, removed or no
  longer hosted by its route fails until the golden list is updated with a
  reviewed route for it (granularity: one element per page, kind, inner tab
  and name; a second element with the same name in the same place is the same
  entry). Dialogs opened from pages and context menus built on demand (other
  than the tables' row menus) are not walked.
* The new routes, the aliases and the migration of the "page" preference.

Skipped when PySide6 is not installed. Runs without a screen."""
import json
import os
import re
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)

from PySide6.QtGui import QAction, QShortcut  # noqa: E402
from PySide6.QtWidgets import (QAbstractButton, QApplication, QPushButton, QTabBar,  # noqa: E402
                               QTabWidget, QToolButton, QWidget)

from auction_forever.config import Config  # noqa: E402
from auction_forever.gui import main_window, nav  # noqa: E402
from auction_forever.gui.core import Shared  # noqa: E402
from auction_forever.gui.main_window import MainWindow  # noqa: E402
from auction_forever.gui.syncbuttons import SyncButton  # noqa: E402
from auction_forever.gui.widgets import DataTable  # noqa: E402
from auction_forever.prefs import Prefs  # noqa: E402
from test_gui import settle  # noqa: E402
from test_market import make_db  # noqa: E402

# Today's sidebar, copied from main_window.py at beec461 before it was derived
# from nav.py. The classic window must keep it exactly.
FROZEN_DESTINATIONS = (
    ("today", "\u2302   Today", (("today", "Today", "home", ()),)),
    ("sell", "$   Sell", (
        ("auctions", "My auctions", "myauctions", ()),
        ("bags", "In your bags", "portfolio", ("Holdings",)),
        ("queue", "Sell queue", "sellqueue", ()))),
    ("buy", "+   Buy", (
        ("flips", "Flips", "opportunities", ("Flips", "Vendor", "Between auction houses")),
        ("list", "Buy list", "portfolio", ("Buy list", "Purchases")),
        ("crafting", "Crafting", "crafting", ()),
        ("shuffle", "Crafting Shuffle", "shuffle", ()),
        ("watchlist", "Watchlist", "watchlist", ()))),
    ("results", "\u25ce   Results", (
        ("profit", "Profit", "portfolio", ("Profit by item", "Profit by day", "Paper trades")),
        ("gold", "Gold", "gold", ()),
        ("myflips", "My flips", "opportunities", ("My flips",)),
        ("accuracy", "App accuracy", "checks", ()))),
    ("explore", "\u25a6   Explore", (
        ("market", "Market", "market", ()),
        ("browser", "Auction browser", "auctions", ()))),
)
FROZEN_FOOTER = (
    ("data", "\u2261   Data & health", (
        ("downloads", "Downloads", "downloads", ()),
        ("validation", "Validation Center", "validation", ()),
        ("synchealth", "Sync & health", "synchealth", ()),
        ("ingame", "In-game scans", "ingame", ()),
        ("log", "Log", "log", ()),
        ("database", "Database", "tools", ()))),
    ("settings", "\u2699   Settings", (("settings", "Settings", "settings", ()),)),
    ("help", "?   Help", (("methodology", "Formulas & methodology", "methodology", ()),)),
)
FROZEN_WINDOW_KEYS = ["Ctrl+F", "F5", "Ctrl+D", "Ctrl+E", "Alt+Left", "Ctrl+L", "F1", "Ctrl+Q",
                      "Ctrl+1", "Ctrl+2", "Ctrl+3", "Ctrl+4", "Ctrl+5", "Ctrl+6", "Ctrl+7",
                      "Ctrl+8"]

# Widgets that are not on a page all the time and have no home of their own.
# Each entry: (page key, element text) -> why. Keep it small.
ALLOWLIST: dict[tuple[str, str], str] = {}

# The sidebar's sync and addon tiles (window chrome, not a page): their new
# home, where their menu entries lead (plan 26 §5: Data > Status and the top
# bar signals; the addon versions in Settings > Files & addons).
GOLDEN = Path(__file__).resolve().parent / "data" / "nav_inventory.json"
# NAV_INVENTORY_UPDATE=1 rewrites the golden list from the window (a new
# element gets the route _home suggests): review every changed route.
UPDATE_ENV = "NAV_INVENTORY_UPDATE"

CHROME_HOMES = {"Download API": "data/status", "Import in-game": "data/status",
                "Scanner": "settings/files", "Price Broker": "settings/files"}


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(app, tmp_path):
    data = make_db(tmp_path)
    prefs = Prefs(tmp_path / "prefs.json")
    shared = Shared(data.db_path, prefs)
    cfg = Config(client_id="id", client_secret="secret")
    shared.actions.update({"config": lambda: cfg, "save_config": lambda c: "",
                           "interval": lambda: 15, "progress": lambda: None})
    w = MainWindow(shared)
    yield w
    w.close()


def _new_page(page: str) -> str:
    """The page that shows a classic page's elements in the new window: itself,
    or the new page that replaces it there (nav.REPLACED: Today, N-20; its
    elements and their new equivalents: tests/test_page_today.py)."""
    return nav.REPLACED.get(page, page)


# -- the classic tree is today's ------------------------------------------------
def test_classic_tree_is_unchanged():
    assert main_window.DESTINATIONS == FROZEN_DESTINATIONS
    assert main_window.FOOTER == FROZEN_FOOTER
    assert repr(main_window.DESTINATIONS + main_window.FOOTER) == \
        repr(FROZEN_DESTINATIONS + FROZEN_FOOTER)
    every = FROZEN_DESTINATIONS + FROZEN_FOOTER
    assert main_window.ALL_DESTINATIONS == every
    assert main_window.SUBS == {f"{d}/{k}": (d, k, label, page, tabs)
                                for d, _t, subs in every for k, label, page, tabs in subs}
    assert len(main_window.SUBS) == 23 and len(every) == 8
    assert [d.shortcut for d in nav.CLASSIC] == [f"Ctrl+{n}" for n in range(1, 9)]
    assert main_window.PAGE_KEYS == tuple(dict.fromkeys(
        page for _d, _t, subs in every for _k, _l, page, _tabs in subs))


def test_classic_window_shows_the_same_sidebar_and_keys(window):
    rows = [(window.nav.item(i).text(), window.nav.item(i).toolTip())
            for i in range(window.nav.count())]
    every = FROZEN_DESTINATIONS + FROZEN_FOOTER
    expected = [(t, f"Ctrl+{n}") for n, (_d, t, _s) in enumerate(every[:5], 1)]
    expected += [("APP", "")]
    expected += [(t, f"Ctrl+{n}") for n, (_d, t, _s) in enumerate(every[5:], 6)]
    assert rows == expected
    keys = [s.key().toString() for s in window.findChildren(QShortcut) if s.parent() is window]
    assert keys == FROZEN_WINDOW_KEYS
    for dest, _t, subs in every:   # each sub page opens with its label and tabs
        for key, label, page, tabs in subs:
            window.go(f"{dest}/{key}")
            shown = window.current_page()
            assert shown.key == page and shown.title_label.text() == label
            assert window.subnav.tabText(window.subnav.currentIndex()).startswith(nav.tab_text(label))


# -- the new tree ------------------------------------------------------------------
def test_new_tree_shape_and_no_collisions():
    keys = [d.key for d in nav.NEW]
    assert keys == ["today", "sell", "buy", "craft", "results", "market", "data", "settings",
                    "help", "lab"]
    assert [d.key for d in nav.NEW if d.dev_only] == ["lab"]
    ids = [f"{d.key}/{s.key}" for d in nav.NEW for s in d.subs]
    assert len(ids) == len(set(ids)) == len(nav.NEW_ROUTES)
    classic_ids = [f"{d.key}/{s.key}" for d in nav.CLASSIC for s in d.subs]
    assert len(classic_ids) == len(set(classic_ids)) == len(nav.CLASSIC_ROUTES) == 23
    for d in nav.NEW:
        labels = [s.label for s in d.subs]
        assert len(labels) == len(set(labels)), d.key
        assert any(s.visible for s in d.subs), d.key
    shortcuts = [d.shortcut for d in nav.NEW if d.shortcut]
    assert shortcuts == [f"Ctrl+{n}" for n in range(1, 9)] + ["F1"]
    assert len({d.label for d in nav.NEW}) == len(nav.NEW)
    # An id in both trees is the same sub page (same page shown first).
    for rid in set(nav.CLASSIC_ROUTES) & set(nav.NEW_ROUTES):
        assert rid not in nav.ROUTE_ALIASES, rid
        assert _new_page(nav.CLASSIC_ROUTES[rid].page) == nav.NEW_ROUTES[rid].page, rid
    # Anchors of a route name one tab each.
    for rid, sub in nav.NEW_ROUTES.items():
        names = [h.as_tab for h in sub.hosts if h.as_tab] + [t for h in sub.hosts for t in h.tabs]
        assert len({nav.anchor(n) for n in names}) == len(set(names)), rid


def test_every_new_route_hosts_existing_pages_and_tabs(window):
    for rid, sub in nav.NEW_ROUTES.items():
        assert sub.hosts, rid
        for host in sub.hosts:
            if host.page in nav.SHELL_PAGES:   # the new window's own pages (N-12)
                assert host.page not in window.pages and not host.tabs, rid
                continue
            assert host.page in window.pages, (rid, host.page)
            assert host.page not in nav.DETAIL_PAGES, rid
            inner = getattr(window.pages[host.page], "tabs", None)
            have = [inner.tabText(i) for i in range(inner.count())] if inner is not None else []
            for tab in host.tabs:
                assert tab in have, (rid, host.page, tab)
    # Every page of the window has a home: a new route or the item sheet.
    hosted = {h.page for s in nav.NEW_ROUTES.values() for h in s.hosts}
    # a classic page replaced in the new window (nav.REPLACED, N-20) is hosted
    # there as the page that replaces it
    assert set(window.pages) == ((hosted - set(nav.SHELL_PAGES)) | set(nav.DETAIL_PAGES)
                                 | set(nav.REPLACED))
    assert set(nav.REPLACED.values()) <= set(nav.SHELL_PAGES) & hosted


def test_every_classic_route_has_an_alias_or_the_same_route():
    for rid, sub in nav.CLASSIC_ROUTES.items():
        target = nav.ROUTE_ALIASES.get(rid, rid)
        route, _sep, tab = target.partition("#")
        assert route in nav.NEW_ROUTES, rid
        if tab:
            assert tab in nav.route_tabs(route), (rid, target)
        # The page shown there is the classic one, and its classic inner tabs
        # are all hosted by some new route.
        new = nav.NEW_ROUTES[route]
        assert _new_page(sub.page) in {h.page for h in new.hosts}, (rid, target)
        for tab_name in sub.tabs:
            assert any(h.page == sub.page and (not h.tabs or tab_name in h.tabs)
                       for s in nav.NEW_ROUTES.values() for h in s.hosts), (rid, tab_name)
    for d in nav.CLASSIC:   # a classic destination: an alias or a new destination
        assert d.key in nav.ROUTE_ALIASES or d.key in {n.key for n in nav.NEW}, d.key
    for key, target in nav.ROUTE_ALIASES.items():
        assert key not in nav.NEW_ROUTES, key
        assert nav.migrate_page_pref(target, dev_tools=True) == target, key


def test_migrate_page_pref():
    m = nav.migrate_page_pref
    assert m("buy/watchlist") == "market/watchlist"
    assert m("explore/browser") == "data/downloads#download-history"
    assert m("results/myflips") == "results/trades#my-flips"
    assert m("sell/queue") == "sell/queue"
    assert m("home") == "today/today"          # the default of prefs.py (a page key)
    assert m("market") == "market/items"       # a page key and a new destination
    assert m("explore") == "market/items"
    assert m("settings") == "settings/essentials"
    assert m("craft") == "craft/recipes"
    assert m("sell") == "sell/auctions"
    for nothing in ("", None, 3, "item", "nowhere", "buy/nowhere", "#x", "buy/nowhere#x"):
        assert m(nothing) == ""
    # an unknown anchor is dropped, the route is kept (review P3-4)
    assert m("market/items#nowhere") == "market/items"
    assert m("today/today#x") == "today/today"
    assert m("results/myflips#x") == "results/trades#my-flips"
    values = (set(nav.CLASSIC_ROUTES) | set(nav.NEW_ROUTES) | set(nav.ROUTE_ALIASES)
              | set(nav.ROUTE_ALIASES.values()) | {d.key for d in nav.CLASSIC + nav.NEW}
              | {h.page for s in nav.CLASSIC_ROUTES.values() for h in s.hosts}
              | {f"{r}#{a}" for r in nav.NEW_ROUTES for a in nav.route_tabs(r)}
              | {"", "item", "nowhere", "today/today#x"})
    for dev in (False, True):
        for value in values:
            once = m(value, dev_tools=dev)
            assert m(once, dev_tools=dev) == once, (value, dev)   # idempotent
            # never a route the window does not show (review P2-2)
            assert once == "" or nav.shown(once, dev), (value, dev, once)
            if dev and value and value not in ("item", "nowhere"):
                assert once.partition("#")[0] in nav.NEW_ROUTES, value
    # Classic values land on a route showing the same page (developer tools on,
    # so that App accuracy and the Validation Center reach Lab).
    for rid, sub in nav.CLASSIC_ROUTES.items():
        new = nav.NEW_ROUTES[m(rid, dev_tools=True).partition("#")[0]]
        assert _new_page(sub.page) in {h.page for h in new.hosts}, rid


def test_migration_never_lands_on_a_hidden_route():
    """Review P2-2: Sell > Positions is hidden (ECO-01) and Lab is shown only
    with the developer tools: a stored value never opens them."""
    m = nav.migrate_page_pref
    hidden = [r for r in nav.NEW_ROUTES if not nav.NEW_ROUTES[r].visible]
    assert hidden == ["sell/positions"]
    assert m("sell/positions") == m("sell/positions", dev_tools=True) == "sell/auctions"
    assert m("sell/positions#my-flips") == "sell/auctions"
    for value in ("checks", "results/accuracy", "validation", "data/validation", "lab",
                  "lab/accuracy", "lab/validation", "lab/profiling"):
        assert m(value) == "", value                       # the window's first page
        assert m(value, dev_tools=True).startswith("lab/"), value
    assert not nav.shown("lab/accuracy") and nav.shown("lab/accuracy", dev_tools=True)
    assert not nav.shown("sell/positions", dev_tools=True)
    assert nav.shown("data/downloads#download-history") and not nav.shown("nowhere/x")


def test_migration_does_not_touch_the_classic_window(window):
    # N-01 does not wire the migration: the classic window stores its own routes.
    window.go("buy/watchlist")
    assert window.shared.prefs.values["page"] == "buy/watchlist"


# -- inventory ---------------------------------------------------------------------
def _top_tab(page, widget) -> str | None:
    """The page's own inner tab holding a widget (None: outside the tabs)."""
    tabs = getattr(page, "tabs", None)
    if not isinstance(tabs, QTabWidget):
        return None
    w = widget
    while w is not None and w is not page:
        i = tabs.indexOf(w)
        if i >= 0:
            return tabs.tabText(i)
        w = w.parentWidget()
    return None


def _action_widget(action: QAction) -> QWidget | None:
    owner = action.parent()
    while owner is not None and not isinstance(owner, QWidget):
        owner = owner.parent()
    return owner


def _name(text: str, tip: str = "") -> str:
    return " ".join((text or tip or "").replace("&", "").split())


def inventory(window) -> list[tuple[str, str, str | None, str]]:
    """Every element of the classic pages: (page key, kind, inner tab, name),
    read from the widgets of the window after each sub page was shown."""
    for sid in main_window.SUBS:   # pages fill lazily: show each one
        window.go(sid)
        settle(window)
    window.show_item(2589)
    settle(window)
    found: list[tuple[str, str, str | None, str]] = []
    for key, page in window.pages.items():
        own_tabs = getattr(page, "tabs", None)
        for button in page.findChildren(QAbstractButton):
            if isinstance(button, (QPushButton, QToolButton)):
                found.append((key, type(button).__name__, _top_tab(page, button),
                              _name(button.text(), button.toolTip())))
                menu = button.menu()
                if menu is not None:
                    for action in menu.actions():
                        found.append((key, "QAction", _top_tab(page, button),
                                      _name(action.text())))
        for action in page.findChildren(QAction):
            owner = _action_widget(action)
            found.append((key, "QAction", _top_tab(page, owner) if owner else None,
                          _name(action.text(), action.toolTip())))
        for bar in page.findChildren(QTabBar):
            for i in range(bar.count()):
                text = bar.tabText(i)
                if own_tabs is not None and bar is own_tabs.tabBar():
                    found.append((key, "tab", text, _name(text)))
                else:   # a tab inside a tab: at home with the outer tab
                    found.append((key, "tab", _top_tab(page, bar), _name(text)))
        for shortcut in page.findChildren(QShortcut):
            owner = shortcut.parent()
            found.append((key, "QShortcut", _top_tab(page, owner) if isinstance(owner, QWidget)
                          else None, shortcut.key().toString()))
        for table in page.findChildren(DataTable):
            if not table.row_menu:
                continue
            seen = set()
            for row in table.rows()[:200]:
                for text, _fn in table.row_menu(row):
                    seen.add(_name(text))
            for text in sorted(seen):
                found.append((key, "row menu", _top_tab(page, table), text))
    return found


def _home(key: str, tab: str | None) -> str | None:
    """The new route where an element of a page (and inner tab) lives: a
    shown route first (a hidden one, like Sell > Positions, only when no
    shown route hosts it)."""
    if key in nav.DETAIL_PAGES:
        return "detail"
    hosting = [rid for rid, sub in nav.NEW_ROUTES.items() for host in sub.hosts
               if host.page == _new_page(key)
               and (tab is None or not host.tabs or tab in host.tabs)]
    shown = [rid for rid in hosting if nav.NEW_ROUTES[rid].visible]
    return (shown or hosting or [None])[0]


def _stable(text: str) -> str:
    """A name without the count some tabs show: "Listed now (3)" -> "Listed now"."""
    return re.sub(r"\s*\(\d+\)$", "", text)


def _key(element: tuple[str, str, str | None, str]) -> str:
    page, kind, tab, name = element
    return f"{page} | {kind} | {_stable(tab) if tab is not None else '-'} | {_stable(name)}"


def _hosts(route: str, page: str, tab: str | None) -> bool:
    """True when `route` shows `page` (and its inner tab `tab`)."""
    if route == "detail":
        return page in nav.DETAIL_PAGES
    sub = nav.NEW_ROUTES.get(route)
    return sub is not None and any(
        h.page == _new_page(page) and (tab is None or not h.tabs or tab in h.tabs)
        for h in sub.hosts)


def golden_problems(found, golden: dict[str, str]) -> list[str]:
    """What differs between the elements found on the window and the golden
    list (key -> route): new elements, elements gone, routes that do not host
    their element (any of them fails the test)."""
    named = {_key(f): f for f in found if f[3]}
    problems = [f"new element, add it to {GOLDEN.name} with its route: {k!r}"
                f" (suggested: {_home(*_split(named[k]))})"
                for k in sorted(set(named) - set(golden))]
    problems += [f"element gone, remove it from {GOLDEN.name}: {k!r}"
                 for k in sorted(set(golden) - set(named))]
    for k in sorted(set(golden) & set(named)):
        page, _kind, tab, _name = named[k]
        if not _hosts(golden[k], page, tab):
            problems.append(f"{k!r}: the route {golden[k]!r} does not show it")
    return problems


def _split(element) -> tuple[str, str | None]:
    return element[0], element[2]


def test_golden_list_catches_a_new_button_on_a_routed_page():
    """Review P2-1: a new button on a page (or tab) that already has a home
    fails until it is added to the golden list with a route."""
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))["elements"]
    found = [tuple(k.split(" | ")) for k in golden]
    found = [(p, kind, None if tab == "-" else tab, name) for p, kind, tab, name in found]
    assert golden_problems(found, golden) == []
    orphan = ("gold", "QPushButton", None, "Orphan action nobody routed")
    in_tab = ("portfolio", "QPushButton", "Holdings", "Orphan in tab")
    problems = golden_problems(found + [orphan, in_tab], golden)
    assert len(problems) == 2 and all("new element" in p for p in problems)
    assert "results/gold" in problems[0] + problems[1]
    # an element removed, and one whose route no longer shows it
    assert any("element gone" in p for p in golden_problems(found[1:], golden))
    ledger = "gold | tab | Ledger | Ledger"
    assert golden[ledger] == "results/gold"
    moved = dict(golden, **{ledger: "help/formulas"})
    assert golden_problems(found, moved) == [f"{ledger!r}: the route 'help/formulas' does not"
                                             " show it"]


def test_inventory_every_classic_element_has_a_home(window, capsys):
    found = inventory(window)
    named = [f for f in found if f[3]]
    unnamed = len(found) - len(named)
    missing, allowed, mapped = [], [], 0
    for key, kind, tab, name in named:
        if _home(key, tab) is not None:
            mapped += 1
        elif (key, name) in ALLOWLIST:
            allowed.append((key, name))
        else:
            missing.append((key, kind, tab, name))
    # The window's own chrome: its keys and the sidebar tiles.
    new_keys = set(nav.SHELL_KEYS) | {d.shortcut for d in nav.NEW if d.shortcut}
    chrome = 0
    for shortcut in window.findChildren(QShortcut):
        if shortcut.parent() is window:
            chrome += 1
            assert shortcut.key().toString() in new_keys, shortcut.key().toString()
    for tile in window.findChildren(SyncButton):
        title = tile.title.text()
        assert title in CHROME_HOMES and CHROME_HOMES[title] in nav.NEW_ROUTES, title
        chrome += 1 + len(tile.menu_actions)
    kinds: dict[str, int] = {}
    for f in named:
        kinds[f[1]] = kinds.get(f[1], 0) + 1
    with capsys.disabled():
        print(f"\nN-01 inventory: {len(named)} named elements on {len(window.pages)} pages"
              f" ({', '.join(f'{k} {n}' for k, n in sorted(kinds.items()))}),"
              f" mapped {mapped}, allowlisted {len(allowed)}, missing {len(missing)};"
              f" {unnamed} unnamed Qt internals; window chrome {chrome} (all mapped)")
    assert not missing, missing
    # The golden list (review P2-1): every element, one by one, with its route.
    current = {_key(f): _home(f[0], f[2]) for f in named}
    if os.environ.get(UPDATE_ENV):
        old = json.loads(GOLDEN.read_text(encoding="utf-8"))["elements"] \
            if GOLDEN.exists() else {}
        GOLDEN.parent.mkdir(exist_ok=True)
        GOLDEN.write_text(json.dumps({
            "note": "N-01 navigation inventory: (page | kind | inner tab | name) -> route of"
                    " the new tree. Frozen: a new, removed or re-homed element fails"
                    " tests/test_nav_inventory.py until this list is updated (run it with"
                    f" {UPDATE_ENV}=1 and review every route).",
            "elements": {k: old.get(k, v) for k, v in sorted(current.items())}},
            indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))["elements"]
    problems = golden_problems(found, golden)
    assert not problems, "\n".join(problems)
    # Not vacuous: every page was walked, with its tabs and row menus.
    assert {f[0] for f in named} == set(window.pages)
    assert kinds.get("row menu", 0) > 0 and kinds.get("tab", 0) > 30
    assert len(named) > 200
    for key, reason in ALLOWLIST.items():
        assert reason.strip(), key


def test_inventory_fails_for_a_page_or_tab_without_a_home(monkeypatch):
    """The check is real: drop a host and its elements have no home."""
    assert _home("gold", None) == "results/gold"
    assert _home("portfolio", "Paper trades") is not None
    routes = {rid: sub for rid, sub in nav.NEW_ROUTES.items() if sub.page != "gold"}
    monkeypatch.setattr(nav, "NEW_ROUTES", routes)
    assert _home("gold", None) is None
    trimmed = {rid: nav.Sub(sub.key, sub.label, tuple(
        nav.Host(h.page, tuple(t for t in h.tabs if t != "Paper trades") or ("Holdings",),
                 h.as_tab) if h.page == "portfolio" else h for h in sub.hosts))
        for rid, sub in routes.items()}
    monkeypatch.setattr(nav, "NEW_ROUTES", trimmed)
    assert _home("portfolio", "Paper trades") is None
