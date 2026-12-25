"""ECO-F8: "Record a purchase" records the purchase for an auction house the
user sees and can change in the dialog, never silently for the one the window
shows (audit docs/audit/eco-addpicks/AUDIT_STALE_CONTEXT.md, F8: a holding of
another market was recorded as bought in the window's market).

PO rules (24-12): the acquisition market is explicit and editable; region and
market are always shown; unequivocal evidence is the default, a hint (the
market of the characters holding the item, or of the prices shown) is only a
labelled suggestion, and with nothing known an explicit choice is required. A
context change while the dialog is open never moves the write, and an older
Holdings pick never replaces the item picked in Profit by item.

Fictitious data only (temp dirs). The dialog is driven through a fake exec."""

from __future__ import annotations

import os
import time
from datetime import timedelta
from types import SimpleNamespace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)

from PySide6.QtWidgets import QApplication, QDialog  # noqa: E402

from auction_forever import dbfiles  # noqa: E402
from auction_forever.config import Config  # noqa: E402
from auction_forever.downloader import House  # noqa: E402
from auction_forever.gui import page_portfolio  # noqa: E402
from auction_forever.gui.core import Shared  # noqa: E402
from auction_forever.gui.main_window import MainWindow  # noqa: E402
from auction_forever.history import HistoryDB  # noqa: E402
from auction_forever.prefs import Prefs  # noqa: E402
from test_history import T0, a  # noqa: E402
from test_market import make_db  # noqa: E402
from qt_cleanup import delete_window  # noqa: E402

A, B = "pve_alliance", "pve_horde"
HORDE = House(120, "Horde Auction House", "horde", 2)
NOW = int(time.time())


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def fake_db(tmp_path):
    """make_db (PvE Alliance) plus a PvE Horde house, holdings and one sale."""
    data = make_db(tmp_path)
    db = HistoryDB(tmp_path / "history.db")
    db.record("eu", HORDE, [a(11, 2589, 3, "LONG", buyout=1500)],
              T0 + timedelta(hours=2), "lm3")
    db.refresh_latest_totals()
    db.unify_factions()
    db.compute_kpis()
    db.close()
    return data


def seed(db_path):
    """Holdings and one sale (their tables are made when the app opens the DB)."""
    conn = dbfiles.connect(db_path)
    with conn:
        # Linen: two characters, both in PvE Alliance (one market: sell_market)
        # Silk: one character in each market (no single market)
        for char, market, item, n in (("Ann", A, 2589, 5), ("Bob", A, 2589, 2),
                                      ("Ann", A, 4306, 3), ("Cid", B, 4306, 4)):
            conn.execute("INSERT INTO my_inventory (region, character, realm, market, item_id,"
                         " suffix, name, location, count, updated_at) VALUES"
                         " ('eu', ?, 'Realm', ?, ?, '', NULL, 'bags', ?, ?)",
                         (char, market, item, n, NOW))
        # a sale of Silk in the period: Profit by item has a row for it
        conn.execute("INSERT INTO my_auction_results (region, character, mail_key,"
                     " received_at, outcome, item_id, item_name, quantity, unit_price, gross,"
                     " cut, deposit, net, imported_at) VALUES ('eu', 'Ann', 'm1', ?, 'sold',"
                     " 4306, 'Silk Cloth', 2, 3000, 6000, 300, 0, 5700, ?)", (NOW - 3600, NOW))
    conn.close()


@pytest.fixture
def env(app, tmp_path, monkeypatch):
    data = fake_db(tmp_path)
    addons = tmp_path / "_forever_" / "Interface" / "AddOns"
    addons.mkdir(parents=True)
    prefs = Prefs(tmp_path / "prefs.json")
    prefs["market"] = B                 # the window shows PvE Horde
    shared = Shared(data.db_path, prefs)
    seed(data.db_path)
    cfg = Config(client_id="id", client_secret="secret", wow_addons_path=str(addons))
    shared.actions.update({"config": lambda: cfg, "save_config": lambda c: "",
                           "interval": lambda: 15, "progress": lambda: None})
    w = MainWindow(shared)
    pf = w.pages["portfolio"]
    w.go("portfolio")
    wait(lambda: pf.loading.isHidden())
    # the dialog: `script` runs on it in place of the user, then it is accepted
    opened: list = []
    status: list = []
    shared.status.connect(status.append)
    env = SimpleNamespace(window=w, shared=shared, pf=pf, db=data.db_path, opened=opened,
                          script=None, status=status,
                          folder=addons / "PriceBrokerForever_Data")

    def exec_(dialog):
        opened.append(dialog)
        if env.script is not None:
            if env.script(dialog) is False:
                return QDialog.Rejected
        dialog.accept()
        return dialog.result()
    monkeypatch.setattr(page_portfolio.TradeDialog, "exec", exec_)
    yield env
    delete_window(w)   # now, not at the end of the run (qt_cleanup)


