"""Charts of the Gold page: balances over time (lines), income and expenses
per period (bars up and down with the net as a line) and a breakdown
(horizontal bars). One money axis each; hover shows the values."""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QToolTip, QWidget

from .. import fmt
from .theme import colors
from .widgets import _nice_max, short_money


def _small(widget) -> QFont:
    f = QFont(widget.font())
    f.setPointSizeF(max(7.0, widget.font().pointSizeF() - 1.5))
    return f


def _signed_money(v: float) -> str:
    return ("-" if v < 0 else "") + short_money(abs(v))


def _time_label(t: int, span: int, bucket: str = "") -> str:
    hourly = bucket == "hour" or (not bucket and span <= 3 * 86400)
    return datetime.fromtimestamp(t).strftime("%d %b %H:%M" if hourly else "%d %b")


class _TimeChart(QWidget):
    """Shared parts: plot area, money axis, time axis, empty message."""

    LEFT, TOP, RIGHT, BOTTOM = 70, 34, 16, 30

    def __init__(self, parent=None, height: int = 240):
        super().__init__(parent)
        self.setMinimumHeight(height)
        self.setMouseTracking(True)
        self.message = "No gold data for this period yet."
        self._hover: int | None = None

    def _area(self) -> QRectF:
        return QRectF(self.LEFT, self.TOP, max(10, self.width() - self.LEFT - self.RIGHT),
                      max(10, self.height() - self.TOP - self.BOTTOM))

    def _empty(self, p: QPainter) -> None:
        c = colors()
        p.setPen(QPen(QColor(c["muted"])))
        p.drawText(self.rect(), Qt.AlignCenter, self.message)

    def _grid(self, p: QPainter, area: QRectF, lo: float, hi: float, y_of) -> None:
        c = colors()
        grid = QPen(QColor(c["border"]))
        grid.setStyle(Qt.DotLine)
        p.setFont(_small(self))
        for i in range(5):
            v = lo + (hi - lo) * i / 4
            y = y_of(v)
            p.setPen(grid)
            p.drawLine(QPointF(area.left(), y), QPointF(area.right(), y))
            p.setPen(QPen(QColor(c["muted"])))
            p.drawText(QRectF(0, y - 8, area.left() - 6, 16), Qt.AlignRight | Qt.AlignVCenter,
                       _signed_money(v))

    def _time_axis(self, p: QPainter, area: QRectF, t0: int, t1: int, x_of, bucket="") -> None:
        c = colors()
        p.setPen(QPen(QColor(c["muted"])))
        p.setFont(_small(self))
        span = max(1, t1 - t0)
        for i in range(6):
            t = int(t0 + span * i / 5)
            x = x_of(t)
            p.drawText(QRectF(x - 50, area.bottom() + 6, 100, 16), Qt.AlignCenter,
                       _time_label(t, span, bucket))

    def _legend(self, p: QPainter, entries: list[tuple[str, str]]) -> None:
        c = colors()
        x = float(self.LEFT)
        y = 8.0
        p.setFont(self.font())
        for name, col in entries:
            w = p.fontMetrics().horizontalAdvance(name)
            if x + w + 40 > self.width() and x > self.LEFT:
                x, y = float(self.LEFT), y + 18
            p.fillRect(QRectF(x, y + 3, 12, 12), QColor(col))
            p.setPen(QPen(QColor(c["text"])))
            p.drawText(QRectF(x + 16, y, w + 4, 18), Qt.AlignLeft | Qt.AlignVCenter, name)
            x += w + 32

    def leaveEvent(self, _event):
        self._hover = None
        self.update()


