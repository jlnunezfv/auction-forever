"""The six sync stages of App -> Data.lua -> /reload -> game (plan 25 §3.4, D-06).

``SyncModel`` is a pure state machine (no Qt); ``SyncChip`` shows it.

Evidence rules (D-06, 22-12), enforced here and unit-tested:
* every export (write of Data.lua) has a revision number; a new export
  invalidates any earlier confirmation;
* only an addon receipt whose revision equals the exported revision confirms
  the load ("Loaded (receipt)", the only green state);
* a late receipt of an older revision never confirms a newer one;
* the time limit (30 min by default) and "I typed /reload" only move
  "written, /reload pending" to "loaded: unknown"; they are NOT load evidence;
* an in-game import with an addon load record newer than the write
  (ack-load) also moves pending -> unknown, and is not evidence of WHICH
  revision was loaded either. "Newer" is strictly later: the record of a
  write and an addon load record both have whole seconds, and two exports
  can be written within one second (with the same generatedAt), so a load
  record of the same second as the write may be of the file before it;
* the state (revision, stage, times, receipt) is serialisable, so it
  survives closing and opening the app;
* there is no "Checked in game" option (D-06);
* a change saved while Data.lua is being written is not in that file: after
  the write the model stays "Saved" (posts postponed) until the next write,
  and a receipt for the written revision is never green while the app holds
  changes that are not written yet;
* writes may overlap (tasks run in parallel): every write in flight is
  tracked by its revision with the changes it covers. A write that ends
  subtracts only its own changes; the stage stays "Writing" while any write
  is still running, and a receipt confirms only when no write is in flight,
  no change is unwritten, and it is for the newest written revision;
* the time limit counts with the window's monotonic clock too, so a wall
  clock set back does not keep "/reload pending" beyond the limit; an
  addon load record dated later than now (a clock that was ahead) is not
  taken;
* a restored state that does not hold together (timestamps that are not
  finite or out of range, a receipt older than the write, a revision too
  close to ``MAX_REVISION`` to write again) is downgraded or reset, never
  shown green, and showing it never raises.

In preview (preview.py) Data.lua is never written: the chip shows the neutral
``preview_view()`` ("Preview · Game sync disabled"), not a failure; a
simulated scenario (Data › Status, developers and demos only) is shown with
"Simulated" in front of every text (``SyncChip.set_mode``).
"""

from __future__ import annotations

import logging
import math
import time
from dataclasses import dataclass
from typing import Callable

from PySide6.QtWidgets import QLabel, QWidget

from .style import Themed, qss, tone

SAVED = "saved"
WRITING = "writing"
PENDING = "pending"        # written · /reload pending
ERROR = "error"
UNKNOWN = "unknown"        # loaded: unknown (written, probably reloaded, no receipt)
LOADED = "loaded"          # loaded (receipt for the exported revision)
STAGES = (SAVED, WRITING, PENDING, ERROR, UNKNOWN, LOADED)
# Not a stage of the model: what the chip shows in preview, where Data.lua is never
# written (nothing failed, there is nothing to sync).
PREVIEW = "preview"
PREVIEW_SHORT = "Preview \u00b7 Game sync disabled"
SIMULATED = "Simulated"

# Why pending became unknown: none of them is evidence of the load.
REASON_TIMEOUT = "timeout"
REASON_USER_RELOAD = "user_reload"
REASON_ACK_LOAD = "ack_load"
UNKNOWN_REASONS = (REASON_TIMEOUT, REASON_USER_RELOAD, REASON_ACK_LOAD)

PENDING_TIMEOUT_S = 30 * 60   # plan §3.4: configurable (Settings › Advanced when used)
STATE_VERSION = 1
# A restored timestamp outside (0, MAX_TIMESTAMP] or a revision above MAX_REVISION
# is damage, not data (year 3000; far more exports than a lifetime of play).
MAX_TIMESTAMP = 32_503_680_000.0
MAX_REVISION = 2**31 - 1
# A restored revision above this is damage too: the model must still be able to
# write many more revisions after it (otherwise it would stay "Writing" for good).
MAX_RESTORED_REVISION = MAX_REVISION // 2

