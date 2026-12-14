"""PR 7: point-in-time backtesting (pitbacktest.py).

One small market, hourly snapshots, four of your posts and the API sales
around them. The tests check that decisions read only what was available at
the post (leakage), that rebuilding the database as it was at T changes no
decision at or before T (truncation invariance), that the same inputs give
the same bytes (determinism), what the reappear correction changes against
the baseline, and that observed, simulated and not simulated results are
kept apart. A golden file pins the whole result."""

import json
import os
import shutil
from pathlib import Path

import pytest

from auction_forever import kpisnapshot, pitbacktest
from auction_forever.history import HistoryDB

H = 3600
DAY = 86400
T0 = 1_797_004_800          # a whole hour
NOW = T0 + 30 * H
HOUSE = 114
GOLDEN = Path(__file__).parent / "data" / "pit_golden_results.json"
COMMIT = "test-commit"


def _auction(c, aid, item, price, start, first, last, ended=None, outcome=None, sold=0,
             signal=None, quantity=None, p_sold=None):
    c.execute("INSERT INTO auctions (region, house_id, auction_id, item_id, unit_price,"
              " start_quantity, quantity, sold_quantity, first_seen, last_seen, ended_at,"
              " outcome, suffix, cancel_signal, p_sold) VALUES"
              " ('eu', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '', ?, ?)",
              (HOUSE, aid, item, price, start, start if quantity is None else quantity, sold,
               first, last, ended, outcome, signal, p_sold))


def _post(c, at, item, qty, price, duration, deposit, commodity, lowest=None,
          ah_state="done", ident="n.0"):
    c.execute("INSERT INTO my_posts (region, character, posted_at, item_id, suffix, quantity,"
              " unit_price, duration_h, deposit, market, realm, imported_at, lowest, ah_state,"
              " commodity, ident) VALUES ('eu', 'Tester', ?, ?, '', ?, ?, ?, ?, 'pve_horde',"
              " '', ?, ?, ?, ?, ?)",
              (at, item, qty, price, duration, deposit, at, lowest, ah_state, int(commodity),
               ident))


def _mail(c, key, at, outcome, item, qty, unit=None, cut=None):
    gross = unit * qty if unit else None
    c.execute("INSERT INTO my_auction_results (region, character, mail_key, received_at,"
              " outcome, item_id, quantity, unit_price, gross, cut, imported_at) VALUES"
              " ('eu', 'Tester', ?, ?, ?, ?, ?, ?, ?, ?, 0)",
              (key, at, outcome, item, qty, unit, gross, cut))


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
    c.execute("INSERT INTO houses (region, house_id, name, faction, server_type) VALUES"
              " ('eu', ?, 'Horde', 'horde', 'pve')", (HOUSE,))
    for k in range(-3, 31):
        c.execute("INSERT INTO snapshots (region, house_id, taken_at, auctions) VALUES"
                  " ('eu', ?, ?, 0)", (HOUSE, T0 + k * H))
    # Linen Cloth (2589), a commodity
    _auction(c, 1, 2589, 1000, 50, T0 - 2 * H, T0 + 10 * H, quantity=12)   # still listed
    _auction(c, 2, 2589, 1200, 10, T0 - H, T0 + H, T0 + 2 * H, "sold", 10, "", p_sold=0.9)
    # A2-01: seen again after it "sold" (a phantom sale of 30 units)
    _auction(c, 3, 2589, 1300, 30, T0 - H, T0 + 5 * H, T0 + 3 * H, "sold", 30, "")
    # sold more units than were listed
    _auction(c, 4, 2589, 1250, 5, T0 - H, T0 + 3 * H, T0 + 4 * H, "sold", 8, "")
    # a "sale" that was really a cancellation
    _auction(c, 5, 2589, 1500, 40, T0 - H, T0 + H, T0 + 2 * H, "sold", 40, "relist")
    # listed only after the first post: never in its book
    _auction(c, 6, 2589, 700, 5, T0 + 2 * H, T0 + 6 * H, T0 + 7 * H, "expired")
    # Ore (4306), gear-like: not a commodity
    _auction(c, 7, 4306, 4800, 1, T0 - 3 * H, T0 + 12 * H)
    # the app's pictures: one available before the first post, one only after it
    _picture(c, 1150, T0 - DAY)
    _picture(c, 1400, T0 + H)
    # your posts
    _post(c, T0, 2589, 20, 1100, 8, 600, True, lowest=1000)               # P1, sold
    _post(c, T0 + 60, 4306, 1, 5000, 8, 200, False, ah_state="searching")  # P2, expired
    _post(c, T0 + 2 * H, 2592, 5, 900, 8, 50, True, lowest=950)            # P3, cancelled
    _post(c, T0 + 20 * H, 14047, 4, 300, 24, 40, True, lowest=310)         # P4, still listed
    _mail(c, "a", T0 + H, "sold", 2589, 20, 1100, 1100)
    _mail(c, "b", T0 + 9 * H, "expired", 4306, 1)
    _mail(c, "c", T0 + 3 * H, "cancelled", 2592, 5)
    _mail(c, "d", NOW + H, "sold", 14047, 4, 300, 60)   # after `now`: never read
    c.commit()
    return db


