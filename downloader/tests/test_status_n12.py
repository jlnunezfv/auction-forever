"""UX N-12: Data › Status and the top-bar sync chip of the new window (plan 25
§3.4, §4 N-12, §12; PO decision D-06 of 22-12).

* Every D-06 evidence rule end to end: a fake export recorded exactly as a real
  one (listsync.commit_guard, the record of every Data.lua written), the app's
  list synchronisation faked, addon load records imported by the real import
  function (decisionjournal.store_ack_loads) and a fake addon receipt source
  (the addon sends none yet: PR D);
* the stage, revision, write time and receipt survive a restart (prefs.json);
* the same stage texts on the top bar and on Data › Status (and the Loaded in
  game row), and no "Loaded" anywhere without a receipt for the exported
  revision; no "Checked in game"; the sell queue always reachable;
* the time limit is the Settings › Advanced value of the new layout (a window
  preference: it never changes Data.lua) and is explained in Formulas &
  methodology;
* reading the status writes nothing to the database.

Offscreen, fictitious data only (tmp_path)."""

from __future__ import annotations

import hashlib
import os
import re
import sqlite3
import time
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QAbstractButton, QApplication, QLabel  # noqa: E402

from auction_forever import (dbfiles, decisionjournal, listsync, methodology,  # noqa: E402
                             syncstatus, tuning)
from auction_forever.gui import nav  # noqa: E402
from auction_forever.gui.page_status import PREF, SyncTracker  # noqa: E402
from auction_forever.gui.ui import sync as S  # noqa: E402
from auction_forever.prefs import Prefs  # noqa: E402
from test_market import make_db  # noqa: E402
from test_shell import build, dispose, settled  # noqa: E402

T0 = 1_797_000_000.0


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def defaults(monkeypatch):
    from auction_forever import wowhead
    monkeypatch.setattr(wowhead, "fetch_name", lambda *a, **k: None)
    imported: list = []          # receipts "imported from the addon" (fake source, PR D)
    monkeypatch.setattr(syncstatus, "RECEIPT_SOURCES", [lambda _c, _r: list(imported)])
    yield imported


class Clock:
    def __init__(self, now: float = T0):
        self.now = now

    def __call__(self) -> float:
        return self.now


class FakeListSync:
    """The window's listsync.ListSync as the tracker reads it."""

    def __init__(self):
        self.dirty = False
        self.exporting = False
        self.problem = ""
        self.settings_rev = 0
        self.requests = 0
        self.late = NS(pending=lambda: 0)

    def request(self):
        self.requests += 1


class Env:
    """A fictitious installation: database, prefs, the app's list sync, a clock."""

    def __init__(self, root: Path, monkeypatch):
        root.mkdir(parents=True, exist_ok=True)
        self.root = root
        self.monkeypatch = monkeypatch
        self.data = make_db(root)
        self.db_path = self.data.db_path
        self.conn = sqlite3.connect(self.db_path)
        dbfiles.attach_all(self.conn, self.db_path)
        self.clock = Clock()
        self.sync = FakeListSync()
        self.shared = self.make_shared()

    def make_shared(self):
        prefs = Prefs(self.root / "prefs.json")
        data = NS(db_path=self.db_path, region="eu", _connect=lambda: self.conn)
        return NS(prefs=prefs, data=data, sync=self.sync)

    def tracker(self) -> SyncTracker:
        return SyncTracker(self.shared, clock=self.clock)

    def restart(self) -> SyncTracker:
        """The app closed and opened again: prefs read from the file."""
        self.shared = self.make_shared()
        return self.tracker()

    # -- what the app does ----------------------------------------------------------
    def save_change(self):
        self.sync.dirty = True

    def start_export(self):
        self.sync.dirty = False
        self.sync.exporting = True

    def export_done(self, at: float | None = None):
        """Data.lua written: recorded exactly as a real export records it."""
        at = self.clock.now if at is None else at
        values = listsync.state(self.conn)
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(listsync.time, "time", lambda: at)
            with listsync.commit_guard(self.conn, listsync.read_stamp(
                    self.conn, values.get("settings_rev", 0))):
                pass
        self.sync.exporting = False
        self.sync.problem = ""
        return listsync.state(self.conn)["written_gen"]

    def export_failed(self, why: str = "the game holds the file"):
        self.sync.exporting = False
        self.sync.problem = "Saved in the app; NOT sent to the addon: " + why

    def export(self, tracker, at: float | None = None) -> int:
        self.save_change()
        tracker.poll()
        self.start_export()
        tracker.poll()
        gen = self.export_done(at)
        tracker.poll()
        return gen

    def import_ack_load(self, at: float, generated_at: int = 0, install: str = "inst-1"):
        line = f"L|sess-{at:.0f}|{int(at)}|{generated_at}|0|0|0|0|1.0|b1|no_ack"
        decisionjournal.store_ack_loads(self.conn, "eu", install, [line])
        self.conn.commit()


