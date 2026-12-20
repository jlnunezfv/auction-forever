"""Report 45 PR C1: reliable synchronisation of the lists with Price Broker
Forever (listsync.py). Every saved change of a list or setting reaches
Data.lua; late writes keep their order and are waited for; a write given up
is never announced as saved or sent; an export made from older inputs (lists,
settings, statistics) never replaces a newer Data.lua, between threads and
between processes. Races are made deterministic with hooks (no sleeps that
decide the outcome)."""

from __future__ import annotations

import subprocess
import sys
import textwrap
import threading
import time
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from auction_forever import (background, broker_export as be, dbfiles, listsync, migrations,
                             sellqueue)
from auction_forever.history import HistoryDB
from auction_forever.market import WatchlistStore
import test_integrity_app as harness
from test_integrity_app import (HOME, REGION, T0, kpi, lock_lists, lua_block, manual_send,
                                queue_rows, shared_stub)

env = harness.env   # the fixture of the report 45 harness

ROOT = Path(__file__).resolve().parents[1]


def written(conn) -> dict:
    return listsync.state(conn)


def export_rev(folder: Path) -> str:
    text = (folder / "Data.lua").read_text()
    line = next(ln for ln in text.splitlines() if ln.strip().startswith("exportRev"))
    return line.strip()


def stats(conn, at: int) -> int:
    """A statistics run published at `at` (what statsjob.finish records: the
    time, and stats_rev raised in the same transaction). Returns stats_rev."""
    conn.execute("INSERT OR REPLACE INTO meta VALUES ('kpis_v2_computed_at', ?)", (str(at),))
    listsync.bump_stats(conn)
    conn.commit()
    return written(conn)["stats_rev"]


# -- the database counts every change of a list ----------------------------------------------
def test_every_change_of_a_list_raises_the_list_revision(env):
    c = env.conn

    def rev():
        return written(c)["lists_rev"]

    steps = [
        "INSERT INTO my_sell_queue (region, market, item_id, suffix, position, added_at)"
        " VALUES ('eu', 'pve_horde', 1, '', 1, 1)",
        "UPDATE my_sell_queue SET units = 5",
        "DELETE FROM my_sell_queue",
        "INSERT INTO my_shopping (region, market, item_id, suffix, max_price, added_at)"
        " VALUES ('eu', 'pve_horde', 1, '', 5, 1)",
        "DELETE FROM my_shopping",
        "INSERT INTO buy_exclusions (region, market, item_id, suffix, excluded_at)"
        " VALUES ('eu', 'pve_horde', 1, '', 1)",
        "INSERT INTO craft_queue (region, market, recipe_id, crafts, added_at)"
        " VALUES ('eu', 'pve_horde', 7, 2, 1)",
        "INSERT INTO craft_buyers (region, character) VALUES ('eu', 'Main-Realm')",
    ]
    for sql in steps:
        before = rev()
        c.execute(sql)
        c.commit()
        assert rev() == before + 1, sql
    before = rev()
    c.execute("INSERT INTO watchlist (item_id, suffix, added_at) VALUES (9, '', 1)")
    c.commit()
    assert rev() == before                                   # not sent to the addon


def test_migration_34_adds_the_triggers_and_changes_no_list(tmp_path):
    path = tmp_path / "history.db"
    db = HistoryDB(path)
    sellqueue.add(db.conn, REGION, HOME, 2449, "", 100, None, now=T0)
    db.close()
    conn = dbfiles.connect(path)
    for (name,) in conn.execute("SELECT name FROM addon.sqlite_master WHERE type='trigger'"
                                " AND name LIKE 'list_rev_%'").fetchall():
        conn.execute(f"DROP TRIGGER addon.{name}")
    conn.execute("DELETE FROM list_sync")
    conn.execute("UPDATE meta SET value='33' WHERE key='schema_version'")
    conn.commit()
    conn.close()
    assert migrations.apply(dbfiles.connect(path)) == [34, 35]
    db = HistoryDB(path)
    assert migrations.version(db.conn) == migrations.latest() >= 34
    assert [r[:3] for r in queue_rows(db.conn)] == [(HOME, 2449, 100)]
    sellqueue.add(db.conn, REGION, HOME, 765, "", None, None, now=T0)
    assert written(db.conn)["lists_rev"] == 1
    db.close()


