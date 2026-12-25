"""The two sync buttons at the bottom of the sidebar: Download API and
Import in-game.

Each button shows when its data last came in (HH:MM), what comes next, a
progress bar while it runs and a coloured dot for how fresh its data is,
with the colours of the data status light (freshness.py):

* Download API: green while the downloads arrive on time; orange when the
  last one is more than API_LATE_INTERVALS download intervals old (a
  download was missed or is late); red when the last download failed or the
  data is older than alerts.STALE_MINUTES (the prices are based on old data,
  the same limit as the "Old data" warning).
* Import in-game: green when the addon file was last copied less than
  INGAME_FRESH_HOURS ago, orange up to INGAME_OLD_HOURS, red after that;
  orange too when the last check failed or found a problem (no file, a file
  being written...). Grey: no file imported yet or no folder chosen.

This module has no Qt: gui/main_window.py paints the buttons from tiles().
"""

from __future__ import annotations

import time
from dataclasses import dataclass

# -- settings (tuning.py, group "work") ----------------------------------------
API_LATE_INTERVALS = 2.0     # download button orange after this many intervals
INGAME_FRESH_HOURS = 2.0     # in-game button green while the last file is newer
INGAME_OLD_HOURS = 24.0      # in-game button red once the last file is older

GREEN, ORANGE, RED, MUTED = "green", "orange", "red", "muted"


@dataclass
class Tile:
    key: str                 # "download" / "addon"
    title: str
    time: str                # last run: "13:05", "Sat 22:10", "3 Dec", "never"
    sub: str                 # the small line under the title
    color: str               # GREEN / ORANGE / RED / MUTED
    tooltip: str
    busy: bool = False
    done: int | None = None  # progress while busy (None: steps unknown)
    total: int | None = None
    configured: bool = True  # False: clicking opens Settings
    clickable: bool = True   # False: only a label (no hand cursor, a click does nothing)
    action: str = ""         # addon buttons (addonupdate.py): what a click does


def clock(when: float | None, now: float | None = None) -> str:
    """HH:MM today, weekday + HH:MM this week, day and month before."""
    if not when:
        return "never"
    now = time.time() if now is None else now
    t, today = time.localtime(when), time.localtime(now)
    if (t.tm_year, t.tm_yday) == (today.tm_year, today.tm_yday):
        return time.strftime("%H:%M", t)
    if now - when < 6 * 86400:
        return time.strftime("%a %H:%M", t)
    return f"{t.tm_mday} {time.strftime('%b', t)}"


