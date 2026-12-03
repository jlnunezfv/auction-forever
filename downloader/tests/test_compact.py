"""The compact auctions table (compact.py): an old wide table is rebuilt in
place, the facts and the explanations stay the same."""

import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from auction_forever import compact, dbfiles, kpis
from auction_forever.dashboard_data import DashboardData
from auction_forever.downloader import House
from auction_forever.history import HistoryDB, outcome_reason

T0 = datetime(2026, 11, 1, 10, 5, tzinfo=timezone.utc)
ALLIANCE = House(110, "Alliance Auction House", "alliance", 2)
HORDE = House(113, "Horde Auction House", "horde", 2)
ORE = 3858

OLD_TABLE = """CREATE TABLE auctions_old (
    region TEXT NOT NULL, house_id INTEGER NOT NULL, auction_id INTEGER NOT NULL,
    item_id INTEGER NOT NULL, unit_price INTEGER, start_quantity INTEGER NOT NULL,
    quantity INTEGER NOT NULL, sold_quantity INTEGER NOT NULL DEFAULT 0, time_left TEXT,
    first_seen INTEGER NOT NULL, last_seen INTEGER NOT NULL, ended_at INTEGER, outcome TEXT,
    suffix TEXT, bonus_lists TEXT, modifiers TEXT, outcome_reason TEXT, cancel_signal TEXT,
    PRIMARY KEY (region, house_id, auction_id)) WITHOUT ROWID"""
OLD_INDEXES = (
    "CREATE INDEX ix_auctions_active ON auctions (region, house_id, ended_at)",
    "CREATE INDEX ix_auctions_open_item ON auctions (region, house_id, item_id)"
    " WHERE ended_at IS NULL",
    "CREATE INDEX ix_auctions_item ON auctions (region, house_id, item_id, first_seen)",
    "CREATE INDEX ix_auctions_seen ON auctions (region, house_id, last_seen, first_seen)",
)
FACTS = ("region, house_id, auction_id, item_id, unit_price, start_quantity, quantity,"
         " sold_quantity, time_left, first_seen, last_seen, ended_at, outcome, suffix,"
         " cancel_signal")


def com(auction_id, qty, price, time_left="VERY_LONG", item=ORE, bonus=None, mods=False):
    d = {"id": auction_id, "item": {"id": item}, "quantity": qty, "unit_price": price,
         "time_left": time_left}
    if bonus:
        d["item"]["bonus_lists"] = [bonus]
    if mods:
        d["item"]["modifiers"] = [{"type": 28, "value": 5239}]
    return d


def make_old_database(path):
    """A history.db as the version before the redesign saved it: the
    explanation as text in every row, the item details in the row."""
    db = HistoryDB(path)
    for house in (ALLIANCE, HORDE):
        db.record("eu", house, [com(1, 3, 500), com(2, 5, 100, bonus=12722, mods=True),
                                com(3, 1, 900, "SHORT"), com(5, 2, 70, mods=True)], T0)
        db.record("eu", house, [com(4, 3, 450), com(2, 4, 100, bonus=12722, mods=True),
                                com(5, 2, 70, mods=True)], T0 + timedelta(hours=1))
    c = db.conn
    c.execute(OLD_TABLE)
    rows = []
    for r in c.execute(f"SELECT {FACTS}, v.bonus_lists, v.modifiers, a.cancel_ref FROM auctions a"
                       " LEFT JOIN item_variants v ON v.variant_id = a.variant_id"):
        r = list(r)
        ref = r.pop()
        reason = None
        if r[11] is not None:  # ended
            reason = outcome_reason(r[12], r[8], (r[11] - r[10]) / 3600, r[14],
                                    (None, ref) if ref else None)
        rows.append(r[:14] + [r[15] or None, r[16] or None, reason, r[14]])
    c.executemany("INSERT INTO auctions_old VALUES (" + ",".join("?" * 18) + ")", rows)
    c.execute("DROP TABLE auctions")
    c.execute("DROP TABLE item_variants")
    c.execute("ALTER TABLE auctions_old RENAME TO auctions")
    for sql in OLD_INDEXES:
        c.execute(sql)
    c.commit()
    db.close()
    return rows


def facts(path):
    conn = dbfiles.connect(path)
    try:
        return sorted(conn.execute(f"SELECT {FACTS} FROM auctions"))
    finally:
        conn.close()


