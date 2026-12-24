"""Data › Status of the new layout (UX plan 25 §3.4 and §4 N-12): the three flows
Blizzard → app, Game → app and App → game, read from what the app already
records, and the observer that keeps the six sync stages (gui/ui/sync.py,
``SyncModel``) in step with the real exports.

Read only: nothing here writes the database, Data.lua, a list or a setting.
The only state of its own is the sync model, kept by the window in prefs.json
(``sync_state``).

Where each stage comes from (nothing new is recorded for it):

* Saved / Writing / Error: the window's list synchronisation (listsync.ListSync,
  report 45 C1): changes waiting to be saved or written (``dirty``, the late
  writes, the parts of the database newer than the last Data.lua), an export
  running (``exporting``) and the reason it failed (``problem``);
* a new Data.lua: the generation and time recorded with every Data.lua written
  (list_sync ``written_gen`` / ``written_at``), whoever wrote it (the window,
  the statistics run, another copy of the app). The generation is the export's
  revision;
* /reload pending -> loaded: unknown: the first of the addon's load records
  newer than the write (ack-load lines, PR 146, kept by the in-game import),
  "I typed /reload", or the time limit after the write (Settings › Advanced
  of the new layout, preference ``sync_reload_minutes``, RELOAD_UNKNOWN_MINUTES
  by default). None of them is evidence of the load (D-06);
* Loaded (receipt): only an addon receipt for the exported revision. The addon
  does not send one yet (PR D is not authorised): RECEIPT_SOURCES is empty, so
  the green stage is never reached with today's addons.
"""

from __future__ import annotations

import logging
import sqlite3
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Callable

if TYPE_CHECKING:   # gui/ui/sync.py imports Qt; this module must not
    from .gui.ui.sync import LoadReceipt, SyncModel, SyncView

log = logging.getLogger(__name__)

# -- settings -----------------------------------------------------------------------
# Written, /reload pending -> loaded: unknown after this many minutes: the default
# of the preference RELOAD_PREF (Settings › Advanced of the new layout). A window
# preference, not a tuning.py setting: tuning.py's values are hashed into every
# Data.lua (settingsHash), and this display limit must not change the export.
RELOAD_UNKNOWN_MINUTES = 30.0
RELOAD_PREF = "sync_reload_minutes"
RELOAD_MINUTES_RANGE = (1, 1440)

POLL_SECONDS = 5.0              # the window reads the app's side this often

# Addon receipts of the Data.lua revision loaded: (conn, region) -> receipts.
# Empty until the addon sends one (PR D); tests register a fake one.
RECEIPT_SOURCES: list[Callable[[sqlite3.Connection, str], list["LoadReceipt"]]] = []


def reload_minutes(value: object = None) -> float:
    """The time limit of "/reload pending" in minutes: the preference's value in
    range, the default when it is missing or unusable."""
    lo, hi = RELOAD_MINUTES_RANGE
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value:
        return RELOAD_UNKNOWN_MINUTES
    return float(min(max(value, lo), hi))


def pending_timeout_s(value: object = None) -> float:
    """The time limit of "/reload pending" in seconds."""
    return reload_minutes(value) * 60.0


# -- the app's side ---------------------------------------------------------------
# A locked or busy database: the WHOLE read gives up after this long (the poll
# is then skipped and the stage shown stays as it was). It is one budget for
# every statement of the read, not a limit per statement: SQLite's busy
# timeout counts per statement, and opening the files alone runs several
# (dbfiles.is_split once per split part, which takes a lock error for "not
# split"), so a per-statement limit made a locked read last 3x the limit, and
# on Windows (coarse Sleep, SQLite's retries of the lock) over 5 s, longer
# than the poll interval: the window then read without pause. The reads run
# off the window's thread (SyncTracker.poll_async); the short limit also
# bounds the synchronous first read when the window opens.
BUSY_TIMEOUT_S = 0.5


def _within(conn: sqlite3.Connection, deadline: float) -> None:
    """The next statements may wait for a lock only until ``deadline``
    (raises the lock error once it has passed)."""
    left = deadline - time.monotonic()
    if left <= 0:
        raise sqlite3.OperationalError("database is locked (read time used up)")
    conn.execute(f"PRAGMA busy_timeout={max(1, int(left * 1000))}")


@dataclass(frozen=True)
class AppSide:
    """What the app records about its writes of Data.lua, read at one moment."""
    unwritten: bool = False     # changes saved (or waiting to be saved) not in Data.lua
    exporting: bool = False     # a write of Data.lua is running
    problem: str = ""           # why the last write failed ("" = none)
    written_gen: int = 0        # generation (revision) of the last Data.lua written
    written_at: float | None = None
    prices_only: bool = False   # what is unwritten is only new statistics (no user change)


