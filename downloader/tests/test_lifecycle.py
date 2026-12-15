"""PR 10B (A2-01): auctions listed again after they ended (lifecycle.py,
docs/audit/21). The flag is off by default: the old behaviour stays.
Review of PR 110: P0-54 (rollback after later ingestion), P0-55 (restores
reach the rollups), P0-56 (exact / estimated / unrecoverable evidence),
P0-57 (identity conflicts)."""

import json
import shutil
import sqlite3
from datetime import timedelta

import pytest

from auction_forever import backup, history, kpis, lifecycle
from auction_forever.downloader import House
from auction_forever.history import HistoryDB, write_tx

from test_history import T0, a

HOUSE = House(110, "Alliance Auction House", "alliance", 2)
OTHER = House(111, "Horde Auction House", "horde", 2)
ZERO = {"ended_then_seen_again": 0, "kept_not_repairable": 0, "kept_identity_conflict": 0,
        "sold_more_than_listed": 0, "open_with_outcome": 0, "identity_conflicts": 0,
        "identity_conflict_episodes": 0, "negative_hourly_sales": 0}


@pytest.fixture
def flag(monkeypatch):
    def set_(on):
        monkeypatch.setattr(history, "REAPPEAR_FIX", on)
    return set_


def t(h):
    return T0 + timedelta(hours=h)


def ts(h):
    return int(t(h).timestamp())


def hour(h):
    return ts(h) - ts(h) % 3600


def v(auction_id, item, qty, time_left="LONG", unit_price=None, bonus=None):
    """An auction with bonus lists (a variant)."""
    d = a(auction_id, item, qty, time_left, unit_price=unit_price)
    if bonus:
        d["item"]["bonus_lists"] = bonus
    return d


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


def full(conn):
    """Every column of auctions and sales_hourly (exactness checks)."""
    return (conn.execute("SELECT * FROM auctions ORDER BY region, house_id, auction_id"
                         ).fetchall(),
            conn.execute("SELECT * FROM sales_hourly ORDER BY 1, 2, 3, 4").fetchall())


def sold_units(conn, item=2589):
    return conn.execute("SELECT COALESCE(SUM(sold), 0) FROM sales_hourly WHERE item_id=?",
                        (item,)).fetchone()[0]


FILL = [a(90 + n, 4306, 1, "VERY_LONG", unit_price=10 + n) for n in range(12)]


def gap_story(db, house=HOUSE, picture=None, start=0):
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
    for h, pic in enumerate(pictures, start):
        assert db.record("eu", house, pic, t(h), f"lm{h}")


def repair(db, h=10, **kw):
    with write_tx(db.conn):
        return lifecycle.repair(db.conn, "eu", ts(h), **kw)


def restore(db, batch, h=20, **kw):
    with write_tx(db.conn):
        return lifecycle.restore(db.conn, "eu", batch, ts(h), **kw)


# -- prevention -----------------------------------------------------------------------------
def test_the_old_behaviour_keeps_a_phantom_sale_and_never_ends_it_again(tmp_path, flag):
    flag(False)
    db = HistoryDB(tmp_path / "h.db")
    gap_story(db)
    db.close()
    auctions, sales = rows(tmp_path / "h.db")
    one = auctions[0]
    assert one[4] == ts(1)                          # ended at the gap, never again
    assert one[5] == "sold" and one[3] > 5          # 5 phantom + 2 partial: sold > listed
    assert one[7] == ts(3)                          # seen again after its end
    assert sum(s[3] for s in sales if s[1] == 2589) == 5   # the phantom hourly sale stays


def test_with_the_flag_the_auction_has_one_lifecycle(tmp_path, flag):
    flag(True)
    db = HistoryDB(tmp_path / "h.db")
    gap_story(db)
    inv = lifecycle.invariants(db.conn, "eu")
    ev = db.conn.execute("SELECT kind, evidence FROM auction_reopenings").fetchall()
    db.close()
    auctions, sales = rows(tmp_path / "h.db")
    one = auctions[0]
    assert one[4] == ts(4) and one[5] == "sold"     # its real end
    assert one[3] == 5                              # 2 partial + 3 at the end
    by_hour = {s[2]: s[3] for s in sales if s[1] == 2589}
    assert hour(1) not in by_hour                   # taken back
    assert by_hour == {hour(2): 2, hour(4): 3}      # noticed in the hour that saw them
    assert inv == ZERO and ev == [("prevented", "exact")]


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


