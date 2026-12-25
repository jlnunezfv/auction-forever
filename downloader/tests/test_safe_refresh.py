"""UX N-04 (UX-015, plan 25 §4): a refresh of the classic app keeps what the
player is doing. A background refresh (a download, an import, the statistics,
the backup timer: MainWindow.data_changed / Shared.mark_dirty / Page.refresh)
must not

- move the selection of a table, its scroll position or its sort;
- untick the rows ticked in a table;
- overwrite a value the player is typing or has changed and not saved yet
  (Settings, the budget boxes, the item sheet simulator, the open dialogs),

and a value kept that way is never saved or exported by itself.

12 of these tests reproduce a loss on the classic pages and failed before N-04
(the PR lists them); the other 4 guard paths that were already safe (the open
dialogs, the Opportunities budget box, rows without a unique identity, no
save or export by a refresh). Offscreen, fictitious data only.

Review 1 of the PR (8 tests at the end, each failed on f2835fd): a selection
or a tick never crosses a change of context (market, filters: the caller's
`context=`), rows not unique before the refresh are not guessed, a deselected
row is never selected again, the Reconfigure window saves only its own
settings, the Data / AddOns folders are not kept unsaved (the exports read
them from the form), combo drafts are their choice (not their position), and
a field typed back to its stored value is not a draft.

Review 2 (6 tests, each failed on 8b5d518): a selection never crosses a region
change (Opportunities, Sell queue), contexts are those the rows were read
for, the item sheet tables keep their selection, and the Reconfigure Save
keeps the other drafts and their "Changed outside" notice also when Settings
is out of date."""

from __future__ import annotations

import dataclasses
import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog, QWidget  # noqa: E402

from auction_forever.config import Config  # noqa: E402
from auction_forever.gui.core import Shared  # noqa: E402
from auction_forever.gui.main_window import MainWindow  # noqa: E402
from auction_forever.gui.widgets import Col, DataTable  # noqa: E402
from auction_forever.prefs import Prefs  # noqa: E402
from test_gui import settle  # noqa: E402
from test_market import make_db  # noqa: E402

G = 10000


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(app, tmp_path):
    data = make_db(tmp_path)
    prefs = Prefs(tmp_path / "prefs.json")
    shared = Shared(data.db_path, prefs)
    state = {"cfg": Config(client_id="id", client_secret="secret")}
    saved = []

    def save(cfg):
        saved.append(cfg)
        state["cfg"] = cfg
        return ""

    shared.actions.update({"config": lambda: state["cfg"], "save_config": save,
                           "interval": lambda: 15, "progress": lambda: None})
    exports = []
    shared.settings_changed = lambda: exports.append(time.time())   # Data.lua writes
    w = MainWindow(shared)
    w.saved, w.cfg_state, w.exports = saved, state, exports
    w.resize(1400, 900)
    w.show()
    yield w
    w.close()


def pump(n=5):
    for _ in range(n):
        QApplication.processEvents()


def background_refresh(window):
    """What a finished download / statistics run / import does."""
    window.shared.data_changed.emit()
    settle(window)
    pump()


def type_into(widget, text: str, select_all: bool = True) -> None:
    """Type like the player: focus, select what is there, key clicks."""
    widget.setFocus()
    pump(2)
    edit = widget.lineEdit() if hasattr(widget, "lineEdit") and widget.lineEdit() else widget
    if select_all:
        edit.selectAll()
    QTest.keyClicks(edit, text)
    pump(2)


# -- tables ------------------------------------------------------------------------------
CTX = ("pve_alliance",)   # what the rows mean: the same over these refreshes


def _table(app, rows, multi=False):
    table = DataTable("n04_test", [Col("item_id", "Item ID", "id"), Col("suffix", "Modifier"),
                                   Col("name", "Name"), Col("price", "Price", "money")])
    if multi:
        table.set_multi(True)
    table.resize(500, 200)
    table.show()
    table.set_rows(rows, context=CTX)
    pump()
    return table


def _rows(n, bump=0):
    return [{"item_id": 1000 + i, "suffix": "", "name": f"Item {i:03d}",
             "price": (i * 7 + bump) % 101 * 100} for i in range(n)]


