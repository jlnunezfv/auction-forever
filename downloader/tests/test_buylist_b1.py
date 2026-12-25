"""PR B1 (report 45, decisions 2, 7, 10 and 13): the automatic buy list is off
by default, takes only flips that pass every guarantee when turned on, never
brings back what you removed, never widens a limit you set, and the "Prepared
for addon" view is exactly what the export writes."""

from __future__ import annotations

import os
from types import SimpleNamespace as NS

import pytest

from auction_forever import broker_export as be
from auction_forever import buylist, flipping, flipsupport, tuning
from auction_forever.history import HistoryDB
from auction_forever.market import WatchlistStore


@pytest.fixture(autouse=True)
def unlocked(monkeypatch):
    """Report 45 §18: automatic flips are locked (autoflip_lock.LOCKED). These
    tests check the rules that apply once the lock is lifted, so they lift it
    here, for the test only."""
    from auction_forever import autoflip_lock
    monkeypatch.setattr(autoflip_lock, "LOCKED", False)

REGION, HOME, OTHER = "eu", "pve_horde", "pvp_alliance"
NOW = 1_797_700_000
H = 3600


@pytest.fixture
def env(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    yield NS(db=db, conn=db.conn, path=db.path)
    db.close()


@pytest.fixture
def auto_on(monkeypatch):
    monkeypatch.setattr(flipping, "AUTO_BUY_LIST", True)
    monkeypatch.setattr(buylist, "AUTO_BUDGET", 10**9)
    monkeypatch.setattr(buylist, "AUTO_MAX_AGE_H", 6.0)
    monkeypatch.setattr(buylist, "EXCLUDE_DAYS", 7)
    monkeypatch.setattr(flipsupport, "ENABLED", True)


def scan(conn, at, house=1, faction="horde", kind="pve"):
    conn.execute("INSERT OR REPLACE INTO houses (region, house_id, name, faction, server_type)"
                 " VALUES (?,?,?,?,?)", (REGION, house, f"H{house}", faction, kind))
    conn.execute("INSERT INTO snapshots (region, house_id, taken_at, auctions) VALUES (?,?,?,1)",
                 (REGION, house, at))
    conn.commit()


def flip(conn, item, scope=HOME, grade="A", support="supported", computed_at=NOW - H,
         max_buy=100, units=10, profit=1000, ok=1, suffix="", data_at: int | None | str = "run"):
    """A flip row as a statistics run writes it; `data_at` = the scan the run
    read (item_kpis.snapshot_at, PR A0), by default an hour before the run;
    None = unknown (a row computed before PR A0)."""
    if data_at == "run":
        data_at = computed_at - H
    cols = {"region": REGION, "scope": scope, "item_id": item, "suffix": suffix,
            "computed_at": computed_at, "snapshot_at": data_at, "window_hours": 168,
            "grade": grade, "flip_ok": ok,
            "flip_max_buy": max_buy, "flip_units": units, "flip_resell": max_buy * 2,
            "flip_profit": profit, "flip_support": support, "price_24h_80": max_buy * 2,
            "p50": max_buy * 2}
    conn.execute(f"INSERT OR REPLACE INTO item_kpis ({','.join(cols)}) VALUES"
                 f" ({','.join('?' * len(cols))})", tuple(cols.values()))
    conn.commit()


def sent(conn, now=NOW):
    return [(r["market"], r["itemID"], r["source"]) for r in be.shopping(conn, REGION, HOME, now)]


def held(conn, now=NOW):
    return {b["itemID"]: b["reason"] for b in buylist.plan(conn, REGION, HOME, now)[1]}


# -- off by default -----------------------------------------------------------------------
def test_off_by_default_nothing_automatic_is_exported(env):
    assert flipping.AUTO_BUY_LIST is False
    scan(env.conn, NOW - 2 * H)
    flip(env.conn, 10)
    data = be.collect(env.conn, REGION, HOME, NOW)
    assert data["shopping"] == []
    rows, blocked = buylist.plan(env.conn, REGION, HOME, NOW)
    assert rows == [] and blocked == []


def test_tuning_targets_the_new_settings():
    d = tuning.defaults()
    assert d["flip_auto_buy_list"] is False and d["flip_auto_budget"] == 0
    assert d["flip_auto_max_age"] == 6.0 and d["flip_exclude_days"] == 0
    keep = (buylist.AUTO_BUDGET, buylist.AUTO_MAX_AGE_H, buylist.EXCLUDE_DAYS,
            flipping.AUTO_BUY_LIST)
    try:
        tuning.apply({"flip_auto_buy_list": True, "flip_auto_budget": 5000,
                      "flip_auto_max_age": 3, "flip_exclude_days": 0})
        assert flipping.AUTO_BUY_LIST is True and buylist.AUTO_BUDGET == 5000
        assert buylist.AUTO_MAX_AGE_H == 3 and buylist.EXCLUDE_DAYS == 0
    finally:
        tuning.apply({})
        (buylist.AUTO_BUDGET, buylist.AUTO_MAX_AGE_H, buylist.EXCLUDE_DAYS,
         flipping.AUTO_BUY_LIST) = keep


# -- every guarantee, one at a time ---------------------------------------------------------
def test_a_flip_passing_every_guarantee_is_sent(env, auto_on):
    scan(env.conn, NOW - 2 * H)
    flip(env.conn, 10)
    assert sent(env.conn) == [(HOME, 10, "flip")]


@pytest.mark.parametrize("kwargs, reason", [
    ({"scope": OTHER}, "Not your auction house"),
    ({"grade": "B"}, "Confidence B"),
    ({"support": "low_volume"}, "Recent support of the resale price not confirmed"),
    ({"support": None}, "not confirmed (unknown)"),
    ({"units": 0}, "No number of units"),
])
def test_each_guarantee_holds_a_flip_back_with_its_reason(env, auto_on, kwargs, reason):
    scan(env.conn, NOW - 2 * H)
    scan(env.conn, NOW - 2 * H, house=2, faction="alliance", kind="pvp")
    flip(env.conn, 10, **kwargs)
    assert sent(env.conn) == []
    assert reason in held(env.conn)[10]


def test_support_check_off_means_no_automatic_flip(env, auto_on, monkeypatch):
    monkeypatch.setattr(flipsupport, "ENABLED", False)
    scan(env.conn, NOW - 2 * H)
    flip(env.conn, 10)
    assert sent(env.conn) == [] and "cannot be checked" in held(env.conn)[10]


def test_old_market_data_holds_the_flip_back(env, auto_on):
    scan(env.conn, NOW - 7 * H)
    # a fresh run over an old scan (F9)
    flip(env.conn, 10, computed_at=NOW - H, data_at=NOW - 7 * H)
    assert sent(env.conn) == [] and "7.0 h old" in held(env.conn)[10]


def test_unknown_data_age_holds_the_flip_back(env, auto_on):
    scan(env.conn, NOW - 2 * H)          # a scan in the database is not the run's
    flip(env.conn, 10, data_at=None)     # computed before PR A0
    assert sent(env.conn) == [] and "unknown" in held(env.conn)[10]


def test_a_scan_newer_than_the_run_does_not_make_it_fresh(env, auto_on):
    scan(env.conn, NOW - 10 * H)
    scan(env.conn, NOW - 10)                    # after the run: not the data it used
    flip(env.conn, 10, computed_at=NOW - 5 * H, data_at=NOW - 10 * H)
    assert sent(env.conn) == [] and "10 h old" in held(env.conn)[10]


def test_a_late_download_of_an_earlier_scan_does_not_make_it_fresh(env, auto_on):
    """Review of PR A0, P1-1: a scan downloaded AFTER the run but taken BEFORE
    it (Blizzard's Last-Modified < computed_at) is not the run's either: the
    age is the scan the run recorded, never looked up in the database."""
    scan(env.conn, NOW - 21 * H)
    flip(env.conn, 10, computed_at=NOW - 2 * H, data_at=NOW - 21 * H)
    scan(env.conn, NOW - 3 * H)                 # registered now, taken before the run
    assert sent(env.conn) == [] and "21 h old" in held(env.conn)[10]
    from auction_forever import broker_export
    snap = broker_export.collect(env.conn, REGION, HOME, now=NOW)["markets"][HOME]
    assert snap["marketSnapshotAt"] == NOW - 21 * H   # the same age as Data.lua's


def test_clock_skew_within_the_tolerance_is_not_unknown(env, auto_on, monkeypatch, caplog):
    """Review of PR A0, P2-4: Blizzard's scan time a few minutes after this
    PC's run time is clock skew; beyond the tolerance it is unknown, logged."""
    from auction_forever import broker_export
    monkeypatch.setattr(broker_export, "CLOCK_TOLERANCE_H", 0.25)
    monkeypatch.setattr(broker_export, "_skew_logged", set())
    assert broker_export._scan_of(NOW + 600, NOW) == NOW
    with caplog.at_level("WARNING", logger="auction_forever.broker_export"):
        assert broker_export._scan_of(NOW + 1800, NOW) is None
    assert "clock tolerance" in caplog.text
    flip(env.conn, 10, computed_at=NOW - H, data_at=NOW - H + 300)
    assert sent(env.conn) == [(HOME, 10, "flip")]


def test_budget_zero_sends_nothing_and_budget_takes_best_profit_first(env, auto_on,
                                                                      monkeypatch):
    scan(env.conn, NOW - 2 * H)
    flip(env.conn, 10, max_buy=100, units=10, profit=500)     # costs 1,000
    flip(env.conn, 11, max_buy=100, units=10, profit=900)     # costs 1,000
    monkeypatch.setattr(buylist, "AUTO_BUDGET", 0)
    assert sent(env.conn) == [] and "No budget" in held(env.conn)[10]
    monkeypatch.setattr(buylist, "AUTO_BUDGET", 1500)
    assert sent(env.conn) == [(HOME, 11, "flip")]
    assert "Over the budget" in held(env.conn)[10]


# -- decision 10: a manual limit is never widened; removing excludes ------------------------
def test_manual_entry_is_sent_instead_of_the_flip_and_the_flip_is_shown_held(env, auto_on):
    scan(env.conn, NOW - 2 * H)
    flip(env.conn, 10, max_buy=59, units=4302)
    WatchlistStore(env.path).add_shopping(REGION, HOME, 10, "", 40, 100)
    rows = be.shopping(env.conn, REGION, HOME, NOW)
    assert [(r["maxPrice"], r["units"], r["source"]) for r in rows] == [(40, 100, "list")]
    assert "never widens a limit you set" in held(env.conn)[10]


def test_exclusion_lasts_until_re_added_or_expired_not_a_new_run(env, auto_on, monkeypatch):
    scan(env.conn, NOW - 2 * H)
    flip(env.conn, 10)
    store = WatchlistStore(env.path)
    store.add_shopping(REGION, HOME, 10, "", 40, 100)
    store.remove_shopping(REGION, HOME, 10, "")
    (at,) = env.conn.execute("SELECT excluded_at FROM buy_exclusions").fetchone()
    scan(env.conn, at - 2 * H)
    flip(env.conn, 10, computed_at=at - H)
    assert sent(env.conn, at + 60) == []
    assert "You removed it" in held(env.conn, at + 60)[10]
    # a new statistics run with the same flip does not end it
    scan(env.conn, at)
    flip(env.conn, 10, computed_at=at + 30, max_buy=120)
    assert sent(env.conn, at + 60) == []
    # it runs out after EXCLUDE_DAYS
    later = at + 7 * 86400 + 60
    scan(env.conn, later - 60)
    flip(env.conn, 10, computed_at=later - 30)
    assert sent(env.conn, later) == [(HOME, 10, "flip")]
    # 0 days: only adding it again ends it
    monkeypatch.setattr(buylist, "EXCLUDE_DAYS", 0)
    assert sent(env.conn, later) == []
    store.add_shopping(REGION, HOME, 10, "", 40, 100)
    assert env.conn.execute("SELECT COUNT(*) FROM buy_exclusions").fetchone()[0] == 0
    store.remove_shopping(REGION, HOME, 10, "")
    env.conn.execute("DELETE FROM buy_exclusions")
    env.conn.commit()
    assert sent(env.conn, later) == [(HOME, 10, "flip")]


def test_exclusions_are_shown_even_with_the_automatic_list_off(env):
    store = WatchlistStore(env.path)
    store.add_shopping(REGION, HOME, 10, "", 40, 100)
    store.remove_shopping(REGION, HOME, 10, "")
    rows, blocked = buylist.plan(env.conn, REGION, HOME)
    assert rows == [] and [b["itemID"] for b in blocked] == [10]
    assert blocked[0]["source"] == "excluded"


# -- decision 7: crafting is never blocked by flip checks or a resale exclusion --------------
def test_craft_reagent_not_blocked_by_flip_checks_or_resale_exclusion(tmp_path, auto_on):
    from test_crafting import make_db

    from auction_forever import crafting
    db = make_db(tmp_path)
    c = db.conn
    crafting.set_queue(c, REGION, HOME, 2963, 4, now=1767225000)
    c.execute("UPDATE item_kpis SET flip_ok = 1, grade = 'C', flip_support = 'low_volume',"
              " flip_max_buy = 90, flip_units = 500, flip_resell = 150"
              " WHERE region = 'eu' AND scope = ? AND item_id = 2589", (HOME,))
    c.commit()
    store = WatchlistStore(db.path)
    store.add_shopping(REGION, HOME, 2589, "", 10, 5)
    store.remove_shopping(REGION, HOME, 2589, "")   # a resale exclusion
    linen = [r for r in be.shopping(c, REGION, HOME) if r["itemID"] == 2589]
    assert [r["source"] for r in linen] == ["craft"]
    db.close()


# -- the Prepared for addon view is the export ------------------------------------------------
def test_prepared_view_matches_the_export_exactly(env, auto_on, tmp_path):
    scan(env.conn, NOW - 2 * H)
    scan(env.conn, NOW - 2 * H, house=2, faction="alliance", kind="pvp")
    flip(env.conn, 10)
    flip(env.conn, 11, grade="C")
    flip(env.conn, 12, scope=OTHER)
    store = WatchlistStore(env.path)
    store.add_shopping(REGION, HOME, 13, "", 40, 100, note="mine")
    store.add_shopping(REGION, HOME, 14, "", 40, 100)
    store.remove_shopping(REGION, HOME, 14, "")
    env.conn.execute("INSERT INTO sync_publish_log (generated_at, written_at, outcome)"
                     " VALUES (?, ?, 'written')", (NOW - 100, NOW - 90))
    env.conn.commit()
    view = buylist.prepared(env.conn, REGION, HOME, NOW)
    exported = be.collect(env.conn, REGION, HOME, NOW)["shopping"]
    assert view["rows"] == exported == be.shopping(env.conn, REGION, HOME, NOW)
    grouped = [r for key, _ in buylist.GROUPS if key != "blocked" for r in view["groups"][key]]
    assert sorted(map(repr, grouped)) == sorted(map(repr, exported))
    assert [r["itemID"] for r in view["groups"]["list"]] == [13]
    assert [r["itemID"] for r in view["groups"]["flip"]] == [10]
    assert sorted(b["itemID"] for b in view["groups"]["blocked"]) == [11, 12, 14]
    assert all(b["reason"] for b in view["groups"]["blocked"])
    assert view["auto"] is True and view["last_written"] == NOW - 90
    # and the Lua written has exactly those entries
    lua = be.to_lua(be.collect(env.conn, REGION, HOME, NOW))
    block = lua.split("  shopping = {", 1)[1].split("\n  },", 1)[0]
    assert block.count("itemID = ") == len(exported) == 2


# -- the one-time switch and notice (decisions 2 and 13) --------------------------------------
def test_migrate_turns_it_off_once_and_a_later_on_sticks():
    kept, changed = buylist.migrate({"flip_auto_buy_list": True, "flip_z_min": 3}, False)
    assert changed and kept == {"flip_z_min": 3}
    assert tuning.clean(kept)["flip_auto_buy_list"] is False
    # after the switch an ON chosen in Settings is stored (it differs from the default)
    kept, changed = buylist.migrate({"flip_auto_buy_list": True}, True)
    assert not changed and tuning.clean(kept)["flip_auto_buy_list"] is True
    assert buylist.migrate({}, False) == ({}, False)


def test_notice_text_says_what_why_where_and_reload():
    t = buylist.NOTICE_TEXT
    for part in ("turns off", "Why", "locked", "Send to addon", "/reload",
                 "crafting reagents are sent as before", "Prepared for addon"):
        assert part in t


os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def _window(tmp_path, cfg):
    pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)
    from PySide6.QtWidgets import QApplication

    from auction_forever.gui.core import Shared
    from auction_forever.gui.main_window import MainWindow
    from auction_forever.prefs import Prefs
    from test_market import make_db

    QApplication.instance() or QApplication([])
    data = make_db(tmp_path)
    prefs = Prefs(tmp_path / "prefs.json")
    shared = Shared(data.db_path, prefs)
    saved = []
    shared.actions.update({"config": lambda: cfg, "save_config": lambda c: saved.append(c) or "",
                           "interval": lambda: 15, "progress": lambda: None})
    return MainWindow(shared), saved, prefs


