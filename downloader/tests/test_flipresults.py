from auction_forever import flipresults as fr
from auction_forever.dashboard_data import format_money
from auction_forever.history import HistoryDB
from auction_forever.market import MarketData, WatchlistStore

DAY = 86400
NOW = 1_767_300_000


def buy(at, qty, price, item=10, target=None, char="Me"):
    return {"item_id": item, "suffix": "", "market": "pve_horde", "character": char,
            "bought_at": at, "quantity": qty, "unit_price": price, "target_price": target}


def test_group_buys_joins_purchases_close_in_time():
    flips = fr.group_buys([buy(0, 2, 100), buy(600, 3, 200), buy(10 * 3600, 1, 50),
                           buy(700, 1, 10, item=11)], 60)
    assert [(f["item_id"], f["units"], f["cost"], f["buys"]) for f in flips] == [
        (10, 5, 800, 2), (11, 1, 10, 1), (10, 1, 50, 1)]
    assert len(fr.group_buys([buy(0, 1, 1), buy(60, 1, 1)], 0)) == 2


def test_follow_and_classify_outcomes():
    flips = fr.group_buys([buy(0, 4, 100), buy(DAY, 2, 100)], 60)
    results = [
        {"received_at": -10, "outcome": "sold", "quantity": 9, "net": 9000},  # before: ignored
        {"received_at": 100, "outcome": "expired", "quantity": 4, "deposit": 20},
        {"received_at": 200, "outcome": "sold", "quantity": 4, "net": 600},
        {"received_at": DAY + 5, "outcome": "sold", "quantity": 1, "net": 50},
    ]
    fr.follow(flips, results)
    first, second = flips
    assert (first["sold"], first["left"], first["deposits"], first["expiries"]) == (4, 0, 20, 1)
    assert (second["sold"], second["left"]) == (1, 1)
    fr.classify(first, 2 * DAY, None)
    assert first["status"] == "profit" and first["result"] == 600 - 400 - 20
    fr.classify(second, 2 * DAY, 80)
    assert second["status"] == "pending" and second["result"] is None
    fr.classify(second, DAY + 8 * DAY, 80)
    # the result is money really in and out; the stock left is shown apart
    assert second["status"] == "unsold" and second["result"] == 50 - 200
    assert second["held_value"] == 80 and second["estimate"] == 50 + 80 - 200


def test_expired_mails_take_their_deposit_from_the_post():
    """Black Pearl, 2026-12-16: 6 expired mails with no deposit showed 0c lost
    deposits and a +58 % return (stock value counted as profit)."""
    H = 3600
    posts = [{"character": "Me", "item_id": 10, "posted_at": 100, "quantity": 192,
              "duration_h": 2, "deposit": 9600},
             {"character": "Me", "item_id": 10, "posted_at": 10 * H, "quantity": 140,
              "duration_h": 2, "deposit": 7000},
             {"character": "Me", "item_id": 10, "posted_at": 20 * H, "quantity": 52,
              "duration_h": 24, "deposit": 31200}]
    results = [
        {"character": "Me", "item_id": 10, "received_at": 100 + 2 * H + 30,
         "outcome": "expired", "quantity": 192, "deposit": None},
        {"character": "Me", "item_id": 10, "received_at": 11 * H, "outcome": "sold",
         "quantity": 12, "net": 3600, "deposit": 600},
        {"character": "Me", "item_id": 10, "received_at": 12 * H + 60, "outcome": "expired",
         "quantity": 128, "deposit": None},
        {"character": "Me", "item_id": 10, "received_at": 44 * H, "outcome": "expired",
         "quantity": 52, "deposit": None},
        # no post behind it: median deposit per unit of the item's posts (50c)
        {"character": "Me", "item_id": 10, "received_at": 90 * H, "outcome": "cancelled",
         "quantity": 10, "deposit": None},
        {"character": "Me", "item_id": 99, "received_at": 90 * H, "outcome": "expired",
         "quantity": 1, "deposit": None},
    ]
    fr.fill_deposits(results, posts)
    assert [r.get("deposit") for r in results] == [9600, 600, 6400, 31200, 500, 0]
    assert [r.get("deposit_basis") for r in results] == [
        "post", None, "post", "post", "median", "unknown"]
    flips = fr.group_buys([buy(0, 192, 1186)], 60)
    fr.follow(flips, results[:4])
    f = flips[0]
    assert (f["deposits"], f["expiries"], f["sold"]) == (9600 + 6400 + 31200, 3, 12)
    fr.classify(f, 8 * DAY, 2000)
    assert f["status"] == "unsold"
    assert f["result"] == 3600 - 192 * 1186 - 47200 < 0 and f["roi"] < 0
    assert f["estimate"] == f["result"] + 180 * 2000


