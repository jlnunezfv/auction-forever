"""Evidence foundation (10G.2-A, docs/audit/27 §17.2, docs/audit/28): imports
the rows of Price Broker Forever's diagnostic rings into the app's database,
so test evidence no longer needs a manual copy of the saved file.

What the rings are (Price Broker 2.4.1+ `buyTrace`, 2.5.0+ `eventTrace`):
Lua arrays of at most RING_CAP rows in PriceBrokerForeverDB, each row
`{ at = <wall time, s>, t = <GetTime(), s since client start>, ev = <name>,
... }`. New rows are appended at the end; past the cap the oldest row is
removed from the front, silently.

What they do NOT carry: an install, session or sequence id. So:

* Identity is a **content fingerprint** (sha256 of source, ring, at, t, ev and
  the canonical payload), provenance `legacy_ring`, identity `content`. It is
  never an exact event identity: two identical events in the same second with
  the same GetTime() and values have the same fingerprint. Their multiplicity
  is kept as positions (ev_trace_members), not as invented identities.
* Each saved file is one **observation** of each ring (ev_trace_import), with
  its ordered **membership** (ev_trace_members: Lua positions -> content ids;
  ev_trace_rejected: position, reason and bounded text of a malformed row).
  What a given file contained can therefore be rebuilt. Identical
  memberships are stored once (same_membership_as).
* **Continuity** is judged by membership, not by clocks: the observation is
  compared, in order, with the ring's head (the newest accepted observation).
  CONTINUITY lists the outcomes. A continuation (the head's rows, minus some
  evicted at the front, then new rows) is consistent with no loss between the
  two observations; it is not proof of completeness. A full ring with no
  overlap, a first observation of a full ring, an emptied ring and a ring with
  nothing in common with its head flag a POSSIBLE loss, never a count of lost
  events. Older or restored files never become the head.
* Two contents with the same source, ring, at, t and event are a POSSIBLE
  content collision (ev_trace_collision): both are kept.
* What this can never see: rows captured after the last write of the game's
  file (a crash before SavedVariables is written leaves no trace).

The processing state of each saved file (ev_file_state) is independent of the
app's other imports of that file: an evidence import that failed is tried
again on the same, unchanged file (up to MAX_ATTEMPTS), and a new
IMPORT_VERSION imports again files an older app already processed.

The import reads only; it never writes to the game's files.
"""

from __future__ import annotations

import hashlib
import json
import math
import sqlite3
import time
from pathlib import Path

IMPORT_VERSION = "10g2a-2"
PROVENANCE = "legacy_ring"
IDENTITY = "content"
RINGS = ("eventTrace", "buyTrace")
RING_CAP = {"eventTrace": 300, "buyTrace": 300}  # Diag.MAX_EVENTS, Buy.MAX_TRACE
KNOWN = ("at", "t", "ev")
MAX_ATTEMPTS = 3          # failed attempts on one unchanged file before giving up
RAW_LIMIT = 300           # characters kept of a malformed row
AT_MIN, AT_MAX = 1_072_915_200, 4_102_444_800   # 2004-01-01 .. 2100-01-01 (plausible wall times)
# The ring that counts /pbf mark (Core.lua writes every mark to both rings:
# Buy.Trace("mark", {note=...}) and Diag.Record("mark", note)). buyTrace has
# held marks since 2.4.1, the first version with /pbf mark. The eventTrace
# copies are kept as evidence and never paired with them by time.
MARK_RING = "buyTrace"