def test_the_flag_off_is_deterministic_and_writes_no_record(tmp_path, flag):
    """Old-versus-new equivalence is tests/test_flag_off_equivalence.py."""
    paths = []
    for name in ("a", "b"):
        flag(False)
        db = HistoryDB(tmp_path / f"{name}.db")
        gap_story(db)
        db.close()
        paths.append(rows(tmp_path / f"{name}.db"))
    assert paths[0] == paths[1]
    c = sqlite3.connect(tmp_path / "a.db")
    assert c.execute("SELECT COUNT(*) FROM auction_reopenings").fetchone()[0] == 0
    c.close()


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
    gap_story(db, picture=[
        [a(1, 2589, 5, "LONG", unit_price=100), FILL[0]],
        [FILL[1]],
        [a(1, 2589, 5, "LONG", unit_price=100), FILL[2]],
        [FILL[3]],
        [a(1, 2589, 4, "LONG", unit_price=100), FILL[4]],
        [FILL[5]],
    ])
    n = db.conn.execute("SELECT COUNT(*) FROM auction_reopenings WHERE kind='prevented'"
                        ).fetchone()[0]
    inv = lifecycle.invariants(db.conn, "eu")
    db.close()
    one = [r for r in rows(tmp_path / "h.db")[0] if r[1] == 1][0]
    assert n == 2 and one[4] == ts(5) and one[3] == 5
    assert inv["ended_then_seen_again"] == 0 and inv["sold_more_than_listed"] == 0


def test_prevention_leaves_a_row_already_seen_again_to_the_historical_repair(tmp_path, flag):
    flag(False)
    db = HistoryDB(tmp_path / "h.db")
    gap_story(db, picture=[[a(1, 2589, 5, "LONG", unit_price=100), FILL[0]], [FILL[1]],
                           [a(1, 2589, 4, "LONG", unit_price=100), FILL[2]]])
    flag(True)                       # turned on after the old code saw it again
    assert db.record("eu", HOUSE, [a(1, 2589, 3, "LONG", unit_price=100), FILL[3]], t(3), "x")
    rec = db.conn.execute("SELECT kind, evidence FROM auction_reopenings").fetchall()
    one = db.conn.execute("SELECT ended_at, sold_quantity FROM auctions WHERE auction_id=1"
                          ).fetchone()
    db.close()
    assert rec == [("skipped", "unrecoverable:seen_again_before_prevention")]
    assert one == (ts(1), 7)          # the old code's row: 5 + 1 + 1


# -- identity (P0-57) -------------------------------------------------------------------------
def test_a_relisted_id_with_another_identity_is_never_merged(tmp_path, flag):
    flag(True)
    db = HistoryDB(tmp_path / "h.db")
    gap_story(db, picture=[
        [a(1, 2589, 5, "LONG", unit_price=100), FILL[0]],
        [FILL[1]],
        [a(1, 4306, 5, "LONG", unit_price=100), FILL[2]],     # same id, another item
        [a(1, 4306, 5, "LONG", unit_price=100), FILL[3]],     # the same observation
        [a(1, 4306, 4, "LONG", unit_price=100), FILL[4]],     # bought from: another one
    ])
    recs = db.conn.execute("SELECT kind, evidence, at, seen_last FROM auction_reopenings"
                           " ORDER BY id").fetchall()
    inv = lifecycle.invariants(db.conn, "eu")
    db.close()
    one = [r for r in rows(tmp_path / "h.db")[0] if r[1] == 1][0]
    assert recs == [("identity_conflict", "item", ts(2), ts(3)),     # one episode, 2 pictures
                    ("identity_conflict", "item", ts(4), ts(4))]     # never collapsed
    assert one[4] == ts(1) and one[7] == ts(0)        # the first lifecycle is left alone
    assert inv["identity_conflicts"] == 1 and inv["identity_conflict_episodes"] == 2
    assert inv["ended_then_seen_again"] == 0


