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
save or export by a refresh). Offscreen, fictitious data only."""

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
def _table(app, rows, multi=False):
    table = DataTable("n04_test", [Col("item_id", "Item ID", "id"), Col("suffix", "Modifier"),
                                   Col("name", "Name"), Col("price", "Price", "money")])
    if multi:
        table.set_multi(True)
    table.resize(500, 200)
    table.show()
    table.set_rows(rows)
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
    table.set_rows(fresh)
    pump()
    assert table.current() is not None and table.current()["item_id"] == target["item_id"]
    assert table.rows()[table.view.rowAt(0)]["item_id"] == top    # the same row at the top
    prices = [r["price"] for r in table.rows()]
    assert prices == sorted(prices, reverse=True)          # the sort is kept
    header = table.view.horizontalHeader()
    assert header.sortIndicatorSection() == 3 and header.sortIndicatorOrder() == Qt.DescendingOrder
    # a filter: the top row is gone, the current row is still there and shown
    table.set_rows([r for r in fresh if r["item_id"] == target["item_id"]
                    or (r["item_id"] != top and r["price"] < 3000)])
    pump()
    index = table.view.currentIndex()
    assert table.current()["item_id"] == target["item_id"]
    assert table.view.viewport().rect().intersects(table.view.visualRect(index))
    # the row is gone: nothing selected (never another row)
    table.set_rows([r for r in fresh if r["item_id"] != target["item_id"]])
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
    table.set_rows(_rows(30, bump=5))
    assert {r["item_id"] for r in table.selected()} == picked


def test_table_rows_without_a_unique_key_are_not_guessed(app):
    """Two rows with the same identity (two auctions of one item): the
    selection is dropped rather than moved to the other one."""
    rows = [{"item_id": 7, "suffix": "", "name": "A", "price": 100},
            {"item_id": 7, "suffix": "", "name": "A", "price": 200}]
    table = _table(app, rows)
    table.select(lambda r: r["price"] == 200)
    table.set_rows([dict(r, price=r["price"] + 1) for r in rows])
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
