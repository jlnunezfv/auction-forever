"""Material price risk (matrisk.py, section 20 of Formulas & methodology)."""

import math

import pytest

from auction_forever import crafting, matrisk, shuffle, tsm_data, tuning
from test_crafting import make_db, tsm_folder


@pytest.fixture(autouse=True)
def defaults():
    tuning.apply({})
    yield
    tuning.apply({})


def test_usual_price_and_robust_volatility():
    v = matrisk.vol([100, 110, 90, 100, 105, 95, 1000])   # one odd day
    assert v.usual == 100 and v.own and v.days == 7
    devs = sorted(abs(math.log(p / 100)) for p in [100, 110, 90, 100, 105, 95, 1000])
    assert v.sigma == pytest.approx(1.4826 * devs[3])
    assert v.sigma < 0.15                                    # the odd day does not count
    few = matrisk.vol([100, 120])
    assert not few.own and few.sigma == matrisk.DEFAULT_VOL and few.usual == 110
    flat = matrisk.vol([100] * 10)
    assert flat.sigma == matrisk.MIN_VOL
    assert matrisk.vol([]).usual is None


def test_reagent_drifts_back_to_its_usual_price():
    v = matrisk.Vol(100, 0.2, 14, True)
    g = math.log(150 / 100)
    exp, sd = matrisk.reagent(1500, 150, v, days=1)          # 10 units now at 150
    assert exp == pytest.approx(1500 * math.exp((0.7 - 1) * g))
    assert exp < 1500
    assert sd == pytest.approx(exp * 0.2 * math.sqrt(1 - 0.49))
    exp0, sd0 = matrisk.reagent(1500, 150, v, days=0)        # bought now: no risk
    assert exp0 == 1500 and sd0 == 0
    assert matrisk.advice(g) == "Expensive now: wait"
    assert matrisk.advice(math.log(0.8)) == "Cheap now: buy"
    assert matrisk.advice(math.log(1.05)) == "Usual price"
    assert matrisk.half_life() == pytest.approx(math.log(0.5) / math.log(0.7))
    assert matrisk.cap(v) == pytest.approx(115)
    assert matrisk.cap(matrisk.Vol(100, 0.15, 2, False)) is None


def test_profit_distribution():
    assert matrisk.combine([3, 4], 0) == pytest.approx(5)
    assert matrisk.combine([3, 4], 1) == pytest.approx(7)
    r = matrisk.profit(1000, 100, 800, 0, 0.3)
    assert r.profit == 200 and r.sd == pytest.approx(100)
    assert r.chance == pytest.approx(0.97725, abs=1e-4)
    assert r.at_conf == pytest.approx(200 - 0.8416 * 100, abs=0.01)
    hedged = matrisk.profit(1000, 100, 800, 100, 0.9)
    loose = matrisk.profit(1000, 100, 800, 100, 0.0)
    assert hedged.sd < loose.sd                                # costs and value move together
    assert matrisk.profit(100, 0, 200, 0, 0).chance == 0


def add_history(db, item, prices, house=1):
    """Daily lowest prices of an item, the last one today."""
    rows = [("eu", house, item, "", 20790 + d, p, p, math.log(p), 1)
            for d, p in enumerate(prices)]
    db.conn.executemany("INSERT INTO kpi_price_daily VALUES (?,?,?,?,?,?,?,?,?)", rows)
    db.conn.commit()


