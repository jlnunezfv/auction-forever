"""Today of the new window (UX N-20, design 30 §4 and §2.5, prototype v2.3.1).

The operations centre: what to do now, in which order, and whether it is safe
to post. Only the new window (ShellWindow) makes this page; the classic window
keeps its own Today (page_home.py), unchanged.

From top to bottom:

* a header strip: the sync stage (the same ``SyncChip`` and text as the top
  bar and Data › Status), the main risk you can act on and the next safe
  action;
* the KPI strip of D-04: "Cash flow, 7 d" (CASH FLOW) and the worth of your
  bags (ESTIMATE). No net realised profit and no capital at cost before the
  accounting fix (ECO-01); a folded "Breakdown" holds the other figures;
* numbered cards (D-F2-03): Priority actions, Risks you can act on, Sell
  opportunities, Buy opportunities (a summary only) and Sync status. The
  Investments card is hidden before ECO-01 (D-F2-05): Results says when it
  comes. Below 1440 logical px of window width Sell opportunities is first;
  while Data.lua could not be written Priority actions ("Recover: write
  Data.lua again") is first at every width (order approved 21-12).

No new economic logic: the rows are those of ``page_home.actions()`` (the
classic Today), only shared out between the cards (tested row by row). The
sell queue is changed with the classic functions (``Shared.queue_to_sell``,
``queue_plan`` / ``apply_queue``) and the rows' own market.

Posting is never recommended while the sync stage is Saved, Writing, /reload
pending or Error: those actions go to "Postponed" with the reason. With
"load not confirmed" (D-06) the verb is "Check in AF-Sell, then post".

Region (D-F2-06, PR #186 ECO-F5): the region is taken on the GUI thread when a
load starts, the loader reads that region (``core.region_view``) and the rows
are stamped with it (``_shown_region``). A click that would write the sell
queue checks the stamp against the active region at click time and again
after the confirmation; rows of another region are never queued (the page
reads again). The stamped region also goes to ``Shared.queue_to_sell`` /
``apply_queue`` (``region=``), which refuse it again at the write, and the
queue buttons go off as soon as the region changes (``Shared.region_changed``),
as in the classic Today.
"""

from __future__ import annotations

import html
import time
from dataclasses import dataclass

from PySide6.QtCore import QEvent, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QShortcut
from PySide6.QtWidgets import (QApplication, QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QPushButton, QStyle, QStyledItemDelegate, QStyleOptionButton,
                               QToolButton, QVBoxLayout, QWidget)

from .. import alerts, broker_export, fmt, markets, preview
from . import core, d04
from .core import region_view, stale_region
from .page import Page
from .page_home import ACTION_ORDER, actions, push_text, queue_summary
from .ui.detail import DetailPanel
from .ui.dialogs import ConfirmDialog
from .ui.fitcols import ColumnFit, ColumnRule
from .ui.kpi import Kpi, KpiStrip
from .ui.lists import Action, ActionList, Risk, RiskList
from .ui.notice import LockedNotice
from .ui.style import Themed, qss
from .ui.sync import ERROR, PENDING, UNKNOWN, SyncChip, SyncModel, SyncView
from .widgets import Col, DataTable


# -- what goes where (pure) ------------------------------------------------------------
SELL_DECISIONS = ("Sell",)
ACTION_DECISIONS = ("Repost lower", "Let it expire, then repost", "Priced low", "Alert")
BUY_DECISIONS = ("Buy",)
AUCTION_DECISIONS = ("Repost lower", "Let it expire, then repost", "Priced low")
# The order of the cards (approved 21-12; Investments hidden by D-F2-05).
CARDS = ("actions", "risks", "sell", "buy", "sync")
SELL_FIRST_BELOW = 1440     # logical px of window width (the sidebar folds there too)
CARD_TITLES = {"actions": "Priority actions", "risks": "Risks you can act on",
               "sell": "Sell opportunities", "buy": "Buy opportunities",
               "sync": "Sync status"}
# Rows of Sell opportunities shown before the table scrolls inside, by window
# height (logical px): a low window keeps the cards below it within reach
# (the first priority action, PO 24-12).
SELL_ROWS = ((500, 3), (700, 5))
SELL_ROWS_MAX = 8
# below this window height the KPI figures go under Sell opportunities, so that
# the first Queue stays in view in a low window (1280x720 at 125 / 150 %,
# 1366x768 at 150 %) also while the "What moved" card is open
KPI_BELOW_SELL = 500
STRIP_ONE_LINE = 1000       # px of page width from which the header strip is one line
DETAIL_BESIDE = 1100        # px of card width from which the detail goes beside the table
MANUAL_RECONFIRM_S = 14 * 86400
MANUAL_CHECK_S = 72 * 3600
QUEUE = "Queue"
IN_QUEUE = "In queue"
NO_QUEUE = "Open"           # a row that cannot be queued (no known market)
BLOCKED_NOTE = ("Queue only saves in the app: nothing reaches the game until Data.lua is"
                " written and loaded.")
PREVIEW_NOTE = ("Preview: Queue changes the sell queue of the copy only; nothing is sent to"
                " the game.")
INVESTMENTS_LATER = ("Investments (open positions with their break-even and exit value)"
                     " come to Today and Results after the accounting fix (ECO-01).")


def card_order(window_width: int, sync_error: bool) -> tuple[str, ...]:
    """The cards from top to bottom. Below SELL_FIRST_BELOW, Sell
    opportunities first; while Data.lua could not be written, Priority
    actions (Recover) first at every width, Sell right after it."""
    if sync_error:
        return ("actions", "sell", "risks", "buy", "sync")
    if window_width < SELL_FIRST_BELOW:
        return ("sell", "actions", "risks", "buy", "sync")
    return CARDS


def split_rows(rows: list[dict]) -> dict[str, list[dict]]:
    """The rows of ``actions()`` shared out between the cards, in their order:
    sell (Sell opportunities), actions (Priority actions) and buy (the Buy
    summary). Every row goes to exactly one card."""
    out: dict[str, list[dict]] = {"sell": [], "actions": [], "buy": []}
    for r in rows:
        d = r.get("decision")
        if d in SELL_DECISIONS:
            out["sell"].append(r)
        elif d in BUY_DECISIONS:
            out["buy"].append(r)
        else:
            out["actions"].append(r)
    return out


