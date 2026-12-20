"""Mailbox results: commodity prices from the invoice bid, mails recorded twice
by scanner addons before 1.7.0 (ingame.import_mails, migration 19), the API
auction of a sale (ingame._mail_auction / match_mails) and the sale check
(checks.sale_check) with your Price Broker posts."""

from auction_forever import checks, dbfiles, ingame, migrations, scanner_note
from auction_forever.history import HistoryDB
from auction_forever.scan_reader import _mail_from_table

HOUSE_ID = 110
AT = 1_796_600_000


def _key(at, outcome, subject, money, qty, bid, buyout, other=""):
    sig = "|".join(str(x) for x in (outcome, subject, money, qty, bid, buyout, other))
    return f"{at}:{sig}"


def _mail(at, outcome, subject, money, qty, bid="", buyout="", other="", **extra):
    data = {"mailKey": _key(at, outcome, subject, money, "" if qty is None else qty, bid,
                            buyout, other),
            "outcome": outcome, "receivedAt": at, "region": "eu", "character": "Jhul",
            "house": "Horde", "subject": subject, "itemName": subject.split(": ")[1],
            "itemID": 5504, "quantity": qty, "money": money, "otherPlayer": other or None}
    if bid != "":
        data["bid"] = bid
    if buyout != "":
        data["buyout"] = buyout
    data.update(extra)
    return _mail_from_table(data)


def _db(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    return db, db.conn


def _auction(conn, auction_id, ended_at, outcome="sold", unit=70, qty=9, item=5504,
             signal=None):
    conn.execute(
        "INSERT INTO auctions (region, house_id, auction_id, item_id, unit_price,"
        " start_quantity, quantity, first_seen, last_seen, ended_at, outcome, cancel_signal)"
        " VALUES ('eu', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (HOUSE_ID, auction_id, item, unit, qty, qty, ended_at - 7200, ended_at - 3600,
         ended_at, outcome, signal))
    conn.commit()


def test_mail_key_fields_and_second_reads():
    key = _key(AT, "sold", "Auction successful: Tangy Clam Meat (9)", 637, 9, 630, 9) + "+"
    fields = ingame.mail_key_fields(key)
    assert fields == {"outcome": "sold", "subject": "Auction successful: Tangy Clam Meat (9)",
                      "money": 637, "quantity": 9, "bid": 630, "buyout": 9, "other": ""}
    taken = ingame.mail_key_fields(
        _key(AT + 3, "sold", "Auction successful: Tangy Clam Meat (9)", 0, 9, 630, 9))
    assert not ingame.mail_taken(fields) and ingame.mail_taken(taken)
    assert ingame.mail_identity(fields) == ingame.mail_identity(taken)
    expired = ingame.mail_key_fields(_key(AT, "expired", "Auction expired: X", 0, "", "", ""))
    assert ingame.mail_taken(expired)
    assert ingame.mail_key_fields("Tester-Forever-1") is None


def test_commodity_sale_uses_the_bid_and_second_reads_are_skipped(tmp_path):
    db, conn = _db(tmp_path)
    subject = "Auction successful: Tangy Clam Meat (9)"
    first = _mail(AT, "sold", subject, 637, 9, 630, 9, deposit=38, cut=31)
    again = _mail(AT + 4, "sold", subject, 0, 9, 630, 9, deposit=38, cut=31)
    exp = _mail(AT, "expired", "Auction expired: Tangy Clam Meat", 0, 1)
    exp_again = _mail(AT + 9, "expired", "Auction expired: Tangy Clam Meat", 0, None)
    # the taken read comes first in the file: still recognised
    assert ingame.import_mails(conn, [again, exp_again, first, exp], "eu", AT) == 2
    rows = conn.execute("SELECT outcome, quantity, unit_price, gross, net FROM"
                        " my_auction_results ORDER BY outcome DESC").fetchall()
    assert rows == [("sold", 9, 70, 630, 599), ("expired", 1, None, None, None)]
    assert conn.execute("SELECT COUNT(*) FROM my_mail_skipped").fetchone()[0] == 2
    # imported again: nothing new; the addon is told it may free the skipped reads too
    assert ingame.import_mails(conn, [again, first], "eu", AT) == 0
    note = scanner_note.collect(conn, "eu", now=AT)
    assert again.mail_key in note["mails"]["Jhul"] and first.mail_key in note["mails"]["Jhul"]
    db.close()


