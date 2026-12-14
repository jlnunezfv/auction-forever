"""PR 10B (A2-01): auctions listed again after they ended (lifecycle.py,
docs/audit/21). The flag is off by default: the old behaviour stays."""

import sqlite3
from datetime import timedelta

import pytest

from auction_forever import history, kpis, lifecycle
from auction_forever.downloader import House
from auction_forever.history import HistoryDB

from test_history import T0, a

HOUSE = House(110, "Alliance Auction House", "alliance", 2)
OTHER = House(111, "Horde Auction House", "horde", 2)


@pytest.fixture
def flag(monkeypatch):
    def set_(on):
        monkeypatch.setattr(history, "REAPPEAR_FIX", on)
    return set_


def t(h):
    return T0 + timedelta(hours=h)


def rows(path):
    c = sqlite3.connect(path)
    try:
        auctions = c.execute("SELECT house_id, auction_id, quantity, sold_quantity, ended_at,"
                             " outcome, COALESCE(cancel_signal, '-'), last_seen FROM auctions"
                             " ORDER BY 1, 2").fetchall()
        sales = c.execute("SELECT house_id, item_id, hour, sold, sold_value, unknown, expired"
                          " FROM sales_hourly ORDER BY 1, 2, 3").fetchall()
        return auctions, sales
    finally:
        c.close()


def gap_story(db, house=HOUSE, picture=None):
    """Auction 1 (LONG, 5 units) is missing from the picture at +1 h, listed
    again at +2 h with 3 units left, then disappears at +4 h with 3 hours
    of LONG still to run (sold). Auction 2 is an ordinary listing."""
    pictures = picture or [
        [a(1, 2589, 5, "LONG", unit_price=100), a(2, 2589, 1, "VERY_LONG", unit_price=150)],
        [a(2, 2589, 1, "VERY_LONG", unit_price=150)],
        [a(1, 2589, 3, "LONG", unit_price=100), a(2, 2589, 1, "VERY_LONG", unit_price=150)],
        [a(1, 2589, 3, "LONG", unit_price=100), a(2, 2589, 1, "VERY_LONG", unit_price=150),
         a(3, 4306, 1, "VERY_LONG", unit_price=10)],
        [a(2, 2589, 1, "VERY_LONG", unit_price=150), a(3, 4306, 1, "VERY_LONG", unit_price=10)],
    ]
    for h, pic in enumerate(pictures):
        assert db.record("eu", house, pic, t(h), f"lm{h}")


def test_the_old_behaviour_keeps_a_phantom_sale_and_never_ends_it_again(tmp_path, flag):
    flag(False)
    db = HistoryDB(tmp_path / "h.db")
    gap_story(db)
    db.close()
    auctions, sales = rows(tmp_path / "h.db")
    one = auctions[0]
    assert one[4] == int(t(1).timestamp())          # ended at the gap, never again
    assert one[5] == "sold" and one[3] > 5          # 5 phantom + 2 partial: sold > listed
    assert one[7] == int(t(3).timestamp())          # seen again after its end
    assert sum(s[3] for s in sales if s[1] == 2589) == 5   # the phantom hourly sale stays


def test_with_the_flag_the_auction_has_one_lifecycle(tmp_path, flag):
    flag(True)
    db = HistoryDB(tmp_path / "h.db")
    gap_story(db)
    inv = lifecycle.invariants(db.conn, "eu")
    db.close()
    auctions, sales = rows(tmp_path / "h.db")
    one = auctions[0]
    assert one[4] == int(t(4).timestamp()) and one[5] == "sold"   # its real end
    assert one[3] == 5                                  # 2 partial + 3 at the end
    by_hour = {s[2]: s[3] for s in sales if s[1] == 2589}
    assert int(t(1).timestamp()) - int(t(1).timestamp()) % 3600 not in by_hour  # taken back
    assert sum(by_hour.values()) == 5                   # 2 partial + 3 sold, never 10
    assert inv == {"ended_then_seen_again": 0, "sold_more_than_listed": 0,
                   "open_with_outcome": 0, "identity_conflicts": 0,
                   "negative_hourly_sales": 0}


