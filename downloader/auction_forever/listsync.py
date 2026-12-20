"""Reliable synchronisation of your lists with Price Broker Forever (report 45, PR C1).

Price Broker Forever reads your lists (sell queue, buy list, craft list, the
prepared test session) and the settings they are worked out with (budget,
automatic buy list, flip rules...) from Data.lua, written by the app
(broker_export.py). Three things can write Data.lua: the window (after every
change of a list or of a setting, and the Send buttons), the statistics job
(statsjob.py, another process, after every run) and a second copy of the app.

The rule: an export made from older inputs never replaces a newer one.

* lists_rev (list_sync, addon.db) goes up in the same transaction as every
  change of a list, whoever makes it: SQLite triggers on the list tables
  (ensure_schema), so a change saved late (LateWrites), by the addon import
  or by another process counts too.
* settings_rev is the revision of the settings a process works with. The
  window raises it (to at least the time in milliseconds) when you save
  Settings or change the budget or your auction house, and gives it to the
  statistics run it starts: a run started with settings read before a change
  keeps its old revision to the end. A process reads the revision BEFORE it
  loads its settings and keeps it with them (read_settings_rev): a process
  that does not know its revision counts as the oldest (0), never the newest.
* stats_rev counts the publications of the statistics: raised (bump_stats)
  in the same transaction that publishes them. A counter, not a time, so a
  clock set back never makes newer statistics look older.

An export reads its stamp (lists_rev, settings_rev, stats_at) first and then
the data, in one read transaction (a snapshot), so Data.lua holds at least
what its stamp says. Right before the files are replaced, commit_guard takes
addon.db's write lock (a lock between processes), compares the stamp with
the one of the last Data.lua written (and its settings revision with the
newest recorded) and refuses (StaleExport) when any part is older; otherwise it replaces the files and records the new stamp and
generation in the same transaction. A refused export leaves the newer file
in place: an obsolete export can never become the last one written.

ListSync is the window's side: after each saved change it waits a little
(DELAY_SECONDS), waits for the late writes still in flight, exports once,
says what really happened (Saved = committed to the database; Sent = Data.lua
replaced; never "loaded": only the game knows, after /reload) and tries
again when the export failed.
"""

from __future__ import annotations

import logging
import sqlite3
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterator

log = logging.getLogger(__name__)

# -- settings (tuning.py, group "work") ----------------------------------------
DELAY_SECONDS = 2.0       # after a change, wait this long, then export once
RETRY_SECONDS = 30.0      # a failed export is tried again after this long
STALE_WARN_AFTER = 3      # refused this many times in a row with changes still not sent:
#                           say so and wait RETRY_SECONDS between tries
QUIT_WAIT_SECONDS = 10.0  # on Quit, wait this long for changes still being saved

# The lists Data.lua is written from (a change of any of them raises lists_rev).
LIST_TABLES = ("my_sell_queue", "my_shopping", "buy_exclusions", "craft_queue", "craft_buyers",
               "tc_plan")
KEYS = ("lists_rev", "settings_rev", "stats_rev", "written_lists_rev", "written_settings_rev",
        "written_stats_rev", "written_gen", "written_at")
SETTINGS_SQL = "UPDATE list_sync SET value = MAX(value, ?) WHERE key = 'settings_rev'"
GUARD_SECONDS = 30.0      # how long an export waits for addon.db's write lock


# -- schema ----------------------------------------------------------------------
def ensure_schema(conn: sqlite3.Connection) -> None:
    """The keys of list_sync and a trigger per list table and change (insert,
    update, delete) that raises lists_rev, in the file of each table
    (addon.db once split). Idempotent; run at every start (a new database
    runs no migration) and by migration 34."""
    from .dbfiles import schema_of

    where = schema_of(conn, "list_sync")
    if not conn.execute(f"SELECT 1 FROM {where}.sqlite_master WHERE type='table' AND"
                        " name='list_sync'").fetchone():
        return
    # written only when missing: opening the database must not wait for
    # another process's write lock
    have = {r[0] for r in conn.execute(f"SELECT key FROM {where}.list_sync")}
    if set(KEYS) - have:
        conn.executemany(f"INSERT OR IGNORE INTO {where}.list_sync (key, value) VALUES (?, 0)",
                         [(k,) for k in KEYS if k not in have])
    objects = {(r[0], r[1]) for r in conn.execute(
        f"SELECT type, name FROM {where}.sqlite_master WHERE type IN ('table', 'trigger')")}
    for table in LIST_TABLES:
        if schema_of(conn, table) != where or ("table", table) not in objects:
            continue   # an older layout: the table is in another file (no trigger can reach)
        for event in ("INSERT", "UPDATE", "DELETE"):
            name = f"list_rev_{table}_{event.lower()}"
            if ("trigger", name) in objects:
                continue
            conn.execute(
                f"CREATE TRIGGER IF NOT EXISTS {where}.{name} AFTER {event} ON {table} BEGIN"
                " UPDATE list_sync SET value = value + 1 WHERE key = 'lists_rev'; END")


