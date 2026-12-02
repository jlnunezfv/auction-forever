"""Log: what the app is doing, a line at a time, so a long task can be seen
to be working (every running task adds a line every few seconds)."""

from __future__ import annotations

from PySide6.QtGui import QFont, QTextCursor
from PySide6.QtWidgets import QCheckBox, QPlainTextEdit, QPushButton

from .core import LOG_LINES
from .page import Page
from .widgets import label


class LogPage(Page):
    key = "log"
    title = "Log"
    subtitle = ("What the app is doing: downloads, statistics, deleting, the in-game file..."
                " While a long task runs it adds a line every few seconds (Settings >"
                " Background work) with what it is doing and for how long, so you can see it"
                " has not stopped. The download, the statistics and the addon import run side"
                " by side. The full log is in auction_forever.log.")

    def __init__(self, shared, parent=None):
        super().__init__(shared, parent)
        self.follow = QCheckBox("Follow new lines")
        self.follow.setChecked(True)
        self.follow.setToolTip("Scroll down to every new line")
        clear = QPushButton("Clear")
        clear.setToolTip("Empty this page (the log file keeps everything)")
        clear.clicked.connect(self.clear)
        open_file = QPushButton("Open log file")
        open_file.clicked.connect(lambda: shared.action("open_log"))
        for w in (self.follow, clear, open_file):
            self.head_right.addWidget(w)
        self.running = label("", muted=True, wrap=True)
        self.layout_.addWidget(self.running)
        self.text = QPlainTextEdit(objectName="LogText")
        self.text.setReadOnly(True)
        self.text.setMaximumBlockCount(LOG_LINES)
        self.text.setLineWrapMode(QPlainTextEdit.NoWrap)
        font = QFont("Consolas")
        font.setStyleHint(QFont.Monospace)
        self.text.setFont(font)
        self.layout_.addWidget(self.text, 1)
        self.text.setPlainText("\n".join(shared.log_lines))
        shared.log_added.connect(self.append)
        shared.tasks_changed.connect(self.show_running)
        self.show_running()

    def append(self, line: str) -> None:
        self.text.appendPlainText(line)
        if self.follow.isChecked():
            self.text.moveCursor(QTextCursor.End)
            self.text.ensureCursorVisible()

    def clear(self) -> None:
        self.shared.log_lines.clear()
        self.text.clear()

    def show_running(self) -> None:
        tasks = list(self.shared.tasks.values())
        self.running.setText("Running now: " + ", ".join(t.title for t in tasks)
                             if tasks else "Nothing running now.")

    def refresh(self) -> None:
        self.show_running()
