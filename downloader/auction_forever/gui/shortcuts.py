"""The keyboard shortcuts of the new interface (UX plan 25 §1.1/§1.3, doc 21 §5, N-11).

One table, two schemes. ``SHORTCUT_MAP`` gives the destination keys of each
scheme and ``COMMON`` the keys both schemes share. Everything else is derived
from them: the ``QShortcut`` objects of ``ShellWindow``, Help › Shortcuts,
the row of Settings, the "What moved" card and the hint shown after a key
whose meaning changed.

* ``new`` (the default): Ctrl+1 … Ctrl+8 are Today, Sell, Buy, Craft,
  Results, Market, Data, Settings, in the order of the new sidebar.
* ``classic`` (temporary): Ctrl+1 … Ctrl+7 keep the destinations they open
  in the classic window (Results Ctrl+4 … Settings Ctrl+7); Craft has no key.

The two schemes differ ONLY in Ctrl+4 … Ctrl+8. F1 is Help for the page shown
and Ctrl+/ the list of shortcuts in both. The classic WINDOW (main_window.py)
does not use this module: it keeps exactly its own keys (F1 = the list).

No shortcut does anything economic: a key opens a page, moves the focus or
the view, or runs one of the window's existing commands (read the data
again, download, export the table shown to a file, theme, quit), the same
commands as the classic window's keys. ``KINDS`` says which; no key changes
a list, a budget, prices or the auto-flip lock. Ctrl+D starts the same
download as the Download button and the classic window's Ctrl+D: its
statistics run sends the prices to the addon (Data.lua), as it always does.

Esc belongs to a text field or spin box while one has the focus: it only
leaves the field there (nothing typed is lost, no page changes); a second
Esc, or Esc outside a field, closes the item sheet.

Ctrl+/ has two alternatives for keyboards where "/" needs Shift (Spanish,
German, ...: Shift+7): Ctrl+? and Ctrl+Shift+7 open the same list, and F1 ›
Help › Shortcuts always does.

Pure (no Qt).
"""

from __future__ import annotations

from dataclasses import dataclass

from . import nav

SCHEME_PREF = "shortcut_scheme"
HINT_UNTIL_PREF = "shortcut_hint_until"
HINT_COUNTS_PREF = "shortcut_hint_counts"
WHAT_MOVED_PREF = "what_moved_seen"

NEW = "new"
CLASSIC = "classic"
SCHEMES = (NEW, CLASSIC)
DEFAULT_SCHEME = NEW
SCHEME_NAMES = {NEW: "New shortcuts", CLASSIC: "Classic shortcuts"}

# Classic shortcuts are temporary (doc 21 §5.5: 2 published versions or 60
# days). The version that removes them sets this to False: a stored
# "classic" then becomes "new" with one notice (retire()).
CLASSIC_AVAILABLE = True
CLASSIC_UNTIL = ("Classic shortcuts are temporary: they stay for two more published versions"
                 " (at least 60 days), then New shortcuts are the only ones.")
RETIRED_NOTICE = ("Classic shortcuts are no longer available. Results is Ctrl+5, Settings is"
                  " Ctrl+8, Help is F1.")

# After a key that changed (new scheme only): for 14 days from the first use
# of the new interface, at most 3 times per key (doc 21 §5.4).
HINT_DAYS = 14
HINT_MAX = 3
HINT_SECONDS = 6

# Destination -> key, per scheme (doc 21 §5.1). Targets are nav.NEW destinations.
SHORTCUT_MAP: dict[str, dict[str, str]] = {
    CLASSIC: {"today": "Ctrl+1", "sell": "Ctrl+2", "buy": "Ctrl+3", "results": "Ctrl+4",
              "market": "Ctrl+5", "data": "Ctrl+6", "settings": "Ctrl+7"},
    NEW: {"today": "Ctrl+1", "sell": "Ctrl+2", "buy": "Ctrl+3", "craft": "Ctrl+4",
          "results": "Ctrl+5", "market": "Ctrl+6", "data": "Ctrl+7", "settings": "Ctrl+8"},
}


@dataclass(frozen=True)
class Common:
    key: str
    action: str
    label: str


