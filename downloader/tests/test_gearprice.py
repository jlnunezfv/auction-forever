"""Gear by item + suffix (gearprice.py, Formulas & methodology section 21)."""

from auction_forever import broker_export, gearprice
from auction_forever.history import HistoryDB
from auction_forever.kpis import Acc, Market

NOW = 1_796_600_000


def _acc(sold, unsold, prices=(), book=None, to_sell=None):
    a = Acc(ended=sold + unsold, with_sale=sold)
    for p in prices:
        a.prices[p] = a.prices.get(p, 0) + 1
    a.book = dict(book or {})
    a.to_sell = dict(to_sell or {3600: sold})
    return a


def _market(accs):
    m = Market()
    m.items.update(accs)
    return m


def _run(tmp_path, accs, own=(), books=None):
    db = HistoryDB(tmp_path / "history.db")
    conn = db.conn
    for i, (key, outcome) in enumerate(own):
        conn.execute(
            "INSERT INTO my_auction_results (region, character, mail_key, received_at, outcome,"
            " item_id, item_name, suffix, imported_at) VALUES ('eu', 'Jhul', ?, ?, ?, ?, 'x', ?, 0)",
            (f"k{i}", NOW - 3600 * (i + 1), outcome, key[0], key[1]))
    conn.commit()
    house_k = {key: {} for key in accs}
    gearprice.fields(conn, "eu", (1,), _market(accs), house_k, books, 0.05, NOW)
    return house_k


def test_suffix_effect_moves_the_chance(tmp_path):
    accs = {}
    for item in range(100, 110):
        accs[(item, "of the Gorilla")] = _acc(8, 2, [10000] * 8)
        accs[(item, "of Fire Protection")] = _acc(2, 8, [8000] * 2)
    k = _run(tmp_path, accs)
    good, bad = k[(100, "of the Gorilla")], k[(100, "of Fire Protection")]
    assert good["gear_rate"] > 0.6 > 0.4 > bad["gear_rate"]
    assert good["gear_sfx_effect"] > 0 > bad["gear_sfx_effect"]
    # the price follows the suffix too: Gorilla dearer than its item, Fire Protection cheaper
    assert good["gear_sfx_factor"] > 1 > bad["gear_sfx_factor"]
    assert good["gear_ref"] > bad["gear_ref"]
    # chances per listing time: every sale here came within an hour
    assert good["gear_chance_2h"] == good["gear_chance_24h"] == good["gear_rate"]
    # review P1-10: a historical rate of the variant, not a chance at a price
    assert good["gear_chance_src"] == "variant"


def test_chance_source_says_own_results_and_assumed_timing(tmp_path):
    accs = {(7, "of the Owl"): _acc(5, 5, [10000] * 5, to_sell={1: 0}),
            (8, "of the Owl"): _acc(5, 5, [10000] * 5, to_sell={1: 0})}
    k = _run(tmp_path, accs, [((7, "of the Owl"), "expired")])
    # no sale times at all: the share within the hours is the rough default
    assert k[(7, "of the Owl")]["gear_chance_src"] == "variant+own+default-timing"
    assert k[(8, "of the Owl")]["gear_chance_src"] == "variant+own+default-timing"  # offset


def test_price_just_under_the_same_suffix_with_dump_and_cap(tmp_path):
    base = [10000] * 6
    accs = {(1, "of the Bear"): _acc(6, 4, base, book={9000: 1}),
            (2, "of the Bear"): _acc(6, 4, base, book={4000: 1}),
            (3, "of the Bear"): _acc(6, 4, base, book={50000: 1}),
            (4, "of the Bear"): _acc(6, 4, base)}
    k = _run(tmp_path, accs)
    assert k[(1, "of the Bear")]["gear_price"] == 8999
    assert k[(2, "of the Bear")]["gear_price"] == k[(2, "of the Bear")]["gear_ref"]   # a dump
    assert k[(3, "of the Bear")]["gear_price"] == k[(3, "of the Bear")]["gear_cap"]
    assert "no other auction" in k[(4, "of the Bear")]["gear_why"]


def test_own_results_and_steps_down(tmp_path):
    accs = {(7, "of the Owl"): _acc(5, 5, [10000] * 5, book={9500: 1}),
            (8, "of the Owl"): _acc(5, 5, [10000] * 5)}
    own = [((7, "of the Owl"), "expired")] * 3
    k = _run(tmp_path, accs, own)
    owl = k[(7, "of the Owl")]
    assert owl["gear_own_n"] == 3 and owl["gear_own_sold"] == 0 and owl["gear_streak"] == 3
    assert owl["gear_rate"] < k[(8, "of the Owl")]["gear_rate"]
    # 3 unsold, steps after 2: two steps of 10 %, not below 80 % of the usual price
    assert owl["gear_price"] < 9499
    assert owl["gear_price"] >= int(0.8 * owl["gear_ref"])
    assert "step(s) down" in owl["gear_why"]


def test_disabled_and_not_gear(tmp_path, monkeypatch):
    accs = {(5, ""): _acc(5, 5, [100] * 5)}     # no suffix, no gear class known
    assert "gear_price" not in _run(tmp_path, accs)[(5, "")]
    monkeypatch.setattr(gearprice, "ENABLED", False)
    assert _run(tmp_path, {(6, "of the Bear"): _acc(5, 5, [100] * 5)})[(6, "of the Bear")] == {}


def test_export_fields_and_settings():
    shorts = [s for s, _ in broker_export.FIELDS]
    for s in ("gpr", "gref", "gcap", "g2", "g8", "g24", "gsx", "gvend", "gde", "gst"):
        assert s in shorts
    assert broker_export._value("g8", 0.123456) == 0.123
    lua = broker_export.to_lua({"formatVersion": 1, "generatedAt": 0, "region": "eu",
                                "homeMarket": "pve_horde", "realms": {}, "suffixes": {},
                                "fields": shorts, "markets": {}})
    assert "gear = { on = true, vendorAdvice = true, minMargin = 0, dump = 0.8, stepAfter = 2 }" \
        in lua


def test_wall_settings_exported():
    shorts = [s for s, _ in broker_export.FIELDS]
    assert "p75" in shorts
    lua = broker_export.to_lua({"formatVersion": 1, "generatedAt": 0, "region": "eu",
                                "homeMarket": "pve_horde", "realms": {}, "suffixes": {},
                                "fields": shorts, "markets": {}})
    assert ("wall = { on = true, levels = 10, guard = 0.25, capP75 = true, batch = true,"
            " duration = true, cover = 1.5 }") in lua
