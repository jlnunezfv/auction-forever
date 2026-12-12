"""The buttons pinned to the bottom of the sidebar: the two addon buttons
(addonupdate.py) and Download API / Import in-game (syncstate.py)."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QFrame, QGridLayout, QLabel, QMenu, QProgressBar

from ..syncstate import Tile
from .theme import DARK

# The sidebar is dark in both themes: its dots use the colours made for a dark
# background (the same hues as the data status light).
DOT_COLORS = {"green": DARK["green"], "orange": DARK["orange"], "red": DARK["red"],
              "muted": DARK["muted"]}


class SyncButton(QFrame):
    """A button with a coloured dot, a title, the time of the last run on the
    right, a small line under it and a thin progress bar while it runs."""

    clicked = Signal()

    def __init__(self, title: str, menu: list[tuple[str, object]], parent=None):
        super().__init__(parent)
        self.setObjectName("SyncTile")
        self.setAttribute(Qt.WA_Hover)
        self.setCursor(Qt.PointingHandCursor)
        self.menu_actions = menu
        self.tile: Tile | None = None
        grid = QGridLayout(self)
        grid.setContentsMargins(10, 7, 10, 7)
        grid.setHorizontalSpacing(7)
        grid.setVerticalSpacing(2)
        self.dot = QLabel()
        self.dot.setFixedSize(9, 9)
        self.title = QLabel(title, objectName="SyncTitle")
        self.time = QLabel("", objectName="SyncTime")
        self.time.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.sub = QLabel("", objectName="SyncSub")
        self.bar = QProgressBar(objectName="SyncBar")
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(4)
        self.bar.hide()
        grid.addWidget(self.dot, 0, 0, Qt.AlignVCenter)
        grid.addWidget(self.title, 0, 1)
        grid.addWidget(self.time, 0, 2)
        grid.addWidget(self.sub, 1, 1, 1, 2)
        grid.addWidget(self.bar, 2, 0, 1, 3)
        grid.setColumnStretch(1, 1)
        for w in (self.dot, self.title, self.time, self.sub, self.bar):
            w.setAttribute(Qt.WA_TransparentForMouseEvents)
        self._sub_text = ""
        self._color = ""

    def show_tile(self, tile: Tile) -> None:
        self.tile = tile
        self.time.setText(tile.time)
        self._sub_text = tile.sub
        self._elide_sub()
        if tile.color != self._color:
            self._color = tile.color
            self.dot.setStyleSheet(f"background: {DOT_COLORS.get(tile.color, DARK['muted'])};"
                                   " border-radius: 4px;")
        self.setToolTip(tile.tooltip)
        clickable = tile.clickable
        if self.property("clickable") != clickable:
            # Only a label when there is nothing to do: arrow cursor, no hover frame.
            self.setProperty("clickable", clickable)
            self.setCursor(Qt.PointingHandCursor if clickable else Qt.ArrowCursor)
            self.style().unpolish(self)
            self.style().polish(self)
        if tile.busy:
            if tile.total:
                self.bar.setRange(0, tile.total)
                self.bar.setValue(min(tile.done or 0, tile.total))
            else:
                self.bar.setRange(0, 0)  # steps unknown: the bar moves by itself
            self.bar.show()
        else:
            self.bar.hide()
        if self.property("busy") != tile.busy:
            self.setProperty("busy", tile.busy)
            self.style().unpolish(self)
            self.style().polish(self)

    def _elide_sub(self) -> None:
        width = self.sub.width() if self.sub.width() > 20 else 150
        self.sub.setText(self.sub.fontMetrics().elidedText(self._sub_text, Qt.ElideRight, width))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._elide_sub()

    def mouseReleaseEvent(self, event):
        if (event.button() == Qt.LeftButton and self.property("clickable") is not False
                and self.rect().contains(event.position().toPoint())):
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    def contextMenuEvent(self, event):
        menu = QMenu(self)
        for text, fn in self.menu_actions:
            action = QAction(text, menu)
            action.triggered.connect(fn)
            menu.addAction(action)
        menu.exec(event.globalPos())
