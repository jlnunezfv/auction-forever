"""ConfirmDialog: names the action and its consequence (plan 25 §3.3, §3.2).

* The buttons (Cancel / the action) are always visible: when the dialog does
  not fit the space available (down to 853x432 logical px, 1280x720 at 150 %),
  only the content scrolls, vertically. No horizontal scrolling.
* Typing a word to confirm is only for irreversible actions (``type_to_confirm``).
* The action button names the action ("Clear 12 items"); it is never "OK".
* A word wider than the dialog (a SavedVariables path, a long item name) is
  wrapped too: break opportunities (zero-width spaces) are added inside long
  tokens for display only; copying the text gives it back without them.
"""

from __future__ import annotations

import re

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QGuiApplication, QKeySequence
from PySide6.QtWidgets import (QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QMenu,
                               QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget)

from .style import Themed, qss

# The window frame Windows adds around a dialog (title bar ≈31 px + borders),
# in logical px: the dialog's own size is the available area minus this.
FRAME_W, FRAME_H = 16, 40
SMALLEST_AVAILABLE = QSize(853, 432)   # plan §3.2: the smallest approved space

ZWSP = "\u200b"
LONG_TOKEN = 24      # tokens longer than this get break opportunities
# also after no-break spaces (U+00A0, U+2007, U+202F): Qt does not break there, so
# text joined by them ("1\u00a0234\u00a0567" repeated) is one long token for wrapping
_BREAK_AFTER = set("\\/_.-:,;=&?\u00a0\u2007\u202f")
# a token is a run without an ordinary space or line break: Python's \S would end
# it at a no-break space, where Qt cannot break the line
_TOKEN = re.compile(r"[^ \t\n\r\f\v\u2028\u2029]+")


def breakable(text: str, every: int = 16) -> str:
    """``text`` with zero-width spaces inside tokens longer than LONG_TOKEN: after
    path and name separators, and at least every ``every`` characters, so word
    wrap can break any token. Ordinary words are left as they are."""
    def split(m: re.Match) -> str:
        token = m.group(0)
        if len(token) <= LONG_TOKEN:
            return token
        out, run = [], 0
        for ch in token:
            if run >= every:
                out.append(ZWSP)
                run = 0
            out.append(ch)
            run += 1
            if ch in _BREAK_AFTER:
                out.append(ZWSP)
                run = 0
        return "".join(out).rstrip(ZWSP)
    return _TOKEN.sub(split, text)


class WrapLabel(QLabel):
    """A word-wrapped label that also wraps long unbroken tokens. ``text()`` shows the
    break opportunities; ``plain_text`` and copying (Ctrl+C, context menu) do not."""

    def __init__(self, text: str = "", objectName: str = "",  # noqa: N803 - Qt style
                 selectable: bool = False):
        super().__init__(objectName=objectName)
        self.setWordWrap(True)
        self.setTextFormat(Qt.PlainText)
        if selectable:
            self.setTextInteractionFlags(Qt.TextSelectableByMouse)
            self.setContextMenuPolicy(Qt.DefaultContextMenu)
        self.set_plain_text(text)

    def set_plain_text(self, text: str) -> None:
        self.plain_text = text
        self.setText(breakable(text))
        self.setAccessibleName(text)

    def copy_selection(self) -> None:
        # QLabel gives line breaks as U+2029 (paragraph separator)
        text = self.selectedText().replace(ZWSP, "").replace("\u2029", "\n")
        if text:
            QGuiApplication.clipboard().setText(text)

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt name
        if event.matches(QKeySequence.Copy) and self.hasSelectedText():
            self.copy_selection()
            event.accept()
            return
        super().keyPressEvent(event)

    def contextMenuEvent(self, event) -> None:  # noqa: N802 - Qt name
        if not self.textInteractionFlags() & Qt.TextSelectableByMouse:
            super().contextMenuEvent(event)
            return
        menu = QMenu(self)
        copy = menu.addAction("Copy")
        copy.setEnabled(self.hasSelectedText())
        copy.triggered.connect(self.copy_selection)
        select_all = menu.addAction("Select all")
        select_all.triggered.connect(lambda: self.setSelection(0, len(self.text())))
        menu.exec(event.globalPos())


