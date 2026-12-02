"""Base of every page of the window."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from .core import Shared


class Page(QWidget):
    key = ""
    title = ""
    subtitle = ""

    def __init__(self, shared: Shared, parent=None):
        super().__init__(parent)
        # A solid background of its own: with a transparent page, Windows can
        # leave the previous page's pixels behind it (pages drawn on top of
        # each other after Back).
        self.setObjectName("Page")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setAutoFillBackground(True)
        self.shared = shared
        self.data = shared.data
        self.prefs = shared.prefs
        self.layout_ = QVBoxLayout(self)
        self.layout_.setContentsMargins(20, 16, 20, 12)
        self.layout_.setSpacing(10)
        head = QHBoxLayout()
        self.title_label = QLabel(self.title, objectName="PageTitle")
        head.addWidget(self.title_label)
        self.head_right = QHBoxLayout()
        self.loading = QLabel("", objectName="Muted")
        self.loading.hide()
        head.addSpacing(12)
        head.addWidget(self.loading)
        head.addStretch(1)
        head.addLayout(self.head_right)
        self.layout_.addLayout(head)
        if self.subtitle:
            sub = QLabel(self.subtitle, objectName="Muted")
            sub.setWordWrap(True)
            self.layout_.addWidget(sub)

    # Pages that read a lot load in the background (load_async): the
    # database is read in a thread and only the filling of the widgets runs
    # on the window's thread, so the window never freezes.
    def load_async(self, params, load, show, what: str = "", channel: str = "main") -> None:
        """Run load(params) in a thread, then show(result) here. In each
        channel a newer call wins: the result of an older one is dropped.
        Different channels (the item and its analysis) load side by side."""
        tokens = self.__dict__.setdefault("_load_tokens", {})
        tokens[channel] = token = tokens.get(channel, 0) + 1
        pending = self.__dict__.setdefault("_load_pending", set())
        pending.add(channel)
        self.loading.setText(f"Loading{' ' + what if what else ''}...")
        self.loading.show()

        def finish() -> bool:
            if tokens.get(channel) != token:
                return False
            pending.discard(channel)
            if not pending:
                self.loading.hide()
            return True

        def done(result):
            if finish():
                show(result)

        def failed(_message):
            finish()

        self.shared.background(lambda: load(params), done, f"Loading {self.title}", failed,
                               pool=True)

    def refresh(self) -> None:
        """Read the data again and show it."""

    def main_table(self):
        """The table Ctrl+E exports, if any."""
        return None

    def add(self, widget, stretch: int = 0):
        self.layout_.addWidget(widget, stretch)
        return widget
