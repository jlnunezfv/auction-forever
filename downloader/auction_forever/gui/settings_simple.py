"""Settings > Simple: the ten settings most players need, on one screen.

Every value shown here is the same setting as in the Advanced view (the
Simple view writes into the Advanced editors, so Save keeps both), except the
budget, the theme and the item names, which are window preferences saved at
once (prefs.json), like in the rest of the app. The Risk preset moves several
Flipping settings together (riskpreset.py).
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from PySide6.QtWidgets import (QCheckBox, QComboBox, QFormLayout, QGroupBox, QHBoxLayout,
                               QLineEdit, QPushButton, QScrollArea, QSpinBox, QVBoxLayout,
                               QWidget)

from .. import addon_install, broker_export, riskpreset, tuning
from ..config import NESTED_HELP
from .settings_analysis import _get, _set
from .widgets import MoneyEdit, label

SELL_WITHIN = (2, 8, 24)
# The settings of the Simple view that live in the Advanced tabs (tuning.py).
SIMPLE_PARAMS = ("timing_horizon", "sell_target", "craft_floor") + riskpreset.KEYS


class SimpleView(QWidget):
    """The Simple view of the Settings page (page = SettingsPage)."""

    def __init__(self, page, parent=None):
        super().__init__(parent)
        self.page = page
        self._busy = False
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(label(
            "The settings most players need. Every other setting, with its explanation and"
            " recommended value, is in <b>Advanced</b>. Changes here are kept with"
            " <b>Save settings</b>; budget, theme and item names are kept at once.",
            muted=True, wrap=True))
        body = QWidget()
        lay = QVBoxLayout(body)
        lay.addWidget(self._game_box())
        lay.addWidget(self._sell_box())
        lay.addWidget(self._buy_box())
        lay.addWidget(self._window_box())
        lay.addStretch(1)
        for w in (self.sell_within, self.target, self.risk, self.theme, self.names):
            w.setMaximumWidth(280)
        self.budget.setMaximumWidth(360)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)

    # -- building ------------------------------------------------------------
    def _game_box(self) -> QGroupBox:
        page = self.page
        box = QGroupBox("Your game")
        form = QFormLayout(box)
        self.house = label(wrap=True)
        change = QPushButton("Change...")
        change.setToolTip("Choose the house by hand in Advanced > General")
        change.clicked.connect(lambda: page.show_advanced("auction house"))
        row = QHBoxLayout()
        row.addWidget(self.house, 1)
        row.addWidget(change)
        form.addRow("Your auction house", row)
        self.characters = label(wrap=True)
        form.addRow("Characters found", self.characters)
        self.addons = QLineEdit(placeholderText=r"...\World of Warcraft\_forever_\Interface\AddOns")
        self.addons.setToolTip("The AddOns folder of WoW: Forever (the same setting as Advanced >"
                               " Files and addons)")
        self.addons.textEdited.connect(
            lambda text: page.fields["wow_addons_path"].setText(text))
        self.addons.editingFinished.connect(page._addons_dir_chosen)
        page.fields["wow_addons_path"].textChanged.connect(self._addons_changed)
        find = QPushButton("Find")
        find.setToolTip("Look for WoW: Forever in the usual folders")
        find.clicked.connect(page._find_addons_dir)
        browse = QPushButton("Browse...")
        browse.clicked.connect(page._browse_addons_dir)
        row = QHBoxLayout()
        row.addWidget(self.addons, 1)
        row.addWidget(find)
        row.addWidget(browse)
        form.addRow("WoW AddOns folder", row)
        self.addon_status = label(muted=True, wrap=True)
        install = QPushButton("Install / update both addons")
        install.setToolTip("Auction Forever Scanner and Price Broker Forever, the newest builds"
                           " from GitHub (the GitHub token is in Advanced > Files and addons)")
        install.clicked.connect(lambda: (page.install_addon(), page.install_broker()))
        row = QHBoxLayout()
        row.addWidget(self.addon_status, 1)
        row.addWidget(install)
        form.addRow("Addons", row)
        return box

    def _sell_box(self) -> QGroupBox:
        box = QGroupBox("Selling")
        form = QFormLayout(box)
        self.sell_within = QComboBox()
        for h in SELL_WITHIN:
            self.sell_within.addItem(f"{h} hours", h)
        self.sell_within.setToolTip(tuning.BY_KEY["timing_horizon"].help)
        self.sell_within.currentIndexChanged.connect(
            lambda: self._write("timing_horizon", self.sell_within.currentData()))
        form.addRow("Sell within", self.sell_within)
        p = tuning.BY_KEY["sell_target"]
        self.target = QSpinBox(minimum=int(p.lo * 100), maximum=int(p.hi * 100), suffix=" %")
        self.target.setToolTip(p.help)
        self.target.valueChanged.connect(
            lambda v: self._write("sell_target", round(v / 100, 4)))
        form.addRow("Chance to sell aimed at", self.target)
        self.craft_floor = QCheckBox("Never sell what I craft below its cost")
        self.craft_floor.setToolTip(tuning.BY_KEY["craft_floor"].help)
        self.craft_floor.toggled.connect(lambda on: self._write("craft_floor", on))
        form.addRow("", self.craft_floor)
        return box

    def _buy_box(self) -> QGroupBox:
        box = QGroupBox("Buying (flipping)")
        form = QFormLayout(box)
        self.budget = MoneyEdit()
        self.budget.setToolTip("Gold to spend on flips: the budget picker of the Opportunities"
                               " page picks the best flips for it (0 = no budget picked)")
        self.budget.changed.connect(self._budget_changed)
        form.addRow("Budget", self.budget)
        self.risk = QComboBox()
        for key in (riskpreset.CAREFUL, riskpreset.NORMAL, riskpreset.BOLD):
            self.risk.addItem(riskpreset.NAMES[key], key)
        self.risk.setToolTip("Moves several Flipping settings together (see Formulas &"
                             " methodology, Settings: Simple view and Risk)")
        self.risk.activated.connect(self._risk_picked)
        self.risk_text = label(muted=True, wrap=True)
        form.addRow("Risk", self.risk)
        form.addRow("", self.risk_text)
        return box

    def _window_box(self) -> QGroupBox:
        page = self.page
        box = QGroupBox("Window")
        form = QFormLayout(box)
        self.theme = QComboBox()
        self.names = QComboBox()
        for mine, theirs in ((self.theme, page.theme), (self.names, page.names)):
            for i in range(theirs.count()):
                mine.addItem(theirs.itemText(i), theirs.itemData(i))
            mine.setCurrentIndex(theirs.currentIndex())
            mine.currentIndexChanged.connect(lambda i, t=theirs: t.setCurrentIndex(i))
            theirs.currentIndexChanged.connect(lambda i, m=mine: self._quiet(m.setCurrentIndex, i))
        form.addRow("Theme", self.theme)
        form.addRow("Item names", self.names)
        self.shell_switch = None
        window = getattr(page.shared, "window", None)
        if window is not None and getattr(window, "SHELL", None) == "classic" \
                and hasattr(window, "switch_layout"):
            # UX N-10: Settings opens in this view, so the way to the new layout
            # is here too, not only in Advanced › Window (RC1 UX review 1, P3-1).
            # The same switch: it asks, runs the quit check and restarts.
            from PySide6.QtCore import Qt

            from . import host
            button = QPushButton(host.SWITCH_TEXT[host.NEW], objectName="ShellSwitch")
            button.setToolTip(host.switch_tip(host.NEW))
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(lambda: window.switch_layout(host.NEW))
            self.shell_switch = button
            form.addRow("Interface", button)
        return box

    # -- the Advanced editors are the source of truth --------------------------
    def _editor(self, key: str):
        for tab in self.page.analysis_tabs:
            if key in tab.editors:
                return tab, tuning.BY_KEY[key], tab.editors[key]
        raise KeyError(key)

    def value(self, key: str):
        _tab, p, w = self._editor(key)
        return p.clean(_get(p, w))

    def _write(self, key: str, value) -> None:
        if self._busy:
            return
        tab, p, w = self._editor(key)
        self._busy = True
        try:
            rows = getattr(tab, "rows", None)
            if rows is not None and key in rows:
                rows[key].set_value(value)
            else:
                _set(p, w, value)
                tab._mark()
        finally:
            self._busy = False
        self.fill()

    def _risk_picked(self) -> None:
        preset = self.risk.currentData()
        if preset not in (riskpreset.CAREFUL, riskpreset.NORMAL, riskpreset.BOLD):
            return
        for key, value in riskpreset.values(preset).items():
            self._write(key, value)

    def _budget_changed(self, copper: int) -> None:
        if not self._busy:
            changed = int(copper) != int(self.page.prefs["flip_budget"] or 0)
            self.page.prefs["flip_budget"] = int(copper)
            self.page.shared.mark_dirty("opportunities")
            if changed:
                self.page.shared.settings_changed()   # Data.lua's budget (report 45 C1)

    def _addons_changed(self, text: str) -> None:
        if self.addons.text() != text:
            self.addons.setText(text)

    def _quiet(self, fn, *args) -> None:
        self._busy = True
        try:
            for w in (self.theme, self.names, self.sell_within, self.target, self.craft_floor,
                      self.budget, self.risk):
                w.blockSignals(True)
            fn(*args)
        finally:
            for w in (self.theme, self.names, self.sell_within, self.target, self.craft_floor,
                      self.budget, self.risk):
                w.blockSignals(False)
            self._busy = False

    # -- showing -------------------------------------------------------------
    def fill(self) -> None:
        """Show the values of the Advanced editors and of the window."""
        if self._busy:
            return
        page = self.page
        values = {key: self.value(key) for key in SIMPLE_PARAMS}
        preset = riskpreset.detect({**tuning.defaults(), **values})

        def put():
            hours = int(values["timing_horizon"])
            i = self.sell_within.findData(hours)
            if i < 0:
                self.sell_within.addItem(f"{hours} hours", hours)
                i = self.sell_within.count() - 1
            self.sell_within.setCurrentIndex(i)
            self.target.setValue(int(round(values["sell_target"] * 100)))
            self.craft_floor.setChecked(bool(values["craft_floor"]))
            self.budget.set_value(int(page.prefs["flip_budget"] or 0))
            i = self.risk.findData(riskpreset.CUSTOM)
            if preset == riskpreset.CUSTOM and i < 0:
                self.risk.addItem(riskpreset.NAMES[riskpreset.CUSTOM], riskpreset.CUSTOM)
            elif preset != riskpreset.CUSTOM and i >= 0:
                self.risk.removeItem(i)
            self.risk.setCurrentIndex(self.risk.findData(preset))
            self.theme.setCurrentIndex(page.theme.currentIndex())
            self.names.setCurrentIndex(page.names.currentIndex())
            self.addons.setText(page.fields["wow_addons_path"].text())

        self._quiet(put)
        self.risk_text.setText(riskpreset.DESCRIPTIONS[preset])
        self.show_addons()

    def show_addons(self) -> None:
        path = self.page.fields["wow_addons_path"].text().strip()
        problem = addon_install.check_addons_dir(path) if path else \
            "Not chosen yet: press Find, or Browse... to _forever_\\Interface\\AddOns."
        if problem:
            self.addon_status.setText(problem)
            return
        parts = []
        for addon in (addon_install.ADDON, broker_export.ADDON):
            version = addon_install.toc_version(Path(path) / addon, addon)
            name = addon_install.ADDONS.get(addon, addon)
            parts.append(f"{name}: not installed" if version is None else
                         f"{name} {version or '(no number)'}")
        self.addon_status.setText(". ".join(parts) + ".")

    def show_houses(self, found: dict, chosen: dict) -> None:
        lines = []
        for faction, name in NESTED_HELP["factions"].items():
            name = name.replace(" auction houses", "")
            mine = int(chosen.get(faction) or 0)
            if mine:
                lines.append(f"{name}: house {mine} (chosen by hand)")
            elif found.get(faction):
                lines.append(f"{name}: house {found[faction]} (found from your in-game scans)")
        self.house.setText("; ".join(lines) if lines else
                           "Not found yet: scan the auction house once in the game with the"
                           " addon (First-time setup, step 4).")

    def show_characters(self) -> None:
        page = self.page
        get = page.shared.actions.get("config")
        cfg = get() if get else None
        region = getattr(cfg, "region", "eu")
        db_path = page.data.db_path
        self.characters.setText("Looking...")

        def work():
            from .. import dbfiles, goldledger
            try:
                conn = dbfiles.connect_ro(db_path, timeout=10)
            except (OSError, sqlite3.Error):
                return []
            try:
                return goldledger.characters(conn, region)
            except sqlite3.Error:
                return []
            finally:
                conn.close()

        def done(rows) -> None:
            if not rows:
                self.characters.setText("None yet: Price Broker Forever records each character"
                                        " when you log in with it.")
                return
            names = [r.get("name") or r.get("character") for r in rows]
            more = f" and {len(names) - 8} more" if len(names) > 8 else ""
            self.characters.setText(f"{len(names)}: " + ", ".join(names[:8]) + more)

        page.shared.background(work, done, "Characters found")