def test_a_gap_starts_a_new_conflict_episode(tmp_path, flag):
    flag(True)
    db = HistoryDB(tmp_path / "h.db")
    gap_story(db, picture=[
        [a(1, 2589, 5, "LONG", unit_price=100), FILL[0]], [FILL[1]],
        [a(1, 4306, 5, "LONG", unit_price=100), FILL[2]], [FILL[3]],
        [a(1, 4306, 5, "LONG", unit_price=100), FILL[4]]])
    n = db.conn.execute("SELECT COUNT(*) FROM auction_reopenings").fetchone()[0]
    db.close()
    assert n == 2


def test_more_units_than_last_seen_is_not_the_same_auction(tmp_path, flag):
    flag(True)
    db = HistoryDB(tmp_path / "h.db")
    gap_story(db, picture=[[a(1, 2589, 5, "LONG", unit_price=100), FILL[0]], [FILL[1]],
                           [a(1, 2589, 9, "LONG", unit_price=100), FILL[2]]])
    assert db.conn.execute("SELECT kind, evidence FROM auction_reopenings").fetchall() == \
        [("identity_conflict", "more_units")]
    db.close()


def test_the_same_id_with_another_variant_is_a_conflict(tmp_path, flag):
    flag(True)
    db = HistoryDB(tmp_path / "h.db")
    gap_story(db, picture=[[v(1, 7529, 1, "LONG", 100, [6]), FILL[0]], [FILL[1]],
                           [v(1, 7529, 1, "LONG", 100, [7]), FILL[2]]])
    assert db.conn.execute("SELECT kind, evidence FROM auction_reopenings").fetchall() == \
        [("identity_conflict", "variant")]
    db.close()


def test_a_compatible_observation_after_a_conflict_is_not_reopened(tmp_path, flag):
    flag(True)
    db = HistoryDB(tmp_path / "h.db")
    gap_story(db, picture=[
        [a(1, 2589, 5, "LONG", unit_price=100), FILL[0]], [FILL[1]],
        [a(1, 4306, 5, "LONG", unit_price=100), FILL[2]], [FILL[3]],
        [a(1, 2589, 5, "LONG", unit_price=100), FILL[4]]])      # looks like the first again
    recs = db.conn.execute("SELECT kind, evidence FROM auction_reopenings ORDER BY id"
                           ).fetchall()
    one = db.conn.execute("SELECT ended_at FROM auctions WHERE auction_id=1").fetchone()[0]
    db.close()
    assert recs == [("identity_conflict", "item"),
                    ("identity_conflict", "compatible_after_conflict")]
    assert one == ts(1)


def test_the_repair_never_touches_a_known_identity_conflict(tmp_path, flag):
    flag(True)
    db = HistoryDB(tmp_path / "h.db")
    gap_story(db, picture=[[a(1, 2589, 5, "LONG", unit_price=100), FILL[0]], [FILL[1]],
                           [a(1, 4306, 5, "LONG", unit_price=100), FILL[2]]])
    flag(False)                      # the old code then merges a compatible sighting
    assert db.record("eu", HOUSE, [a(1, 2589, 4, "LONG", unit_price=100), FILL[3]], t(3), "x")
    before = full(db.conn)
    r = repair(db)
    inv = lifecycle.invariants(db.conn, "eu")
    after = full(db.conn)
    db.close()
    assert r["rows"] == 0 and r["evidence"] == {"unrecoverable:identity_conflict": 1}
    assert after == before and inv["kept_identity_conflict"] == 1


