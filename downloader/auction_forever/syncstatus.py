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
@dataclass(frozen=True)
class AppSide:
    """What the app records about its writes of Data.lua, read at one moment."""
    unwritten: bool = False     # changes saved (or waiting to be saved) not in Data.lua
    exporting: bool = False     # a write of Data.lua is running
    problem: str = ""           # why the last write failed ("" = none)
    written_gen: int = 0        # generation (revision) of the last Data.lua written
    written_at: float | None = None


def app_side(list_sync, db_path) -> AppSide:
    """AppSide from the window's ListSync and the record of the last Data.lua
    written (two short read-only reads; a database that cannot be read counts as
    nothing written)."""
    from . import listsync
    state = listsync.read_state(db_path) if db_path is not None else {}
    unwritten = False
    exporting = False
    problem = ""
    if list_sync is not None:
        exporting = bool(getattr(list_sync, "exporting", False))
        problem = str(getattr(list_sync, "problem", "") or "")
        late = getattr(list_sync, "late", None)
        waiting = late.pending() if late is not None else 0
        unwritten = bool(getattr(list_sync, "dirty", False) or waiting)
        if not unwritten and not exporting and db_path is not None:
            try:
                unwritten = bool(listsync.read_pending(
                    db_path, int(getattr(list_sync, "settings_rev", 0) or 0)))
            except sqlite3.Error as exc:
                log.info("Could not read what Data.lua misses: %s", exc)
    at = state.get("written_at") or 0
    return AppSide(unwritten, exporting, problem, int(state.get("written_gen", 0) or 0),
                   float(at) if at else None)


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
    _receipts_seen: set = field(default_factory=set)

    def observe(self, side: AppSide, ack_load_at: float | None = None,
                receipts: list | tuple = ()) -> bool:
        """Apply the app's side (and, when read, the newest addon load record and the
        addon receipts). True when the model changed (to be saved)."""
        m = self.model
        before = m.to_dict()
        m.pending_timeout_s = self.timeout_s
        wrote = False
        if side.written_gen > m.revision:
            wrote = m.written(side.written_gen, side.written_at)
        elif 0 < side.written_gen < m.revision and not m.writing:
            # the database was replaced (restored, moved): its record is the truth
            log.info("sync: Data.lua generation %s is below the one kept (%s); starting over",
                     side.written_gen, m.revision)
            self.model = m = type(m)(m.pending_timeout_s, m.clock)
            wrote = m.written(side.written_gen, side.written_at)
        if side.unwritten and not m.changes:
            m.mark_saved(1)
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
    from . import alerts
    if not data_time:
        return Row("What it allows", "no market data yet: download first", BAD)
    if alerts.is_stale(data_time, now):
        return Row("What it allows", f"older than {alerts.STALE_MINUTES:g} min: prices and"
                   " chances may be out of date", WARN)
    return Row("What it allows", f"normal advice (data under {alerts.STALE_MINUTES:g} min old)",
               OK)


def blizzard_flow(data_time: float | None, market: str, interval_min: float | None,
                  last_run_at: float | None, requests_hour: int | None,
                  now: float) -> Flow:
    rows = [Row("Last download", _clock(data_time) if data_time else "none yet",
                "" if data_time else BAD),
            Row("Snapshot age", age_text(now - data_time) if data_time else "unknown",
                "" if data_time else BAD),
            data_allows(data_time, now),
            Row("Market", market or "\u2014")]
    if interval_min:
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
    if view.stage == "loaded":
        return view.short, OK
    if view.stage == "unknown":
        return "unknown (no receipt from the addon)", "unconfirmed"
    if view.stage == "pending":
        return "not yet: type /reload", INFO
    return "not yet: Data.lua is not written", MUTED if view.stage != "error" else BAD


def app_flow(model: "SyncModel", view: "SyncView") -> Flow:
    saved = model.saved_at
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