@pytest.fixture
def db(tmp_path):
    d = build(tmp_path / "live")
    yield d
    d.close()


def copy_of(tmp_path, db, name):
    """A writable copy of the three database files."""
    db.conn.commit()
    db.close()
    out = tmp_path / name
    out.mkdir()
    for part in ("history", "stats", "addon"):
        for suffix in ("", "-wal"):
            src = tmp_path / "live" / f"{part}.db{suffix}"
            if src.exists():
                shutil.copy(src, out / src.name)
    return HistoryDB(tmp_path / "live" / "history.db"), HistoryDB(out / "history.db")


def rows_by_item(rep, scenario="S0"):
    return {r["item_id"]: r for r in rep["results"]["scenarios"][scenario]["rows"]}


def test_decisions_read_only_what_was_available_at_the_post(db):
    rep = pitbacktest.report(db.conn, "eu", NOW, 3, commit=COMMIT)
    s0 = rep["results"]["scenarios"]["S0"]
    assert s0["opportunities"] == {"posts": 4, "incomplete": 1, "cancelled": 1, "used": 2}
    linen = rows_by_item(rep)[2589]["decisions"]
    assert linen["observed"] == {"price": 1100, "source": "post"}
    assert linen["champion"] == {"price": 999, "source": "ingame_search"}
    # the picture published an hour after the post is not used
    assert linen["app_rec"]["price"] == 1150
    assert linen["app_rec"]["available_at"] == T0 - DAY
    ore = rows_by_item(rep)[4306]["decisions"]
    # the search on screen had not answered: the API book of the snapshot at the post
    assert ore["champion"] == {"price": 4799, "source": "api_book", "snapshots": [T0]}
    assert ore["app_rec"] == {"price": None, "source": "no_snapshot"}


def test_the_api_book_ignores_later_listings_and_later_sales(db):
    o = pitbacktest.Opportunity(key="k", character="Tester", realm="", market="pve_horde",
                                item_id=2589, suffix="", quantity=1, posted_at=T0 + 90 * 60,
                                duration_h=8, deposit=0, commodity=True, unit_price=1100,
                                lowest=None, ah_state="none", cut=0.05)
    dec = pitbacktest.decide(db.conn, "eu", o, [HOUSE])
    # snapshot T0+1h: auctions 1-5 listed (units first listed); 6 is not yet
    assert dec["champion"] == {"price": 999, "source": "api_book", "snapshots": [T0 + H]}
    book, _ = pitbacktest.book_at(db.conn, "eu", [HOUSE], 2589, "", T0 + 90 * 60)
    assert book == {1000: 50, 1200: 10, 1250: 5, 1300: 30, 1500: 40}
    # the picture published at T0+1h is now available
    assert dec["app_rec"]["price"] == 1400


@pytest.mark.parametrize("cut_at", [T0 + 30 * 60, T0 + 150 * 60, T0 + 20 * H, NOW])
def test_truncation_invariance(tmp_path, db, cut_at):
    """The database rebuilt as it was at T gives the same decisions for
    every post made at or before T."""
    live, copy = copy_of(tmp_path, db, f"cut-{cut_at}")
    try:
        pitbacktest.truncate(copy.conn, cut_at)
        assert copy.conn.execute("SELECT COUNT(*) FROM snapshots WHERE taken_at > ?",
                                 (cut_at,)).fetchone()[0] == 0
        assert copy.conn.execute("SELECT COUNT(*) FROM auctions WHERE ended_at > ?",
                                 (cut_at,)).fetchone()[0] == 0
        full = pitbacktest.decisions_at(live.conn, "eu", T0 - DAY, cut_at)
        cut = pitbacktest.decisions_at(copy.conn, "eu", T0 - DAY, cut_at)
        assert full and full == cut
    finally:
        live.close()
        copy.close()


