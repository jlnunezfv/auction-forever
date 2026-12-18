"""10G.4-B (docs/audit/42): won auction mails kept as purchase evidence
(wonmails.py, migration 31): provenance, no duplicates on repeated import or a
second start, links only when unambiguous, nothing else changed."""

import hashlib
import shutil

from auction_forever import dbfiles, ingame, migrations, scanner_note, synchealth, wonmails
from auction_forever.history import HistoryDB
from auction_forever.scan_reader import _mail_from_table
from test_ingame import LUA, MAILS, SCAN_AT, make_api, make_game

AT = 1_796_600_000
SHA = "a" * 64


def _won(at, qty, bid, item=4306, name="Silk Cloth", who="Jhul", extra_key="", **more):
    key = f"{at}:won|Auction won: {name}|0|{qty}|{bid}||Seller{extra_key}"
    data = {"mailKey": key, "outcome": "won", "receivedAt": at, "region": "eu",
            "realm": "Forever", "character": who, "house": "Horde",
            "subject": f"Auction won: {name}", "itemName": name, "itemID": item,
            "quantity": qty, "money": 0, "bid": bid, "otherPlayer": "Seller"}
    data.update(more)
    return _mail_from_table(data)


def _buy(conn, at, qty, unit, item=4306, who="Jhul", source="buy tab", paper=0):
    conn.execute("INSERT INTO my_buys (region, market, character, bought_at, item_id, suffix,"
                 " quantity, unit_price, source, paper) VALUES ('eu', 'Horde', ?, ?, ?, '', ?,"
                 " ?, ?, ?)", (who, at, item, qty, unit, source, paper))
    conn.commit()
    return conn.execute("SELECT MAX(id) FROM my_buys").fetchone()[0]


def _db(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    return db, db.conn


def _rows(conn):
    return conn.execute("SELECT character, mail_key, link_state, link_reason, buy_id,"
                        " candidates, source_sha256, source_path FROM my_won_mails"
                        " ORDER BY received_at, mail_key").fetchall()


def _digest(conn, skip=("my_won_mails", "my_mail_skipped", "meta")):
    """One hash per table of every table but the ones allowed to change."""
    out = {}
    for (name,) in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' UNION"
            " SELECT name FROM addon.sqlite_master WHERE type='table'"):
        if name in skip or name.startswith("sqlite_"):
            continue
        rows = conn.execute(f"SELECT * FROM {name}").fetchall()
        out[name] = hashlib.sha256(repr(sorted(map(repr, rows))).encode()).hexdigest()
    return out


def test_table_lives_in_addon_db_and_migration_31_is_registered():
    assert "my_won_mails" in dbfiles.ADDON_TABLES
    assert migrations.latest() >= 31 and not migrations.gaps()


def test_upgrade_from_v30_keeps_every_existing_row(tmp_path):
    path = tmp_path / "history.db"
    db = HistoryDB(path)
    conn = db.conn
    buy = _buy(conn, AT, 20, 25)
    conn.execute("INSERT INTO my_auction_results (region, house_id, character, mail_key,"
                 " received_at, outcome, item_id, quantity, imported_at) VALUES"
                 " ('eu', 1, 'Jhul', 'k1', ?, 'sold', 4306, 5, 1)", (AT,))
    conn.execute("DROP TABLE my_won_mails")   # a real version 30 database has none
    conn.execute("UPDATE meta SET value='30' WHERE key='schema_version'")
    conn.commit()
    before = _digest(conn)
    db.close()
    db = HistoryDB(path)                       # first start of the new app
    conn = db.conn
    assert migrations.version(conn) == migrations.latest() == 31
    assert conn.execute("SELECT COUNT(*) FROM my_won_mails").fetchone()[0] == 0
    assert _digest(conn) == before
    assert conn.execute("SELECT id FROM my_buys").fetchall() == [(buy,)]
    db.close()
    db = HistoryDB(path)                       # second start: nothing runs again
    assert migrations.apply(db.conn) == []
    assert _digest(db.conn) == before
    db.close()


