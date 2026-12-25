"""Notice (one-line banner) and LockedNotice (the only LOCKED text, plan 25 §3.3)."""

from __future__ import annotations

from typing import Callable

from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QWidget

from ... import autoflip_lock
from .style import Themed, qss, tone

NOTICE_TONES = ("info", "ok", "warning", "error")


class Notice(Themed, QFrame):
    """Icon + text + at most ONE action on the right, on a semantic background."""

    def __init__(self, kind: str, text: str, action: str = "",
                 on_action: Callable[[], None] | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        if kind not in NOTICE_TONES:
            raise ValueError(f"notice kind must be one of {NOTICE_TONES}")
        self.setObjectName("UiNotice")
        self.kind = kind
        row = QHBoxLayout(self)
        row.setContentsMargins(10, 6, 10, 6)
        row.setSpacing(10)
        self.icon = QLabel(tone(kind)[3], objectName="NoticeIcon")
        self.text = QLabel(text, objectName="NoticeText")
        self.text.setWordWrap(True)
        row.addWidget(self.icon)
        row.addWidget(self.text, 1)
        self.button: QPushButton | None = None
        if action:
            self.button = QPushButton(action, objectName="NoticeAction")
            if on_action is not None:
                self.button.clicked.connect(on_action)
            row.addWidget(self.button)
        self.setAccessibleName(text)
        self.restyle()

    def style_sheet(self) -> str:
        fg, bg, border, _g = tone(self.kind)
        return qss("#UiNotice {{ background: {bg}; border: 1px solid {bd};"
                   " border-radius: {r_md}px; }}"
                   " #NoticeIcon {{ color: {fg}; font-weight: 700; }}"
                   " #NoticeText {{ color: {text}; }}", fg=fg, bg=bg, bd=border)


LOCKED_TITLE = "\U0001f512 Automatic flips: LOCKED"


class LockedNotice(Notice):
    """The automatic-flip lock, from ONE source (autoflip_lock.LOCKED_TEXT).

    It only reads the lock: it has no control that could change it, and it says
    "LOCKED" only while autoflip_lock.LOCKED is True."""

    def __init__(self, parent: QWidget | None = None):
        locked = autoflip_lock.LOCKED
        text = (f"{LOCKED_TITLE}. {autoflip_lock.LOCKED_TEXT}" if locked
                else "Automatic flips: not locked by the code.")
        super().__init__("warning" if locked else "info", text, parent=parent)
        self.setObjectName("LockedNotice")
        self.locked = locked
        self._last_qss = None
        self.restyle()

    def style_sheet(self) -> str:
        return super().style_sheet().replace("#UiNotice", "#LockedNotice")
