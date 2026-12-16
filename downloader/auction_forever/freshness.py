"""The data status light of every screen: red, orange or green.

Every screen shows data made by some of the background jobs (background.py):

* the download (scheduler.py / worker.py) saves new scans of the auction
  houses: listings, prices, quantities;
* the statistics (statsjob.py) turn the scans into the selling statistics,
  the prices to sell, the chances, the flips and the Price Broker export;
* the addon import (addonjob.py) reads the in-game scans and the Price Broker
  file: your auctions, holdings, posts, mailbox results and recipes.

A job can start another one when it ends (FEEDS): a saved download starts
the statistics and matches the in-game scans again.

The light of a screen (light()) is:

* red: a job the screen reads from is writing that data right now, a
  maintenance task (unify, clear, delete, move) is changing the database, or
  the screen itself is reading or analysing its data;
* orange: what the screen shows is right for the data processed so far, but
  newer data is on its way: a job it reads from is queued, or a job before it
  (a download for the statistics) is running or queued, so the screen is
  updated again afterwards; also after a failed run, until the job runs again;
* green: nothing it depends on is running or waiting: it shows the latest data.

This module has no Qt: the window (gui/main_window.py) asks for the light of
the screen shown every LIGHT_REFRESH_SECONDS and paints the dot by the title.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field

# -- settings (tuning.py, group "work") ----------------------------------------
LIGHT_REFRESH_SECONDS = 1.0   # the light of the screen shown is checked this often
LIGHT_DELAY_SECONDS = 0.7     # a screen reading its data for less than this stays as it is

RED, ORANGE, GREEN = "red", "orange", "green"

JOBS = ("download", "stats", "addon")
JOB_NAMES = {"download": "download", "stats": "statistics", "addon": "addon import"}
JOB_MAKES = {
    "download": "the auction house scans (listings, prices, quantities)",
    "stats": "the statistics (prices to sell, chances, flips, Price Broker prices)",
    "addon": "the in-game scans and the Price Broker data (your auctions, holdings, results,"
             " recipes)",
}
# What a finished job starts: a saved download starts the statistics and
# matches the in-game scans with the new data again.
FEEDS: dict[str, tuple[str, ...]] = {"download": ("stats", "addon"), "stats": (), "addon": ()}

# The download writes only at its end; before that it only fetches.
DOWNLOAD_WRITING = ("saving the new scans", "writing files and totals", "looking up item names")

# Which jobs make the data of each screen (an empty tuple: the screen does not
# show background data, its light is always green).
SCREEN_INPUTS: dict[str, tuple[str, ...]] = {
    "home": ("stats", "addon", "download"),
    "myauctions": ("download", "addon", "stats"),
    "portfolio": ("addon", "stats"),
    "gold": ("addon",),
    "opportunities": ("stats",),
    "watchlist": ("stats", "download"),
    "sellqueue": ("addon",),
    "crafting": ("stats", "addon"),
    "shuffle": ("stats", "addon"),
    "market": ("stats", "download"),
    "auctions": ("download", "addon"),
    "ingame": ("addon", "download"),
    "downloads": ("download",),
    "validation": ("addon", "stats"),
    "synchealth": ("addon", "stats"),
    "item": ("stats", "download", "addon"),
    "checks": ("stats",),
    "tools": (),
    "settings": (),
    "log": (),
    "methodology": (),
}

# Tasks of the window that change the whole database: every data screen is red.
MAINTENANCE_TASKS = ("Clearing the database", "Deleting ", "Unify auction houses",
                     "Moving the data", "Preparing the database")
# Tasks of the window that compute the data of one screen.
SCREEN_TASKS: dict[str, tuple[str, ...]] = {
    "myauctions": ("Analysing my auctions",),
    "crafting": ("Recipes from Battle.net",),
}


@dataclass
class JobState:
    running: bool = False
    writing: bool = False       # changing the data the screens read (download: saving)
    pending: bool = False       # asked to run (again) and not started yet
    step: str = ""              # what it is doing now
    last_done: float | None = None
    error: str = ""             # the last run failed (until a run works)
    since: float = 0.0          # when the run going on started (time.time())


@dataclass
class Light:
    color: str
    tooltip: str
    reasons: list[str] = field(default_factory=list)


class WorkState:
    """What the statistics and the addon import are doing, kept by the app
    from the runners' callbacks (any thread)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._jobs: dict[str, JobState] = {name: JobState() for name in JOBS}

    def started(self, job: str, step: str = "starting") -> None:
        with self._lock:
            state = self._jobs[job]
            state.running, state.writing, state.step = True, True, step
            state.since = time.time()

    def step(self, job: str, text: str) -> None:
        with self._lock:
            self._jobs[job].step = str(text)

    def done(self, job: str, error: str = "") -> None:
        with self._lock:
            state = self._jobs[job]
            state.running = state.writing = False
            state.step = ""
            state.error = error
            if not error:
                state.last_done = time.time()

    def get(self, job: str) -> JobState:
        with self._lock:
            s = self._jobs[job]
            return JobState(s.running, s.writing, s.pending, s.step, s.last_done, s.error,
                            s.since)


