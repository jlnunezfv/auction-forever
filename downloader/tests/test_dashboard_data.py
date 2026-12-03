from datetime import timedelta

from auction_forever.dashboard_data import DashboardData, format_money, parse_ids
from auction_forever.history import HistoryDB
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
    db.refresh_latest_totals()  # done by the downloader after every run
    db.close()
    return DashboardData(tmp_path / "history.db")


def test_format_money_and_ids():
    assert format_money(12345678) == "1,234g 56s 78c"
    assert format_money(507) == "5s 07c"
    assert format_money(9) == "9c"
    assert format_money(None) == ""
    assert parse_ids("12, 34 x 56") == [12, 34, 56]


def test_snapshot_stats(tmp_path):
    data = make_db(tmp_path)
    latest, first = data.snapshots()
    assert (first.auctions, first.items, first.new_auctions, first.ended_auctions) == (3, 2, 3, 0)
    assert first.total_value == 500 + 900 + 50 * 20
    assert (latest.auctions, latest.items, latest.new_auctions, latest.ended_auctions) == (2, 2, 1, 2)
    assert latest.house == "Alliance Auction House"


def test_auction_lists_filters_and_sorting(tmp_path):
    data = make_db(tmp_path)
    latest, first = data.snapshots()

    rows, total = data.auctions(first, "listed", sort="unit_price", descending=True)
    assert total == 3 and [r[0] for r in rows] == [2, 1, 4]
    rows, total = data.auctions(latest, "listed")
    assert [r[0] for r in rows] == [4, 5]
    rows, _ = data.auctions(latest, "new")
    assert [r[0] for r in rows] == [5]
    rows, _ = data.auctions(latest, "ended", sort="outcome")
    assert [(r[0], r[9]) for r in rows] == [(2, "expired"), (1, "sold")]

    rows, total = data.auctions(first, "listed", item_ids=[2589])
    assert total == 2
    rows, total = data.auctions(first, "listed", auction_ids=[4])
    assert total == 1 and rows[0][5] == 30 * 20  # total value uses last seen quantity

    # Filter by Result ("listed" = still on the auction house).
    rows, total = data.auctions(latest, "ended", result="sold")
    assert total == 1 and rows[0][0] == 1
    rows, total = data.auctions(first, "listed", result="listed")
    assert [r[0] for r in rows] == [4]
    assert data.auctions(latest, "listed", result="expired") == ([], 0)


def test_book_of_an_item(tmp_path):
    data = make_db(tmp_path)
    latest, first = data.snapshots()
    book = data.book("eu", 110, 2589, first.taken_at)
    assert [(r[0], r[1], r[4]) for r in book] == [(1, "Linen Cloth", 500), (2, "Linen Cloth", 900)]
    assert [r[0] for r in data.book("eu", 110, 2589, latest.taken_at)] == [5]
    assert data.book("eu", 110, 999, latest.taken_at) == []


def test_missing_database(tmp_path):
    assert DashboardData(tmp_path / "nope.db").snapshots() == []


def test_filter_and_sort_by_name(tmp_path):
    data = make_db(tmp_path)
    _, first = data.snapshots()
    rows, total = data.auctions(first, "listed", name="silk")
    assert total == 1 and rows[0][2] == "Silk Cloth"
    rows, total = data.auctions(first, "listed", name="cloth LINEN")
    assert total == 2
    rows, _ = data.auctions(first, "listed", sort="item_name", descending=True)
    assert rows[0][2] == "Silk Cloth"
    assert data.auctions(first, "listed", name="100%")[1] == 0


def test_items_list(tmp_path):
    data = make_db(tmp_path)
    latest, first = data.snapshots()
    rows, total = data.items(first)
    # 2589: 500 + 900 copper, 2 auctions, 2 units; 4306: 50 x 20 copper
    assert total == 2
    assert rows[0][:7] == (2589, "Linen Cloth", 2, 2, 1400, 500, "")
    assert rows[1][:7] == (4306, "Silk Cloth", 1, 50, 1000, 20, "")
    rows, _ = data.items(first, name="silk")
    assert [r[0] for r in rows] == [4306]
    rows, _ = data.items(None, sort="quantity", descending=False)  # latest scan of each house
    assert [(r[0], r[3]) for r in rows] == [(2589, 2), (4306, 30)]
    assert data.previous_scan_time(latest) == first.taken_at
    assert data.previous_scan_time(first) is None