def test_old_table_is_rebuilt_with_the_same_facts(tmp_path):
    path = tmp_path / "history.db"
    old_rows = make_old_database(path)
    before = facts(path)
    assert compact.needs_upgrade(path)
    # The app keeps opening an old database without building the new index on it.
    db = HistoryDB(path)
    assert db.old_auctions
    assert not db.conn.execute("SELECT 1 FROM sqlite_master WHERE name='ix_auctions_ended'"
                               ).fetchone()
    db.close()

    steps = []
    text = compact.upgrade(path, lambda t, *_a: steps.append(t))
    assert "compact" in text and steps
    assert not compact.needs_upgrade(path)
    assert facts(path) == before
    conn = sqlite3.connect(path)
    names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'"
                                        " AND tbl_name='auctions'")}
    assert {"ix_auctions_ended", "ix_auctions_item", "ix_auctions_open_item"} <= names
    assert "ix_auctions_seen" not in names and "ix_auctions_active" not in names
    assert conn.execute("SELECT COUNT(*) FROM sqlite_stat1").fetchone()[0] > 0  # ANALYZE
    # The item details: one row per different pair, the auction points to it.
    assert conn.execute("SELECT COUNT(*) FROM item_variants").fetchone()[0] == 2
    # The auction that showed the cancellation is kept as a number.
    assert conn.execute("SELECT cancel_signal, cancel_ref FROM auctions WHERE house_id=110"
                        " AND auction_id=1").fetchone() == ("relist", 4)
    conn.close()

    # The detail window shows the same explanation and item details as before.
    data = DashboardData(path)
    for r in old_rows:
        if r[1] != 110:
            continue
        a = data.auction_detail("eu", 110, r[2])["auction"]
        assert a["bonus_lists"] == r[14] and a["modifiers"] == r[15]
        if r[16] is not None:
            assert a["outcome_reason"] == r[16]
            assert "\n".join(kpis.explain_auction(a)).startswith(r[16])
    assert "(auction 4)" in data.auction_detail("eu", 110, 1)["auction"]["outcome_reason"]

    # Then the file is shrunk, once.
    assert compact.vacuum_pending(path)
    assert compact.give_space_back(path).startswith("history.db is now")
    assert not compact.vacuum_pending(path)
    assert compact.give_space_back(path) == ""
    assert compact.upgrade(path) == ""


def test_downloads_keep_working_after_the_rebuild(tmp_path):
    path = tmp_path / "history.db"
    make_old_database(path)
    compact.upgrade(path)
    db = HistoryDB(path)
    assert not db.old_auctions
    # Auction 2 bought down to 1, 5 gone with a long time left (sold), 6 new.
    db.record("eu", ALLIANCE, [com(4, 3, 450), com(2, 1, 100, bonus=12722, mods=True),
                               com(6, 1, 80, mods=True)], T0 + timedelta(hours=2))
    rows = {r[0]: r[1:] for r in db.conn.execute(
        "SELECT auction_id, quantity, sold_quantity, last_seen, ended_at, outcome, variant_id"
        " FROM auctions WHERE house_id=110")}
    t2 = int((T0 + timedelta(hours=2)).timestamp())
    assert rows[2][:3] == (1, 4, t2)
    assert rows[5][3:5] == (t2, "sold")
    assert rows[6][5] == rows[5][5]  # same item details: same variant
    assert db.conn.execute("SELECT COUNT(*) FROM item_variants").fetchone()[0] == 2
    db.close()


def test_a_stopped_rebuild_goes_on_and_keeps_the_old_table(tmp_path, monkeypatch):
    path = tmp_path / "history.db"
    make_old_database(path)
    before = facts(path)
    monkeypatch.setattr(compact, "BATCH", 2)
    calls = []

    def stop_after_two(text, *_a):
        calls.append(text)
        if len(calls) == 2:
            raise KeyboardInterrupt  # the app closed half way

    with pytest.raises(KeyboardInterrupt):
        compact.upgrade(path, stop_after_two)
    assert compact.needs_upgrade(path)  # the old table is still the one in use
    assert facts(path) == before
    conn = sqlite3.connect(path)
    assert conn.execute(f"SELECT COUNT(*) FROM {compact.NEW_TABLE}").fetchone()[0] == 4
    conn.close()
    compact.upgrade(path)
    assert facts(path) == before


def test_new_database_has_the_compact_table(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    cols = {r[1] for r in db.conn.execute("PRAGMA table_info(auctions)")}
    assert {"variant_id", "cancel_ref"} <= cols
    assert not cols & {"outcome_reason", "bonus_lists", "modifiers"}
    db.close()
    assert not compact.needs_upgrade(tmp_path / "history.db")


def test_old_in_game_scans_keep_only_your_auctions(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    old, new = int(T0.timestamp()) - 10 * 86400, int(T0.timestamp())
    c = db.conn
    for scan_id, started in (("old-Horde", old), ("new-Horde", new)):
        c.execute("INSERT INTO addon_scans (scan_id, region, started_at) VALUES (?, 'eu', ?)",
                  (scan_id, started))
        c.executemany("INSERT INTO addon_auctions (scan_id, row_no, item_id, quantity, seller)"
                      " VALUES (?, ?, 1, 1, ?)",
                      [(scan_id, 1, None), (scan_id, 2, ""), (scan_id, 3, "Me-Realm")])
    c.commit()
    assert db.prune_ingame(0, T0) == 0  # 0 keeps everything
    assert db.prune_ingame(7, T0) == 2
    left = sorted(c.execute("SELECT scan_id, row_no FROM addon_auctions"))
    assert left == [("new-Horde", 1), ("new-Horde", 2), ("new-Horde", 3), ("old-Horde", 3)]
    db.close()
