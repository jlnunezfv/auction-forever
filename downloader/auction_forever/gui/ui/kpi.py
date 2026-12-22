"""KpiStrip: 1-3 KPIs, each with the nature of its number (plan 25 §3.3)."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from .style import Themed, qss

NATURES = ("REALISED", "CASH FLOW", "AT COST", "ESTIMATE")
MAX_KPIS = 3


@dataclass(frozen=True)
class Kpi:
    label: str
    value: str
    nature: str
    tooltip: str = ""


class KpiStrip(Themed, QFrame):
    def __init__(self, kpis: list[Kpi] | tuple = (), parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("KpiStrip")
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(12, 6, 12, 6)
        self.row.setSpacing(22)
        self.kpis: tuple[Kpi, ...] = ()
        self.cells: list[QWidget] = []
        self.set_kpis(kpis)
        self.restyle()

    def set_kpis(self, kpis) -> None:
        kpis = tuple(kpis)
        if not 1 <= len(kpis) <= MAX_KPIS:
            raise ValueError(f"a KPI strip shows 1 to {MAX_KPIS} KPIs, not {len(kpis)}")
        for k in kpis:
            if k.nature not in NATURES:
                raise ValueError(f"KPI {k.label!r}: nature must be one of {NATURES}")
        for cell in self.cells:
            self.row.removeWidget(cell)
            cell.deleteLater()
        self.cells = []
        while self.row.count():
            self.row.takeAt(0)
        for k in kpis:
            cell = QWidget(objectName="KpiCell")
            col = QVBoxLayout(cell)
            col.setContentsMargins(0, 0, 0, 0)
            col.setSpacing(0)
            col.addWidget(QLabel(k.label, objectName="KpiLabel"))
            col.addWidget(QLabel(k.value, objectName="KpiValue"))
            col.addWidget(QLabel(k.nature, objectName="KpiNature"))
            cell.setToolTip(k.tooltip)
            cell.setAccessibleName(f"{k.label}: {k.value} ({k.nature.lower()})")
            self.row.addWidget(cell)
            self.cells.append(cell)
        self.row.addStretch(1)
        self.kpis = kpis

    def style_sheet(self) -> str:
        return qss("#KpiStrip {{ background: {bg_surface}; border: 1px solid {border};"
                   " border-radius: {r_md}px; }}"
                   " #KpiLabel {{ color: {text_muted}; font-size: {fs_small}pt; }}"
                   " #KpiValue {{ color: {text}; font-size: {ts_xl}pt; font-weight: 600; }}"
                   " #KpiNature {{ color: {text_muted}; font-size: {ts_xs}pt;"
                   " letter-spacing: 1px; }}")
