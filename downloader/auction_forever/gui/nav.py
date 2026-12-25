"""The single table of routes of the window (UX plan 25, §1.3 and §2.1).

Two trees live here:

* ``CLASSIC`` is the sidebar of today's window (8 destinations, 23 sub pages).
  ``main_window.DESTINATIONS``/``FOOTER`` are derived from it, unchanged.
* ``NEW`` is the tree of the new interface (Today, Sell, Buy, Craft, Results,
  Market, Data, Settings, Help, and Lab shown only with the developer tools).
  Until its own page exists, each new sub page *hosts* a page of today with
  the inner tabs it shows (§2.1). Nothing shows this tree yet (that is N-10).

A route is "dest/sub"; "dest/sub#anchor" also names an inner tab of the route
(the anchor is ``anchor(tab name)``, e.g. ``data/downloads#download-history``).
``ROUTE_ALIASES`` sends the classic routes that changed to their new route,
and ``migrate_page_pref`` turns the stored "page" preference (prefs.json)
into a new route that is shown. The last sub page of each destination
(``MainWindow.last_sub``) is kept in memory only, not stored: there is
nothing of it to migrate. This module is pure (no Qt): the classic window
does not call the migration.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace


def tab_text(label: str) -> str:
    """A label as the text of a tab or a menu item: Qt reads "&" there as a
    keyboard mnemonic ("Sync & health" showed as "Sync _health", or with the
    "&" gone on Windows), so it is doubled. No accessible name is set on the
    tabs: Qt gives screen readers the text without the mnemonic marks, so
    they read the label itself (RC1 UX review 1, P3-2)."""
    return label.replace("&", "&&")


@dataclass(frozen=True)
class Host:
    """A page of today shown in a sub page: its key, the inner tabs shown
    (empty: all of them) and, for a page added to another one, the name of the
    inner tab it is shown under."""
    page: str
    tabs: tuple[str, ...] = ()
    as_tab: str = ""


@dataclass(frozen=True)
class Sub:
    key: str
    label: str
    hosts: tuple[Host, ...]
    visible: bool = True     # False: not shown yet (waits for a decision or a PR)
    note: str = ""

    @property
    def page(self) -> str:
        """The page shown first (the only one in the classic tree)."""
        return self.hosts[0].page

    @property
    def tabs(self) -> tuple[str, ...]:
        return self.hosts[0].tabs


@dataclass(frozen=True)
class Dest:
    key: str
    label: str
    icon: str
    subs: tuple[Sub, ...]
    shortcut: str = ""
    app: bool = False        # under the "APP" title of the sidebar
    dev_only: bool = False   # shown only with Show developer tools (Lab)


def _sub(key: str, label: str, page: str, tabs: tuple[str, ...] = ()) -> Sub:
    return Sub(key, label, (Host(page, tabs),))


# -- the classic tree (today's window, 2.0) ------------------------------------
# Order, labels, icons and inner tabs are those of the sidebar of today: the
# classic window must stay exactly the same (tests/test_nav_inventory.py).
_CLASSIC: tuple[Dest, ...] = (
    Dest("today", "Today", "\u2302", (_sub("today", "Today", "home"),)),
    Dest("sell", "Sell", "$", (
        _sub("auctions", "My auctions", "myauctions"),
        _sub("bags", "In your bags", "portfolio", ("Holdings",)),
        _sub("queue", "Sell queue", "sellqueue"))),
    Dest("buy", "Buy", "+", (
        _sub("flips", "Flips", "opportunities", ("Flips", "Vendor", "Between auction houses")),
        _sub("list", "Buy list", "portfolio", ("Buy list", "Purchases")),
        _sub("crafting", "Crafting", "crafting"),
        _sub("shuffle", "Crafting Shuffle", "shuffle"),
        _sub("watchlist", "Watchlist", "watchlist"))),
    Dest("results", "Results", "\u25ce", (
        _sub("profit", "Profit", "portfolio", ("Profit by item", "Profit by day", "Paper trades")),
        _sub("gold", "Gold", "gold"),
        _sub("myflips", "My flips", "opportunities", ("My flips",)),
        _sub("accuracy", "App accuracy", "checks"))),
    Dest("explore", "Explore", "\u25a6", (
        _sub("market", "Market", "market"),
        _sub("browser", "Auction browser", "auctions"))),
    Dest("data", "Data & health", "\u2261", (
        _sub("downloads", "Downloads", "downloads"),
        _sub("validation", "Validation Center", "validation"),
        _sub("synchealth", "Sync & health", "synchealth"),
        _sub("ingame", "In-game scans", "ingame"),
        _sub("log", "Log", "log"),
        _sub("database", "Database", "tools")), app=True),
    Dest("settings", "Settings", "\u2699", (_sub("settings", "Settings", "settings"),), app=True),
    Dest("help", "Help", "?", (_sub("methodology", "Formulas & methodology", "methodology"),),
         app=True),
)
# Ctrl+1 ... Ctrl+8 open the destinations, in the order of the sidebar.
CLASSIC: tuple[Dest, ...] = tuple(replace(d, shortcut=f"Ctrl+{n}")
                                  for n, d in enumerate(_CLASSIC, 1))


def classic_tuples() -> tuple[tuple, tuple]:
    """``(DESTINATIONS, FOOTER)`` of main_window: (key, "icon   label",
    ((sub key, label, page key, inner tabs), ...))."""
    def row(d: Dest) -> tuple:
        return (d.key, f"{d.icon}   {d.label}",
                tuple((s.key, s.label, s.page, s.tabs) for s in d.subs))
    return (tuple(row(d) for d in CLASSIC if not d.app),
            tuple(row(d) for d in CLASSIC if d.app))


# -- the new tree (plan 25 §1.1, provisional hosts of §2.1) --------------------
_PROFIT = ("Profit by item", "Profit by day")
NEW: tuple[Dest, ...] = (
    Dest("today", "Today", "\u2302", (
        Sub("today", "Today", (Host("today"),), note="page_today (N-20)"),), "Ctrl+1"),
    Dest("sell", "Sell", "$", (
        Sub("auctions", "My auctions", (Host("myauctions"),),
            note="My results and Selling results go to Results > Trades in N-31"),
        Sub("inventory", "Inventory", (Host("portfolio", ("Holdings",)),), note="N-22"),
        Sub("positions", "Positions", (Host("opportunities", ("My flips",)),), visible=False,
            note="hidden until ECO-01 and the PO's go-ahead (UX-PO-02)"),
        Sub("queue", "Sell queue", (Host("sellqueue"),), note="v2 from N-21")), "Ctrl+2"),
    Dest("buy", "Buy", "+", (
        Sub("flips", "Flips", (Host("opportunities", ("Flips", "Vendor", "Between auction houses")),),
            note="N-23"),
        # "Buy list" holds the "Your buy list" and "Prepared for addon" tabs.
        Sub("shopping", "Shopping list", (Host("portfolio", ("Buy list", "Purchases")),),
            note="N-24")), "Ctrl+3"),
    Dest("craft", "Craft", "\u2692", (
        Sub("recipes", "Recipes", (Host("crafting", ("Selected recipe",)),), note="N-30"),
        Sub("shuffle", "Shuffle", (Host("shuffle"),), note="N-30"),
        Sub("list", "Craft list", (Host("crafting", ("Craft list",)),), note="N-30")), "Ctrl+4"),
    Dest("results", "Results", "\u25ce", (
        Sub("overview", "Overview", (Host("portfolio", _PROFIT + ("Paper trades",)),),
            note="Period and cards as today; N-31"),
        Sub("trades", "Trades", (Host("opportunities", ("My flips",)),
                                 Host("portfolio", ("Paper trades",), as_tab="Paper trades")),
            note="N-31"),
        Sub("profit", "Profit", (Host("portfolio", _PROFIT),), note="N-31 / N-44"),
        Sub("gold", "Gold ledger", (Host("gold"),))), "Ctrl+5"),
    Dest("market", "Market", "\u25a6", (
        Sub("items", "Items", (Host("market"),), note="N-32"),
        Sub("watchlist", "Watchlist", (Host("watchlist"),), note="N-32")), "Ctrl+6"),
    Dest("data", "Data", "\u2261", (
        Sub("status", "Status", (Host("status"),), note="N-12: game → app → game"),
        Sub("downloads", "Downloads", (Host("downloads"),
                                       Host("auctions", as_tab="Download history")), note="N-32"),
        Sub("ingame", "In-game scans", (Host("ingame"),)),
        Sub("addonsync", "Addon sync", (Host("synchealth"),), note="N-12"),
        Sub("log", "Log", (Host("log"),)),
        Sub("maintenance", "Maintenance", (Host("tools"),))), "Ctrl+7", app=True),
    Dest("settings", "Settings", "\u2699", (
        Sub("essentials", "Essentials", (Host("settings"),), note="N-33"),
        Sub("preferences", "Preferences", (Host("settings"),), note="N-33"),
        Sub("strategy", "Strategy", (Host("settings"),), note="N-33"),
        Sub("advanced", "Advanced", (Host("settings"),), note="N-33"),
        Sub("files", "Files & addons", (Host("settings"),), note="N-33")), "Ctrl+8", app=True),
    Dest("help", "Help", "?", (
        Sub("start", "Getting started", (Host("methodology"),),
            note="a link to First-time setup; N-34"),
        Sub("workflow", "Game and app workflow", (Host("methodology"),), note="N-34"),
        Sub("glossary", "Glossary", (Host("checks", ("Learn",)),), note="N-34"),
        Sub("formulas", "Formulas & methodology", (Host("methodology"),), note="N-34"),
        Sub("shortcuts", "Shortcuts", (Host("methodology"),),
            note="the table of shortcuts.py from N-11; N-34"),
        Sub("releases", "Release notes", (Host("methodology"),), note="N-34")), "F1", app=True),
    Dest("lab", "Lab", "\u2697", (
        Sub("accuracy", "App accuracy", (Host("checks"),), note="N-36"),
        Sub("validation", "Validation Center", (Host("validation"),), note="N-36"),
        Sub("profiling", "Profiling", (Host("log"),), note="N-36")), app=True, dev_only=True),
)

# Pages shown outside the tree, the same way in both windows (the item sheet).
DETAIL_PAGES = ("item",)

# Pages only the new window has (its own pages, plan 25 §2.1): the classic
# window never makes them.
SHELL_PAGES = ("status", "today")

# Classic pages that a page of the new window replaces there (phase 2, design
# 30): classic page key -> the new page. The new window does not make the
# classic page; the classic window keeps it, unchanged. Rollback of one: host
# the classic page again in NEW and remove it here.
REPLACED = {"home": "today"}

# Keys the new window keeps for itself (plan 25 §1.1), besides the
# destinations' own (Dest.shortcut).
# Ctrl+? and Ctrl+Shift+7: Ctrl+/ on keyboards where "/" needs Shift (N-11).
SHELL_KEYS = ("Ctrl+F", "Ctrl+K", "Ctrl+/", "Ctrl+?", "Ctrl+Shift+7", "Alt+Left", "Alt+Right", "Ctrl+Tab",
              "Ctrl+Shift+Tab", "Esc", "Ctrl+=", "Ctrl+-", "Ctrl+0", "F5", "Ctrl+D", "Ctrl+E",
              "Ctrl+L", "Ctrl+Q", "F1")


def routes(tree: tuple[Dest, ...]) -> dict[str, Sub]:
    """Every sub page of a tree: "dest/sub" -> Sub."""
    return {f"{d.key}/{s.key}": s for d in tree for s in d.subs}


CLASSIC_ROUTES = routes(CLASSIC)
NEW_ROUTES = routes(NEW)


def anchor(tab: str) -> str:
    """The anchor of an inner tab in a route: "Download history" -> "download-history"."""
    return re.sub(r"[^a-z0-9]+", "-", tab.lower()).strip("-")


def route_tabs(route: str) -> dict[str, tuple[str, str]]:
    """The inner tabs a new route shows by name: anchor -> (page key, tab).
    A tab list that is empty (all the page's tabs) is not listed."""
    out: dict[str, tuple[str, str]] = {}
    for host in NEW_ROUTES[route].hosts:
        if host.as_tab:
            out[anchor(host.as_tab)] = (host.page, "")
        for tab in host.tabs:
            out.setdefault(anchor(tab), (host.page, tab))
    return out


# Classic routes and destinations that moved -> their new route. A classic
# route that is not here is a new route too, with the same page (tested).
ROUTE_ALIASES: dict[str, str] = {
    "sell/bags": "sell/inventory",
    "buy/list": "buy/shopping",
    "buy/crafting": "craft/recipes",
    "buy/shuffle": "craft/shuffle",
    "buy/watchlist": "market/watchlist",
    "results/myflips": "results/trades#my-flips",
    "results/accuracy": "lab/accuracy",
    "explore": "market/items",
    "explore/market": "market/items",
    "explore/browser": "data/downloads#download-history",
    "data/validation": "lab/validation",
    "data/synchealth": "data/addonsync",
    "data/database": "data/maintenance",
    "settings/settings": "settings/essentials",
    "help/methodology": "help/formulas",
}


def _classic_resolve(key: str) -> str | None:
    """Like main_window.resolve on the classic tree: a route, a destination or
    a page key -> the classic route, or None."""
    if key in CLASSIC_ROUTES:
        return key
    for d in CLASSIC:
        if key == d.key:
            return f"{d.key}/{d.subs[0].key}"
    return next((r for r, s in CLASSIC_ROUTES.items() if s.page == key), None)


def _is_new_route(value: str) -> bool:
    route, _sep, tab = value.partition("#")
    return route in NEW_ROUTES and (not tab or tab in route_tabs(route))


def _dest(route: str) -> Dest | None:
    key = route.partition("#")[0].partition("/")[0]
    return next((d for d in NEW if d.key == key), None)


def shown(route: str, dev_tools: bool = False) -> bool:
    """True when the new window shows `route` ("dest/sub" or with an anchor):
    the sub page is visible and its destination is not developer-only (Lab),
    unless the developer tools are on."""
    sub = NEW_ROUTES.get(route.partition("#")[0])
    dest = _dest(route)
    return sub is not None and dest is not None and sub.visible and (
        dev_tools or not dest.dev_only)


def _first_shown(dest: Dest, dev_tools: bool) -> str:
    """The destination's first shown sub page ("" when none is shown)."""
    if dest.dev_only and not dev_tools:
        return ""
    return next((f"{dest.key}/{s.key}" for s in dest.subs if s.visible), "")


def _migrate(value: str) -> str:
    """The new route a stored value names (shown or not), or ""."""
    if value in ROUTE_ALIASES:
        return ROUTE_ALIASES[value]
    route, sep, _tab = value.partition("#")
    if _is_new_route(value):
        return value
    if sep and route in NEW_ROUTES:
        return route              # an anchor that no longer exists: the route stays
    if sep:
        return _migrate(route) if route else ""
    classic = _classic_resolve(value)
    if classic is not None:
        return ROUTE_ALIASES.get(classic, classic)
    for d in NEW:
        if value == d.key:
            return f"{d.key}/{d.subs[0].key}"
    return ""


def migrate_page_pref(value: object, dev_tools: bool = False) -> str:
    """The stored "page" preference (written by the classic window, or an
    older version: a route, a destination or a page key) -> a route of the
    new tree that the window shows, or "" when it names none (the window
    then opens its first page; the item sheet is never the start page).

    A route the window does not show (a hidden sub page such as Sell >
    Positions, or Lab while the developer tools are off) falls back to the
    first shown sub page of its destination, or to "" when the whole
    destination is not shown. An unknown anchor is dropped and the route is
    kept. Pure and idempotent (for the same dev_tools): a shown new route is
    returned as it is."""
    if not isinstance(value, str) or not value:
        return ""
    route = _migrate(value)
    if not route or shown(route, dev_tools):
        return route
    dest = _dest(route)
    return _first_shown(dest, dev_tools) if dest is not None else ""