class BalanceChart(_TimeChart):
    """The gold of each character (and their Total, drawn thicker) over time."""

    def __init__(self, parent=None):
        super().__init__(parent, 260)
        self.lines: list[tuple[str, list[tuple[int, float]]]] = []

    def set_data(self, lines, message: str = "") -> None:
        self.lines = [(n, pts) for n, pts in lines if pts]
        self.message = message or self.message
        self._hover = None
        self.update()

    def _times(self) -> list[int]:
        return sorted({t for _n, pts in self.lines for t, _v in pts})

    def _colors(self) -> list[str]:
        c = colors()
        out, k = [], 0
        for name, _pts in self.lines:
            if name == "Total":
                out.append(c["text"])
            else:
                out.append(c["series"][k % len(c["series"])])
                k += 1
        return out

    def paintEvent(self, _event):
        c = colors()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(c["base"]))
        times = self._times()
        if not times:
            self._empty(p)
            return
        area = self._area()
        t0, t1 = times[0], max(times[-1], times[0] + 1)
        values = [v for _n, pts in self.lines for _t, v in pts]
        hi = _nice_max(max(max(values), 1) * 1.05)
        lo = 0.0

        def x_of(t):
            return area.left() + (t - t0) / (t1 - t0) * area.width()

        def y_of(v):
            return area.bottom() - (v - lo) / (hi - lo) * area.height()

        self._grid(p, area, lo, hi, y_of)
        self._time_axis(p, area, t0, t1, x_of)
        cols = self._colors()
        for (name, pts), col in zip(self.lines, cols):
            pen = QPen(QColor(col), 3 if name == "Total" else 2)
            if name == "Total":
                pen.setStyle(Qt.DashLine)
            p.setPen(pen)
            path = QPainterPath()
            path.moveTo(x_of(pts[0][0]), y_of(pts[0][1]))
            for t, v in pts[1:]:
                path.lineTo(x_of(t), y_of(v))
            p.drawPath(path)
        if self._hover is not None:
            x = x_of(self._hover)
            p.setPen(QPen(QColor(c["muted"]), 1, Qt.DashLine))
            p.drawLine(QPointF(x, area.top()), QPointF(x, area.bottom()))
            for (_name, pts), col in zip(self.lines, cols):
                v = dict(pts).get(self._hover)
                if v is not None:
                    p.setPen(QPen(QColor(c["base"]), 2))
                    p.setBrush(QColor(col))
                    p.drawEllipse(QPointF(x, y_of(v)), 4.5, 4.5)
        self._legend(p, [(n, col) for (n, _pts), col in zip(self.lines, cols)])
        p.end()

    def mouseMoveEvent(self, event):
        times = self._times()
        if not times:
            return
        area = self._area()
        t0, t1 = times[0], max(times[-1], times[0] + 1)
        t = t0 + (event.position().x() - area.left()) / area.width() * (t1 - t0)
        nearest = min(times, key=lambda x: abs(x - t))
        self._hover = nearest
        lines = [fmt.time_text(nearest)]
        for name, pts in self.lines:
            v = dict(pts).get(nearest)
            if v is not None:
                lines.append(f"{name}: {fmt.format_money(int(v))}")
        QToolTip.showText(event.globalPosition().toPoint(), "\n".join(lines), self)
        self.update()


