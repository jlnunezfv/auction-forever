"""ECO-04 / report 46: read-only reproductions on throwaway databases (tmp dir).
Usage: python -I repro_fifo.py <worktree>/downloader"""
import sys, tempfile, pathlib
sys.path.insert(0, sys.argv[1])
from auction_forever import portfolio, flipresults
from auction_forever.history import HistoryDB
from auction_forever.market import WatchlistStore

DAY = 86400; NOW = 1_767_300_000

def db(tmp, name):
    p = pathlib.Path(tmp) / name; p.mkdir(); d = HistoryDB(p / "history.db"); c = d.conn
    c.execute("INSERT INTO houses (region, house_id, name, faction, server_type) VALUES ('eu',1,'Horde','horde','pve')")
    c.execute("INSERT INTO items (item_id, name, fetched_at) VALUES (10,'Ore',1)")
    for sfx in ("", "e"):
        c.execute("INSERT INTO item_kpis (region, scope, item_id, suffix, computed_at, window_hours, price_24h_80, p50,"
                  " min_price_now, grade) VALUES ('eu','pve_horde',10,?,?,336,1000,1000,900,'A')", (sfx, NOW))
    c.commit(); return d, WatchlistStore(p / "history.db")

def sale(c, key, t, q, net, sfx="", char="Me", outcome="sold", dep=0):
    c.execute("INSERT INTO my_auction_results (region, character, mail_key, received_at, outcome, item_id, quantity,"
              " net, deposit, imported_at, suffix) VALUES ('eu',?,?,?,?,10,?,?,?,?,?)", (char, key, t, outcome, q, net, dep, NOW, sfx))
    c.commit()

def inv(c, n, char="Me", sfx=""):
    c.execute("INSERT INTO my_inventory (region, character, market, item_id, suffix, name, location, count, updated_at)"
              " VALUES ('eu',?, 'pve_horde',10,?,'Ore','bags',?,?)", (char, sfx, n, NOW)); c.commit()

with tempfile.TemporaryDirectory() as tmp:
    # A. suffix: bought 1 "of the Eagle" at 50g, sold it for 60g net
    d, s = db(tmp, "a"); s.add_buy("eu", "pve_horde", 10, "e", 1, 500000, bought_at=NOW - 2*DAY)
    sale(d.conn, "k", NOW - DAY, 1, 600000, sfx="e")
    pf = portfolio.load(d.conn, "eu", "pve_horde", now=NOW)
    print("A suffix:", [(i["suffix"], i["sales"], i["cost"], i["profit"]) for i in pf.items], "realized", pf.summary["realized"])
    # B. partial coverage: 90 pre-existing units + 10 bought at 10s; 100 sold at 9s net each
    d, s = db(tmp, "b"); s.add_buy("eu", "pve_horde", 10, "", 10, 1000, bought_at=NOW - 2*DAY)
    sale(d.conn, "k", NOW - DAY, 100, 90000)
    pf = portfolio.load(d.conn, "eu", "pve_horde", now=NOW)
    print("B partial:", [(i["units"], i["sales"], i["cost"], i["profit"]) for i in pf.items], "realized", pf.summary["realized"])
    # C. holdings: 100 held, only 10 bought (10s), 90 farmed; price 10s
    d, s = db(tmp, "c"); s.add_buy("eu", "pve_horde", 10, "", 10, 1000, bought_at=NOW - 2*DAY); inv(d.conn, 100)
    pf = portfolio.load(d.conn, "eu", "pve_horde", now=NOW)
    h = pf.holdings[0]; print("C holdings:", h["units"], "value", h["value"], "cost", h["cost"], "unrealized", h["unrealized"])
    # D. flipresults: 100 old units posted before; flip of 100 @ 10s; old ones sell 9s net after the buy
    d, s = db(tmp, "d"); s.add_buy("eu", "pve_horde", 10, "", 100, 1000, bought_at=NOW - 2*DAY)
    sale(d.conn, "k", NOW - 2*DAY + 3600, 100, 100*900)
    fr = flipresults.load(d.conn, "eu", "pve_horde", now=NOW)
    f = fr.flips[0]; print("D flip:", f["status"], "sold", f["sold"], "result", f["result"])
    # E. Earthroot-like: 4302 @ 37c, nothing sold, 3 expiries, 8 days old
    d, s = db(tmp, "e"); s.add_buy("eu", "pve_horde", 10, "", 4302, 37, bought_at=NOW - 8*DAY)
    for i in range(3): sale(d.conn, f"x{i}", NOW - 7*DAY + i*3600, 400, 0, outcome="expired", dep=430)
    inv(d.conn, 4302)
    fr = flipresults.load(d.conn, "eu", "pve_horde", now=NOW)
    f = fr.flips[0]; print("E earthroot:", f["status"], "result", f["result"], "summary lost", fr.summary["lost"], "net", fr.summary["net"])
    # F. other character's sale of the same item consumes my flip
    d, s = db(tmp, "f"); s.add_buy("eu", "pve_horde", 10, "", 10, 1000, bought_at=NOW - 2*DAY)
    sale(d.conn, "k", NOW - DAY, 10, 10*1500, char="Alt")
    fr = flipresults.load(d.conn, "eu", "pve_horde", now=NOW)
    f = fr.flips[0]; print("F other char:", f["status"], "result", f["result"])
    # G. two identical purchases in the same second
    d, s = db(tmp, "g")
    import sqlite3
    for _ in range(2):
        d.conn.execute("INSERT OR IGNORE INTO my_buys (region, market, character, bought_at, item_id, suffix, quantity,"
                       " unit_price, source, paper) VALUES ('eu','pve_horde','Me',?,10,'',200,37,'buy tab',0)", (NOW,))
    print("G dedupe:", d.conn.execute("SELECT COUNT(*), SUM(quantity) FROM my_buys").fetchone())
