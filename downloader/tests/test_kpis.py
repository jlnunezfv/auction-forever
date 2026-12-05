import json
import sqlite3
from datetime import datetime, timedelta, timezone

from auction_forever import dbfiles, kpis, storage
from auction_forever.downloader import House
from auction_forever.history import HistoryDB

T0 = datetime(2026, 11, 1, 10, 5, tzinfo=timezone.utc)
ALLIANCE = House(110, "Alliance Auction House", "alliance", 2)
HORDE = House(113, "Horde Auction House", "horde", 2)
ORE = 3858
CLOAK = 15000


def com(auction_id, qty, price, time_left="VERY_LONG", item=ORE, bonus=None):
    d = {"id": auction_id, "item": {"id": item}, "quantity": qty, "unit_price": price,
         "time_left": time_left}
    if bonus:
        d["item"]["bonus_lists"] = [bonus]
    return d


def kpi(conn, scope, item=ORE, suffix=""):
    conn.row_factory = sqlite3.Row
    return conn.execute("SELECT * FROM item_kpis WHERE scope=? AND item_id=? AND suffix=?",
                        (scope, item, suffix)).fetchone()


def results(path):
    """auction id -> (outcome, cancel_signal, explanation shown in the detail window)."""
    conn = dbfiles.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        return {r["auction_id"]: (r["outcome"], r["cancel_signal"],
                                  "\n".join(kpis.explain_auction(dict(r))))
                for r in conn.execute("SELECT * FROM auctions")}
    finally:
        conn.close()


def test_helpers():
    assert kpis.weighted_percentiles({10: 1, 20: 1, 30: 1, 40: 1}, [.25, .5, .75, .9]) == \
        [10, 20, 30, 40]
    assert kpis.weighted_percentiles({}, [.5]) == [None]
    assert kpis.isotonic_non_increasing([0.9, 0.5, 0.7, 0.2], [1, 1, 1, 1]) == \
        [0.9, 0.6, 0.6, 0.2]
    assert kpis.wilson_width(50, 100) < 0.2


def _market(db, house, hours=40):
    """Every hour: a stack of 10 or 11 at 100c is bought (different sizes, so
    it does not look like a re-post), a stack at 150c never sells, and a
    stack of 3 at 500c is cancelled and posted again at the same price."""
    for h in range(hours):
        listed = [com(10_000 + h, 10 + h % 2, 100),
                  com(1, 5, 150),
                  com(900_000 + h, 3, 500)]
        db.record("eu", house, listed, T0 + timedelta(hours=h))


