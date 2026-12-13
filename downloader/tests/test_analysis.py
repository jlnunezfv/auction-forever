from datetime import timedelta

from auction_forever import analysis, dbfiles, kpis
from auction_forever.history import HistoryDB
from test_kpis import ALLIANCE, HORDE, ORE, T0, com, kpi


def _busy(db, house, start, hours):
    for h in range(start, start + hours):
        listed = [com(10_000 + h, 10 + h % 2, 100), com(1, 5, 150), com(900_000 + h, 3, 500)]
        db.record("eu", house, listed, T0 + timedelta(hours=h))


def make(tmp_path, hours=72):
    db = HistoryDB(tmp_path / "history.db")
    _busy(db, ALLIANCE, 0, 24)
    _busy(db, HORDE, 0, 24)
    db.compute_kpis("eu")   # the P50 the posted units are measured against
    _busy(db, ALLIANCE, 24, hours - 24)
    _busy(db, HORDE, 24, 6)  # a thin house
    db.compute_kpis("eu")
    return db


def test_market_fields(tmp_path):
    db = make(tmp_path)
    conn = dbfiles.connect(tmp_path / "history.db")
    k = kpi(conn, "pve_alliance")
    assert k["engine"] in ("ok", "few windows")
    assert k["price_8h_80"] == 100 and k["prob_8h"] >= 0.8
    assert k["price_24h_80"] == 100 and k["eta_8h"] <= 8
    assert k["net_8h"] == k["prob_8h"] * 100 * 0.95
    assert k["demand_8h_p50"] > 70          # about 10.5 units an hour
    assert k["stack_size"] in (3, 5, 10, 11)
    assert k["wall_units"] == 11 or k["wall_units"] == 10
    assert k["history_hours"] > 70 and 0 < k["shrink_weight"] < 1
    assert k["inflow_below_p50_per_h"] == 0  # nothing posted below 100
    assert conn.execute("SELECT COUNT(*) FROM kpi_posted").fetchone()[0] > 0
    assert conn.execute("SELECT COUNT(*) FROM kpi_price_daily").fetchone()[0] > 0
    # 12.3: the calibration ran and is stored per horizon.
    cal = conn.execute("SELECT horizon, cases FROM kpi_calibration WHERE scope='pve_alliance'"
                       " ORDER BY horizon").fetchall()
    assert [h for h, _ in cal] == [2, 8, 24] and all(n >= 0 for _, n in cal)
    # No statistics per single house; the region row has no sell-time prices.
    assert conn.execute("SELECT COUNT(*) FROM item_kpis WHERE scope LIKE 'house:%'"
                        ).fetchone()[0] == 0
    assert kpi(conn, "all")["price_8h_80"] is None
    # 13: duration and timing
    assert k["listing_8h"] in (2, 8, 24) and k["listing_24h"] in (2, 8, 24)
    assert k["sell_when"] in ("now", "later", "days") and k["sell_at"] > 0
    conn.close()
    db.close()


def test_item_analysis(tmp_path):
    db = make(tmp_path)
    conn = dbfiles.connect(tmp_path / "history.db")
    a = analysis.item_analysis(conn, "eu", ORE, "", "pve_alliance")
    assert a.market_name == "PvE Alliance" and a.cut == 0.05 and a.house_ids == (110,)
    assert a.verdict.startswith("Sell now")
    assert [r["hours"] for r in a.horizons] == [2, 8, 24]
    assert all(r["price"] == 100 for r in a.horizons)
    assert a.chance(100, a.stack, 8) >= 0.8
    assert a.chance(100, 10_000, 8) == 0.0
    assert a.prices and a.trend_line and a.curve and a.book
    assert any("8 h price" in r["mark"] for r in a.book)
    assert [m["name"] for m in a.markets] == ["PvE Alliance", "PvE Horde"]
    assert a.patterns is not None
    assert a.timing is not None and a.timing.code in ("now", "later", "days")
    assert all(r["listing"] in ("2 h", "8 h", "24 h") for r in a.horizons)
    assert any(r.startswith("Post the 8 h price for") for r in a.reasons)
    # The user's own auction is left out of the queue.
    conn.execute("INSERT INTO addon_scans (scan_id, region, character, house_label,"
                 " started_at, rows_stored) VALUES ('s', 'eu', 'Me', 'Alliance', 0, 0)")
    auction = conn.execute("SELECT auction_id FROM auctions WHERE house_id=110 AND"
                           " unit_price=150 AND ended_at IS NULL").fetchone()[0]
    conn.execute("INSERT INTO addon_sellers VALUES ('eu', 110, ?, 'Me-Forever', 0)", (auction,))
    mine = analysis.item_analysis(conn, "eu", ORE, "", "pve_alliance")
    assert mine.mine_units == 5 and mine.model.book.ahead(200) == a.model.book.ahead(200) - 5
    conn.close()
    db.close()


