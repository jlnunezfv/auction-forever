import pytest
import gzip
import json
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime

from auction_forever.api import ApiError
from auction_forever.config import Config, load_config
from auction_forever.downloader import Downloader, classify_house, classify_ruleset
from auction_forever.storage import to_lua

HOUSES = [
    {"id": 110, "name": "Alliance Auction House", "key": {"href": "x"}},
    {"id": 111, "name": "Horde Auction House", "key": {"href": "x"}},
    {"id": 112, "name": "Blackwater Auction House", "key": {"href": "x"}},
]


# Recent data (raw downloads older than keep_snapshots_days are pruned).
BASE = (datetime.now(timezone.utc) - timedelta(hours=2)).replace(minute=0, second=0,
                                                                  microsecond=0)
LAST_MODIFIED = format_datetime(BASE, usegmt=True)


class FakeClient:
    def __init__(self, fail_house=None, empty_houses=(), last_modified=LAST_MODIFIED):
        self.calls = []
        self.fail_house = fail_house
        self.empty_houses = set(empty_houses)
        self.last_modified = last_modified

    def get(self, path, namespace=None, if_modified_since=None, optional=False):
        self.calls.append(path)
        if path == "/data/wow/ruleset/index":
            return {"rulesets": [{"id": 1, "name": "PvP"}, {"id": 2, "name": "Normal"},
                                 {"id": 3, "name": "Roleplay"},
                                 {"id": 15, "name": "Roleplay PvP"}]}, {}
        if path.startswith("/data/wow/item/"):
            assert namespace == "static-forever-eu"
            item_id = int(path.rsplit("/", 1)[1])
            if item_id == 4306:
                raise ApiError("not found", 404)
            return {"id": item_id, "name": "Linen Cloth", "quality": {"type": "COMMON"}}, {}
        if path.endswith("/auctions/"):
            return {"auctions": HOUSES}, {}
        if path.endswith("/commodities"):
            if int(path.split("/")[-2]) in self.empty_houses:
                return {"auctions": []}, {}
            if "/112/" in path:
                raise ApiError("not found", 404)
            return {"auctions": [{"id": 9, "item": {"id": 2589}, "quantity": 20,
                                  "unit_price": 150, "time_left": "LONG"}]}, {}
        house_id = int(path.rsplit("/", 1)[1])
        if house_id == self.fail_house:
            raise ApiError("HTTP 503", 503)
        if if_modified_since == self.last_modified:
            return None, {}
        if house_id in self.empty_houses:
            return {"id": house_id, "name": "x"}, {"Last-Modified": self.last_modified}
        return {"id": house_id, "name": "x", "auctions": [
            {"id": 1, "item": {"id": 2589}, "buyout": 1000, "quantity": 5},
            {"id": 2, "item": {"id": 2589}, "buyout": 300, "quantity": 1},
            {"id": 3, "item": {"id": 4306}, "bid": 50, "quantity": 1},
        ]}, {"Last-Modified": self.last_modified}


def test_classify():
    assert classify_ruleset(2, "Normal") == "pve"
    assert classify_ruleset(1, "PvP") == "pvp"
    assert classify_ruleset(3, "Roleplay") == "rp"
    assert classify_ruleset(15, "Roleplay PvP") == "rp_pvp"
    assert classify_ruleset(15, "") == "rp_pvp"
    assert classify_house("Horde Auction House") == "horde"
    assert classify_house("Blackwater Auction House") == "neutral"


def test_run_once_filters_and_saves(tmp_path):
    cfg = Config(client_id="a", client_secret="b", data_dir=str(tmp_path),
                 factions={"alliance": True, "horde": False, "neutral": True})
    client = FakeClient()
    result = Downloader(cfg, client=client).run_once()

    assert result.errors == []
    assert result.houses_saved == 2  # alliance + neutral, deduplicated across rulesets
    # Every ruleset's house list is read (to notice new houses), but houses are
    # only downloaded through the enabled rulesets (pve and pvp by default).
    assert "/data/wow/ruleset/3/auctions/" in client.calls
    assert not [c for c in client.calls if c.startswith(("/data/wow/ruleset/3/auctions/1",
                                                         "/data/wow/ruleset/15/auctions/1"))]

    snaps = list((tmp_path / "snapshots" / "eu").rglob("*.json.gz"))
    assert len(snaps) == 2
    with gzip.open(snaps[0], "rt") as fh:
        assert len(json.load(fh)["auctions"]) == 3

    prices = json.loads((tmp_path / "latest" / "eu_prices.json").read_text())
    item = prices["houses"]["110"]["items"]["2589"]
    assert item == {"min_price": 150, "quantity": 26, "auctions": 3}
    lua = (tmp_path / "latest" / "AuctionForeverData.lua").read_text()
    assert "[2589] = {150, 26, 3}," in lua
    assert "[4306] = {nil, 1, 1}," in lua

    # The download computes nothing: its hours wait for the statistics job.
    from auction_forever import statsjob
    from auction_forever.dashboard_data import DashboardData
    from auction_forever.history import HistoryDB
    db = HistoryDB(tmp_path / "history.db")
    assert db.stats_pending()["hours"]["eu"]
    db.close()
    assert statsjob.run(lambda *a: None, lambda: False, str(tmp_path / "history.db"),
                        cfg).ran
    _, auctions, _ = DashboardData(tmp_path / "history.db").latest_totals()
    assert auctions == 4 + 3  # alliance: 3 + 1 commodity; neutral has no commodities


