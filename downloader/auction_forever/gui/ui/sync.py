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
  revision was loaded either;
* the state (revision, stage, times, receipt) is serialisable, so it
  survives closing and opening the app;
* there is no "Checked in game" option (D-06).
"""

from __future__ import annotations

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

# Why pending became unknown: none of them is evidence of the load.
REASON_TIMEOUT = "timeout"
REASON_USER_RELOAD = "user_reload"
REASON_ACK_LOAD = "ack_load"
UNKNOWN_REASONS = (REASON_TIMEOUT, REASON_USER_RELOAD, REASON_ACK_LOAD)

PENDING_TIMEOUT_S = 30 * 60   # plan §3.4: configurable (Settings › Advanced when used)
STATE_VERSION = 1

UNCONFIRMED_TOOLTIP = ("The addon has not confirmed which file it loaded. Check in AF-Sell"
                       " that the queue shows what you expect.")


@dataclass(frozen=True)
class LoadReceipt:
    """The addon's receipt: it loaded the Data.lua of ``revision`` at ``loaded_at``."""
    revision: int
    loaded_at: float

    def to_dict(self) -> dict:
        return {"revision": self.revision, "loaded_at": self.loaded_at}

    @classmethod
    def from_dict(cls, d: dict) -> "LoadReceipt":
        return cls(int(d["revision"]), float(d["loaded_at"]))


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
    return "--:--" if ts is None else time.strftime("%H:%M", time.localtime(ts))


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
        self.saved_at: float | None = None
        self.written_at: float | None = None
        self.error = ""
        self.unknown_reason: str | None = None
        self.receipt: LoadReceipt | None = None

    # -- events ------------------------------------------------------------------
    def mark_saved(self, changes: int = 1) -> None:
        """Changes saved in the app; Data.lua is written next."""
        self.changes += max(0, int(changes))
        self.saved_at = self.clock()
        if self.stage != WRITING:
            self.stage = SAVED

    def start_write(self) -> None:
        self.stage = WRITING
        self.error = ""

    def write_failed(self, message: str) -> None:
        self.stage = ERROR
        self.error = str(message)

    def written(self, revision: int) -> None:
        """Data.lua of ``revision`` is written. A new export resets the confirmation."""
        revision = int(revision)
        if revision <= self.revision:
            raise ValueError(f"export revision {revision} is not newer than {self.revision}")
        self.revision = revision
        self.written_at = self.clock()
        self.changes = 0
        self.error = ""
        self.receipt = None
        self.unknown_reason = None
        self.stage = PENDING

    def user_typed_reload(self) -> None:
        """The "I typed /reload" button: not evidence of the load."""
        self._to_unknown(REASON_USER_RELOAD)

    def ack_load_seen(self, at: float) -> None:
        """An in-game import has an addon load record at ``at``. If it is after the
        write, pending -> unknown; it does not say which revision was loaded."""
        if self.written_at is not None and at >= self.written_at:
            self._to_unknown(REASON_ACK_LOAD)

    def tick(self) -> None:
        """Pending for longer than the time limit -> unknown (not evidence)."""
        if (self.stage == PENDING and self.written_at is not None
                and self.clock() - self.written_at >= self.pending_timeout_s):
            self._to_unknown(REASON_TIMEOUT)

    def receive_receipt(self, receipt: LoadReceipt) -> bool:
        """The addon's receipt. Confirms only the exported revision; True if it did."""
        if not isinstance(receipt, LoadReceipt):
            return False
        if (self.revision <= 0 or receipt.revision != self.revision
                or self.stage not in (PENDING, UNKNOWN)):
            return False   # older (or unknown) revision, or the file changed since
        if self.written_at is not None and receipt.loaded_at < self.written_at:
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
                and self.receipt.revision == self.revision)

    def view(self) -> SyncView:
        self.tick()
        n = self.changes
        chs = f"{n} change{'s' if n != 1 else ''}"
        written = _clock(self.written_at)
        if self.stage == SAVED:
            return SyncView(SAVED, "pending", "Saved in the app \u00b7 not written yet",
                            f"Saved in the app {_clock(self.saved_at)} ({chs}). Data.lua is not"
                            " written yet.", "Wait: Data.lua is written next",
                            "Saved in the app; Data.lua is written next.", True)
        if self.stage == WRITING:
            return SyncView(WRITING, "pending", "Writing Data.lua\u2026",
                            f"Saved in the app ({chs}). Writing Data.lua\u2026",
                            "Wait: writing Data.lua\u2026", "Writing Data.lua\u2026", True)
        if self.stage == PENDING:
            return SyncView(PENDING, "info", f"Written {written} \u00b7 type /reload",
                            f"Saved and written to Data.lua {written}. Type /reload in the game"
                            " to load it. Loaded in game: not confirmed yet (no receipt from"
                            " the addon).", "Type /reload in the game",
                            "Written; the game still has the previous file until /reload.", True)
        if self.stage == ERROR:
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
                "receipt": self.receipt.to_dict() if self.receipt else None}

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
            m.revision = max(0, int(d.get("revision") or 0))
            m.changes = max(0, int(d.get("changes") or 0))
            m.saved_at = None if d.get("saved_at") is None else float(d["saved_at"])
            m.written_at = None if d.get("written_at") is None else float(d["written_at"])
            m.error = str(d.get("error") or "")
            reason = d.get("unknown_reason")
            m.unknown_reason = reason if reason in UNKNOWN_REASONS else None
            r = d.get("receipt")
            m.receipt = LoadReceipt.from_dict(r) if isinstance(r, dict) else None
            stage = d.get("stage")
        except (TypeError, ValueError, KeyError):
            return cls(pending_timeout_s, clock)
        if stage not in STAGES:
            stage = SAVED
        if stage == WRITING:
            stage = SAVED
        if stage in (PENDING, UNKNOWN, LOADED) and (m.revision <= 0 or m.written_at is None):
            stage = SAVED
        if m.receipt is not None and m.receipt.revision != m.revision:
            m.receipt = None
        if stage == LOADED and m.receipt is None:
            stage = UNKNOWN
            m.unknown_reason = m.unknown_reason or REASON_TIMEOUT
        if stage == UNKNOWN and m.unknown_reason is None:
            m.unknown_reason = REASON_TIMEOUT
        if stage != LOADED:
            m.receipt = None
        m.stage = stage
        return m


class SyncChip(Themed, QLabel):
    """The chip of the sync stage. It has no way to be set green directly: it only
    renders ``SyncModel.view()``, which is green only when the model is confirmed."""

    def __init__(self, model: SyncModel | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("SyncChip")
        self.model = model or SyncModel()
        self.refresh()

    def set_model(self, model: SyncModel) -> None:
        self.model = model
        self.refresh()

    def view(self) -> SyncView:
        v = self.model.view()
        if v.tone == "ok" and not self.model.confirmed:   # defence in depth
            raise AssertionError("green sync chip without a receipt")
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
