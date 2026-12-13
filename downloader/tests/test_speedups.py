"""The 2026-12-05 optimization pass: the hidden-flow check (one query per
item, scans remembered), the remembered raw chances and best totals of the
sell model, the recommendation journal query and the house cache key."""

import json
import pickle
import random

from auction_forever import broker_export as be
from auction_forever import checks, kpis
from auction_forever import sellmodel as sm
from auction_forever.history import HistoryDB

T0 = 1767225600
H = 3600


def _hidden_reference(conn, region, houses, now):
    """hidden_flow's counts as they were before the pass (one query per listing)."""
    scans = conn.execute(
        "SELECT scan_id, api_house_id, started_at FROM addon_scans WHERE region = ?"
        f" AND api_house_id IN ({','.join('?' * len(houses))}) AND api_final = 1"
        " AND started_at >= ?", (region, *houses, now - checks.CHECK_DAYS * 86400)).fetchall()
    hidden = seen = 0
    for scan_id, house, at in scans:
        for item, sfx, qty, unit, match in conn.execute(
                "SELECT item_id, suffix, quantity, unit_price, match FROM addon_auctions"
                " WHERE scan_id = ? AND match IN ('matched', 'ambiguous', 'not_found')",
                (scan_id,)).fetchall():
            seen += qty or 0
            if match != "not_found" or not unit:
                continue
            later = conn.execute(
                "SELECT 1 FROM auctions WHERE region = ? AND house_id = ? AND item_id = ?"
                " AND first_seen > ? AND first_seen <= ? AND COALESCE(suffix, '') = ?"
                " AND start_quantity = ? AND unit_price = ? LIMIT 1",
                (region, house, item, at, at + 2 * H, sfx or "", qty, unit)).fetchone()
            if later is None:
                hidden += qty or 0
    return len(scans), hidden, seen


