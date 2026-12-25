"""Report 45 finding D-resave, interim protection (product owner, 20-12 15:18):
editing a manual buy list entry must not start its unit count again.

The addon counts the purchases of an entry from its `added` time (Buy.Since in
Price Broker Forever). Before this change, every save of the entry (a new max
price, for instance) wrote a new added_at (INSERT OR REPLACE), so the units
already bought were authorised a second time. add_shopping now keeps added_at
when the entry already exists; only removing it and adding it again starts a
new count. The per-intent counter of PR B2a (phase 2) replaces this protection.

The end-to-end case is the product owner's: authorise 100 units, buy 60, edit
the max price, export again, /reload: 40 units stay authorised. It runs the real
app export (Data.lua) into the real addon Lua with the addon test harness.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

from auction_forever import broker_export as be, dbfiles, market as market_mod
from auction_forever.history import HistoryDB
from auction_forever.market import WatchlistStore

REGION, HOME = "eu", "pve_horde"
ITEM = 2589
ADDON_TESTS = Path(__file__).resolve().parents[2] / "addon" / "tests"
T_ADD = 1_767_225_600 - 7200     # added two hours before the addon mock's clock


@pytest.fixture
def env(tmp_path, monkeypatch):
    db = HistoryDB(tmp_path / "history.db")
    folder = tmp_path / "_forever_" / "Interface" / "AddOns" / be.DATA_ADDON
    folder.parent.mkdir(parents=True)
    # one statistics row, so the export has a market (an export never writes
    # a Data.lua without prices)
    kpi = {"region": REGION, "scope": HOME, "item_id": ITEM, "suffix": "",
           "computed_at": T_ADD, "window_hours": 168, "grade": "A", "price_24h_80": 50}
    db.conn.execute(f"INSERT INTO item_kpis ({','.join(kpi)}) VALUES"
                    f" ({','.join('?' * len(kpi))})", tuple(kpi.values()))
    db.conn.commit()
    clock = [T_ADD]
    monkeypatch.setattr(market_mod.time, "time", lambda: clock[0])
    yield db, folder, clock
    db.close()


def entry_row(path):
    conn = dbfiles.connect_ro(path, timeout=30)
    try:
        return conn.execute("SELECT max_price, units, resell, note, added_at FROM my_shopping"
                            " WHERE region = ? AND market = ? AND item_id = ?",
                            (REGION, HOME, ITEM)).fetchone()
    finally:
        conn.close()


def export(path, folder) -> str:
    """Settings > Send (a read-only connection), then the Data.lua written."""
    conn = dbfiles.connect_ro(path, timeout=30)
    try:
        be.export(conn, REGION, folder, HOME)
    finally:
        conn.close()
    return (folder / "Data.lua").read_text()


def shopping_line(data_lua: str) -> str:
    return next(line for line in data_lua.splitlines() if f"itemID = {ITEM}," in line
                and "maxPrice" in line)


# -- app side -------------------------------------------------------------------------
def test_editing_an_entry_keeps_when_it_was_added(env):
    db, folder, clock = env
    store = WatchlistStore(db.path)
    assert store.add_shopping(REGION, HOME, ITEM, "", 40, 100, 80, note="first")
    clock[0] += 3600
    assert store.add_shopping(REGION, HOME, ITEM, "", 45, 100, 85, note="new price")
    assert entry_row(db.path) == (45, 100, 85, "new price", T_ADD)


def test_editing_changes_only_the_edited_values_in_data_lua(env):
    db, folder, clock = env
    store = WatchlistStore(db.path)
    store.add_shopping(REGION, HOME, ITEM, "", 40, 100, 80)
    before = shopping_line(export(db.path, folder))
    clock[0] += 3600
    store.add_shopping(REGION, HOME, ITEM, "", 45, 100, 80)
    after = shopping_line(export(db.path, folder))
    assert f"added = {T_ADD}" in before and f"added = {T_ADD}" in after
    assert before.replace("maxPrice = 40", "maxPrice = 45") == after


def test_an_empty_note_keeps_the_note_of_the_entry(env):
    db, _folder, clock = env
    store = WatchlistStore(db.path)
    store.add_shopping(REGION, HOME, ITEM, "", 40, 100, 80, note="Manual exception: B")
    store.add_shopping(REGION, HOME, ITEM, "", 45, 100, 80)
    assert entry_row(db.path)[3] == "Manual exception: B"


def test_adding_again_after_buying_everything_leaves_nothing(env):
    """Review P1-1: the app has no Edit action; adding the same item again is
    the edit. After all 100 were bought, adding 100 again leaves 0 (remove the
    entry first to start a new count)."""
    db, folder, clock = env
    store = WatchlistStore(db.path)
    store.add_shopping(REGION, HOME, ITEM, "", 40, 100, 80)
    s = _addon_session(export(db.path, folder))
    _buy(s, 100, 37)
    clock[0] = 1_767_225_600 + 600
    store.add_shopping(REGION, HOME, ITEM, "", 40, 100, 80)
    s.app_data = export(db.path, folder)
    s.reload()
    assert s.remaining(_entry(s)) == 0


def test_removing_and_adding_again_starts_a_new_count(env):
    """Report 45 B2a Q1 (proposal): removing the entry ends the decision; adding
    it again is a new one, with a new added_at."""
    db, folder, clock = env
    store = WatchlistStore(db.path)
    store.add_shopping(REGION, HOME, ITEM, "", 40, 100, 80)
    store.remove_shopping(REGION, HOME, ITEM, "")
    clock[0] += 3600
    store.add_shopping(REGION, HOME, ITEM, "", 40, 100, 80)
    assert entry_row(db.path)[4] == T_ADD + 3600


def test_a_new_entry_gets_the_time_it_was_added(env):
    db, _folder, _clock = env
    WatchlistStore(db.path).add_shopping(REGION, HOME, ITEM, "", 40, None, None)
    assert entry_row(db.path) == (40, None, None, "", T_ADD)


def test_only_add_shopping_writes_the_buy_list():
    """Guard: no other INSERT OR REPLACE into my_shopping can bring the reset back."""
    root = Path(market_mod.__file__).resolve().parent
    offenders = [p.name for p in root.rglob("*.py")
                 if re.search(r"(REPLACE|INSERT)\s+(OR\s+\w+\s+)?INTO\s+my_shopping",
                              p.read_text(encoding="utf-8"), re.I)
                 and p.name != "market.py"]
    assert offenders == []


# -- end to end: app export -> addon -> /reload -----------------------------------------
def _addon_session(data_lua: str):
    """A Price Broker Forever session (addon test harness) reading this Data.lua."""
    pytest.importorskip("lupa")
    sys.path.insert(0, str(ADDON_TESTS))
    try:
        import test_price_broker as tpb
    finally:
        sys.path.remove(str(ADDON_TESTS))

    class Session(tpb.BrokerTestCase):
        app_data = data_lua
        lift_auto_flip_lock = False      # a manual entry: the lock does not apply
        reload = tpb.BuyAndInventoryTest.reload          # /reload: SavedVariables kept
        remaining = tpb.BuyAndInventoryTest.remaining

        def runTest(self):  # pragma: no cover - never run as a test
            pass
    s = Session()
    s.setUp()
    return s


def _entry(s):
    return s.lua.eval(f"""(function()
        for _, e in ipairs(PriceBrokerForever_AppData.shopping) do
            if e.itemID == {ITEM} then return e end
        end end)()""")


def _buy(s, units, price):
    log = s.lua.eval("function(ns, e, n, p) ns.Buy.Log(e, n, p); ns.Buy.Count(e, n) end")
    log(s.ns, _entry(s), units, price)


def test_po_case_100_authorised_60_bought_edit_price_reexport_reload_40_left(env):
    db, folder, clock = env
    store = WatchlistStore(db.path)
    store.add_shopping(REGION, HOME, ITEM, "", 40, 100, 80)     # authorise 100
    s = _addon_session(export(db.path, folder))
    assert s.remaining(_entry(s)) == 100
    _buy(s, 60, 37)                                             # buy 60
    assert s.remaining(_entry(s)) == 40
    clock[0] = 1_767_225_600 + 600                              # later: edit the max price
    store.add_shopping(REGION, HOME, ITEM, "", 45, 100, 80)
    s.app_data = export(db.path, folder)                        # export again
    assert "maxPrice = 45" in shopping_line(s.app_data)
    s.reload()                                                  # /reload
    assert _entry(s).maxPrice == 45
    assert s.remaining(_entry(s)) == 40


def test_po_case_control_a_new_added_would_have_reset_the_count(env):
    """Control: the same steps with a new count authorise the 60 units already
    bought again, so the test above checks the protection and not the harness.
    Since report 45 B2a the addon counts per buy intent: a new added_at alone
    no longer resets the count (the intent id is kept); a new intent id does."""
    db, folder, clock = env
    store = WatchlistStore(db.path)
    store.add_shopping(REGION, HOME, ITEM, "", 40, 100, 80)
    s = _addon_session(export(db.path, folder))
    _buy(s, 60, 37)
    clock[0] = 1_767_225_600 + 600
    conn = db.conn
    conn.execute("UPDATE my_shopping SET max_price = 45, added_at = ? WHERE item_id = ?",
                 (clock[0], ITEM))
    conn.commit()
    s.app_data = export(db.path, folder)
    s.reload()
    assert s.remaining(_entry(s)) == 40          # B2a: the old reset is gone too
    conn.execute("UPDATE my_shopping SET intent_id = 'L-other' WHERE item_id = ?", (ITEM,))
    conn.commit()
    s.app_data = export(db.path, folder)
    s.reload()
    assert s.remaining(_entry(s)) == 100
