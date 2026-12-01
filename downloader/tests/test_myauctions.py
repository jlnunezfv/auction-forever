import sqlite3
from auction_forever import myauctions
from test_analysis import make
from test_kpis import ALLIANCE, ORE


def _scan(conn, started_at, rows):
    conn.execute("INSERT INTO addon_scans (scan_id, region, character, house_label, started_at,"
                 " rows_stored, api_house_id, status) VALUES (?, 'eu', 'Me', 'Alliance', ?, ?,"
                 " 110, 'complete')", (f"{started_at}-Alliance", started_at, len(rows)))
    for n, (item, qty, price, seller, auction_id) in enumerate(rows):
        conn.execute("INSERT INTO addon_auctions (scan_id, row_no, item_id, suffix, quantity,"
                     " buyout, unit_price, time_left, seller, match, auction_id) VALUES"
                     " (?, ?, ?, '', ?, ?, ?, 3, ?, ?, ?)",
                     (f"{started_at}-Alliance", n, item, qty, qty * price, price, seller,
                      "matched" if auction_id else "not_found", auction_id))


def test_my_auctions_are_followed_and_judged(tmp_path):
    db = make(tmp_path)
    conn = sqlite3.connect(tmp_path / "history.db")
    last = conn.execute("SELECT MAX(taken_at) FROM snapshots WHERE house_id = ?",
                        (ALLIANCE.id,)).fetchone()[0]
    expensive = conn.execute("SELECT auction_id FROM auctions WHERE house_id=110 AND"
                             " unit_price=500 AND ended_at IS NULL").fetchone()[0]
    old_500 = conn.execute("SELECT auction_id FROM auctions WHERE house_id=110 AND"
                           " unit_price=500 AND ended_at IS NOT NULL LIMIT 1").fetchone()[0]
    _scan(conn, last - 3600, [
        (ORE, 3, 500, "Me Forever", expensive),   # listed, far above what sells
        (ORE, 11, 100, "Me Forever", None),       # not matched, an identical one is listed
        (ORE, 7, 90, "Me-Forever", None),         # not matched, nothing like it any more
        (ORE, 4, 120, "Someone", None),           # not mine: never shown
    ])
    _scan(conn, last - 3 * 3600, [(ORE, 3, 500, "Me Forever", old_500)])  # ended since
    conn.execute("INSERT INTO my_auction_results (region, house_id, character, mail_key,"
                 " received_at, outcome, item_id, item_name, quantity, unit_price, gross, cut,"
                 " deposit, net, imported_at) VALUES ('eu', 110, 'Me', 'k1', ?, 'sold', ?,"
                 " 'Iron Ore', 10, 100, 1000, 50, 0, 950, 0)", (last - 3600, ORE))
    conn.execute("INSERT INTO my_auction_results (region, house_id, character, mail_key,"
                 " received_at, outcome, item_id, item_name, quantity, imported_at) VALUES"
                 " ('eu', 110, 'Me', 'k2', ?, 'expired', ?, 'Iron Ore', 3, 0)",
                 (last - 7200, ORE))
    conn.commit()
    steps = []
    mine = myauctions.load(conn, "eu", now=last + 600,
                           progress=lambda text, d=None, n=None: steps.append(text))
    assert any(s.startswith("analysing") for s in steps)
    listed = {r["unit_price"]: r for r in mine.listed}
    assert sorted(listed) == [100, 500]
    high = listed[500]
    assert high["advice"] == myauctions.REPOST and high["tone"] == "red"
    assert high["suggested"] == 100 and high["cheaper_units"] >= 15
    assert high["chance_left"] < 0.8 and high["lowest_other"] == 100
    assert high["market"] == "PvE Alliance" and high["character"] == "Me"
    assert 0 < high["hours_high"] <= 24
    low = listed[100]
    assert low["undercut"] == "Cheapest" and low["chance_left"] is not None
    gone = {(r["unit_price"], r["outcome"]) for r in mine.ended}
    assert (90, "gone") in gone and any(p == 500 for p, _o in gone)
    h = mine.history[0]
    assert (h["sold"], h["expired"], h["net"], h["sell_through"]) == (1, 1, 950, 0.5)
    s = mine.summary
    assert s["listed"] == 2 and s["repost"] == 1 and s["net_7d"] == 950
    assert s["sell_through_30d"] == 0.5 and "Me" in mine.characters
    conn.close()
    db.close()


def test_hours_left_and_character():
    assert myauctions.character_of("Jhul Banker") == "Jhul"
    assert myauctions.character_of("Jhul-Realm") == "Jhul"
    low, high = myauctions.hours_left("VERY_LONG", 0, 3600 * 2)
    assert (low, high) == (10, 22)  # 12 to 48 h two hours ago, at most 24 h listings
    low, high = myauctions.hours_left("LONG", 0, 3600, first_seen=-23 * 3600)
    assert high == 0