def wait(cond, timeout=10.0, fail=True):
    end = time.time() + timeout
    while time.time() < end:
        QApplication.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    if fail:
        raise AssertionError("timed out")
    return False


def loaded(env):
    wait(lambda: env.pf.loading.isHidden())


def purchases(env) -> list[tuple]:
    conn = dbfiles.connect_ro(env.db)
    try:
        return sorted(tuple(r) for r in conn.execute(
            "SELECT region, market, item_id, suffix, quantity, unit_price, paper, source"
            " FROM my_buys").fetchall())
    finally:
        conn.close()


def holding(env, item_id):
    return next(r for r in env.pf.holdings.rows() if r["item_id"] == item_id)


def select(table, item_id):
    assert table.select(lambda r: r["item_id"] == item_id)


def click(table, item_id):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    i = next(n for n, r in enumerate(table.rows()) if r["item_id"] == item_id)
    rect = table.view.visualRect(table.model.index(i, 1))
    QTest.mouseClick(table.view.viewport(), Qt.LeftButton, pos=rect.center())


def choose(dialog, market):
    if getattr(dialog, "market_box", None) is not None:   # main had no choice
        dialog.market_box.setCurrentIndex(dialog.market_box.findData(market))


def menu(table, row, text):
    return dict(table.row_menu(row))[text]


# -- the market is explicit, shown and editable ---------------------------------------
def test_repro_the_button_recorded_a_holding_for_the_window_market(env):
    """The bug (F8) through the entry point of main: Holdings, pick Linen
    (held only in PvE Alliance), Purchases, Record a purchase, OK. main wrote
    ('eu', 'pve_horde', 2589): the market the window shows."""
    pf = env.pf
    select(pf.holdings, 2589)
    pf._add_buy()
    assert len(env.opened) == 1
    assert [p[:3] for p in purchases(env)] == [("eu", A, 2589)]


def test_holding_of_one_market_suggests_it_not_the_window_market(env):
    """The bug (F8): Linen is held only in PvE Alliance, the window shows PvE
    Horde; main recorded the purchase for PvE Horde."""
    linen = holding(env, 2589)
    assert linen["sell_market"] == A
    menu(env.pf.holdings, linen, "Record a purchase...")(linen)
    dialog = env.opened[-1]
    assert dialog.chosen_market() == A
    assert "suggested" in dialog.market_note.text().lower()
    assert "PvE Alliance" in dialog.market_note.text()
    assert dialog.findChild(type(dialog.market_note), "TradeRegion").text() == "EU"
    assert [p[:3] for p in purchases(env)] == [("eu", A, 2589)]


def test_holding_of_several_markets_needs_an_explicit_choice(env):
    silk = holding(env, 4306)
    assert silk["sell_market"] is None
    seen = {}

    def script(dialog):
        seen["market"] = dialog.chosen_market()
        seen["ok"] = dialog.ok.isEnabled()
        seen["note"] = dialog.market_note.text()
        dialog.accept()                 # OK without a choice: ignored
        seen["closed"] = dialog.result() == QDialog.Accepted
        return False
    env.script = script
    menu(env.pf.holdings, silk, "Record a purchase...")(silk)
    assert seen == {"market": None, "ok": False, "closed": False,
                    "note": seen["note"]}
    assert "not known" in seen["note"]
    assert purchases(env) == []
    env.script = lambda d: choose(d, B)
    menu(env.pf.holdings, silk, "Record a purchase...")(silk)
    assert [p[:3] for p in purchases(env)] == [("eu", B, 4306)]


def test_profit_by_item_has_no_market_evidence_and_asks(env):
    pf = env.pf
    silk = next(r for r in pf.items.rows() if r["item_id"] == 4306)
    env.script = lambda d: False
    menu(pf.items, silk, "Record a purchase...")(silk)
    assert env.opened[-1].chosen_market() is None
    assert not env.opened[-1].ok.isEnabled()
    assert purchases(env) == []
    env.script = lambda d: choose(d, A)
    menu(pf.items, silk, "Record a purchase...")(silk)
    assert [p[:3] for p in purchases(env)] == [("eu", A, 4306)]


def test_the_market_can_be_corrected_before_confirming(env):
    linen = holding(env, 2589)
    env.script = lambda d: (choose(d, B), None)[1]
    menu(env.pf.holdings, linen, "Record a purchase...")(linen)
    assert [p[:3] for p in purchases(env)] == [("eu", B, 2589)]


