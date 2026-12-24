"""UX N-11: the keyboard shortcuts of the new interface (gui/shortcuts.py,
ShellWindow), doc 21 §5 and the 8 tests of doc 21 §7, plus: no key collides
within a scheme, every target route exists, the classic window keeps its 16
keys, and no shortcut does anything economic.

Offscreen, fictitious data only (tmp_path)."""

from __future__ import annotations

import hashlib
from html import escape
import os
import re
import sqlite3
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QShortcut  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import (QAbstractSpinBox, QApplication, QDialog, QLineEdit,  # noqa: E402
                               QMessageBox, QTabWidget, QVBoxLayout)

from auction_forever import methodology  # noqa: E402
from auction_forever.gui import nav, page_settings  # noqa: E402
from auction_forever.gui import shortcuts as sc  # noqa: E402
from auction_forever.gui.main_window import MainWindow  # noqa: E402
from auction_forever.prefs import DEFAULTS  # noqa: E402
from test_nav_inventory import FROZEN_WINDOW_KEYS  # noqa: E402
from test_shell import LIST_TABLES, build, dispose, settled  # noqa: E402

ECONOMIC_PREFS = ("flip_budget", "flip_budget_hours", "home_market", "market",
                  "auto_buy_list_b1", "opportunity_discount")


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    from auction_forever import wowhead
    monkeypatch.setattr(wowhead, "fetch_name", lambda *a, **k: None)


@pytest.fixture
def window(qapp, tmp_path):
    w = build(tmp_path)
    yield w
    dispose(w)


def own_keys(window) -> list[str]:
    return [s.key().toString() for s in window.findChildren(QShortcut)
            if s.parent() is window and s.isEnabled()]


def press(window, key: str) -> None:
    by_key = {s.key().toString(): s for s in window.findChildren(QShortcut)
              if s.parent() is window and s.isEnabled()}
    by_key[key].activated.emit()


def shown(window) -> None:
    """Show the window and make it the active one, so that real key presses
    go through Qt's shortcut routing (context, focus, dialogs)."""
    for other in QApplication.topLevelWidgets():     # windows left by earlier tests
        if other is not window and other.isVisible():
            other.close()
    window.show()
    for _attempt in range(3):
        QApplication.processEvents()
        window.activateWindow()
        window.windowHandle().requestActivate()
        if QTest.qWaitForWindowActive(window, 1000):
            break
    assert QApplication.activeWindow() is window, QApplication.activeWindow()
    QApplication.processEvents()


def key(widget, k, mods=Qt.NoModifier) -> None:
    """A real key press on a widget (not QShortcut.activated.emit())."""
    QTest.keyClick(widget, k, mods)
    QApplication.processEvents()


def dest_of(window) -> str:
    return (window.route or "item").partition("/")[0]


# == the table (pure) ==========================================================================
def test_defaults_and_the_table_match_doc_21():
    assert DEFAULTS[sc.SCHEME_PREF] == sc.DEFAULT_SCHEME == "new"
    assert DEFAULTS[sc.HINT_UNTIL_PREF] == 0 and DEFAULTS[sc.HINT_COUNTS_PREF] == {}
    assert DEFAULTS[sc.WHAT_MOVED_PREF] == ""
    # new = the keys of the new tree; classic = the classic window's numbers, Craft without one
    assert sc.SHORTCUT_MAP[sc.NEW] == {d.key: d.shortcut for d in nav.NEW
                                       if d.shortcut.startswith("Ctrl+")}
    assert sc.classic_window_keys() == {
        "Ctrl+1": "today", "Ctrl+2": "sell", "Ctrl+3": "buy", "Ctrl+4": "results",
        "Ctrl+5": "market", "Ctrl+6": "data", "Ctrl+7": "settings", "Ctrl+8": "help"}
    assert sc.SHORTCUT_MAP[sc.CLASSIC] == {d: k for k, d in sc.classic_window_keys().items()
                                           if d != "help"}
    # the schemes differ only in Ctrl+4 ... Ctrl+8
    diff = {k for k in set(sc.keys(sc.NEW)) | set(sc.keys(sc.CLASSIC))
            if sc.keys(sc.NEW).get(k) != sc.keys(sc.CLASSIC).get(k)}
    assert diff == {f"Ctrl+{n}" for n in range(4, 9)}
    assert sc.scheme_of("nonsense") == "new" and sc.scheme_of("classic") == "classic"


