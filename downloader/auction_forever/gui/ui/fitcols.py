"""ColumnFit: column priorities instead of sideways scrolling (UX N-25, design 30 §2.3).

Each column of a table of the new window has a priority, P1 (needed to decide
or to do the main action) to P5 (analysis). When the table's viewport is too
narrow for every column, the columns are hidden from the lowest priority up:

* the visible columns are always a prefix of the columns sorted by priority
  (then by their order): a column never shows while a more important one is
  hidden for lack of room;
* P1 is never hidden, never shrunk below its width and its header is never cut;
* the space left goes to the stretch columns (Item, Why);
* "All columns" (``show_all``) is the only case in which the table may scroll
  sideways on purpose; a manual width that leaves no room for P1 is the other
  (then "Reset widths" puts the default widths back). A stretch column's
  manual width is softer: it only uses the space left, so a drag of Item's
  edge on a large monitor (which stores its stretched width) never hides a
  column or pushes P1 out at a smaller size;
* the font is never reduced: widths are measured with ``QFontMetrics`` of the
  header and of a sample of the content, at the real scale;
* the values of the hidden columns are given to a detail panel
  (``detail_values`` / ``detail_widget``).

What is hidden for lack of room is never saved: ``prefs["hidden_columns"]``
keeps only what the player hides by hand and ``prefs["column_widths"]`` only
the widths changed by hand, both under table keys of the new window
(``NEW_TABLE_KEYS``), so the saved widths of the classic tables are never
touched. No page uses ColumnFit yet: N-20, N-21 and N-23 adopt it.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from PySide6.QtCore import QEvent, QObject, QTimer, Signal
from PySide6.QtWidgets import QFormLayout, QLabel, QMenu, QPushButton, QWidget

from ..widgets import DataTable, cell_text, pro_view

# Table keys of the new window. The classic window never uses them, so the
# widths, order and hidden columns it saved stay as they are (design 30 §2.3.4).
NEW_TABLE_KEYS = frozenset({"today_sell", "today_actions_v2", "flips_inbox", "flips_held",
                            "flips_excluded", "flips_vendor", "flips_between", "sellqueue_v2",
                            "shopping_v2"})

PRIORITIES = (1, 2, 3, 4, 5)
HEADER_PAD = 28     # px around a header text: margins and the sort arrow
CELL_PAD = 16       # px around a cell text
ALL_COLUMNS = "All columns"
ESSENTIAL_COLUMNS = "Essential columns"


@dataclass(frozen=True)
class ColumnRule:
    """How one column takes part in the fit.

    priority: 1 (never hidden) to 5. min_width: logical px at the least; the
    width used is the largest of it, the header text and ``sample`` (the widest
    usual content, e.g. "99,999g 99s 99c"). stretch: takes the space left.
    analyst: shown only in the Analyst (Pro) view, like ``Col.pro``.
    detail: False for a column that is not a value of the row (the action
    button): the detail panel leaves it out."""

    priority: int
    min_width: int
    stretch: bool = False
    analyst: bool = False
    sample: str = ""
    detail: bool = True

    def __post_init__(self) -> None:
        if self.priority not in PRIORITIES:
            raise ValueError(f"priority must be 1..5, not {self.priority!r}")
        if self.min_width <= 0:
            raise ValueError("min_width must be > 0")


def plan(order: Sequence[str], rules: Mapping[str, ColumnRule], widths: Mapping[str, int],
         width: int, show_all: bool = False) -> list[str]:
    """The columns to show (in ``order``) in ``width`` px.

    P1 always; then the others by priority, then order, while they fit. The
    first one that does not fit stops the fill, so a lower priority never
    shows while a higher one is hidden. ``show_all``: every column."""
    if show_all:
        return list(order)
    ranked = sorted(order, key=lambda k: (rules[k].priority, order.index(k)))
    shown = {k for k in ranked if rules[k].priority == 1}
    used = sum(widths[k] for k in shown)
    for key in ranked:
        if key in shown:
            continue
        if used + widths[key] > width:
            break
        shown.add(key)
        used += widths[key]
    return [k for k in order if k in shown]


def distribute(shown: Sequence[str], rules: Mapping[str, ColumnRule], widths: Mapping[str, int],
               width: int, fixed: Iterable[str] = ()) -> dict[str, int]:
    """Widths of the shown columns: the space left goes in equal parts to the
    stretch columns (not to the ones in ``fixed``, sized by hand)."""
    out = {k: widths[k] for k in shown}
    left = width - sum(out.values())
    fixed = set(fixed)
    grow = [k for k in shown if rules[k].stretch and k not in fixed]
    if left > 0 and grow:
        part, extra = divmod(left, len(grow))
        for i, key in enumerate(grow):
            out[key] += part + (1 if i < extra else 0)
    return out


class ColumnFit(QObject):
    """Fits a DataTable of the new window to its viewport's width (see module).

    ``hidden_changed(keys)``: the columns hidden for lack of room changed (the
    "N columns hidden" indicator). ``all_changed(on)``: "All columns" toggled."""

    hidden_changed = Signal(list)
    all_changed = Signal(bool)

    def __init__(self, table: DataTable, spec: Mapping[str, ColumnRule],
                 parent: QObject | None = None):
        super().__init__(parent or table)
        if table.key not in NEW_TABLE_KEYS:
            raise ValueError(f"{table.key!r} is not a table key of the new window"
                             " (NEW_TABLE_KEYS): the classic saved widths must not change")
        keys = [c.key for c in table.cols]
        unknown = set(spec) - set(keys)
        if unknown:
            raise ValueError(f"rules for unknown columns: {sorted(unknown)}")
        if not any(r.priority == 1 for r in spec.values()):
            raise ValueError("at least one column must be P1")
        self.table = table
        # a column without a rule: P5, at its declared width
        self.rules: dict[str, ColumnRule] = {
            c.key: spec.get(c.key) or ColumnRule(5, c.width or 80, analyst=c.pro)
            for c in table.cols}
        self._all = False
        self._busy = False
        self._absent_ctx: set[str] = set()      # not applicable now (set_absent)
        self._local_hidden = {c.key for c in table.cols if c.hidden}   # without prefs
        self._hidden: list[str] = []
        self._widths: dict[str, int] = {}
        self._manual = self._saved_manual()
        self._later = QTimer(self, singleShot=True, interval=0)
        self._later.timeout.connect(self.refit)
        view = table.view
        header = view.horizontalHeader()
        header.setStretchLastSection(False)     # the space left goes to the stretch columns
        header.sectionResized.connect(self._section_resized)
        # kept here: compared by identity, never called after they are gone
        self._watched = {"viewport": view.viewport(), "view": view, "header": header}
        for w in self._watched.values():
            w.installEventFilter(self)
        view.destroyed.connect(self._gone)
        table.fit = self
        self.refit()

    # -- state --------------------------------------------------------------
    @property
    def all_columns(self) -> bool:
        return self._all

    def essential(self, key: str) -> bool:
        return self.rules[key].priority == 1

    def essential_keys(self) -> list[str]:
        return [c.key for c in self.table.cols if self.essential(c.key)]

    def hidden(self) -> list[str]:
        """Columns hidden for lack of room, in the order shown."""
        return list(self._hidden)

    def widths(self) -> dict[str, int]:
        """The width given to each shown column by the last fit."""
        return dict(self._widths)

    def manual_widths(self) -> dict[str, int]:
        """Widths changed by hand (the only widths saved in prefs)."""
        return dict(self._manual)

    def user_hidden(self) -> set[str]:
        """Columns hidden by hand (or hidden by default). P1 never is."""
        t = self.table
        keys = t._user_hidden() if t.prefs is not None else set(self._local_hidden)
        return {k for k in keys if k in self.rules and not self.essential(k)}

    def _pro_masked(self) -> set[str]:
        if pro_view(self.table.prefs):
            return set()
        return {k for k, r in self.rules.items() if r.analyst} | self.table._pro_masked()

    def absent(self) -> set[str]:
        """Not part of the table now: hidden by hand, Analyst-only in the Simple
        view, or not applicable (set_absent). Never counted as hidden."""
        return self.user_hidden() | self._pro_masked() | (self._absent_ctx - set(
            self.essential_keys()))

    # -- widths ---------------------------------------------------------------
    def natural_width(self, key: str) -> int:
        """The width of a column before the stretch: by hand, else measured."""
        if key in self._manual:
            return self._manual[key]
        return self.measured_width(key)

    def measured_width(self, key: str) -> int:
        """The width of a column from its rule, header and sample (no manual width)."""
        rule = self.rules[key]
        col = next(c for c in self.table.cols if c.key == key)
        view = self.table.view
        width = max(rule.min_width,
                    view.horizontalHeader().fontMetrics().horizontalAdvance(col.title)
                    + HEADER_PAD)
        if rule.sample:
            width = max(width, view.fontMetrics().horizontalAdvance(rule.sample) + CELL_PAD)
        return width

    def available_width(self) -> int:
        return self.table.view.viewport().width()

    # -- the fit --------------------------------------------------------------
    def refit(self) -> None:
        if self._busy or not self._watched:
            return
        t = self.table
        t.view.ensurePolished()     # measure with the style's font, even before show
        t.view.horizontalHeader().ensurePolished()
        absent = self.absent()
        order = [k for k in t.column_order() if k not in absent]
        natural = {k: self.natural_width(k) for k in order}
        width = self.available_width()
        base = dict(natural)
        # A stretch column sized by hand (often a nudge that froze its stretched
        # width) is planned at no more than its measured width, then gets its
        # manual width only out of the space left: it never hides a column.
        soft = [] if self._all else [k for k in order
                                     if k in self._manual and self.rules[k].stretch]
        for key in soft:
            base[key] = min(natural[key], self.measured_width(key))
        shown = plan(order, self.rules, base, width, self._all)
        left = width - sum(base[k] for k in shown)
        for key in soft:
            if key in shown and natural[key] > base[key]:
                give = max(0, min(natural[key] - base[key], left))
                base[key] += give
                left -= give
        self._widths = distribute(shown, self.rules, base, width, fixed=self._manual)
        self._busy = True
        try:
            for i, col in enumerate(t.cols):
                visible = col.key in self._widths
                t.view.setColumnHidden(i, not visible)
                if visible and t.view.columnWidth(i) != self._widths[col.key]:
                    t.view.setColumnWidth(i, self._widths[col.key])
        finally:
            self._busy = False
        hidden = [k for k in order if k not in self._widths]
        if hidden != self._hidden:
            self._hidden = hidden
            self.hidden_changed.emit(list(hidden))

    def reload(self) -> None:
        """The table's saved columns changed (reset, order): read them again."""
        self._manual = self._saved_manual()
        self.refit()

    def show_all(self, on: bool) -> None:
        """"All columns" (sideways scroll allowed) / "Essential columns"."""
        if bool(on) == self._all:
            return
        self._all = bool(on)
        self.refit()
        self.all_changed.emit(self._all)

    def set_absent(self, keys: Iterable[str]) -> None:
        """Columns that do not apply to the rows shown (Today's Market with one
        market only). P1 columns cannot be absent."""
        self._absent_ctx = {k for k in keys if k in self.rules}
        self.refit()

    def set_user_visible(self, key: str, visible: bool) -> None:
        """The header menu: show / hide a column by hand (saved). P1 stays."""
        if self.essential(key):
            return
        user = self.user_hidden()
        (user.discard if visible else user.add)(key)
        if self.table.prefs is not None:
            self.table.prefs.set_hidden(self.table.key, user)
        else:
            self._local_hidden = user
        self.refit()

    def reset_widths(self) -> None:
        """Forget the widths changed by hand."""
        self._manual = {}
        prefs = self.table.prefs
        if prefs is not None and self.table.key in prefs["column_widths"]:
            widths = dict(prefs["column_widths"])
            widths.pop(self.table.key, None)
            prefs["column_widths"] = widths
        self.refit()

    def _saved_manual(self) -> dict[str, int]:
        prefs = self.table.prefs
        saved = prefs["column_widths"].get(self.table.key, {}) if prefs is not None else {}
        return {k: int(v) for k, v in saved.items()
                if k in self.rules and isinstance(v, int) and v > 0}

    def _section_resized(self, logical: int, _old: int, new: int) -> None:
        if self._busy or self.table._restoring_order or new <= 0:
            return
        key = self.table.cols[logical].key
        if self._widths.get(key) == new:
            return
        self._manual[key] = new
        self.table._save_timer.start()
        self._later.start()

    def _gone(self, *_a) -> None:
        self._watched = {}
        self._later.stop()

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 - Qt name
        watched = self._watched
        if not watched or self._busy:
            return False
        kind = event.type()
        if ((obj is watched["viewport"] and kind == QEvent.Type.Resize)
                or (obj in (watched["view"], watched["header"])
                    and kind in (QEvent.Type.FontChange, QEvent.Type.StyleChange))):
            self.refit()
        return False

    # -- the indicator and the header menu -----------------------------------
    def indicator_text(self) -> str:
        """"3 columns hidden · All columns", or "" when nothing is hidden."""
        if self._all:
            return ESSENTIAL_COLUMNS
        n = len(self._hidden)
        if not n:
            return ""
        return f"{n} column{'s' if n != 1 else ''} hidden \u00b7 {ALL_COLUMNS}"

    def toggle_button(self, parent: QWidget | None = None) -> QPushButton:
        """The "N columns hidden · All columns" / "Essential columns" button.
        It is hidden while every column fits."""
        button = QPushButton(parent)
        button.setObjectName("ColumnFitToggle")
        button.setToolTip("All columns: the table may scroll sideways. Hidden values are"
                          " also in the detail panel of each row.")

        def update(*_a) -> None:
            button.setText(self.indicator_text())
            button.setVisible(bool(self.indicator_text()))

        button.clicked.connect(lambda: self.show_all(not self._all))
        self.hidden_changed.connect(update)
        self.all_changed.connect(update)
        update()
        return button

    def add_menu_actions(self, menu: QMenu) -> None:
        """Entries of the table's header menu."""
        every = menu.addAction(ALL_COLUMNS)
        every.setCheckable(True)
        every.setChecked(self._all)
        every.setToolTip("Every column; the table may scroll sideways")
        every.toggled.connect(self.show_all)
        reset = menu.addAction("Reset widths")
        reset.setEnabled(bool(self._manual))
        reset.setToolTip("Default widths: the columns hidden for lack of room come back"
                         " first")
        reset.triggered.connect(self.reset_widths)

    # -- the detail panel -----------------------------------------------------
    def detail_keys(self, only_hidden: bool = False) -> list[str]:
        """Columns a detail panel shows: every column of the view (the ones
        hidden for lack of room included), or only those."""
        if only_hidden:
            return self.hidden()
        absent = self._pro_masked() | self._absent_ctx
        technical = {c.key for c in self.table.cols if c.hidden} & self.user_hidden()
        return [k for k in self.table.column_order() if k not in absent | technical
                and self._kind(k) != "check" and self.rules[k].detail]

    def _kind(self, key: str) -> str:
        return next(c.kind for c in self.table.cols if c.key == key)

    def detail_values(self, row: dict, only_hidden: bool = False) -> list[tuple[str, str, str]]:
        """[(key, title, text)] of a row for a detail panel, as the table writes them."""
        cols = {c.key: c for c in self.table.cols}
        return [(k, cols[k].title, cell_text(cols[k], row))
                for k in self.detail_keys(only_hidden)]

    def detail_widget(self, row: dict, only_hidden: bool = False) -> QWidget:
        """A body for DetailPanel.open(): one line per value; the values hidden
        in the table carry the "hiddenInTable" property."""
        body = QWidget()
        body.setObjectName("ColumnFitDetail")
        form = QFormLayout(body)
        hidden = set(self._hidden)
        for key, title, text in self.detail_values(row, only_hidden):
            value = QLabel(text)
            value.setObjectName(f"detail_{key}")
            value.setWordWrap(True)
            value.setProperty("hiddenInTable", key in hidden)
            form.addRow(QLabel(title), value)
        return body
