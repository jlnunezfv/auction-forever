"""Ends a test's window now, not when the test run ends.

A MainWindow (or ShellWindow) that a fixture only closes stays alive until
the interpreter exits: its pages' signal connections keep it referenced.
Once the economic tests (#180-#186) build the full window of the UX line
(#178), the run then spends minutes at exit destroying every window left
(release candidate RC1). delete_window does what the app does when a window
goes (app.drop_page_loads, then delete): the page loads still running drop
their results, the window and its widgets are deleted at once."""

from __future__ import annotations

import shiboken6
from PySide6.QtWidgets import QApplication

from auction_forever.gui.app import drop_page_loads


def delete_window(window) -> None:
    if window is None or not shiboken6.isValid(window):
        return
    window.close()
    shared = getattr(window, "shared", None)
    heartbeat = getattr(shared, "heartbeat", None)
    if heartbeat is not None and shiboken6.isValid(heartbeat):
        heartbeat.stop()
    drop_page_loads(window)
    shiboken6.delete(window)
    QApplication.processEvents()