def test_exact_match_links_and_changes_no_purchase(tmp_path):
    db, conn = _db(tmp_path)
    buy = _buy(conn, AT - 60, 20, 25)
    before = _digest(conn)
    assert wonmails.import_won(conn, [(_won(AT, 20, 500), SHA, "f.lua")], "eu", AT) == 1
    assert _rows(conn) == [("Jhul", f"{AT}:won|Auction won: Silk Cloth|0|20|500||Seller",
                            "linked", "one_purchase", buy, 1, SHA, "f.lua")]
    assert _digest(conn) == before            # my_buys, budgets, limits, prices: untouched
    db.close()


def test_ambiguous_and_missing_matches_stay_unlinked_with_a_reason(tmp_path):
    db, conn = _db(tmp_path)
    # two identical purchases fit one mail
    _buy(conn, AT - 60, 20, 25)
    _buy(conn, AT - 30, 20, 25)
    # one purchase fits two identical mails (the Scanner adds "+" to the second key)
    lone = _buy(conn, AT + 86400 - 60, 5, 100, item=2589)
    mails = [_won(AT, 20, 500),
             _won(AT + 86400, 5, 500, item=2589, name="Linen Cloth"),
             _won(AT + 86400, 5, 500, item=2589, name="Linen Cloth", extra_key="+"),
             _won(AT + 2 * 86400, 3, 30, item=999, name="Iron Ore"),            # no purchase
             _won(AT + 3 * 86400, 7, 700, item=4306)]                           # none near
    _buy(conn, AT + 3 * 86400 + 100, 6, 100)                                  # differs
    _buy(conn, AT + 2 * 86400, 3, 10, item=999, paper=1)                      # paper: never
    before = _digest(conn)
    assert wonmails.import_won(conn, [(m, SHA, "f.lua") for m in mails], "eu", AT) == 5
    got = [(r[3], r[4], r[5]) for r in _rows(conn)]
    assert got == [("several_purchases", None, 2), ("purchase_shared", None, 1),
                   ("purchase_shared", None, 1), ("no_purchase", None, 0),
                   ("purchase_differs", None, 0)]
    assert all(r[2] == "unlinked" for r in _rows(conn))
    assert _digest(conn) == before
    s = wonmails.summary(conn, "eu")
    assert (s["total"], s["linked"], s["unlinked"]) == (5, 0, 5)
    assert s["by_reason"] == {"several_purchases": 1, "purchase_shared": 2, "no_purchase": 1,
                              "purchase_differs": 1}
    assert lone not in [r[4] for r in _rows(conn)]
    db.close()


def test_a_purchase_imported_later_links_and_a_second_purchase_makes_it_ambiguous(tmp_path):
    db, conn = _db(tmp_path)
    wonmails.import_won(conn, [(_won(AT, 20, 500), SHA, "f.lua")], "eu", AT)
    assert _rows(conn)[0][3] == "no_purchase"
    buy = _buy(conn, AT - 60, 20, 25)
    assert wonmails.relink(conn, "eu", AT + 300) == 1
    assert _rows(conn)[0][2:5] == ("linked", "one_purchase", buy)
    # a second identical purchase: the mail could be either one, so the link is undone
    _buy(conn, AT - 30, 20, 25)
    assert wonmails.relink(conn, "eu", AT + 600) == 0
    assert _rows(conn)[0][2:6] == ("unlinked", "several_purchases", None, 2)
    db.close()


def _outcome(conn):
    return sorted((r[1], r[2], r[3], r[4]) for r in _rows(conn))


def test_two_compatible_mails_end_the_same_whatever_the_import_order(tmp_path):
    # PO 18-12: together in one file, or in successive imports in either order
    a = _won(AT, 20, 500)
    b = _won(AT + 5, 20, 500, extra_key="+")
    results = []
    for n, batches in enumerate(([[a, b]], [[a], [b]], [[b], [a]])):
        db = HistoryDB(tmp_path / f"o{n}" / "history.db")
        conn = db.conn
        _buy(conn, AT - 60, 20, 25)
        for i, batch in enumerate(batches):
            wonmails.import_won(conn, [(m, SHA, f"f{i}.lua") for m in batch], "eu", AT + i)
        results.append(_outcome(conn))
        db.close()
    assert results[0] == results[1] == results[2]
    assert [r[2] for r in results[0]] == ["purchase_shared", "purchase_shared"]
    assert all(r[1] == "unlinked" and r[3] is None for r in results[0])


