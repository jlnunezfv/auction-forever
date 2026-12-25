"""Building blocks of the window: tables, cards, the chart."""

from __future__ import annotations

import math
import weakref
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

import shiboken6

from PySide6.QtCore import (QAbstractTableModel, QItemSelection, QItemSelectionModel,
                            QModelIndex, QPointF, QRectF, Qt, QTimer, Signal)
from PySide6.QtGui import QAction, QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QFileDialog, QFrame, QHBoxLayout,
                               QLabel, QMenu, QMessageBox, QSpinBox, QTableView,
                               QToolTip, QVBoxLayout, QWidget)

from .. import export, fmt
from .theme import colors

SORT_ROLE = Qt.UserRole + 1
NUMERIC = {"id", "int", "money", "pct", "signed", "trend", "rate", "days", "hours_dur", "num", "dur",
           "mb"}


@dataclass
class Col:
    key: str
    title: str
    kind: str = "text"      # text, time, dur, mb, num, dot, check or a fmt.kpi_text kind
                            # check: a tick box that sets the row's value (True / False)
                            # dot: a green (true) or red (false) circle; its tooltip
                            # is the row's "<key>_tip"
    tip: str = ""
    width: int = 0
    hidden: bool = False    # hidden until chosen in the header menu
    pro: bool = False       # analyst column: shown only with "Pro columns" on


# The Decision column (kind "decision"): the verb of an advice with an icon in
# front, so the advice does not rest on colour alone. Same verbs as the addon.
DECISION_ICONS = {
    "Buy": "+", "Skip": "\u2013", "Sell": "$", "Keep": "\u2713", "Repost lower": "!",
    "Priced low": "\u2193", "Wait": "\u2016", "Not enough data": "?",
    "Let it expire, then repost": "\u21bb", "Alert": "\u2605",
}


def decision_text(value) -> str:
    """"Repost lower" -> "!  Repost lower" (unknown verbs as they are)."""
    if not value:
        return ""
    icon = DECISION_ICONS.get(str(value))
    return f"{icon}  {value}" if icon else str(value)


def pro_view(prefs) -> bool:
    """Every column shown (True) or the short Simple view (False)."""
    return bool(prefs["pro_columns"]) if prefs is not None else True


# The widgets the "Pro columns" switch changes, registered when they are made:
# every DataTable, the analyst parts outside tables (mark_pro_only) and the
# "Pro columns" boxes (pro_toggle). set_pro_view() and reset_all_column_orders()
# walk these instead of QApplication.allWidgets(), which converts every widget
# of the process (Qt's own internals and widgets on their way out included) to
# a Python object: the CI abort of N-20 review P2-4 happened inside that call.
_TABLES: weakref.WeakSet = weakref.WeakSet()
_PRO_ONLY: weakref.WeakSet = weakref.WeakSet()
_PRO_BOXES: weakref.WeakSet = weakref.WeakSet()


def _alive(registry: weakref.WeakSet) -> list:
    return [w for w in list(registry) if shiboken6.isValid(w)]


def mark_pro_only(widget: QWidget) -> QWidget:
    """An analyst part outside a table (the item sheet's cards): shown only
    in the Pro view; set_pro_view() shows and hides it."""
    widget.setProperty("pro_only", True)
    _PRO_ONLY.add(widget)
    return widget


def set_pro_view(prefs, on: bool) -> None:
    """Switch every table between the Simple view and all its columns."""
    if prefs is not None:
        prefs["pro_columns"] = bool(on)
    for widget in _alive(_TABLES):
        widget.apply_view()
    for widget in _alive(_PRO_ONLY):     # analyst parts outside tables (item cards)
        widget.setVisible(bool(on))
    for widget in _alive(_PRO_BOXES):
        widget.blockSignals(True)
        widget.setChecked(bool(on))
        widget.blockSignals(False)


def pro_toggle(prefs) -> QCheckBox:
    """The "Pro columns" switch of a page head (all of them stay in step)."""
    box = QCheckBox("Pro columns", objectName="ProToggle")
    box.setToolTip("Off (Simple): only the columns you need to decide. On: every analyst"
                   " column too (signal, fair value, stake, bad case...). Applies to every"
                   " table; also in a table header's right-click menu.")
    box.setChecked(pro_view(prefs))
    box.toggled.connect(lambda on: set_pro_view(prefs, on))
    _PRO_BOXES.add(box)
    return box


def kpi_cols(hidden=("sell_prob_24h", "p25", "p75", "p90", "cancel_share", "best_hours_utc",
                     "ended_auctions", "median_hours_to_sell")) -> list[Col]:
    """Columns of the selling statistics (fmt.KPI_FIELDS)."""
    return [Col(key, title, kind, tip, 120 if kind == "money" else 0, key in hidden)
            for key, title, tip, kind in fmt.KPI_FIELDS]


def cell_text(col: Col, row: dict) -> str:
    value = row.get(col.key)
    kind = col.kind
    if kind == "text":
        return "" if value is None else str(value)
    if kind == "decision":
        return decision_text(value)
    if kind == "time":
        return fmt.time_text(value)
    if kind == "dur":
        return fmt.duration(value)
    if kind == "mb":
        return fmt.mb(value)
    if kind == "num":
        return fmt.num(value)
    if kind == "id":
        return "" if value is None else str(value)
    if kind == "dot":
        return "" if value is None else "\u25cf"
    if kind == "check":
        return ""
    return fmt.kpi_text(kind, value, row.get("velocity_per_hour"))