@dataclass(frozen=True)
class SyncSnapshot:
    """What the window's ListSync says now: taken on the window's thread (its
    attributes belong there), handed to ``read`` in any thread."""
    unwritten: bool = False
    exporting: bool = False
    problem: str = ""
    settings_rev: int = 0


def snapshot(list_sync) -> SyncSnapshot:
    if list_sync is None:
        return SyncSnapshot()
    late = getattr(list_sync, "late", None)
    waiting = late.pending() if late is not None else 0
    return SyncSnapshot(bool(getattr(list_sync, "dirty", False) or waiting),
                        bool(getattr(list_sync, "exporting", False)),
                        str(getattr(list_sync, "problem", "") or ""),
                        int(getattr(list_sync, "settings_rev", 0) or 0))


@dataclass(frozen=True)
class Reading:
    """One poll: ``ok`` False when the database could not be read (busy,
    locked, missing): nothing else in it is then known."""
    ok: bool
    side: AppSide = AppSide()
    full: bool = False
    ack_load_at: float | None = None
    receipts: tuple = ()


def read(snap: SyncSnapshot, db_path, region: str = "", full: bool = False,
         timeout: float = BUSY_TIMEOUT_S) -> Reading:
    """The app's side (and, when ``full``, the newest addon load record and the
    addon receipts) with ONE short read-only connection. Safe in any thread;
    never raises: a database that cannot be read in ``timeout`` gives
    ``Reading(ok=False)``."""
    from . import dbfiles, listsync
    if db_path is None:
        return Reading(True, AppSide(snap.unwritten, snap.exporting, snap.problem), full)
    conn = None
    deadline = time.monotonic() + timeout
    try:
        # check_first: a locked history.db is seen by ONE statement before the
        # split files are looked for (is_split takes a lock error for "not
        # split" after waiting the whole limit).
        conn = dbfiles.connect_ro(db_path, timeout=timeout, check_first=True)
        # Every file readable now, or this poll is skipped at once (the readers
        # below take a lock error for "no record", which would look like news;
        # a split part missed because history.db was locked meanwhile has used
        # up the time, so _within skips the poll then).
        for _seq, name, _file in conn.execute("PRAGMA database_list").fetchall():
            if name != "temp":
                _within(conn, deadline)
                conn.execute(f'SELECT count(*) FROM "{name}".sqlite_master').fetchone()
        _within(conn, deadline)
        state = listsync.state(conn)
        unwritten, prices_only = snap.unwritten, False
        if not unwritten and not snap.exporting:
            parts = listsync.pending_parts(conn, snap.settings_rev)
            unwritten = bool(parts)
            prices_only = unwritten and set(parts) <= {"statistics"}
        ack_at: float | None = None
        receipts: tuple = ()
        if full:
            ack_at = newest_ack_load(conn, region)
            receipts = tuple(read_receipts(conn, region))
    except Exception as exc:   # busy, locked, missing: this poll is skipped
        log.info("The sync stage could not be read now: %s", exc)
        return Reading(False, full=full)
    finally:
        if conn is not None:
            conn.close()
    at = state.get("written_at") or 0
    side = AppSide(unwritten, snap.exporting, snap.problem,
                   int(state.get("written_gen", 0) or 0), float(at) if at else None,
                   prices_only)
    return Reading(True, side, full, ack_at, receipts)


def data_id(db_path) -> str:
    """The data folder the sync state belongs to (part of the revision's identity)."""
    import os
    from pathlib import Path
    if db_path is None:
        return ""
    try:
        return os.path.normcase(str(Path(db_path).resolve().parent))
    except (OSError, RuntimeError):
        return os.path.normcase(str(Path(db_path).parent))


def newest_ack_load(conn: sqlite3.Connection | None, region: str) -> float | None:
    """Time of the newest addon load record kept (ack-load, PR 146), any install
    of the region; None when there is none. It tells THAT the game loaded app data
    then, not which revision (it is not a receipt, D-06)."""
    if conn is None:
        return None
    from . import decisionjournal
    try:
        kept = decisionjournal.ack_loads(conn, region)
    except sqlite3.Error:
        return None
    times = [a.get("at") for lines in kept.values() if isinstance(lines, list)
             for a in lines if isinstance(a, dict)]
    good = [float(t) for t in times if isinstance(t, (int, float)) and not isinstance(t, bool)
            and t > 0]
    return max(good) if good else None


def read_receipts(conn: sqlite3.Connection | None, region: str) -> list["LoadReceipt"]:
    """The addon receipts of the imported addon data (none until PR D)."""
    out: list = []
    if conn is None:
        return out
    for source in RECEIPT_SOURCES:
        try:
            out.extend(source(conn, region) or [])
        except (sqlite3.Error, ValueError, TypeError, KeyError) as exc:
            log.warning("Addon receipts could not be read: %s", exc)
    return out


