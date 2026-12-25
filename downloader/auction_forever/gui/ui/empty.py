"""EmptyState: what is missing, why, and what to do (plan 25 §3.3, doc 10 §6)."""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QPushButton, QVBoxLayout, QWidget

from .style import Themed, qss


class EmptyState(Themed, QWidget):
    def __init__(self, what: str, why: str = "", action: str = "",
                 on_action: Callable[[], None] | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("EmptyState")
        lay = QVBoxLayout(self)
        lay.setAlignment(Qt.AlignCenter)
        self.what = QLabel(what, objectName="EmptyWhat")
        self.why = QLabel(why, objectName="EmptyWhy")
        for lab in (self.what, self.why):
            lab.setWordWrap(True)
            lab.setAlignment(Qt.AlignCenter)
            lay.addWidget(lab)
        self.why.setVisible(bool(why))
        self.button: QPushButton | None = None
        if action:
            self.button = QPushButton(action, objectName="EmptyAction")
            if on_action is not None:
                self.button.clicked.connect(on_action)
            lay.addWidget(self.button, 0, Qt.AlignCenter)
        self.setAccessibleName(what)
        self.restyle()

    def style_sheet(self) -> str:
        return qss("#EmptyWhat {{ color: {text}; font-weight: 600; }}"
                   " #EmptyWhy {{ color: {text_muted}; }}")
