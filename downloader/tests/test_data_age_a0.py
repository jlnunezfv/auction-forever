"""PR A0 (report 45 F9): the age of the data sent to Price Broker Forever.

The age of a market's prices is the newest auction scan the statistics run
that produced them read (item_kpis.snapshot_at, written by kpis.compute_kpis
itself), exported as markets[m].marketSnapshotAt. These tests run the real
statistics over real scans: re-exporting, recomputing with the same scans,
downloading without recomputing and updating another market never make a
market's data younger; unknown provenance is sent as no time at all.
"""

from __future__ import annotations

import re
from datetime import timedelta

from auction_forever import broker_export as be, dbfiles, kpis, migrations
from auction_forever.history import HistoryDB
from test_kpis import ALLIANCE, HORDE, ORE, T0, _market, com

REGION = "eu"
A, H = "pve_alliance", "pve_horde"
HOUR = 3600
START = int(T0.timestamp())


def compute(db, now):
    kpis.compute_kpis(db.conn, REGION, now=int(now))


def markets(db, now):
    return be.collect(db.conn, REGION, now=int(now))["markets"]


def scan(db, house, hour):
    db.record(REGION, house, [com(10_000 + hour, 10, 100), com(1, 5, 150)],
              T0 + timedelta(hours=hour))
    db.unify_factions()


def two_markets(tmp_path, hours=10):
    db = HistoryDB(tmp_path / "history.db")
    _market(db, ALLIANCE, hours=hours)
    _market(db, HORDE, hours=hours)
    db.unify_factions()
    return db


def test_the_run_records_the_newest_scan_it_read_per_market(tmp_path):
    db = two_markets(tmp_path)
    compute(db, START + 30 * HOUR)
    last = START + 9 * HOUR
    rows = db.conn.execute("SELECT scope, MIN(snapshot_at), MAX(snapshot_at), MAX(computed_at)"
                           " FROM item_kpis GROUP BY scope ORDER BY scope").fetchall()
    assert rows == [("all", last, last, START + 30 * HOUR), (A, last, last, START + 30 * HOUR),
                    (H, last, last, START + 30 * HOUR)]
    m = markets(db, START + 31 * HOUR)
    assert m[A]["marketSnapshotAt"] == m[H]["marketSnapshotAt"] == last
    assert m[A]["dataAt"] == START + 30 * HOUR          # dataAt stays the run's time
    db.close()


def test_reexport_without_new_data_does_not_rejuvenate(tmp_path):
    db = two_markets(tmp_path)
    compute(db, START + 30 * HOUR)
    first = be.collect(db.conn, REGION, now=START + 31 * HOUR)
    later = be.collect(db.conn, REGION, now=START + 80 * HOUR)
    assert later["generatedAt"] - first["generatedAt"] == 49 * HOUR
    assert later["markets"][A]["marketSnapshotAt"] == first["markets"][A]["marketSnapshotAt"] \
        == START + 9 * HOUR
    db.close()


def test_recomputing_with_the_same_scans_does_not_rejuvenate(tmp_path):
    db = two_markets(tmp_path)
    compute(db, START + 30 * HOUR)
    compute(db, START + 70 * HOUR)                        # new run, no new scan
    m = markets(db, START + 71 * HOUR)
    assert m[A]["dataAt"] == START + 70 * HOUR            # the run is new ...
    assert m[A]["marketSnapshotAt"] == START + 9 * HOUR   # ... its data are not
    db.close()


def test_downloading_without_recomputing_does_not_rejuvenate(tmp_path):
    db = two_markets(tmp_path)
    compute(db, START + 30 * HOUR)
    scan(db, ALLIANCE, 40)                                # downloaded, not computed yet
    m = markets(db, START + 41 * HOUR)
    assert m[A]["marketSnapshotAt"] == START + 9 * HOUR
    compute(db, START + 42 * HOUR)                        # computed: now it is newer
    assert markets(db, START + 43 * HOUR)[A]["marketSnapshotAt"] == START + 40 * HOUR
    db.close()