# -- the window's writes ----------------------------------------------------------------------
def test_each_list_change_of_the_window_asks_for_one_export(env):
    calls: list = []
    store = WatchlistStore(env.path, on_lists_saved=lambda: calls.append(1))
    changes = [
        lambda: store.add_to_sell_queue(REGION, HOME, 2449, "", None),
        lambda: store.remove_from_sell_queue(REGION, HOME, 2449, ""),
        lambda: store.clear_sell_queue(REGION, HOME),
        lambda: store.add_shopping(REGION, HOME, 765, "", 40, 10, 80),
        lambda: store.remove_shopping(REGION, HOME, 765, ""),
        lambda: store.set_craft(REGION, HOME, 7, 3),
        lambda: store.set_craft(REGION, HOME, 7, 0),
        lambda: store.clear_crafts(REGION, HOME),
        lambda: store.set_craft_buyers(REGION, ["A-R", "B-R"]),
    ]
    for i, change in enumerate(changes, 1):
        assert change() is True                              # saved (committed)
        assert len(calls) == i
    store.add(2449)                                          # the watchlist is not sent
    assert len(calls) == len(changes)


def test_craft_buyers_change_in_one_transaction(env):
    """Independent review 2.4: DELETE + N INSERT in separate writes let an
    export see "no buyer" (= every character) half way."""
    store = WatchlistStore(env.path)
    store.set_craft_buyers(REGION, ["A-R"])
    before = written(env.conn)["lists_rev"]
    store.set_craft_buyers(REGION, ["B-R", "C-R"])
    assert written(env.conn)["lists_rev"] == before + 3        # one commit: 1 delete, 2 adds
    seen: list = []
    reader = dbfiles.connect_ro(env.path)
    seen.append(sorted(r[0] for r in reader.execute("SELECT character FROM craft_buyers")))
    reader.close()
    assert seen == [["B-R", "C-R"]]


def test_a_late_change_is_not_saved_yet_and_asks_for_no_export(env, monkeypatch):
    monkeypatch.setattr(background, "WINDOW_WRITE_SECONDS", 0.1)
    calls: list = []
    env.db.close()
    blocker = lock_lists(env.path)
    store = WatchlistStore(env.path, on_lists_saved=lambda: calls.append(1))
    try:
        assert store.add_to_sell_queue(REGION, HOME, 2449, "", None) is False
        assert store.late.pending() == 1 and calls == []
    finally:
        blocker.rollback()
        blocker.close()
    assert store.late.wait(15)


class GatedLate(background.LateWrites):
    """LateWrites whose thread stops before each write until let go: the
    write is taken off the queue but not made (in flight)."""

    def __init__(self, done=None):
        super().__init__(done)
        self.taken = threading.Event()
        self.go = threading.Event()

    def _write(self, db_path, sql, args):
        self.taken.set()
        assert self.go.wait(15)
        return super()._write(db_path, sql, args)


def test_a_later_remove_never_overtakes_an_add_in_flight(env):
    """Independent review 2.4: while the late thread makes a write it took off
    the queue, a later change must queue behind it, not go to the database
    directly (the entry would come back)."""
    late = GatedLate()
    store = WatchlistStore(env.path, late)
    late.put(env.path, [(sellqueue.ADD_SQL, sellqueue.add_args(REGION, HOME, 2449, "", None))],
             what="an addition to the sell queue")
    assert late.taken.wait(15)
    assert late._queue.qsize() == 0 and late.pending() == 1    # in flight
    assert store.remove_from_sell_queue(REGION, HOME, 2449, "") is False   # queued behind
    late.go.set()
    assert late.wait(15)
    assert queue_rows(env.conn) == []                          # added, then removed


def test_a_write_given_up_is_reported_as_failed_and_named(env, monkeypatch):
    monkeypatch.setattr(background, "BUSY_SECONDS", 0.05)
    env.db.close()
    blocker = lock_lists(env.path)
    calls: list = []
    late = background.LateWrites(done=lambda ok: calls.append(ok))
    late.put(env.path, sellqueue.REMOVE_SQL, (REGION, HOME, 2449, ""),
             what="a removal from the sell queue")
    try:
        assert late.wait(20)
    finally:
        blocker.rollback()
        blocker.close()
    assert calls == [False]
    assert late.failures() == ["a removal from the sell queue"]
    assert late.failures() == []                               # taken


