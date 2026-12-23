"""PO decision D-04 (22-12, extended to the classic window on 23-12): what both
windows hide or explain while the accounting fix of the costs (ECO-01) is not
finished.

Display only: no figure is computed differently and nothing is written. Both
MainWindow (classic) and ShellWindow (new) apply the same rules, from here:

* the KPI cards of realised profit and of capital at cost are hidden
  (``HIDDEN_CARDS``): "Profit made" (net realised profit, FIFO cost), "Not yet
  made" (holdings worth minus their cost: capital at cost), "Money won / lost"
  and "Profitability" (My flips: result and result / cost of the closed
  flips);
* the Today card "Made in 7 days" is a cash flow, so it is named
  "Cash flow, 7 d" and says what it counts; the Cash flow card of Results says
  the same;
* every screen whose tables still show a cost or a figure built on it
  (Profit by item, Holdings, My flips) shows a warning band in plain words
  (``band_text``). The tables keep their columns under the band.

The band depends only on the pages and inner tabs a route hosts, so a classic
route and the new route that hosts the same page show the same band
(tests/test_d04.py).
"""

from __future__ import annotations

from collections.abc import Iterable

from . import nav

# The page key -> (its card dict attribute, the cards hidden). My flips' cards
# are in its own tab only.
HIDDEN_CARDS: dict[str, tuple[str, tuple[str, ...]]] = {
    "portfolio": ("cards", ("realized", "unrealized")),
    "opportunities": ("mine_cards", ("net", "profitability")),
}
# The titles of those cards (and the names they could take): none is shown
# anywhere in either window.
HIDDEN_LABELS = ("Profit made", "Not yet made", "Money won / lost", "Profitability",
                 "Capital at cost", "Net realised profit", "Made in 7 days")
# Columns of a table that use the cost of the units: a table showing one is
# under the band.
BANDED_COLUMNS = ("Cost (FIFO)", "Profit", "Return", "Not yet made", "Profit / loss",
                  "If stock sells", "Return if sells", "Cost")

CASH_FLOW_7D = "Cash flow, 7 d"
CASH_FLOW_TIP = ("Cash flow: gold that came in minus gold that went out in the period (sales"
                 " after the cut minus lost deposits minus purchases). It does not use what the"
                 " items cost, so it is correct; the stock you still hold is not valued, so"
                 " buying stock lowers it.")
CASH_FLOW_7D_TIP = (CASH_FLOW_TIP.replace("in the period", "in the last 7 days")
                    + " Click to open Results › Profit.")

# The band: plain words first; the internal name of the fix only in small text.
WARNING = ("Costs and profit may be wrong until an accounting fix is finished."
           " Gold in and out (cash flow) is correct.")
TECH = "<small>(fix ECO-01)</small>"
TEXTS: dict[str, str] = {
    "profit": (f"{WARNING} The Cost (FIFO), Profit and Return columns are provisional;"
               " \"Profit made\" and \"Not yet made\" are hidden until then. " + TECH),
    "inventory": (f"{WARNING} The Cost of each row and \"Not yet made\" (worth minus that"
                  " cost) are provisional; \"Worth (after cut)\" does not use the cost. " + TECH),
    "flips": (f"{WARNING} The cost of each flip and the columns built on it (Profit / loss,"
              " Return, If stock sells, Return if sells) are provisional; \"Money won / lost\""
              " and \"Profitability\" are hidden until then. " + TECH),
}
# (page key, inner tab) whose table uses the cost -> its band text.
AFFECTED_TABS: dict[tuple[str, str], str] = {
    ("portfolio", "Profit by item"): "profit",
    ("portfolio", "Holdings"): "inventory",
    ("opportunities", "My flips"): "flips",
}


def _tabs(page: str, tabs: tuple[str, ...]) -> Iterable[str]:
    """The inner tabs a host shows (no list: every affected tab of the page)."""
    return tabs or tuple(t for p, t in AFFECTED_TABS if p == page)


def band_text(sub: nav.Sub) -> str:
    """The band of a sub page (classic or new tree), or "" when it has none:
    the text of the first hosted page and inner tab that uses the cost."""
    for host_ in sub.hosts:
        for tab in _tabs(host_.page, host_.tabs):
            kind = AFFECTED_TABS.get((host_.page, tab))
            if kind:
                return TEXTS[kind]
    return ""


def classic_band(route: str | None) -> str:
    sub = nav.CLASSIC_ROUTES.get(route or "")
    return band_text(sub) if sub is not None else ""


def new_band(route: str | None) -> str:
    sub = nav.NEW_ROUTES.get((route or "").partition("#")[0])
    return band_text(sub) if sub is not None else ""


def apply(pages: dict) -> None:
    """Hide the cards of D-04 and name the cash flow, on the pages of a window."""
    for key, (attr, cards) in HIDDEN_CARDS.items():
        page = pages.get(key)
        for name in cards:
            card = getattr(page, attr, {}).get(name)
            if card is not None:
                card.hide()
    cash = getattr(pages.get("portfolio"), "cards", {}).get("cash")
    if cash is not None:
        cash.setToolTip(CASH_FLOW_TIP)
    profit = getattr(pages.get("home"), "cards", {}).get("profit")
    if profit is not None:
        profit.title.setText(CASH_FLOW_7D)
        profit.setToolTip(CASH_FLOW_7D_TIP)


def make_band():
    """The warning band (hidden until a route with costs is shown)."""
    from .ui.notice import Notice
    band = Notice("warning", WARNING)
    band.setObjectName("FifoBand")
    band.setAccessibleName("Costs and profit warning")
    band.restyle()
    band.hide()
    return band