def test_updating_another_market_does_not_rejuvenate_this_one(tmp_path):
    db = two_markets(tmp_path)
    compute(db, START + 30 * HOUR)
    scan(db, HORDE, 40)
    compute(db, START + 42 * HOUR)                        # every market is recomputed
    m = markets(db, START + 43 * HOUR)
    assert m[H]["marketSnapshotAt"] == START + 40 * HOUR
    assert m[A]["marketSnapshotAt"] == START + 9 * HOUR   # Alliance had no new scan
    assert m[A]["dataAt"] == m[H]["dataAt"] == START + 42 * HOUR
    db.close()


def test_unknown_provenance_is_not_sent_as_a_time(tmp_path):
    """Statistics computed before PR A0 (snapshot_at NULL): no marketSnapshotAt,
    and the file says it states scan times (the addon then shows the age as
    unknown, never fresh). The newest scan of the database is never used."""
    db = two_markets(tmp_path)
    compute(db, START + 30 * HOUR)
    db.conn.execute("UPDATE item_kpis SET snapshot_at = NULL WHERE scope = ?", (A,))
    db.conn.commit()
    data = be.collect(db.conn, REGION, now=START + 31 * HOUR)
    assert "marketSnapshotAt" not in data["markets"][A]
    assert data["markets"][H]["marketSnapshotAt"] == START + 9 * HOUR
    lua = be.to_lua(data)
    assert "  snapshotTimes = true," in lua
    a_line = next(line for line in lua.splitlines() if line.startswith('    ["pve_alliance"]'))
    h_line = next(line for line in lua.splitlines() if line.startswith('    ["pve_horde"]'))
    assert "marketSnapshotAt" not in a_line
    assert f"marketSnapshotAt = {START + 9 * HOUR}," in h_line
    db.close()


def test_one_unknown_row_makes_the_market_unknown(tmp_path):
    db = two_markets(tmp_path)
    compute(db, START + 30 * HOUR)
    db.conn.execute("UPDATE item_kpis SET snapshot_at = NULL WHERE scope = ? AND item_id = ?",
                    (A, ORE))
    db.conn.commit()
    assert "marketSnapshotAt" not in markets(db, START + 31 * HOUR)[A]
    db.close()


def test_a_scan_time_after_the_run_is_not_believed():
    assert be._scan_of(100, 200) == 100
    assert be._scan_of(300, 200) == 200        # 100 s later: clock skew, the run's time
    late = 200 + int(be.CLOCK_TOLERANCE_H * 3600) + 1
    assert be._scan_of(late, 200) is None      # cannot be what the run read
    assert be._scan_of(None, 200) is None
    assert be._scan_of(0, 200) is None
    assert be._scan_of("x", 200) is None


def test_migration_33_adds_the_column_and_keeps_every_row_unknown(tmp_path):
    path = tmp_path / "history.db"
    db = two_markets(tmp_path)
    compute(db, START + 30 * HOUR)
    stats = dbfiles.schema_of(db.conn, "item_kpis")
    # a version 32 database: no snapshot_at
    db.conn.execute(f"ALTER TABLE {stats}.item_kpis DROP COLUMN snapshot_at")
    db.conn.execute("UPDATE meta SET value='32' WHERE key='schema_version'")
    db.conn.commit()
    before = db.conn.execute("SELECT * FROM item_kpis ORDER BY 1, 2, 3, 4").fetchall()
    db.close()
    db = HistoryDB(path)                                  # first start of the new app
    assert migrations.version(db.conn) == migrations.latest() >= 33
    after = db.conn.execute("SELECT * FROM item_kpis ORDER BY 1, 2, 3, 4").fetchall()
    assert len(after) == len(before)
    cols = [r[1] for r in db.conn.execute("PRAGMA table_info(item_kpis)")]
    assert "snapshot_at" in cols
    assert {r[cols.index("snapshot_at")] for r in after} == {None}
    data = be.collect(db.conn, REGION, now=START + 31 * HOUR)
    assert all("marketSnapshotAt" not in m for m in data["markets"].values())
    assert re.search(r"snapshotTimes = true", be.to_lua(data))
    compute(db, START + 32 * HOUR)                        # the next run fills it in
    assert markets(db, START + 33 * HOUR)[A]["marketSnapshotAt"] == START + 9 * HOUR
    db.close()