# -- historical repair (P0-56) ----------------------------------------------------------------
def test_first_end_separates_exact_estimated_and_unrecoverable():
    def row(outcome, start, sold, qty, seen_after=True):
        return {"outcome": outcome, "start_quantity": start, "sold_quantity": sold,
                "quantity": qty, "ended_at": 100, "last_seen": 200 if seen_after else 50}
    assert lifecycle.first_end(row("sold", 10, 10, 6)) == ("sold", 6, 0, "exact")
    assert lifecycle.first_end(row("sold", 10, 12, 4)) == ("sold", 6, 2, "estimated")
    assert lifecycle.first_end(row("sold", 10, 9, 6)) == "units_inconsistent"
    assert lifecycle.first_end(row("expired", 5, 0, 5)) == ("expired", 5, 0, "exact")
    assert lifecycle.first_end(row("unknown", 10, 4, 6)) == "units_at_first_end_unknown"
    assert lifecycle.first_end(row("unknown", 10, 4, 6, seen_after=False)) == \
        ("unknown", 6, 0, "exact")                 # not seen since its end: its units


def test_historical_repair_and_immediate_restore_round_trip(tmp_path, flag):
    flag(False)
    db = HistoryDB(tmp_path / "h.db")
    gap_story(db)
    old = full(db.conn)
    r = repair(db)
    assert r["rows"] == 1 and r["new_labels"] == {"sold": 1}
    assert r["evidence"] == {"estimated": 1}        # 2 units bought at an unknown hour
    assert r["units_removed_gross"] == {"sold": 5, "unknown": 0, "expired": 0}
    assert r["units_added"]["sold_after_first_end"] == 2
    assert r["units_added"]["sold_at_new_end"] == 3 and r["net_sold_units"] == 0
    fixed = rows(tmp_path / "h.db")
    one = fixed[0][0]
    assert one[4] == ts(4) and one[3] == 5 and one[6] == "-"     # cancellation unchecked
    assert sum(s[3] for s in fixed[1] if s[1] == 2589) == 5
    assert lifecycle.invariants(db.conn, "eu") == ZERO
    assert repair(db, 11)["rows"] == 0                               # idempotent
    out = restore(db, r["batch"])
    assert out == {"batch": r["batch"], "restored": 1, "refused": 0}
    assert full(db.conn) == old                                      # exactly as before
    assert restore(db, r["batch"], 21)["refused"]                    # once only
    db.close()


def test_repair_matches_prevention(tmp_path, flag):
    flag(True)
    db = HistoryDB(tmp_path / "p.db")
    gap_story(db)
    db.close()
    flag(False)
    db = HistoryDB(tmp_path / "r.db")
    gap_story(db)
    repair(db)
    db.close()
    p, r = rows(tmp_path / "p.db"), rows(tmp_path / "r.db")
    assert [x[:6] for x in p[0]] == [x[:6] for x in r[0]]
    assert sum(s[3] for s in p[1]) == sum(s[3] for s in r[1])
    # the hour of the 2 units bought while listed again: noticed vs imputed
    assert {s[2]: s[3] for s in p[1] if s[1] == 2589} == {hour(2): 2, hour(4): 3}
    assert {s[2]: s[3] for s in r[1] if s[1] == 2589} == {hour(4): 5}


def test_the_untimed_variant_leaves_later_purchases_out_of_hourly_sales(tmp_path, flag):
    flag(False)
    db = HistoryDB(tmp_path / "h.db")
    gap_story(db)
    r = repair(db, during_hour="none")
    sold = sold_units(db.conn)
    db.close()
    assert r["units_added"]["sold_after_first_end"] == 0 and sold == 3


def test_a_repair_with_no_later_picture_leaves_it_listed(tmp_path, flag):
    flag(False)
    db = HistoryDB(tmp_path / "h.db")
    gap_story(db, picture=[[a(1, 2589, 5, "LONG", unit_price=100)], [],
                           [a(1, 2589, 5, "LONG", unit_price=100)]])
    r = repair(db)
    one = rows(tmp_path / "h.db")[0][0]
    db.close()
    assert r["new_labels"] == {"still listed": 1} and r["evidence"] == {"exact": 1}
    assert one[4] is None and one[3] == 0


def unknown_story(db, bought=True):
    """Auction 1 (MEDIUM, 5 units) vanishes at +1 h: 'unknown'. Listed again
    at +2 h, with 4 units when bought from: the units at its end are then
    anywhere in 4..5."""
    gap_story(db, picture=[
        [a(1, 2589, 5, "MEDIUM", unit_price=100), FILL[0]], [FILL[1]],
        [a(1, 2589, 4 if bought else 5, "MEDIUM", unit_price=100), FILL[2]], [FILL[3]]])


