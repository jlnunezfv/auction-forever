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
    # report 44: the added flip support columns hold nothing in this story (no flip)
    assert all(v is None for vals in flag_off_scenario.LAST_ADDED.values() for v in vals)
    # D1 safety change (PR 10F): the sale check's total rows record the
    # diagnostic (raw, candidate, applied, status) in their detail; with that
    # detail written as before, every table is the previous main's.
    assert {k: v for k, v in ours.items() if golden["digests"][k] != v} \
        in ({}, {"stats.kpi_checks": ours["stats.kpi_checks"]})
    db = history.HistoryDB(tmp_path / "history.db")
    details = _legacy_sale_check_detail(db.conn)
    assert flag_off_scenario.digest(db.conn)["stats.kpi_checks"] \
        == golden["digests"]["stats.kpi_checks"]
    assert all(d["applied"] == 1.0 and d["candidate"] is None for d in details.values())
    assert db.conn.execute("SELECT COUNT(*) FROM auction_reopenings").fetchone()[0] == 0
    db.close()


def _legacy_sale_check_detail(conn) -> dict:
    """The sale check's total rows' detail (one per market) rewritten as the
    code before the D1 safety change wrote it; returns the new details."""
    rows = conn.execute("SELECT region, scope, detail FROM kpi_checks"
                        " WHERE kind = 'sale_check' AND part = 'total'").fetchall()
    assert len(rows) == 2       # one market per faction
    out = {}
    for region, scope, detail in rows:
        d = out[scope] = json.loads(detail)
        conn.execute("UPDATE kpi_checks SET detail = ? WHERE region = ? AND scope = ?"
                     " AND kind = 'sale_check' AND part = 'total'",
                     (json.dumps({"true_sold": d["true_sold"],
                                  "counted_sold": d["counted_sold"]}), region, scope))
    return out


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