def test_no_key_collides_within_a_scheme_and_every_target_exists():
    for scheme in sc.SCHEMES:
        every = list(sc.SHORTCUT_MAP[scheme].values()) + [c.key for c in sc.COMMON]
        assert len(every) == len(set(every)), scheme
        for dest in sc.SHORTCUT_MAP[scheme]:
            first = next(d for d in nav.NEW if d.key == dest)
            assert any(f"{dest}/{s.key}" in nav.NEW_ROUTES for s in first.subs)
            assert not first.dev_only
    for route in sc.HELP_ANCHORS:
        assert route == "item" or route in nav.NEW_ROUTES or any(
            d.key == route for d in nav.NEW), route
    anchors = {a for a, _t, _b in methodology.sections()}
    assert set(sc.HELP_ANCHORS.values()) <= anchors


def test_shortcuts_never_trigger_an_economic_action_directly():
    """Each key opens a page, moves the view, or runs one of the window's
    existing commands (the classic window's own keys); see also the press
    test below."""
    assert {c.action for c in sc.COMMON} | {"go"} == set(sc.KINDS)
    assert set(sc.KINDS.values()) == {"navigate", "view", "app"}
    apps = {a for a, k in sc.KINDS.items() if k == "app"}
    classic_cmds = {"F5": "refresh", "Ctrl+D": "download", "Ctrl+E": "export_table",
                    "Ctrl+L": "theme", "Ctrl+Q": "quit"}
    assert apps == set(classic_cmds.values())
    assert all(sc.keys(sc.NEW)[k] == a for k, a in classic_cmds.items())
    assert set(classic_cmds) <= set(FROZEN_WINDOW_KEYS)   # the classic window has them


def test_what_moved_and_hint_texts():
    moved = {k: (b, n) for k, b, n in sc.moved()}
    assert set(moved) == {"Ctrl+4", "Ctrl+5", "Ctrl+6", "Ctrl+7", "Ctrl+8", "F1"}
    assert moved["Ctrl+5"] == ("Market (was Explore)", "Results")
    assert moved["Ctrl+8"] == ("Help", "Settings")
    assert sc.hint_text("Ctrl+5").text == ("Ctrl+5 now opens Results. Market (was Explore) is"
                                           " Ctrl+6.")
    assert sc.hint_text("Ctrl+8").text == "Ctrl+8 now opens Settings. Help is F1."
    assert sc.hint_text("Ctrl+4").old_dest == "results"
    assert sc.hint_text("Ctrl+1") is None and sc.hint_text("F1") is None


# == doc 21 §7 =================================================================================
def test_1_one_qshortcut_per_entry_in_each_scheme(window):
    for scheme in (sc.NEW, sc.CLASSIC, sc.NEW):
        window.set_scheme(scheme)
        keys = own_keys(window)
        assert len(keys) == len(set(keys)), scheme
        assert sorted(keys) == sorted(sc.keys(scheme)), scheme


def test_2_every_destination_but_help_and_lab_has_a_key_and_none_past_ctrl_8(window):
    for d in nav.NEW:
        if d.key in ("help", "lab"):
            assert d.key not in sc.SHORTCUT_MAP[sc.NEW]
        else:
            assert d.key in sc.SHORTCUT_MAP[sc.NEW], d.key
    for scheme in sc.SCHEMES:
        window.set_scheme(scheme)
        for key in own_keys(window):
            m = re.fullmatch(r"Ctrl\+(\d+)", key)
            assert m is None or 1 <= int(m.group(1)) <= 8, key


