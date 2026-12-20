"""The window opens, every page shows the data, and tables export.

Skipped when PySide6 is not installed. Runs without a screen
(QT_QPA_PLATFORM=offscreen)."""
from datetime import datetime
import os
import zipfile

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from auction_forever import fmt  # noqa: E402
from auction_forever.config import Config  # noqa: E402
from auction_forever.gui.core import Shared  # noqa: E402
from auction_forever.gui.main_window import SIDEBAR, MainWindow  # noqa: E402
from auction_forever.gui.page_item import band_index, book_rows  # noqa: E402
from auction_forever.prefs import Prefs  # noqa: E402
from test_market import make_db  # noqa: E402


def settle(window, timeout=10.0):
    """Wait until the pages loading in the background have shown their data."""
    import time

    end = time.time() + timeout
    while time.time() < end:
        QApplication.processEvents()
        if all(p.loading.isHidden() for p in window.pages.values()):
            return
        time.sleep(0.01)
    raise AssertionError("a page did not finish loading")


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(app, tmp_path):
    data = make_db(tmp_path)
    prefs = Prefs(tmp_path / "prefs.json")
    shared = Shared(data.db_path, prefs)
    cfg = Config(client_id="id", client_secret="secret")
    saved = []
    shared.actions.update({"config": lambda: cfg, "save_config": lambda c: saved.append(c) or "",
                           "interval": lambda: 15, "progress": lambda: None})
    w = MainWindow(shared)
    w.saved = saved
    yield w
    w.close()


def test_every_page_opens(window):
    for key, _title in SIDEBAR:
        window.go(key)
        assert window.current_page().key == key
    window.go("market")
    settle(window)
    names = [r["full_name"] for r in window.pages["market"].table.rows()]
    assert "Linen Cloth" in names and "Silk Cloth" in names


def test_item_sheet_and_back(window):
    window.go("market")
    window.show_item(2589)
    page = window.pages["item"]
    assert page.title_label.text() == "Linen Cloth"
    for i in range(page.tabs.count()):
        page.tabs.setCurrentIndex(i)
    settle(window)   # the item is read in the background, then the tab shown is filled
    page.show_tab("book")
    assert [r["auction_id"] for r in page.book_table.rows()] == [5]
    page.show_tab("assistant")
    assert page.assist_table.rows()
    page.show_tab("analysis")
    settle(window)
    assert page.analysis.verdict.text() and page.analysis.market.count() >= 1
    page.follow.click()
    assert window.shared.data.watched(2589, "") is not None
    window.back()
    assert window.current_page().key == "market"


def test_sidebar_from_the_item_sheet_goes_where_clicked(window):
    """On the item sheet no sidebar row is current: the list must never take
    the focus and jump to its first row (Home) by itself."""
    from PySide6.QtCore import Qt

    window.show_item(2589)
    settle(window)
    assert window.nav.focusPolicy() == Qt.NoFocus
    window.nav.itemClicked.emit(window.nav.item(window.nav_row("auctions")))
    assert window.current_sub.startswith("explore/")   # the Explore destination
    assert window.current_page().key in ("market", "auctions")
    settle(window)


def test_item_analysis_tab(app, tmp_path):
    from auction_forever.market import MarketData
    from test_analysis import make

    make(tmp_path).close()
    prefs = Prefs(tmp_path / "prefs.json")
    prefs["market"] = "pve_alliance"
    shared = Shared(tmp_path / "history.db", prefs)
    shared.actions.update({"config": lambda: Config(), "interval": lambda: 15,
                           "progress": lambda: None})
    assert isinstance(shared.data, MarketData)
    w = MainWindow(shared)
    try:
        w.show_item(3858, tab="analysis")
        settle(w)
        tab = w.pages["item"].analysis
        assert tab.verdict.text().startswith("Sell now")
        rows = tab.horizons.rows()
        assert [r["price"] for r in rows[:3]] == [100, 100, 100]
        assert rows[3]["horizon"] == "Most gold / hour"   # 12.9
        tab.my_price.set_value(150, emit=True)   # 1s 50c
        assert "Chance to sell all within" in tab.live.text()
        # the header cards show the same 2 / 8 / 24 h prices (one source of truth)
        page = w.pages["item"]
        assert page.cards["p8"].value.text() == fmt.format_money(100)
        # the Sell tab uses the same model: its 8 h price for the usual stack
        page.show_tab("assistant")
        settle(w)
        sell = page.assist_table.rows()
        assert [r["horizon"] for r in sell[:3]] == ["2 h", "8 h", "24 h"]
        page.try_price.set_value(120, emit=True)
        assert "chance to sell all within" in page.try_text.text()
        page.show_tab("analysis")
        assert len(tab.houses.rows()) == 2
        assert [w.market.itemText(i) for i in range(w.market.count())] == [
            "PvE Alliance auction house", "PvE Horde auction house"]
        tab.market.setCurrentIndex(tab.market.findData("pve_horde"))
        tab.market.activated.emit(tab.market.currentIndex())
        settle(w)
        assert tab.result.market == "pve_horde" and tab.result.house_ids == (113,)
        tools = w.pages["tools"]
        tools.event_label.setText("Phase 2")
        tools._add_event()
        assert tools.events.count() == 1 and w.shared.data.events()[0]["label"] == "Phase 2"
        tools.events.setCurrentRow(0)
        tools._remove_event()
        assert tools.events.count() == 0
    finally:
        w.close()


def test_context_and_search(window):
    assert window.market.currentData() == "pve_alliance"
    assert window.market.itemText(0) == "PvE Alliance auction house"
    window.shared.set_context("pve_horde")
    assert window.shared.ctx.faction == "horde" and window.shared.prefs["market"] == "pve_horde"
    window.go("market")
    settle(window)
    assert window.pages["market"].table.rows() == []  # no horde house in the test data
    window._search_typed("silk")
    assert window.completer.model().stringList() == ["Silk Cloth   #4306"]
    window._search_enter()
    assert window.pages["item"].item_id == 4306


def test_auctions_page(window):
    window.go("auctions")
    settle(window)
    page = window.pages["auctions"]
    assert page.selected is not None
    assert {r["auction_id"] for r in page.table.rows()} == {4, 5}
    assert page.detail.auction is not None
    dialog = page.detail.open_book()
    assert dialog.table.rows()
    dialog.close()