# -- ListSync, with fakes -----------------------------------------------------------------------
class FakeLate:
    def __init__(self):
        self.waiting = 0
        self.failed: list = []

    def pending(self):
        return self.waiting

    def failures(self, take=True):
        out = list(self.failed)
        if take:
            self.failed.clear()
        return out

    def wait(self, _timeout=0):
        return self.waiting == 0


class Clock:
    """schedule(seconds, fn): kept until run()."""

    def __init__(self):
        self.due: list = []

    def __call__(self, seconds, fn):
        self.due.append((seconds, fn))

    def run(self, longest: float = 1e9) -> int:
        ran = 0
        while True:
            ready = [d for d in self.due if d[0] <= longest]
            if not ready:
                return ran
            for d in ready:
                self.due.remove(d)
                d[1]()
                ran += 1


def make_sync(results=None, pending=None, **kw):
    late, clock, said, sends = FakeLate(), Clock(), [], []
    results = list(results or [])

    def send(on_done):
        sends.append(on_done)
        if results:
            on_done(*results.pop(0))
    sync = listsync.ListSync(late, send, clock, said.append,
                             read_pending=(lambda rev: pending(rev)) if pending else None, **kw)
    return NS(sync=sync, late=late, clock=clock, said=said, sends=sends)


OK = (True, "written", listsync.WRITTEN)


def test_changes_close_together_make_one_export():
    t = make_sync([OK])
    t.sync.request()
    t.sync.request()
    t.sync.request()
    assert t.sends == []                                       # waits DELAY_SECONDS
    t.clock.run(listsync.DELAY_SECONDS)
    assert len(t.sends) == 1
    assert "Data.lua was written" in t.said[-1] and "/reload" in t.said[-1]
    assert not any("loaded" in s.lower() for s in t.said)


def test_the_export_waits_for_the_late_writes_and_their_outcome():
    t = make_sync([OK], pending=lambda _rev: ["lists"])
    t.late.waiting = 1
    t.sync.request()
    t.clock.run()
    assert t.sends == []                                       # still being saved
    t.late.waiting = 0
    t.sync.late_done(True)
    t.clock.run()
    assert len(t.sends) == 1


def test_a_write_given_up_is_never_announced_as_saved_or_sent():
    t = make_sync([OK], pending=lambda _rev: [])
    t.late.failed = ["a removal from the sell queue"]
    t.sync.late_done(False)
    t.clock.run()
    assert t.sends == []                                       # nothing newer was saved
    assert "could NOT be saved" in t.said[-1] and "removal from the sell queue" in t.said[-1]
    assert not any("sent" in s and "NOT" not in s for s in t.said)
    assert t.sync.problem


def test_a_change_during_an_export_is_exported_after_it():
    t = make_sync()
    t.sync.request()
    t.clock.run()
    assert len(t.sends) == 1                                   # in flight
    t.sync.request()
    t.clock.run()
    assert len(t.sends) == 1                                   # never two at once
    t.sends[0](*OK)
    t.clock.run()
    assert len(t.sends) == 2


def test_a_failed_export_says_not_sent_and_is_tried_again():
    t = make_sync([(False, "Data.lua is in use", listsync.FAILED), OK])
    t.sync.request()
    t.clock.run(listsync.DELAY_SECONDS)
    assert len(t.sends) == 1
    assert t.said[-1].startswith("Saved in the app; NOT sent to the addon: Data.lua is in use")
    assert [d[0] for d in t.clock.due] == [listsync.RETRY_SECONDS]
    t.clock.run()
    assert len(t.sends) == 2 and "Data.lua was written" in t.said[-1] and not t.sync.problem


def test_a_superseded_export_checks_again_and_stale_settings_stop():
    seen: list = []
    t = make_sync([(False, "newer", listsync.STALE)], pending=lambda rev: seen.append(rev) or [])
    t.sync.request()
    t.clock.run()
    assert len(t.sends) == 1 and seen                          # looked whether to send again
    t2 = make_sync([(False, "newer settings", listsync.STALE_SETTINGS)])
    t2.sync.request()
    t2.clock.run()
    assert len(t2.sends) == 1 and t2.clock.due == []           # no loop
    assert "another copy of the app" in t2.said[-1]


