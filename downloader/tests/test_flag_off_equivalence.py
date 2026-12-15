"""PR 110 review P1-58: with history.REAPPEAR_FIX off, this code gives the
same database, rollups, statistics and Data.lua projection as the previous
main commit, on frozen inputs (tests/flag_off_scenario.py). The golden
digests were made by that commit's code
(docs/audit/evidence/pr10b_flag_off_golden.py); the only difference
allowed is the additive table auction_reopenings (empty here)."""

import json
import sqlite3
from pathlib import Path

import flag_off_scenario
from auction_forever import history

GOLDEN = Path(__file__).parent / "data" / "flag_off_golden.json"


def test_the_flag_off_equals_the_previous_main_commit(tmp_path, monkeypatch):
    monkeypatch.setattr(history, "REAPPEAR_FIX", False)
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    ours = flag_off_scenario.run(tmp_path / "history.db")
    assert golden["commit"].startswith("fd7a9a2")
    assert set(ours) == set(golden["digests"])
    assert {k: v for k, v in ours.items() if golden["digests"][k] != v} == {}
    c = sqlite3.connect(tmp_path / "history.db")
    assert c.execute("SELECT COUNT(*) FROM auction_reopenings").fetchone()[0] == 0
    c.close()


def test_the_scenario_holds_the_cases_it_is_for(tmp_path, monkeypatch):
    monkeypatch.setattr(history, "REAPPEAR_FIX", False)
    flag_off_scenario.run(tmp_path / "history.db")
    c = sqlite3.connect(tmp_path / "history.db")
    again, oversold, variants = c.execute(
        "SELECT SUM(last_seen >= ended_at), SUM(sold_quantity > start_quantity),"
        " COUNT(DISTINCT variant_id) FROM auctions").fetchone()
    c.close()
    assert again > 10 and oversold > 0 and variants >= 2


def test_with_the_flag_on_the_same_story_holds_every_invariant(tmp_path, monkeypatch):
    """Prevention on the frozen story, then a historical repair of what it
    left (nothing) and the incremental rollups against a full rebuild."""
    from auction_forever import kpis, lifecycle
    monkeypatch.setattr(history, "REAPPEAR_FIX", True)
    flag_off_scenario.run(tmp_path / "history.db")
    db = history.HistoryDB(tmp_path / "history.db")
    inv = lifecycle.invariants(db.conn, "eu")
    kinds = dict(db.conn.execute("SELECT kind, COUNT(*) FROM auction_reopenings GROUP BY 1"))
    incremental = _rollups(db.conn)
    kpis.reset_rollups(db.conn)
    for region, house in db.conn.execute("SELECT DISTINCT region, house_id FROM snapshots"
                                         ).fetchall():
        kpis.update_rollups(db.conn, region, house)
    full = _rollups(db.conn)
    db.close()
    assert kinds.get("prevented", 0) > 10 and kinds.get("identity_conflict", 0) >= 1
    assert inv["ended_then_seen_again"] == 0 and inv["sold_more_than_listed"] == 0
    assert inv["negative_hourly_sales"] == 0 and inv["open_with_outcome"] == 0
    assert incremental == full


def _rollups(conn):
    return {t: [tuple(round(x, 9) if isinstance(x, float) else x for x in r)
                for r in conn.execute(f"SELECT * FROM {t} ORDER BY 1, 2, 3, 4, 5, 6")]
            for t in ("kpi_daily", "kpi_hours", "kpi_to_sell")}
