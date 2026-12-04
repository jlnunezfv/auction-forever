"""Your own auction house of each faction (homehouse.py): the API lists
several houses per faction and only the one your in-game scans match is your
market; the others are other servers (market "Other")."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from auction_forever import homehouse, statsjob
from auction_forever.downloader import House
from auction_forever.history import HistoryDB
from auction_forever.market import Context, MarketData

T0 = datetime(2026, 12, 4, 5, 42, tzinfo=timezone.utc)
HOUSES = [House(110, "Alliance Auction House", "alliance", 2),
          House(113, "Horde Auction House", "horde", 2),
          House(114, "Horde Auction House", "horde", 2),
          House(120, "Horde Auction House", "horde", 2)]


def _auction(auction_id, buyout):
    # Pathfinder Hat of the Bandit, as in the user's report
    return {"id": auction_id, "item": {"id": 15339, "bonus_lists": [12751]}, "quantity": 1,
            "time_left": "LONG", "buyout": buyout}


def _db(path):
    db = HistoryDB(path)
    for n, house in enumerate(HOUSES):
        db.record("eu", house, [_auction(1000 + n, 10000 * (n + 1))], T0)
    return db


def _scan(db, scan_id, house_id, started, label="Horde", matched=50):
    db.conn.execute("INSERT INTO addon_scans (scan_id, region, realm, house_label, started_at,"
                    " status, api_house_id, matched) VALUES (?, 'eu', '', ?, ?, 'complete',"
                    " ?, ?)", (scan_id, label, started, house_id, matched))
    db.conn.commit()


def _types(db):
    return dict(db.conn.execute("SELECT house_id, server_type FROM houses"))


def test_without_in_game_scans_every_house_stays_in_the_market(tmp_path):
    db = _db(tmp_path / "history.db")
    assert not homehouse.update(db, "eu")
    assert set(_types(db).values()) == {"pve"}
    db.close()


def test_the_house_of_your_in_game_scans_is_your_market(tmp_path):
    db = _db(tmp_path / "history.db")
    db.unify_factions()
    _scan(db, "1-Horde", 114, 100)
    _scan(db, "2-Horde", 114, 200)
    _scan(db, "3-Horde", 120, 50)       # older, outvoted
    _scan(db, "4-Horde", 113, 300, matched=0)  # matched nothing: no vote
    assert homehouse.detect(db.conn, "eu") == {"horde": 114}
    assert homehouse.update(db, "eu")
    assert _types(db) == {110: "pve", 113: "other", 114: "pve", 120: "other"}
    assert db.get_meta("markets_changed") == "1"
    assert db.needs_unify()
    assert not homehouse.update(db, "eu")  # nothing new: nothing to do
    db.unify_factions()
    assert db.get_meta("markets_changed") is None

    # A new download of another Horde house keeps it out of your market.
    db.record("eu", HOUSES[1], [_auction(2000, 40000)], T0 + timedelta(hours=1))
    assert _types(db)[113] == "other"
    assert db.get_meta("markets_changed") is None
    db.close()

    data = MarketData(tmp_path / "history.db", "eu")
    assert data.house_ids(Context("pve_horde")) == [114]
    assert sorted(data.house_ids(Context("other_horde"))) == [113, 120]
    assert data.home_houses() == {"horde": 114}
    # The order book of PvE Horde shows only your house's auctions.
    book = data.book_now(15339, Context("pve_horde"))
    assert [r["unit_price"] for r in book] == [30000]


def test_settings_choose_the_house(tmp_path):
    db = _db(tmp_path / "history.db")
    _scan(db, "1-Horde", 114, 100)
    assert homehouse.update(db, "eu", {"horde": 120, "alliance": 999})  # 999: not a house
    assert _types(db) == {110: "pve", 113: "other", 114: "other", 120: "pve"}
    # Back to automatic.
    assert homehouse.update(db, "eu", {"horde": 0})
    assert _types(db) == {110: "pve", 113: "other", 114: "pve", 120: "other"}
    db.close()


@dataclass
class _Cfg:
    region: str = "eu"
    home_houses: dict = field(default_factory=lambda: {"alliance": 0, "horde": 0,
                                                      "neutral": 0})
    analysis: dict = field(default_factory=dict)


def test_statistics_apply_your_house(tmp_path):
    db = _db(tmp_path / "history.db")
    db.unify_factions()
    _scan(db, "1-Horde", 114, 100)
    db.close()
    result = statsjob.run(lambda *a, **k: None, lambda: False, str(tmp_path / "history.db"),
                          _Cfg())
    assert result.ran
    db = HistoryDB(tmp_path / "history.db")
    assert _types(db)[113] == "other"
    assert db.get_meta("markets_changed") is None  # combined again by market
    markets = {r[0] for r in db.conn.execute("SELECT DISTINCT faction FROM faction_hourly")}
    assert {"pve_horde", "other_horde", "pve_alliance"} <= markets
    db.close()


# -- keeping only your house ---------------------------------------------------------
def test_other_houses_are_deleted_after_a_backup(tmp_path):
    db_path = tmp_path / "history.db"
    db = _db(db_path)
    db.unify_factions()
    _scan(db, "1-Horde", 114, 100)
    db.conn.execute("INSERT INTO addon_sellers VALUES ('eu', 113, 1001, 'Someone', 1)")
    db.conn.execute("INSERT INTO my_auction_results (region, house_id, character, mail_key,"
                    " received_at, outcome, imported_at) VALUES ('eu', 113, 'Me', 'k', 1, 'sold', 1)")
    db.conn.commit()
    db.close()
    raw = tmp_path / "snapshots" / "eu" / "2026-12-04"
    raw.mkdir(parents=True)
    for h in (113, 114):
        (raw / f"0542_house_{h}.json.gz").write_bytes(b"x")

    text = homehouse.keep_only_yours(db_path, "eu", None, tmp_path / "backups")
    assert "113, 120" in text and "Horde 114" in text
    assert list((tmp_path / "backups").glob("history-*.db"))  # backup first
    assert not (raw / "0542_house_113.json.gz").exists()
    assert (raw / "0542_house_114.json.gz").exists()

    db = HistoryDB(db_path)
    houses = {r[0] for r in db.conn.execute("SELECT DISTINCT house_id FROM snapshots")}
    assert houses == {110, 114}
    assert {r[0] for r in db.conn.execute("SELECT DISTINCT house_id FROM auctions")} == \
        {110, 114}
    assert db.conn.execute("SELECT COUNT(*) FROM item_snapshots i JOIN snapshots s"
                           " ON s.id = i.snapshot_id").fetchone()[0] == \
        db.conn.execute("SELECT COUNT(*) FROM item_snapshots").fetchone()[0]
    assert db.conn.execute("SELECT COUNT(*) FROM addon_sellers").fetchone()[0] == 0
    # your own records stay, and so does the list of houses
    assert db.conn.execute("SELECT COUNT(*) FROM my_auction_results").fetchone()[0] == 1
    assert db.conn.execute("SELECT COUNT(*) FROM houses").fetchone()[0] == 4
    assert db.get_meta("markets_changed") == "1"
    db.close()
    # nothing left to delete: nothing done
    assert homehouse.keep_only_yours(db_path, "eu", None, tmp_path / "backups") == ""


def test_no_in_game_scan_deletes_nothing(tmp_path):
    db_path = tmp_path / "history.db"
    _db(db_path).close()
    assert homehouse.keep_only_yours(db_path, "eu", None, tmp_path / "backups") == ""
    assert not (tmp_path / "backups").exists()


def test_the_download_skips_the_other_houses_of_your_faction(tmp_path):
    from test_downloader import FakeClient

    from auction_forever.config import Config
    from auction_forever.downloader import Downloader

    db = HistoryDB(tmp_path / "history.db")
    db.set_meta(homehouse.home_key("eu"), '{"horde": 999}')
    db.close()
    for only, expected in ((True, [110, 112]), (False, [110, 111, 112])):
        cfg = Config(client_id="a", client_secret="b", data_dir=str(tmp_path),
                     only_my_house=only)
        d = Downloader(cfg, client=FakeClient())
        try:
            assert [h.id for h in d.find_houses()] == expected
            assert sorted(d.catalog) == [110, 111, 112]  # still listed, to notice changes
        finally:
            d.close()