def test_a_folder_problem_is_said_once():
    t = make_sync([(False, "Choose the AddOns folder.", listsync.SETUP)] * 2)
    for _ in range(2):
        t.sync.request()
        t.clock.run()
    assert len(t.sends) == 2 and len(t.said) == 1


def test_a_bulk_change_is_one_export():
    t = make_sync([OK])
    with t.sync.batch():
        for _ in range(5):
            t.sync.lists_saved()
        t.clock.run()
        assert t.sends == []
    t.clock.run()
    assert len(t.sends) == 1


def test_a_settings_change_raises_the_revision_and_exports(monkeypatch):
    saved: list = []
    t = make_sync([OK, OK], save_settings_rev=saved.append, settings_rev=10**15)
    first = t.sync.settings_changed()
    second = t.sync.settings_changed()
    assert 10**15 < first < second and saved == [first, second]
    t.clock.run()
    assert len(t.sends) == 1


def test_quit_flushes_and_names_what_is_left():
    t = make_sync(pending=lambda _rev: [])
    assert t.sync.flush(lambda: pytest.fail("nothing to send")) == []
    t.sync.request()
    assert t.sync.flush(lambda: OK) == [] and not t.sync.dirty
    t.late.waiting = 2
    t.late.failed = ["an addition to the buy list"]
    t.sync.request()
    problems = t.sync.flush(lambda: (False, "the game holds Data.lua", listsync.FAILED), 0)
    assert "2 change(s) of yours are still waiting to be saved" in problems[0]
    assert "An addition to the buy list could NOT be saved" in problems[1]
    assert "NOT sent to the addon: the game holds Data.lua" in problems[2]


def test_a_waiting_change_is_said_to_wait_and_quit_names_it(env, monkeypatch):
    """Never "saved" before the database confirmed it; Quit names a change
    still waiting; once saved it reaches Data.lua."""
    monkeypatch.setattr(background, "WINDOW_WRITE_SECONDS", 0.1)
    kpi(env.conn, 2449, price_24h_80=145, p50=120)
    env.db.close()
    blocker = lock_lists(env.path)
    sh = shared_stub(env, [])
    try:
        text = sh.queue_to_sell(2449, "", None, market=HOME)
        assert "Waiting to be saved" in text and "Saved" not in text
        assert not (env.folder / "Data.lua").exists()             # nothing sent yet
        problems = sh.sync.flush(sh.window.pages["settings"].export_now, timeout=0.1)
        assert "still waiting to be saved" in problems[0]
    finally:
        blocker.rollback()
        blocker.close()
    assert sh.store.late.wait(15)
    # late.done runs on the writer's thread right after wait() returns (no
    # window thread to post to here): wait for its export, never a race
    deadline = time.monotonic() + 15
    while "itemID = 2449" not in lua_block(env.folder, "sellQueue") \
            and time.monotonic() < deadline:
        time.sleep(0.02)
    assert "itemID = 2449" in lua_block(env.folder, "sellQueue")
    assert sh.sync.flush(sh.window.pages["settings"].export_now, timeout=1) == []


# -- one export function, never an older file -------------------------------------------------
def test_manual_send_and_automatic_export_carry_the_budget(env):
    kpi(env.conn, 2449, price_24h_80=145, p50=120)
    sh = shared_stub(env, [], prefs={"flip_budget": 70000})
    sh.queue_to_sell(2449, "", None, market=HOME)
    text = (env.folder / "Data.lua").read_text()
    assert "budget = 70000" in text and "itemID = 2449" in lua_block(env.folder, "sellQueue")
    assert any("Data.lua was written" in t for t in sh.said)


def test_an_export_reading_older_lists_never_replaces_a_newer_one(env, monkeypatch):
    """Two exports overlap: A reads the lists, then B (after a change) reads
    and writes. A must not replace B's file when it gets to write."""
    kpi(env.conn, 2449, price_24h_80=145, p50=120)
    kpi(env.conn, 765, price_24h_80=45, p50=44)
    sellqueue.add(env.conn, REGION, HOME, 2449, "", None, None, now=T0)
    real = be.collect
    state = {"inside": False}

    def collect_then_b(*a, **k):
        data = real(*a, **k)
        if not state["inside"]:
            state["inside"] = True
            sellqueue.add(env.conn, REGION, HOME, 765, "", None, None, now=T0)   # a change
            manual_send(env)                                                   # export B
        return data
    monkeypatch.setattr(be, "collect", collect_then_b)
    conn = dbfiles.connect_ro(env.path)
    try:
        with pytest.raises(listsync.StaleExport) as exc:
            be.export(conn, REGION, env.folder, HOME)                          # export A
    finally:
        conn.close()
    assert exc.value.parts == ["lists"] and not exc.value.settings
    assert "itemID = 765" in lua_block(env.folder, "sellQueue")              # B's file kept
    state_now = written(env.conn)
    assert state_now["written_lists_rev"] == state_now["lists_rev"] == 2
    assert state_now["written_gen"] == 1
    assert not list(env.folder.glob("*.tmp"))                                # nothing left


