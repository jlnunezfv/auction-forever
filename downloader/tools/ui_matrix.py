"""UI capture matrix of the classic window (PR N-00) or of the new one
(``--shell new``, ShellWindow, PR N-13): plan 25 §3.2.

Opens the real MainWindow on a FICTITIOUS database (tools/ui_fake_data.py,
built in a temporary folder: nothing of a real installation is read or
written, and the network is switched off in the capture processes), and for
each of the 9 reference sizes of plan §3.2, each sub page (main_window.SUBS)
and both themes saves a QWidget.grab() PNG and a JSON report:

- does the window fit the available space (screen minus taskbar)?
- widgets out of the visible area or clipped, texts cut (QLabel / button
  whose size hint is wider than the widget), horizontal scroll bars shown;
- the main dialogs that open without side effects: do they fit? (the others
  are listed with the reason they are skipped);
- start-up time and page switch times.

Then a summary (SUMMARY.md, report.json) with a side-by-side table against
the results of the approved prototype v2.3.1 (informative only: nothing here
fails on it), and a ZIP of everything.

Sizes. The 9 sizes are available spaces (plan §3.2, corrected 22-12):
physical screen / Windows scaling = logical pixels, minus a 48 px taskbar.
The window's inside is that minus the Windows frame (title 31 px + borders
8 px, or the frame measured on a real screen).
- `--scaling qt` (default on Windows): one process per scaling with
  QT_SCALE_FACTOR = 1 / 1.25 / 1.5 and the window at the fixed logical size;
- `--scaling logical` (default elsewhere, e.g. QT_QPA_PLATFORM=offscreen):
  one process, scale 1, the window at the logical size only.

With ``--shell new`` the pages are the routes of the new tree (gui/nav.py
NEW, Lab included: the developer tools are on), the window is told the
available space of each size (ShellWindow.area_override: its dialogs fit in
it, as on a real screen), the dialogs are opened again at each size, and each
capture also reports the new window's own rules (``shell``: sidebar mode,
destinations visible, page horizontal scroll, sub page tabs, folded header
buttons). ``--compare CLASSIC_OUT,NEW_OUT`` writes SIZES.md (classic vs new vs
the prototype v2.3.1) in --out from two finished runs. ``--shell both`` runs
the classic window into OUT/classic and the new one into OUT/new, then writes
SIZES.md, SUMMARY.md, index.html (tools/ui_index.py: filters, classic and new
side by side, full size on click, checks tagged offscreen / Windows real /
manual) and ui_matrix.zip in OUT.

Each capture also lists overlapping controls (``overlaps``); the screen of
each process records its geometry, available space, devicePixelRatio,
logical and physical DPI. With QT_QPA_PLATFORM=windows (the real platform,
as in the ui-captures job) ``--scaling auto`` is ``qt``.

    python tools/ui_matrix.py --out <folder> [--sizes 1366x768@150,...]
        [--pages today/today,buy/flips] [--themes light,dark] [--no-dialogs]
        [--no-zip] [--scaling auto|qt|logical] [--hours 120] [--shell classic|new|both]
    python tools/ui_matrix.py --out <folder> --compare <classic out>,<new out>
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import zipfile
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, cast

HERE = Path(__file__).resolve().parent
DOWNLOADER = HERE.parent
for _path in (DOWNLOADER, HERE):   # auction_forever and ui_fake_data
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

import ui_index  # noqa: E402  (tools/ui_index.py: index.html and the source-tagged checks)

TASKBAR = 48            # logical px of the Windows taskbar (plan §3.2)
FRAME = (16, 39)        # assumed Windows frame: 2 x 8 px borders; 31 px title + 8 px border
THEMES = ("light", "dark")
NOTE = "FICTITIOUS DATA (tools/ui_fake_data.py): every number and name is invented."


@dataclass(frozen=True)
class Size:
    """A screen at a Windows scaling. All the derived sizes are logical px."""
    width: int          # physical screen
    height: int
    scale: float        # Windows scaling (1.0, 1.25, 1.5)

    @property
    def id(self) -> str:
        return f"{self.width}x{self.height}@{round(self.scale * 100)}"

    @property
    def logical(self) -> tuple[int, int]:
        return round(self.width / self.scale), round(self.height / self.scale)

    @property
    def available(self) -> tuple[int, int]:
        w, h = self.logical
        return w, h - TASKBAR


# The matrix of plan §3.2 (the same as the prototype v2.3.1's).
SIZES = tuple(Size(w, h, s) for w, h in ((1280, 720), (1366, 768), (1920, 1080))
              for s in (1.0, 1.25, 1.5))
SIZE_BY_ID = {s.id: s for s in SIZES}

# Results of the approved prototype v2.3.1 (docs/audit/desktop-ux/maquetas/
# v2_3_1/resultados, 21-12-2026, Playwright Chromium on fictitious data):
# metricas_v2_3_1.json (7 tasks per size, largest scroll in a task),
# scroll_9_tamanos.txt (Today: scroll to the first "Queue", Recent / Aging),
# layout_v2_3_1.json (70 screens, 4 of the 9 sizes only). Read again with
# --prototype <resultados folder>.
PROTOTYPE_V231: dict[str, dict] = {
    "1280x720@100": {"tasks_ok": "7/7", "max_task_scroll": 162, "today_scroll": [0, 0],
                     "layout_fail": 0, "hscroll": 0, "min_font_px": 10},
    "1280x720@125": {"tasks_ok": "7/7", "max_task_scroll": 405, "today_scroll": [0, 11]},
    "1280x720@150": {"tasks_ok": "7/7", "max_task_scroll": 529, "today_scroll": [100, 102]},
    "1366x768@100": {"tasks_ok": "7/7", "max_task_scroll": 114, "today_scroll": [0, 0],
                     "layout_fail": 0, "hscroll": 0, "min_font_px": 10},
    "1366x768@125": {"tasks_ok": "7/7", "max_task_scroll": 351, "today_scroll": [0, 0],
                     "layout_fail": 0, "hscroll": 0, "min_font_px": 10},
    "1366x768@150": {"tasks_ok": "7/7", "max_task_scroll": 474, "today_scroll": [68, 70],
                     "layout_fail": 1, "hscroll": 0, "min_font_px": 10},
    "1920x1080@100": {"tasks_ok": "7/7", "max_task_scroll": 0, "today_scroll": [0, 0]},
    "1920x1080@125": {"tasks_ok": "7/7", "max_task_scroll": 0, "today_scroll": [0, 0]},
    "1920x1080@150": {"tasks_ok": "7/7", "max_task_scroll": 162, "today_scroll": [0, 0]},
}


def read_prototype(folder: Path) -> dict[str, dict]:
    """PROTOTYPE_V231 read from the prototype's results folder."""
    metrics = json.loads((folder / "metricas_v2_3_1.json").read_text(encoding="utf-8"))
    out: dict[str, dict] = {}
    for r in metrics["rows"]:
        key = f"{r['res']}@{r['zoom']}"
        row = out.setdefault(key, {"ok": 0, "n": 0, "max_task_scroll": 0})
        row["n"] += 1
        row["ok"] += bool(r["ok"])
        row["max_task_scroll"] = max(row["max_task_scroll"], r["scroll"])
    lines = [line for line in (folder / "scroll_9_tamanos.txt").read_text(
        encoding="utf-8").splitlines() if line.strip()]
    recent, aging = json.loads(lines[1]), json.loads(lines[3])   # the v2.3.1 lines
    layout = json.loads((folder / "layout_v2_3_1.json").read_text(encoding="utf-8"))["report"]
    for key, row in out.items():
        row["tasks_ok"] = f"{row.pop('ok')}/{row.pop('n')}"
        row["today_scroll"] = [recent[key], aging[key]]
        if key in layout:
            one = layout[key]
            row["layout_fail"] = sum(len(v) for v in one["fail"].values())
            row["hscroll"] = len(one["hscroll"])
            row["min_font_px"] = one["minFont"]
    return out


# -- the capture process (Qt) ---------------------------------------------------

def _block_network() -> None:
    """No request leaves a capture process (Wowhead names, API, GitHub)."""
    import socket
    import urllib.request

    plain_connect = socket.socket.connect

    def connect(sock, address):
        if isinstance(address, tuple):   # an internet address (local sockets are paths)
            raise OSError("network disabled in ui_matrix (fictitious data only)")
        return plain_connect(sock, address)

    socket.socket.connect = connect  # type: ignore[method-assign]

    def refuse(*_a, **_k):
        raise OSError("network disabled in ui_matrix (fictitious data only)")

    urllib.request.urlopen = refuse  # type: ignore[assignment]
    from auction_forever import wowhead
    wowhead.fetch_name = lambda *_a, **_k: None  # type: ignore[assignment]


def _pump(app, seconds: float = 0.0) -> None:
    end = time.perf_counter() + seconds
    while True:
        app.processEvents()
        if time.perf_counter() >= end:
            return
        time.sleep(0.005)


