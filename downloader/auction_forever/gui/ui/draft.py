"""DraftGuard: what the player is typing survives the asynchronous refreshes
(plan 25 §3.3, prototype ``captureForm``; the advisor's reproduction: a limit of
5g typed in a dialog must not go back to 0 when the data refreshes).

Use::

    guard = DraftGuard(form)          # watches the fields of ``form``
    with guard.refreshing():          # a refresh: programmatic changes are not drafts
        fill_the_fields_from_the_database()
    # fields the player edited keep the player's value, focus, cursor and selection

A field is a draft once the player changes it outside ``refreshing()``. Call
``clean()`` after saving (or to drop the drafts). Fields are matched by
objectName, so a refresh may rebuild them; fields without a name are matched
by identity.
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any

from PySide6.QtWidgets import (QAbstractButton, QAbstractSpinBox, QApplication, QComboBox,
                               QDoubleSpinBox, QLineEdit, QPlainTextEdit, QSpinBox, QTextEdit,
                               QWidget)

FIELD_TYPES = (QLineEdit, QAbstractSpinBox, QComboBox, QAbstractButton, QPlainTextEdit,
               QTextEdit)


def _key(w: QWidget) -> str:
    return w.objectName() or f"id:{id(w)}"


def _get(w: QWidget) -> Any:
    if isinstance(w, QLineEdit):
        return w.text()
    if isinstance(w, (QSpinBox, QDoubleSpinBox)):
        return w.value()
    if isinstance(w, QAbstractSpinBox):
        return w.text()
    if isinstance(w, QComboBox):
        return (w.currentIndex(), w.currentText())
    if isinstance(w, QAbstractButton):
        return w.isChecked()
    if isinstance(w, QPlainTextEdit):
        return w.toPlainText()
    if isinstance(w, QTextEdit):
        return w.toPlainText()
    return None


def _set(w: QWidget, value: Any) -> None:
    if isinstance(w, QLineEdit):
        w.setText(value)
    elif isinstance(w, (QSpinBox, QDoubleSpinBox)):
        w.setValue(value)
    elif isinstance(w, QComboBox):
        index, text = value
        if w.isEditable():
            w.setEditText(text)
        else:
            found = w.findText(text)
            w.setCurrentIndex(found if found >= 0 else index)
    elif isinstance(w, QAbstractButton):
        w.setChecked(value)
    elif isinstance(w, (QPlainTextEdit, QTextEdit)):
        w.setPlainText(value)


def _signal(w: QWidget):
    if isinstance(w, QLineEdit):
        return w.textChanged
    if isinstance(w, QSpinBox):
        return w.valueChanged
    if isinstance(w, QDoubleSpinBox):
        return w.valueChanged
    if isinstance(w, QComboBox):
        return w.currentIndexChanged if not w.isEditable() else w.editTextChanged
    if isinstance(w, QAbstractButton):
        return w.toggled
    if isinstance(w, (QPlainTextEdit, QTextEdit)):
        return w.textChanged
    return None


class DraftGuard:
    def __init__(self, container: QWidget):
        self.container = container
        self.drafts: dict[str, Any] = {}
        self._watched: set[int] = set()
        self._quiet = 0
        self.watch()

    # -- which fields ------------------------------------------------------------
    def fields(self) -> list[QWidget]:
        out = []
        for w in self.container.findChildren(QWidget):
            if not isinstance(w, FIELD_TYPES):
                continue
            # the line edit inside a spin box / combo box belongs to its owner
            if isinstance(w, QLineEdit) and isinstance(w.parent(), (QAbstractSpinBox, QComboBox)):
                continue
            if isinstance(w, QAbstractButton) and not w.isCheckable():
                continue
            out.append(w)
        return out

    def watch(self) -> None:
        """Watch the fields now in the container (also called after a refresh)."""
        for w in self.fields():
            if id(w) in self._watched:
                continue
            sig = _signal(w)
            if sig is None:
                continue
            self._watched.add(id(w))
            sig.connect(lambda *_a, w=w: self._changed(w))
            w.destroyed.connect(lambda *_a, i=id(w): self._watched.discard(i))

    def _changed(self, w: QWidget) -> None:
        if self._quiet:
            return
        self.drafts[_key(w)] = _get(w)

    # -- API ------------------------------------------------------------------------
    def is_draft(self, w: QWidget) -> bool:
        return _key(w) in self.drafts

    def clean(self, w: QWidget | None = None) -> None:
        if w is None:
            self.drafts.clear()
        else:
            self.drafts.pop(_key(w), None)

    @contextmanager
    def quiet(self):
        """Programmatic changes inside are not drafts (and are not undone)."""
        self._quiet += 1
        try:
            yield
        finally:
            self._quiet -= 1

    @contextmanager
    def refreshing(self):
        """A refresh: afterwards the drafts, the focus, the cursor and the selection
        of the fields are what they were before it."""
        focus = QApplication.focusWidget()
        focus_key = None
        cursor = None
        if focus is not None and self.container.isAncestorOf(focus):
            owner = focus
            if isinstance(focus, QLineEdit) and isinstance(focus.parent(), (QAbstractSpinBox,
                                                                            QComboBox)):
                owner = focus.parent()
            focus_key = _key(owner)
            if isinstance(focus, QLineEdit):
                cursor = (focus.cursorPosition(), focus.selectionStart(),
                          len(focus.selectedText()))
        self._quiet += 1
        try:
            yield
            self.watch()
            by_key = {_key(w): w for w in self.fields()}
            for key, value in self.drafts.items():
                w = by_key.get(key)
                if w is not None and _get(w) != value:
                    _set(w, value)
        finally:
            self._quiet -= 1
        if focus_key is not None:
            w = {_key(f): f for f in self.fields()}.get(focus_key)
            if w is not None:
                w.setFocus()
                edit = w if isinstance(w, QLineEdit) else (
                    w.lineEdit() if isinstance(w, (QAbstractSpinBox, QComboBox)) else None)
                if isinstance(edit, QLineEdit) and cursor is not None:
                    pos, start, length = cursor
                    if start >= 0 and length:
                        edit.setSelection(start, length)
                    else:
                        edit.setCursorPosition(pos)
