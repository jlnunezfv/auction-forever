from auction_forever import dbfiles, myauctions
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
    conn = dbfiles.connect(tmp_path / "history.db")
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


def _post(conn, at, qty, price, auction_id=None, market="pve_alliance", char="Me"):
    conn.execute("INSERT INTO my_posts (region, character, posted_at, item_id, suffix, quantity,"
                 " unit_price, duration_h, market, imported_at, auction_id, id_match) VALUES"
                 " ('eu', ?, ?, ?, '', ?, ?, 24, ?, 0, ?, ?)",
                 # PR 4 review: an id with no id_match is not trusted; these ids are sure
                 (char, at, ORE, qty, price, market, auction_id,
                  "single" if auction_id else None))


def test_posts_after_the_latest_scan_are_listed(tmp_path):
    db = make(tmp_path)
    conn = dbfiles.connect(tmp_path / "history.db")
    last = conn.execute("SELECT MAX(taken_at) FROM snapshots WHERE house_id = ?",
                        (ALLIANCE.id,)).fetchone()[0]
    sold = conn.execute("SELECT auction_id FROM auctions WHERE house_id=110 AND"
                        " ended_at IS NOT NULL LIMIT 1").fetchone()[0]
    _scan(conn, last - 7200, [(ORE, 3, 500, "Me Forever", None)])
    _post(conn, last - 9000, 2, 130)                  # before the scan: the scan covers it
    _post(conn, last - 600, 5, 110)                   # after it: not scanned yet
    _post(conn, last - 500, 1, 105, auction_id=sold)  # after it, but the API saw it end
    _post(conn, last - 400, 4, 99, char="Alt")        # a character never scanned: still mine
    _post(conn, last - 30 * 3600, 6, 90)              # too old to still be listed
    _post(conn, last - 300, 7, 95, market="pve_horde")  # Horde: never scanned there
    conn.commit()
    mine = myauctions.load(conn, "eu", now=last + 600)
    posts = {r["unit_price"]: r for r in mine.listed if r.get("source") == "post"}
    assert sorted(posts) == [95, 99, 110]
    assert mine.posted_unscanned == 3
    assert posts[110]["seen_from"] == "Your post (not scanned yet)"
    assert posts[110]["why"].startswith("Posted with Price Broker")
    assert 22 < posts[110]["hours_high"] <= 24 and posts[110]["character"] == "Me"
    assert posts[110]["market"] == "PvE Alliance" and posts[95]["market"] == "PvE Horde"
    assert posts[110]["chance_left"] is not None
    assert any(r["unit_price"] == 105 and r.get("source") == "post" for r in mine.ended)
    assert "Alt" in mine.characters
    scanned = [r for r in mine.listed if r.get("source") != "post"]
    assert [r["seen_from"] for r in scanned] == ["In-game scan"] * len(scanned)
    conn.close()
    db.close()