# -- the observer -------------------------------------------------------------------
@dataclass
class SyncObserver:
    """Moves a ``SyncModel`` with what the app records (``observe``). Level based:
    each call compares the model with the app's side and sends it only the events
    that the difference proves; calling it twice with the same side changes
    nothing. It never makes the model green: only ``receive_receipt`` can, and only
    for the exported revision (the model's own rules)."""
    model: "SyncModel"
    timeout_s: float = RELOAD_UNKNOWN_MINUTES * 60.0
    seen_ack_at: float | None = None
    # the record's own time of the Data.lua of model.revision: with the
    # generation, the revision's identity (a generation equal to the one kept
    # but written at another time is another file: start over)
    record_at: float | None = None
    _receipts_seen: set = field(default_factory=set)

    def observe(self, side: AppSide, ack_load_at: float | None = None,
                receipts: list | tuple = ()) -> bool:
        """Apply the app's side (and, when read, the newest addon load record and the
        addon receipts). True when the model changed (to be saved)."""
        m = self.model
        before = m.to_dict()
        m.pending_timeout_s = self.timeout_s
        wrote = False
        other_file = (0 < side.written_gen == m.revision and self.record_at is not None
                      and side.written_at is not None
                      and abs(side.written_at - self.record_at) > 0.001)
        if side.written_gen > m.revision:
            wrote = m.written(side.written_gen, side.written_at)
            if wrote:
                self.record_at = side.written_at
        elif (0 < side.written_gen < m.revision or other_file) and not m.writing:
            # the database was replaced (restored, moved), or this generation is
            # another file than the one kept: the record is the truth
            log.info("sync: Data.lua generation %s (written %s) is not the one kept (%s);"
                     " starting over", side.written_gen, side.written_at, m.revision)
            self.model = m = type(m)(m.pending_timeout_s, m.clock)
            wrote = m.written(side.written_gen, side.written_at)
            self.record_at = side.written_at
        elif side.written_gen == m.revision and self.record_at is None:
            self.record_at = side.written_at     # kept before the identity was
        if side.unwritten and not m.changes:
            m.mark_saved(1, prices_only=side.prices_only)
        elif side.unwritten and not side.prices_only and m.prices_only:
            m.prices_only = False      # a change of the user's is waiting too
        if side.exporting and not m.writing and not wrote:
            m.start_write()
        elif not side.exporting and m.writing:
            if side.problem:
                m.write_failed(side.problem)
            else:
                m.write_ended()
        if side.problem and not side.exporting and not m.writing:
            if m.stage != "error" or m.error != side.problem:
                m.write_failed(side.problem)
        elif not side.problem and m.stage == "error":
            m.error_cleared()
        if not side.unwritten and not side.exporting and m.changes:
            m.all_written()
        if ack_load_at is not None:
            self.seen_ack_at = ack_load_at
        if self.seen_ack_at is not None:
            m.ack_load_seen(self.seen_ack_at)
        for r in receipts:
            m.receive_receipt(r)
        m.tick()
        return m.to_dict() != before


# -- the three flows ------------------------------------------------------------------
OK, INFO, WARN, BAD, MUTED = "ok", "info", "warning", "error", "muted"


@dataclass(frozen=True)
class Row:
    label: str
    value: str
    tone: str = ""        # "" = plain text, else a gui/ui/style.py tone


@dataclass(frozen=True)
class Flow:
    key: str
    title: str
    rows: tuple[Row, ...]


FLOW_TITLES = {"blizzard": "Blizzard \u2192 app", "game": "Game \u2192 app",
               "app": "App \u2192 game"}


def _clock(ts: float | None) -> str:
    if not ts:
        return "--:--"
    try:
        return time.strftime("%H:%M", time.localtime(ts))
    except (OverflowError, ValueError, OSError, TypeError):
        return "--:--"


def age_text(seconds: float) -> str:
    minutes = max(0, int(seconds / 60))
    if minutes < 120:
        return f"{minutes} min"
    hours = minutes // 60
    return f"{hours} h" if hours < 48 else f"{hours // 24} d"


def data_allows(data_time: float | None, now: float) -> Row:
    """What the age of the newest market data allows (the stale limit of Settings ›
    Advice, alerts.STALE_MINUTES)."""
    from . import alerts, preview
    if not data_time:
        if preview.active():   # PO 24-12: never ask for a download preview does not run
            return Row("What it allows", "no market data in the copy (downloads are off in"
                       " preview)", MUTED)
        return Row("What it allows", "no market data yet: download first", BAD)
    if alerts.is_stale(data_time, now):
        return Row("What it allows", f"older than {alerts.STALE_MINUTES:g} min: prices and"
                   " chances may be out of date", WARN)
    return Row("What it allows", f"normal advice (data under {alerts.STALE_MINUTES:g} min old)",
               OK)