def test_a_purchase_typed_by_hand_without_character_is_never_attributed(tmp_path):
    db, conn = _db(tmp_path)
    _buy(conn, AT - 60, 20, 25, who="", source="manual")
    wonmails.import_won(conn, [(_won(AT, 20, 500), SHA, "f.lua")], "eu", AT)
    assert _rows(conn)[0][2:6] == ("unlinked", "purchase_without_character", None, 1)
    # one with the character as well: two purchases fit, still not attributed
    _buy(conn, AT - 30, 20, 25)
    wonmails.relink(conn, "eu", AT + 60)
    assert _rows(conn)[0][2:6] == ("unlinked", "several_purchases", None, 2)
    db.close()


def test_removed_purchase(tmp_path):
    db, conn = _db(tmp_path)
    buy = _buy(conn, AT - 60, 20, 25)
    wonmails.import_won(conn, [(_won(AT, 20, 500), SHA, "f.lua")], "eu", AT)
    assert _rows(conn)[0][3] == "one_purchase"
    conn.execute("DELETE FROM my_buys WHERE id=?", (buy,))
    conn.commit()
    wonmails.relink(conn, "eu", AT + 60)
    assert _rows(conn)[0][2:5] == ("unlinked", "purchase_removed", None)
    db.close()


def test_repeated_import_and_provenance_of_the_first_file(tmp_path):
    db, conn = _db(tmp_path)
    m = _won(AT, 20, 500)
    assert wonmails.import_won(conn, [(m, SHA, "first.lua")], "eu", AT) == 1
    assert wonmails.import_won(conn, [(m, SHA, "first.lua")], "eu", AT + 60) == 0
    assert wonmails.import_won(conn, [(m, "b" * 64, "later.lua")], "eu", AT + 120) == 0
    assert _rows(conn)[0][6:] == (SHA, "first.lua")
    # other outcomes and other regions are not won mails
    sold = _mail_from_table({"mailKey": "x", "outcome": "sold", "receivedAt": AT,
                             "character": "Jhul", "region": "eu"})
    us = _won(AT + 9, 1, 5, region="us")
    assert wonmails.import_won(conn, [(sold, SHA, "f"), (us, SHA, "f")], "eu", AT) == 0
    db.close()


def test_scanner_acknowledgement_lists_won_mails(tmp_path):
    db, conn = _db(tmp_path)
    m = _won(AT, 20, 500)
    wonmails.import_won(conn, [(m, SHA, "f.lua")], "eu", AT)
    note = scanner_note.collect(conn, "eu", now=AT)
    assert m.mail_key in note["mails"]["Jhul"]
    db.close()


def _won_lua(key, at, qty=20, bid=500):
    return (f'\t\t{{\n\t\t\t["mailKey"] = "{key}",\n\t\t\t["outcome"] = "won",\n'
            f'\t\t\t["receivedAt"] = {at},\n\t\t\t["region"] = "eu",\n'
            f'\t\t\t["character"] = "Tester",\n\t\t\t["house"] = "Alliance",\n'
            f'\t\t\t["itemName"] = "Silk Cloth",\n\t\t\t["itemID"] = 4306,\n'
            f'\t\t\t["quantity"] = {qty},\n\t\t\t["money"] = 0,\n\t\t\t["bid"] = {bid},\n'
            '\t\t},\n')


