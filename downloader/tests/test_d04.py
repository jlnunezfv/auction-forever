"""PO decision D-04 in both windows (decision of 23-12, gui/d04.py).

* The band depends only on the pages a route hosts: every classic route and
  the new route it moves to show the same band, with the same text.
* Live, route by route: the classic window (MainWindow) and the new one
  (ShellWindow) hide the same cards, show the same band and the same text,
  and name the cash flow the same way.
* In both windows, no card of net realised profit or capital at cost on any
  page of Today, Sell and Results, and every table with a cost column is
  under the band.
* The band says in plain words what is wrong (not only ECO-01).

Skipped when PySide6 is not installed. Runs without a screen."""
import os
import re

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)

from PySide6.QtWidgets import QApplication  # noqa: E402

from auction_forever.gui import d04, host, nav  # noqa: E402
from auction_forever.gui.main_window import MainWindow  # noqa: E402
from auction_forever.gui.shell import ShellWindow  # noqa: E402
from auction_forever.gui.ui.kpi import KpiStrip  # noqa: E402
from auction_forever.gui.widgets import Card, DataTable  # noqa: E402
from test_shell import build, dispose, no_network, settled  # noqa: E402,F401

CLASSIC_BANDED = {"sell/bags": "inventory", "results/profit": "profit",
                  "results/myflips": "flips"}
NEW_BANDED = {"sell/inventory": "inventory", "sell/positions": "flips",
              "results/overview": "profit", "results/trades": "flips",
              "results/profit": "profit"}


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def plain(text: str) -> str:
    return re.sub(r"<[^>]+>", "", text)


def test_banded_routes_of_both_trees():
    assert {r: k for r in nav.CLASSIC_ROUTES for k, t in d04.TEXTS.items()
            if d04.classic_band(r) == t} == CLASSIC_BANDED
    assert {r: k for r in nav.NEW_ROUTES for k, t in d04.TEXTS.items()
            if d04.new_band(r) == t} == NEW_BANDED
    assert d04.classic_band(None) == d04.new_band(None) == ""


@pytest.mark.parametrize("route", sorted(nav.CLASSIC_ROUTES))
def test_a_classic_route_and_its_new_route_have_the_same_band(route):
    new = nav.migrate_page_pref(route, dev_tools=True)
    assert new, route
    assert d04.classic_band(route) == d04.new_band(new), (route, new)


def test_band_text_is_plain_language():
    for kind, text in d04.TEXTS.items():
        words = plain(text)
        assert words.startswith("Costs and profit may be wrong until an accounting fix is"
                                " finished."), kind
        assert "cash flow" in words.lower() and "is correct" in words
        assert "canonical" not in words.lower()
        # ECO-01 only as an aside, in small text
        assert "ECO-01" not in plain(text.replace(d04.TECH, "")), kind
    assert "stock you still hold is not valued" in d04.CASH_FLOW_TIP
    assert "last 7 days" in d04.CASH_FLOW_7D_TIP


def _d04_cards(win) -> dict:
    """The cards D-04 touches: page.attr.name -> (shown, title, tooltip)."""
    out = {}
    for key, attr in (("home", "cards"), ("portfolio", "cards"),
                      ("opportunities", "mine_cards")):
        if key not in win.pages:
            continue    # the new window's own Today (N-20) has KPIs, not cards
        for name, card in getattr(win.pages[key], attr).items():
            out[f"{key}.{attr}.{name}"] = (not card.isHidden(), card.title.text(),
                                           card.toolTip())
    return out


def _state(win) -> dict:
    page = win.current_page()
    shown = sorted(t for t in _titles(page)
                   if t in d04.HIDDEN_LABELS + (d04.CASH_FLOW_7D, "Cash flow"))
    return {"band": win.band.isVisibleTo(win), "text": win.band.text.text()
            if win.band.isVisibleTo(win) else "", "cards": shown}


def _titles(page) -> list[str]:
    """The titles of the figures a page shows: its cards and, on the new
    window's own pages (Today, N-20), the KPIs of its KPI strips."""
    return ([c.title.text() for c in page.findChildren(Card) if c.isVisibleTo(page)]
            + [k.label for s in page.findChildren(KpiStrip) if s.isVisibleTo(page)
               for k in s.kpis])


def _walk(win, routes: dict) -> dict:
    out = {}
    for name, route in routes.items():
        win.go(route)
        QApplication.processEvents()
        out[name] = _state(win)
    out["_cards"] = _d04_cards(win)
    return out


