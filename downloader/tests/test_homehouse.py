"""Your own auction house of each faction (homehouse.py): the API lists
several houses per faction and only the one your in-game scans match is your
market; the others are other servers (market "Other")."""

import os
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


# -- keeping only your house: never an automatic deletion (UX-PO-05) ----------------
def _stored(tmp_path, db_path):
    """Every row of every table and every raw file: to prove nothing was deleted."""
    db = HistoryDB(db_path)
    try:
        rows = {}
        for schema in [r[1] for r in db.conn.execute("PRAGMA database_list")]:
            if schema == "temp":
                continue
            for (t,) in db.conn.execute(f"SELECT name FROM {schema}.sqlite_master"
                                        " WHERE type = 'table'").fetchall():
                if t.startswith("sqlite_") or t == "meta":
                    continue
                rows[f"{schema}.{t}"] = db.conn.execute(
                    f"SELECT COUNT(*) FROM {schema}.{t}").fetchone()[0]
    finally:
        db.close()
    files = sorted(str(p.relative_to(tmp_path)) for p in tmp_path.rglob("*.json.gz"))
    return rows, files


def _fixture(tmp_path):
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
    for h in (110, 113, 114, 120):
        (raw / f"0542_house_{h}.json.gz").write_bytes(b"x" * 100)
    cache = tmp_path / "work" / "house-cache"
    cache.mkdir(parents=True)
    (cache / "eu-113.pickle").write_bytes(b"c")
    return db_path, raw


def test_only_my_house_and_a_statistics_run_delete_nothing(tmp_path):
    db_path, _raw = _fixture(tmp_path)
    before = _stored(tmp_path, db_path)
    # The statistics apply your house (detected from the in-game scan)...
    result = statsjob.run(lambda *a, **k: None, lambda: False, str(db_path), _Cfg())
    assert result.ran
    db = HistoryDB(db_path)
    assert _types(db)[113] == "other" and homehouse.stored_home(db.conn, "eu") == {"horde": 114}
    db.close()
    rows, files = _stored(tmp_path, db_path)
    # ...and delete nothing: every raw row and file is still there (computed tables may grow)
    for table in ("snapshots", "auctions", "item_snapshots", "addon_sellers",
                  "my_auction_results", "addon_scans"):
        key = next(k for k in rows if k.endswith("." + table))
        assert rows[key] == before[0][key], key
    assert files == before[1]
    assert (tmp_path / "work" / "house-cache" / "eu-113.pickle").exists()
    # the automatic deletion at start-up is gone
    assert not hasattr(homehouse, "keep_only_yours")


def test_only_my_house_download_run_deletes_nothing(tmp_path):
    from test_downloader import FakeClient

    from auction_forever.config import Config
    from auction_forever.downloader import Downloader

    db = HistoryDB(tmp_path / "history.db")
    db.record("eu", House(111, "Horde Auction House", "horde", 2), [_auction(5, 100)], T0)
    db.set_meta(homehouse.home_key("eu"), '{"horde": 999}')
    db.close()
    before = _stored(tmp_path, tmp_path / "history.db")
    cfg = Config(client_id="a", client_secret="b", data_dir=str(tmp_path), only_my_house=True)
    d = Downloader(cfg, client=FakeClient())
    try:
        d.find_houses()
    finally:
        d.close()
    assert _stored(tmp_path, tmp_path / "history.db") == before


def test_a_wrong_detection_deletes_nothing(tmp_path):
    db_path, _raw = _fixture(tmp_path)
    db = HistoryDB(db_path)
    # the newest in-game scans are matched with the wrong house (120)
    for n in range(3):
        _scan(db, f"w{n}-Horde", 120, 1000 + n)
    assert homehouse.detect(db.conn, "eu") == {"horde": 120}
    db.close()
    before = _stored(tmp_path, db_path)
    statsjob.run(lambda *a, **k: None, lambda: False, str(db_path), _Cfg())
    after = _stored(tmp_path, db_path)
    assert after[1] == before[1]
    for key in ("main.snapshots", "main.auctions", "main.item_snapshots"):
        assert after[0][key] == before[0][key]
    # the manual action ignores a detected house: nothing to delete without a Settings choice
    preview = homehouse.preview_other_houses(db_path, "eu", {"horde": 0}, tmp_path / "b")
    assert preview.empty and preview.automatic == {"horde": 120}
    assert "only detected automatically" in preview.text()
    text = homehouse.delete_other_houses(db_path, preview, {"horde": 0}, tmp_path / "b",
                                         confirmed=True)
    assert text.startswith("Nothing was deleted")
    assert _stored(tmp_path, db_path) == after
    assert not (tmp_path / "b").exists()