def download_state(snapshot) -> JobState:
    """The download's JobState from scheduler.progress_snapshot()."""
    run = snapshot[0] if snapshot else None
    if run is None or not run.started:
        return JobState()
    running = not run.finished
    return JobState(running=running, writing=running and run.phase in DOWNLOAD_WRITING,
                    step=run.phase if running else "", last_done=run.finished,
                    since=run.started)


def _clock(when: float | None) -> str:
    return time.strftime("%H:%M", time.localtime(when)) if when else ""


def _settled(state: JobState | None, now: float) -> JobState:
    """The state, with a run that only just started not counted yet."""
    if state is None:
        return JobState()
    if state.running and state.since and now - state.since < LIGHT_DELAY_SECONDS:
        return JobState(pending=state.pending, last_done=state.last_done, error=state.error)
    return state


def _upstream(job: str) -> list[str]:
    """The jobs whose end starts this one, directly or not."""
    found: list[str] = []
    todo = [job]
    while todo:
        target = todo.pop()
        for source, feeds in FEEDS.items():
            if target in feeds and source not in found and source != job:
                found.append(source)
                todo.append(source)
    return found


def light(screen: str, jobs: dict[str, JobState], tasks: list[tuple[str, str]] | None = None,
          loading: bool = False, data_time: float | None = None,
          now: float | None = None) -> Light:
    """The light of a screen.

    jobs: the state of each job (JOBS); tasks: the window's long tasks as
    (title, what it is doing); loading: the screen is reading its data now
    (for longer than LIGHT_DELAY_SECONDS); data_time: when the newest scan was
    taken (for the green tooltip). A job running for less than
    LIGHT_DELAY_SECONDS is not counted yet (most addon checks find nothing new
    and end at once: no flicker)."""
    now = time.time() if now is None else now
    inputs = SCREEN_INPUTS.get(screen, ("stats", "download", "addon"))
    red: list[str] = []
    orange: list[str] = []
    if inputs:
        for title, text in tasks or ():
            what = f"{title}: {text}" if text else title
            if title.startswith(MAINTENANCE_TASKS):
                red.append(f"{what} (the database is being changed).")
            elif title in SCREEN_TASKS.get(screen, ()):
                red.append(f"{what}.")
    if loading:
        red.append("Reading this screen's data.")
    for job in inputs:
        state = _settled(jobs.get(job), now)
        name = JOB_NAMES[job].capitalize()
        step = f" ({state.step})" if state.step else ""
        if state.running and state.writing:
            red.append(f"{name} running{step}: it is updating {JOB_MAKES[job]} shown here.")
        elif state.running:
            orange.append(f"{name} running{step}: this screen is updated when it is saved.")
        if state.pending:
            orange.append(f"{name} queued: it runs {'again ' if state.running else ''}soon"
                          " and updates this screen.")
        if state.error and not state.running:
            orange.append(f"The last {JOB_NAMES[job]} run failed ({state.error}); it runs"
                          " again later.")
    for job in inputs:
        for source in _upstream(job):
            state = _settled(jobs.get(source), now)
            if source in inputs and (state.running or state.pending):
                continue  # already said above
            if state.running or state.pending:
                doing = "running" if state.running else "queued"
                orange.append(f"{JOB_NAMES[source].capitalize()} {doing}: then the"
                              f" {JOB_NAMES[job]} runs again and updates this screen.")
    orange = list(dict.fromkeys(orange))
    if red:
        color, head = RED, "Red: the data of this screen is being recalculated now."
    elif orange:
        color, head = ORANGE, ("Orange: the data shown is right, but newer data is waiting to"
                               " be processed; this screen is updated afterwards.")
    else:
        color = GREEN
        if not inputs:
            head = "Green: this screen does not depend on the downloaded data."
        else:
            head = "Green: nothing is being calculated; this screen shows the latest data."
    lines = [head, ""] + [f"• {r}" for r in red + orange] if red or orange else [head]
    if inputs:
        done = []
        if data_time and ("download" in inputs or "stats" in inputs):
            done.append(f"Newest scan: {time.strftime('%d %b %H:%M', time.localtime(data_time))}")
        for job in inputs:
            when = (jobs.get(job) or JobState()).last_done
            if when:
                done.append(f"{JOB_NAMES[job].capitalize()} last finished: {_clock(when)}")
        if done:
            lines += [""] + done
    return Light(color, "\n".join(lines), red + orange)
