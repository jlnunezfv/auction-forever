"""UX N-13: window sizes and width rules of the new window (plan 25 §3.2,
gui/fit.py, gui/shell.py).

* the window fits the 9 available spaces of §3.2 (853x432 ... 1920x1032);
  setMinimumSize at most 840x400; the classic window keeps its own minimum;
* Today, Flips and Sell queue never scroll sideways; every page scrolls
  vertically instead of forcing the window's height;
* every destination is visible (sidebar, rail or the ☰ overlay); the sub
  page tabs are never elided: the ones that do not fit are in "⋯";
* header buttons that do not fit fold into "⋯" and still work;
* dialogs never exceed the inner area and keep their buttons visible;
* the first window takes 90 % of the available space; a saved geometry
  that does not fit is moved inside.

Offscreen, fictitious data only (tmp_path). The real dialogs at the 9 sizes,
with the theme, are measured by tests/test_ui_matrix.py (--shell new)."""

from __future__ import annotations

import os
import re

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)

from PySide6.QtCore import QPoint, QRect, QSize, Qt  # noqa: E402
from PySide6.QtWidgets import (QAbstractButton, QApplication, QDialog,  # noqa: E402
                               QDialogButtonBox, QHBoxLayout, QLabel, QMessageBox,
                               QPushButton, QScrollArea, QStackedWidget, QTabBar,
                               QTextEdit, QVBoxLayout, QWidget)

from auction_forever.gui import fit, host, nav, shell  # noqa: E402
from auction_forever.gui.main_window import MainWindow  # noqa: E402
from test_shell import build, dispose, settled  # noqa: E402

# The 9 available spaces of plan §3.2 (physical / scaling - 48 px taskbar).
SIZES = {"1280x720@100": (1280, 672), "1280x720@125": (1024, 528),
         "1280x720@150": (853, 432), "1366x768@100": (1366, 720),
         "1366x768@125": (1093, 566), "1366x768@150": (911, 464),
         "1920x1080@100": (1920, 1032), "1920x1080@125": (1536, 816),
         "1920x1080@150": (1280, 672)}
KEY_ROUTES = ("today/today", "buy/flips", "buy/flips#vendor",
              "buy/flips#between-auction-houses", "sell/queue")


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path):
    w = build(tmp_path)
    w.show()
    settled(w)
    yield w
    dispose(w)