def test_check_imports_won_mails_once_across_restarts_and_recovers_copies(tmp_path):
    db_path = make_api(tmp_path)
    addons, source = make_game(tmp_path)
    data_dir = tmp_path / "data"
    # an older kept copy holds a won mail the current file no longer has
    old_mails = MAILS.replace('\t["mailResults"] = {\n',
                              '\t["mailResults"] = {\n' + _won_lua("old-won-1", SCAN_AT - 5000),
                              1)
    (data_dir / "addon-files").mkdir(parents=True)
    copy = data_dir / "addon-files" / "ACC1-AuctionForeverScanner-20260101-000000.lua"
    copy.write_bytes(LUA.replace('\t["scans"] = {', old_mails + '\t["scans"] = {', 1)
                     .encode("utf-8"))
    source.write_bytes(LUA.replace('\t["scans"] = {', MAILS + '\t["scans"] = {', 1)
                       .encode("utf-8"))
    now = SCAN_AT + 600
    first = ingame.check(str(addons), data_dir, db_path, "eu", now=now)
    assert first.new_won_mails == 1                       # Tester-Forever-3 of the file
    assert first.won_recovery["new"] == 1                 # old-won-1 from the kept copy
    assert first.won_recovery["read"] >= 2
    db = HistoryDB(db_path)
    rows = db.conn.execute("SELECT mail_key, source_path, source_sha256 FROM my_won_mails"
                           " ORDER BY mail_key").fetchall()
    assert [r[0] for r in rows] == ["Tester-Forever-3", "old-won-1"]
    assert rows[0][1] == str(source) and rows[1][1] == str(copy)
    assert rows[1][2] == hashlib.sha256(copy.read_bytes()).hexdigest()
    before = _digest(db.conn)
    db.close()
    # second start, same file touched (new mtime, same bytes) and a changed file
    shutil.copy(source, tmp_path / "again.lua")
    source.write_bytes((tmp_path / "again.lua").read_bytes() + b"\n")
    second = ingame.check(str(addons), data_dir, db_path, "eu", now=now + 300)
    assert second.new_won_mails == 0 and second.won_recovery.get("skipped") == "done before"
    db = HistoryDB(db_path)
    assert db.conn.execute("SELECT COUNT(*) FROM my_won_mails").fetchone()[0] == 2
    assert _digest(db.conn, skip=("my_won_mails", "my_mail_skipped", "meta",
                                  "addon_scans", "sync_import_log")) == {
        k: v for k, v in before.items() if k not in ("addon_scans", "sync_import_log")}
    r = synchealth.report(db.conn, now=now + 400, region="eu")
    assert r["won_mails"]["total"] == 2
    assert any(i["id"] == "won_mails_unlinked" for i in r["issues"])
    html = synchealth.render_html(r)
    assert "Won auction mails" in html and "never creates a purchase" in html
    db.close()


def test_a_reused_purchase_id_never_keeps_the_link(tmp_path):
    # review of PR 144, P1-1: my_buys.id is reused after the newest purchase is deleted
    db, conn = _db(tmp_path)
    buy = _buy(conn, AT - 60, 20, 25)
    wonmails.import_won(conn, [(_won(AT, 20, 500), SHA, "f.lua")], "eu", AT)
    assert _rows(conn)[0][2:5] == ("linked", "one_purchase", buy)
    conn.execute("DELETE FROM my_buys WHERE id=?", (buy,))
    conn.commit()
    other = _buy(conn, AT + 5 * 86400, 3, 7, item=2589, who="Gorlan")
    assert other == buy                       # the same id, another purchase
    wonmails.relink(conn, "eu", AT + 5 * 86400)
    assert _rows(conn)[0][2:5] == ("unlinked", "purchase_removed", None)
    # the reason stays while nothing fits; nothing is written when nothing changes
    checked = conn.execute("SELECT checked_at FROM my_won_mails").fetchone()[0]
    wonmails.relink(conn, "eu", AT + 6 * 86400)
    assert conn.execute("SELECT link_reason, checked_at FROM my_won_mails").fetchone() == (
        "purchase_removed", checked)
    db.close()


def test_a_suffix_mismatch_is_reported_as_differs(tmp_path):
    db, conn = _db(tmp_path)
    conn.execute("INSERT INTO my_buys (region, character, bought_at, item_id, suffix, quantity,"
                 " unit_price, source, paper) VALUES ('eu', 'Jhul', ?, 4306, 'of the Bear', 20,"
                 " 25, 'buy tab', 0)", (AT,))
    conn.commit()
    wonmails.import_won(conn, [(_won(AT, 20, 500), SHA, "f.lua")], "eu", AT)
    assert _rows(conn)[0][3] == "purchase_differs"
    db.close()