def ago(seconds: float) -> str:
    seconds = max(0, int(seconds))
    if seconds < 60:
        return "just now"
    if seconds < 3600:
        return f"{seconds // 60} min ago"
    if seconds < 86400:
        h, m = divmod(seconds // 60, 60)
        return f"{h} h {m:02d} min ago"
    return f"{seconds // 86400} d {seconds % 86400 // 3600} h ago"


def _full(when: float) -> str:
    return time.strftime("%d %b %Y %H:%M", time.localtime(when))


def download_tile(last_run_at: float | None, interval_minutes: float,
                  running: tuple[str, int | None, int | None] | None = None,
                  error: str = "", now: float | None = None) -> Tile:
    """The Download API button.

    last_run_at: end of the last download that worked; interval_minutes: the
    download interval; running: (what it does now, done, total) while a
    download runs; error: the last download failed (until one works)."""
    from . import alerts, preview

    now = time.time() if now is None else now
    interval = max(1.0, float(interval_minutes or 15))
    if preview.active():   # PO 24-12: the saved interval, and that nothing runs
        lines = [preview.DOWNLOADS_OFF,
                 f"Automatic download: {preview.effective(f'every {interval:g} min')}."]
        if last_run_at:
            lines.append(f"Last download (in the copy): {_full(last_run_at)}"
                         f" ({ago(now - last_run_at)}).")
        return Tile("download", "Download API", clock(last_run_at, now), preview.OFF, MUTED,
                    "\n".join(lines))
    lines = ["Download the auction houses from the Blizzard API now (Ctrl+D).",
             f"The app also downloads by itself every {interval:g} minutes."]
    age = now - last_run_at if last_run_at else None
    if running is not None:
        text, done, total = running
        sub = text
        color = GREEN if age is not None and age <= interval * 60 * API_LATE_INTERVALS else \
            (ORANGE if last_run_at else MUTED)
        lines = [f"Downloading now: {text}.", "Click to see the progress of every auction house."]
        if last_run_at:
            lines.append(f"Last download: {_full(last_run_at)} ({ago(age or 0)}).")
        return Tile("download", "Download API", clock(last_run_at, now), sub, color,
                    "\n".join(lines),
                    busy=True, done=done, total=total)
    if last_run_at:
        nxt = max(last_run_at + interval * 60, now)
        sub = f"next ~{time.strftime('%H:%M', time.localtime(nxt))}"
        lines.append(f"Last download: {_full(last_run_at)} ({ago(age or 0)}).")
    else:
        sub = "no download yet"
    stale = alerts.is_stale(last_run_at, now) if last_run_at else False
    if error:
        color = RED
        sub = "last download failed"
        lines.append(f"The last download failed: {error}")
    elif last_run_at is None:
        color = MUTED
    elif stale:
        color = RED
        lines.append(f"Red: older than {alerts.STALE_MINUTES} minutes, the prices and chances"
                     " are based on old data.")
    elif age is not None and age > interval * 60 * API_LATE_INTERVALS:
        color = ORANGE
        lines.append(f"Orange: older than {API_LATE_INTERVALS:g} download intervals, a"
                     " download is late.")
    else:
        color = GREEN
        lines.append("Green: the downloads arrive on time.")
    lines.append("Right-click for more.")
    return Tile("download", "Download API", clock(last_run_at, now), sub, color,
                "\n".join(lines))


def addon_tile(last_copy_at: float | None, last_check_at: float | None, configured: bool,
               check_minutes: float, state: dict | None = None,
               progress: tuple[int | None, int | None] = (None, None),
               now: float | None = None) -> Tile:
    """The Import in-game button.

    last_copy_at: when a new addon file was last copied and imported;
    last_check_at: when the files were last looked at; configured: the AddOns
    or SavedVariables folder is set; state: the app's in-game watch (busy,
    step, next, problem, pending); progress: (done, total) of the import."""
    from . import preview

    now = time.time() if now is None else now
    state = state or {}
    title = "Import in-game"
    if preview.active():   # PO 24-12: the game's files are never read in preview
        lines = ["Import in-game is off in preview: the app does not read the game's files.",
                 f"Automatic check: {preview.effective(f'every {check_minutes:g} min')}."]
        if last_copy_at:
            lines.append(f"Last file imported (in the copy): {_full(last_copy_at)}"
                         f" ({ago(now - last_copy_at)}).")
        return Tile("addon", title, clock(last_copy_at, now), preview.OFF, MUTED,
                    "\n".join(lines))
    if not configured:
        return Tile("addon", title, "set up", "choose the AddOns folder", MUTED,
                    "Import the scans of the in-game scanner addon and the Price Broker"
                    " file.\nChoose the World of Warcraft AddOns folder (or the"
                    " SavedVariables folder) in Settings first: click to open Settings.",
                    configured=False)
    lines = ["Look for a new file of the in-game addons now and import it: scanner scans,"
             " your auctions, mailbox results, gold and recipes.",
             f"The app also looks every {check_minutes:g} minutes and after every saved"
             " download. The game writes the file only on /reload or logout."]
    if last_copy_at:
        lines.append(f"Last file imported: {_full(last_copy_at)}"
                     f" ({ago(now - last_copy_at)}).")
    if last_check_at:
        lines.append(f"Last check: {_full(last_check_at)}.")
    age_h = (now - last_copy_at) / 3600 if last_copy_at else None
    if age_h is None:
        color = MUTED
    elif age_h <= INGAME_FRESH_HOURS:
        color = GREEN
    elif age_h <= INGAME_OLD_HOURS:
        color = ORANGE
    else:
        color = RED
    if state.get("busy"):
        done, total = progress
        step = state.get("step") or "looking for a new file"
        lines.insert(0, f"Importing now: {step}.")
        lines.insert(1, "Click to see the in-game scans.")
        return Tile("addon", title, clock(last_copy_at, now), step, color, "\n".join(lines),
                    busy=True, done=done, total=total)
    nxt = state.get("next")
    if state.get("pending"):
        sub = "after the download"
    elif nxt:
        sub = f"next check ~{time.strftime('%H:%M', time.localtime(max(nxt, now)))}"
    elif last_check_at:
        sub = f"checked {time.strftime('%H:%M', time.localtime(last_check_at))}"
    else:
        sub = "not checked yet"
    problem = state.get("problem") or ""
    if problem:
        if color in (GREEN, MUTED):
            color = ORANGE
        lines.append(f"The last check found a problem: {problem}")
    if age_h is None:
        lines.append("No addon file imported yet: scan the auction house in game, then"
                     " /reload.")
    elif color == GREEN:
        lines.append(f"Green: the last file is under {INGAME_FRESH_HOURS:g} h old.")
    elif color == ORANGE and not problem:
        lines.append(f"Orange: the last file is over {INGAME_FRESH_HOURS:g} h old: scan in"
                     " game and /reload for fresh data.")
    elif color == RED:
        lines.append(f"Red: the last file is over {INGAME_OLD_HOURS:g} h old: your"
                     " auctions and holdings may be out of date.")
    lines.append("Right-click for more.")
    return Tile("addon", title, clock(last_copy_at, now), sub, color, "\n".join(lines))
