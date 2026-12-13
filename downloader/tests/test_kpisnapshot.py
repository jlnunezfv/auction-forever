"""PR 5: the daily point-in-time snapshot of the item statistics."""

from auction_forever import kpisnapshot
from auction_forever.history import HistoryDB

DAY = 86400
NOW = 1_767_300_000


def kpi(conn, item, rec, demand, at):
    conn.execute("DELETE FROM item_kpis WHERE item_id = ?", (item,))
    conn.execute("INSERT INTO item_kpis (region, scope, item_id, suffix, computed_at,"
                 " window_hours, grade, rec_price, demand_24h_p50, p50) VALUES"
                 " ('eu', 'pve_horde', ?, '', ?, 336, 'B', ?, ?, ?)", (item, at, rec, demand, rec))


def test_one_picture_a_day_never_changed_nor_filled_in_later(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    c = db.conn
    kpi(c, 1, 100, 5.0, NOW)          # traded: kept
    kpi(c, 2, 200, 0.2, NOW)          # rarely sold: left out ...
    kpi(c, 3, 300, 0.2, NOW)          # ... unless it is yours
    kpi(c, 4, None, 9.0, NOW)         # no recommended price: left out
    c.execute("INSERT INTO my_inventory (region, character, item_id, suffix, location, count,"
              " updated_at) VALUES ('eu', 'Me', 3, '', 'bags', 1, ?)", (NOW,))
    assert kpisnapshot.write(c, now=NOW) == 2
    # later the same day: a new run does not change the day's picture
    kpi(c, 1, 150, 5.0, NOW + 3600)
    assert kpisnapshot.write(c, now=NOW + 3600) == 0
    day = NOW // DAY
    first = kpisnapshot.at(c, "eu", "pve_horde", 1, day)
    assert first["rec_price"] == 100 and first["computed_at"] == NOW
    assert first["version"] and len(first["version"].split()[1]) == 12
    assert kpisnapshot.at(c, "eu", "pve_horde", 2, day) is None
    assert kpisnapshot.at(c, "eu", "pve_horde", 3, day)["rec_price"] == 300
    # next day: a new picture; the past day keeps its own, a missed day stays empty
    assert kpisnapshot.write(c, now=NOW + 2 * DAY) == 2
    assert kpisnapshot.at(c, "eu", "pve_horde", 1, day + 2)["rec_price"] == 150
    assert kpisnapshot.at(c, "eu", "pve_horde", 1, day)["rec_price"] == 100
    assert kpisnapshot.at(c, "eu", "pve_horde", 1, day + 1) is None
    # older than SNAPSHOT_DAYS: dropped
    kpisnapshot.write(c, now=NOW + (kpisnapshot.SNAPSHOT_DAYS + 1) * DAY)
    assert kpisnapshot.at(c, "eu", "pve_horde", 1, day) is None
    db.close()