@pytest.fixture
def env(tmp_path, monkeypatch, defaults):
    e = Env(tmp_path / "env", monkeypatch)
    e.imported = defaults
    yield e
    e.conn.close()


def stage(tracker) -> str:
    return tracker.model.view().stage


# == D-06 evidence rules, end to end ===========================================================
def test_the_six_stages_follow_the_real_record_of_the_writes(env):
    t = env.tracker()
    assert t.model.revision == 0
    env.save_change()
    t.poll()
    assert stage(t) == S.SAVED
    assert t.model.view().short == "Saved in the app \u00b7 not written yet"
    env.start_export()
    t.poll()
    assert stage(t) == S.WRITING and t.model.view().posts_postponed
    gen = env.export_done()
    t.poll()
    assert gen == 1 and t.model.revision == 1
    v = t.model.view()
    assert v.stage == S.PENDING and v.posts_postponed and v.next_action == "Type /reload in the game"
    assert "Loaded" not in v.short and not t.model.confirmed
    # a failed write: Error, then it is written again
    env.save_change()
    t.poll()
    env.start_export()
    t.poll()
    env.export_failed()
    t.poll()
    v = t.model.view()
    assert v.stage == S.ERROR and v.short == "Data.lua not written \u2014 Retry"
    assert v.next_action == "Recover: write Data.lua again" and "game holds the file" in v.text
    env.start_export()
    t.poll()
    assert stage(t) == S.WRITING
    env.export_done()
    t.poll()
    assert stage(t) == S.PENDING and t.model.revision == 2


def test_a_receipt_for_the_exported_revision_is_the_only_green(env):
    t = env.tracker()
    gen = env.export(t)
    env.clock.now += 60
    env.imported.append(S.LoadReceipt(gen, env.clock.now))
    t.poll(full=True)
    v = t.model.view()
    assert t.model.confirmed and v.stage == S.LOADED and v.tone == "ok"
    assert v.short.startswith("Loaded \u2713 (receipt ") and not v.posts_postponed


def test_a_new_export_invalidates_the_earlier_confirmation(env):
    t = env.tracker()
    gen = env.export(t)
    env.clock.now += 60
    env.imported.append(S.LoadReceipt(gen, env.clock.now))
    t.poll(full=True)
    assert t.model.confirmed
    env.clock.now += 60
    gen2 = env.export(t)          # the receipt of gen stays imported
    t.poll(full=True)
    assert gen2 == gen + 1 and not t.model.confirmed and stage(t) == S.PENDING
    assert t.model.receipt is None


def test_a_late_receipt_of_an_older_revision_never_confirms(env):
    t = env.tracker()
    old = env.export(t)
    env.clock.now += 60
    new = env.export(t)
    env.clock.now += 60
    env.imported.append(S.LoadReceipt(old, env.clock.now))   # arrives after the new write
    t.poll(full=True)
    assert not t.model.confirmed and stage(t) == S.PENDING
    t.model.user_typed_reload()
    t.poll(full=True)
    assert not t.model.confirmed and stage(t) == S.UNKNOWN
    env.imported.append(S.LoadReceipt(new, env.clock.now - 3600))  # loaded before the write
    t.poll(full=True)
    assert not t.model.confirmed
    env.imported.append(S.LoadReceipt(new, env.clock.now))
    t.poll(full=True)
    assert t.model.confirmed and t.model.receipt.revision == new


@pytest.mark.parametrize("signal", ["timeout", "user_reload", "ack_load"])
def test_time_reload_button_and_load_records_are_not_load_evidence(env, signal):
    t = env.tracker()
    env.export(t)
    assert stage(t) == S.PENDING
    if signal == "timeout":
        env.clock.now += 30 * 60 - 1
        t.poll()
        assert stage(t) == S.PENDING
        env.clock.now += 1
        t.poll()
    elif signal == "user_reload":
        t.user_typed_reload()
    else:
        env.import_ack_load(env.clock.now - 10)     # a load BEFORE the write: nothing
        t.poll(full=True)
        assert stage(t) == S.PENDING
        env.import_ack_load(env.clock.now + 5, generated_at=int(env.clock.now))
        env.clock.now += 6
        t.poll(full=True)
    v = t.model.view()
    assert v.stage == S.UNKNOWN and t.model.unknown_reason == signal
    assert not t.model.confirmed and v.tone == "unconfirmed" and "Loaded" not in v.short
    assert v.short.endswith("\u00b7 load not confirmed")
    assert v.next_action == "Check in AF-Sell, then post" and not v.posts_postponed
    assert v.tooltip == S.UNCONFIRMED_TOOLTIP
    for _ in range(3):                    # more time and more signals never make it green
        env.clock.now += 24 * 3600
        t.user_typed_reload()
        t.poll(full=True)
    assert not t.model.confirmed and stage(t) == S.UNKNOWN


