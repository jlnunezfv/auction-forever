"""Settings > Price algorithm: every factor of the sell prices in one place.

Each factor shows its name with an (i) that explains it on hover, a slider and
a box for its value, its possible range, the recommended value and a button
that puts the recommended value back. A changed factor is marked, the header
counts them, and "Try it on an item" recomputes one item's 2 / 8 / 24 h prices
with the recommended values and with yours, side by side, before saving.
"""

from __future__ import annotations

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QFrame, QGridLayout, QGroupBox, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit, QPushButton, QScrollArea, QSlider,
                               QTableWidget, QTableWidgetItem, QToolButton, QVBoxLayout, QWidget)

from .. import fmt, tuning
from .settings_analysis import DOT, _editor, _get, _set, changed_from_default, matches
from .theme import colors
from .widgets import label

SLIDER_STEPS = 1000
COLUMN_WIDTHS = (330, 0, 120, 100, 30)  # fixed, so the sections line up
# Factors read by the statistics run (stored), not when an item is opened: the
# preview cannot show them until the next statistics computation.
NEEDS_RUN = {"floor_q", "k_shrink", "min_engine_units", "own_weight"}


def range_text(p: tuning.Param) -> str:
    if p.kind == "bool":
        return "on or off"
    return f"{tuning.show(p, p.lo)} – {tuning.show(p, p.hi)}"


def tooltip(p: tuning.Param) -> str:
    """The text of the (i) of a factor."""
    rows = [f"<b>{p.label}</b>", p.help,
            f"Range: {range_text(p)}. Recommended: {tuning.show(p, p.default)}."]
    if p.key in NEEDS_RUN:
        rows.append("Applies after the next statistics computation (not in the preview).")
    return "<p>" + "</p><p>".join(rows) + "</p>"


class FactorRow(QObject):
    """One factor: name (i) | slider and value | range | recommended | reset."""
    changed = Signal()

    def __init__(self, p: tuning.Param, grid: QGridLayout, row: int, parent=None):
        super().__init__(parent)
        self.p = p
        name = QLabel(p.label)
        name.setWordWrap(True)
        info = QLabel("ⓘ")
        info.setToolTip(tooltip(p))
        info.setCursor(Qt.WhatsThisCursor)
        info.setStyleSheet(f"color: {colors().get('blue', '#2563eb')}; font-size: 12pt;")
        info.setAccessibleName(f"About {p.label}")
        head = QHBoxLayout()
        head.setSpacing(4)
        head.addWidget(name, 1)
        head.addWidget(info)
        self.name = name
        self.editor = _editor(p)
        self.editor.setToolTip(p.help)
        self.slider = None
        value = QHBoxLayout()
        value.setSpacing(8)
        if p.kind != "bool" and p.kind != "money":
            self.slider = QSlider(Qt.Horizontal)
            self.slider.setRange(0, SLIDER_STEPS)
            self.slider.setMinimumWidth(160)
            self.slider.setToolTip(p.help)
            self.slider.valueChanged.connect(self._slid)
            value.addWidget(self.slider, 1)
            self.editor.valueChanged.connect(self._typed)
            self.editor.setFixedWidth(100)
        elif p.kind == "money":
            self.editor.changed.connect(self._typed)
        else:
            self.editor.toggled.connect(self._typed)
        value.addWidget(self.editor)
        self.range = label(range_text(p), muted=True)
        self.recommended = label(tuning.show(p, p.default), muted=True)
        self.reset = QToolButton(text="↺")
        self.reset.setToolTip(f"Back to the recommended value ({tuning.show(p, p.default)})")
        self.reset.setAccessibleName(f"Reset {p.label}")
        self.reset.clicked.connect(self.to_recommended)
        holder = QWidget()
        holder.setLayout(value)
        name_box = QWidget()
        name_box.setLayout(head)
        self.cells = (name_box, holder, self.range, self.recommended, self.reset)
        for col, w in enumerate(self.cells):
            if col != 1:
                w.setFixedWidth(COLUMN_WIDTHS[col])
            grid.addWidget(w, row, col)
        self._busy = False

    # -- value ---------------------------------------------------------------
    def _to_slider(self, v: float) -> int:
        p = self.p
        span = p.hi - p.lo
        return int(round((float(v) - p.lo) / span * SLIDER_STEPS)) if span else 0

    def _from_slider(self, pos: int) -> float:
        p = self.p
        v = p.lo + (p.hi - p.lo) * pos / SLIDER_STEPS
        if isinstance(p.default, int) and not isinstance(p.default, bool):
            return round(v)
        return v

    def _slid(self, pos: int) -> None:
        if self._busy:
            return
        v = self._from_slider(pos)
        self._busy = True
        _set(self.p, self.editor, v)
        self._busy = False
        self._mark()

    def _typed(self, *_a) -> None:
        if self._busy:
            return
        if self.slider is not None:
            self._busy = True
            self.slider.setValue(self._to_slider(self.value()))
            self._busy = False
        self._mark()

    def value(self):
        return self.p.clean(_get(self.p, self.editor))

    def set_value(self, v) -> None:
        self._busy = True
        _set(self.p, self.editor, v)
        if self.slider is not None:
            self.slider.setValue(self._to_slider(v))
        self._busy = False
        self._mark()

    def is_changed(self) -> bool:
        return changed_from_default(self.p, self.value())

    def set_shown(self, on: bool) -> None:
        for w in self.cells:
            w.setVisible(on)

    def to_recommended(self) -> None:
        self.set_value(self.p.default)

    def _mark(self) -> None:
        changed = self.is_changed()
        self.reset.setEnabled(changed)
        self.name.setText(f"{DOT} {self.p.label}" if changed else self.p.label)
        self.name.setStyleSheet(f"color: {colors()['orange']}; font-weight: 600;"
                                if changed else "")
        self.name.setToolTip("Changed from the recommended value" if changed else "")
        self.changed.emit()


