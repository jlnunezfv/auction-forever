"""UX N-25: ColumnFit, column priorities without sideways scroll (design 30 §2.3-2.6, §9).

* the priority tables of design 30 §2.4 (Flips) and §2.5 (Today), approved by
  the PO (D-F2-04): at the synthetic table widths exactly the columns listed;
* P1 is never hidden; a column never shows while a more important one is hidden;
* nothing hidden for lack of room is written to prefs["hidden_columns"], only
  widths changed by hand go to prefs["column_widths"], under new table keys:
  the classic tables' saved widths are untouched;
* the detail panel opened beside the table narrows it and the fit runs again;
* "All columns" is the only case that scrolls sideways;
* at the 9 approved sizes (tests/test_sizes.py SIZES), in a fake page laid out
  like the new window: the window fits, the page and the table do not scroll
  sideways, every P1 column is visible, at least as wide as its minimum and
  with its header not cut, at 10 pt (the font is never reduced); measured
  separately (design 30 §2.6);
* with QT_SCALE_FACTOR 1.25 and 1.5 the same rules hold.

Fictitious rows only; offscreen."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)

from PySide6.QtWidgets import (QApplication, QHBoxLayout, QScrollArea,  # noqa: E402
                               QVBoxLayout, QWidget)

from auction_forever.gui import fit, shell  # noqa: E402
from auction_forever.gui.ui import ColumnFit, ColumnRule, DetailPanel  # noqa: E402
from auction_forever.gui.ui.fitcols import (ALL_COLUMNS, ESSENTIAL_COLUMNS,  # noqa: E402
                                            NEW_TABLE_KEYS, distribute, plan)
from auction_forever.gui.widgets import Col, DataTable, set_pro_view  # noqa: E402
from auction_forever.prefs import Prefs  # noqa: E402

R = ColumnRule

# -- design 30 §2.4: Flips, lens Offered, tab Resale --------------------------
FLIPS_COLS = [
    Col("decision", "Decision", "decision"), Col("name", "Item"),
    Col("flip_units", "Buy units", "int"), Col("flip_max_buy", "Pay at most", "money"),
    Col("flip_profit", "Net profit", "money"), Col("flip_prob", "Sells in time", "pct"),
    Col("action", "Action"),
    Col("flip_resell", "Resell at", "money"), Col("flip_why", "Status"),
    Col("flip_cost", "Cost", "money"), Col("grade", "Confidence"),
    Col("flip_support", "Recent support", "money"),
    Col("flip_exit_h", "Exit (h)", "num", pro=True), Col("flip_return", "Return", "pct", pro=True),
    Col("flip_bad", "Bad case", "money", pro=True),
    Col("item_id", "Item ID", "id", hidden=True),
]
FLIPS_SPEC = {
    "decision": R(1, 96), "name": R(1, 150, stretch=True), "flip_units": R(1, 64),
    "flip_max_buy": R(1, 104), "flip_profit": R(1, 104), "flip_prob": R(1, 88),
    "action": R(1, 84, detail=False), "flip_resell": R(2, 104), "flip_why": R(2, 128),
    "flip_cost": R(3, 104), "grade": R(3, 72), "flip_support": R(4, 104),
    "flip_exit_h": R(5, 72, analyst=True), "flip_return": R(5, 72, analyst=True),
    "flip_bad": R(5, 104, analyst=True), "item_id": R(5, 72),
}
FLIPS_P1 = ["decision", "name", "flip_units", "flip_max_buy", "flip_profit", "flip_prob",
            "action"]
# design 30 §2.4 "what is seen at each size" (table width -> columns besides P1)
FLIPS_SEEN = {
    790: [], 850: ["flip_resell"], 905: ["flip_resell"], 975: ["flip_resell", "flip_why"],
    1160: ["flip_resell", "flip_why", "flip_cost", "grade"],
    1245: ["flip_resell", "flip_why", "flip_cost", "grade", "flip_support"],
    1265: ["flip_resell", "flip_why", "flip_cost", "grade", "flip_support"],
    1650: ["flip_resell", "flip_why", "flip_cost", "grade", "flip_support"],
}

# -- design 30 §2.5: Today, Sell opportunities --------------------------------
TODAY_COLS = [
    Col("decision", "Decision", "decision"), Col("name", "Item"), Col("units", "Units", "int"),
    Col("price", "Price", "money"), Col("gold", "Expected gold", "money"),
    Col("action", "Action"), Col("why", "Why"), Col("market", "Market"),
    Col("sell_prob_24h", "Sells in 24 h", "pct"),
    Col("item_id", "Item ID", "id", hidden=True),
]
TODAY_SPEC = {
    "decision": R(1, 96), "name": R(1, 150, stretch=True), "units": R(1, 64),
    "price": R(1, 104), "gold": R(1, 110), "action": R(1, 84, detail=False),
    "why": R(2, 140, stretch=True), "market": R(3, 110),
    "sell_prob_24h": R(5, 96, analyst=True),     # D-F2-04: Analyst only
    "item_id": R(5, 72),
}
TODAY_P1 = ["decision", "name", "units", "price", "gold", "action"]

# -- design 30 §2.4: Between auction houses and Vendor -----------------------
BETWEEN_COLS = [
    Col("name", "Item"), Col("units", "Units", "int"), Col("buy_here", "Buy here at", "money"),
    Col("sell_in", "Sell in"), Col("profit", "Profit", "money"), Col("action", "Action"),
    Col("net_there", "Net there", "money"), Col("p24_there", "24 h price there", "money"),
    Col("return", "Return", "pct"), Col("grade_there", "Confidence there"),
    Col("rate_there", "Sales / hour there", "rate"),
]
BETWEEN_SPEC = {
    "name": R(1, 150, stretch=True), "units": R(1, 64), "buy_here": R(1, 104),
    "sell_in": R(1, 120), "profit": R(1, 104), "action": R(1, 84),
    "net_there": R(2, 104), "p24_there": R(2, 104), "return": R(3, 72),
    "grade_there": R(3, 80), "rate_there": R(4, 80),
}
VENDOR_COLS = [
    Col("decision", "Decision", "decision"), Col("name", "Item"), Col("units", "Units", "int"),
    Col("lowest", "Lowest now", "money"), Col("vendor", "Vendor pays", "money"),
    Col("profit", "Profit", "money"), Col("action", "Action"),
]
VENDOR_SPEC = {"decision": R(1, 96), "name": R(1, 150, stretch=True), "units": R(1, 64),
               "lowest": R(1, 104), "vendor": R(1, 104), "profit": R(1, 104),
               "action": R(1, 84)}

TABLES = {"flips_inbox": (FLIPS_COLS, FLIPS_SPEC), "today_sell": (TODAY_COLS, TODAY_SPEC),
          "flips_between": (BETWEEN_COLS, BETWEEN_SPEC),
          "flips_vendor": (VENDOR_COLS, VENDOR_SPEC)}

# Table widths of design 30 §2.1 at the 9 sizes (estimates; the fake page
# below measures the real one).
TABLE_WIDTH = {"1280x720@150": 790, "1366x768@150": 850, "1280x720@125": 905,
               "1366x768@125": 975, "1280x720@100": 1160, "1920x1080@150": 1160,
               "1366x768@100": 1245, "1920x1080@125": 1265, "1920x1080@100": 1650}


def rows(n: int = 3) -> list[dict]:
    return [{"decision": "Buy", "name": f"Fictitious item {i}", "flip_units": 5,
             "flip_max_buy": 12345, "flip_profit": 6789, "flip_prob": 0.8, "action": "Accept",
             "flip_resell": 23456, "flip_why": "fits budget", "flip_cost": 61725, "grade": "A",
             "flip_support": 22000, "flip_exit_h": 6.5, "flip_return": 0.2, "flip_bad": 1000,
             "item_id": 1000 + i, "units": 3, "price": 4500, "gold": 13000,
             "why": "in your bags", "market": "pve_horde", "sell_prob_24h": 0.4}
            for i in range(n)]


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def pump(n: int = 4) -> None:
    for _ in range(n):
        QApplication.processEvents()


def make(qapp, tmp_path, key="flips_inbox", width=None, pro=False, font_pt=10):
    cols, spec = TABLES[key]
    tmp_path.mkdir(parents=True, exist_ok=True)
    prefs = Prefs(tmp_path / "prefs.json")
    set_pro_view(prefs, pro)
    table = DataTable(key, [Col(**vars(c)) for c in cols], prefs)
    # as the app's style (theme.py: QWidget { font-size: 10pt })
    table.setStyleSheet(f"QWidget {{ font-size: {font_pt}pt; }}")
    table.set_rows(rows())
    cf = ColumnFit(table, spec)
    if width is not None:
        set_viewport(table, width)
    return table, cf, prefs


def set_viewport(table: DataTable, width: int) -> None:
    """Resize the table so that its viewport is `width` px wide."""
    table.resize(width + 200, 300)
    table.show()
    pump()
    extra = table.width() - table.view.viewport().width()
    table.resize(width + extra, 300)
    pump()
    assert table.view.viewport().width() == width


def shown(table: DataTable) -> list[str]:
    return [c.key for i, c in enumerate(table.cols) if not table.view.isColumnHidden(i)]


def hscroll(table: DataTable) -> int:
    return table.view.horizontalScrollBar().maximum()


def expected_hidden(table: DataTable, cf: ColumnFit) -> list[str]:
    """What the rule hides with the widths measured here (fonts differ between
    systems: the design's own widths are checked by the pure tests)."""
    order = [k for k in table.column_order() if k not in cf.absent()]
    natural = {k: cf.natural_width(k) for k in order}
    shown = plan(order, cf.rules, natural, cf.available_width())
    return [k for k in order if k not in shown]


def indicator(n: int) -> str:
    return f"{n} column{'s' if n != 1 else ''} hidden \u00b7 {ALL_COLUMNS}"


# -- the rule, pure (the PO's tables) -------------------------------------------
def _design_widths(spec):
    return {k: r.min_width for k, r in spec.items()}


@pytest.mark.parametrize("width", sorted(FLIPS_SEEN))
def test_flips_table_of_the_design(width):
    order = [c.key for c in FLIPS_COLS if not c.pro and not c.hidden]
    got = plan(order, FLIPS_SPEC, _design_widths(FLIPS_SPEC), width)
    assert got == [k for k in order if k in FLIPS_P1 + FLIPS_SEEN[width]]


@pytest.mark.parametrize("width", sorted(set(TABLE_WIDTH.values())))
def test_today_table_of_the_design(width):
    """P1 + Why at every size (Today fits whole); Market from ≈ 860 px."""
    order = ["decision", "name", "units", "price", "gold", "action", "why", "market"]
    got = plan(order, TODAY_SPEC, _design_widths(TODAY_SPEC), width)
    assert got == TODAY_P1 + ["why"] + (["market"] if width >= 860 else [])


@pytest.mark.parametrize("width,extra", [
    (790, ["net_there"]), (850, ["net_there", "p24_there"]),
    (990, ["net_there", "p24_there", "return", "grade_there"]),
    (1070, ["net_there", "p24_there", "return", "grade_there", "rate_there"])])
def test_between_table_of_the_design(width, extra):
    order = [c.key for c in BETWEEN_COLS]
    got = plan(order, BETWEEN_SPEC, _design_widths(BETWEEN_SPEC), width)
    assert got == [k for k in order if BETWEEN_SPEC[k].priority == 1 or k in extra]


def test_p1_is_never_hidden_and_the_fill_stops_at_the_first_misfit():
    order = list(FLIPS_SPEC)
    widths = _design_widths(FLIPS_SPEC)
    for width in range(0, 2400, 7):
        got = plan(order, FLIPS_SPEC, widths, width)
        assert set(FLIPS_P1) <= set(got)
        ranked = sorted(order, key=lambda k: (FLIPS_SPEC[k].priority, order.index(k)))
        assert ranked[:len(got)] == sorted(got, key=ranked.index)   # a prefix
    # a narrow but cheap P3 never jumps over a P2 that does not fit
    assert "grade" not in plan(order, FLIPS_SPEC, widths, 905)
    assert plan(order, FLIPS_SPEC, widths, 10, show_all=True) == order


def test_distribute_gives_the_space_left_to_the_stretch_columns():
    spec = {"a": R(1, 100, stretch=True), "b": R(1, 50), "c": R(2, 100, stretch=True)}
    widths = {"a": 100, "b": 50, "c": 100}
    assert distribute(["a", "b", "c"], spec, widths, 351) == {"a": 151, "b": 50, "c": 150}
    assert distribute(["a", "b", "c"], spec, widths, 351, fixed=["a"]) == {
        "a": 100, "b": 50, "c": 201}
    assert distribute(["a", "b"], spec, widths, 100) == {"a": 100, "b": 50}   # never shrinks


def test_rules_and_keys_are_checked(qapp, tmp_path):
    with pytest.raises(ValueError):
        R(0, 10)
    with pytest.raises(ValueError):
        R(6, 10)
    with pytest.raises(ValueError):
        R(1, 0)
    prefs = Prefs(tmp_path / "prefs.json")
    classic = DataTable("flips", [Col(**vars(c)) for c in FLIPS_COLS], prefs)
    with pytest.raises(ValueError, match="new window"):
        ColumnFit(classic, FLIPS_SPEC)                 # a classic key
    t = DataTable("flips_inbox", [Col("a", "A")], prefs)
    with pytest.raises(ValueError, match="unknown"):
        ColumnFit(t, {"a": R(1, 50), "zz": R(2, 50)})
    with pytest.raises(ValueError, match="P1"):
        ColumnFit(t, {"a": R(2, 50)})
    assert classic.fit is None


def test_no_classic_table_uses_a_new_key():
    gui = Path(__file__).resolve().parents[1] / "auction_forever" / "gui"
    # page_today.py: Today of the new window only (nav.SHELL_PAGES, N-20)
    text = "\n".join(p.read_text(encoding="utf-8") for p in gui.rglob("*.py")
                     if p.name not in ("fitcols.py", "page_today.py"))
    for key in NEW_TABLE_KEYS:
        assert f'"{key}"' not in text and f"'{key}'" not in text, key


# -- the component on a real DataTable -------------------------------------------
@pytest.mark.parametrize("width", sorted(FLIPS_SEEN))
def test_the_table_follows_its_viewport(qapp, tmp_path, width):
    table, cf, prefs = make(qapp, tmp_path, width=width)
    got = shown(table)
    assert set(FLIPS_P1) <= set(got)
    assert hscroll(table) == 0
    assert sum(cf.widths().values()) == width            # the stretch fills the row
    natural = {k: cf.natural_width(k) for k in got}
    for key in got:
        assert table.view.columnWidth(table.cols.index(
            next(c for c in table.cols if c.key == key))) >= natural[key]
    # what the design lists is seen when the measured widths are the design's
    measured = {k: cf.natural_width(k) for k in FLIPS_SPEC}
    if all(measured[k] == FLIPS_SPEC[k].min_width for k in FLIPS_P1 + FLIPS_SEEN[width]):
        assert set(FLIPS_P1 + FLIPS_SEEN[width]) <= set(got)
    # the rest is in the detail panel
    detail = [k for k, _t, _v in cf.detail_values(table.rows()[0])]
    assert set(cf.hidden()) <= set(detail)
    assert not set(got) & set(cf.hidden())
    assert "item_id" not in detail and "flip_exit_h" not in detail   # technical / Analyst
    assert prefs["hidden_columns"] == {} and prefs["column_widths"] == {}
    table.deleteLater()


def test_hidden_values_reach_the_detail_panel(qapp, tmp_path):
    table, cf, _prefs = make(qapp, tmp_path, width=790)
    assert cf.hidden() == expected_hidden(table, cf)
    assert {"flip_why", "grade", "flip_cost", "flip_support"} <= set(cf.hidden())
    row = table.rows()[0]
    values = {k: v for k, _t, v in cf.detail_values(row, only_hidden=True)}
    assert values["flip_why"] == "fits budget" and values["grade"] == "A"
    assert values["flip_resell"]                    # as the table writes it
    body = cf.detail_widget(row)
    assert body.findChild(QWidget, "detail_flip_resell").property("hiddenInTable") is True
    assert body.findChild(QWidget, "detail_name").property("hiddenInTable") is False


def test_hidden_changed_and_the_indicator(qapp, tmp_path):
    table, cf, _prefs = make(qapp, tmp_path, width=1650)
    seen = []
    cf.hidden_changed.connect(seen.append)
    button = cf.toggle_button()
    assert cf.hidden() == [] and cf.indicator_text() == "" and button.isHidden()
    set_viewport(table, 975)
    assert seen[-1] == cf.hidden() == expected_hidden(table, cf)
    assert {"flip_cost", "grade", "flip_support"} <= set(cf.hidden())
    assert cf.indicator_text() == indicator(len(cf.hidden()))
    assert button.text() == cf.indicator_text() and not button.isHidden()
    at_975 = set(cf.hidden())
    set_viewport(table, 1160)
    assert seen[-1] == cf.hidden() == expected_hidden(table, cf)
    assert cf.hidden() and set(cf.hidden()) < at_975
    assert cf.indicator_text() == indicator(len(cf.hidden()))
    assert indicator(1) == f"1 column hidden \u00b7 {ALL_COLUMNS}"


def test_all_columns_is_the_only_sideways_scroll(qapp, tmp_path):
    table, cf, prefs = make(qapp, tmp_path, width=790)
    button = cf.toggle_button()
    assert hscroll(table) == 0
    button.click()
    pump()
    assert cf.all_columns and cf.hidden() == []
    assert set(shown(table)) == {c.key for c in FLIPS_COLS if not c.pro and not c.hidden}
    assert hscroll(table) > 0
    assert button.text() == ESSENTIAL_COLUMNS
    cf.show_all(False)
    pump()
    assert hscroll(table) == 0 and cf.hidden() == expected_hidden(table, cf)
    assert prefs["hidden_columns"] == {} and prefs["column_widths"] == {}


def test_the_detail_panel_beside_narrows_the_table(qapp, tmp_path):
    page = QWidget()
    lay = QHBoxLayout(page)
    lay.setContentsMargins(0, 0, 0, 0)
    table, cf, _prefs = make(qapp, tmp_path)
    panel = DetailPanel(width=330)
    lay.addWidget(table, 1)
    lay.addWidget(panel)
    page.resize(1180, 400)
    page.show()
    pump()
    before = set(cf.hidden())
    panel.open("Fictitious item 0", cf.detail_widget(table.rows()[0]), table.view)
    pump()
    assert table.view.viewport().width() < 900
    assert set(cf.hidden()) > before and set(FLIPS_P1) <= set(shown(table))
    assert hscroll(table) == 0
    panel.close_panel()
    pump()
    assert set(cf.hidden()) == before
    page.deleteLater()


def test_manual_widths_are_saved_under_the_new_key_only(qapp, tmp_path):
    table, cf, prefs = make(qapp, tmp_path, width=1160)
    prefs["column_widths"] = {"flips": {"name": 333}}       # the classic table's width
    assert "flip_cost" in shown(table)
    i = [c.key for c in table.cols].index("flip_resell")
    table.view.setColumnWidth(i, 400)                      # the player widens Resell at
    pump()
    assert cf.manual_widths() == {"flip_resell": 400}
    assert "flip_cost" not in shown(table)                  # lower priorities go first
    assert hscroll(table) == 0
    table._save_widths()
    assert prefs["column_widths"] == {"flips": {"name": 333},
                                      "flips_inbox": {"flip_resell": 400}}
    cf.reset_widths()
    pump()
    assert cf.manual_widths() == {} and "flip_cost" in shown(table)
    assert prefs["column_widths"] == {"flips": {"name": 333}}
    # a manual width that leaves no room for P1: the table may scroll; P1 stays
    j = [c.key for c in table.cols].index("flip_profit")
    table.view.setColumnWidth(j, 1400)
    pump()
    assert set(FLIPS_P1) <= set(shown(table)) and hscroll(table) > 0
    table.reset_columns()                                  # "Default columns"
    pump()
    assert cf.manual_widths() == {} and hscroll(table) == 0


def test_only_hand_hidden_columns_are_saved(qapp, tmp_path):
    table, cf, prefs = make(qapp, tmp_path, width=850)
    table.set_column_visible("flip_resell", False)          # header menu
    assert prefs["hidden_columns"] == {"flips_inbox": ["flip_resell", "item_id"]}
    assert "flip_resell" not in cf.hidden() and "flip_resell" not in shown(table)
    table.set_column_visible("flip_profit", False)          # P1: refused
    assert "flip_profit" in shown(table)
    assert "flip_profit" not in prefs["hidden_columns"]["flips_inbox"]
    table.set_column_visible("flip_resell", True)
    assert prefs["hidden_columns"] == {"flips_inbox": ["item_id"]}
    assert "flip_resell" in shown(table)
    table.reset_columns()
    assert "flips_inbox" not in prefs["hidden_columns"]


def test_analyst_columns_never_push_p1_to_p4(qapp, tmp_path):
    table, cf, prefs = make(qapp, tmp_path, key="today_sell", width=1650)
    assert "sell_prob_24h" not in shown(table)              # Simple: Analyst only (D-F2-04)
    assert "sell_prob_24h" not in cf.hidden()
    assert "sell_prob_24h" not in [k for k, _t, _v in cf.detail_values(table.rows()[0])]
    set_pro_view(prefs, True)
    pump()
    assert "sell_prob_24h" in shown(table)
    set_viewport(table, 790)
    assert set(TODAY_P1) <= set(shown(table)) and "sell_prob_24h" in cf.hidden()
    assert hscroll(table) == 0


def test_absent_columns_are_not_counted(qapp, tmp_path):
    table, cf, _prefs = make(qapp, tmp_path, key="today_sell", width=1650)
    assert "market" in shown(table)
    cf.set_absent(["market", "price"])                      # one market; P1 cannot be absent
    assert "market" not in shown(table) and "market" not in cf.hidden()
    assert "price" in shown(table)


def test_export_does_not_depend_on_the_window_size(qapp, tmp_path):
    table, cf, _prefs = make(qapp, tmp_path, width=790)
    path = tmp_path / "flips.csv"
    table.export(path)
    head = path.read_text(encoding="utf-8-sig").splitlines()[0]
    for title in ("Resell at", "Status", "Recent support"):
        assert title in head
    assert "Item ID" not in head and "Exit (h)" not in head


def test_a_bigger_font_widens_the_columns_and_keeps_the_rules(qapp, tmp_path):
    small, cf_small, _ = make(qapp, tmp_path, width=1160, font_pt=10)
    big, cf_big, _ = make(qapp, tmp_path / "b", width=1160, font_pt=13)
    assert cf_big.natural_width("flip_support") > cf_small.natural_width("flip_support")
    assert len(cf_big.hidden()) >= len(cf_small.hidden())
    for table in (small, big):
        assert set(FLIPS_P1) <= set(shown(table)) and hscroll(table) == 0


def test_the_classic_tables_are_unchanged(qapp, tmp_path):
    """No ColumnFit: the last column stretches and widths are saved as before."""
    prefs = Prefs(tmp_path / "prefs.json")
    t = DataTable("flips", [Col(**vars(c)) for c in FLIPS_COLS], prefs)
    assert t.fit is None and t.view.horizontalHeader().stretchLastSection()
    t._save_widths()
    assert set(prefs["column_widths"]["flips"]) == {
        c.key for c in FLIPS_COLS if not c.hidden and not c.pro}


# -- the 9 approved sizes, in a fake page laid out like the new window ---------
def _side_width(window_width: int) -> int:
    if window_width < shell.OVERLAY_BELOW:
        return 0
    return shell.RAIL_WIDTH if window_width < shell.RAIL_BELOW else shell.SIDEBAR_WIDTH


def fake_window(table: DataTable, available: tuple[int, int]):
    """Sidebar (0 / rail / expanded) + a page scroll with the page's side
    margins holding the table, at the available space minus the frame."""
    win = QWidget()
    row = QHBoxLayout(win)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(0)
    want = (available[0] - fit.FRAME[0], available[1] - fit.FRAME[1])
    side = QWidget()
    side.setFixedWidth(_side_width(want[0]))
    row.addWidget(side)
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    page = QWidget()
    lay = QVBoxLayout(page)
    lay.setContentsMargins(fit.PAGE_SIDE, 8, fit.PAGE_SIDE, 8)
    lay.addWidget(table)
    scroll.setWidget(page)
    row.addWidget(scroll, 1)
    win.resize(*want)
    win.show()
    pump(6)
    return win, scroll, want


def _sizes() -> dict[str, tuple[int, int]]:
    from test_sizes import SIZES
    assert set(SIZES) == set(TABLE_WIDTH)
    return SIZES


@pytest.mark.parametrize("size", sorted(TABLE_WIDTH))
@pytest.mark.parametrize("key,pro", [("flips_inbox", False), ("flips_inbox", True),
                                     ("today_sell", False), ("today_sell", True),
                                     ("flips_between", False), ("flips_vendor", False)])
def test_the_nine_sizes(qapp, tmp_path, size, key, pro):
    available = _sizes()[size]
    table, cf, prefs = make(qapp, tmp_path, key=key, pro=pro)     # clean prefs per size
    win, scroll, want = fake_window(table, available)
    # 1. window: fits the available space
    assert win.width() <= available[0] - fit.FRAME[0] and win.width() == want[0]
    # 2. page: no sideways scroll
    assert scroll.horizontalScrollBar().maximum() == 0
    # 3. inner table: no sideways scroll
    assert hscroll(table) == 0, (size, key, cf.widths())
    # P1 visible, not cut, at least its minimum, at 10 pt
    assert table.view.font().pointSize() >= 10
    assert table.view.horizontalHeader().font().pointSize() >= 10
    header = table.view.horizontalHeader()
    vp = table.view.viewport().width()
    for i, col in enumerate(table.cols):
        if not cf.essential(col.key):
            continue
        assert not table.view.isColumnHidden(i), (size, col.key)
        assert header.sectionSize(i) >= cf.rules[col.key].min_width
        assert header.sectionSize(i) >= header.fontMetrics().horizontalAdvance(col.title) + 12
        assert header.sectionViewportPosition(i) + header.sectionSize(i) <= vp
    # the design's estimate of the table's width holds within 10 %
    assert abs(vp - TABLE_WIDTH[size]) <= TABLE_WIDTH[size] * 0.1, (size, vp)
    # Today fits whole (P1 + Why) at every size; nothing hidden is saved
    if key == "today_sell" and not pro:
        assert "why" in shown(table)
    assert set(cf.hidden()) <= {k for k, _t, _v in cf.detail_values(table.rows()[0])}
    assert prefs["hidden_columns"] == {} and prefs["column_widths"] == {}
    win.deleteLater()
    pump()


SCALED = r"""
import json, os, sys
sys.path.insert(0, sys.argv[1])
from PySide6.QtWidgets import QApplication
app = QApplication([])
import test_fitcols as t
out = {}
for width in (790, 975, 1160, 1650):
    for key in ("flips_inbox", "today_sell"):
        table, cf, prefs = t.make(app, __import__("pathlib").Path(sys.argv[2]) / f"{key}{width}",
                                  key=key, width=width)
        out[f"{key}@{width}"] = {
            "hscroll": t.hscroll(table), "shown": t.shown(table),
            "p1": [k for k in cf.rules if cf.essential(k)],
            "support": cf.natural_width("flip_support" if key == "flips_inbox" else "gold"),
            "dpr": table.devicePixelRatioF()}
print(json.dumps(out))
"""


@pytest.mark.parametrize("factor", ["1.25", "1.5"])
def test_scale_factors(tmp_path, factor):
    """QT_SCALE_FACTOR 1.25 / 1.5 (Windows scaling): same rules in logical px."""
    script = tmp_path / "scaled.py"
    script.write_text(SCALED, encoding="utf-8")
    env = dict(os.environ, QT_SCALE_FACTOR=factor, QT_QPA_PLATFORM="offscreen",
               PYTHONPATH=os.pathsep.join([str(Path(__file__).resolve().parents[1]),
                                           os.environ.get("PYTHONPATH", "")]))
    res = subprocess.run([sys.executable, str(script), str(Path(__file__).parent),
                          str(tmp_path)], capture_output=True, text=True, env=env,
                         timeout=240, cwd=tmp_path)
    assert res.returncode == 0, res.stderr[-2000:]
    out = json.loads(res.stdout.strip().splitlines()[-1])
    for name, r in out.items():
        assert r["dpr"] == pytest.approx(float(factor)), name
        assert r["hscroll"] == 0, name
        assert set(r["p1"]) <= set(r["shown"]), name


def test_ui_matrix_measures_p1_visible(qapp, tmp_path):
    """tools/ui_matrix.py: shell_checks()["fit_tables"] (the "P1 columns
    visible" check of ui_index): ok as fitted; a P1 column narrowed by hand
    below its minimum is reported; tables without ColumnFit are not listed."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
    import ui_matrix

    table, cf, _prefs = make(qapp, tmp_path)
    classic = DataTable("flips", [Col(**vars(c)) for c in FLIPS_COLS])
    page = QWidget()
    lay = QVBoxLayout(page)
    lay.addWidget(table)
    lay.addWidget(classic)
    page.resize(820, 600)
    page.show()
    pump()
    [entry] = ui_matrix.fit_tables(page)
    assert entry["table"] == "flips_inbox" and entry["p1"] == 7
    assert entry["p1_missing"] == [] and entry["hscroll_px"] == 0
    assert entry["hidden"] == len(cf.hidden()) > 0
    i = [c.key for c in table.cols].index("flip_prob")
    cf._busy = True                       # a width the fit did not choose
    table.view.setColumnWidth(i, 30)
    cf._busy = False
    assert ui_matrix.fit_tables(page)[0]["p1_missing"] == ["flip_prob"]
    page.deleteLater()


# -- N-25 review P2-1: a nudged stretch column -------------------------------------
P1_OF = {"flips_inbox": FLIPS_P1, "today_sell": TODAY_P1}


def _p1_fits(table: DataTable, cf: ColumnFit, where) -> None:
    header = table.view.horizontalHeader()
    vp = table.view.viewport().width()
    assert hscroll(table) == 0, (where, cf.widths(), cf.manual_widths())
    for i, col in enumerate(table.cols):
        if cf.essential(col.key):
            assert not table.view.isColumnHidden(i), (where, col.key)
            assert header.sectionViewportPosition(i) + header.sectionSize(i) <= vp, where


@pytest.mark.parametrize("key", ["flips_inbox", "today_sell"])
def test_a_nudged_stretch_column_keeps_p1_fitting(qapp, tmp_path, key):
    """A 5 px drag of Item's edge on a large monitor is stored, but the stretched
    width it froze never pushes P1 out (or hides more columns) at a smaller size,
    in this session or in a later one that reads the stored width."""
    table, cf, prefs = make(qapp, tmp_path, key=key, width=1650)
    i = [c.key for c in table.cols].index("name")
    stretched = table.view.columnWidth(i)
    assert stretched > cf.natural_width("name") + 100        # it took the space left
    table.view.horizontalHeader().resizeSection(i, stretched + 5)
    pump()
    table._save_widths()
    assert prefs["column_widths"][key] == {"name": stretched + 5}
    ref, _cf_ref, _ = make(qapp, tmp_path / "ref", key=key)
    for size, width in sorted(TABLE_WIDTH.items(), key=lambda kv: kv[1]):
        set_viewport(table, width)
        set_viewport(ref, width)
        _p1_fits(table, cf, (size, width))
        assert shown(table) == shown(ref), (size, width)     # nothing more is hidden
    # a later session: the stored nudge, at the 9 sizes in the fake window
    for size, available in sorted(_sizes().items()):
        cols, spec = TABLES[key]
        later = DataTable(key, [Col(**vars(c)) for c in cols], prefs)
        later.setStyleSheet("QWidget { font-size: 10pt; }")
        later.set_rows(rows())
        later_cf = ColumnFit(later, spec)
        assert later_cf.manual_widths() == {"name": stretched + 5}
        win, scroll, _want = fake_window(later, available)
        assert scroll.horizontalScrollBar().maximum() == 0, size
        _p1_fits(later, later_cf, size)
        assert set(P1_OF[key]) <= set(shown(later)), size
        win.deleteLater()
        pump()
    # a stretch column narrowed by hand keeps that width where there is room
    cf.reset_widths()
    set_viewport(table, 1650)
    narrow = table.view.columnWidth(i) - 100
    table.view.horizontalHeader().resizeSection(i, narrow)
    pump()
    assert cf.manual_widths() == {"name": narrow} and table.view.columnWidth(i) == narrow
    assert hscroll(table) == 0


def test_the_action_column_is_not_a_detail_line(qapp, tmp_path):
    """N-25 review P3-2: the row's button (Accept, Queue) is not a value."""
    table, cf, _prefs = make(qapp, tmp_path, width=790)
    detail = [k for k, _t, _v in cf.detail_values(table.rows()[0])]
    assert "action" not in detail and "name" in detail
    body = cf.detail_widget(table.rows()[0])
    assert body.findChild(QWidget, "detail_action") is None