def test_identical_sales_are_all_kept(tmp_path):
    db, conn = _db(tmp_path)
    subject = "Auction successful: Red Linen Bag"
    first = [_mail(AT + i, "sold", subject, 319, 1, 323, 323, "Osric") for i in range(3)]
    first = [m.__class__(**{**m.__dict__, "mail_key": m.mail_key + "+" * i})
             for i, m in enumerate(first)]
    assert ingame.import_mails(conn, first, "eu", AT) == 3
    # two of them taken: second reads; a fourth sale already taken when first read: kept
    taken = [_mail(AT + 1 + i, "sold", subject, 0, 1, 323, 323, "Osric") for i in range(3)]
    taken = [m.__class__(**{**m.__dict__, "mail_key": m.mail_key + "+" * i})
             for i, m in enumerate(taken)]
    lone = _mail(AT + 5000, "sold", subject, 0, 1, 323, 323, "Osric")
    assert ingame.import_mails(conn, taken + [lone], "eu", AT) == 1
    db.close()


def test_sale_is_matched_whatever_the_app_guessed_and_later(tmp_path):
    db, conn = _db(tmp_path)
    conn.execute("INSERT INTO addon_scans (scan_id, region, character, house_label,"
                 " api_house_id, started_at, status) VALUES ('s1', 'eu', 'Jhul', 'Horde', ?,"
                 " ?, 'complete')", (HOUSE_ID, AT - 86400))
    conn.commit()
    # the API showed it gone 2 h after the mail, and guessed it expired
    _auction(conn, 900, AT + 2 * 3600, outcome="expired")
    sale = _mail(AT, "sold", "Auction successful: Tangy Clam Meat (9)", 637, 9, 630, 9,
                 cut=31, deposit=38)
    assert ingame.import_mails(conn, [sale], "eu", AT) == 1
    assert conn.execute("SELECT auction_id FROM my_auction_results").fetchone()[0] == 900
    # a sale whose auction the API shows gone only after the import
    other = _mail(AT + 100, "sold", "Auction successful: Tangy Clam Meat (9)", 637, 9, 630, 9,
                  other="B", cut=31, deposit=38)
    assert ingame.import_mails(conn, [other], "eu", AT + 200) == 1
    _auction(conn, 901, AT + 3000)
    assert ingame.match_mails(conn, "eu", AT - 86400) == 1
    assert sorted(a for (a,) in conn.execute("SELECT auction_id FROM my_auction_results")) \
        == [900, 901]
    db.close()


def test_migration_19_repairs_prices_and_second_reads(tmp_path):
    path = tmp_path / "history.db"
    db = HistoryDB(path)
    subject = "Auction successful: Tangy Clam Meat (9)"
    rows = [(_key(AT, "sold", subject, 637, 9, 630, 9), 9, 1, 9, 31, 599),
            (_key(AT + 3, "sold", subject, 0, 9, 630, 9), 9, 1, 9, 31, -38),
            (_key(AT, "expired", "Auction expired: Silk", 0, 1, "", ""), 1, None, None, None,
             None),
            (_key(AT + 8, "expired", "Auction expired: Silk", 0, "", "", ""), None, None, None,
             None, None)]
    db.conn.executemany(
        "INSERT INTO my_auction_results (region, house_id, character, mail_key, received_at,"
        " outcome, item_id, quantity, unit_price, gross, cut, net, imported_at)"
        " VALUES ('eu', ?, 'Jhul', ?, ?, ?, 5504, ?, ?, ?, ?, ?, 1)",
        [(HOUSE_ID, k, int(k.split(":")[0]), k.split(":")[1].split("|")[0], *r)
         for k, *r in rows])
    db.conn.execute("UPDATE meta SET value='18' WHERE key='schema_version'")
    db.conn.commit()
    _auction(db.conn, 77, AT + 1800)
    db.close()
    db = HistoryDB(path)
    assert migrations.version(db.conn) == migrations.latest() >= 19
    got = db.conn.execute("SELECT outcome, quantity, unit_price, gross, net, auction_id"
                          " FROM my_auction_results ORDER BY outcome DESC").fetchall()
    assert got == [("sold", 9, 70, 630, 599, 77), ("expired", 1, None, None, None, None)]
    assert db.conn.execute("SELECT COUNT(*) FROM my_mail_skipped").fetchone()[0] == 2
    db.close()


