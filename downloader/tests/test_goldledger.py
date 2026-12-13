"""The gold ledger: import from Price Broker Forever's file and the Gold page
figures (goldledger.py)."""

from datetime import datetime

from auction_forever import goldledger, ownresults
from auction_forever.history import HistoryDB

T0 = int(datetime(2026, 12, 1, 10, 0).timestamp())


def _row(seq, dt, source, amount, balance, item="", count="", zone="Durotar", detail=""):
    return f"{seq};{T0 + dt};{source};{amount};{balance};{item};{count};{zone};{detail}"


MAIN = [
    _row(1, 0, "login", 0, 100000),
    _row(2, 60, "loot_mob", 500, 100500),
    _row(3, 120, "quest", 2000, 102500, detail="quest 12"),
    _row(4, 600, "vendor_sell", 1300, 103800, 2589, 20),
    _row(5, 700, "repair", -800, 103000),
    _row(6, 3600, "ah_sale", 10000, 113000, 2592, 5, "Orgrimmar", "Buyerone"),
    _row(7, 3600, "ah_cut", -500, 112500, 2592, 5, "Orgrimmar", "Buyerone"),
    _row(8, 3600, "ah_deposit_back", 50, 112550, 2592, 5, "Orgrimmar", "Buyerone"),
    _row(9, 3700, "ah_buy", -4000, 108550, 2589, 10, "Orgrimmar"),
    _row(10, 3800, "mail", -50000, 58550, detail="Alt"),
    _row(11, 3800, "postage", -30, 58520, detail="Alt"),
    _row(12, 7200, "logout", 0, 58520),
]
ALT = [
    _row(1, 3000, "login", 0, 0, zone="Mulgore"),
    _row(2, 3900, "mail", 50000, 50000, zone="Mulgore", detail="Main"),
    _row(3, 4000, "untracked", 123, 50123, zone="Mulgore"),
]


def _lua_list(rows):
    return "{ " + ", ".join(f'"{r}"' for r in rows) + " }"


CHUNK = "\\n".join(MAIN[:6])  # packed rows, as the game writes them ("\n" escapes)
SAVED = f'''
PriceBrokerForeverDB = {{ ["version"] = 1 }}
PriceBrokerForeverGold = {{
  ["formatVersion"] = 1,
  ["chars"] = {{
    ["Main-Testrealm"] = {{ ["name"] = "Main", ["realm"] = "Testrealm", ["faction"] = "Horde",
      ["class"] = "WARRIOR", ["level"] = 42, ["money"] = 58520, ["updatedAt"] = {T0 + 7200},
      ["chunks"] = {{ "{CHUNK}" }}, ["rows"] = {_lua_list(MAIN[6:])} }},
    ["Alt-Testrealm"] = {{ ["name"] = "Alt", ["realm"] = "Testrealm", ["faction"] = "Horde",
      ["class"] = "MAGE", ["level"] = 10, ["money"] = 50123, ["updatedAt"] = {T0 + 4000},
      ["chunks"] = {{ }}, ["rows"] = {_lua_list(ALT)} }},
  }},
}}
'''.encode()