def test_failed_after_expiries_and_loss(monkeypatch):
    monkeypatch.setattr(fr, "MAX_EXPIRIES", 2)
    f = fr.group_buys([buy(0, 1, 1000)], 60)
    fr.follow(f, [{"received_at": t, "outcome": "expired", "quantity": 1, "deposit": 5}
                  for t in (10, 20)])
    fr.classify(f[0], 30, 0)
    assert f[0]["status"] == "unsold" and f[0]["result"] == -1010
    g = fr.group_buys([buy(0, 1, 1000)], 60)
    fr.follow(g, [{"received_at": 10, "outcome": "sold", "quantity": 1, "net": 900}])
    fr.classify(g[0], 20, None)
    assert g[0]["status"] == "loss" and g[0]["roi"] == -0.1
    s = fr.summarize(f + g)
    assert (s["attempted"], s["succeeded"], s["failed"], s["won"], s["lost"]) == (2, 0, 2, 0,
                                                                                  -1110)
    assert s["profitability"] == -1110 / 2000 and s["success_rate"] == 0


def test_load_from_database(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    c = db.conn
    c.execute("INSERT INTO items (item_id, name, fetched_at) VALUES (10, 'Copper Ore', 1)")
    c.execute("INSERT INTO item_kpis (region, scope, item_id, suffix, computed_at, window_hours,"
              " price_24h_80, p50, min_price_now, grade) VALUES ('eu', 'pve_horde', 10, '', ?,"
              " 336, 1000, 1000, 900, 'A')", (NOW,))
    c.execute("INSERT INTO my_auction_results (region, character, mail_key, received_at, outcome,"
              " item_id, quantity, net, deposit, imported_at) VALUES ('eu', 'Me', 'k1', ?, 'sold',"
              " 10, 5, 4750, 0, ?)", (NOW - DAY, NOW))
    c.commit()
    store = WatchlistStore(tmp_path / "history.db")
    store.add_buy("eu", "pve_horde", 10, "", 5, 600, bought_at=NOW - 2 * DAY, target_price=1000)
    store.add_buy("eu", "pve_horde", 10, "", 2, 500, bought_at=NOW - 3600)
    store.add_buy("eu", "pve_horde", 10, "", 1, 1, paper=True, bought_at=NOW - 3600)
    res = fr.load(c, "eu", "pve_horde", now=NOW)
    assert [f["status"] for f in res.flips] == ["pending", "profit"]
    assert res.flips[1]["result"] == 4750 - 3000 and res.flips[1]["name"] == "Copper Ore"
    s = res.summary
    assert (s["attempted"], s["succeeded"], s["pending"], s["net"]) == (2, 1, 1, 1750)
    md = MarketData(tmp_path / "history.db")
    assert md.flip_results("pve_horde", days=0).summary["attempted"] == 2


def test_negative_money_text():
    assert format_money(-12345) == "-1g 23s 45c"


def test_purchases_for_crafting_are_not_flips(tmp_path):
    """PR 5 (A4-17): the buyLog's section (flip / craft / list) is kept on
    import; reagents bought for crafting are left out of My flips, and a
    purchase imported before PR 5 gets it when the file is read again."""
    from auction_forever import ownresults

    def entry(at, item, source):
        extra = f', ["source"] = "{source}"' if source else ""
        return (f'{{ ["at"] = {at}, ["itemID"] = {item}, ["quantity"] = 2, ["unitPrice"] = 500,'
                f' ["market"] = "pve_horde", ["character"] = "Me"{extra} }},')
    saved = ('PriceBrokerForeverDB = { ["buyLog"] = { ' + entry(NOW - 3 * DAY, 10, "flip")
             + entry(NOW - 2 * DAY, 11, "craft") + entry(NOW - DAY, 12, "list")
             + entry(NOW - DAY + 60, 13, None) + ' } }').encode()
    db = HistoryDB(tmp_path / "history.db")
    c = db.conn
    ownresults.import_broker(c, ownresults.read_broker(saved), "eu", now=NOW)
    # as an older app stored it: no section
    c.execute("UPDATE my_buys SET buy_for = NULL WHERE item_id = 10")
    c.commit()
    ownresults.import_broker(c, ownresults.read_broker(saved), "eu", now=NOW)
    rows = c.execute("SELECT item_id, source, buy_for FROM my_buys ORDER BY item_id").fetchall()
    assert rows == [(10, "buy tab", "flip"), (11, "buy tab", "craft"), (12, "buy tab", "list"),
                    (13, "buy tab", None)]
    res = fr.load(c, "eu", "pve_horde", now=NOW)
    assert sorted((f["item_id"], f["buy_for"]) for f in res.flips) == [
        (10, "Flips"), (12, "Buy list"), (13, "Not recorded")]
    assert res.summary["craft_buys_left_out"] == 1
    db.close()