def test_manual_deletion_needs_confirmation_and_deletes_only_the_preview(tmp_path):
    db_path, raw = _fixture(tmp_path)
    choice = {"alliance": 0, "horde": 114, "neutral": 0}
    preview = homehouse.preview_other_houses(db_path, "eu", choice, tmp_path / "backups")
    assert preview.house_ids == [113, 120]
    assert preview.home == {"horde": 114}
    assert preview.rows["snapshots"] == 2 and preview.rows["auctions"] == 2
    assert preview.rows["item_snapshots"] >= 2
    assert "addon.addon_sellers" not in preview.rows   # in-game data is kept (review P2)
    assert not any(k.endswith("my_auction_results") for k in preview.rows)
    assert [os.path.basename(p) for p in preview.raw_files] == \
        ["0542_house_113.json.gz", "0542_house_120.json.gz"]
    assert preview.raw_bytes == 200 and len(preview.cache_files) == 1
    assert preview.first_at == preview.last_at == int(T0.timestamp())
    text = preview.text()
    for words in ("113, 120", "Horde 114", "Period: 2026-12-04", "snapshots 2",
                  "2 file(s)", "KEPT where they are", "before-deleting-other-houses"):
        assert words in text, words

    before = _stored(tmp_path, db_path)
    # not confirmed: nothing happens, not even a backup
    assert homehouse.delete_other_houses(db_path, preview, choice, tmp_path / "backups") \
        .startswith("Nothing was deleted")
    assert _stored(tmp_path, db_path) == before
    assert not (tmp_path / "backups").exists()

    # the data changed since the preview: refused
    (raw / "0600_house_113.json.gz").write_bytes(b"y")
    assert "changed since the preview" in homehouse.delete_other_houses(
        db_path, preview, choice, tmp_path / "backups", confirmed=True)
    (raw / "0600_house_113.json.gz").unlink()
    # another choice in Settings since the preview: refused
    assert "changed since the preview" in homehouse.delete_other_houses(
        db_path, preview, {"horde": 120}, tmp_path / "backups", confirmed=True)

    text = homehouse.delete_other_houses(db_path, preview, choice, tmp_path / "backups",
                                         confirmed=True)
    assert f"Deleted {preview.total_rows:,} database rows" in text
    assert "2 raw download(s) (.json.gz) were kept" in text
    folder = tmp_path / "backups" / homehouse.DELETE_BACKUP_FOLDER
    assert list(folder.glob("history-*.db"))  # backup first, in its own folder
    rows, files = _stored(tmp_path, db_path)
    for table, n in preview.rows.items():
        key = table if "." in table else f"main.{table}"
        assert rows[key] == before[0][key] - n, table
    # PO decision 20-12: every raw download is kept, also those of the removed houses
    assert sorted(f.rsplit("/", 1)[-1] for f in files) == \
        ["0542_house_110.json.gz", "0542_house_113.json.gz", "0542_house_114.json.gz",
         "0542_house_120.json.gz"]
    assert (raw / "0542_house_113.json.gz").read_bytes() == b"x" * 100   # untouched
    assert not (tmp_path / "work" / "house-cache" / "eu-113.pickle").exists()
    db = HistoryDB(db_path)
    assert {r[0] for r in db.conn.execute("SELECT DISTINCT house_id FROM snapshots")} == \
        {110, 114}
    assert db.conn.execute("SELECT COUNT(*) FROM my_auction_results").fetchone()[0] == 1
    assert db.conn.execute("SELECT COUNT(*) FROM houses").fetchone()[0] == 4
    assert db.conn.execute("SELECT COUNT(*) FROM addon_scans").fetchone()[0] == 1
    db.close()
    # nothing left: the next preview is empty
    assert homehouse.preview_other_houses(db_path, "eu", choice, tmp_path / "backups").empty


def test_the_backup_does_not_hold_the_raw_downloads(tmp_path):
    """Findings: the backup copies the databases only, never the .json.gz files."""
    from auction_forever import backup
    db_path, _raw = _fixture(tmp_path)
    result = backup.make_backup(db_path, tmp_path / "bk", check=True)
    assert result.path and result.check == "ok"
    assert not list((tmp_path / "bk").rglob("*.json.gz"))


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


def test_only_the_manual_action_can_remove_other_houses():
    """Review P2 (PR 156): the deletion at the start of the app must not come
    back. delete_houses has exactly one caller, the confirmed manual action,
    and no code removes a raw .json.gz of another house."""
    import re
    from pathlib import Path

    root = Path(homehouse.__file__).resolve().parent
    callers = [str(p.relative_to(root)) for p in root.rglob("*.py")
               if re.search(r"\bdelete_houses\(", p.read_text(encoding="utf-8"))
               and p.name != "homehouse.py"]
    assert callers == []
    src = Path(homehouse.__file__).read_text(encoding="utf-8")
    assert src.count("delete_houses(") == 2   # its definition and the manual action
    assert "keep_only_yours" not in src


def test_the_backups_before_removal_are_never_rotated(tmp_path, monkeypatch):
    """Review P1-1: each backup holds rows the next removal no longer has, so
    the folder is never rotated; only a checked copy ("ok") counts."""
    from auction_forever import backup
    seen = {}

    def fake(db_path, folder, progress=None, check=None, keep=None, **_kw):
        seen["keep"], seen["check"] = keep, check
        return backup.BackupResult(at=0, path="", skipped="test")
    monkeypatch.setattr(backup, "make_backup", fake)
    db_path, _raw = _fixture(tmp_path)
    choice = {"horde": 114}
    preview = homehouse.preview_other_houses(db_path, "eu", choice, tmp_path / "backups")
    text = homehouse.delete_other_houses(db_path, preview, choice, tmp_path / "backups",
                                         confirmed=True)
    assert text.startswith("Nothing was deleted")
    assert seen == {"keep": homehouse.NEVER_ROTATE, "check": True}
    assert "never deleted by the app" in preview.text()
    assert "keep_snapshots_days" in preview.text()