def test_the_time_limit_is_the_settings_value(env):
    assert env.shared.prefs[syncstatus.RELOAD_PREF] == 30.0          # the default
    assert syncstatus.pending_timeout_s(None) == 30 * 60
    assert [syncstatus.reload_minutes(v) for v in (0, 5, 10**6, "x", float("nan"), True)] == \
        [1.0, 5.0, 1440.0, 30.0, 30.0, 30.0]
    env.shared.prefs[syncstatus.RELOAD_PREF] = 5
    t = env.tracker()
    env.export(t)
    env.clock.now += 5 * 60 - 1
    t.poll()
    assert stage(t) == S.PENDING and t.model.pending_timeout_s == 300
    env.clock.now += 1
    t.poll()
    assert stage(t) == S.UNKNOWN and t.model.unknown_reason == "timeout"
    html = methodology.html()
    assert "load not confirmed" in html and "Settings › Advanced of the new layout" in html


def test_the_time_limit_never_changes_the_export(env):
    """A window preference, not a tuning.py setting: the settings hash written into
    every Data.lua (settingsHash, runId) stays the same whatever its value."""
    from auction_forever import kpisnapshot
    assert not any("reload" in p.key for p in tuning.PARAMS)
    before = kpisnapshot.settings_hash()
    env.shared.prefs[syncstatus.RELOAD_PREF] = 7
    assert kpisnapshot.settings_hash() == before


def test_states_persist_across_a_restart(env):
    t = env.tracker()
    gen = env.export(t, at=T0 - 120)
    saved = env.shared.prefs.values[PREF]
    assert saved["revision"] == gen and saved["stage"] == S.PENDING
    t2 = env.restart()
    assert t2.model.to_dict() == t.model.to_dict() and stage(t2) == S.PENDING
    assert t2.model.written_at == T0 - 120          # the time of the write, not of the start
    t2.user_typed_reload()
    t3 = env.restart()
    t3.poll(full=True)
    assert stage(t3) == S.UNKNOWN and t3.model.unknown_reason == "user_reload"
    env.imported.append(S.LoadReceipt(gen, env.clock.now))
    t3.poll(full=True)
    assert t3.model.confirmed
    t4 = env.restart()
    t4.poll(full=True)
    assert t4.model.confirmed and t4.model.receipt == S.LoadReceipt(gen, env.clock.now)
    # a write made while the app was closed (the statistics run): pending again, not green
    env.clock.now += 600
    env.export_done(at=env.clock.now - 300)
    t5 = env.restart()
    t5.poll(full=True)
    assert stage(t5) == S.PENDING and not t5.model.confirmed
    assert t5.model.revision == gen + 1 and t5.model.written_at == env.clock.now - 300
    # an error survives too
    env.save_change()
    env.export_failed()
    t5.poll()
    t6 = env.restart()
    assert stage(t6) == S.ERROR and "game holds the file" in t6.model.error


def test_a_replaced_database_starts_over_and_reading_writes_nothing(env):
    t = env.tracker()
    env.export(t)
    env.export(t)
    path = Path(env.db_path)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    state = listsync.state(env.conn)
    for _ in range(3):
        t.poll(full=True)
    assert hashlib.sha256(path.read_bytes()).hexdigest() == digest
    assert listsync.state(env.conn) == state
    # the database was restored from an older backup: its record is the truth
    env.conn.execute("UPDATE list_sync SET value = 1 WHERE key = 'written_gen'")
    env.conn.commit()
    t.poll()
    assert t.model.revision == 1 and stage(t) == S.PENDING


def test_an_export_left_out_goes_back_and_confirms_nothing(env):
    """An export refused because a newer Data.lua was there (listsync STALE) or with
    nothing to write ends without a new generation: back to the stage of the file
    written, never better."""
    t = env.tracker()
    gen = env.export(t)
    t.user_typed_reload()
    assert stage(t) == S.UNKNOWN
    env.start_export()
    t.poll()
    assert stage(t) == S.WRITING
    env.sync.exporting = False             # left out: no new generation, no problem
    t.poll()
    assert stage(t) == S.UNKNOWN and t.model.revision == gen and not t.model.confirmed
    env.imported.append(S.LoadReceipt(gen, env.clock.now + 1))
    env.clock.now += 2
    t.poll(full=True)
    assert t.model.confirmed
    env.start_export()
    t.poll()
    assert stage(t) == S.WRITING and not t.model.confirmed   # a write running is never green
    env.sync.exporting = False
    t.poll()
    assert t.model.confirmed                # the same file, with its receipt