# -- stamps ----------------------------------------------------------------------
@dataclass(frozen=True)
class Stamp:
    """What an export is made from: the list revision, the settings revision
    and the statistics revision (publications counted)."""
    lists: int = 0
    settings: int = 0
    stats: int = 0

    def older_parts(self, other: "Stamp") -> list[str]:
        """The parts of this stamp older than `other`'s."""
        names = {"lists": "lists", "settings": "settings", "stats": "statistics"}
        return [names[k] for k in ("lists", "settings", "stats")
                if getattr(self, k) < getattr(other, k)]


class StaleExport(Exception):
    """A newer Data.lua is already written: this export was not."""

    def __init__(self, parts: list[str], written: Stamp, mine: Stamp):
        self.parts, self.written, self.mine = parts, written, mine
        super().__init__(
            "a newer Data.lua is already written (made from newer " + ", ".join(parts)
            + "): this export was left out, the newer file is kept")

    @property
    def settings(self) -> bool:
        """This process's settings are older than those of the file written."""
        return "settings" in self.parts


def _values(conn: sqlite3.Connection) -> dict[str, int] | None:
    try:
        return {str(k): int(v or 0) for k, v in
                conn.execute("SELECT key, value FROM list_sync").fetchall()}
    except sqlite3.OperationalError:
        return None   # a database without list_sync (older layout): no stamps


def bump_stats(conn: sqlite3.Connection) -> None:
    """New statistics are published: raise stats_rev. Call it inside the
    transaction that publishes them (statsjob, HistoryDB.compute_kpis).
    Nothing without list_sync (an older layout)."""
    from .dbfiles import schema_of
    try:
        where = schema_of(conn, "list_sync")
        conn.execute(f"INSERT OR IGNORE INTO {where}.list_sync (key, value) VALUES ('stats_rev', 0)")
        conn.execute(f"UPDATE {where}.list_sync SET value = value + 1 WHERE key = 'stats_rev'")
    except sqlite3.OperationalError as exc:
        log.info("The statistics revision was not raised: %s", exc)


def read_stamp(conn: sqlite3.Connection, settings_rev: int | None = None) -> Stamp | None:
    """The stamp of the data `conn` reads now (call it first in the export's
    read transaction). settings_rev: the revision of the settings this
    process loaded (read_settings_rev); None: unknown, the oldest (0), so an
    export made with settings of unknown age never replaces one made with
    known settings. None without list_sync."""
    values = _values(conn)
    if values is None:
        return None
    return Stamp(values.get("lists_rev", 0), int(settings_rev or 0), values.get("stats_rev", 0))


def written_stamp(values: dict[str, int]) -> Stamp:
    return Stamp(values.get("written_lists_rev", 0), values.get("written_settings_rev", 0),
                 values.get("written_stats_rev", 0))


def state(conn: sqlite3.Connection) -> dict[str, int]:
    """Every value of list_sync ({} without the table)."""
    return _values(conn) or {}


def pending_parts(conn: sqlite3.Connection, settings_rev: int) -> list[str]:
    """What is newer in the database (or in this process's settings) than the
    last Data.lua written: "lists", "settings", "statistics"."""
    values = _values(conn)
    if values is None:
        return []
    now = Stamp(values.get("lists_rev", 0), int(settings_rev), values.get("stats_rev", 0))
    return written_stamp(values).older_parts(now)


def _file_of(conn: sqlite3.Connection, table: str) -> str | None:
    from .dbfiles import schema_of
    schema = schema_of(conn, table)
    for _seq, name, path in conn.execute("PRAGMA database_list").fetchall():
        if name == schema and path:
            return str(path)
    return None


