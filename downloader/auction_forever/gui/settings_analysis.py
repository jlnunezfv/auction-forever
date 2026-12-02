"""The analysis tabs of Settings, built from the registry in tuning.py."""

from __future__ import annotations

from PySide6.QtWidgets import (QCheckBox, QDoubleSpinBox, QFormLayout, QHBoxLayout, QPushButton,
                               QScrollArea, QSpinBox, QVBoxLayout, QWidget)

from .. import tuning
from .widgets import MoneyEdit, label


def _editor(p: tuning.Param) -> QWidget:
    if p.kind == "bool":
        return QCheckBox("on")
    if p.kind == "money":
        return MoneyEdit()
    if p.kind == "pct":
        box = QDoubleSpinBox(minimum=p.lo * 100, maximum=p.hi * 100, decimals=1, suffix=" %")
        box.setSingleStep(1)
        return box
    suffix = {"hours": " h", "days": " days"}.get(p.kind, "")
    if isinstance(p.default, int) and not isinstance(p.default, bool):
        box = QSpinBox(minimum=int(p.lo), maximum=int(min(p.hi, 2_000_000_000)), suffix=suffix)
        return box
    box = QDoubleSpinBox(minimum=p.lo, maximum=min(p.hi, 1e9), decimals=2, suffix=suffix)
    box.setSingleStep(0.1 if p.hi <= 10 else 1)
    return box


def _set(p: tuning.Param, w: QWidget, v) -> None:
    if p.kind == "bool":
        w.setChecked(bool(v))
    elif p.kind == "money":
        w.set_value(int(v or 0))
    elif p.kind == "pct":
        w.setValue(float(v) * 100)
    else:
        w.setValue(v)


def _get(p: tuning.Param, w: QWidget):
    if p.kind == "bool":
        return w.isChecked()
    if p.kind == "money":
        return w.value()
    if p.kind == "pct":
        return round(w.value() / 100, 4)
    return w.value()


class AnalysisTab(QWidget):
    """Every parameter of one group of tuning.GROUPS, with its explanation."""

    def __init__(self, group: str, text: str, parent=None):
        super().__init__(parent)
        self.group = group
        self.params = [p for p in tuning.PARAMS if p.group == group]
        self.editors: dict[str, QWidget] = {}
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        head = QHBoxLayout()
        head.addWidget(label(text + " The Formulas & methodology page explains how each value"
                             " is used.", muted=True, wrap=True), 1)
        reset = QPushButton("Defaults of this tab")
        reset.setToolTip("Put back the default values of this tab (save to keep them)")
        reset.clicked.connect(self.defaults)
        head.addWidget(reset)
        outer.addLayout(head)
        body = QWidget()
        form = QFormLayout(body)
        for p in self.params:
            w = _editor(p)
            w.setToolTip(p.help)
            self.editors[p.key] = w
            cell = QWidget()
            lay = QVBoxLayout(cell)
            lay.setContentsMargins(0, 0, 0, 6)
            lay.setSpacing(2)
            row = QHBoxLayout()
            row.addWidget(w)
            row.addWidget(label(f"default {tuning.show(p, p.default)}", muted=True))
            row.addStretch(1)
            lay.addLayout(row)
            lay.addWidget(label(p.help, muted=True, wrap=True))
            form.addRow(p.label, cell)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)

    def set_values(self, values: dict) -> None:
        vals = tuning.clean(values)
        for p in self.params:
            _set(p, self.editors[p.key], vals[p.key])

    def values(self) -> dict:
        return {p.key: _get(p, self.editors[p.key]) for p in self.params}

    def defaults(self) -> None:
        self.set_values(tuning.defaults())
