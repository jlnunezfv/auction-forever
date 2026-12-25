"""UX N-20: Today of the new window (gui/page_today.py, design 30 §4 and §2.5).

* the rows are those of the classic Today (page_home.actions), row by row,
  shared out between Sell opportunities, Priority actions and the Buy summary;
* the card order (Sell first below 1440 px, Recover first on a sync error);
* no recommendation to post while Data.lua is not written or not loaded
  (Saved, Writing, /reload pending, Error); "Check in AF-Sell, then post"
  with "load not confirmed" (D-06);
* the same sync text on the top bar, Today's strip, the Sync card and
  Data › Status; D-04 (no net realised profit, no capital at cost; the
  Investments card is hidden, D-F2-05);
* Queue and Review sell list use the classic functions with the rows' own
  market; a region change after the rows were read writes nothing (D-F2-06,
  the stamped-region pattern of PR #186);
* the detail panel (Enter) and Esc; the classic window keeps its own Today.

Offscreen, fictitious data only (tmp_path)."""

from __future__ import annotations

import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QPushButton  # noqa: E402

from auction_forever import fmt  # noqa: E402
from auction_forever.gui import d04, nav, page_today  # noqa: E402
from auction_forever.gui.main_window import MainWindow  # noqa: E402
from auction_forever.gui.page_home import HomePage, actions  # noqa: E402
from auction_forever.gui.page_today import (QUEUE, TodayPage, card_order,  # noqa: E402
                                            next_safe_action, priority_actions, risks,
                                            split_rows)
from auction_forever.gui.ui.lists import RISK_ORDER  # noqa: E402
from auction_forever.gui.widgets import cell_text, set_pro_view  # noqa: E402
from auction_forever.gui.ui.sync import (ERROR, LOADED, PENDING, SAVED, UNKNOWN,  # noqa: E402
                                         WRITING, SyncModel)
from test_shell import build, dispose, settled  # noqa: E402

MARKET = "pve_alliance"
OTHER = "pve_horde"


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


# -- fictitious rows ----------------------------------------------------------------------
def held_rows():
    return [
        {"item_id": 2589, "suffix": "", "name": "Linen Cloth", "units": 200,
         "sell_market": MARKET, "price": 600, "value": 110_000, "sell_prob_24h": 0.62},
        {"item_id": 4306, "suffix": "", "name": "Silk Cloth", "units": 40,
         "sell_market": MARKET, "price": 1500, "value": 57_000, "sell_prob_24h": 0.4},
        {"item_id": 4338, "suffix": "", "name": "Mageweave Cloth", "units": 12,
         "sell_market": None, "price": 2500, "value": 28_500, "sell_prob_24h": None},
    ]


def listed_rows():
    return [{"tone": "red", "advice": "Repost lower", "item_id": 2589, "suffix": "",
             "name": "Linen Cloth", "quantity": 20, "market_key": MARKET,
             "character": "Fictitious", "cheaper_units": 30, "suggested": 550,
             "repost_net": 10_000},
            {"tone": "amber", "advice": "Priced low", "item_id": 4306, "suffix": "",
             "name": "Silk Cloth", "quantity": 5, "market_key": MARKET,
             "character": "Fictitious", "undercut": "Cheapest", "suggested": 1600,
             "expected_net": 7600},
            {"tone": "green", "advice": "Wait", "item_id": 1, "name": "Not shown"}]


def flip_rows():
    return [{"item_id": 2592, "suffix": "", "name": "Wool Cloth", "flip_units": 10,
             "flip_resell": 900, "flip_max_buy": 400, "flip_profit": 3000, "flip_ok": 1}]


def fake_load(held=None, queue=(), offered=1, held_back=2, data_time=None):
    def load(_params):
        return {"totals": (data_time or time.time() - 60, 0, 0), "ingame": None,
                "deals": [dict(r) for r in flip_rows()], "offered": offered,
                "held_back": held_back,
                "summary": {"cash": 123_456, "value": 195_500, "sales": 200_000},
                "held": [dict(r) for r in (held_rows() if held is None else held)],
                "queue": [dict(e) for e in queue]}
    return load


def model(stage: str, changes: int = 0) -> SyncModel:
    m = SyncModel()
    m.stage = stage
    m.changes = changes
    m.revision = 3
    m.written_at = time.time() - 120
    if stage == ERROR:
        m.error = "The game holds the file."
    return m


