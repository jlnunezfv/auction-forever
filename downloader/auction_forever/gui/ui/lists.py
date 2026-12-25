"""ActionList (prioritised actions with a "Postponed" block) and RiskList
(risks in the actionable order of plan 25 §3.5)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton,
                               QVBoxLayout, QWidget)

from .style import Themed, qss, tone


@dataclass(frozen=True)
class Action:
    """One recommendation: verb ("Post 200 Mageweave Cloth"), why, figure, button."""
    key: str
    verb: str
    reason: str = ""
    figure: str = ""
    button: str = ""
    priority: int = 100           # lower = earlier
    postponed: bool = False
    postponed_why: str = ""


def _clear(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        w = item.widget()
        if w is not None:
            w.setParent(None)
            w.deleteLater()
        elif item.layout() is not None:
            _clear(item.layout())


class ActionList(Themed, QFrame):
    """Actions sorted by priority and numbered in reading order; postponed actions
    go to a "Postponed" block below (still reachable, never hidden)."""

    activated = Signal(str)   # the key of the action whose button was pressed

    def __init__(self, parent: QWidget | None = None,
                 on_activate: Callable[[str], None] | None = None):
        super().__init__(parent)
        self.setObjectName("ActionList")
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(4)
        self.order: list[str] = []
        self.postponed: list[str] = []
        self.buttons: dict[str, QPushButton] = {}
        if on_activate is not None:
            self.activated.connect(on_activate)
        self.set_actions([])
        self.restyle()

    def set_actions(self, actions) -> None:
        actions = list(actions)
        keys = [a.key for a in actions]
        if len(set(keys)) != len(keys):
            raise ValueError("action keys must be unique")
        _clear(self.lay)
        self.buttons = {}
        now = sorted((a for a in actions if not a.postponed), key=lambda a: a.priority)
        later = sorted((a for a in actions if a.postponed), key=lambda a: a.priority)
        self.order = [a.key for a in now]
        self.postponed = [a.key for a in later]
        if not actions:
            self.lay.addWidget(QLabel("Nothing to do now.", objectName="ActionEmpty"))
        for i, a in enumerate(now, 1):
            self.lay.addWidget(self._row(a, str(i)))
        if later:
            self.lay.addWidget(QLabel("Postponed", objectName="ActionPostponedHead"))
            for a in later:
                self.lay.addWidget(self._row(a, "\u2013"))

    def _row(self, a: Action, number: str) -> QWidget:
        row = QWidget(objectName="ActionRow")
        g = QGridLayout(row)
        g.setContentsMargins(4, 2, 4, 2)
        g.setHorizontalSpacing(8)
        g.setVerticalSpacing(0)
        g.addWidget(QLabel(number, objectName="ActionNum"), 0, 0)
        verb = QLabel(a.verb, objectName="ActionVerb")
        verb.setWordWrap(True)
        g.addWidget(verb, 0, 1)
        why = a.postponed_why if a.postponed and a.postponed_why else a.reason
        if why:
            reason = QLabel(why, objectName="ActionReason")
            reason.setWordWrap(True)
            g.addWidget(reason, 1, 1)
        if a.figure:
            g.addWidget(QLabel(a.figure, objectName="ActionFigure"), 0, 2)
        if a.button:
            b = QPushButton(a.button, objectName="ActionButton")
            b.clicked.connect(lambda _=False, k=a.key: self.activated.emit(k))
            g.addWidget(b, 0, 3)
            self.buttons[a.key] = b
        g.setColumnStretch(1, 1)
        row.setAccessibleName(f"{number}. {a.verb}")
        return row

    def style_sheet(self) -> str:
        return qss("#ActionNum {{ color: {text_muted}; font-weight: 600; }}"
                   " #ActionVerb {{ color: {text}; font-weight: 600; }}"
                   " #ActionReason, #ActionEmpty {{ color: {text_muted}; font-size: {fs_small}pt; }}"
                   " #ActionFigure {{ color: {text}; }}"
                   " #ActionPostponedHead {{ color: {text_muted}; font-weight: 600;"
                   " padding-top: {sp3}px; }}")


# -- risks ------------------------------------------------------------------------------
# Plan 25 §3.5: the order in which risks are listed (first = most actionable).
RISK_ORDER = ("sync_error", "stale_data", "manual_price_14d", "stuck_sales",
              "manual_price_72h", "accepted_flip_unexported")
RISK_TONE = {"sync_error": "error"}


@dataclass(frozen=True)
class Risk:
    kind: str           # one of RISK_ORDER
    text: str
    key: str = ""
    action: str = ""    # button text (opens the place to fix it)


class RiskList(Themed, QFrame):
    activated = Signal(str)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("RiskList")
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(2)
        self.order: list[Risk] = []
        self.buttons: dict[str, QPushButton] = {}
        self.set_risks([])
        self.restyle()

    @staticmethod
    def sort(risks) -> list[Risk]:
        risks = list(risks)
        for r in risks:
            if r.kind not in RISK_ORDER:
                raise ValueError(f"unknown risk kind {r.kind!r}")
        # stable: risks of the same kind keep the order given
        return sorted(risks, key=lambda r: RISK_ORDER.index(r.kind))

    def set_risks(self, risks) -> None:
        self.order = self.sort(risks)
        _clear(self.lay)
        self.buttons = {}
        if not self.order:
            self.lay.addWidget(QLabel("\u2713  No risks found.", objectName="RiskEmpty"))
        for r in self.order:
            kind = RISK_TONE.get(r.kind, "warning")
            row = QWidget(objectName="RiskRow")
            h = QHBoxLayout(row)
            h.setContentsMargins(4, 1, 4, 1)
            icon = QLabel(tone(kind)[3], objectName="RiskIconError" if kind == "error"
                          else "RiskIcon")
            text = QLabel(r.text, objectName="RiskText")
            text.setWordWrap(True)
            h.addWidget(icon)
            h.addWidget(text, 1)
            if r.action:
                b = QPushButton(r.action, objectName="RiskButton")
                key = r.key or r.kind
                b.clicked.connect(lambda _=False, k=key: self.activated.emit(k))
                h.addWidget(b)
                self.buttons[key] = b
            self.lay.addWidget(row)

    def style_sheet(self) -> str:
        return qss("#RiskIcon {{ color: {warning}; font-weight: 700; }}"
                   " #RiskIconError {{ color: {negative}; font-weight: 700; }}"
                   " #RiskText {{ color: {text}; }} #RiskEmpty {{ color: {text_muted}; }}")
