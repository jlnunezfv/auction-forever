"""PR 7A: point-in-time backtesting (pitbacktest.py).

Two houses of one market (yours and another), hourly API pictures with
their per-item rows, eight of your posts and the API sales around them. The
tests check that decisions read only what was available at the post (strict
and approximate replays), that rebuilding the database as it was at T
changes no decision (truncation invariance, with availability applied
independently), that counterfactual windows ending after now are censored,
that your own sales and other houses never drive a simulated sale, that only
an exact price reuses the observed result, the simulator validation, each
correction alone and together, determinism, evidence revised after now,
attribution cut at now, the extract and its integrity checks, and a golden
file."""

import json
import os
import shutil
import sqlite3
from pathlib import Path

import pytest

from auction_forever import kpisnapshot, pitbacktest
from auction_forever.history import HistoryDB

H = 3600
DAY = 86400
T0 = 1_797_004_800          # a whole hour
NOW = T0 + 30 * H
HOME, OTHER = 114, 115
GOLDEN = Path(__file__).parent / "data" / "pit_golden_results.json"
COMMIT = "test-commit"

# auction id: (house, item, unit price, listed, first, last, ended, outcome, sold, signal, gaps)
AUCTIONS = {
    1: (HOME, 2589, 1000, 50, T0 - 2 * H, T0 + 10 * H, None, None, 0, None, ()),
    2: (HOME, 2589, 1200, 10, T0 - H, T0 + H, T0 + 2 * H, "sold", 10, "", ()),
    # A2-01: "sold" at T0+3h, absent from the pictures at T0+3h and T0+4h, seen again
    3: (HOME, 2589, 1300, 30, T0 - H, T0 + 5 * H, T0 + 3 * H, "sold", 30, "",
        (T0 + 3 * H, T0 + 4 * H)),
    # sold more units than were listed
    4: (HOME, 2589, 1250, 5, T0 - H, T0 + 3 * H, T0 + 4 * H, "sold", 8, "", ()),
    # a "sale" that was really a cancellation
    5: (HOME, 2589, 1500, 40, T0 - H, T0 + H, T0 + 2 * H, "sold", 40, "relist", ()),
    6: (HOME, 2589, 700, 5, T0 + 2 * H, T0 + 6 * H, T0 + 7 * H, "expired", 0, None, ()),
    7: (HOME, 4306, 4800, 1, T0 - 3 * H, T0 + 12 * H, None, None, 0, None, ()),
    # your own Linen post P1 (its sure auction id)
    9001: (HOME, 2589, 1100, 20, T0, T0, T0 + H, "sold", 20, "", ()),
    # another house of the same market: never your executable market
    50: (OTHER, 2589, 1400, 100, T0 - H, T0 + H, T0 + 2 * H, "sold", 100, "", ()),
    # an auction absent from two intermediate pictures (no end recorded)
    3001: (HOME, 3000, 500, 1, T0, T0 + 5 * H, None, None, 0, None, (T0 + 2 * H, T0 + 3 * H)),
    3002: (HOME, 3000, 800, 1, T0, T0 + 10 * H, None, None, 0, None, ()),
    # item 6000: the only sales are yours (sure id; a seller seen in game)
    9100: (HOME, 6000, 100, 3, T0 + 6 * H, T0 + 6 * H, T0 + 7 * H, "sold", 3, "", ()),
    9101: (HOME, 6000, 120, 2, T0 + 5 * H, T0 + 6 * H, T0 + 7 * H, "sold", 2, "", ()),
}


def _present(a, ts):
    first, last, gaps = a[4], a[5], a[10]
    return first <= ts <= last and ts not in gaps


def _auctions(c, auctions):
    for aid, a in auctions.items():
        house, item, price, qty, first, last, ended, outcome, sold, signal, _gaps = a
        c.execute("INSERT INTO auctions (region, house_id, auction_id, item_id, unit_price,"
                  " start_quantity, quantity, sold_quantity, first_seen, last_seen, ended_at,"
                  " outcome, suffix, cancel_signal, p_sold) VALUES"
                  " ('eu', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '', ?, ?)",
                  (house, aid, item, price, qty, 1 if ended else qty, sold, first, last, ended,
                   outcome, signal, 0.5 if outcome else None))


def _snapshots(c, auctions, times):
    """API pictures with their per-item rows, from the auctions present."""
    for house in (HOME, OTHER):
        for ts in times:
            sid = c.execute("INSERT INTO snapshots (region, house_id, taken_at, auctions)"
                            " VALUES ('eu', ?, ?, 0)", (house, ts)).lastrowid
            per: dict = {}
            for a in auctions.values():
                if a[0] == house and _present(a, ts):
                    per.setdefault(a[1], []).append((a[2], a[3]))
            for item, rows in per.items():
                c.execute("INSERT INTO item_snapshots (snapshot_id, item_id, min_price, quantity,"
                          " auctions) VALUES (?, ?, ?, ?, ?)",
                          (sid, item, min(p for p, _q in rows), sum(q for _p, q in rows),
                           len(rows)))