def test_export_and_settings(window, tmp_path):
    window.go("market")
    settle(window)
    window.pages["market"].table.export(tmp_path / "items.xlsx")
    with zipfile.ZipFile(tmp_path / "items.xlsx") as zf:
        sheet = zf.read("xl/worksheets/sheet1.xml").decode()
    assert "Linen Cloth" in sheet and "Lowest price (gold)" in sheet
    window.go("settings")
    page = window.pages["settings"]
    page.fields["interval_minutes"].setValue(30)
    # the analysis tabs come from the registry; only changed values are saved
    from auction_forever import tuning
    titles = [page.tabs.tabText(i) for i in range(page.tabs.count())]
    assert titles[:3] == ["General", "Files and addons", "Window"]
    assert titles[3:] == [name for _k, name, _t in tuning.GROUPS]
    flip = next(t for t in page.analysis_tabs if t.group == "flip")
    flip.editors["flip_min_roi"].setValue(25.0)
    flip.editors["flip_min_profit"].set_value(12345)
    page.save()
    assert window.saved and window.saved[0].interval_minutes == 30
    assert window.saved[0].analysis == {"flip_min_roi": 0.25, "flip_min_profit": 12345}
    flip.defaults()
    assert page.analysis_values() == {}
    # Price algorithm: every factor with its range, recommended value and reset
    pricing = next(t for t in page.analysis_tabs if t.group == "sell")
    assert set(pricing.rows) == {p.key for p in tuning.PARAMS if p.group == "sell"}
    assert all(p.section for p in tuning.PARAMS if p.group == "sell")
    row = pricing.rows["max_undercut"]
    from auction_forever.gui.settings_pricing import tooltip
    assert "Range: 0 % – 50 %. Recommended: 0 %." in tooltip(row.p)
    assert not row.reset.isEnabled()
    row.slider.setValue(100)            # a tenth of the range: 5 %
    assert row.value() == 0.05 and row.reset.isEnabled()
    assert "1 of" in pricing.summary.text()
    assert page.analysis_values() == {"max_undercut": 0.05}
    row.reset.click()
    assert row.value() == 0.0 and page.analysis_values() == {}
    pricing.rows["sell_target"].editor.setValue(90.0)
    assert pricing.rows["sell_target"].slider.value() == round((0.9 - 0.5) / 0.49 * 1000)
    pricing.defaults()
    assert page.analysis_values() == {}
    # Try it on an item: recommended and edited values side by side
    pricing.rows["max_undercut"].set_value(0.2)
    pricing.item_box.setText("Linen Cloth")
    pricing.preview()
    import time
    end = time.time() + 10
    while not pricing.preview_table.rowCount() and time.time() < end:
        QApplication.processEvents()
        time.sleep(0.01)
    assert pricing.preview_table.rowCount() == 3
    assert "Linen Cloth" in pricing.preview_note.text()
    from auction_forever import sellmodel as sm
    assert sm.MAX_UNDERCUT == 0.0      # the trial values were put back
    pricing.defaults()


def test_book_bands():
    book = [{"unit_price": 10, "quantity": 5}, {"unit_price": 12, "quantity": 20}]
    rows = book_rows(book, 10)
    assert [(r["cheaper"], r["cumulative"], r["sells"]) for r in rows] == [
        (0, 5, "1 h"), (5, 25, "part in 1 h")]
    assert band_index("part in 1 h") == 0 and band_index("later") is None


def test_ingame_page(app, tmp_path):
    from auction_forever import ingame
    from test_ingame import SCAN_AT, make_api, make_game

    db_path = make_api(tmp_path)
    addons, _source = make_game(tmp_path)
    ingame.check(str(addons), tmp_path / "data", db_path, "eu", now=SCAN_AT + 60)
    prefs = Prefs(tmp_path / "prefs.json")
    shared = Shared(db_path, prefs)
    cfg = Config(client_id="id", client_secret="secret", wow_addons_path=str(addons))
    shared.actions.update({"config": lambda: cfg, "interval": lambda: 15,
                           "progress": lambda: None,
                           "ingame_state": lambda: {"next": SCAN_AT + 300, "files": True}})
    w = MainWindow(shared)
    try:
        nav = [w.nav.item(i).text() for i in range(w.nav.count())]
        assert any("Data & health  (1 new)" in t for t in nav)
        w.go("ingame")
        settle(w)
        page = w.pages["ingame"]
        assert not any("new)" in w.nav.item(i).text() for i in range(w.nav.count()))
        assert [s["status"] for s in page.scans.rows()] == ["complete", "aborted"]
        rows = page.auctions.rows()
        assert [r["mark"] for r in rows][:2] == ["✓", "✓"] and len(rows) == 5
        assert page.cards["match"].value.text() == "40%"
        page.match.setCurrentIndex(page.match.findData("ambiguous"))
        settle(w)
        assert {r["seller"] for r in page.auctions.rows()} == {"Ann", "Bob"}
        page.scans.select(lambda r: r["status"] == "aborted")
        settle(w)
        assert page.auctions.rows() == []
        w.go("home")
        settle(w)
        assert w.pages["home"].cards["ingame"].value.text() != "–"
    finally:
        w.close()


def test_settings_savedvariables_field(window, tmp_path):
    from test_ingame import make_game

    _addons, source = make_game(tmp_path)
    window.go("settings")
    page = window.pages["settings"]
    page.fields["wow_savedvariables_path"].setText(str(source.parent))
    page._saved_dir_chosen()
    assert "Addon file found" in page.saved_status.text()
    assert window.saved[-1].wow_savedvariables_path == str(source.parent)


