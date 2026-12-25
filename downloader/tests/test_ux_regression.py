"""UX N-20: Today of the new window at the 9 approved sizes, measured and
compared with the prototype v2.3.1 (design 30 §2.6, §4.4 and §14, PO 23-12 /
24-12).

At each size (tests/test_sizes.py SIZES), with the "What moved" card closed
and open, on a FICTITIOUS database (tools/ui_fake_data.py):

* three overflows measured separately: the window (larger than the space),
  the page (sideways scroll) and the inner table (sideways scroll): all 0;
* every P1 column of Sell opportunities (Decision, Item, Units, Price,
  Expected gold, Queue) visible at its full width; the font is not reduced;
* measured: the scroll needed to see the first "Queue" (the prototype's
  ``medir_scroll.js``), the first sell opportunity, the first priority
  action, the main risk and the sync stage;
* the clicks from Today for the daily operations.

``AF_UX_MEASURE_OUT=<file.json>`` writes the measurements (used for the PR and
docs/audit/desktop-ux-phase2/DEMO_TODAY.md)."""

from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)

from PySide6.QtCore import QEvent, QObject, QPoint, Qt  # noqa: E402
from PySide6.QtGui import QFontInfo  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QPushButton, QWidget  # noqa: E402

from auction_forever import buylist  # noqa: E402
from auction_forever.config import Config  # noqa: E402
from auction_forever.gui.core import Shared  # noqa: E402
from auction_forever.gui.page_today import QUEUE  # noqa: E402
from auction_forever.gui.shell import ShellWindow  # noqa: E402
from auction_forever.gui.ui.sync import ERROR, UNKNOWN, SyncModel  # noqa: E402
from auction_forever.prefs import Prefs  # noqa: E402
from test_shell import dispose, settled  # noqa: E402
from test_sizes import SIZES, at_size, themed  # noqa: E402

# Prototype v2.3.1, scenario "recent" (resultados/scroll_9_tamanos.txt, line 2;
# RESULTADOS_PRUEBAS_V2_3_1.md §3): px to scroll on Today before the first
# "Queue" is fully visible. Same keys as SIZES.
PROTOTYPE_QUEUE_SCROLL = {"1280x720@100": 0, "1280x720@125": 0, "1280x720@150": 100,
                          "1366x768@100": 0, "1366x768@125": 0, "1366x768@150": 68,
                          "1920x1080@100": 0, "1920x1080@125": 0, "1920x1080@150": 0}
# metricas_v2_3_1.json, task "3 Today → Queue → Sell queue": 2 steps at every size.
PROTOTYPE_QUEUE_STEPS = 2
P1 = ("decision", "name", "units", "price", "gold", "action")
MIN_FONT_PX = 10


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def listed():
    """Two of your auctions to fix (fictitious): the priority actions."""
    return [{"tone": "red", "advice": "Repost lower", "item_id": 14047, "suffix": "",
             "name": "Runecloth", "quantity": 20, "market_key": "pve_horde",
             "character": "Fictitious-Character", "cheaper_units": 40, "suggested": 560,
             "repost_net": 10_640},
            {"tone": "amber", "advice": "Priced low", "item_id": 12359, "suffix": "",
             "name": "Thorium Bar", "quantity": 10, "market_key": "pve_horde",
             "character": "Fictitious-Character", "undercut": "Cheapest", "suggested": 3600,
             "expected_net": 34_200}]


@pytest.fixture(scope="module")
def window(qapp, tmp_path_factory):
    import ui_fake_data
    tmp = tmp_path_factory.mktemp("today_sizes")
    end = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    ui_fake_data.build(tmp, 120, end)
    prefs = Prefs(tmp / "prefs.json")
    prefs.values[buylist.PREF_KEY] = True
    prefs.values["market"] = ui_fake_data.MARKET
    prefs.save()
    shared = Shared(tmp / "history.db", prefs, region=ui_fake_data.REGION)
    cfg = Config(client_id="id", client_secret="secret")
    shared.actions.update({"config": lambda: cfg, "save_config": lambda c: "",
                           "interval": lambda: 15, "progress": lambda: None})
    w = ShellWindow(shared)
    themed(w, "dark")   # the app's style sheet (its font sizes and paddings), as shipped
    w.show()
    settled(w)
    # the stage is set by the scenario, not read from the app's records
    w.sync_tracker.poll = lambda *a, **k: None
    w.sync_tracker.poll_async = lambda *a, **k: None
    yield w
    dispose(w)


def _bottom_in(scroll, widget: QWidget, y: int) -> int:
    return widget.mapTo(scroll.viewport(), QPoint(0, y)).y()