# The keys of both schemes. Ctrl+K focuses the item search until the command
# palette exists (N-35). Text size (Ctrl+= / Ctrl+- / Ctrl+0) is not here yet.
COMMON: tuple[Common, ...] = (
    Common("F1", "help_for_page", "Help for the page shown"),
    Common("Ctrl+/", "shortcuts", "Keyboard shortcuts (Help › Shortcuts)"),
    Common("Ctrl+?", "shortcuts", "Keyboard shortcuts (Help › Shortcuts)"),
    Common("Ctrl+Shift+7", "shortcuts", "Keyboard shortcuts (Help › Shortcuts)"),
    Common("Ctrl+F", "search", "Search an item"),
    Common("Ctrl+K", "search", "Search an item"),
    Common("Alt+Left", "back", "Back"),
    Common("Alt+Right", "forward", "Forward"),
    Common("Ctrl+Tab", "next_sub", "Next sub page (tab)"),
    Common("Ctrl+Shift+Tab", "prev_sub", "Previous sub page (tab)"),
    Common("Esc", "escape", "Leave a text field; else close the item sheet and go back"
                            " (never stops a task)"),
    Common("F5", "refresh", "Read the data again"),
    Common("Ctrl+D", "download", "Download now"),
    Common("Ctrl+E", "export_table", "Export the table of the page (Excel / CSV)"),
    Common("Ctrl+L", "theme", "Switch light / dark theme"),
    Common("Ctrl+Q", "quit", "Quit (asks first while a task is running)"),
)

# What each action does. "navigate": opens a page; "view": moves the focus,
# the view or the history; "app": a command the classic window's keys
# already run (none of them changes a list, a budget, prices or the lock;
# "download" is the Download button, whose statistics run writes Data.lua).
KINDS: dict[str, str] = {
    "go": "navigate", "help_for_page": "navigate", "shortcuts": "navigate",
    "back": "navigate", "forward": "navigate", "next_sub": "navigate", "prev_sub": "navigate",
    "escape": "navigate", "search": "view",
    "refresh": "app", "download": "app", "export_table": "app", "theme": "app", "quit": "app",
}

# F1: the section of Formulas & methodology for the page shown (plan 25
# §2.1: "F1 opens Formulas at the page's anchor until N-34"). A route is
# looked up first, then its destination; none: the top of the page.
HELP_ANCHORS: dict[str, str] = {
    "today": "basics",
    "sell": "advice", "sell/inventory": "portfolio", "sell/queue": "sell",
    "buy": "flip",
    "craft": "crafting", "craft/shuffle": "shuffle",
    "results": "portfolio", "results/gold": "gold",
    "market": "classic",
    "data": "timing", "data/status": "synchealth", "data/addonsync": "synchealth",
    "settings": "settings",
    "lab": "appaccuracy", "lab/validation": "validation",
    "item": "classic",
}


def scheme_of(value: object) -> str:
    """A stored preference -> a scheme (anything unknown: the default)."""
    return value if value in SCHEMES else DEFAULT_SCHEME


def retire(value: object, available: bool | None = None) -> tuple[str, str]:
    """(scheme to use, notice to show once or "") for a stored preference.
    Once Classic is removed, a stored "classic" becomes "new" with a notice."""
    available = CLASSIC_AVAILABLE if available is None else available
    scheme = scheme_of(value)
    if scheme == CLASSIC and not available:
        return NEW, RETIRED_NOTICE
    return scheme, ""


def dest_label(key: str) -> str:
    return next(d.label for d in nav.NEW if d.key == key)


def keys(scheme: str) -> dict[str, str]:
    """Every key of a scheme -> its action ("go:<destination>" for a destination)."""
    out = {key: f"go:{dest}" for dest, key in SHORTCUT_MAP[scheme].items()}
    for c in COMMON:
        out[c.key] = c.action
    return out