def test_second_run_skips_unchanged(tmp_path):
    from auction_forever import statsjob

    cfg = Config(client_id="a", client_secret="b", data_dir=str(tmp_path))
    saved = []
    downloader = Downloader(cfg, client=FakeClient(), on_saved=lambda: saved.append(1))
    downloader.run_once()
    assert saved == [1]  # the statistics job is told at once
    db = str(tmp_path / "history.db")
    first = statsjob.run(lambda *a: None, lambda: False, db, cfg)
    assert first.ran and first.rows > 0 and not first.more_pending
    assert not statsjob.run(lambda *a: None, lambda: False, db, cfg).ran  # nothing new
    second = downloader.run_once()
    assert second.houses_saved == 0
    assert second.houses_unchanged == 3
    assert saved == [1]  # nothing new saved: no statistics wanted
    assert not statsjob.run(lambda *a: None, lambda: False, db, cfg).ran
    downloader.close()


def test_config_created_with_defaults(tmp_path):
    path = tmp_path / "config.json"
    cfg, created = load_config(path)
    assert created and path.exists()
    assert cfg.interval_minutes == 15
    assert cfg.validate()  # credentials missing


def test_lua_escapes_names():
    when = datetime(2026, 11, 29, tzinfo=timezone.utc)
    lua = to_lua("eu", {1: {"name": 'A "q"', "faction": "neutral", "items": {}}}, when)
    assert 'name = "A \\"q\\"",' in lua


def test_restart_remembers_last_download(tmp_path):
    cfg = Config(client_id="a", client_secret="b", data_dir=str(tmp_path))
    first = Downloader(cfg, client=FakeClient())
    assert first.run_once().houses_saved == 3
    first.close()
    # A new app start reads Last-Modified from history.db and skips old data.
    again = Downloader(cfg, client=FakeClient()).run_once()
    assert (again.houses_saved, again.houses_unchanged) == (0, 3)


def test_item_names_are_cached(tmp_path):
    cfg = Config(client_id="a", client_secret="b", data_dir=str(tmp_path))
    client = FakeClient()
    downloader = Downloader(cfg, client=client)
    downloader.run_once()
    names = dict(downloader.history.conn.execute("SELECT item_id, name FROM items"))
    assert names == {2589: "Linen Cloth", 4306: ""}
    calls = len([c for c in client.calls if c.startswith("/data/wow/item/")])
    downloader.run_once()
    assert len([c for c in client.calls if c.startswith("/data/wow/item/")]) == calls


def test_scheduler_clear_starts_fresh(tmp_path):
    from auction_forever.scheduler import Scheduler

    cfg = Config(client_id="a", client_secret="b", data_dir=str(tmp_path))
    scheduler = Scheduler(lambda: Downloader(cfg, client=FakeClient()), 15)
    assert scheduler.run_once().houses_saved == 3
    scheduler.clear_history(tmp_path / "history.db")
    # After clearing, the same data is downloaded and stored again.
    assert scheduler.run_once().houses_saved == 3



def _count(tmp_path, table):
    import sqlite3
    conn = sqlite3.connect(tmp_path / "history.db")
    try:
        return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    finally:
        conn.close()


def test_failed_house_saves_nothing(tmp_path):
    cfg = Config(client_id="a", client_secret="b", data_dir=str(tmp_path))
    result = Downloader(cfg, client=FakeClient(fail_house=111)).run_once()
    assert result.aborted and result.houses_saved == 0
    assert "nothing was saved" in result.summary()
    assert _count(tmp_path, "snapshots") == 0 and _count(tmp_path, "auctions") == 0
    assert not list(tmp_path.rglob("*.json.gz*"))  # no raw files, no leftovers
    # The next download works and saves everything.
    assert Downloader(cfg, client=FakeClient()).run_once().houses_saved == 3


