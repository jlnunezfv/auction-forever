import urllib.error
from datetime import timedelta

import pytest

from auction_forever import wowhead
from auction_forever.dashboard_data import DashboardData, sells_within
from auction_forever.history import HistoryDB
from test_dashboard_data import make_db
from test_history import HOUSE, T0


def test_names_from_wowhead_answers():
    xml = ('<?xml version="1.0"?><wowhead><item id="2589"><name><![CDATA[Linen Cloth]]></name>'
           '<quality id="1">Common</quality></item></wowhead>')
    assert wowhead.name_from_xml(xml) == "Linen Cloth"
    assert wowhead.name_from_xml("<wowhead><error>Item not found!</error></wowhead>") is None
    page = ('<html><head><meta property="og:title" content="Arthas&#039; Tears">'
            '<title>Arthas\' Tears - Item - World of Warcraft</title></head></html>')
    assert wowhead.name_from_page(page) == "Arthas' Tears"
    assert wowhead.name_from_page("<title>Linen Cloth - Item - WoW Forever</title>") == \
        "Linen Cloth"
    assert wowhead.name_from_page("<title>Search - Wowhead</title>") is None
    assert wowhead.item_url(2589) == "https://www.wowhead.com/forever/item=2589"


def test_fetch_name_falls_back_to_the_page():
    calls = []

    def get(url):
        calls.append(url)
        if url.endswith("&xml"):
            raise urllib.error.HTTPError(url, 404, "not found", {}, None)
        return "<title>Silk Cloth - Item - World of Warcraft</title>"

    assert wowhead.fetch_name(4306, get) == "Silk Cloth"
    assert calls == ["https://www.wowhead.com/forever/item=4306&xml",
                     "https://www.wowhead.com/forever/item=4306"]

    def down(url):
        raise urllib.error.URLError("offline")

    with pytest.raises(OSError):
        wowhead.fetch_name(4306, down)


def test_wowhead_names_column_and_switch(tmp_path):
    data = make_db(tmp_path)
    wowhead.save_name(tmp_path / "history.db", 2589, "Linen Cloth (Wowhead)")
    latest, first = data.snapshots()
    rows, _ = data.auctions(first, "listed", sort="auction_id")
    assert [(r[0], r[2], r[12]) for r in rows] == [
        (1, "Linen Cloth", "Linen Cloth (Wowhead)"), (2, "Linen Cloth", "Linen Cloth (Wowhead)"),
        (4, "Silk Cloth", None)]
    data.name_source = "wowhead"
    rows, _ = data.auctions(first, "listed", sort="auction_id")
    assert [r[2] for r in rows] == ["Linen Cloth (Wowhead)"] * 2 + ["Silk Cloth"]
    rows, total = data.auctions(first, "listed", name="wowhead")
    assert total == 2
    rows, _ = data.items(None, sort="item_id", descending=False)
    assert [(r[0], r[1], r[-1]) for r in rows] == [
        (2589, "Linen Cloth (Wowhead)", "Linen Cloth (Wowhead)"), (4306, "Silk Cloth", None)]
    assert data.book("eu", 110, 2589, first.taken_at)[0][10] == "Linen Cloth (Wowhead)"
    info = data.auction_detail("eu", 110, 1)
    assert info["wowhead_name"] == "Linen Cloth (Wowhead)"


def test_expected_sales_in_the_book():
    # 10 units per hour: 10 in 1 h, 20 in 2 h, 80 in 8 h, 240 in 24 h.
    assert sells_within(0, 10, 10) == "1 h"
    assert sells_within(5, 15, 10) == "part in 1 h"
    assert sells_within(10, 20, 10) == "2 h"
    assert sells_within(30, 80, 10) == "8 h"
    assert sells_within(200, 300, 10) == "part in 24 h"
    assert sells_within(240, 250, 10) == "later"
    assert sells_within(0, 1, None) == "no sales data"


def test_item_velocity(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    for h in range(4):
        db.record("eu", HOUSE, [{"id": 100 + h, "item": {"id": 2589}, "quantity": 5 + h % 2,
                                 "unit_price": 100, "time_left": "VERY_LONG"}],
                  T0 + timedelta(hours=h))
    db.compute_kpis("eu")
    db.close()
    data = DashboardData(tmp_path / "history.db")
    assert data.item_velocity("eu", 110, 2589) > 0
    assert data.item_velocity("eu", 110, 999) is None


def test_crawler_asks_unnamed_items_first(tmp_path):
    data = make_db(tmp_path)
    db = HistoryDB(tmp_path / "history.db")
    db.save_items([(765, "", None)], T0)  # unknown to Blizzard
    db.close()
    wowhead.save_name(tmp_path / "history.db", 2589, "Linen Cloth")  # already known
    assert wowhead.pending_items(tmp_path / "history.db") == [765, 4306]

    asked, waits = [], []

    def fetch(item_id):
        asked.append(item_id)
        if len(asked) == 1:
            raise urllib.error.HTTPError("u", 429, "slow down", {"Retry-After": "120"}, None)
        return None if item_id == 765 else "Silk Cloth"

    crawler = wowhead.NameCrawler(tmp_path / "history.db", fetch=fetch,
                                  sleep=lambda s: waits.append(s) and False)
    crawler.run()
    assert asked == [765, 765, 4306]
    assert waits == [120.0, 15, 15]  # Retry-After honoured, then one every 15 s
    assert crawler.found == 1 and "finished" in crawler.status
    assert wowhead.pending_items(tmp_path / "history.db") == []
    data.name_source = "wowhead"
    rows, _ = data.items(None, sort="item_id", descending=False)
    names = {r[0]: r[1] for r in rows}
    assert names[4306] == "Silk Cloth"


def test_crawler_stops_when_refused(tmp_path):
    make_db(tmp_path)

    def fetch(item_id):
        raise urllib.error.HTTPError("u", 403, "forbidden", {}, None)

    crawler = wowhead.NameCrawler(tmp_path / "history.db", fetch=fetch, sleep=lambda s: False)
    crawler.run()
    assert "refused" in crawler.status
    assert len(wowhead.pending_items(tmp_path / "history.db")) == 2


def test_seconds_between_requests_setting():
    from auction_forever.config import Config

    assert Config(client_id="a", client_secret="b").wowhead_seconds == 15
    assert not Config(client_id="a", client_secret="b", wowhead_seconds=5).validate()
    assert Config(client_id="a", client_secret="b", wowhead_seconds=1).validate()
    setting = {"s": 5}
    crawler = wowhead.NameCrawler("x.db", interval=lambda: setting["s"])
    assert crawler.interval == 5
    setting["s"] = 0.5  # never faster than the floor
    assert crawler.interval == wowhead.MIN_INTERVAL == 2