def test_table_refresh_keeps_selection_scroll_and_sort(app):
    table = _table(app, _rows(200))
    # sort by price, descending (header click)
    table.view.sortByColumn(3, Qt.DescendingOrder)
    target = table.rows()[120]
    table.select(lambda r: r["item_id"] == target["item_id"])
    bar = table.view.verticalScrollBar()
    bar.setValue(bar.value() + 3 * 26)   # the player scrolled away from the row
    pump()
    top = table.rows()[table.view.rowAt(0)]["item_id"]
    assert bar.value() > 0
    # the refresh: same items, new prices (a download), in another order
    fresh = list(reversed(_rows(200, bump=3)))
    table.set_rows(fresh, context=CTX)
    pump()
    assert table.current() is not None and table.current()["item_id"] == target["item_id"]
    assert table.rows()[table.view.rowAt(0)]["item_id"] == top    # the same row at the top
    prices = [r["price"] for r in table.rows()]
    assert prices == sorted(prices, reverse=True)          # the sort is kept
    header = table.view.horizontalHeader()
    assert header.sortIndicatorSection() == 3 and header.sortIndicatorOrder() == Qt.DescendingOrder
    # a filter: the top row is gone, the current row is still there and shown
    table.set_rows([r for r in fresh if r["item_id"] == target["item_id"]
                    or (r["item_id"] != top and r["price"] < 3000)], context=CTX)
    pump()
    index = table.view.currentIndex()
    assert table.current()["item_id"] == target["item_id"]
    assert table.view.viewport().rect().intersects(table.view.visualRect(index))
    # the row is gone: nothing selected (never another row)
    table.set_rows([r for r in fresh if r["item_id"] != target["item_id"]], context=CTX)
    assert table.current() is None and not table.selected()


def test_table_refresh_keeps_a_multi_selection_and_ticks(app):
    table = _table(app, _rows(30), multi=True)
    picked = {1003, 1010, 1011}
    sel = table.view.selectionModel()
    from PySide6.QtCore import QItemSelectionModel
    for i, r in enumerate(table.rows()):
        if r["item_id"] in picked:
            sel.select(table.model.index(i, 0),
                       QItemSelectionModel.Select | QItemSelectionModel.Rows)
    assert {r["item_id"] for r in table.selected()} == picked
    table.set_rows(_rows(30, bump=5), context=CTX)
    assert {r["item_id"] for r in table.selected()} == picked


def test_table_rows_without_a_unique_key_are_not_guessed(app):
    """Two rows with the same identity (two auctions of one item): the
    selection is dropped rather than moved to the other one."""
    rows = [{"item_id": 7, "suffix": "", "name": "A", "price": 100},
            {"item_id": 7, "suffix": "", "name": "A", "price": 200}]
    table = _table(app, rows)
    table.select(lambda r: r["price"] == 200)
    table.set_rows([dict(r, price=r["price"] + 1) for r in rows], context=CTX)
    assert table.current() is None


def test_watchlist_and_sell_queue_keep_the_row_over_a_download(window):
    shared = window.shared
    for item in (2589, 4306, 8838):
        shared.store.add(item, "")
    window.go("buy/watchlist")
    settle(window)
    page = window.pages["watchlist"]
    assert len(page.table.rows()) >= 3
    page.table.select(lambda r: r["item_id"] == 4306)
    background_refresh(window)
    assert page.table.current()["item_id"] == 4306
    # the sell queue (Remove selected acts on the selection)
    for item in (2589, 4306, 8838):
        shared.queue_to_sell(item, "", market=shared.ctx.market)
    end = time.time() + 5
    while len(shared.data.sell_queue()) < 3 and time.time() < end:
        pump()
    window.go("sell/queue")
    settle(window)
    q = window.pages["sellqueue"]
    from PySide6.QtCore import QItemSelectionModel
    for i, r in enumerate(q.table.rows()):
        if r["item_id"] in (2589, 8838):
            q.table.view.selectionModel().select(
                q.table.model.index(i, 0), QItemSelectionModel.Select | QItemSelectionModel.Rows)
    background_refresh(window)
    assert {r["item_id"] for r in q.table.selected()} == {2589, 8838}


def test_budget_picker_selection_survives_a_download(window):
    """Specialist E-06: the player picks rows for "Add selected to the buy
    list", a download arrives, the selection must not change."""
    window.go("opportunities")
    settle(window)
    opp = window.pages["opportunities"]
    rows = [{"item_id": 2589, "suffix": "", "name": "Linen Cloth", "flip_ok": 1,
             "flip_units": 10, "flip_cost": 50 * G, "flip_max_buy": 5 * G,
             "flip_resell": 8 * G, "flip_profit": 20 * G, "flip_prob": 0.9,
             "flip_exit_h": 3.0, "grade": "A"},
            {"item_id": 4306, "suffix": "", "name": "Silk Cloth", "flip_ok": 1,
             "flip_units": 4, "flip_cost": 80 * G, "flip_max_buy": 20 * G,
             "flip_resell": 30 * G, "flip_profit": 25 * G, "flip_prob": 0.8,
             "flip_exit_h": 12.0, "grade": "A"}]
    opp._load = lambda _p: (rows, [], [], window.shared.data.flip_results(
        window.shared.ctx.market))
    opp.refresh()
    settle(window)
    opp.budget.setValue(200)
    assert len(opp.picks.rows()) == 2
    opp.picks.select(lambda r: r["item_id"] == 4306)
    opp.table.select(lambda r: r["item_id"] == 2589)
    budget_before = window.shared.prefs["flip_budget"]
    exports = len(window.exports)
    background_refresh(window)
    assert [r["item_id"] for r in opp.picked_rows()] == [4306]
    assert opp.table.current()["item_id"] == 2589
    # the refresh wrote nothing
    assert window.shared.prefs["flip_budget"] == budget_before
    assert len(window.exports) == exports