def test_a_run_with_settings_read_before_a_change_never_overwrites(env, monkeypatch):
    """Independent review 2.4: the statistics run keeps the settings it started
    with; the window wrote Data.lua with newer ones meanwhile."""
    from auction_forever import flipping
    kpi(env.conn, 2449, price_24h_80=145, p50=120)
    monkeypatch.setattr(flipping, "AUTO_BUY_LIST", False)
    conn = dbfiles.connect_ro(env.path)
    try:
        be.export(conn, REGION, env.folder, HOME, budget=111, settings_rev=2_000)   # window
    finally:
        conn.close()
    cfg = NS(broker_enabled=True, broker_data_path=str(env.folder), wow_addons_path="",
             region=REGION)
    (env.root / "prefs.json").write_text('{"flip_budget": 999}')
    assert be.export_after_download(env.conn, cfg, env.root, env.root,
                                    settings_rev=1_000) is None             # the run's
    assert "budget = 111" in (env.folder / "Data.lua").read_text()
    assert be.load_status(env.root).get("error", "") == ""                  # not a failure
    assert written(env.conn)["written_settings_rev"] == 2_000


def test_new_statistics_left_out_are_sent_by_the_window(env):
    """The run's export was left out (older settings); the window sees the
    newer statistics and writes them with its own settings."""
    kpi(env.conn, 2449, price_24h_80=145, p50=120)
    first = stats(env.conn, T0)
    sh = shared_stub(env, [])
    rev = sh.sync.settings_changed()
    assert export_rev(env.folder) == f"exportRev = {{ lists = 0, settings = {rev}, stats = {first} }},"
    second = stats(env.conn, T0 + 600)                         # a run published...
    cfg = NS(broker_enabled=True, broker_data_path=str(env.folder), wow_addons_path="",
             region=REGION)
    assert be.export_after_download(env.conn, cfg, None, env.root, settings_rev=rev - 1) is None
    assert f"stats = {first} " in export_rev(env.folder)       # ...its export left out
    assert listsync.read_pending(env.path, rev) == ["statistics"]
    sh.sync.check()                                            # app.py: stats_finished
    assert f"stats = {second} " in export_rev(env.folder)
    assert listsync.read_pending(env.path, rev) == []


def test_an_older_statistics_read_never_replaces_newer_ones(env, monkeypatch):
    kpi(env.conn, 2449, price_24h_80=145, p50=120)
    stats(env.conn, T0)
    real = be.collect
    state = {"inside": False}

    def collect_then_publish(*a, **k):
        data = real(*a, **k)
        if not state["inside"]:
            state["inside"] = True
            state["rev"] = stats(env.conn, T0 + 60)
            manual_send(env)
        return data
    monkeypatch.setattr(be, "collect", collect_then_publish)
    conn = dbfiles.connect_ro(env.path)
    try:
        with pytest.raises(listsync.StaleExport) as exc:
            be.export(conn, REGION, env.folder, HOME)
    finally:
        conn.close()
    assert exc.value.parts == ["statistics"]
    assert f"stats = {state['rev']} " in export_rev(env.folder)


def test_a_failed_replace_keeps_the_old_file_and_records_nothing(env, monkeypatch):
    kpi(env.conn, 2449, price_24h_80=145, p50=120)
    manual_send(env)
    before = (env.folder / "Data.lua").read_text()
    gen = written(env.conn)["written_gen"]
    sellqueue.add(env.conn, REGION, HOME, 2449, "", None, None, now=T0)
    real = be.os.replace

    def locked(src, dst):
        if str(dst).endswith("Data.lua"):
            raise PermissionError("the game holds the file")
        return real(src, dst)
    monkeypatch.setattr(be.os, "replace", locked)
    with pytest.raises(OSError):
        manual_send(env)
    assert (env.folder / "Data.lua").read_text() == before
    assert written(env.conn)["written_gen"] == gen                  # rolled back
    assert listsync.read_pending(env.path, 0) == ["lists"]          # still to send
    assert not list(env.folder.glob("*.tmp"))


