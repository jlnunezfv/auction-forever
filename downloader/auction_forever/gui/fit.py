"""Window sizes and width rules of the new interface (UX N-13, plan 25 §3.2).

The five measures of §3.2 (corrected 22-12): physical screen / Windows
scaling = logical px; minus the taskbar = the available space; minus the
Windows frame = the app's inner area. The new window must fit the smallest
approved available space, 853x432 logical px (1280x720 at 150 %), so:

* every page hosted by the new window is shown in a ``PageScroll``: a page
  taller than the window scrolls vertically, and its minimum height never
  forces the window. Horizontal scrolling is never used on Today, Flips and
  Sell queue (``NO_HSCROLL``); a page still wider than the window after its
  header buttons fold into "⋯" scrolls horizontally rather than being cut
  (the pages whose filter or button rows are wider than the smallest window;
  their own phase-2 pages replace them);
* the header buttons of a hosted page fold, from the right, into a "⋯" menu
  when the page is narrower than them (``HeadFold``);
* the tabs of the sub pages are never elided or scrolled: the ones that do
  not fit go to a "⋯" menu, the current one always stays (``fit_tabs``);
* a dialog never exceeds the inner area: it is made smaller, and when its
  minimum size does not fit its content scrolls while its buttons stay
  visible below (``fit_dialog``);
* the first window takes 90 % of the available space; a saved geometry that
  does not fit (another monitor or scaling) is moved and shrunk inside it
  (``place``).

Only the new window (gui/shell.py) uses this module: the classic window and
the page classes are unchanged (a page is changed only as an instance hosted
by the new window: its subtitle wraps, its header buttons may fold).
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QRect, QSize, Qt, QTimer
from PySide6.QtWidgets import (QAbstractButton, QBoxLayout, QDialog, QDialogButtonBox,
                               QFrame, QLayout, QMenu, QMessageBox, QPushButton, QScrollArea,
                               QStackedWidget, QTabBar, QToolButton, QVBoxLayout, QWidget,
                               QWizard)

# Logical px (plan 25 §3.2).
SMALLEST_AVAILABLE = QSize(853, 432)   # 1280x720 at 150 %, minus the taskbar
FRAME = (16, 39)                       # Windows frame assumed: 2 x 8 px; 31 px title + 8 px
# setMinimumSize of the window: at most 840x400 (§3.2), and its frame must
# still fit the smallest available space: 853-16 = 837, 432-39 = 393.
MIN_WINDOW = QSize(800, 380)
INITIAL_SHARE = 0.9                    # the first window: 90 % of the available space
# Pages that never scroll horizontally (§3.2): Today, Flips (and its tabs), Sell queue.
NO_HSCROLL = ("home", "opportunities", "sellqueue")
MORE_TEXT = "\u22ef"                   # "⋯"
PAGE_SIDE = 12                         # px left and right of a hosted page


# -- pages -------------------------------------------------------------------------------

def _tool_button(name: str) -> QToolButton:
    button = QToolButton()
    button.setText(MORE_TEXT)
    button.setObjectName(name)
    return button


class HeadFold:
    """The header buttons of a hosted page (Page.head_right) fold, from the
    right, into a "⋯" menu while the page is wider than the space it has.
    Only push and tool buttons fold (not lists, check boxes or spin boxes);
    the menu clicks the folded button itself, so it does what the button
    does."""

    def __init__(self, page: QWidget):
        self.page = page
        self.folded: list[QAbstractButton] = []
        layout = getattr(page, "head_right", None)
        self.buttons: list[QAbstractButton] = []
        self.more: QToolButton | None = None
        if layout is None:
            return
        for i in range(layout.count()):
            w = layout.itemAt(i).widget()
            if isinstance(w, (QPushButton, QToolButton)) and not w.isCheckable():
                self.buttons.append(w)
        if not self.buttons:
            return
        self.more = _tool_button("FoldMore")
        self.more.setToolTip("More actions of this page")
        self.more.setAccessibleName("More actions")
        self.more.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(self.more)
        menu.aboutToShow.connect(self._fill)
        self.more.setMenu(menu)
        self.more.hide()
        layout.addWidget(self.more)

    def _fill(self) -> None:
        menu = self.more.menu() if self.more is not None else None
        if menu is None:
            return
        menu.clear()
        for b in self.folded:
            text = b.text().replace("&", "&&") or b.toolTip()
            own = b.menu() if isinstance(b, (QPushButton, QToolButton)) else None
            if own is not None:
                sub = menu.addMenu(text)
                for action in own.actions():
                    sub.addAction(action)
                sub.setEnabled(b.isEnabled())
                continue
            action = menu.addAction(text, b.click)
            action.setEnabled(b.isEnabled())
            action.setToolTip(b.toolTip())

    def _width(self) -> int:
        """The page's minimum width now (the layouts' caches dropped first:
        a button just hidden counts at once)."""
        layout = getattr(self.page, "head_right", None)
        while isinstance(layout, QLayout):
            layout.invalidate()
            parent = layout.parent()
            layout = parent if isinstance(parent, QLayout) else None
        top = self.page.layout()
        if top is not None:
            top.invalidate()
        return self.page.minimumSizeHint().width()

    def fit(self, width: int) -> None:
        """Fold the fewest buttons for the page to fit `width` px."""
        if self.more is None:
            return
        for b in self.folded:
            b.show()
        self.folded = []
        self.more.hide()
        if self._width() <= width:
            return
        self.more.show()
        for b in reversed(self.buttons):
            if self._width() <= width:
                break
            if b.isVisibleTo(self.page):
                b.hide()
                self.folded.insert(0, b)
        if not self.folded:
            self.more.hide()


class PageScroll(QScrollArea):
    """A hosted page in a scroll area: vertical scroll when it is taller than
    the window; horizontal only when allowed and still needed."""

    def __init__(self, page: QWidget, hscroll: bool):
        super().__init__()
        self.page = page
        self.setObjectName("PageScroll")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded if hscroll
                                          else Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        subtitle = getattr(page, "subtitle_label", None)
        if subtitle is not None:
            subtitle.setWordWrap(True)   # one line of the classic page; wraps here
        layout = getattr(page, "layout_", None)
        if layout is not None:           # 20 px each side in the classic window
            m = layout.contentsMargins()
            layout.setContentsMargins(PAGE_SIDE, m.top(), PAGE_SIDE, m.bottom())
        self.fold = HeadFold(page)
        self.setWidget(page)

    def fit(self) -> None:
        self.fold.fit(self.viewport().width())

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt name
        super().resizeEvent(event)
        self.fit()


class PageStack(QStackedWidget):
    """The stack of the new window: each page added is shown in a PageScroll.
    currentWidget / setCurrentWidget / indexOf take and give the pages, as
    the classic window's stack does."""

    def __init__(self, no_hscroll: tuple[str, ...] = NO_HSCROLL):
        super().__init__()
        self.no_hscroll = no_hscroll
        self.scrolls: dict[int, PageScroll] = {}

    def addWidget(self, page: QWidget) -> int:  # noqa: N802 - Qt name
        scroll = PageScroll(page, getattr(page, "key", "") not in self.no_hscroll)
        self.scrolls[id(page)] = scroll
        return super().addWidget(scroll)

    def scroll_of(self, page: QWidget) -> PageScroll | None:
        return self.scrolls.get(id(page))

    def setCurrentWidget(self, page: QWidget) -> None:  # noqa: N802 - Qt name
        super().setCurrentWidget(self.scrolls.get(id(page), page))
        scroll = self.scroll_of(page)
        if scroll is not None:
            scroll.fit()

    def currentWidget(self):  # noqa: N802 - Qt name
        w = super().currentWidget()
        return w.page if isinstance(w, PageScroll) else w

    def indexOf(self, page: QWidget) -> int:  # noqa: N802 - Qt name
        return super().indexOf(self.scrolls.get(id(page), page))


