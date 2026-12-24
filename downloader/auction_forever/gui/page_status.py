"""Data › Status of the new layout (UX plan 25 §3.4, §4 N-12; prototype v2.3.1).

Three flows, each a card: Blizzard → app (the market data), Game → app (the
in-game scans and the addon's load records) and App → game (the six sync
stages of Data.lua, gui/ui/sync.py). Above them, the sync stage with the next
safe action: the same chip and texts as the top bar (one ``SyncModel``).

``SyncTracker`` keeps that model in step with what the app records
(syncstatus.SyncObserver) and in prefs.json, so the stage survives a restart.
Read only, besides that preference: nothing here writes the database, a list,
a price or a setting. "Retry now" asks the list synchronisation to write
Data.lua again (the same request as any saved change of a list); "I typed
/reload" only moves "/reload pending" to "loaded: unknown" (not evidence);
"Open Sell queue" is always there: the queue is never hidden for lack of a
receipt (D-06).

Preview (PO decision of 23-12): Data.lua is never written, so the stage is
the neutral "Preview · Game sync disabled" (no red, no Retry, nothing read
or kept). For developers and demos, in preview only and with Show developer
tools on (or AF_DEMO_SYNC_SCENARIOS=1), "Simulate" shows the stages with a
fake model fed by fake events: labelled "Simulated", nothing read or written.
"""

from __future__ import annotations

import logging
import os
import time
from typing import Callable

import shiboken6
from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QMenu, QPushButton,
                               QToolButton, QVBoxLayout, QWidget)

from .. import preview, syncstatus
from . import host
from .page import Page
from .ui.style import Themed, qss, tone
from .ui.sync import (ERROR, LOADED, PENDING, SIMULATED, UNKNOWN, LoadReceipt, SyncChip,
                      SyncModel)

log = logging.getLogger(__name__)

PREF = "sync_state"
IDENTITY = "identity"     # of the revision kept: generation, write time, data folder
RELOAD_TIP = ("Stops waiting for /reload: the stage becomes \"load not confirmed\". It is not"
              " evidence that the game loaded this Data.lua (only a receipt of the addon is).")
RETRY_TIP = "Write Data.lua again now (the same write as after any change of a list)."
QUEUE_TIP = ("The sell queue is always shown. Without a receipt, check in AF-Sell that the"
             " queue shows what you expect, then post.")

# -- simulated scenarios (preview only, developers and demos) ---------------------------
DEMO_ENV = "AF_DEMO_SYNC_SCENARIOS"
SIM_TIP = ("Developers and demos, preview only: show a simulated sync stage. A fake model fed"
           " with fake events; nothing is read from or written to the game, the database or"
           " the settings.")
SIM_RETRY_TIP = "Simulated scenario: nothing is written."


def _sim_saved(m: SyncModel, now: float) -> None:
    m.mark_saved(3)


def _sim_writing(m: SyncModel, now: float) -> None:
    m.mark_saved(3)
    m.start_write()


def _sim_error(m: SyncModel, now: float) -> None:
    m.mark_saved(2)
    m.start_write()
    m.write_failed("Simulated: the game holds the file.")


def _sim_pending(m: SyncModel, now: float) -> None:
    m.mark_saved(1)
    m.written(m.start_write(), now - 120)


def _sim_unknown(m: SyncModel, now: float) -> None:
    _sim_pending(m, now)
    m.ack_load_seen(now - 30)           # an addon load record: not a receipt (D-06)


def _sim_loaded(m: SyncModel, now: float) -> None:
    _sim_unknown(m, now)
    m.receive_receipt(LoadReceipt(m.revision, now - 30))


# name -> the fake events that bring a new model to it
SIM_SCENARIOS: dict[str, Callable[[SyncModel, float], None]] = {
    "Saved, not written": _sim_saved,
    "Writing": _sim_writing,
    "Error (write failed)": _sim_error,
    "Pending /reload": _sim_pending,
    "Loaded: unknown (no receipt)": _sim_unknown,
    "Loaded (valid receipt)": _sim_loaded,
}


def simulation_available(prefs) -> bool:
    """Simulated scenarios: only in preview, and only with Show developer tools on
    or the demo variable set."""
    if not preview.active():
        return False
    return bool(prefs[host.DEV_TOOLS_PREF]) or os.environ.get(DEMO_ENV) == "1"