def test_unwritten_changes_are_never_green(env):
    t = env.tracker()
    gen = env.export(t)
    env.save_change()                        # a change saved after the write
    t.poll()
    env.imported.append(S.LoadReceipt(gen, env.clock.now + 1))
    env.clock.now += 2
    t.poll(full=True)
    assert stage(t) == S.SAVED and not t.model.confirmed


# == the window: Data › Status and the top bar ==================================================
# A claim of the load ("Loaded ✓ (receipt …)"); "Loaded in game: not confirmed" and the
# row name "Loaded in game" are not one.
CLAIM = re.compile(r"Loaded(?! in game\b)")


def claims(window) -> list[str]:
    return [t for t in labels(window) if CLAIM.search(t)]


def labels(widget) -> list[str]:
    return [w.text() for w in widget.findChildren(QLabel) if w.isVisibleTo(widget.window())]


def idle(tracker, seconds: float = 10.0) -> None:
    """Wait until no poll of the window is reading in its thread."""
    end = time.monotonic() + seconds
    while tracker.busy and time.monotonic() < end:
        QApplication.processEvents()
        time.sleep(0.01)
    assert not tracker.busy
    QApplication.processEvents()


def drive(window, monkeypatch, side, receipts=(), ack=None):
    """The window reads this app side, these receipts and this addon load record."""
    idle(window.sync_tracker)      # a read of the real database still running ends first
    monkeypatch.setattr(syncstatus, "read", lambda _snap, _db, _region="", full=False, **_k:
                        syncstatus.Reading(True, side, full, ack if full else None,
                                           tuple(receipts) if full else ()))
    window.sync_tracker.poll(full=True)
    QApplication.processEvents()


def check_texts(window) -> S.SyncView:
    """The same stage texts everywhere they appear."""
    page = window.pages["status"]
    model = window.sync_tracker.model
    view = model.view()
    assert window.signal_sync.model is model and page.chip.model is model
    assert window.signal_sync.view() == view == page.chip.view()
    assert window.signal_sync.text() == page.chip.text() and view.short in page.chip.text()
    assert page.sync_text.text() == view.text
    if view.next_action:
        assert view.next_action in page.next_action.text()
    row = page.cards["app"].values["Loaded in game"].text()
    assert row == syncstatus.loaded_text(view)[0]
    if view.stage == S.LOADED:
        assert row == view.short
    return view


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    w = build(tmp_path)
    settled(w)
    w.go("data/status")
    settled(w)
    yield w
    dispose(w)


def test_status_page_replaces_the_provisional_panel(window):
    assert nav.NEW_ROUTES["data/status"].hosts[0].page == "status" == window.current_page().key
    assert "data/status" not in window.panels
    page = window.pages["status"]
    assert [c.title.text() for c in page.cards.values()] == [
        "Blizzard \u2192 app", "Game \u2192 app", "App \u2192 game"]
    blizzard = page.cards["blizzard"].values
    assert {"Last download", "Snapshot age", "What it allows", "Market"} <= set(blizzard)
    assert {"In-game scan read", "Newest addon load seen"} <= set(page.cards["game"].values)
    window.go("data/addonsync")
    assert window.current_page().key == "synchealth"
    window.signal_sync.clicked.emit()
    assert window.route == "data/status"


def test_same_texts_everywhere_and_no_loaded_without_receipt(window, monkeypatch):
    now = window.sync_tracker.model.clock()
    window.sync_tracker.observer.model = S.SyncModel(clock=lambda: now)
    window._sync_changed()
    seen = set()
    steps = [
        (syncstatus.AppSide(unwritten=True), S.SAVED),
        (syncstatus.AppSide(exporting=True), S.WRITING),
        (syncstatus.AppSide(written_gen=1, written_at=now - 60), S.PENDING),
        (syncstatus.AppSide(written_gen=1, written_at=now - 60, problem="x"), S.ERROR),
        (syncstatus.AppSide(written_gen=2, written_at=now - 30), S.PENDING),
    ]
    page = window.pages["status"]
    for side, expected in steps:
        drive(window, monkeypatch, side)
        view = check_texts(window)
        assert view.stage == expected
        seen.add(view.stage)
        assert not claims(window), expected
        assert page.reload_button.isVisibleTo(window) == (expected == S.PENDING)
        assert page.retry_button.isVisibleTo(window) == (expected == S.ERROR)
        assert page.queue_button.isVisibleTo(window) and page.queue_button.isEnabled()
    # "I typed /reload": loaded: unknown, never Loaded
    page.reload_button.click()
    QApplication.processEvents()
    view = check_texts(window)
    assert view.stage == S.UNKNOWN and view.next_action == "Check in AF-Sell, then post"
    assert window.signal_sync.property("tone") == "unconfirmed"
    assert not claims(window)
    assert page.queue_button.isVisibleTo(window)          # the queue is never hidden
    page.queue_button.click()
    assert window.route == "sell/queue"
    window.go("data/status")
    # a receipt of an older revision: still not Loaded; of the exported one: Loaded
    side = syncstatus.AppSide(written_gen=2, written_at=now - 30)
    drive(window, monkeypatch, side, receipts=[S.LoadReceipt(1, now)])
    assert check_texts(window).stage == S.UNKNOWN
    drive(window, monkeypatch, side, receipts=[S.LoadReceipt(2, now)])
    view = check_texts(window)
    assert view.stage == S.LOADED and window.signal_sync.property("tone") == "ok"
    assert claims(window)            # the claim is made now, with the receipt
    seen |= {S.UNKNOWN, S.LOADED}
    assert seen == set(S.STAGES)
    # a new export: the green is gone everywhere
    drive(window, monkeypatch, syncstatus.AppSide(written_gen=3, written_at=now))
    assert check_texts(window).stage == S.PENDING
    assert not claims(window)