# A wall clock this far ahead of now is a clock that was wrong, not a record.
CLOCK_SLACK_S = 60.0
# The window's own clock for the time limit (never set back); tests replace it.
monotonic: Callable[[], float] = time.monotonic

log = logging.getLogger(__name__)

UNCONFIRMED_TOOLTIP = ("The addon has not confirmed which file it loaded. Check in AF-Sell"
                       " that the queue shows what you expect.")


@dataclass(frozen=True)
class LoadReceipt:
    """The addon's receipt: it loaded the Data.lua of ``revision`` at ``loaded_at``."""
    revision: int
    loaded_at: float

    def to_dict(self) -> dict:
        return {"revision": self.revision, "loaded_at": self.loaded_at}

    def is_valid(self) -> bool:
        """An int revision (not a bool) and a finite, plausible load time."""
        return _valid_revision(self.revision) and _valid_time(self.loaded_at)

    @classmethod
    def from_dict(cls, d: dict) -> "LoadReceipt":
        """Strict: a revision that is not an int (a bool, a float, a string) or a load
        time that is not a finite number is refused with ValueError."""
        rev, at = d["revision"], d["loaded_at"]
        if not _valid_revision(rev):
            raise ValueError(f"receipt revision must be a positive int, not {rev!r}")
        if isinstance(at, bool) or not isinstance(at, (int, float)) or not _valid_time(at):
            raise ValueError(f"receipt time must be a finite timestamp, not {at!r}")
        return cls(rev, float(at))


def _valid_revision(rev: object) -> bool:
    return (isinstance(rev, int) and not isinstance(rev, bool)
            and 0 < rev <= MAX_REVISION)


def _valid_time(ts: object) -> bool:
    if isinstance(ts, bool) or not isinstance(ts, (int, float)):
        return False
    return math.isfinite(ts) and 0 < ts <= MAX_TIMESTAMP


def _restore_time(value: object) -> float | None:
    """A restored timestamp, or None when it is missing or damaged."""
    if value is None or isinstance(value, bool):
        return None
    try:
        ts = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError, OverflowError):
        return None
    return ts if _valid_time(ts) else None


@dataclass(frozen=True)
class SyncView:
    """What the screens show for a stage (same text everywhere, plan §3.4 point 6)."""
    stage: str
    tone: str           # a gui/ui/style.py tone
    short: str          # chip text
    text: str           # one-line explanation
    next_action: str    # "Next safe action"
    tooltip: str
    posts_postponed: bool


def _clock(ts: float | None) -> str:
    """HH:MM, or "--:--" for a missing or damaged time. Never raises (Windows raises
    OSError for negative times, every platform for NaN, inf and huge values)."""
    if not _valid_time(ts):
        return "--:--"
    try:
        return time.strftime("%H:%M", time.localtime(ts))
    except (OverflowError, ValueError, OSError, TypeError):
        return "--:--"