def test_the_check_and_the_replace_hold_the_lock_between_processes(env):
    """Another process holding addon.db's write lock: the export waits for it
    (and fails after GUARD_SECONDS), it never checks and writes around it."""
    kpi(env.conn, 2449, price_24h_80=145, p50=120)
    blocker = lock_lists(env.path)
    try:
        conn = dbfiles.connect_ro(env.path)
        try:
            stamp = listsync.read_stamp(conn)
            with pytest.raises(Exception) as exc:
                with listsync.commit_guard(conn, stamp, timeout=0.2):
                    pytest.fail("entered without the lock")
            assert "locked" in str(exc.value) or "busy" in str(exc.value)
        finally:
            conn.close()
    finally:
        blocker.rollback()
        blocker.close()


# -- two processes --------------------------------------------------------------------------------
CHILD = textwrap.dedent("""
    import sys
    from pathlib import Path
    from auction_forever import broker_export as be, dbfiles, listsync
    db, folder, rev, times = Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
    written = stale = 0
    for _ in range(times):
        conn = dbfiles.connect_ro(db, timeout=30)
        try:
            be.export(conn, "eu", folder, "pve_horde", budget=rev, settings_rev=rev)
            written += 1
        except listsync.StaleExport as exc:
            assert exc.settings, exc.parts
            stale += 1
        finally:
            conn.close()
    print(written, stale)
""")


def run_child(env, rev: int, times: int) -> subprocess.Popen:
    return subprocess.Popen([sys.executable, "-c", CHILD, str(env.path), str(env.folder),
                             str(rev), str(times)], cwd=ROOT, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True)


def test_two_processes_exporting_at_once_end_with_the_newest_settings(env):
    kpi(env.conn, 2449, price_24h_80=145, p50=120)
    children = [run_child(env, rev, 6) for rev in (1_000, 3_000, 2_000)]
    outs = []
    for child in children:
        out, err = child.communicate(timeout=120)
        assert child.returncode == 0, err
        outs.append(tuple(int(x) for x in out.split()))
    assert outs[1] == (6, 0)                                   # the newest is never refused
    assert export_rev(env.folder).startswith("exportRev = { lists = 0, settings = 3000,")
    assert "budget = 3000" in (env.folder / "Data.lua").read_text()
    state_now = written(env.conn)
    assert state_now["written_settings_rev"] == 3_000
    assert state_now["written_gen"] == sum(o[0] for o in outs)


def test_a_process_waiting_with_old_settings_writes_nothing_after_a_newer_export(env):
    """Deterministic across processes: the child (old settings) has its file
    ready and waits for the lock while this process writes a newer Data.lua;
    once it gets the lock it must give up."""
    kpi(env.conn, 2449, price_24h_80=145, p50=120)
    blocker = sqlite_lock(env.path)
    child = run_child(env, 1_000, 1)
    deadline = time.monotonic() + 60
    while not list(env.folder.glob("Data.lua*.tmp")) and time.monotonic() < deadline:
        time.sleep(0.02)                                       # the child waits at the lock
    assert list(env.folder.glob("Data.lua*.tmp")), "the child never reached the lock"
    # the newer export, made while the child waits (this process holds the lock)
    (env.folder / "Data.lua").write_text("-- newer\n")
    blocker.executemany("INSERT OR REPLACE INTO list_sync (key, value) VALUES (?, ?)",
                        [("written_settings_rev", 5_000), ("written_gen", 7)])
    blocker.execute("COMMIT")
    blocker.close()
    out, err = child.communicate(timeout=120)
    assert child.returncode == 0, err
    assert out.split() == ["0", "1"]                           # refused
    assert (env.folder / "Data.lua").read_text() == "-- newer\n"
    assert written(env.conn)["written_gen"] == 7