def need(scroll, widget: QWidget, top: int = 0, height: int | None = None) -> int | None:
    """px to scroll down before (part of) `widget` is wholly inside the page's
    viewport; None when it is not shown."""
    if widget is None or not widget.isVisibleTo(scroll):
        return None
    h = widget.height() if height is None else height
    return max(0, _bottom_in(scroll, widget, top + h) - scroll.viewport().height())


STALE_S = 30 * 3600     # the "stale data" scenario: market data 30 h old


def scenario(window, kind: str = "unknown") -> None:
    """The prototype's "recent": your auctions to fix and the best stage today
    without an addon receipt (D-06): written, load not confirmed ("unknown").
    "error": Data.lua could not be written (Recover first, review P2-5).
    "stale": as "unknown" with the market data 30 h old (Download first)."""
    m = SyncModel()
    m.stage, m.revision, m.written_at = UNKNOWN, 4, time.time() - 300
    if kind == "error":
        m.stage, m.error = ERROR, "The game holds the file."
    window.sync_tracker.observer.model = m
    window._sync_changed()
    window.shared.my_listed = listed()
    window.shared.my_auctions_changed.emit()


def measure(window, size: str, want: tuple[int, int], kind: str = "unknown") -> dict:
    window.go("today/today")
    settled(window)
    scenario(window, kind)
    for _ in range(6):
        QApplication.processEvents()
    page = window.current_page()
    if kind == "stale":
        page._data_time = time.time() - STALE_S
        page._fill()
        for _ in range(4):
            QApplication.processEvents()

    scroll = window.stack.scroll_of(page)
    scroll.verticalScrollBar().setValue(0)
    QApplication.processEvents()
    view = page.table.view
    rows = page.table.rows()
    first_queue = next((i for i, r in enumerate(rows) if r.get("action") == QUEUE), None)
    action_col = next(i for i, c in enumerate(page.table.cols) if c.key == "action")
    queue_need = sell_need = None
    if first_queue is not None:
        rect = view.visualRect(page.table.model.index(first_queue, action_col))
        queue_need = need(scroll, view.viewport(), rect.top(), rect.height())
        row0 = view.visualRect(page.table.model.index(0, 0))
        sell_need = need(scroll, view.viewport(), row0.top(), row0.height())
    visible = 0      # Sell rows wholly visible without scrolling (the page nor the table)
    for i in range(len(rows)):
        r = view.visualRect(page.table.model.index(i, 0))
        if r.bottom() <= view.viewport().height() and need(
                scroll, view.viewport(), r.top(), r.height()) == 0:
            visible += 1
    first_action = page.action_list.findChildren(QWidget, "ActionRow")
    inner = view.horizontalScrollBar().maximum()
    fit = page.fit
    p1 = {k: (not view.isColumnHidden(i), view.columnWidth(i), fit.natural_width(k))
          for i, c in enumerate(page.table.cols) if (k := c.key) in P1}
    return {
        "window_over": int(window.size().toTuple() != want
                           or window.width() > SIZES[size][0]),
        "page_hscroll": int(page.minimumSizeHint().width() > scroll.viewport().width()
                            or scroll.horizontalScrollBar().maximum() > 0),
        "table_hscroll": int(inner > 0),
        "p1_ok": all(shown and width >= natural for shown, width, natural in p1.values()),
        "hidden": fit.hidden(),
        "font_px": QFontInfo(view.font()).pixelSize(),
        "app_font_px": QFontInfo(QApplication.font()).pixelSize(),
        "page_font_px": QFontInfo(page.font()).pixelSize(),
        "queue_scroll": queue_need,
        "first_sell_scroll": sell_need,
        "sell_rows_visible": visible,
        "first_action_scroll": need(scroll, first_action[0]) if first_action else None,
        "risk_scroll": need(scroll, page.strip.risk),
        "sync_scroll": need(scroll, page.strip.chip),
        "sync_cut": int(page.strip.chip.width() < page.strip.chip.sizeHint().width()),
        "top_bar_sync": int(window.signal_sync.isVisible()
                            and window.signal_sync.width() >= window.signal_sync.sizeHint().width()),
        # the first priority action is also the strip's next safe action (0 px)
        "next_is_first_action": int(bool(page.action_list.order)
                                    and page.strip.key == page.action_list.order[0]
                                    and page.strip.button.isVisible()),
        "order": list(page.order),
        "first_action": page.action_list.order[0] if page.action_list.order else None,
        "header_lines": _lines(page.strip.next),
        "viewport": list(scroll.viewport().size().toTuple()),
    }