def _post(c, at, item, qty, price, duration, deposit, commodity, lowest=None,
          ah_state="done", aid=None):
    c.execute("INSERT INTO my_posts (region, character, posted_at, item_id, suffix, quantity,"
              " unit_price, duration_h, deposit, market, realm, imported_at, lowest, ah_state,"
              " commodity, ident, auction_id, id_match) VALUES ('eu', 'Tester', ?, ?, '', ?, ?,"
              " ?, ?, 'pve_horde', '', ?, ?, ?, ?, 'n.0', ?, ?)",
              (at, item, qty, price, duration, deposit, at, lowest, ah_state, int(commodity),
               aid, "single" if aid else None))


def _mail(c, key, at, outcome, item, qty, unit=None, cut=None, aid=None):
    gross = unit * qty if unit else None
    c.execute("INSERT INTO my_auction_results (region, character, mail_key, received_at,"
              " outcome, item_id, quantity, unit_price, gross, cut, auction_id, imported_at,"
              " house_id) VALUES ('eu', 'Tester', ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 114)",
              (key, at, outcome, item, qty, unit, gross, cut, aid))


def _picture(c, rec, at):
    """The day's statistics picture of Linen Cloth, published at `at`."""
    c.execute("DELETE FROM item_kpis WHERE item_id = 2589")
    c.execute("INSERT INTO item_kpis (region, scope, item_id, suffix, computed_at, window_hours,"
              " grade, rec_price, demand_24h_p50, p50) VALUES ('eu', 'pve_horde', 2589, '', ?,"
              " 336, 'B', ?, 5.0, ?)", (at - 60, rec, rec))
    assert kpisnapshot.write(c, now=at, run=kpisnapshot.begin_run(at - 60)) == 1


def build(path: Path) -> HistoryDB:
    db = HistoryDB(path / "history.db")
    c = db.conn
    for house, name in ((HOME, "Horde"), (OTHER, "Horde 2")):
        c.execute("INSERT INTO houses (region, house_id, name, faction, server_type) VALUES"
                  " ('eu', ?, ?, 'horde', 'pve')", (house, name))
    c.execute("INSERT INTO meta (key, value) VALUES ('home_houses_eu', '{\"horde\": 114}')")
    _auctions(c, AUCTIONS)
    _snapshots(c, AUCTIONS, [T0 + k * H for k in range(-3, 31)])
    c.execute("INSERT INTO addon_sellers VALUES ('eu', 114, 2, 'Somebody', ?)", (T0,))
    c.execute("INSERT INTO addon_sellers VALUES ('eu', 114, 9101, 'Tester', ?)", (T0,))
    # the app's pictures: one available before the first post, one only after it
    _picture(c, 1150, T0 - DAY)
    _picture(c, 1400, T0 + H)
    # your posts
    _post(c, T0, 2589, 20, 1100, 8, 600, True, lowest=1000, aid=9001)      # P1 sold
    _post(c, T0 + 60, 4306, 1, 5000, 8, 200, False, ah_state="searching")  # P2 expired
    _post(c, T0 + 2 * H, 2592, 5, 900, 8, 50, True, lowest=950)            # P3 cancelled
    _post(c, T0 + 20 * H, 14047, 4, 300, 24, 40, True, lowest=310)         # P4 still listed
    _post(c, NOW - 3 * H, 4000, 5, 200, 8, 30, True, lowest=190)           # P5 sold early
    _post(c, T0 + 5 * H, 5000, 1, 300, 8, 10, False, ah_state="none")      # P6 } overlapping
    _post(c, T0 + 5 * H + 60, 5000, 1, 300, 8, 10, False, ah_state="none")  # P7 } windows
    _post(c, T0 + 6 * H, 6000, 3, 100, 2, 9, True, lowest=90, aid=9100)    # P8 sold
    _mail(c, "a", T0 + H, "sold", 2589, 20, 1100, 1100, aid=9001)
    _mail(c, "b", T0 + 9 * H, "expired", 4306, 1)
    _mail(c, "c", T0 + 3 * H, "cancelled", 2592, 5)
    _mail(c, "d", NOW + H, "sold", 14047, 4, 300, 60)   # after `now`: never read
    _mail(c, "e", NOW - 2 * H, "sold", 4000, 5, 200, 50)
    _mail(c, "f", T0 + 6 * H, "sold", 5000, 1, 300, 15)
    _mail(c, "g", T0 + 7 * H, "sold", 5000, 1, 300, 15)
    _mail(c, "h", T0 + 7 * H, "sold", 6000, 3, 100, 15, aid=9100)
    c.commit()
    return db


@pytest.fixture
def db(tmp_path):
    d = build(tmp_path / "live")
    yield d
    d.close()


