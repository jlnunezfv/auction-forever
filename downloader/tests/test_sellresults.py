"""Selling results (sellresults.py): posts of Price Broker Forever paired with
their mailbox results, deposits, the auction house cut and the extra margin
over the cheapest other auction."""

from auction_forever import dbfiles, migrations, ownresults, sellresults
from auction_forever.history import HistoryDB

T0 = 1767225600
H = 3600

SAVED = f'''
PriceBrokerForeverDB = {{
  ["postLog"] = {{
    {{ ["at"] = {T0}, ["itemID"] = 2589, ["quantity"] = 20, ["unitPrice"] = 1100,
      ["duration"] = 2, ["deposit"] = 600, ["market"] = "pve_horde", ["character"] = "Tester",
      ["status"] = "posted", ["suggested"] = 1100, ["lowest"] = 1000, ["others"] = 45,
      ["ahState"] = "done", ["appPrice"] = 1100, ["sellWithin"] = 8, ["priceMode"] = "smart",
      ["commodity"] = true }},
    {{ ["at"] = {T0 + 60}, ["itemID"] = 4306, ["quantity"] = 10, ["unitPrice"] = 5000,
      ["duration"] = 1, ["deposit"] = 200, ["market"] = "pve_horde", ["character"] = "Tester",
      ["status"] = "posted", ["suggested"] = 4500, ["lowest"] = 4000, ["ahState"] = "done" }},
    {{ ["at"] = {T0 + 120}, ["itemID"] = 2592, ["quantity"] = 1, ["unitPrice"] = 900,
      ["duration"] = 3, ["deposit"] = 50, ["market"] = "pve_horde", ["character"] = "Tester",
      ["status"] = "posted", ["ahState"] = "searching" }},
    {{ ["at"] = {T0 + 180}, ["itemID"] = 14047, ["quantity"] = 4, ["unitPrice"] = 300,
      ["duration"] = 3, ["deposit"] = 40, ["market"] = "pve_horde", ["character"] = "Tester",
      ["status"] = "posted", ["lowest"] = 310, ["ahState"] = "done" }},
  }},
}}
'''.encode()


def _mail(db, key, at, outcome, item, qty, unit=None, cut=None):
    gross = unit * qty if unit else None
    db.conn.execute(
        "INSERT INTO my_auction_results (region, character, mail_key, received_at, outcome,"
        " item_id, quantity, unit_price, gross, cut, imported_at) VALUES"
        " ('eu', 'Tester', ?, ?, ?, ?, ?, ?, ?, ?, 0)",
        (key, at, outcome, item, qty, unit, gross, cut))


def _db(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    ownresults.import_broker(db.conn, ownresults.read_broker(SAVED), "eu", now=T0)
    return db


def test_import_keeps_what_the_auction_house_showed(tmp_path):
    db = _db(tmp_path)
    row = db.conn.execute("SELECT lowest, others, ah_state, app_price, sell_within, price_mode,"
                          " commodity FROM my_posts WHERE item_id = 2589").fetchone()
    assert row == (1000, 45, "done", 1100, 8, "smart", 1)
    db.close()


def test_sales_deposits_cut_and_extra_margin(tmp_path):
    db = _db(tmp_path)
    # Linen Cloth: 20 units sell in two parts, at the posted price
    _mail(db, "a", T0 + 1 * H, "sold", 2589, 15, 1100, 825)
    _mail(db, "b", T0 + 3 * H, "sold", 2589, 5, 1100, None)       # cut unknown: 5 %
    # a sale at another price is not this post's
    _mail(db, "c", T0 + 2 * H, "sold", 2589, 3, 700, 105)
    # Ore: came back expired
    _mail(db, "d", T0 + 2 * H + 60, "expired", 4306, 10)
    # 14047: sold under the cheapest (undercut)
    _mail(db, "e", T0 + 5 * H, "sold", 14047, 4, 300, 60)
    db.conn.commit()
    res = sellresults.load(db.conn, "eu", now=T0 + 20 * H, days=0)
    by = {p["item_id"]: p for p in res.posts}

    linen = by[2589]
    assert (linen["status"], linen["sold"], linen["gross"]) == ("sold", 20, 22000)
    assert linen["cut"] == 825 + 275
    assert (linen["deposit_recovered"], linen["deposit_lost"]) == (600, 0)
    assert linen["followed"] and linen["comparable"]
    assert linen["extra"] == round(100 * 20 * 0.95)
    assert abs(linen["vs_lowest"] - 0.10) < 1e-9

    ore = by[4306]
    assert (ore["status"], ore["back"], ore["deposit_lost"], ore["net"]) == \
        ("expired", 10, 200, -200)
    assert ore["extra"] == 0  # nothing sold: no extra margin

    assert by[2592]["status"] == "listed" and not by[2592]["comparable"]
    assert by[14047]["extra"] == round(-10 * 4 * 0.95)

    s = res.summary
    assert (s["posts"], s["units"], s["units_sold"], s["units_back"]) == (4, 35, 24, 10)
    assert s["deposits"] == 890 and s["deposit_lost"] == 200
    assert s["deposit_pending"] == 50
    assert s["gross"] == 22000 + 1200
    assert s["cut"] == 1100 + 60
    assert s["ah_kept"] == 1160 + 200
    assert s["net"] == 23200 - 1160 - 200
    assert s["extra"] == 1900 - 38
    assert (s["compared"], s["followed"], s["above"]) == (2, 1, 1)
    db.close()


def test_baseline_undercut_and_waiting_for_mail(tmp_path, monkeypatch):
    db = _db(tmp_path)
    _mail(db, "a", T0 + 1 * H, "sold", 2589, 20, 1100, 1100)
    db.conn.commit()
    monkeypatch.setattr(sellresults, "BASELINE_UNDERCUT", 0.05)
    res = sellresults.load(db.conn, "eu", now=T0 + 80 * H, days=0)
    by = {p["item_id"]: p for p in res.posts}
    assert by[2589]["baseline"] == 950
    assert by[2589]["extra"] == round(150 * 20 * 0.95)
    assert by[4306]["status"] == "waiting"   # listing time over, no mail read yet
    assert sellresults.load(db.conn, "eu", now=T0 + 40 * 86400, days=30).summary["posts"] == 0
    db.close()


def test_migration_adds_the_columns_to_old_posts(tmp_path):
    path = tmp_path / "history.db"
    HistoryDB(path).close()
    conn = dbfiles.connect(path)
    for name, _ in migrations.POST_MARKET_COLUMNS:
        conn.execute(f"ALTER TABLE my_posts DROP COLUMN {name}")
    conn.execute("UPDATE meta SET value='14' WHERE key='schema_version'")
    conn.commit()
    conn.close()
    db = HistoryDB(path)
    cols = {r[1] for r in db.conn.execute("PRAGMA table_info(my_posts)")}
    assert {n for n, _ in migrations.POST_MARKET_COLUMNS} <= cols
    assert migrations.version(db.conn) == migrations.latest()
    db.close()