def test_prevention_is_idempotent_on_repeated_and_older_pictures(tmp_path, flag):
    flag(True)
    db = HistoryDB(tmp_path / "h.db")
    gap_story(db)
    before = rows(tmp_path / "h.db")
    pic = [a(2, 2589, 1, "VERY_LONG", unit_price=150), a(3, 4306, 1, "VERY_LONG", unit_price=10)]
    assert not db.record("eu", HOUSE, pic, t(4), "lm4")       # the same picture again
    assert not db.record("eu", HOUSE, pic, t(2), "old")       # an older picture: refused
    n = db.conn.execute("SELECT COUNT(*) FROM auction_reopenings").fetchone()[0]
    db.close()
    assert rows(tmp_path / "h.db") == before and n == 1


def test_a_relisted_id_with_another_identity_is_never_merged(tmp_path, flag):
    flag(True)
    db = HistoryDB(tmp_path / "h.db")
    gap_story(db, picture=[
        [a(1, 2589, 5, "LONG", unit_price=100)],
        [],
        [a(1, 4306, 5, "LONG", unit_price=100)],     # same id, another item
        [a(1, 4306, 4, "LONG", unit_price=100)],
    ])
    kinds = db.conn.execute("SELECT kind FROM auction_reopenings").fetchall()
    inv = lifecycle.invariants(db.conn, "eu")
    db.close()
    one = rows(tmp_path / "h.db")[0][0]
    assert kinds == [("identity_conflict",)]          # recorded once, not every picture
    assert one[4] == int(t(1).timestamp())            # the first lifecycle is left alone
    assert one[7] == int(t(0).timestamp())            # the other item never touched it
    assert inv["identity_conflicts"] == 1 and inv["ended_then_seen_again"] == 0


def test_more_units_than_last_seen_is_not_the_same_auction(tmp_path, flag):
    flag(True)
    db = HistoryDB(tmp_path / "h.db")
    gap_story(db, picture=[[a(1, 2589, 5, "LONG", unit_price=100)], [],
                           [a(1, 2589, 9, "LONG", unit_price=100)]])
    assert db.conn.execute("SELECT kind FROM auction_reopenings").fetchall() == \
        [("identity_conflict",)]
    db.close()


def test_houses_are_isolated(tmp_path, flag):
    flag(True)
    db = HistoryDB(tmp_path / "h.db")
    assert db.record("eu", OTHER, [a(1, 2589, 5, "LONG", unit_price=100)], t(0), "o0")
    assert db.record("eu", OTHER, [a(9, 2589, 1, "LONG", unit_price=1)], t(1), "o1")  # 1 ends
    gap_story(db, picture=[[a(7, 2589, 1, "LONG", unit_price=1)],
                           [a(1, 2589, 5, "LONG", unit_price=100)]])  # id 1, house 110: new
    n = db.conn.execute("SELECT COUNT(*) FROM auction_reopenings").fetchone()[0]
    db.close()
    auctions = rows(tmp_path / "h.db")[0]
    other = [r for r in auctions if r[0] == OTHER.id and r[1] == 1][0]
    assert n == 0 and other[4] is not None            # house 111's auction stays ended


def test_the_flag_off_changes_nothing_byte_for_byte(tmp_path, flag):
    paths = []
    for name, on in (("a", False), ("b", False)):
        flag(on)
        db = HistoryDB(tmp_path / f"{name}.db")
        gap_story(db)
        db.close()
        paths.append(rows(tmp_path / f"{name}.db"))
    assert paths[0] == paths[1]
    c = sqlite3.connect(tmp_path / "a.db")
    assert c.execute("SELECT COUNT(*) FROM auction_reopenings").fetchone()[0] == 0
    c.close()


def test_historical_repair_and_restore_round_trip(tmp_path, flag):
    flag(False)
    db = HistoryDB(tmp_path / "h.db")
    gap_story(db)
    old = rows(tmp_path / "h.db")
    r = lifecycle.repair(db.conn, "eu", int(t(10).timestamp()))
    db.conn.commit()
    assert r["rows"] == 1 and r["new_labels"] == {"sold": 1}
    assert r["phantom_units_taken_back"] == 5
    fixed = rows(tmp_path / "h.db")
    one = fixed[0][0]
    assert one[4] == int(t(4).timestamp()) and one[3] == 5       # same as prevention
    assert sum(s[3] for s in fixed[1] if s[1] == 2589) == 5
    assert lifecycle.invariants(db.conn, "eu")["ended_then_seen_again"] == 0
    assert lifecycle.repair(db.conn, "eu", int(t(11).timestamp()))["rows"] == 0  # idempotent
    assert lifecycle.restore(db.conn, "eu", int(t(12).timestamp())) == 1
    db.conn.commit()
    assert rows(tmp_path / "h.db") == old                       # exactly as before
    assert lifecycle.restore(db.conn, "eu", int(t(13).timestamp())) == 0   # once only
    db.close()