def _finish_text_layout(window) -> None:
    """Qt lays out a long rich text (Formulas & methodology, 45 000 px) in
    chunks while idle; until the last chunk its width can be the one before
    the vertical scroll bar appeared, and the text scrolls sideways by the
    bar's width (14 px) for a moment. Lay the visible texts out completely,
    so the capture measures the text as the player sees it."""
    from PySide6.QtWidgets import QApplication, QTextEdit

    texts = [t for t in window.findChildren(QTextEdit) if t.isVisible()]
    for text in texts:
        text.document().idealWidth()      # ends the incremental layout
    if texts:
        for _ in range(2):
            QApplication.processEvents()


def _settle(app, window, pages=None, timeout: float = 30.0) -> bool:
    """Wait until the pages (default: all) have shown their data. False on timeout."""
    pages = list(window.pages.values()) if pages is None else pages
    end = time.perf_counter() + timeout
    while time.perf_counter() < end:
        app.processEvents()
        if all(p.loading.isHidden() for p in pages):
            for _ in range(3):
                app.processEvents()
            _finish_text_layout(window)
            return True
        time.sleep(0.005)
    return False


def _describe(w) -> dict:
    from PySide6.QtWidgets import QAbstractButton, QLabel, QLineEdit

    text = ""
    if isinstance(w, (QLabel, QAbstractButton)):
        text = w.text()
    elif isinstance(w, QLineEdit):
        text = w.placeholderText() or w.text()
    text = " ".join(text.replace("<", " <").split())
    out = {"class": type(w).__name__, "name": w.objectName(), "text": text[:60]}
    page = w.parentWidget()
    while page is not None and page.objectName() != "Page":
        page = page.parentWidget()
    key = getattr(page, "key", "") if page is not None else ""
    if key:
        out["page"] = key
    return out


def _xywh(r) -> list[int]:
    return [r.x(), r.y(), r.width(), r.height()]


def _rect_in(w, root):
    from PySide6.QtCore import QPoint, QRect

    return QRect(w.mapTo(root, QPoint(0, 0)), w.size())


def analyse(root, area) -> dict:
    """The widgets of `root` (a window or dialog) seen in `area` (a QRect in
    root's coordinates: the part of it on the available space).

    - outside: a control, text or scroll area with no part visible, cut by
      the window / available space ("window") or by a parent ("parent");
    - clipped: the same, partly visible;
    - scroll_needed: inside a scroll area and not fully in view: reachable
      by scrolling (the scroll area itself is checked as above);
    - covered: a control whose centre, on the window, belongs to another
      widget drawn over it (QWidget.childAt of the top-level window at the
      control's centre is neither the control nor one of its children);
    - truncated: QLabel / button / check box whose size hint is wider than it
      (labels that wrap are not counted);
    - hscroll: scroll areas and tables showing a horizontal scroll bar;
    - vscroll_px: the largest vertical scroll range of a scroll area that is
      not a table (how much of a page is below the fold);
    - min_font_px: the smallest text shown."""
    from PySide6.QtGui import QFontInfo
    from PySide6.QtWidgets import (QAbstractButton, QAbstractItemView, QAbstractScrollArea,
                                   QAbstractSlider, QAbstractSpinBox, QCheckBox, QComboBox,
                                   QLabel, QLineEdit, QPushButton, QRadioButton, QScrollBar,
                                   QTabBar, QTextEdit, QPlainTextEdit, QWidget)

    controls = (QAbstractButton, QLineEdit, QComboBox, QAbstractSpinBox, QTabBar,
                QAbstractScrollArea, QAbstractSlider)
    compound = (QAbstractSpinBox, QComboBox, QTabBar, QScrollBar)  # their insides are theirs
    texts = (QLabel, QPushButton, QCheckBox, QRadioButton)
    out: dict = {"outside": [], "clipped": [], "scroll_needed": 0, "covered": [],
                 "truncated": [], "hscroll": [], "vscroll_px": 0, "min_font_px": None,
                 "checked": 0, "overlaps": []}
    placed: list[tuple] = []   # (widget, rect) of the controls and texts with a visible part
    for w in root.findChildren(QAbstractScrollArea):
        if not w.isVisible():
            continue
        bar = w.horizontalScrollBar()
        if bar.isVisible() and bar.maximum() > 0:
            kind = ("table" if isinstance(w, QAbstractItemView) else
                    "text" if isinstance(w, (QTextEdit, QPlainTextEdit)) else "area")
            # a table scrolls per column by default: its bar counts columns, not px
            header = getattr(w, "horizontalHeader", lambda: None)()
            px = (header.length() - w.viewport().width() if header is not None
                  else bar.maximum())
            out["hscroll"].append(dict(_describe(w), kind=kind, range_px=max(px, 0),
                                       range_steps=bar.maximum()))
        vbar = w.verticalScrollBar()
        if not isinstance(w, QAbstractItemView) and vbar.isVisible():
            out["vscroll_px"] = max(out["vscroll_px"], vbar.maximum())
    for w in root.findChildren(QWidget):
        if w is root or not isinstance(w, controls + texts) or not w.isVisibleTo(root):
            continue
        if w.width() <= 0 or w.height() <= 0:
            continue
        if isinstance(w, QLabel) and not w.text().strip():
            continue
        parent, inside_compound = w.parentWidget(), False
        while parent is not None and parent is not root:
            if isinstance(parent, compound):
                inside_compound = True
                break
            parent = parent.parentWidget()
        if inside_compound or isinstance(w, QScrollBar):
            continue
        out["checked"] += 1
        rect = _rect_in(w, root)
        # Inside a scroll area's viewport, the scroll area decides: the widget
        # is reachable by scrolling, and the scroll area (the outermost one)
        # is checked itself. Elsewhere every parent and the area can cut it.
        clip, in_viewport = area, False
        p = w.parentWidget()
        while p is not None and p is not root:
            holder = p.parentWidget()
            if isinstance(holder, QAbstractScrollArea) and holder.viewport() is p:
                in_viewport = True
            clip = clip.intersected(_rect_in(p, root))
            p = holder
        if in_viewport:
            if not clip.contains(rect):
                out["scroll_needed"] += 1
        elif not clip.contains(rect):
            item = dict(_describe(w), rect=_xywh(rect),
                        cut_by="window" if not area.contains(rect) else "parent")
            out["outside" if clip.intersected(rect).isEmpty() else "clipped"].append(item)
        if not clip.intersected(rect).isEmpty():   # its visible part (scrolled: in view)
            placed.append((w, clip.intersected(rect)))
        if isinstance(w, controls) and clip.contains(rect.center()):
            over = _covered_by(w)
            if over is not None:
                out["covered"].append(dict(_describe(w), rect=_xywh(rect),
                                           covered_by=_describe(over)))
        if isinstance(w, texts):
            px = QFontInfo(w.font()).pixelSize()
            if out["min_font_px"] is None or px < out["min_font_px"]:
                out["min_font_px"] = px
            if isinstance(w, QLabel) and w.wordWrap():
                continue
            hint = w.sizeHint().width()
            if hint > w.width() + 1:
                out["truncated"].append(dict(_describe(w), hint=hint, width=w.width()))
    out["overlaps"] = overlaps(placed)
    return out


OVERLAP_MIN_PX = 3   # both sides of the common part, so that touching borders do not count


def overlaps(placed: list[tuple]) -> list[dict]:
    """Pairs of controls / texts drawn over each other: the visible parts of
    their rectangles (in the root's coordinates, cut by their parents and
    scroll viewports) share at least 3×3 px and neither contains the
    other as a parent (a button's label, a scroll area's contents). Labels
    that are a control's buddy are still counted: they should sit beside it."""
    found = []
    items = [(w, (r.left(), r.top(), r.right(), r.bottom())) for w, r in placed]
    items.sort(key=lambda it: it[1][0])
    for i, (a, ra) in enumerate(items):
        for b, rb in items[i + 1:]:
            if rb[0] > ra[2] - OVERLAP_MIN_PX + 1:
                break      # sorted by left edge: nothing further right can overlap a
            w = min(ra[2], rb[2]) - max(ra[0], rb[0]) + 1
            h = min(ra[3], rb[3]) - max(ra[1], rb[1]) + 1
            if w < OVERLAP_MIN_PX or h < OVERLAP_MIN_PX:
                continue
            if a.isAncestorOf(b) or b.isAncestorOf(a):
                continue
            found.append({"a": _describe(a), "b": _describe(b), "px": [w, h]})
    return found


