"""MoneyField: typing an amount of gold (plan 25 §3.3, prototype ``UI.parseGold``).

Rules (prototype v2.3.1, ported case by case in tests/test_ui_components.py):
* accepts "2.5" and "2,5" (one decimal mark, either kind);
* rejects empty, negative, thousands separators ("1,000.5"), the ambiguous
  "1,000" / "1.000" (thousands or decimals?), anything but digits, more than
  4 decimals (1c = 0.0001g) and more than 9,999,999g;
* NEVER rounds: an amount more precise than 1 copper is refused, not rounded;
* shows the real before -> after.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QLabel, QLineEdit, QVBoxLayout, QWidget

from ...fmt import format_money
from .style import Themed, qss

MAX_GOLD = 9_999_999
COPPER_PER_GOLD = 10_000

ERR_EMPTY = "Enter an amount in gold (0 = no automatic purchase)."
ERR_NEGATIVE = "The limit cannot be negative."
ERR_SEPARATORS = "No thousands separators: type 1000, not 1,000 or 1.000."
ERR_AMBIGUOUS = ("Ambiguous: thousands or decimals? Type 1000 for a thousand, or 1.5"
                 " (no thousands separator).")
ERR_DIGITS = "Use digits only, for example 20 or 2.5."
ERR_PRECISION = ("More precise than 1 copper: not rounded. Use at most 4 decimals"
                 " (1c = 0.0001g).")
ERR_TOO_LARGE = "Too large: at most 9,999,999g."

_AMBIGUOUS = re.compile(r"[1-9][0-9]{0,2}[,.][0-9]{3}", re.ASCII)
_NUMBER = re.compile(r"[0-9]+(\.[0-9]+)?", re.ASCII)


@dataclass(frozen=True)
class GoldParse:
    ok: bool
    copper: int | None = None
    error: str = ""


def parse_gold(raw) -> GoldParse:
    """What the player typed -> copper, or the reason it is refused."""
    # like the prototype's trim(): also a BOM or no-break space from a paste
    r0 = "" if raw is None else str(raw).strip(" \t\n\r\v\f\ufeff\u00a0")
    t = r0.replace(",", ".", 1)
    if t == "":
        return GoldParse(False, error=ERR_EMPTY)
    if t.startswith("-"):
        return GoldParse(False, error=ERR_NEGATIVE)
    if len(re.findall(r"[,.]", r0)) > 1:
        return GoldParse(False, error=ERR_SEPARATORS)
    if _AMBIGUOUS.fullmatch(r0):
        return GoldParse(False, error=ERR_AMBIGUOUS)
    if not _NUMBER.fullmatch(t):
        return GoldParse(False, error=ERR_DIGITS)
    whole, _dot, frac = t.partition(".")
    if len(frac) > 4 and re.search(r"[1-9]", frac[4:]):
        return GoldParse(False, error=ERR_PRECISION)
    if len(whole.lstrip("0")) > 7:
        return GoldParse(False, error=ERR_TOO_LARGE)
    copper = int(whole) * COPPER_PER_GOLD + int((frac + "0000")[:4])
    if copper > MAX_GOLD * COPPER_PER_GOLD:
        # stricter than the prototype for 9999999.0001..9999999.9999 (plan: at most 9,999,999g)
        return GoldParse(False, error=ERR_TOO_LARGE)
    return GoldParse(True, copper=copper)


def gold_text(copper: int) -> str:
    """Copper -> the text the field shows for it ("2.5" for 2g 50s). Amounts are
    never negative: a negative one is a bug of the caller (ValueError)."""
    if int(copper) < 0:
        raise ValueError(f"a gold amount cannot be negative: {copper!r}")
    whole, rest = divmod(int(copper), COPPER_PER_GOLD)
    return str(whole) if not rest else f"{whole}.{rest:04d}".rstrip("0")


class MoneyField(Themed, QWidget):
    """A gold amount with its validation message and the real before -> after.

    ``value()`` is the copper typed, or None while the text is refused.
    ``changed(object)`` carries the same (int or None) on every edit.
    """

    changed = Signal(object)

    def __init__(self, before: int | None = None, parent: QWidget | None = None,
                 unit_text: str = "", name: str = ""):
        super().__init__(parent)
        # ``name`` gives the field and its input names of their own ("MoneyField_cap",
        # "MoneyInput_cap"). DraftGuard keys fields by their path: two unnamed
        # MoneyFields in a fixed form never mix, and in rows that come and go a stable
        # name (an item id) lets the draft follow its row (see gui/ui/draft.py)
        self.setObjectName(f"MoneyField_{name}" if name else "MoneyField")
        self._before = before
        self.unit_text = unit_text
        self.edit = QLineEdit(objectName=f"MoneyInput_{name}" if name else "MoneyInput")
        self.edit.setPlaceholderText("Gold, e.g. 2.5")
        self.error = QLabel("", objectName="MoneyError")
        self.error.setWordWrap(True)
        self.preview = QLabel("", objectName="MoneyPreview")
        self.preview.setWordWrap(True)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        for w in (self.edit, self.error, self.preview):
            lay.addWidget(w)
        self.error.setAccessibleName("Amount error")
        self.edit.textChanged.connect(self._update)
        if before is not None:
            self.edit.setText(gold_text(before))
        self._update()
        self.restyle()

    def style_sheet(self) -> str:
        return qss("#MoneyError {{ color: {negative}; font-size: {fs_small}pt; }}"
                   " #MoneyPreview {{ color: {text_muted}; font-size: {fs_small}pt; }}")

    def set_before(self, copper: int | None) -> None:
        self._before = copper
        self._update()

    def result(self) -> GoldParse:
        return parse_gold(self.edit.text())

    def value(self) -> int | None:
        p = self.result()
        return p.copper if p.ok else None

    def is_valid(self) -> bool:
        return self.result().ok

    def set_value(self, copper: int) -> None:
        self.edit.setText(gold_text(copper))

    def _update(self) -> None:
        p = self.result()
        self.error.setText("" if p.ok else p.error)
        self.error.setVisible(not p.ok)
        after = format_money(p.copper) if p.ok else "\u2014"
        unit = f" {self.unit_text}" if self.unit_text else ""
        if self._before is None:
            self.preview.setText(f"New: {after}{unit}")
        else:
            same = p.ok and p.copper == self._before
            self.preview.setText(f"Before {format_money(self._before) or '0c'}{unit}"
                                 f" \u2192 after {after}{unit}"
                                 + (" (no change)" if same else ""))
        self.changed.emit(p.copper if p.ok else None)