class SyncModel:
    """State of App -> Data.lua -> game. ``clock`` returns epoch seconds."""

    def __init__(self, pending_timeout_s: float = PENDING_TIMEOUT_S,
                 clock: Callable[[], float] = time.time):
        if pending_timeout_s <= 0:
            raise ValueError("pending_timeout_s must be positive")
        self.pending_timeout_s = float(pending_timeout_s)
        self.clock = clock
        self.stage = SAVED
        self.revision = 0            # last exported revision (0 = nothing exported yet)
        self.changes = 0             # changes saved in the app and not written yet
        # Change bookkeeping for overlapping writes: ``_saved_seq`` counts every change
        # saved (a running total), ``_written_seq`` is the running total the newest
        # finished write covered, and ``_in_flight`` maps the revision of each write
        # still running to the running total it covers (changes saved before it began).
        self._saved_seq = 0
        self._written_seq = 0
        self._in_flight: dict[int, int] = {}
        self._before_write = SAVED     # the stage when the first write in flight began
        self.saved_at: float | None = None
        self.written_at: float | None = None
        self.error = ""
        self.unknown_reason: str | None = None
        self.receipt: LoadReceipt | None = None
        # the changes not written are only new statistics (no change of the user's)
        self.prices_only = False
        # monotonic() when the time limit of the current write started counting
        self._pending_mono: float | None = None

    # -- events ------------------------------------------------------------------
    def mark_saved(self, changes: int = 1, prices_only: bool = False) -> None:
        """Changes saved in the app; Data.lua is written next. ``prices_only``:
        what waits is only new statistics (the user saved nothing)."""
        n = max(0, int(changes))
        self.prices_only = bool(prices_only) and (self.prices_only or not self.changes)
        self.changes += n
        self._saved_seq += n
        self.saved_at = self.clock()
        if not self._in_flight:
            self.stage = SAVED

    @property
    def writing(self) -> bool:
        """A write of Data.lua is in flight."""
        return bool(self._in_flight)

    def start_write(self, revision: int | None = None) -> int:
        """A write of Data.lua of ``revision`` starts: it contains the changes saved
        until now. Changes saved during the write are not in it and stay to be written
        next. Without ``revision`` the next free one is used. Returns the revision the
        write is tracked by: pass it to ``written()`` / ``write_failed()``."""
        if revision is None:
            revision = max([self.revision, *self._in_flight]) + 1
        elif isinstance(revision, bool) or not isinstance(revision, int):
            raise TypeError(f"export revision must be an int, not {revision!r}")
        if not self._in_flight:
            self._before_write = self.stage
        self._in_flight[revision] = self._saved_seq
        self.stage = WRITING
        self.error = ""
        return revision

    def write_failed(self, message: str, revision: int | None = None) -> None:
        """The write of ``revision`` failed (every write in flight when None)."""
        if revision is None:
            self._in_flight.clear()
        else:
            self._in_flight.pop(revision, None)
        self.stage = ERROR
        self.error = str(message)

    def written(self, revision: int, at: float | None = None) -> bool:
        """Data.lua of ``revision`` is written (at ``at``, epoch seconds, when the
        record of the write says when; never later than now). A new export resets the
        confirmation.

        Returns False for a revision that is not newer than the last one: a late,
        older export finishing after a newer one is ignored (it only stops being in
        flight). If changes were saved while the file was being written, they are not
        in it: the stage becomes Saved (posts postponed), not "written". While another
        write is still in flight the stage stays Writing."""
        if isinstance(revision, bool) or not isinstance(revision, int):
            raise TypeError(f"export revision must be an int, not {revision!r}")
        stale = revision <= self.revision or revision > MAX_REVISION
        if revision in self._in_flight:
            covers = self._in_flight.pop(revision)
        elif self._in_flight and not stale:
            # a write not announced under this revision: assume the oldest write in
            # flight ended (it covers the fewest changes, so nothing is over-counted)
            covers = self._in_flight.pop(min(self._in_flight))
        else:
            covers = self._saved_seq
        if stale:
            log.warning("sync: export revision %s ignored (last %s)", revision, self.revision)
            if self.stage == WRITING and not self._in_flight:
                # the newer write already ended: back to what it left
                self.stage = PENDING if self.revision > 0 and not self.changes else SAVED
            return False
        self.revision = revision
        now = self.clock()
        self.written_at = (min(float(at), now) if at is not None and _valid_time(at)
                           else now)
        self._pending_mono = monotonic()
        if covers > self._written_seq:
            self.changes = max(0, self.changes - (covers - self._written_seq))
            self._written_seq = covers
        if not self.changes:
            self.prices_only = False
        self.error = ""
        self.receipt = None
        self.unknown_reason = None
        if self._in_flight:
            self.stage = WRITING   # a newer (or other) write is still running
        else:
            self.stage = SAVED if self.changes else PENDING
        return True

    def write_ended(self) -> None:
        """Every write in flight ended without a new file (the export was left out
        because a newer Data.lua was there, or it had nothing to write). Nothing is
        confirmed by it: the stage goes back to what the last file written left
        (Saved while changes are unwritten), never to a better one."""
        if not self._in_flight:
            return
        self._in_flight.clear()
        if self.stage != WRITING:
            return
        before = self._before_write
        if self.changes or self.revision <= 0 or self.written_at is None:
            self.stage = SAVED
        elif before in (UNKNOWN, LOADED):
            self.stage = before if before == UNKNOWN or self.receipt is not None else UNKNOWN
            if self.stage == UNKNOWN:
                self.unknown_reason = self.unknown_reason or REASON_TIMEOUT
        else:
            self.stage = PENDING

    def all_written(self) -> None:
        """The app's own record says the last Data.lua written holds every change
        saved (nothing pending, no write in flight): the count of unwritten changes
        is cleared and Saved becomes "written, /reload pending". Not load evidence."""
        if self._in_flight or not self.changes:
            return
        self._written_seq = self._saved_seq
        self.changes = 0
        self.prices_only = False
        if self.stage == SAVED and self.revision > 0 and self.written_at is not None:
            self.stage = PENDING
            self.unknown_reason = None
            self.receipt = None

    def error_cleared(self) -> None:
        """The failure is gone without a new file (the app's record says nothing
        failed any more): back to Saved, or to "/reload pending" when the last file
        written holds everything. Never green."""
        if self.stage != ERROR or self._in_flight:
            return
        self.error = ""
        if self.changes or self.revision <= 0 or self.written_at is None:
            self.stage = SAVED
        else:
            self.stage = PENDING
            self.receipt = None
            self.unknown_reason = None

    def user_typed_reload(self) -> None:
        """The "I typed /reload" button: not evidence of the load."""
        self._to_unknown(REASON_USER_RELOAD)

    def ack_load_seen(self, at: float) -> None:
        """An in-game import has an addon load record at ``at``. If it is after the
        write (a later second), pending -> unknown; it does not say which revision
        was loaded."""
        if at > self.clock() + CLOCK_SLACK_S:
            return     # dated later than now: recorded with a clock that was ahead
        # strictly later: whole seconds on both sides, and a file written in the same
        # second as an earlier one may be the one this record is not about
        if self.written_at is not None and at > self.written_at:
            self._to_unknown(REASON_ACK_LOAD)

    def tick(self) -> None:
        """Pending for longer than the time limit -> unknown (not evidence). The
        time counts by the wall clock since the write and by the monotonic clock
        since this process saw it pending, whichever is longer: a wall clock set
        back never keeps "/reload pending" beyond the limit."""
        if self.stage != PENDING or not _valid_time(self.written_at):
            return
        if self._pending_mono is None:
            self._pending_mono = monotonic()
        elapsed = max(self.clock() - self.written_at, monotonic() - self._pending_mono)
        if elapsed >= self.pending_timeout_s:
            self._to_unknown(REASON_TIMEOUT)

    def receive_receipt(self, receipt: LoadReceipt) -> bool:
        """The addon's receipt. Confirms only the exported revision; True if it did."""
        if not isinstance(receipt, LoadReceipt) or not receipt.is_valid():
            return False
        if self.changes:
            return False   # the app holds changes the written file does not have
        if self._in_flight:
            return False   # a write is running: the file is being replaced
        if (self.revision <= 0 or receipt.revision != self.revision
                or self.stage not in (PENDING, UNKNOWN)):
            return False   # older (or unknown) revision, or the file changed since
        if self.written_at is not None and (not _valid_time(self.written_at)
                                            or receipt.loaded_at < self.written_at):
            return False   # loaded before this revision was written: cannot be it
        self.receipt = receipt
        self.unknown_reason = None
        self.stage = LOADED
        return True

    def _to_unknown(self, reason: str) -> None:
        if self.stage == PENDING:
            self.stage = UNKNOWN
            self.unknown_reason = reason

    # -- reading -------------------------------------------------------------------
    @property
    def confirmed(self) -> bool:
        """Loaded with a receipt for the exported revision (the only green state)."""
        return (self.stage == LOADED and self.receipt is not None and self.revision > 0
                and self.receipt.revision == self.revision and self.changes == 0
                and not self._in_flight
                and self.receipt.is_valid()
                and (self.written_at is None or (_valid_time(self.written_at)
                                                 and self.receipt.loaded_at >= self.written_at)))

    def view(self) -> SyncView:
        self.tick()
        n = self.changes
        chs = f"{n} change{'s' if n != 1 else ''}"
        written = _clock(self.written_at)
        stage = self.stage
        if self._in_flight and stage != ERROR:
            stage = WRITING   # a write is running: never green, posts postponed
        elif n and stage in (PENDING, UNKNOWN, LOADED):
            stage = SAVED   # unwritten changes: never green, posts postponed
        if stage == SAVED and self.prices_only:
            return SyncView(SAVED, "pending", "New prices \u00b7 not written yet",
                            f"New prices from the statistics run {_clock(self.saved_at)}."
                            " Data.lua is not written yet.", "Wait: Data.lua is written next",
                            "New prices; Data.lua is written next.", True)
        if stage == SAVED:
            return SyncView(SAVED, "pending", "Saved in the app \u00b7 not written yet",
                            f"Saved in the app {_clock(self.saved_at)} ({chs}). Data.lua is not"
                            " written yet.", "Wait: Data.lua is written next",
                            "Saved in the app; Data.lua is written next.", True)
        if stage == WRITING:
            return SyncView(WRITING, "pending", "Writing Data.lua\u2026",
                            f"Saved in the app ({chs}). Writing Data.lua\u2026",
                            "Wait: writing Data.lua\u2026", "Writing Data.lua\u2026", True)
        if stage == PENDING:
            return SyncView(PENDING, "info", f"Written {written} \u00b7 type /reload",
                            f"Saved and written to Data.lua {written}. Type /reload in the game"
                            " to load it. Loaded in game: not confirmed yet (no receipt from"
                            " the addon).", "Type /reload in the game",
                            "Written; the game still has the previous file until /reload.", True)
        if stage == ERROR:
            return SyncView(ERROR, "error", "Data.lua not written \u2014 Retry",
                            f"Saved in the app, but Data.lua could not be written ({chs}"
                            f" waiting). {self.error} The game still has the previous file."
                            .replace("  ", " ").strip(),
                            "Recover: write Data.lua again", self.error or "Write failed.", True)
        if self.confirmed:
            at = _clock(self.receipt.loaded_at if self.receipt else None)
            return SyncView(LOADED, "ok", f"Loaded \u2713 (receipt {at})",
                            f"Loaded in game {at}: the addon reported this file"
                            f" (revision {self.revision}) in its receipt.", "",
                            f"Receipt from the addon for revision {self.revision}.", False)
        # UNKNOWN, and any LOADED state without a valid receipt (never green)
        return self.unconfirmed_view()

    def unconfirmed_view(self) -> SyncView:
        """Written, load not confirmed (also the fallback for any inconsistent state)."""
        written = _clock(self.written_at)
        return SyncView(UNKNOWN, "unconfirmed", f"Written {written} \u00b7 load not confirmed",
                        f"Data.lua written {written}. Whether the game loaded it is unknown"
                        " (no receipt yet).", "Check in AF-Sell, then post",
                        UNCONFIRMED_TOOLTIP, False)

    # -- persistence -------------------------------------------------------------
    def to_dict(self) -> dict:
        return {"version": STATE_VERSION, "stage": self.stage, "revision": self.revision,
                "changes": self.changes, "saved_at": self.saved_at,
                "written_at": self.written_at, "error": self.error,
                "unknown_reason": self.unknown_reason,
                "receipt": self.receipt.to_dict() if self.receipt else None,
                "prices_only": self.prices_only}

    @classmethod
    def from_dict(cls, d: dict | None, pending_timeout_s: float = PENDING_TIMEOUT_S,
                  clock: Callable[[], float] = time.time) -> "SyncModel":
        """Restore a saved state. Anything that does not hold together is downgraded,
        never upgraded: LOADED without a matching receipt becomes unknown, and a write
        cut by closing the app becomes "saved" (written again next)."""
        m = cls(pending_timeout_s, clock)
        if not isinstance(d, dict) or d.get("version") != STATE_VERSION:
            return m
        try:
            rev = d.get("revision") or 0
            if (isinstance(rev, bool) or not isinstance(rev, int)
                    or rev > MAX_RESTORED_REVISION):
                raise ValueError(f"damaged revision {rev!r}")
            m.revision = max(0, rev)
            changes = d.get("changes") or 0
            if isinstance(changes, bool) or not isinstance(changes, int):
                raise ValueError(f"damaged change count {changes!r}")
            m.changes = max(0, changes)
            m._saved_seq = m.changes
            m.saved_at = _restore_time(d.get("saved_at"))
            m.written_at = _restore_time(d.get("written_at"))
            m.error = str(d.get("error") or "")
            m.prices_only = bool(d.get("prices_only")) and m.changes > 0
            reason = d.get("unknown_reason")
            m.unknown_reason = reason if reason in UNKNOWN_REASONS else None
            r = d.get("receipt")
            try:
                m.receipt = LoadReceipt.from_dict(r) if isinstance(r, dict) else None
            except (TypeError, ValueError, KeyError):
                m.receipt = None   # a damaged receipt is no receipt
            stage = d.get("stage")
        except (TypeError, ValueError, KeyError):
            return cls(pending_timeout_s, clock)
        if stage not in STAGES:
            stage = SAVED
        if stage == WRITING:
            stage = SAVED
        if stage in (PENDING, UNKNOWN, LOADED) and (m.revision <= 0 or m.written_at is None):
            stage = SAVED
        if m.changes and stage in (PENDING, UNKNOWN, LOADED):
            stage = SAVED      # unwritten changes: the written file is not the app's state
        if m.receipt is not None and (m.receipt.revision != m.revision
                                      or m.written_at is None
                                      or m.receipt.loaded_at < m.written_at):
            m.receipt = None   # not for this revision, or loaded before it was written
        if stage == LOADED and m.receipt is None:
            stage = UNKNOWN
            m.unknown_reason = m.unknown_reason or REASON_TIMEOUT
        if stage == UNKNOWN and m.unknown_reason is None:
            m.unknown_reason = REASON_TIMEOUT
        if stage != LOADED:
            m.receipt = None
        m.stage = stage
        return m