def _sort_key(value):
    """Numbers before text, so a column with both still sorts."""
    if isinstance(value, (int, float)):
        return (0, value, "")
    return (1, 0, str(value))


class TableModel(QAbstractTableModel):
    checked_changed = Signal()   # a "check" cell was ticked or unticked
    """The rows of a table. Sorting is done here, on the raw values, in one
    Python sort (a sort proxy asks for every pair of cells and is many times
    slower). The text of a cell and the colours of a row are worked out once
    and kept until the rows change."""

    def __init__(self, cols: list[Col]):
        super().__init__()
        self.cols = cols
        self.rows: list[dict] = []
        self._text: list[list | None] = []    # per row: the text of each column
        self._colors: list[tuple | None] = []  # per row: (QColor | None, QColor | None)
        self.style: Callable[[dict], tuple] | None = None  # row -> (background, foreground)
        self.sort_column = -1
        self.sort_order = Qt.AscendingOrder
        self._right = int(Qt.AlignRight | Qt.AlignVCenter)
        self._left = int(Qt.AlignLeft | Qt.AlignVCenter)

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.cols)

    def _texts(self, r: int) -> list:
        texts = self._text[r]
        if texts is None:
            row = self.rows[r]
            texts = self._text[r] = [cell_text(c, row) for c in self.cols]
        return texts

    def _row_colors(self, r: int) -> tuple:
        pair = self._colors[r]
        if pair is None:
            bg, fg = self.style(self.rows[r]) if self.style else (None, None)
            pair = self._colors[r] = (QColor(bg) if bg else None, QColor(fg) if fg else None)
        return pair

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        r, c = index.row(), index.column()
        if role == Qt.DisplayRole:
            return self._texts(r)[c]
        col = self.cols[c]
        if role == Qt.CheckStateRole:
            if col.kind != "check":
                return None
            return Qt.Checked if self.rows[r].get(col.key) else Qt.Unchecked
        if role == Qt.TextAlignmentRole:
            if col.kind == "dot":
                return int(Qt.AlignCenter)
            return self._right if col.kind in NUMERIC else self._left
        if role == Qt.BackgroundRole:
            return self._row_colors(r)[0] if self.style else None
        if role == Qt.ForegroundRole:
            if col.kind == "dot":
                value = self.rows[r].get(col.key)
                return None if value is None else QColor(colors()["green" if value else "red"])
            return self._row_colors(r)[1] if self.style else None
        if role == SORT_ROLE:
            return self.rows[r].get(self.cols[c].key)
        if role == Qt.ToolTipRole and col.kind == "dot":
            return self.rows[r].get(col.key + "_tip") or None
        if role == Qt.ToolTipRole and col.kind == "text":
            text = self._texts(r)[c]
            return text if len(text) > 25 else None
        return None

    def flags(self, index):
        flags = super().flags(index)
        if index.isValid() and self.cols[index.column()].kind == "check":
            flags |= Qt.ItemIsUserCheckable
        return flags

    def setData(self, index, value, role=Qt.EditRole):
        """Tick or untick a "check" cell."""
        if not index.isValid() or role != Qt.CheckStateRole or \
                self.cols[index.column()].kind != "check":
            return False
        on = value in (Qt.Checked, Qt.CheckState.Checked.value, True)
        self.rows[index.row()][self.cols[index.column()].key] = on
        self.dataChanged.emit(index, index, [Qt.CheckStateRole])
        self.checked_changed.emit()
        return True

    def set_all(self, key: str, on: bool) -> None:
        """Tick or untick every row of a "check" column."""
        if not self.rows:
            return
        c = next(i for i, col in enumerate(self.cols) if col.key == key)
        for row in self.rows:
            row[key] = on
        self.dataChanged.emit(self.index(0, c), self.index(len(self.rows) - 1, c),
                              [Qt.CheckStateRole])
        self.checked_changed.emit()

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation != Qt.Horizontal or section >= len(self.cols):
            return None
        if role == Qt.DisplayRole:
            return self.cols[section].title
        if role == Qt.ToolTipRole:
            return self.cols[section].tip or None
        return None

    def _sorted(self, rows: list[dict]) -> list[dict]:
        if not 0 <= self.sort_column < len(self.cols):
            return rows
        key = self.cols[self.sort_column].key
        full = [r for r in rows if r.get(key) is not None and r.get(key) != ""]
        empty = [r for r in rows if r.get(key) is None or r.get(key) == ""]
        full.sort(key=lambda r: _sort_key(r[key]),
                  reverse=self.sort_order == Qt.DescendingOrder)
        return full + empty  # empty cells always last

    def set_rows(self, rows: list[dict]) -> None:
        self.beginResetModel()
        self.rows = self._sorted(list(rows))
        self._text = [None] * len(self.rows)
        self._colors = [None] * len(self.rows)
        self.endResetModel()

    def restyle(self) -> None:
        """The colours changed (theme): work them out again."""
        self._colors = [None] * len(self.rows)
        if self.rows:
            self.dataChanged.emit(self.index(0, 0),
                                  self.index(len(self.rows) - 1, len(self.cols) - 1))

    def sort(self, column, order=Qt.AscendingOrder):
        self.sort_column, self.sort_order = column, order
        if not self.rows:
            return
        self.layoutAboutToBeChanged.emit()
        before = self.rows
        persistent = self.persistentIndexList()  # the selection: keep it on its row
        old = {id(r): i for i, r in enumerate(before)}
        texts, colors = self._text, self._colors
        self.rows = self._sorted(before)
        self._text = [texts[old[id(r)]] for r in self.rows]
        self._colors = [colors[old[id(r)]] for r in self.rows]
        new_pos = {id(r): i for i, r in enumerate(self.rows)}
        self.changePersistentIndexList(
            persistent, [self.index(new_pos[id(before[p.row()])], p.column())
                         for p in persistent])
        self.layoutChanged.emit()


