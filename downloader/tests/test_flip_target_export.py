"""PR A2a (report 45, decision 12 and F10): the evidence the app sends Price
Broker to validate a flip's original resale target.

The app does the statistics (flipsupport.py, PR #148) and exports, per market +
item + suffix, the recent support state (fs), the resale price it checked (fsR)
and the newest scan the check read (fsAt), plus the age limit from Settings
(flipTarget.maxAgeH). The addon only compares (Data:FlipCheck): these tests
follow the evidence from the statistics run to the addon's answer."""

import sqlite3

import pytest

from auction_forever import broker_export, dbfiles, decisionjournal, flipping, kpis, methodology
from auction_forever import flipsupport as fs
from auction_forever import tuning
from test_broker_export import ADDON_DIR, make_db

H = 3600


def _evidence(data, market, item):
    entry = dict(zip(data["fields"], data["markets"][market]["items"][item]))
    return entry.get("fs"), entry.get("fsR"), entry.get("fsAt")


def test_fields_go_last_and_as_a_whole(tmp_path):
    db = make_db(tmp_path)
    shorts = [s for s, _ in broker_export.FIELDS]
    assert shorts[-3:] == ["fs", "fsR", "fsAt"]
    # no check for the item: none of the three (trailing nils, Data.lua unchanged)
    data = broker_export.collect(db.conn, "eu", now=1767225600)
    assert len(data["markets"]["pve_horde"]["items"][2589]) < len(shorts) - 2
    # a resale price without a check (e.g. flip_support off) is not evidence
    db.conn.execute("UPDATE item_kpis SET flip_resell = 1400 WHERE scope = 'pve_horde'")
    data = broker_export.collect(db.conn, "eu", now=1767225600)
    assert _evidence(data, "pve_horde", 2589) == (None, None, None)
    # a state without its scan time is not evidence either
    db.conn.execute("UPDATE item_kpis SET flip_support = 'supported' WHERE scope = 'pve_horde'")
    data = broker_export.collect(db.conn, "eu", now=1767225600)
    assert _evidence(data, "pve_horde", 2589) == (None, None, None)
    db.conn.execute("UPDATE item_kpis SET flip_support_at = 1767220000 WHERE scope = 'pve_horde'")
    data = broker_export.collect(db.conn, "eu", now=1767225600)
    assert _evidence(data, "pve_horde", 2589) == ("supported", 1400, 1767220000)
    assert _evidence(data, "pvp_horde", 2589) == (None, None, None)   # each market its own
    db.close()


def test_age_limit_comes_from_settings():
    p = tuning.BY_KEY["flip_target_max_age"]
    assert p.group == "flip" and p.default == 6.0
    try:
        tuning.apply({"flip_target_max_age": 12})
        assert fs.TARGET_MAX_AGE_H == 12
        assert broker_export.flip_target_settings() == {"maxAgeH": 12.0}
        assert "flipTarget = { maxAgeH = 12 }," in broker_export.to_lua(
            dict(_minimal(), flipTarget=broker_export.flip_target_settings()))
        assert ">12 h</span>" in methodology.html()
    finally:
        tuning.apply({})
    assert fs.TARGET_MAX_AGE_H == 6.0


def _minimal():
    return {"formatVersion": 1, "generatedAt": 1, "region": "eu", "homeMarket": "pve_horde",
            "realms": {}, "suffixes": {}, "fields": [], "markets": {}}


def test_journal_import_accepts_the_new_codes():
    assert {"FLIP_TARGET_UNSUPPORTED", "USER_FLIP_TARGET", "FLIP_RESALE"} <= set(
        decisionjournal.CODES)


def _addon(data, buy_resell, now):
    """Data.lua of `data` in the addon (Core + Data), with one Broker Buy
    purchase of item 2589 in PvE Horde to resell at `buy_resell`."""
    lupa = pytest.importorskip("lupa")
    lua = lupa.lua51.LuaRuntime(unpack_returned_tuples=True)
    lua.execute((ADDON_DIR.parent / "tests" / "broker_mock.lua").read_text())
    lua.execute(f"Mock.now = {int(now)}")
    lua.execute(broker_export.to_lua(data))
    ns = lua.table()
    for name in ("Core.lua", "Data.lua"):
        chunk = lua.eval("function(code, name) return assert(loadstring(code, name)) end")(
            (ADDON_DIR / name).read_text(), name)
        chunk("PriceBrokerForever", ns)
    lua.execute('Mock.FireEvent("ADDON_LOADED", "PriceBrokerForever")')
    lua.execute(f"""PriceBrokerForeverDB.buyLog = PriceBrokerForeverDB.buyLog or {{}}
        table.insert(PriceBrokerForeverDB.buyLog, {{ at = Mock.now - 3600, itemID = 2589,
          quantity = 20, unitPrice = 800, resell = {buy_resell}, market = "pve_horde" }})""")
    return ns