def test_buy_list_ticks_survive_a_refresh(window):
    shared = window.shared
    region, market = shared.data.region, shared.ctx.market
    for item in (900001, 900002, 900003):
        shared.store.add_shopping(region, market, item, "", 100, 1, 200)
    window.go("portfolio")
    settle(window)
    page = window.pages["portfolio"]
    table = page.shopping
    for i, r in enumerate(table.rows()):
        if r["item_id"] == 900002:
            table.model.setData(table.model.index(i, 0), Qt.Checked, Qt.CheckStateRole)
    assert "(1)" in page.shop_buttons["selected"].text()
    background_refresh(window)
    assert [r["item_id"] for r in table.checked()] == [900002]
    assert "(1)" in page.shop_buttons["selected"].text()


# -- Settings ----------------------------------------------------------------------------
def _settings(window, view=1):
    window.go("settings")
    page = window.pages["settings"]
    page.set_view(view)
    pump()
    return page


def test_settings_unsaved_edits_survive_every_refresh_path(window):
    """Specialist E-05: SettingsPage.refresh wrote config.json over the form
    (data_changed, coming back to a dirty page, backup_done, F5)."""
    page = _settings(window)
    f = page.fields
    type_into(f["client_id"], "my-new-client")
    type_into(f["interval_minutes"], "45")
    f["only_my_house"].setChecked(False)
    flip = next(t for t in page.analysis_tabs if t.group == "flip")
    flip.editors["flip_z"].setValue(3.3)
    # 1. a download while Settings is shown
    background_refresh(window)
    # 2. away and back after a download (the page is dirty)
    window.go("home")
    background_refresh(window)
    window.go("settings")
    settle(window)
    # 3. the backup timer refreshes Settings even when hidden (app.py backup_done)
    page.refresh()
    window.refresh_all()   # 4. F5
    settle(window)
    assert f["client_id"].text() == "my-new-client"
    assert f["interval_minutes"].value() == 45
    assert not f["only_my_house"].isChecked()
    assert abs(flip.editors["flip_z"].value() - 3.3) < 1e-9
    # nothing was saved by itself ...
    assert window.saved == []
    # ... until Save
    assert page.save()
    saved = window.saved[-1]
    assert saved.client_id == "my-new-client" and saved.interval_minutes == 45
    assert saved.only_my_house is False
    # saved: the form follows config.json again
    window.cfg_state["cfg"] = dataclasses.replace(saved, client_id="changed-later")
    background_refresh(window)
    assert f["client_id"].text() == "changed-later"


def test_settings_undo_reload_import_and_setup_still_discard(window):
    page = _settings(window)
    f = page.fields
    type_into(f["client_id"], "draft")
    page.undo()
    assert f["client_id"].text() == "id"
    type_into(f["client_id"], "draft")
    window.shared.actions["reload"] = lambda: None
    page.reload_form()            # "Reload config.json" / Import settings / setup
    assert f["client_id"].text() == "id"
    assert window.saved == []


def test_settings_changed_outside_offers_reload_or_keep_mine(window):
    page = _settings(window)
    f = page.fields
    type_into(f["locale"], "de_DE")
    assert page.outside.isHidden()
    # config.json changes under the draft (another window saved it)
    window.cfg_state["cfg"] = dataclasses.replace(window.cfg_state["cfg"], locale="fr_FR")
    background_refresh(window)
    assert f["locale"].text() == "de_DE"            # the player's value is kept ...
    assert not page.outside.isHidden()              # ... and the page says so
    assert "Language of item names" in page.outside.text.text()
    page.outside_keep.click()
    assert page.outside.isHidden() and f["locale"].text() == "de_DE"
    background_refresh(window)                      # not asked again for the same value
    assert page.outside.isHidden()
    window.cfg_state["cfg"] = dataclasses.replace(window.cfg_state["cfg"], locale="it_IT")
    background_refresh(window)
    assert not page.outside.isHidden()
    page.outside.button.click()                     # Reload
    assert f["locale"].text() == "it_IT" and page.outside.isHidden()
    assert window.saved == []