def test_database_management(window, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    deleted = []
    window.shared.actions["delete_downloads"] = deleted.append
    window.go("tools")
    settle(window)
    tools = window.pages["tools"]
    rows = tools.downloads.rows()
    assert len(rows) == 2 and rows[0]["taken_at"] > rows[1]["taken_at"]
    assert rows[0]["faction_text"] == "PvE Alliance"
    assert not tools.dl_delete.isEnabled()
    tools.downloads.view.selectAll()
    assert len(tools.selected_downloads()) == 2 and tools.dl_delete.isEnabled()
    assert "Selected: 2" in tools.dl_summary.text()
    answers = iter([QMessageBox.Yes, QMessageBox.No])
    asked = []
    monkeypatch.setattr(QMessageBox, "warning",
                        lambda *args, **kw: asked.append(args[1]) or next(answers))
    tools._confirm_delete_downloads()
    assert len(asked) == 2 and deleted == []  # the second question said no
    answers = iter([QMessageBox.Yes, QMessageBox.Yes])
    tools._confirm_delete_downloads()
    assert sorted(deleted[0]) == sorted(r["id"] for r in rows)
    assert tools.dl_faction.findData("pve_horde") == -1  # only auction houses with data
    tools.dl_house.setCurrentIndex(tools.dl_house.count() - 1)
    assert tools.downloads.rows()
    tools.dl_house.setCurrentIndex(0)
    tools.dl_faction.setCurrentIndex(tools.dl_faction.findData("pve_alliance"))
    assert len(tools.downloads.rows()) == 2
    tools._all_downloads = [dict(r, market="pve_horde") for r in tools._all_downloads]
    tools._show_downloads()
    assert tools.downloads.rows() == []


def test_long_tasks_show_progress_in_the_status_bar(window):
    import threading
    import time

    from auction_forever.gui.core import Task

    assert Task(1, "Deleting 3 download(s)", "removing their prices", 50, 120,
                started=time.monotonic() - 72).line().startswith(
        "Deleting 3 download(s): removing their prices (50 of 120)  ·  1:1")
    window.TASK_DELAY = 0
    gate = threading.Event()
    ended = []

    def work(report):
        report("step one", 1, 4)
        gate.wait(5)
        return "ok"

    window.shared.run_task("Deleting 2 download(s)", work, ended.append)
    window.go("tools")
    tools = window.pages["tools"]
    end = time.time() + 5
    while "step one" not in window.task_text.text() and time.time() < end:
        QApplication.processEvents()
        time.sleep(0.01)
    assert window.task_bar.isVisibleTo(window) and window.task_bar.maximum() == 4
    assert window.task_bar.value() == 1 and "(1 of 4)" in window.task_text.text()
    assert not tools.dl_delete.isEnabled() and not tools.clear_button.isEnabled()
    gate.set()
    while not ended and time.time() < end:
        QApplication.processEvents()
        time.sleep(0.01)
    window.show_tasks()
    assert ended == ["ok"] and window.shared.tasks == {}
    assert not window.task_bar.isVisibleTo(window) and tools.clear_button.isEnabled()


def test_settings_price_broker(window, tmp_path):
    import time

    addons = tmp_path / "World of Warcraft" / "_forever_" / "Interface" / "AddOns"
    addons.mkdir(parents=True)
    window.go("settings")
    page = window.pages["settings"]
    page.fields["wow_addons_path"].setText(str(addons))
    page._show_broker()
    assert "not installed yet" in page.broker_status.text()
    page.send_broker_prices()
    end = time.time() + 10
    while "Prices sent" not in page.broker_status.text() and time.time() < end:
        QApplication.processEvents()
        time.sleep(0.01)
    assert "Prices sent" in page.broker_status.text()
    assert (addons / "PriceBrokerForever_Data" / "Data.lua").is_file()
    page.fields["broker_enabled"].setChecked(False)
    page.save()
    assert window.saved[-1].broker_enabled is False
    assert window.saved[-1].broker_data_path == ""


def test_price_broker_waits_for_database(window, tmp_path):
    window.go("settings")
    page = window.pages["settings"]
    addons = tmp_path / "World of Warcraft" / "_forever_" / "Interface" / "AddOns"
    addons.mkdir(parents=True)
    page.fields["wow_addons_path"].setText(str(addons))
    window.shared.busy = lambda title: title == "Preparing the database"
    page.send_broker_prices()
    assert "still preparing the database" in page.broker_status.text()
    assert not (addons / "PriceBrokerForever_Data").exists()
    window.shared.busy = lambda title: False
    page.fields["broker_data_path"].setText(str(tmp_path / "WTF" / "SavedVariables"
                                                / "PriceBrokerForever_Data"))
    page.send_broker_prices()
    assert "not inside an AddOns folder" in page.broker_status.text()


def test_log_page_shows_what_the_app_is_doing(window):
    import logging

    from auction_forever.gui.core import UiLogHandler

    shared = window.shared
    handler = UiLogHandler(shared)
    logger = logging.getLogger("auction_forever")
    logger.addHandler(handler)
    level = logger.level
    logger.setLevel(logging.INFO)  # as in the app (basicConfig)
    try:
        logging.getLogger("auction_forever.kpis").info("Statistics: realm house %s read", 7)
        QApplication.processEvents()
    finally:
        logger.removeHandler(handler)
        logger.setLevel(level)
    window.go("log")
    page = window.pages["log"]
    assert "Statistics: realm house 7 read" in page.text.toPlainText()

    # A running task writes a line at every heartbeat (every 5 s), with what
    # it does and for how long; its start and end are logged too.
    report = shared.start_task("Preparing the database", "selling statistics")
    assert "Running now: Preparing the database" in page.running.text()
    shared.tasks[max(shared.tasks)].started -= 6
    report("selling statistics: PvE Horde auction house: sell-time model, 2,000 of 9,000 items",
           3, 8)
    QApplication.processEvents()
    shared._heartbeat()
    text = page.text.toPlainText()
    assert "Started: Preparing the database" in text
    assert "sell-time model, 2,000 of 9,000 items (3 of 8)  ·  0:0" in text
    report.end()
    assert "Finished: Preparing the database" in page.text.toPlainText()
    assert page.running.text() == "Nothing running now."
    page.clear()
    assert page.text.toPlainText() == "" and not shared.log_lines


def test_log_page_colours_started_and_finished_lines(window):
    from auction_forever.gui import theme
    from auction_forever.gui.page_log import line_kind

    assert line_kind("07:48:10  Started: Statistics") == "Started"
    assert line_kind("07:52:31  Finished: Statistics (4:21)") == "Finished"
    assert line_kind("07:50:00  Statistics: 2,000 of 9,000 items") is None
    assert line_kind("07:50:00  Warning: download Started: no") is None

    window.go("log")
    page = window.pages["log"]
    page.clear()
    shared = window.shared
    shared.add_log("07:00:00  something else")
    report = shared.start_task("Statistics")
    report.end()

    def colour(n):
        block = page.text.document().findBlockByNumber(n)
        return block.begin().fragment().charFormat().foreground().color().name()

    c = dict(theme.colors())
    assert page.text.document().blockCount() == 3
    assert colour(1) == c["blue"] and colour(2) == c["green"]
    assert colour(0) not in (c["blue"], c["green"])

    # Switching the theme paints the kept lines in the new theme's colours.
    other = theme.DARK if c["blue"] == theme.LIGHT["blue"] else theme.LIGHT
    theme._current.clear()
    theme._current.update(other)
    try:
        page.refresh()
        assert colour(1) == other["blue"] and colour(2) == other["green"]
    finally:
        theme._current.clear()
        theme._current.update(c)


def test_settings_show_the_data_folder_and_its_size(window, tmp_path):
    import time

    from auction_forever import datamove

    folder = tmp_path / "data"
    (folder / "snapshots").mkdir(parents=True)
    (folder / "snapshots" / "a.json.gz").write_bytes(b"x" * 3 * 1024 * 1024)
    (folder / "history.db").write_bytes(b"y" * 2 * 1024 * 1024)
    old = tmp_path / "old"
    old.mkdir()
    moved = []
    window.shared.actions.update({
        "data_usage": lambda: (folder, datamove.folder_usage(folder), old, 1024),
        "move_data": moved.append})
    window.go("settings")
    page = window.pages["settings"]
    page.refresh()
    end = time.time() + 5
    while "Used now" not in page.data_usage.text() and time.time() < end:
        QApplication.processEvents()
        time.sleep(0.01)
    assert "Used now: <b>5 MB</b> (database 2 MB, raw downloads 3 MB" in page.data_usage.text()
    assert page.fields["data_dir"].text() == str(folder) and page.fields["data_dir"].isReadOnly()
    assert not page.delete_old_button.isHidden() and str(old) in page.old_data.text()
    # Saving the settings never changes the data folder (only Move data... does).
    assert page.values(window.shared.actions["config"]()).data_dir == \
        window.shared.actions["config"]().data_dir


def test_sidebar_sections_and_my_auctions(window):
    import time

    from PySide6.QtCore import Qt

    from auction_forever.gui.main_window import ALL_DESTINATIONS, DESTINATIONS

    titles = [window.nav.item(i).text() for i in range(window.nav.count())
              if window.nav.item(i).data(Qt.UserRole) is None]
    assert titles == ["APP"]
    dests = [window.nav.item(i).data(Qt.UserRole) for i in range(window.nav.count())
             if window.nav.item(i).data(Qt.UserRole) is not None]
    assert dests == [d for d, _t, _s in ALL_DESTINATIONS]
    assert [d for d, _t, _s in DESTINATIONS] == ["today", "sell", "buy", "results", "explore"]
    head = next(i for i in range(window.nav.count()) if window.nav.item(i).data(Qt.UserRole)
                is None)
    window.go("market")
    window.nav.itemClicked.emit(window.nav.item(head))   # a title does nothing
    assert window.current_page().key == "market"
    assert window.nav_row("myauctions") < window.nav_row("market")   # selling first
    # a destination opens its last sub page; the sub tabs switch inside it
    window.nav.itemClicked.emit(window.nav.item(window.nav_row("buy")))
    assert window.current_sub == "buy/flips" and window.subnav.count() == 5
    window._subnav_clicked(4)
    assert window.current_sub == "buy/watchlist" and window.current_page().key == "watchlist"
    window.go("explore")
    window.nav.itemClicked.emit(window.nav.item(window.nav_row("buy")))
    assert window.current_sub == "buy/watchlist"
    # Portfolio is split: Sell shows Holdings only, Results its profit tabs
    window.go("sell/bags")
    portfolio = window.pages["portfolio"]
    shown = [portfolio.tabs.tabText(i) for i in range(portfolio.tabs.count())
             if portfolio.tabs.isTabVisible(i)]
    assert shown == ["Holdings"] and portfolio.title_label.text() == "In your bags"
    window.go("results/profit")
    shown = [portfolio.tabs.tabText(i) for i in range(portfolio.tabs.count())
             if portfolio.tabs.isTabVisible(i)]
    assert shown == ["Profit by item", "Profit by day", "Paper trades"]
    window.back()
    assert window.current_sub == "sell/bags"
    window.go("myauctions")
    page = window.pages["myauctions"]
    end = time.time() + 5
    while page.result is None and time.time() < end:
        QApplication.processEvents()
        time.sleep(0.01)
    assert page.result is not None and page.listed.rows() == []
    assert window.shared.my_summary["listed"] == 0
    assert window.pages["home"].cards["mine"].value.text() == "all fine"
    assert window.pages["home"].cards["mine"].sub.text() == "0 listed"
    item = window.pages["item"]
    assert [item.tabs.tabText(i) for i in range(item.tabs.count())][:4] == \
        ["Sell", "Price chart", "Order book", "Analysis"]


def test_today_portfolio_and_opportunities_fill(window):
    window.go("home")
    settle(window)
    home = window.pages["home"]
    assert home.title_label.text() == "Today"
    assert home.push.text().startswith("Prices sent to the addon:")
    assert home.cards["flips"].value.text() != "–"
    assert home.cards["holdings"].sub.text()
    window.go("portfolio")
    settle(window)
    page = window.pages["portfolio"]
    assert page.tabs.count() == 6 and page.count.text()
    # In your bags: the Character filter and the holdings as the main table
    assert page.character.itemText(0) == "All characters"
    page.tabs.setCurrentIndex(0)
    assert page.main_table() is page.holdings
    window.go("opportunities")
    settle(window)
    opp = window.pages["opportunities"]
    assert opp.tabs.count() == 4 and "items" in opp.count.text()
    assert opp.tabs.tabText(3) == "My flips"
    opp.tabs.setCurrentIndex(3)
    assert "flips tried" in opp.count.text()
    assert opp.mine_cards["attempted"].value.text() == "0"
    assert opp.main_table() is opp.mine
    opp.tabs.setCurrentIndex(0)
    assert opp.main_table() is opp.table
    opp.near.setChecked(True)
    settle(window)
    assert window.shared.prefs["flips_near"] is True


def test_budget_picker_selects_highlights_and_adds_to_buy_list(window):
    from auction_forever.gui.theme import colors
    window.go("opportunities")
    settle(window)
    opp = window.pages["opportunities"]
    G = 10000
    rows = [{"item_id": 2589, "suffix": "", "name": "Linen Cloth", "flip_ok": 1,
             "flip_units": 10, "flip_cost": 50 * G, "flip_max_buy": 5 * G,
             "flip_resell": 8 * G, "flip_profit": 20 * G, "flip_prob": 0.9,
             "flip_exit_h": 3.0, "grade": "A"},
            {"item_id": 4306, "suffix": "", "name": "Silk Cloth", "flip_ok": 1,
             "flip_units": 4, "flip_cost": 80 * G, "flip_max_buy": 20 * G,
             "flip_resell": 30 * G, "flip_profit": 25 * G, "flip_prob": 0.8,
             "flip_exit_h": 12.0, "grade": "A"}]
    opp.table.set_rows(rows)
    assert not opp.picks.rows() and not opp.add_all.isEnabled()
    opp.budget.setValue(100)
    assert window.shared.prefs["flip_budget"] == 100 * G
    picks = opp.picks.rows()
    assert [p["item_id"] for p in picks] == [4306, 2589]
    assert picks[1]["pick_partial"] and picks[1]["pick_units"] == 4
    assert "2</b> of 2 flips picked" in opp.pick_info.text()
    # picked rows are highlighted in the main list
    assert opp.table.model._row_colors(0)[0].name() == colors()["pick_bg"]
    opp._count()
    assert "2 highlighted" in opp.count.text()
    opp.horizon.setCurrentIndex(opp.horizon.findData(2))
    opp._budget_changed()
    assert not opp.picks.rows() and opp.table.model._row_colors(0)[0] is None
    opp.horizon.setCurrentIndex(opp.horizon.findData(8))
    opp._budget_changed()
    assert window.shared.prefs["flip_budget_hours"] == 8
    assert [p["item_id"] for p in opp.picks.rows()] == [2589]
    opp.add_selected.click()
    assert "Select" in opp.pick_done.text()
    opp.add_all.click()
    assert "1 added" in opp.pick_done.text()
    settle(window)
    assert any(r["item_id"] == 2589 and r["units"] == 10 and r["note"] == "budget picker"
               for r in window.shared.data.shopping())


def test_buy_list_remove_selected_not_for_sale_and_clear(window):
    shared = window.shared
    region, market = shared.data.region, shared.ctx.market
    listed = shared.data._query(
        "SELECT item_id, min_price_now FROM item_kpis WHERE region = ? AND scope = ? AND"
        " suffix = '' AND min_price_now > 0 LIMIT 1", (region, market))[0]
    low = listed["min_price_now"]
    shared.store.add_shopping(region, market, listed["item_id"], "", low * 2, 5, low * 3)
    for item in (900001, 900002, 900003, 900004):
        shared.store.add_shopping(region, market, item, "", 100, 1, 200)
    window.go("portfolio")
    settle(window)
    page = window.pages["portfolio"]
    table, b = page.shopping, page.shop_buttons
    by_item = {r["item_id"]: r for r in table.rows()}
    assert by_item[listed["item_id"]]["for_sale"] == "yes"
    assert by_item[900001]["for_sale"] == "no" and by_item[900001]["for_sale_text"] == "Not listed"
    assert not b["selected"].isEnabled() and "(4)" in b["unlisted"].text()
    # tick two entries with the check boxes and remove them
    rows = table.rows()
    for i, r in enumerate(rows):
        if r["item_id"] in (900001, 900002):
            assert table.model.setData(table.model.index(i, 0), Qt.Checked, Qt.CheckStateRole)
    assert "(2)" in b["selected"].text() and b["selected"].isEnabled()
    b["selected"].click()
    settle(window)
    assert {r["item_id"] for r in table.rows()} == {listed["item_id"], 900003, 900004}
    assert "2 removed" in page.shop_info.text()
    # select all / none
    b["all"].click()
    assert len(table.checked()) == 3
    b["none"].click()
    assert not table.checked()
    # not for sale: asks first
    answers = []
    page._confirm = lambda title, text: answers.append((title, text)) or False
    b["unlisted"].click()
    settle(window)
    assert len(table.rows()) == 3 and "2 entries" in answers[-1][1]
    page._confirm = lambda title, text: answers.append((title, text)) or True
    b["unlisted"].click()
    settle(window)
    assert [r["item_id"] for r in table.rows()] == [listed["item_id"]]
    # clear: asks first
    page._confirm = lambda title, text: False
    b["clear"].click()
    settle(window)
    assert len(table.rows()) == 1
    page._confirm = lambda title, text: answers.append((title, text)) or True
    b["clear"].click()
    settle(window)
    assert not table.rows() and answers[-1][0] == "Clear buy list"
    assert not b["clear"].isEnabled() and not shared.data.shopping()


def test_market_overview_and_empty_states(window):
    window.go("market")
    settle(window)
    page = window.pages["market"]
    page.tabs.setCurrentIndex(1)
    settle(window)
    assert page.factions.rows() and "auction houses" in page.count.text()
    window.go("watchlist")
    settle(window)
    wl = window.pages["watchlist"].table
    assert not wl.rows() and "follow no item" in wl.empty.text()
    assert not wl.empty.isHidden()


def test_price_broker_check_for_new_version(window, tmp_path, monkeypatch):
    import time

    from auction_forever import addon_install
    asked = []

    def fake_latest(token, addon=addon_install.ADDON, opener=None):
        asked.append(addon)
        return "9.9.9"
    monkeypatch.setattr(addon_install, "latest_version", fake_latest)
    monkeypatch.setattr(addon_install, "latest_app_version", lambda token, opener=None: "2.0.7")
    window.go("settings")
    page = window.pages["settings"]
    page.broker_check.click()
    end = time.time() + 10
    while "newest" not in page.broker_status.text() and time.time() < end:
        QApplication.processEvents()
        time.sleep(0.01)
    assert asked == ["PriceBrokerForever"]
    text = page.broker_status.text()
    assert text.startswith("Price Broker Forever: in game ") and "| newest 9.9.9 |" in text
    assert "Auction Forever app: this exe 2.0.dev | newest 2.0.7 |" in text


def test_shuffle_page(window, tmp_path):
    from auction_forever import crafting, tsm_data
    from auction_forever.history import HistoryDB
    from test_crafting import tsm_folder

    db = HistoryDB(window.shared.data.db_path)
    crafting.import_game(db.conn, {
        "recipes": {2385: {"profession": "Tailoring", "name": "Brown Linen Vest",
                           "item": 2568, "min": 1, "max": 1, "reagents": [[2589, 2]]},
                    2963: {"profession": "Tailoring", "name": "Bolt of Linen Cloth",
                           "item": 2996, "min": 1, "max": 1, "reagents": [[2589, 2]]}},
        "vendorPrices": {2589: {"price": 10}},
        "items": {2568: {"name": "Brown Linen Vest", "quality": 2, "level": 10, "classID": 4,
                         "sellPrice": 15, "bind": 2, "equipLoc": "INVTYPE_CHEST"},
                  2996: {"name": "Bolt of Linen Cloth", "quality": 1, "classID": 7}}})
    tsm_data.refresh(db.conn, str(tsm_folder(tmp_path)))
    db.close()
    window.go("buy/shuffle")
    settle(window)
    page = window.pages["shuffle"]
    assert window.current_page() is page and page.title_label.text() == "Crafting Shuffle"
    assert [r["name"] for r in page.table.rows()] == ["Brown Linen Vest"]  # disenchantable
    row = page.table.rows()[0]
    assert row["cost"] == 20 and row["disenchantable"]
    page.only_de.setChecked(False)
    assert len(page.table.rows()) == 2
    page.table.view.selectRow(0)
    assert "Brown Linen Vest" in page.summary.text()
    assert {m["item_id"] for m in page.de_mats.rows()} == {10940, 10938}
    page.only_profit.setChecked(True)
    assert all((r["shuffle"] or 0) > 0 for r in page.table.rows())
    assert window.shared.prefs["shuffle_only_profit"] is True
    page.only_profit.setChecked(False)
    page.crafts.setValue(3)
    page.refresh()
    settle(window)
    assert page.table.rows()[0]["crafts"] == 3
    # section 20: price risk columns and help
    keys = [c.key for c in page.table.model.cols]
    assert {"margin_conf", "chance", "vs_usual", "buy_timing"} <= set(keys)
    assert {"usual_price", "vs_usual", "advice"} <= {c.key for c in page.reagents.model.cols}
    assert "sections 19 and 20" in page.subtitle


def test_crafting_page(window, tmp_path):
    from PySide6.QtCore import Qt
    from auction_forever import crafting
    from auction_forever.history import HistoryDB

    db = HistoryDB(window.shared.data.db_path)
    crafting.import_game(db.conn, {
        "recipes": {2963: {"profession": "Tailoring", "name": "Bolt of Linen Cloth",
                           "item": 2996, "min": 1, "max": 1, "reagents": [[2589, 2]]},
                    3001: {"profession": "Cooking", "name": "Something", "item": 4000,
                           "reagents": [[2589, 1]]}},
        "known": {"Tester-Realm": {"Tailoring": {"recipes": {2963: True}}}},
        "items": {2996: {"name": "Bolt of Linen Cloth", "quality": 1, "sellPrice": 40}}})
    db.close()
    window.go("crafting")
    settle(window)
    page = window.pages["crafting"]
    names = {r["name"] for r in page.table.rows()}
    assert names == {"Bolt of Linen Cloth", "Something"}
    page.profession.setCurrentText("Tailoring")
    assert [r["name"] for r in page.table.rows()] == ["Bolt of Linen Cloth"]
    # section 20: price risk columns, filter and help
    keys = {c.key for c in page.table.model.cols}
    assert {"profit_conf", "chance", "vs_usual", "buy_timing"} <= keys
    assert page.profitable.findData("conf") >= 0
    assert "section 20" in page.subtitle
    page.character.setCurrentIndex(page.character.findData("Tester-Realm"))
    assert len(page.table.rows()) == 1
    row = page.table.rows()[0]
    assert row["known"] is True and "Tester (Realm)" in row["known_tip"]
    col = [c.key for c in page.table.model.cols].index("known")
    model = page.table.model
    assert model.data(model.index(0, col)) == "\u25cf"
    assert "Tester (Realm)" in model.data(model.index(0, col), Qt.ToolTipRole)
    assert [page.character.itemData(i) for i in range(page.character.count())][7:] \
        == ["Tester-Realm"]
    assert not hasattr(page, "api_button")   # the download is in Settings now
    assert hasattr(window.pages["settings"], "recipes_button")
    page.profession.setCurrentIndex(0)
    page.character.setCurrentIndex(2)   # none of my characters
    assert [r["name"] for r in page.table.rows()] == ["Something"]
    assert "None of your characters" in page.table.rows()[0]["known_tip"]
    page.character.setCurrentIndex(0)
    page.cost_max.setText("1c")
    page._filter()
    assert page.table.rows() == []
    page.cost_max.setText("nonsense")
    page._filter()
    assert "12g 50s" in page.filter_note.text()
    page.cost_max.setText("")
    page.profit_min.setText("999999g")
    page._filter()
    assert page.table.rows() == []
    page.profit_min.setText("")
    page._filter()
    assert len(page.table.rows()) == 2
    page.profession.setCurrentText("Tailoring")
    page.character.setCurrentIndex(1)   # any of my characters
    page.table.view.selectRow(0)
    page.crafts.setValue(3)
    assert page.mats.rows()[0]["need"] == 6
    assert "3 craft(s)" in page.summary.text()
    page._add_to_list()
    settle(window)
    assert [r["crafts"] for r in page.plan.rows()] == [3]
    assert page.plan_mats.rows()[0]["total"] == 6
    # several recipes at once, then change one number on the craft list
    page.profession.setCurrentIndex(0)
    page.character.setCurrentIndex(0)
    page.table.view.selectAll()
    assert len(page.table.selected()) == 2
    page.crafts.setValue(2)
    page._add_to_list()
    settle(window)
    assert sorted(r["crafts"] for r in page.plan.rows()) == [2, 2]
    page.plan.view.selectRow(0)
    page.plan_crafts.setValue(5)
    page._set_plan_crafts()
    settle(window)
    assert sorted(r["crafts"] for r in page.plan.rows()) == [2, 5]
    # the buy list goes to the characters ticked
    assert page.buyers_button.text() == "Every character"
    tester = next(a for a in page.buyers_menu.actions() if a.data() == "Tester-Realm")
    tester.setChecked(True)
    settle(window)
    assert page.buyers_button.text() == "Tester"
    conn = window.shared.data.connect() if hasattr(window.shared.data, "connect") else None
    from auction_forever import dbfiles
    conn = conn or dbfiles.connect_ro(window.shared.data.db_path)
    try:
        assert crafting.buyers(conn, window.shared.data.region) == ["Tester-Realm"]
    finally:
        conn.close()
    page.refresh()
    settle(window)
    tester = next(a for a in page.buyers_menu.actions() if a.data() == "Tester-Realm")
    assert tester.isChecked()
    everyone = page.buyers_menu.actions()[0]
    everyone.trigger()
    settle(window)
    assert page.buyers_button.text() == "Every character"


def test_every_page_has_a_data_status_light(window):
    import time

    from auction_forever.freshness import JobState

    settle(window)
    for key, _title in SIDEBAR:
        window.go(key)
        settle(window)
        end = time.time() + 10
        while window.shared.tasks and time.time() < end:  # My auctions analyses itself
            QApplication.processEvents()
            time.sleep(0.01)
        window.update_light()
        page = window.current_page()
        assert page.light_color and page.light_color[0] == "green", key
        assert page.light.toolTip().startswith("Green")
    state = {"stats": JobState(running=True, writing=True, step="publishing the new statistics",
                               since=time.time() - 5)}
    window.shared.actions["work_state"] = lambda: state
    window.go("market")
    assert window.current_page().light_color[0] == "red"
    assert "publishing the new statistics" in window.current_page().light.toolTip()
    window.go("downloads")  # does not read the statistics
    assert window.current_page().light_color[0] == "green"
    state["stats"] = JobState(pending=True)
    window.go("opportunities")
    assert window.current_page().light_color[0] == "orange"


def test_log_page_switches_profiling_on_and_off(window, tmp_path):
    from auction_forever import background, profiling
    folder = tmp_path / "profiling"

    def set_profiling(on):
        background.set_profiling(folder if on else None)
        return folder

    window.shared.actions["profiling"] = set_profiling
    window.go("log")
    page = window.current_page()
    page.profile.click()
    try:
        assert profiling.active() == folder
        assert page.profile.text() == "Stop profiling" and str(folder) in page.profiling_note.text()
    finally:
        page.profile.click()
    assert profiling.active() is None and page.profile.text() == "Activate profiling"
    assert any("Profiling off" in line for line in window.shared.log_lines)


def test_my_auctions_selling_results_tab(window, monkeypatch):
    import time

    from auction_forever import ownresults, sellresults
    from auction_forever.history import HistoryDB
    from test_sellresults import SAVED, T0, _mail

    monkeypatch.setattr(sellresults, "HISTORY_DAYS", 0)   # the sample posts are old
    assert window.shared.data.region == "eu"
    db = HistoryDB(window.shared.data.db_path)
    ownresults.import_broker(db.conn, ownresults.read_broker(SAVED), "eu", now=T0)
    _mail(db, "a", T0 + 3600, "sold", 2589, 20, 1100, 1100)
    db.conn.commit()
    db.close()
    window.go("myauctions")
    page = window.pages["myauctions"]
    page.refresh()
    end = time.time() + 5
    while not page.selling.rows() and time.time() < end:
        QApplication.processEvents()
        time.sleep(0.01)
    rows = {r["item_id"]: r for r in page.selling.rows()}
    assert rows[2589]["status_text"] == "Sold" and rows[2589]["followed_text"] == "yes"
    assert page.sell_cards["posted"].value.text() == "4"
    assert page.sell_cards["extra"].value.text() not in ("", "–")
    assert any(page.tabs.tabText(i) == "Selling results (4)" for i in range(page.tabs.count()))


def test_tables_remember_their_column_order(app, tmp_path):
    from auction_forever.gui.widgets import Col, DataTable, reset_all_column_orders

    cols = [Col("a", "A"), Col("b", "B"), Col("c", "C"), Col("d", "D")]
    prefs = Prefs(tmp_path / "prefs.json")
    table = DataTable("demo", list(cols), prefs)
    assert table.column_order() == ["a", "b", "c", "d"]
    header = table.view.horizontalHeader()
    header.moveSection(3, 1)                     # drag the 4th column to 2nd place
    assert table.column_order() == ["a", "d", "b", "c"]
    assert prefs["column_order"]["demo"] == ["a", "d", "b", "c"]

    # Next launch: read from prefs.json, shown in the saved order.
    again = DataTable("demo", list(cols), Prefs(tmp_path / "prefs.json"))
    assert again.column_order() == ["a", "d", "b", "c"]
    # Sorting and data still follow the column, not the position.
    again.set_rows([{"a": 1, "b": 2, "c": 3, "d": 4}])
    logical = again.view.horizontalHeader().logicalIndex(1)
    assert again.model.index(0, logical).data() == "4"

    # A newer version adds a column and drops one: the new one goes after its
    # default neighbour, the dropped one is ignored.
    newer = [Col("a", "A"), Col("b", "B"), Col("e", "E"), Col("d", "D")]
    later = DataTable("demo", newer, Prefs(tmp_path / "prefs.json"))
    assert later.column_order() == ["a", "d", "b", "e"]

    # Back to the default order: the header menu and Settings > Window.
    again.reset_column_order()
    assert again.column_order() == ["a", "b", "c", "d"]
    assert "demo" not in again.prefs["column_order"]
    table.view.horizontalHeader().moveSection(0, 3)
    assert table.prefs["column_order"]["demo"] == ["d", "b", "c", "a"]
    reset_all_column_orders(table.prefs)
    assert table.column_order() == ["a", "b", "c", "d"]
    assert table.prefs["column_order"] == {}
    assert Prefs(tmp_path / "prefs.json")["column_order"] == {}


def test_gold_page_shows_characters_sources_and_charts(window):
    from auction_forever import goldledger, ownresults
    from auction_forever.history import HistoryDB
    from test_goldledger import SAVED, T0

    db = HistoryDB(window.shared.data.db_path)
    try:
        _raw, gold = ownresults.read_broker_file(SAVED)
        goldledger.import_gold(db.conn, gold, window.shared.data.region)
    finally:
        db.close()
    window.shared.prefs["gold_period"] = -1   # everything
    window.go("gold")
    page = window.pages["gold"]
    page.period.setCurrentIndex(page.period.findData(-1))
    page.refresh()
    settle(window)
    assert page.char_list.count() == 2 and page.chars_button.text() == "All (2)"
    assert page.cards["income"].value.text() != "–"
    assert {r["source"] for r in page.sources.rows()} >= {"ah_sale", "ah_cut", "transfer"}
    assert len(page.chars.rows()) == 2
    assert page.sold.rows() and page.bought.rows()
    assert page.balance.lines and page.balance.lines[0][0] == "Total"
    assert page.flow.buckets
    assert [page.tabs.tabText(i) for i in range(page.tabs.count())] == [
        "Overview", "By source", "Characters", "Top items", "Zones", "By day", "Ledger"]
    # one character only
    page.char_list.item(0).setCheckState(Qt.Unchecked)
    settle(window)
    assert len(page.chars.rows()) == 1
    assert isinstance(window.shared.prefs["gold_characters"], list)
    page._check_all(True)
    settle(window)
    assert window.shared.prefs["gold_characters"] is None
    page.grab()   # paint the charts
    # bars per day / per hour, and the period Today
    page.bucket.setCurrentIndex(page.bucket.findData("hour"))
    page._bucket_changed()
    settle(window)
    assert window.shared.prefs["gold_bucket"] == "hour" and page._report.bucket == "hour"
    page.period.setCurrentIndex(page.period.findData(-3))
    page._period_changed()
    settle(window)
    start, end = page._range()
    assert window.shared.prefs["gold_period"] == -3
    assert datetime.fromtimestamp(start).strftime("%H:%M:%S") == "00:00:00" and end - start <= 86400
    page.grab()
    assert T0


def test_sync_buttons_pinned_to_the_sidebar(window):
    """Download API and Import in-game sit under the page list on every page."""
    calls = []
    window.shared.actions["download"] = lambda: calls.append("download")
    window.shared.actions["ingame_check"] = lambda manual=True: calls.append("ingame")
    window.show()
    for key in ("home", "methodology"):
        window.go(key)
        QApplication.processEvents()
        assert window.sync_download.isVisible() and window.sync_addon.isVisible()
    side = window.sync_download.parentWidget()
    assert side.objectName() == "Sidebar"
    nav_bottom = window.nav.y() + window.nav.height()
    assert nav_bottom <= window.sync_download.y() < window.sync_addon.y()  # under the list
    assert window.sync_addon.geometry().bottom() <= side.height()
    window.refresh_status()
    assert window.sync_download.time.text()  # a time, "never" or "running"
    window.go("home")
    window.sync_download.clicked.emit()
    assert calls == ["download"]
    assert window.sync_download.tile.busy  # "starting..." until the download runs
    window.sync_download.clicked.emit()   # busy: shows the progress instead
    assert calls == ["download"] and window.current_page().key == "downloads"
    # No AddOns folder: the in-game button opens Settings.
    assert not window.sync_addon.tile.configured
    window.sync_addon.clicked.emit()
    assert window.current_page().key == "settings" and calls == ["download"]
    window.shared.actions["config"]().wow_addons_path = "C:/WoW/AddOns"
    window.update_sync()
    window.sync_addon.clicked.emit()
    assert calls == ["download", "ingame"]


def test_redesign_phase1_simple_view_and_decisions(window):
    """2.0 phase 1: Simple / Pro columns, the Decision column, one-line
    subtitles and no house or names switch in the top bar."""
    from auction_forever.gui.page import split_subtitle
    from auction_forever.gui.widgets import decision_text, set_pro_view

    assert split_subtitle("First part. Second part. Third.") == ("First part.",
                                                                   "Second part. Third.")
    assert split_subtitle("Only one sentence.") == ("Only one sentence.", "")
    assert decision_text("Repost lower") == "!  Repost lower"
    assert decision_text("Buy") == "+  Buy" and decision_text("Something") == "Something"
    assert decision_text(None) == ""

    # the top bar holds the search and the house as text, not the switches
    assert window.market.parent() is not None and window.market.parent() is not \
        window.search.parent()
    assert "auction house" in window.side_foot.text()

    flips = window.pages["opportunities"].table
    listed = window.pages["myauctions"].listed

    def shown(table, key):
        i = next(i for i, c in enumerate(table.cols) if c.key == key)
        return not table.view.isColumnHidden(i)

    set_pro_view(window.shared.prefs, False)
    assert flips.cols[0].key == "decision" and shown(flips, "decision")
    assert shown(flips, "flip_profit") and not shown(flips, "flip_z")
    assert not shown(listed, "expected_net") and shown(listed, "suggested")
    set_pro_view(window.shared.prefs, True)
    assert shown(flips, "flip_z") and shown(listed, "expected_net")
    assert not shown(flips, "fair_value")   # hidden by default, also in Pro
    set_pro_view(window.shared.prefs, False)
    assert window.shared.prefs["pro_columns"] is False
    # showing a column in Simple view keeps the Pro columns' own choice
    flips.set_column_visible("item_id", True)
    assert "flip_z" not in window.shared.prefs.hidden("flips")
    page = window.pages["opportunities"]
    assert page.more_label is not None and not page.more_label.isVisible()


def test_today_actions_order():
    """Today: auctions to fix first, then alerts, then what pays most."""
    from auction_forever.gui.page_home import actions

    listed = [{"tone": "red", "advice": "Repost lower", "item_id": 1, "name": "A",
               "quantity": 5, "cheaper_units": 40, "suggested": 900, "repost_net": 4000,
               "character": "Bob"},
              {"tone": "green", "advice": "Keep", "item_id": 2, "name": "B"},
              {"tone": "amber", "advice": "Wait", "item_id": 3, "name": "C"}]
    held = [{"item_id": 4, "name": "D", "units": 20, "price": 100, "value": 1900},
            {"item_id": 5, "name": "E", "units": 2, "price": 5000, "value": 9500}]
    flips = [{"item_id": 6, "name": "F", "flip_units": 10, "flip_max_buy": 50,
              "flip_resell": 90, "flip_profit": 3000}]
    alerts = [{"item_id": 7, "name": "G", "price": 10, "reason": "under 12c"}]
    rows = actions(listed, held, flips, alerts)
    assert [r["name"] for r in rows] == ["A", "G", "E", "F", "D"]
    assert rows[0]["decision"] == "Repost lower" and "40 units cheaper" in rows[0]["why"]
    assert rows[0]["go"] == "auctions" and rows[2]["go"] == "assistant"


def test_item_decision_line():
    from auction_forever.gui.page_item import decision_line

    text, tone, flip = decision_line({"rec_price": 949, "rec_prob_8h": 0.8, "rec_listing": 8})
    assert text.startswith("Sell at 9s 49c each") and "80" in text and tone == "green"
    assert flip == ""
    text, tone, _f = decision_line({"engine": "ok", "rec_why": "floor above the cheapest"})
    assert text == "Wait: floor above the cheapest" and tone == "orange"
    assert decision_line({})[0] == "Not enough sales yet to price it."
    _t, _tone, flip = decision_line({"flip_ok": 1, "flip_units": 40, "flip_max_buy": 1200,
                                     "flip_profit": 21000})
    assert flip.startswith("Buy: up to 40 units at 12s 00c or less")
def test_settings_simple_view_writes_the_advanced_settings(window):
    from auction_forever import riskpreset
    window.go("settings")
    page = window.pages["settings"]
    page.set_view(0)
    assert page.views.currentIndex() == 0 and page.prefs["settings_view"] == "simple"
    simple = page.simple
    # Normal = the recommended values
    assert simple.risk.currentData() == riskpreset.NORMAL
    simple.target.setValue(90)
    simple.sell_within.setCurrentIndex(simple.sell_within.findData(24))
    simple.craft_floor.setChecked(False)
    simple.risk.setCurrentIndex(simple.risk.findData(riskpreset.CAREFUL))
    simple.risk.activated.emit(simple.risk.currentIndex())
    values = page.analysis_values()
    assert values["sell_target"] == 0.9 and values["timing_horizon"] == 24
    assert values["craft_floor"] is False
    for key, value in riskpreset.values(riskpreset.CAREFUL).items():
        assert abs(values[key] - value) < 1e-6
    # changing one preset setting by hand in Advanced makes it Custom
    flip = next(t for t in page.analysis_tabs if t.group == "flip")
    flip.editors["flip_z"].setValue(4.0)
    assert simple.risk.currentData() == riskpreset.CUSTOM
    # the tab titles carry a dot when one of their settings changed
    i = [page.tabs.tabText(n) for n in range(page.tabs.count())].index("Flipping ●")
    assert i > 0
    flip.reset_all.click()
    assert "Flipping" in [page.tabs.tabText(n) for n in range(page.tabs.count())]
    assert not flip.dots["flip_z"].isVisible() and flip.changed_keys() == []
    # budget is a window preference, kept at once
    simple.budget.set_value(123456, emit=True)
    assert page.prefs["flip_budget"] == 123456
    page.save()
    assert window.saved[-1].analysis["sell_target"] == 0.9


def test_settings_advanced_search(window):
    window.go("settings")
    page = window.pages["settings"]
    page.show_advanced("kelly")
    assert page.views.currentIndex() == 1
    visible = [page.tabs.tabText(i) for i in range(page.tabs.count())
               if page.tabs.isTabVisible(i)]
    assert visible == ["Flipping"]
    flip = next(t for t in page.analysis_tabs if t.group == "flip")
    assert flip.filter("kelly") == 4
    assert "match" in page.search_result.text()
    assert page.filter("download every") >= 1
    assert page.tabs.isTabVisible(0)
    assert page.filter("zzzz no such setting") == 0
    assert page.search_result.text() == "Nothing matches"
    page.search.clear()
    assert all(page.tabs.isTabVisible(i) for i in range(page.tabs.count()))


def test_first_time_setup(window, tmp_path):
    from auction_forever.config import Config
    page = window.pages["settings"]
    assert not page.needs_setup()          # the fixture has API keys
    cfg = Config()
    page.shared.actions["config"] = lambda: cfg
    assert page.needs_setup()
    wizard = page.open_setup()
    folder, addons, api, scan = wizard.steps
    assert not folder.isComplete()
    addons_dir = tmp_path / "World of Warcraft" / "_forever_" / "Interface" / "AddOns"
    addons_dir.mkdir(parents=True)
    folder.path.setText(str(addons_dir))
    assert folder.isComplete()
    assert folder.validatePage()
    assert page.fields["wow_addons_path"].text() == str(addons_dir)
    assert not api.isComplete()
    api.client_id.setText("abc")
    api.secret.setText("def")
    assert api.isComplete() and api.validatePage(), api.status.text()
    assert window.saved[-1].client_id == "abc"
    assert window.saved[-1].wow_addons_path == str(addons_dir)
    assert "house" in scan.found_text() or "No scan" in scan.found_text()
    wizard.reject()
    assert page.prefs["setup_done"] and not page.needs_setup()


def test_sell_queue_from_the_app(window):
    """Phase 5 in the app: Add to sell queue (Today, My auctions, In your bags,
    item sheet) and the Sell > Sell queue page."""
    import time

    window.shared.queue_to_sell(2589, "", market=window.shared.ctx.market)
    end = time.time() + 5
    while not window.shared.data.sell_queue() and time.time() < end:
        QApplication.processEvents()
        time.sleep(0.01)
    window.go("sell/queue")
    settle(window)
    page = window.pages["sellqueue"]
    rows = page.table.rows()
    assert [(r["item_id"], r["price"]) for r in rows] == [(2589, None)]   # live price
    assert page.prices_note.isHidden()
    assert window.subnav.count() == 3
    # A second item added after the page was shown appears on it (Linen Cloth,
    # then Sungrass: the page used to keep the list of its first visit).
    window.go("home")
    settle(window)
    window.shared.queue_to_sell(8838, market=window.shared.ctx.market)
    end = time.time() + 5
    while len(window.shared.data.sell_queue()) < 2 and time.time() < end:
        QApplication.processEvents()
        time.sleep(0.01)
    window.go("sell/queue")
    settle(window)
    rows = page.table.rows()
    assert [r["item_id"] for r in rows] == [2589, 8838]
    # a price stored by an earlier version: kept, and the page says it is not used
    from auction_forever import dbfiles
    conn = dbfiles.connect(window.shared.data.db_path)
    with conn:
        conn.execute("UPDATE my_sell_queue SET price = 949 WHERE item_id = 2589")
    conn.close()
    page.refresh()
    assert not page.prices_note.isHidden()
    assert "not used for now" in page.prices_note.text()
    page._remove(rows[1])
    page._remove(rows[0])
    end = time.time() + 5
    while window.shared.data.sell_queue() and time.time() < end:
        QApplication.processEvents()
        time.sleep(0.01)
    page.refresh()
    assert page.table.rows() == []


def test_addon_version_buttons_above_the_sync_buttons(window, tmp_path):
    """One button per addon over Download API; a button only when an update waits."""
    import dataclasses

    from auction_forever import addonupdate

    window.show()
    QApplication.processEvents()
    scanner = window.addon_buttons[addonupdate.SCANNER]
    broker = window.addon_buttons[addonupdate.BROKER]
    assert scanner.isVisible() and broker.isVisible()
    assert scanner.y() < broker.y() < window.sync_download.y()
    # No AddOns folder: a click opens Settings.
    window.update_addon_buttons()
    assert scanner.tile.action == addonupdate.SETTINGS
    scanner.clicked.emit()
    assert window.current_page().key == "settings"
    folder = tmp_path / "WoW" / "_forever_" / "Interface" / "AddOns"
    (folder / addonupdate.SCANNER).mkdir(parents=True)
    (folder / addonupdate.SCANNER / f"{addonupdate.SCANNER}.toc").write_text("## Version: 1.7.0\n")
    window.shared.actions["config"]().wow_addons_path = str(folder)
    window._github_token = lambda: "tok"
    window.refresh_addon_versions()
    states = window._addon_states
    states[addonupdate.SCANNER] = dataclasses.replace(
        states[addonupdate.SCANNER], latest="1.7.0", checked_at=1.0)
    window.update_addon_buttons()
    assert scanner.tile.time == "v1.7.0" and not scanner.tile.clickable
    assert scanner.property("clickable") is False
    window.go("home")
    scanner.clicked.emit()                    # only a label: nothing happens
    assert window.current_page().key == "home" and not window.shared.tasks
    states[addonupdate.SCANNER] = dataclasses.replace(states[addonupdate.SCANNER], latest="1.8.0")
    window.update_addon_buttons()
    assert scanner.tile.clickable and scanner.tile.sub == "update to v1.8.0"
    assert scanner.property("clickable") is True


def test_validation_center_shows_historical_tests_and_readiness(window):
    window.go("validation")
    page = window.pages["validation"]
    assert window.current_page().key == "validation"
    settle(window)
    text = page.body.toPlainText()
    assert "B-15" in text and "never as one percentage" in text
    page.compute_readiness()
    for _ in range(200):
        settle(window)
        if page.ready is not None:
            break
    assert page.ready and page.ready["computed"]
    for _ in range(200):
        settle(window)
        if "Track C" in page.body.toPlainText():
            break
    assert "Track C" in page.body.toPlainText()
    assert page.ready_button.isEnabled()


def test_validation_center_readiness_failure_restores_the_button(window, monkeypatch):
    from auction_forever import validationcenter

    def boom(*_a, **_k):
        raise RuntimeError("readiness exploded")
    monkeypatch.setattr(validationcenter, "readiness", boom)
    window.go("validation")
    page = window.pages["validation"]
    settle(window)
    page.compute_readiness()
    assert not page.ready_button.isEnabled()
    for _ in range(200):
        settle(window)
        if page.ready is not None:
            break
    assert page.ready_button.isEnabled()
    assert page.ready.get("error") and "failed" in page.body.toPlainText()


def test_sync_health_page_shows_states_and_what_to_do(window):
    window.go("synchealth")
    page = window.pages["synchealth"]
    assert window.current_page().key == "synchealth"
    for _ in range(200):
        settle(window)
        if "Nothing is real time" in page.body.toPlainText():
            break
    text = page.body.toPlainText()
    assert "Nothing is real time" in text and "What needs you" in text
    assert "Runs (states 4 to 7)" in text and "Versions" in text