class ConfirmDialog(Themed, QDialog):
    def __init__(self, title: str, action: str, consequence: str, details: str = "",
                 content: QWidget | None = None, type_to_confirm: str = "",
                 danger: bool = False, parent: QWidget | None = None,
                 cancel_text: str = "Cancel"):
        super().__init__(parent)
        if not action or action.strip().lower() in ("ok", "yes"):
            raise ValueError("the confirm button must name the action")
        self.setObjectName("ConfirmDialog")
        self.setWindowTitle(title)
        self.setModal(True)
        self.type_to_confirm = type_to_confirm
        self._available: QRect | QSize | None = None   # set by fit_to(); else the screen
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 12, 14, 12)
        outer.setSpacing(8)

        self.body = QWidget(objectName="ConfirmBody")
        body = QVBoxLayout(self.body)
        body.setContentsMargins(0, 0, 0, 0)
        self.heading = WrapLabel(title, objectName="ConfirmTitle")
        self.consequence = WrapLabel(consequence, objectName="ConfirmConsequence")
        body.addWidget(self.heading)
        body.addWidget(self.consequence)
        if details:
            self.details = WrapLabel(details, objectName="ConfirmDetails", selectable=True)
            body.addWidget(self.details)
        if content is not None:
            body.addWidget(content)
        self.typed: QLineEdit | None = None
        if type_to_confirm:
            body.addWidget(QLabel(f"This cannot be undone. Type {type_to_confirm} to confirm.",
                                  objectName="ConfirmTypeHint", wordWrap=True))
            self.typed = QLineEdit(objectName="ConfirmTyped")
            self.typed.textChanged.connect(self._update)
            body.addWidget(self.typed)
        body.addStretch(1)

        self.scroll = QScrollArea(objectName="ConfirmScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setWidget(self.body)
        self.scroll.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        outer.addWidget(self.scroll, 1)

        self.buttons = QWidget(objectName="ConfirmButtons")
        row = QHBoxLayout(self.buttons)
        row.setContentsMargins(0, 0, 0, 0)
        row.addStretch(1)
        self.cancel_button = QPushButton(cancel_text, objectName="ConfirmCancel")
        self.confirm_button = QPushButton(action, objectName="Danger" if danger else "Primary")
        self.cancel_button.clicked.connect(self.reject)
        self.confirm_button.clicked.connect(self.accept)
        self.cancel_button.setDefault(True)   # Enter never runs an irreversible action by accident
        row.addWidget(self.cancel_button)
        row.addWidget(self.confirm_button)
        outer.addWidget(self.buttons, 0)
        # reading order = tab order: content, then Cancel, then the action
        if self.typed is not None:
            QWidget.setTabOrder(self.typed, self.cancel_button)
        QWidget.setTabOrder(self.cancel_button, self.confirm_button)
        self._update()
        self.restyle()

    def _update(self) -> None:
        ok = not self.type_to_confirm or (
            self.typed is not None and self.typed.text().strip() == self.type_to_confirm)
        self.confirm_button.setEnabled(ok)

    def fit_to(self, available: QRect | QSize) -> QSize:
        """Size the dialog for the space available (a screen's availableGeometry).

        Never larger than the space minus the window frame; when the content is
        taller, the content scrolls and the buttons stay visible."""
        self._available = available
        size = available.size() if isinstance(available, QRect) else QSize(available)
        max_w = max(200, size.width() - FRAME_W)
        max_h = max(160, size.height() - FRAME_H)
        self.setMaximumSize(max_w, max_h)
        hint = self.sizeHint()
        want_w = min(max(hint.width(), 420), max_w, 640)
        # height the content would like at that width
        self.body.setFixedWidth(max(100, want_w - 2 * 14 - self.scroll.verticalScrollBar()
                                    .sizeHint().width()))
        body_h = self.body.sizeHint().height()
        self.body.setMinimumWidth(0)
        self.body.setMaximumWidth(16777215)
        chrome = 12 + 12 + 8 + self.buttons.sizeHint().height() + 2
        want_h = min(body_h + chrome, max_h)
        self.resize(want_w, want_h)
        if isinstance(available, QRect):
            self.move(available.x() + (size.width() - want_w) // 2,
                      available.y() + max(0, (size.height() - FRAME_H - want_h) // 2))
        return QSize(want_w, want_h)

    def showEvent(self, event) -> None:  # noqa: N802 - Qt name
        if self._available is not None:
            self.fit_to(self._available)
        else:
            screen = (self.parentWidget().screen() if self.parentWidget() is not None
                      else self.screen())
            if screen is not None:
                self.fit_to(screen.availableGeometry())
                self._available = None   # follow the screen next time
        super().showEvent(event)

    def style_sheet(self) -> str:
        return qss("#ConfirmTitle {{ color: {text}; font-size: {ts_md}pt; font-weight: 600; }}"
                   " #ConfirmConsequence {{ color: {text}; }}"
                   " #ConfirmDetails, #ConfirmTypeHint {{ color: {text_muted}; }}"
                   " #ConfirmScroll, #ConfirmBody {{ background: transparent; }}")
