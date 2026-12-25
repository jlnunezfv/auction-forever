"""Frozen inputs for the old-versus-new flag-off equivalence (PR 110 review
P1-58). Uses only what the code before PR 10B already had, so that the
same function runs under the previous main commit (the golden digests in
tests/data/flag_off_golden.json, made by
docs/audit/evidence/pr10b_flag_off_golden.py) and under this code with
history.REAPPEAR_FIX off (tests/test_flag_off_equivalence.py).

A seeded story of two houses over 40 hourly pictures: auctions missed by
one picture and listed again (the A2-01 case), partial purchases while
listed again, an id listed again with another item, variants, suffixes,
long gaps (unknown and expired ends), then the rollups, the statistics
and the Data.lua projection."""

from __future__ import annotations

import hashlib
import json
import random
from datetime import datetime, timedelta, timezone

T0 = datetime(2026, 11, 29, 10, 5, tzinfo=timezone.utc)
TIMES = ("SHORT", "MEDIUM", "LONG", "VERY_LONG")
# 10G.2-A adds evidence tables (ev_trace*, test_result_hist seeded with the
# earlier in-game results) and 10G.2-B the Test Center tables (tc_*):
# additive, read by no statistic or export; 10G.2-C the evidence packages,
# reviews and acceptances (tc_package, tc_review, tc_acceptance), likewise.
SKIP_TABLES = ("meta", "kpi_rollup_state", "auction_reopenings", "lifecycle_baseline",
               "sqlite_sequence", "ev_trace", "ev_trace_import", "ev_trace_members",
               "ev_trace_rejected",
               "ev_trace_collision", "ev_file_state", "test_result_hist", "tc_event", "tc_run",
               "tc_run_rev", "tc_def", "tc_conflict", "tc_rejected", "tc_file_state", "tc_plan",
               "tc_package", "tc_review", "tc_acceptance",
               "sync_import_log", "sync_publish_log",   # 10G.2-D: additive history
               "my_won_mails",   # 10G.4-B: purchase evidence, read by no statistic or export
               "buy_exclusions",  # report 45 B1: additive, empty in this story (no removal)
               "list_sync",   # report 45 C1: revisions of the lists and of Data.lua written
               "auto_spend_state", "buy_audit")   # report 45 B2a: additive, empty here
SKIP_COLUMNS = ("computed_at", "download_seconds", "changed_at", "started_at", "published_at",
                "available_at")
# item_kpis columns added after the golden commit (additive, report 44: the
# flips' recent support): left out of the digests, so the comparison checks
# that every column the golden knows is unchanged
ADDED_KPI_COLUMNS = ("flip_support", "flip_support_units", "flip_recent_units",
                     "flip_recent_median",
                     "flip_support_at")   # report 45 decision 12 (PR A2a)
# report 45 F9 (PR A0): the scan each market's statistics were computed from
# (additive; recorded by the run, not part of any figure the golden knows)
A0_KPI_COLUMNS = ("snapshot_at",)
LAST_ADDED: dict = {}   # their values in the last run(), per column
# other columns added after the golden commit (additive, report 45 PR A1: when
# a sell queue entry already posted was queued again), left out the same way
ADDED_COLUMNS = {"my_sell_queue": ("armed_at",),
                 # report 45 B2a: purchase ids and buy intents (additive, NULL here)
                 "my_buys": ("buy_uid", "intent_id", "auto", "sent_at", "total"),
                 "my_shopping": ("intent_id",)}


def _auction(aid, item, qty, time_left, price, bonus=None, suffix=None):
    d = {"id": aid, "item": {"id": item}, "quantity": qty, "time_left": time_left,
         "unit_price": price}
    if bonus:
        d["item"]["bonus_lists"] = bonus
    return d


