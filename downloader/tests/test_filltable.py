"""Measured chances to sell (filltable.py, Formulas & methodology section 23)."""

from auction_forever import filltable
from auction_forever.history import HistoryDB

HOUSE = 114
T_END = 1_796_600_000


def _auction(conn, aid, item, price, qty, first, last, ended, outcome):
    conn.execute(
        "INSERT INTO auctions (region, house_id, auction_id, item_id, unit_price, start_quantity,"
        " quantity, first_seen, last_seen, ended_at, outcome) VALUES ('eu', ?, ?, ?, ?, ?, ?, ?,"
        " ?, ?, ?)", (HOUSE, aid, item, price, qty, qty, first, last, ended, outcome))


def _market(conn, item=2589):
    """A wall of dear units that never sells and a sale above 100 every 2 hours."""
    aid = 1
    start = T_END - 22 * 86400
    _auction(conn, aid, item, 500, 1000, start, T_END, None, None)
    t = start
    while t < T_END:
        aid += 1
        _auction(conn, aid, item, 120, 5, t - 600, t, t + 600, "sold")
        t += 7200
    conn.commit()


def test_table_is_measured_and_monotone(tmp_path):
    conn = HistoryDB(tmp_path / "history.db").conn
    _market(conn)
    k = {(2589, ""): {"sold_units": 1000}}
    counts = filltable.build(conn, "eu", (HOUSE,), k, T_END)
    assert sum(n for (_b, h), (_k, n) in counts.items() if h == 8) > 0
    table = filltable.smooth(counts)
    for b in range(len(filltable.EDGES) + 1):
        assert table[(b, 2)] <= table[(b, 8)] <= table[(b, 24)]
    for h in filltable.HOURS:
        vals = [table[(b, h)] for b in range(len(filltable.EDGES) + 1)]
        assert vals == sorted(vals, reverse=True)


def test_fields_replace_the_shown_chances_and_cache(tmp_path):
    conn = HistoryDB(tmp_path / "history.db").conn
    _market(conn)
    k = {(2589, ""): {"sold_units": 1000, "rec_price": 119, "demand_24h_p50": 60,
                      "rec_prob_8h": 0.3},
         (15000, "of the Bear"): {"gear_rate": 0.5, "gear_price": 9000, "gear_chance_8h": 0.4,
                                  "rec_price": 7000, "rec_prob_8h": 0.9}}
    books = {(2589, ""): {120: 5, 500: 1000}}
    assert filltable.fields(conn, "eu", "pve_horde", (HOUSE,), k, books, T_END) == 1
    m = k[(2589, "")]
    assert m["model_prob_8h"] == 0.3 and m["rec_prob_8h"] == m["meas_prob_8h"]
    assert m["meas_x"] == round(1 / 60, 4)   # nothing at or below 119, plus 1 unit
    g = k[(15000, "of the Bear")]
    assert g["rec_price"] == 9000 and g["rec_prob_8h"] == 0.4 and g["model_prob_8h"] == 0.9
    # PR 4: where the shown chances come from
    assert m["rec_prob_src"] in ("market", "market+own")
    assert g["rec_prob_src"] == "variant"   # gear: historical sell rate of the variant
    rows = filltable.table_rows(conn, "eu", "pve_horde")
    assert rows and rows[0]["x"] == "0-0.02"
    # kept: a second run reads the table instead of building it again
    built = []
    orig = filltable.build
    filltable.build = lambda *a, **kw: built.append(1) or orig(*a, **kw)
    try:
        filltable.fields(conn, "eu", "pve_horde", (HOUSE,), {(2589, ""): dict(m)}, books,
                         T_END + 3600)
    finally:
        filltable.build = orig
    assert not built


