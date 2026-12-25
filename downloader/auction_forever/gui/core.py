"""What every page shares: the data, the preferences, the context
(the auction house shown) and the actions of the app (download, settings...)."""

from __future__ import annotations

import copy
import itertools
import logging
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QObject, QTimer, Signal

from .. import profiling
from ..market import Alert, Context, MarketData, WatchlistStore
from ..prefs import Prefs

log = logging.getLogger(__name__)

LOG_LINES = 2000        # lines kept for the Log page


def _clock() -> str:
    return time.strftime("%H:%M:%S")


class UiLogHandler(logging.Handler):
    """Sends the app's log messages (INFO and up) to the Log page."""

    def __init__(self, shared: "Shared"):
        super().__init__(logging.INFO)
        self.shared = shared

    def emit(self, record: logging.LogRecord) -> None:
        try:
            text = record.getMessage().splitlines()[0] if record.getMessage() else ""
        except Exception:  # a bad format string must not break the app
            return
        if record.levelno >= logging.WARNING:
            text = f"{record.levelname.capitalize()}: {text}"
        line = f"{time.strftime('%H:%M:%S', time.localtime(record.created))}  {text}"
        self.shared.post(lambda: self.shared.add_log(line))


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


def saved_text(store) -> str:
    """What to say after a change: saved now (and being sent to the addon),
    or waiting to be saved (another task is writing to the database)."""
    # never "saved" before the database confirmed it (report 45 C1)
    from .. import preview
    if preview.active():   # PO 24-12: nothing is sent in preview, say so plainly
        if store.late.pending():
            return ("Waiting to be saved: another task is writing to the database."
                    f" {preview.NOTHING_SENT}.")
        return f"Saved in the app. {preview.NOTHING_SENT}."
    if store.late.pending():
        return ("Waiting to be saved: another task is writing to the database. It is saved"
                " and sent to Price Broker Forever as soon as it can be.")
    return "Saved; sending it to Price Broker Forever..."


REGION_CHANGED = ("The region changed to {region} after this list was read: nothing was"
                  " written. The list is loading again for {region}; try again when it"
                  " shows.")


def stale_region(active: str, region: str | None) -> str:
    """ECO-F4/F5/F9: "" when rows read for `region` may be written now (it is
    still the `active` region), else the text that says why nothing is
    written. Pages keep the region their rows were read for (_shown_region)
    and ask this at click time (rows_stale): a region change (Settings saved,
    reloaded or imported) never writes the rows of one region to another."""
    if region is not None and region == active:
        return ""
    return REGION_CHANGED.format(region=str(active).upper())


def region_view(data, region: str):
    """ECO-F4/F5/F9: a copy of `data` (MarketData) that reads `region`,
    whatever the active region is when it reads. A page takes the region on
    the GUI thread when it starts a load, stamps its rows with it
    (_shown_region) and passes it to the loader, which reads through this
    view: the rows shown are always of the region they are stamped with,
    also when the region changes (even A -> B -> A) while the load runs.
    It is a shallow copy: the other attributes (db_path, name_source) are
    also frozen for that load, which is harmless (a change of name source
    reads again)."""
    view = copy.copy(data)
    view.region = region
    return view


def _active_region(page) -> str:
    data = getattr(page, "data", None) or page.shared.data
    return data.region


def rows_region(page) -> str | None:
    """The region the rows a page shows were read for (its _shown_region;
    None before its first load). An object with no _shown_region at all
    stamps no rows: its rows count as read now, for the active region."""
    return getattr(page, "_shown_region", _active_region(page))


def rows_stale(page) -> str:
    """stale_region for the rows a page shows: "" when they may be written."""
    return stale_region(_active_region(page), rows_region(page))


def _send_lists(shared, on_done) -> None:
    """The export of the list synchronisation: the Send button's function
    (Settings, send_broker_prices)."""
    from .. import listsync, preview
    if preview.active():   # N-05: said once, not tried again (Data.lua is never written)
        on_done(False, f"Data.lua is not written ({preview.DISABLED}).", listsync.SETUP)
        return
    window = getattr(shared, "window", None)
    settings = window.pages.get("settings") if window is not None else None
    if settings is None or not hasattr(settings, "send_broker_prices"):
        on_done(False, "the window is not ready yet.", "busy")
        return
    settings.send_broker_prices(on_done)