def _lines(label) -> int:
    """Text lines of a wrapped label (the header's next safe action)."""
    fm = label.fontMetrics()
    rect = fm.boundingRect(0, 0, max(1, label.contentsRect().width()), 10_000,
                           int(label.alignment()) | 0x1000, label.text())   # TextWordWrap
    return max(1, round(rect.height() / fm.lineSpacing()))


def test_today_at_the_nine_sizes(window):
    results: dict[str, dict] = {}
    for what_moved in ("open", "closed"):    # open: the first start; then "Got it"
        if what_moved == "closed":
            window.close_what_moved(False)
        assert window.what_moved.isVisible() == (what_moved == "open")
        for size, available in SIZES.items():
            want = at_size(window, available)
            m = measure(window, size, want)
            m["want"] = list(want)
            results[f"{size} {what_moved}"] = m
    out = os.environ.get("AF_UX_MEASURE_OUT")
    if out:     # written before the checks, so that a failing run is measured too
        Path(out).write_text(json.dumps({"prototype_queue_scroll": PROTOTYPE_QUEUE_SCROLL,
                                         "results": results}, indent=1), encoding="utf-8")
    for key, m in results.items():
        size, what_moved = key.split(" ")
        want = tuple(m["want"])
        if True:
            label = (size, what_moved, m)
            assert m["window_over"] == 0 and m["page_hscroll"] == 0, label
            assert m["table_hscroll"] == 0, label
            assert m["p1_ok"], label
            # no shrink: the table's text is not smaller than the page's or the
            # application's (a full run's earlier tests may leave the two apart)
            assert m["font_px"] >= max(m["app_font_px"], m["page_font_px"], MIN_FONT_PX), label
            assert m["queue_scroll"] is not None, label
            assert m["sell_rows_visible"] >= (3 if what_moved == "closed" else 1) or \
                m["queue_scroll"] > 0, label
            # the sync stage and the main risk without scrolling, never cut
            assert m["sync_scroll"] == 0 and m["risk_scroll"] == 0, label
            assert m["sync_cut"] == 0 and m["top_bar_sync"] == 1, label
            # below 1440 px of window width Sell opportunities comes first
            assert (m["order"][0] == "sell") == (want[0] < 1440), label
            assert m["next_is_first_action"] == 1, label
            # review P2-5: the first priority action is measured; it is the
            # header's next safe action (0 px, above); the card itself is at
            # 0 px where it is the first card (>= 1440 px), What moved closed
            assert m["first_action_scroll"] is not None, label
            if m["order"][0] == "actions" and what_moved == "closed":
                assert m["first_action_scroll"] == 0, label
            # no worse than the prototype at any size (it had no "What moved")
            assert m["queue_scroll"] <= PROTOTYPE_QUEUE_SCROLL[size], label
            if what_moved == "closed":
                assert m["queue_scroll"] == 0, label
    closed = [results[f"{s} closed"]["queue_scroll"] for s in SIZES]
    assert sum(1 for v in closed if v == 0) >= 7          # the prototype: 7 of 9 at 0


@pytest.mark.parametrize("kind", ["error", "stale"])
def test_today_error_and_stale_at_the_nine_sizes(window, kind):
    """Review P2-5: the Error stage (Recover first at every width, approved
    order) and stale market data, at the 9 sizes, What moved open and closed.
    Same overflow / P1 / font / sync / risk checks; the first priority action
    is the header's next safe action (0 px, its button shown) and, for Error,
    the Priority actions card is the first card. The first Queue's scroll is
    measured (N20_TODAY.md), not bounded: the approved order puts Recover above
    Sell opportunities."""
    results: dict[str, dict] = {}
    for what_moved in ("open", "closed"):
        if what_moved == "closed":
            window.close_what_moved(False)
        else:
            window.what_moved.show()        # as at the first start of the new window
        for size, available in SIZES.items():
            want = at_size(window, available)
            m = measure(window, size, want, kind)
            m["want"] = list(want)
            results[f"{size} {what_moved}"] = m
    out = os.environ.get("AF_UX_MEASURE_OUT")
    if out:
        path = Path(out)
        path.with_name(f"{path.stem}_{kind}{path.suffix}").write_text(
            json.dumps({"scenario": kind, "results": results}, indent=1), encoding="utf-8")
    first = "sync_recover" if kind == "error" else "download"
    for key, m in results.items():
        size, what_moved = key.split(" ")
        want = tuple(m["want"])
        label = (kind, size, what_moved, m)
        assert m["window_over"] == 0 and m["page_hscroll"] == 0, label
        assert m["table_hscroll"] == 0 and m["p1_ok"], label
        assert m["font_px"] >= max(m["app_font_px"], m["page_font_px"], MIN_FONT_PX), label
        assert m["sync_scroll"] == 0 and m["risk_scroll"] == 0, label
        assert m["sync_cut"] == 0 and m["top_bar_sync"] == 1, label
        assert m["first_action"] == first, label
        assert m["next_is_first_action"] == 1, label        # 0 px, in the header
        assert m["first_action_scroll"] is not None and m["queue_scroll"] is not None, label
        if kind == "error":
            assert m["order"][:2] == ["actions", "sell"], label
            if what_moved == "closed":
                assert m["first_action_scroll"] == 0, label
        else:
            assert (m["order"][0] == "sell") == (want[0] < 1440), label
            if what_moved == "closed":
                assert m["queue_scroll"] == 0, label
    window.close_what_moved(False)