def sqlite_lock(db_path: Path):
    """addon.db's write lock, held as commit_guard takes it."""
    import sqlite3
    conn = sqlite3.connect(dbfiles.addon_path(db_path), isolation_level=None)
    conn.execute("BEGIN IMMEDIATE")
    return conn


# -- independent review of C1 (C1_revision.md) -------------------------------------------------------
def test_a_clock_set_back_never_blocks_the_lists(env, monkeypatch):
    """P1-1: statistics published with the clock an hour ahead, then with the
    clock set back: the stats part is a counter, so the next change of a list
    still reaches Data.lua (no refusal, no loop)."""
    import datetime as dt
    from auction_forever import history, kpis
    kpi(env.conn, 2449, price_24h_80=145, p50=120)
    monkeypatch.setattr(kpis, "compute_kpis", lambda *a, **k: 0)

    class Ahead(dt.datetime):
        shift = 3600

        @classmethod
        def now(cls, tz=None):
            return dt.datetime.fromtimestamp(T0 + cls.shift, tz)
    monkeypatch.setattr(history, "datetime", Ahead)
    env.db.compute_kpis()                                      # published at T0 + 1 h
    sh = shared_stub(env, [])
    sh.sync.settings_changed()
    first = written(env.conn)["written_stats_rev"]
    Ahead.shift = 0
    env.db.compute_kpis()                                      # the clock set back
    assert written(env.conn)["stats_rev"] == first + 1         # still newer
    sh.queue_to_sell(2449, "", None, market=HOME)
    assert "itemID = 2449" in lua_block(env.folder, "sellQueue")
    assert written(env.conn)["written_stats_rev"] == first + 1
    assert listsync.read_pending(env.path, sh.sync.settings_rev) == []
    assert not any("NOT sent" in t for t in sh.said)


def test_the_statistics_job_raises_the_statistics_revision(tmp_path):
    from test_background import _db_with_market, _never, _quiet
    from auction_forever import statsjob
    db_path = tmp_path / "history.db"
    _db_with_market(db_path)
    before = listsync.read_state(db_path).get("stats_rev", 0)
    assert statsjob.run(_quiet, _never, str(db_path), force=True).ran
    assert listsync.read_state(db_path)["stats_rev"] == before + 1


def test_refused_again_and_again_says_so_and_backs_off():
    """P1-1: refused exports with changes still not in Data.lua: after
    STALE_WARN_AFTER in a row the status bar says so and the next try waits
    RETRY_SECONDS (no silent loop every DELAY_SECONDS)."""
    stale = (False, "newer", listsync.STALE)
    t = make_sync([stale] * 10, pending=lambda _rev: ["lists"])
    t.sync.request()
    t.clock.run(listsync.DELAY_SECONDS)                        # every short wait, in turn
    assert len(t.sends) == listsync.STALE_WARN_AFTER
    assert len(t.said) == 1                                    # said once, at the last
    assert "NOT sent to the addon yet" in t.said[-1] and t.sync.problem
    assert [d[0] for d in t.clock.due] == [listsync.RETRY_SECONDS]   # backed off
    t.clock.run(listsync.DELAY_SECONDS)
    assert len(t.sends) == listsync.STALE_WARN_AFTER                 # nothing before it


def test_a_refusal_with_nothing_left_confirms_what_is_sent():
    """P2-4: the newer file already holds the change: say it is sent."""
    t = make_sync([(False, "newer", listsync.STALE)], pending=lambda _rev: [],
                  read_state=lambda: {"written_at": T0})
    t.sync.request()
    t.clock.run()
    assert "Your lists are sent" in t.said[-1] and "already holds" in t.said[-1]
    assert time.strftime("%H:%M:%S", time.localtime(T0)) in t.said[-1]
    assert not t.sync.problem and t.clock.due == []


def test_quit_after_a_refused_export_is_not_a_success():
    """P1-1: Quit never reports success when its export was refused and
    Data.lua still misses something."""
    left = {"parts": ["lists"]}
    t = make_sync(pending=lambda _rev: left["parts"])
    problems = t.sync.flush(lambda: (False, "newer", listsync.STALE))
    assert problems and "NOT sent" in problems[0] and "lists" in problems[0]
    left["parts"] = []
    t.sync.request()
    assert t.sync.flush(lambda: (False, "newer", listsync.STALE)) == []