# The keys that identify a row of a table, whatever the table (UX-015): a
# refresh keeps the selection on the row with the same values of those of
# them the row has. Values that change with new data (prices, counts) are
# never part of it.
ROW_ID_KEYS = ("id", "auction_id", "scan_id", "buy_id", "recipe_id", "region", "market",
               "house_id", "item_id", "suffix", "character", "taken_at", "day", "horizon")


def row_identity(row: dict | None):
    """What makes a row the same row after a refresh (None: no identity)."""
    if not row:
        return None
    key = tuple((k, row[k]) for k in ROW_ID_KEYS if k in row)
    return key or None


def reset_all_column_orders(prefs) -> None:
    """Forget the saved column order of every table and show the open ones in
    their default order (Settings > Window)."""
    prefs["column_order"] = {}
    for widget in _alive(_TABLES):
        widget.reset_column_order()


class DataTable(QWidget):
    """A table with sortable columns, a header menu to choose the columns and
    export them (CSV / Excel), remembered column widths, hidden columns and
    column order (drag a header to move its column).

    server_sort=True: clicking a header emits sort_changed and the page reads
    the rows again sorted by the database (for lists longer than the limit).
    """
    activated = Signal(dict)      # double click / Enter
    current_changed = Signal(object)  # dict or None
    sort_changed = Signal(str, bool)  # key, descending

    def __init__(self, key: str, cols: list[Col], prefs=None, server_sort: bool = False,
                 sort: tuple[str, bool] | None = None, row_menu=None, parent=None):
        super().__init__(parent)
        _TABLES.add(self)
        self.key = key
        self.prefs = prefs
        self.server_sort = server_sort
        self.row_menu = row_menu  # row -> [(text, callable)]
        self.model = TableModel(cols)
        self._context: object = None   # what the rows shown mean (set_rows)
        self.view = QTableView()
        self.view.setModel(self.model)
        self.view.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.view.setSelectionMode(QAbstractItemView.SingleSelection)
        self.view.setAlternatingRowColors(True)
        self.view.setWordWrap(False)
        self.view.verticalHeader().hide()
        self.view.verticalHeader().setDefaultSectionSize(26)
        self.view.setEditTriggers(QAbstractItemView.NoEditTriggers)
        header = self.view.horizontalHeader()
        header.setSectionsMovable(True)
        header.setHighlightSections(False)
        header.setStretchLastSection(True)
        header.setContextMenuPolicy(Qt.CustomContextMenu)
        header.customContextMenuRequested.connect(self._header_menu)
        header.setSortIndicatorShown(True)
        self._sort = sort
        if server_sort:
            header.setSectionsClickable(True)
            header.sectionClicked.connect(self._header_clicked)
        else:
            # no column until one is clicked (or `sort` is given): the order of the rows
            header.setSortIndicator(-1, Qt.AscendingOrder)
            self.view.setSortingEnabled(True)
        self.view.doubleClicked.connect(lambda _i: self._activate())
        self.view.selectionModel().currentRowChanged.connect(
            lambda *_a: self.current_changed.emit(self.current()))
        self.view.setContextMenuPolicy(Qt.CustomContextMenu)
        self.view.customContextMenuRequested.connect(self._row_menu)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.view)
        # What an empty table means and what to do (set_empty).
        self.empty = QLabel("", self.view.viewport())
        self.empty.setObjectName("Muted")
        self.empty.setWordWrap(True)
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.hide()
        self._save_timer = QTimer(self, singleShot=True, interval=600)
        self._save_timer.timeout.connect(self._save_widths)
        self._restoring_order = False
        # UX N-25: a ColumnFit (ui/fitcols.py) of the new window, or None (every
        # classic table): then nothing below changes.
        self.fit: Any = None
        self._apply_prefs()
        header.sectionResized.connect(lambda *_a: self._save_timer.start())
        header.sectionMoved.connect(lambda *_a: self._save_order())
        if sort:
            self._show_indicator()

    # -- columns ------------------------------------------------------------
    @property
    def cols(self) -> list[Col]:
        return self.model.cols

    def _user_hidden(self) -> set[str]:
        """Columns hidden by the user (header menu) or hidden by default."""
        if self.prefs is not None and self.key in self.prefs["hidden_columns"]:
            return self.prefs.hidden(self.key)
        return {c.key for c in self.cols if c.hidden}

    def _pro_masked(self) -> set[str]:
        """Pro columns hidden by the Simple view."""
        return set() if pro_view(self.prefs) else {c.key for c in self.cols if c.pro}

    def _hidden(self) -> set[str]:
        return self._user_hidden() | self._pro_masked()

    def apply_view(self) -> None:
        """Show or hide the Pro columns after the Simple / Pro switch."""
        if self.fit is not None:
            self.fit.refit()
            return
        hidden = self._hidden()
        for i, col in enumerate(self.cols):
            self.view.setColumnHidden(i, col.key in hidden)
            if col.key not in hidden and self.view.columnWidth(i) < 30:
                self.view.setColumnWidth(i, col.width or 100)

    def _apply_prefs(self) -> None:
        if self.fit is not None:    # the fit sets hidden columns and widths
            self._apply_order()
            self.fit.reload()
            return
        hidden = self._hidden()
        widths = (self.prefs["column_widths"].get(self.key, {}) if self.prefs else {})
        metrics = self.view.fontMetrics()
        for i, col in enumerate(self.cols):
            self.view.setColumnHidden(i, col.key in hidden)
            width = widths.get(col.key) or col.width or max(
                70, metrics.horizontalAdvance(col.title) + 34)
            self.view.setColumnWidth(i, width)
        self._apply_order()

    # -- column order -------------------------------------------------------
    def _saved_order(self) -> list[str]:
        if self.prefs is None:
            return []
        saved = self.prefs["column_order"].get(self.key)
        return list(saved) if isinstance(saved, list) else []

    def column_order(self) -> list[str]:
        """Column keys as shown, left to right (hidden ones included)."""
        header = self.view.horizontalHeader()
        return [self.cols[header.logicalIndex(v)].key for v in range(len(self.cols))]

    def _apply_order(self) -> None:
        """Show the columns in the saved order. A column that is not in the saved
        order (new in this version) goes right after the column before it in
        the default order; saved keys of columns that no longer exist are
        ignored."""
        keys = [c.key for c in self.cols]
        order = [k for k in dict.fromkeys(self._saved_order()) if k in keys]
        for i, key in enumerate(keys):
            if key in order:
                continue
            before = keys[i - 1] if i else None
            order.insert(order.index(before) + 1 if before in order else 0, key)
        header = self.view.horizontalHeader()
        self._restoring_order = True
        try:
            for visual, key in enumerate(order):
                logical = keys.index(key)
                current = header.visualIndex(logical)
                if current != visual:
                    header.moveSection(current, visual)
        finally:
            self._restoring_order = False

    def _save_order(self) -> None:
        if self._restoring_order or self.prefs is None:
            return
        orders = dict(self.prefs["column_order"])
        order = self.column_order()
        if order == [c.key for c in self.cols]:
            orders.pop(self.key, None)   # the default order: nothing to remember
        else:
            orders[self.key] = order
        self.prefs["column_order"] = orders

    def _save_widths(self) -> None:
        if self.prefs is None:
            return
        widths = dict(self.prefs["column_widths"])
        if self.fit is not None:    # only the widths changed by hand
            manual = self.fit.manual_widths()
            if manual:
                widths[self.key] = manual
            elif widths.pop(self.key, None) is None:
                return
        else:
            widths[self.key] = {c.key: self.view.columnWidth(i) for i, c in enumerate(self.cols)
                                if not self.view.isColumnHidden(i)}
        self.prefs["column_widths"] = widths

    def set_column_visible(self, key: str, visible: bool) -> None:
        if self.fit is not None:    # never saves what is hidden for lack of room
            self.fit.set_user_visible(key, visible)
            return
        i = next(i for i, c in enumerate(self.cols) if c.key == key)
        self.view.setColumnHidden(i, not visible)
        if self.view.columnWidth(i) < 30:
            self.view.setColumnWidth(i, 100)
        if self.prefs is not None:
            # The Simple view hides Pro columns without the user asking: keep
            # their own choice for those.
            masked, user = self._pro_masked(), self._user_hidden()
            self.prefs.set_hidden(self.key, {
                c.key for j, c in enumerate(self.cols)
                if (c.key in user if c.key in masked else self.view.isColumnHidden(j))})

    def _header_menu(self, pos) -> None:
        menu = QMenu(self)
        cols_menu = menu.addMenu("Columns")
        cols_menu.setToolTipsVisible(True)
        header = self.view.horizontalHeader()
        masked = self._pro_masked()
        for visual in range(len(self.cols)):   # in the order shown
            i = header.logicalIndex(visual)
            col = self.cols[i]
            if col.key in masked:   # Simple view: turn Pro columns on first
                action = QAction(f"{col.title} (Pro)", cols_menu, enabled=False)
                cols_menu.addAction(action)
                continue
            action = QAction(col.title, cols_menu, checkable=True)
            action.setChecked(not self.view.isColumnHidden(i))
            if self.fit is not None:
                action.setChecked(col.key not in self.fit.user_hidden())
                if self.fit.essential(col.key):
                    action.setEnabled(False)
                    action.setToolTip("Always shown")
                elif col.key in self.fit.hidden():
                    action.setText(f"{col.title} (no room: in the details)")
            action.toggled.connect(lambda on, k=col.key: self.set_column_visible(k, on))
            cols_menu.addAction(action)
        cols_menu.addSeparator()
        reset = cols_menu.addAction("Default columns")
        reset.setToolTip("Default columns, widths and order")
        reset.triggered.connect(self.reset_columns)
        order = cols_menu.addAction("Default column order")
        order.setEnabled(self.column_order() != [c.key for c in self.cols])
        order.triggered.connect(self.reset_column_order)
        if self.fit is not None:
            self.fit.add_menu_actions(menu)
        if any(c.pro for c in self.cols):
            pro = menu.addAction("Pro columns (every table)")
            pro.setCheckable(True)
            pro.setChecked(pro_view(self.prefs))
            pro.setToolTip("Simple view: the columns needed to decide. Pro: every analyst"
                           " column too (signal, fair value, stake...)")
            pro.toggled.connect(lambda on: set_pro_view(self.prefs, on))
        menu.addAction("Export to Excel / CSV...", self.export_dialog)
        menu.exec(self.view.horizontalHeader().mapToGlobal(pos))

    def reset_columns(self) -> None:
        if self.prefs is not None:
            hidden = dict(self.prefs["hidden_columns"])
            hidden.pop(self.key, None)
            self.prefs["hidden_columns"] = hidden
            widths = dict(self.prefs["column_widths"])
            widths.pop(self.key, None)
            self.prefs["column_widths"] = widths
        self.reset_column_order()

    def reset_column_order(self) -> None:
        """Back to the default column order (also forgets the saved one)."""
        if self.prefs is not None and self.key in self.prefs["column_order"]:
            orders = dict(self.prefs["column_order"])
            orders.pop(self.key, None)
            self.prefs["column_order"] = orders
        self._apply_prefs()

    # -- sorting ------------------------------------------------------------
    def _show_indicator(self) -> None:
        key, desc = self._sort
        i = next((i for i, c in enumerate(self.cols) if c.key == key), -1)
        order = Qt.DescendingOrder if desc else Qt.AscendingOrder
        if self.server_sort:
            self.view.horizontalHeader().setSortIndicator(i, order)
        elif i >= 0:
            self.view.sortByColumn(i, order)

    def _header_clicked(self, section: int) -> None:
        key = self.cols[section].key
        desc = not self._sort[1] if self._sort and self._sort[0] == key else (
            self.cols[section].kind in NUMERIC)
        self._sort = (key, desc)
        self._show_indicator()
        self.sort_changed.emit(key, desc)

    @property
    def sort(self) -> tuple[str, bool] | None:
        return self._sort

    # -- rows ---------------------------------------------------------------
    def set_rows(self, rows: list[dict], keep: str | None = None,
                 context: object = None) -> None:
        """Show `rows`. A refresh keeps what the player was doing (UX-015): the
        selected rows, the ticks of "check" columns, the scroll position and
        the sort. A row is the same row when its identity is the same
        (row_identity; keep: a key whose value alone identifies a row).

        context: what the rows mean (the market, the house, the character, the
        filters of the page...). The selection and the ticks are kept only
        when the caller passes the same context as the last time: a selection
        never crosses a change of market or filter, where the "same" row is
        another market's row ("Add selected" would act on a row the player
        never chose). Without a context nothing is kept but, as before N-04,
        the current row of a `keep=` table.

        A row that is gone, or whose identity is not unique (before or after
        the refresh), is not guessed: the selection is left without it."""
        same = context is not None and self._context is not None and context == self._context
        old = self.current()
        state = self._capture(keep) if same else None
        self._context = context
        self.model.set_rows(rows)
        if state is not None:
            self._restore(state, keep)
        elif context is None and keep and old is not None:
            self.select(lambda r: r.get(keep) == old.get(keep))   # as before N-04
        self._show_empty()

    # -- what a refresh keeps (UX-015) ----------------------------------------
    def _identity(self, row: dict, keep: str | None):
        key = ("keep", row.get(keep)) if keep else row_identity(row)
        try:
            hash(key)
        except TypeError:
            return None
        return key

    def _capture(self, keep: str | None) -> dict | None:
        rows = self.model.rows
        if not rows:
            return None
        idents = [self._identity(r, keep) for r in rows]
        seen: dict = {}
        for key in idents:
            if key is not None:
                seen[key] = seen.get(key, 0) + 1
        # an identity two rows shared before the refresh names neither of them
        unique = [key if key is not None and seen[key] == 1 else None for key in idents]
        current = self.view.currentIndex().row() if self.view.currentIndex().isValid() else -1
        top = self.view.rowAt(0)
        selected = sorted({i.row() for i in self.view.selectionModel().selectedRows()
                           if i.row() < len(rows)})
        checks = {c.key: {unique[i] for i, r in enumerate(rows) if r.get(c.key)}
                  for c in self.cols if c.kind == "check"}
        return {"current": unique[current] if current in selected else None,
                "column": max(0, self.view.currentIndex().column()),
                "selected": [unique[i] for i in selected],
                "checks": {k: v - {None} for k, v in checks.items() if v - {None}},
                "top": unique[top] if 0 <= top < len(rows) else None,
                "at_start": self.view.verticalScrollBar().value() == 0,
                "horizontal": self.view.horizontalScrollBar().value()}

    def _restore(self, state: dict, keep: str | None) -> None:
        rows = self.model.rows
        positions: dict = {}
        for i, r in enumerate(rows):
            key = self._identity(r, keep)
            if key is not None:
                positions.setdefault(key, []).append(i)

        def find(key) -> int | None:
            found = positions.get(key) if key is not None else None
            if not found:
                return None
            if len(found) > 1 and not keep:
                return None   # not unique: never another row
            return found[0]   # keep=: the first match, as before

        ticked = False
        for col_key, keys in state["checks"].items():
            for key in keys:
                i = find(key)
                if i is not None and not rows[i].get(col_key):
                    rows[i][col_key] = True
                    ticked = True
        if ticked:
            self.model.dataChanged.emit(self.model.index(0, 0),
                                        self.model.index(len(rows) - 1, len(self.cols) - 1))
            self.model.checked_changed.emit()
        # Exactly the rows that were selected (never one the player deselected):
        # the current row is put back only when it was one of them.
        selection = self.view.selectionModel()
        selection.clearSelection()
        current = find(state["current"])
        if current is not None:
            selection.setCurrentIndex(self.model.index(current, state["column"]),
                                      QItemSelectionModel.NoUpdate)
        chosen = [i for i in (find(k) for k in state["selected"]) if i is not None]
        if chosen:
            picked = QItemSelection()
            for i in chosen:
                picked.select(self.model.index(i, 0), self.model.index(i, len(self.cols) - 1))
            selection.select(picked, QItemSelectionModel.ClearAndSelect)
        # The scroll position: the row that was at the top stays at the top;
        # when it is gone (a filter), the current row is shown; else the start.
        top = None if state["at_start"] else find(state["top"])
        if top is not None:
            self.view.scrollTo(self.model.index(top, 0), QAbstractItemView.PositionAtTop)
        elif current is not None:
            self.view.scrollTo(self.model.index(current, 0))
        self.view.horizontalScrollBar().setValue(state["horizontal"])

    def set_empty(self, text: str) -> None:
        """Text shown in the table while it has no rows."""
        self.empty.setText(text)
        self._show_empty()

    def _show_empty(self) -> None:
        show = bool(self.empty.text()) and not self.model.rows
        if show:
            vp = self.view.viewport()
            self.empty.setGeometry(16, 8, max(100, vp.width() - 32), max(60, vp.height() - 16))
        self.empty.setVisible(show)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._show_empty()

    def set_style(self, style) -> None:
        self.model.style = style
        self.model.restyle()

    def rows(self) -> list[dict]:
        """The rows in the order shown."""
        return list(self.model.rows)

    def checked(self, key: str = "checked") -> list[dict]:
        """The rows ticked in a "check" column."""
        return [r for r in self.model.rows if r.get(key)]

    def set_all_checked(self, on: bool, key: str = "checked") -> None:
        self.model.set_all(key, on)

    def current(self) -> dict | None:
        index = self.view.currentIndex()
        if not index.isValid():
            return None
        return self.model.rows[index.row()] if index.row() < len(self.model.rows) else None

    def set_multi(self, on: bool = True) -> None:
        """Let the user pick several rows (Ctrl / Shift + click)."""
        self.view.setSelectionMode(QAbstractItemView.ExtendedSelection if on
                                   else QAbstractItemView.SingleSelection)

    def selected(self) -> list[dict]:
        """The selected rows, in the order shown (the current one when none)."""
        rows = sorted({i.row() for i in self.view.selectionModel().selectedRows()})
        out = [self.model.rows[i] for i in rows if i < len(self.model.rows)]
        if not out and self.current() is not None:
            out = [self.current()]
        return out

    def select(self, match) -> bool:
        for i, row in enumerate(self.model.rows):
            if match(row):
                index = self.model.index(i, 0)
                self.view.setCurrentIndex(index)
                self.view.scrollTo(index)
                return True
        return False

    def select_first(self) -> None:
        model = self.view.model()
        if model.rowCount():
            self.view.setCurrentIndex(model.index(0, 0))

    def _activate(self) -> None:
        row = self.current()
        if row is not None:
            self.activated.emit(row)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            self._activate()
        else:
            super().keyPressEvent(event)

    def _row_menu(self, pos) -> None:
        row = self.current()
        menu = QMenu(self)
        if row is not None and self.row_menu:
            for text, fn in self.row_menu(row):
                menu.addAction(text, lambda f=fn, r=row: f(r))
            menu.addSeparator()
        if any(c.pro for c in self.cols):
            pro = menu.addAction("Pro columns (every table)")
            pro.setCheckable(True)
            pro.setChecked(pro_view(self.prefs))
            pro.setToolTip("Simple view: the columns needed to decide. Pro: every analyst"
                           " column too (signal, fair value, stake...)")
            pro.toggled.connect(lambda on: set_pro_view(self.prefs, on))
        menu.addAction("Export to Excel / CSV...", self.export_dialog)
        menu.exec(self.view.viewport().mapToGlobal(pos))

    # -- export -------------------------------------------------------------
    def export_dialog(self) -> None:
        path, _filter = QFileDialog.getSaveFileName(
            self, "Export table", str(Path.home() / f"{self.key}.xlsx"),
            "Excel workbook (*.xlsx);;CSV (*.csv)")
        if not path:
            return
        try:
            self.export(Path(path))
        except OSError as exc:
            QMessageBox.warning(self, "Export", f"Could not save the file:\n{exc}")

    def export(self, path: Path) -> None:
        """Visible columns in the order shown, rows in the order shown (with a
        ColumnFit, also the columns hidden for lack of room: the file does not
        depend on the window's size)."""
        header = self.view.horizontalHeader()
        no_room = set(self.fit.hidden()) if self.fit is not None else set()
        order = sorted((header.visualIndex(i), i) for i in range(len(self.cols))
                       if not self.view.isColumnHidden(i) or self.cols[i].key in no_room)
        cols = [self.cols[i] for _v, i in order]
        by_key = {c.key: c for c in cols}
        head, body = export.table_rows([(c.key, c.title, c.kind) for c in cols], self.rows(),
                                       text=lambda k, r: cell_text(by_key[k], r))
        export.save_table(path, head, body)