class ClickCounter(QObject):
    """Counts the mouse clicks that reach the window (a press and a release of
    the left button), however Qt passes the event on to the parents."""

    def __init__(self):
        super().__init__()
        self.seen: set[tuple] = set()

    @property
    def n(self) -> int:
        return len(self.seen)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 - Qt name
        if (event.type() == QEvent.Type.MouseButtonRelease
                and event.button() == Qt.MouseButton.LeftButton):
            self.seen.add((event.timestamp(), event.globalPosition().toTuple()))
        return False


def click(widget: QWidget, pos: QPoint | None = None) -> None:
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                     pos if pos is not None else widget.rect().center())
    QApplication.processEvents()


def test_clicks_from_today_for_the_daily_operations(window, monkeypatch):
    """The clicks are counted (review P3-8): every step is a real mouse click
    sent through Qt (QTest) on the button the player uses, counted by an event
    filter on the application; the modal "Confirm" of Review sell list is
    replaced by a stub that counts as one click. D1 queue one row: the row's
    Queue button + the toast's "Open Sell queue" (the prototype's task 3: 2).
    D2 queue every row: Review sell list… + Confirm. D3 a repost: "Open in My
    auctions". D4 flips: "Open Flips ›". D5 the sync: "Open Data › Status"."""
    at_size(window, SIZES["1366x768@100"])
    window.go("today/today")
    settled(window)
    scenario(window)
    page = window.current_page()
    monkeypatch.setattr(page, "refresh", lambda: None)
    clicks: dict[str, int] = {}
    counter = ClickCounter()
    QApplication.instance().installEventFilter(counter)
    try:
        # D1: the Queue button drawn in the row, then the toast's link
        before = counter.n
        row = next(i for i, r in enumerate(page.table.rows()) if r.get("action") == QUEUE)
        action_col = next(i for i, c in enumerate(page.table.cols) if c.key == "action")
        view = page.table.view
        queued: list[int] = []
        page.queue_delegate.clicked.connect(queued.append)
        click(view.viewport(), view.visualRect(page.table.model.index(row, action_col)).center())
        assert queued == [row]
        assert window.toast.isVisible() and window.toast_go.text() == "Open Sell queue"
        click(window.toast_go)
        assert window.route == "sell/queue"
        clicks["D1 queue one row and see it in the Sell queue"] = counter.n - before
        # D2: Review sell list…, then Confirm (the stub of the modal dialog)
        window.go("today/today")
        settled(window)
        before = counter.n
        asked = []
        monkeypatch.setattr(page, "confirm", lambda plan, text: asked.append(1) or True)
        click(page.review_button)
        assert asked == [1]
        clicks["D2 queue every Sell row (review, confirm)"] = counter.n - before + len(asked)
        # D3, D4, D5: one button each, on Today
        for name, text, route in (("D3 fix an auction", "Open in My auctions", "sell/auctions"),
                                  ("D4 review flips", "Open Flips \u203a", "buy/flips"),
                                  ("D5 check the sync", "Open Data \u203a Status",
                                   "data/status")):
            window.go("today/today")
            settled(window)
            before = counter.n
            button = next(b for b in page.findChildren(QPushButton)
                          if b.text() == text and b.isVisibleTo(page))
            click(button)
            assert window.route == route, name
            clicks[name] = counter.n - before
    finally:
        QApplication.instance().removeEventFilter(counter)
    out = os.environ.get("AF_UX_MEASURE_OUT")
    if out:
        path = Path(out)
        path.with_name(f"{path.stem}_clicks{path.suffix}").write_text(
            json.dumps(clicks, indent=1), encoding="utf-8")
    assert clicks["D1 queue one row and see it in the Sell queue"] <= PROTOTYPE_QUEUE_STEPS
    assert clicks == {"D1 queue one row and see it in the Sell queue": 2,
                      "D2 queue every Sell row (review, confirm)": 2,
                      "D3 fix an auction": 1, "D4 review flips": 1,
                      "D5 check the sync": 1}, clicks