def test_3_help_settings_and_what_moved_show_the_registry(window):
    assert window.what_moved.isVisibleTo(window)        # first use: the card shows
    for scheme in sc.SCHEMES:
        window.set_scheme(scheme)
        registered = set(own_keys(window))
        listed = {k.strip() for key, _t in sc.rows(scheme) for k in key.split(",")}
        assert listed == registered
        settings_text = window.pages["settings"].shortcuts_label.text()
        for key, text in sc.rows(scheme):
            assert f"<b>{key}</b>: {escape(text)}" in settings_text, key
        help_text = window.shortcuts_table.text()
        for action, old, new, _ch in sc.table():
            row = (f"{escape(action)}&nbsp;&nbsp;</td><td><b>{old}</b>&nbsp;&nbsp;</td>"
                   f"<td><b>{new}</b>")
            assert row in help_text, action
        tips = {window.nav.item(i).data(0x0100): window.nav.item(i).toolTip()
                for i in range(window.nav.count())}
        for dest, key in sc.SHORTCUT_MAP[scheme].items():
            assert tips[dest].endswith(f"({key})")
        assert tips["craft"].endswith(f"({sc.SHORTCUT_MAP[sc.NEW]['craft']})") \
            == (scheme == sc.NEW)
    moved_text = window.what_moved_text.text()
    for key, before, now in sc.moved():
        assert f"<b>{key}</b>" in moved_text
        assert escape(before) in moved_text and escape(now) in moved_text
    new_keys = sc.keys(sc.NEW)
    assert {k for k, _b, _n in sc.moved()} <= set(new_keys)
    # Got it: never again
    window.what_moved_buttons[0].click()
    assert not window.what_moved.isVisibleTo(window)
    assert window.shared.prefs[sc.WHAT_MOVED_PREF]


def test_3c_what_moved_is_compact_when_the_page_would_be_too_low(window, monkeypatch):
    """P2-1 of the phase 1 integration review: the card and the D-04 band
    above the page left 68 px of Results › Trades at 853x432. The card keeps
    its list only while the page keeps shell.PAGE_MIN_HEIGHT below it, then
    is compact (one line and "Show what moved"); PO 24-12: it never hides
    itself, even when the line leaves less (shown again in full with room)."""
    from auction_forever.gui import shell

    window.show()
    window.go("results/trades")
    settled(window)
    QApplication.processEvents()
    card, full, short = window.what_moved, window.what_moved_text, window.what_moved_short
    assert card.isVisibleTo(window)
    top = window.notes.contentsMargins().top()
    room = window.stack.height() + card.height() + top
    full_h, short_h = window._what_moved_full_height(), window._what_moved_height(short)
    assert full_h > short_h

    def page_min(px: int) -> None:
        monkeypatch.setattr(shell, "PAGE_MIN_HEIGHT", px)
        window.resize(window.width(), window.height() + 1)    # a resize of the page area
        window.resize(window.width(), window.height() - 1)
        for _ in range(5):
            QApplication.processEvents()

    page_min(room - top - short_h)                  # room for the line, not the list
    assert card.isVisibleTo(window) and short.isVisibleTo(window)
    assert not full.isVisibleTo(window) and window.what_moved_form == "compact"
    # its links instead of the buttons: open the list, Got it, Keep classic
    for href in (shell.WHAT_MOVED_TOGGLE, "got", "classic"):
        assert f"href='{href}'" in short.text()
    assert not any(b.isVisibleTo(window) for b in window.what_moved_buttons)
    assert window.stack.height() + card.height() + top == room      # the same total
    window._fit_what_moved()
    assert short.isVisibleTo(window)                                # stable
    page_min(room)                                  # not even the line: still compact
    assert card.isVisibleTo(window) and short.isVisibleTo(window)
    assert shell.WHAT_MOVED_SHOW in short.text()
    assert not window.shared.prefs[sc.WHAT_MOVED_PREF]
    page_min(0)                                     # room again: the whole list
    assert card.isVisibleTo(window) and full.isVisibleTo(window)
    assert not short.isVisibleTo(window)
    assert all(b.isVisibleTo(window) for b in window.what_moved_buttons)
    window.what_moved_buttons[0].click()            # Got it: never again
    page_min(0)
    assert not card.isVisibleTo(window)