def test_empty_house_is_skipped(tmp_path):
    cfg = Config(client_id="a", client_secret="b", data_dir=str(tmp_path))
    result = Downloader(cfg, client=FakeClient(empty_houses={112})).run_once()
    assert (result.houses_saved, result.houses_empty) == (2, 1)
    assert _count(tmp_path, "snapshots") == 2


def test_house_suddenly_empty_aborts(tmp_path):
    cfg = Config(client_id="a", client_secret="b", data_dir=str(tmp_path))
    Downloader(cfg, client=FakeClient()).run_once()
    later = FakeClient(empty_houses={111}, last_modified=format_datetime(BASE + timedelta(hours=1), usegmt=True))
    result = Downloader(cfg, client=later).run_once()
    assert result.aborted
    assert _count(tmp_path, "snapshots") == 3  # only the first download


def test_item_names_retried_until_loaded(tmp_path):
    cfg = Config(client_id="a", client_secret="b", data_dir=str(tmp_path))

    class Flaky(FakeClient):
        fail_names = True

        def get(self, path, namespace=None, if_modified_since=None, optional=False):
            if path.startswith("/data/wow/item/") and self.fail_names:
                raise ApiError("HTTP 500", 500)
            return super().get(path, namespace, if_modified_since, optional)

    client = Flaky()
    downloader = Downloader(cfg, client=client)
    downloader.run_once()
    from auction_forever.dashboard_data import DashboardData
    data = DashboardData(tmp_path / "history.db")
    assert data.name_status() == (2, 0, 0, 2)  # seen, named, unknown, missing
    client.fail_names = False
    downloader.run_once()  # no new auction data, but missing names are retried
    assert data.name_status() == (2, 1, 1, 0)


def test_parallel_downloads_overlap_and_are_identical(tmp_path):
    import threading
    import time

    class Slow(FakeClient):
        """Counts how many house downloads run at the same time."""
        lock = threading.Lock()

        def __init__(self):
            super().__init__()
            self.running = 0
            self.most = 0

        def get(self, path, namespace=None, if_modified_since=None, optional=False):
            if path.split("/")[-1].isdigit() and "/auctions/" in path:
                with self.lock:
                    self.running += 1
                    self.most = max(self.most, self.running)
                time.sleep(0.3)  # like downloading a big auction house
                with self.lock:
                    self.running -= 1
            return super().get(path, namespace, if_modified_since, optional)

    most, counts = {}, {}
    for workers in (1, 3):
        cfg = Config(client_id="a", client_secret="b", data_dir=str(tmp_path / str(workers)),
                     parallel_downloads=workers)
        client = Slow()
        result = Downloader(cfg, client=client).run_once()
        most[workers] = client.most
        counts[workers] = (result.houses_saved, result.auctions)
    assert counts[1] == counts[3] == (3, 11)
    # Timing depends on the machine; overlap does not.
    assert most[1] == 1 and most[3] >= 2


def test_progress_and_download_time_are_recorded(tmp_path):
    from auction_forever import progress as P
    from auction_forever.dashboard_data import (DashboardData, raw_auction, raw_file_path)

    cfg = Config(client_id="a", client_secret="b", data_dir=str(tmp_path))
    downloader = Downloader(cfg, client=FakeClient())
    downloader.run_once()

    run, _requests = downloader.progress.snapshot()
    assert run.finished is not None and run.phase == "finished"
    assert run.houses and all(h.stage in P.FINAL for h in run.houses)
    assert {h.stage for h in run.houses} == {P.SAVED}
    assert all(h.download_seconds() is not None for h in run.houses)
    assert sum(h.auctions or 0 for h in run.houses) > 0

    data = DashboardData(tmp_path / "history.db")
    snaps = data.snapshots()
    assert snaps and all(s.download_seconds is not None for s in snaps)

    # Auction details: database fields and the raw API data from the scan file.
    snap = next(s for s in snaps if s.house_id == 110)
    rows, _ = data.auctions(snap)
    auction_id = rows[0][0]
    info = data.auction_detail(snap.region, snap.house_id, auction_id, snap.id)
    assert info["auction"]["auction_id"] == auction_id
    assert info["scans"] == [snap.taken_at]
    assert info["market"]["auctions"] >= 1
    raw, kind = raw_auction(raw_file_path(tmp_path, snap.region, snap.house_id,
                                          snap.taken_at), auction_id)
    assert raw["id"] == auction_id and kind in ("auctions", "commodities")
    assert data.auction_detail(snap.region, snap.house_id, 999999) is None