def test_the_invariance_test_catches_a_leak(tmp_path, db, monkeypatch):
    """Negative control: a policy that reads the newest picture whatever its
    publish time is caught by the truncation test."""
    from auction_forever import kpisnapshot as ks
    real = ks.known_at
    monkeypatch.setattr(ks, "known_at", lambda conn, r, s, i, as_of, suffix="":
                        real(conn, r, s, i, NOW * 2, suffix))
    live, copy = copy_of(tmp_path, db, "leaky")
    try:
        pitbacktest.truncate(copy.conn, T0 + 30 * 60)
        assert pitbacktest.decisions_at(live.conn, "eu", T0 - DAY, T0 + 30 * 60) != \
            pitbacktest.decisions_at(copy.conn, "eu", T0 - DAY, T0 + 30 * 60)
    finally:
        live.close()
        copy.close()


def test_future_fields_change_no_decision(tmp_path, db):
    """Leakage: what is learnt only later (end, outcome, units left, p_sold,
    cancel signals) is rewritten at random; no decision moves."""
    live, copy = copy_of(tmp_path, db, "scrambled")
    try:
        copy.conn.execute("UPDATE auctions SET ended_at = first_seen + 7, outcome = 'unknown',"
                          " quantity = 1, p_sold = 0.01, sold_quantity = 999,"
                          " cancel_signal = 'undercut'")
        copy.conn.commit()
        assert pitbacktest.decisions_at(live.conn, "eu", T0 - DAY, NOW) == \
            pitbacktest.decisions_at(copy.conn, "eu", T0 - DAY, NOW)
    finally:
        live.close()
        copy.close()


def test_same_inputs_same_bytes(tmp_path, db):
    first = pitbacktest.report(db.conn, "eu", NOW, 3, commit=COMMIT)
    again = pitbacktest.report(db.conn, "eu", NOW, 3, commit=COMMIT)
    assert pitbacktest.canonical(first) == pitbacktest.canonical(again)
    live, copy = copy_of(tmp_path, db, "copy")
    try:
        other = pitbacktest.report(copy.conn, "eu", NOW, 3, commit=COMMIT)
    finally:
        live.close()
        copy.close()
    assert other["results_sha256"] == first["results_sha256"]
    assert other["header"]["database"] == first["header"]["database"]
    head = first["header"]
    assert (head["now"], head["days"], head["since"], head["code_commit"]) == \
        (NOW, 3, NOW - 3 * DAY, COMMIT)
    assert head["production_unchanged"] is True
    assert head["database"]["data_after_now"] == 0
    assert len(head["database"]["yardstick_sha256"]) == 64


def test_reappear_correction_against_the_baseline(db):
    rep = pitbacktest.report(db.conn, "eu", NOW, 3, commit=COMMIT)
    s0, s1 = rep["results"]["scenarios"]["S0"], rep["results"]["scenarios"]["S1"]
    assert s0["flags"] == {"reappear": False} and s1["flags"] == {"reappear": True}
    # baseline: 10 + 30 (phantom) + 8 units sold above 999 -> the stack of 20 sells
    b, c = rows_by_item(rep, "S0")[2589], rows_by_item(rep, "S1")[2589]
    assert b["outcomes"]["champion"] == {"evidence": "simulated", "sold": 20,
                                         "net": round(20 * 999 * 0.95, 4)}
    # corrected: 10 + 5 (capped at the units listed) -> it does not
    assert c["outcomes"]["champion"] == {"evidence": "simulated", "sold": 0, "net": -600.0}
    assert c["outcomes"]["app_rec"]["sold"] == 0
    # the observed result never changes; decisions never change
    assert b["outcomes"]["observed"] == c["outcomes"]["observed"]
    assert b["decisions"] == c["decisions"]
    delta = rep["results"]["corrections"]["S1 reappear"]
    assert delta["outcomes_changed"] == {"observed": 0, "champion": 1, "app_rec": 1}
    assert delta["net_delta"]["observed"] == 0
    assert delta["simulator_share"] == [1.0, 0.0]
    assert rep["results"]["a2_01_in_window"] == {"reappeared": 1, "as_sold": 1,
                                                 "sold_over_listed": 0}