def copy_of(tmp_path, db, name) -> HistoryDB:
    """A writable copy of the three database files (the original stays open)."""
    db.conn.commit()
    out = tmp_path / name
    out.mkdir()
    for part in ("history", "stats", "addon"):
        for suffix in ("", "-wal"):
            src = tmp_path / "live" / f"{part}.db{suffix}"
            if src.exists():
                shutil.copy(src, out / src.name)
    return HistoryDB(out / "history.db")


def report(conn, now=NOW):
    return pitbacktest.report(conn, "eu", now, 3, commit=COMMIT)


def rows_by_item(rep, mode="strict"):
    return {r["item_id"]: r for r in rep["results"]["modes"][mode]["rows"]}


def scenario_rows(conn, name, mode="strict"):
    ctx = pitbacktest.Context(conn, "eu", NOW)
    opps, _ = pitbacktest.opportunities(ctx, NOW - 3 * DAY)
    decisions = {o.key: pitbacktest.decide(ctx, o, mode) for o in opps}
    flags = dict(pitbacktest.SCENARIOS)[name]
    return {r["item_id"]: r for r in pitbacktest.replay(ctx, opps, decisions, flags)}


def opp(item, at):
    return pitbacktest.Opportunity(key=f"k{item}{at}", character="Tester", realm="",
                                   market="pve_horde", item_id=item, suffix="", quantity=1,
                                   posted_at=at, duration_h=8, deposit=0, commodity=True,
                                   unit_price=1100, lowest=None, ah_state="none", cut=0.05,
                                   house=HOME, house_source="home_house")


def the_opp(conn, item):
    ctx = pitbacktest.Context(conn, "eu", NOW)
    return ctx, next(x for x in pitbacktest.opportunities(ctx, NOW - 3 * DAY)[0]
                     if x.item_id == item)


# -- P0-23: availability --------------------------------------------------------------------
def test_strict_replay_never_uses_an_api_picture(db):
    rep = report(db.conn)
    res = rep["results"]
    assert res["opportunities"] == {"posts": 8, "incomplete": 1, "cancelled": 1, "used": 6}
    assert res["houses"] == {"home_house": 6}
    strict = rows_by_item(rep)
    # the search on screen was written by the addon at the click: available
    assert strict[2589]["decisions"]["champion"] == {"price": 999, "source": "ingame_search"}
    assert strict[2589]["decisions"]["app_rec"]["price"] == 1150      # not the later 1400
    # no download time is stored: an API picture is never "available" in strict
    assert strict[4306]["decisions"]["champion"] == {"price": None,
                                                     "source": "api_availability_unknown"}
    approx = rows_by_item(rep, "approx:300")
    assert approx[4306]["decisions"]["champion"] == {
        "price": 4799, "source": "api_book", "snapshot": T0 - H,
        "membership": "snapshot_aggregate"}
    sources = rep["results"]["modes"]["approx:0"]["decision_sources"]["champion"]
    assert sources == {"api_book:snapshot_aggregate": 1, "empty_book:snapshot_aggregate": 2,
                       "ingame_search": 3}


def test_picture_taken_before_the_decision_but_downloaded_after_it(db):
    ctx = pitbacktest.Context(db.conn, "eu", NOW)
    o = opp(2589, T0 + 2 * H + 120)       # two minutes after the T0+2h picture
    at = {m: pitbacktest.decide(ctx, o, m)["champion"] for m in pitbacktest.modes()}
    assert at["strict"]["source"] == "api_availability_unknown"
    assert at["approx:0"]["snapshot"] == T0 + 2 * H and at["approx:0"]["price"] == 699
    # available only 5 minutes after it was taken: the T0+1h picture (no auction 6 yet)
    assert at["approx:300"]["snapshot"] == T0 + H and at["approx:300"]["price"] == 999
    assert at["approx:3600"]["snapshot"] == T0 + H


def test_an_auction_absent_from_an_intermediate_picture_is_not_in_its_book(tmp_path, db):
    ctx = pitbacktest.Context(db.conn, "eu", NOW)
    o = opp(3000, T0 + 2 * H + 1800)
    # auction 3001 (500) was missing from the T0+2h picture: only 3002 (800)
    assert pitbacktest.decide(ctx, o, "approx:0")["champion"] == {
        "price": 799, "source": "api_book", "snapshot": T0 + 2 * H,
        "membership": "snapshot_aggregate"}
    # without the picture's own rows the book is rebuilt from sightings (an
    # assumption, reported as such): 3001 wrongly counts
    copy = copy_of(tmp_path, db, "noagg")
    try:
        copy.conn.execute("DELETE FROM item_snapshots WHERE snapshot_id IN (SELECT id FROM"
                          " snapshots WHERE taken_at = ?)", (T0 + 2 * H,))
        copy.conn.commit()
        ctx2 = pitbacktest.Context(copy.conn, "eu", NOW)
        assert pitbacktest.decide(ctx2, o, "approx:0")["champion"] == {
            "price": 499, "source": "api_book", "snapshot": T0 + 2 * H,
            "membership": "reconstructed"}
    finally:
        copy.close()


