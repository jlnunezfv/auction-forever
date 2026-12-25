"""Base of every page of the window."""

from __future__ import annotations

import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QToolButton, QVBoxLayout, QWidget

from .core import Shared


def split_subtitle(text: str) -> tuple[str, str]:
    """The first sentence of a page's subtitle, and the rest ("" if none)."""
    text = " ".join(text.split())
    i = text.find(". ")
    if i <= 0:
        return text, ""
    return text[:i + 1], text[i + 2:].strip()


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
        # The data status light (freshness.py): red, orange or green, with
        # what is going on in its tooltip. The window keeps it up to date.
        self.light = QLabel("", objectName="DataLight")
        self.light.setFixedSize(14, 14)
        self.light.setCursor(Qt.WhatsThisCursor)
        self.light_color = ""
        head.addWidget(self.light, 0, Qt.AlignVCenter)
        head.addSpacing(6)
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
            # One line under the title; the rest of the explanation is behind
            # "More" (2.0: the head says what the page is for, not how it works).
            short, more = split_subtitle(self.subtitle)
            line = QHBoxLayout()
            self.subtitle_label = QLabel(short, objectName="Muted")
            line.addWidget(self.subtitle_label)
            self.more_label = None
            if more:
                self.more_label = QLabel(more, objectName="Muted")
                self.more_label.setWordWrap(True)
                self.more_label.hide()
                self.more_button = QToolButton(text="More \u25b8", objectName="MoreButton")
                self.more_button.setAutoRaise(True)
                self.more_button.setCursor(Qt.PointingHandCursor)
                self.more_button.setToolTip("How this page works")
                self.more_button.clicked.connect(self._toggle_more)
                line.addWidget(self.more_button, 0, Qt.AlignTop)
            line.addStretch(1)
            self.layout_.addLayout(line)
            if self.more_label is not None:
                self.layout_.addWidget(self.more_label)

    def _toggle_more(self) -> None:
        shown = not self.more_label.isVisible()
        self.more_label.setVisible(shown)
        self.more_button.setText("Less \u25be" if shown else "More \u25b8")

    # Pages that read a lot load in the background (load_async): the
    # database is read in a thread and only the filling of the widgets runs
    # on the window's thread, so the window never freezes.
    def load_async(self, params, load, show, what: str = "", channel: str = "main",
                   on_error=None) -> None:
        """Run load(params) in a thread, then show(result) here. In each
        channel a newer call wins: the result of an older one is dropped.
        Different channels (the item and its analysis) load side by side.
        on_error(message), when given, is called if load raised."""
        tokens = self.__dict__.setdefault("_load_tokens", {})
        tokens[channel] = token = tokens.get(channel, 0) + 1
        pending = self.__dict__.setdefault("_load_pending", set())
        if not pending:
            self._load_since = time.time()
        pending.add(channel)
        self.loading.setText(f"Loading{' ' + what if what else ''}...")
        self.loading.show()
        # the region and market the load reads, taken now (table_context)
        stamp = (self.data.region, self.shared.ctx.market)

        def finish() -> bool:
            if tokens.get(channel) != token:
                return False
            pending.discard(channel)
            if not pending:
                self.loading.hide()
            return True

        def done(result):
            if finish():
                self.__dict__.setdefault("_load_shown", {})[channel] = params
                self.__dict__.setdefault("_load_stamp", {})[channel] = stamp
                show(result)

        def failed(message):
            if finish() and on_error is not None:
                on_error(message)

        self.shared.background(lambda: load(params), done, f"Loading {self.title}", failed,
                               pool=True)

    def loaded_params(self, channel: str = "main"):
        """The params of the load_async call whose result is shown (None
        before the first one): what the rows shown mean (market, filters...),
        the context of DataTable.set_rows (UX-015: a selection never crosses
        a change of it)."""
        return self.__dict__.get("_load_shown", {}).get(channel)

    def table_context(self, *extra, channel: str | None = "main",
                      every_market: bool = False):
        """The context of DataTable.set_rows (UX-015: a selection never
        crosses a change of it): always the region and the market, then
        `extra` (filters, character, budget...). With a channel, the region
        and market are those the shown load_async result of that channel was
        read with (None before the first one: nothing is kept); with
        channel=None (rows read now, in the GUI thread) the current ones.
        every_market: the rows are of every market (each row has its own),
        so a market switch does not change what they mean."""
        if channel is None:
            region, market = self.data.region, self.shared.ctx.market
        else:
            stamp = self.__dict__.get("_load_stamp", {}).get(channel)
            if stamp is None:
                return None
            region, market = stamp
        return (region, None if every_market else market, *extra)

    def loading_since(self) -> float | None:
        """When the page started reading its data, while it reads (else None)."""
        if self.__dict__.get("_load_pending"):
            return self.__dict__.get("_load_since")
        return None

    def set_light(self, color: str, tooltip: str) -> None:
        """Paint the data status light (colours of the theme)."""
        from .theme import colors

        c = colors()
        if (color, c.get(color)) != self.light_color:  # a new colour or theme
            self.light_color = (color, c.get(color))
            self.light.setStyleSheet(
                f"background: {c.get(color, c['muted'])}; border-radius: 7px;"
                f" border: 1px solid {c['border']};")
        if tooltip != self.light.toolTip():
            self.light.setToolTip(tooltip)

    def refresh(self) -> None:
        """Read the data again and show it."""

    def main_table(self):
        """The table Ctrl+E exports, if any."""
        return None

    def add(self, widget, stretch: int = 0):
        self.layout_.addWidget(widget, stretch)
        return widget
