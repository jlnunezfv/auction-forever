"""Sell queue: what Price Broker Forever posts next in the game, in order
(sellqueue.py). Filled with "Add to sell queue" on Today, My auctions, In
your bags and the item sheet."""

from __future__ import annotations

from PySide6.QtWidgets import QHBoxLayout, QMessageBox, QPushButton

from .. import markets
from .page import Page
from .widgets import Col, DataTable, label


class SellQueuePage(Page):
    key = "sellqueue"
    title = "Sell queue"
    subtitle = ("What Price Broker Forever posts next in the game, in order. In the game the"
                " Price Broker tab shows the queue first and moves to the next item after each"
                " Post; an item leaves the queue once it is posted. Add items with \"Add to"
                " sell queue\" (right-click a row on Today, My auctions or In your bags, or"
                " the button on Today and on the item sheet). Each entry belongs to the auction"
                " house of the row it came from; an item already in the queue is kept as it"
                " is. Price Broker posts at its live price; empty units = all you hold.")

    def __init__(self, shared, parent=None):
        super().__init__(shared, parent)
        self.table = DataTable("sell_queue", [
            Col("position", "#", "num"),
            Col("name", "Item", width=240),
            Col("units", "Units", "num", "Units to post (empty = all you hold)"),
            Col("price", "Stored price", "money", "A price saved by an earlier version of the"
                " app. Kept, but not used for now: Price Broker posts at its live price", 120),
            Col("posted", "Posted", "num", "Units Price Broker posted in this auction house"
                " since it was added (or queued again)"),
            Col("added_at", "Added", "time"),
            Col("item_id", "Item ID", "id", hidden=True),
        ], self.prefs, row_menu=lambda _r: [
            ("Remove from the queue", self._remove),
            ("Open the item sheet", lambda r: shared.open_item(r["item_id"], r.get("suffix")))])
        self.table.set_multi(True)
        self.table.activated.connect(lambda r: shared.open_item(r["item_id"], r.get("suffix"),
                                                                "assistant"))
        self.table.set_empty("The sell queue is empty. Right-click a row on Today, My auctions"
                             " or In your bags and choose Add to sell queue.")
        bar = QHBoxLayout()
        remove = QPushButton("Remove selected")
        remove.clicked.connect(self._remove_selected)
        clear = QPushButton("Clear the queue")
        clear.clicked.connect(self._clear)
        send = QPushButton("Send to Price Broker now", objectName="Primary")
        send.setToolTip("Write the prices and the queue for the addon now (in the game type"
                        " /reload to load them). Every change of the queue is also sent by"
                        " itself a moment after it is saved.")
        send.clicked.connect(self._send)
        self.note = label(muted=True)
        # PO decision 9 (report 45): stored prices are kept, not sent
        self.prices_note = label("Stored prices are kept but not used for now: the live price"
                                 " is used.", muted=True)
        self.prices_note.hide()
        self.add(self.prices_note)
        for w in (remove, clear):
            bar.addWidget(w)
        bar.addStretch(1)
        bar.addWidget(self.note)
        bar.addWidget(send)
        self.layout_.addLayout(bar)
        self.add(self.table, 1)

    def refresh(self) -> None:
        rows = self.data.sell_queue(self.shared.ctx.market)
        for r in rows:
            name = r.get("name") or f"Item {r['item_id']}"
            r["name"] = f"{name} {r['suffix']}" if r.get("suffix") else name
        self.table.set_rows(rows, context=self.table_context(channel=None))
        self.note.setText(f"{len(rows)} in the queue" if rows else "")
        self.prices_note.setVisible(any(r.get("price") for r in rows))

    def _remove_selected(self) -> None:
        rows = self.table.selected()
        with self.shared.sync.batch():   # one export for them all (report 45 C1)
            for r in rows:
                self._remove(r, refresh=False)
        self.refresh()

    def _remove(self, row: dict, refresh: bool = True) -> None:
        self.shared.store.remove_from_sell_queue(self.data.region, row["market"],
                                                 int(row["item_id"]), row.get("suffix") or "")
        if refresh:
            self.refresh()

    def _clear(self) -> None:
        """Empties the queue of the market shown, after a confirmation that
        names how many entries go (report 45 F7)."""
        from .. import sellqueue
        market = self.shared.ctx.market
        rows = self.shared.data.sell_queue(market)
        count = len(rows)
        if not count:
            self.refresh()
            return
        done = sum(1 for r in rows if sellqueue.is_done(r))
        posted = (f" ({done} of them already posted, no longer sent to the addon)"
                  if done else "")
        answer = QMessageBox.question(
            self, "Clear the sell queue",
            f"Remove all {count} item(s) from the sell queue of {markets.name(market)}"
            f"{posted}?",
            QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel)
        if answer != QMessageBox.Yes:
            return
        self.shared.store.clear_sell_queue(self.data.region, market)
        self.refresh()

    def _send(self) -> None:
        settings = self.shared.window.pages.get("settings") if self.shared.window else None
        if settings is not None:
            settings.send_broker_prices(lambda ok, text, *_kind: self.note.setText(
                "Sent: Data.lua written; type /reload in the game to load it." if ok
                else f"Not sent: {text}"))

    def main_table(self):
        return self.table