def test_crafting_rows_carry_the_price_risk(tmp_path):
    db = make_db(tmp_path)
    # Bolt of Linen Cloth usually 300; 400 listed now: expensive
    add_history(db, 2996, [300, 310, 290, 300, 305, 295, 300, 400])
    p = crafting.load(db.conn, "eu", "pve_horde")
    assert p.risk[2996].usual == pytest.approx(300, abs=3)
    vest = next(r for r in crafting.analyze(p) if r["recipe_id"] == 2385)
    assert vest["vs_usual"] == pytest.approx(400 / p.risk[2996].usual - 1)
    assert vest["buy_timing"] == "Expensive now: wait"
    # the bolt is expected cheaper by the time it is bought; the thread is a vendor's
    assert vest["expected_cost"] < vest["cost"]
    assert vest["chance"] is not None and 0 < vest["chance"] <= 1
    assert vest["profit_conf"] < vest["profit"]
    assert crafting.passes(vest, "conf") == (vest["profit_conf"] > 0)
    mats = {m["item_id"]: m for m in crafting.materials(p, 2385, 1)}
    assert mats[2996]["advice"] == "Expensive now: wait"
    assert mats[2996]["history_days"] == 8
    assert mats[2320]["advice"] == "Vendor: fixed price" and mats[2320]["cost_sd"] == 0
    # the Broker Buy limit waits for the usual price
    crafting.set_queue(db.conn, "eu", "pve_horde", 2385, 1)
    bolt = next(m for m in crafting.list_materials(db.conn, "eu", "pve_horde")
                if m["item_id"] == 2996)
    assert bolt["capped"] and bolt["limit_note"] == "Capped at usual"
    assert bolt["max_price"] == math.ceil(p.risk[2996].usual * 1.15)
    tuning.apply({"craft_risk_cap_buy": False})
    bolt = next(m for m in crafting.list_materials(db.conn, "eu", "pve_horde")
                if m["item_id"] == 2996)
    assert not bolt["capped"] and bolt["max_price"] == math.ceil(400 * 1.05)


def test_risk_settings(tmp_path):
    db = make_db(tmp_path)
    add_history(db, 2996, [300, 310, 290, 300, 305, 295, 300, 400])
    p = crafting.load(db.conn, "eu", "pve_horde")
    base = next(r for r in crafting.analyze(p) if r["recipe_id"] == 2385)
    tuning.apply({"craft_risk_buy_days": 0})      # bought now: the cost is today's
    now = next(r for r in crafting.analyze(p) if r["recipe_id"] == 2385)
    assert now["expected_cost"] == pytest.approx(now["cost"])
    tuning.apply({"craft_risk_confidence": 0.95})
    careful = next(r for r in crafting.analyze(p) if r["recipe_id"] == 2385)
    assert careful["profit_conf"] < base["profit_conf"]
    tuning.apply({"craft_risk": False})
    p = crafting.load(db.conn, "eu", "pve_horde")
    off = next(r for r in crafting.analyze(p) if r["recipe_id"] == 2385)
    assert off["profit_conf"] is None and off["profit"] == base["profit"]
    assert crafting.passes(off, "conf") is False


def test_shuffle_margin_at_confidence(tmp_path):
    db = make_db(tmp_path)
    tsm_data.refresh(db.conn, str(tsm_folder(tmp_path)))
    db.conn.execute("UPDATE item_kpis SET price_8h_80 = 1000 WHERE item_id = 10940")
    db.conn.commit()
    add_history(db, 10940, [900, 1100, 1000, 950, 1050, 1000, 1000])
    p = crafting.load(db.conn, "eu", "pve_horde")
    vest = next(r for r in shuffle.analyze(p) if r["recipe_id"] == 2385)
    assert vest["shuffle"] > 0
    assert vest["margin_conf"] is not None and vest["margin_conf"] < vest["shuffle"]
    assert 0 < vest["chance"] <= 1
    assert shuffle.passes(vest) == (vest["margin_conf"] > 0)
    dust = next(m for m in shuffle.de_materials(p, {"item_id": 2568, "out_min": 1,
                                                     "out_max": 1}) if m["item_id"] == 10940)
    assert dust["usual_price"] == pytest.approx(1000) and dust["volatility"] > matrisk.MIN_VOL
    # a margin that only exists at today's prices
    risky = dict(vest, margin_conf=-1)
    assert not shuffle.passes(risky)
    tuning.apply({"shuffle_only_robust": False})
    assert shuffle.passes(risky)