def test_an_unknown_end_followed_by_purchases_is_not_repaired(tmp_path, flag):
    flag(False)
    db = HistoryDB(tmp_path / "h.db")
    unknown_story(db)
    before = full(db.conn)
    r = repair(db)
    again = repair(db, 11)
    kept = db.conn.execute("SELECT kind, evidence FROM auction_reopenings").fetchall()
    inv = lifecycle.invariants(db.conn, "eu")
    assert full(db.conn) == before                       # hourly evidence preserved
    db.close()
    assert r["rows"] == 0 and r["evidence"] == {"unrecoverable:units_at_first_end_unknown": 1}
    assert again["skipped_already_recorded"] == 1 and len(kept) == 1   # recorded once
    assert inv["kept_not_repairable"] == 1 and inv["ended_then_seen_again"] == 0


def test_an_unknown_end_never_bought_from_is_exact(tmp_path, flag):
    flag(False)
    db = HistoryDB(tmp_path / "h.db")
    unknown_story(db, bought=False)
    r = repair(db)
    hourly = db.conn.execute("SELECT hour, unknown FROM sales_hourly WHERE item_id=2589"
                             " AND unknown > 0").fetchall()
    db.close()
    assert r["evidence"] == {"exact": 1} and r["new_labels"] == {"unknown": 1}
    assert r["units_removed_gross"]["unknown"] == 5
    assert hourly == [(hour(3), 5)]               # moved from the first end to the new one


def test_a_missing_or_short_hourly_row_is_never_taken_below_zero(tmp_path, flag):
    flag(False)
    db = HistoryDB(tmp_path / "h.db")
    gap_story(db)
    with write_tx(db.conn):
        db.conn.execute("UPDATE sales_hourly SET sold = 2 WHERE item_id = 2589 AND hour = ?",
                        (hour(1),))
    before = full(db.conn)
    r = repair(db)
    neg = lifecycle.invariants(db.conn, "eu")["negative_hourly_sales"]
    assert full(db.conn) == before
    db.close()
    assert r["evidence"] == {"unrecoverable:hourly_evidence_missing": 1} and neg == 0


def test_sales_delta_refuses_a_negative_row(tmp_path):
    db = HistoryDB(tmp_path / "h.db")
    with pytest.raises(lifecycle.NegativeHourly):
        with write_tx(db.conn):
            lifecycle._sales_delta(db.conn, "eu", 1, 2, 3600, "sold", -1, 0)
    assert db.conn.execute("SELECT COUNT(*) FROM sales_hourly").fetchone()[0] == 0
    db.close()


def test_a_repair_that_fails_half_way_changes_nothing(tmp_path, flag, monkeypatch):
    flag(False)
    db = HistoryDB(tmp_path / "h.db")
    gap_story(db, picture=[
        [a(1, 2589, 5, "LONG", unit_price=100), a(4, 2589, 2, "LONG", unit_price=90), FILL[0]],
        [FILL[1]],
        [a(1, 2589, 5, "LONG", unit_price=100), a(4, 2589, 2, "LONG", unit_price=90), FILL[2]],
        [FILL[3]]])
    before = full(db.conn)
    real, calls = lifecycle._sales_delta, []

    def failing(*args):
        calls.append(1)
        if len(calls) == 3:
            raise RuntimeError("power cut")
        return real(*args)
    monkeypatch.setattr(lifecycle, "_sales_delta", failing)
    with pytest.raises(RuntimeError):
        repair(db)
    assert full(db.conn) == before
    assert db.conn.execute("SELECT COUNT(*) FROM auction_reopenings").fetchone()[0] == 0
    db.close()