def test_settings_simple_budget_typing_is_not_overwritten(window):
    """Correction 2 (prototype v2.3.1): what is typed in the budget box must
    not go back to the stored value when the data refreshes. The budget keeps
    its own write path: the gold box writes as you type (12g 34s pasted or
    typed), the silver and copper boxes when they are left (or Enter); the
    refresh itself never writes."""
    page = _settings(window, view=0)
    simple = page.simple
    window.shared.prefs["flip_budget"] = 0
    exports = len(window.exports)
    type_into(simple.budget.g, "5")
    pump()
    assert window.shared.prefs["flip_budget"] == 5 * G      # unchanged write path
    assert len(window.exports) == exports + 1
    silver = simple.budget.s
    type_into(silver, "50")
    for _ in range(3):
        background_refresh(window)
    assert silver.lineEdit().text().startswith("50")
    assert simple.budget.g.value() == 5
    assert window.shared.prefs["flip_budget"] == 5 * G      # not written by the refresh
    assert len(window.exports) == exports + 1
    QTest.keyClick(silver.lineEdit(), Qt.Key_Return)        # the player confirms
    pump()
    assert window.shared.prefs["flip_budget"] == 5 * G + 50 * 100
    assert len(window.exports) == exports + 2


def test_settings_simple_view_edit_survives_a_refresh(window):
    page = _settings(window, view=0)
    simple = page.simple
    type_into(simple.target, "91")
    background_refresh(window)
    assert simple.target.value() == 91
    assert abs(page.form_value("sell_target") - 0.91) < 1e-9
    assert window.saved == []


def test_opportunities_budget_typing_is_not_overwritten(window):
    window.go("opportunities")
    settle(window)
    opp = window.pages["opportunities"]
    before = window.shared.prefs["flip_budget"]
    type_into(opp.budget, "250")
    background_refresh(window)
    assert opp.budget.lineEdit().text().startswith("250")
    assert window.shared.prefs["flip_budget"] == before     # written only on Enter
    QTest.keyClick(opp.budget.lineEdit(), Qt.Key_Return)
    pump()
    assert window.shared.prefs["flip_budget"] == 250 * G


# -- the item sheet simulator ----------------------------------------------------------
def test_item_sheet_try_price_survives_a_download(window, monkeypatch):
    from auction_forever import wowhead
    monkeypatch.setattr(wowhead, "fetch_name", lambda _i: None)   # no network
    window.show_item(2589, tab="assistant")
    settle(window)
    page = window.pages["item"]
    assert page.assist_table.rows()
    start = page.try_price.value()
    type_into(page.try_price.g, "77")
    QTest.keyClick(page.try_price.g.lineEdit(), Qt.Key_Return)
    pump()
    typed = page.try_price.value()
    assert typed != start and typed // G == 77
    text = page.try_text.text()
    background_refresh(window)
    assert page.try_price.value() == typed and page.try_text.text() == text
    # the analysis tab: My price / units typed are kept too
    page.show_tab("analysis")
    settle(window)
    ana = page.analysis
    assert ana.result is not None and ana.result.model is not None
    type_into(ana.my_qty, "7")
    type_into(ana.my_price.g, "66")
    pump()
    live = ana.live.text()
    background_refresh(window)
    assert ana.my_qty.value() == 7 and ana.my_price.value() // G == 66
    assert ana.live.text() == live
    # the item opened again starts from the recommended price, as before
    window.show_item(2589, tab="assistant")
    settle(window)
    assert page.try_price.value() == start


# -- the real dialogs ------------------------------------------------------------------
def _open_modeless(dialog: QDialog):
    dialog.setModal(False)
    dialog.show()
    pump()
    return dialog


def test_trade_and_alert_dialogs_keep_what_is_typed(window):
    """The dialogs own their fields: a refresh behind them must not reset
    them, and the row they act on stays the one they were opened for."""
    from auction_forever.gui.page_item import AlertDialog
    from auction_forever.gui.page_portfolio import TradeDialog

    window.go("buy/watchlist")
    window.shared.store.add(2589, "")
    settle(window)
    trade = _open_modeless(TradeDialog(window, "Add to the buy list", "Linen Cloth", 3, 5 * G,
                                       8 * G, "shopping"))
    alert = _open_modeless(AlertDialog(window, "Linen Cloth", None, None))
    type_into(trade.units, "12")
    type_into(trade.price.g, "6")
    type_into(alert.below, "15")
    type_into(alert.price.g, "4")
    background_refresh(window)
    assert trade.units.lineEdit().text().startswith("12")
    assert trade.price.g.lineEdit().text().startswith("6")
    assert alert.below.lineEdit().text().startswith("15")
    assert alert.price.g.lineEdit().text().startswith("4")
    trade.close()
    alert.close()