def queue_entry(name="Mageweave Cloth", units=200, price=None, age_s=0.0):
    now = time.time()
    return {"market": MARKET, "item_id": 4338, "suffix": "", "name": name, "units": units,
            "price": price, "added_at": now - age_s, "armed_at": now - age_s}


@pytest.fixture
def window(qapp, tmp_path):
    w = build(tmp_path)
    w.resize(1600, 1000)
    w.show()
    settled(w)
    yield w
    dispose(w)


def today(window, monkeypatch, **load) -> TodayPage:
    page = window.pages["today"]
    monkeypatch.setattr(page, "_load", fake_load(**load))
    window.shared.my_listed = listed_rows()
    window.go("today/today")
    page.refresh()
    settled(window)
    QApplication.processEvents()
    return page


def set_stage(window, stage: str, changes: int = 0) -> None:
    tracker = window.sync_tracker
    tracker.observer.model = model(stage, changes)
    window._sync_changed()
    QApplication.processEvents()


# == pure rules ===========================================================================
def test_split_rows_is_the_classic_list_row_by_row():
    alerts_now = [{"item_id": 7, "suffix": "", "name": "Alerted", "price": 99, "reason": "below"}]
    rows = actions(listed_rows(), held_rows(), flip_rows(), alerts_now)
    parts = split_rows(rows)
    assert sorted(map(id, parts["sell"] + parts["actions"] + parts["buy"])) == sorted(map(id, rows))
    assert [r["decision"] for r in parts["sell"]] == ["Sell"] * 3
    assert [r["decision"] for r in parts["actions"]] == ["Repost lower", "Priced low", "Alert"]
    assert [r["decision"] for r in parts["buy"]] == ["Buy"]
    # each card keeps the classic order
    for part in parts.values():
        assert [rows.index(r) for r in part] == sorted(rows.index(r) for r in part)


def test_the_classic_today_rows_are_unchanged():
    """Review P1-1: actions() carries "Sells in 24 h" only for held rows that
    have it (the new Today); the classic Today's held rows (portfolio holdings,
    which never have it) give the same rows, keys and values as before."""
    classic = [{k: v for k, v in h.items() if k != "sell_prob_24h"} for h in held_rows()]
    rows = actions(listed_rows(), classic, flip_rows(), [])
    sells = [r for r in rows if r["decision"] == "Sell"]
    assert [sorted(r) for r in sells] == [sorted(
        ["decision", "item_id", "suffix", "name", "units", "market", "why", "price", "gold",
         "go"])] * 3
    assert not any("sell_prob_24h" in r for r in rows)
    new = actions(listed_rows(), held_rows(), flip_rows(), [])
    assert [{k: v for k, v in r.items() if k != "sell_prob_24h"} for r in new] == rows
    assert [r.get("sell_prob_24h") for r in new if r["decision"] == "Sell"] == [0.62, 0.4, None]


def test_card_order():
    assert card_order(1440, False) == ("actions", "risks", "sell", "buy", "sync")
    assert card_order(1439, False) == ("sell", "actions", "risks", "buy", "sync")
    for width in (853, 1439, 1440, 1920):
        assert card_order(width, True)[:2] == ("actions", "sell")
    assert "investments" not in card_order(1920, False)        # D-F2-05


@pytest.mark.parametrize("stage", [SAVED, WRITING, PENDING, ERROR])
def test_no_post_is_recommended_while_the_game_lacks_the_new_file(stage):
    view = model(stage, changes=0 if stage in (PENDING,) else 2).view()
    assert view.posts_postponed
    rows = split_rows(actions(listed_rows(), held_rows(), [], []))["actions"]
    acts = priority_actions(rows, [queue_entry()], view, None)
    posts = [a for a in acts if a.key == "post_queue" or a.verb.startswith(
        ("Repost lower", "Priced low"))]
    assert len(posts) == 3 and all(a.postponed and a.postponed_why for a in posts)
    nxt = next_safe_action(view, None, acts)
    assert not nxt.text.startswith(("Post", "Repost", "Check in AF-Sell"))
    if stage == ERROR:
        assert acts[0].verb == nxt.text == "Recover: write Data.lua again"
    if stage == PENDING:
        assert nxt.button == "I typed /reload"