def test_notice_once_for_an_existing_installation(tmp_path):
    from PySide6.QtWidgets import QApplication

    from auction_forever.config import Config
    cfg = Config(client_id="id", client_secret="secret",
                 analysis={"flip_auto_buy_list": True})
    window, saved, prefs = _window(tmp_path, cfg)
    try:
        QApplication.processEvents()   # the start-up timers run
        assert prefs[buylist.PREF_KEY] is True
        assert window.b1_notice.text() == buylist.NOTICE_TEXT
        assert saved and "flip_auto_buy_list" not in saved[-1].analysis
        window.b1_notice.close()
        assert window.auto_buy_list_notice() is False   # only once
    finally:
        window.close()


def test_no_notice_on_a_new_installation(tmp_path):
    from PySide6.QtWidgets import QApplication

    from auction_forever.config import Config
    window, saved, prefs = _window(tmp_path, Config())
    try:
        QApplication.processEvents()   # First-time setup opens; no notice
        assert prefs[buylist.PREF_KEY] is True and not hasattr(window, "b1_notice")
        assert saved == []
    finally:
        window.close()


# -- Add anyway (decision 7) ------------------------------------------------------------------
def test_add_anyway_keeps_the_skip_reason_as_a_manual_exception(env):
    from auction_forever.gui.page_portfolio import exception_note, skip_reason
    assert skip_reason({"decision": "Buy", "flip_why": "x"}) == ""
    assert skip_reason({"flip_why": "x"}) == ""           # not a Flips row
    why = skip_reason({"decision": "Skip", "flip_why": "Not enough recent volume"})
    note = exception_note(why)
    assert note == "Manual exception (added anyway): Not enough recent volume"
    WatchlistStore(env.path).add_shopping(REGION, HOME, 10, "", 40, 100, note=note)
    assert env.conn.execute("SELECT note FROM my_shopping").fetchone()[0] == note
    rows = be.shopping(env.conn, REGION, HOME)
    assert [r["source"] for r in rows] == ["list"] and "note" not in rows[0]