def test_settings_advanced_of_the_new_layout_has_the_time_limit(window):
    window.go("settings/advanced")
    panel = window.panels["settings/advanced"]
    assert panel.isVisibleTo(window) and window.reload_minutes.value() == 30
    window.reload_minutes.setValue(12)
    assert window.shared.prefs[syncstatus.RELOAD_PREF] == 12.0
    assert window.sync_tracker.observer.timeout_s == 12 * 60
    assert Prefs(window.shared.prefs.path)[syncstatus.RELOAD_PREF] == 12.0
    window.go("settings/essentials")
    assert not panel.isVisibleTo(window)


def test_no_checked_in_game_and_retry_asks_for_a_write(window, monkeypatch):
    names = [b.text() for b in window.findChildren(QAbstractButton)] + labels(window)
    assert not any("checked in game" in n.lower() for n in names)
    asked = []
    monkeypatch.setattr(window.shared.sync, "request", lambda: asked.append(1))
    now = window.sync_tracker.model.clock()
    drive(window, monkeypatch, syncstatus.AppSide(written_gen=1, written_at=now, problem="busy"))
    page = window.pages["status"]
    assert page.retry_button.isVisibleTo(window)
    page.retry_button.click()
    assert asked == [1]


def test_the_window_keeps_the_stage_across_a_restart(qapp, tmp_path, monkeypatch):
    w = build(tmp_path)
    try:
        now = w.sync_tracker.model.clock()
        drive(w, monkeypatch, syncstatus.AppSide(written_gen=4, written_at=now - 90))
        w.pages["status"].reload_button.click()
        before = w.sync_tracker.model.to_dict()
        text = w.signal_sync.text()
        assert before["stage"] == S.UNKNOWN
    finally:
        dispose(w)
    prefs = Prefs(tmp_path / "prefs.json")
    assert {k: prefs[PREF][k] for k in before} == before
    restored = S.SyncModel.from_dict(prefs[PREF])
    assert restored.view().short in text and restored.revision == 4


# == review 1 fixes ==============================================================================
def _locked_db(path: Path) -> sqlite3.Connection:
    """A database in rollback-journal mode with another connection holding an
    EXCLUSIVE lock (the rare case where a reader waits: WAL readers never do)."""
    conn = sqlite3.connect(path, isolation_level=None)
    conn.execute("PRAGMA journal_mode=DELETE")
    conn.execute("CREATE TABLE IF NOT EXISTS list_sync (key TEXT PRIMARY KEY, value INTEGER)")
    conn.execute("BEGIN EXCLUSIVE")
    conn.execute("INSERT OR REPLACE INTO list_sync VALUES ('written_gen', 9)")
    return conn


def test_a_locked_database_gives_up_fast_and_keeps_the_stage(env, tmp_path):
    t = env.tracker()
    env.export(t)
    before = t.model.to_dict()
    lock = _locked_db(tmp_path / "locked.db")
    try:
        start = time.monotonic()
        reading = syncstatus.read(syncstatus.SyncSnapshot(), tmp_path / "locked.db", "eu",
                                  full=True)
        assert time.monotonic() - start < syncstatus.BUSY_TIMEOUT_S * 8   # a few statements
        assert reading.ok is False
        env.shared.data.db_path = tmp_path / "locked.db"
        assert t.poll(full=True) is False
        assert t.model.to_dict() == before and t.reads_failed == 1
    finally:
        lock.execute("ROLLBACK")
        lock.close()


