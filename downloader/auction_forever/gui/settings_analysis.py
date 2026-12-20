"""The analysis tabs of Settings, built from the registry in tuning.py."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (QCheckBox, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel,
                               QPushButton, QScrollArea, QSpinBox, QVBoxLayout, QWidget)

from .. import autoflip_lock, tuning
from .theme import colors
from .widgets import MoneyEdit, label

DOT = "●"  # marks a value changed from the recommended one


def changed_from_default(p: tuning.Param, v) -> bool:
    d = p.default
    if p.kind == "bool":
        return bool(v) != bool(d)
    return abs(float(v) - float(d)) > 1e-9 * max(1.0, abs(float(d)))


def matches(query: str, *texts: str) -> bool:
    """Every word of the search is in one of the texts (case ignored)."""
    words = query.lower().split()
    hay = " ".join(t for t in texts if t).lower()
    return all(w in hay for w in words)


def on_change(w: QWidget, fn) -> None:
    """Call fn whenever the editor's value changes."""
    for name in ("toggled", "valueChanged", "changed", "textChanged"):
        sig = getattr(w, name, None)
        if sig is not None and hasattr(sig, "connect"):
            sig.connect(lambda *_a: fn())
            return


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


# Settings that autoflip_lock.LOCKED makes inert: shown disabled with the reason
LOCKED_KEYS = ("flip_auto_buy_list", "flip_auto_budget", "flip_auto_max_age")

# key -> (other key, text shown under it while the other bool setting is off)
LIMITED_BY = {
    "flip_auto_buy_list": (
        "flip_support",
        "\"Resale price must have sold recently\" is off, so recent support cannot be"
        " checked: no flip is sent to the Buy tab by itself, even with this on (report 45,"
        " decision 2). Turn that check on to use it."),
}


class AnalysisTab(QWidget):
    """Every parameter of one group of tuning.GROUPS, with its explanation, a
    dot on the values changed from the recommended one and a reset."""
    changed = Signal()

    def __init__(self, group: str, text: str, parent=None):
        super().__init__(parent)
        self.group = group
        self.params = [p for p in tuning.PARAMS if p.group == group]
        self.editors: dict[str, QWidget] = {}
        self.dots: dict[str, QLabel] = {}
        self._rows: dict[str, int] = {}
        self.notes: dict[str, QLabel] = {}
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        head = QHBoxLayout()
        head.addWidget(label(text + " The Formulas & methodology page explains how each value"
                             f" is used. {DOT} = changed from the recommended value.",
                             muted=True, wrap=True), 1)
        self.reset_all = QPushButton("Reset to recommended")
        self.reset_all.setToolTip("Put every setting of this tab back to its recommended value"
                                  " (save to keep them)")
        self.reset_all.clicked.connect(self.defaults)
        head.addWidget(self.reset_all)
        outer.addLayout(head)
        self.summary = label(muted=True)
        outer.addWidget(self.summary)
        body = QWidget()
        form = QFormLayout(body)
        self.form = form
        for p in self.params:
            w = _editor(p)
            w.setToolTip(p.help)
            self.editors[p.key] = w
            cell = QWidget()
            lay = QVBoxLayout(cell)
            lay.setContentsMargins(0, 0, 0, 6)
            lay.setSpacing(2)
            row = QHBoxLayout()
            dot = QLabel(DOT)
            dot.setToolTip("Changed from the recommended value")
            dot.setStyleSheet(f"color: {colors()['orange']};")
            dot.hide()
            self.dots[p.key] = dot
            row.addWidget(dot)
            row.addWidget(w)
            row.addWidget(label(f"recommended {tuning.show(p, p.default)}", muted=True))
            row.addStretch(1)
            lay.addLayout(row)
            lay.addWidget(label(p.help, muted=True, wrap=True))
            if p.key in LOCKED_KEYS and autoflip_lock.LOCKED:
                # report 45 §18: kept visible, disabled, with the reason; the value is kept
                w.setEnabled(False)
                locked = label(autoflip_lock.LOCKED_TEXT if p.key == LOCKED_KEYS[0] else
                               "Locked with \"Send clear flips to the Buy tab by themselves\""
                               " (see there); your value is kept.", wrap=True)
                locked.setStyleSheet(f"color: {colors()['orange']};")
                locked.setObjectName("autoflip_locked")
                lay.addWidget(locked)
            if p.key in LIMITED_BY and not (p.key in LOCKED_KEYS and autoflip_lock.LOCKED):
                note = label(wrap=True)
                note.setStyleSheet(f"color: {colors()['orange']};")
                note.hide()
                self.notes[p.key] = note
                lay.addWidget(note)
            self._rows[p.key] = form.rowCount()
            form.addRow(p.label, cell)
            on_change(w, self._mark)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)

    def set_values(self, values: dict) -> None:
        vals = tuning.clean(values)
        for p in self.params:
            _set(p, self.editors[p.key], vals[p.key])
        self._mark()

    def values(self) -> dict:
        return {p.key: _get(p, self.editors[p.key]) for p in self.params}

    def set_value(self, key: str, value) -> None:
        """One setting of the form (the Reconfigure window); save to keep it."""
        p = tuning.BY_KEY[key]
        _set(p, self.editors[key], p.clean(value))
        self._mark()

    def defaults(self) -> None:
        self.set_values(tuning.defaults())

    def changed_keys(self) -> list[str]:
        return [p.key for p in self.params
                if changed_from_default(p, p.clean(_get(p, self.editors[p.key])))]

    def _limits(self) -> None:
        """A setting that another one of this tab turns into "nothing happens"
        says so next to it (LIMITED_BY)."""
        for key, note in self.notes.items():
            other, off_text = LIMITED_BY[key]
            w = self.editors.get(other)
            off = w is not None and not _get(tuning.BY_KEY[other], w)
            note.setText(off_text if off else "")
            note.setVisible(off)

    def _mark(self) -> None:
        self._limits()
        keys = set(self.changed_keys())
        for key, dot in self.dots.items():
            dot.setVisible(key in keys)
        self.reset_all.setEnabled(bool(keys))
        self.summary.setText(f"{DOT} {len(keys)} of {len(self.params)} settings changed from"
                             " the recommended value." if keys else
                             "Every setting of this tab is at its recommended value.")
        self.changed.emit()

    def filter(self, query: str) -> int:
        """Show only the settings whose name or description has every word of
        the search; returns how many are shown."""
        shown = 0
        for p in self.params:
            ok = not query or matches(query, p.label, p.help, p.key)
            self.form.setRowVisible(self._rows[p.key], ok)
            shown += ok
        return shown