class FlowChart(_TimeChart):
    """Income (bars up), expenses (bars down) and the net (line) per period."""

    def __init__(self, parent=None):
        super().__init__(parent, 220)
        self.buckets: list[dict] = []
        self.bucket = "day"

    def set_data(self, buckets: list[dict], bucket: str = "day", message: str = "") -> None:
        self.buckets = list(buckets)
        self.bucket = bucket
        self.message = message or self.message
        self._hover = None
        self.update()

    def _has_data(self) -> bool:
        return any(b["income"] or b["expense"] for b in self.buckets)

    def _geometry(self):
        area = self._area()
        n = max(1, len(self.buckets))
        slot = area.width() / n
        return area, slot

    def paintEvent(self, _event):
        c = colors()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(c["base"]))
        if not self.buckets or not self._has_data():
            self._empty(p)
            return
        area, slot = self._geometry()
        # symmetric around 0 so that 0 is a grid line
        top = max(max(b["income"] for b in self.buckets),
                  max(b["expense"] for b in self.buckets), 1)
        hi = _nice_max(top * 1.05)
        lo = -hi

        def y_of(v):
            return area.bottom() - (v - lo) / (hi - lo) * area.height()

        self._grid(p, area, lo, hi, y_of)
        t0 = self.buckets[0]["at"]
        t1 = self.buckets[-1]["at"]

        def x_of(t):
            if t1 == t0:
                return area.left() + slot / 2
            return area.left() + slot / 2 + (t - t0) / (t1 - t0) * (area.width() - slot)

        self._time_axis(p, area, t0, t1, x_of, self.bucket)
        zero = y_of(0)
        width = max(1.0, slot - 2)  # a 2 px gap between bars
        income, expense = QColor(c["series"][0]), QColor(c["series"][1])
        for i, b in enumerate(self.buckets):
            x = area.left() + i * slot + (slot - width) / 2
            if b["income"]:
                y = y_of(b["income"])
                p.fillRect(QRectF(x, y, width, zero - y - 1), income)
            if b["expense"]:
                y = y_of(-b["expense"])
                p.fillRect(QRectF(x, zero + 1, width, y - zero - 1), expense)
        p.setPen(QPen(QColor(c["muted"]), 1))
        p.drawLine(QPointF(area.left(), zero), QPointF(area.right(), zero))
        pen = QPen(QColor(c["text"]), 2)
        p.setPen(pen)
        path = QPainterPath()
        for i, b in enumerate(self.buckets):
            x = area.left() + (i + 0.5) * slot
            y = y_of(b["net"])
            if i == 0:
                path.moveTo(x, y)
            else:
                path.lineTo(x, y)
        p.drawPath(path)
        if self._hover is not None:
            x = area.left() + self._hover * slot
            p.setPen(QPen(QColor(c["muted"]), 1, Qt.DashLine))
            p.drawRect(QRectF(x, area.top(), slot, area.height()))
        self._legend(p, [("Earned", c["series"][0]), ("Spent", c["series"][1]),
                         ("Net", c["text"])])
        p.end()

    def mouseMoveEvent(self, event):
        if not self.buckets:
            return
        area, slot = self._geometry()
        i = int((event.position().x() - area.left()) // slot)
        if not 0 <= i < len(self.buckets):
            return
        self._hover = i
        b = self.buckets[i]
        label = fmt.time_text(b["at"]) if self.bucket == "hour" else \
            datetime.fromtimestamp(b["at"]).strftime(
                "Week of %d %b %Y" if self.bucket == "week" else "%a %d %b %Y")
        text = (f"{label}\nEarned: {fmt.format_money(b['income'])}\n"
                f"Spent: {fmt.format_money(b['expense'])}\nNet: {fmt.format_money(b['net'])}")
        QToolTip.showText(event.globalPosition().toPoint(), text, self)
        self.update()


class BarList(QWidget):
    """Horizontal bars with a label and the value, largest first."""

    ROW = 22

    def __init__(self, title: str, color_index: int = 0, parent=None):
        super().__init__(parent)
        self.title = title
        self.color_index = color_index
        self.rows: list[tuple[str, float, str]] = []
        self.setMouseTracking(True)
        self.setMinimumHeight(120)

    def set_rows(self, rows: list[tuple[str, float, str]]) -> None:
        """rows: (label, value, tooltip); values >= 0."""
        self.rows = [r for r in rows if r[1] > 0]
        self.setMinimumHeight(40 + self.ROW * max(3, len(self.rows)))
        self.update()

    def paintEvent(self, _event):
        c = colors()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(c["base"]))
        p.setPen(QPen(QColor(c["text"])))
        bold = QFont(self.font())
        bold.setBold(True)
        p.setFont(bold)
        p.drawText(QRectF(10, 4, self.width() - 20, 22), Qt.AlignLeft | Qt.AlignVCenter,
                   self.title)
        p.setFont(self.font())
        if not self.rows:
            p.setPen(QPen(QColor(c["muted"])))
            p.drawText(QRectF(10, 30, self.width() - 20, 22), Qt.AlignLeft, "Nothing in this"
                       " period.")
            return
        label_w = min(230, self.width() * 0.4)
        value_w = 110
        bar_w = max(10, self.width() - label_w - value_w - 30)
        top = max(r[1] for r in self.rows)
        col = QColor(c["series"][self.color_index % len(c["series"])])
        for i, (name, value, _tip) in enumerate(self.rows):
            y = 30 + i * self.ROW
            p.setPen(QPen(QColor(c["text"])))
            p.drawText(QRectF(10, y, label_w - 14, self.ROW), Qt.AlignRight | Qt.AlignVCenter,
                       p.fontMetrics().elidedText(name, Qt.ElideRight, int(label_w - 14)))
            w = max(2.0, value / top * bar_w)
            path = QPainterPath()
            path.addRoundedRect(QRectF(label_w + 4, y + 4, w, self.ROW - 8), 4, 4)
            p.fillPath(path, col)
            p.setPen(QPen(QColor(c["muted"])))
            p.drawText(QRectF(label_w + 10 + w, y, value_w, self.ROW),
                       Qt.AlignLeft | Qt.AlignVCenter, short_money(value))

    def mouseMoveEvent(self, event):
        i = int((event.position().y() - 30) // self.ROW)
        if 0 <= i < len(self.rows):
            QToolTip.showText(event.globalPosition().toPoint(), self.rows[i][2], self)