def test_latest_totals(tmp_path):
    data = make_db(tmp_path)
    data_time, auctions, value = data.latest_totals()
    assert (auctions, value) == (2, 30 * 20 + 1200)
    assert data_time == data.snapshots()[0].taken_at


def test_backfill_fills_missing_totals(tmp_path):
    make_db(tmp_path)
    db = HistoryDB(tmp_path / "history.db")
    full = db.conn.execute("SELECT id, items, total_value, new_auctions, ended_auctions"
                           " FROM snapshots ORDER BY id").fetchall()
    items_full = db.conn.execute("SELECT * FROM item_snapshots ORDER BY 1, 2").fetchall()
    # Pretend the scans were stored by an old version without totals.
    db.conn.execute("UPDATE snapshots SET items=NULL, total_value=NULL,"
                    " new_auctions=NULL, ended_auctions=NULL")
    db.conn.execute("UPDATE item_snapshots SET total_value=NULL")
    db.conn.execute("DELETE FROM latest_totals")
    db.conn.commit()
    assert db.backfill_totals() == 2
    assert db.backfill_totals() == 0  # nothing left to do
    after = db.conn.execute("SELECT id, items, total_value, new_auctions, ended_auctions"
                            " FROM snapshots ORDER BY id").fetchall()
    assert after[1] == full[1]
    # The first scan's item 4306 was later partly bought, so its value is
    # rebuilt from the last seen quantity (approximate for old scans).
    assert after[0][:2] == full[0][:2] and after[0][3:] == full[0][3:]
    assert db.conn.execute("SELECT COUNT(*) FROM latest_totals").fetchone()[0] == 1
    assert len(items_full) == db.conn.execute("SELECT COUNT(*) FROM item_snapshots").fetchone()[0]


def test_suffixes_are_stored_and_split(tmp_path):
    from auction_forever.history import HistoryDB
    from auction_forever.suffixes import full_name
    from test_history import HOUSE, T0, a

    def cloak(auction_id, bonus, buyout):
        x = a(auction_id, 15000, 1, "LONG", buyout=buyout)
        if bonus:
            x["item"]["bonus_lists"] = [1485, bonus]
            x["item"]["modifiers"] = [{"type": 28, "value": 5239}]
        return x

    db = HistoryDB(tmp_path / "history.db")
    db.record("eu", HOUSE, [cloak(1, 12722, 900), cloak(2, 12722, 700),  # of the Bear
                            cloak(3, 12721, 5000),                       # of the Monkey
                            cloak(4, None, 300),                         # plain
                            a(5, 2589, 4, "LONG", buyout=40)], T0)
    db.save_items([(15000, "Bandit Cloak", "UNCOMMON"), (2589, "Linen Cloth", "COMMON")], T0)
    db.refresh_latest_totals()
    stored = dict(db.conn.execute("SELECT auction_id, suffix FROM auctions"))
    assert stored == {1: "of the Bear", 2: "of the Bear", 3: "of the Monkey", 4: "", 5: ""}
    row = db.conn.execute("SELECT v.bonus_lists, v.modifiers FROM auctions a JOIN item_variants v"
                          " ON v.variant_id = a.variant_id WHERE a.auction_id=1").fetchone()
    assert row == ("1485,12722", '{"modifiers":[{"type":28,"value":5239}]}')
    db.close()

    data = DashboardData(tmp_path / "history.db")
    snap = data.snapshots()[0]
    for scope in (snap, None):
        rows, _ = data.items(scope, by_suffix=True, sort="item_id", descending=False)
        got = {(r[0], r[6]): (r[2], r[5]) for r in rows}
        assert got == {(2589, ""): (1, 10), (15000, ""): (1, 300),
                       (15000, "of the Bear"): (2, 700), (15000, "of the Monkey"): (1, 5000)}
        rows, _ = data.items(scope)
        assert {r[0]: r[2] for r in rows} == {2589: 1, 15000: 4}
    rows, _ = data.items(snap, by_suffix=True, name="bear")
    assert [(r[0], r[6]) for r in rows] == [(15000, "of the Bear")]
    rows, total = data.auctions(snap, name="cloak monkey")
    assert total == 1 and rows[0][0] == 3 and rows[0][10] == "of the Monkey"
    # The modifier column sorts on its own.
    rows, _ = data.items(snap, by_suffix=True, sort="suffix", descending=True)
    assert [r[6] for r in rows][:2] == ["of the Monkey", "of the Bear"]
    rows, _ = data.auctions(snap, sort="base_name")
    assert len(rows) == 5
    assert full_name("Bandit Cloak", "of the Monkey") == "Bandit Cloak of the Monkey"