def test_a_refresh_never_saves_or_exports_a_kept_value(window):
    page = _settings(window)
    type_into(page.fields["client_id"], "kept")
    page.simple.budget.g.setFocus()
    exports = len(window.exports)
    for _ in range(3):
        background_refresh(window)
        window.refresh_all()
        settle(window)
    assert window.saved == [] and len(window.exports) == exports


def test_draft_guard_keeps_uncommitted_spin_box_text(app):
    """DraftGuard (N-03) only saw committed spin box values: a box with
    keyboard tracking off (the budget boxes) lost what was being typed."""
    from PySide6.QtWidgets import QSpinBox, QVBoxLayout

    from auction_forever.gui.ui import DraftGuard

    form = QWidget()
    QVBoxLayout(form)
    box = QSpinBox(objectName="gold", maximum=1000)
    box.setKeyboardTracking(False)
    form.layout().addWidget(box)
    form.show()
    committed = []
    box.valueChanged.connect(committed.append)
    guard = DraftGuard(form)
    type_into(box, "5")
    with guard.refreshing():
        box.setValue(0)
    assert box.lineEdit().text() == "5" and committed == [] and box.value() == 0
    QTest.keyClick(box.lineEdit(), Qt.Key_Return)
    assert committed == [5]
    with guard.refreshing():
        box.setValue(0)
    assert box.value() == 5   # committed and not saved: a draft


# -- review 1 of PR #172 (each test failed on f2835fd) ------------------------------------
def test_a_selection_never_crosses_a_market_switch(window):
    """P0-1: the same item in another market is another row: the picks
    selected for "Add selected to the buy list" are dropped, never moved."""
    window.go("opportunities")
    settle(window)
    opp = window.pages["opportunities"]
    rows = [{"item_id": 4306, "suffix": "", "name": "Silk Cloth", "flip_ok": 1,
             "flip_units": 4, "flip_cost": 80 * G, "flip_max_buy": 20 * G,
             "flip_resell": 30 * G, "flip_profit": 25 * G, "flip_prob": 0.8,
             "flip_exit_h": 12.0, "grade": "A"}]
    opp._load = lambda _p: ([dict(r) for r in rows], [], [], window.shared.data.flip_results(
        window.shared.ctx.market))
    opp.refresh()
    settle(window)
    opp.budget.setValue(200)
    opp.picks.select(lambda r: r["item_id"] == 4306)
    opp.table.select(lambda r: r["item_id"] == 4306)
    assert [r["item_id"] for r in opp.picked_rows()] == [4306]
    other = "pve_horde" if window.shared.ctx.market != "pve_horde" else "pve_alliance"
    window.shared.set_context(other)
    settle(window)
    pump()
    assert window.shared.ctx.market == other and opp.picks.rows()
    assert opp.picked_rows() == [] and opp.picks.selected() == []
    assert opp.table.selected() == []


def test_a_table_keeps_nothing_across_contexts(app):
    """P0-1, generic: the selection and the ticks are kept only when the
    caller passes the same context; without one, nothing (as before N-04)."""
    table = DataTable("n04_ctx", [Col("checked", "", "check"), Col("item_id", "Item ID", "id"),
                                  Col("name", "Name")])
    table.set_multi(True)
    table.show()
    rows = lambda: [{"checked": False, "item_id": i, "name": f"Item {i}"} for i in range(5)]  # noqa: E731
    table.set_rows(rows(), context="pve_alliance")
    table.select(lambda r: r["item_id"] == 3)
    table.model.setData(table.model.index(1, 0), Qt.Checked, Qt.CheckStateRole)
    table.set_rows(rows(), context="pve_alliance")
    assert [r["item_id"] for r in table.selected()] == [3]
    assert [r["item_id"] for r in table.checked()] == [1]
    table.set_rows(rows(), context="pve_horde")          # another market
    assert table.selected() == [] and table.checked() == []
    table.select(lambda r: r["item_id"] == 3)
    table.set_rows(rows())                               # no context: nothing kept
    assert table.selected() == []