def test_region_market_item_suffix_units_and_cost_are_saved(env):
    linen = holding(env, 2589)

    def script(dialog):
        choose(dialog, B)
        dialog.units.setValue(7)
        dialog.price.set_value(1234)
    env.script = script
    menu(env.pf.holdings, linen, "Record a purchase...")(linen)
    assert purchases(env) == [("eu", B, 2589, "", 7, 1234, 0, "manual")]


# -- the item picked ------------------------------------------------------------------
def test_an_older_holdings_pick_does_not_replace_the_profit_by_item_pick(env):
    """main: `self.holdings.current() or self.items.current()`: a row once
    picked in Holdings won over the item picked afterwards in Profit by item."""
    pf = env.pf
    select(pf.holdings, 2589)           # Linen picked first, in Holdings
    pf.tabs.setCurrentIndex(1)
    select(pf.items, 4306)              # then Silk, in Profit by item
    pf.tabs.setCurrentIndex(5)          # Purchases: the button
    env.script = lambda d: choose(d, A)
    pf._add_buy()
    assert [p[:3] for p in purchases(env)] == [("eu", A, 4306)]
    pf.tabs.setCurrentIndex(0)
    click(pf.holdings, 2589)            # a click on Holdings again (same row): Linen
    pf.tabs.setCurrentIndex(5)
    pf._add_buy()
    assert [p[:3] for p in purchases(env)] == [("eu", A, 2589), ("eu", A, 4306)]


def test_keyboard_focus_entering_holdings_is_not_a_pick(env):
    """Review 1 of #182: Tab into Holdings makes its first row "current"
    (no visible selection); Purchases must still record the Profit by item
    pick, not that row."""
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QFocusEvent
    pf = env.pf
    pf.tabs.setCurrentIndex(1)
    select(pf.items, 4306)              # Silk, picked in Profit by item
    pf.tabs.setCurrentIndex(0)          # Holdings, entered with the keyboard
    view = pf.holdings.view
    assert not view.currentIndex().isValid()
    QApplication.sendEvent(view, QFocusEvent(QEvent.FocusIn, Qt.TabFocusReason))
    assert pf.holdings.current() is not None                  # current, not selected
    assert view.selectionModel().selectedRows() == []
    pf.tabs.setCurrentIndex(5)
    env.script = lambda d: choose(d, A)
    pf._add_buy()
    assert [p[:3] for p in purchases(env)] == [("eu", A, 4306)]
    # a real pick in Holdings (arrow key: selects) does become the source
    pf.tabs.setCurrentIndex(0)
    from PySide6.QtTest import QTest
    view.setFocus()
    QTest.keyClick(view, Qt.Key_Down)
    QTest.keyClick(view, Qt.Key_Up)
    picked = pf._picked_row(pf.holdings)
    assert picked is not None
    pf.tabs.setCurrentIndex(5)
    pf._add_buy()
    assert picked["item_id"] in [p[2] for p in purchases(env)]
    assert len(purchases(env)) == 2


def test_known_evidence_preselects_and_says_so(app):
    """The "known" branch (no caller produces it yet): preselected, labelled
    as known, OK on; still editable."""
    from auction_forever.gui.page_portfolio import Acquisition, TradeDialog
    dialog = TradeDialog(None, "Record a purchase", "Linen Cloth", kind="buy", region="eu",
                         offered=[A, B], acquisition=Acquisition(B, "known", "the mail of"
                                                                 " the purchase says so"))
    assert dialog.chosen_market() == B and dialog.ok.isEnabled()
    assert dialog.market_note.text() == "Bought there: the mail of the purchase says so."
    choose(dialog, A)
    assert dialog.chosen_market() == A
    dialog.deleteLater()


def test_the_button_with_nothing_picked_asks_for_a_pick(env):
    env.pf._add_buy()
    assert env.opened == [] and purchases(env) == []
    assert "Select an item" in env.pf.count.text()


# -- the context changes --------------------------------------------------------------
def test_a_market_switch_while_the_dialog_is_open_keeps_the_chosen_market(env):
    linen = holding(env, 2589)

    def script(dialog):
        choose(dialog, A)
        env.shared.set_context(A)       # the window moves on while the dialog is open
        env.shared.set_context(B)
        env.shared.set_context(A)       # A -> B -> A, fast
    env.script = script
    menu(env.pf.holdings, linen, "Record a purchase...")(linen)
    assert [p[:3] for p in purchases(env)] == [("eu", A, 2589)]


def test_a_region_change_while_the_dialog_is_open_writes_nothing(env):
    linen = holding(env, 2589)
    lua = env.folder / "Data.lua"

    def script(dialog):
        env.shared.data.region = "us"   # Settings applied (app.py apply_config)
    env.script = script
    menu(env.pf.holdings, linen, "Record a purchase...")(linen)
    assert purchases(env) == []
    assert not lua.exists()
    assert any("region changed" in s.lower() for s in env.status)