def test_load_not_confirmed_says_check_in_af_sell_then_post():
    view = model(UNKNOWN).view()
    acts = priority_actions([], [queue_entry(), queue_entry("Silk Cloth", 20)], view, None)
    post = next(a for a in acts if a.key == "post_queue")
    assert post.verb == "Check in AF-Sell, then post: 200 Mageweave Cloth and 1 more"
    assert not post.postponed and post.button == "Open Sell queue"
    assert next_safe_action(view, None, acts).text == post.verb
    # a "Loaded" stage without the addon's receipt is never taken as loaded (D-06)
    loaded = SyncModel()
    loaded.stage = LOADED
    assert priority_actions([], [queue_entry()], loaded.view(), None)[0].verb.startswith(
        "Check in AF-Sell, then post")


def test_risks_in_the_actionable_order():
    view = model(ERROR, 1).view()
    found = risks(view, 7200.0, [queue_entry("Old", price=500, age_s=20 * 86400),
                                 queue_entry("Recent", price=500, age_s=4 * 86400),
                                 queue_entry("Fresh", price=500, age_s=3600),
                                 queue_entry("Live", price=None, age_s=30 * 86400)])
    kinds = [r.kind for r in found]
    assert kinds == ["sync_error", "stale_data", "manual_price_14d", "manual_price_72h"]
    assert kinds == sorted(kinds, key=RISK_ORDER.index)
    assert not risks(model(UNKNOWN).view(), None, [queue_entry()])
    assert next_safe_action(model(UNKNOWN).view(), 7200.0, []).text == "Update market data"


# == the page in the new window =============================================================
def test_only_the_new_window_has_the_new_today(window, qapp, tmp_path):
    assert nav.NEW_ROUTES["today/today"].page == "today" and "today" in nav.SHELL_PAGES
    assert "home" not in window.pages and isinstance(window.pages["today"], TodayPage)
    window.go("today/today")
    assert window.current_page() is window.pages["today"]
    # an import marks the classic key: here it is the new page
    window.shared.mark_dirty("home")
    assert "today" in window.dirty and "home" not in window.dirty
    (tmp_path / "c").mkdir()
    classic = build(tmp_path / "c", MainWindow)
    try:
        assert isinstance(classic.pages["home"], HomePage) and "today" not in classic.pages
        classic.go("today/today")
        assert classic.current_page() is classic.pages["home"]
    finally:
        dispose(classic)


def test_an_in_game_import_refreshes_a_visible_today(window, monkeypatch, tmp_path):
    """Review P2-3: an in-game import (app.broker_imported) reads a visible
    Today again at once in the new window, as the classic window does with its
    Today; another page is only marked dirty. The classic window is unchanged."""
    from auction_forever.gui import app as gui_app
    page = today(window, monkeypatch)
    assert window.current_page() is page
    calls: list[str] = []
    monkeypatch.setattr(page, "refresh", lambda: calls.append("today"))
    assert gui_app.refresh_after_import(window) and calls == ["today"]
    window.go("buy/flips")
    settled(window)
    calls.clear()
    assert not gui_app.refresh_after_import(window) and calls == []
    (tmp_path / "c").mkdir()
    classic = build(tmp_path / "c", MainWindow)
    try:
        home = classic.pages["home"]
        seen: list[str] = []
        monkeypatch.setattr(home, "refresh", lambda: seen.append("home"))
        classic.go("today/today")
        assert gui_app.refresh_after_import(classic) and seen == ["home"]
        classic.go("buy/flips")
        seen.clear()
        assert not gui_app.refresh_after_import(classic) and seen == []
    finally:
        dispose(classic)


