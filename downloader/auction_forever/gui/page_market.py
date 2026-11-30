"""Market: every item listed now in the context, with its selling statistics."""

from __future__ import annotations

from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QLineEdit, QPushButton

from .. import fmt
from ..dashboard_data import ITEM_COLUMNS
from ..suffixes import full_name
from .page import Page
from .widgets import Col, DataTable, kpi_cols, label

ITEM_KEYS = list(ITEM_COLUMNS) + ["wowhead_name"]
LIMIT = 5000


def item_rows(rows: list[tuple]) -> list[dict]:
    out = []
    for r in rows:
        d = dict(zip(ITEM_KEYS, r))
        d["base_name"] = fmt.item_name(d["item_name"])
        d["full_name"] = full_name(d["base_name"], d["suffix"])
        d["wowhead_name"] = d.get("wowhead_name") or ""
        out.append(d)
    return out


def item_cols() -> list[Col]:
    return [
        Col("item_id", "Item ID", "id", width=70),
        Col("full_name", "Item + modifier", width=230),
        Col("base_name", "Item", width=170, hidden=True),
        Col("suffix", "Modifier", width=110),
        Col("wowhead_name", "Wowhead name", width=170, hidden=True),
        Col("auctions", "Auctions", "num", "Auctions listed now"),
        Col("quantity", "Units", "num", "Units listed now"),
        Col("min_price", "Lowest price", "money", "Lowest unit price listed now", 120),
        Col("total_value", "Total value", "money", "Unit price x units of every auction", 150),
    ] + kpi_cols()


class MarketPage(Page):
    key = "market"
    title = "Market"
    subtitle = ("Every item listed now in the chosen faction or house, with its selling"
                " statistics. Double-click an item to open its sheet. Right-click a column"
                " title to choose the columns or export.")

    def __init__(self, shared, parent=None):
        super().__init__(shared, parent)
        bar = QHBoxLayout()
        self.filter = QLineEdit(placeholderText="Filter by name (words in any order)")
        self.filter.returnPressed.connect(self.refresh)
        self.filter.setClearButtonEnabled(True)
        self.filter.textChanged.connect(lambda t: t or self.refresh())
        bar.addWidget(self.filter, 2)
        self.by_suffix = QCheckBox("One row per modifier")
        self.by_suffix.setToolTip("Items with modifiers (\"of the Bear\"...) get one row each")
        self.by_suffix.setChecked(True)
        self.by_suffix.toggled.connect(self.refresh)
        bar.addWidget(self.by_suffix)
        go = QPushButton("Filter")
        go.clicked.connect(self.refresh)
        bar.addWidget(go)
        bar.addStretch(1)
        self.count = label(muted=True)
        bar.addWidget(self.count)
        self.layout_.addLayout(bar)
        self.table = DataTable("market", item_cols(), self.prefs, sort=("total_value", True),
                               row_menu=self._menu)
        self.table.activated.connect(lambda r: shared.open_item(r["item_id"], r["suffix"]))
        self.add(self.table, 1)

    def _menu(self, row):
        return [("Open item sheet", lambda r: self.shared.open_item(r["item_id"], r["suffix"])),
                ("Posting assistant", lambda r: self.shared.open_item(
                    r["item_id"], r["suffix"], "assistant")),
                ("Follow (watchlist)", lambda r: (self.shared.store.add(r["item_id"],
                                                                         r["suffix"]),
                                                   self.shared.data_changed.emit()))]

    def _scan(self, ctx):
        """The latest scan of the chosen house, or None for a faction."""
        if not ctx.house_id:
            return None
        return next((s for s in self.data.snapshots(hours=1) if s.house_id == ctx.house_id),
                    None)

    def refresh(self) -> None:
        ctx = self.shared.ctx
        self.load_async((ctx, self.filter.text(), self.by_suffix.isChecked()), self._load,
                        self._show, "items")

    def _load(self, params):
        """In a thread: the rows to show."""
        ctx, name, by_suffix = params
        scan = self._scan(ctx)
        if ctx.house_id and scan is None:
            return None
        rows, total = self.data.items(scan, name=name, limit=LIMIT, by_suffix=by_suffix,
                                      faction=None if ctx.faction == "all" else ctx.faction)
        return item_rows(rows), total

    def _show(self, result) -> None:
        if result is None:
            self.table.set_rows([])
            self.count.setText("No download of this house in the latest hour.")
            return
        rows, total = result
        self.table.set_rows(rows, keep="item_id")
        shown = f"{len(rows):,} of {total:,}" if total > len(rows) else f"{total:,}"
        self.count.setText(f"{shown} items  ·  {self.shared.context_text()}")

    def main_table(self):
        return self.table