# -- tabs of the sub pages ------------------------------------------------------------

class TabStrip(QTabBar):
    """A bar of sub pages whose tabs are never elided nor scrolled."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.setElideMode(Qt.TextElideMode.ElideNone)
        self.setUsesScrollButtons(False)

    def tab_widths(self) -> list[int]:
        return [self.tabSizeHint(i).width() for i in range(self.count())]


def more_button(tooltip: str) -> QToolButton:
    button = _tool_button("TabsMore")
    button.setToolTip(tooltip)
    button.setAccessibleName(tooltip)
    button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
    button.setMenu(QMenu(button))
    button.hide()
    return button


def unfold_tabs(bar: QTabBar) -> None:
    for i in range(bar.count()):
        bar.setTabVisible(i, True)


def fit_tabs(bar: TabStrip, more: QToolButton, width: int) -> list[int]:
    """Show the tabs of `bar` that fit `width` px, in order, and always the
    current one; the others go to the "⋯" menu (choosing one clicks its tab).
    Returns the indexes of the tabs in the menu."""
    widths = bar.tab_widths()
    current = bar.currentIndex()
    menu = more.menu()
    menu.clear()
    if sum(widths) <= width:
        unfold_tabs(bar)
        more.hide()
        return []
    room = width - more.sizeHint().width() - 4
    reserve = widths[current] if current >= 0 else 0
    shown, used = {current}, 0
    for i, w in enumerate(widths):
        if i == current:
            continue
        if used + w + reserve > room:
            break
        shown.add(i)
        used += w
    hidden = [i for i in range(bar.count()) if i not in shown]
    for i in range(bar.count()):
        bar.setTabVisible(i, i in shown)
    for i in hidden:
        menu.addAction(bar.tabText(i), lambda i=i: bar.tabBarClicked.emit(i))
    more.setVisible(bool(hidden))
    return hidden


# -- dialogs ---------------------------------------------------------------------------

def _button_row(item) -> bool:
    w = item.widget()
    if isinstance(w, QDialogButtonBox):
        return True
    layout = item.layout()
    if layout is None:
        return False
    widgets = [layout.itemAt(i).widget() for i in range(layout.count())]
    widgets = [w for w in widgets if w is not None]
    return bool(widgets) and all(isinstance(w, QAbstractButton) for w in widgets)


def wrap_in_scroll(dialog: QDialog) -> bool:
    """Move the content of a dialog laid out top to bottom into a vertical
    scroll area; its last row, when it holds the buttons, stays below it.
    False when the dialog is not laid out that way (it is only resized)."""
    layout = dialog.layout()
    if not isinstance(layout, QBoxLayout) or layout.direction() != QBoxLayout.Direction.TopToBottom:
        return False
    if dialog.findChild(QScrollArea, "DialogScroll") is not None:
        return True
    n = layout.count()
    if n == 0:
        return False
    keep = n - 1 if _button_row(layout.itemAt(n - 1)) else n
    content = QWidget()
    content.setObjectName("DialogContent")
    inner = QVBoxLayout(content)
    inner.setContentsMargins(0, 0, 0, 0)
    inner.setSpacing(max(0, layout.spacing()))
    moved = []
    for _ in range(keep):
        stretch = layout.stretch(0)
        moved.append((layout.takeAt(0), stretch))
    for item, stretch in moved:
        widget, sub = item.widget(), item.layout()
        if widget is not None:
            inner.addWidget(widget, stretch, item.alignment())
        elif sub is not None:
            inner.addLayout(sub, stretch)
        else:
            inner.addItem(item)
    scroll = QScrollArea()
    scroll.setObjectName("DialogScroll")
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setWidgetResizable(True)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
    scroll.setWidget(content)
    layout.insertWidget(0, scroll, 1)
    return True


def min_size(widget: QWidget) -> tuple[int, int]:
    """The minimum size Qt enforces (explicit minimum, else the hint)."""
    explicit, hint = widget.minimumSize(), widget.minimumSizeHint()
    return (explicit.width() if explicit.width() > 0 else max(0, hint.width()),
            explicit.height() if explicit.height() > 0 else max(0, hint.height()))


def fit_dialog(dialog: QDialog, area: QRect, frame: tuple[int, int] = FRAME,
               centre: QRect | None = None) -> QRect:
    """Fit `dialog` in `area` (an available space, logical px): its frame
    included, it is not larger than the area and lies inside it, centred on
    `centre` (the window) when possible. The dialog's own size is kept when
    it fits; a dialog whose minimum does not fit gets its content in a scroll
    area (wrap_in_scroll). Returns the dialog's inner geometry."""
    natural = dialog.property("fit_natural")
    if not isinstance(natural, QSize) or not natural.isValid():
        natural = dialog.size()
        dialog.setProperty("fit_natural", natural)
    max_w, max_h = area.width() - frame[0], area.height() - frame[1]
    mw, mh = min_size(dialog)
    if (mw > max_w or mh > max_h) and not isinstance(dialog, (QMessageBox, QWizard)):
        wrap_in_scroll(dialog)
        mw, mh = min_size(dialog)
    w, h = max(mw, min(natural.width(), max_w)), max(mh, min(natural.height(), max_h))
    w, h = min(w, max_w), min(h, max_h)
    if dialog.minimumWidth() > w or dialog.minimumHeight() > h:
        dialog.setMinimumSize(min(dialog.minimumWidth(), w), min(dialog.minimumHeight(), h))
    dialog.resize(w, h)
    left, top = frame[0] // 2, frame[1] - frame[0] // 2   # the frame around the inside
    c = centre if centre is not None else area
    x = c.x() + (c.width() - w) // 2
    y = c.y() + (c.height() - h) // 2
    x = max(area.left() + left, min(x, area.left() + area.width() - (frame[0] - left) - w))
    y = max(area.top() + top, min(y, area.top() + area.height() - (frame[1] - top) - h))
    dialog.setGeometry(x, y, w, h)
    return QRect(x, y, w, h)