def test_the_page_shows_the_classic_rows(window, monkeypatch):
    page = today(window, monkeypatch)
    expected = actions(listed_rows(), held_rows(), flip_rows(), [])
    sell = [r for r in expected if r["decision"] == "Sell"]
    key = ("decision", "item_id", "name", "units", "price", "gold", "market")
    assert [tuple(r.get(k) for k in key) for r in page.table.rows()] == \
        [tuple(r.get(k) for k in key) for r in sell]
    assert [tuple(r.get(k) for k in key) for r in page.rows["actions"]] == \
        [tuple(r.get(k) for k in key) for r in expected if r["decision"] != "Sell"
         and r["decision"] != "Buy"]
    # the Buy summary: the badge's count, no row and no Accept on Today
    assert "1 flip offered" in page.buy_text.text() and "2 held back" in page.buy_text.text()
    assert not [b for b in page.cards["buy"].findChildren(QPushButton) if "Accept" in b.text()]
    assert page.cards["buy"].findChildren(type(page.locked))
    # a row of an unknown market cannot be queued (the classic queue refuses it)
    actions_col = [r["action"] for r in page.table.rows()]
    assert actions_col == [QUEUE, QUEUE, page_today.NO_QUEUE]


def test_same_sync_text_everywhere_and_d04(window, monkeypatch):
    page = today(window, monkeypatch)
    for stage in (SAVED, PENDING, ERROR, UNKNOWN):
        set_stage(window, stage, 1 if stage == SAVED else 0)
        status = window.pages["status"]
        texts = {window.signal_sync.view().short, page.strip.chip.view().short,
                 page.sync_chip.view().short, status.chip.view().short}
        assert len(texts) == 1, (stage, texts)
        assert page.strip.chip.text() == page.sync_chip.text()
    every = " ".join(w.text() for w in page.findChildren(QLabel))
    for label in d04.HIDDEN_LABELS:
        assert label not in every, label
    assert [k.label for k in page.kpis.kpis] == [d04.CASH_FLOW_7D, "Worth in your bags"]
    assert page.kpis.kpis[0].tooltip == d04.CASH_FLOW_7D_TIP
    assert "investments" not in page.cards
    assert "ECO-01" in page_today.INVESTMENTS_LATER
    window.go("results/overview")
    assert window.panels["results/overview"].isVisible()


def test_error_puts_recover_first_and_postpones_posts(window, monkeypatch):
    page = today(window, monkeypatch, queue=[queue_entry()])
    set_stage(window, ERROR, 2)
    assert page.order[:2] == ("actions", "sell")
    assert page.action_list.order[0] == "sync_recover"
    assert "post_queue" in page.action_list.postponed
    assert page.sell_note.isVisible() and page.sell_note.text() == page_today.BLOCKED_NOTE
    assert page.strip.next.full.startswith("Next safe action: Recover: write Data.lua again")
    assert page.strip.risk.full.startswith("Top risk")
    set_stage(window, UNKNOWN)
    assert page.order[0] == "actions"        # 1600 px wide: the wide order
    assert not page.sell_note.isVisible()


def test_queue_one_row_uses_the_rows_market(window, monkeypatch):
    page = today(window, monkeypatch)
    set_stage(window, UNKNOWN)
    calls = []
    real = window.shared.queue_to_sell
    monkeypatch.setattr(window.shared, "queue_to_sell",
                        lambda *a, **k: calls.append((a, k)) or real(*a, **k))
    page._queue_model_row(0)
    row = held_rows()[0]
    # after PR #186 the row's stamped region goes along too (ECO-F5)
    assert [(a, {k: v for k, v in kw.items() if k != "region"}) for a, kw in calls] == \
        [((row["item_id"], row["suffix"], row["units"]), {"market": MARKET})]
    assert calls[0][1]["region"] == "eu"    # RC1: the stamped region, always passed
    queued = window.shared.data.sell_queue()
    assert [(e["market"], e["item_id"], e["units"], e["price"]) for e in queued] == \
        [(MARKET, 2589, 200, None)]
    assert "Added to the sell queue" in window.toast_text.text()
    # the row of an unknown market is never queued
    page.queue_row(page.table.rows()[2])
    assert len(calls) == 1


def test_review_sell_list_is_the_classic_plan_after_confirm(window, monkeypatch):
    page = today(window, monkeypatch)
    asked = []
    monkeypatch.setattr(page, "confirm", lambda plan, text: asked.append(text) or False)
    assert page.review_sell_list() == 0 and window.shared.data.sell_queue() == []
    # the same plan the classic button makes from the same rows
    classic_wanted = [{"item_id": r["item_id"], "suffix": r.get("suffix") or "",
                       "units": r.get("units"), "market": r.get("market"),
                       "name": r.get("name"), "skip": None}
                      for r in actions([], held_rows(), [], [])]
    assert page.wanted() == classic_wanted
    monkeypatch.setattr(page, "confirm", lambda plan, text: asked.append(text) or True)
    assert page.review_sell_list() == 2
    assert asked[0].startswith("Queue 2 item(s)") and "Left out: 1" in asked[0]
    assert sorted(e["item_id"] for e in window.shared.data.sell_queue()) == [2589, 4306]