def at_size(window, available: tuple[int, int]) -> tuple[int, int]:
    """The window asked for an available space minus the frame (as Windows does)."""
    aw, ah = available
    window.area_override = (QRect(0, 0, aw, ah), fit.FRAME)
    want = (aw - fit.FRAME[0], ah - fit.FRAME[1])
    window.move(fit.FRAME[0] // 2, fit.FRAME[1] - fit.FRAME[0] // 2)
    window.resize(*want)
    for _ in range(5):
        QApplication.processEvents()
    return want


def destinations_visible(window) -> tuple[int, int]:
    """(shown, all) destinations in the sidebar, the ☰ overlay opened if needed."""
    opened = False
    if window._side_mode == "overlay" and not window._overlay_open:
        window.toggle_sidebar()
        opened = True
    for _ in range(3):
        QApplication.processEvents()
    nav_list = window.nav
    rows = [nav_list.item(i) for i in range(nav_list.count())
            if not nav_list.item(i).isHidden() and nav_list.item(i).data(Qt.UserRole)]
    view = nav_list.viewport().rect()
    shown = sum(view.contains(nav_list.visualItemRect(i)) for i in rows) \
        if window.sidebar.isVisible() else 0
    if opened:
        window._close_overlay()
    return shown, len(rows)


# == the window ==================================================================================
def test_text_is_measured_with_a_real_font(qapp):
    """The width rules below measure text: offscreen on Windows Qt has no font
    unless tests/conftest.py points it at the system's (tools/offscreen_fonts.py),
    and then every character is a box one em wide (about 1.5-2x real text)."""
    import offscreen_fonts
    assert offscreen_fonts.real_text(), QApplication.font().family()
    if offscreen_fonts.needed():
        from PySide6.QtGui import QFontInfo
        assert QFontInfo(QApplication.font()).family() == offscreen_fonts.WINDOWS_FAMILY


def test_minimum_size_fits_the_smallest_approved_space():
    assert fit.MIN_WINDOW.width() <= 840 and fit.MIN_WINDOW.height() <= 400
    assert fit.MIN_WINDOW.width() + fit.FRAME[0] <= fit.SMALLEST_AVAILABLE.width()
    assert fit.MIN_WINDOW.height() + fit.FRAME[1] <= fit.SMALLEST_AVAILABLE.height()
    assert min(SIZES.values()) == (853, 432)


def test_window_fits_the_nine_sizes_without_sideways_scroll(window):
    window.set_dev_tools(True)
    assert window.minimumSize() == fit.MIN_WINDOW
    for size, available in SIZES.items():
        want = at_size(window, available)
        assert window.size().toTuple() == want, size
        expect = "overlay" if want[0] < 960 else "rail" if want[0] < 1440 else "expanded"
        assert window._side_mode == expect, size
        shown, every = destinations_visible(window)
        assert shown == every == 10, (size, shown)
        for route in KEY_ROUTES:
            window.go(route)
            settled(window)
            QApplication.processEvents()
            page = window.current_page()
            scroll = window.stack.scroll_of(page)
            assert scroll.horizontalScrollBarPolicy() == Qt.ScrollBarAlwaysOff, route
            assert page.minimumSizeHint().width() <= scroll.viewport().width(), (size, route)
            assert page.width() <= scroll.viewport().width(), (size, route)
        # a tall page scrolls inside; it does not force the window
        window.go("results/gold")
        settled(window)
        assert window.size().toTuple() == want, size


def test_top_bar_sync_chip_keeps_its_whole_text_at_the_nine_sizes(window):
    """Integration of N-12 and N-13: the top bar fits at every size of §3.2 and
    the sync chip (plan 25 §3.4: the same text as Data › Status) is never cut;
    the in-game signal, the switch's long text and the data age give way first."""
    from auction_forever.gui.ui.sync import SAVED

    window.sync_tracker.model.stage = SAVED       # the longest text of the chip
    window.sync_tracker.model.prices_only = False
    window._sync_changed()
    chip = window.signal_sync
    assert chip.text().endswith("Saved in the app \u00b7 not written yet")
    for size, available in sorted(SIZES.items(), key=lambda kv: kv[1]):
        want = at_size(window, available)
        layout = window.top_bar.layout()
        assert layout.minimumSize().width() <= want[0], size
        assert chip.isVisible() and chip.width() >= chip.sizeHint().width(), size
        for w in (window.signal_data, window.signal_ingame, window.shell_switch):
            assert not w.isVisible() or w.width() >= w.sizeHint().width(), (size, w.text())
    # the widest space: every signal and the long text of the switch are back
    assert window.signal_data.isVisible() and window.signal_ingame.isVisible()
    assert window.shell_switch.text() == host.SWITCH_TEXT[host.CLASSIC]
    assert window.search.minimumWidth() == shell.SEARCH_MIN
    # wider texts (other fonts, as on the Linux CI runner): the search box narrows
    # last, the switch stays (the classic interface one click away)
    want = at_size(window, SIZES["1280x720@150"])
    layout = window.top_bar.layout()
    over = (layout.minimumSize().width() - window.search.minimumWidth() + shell.SEARCH_MIN
            - want[0])                    # what is missing with the whole search box
    chip.setMinimumWidth(chip.sizeHint().width() + max(0, 40 - over))
    want = at_size(window, (want[0] + fit.FRAME[0] + 1, SIZES["1280x720@150"][1]))
    want = at_size(window, SIZES["1280x720@150"])
    assert window.top_bar.layout().minimumSize().width() <= want[0]
    assert shell.SEARCH_MIN_NARROW <= window.search.minimumWidth() < shell.SEARCH_MIN
    assert window.shell_switch.isVisible() and not window.signal_data.isVisible()
    assert chip.width() >= chip.sizeHint().width()


def chip_variants(window, monkeypatch):
    """Every text the sync chip can show: each stage, plain and simulated
    ("Simulated · " in front). Yields after setting each one."""
    from auction_forever.gui.ui.sync import STAGES

    monkeypatch.setattr(shell, "simulation_available", lambda _prefs: True)
    tracker = window.sync_tracker
    model = tracker.model
    for simulated in ("", "Saved, not written"):
        for stage in STAGES:
            model.stage = stage
            model.prices_only = False
            tracker.simulation = simulated
            window._sync_changed()
            for _ in range(10):
                QApplication.processEvents()     # the top bar laid out again
            yield stage, simulated
    tracker.simulation = ""
    window._sync_changed()


def test_top_bar_fits_with_the_widest_chip_text_of_every_stage(window, monkeypatch):
    """P3-1 of the integration review: the widest text depends on the font
    (SAVED or UNKNOWN), so every stage is measured, plain and simulated."""
    chip = window.signal_sync
    widths = {}
    for stage, simulated in chip_variants(window, monkeypatch):
        widths[(stage, simulated)] = chip.sizeHint().width()
    widest = max(widths, key=lambda k: widths[k])
    assert widest[1], widths                       # a simulated text is the widest
    for size, available in sorted(SIZES.items(), key=lambda kv: kv[1]):
        want = at_size(window, available)
        for stage, simulated in chip_variants(window, monkeypatch):
            label = (size, stage, simulated)
            assert window.top_bar.layout().minimumSize().width() <= want[0], label
            assert window.top_bar_over <= 0, label
            assert chip.isVisible() and chip.width() >= chip.sizeHint().width(), label


def test_top_bar_with_a_wider_font_keeps_the_chip_whole(window, monkeypatch, caplog):
    """P2-2 of the integration review: past the search box the market chip
    moves into More ☰ (its first entry opens the same setting); the sync chip
    keeps its whole text. Wider fonts are simulated by a larger top bar font
    and by a wider chip."""
    chip, market = window.signal_sync, window.market_chip
    variants = chip_variants(window, monkeypatch)
    next(variants)                                  # the first stage, plain
    want = at_size(window, SIZES["1280x720@150"])
    font = window.top_bar.font()
    font.setPointSizeF(font.pointSizeF() * 1.25)    # about Segoe UI at a real 150 %
    for w in [window.top_bar] + window.top_bar.findChildren(QWidget):
        w.setFont(font)
    window._fit_top_bar()
    assert window.top_bar_over <= 0
    assert chip.width() >= chip.sizeHint().width()
    assert window.shell_switch.isVisible()
    # wider still: the search box is not enough, the market chip goes to More ☰
    layout = window.top_bar.layout()
    over_now = layout.minimumSize().width() - want[0]
    room = (window.search.minimumWidth() - shell.SEARCH_MIN_NARROW) - over_now
    chip.setMinimumWidth(chip.sizeHint().width() + room + 10)
    window._fit_top_bar()
    assert window.top_bar_over <= 0
    assert window.search.minimumWidth() == shell.SEARCH_MIN_NARROW
    assert not market.isVisible() and window.market_action.isVisible()
    assert window.market_action.text() == f"Auction house shown: {market.text()}"
    assert window.more_button.menu().actions()[0] is window.market_action
    assert chip.width() >= chip.minimumWidth()
    # nothing left to give way: logged once (the CI log shows it)
    caplog.clear()
    chip.setMinimumWidth(want[0])
    window._fit_top_bar()
    window._fit_top_bar()
    assert window.top_bar_over > 0
    assert [r.levelname for r in caplog.records if "top bar" in r.getMessage()] == ["WARNING"]
    # the widest window: everything is back
    chip.setMinimumWidth(0)
    at_size(window, SIZES["1920x1080@100"])
    assert market.isVisible() and not window.market_action.isVisible()
    assert window.signal_data.isVisible() and window.signal_ingame.isVisible()
    assert window.search.minimumWidth() == shell.SEARCH_MIN
    for _ in variants:
        pass


def test_top_bar_refresh_changes_nothing_that_did_not_change(window):
    """P3-4 of the integration review: a refresh of the signals at the same
    size shows, hides and renames nothing."""
    from PySide6.QtCore import QEvent, QObject

    at_size(window, SIZES["1280x720@150"])
    events: list[tuple[str, int]] = []

    class Spy(QObject):
        def eventFilter(self, obj, event):  # noqa: N802 - Qt name
            if event.type() in (QEvent.Type.Show, QEvent.Type.Hide):
                events.append((obj.objectName() or type(obj).__name__, int(event.type())))
            return False

    spy = Spy()
    watched = (window.signal_data, window.signal_ingame, window.market_chip,
               window.shell_switch, window.signal_sync)
    for w in watched:
        w.installEventFilter(spy)
    texts = [w.text() for w in watched]
    minimum = window.search.minimumWidth()
    for _ in range(3):
        window._update_signals()
        window._sync_changed()
        QApplication.processEvents()
    assert events == []
    assert [w.text() for w in watched] == texts and window.search.minimumWidth() == minimum
    for w in watched:
        w.removeEventFilter(spy)


@pytest.mark.parametrize("scale", [1.0, 1.15])
@pytest.mark.parametrize("route", ["results/trades", "results/profit", "sell/inventory",
                                   "today/today", "buy/flips"])
def test_page_keeps_its_height_under_what_moved_and_the_band(window, route, scale):
    """P2-1 of the integration review: at 853x432 the "What moved" card, the
    D-04 band and the host bar left 68 px of Results › Trades. The page keeps
    at least shell.PAGE_MIN_HEIGHT (150 px): the card is one line of text and
    links (compact, PO 24-12: never hidden before it is closed); also with
    15 % wider fonts."""
    from auction_forever.gui import shortcuts as sc

    assert window.what_moved.isVisibleTo(window)          # the first use of the layout
    if scale != 1.0:
        font = window.font()
        font.setPointSizeF(font.pointSizeF() * scale)
        window.setFont(font)
    at_size(window, SIZES["1280x720@150"])
    window.go(route)
    settled(window)
    for _ in range(5):
        QApplication.processEvents()
    assert window.stack.height() >= shell.PAGE_MIN_HEIGHT, (
        route, window.stack.height(), window.what_moved.isVisible(),
        window.what_moved.height(), window.panel_area.height(),
        window.hostbar_holder.height())
    assert window.what_moved.isVisible()                  # compact, not hidden
    assert not window.shared.prefs[sc.WHAT_MOVED_PREF]
    # the whole list again in a taller window
    at_size(window, SIZES["1920x1080@100"])
    for _ in range(5):
        QApplication.processEvents()
    assert window.what_moved.isVisible()
    assert window.what_moved_text.isVisible() and not window.what_moved_short.isVisible()
    assert window.stack.height() >= shell.PAGE_MIN_HEIGHT


def test_every_page_is_in_a_vertical_scroll_area(window):
    stack = window.stack
    assert isinstance(stack, fit.PageStack)
    for key, page in window.pages.items():
        scroll = stack.scroll_of(page)
        assert isinstance(scroll, fit.PageScroll) and scroll.widget() is page, key
        assert scroll.verticalScrollBarPolicy() == Qt.ScrollBarAsNeeded
        wide = key not in fit.NO_HSCROLL
        assert (scroll.horizontalScrollBarPolicy() == Qt.ScrollBarAsNeeded) is wide, key
    window.go("sell/queue")
    assert stack.currentWidget() is window.pages["sellqueue"] is window.current_page()
    assert stack.indexOf(window.pages["sellqueue"]) == stack.indexOf(
        stack.scroll_of(window.pages["sellqueue"]))


def test_classic_window_is_unchanged(qapp, tmp_path):
    w = build(tmp_path, MainWindow)
    try:
        assert type(w.stack) is QStackedWidget
        for page in w.pages.values():
            assert page.parentWidget() is w.stack
            label = getattr(page, "subtitle_label", None)
            if label is not None:
                assert not label.wordWrap()
            assert page.layout_.contentsMargins().left() == 20
        assert w.minimumSize() == QSize(0, 0)   # its minimum comes from its pages, as in N-00
        assert w.minimumSizeHint().width() > 1000
    finally:
        dispose(w)


# == the first window and a saved geometry ========================================================
def test_first_window_takes_ninety_percent_of_the_available_space():
    area = QRect(0, 0, 1366, 720)
    r = fit.place(area, None)
    assert r.width() + fit.FRAME[0] == round(1366 * 0.9)
    assert r.height() + fit.FRAME[1] == round(720 * 0.9)
    outer = r.adjusted(-8, -31, 8, 8)
    assert area.contains(outer)
    assert abs(outer.center().x() - area.center().x()) <= 1


@pytest.mark.parametrize("saved", [QRect(3000, 2000, 1400, 905),   # another monitor
                                   QRect(100, 80, 1904, 993),      # larger: another scaling
                                   QRect(-500, -300, 900, 500)])   # partly off the screen
def test_saved_geometry_that_does_not_fit_is_moved_inside(saved):
    area = QRect(0, 0, 911, 464)
    r = fit.place(area, saved)
    outer = r.adjusted(-8, -31, 8, 8)
    assert area.contains(outer), (saved, r)
    assert r.width() <= min(saved.width(), 911 - 16) and r.height() <= 464 - 39


def test_saved_geometry_that_fits_is_kept():
    saved = QRect(200, 150, 1000, 600)
    assert fit.place(QRect(0, 0, 1920, 1032), saved) == saved


def test_window_relocates_a_saved_geometry(window):
    window.area_override = (QRect(0, 0, 1093, 566), fit.FRAME)
    window.setGeometry(2500, 1800, 1400, 905)
    window.place_window(saved=True)
    outer = window.geometry().adjusted(-8, -31, 8, 8)
    assert QRect(0, 0, 1093, 566).contains(outer)


# == sub page tabs, header buttons =============================================================
def test_sub_page_tabs_are_never_cut_the_rest_go_to_more(window):
    window.go("help/shortcuts")
    bar, more = window.subnav, window.subnav_more
    assert bar.elideMode() == Qt.ElideNone and not bar.usesScrollButtons()
    hidden = fit.fit_tabs(bar, more, 260)
    current = bar.currentIndex()
    assert bar.tabData(current) == "help/shortcuts" and bar.isTabVisible(current)
    assert hidden and more.isVisibleTo(window)
    shown = [i for i in range(bar.count()) if bar.isTabVisible(i)]
    assert sorted(shown + hidden) == list(range(bar.count()))
    assert [a.text() for a in more.menu().actions()] == [bar.tabText(i) for i in hidden]
    widths = bar.tab_widths()
    assert sum(widths[i] for i in shown) + more.sizeHint().width() <= 260
    # choosing a sub page in "⋯" opens it
    target = hidden[0]
    route = bar.tabData(target)
    more.menu().actions()[0].trigger()
    assert window.route == route
    # wide enough: every tab, no "⋯"
    assert fit.fit_tabs(bar, more, 5000) == [] and not more.isVisibleTo(window)
    assert all(bar.isTabVisible(i) for i in range(bar.count()))


def test_header_buttons_fold_into_more_and_still_work(qapp):
    page = QWidget()
    layout = QVBoxLayout(page)
    head = QHBoxLayout()
    page.head_right = QHBoxLayout()
    head.addWidget(QLabel("A page title"))
    head.addLayout(page.head_right)
    layout.addLayout(head)
    clicked = []
    buttons = []
    for name in ("First action", "Second action", "Third action"):
        b = QPushButton(name)
        b.clicked.connect(lambda _c=False, n=name: clicked.append(n))
        page.head_right.addWidget(b)
        buttons.append(b)
    buttons[2].setEnabled(False)
    fold = fit.HeadFold(page)
    page.show()
    full = page.minimumSizeHint().width()
    fold.fit(full)
    assert fold.folded == [] and not fold.more.isVisible()
    fold.fit(full - 60)
    assert fold.folded and fold.folded[-1] is buttons[2] and fold.more.isVisible()
    assert page.minimumSizeHint().width() <= full - 60
    fold.more.menu().aboutToShow.emit()
    actions = {a.text(): a for a in fold.more.menu().actions()}
    assert set(actions) == {b.text() for b in fold.folded}
    assert not actions["Third action"].isEnabled()      # as its button
    if "Second action" in actions:
        actions["Second action"].trigger()
        assert clicked == ["Second action"]
    fold.fit(full)                                       # room again: all back
    assert fold.folded == [] and all(b.isVisible() for b in buttons)
    page.close()


def test_hosted_settings_page_folds_its_buttons_at_the_smallest_size(window):
    at_size(window, (853, 432))
    window.go("settings/essentials")
    settled(window)
    QApplication.processEvents()
    scroll = window.stack.scroll_of(window.pages["settings"])
    assert scroll.fold.folded, "the header buttons of Settings do not fit 837 px"
    assert window.pages["settings"].minimumSizeHint().width() <= scroll.viewport().width()
    at_size(window, (1920, 1032))
    window.go("settings/essentials")
    QApplication.processEvents()
    assert scroll.fold.folded == []


def themed(window, mode: str = "light") -> None:
    """The theme's style sheet on the window (its paddings change the
    sidebar's rows), not on the app: restyling every widget the earlier tests
    left takes minutes."""
    from auction_forever.gui import theme

    window.setStyleSheet(theme.stylesheet(theme.DARK if theme.is_dark(mode) else theme.LIGHT))


def test_every_destination_is_visible_after_the_rail_with_the_theme(qapp, tmp_path):
    """Run 51316051186 (Windows, 1920x1080 at 125 %): 9 of 10 destinations in
    the sidebar after the rail of the smaller sizes. The rail hides the "APP"
    header, and the sidebar's height was measured before the header came
    back: the sync tiles stayed and cut the last row."""
    w = build(tmp_path)
    themed(w)
    try:
        w.show()
        settled(w)
        w.set_dev_tools(True)
        for size in ("1280x720@125", "1366x768@125", "1920x1080@125", "1366x768@100",
                     "1920x1080@125", "1920x1080@100", "1280x720@150", "1920x1080@125"):
            at_size(w, SIZES[size])
            assert destinations_visible(w) == (10, 10), (size, w._side_mode)
            nav_list = w.nav
            rows = [nav_list.item(i) for i in range(nav_list.count())
                    if not nav_list.item(i).isHidden()]
            assert nav_list.verticalScrollBar().maximum() == 0 or not w.sidebar.isVisible(), size
            assert all(nav_list.viewport().rect().contains(nav_list.visualItemRect(i))
                       for i in rows) or not w.sidebar.isVisible(), size
    finally:
        dispose(w)


# Pages that scrolled sideways at 853x432 ... 1093x566 (run 51316051186): their
# filter rows (Crafting, Gold ledger, Maintenance) and the formulas of the Help texts.
WIDE_ROUTES = ("craft/list", "craft/recipes", "craft/shuffle", "results/gold",
               "data/maintenance", "help/formulas", "help/start", "help/workflow",
               "help/releases", "help/shortcuts")


def sideways(page) -> list[tuple[str, int]]:
    """The scroll areas of a page (texts and areas, not tables) that scroll sideways."""
    from PySide6.QtWidgets import QAbstractItemView, QAbstractScrollArea
    return [(type(a).__name__, a.horizontalScrollBar().maximum())
            for a in page.findChildren(QAbstractScrollArea)
            if a.isVisible() and not isinstance(a, QAbstractItemView)
            and a.horizontalScrollBar().maximum() > 0]


@pytest.mark.parametrize("size", ["1280x720@150", "1366x768@150", "1280x720@125",
                                  "1366x768@125"])
def test_wide_pages_wrap_their_rows_instead_of_scrolling_sideways(qapp, tmp_path, size):
    w = build(tmp_path)
    themed(w)
    try:
        w.show()
        settled(w)
        w.set_dev_tools(True)
        at_size(w, SIZES[size])
        for route in WIDE_ROUTES:
            w.go(route)
            settled(w)
            for _ in range(10):
                QApplication.processEvents()
            page = w.current_page()
            for text in page.findChildren(QTextEdit):   # as tools/ui_matrix.py
                text.document().idealWidth()            # its layout finished
            for _ in range(2):
                QApplication.processEvents()
            scroll = w.stack.scroll_of(page)
            assert page.minimumSizeHint().width() <= scroll.viewport().width(), (size, route)
            assert scroll.horizontalScrollBar().maximum() == 0, (size, route)
            assert sideways(page) == [], (size, route, text_widths(page),
                                          overflow_report(page))
    finally:
        dispose(w)


def text_widths(page) -> list[tuple]:
    """For a failure message: each visible text's view width, document text
    width, document width and ideal width (sub-pixel overflow shows here)."""
    return [(type(t).__name__, t.viewport().width(), t.document().textWidth(),
             t.document().size().width(), t.document().idealWidth(),
             t.horizontalScrollBar().maximum())
            for t in page.findChildren(QTextEdit) if t.isVisible()]


def overflow_report(page) -> list[str]:
    """For a failure message: in each visible text wider than its view, the
    parts of the document that end right of the text width (root frame
    blocks and their longest lines, tables with their format and the right
    edge of each column), with the document margin and widths."""
    from PySide6.QtGui import QTextTable
    out = []
    for t in page.findChildren(QTextEdit):
        if not t.isVisible():
            continue
        doc = t.document()
        view_w, tw = t.viewport().width(), doc.textWidth()
        if doc.size().width() <= view_w and t.horizontalScrollBar().maximum() == 0:
            continue
        lay = doc.documentLayout()
        out.append(f"{type(t).__name__} view={view_w} textWidth={tw} doc={doc.size().width()}"
                   f" ideal={doc.idealWidth()} margin={doc.documentMargin()}"
                   f" wrap={t.wordWrapMode()}")
        root = doc.rootFrame()
        for frame in root.childFrames():
            r = lay.frameBoundingRect(frame)
            if r.right() <= tw - doc.documentMargin() + 0.001:
                continue
            fmt = frame.frameFormat()
            line = (f"  frame {type(frame).__name__} x={r.x():.3f} w={r.width():.3f}"
                    f" right={r.right():.3f} border={fmt.border()} padding={fmt.padding()}"
                    f" margins={fmt.leftMargin()}/{fmt.rightMargin()}"
                    f" width={fmt.width().type().name}:{fmt.width().rawValue()}")
            if isinstance(frame, QTextTable):
                tf = frame.format()
                line += (f" cellspacing={tf.cellSpacing()} cellpadding={tf.cellPadding()}"
                         f" collapse={tf.borderCollapse()} cols={frame.columns()}"
                         f" rows={frame.rows()}")
                for c in range(frame.columns()):
                    rights = []
                    for row in range(frame.rows()):
                        cell = frame.cellAt(row, c)
                        if cell.column() != c:
                            continue
                        b = cell.firstCursorPosition().block()
                        end = cell.lastCursorPosition().block()
                        while b.isValid():
                            br = lay.blockBoundingRect(b)
                            wid = max((b.layout().lineAt(i).naturalTextWidth()
                                       for i in range(b.layout().lineCount())), default=0)
                            rights.append((br.right(), wid, row, b.text()[:30]))
                            if b == end:
                                break
                            b = b.next()
                    if rights:
                        far = max(rights)
                        line += (f" | col{c} right={far[0]:.3f} line={far[1]:.3f}"
                                 f" row{far[2]} {far[3]!r}")
            out.append(line)
        limit = tw - doc.documentMargin() + 0.001
        block = doc.begin()
        while block.isValid():   # every line, in tables and lists too
            br = lay.blockBoundingRect(block)
            bl = block.layout()
            for i in range(bl.lineCount()):
                ln = bl.lineAt(i)
                right = br.x() + ln.x() + ln.naturalTextWidth()
                if right > limit or br.x() + ln.x() + ln.width() > limit:
                    text = block.text()[ln.textStart():ln.textStart() + ln.textLength()]
                    frame = doc.frameAt(block.position())
                    out.append(f"  line block@{br.x():.3f} line{i}@{ln.x():.3f}"
                               f" width={ln.width():.3f} natural={ln.naturalTextWidth():.3f}"
                               f" right={right:.3f} in={type(frame).__name__}"
                               f" indent={block.blockFormat().indent()}"
                               f" list={block.textList() is not None}"
                               f" pre={block.blockFormat().nonBreakableLines()}"
                               f" end={text[-30:]!r} chars={len(text)}")
            block = block.next()
    return out


def test_a_space_after_a_format_run_goes_inside_it_outside_pre():
    from auction_forever import methodology
    assert methodology.keep_spaces_in_their_run(
        "is <b>censored</b>\nthere, <span class='set'>on</span> (off) <code>x</code>.") == \
        "is <b>censored </b>there, <span class='set'>on </span>(off) <code>x</code>."
    pre = '<pre class="f"><b>a</b>   = b\n<span>c</span>  d</pre>'
    assert methodology.keep_spaces_in_their_run(pre + " <b>e</b> f") == pre + " <b>e </b>f"
    page = methodology.keep_spaces_in_their_run(methodology.html())
    outside = re.sub(r"<pre\b.*?</pre>", "", page, flags=re.S)
    assert not re.search(r"</(b|i|em|strong|span|code|tt|sub|sup)>\s", outside)
    # delta review 24-12, P3-4: a link never underlines a space after its text
    assert not re.search(r"\s</a>", outside)
    assert re.findall(r"<a\b[^>]*>.*?</a>", page, flags=re.S) == \
        re.findall(r"<a\b[^>]*>.*?</a>", methodology.html(), flags=re.S)


# The two tables of methodology.html() exactly as on main (delta review 24-12,
# P2-3: the classic Help and Save as HTML are unchanged; neither has a width).
MAIN_TABLE_TAGS = ['<table border="1" cellspacing="0" cellpadding="3">',
                   "<table cellpadding='3'>"]


def test_classic_methodology_tables_are_as_on_main():
    from auction_forever import methodology
    text = methodology.html()
    assert re.findall(r"<table[^>]*>", text) == MAIN_TABLE_TAGS
    # the new window's transform never touches a table tag either
    assert re.findall(r"<table[^>]*>", methodology.keep_spaces_in_their_run(text)) == \
        MAIN_TABLE_TAGS


def test_methodology_tables_take_their_natural_width():
    """A table with a percentage width spreads its free space over its
    columns and can end a pixel past the text (odd widths); without one it
    is as wide as its content, at most the text's width."""
    from auction_forever import methodology
    tables = re.findall(r"<table[^>]*>", methodology.html())
    assert len(tables) == 2, tables
    assert not [t for t in tables if "width" in t.lower()], tables


def test_methodology_is_never_wider_than_its_text_width(qapp):
    """The whole Formulas & methodology document (both tables, the formulas
    in <pre>, lists) laid out as the Help pages lay it out, at text widths
    from below the smallest Help view to above the largest: never wider than
    the text width (PO 24-12, no tolerance). The line or table that would be
    wider is named."""
    from PySide6.QtGui import QTextDocument, QTextOption
    from auction_forever import methodology
    doc = QTextDocument()
    doc.setDefaultFont(QApplication.font())
    doc.setDefaultStyleSheet(fit.PRE_WRAP)
    option = doc.defaultTextOption()
    option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
    doc.setDefaultTextOption(option)
    doc.setHtml(methodology.keep_spaces_in_their_run(methodology.html()))
    wider = []
    for width in list(range(560, 1900, 9)) + [1731, 1733, 1843, 1863]:
        doc.setTextWidth(width)
        doc.idealWidth()                         # the whole layout, not a part
        if doc.size().width() > width:
            wider.append((width, doc.size().width()))
    assert wider == []


HELP_ROUTES = tuple(f"help/{s.key}" for d in nav.NEW if d.key == "help" for s in d.subs)


@pytest.mark.parametrize("size", list(SIZES))
def test_help_texts_are_never_wider_than_their_view(qapp, tmp_path, size):
    """PO 24-12: every Help page (Formulas & methodology and its two tables
    included) at the 9 sizes: no document is wider than its view, so no
    text scrolls sideways and nothing is hidden on the right."""
    w = build(tmp_path)
    themed(w)
    try:
        w.show()
        settled(w)
        at_size(w, SIZES[size])
        for route in HELP_ROUTES:
            w.go(route)
            settled(w)
            for _ in range(10):
                QApplication.processEvents()
            page = w.current_page()
            for text in page.findChildren(QTextEdit):
                text.document().idealWidth()
                assert text.property(fit.KEEP_RUN_SPACES), route   # set by wrap_preformatted
            for _ in range(2):
                QApplication.processEvents()
            assert sideways(page) == [], (size, route, text_widths(page),
                                          overflow_report(page))
            wide = [(v, d) for _n, v, _tw, d, _i, _m in text_widths(page) if d > v]
            assert wide == [], (size, route, text_widths(page), overflow_report(page))
    finally:
        dispose(w)


def test_flow_row_keeps_a_label_with_its_field_and_wraps(qapp):
    host_widget = QWidget()
    outer = QVBoxLayout(host_widget)
    row = QHBoxLayout()
    labels, fields = [], []
    for i in range(6):
        label = QLabel(f"Filter {i}:")
        field = QPushButton(f"A rather long choice number {i}")
        row.addWidget(label)
        row.addWidget(field)
        labels.append(label)
        fields.append(field)
    row.addStretch(1)
    outer.addLayout(row)
    assert fit.flow_rows(host_widget) == 1
    flow = host_widget.findChild(QWidget, "FlowRow")
    assert isinstance(flow.layout(), fit.FlowLayout)
    assert outer.itemAt(0).widget() is flow
    for label, field in zip(labels, fields):
        assert label.parentWidget() is field.parentWidget()        # one FlowPair
        assert label.parentWidget().objectName() == "FlowPair"
    widest = max(p.minimumSizeHint().width() for p in flow.findChildren(QWidget, "FlowPair"))
    assert flow.minimumSizeHint().width() == widest
    host_widget.resize(widest + 30, 400)
    host_widget.show()
    QApplication.processEvents()
    tops = sorted({p.y() for p in flow.findChildren(QWidget, "FlowPair")})
    assert len(tops) == 6                                         # one pair per line
    assert flow.height() >= flow.layout().heightForWidth(flow.width()) > 5 * fields[0].height()
    host_widget.resize(3000, 400)
    QApplication.processEvents()
    assert len({p.y() for p in flow.findChildren(QWidget, "FlowPair")}) == 1
    assert fit.flow_rows(host_widget) == 0                        # once
    host_widget.close()


def test_classic_pages_keep_their_rows(qapp, tmp_path):
    """Only the instances hosted by the new window wrap their rows."""
    w = build(tmp_path, MainWindow)
    try:
        assert not w.findChildren(QWidget, "FlowRow")
        doc = w.pages["methodology"].text.document()
        assert fit.PRE_WRAP not in doc.defaultStyleSheet()
    finally:
        dispose(w)
    s = build(tmp_path / "new")
    try:
        assert s.pages["crafting"].findChildren(QWidget, "FlowRow")
        assert fit.PRE_WRAP in s.pages["methodology"].text.document().defaultStyleSheet()
        # Today, Flips, Sell queue (N-20 / N-23); "home" is the classic Today,
        # replaced in the new window by "today" (nav.REPLACED)
        kept = [k for k in fit.NO_HSCROLL if k in s.pages]
        assert set(fit.NO_HSCROLL) - set(kept) == set(nav.REPLACED) and "today" in kept
        for key in kept:
            assert not s.pages[key].findChildren(QWidget, "FlowRow"), key
    finally:
        dispose(s)


# == dialogs ===================================================================================
def big_dialog(parent) -> tuple[QDialog, QDialogButtonBox]:
    dialog = QDialog(parent)
    layout = QVBoxLayout(dialog)
    for i in range(12):
        label = QLabel(f"Line {i} of an explanation that is long enough to need room")
        label.setMinimumHeight(40)
        layout.addWidget(label)
    buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    dialog.resize(700, 720)
    return dialog, buttons


@pytest.mark.parametrize("size", ["1280x720@150", "1366x768@150", "1920x1080@100"])
def test_dialogs_fit_the_inner_area_and_keep_their_buttons(window, size):
    available = SIZES[size]
    at_size(window, available)
    dialog, buttons = big_dialog(window)
    dialog.show()
    for _ in range(5):
        QApplication.processEvents()
    area = QRect(0, 0, *available)
    g = dialog.geometry()
    assert area.contains(g.adjusted(-8, -31, 8, 8)), (size, g)
    scroll = dialog.findChild(QScrollArea, "DialogScroll")
    if available[1] - fit.FRAME[1] < 12 * 40:
        assert scroll is not None
        assert not scroll.isAncestorOf(buttons)          # the buttons stay below it
    ok = buttons.button(QDialogButtonBox.Ok)
    top_left = ok.mapTo(dialog, ok.rect().topLeft())
    assert dialog.rect().contains(QRect(top_left, ok.size())), size
    dialog.reject()


def spin(n: int = 8) -> None:
    for _ in range(n):
        QApplication.processEvents()


def buttons_inside(box, area: QRect) -> list:
    """The global rect of every visible button of a dialog, asserted inside `area`."""
    rects = []
    for button in box.findChildren(QAbstractButton):
        if not button.isVisibleTo(box) or isinstance(button.parentWidget(), QTabBar):
            continue
        rect = QRect(button.mapToGlobal(button.rect().topLeft()), button.size())
        assert area.contains(rect), (button.text(), rect, area)
        rects.append(rect)
    assert rects
    return rects


def test_message_boxes_are_only_resized(window):
    at_size(window, (853, 432))
    box = QMessageBox(QMessageBox.Information, "A title", "Some text\n" * 40,
                      QMessageBox.Ok, window)
    box.show()
    spin()
    assert box.findChild(QScrollArea, "DialogScroll") is None
    buttons_inside(box, QRect(0, 0, 853, 432))
    box.close()


def test_a_tall_message_box_keeps_its_buttons_on_screen(window):
    """Review R-2: a warning with many problem lines (the quit check's) and an
    informative text, at 853x432: its text scrolls, Yes / Cancel stay inside
    the available space, also after a text is added while it is shown."""
    at_size(window, (853, 432))
    area = QRect(0, 0, 853, 432)
    lines = "\n".join(f"Problem {i}: a list change was not sent to the addon yet."
                      for i in range(30))
    box = QMessageBox(QMessageBox.Warning, "Quit Auction Forever", lines,
                      QMessageBox.Yes | QMessageBox.Cancel, window)
    box.show()
    spin()
    g = box.geometry()
    assert area.contains(g.adjusted(-8, -31, 8, 8)), g
    assert box.findChild(QScrollArea, "MessageScroll") is not None
    yes = box.button(QMessageBox.Yes)
    assert yes in box.findChildren(QAbstractButton)
    buttons_inside(box, area)
    box.setInformativeText("Quit anyway? " * 30)       # Qt rebuilds the box's layout
    spin(12)
    assert area.contains(box.geometry().adjusted(-8, -31, 8, 8)), box.geometry()
    buttons_inside(box, area)
    assert len([s for s in box.findChildren(QScrollArea, "MessageScroll")
                if s.isVisible()]) >= 1
    box.close()


def test_detailed_text_of_a_message_box_scrolls_inside_the_area(window):
    at_size(window, (853, 432))
    area = QRect(0, 0, 853, 432)
    box = QMessageBox(QMessageBox.Critical, "Error", "Something failed.\n" * 6,
                      QMessageBox.Ok, window)
    box.setDetailedText("Traceback line\n" * 200)
    box.show()
    spin()
    details = next(b for b in box.findChildren(QAbstractButton)
                   if b.text().startswith("Show Details"))
    details.click()
    spin(12)
    assert area.contains(box.geometry().adjusted(-8, -31, 8, 8)), box.geometry()
    buttons_inside(box, area)
    box.close()


def test_a_dialog_opened_from_another_dialog_is_fitted(window):
    """Review R-3."""
    at_size(window, (853, 432))
    outer = QDialog(window)
    QVBoxLayout(outer).addWidget(QLabel("The outer dialog"))
    outer.show()
    spin()
    inner, buttons = big_dialog(outer)
    inner.show()
    spin()
    area = QRect(0, 0, 853, 432)
    assert area.contains(inner.geometry().adjusted(-8, -31, 8, 8)), inner.geometry()
    assert inner.findChild(QScrollArea, "DialogScroll") is not None
    buttons_inside(inner, area)
    box = QMessageBox(QMessageBox.Question, "Sure?", "Line\n" * 40,
                      QMessageBox.Yes | QMessageBox.No, inner)   # a box from that dialog
    box.show()
    spin()
    buttons_inside(box, area)
    for d in (box, inner, outer):
        d.close()


def test_a_dialog_the_player_moved_stays_where_it_was(window):
    """Review R-4: centred the first time only; later only kept inside."""
    at_size(window, (1280, 672))
    area = QRect(0, 0, 1280, 672)
    dialog = QDialog(window)
    QVBoxLayout(dialog).addWidget(QLabel("Order book"))
    dialog.resize(300, 200)
    dialog.show()
    spin()
    dialog.move(50, 60)
    spin()
    dialog.hide()
    spin()
    dialog.show()
    spin()
    assert dialog.pos() == QPoint(50, 60)
    dialog.hide()
    dialog.move(1200, 600)                       # partly outside the area now
    dialog.show()
    spin()
    assert area.contains(dialog.geometry().adjusted(-8, -31, 8, 8)), dialog.geometry()
    dialog.close()


def test_a_wrapped_dialog_never_scrolls_sideways(window):
    """Review R-5: the scroll of a wrapped dialog is vertical only; its labels wrap."""
    at_size(window, (853, 432))
    dialog, _buttons = big_dialog(window)
    dialog.layout().insertWidget(0, QLabel("A very long line of text " * 12))
    dialog.show()
    spin()
    scroll = dialog.findChild(QScrollArea, "DialogScroll")
    assert scroll is not None and scroll.widgetResizable()
    assert scroll.horizontalScrollBarPolicy() == Qt.ScrollBarAlwaysOff
    assert all(label.wordWrap() for label in scroll.widget().findChildren(QLabel))
    assert scroll.widget().width() <= scroll.viewport().width()
    area = QRect(0, 0, 853, 432)
    assert area.contains(dialog.geometry().adjusted(-8, -31, 8, 8)), dialog.geometry()
    dialog.close()


def test_new_tree_routes_are_all_measured_by_the_matrix():
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
    import ui_matrix

    pages = ui_matrix.shell_pages("new")
    assert set(pages) == {r for r, s in nav.NEW_ROUTES.items() if s.visible}
