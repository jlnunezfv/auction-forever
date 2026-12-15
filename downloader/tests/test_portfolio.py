from auction_forever import portfolio
from auction_forever.history import HistoryDB
from auction_forever.market import MarketData, WatchlistStore

DAY = 86400
NOW = 1_767_300_000


def test_fifo_costs_matches_oldest_first():
    costs, lots = portfolio.fifo_costs([(1, 5, 100), (2, 5, 200)], [(3, 7), (4, 2)])
    assert costs == {0: 5 * 100 + 2 * 200, 1: 2 * 200}
    assert lots == [(1, 200)]
    # a sale before any purchase has no cost (farmed units)
    costs, lots = portfolio.fifo_costs([(5, 2, 50)], [(1, 3)])
    assert costs == {0: 0} and lots == [(2, 50)]


def make_db(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    c = db.conn
    c.execute("INSERT INTO houses (region, house_id, name, faction, server_type)"
              " VALUES ('eu', 1, 'Horde', 'horde', 'pve')")
    c.execute("INSERT INTO items (item_id, name, fetched_at) VALUES (10, 'Copper Ore', 1)")
    c.execute("INSERT INTO item_kpis (region, scope, item_id, suffix, computed_at, window_hours,"
              " price_24h_80, p50, min_price_now, grade) VALUES ('eu', 'pve_horde', 10, '', ?, 336,"
              " 1000, 1000, 900, 'A')", (NOW,))
    c.execute("INSERT INTO my_inventory (region, character, market, item_id, suffix, name,"
              " location, count, updated_at) VALUES ('eu', 'Me', 'pve_horde', 10, '', 'Copper Ore',"
              " 'bags', 4, ?)", (NOW,))
    c.execute("INSERT INTO my_auction_results (region, character, mail_key, received_at, outcome,"
              " item_id, quantity, net, deposit, imported_at) VALUES ('eu', 'Me', 'k1', ?, 'sold',"
              " 10, 6, 5700, 0, ?)", (NOW - DAY, NOW))
    c.execute("INSERT INTO my_auction_results (region, character, mail_key, received_at, outcome,"
              " item_id, quantity, net, deposit, imported_at) VALUES ('eu', 'Me', 'k2', ?,"
              " 'expired', 10, 2, 0, 30, ?)", (NOW - DAY, NOW))
    c.commit()
    return db


def test_portfolio_profit_and_holdings(tmp_path):
    db = make_db(tmp_path)
    store = WatchlistStore(tmp_path / "history.db")
    store.add_buy("eu", "pve_horde", 10, "", 10, 500, bought_at=NOW - 2 * DAY)
    pf = portfolio.load(db.conn, "eu", "pve_horde", now=NOW)
    item = pf.items[0]
    assert item["units"] == 6 and item["cost"] == 3000 and item["profit"] == 2700
    h = pf.holdings[0]
    assert h["units"] == 4 and h["cost"] == 4 * 500
    assert h["value"] == int(4 * 1000 * 0.95)
    assert pf.summary["deposits"] == 30 and pf.summary["bought"] == 5000
    assert pf.summary["cash"] == 5700 - 30 - 5000


def test_paper_trade_closes_after_its_horizon(tmp_path):
    db = make_db(tmp_path)
    store = WatchlistStore(tmp_path / "history.db")
    store.add_buy("eu", "pve_horde", 10, "", 2, 400, paper=True, target_price=1000,
                  bought_at=NOW - 3 * DAY)
    paper = portfolio.paper_trades(db.conn, "eu", NOW)
    assert paper[0]["status"] == "not sold"
    assert paper[0]["result"] == int(900 * 2 * 0.95) - 800
    md = MarketData(tmp_path / "history.db")
    assert md.portfolio("pve_horde").paper[0]["status"] == "not sold"
    assert md.buys()[0]["paper"] == 1
    store.add_shopping("eu", "pve_horde", 10, "", 450, 5, 1000)
    assert md.shopping()[0]["max_price"] == 450


def test_holdings_filtered_by_character(tmp_path):
    db = make_db(tmp_path)
    db.conn.execute("INSERT INTO my_inventory (region, character, market, item_id, suffix, name,"
                    " location, count, updated_at) VALUES ('eu', 'Alt', 'pve_horde', 10, '',"
                    " 'Copper Ore', 'bank', 6, ?)", (NOW,))
    db.conn.commit()
    pf = portfolio.load(db.conn, "eu", "pve_horde", now=NOW)
    assert pf.characters == ["Alt", "Me"]
    h = pf.holdings[0]
    assert h["units"] == 10 and h["bags"] == 4 and h["bank"] == 6
    assert h["characters"] == "Alt 6, Me 4"
    pf = portfolio.load(db.conn, "eu", "pve_horde", now=NOW, character="Me")
    h = pf.holdings[0]
    assert h["units"] == 4 and h["bank"] == 0 and h["characters"] == "Me 4"
    assert pf.summary["value"] == int(4 * 1000 * 0.95)
    assert pf.characters == ["Alt", "Me"]
    assert portfolio.load(db.conn, "eu", "pve_horde", now=NOW, character="Nobody").holdings == []