class SyncTracker(QObject):
    """The window's sync model, observed from the app's records and kept in prefs.

    The window polls with ``poll_async``: the database is read in a thread of
    its own (one short read-only connection, syncstatus.BUSY_TIMEOUT_S), the
    model is moved here, on the window's thread; a poll asked while one is
    running is not started twice (a full one asked meanwhile runs after it). A
    database that cannot be read leaves the stage as it was.

    The revision's identity is (generation, its record's write time, data
    folder), kept with the state. A state kept for another data folder is not
    used, and a stored "Loaded" is shown as "load not confirmed" until a read
    of the app's record shows the same file (D-06: never a stale green)."""

    changed = Signal()

    def __init__(self, shared, clock=time.time, parent: QObject | None = None):
        super().__init__(parent)
        self.shared = shared
        self.clock = clock
        # Preview: Data.lua is never written, nothing is read or kept (the stage shown
        # is "Preview · Game sync disabled"); a simulated scenario replaces the model.
        self.preview = preview.active()
        self.simulation = ""
        self._sim_model: SyncModel | None = None
        timeout = syncstatus.pending_timeout_s(shared.prefs[syncstatus.RELOAD_PREF])
        stored = shared.prefs[PREF]
        stored = stored if isinstance(stored, dict) else {}
        self.data_id = syncstatus.data_id(getattr(shared.data, "db_path", None))
        identity = stored.get(IDENTITY)
        identity = identity if isinstance(identity, dict) else {}
        if identity and identity.get("data_id") != self.data_id:
            log.info("sync: the state kept is of another data folder; starting over")
            stored, identity = {}, {}
        model = SyncModel.from_dict(stored, timeout, clock)
        record_at = identity.get("written_at")
        if (identity.get("generation") != model.revision
                or not isinstance(record_at, (int, float)) or isinstance(record_at, bool)):
            record_at = None
        # "Loaded" comes back only once a read shows the same file (_apply)
        self._held: dict | None = None
        if model.stage == LOADED:
            self._held = dict(stored)
            model = SyncModel.from_dict({**stored, "stage": UNKNOWN, "receipt": None},
                                        timeout, clock)
        self.observer = syncstatus.SyncObserver(model, timeout, record_at=record_at)
        self.ack_load_at: float | None = None
        self._saved = self._state()
        self._busy = False
        self._again: bool | None = None     # a poll asked while one ran (True: full)
        self.reads_failed = 0

    @property
    def model(self) -> SyncModel:
        if self._sim_model is not None:
            return self._sim_model
        return self.observer.model

    def apply_mode(self, chip: SyncChip) -> None:
        """Show preview and the simulated scenario on a chip (refreshed by the caller)."""
        chip.set_mode(self.preview, self.simulation)

    # -- simulated scenarios ----------------------------------------------------------
    def simulate(self, name: str) -> bool:
        """Show the scenario ``name`` (SIM_SCENARIOS) with a fake model: only in
        preview with the developer tools or the demo variable. Nothing is read or
        written. False when not available."""
        if not self.preview or not simulation_available(self.shared.prefs):
            log.warning("sync: simulated scenarios are only available in preview")
            return False
        events = SIM_SCENARIOS[name]
        now = self.clock()
        model = SyncModel(self.observer.timeout_s, lambda: now)
        events(model, now)
        self._sim_model, self.simulation = model, name
        self.changed.emit()
        return True

    def stop_simulation(self, emit: bool = True) -> None:
        if self._sim_model is None:
            return
        self._sim_model, self.simulation = None, ""
        if emit:
            self.changed.emit()

    @property
    def busy(self) -> bool:
        """A poll is reading the database in its thread."""
        return self._busy

    def _state(self) -> dict:
        m = self.observer.model      # the real one (never a simulated model)
        return {**m.to_dict(), IDENTITY: {"generation": m.revision,
                                          "written_at": self.observer.record_at,
                                          "data_id": self.data_id}}

    def _save(self) -> bool:
        """Keep the model in prefs.json when it changed since it was last kept
        (also a change made by showing it: the time limit). True if it changed.
        Never in preview (a simulated scenario included)."""
        if self.preview or self._sim_model is not None:
            return False
        state = self._state()
        if state == self._saved:
            return False
        self._saved = state
        self.shared.prefs[PREF] = state
        return True

    def _request(self, full: bool) -> tuple:
        """What a read needs, taken on the window's thread."""
        self.observer.timeout_s = syncstatus.pending_timeout_s(
            self.shared.prefs[syncstatus.RELOAD_PREF])
        snap = syncstatus.snapshot(getattr(self.shared, "sync", None))
        data = self.shared.data
        return snap, getattr(data, "db_path", None), getattr(data, "region", ""), full

    def poll(self, full: bool = False) -> bool:
        """Read now, on this thread (the window's first read; tests), and move
        the model. Never raises; a database that cannot be read in
        syncstatus.BUSY_TIMEOUT_S leaves the stage as it was. Nothing is read in
        preview (Data.lua is never written there)."""
        if self.preview:
            return False
        try:
            reading = syncstatus.read(*self._request(full))
        except Exception:   # the status must never break the window
            log.exception("The sync stage could not be read")
            return False
        return self._apply(reading)

    def poll_async(self, full: bool = False) -> bool:
        """Read in a thread, move the model here when the read ends. False when a
        poll is already running (this one then runs after it, once)."""
        if self.preview:
            return False
        if self._busy:
            self._again = bool(self._again) or full
            return False
        background = getattr(self.shared, "background", None)
        if background is None:
            self.poll(full)
            return True
        request = self._request(full)
        self._busy = True
        background(lambda: syncstatus.read(*request), self._read_done, "Sync stage",
                   self._read_failed)
        return True

    def _read_done(self, reading) -> None:
        if not shiboken6.isValid(self):
            return     # the window is gone
        self._busy = False
        self._apply(reading)
        self._next()

    def _read_failed(self, _message: str) -> None:
        if not shiboken6.isValid(self):
            return
        self._busy = False
        self.reads_failed += 1
        self._next()

    def _next(self) -> None:
        again, self._again = self._again, None
        if again is not None:
            self.poll_async(full=again)

    def _apply(self, reading: syncstatus.Reading) -> bool:
        try:
            if not reading.ok:
                self.reads_failed += 1
                self.model.tick()       # the time limit still counts
            else:
                self._restore_held(reading.side)
                if reading.full:
                    self.ack_load_at = reading.ack_load_at
                self.observer.observe(reading.side, self.ack_load_at,
                                      list(reading.receipts))
        except Exception:   # the status must never break the window
            log.exception("The sync stage could not be read")
            return False
        changed = self._save()
        if changed:
            self.changed.emit()
        return changed

    def _restore_held(self, side: syncstatus.AppSide) -> None:
        """The first good read after the start: a stored "Loaded" comes back only
        when the app's record shows that same file (generation and write time)
        with nothing unwritten; otherwise it stays "load not confirmed"."""
        held, self._held = self._held, None
        if held is None:
            return
        m, record_at = self.model, self.observer.record_at
        same = (side.written_gen == m.revision > 0 and record_at is not None
                and side.written_at is not None and abs(side.written_at - record_at) <= 0.001
                and not side.unwritten and not side.exporting and not side.problem)
        if not same:
            log.info("sync: the stored load receipt is not for the file recorded now")
            return
        restored = SyncModel.from_dict(held, m.pending_timeout_s, m.clock)
        if restored.stage == LOADED and restored.revision == m.revision:
            self.observer.model = restored

    def user_typed_reload(self) -> None:
        """"I typed /reload": pending -> loaded: unknown (not load evidence)."""
        model = self.model
        before = model.to_dict()
        model.user_typed_reload()
        if self._save() or (self._sim_model is not None and model.to_dict() != before):
            self.changed.emit()