def test_a_locked_read_waits_one_budget_not_one_per_statement(tmp_path):
    """The busy limit bounds the WHOLE read: opening history.db with its split
    files runs several statements, and a limit per statement made a locked read
    last 3x the limit (over the 5 s poll interval on Windows, so the window read
    without pause)."""
    lock = _locked_db(tmp_path / "locked.db")
    for part in ("stats", "addon"):               # split files next to it
        sqlite3.connect(tmp_path / f"{part}.db").close()
    try:
        for timeout in (0.3, 1.0):
            start = time.monotonic()
            reading = syncstatus.read(syncstatus.SyncSnapshot(), tmp_path / "locked.db", "eu",
                                      full=True, timeout=timeout)
            took = time.monotonic() - start
            assert reading.ok is False
            assert took < timeout + 0.6, (timeout, took)
    finally:
        lock.execute("ROLLBACK")
        lock.close()


def test_the_window_stays_responsive_while_the_database_is_locked(window, monkeypatch,
                                                                  tmp_path):
    """The poll reads in a thread: with the database locked the window goes on
    (its timers fire), a second poll is not started while one runs, and the
    stage stays as it was."""
    tracker = window.sync_tracker
    before = tracker.model.to_dict()
    real_read = syncstatus.read
    locked = tmp_path / "locked.db"
    started: list = []

    def slow_read(snap, _db, region="", full=False, **_k):
        started.append(full)          # a lock held for longer than the busy limit
        return real_read(snap, locked, region, full, timeout=1.0)

    monkeypatch.setattr(syncstatus, "read", slow_read)
    lock = _locked_db(locked)
    try:
        t0 = time.monotonic()
        window._poll_sync(full=True)
        assert time.monotonic() - t0 < 0.3 and tracker.busy
        fired: list = []
        QTimer.singleShot(50, lambda: fired.append(time.monotonic()))
        while not fired and time.monotonic() - t0 < 1.5:
            QApplication.processEvents()
            time.sleep(0.01)
        assert fired and tracker.busy          # the window turned while the read waited
        assert tracker.poll_async() is False   # not two at once
        for _ in range(30):                    # a burst of status lines
            window.set_status("Lists sent to the addon.")
        end = time.monotonic() + 15
        while (tracker.busy or len(started) < 2) and time.monotonic() < end:
            QApplication.processEvents()
            time.sleep(0.02)
        assert not tracker.busy and len(started) <= 3
        assert tracker.reads_failed >= 1
        assert tracker.model.to_dict() == before
    finally:
        lock.execute("ROLLBACK")
        lock.close()
        end = time.monotonic() + 8
        while tracker.busy and time.monotonic() < end:
            QApplication.processEvents()
            time.sleep(0.02)


def test_status_lines_start_at_most_one_read_per_second(window, monkeypatch):
    tracker = window.sync_tracker
    calls: list = []
    monkeypatch.setattr(tracker, "poll_async", lambda full=False: calls.append(full) or True)

    def spin(seconds: float) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            QApplication.processEvents()
            time.sleep(0.01)

    window._sync_polled = time.monotonic() - 5
    for _ in range(25):
        window.set_status("Archiving… 10 %")
    spin(0.2)
    assert len(calls) == 1
    for _ in range(25):
        window.set_status("Archiving… 20 %")
    spin(0.3)
    assert len(calls) == 1                     # the next one waits for the second to pass
    spin(1.0)
    assert len(calls) == 2


def test_a_generation_written_at_another_time_is_another_file(env):
    """Review P2-2 (a): the revision's identity is the generation AND its
    record's write time (and the data folder)."""
    t = env.tracker()
    gen = env.export(t, at=T0 - 60)
    env.imported.append(S.LoadReceipt(gen, env.clock.now))
    t.poll(full=True)
    assert t.model.confirmed
    ident = env.shared.prefs[PREF]["identity"]
    assert ident["generation"] == gen and ident["written_at"] == T0 - 60
    assert ident["data_id"] == syncstatus.data_id(env.db_path)
    # the database restored from a copy with the same generation written another time
    env.conn.execute("UPDATE list_sync SET value = ? WHERE key = 'written_at'", (int(T0 - 30),))
    env.conn.commit()
    t.poll()
    assert not t.model.confirmed and stage(t) == S.PENDING
    assert t.model.written_at == T0 - 30 and t.observer.record_at == T0 - 30
    assert t.model.receipt is None


def test_a_state_kept_for_another_data_folder_is_not_used(env, tmp_path, monkeypatch, defaults):
    t = env.tracker()
    gen = env.export(t, at=T0 - 60)
    defaults.append(S.LoadReceipt(gen, env.clock.now))
    t.poll(full=True)
    assert t.model.confirmed
    kept = env.shared.prefs[PREF]
    # another installation, the same generation, another time and folder
    other = Env(tmp_path / "other", monkeypatch)
    try:
        other.clock = env.clock
        other_t = other.tracker()
        other.export(other_t, at=T0 - 10)
        other.shared.prefs[PREF] = kept         # prefs.json of the first folder
        defaults.clear()                        # no receipt in the other folder
        moved = other.restart()
        assert not moved.model.confirmed and moved.model.revision == 0
        moved.poll(full=True)
        assert stage(moved) == S.PENDING and not moved.model.confirmed
        assert moved.model.written_at == T0 - 10
    finally:
        other.conn.close()


