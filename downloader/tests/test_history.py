import sqlite3
from datetime import datetime, timedelta, timezone

from auction_forever.downloader import House
from auction_forever.history import SCHEMA_VERSION, HistoryDB, guess_outcome

T0 = datetime(2026, 11, 29, 10, 5, tzinfo=timezone.utc)
HOUSE = House(110, "Alliance Auction House", "alliance", 2)


def a(auction_id, item, qty, time_left="LONG", buyout=None, unit_price=None):
    d = {"id": auction_id, "item": {"id": item}, "quantity": qty, "time_left": time_left}
    if buyout:
        d["buyout"] = buyout
    if unit_price:
        d["unit_price"] = unit_price
    return d


def test_guess_outcome():
    assert guess_outcome("SHORT", 1) == "expired"
    assert guess_outcome("MEDIUM", 1) == "unknown"
    assert guess_outcome("LONG", 1) == "sold"
    assert guess_outcome("VERY_LONG", 1) == "sold"
    assert guess_outcome("LONG", 20) == "expired"  # PC was off for a long time
    assert guess_outcome("VERY_LONG", 20) == "unknown"


def test_history_tracks_prices_and_sales(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    first = [
        a(1, 2589, 1, "LONG", buyout=500),       # bought before next snapshot
        a(2, 2589, 1, "SHORT", buyout=900),      # expires
        a(3, 2589, 1, "MEDIUM", buyout=700),     # unknown
        a(4, 4306, 50, "VERY_LONG", unit_price=20),  # commodity, partly bought
    ]
    assert db.record("eu", HOUSE, first, T0, "lm1")
    assert not db.record("eu", HOUSE, first, T0, "lm1")  # same snapshot twice

    second = [a(4, 4306, 30, "VERY_LONG", unit_price=20), a(5, 2589, 2, "VERY_LONG", buyout=1200)]
    assert db.record("eu", HOUSE, second, T0 + timedelta(hours=1), "lm2")
    db.close()

    conn = sqlite3.connect(tmp_path / "history.db")
    sales = {r[0]: r[1:] for r in conn.execute(
        "SELECT item_id, sold, sold_value, unknown, expired FROM sales_hourly")}
    assert sales[2589] == (1, 500, 1, 1)
    assert sales[4306] == (20, 400, 0, 0)

    hour = conn.execute("SELECT hour_utc FROM v_sales_hourly LIMIT 1").fetchone()[0]
    assert hour == "2026-11-29 11:00:00"

    prices = conn.execute(
        "SELECT taken_at_utc, min_price, median_price, quantity, auctions FROM v_item_prices"
        " WHERE item_id=2589 ORDER BY taken_at_utc").fetchall()
    assert prices == [("2026-11-29 10:05:00", 500, 700, 3, 3),
                      ("2026-11-29 11:05:00", 600, 600, 2, 1)]

    daily = conn.execute("SELECT day, lowest_price, snapshots FROM v_item_prices_daily"
                         " WHERE item_id=2589").fetchone()
    assert daily == ("2026-11-29", 500, 2)
    assert conn.execute("SELECT sold FROM v_sales_monthly WHERE item_id=4306").fetchone() == (20,)
    for view in ("v_item_prices_weekly", "v_item_prices_monthly", "v_sales_daily",
                 "v_sales_weekly", "v_sales_by_hour_of_day"):
        conn.execute(f"SELECT * FROM {view}").fetchall()


def test_prune_keeps_summaries(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    db.record("eu", HOUSE, [a(1, 2589, 1, "LONG", buyout=500)], T0, "lm1")
    db.record("eu", HOUSE, [], T0 + timedelta(hours=1), "lm2")
    db.prune_auctions(30, T0 + timedelta(days=31))
    n_auctions = db.conn.execute("SELECT COUNT(*) FROM auctions").fetchone()[0]
    n_sales = db.conn.execute("SELECT COUNT(*) FROM sales_hourly").fetchone()[0]
    assert (n_auctions, n_sales) == (0, 1)


def test_prune_keeps_recent_and_listed_auctions(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    db.record("eu", HOUSE, [a(1, 2589, 1, "LONG", buyout=500)], T0, "lm1")
    db.record("eu", HOUSE, [a(2, 2589, 1, "LONG", buyout=600)], T0 + timedelta(days=20), "lm2")
    db.record("eu", HOUSE, [a(2, 2589, 1, "LONG", buyout=600), a(3, 2589, 1, "LONG", buyout=700)],
              T0 + timedelta(days=21), "lm3")
    db.prune_auctions(30, T0 + timedelta(days=51))
    ids = {r[0] for r in db.conn.execute("SELECT auction_id FROM auctions")}
    assert ids == {2, 3}  # 1 ended 31 days ago; 2 and 3 still listed


def test_repeated_download_is_not_stored_again(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    data = [a(1, 2589, 1, "LONG", buyout=500), a(2, 2589, 3, "LONG", buyout=900)]
    assert db.record("eu", HOUSE, data, T0)
    # Same auctions 15 minutes later (Blizzard has not refreshed): skipped.
    assert not db.record("eu", HOUSE, list(reversed(data)), T0 + timedelta(minutes=15))
    # One auction bought, one new: stored, compared with the first download.
    changed = [a(2, 2589, 3, "LONG", buyout=900), a(3, 2589, 1, "LONG", buyout=700)]
    assert db.record("eu", HOUSE, changed, T0 + timedelta(minutes=60))
    rows = db.conn.execute("SELECT new_auctions, ended_auctions FROM snapshots"
                           " ORDER BY taken_at").fetchall()
    assert rows == [(2, 0), (1, 1)]


def test_upgrade_removes_repeated_snapshots(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    db.record("eu", HOUSE, [a(1, 2589, 1, "LONG", buyout=500)], T0)
    db.record("eu", HOUSE, [a(1, 2589, 1, "LONG", buyout=500), a(2, 2589, 1, buyout=9)],
              T0 + timedelta(hours=1))
    # Simulate a version 2 database holding a repeated download.
    db.conn.execute("INSERT INTO snapshots (region, house_id, taken_at, auctions,"
                    " new_auctions, ended_auctions) VALUES ('eu', 110, ?, 2, 0, 0)",
                    (int((T0 + timedelta(hours=1, minutes=15)).timestamp()),))
    db.conn.execute("UPDATE meta SET value='2' WHERE key='schema_version'")
    db.conn.commit()
    db.close()
    db = HistoryDB(tmp_path / "history.db")
    assert db.conn.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0] == 2
    assert db.conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0] == str(SCHEMA_VERSION)


def test_repeated_download_detected_for_old_snapshots(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    data = [a(1, 2589, 1, "LONG", buyout=500), a(2, 2589, 3, "LONG", buyout=900)]
    db.record("eu", HOUSE, data, T0)
    db.conn.execute("UPDATE snapshots SET content_hash = NULL")  # like version 2
    assert not db.record("eu", HOUSE, data, T0 + timedelta(minutes=15))


def test_clear_history_keeps_names_and_api_counts(tmp_path):
    from auction_forever.history import clear_history_file

    db = HistoryDB(tmp_path / "history.db")
    db.record("eu", HOUSE, [a(1, 2589, 1, "LONG", buyout=500)], T0)
    db.save_items([(2589, "Linen Cloth", "COMMON")], T0)
    db.add_api_requests([T0.timestamp()] * 3)
    db.close()
    clear_history_file(tmp_path / "history.db")
    db = HistoryDB(tmp_path / "history.db")
    count = lambda t: db.conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
    assert [count(t) for t in ("snapshots", "item_snapshots", "auctions")] == [0, 0, 0]
    assert count("items") == 1 and count("api_requests") == 1


def test_upgrade_removes_empty_snapshots(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    db.record("eu", HOUSE, [a(1, 2589, 1, "LONG", buyout=500)], T0)
    db.conn.execute("INSERT INTO snapshots (region, house_id, taken_at, auctions)"
                    " VALUES ('eu', 112, ?, 0)", (int(T0.timestamp()),))
    db.conn.execute("UPDATE meta SET value='4' WHERE key='schema_version'")
    db.conn.commit()
    db.close()
    db = HistoryDB(tmp_path / "history.db")
    assert db.conn.execute("SELECT house_id FROM snapshots").fetchall() == [(110,)]


def test_find_and_delete_duplicate_scans(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    one = [a(1, 2589, 1, "LONG", buyout=500), a(2, 2589, 3, "LONG", buyout=900)]
    two = [a(2, 2589, 3, "LONG", buyout=900), a(3, 2589, 1, "LONG", buyout=700)]
    db.record("eu", HOUSE, one, T0)
    db.record("eu", HOUSE, two, T0 + timedelta(hours=1))
    # Simulate copies stored by an older version (no fingerprint, 0 new / 0 gone).
    def copy_of(source_ts, new_ts):
        src = db.conn.execute("SELECT id, auctions FROM snapshots WHERE taken_at=?",
                              (int(source_ts.timestamp()),)).fetchone()
        cur = db.conn.execute(
            "INSERT INTO snapshots (region, house_id, taken_at, auctions, new_auctions,"
            " ended_auctions) VALUES ('eu', 110, ?, ?, 0, 0)",
            (int(new_ts.timestamp()), src[1]))
        db.conn.execute("INSERT INTO item_snapshots SELECT ?, item_id, min_price, median_price,"
                        " quantity, auctions, total_value FROM item_snapshots WHERE snapshot_id=?",
                        (cur.lastrowid, src[0]))
        return cur.lastrowid
    dup1 = copy_of(T0, T0 + timedelta(minutes=15))
    dup2 = copy_of(T0, T0 + timedelta(minutes=30))
    dup3 = copy_of(T0 + timedelta(hours=1), T0 + timedelta(hours=1, minutes=15))
    # The older version also moved last_seen of the listed auctions to the copy.
    db.conn.execute("UPDATE auctions SET last_seen=? WHERE ended_at IS NULL",
                    (int((T0 + timedelta(hours=1, minutes=15)).timestamp()),))
    db.conn.commit()

    assert sorted(db.find_duplicate_scans()) == sorted([dup1, dup2, dup3])
    db.delete_scans(db.find_duplicate_scans())
    times = [r[0] for r in db.conn.execute("SELECT taken_at FROM snapshots ORDER BY taken_at")]
    assert times == [int(T0.timestamp()), int((T0 + timedelta(hours=1)).timestamp())]
    assert db.find_duplicate_scans() == []
    left = db.conn.execute("SELECT COUNT(DISTINCT snapshot_id) FROM item_snapshots").fetchone()[0]
    assert left == 2
    # No auction points at a deleted scan any more.
    assert _dangling(db) == 0
    assert db.conn.execute("SELECT DISTINCT last_seen FROM auctions WHERE ended_at IS NULL"
                           ).fetchall() == [(int((T0 + timedelta(hours=1)).timestamp()),)]


def _dangling(db):
    return db.conn.execute(
        "SELECT COUNT(*) FROM auctions a WHERE NOT EXISTS (SELECT 1 FROM snapshots s"
        " WHERE s.region=a.region AND s.house_id=a.house_id AND s.taken_at=a.last_seen)"
        " OR NOT EXISTS (SELECT 1 FROM snapshots s WHERE s.region=a.region"
        " AND s.house_id=a.house_id AND s.taken_at=a.first_seen)"
        " OR (a.ended_at IS NOT NULL AND NOT EXISTS (SELECT 1 FROM snapshots s"
        " WHERE s.region=a.region AND s.house_id=a.house_id AND s.taken_at=a.ended_at))"
    ).fetchone()[0]


def test_upgrade_repairs_auctions_pointing_at_deleted_scans(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    db.record("eu", HOUSE, [a(1, 2589, 1, buyout=500), a(2, 2589, 2, buyout=900)], T0)
    db.record("eu", HOUSE, [a(2, 2589, 2, buyout=900), a(3, 2589, 1, buyout=700)],
              T0 + timedelta(hours=2))
    # A database cleaned by an older version: times of scans that were deleted.
    gone = int((T0 + timedelta(hours=1)).timestamp())
    db.conn.execute("UPDATE auctions SET last_seen=? WHERE auction_id=1", (gone,))
    db.conn.execute("UPDATE auctions SET ended_at=? WHERE auction_id=1", (gone + 60,))
    db.conn.execute("UPDATE auctions SET last_seen=? WHERE auction_id=2",
                    (int((T0 + timedelta(hours=2, minutes=20)).timestamp()),))
    db.conn.execute("UPDATE meta SET value='6' WHERE key='schema_version'")
    db.conn.commit()
    assert _dangling(db) == 2
    db.close()

    db = HistoryDB(tmp_path / "history.db")
    assert _dangling(db) == 0
    rows = dict(db.conn.execute("SELECT auction_id, last_seen FROM auctions"))
    assert rows[1] == int(T0.timestamp())
    assert rows[2] == int((T0 + timedelta(hours=2)).timestamp())
    ended = db.conn.execute("SELECT ended_at FROM auctions WHERE auction_id=1").fetchone()[0]
    assert ended == int((T0 + timedelta(hours=2)).timestamp())


def test_list_and_delete_downloads(tmp_path):
    from auction_forever.history import list_downloads, raw_file
    from auction_forever.scheduler import Scheduler

    db = HistoryDB(tmp_path / "history.db")
    db.conn.execute("INSERT INTO houses VALUES ('eu', 110, 'Alliance Auction House', 'alliance', 'pve')")
    db.conn.commit()
    times = [T0, T0 + timedelta(hours=1), T0 + timedelta(hours=2)]
    db.record("eu", HOUSE, [a(1, 2589, 1, buyout=500), a(2, 4306, 2, buyout=900)], times[0])
    db.record("eu", HOUSE, [a(2, 4306, 2, buyout=900), a(3, 2589, 1, buyout=700)], times[1])
    db.record("eu", HOUSE, [a(3, 2589, 1, buyout=700)], times[2])
    for t in times[:2]:  # the oldest two still have their raw file
        path = raw_file(tmp_path, "eu", 110, int(t.timestamp()))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x" * 1000)
    rows = list_downloads(db.conn, tmp_path)
    assert [r["taken_at"] for r in rows] == [int(t.timestamp()) for t in reversed(times)]
    assert rows[0]["house"] == "Alliance Auction House" and rows[0]["faction"] == "alliance"
    assert rows[0]["size_raw"] == 0 and rows[1]["size_raw"] == 1000
    assert rows[2]["items"] == 2 and rows[2]["size_db"] > 0
    middle = rows[1]["id"]
    db.close()

    sched = Scheduler(lambda: None, 15)
    scans, files = sched.delete_downloads(tmp_path / "history.db", [middle, 999], tmp_path)
    assert scans == 1 and files.archived == 1 and not files.kept
    # the raw file is archived (PO 20-12, archive instead of delete), not deleted
    gone = raw_file(tmp_path, "eu", 110, int(times[1].timestamp()))
    assert not gone.exists()
    archived = (tmp_path / "archive" / "market-data" / gone.relative_to(tmp_path))
    assert archived.read_bytes() == b"x" * 1000
    assert raw_file(tmp_path, "eu", 110, int(times[0].timestamp())).exists()
    db = HistoryDB(tmp_path / "history.db")
    left = [r["taken_at"] for r in list_downloads(db.conn, tmp_path)]
    assert left == [int(times[2].timestamp()), int(times[0].timestamp())]
    assert _dangling(db) == 0
    assert db.conn.execute("SELECT COUNT(*) FROM item_snapshots WHERE snapshot_id=?",
                           (middle,)).fetchone()[0] == 0
    db.close()


def test_deleting_downloads_reports_its_steps(tmp_path):
    from auction_forever.scheduler import Scheduler

    db = HistoryDB(tmp_path / "history.db")
    for h in range(3):
        db.record("eu", HOUSE, [a(h + 1, 2589, 1, buyout=500 + h)], T0 + timedelta(hours=h))
    ids = [r[0] for r in db.conn.execute("SELECT id FROM snapshots")]
    db.close()
    steps = []
    sched = Scheduler(lambda: None, 15)
    sched.delete_downloads(tmp_path / "history.db", ids[:2], tmp_path,
                           lambda text, done=None, total=None: steps.append((text, done, total)))
    texts = [s[0] for s in steps]
    # each raw file is secured (here: none on disk) before the rows of its download go
    assert texts[0].startswith("securing the raw file") and steps[0][2] == 2
    first_rows = texts.index("removing their prices")
    assert all(t.startswith("securing") for t in texts[:first_rows])
    assert "combining the faction totals of those hours again" in texts
    assert texts[-1] == "delete done"
    # A download running: it says it is waiting first.
    steps.clear()
    import threading
    running, release = threading.Event(), threading.Event()

    def download():
        with sched.gate.shared("download"):
            running.set()
            release.wait(10)

    threading.Thread(target=download, daemon=True).start()
    running.wait(5)
    t = threading.Thread(target=sched.delete_downloads, args=(
        tmp_path / "history.db", ids[2:], None,
        lambda text, done=None, total=None: steps.append(text)))
    t.start()
    import time
    end = time.time() + 5
    while not steps and time.time() < end:
        time.sleep(0.01)
    assert steps == ["waiting for the running download to finish"]
    release.set()
    t.join(5)
    assert "removing their prices" in steps


def test_upgrade_finds_the_server_type_and_combines_by_market(tmp_path):
    import gzip
    import json

    from auction_forever.history import raw_file

    db = HistoryDB(tmp_path / "history.db")
    db.record("eu", HOUSE, [a(1, 2589, 1, buyout=500)], T0)
    db.record("eu", House(111, "Horde Auction House", "horde", 2),
              [a(2, 2589, 1, buyout=500)], T0)
    db.unify_factions()
    # A database of the version before markets: no server type, factions only.
    db.conn.execute("UPDATE houses SET server_type = NULL")
    db.conn.execute("UPDATE faction_hourly SET faction = substr(faction, 5)")
    db.conn.execute("UPDATE meta SET value = '12' WHERE key = 'schema_version'")
    db.conn.commit()
    db.close()
    path = raw_file(tmp_path, "eu", 110, int(T0.timestamp()))
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8") as fh:
        json.dump({"downloaded_at": "x", "region": "eu", "house": {
            "id": 110, "name": "Alliance Auction House", "faction": "alliance",
            "rulesets": ["pvp"]}, "auctions": [], "commodities": []}, fh)

    db = HistoryDB(tmp_path / "history.db")
    types = dict(db.conn.execute("SELECT house_id, server_type FROM houses"))
    assert types == {110: "pvp", 111: "pve"}  # no raw file left: PvE
    assert db.needs_unify() and db.needs_kpis()
    db.unify_factions()
    assert sorted(r[0] for r in db.conn.execute("SELECT faction FROM faction_hourly")) == [
        "pve_horde", "pvp_alliance"]
    assert not db.needs_unify()
    # A house that moves to another server type: everything is combined again.
    db.record("eu", House(111, "Horde Auction House", "horde", 1, ["rp"]),
              [a(3, 2589, 1, buyout=400)], T0 + timedelta(hours=1))
    assert db.needs_unify()
    db.close()
