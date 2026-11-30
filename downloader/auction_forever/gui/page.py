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
        head.addStretch(1)
        head.addLayout(self.head_right)
        self.layout_.addLayout(head)
        if self.subtitle:
            sub = QLabel(self.subtitle, objectName="Muted")
            sub.setWordWrap(True)
            self.layout_.addWidget(sub)

    def refresh(self) -> None:
        """Read the data again and show it."""

    def main_table(self):
        """The table Ctrl+E exports, if any."""
        return None

    def add(self, widget, stretch: int = 0):
        self.layout_.addWidget(widget, stretch)
        return widget