def test_repair_matches_prevention(tmp_path, flag):
    flag(True)
    db = HistoryDB(tmp_path / "p.db")
    gap_story(db)
    db.close()
    flag(False)
    db = HistoryDB(tmp_path / "r.db")
    gap_story(db)
    lifecycle.repair(db.conn, "eu", int(t(10).timestamp()))
    db.conn.commit()
    db.close()
    p, r = rows(tmp_path / "p.db"), rows(tmp_path / "r.db")
    assert [x[:6] for x in p[0]] == [x[:6] for x in r[0]]
    assert sum(s[3] for s in p[1]) == sum(s[3] for s in r[1])


def test_a_repair_with_no_later_picture_leaves_it_listed(tmp_path, flag):
    flag(False)
    db = HistoryDB(tmp_path / "h.db")
    gap_story(db, picture=[[a(1, 2589, 5, "LONG", unit_price=100)], [],
                           [a(1, 2589, 5, "LONG", unit_price=100)]])
    r = lifecycle.repair(db.conn, "eu", int(t(10).timestamp()))
    db.conn.commit()
    one = rows(tmp_path / "h.db")[0][0]
    db.close()
    assert r["new_labels"] == {"still listed": 1} and one[4] is None and one[3] == 0


def test_the_rollup_days_of_changed_ends_are_added_up_again(tmp_path, flag):
    flag(True)
    db = HistoryDB(tmp_path / "h.db")
    gap_story(db)
    days, newest = lifecycle.changed_days(db.conn)
    assert days == {("eu", HOUSE.id): {int(t(1).timestamp()) // 86400}} and newest == 1
    assert lifecycle.changed_days(db.conn, newest) == ({}, 1)
    assert kpis.redo_reopened_days(db.conn) >= 0
    assert kpis._meta(db.conn, kpis.REOPEN_KEY) == "1"
    assert kpis.redo_reopened_days(db.conn) == 0                   # nothing new
    db.close()


def test_counted_at_end_recovers_the_units_listed_then():
    assert lifecycle.counted_at_end("sold", 10, 10, 6) == ("sold", 6)    # no later purchase
    assert lifecycle.counted_at_end("sold", 10, 12, 4) == ("sold", 6)    # 2 bought later
    assert lifecycle.counted_at_end("unknown", 10, 4, 6) == ("unknown", 6)
    assert lifecycle.counted_at_end("expired", 5, 0, 5) == ("expired", 5)


def test_a_restart_between_pictures_gives_the_same_database(tmp_path, flag):
    flag(True)
    db = HistoryDB(tmp_path / "one.db")
    gap_story(db)
    db.close()
    story = []
    db = HistoryDB(tmp_path / "two.db")

    class Capture:
        def record(self, *args):
            story.append(args)
            return True
    gap_story(Capture())
    for n, args in enumerate(story):
        if n == 2:                                   # restart (or a backup restored) here
            db.close()
            db = HistoryDB(tmp_path / "two.db")
        assert db.record(*args)
    db.close()
    assert rows(tmp_path / "one.db") == rows(tmp_path / "two.db")


def test_an_auction_missing_twice_still_has_one_lifecycle(tmp_path, flag):
    flag(True)
    db = HistoryDB(tmp_path / "h.db")
    filler = [a(9, 4306, 1, "VERY_LONG", unit_price=n) for n in range(10, 16)]
    gap_story(db, picture=[
        [a(1, 2589, 5, "LONG", unit_price=100), filler[0]],
        [filler[1]],
        [a(1, 2589, 5, "LONG", unit_price=100), filler[2]],
        [filler[3]],
        [a(1, 2589, 4, "LONG", unit_price=100), filler[4]],
        [filler[5]],
    ])
    n = db.conn.execute("SELECT COUNT(*) FROM auction_reopenings WHERE kind='prevented'"
                        ).fetchone()[0]
    inv = lifecycle.invariants(db.conn, "eu")
    db.close()
    one = [r for r in rows(tmp_path / "h.db")[0] if r[1] == 1][0]
    assert n == 2 and one[4] == int(t(5).timestamp()) and one[3] == 5
    assert inv["ended_then_seen_again"] == 0 and inv["sold_more_than_listed"] == 0