def _check(data, buy_resell, now):
    ns = _addon(data, buy_resell, now)
    price, source, check = ns.Data.FlipPrice(ns.Data, 2589, "", "pve_horde")
    assert (price, source) == (buy_resell, "bought")
    return check


def test_the_addon_reads_the_evidence(tmp_path):
    """Exported evidence, read by the real Data.lua: only a fresh supported
    check at the target or above validates it."""
    db = make_db(tmp_path)
    scan = 1767220000
    db.conn.execute("UPDATE item_kpis SET flip_support = 'supported', flip_resell = 1400,"
                    " flip_support_at = ? WHERE scope = 'pve_horde' AND item_id = 2589", (scan,))
    data = broker_export.collect(db.conn, "eu", now=scan + 600)
    c = _check(data, 1350, scan + H)
    assert c.ok and c.status == "supported"
    assert not _check(data, 1500, scan + H).ok                     # target above the check
    c = _check(data, 1350, scan + 7 * H)                            # evidence too old (6 h)
    assert not c.ok and c.status == "unknown"
    db.conn.execute("UPDATE item_kpis SET flip_support = 'low_volume' WHERE scope = 'pve_horde'")
    c = _check(broker_export.collect(db.conn, "eu", now=scan + 600), 1350, scan + H)
    assert not c.ok and c.status == "unsupported"
    # an app before PR A2a (no evidence at all): cannot be checked, never validated
    old = broker_export.collect(db.conn, "eu", now=scan + 600)
    old.pop("flipTarget")
    old["fields"] = old["fields"][:-3]
    for m in old["markets"].values():
        for item, entry in m["items"].items():
            m["items"][item] = entry[:len(old["fields"])]
    c = _check(old, 1350, scan + H)
    assert not c.ok and c.status == "unknown"
    db.close()


def test_statistics_store_the_scan_of_the_check(tmp_path, monkeypatch):
    """Through the statistics run: the support check of a flip stores the
    newest scan it read (flip_support_at), the export sends it, and the
    addon validates the original target against it (Earthroot: a crash makes
    the same target 'not selling recently')."""
    from test_analysis import make
    from test_kpis import ORE, T0
    db = make(tmp_path)
    db.close()
    resell = {"price": 90}

    def fake(*_a, **_kw):
        return flipping.Flip(units=20, max_buy=50, cost=900, resell=resell["price"],
                             prob=0.95, profit=500, ok=True)

    monkeypatch.setattr(flipping, "is_candidate", lambda *_a, **_kw: True)
    monkeypatch.setattr(flipping, "analyse", fake)
    monkeypatch.setattr(flipping, "FDR", 0)
    conn = dbfiles.connect(tmp_path / "history.db")
    conn.row_factory = sqlite3.Row
    now = int(T0.timestamp()) + 72 * H

    def run():
        kpis.compute_kpis(conn, "eu", now=now)
        return conn.execute("SELECT flip_support, flip_resell, flip_support_at FROM item_kpis"
                            " WHERE scope='pve_alliance' AND item_id=?", (ORE,)).fetchone()

    row = run()
    newest = conn.execute("SELECT MAX(taken_at) FROM snapshots").fetchone()[0]
    assert row["flip_support"] == fs.SUPPORTED and row["flip_support_at"] == newest
    conn.row_factory = None
    data = broker_export.collect(conn, "eu", now=now)
    assert _evidence(data, "pve_alliance", ORE) == (fs.SUPPORTED, 90, newest)
    resell["price"] = 100_000            # the same item, its resale far above every sale
    conn.row_factory = sqlite3.Row
    assert run()["flip_support"] == fs.LOW_VOLUME
    conn.row_factory = None
    data = broker_export.collect(conn, "eu", now=now)
    assert _evidence(data, "pve_alliance", ORE)[0] == fs.LOW_VOLUME
    conn.close()