def test_progress_marks_unfinished_houses_cancelled():
    from auction_forever import progress as P
    from auction_forever.downloader import House

    progress = P.DownloadProgress(request_counter=lambda: 7)
    progress.start_run(parallel=2)
    progress.set_houses([House(1, "A", "alliance", 2, ["pve"]),
                         House(2, "B", "horde", 2, ["pve"])])
    progress.update(1, stage=P.DOWNLOADING, add_bytes=1000)
    progress.update(1, stage=P.DOWNLOADED, auctions=5)
    progress.update(1, stage=P.SAVED)
    progress.update(2, stage=P.DOWNLOADING)
    progress.update(2, stage=P.FAILED, error="boom")
    progress.finish_run("done")
    run, requests = progress.snapshot()
    assert requests == 0
    assert [h.stage for h in run.houses] == [P.SAVED, P.FAILED]
    assert run.houses[0].bytes == 1000 and run.houses[0].auctions == 5
    assert run.houses[1].error == "boom"


def test_new_and_removed_houses_are_noticed(tmp_path):
    import test_downloader as T
    from auction_forever.dashboard_data import DashboardData

    cfg = Config(client_id="a", client_secret="b", data_dir=str(tmp_path))
    downloader = Downloader(cfg, client=FakeClient())
    first = downloader.run_once()
    assert first.new_houses == [] and first.houses_listed == len(T.HOUSES)

    # Blizzard adds a house (with no data published yet) and removes one.
    old = list(T.HOUSES)
    try:
        T.HOUSES[:] = [h for h in old if h["id"] != 112] + [
            {"id": 120, "name": "Horde Auction House"}]
        client = FakeClient()
        orig_get = client.get

        def get(path, *args, **kwargs):
            if path.endswith("/auctions/120"):
                raise ApiError("not found", 404)
            return orig_get(path, *args, **kwargs)

        client.get = get
        result = Downloader(cfg, client=client).run_once()
    finally:
        T.HOUSES[:] = old
    assert not result.aborted
    assert result.new_houses == ["120 Horde Auction House (pvp, pve, rp, rp_pvp)"]
    assert result.missing_houses == ["112 Blackwater Auction House"]
    assert result.houses_unavailable == ["120 Horde Auction House"]
    assert "NEW auction house(s) found" in result.summary()
    known, change = DashboardData(tmp_path / "history.db").house_status()
    assert known == len(old) and change["new"] == result.new_houses


def test_unknown_ruleset_counts_as_other():
    assert classify_ruleset(99, "Hardcore") == "other"


def test_parallel_setting_values(tmp_path):
    from auction_forever.config import parallel_workers

    assert parallel_workers(3, 15) == 3
    assert parallel_workers(0, 15) == 15
    assert parallel_workers("all", 15) == 15
    assert parallel_workers("ALL", 0) == 1
    assert parallel_workers(40, 15) == 15
    assert parallel_workers("4", 15) == 4
    assert parallel_workers(-1, 15) is None
    assert parallel_workers("many", 15) is None
    assert parallel_workers(True, 15) is None
    assert Config(client_id="a", client_secret="b", parallel_downloads="all").validate() == []
    assert Config(client_id="a", client_secret="b", parallel_downloads=-2).validate()

    cfg = Config(client_id="a", client_secret="b", data_dir=str(tmp_path),
                 parallel_downloads="all")
    downloader = Downloader(cfg, client=FakeClient())
    assert downloader.run_once().houses_saved == 3
    run, _ = downloader.progress.snapshot()
    assert run.parallel == 3  # one thread per house


