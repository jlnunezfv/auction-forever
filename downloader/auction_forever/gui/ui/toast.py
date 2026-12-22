"""Toast: a non-modal message at the bottom right, 6 s, with an optional action
(plan 25 §3.3). It never takes the focus."""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QWidget

from .style import Themed, qss, tone

TOAST_MS = 6000
MARGIN = 16


class Toast(Themed, QFrame):
    action_clicked = Signal()

    def __init__(self, parent: QWidget, text: str, kind: str = "ok", action: str = "",
                 on_action: Callable[[], None] | None = None, duration_ms: int = TOAST_MS):
        super().__init__(parent)
        self.setObjectName("Toast")
        self.kind = kind
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setFocusPolicy(Qt.NoFocus)
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 8, 8, 8)
        row.setSpacing(10)
        self.icon = QLabel(tone(kind)[3], objectName="ToastIcon")
        self.text = QLabel(text, objectName="ToastText")
        self.text.setWordWrap(True)
        row.addWidget(self.icon)
        row.addWidget(self.text, 1)
        self.button: QPushButton | None = None
        if action:
            self.button = QPushButton(action, objectName="ToastAction")
            self.button.setFocusPolicy(Qt.TabFocus)
            self.button.clicked.connect(self._act)
            if on_action is not None:
                self.action_clicked.connect(on_action)
            row.addWidget(self.button)
        self.setAccessibleName(text)
        self.timer = QTimer(self, singleShot=True, interval=max(1, int(duration_ms)))
        self.timer.timeout.connect(self.dismiss)
        self.restyle()

    def popup(self) -> None:
        parent = self.parentWidget()
        self.adjustSize()
        if parent is not None:
            w = min(self.sizeHint().width(), max(160, parent.width() - 2 * MARGIN))
            self.resize(w, self.heightForWidth(w) if self.hasHeightForWidth()
                        else self.sizeHint().height())
            self.move(parent.width() - self.width() - MARGIN,
                      parent.height() - self.height() - MARGIN)
        self.show()
        self.raise_()
        self.timer.start()

    def _act(self) -> None:
        self.action_clicked.emit()
        self.dismiss()

    def dismiss(self) -> None:
        self.timer.stop()
        self.hide()
        self.deleteLater()

    def style_sheet(self) -> str:
        fg, bg, border, _g = tone(self.kind)
        return qss("#Toast {{ background: {bg_card}; border: 1px solid {bd};"
                   " border-radius: {r_md}px; }}"
                   " #ToastIcon {{ color: {fg}; font-weight: 700; }}"
                   " #ToastText {{ color: {text}; }}", fg=fg, bd=border)


def show_toast(parent: QWidget, text: str, kind: str = "ok", action: str = "",
               on_action: Callable[[], None] | None = None,
               duration_ms: int = TOAST_MS) -> Toast:
    t = Toast(parent, text, kind, action, on_action, duration_ms)
    t.popup()
    return t