def test_3d_what_moved_opens_on_demand_at_853x432(window):
    """PO 24-12: at 853x432 (1280x720 at 150 %) the card is compact; "Show what
    moved" opens the whole list in the card (it scrolls when taller than the
    room left, the page keeps shell.PAGE_OPEN_MIN_HEIGHT), "Hide the list"
    makes it one line again. Every key that moved is reachable."""
    from auction_forever.gui import shell

    try:
        from auction_forever.gui import fit
        frame = fit.FRAME
    except ImportError:
        frame = (16, 39)
    window.show()
    window.resize(853 - frame[0], 432 - frame[1])   # the available space minus the frame
    for _ in range(5):
        QApplication.processEvents()
    if window.height() > 432 - frame[1]:
        pytest.skip("this branch has no window sizes of N-13 (853x432 runs on the integration)")
    for route in ("results/trades", "sell/inventory", "today/today"):
        window.go(route)
        settled(window)
        for _ in range(5):
            QApplication.processEvents()
        card, short, area = window.what_moved, window.what_moved_short, window.what_moved_list
        assert card.isVisibleTo(window)
        if window.what_moved_form == "full":   # room for the whole list: nothing to open
            assert route != "results/trades"       # the page with a band is compact here
            assert window.what_moved_text.isVisibleTo(window)
            assert not short.isVisibleTo(window) and not area.isVisibleTo(window)
            assert window.stack.height() >= shell.PAGE_MIN_HEIGHT
            continue
        assert window.what_moved_form == "compact", route
        assert short.isVisibleTo(window) and shell.WHAT_MOVED_SHOW in short.text()
        assert window.stack.height() >= shell.PAGE_MIN_HEIGHT, window.stack.height()
        assert not area.isVisibleTo(window)
        before = window.stack.height()
        short.linkActivated.emit(shell.WHAT_MOVED_TOGGLE)    # "Show what moved"
        for _ in range(5):
            QApplication.processEvents()
        assert area.isVisibleTo(window) and shell.WHAT_MOVED_HIDE in short.text()
        assert window.what_moved_list_text.isVisibleTo(window)
        assert not window.what_moved_text.isVisibleTo(window)
        assert window.stack.height() >= shell.PAGE_OPEN_MIN_HEIGHT, window.stack.height()
        bar = area.verticalScrollBar()
        text_h = window.what_moved_list_text.height()
        # the whole list: shown, or reachable by scrolling inside the card
        assert area.viewport().height() + bar.maximum() >= text_h - 1
        assert area.horizontalScrollBar().maximum() == 0
        text = window.what_moved_list_text.text()
        assert text == window.what_moved_text.text()
        for key, _before, _now in sc.moved():
            assert f"<b>{key}</b>" in text
        short.linkActivated.emit(shell.WHAT_MOVED_TOGGLE)    # "Hide the list": one line
        for _ in range(5):
            QApplication.processEvents()
        assert not area.isVisibleTo(window) and shell.WHAT_MOVED_SHOW in short.text()
        assert window.stack.height() == before


def test_3e_the_compact_card_closes_from_its_links(window, monkeypatch):
    from auction_forever.gui import shell
    window.show()
    settled(window)
    monkeypatch.setattr(shell, "PAGE_MIN_HEIGHT", 10_000)   # always compact
    window._fit_what_moved()
    assert window.what_moved_form == "compact"
    window.what_moved_short.linkActivated.emit("classic")
    assert window.scheme == sc.CLASSIC and not window.what_moved.isVisibleTo(window)
    assert window.shared.prefs[sc.WHAT_MOVED_PREF]