class Card(QFrame):
    """A number with a title and a line below it."""

    def __init__(self, title: str, tip: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("Card")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(2)
        self.title = QLabel(title, objectName="CardTitle")
        self.value = QLabel("–", objectName="CardValue")
        self.sub = QLabel("", objectName="CardSub")
        self.sub.setWordWrap(True)
        for w in (self.title, self.value, self.sub):
            layout.addWidget(w)
        if tip:
            self.setToolTip(tip)

    def set(self, value: str, sub: str = "", tone: str | None = None) -> None:
        self.value.setText(value or "–")
        self.sub.setText(sub)
        color = colors().get(tone) if tone else None
        self.value.setStyleSheet(f"color: {color};" if color else "")


def card_row(cards: list[Card]) -> QWidget:
    w = QWidget()
    layout = QHBoxLayout(w)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(10)
    for c in cards:
        layout.addWidget(c, 1)
    return w


def label(text: str = "", muted: bool = False, wrap: bool = False, name: str = "") -> QLabel:
    w = QLabel(text)
    if name:
        w.setObjectName(name)
    if muted:
        w.setProperty("muted", True)
    w.setWordWrap(wrap)
    w.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.LinksAccessibleByMouse)
    w.setOpenExternalLinks(True)
    return w


def short_money(copper: float) -> str:
    if copper >= 10000:
        gold = copper / 10000
        return f"{gold:,.0f}g" if gold >= 100 else f"{gold:,.1f}g"
    if copper >= 100:
        return f"{copper / 100:.0f}s"
    return f"{copper:.0f}c"