def test_observed_simulated_and_not_simulated_kept_apart(db):
    rep = pitbacktest.report(db.conn, "eu", NOW, 3, commit=COMMIT)
    by = rows_by_item(rep)
    linen, ore = by[2589]["outcomes"], by[4306]["outcomes"]
    assert linen["observed"] == {"evidence": "observed", "sold": 20,
                                 "net": 22000 - 1100}
    assert linen["app_rec"]["evidence"] == "simulated"
    assert ore["observed"] == {"evidence": "observed", "sold": 0, "net": -200.0}
    assert ore["champion"] == {"evidence": "not_simulated"}
    assert ore["app_rec"] == {"evidence": "no_decision"}
    s = rep["results"]["scenarios"]["S0"]["summary"]
    assert s["by_policy"]["champion"]["not_simulated"]["n"] == 1
    assert s["by_policy"]["observed"]["observed"]["n"] == 2
    # only the post every policy could be scored on is compared
    eq = s["equivalent"]
    assert (eq["n"], eq["items"]) == (1, 1)
    assert eq["champion"]["simulated"] == 1 and eq["observed"]["observed"] == 1
    assert eq["observed_minus_champion"]["n"] == 1
    assert s["pairs"]["observed_vs_champion"]["n"] == 1
    assert s["pairs"]["observed_vs_champion"]["simulated"] == {"observed": 0, "champion": 1}
    assert s["simulator_vs_observed"] == {"n": 1, "agree": 1, "share": 1.0}
    assert "not observed" in s["note"]


def test_the_baseline_reproduces_the_apps_selling_results(db):
    """S0's observed results are the app's own Selling results, post by post."""
    rep = pitbacktest.report(db.conn, "eu", NOW, 3, commit=COMMIT)
    check = rep["results"]["todays_numbers"]
    assert check["posts"] == check["same"] == 2 and check["differ"] == []
    assert check["net_app"] == check["net_replay"] == 22000 - 1100 - 200


def test_mails_after_now_are_not_read(db):
    later = pitbacktest.report(db.conn, "eu", NOW + 2 * H, 3, commit=COMMIT)
    assert later["results"]["scenarios"]["S0"]["opportunities"]["used"] == 3
    assert pitbacktest.report(db.conn, "eu", NOW, 3, commit=COMMIT)[
        "results"]["scenarios"]["S0"]["opportunities"]["used"] == 2


def _normalised(results):
    """The golden file is independent of the settings hash inside run ids."""
    text = pitbacktest.canonical(results)
    for run in {r["decisions"]["app_rec"].get("run_id")
                for sc in results["scenarios"].values() for r in sc["rows"]} - {None}:
        text = text.replace(run, "<run>")
    return json.loads(text)


def test_golden_file(db):
    rep = pitbacktest.report(db.conn, "eu", NOW, 3, commit=COMMIT)
    got = _normalised(rep["results"])
    if os.environ.get("AF_UPDATE_GOLDEN"):
        GOLDEN.parent.mkdir(exist_ok=True)
        GOLDEN.write_text(json.dumps(got, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    assert got == json.loads(GOLDEN.read_text(encoding="utf-8"))


def test_command_line_on_a_backup_never_writes(tmp_path, db, capsys, monkeypatch):
    db.conn.commit()
    db.close()
    folder = tmp_path / "backups"
    folder.mkdir()
    for part in ("history", "stats", "addon"):
        assert not (tmp_path / "live" / f"{part}.db-wal").exists()
        shutil.copy(tmp_path / "live" / f"{part}.db", folder / f"{part}-x.db")
    before = {p.name: p.read_bytes() for p in folder.iterdir()}
    out = tmp_path / "report.json"
    monkeypatch.setenv("AF_CODE_COMMIT", COMMIT)
    assert pitbacktest.main([str(folder), "x", "--now", str(NOW), "--days", "3",
                             "--out", str(out)]) == 0
    rep = json.loads(out.read_text(encoding="utf-8"))
    assert capsys.readouterr().out.strip() == rep["results_sha256"]
    assert rep["header"]["source"] == "backup x"
    assert rep["header"]["code_commit"] == COMMIT
    assert rep["header"]["backup_settings_sha256"] is None
    assert {p.name: p.read_bytes() for p in folder.iterdir()} == before
