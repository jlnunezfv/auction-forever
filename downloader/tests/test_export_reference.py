"""UX N-06: behaviour reference of the Data.lua export, recorded BEFORE the
export was moved out of the GUI (gui/page_settings.py -> listexport.py).

Plan 25 §12 (advisor condition 2): the reference is independent of the new
function. Every test drives the app only through the entry points that
existed before the extraction:

* SettingsPage.send_broker_prices / export_now / _export_job (the real
  methods, on a page stub that has exactly the attributes the page has),
* core._send_lists, core.make_list_sync (ListSync), Shared.quit_check,
  Shared.queue_to_sell / settings_changed (the real methods),
* the real handlers of the pages (Send buttons of the sell queue and the
  craft list, remove / clear, the budget picker, "My auction house"),
* broker_export.export_after_download and statsjob.run (the background path),
* a real MainWindow (offscreen) for the Send button, _send_lists and quit,

and records what can be observed from outside: the Data.lua bytes (sha256
and the file itself, in tests/data/export_reference/lua/), the .toc, the
export status file (price-broker-export.json), listsync.state, the
publications recorded, the (ok, text, kind) tuples given to on_done, the
texts shown (broker_status, status bar, page labels), the files in the
addon folder and the data folder and the preferences.

Fictitious data only and a fixed clock (time.time, and time.localtime /
strftime give UTC times, so no TZ / tzset: the reference runs on Windows
too): every run gives the same bytes on every machine. Paths are recorded
as <ROOT>/... with "/" separators; of the preferences file only the keys the
export reads are recorded (the window also writes its layout there, which
depends on the machine's fonts).

To record the reference again (ONLY from code whose behaviour is the
reference, never to make a refactor pass):

    AF_UPDATE_EXPORT_REFERENCE=1 python -m pytest -q tests/test_export_reference.py

docs/audit/desktop-ux-n06/EXPORT_INVENTORY.md lists every export path and
which test covers it.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
import time
from pathlib import Path
from types import MethodType
from types import SimpleNamespace as NS

import pytest

from auction_forever import autoflip_lock, broker_export as be, dbfiles, listsync, tuning
from auction_forever.gui import core
from auction_forever.gui.page_settings import SettingsPage
from auction_forever.market import MarketData, WatchlistStore
import test_integrity_app as harness
from test_integrity_app import HOME, OTHER, REGION, kpi, lock_lists

env = harness.env   # the fixture of the report 45 harness (fictitious history.db)

NOW = 1_797_700_000          # the fixed clock (2026-12-19 17:06:40 UTC)
REF = Path(__file__).resolve().parent / "data" / "export_reference"
UPDATE = os.environ.get("AF_UPDATE_EXPORT_REFERENCE") == "1"
# The keys of prefs.json the export reads (home market, budget) and the
# budget's horizon; the rest (window layout, column widths) is the machine's.
EXPORT_PREFS = ("home_market", "flip_budget", "flip_budget_hours")
BUSY_TITLE = "Preparing the database"


# -- the controlled clock and the settings ---------------------------------------------------
@pytest.fixture(autouse=True)
def intent_ids(monkeypatch):
    """B2a (#165): an addition to the buy list gets an intent id that ends in
    eight random hex digits (autospend.new_intent_id, uuid4). Fixed here, like
    the clock: the n-th id of a test ends in n, so the files are the same on
    every run."""
    import uuid as real_uuid

    from auction_forever import autospend
    seq = iter(range(1, 1_000_000))
    monkeypatch.setattr(autospend, "uuid", NS(
        uuid4=lambda: real_uuid.UUID(int=next(seq) << 96)))


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    """time.time() is NOW (it moves only when a test says so); localtime and
    strftime without a time read it too. The local time is UTC through the
    functions the app calls (time.localtime / strftime), not through TZ and
    time.tzset (Unix only): the same texts on every machine and on Windows."""
    now = NS(t=float(NOW))
    real_gmtime, real_strftime = time.gmtime, time.strftime
    monkeypatch.setattr(time, "time", lambda: now.t)
    monkeypatch.setattr(time, "localtime",
                        lambda secs=None: real_gmtime(now.t if secs is None else secs))
    monkeypatch.setattr(time, "strftime",
                        lambda fmt, t=None: real_strftime(fmt, real_gmtime(now.t)
                                                          if t is None else t))
    tuning.apply({})              # the default settings, whatever ran before
    assert autoflip_lock.LOCKED is True
    yield now
    tuning.apply({})


def seed(conn) -> None:
    """Two markets with statistics (fictitious items and prices)."""
    kpi(conn, 2449, price_24h_80=145, p50=120, rec_price=140, sell_when="now")
    kpi(conn, 765, price_24h_80=45, p50=44)
    kpi(conn, 2772, scope=OTHER, price_24h_80=610, p50=600)


# -- the window, as the app wires the export ---------------------------------------------------
class App:
    """The real SettingsPage export methods on a page stub (exactly the
    attributes the page uses), the real core functions on a Shared stub,
    and the real ListSync. run_task runs the job at once on this thread
    (mode "now"), keeps it for later (mode "later": run_jobs) or runs it in
    a thread (mode "thread"); like Shared.run_task, an exception of the job
    calls failed(f"{title} failed: {exc}"). `region` is the region of the
    settings (the "config" action, read when called; None: no such action)."""

    def __init__(self, env, prefs: dict | None = None, mode: str = "now",
                 folder: Path | None | str = "default", settings_rev: int | None = None,
                 region: str | None = REGION):
        self.env = env
        self.mode = mode
        self.region = region
        self.folder = env.folder if folder == "default" else folder
        self.busy: set[str] = set()
        self.broker_status: list[str] = []
        self.said: list[str] = []
        self.tasks: list[tuple] = []
        self.jobs: list = []
        self.threads: list[threading.Thread] = []
        self.retries: list = []
        self.shown = 0
        self.dialogs: list[str] = []
        page = NS(_broker_folder=lambda: self.folder,
                  broker_status=NS(setText=self.broker_status.append),
                  prefs={"home_market": HOME, "flip_budget": 0, **(prefs or {})},
                  data=NS(db_path=env.path), _show_broker=self._show)
        page.shared = NS(busy=lambda title: title in self.busy,
                         actions=({"config": lambda: NS(region=self.region)}
                                  if region is not None else {}),
                         run_task=self._run_task)
        for name in ("send_broker_prices", "export_now", "_export_job"):
            setattr(page, name, MethodType(getattr(SettingsPage, name), page))
        self.page = page
        store = WatchlistStore(env.path)
        window = NS(pages={"settings": page}, current_page=lambda: None,
                    refresh_current=lambda: None)
        sh = NS(store=store, data=MarketData(env.path, REGION), ctx=NS(market=HOME),
                window=window, status=NS(emit=self.said.append), mark_dirty=lambda *_p: None,
                prefs=page.prefs, set_context=lambda _m: None)
        for name in ("queue_to_sell", "queue_plan", "apply_queue", "send_queue",
                     "settings_changed", "quit_check"):
            setattr(sh, name, MethodType(getattr(core.Shared, name), sh))
        sh.sync = core.make_list_sync(sh, self._schedule, settings_rev=settings_rev)
        page.shared.sync = sh.sync   # the page exports with the window's settings revision
        self.shared = sh

    # the window's services
    def _show(self) -> None:
        self.shown += 1

    def _schedule(self, seconds: float, fn) -> None:
        """ListSync's timers: at once (no wait); a retry is only kept."""
        if seconds < listsync.RETRY_SECONDS:
            fn()
        else:
            self.retries.append(fn)

    def _run_task(self, title, work, done=None, failed=None, text="starting") -> None:
        self.tasks.append((title, text))

        def run():
            try:
                result = work(None)
            except Exception as exc:   # Shared.background
                if failed is not None:
                    failed(f"{title} failed: {exc}")
                return
            if done is not None:
                done(result)
        if self.mode == "later":
            self.jobs.append(run)
        elif self.mode == "thread":
            t = threading.Thread(target=run)
            self.threads.append(t)
            t.start()
        else:
            run()

    def run_jobs(self, order=None) -> None:
        jobs, self.jobs = self.jobs, []
        for i in (order if order is not None else range(len(jobs))):
            jobs[i]()

    def wait_threads(self) -> None:
        for t in self.threads:
            t.join(30)
        self.threads = []

    def settle(self) -> None:
        self.shared.store.late.wait(10)


class Case:
    """The record of one case: a step per observation, compared with (or
    written to) tests/data/export_reference/<name>.json."""

    def __init__(self, name: str, env):
        self.name, self.env, self.steps = name, env, []
        self.prefs_file = env.root / "prefs.json"

    def norm(self, value):
        root = str(self.env.root)
        if isinstance(value, str):   # "/" on every OS (no other text has a backslash)
            return value.replace(root, "<ROOT>").replace("\\", "/")
        if isinstance(value, (list, tuple)):
            return [self.norm(v) for v in value]
        if isinstance(value, dict):
            return {str(k): self.norm(v) for k, v in value.items()}
        return value

    def lua(self, path: Path):
        if not path.exists():
            return None
        raw = path.read_bytes()
        sha = hashlib.sha256(raw).hexdigest()
        assert str(self.env.root).encode() not in raw   # no machine path in the file
        golden = REF / "lua" / f"{sha[:16]}.lua"
        if UPDATE:
            golden.parent.mkdir(parents=True, exist_ok=True)
            golden.write_bytes(raw)
        else:
            assert golden.exists(), f"{self.name}: Data.lua {sha} is not in the reference"
            assert golden.read_bytes() == raw   # .gitattributes: kept byte for byte
        return sha

    def state(self) -> dict:
        env, folder = self.env, self.env.folder
        files = sorted(p.name for p in folder.iterdir()) if folder.exists() else None
        toc = folder / f"{be.DATA_ADDON}.toc"
        data_files = sorted(p.name for p in env.root.iterdir()
                            if not p.name.endswith(("-wal", "-shm", "-journal")))
        status = be.load_status(env.root) or None
        conn = sqlite3.connect(env.path)
        try:
            dbfiles.attach_all(conn, env.path)
            pubs = [list(r) for r in conn.execute(
                "SELECT generated_at, written_at, outcome, error FROM sync_publish_log"
                " ORDER BY id")]
        finally:
            conn.close()
        return {"data_lua_sha256": self.lua(folder / "Data.lua"),
                "toc_sha256": (hashlib.sha256(toc.read_bytes()).hexdigest()
                               if toc.exists() else None),
                "addon_folder_files": files,
                "data_dir_files": data_files,
                "status_file": status,
                "listsync": listsync.read_state(env.path),
                "publications": pubs,
                "prefs_file": self.prefs()}

    def prefs(self) -> dict | None:
        if not self.prefs_file.exists():
            return None
        saved = json.loads(self.prefs_file.read_text())
        return {k: saved[k] for k in EXPORT_PREFS if k in saved}

    def step(self, label: str, **events) -> dict:
        record = {"step": label, **self.state(), **events}
        record = self.norm(record)
        self.steps.append(record)
        return record

    def check(self) -> None:
        path = REF / f"{self.name}.json"
        text = json.dumps({"case": self.name, "steps": self.steps}, indent=1, sort_keys=True)
        if UPDATE:
            REF.mkdir(parents=True, exist_ok=True)
            path.write_text(text + "\n", encoding="utf-8")
            return
        assert path.exists(), f"no reference for {self.name}"
        golden = json.loads(path.read_text(encoding="utf-8"))
        assert json.loads(text) == golden


def taken(app: App) -> dict:
    """What the window showed since the last call (then forgets it)."""
    out = {"broker_status": list(app.broker_status), "status_bar": list(app.said),
           "tasks": [list(t) for t in app.tasks], "show_broker_calls": app.shown,
           "retries_waiting": len(app.retries)}
    app.broker_status.clear()
    app.said.clear()
    app.tasks.clear()
    app.shown = 0
    return out


def recorder():
    out: list = []
    return out, lambda *a: out.append(list(a))


# == 1. manual export ==========================================================================
def test_manual_export(env):
    """Settings > Send prices now (send_broker_prices), export_now and _export_job."""
    seed(env.conn)
    case = Case("manual_export", env)
    app = App(env, prefs={"flip_budget": 250000})
    case.step("start", **taken(app))
    done, cb = recorder()
    app.page.send_broker_prices(cb)
    case.step("send_broker_prices", on_done=done, **taken(app))
    app.page.send_broker_prices()                        # the button: no on_done
    case.step("send_broker_prices without on_done", **taken(app))
    result = app.page.export_now()
    case.step("export_now", result=list(result), **taken(app))
    job = app.page._export_job()
    assert callable(job)
    case.step("job built, not run", **taken(app))
    case.step("job run", result=list(job(None)), **taken(app))
    case.check()


# == 2. automatic export after download + recompute =============================================
def test_automatic_export_after_download_and_recompute(tmp_path, clock):
    """statsjob.run (the statistics process, in-process here) computes the
    statistics of a fictitious download and calls export_after_download."""
    from auction_forever import statsjob
    from auction_forever.config import Config
    from test_background import _db_with_market, _never, _quiet
    db_path = tmp_path / "history.db"
    _db_with_market(db_path)
    addons = tmp_path / "_forever_" / "Interface" / "AddOns"
    addons.mkdir(parents=True)
    (tmp_path / "prefs.json").write_text(json.dumps({"home_market": "pve_alliance",
                                                     "flip_budget": 120000}))
    fake = NS(root=tmp_path, path=db_path, folder=addons / be.DATA_ADDON)
    case = Case("auto_export_statsjob", fake)
    case.step("start")
    cfg = Config(region="eu", wow_addons_path=str(addons))
    result = statsjob.run(_quiet, _never, str(db_path), cfg, str(tmp_path), force=True,
                          settings_rev=5)
    assert result.ran
    case.step("statistics run", broker=result.broker, more_pending=result.more_pending)
    clock.t += 600
    result = statsjob.run(_quiet, _never, str(db_path), cfg, str(tmp_path), force=True,
                          settings_rev=4)    # a run with older settings: left out
    case.step("statistics run with older settings", broker=result.broker, ran=result.ran)
    off = Config(region="eu", wow_addons_path=str(addons), broker_enabled=False)
    result = statsjob.run(_quiet, _never, str(db_path), off, str(tmp_path), force=True,
                          settings_rev=6)
    case.step("statistics run, broker disabled", broker=result.broker, ran=result.ran)
    case.check()


def test_export_after_download_outcomes(env, clock):
    """export_after_download directly: written, stale, not set up, failed."""
    seed(env.conn)
    case = Case("export_after_download", env)
    (env.root / "prefs.json").write_text(json.dumps({"home_market": OTHER, "flip_budget": 9900}))
    cfg = NS(broker_enabled=True, broker_data_path=str(env.folder), wow_addons_path="",
             region=REGION)
    r = be.export_after_download(env.conn, cfg, env.root, env.root, settings_rev=7)
    case.step("written", result=r is not None)
    r = be.export_after_download(env.conn, cfg, env.root, env.root, settings_rev=3)
    case.step("older settings: stale", result=r is not None)
    r = be.export_after_download(env.conn, NS(**(vars(cfg) | {"broker_data_path": ""})),
                                 env.root, env.root)
    case.step("no folder: nothing", result=r is not None)
    r = be.export_after_download(env.conn, NS(**(vars(cfg) | {"broker_enabled": False})),
                                 env.root, env.root, settings_rev=8)
    case.step("disabled: nothing", result=r is not None)
    bad = NS(**(vars(cfg) | {"broker_data_path": str(env.root / "Wrong")}))
    r = be.export_after_download(env.conn, bad, env.root, env.root, settings_rev=8)
    case.step("bad folder: failed, remembered", result=r is not None)
    case.check()


# == 3. lists: add / edit / remove / clear ======================================================
def test_lists_buy_list(env):
    from auction_forever.gui.page_portfolio import PortfolioPage
    seed(env.conn)
    case = Case("lists_buy_list", env)
    app = App(env)
    sh = app.shared
    sh.store.add_shopping(REGION, HOME, 765, "", 40, 100, 80)
    app.settle()
    case.step("add", **taken(app))
    sh.store.add_shopping(REGION, HOME, 765, "", 42, 50, 85, "a note")
    app.settle()
    case.step("edit", **taken(app))
    sh.store.add_shopping(REGION, OTHER, 2772, "", 500, 5, 600)
    app.settle()
    case.step("add another market", **taken(app))
    info: list = []
    PortfolioPage._remove_entries(NS(shared=sh, data=NS(region=REGION), refresh=lambda: None,
                                     shop_info=NS(setText=info.append)),
                                  [{"market": HOME, "item_id": 765, "suffix": ""},
                                   {"market": OTHER, "item_id": 2772, "suffix": ""}])
    app.settle()
    case.step("remove both (clear)", page_text=info, **taken(app))
    case.check()


def test_lists_sell_queue(env, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    from auction_forever.gui.page_sellqueue import SellQueuePage
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *_a, **_k: QMessageBox.Yes))
    seed(env.conn)
    case = Case("lists_sell_queue", env)
    app = App(env)
    sh = app.shared
    said = sh.queue_to_sell(2449, "", None, market=HOME)
    app.settle()
    case.step("add", returned=said, **taken(app))
    said = sh.queue_to_sell(765, "", 20, market=HOME)
    app.settle()
    case.step("add with units", returned=said, **taken(app))
    sh.store.remove_from_sell_queue(REGION, HOME, 765, "")
    sh.store.add_to_sell_queue(REGION, HOME, 765, "", 5)
    app.settle()
    case.step("edit (remove and add again)", **taken(app))
    page = NS(shared=sh, data=NS(region=REGION), refresh=lambda: None)
    SellQueuePage._remove(page, {"market": HOME, "item_id": 2449, "suffix": ""}, refresh=False)
    app.settle()
    case.step("remove", **taken(app))
    SellQueuePage._clear(page)
    app.settle()
    case.step("clear", **taken(app))
    note: list = []
    SellQueuePage._send(NS(shared=sh, note=NS(setText=note.append)))
    case.step("Send button", page_text=note, **taken(app))
    case.check()


