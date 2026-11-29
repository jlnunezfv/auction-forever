import gzip
import json
from datetime import datetime, timezone

from auction_forever.api import ApiError
from auction_forever.config import Config, load_config
from auction_forever.downloader import Downloader, classify_house, classify_ruleset
from auction_forever.storage import to_lua

HOUSES = [
    {"id": 110, "name": "Alliance Auction House", "key": {"href": "x"}},
    {"id": 111, "name": "Horde Auction House", "key": {"href": "x"}},
    {"id": 112, "name": "Blackwater Auction House", "key": {"href": "x"}},
]


class FakeClient:
    def __init__(self):
        self.calls = []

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
            if "/112/" in path:
                raise ApiError("not found", 404)
            return {"auctions": [{"id": 9, "item": {"id": 2589}, "quantity": 20,
                                  "unit_price": 150, "time_left": "LONG"}]}, {}
        house_id = int(path.rsplit("/", 1)[1])
        if if_modified_since:
            return None, {}
        return {"id": house_id, "name": "x", "auctions": [
            {"id": 1, "item": {"id": 2589}, "buyout": 1000, "quantity": 5},
            {"id": 2, "item": {"id": 2589}, "buyout": 300, "quantity": 1},
            {"id": 3, "item": {"id": 4306}, "bid": 50, "quantity": 1},
        ]}, {"Last-Modified": "Sun, 29 Nov 2026 10:00:00 GMT"}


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
    # Only pve and pvp are enabled by default, so rp rulesets are never queried.
    assert "/data/wow/ruleset/3/auctions/" not in client.calls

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

    from auction_forever.dashboard_data import DashboardData
    _, auctions, _ = DashboardData(tmp_path / "history.db").latest_totals()
    assert auctions == 4 + 3  # alliance: 3 + 1 commodity; neutral has no commodities


def test_second_run_skips_unchanged(tmp_path):
    cfg = Config(client_id="a", client_secret="b", data_dir=str(tmp_path))
    downloader = Downloader(cfg, client=FakeClient())
    downloader.run_once()
    second = downloader.run_once()
    assert second.houses_saved == 0
    assert second.houses_unchanged == 3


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
