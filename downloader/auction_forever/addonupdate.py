"""The two addon buttons of the sidebar, above Download API and Import in-game:
Auction Forever Scanner and Price Broker Forever.

Each one shows the version installed in the WoW AddOns folder and whether
GitHub has a newer build (the same builds as Settings > "Install / update").
The app asks GitHub when it starts and every CHECK_HOURS hours (Settings >
Background work). A button acts as a button only when there is something to
do: an update (or a first install) installs the newest build into the AddOns
folder; with no AddOns folder or no GitHub token it opens Settings. Up to
date, checking, installing or a failed check: it is only a label (the
right-click menu still offers "Check now").

This module has no Qt: gui/main_window.py paints the buttons from tile().
"""

from __future__ import annotations

import time
from dataclasses import dataclass, replace
from pathlib import Path

from . import addon_install
from .syncstate import GREEN, MUTED, ORANGE, RED, Tile, ago, clock

# -- settings (tuning.py, group "work") ----------------------------------------
CHECK_HOURS = 1.0            # ask GitHub for new addon versions this often
START_DELAY_SECONDS = 5      # first check after the window opens

SCANNER = addon_install.ADDON
BROKER = "PriceBrokerForever"   # broker_export.ADDON (not imported: no DB code here)
ADDONS = (SCANNER, BROKER)
TITLES = {SCANNER: "Scanner", BROKER: "Price Broker"}
# the game reads an addon's .toc file list only when it starts: an update
# that adds a file (Price Broker 2.14.0 adds Intent.lua) is loaded in full
# only after a restart, so no text after an install says that /reload is
# enough (here and in Settings > Files and addons)
RESTART_WOW = "Exit and restart WoW to load it (a /reload does not load the files an update adds)."

# What a click does (Tile.action).
INSTALL, SETTINGS, NONE = "install", "settings", ""


@dataclass
class AddonState:
    addon: str
    installed: str | None = None     # version in the AddOns folder (None: not installed)
    latest: str | None = None        # newest version on GitHub (None: unknown / no build)
    checked_at: float | None = None  # last time GitHub answered
    error: str = ""                  # the last check or install failed
    busy: str = ""                   # "checking" / "installing" while it runs
    installed_at: float | None = None
    no_build: bool = False           # GitHub answered: there is no build yet


def newer(installed: str | None, latest: str | None) -> bool:
    """True when `latest` is a higher version than `installed` (or the addon
    is missing and a build exists)."""
    if not latest:
        return False
    if installed is None:
        return True
    try:
        return addon_install._version_key(latest) > addon_install._version_key(installed)
    except ValueError:
        return False


def installed_version(addons_path: str, addon: str) -> str | None:
    """The version in the AddOns folder, None when it is not there (or no folder)."""
    if not addons_path or addon_install.check_addons_dir(addons_path):
        return None
    return addon_install.toc_version(Path(addons_path) / addon, addon)


def check(state: AddonState, addons_path: str, token: str, opener=addon_install._request,
          now: float | None = None) -> AddonState:
    """Asks GitHub for the newest version (network: run it in a thread)."""
    now = time.time() if now is None else now
    from . import preview
    if preview.active():   # N-05: no version check in preview
        return replace(state, error=preview.DISABLED, busy="")
    installed = installed_version(addons_path, state.addon)
    try:
        latest = addon_install.latest_version(token, state.addon, opener=opener)
    except addon_install.InstallError as exc:
        return replace(state, installed=installed, error=str(exc), busy="")
    return replace(state, installed=installed, latest=latest, checked_at=now, error="",
                   busy="", no_build=latest is None)