@pytest.mark.parametrize("cut_at", [T0 + 30 * 60, T0 + 150 * 60, T0 + 20 * H, NOW])
def test_truncation_invariance(tmp_path, db, cut_at):
    """The database rebuilt as it was at T gives the same decisions, in every
    replay mode, for every post made at or before T."""
    copy = copy_of(tmp_path, db, f"cut-{cut_at}")
    try:
        pitbacktest.truncate(copy.conn, cut_at)
        assert copy.conn.execute("SELECT COUNT(*) FROM auctions WHERE ended_at > ?",
                                 (cut_at,)).fetchone()[0] == 0
        for mode in pitbacktest.modes():
            full = pitbacktest.decisions_at(db.conn, "eu", T0 - DAY, cut_at, mode)
            cut = pitbacktest.decisions_at(copy.conn, "eu", T0 - DAY, cut_at, mode)
            assert full and full == cut, mode
    finally:
        copy.close()


@pytest.mark.parametrize("delay", pitbacktest.DELAYS)
def test_availability_applied_by_truncation_matches_the_replay(tmp_path, db, delay):
    """Independent check of availability: for each post, a copy keeps only the
    pictures taken at least `delay` before it (deleted, not filtered); the
    replay on that copy, treating everything left as available, must decide as
    the approximate replay with that delay on the full database."""
    times = sorted({r[0] for r in db.conn.execute("SELECT posted_at FROM my_posts")})
    for i, t in enumerate(times):
        copy = copy_of(tmp_path, db, f"avail-{delay}-{i}")
        try:
            pitbacktest.truncate(copy.conn, t, delay=delay)
            full = pitbacktest.decisions_at(db.conn, "eu", t, t, f"approx:{delay}")
            cut = pitbacktest.decisions_at(copy.conn, "eu", t, t, "approx:0")
            assert full and full == cut, (delay, t)
        finally:
            copy.close()


def test_the_invariance_test_catches_a_leak(tmp_path, db, monkeypatch):
    """Negative control: a policy that reads the newest picture whatever its
    publish time is caught by the truncation test."""
    from auction_forever import kpisnapshot as ks
    real = ks.known_at
    monkeypatch.setattr(ks, "known_at", lambda conn, r, s, i, as_of, suffix="":
                        real(conn, r, s, i, NOW * 2, suffix))
    copy = copy_of(tmp_path, db, "leaky")
    try:
        pitbacktest.truncate(copy.conn, T0 + 30 * 60)
        assert pitbacktest.decisions_at(db.conn, "eu", T0 - DAY, T0 + 30 * 60, "strict") != \
            pitbacktest.decisions_at(copy.conn, "eu", T0 - DAY, T0 + 30 * 60, "strict")
    finally:
        copy.close()


def test_future_fields_change_no_decision(tmp_path, db):
    """Leakage: what is learnt only later (end, outcome, units left, p_sold,
    cancel signals) is rewritten to nonsense; no decision moves."""
    copy = copy_of(tmp_path, db, "scrambled")
    try:
        copy.conn.execute("UPDATE auctions SET ended_at = first_seen + 7, outcome = 'unknown',"
                          " quantity = 1, p_sold = 0.01, sold_quantity = 999,"
                          " cancel_signal = 'undercut'")
        copy.conn.commit()
        for mode in pitbacktest.modes():
            assert pitbacktest.decisions_at(db.conn, "eu", T0 - DAY, NOW, mode) == \
                pitbacktest.decisions_at(copy.conn, "eu", T0 - DAY, NOW, mode)
    finally:
        copy.close()


# -- P0-24: evaluation horizon ---------------------------------------------------------------
def test_a_window_ending_after_now_is_censored_not_unsold(db):
    rep = report(db.conn)
    early = rows_by_item(rep)[4000]
    # sold in the game an hour after the post; the champion's window is not over
    assert early["observed"]["sold"] == 5
    assert early["outcomes"]["observed"]["evidence"] == "observed"
    assert early["outcomes"]["champion"] == {"evidence": "censored",
                                             "reason": "listing time ends after now"}
    assert early["inferred"] == {"state": "censored"}
    s = rep["results"]["modes"]["strict"]["scenarios"]["S0"]["summary"]
    assert s["by_policy"]["champion"]["censored"]["n"] == 1
    assert s["simulator_validation"]["states"]["censored"] == 1


def test_data_after_now_changes_no_completed_result(db):
    before = report(db.conn)
    c = db.conn
    later = {4001: (HOME, 4000, 1000, 50, NOW - H, NOW, NOW + H, "sold", 50, "", ()),
             4002: (HOME, 2589, 2000, 90, NOW + H, NOW + 2 * H, NOW + 3 * H, "sold", 90, "",
                    ())}
    _auctions(c, later)
    _snapshots(c, later, [NOW + k * H for k in range(1, 6)])
    _mail(c, "z", NOW + 2 * H, "sold", 2589, 20, 1100, 1100)
    _picture(c, 900, NOW + H)
    c.commit()
    after = report(db.conn)
    for part in ("modes", "opportunities", "sale_units", "a2_01_in_window"):
        assert after["results"][part] == before["results"][part], part
    assert after["header"]["database"]["snapshots_after_now"] == 10


