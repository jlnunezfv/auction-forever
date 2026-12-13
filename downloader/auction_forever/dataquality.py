"""Read-only data-quality report (Phase 0 audit, docs/audit/02_DATA_QUALITY_REPORT.md).

Measures how complete and how trustworthy the data behind every model is:
snapshot coverage, how disappearances were labelled (sold / expired /
unknown / cancelled), auctions that came back after being ended, in-game
scan matching, mail reconciliation, own posts never seen by the API, the
stored sale check, item metadata and the gold-ledger session clock.

It never writes. Run it on a consistent copy, never on the live files that
the app is writing (the daily backups in <data>/backups are such copies):

    python -m auction_forever.dataquality <data>/backups 20261212-121944

The report is printed as Markdown. Nothing here changes how the app prices,
buys or sells.
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

SESSION_GAP_S = 1800  # activity proxy: consecutive ledger rows <= 30 min apart


def open_backup(folder: Path, stamp: str) -> sqlite3.Connection:
    """history-, stats- and addon-<stamp>.db opened immutable and read-only.

    Refuses files that have a -wal beside them: those are live databases, and
    an immutable read of a live WAL database sees an inconsistent picture."""
    paths = {part: folder / f"{part}-{stamp}.db" for part in ("history", "stats", "addon")}
    for path in paths.values():
        if not path.exists():
            raise FileNotFoundError(path)
        if Path(str(path) + "-wal").exists():
            raise RuntimeError(f"{path.name} has a -wal file: copy it first, never read it live")

    def uri(path: Path) -> str:
        return f"file:{path.as_posix()}?mode=ro&immutable=1"

    conn = sqlite3.connect(uri(paths["history"]), uri=True)
    conn.execute(f"ATTACH '{uri(paths['stats'])}' AS stats")
    conn.execute(f"ATTACH '{uri(paths['addon'])}' AS addon")
    conn.execute("PRAGMA temp_store=memory")
    return conn


def _one(conn: sqlite3.Connection, sql: str, args=()) -> tuple:
    row = conn.execute(sql, args).fetchone()
    return tuple(row) if row else ()


def _share(part, whole) -> float | None:
    return part / whole if whole else None


def snapshot_coverage(conn: sqlite3.Connection) -> list[dict]:
    """Per house: snapshots, span, gaps over 2 h and mass disappearances."""
    out = []
    houses = conn.execute("SELECT DISTINCT region, house_id FROM snapshots").fetchall()
    for region, house in houses:
        rows = conn.execute("SELECT taken_at, auctions, ended_auctions FROM snapshots"
                            " WHERE region = ? AND house_id = ? ORDER BY taken_at",
                            (region, house)).fetchall()
        times = [r[0] for r in rows]
        gaps = [b - a for a, b in zip(times, times[1:])]
        span_h = (times[-1] - times[0]) / 3600 if len(times) > 1 else 0.0
        out.append({
            "region": region, "house_id": house, "snapshots": len(times),
            "first": times[0] if times else None, "last": times[-1] if times else None,
            "span_hours": span_h,
            "hourly_coverage": _share(len(times) - 1, span_h) if span_h else None,
            "median_gap_min": sorted(gaps)[len(gaps) // 2] / 60 if gaps else None,
            "gaps_over_2h": sum(g > 7200 for g in gaps),
            "hours_in_gaps_over_2h": sum(g for g in gaps if g > 7200) / 3600,
            "mass_disappearances": sum(1 for r in rows if r[2] and r[1] and r[2] > 0.3 * r[1]),
        })
    return out


def outcome_mix(conn: sqlite3.Connection) -> dict:
    """How ended auctions were labelled, in auctions and units (one pass)."""
    rows = conn.execute(
        "SELECT outcome, COALESCE(cancel_signal, ''), COUNT(*), SUM(start_quantity),"
        " SUM(CASE WHEN outcome = 'unknown' THEN start_quantity * p_sold END),"
        " SUM(outcome = 'unknown' AND p_sold IS NULL),"
        " SUM(last_seen >= ended_at), SUM(sold_quantity > start_quantity)"
        " FROM auctions WHERE ended_at IS NOT NULL GROUP BY 1, 2").fetchall()
    mix: dict = {}
    total_n = total_units = reappeared = oversold = unknown_weighted = no_clock = 0
    for outcome, signal, n, units, weighted, nulls, back, over in rows:
        label = outcome if not signal else f"{outcome}/{signal}"
        mix[label] = {"auctions": n, "units": units or 0}
        total_n += n
        total_units += units or 0
        reappeared += back or 0
        oversold += over or 0
        unknown_weighted += weighted or 0
        no_clock += nulls or 0
    genuine = mix.get("sold", {}).get("units", 0)
    cancelled = sum(v["units"] for k, v in mix.items() if k.startswith("sold/"))
    unknown = mix.get("unknown", {})
    return {
        "by_label": mix, "ended_auctions": total_n, "ended_units": total_units,
        "unknown_auction_share": _share(unknown.get("auctions", 0), total_n),
        "unknown_unit_share": _share(unknown.get("units", 0), total_units),
        "unknown_weighted_units": unknown_weighted,
        "unknown_without_clock": no_clock,
        "unknown_share_of_model_demand": _share(unknown_weighted, genuine + unknown_weighted),
        "cancel_share_of_vanished_units": _share(cancelled, genuine + cancelled),
        "reappeared_after_end": reappeared,
        "sold_more_than_listed": oversold,
    }


def scan_matching(conn: sqlite3.Connection) -> dict:
    """In-game scan rows matched 1:1, ambiguous or not found in the API."""
    scans = {r[0]: r[1:] for r in conn.execute(
        "SELECT status, COUNT(*), SUM(auction_count), SUM(matched), SUM(ambiguous),"
        " SUM(unmatched) FROM addon_scans GROUP BY 1")}
    complete = scans.get("complete", (0, 0, 0, 0, 0))
    rows = complete[2:]
    total = sum(x or 0 for x in rows)
    units = {r[0]: r[1] or 0 for r in conn.execute(
        "SELECT match, SUM(quantity) FROM addon_auctions GROUP BY 1")}
    all_units = sum(units.values())
    return {
        "scans": {k: v[0] for k, v in scans.items()},
        "rows": total,
        "matched_share": _share(rows[0] or 0, total),
        "ambiguous_share": _share(rows[1] or 0, total),
        "not_found_share": _share(rows[2] or 0, total),
        "matched_unit_share": _share(units.get("matched", 0), all_units),
    }


def mail_reconciliation(conn: sqlite3.Connection) -> dict:
    """Mail results: completeness and links to API auctions."""
    by = {r[0]: r[1:] for r in conn.execute(
        "SELECT outcome, COUNT(*), SUM(auction_id IS NOT NULL), SUM(item_id IS NULL)"
        " FROM my_auction_results GROUP BY 1")}
    n = sum(v[0] for v in by.values())
    linked = sum(v[1] or 0 for v in by.values())
    return {
        "mails": {k: v[0] for k, v in by.items()},
        "linked_to_api_auction": linked, "link_share": _share(linked, n),
        "without_item": sum(v[2] or 0 for v in by.values()),
    }


def own_posts_vs_api(conn: sqlite3.Connection) -> dict:
    """Own posts with a game auction id: how the API labelled them, and how
    many never appeared in any hourly snapshot. One lookup per house, so the
    auctions primary key (region, house_id, auction_id) is used, not a scan."""
    n, with_id = _one(conn, "SELECT COUNT(*), SUM(auction_id IS NOT NULL) FROM my_posts")
    posts = conn.execute("SELECT region, auction_id FROM my_posts"
                         " WHERE auction_id IS NOT NULL").fetchall()
    houses = [r[0] for r in conn.execute("SELECT DISTINCT house_id FROM snapshots")]
    labels: dict = {}
    p_unknown = []
    for region, auction_id in posts:
        found = None
        for house in houses:
            found = conn.execute("SELECT outcome, p_sold FROM auctions WHERE region = ?"
                                 " AND house_id = ? AND auction_id = ?",
                                 (region, house, auction_id)).fetchone()
            if found:
                break
        label = (found[0] or "still listed") if found else "never in API"
        labels[label] = labels.get(label, 0) + 1
        if found and found[0] == "unknown" and found[1] is not None:
            p_unknown.append(found[1])
    return {"posts": n, "with_game_id": with_id or 0, "api_label": labels,
            "mean_p_sold_of_unknown": sum(p_unknown) / len(p_unknown) if p_unknown else None}


def stored_sale_check(conn: sqlite3.Connection) -> dict:
    """The sale check rows the statistics stored (guess -> mail truth)."""
    rows = conn.execute("SELECT part, cases, value2, detail FROM kpi_checks"
                        " WHERE kind = 'sale_check'").fetchall()
    return {r[0]: {"cases": r[1], "factor": r[2], "detail": r[3]} for r in rows}


def item_metadata(conn: sqlite3.Connection) -> dict:
    n, no_class = _one(conn, "SELECT COUNT(*), SUM(item_class IS NULL) FROM items")
    return {"items": n, "without_class": no_class or 0, "share": _share(no_class or 0, n)}


def ledger_sessions(conn: sqlite3.Connection) -> dict:
    """Login/logout balance and an activity-based hours proxy."""
    rows = conn.execute("SELECT character, at, source FROM gold_ledger"
                        " ORDER BY character, at, seq").fetchall()
    logins = sum(r[2] == "login" for r in rows)
    logouts = sum(r[2] == "logout" for r in rows)
    active = 0
    for prev, cur in zip(rows, rows[1:]):
        if prev[0] == cur[0] and cur[1] - prev[1] <= SESSION_GAP_S:
            active += cur[1] - prev[1]
    return {"rows": len(rows), "logins": logins, "logouts": logouts,
            "activity_hours_proxy": active / 3600}


SECTIONS = (("Snapshot coverage", snapshot_coverage), ("Outcome labels", outcome_mix),
            ("In-game scan matching", scan_matching), ("Mail reconciliation", mail_reconciliation),
            ("Own posts vs API", own_posts_vs_api), ("Stored sale check", stored_sale_check),
            ("Item metadata", item_metadata), ("Gold ledger sessions", ledger_sessions))


def run(conn: sqlite3.Connection) -> dict:
    out = {}
    for title, fn in SECTIONS:
        try:
            out[title] = fn(conn)
        except sqlite3.OperationalError as e:  # a table missing in an old backup
            out[title] = {"error": str(e)}
    return out


def _fmt(v) -> str:
    if isinstance(v, float):
        return f"{v:.4f}"
    return str(v)


def to_markdown(report: dict) -> str:
    lines = ["# Auction Forever data-quality report", ""]
    for title, body in report.items():
        lines += [f"## {title}", ""]
        items = body if isinstance(body, list) else [body]
        for item in items:
            for k, v in item.items():
                lines.append(f"- {k}: {_fmt(v)}")
            lines.append("")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("folder", type=Path, help="folder with the backup files")
    ap.add_argument("stamp", help="backup stamp, e.g. 20261212-121944")
    args = ap.parse_args(argv)
    conn = open_backup(args.folder, args.stamp)
    try:
        print(to_markdown(run(conn)))
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