def _db(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    _raw, gold = ownresults.read_broker_file(SAVED)
    assert goldledger.import_gold(db.conn, gold, "eu") == len(MAIN) + len(ALT)
    assert goldledger.import_gold(db.conn, gold, "eu") == 0   # once only
    return db


def test_packed_chunks_are_read():
    char = {"chunks": ["\n".join(MAIN[:5]), "\n".join(MAIN[5:7])], "rows": MAIN[7:]}
    rows = goldledger.parse_rows(char)
    assert [r[0] for r in rows] == list(range(1, 13))
    assert rows[5][2:7] == ("ah_sale", 10000, 113000, 2592, 5)
    assert rows[5][8] == "Buyerone"


def test_report_for_the_account(tmp_path):
    db = _db(tmp_path)
    rep = goldledger.load(db.conn, "eu", goldledger.Filters(T0 - 3600, T0 + 86400),
                          item_names=lambda ids: {2589: "Linen Cloth"})
    s = rep.summary
    assert s["characters"] == 2
    # gold mailed from Main to Alt is a transfer, not income nor expense
    assert s["income"] == 500 + 2000 + 1300 + 10000 + 50
    assert s["expense"] == 800 + 500 + 4000 + 30
    assert s["transfers"] == 0   # -50000 + 50000
    assert s["untracked"] == 123
    assert s["balance_start"] == 100000 + 0
    assert s["balance_end"] == 58520 + 50123
    by = {r["source"]: r for r in rep.sources}
    assert by["transfer"]["income"] == 50000 and by["transfer"]["expense"] == 50000
    assert by["ah_cut"]["expense"] == 500
    assert by["quest"]["income_share"] == 2000 / s["income"]
    assert "login" not in by
    sold = {r["item_id"]: r for r in rep.items_sold}
    assert sold[2592]["gold"] == 10000 and sold[2592]["units"] == 5
    assert sold[2589]["name"] == "Linen Cloth" and sold[2589]["vendor"] == 1300
    assert rep.items_bought[0]["item_id"] == 2589 and rep.items_bought[0]["gold"] == 4000
    assert rep.zones[0]["zone"] == "Durotar" and rep.zones[0]["gold"] == 2500
    main = next(c for c in rep.characters if c["character"] == "Main-Testrealm")
    assert main["play_h"] == 2.0
    assert main["per_hour"] == (main["income"] - main["expense"]) / 2
    # balance series: Total first, then the characters
    names = [n for n, _pts in rep.series]
    assert names[0] == "Total" and set(names[1:]) == {"Main-Testrealm", "Alt-Testrealm"}
    total = dict(rep.series)["Total"]
    assert total[-1][1] == 58520 + 50123
    assert rep.bucket == "hour"
    assert sum(b["income"] for b in rep.buckets) == s["income"]
    assert len(rep.ledger) == s["rows"]
    assert rep.ledger[0]["at"] >= rep.ledger[-1]["at"]


def test_filters_character_and_source(tmp_path):
    db = _db(tmp_path)
    rep = goldledger.load(db.conn, "eu", goldledger.Filters(
        T0 - 3600, T0 + 86400, characters=["Alt-Testrealm"]))
    assert rep.selected == ["Alt-Testrealm"]
    assert rep.summary["income"] == 0 and rep.summary["transfers"] == 50000
    assert [n for n, _p in rep.series] == ["Alt-Testrealm"]
    rep = goldledger.load(db.conn, "eu", goldledger.Filters(
        T0 - 3600, T0 + 86400, sources=["ah_sale", "ah_cut"]))
    assert rep.summary["income"] == 10000 and rep.summary["expense"] == 500
    rep = goldledger.load(db.conn, "eu", goldledger.Filters(
        T0 - 3600, T0 + 86400, faction="Alliance"))
    assert rep.selected == [] and rep.summary["characters"] == 0


def test_settings_change_the_counting(tmp_path, monkeypatch):
    db = _db(tmp_path)
    monkeypatch.setattr(goldledger, "OWN_TRANSFERS", False)
    monkeypatch.setattr(goldledger, "COUNT_UNTRACKED", True)
    rep = goldledger.load(db.conn, "eu", goldledger.Filters(T0 - 3600, T0 + 86400))
    assert rep.summary["income"] == 500 + 2000 + 1300 + 10000 + 50 + 50000 + 123
    monkeypatch.setattr(goldledger, "WEEKLY_FROM_DAYS", 14)
    rep = goldledger.load(db.conn, "eu", goldledger.Filters(T0 - 30 * 86400, T0 + 86400))
    assert rep.bucket == "week"


def test_session_without_logout_ends_after_idle():
    rows = [{"at": 0, "source": "login"}, {"at": 600, "source": "loot"},
            {"at": 5000, "source": "login"}, {"at": 5000 + 3600, "source": "logout"}]
    hours = goldledger.sessions(rows, 0, 10 ** 6)
    assert round(hours, 3) == round((600 + goldledger.SESSION_IDLE_MIN * 60 + 3600) / 3600, 3)


def test_a_reload_does_not_end_the_session():
    """PR 5 (A4-35, docs/audit/evidence/sess.py): login 0:00, /reload 0:30
    (a logout, and before Price Broker 2.7.0 no login after it), activity
    until 3:00, logout: about 3 h played, not 0.5 h."""
    H = 3600
    old = [{"at": 0, "source": "login"}, {"at": 1800, "source": "logout"},
           {"at": 1830, "source": "loot"}, {"at": 2 * H, "source": "ah_sale"},
           {"at": 3 * H - 60, "source": "vendor_sell"}, {"at": 3 * H, "source": "logout"}]
    assert goldledger.sessions(old, 0, 10 ** 6) == 3.0
    # 2.7.0 writes "resume" at the reload: the same hours
    new = old[:2] + [{"at": 1805, "source": "resume"}] + old[2:]
    assert goldledger.sessions(new, 0, 10 ** 6) == 3.0
    # a row long after a logout with no login (a lost login row): it starts there
    late = [{"at": 0, "source": "login"}, {"at": H, "source": "logout"},
            {"at": 5 * H, "source": "loot"}, {"at": 6 * H, "source": "logout"}]
    assert goldledger.sessions(late, 0, 10 ** 6) == 2.0
    # within 5 % of the activity proxy: first to last row of the play
    proxy = (3 * H - 0) / 3600
    assert abs(goldledger.sessions(old, 0, 10 ** 6) - proxy) / proxy <= 0.05


def test_auction_house_and_mailbox_minutes():
    rows = [{"at": 0, "source": "login"}, {"at": 60, "source": "ah_open"},
            {"at": 660, "source": "ah_close"}, {"at": 700, "source": "mail_open"},
            {"at": 760, "source": "mail_close"}, {"at": 1000, "source": "ah_open"},
            {"at": 1300, "source": "logout"},                     # a /reload with the AH open
            {"at": 1310, "source": "resume"}, {"at": 9000, "source": "ah_open"}]
    assert goldledger.window_minutes(rows, 0, 10 ** 6, "ah") == 10 + 5 + goldledger.SESSION_IDLE_MIN
    assert goldledger.window_minutes(rows, 0, 10 ** 6, "mail") == 1
    assert goldledger.window_minutes(rows, 0, 300, "ah") == 4
    t = goldledger.window_time(rows, 0, 10 ** 6, "ah")
    assert t == {"observed": 15.0, "estimated": goldledger.SESSION_IDLE_MIN, "unknown_closes": 1}
    for source in ("resume", "ah_open", "mail_close"):
        assert not goldledger.counts(source)


def _window(minutes, close="ah_close"):
    rows = [{"at": 0, "source": "login"}, {"at": 60, "source": "ah_open"}]
    if close:
        rows.append({"at": 60 + minutes * 60, "source": close})
    return rows


def test_known_closes_are_never_capped():
    """Review P1-15: an observed interval counts in full (10, 30, 60, 120 min)."""
    for minutes in (10, 30, 60, 120):
        t = goldledger.window_time(_window(minutes), 0, 10 ** 6)
        assert t == {"observed": float(minutes), "estimated": 0.0, "unknown_closes": 0}
        # a logout (or the logout row of a /reload) is a known close too
        t = goldledger.window_time(_window(minutes, "logout"), 0, 10 ** 6)
        assert t == {"observed": float(minutes), "estimated": 0.0, "unknown_closes": 0}


def test_unknown_closes_are_estimated_and_capped():
    cap = goldledger.SESSION_IDLE_MIN
    for minutes in (10, 30, 60, 120):
        # the next row is a login / resume (a disconnect): the close is unknown
        for nxt in ("login", "resume", "ah_open"):
            rows = _window(minutes, nxt)
            t = goldledger.window_time(rows, 0, 10 ** 6)
            assert t["observed"] == 0.0
            assert t["estimated"] == min(minutes, cap) + (cap if nxt == "ah_open" else 0)
            assert t["unknown_closes"] == (2 if nxt == "ah_open" else 1)
    # no later row at all: estimated at the cap, never more
    t = goldledger.window_time(_window(0, None), 0, 10 ** 6)
    assert t == {"observed": 0.0, "estimated": cap, "unknown_closes": 1}


def test_window_time_respects_period_boundaries():
    rows = _window(120)                                    # open 60 .. 7260
    t = goldledger.window_time(rows, 0, 60 + 30 * 60)     # period ends half-way
    assert t == {"observed": 30.0, "estimated": 0.0, "unknown_closes": 0}
    t = goldledger.window_time(rows, 60 + 90 * 60, 10 ** 6)  # period starts later
    assert t == {"observed": 30.0, "estimated": 0.0, "unknown_closes": 0}
    t = goldledger.window_time(rows, 10 ** 5, 10 ** 6)    # outside: nothing
    assert t == {"observed": 0.0, "estimated": 0.0, "unknown_closes": 0}
    # an unknown close is counted in the period that holds the open
    t = goldledger.window_time(_window(0, None), 0, 30)
    assert t == {"observed": 0.0, "estimated": 0.0, "unknown_closes": 0}
    t = goldledger.window_time(_window(0, None), 0, 120)
    assert t["unknown_closes"] == 1 and t["estimated"] == 1.0


def test_reload_with_the_window_open():
    """/reload at the AH: logout row (known close), resume, the window reopens."""
    rows = [{"at": 0, "source": "login"}, {"at": 0, "source": "ah_open"},
            {"at": 600, "source": "logout"}, {"at": 610, "source": "resume"},
            {"at": 620, "source": "ah_open"}, {"at": 1220, "source": "ah_close"}]
    t = goldledger.window_time(rows, 0, 10 ** 6)
    assert t == {"observed": 20.0, "estimated": 0.0, "unknown_closes": 0}


def test_check_imports_the_gold_ledger(tmp_path):
    db_path = tmp_path / "history.db"
    HistoryDB(db_path).close()
    saved = tmp_path / "SV"
    saved.mkdir()
    (saved / "PriceBrokerForever.lua").write_bytes(SAVED)
    line = ownresults.check("", str(saved), db_path, "eu")
    assert f"{len(MAIN) + len(ALT)} new gold change(s)" in line
    db = HistoryDB(db_path)
    try:
        assert db.conn.execute("SELECT COUNT(*) FROM gold_characters").fetchone()[0] == 2
    finally:
        db.close()


def test_logout_with_zero_gold_is_repaired(tmp_path):
    """Price Broker 1.11.0-1.13.0 saved 0 gold at logout (GetMoney() is 0 then):
    gold now, the balances and untracked must not drop to 0."""
    rows = [
        _row(1, 0, "login", 0, 300000),
        _row(2, 60, "ah_sale", 5000, 305000),
        _row(3, 600, "logout", 0, 0),
        _row(4, 7200, "untracked", 305000, 305000),   # 0 -> 305000 is no real change
        _row(5, 7200, "login", 0, 305000),
        _row(6, 7300, "loot_mob", 100, 305100),
        _row(7, 7400, "logout", 0, 0),
        _row(8, 9000, "untracked", 306100, 306100),   # 1000 really changed
        _row(9, 9000, "login", 0, 306100),
        _row(10, 9100, "logout", 0, 0),
    ]
    saved = f'''
PriceBrokerForeverGold = {{ ["chars"] = {{ ["Solo-"] = {{ ["name"] = "Solo", ["money"] = 0,
  ["chunks"] = {{ }}, ["rows"] = {_lua_list(rows)} }} }} }}
'''.encode()
    db = HistoryDB(tmp_path / "history.db")
    _raw, gold = ownresults.read_broker_file(saved)
    goldledger.import_gold(db.conn, gold, "eu")
    rep = goldledger.load(db.conn, "eu", goldledger.Filters(T0 - 3600, T0 + 86400))
    assert rep.characters[0]["money"] == 306100
    s = rep.summary
    assert s["balance_start"] == 300000
    assert s["balance_end"] == 306100
    assert s["untracked"] == 1000
    assert s["change"] == 6100
    assert [v for _t, v in rep.series[0][1]][-1] == 306100
    assert all(v >= 300000 for _t, v in rep.series[0][1])


def test_bar_size_chosen_by_hand(tmp_path, monkeypatch):
    db = _db(tmp_path)
    rep = goldledger.load(db.conn, "eu", goldledger.Filters(T0 - 3600, T0 + 86400, bucket="day"))
    assert rep.bucket == "day" and not rep.bucket_widened
    assert sum(b["income"] for b in rep.buckets) == rep.summary["income"]
    rep = goldledger.load(db.conn, "eu", goldledger.Filters(
        T0 - 30 * 86400, T0 + 86400, bucket="hour"))
    assert rep.bucket == "hour" and len(rep.buckets) > 24 * 30
    # too many bars: widened to the next size
    monkeypatch.setattr(goldledger, "MAX_BARS", 100)
    rep = goldledger.load(db.conn, "eu", goldledger.Filters(
        T0 - 30 * 86400, T0 + 86400, bucket="hour"))
    assert rep.bucket == "day" and rep.bucket_widened
    assert goldledger.bucket_size(0, 10 ** 9, "hour") == "week"
