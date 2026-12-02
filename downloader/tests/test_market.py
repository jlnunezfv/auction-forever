from datetime import timedelta

from auction_forever import fmt
from auction_forever.history import HistoryDB
from auction_forever.market import Context, MarketData, WatchlistStore
from auction_forever.prefs import Prefs
from auction_forever.pricing import suggest_price, units_below
from test_history import HOUSE, T0, a


def make_db(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    db.record("eu", HOUSE, [a(1, 2589, 1, "LONG", buyout=500),
                            a(2, 2589, 1, "SHORT", buyout=900),
                            a(4, 4306, 50, "VERY_LONG", unit_price=20)], T0, "lm1")
    db.record("eu", HOUSE, [a(4, 4306, 30, "VERY_LONG", unit_price=20),
                            a(5, 2589, 2, "VERY_LONG", buyout=1200)],
              T0 + timedelta(hours=1), "lm2")
    db.save_items([(2589, "Linen Cloth", "COMMON"), (4306, "Silk Cloth", "COMMON")], T0)
    db.refresh_latest_totals()
    db.unify_factions()
    db.compute_kpis()
    db.close()
    return MarketData(tmp_path / "history.db", "eu")


def test_suggest_price():
    book = [(100, 10), (105, 5), (110, 20), (150, 50)]
    assert units_below(book, 106) == 15
    one = suggest_price(book, 5, 10, 1, max_price=140, floor_price=104)
    assert one.price == 99 and any("below the usual minimum" in n for n in one.notes)
    assert suggest_price(book, 5, 10, 2, max_price=140).price == 109
    eight = suggest_price(book, 5, 10, 8, max_price=140)
    assert eight.price == 140 and eight.ahead == 35 and eight.hours == 4.0
    slow = suggest_price(book, 5, None, 8)
    assert slow.price == 99 and slow.hours is None
    assert suggest_price([], 1, None, 8).price is None


def test_prefs_round_trip(tmp_path):
    prefs = Prefs(tmp_path / "prefs.json")
    assert prefs["theme"] == "system"
    prefs["theme"] = "dark"
    prefs.set_hidden("auctions", {"house_id"})
    again = Prefs(tmp_path / "prefs.json")
    assert again["theme"] == "dark" and again.hidden("auctions") == {"house_id"}
    (tmp_path / "bad.json").write_text("{nope")
    assert Prefs(tmp_path / "bad.json")["names"] == "blizzard"


def test_fmt():
    assert fmt.kpi_text("money", 12345) == "1g 23s 45c"
    assert fmt.kpi_text("pct", 0.5) == "50%"
    assert fmt.kpi_text("signed", -0.25) == "-25%"
    assert fmt.kpi_text("days", None, 0) == "no sales"
    assert fmt.duration(83) == "1m 23s"


def test_search_and_item_sheet(tmp_path):
    data = make_db(tmp_path)
    assert [r["item_id"] for r in data.search_items("linen")] == [2589]
    assert [r["item_id"] for r in data.search_items("4306")] == [4306]
    assert data.search_items("  ") == []
    info = data.item_info(2589)
    assert data.display_name(info) == "Linen Cloth" and info["suffixes"] == []
    assert data.display_name(data.item_info(1)) == "Item 1"
    assert [h["house_id"] for h in data.houses()] == [HOUSE.id]

    ctx = Context("pve_alliance")
    book = data.book_now(2589, ctx)
    assert [(r["auction_id"], r["unit_price"]) for r in book] == [(5, 600)]
    house_ctx = ctx
    assert data.house_ids(ctx) == [HOUSE.id]
    assert [m["market"] for m in data.markets()] == ["pve_alliance"]
    assert data.home_market() == "pve_alliance"
    assert [r["min_price"] for r in data.price_history(4306, ctx, 0)] == [20, 20]
    assert data.price_history(4306, ctx, 0, daily=True)
    assert data.sales_history(2589, house_ctx, 0) is not None
    assert "pve_alliance" in data.kpis_by_market(2589)


def test_watchlist_and_alerts(tmp_path):
    data = make_db(tmp_path)
    store = WatchlistStore(data.db_path)
    store.add(2589)
    rows = data.watchlist(Context("pve_alliance"))
    assert [(r["item_id"], r["name"]) for r in rows] == [(2589, "Linen Cloth")]
    assert data.check_alerts(Context("pve_alliance")) == []
    store.set_alert(2589, "", 700, None)
    alerts = data.check_alerts(Context("pve_alliance"))
    assert [(x.item_id, x.price) for x in alerts] == [(2589, 600)]
    store.alerted(alerts)
    assert data.check_alerts(Context("pve_alliance")) == []  # once per download
    store.remove(2589)
    assert data.watchlist(Context("pve_alliance")) == []


def test_export_files(tmp_path):
    import csv
    import zipfile

    from auction_forever.export import save_table, table_rows

    head, body = table_rows([("name", "Item", "text"), ("price", "Price", "money")],
                            [{"name": "Silk & Cloth", "price": 12345}, {"name": "X"}])
    assert head == ["Item", "Price (gold)"] and body == [["Silk & Cloth", 1.2345], ["X", ""]]
    save_table(tmp_path / "t.csv", head, body)
    with open(tmp_path / "t.csv", encoding="utf-8-sig") as fh:
        assert list(csv.reader(fh))[1] == ["Silk & Cloth", "1.2345"]
    save_table(tmp_path / "t.xlsx", head, body)
    with zipfile.ZipFile(tmp_path / "t.xlsx") as zf:
        sheet = zf.read("xl/worksheets/sheet1.xml").decode()
    assert "Silk &amp; Cloth" in sheet and "<v>1.2345</v>" in sheet