@contextmanager
def commit_guard(conn: sqlite3.Connection, stamp: Stamp | None,
                 timeout: float | None = None) -> Iterator[None]:
    """Hold addon.db's write lock (between processes) around the replacement
    of Data.lua: refuse (StaleExport) when the last file written has a newer
    stamp; after the block, record this stamp and the next generation in the
    same transaction. Also refused: settings older than the newest settings
    revision recorded (a process with settings read before a change, while
    the export with the new settings is not written yet). Without a stamp
    (older database), only the block."""
    path = _file_of(conn, "list_sync") if stamp is not None else None
    if stamp is None or path is None:
        yield
        return
    guard = sqlite3.connect(path, timeout=GUARD_SECONDS if timeout is None else timeout,
                            isolation_level=None)
    try:
        guard.execute("BEGIN IMMEDIATE")
        try:
            values = _values(guard) or {}
            before = written_stamp(values)
            older = stamp.older_parts(before)
            if "settings" not in older and stamp.settings < values.get("settings_rev", 0):
                older.insert(1 if "lists" in older else 0, "settings")
            if older:
                raise StaleExport(older, before, stamp)
            yield
            rows = {"written_lists_rev": stamp.lists, "written_settings_rev": stamp.settings,
                    "written_stats_rev": stamp.stats,
                    "written_gen": values.get("written_gen", 0) + 1,
                    "written_at": int(time.time())}
            guard.executemany("INSERT OR REPLACE INTO list_sync (key, value) VALUES (?, ?)",
                              list(rows.items()))
            guard.execute(SETTINGS_SQL, (stamp.settings,))
            guard.execute("COMMIT")
        except BaseException:
            if guard.in_transaction:
                guard.execute("ROLLBACK")
            raise
    finally:
        guard.close()


def read_pending(db_path: Path, settings_rev: int) -> list[str]:
    """pending_parts with a short read-only connection."""
    from . import dbfiles
    conn = dbfiles.connect_ro(db_path, timeout=5)
    try:
        return pending_parts(conn, settings_rev)
    finally:
        conn.close()


def read_state(db_path: Path) -> dict[str, int]:
    from . import dbfiles
    try:
        conn = dbfiles.connect_ro(db_path, timeout=5)
    except sqlite3.Error:
        return {}
    try:
        return state(conn)
    finally:
        conn.close()


def read_settings_rev(db_path: Path) -> int:
    """The newest settings revision recorded, for a process about to load its
    settings: read it BEFORE loading them (a change saved in between then
    makes this process's exports older, never newer, than they are). 0 when
    unknown. The newest of the recorded and the last written revision: if
    recording a settings change failed while an export still wrote it, the
    written one is newer, and a process must not be refused for ever."""
    st = read_state(Path(db_path))
    return max(int(st.get("settings_rev", 0) or 0), int(st.get("written_settings_rev", 0) or 0))


def load_settings(load: Callable, cfg_file: Path, db_path_of: Callable) -> tuple:
    """(cfg, problems, settings_rev): the settings and the revision read
    before them. The database's place is in the settings, so they are read
    once to find it, then the revision, then the settings again (those are
    the ones used)."""
    cfg, _problems = load(cfg_file)
    try:
        rev = read_settings_rev(db_path_of(cfg))
    except (OSError, sqlite3.Error, ValueError) as exc:
        log.info("The settings revision could not be read: %s", exc)
        rev = 0
    again, problems = load(cfg_file)
    return again, problems, rev


def new_settings_rev(previous: int) -> int:
    """A settings revision newer than `previous` and than any made before
    now (milliseconds), so two copies of the app order theirs by time."""
    return max(int(previous) + 1, int(time.time() * 1000))


# -- the window's side -------------------------------------------------------------
WRITTEN, STALE, STALE_SETTINGS, BUSY, SETUP, FAILED = (
    "written", "stale", "stale_settings", "busy", "setup", "failed")