def test_rows_not_unique_before_the_refresh_are_not_guessed(app):
    """P1-1: two rows shared an identity before the refresh; the one selected
    (or ticked) is gone: the survivor is neither selected nor ticked."""
    rows = [{"item_id": 1, "name": "A-buyEU"}, {"item_id": 1, "name": "A-buyUS"},
            {"item_id": 2, "name": "B"}]
    table = DataTable("n04_dup", [Col("item_id", "Item ID", "id"), Col("name", "Name")])
    table.show()
    table.set_rows(rows, context=CTX)
    table.select(lambda r: r["name"] == "A-buyUS")
    table.set_rows([rows[0], rows[2]], context=CTX)
    assert table.selected() == []
    ticks = DataTable("n04_dup_ticks", [Col("checked", "", "check"), Col("key", "Key"),
                                        Col("item_id", "Item ID", "id")])
    ticks.show()
    old = [{"checked": False, "key": "x1", "item_id": 7},
           {"checked": True, "key": "x2", "item_id": 7}]
    ticks.set_rows(old, context=CTX)
    ticks.set_rows([{"checked": False, "key": "x1", "item_id": 7}], context=CTX)
    assert ticks.checked() == []


def test_a_deselected_current_row_is_not_selected_by_a_refresh(app):
    """P2-2: selection {a}, current b (Ctrl+click took it out); a is gone
    after the refresh: nothing is selected ("Remove selected" removes nothing)."""
    from PySide6.QtCore import QItemSelectionModel
    table = _table(app, _rows(5), multi=True)
    sel = table.view.selectionModel()
    sel.select(table.model.index(0, 0), QItemSelectionModel.ClearAndSelect | QItemSelectionModel.Rows)
    sel.setCurrentIndex(table.model.index(2, 0), QItemSelectionModel.NoUpdate)
    a, b = table.rows()[0]["item_id"], table.rows()[2]["item_id"]
    assert [r["item_id"] for r in table.selected()] == [a] and table.current()["item_id"] == b
    table.set_rows([r for r in _rows(5) if r["item_id"] != a], context=CTX)
    assert table.selected() == []
    # with a still there: exactly {a} again, b not selected
    table.set_rows(_rows(5), context=CTX)
    sel.select(table.model.index(0, 0), QItemSelectionModel.ClearAndSelect | QItemSelectionModel.Rows)
    sel.setCurrentIndex(table.model.index(2, 0), QItemSelectionModel.NoUpdate)
    table.set_rows(_rows(5, bump=1), context=CTX)
    assert [r["item_id"] for r in table.selected()] == [a]


def test_reconfigure_save_never_saves_another_unsaved_setting(window):
    """P1-2 (the reviewer's client_id probe): a value typed in Settings and
    kept over a refresh is not saved by the Reconfigure window's Save; it
    stays in the form, not saved."""
    from auction_forever import reconfigure
    from auction_forever.gui.reconfigure_window import ReconfigureWindow
    page = _settings(window)
    f = page.fields
    type_into(f["client_id"], "typed-not-saved")
    background_refresh(window)
    assert f["client_id"].text() == "typed-not-saved"
    assert "settings" not in window.dirty
    plan = reconfigure.Plan("n04", "N-04", "orange", "", "", "",
                            changes=[reconfigure.Change("flip_z", 3.5, "test")])
    win = ReconfigureWindow(window.pages["checks"], "n04", plan)
    win.put(plan.changes)
    win.save()
    pump()
    saved = window.saved[-1]
    assert saved.client_id == "id"                       # never the other draft
    assert abs(saved.analysis["flip_z"] - 3.5) < 1e-9    # this window's value is saved
    assert f["client_id"].text() == "typed-not-saved"    # still shown, not saved
    assert page.draft_guard.drafts
    background_refresh(window)
    assert f["client_id"].text() == "typed-not-saved" and len(window.saved) == 1
    win.close()


def test_an_unsaved_export_folder_does_not_survive_a_refresh(window):
    """P2-1: the exports read the Data / AddOns folders from the form, so an
    unsaved folder is not kept over a refresh (as before N-04): a download
    shows the saved folder again."""
    page = _settings(window)
    f = page.fields
    saved_data = f["broker_data_path"].text()
    saved_addons = f["wow_addons_path"].text()
    type_into(f["broker_data_path"], "/tmp/not-saved-data")
    type_into(f["wow_addons_path"], "/tmp/not-saved-addons")
    type_into(f["locale"], "de_DE")                      # other fields are still kept
    background_refresh(window)
    assert f["broker_data_path"].text() == saved_data
    assert f["wow_addons_path"].text() == saved_addons
    assert f["locale"].text() == "de_DE"
    assert window.saved == []


