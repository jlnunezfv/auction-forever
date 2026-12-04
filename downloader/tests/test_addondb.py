"""addon.db: the in-game and your own data in their own file (dbfiles.py),
and the split of a database made before it existed."""

import sqlite3
from datetime import datetime, timezone

from auction_forever import backup, dbfiles
from auction_forever.history import HistoryDB, addon_tx
from auction_forever.market import WatchlistStore
from test_kpis import ALLIANCE, _market


def _tables(path):
    conn = sqlite3.connect(path)
    try:
        return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    finally:
        conn.close()


def _own_data(db):
    """A little of everything addon.db keeps."""
    c = db.conn
    c.execute("INSERT INTO addon_scans (scan_id, region, started_at) VALUES ('s1', 'eu', 1)")
    c.executemany("INSERT INTO addon_auctions (scan_id, row_no, item_id, quantity, seller)"
                  " VALUES ('s1', ?, 2589, 1, ?)", [(1, None), (2, "Me-Realm")])
    c.execute("INSERT INTO my_auction_results (region, character, mail_key, received_at,"
              " outcome, item_id, quantity, imported_at)"
              " VALUES ('eu', 'Me', 'k1', 5, 'sold', 2589, 1, 6)")
    c.commit()
    WatchlistStore(db.path).add(4306)


def _rows(path):
    conn = dbfiles.connect(path)
    try:
        return {t: sorted(conn.execute(f"SELECT * FROM {t}").fetchall(), key=repr)
                for t in ("addon_scans", "addon_auctions", "my_auction_results", "watchlist")}
    finally:
        conn.close()


def test_a_new_database_keeps_your_data_in_addon_db(tmp_path):
    path = tmp_path / "history.db"
    db = HistoryDB(path)
    assert set(db.parts) == {"stats", "addon"}
    _own_data(db)
    db.close()
    assert set(dbfiles.ADDON_TABLES) <= _tables(tmp_path / "addon.db")
    assert not _tables(path) & set(dbfiles.ADDON_TABLES)
    assert not dbfiles.needs_split(path, "addon")
    assert 4306 in _rows(path)["watchlist"][0]


def test_a_database_of_the_version_before_is_split_after_a_backup(tmp_path):
    path = tmp_path / "history.db"
    db = HistoryDB(path, split_new="stats")  # stats.db only: the layout before addon.db
    assert db.parts == ("stats",)
    _market(db, ALLIANCE, hours=3)
    _own_data(db)
    db.close()
    assert dbfiles.needs_split(path, "addon") and not dbfiles.needs_split(path, "stats")
    assert not (tmp_path / "addon.db").exists()
    before = _rows(path)
    text = backup.split_database(path, tmp_path / "backups")
    assert "addon.db" in text and "backup made before" in text
    assert not dbfiles.needs_split(path, "addon")
    assert not _tables(path) & set(dbfiles.ADDON_TABLES)
    assert _rows(path) == before
    # The app opens it with the three files, and new rows go to addon.db.
    db = HistoryDB(path)
    assert set(db.parts) == {"stats", "addon"}
    db.prune_ingame(1, datetime.now(timezone.utc))
    db.close()
    assert _rows(path)["addon_auctions"] == [("s1", 2) + before["addon_auctions"][1][2:]]
    # The next backups copy addon.db too, and delete it with the rest.
    r = backup.make_backup(path, tmp_path / "b", check=True)
    assert r.check == "ok"
    assert len(list((tmp_path / "b").glob("addon-*.db"))) == 1


def test_the_addon_import_writes_while_a_download_holds_its_lock(tmp_path):
    path = tmp_path / "history.db"
    HistoryDB(path).close()
    download = HistoryDB(path)
    addon_job = HistoryDB(path)
    addon_job.conn.execute("PRAGMA busy_timeout=0")
    from auction_forever.history import write_tx
    with write_tx(download.conn):
        download.conn.execute("INSERT OR REPLACE INTO meta VALUES ('x', '1')")
        with addon_tx(addon_job.conn):  # would fail at once if it had to wait
            addon_job.conn.execute("INSERT INTO addon_scans (scan_id, region, started_at)"
                                   " VALUES ('s2', 'eu', 1)")
    assert addon_job.conn.execute("SELECT COUNT(*) FROM addon_scans").fetchone()[0] == 1
    download.close()
    addon_job.close()


def test_schema_script_puts_your_tables_in_addon():
    script = ("CREATE TABLE IF NOT EXISTS my_buys (a);\n"
              "CREATE UNIQUE INDEX IF NOT EXISTS ix_b\n    ON my_buys (a);\n"
              "CREATE TABLE IF NOT EXISTS item_kpis (a);\n"
              "CREATE TABLE IF NOT EXISTS snapshots (a);\n")
    out = dbfiles.schema_script(script, ("stats", "addon"))
    assert "TABLE IF NOT EXISTS addon.my_buys" in out and "addon.ix_b ON my_buys" in out
    assert "stats.item_kpis" in out and "TABLE IF NOT EXISTS snapshots" in out
    assert dbfiles.schema_script(script, ("stats",)).count("addon.") == 0