def blizzard_flow(data_time: float | None, market: str, interval_min: float | None,
                  last_run_at: float | None, requests_hour: int | None,
                  now: float) -> Flow:
    from . import preview
    # delta review 24-12, P3-3: no data in the copy is not a fault in preview
    missing = MUTED if preview.active() else BAD
    rows = [Row("Last download", _clock(data_time) if data_time else
                ("none in the copy" if preview.active() else "none yet"),
                "" if data_time else missing),
            Row("Snapshot age", age_text(now - data_time) if data_time else "unknown",
                "" if data_time else missing),
            data_allows(data_time, now),
            Row("Market", market or "\u2014")]
    if interval_min and preview.active():
        # PO 24-12: the saved interval, and that no automatic download runs
        rows.append(Row("Automatic download", preview.effective(f"every {interval_min:g} min"),
                        MUTED))
    elif interval_min:
        rows.append(Row("Next automatic", f"every {interval_min:g} min"))
    if last_run_at:
        rows.append(Row("Last run of the download", _clock(last_run_at)))
    if requests_hour is not None:
        rows.append(Row("API requests, last hour", f"{requests_hour:,}"))
    return Flow("blizzard", FLOW_TITLES["blizzard"], tuple(rows))


def game_flow(ingame: dict | None, ack_load_at: float | None, now: float) -> Flow:
    ingame = ingame or {}
    copied = ingame.get("last_copy_at")
    checked = ingame.get("last_check_at")
    from . import preview
    if preview.active():   # delta review 24-12, P3-3: the game's files are not read
        off = f" \u00b7 {preview.OFF}"
        return Flow("game", FLOW_TITLES["game"], (
            Row("In-game scan read", (f"{_clock(copied)} (in the copy)" if copied else
                                      "no scan in the copy") + off, MUTED),
            Row("Addon files checked", (_clock(checked) if checked else "not checked") + off,
                MUTED),
            Row("In-game scans stored", f"{int(ingame.get('scans') or 0):,}"),
            Row("Newest addon load seen", (f"{_clock(ack_load_at)} (it does not say which"
                                           " Data.lua)" if ack_load_at else
                                           "none imported") + off, MUTED)))
    rows = [Row("In-game scan read", _clock(copied) if copied else "no scan yet",
                "" if copied else MUTED),
            Row("Addon files checked", _clock(checked) if checked else "not yet"),
            Row("In-game scans stored", f"{int(ingame.get('scans') or 0):,}"),
            Row("Newest addon load seen", (f"{_clock(ack_load_at)} (it does not say which"
                                           " Data.lua)") if ack_load_at else "none imported yet",
                "" if ack_load_at else MUTED)]
    return Flow("game", FLOW_TITLES["game"], tuple(rows))


def loaded_text(view: "SyncView") -> tuple[str, str]:
    """The "Loaded in game" row of App → game, from the same stage view as the chip."""
    if view.stage == "preview":
        return "game sync disabled in preview", MUTED
    if view.stage == "loaded":
        return view.short, OK
    if view.stage == "unknown":
        return "unknown (no receipt from the addon)", "unconfirmed"
    if view.stage == "pending":
        return "not yet: type /reload", INFO
    return "not yet: Data.lua is not written", MUTED if view.stage != "error" else BAD


def app_flow(model: "SyncModel", view: "SyncView") -> Flow:
    saved = model.saved_at
    if view.stage == "preview":     # Data.lua is never written: nothing failed
        loaded, tone = loaded_text(view)
        return Flow("app", FLOW_TITLES["app"], (
            Row("Data.lua", "never written in preview", MUTED),
            Row("Loaded in game", loaded, tone)))
    if view.stage == "error":
        written = Row("Data.lua", "not written", BAD)
    elif view.stage in ("saved", "writing"):
        written = Row("Data.lua", "writing\u2026" if view.stage == "writing" else
                      "not written yet", INFO)
    elif model.written_at:
        written = Row("Data.lua", f"written {_clock(model.written_at)}")
    else:
        written = Row("Data.lua", "not written yet", MUTED)
    loaded, tone = loaded_text(view)
    rows = [Row("Saved in the app", _clock(saved) if saved else "\u2014"), written,
            Row("Revision", str(model.revision) if model.revision else "\u2014"),
            Row("Loaded in game", loaded, tone)]
    if view.next_action:
        rows.append(Row("Next safe action", view.next_action))
    return Flow("app", FLOW_TITLES["app"], tuple(rows))
