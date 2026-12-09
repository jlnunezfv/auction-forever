import pytest

from auction_forever import crafting, shuffle, tsm_data, tuning
from test_crafting import make_db, tsm_folder


@pytest.fixture(autouse=True)
def defaults():
    tuning.apply({})
    yield
    tuning.apply({})


def load(tmp_path, dust_price=None):
    db = make_db(tmp_path)
    tsm_data.refresh(db.conn, str(tsm_folder(tmp_path)))
    if dust_price:
        db.conn.execute("UPDATE item_kpis SET price_8h_80 = ? WHERE item_id = 10940",
                        (dust_price,))
        db.conn.commit()
    return crafting.load(db.conn, "eu", "pve_horde")


def test_shuffle_margin(tmp_path):
    p = load(tmp_path)
    rows = {r["recipe_id"]: r for r in shuffle.analyze(p)}
    assert 7418 not in rows                     # makes no item
    vest = rows[2385]
    assert vest["disenchantable"]
    assert vest["cost"] == 410                  # bolt from the book, thread from the vendor
    # 1.2 Strange Dust x 250 x (1 - 5 % cut); the essence has no price
    assert vest["disenchant"] == pytest.approx(1.2 * 250 * 0.95)
    assert not vest["de_complete"]
    assert vest["shuffle"] == pytest.approx(285 - 410)
    assert vest["margin"] == pytest.approx((285 - 410) / 410)
    assert not shuffle.passes(vest)
    assert vest["materials"] == "0.3 Item 10938, 1.2 Item 10940"
    bolt = rows[2963]                           # trade goods: no disenchanting
    assert not bolt["disenchantable"] and bolt["shuffle"] is None
    # the paying rows come first
    assert list(rows)[0] == 2385


def test_profitable_and_settings(tmp_path):
    p = load(tmp_path, dust_price=1000)
    vest = next(r for r in shuffle.analyze(p) if r["recipe_id"] == 2385)
    assert vest["shuffle"] == pytest.approx(1.2 * 1000 * 0.95 - 410)
    assert shuffle.passes(vest)
    assert vest["de_beats_ah"] is False         # AH value 3000 x 0.95 is more
    tuning.apply({"shuffle_after_cut": False})
    vest = next(r for r in shuffle.analyze(p) if r["recipe_id"] == 2385)
    assert vest["disenchant"] == pytest.approx(1.2 * 1000)
    tuning.apply({"shuffle_min_profit": 100000})
    assert not shuffle.passes(vest)
    tuning.apply({"shuffle_min_margin": 5.0})
    assert not shuffle.passes(vest)


def test_more_crafts_walk_the_book_and_slow_materials(tmp_path):
    p = load(tmp_path, dust_price=1000)
    one = next(r for r in shuffle.analyze(p, 1) if r["recipe_id"] == 2385)
    many = next(r for r in shuffle.analyze(p, 10) if r["recipe_id"] == 2385)
    assert many["crafts"] == 10
    assert many["disenchant"] == pytest.approx(one["disenchant"] * 10)
    assert many["cost"] > one["cost"] * 10 - 1   # only 3 bolts listed: the rest at its price
    # 12 dust at 5 sold an hour
    assert many["mat_days"] == pytest.approx(12 / (5 * 24))
    assert not many["slow"]
    tuning.apply({"shuffle_slow_days": 0.1})
    many = next(r for r in shuffle.analyze(p, 20) if r["recipe_id"] == 2385)
    assert many["slow"]
    mats = shuffle.de_materials(p, {"item_id": 2568, "out_min": 1, "out_max": 1}, 10)
    dust = next(m for m in mats if m["item_id"] == 10940)
    assert dust["units"] == pytest.approx(12) and dust["value"] == pytest.approx(12 * 950)


def test_no_disenchanting_table(tmp_path):
    db = make_db(tmp_path)
    p = crafting.load(db.conn, "eu", "pve_horde")
    vest = next(r for r in shuffle.analyze(p) if r["recipe_id"] == 2385)
    assert not vest["disenchantable"] and vest["disenchant"] is None