# -- P0-25: own sales and the executable market ----------------------------------------------
def test_only_your_own_sales_never_make_a_simulated_sale(db):
    own = rows_by_item(report(db.conn))[6000]
    # the only sales of the window are your own (sure id 9100, seller Tester on 9101)
    assert own["outcomes"]["champion"] == {"evidence": "simulated", "sold": 0, "net": -9.0}
    assert own["inferred"]["sold"] == 0
    ctx, o = the_opp(db.conn, 6000)
    assert [r[-1] for r in pitbacktest.raw_sales(ctx, o)] == ["own", "own"]


def test_sales_in_another_house_never_count(db):
    rep = report(db.conn)
    # windows of P1 and P8; house 115's 100 units are not there
    assert rep["results"]["sale_units"]["S0"] == {"own": 25, "external": 10, "unknown": 38,
                                                  "windows": 2}
    # with both corrections, 15 units of others above 999 < 20: unsold, even
    # though house 115 sold 100 units at 1400 in the window
    assert scenario_rows(db.conn, "S3")[2589]["outcomes"]["champion"]["sold"] == 0


def test_the_house_must_be_known(tmp_path, db):
    copy = copy_of(tmp_path, db, "nohome")
    try:
        copy.conn.execute("DELETE FROM meta WHERE key = 'home_houses_eu'")
        copy.conn.commit()
        rep = report(copy.conn)
        assert rep["results"]["houses"] == {"unknown": 6}
        approx = rows_by_item(rep, "approx:0")
        assert approx[2589]["outcomes"]["app_rec"] == {"evidence": "not_simulated",
                                                       "reason": "house_unknown"}
        assert approx[4306]["decisions"]["champion"]["source"] == "house_unknown"
    finally:
        copy.close()


# -- P1-26: exact observed evidence ----------------------------------------------------------
def test_one_copper_is_another_action(db):
    ctx, o = the_opp(db.conn, 2589)
    assert pitbacktest.outcome(ctx, o, 1100, ())["evidence"] == "observed"
    assert pitbacktest.outcome(ctx, o, 1101, ())["evidence"] == "simulated"
    assert pitbacktest.outcome(ctx, o, 1099, ())["evidence"] == "simulated"


def test_how_each_observed_result_was_tied_to_its_post(db):
    rep = report(db.conn)
    by = rows_by_item(rep)
    assert by[2589]["observed"]["method"] == "confirmed"     # same auction id on the mail
    assert by[6000]["observed"]["method"] == "confirmed"
    assert by[4306]["observed"]["method"] == "unique"        # no other post could take it
    assert by[4000]["observed"]["method"] == "unique"
    assert by[5000]["observed"]["method"] == "heuristic"     # two overlapping posts
    s = rep["results"]["modes"]["strict"]["scenarios"]["S0"]["summary"]
    assert set(s["by_policy"]["observed"]) == {"observed:confirmed", "observed:unique",
                                               "observed:heuristic"}
    assert s["by_policy"]["observed"]["observed:heuristic"]["n"] == 2


def test_the_baseline_reproduces_the_apps_selling_results(db):
    """A regression test (same pairing algorithm), not L1 validation."""
    check = report(db.conn)["results"]["regression_check"]
    assert check["posts"] == check["same"] == 6 and check["differ"] == []
    assert check["net_app"] == check["net_replay"]
    assert "not independent" in check["kind"]


# -- P1-27: simulator validation and directions -----------------------------------------------
def test_simulator_validation_and_directional_labels(db):
    s = report(db.conn)["results"]["modes"]["strict"]["scenarios"]["S0"]["summary"]
    v = s["simulator_validation"]
    assert v["n"] == 2 and v["commodity_opportunities"] == 3
    assert v["confusion"] == {"tp": 1, "fp": 0, "fn": 1, "tn": 0}
    assert (v["accuracy"], v["precision"], v["recall"], v["specificity"]) == \
        (0.5, 1.0, 0.5, None)
    assert v["majority_baseline"] == 1.0
    assert v["sold_units_mae"] == 1.5
    assert v["states"] == {"censored": 1, "checked": 2, "gear": 3}
    pair = s["pairs"]["observed_vs_champion"]
    assert pair["observed_minus_champion"]["definition"] == \
        "observed minus champion, copper per opportunity"
    assert "sampling uncertainty only" in pair["simulator_uncertainty"]["note"]