def test_seller_reposts_lower_the_sales(tmp_path):
    db = make(tmp_path, hours=30)
    conn = db.conn
    # Two matched "sales" whose seller posted the item again right after.
    rows = conn.execute("SELECT auction_id, last_seen, ended_at FROM auctions WHERE"
                        " house_id=110 AND outcome='sold' AND COALESCE(cancel_signal,'')=''"
                        " ORDER BY ended_at LIMIT 4").fetchall()
    for (aid, _last, _end), (nxt, _l2, _e2) in zip(rows[:2], rows[1:3]):
        conn.execute("INSERT OR REPLACE INTO addon_sellers VALUES ('eu', 110, ?, 'Bob', 0)",
                     (aid,))
        conn.execute("INSERT OR REPLACE INTO addon_sellers VALUES ('eu', 110, ?, 'Bob', 0)",
                     (nxt,))
    conn.commit()
    rate, per = analysis.miss_rates(conn, "eu", (110,), 0)
    assert rate is not None and per[(ORE, "")][1] >= 2
    before = kpi(dbfiles.connect(tmp_path / "history.db"), "pve_alliance")["velocity_per_hour"]
    kpis.compute_kpis(conn, "eu")
    k = kpi(dbfiles.connect(tmp_path / "history.db"), "pve_alliance")
    assert k["miss_rate"] > 0 and k["velocity_per_hour"] < before
    db.close()


def test_houses_of_a_market_are_added_up(tmp_path):
    """Two PvE Alliance houses make one auction house; a PvP one stays apart."""
    from auction_forever.downloader import House

    db = HistoryDB(tmp_path / "history.db")
    second = House(120, "Alliance Auction House", "alliance", 2, ["pve"])
    pvp = House(130, "Alliance Auction House", "alliance", 1, ["pvp"])
    for house in (ALLIANCE, second, pvp):
        _busy(db, house, 0, 24)
    db.compute_kpis("eu")
    for house in (ALLIANCE, second, pvp):
        _busy(db, house, 24, 24)
    db.unify_factions()
    db.compute_kpis("eu")
    conn = dbfiles.connect(tmp_path / "history.db")
    pve, alone = kpi(conn, "pve_alliance"), kpi(conn, "pvp_alliance")
    assert 1.8 < pve["velocity_per_hour"] / alone["velocity_per_hour"] < 2.2
    assert pve["ended_auctions"] == 2 * alone["ended_auctions"]
    hourly = dict(conn.execute("SELECT faction, MAX(houses) FROM faction_hourly GROUP BY 1"))
    assert hourly == {"pve_alliance": 2, "pvp_alliance": 1}
    a = analysis.item_analysis(conn, "eu", ORE, "", "pve_alliance")
    assert a.house_ids == (110, 120)
    # both houses' listings are in one book: twice the units at each price
    one = analysis.item_analysis(conn, "eu", ORE, "", "pvp_alliance")
    assert sum(r["quantity"] for r in a.book) == 2 * sum(r["quantity"] for r in one.book)
    conn.close()
    db.close()