def make_list_sync(shared, schedule, after_late=None, settings_rev: int | None = None):
    """The window's ListSync (listsync.py) for shared.store: an export after
    every saved change of a list (store.on_lists_saved), after the late
    writes (late.done(ok), back on the window's thread via shared.post when
    there is one) and after a change of settings (store.settings_changed).
    settings_rev: the revision read before the window's settings were loaded
    (listsync.load_settings); None (tests): the newest recorded."""
    from .. import listsync, preview
    db_path = shared.data.db_path
    known = listsync.read_state(db_path)
    sync = listsync.ListSync(
        shared.store.late, lambda on_done: _send_lists(shared, on_done), schedule,
        lambda text: shared.status.emit(preview.neutral_status(text)),
        read_pending=lambda rev: listsync.read_pending(db_path, rev),
        save_settings_rev=shared.store.settings_changed,
        read_state=lambda: listsync.read_state(db_path),
        settings_rev=(int(settings_rev) if settings_rev is not None else
                      max(known.get("settings_rev", 0), known.get("written_settings_rev", 0))))
    shared.store.on_lists_saved = sync.lists_saved
    post = getattr(shared, "post", None)

    def late_done(ok: bool) -> None:
        sync.late_done(ok)
        if after_late is not None:
            after_late()
    shared.store.late.done = ((lambda ok: post(lambda: late_done(ok))) if post is not None
                              else late_done)
    return sync