def test_a_combo_draft_is_put_back_by_its_choice_not_its_position(app):
    """P3-1: "House 12" chosen; the refresh lists the houses again with a new
    one first and "House 12" renamed: the draft is still House 12."""
    from PySide6.QtWidgets import QComboBox, QVBoxLayout
    from auction_forever.gui.ui.draft import DraftGuard
    form = QWidget()
    QVBoxLayout(form)
    combo = QComboBox(objectName="house")
    form.layout().addWidget(combo)

    def fill(entries):
        combo.clear()
        for text, data in entries:
            combo.addItem(text, data)
        combo.setCurrentIndex(0)

    guard = DraftGuard(form)
    with guard.refreshing():
        fill([("House 10", 10), ("House 11", 11), ("House 12", 12)])
    combo.setCurrentIndex(2)                             # the player: House 12
    with guard.refreshing():
        fill([("House 9", 9), ("House 10", 10), ("House 11", 11), ("House 12 (renamed)", 12)])
    assert combo.currentData() == 12
    with guard.refreshing():                             # House 12 is gone: not guessed
        fill([("House 10", 10), ("House 11", 11), ("House 13", 13)])
    assert combo.currentData() == 10 and not guard.drafts


def test_a_field_typed_back_to_its_stored_value_is_not_a_draft(app):
    """P3-2: typed "xx" then the stored "en_US" again: not a draft, so a
    change of the stored value is shown (no "Changed outside" notice)."""
    from PySide6.QtWidgets import QLineEdit, QVBoxLayout
    from auction_forever.gui.ui.draft import DraftGuard
    form = QWidget()
    QVBoxLayout(form)
    edit = QLineEdit(objectName="locale")
    form.layout().addWidget(edit)
    guard = DraftGuard(form)
    with guard.refreshing():
        edit.setText("en_US")
    edit.setText("xx")
    assert guard.drafts
    edit.setText("en_US")
    assert not guard.drafts
    with guard.refreshing():
        edit.setText("fr_FR")
    assert edit.text() == "fr_FR" and not guard.conflicts


# -- merge of N-03 review 2 (rows matched by position) ---------------------------------
def test_put_back_drafts_and_spin_box_typing_follow_the_row_rules(app):
    """A draft put back after a partial save survives the next refresh; typing in an
    spin box row matched by position is dropped (never moved) when a row is added on top."""
    from PySide6.QtWidgets import QLineEdit, QSpinBox, QVBoxLayout

    from auction_forever.gui.ui import DraftGuard

    form = QWidget(objectName="Rows")
    QVBoxLayout(form)
    form.show()

    def build(n):
        for child in form.findChildren(QWidget, options=Qt.FindDirectChildrenOnly):
            child.setParent(None)
            child.deleteLater()
        reason = QLineEdit(objectName="reason")
        form.layout().addWidget(reason)
        boxes = []
        for _ in range(n):
            b = QSpinBox(objectName="price", maximum=1000)
            b.setKeyboardTracking(False)
            form.layout().addWidget(b)
            boxes.append(b)
        return reason, boxes

    guard = DraftGuard(form)
    with guard.refreshing():
        reason, boxes = build(2)
    reason.setText("mine")
    saved = dict(guard.drafts)
    guard.clean()
    with guard.refreshing():
        reason, boxes = build(2)
    guard.put_back(saved)
    with guard.refreshing():
        reason, boxes = build(2)
    assert reason.text() == "mine"
    type_into(boxes[0], "5")
    with guard.refreshing():
        reason, boxes = build(3)          # a row added on top of the edited one
    assert all("5" not in b.lineEdit().text() and b.value() == 0 for b in boxes)
    assert guard._typing == {}


# -- review 2 of PR #172 ------------------------------------------------------------------
def _opportunities_with_picks(window):
    window.go("opportunities")
    settle(window)
    opp = window.pages["opportunities"]
    rows = [{"item_id": 4306, "suffix": "", "name": "Silk Cloth", "flip_ok": 1,
             "flip_units": 4, "flip_cost": 80 * G, "flip_max_buy": 20 * G,
             "flip_resell": 30 * G, "flip_profit": 25 * G, "flip_prob": 0.8,
             "flip_exit_h": 12.0, "grade": "A"}]
    opp._load = lambda _p: ([dict(r) for r in rows], [], [], window.shared.data.flip_results(
        window.shared.ctx.market))
    opp.refresh()
    settle(window)
    opp.budget.setValue(200)
    opp.picks.select(lambda r: r["item_id"] == 4306)
    opp.table.select(lambda r: r["item_id"] == 4306)
    return opp


