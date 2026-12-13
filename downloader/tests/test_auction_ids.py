"""PR 4 (finding A5-04): the auction id of a post says how sure it is, and a
guessed id never pairs a post with its mail."""

from auction_forever import migrations, ownresults, sellresults
from auction_forever.history import HistoryDB

T0 = 1767225600
H = 3600


def saved(match_a, match_b):
    def post(at, price, auction, match):
        extra = f', ["idMatch"] = "{match}"' if match else ""
        return (f'{{ ["at"] = {at}, ["itemID"] = 2589, ["quantity"] = 5, ["unitPrice"] = {price},'
                f' ["duration"] = 2, ["market"] = "pve_horde", ["character"] = "Tester",'
                f' ["status"] = "posted", ["auctionID"] = {auction}{extra} }},')
    # the game's ids came swapped: the 1100 post got the id of the 1200 auction
    return ('PriceBrokerForeverDB = { ["postLog"] = { ' + post(T0, 1100, 2, match_a)
            + post(T0 + 1, 1200, 1, match_b) + ' } }').encode()


def mail(conn, auction_id, unit):
    conn.execute(
        "INSERT INTO my_auction_results (region, character, mail_key, received_at, outcome,"
        " item_id, quantity, unit_price, gross, cut, imported_at, auction_id) VALUES"
        " ('eu', 'Tester', ?, ?, 'sold', 2589, 5, ?, ?, NULL, 0, ?)",
        (f"m{auction_id}", T0 + H, unit, unit * 5, auction_id))


def sold_by_price(tmp_path, match_a, match_b):
    db = HistoryDB(tmp_path / "history.db")
    ownresults.import_broker(db.conn, ownresults.read_broker(saved(match_a, match_b)), "eu", now=T0)
    mail(db.conn, 2, 1200)   # the 1200 auction sold (its real id is 2)
    db.conn.commit()
    res = sellresults.load(db.conn, "eu", now=T0 + 2 * H)
    rows = db.conn.execute("SELECT unit_price, auction_id, id_match FROM my_posts"
                           " ORDER BY unit_price").fetchall()
    db.close()
    return {p["unit_price"]: p["sold"] for p in res.posts}, rows


def test_import_keeps_how_the_id_was_matched(tmp_path):
    _sold, rows = sold_by_price(tmp_path, "fifo", "fifo")
    assert rows == [(1100, 2, "fifo"), (1200, 1, "fifo")]   # kept as sent, marked unsure


def test_a_guessed_id_does_not_pair_the_mail(tmp_path):
    sold, _ = sold_by_price(tmp_path, "fifo", "fifo")
    assert sold == {1100: 0, 1200: 5}   # paired by price, not by the swapped id


def test_a_sure_id_pairs_the_mail(tmp_path):
    sold, _ = sold_by_price(tmp_path, "single", "single")
    assert sold == {1100: 5, 1200: 0}   # the id is trusted (here it was wrong on purpose)


def test_trusted_id():
    assert ownresults.trusted_id({"auction_id": 5, "id_match": "same"}) == 5
    assert ownresults.trusted_id({"auction_id": 5, "id_match": None}) == 5
    for unsure in ("fifo", "foreign", "lifo"):
        assert ownresults.trusted_id({"auction_id": 5, "id_match": unsure}) is None


def test_migration_21_marks_old_ids_near_another_post(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    ownresults.import_broker(db.conn, ownresults.read_broker(saved(None, None)), "eu", now=T0)
    lone = (b'PriceBrokerForeverDB = { ["postLog"] = { { ["at"] = ' + str(T0 + 5 * H).encode()
            + b', ["itemID"] = 2589, ["quantity"] = 5, ["unitPrice"] = 1300, ["duration"] = 2,'
            b' ["character"] = "Tester", ["status"] = "posted", ["auctionID"] = 9 } } }')
    ownresults.import_broker(db.conn, ownresults.read_broker(lone), "eu", now=T0)
    db.conn.execute("UPDATE my_posts SET id_match = NULL")
    db.conn.execute("UPDATE meta SET value='20' WHERE key='schema_version'")
    db.conn.commit()
    assert migrations.apply(db.conn) == [21]
    rows = db.conn.execute("SELECT unit_price, auction_id, id_match FROM my_posts"
                           " ORDER BY unit_price").fetchall()
    # nothing deleted or changed: the two posts a second apart are only marked
    assert rows == [(1100, 2, "lifo"), (1200, 1, "lifo"), (1300, 9, None)]
    db.close()