@dataclass(frozen=True)
class Next:
    """The next safe action of the header: its text and the key of its button."""
    text: str
    detail: str = ""
    button: str = ""
    key: str = ""


def _units_name(entry: dict) -> str:
    units = entry.get("units")
    name = entry.get("name") or f"Item {entry.get('item_id')}"
    return f"{fmt.num(units)} {name}" if units else str(name)


def priority_actions(rows: list[dict], queue: list[dict], view: SyncView,
                     stale_for: float | None, preview_on: bool = False) -> list[Action]:
    """Priority actions: the sync first (Recover, /reload), fresh data, then
    the rows of ``actions()`` that are not Sell or Buy (your auctions, price
    alerts) and posting the sell queue. An action done in the game (post,
    repost) is postponed while the stage says the game does not have the new
    Data.lua (view.posts_postponed), with the reason."""
    out: list[Action] = []
    if view.stage == ERROR:
        out.append(Action("sync_recover", "Recover: write Data.lua again", view.text,
                          button="Retry now", priority=0))
    elif view.stage == PENDING:
        out.append(Action("sync_reload", "Type /reload in the game", view.text,
                          button="I typed /reload", priority=1))
    if stale_for is not None and not preview_on:
        # in preview downloads are off: no download is recommended (the risk
        # keeps the data's age and says so, as the classic Today's notice)
        out.append(Action("download", "Download fresh market data",
                          f"The newest data is {fmt.duration(stale_for)} old: prices and"
                          " chances may be out of date.", button="Download now", priority=2))
    blocked, why = view.posts_postponed, view.next_action
    for i, r in enumerate(rows):
        d = r.get("decision")
        if d in AUCTION_DECISIONS:
            out.append(Action(f"row:{i}", f"{d}: {r.get('name')}", str(r.get("why") or ""),
                              figure=fmt.format_money(r["gold"]) if r.get("gold") else "",
                              button="Open in My auctions",
                              priority=10 + ACTION_ORDER.get(d, 3) * 100 + i,
                              postponed=blocked, postponed_why=why))
        elif d == "Alert":
            out.append(Action(f"row:{i}", f"Alert: {r.get('name')}", str(r.get("why") or ""),
                              figure=fmt.format_money(r["price"]) if r.get("price") else "",
                              button="Open item", priority=10 + 200 + i))
    if queue:
        first = _units_name(queue[0])
        more = f" and {len(queue) - 1} more" if len(queue) > 1 else ""
        if preview_on:
            verb = f"Post in AF-Sell: {first}{more} (from the Sell queue)"
        elif view.stage == UNKNOWN:
            verb = f"Check in AF-Sell, then post: {first}{more}"
        else:
            verb = f"Post {first}{more} from the Sell queue"
        out.append(Action("post_queue", verb, f"{len(queue)} item(s) in the sell queue of"
                          " Price Broker Forever; the addon decides the price live.",
                          button="Open Sell queue", priority=500, postponed=blocked,
                          postponed_why=why))
    return out


def risks(view: SyncView, stale_for: float | None, queue: list[dict],
          now: float | None = None, preview_on: bool = False) -> list[Risk]:
    """Risks you can still act on (plan 25 §3.5 order, RiskList sorts them).
    In preview the stale data is said with preview.DOWNLOADS_OFF and no
    "Download now" button."""
    now = time.time() if now is None else now
    out: list[Risk] = []
    if view.stage == ERROR:
        out.append(Risk("sync_error", "Addon file out of date: the game may act on the previous"
                        " sell queue and shopping list.", action="Retry now", key="sync_error"))
    if stale_for is not None:
        old = f"Market data {fmt.duration(stale_for)} old: estimates are not current."
        if preview_on:
            out.append(Risk("stale_data", f"{old} {preview.DOWNLOADS_OFF}", key="stale_data"))
        else:
            out.append(Risk("stale_data", old, action="Download now", key="stale_data"))
    for e in queue:
        if e.get("price") is None:
            continue
        set_at = e.get("armed_at") or e.get("added_at")
        if not set_at:
            continue
        age = now - float(set_at)
        name = e.get("name") or f"Item {e.get('item_id')}"
        price = fmt.format_money(e["price"])
        if age > MANUAL_RECONFIRM_S:
            out.append(Risk("manual_price_14d", f"{name}: manual price {price} set"
                            f" {fmt.duration(age)} ago. Reconfirm it or switch it to live.",
                            action="Open in Sell queue", key=f"queue:{e.get('item_id')}"))
        elif age > MANUAL_CHECK_S:
            out.append(Risk("manual_price_72h", f"{name}: manual price {price} set"
                            f" {fmt.duration(age)} ago. Check it against the market.",
                            action="Open in Sell queue", key=f"queue:{e.get('item_id')}"))
    return RiskList.sort(out)


def next_safe_action(view: SyncView, stale_for: float | None,
                     acts: list[Action], preview_on: bool = False) -> Next:
    """The header's next safe action. Never a post while the game lacks the
    new Data.lua: the sync first, then fresh data (never in preview, where
    downloads are off), then the first action that is not postponed."""
    if view.stage == ERROR:
        return Next(view.next_action, "Your changes are saved in the app; the game still has"
                    " the previous file.", "Retry now", "sync_recover")
    if stale_for is not None and not preview_on:
        return Next("Update market data", f"Data is {fmt.duration(stale_for)} old.",
                    "Download now", "download")
    if view.posts_postponed:
        button, key = ("I typed /reload", "sync_reload") if view.stage == PENDING else ("", "")
        return Next(view.next_action, "Posting waits until the game has the new file.",
                    button, key)
    now = [a for a in acts if not a.postponed]
    if now:
        first = sorted(now, key=lambda a: a.priority)[0]
        return Next(first.verb, first.reason, first.button, first.key)
    return Next("Nothing urgent", "No queued sale, repost or sync problem right now.",
                "Open Flips", "open_flips")