def test_portfolio_buy_list_has_the_prepared_for_addon_tab(tmp_path):
    import time

    from PySide6.QtWidgets import QApplication

    from auction_forever.config import Config
    window, _saved, prefs = _window(tmp_path, Config(client_id="id", client_secret="secret"))
    try:
        QApplication.processEvents()
        window.b1_notice.close()
        shared = window.shared
        shared.store.add_shopping(shared.data.region, HOME, 2589, "", 40, 100, note="mine")
        page = window.pages["portfolio"]
        window.go("portfolio")
        page.refresh()
        end = time.time() + 10
        while time.time() < end and not page.prepared.rows():
            QApplication.processEvents()
            time.sleep(0.01)
        rows = page.prepared.rows()
        assert [(r["group"], r["item_id"]) for r in rows] == [("Added by you", 2589)]
        assert [t for t in (page.buy_tabs.tabText(i) for i in range(page.buy_tabs.count()))] \
            == ["Your buy list", "Prepared for addon"]
        info = page.prepared_info.text()
        assert "Automatic flips: off" in info and "Added by you: 1" in info
        assert "Sent" not in info
        page.tabs.setCurrentWidget(page.buy_tabs)
        page.buy_tabs.setCurrentIndex(1)
        assert page.main_table() is page.prepared
    finally:
        window.close()


