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

Added in N-04 (the classic pages use it, UX-015):

- ``fields=``: a callable giving the fields to guard, when only some of the
  container's fields are a form (the others are left to the refresh);
- ``immediate(*widgets)``: fields saved at once by their own signal (a window
  preference): never drafts, so a refresh shows the stored value;
- what is being typed in a spin box and not committed yet (keyboard tracking
  off: the budget boxes) is kept over a refresh in every spin box of the
  container, immediate ones included. Only the text is put back: nothing is
  committed, so nothing is written by the refresh;
- a draft equal to what the refresh shows is no longer a draft, and neither
  is a field typed back to the value the last refresh showed;
- a combo box draft is its choice (data, else text), never its position: a
  choice the refresh no longer lists is dropped, never moved to a neighbour;
- ``put_back(drafts)``: show drafts again after a partial save;
- ``conflicts``: drafts whose stored value changed under them (changed
  outside); ``keep_mine()`` / ``take_theirs()`` answer it;
- ``refreshing(after=...)``: runs after the drafts are back (views derived
  from the fields), before the typing, focus and cursor are put back.
"""

from __future__ import annotations

import itertools
from contextlib import contextmanager
from typing import Any, Callable, Iterable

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
        # what is chosen, never where: by its data (or its text when it has
        # none / is typed), so a refresh that renames or adds entries puts back
        # the same choice and never the one now at the same position
        data = w.currentData()
        if w.isEditable() or data is None:
            return ("text", w.currentText())
        return ("data", data)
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
        kind, chosen = value
        if kind == "text" and w.isEditable():
            w.setEditText(chosen)
            return
        found = w.findData(chosen) if kind == "data" else w.findText(chosen)
        if found >= 0:
            w.setCurrentIndex(found)   # gone: left as the refresh shows it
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


_MISSING = object()


class DraftGuard:
    def __init__(self, container: QWidget,
                 fields: Callable[[], Iterable[QWidget]] | None = None):
        self.container = container
        self._only = fields
        self.drafts: dict[str, Any] = {}
        self.conflicts: dict[str, Any] = {}   # key -> the value stored now
        self._base: dict[str, Any] = {}       # key -> the value the last refresh showed
        self._typing: dict[str, str] = {}     # spin box key -> text typed, not committed
        self._layouts: dict[str, tuple[int, ...]] = {}   # key -> _layout() when typed
        self._typing_layouts: dict[str, tuple[int, ...]] = {}
        self._watched: set[int] = set()
        self._typing_watched: set[int] = set()
        self._immediate: set[int] = set()
        self._quiet = 0
        self.watch()

    # -- which fields ------------------------------------------------------------
    def _scan(self) -> list[QWidget]:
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

    def fields(self) -> list[QWidget]:
        if self._only is None:
            return [w for w in self._scan() if id(w) not in self._immediate]
        return [w for w in self._only()
                if isinstance(w, FIELD_TYPES) and id(w) not in self._immediate]

    def immediate(self, *widgets: QWidget) -> None:
        """These fields are saved at once by their own signal: never drafts."""
        for w in widgets:
            boxes = [w] if isinstance(w, FIELD_TYPES) else w.findChildren(QAbstractSpinBox)
            for box in boxes:
                self._immediate.add(id(box))
                self.drafts.pop(_key(box), None)
                self._layouts.pop(_key(box), None)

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
        for box in self.container.findChildren(QAbstractSpinBox):
            edit = box.lineEdit()
            if id(box) in self._typing_watched or edit is None:
                continue
            self._typing_watched.add(id(box))
            edit.textEdited.connect(lambda text, b=box: self._typed(b, text))
            box.editingFinished.connect(lambda b=box: self._committed(b))
            if isinstance(box, (QSpinBox, QDoubleSpinBox)):
                box.valueChanged.connect(lambda *_a, b=box: self._committed(b))
            box.destroyed.connect(lambda *_a, i=id(box): self._typing_watched.discard(i))

    def _changed(self, w: QWidget) -> None:
        if self._quiet or id(w) in self._immediate:
            return
        key, value = _key(w), _get(w)
        if key in self._base and self._base[key] == value:
            # typed back to what is stored: not a draft (nor a conflict)
            self.drafts.pop(key, None)
            self._layouts.pop(key, None)
            self.conflicts.pop(key, None)
        else:
            self.drafts[key] = value
            self._layouts[key] = _layout(w)

    def _typed(self, box: QAbstractSpinBox, text: str) -> None:
        if not self._quiet:
            key = _key(box)
            self._typing[key] = text
            self._typing_layouts[key] = _layout(box)

    def _committed(self, box: QAbstractSpinBox) -> None:
        if not self._quiet:
            key = _key(box)
            self._typing.pop(key, None)
            self._typing_layouts.pop(key, None)

    # -- API ------------------------------------------------------------------------
    def is_draft(self, w: QWidget) -> bool:
        return _key(w) in self.drafts

    def clean(self, w: QWidget | None = None) -> None:
        if w is None:
            self.drafts.clear()
            self._layouts.clear()
            self.conflicts.clear()
            self._typing.clear()
            self._typing_layouts.clear()
        else:
            key = _key(w)
            for d in (self.drafts, self._layouts, self.conflicts, self._typing,
                      self._typing_layouts):
                d.pop(key, None)

    def keep_mine(self) -> None:
        """Changed outside: keep the player's values (asked again only if the
        stored value changes again)."""
        self.conflicts.clear()

    def take_theirs(self) -> None:
        """Changed outside: show the stored values instead of the player's."""
        by_key = {_key(w): w for w in self.fields()}
        with self.quiet():
            for key, value in list(self.conflicts.items()):
                self.drafts.pop(key, None)
                self._layouts.pop(key, None)
                w = by_key.get(key)
                if w is not None and _get(w) != value:
                    _set(w, value)
        self.conflicts.clear()

    @staticmethod
    def key_of(w: QWidget) -> str:
        """The key of a field in ``drafts`` / ``conflicts``."""
        return _key(w)

    def stored(self, key: str, default: Any = None) -> Any:
        """The value the last refresh showed for this field (what is stored)."""
        return self._base.get(key, default)

    def put_back(self, drafts: dict[str, Any]) -> None:
        """Show `drafts` (from ``dict(guard.drafts)``) again as drafts, e.g.
        after a save of other fields that reloaded the form."""
        by_key = {_key(w): w for w in self.fields()}
        with self.quiet():
            for key, value in drafts.items():
                w = by_key.get(key)
                if w is None:
                    continue
                if _get(w) != value:
                    _set(w, value)
                if _get(w) == value and self._base.get(key, _MISSING) != value:
                    self.drafts[key] = value
                    self._layouts[key] = _layout(w)

    def field(self, key: str) -> QWidget | None:
        return {_key(w): w for w in self.fields()}.get(key)

    @contextmanager
    def quiet(self):
        """Programmatic changes inside are not drafts (and are not undone)."""
        self._quiet += 1
        try:
            yield
        finally:
            self._quiet -= 1

    @contextmanager
    def refreshing(self, after: Callable[[], None] | None = None):
        """A refresh: afterwards the drafts, what is being typed, the focus, the
        cursor and the selection of the fields are what they were before it."""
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
            for key in list(self.drafts):
                w = by_key.get(key)
                if w is not None and _layout(w) != self._layouts.get(key):
                    # same-named siblings came or went: this position may be another
                    # row now, so the draft is dropped, never moved (N-03 review 2 P2-2)
                    del self.drafts[key]
                    self._layouts.pop(key, None)
                    self.conflicts.pop(key, None)
            shown = {key: _get(w) for key, w in by_key.items()}
            for key, value in list(self.drafts.items()):
                if key not in shown:
                    continue
                if shown[key] == value:      # the stored value is the player's now
                    del self.drafts[key]
                    self._layouts.pop(key, None)
                    self.conflicts.pop(key, None)
                    continue
                before = self._base.get(key, _MISSING)
                if before is not _MISSING and before != shown[key]:
                    self.conflicts[key] = shown[key]   # changed outside, under the draft
            self._base.update(shown)
            for key, value in list(self.drafts.items()):
                w = by_key.get(key)
                if w is None:
                    continue
                if _get(w) != value:
                    _set(w, value)
                    if _get(w) != value:   # the choice is gone (a combo entry): not guessed
                        del self.drafts[key]
                        self._layouts.pop(key, None)
                        self.conflicts.pop(key, None)
            if after is not None:
                after()
            boxes = {_key(b): b for b in self.container.findChildren(QAbstractSpinBox)}
            for key, text in list(self._typing.items()):
                box = boxes.get(key)
                if box is None or _layout(box) != self._typing_layouts.get(key):
                    # gone, or same-named siblings came or went: never moved to another box
                    del self._typing[key]
                    self._typing_layouts.pop(key, None)
                elif box.lineEdit() is not None and box.lineEdit().text() != text:
                    box.lineEdit().setText(text)
        finally:
            self._quiet -= 1
        if focus_key is not None:
            w = {_key(f): f for f in self._scan()}.get(focus_key)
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