# continuity -> (possible loss, description)
CONTINUITY = {
    "first": (False, "first observation of this ring, not full"),
    "first_full": (True, "first observation with the ring full: earlier rows may have been"
                         " evicted before any import"),
    "identical": (False, "same rows as the head observation"),
    "appended": (False, "the head's rows, then new rows (consistent with no loss)"),
    "appended_with_eviction": (False, "the head's rows minus some evicted at the front of a"
                                      " full ring (already imported), then new rows"),
    "partial_disappearance": (False, "rows of the head are gone from the front of a ring that"
                                     " is not full, but newer rows follow (taken as the head,"
                                     " reported as an anomaly)"),
    "no_overlap_full": (True, "ring full and nothing in common with the head: rows between"
                              " the two may have been evicted unseen"),
    "no_overlap": (True, "ring not full yet nothing in common with the head (reset, other"
                         " file or loss)"),
    "ring_emptied": (True, "the ring is empty but its head had rows: a reset, or a partial or"
                           " restored file; not taken as the head"),
    "ambiguous_subset": (False, "only some of the head's rows, in order, and nothing newer: a"
                                " partial or restored file looks the same; not taken as the"
                                " head"),
    "refilled_after_empty": (False, "new rows after an observed empty ring (the possible loss"
                                    " was flagged at the emptying)"),
    "older_or_restored": (False, "an older or restored file: not taken as the head"),
    "reordered": (False, "shares rows with the head but not as a continuation: not taken as"
                         " the head"),
    "clock_ambiguous": (False, "nothing in common with the head and older by the wall clock:"
                               " not taken as the head"),
    "unavailable": (False, "the ring is absent or not a table in this file"),
}


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _plain(v):
    """A JSON-safe copy (Lua tables as lists/dicts with string keys)."""
    if isinstance(v, dict):
        return {str(k): _plain(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_plain(x) for x in v]
    return v


def canonical_payload(row: dict) -> str:
    """Canonical JSON of a row's other fields. Raises ValueError when a value
    is not JSON-safe (nan, inf)."""
    rest = {str(k): _plain(v) for k, v in row.items() if k not in KNOWN}
    return json.dumps(rest, sort_keys=True, separators=(",", ":"), allow_nan=False,
                      default=str)


def source_of(path: Path, file_sha256: str = "") -> tuple[str, str]:
    """(source key, kind) of a saved file. A file inside
    ...\\WTF\\Account\\<ACCOUNT>\\SavedVariables\\ is keyed by that account
    folder's full path (two installations or accounts never mix). Any other
    file, such as a copy, has no established account or installation: it is
    `unknown:<file sha>` (kind unknown), never merged with another copy."""
    p = Path(str(path).replace("\\", "/"))
    if p.parent.name.lower() == "savedvariables" and p.parent.parent.name \
            and p.parent.parent.parent.name.lower() == "account":
        # as_posix: the same key on Windows and elsewhere (str() of a Windows
        # path uses backslashes, which split the account folder from its label)
        return p.parent.parent.as_posix(), "wtf_account"
    return f"unknown:{file_sha256[:16]}", "unknown"


def source_label(source: str) -> str:
    """The account folder name to show (or the unknown key)."""
    if source.startswith("unknown:"):
        return source
    # both separators: a key written by an older build on Windows kept backslashes
    return source.replace("\\", "/").rstrip("/").split("/")[-1]


def read_ring(value) -> tuple[str, list[tuple[int, object]], int, list[str]]:
    """(state, [(position, row)], holes, anomalies) of a ring as parsed from
    Lua. State: absent (nil), malformed (not a table), empty, rows. Positions
    are the Lua array indexes (1-based), in numeric order; missing indexes are
    holes; non-integer keys are a structural anomaly (not imported)."""
    if value is None:
        return "absent", [], 0, []
    if isinstance(value, list):
        items = [(i + 1, v) for i, v in enumerate(value) if v is not None]
        holes = sum(1 for v in value if v is None)
        return ("rows" if value else "empty"), items, holes, []
    if isinstance(value, dict):
        ints = sorted(k for k in value if isinstance(k, int) and not isinstance(k, bool)
                      and k >= 1)
        other = len(value) - len(ints)
        anomalies = [f"{other} non-array key(s) in the ring (not imported)"] if other else []
        if not ints:
            return ("empty" if not value else "malformed"), [], 0, anomalies
        holes = ints[-1] - len(ints)
        return "rows", [(k, value[k]) for k in ints], holes, anomalies
    return "malformed", [], 0, [f"the ring is a {type(value).__name__}, not a table"]


def _finite(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def parse_row(row) -> tuple[dict | None, str | None]:
    """((at, t, ev, payload), None) of a ring row, or (None, problem)."""
    if not isinstance(row, dict):
        return None, "not a table"
    at, ev, t = row.get("at"), row.get("ev"), row.get("t")
    if not _finite(at) or at is None:
        return None, "at missing or not a finite number"
    if isinstance(at, float) and not at.is_integer():
        return None, "at is fractional (never truncated)"
    if not AT_MIN <= at <= AT_MAX:
        return None, "at outside 2004..2100"
    if not isinstance(ev, str) or not ev:
        return None, "ev missing"
    if t is not None and not _finite(t):
        return None, "t not a finite number"
    try:
        payload = canonical_payload(row)
    except (ValueError, TypeError) as exc:
        return None, f"payload not JSON-safe ({exc})"
    return {"at": int(at), "t": float(t) if t is not None else None, "ev": ev,
            "payload": payload}, None


def _raw_text(row) -> str:
    try:
        text = repr(row)
    except Exception:  # never fails the import
        text = "<unprintable>"
    if len(text) > RAW_LIMIT:
        text = text[:RAW_LIMIT] + f"... ({len(text)} chars, sha256 {_sha(text)[:16]})"
    return text


def fingerprint(source: str, ring: str, r: dict) -> str:
    t = "" if r["t"] is None else repr(r["t"])
    return _sha("\x1f".join((source, ring, str(r["at"]), t, r["ev"], r["payload"])))


def membership(conn: sqlite3.Connection, import_id: str) -> list[dict]:
    """What one observation (one ring of one saved file) contained, in order:
    position, then the fingerprint or the rejected row's reason and text."""
    row = conn.execute("SELECT same_membership_as FROM ev_trace_import WHERE import_id=?",
                       (import_id,)).fetchone()
    ref = row[0] if row and row[0] else import_id
    m = conn.execute("SELECT positions, ids FROM ev_trace_members WHERE import_id=?",
                     (ref,)).fetchone()
    if m is None:
        return []
    positions, ids = json.loads(m[0]), json.loads(m[1])
    fps = dict(conn.execute(f"SELECT id, fingerprint FROM ev_trace WHERE id IN"
                            f" ({','.join('?' * len(set(i for i in ids if i)))})",
                            [i for i in set(ids) if i]).fetchall()) if any(ids) else {}
    rejected = {p: (pr, raw) for p, pr, raw in conn.execute(
        "SELECT pos, problem, raw FROM ev_trace_rejected WHERE import_id=?", (ref,))}
    return [{"pos": p, "fingerprint": fps.get(i) if i else None,
             "problem": None if i else rejected.get(p, (None, None))[0],
             "raw": None if i else rejected.get(p, (None, None))[1]}
            for p, i in zip(positions, ids)]


def _member_ids(conn: sqlite3.Connection, import_id: str) -> list[int]:
    """Ordered content ids of an observation's valid rows."""
    row = conn.execute("SELECT same_membership_as FROM ev_trace_import WHERE import_id=?",
                       (import_id,)).fetchone()
    ref = row[0] if row and row[0] else import_id
    m = conn.execute("SELECT ids FROM ev_trace_members WHERE import_id=?", (ref,)).fetchone()
    return [i for i in json.loads(m[0]) if i] if m else []


def _head(conn: sqlite3.Connection, source: str, ring: str):
    return conn.execute(
        "SELECT import_id, newest_at FROM ev_trace_import WHERE source=? AND ring=? AND"
        " became_head=1 ORDER BY rowid DESC LIMIT 1", (source, ring)).fetchone()


def classify(head: list | None, head_newest: int | None, new: list,
             newest: int | None, full: bool, seen_before: bool,
             after_empty: bool = False) -> tuple[str, int, bool]:
    """(continuity, overlap with the head, becomes head) of an observation
    `new` against the head's ordered membership. `seen_before`: every row of
    `new` was already stored by an earlier import. `after_empty`: the ring's
    latest observation was an emptied ring.

    Only a demonstrated continuation replaces the head: the head's rows (or,
    in a full ring, its tail) followed by NEW rows. An observation that holds
    only some of the head's rows and nothing newer (a contraction, an empty
    ring) is ambiguous (a restored or partial file looks the same) and never
    replaces it (review P0-92b)."""
    if head is None:
        if not new:
            return "first", 0, True
        return ("first_full" if full else "first"), 0, True
    if not new:
        return ("ring_emptied", 0, False) if head else ("identical", 0, True)
    if new == head:
        return "identical", len(new), True
    if not head:  # the head was an empty ring: everything here is new
        return ("no_overlap_full" if full else "appended"), 0, True
    n = len(new)
    if n < len(head) and any(head[s:s + n] == new for s in range(len(head) - n + 1)):
        return "ambiguous_subset", n, False
    # forward: head[i:] is a prefix of new and new rows follow
    for i in range(len(head)):
        k = len(head) - i
        if k < len(new) and new[:k] == head[i:]:
            if i == 0:
                return "appended", k, True
            return ("appended_with_eviction" if full else "partial_disappearance"), k, True
    # backward: new is older (its suffix starts the head)
    for j in range(len(new)):
        k = len(new) - j
        if k <= len(head) and new[j:] == head[:k]:
            return "older_or_restored", k, False
    shared = len(set(head) & set(new))
    if shared:
        return "reordered", shared, False
    if seen_before:
        return "older_or_restored", 0, False
    if newest is not None and head_newest is not None and newest < head_newest:
        return "clock_ambiguous", 0, False
    if after_empty and not full:
        return "refilled_after_empty", 0, True
    return ("no_overlap_full" if full else "no_overlap"), 0, True


def import_ring(conn: sqlite3.Connection, source: str, ring: str, value, file_sha256: str,
                now: int | None = None, source_kind: str = "wtf_account",
                file_path: str | None = None, mtime_ns: str | None = None) -> dict:
    """Import one ring (the parsed Lua value) of one saved file as one
    observation. Runs in the caller's transaction. Idempotent per (source,
    ring, file content)."""
    now = int(time.time() if now is None else now)
    # the import version is part of the identity: a new version interprets the
    # file again (a new observation); an earlier one is never rewritten
    import_id = _sha("\x1f".join((source, ring, file_sha256, IMPORT_VERSION)))
    done = conn.execute("SELECT positions, continuity, possible_loss FROM ev_trace_import"
                        " WHERE import_id=?", (import_id,)).fetchone()
    if done:
        return {"import_id": import_id, "ring": ring, "already_imported": True,
                "positions": done[0], "new_rows": 0, "continuity": done[1],
                "possible_loss": bool(done[2])}
    state, items, holes, anomalies = read_ring(value)
    rejected: list[tuple[int, str, str]] = []
    parsed: list[tuple[int, dict, str]] = []
    for pos, row in items:
        r, problem = parse_row(row)
        if r is None:
            rejected.append((pos, problem or "malformed", _raw_text(row)))
        else:
            parsed.append((pos, r, fingerprint(source, ring, r)))
    malformed = len(rejected)
    order_anomalies = sum(1 for a, b in zip(parsed, parsed[1:]) if b[1]["at"] < a[1]["at"])
    dup = len(parsed) - len({fp for _p, _r, fp in parsed})
    new = repeated = collisions = 0
    ids: dict[str, int] = {}
    next_id = conn.execute("SELECT COALESCE(MAX(id), 0) FROM ev_trace").fetchone()[0]
    for _pos, r, fp in parsed:
        if fp in ids:
            continue
        old = conn.execute("SELECT id FROM ev_trace WHERE fingerprint=?", (fp,)).fetchone()
        if old:
            ids[fp] = old[0]
            repeated += 1
            continue
        same = conn.execute(
            "SELECT fingerprint FROM ev_trace WHERE source=? AND ring=? AND at=? AND ev=? AND"
            " ((t IS NULL AND ? IS NULL) OR t = ?)",
            (source, ring, r["at"], r["ev"], r["t"], r["t"])).fetchall()
        for (other,) in same:
            a, b = sorted((other, fp))
            cur = conn.execute("INSERT OR IGNORE INTO ev_trace_collision VALUES (?, ?, ?, ?, ?,"
                               " ?, ?, 'possible_content_collision')",
                               (a, b, source, ring, r["at"], r["ev"], now))
            collisions += cur.rowcount
        next_id += 1
        ids[fp] = next_id
        conn.execute(
            "INSERT INTO ev_trace (fingerprint, id, source, ring, at, t, ev, payload,"
            " provenance, identity, import_version, first_import, first_seen_at) VALUES (?, ?,"
            " ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (fp, next_id, source, ring, r["at"], r["t"], r["ev"], r["payload"], PROVENANCE,
             IDENTITY, IMPORT_VERSION, import_id, now))
        new += 1
    order = [ids[fp] for _p, _r, fp in parsed]
    by_pos = {p: ids[fp] for p, _r, fp in parsed}
    positions_list = [p for p, _row in items]
    ids_list = [by_pos.get(p) for p in positions_list]
    oldest = min((r["at"] for _p, r, _f in parsed), default=None)
    newest = max((r["at"] for _p, r, _f in parsed), default=None)
    positions = len(items)
    full = positions >= RING_CAP.get(ring, 300)
    head = _head(conn, source, ring)
    head_id = head[0] if head else None
    if state in ("absent", "malformed"):
        continuity, overlap, becomes = "unavailable", 0, False
        if head_id and _member_ids(conn, head_id):
            anomalies.append(f"ring {state} in this file although an earlier observation had"
                             " rows")
    else:
        last = conn.execute("SELECT continuity FROM ev_trace_import WHERE source=? AND ring=?"
                            " AND ring_state IN ('empty', 'rows') ORDER BY rowid DESC LIMIT 1",
                            (source, ring)).fetchone()
        continuity, overlap, becomes = classify(
            _member_ids(conn, head_id) if head_id else None, head[1] if head else None, order,
            newest, full, bool(order) and new == 0, bool(last and last[0] == "ring_emptied"))
    if order_anomalies:
        anomalies.append(f"{order_anomalies} row(s) with a wall time older than the row before")
    if holes:
        anomalies.append(f"{holes} missing position(s) in the Lua array")
    if malformed:
        anomalies.append(f"{malformed} malformed row(s) (kept as rejected text)")
    if dup:
        anomalies.append(f"{dup} position(s) repeat a content of this file (kept as positions,"
                         " no identity invented)")
    if collisions:
        anomalies.append(f"{collisions} possible content collision(s)")
    if becomes and head and head[1] is not None and continuity != "identical" \
            and any(r["at"] < head[1] for _p, r, _f in parsed[overlap:]):
        anomalies.append("new rows older by the wall clock than the head's newest row")
    if continuity == "partial_disappearance":
        anomalies.append("rows left the front of a ring that is not full")
    if continuity in ("ambiguous_subset", "ring_emptied"):
        anomalies.append("ambiguous: fewer rows than the head and nothing newer; the head is"
                         " kept, this observation is stored as found")
    membership_sha = _sha(json.dumps([positions_list, [
        fp for _p, _r, fp in parsed], rejected], separators=(",", ":")))
    same_as = conn.execute(
        "SELECT COALESCE(same_membership_as, import_id) FROM ev_trace_import WHERE"
        " membership_sha=? LIMIT 1", (membership_sha,)).fetchone()
    loss = CONTINUITY[continuity][0]
    conn.execute(
        "INSERT INTO ev_trace_import (import_id, source, source_kind, ring, file_sha256,"
        " file_path, file_mtime_ns, imported_at, import_version, ring_state, positions,"
        " valid_rows, new_rows, repeated_any, overlap_head, duplicate_positions, malformed,"
        " holes, collisions, order_anomalies, oldest_at, newest_at, ring_full, membership_sha,"
        " same_membership_as, head_before, became_head, continuity, possible_loss, anomalies,"
        " detail) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,"
        " ?, ?, ?, ?, ?, ?, ?, ?)",
        (import_id, source, source_kind, ring, file_sha256, file_path, mtime_ns, now,
         IMPORT_VERSION, state, positions, len(parsed), new, repeated, overlap, dup, malformed,
         holes, collisions, order_anomalies, oldest, newest, int(full), membership_sha,
         same_as[0] if same_as else None, head_id, int(becomes), continuity, int(loss),
         json.dumps(anomalies), CONTINUITY[continuity][1]))
    if not same_as:
        conn.execute("INSERT INTO ev_trace_members VALUES (?, ?, ?)",
                     (import_id, json.dumps(positions_list), json.dumps(ids_list)))
        conn.executemany("INSERT INTO ev_trace_rejected VALUES (?, ?, ?, ?)",
                         [(import_id, *x) for x in rejected])
    return {"import_id": import_id, "ring": ring, "already_imported": False,
            "ring_state": state, "positions": positions, "valid_rows": len(parsed),
            "new_rows": new, "repeated_any": repeated, "overlap_head": overlap,
            "duplicate_positions": dup, "malformed": malformed, "holes": holes,
            "collisions": collisions, "order_anomalies": order_anomalies,
            "oldest_at": oldest, "newest_at": newest, "ring_full": full,
            "continuity": continuity, "possible_loss": loss, "became_head": becomes,
            "anomalies": anomalies}


def import_file(conn: sqlite3.Connection, raw: dict, path: Path, data: bytes,
                now: int | None = None, mtime_ns: str | None = None) -> list[dict]:
    """Import both rings of one parsed saved file (`raw` = PriceBrokerForeverDB,
    `data` = the file's bytes). Runs in the caller's transaction."""
    sha = hashlib.sha256(data).hexdigest()
    source, kind = source_of(path, sha)
    return [import_ring(conn, source, ring, raw.get(ring), sha, now, kind, str(path), mtime_ns)
            for ring in RINGS]


# ---- processing state per saved file (P0-91) --------------------------------

def due(conn: sqlite3.Connection, path: str, mtime_ns: str) -> bool:
    """True when the evidence of this file still has to be imported: never
    done, the file changed, the import version changed, the last read of the
    file failed, or an earlier attempt on this same file failed fewer than
    MAX_ATTEMPTS times."""
    try:
        st = conn.execute("SELECT mtime_ns, import_version, status, attempts, read_error FROM"
                          " ev_file_state WHERE path=?", (path,)).fetchone()
    except sqlite3.OperationalError:
        return False
    if st is None or st[0] != mtime_ns or st[1] != IMPORT_VERSION or st[4]:
        return True
    return st[2] == "error" and st[3] < MAX_ATTEMPTS


def _state(conn, key: str, now: int, **cols) -> None:
    """Upsert one file's processing state; columns not given are kept (the
    last successful import survives later failures)."""
    if conn.execute("SELECT 1 FROM ev_file_state WHERE path=?", (key,)).fetchone() is None:
        conn.execute("INSERT INTO ev_file_state (path, mtime_ns, import_version, status,"
                     " attempts, last_attempt_at) VALUES (?, '', ?, 'never', 0, ?)",
                     (key, IMPORT_VERSION, now))
    sets = ", ".join(f"{k}=?" for k in cols)
    conn.execute(f"UPDATE ev_file_state SET {sets} WHERE path=?", (*cols.values(), key))


def record_read_failure(conn: sqlite3.Connection, path: Path, error: str,
                        now: int | None = None) -> None:
    """The saved file could not be read (missing, locked, permissions). Kept
    apart from the last successful import, which stays as it was: evidence
    imported earlier is never shown as verified from the current file.
    Cleared by the next successful read (due() is true meanwhile)."""
    now = int(time.time() if now is None else now)
    _state(conn, str(path), now, read_error=str(error)[:500], read_error_at=now)


def import_saved_file(conn: sqlite3.Connection, path: Path, mtime_ns: str, data: bytes,
                      raw: dict | None, read_error: str | None = None,
                      now: int | None = None) -> dict:
    """Import the evidence of one saved file and record its processing state.
    The rows and the `ok` state are written in one savepoint, so the state
    says complete only once the caller commits them together. A failure rolls
    the rows back and records the error (attempts counted per file, mtime and
    version); the last successful import is kept; the caller's other imports
    are not touched."""
    now = int(time.time() if now is None else now)
    key = str(path)
    sha = hashlib.sha256(data).hexdigest()
    prev = conn.execute("SELECT mtime_ns, import_version, attempts FROM ev_file_state WHERE"
                        " path=?", (key,)).fetchone()
    attempts = prev[2] if prev and prev[0] == mtime_ns and prev[1] == IMPORT_VERSION else 0
    source = source_of(path, sha)[0]
    if not conn.in_transaction:
        conn.execute("BEGIN")  # so RELEASE does not commit: the caller commits
    conn.execute("SAVEPOINT evidence_file")
    try:
        if raw is None:
            raise ValueError(f"the file could not be read: {read_error or 'unknown error'}")
        found = import_file(conn, raw, path, data, now, mtime_ns)
        _state(conn, key, now, source=source, mtime_ns=mtime_ns, file_sha256=sha,
               import_version=IMPORT_VERSION, status="ok", attempts=attempts, error=None,
               last_attempt_at=now, completed_at=now, read_error=None, read_error_at=None,
               last_ok_at=now, last_ok_sha256=sha, last_ok_version=IMPORT_VERSION)
        conn.execute("RELEASE SAVEPOINT evidence_file")
    except Exception as exc:  # recorded, retried; never stops the other imports
        conn.execute("ROLLBACK TO SAVEPOINT evidence_file")
        conn.execute("RELEASE SAVEPOINT evidence_file")
        attempts += 1
        status = "gave_up" if attempts >= MAX_ATTEMPTS else "error"
        _state(conn, key, now, source=source, mtime_ns=mtime_ns, file_sha256=sha,
               import_version=IMPORT_VERSION, status=status, attempts=attempts,
               error=str(exc)[:500], last_attempt_at=now, completed_at=None,
               read_error=None, read_error_at=None)
        return {"status": status, "attempts": attempts, "error": str(exc)}
    return {"status": "ok", "rings": {r["ring"]: {k: r.get(k) for k in (
        "positions", "new_rows", "continuity", "possible_loss", "already_imported")}
        for r in found}}


# ---- read-only views ---------------------------------------------------------

def marks(conn: sqlite3.Connection, limit: int = 50) -> dict:
    """/pbf marks counted once, from MARK_RING; the copies in the other ring
    are reported apart and never paired by time (no exact identity)."""
    canon = [{"source": source_label(s), "at": at, "payload": json.loads(p)} for s, at, p in
             conn.execute("SELECT source, at, payload FROM ev_trace WHERE ring=? AND ev='mark'"
                          " ORDER BY at DESC LIMIT ?", (MARK_RING, limit))]
    counts = dict(conn.execute("SELECT ring, COUNT(*) FROM ev_trace WHERE ev='mark' GROUP BY"
                               " ring").fetchall())
    return {"ring": MARK_RING, "count": counts.get(MARK_RING, 0),
            "copies_other_ring": sum(n for r, n in counts.items() if r != MARK_RING),
            "latest": canon,
            "note": "every /pbf mark is written to both rings; counted once from"
                    f" {MARK_RING}, the other copies kept but not paired by time"}


def summary(conn: sqlite3.Connection) -> dict:
    """Counts for the Validation Center (read-only). `available` False when
    the tables do not exist; `files` empty when nothing was imported yet."""
    try:
        files = [dict(zip(("path", "source", "status", "attempts", "error", "last_attempt_at",
                           "completed_at", "import_version", "read_error", "read_error_at",
                           "last_ok_at", "last_ok_version"), r)) for r in conn.execute(
            "SELECT path, source, status, attempts, error, last_attempt_at, completed_at,"
            " import_version, read_error, read_error_at, last_ok_at, last_ok_version"
            " FROM ev_file_state ORDER BY path")]
        for f in files:
            f["source"] = source_label(f["source"] or "")
        rings = conn.execute(
            "SELECT source, ring, COUNT(*), MIN(at), MAX(at) FROM ev_trace GROUP BY 1, 2"
            " ORDER BY 1, 2").fetchall()
        imports = conn.execute(
            "SELECT source, ring, COUNT(*), MAX(imported_at), SUM(malformed), SUM(collisions),"
            " SUM(duplicate_positions), SUM(ring_full), SUM(possible_loss), SUM(holes),"
            " SUM(anomalies != '[]'), SUM(ring_state IN ('absent', 'malformed'))"
            " FROM ev_trace_import GROUP BY 1, 2 ORDER BY 1, 2").fetchall()
        problems = conn.execute(
            "SELECT source, ring, imported_at, continuity, possible_loss, anomalies, detail"
            " FROM ev_trace_import WHERE possible_loss=1 OR anomalies != '[]'"
            " ORDER BY imported_at DESC, rowid DESC LIMIT 20").fetchall()
        heads = conn.execute(
            "SELECT source, ring, continuity, positions, imported_at FROM ev_trace_import i"
            " WHERE became_head=1 AND rowid = (SELECT MAX(rowid) FROM ev_trace_import j WHERE"
            " j.source=i.source AND j.ring=i.ring AND j.became_head=1) ORDER BY 1, 2").fetchall()
        size = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in (
            "ev_trace", "ev_trace_import", "ev_trace_members", "ev_trace_rejected",
            "ev_trace_collision")}
        mk = marks(conn)
    except sqlite3.OperationalError:
        return {"available": False}
    return {
        "available": True,
        "provenance": PROVENANCE, "identity": IDENTITY, "import_version": IMPORT_VERSION,
        "files": files,
        "rings": [{"source": source_label(s), "ring": r, "rows": n, "oldest_at": a,
                   "newest_at": b} for s, r, n, a, b in rings],
        "imports": [{"source": source_label(s), "ring": r, "imports": n, "last_import_at": last,
                     "malformed": m or 0, "collisions": c or 0, "duplicate_positions": d or 0,
                     "imports_with_ring_full": f or 0, "imports_with_possible_loss": lo or 0,
                     "holes": h or 0, "imports_with_anomalies": an or 0,
                     "imports_ring_unavailable": un or 0}
                    for s, r, n, last, m, c, d, f, lo, h, an, un in imports],
        "heads": [{"source": source_label(s), "ring": r, "continuity": c, "positions": p,
                   "imported_at": at} for s, r, c, p, at in heads],
        "problems": [{"source": source_label(s), "ring": r, "imported_at": at,
                      "continuity": c, "possible_loss": bool(lo),
                      "anomalies": json.loads(an), "detail": d}
                     for s, r, at, c, lo, an, d in problems],
        "marks": mk,
        "storage": size,
        "note": "legacy ring rows: content identity, not exact event identity; continuity"
                " judged by membership, never an exact count of lost events; no possible"
                " loss found does not mean the evidence is complete; rows saved after the"
                " last write of the game's file cannot be seen",
    }
