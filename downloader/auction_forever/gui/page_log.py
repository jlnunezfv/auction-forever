"""Log: what the app is doing, a line at a time, so a long task can be seen
to be working (every running task adds a line every few seconds)."""

from __future__ import annotations

import re

from PySide6.QtGui import QColor, QFont, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import QCheckBox, QPlainTextEdit, QPushButton

from .core import LOG_LINES, _clock
from .page import Page
from .theme import colors
from .widgets import label

# "07:48:10  Started: Statistics" / "07:52:31  Finished: Statistics (4:21)"
_KIND = re.compile(r"^\d{1,2}:\d{2}:\d{2}\s+(Started|Finished):")
LINE_COLORS = {"Started": "blue", "Finished": "green"}  # theme colour names


def line_kind(line: str) -> str | None:
    """'Started' or 'Finished' for a task's first and last line, else None."""
    m = _KIND.match(line)
    return m.group(1) if m else None


class LogPage(Page):
    key = "log"
    title = "Log"
    subtitle = ("What the app is doing: downloads, statistics, deleting, the in-game file..."
                " While a long task runs it adds a line every few seconds (Settings >"
                " Background work) with what it is doing and for how long, so you can see it"
                " has not stopped. The download, the statistics and the addon import run side"
                " by side. Lines where a task starts are blue, lines where it finishes are"
                " green. The full log is in auction_forever.log. \"Activate profiling\""
                " records where every task spends its time in report files (the profiling"
                " folder of the data folder) to find what makes the app slow.")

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
        self.profile = QPushButton("Activate profiling", objectName="ProfilingButton")
        self.profile.setCheckable(True)
        self.profile.setToolTip(
            "Record where every task spends its time (download, statistics, addon import,"
            " My auctions, page reads...) in a report file per task run, in the profiling"
            " folder of the data folder. Tasks already running are watched from now on."
            " Off when the app starts.")
        self.profile.toggled.connect(self.set_profiling)
        self.open_reports = QPushButton("Open profiling folder")
        self.open_reports.setToolTip("The profiling reports (one text file per task run)")
        self.open_reports.clicked.connect(lambda: shared.action("open_profiling"))
        for w in (self.follow, clear, open_file, self.profile, self.open_reports):
            self.head_right.addWidget(w)
        self.running = label("", muted=True, wrap=True)
        self.layout_.addWidget(self.running)
        self.profiling_note = label("", muted=True, wrap=True)
        self.profiling_note.setVisible(False)
        self.layout_.addWidget(self.profiling_note)
        self.text = QPlainTextEdit(objectName="LogText")
        self.text.setReadOnly(True)
        self.text.setMaximumBlockCount(LOG_LINES)
        self.text.setLineWrapMode(QPlainTextEdit.NoWrap)
        font = QFont("Consolas")
        font.setStyleHint(QFont.Monospace)
        self.text.setFont(font)
        self.layout_.addWidget(self.text, 1)
        self._painted_with = None  # the theme colours the lines are painted with
        self.repaint_lines()
        shared.log_added.connect(self.append)
        shared.tasks_changed.connect(self.show_running)
        self.show_running()

    def _formats(self) -> dict:
        """Started lines in blue, Finished lines in green (bold), in the
        colours of the theme in use so they stay readable in light and dark."""
        c = colors()
        formats = {}
        for kind, name in LINE_COLORS.items():
            fmt = QTextCharFormat()
            fmt.setForeground(QColor(c[name]))
            fmt.setFontWeight(QFont.Weight.Bold)
            formats[kind] = fmt
        return formats

    def _write(self, line: str, formats: dict) -> None:
        cursor = QTextCursor(self.text.document())
        cursor.movePosition(QTextCursor.MoveOperation.End)
        if not self.text.document().isEmpty():
            cursor.insertBlock(cursor.blockFormat(), QTextCharFormat())
        cursor.insertText(line, formats.get(line_kind(line), QTextCharFormat()))

    def repaint_lines(self) -> None:
        """Write every kept line again (on start and when the theme changes)."""
        c = colors()
        self._painted_with = tuple(c[name] for name in LINE_COLORS.values())
        formats = self._formats()
        self.text.clear()
        for line in self.shared.log_lines:
            self._write(line, formats)
        if self.follow.isChecked():
            self.text.moveCursor(QTextCursor.MoveOperation.End)

    def append(self, line: str) -> None:
        self._write(line, self._formats())
        if self.follow.isChecked():
            self.text.moveCursor(QTextCursor.MoveOperation.End)
            self.text.ensureCursorVisible()

    def set_profiling(self, on: bool) -> None:
        fn = self.shared.actions.get("profiling")
        folder = fn(on) if fn is not None else None
        self.profile.setText("Stop profiling" if on else "Activate profiling")
        self.profiling_note.setVisible(on)
        if on:
            self.profiling_note.setText(
                f"Profiling is on: every task writes a report to {folder}. Let the slow"
                " task run (or keep it running if it seems stuck), then stop profiling."
                " Reports of tasks still running are completed when they end.")
            self.shared.add_log(f"{_clock()}  Profiling on: reports go to {folder}")
        else:
            from .. import profiling
            n = len(profiling.reports(folder)) if folder else 0
            self.shared.add_log(f"{_clock()}  Profiling off: {n:,} report(s) in {folder}")

    def clear(self) -> None:
        self.shared.log_lines.clear()
        self.text.clear()

    def show_running(self) -> None:
        tasks = list(self.shared.tasks.values())
        self.running.setText("Running now: " + ", ".join(t.title for t in tasks)
                             if tasks else "Nothing running now.")

    def refresh(self) -> None:
        if tuple(colors()[name] for name in LINE_COLORS.values()) != self._painted_with:
            self.repaint_lines()  # the theme changed
        self.show_running()