def test_a_stored_loaded_needs_a_good_read_of_the_same_file(env, monkeypatch):
    """Review P2-2 (b): "Loaded" kept in prefs is not shown until a read of the
    app's record shows that file; a newer file written while the app was closed
    and a database that cannot be read at the start never show it."""
    t = env.tracker()
    gen = env.export(t)
    env.imported.append(S.LoadReceipt(gen, env.clock.now))
    t.poll(full=True)
    assert t.model.confirmed
    env.clock.now += 600
    env.export_done(at=env.clock.now - 300)     # written while the app was closed
    real_read = syncstatus.read
    monkeypatch.setattr(syncstatus, "read",
                        lambda *a, **k: syncstatus.Reading(False, full=k.get("full", False)))
    t2 = env.restart()
    assert not t2.model.confirmed and stage(t2) == S.UNKNOWN
    t2.poll(full=True)                          # the database is locked: still not green
    assert not t2.model.confirmed and "Loaded" not in t2.model.view().short
    assert "load not confirmed" in t2.model.view().short
    monkeypatch.setattr(syncstatus, "read", real_read)
    t2.poll(full=True)
    assert stage(t2) == S.PENDING and t2.model.revision == gen + 1


def test_the_time_limit_survives_a_clock_set_back(monkeypatch):
    mono = {"now": 1000.0}
    monkeypatch.setattr(S, "monotonic", lambda: mono["now"])
    clock = Clock()
    m = S.SyncModel(30 * 60, clock)
    m.written(1, clock.now)
    clock.now -= 86400                          # the wall clock set back one day
    mono["now"] += 29 * 60
    assert m.view().stage == S.PENDING
    mono["now"] += 2 * 60                       # 31 minutes of the window's own clock
    assert m.view().stage == S.UNKNOWN and m.unknown_reason == S.REASON_TIMEOUT


def test_a_load_record_dated_after_now_is_not_taken():
    clock = Clock()
    m = S.SyncModel(30 * 60, clock)
    m.written(1, clock.now)
    m.ack_load_seen(clock.now + 86400)          # recorded with a clock a day ahead
    assert m.view().stage == S.PENDING
    m.ack_load_seen(clock.now + 5)
    assert m.view().stage == S.UNKNOWN


def test_new_statistics_alone_are_not_a_change_of_the_user(env):
    t = env.tracker()
    env.export(t)
    listsync.bump_stats(env.conn)               # the statistics run published prices
    env.conn.commit()
    t.poll()
    v = t.model.view()
    assert v.stage == S.SAVED and v.short == "New prices \u00b7 not written yet"
    assert "change" not in v.text and "Saved in the app" not in v.text
    env.save_change()                           # now a change of the user's waits too
    t.poll()
    assert t.model.view().short == "Saved in the app \u00b7 not written yet"
    env.start_export()
    t.poll()
    env.export_done()
    t.poll()
    assert stage(t) == S.PENDING and not t.model.prices_only


def test_the_top_bar_chip_works_from_the_keyboard(window):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    window.go("today/today")
    chip = window.signal_sync
    assert chip.focusPolicy() & Qt.TabFocus
    window.show()
    chip.setFocus()
    QTest.keyClick(chip, Qt.Key_Return)
    QApplication.processEvents()
    assert window.route == "data/status"
    window.go("today/today")
    QTest.keyClick(chip, Qt.Key_Space)
    QApplication.processEvents()
    assert window.route == "data/status"
    assert "Data › Status" in chip.accessibleDescription()