def test_a_region_change_after_the_read_writes_nothing(window, monkeypatch):
    """D-F2-06 (#186 ECO-F5): rows stamped with their region; at click time,
    and again after the confirmation, another active region writes nothing."""
    page = today(window, monkeypatch)
    assert page._shown_region == window.shared.data.region == "eu"
    statuses = []
    window.shared.status.connect(statuses.append)
    monkeypatch.setattr(page, "refresh", lambda: None)   # keep the old rows shown
    window.shared.data.region = "us"
    assert page.queue_row(page.table.rows()[0]) == ""
    assert page.review_sell_list() == 0
    assert any("region changed to US" in s for s in statuses)
    window.shared.data.region = "eu"
    # the region changes while the summary is open
    def confirm(plan, text):
        window.shared.data.region = "us"
        return True
    monkeypatch.setattr(page, "confirm", confirm)
    assert page.review_sell_list() == 0
    window.shared.data.region = "eu"
    assert window.shared.data.sell_queue() == []


def test_the_stamped_region_goes_to_the_write_and_the_buttons_go_off(window, monkeypatch):
    """RC1 (#188 with #186): Review sell list gives apply_queue the region the
    rows were read for, and Shared.region_changed turns Review sell list and
    the rows' Queue buttons off until the rows of the new region show."""
    page = today(window, monkeypatch)
    regions = []
    real = window.shared.apply_queue
    monkeypatch.setattr(window.shared, "apply_queue",
                        lambda plan, region=None: regions.append(region) or real(plan, region))
    monkeypatch.setattr(page, "confirm", lambda plan, text: True)
    assert page.review_sell_list() == 2 and regions == ["eu"]
    window.shared.data.sell_queue()   # (read again by the page)
    page = today(window, monkeypatch)
    monkeypatch.setattr(page, "refresh", lambda: None)   # the rows of EU stay shown
    queue_rows = [r for r in page.table.rows() if r.get("action") == QUEUE]
    page.review_button.setEnabled(True)
    page.queue_delegate.set_enabled(True)
    assert window.shared.set_region("us")
    QApplication.processEvents()
    assert not page.review_button.isEnabled()
    assert not page.queue_delegate.enabled
    # a direct call is refused at click time, and the core refuses the old region too
    calls = []
    monkeypatch.setattr(window.shared, "queue_to_sell", lambda *a, **k: calls.append(k) or "")
    for r in queue_rows:
        assert page.queue_row(r) == ""
    assert calls == []
    assert real({"new": [{"market": MARKET, "item_id": 1, "suffix": "", "units": 1}],
                 "rearm": [], "kept": [], "conflict": []}, region="eu") == 0
    window.shared.set_region("eu")


def test_a_reload_while_the_summary_is_open_writes_nothing(window, monkeypatch):
    """RC1 economic review 1 F-1: Review sell list takes the region before
    the summary. The region changes to US while it is open and the page's
    reload of US ends (restamping the page): the plan built from the EU rows
    is not written to US's sell queue."""
    page = today(window, monkeypatch)
    assert page._shown_region == "eu"
    regions = []
    real = window.shared.apply_queue
    monkeypatch.setattr(window.shared, "apply_queue",
                        lambda plan, region=None: regions.append(region) or real(plan, region))

    def confirm(plan, text):
        window.shared.set_region("us")
        page._shown_region = "us"    # what a reload ending in the box does
        return True
    monkeypatch.setattr(page, "confirm", confirm)
    monkeypatch.setattr(page, "refresh", lambda: None)
    assert page.review_sell_list() == 0
    assert all(r != "us" for r in regions)
    assert window.shared.data.sell_queue() == []      # nothing in US
    window.shared.set_region("eu")
    assert window.shared.data.sell_queue() == []      # nor in EU