def pictures(seed: int = 10) -> list[tuple[int, int, list[dict]]]:
    """[(house, hour, auctions)]: the same pictures every time."""
    rnd = random.Random(seed)
    out = []
    for house in (110, 111):
        live: dict[int, dict] = {}
        next_id = house * 1000
        for h in range(40):
            for _ in range(rnd.randint(2, 6)):          # new listings
                next_id += 1
                item = rnd.choice((2589, 2592, 4306, 7529))
                bonus = [rnd.choice((6, 7))] if item == 7529 else None
                live[next_id] = {"item": item, "qty": rnd.randint(1, 20),
                                 "time": rnd.choice(TIMES), "price": rnd.randint(50, 400),
                                 "bonus": bonus, "age": 0}
            pic = []
            for aid, x in sorted(live.items()):
                x["age"] += 1
                roll = rnd.random()
                if roll < 0.08 and x["qty"] > 1:
                    x["qty"] -= rnd.randint(1, x["qty"] - 1)    # partial purchase
                if roll > 0.9:
                    continue                                    # missed by this picture
                pic.append(_auction(aid, x["item"], x["qty"], x["time"], x["price"],
                                    x["bonus"]))
            gone = [aid for aid, x in live.items() if x["age"] > rnd.randint(2, 12)]
            for aid in gone:
                del live[aid]
            if h == 20:                                         # an id listed again as
                pic.append(_auction(house * 1000 + 1, 4306, 2, "LONG", 77))  # another item
            out.append((house, h + 8 * (h // 13), pic))     # a long pause sometimes
    return out


def run(db_path) -> dict:
    """Records the pictures, adds up the rollups, computes the statistics
    and the Data.lua projection. Returns the digest of every table."""
    from auction_forever import correctionimpact, kpis
    from auction_forever.downloader import House
    from pathlib import Path

    from auction_forever.history import HistoryDB
    db = HistoryDB(Path(db_path))
    houses = {110: House(110, "A", "alliance", 2), 111: House(111, "H", "horde", 2)}
    last = 0
    for house, h, pic in pictures():
        when = T0 + timedelta(hours=h)
        db.record("eu", houses[house], pic, when, f"lm{house}-{h}")
        last = max(last, int(when.timestamp()))
    kpis.prepare_kpis(db.conn)
    kpis.compute_kpis(db.conn, "eu", now=last, prepare=False)
    rows = correctionimpact.kpi_rows(db.conn, "eu")
    LAST_ADDED.clear()
    LAST_ADDED.update({c: [r.pop(c, None) for r in rows.values()] for c in ADDED_KPI_COLUMNS})
    for r in rows.values():
        for c in A0_KPI_COLUMNS:
            r.pop(c, None)
    out = digest(db.conn)
    out["statistics"] = _hash(sorted(rows.items()))
    out["export"] = _hash(sorted(correctionimpact.exported(rows).items()))
    db.close()
    return out


def _hash(value) -> str:
    return hashlib.sha256(json.dumps(_rounded(value), sort_keys=True,
                                     default=repr).encode()).hexdigest()


def _rounded(value):
    """Floats kept to 12 significant digits, at any depth and inside JSON
    text columns: the last bits of math.log,
    exp and pow differ between Linux and Windows (the Windows exe build runs
    these tests too), and a digest must not depend on them."""
    if isinstance(value, float):
        return float(f"{value:.12g}")
    if isinstance(value, str) and value[:1] in ("{", "["):
        try:                       # a JSON column (e.g. kpi_checks.detail)
            return ["json", _rounded(json.loads(value))]
        except ValueError:
            return value
    if isinstance(value, dict):
        return {k: _rounded(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_rounded(v) for v in value]
    return value


def digest(conn) -> dict:
    """sha256 of every table (all attached files) but the explicitly
    additive or wall-clock ones, rows sorted, wall-clock columns left out."""
    out = {}
    for schema in [r[1] for r in conn.execute("PRAGMA database_list")]:
        for (table,) in conn.execute(f"SELECT name FROM {schema}.sqlite_master WHERE"
                                     " type='table' ORDER BY name"):
            if table in SKIP_TABLES:
                continue
            cols = [r[1] for r in conn.execute(f"PRAGMA {schema}.table_info({table})")
                    if r[1] not in SKIP_COLUMNS
                    and not (table == "item_kpis"
                             and r[1] in ADDED_KPI_COLUMNS + A0_KPI_COLUMNS)
                    and r[1] not in ADDED_COLUMNS.get(table, ())]
            rows = sorted(tuple(round(x, 9) if isinstance(x, float) else x for x in r)
                          for r in conn.execute(f"SELECT {', '.join(cols)} FROM"
                                                f" {schema}.{table}"))
            out[f"{schema}.{table}"] = _hash([cols, rows])
    return out
