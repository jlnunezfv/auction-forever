"""WindowHost: what the pages and the app use of the window (UX plan 25 §1.3, N-10).

Two windows implement it: the classic ``MainWindow`` (main_window.py) and the
new ``ShellWindow`` (shell.py). The pages reach the window through
``shared.window`` (moving between pages, the item sheet, the badges, the pages
still to read again); the app (app.py) and the tray call the rest. Only one of
the two windows exists in a process: switching between them saves the choice
(preference ``ui_shell``) and starts the app again (plan 25 §5), after the
same quit check as any quit (pending list changes are sent to the addon
first, as when the app is closed).

Pure (no Qt import): the protocol and the rules of the switch.
"""

from __future__ import annotations

from typing import Any, Callable, Protocol, runtime_checkable

PREF = "ui_shell"                 # prefs.json: which window opens
FALLBACK_PREF = "ui_shell_fallback"   # why the new window last failed to start
PAGE_PREF = "shell_page"          # the new window's last route (the classic keeps "page")
DEV_TOOLS_PREF = "dev_tools"      # Show developer tools (Lab) in the new window
CLASSIC = "classic"
NEW = "new"
SHELLS = (CLASSIC, NEW)
CLASSIC_FLAG = "--classic"        # forces the classic window; dropped when the app restarts

# The switch, by the window it leads to (both windows show it).
SWITCH_TEXT = {NEW: "Try the new layout", CLASSIC: "Back to the classic layout"}
SWITCH_TIP = {
    NEW: "Open the new layout of the window (a preview: every page of today, in the new"
         " order). The app restarts in a few seconds; your lists, saved settings and data"
         " stay as they are, and list changes still being saved are sent first, as when you"
         " quit. Settings edits not saved yet are lost (you are warned first).",
    CLASSIC: "Go back to the classic window. The app restarts in a few seconds; your lists,"
             " saved settings and data stay as they are, and list changes still being saved"
             " are sent first, as when you quit. Settings edits not saved yet are lost (you"
             " are warned first).",
}
SWITCH_TIP_PREVIEW = {
    NEW: "Open the new layout of the window (every page of today, in the new order). The"
         " app restarts in a few seconds on the same copy, still in preview; your lists,"
         " saved settings and data stay as they are. Nothing is sent to the addon in preview"
         " (game sync is disabled). Settings edits not saved yet are lost (you are warned"
         " first).",
    CLASSIC: "Go back to the classic window. The app restarts in a few seconds on the same"
             " copy, still in preview; your lists, saved settings and data stay as they are."
             " Nothing is sent to the addon in preview (game sync is disabled). Settings"
             " edits not saved yet are lost (you are warned first).",
}


def switch_tip(target: str) -> str:
    """The switch's tooltip: in preview without "list changes ... are sent
    first", which preview never does (delta review 24-12, P2-2)."""
    from .. import preview
    return (SWITCH_TIP_PREVIEW if preview.active() else SWITCH_TIP)[target]


UNSAVED_SETTINGS_TEXT = ("Settings has changes that are not saved yet. Switching the layout"
                         " restarts the app and those changes are lost (your lists, saved"
                         " settings and data stay as they are).\n\nTo keep them, choose"
                         " Cancel, then Save settings.\n\nSwitch anyway?")
# The quit check's dialog during a switch (Shared.quit_check(action=...)).
SWITCH_ACTION = "switch"
FALLBACK_TEXT = ("The new layout could not open, so the classic window opened instead"
                 " ({reason}). Nothing else changed. Try it again with \"Try the new"
                 " layout\".")


@runtime_checkable
class WindowHost(Protocol):
    """The window's API used through ``shared.window`` and by app.py."""

    shared: Any
    pages: dict
    dirty: set[str]
    history: list[str]
    my_attention: int            # set by My auctions, read by _update_badges

    def go(self, key: str, remember: bool = True) -> None:
        """Show a page: "item", a route, a destination or a page key."""

    def back(self) -> None: ...

    def show_item(self, item_id: int, suffix: str | None = None,
                  tab: str | None = None) -> None: ...

    def current_page(self) -> Any: ...

    def refresh_current(self) -> None: ...

    def data_changed(self) -> None: ...

    def refresh_status(self) -> None: ...

    def ingame_busy_changed(self) -> None: ...

    def refresh_ingame(self) -> None: ...

    def set_status(self, text: str) -> None: ...

    def mark_ingame_seen(self) -> None: ...

    def update_light(self) -> None: ...

    def _update_badges(self) -> None: ...

    def auto_buy_list_notice(self) -> bool:
        """PR B1: the one-time notice of the automatic buy list (both windows)."""

    # Qt (QMainWindow): show, showNormal, raise_, activateWindow, saveGeometry, close.


def shell_choice(prefs, force_classic: bool = False) -> str:
    """The window to open: classic unless the preference says new (an unknown
    value is classic) and --classic was not given."""
    if force_classic:
        return CLASSIC
    return NEW if prefs[PREF] == NEW else CLASSIC


def drop_classic_flag(argv: list[str]) -> list[str]:
    """The arguments of a restart without --classic (it must not override the
    choice the switch just saved)."""
    return [a for a in argv if a != CLASSIC_FLAG]


def switch_shell(shared, prefs, target: str, restart: Callable[[], None]) -> bool:
    """The switch of both windows: the normal quit check first (changes still
    being saved are waited for and Data.lua is written once more only if it
    misses one, exactly as at any quit; in preview nothing is written), then
    the choice is saved and the app restarts. False (nothing changed) when the
    quit check says to stay."""
    if target not in SHELLS:
        raise ValueError(f"unknown interface {target!r}")
    if not shared.quit_check(shared.window, action=SWITCH_ACTION):
        return False
    prefs[PREF] = target
    restart()
    return True