def test_config_file_is_completed_and_commented(tmp_path):
    from auction_forever.config import ConfigError, HELP

    path = tmp_path / "config.json"
    # An old file: no parallel_downloads, credentials written twice (empty at
    # the top, filled in at the bottom), a path with // inside a string.
    old = """{
  "client_id": "",
  "client_secret": "",
  "region": "eu",
  "rulesets": {"pve": true, "pvp": false, "rp": false, "rp_pvp": false},
  "keep_auction_days": 365,
  "addon_export_path": "C:\\\\WoW//AddOns\\\\x.lua",
  "my_note": "hello",
  "client_id": "abc",
  "client_secret": "xyz"
}
"""
    path.write_text(old, encoding="utf-8")
    cfg, created = load_config(path)
    assert not created
    assert (cfg.client_id, cfg.client_secret) == ("abc", "xyz")
    assert cfg.keep_auction_days == 365 and cfg.parallel_downloads == 3
    assert cfg.rulesets == {"pve": True, "pvp": False, "rp": False, "rp_pvp": False,
                            "other": True}
    assert cfg.addon_export_path == "C:\\WoW//AddOns\\x.lua"
    assert (tmp_path / "config.json.bak").read_text(encoding="utf-8") == old

    text = path.read_text(encoding="utf-8")
    for key in HELP:  # every setting is written, followed by its comment
        line = next(ln for ln in text.splitlines() if ln.strip().startswith(f'"{key}"'))
        assert f"// {HELP[key]}" in line
    assert text.count('"client_id"') == 1 and '"my_note": "hello"' in text

    # Reading it again gives the same values and does not rewrite the file.
    mtime = path.stat().st_mtime_ns
    again, _ = load_config(path)
    assert again == cfg and path.stat().st_mtime_ns == mtime

    # A broken file is reported and left untouched.
    path.write_text('{"region": "eu",, }', encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(path)
    assert path.read_text(encoding="utf-8") == '{"region": "eu",, }'


def test_unify_by_faction_button_backfills_history(tmp_path):
    import sqlite3

    from auction_forever.scheduler import Scheduler

    from auction_forever import statsjob

    cfg = Config(client_id="a", client_secret="b", data_dir=str(tmp_path))
    Downloader(cfg, client=FakeClient()).run_once()
    db_path = tmp_path / "history.db"
    statsjob.run(lambda *a: None, lambda: False, str(db_path), cfg)
    conn = sqlite3.connect(db_path)
    assert conn.execute("SELECT COUNT(*) FROM faction_hourly").fetchone()[0] == 3
    conn.execute("DELETE FROM faction_hourly")  # history saved before this version
    conn.execute("DELETE FROM faction_item_hourly")
    conn.commit()
    conn.close()

    scheduler = Scheduler(lambda: None, 15)
    assert scheduler.count_scans(db_path) == 3
    deleted, written, _updated, _rows = scheduler.unify_factions(
        db_path, scheduler.find_duplicates(db_path))
    assert (deleted, written) == (0, 3)
    conn = sqlite3.connect(db_path)
    rows = conn.execute("SELECT faction, houses FROM faction_hourly ORDER BY faction").fetchall()
    assert rows == [("pvp_alliance", 1), ("pvp_horde", 1), ("pvp_neutral", 1)]


def test_downloads_in_a_separate_process(tmp_path):
    from auction_forever.scheduler import Scheduler
    from auction_forever.worker import ProcessDownloader

    cfg = Config(client_id="a", client_secret="b", data_dir=str(tmp_path))
    scheduler = Scheduler(lambda: ProcessDownloader(cfg, client_factory=FakeClient), 15)
    try:
        result = scheduler.run_once()
        assert result.houses_saved == 3 and not result.errors
        run, _requests = scheduler.progress_snapshot()
        assert run.houses and _count(tmp_path, "snapshots") == 3
        # The same process (and its memory of the last download) is used again.
        assert scheduler.run_once().houses_saved == 0
        scheduler.clear_history(tmp_path / "history.db")
        assert scheduler.run_once().houses_saved == 3
    finally:
        scheduler.stop()


def test_hourly_lowest_all_matches_per_item_reads():
    import sqlite3
    from auction_forever import analysis
    from auction_forever.schema import SCHEMA
    conn = sqlite3.connect(":memory:")
    conn.executescript(SCHEMA)
    rows = []
    for item in (5, 7, 9):
        for h in range(10):
            price = 0 if (item, h) == (7, 3) else 100 + item * h
            rows.append(("eu", "pve_horde", (1000 + h) * 3600, item, 1, price, price, 1, 1, price))
    rows.append(("eu", "pve_alliance", 1005 * 3600, 5, 1, 1, 1, 1, 1, 1))
    conn.executemany("INSERT INTO faction_item_hourly VALUES (?,?,?,?,?,?,?,?,?,?)", rows)
    since = 1002 * 3600
    every = analysis.hourly_lowest_all(conn, "eu", "pve_horde", since)
    assert sorted(every) == [5, 7, 9]
    for item in (5, 7, 9):
        hours, prices = every[item]
        assert list(zip(hours, prices)) == analysis.hourly_lowest(
            conn, "eu", "pve_horde", item, since)
