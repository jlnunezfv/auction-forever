"""DetailPanel: a side panel. Esc closes it and gives back the row, the focus and
the scroll position of the view it was opened from (plan 25 §3.3); the focus
inside the panel survives a refresh of its content."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QFrame, QHBoxLayout, QLabel, QPushButton,
                               QScrollArea, QVBoxLayout, QWidget)

from .style import Themed, qss


class _Return:
    """Where to go back to: a widget, and for item views its row and scroll."""

    def __init__(self, widget: QWidget | None):
        self.widget = widget
        self.row_key: str | None = None
        self.row = self.column = -1
        self.scroll = (0, 0)
        if isinstance(widget, QAbstractItemView) and widget.model() is not None:
            idx = widget.currentIndex()
            self.row, self.column = idx.row(), max(0, idx.column())
            if idx.isValid():
                self.row_key = str(widget.model().index(idx.row(), 0).data())
            self.scroll = (widget.horizontalScrollBar().value(),
                           widget.verticalScrollBar().value())

    def restore(self) -> None:
        w = self.widget
        if w is None:
            return
        if isinstance(w, QAbstractItemView) and w.model() is not None and self.row >= 0:
            model = w.model()
            row = self.row
            if self.row_key is not None:   # the rows may have moved during a refresh
                match = next((r for r in range(model.rowCount())
                              if str(model.index(r, 0).data()) == self.row_key), None)
                row = match if match is not None else min(row, model.rowCount() - 1)
            if row >= 0:
                w.setCurrentIndex(model.index(row, min(self.column, model.columnCount() - 1)))
            w.horizontalScrollBar().setValue(self.scroll[0])
            w.verticalScrollBar().setValue(self.scroll[1])
        w.setFocus(Qt.OtherFocusReason)


class DetailPanel(Themed, QFrame):
    closed = Signal()

    def __init__(self, parent: QWidget | None = None, width: int = 360):
        super().__init__(parent)
        self.setObjectName("DetailPanel")
        self.setMinimumWidth(min(width, 280))
        self.resize(width, self.height())
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(6)
        head = QHBoxLayout()
        self.title = QLabel("", objectName="DetailTitle")
        self.title.setFocusPolicy(Qt.StrongFocus)   # Enter lands here, readable by screen readers
        self.title.setWordWrap(True)
        self.close_button = QPushButton("\u2715 Close", objectName="DetailClose")
        self.close_button.setToolTip("Close (Esc)")
        self.close_button.clicked.connect(self.close_panel)
        head.addWidget(self.title, 1)
        head.addWidget(self.close_button)
        lay.addLayout(head)
        self.scroll = QScrollArea(objectName="DetailScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setFrameShape(QFrame.NoFrame)
        lay.addWidget(self.scroll, 1)
        self.body: QWidget | None = None
        self._return: _Return | None = None
        esc = QShortcut(QKeySequence(Qt.Key_Escape), self)
        esc.setContext(Qt.WidgetWithChildrenShortcut)
        esc.activated.connect(self.close_panel)
        self.hide()
        self.restyle()

    def open(self, title: str, body: QWidget, return_to: QWidget | None = None) -> None:
        if return_to is not None or self._return is None:
            self._return = _Return(return_to)
        self.title.setText(title)
        self._put(body)
        self.show()
        self.title.setFocus(Qt.OtherFocusReason)

    def set_body(self, body: QWidget, title: str | None = None) -> None:
        """Replace the content (a refresh): the focused field, found by its
        objectName, keeps the focus; else the focus goes to the title."""
        fw = QApplication.focusWidget()
        inside = fw is not None and (fw is self or self.isAncestorOf(fw))
        name = (fw.objectName() if inside and fw is not None and self.body is not None
                and self.body.isAncestorOf(fw) else "")
        if title is not None:
            self.title.setText(title)
        self._put(body)
        if not inside:
            return
        target = body.findChild(QWidget, name) if name else None
        (target or self.title).setFocus(Qt.OtherFocusReason)

    def _put(self, body: QWidget) -> None:
        old = self.scroll.takeWidget()
        if old is not None and old is not body:
            old.deleteLater()
        self.body = body
        self.scroll.setWidget(body)

    def close_panel(self) -> None:
        if not self.isVisible():
            return
        self.hide()
        ret, self._return = self._return, None
        if ret is not None:
            ret.restore()
        self.closed.emit()

    def style_sheet(self) -> str:
        return qss("#DetailPanel {{ background: {bg_surface}; border: 1px solid {border};"
                   " border-radius: {r_md}px; }}"
                   " #DetailTitle {{ color: {text}; font-size: {ts_md}pt; font-weight: 600; }}"
                   " #DetailTitle:focus {{ border: 2px solid {focus}; }}"
                   " #DetailScroll {{ background: transparent; }}")