class Shared(QObject):
    context_changed = Signal()   # the auction house shown changed
    region_changed = Signal()    # the region changed (Settings saved, reloaded, imported)
    data_changed = Signal()      # a download saved new data, names were found...
    status = Signal(str)         # text for the status bar
    alerts_changed = Signal()
    tasks_changed = Signal()     # a long task started, moved on or ended
    log_added = Signal(str)      # a line for the Log page
    my_auctions_changed = Signal()  # My auctions was analysed again (my_summary)
    _call = Signal(object)

    def __init__(self, db_path: Path, prefs: Prefs, actions: dict[str, Callable] | None = None,
                 region: str = "eu", settings_rev: int | None = None):
        super().__init__()
        self._pool = None  # threads that read for the pages (see background)
        # work / done / failed of the running background jobs, held here so
        # that they are released on the window's thread (see background)
        self._jobs: dict[int, tuple] = {}
        self._job_keys = itertools.count(1)
        self.data = MarketData(Path(db_path), region)
        self.prefs = prefs
        self.actions = actions or {}
        self.data.name_source = prefs["names"]
        self.ctx = Context(prefs["market"] or self.data.home_market(prefs["home_market"]))
        self.store = WatchlistStore(self.data.db_path)
        # Report 45 C1: every saved change of a list or setting reaches
        # Data.lua (listsync.py); a change saved late (a job was writing):
        # the pages read it again.
        self.sync = make_list_sync(
            self, lambda seconds, fn: QTimer.singleShot(int(seconds * 1000), fn),
            after_late=self.data_changed.emit, settings_rev=settings_rev)
        self.alerts: list[Alert] = []
        self.wowhead_seconds: float = 15
        self.crawler = None
        self.window = None  # the main window, for moving between pages
        self.tasks: dict[int, Task] = {}
        self._task_keys = itertools.count(1)
        self._call.connect(lambda fn: fn())
        self.log_lines: deque[str] = deque(maxlen=LOG_LINES)
        self.my_summary: dict | None = None  # of the last My auctions analysis
        self.my_listed: list = []   # its listed auctions (advice, suggested price...)
        from .. import background
        self.heartbeat = QTimer(self, interval=int(background.LOG_SECONDS * 1000))
        self.heartbeat.timeout.connect(self._heartbeat)
        self.heartbeat.start()

    # -- threads -----------------------------------------------------------
    def post(self, fn: Callable[[], None]) -> None:
        """Run fn on the window's thread (safe to call from any thread)."""
        self._call.emit(fn)

    def background(self, work: Callable, done: Callable | None = None,
                   name: str = "work", failed: Callable | None = None,
                   pool: bool = False) -> None:
        """Run work() in a thread, then done(result) on the window's thread
        (failed(message) there if it raised). pool=True: in one of the two
        threads kept for the pages' reads (their database cache stays warm).

        work, done and failed (a page's bound methods and closures, so the page
        and the Qt objects it holds) are held in self._jobs and released on the
        window's thread when the job ends, never in the worker: if the page went
        away meanwhile (a window disposed, the layout switched), the worker
        would otherwise drop the last reference and Qt objects would be
        destroyed outside the window's thread (N-20 review P2-4)."""
        key = next(self._job_keys)
        self._jobs[key] = (work, done, failed)

        def run():
            try:
                with profiling.task(name):  # profiled while profiling is on (Log page)
                    result = self._jobs[key][0]()
                outcome = (True, result)
            except Exception as exc:  # shown, not raised: the window must go on
                log.exception("%s failed", name)
                outcome = (False, f"{name} failed: {exc}")
            self.post(lambda: self._job_finished(key, *outcome))

        if pool:
            if self._pool is None:
                from concurrent.futures import ThreadPoolExecutor

                self._pool = ThreadPoolExecutor(2, thread_name_prefix="page-load")
            self._pool.submit(run)
            return
        threading.Thread(target=run, name=name, daemon=True).start()

    def _job_finished(self, key: int, ok: bool, payload) -> None:
        """On the window's thread: the end of a background job."""
        _work, done, failed = self._jobs.pop(key)
        if ok:
            if done is not None:
                done(payload)
            return
        self.status.emit(payload)
        if failed is not None:
            failed(payload)

    # -- log -----------------------------------------------------------------
    def add_log(self, text: str) -> None:
        """Add a line to the Log page (call on the window's thread)."""
        self.log_lines.append(text)
        self.log_added.emit(text)

    def _heartbeat(self) -> None:
        """Every few seconds, one line per running task: what it is doing
        and for how long, so a long task is seen to be alive."""
        now = time.monotonic()
        every = self.heartbeat.interval() / 1000
        for task in list(self.tasks.values()):
            if now - task.started >= every - 0.5:
                self.add_log(f"{_clock()}  {task.line(now)}")

    # -- long tasks ----------------------------------------------------------
    def start_task(self, title: str, text: str = "") -> Callable:
        """Show a long task in the status bar (call on the window's thread).

        Returns report(text, done=None, total=None), safe to call from any
        thread, and report.end() to remove it. done/total give a progress
        bar; without them the bar just moves to show it is working."""
        key = next(self._task_keys)
        self.tasks[key] = Task(key, title, text)
        self.tasks_changed.emit()
        self.add_log(f"{_clock()}  Started: {title}")

        def update(text, done, total):
            task = self.tasks.get(key)
            if task is not None:
                task.text, task.done, task.total = text, done, total
                self.tasks_changed.emit()

        def report(text: str, done: int | None = None, total: int | None = None) -> None:
            self.post(lambda: update(text, done, total))

        def end() -> None:
            task = self.tasks.pop(key, None)
            if task is not None:
                seconds = int(time.monotonic() - task.started)
                self.add_log(f"{_clock()}  Finished: {title}"
                             f" ({seconds // 60}:{seconds % 60:02d})")
                self.tasks_changed.emit()

        report.end = end
        return report

    def thread_task(self, title: str, text: str = "") -> Callable:
        """start_task for a background thread: report(text, done=None,
        total=None) and report.end() can both be called from any thread."""
        box: dict = {}

        def begin() -> None:
            box["report"] = self.start_task(title, text)

        self.post(begin)

        def report(text: str, done: int | None = None, total: int | None = None) -> None:
            self.post(lambda: box["report"](text, done, total) if "report" in box else None)

        report.end = lambda: self.post(lambda: box["report"].end() if "report" in box else None)
        return report

    def set_log_seconds(self, seconds: float) -> None:
        self.heartbeat.setInterval(int(max(1.0, seconds) * 1000))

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

        self.background(lambda: work(profiling.noting(report)), finished, title, broke)

    def busy(self, title: str) -> bool:
        return any(t.title == title for t in self.tasks.values())

    def action(self, name: str, *args) -> None:
        fn = self.actions.get(name)
        if fn is not None:
            fn(*args)

    # -- context -----------------------------------------------------------
    def set_region(self, region: str) -> bool:
        """The region the app reads and writes (Settings). Every way the
        region changes comes here (app.apply_config: Settings saved,
        reloaded or imported). Pages read again, and until they show the rows
        of the new region their actions refuse the old rows (stale_region).
        True when it changed."""
        if region == self.data.region:
            return False
        self.data.region = region
        self.region_changed.emit()
        return True

    def set_context(self, market: str) -> None:
        """Show another market (auction house of a server type and faction)."""
        if not market or market == self.ctx.market:
            return
        self.ctx = Context(market)
        self.prefs["market"] = market
        self.context_changed.emit()

    def queue_to_sell(self, item_id: int, suffix: str | None = "", units: int | None = None,
                      *, market: str | None, region: str | None = None) -> str:
        """Put an item in the sell queue of Price Broker Forever (it shows the
        queue first in the game) and send it to the addon now. `market` is
        the market of the row it comes from (report 45, PO decision 14): never
        the market the window shows; an unknown market adds nothing. An item
        already queued is kept as it is. `region`: the region the row was
        read for (ECO-F5); another one than the active region adds nothing.
        None: the active region (a row read at click time). Returns the
        message shown."""
        from .. import markets, sellqueue
        if region is not None:
            stale = stale_region(self.data.region, region)
            if stale:
                self.status.emit(stale)
                return stale
        what = {"item_id": int(item_id), "suffix": suffix or "", "units": units,
                "market": market or ""}
        plan = sellqueue.plan(self.data.sell_queue(), [what])
        where = markets.name(market) if market and markets.is_market(market) else ""
        if plan["skipped"]:
            text = ("Not added to the sell queue: the auction house of this row is not known."
                    " Add it from a row of its own auction house (My auctions, In your bags)"
                    " or from the item sheet.")
        elif plan["kept"] or plan["conflict"]:
            text = (f"Already in the sell queue of {where}: kept as it is (remove it in Sell,"
                    " Sell queue to change it).")
        else:
            self.apply_queue(plan)
            again = " again (it was posted already)" if plan["rearm"] else ""
            text = (f"Added to the sell queue of {where}{again}, at Price Broker's live price."
                    f" {saved_text(self.store)}")
        self.status.emit(text)
        return text

    def queue_plan(self, wanted: list[dict]) -> dict:
        """What adding these rows would do to the sell queue (sellqueue.plan)."""
        from .. import sellqueue
        return sellqueue.plan(self.data.sell_queue(), wanted)

    def apply_queue(self, plan: dict, region: str | None = None) -> int:
        """Adds the new and re-armed entries of a plan (each once); Data.lua
        is written once after them (listsync.py). Returns how many were
        written (saved now or waiting to be saved: see saved_text).
        `region`: the region the rows were read for (ECO-F5); another one
        than the active region writes nothing (0). None: the active one."""
        if region is not None:
            stale = stale_region(self.data.region, region)
            if stale:
                self.status.emit(stale)
                return 0
        rows = plan["new"] + plan["rearm"]
        with self.sync.batch():
            for r in rows:
                self.store.add_to_sell_queue(self.data.region, r["market"], int(r["item_id"]),
                                             r.get("suffix") or "", r.get("units"))
        if rows:
            self.send_queue()
        return len(rows)

    def send_queue(self) -> None:
        """The Sell queue page and Today read the queue again (Data.lua is
        written by the list synchronisation once the change is saved)."""
        # The Sell queue page must read the queue again: shown once, it kept the
        # list of its first visit and did not show the items added later.
        self.mark_dirty("home", "portfolio", "sellqueue")
        if self.window is not None and self.window.current_page() is \
                self.window.pages.get("sellqueue"):
            self.window.refresh_current()

    def settings_changed(self) -> None:
        """A setting Data.lua is written with changed (budget, your auction
        house; Settings saved: app.py): newer settings revision, export."""
        self.sync.settings_changed()

    def quit_check(self, parent=None, action: str = "quit") -> bool:
        """Before the app quits: the changes still being saved are waited for
        and Data.lua is written once more if it misses any (listsync.flush).
        True to quit; when something is still not saved or not sent, asks.
        action: "quit", or "switch" (the layout switch, a restart: UX N-10),
        only the dialog's words change."""
        from .. import preview
        if preview.active():   # N-05: nothing is exported in preview, nothing to flush
            return True
        settings = self.window.pages.get("settings") if self.window is not None else None
        if settings is None or not hasattr(settings, "export_now"):
            return True
        problems = self.sync.flush(settings.export_now)
        if not problems:
            return True
        from PySide6.QtWidgets import QMessageBox
        title, ask = (("Switch the layout", "Switch anyway?") if action == "switch"
                      else ("Quit Auction Forever", "Quit anyway?"))
        answer = QMessageBox.warning(
            parent, title,
            "\n\n".join(problems) + "\n\n" + ask,
            QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel)
        return answer == QMessageBox.Yes

    def context_text(self) -> str:
        return self.ctx.name + " auction house"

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

    def mark_dirty(self, *pages: str) -> None:
        """These pages read their data again the next time they are shown."""
        if self.window is not None:
            self.window.dirty.update(pages)

    # -- alerts ------------------------------------------------------------
    def check_flip_notices(self) -> list[dict]:
        """Good flips of my auction house not notified yet (once per item and
        computation)."""
        from .. import alerts
        if not alerts.NOTIFY_FLIPS:
            return []
        try:
            rows = self.data.flip_notices(self.data.home_market(), int(alerts.NOTIFY_MIN_PROFIT))
        except Exception:
            log.exception("Checking the flips failed")
            return []
        seen = dict(self.prefs["flips_notified"] or {})
        new = []
        for r in rows:
            key = f"{r['item_id']}:{r['suffix']}"
            if seen.get(key) == r.get("computed_at"):
                continue
            seen[key] = r.get("computed_at")
            r["name"] = self.data.display_name(r) if hasattr(self.data, "display_name") \
                else (r.get("name") or f"Item {r['item_id']}")
            r["units"], r["profit"] = r.get("flip_units") or 0, r.get("flip_profit") or 0
            r["max_buy"] = r.get("flip_max_buy") or 0
            new.append(r)
        if new:
            self.prefs["flips_notified"] = dict(list(seen.items())[-500:])
        return new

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