def test_both_windows_match_route_by_route(qapp, tmp_path):
    """Every classic route, in the classic window and (at the route it moves to)
    in the new window: the same band, text, D-04 cards and hidden set."""
    pairs = {r: nav.migrate_page_pref(r, dev_tools=True) for r in nav.CLASSIC_ROUTES}
    for sub in ("classic", "new"):
        (tmp_path / sub).mkdir()
    classic = build(tmp_path / "classic", MainWindow)
    try:
        settled(classic)
        seen_classic = _walk(classic, {r: r for r in pairs})
    finally:
        dispose(classic)
    new = build(tmp_path / "new", ShellWindow, **{host.DEV_TOOLS_PREF: True})
    try:
        settled(new)
        seen_new = _walk(new, pairs)
        # the new routes no classic route moves to show the same as their hosts
        extra = {r: r for r, s in nav.NEW_ROUTES.items()
                 if s.visible and r not in {p.partition("#")[0] for p in pairs.values()}}
        seen_extra = _walk(new, extra)
        new_today_kpis = new.pages["today"].kpis.kpis
    finally:
        dispose(new)
    classic_cards = {k: v for k, v in seen_classic["_cards"].items()
                     if not k.startswith("home.")}
    assert classic_cards == seen_new["_cards"]
    kpi = next(k for k in new_today_kpis if k.label == d04.CASH_FLOW_7D)
    assert (kpi.nature, kpi.tooltip) == ("CASH FLOW", d04.CASH_FLOW_7D_TIP)
    hidden = {k for k, (shown, _t, _tip) in seen_classic["_cards"].items() if not shown}
    assert hidden == {"portfolio.cards.realized", "portfolio.cards.unrealized",
                      "opportunities.mine_cards.net", "opportunities.mine_cards.profitability"}
    assert seen_classic["_cards"]["home.cards.profit"][1:] == (d04.CASH_FLOW_7D,
                                                               d04.CASH_FLOW_7D_TIP)
    for route in pairs:
        for key in ("band", "text", "cards"):
            assert seen_classic[route][key] == seen_new[route][key], (route, pairs[route], key)
        assert seen_classic[route]["band"] == (route in CLASSIC_BANDED), route
    seen_extra.pop("_cards")
    assert seen_extra       # not vacuous: Results › Overview, Sell › Inventory ...
    for route, state in seen_extra.items():
        assert state["band"] == (route in NEW_BANDED), route
        assert state["text"] == d04.new_band(route), route
    assert seen_classic["results/profit"]["cards"] == ["Cash flow"]
    assert seen_classic["today/today"]["cards"] == [d04.CASH_FLOW_7D]


def _routes_of(tree, dests: tuple[str, ...]):
    """Every hosted page (and inner tab) of these destinations, as a route."""
    for dest in tree:
        if dest.key not in dests:
            continue
        for sub in dest.subs:
            if not sub.visible:
                continue
            base = f"{dest.key}/{sub.key}"
            if tree is nav.CLASSIC:
                yield base, base, sub.tabs or (None,)
                continue
            for h in sub.hosts:
                if h.as_tab:
                    yield base + "#" + nav.anchor(h.as_tab), base, (None,)
                    continue
                for tab in h.tabs or (None,):
                    yield base + ("#" + nav.anchor(tab) if tab else ""), base, (tab,)


@pytest.mark.parametrize("cls", [MainWindow, ShellWindow])
def test_no_profit_card_and_cost_columns_under_the_band(qapp, tmp_path, cls):
    """Both windows: no card of net realised profit or capital at cost on any
    page (and inner tab) of Today, Sell and Results; a visible table with a
    cost column is under the band."""
    win = build(tmp_path, cls)
    tree = nav.CLASSIC if cls is MainWindow else nav.NEW
    banded = []
    try:
        win.resize(1600, 1000)
        win.show()
        for route, base, tabs in _routes_of(tree, ("today", "sell", "results")):
            for tab in tabs:
                win.go(route)
                page = win.current_page()
                inner = getattr(page, "tabs", None)
                if tab and inner is not None and hasattr(inner, "count"):
                    inner.setCurrentIndex(next(i for i in range(inner.count())
                                               if inner.tabText(i) == tab))
                settled(win)
                QApplication.processEvents()
                cards = _titles(win)
                assert cards or base.endswith("/queue") or base == "results/accuracy", route
                for label in d04.HIDDEN_LABELS:
                    assert label not in cards, (route, tab, label)
                columns = [c.title for t in win.findChildren(DataTable) if t.isVisible()
                           for i, c in enumerate(t.cols) if not t.view.isColumnHidden(i)]
                if set(columns) & set(d04.BANDED_COLUMNS):
                    assert win.band.isVisible(), (route, tab, columns)
                    banded.append((base, tab))
    finally:
        dispose(win)
    bases = {b for b, _t in banded}
    if cls is MainWindow:
        assert {"sell/bags", "results/profit", "results/myflips"} <= bases
    else:
        assert {"sell/inventory", "results/overview", "results/profit",
                "results/trades"} <= bases