# -- independent review of PR B1 ------------------------------------------------------------
def test_by_default_an_exclusion_never_ends_by_itself(env, auto_on, monkeypatch):
    """Review P1-1 (decisions 7 and 10): a flip you removed does not come back
    by itself after some days; only adding the item again ends the exclusion."""
    monkeypatch.setattr(buylist, "EXCLUDE_DAYS", tuning.defaults()["flip_exclude_days"])
    assert buylist.EXCLUDE_DAYS == 0
    store = WatchlistStore(env.path)
    store.add_shopping(REGION, HOME, 10, "", 40, 100)
    store.remove_shopping(REGION, HOME, 10, "")
    (at,) = env.conn.execute("SELECT excluded_at FROM buy_exclusions").fetchone()
    later = at + 400 * 86400
    scan(env.conn, later - 60)
    flip(env.conn, 10, computed_at=later - 30)
    assert sent(env.conn, later) == []
    assert "You removed it" in held(env.conn, later)[10]
    store.add_shopping(REGION, HOME, 10, "", 40, 100)       # your new decision
    store.remove_shopping(REGION, HOME, 10, "")
    env.conn.execute("DELETE FROM buy_exclusions")
    env.conn.commit()
    assert sent(env.conn, later) == [(HOME, 10, "flip")]