def test_kpis_from_a_simple_market(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    _market(db, ALLIANCE)
    _market(db, HORDE)
    db.unify_factions()
    assert db.needs_kpis()
    steps = []
    assert db.compute_kpis("eu", progress=lambda done, total, text: steps.append(
        (done, total, text))) > 0
    assert not db.needs_kpis()
    texts = [t for _d, _n, t in steps if t]
    # Fine-grained progress: each realm house read, each stage of each
    # auction house, and the overall step count only ever goes up.
    assert "PvE Alliance auction house: reading realm house 1 of 1" in texts
    assert any(t.startswith("PvE Horde auction house: sell-time model") for t in texts)
    assert texts[-1] == "saving the statistics"
    counted = [d for d, n, _t in steps if n]
    assert counted == sorted(counted) and counted[-1] == steps[-1][1]
    conn = dbfiles.connect(tmp_path / "history.db")
    k = kpi(conn, "pve_alliance")
    # Genuine sales were all at 100c; the 500c "sales" were re-posts.
    assert (k["p25"], k["p50"], k["p90"]) == (100, 100, 100)
    assert k["cancel_share"] > 0.2 and k["cancelled_units"] == 3 * 39
    assert k["floor_price"] == 100
    assert k["max_price"] == 100   # capped by P90
    assert k["min_price_now"] == 100
    assert 9 < k["velocity_per_hour"] < 12   # about 10.5 units per hour
    assert k["units_below_max"] == 0
    assert 0 < k["sell_prob_8h"] < k["sell_prob_24h"] <= 1
    # 39 hours, 78 ended auctions: grade B by the sales, but the sell-time
    # model has too few past windows for its prices, so C (2026-12 review D3)
    assert k["grade"] == "C"
    assert k["best_hours_utc"] is None  # needs 7 days
    assert k["median_hours_to_sell"] == 1
    assert k["days_of_supply"] is not None and k["days_of_supply"] < 1
    assert k["trend_3d_vs_14d"] == 0
    # Markets (server type + faction) pool their houses; "all" is the region;
    # usual lowest price comes from the market history.
    f = kpi(conn, "pve_alliance")
    assert f["p50"] == 100 and f["normal_min_price"] == 100
    # "now vs usual" uses the average price of the cheapest units up to 10 %
    # of a day of sales (no single bait unit): here they reach the 500c listings.
    assert f["buy_units"] >= 1 and f["buy_vwap"] >= 100
    assert abs(f["price_vs_normal"] - (f["buy_vwap"] / 100 - 1)) < 0.01
    assert kpi(conn, "pve_horde")["ended_auctions"] == k["ended_auctions"]
    assert kpi(conn, "all")["ended_auctions"] == 2 * k["ended_auctions"]
    conn.close()
    stats = kpis.load_core(db.conn, "eu")
    assert set(stats) == {"pve_alliance", "pve_horde", "all"}  # houses are not exported
    assert stats["pve_alliance"][(ORE, "")]["max"] == 100
    assert stats["pve_alliance"][(ORE, "")]["grade"] == "C"
    db.close()
    # The re-posts show as such, with the reasoning.
    r = results(tmp_path / "history.db")
    assert r[900_000][:2] == ("sold", "relist")
    assert "Re-posted" in r[900_000][2]
    assert r[10_000][:2] == ("sold", "")
    assert "genuine sale" in r[10_000][2]


def test_undercut_listing_marks_cancellation(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    # A cheap stack stays listed the whole time; an expensive one vanishes.
    db.record("eu", ALLIANCE, [com(1, 5, 100), com(2, 5, 300)], T0)
    db.record("eu", ALLIANCE, [com(1, 5, 100)], T0 + timedelta(hours=1))
    db.compute_kpis("eu")
    conn = dbfiles.connect(tmp_path / "history.db")
    k = kpi(conn, "pve_alliance")
    assert k["cancel_share"] == 1.0
    assert k["p50"] is None and k["max_price"] is None
    assert k["grade"] == "C"
    conn.close()
    db.close()
    assert results(tmp_path / "history.db")[2][:2] == ("sold", "undercut")


def test_suffix_is_part_of_the_market(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    db.record("eu", ALLIANCE, [com(1, 1, 5000, item=CLOAK, bonus=12722),
                               com(2, 1, 900, item=CLOAK)], T0)
    db.record("eu", ALLIANCE, [], T0 + timedelta(hours=1))
    db.compute_kpis("eu")
    conn = dbfiles.connect(tmp_path / "history.db")
    suffixed = conn.execute("SELECT suffix, p50 FROM item_kpis WHERE scope='pve_alliance'"
                            " AND item_id=? ORDER BY suffix", (CLOAK,)).fetchall()
    assert suffixed[0] == ("", 900)
    assert suffixed[1][0] != "" and suffixed[1][1] == 5000
    conn.close()
    db.close()
    # The cheaper plain cloak does not make the suffixed one a cancellation.
    assert results(tmp_path / "history.db")[1][:2] == ("sold", "")


def test_long_gap_is_left_out(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    db.record("eu", ALLIANCE, [com(1, 5, 100), com(2, 5, 100)], T0)
    db.record("eu", ALLIANCE, [com(2, 5, 100)], T0 + timedelta(hours=5))  # PC was off
    db.compute_kpis("eu")
    conn = dbfiles.connect(tmp_path / "history.db")
    k = kpi(conn, "pve_alliance")
    assert k["ended_auctions"] == 0 and k["sold_units"] == 0
    conn.close()
    db.close()
    assert "longer than 2 hours" in results(tmp_path / "history.db")[1][2]


def test_queue_limits_max_price(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    # Sales spread between 100 and 200c, then a deep book at 110c.
    for h in range(30):
        price = 100 + (h % 11) * 10
        listed = [com(10_000 + h, 2 + h % 2, price)]
        if h == 29:
            listed += [com(5, 1000, 110), com(6, 10, 130)]
        db.record("eu", ALLIANCE, listed, T0 + timedelta(hours=h))
    db.compute_kpis("eu")
    conn = dbfiles.connect(tmp_path / "history.db")
    k = kpi(conn, "pve_alliance")
    assert k["p90"] >= 180
    assert k["queue_max"] == 109   # demand (~12 units in 8 h) cannot clear 1000 units
    assert k["max_price"] == 109
    assert k["units_below_max"] == 0
    conn.close()
    db.close()


def test_old_auctions_are_checked_later(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    db.record("eu", ALLIANCE, [com(1, 3, 500), com(2, 5, 100)], T0)
    db.record("eu", ALLIANCE, [com(3, 3, 450), com(2, 5, 100)], T0 + timedelta(hours=1))
    # As saved by the previous version: no check.
    db.conn.execute("UPDATE auctions SET cancel_signal=NULL, cancel_ref=NULL")
    db.conn.commit()
    assert kpis.reclassify_auctions(db.conn) == 1
    r = results(tmp_path / "history.db")
    assert r[1][:2] == ("sold", "relist") and "Re-posted" in r[1][2]
    # The Unify by faction button checks everything again (nothing changes here).
    assert kpis.reclassify_auctions(db.conn, everything=True) == 0
    db.close()


def test_old_auctions_check_runs_once(tmp_path):
    """After one complete pass the check no longer reads the auctions table
    (downloads check each auction when it ends); the full re-check still runs."""
    db = HistoryDB(tmp_path / "history.db")
    db.record("eu", ALLIANCE, [com(1, 3, 500), com(2, 5, 100)], T0)
    db.record("eu", ALLIANCE, [com(3, 3, 450), com(2, 5, 100)], T0 + timedelta(hours=1))
    assert kpis.reclassify_auctions(db.conn) == 0  # checked at download time
    db.conn.execute("UPDATE auctions SET cancel_signal=NULL, cancel_ref=NULL")
    db.conn.commit()
    assert kpis.reclassify_auctions(db.conn) == 0  # skipped: the pass was done
    assert kpis.reclassify_auctions(db.conn, everything=True) == 1
    db.close()


def test_stats_in_exports(tmp_path):
    entry = {"max": 100, "floor": 90, "p8": 0.8312, "p24": 0.99, "grade": "B", "vel": 10.456,
             "dos": 0.1234, "below": 0, "min": 95, "vsn": -0.05}
    stats = {"alliance": {(ORE, ""): entry, (CLOAK, "of the Bear"): dict(entry, max=5000)},
             "all": {(ORE, ""): dict(entry, grade="A", vsn=None)}}
    houses = {110: storage.summarize(ALLIANCE, [com(1, 5, 100)], [])}
    storage.write_latest(tmp_path, "eu", houses, T0, stats=stats)
    lua = (tmp_path / "latest" / "AuctionForeverData.lua").read_text()
    assert "stats = {" in lua
    assert (f'[{ORE}] = {{max = 100, floor = 90, p8 = 0.83, p24 = 0.99, grade = "B",'
            f' vel = 10.5, dos = 0.12, below = 0, min = 95, vsn = -0.05}},') in lua
    assert 'grade = "A"' in lua and "vsn = nil" not in lua
    assert '["of the Bear"] = {max = 5000,' in lua
    doc = json.loads((tmp_path / "latest" / "eu_prices.json").read_text())
    assert doc["stats"]["factions"]["alliance"][str(ORE)]["grade"] == "B"
    assert doc["stats"]["region"][str(ORE)]["vsn"] is None
    assert doc["stats"]["variants"]["alliance"][str(CLOAK)]["of the Bear"]["max"] == 5000


def test_incremental_summaries_match_a_full_rebuild(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    _market(db, ALLIANCE, hours=20)
    db.compute_kpis("eu")
    for h in range(20, 45):  # more downloads after the first calculation
        db.record("eu", ALLIANCE, [com(10_000 + h, 10 + h % 2, 100 + h), com(1, 5, 150),
                                   com(900_000 + h, 3, 500)], T0 + timedelta(hours=h))
        if h % 7 == 0:
            db.compute_kpis("eu")
    db.compute_kpis("eu")

    # The classic statistics; the posted units of the v2 model are stored
    # against the P50 of their time, so a full rebuild may differ there.
    classic = ", ".join(("region", "scope", "item_id", "suffix") + kpis.KPI_COLUMNS[2:]
                        [:len(kpis.KPI_COLUMNS) - 2 - len(kpis.V2_COLUMNS)])

    def table():
        return sorted(db.conn.execute(f"SELECT {classic} FROM item_kpis"))

    incremental = table()
    kpis.reset_rollups(db.conn, scans_too=True)
    db.compute_kpis("eu")
    assert table() == incremental
    db.close()


def test_one_market_region_reuses_the_market_statistics():
    # The region of a single market has the same sums: its statistics must
    # be those a second computation with the region's usual prices gives.
    import random
    rng = random.Random(3)
    one = kpis.Market(window_hours=200.0, history_hours=300.0, t_end=1_000_000)
    for item in range(40):
        acc = one.acc((item, "of the Bear" if item % 7 == 0 else ""))
        acc.ended, acc.with_sale = rng.randint(1, 50), rng.randint(0, 20)
        acc.genuine, acc.unk_sold = float(rng.randint(0, 80)), rng.random() * 5
        acc.expired, acc.unk_expired = float(rng.randint(0, 30)), rng.random() * 3
        acc.exposure = rng.random() * 500
        for _ in range(rng.randint(0, 12)):
            price = rng.randint(50, 250)
            acc.prices[price] = acc.prices.get(price, 0) + rng.random() * 9
            acc.expired_at[price + 20] = float(rng.randint(1, 4))
            acc.book[price + rng.randint(-5, 40)] = rng.randint(1, 30)
        acc.listed_units = sum(acc.book.values())
    normal_market = {key: 100.0 + key[0] for key in one.items if key[0] % 3}
    normal_region = {key: 90.0 + key[0] for key in one.items if key[0] % 2}

    copied, adopted = kpis.Market(normal=normal_market), kpis.Market(normal=normal_market)
    copied.merge(one)
    adopted.adopt(one)
    assert copied == adopted and adopted.items is one.items

    region = kpis.Market(normal=normal_region)
    region.adopt(adopted)
    market_k = kpis._finals(adopted, 123)
    assert any(k["price_vs_normal"] is not None for k in market_k.values())
    assert any(k["curve_max"] is not None for k in market_k.values())
    assert kpis._finals_like(region, market_k, region.normal) == kpis._finals(region, 123)


def test_price_curve_buckets_match_a_pass_per_bucket():
    acc = kpis.Acc(genuine=30.0, expired=12.0)
    acc.prices = {84: 1.5, 85: 2.0, 99: 0.1, 100: 3.0, 104: 0.2, 149: 4.0, 200: 9.0, 500: 1.0}
    acc.expired_at = {90: 2.0, 120: 1.0, 135: 0.5, 199: 2.5, 0: 1.0}
    curve = kpis._curve(acc, 100)
    sold = [sum(u for p, u in acc.prices.items() if lo <= p / 100 < hi)
            for lo, hi in zip(kpis.BUCKETS, kpis.BUCKETS[1:])]
    assert [s for s, _rate, _hi in curve] == sold
    assert [hi for _s, _rate, hi in curve] == kpis.BUCKETS[1:]