class DialogFitter(QObject):
    """Fits every dialog shown while the new window runs (an application
    event filter): fit_dialog in the window's inner area when it is shown,
    and once more after it has laid itself out (QMessageBox sizes itself
    when shown)."""

    def __init__(self, window):
        super().__init__(window)
        self.window = window

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 - Qt name
        if event.type() == QEvent.Type.Show and isinstance(obj, QDialog) and obj.isWindow() \
                and not hasattr(obj, "fit_to"):   # ConfirmDialog fits itself (N-03)
            parent = obj.parentWidget()
            if parent is None or parent.window() is self.window:
                self.fit(obj)
                QTimer.singleShot(0, lambda d=obj: self._again(d))
        return False

    def _again(self, dialog: QDialog) -> None:
        import shiboken6

        if shiboken6.isValid(dialog) and dialog.isVisible():
            self.fit(dialog)

    def fit(self, dialog: QDialog) -> QRect:
        area, frame = self.window.inner_area()
        return fit_dialog(dialog, area, frame, self.window.geometry())


# -- the window ---------------------------------------------------------------------------

def place(available: QRect, saved: QRect | None, frame: tuple[int, int] = FRAME,
          minimum: QSize = MIN_WINDOW) -> QRect:
    """The window's inner geometry on `available`: without a saved geometry,
    90 % of the available space (frame included), centred; a saved geometry
    is kept when it fits, else shrunk to the available space and moved inside
    it."""
    left, top = frame[0] // 2, frame[1] - frame[0] // 2
    max_w, max_h = available.width() - frame[0], available.height() - frame[1]
    if saved is None or not saved.isValid() or saved.isEmpty():
        w = round(available.width() * INITIAL_SHARE) - frame[0]
        h = round(available.height() * INITIAL_SHARE) - frame[1]
        w, h = max(minimum.width(), min(w, max_w)), max(minimum.height(), min(h, max_h))
        return QRect(available.x() + (available.width() - w - frame[0]) // 2 + left,
                     available.y() + (available.height() - h - frame[1]) // 2 + top, w, h)
    w = max(minimum.width(), min(saved.width(), max_w))
    h = max(minimum.height(), min(saved.height(), max_h))
    x = max(available.left() + left, min(saved.x(), available.left() + available.width()
                                          - (frame[0] - left) - w))
    y = max(available.top() + top, min(saved.y(), available.top() + available.height()
                                        - (frame[1] - top) - h))
    return QRect(x, y, w, h)