# -- P1-28: corrections alone and together ----------------------------------------------------
def test_each_correction_alone_and_both(db):
    sold = {name: scenario_rows(db.conn, name)[2589]["outcomes"]["champion"]["sold"]
            for name, _f in pitbacktest.SCENARIOS}
    # others' units above 999 (yours left out): S0 10+30+8, S1 10+8, S2 10+30+5, S3 10+5
    assert sold == {"S0": 20, "S1": 0, "S2": 20, "S3": 0}
    rep = report(db.conn)
    corr = rep["results"]["modes"]["strict"]["corrections"]
    assert corr["S1 vs S0"]["outcomes_changed"] == {"observed": 0, "champion": 1, "app_rec": 1}
    assert corr["S2 vs S0"]["outcomes_changed"] == {"observed": 0, "champion": 0, "app_rec": 0}
    assert corr["S3 vs S0"]["inferred_changed"] == 1
    units = rep["results"]["sale_units"]
    assert units["S1"]["unknown"] == units["S0"]["unknown"] - 30
    assert units["S2"]["unknown"] == units["S0"]["unknown"] - 3
    assert rep["results"]["a2_01_in_window"] == {"reappeared": 1, "as_sold": 1,
                                                 "sold_over_listed": 0}


# -- reproducibility and traceability ----------------------------------------------------------
def test_same_inputs_same_bytes(tmp_path, db):
    first = report(db.conn)
    assert pitbacktest.canonical(first) == pitbacktest.canonical(report(db.conn))
    copy = copy_of(tmp_path, db, "copy")
    try:
        other = report(copy.conn)
    finally:
        copy.close()
    assert other["results_sha256"] == first["results_sha256"]
    assert other["header"]["database"] == first["header"]["database"]
    head = first["header"]
    assert (head["now"], head["days"], head["code"]["commit"]) == (NOW, 3, COMMIT)
    assert set(head["code"]["files_sha256"]) == set(pitbacktest.CODE_FILES)
    assert head["settings"]["observed_match"] == "exact unit price"
    assert head["source_kind"] == {"kind": "full_backup"}
    tables = head["database"]["tables"]
    assert tables["auctions"]["rows"] == 11 and tables["kpi_snapshots"]["rows"] == 2
    assert len(head["database"]["inputs_sha256"]) == 64


def test_any_input_row_changes_the_fingerprint(tmp_path, db):
    first = report(db.conn)["header"]["database"]
    copy = copy_of(tmp_path, db, "touched")
    try:
        copy.conn.execute("UPDATE item_snapshots SET median_price = 1 WHERE item_id = 2589")
        copy.conn.commit()
        second = report(copy.conn)["header"]["database"]
    finally:
        copy.close()
    assert second["tables"]["item_snapshots"] != first["tables"]["item_snapshots"]
    assert second["inputs_sha256"] != first["inputs_sha256"]


def _normalised(results):
    """The golden file is independent of the settings hash inside run ids."""
    text = pitbacktest.canonical(results)
    runs = {r["decisions"]["app_rec"].get("run_id")
            for m in results["modes"].values() for r in m["rows"]} - {None}
    for run in runs:
        text = text.replace(run, "<run>")
    return json.loads(text)