def test_the_remove_messages_say_the_flip_stays_away(monkeypatch):
    """Review P2-4: every way of removing entries says what it does to the
    automatic flip of the same item."""
    monkeypatch.setattr(buylist, "EXCLUDE_DAYS", 0)
    assert "until you add the item again yourself (Settings" in buylist.exclusion_note()
    monkeypatch.setattr(buylist, "EXCLUDE_DAYS", 7)
    assert "or for 7 days" in buylist.exclusion_note()
    from auction_forever.gui.page_portfolio import PortfolioPage
    asked: list = []
    removed: list = []
    rows = [{"market": HOME, "item_id": 10, "suffix": "", "for_sale": "no"}]
    # the region of the rows is taken before the box (ECO-F9 review 2)
    page = NS(shopping=NS(rows=lambda: rows), _shown_region=REGION, data=NS(region=REGION),
              _remove_entries=lambda entries, region=None: removed.extend(entries),
              _confirm=lambda title, text: asked.append(text) or True)
    PortfolioPage._remove_unlisted(page)
    PortfolioPage._clear_shopping(page)
    assert len(asked) == 2 and all(buylist.exclusion_note() in t for t in asked)
    info: list = []
    from contextlib import nullcontext
    page = NS(shared=NS(store=NS(remove_shopping=lambda *a: None,
                                 late=NS(pending=lambda: 0)),
                        sync=NS(batch=nullcontext)),
              data=NS(region=REGION), shop_info=NS(setText=info.append), refresh=lambda: None)
    PortfolioPage._remove_entries(page, rows)
    assert buylist.exclusion_note() in info[0]


def test_settings_say_when_the_support_check_turns_the_automatic_list_into_nothing():
    """Review P2-7 (decision 2): with "Resale price must have sold recently"
    off, the automatic list sends nothing, and Settings says so next to it."""
    from PySide6.QtWidgets import QApplication
    from auction_forever.gui.settings_analysis import AnalysisTab
    QApplication.instance() or QApplication([])
    tab = AnalysisTab("flip", "Flipping.")
    note = tab.notes["flip_auto_buy_list"]
    tab.set_values({"flip_auto_buy_list": True})
    assert note.isHidden()
    tab.set_values({"flip_auto_buy_list": True, "flip_support": False})
    assert not note.isHidden() and "no flip is sent" in note.text()
    tab.set_value("flip_support", True)
    assert note.isHidden()