def test_rows_of_an_older_region_are_refused_and_reloaded(env):
    pf = env.pf
    linen = holding(env, 2589)
    env.shared.data.region = "us"       # reload_settings / import_settings: no reload
    menu(pf.holdings, linen, "Record a purchase...")(linen)
    assert env.opened == [] and purchases(env) == []
    assert "region changed" in pf.count.text().lower()
    loaded(env)
    assert pf._shown_region == "us"


def test_a_slow_portfolio_reload_keeps_the_rows_of_the_same_region_usable(env):
    """A market switch does not change the holdings of the region: the rows
    stay usable, and the purchase still goes to the market chosen."""
    linen = holding(env, 2589)
    env.shared.set_context(A)
    menu(env.pf.holdings, linen, "Record a purchase...")(linen)
    assert [p[:3] for p in purchases(env)] == [("eu", A, 2589)]


def test_a_cancelled_dialog_or_a_double_click_writes_nothing_else(env):
    linen = holding(env, 2589)
    env.script = lambda d: False
    for _ in range(2):
        menu(env.pf.holdings, linen, "Record a purchase...")(linen)
    assert purchases(env) == []
    env.script = None
    for _ in range(2):                  # two confirmed dialogs: never another market
        menu(env.pf.holdings, linen, "Record a purchase...")(linen)
    assert {p[:3] for p in purchases(env)} == {("eu", A, 2589)}


def test_a_purchase_is_not_a_list_write_and_leaves_data_lua_unchanged(env):
    from auction_forever import listsync
    settings = env.window.pages["settings"]
    settings.fields["wow_addons_path"].setText(str(env.folder.parent))
    ok, text, _kind = settings.export_now()
    assert ok, text
    lua = env.folder / "Data.lua"
    before = lua.read_bytes()
    conn = dbfiles.connect_ro(env.db)
    rev = int(listsync.state(conn).get("lists_rev", 0))
    conn.close()
    linen = holding(env, 2589)
    menu(env.pf.holdings, linen, "Record a purchase...")(linen)
    assert [p[:3] for p in purchases(env)] == [("eu", A, 2589)]
    assert lua.read_bytes() == before
    conn = dbfiles.connect_ro(env.db)
    assert int(listsync.state(conn).get("lists_rev", 0)) == rev
    conn.close()


# -- the other entry points ------------------------------------------------------------
def test_flip_rows_suggest_the_market_of_the_prices_shown(env):
    """Buy, Flips / Market items / item sheet rows: the prices are of the
    market shown, offered as a labelled suggestion (editable)."""
    from auction_forever.gui.page_portfolio import trade
    page = env.window.pages["market"]
    row = {"item_id": 2589, "suffix": "", "name": "Linen Cloth", "flip_units": 3,
           "flip_max_buy": 700}
    assert trade(page, row, "buy")
    dialog = env.opened[-1]
    assert dialog.chosen_market() == B
    assert "suggested" in dialog.market_note.text().lower()
    row["flip_units"] = 4               # (my_buys keeps one of two equal rows a second)
    env.script = lambda d: choose(d, A)
    assert trade(page, row, "buy")
    assert [p[:5] for p in purchases(env)] == [("eu", A, 2589, "", 4), ("eu", B, 2589, "", 3)]


def test_item_sheet_record_a_purchase_shows_and_keeps_the_market(env, monkeypatch):
    from auction_forever import wowhead
    monkeypatch.setattr(wowhead, "fetch_name", lambda _i: None)   # no network
    item = env.window.pages["item"]
    env.window.go("item")
    item.show_item(4306)
    wait(lambda: item.loading.isHidden())
    env.script = lambda d: choose(d, A)
    item._trade("buy")
    assert env.opened[-1].market_box is not None
    assert [p[:3] for p in purchases(env)] == [("eu", A, 4306)]


@pytest.mark.parametrize("kind", ["shopping", "paper"])
def test_buy_list_and_paper_dialogs_show_region_and_market(env, kind):
    from auction_forever.gui.page_portfolio import trade
    row = {"item_id": 2589, "suffix": "", "name": "Linen Cloth", "flip_units": 3,
           "flip_max_buy": 700}
    assert trade(env.window.pages["market"], row, kind)
    dialog = env.opened[-1]
    texts = {w.objectName(): w.text() for w in dialog.findChildren(type(dialog.market_note))
             if w.objectName()}
    assert texts["TradeRegion"] == "EU"
    assert texts["TradeMarket"] == "PvE Horde auction house"
    assert dialog.market_box is None
