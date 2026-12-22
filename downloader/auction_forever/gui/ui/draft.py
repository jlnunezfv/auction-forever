"""DraftGuard: what the player is typing survives the asynchronous refreshes
(plan 25 §3.3, prototype ``captureForm``; the advisor's reproduction: a limit of
5g typed in a dialog must not go back to 0 when the data refreshes).

Use::

    guard = DraftGuard(form)          # watches the fields of ``form``
    with guard.refreshing():          # a refresh: programmatic changes are not drafts
        fill_the_fields_from_the_database()
    # fields the player edited keep the player's value, focus, cursor and selection

A field is a draft once the player changes it outside ``refreshing()``. Call
``clean()`` after saving (or to drop the drafts).

Fields are matched by a key unique in the window: the path of objectNames from
the window down to the field, with the position among siblings of the same
name at each level (``Form/MoneyField[1]/MoneyInput``). So a refresh may
rebuild a named field and it keeps its draft, and two fields that share an
objectName in a fixed form (two MoneyFields) never swap their drafts. A field
without an objectName is matched by identity (a token stored on the widget,
never reused by another widget).

Same-named siblings are matched by POSITION. When a refresh adds or removes a
sibling of the same name anywhere on a field's path (a row inserted above or
removed above the edited one), a position may now be another row: such a
draft is DROPPED (the refresh's value is shown), never moved to another row.
Repeated rows (a price per row in a list) must therefore name every repeated
level by a stable id (the field, e.g. ``MoneyField(name=str(item_id))``, and
its row widget if rows are containers): then the draft follows its row
whatever the refresh adds or removes. A refresh that keeps the number
of same-named rows but replaces one cannot be told apart from no change, so
unnamed repeated rows are only safe in a fixed form. Old widgets must leave
the tree during the refresh (``setParent(None)`` before ``deleteLater()``).
"""

from __future__ import annotations

import itertools
from contextlib import contextmanager
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractButton, QAbstractSpinBox, QApplication, QComboBox,
                               QDoubleSpinBox, QLineEdit, QPlainTextEdit, QSpinBox, QTextEdit,
                               QWidget)

FIELD_TYPES = (QLineEdit, QAbstractSpinBox, QComboBox, QAbstractButton, QPlainTextEdit,
               QTextEdit)


_TOKEN_PROP = "_draft_guard_token"
_tokens = itertools.count(1)


def _segment(w: QWidget) -> str:
    """``name[i]``: objectName (or class name) and position among the siblings
    with the same label, so two same-named siblings get different segments."""
    label = w.objectName() or type(w).__name__
    parent = w.parentWidget()
    if parent is None:
        return label
    index = 0
    for sib in parent.findChildren(QWidget, options=Qt.FindDirectChildrenOnly):
        if sib is w:
            break
        if (sib.objectName() or type(sib).__name__) == label:
            index += 1
    return f"{label}[{index}]"


def _layout(w: QWidget) -> tuple[int, ...]:
    """How many same-named siblings each level of ``w``'s path has. A draft is put
    back only where this is unchanged (see the module docstring)."""
    out = []
    node: QWidget | None = w
    while node is not None:
        parent = node.parentWidget()
        if parent is None:
            break
        label = node.objectName() or type(node).__name__
        siblings = parent.findChildren(QWidget, options=Qt.FindDirectChildrenOnly)
        out.append(len([s for s in siblings
                        if (s.objectName() or type(s).__name__) == label]))
        node = parent
    return tuple(out)


def _key(w: QWidget) -> str:
    """The draft key of a field: unique in its window (see the module docstring)."""
    if not w.objectName():
        token = w.property(_TOKEN_PROP)
        if not token:
            token = next(_tokens)
            w.setProperty(_TOKEN_PROP, token)
        return f"id:{token}"
    parts = []
    node: QWidget | None = w
    while node is not None:
        parts.append(_segment(node))
        node = node.parentWidget()
    return "/".join(reversed(parts))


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
        self._layouts: dict[str, tuple[int, ...]] = {}   # key -> _layout() when typed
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
        key = _key(w)
        self.drafts[key] = _get(w)
        self._layouts[key] = _layout(w)

    # -- API ------------------------------------------------------------------------
    def is_draft(self, w: QWidget) -> bool:
        return _key(w) in self.drafts

    def clean(self, w: QWidget | None = None) -> None:
        if w is None:
            self.drafts.clear()
            self._layouts.clear()
        else:
            self.drafts.pop(_key(w), None)
            self._layouts.pop(_key(w), None)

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
        self.watch()   # fields added since the last refresh (P3-9 of the N-03 review)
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
            for key, value in list(self.drafts.items()):
                w = by_key.get(key)
                if w is None:
                    continue
                if _layout(w) != self._layouts.get(key):
                    # same-named siblings came or went: this position may be another
                    # row now, so the draft is dropped, never moved (N-03 review 2 P2-2)
                    del self.drafts[key]
                    self._layouts.pop(key, None)
                    continue
                if _get(w) != value:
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