# -- restore (P0-54) --------------------------------------------------------------------------
def test_a_prevention_record_is_never_restored(tmp_path, flag):
    flag(True)
    db = HistoryDB(tmp_path / "h.db")
    gap_story(db, picture=[[a(1, 2589, 5, "LONG", unit_price=100), FILL[0]], [FILL[1]],
                           [a(1, 2589, 5, "LONG", unit_price=100), FILL[2]]])
    batch = db.conn.execute("SELECT batch FROM auction_reopenings").fetchone()[0]
    before = full(db.conn)
    out = restore(db, batch)
    assert full(db.conn) == before
    db.close()
    assert out["restored"] == 0 and out["reasons"] == [lifecycle.PREVENTION_NOT_RESTORABLE]


def test_the_reviewers_case_never_leaves_ten_units_sold(tmp_path, flag):
    """Sold 5, re-opened (-5), 2 bought, ended with 3: restore must not
    put the 5 back on top of the 2 + 3."""
    for on in (True, False):
        flag(on)
        db = HistoryDB(tmp_path / f"{on}.db")
        gap_story(db, picture=[[a(1, 2589, 5, "LONG", unit_price=100), FILL[0]], [FILL[1]],
                               [a(1, 2589, 5, "LONG", unit_price=100), FILL[2]]])
        batch = repair(db)["batch"] if not on else \
            db.conn.execute("SELECT batch FROM auction_reopenings").fetchone()[0]
        flag(on)
        assert db.record("eu", HOUSE, [a(1, 2589, 3, "LONG", unit_price=100), FILL[3]], t(3),
                         "b")                                          # 2 bought
        assert db.record("eu", HOUSE, [FILL[4]], t(4), "e")           # ended with 3
        assert sold_units(db.conn) == 5
        out = restore(db, batch)
        assert out["restored"] == 0 and out["refused"]
        assert sold_units(db.conn) == 5                               # never 10
        db.close()


def test_restore_after_a_later_ending_is_refused(tmp_path, flag):
    flag(False)
    db = HistoryDB(tmp_path / "h.db")
    gap_story(db, picture=[[a(1, 2589, 5, "LONG", unit_price=100), FILL[0]], [FILL[1]],
                           [a(1, 2589, 5, "LONG", unit_price=100), FILL[2]]])
    batch = repair(db)["batch"]                                        # still listed
    assert db.record("eu", HOUSE, [FILL[3]], t(3), "end")             # then it ends
    before = full(db.conn)
    out = restore(db, batch)
    assert full(db.conn) == before
    db.close()
    assert out["reasons"] == [f"{HOUSE.id}/1: changed since the repair"]


def test_restore_after_unrelated_ingestion_is_exact(tmp_path, flag):
    """The repaired rows are unchanged: the result is the database without
    the repair plus the same later pictures."""
    flag(False)
    later = [[a(2, 2589, 1, "VERY_LONG", unit_price=150), FILL[6]], [FILL[7]]]
    plain = HistoryDB(tmp_path / "plain.db")
    gap_story(plain)
    gap_story(plain, picture=later, start=5)
    db = HistoryDB(tmp_path / "h.db")
    gap_story(db)
    batch = repair(db)["batch"]
    gap_story(db, picture=later, start=5)
    out = restore(db, batch)
    assert out["restored"] == 1
    assert full(db.conn) == full(plain.conn)
    db.close()
    plain.close()


def test_restore_after_several_repairs_goes_newest_first(tmp_path, flag):
    flag(False)
    db = HistoryDB(tmp_path / "h.db")
    gap_story(db, picture=[[a(1, 2589, 5, "LONG", unit_price=100), FILL[0]], [FILL[1]],
                           [a(1, 2589, 5, "LONG", unit_price=100), FILL[2]]])
    first = repair(db)["batch"]                                        # still listed
    gap_story(db, picture=[[FILL[3]], [a(1, 2589, 5, "LONG", unit_price=100), FILL[4]],
                           [FILL[5]]], start=3)                        # missed, seen, gone
    second = repair(db, 11)["batch"]
    assert restore(db, first)["refused"]                              # touched again later
    assert restore(db, second)["restored"] == 1
    assert restore(db, first, 21)["refused"]     # the old code's ingestion came in between
    db.close()