def test_sale_check_counts_your_posts_expired_too(tmp_path):
    db, conn = _db(tmp_path)
    # a post the API took for a sale, whose mail says it expired (phantom sale)
    conn.execute("INSERT INTO my_posts (region, character, posted_at, item_id, quantity,"
                 " unit_price, duration_h, auction_id, id_match, imported_at) VALUES ('eu', 'Jhul', ?,"
                 " 5504, 9, 70, 8, 500, 'single', 1)", (AT,))
    conn.execute("INSERT INTO my_auction_results (region, house_id, character, mail_key,"
                 " received_at, outcome, item_id, quantity, imported_at) VALUES ('eu', ?,"
                 " 'Jhul', 'k1', ?, 'expired', 5504, 9, 1)", (HOUSE_ID, AT + 8 * 3600))
    conn.commit()
    _auction(conn, 500, AT + 8 * 3600, outcome="sold", signal="relist")
    checks.sale_check(conn, "eu", "pve_horde", [HOUSE_ID], AT + 86400)
    got = {r["part"]: r for r in checks.rows(conn, "eu", "pve_horde", "sale_check")}
    assert got["relist -> expired"]["cases"] == 1
    assert got["total"]["cases"] == 1
    db.close()


def test_skipped_table_lives_in_addon_db():
    assert "my_mail_skipped" in dbfiles.ADDON_TABLES


def _item(conn, item_id, name):
    conn.execute("INSERT INTO items (item_id, name, fetched_at) VALUES (?, ?, 0)", (item_id, name))
    conn.commit()


def test_suffix_item_mailed_without_link_gets_its_item_and_suffix(tmp_path):
    db, conn = _db(tmp_path)
    _item(conn, 9288, "Field Plate Girdle")
    _item(conn, 4589, "Long Elegant Feather")
    sale = _mail(AT, "sold", "Auction successful: Field Plate Girdle of the Gorilla", 13000, 1,
                 13643, 0, itemID=None)
    plain = _mail(AT, "expired", "Auction expired: Long Elegant Feather", 0, 1, itemID=None)
    linked = _mail(AT + 5, "expired", "Auction expired: Field Plate Girdle of the Bear", 0, 1,
                   itemID=9288)
    assert ingame.import_mails(conn, [sale, plain, linked], "eu", AT) == 3
    rows = sorted(conn.execute("SELECT item_name, item_id, suffix FROM my_auction_results"))
    assert rows == [("Field Plate Girdle of the Bear", 9288, "of the Bear"),
                    ("Field Plate Girdle of the Gorilla", 9288, "of the Gorilla"),
                    ("Long Elegant Feather", 4589, "")]
    # an unknown name stays without an item
    assert ingame.mail_item(conn, None, "Nothing of Note") == (None, "")
    # your own post with that full name wins (id and suffix as posted)
    conn.execute("INSERT INTO my_posts (region, character, posted_at, item_id, suffix, name,"
                 " quantity, unit_price, imported_at) VALUES ('eu', 'Jhul', ?, 15210,"
                 " 'of Intellect', 'Raider Shortsword of Intellect', 1, 1999, ?)", (AT, AT))
    assert ingame.mail_item(conn, None, "Raider Shortsword of Intellect") == (15210, "of Intellect")
    db.close()


def test_migration_20_finds_the_item_of_old_suffix_sales(tmp_path):
    db, conn = _db(tmp_path)
    _item(conn, 9288, "Field Plate Girdle")
    sale = _mail(AT, "sold", "Auction successful: Field Plate Girdle of the Gorilla", 13000, 1,
                 13643, 0, itemID=None)
    ingame.import_mails(conn, [sale], "eu", AT)
    conn.execute("UPDATE my_auction_results SET item_id=NULL, suffix=''")
    conn.execute("UPDATE meta SET value='19' WHERE key='schema_version'")
    conn.commit()
    assert migrations.apply(conn) == [20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35]
    assert conn.execute("SELECT item_id, suffix FROM my_auction_results").fetchone() == (
        9288, "of the Gorilla")
    db.close()


def test_migration_22_tells_the_import_of_old_scans(tmp_path):
    """Review P0-14: scans imported before PR 5 were whole or not at all."""
    db, conn = _db(tmp_path)
    conn.executemany("INSERT INTO addon_scans (scan_id, region, started_at, status, rows_stored)"
                     " VALUES (?, 'eu', ?, ?, ?)",
                     [("full", AT, "complete", 7), ("summary", AT + 1, "complete", 0),
                      ("failed", AT + 2, "failed", 0)])
    conn.execute("UPDATE meta SET value='21' WHERE key='schema_version'")
    conn.commit()
    assert migrations.apply(conn) == [22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35]
    rows = conn.execute("SELECT scan_id, import_state, rows_expected, rows_rejected, status"
                        " FROM addon_scans ORDER BY started_at").fetchall()
    assert rows == [("full", "complete", 7, 0, "complete"), ("summary", "summary", None, 0,
                                                             "complete"),
                    ("failed", "summary", None, 0, "failed")]
    db.close()
