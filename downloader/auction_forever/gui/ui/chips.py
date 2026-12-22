"""StatusChip: a status label with its mark (doc 10 §7). Never colour alone."""

from __future__ import annotations

from PySide6.QtWidgets import QLabel, QWidget

from .style import TONES, Themed, qss, tone


class StatusChip(Themed, QLabel):
    """``StatusChip("warning", "Data 3 h old")`` -> "!  Data 3 h old" in the warning colour."""

    def __init__(self, kind: str = "info", text: str = "", tooltip: str = "",
                 parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("StatusChip")
        self.kind = "info"
        self.label = ""
        self.set_status(kind, text, tooltip)

    def set_status(self, kind: str, text: str, tooltip: str = "") -> None:
        if kind not in TONES:
            raise ValueError(f"unknown status {kind!r}; one of {sorted(TONES)}")
        self.kind, self.label = kind, text
        self.setProperty("tone", kind)
        self.setText(f"{tone(kind)[3]}  {text}")
        self.setToolTip(tooltip)
        self.setAccessibleName(text)
        self.restyle()

    def style_sheet(self) -> str:
        fg, bg, border, _g = tone(self.kind)
        return qss("#StatusChip {{ color: {fg}; background: {bg}; border: 1px solid {bd};"
                   " border-radius: {r_pill}px; padding: 1px 8px; font-size: {fs_small}pt; }}",
                   fg=fg, bg=bg, bd=border)