def test_golden_file(db):
    got = _normalised(report(db.conn)["results"])
    if os.environ.get("AF_UPDATE_GOLDEN"):
        GOLDEN.parent.mkdir(exist_ok=True)
        GOLDEN.write_text(json.dumps(got, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    assert got == json.loads(GOLDEN.read_text(encoding="utf-8"))


def _backup(tmp_path, db):
    db.conn.commit()
    db.close()
    folder = tmp_path / "backups"
    folder.mkdir()
    for part in ("history", "stats", "addon"):
        assert not (tmp_path / "live" / f"{part}.db-wal").exists()
        shutil.copy(tmp_path / "live" / f"{part}.db", folder / f"{part}-x.db")
    return folder


def test_command_line_on_a_backup_never_writes(tmp_path, db, capsys, monkeypatch):
    folder = _backup(tmp_path, db)
    before = {p.name: p.read_bytes() for p in folder.iterdir()}
    out = tmp_path / "report.json"
    monkeypatch.setenv("AF_CODE_COMMIT", COMMIT)
    args = [str(folder), "x", "--now", str(NOW), "--days", "3"]
    assert pitbacktest.main(args + ["--out", str(out)]) == 0
    rep = json.loads(out.read_text(encoding="utf-8"))
    assert capsys.readouterr().out.strip() == rep["results_sha256"]
    assert rep["header"]["source"] == "backup x"
    assert rep["header"]["code"]["commit"] == COMMIT
    assert rep["header"]["backup_settings_sha256"] is None
    # never into the backup folder, never over a database file
    assert pitbacktest.main(args + ["--out", str(folder / "history-x.db")]) == 2
    assert pitbacktest.main(args + ["--out", str(folder / "report.json")]) == 2
    assert pitbacktest.main(args + ["--out", str(tmp_path / "x.db")]) == 2
    assert pitbacktest.main(args + ["--extract-to", str(folder)]) == 2
    assert {p.name: p.read_bytes() for p in folder.iterdir()} == before


def test_an_extract_gives_the_same_results_as_the_backup(tmp_path, db, monkeypatch):
    folder = _backup(tmp_path, db)
    monkeypatch.setenv("AF_CODE_COMMIT", COMMIT)
    args = [str(folder), "x", "--now", str(NOW), "--days", "3"]
    ext = tmp_path / "extract"
    assert pitbacktest.main(args + ["--extract-to", str(ext), "--budget", "0"]) == 3
    assert pitbacktest.main(args + ["--extract-to", str(ext)]) == 0
    full = pitbacktest.open_backup(folder, "x")
    part = pitbacktest.open_backup(ext, pitbacktest.EXTRACT_STAMP)
    try:
        a, b = report(full), report(part)
    finally:
        full.close()
        part.close()
    assert a["results_sha256"] == b["results_sha256"]
    assert a["header"]["database"]["inputs_sha256"] == b["header"]["database"]["inputs_sha256"]
    assert b["header"]["source_kind"]["kind"] == "extract"
    assert b["header"]["source_kind"]["source"] == "backup x"


# -- P0-24b: evidence vintage and attribution cut at now --------------------------------------
def test_an_auction_updated_or_reappearing_after_now_moves_no_decision(tmp_path, db):
    """Auction 2 (in P1's window) is seen again after now with fewer units
    sold: a revision of the label the backup holds. Decisions are identical
    in every mode; the revision is counted as evidence vintage and may move
    only retrospective outcome evidence."""
    before = report(db.conn)
    copy = copy_of(tmp_path, db, "revised")
    try:
        c = copy.conn
        c.execute("UPDATE auctions SET last_seen = ?, sold_quantity = 7 WHERE auction_id = 2",
                  (NOW + 2 * H,))
        later = {2: (HOME, 2589, 1200, 10, NOW + H, NOW + 2 * H, None, None, 0, None, ())}
        _snapshots(c, later, [NOW + H, NOW + 2 * H])
        c.commit()
        after = report(c)
        for mode in pitbacktest.modes():
            assert pitbacktest.decisions_at(db.conn, "eu", T0 - DAY, NOW, mode) == \
                pitbacktest.decisions_at(c, "eu", T0 - DAY, NOW, mode)
            for a, b in zip(before["results"]["modes"][mode]["rows"],
                            after["results"]["modes"][mode]["rows"]):
                assert a["decisions"] == b["decisions"]
        assert before["results"]["evidence_vintage"]["last_seen_after_now"] == 0
        vintage = after["results"]["evidence_vintage"]
        assert vintage["last_seen_after_now"] == 1
        assert vintage["units_last_seen_after_now"] == 7
        assert vintage["window_units"] == before["results"]["evidence_vintage"]["window_units"] - 3
        assert "not an exact as-of-now" in after["header"]["integrity"]["evidence_vintage"]
    finally:
        copy.close()


def test_your_posts_mails_and_sellers_after_now_never_make_a_sale_own(tmp_path, db):
    copy = copy_of(tmp_path, db, "later-identity")
    try:
        c = copy.conn
        ctx, o = the_opp(c, 2589)
        assert [r[0] for r in pitbacktest.raw_sales(ctx, o)
                if r[-1] == "own"] == [9001]
        # learnt only after now: a mail matched to auction 3, a sure post id on
        # auction 4, your character seen selling auction 2
        _mail(c, "late", NOW + H, "sold", 2589, 30, 1300, 1950, aid=3)
        _post(c, NOW + H, 2589, 5, 1250, 8, 100, True, aid=4)
        c.execute("UPDATE addon_sellers SET seller = 'Tester', seen_at = ? WHERE auction_id = 2",
                  (NOW + H,))
        c.commit()
        ctx, o = the_opp(c, 2589)
        assert [r[0] for r in pitbacktest.raw_sales(ctx, o) if r[-1] == "own"] == [9001]
        assert {r[0]: r[-1] for r in pitbacktest.raw_sales(ctx, o)}[2] == "unknown"
        # the same facts known by now do count
        c.execute("UPDATE addon_sellers SET seen_at = ? WHERE auction_id = 2", (T0,))
        c.commit()
        ctx, o = the_opp(c, 2589)
        assert {r[0]: r[-1] for r in pitbacktest.raw_sales(ctx, o)}[2] == "own"
    finally:
        copy.close()


def test_the_report_states_its_integrity_and_home_house_basis(db):
    rep = report(db.conn)
    integrity = rep["header"]["integrity"]
    assert set(integrity) == {"decision_time", "evaluation_horizon", "evidence_vintage"}
    assert str(T0 + 30 * H) in integrity["evidence_vintage"]   # newest picture
    assert rep["header"]["source_kind"] == {"kind": "full_backup"}
    home = rep["results"]["home_houses"]
    assert home["mapping"] == {"horde": HOME}
    assert "retrospective" in home["basis"]


# -- P0-29: extract integrity ----------------------------------------------------------------
def _args(folder, now=NOW, days=3):
    return [str(folder), "x", "--now", str(now), "--days", str(days)]


def test_an_extract_resumes_only_from_the_same_backup_and_window(tmp_path, db, capsys):
    folder = _backup(tmp_path, db)
    ext = tmp_path / "extract"
    assert pitbacktest.main(_args(folder) + ["--extract-to", str(ext), "--budget", "0"]) == 3
    before = (ext / "history-pit.db").read_bytes()
    capsys.readouterr()
    assert pitbacktest.main(_args(folder, now=NOW - H) + ["--extract-to", str(ext)]) == 2
    assert "now" in capsys.readouterr().err
    assert pitbacktest.main(_args(folder, days=2) + ["--extract-to", str(ext)]) == 2
    assert "days" in capsys.readouterr().err
    # another backup (one more API picture) with the same stamp and window
    con = sqlite3.connect(folder / "history-x.db")
    con.execute("INSERT INTO snapshots (region, house_id, taken_at, auctions)"
                " VALUES ('eu', 114, ?, 0)", (T0 - 10 * H,))
    con.commit()
    con.close()
    assert pitbacktest.main(_args(folder) + ["--extract-to", str(ext)]) == 2
    assert "source_identity" in capsys.readouterr().err
    assert (ext / "history-pit.db").read_bytes() == before
    # a folder holding another database is never turned into an extract
    alien = tmp_path / "alien"
    alien.mkdir()
    con = sqlite3.connect(alien / "history-pit.db")
    con.execute("CREATE TABLE t (x)")
    con.commit()
    con.close()
    assert pitbacktest.main(_args(folder) + ["--extract-to", str(alien)]) == 2


def test_an_unfinished_or_mismatched_extract_gives_no_report(tmp_path, db, capsys, monkeypatch):
    folder = _backup(tmp_path, db)
    monkeypatch.setenv("AF_CODE_COMMIT", COMMIT)
    ext = tmp_path / "extract"
    assert pitbacktest.main(_args(folder) + ["--extract-to", str(ext), "--budget", "0"]) == 3
    on_extract = [str(ext), pitbacktest.EXTRACT_STAMP, "--now", str(NOW), "--days", "3",
                  "--out", str(tmp_path / "r.json")]
    capsys.readouterr()
    assert pitbacktest.main(on_extract) == 2
    assert "unfinished" in capsys.readouterr().err
    assert not (tmp_path / "r.json").exists()
    assert pitbacktest.main(_args(folder) + ["--extract-to", str(ext)]) == 0
    # finished, but asked for another window
    wrong = list(on_extract)
    wrong[3] = str(NOW + H)
    assert pitbacktest.main(wrong) == 2
    assert pitbacktest.main(on_extract) == 0
    # content changed since, or a manifest key missing: refused
    con = sqlite3.connect(ext / "history-pit.db")
    con.execute("DELETE FROM my_posts WHERE item_id = 6000")
    con.commit()
    con.close()
    assert pitbacktest.main(on_extract) == 2
    assert "source identity" in capsys.readouterr().err
    con = sqlite3.connect(ext / "history-pit.db")
    con.execute("DELETE FROM pit_extract WHERE key = 'days'")
    con.commit()
    con.close()
    assert pitbacktest.main(on_extract) == 2
    assert "manifest incomplete" in capsys.readouterr().err


def test_an_extract_equals_the_backup_when_the_home_house_comes_from_scans(tmp_path, db,
                                                                         monkeypatch):
    """No stored home house: it is found from the in-game scans, which the
    extract copies whole and the fingerprint covers."""
    c = db.conn
    c.execute("DELETE FROM meta WHERE key = 'home_houses_eu'")
    for k in range(3):
        c.execute("INSERT INTO addon_scans (scan_id, region, house_label, started_at, status,"
                  " api_house_id, matched) VALUES (?, 'eu', 'Horde', ?, 'complete', 114, 50)",
                  (f"s{k}", T0 + k * H))
    c.commit()
    assert report(c)["results"]["home_houses"]["mapping"] == {"horde": HOME}
    folder = _backup(tmp_path, db)
    monkeypatch.setenv("AF_CODE_COMMIT", COMMIT)
    ext = tmp_path / "extract"
    assert pitbacktest.main(_args(folder) + ["--extract-to", str(ext)]) == 0
    full = pitbacktest.open_backup(folder, "x")
    part = pitbacktest.open_backup(ext, pitbacktest.EXTRACT_STAMP)
    try:
        a, b = report(full), report(part)
    finally:
        full.close()
        part.close()
    assert b["results"]["home_houses"]["mapping"] == {"horde": HOME}
    assert a["results_sha256"] == b["results_sha256"]
    assert a["header"]["database"]["tables"]["addon_scans"] == \
        b["header"]["database"]["tables"]["addon_scans"]
    assert a["header"]["database"]["inputs_sha256"] == b["header"]["database"]["inputs_sha256"]
