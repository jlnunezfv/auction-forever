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
