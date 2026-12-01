"""What every page shares: the data, the preferences, the context
(faction / house) and the actions of the app (download, settings...)."""

from __future__ import annotations

import itertools
import logging
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QObject, Signal

from ..market import Alert, Context, MarketData, WatchlistStore
from ..prefs import Prefs

log = logging.getLogger(__name__)


@dataclass
class Task:
    """A long job running in the background, shown in the status bar."""
    key: int
    title: str
    text: str = ""
    done: int | None = None
    total: int | None = None
    started: float = field(default_factory=time.monotonic)

    def line(self, now: float | None = None) -> str:
        """'Deleting downloads: removing their prices (50 of 120) · 0:12'."""
        text = self.title + (f": {self.text}" if self.text else "")
        if self.total:
            text += f" ({min(self.done or 0, self.total):,} of {self.total:,})"
        seconds = int((now or time.monotonic()) - self.started)
        return f"{text}  ·  {seconds // 60}:{seconds % 60:02d}"


class Shared(QObject):
    context_changed = Signal()   # faction or house changed
    data_changed = Signal()      # a download saved new data, names were found...
    status = Signal(str)         # text for the status bar
    alerts_changed = Signal()
    tasks_changed = Signal()     # a long task started, moved on or ended
    _call = Signal(object)

    def __init__(self, db_path: Path, prefs: Prefs, actions: dict[str, Callable] | None = None,
                 region: str = "eu"):
        super().__init__()
        self._pool = None  # threads that read for the pages (see background)
        self.data = MarketData(Path(db_path), region)
        self.prefs = prefs
        self.actions = actions or {}
        self.data.name_source = prefs["names"]
        self.ctx = Context(prefs["faction"], int(prefs["house"] or 0))
        self.store = WatchlistStore(self.data.db_path)
        self.alerts: list[Alert] = []
        self.wowhead_seconds: float = 15
        self.crawler = None
        self.window = None  # the main window, for moving between pages
        self.tasks: dict[int, Task] = {}
        self._task_keys = itertools.count(1)
        self._call.connect(lambda fn: fn())

    # -- threads -----------------------------------------------------------
    def post(self, fn: Callable[[], None]) -> None:
        """Run fn on the window's thread (safe to call from any thread)."""
        self._call.emit(fn)

    def background(self, work: Callable, done: Callable | None = None,
                   name: str = "work", failed: Callable | None = None,
                   pool: bool = False) -> None:
        """Run work() in a thread, then done(result) on the window's thread
        (failed(message) there if it raised). pool=True: in one of the two
        threads kept for the pages' reads (their database cache stays warm)."""
        def run():
            try:
                result = work()
            except Exception as exc:  # shown, not raised: the window must go on
                log.exception("%s failed", name)
                message = f"{name} failed: {exc}"
                self.post(lambda: self.status.emit(message))
                if failed is not None:
                    self.post(lambda: failed(message))
                return
            if done is not None:
                self.post(lambda: done(result))

        if pool:
            if self._pool is None:
                from concurrent.futures import ThreadPoolExecutor

                self._pool = ThreadPoolExecutor(2, thread_name_prefix="page-load")
            self._pool.submit(run)
            return
        threading.Thread(target=run, name=name, daemon=True).start()

    # -- long tasks ----------------------------------------------------------
    def start_task(self, title: str, text: str = "") -> Callable:
        """Show a long task in the status bar (call on the window's thread).

        Returns report(text, done=None, total=None), safe to call from any
        thread, and report.end() to remove it. done/total give a progress
        bar; without them the bar just moves to show it is working."""
        key = next(self._task_keys)
        self.tasks[key] = Task(key, title, text)
        self.tasks_changed.emit()

        def update(text, done, total):
            task = self.tasks.get(key)
            if task is not None:
                task.text, task.done, task.total = text, done, total
                self.tasks_changed.emit()

        def report(text: str, done: int | None = None, total: int | None = None) -> None:
            self.post(lambda: update(text, done, total))

        def end() -> None:
            if self.tasks.pop(key, None) is not None:
                self.tasks_changed.emit()

        report.end = end
        return report

    def run_task(self, title: str, work: Callable, done: Callable | None = None,
                 failed: Callable | None = None, text: str = "starting") -> None:
        """Run work(report) in a thread, shown in the status bar as a task
        until it ends; then done(result) (or failed(message))."""
        report = self.start_task(title, text)

        def finished(result):
            report.end()
            if done is not None:
                done(result)

        def broke(message):
            report.end()
            if failed is not None:
                failed(message)

        self.background(lambda: work(report), finished, title, broke)

    def busy(self, title: str) -> bool:
        return any(t.title == title for t in self.tasks.values())

    def action(self, name: str, *args) -> None:
        fn = self.actions.get(name)
        if fn is not None:
            fn(*args)

    # -- context -----------------------------------------------------------
    def set_context(self, faction: str, house_id: int = 0) -> None:
        if (faction, house_id) == (self.ctx.faction, self.ctx.house_id):
            return
        self.ctx = Context(faction, house_id)
        self.prefs["faction"] = faction
        self.prefs["house"] = house_id
        self.context_changed.emit()

    def context_text(self) -> str:
        if self.ctx.house_id:
            house = next((h for h in self.data.houses() if h["house_id"] == self.ctx.house_id),
                         None)
            return house["name"] if house else f"House {self.ctx.house_id}"
        return {"all": "all factions"}.get(self.ctx.faction,
                                           f"all {self.ctx.faction} houses")

    def set_names(self, source: str) -> None:
        if source == self.data.name_source:
            return
        self.data.name_source = source
        self.prefs["names"] = source
        self.data_changed.emit()

    # -- navigation --------------------------------------------------------
    def open_item(self, item_id: int, suffix: str | None = None, tab: str | None = None) -> None:
        if self.window is not None:
            self.window.show_item(item_id, suffix, tab)

    def go(self, page: str) -> None:
        if self.window is not None:
            self.window.go(page)

    # -- alerts ------------------------------------------------------------
    def check_alerts(self) -> list[Alert]:
        """New price alerts of the watchlist (once per download)."""
        try:
            new = self.data.check_alerts(self.ctx)
            if new:
                self.store.alerted(new)
        except Exception:
            log.exception("Checking the price alerts failed")
            return []
        if new:
            self.alerts = (new + self.alerts)[:50]
            self.alerts_changed.emit()
        return new
