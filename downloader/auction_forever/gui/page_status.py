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
"""

from __future__ import annotations

import logging
import time

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton,
                               QVBoxLayout, QWidget)

from .. import syncstatus
from .page import Page
from .ui.style import Themed, qss, tone
from .ui.sync import ERROR, PENDING, SyncChip, SyncModel

log = logging.getLogger(__name__)

PREF = "sync_state"
RELOAD_TIP = ("Stops waiting for /reload: the stage becomes \"load not confirmed\". It is not"
              " evidence that the game loaded this Data.lua (only a receipt of the addon is).")
RETRY_TIP = "Write Data.lua again now (the same write as after any change of a list)."
QUEUE_TIP = ("The sell queue is always shown. Without a receipt, check in AF-Sell that the"
             " queue shows what you expect, then post.")


class SyncTracker(QObject):
    """The window's sync model, observed from the app's records and kept in prefs."""

    changed = Signal()

    def __init__(self, shared, clock=time.time, parent: QObject | None = None):
        super().__init__(parent)
        self.shared = shared
        self.clock = clock
        timeout = syncstatus.pending_timeout_s(shared.prefs[syncstatus.RELOAD_PREF])
        model = SyncModel.from_dict(shared.prefs[PREF], timeout, clock)
        self.observer = syncstatus.SyncObserver(model, timeout)
        self.ack_load_at: float | None = None
        self._saved = model.to_dict()

    @property
    def model(self) -> SyncModel:
        return self.observer.model

    def _save(self) -> bool:
        """Keep the model in prefs.json when it changed since it was last kept
        (also a change made by showing it: the time limit). True if it changed."""
        state = self.model.to_dict()
        if state == self._saved:
            return False
        self._saved = state
        self.shared.prefs[PREF] = state
        return True

    def poll(self, full: bool = False) -> bool:
        """Read the app's side (and, when full, the addon's load records and
        receipts kept by the in-game import) and move the model. Never raises."""
        try:
            self.observer.timeout_s = syncstatus.pending_timeout_s(
                self.shared.prefs[syncstatus.RELOAD_PREF])
            side = syncstatus.app_side(getattr(self.shared, "sync", None),
                                       self.shared.data.db_path)
            receipts: list = []
            if full:
                conn = self.shared.data._connect()
                region = self.shared.data.region
                self.ack_load_at = syncstatus.newest_ack_load(conn, region)
                receipts = syncstatus.read_receipts(conn, region)
            self.observer.observe(side, self.ack_load_at, receipts)
        except Exception:   # the status must never break the window
            log.exception("The sync stage could not be read")
            return False
        changed = self._save()
        if changed:
            self.changed.emit()
        return changed

    def user_typed_reload(self) -> None:
        """"I typed /reload": pending -> loaded: unknown (not load evidence)."""
        self.model.user_typed_reload()
        if self._save():
            self.changed.emit()


class TopSyncChip(SyncChip):
    """The sync chip of the top bar: a click opens Data › Status."""

    clicked = Signal()

    def __init__(self, model: SyncModel | None = None, parent: QWidget | None = None):
        super().__init__(model, parent)
        self.setCursor(Qt.PointingHandCursor)

    def refresh(self) -> None:
        super().refresh()
        self.setToolTip(self.view().tooltip + "\nClick for Data › Status.")

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt name
        if event.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)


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
        sync = getattr(self.shared, "sync", None)
        if sync is not None:
            sync.request()
        self.tracker.poll()

    # -- showing ----------------------------------------------------------------------
    def show_sync(self) -> None:
        """The App → game part, from the tracker's model (no database read)."""
        model = self.tracker.model
        if self.chip.model is not model:
            self.chip.set_model(model)
        else:
            self.chip.refresh()
        view = self.chip.view()
        self.sync_text.setText(view.text)
        self.sync_text.setToolTip(view.tooltip)
        self.next_action.setText(f"Next safe action: <b>{view.next_action}</b>"
                                 if view.next_action else "")
        self.reload_button.setVisible(view.stage == PENDING)
        self.retry_button.setVisible(view.stage == ERROR)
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