def test_lists_craft(env, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from auction_forever.gui.page_crafting import CraftingPage
    seed(env.conn)
    case = Case("lists_craft", env)
    app = App(env)
    sh = app.shared
    sh.store.set_craft(REGION, HOME, 3275, 4)
    app.settle()
    case.step("add", **taken(app))
    sh.store.set_craft(REGION, HOME, 3275, 9)
    app.settle()
    case.step("edit", **taken(app))
    sh.store.set_craft(REGION, HOME, 3276, 2)
    sh.store.set_craft(REGION, HOME, 3276, 0)
    app.settle()
    case.step("add and remove", **taken(app))
    # ECO-F3 (#185): Clear writes only for the region and market shown, after
    # a confirmation (answered Yes here); the stub shows the one recipe left
    page = NS(shared=NS(store=sh.store, ctx=NS(market=HOME), window=sh.window, sync=sh.sync),
              data=NS(region=REGION), refresh=lambda: None,
              send_button=NS(setEnabled=lambda _b: None), plan_info=NS(setText=[].append),
              _refused=lambda: False, _shown_context=(REGION, HOME),
              plan=NS(rows=lambda: [{"item_id": 3275}]))
    asked: list = []
    monkeypatch.setattr(QMessageBox, "question", staticmethod(
        lambda *a, **_k: asked.append(a[1]) or QMessageBox.Yes))
    CraftingPage._clear(page)
    assert asked == ["Clear the craft list"]
    app.settle()
    case.step("clear", **taken(app))
    info: list = []
    page.plan_info = NS(setText=info.append)
    CraftingPage._send(page)
    case.step("Send button", page_text=info, **taken(app))
    case.check()


def test_lists_bulk_change_is_one_export(env):
    seed(env.conn)
    case = Case("lists_bulk", env)
    app = App(env)
    sh = app.shared
    with sh.sync.batch():
        for item in (2449, 765):
            sh.store.add_to_sell_queue(REGION, HOME, item, "", None)
        sh.store.add_shopping(REGION, HOME, 765, "", 40, 100, 80)
        app.settle()
        case.step("inside the batch", **taken(app))
    app.settle()
    case.step("after the batch", **taken(app))
    case.check()


# == 4. export at start and at quit =============================================================
def test_export_at_start_resync(env):
    """The app's start (gui/app.py: backfilled -> shared.sync.check()):
    changes saved before the last quit and not sent are sent."""
    seed(env.conn)
    case = Case("start_resync", env)
    first = App(env)
    first.page.send_broker_prices()
    case.step("an export of the last session", **taken(first))
    env.conn.execute("INSERT INTO my_sell_queue (region, market, item_id, suffix, position,"
                     " added_at) VALUES (?,?,?,?,?,?)", (REGION, HOME, 2449, "", 1, NOW))
    env.conn.commit()                                   # saved, never sent (the app quit)
    app = App(env, settings_rev=listsync.read_settings_rev(env.path))
    case.step("new window, before the check", pending=listsync.read_pending(
        env.path, app.shared.sync.settings_rev), **taken(app))
    app.shared.sync.check()
    case.step("check at start", **taken(app))
    app.shared.sync.check()
    case.step("check again: nothing to send", **taken(app))
    case.check()


def test_export_at_quit(env, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    asked: list = []
    answer = {"value": QMessageBox.Cancel}
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(
        lambda _p, title, text, *_a: (asked.append([title, text]), answer["value"])[1]))
    seed(env.conn)
    case = Case("quit", env)
    app = App(env, mode="later")
    sh = app.shared
    case.step("nothing pending: quit", quit=sh.quit_check(None), asked=list(asked), **taken(app))
    sh.queue_to_sell(2449, "", None, market=HOME)      # its export is still in flight
    app.settle()
    case.step("export in flight", pending=sh.sync.pending(), **taken(app))
    case.step("quit flushes", quit=sh.quit_check(None), asked=list(asked), **taken(app))
    app.run_jobs()                                       # the old job ends after quit wrote
    case.step("the job in flight ends", **taken(app))
    # a failing write at quit: asked, Cancel keeps the app open
    sh.queue_to_sell(765, "", None, market=HOME)
    real = be._write_temp
    monkeypatch.setattr(be, "_write_temp", lambda *_a: (_ for _ in ()).throw(
        OSError("disk full (test)")))
    case.step("quit, write fails, Cancel", quit=sh.quit_check(None), asked=list(asked),
              **taken(app))
    answer["value"] = QMessageBox.Yes
    case.step("quit, write fails, Yes", quit=sh.quit_check(None), asked=list(asked),
              **taken(app))
    monkeypatch.setattr(be, "_write_temp", real)
    app.jobs.clear()
    case.step("quit, write works", quit=sh.quit_check(None), asked=list(asked), **taken(app))
    # no window / no settings page: nothing exported, quit allowed
    sh.window = None
    case.step("quit without a window", quit=sh.quit_check(None), **taken(app))
    case.check()


# == 5. market and budget changes ==============================================================
def test_market_change(env):
    seed(env.conn)
    case = Case("market_change", env)
    app = App(env)
    app.page.send_broker_prices()
    case.step("first export", **taken(app))
    page = NS(home_market=NS(currentData=lambda: OTHER), prefs=app.page.prefs,
              shared=app.shared, data=NS(home_market=lambda: HOME))
    SettingsPage._home_market_picked(page)
    case.step("My auction house -> other market", prefs=dict(app.page.prefs), **taken(app))
    SettingsPage._home_market_picked(page)
    case.step("picked again (no change)", prefs=dict(app.page.prefs), **taken(app))
    page.home_market = NS(currentData=lambda: "")
    SettingsPage._home_market_picked(page)
    case.step("My auction house -> automatic", prefs=dict(app.page.prefs), **taken(app))
    case.check()


def test_budget_change(env):
    from auction_forever.gui.page_lists import OpportunitiesPage
    seed(env.conn)
    case = Case("budget_change", env)
    app = App(env)
    app.page.send_broker_prices()
    case.step("first export", **taken(app))
    gold = {"v": 12}
    page = NS(budget=NS(value=lambda: gold["v"]), prefs=app.page.prefs, shared=app.shared,
              horizon=NS(currentData=lambda: 8), _pick=lambda: None)
    OpportunitiesPage._budget_changed(page)
    case.step("budget 12 g", prefs=dict(app.page.prefs), **taken(app))
    OpportunitiesPage._budget_changed(page)
    case.step("same budget", prefs=dict(app.page.prefs), **taken(app))
    gold["v"] = 0.5
    OpportunitiesPage._budget_changed(page)
    case.step("budget 50 s (decimals)", prefs=dict(app.page.prefs), **taken(app))
    for bad in (None, "x"):
        app.page.prefs["flip_budget"] = bad
        case.step(f"unreadable budget {bad!r}", result=list(app.page.export_now()),
                  **taken(app))
    case.check()


# == 6. concurrency and order ==================================================================
def test_concurrent_exports(env, monkeypatch):
    """Two Sends at once (two threads), both past the read before either
    writes: both are written (same inputs), one file, generation 2."""
    seed(env.conn)
    case = Case("concurrent", env)
    app = App(env, mode="thread")
    gate = threading.Barrier(2, timeout=20)
    real = be.collect

    def collect(*a, **k):
        data = real(*a, **k)
        gate.wait()
        return data
    monkeypatch.setattr(be, "collect", collect)
    done, cb = recorder()
    app.page.send_broker_prices(cb)
    app.page.send_broker_prices(cb)
    app.wait_threads()
    events = taken(app)
    events["broker_status"].sort()
    case.step("two at once", on_done=sorted(done), **events)
    case.check()


def test_change_during_an_export_is_sent_after_it(env):
    seed(env.conn)
    case = Case("change_during_export", env)
    app = App(env, mode="later")
    sh = app.shared
    sh.queue_to_sell(2449, "", None, market=HOME)
    app.settle()
    case.step("first change, export in flight", jobs=len(app.jobs), **taken(app))
    sh.queue_to_sell(765, "", None, market=HOME)
    app.settle()
    case.step("second change meanwhile", jobs=len(app.jobs), **taken(app))
    app.run_jobs()
    case.step("first export ends", jobs=len(app.jobs), **taken(app))
    app.run_jobs()
    case.step("second export ends", jobs=len(app.jobs), **taken(app))
    case.check()


def test_export_during_a_settings_change(env):
    """The job reads settings_rev on the window's thread when it is built; a
    settings change before it runs makes it older: refused (stale_settings),
    and the export with the new settings is written."""
    seed(env.conn)
    case = Case("settings_change_during_export", env)
    app = App(env, mode="later")
    done, cb = recorder()
    app.page.send_broker_prices(cb)                     # built with the old revision
    case.step("Send, in flight", **taken(app))
    rev = app.shared.settings_changed()                 # Settings saved (app.py apply_config)
    case.step("settings saved", rev=rev, jobs=len(app.jobs), **taken(app))
    app.run_jobs([1, 0])                                # the new one first, then the old one
    case.step("both end", on_done=done, **taken(app))
    case.check()


def test_older_export_finishing_after_a_newer_one(env, monkeypatch):
    """Export A reads the lists, export B (after a change) reads and writes,
    then A gets to write: refused (StaleExport), B's file is kept."""
    seed(env.conn)
    case = Case("older_after_newer", env)
    app = App(env, mode="later")
    done, cb = recorder()
    real = be.collect
    state = {"inside": False}

    def collect_then_b(*a, **k):
        data = real(*a, **k)
        if not state["inside"]:
            state["inside"] = True
            env.conn.execute("INSERT INTO my_sell_queue (region, market, item_id, suffix,"
                             " position, added_at) VALUES (?,?,?,?,?,?)",
                             (REGION, HOME, 765, "", 1, NOW))
            env.conn.commit()
            app.page.send_broker_prices(cb)              # export B
            app.run_jobs()
        return data
    app.page.send_broker_prices(cb)                      # export A
    monkeypatch.setattr(be, "collect", collect_then_b)
    app.run_jobs()
    case.step("A refused, B kept", on_done=done, **taken(app))
    monkeypatch.setattr(be, "collect", real)
    # the same through the list synchronisation: refused, then checks again
    app.mode = "now"
    app.shared.sync._sent(*done[0])
    case.step("ListSync after the refusal", **taken(app))
    case.check()


# == 7. failures ===============================================================================
def test_write_failure_and_recovery(env, monkeypatch):
    seed(env.conn)
    case = Case("write_failure", env)
    app = App(env)
    app.page.send_broker_prices()
    case.step("a good export", **taken(app))
    real = be._write_temp
    monkeypatch.setattr(be, "_write_temp", lambda *_a: (_ for _ in ()).throw(
        OSError("disk full (test)")))
    done, cb = recorder()
    app.page.send_broker_prices(cb)
    case.step("write fails", on_done=done, **taken(app))
    app.shared.queue_to_sell(2449, "", None, market=HOME)   # ListSync: failed, retry kept
    app.settle()
    case.step("list change, write fails", **taken(app))
    monkeypatch.setattr(be, "_write_temp", real)
    retry = app.retries.pop()
    retry()
    case.step("retry succeeds", **taken(app))
    done.clear()
    app.page.send_broker_prices(cb)
    case.step("Send again", on_done=done, **taken(app))
    # an unexpected error of the job (not an export error): run_task's failed()
    monkeypatch.setattr(be, "collect", lambda *_a, **_k: (_ for _ in ()).throw(
        ValueError("unexpected (test)")))
    done.clear()
    app.page.send_broker_prices(cb)
    case.step("the job raises", on_done=done, **taken(app))
    case.check()


@pytest.mark.parametrize("which", ["none", "wrong_name", "addon_itself"])
def test_incomplete_or_invalid_config(env, which, tmp_path):
    seed(env.conn)
    folder = {"none": None, "wrong_name": env.root / "SomeFolder",
              "addon_itself": env.folder.parent / be.ADDON}[which]
    case = Case(f"setup_{which}", env)
    app = App(env, folder=folder)
    done, cb = recorder()
    app.page.send_broker_prices(cb)
    case.step("Send", on_done=done, **taken(app))
    case.step("export_now", result=list(app.page.export_now()), **taken(app))
    case.step("job", result=list(app.page._export_job()), **taken(app))
    app.shared.queue_to_sell(2449, "", None, market=HOME)
    app.settle()
    case.step("list change", **taken(app))
    app.shared.queue_to_sell(765, "", None, market=HOME)
    app.settle()
    case.step("another list change (said once)", **taken(app))
    app.busy.add(BUSY_TITLE)                 # the folder is checked before "preparing"
    done.clear()
    app.page.send_broker_prices(cb)
    case.step("Send while preparing the database", on_done=done, **taken(app))
    case.check()


def test_busy_database(env, monkeypatch):
    seed(env.conn)
    case = Case("busy", env)
    app = App(env)
    app.busy.add(BUSY_TITLE)
    done, cb = recorder()
    app.page.send_broker_prices(cb)
    case.step("Preparing the database: Send", on_done=done, **taken(app))
    case.step("export_now", result=list(app.page.export_now()), **taken(app))
    app.shared.queue_to_sell(2449, "", None, market=HOME)
    app.settle()
    case.step("list change while preparing", **taken(app))
    app.busy.clear()
    app.retries.pop()()
    case.step("retry after it ends", **taken(app))
    # the window is not ready (no settings page yet): _send_lists
    done.clear()
    core._send_lists(NS(window=None), cb)
    core._send_lists(NS(window=NS(pages={})), cb)
    case.step("_send_lists without a window / page", on_done=done)
    # addon.db locked by another writer: the export cannot take the guard
    monkeypatch.setattr(listsync, "GUARD_SECONDS", 0.2)
    env.db.close()
    blocker = lock_lists(env.path)
    try:
        done.clear()
        app.page.send_broker_prices(cb)
        events = taken(app)
    finally:
        blocker.rollback()
        blocker.close()
    case.step("database locked", on_done=done, **events)
    done.clear()
    app.page.send_broker_prices(cb)
    case.step("unlocked again", on_done=done, **taken(app))
    case.check()


# == 8. the automatic flip lock =================================================================
def test_autoflip_lock(env, monkeypatch):
    """With the automatic buy list turned on in the settings, every window
    export carries no automatic flip (the lock is on). The control lifts the
    lock in the test only, to show the same setup would send it."""
    from test_buylist_b1 import flip, scan
    ON = {"flip_auto_buy_list": True, "flip_auto_budget": 10**9, "flip_auto_max_age": 6.0,
          "flip_support": True}
    tuning.apply(ON)
    scan(env.conn, NOW - 2 * 3600)
    flip(env.conn, 10, computed_at=NOW - 3600)
    seed(env.conn)
    case = Case("autoflip_lock", env)
    app = App(env, prefs={"flip_budget": 10**6})
    app.page.send_broker_prices()
    lua = (env.folder / "Data.lua").read_text()
    shopping = lua.split("  shopping = {", 1)[1].split("\n  },", 1)[0]
    assert 'source = "flip"' not in shopping
    assert "  autoFlip = { maxAgeH = 6, locked = true, }," in lua.splitlines()
    case.step("Send, lock on", **taken(app))
    case.step("export_now, lock on", result=list(app.page.export_now()), **taken(app))
    monkeypatch.setattr(autoflip_lock, "LOCKED", False)                  # control
    app.page.send_broker_prices()
    lua = (env.folder / "Data.lua").read_text()
    assert 'source = "flip"' in lua.split("  shopping = {", 1)[1].split("\n  },", 1)[0]
    case.step("control: lock lifted in the test", **taken(app))
    monkeypatch.setattr(autoflip_lock, "LOCKED", True)
    case.check()


# == 9. the real window =======================================================================
def wait_until(cond, timeout=20.0) -> None:
    from PySide6.QtWidgets import QApplication
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        QApplication.processEvents()
        if cond():
            return
        time.sleep(0.01)
    raise AssertionError("timed out")


def test_real_window(env, monkeypatch):
    """The real MainWindow and SettingsPage (offscreen): the Send button,
    core._send_lists (the list synchronisation) and Shared.quit_check."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton
    from auction_forever.config import Config
    from auction_forever.gui.main_window import MainWindow
    from auction_forever.prefs import Prefs
    QApplication.instance() or QApplication([])
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *_a, **_k: QMessageBox.Yes))
    monkeypatch.setattr(listsync, "DELAY_SECONDS", 0.0)
    seed(env.conn)
    (env.root / "prefs.json").write_text(json.dumps({"home_market": HOME,
                                                     "flip_budget": 30000}))
    prefs = Prefs(env.root / "prefs.json")
    shared = core.Shared(env.path, prefs, region=REGION)
    cfg = Config(region=REGION, client_id="id", client_secret="secret",
                 wow_addons_path=str(env.folder.parent))
    shared.actions.update({"config": lambda: cfg, "save_config": lambda c: "",
                           "interval": lambda: 15, "progress": lambda: None})
    window = MainWindow(shared)
    case = Case("real_window", env)
    try:
        window.go("settings")                            # the page loads the settings
        settings = window.pages["settings"]
        wait_until(lambda: settings._broker_folder() == env.folder)
        said: list = []
        shared.status.connect(said.append)
        button = next(b for b in settings.findChildren(QPushButton)
                      if b.text() == "Send prices now")
        before = (env.folder / "Data.lua").exists()
        button.click()
        wait_until(lambda: not shared.busy("Sending prices to Price Broker Forever")
                   and (env.folder / "Data.lua").exists())
        case.step("Send prices now (button)", existed_before=before,
                  broker_status=settings.broker_status.text())
        done, cb = recorder()
        core._send_lists(shared, cb)
        wait_until(lambda: bool(done))
        case.step("_send_lists", on_done=done, broker_status=settings.broker_status.text())
        said.clear()
        shared.queue_to_sell(2449, "", None, market=HOME)
        shared.store.late.wait(10)
        wait_until(lambda: any("Data.lua was written" in t for t in said))
        case.step("list change (ListSync)", status_bar=list(said))
        shared.queue_to_sell(765, "", None, market=HOME)
        shared.store.late.wait(10)
        case.step("quit right after a change", quit=shared.quit_check(window),
                  broker_status=settings.broker_status.text())
        wait_until(lambda: not shared.tasks)
        case.step("after quit", pending=shared.sync.pending())
    finally:
        window.close()
        shared.heartbeat.stop()
    case.check()


# == 10. what the window's export reads, and how (independent review 1 of PR #168) =============
def lua_line(env, key: str) -> str:
    """One top-level line of Data.lua ("" when absent)."""
    lines = (env.folder / "Data.lua").read_text(encoding="utf-8").splitlines()
    return next((line.strip() for line in lines if line.startswith(f"  {key} = ")), "")


def lua_head(env) -> list[str]:
    return [lua_line(env, key) for key in ("region", "homeMarket", "budget")]


def seed_us(conn) -> None:
    """Statistics of the other region (fictitious), unlike the "eu" ones."""
    kpi(conn, 2449, region="us", price_24h_80=170, p50=160, rec_price=165, sell_when="now")
    kpi(conn, 2589, region="us", price_24h_80=33, p50=30)


def test_region(env):
    """The region of the settings is the one exported; without a "config"
    action the window exports "eu"."""
    seed(env.conn)
    seed_us(env.conn)
    case = Case("region", env)
    app = App(env, region="us", prefs={"flip_budget": 5000})
    app.page.send_broker_prices()
    assert lua_line(env, "region") == 'region = "us",'
    us = case.step("Send, region us", lua=lua_head(env), **taken(app))
    app = App(env, region=None, prefs={"flip_budget": 5000})
    app.page.send_broker_prices()
    assert lua_line(env, "region") == 'region = "eu",'
    fallback = case.step("Send, no config action", lua=lua_head(env), **taken(app))
    assert fallback["data_lua_sha256"] != us["data_lua_sha256"]
    case.step("export_now, no config action", result=list(app.page.export_now()),
              lua=lua_head(env), **taken(app))
    app = App(env, region="eu", prefs={"flip_budget": 5000})
    app.page.send_broker_prices()
    case.step("Send, region eu", lua=lua_head(env), **taken(app))
    case.check()


def post(conn, item: int, quantity: int, at: int) -> None:
    conn.execute("INSERT INTO my_posts (region, character, posted_at, item_id, suffix,"
                 " quantity, unit_price, imported_at, market) VALUES (?,?,?,?,?,?,?,?,?)",
                 (REGION, "Main-Realm", at, item, "", quantity, 100, at + 10, HOME))
    conn.commit()


def test_window_export_reads_through_a_read_only_connection(env):
    """broker_export.export prunes the sell queue's posted entries (a write)
    first; the window's export reads through a read-only connection, so the
    prune fails quietly there and a posted entry stays in the queue (it is
    left out of Data.lua). The control at the end prunes it through a
    read-write connection: the entry is one a writer would take away."""
    from auction_forever import sellqueue
    from test_integrity_app import queue_rows
    seed(env.conn)
    sellqueue.add(env.conn, REGION, HOME, 2449, "", 10, None, now=NOW - 7200)
    sellqueue.add(env.conn, REGION, HOME, 765, "", 5, None, now=NOW - 7100)
    post(env.conn, 2449, 10, NOW - 3600)                 # all its units posted: done
    assert [sellqueue.is_done(r) for r in sellqueue.entries(env.conn, REGION)] == [True, False]
    case = Case("read_only_connection", env)
    case.step("a posted entry in the queue", queue=queue_rows(env.conn))
    app = App(env)
    done, cb = recorder()
    app.page.send_broker_prices(cb)
    case.step("Send", on_done=done, queue=queue_rows(env.conn), **taken(app))
    case.step("export_now", result=list(app.page.export_now()), queue=queue_rows(env.conn),
              **taken(app))
    case.step("job", result=list(app.page._export_job()(None)), queue=queue_rows(env.conn),
              **taken(app))
    assert [r[1] for r in queue_rows(env.conn)] == [2449, 765]
    pruned = sellqueue.prune_posted(env.conn, REGION)    # control: a read-write connection
    case.step("control: pruned through a read-write connection", pruned=pruned,
              queue=queue_rows(env.conn))
    assert pruned == 1
    case.check()


def test_inputs_are_read_when_the_job_is_built(env):
    """The job reads the region, the home market and the budget on the
    window's thread when it is built: changing them before it runs does not
    change what it writes. The next Send uses the new values."""
    seed(env.conn)
    seed_us(env.conn)
    case = Case("inputs_at_build", env)
    app = App(env, prefs={"flip_budget": 5000}, mode="later")
    done, cb = recorder()
    app.page.send_broker_prices(cb)
    case.step("Send, in flight", jobs=len(app.jobs), **taken(app))
    app.page.prefs.update({"home_market": OTHER, "flip_budget": 70000})
    app.region = "us"
    case.step("home market, budget and region changed", jobs=len(app.jobs), **taken(app))
    app.run_jobs()
    assert lua_head(env) == ['region = "eu",', f'homeMarket = "{HOME}",', "budget = 5000,"]
    case.step("the job ends", on_done=done, lua=lua_head(env), **taken(app))
    done.clear()
    app.page.send_broker_prices(cb)
    app.run_jobs()
    assert lua_head(env) == ['region = "us",', f'homeMarket = "{OTHER}",', "budget = 70000,"]
    case.step("the next Send", on_done=done, lua=lua_head(env), **taken(app))
    case.check()