class TopSyncChip(SyncChip):
    """The sync chip of the top bar: a click, or Enter / Space with the focus
    on it (Tab reaches it), opens Data › Status."""

    clicked = Signal()

    def __init__(self, model: SyncModel | None = None, parent: QWidget | None = None):
        super().__init__(model, parent)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleDescription("Opens Data › Status (Enter or Space)")

    def refresh(self) -> None:
        super().refresh()
        self.setToolTip(self.view().tooltip + "\nClick (or Enter) for Data › Status.")

    def style_sheet(self) -> str:
        fg = tone(str(self.property("tone") or "unknown"))[0]
        return super().style_sheet() + qss(
            "#SyncChip:focus {{ border: 2px solid {fg}; }}", fg=fg)

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt name
        if event.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt name
        if event.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space) and not event.modifiers():
            self.clicked.emit()
            event.accept()
            return
        super().keyPressEvent(event)


class _Card(Themed, QFrame):
    """One flow: a title and label/value rows."""

    def __init__(self, title: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("StatusCard")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(6)
        self.title = QLabel(title, objectName="StatusCardTitle")
        lay.addWidget(self.title)
        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(14)
        self.grid.setVerticalSpacing(4)
        self.grid.setColumnStretch(1, 1)
        lay.addLayout(self.grid)
        lay.addStretch(1)
        self.values: dict[str, QLabel] = {}
        self.restyle()

    def set_rows(self, rows) -> None:
        while self.grid.count():
            item = self.grid.takeAt(0)
            w = item.widget()
            if w is not None:   # gone now, not at the next turn of the event loop
                w.hide()
                w.setParent(None)
                w.deleteLater()
        self.values = {}
        for i, row in enumerate(rows):
            label = QLabel(row.label, objectName="StatusLabel")
            label.setAlignment(Qt.AlignLeft | Qt.AlignTop)
            value = QLabel(row.value, objectName="StatusValue")
            value.setWordWrap(True)
            value.setTextInteractionFlags(Qt.TextSelectableByMouse)
            if row.tone:
                fg = tone(row.tone)[0] if row.tone in ("ok", "info", "warning", "error",
                                                       "unconfirmed") else None
                if fg:
                    value.setStyleSheet(f"color: {fg};")
                value.setProperty("tone", row.tone)
            self.grid.addWidget(label, i, 0)
            self.grid.addWidget(value, i, 1)
            self.values[row.label] = value

    def style_sheet(self) -> str:
        return qss("#StatusCard {{ background: {bg_surface}; border: 1px solid {border};"
                   " border-radius: {r_md}px; }}"
                   " #StatusCardTitle {{ font-weight: 700; color: {text}; }}"
                   " #StatusLabel {{ color: {text_muted}; }}")


class StatusPage(Page):
    key = "status"
    title = "Status"
    subtitle = ("Is the app's picture of the market and of the game current? Blizzard → app is"
                " the market data downloaded, Game → app what the addons saved and the app"
                " imported, App → game the Data.lua the app writes for Price Broker Forever and"
                " whether the game loaded it. The load is confirmed only by a receipt of the"
                " addon for the Data.lua written; the addon does not send one yet, so the best"
                " stage today is \"load not confirmed\": check in AF-Sell, then post.")

    def __init__(self, shared, parent=None):
        super().__init__(shared, parent)
        window = getattr(shared, "window", None)
        tracker = getattr(window, "sync_tracker", None)
        self.tracker: SyncTracker = tracker if tracker is not None else SyncTracker(shared)
        refresh = QPushButton("Refresh")
        refresh.setToolTip("Read the status again")
        refresh.clicked.connect(self.refresh)
        # Developers and demos, preview only: the simulated scenarios.
        self.sim_button = QToolButton(text="Simulate \u25be")
        self.sim_button.setObjectName("StatusSimulate")
        self.sim_button.setToolTip(SIM_TIP)
        self.sim_button.setPopupMode(QToolButton.InstantPopup)
        self.sim_menu = QMenu(self.sim_button)
        for name in SIM_SCENARIOS:
            self.sim_menu.addAction(f"{SIMULATED}: {name}",
                                    lambda n=name: self.tracker.simulate(n))
        self.sim_menu.addSeparator()
        self.sim_stop = self.sim_menu.addAction("Stop simulation",
                                                self.tracker.stop_simulation)
        self.sim_button.setMenu(self.sim_menu)
        self.head_right.addWidget(self.sim_button)
        self.head_right.addWidget(refresh)
        # The sync stage: chip, what it means, the next safe action, its buttons.
        self.sync_box = QFrame(objectName="StatusSync")
        box = QHBoxLayout(self.sync_box)
        box.setContentsMargins(12, 8, 12, 8)
        box.setSpacing(10)
        self.chip = SyncChip(self.tracker.model)
        box.addWidget(self.chip, 0, Qt.AlignTop)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        self.sync_text = QLabel("", objectName="StatusSyncText")
        self.sync_text.setWordWrap(True)
        self.next_action = QLabel("", objectName="StatusNextAction")
        self.next_action.setWordWrap(True)
        self.sim_note = QLabel("", objectName="StatusSimulated")
        self.sim_note.setWordWrap(True)
        texts.addWidget(self.sim_note)
        texts.addWidget(self.sync_text)
        texts.addWidget(self.next_action)
        box.addLayout(texts, 1)
        self.reload_button = QPushButton("I typed /reload")
        self.reload_button.setToolTip(RELOAD_TIP)
        self.reload_button.clicked.connect(self.tracker.user_typed_reload)
        self.retry_button = QPushButton("Retry now")
        self.retry_button.setToolTip(RETRY_TIP)
        self.retry_button.clicked.connect(self.retry)
        self.queue_button = QPushButton("Open Sell queue")
        self.queue_button.setToolTip(QUEUE_TIP)
        self.queue_button.clicked.connect(self.open_queue)
        for b in (self.reload_button, self.retry_button, self.queue_button):
            box.addWidget(b, 0, Qt.AlignTop)
        self.add(self.sync_box)
        # The three flows.
        self.cards = {k: _Card(t) for k, t in syncstatus.FLOW_TITLES.items()}
        self.grid_holder = QWidget()
        self.grid = QGridLayout(self.grid_holder)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(10)
        self._columns = 0
        self._place_cards(3)
        self.add(self.grid_holder)
        self.addon_link = QLabel("<a href='go'>Addon sync</a>: the import and publication"
                                 " history, the Scanner and the Decision Journal in detail.")
        self.addon_link.setObjectName("Muted")
        self.addon_link.linkActivated.connect(lambda _l: self._go("data/addonsync"))
        self.add(self.addon_link)
        self.layout_.addStretch(1)
        self.tracker.changed.connect(self.show_sync)
        self._blizzard_game: tuple | None = None
        self.show_sync()

    # -- layout -----------------------------------------------------------------------
    def _place_cards(self, columns: int) -> None:
        if columns == self._columns:
            return
        self._columns = columns
        for card in self.cards.values():
            self.grid.removeWidget(card)
        for i, card in enumerate(self.cards.values()):
            self.grid.addWidget(card, i // columns, i % columns)
        for c in range(3):
            self.grid.setColumnStretch(c, 1 if c < columns else 0)

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt name
        super().resizeEvent(event)
        self._place_cards(3 if self.width() >= 900 else 1)

    # -- actions ----------------------------------------------------------------------
    def _go(self, route: str) -> None:
        window = getattr(self.shared, "window", None)
        if window is not None:
            window.go(route)

    def open_queue(self) -> None:
        self._go("sell/queue")

    def retry(self) -> None:
        if self.tracker.preview or self.tracker.simulation:
            return     # nothing is written in preview, nor for a simulated scenario
        sync = getattr(self.shared, "sync", None)
        if sync is not None:
            sync.request()
        self.tracker.poll()

    # -- showing ----------------------------------------------------------------------
    def show_sync(self) -> None:
        """The App → game part, from the tracker's model (no database read)."""
        tracker = self.tracker
        available = tracker.preview and simulation_available(self.shared.prefs)
        if tracker.simulation and not available:
            tracker.stop_simulation(emit=False)    # the developer tools were turned off
        self.sim_button.setVisible(available)
        self.sim_stop.setEnabled(bool(tracker.simulation))
        model = tracker.model
        tracker.apply_mode(self.chip)
        if self.chip.model is not model:
            self.chip.set_model(model)
        else:
            self.chip.refresh()
        view = self.chip.view()
        self.sim_note.setVisible(bool(tracker.simulation))
        self.sim_note.setText(f"<b>{SIMULATED} scenario: {tracker.simulation}</b>. Not real:"
                              " nothing is read from or written to the game, the database or"
                              " the settings." if tracker.simulation else "")
        self.sync_text.setText(view.text)
        self.sync_text.setToolTip(view.tooltip)
        self.next_action.setText(f"Next safe action: <b>{view.next_action}</b>"
                                 if view.next_action else "")
        self.reload_button.setVisible(view.stage == PENDING)
        self.retry_button.setVisible(view.stage == ERROR)
        # a simulated error shows the button, but it cannot write anything
        self.retry_button.setEnabled(not tracker.simulation)
        self.retry_button.setToolTip(SIM_RETRY_TIP if tracker.simulation else RETRY_TIP)
        self.cards["app"].set_rows(syncstatus.app_flow(model, view).rows)

    def refresh(self) -> None:
        self.tracker.poll(full=True)
        self.show_sync()
        get = self.shared.actions.get("interval")
        interval = get() if get else None
        self.load_async((self.data.region, interval), self._load, self._show_flows,
                        channel="status")

    def _load(self, params):
        region, interval = params
        data = self.data
        data_time = data.latest_totals()[0]
        usage = data.api_usage()
        ingame = data.ingame_status()
        ack = syncstatus.newest_ack_load(data._connect(), region)
        return data_time, usage.last_run_at, usage.last_hour, ingame, ack, interval

    def _show_flows(self, result) -> None:
        data_time, last_run, last_hour, ingame, ack, interval = result
        now = time.time()
        self._blizzard_game = result
        self.cards["blizzard"].set_rows(syncstatus.blizzard_flow(
            data_time, self.shared.ctx.name, interval, last_run, last_hour, now).rows)
        self.cards["game"].set_rows(syncstatus.game_flow(ingame, ack, now).rows)