def test_houses_combined_by_faction(tmp_path):
    from auction_forever.downloader import House
    from auction_forever.history import HistoryDB
    from auction_forever.storage import combine_factions
    from test_history import T0, a

    db = HistoryDB(tmp_path / "history.db")
    a1 = House(110, "Alliance Auction House", "alliance", 2)
    a2 = House(120, "Alliance Auction House", "alliance", 1)
    h1 = House(111, "Horde Auction House", "horde", 2)
    db.record("eu", a1, [a(1, 2589, 2, buyout=200), a(2, 4306, 1, buyout=50)], T0)
    db.record("eu", a2, [a(3, 2589, 5, buyout=250)], T0)
    db.record("eu", h1, [a(4, 2589, 1, buyout=70)], T0)
    # A second scan of house 110 in the same hour: only the latest counts.
    db.record("eu", a1, [a(1, 2589, 2, buyout=200), a(2, 4306, 1, buyout=50),
                         a(9, 4306, 3, buyout=90)], T0 + timedelta(minutes=20))
    db.record("eu", a1, [a(1, 2589, 2, buyout=200)], T0 - timedelta(hours=1))  # older: ignored
    assert db.unify_factions() == 2  # alliance and horde, one hour
    db.record("eu", a1, [a(1, 2589, 2, buyout=200), a(2, 4306, 1, buyout=50)],
              T0 + timedelta(minutes=40))
    hour = int(T0.timestamp()) - int(T0.timestamp()) % 3600
    assert db.unify_factions("eu", [hour]) == 2  # same as rebuilding everything
    db.refresh_latest_totals()
    db.close()

    data = DashboardData(tmp_path / "history.db")
    totals = {r[0]: r[2:] for r in data.faction_totals()}
    assert totals == {"pve_alliance": (2, 3, 2, 2 * 100 + 50 + 5 * 50),
                      "pve_horde": (1, 1, 1, 70)}
    rows, _ = data.items(None, faction="pve_alliance", sort="item_id", descending=False)
    assert [(r[0], r[2], r[3], r[5]) for r in rows] == [(2589, 2, 7, 50), (4306, 1, 1, 50)]
    rows, _ = data.items(None, faction="pve_horde")
    assert [(r[0], r[3]) for r in rows] == [(2589, 1)]
    rows, _ = data.items(None, sort="item_id", descending=False)  # all factions
    assert [(r[0], r[3]) for r in rows] == [(2589, 8), (4306, 1)]
    assert data.latest_totals()[1] == 4

    conn = __import__("sqlite3").connect(tmp_path / "history.db")
    daily = conn.execute("SELECT faction, item_id, avg_quantity_listed FROM"
                         " v_faction_item_prices_daily ORDER BY faction, item_id").fetchall()
    assert daily == [("pve_alliance", 2589, 7), ("pve_alliance", 4306, 1),
                     ("pve_horde", 2589, 1)]
    hourly = conn.execute("SELECT faction, houses, auctions, items FROM v_faction_hourly"
                          " ORDER BY faction").fetchall()
    assert hourly == [("pve_alliance", 2, 3, 2), ("pve_horde", 1, 1, 1)]

    combined = combine_factions({
        110: {"faction": "alliance", "items": {2589: {"min_price": 100, "quantity": 2,
                                                      "auctions": 1}}},
        120: {"faction": "alliance", "items": {2589: {"min_price": 50, "quantity": 5,
                                                      "auctions": 1}}}})
    assert combined == {"alliance": {2589: {"min_price": 50, "quantity": 7, "auctions": 2}}}