def _hidden_db(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    c = db.conn
    rnd = random.Random(7)
    aid = 1
    scans = [(f"s{i}", T0 + i * 5 * H) for i in range(6)]
    for scan_id, at in scans:
        c.execute("INSERT INTO addon_scans (scan_id, region, started_at, api_house_id,"
                  " api_final, import_state) VALUES (?, 'eu', ?, 114, 1, 'complete')",
                  (scan_id, at))
        for row in range(120):
            item = rnd.choice((2589, 2592, 4306, 14047))
            qty, unit = rnd.choice((1, 5, 20)), rnd.choice((90, 100, 0, 120))
            match = rnd.choice(("matched", "ambiguous", "not_found", "not_found", "no_api"))
            sfx = rnd.choice(("", "", "of the Bear"))
            c.execute("INSERT INTO addon_auctions (scan_id, row_no, item_id, suffix, quantity,"
                      " unit_price, match) VALUES (?, ?, ?, ?, ?, ?, ?)",
                      (scan_id, row, item, sfx, qty, unit, match))
            if rnd.random() < 0.5:  # the API saw some of them within the 2 hours (or later)
                first = at + rnd.choice((0, 1800, 2 * H, 3 * H))
                c.execute("INSERT INTO auctions (region, house_id, auction_id, item_id,"
                          " unit_price, start_quantity, quantity, first_seen, last_seen,"
                          " suffix) VALUES ('eu', 114, ?, ?, ?, ?, ?, ?, ?, ?)",
                          (aid, item, unit, qty, qty, first, first, sfx or None))
                aid += 1
    c.commit()
    return db, scans


def test_hidden_flow_counts_like_before_and_keeps_old_scans(tmp_path, monkeypatch):
    db, scans = _hidden_db(tmp_path)
    now = scans[-1][1] + H   # the newest scan is under 2 hours old
    n, hidden, seen = _hidden_reference(db.conn, "eu", (114,), now)
    assert hidden and seen and n == len(scans)
    checks.hidden_flow(db.conn, "eu", "pve_horde", (114,), now, 50.0)
    (row,) = checks.rows(db.conn, "eu", "pve_horde", "hidden_flow")
    assert (row["detail"]["hidden_units"], row["detail"]["seen_units"]) == (hidden, seen)
    kept = {r["part"] for r in checks.rows(db.conn, "eu", "pve_horde", "hidden_scan")}
    assert kept == {s for s, _ in scans[:-1]}   # not the newest: its pictures are not all in
    # Again: only the newest scan is counted, the same totals come out
    counted = []
    real = checks._scan_units
    monkeypatch.setattr(checks, "_scan_units",
                        lambda conn, r, h, scan_id, at: counted.append(scan_id) or
                        real(conn, r, h, scan_id, at))
    checks.hidden_flow(db.conn, "eu", "pve_horde", (114,), now, 50.0)
    assert counted == [scans[-1][0]]
    (again,) = checks.rows(db.conn, "eu", "pve_horde", "hidden_flow")
    assert again["detail"] == row["detail"] and again["value2"] == row["value2"]


def _model(seed=3):
    rnd = random.Random(seed)
    now = 2000
    demand = {h: rnd.choice((0.0, 1.0, 3.0, 8.0)) for h in range(now - 24 * 20, now)}
    posts = {h: {rnd.randint(-6, 6): rnd.choice((1.0, 4.0, 10.0))}
             for h in range(now - 24 * 20, now) if rnd.random() < 0.4}
    series = sm.Series(demand, posts, set(demand), now, now - 24 * 20)
    book = sm.Book.of({90: 5, 100: 20, 110: 3, 130: 40})
    return sm.Model(series, book, 100)


def test_remembered_chances_and_times_match_fresh_ones():
    asks = [(p, q, h) for p in (80, 95, 100, 105, 125, 150) for q in (1, 5, 20)
            for h in sm.HORIZONS]
    fresh = [(_model().raw_prob(*a), _model().eta(*a)) for a in asks]
    model = _model()
    for _ in range(2):   # asked twice: the second time from what was kept
        assert [(model.raw_prob(*a), model.eta(*a)) for a in asks] == fresh
    # an excluded part of the book is never served from the kept chances
    assert model.raw_prob(100, 5, 8, exclude={90: 5}) == _model().raw_prob(100, 5, 8,
                                                                            exclude={90: 5})


def test_journal_finds_held_and_posted_items(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    c = db.conn
    for item, flip, listed in ((1, 0, 0), (2, 1, 0), (3, 0, 4), (4, 0, 0), (5, 0, 0), (6, 0, 0)):
        c.execute("INSERT INTO item_kpis (region, scope, item_id, suffix, computed_at, flip_ok,"
                  " my_listed_units, rec_price, window_hours, grade) VALUES ('eu', 'pve_horde', ?, '',"
                  " ?, ?, ?, 10, 24, 'B')",
                  (item, T0, flip, listed))
    c.execute("INSERT INTO my_inventory (region, character, item_id, suffix, location, count,"
              " updated_at) VALUES ('eu', 'Tester', 4, '', 'bags', 3, ?)", (T0,))
    for item, at in ((5, T0 - 86400), (6, T0 - 40 * 86400)):   # 6: posted too long ago
        c.execute("INSERT INTO my_posts (region, character, posted_at, item_id, suffix,"
                  " quantity, unit_price, imported_at) VALUES ('eu', 'Tester', ?, ?, '', 1,"
                  " 10, ?)", (at, item, T0))
    c.commit()
    assert be.journal(c, "eu", now=T0) == 4
    assert [r[0] for r in c.execute("SELECT item_id FROM rec_journal ORDER BY 1")] == [2, 3, 4, 5]


def test_house_cache_key_first_and_old_files(tmp_path):
    cache = kpis.HouseCache(tmp_path)
    market = kpis.Market(window_hours=5.0)
    key = (kpis.HouseCache.VERSION, "eu", 114, 1, 2, 3, 4, 14, 3)
    cache.put(key, market)
    assert cache.get(key).window_hours == 5.0
    assert cache.get((*key[:3], 99, *key[4:])) is None
    # a file of the old layout (one (key, market) pair) is read as a miss
    with (tmp_path / "eu-114.pickle").open("wb") as f:
        pickle.dump((key, market), f)
    assert cache.get(key) is None
    assert json.dumps(cache.hits) == "1"