def test_a_selection_never_crosses_a_region_change(window):
    """Review 2 P1-1: the market keys are the same in EU and US, so a region
    saved in Settings (applied live) makes every row another one: the picks
    and the Flips selection are dropped, never moved to the other region."""
    opp = _opportunities_with_picks(window)
    # the same region: a background refresh keeps the selection
    background_refresh(window)
    opp.refresh()
    settle(window)
    assert [r["item_id"] for r in opp.picked_rows()] == [4306]
    window.shared.data.region = "us"
    opp.refresh()
    settle(window)
    assert opp.picks.rows()
    assert opp.picked_rows() == [] and opp.picks.selected() == []
    assert opp.table.selected() == []


def test_the_sell_queue_selection_never_crosses_a_region_change(window):
    """Review 2 P1-1: Silk queued in EU and US for the same market; Silk
    selected in EU; the region changes: "Remove selected" removes nothing."""
    data, store = window.shared.data, window.shared.store
    market = window.shared.ctx.market
    for region in ("eu", "us"):
        store.add_to_sell_queue(region, market, 4306)
    data.region = "eu"
    window.go("sellqueue")
    settle(window)
    sq = window.pages["sellqueue"]
    sq.refresh()
    sq.table.select(lambda r: r["item_id"] == 4306)
    sq.refresh()                                         # same region: kept
    assert [r["item_id"] for r in sq.table.selected()] == [4306]
    data.region = "us"
    sq.refresh()
    assert [r["item_id"] for r in sq.table.rows()] == [4306]
    assert sq.table.selected() == []


def test_table_context_is_what_the_rows_were_read_for(window):
    """Review 2 P3-3: the region and market of a context are those the load
    read, not those of the moment the result is shown."""
    page = window.pages["portfolio"]
    assert page.table_context() is None                  # nothing read yet: nothing kept
    window.go("portfolio")
    settle(window)
    page.refresh()
    window.shared.data.region = "us"                     # changed while it reads
    settle(window)
    pump()
    market = window.shared.ctx.market
    assert page.table_context() == ("eu", market)
    assert page.table_context(channel=None) == ("us", market)
    assert page.shopping._context == ("eu", None)        # every market: the region only
    assert page.holdings._context[:2] == ("eu", market)


def test_the_item_sheet_tables_keep_their_selection_over_a_refresh(window):
    """Review 2 P3-1: the item sheet loads in its own channel, so its tables
    have a context and keep the selection of the order book over a refresh."""
    window.show_item(2589)
    page = window.pages["item"]
    settle(window)
    page.show_tab("book")
    assert page.loaded_params("item") is not None
    page.book_table.select(lambda r: r["auction_id"] == 5)
    page.refresh()
    settle(window)
    page.show_tab("book")
    assert [r["auction_id"] for r in page.book_table.selected()] == [5]


def _reconfigure(window):
    from auction_forever import reconfigure
    from auction_forever.gui.reconfigure_window import ReconfigureWindow
    plan = reconfigure.Plan("n04", "N-04", "orange", "", "", "",
                            changes=[reconfigure.Change("flip_z", 3.5, "test")])
    return ReconfigureWindow(window.pages["checks"], "n04", plan), plan


def test_reconfigure_save_keeps_other_drafts_when_settings_is_out_of_date(window):
    """Review 2 P2-1 (the reviewer's sequence): client_id typed, "Put in
    Settings", go to Checks, a download makes Settings out of date, Save in
    the Reconfigure window: client_id is not saved and is still a draft."""
    page = _settings(window)
    f = page.fields
    type_into(f["client_id"], "dirty-draft")
    win, plan = _reconfigure(window)
    win.put(plan.changes)
    window.go("checks")
    settle(window)
    background_refresh(window)
    assert "settings" in window.dirty
    win.save()
    pump()
    saved = window.saved[-1]
    assert saved.client_id == "id"
    assert abs(saved.analysis["flip_z"] - 3.5) < 1e-9
    assert f["client_id"].text() == "dirty-draft"
    assert page.draft_guard.drafts
    win.close()


def test_reconfigure_save_keeps_a_changed_outside_notice(window):
    """Review 2 P3-2: client_id typed, then changed in config.json: the
    "Changed outside" notice shows; a Reconfigure Save keeps the draft and
    its notice (a later Save settings must not overwrite it without asking)."""
    page = _settings(window)
    f = page.fields
    type_into(f["client_id"], "mine")
    window.cfg_state["cfg"] = dataclasses.replace(window.cfg_state["cfg"], client_id="outside")
    background_refresh(window)
    key = page.draft_guard.key_of(f["client_id"])
    assert page.draft_guard.conflicts.get(key) == "outside"
    win, plan = _reconfigure(window)
    win.put(plan.changes)
    win.save()
    pump()
    assert window.saved[-1].client_id == "outside"
    assert f["client_id"].text() == "mine"
    assert page.draft_guard.conflicts.get(key) == "outside"
    assert not page.outside.isHidden()
    win.close()