def test_faction_scans_merge_houses(tmp_path):
    from auction_forever.downloader import House
    from auction_forever.history import HistoryDB
    from test_history import T0, a

    db = HistoryDB(tmp_path / "history.db")
    a1 = House(110, "Alliance Auction House", "alliance", 2)
    a2 = House(111, "Alliance Auction House", "alliance", 1)
    h1 = House(113, "Horde Auction House", "horde", 2)
    t1 = T0 + timedelta(hours=1)
    db.record("eu", a1, [a(1, 2589, 2, buyout=200), a(2, 4306, 1, buyout=50)], T0)
    db.record("eu", a2, [a(10, 2589, 5, buyout=250)], T0)
    db.record("eu", h1, [a(20, 2589, 1, buyout=70)], T0)
    db.record("eu", a1, [a(2, 4306, 1, buyout=50), a(3, 2589, 1, buyout=90)], t1)
    db.record("eu", a2, [a(10, 2589, 5, buyout=250), a(11, 765, 1, buyout=10),
                         a(12, 765, 1, buyout=10)], t1)
    db.unify_factions()
    db.save_items([(2589, "Linen Cloth", "COMMON")], T0)
    db.close()

    data = DashboardData(tmp_path / "history.db")
    scans = data.faction_scans()
    assert [(s.faction, s.houses, s.auctions) for s in scans] == [
        ("pve_alliance", 2, 5), ("pve_alliance", 2, 3), ("pve_horde", 1, 1)]
    # Only the downloads asked for are read from the database.
    assert [(s.faction, s.auctions) for s in data.faction_scans(hours=1)] == [
        ("pve_alliance", 5)]
    assert len(data.faction_scans(hours=2)) == len(data.faction_scans(hours=50)) == 3
    assert {s.house_id for s in data.snapshots(hours=1)} == {110, 111}
    assert len(data.snapshots(hours=2)) == len(data.snapshots()) == 5
    latest = scans[0]
    assert (latest.new_auctions, latest.ended_auctions) == (3, 1)
    rows, total = data.auctions(latest, "listed")
    assert total == 5 and sorted(r[11] for r in rows) == [110, 110, 111, 111, 111]
    rows, _ = data.auctions(latest, "new")
    assert sorted(r[0] for r in rows) == [3, 11, 12]
    rows, _ = data.auctions(latest, "ended")
    assert [r[0] for r in rows] == [1]
    rows, _ = data.auctions(latest, "listed", name="linen")
    assert sorted(r[0] for r in rows) == [3, 10]
    items, _ = data.items(latest, sort="item_id", descending=False)
    assert [(r[0], r[2], r[3]) for r in items] == [(765, 2, 2), (2589, 2, 6), (4306, 1, 1)]
    assert data.previous_scan_time(latest) == int(T0.timestamp())
    snap = data.house_snapshot(latest, 111)
    assert snap.house_id == 111 and snap.taken_at == int(t1.timestamp())


def test_items_with_selling_statistics_and_result_reasoning(tmp_path):
    from auction_forever.dashboard_data import ITEM_KPI_COLUMNS
    db = HistoryDB(tmp_path / "history.db")
    db.record("eu", HOUSE, [a(1, 2589, 1, "LONG", buyout=500),
                            a(2, 2589, 1, "SHORT", buyout=900)], T0)
    db.record("eu", HOUSE, [a(3, 2589, 2, "LONG", buyout=600)], T0 + timedelta(hours=1))
    db.refresh_latest_totals()
    db.compute_kpis("eu")
    db.close()
    data = DashboardData(tmp_path / "history.db")
    latest, _ = data.snapshots()
    rows, _ = data.items(latest)
    k = dict(zip(ITEM_KPI_COLUMNS, rows[0][7:]))
    assert k["p50"] == 500 and k["grade"] == "C" and k["ended_auctions"] == 2
    rows, _ = data.items(None, faction="pve_alliance", sort="max_price")
    assert dict(zip(ITEM_KPI_COLUMNS, rows[0][7:]))["p50"] == 500

    sold = data.auction_detail("eu", HOUSE.id, 1)
    text = "\n".join(sold["reasoning"])
    assert "time left LONG" in text and "cannot have run out: it was bought" in text
    assert "count it as a genuine sale" in text
    assert sold["auction"]["outcome_reason"].startswith("The last scan")
    assert sold["stats"]["p50"] == 500
    expired = data.auction_detail("eu", HOUSE.id, 2)
    assert any("ran out without being bought" in line for line in expired["reasoning"])
    assert data.auction_detail("eu", HOUSE.id, 3)["reasoning"] == ["Still listed: no result yet."]