def test_the_loader_reads_the_region_it_was_given(window):
    page = window.pages["today"]
    seen = []
    data = window.shared.data
    real = type(data).sell_queue

    def spy(self, market=None):
        seen.append(self.region)
        return real(self, market)
    try:
        type(data).sell_queue = spy
        page._load((window.shared.ctx, "us"))
    finally:
        type(data).sell_queue = real
    assert seen == ["us"] and data.region == "eu"


def test_detail_panel_enter_and_esc(window, monkeypatch):
    page = today(window, monkeypatch)
    view = page.table.view
    view.setFocus()
    view.setCurrentIndex(page.table.model.index(1, 0))
    page.table._activate()          # Enter
    QApplication.processEvents()
    assert page.detail.isVisible()
    assert page.detail.title.text() == "Silk Cloth"
    labels = {w.objectName(): w.text() for w in page.detail.findChildren(QLabel)}
    assert labels["detail_why"] == "in your bags, bank or mail"
    assert "detail_action" not in labels        # the Queue button is not a value (N-25 P3-2)
    assert page.detail.findChild(QPushButton, "DetailQueue") is not None
    window.escape()
    QApplication.processEvents()
    assert not page.detail.isVisible() and page.table.isVisible()
    assert view.currentIndex().row() == 1
    assert window.escape() is None and not page.escape()


def test_columns_and_analyst_sells_in_24h(window, monkeypatch):
    page = today(window, monkeypatch, held=held_rows()[:2])
    fit = page.fit
    assert fit.essential_keys() == ["decision", "name", "units", "price", "gold", "action"]
    shown = [c.key for i, c in enumerate(page.table.cols) if not page.table.view.isColumnHidden(i)]
    assert "sell_prob_24h" not in shown           # Simple view (D-F2-04)
    assert "market_name" not in shown             # one market only
    # Analyst view: the real "Pro columns" path (header menu / Settings), which
    # walks every widget of the process (review P2-4)
    set_pro_view(window.shared.prefs, True)
    QApplication.processEvents()
    shown = [c.key for i, c in enumerate(page.table.cols) if not page.table.view.isColumnHidden(i)]
    assert "sell_prob_24h" in shown
    # review P1-1: the column has the values of the held rows, as the table writes them
    col = next(c for c in page.table.cols if c.key == "sell_prob_24h")
    j = page.table.cols.index(col)
    cells = [page.table.model.index(r, j).data() for r in range(page.table.model.rowCount())]
    assert [r["name"] for r in page.table.rows()] == ["Linen Cloth", "Silk Cloth"]
    assert cells == [fmt.pct(0.62), fmt.pct(0.4)] and all(cells), cells
    assert [cell_text(col, r) for r in page.table.rows()] == cells
    set_pro_view(window.shared.prefs, False)
    QApplication.processEvents()
    shown = [c.key for i, c in enumerate(page.table.cols) if not page.table.view.isColumnHidden(i)]
    assert "sell_prob_24h" not in shown
    # rows of more than one market (or of none known): the Market column shows
    monkeypatch.setattr(page, "_load", fake_load())
    page.refresh()
    settled(window)
    shown = [c.key for i, c in enumerate(page.table.cols) if not page.table.view.isColumnHidden(i)]
    assert "market_name" in shown and page.table.rows()[2]["market_name"] == "(several)"


def test_the_pro_columns_switch_walks_only_its_own_widgets(window, monkeypatch, qapp):
    """Review P2-4: set_pro_view() (header menu "Pro columns (every table)",
    Settings' switch) no longer converts every widget of the process
    (QApplication.allWidgets(), where the CI abort happened): it walks the
    tables, analyst parts and "Pro columns" boxes registered when they were
    made, and skips the ones already deleted. Same effect on a live window."""
    import shiboken6
    from PySide6.QtWidgets import QWidget
    from auction_forever.gui.widgets import (Col, DataTable, mark_pro_only, pro_toggle,
                                             reset_all_column_orders)
    page = today(window, monkeypatch, held=held_rows()[:2])

    def forbidden():
        raise AssertionError("QApplication.allWidgets() walked")
    monkeypatch.setattr(QApplication, "allWidgets", staticmethod(forbidden))
    prefs = window.shared.prefs
    part = mark_pro_only(QWidget())
    box = pro_toggle(prefs)
    gone = DataTable("flips", [Col("a", "A"), Col("b", "B", pro=True)], prefs)
    shiboken6.delete(gone)                       # deleted before the switch: skipped
    set_pro_view(prefs, True)
    QApplication.processEvents()
    shown = [c.key for i, c in enumerate(page.table.cols) if not page.table.view.isColumnHidden(i)]
    assert "sell_prob_24h" in shown and prefs["pro_columns"] is True
    assert not part.isHidden()
    assert box.isChecked()
    set_pro_view(prefs, False)
    QApplication.processEvents()
    assert part.isHidden() and not box.isChecked()
    shown = [c.key for i, c in enumerate(page.table.cols) if not page.table.view.isColumnHidden(i)]
    assert "sell_prob_24h" not in shown
    reset_all_column_orders(prefs)                # the other walk: same registry
    assert prefs["column_order"] == {}