def test_3e_the_compact_card_is_named_and_works_from_the_keyboard(window, monkeypatch):
    """Delta review 24-12, P3-5: the compact line has an accessible name and a
    description of its links, takes the focus by Tab, and Enter opens the
    focused link."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from auction_forever.gui import shell
    window.show()
    settled(window)
    monkeypatch.setattr(shell, "PAGE_MIN_HEIGHT", 10_000)   # always compact
    window._fit_what_moved()
    short = window.what_moved_short
    assert window.what_moved_form == "compact" and short.isVisibleTo(window)
    assert short.accessibleName().startswith("What moved")
    assert shell.WHAT_MOVED_SHOW in short.accessibleDescription()
    assert "Got it" in short.accessibleDescription()
    assert "Keep classic shortcuts" in short.accessibleDescription()
    assert short.focusPolicy() & Qt.TabFocus
    got = []
    short.linkActivated.connect(got.append)
    window.activateWindow()
    short.setFocus(Qt.TabFocusReason)          # Tab into the line
    QApplication.processEvents()
    assert short.hasFocus()
    QTest.keyClick(short, Qt.Key_Tab)          # Tab inside it: its first link
    QTest.keyClick(short, Qt.Key_Return)
    for _ in range(5):
        QApplication.processEvents()
    assert got and got[0] == shell.WHAT_MOVED_TOGGLE, got
    assert window.what_moved_opened
    assert shell.WHAT_MOVED_HIDE in short.accessibleDescription()


def test_3b_keep_classic_from_what_moved(window):
    window.what_moved_buttons[1].click()
    assert window.scheme == sc.CLASSIC == window.shared.prefs[sc.SCHEME_PREF]
    assert not window.what_moved.isVisibleTo(window)


def test_4_switching_scheme_changes_ctrl_4_without_restart(window):
    window.set_scheme(sc.CLASSIC)
    press(window, "Ctrl+4")
    assert dest_of(window) == "results"
    assert window.shared.prefs.values[sc.SCHEME_PREF] == "classic"
    window.set_scheme(sc.NEW)
    press(window, "Ctrl+4")
    assert dest_of(window) == "craft"
    for scheme in sc.SCHEMES:     # every destination key, both schemes
        window.set_scheme(scheme)
        for dest, key in sc.SHORTCUT_MAP[scheme].items():
            press(window, key)
            assert dest_of(window) == dest, (scheme, key)
    # the radio buttons of Help › Shortcuts and Settings › Preferences
    assert len(window.scheme_radios) == 2
    window.scheme_radios[0][sc.CLASSIC].setChecked(True)
    assert window.scheme == sc.CLASSIC and window.scheme_radios[1][sc.CLASSIC].isChecked()
    window.scheme_radios[1][sc.NEW].setChecked(True)
    assert window.scheme == sc.NEW and window.scheme_radios[0][sc.NEW].isChecked()


@pytest.mark.parametrize("scheme", sc.SCHEMES)
def test_5_f1_opens_help_at_the_page_and_ctrl_slash_the_list(qapp, tmp_path, scheme):
    w = build(tmp_path, shortcut_scheme=scheme)
    try:
        assert w.scheme == scheme
        for route in ("today/today", "sell/queue", "buy/flips", "craft/shuffle",
                      "results/gold", "market/items", "data/status", "settings/essentials"):
            w.go(route)
            press(w, "F1")
            assert w.route == "help/formulas"
            assert w.help_anchor_shown == sc.help_anchor(route) != "", route
        w.show_item(2589)
        press(w, "F1")
        assert w.route == "help/formulas" and w.help_anchor_shown == "classic"
        press(w, "Ctrl+/")
        assert w.route == "help/shortcuts"
        assert w.panels["help/shortcuts"].isVisibleTo(w)
        # the More menu entry goes to the same page
        w.go("today/today")
        w.show_shortcuts()
        assert w.route == "help/shortcuts"
    finally:
        dispose(w)


def test_6_hints_after_a_key_that_changed(qapp, tmp_path, monkeypatch):
    w = build(tmp_path)
    try:
        until = w.shared.prefs[sc.HINT_UNTIL_PREF]
        assert until > time.time() + (sc.HINT_DAYS - 1) * 86400      # started on first use
        press(w, "Ctrl+1")
        assert not w.toast.isVisibleTo(w)                             # unchanged key: none
        for n in range(sc.HINT_MAX):
            w.hide_toast()
            press(w, "Ctrl+5")
            assert dest_of(w) == "results"
            assert w.toast.isVisibleTo(w), n
            assert w.toast_text.text() == sc.hint_text("Ctrl+5").text
            assert w.toast_timer.isActive() and w.toast_timer.interval() == 6000
        w.hide_toast()
        press(w, "Ctrl+5")                                            # 4th time: no more
        assert not w.toast.isVisibleTo(w)
        assert w.shared.prefs[sc.HINT_COUNTS_PREF] == {"Ctrl+5": 3}
        press(w, "Ctrl+6")                                            # its link: the old place
        assert w.toast.isVisibleTo(w) and w.toast_go.text() == "Go to Data"
        w.toast_go.click()
        assert dest_of(w) == "data" and not w.toast.isVisibleTo(w)
        press(w, "Ctrl+7")                                            # Use classic shortcuts
        w.toast_classic.click()
        assert w.scheme == sc.CLASSIC and not w.toast.isVisibleTo(w)
        press(w, "Ctrl+4")                                            # classic: never
        assert dest_of(w) == "results" and not w.toast.isVisibleTo(w)
        w.set_scheme(sc.NEW)
        w.shared.prefs[sc.HINT_UNTIL_PREF] = time.time() - 1         # after the 14 days
        press(w, "Ctrl+8")
        assert dest_of(w) == "settings" and not w.toast.isVisibleTo(w)
    finally:
        dispose(w)
    # the 14 days are not started again by a later window
    w = build(tmp_path / "again", shortcut_hint_until=123.0)
    try:
        assert w.shared.prefs[sc.HINT_UNTIL_PREF] == 123.0
        assert sc.hint_due("Ctrl+5", sc.NEW, 124.0, 123.0, {}) is None
        assert sc.hint_due("Ctrl+5", sc.NEW, 100.0, 123.0, {}) is not None
        assert sc.hint_due("Ctrl+5", sc.CLASSIC, 100.0, 123.0, {}) is None
    finally:
        dispose(w)


def test_7_retiring_classic_moves_to_new_with_one_notice(qapp, tmp_path, monkeypatch):
    assert sc.retire("classic", available=True) == ("classic", "")
    assert sc.retire("classic", available=False) == ("new", sc.RETIRED_NOTICE)
    assert sc.retire("new", available=False) == ("new", "")
    monkeypatch.setattr(sc, "CLASSIC_AVAILABLE", False)
    w = build(tmp_path, shortcut_scheme="classic", what_moved_seen="x")
    try:
        assert w.scheme == sc.NEW and w.shared.prefs[sc.SCHEME_PREF] == "new"
        assert w.toast.isVisibleTo(w) and w.toast_text.text() == sc.RETIRED_NOTICE
        assert w.status_text.text() == sc.RETIRED_NOTICE
        assert sorted(own_keys(w)) == sorted(sc.keys(sc.NEW))
    finally:
        dispose(w)
    w = build(tmp_path / "next", shortcut_scheme="new", what_moved_seen="x")   # once only
    try:
        assert not w.toast.isVisibleTo(w) and not w.what_moved.isVisibleTo(w)
    finally:
        dispose(w)


def test_8_esc_never_cancels_a_task_and_ctrl_q_asks_while_tasks_run(window, monkeypatch):
    quits, asked = [], []
    window.shared.actions["quit"] = lambda: quits.append(1)
    answer = {"value": QMessageBox.Cancel}
    monkeypatch.setattr(QMessageBox, "question", staticmethod(
        lambda *a, **k: (asked.append(a[2]), answer["value"])[1]))
    press(window, "Ctrl+Q")                       # nothing running: quits, no question
    assert quits == [1] and asked == []
    report = window.shared.start_task("Unify auction houses", "checking")
    try:
        window.go("buy/flips")
        window.show_item(2589)
        press(window, "Esc")                      # leaves the item sheet ...
        assert window.route == "buy/flips"
        press(window, "Esc")                      # ... and else does nothing
        assert window.route == "buy/flips"
        assert [t.title for t in window.shared.tasks.values()] == ["Unify auction houses"]
        press(window, "Ctrl+Q")
        assert len(asked) == 1 and "Unify auction houses" in asked[0] and quits == [1]
        answer["value"] = QMessageBox.Yes
        press(window, "Ctrl+Q")
        assert quits == [1, 1]
    finally:
        report.end()


# == more ======================================================================================
def test_ctrl_tab_moves_between_sub_pages_or_a_focused_pages_tabs(window):
    window.go("data/status")
    subs = [f"data/{s.key}" for s in nav.NEW[6].subs if s.visible]
    assert nav.NEW[6].key == "data"
    press(window, "Ctrl+Tab")
    assert window.route == subs[1]
    press(window, "Ctrl+Shift+Tab")
    press(window, "Ctrl+Shift+Tab")
    assert window.route == subs[-1]            # wraps around
    window.go("today/today")                   # one sub page: nothing moves
    press(window, "Ctrl+Tab")
    assert window.route == "today/today"
    # the focus inside a page's own tabs: those move (Qt's own behaviour)
    window.go("sell/auctions")
    tabs = window.current_page().findChild(QTabWidget)
    assert tabs is not None and tabs.count() > 1
    shown(window)
    tabs.setCurrentIndex(0)
    tabs.currentWidget().setFocus()
    QApplication.processEvents()
    focus = QApplication.focusWidget()
    assert focus is not None and tabs.isAncestorOf(focus)     # never skipped silently
    press(window, "Ctrl+Tab")
    assert window.route == "sell/auctions" and tabs.currentIndex() == 1
    key(focus, Qt.Key_Tab, Qt.ControlModifier)               # the real key, too
    assert window.route == "sell/auctions" and tabs.currentIndex() == 2 % tabs.count()


# == real key presses (QTest, Qt's own shortcut routing) =======================================
def test_real_keys_navigate_and_typing_or_a_dialog_does_not(window):
    shown(window)
    window.go("today/today")
    key(window, Qt.Key_4, Qt.ControlModifier)
    assert window.route == "craft/" + window.route.partition("/")[2] and dest_of(window) == "craft"
    key(window, Qt.Key_6, Qt.ControlModifier)
    assert dest_of(window) == "market"
    # typing in the search box: no single printable key is a shortcut
    window.go("today/today")
    window.search.setFocus()
    QTest.keyClicks(window.search, "abc 123 /?")
    QApplication.processEvents()
    assert window.route == "today/today" and window.search.text() == "abc 123 /?"
    # a modal dialog of the window: its keys stay in the dialog
    dialog = QDialog(window)
    field = QLineEdit(dialog)
    QVBoxLayout(dialog).addWidget(field)
    dialog.setModal(True)
    dialog.show()
    dialog.activateWindow()
    assert QTest.qWaitForWindowActive(dialog)
    field.setFocus()
    for k in (Qt.Key_6, Qt.Key_8):
        key(field, k, Qt.ControlModifier)
    key(field, Qt.Key_F1)
    assert window.route == "today/today"
    dialog.close()
    dialog.deleteLater()


@pytest.mark.parametrize("k, mods", [
    (Qt.Key_Slash, Qt.ControlModifier),
    (Qt.Key_Question, Qt.ControlModifier),      # "?" (the platform drops the Shift that made it)
    (Qt.Key_7, Qt.ControlModifier | Qt.ShiftModifier),            # "/" is Shift+7 (ES, DE)
])
def test_ctrl_slash_and_its_alternatives_open_the_list(window, k, mods):
    shown(window)
    window.go("today/today")
    key(window, k, mods)
    assert window.route == "help/shortcuts"
    listed = {x.strip() for keys_, _t in sc.rows(window.scheme) for x in keys_.split(",")}
    assert {"Ctrl+/", "Ctrl+?", "Ctrl+Shift+7"} <= listed


def _sheet_spin(window) -> QAbstractSpinBox:
    item = window.pages["item"]
    spins = [s for s in item.findChildren(QAbstractSpinBox) if s.isVisibleTo(window)]
    assert spins
    return spins[0]


def test_esc_in_a_field_leaves_the_field_and_a_second_esc_the_sheet(window):
    shown(window)
    window.go("buy/flips")
    window.show_item(2589)
    settled(window)
    item = window.pages["item"]
    assert window.current_page() is item
    # the search box: Esc leaves the box, the text and the sheet stay
    window.search.setFocus()
    QTest.keyClicks(window.search, "typed")
    key(window.search, Qt.Key_Escape)
    assert window.current_page() is item and window.search.text() == "typed"
    assert QApplication.focusWidget() is not window.search
    key(window, Qt.Key_Escape)                       # outside a field: back
    assert window.route == "buy/flips"
    # a spin box of the sheet: what was typed is not lost
    window.show_item(2589)
    settled(window)
    spin = _sheet_spin(window)
    spin.setFocus()
    spin.selectAll()
    QTest.keyClicks(spin, "77")
    key(spin, Qt.Key_Escape)
    assert window.current_page() is item
    assert QApplication.focusWidget() is not spin and "77" in spin.text()
    key(window, Qt.Key_Escape)
    assert window.route == "buy/flips"


def _lists(window) -> str:
    con = sqlite3.connect(window.shared.data.db_path)
    try:
        dump = []
        for table in LIST_TABLES:
            try:
                dump.append(repr(con.execute(f"SELECT * FROM {table} ORDER BY 1").fetchall()))
            except sqlite3.Error:
                dump.append("")
        return hashlib.sha256("|".join(dump).encode()).hexdigest()
    finally:
        con.close()


def test_pressing_every_key_changes_nothing_economic(window, monkeypatch):
    called = []
    window.shared.actions.update({
        name: (lambda *a, n=name: called.append(n))
        for name in ("quit", "download", "toggle_theme")})
    monkeypatch.setattr(window, "export_current", lambda: called.append("export_table"))
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.Yes))
    for name in ("queue_to_sell",):
        monkeypatch.setattr(window.shared, name,
                            lambda *a, n=name, **k: called.append(n) or "")
    settled(window)
    before = (_lists(window), {k: window.shared.prefs[k] for k in ECONOMIC_PREFS})
    for scheme in sc.SCHEMES:
        window.set_scheme(scheme)
        for key in sorted(sc.keys(scheme)):
            press(window, key)
            QApplication.processEvents()
    settled(window)
    assert set(called) <= {"quit", "download", "toggle_theme", "export_table"}
    assert (_lists(window), {k: window.shared.prefs[k] for k in ECONOMIC_PREFS}) == before


# == the classic window is unchanged ===========================================================
@pytest.mark.parametrize("scheme", sc.SCHEMES)
def test_the_classic_window_keeps_its_16_keys(qapp, tmp_path, monkeypatch, scheme):
    w = build(tmp_path, MainWindow, shortcut_scheme=scheme)
    try:
        keys = [s.key().toString() for s in w.findChildren(QShortcut) if s.parent() is w]
        assert keys == FROZEN_WINDOW_KEYS and len(keys) == 16
        shown = []
        monkeypatch.setattr(QMessageBox, "information",
                            staticmethod(lambda *a, **k: shown.append(a[2])))
        by_key = {s.key().toString(): s for s in w.findChildren(QShortcut) if s.parent() is w}
        by_key["F1"].activated.emit()           # F1 is still the list, from page_settings
        assert shown == ["\n".join(f"{k}:  {t}" for k, t in page_settings.SHORTCUTS)]
        by_key["Ctrl+4"].activated.emit()
        assert w.current_page().key == "portfolio"     # Results, as always
        label = w.pages["settings"].shortcuts_label.text()
        assert label == "<br>".join(f"<b>{k}</b>: {t}" for k, t in page_settings.SHORTCUTS)
        assert not hasattr(w, "scheme")
        assert w.shared.prefs[sc.HINT_UNTIL_PREF] == 0     # nothing of N-11 starts here
    finally:
        dispose(w)