class ListSync:
    """Exports Data.lua after every saved change of a list or setting (see the
    module text). All calls on one thread (the window's); `schedule(seconds,
    fn)` runs fn later on it, `send(on_done)` starts the export (Settings,
    send_broker_prices: the same function as the Send buttons) and calls
    on_done(ok, text, kind) when it ends, `say(text)` shows a status line."""

    def __init__(self, late, send: Callable, schedule: Callable[[float, Callable], None],
                 say: Callable[[str], None], read_pending: Callable[[int], list[str]] | None = None,
                 save_settings_rev: Callable[[int], object] | None = None,
                 settings_rev: int = 0, read_state: Callable[[], dict] | None = None):
        self.late = late
        self.send = send
        self.schedule = schedule
        self.say = say
        self.read_pending = read_pending
        self.save_settings_rev = save_settings_rev
        self.settings_rev = int(settings_rev)
        self.read_state = read_state
        self.stale = 0            # exports refused in a row (a newer Data.lua was there)
        self.dirty = False        # a change saved that no export started since has
        self.exporting = False
        self.problem = ""         # the last failure, shown until an export succeeds
        self.last_written = 0.0   # time.time() of the last Data.lua this window wrote
        self._token = 0           # the newest schedule (an older one does nothing)
        self._batch = 0
        self._said_setup = ""

    # -- what starts an export
    def request(self) -> None:
        """A change of a list or setting is saved: export it soon."""
        self.dirty = True
        if self._batch:
            return
        self._later(DELAY_SECONDS, self._fire)

    def lists_saved(self) -> None:
        self.request()

    def late_done(self, ok: bool) -> None:
        """LateWrites finished its writes (ok False: one was given up)."""
        failed = self.late.failures()
        if failed or not ok:
            what = ", ".join(dict.fromkeys(failed)) or "a change"
            self.problem = (f"{what[0].upper()}{what[1:]} could NOT be saved (the database"
                            " stayed busy): it is neither in the app nor sent to the addon."
                            " Make it again.")
            self.say(self.problem)
        if self.dirty:     # _fire left it for these writes: never left without a timer
            self.request()
        self.check()

    def settings_changed(self) -> int:
        """Settings Data.lua is written with changed (saved Settings, budget,
        your auction house): a newer settings revision, then an export."""
        self.settings_rev = new_settings_rev(self.settings_rev)
        if self.save_settings_rev is not None:
            try:
                self.save_settings_rev(self.settings_rev)
            except sqlite3.Error as exc:   # the export still carries the new revision
                log.warning("The settings revision could not be saved: %s", exc)
        self.request()
        return self.settings_rev

    def check(self) -> None:
        """Export when the database holds something newer than the last
        Data.lua (a change made by another process, a statistics run whose
        export was refused or failed)."""
        if self.read_pending is None:
            return
        try:
            parts = self.read_pending(self.settings_rev)
        except sqlite3.Error as exc:
            log.info("Could not check what Data.lua is missing: %s", exc)
            return
        if parts:
            self.request()

    def _after_stale(self) -> None:
        """After a refused export: export again if this window still has
        something newer than the file written; otherwise the file written
        already holds everything: say so."""
        if self.read_pending is None:
            if self.dirty:
                self.request()
            return
        try:
            parts = self.read_pending(self.settings_rev)
        except sqlite3.Error as exc:
            log.info("Could not check what Data.lua is missing: %s", exc)
            self.dirty = True
            self._later(RETRY_SECONDS, self._fire)
            return
        if parts:
            self.request()
            return
        self.stale = 0
        self.problem = ""
        if self.dirty or self.exporting or self.late.pending():
            return
        written_at = 0
        if self.read_state is not None:
            try:
                written_at = int(self.read_state().get("written_at", 0) or 0)
            except (sqlite3.Error, ValueError, TypeError):
                written_at = 0
        when = (f" was written at {time.strftime('%H:%M:%S', time.localtime(written_at))}"
                if written_at else " written last")
        self.say(f"Your lists are sent: Price Broker Forever's Data.lua{when} and already holds"
                 " your changes. Type /reload in the game to load them.")

    @contextmanager
    def batch(self) -> Iterator[None]:
        """Several changes, one export (the bulk buttons)."""
        self._batch += 1
        try:
            yield
        finally:
            self._batch -= 1
            if not self._batch and self.dirty:
                self.request()

    # -- state
    def pending(self) -> list[str]:
        """What is not in Data.lua yet, in plain words ([] = nothing)."""
        out = []
        waiting = self.late.pending()
        if waiting:
            out.append(f"{waiting} change(s) waiting to be saved (the database is busy)")
        if self.dirty or self.exporting:
            out.append("saved changes not written to Data.lua yet")
        return out

    # -- internals
    def _later(self, seconds: float, fn: Callable[[], None]) -> None:
        self._token += 1
        token = self._token

        def run() -> None:
            if token == self._token:
                fn()
        self.schedule(seconds, run)

    def _fire(self) -> None:
        if self._batch or self.exporting:
            return      # after the batch / the export in flight (dirty stays)
        if self.late.pending():
            return      # late_done asks again once they are saved
        self.dirty = False
        self.exporting = True
        try:
            self.send(self._sent)
        except Exception as exc:   # never left "exporting" for good
            log.exception("The export to Price Broker Forever could not start")
            if self.exporting:
                self._sent(False, str(exc) or type(exc).__name__, FAILED)

    def _sent(self, ok: bool, text: str, kind: str = "") -> None:
        self.exporting = False
        kind = kind or (WRITTEN if ok else FAILED)
        if kind != STALE:
            self.stale = 0
        if kind == WRITTEN:
            self.problem = ""
            self._said_setup = ""
            self.last_written = time.time()
            waiting = self.late.pending()
            self.say("Your lists are sent: Price Broker Forever's Data.lua was written at "
                     + time.strftime("%H:%M:%S") + ". Type /reload in the game to load them."
                     + (f" {waiting} change(s) still wait to be saved and are sent after."
                        if waiting else ""))
        elif kind == STALE:
            # another export with newer inputs was written meanwhile: see
            # whether this window still has something newer to send
            self.stale += 1
            if self.stale >= STALE_WARN_AFTER:
                self.problem = (
                    "Saved in the app; NOT sent to the addon yet: another export (the statistics,"
                    f" another copy of the app) was newer {self.stale} times in a row, so yours"
                    " was left out. Trying again in"
                    f" {RETRY_SECONDS:.0f} s (or press Send to Price Broker now).")
                self.say(self.problem)
                self._later(RETRY_SECONDS, self._after_stale)
            else:
                self._later(DELAY_SECONDS, self._after_stale)
            return
        elif kind == STALE_SETTINGS:
            self.problem = ("Saved in the app; NOT sent to the addon: the Data.lua written holds"
                            " newer settings (saved in another copy of the app). Restart this"
                            " window to use them.")
            self.say(self.problem)
        elif kind == SETUP:
            self.problem = "Saved in the app; NOT sent to the addon: " + text
            if text != self._said_setup:
                self._said_setup = text
                self.say(self.problem)
        else:   # BUSY or FAILED: tried again
            self.problem = "Saved in the app; NOT sent to the addon: " + text
            self.say(f"{self.problem} Trying again in {RETRY_SECONDS:.0f} s (or press Send to"
                     " Price Broker now).")
            self.dirty = True
            self._later(RETRY_SECONDS, self._fire)
            return
        if self.dirty:
            self._later(DELAY_SECONDS, self._fire)

    def flush(self, export_now: Callable[[], tuple], timeout: float | None = None) -> list[str]:
        """Before the app quits: wait for the changes still being saved, then
        write Data.lua once more if anything is not in it. Returns what is
        still not saved or not sent ([] = all done)."""
        problems = []
        if not self.late.wait(QUIT_WAIT_SECONDS if timeout is None else timeout):
            problems.append(f"{self.late.pending()} change(s) of yours are still waiting to be"
                            " saved (the database is busy). Quitting now loses them.")
        failed = self.late.failures()
        if failed:
            problems.append(", ".join(dict.fromkeys(failed)).capitalize()
                            + " could NOT be saved; make it again after the restart.")
        need = self.dirty or self.exporting
        if not need and self.read_pending is not None:
            try:
                need = bool(self.read_pending(self.settings_rev))
            except sqlite3.Error:
                need = True
        if need:
            ok, text, kind = export_now()
            if kind == STALE:
                # refused: a success only if the file written holds everything
                try:
                    left = (self.read_pending(self.settings_rev)
                            if self.read_pending is not None else ["lists"])
                except sqlite3.Error:
                    left = ["lists"]
                if left:
                    problems.append(
                        "Your lists are saved in the app but NOT sent to the addon: a newer"
                        " Data.lua was written and yours was left out (" + ", ".join(left)
                        + " still not in it). They are sent when the app starts again.")
                else:
                    self.dirty = False
            elif kind not in (WRITTEN, SETUP):
                problems.append("Your lists are saved in the app but NOT sent to the addon: "
                                + text + " They are sent when the app starts again.")
            else:
                self.dirty = False
        return problems