def install(state: AddonState, addons_path: str, token: str, backup_dir: Path,
            with_bridge: bool = False, report=None, opener=addon_install._request,
            now: float | None = None) -> tuple[AddonState, str]:
    """Downloads the newest build and puts it into the AddOns folder (network
    and disk: run it in a thread). Returns the new state and one line for the
    status bar. Price Broker Forever also installs the TSM bridge when asked
    (as in Settings)."""
    from . import preview
    if preview.active():   # N-05: nothing is installed in preview
        return replace(state, busy="", error=preview.DISABLED), f"Install: {preview.DISABLED}."
    now = time.time() if now is None else now
    say = report or (lambda *_a: None)
    addon = state.addon
    name = addon_install.ADDONS.get(addon, addon)
    try:
        problem = addon_install.check_addons_dir(addons_path)
        if problem:
            raise addon_install.InstallError(problem)
        say("asking GitHub for the newest build", 0, 3)
        build = addon_install.latest_build(token, addon_install.BRANCH, opener=opener,
                                           artifact=addon)
        if build is None:
            raise addon_install.InstallError(f"GitHub has no build of {name} yet.")
        say("downloading it", 1, 3)
        data = addon_install.download(build, token, opener)
        say("copying it into the AddOns folder", 2, 3)
        version = addon_install.install(data, Path(addons_path), backup_dir, addon)
        bridge = ""
        if with_bridge and addon == BROKER and addon_install.has_addon(
                data, addon_install.TSM_BRIDGE):
            bridge = addon_install.install(data, Path(addons_path), backup_dir,
                                           addon_install.TSM_BRIDGE)
    except addon_install.InstallError as exc:
        return replace(state, busy="", error=str(exc)), f"{name} not updated: {exc}"
    new = replace(state, installed=version, busy="", error="", installed_at=now,
                  latest=state.latest if newer(version, state.latest) else version)
    extra = f" (and the TSM bridge {bridge})" if bridge else ""
    return new, f"{name} {version}{extra} installed. {RESTART_WOW}"


def tile(state: AddonState, addons_path: str, has_token: bool,
         now: float | None = None) -> Tile:
    """The sidebar button of one addon."""
    now = time.time() if now is None else now
    addon = state.addon
    name = addon_install.ADDONS.get(addon, addon)
    title = TITLES.get(addon, name)
    have = state.installed
    version = "—" if have is None else (f"v{have}" if have else "v?")
    lines = [f"{name}: the in-game addon."]
    if have is not None:
        lines.append(f"Installed in the AddOns folder: version {have or '(no number)'}.")
    if state.latest:
        lines.append(f"Newest version on GitHub: {state.latest}.")
    if state.checked_at:
        lines.append(f"Checked {clock(state.checked_at, now)} ({ago(now - state.checked_at)});"
                     f" the app checks when it starts and every {CHECK_HOURS:g} hours.")
    result = Tile(addon, title, version, "", MUTED, "")

    def done(sub: str, color: str, action: str = NONE, busy: bool = False) -> Tile:
        result.sub, result.color, result.busy = sub, color, busy
        result.action = action
        result.configured = action != SETTINGS
        result.clickable = action != NONE
        if action == INSTALL:
            lines.append("Click to download it from GitHub and install it into the AddOns"
                         " folder (the old version goes to data\\addon-backup). Then exit"
                         " and restart WoW (a /reload does not load the files an update"
                         " adds).")
        elif action == SETTINGS:
            lines.append("Click to open Settings.")
        lines.append("Right-click for more.")
        result.tooltip = "\n".join(lines)
        return result

    from . import preview
    if preview.active():   # delta review 24-12, P2-1: the chips are off in preview
        lines.append("Addon version: not checked in preview (the game's folders are not read"
                     " and GitHub is not asked).")
        result.sub, result.color, result.busy = "not checked in preview", MUTED, False
        result.action, result.configured, result.clickable = NONE, True, False
        result.tooltip = "\n".join(lines)
        return result
    if state.busy == "installing":
        return done("installing...", ORANGE, busy=True)
    if not addons_path or addon_install.check_addons_dir(addons_path):
        lines.append("Choose the AddOns folder of WoW: Forever in Settings first.")
        return done("choose the AddOns folder", MUTED, SETTINGS)
    if not has_token:
        lines.append("The app needs the GitHub token (Settings, WoW addon) to see new"
                     " versions.")
        return done("no GitHub token", MUTED, SETTINGS)
    if state.busy == "checking" and not state.checked_at:
        return done("checking GitHub...", MUTED, busy=True)
    if state.error:
        lines.append(f"The last check failed: {state.error}")
        return done("check failed", RED)
    if newer(have, state.latest):
        if have is None:
            return done(f"not installed · install v{state.latest}", ORANGE, INSTALL)
        return done(f"update to v{state.latest}", ORANGE, INSTALL)
    if state.no_build:
        lines.append("GitHub has no build of this addon yet.")
        return done("no build on GitHub", MUTED)
    if have is None:
        return done("not installed", MUTED)
    if state.checked_at:
        lines.append("Up to date: nothing to do.")
        return done(f"up to date · {clock(state.checked_at, now)}", GREEN)
    return done("not checked yet", MUTED)