def test_rules_ab_arms_and_net_per_post(tmp_path):
    from auction_forever import rulesab
    from auction_forever.ownresults import Case
    began = T_END - 86400
    arms = [rulesab.arm(i, "", T_END, began) for i in range(1000)]
    assert 400 < arms.count("old") < 600
    assert rulesab.arm(1, "", began + 15 * 86400, began) == "new"   # the test is over
    old = next(i for i in range(1000) if arms[i] == "old")
    new = next(i for i in range(1000) if arms[i] == "new")
    own = [Case(old, "", T_END - 3600, 100, 10, 24, 2.0, None),
           Case(old, "", T_END - 7200, 100, 10, 24, None, 24.0),
           Case(new, "", T_END - 3600, 110, 10, 24, 1.0, None)]
    rows = {r[0]: r for r in rulesab.rows(own, began, set(),
                                          {(old, T_END - 7200, 100): 50}, 0.05)}
    assert rows["old:materials"][1] == 2 and rows["old:materials"][2] == (950 - 50) / 2
    assert rows["new:materials"][2] == 1045 and rows["new:materials"][3] == 1.0
    conn = HistoryDB(tmp_path / "history.db").conn
    k = {(old, ""): {}, (new, ""): {}}
    rulesab.write(conn, "eu", "pve_horde", (HOUSE,), k, 0.05, T_END)
    assert k[(old, "")]["rules_arm"] in ("old", "new")
    assert rulesab.start(conn, "eu", "pve_horde", T_END + 999) == T_END


def test_rules_ab_is_a_descriptive_pilot_with_intervals():
    """PR 4: sizes, results and 95 % intervals per group; never a winner."""
    import json
    import math

    from auction_forever import checks_guide, rulesab
    from auction_forever.ownresults import Case
    began = T_END - 86400
    arms = [rulesab.arm(i, "", T_END, began) for i in range(1000)]
    old = next(i for i in range(1000) if arms[i] == "old")
    new = next(i for i in range(1000) if arms[i] == "new")
    own = [Case(old, "", T_END - 3600, 100, 10, 24, 2.0, None),
           Case(old, "", T_END - 7200, 100, 10, 24, None, 24.0),
           Case(new, "", T_END - 3600, 110, 10, 24, 1.0, None)]
    data = rulesab.rows(own, began, set(), {(old, T_END - 7200, 100): 50}, 0.05)
    by = {r[0]: {"part": r[0], "cases": r[1], "value": r[2], "value2": r[3],
                 "detail": json.loads(r[4])} for r in data}
    s = rulesab.summary(by["old:materials"])
    # values 950 and -50: mean 450, sd 707.1, half = 1.96 x 707.1 / sqrt(2)
    assert s["posts"] == 2 and s["sold"] == 1 and s["net"] == 450
    half = 1.96 * math.sqrt(((950 ** 2 + 50 ** 2) - 2 * 450 ** 2) / 1) / math.sqrt(2)
    assert math.isclose(s["net_lo"], 450 - half) and math.isclose(s["net_hi"], 450 + half)
    lo, hi = rulesab.wilson(1, 2)
    assert (round(s["sold_lo"], 4), round(s["sold_hi"], 4)) == (round(lo, 4), round(hi, 4))
    assert rulesab.summary(by["new:materials"])["net_lo"] is None   # one post: no interval
    v = checks_guide.abr({"abr": list(by.values())})
    assert "Descriptive pilot" in v.text and "none is declared" in v.text
    assert "2 posts of 1 item variant" in v.text and "approx. 95 %" in v.text
    assert "not adjusted for the draw by item + suffix" in v.text
    assert s["variants"] == 1
    for word in ("win", "better", "beats", "+"):
        assert word not in v.text.replace("too small to name a winner (none is declared)", "") \
            .replace(checks_guide.ABR_CLUSTER_NOTE, "")
    # rows written before PR 4 (no spread kept) still read, without an interval
    old_row = rulesab.summary({"cases": 3, "value": 10, "value2": 0.5, "detail": "{}"})
    assert old_row["net_lo"] is None and old_row["variants"] is None
    assert checks_guide.abr_size(old_row) == "3 posts"


def test_rules_ab_counts_distinct_item_variants_per_arm():
    """PR 4 review P2-12: posts of the same item + suffix are one variant."""
    import json

    from auction_forever import rulesab
    from auction_forever.ownresults import Case
    began = T_END - 86400
    old = [i for i in range(1000) if rulesab.arm(i, "", T_END, began) == "old"][:2]
    own = [Case(old[0], "", T_END - 3600 * k, 100, 1, 24, 2.0, None) for k in range(1, 4)]
    own.append(Case(old[1], "", T_END - 3600, 100, 1, 24, 2.0, None))
    data = rulesab.rows(own, began, set(), {}, 0.05)
    row = {"part": data[0][0], "cases": data[0][1], "value": data[0][2], "value2": data[0][3],
           "detail": json.loads(data[0][4])}
    assert row["part"] == "old:materials" and row["cases"] == 4
    assert rulesab.summary(row)["variants"] == 2