def test_restore_works_with_the_flag_off_and_refuses_a_pruned_row(tmp_path, flag):
    flag(False)
    db = HistoryDB(tmp_path / "h.db")
    gap_story(db)
    batch = repair(db)["batch"]
    flag(False)                                                        # the setting off
    with write_tx(db.conn):
        db.conn.execute("DELETE FROM auctions WHERE auction_id=1")    # retention
    before = full(db.conn)
    out = restore(db, batch)
    assert full(db.conn) == before
    assert out["reasons"] == [f"{HOUSE.id}/1: the row is gone (retention)"]
    db.close()


def test_a_restore_interrupted_half_way_can_be_run_again(tmp_path, flag, monkeypatch):
    flag(False)
    db = HistoryDB(tmp_path / "h.db")
    gap_story(db)
    old = full(db.conn)
    batch = repair(db)["batch"]
    repaired = full(db.conn)
    real, calls = lifecycle._sales_delta, []

    def failing(*args):
        calls.append(1)
        if len(calls) == 2:
            raise RuntimeError("power cut")
        return real(*args)
    monkeypatch.setattr(lifecycle, "_sales_delta", failing)
    with pytest.raises(RuntimeError):
        restore(db, batch)
    assert full(db.conn) == repaired                                   # rolled back
    db.close()
    monkeypatch.setattr(lifecycle, "_sales_delta", real)
    db = HistoryDB(tmp_path / "h.db")                                  # restart
    assert restore(db, batch)["restored"] == 1 and full(db.conn) == old
    db.close()


def test_a_dry_restore_changes_nothing(tmp_path, flag):
    flag(False)
    db = HistoryDB(tmp_path / "h.db")
    gap_story(db)
    batch = repair(db)["batch"]
    before = full(db.conn)
    assert restore(db, batch, dry_run=True)["would_restore"] == 1
    assert full(db.conn) == before
    db.close()


# -- rollups (P0-55) --------------------------------------------------------------------------
def dump_rollups(conn):
    out = {}
    for table in ("kpi_daily", "kpi_hours", "kpi_to_sell"):
        out[table] = [tuple(round(x, 9) if isinstance(x, float) else x for x in r)
                      for r in conn.execute(f"SELECT * FROM {table} ORDER BY 1, 2, 3, 4, 5, 6")]
    return out


def statistics_run(conn):
    """What prepare_kpis does for the rollups (without the other steps)."""
    kpis.redo_reopened_days(conn)
    for region, house in conn.execute("SELECT DISTINCT region, house_id FROM snapshots"
                                      ).fetchall():
        kpis.update_rollups(conn, region, house)


def rebuilt(conn):
    kpis.reset_rollups(conn)
    for region, house in conn.execute("SELECT DISTINCT region, house_id FROM snapshots"
                                      ).fetchall():
        kpis.update_rollups(conn, region, house)
    return dump_rollups(conn)


def test_repair_then_restore_keeps_the_rollups_equal_to_a_full_rebuild(tmp_path, flag):
    flag(False)
    db = HistoryDB(tmp_path / "h.db")
    gap_story(db)
    statistics_run(db.conn)
    batch = repair(db)["batch"]
    statistics_run(db.conn)                       # repair added up, watermark advanced
    assert kpis._meta(db.conn, kpis.REOPEN_KEY) == "1"
    repaired = dump_rollups(db.conn)
    assert repaired == rebuilt(db.conn)
    statistics_run(db.conn)
    restore(db, batch)
    statistics_run(db.conn)                       # the restore is a new record: seen
    assert kpis._meta(db.conn, kpis.REOPEN_KEY) == "2"
    restored = dump_rollups(db.conn)
    assert restored != repaired and restored == rebuilt(db.conn)
    db.close()


def test_prevention_after_an_earlier_statistics_run(tmp_path, flag):
    flag(True)
    db = HistoryDB(tmp_path / "h.db")
    gap_story(db, picture=[[a(1, 2589, 5, "LONG", unit_price=100), FILL[0]], [FILL[1]]])
    statistics_run(db.conn)                       # the first end is added up
    gap_story(db, picture=[[a(1, 2589, 4, "LONG", unit_price=100), FILL[2]], [FILL[3]]],
              start=2)
    statistics_run(db.conn)
    incremental = dump_rollups(db.conn)
    assert incremental == rebuilt(db.conn)
    db.close()