def preview_view() -> SyncView:
    """Preview: Data.lua is never written to the game. Informational, not an
    error: no red, no Retry, no next action that cannot be done."""
    return SyncView(PREVIEW, "off", PREVIEW_SHORT,
                    "Preview: the app never writes Data.lua to the game here, so there is"
                    " nothing to sync and nothing failed.", "",
                    "Preview: game sync is disabled (nothing is written to the game).", False)


def simulated_view(v: SyncView, scenario: str) -> SyncView:
    """A stage of a simulated scenario: every text says it is simulated."""
    note = f"{SIMULATED} scenario \u201c{scenario}\u201d: not real, nothing is read or written."
    return SyncView(v.stage, v.tone, f"{SIMULATED} \u00b7 {v.short}",
                    f"{SIMULATED}: {v.text}", v.next_action, f"{note}\n{v.tooltip}",
                    v.posts_postponed)


class SyncChip(Themed, QLabel):
    """The chip of the sync stage. It has no way to be set green directly: it only
    renders ``SyncModel.view()``, which is green only when the model is confirmed.
    In preview it shows ``preview_view()``; a simulated model is shown as such."""

    def __init__(self, model: SyncModel | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("SyncChip")
        self.model = model or SyncModel()
        self.preview = False
        self.simulated = ""      # the scenario's name while one is simulated
        self.refresh()

    def set_model(self, model: SyncModel) -> None:
        self.model = model
        self.refresh()

    def set_mode(self, preview: bool, simulated: str = "") -> None:
        """Preview (Data.lua never written) and the simulated scenario, if any."""
        self.preview, self.simulated = bool(preview), str(simulated or "")

    def view(self) -> SyncView:
        if self.preview and not self.simulated:
            return preview_view()
        v = self.model.view()
        if v.tone == "ok" and not self.model.confirmed:   # defence in depth
            log.error("sync chip: green view without a receipt; shown as not confirmed")
            v = self.model.unconfirmed_view()
        if self.simulated:
            v = simulated_view(v, self.simulated)
        return v

    def refresh(self) -> None:
        v = self.view()
        self.setProperty("stage", v.stage)
        self.setProperty("tone", v.tone)
        glyph = tone(v.tone)[3]
        self.setText(f"{glyph}  {v.short}")
        self.setToolTip(v.tooltip)
        self.setAccessibleName(f"Sync: {v.short}")
        self.restyle()

    def style_sheet(self) -> str:
        fg, bg, border, _g = tone(str(self.property("tone") or "unknown"))
        style = "dashed" if self.property("stage") == UNKNOWN else "solid"
        return qss("#SyncChip {{ color: {fg}; background: {bg}; border: 1px {style} {border};"
                   " border-radius: {r_pill}px; padding: 1px 8px; font-size: {fs_small}pt; }}",
                   fg=fg, bg=bg, border=border, style=style)