def test_posted_stacks_from_the_daily_counts(tmp_path):
    """kpi_stacks counts each new auction once, however often the rollups
    run, and gives the same counts as reading the auctions table."""
    db = make(tmp_path)
    conn = db.conn
    for house in (ALLIANCE.id, HORDE.id):
        kpis.update_rollups(conn, "eu", house)  # nothing new: nothing added twice
    t_end = conn.execute("SELECT MAX(taken_at) FROM snapshots").fetchone()[0]
    since = (t_end - kpis.STACK_DAYS * 86400) // 86400 * 86400
    direct = {}
    for item, sfx, qty, n in conn.execute(
            "SELECT item_id, COALESCE(suffix, ''), start_quantity, COUNT(*) FROM auctions"
            " WHERE region='eu' AND house_id IN (?, ?) AND first_seen >= ? GROUP BY 1, 2, 3",
            (ALLIANCE.id, HORDE.id, since)):
        direct[(item, sfx, qty)] = n
    rolled = {(i, s, q): n for i, s, q, n in conn.execute(
        "SELECT item_id, suffix, quantity, SUM(n) FROM kpi_stacks GROUP BY 1, 2, 3")}
    assert rolled == direct
    analysis._active_table(conn, [(ORE, "")])
    assert analysis.stack_sizes(conn, "eu", (ALLIANCE.id, HORDE.id), since)[(ORE, "")] in (
        3, 5, 10, 11)
    db.close()


def test_pooled_grade():
    from auction_forever import analysis as an
    rates = {"_items": {1: (7, 0)}, (7, 0): 0.6, "_all": 0.5}
    k = {"ended_auctions": 15, "auctions_with_sale": 9, "history_hours": 48}
    assert an.pooled_grade(k, rates, 1, False) == "B"     # 15 + 20 borrowed >= 30
    assert an.pooled_grade(k, rates, 1, True) == "C"      # the model has too few windows
    k = {"ended_auctions": 120, "auctions_with_sale": 60, "history_hours": 200}
    assert an.pooled_grade(k, rates, 1, False) == "A"
    k = {"ended_auctions": 3, "auctions_with_sale": 1, "history_hours": 200}
    assert an.pooled_grade(k, rates, 2, False) == "C"     # class unknown: market rate, too few


def test_backtest_runs_after_the_reserve_price(tmp_path, monkeypatch):
    """PR 5 (A3-14): the backtest sees the reserve price the app uses, so
    "current settings" is the deployed policy, not the same as "no floor"."""
    from auction_forever import backtest

    seen = {}

    def spy(conn, region, scope, houses, models, pcts, house_k, cut, t_end, **_kw):
        seen[scope] = [k.get("reserve_price") for k in house_k.values()]
        return []
    monkeypatch.setattr(backtest, "BACKTEST", True)
    monkeypatch.setattr(backtest, "run", spy)
    make(tmp_path)
    assert seen and any(v for values in seen.values() for v in values)


def test_backtest_variants_differ_when_the_reserve_floor_binds():
    from auction_forever import backtest
    from auction_forever import sellmodel as sm

    p50 = 1000
    hours = range(0, 28 * 24)
    series = sm.Series(demand={h: 3.0 for h in hours}, posts={},
                       covered=frozenset(hours), now_hour=28 * 24)
    cases = []
    for start in (20 * 24, 21 * 24, 22 * 24):
        past = sm.Series(series.demand, series.posts, series.covered, start)
        cases.append({"model": sm.Model(past, sm.Book.of({800: 10, 1100: 10}), p50),
                      "series": series, "p50": p50, "pct": {"p50": 1000, "p90": 1300},
                      "floor_k": {"reserve_price": 1200}, "qty": 5, "start": start})
    rows = {r["part"]: r for r in backtest.evaluate(cases, 0.05, 8)}
    # the reserve price (1200) is above what sells now: the app waits, "no floor" posts
    assert rows["current settings"]["detail"]["waited"] == 3
    assert rows["no floor"]["detail"]["waited"] == 0 and rows["no floor"]["cases"] == 3