@pytest.mark.parametrize("pool", [True, False])
@pytest.mark.parametrize("fails", [False, True])
def test_background_work_releases_gui_objects_on_the_gui_thread(window, pool, fails):
    """Review P2-4: a page load (Shared.background) whose page goes away while
    the load runs (a window disposed, the layout switched) must not have the
    page, and the Qt objects it holds, destroyed in the worker thread: Qt
    objects are destroyed on the window's thread only. Before the fix the
    worker dropped the last reference to work / done / failed."""
    import threading
    import weakref
    gui = threading.get_ident()
    released: list[int] = []
    shown: list = []
    started = threading.Event()

    class Holder:                       # stands for a page of a window that is gone
        def __init__(self):
            self.widget = QLabel("parentless, owned by Python")

        def load(self):
            started.set()
            time.sleep(0.3)             # the page goes away meanwhile
            if fails:
                raise RuntimeError("fictitious failure")
            return 1

    holder = Holder()
    weakref.finalize(holder.widget, lambda: released.append(threading.get_ident()))
    window.shared.background(holder.load, shown.append, "fictitious load",
                             lambda m: shown.append(m), pool=pool)
    assert started.wait(5)
    del holder
    deadline = time.time() + 5
    while time.time() < deadline and not released:
        QApplication.processEvents()
        time.sleep(0.01)
    if fails:
        # pytest's log capture keeps the traceback (and so the holder): only
        # check that nothing was released in the worker
        assert set(released) <= {gui}, (released, gui)
    else:
        assert released == [gui], (released, gui)
    assert shown == (["fictitious load failed: fictitious failure"] if fails else [1])


def test_classic_today_elements_have_an_equivalent(window, monkeypatch):
    """The classic Today's elements (tests/data/nav_inventory.json, page
    "home") and where they are on the new Today."""
    page = today(window, monkeypatch)
    set_stage(window, UNKNOWN)
    buttons = {b.text() for b in page.findChildren(QPushButton)}
    assert "Review sell list\u2026" in buttons            # Queue the Sell rows (live price)
    assert "Open in My auctions" in buttons               # a Repost lower / Priced low row
    menu = [t for t, _f in page._row_menu(page.table.rows()[0])]
    assert menu == ["Queue (Price Broker, live price)", "Details", "Open the item sheet",
                    "Sell (posting assistant)"]
    assert page.table.view.horizontalHeader().contextMenuPolicy() == Qt.CustomContextMenu


def test_kpis_go_under_sell_opportunities_in_a_low_window(window, monkeypatch):
    """Below KPI_BELOW_SELL px of window height the figures follow Sell
    opportunities (the first Queue stays in view); above, they are under the
    header. The figures themselves do not change."""
    page = today(window, monkeypatch)

    def where() -> str:
        box = page.cards_box
        items = [box.itemAt(i).widget() for i in range(box.count())]
        if page.kpi_box in items:
            before = items[items.index(page.kpi_box) - 1]
            return next(k for k, card in page.cards.items() if card is before)
        return "header" if page.kpi_slot.indexOf(page.kpi_box) >= 0 else "?"

    for height, expected in ((page_today.KPI_BELOW_SELL - 40, "sell"),
                             (page_today.KPI_BELOW_SELL + 200, "header")):
        window.resize(1000, height)
        settled(window)
        page.place_cards()
        assert where() == expected, height
        assert page.kpis.isVisibleTo(window)