def rows(scheme: str) -> list[tuple[str, str]]:
    """(key, what it does) of a scheme, destinations first: what the window
    registers, Help › Shortcuts and Settings show."""
    out = [(key, f"Open {dest_label(dest)}") for dest, key in SHORTCUT_MAP[scheme].items()]
    seen: dict[str, list[str]] = {}
    for c in COMMON:
        seen.setdefault(c.label, []).append(c.key)
    out += [(", ".join(ks), label) for label, ks in seen.items()]
    return out


def table() -> list[tuple[str, str, str, bool]]:
    """Help › Shortcuts: (action, classic key, new key, changed) of every action."""
    out = []
    for d in nav.NEW:
        if d.key in SHORTCUT_MAP[NEW] or d.key in SHORTCUT_MAP[CLASSIC]:
            old = SHORTCUT_MAP[CLASSIC].get(d.key, "—")
            new = SHORTCUT_MAP[NEW].get(d.key, "—")
            out.append((f"Open {d.label}", old, new, old != new))
    seen: dict[str, list[str]] = {}
    for c in COMMON:
        seen.setdefault(c.label, []).append(c.key)
    out += [(label, ", ".join(ks), ", ".join(ks), False) for label, ks in seen.items()]
    return out


def classic_window_keys() -> dict[str, str]:
    """The key -> destination (in the new tree) of the classic WINDOW: what a
    habit of the classic window expects (nav.CLASSIC, routes migrated)."""
    out = {}
    for d in nav.CLASSIC:
        route = nav.migrate_page_pref(d.key, dev_tools=True)
        out[d.shortcut] = route.partition("/")[0]
    return out


def _with_was(dest: str) -> str:
    """"Market (was Explore)": a destination with its classic name when it changed."""
    label = dest_label(dest)
    old = next((d.label for d in nav.CLASSIC
                if nav.migrate_page_pref(d.key, True).partition("/")[0] == dest), label)
    return f"{label} (was {old})" if old != label else label


def new_key_of(dest: str) -> str:
    """The key of a destination in the new scheme (Help: F1)."""
    if dest in SHORTCUT_MAP[NEW]:
        return SHORTCUT_MAP[NEW][dest]
    return next((d.shortcut for d in nav.NEW if d.key == dest and d.shortcut), "")


def moved() -> list[tuple[str, str, str]]:
    """What moved for a habit of the classic window: (key, before, now) of
    every key whose meaning changed in the new scheme, F1 included."""
    out = []
    for key, dest in classic_window_keys().items():
        now = SHORTCUT_MAP[NEW]
        new_dest = next((d for d, k in now.items() if k == key), "")
        if new_dest != dest:
            out.append((key, _with_was(dest), dest_label(new_dest) if new_dest else "nothing"))
    out.append(("F1", "the list of shortcuts",
                "Help for the page shown · the list is Help › Shortcuts (Ctrl+/)"))
    return out


@dataclass(frozen=True)
class Hint:
    key: str
    text: str
    old_dest: str      # where the key led in the classic window


def hint_text(key: str) -> Hint | None:
    """The hint after `key` in the new scheme, when the key used to open
    another destination: "Ctrl+5 now opens Results. Market (was Explore) is
    Ctrl+6." None for a key that did not change."""
    old = classic_window_keys().get(key)
    new_dest = next((d for d, k in SHORTCUT_MAP[NEW].items() if k == key), "")
    if not old or not new_dest or old == new_dest:
        return None
    return Hint(key, f"{key} now opens {dest_label(new_dest)}. {_with_was(old)} is"
                     f" {new_key_of(old)}.", old)


def hint_due(key: str, scheme: str, now: float, until: float, counts: dict) -> Hint | None:
    """The hint to show after `key`, or None: only in the new scheme, before
    `until` and at most HINT_MAX times per key."""
    if scheme != NEW or not until or now >= until:
        return None
    if int((counts or {}).get(key, 0)) >= HINT_MAX:
        return None
    return hint_text(key)


def help_anchor(route: str | None) -> str:
    """The anchor of Formulas & methodology that F1 opens for a route ("item"
    for the item sheet); "" for the top of the page."""
    if not route:
        return ""
    base = route.partition("#")[0]
    return HELP_ANCHORS.get(base) or HELP_ANCHORS.get(base.partition("/")[0], "")