def test_a_crash_before_the_watermark_only_adds_the_days_up_again(tmp_path, flag,
                                                                  monkeypatch):
    flag(False)
    db = HistoryDB(tmp_path / "h.db")
    gap_story(db)
    statistics_run(db.conn)
    repair(db)
    original = history.write_tx

    def crash(conn):
        raise RuntimeError("crash before the watermark")
    monkeypatch.setattr(history, "write_tx", crash)
    with pytest.raises(RuntimeError):
        kpis.redo_reopened_days(db.conn)          # days added up, watermark not moved
    monkeypatch.setattr(history, "write_tx", original)
    assert kpis._meta(db.conn, kpis.REOPEN_KEY) is None
    statistics_run(db.conn)                       # added up again: same sums
    assert dump_rollups(db.conn) == rebuilt(db.conn)
    db.close()


def test_a_day_that_lost_auctions_to_retention_keeps_its_stored_sums(tmp_path, flag):
    flag(False)
    db = HistoryDB(tmp_path / "h.db")
    gap_story(db, picture=[[FILL[0]], [FILL[1]]])                       # the first pictures
    gap_story(db, start=72)                                             # 3 days later
    statistics_run(db.conn)
    with write_tx(db.conn):                       # retention: the ends of +72 h deleted
        db.conn.execute("DELETE FROM auctions WHERE ended_at < ? AND auction_id != 1",
                        (ts(76),))
    assert kpis._complete_from(db.conn, "eu", HOUSE.id) == ts(73) // 86400 + 1
    stored = dump_rollups(db.conn)
    repair(db, 80)
    kpis.redo_reopened_days(db.conn)
    kept = json.loads(kpis._meta(db.conn, kpis.REOPEN_KEPT_KEY))
    assert kept == [["eu", HOUSE.id, ts(73) // 86400]]
    assert dump_rollups(db.conn) == stored        # never rebuilt from the surviving rows
    db.close()


# -- invariants and the command --------------------------------------------------------------
def test_invariants_split_new_violations_from_old_ones(tmp_path, flag):
    flag(False)
    db = HistoryDB(tmp_path / "h.db")
    gap_story(db)
    inv = lifecycle.invariants(db.conn, "eu", since=ts(3))
    db.close()
    assert inv["ended_then_seen_again"] == 1 and inv["sold_more_than_listed"] == 1
    assert inv["new_since"] == {"since": ts(3), "ended_then_seen_again": 0,
                                "sold_more_than_listed": 0, "open_with_outcome": 0}


def test_the_command_needs_a_verified_current_backup(tmp_path, flag, capsys):
    flag(False)
    data = tmp_path / "data"
    data.mkdir()
    db = HistoryDB(data / "history.db")
    gap_story(db)
    db.close()
    path = str(data / "history.db")
    assert lifecycle.main(["repair", path]) == 2                       # no backup given
    folder = tmp_path / "backups"
    folder.mkdir()
    shutil.copyfile(data / "history.db", folder / "history-s1.db")
    assert lifecycle.main(["repair", path, "--backup", str(folder), "s1"]) == 2   # unchecked
    backup.record_check(folder, "s1", "ok", ["main"])
    capsys.readouterr()
    assert lifecycle.main(["repair", path, "--dry-run"]) == 0
    assert json.loads(capsys.readouterr().out)["rows"] == 1
    assert lifecycle.main(["check", path]) == 0
    assert json.loads(capsys.readouterr().out)["ended_then_seen_again"] == 1  # dry: unchanged
    assert lifecycle.main(["repair", path, "--backup", str(folder), "s1"]) == 0
    batch = json.loads(capsys.readouterr().out)["batch"]
    assert lifecycle.main(["restore", path, "--batch", batch, "--dry-run"]) == 0
    assert lifecycle.main(["restore", path, "--batch", batch]) == 0
    assert lifecycle.main(["restore", path, "--batch", batch]) == 2   # already restored