def test_late_writes_done_never_leave_a_change_without_a_timer():
    """P2-3: _fire left a saved change for the late writes; when they end and
    the check fails, the change is still exported."""
    import sqlite3

    def broken(_rev):
        raise sqlite3.OperationalError("database is locked")
    t = make_sync([OK], pending=broken)
    t.late.waiting = 1
    t.sync.request()
    t.clock.run()
    assert t.sends == [] and t.sync.dirty
    t.late.waiting = 0
    t.sync.late_done(True)
    t.clock.run()
    assert len(t.sends) == 1


def test_a_process_with_old_settings_is_refused_and_the_newer_file_stays(env):
    """P1-2: a process (console mode, a second copy) loaded its settings
    before the window saved newer ones. Its export (the revision it read
    before loading them, or none at all) never replaces the window's file."""
    kpi(env.conn, 2449, price_24h_80=145, p50=120)
    cfg_file = env.root / "config.json"
    cfg_file.write_text("old")
    loads: list = []

    def load(path):
        loads.append(Path(path).read_text())
        return NS(text=loads[-1]), []
    old_cfg, problems, old_rev = listsync.load_settings(load, cfg_file, lambda _c: env.path)
    assert problems == [] and old_rev == 0 and len(loads) == 2   # read before the settings
    sh = shared_stub(env, [], prefs={"flip_budget": 111})        # the window
    new_rev = sh.sync.settings_changed()
    assert "budget = 111" in (env.folder / "Data.lua").read_text()
    cfg = NS(broker_enabled=True, broker_data_path=str(env.folder), wow_addons_path="",
             region=REGION)
    (env.root / "prefs.json").write_text('{"flip_budget": 999}')
    for rev in (old_rev, None):                                  # known old, or unknown
        assert be.export_after_download(env.conn, cfg, env.root, env.root,
                                        settings_rev=rev) is None
        assert "budget = 111" in (env.folder / "Data.lua").read_text()
    assert written(env.conn)["written_settings_rev"] == new_rev
    assert listsync.read_settings_rev(env.path) == new_rev       # a new process: the newest


def test_the_revision_is_read_before_the_settings():
    """P1-2: a change saved while a process loads its settings makes its
    revision older than its settings, never newer."""
    order: list = []

    def load(_path):
        order.append("settings")
        return NS(), []
    import auction_forever.listsync as ls
    real = ls.read_settings_rev
    try:
        ls.read_settings_rev = lambda _p: order.append("revision") or 7
        _cfg, _problems, rev = ls.load_settings(load, Path("config.json"), lambda _c: Path("x"))
    finally:
        ls.read_settings_rev = real
    assert rev == 7 and order == ["settings", "revision", "settings"]


def test_the_guard_refuses_settings_older_than_the_newest_recorded(env):
    """P2-1: the window recorded newer settings whose export is not written
    yet: an export with older settings is refused, not written before it."""
    kpi(env.conn, 2449, price_24h_80=145, p50=120)
    store = WatchlistStore(env.path)
    store.settings_changed(2_000)                              # recorded, not written yet
    conn = dbfiles.connect_ro(env.path)
    try:
        with pytest.raises(listsync.StaleExport) as exc:
            be.export(conn, REGION, env.folder, HOME, settings_rev=1_500)
        assert exc.value.settings
        be.export(conn, REGION, env.folder, HOME, settings_rev=2_000)   # the window's
    finally:
        conn.close()
    assert written(env.conn)["written_settings_rev"] == 2_000


def test_methodology_explains_the_list_synchronisation():
    from auction_forever import methodology
    text = " ".join(methodology.markdown().split())
    for part in ("Your lists reach the addon", "An old export never replaces a newer one",
                 "waits to be saved", "never says the game loaded it", "Quitting"):
        assert part in text, part


def test_settings_rev_read_is_never_older_than_the_written_one(tmp_path):
    """Review VERIFICACION_P1 P2: a written revision newer than the recorded
    one (recording failed, export succeeded) must not refuse new processes
    for ever."""
    import sqlite3
    from auction_forever import listsync
    db = tmp_path / "addon.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE list_sync (key TEXT PRIMARY KEY, value INTEGER NOT NULL)")
    conn.executemany("INSERT INTO list_sync VALUES (?, ?)",
                     [("settings_rev", 5), ("written_settings_rev", 9)])
    conn.commit()
    conn.close()
    assert listsync.read_settings_rev(db) == 9
