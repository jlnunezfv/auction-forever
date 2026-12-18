"""10G.4-B (docs/audit/42): which won auction mails a real Scanner file still
holds, and what the app would store and link, without writing anything real.

    python docs/audit/evidence/pr10g4b_won_mails_check.py \
        --scanner <AuctionForeverScanner.lua> [--scanner <kept copy> ...] \
        [--db <history.db>] [--region eu] [--json out.json]

The Scanner files and the database are opened read only (the database with
mode=ro, WAL included; immutable=1 only as a fallback). The purchases (my_buys, not paper)
and the item names are copied into a new scratch database in a temporary
folder, where wonmails.import_won runs exactly as in the app. Prints the
won mails per file, the new / duplicate counts of a repeated import, and the
link state and reason of every mail.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "downloader"))

from auction_forever import ingame, wonmails  # noqa: E402
from auction_forever.ingame import _cuts  # noqa: E402
from auction_forever.history import HistoryDB  # noqa: E402


def _ro(path: Path) -> sqlite3.Connection:
    """Read only, WAL included (mode=ro); immutable=1 (WAL ignored) only when
    the folder cannot hold the -shm file."""
    try:
        conn = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
        conn.execute("SELECT 1 FROM sqlite_master LIMIT 1")
        return conn
    except sqlite3.Error:
        return sqlite3.connect(f"file:{path.as_posix()}?immutable=1", uri=True)


def _copy_purchases(src_db: Path, dst: sqlite3.Connection, region: str, names: set) -> int:
    addon = src_db.with_name("addon.db")
    src = _ro(addon if addon.exists() else src_db)
    rows = src.execute("SELECT id, region, market, character, bought_at, item_id, suffix,"
                       " quantity, unit_price, source, paper FROM my_buys WHERE region=?"
                       " AND paper=0", (region,)).fetchall()
    dst.executemany("INSERT INTO my_buys (id, region, market, character, bought_at, item_id,"
                    " suffix, quantity, unit_price, source, paper)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?,?)", rows)
    hist = _ro(src_db)
    for name in names:   # the names the mails carry, for mails without an item link
        # the names the app resolves with (ingame._ids_named), the base name of a
        # random-suffix item ("X of the Bear") included
        bases = {name} | {name[:i] for i in _cuts(name)}
        for base in bases:
            for db, table in ((hist, "items"), (src, "game_items"), (hist, "wowhead_names")):
                try:
                    found = db.execute(f"SELECT item_id, name FROM {table} WHERE name=?"
                                       " COLLATE NOCASE", (base,)).fetchall()
                except sqlite3.OperationalError:   # table not in that file
                    continue
                dst.executemany("INSERT OR IGNORE INTO items (item_id, name, fetched_at)"
                                " VALUES (?,?,0)", found)
    dst.commit()
    return len(rows)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scanner", action="append", required=True, type=Path)
    ap.add_argument("--db", type=Path)
    ap.add_argument("--region", default="eu")
    ap.add_argument("--json", type=Path)
    a = ap.parse_args()
    out: dict = {"files": [], "region": a.region}
    found = []
    for path in a.scanner:
        data = path.read_bytes()
        try:
            _s, mails = ingame.load_file(data, frozenset(), lost={})
        except ValueError:
            _s, mails = ingame.load_file(data, frozenset(), salvage=True, lost={})
        won = [m for m in mails if m.outcome == "won"]
        sha = hashlib.sha256(data).hexdigest()
        out["files"].append({"path": str(path), "sha256": sha, "mails": len(mails),
                             "by_outcome": {o: sum(m.outcome == o for m in mails)
                                            for o in sorted({m.outcome for m in mails})},
                             "won": len(won),
                             "won_first": min((m.received_at for m in won), default=None),
                             "won_last": max((m.received_at for m in won), default=None),
                             "won_without_item_id": sum(m.item_id is None for m in won)})
        found += [(m, sha, str(path)) for m in won]
    with tempfile.TemporaryDirectory() as tmp:
        db = HistoryDB(Path(tmp) / "history.db")
        conn = db.conn
        if a.db:
            out["purchases_copied"] = _copy_purchases(a.db, conn, a.region,
                                                      {m.item_name for m, _s, _p in found})
        out["first_import_new"] = wonmails.import_won(conn, found, a.region)
        out["repeated_import_new"] = wonmails.import_won(conn, found, a.region)
        out["stored"] = conn.execute("SELECT COUNT(*) FROM my_won_mails").fetchone()[0]
        out["second_reads_skipped"] = conn.execute(
            "SELECT COUNT(*) FROM my_mail_skipped").fetchone()[0]
        out["summary"] = {k: v for k, v in wonmails.summary(conn, a.region).items()
                          if k != "unlinked_rows"}
        out["mails"] = [dict(zip(("character", "received_at", "item_id", "item_name",
                                  "quantity", "gross", "state", "reason", "candidates",
                                  "source_path"), r)) for r in conn.execute(
            "SELECT character, received_at, item_id, item_name, quantity, gross, link_state,"
            " link_reason, candidates, source_path FROM my_won_mails ORDER BY received_at")]
        db.close()
    text = json.dumps(out, indent=1, default=str)
    if a.json:
        a.json.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