def _covered_by(w):
    """The widget drawn over the centre of `w` (None: `w` itself, one of its
    children, or a parent that lets the clicks through, is there)."""
    from PySide6.QtCore import QPoint

    top = w.window()
    centre = w.mapTo(top, QPoint(w.width() // 2, w.height() // 2))
    hit = top.childAt(centre)
    if hit is None or hit is w or w.isAncestorOf(hit) or hit.isAncestorOf(w):
        return None
    return hit


def _frame(window, real_screen: bool) -> tuple[tuple[int, int], str]:
    """The window frame: measured on a real screen, else the Windows one
    assumed by plan §3.2 (offscreen invents a small frame of its own)."""
    if not real_screen:
        return FRAME, "assumed"
    fg, g = window.frameGeometry(), window.geometry()
    dw, dh = fg.width() - g.width(), fg.height() - g.height()
    if dw > 0 and dh > 0:
        return (dw, dh), "measured"
    return FRAME, "assumed"


def _area(widget, size: Size, frame):
    from PySide6.QtCore import QRect

    aw, ah = size.available
    return QRect(0, 0, min(widget.width(), aw - frame[0]), min(widget.height(), ah - frame[1]))


def _window_origin(frame) -> tuple[int, int]:
    """Where the tool places the window's inside on the available space (its
    frame at the top-left corner)."""
    return frame[0] // 2, frame[1] - frame[0] // 2


def _dialog_place(dialog, window, size: Size, frame):
    """The dialog's place on the available space of `size` (logical px, the
    available space's top-left = 0,0), modelled as Qt places it: centred on
    the window (placed at the top-left, at its actual size), then moved
    inside the available space when it fits (QDialog.adjustPosition). A
    dialog that was moved on purpose (WA_Moved) keeps its offset from the
    window instead. Returns the QRect of its inside, its area on the
    available space in its own coordinates, and the report entry."""
    from PySide6.QtCore import QRect, Qt

    aw, ah = size.available
    wx, wy = _window_origin(frame)
    dw, dh = dialog.width() + frame[0], dialog.height() + frame[1]   # with its frame
    if dialog.testAttribute(Qt.WidgetAttribute.WA_Moved):
        offset = dialog.pos() - window.pos()
        fx, fy = wx - frame[0] // 2 + offset.x(), wy - (frame[1] - frame[0] // 2) + offset.y()
        moved = True
    else:
        ww, wh = window.width() + frame[0], window.height() + frame[1]
        fx = wx - frame[0] // 2 + (ww - dw) // 2
        fy = wy - (frame[1] - frame[0] // 2) + (wh - dh) // 2
        # adjustPosition: kept on the available space where it can be
        fx = max(0, min(fx, aw - dw)) if dw <= aw else 0
        fy = max(0, min(fy, ah - dh)) if dh <= ah else 0
        moved = False
    outer = QRect(fx, fy, dw, dh)
    inside = QRect(fx + frame[0] // 2, fy + frame[1] - frame[0] // 2, dialog.width(),
                   dialog.height())
    screen = QRect(0, 0, aw, ah)
    visible = screen.intersected(inside).translated(-inside.x(), -inside.y())
    off = [max(0, -outer.left()), max(0, -outer.top()), max(0, outer.right() - screen.right()),
           max(0, outer.bottom() - screen.bottom())]
    entry = {"position": [fx, fy], "moved": moved, "on_available": screen.contains(outer),
             "off_px": off}
    return visible, entry


def min_size(widget) -> tuple[int, int]:
    """The minimum size Qt enforces on ``widget`` (like Qt's qSmartMinSize): per
    dimension the explicit ``minimumSize()`` when one is set (non-zero), else
    ``minimumSizeHint()`` (0 when the hint is invalid). N-00 review 2 P3-2: an
    explicit minimum can differ from the hint, in either direction."""
    explicit, hint = widget.minimumSize(), widget.minimumSizeHint()
    return (explicit.width() if explicit.width() > 0 else max(0, hint.width()),
            explicit.height() if explicit.height() > 0 else max(0, hint.height()))


def _fit(w: int, h: int, size: Size, frame) -> dict:
    aw, ah = size.available
    over = [max(0, w + frame[0] - aw), max(0, h + frame[1] - ah)]
    return {"fits": over == [0, 0], "overflow_px": over}


def _dialog_entry(dialog, window, size: Size, frame, hint) -> dict:
    """A dialog at one size: does its size fit, is it placed on the available
    space (_dialog_place), and its controls outside / clipped / covered."""
    area, place = _dialog_place(dialog, window, size, frame)
    entry = dict(_fit(dialog.width(), dialog.height(), size, frame),
                 minimum_fits=_fit(hint.width(), hint.height(), size, frame)["fits"], **place)
    entry["fits"] = entry["fits"] and place["on_available"]
    entry.update({k: v for k, v in analyse(dialog, area).items()
                  if k in ("outside", "clipped", "covered")})
    return entry


def _dialog_entry_new(dialog, size: Size, frame) -> dict:
    """A dialog of the new window at one size: placed by the window itself
    (gui/fit.py fit_dialog, in the available space at 0,0): does it fit, and
    are its buttons visible (not cut, and not inside the scrolled content)."""
    from PySide6.QtCore import QRect
    from PySide6.QtWidgets import QAbstractScrollArea, QDialogButtonBox, QPushButton

    aw, ah = size.available
    g = dialog.geometry()
    left, top = frame[0] // 2, frame[1] - frame[0] // 2
    outer = QRect(g.x() - left, g.y() - top, g.width() + frame[0], g.height() + frame[1])
    screen = QRect(0, 0, aw, ah)
    visible = screen.intersected(g).translated(-g.x(), -g.y())
    entry = dict(_fit(g.width(), g.height(), size, frame), position=[outer.x(), outer.y()],
                 moved=False, on_available=screen.contains(outer),
                 off_px=[max(0, -outer.left()), max(0, -outer.top()),
                         max(0, outer.right() - screen.right()),
                         max(0, outer.bottom() - screen.bottom())],
                 size=[g.width(), g.height()])
    entry["fits"] = entry["fits"] and entry["on_available"]
    entry.update({k: v for k, v in analyse(dialog, visible).items()
                  if k in ("outside", "clipped", "covered", "hscroll")})

    def in_scroll(w) -> bool:
        p = w.parentWidget()
        while p is not None and p is not dialog:
            if isinstance(p, QAbstractScrollArea):
                return True
            p = p.parentWidget()
        return False

    buttons = [b for b in dialog.findChildren(QPushButton) if b.isVisibleTo(dialog)]
    boxes = dialog.findChildren(QDialogButtonBox)
    cut = {i["text"] for i in entry["outside"] + entry["clipped"]
           if i["class"] == "QPushButton"}
    entry["buttons"] = len([b for b in buttons if not in_scroll(b)])
    entry["buttons_visible"] = not cut and not any(in_scroll(b) for b in boxes)
    entry["scrolls"] = dialog.findChild(QAbstractScrollArea, "DialogScroll") is not None
    return entry


def fit_tables(page) -> list[dict]:
    """UX N-25 (design 30 §2.6, "P1 visible"): every table of the page fitted by
    a ColumnFit: each P1 column shown, at least its minimum width, its header
    not cut and inside the viewport; the table's sideways scroll; the columns
    hidden for lack of room. [] while no page uses ColumnFit (N-20, N-23)."""
    from auction_forever.gui.widgets import DataTable

    out = []
    for table in page.findChildren(DataTable):
        cf = getattr(table, "fit", None)
        if cf is None or not table.isVisible():
            continue
        view = table.view
        header = view.horizontalHeader()
        right = view.viewport().width()
        missing = []
        for i, col in enumerate(table.cols):
            if not cf.essential(col.key):
                continue
            size = header.sectionSize(i)
            if (view.isColumnHidden(i) or size < cf.rules[col.key].min_width
                    or size < header.fontMetrics().horizontalAdvance(col.title) + 12
                    or (not cf.all_columns
                        and header.sectionViewportPosition(i) + size > right)):
                missing.append(col.key)
        out.append({"table": table.key, "p1": len(cf.essential_keys()), "p1_missing": missing,
                    "hscroll_px": view.horizontalScrollBar().maximum(),
                    "hidden": len(cf.hidden()), "all_columns": cf.all_columns})
    return out


def shell_checks(window) -> dict:
    """The new window's own rules at the size shown (plan §3.2, N-13)."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QAbstractButton

    page = window.current_page()
    scroll = window.stack.scroll_of(page)
    out: dict = {"side_mode": window._side_mode}
    if scroll is not None:
        bar = scroll.horizontalScrollBar()
        out["page_hscroll_px"] = bar.maximum() if bar.isVisible() else 0
        out["page_min_width"] = page.minimumSizeHint().width()
        out["viewport_width"] = scroll.viewport().width()
        out["folded"] = [b.text() for b in scroll.fold.folded]
        out["fit_tables"] = fit_tables(page)
        # a page with a vertical scroll area of its own inside the page's scroll:
        # two nested vertical scrolls (the hosted Settings pages, until N-33)
        from PySide6.QtWidgets import QScrollArea
        out["nested_vscroll"] = sum(
            1 for inner in page.findChildren(QScrollArea)
            if inner is not scroll and inner.isVisible()
            and inner.verticalScrollBar().maximum() > 0)
    # every destination can be seen: in the sidebar, or in the overlay ☰ opens
    opened = False
    if window._side_mode == "overlay" and not window._overlay_open:
        window.toggle_sidebar()
        opened = True
    nav = window.nav
    view = nav.viewport().rect()
    rows = [i for i in range(nav.count()) if not nav.item(i).isHidden()
            and nav.item(i).data(Qt.UserRole) is not None]
    out["destinations"] = len(rows)
    out["destinations_visible"] = sum(view.contains(nav.visualItemRect(nav.item(i)))
                                      for i in rows) if window.sidebar.isVisible() else 0
    if opened:
        window._close_overlay()
    tabs = []
    for name, bar, more, holder in (("subnav", window.subnav, window.subnav_more,
                                     window.subnav_holder),
                                    ("hostbar", window.hostbar, window.hostbar_more,
                                     window.hostbar_holder)):
        if not holder.isVisible():
            continue
        shown = [i for i in range(bar.count()) if bar.isTabVisible(i)]
        menu = len(more.menu().actions()) if more.isVisible() else 0
        right = max((bar.tabRect(i).right() for i in shown), default=0)
        tabs.append({"bar": name, "tabs": bar.count(), "shown": len(shown), "in_menu": menu,
                     "all_reachable": len(shown) + menu == bar.count(),
                     "inside": bar.mapTo(holder, bar.rect().topLeft()).x() + right
                     <= holder.width(),
                     "current_shown": bar.currentIndex() in shown})
    out["tabs"] = tabs
    out["top_bar_buttons_cut"] = [b.text() for b in window.top_bar.findChildren(QAbstractButton)
                                  if b.isVisibleTo(window.top_bar)
                                  and b.geometry().right() > window.top_bar.width()]
    return out


def _save(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")


def _dialogs(app, window) -> list[tuple[str, Any, str]]:
    """The main dialogs that open without side effects: (name, dialog or
    None, reason it is skipped). Each is opened as the app opens it and
    closed again without accepting."""
    from PySide6.QtWidgets import QToolButton

    from auction_forever.gui.page_auctions import AuctionDialog, BookDialog
    from auction_forever.gui.page_item import AlertDialog
    from auction_forever.gui.page_portfolio import TradeDialog

    found: list[tuple[str, Any, str]] = []
    pages = window.pages
    found.append(("setup_wizard", pages["settings"].open_setup(), ""))
    found.append(("trade_buy", TradeDialog(pages["portfolio"], "Record a purchase",
                                           "Earthroot", 20, 140, 180, "buy"), ""))
    found.append(("trade_shopping_exception", TradeDialog(
        pages["portfolio"], "Add to the buy list", "Arthas' Tears", 40, 900, 1300, "shopping",
        "The app does not recommend this flip: it fails a flip check (see Why not)<br>Adding it"
        " is your own decision (a manual exception): the reason is kept in the entry's note."),
        ""))
    found.append(("price_alert", AlertDialog(window, "Arthas' Tears", 900, 0.2), ""))
    window.go("results/accuracy")
    _settle(app, window)
    buttons = [b for b in pages["checks"].findChildren(QToolButton, "InfoButton")]
    if buttons:
        buttons[0].click()
        found.append(("check_info", getattr(pages["checks"], "dialog", None), ""))
    else:
        found.append(("check_info", None, "no check with an explanation on App accuracy"))
    from auction_forever import dbfiles
    conn = dbfiles.connect_ro(window.shared.data.db_path)
    try:
        row = conn.execute("SELECT region, house_id, auction_id, item_id, last_seen, suffix"
                           " FROM auctions ORDER BY last_seen DESC, auction_id LIMIT 1").fetchone()
    finally:
        conn.close()
    if row:
        region, house, auction, item, seen, suffix = row
        found.append(("auction", AuctionDialog(pages["auctions"], region, house, auction, seen,
                                               window), ""))
        found.append(("order_book", BookDialog(pages["auctions"], {
            "region": region, "house_id": house, "auction_id": auction, "item_id": item,
            "suffix": suffix or ""}, seen), ""))
    found.append(("reconfigure", None, "needs a computed check verdict (App accuracy); its"
                                       " Save button writes the settings"))
    found.append(("validation_dialogs", None, "built inside a modal exec() whose result is acted"
                                              " on at once (page_validation.py)"))
    found.append(("confirmations", None, "QMessageBox confirmations run their action when"
                                         " answered (delete, export, clear database)"))
    return found


def shell_pages(shell: str) -> dict[str, tuple[str, str]]:
    """The pages of a window: route -> (label, page key shown first)."""
    if shell == "new":
        from auction_forever.gui import nav

        return {r: (s.label, s.page) for r, s in nav.NEW_ROUTES.items() if s.visible}
    from auction_forever.gui.main_window import SUBS

    return {sid: (v[2], v[3]) for sid, v in SUBS.items()}


def _new_dialogs(app, window, sizes: list[Size], frame, theme: str, out: Path) -> list[dict]:
    """The dialogs of _dialogs in the new window, shown again at each size
    (the window fits them in the available space when they are shown)."""
    from PySide6.QtCore import QRect

    entries = []
    found = _dialogs(app, window)
    for name, dialog, reason in found:
        entry: dict = {"name": name, "theme": theme}
        if dialog is None:
            entry["skipped"] = reason
        else:
            entry.update({"title": dialog.windowTitle(), "size": [dialog.width(),
                                                                 dialog.height()],
                          "minimum": list(min_size(dialog)), "per_size": {}})
        entries.append(entry)
    for size in sizes:
        aw, ah = size.available
        window.area_override = (QRect(0, 0, aw, ah), frame)
        window.move(*_window_origin(frame))
        window.resize(aw - frame[0], ah - frame[1])
        _pump(app, 0.05)
        for (name, dialog, _reason), entry in zip(found, entries):
            if dialog is None:
                continue
            dialog.hide()
            dialog.show()
            _pump(app, 0.1)
            stem = out / "captures" / "dialogs" / size.id / theme / name
            stem.parent.mkdir(parents=True, exist_ok=True)
            dialog.grab().save(str(stem) + ".png")
            entry["per_size"][size.id] = _dialog_entry_new(dialog, size, frame)
    for (_name, dialog, _reason) in found:
        if dialog is not None:
            dialog.reject()
    _pump(app, 0.05)
    return entries


def run_worker(args) -> None:
    """One process: one Windows scaling (QT_SCALE_FACTOR set by the parent)."""
    from PySide6.QtWidgets import QApplication

    _block_network()
    from auction_forever import buylist
    from auction_forever.config import Config
    from auction_forever.gui.core import Shared
    from PySide6.QtCore import QRect

    from auction_forever.gui import host
    from auction_forever.gui.main_window import MainWindow
    from auction_forever.gui.shell import ShellWindow
    from auction_forever.gui.theme import apply_theme
    from auction_forever.prefs import Prefs

    import ui_fake_data

    import logging
    import offscreen_fonts

    offscreen_fonts.apply()   # offscreen on Windows: real fonts, not boxes (before QApplication)

    errors: list[str] = []   # the app's errors (log records), reported with the capture

    class Collect(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            errors.append(f"{record.name}: {record.getMessage().splitlines()[0][:200]}")

    logging.getLogger().addHandler(Collect(logging.ERROR))
    out = Path(args.out)
    sizes = [SIZE_BY_ID[s] for s in args.sizes.split(",")]
    new = args.shell == "new"
    known = shell_pages(args.shell)
    pages = list(known) if args.pages == "all" else args.pages.split(",")
    app = cast(QApplication, QApplication.instance() or QApplication([sys.argv[0]]))
    app.setApplicationName("Auction Forever (ui_matrix, fictitious data)")
    screen = app.primaryScreen()
    env_scale = os.environ.get("QT_SCALE_FACTOR", "")
    result: dict = {
        "platform": app.platformName(), "qt_scale_factor": env_scale or None,
        "screen": {"geometry": _xywh(screen.geometry()),
                   "available": _xywh(screen.availableGeometry()),
                   "device_pixel_ratio": screen.devicePixelRatio(),
                   "logical_dpi": screen.logicalDotsPerInch(),
                   "physical_dpi": screen.physicalDotsPerInch(), "name": screen.name(),
                   "screens": len(app.screens())},
        "runs": [], "captures": [], "dialogs": []}
    real_screen = app.platformName() not in ("offscreen", "minimal")
    for theme in args.themes.split(","):
        work = Path(tempfile.mkdtemp(prefix=f"ui_matrix_{theme}_"))
        try:
            shutil.copytree(args.db, work, dirs_exist_ok=True)
            prefs = Prefs(work / "prefs.json")
            prefs["market"] = ui_fake_data.MARKET
            prefs["theme"] = theme
            prefs["setup_done"] = True
            prefs[buylist.PREF_KEY] = True   # the one-time B1 notice was seen already
            if new:
                prefs[host.DEV_TOOLS_PREF] = True   # Lab is measured too
            apply_theme(app, theme)
            shared = Shared(work / "history.db", prefs, region=ui_fake_data.REGION)
            cfg = Config(client_id="fictitious", client_secret="fictitious")
            shared.actions.update({"config": lambda cfg=cfg: cfg, "save_config": lambda _c: "",
                                   "interval": lambda: 15, "progress": lambda: None})
            t0 = time.perf_counter()
            window = (ShellWindow if new else MainWindow)(shared)
            built = time.perf_counter()
            window.show()
            settled = _settle(app, window)
            startup = time.perf_counter()
            start_errors = list(errors)
            frame, frame_source = _frame(window, real_screen)
            default = window.size()
            run = {"theme": theme, "build_ms": round((built - t0) * 1000),
                   "startup_ms": round((startup - t0) * 1000), "startup_settled": settled,
                   "startup_errors": start_errors,
                   "default_window": [default.width(), default.height()],
                   "frame": list(frame), "frame_source": frame_source,
                   "minimum_window": list(min_size(window)),
                   # the stack of pages is as large as its largest page
                   "page_minimums": {k: list(min_size(p)) for k, p in window.pages.items()},
                   "default_fits": {s.id: _fit(default.width(), default.height(), s, frame)
                                    for s in sizes}}
            result["runs"].append(run)
            seen_pages: set[str] = set()
            for size in sizes:
                aw, ah = size.available
                want = (aw - frame[0], ah - frame[1])
                window.showNormal()
                if new:   # the window and its dialogs fit this available space
                    window.area_override = (QRect(0, 0, aw, ah), frame)
                    window.move(*_window_origin(frame))
                window.resize(*want)
                if real_screen:
                    top = screen.availableGeometry().topLeft()
                    window.move(top.x() + frame[0] // 2, top.y() + frame[1] - frame[0] // 2)
                _settle(app, window)
                _pump(app, 0.05)
                for sid in pages:
                    cold = known[sid][1] not in seen_pages
                    seen_pages.add(known[sid][1])
                    errors.clear()
                    t1 = time.perf_counter()
                    window.go(sid)
                    ok = _settle(app, window, [window.current_page()])
                    switched = time.perf_counter()
                    _settle(app, window)
                    t2 = time.perf_counter()
                    pixmap = window.grab()
                    grab_ms = round((time.perf_counter() - t2) * 1000)
                    stem = out / "captures" / size.id / theme / sid.replace("/", "_")
                    stem.parent.mkdir(parents=True, exist_ok=True)
                    pixmap.save(str(stem) + ".png")
                    actual = window.size()
                    min_w, min_h = min_size(window)
                    # Qt cannot make the window smaller than its minimum; any
                    # other difference was made by the system (e.g. Windows
                    # clamps a window to the screen, possibly below its minimum)
                    expected = (max(want[0], min_w), max(want[1], min_h))
                    report = {
                        "note": NOTE, "size": size.id, "screen_physical": [size.width, size.height],
                        "scale": size.scale, "logical": list(size.logical),
                        "available": list(size.available), "theme": theme, "page": sid,
                        "label": known[sid][0], "requested_window": list(want),
                        "actual_window": [actual.width(), actual.height()],
                        "frame": list(frame), "frame_source": frame_source,
                        "size_differs": [actual.width(), actual.height()] != list(want),
                        "expected_window": list(expected),
                        # smaller than Qt allows: clamped by the system (larger
                        # only means Qt kept a larger minimum of an earlier page)
                        "runner_clamped": actual.width() < expected[0]
                        or actual.height() < expected[1],
                        "below_minimum": actual.width() < min_w or actual.height() < min_h,
                        **_fit(actual.width(), actual.height(), size, frame),
                        "png": stem.name + ".png", "png_px": [pixmap.width(), pixmap.height()],
                        "switch_ms": round((switched - t1) * 1000), "first_visit": cold,
                        "loaded": ok, "grab_ms": grab_ms, "app_errors": list(errors),
                        **analyse(window, _area(window, size, frame)),
                    }
                    if new:
                        report["shell"] = shell_checks(window)
                    if real_screen:   # the window as placed on the runner's real screen
                        report["frame_geometry"] = _xywh(window.frameGeometry())
                        report["screen_geometry"] = _xywh(screen.geometry())
                        report["screen_available"] = _xywh(screen.availableGeometry())
                    _save(Path(str(stem) + ".json"), report)
                    result["captures"].append(report)
            if not args.no_dialogs and new:
                result["dialogs"] += _new_dialogs(app, window, sizes, frame, theme, out)
            elif not args.no_dialogs:
                for name, dialog, reason in _dialogs(app, window):
                    entry: dict = {"name": name, "theme": theme}
                    if dialog is None:
                        entry["skipped"] = reason
                        result["dialogs"].append(entry)
                        continue
                    dialog.show()
                    _pump(app, 0.1)
                    _settle(app, window)
                    d = dialog.size()
                    hint = type(d)(*min_size(dialog))   # explicit minimum, else the hint
                    if hint.isNull():   # e.g. QWizard (no valid hint): its minimum is its size
                        hint = d
                    stem = out / "captures" / "dialogs" / f"scale{round((float(env_scale or 1)) * 100)}" \
                        / theme / name
                    stem.parent.mkdir(parents=True, exist_ok=True)
                    dialog.grab().save(str(stem) + ".png")
                    entry.update({
                        "title": dialog.windowTitle(), "size": [d.width(), d.height()],
                        "minimum": [hint.width(), hint.height()], "png": stem.name + ".png",
                        "per_size": {s.id: _dialog_entry(dialog, window, s, frame, hint)
                                     for s in sizes}})
                    if real_screen:
                        fg = dialog.frameGeometry()
                        entry["on_screen"] = screen.availableGeometry().contains(fg)
                        entry["frame_geometry"] = _xywh(fg)
                    _save(Path(str(stem) + ".json"), dict(entry, note=NOTE))
                    result["dialogs"].append(entry)
                    dialog.reject()
                    _pump(app, 0.05)
            window.close()
            window.deleteLater()
            _pump(app, 0.1)
        finally:
            shutil.rmtree(work, ignore_errors=True)
    _save(Path(args.result), result)


# -- the summary ----------------------------------------------------------------

def _ms(values: list[int]) -> str:
    if not values:
        return "-"
    return f"{round(statistics.median(values))} / {max(values)}"


def summarise(results: list[dict], sizes: list[Size], prototype: dict[str, dict],
              meta: dict) -> tuple[str, dict]:
    """SUMMARY.md and the aggregated report from the capture processes."""
    captures = [c for r in results for c in r["captures"]]
    dialogs = [d for r in results for d in r["dialogs"]]
    runs = [dict(run, process=r["qt_scale_factor"] or "1", platform=r["platform"], screen=r["screen"])
            for r in results for run in r["runs"]]
    per_size: dict[str, dict] = {}
    for size in sizes:
        rows = [c for c in captures if c["size"] == size.id]
        if not rows:
            continue
        opened = [d for d in dialogs if "per_size" in d]
        fits = [d for d in opened if d["per_size"].get(size.id, {}).get("fits")]
        per_size[size.id] = {
            "available": "×".join(map(str, size.available)),
            "window": "×".join(map(str, rows[0]["actual_window"])),
            "fits": all(c["fits"] for c in rows),
            # the part of the window on the available space (width x height)
            "visible": "×".join(f"{min(100, round(100 * r / a))} %" for r, a in zip(
                rows[0]["requested_window"], rows[0]["actual_window"])),
            "captures": len(rows),
            "with_outside": sum(bool(c["outside"]) for c in rows),
            "with_clipped": sum(bool(c["clipped"]) for c in rows),
            "outside": sum(len(c["outside"]) for c in rows),
            "clipped": sum(len(c["clipped"]) for c in rows),
            "covered": sum(len(c.get("covered", [])) for c in rows),
            "with_covered": sum(bool(c.get("covered")) for c in rows),
            "size_differs": sum(bool(c.get("size_differs")) for c in rows),
            "runner_clamped": sum(bool(c.get("runner_clamped")) for c in rows),
            "truncated": sum(len(c["truncated"]) for c in rows),
            "with_truncated": sum(bool(c["truncated"]) for c in rows),
            "with_hscroll": sum(bool(c["hscroll"]) for c in rows),
            "hscroll_tables": sum(sum(h["kind"] == "table" for h in c["hscroll"]) for c in rows),
            "hscroll_areas": sum(sum(h["kind"] != "table" for h in c["hscroll"]) for c in rows),
            "today_vscroll": max((c["vscroll_px"] for c in rows if c["page"] == "today/today"),
                                 default=None),
            "min_font_px": min((c["min_font_px"] for c in rows if c["min_font_px"]), default=None),
            "dialogs_fit": f"{len(fits)}/{len(opened)}",
            "dialog_buttons_visible": sum(bool(d["per_size"].get(size.id, {}).get(
                "buttons_visible")) for d in opened),
            "switch_ms": _ms([c["switch_ms"] for c in rows if not c["first_visit"]]),
        }
        shell = [c for c in rows if "shell" in c]
        if shell:
            per_size[size.id].update({
                "side_mode": sorted({c["shell"]["side_mode"] for c in shell}),
                "page_hscroll": sorted({c["page"] for c in shell
                                        if c["shell"].get("page_hscroll_px")}),
                "destinations_ok": all(c["shell"]["destinations_visible"]
                                       == c["shell"]["destinations"] for c in shell),
                "tabs_ok": all(t["all_reachable"] and t["inside"] and t["current_shown"]
                               for c in shell for t in c["shell"]["tabs"]),
                "tabs_in_menu": max((t["in_menu"] for c in shell for t in c["shell"]["tabs"]),
                                    default=0),
                "folded_pages": sorted({c["page"] for c in shell if c["shell"].get("folded")}),
                "top_bar_cut": sum(bool(c["shell"]["top_bar_buttons_cut"]) for c in shell),
                "nested_vscroll": sorted({c["page"] for c in shell
                                          if c["shell"].get("nested_vscroll")}),
                # N-25: pages whose ColumnFit tables do not show every P1 column
                "p1_missing": sorted({c["page"] for c in shell
                                      for t in c["shell"].get("fit_tables", [])
                                      if t["p1_missing"]}),
                "fit_tables": sum(len(c["shell"].get("fit_tables", [])) for c in shell),
            })
    lines = [
        ("# UI matrix of the new window (N-13)" if meta.get("shell") == "new"
         else "# UI matrix of the classic window (N-00)"), "",
        f"_{NOTE} Generated {meta['generated']} by `downloader/tools/ui_matrix.py`"
        f" (platform `{meta['platform']}`, scaling `{meta['scaling']}`)._", "",
        f"Sizes: {len(per_size)} · pages: {meta['pages']} · themes: {meta['themes']} ·"
        f" captures: {len(captures)} · dialogs opened: {sum('per_size' in d for d in dialogs)}"
        f" (skipped: {sum('skipped' in d for d in dialogs)}).", "",
        "Available = logical screen minus a 48 px taskbar (plan §3.2). The window's inside is"
        " that minus the Windows frame (assumed 16×39 px off a real screen). Off a real screen"
        " the window cannot shrink below its minimum size: then it does not fit, and every"
        " widget beyond the available space counts as outside / clipped.", "",
        "## Key results", "",
    ]
    for sid, r in per_size.items():
        lines.append(
            f"- {sid}: {'fits' if r['fits'] else 'does NOT fit'} (window part visible"
            f" {r['visible']}); pages with widgets outside {r['with_outside']}/{r['captures']},"
            f" clipped {r['with_clipped']}, covered controls {r['covered']}, cut texts"
            f" {r['truncated']}; dialogs that fit {r['dialogs_fit']}; window size differs from"
            f" the requested one in {r['size_differs']} captures (by the system, not Qt's"
            f" minimum: {r['runner_clamped']}).")
        if "fit_tables" in r:   # N-25: the new window's ColumnFit tables
            lines[-1] += (f" P1 columns visible: {'yes' if not r['p1_missing'] else 'NO in '}"
                          f"{', '.join(r['p1_missing'])} ({r['fit_tables']} fitted tables).")
    lines += [
        "",
        "## Per size", "",
        "| Size (screen@scaling) | Available | Window | Fits | Window part visible | Pages with widgets outside /"
        " clipped (count) | Covered controls (pages) | Cut texts (pages) | Pages with h-scroll"
        " (tables / areas) | Today below the fold px | Min font px | Dialogs that fit | Switch ms"
        " median / max (cached) | Size differs / clamped by the system |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for sid, r in per_size.items():
        lines.append(
            f"| {sid} | {r['available']} | {r['window']} | {'yes' if r['fits'] else '**no**'} |"
            f" {r['visible']} |"
            f" {r['with_outside']} / {r['with_clipped']} of {r['captures']}"
            f" ({r['outside']} / {r['clipped']}) | {r['covered']} ({r['with_covered']}) |"
            f" {r['truncated']} ({r['with_truncated']}) |"
            f" {r['with_hscroll']} ({r['hscroll_tables']} / {r['hscroll_areas']}) |"
            f" {r['today_vscroll'] if r['today_vscroll'] is not None else '-'} |"
            f" {r['min_font_px']} | {r['dialogs_fit']} | {r['switch_ms']} |"
            f" {r['size_differs']} / {r['runner_clamped']} |")
    lines += ["", "Window part visible: the window cannot be made smaller than its minimum size,"
              " so on a smaller available space only this part of it is on the screen. Size"
              " differs: the window's size is not the one asked for; clamped by the system: it"
              " is smaller than max(asked, the window's minimum), which Qt alone never does"
              " (e.g. Windows kept it within the screen, below its minimum). Covered: a control whose centre belongs to another"
              " widget drawn over it."]
    lines += ["", "## Start-up and first visits", "",
              "| Process (QT_SCALE_FACTOR) | Theme | Window built ms | Start-up until every page"
              " loaded ms | Default window | Minimum window | Default fits (sizes) |",
              "|---|---|---|---|---|---|---|"]
    for run in runs:
        fits = sum(v["fits"] for v in run["default_fits"].values())
        lines.append(f"| {run['process']} | {run['theme']} | {run['build_ms']} |"
                     f" {run['startup_ms']} | {'×'.join(map(str, run['default_window']))} |"
                     f" {'×'.join(map(str, run['minimum_window']))} |"
                     f" {fits}/{len(run['default_fits'])} |")
    if runs:
        mins = runs[0]["page_minimums"]
        wide = sorted(mins.items(), key=lambda kv: -kv[1][0])[:3]
        tall = sorted(mins.items(), key=lambda kv: -kv[1][1])[:3]
        lines += ["", "The minimum window comes from the largest pages (minimum size of the page"
                  " alone, without the 210 px sidebar and the bars): widest " + ", ".join(
                      f"`{k}` {v[0]} px" for k, v in wide) + "; tallest " + ", ".join(
                      f"`{k}` {v[1]} px" for k, v in tall) + "."]
    broken = sorted({c["page"] for c in captures if c["app_errors"] or not c["loaded"]})
    start_errors = sum(len(run["startup_errors"]) for run in runs)
    lines += ["", f"App errors logged: at start-up {start_errors}; pages with an error or not"
              f" loaded in 30 s: {', '.join(f'`{p}`' for p in broken) if broken else 'none'}."]
    first = [c for c in captures if c["first_visit"]]
    if first:
        slow = sorted(first, key=lambda c: -c["switch_ms"])[:5]
        lines += ["", "First visit of a page (loads its data), slowest: " + ", ".join(
            f"`{c['page']}` ({c['theme']}) {c['switch_ms']} ms" for c in slow) + "."]
    # the pages with the most problems, over every size and theme
    worst: dict[str, list[int]] = {}
    for c in captures:
        w = worst.setdefault(c["page"], [0, 0, 0, 0])
        w[0] += len(c["outside"])
        w[1] += len(c["clipped"])
        w[2] += len(c["truncated"])
        w[3] += bool(c["hscroll"])
    lines += ["", "## Per page (every size and theme)", "",
              "| Page | Widgets outside | Clipped | Cut texts | Captures with h-scroll |",
              "|---|---|---|---|---|"]
    for page, w in sorted(worst.items(), key=lambda kv: -sum(kv[1][:3])):
        lines.append(f"| `{page}` | {w[0]} | {w[1]} | {w[2]} | {w[3]} |")
    if dialogs:
        lines += ["", "## Dialogs", "", "Fits: the dialog's size fits the available space and,"
                  " placed as Qt places it (centred on the window at the top-left, then kept on"
                  " the available space; a dialog moved on purpose keeps its offset), it is"
                  " wholly on it.", "",
                  "| Dialog | Size | Minimum | Fits in (sizes) | Skipped because |",
                  "|---|---|---|---|---|"]
        done: set[str] = set()
        for d in dialogs:
            if d["name"] in done:
                continue
            done.add(d["name"])
            if "skipped" in d:
                lines.append(f"| {d['name']} | - | - | - | {d['skipped']} |")
                continue
            fit = [s for s, v in d["per_size"].items() if v["fits"]]
            lines.append(f"| {d['name']} | {'×'.join(map(str, d['size']))} |"
                         f" {'×'.join(map(str, d['minimum']))} | {len(fit)}/{len(d['per_size'])}"
                         f" | |")
    lines += ["", "## Side by side with the prototype v2.3.1 (informative, not a check)", "",
              "Prototype: browser simulation, 21-12-2026, its own fictitious data; the page always"
              " fits its viewport. Its layout check ran on 4 of the 9 sizes. \"Today scroll\" is"
              " the scroll to the first Queue button (Recent / Aging data); for the app it is how"
              " far Today runs below the fold. The two are not the same measurement.", "",
              "| Size | Proto: 7 tasks ok | Proto: largest scroll in a task px | Proto: Today"
              " scroll px | Proto: layout faults | Proto: h-scroll | App: fits (part visible) | App: pages with"
              " widgets outside or clipped | App: cut texts | App: pages with h-scroll | App:"
              " Today below the fold px |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    for size in sizes:
        p = prototype.get(size.id, {})
        a = per_size.get(size.id)
        app_cols = ("- | - | - | - | -" if a is None else
                    f"{'yes' if a['fits'] else 'no'} ({a['visible']}) |"
                    f" {max(a['with_outside'], a['with_clipped'])}/{a['captures']} |"
                    f" {a['truncated']} | {a['with_hscroll']}/{a['captures']} |"
                    f" {a['today_vscroll'] if a['today_vscroll'] is not None else '-'}")
        today = p.get("today_scroll")
        lines.append(f"| {size.id} | {p.get('tasks_ok', '-')} | {p.get('max_task_scroll', '-')} |"
                     f" {'/'.join(map(str, today)) if today else '-'} |"
                     f" {p.get('layout_fail', 'n/a')} | {p.get('hscroll', 'n/a')} | {app_cols} |")
    report = {"meta": meta, "per_size": per_size, "runs": runs, "dialogs": dialogs,
              "prototype_v2_3_1": prototype,
              "captures": [{k: v for k, v in c.items() if k != "note"} for c in captures]}
    return "\n".join(lines) + "\n", report


KEY_PAGES = ("today/today", "buy/flips", "sell/queue")   # no horizontal scroll (§3.2)


def compare(classic: dict, new: dict, prototype: dict[str, dict]) -> str:
    """SIZES.md: the classic window, the new one and the prototype v2.3.1 at
    the 9 sizes (two report.json of this tool, offscreen)."""
    def key_hscroll(report: dict, size: str, kind: str) -> str:
        rows = [c for c in report["captures"] if c["size"] == size and c["page"] in KEY_PAGES]
        if kind == "area":
            hit = sorted({c["page"] for c in rows if c.get("shell", {}).get("page_hscroll_px")
                          or any(h["kind"] != "table" for h in c["hscroll"])})
        else:
            over: dict[str, int] = {}
            for c in rows:
                for h in c["hscroll"]:
                    if h["kind"] == "table":
                        over[c["page"]] = max(over.get(c["page"], 0), h["range_px"])
            return ", ".join(f"`{p}` {px} px" for p, px in sorted(over.items())) or "none"
        return ", ".join(f"`{p}`" for p in hit) if hit else "none"

    c_meta, n_meta = classic["meta"], new["meta"]
    lines = [
        "# Window sizes: classic vs new vs prototype v2.3.1 (UX N-13)", "",
        f"_{NOTE} Generated by `downloader/tools/ui_matrix.py --compare` from two offscreen"
        f" runs: classic ({c_meta['generated']}, {c_meta['pages']} pages, themes"
        f" {c_meta['themes']}) and new `--shell new` ({n_meta['generated']}, {n_meta['pages']}"
        f" routes, themes {n_meta['themes']}). Offscreen, scale 1: each size is its logical"
        " available space (plan 25 §3.2); the window is asked for that minus the assumed"
        " Windows frame (16×39 px)._", "",
        "Plan 25 §3.2 (22-12): the window fits the smallest approved available space"
        " (853×432); setMinimumSize at most 840×400; sidebar a rail of icons below 1440 px and"
        " an overlay below 960 px; vertical scroll inside pages; no horizontal scroll in"
        " Today, Flips, Sell queue nor dialogs (except tables the user widens); dialogs never"
        " exceed the inner area, their buttons always visible; first window 90 % of the"
        " available space, a saved geometry that does not fit is moved inside.", "",
        "## Per size", "",
        "| Size | Available | Classic: fits (part visible) | Classic: pages with widgets"
        " outside or clipped | Classic: dialogs fit | New: window | New: fits | New: pages with"
        " widgets outside or clipped | New: sidebar | New: destinations visible | New: sub"
        " page tabs whole (max in ⋯) | New: Today / Flips / Sell queue page h-scroll | New:"
        " their tables h-scroll (widest overflow) | New: pages with h-scroll | New: dialogs fit / buttons"
        " visible | New: covered controls (pages) | New: pages with a scroll inside their scroll"
        " | New: Today below the fold px | Proto: 7 tasks ok | Proto: pages with h-scroll |"
        " Proto: Today scroll px (Recent / Aging) |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for size in SIZES:
        c = classic["per_size"].get(size.id)
        n = new["per_size"].get(size.id)
        p = prototype.get(size.id, {})
        if c is None or n is None:
            continue
        today = p.get("today_scroll")
        lines.append(
            f"| {size.id} | {c['available']} | {'yes' if c['fits'] else '**no**'}"
            f" ({c['visible']}) | {max(c['with_outside'], c['with_clipped'])}/{c['captures']} |"
            f" {c['dialogs_fit']} | {n['window']} | {'yes' if n['fits'] else '**no**'} |"
            f" {max(n['with_outside'], n['with_clipped'])}/{n['captures']} |"
            f" {', '.join(n.get('side_mode', []))} |"
            f" {'all' if n.get('destinations_ok') else '**no**'} |"
            f" {'yes' if n.get('tabs_ok') else '**no**'} ({n.get('tabs_in_menu', 0)}) |"
            f" {key_hscroll(new, size.id, 'area')} | {key_hscroll(new, size.id, 'table')} |"
            f" {len(n.get('page_hscroll', []))}/{n['captures']} |"
            f" {n['dialogs_fit']} / {n.get('dialog_buttons_visible', '-')} |"
            f" {n.get('covered', 0)} ({n.get('with_covered', 0)}) |"
            f" {', '.join(f'`{r}`' for r in n.get('nested_vscroll', [])) or 'none'} |"
            f" {n['today_vscroll'] if n['today_vscroll'] is not None else '-'} |"
            f" {p.get('tasks_ok', '-')} | {p.get('hscroll', 'n/a')} |"
            f" {' / '.join(map(str, today)) if today else '-'} |")
    lines += ["", "Captures count both themes. \"Pages with widgets outside or clipped\": a"
              " control cut by the window or by a parent (inside a scroll area a control is"
              " reachable by scrolling and is not counted). \"Their tables h-scroll\": the"
              " table of the page itself scrolls sideways: its columns, at their default or"
              " saved widths, are wider than the table (px over). \"Today below the fold\":"
              " how far Today scrolls down (the prototype's \"Today scroll\" is the scroll to"
              " its first Queue button, with Recent / Aging data: not the same measurement;"
              " its h-scroll was measured on 4 of the 9 sizes, n/a on the others). \"Covered"
              " controls\": a control under another widget (count, and pages). \"A scroll inside"
              " their scroll\": the page has a vertical scroll area of its own inside the"
              " page's scroll (two nested vertical scrolls).", "",
              "**Run-to-run variance.** The table overflow, covered and below-the-fold numbers"
              " depend on the run: the order of the sizes and themes, and the column widths"
              " that earlier sizes leave behind in the same process. Read them as indicative"
              " (a review run found, for example, `buy/flips` 675 px at 853×432 and 5 px at"
              " 1280×672); the yes / no columns (fits, sidebar, destinations, tabs, page"
              " h-scroll, dialogs) were the same in every run.", "",
              "## Open point: tables of Today and Flips", "",
              "The pages Today, Flips and Sell queue never scroll sideways in the new window."
              " Their tables still do where their columns are wider than the table (column"
              " \"their tables h-scroll\" above)."
              " Plan §3.2 allows a table to scroll only when the user widened it (all"
              " columns). Making the default columns fit (which columns give way first) is"
              " part of the new Today (N-20) and Flips (N-23) pages, or a PO decision; N-13"
              " does not hide columns or change saved column widths.", ""]
    runs = {"classic": classic["runs"], "new": new["runs"]}
    lines += ["## Minimum and first window", "",
              "| Window | Default window (offscreen screen) | Minimum window |", "|---|---|---|"]
    for name, rs in runs.items():
        if rs:
            lines.append(f"| {name} | {'×'.join(map(str, rs[0]['default_window']))} |"
                         f" {'×'.join(map(str, rs[0]['minimum_window']))} |")
    lines += ["", "The classic window is unchanged (minimum from its largest pages, as in"
              " N-00). The new window's minimum is its setMinimumSize (gui/fit.py MIN_WINDOW,"
              " 800×380 ≤ 840×400); offscreen the screen is the platform's, so its default"
              " window is not the 90 % of a real available space (tests/test_sizes.py checks"
              " that rule).", ""]
    hs: dict[str, list[str]] = {}
    for size in SIZES:
        for page in new["per_size"].get(size.id, {}).get("page_hscroll", []):
            hs.setdefault(page, []).append(size.id)
    folded: dict[str, list[str]] = {}
    for size in SIZES:
        for page in new["per_size"].get(size.id, {}).get("folded_pages", []):
            folded.setdefault(page, []).append(size.id)
    lines += ["## Pages of the new window that still scroll sideways", "",
              "These hosted classic pages have a row of filters, buttons or side-by-side tables"
              " wider than the window at some sizes, even after their header buttons fold"
              " into \"⋯\": they scroll horizontally inside the page instead of being cut."
              " Their own pages of phase 2 replace them (Craft N-30, Market and Data N-32,"
              " Settings N-33, Results N-31, Lab N-36).", "",
              "| Route | Sizes |", "|---|---|"]
    for page, sizes_ in sorted(hs.items()):
        lines.append(f"| `{page}` | {', '.join(sizes_)} |")
    if not hs:
        lines.append("| none | |")
    lines += ["", "## Header buttons folded into ⋯", "", "| Route | Sizes |", "|---|---|"]
    for page, sizes_ in sorted(folded.items()):
        lines.append(f"| `{page}` | {', '.join(sizes_)} |")
    if not folded:
        lines.append("| none | |")
    lines += ["", "## Dialogs", "",
              "| Dialog | Classic: fits in (sizes) | New: fits in (sizes) | New: buttons visible"
              " (sizes) | New: content scrolls at |", "|---|---|---|---|---|"]
    def by_name(report: dict) -> dict[str, dict]:
        out: dict[str, dict] = {}
        for d in report["dialogs"]:
            out.setdefault(d["name"], d)
        return out
    cd, nd = by_name(classic), by_name(new)
    for name, d in nd.items():
        if "skipped" in d:
            lines.append(f"| {name} | - | - | - | skipped: {d['skipped']} |")
            continue
        old = cd.get(name, {}).get("per_size", {})
        per = d["per_size"]
        lines.append(f"| {name} | {sum(v['fits'] for v in old.values())}/{len(old)} |"
                     f" {sum(v['fits'] for v in per.values())}/{len(per)} |"
                     f" {sum(v.get('buttons_visible', False) for v in per.values())}/{len(per)} |"
                     f" {', '.join(s for s, v in per.items() if v.get('scrolls')) or '-'} |")
    lines += ["", "Classic dialogs were measured once at their own size, then placed as Qt places"
              " them at each size; the new window fits each dialog when it is shown (gui/fit.py"
              " fit_dialog) and the tool shows it again at each size.", ""]
    return "\n".join(lines) + "\n"


# -- the parent process -----------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", required=True)
    parser.add_argument("--sizes", default="all", help="all, or ids like 1366x768@150")
    parser.add_argument("--pages", default="all", help="all, or sub pages like buy/flips")
    parser.add_argument("--themes", default=",".join(THEMES))
    parser.add_argument("--scaling", choices=("auto", "qt", "logical"), default="auto")
    parser.add_argument("--hours", type=int, default=120, help="hours of fictitious scans")
    parser.add_argument("--no-dialogs", action="store_true")
    parser.add_argument("--no-zip", action="store_true")
    parser.add_argument("--prototype", help="the prototype's resultados folder (default: the"
                                            " numbers copied into this file)")
    parser.add_argument("--shell", choices=("classic", "new", "both"), default="classic",
                        help="the classic window (N-00), the new one (ShellWindow, N-13), or"
                             " both (OUT/classic and OUT/new, SIZES.md and index.html in OUT)")
    parser.add_argument("--compare", help="CLASSIC_OUT,NEW_OUT: write SIZES.md from two runs")
    parser.add_argument("--index-later", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--db", help=argparse.SUPPRESS)
    parser.add_argument("--result", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.worker:
        run_worker(args)
        return 0
    if args.compare:
        classic_dir, new_dir = args.compare.split(",")
        reports = [json.loads((Path(d) / "report.json").read_text(encoding="utf-8"))
                   for d in (classic_dir, new_dir)]
        prototype = read_prototype(Path(args.prototype)) if args.prototype else PROTOTYPE_V231
        Path(args.out).mkdir(parents=True, exist_ok=True)
        (Path(args.out) / "SIZES.md").write_text(compare(reports[0], reports[1], prototype),
                                                 encoding="utf-8")
        return 0

    if args.shell == "both":
        return run_both(args, argv or sys.argv[1:])

    import ui_fake_data

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    sizes = list(SIZES) if args.sizes == "all" else [SIZE_BY_ID[s] for s in args.sizes.split(",")]
    known = shell_pages(args.shell)   # checks the names before starting
    if args.pages != "all" and args.shell != "both":
        unknown = [p for p in args.pages.split(",") if p not in known]
        if unknown:
            parser.error(f"unknown pages: {', '.join(unknown)} (known: {', '.join(known)})")
    platform = os.environ.get("QT_QPA_PLATFORM") or sys.platform
    scaling = args.scaling
    if scaling == "auto":
        qpa = os.environ.get("QT_QPA_PLATFORM", "").split(":")[0]
        scaling = "qt" if sys.platform == "win32" and qpa in ("", "windows") else "logical"
    groups: dict[float, list[Size]] = {}
    for size in sizes:
        groups.setdefault(size.scale if scaling == "qt" else 1.0, []).append(size)
    started = time.perf_counter()
    # data anchored on the current hour: the app compares it with the wall clock
    end = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0) \
        - timedelta(minutes=12)
    results = []
    with tempfile.TemporaryDirectory(prefix="ui_matrix_db_") as tmp:
        db_dir = Path(tmp) / "data"
        ui_fake_data.build(db_dir, args.hours, end)
        for scale, group in groups.items():
            env = dict(os.environ)
            env.pop("QT_SCALE_FACTOR", None)
            if scaling == "qt":
                env["QT_SCALE_FACTOR"] = f"{scale:g}"
            result_file = Path(tmp) / f"result_{scale:g}.json"
            cmd = [sys.executable, str(Path(__file__).resolve()), "--worker", "--out", str(out),
                   "--db", str(db_dir), "--result", str(result_file),
                   "--sizes", ",".join(s.id for s in group), "--pages", args.pages,
                   "--themes", args.themes, "--shell", args.shell] \
                + (["--no-dialogs"] if args.no_dialogs else [])
            print(f"ui_matrix: scaling {scale:g}: {', '.join(s.id for s in group)}", flush=True)
            subprocess.run(cmd, env=env, check=True, cwd=str(DOWNLOADER))
            results.append(json.loads(result_file.read_text(encoding="utf-8")))
    prototype = read_prototype(Path(args.prototype)) if args.prototype else PROTOTYPE_V231
    meta = {"generated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "platform": results[0]["platform"] if results else platform, "scaling": scaling,
            "pages": len(known) if args.pages == "all" else len(args.pages.split(",")),
            "shell": args.shell, "pairs": route_pairs() if args.shell == "new" else {},
            "themes": args.themes, "seconds": round(time.perf_counter() - started),
            "fake_data_end": end.isoformat(), "fake_data_hours": args.hours}
    summary, report = summarise(results, sizes, prototype, meta)
    summary += f"\nTotal run time: {meta['seconds']} s.\n"
    _save(out / "report.json", report)
    if not args.index_later:
        ui_index.build(out)
        summary += ("\n## Checks (source of each one: offscreen, Windows real or manual)\n\n"
                    + ui_index.checks_markdown(out)
                    + "\nBrowse every capture: `index.html` (in the folder / the ZIP).\n")
    (out / "SUMMARY.md").write_text(summary, encoding="utf-8")
    if not args.no_zip:
        write_zip(out)
    print(f"ui_matrix: {len(report['captures'])} captures in {meta['seconds']} s -> {out}")
    return 0


ZIP_NAME = "ui_matrix.zip"


def write_zip(out: Path) -> Path:
    """Every file of OUT (captures, JSON, SUMMARY.md, index.html) in OUT/ui_matrix.zip;
    PNGs are stored as they are (already compressed)."""
    path = out / ZIP_NAME
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(out.rglob("*")):
            if f.is_file() and f.name != ZIP_NAME:
                z.write(f, f.relative_to(out),
                        zipfile.ZIP_STORED if f.suffix == ".png" else zipfile.ZIP_DEFLATED)
    return path


def route_pairs() -> dict[str, str]:
    """Classic route -> the new route showing the same page (gui/nav.py
    ROUTE_ALIASES; a classic route not listed there is a new route too)."""
    from auction_forever.gui import nav

    out = {}
    for route in nav.CLASSIC_ROUTES:
        new = nav.ROUTE_ALIASES.get(route, route).partition("#")[0]
        if new in nav.NEW_ROUTES:
            out[route] = new
    return out


def run_both(args, argv: list[str]) -> int:
    """--shell both: the classic window in OUT/classic and the new one in
    OUT/new (two runs of this tool, same options), then SIZES.md (compare),
    index.html, SUMMARY.md and the ZIP in OUT."""
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    rest: list[str] = []
    skip = False
    for i, a in enumerate(argv):   # the same options, without --out / --shell / --no-zip
        if skip:
            skip = False
            continue
        if a in ("--out", "--shell", "--pages"):
            skip = True
            continue
        if a.startswith(("--out=", "--shell=", "--pages=")) or a == "--no-zip":
            continue
        rest.append(a)
    started = time.perf_counter()
    for shell in ("classic", "new"):
        pages = args.pages
        if pages != "all":   # the pages of this window only (the two trees differ)
            known = shell_pages(shell)
            mine = [p for p in pages.split(",") if p in known]
            if not mine:
                print(f"ui_matrix: --shell both: no page of {pages} in the {shell} window",
                      flush=True)
                return 2
            pages = ",".join(mine)
        print(f"ui_matrix: --shell both: {shell} ({pages})", flush=True)
        code = main(rest + ["--out", str(out / shell), "--shell", shell, "--no-zip",
                            "--pages", pages, "--index-later"])
        if code:
            return code
    reports = [json.loads((out / s / "report.json").read_text(encoding="utf-8"))
               for s in ("classic", "new")]
    prototype = read_prototype(Path(args.prototype)) if args.prototype else PROTOTYPE_V231
    (out / "SIZES.md").write_text(compare(reports[0], reports[1], prototype), encoding="utf-8")
    ui_index.build(out)
    parts = ["# UI captures: classic and new window", "",
             f"_{NOTE}_", "",
             "Browse and compare every capture: `index.html` (in the folder / the ZIP);"
             " classic vs new per size: `SIZES.md`.", "",
             "## Checks (source of each one: offscreen, Windows real or manual)", "",
             ui_index.checks_markdown(out)]
    for shell in ("classic", "new"):
        text = (out / shell / "SUMMARY.md").read_text(encoding="utf-8")
        parts += ["", f"## {shell} window", "", text.split("\n## Per size", 1)[0]
                  .split("## Key results", 1)[-1].strip()]
    parts.append(f"\nTotal run time (both): {round(time.perf_counter() - started)} s.\n")
    (out / "SUMMARY.md").write_text("\n".join(parts), encoding="utf-8")
    if not args.no_zip:
        write_zip(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