# -- widgets ---------------------------------------------------------------------------
class Elided(QLabel):
    """One line that is cut with "…" when narrow; the whole text is the tooltip.
    With wrap=True the text is never cut: it wraps onto a second line instead
    (the strip's next action and risk, which must be read whole)."""

    def __init__(self, text: str = "", name: str = "", wrap: bool = False):
        super().__init__()
        self.setObjectName(name)
        self.full = ""
        self.wrap = wrap
        self.setWordWrap(wrap)
        self.setMinimumWidth(40)
        self.set_full(text)

    def set_full(self, text: str) -> None:
        self.full = text
        self.setToolTip(text)
        self.setAccessibleName(text)
        self._elide()

    def elided(self) -> bool:
        return self.text() != self.full

    def _elide(self) -> None:
        if self.wrap:
            if self.text() != self.full:
                self.setText(self.full)
            return
        width = max(10, self.width())
        self.setText(self.fontMetrics().elidedText(self.full, Qt.ElideRight, width))

    def sizeHint(self):  # noqa: N802 - Qt name
        hint = super().sizeHint()
        if self.wrap:
            return hint
        hint.setWidth(self.fontMetrics().horizontalAdvance(self.full) + 4)
        return hint

    def minimumSizeHint(self):  # noqa: N802 - Qt name
        hint = super().minimumSizeHint()
        if self.wrap:
            return hint
        hint.setWidth(40)
        return hint

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt name
        super().resizeEvent(event)
        self._elide()


class ButtonDelegate(QStyledItemDelegate):
    """The action column of Sell opportunities: a button drawn in the cell
    ("Queue"; "In queue" is drawn disabled). A click emits the model row.
    set_enabled(False) draws every button disabled and ignores clicks (the
    rows shown are of another region than the active one, ECO-F5)."""

    clicked = Signal(int)

    def __init__(self, enabled_text: str, parent=None):
        super().__init__(parent)
        self.enabled_text = enabled_text
        self.enabled = True

    def set_enabled(self, on: bool) -> None:
        self.enabled = bool(on)

    def button_rect(self, rect: QRect) -> QRect:
        return rect.adjusted(4, 2, -4, -2)

    def paint(self, painter, option, index) -> None:
        text = index.data(Qt.DisplayRole)
        if not text:
            super().paint(painter, option, index)
            return
        opt = QStyleOptionButton()
        opt.rect = self.button_rect(option.rect)
        opt.text = str(text)
        opt.state = QStyle.StateFlag.State_Raised
        if text == self.enabled_text and self.enabled:
            opt.state |= QStyle.StateFlag.State_Enabled
        widget = option.widget
        style = widget.style() if widget is not None else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_PushButton, opt, painter, widget)

    def editorEvent(self, event, model, option, index) -> bool:  # noqa: N802 - Qt name
        if (self.enabled and event.type() == QEvent.Type.MouseButtonRelease
                and event.button() == Qt.MouseButton.LeftButton
                and index.data(Qt.DisplayRole) == self.enabled_text
                and self.button_rect(option.rect).contains(event.position().toPoint())):
            self.clicked.emit(index.row())
            return True
        return False


class TodayCard(Themed, QFrame):
    """A numbered card: "2  Priority actions (3)" and its body."""

    def __init__(self, key: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.key = key
        self.setObjectName("TodayCard")
        self.setAccessibleName(CARD_TITLES[key])
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 6, 10, 8)
        lay.setSpacing(4)
        head = QHBoxLayout()
        head.setSpacing(8)
        self.title = QLabel("", objectName="TodayCardTitle")
        self.title.setTextFormat(Qt.RichText)
        head.addWidget(self.title)
        head.addStretch(1)
        self.head_right = QHBoxLayout()
        head.addLayout(self.head_right)
        lay.addLayout(head)
        self.body = QVBoxLayout()
        self.body.setSpacing(4)
        lay.addLayout(self.body)
        self.number = 0
        self.count: int | None = None
        self.restyle()

    def set_title(self, number: int, count: int | None = None) -> None:
        self.number, self.count = number, count
        n = f" <span style='font-weight:400'>({count})</span>" if count is not None else ""
        self.title.setText(f"{number}&nbsp;&nbsp;{CARD_TITLES[self.key]}{n}")

    def style_sheet(self) -> str:
        return qss("#TodayCard {{ background: {bg_surface}; border: 1px solid {border};"
                   " border-radius: {r_md}px; }}"
                   " #TodayCardTitle {{ color: {text}; font-weight: 600; }}")