# == PO decisions of 23-12 ===================================================================
def test_two_exports_in_the_same_second_are_two_revisions(env, defaults):
    """(a) generatedAt is not a receipt: two exports written within one second share
    it (and the record's write time, whole seconds). The generation tells them
    apart; a receipt or an addon load record of the first never confirms the
    second, nor moves it past what D-06 allows."""
    from auction_forever.gui.page_status import IDENTITY
    t = env.tracker()
    first = env.export(t, at=T0 + 0.2)
    ident_first = dict(env.shared.prefs[PREF][IDENTITY])
    second = env.export(t, at=T0 + 0.7)
    ident_second = dict(env.shared.prefs[PREF][IDENTITY])
    # the same second: the record's write time (and generatedAt, int(now)) are equal
    assert int(T0 + 0.2) == int(T0 + 0.7)
    assert ident_first["written_at"] == ident_second["written_at"] == int(T0)
    assert ident_first["data_id"] == ident_second["data_id"]
    # ... and the identity still differs: the generation
    assert second == first + 1
    assert (ident_first["generation"], ident_second["generation"]) == (first, second)
    assert ident_first != ident_second
    assert t.model.revision == second and stage(t) == S.PENDING
    # an addon load record of the first file, in that same second, naming that second
    # as its generatedAt: not after the second write, so it does not even move it
    env.import_ack_load(T0, generated_at=int(T0))
    t.poll(full=True)
    assert stage(t) == S.PENDING and not t.model.confirmed
    # the first file's receipts (loaded in that second, or reported later)
    env.clock.now = T0 + 60
    defaults.extend([S.LoadReceipt(first, T0), S.LoadReceipt(first, T0 + 60)])
    t.poll(full=True)
    assert stage(t) == S.PENDING and not t.model.confirmed and t.model.receipt is None
    # a later load record moves it to "load not confirmed" (D-06), never to green
    env.import_ack_load(T0 + 30, generated_at=int(T0))
    t.poll(full=True)
    v = t.model.view()
    assert v.stage == S.UNKNOWN and t.model.unknown_reason == "ack_load"
    assert v.tone == "unconfirmed" and not t.model.confirmed and "Loaded" not in v.short
    for _ in range(3):
        env.clock.now += 3600
        t.user_typed_reload()
        t.poll(full=True)
    assert not t.model.confirmed and stage(t) == S.UNKNOWN
    # a "Loaded" kept for the first file is never shown for the second after a restart
    kept = {**S.SyncModel.from_dict(None).to_dict(), "stage": S.LOADED, "revision": first,
            "written_at": float(int(T0)), "receipt": {"revision": first, "loaded_at": T0 + 1},
            IDENTITY: ident_first}
    env.shared.prefs[PREF] = kept
    t2 = env.restart()
    assert not t2.model.confirmed
    t2.poll(full=True)
    assert t2.model.revision == second and not t2.model.confirmed
    assert t2.observer.record_at == int(T0) and t2.model.receipt is None
    assert env.shared.prefs[PREF][IDENTITY]["generation"] == second
    # only the second file's own receipt confirms it
    defaults.append(S.LoadReceipt(second, env.clock.now))
    t2.poll(full=True)
    assert t2.model.confirmed and t2.model.receipt.revision == second


def test_a_load_record_in_the_second_of_the_write_is_not_after_it():
    """The model side of (a): whole seconds cannot order a load record and a write
    of the same second, so it is not taken as after the write."""
    clock = Clock()
    m = S.SyncModel(30 * 60, clock)
    m.written(1, T0)
    m.ack_load_seen(T0)
    assert m.stage == S.PENDING
    m.receive_receipt(S.LoadReceipt(2, T0 + 5))     # not the exported revision
    assert m.stage == S.PENDING and not m.confirmed
    m.ack_load_seen(T0 + 1)
    assert m.stage == S.UNKNOWN and not m.confirmed


def test_simulated_scenarios_are_unavailable_outside_preview(env, monkeypatch, window):
    """(b) The simulated sync scenarios exist only in preview: not with the demo
    variable, not with the developer tools, and showing nothing changes."""
    from auction_forever import preview
    from auction_forever.gui import page_status
    assert not preview.active()
    monkeypatch.setenv(page_status.DEMO_ENV, "1")
    env.shared.prefs["dev_tools"] = True
    assert not page_status.simulation_available(env.shared.prefs)
    t = env.tracker()
    gen = env.export(t)
    model = t.model
    for name in page_status.SIM_SCENARIOS:
        assert t.simulate(name) is False
    assert t.model is model and not t.simulation and t.model.revision == gen
    window.set_dev_tools(True)
    page = window.pages["status"]
    page.show_sync()
    assert not page.sim_button.isVisibleTo(window) and not page.sim_note.isVisibleTo(window)
    assert not window.sync_tracker.preview
    assert window.sync_tracker.simulate("Loaded (valid receipt)") is False
    assert S.PREVIEW_SHORT not in window.signal_sync.text()


def test_the_preview_view_is_neutral():
    v = S.preview_view()
    assert v.short == "Preview \u00b7 Game sync disabled" and v.tone == "off"
    assert v.stage == S.PREVIEW and v.stage not in S.STAGES and not v.next_action
    assert "Retry" not in v.short + v.text and "not written" not in v.short + v.text
    flow = syncstatus.app_flow(S.SyncModel(), v)
    assert [r.label for r in flow.rows] == ["Data.lua", "Loaded in game"]
    assert all(r.tone == syncstatus.MUTED for r in flow.rows)