def _nice_max(value: float) -> float:
    if value <= 0:
        return 1
    exp = 10 ** math.floor(math.log10(value))
    for step in (1, 2, 2.5, 5, 10):
        if value <= step * exp:
            return step * exp
    return 10 * exp


class Chart(QWidget):
    """Prices as lines (left axis, money) and units as bars (right axis),
    over time. Hover shows the values of the nearest point."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(260)
        self.setMouseTracking(True)
        self.lines: list[tuple[str, list[tuple[int, float]]]] = []
        self.bars: tuple[str, list[tuple[int, float]]] | None = None
        self.bar_seconds = 3600
        self.message = ""
        self.markers: list[tuple[int, str]] = []
        self._hover: int | None = None

    def set_data(self, lines, bars=None, bar_seconds: int = 3600, message: str = "",
                 markers=None) -> None:
        """markers: (time, label) drawn as dashed vertical lines (events)."""
        self.lines = [(name, [(t, v) for t, v in pts if v is not None]) for name, pts in lines]
        self.markers = list(markers or [])
        self.bars = bars
        self.bar_seconds = bar_seconds
        self.message = message
        self._hover = None
        self.update()

    def _times(self) -> list[int]:
        ts = {t for _n, pts in self.lines for t, _v in pts}
        if self.bars:
            ts |= {t for t, _v in self.bars[1]}
        return sorted(ts)

    def _area(self) -> QRectF:
        return QRectF(70, 30, max(10, self.width() - 70 - 56), max(10, self.height() - 30 - 34))

    def paintEvent(self, _event):
        c = colors()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(c["base"]))
        times = self._times()
        area = self._area()
        text_pen = QPen(QColor(c["muted"]))
        if not times:
            p.setPen(text_pen)
            p.drawText(self.rect(), Qt.AlignCenter, self.message or "No data for this period yet.")
            return
        t0, t1 = times[0], times[-1] + (self.bar_seconds if self.bars else 0)
        span = max(1, t1 - t0)

        def x_of(t):
            return area.left() + (t - t0) / span * area.width()

        prices = [v for _n, pts in self.lines for _t, v in pts]
        top = _nice_max(max(prices) * 1.05) if prices else 1
        units = [v for _t, v in self.bars[1]] if self.bars else []
        utop = _nice_max(max(units) * 1.1) if units and max(units) > 0 else 1

        def y_of(v, scale):
            return area.bottom() - v / scale * area.height()

        # grid and axes
        grid = QPen(QColor(c["border"]))
        grid.setStyle(Qt.DotLine)
        small = QFont(self.font())
        small.setPointSizeF(max(7.0, self.font().pointSizeF() - 1.5))
        p.setFont(small)
        for i in range(5):
            v = top * i / 4
            y = y_of(v, top)
            p.setPen(grid)
            p.drawLine(QPointF(area.left(), y), QPointF(area.right(), y))
            p.setPen(text_pen)
            p.drawText(QRectF(0, y - 8, area.left() - 6, 16), Qt.AlignRight | Qt.AlignVCenter,
                       short_money(v))
            if self.bars:
                p.drawText(QRectF(area.right() + 6, y - 8, 50, 16), Qt.AlignLeft | Qt.AlignVCenter,
                           f"{utop * i / 4:,.0f}")
        daily = self.bar_seconds >= 86400 or span > 4 * 86400
        for i in range(6):
            t = t0 + span * i / 5
            label_text = datetime.fromtimestamp(t).strftime("%d %b" if daily else "%d %b %H:%M")
            x = x_of(t)
            p.drawText(QRectF(x - 50, area.bottom() + 6, 100, 16), Qt.AlignCenter, label_text)

        # bars: units sold
        if self.bars:
            width = max(1.0, self.bar_seconds / span * area.width() * 0.8)
            color = QColor(c["chart_bars"])
            for t, v in self.bars[1]:
                if v:
                    y = y_of(v, utop)
                    p.fillRect(QRectF(x_of(t) + width * 0.1, y, width, area.bottom() - y), color)
        # event markers
        if self.markers:
            pen = QPen(QColor(c["muted"]), 1, Qt.DashLine)
            for t, text in self.markers:
                if not t0 <= t <= t1:
                    continue
                x = x_of(t)
                p.setPen(pen)
                p.drawLine(QPointF(x, area.top()), QPointF(x, area.bottom()))
                p.setPen(text_pen)
                p.drawText(QRectF(x + 3, area.top(), 120, 14), Qt.AlignLeft | Qt.AlignTop,
                           text if text != "Weekly reset" else "reset")
        # lines: prices
        for (name, pts), color in zip(self.lines, c["chart_lines"]):
            if not pts:
                continue
            pen = QPen(QColor(color), 2)
            p.setPen(pen)
            path = QPainterPath()
            path.moveTo(x_of(pts[0][0]), y_of(pts[0][1], top))
            for t, v in pts[1:]:
                path.lineTo(x_of(t), y_of(v, top))
            p.drawPath(path)
            if len(pts) < 60:
                for t, v in pts:
                    p.drawEllipse(QPointF(x_of(t), y_of(v, top)), 2.2, 2.2)

        # legend
        x = area.left()
        p.setFont(self.font())
        entries = [(n, col) for (n, _pts), col in zip(self.lines, c["chart_lines"])]
        if self.bars:
            entries.append((self.bars[0], c["chart_bars"]))
        for name, col in entries:
            p.fillRect(QRectF(x, 10, 12, 12), QColor(col))
            p.setPen(QPen(QColor(c["text"])))
            w = p.fontMetrics().horizontalAdvance(name)
            p.drawText(QRectF(x + 16, 4, w + 4, 24), Qt.AlignLeft | Qt.AlignVCenter, name)
            x += w + 36

        # hover
        if self._hover is not None:
            t = self._hover
            p.setPen(QPen(QColor(c["muted"]), 1, Qt.DashLine))
            p.drawLine(QPointF(x_of(t), area.top()), QPointF(x_of(t), area.bottom()))
        p.end()

    def mouseMoveEvent(self, event):
        times = self._times()
        if not times:
            return
        area = self._area()
        t0, t1 = times[0], times[-1] + (self.bar_seconds if self.bars else 0)
        pos = event.position().x()
        t = t0 + (pos - area.left()) / area.width() * max(1, t1 - t0)
        nearest = min(times, key=lambda x: abs(x - t))
        self._hover = nearest
        lines = [fmt.time_text(nearest)]
        for name, pts in self.lines:
            v = dict(pts).get(nearest)
            if v is not None:
                lines.append(f"{name}: {fmt.format_money(int(v))}")
        if self.bars:
            v = dict(self.bars[1]).get(nearest)
            if v is not None:
                lines.append(f"{self.bars[0]}: {v:,.0f}")
        QToolTip.showText(event.globalPosition().toPoint(), "\n".join(lines), self)
        self.update()

    def leaveEvent(self, _event):
        self._hover = None
        self.update()


class MoneyEdit(QWidget):
    """A price typed the way players think: gold, silver and copper boxes.
    Also takes "12g 34s 56c" pasted in the gold box. value() is in copper."""
    changed = Signal(int)

    def __init__(self, parent=None, copper: int = 0):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        self.g = QSpinBox(maximum=9_999_999, suffix=" g")
        self.s = QSpinBox(maximum=99, suffix=" s")
        self.c = QSpinBox(maximum=99, suffix=" c")
        for box in (self.g, self.s, self.c):
            box.setKeyboardTracking(False)
            box.valueChanged.connect(self._emit)
            lay.addWidget(box)
        self.g.lineEdit().textEdited.connect(self._pasted)
        self.setToolTip("Gold, silver and copper. You can also type or paste 12g 34s 56c in"
                        " the gold box.")
        self.set_value(copper)

    def _pasted(self, text: str) -> None:
        if any(ch in text.lower() for ch in "gsc ") and fmt.parse_money(text) is not None:
            QTimer.singleShot(0, lambda: self.set_value(fmt.parse_money(text), emit=True))

    def value(self) -> int:
        return self.g.value() * 10000 + self.s.value() * 100 + self.c.value()

    def set_value(self, copper: int | None, emit: bool = False) -> None:
        copper = max(0, int(copper or 0))
        for box in (self.g, self.s, self.c):
            box.blockSignals(True)
        self.g.setValue(copper // 10000)
        self.s.setValue(copper // 100 % 100)
        self.c.setValue(copper % 100)
        for box in (self.g, self.s, self.c):
            box.blockSignals(False)
        if emit:
            self.changed.emit(self.value())

    def _emit(self, *_a) -> None:
        self.changed.emit(self.value())