class Strip(Themed, QFrame):
    """The header: sync stage, the main risk, the next safe action."""

    activated = Signal(str)

    def __init__(self, model: SyncModel, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("TodayStrip")
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(10, 4, 10, 4)
        self.grid.setHorizontalSpacing(10)
        self.grid.setVerticalSpacing(2)
        self.chip = SyncChip(model)
        self.chip.setAccessibleDescription("The same stage as the top bar and Data › Status")
        self.risk = Elided("", "TodayTopRisk", wrap=True)
        self.next = Elided("", "TodayNext", wrap=True)
        self.button = QPushButton("", objectName="TodayNextButton")
        self.button.clicked.connect(lambda: self.activated.emit(self.key))
        self.key = ""
        self.wide: bool | None = None
        self.arrange(True)
        self.restyle()

    def arrange(self, wide: bool) -> None:
        if wide == self.wide:
            return
        self.wide = wide
        for w in (self.chip, self.risk, self.next, self.button):
            self.grid.removeWidget(w)
        for c in range(4):
            self.grid.setColumnStretch(c, 0)
        if wide:
            self.grid.addWidget(self.chip, 0, 0)
            self.grid.addWidget(self.risk, 0, 1)
            self.grid.addWidget(self.next, 0, 2)
            self.grid.addWidget(self.button, 0, 3)
            self.grid.setColumnStretch(1, 1)
            self.grid.setColumnStretch(2, 1)
        else:   # two lines: the stage and the next action, then the risk
            self.grid.addWidget(self.chip, 0, 0)
            self.grid.addWidget(self.next, 0, 1)
            self.grid.addWidget(self.button, 0, 2)
            self.grid.addWidget(self.risk, 1, 0, 1, 3)
            self.grid.setColumnStretch(1, 1)

    def set_next(self, n: Next) -> None:
        self.next.set_full(f"Next safe action: {n.text}" + (f" \u2014 {n.detail}"
                                                            if n.detail else ""))
        self.key = n.key
        self.button.setText(n.button)
        self.button.setVisible(bool(n.button))

    def set_risk(self, risk: Risk | None, count: int) -> None:
        if risk is None:
            self.risk.set_full("\u2713 No open risks")
            self.risk.setProperty("tone", "ok")
        else:
            more = f" (1 of {count})" if count > 1 else ""
            self.risk.set_full(f"Top risk{more}: {risk.text}")
            self.risk.setProperty("tone", "error" if risk.kind == "sync_error" else "warning")
        self.restyle()

    def style_sheet(self) -> str:
        return qss("#TodayStrip {{ background: {bg_surface}; border: 1px solid {border};"
                   " border-radius: {r_md}px; }}"
                   " #TodayTopRisk {{ color: {warning}; font-weight: 600; }}"
                   " #TodayTopRisk[tone=\"ok\"] {{ color: {text_muted}; font-weight: 400; }}"
                   " #TodayTopRisk[tone=\"error\"] {{ color: {negative}; }}"
                   " #TodayNext {{ color: {text}; }}")


# -- the page --------------------------------------------------------------------------
SELL_COLS = [
    Col("decision", "Decision", "decision", "Sell: in your bags, bank or mail", 96),
    Col("name", "Item", width=150),
    Col("units", "Units", "num", "Units you hold (bags, bank and mail)", 64),
    Col("price", "Price", "money", "The price to post at (Price Broker decides it live in the"
        " game when the item is queued)", 104),
    Col("gold", "Expected gold", "money", "Worth of the units after the cut", 110),
    Col("why", "Why", width=140),
    Col("market_name", "Market", tip="The auction house to sell in (shown when the rows are of"
        " more than one)", width=110),
    Col("sell_prob_24h", "Sells in 24 h", "pct", "Chance that ONE unit sells within 24 h at"
        " that price (not all the units); Analyst view", 96, pro=True),
    Col("action", "", tip="Queue: add to the sell queue of Price Broker Forever, in the row's"
        " own auction house, without a price", width=84),
    Col("item_id", "Item ID", "id", hidden=True),
]
# Design 30 §2.5 (approved D-F2-04).
SELL_RULES = {
    "decision": ColumnRule(1, 96),
    "name": ColumnRule(1, 150, stretch=True),
    "units": ColumnRule(1, 64, sample="99,999"),
    "price": ColumnRule(1, 104, sample="9999g 99s 99c"),
    "gold": ColumnRule(1, 110, sample="99999g 99s 99c"),
    "action": ColumnRule(1, 84, sample=IN_QUEUE + "  ", detail=False),   # a button
    "why": ColumnRule(2, 140, stretch=True),
    "market_name": ColumnRule(3, 110),
    "sell_prob_24h": ColumnRule(5, 96, analyst=True),
}


class TodayPage(Page):
    key = "today"
    title = "Today"
    subtitle = ""

    def __init__(self, shared, parent=None):
        super().__init__(shared, parent)
        self.layout_.setContentsMargins(20, 8, 20, 8)
        self.layout_.setSpacing(6)
        window = getattr(shared, "window", None)
        self.tracker = getattr(window, "sync_tracker", None)
        model = self.tracker.model if self.tracker is not None else SyncModel()
        self.when = QLabel("", objectName="Muted")
        self.when.setToolTip("Your auction house shown now and the day")
        self.layout_.itemAt(0).layout().insertWidget(3, self.when)
        self.strip = Strip(model)
        self.strip.activated.connect(self._do)
        self.add(self.strip)
        # D-04: the cash flow and the worth of your bags; no realised profit yet
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(8)
        self.kpis = KpiStrip([Kpi(d04.CASH_FLOW_7D, "\u2013", "CASH FLOW", d04.CASH_FLOW_7D_TIP)])
        self.kpis.setCursor(Qt.PointingHandCursor)
        self.kpis.installEventFilter(self)
        kpi_row.addWidget(self.kpis, 1)
        side = QVBoxLayout()
        side.setSpacing(2)
        self.breakdown_button = QToolButton(text="Breakdown \u25b8", objectName="MoreButton")
        self.breakdown_button.setAutoRaise(True)
        self.breakdown_button.setToolTip("Other figures of today: what you have listed, the"
                                         " in-game scan, the prices sent to the addon")
        self.breakdown_button.clicked.connect(self._toggle_breakdown)
        side.addWidget(self.breakdown_button, 0, Qt.AlignRight)
        self.later = QLabel("Realised profit figures: after the accounting fix (ECO-01).",
                            objectName="Muted")
        self.later.setWordWrap(True)
        self.later.setToolTip(d04.WARNING)
        side.addWidget(self.later)
        kpi_row.addLayout(side, 1)
        self.breakdown = QLabel("", objectName="TodayBreakdown")
        self.breakdown.setWordWrap(True)
        self.breakdown.setTextFormat(Qt.RichText)
        self.breakdown.hide()
        # the figures and their breakdown move together: under the header, or
        # under Sell opportunities in a low window (KPI_BELOW_SELL)
        self.kpi_box = QWidget(objectName="TodayKpis")
        box = QVBoxLayout(self.kpi_box)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(6)
        box.addLayout(kpi_row)
        box.addWidget(self.breakdown)
        self.kpi_slot = QVBoxLayout()
        self.kpi_slot.setContentsMargins(0, 0, 0, 0)
        self.kpi_slot.addWidget(self.kpi_box)
        self.layout_.addLayout(self.kpi_slot)
        self.kpis_low: bool | None = None
        # the cards
        self.cards = {k: TodayCard(k) for k in CARDS}
        self.cards_box = QVBoxLayout()
        self.cards_box.setSpacing(6)
        self.layout_.addLayout(self.cards_box)
        self.order: tuple[str, ...] = ()
        self._build_actions()
        self._build_risks()
        self._build_sell()
        self._build_buy()
        self._build_sync()
        self.layout_.addStretch(1)
        self._listed: list[dict] = []
        self._held: list[dict] = []
        self._flips: list[dict] = []
        self._queue: list[dict] = []
        self._loaded: dict | None = None
        self._data_time: float | None = None
        self._shown_region: str | None = None
        self.rows: dict[str, list[dict]] = {"sell": [], "actions": [], "buy": []}
        self.acts: list[Action] = []
        self.risk_list: list[Risk] = []
        shared.my_auctions_changed.connect(self._fill_mine)
        shared.alerts_changed.connect(self._fill)
        # ECO-F5: the queue buttons go off at once when the region changes
        shared.region_changed.connect(self._region_check)
        self._push_timer = QTimer(self, interval=15_000)
        self._push_timer.timeout.connect(self._fill_breakdown)
        self._push_timer.start()
        self.place_cards()
        self.show_sync()

    # -- building -------------------------------------------------------------------
    def _build_actions(self) -> None:
        card = self.cards["actions"]
        self.action_list = ActionList(on_activate=self._do_action)
        card.body.addWidget(self.action_list)

    def _build_risks(self) -> None:
        card = self.cards["risks"]
        self.risk_view = RiskList()
        self.risk_view.activated.connect(self._do)
        card.body.addWidget(self.risk_view)

    def _build_sell(self) -> None:
        card = self.cards["sell"]
        self.sell_note = QLabel("", objectName="TodaySellNote")
        self.sell_note.setWordWrap(True)
        self.sell_note.hide()
        card.body.addWidget(self.sell_note)
        area = QHBoxLayout()
        area.setSpacing(8)
        self.table = DataTable("today_sell", [Col(**vars(c)) for c in SELL_COLS], self.prefs,
                               row_menu=self._row_menu)
        self.table.setObjectName("TodaySellTable")
        self.table.set_empty("Nothing to sell right now. Log in with Price Broker Forever so the"
                             " app sees your bags." if not preview.active() else
                             "Nothing to sell with the data of the copy.")
        self.fit = ColumnFit(self.table, SELL_RULES)
        action_col = next(i for i, c in enumerate(self.table.cols) if c.key == "action")
        self.queue_delegate = ButtonDelegate(QUEUE, self.table.view)
        self.queue_delegate.clicked.connect(self._queue_model_row)
        self.table.view.setItemDelegateForColumn(action_col, self.queue_delegate)
        self.table.activated.connect(self.open_detail)
        area.addWidget(self.table, 1)
        self.detail = DetailPanel()
        self.detail.closed.connect(self._detail_closed)
        # Esc is the window's (ShellWindow.escape asks the page first): two Esc
        # shortcuts at once would be ambiguous and neither would run
        for shortcut in self.detail.findChildren(QShortcut):
            shortcut.setEnabled(False)
        area.addWidget(self.detail)
        card.body.addLayout(area)
        foot = QHBoxLayout()
        self.review_button = QPushButton("Review sell list\u2026", objectName="Primary")
        self.review_button.setToolTip(
            "Every Sell row goes to the sell queue of Price Broker Forever, each in its own"
            " auction house, without a price (the addon decides it live). You see what is"
            " new, kept, left out or in conflict before anything changes.")
        self.review_button.clicked.connect(self.review_sell_list)
        foot.addWidget(self.review_button)
        self.cols_button = self.fit.toggle_button()
        foot.addWidget(self.cols_button)
        self.sell_more = QLabel("", objectName="Muted")
        foot.addWidget(self.sell_more, 1)
        card.body.addLayout(foot)
        self._detail_row: dict | None = None

    def _build_buy(self) -> None:
        card = self.cards["buy"]
        self.buy_text = QLabel("", objectName="TodayBuyText")
        self.buy_text.setWordWrap(True)
        self.buy_text.setTextFormat(Qt.RichText)
        card.body.addWidget(self.buy_text)
        self.locked = LockedNotice()
        card.body.addWidget(self.locked)
        row = QHBoxLayout()
        flips = QPushButton("Open Flips \u203a")
        flips.setToolTip("Accept or reject flips only in Flips")
        flips.clicked.connect(lambda: self._go("buy/flips"))
        shop = QPushButton("Shopping list \u203a")
        shop.clicked.connect(lambda: self._go("buy/shopping"))
        row.addWidget(flips)
        row.addWidget(shop)
        row.addStretch(1)
        card.body.addLayout(row)

    def _build_sync(self) -> None:
        card = self.cards["sync"]
        top = QHBoxLayout()
        self.sync_chip = SyncChip(self.strip.chip.model)
        top.addWidget(self.sync_chip, 0, Qt.AlignTop)
        self.sync_text = QLabel("", objectName="TodaySyncText")
        self.sync_text.setWordWrap(True)
        top.addWidget(self.sync_text, 1)
        card.body.addLayout(top)
        self.sync_rows = QLabel("", objectName="Muted")
        self.sync_rows.setWordWrap(True)
        card.body.addWidget(self.sync_rows)
        row = QHBoxLayout()
        self.reload_button = QPushButton("I typed /reload")
        self.reload_button.setToolTip("Stops waiting for /reload: the stage becomes \"load not"
                                      " confirmed\". It is not evidence that the game loaded"
                                      " this Data.lua.")
        self.reload_button.clicked.connect(lambda: self._do("sync_reload"))
        self.retry_button = QPushButton("Retry now")
        self.retry_button.clicked.connect(lambda: self._do("sync_recover"))
        status = QPushButton("Open Data \u203a Status")
        status.clicked.connect(lambda: self._go("data/status"))
        for b in (self.reload_button, self.retry_button, status):
            row.addWidget(b)
        row.addStretch(1)
        card.body.addLayout(row)

    # -- layout ---------------------------------------------------------------------
    def window_width(self) -> int:
        w = self.window()
        return w.width() if w is not None and w is not self else self.width()

    def place_cards(self) -> None:
        order = card_order(self.window_width(), self.strip.chip.view().stage == ERROR)
        counts = {"actions": len(self.action_list.order) + len(self.action_list.postponed),
                  "risks": len(self.risk_list), "sell": len(self.rows["sell"])}
        for i, key in enumerate(order, 1):
            self.cards[key].set_title(i, counts.get(key))
        low = self.window_height() < KPI_BELOW_SELL
        if order == self.order and low == self.kpis_low:
            return
        self.order, self.kpis_low = order, low
        for card in self.cards.values():
            self.cards_box.removeWidget(card)
        self.cards_box.removeWidget(self.kpi_box)
        self.kpi_slot.removeWidget(self.kpi_box)
        for key in order:
            self.cards_box.addWidget(self.cards[key])
            if low and key == "sell":
                self.cards_box.addWidget(self.kpi_box)
        if not low:
            self.kpi_slot.addWidget(self.kpi_box)
        # reading order = tab order
        prev: QWidget | None = None
        for key in order:
            for w in self.cards[key].findChildren(QWidget):
                if w.focusPolicy() & Qt.TabFocus:
                    if prev is not None:
                        QWidget.setTabOrder(prev, w)
                    prev = w

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt name
        super().resizeEvent(event)
        self.strip.arrange(self.width() >= STRIP_ONE_LINE)
        self.place_cards()
        if self.table.height() != self._table_height():
            self._fit_table_height()
            self._fit_more()

    def _fit_more(self) -> None:
        n_sell = len(self.rows["sell"])
        self.sell_more.setText(f"{n_sell} rows \u00b7 scroll the table for the rest"
                               if n_sell > self.rows_shown() else "")

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 - Qt name
        if obj is self.kpis and event.type() == QEvent.Type.MouseButtonRelease:
            self._go("results/profit")
            return True
        return super().eventFilter(obj, event)

    def _toggle_breakdown(self) -> None:
        shown = not self.breakdown.isVisible()
        self.breakdown.setVisible(shown)
        self.breakdown_button.setText("Breakdown \u25be" if shown else "Breakdown \u25b8")

    def window_height(self) -> int:
        w = self.window()
        return w.height() if w is not None and w is not self else self.height()

    def rows_shown(self) -> int:
        """How many Sell rows show before the table scrolls inside."""
        height = self.window_height()
        return next((n for below, n in SELL_ROWS if height < below), SELL_ROWS_MAX)

    def _table_height(self) -> int:
        view = self.table.view
        rows = min(len(self.table.rows()), self.rows_shown())
        row_h = view.verticalHeader().defaultSectionSize()
        head = view.horizontalHeader().sizeHint().height()
        frame = 2 * view.frameWidth()
        return head + frame + max(rows, 0) * row_h + (0 if rows else 64)

    def _fit_table_height(self) -> None:
        self.table.setFixedHeight(self._table_height())

    # -- actions --------------------------------------------------------------------
    def _go(self, route: str) -> None:
        self.shared.go(route)

    def _do_action(self, key: str) -> None:
        if key.startswith("row:"):
            i = int(key[4:])
            rows = self.rows["actions"]
            if i < len(rows):
                row = rows[i]
                if row.get("decision") in AUCTION_DECISIONS:
                    self._go("sell/auctions")
                else:
                    self.shared.open_item(row["item_id"], row.get("suffix"))
            return
        self._do(key)

    def _do(self, key: str) -> None:
        """A button of the strip, a priority action, a risk or the sync card."""
        if key == "sync_recover":
            if self.tracker is None or self.tracker.preview or self.tracker.simulation:
                return     # nothing is written in preview, nor for a simulated scenario
            sync = getattr(self.shared, "sync", None)
            if sync is not None:
                sync.request()
            self.tracker.poll()
        elif key == "sync_reload":
            if self.tracker is not None:
                self.tracker.user_typed_reload()
        elif key in ("download", "stale_data"):
            if preview.active():
                return     # downloads are off in preview (nothing offers it there)
            run = self.shared.actions.get("download")
            if run is not None:
                run()
        elif key == "sync_error":
            self._do("sync_recover")
        elif key in ("post_queue",) or key.startswith("queue:"):
            self._go("sell/queue")
        elif key == "open_flips":
            self._go("buy/flips")
        elif key.startswith("row:"):
            self._do_action(key)

    def _row_menu(self, row: dict | None) -> list:
        if row is None:
            return []
        out = []
        if row.get("action") == QUEUE:
            out.append(("Queue (Price Broker, live price)", lambda r: self.queue_row(r)))
        return out + [
            ("Details", lambda r: self.open_detail(r)),
            ("Open the item sheet", lambda r: self.shared.open_item(r["item_id"],
                                                                    r.get("suffix"))),
            ("Sell (posting assistant)", lambda r: self.shared.open_item(
                r["item_id"], r.get("suffix"), "assistant"))]

    def rows_stale(self) -> str:
        """"" when the rows shown are of the active region (they may be queued)."""
        return stale_region(self.data.region, self._shown_region)

    def _region_check(self) -> None:
        """Review sell list and the rows' Queue buttons are on only while the
        rows shown are of the active region (ECO-F5)."""
        usable = not self.rows_stale()
        self.review_button.setEnabled(
            usable and any(r.get("action") == QUEUE for r in self.rows["sell"]))
        self.queue_delegate.set_enabled(usable)
        self.table.view.viewport().update()

    def _refused(self, region: str | None = None) -> bool:
        """True (and the page reads again) when the rows are not of the active
        region. region: the region taken before a confirmation box; default:
        the stamp of the rows shown."""
        stale = (self.rows_stale() if region is None
                 else stale_region(self.data.region, region))
        if not stale:
            return False
        self.shared.status.emit(stale)
        self.refresh()
        return True

    def _queue_model_row(self, index: int) -> None:
        rows = self.table.rows()
        if 0 <= index < len(rows):
            self.queue_row(rows[index])

    def queue_row(self, row: dict) -> str:
        """Queue one Sell row: the classic path (Shared.queue_to_sell) with the
        row's own market and units, never a price."""
        if row.get("action") != QUEUE or self._refused():
            return ""
        message = self.shared.queue_to_sell(row["item_id"], row.get("suffix"), row.get("units"),
                                            market=row.get("market"),
                                            region=self._shown_region or "")
        self.shared.mark_dirty("sellqueue")
        self._toast(message)
        self.refresh()
        return message

    def _toast(self, text: str) -> None:
        window = getattr(self.shared, "window", None)
        toast = getattr(window, "show_toast", None)
        if callable(toast) and text:
            toast(text, ("Open Sell queue", lambda: self._go("sell/queue")), offer_classic=False)

    def wanted(self) -> list[dict]:
        """The rows Review sell list gives to queue_plan (as the classic button)."""
        return [{"item_id": r["item_id"], "suffix": r.get("suffix") or "",
                 "units": r.get("units"), "market": r.get("market"),
                 "name": r.get("name") or f"Item {r['item_id']}",
                 "skip": None if r.get("decision") == "Sell" else r.get("decision") or "other"}
                for r in self.rows["sell"]]

    def confirm(self, plan: dict, text: str) -> bool:
        """The summary of A1 and Confirm (replaced in tests)."""
        lines = text.splitlines()
        n = len(plan["new"]) + len(plan["rearm"])
        dialog = ConfirmDialog("Review sell list", f"Queue {n} item{'s' if n != 1 else ''}",
                               lines[0], "\n".join(lines[1:]), parent=self)
        return bool(dialog.exec())

    def review_sell_list(self) -> int:
        """Every Sell row to the queue after the summary and Confirm (same plan
        and functions as the classic "Queue the Sell rows")."""
        # the region of these rows, taken before the summary: a reload that
        # ends while it is open restamps the page (as page_home._queue_all)
        region = self._shown_region
        if self._refused(region):
            return 0
        plan = self.shared.queue_plan(self.wanted())
        text = queue_summary(plan)
        if not (plan["new"] or plan["rearm"]):
            self.shared.status.emit(" ".join(["Nothing to add to the sell queue."]
                                             + text.splitlines()[1:]))
            return 0
        if not self.confirm(plan, text):
            self.shared.status.emit("Sell queue not changed.")
            return 0
        if self._refused(region):
            return 0    # the region changed while the summary was open
        added = self.shared.apply_queue(plan, region=region or "")
        kept = len(plan["kept"]) + len(plan["conflict"])
        message = (f"{added} added to the sell queue, {kept} kept as they were."
                   f" {core.saved_text(self.shared.store)}")
        self.shared.status.emit(message)
        self.shared.mark_dirty("sellqueue")
        self._toast(f"{added} added to the sell queue")
        self.refresh()
        return added

    # -- detail ---------------------------------------------------------------------
    def open_detail(self, row: dict) -> None:
        self._detail_row = row
        body = self.fit.detail_widget(row)
        buttons = QHBoxLayout()
        if row.get("action") == QUEUE:
            q = QPushButton(QUEUE, objectName="Primary")
            q.setObjectName("DetailQueue")
            q.clicked.connect(lambda: (self.detail.close_panel(), self.queue_row(row)))
            buttons.addWidget(q)
        sheet = QPushButton("Item sheet")
        sheet.clicked.connect(lambda: self.shared.open_item(row["item_id"], row.get("suffix")))
        buttons.addWidget(sheet)
        body.layout().addRow(buttons)
        beside = self.cards["sell"].width() >= DETAIL_BESIDE
        self.table.setVisible(beside)
        self.detail.setMaximumWidth(380 if beside else 16777215)
        self.detail.open(str(row.get("name") or ""), body, self.table.view)

    def escape(self) -> bool:
        """Esc (ShellWindow.escape): close the detail panel and give back the
        row, its focus and scroll. False when nothing was open."""
        if self.detail.isVisible():
            self.detail.close_panel()
            return True
        return False

    def _detail_closed(self) -> None:
        row, self._detail_row = self._detail_row, None
        self.table.show()
        if row is not None:     # the row by its identity (column 0 is "Sell" on every row)
            key = (row.get("item_id"), row.get("suffix") or "", row.get("market"))
            self.table.select(lambda r: (r.get("item_id"), r.get("suffix") or "",
                                         r.get("market")) == key)
        self.table.view.setFocus(Qt.OtherFocusReason)

    # -- loading --------------------------------------------------------------------
    def refresh(self) -> None:
        # the region is taken here, once; the loader reads it and the rows are
        # stamped with it (D-F2-06, #186)
        region = self.data.region
        self.load_async((self.shared.ctx, region), self._load,
                        lambda d: self._show(d, region))

    def _load(self, params) -> dict:
        """In a thread: everything the page shows, for the region taken when
        the load started."""
        ctx, region = params
        data = region_view(self.data, region)
        pf = data.portfolio(ctx.market, 7)
        held = [dict(h) for h in pf.holdings if h.get("value")][:30]
        for h in held:      # Analyst: "Sells in 24 h" of the row's market (D-F2-04)
            k = data.kpis_by_market(h["item_id"], h.get("suffix") or "")
            h["sell_prob_24h"] = (k.get(h.get("sell_market") or ctx.market) or {}).get(
                "sell_prob_24h")
        near = data.opportunities(ctx, near=True, limit=300)
        return {
            "totals": data.latest_totals(),
            "ingame": next((x for x in data.ingame_scans(20) if x["status"] == "complete"),
                           None),
            "deals": _named(data.opportunities(ctx, limit=10)),
            "offered": data.flip_count(ctx.scope),
            "held_back": sum(1 for r in near if not r.get("flip_ok")),
            "summary": dict(pf.summary), "held": held,
            "queue": data.sell_queue(),
        }

    def _show(self, d: dict, region: str | None = None) -> None:
        self._shown_region = region
        self._loaded = d
        self._data_time = d["totals"][0]
        self._held = d["held"]
        self._flips = [r for r in d["deals"] if r.get("flip_ok")]
        self._queue = list(d["queue"])
        s = d["summary"]
        cash = s.get("cash")
        value = s.get("value")
        self.kpis.set_kpis([
            Kpi(d04.CASH_FLOW_7D, fmt.format_money(cash) if cash else "\u2013", "CASH FLOW",
                d04.CASH_FLOW_7D_TIP),
            Kpi("Worth in your bags", fmt.format_money(value) if value else "\u2013",
                "ESTIMATE", "What your characters hold, worth after the cut at the market"
                " price (an estimate, not realised). Sell \u203a Inventory has the rows."),
        ])
        self.when.setText(f"{time.strftime('%a %d %b')} \u00b7 {self.shared.ctx.name}")
        self._fill_mine()

    def _fill_mine(self) -> None:
        self._listed = _named(list(getattr(self.shared, "my_listed", None) or []))
        self._fill()

    def stale_for(self) -> float | None:
        t = self._data_time
        return (time.time() - t) if t and alerts.is_stale(t) else None

    def _fill(self) -> None:
        alerts_now = [{"item_id": a.item_id, "suffix": a.suffix, "name": a.name,
                       "price": a.price, "reason": a.reason} for a in self.shared.alerts]
        self.all_rows = actions(self._listed, self._held, self._flips, alerts_now)
        self.rows = split_rows(self.all_rows)
        queued = {(e.get("market"), e.get("item_id"), e.get("suffix") or "")
                  for e in self._queue}
        markets_seen = {r.get("market") for r in self.rows["sell"]}
        for r in self.rows["sell"]:
            m = r.get("market")
            r["market_name"] = markets.name(m) if m else "(several)"
            if not m:
                r["action"] = NO_QUEUE
            elif (m, r.get("item_id"), r.get("suffix") or "") in queued:
                r["action"] = IN_QUEUE
            else:
                r["action"] = QUEUE
        self.fit.set_absent(() if len(markets_seen) > 1 else ("market_name",))
        self.table.set_rows(self.rows["sell"], context=self.table_context(self.loaded_params()))
        self._fit_table_height()
        self._fit_more()
        self._region_check()
        self.show_sync()
        self._fill_buy()
        self._fill_breakdown()

    def _fill_buy(self) -> None:
        d = self._loaded or {}
        offered, held_back = d.get("offered", 0), d.get("held_back", 0)
        best = max(self._flips, key=lambda r: r.get("flip_profit") or 0, default=None)
        lines = [f"<b>{offered} flip{'s' if offered != 1 else ''} offered</b> \u00b7"
                 f" {held_back} held back (near misses)"]
        if best is not None:
            lines.append(f"Best now: {html.escape(str(best.get('name')))}, net"
                         f" {fmt.format_money(best.get('flip_profit'))}")
        lines.append("<span style='font-size:small'>Accept or reject flips only in Flips.</span>")
        self.buy_text.setText("<br>".join(lines))

    def _fill_breakdown(self) -> None:
        s = (self._loaded or {}).get("summary", {})
        my = self.shared.my_summary or {}
        info = broker_export.load_status(self.data.db_path.parent)
        scan = (self._loaded or {}).get("ingame")
        rows = [
            ("Listed now", f"{my.get('listed', 0):,} auctions \u00b7 {my.get('attention', 0)}"
             " need attention" if my else "open My auctions to read them"),
            ("Sales after the cut, 7 d", fmt.format_money(s.get("sales")) if s.get("sales")
             else "none"),
            ("In-game scan", fmt.time_text(scan["started_at"]) if scan else "no scan yet"),
            ("Prices sent to the addon", push_text(info)),
        ]
        self.breakdown.setText("<br>".join(f"<b>{k}</b>: {v}" for k, v in rows))
        self._sync_rows(info)

    def _sync_rows(self, info: dict | None = None) -> None:
        t = self._data_time
        scan = (self._loaded or {}).get("ingame")
        self.sync_rows.setText(
            f"Market data: {fmt.duration(time.time() - t) + ' old' if t else 'none yet'}"
            f" \u00b7 In-game scan: {fmt.time_text(scan['started_at'])[-5:] if scan else 'none'}")

    # -- the sync stage -------------------------------------------------------------
    def show_sync(self) -> None:
        """The stage from the window's model (no database read): the strip, the
        sync card, the actions, the risks and the next safe action."""
        tracker = self.tracker
        if tracker is not None:
            for chip in (self.strip.chip, self.sync_chip):
                tracker.apply_mode(chip)
                if chip.model is not tracker.model:
                    chip.set_model(tracker.model)
                else:
                    chip.refresh()
        view = self.strip.chip.view()
        stale = self.stale_for()
        self.acts = priority_actions(self.rows["actions"], self._queue, view, stale,
                                     preview.active())
        self.action_list.set_actions(self.acts)
        self.risk_list = risks(view, stale, self._queue, preview_on=preview.active())
        self.risk_view.set_risks(self.risk_list)
        self.strip.set_risk(self.risk_list[0] if self.risk_list else None, len(self.risk_list))
        self.strip.set_next(next_safe_action(view, stale, self.acts, preview.active()))
        self.sync_text.setText(view.text + (f" Next safe action: <b>{view.next_action}</b>."
                                            if view.next_action else ""))
        self.reload_button.setVisible(view.stage == PENDING)
        self.retry_button.setVisible(view.stage == ERROR)
        note = PREVIEW_NOTE if preview.active() else BLOCKED_NOTE if view.posts_postponed else ""
        self.sell_note.setText(note)
        self.sell_note.setVisible(bool(note))
        self.place_cards()


def _named(rows: list[dict]) -> list[dict]:
    for r in rows:
        name = r.get("name") or r.get("wowhead_name") or f"Item {r['item_id']}"
        r["name"] = f"{name} {r['suffix']}" if r.get("suffix") else name
    return rows
