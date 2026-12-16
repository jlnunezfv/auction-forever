"""Evidence foundation (10G.2-A, docs/audit/27 §17.2): imports the rows of
Price Broker Forever's diagnostic rings into the app's database, so test
evidence no longer needs a manual copy of the saved file.

What the rings are (Price Broker 2.4.1+ `buyTrace`, 2.5.0+ `eventTrace`):
rings of at most RING_CAP rows in PriceBrokerForeverDB, each row
`{ at = <wall time, s>, t = <GetTime(), s since client start>, ev = <name>,
... }`. The oldest row is dropped, silently, when a ring passes its cap.

What they do NOT carry: an install, session or sequence id. So:

* Identity is a **content fingerprint**: sha256 of (source, ring, at, t, ev,
  canonical payload), provenance `legacy_ring`, identity `content`. It is not
  an exact event identity: two identical events in the same second with the
  same GetTime() and values merge into one row (counted as `merged_rows`).
  No install, session or sequence id is invented.
* Repeated imports are idempotent: the same saved-file content adds nothing
  (one ev_trace_import row per file content and ring), and a row seen again in
  a later file is counted as repeated, not stored twice.
* Losses are reported, never repaired:
    ring_full            the ring was at its cap: the game was evicting rows
    gap                  ring full and its oldest row is newer than the newest
                         row of the previous import: rows in between may have
                         been evicted before any import saw them
    before_first_import  first import of this ring and the ring is full:
                         earlier rows are unknown
    older_file           the newest row is older than the previous import's
                         newest (a restored or older file)
    inconsistent         not full, yet newer than the previous import with
                         nothing in common (the ring should have kept them)
* Two rows with the same source, ring, at, t and event but different values
  are a conflict (ev_trace_conflict); both are kept.
* Losses this cannot see: rows captured after the last save of the game
  (a crash or power loss before SavedVariables is written leaves no trace).

The import reads only; it never writes to the game's files.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from pathlib import Path

IMPORT_VERSION = "10g2a-1"
PROVENANCE = "legacy_ring"
IDENTITY = "content"
RINGS = ("eventTrace", "buyTrace")
RING_CAP = {"eventTrace": 300, "buyTrace": 300}  # Diag.MAX_EVENTS, Buy.MAX_TRACE
KNOWN = ("at", "t", "ev")


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _list(v) -> list:
    if isinstance(v, list):
        return v
    if isinstance(v, dict):  # a Lua array with holes comes back as a dict
        return [v[k] for k in sorted(v, key=lambda x: (not isinstance(x, int), str(x)))]
    return []


def _plain(v):
    """A JSON-safe copy (Lua tables as lists/dicts with string keys)."""
    if isinstance(v, dict):
        return {str(k): _plain(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_plain(x) for x in v]
    return v


def canonical_payload(row: dict) -> str:
    rest = {str(k): _plain(v) for k, v in row.items() if k not in KNOWN}
    return json.dumps(rest, sort_keys=True, separators=(",", ":"), default=str)


def source_of(path: Path) -> str:
    """The WTF account folder name of a saved file
    (...\\WTF\\Account\\<ACCOUNT>\\SavedVariables\\PriceBrokerForever.lua),
    else the file name."""
    p = Path(path)
    if p.parent.name.lower() == "savedvariables" and p.parent.parent.name:
        return p.parent.parent.name
    return p.name


def parse_row(row) -> dict | None:
    """(at, t, ev, payload) of a ring row, or None when malformed."""
    if not isinstance(row, dict):
        return None
    at, ev, t = row.get("at"), row.get("ev"), row.get("t")
    if isinstance(at, bool) or not isinstance(at, (int, float)) or not isinstance(ev, str) \
            or not ev:
        return None
    if t is not None and (isinstance(t, bool) or not isinstance(t, (int, float))):
        return None
    return {"at": int(at), "t": float(t) if t is not None else None, "ev": ev,
            "payload": canonical_payload(row)}


def fingerprint(source: str, ring: str, r: dict) -> str:
    t = "" if r["t"] is None else repr(r["t"])
    return _sha("\x1f".join((source, ring, str(r["at"]), t, r["ev"], r["payload"])))


def import_ring(conn: sqlite3.Connection, source: str, ring: str, rows: list,
                file_sha256: str, now: int | None = None) -> dict:
    """Import one ring of one saved file. Returns what the import found (also
    stored in ev_trace_import). Idempotent per (source, ring, file content)."""
    now = int(time.time() if now is None else now)
    import_id = _sha("\x1f".join((source, ring, file_sha256)))
    done = conn.execute("SELECT rows, new_rows, loss FROM ev_trace_import WHERE import_id=?",
                        (import_id,)).fetchone()
    if done:
        return {"import_id": import_id, "ring": ring, "already_imported": True,
                "rows": done[0], "new_rows": 0, "loss": done[2]}
    parsed, malformed = [], 0
    for row in rows:
        r = parse_row(row)
        if r is None:
            malformed += 1
        else:
            parsed.append(r)
    anomalies = sum(1 for a, b in zip(parsed, parsed[1:]) if b["at"] < a["at"])
    prev = conn.execute(
        "SELECT newest_at, oldest_at FROM ev_trace_import WHERE source=? AND ring=? AND"
        " newest_at IS NOT NULL ORDER BY newest_at DESC, imported_at DESC LIMIT 1",
        (source, ring)).fetchone()
    new = repeated = merged = conflicts = 0
    seen: set = set()
    for r in parsed:
        fp = fingerprint(source, ring, r)
        if fp in seen:
            merged += 1
            continue
        seen.add(fp)
        if conn.execute("SELECT 1 FROM ev_trace WHERE fingerprint=?", (fp,)).fetchone():
            repeated += 1
            continue
        same = conn.execute(
            "SELECT fingerprint FROM ev_trace WHERE source=? AND ring=? AND at=? AND ev=? AND"
            " ((t IS NULL AND ? IS NULL) OR t = ?)",
            (source, ring, r["at"], r["ev"], r["t"], r["t"])).fetchall()
        for (other,) in same:
            a, b = sorted((other, fp))
            cur = conn.execute("INSERT OR IGNORE INTO ev_trace_conflict VALUES (?, ?, ?, ?, ?,"
                               " ?, ?)", (a, b, source, ring, r["at"], r["ev"], now))
            conflicts += cur.rowcount
        conn.execute(
            "INSERT INTO ev_trace (fingerprint, source, ring, at, t, ev, payload, provenance,"
            " identity, import_version, first_import, first_seen_at) VALUES (?, ?, ?, ?, ?, ?,"
            " ?, ?, ?, ?, ?, ?)",
            (fp, source, ring, r["at"], r["t"], r["ev"], r["payload"], PROVENANCE, IDENTITY,
             IMPORT_VERSION, import_id, now))
        new += 1
    oldest = min((r["at"] for r in parsed), default=None)
    newest = max((r["at"] for r in parsed), default=None)
    full = len(rows) >= RING_CAP.get(ring, 300)
    loss, detail = _loss(prev, oldest, newest, full, repeated)
    notes = []
    if detail:
        notes.append(detail)
    if merged:
        notes.append(f"{merged} identical row(s) in this file kept once (content identity)")
    if anomalies:
        notes.append(f"{anomalies} row(s) older than the row before them")
    conn.execute(
        "INSERT INTO ev_trace_import VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,"
        " ?)",
        (import_id, source, ring, file_sha256, now, IMPORT_VERSION, len(rows), new, repeated,
         merged, malformed, conflicts, anomalies, oldest, newest, int(full), loss,
         "; ".join(notes) or None))
    return {"import_id": import_id, "ring": ring, "already_imported": False, "rows": len(rows),
            "new_rows": new, "repeated_rows": repeated, "merged_rows": merged,
            "malformed": malformed, "conflicts": conflicts, "order_anomalies": anomalies,
            "oldest_at": oldest, "newest_at": newest, "ring_full": full, "loss": loss}


def _loss(prev, oldest, newest, full, repeated) -> tuple:
    if newest is None:
        return None, ""
    if prev is None:
        if full:
            return "before_first_import", ("first import with the ring full: rows evicted"
                                           " before it are unknown")
        return None, ""
    prev_newest, _prev_oldest = prev
    if newest < prev_newest:
        return "older_file", "the newest row is older than the previous import's newest row"
    if oldest is not None and oldest > prev_newest:
        if full:
            return "gap", ("ring full and nothing in common with the previous import: rows"
                           " between them may have been evicted unseen")
        if repeated == 0:
            return "inconsistent", ("ring not full yet nothing in common with the previous"
                                    " import")
    return None, ""


def import_file(conn: sqlite3.Connection, raw: dict, path: Path, data: bytes,
                now: int | None = None) -> list[dict]:
    """Import both rings of one parsed saved file (`raw` = PriceBrokerForeverDB,
    `data` = the file's bytes). Runs in the caller's transaction."""
    sha = hashlib.sha256(data).hexdigest()
    source = source_of(path)
    return [import_ring(conn, source, ring, _list(raw.get(ring)), sha, now) for ring in RINGS]


def summary(conn: sqlite3.Connection) -> dict:
    """Counts for the Validation Center (read-only)."""
    try:
        rings = conn.execute(
            "SELECT source, ring, COUNT(*), MIN(at), MAX(at) FROM ev_trace GROUP BY 1, 2"
            " ORDER BY 1, 2").fetchall()
        imports = conn.execute(
            "SELECT source, ring, COUNT(*), MAX(imported_at), SUM(malformed), SUM(conflicts),"
            " SUM(merged_rows), SUM(ring_full), SUM(loss IS NOT NULL) FROM ev_trace_import"
            " GROUP BY 1, 2 ORDER BY 1, 2").fetchall()
        losses = conn.execute(
            "SELECT source, ring, imported_at, loss, detail FROM ev_trace_import WHERE loss IS"
            " NOT NULL ORDER BY imported_at DESC LIMIT 20").fetchall()
        marks = conn.execute(
            "SELECT source, ring, at, payload FROM ev_trace WHERE ev = 'mark' ORDER BY at DESC"
            " LIMIT 50").fetchall()
    except sqlite3.OperationalError:
        return {"available": False}
    return {
        "available": True,
        "provenance": PROVENANCE, "identity": IDENTITY, "import_version": IMPORT_VERSION,
        "rings": [{"source": s, "ring": r, "rows": n, "oldest_at": a, "newest_at": b}
                  for s, r, n, a, b in rings],
        "imports": [{"source": s, "ring": r, "imports": n, "last_import_at": last,
                     "malformed": m or 0, "conflicts": c or 0, "merged_rows": g or 0,
                     "imports_with_ring_full": f or 0, "imports_with_loss": lo or 0}
                    for s, r, n, last, m, c, g, f, lo in imports],
        "losses": [{"source": s, "ring": r, "imported_at": at, "loss": lo, "detail": d}
                   for s, r, at, lo, d in losses],
        "marks": [{"source": s, "ring": r, "at": at, "payload": json.loads(p)}
                  for s, r, at, p in marks],
        "note": "legacy ring rows: content identity, not exact event identity; rows saved"
                " after the last write of the game's file cannot be seen",
    }