class PricingTab(QWidget):
    """The Price algorithm tab (tuning group "sell"). Same interface as
    AnalysisTab: group, editors, set_values(), values(), defaults(),
    changed_keys(), filter(), changed."""
    changed = Signal()

    def __init__(self, group: str, text: str, page=None, parent=None):
        super().__init__(parent)
        self.group = group
        self.page = page
        self.params = [p for p in tuning.PARAMS if p.group == group]
        self.rows: dict[str, FactorRow] = {}
        self.editors: dict[str, QWidget] = {}
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        head = QHBoxLayout()
        head.addWidget(label(
            text + " Hover the ⓘ next to a factor to see what it does. The recommended values"
            " are the ones the method was designed and tested with; change one at a time and"
            " use \"Try it on an item\" to see its effect before you save.", muted=True,
            wrap=True), 1)
        self.reset_all = QPushButton("Reset to recommended")
        self.reset_all.setToolTip("Put every factor of this tab back to its recommended value"
                                  " (save to keep it)")
        self.reset_all.clicked.connect(self.defaults)
        head.addWidget(self.reset_all)
        outer.addLayout(head)
        self.summary = label(wrap=True)
        outer.addWidget(self.summary)

        body = QWidget()
        lay = QVBoxLayout(body)
        lay.addWidget(self._preview_box())
        sections = [s for s in tuning.SECTIONS if any(p.section == s for p in self.params)]
        sections += sorted({p.section for p in self.params} - set(sections))
        self.boxes: list[tuple[QGroupBox, list[str]]] = []
        for n, section in enumerate(sections, 1):
            box = QGroupBox(f"{n}. {section or 'Other'}")
            self.boxes.append((box, [p.key for p in self.params if p.section == section]))
            grid = QGridLayout(box)
            grid.setHorizontalSpacing(14)
            grid.setColumnStretch(1, 1)
            for col, title in enumerate(("Factor", "Value", "Range", "Recommended", "")):
                head_label = label(title, muted=True)
                if col != 1:
                    head_label.setFixedWidth(COLUMN_WIDTHS[col])
                grid.addWidget(head_label, 0, col)
            r = 1
            for p in self.params:
                if p.section != section:
                    continue
                row = FactorRow(p, grid, r, box)
                row.changed.connect(self._count)
                self.rows[p.key] = row
                self.editors[p.key] = row.editor
                r += 1
            lay.addWidget(box)
        lay.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)
        self.defaults()

    # -- preview -------------------------------------------------------------
    def _preview_box(self) -> QGroupBox:
        box = QGroupBox("Try it on an item")
        lay = QVBoxLayout(box)
        row = QHBoxLayout()
        self.item_box = QLineEdit(placeholderText="Item name or ID, e.g. Linen Cloth")
        self.item_box.returnPressed.connect(self.preview)
        go = QPushButton("Compare prices")
        go.setToolTip("Recompute this item's 2 / 8 / 24 h prices in your auction house with"
                      " the recommended values and with the values on this tab (not saved yet)")
        go.clicked.connect(self.preview)
        row.addWidget(self.item_box, 1)
        row.addWidget(go)
        lay.addLayout(row)
        self.preview_note = label(muted=True, wrap=True)
        lay.addWidget(self.preview_note)
        self.preview_table = QTableWidget(0, 5)
        self.preview_table.setHorizontalHeaderLabels(
            ["Sell within", "Recommended: price", "chance", "Your values: price", "chance"])
        self.preview_table.verticalHeader().hide()
        self.preview_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.preview_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.preview_table.setFrameShape(QFrame.NoFrame)
        self.preview_table.setFixedHeight(4 * 30 + 6)
        self.preview_table.hide()
        lay.addWidget(self.preview_table)
        return box

    def preview(self) -> None:
        page = self.page
        text = self.item_box.text().strip()
        if page is None or not text:
            self.preview_note.setText("Type an item name or ID first.")
            return
        mine = self.values()
        base = tuning.current()
        recommended = {**base, **{p.key: p.default for p in self.params}}
        yours = {**base, **mine}
        market = page.shared.ctx.market
        data = page.data
        self.preview_note.setText("Computing...")

        def work():
            hits = data.search_items(text, 1)
            if not hits:
                return None
            item = hits[0]
            out = {"name": item.get("name") or item.get("wowhead_name")
                   or f"Item {item['item_id']}"}
            for key, values in (("rec", recommended), ("mine", yours)):
                with tuning.trial(values):
                    out[key] = data.item_analysis(item["item_id"], "", market)
            return out

        page.shared.background(work, self._show_preview, name="Price preview",
                               failed=lambda m: self.preview_note.setText(m))

    def _show_preview(self, result) -> None:
        if result is None:
            self.preview_note.setText("No item found with that name or ID.")
            self.preview_table.hide()
            return
        rec, mine = result.get("rec"), result.get("mine")
        if rec is None or mine is None or not rec.horizons:
            self.preview_note.setText(f"{result['name']}: no sell prices in this auction house"
                                      " yet (no sales seen, or no data).")
            self.preview_table.hide()
            return
        k = mine.k or {}
        parts = [f"{result['name']} in the {mine.market_name or mine.market} auction house."]
        if k.get("min_price_now"):
            parts.append(f"Cheapest listing at the last download:"
                         f" {fmt.format_money(k['min_price_now'])}.")
        if k.get("p50"):
            parts.append(f"Usual sale price (P50): {fmt.format_money(k['p50'])}.")
        if any(self.rows[key].is_changed() for key in NEEDS_RUN if key in self.rows):
            parts.append("Some changed factors only apply after the next statistics run.")
        self.preview_note.setText(" ".join(parts))
        table = self.preview_table
        table.setRowCount(0)
        by_rec = {h["hours"]: h for h in rec.horizons}
        for h in mine.horizons:
            r = by_rec.get(h["hours"], {})
            row = table.rowCount()
            table.insertRow(row)
            cells = (h["horizon"], self._price(r), self._chance(r), self._price(h),
                     self._chance(h))
            for col, text in enumerate(cells):
                item = QTableWidgetItem(text)
                note = (r if col in (1, 2) else h).get("note") if col else ""
                if note:
                    item.setToolTip(note)
                if col == 3 and h.get("price") != r.get("price"):
                    item.setForeground(QColor(colors()["orange"]))
                table.setItem(row, col, item)
        table.show()

    @staticmethod
    def _price(h: dict) -> str:
        if not h:
            return ""
        if h.get("price"):
            return fmt.format_money(h["price"])
        return "wait" if h.get("wait") else "–"

    @staticmethod
    def _chance(h: dict) -> str:
        return f"{h['prob']:.0%}" if h and h.get("prob") is not None else ""

    # -- values --------------------------------------------------------------
    def changed_keys(self) -> list[str]:
        return [key for key, r in self.rows.items() if r.is_changed()]

    def filter(self, query: str) -> int:
        """Show only the factors whose name or description has every word of
        the search; returns how many are shown."""
        shown = 0
        for box, keys in self.boxes:
            here = 0
            for key in keys:
                p = self.rows[key].p
                ok = not query or matches(query, p.label, p.help, p.key, p.section)
                self.rows[key].set_shown(ok)
                here += ok
            box.setVisible(here > 0)
            shown += here
        return shown

    def _count(self) -> None:
        self.changed.emit()
        n = sum(1 for r in self.rows.values() if r.is_changed())
        self.reset_all.setEnabled(n > 0)
        if n:
            self.summary.setText(f"{n} of {len(self.rows)} factors differ from the recommended"
                                 f" values (marked {DOT} in orange). Save to use them.")
        else:
            self.summary.setText(f"All {len(self.rows)} factors are at their recommended"
                                 " values.")

    def set_values(self, values: dict) -> None:
        vals = tuning.clean(values)
        for key, row in self.rows.items():
            row.set_value(vals[key])
        self._count()

    def values(self) -> dict:
        return {key: row.value() for key, row in self.rows.items()}

    def set_value(self, key: str, value) -> None:
        """One factor of the form (the Reconfigure window); save to keep it."""
        self.rows[key].set_value(self.rows[key].p.clean(value))
        self._count()

    def defaults(self) -> None:
        for row in self.rows.values():
            row.to_recommended()
        self._count()
