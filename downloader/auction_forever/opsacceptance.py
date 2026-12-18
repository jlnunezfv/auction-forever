"""10G.4-A: the first week of real use (operational acceptance reading,
report docs/audit/40). Read only.

The question, for every record the addons make during normal play: was it
saved, did it reach the app, was it stored once and unchanged, did the game
get its acknowledgement back, and, where the result is unknown, why?

Two sources, kept apart and both read only:

* the game's own files (``game_snapshot``): Price Broker's saved file
  (``PriceBrokerForeverDB.dj``: ring, overflow lines, interruptions), the
  Scanner's saved file (``scans``, ``mailResults``) and the app's Data.lua
  (``journalAck``, ``generatedAt``). Only the game holds the records it has
  not yet sent, the overflow lines and the Scanner's own "imported" flags;
* the app's database (``db_states``), when one is given: what was stored
  (``dj_*``, ``tc_*``, ``sync_*``, ``addon_scans``, ``my_posts``,
  ``mail_reconciliation``) and the independent detectors.

Each count comes with its denominator and with the rule that produced it
(``DETECTORS`` says what every detector measures and what it cannot see).
The states are: acknowledged, pending (with its age), lost (detected), lost
with a cause the addon counted, duplicate / conflict, unknown result (with
its cause) and not recorded by design. Nothing is ever "accepted" here: the
report ends with the criteria C1-C7 and their measured values, and the
Product Owner decides.

``BASELINE_CUTOFF`` is the publication of Price Broker 2.12.0 / Scanner
1.10.0 (the merge of PR 140). What the files held up to it is the read-only
baseline (``baseline``); the first week is read from it on.

Nothing here changes a price, a posting, a purchase, a scan, a receipt or an
acknowledgement, and no file is written except the report the CLI is asked
for.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sqlite3
import sys
import time
from collections import Counter
from pathlib import Path

from . import decisionjournal as dj
from .scan_reader import parse_saved_variables

REPORT_VERSION = "10g4a-1"
# The merge of PR 140 (main d6a86699): Price Broker 2.12.0 / Scanner 1.10.0
# published, 18-12-2026 07:14:07 UTC. The baseline ends here, the week starts.
BASELINE_CUTOFF = 1797578047
WINDOW_DAYS = 7
DAY = 86400

# Limits (the same as Sync & health where one exists)
IMPORT_LIMIT_H = 24.0        # C3: a record imported within this of being made
PUBLISH_LIMIT_H = 3.0        # synchealth.RECEIPT_WAIT_HOURS
OWN_AUCTION_TOLERANCE_S = 15 * 60   # a post record may be up to this after the scan saw it
LISTING_MAX_S = 48 * 3600    # the longest auction: a post older than this cannot be listed
MIN_SESSIONS = 3             # C7
MIN_DECISIONS = 30           # C7
IMPORTED_SHARE = 0.95        # C3

MAIL_KINDS = ("sold", "expired", "cancelled", "won")
OVERFLOW_BY_DESIGN = ("unsupported",)   # a capture this client cannot attribute

# The instrumentation each reading needs, and since when it exists. None:
# not available yet (10G.4-B). A criterion that needs a missing instrument is
# "not evaluable", never a pass.
INSTRUMENTS = {
    "journal_ring": ("Decision Journal ring, ids and overflow lines (Price Broker 2.10.0)",
                     "journal activation (activatedAt in the saved file)"),
    "journal_ack": ("journalAck in Data.lua (app 2.0.4xx with the journal)",
                    "journal activation"),
    "tev_receipt": ("Test Center evidence and receipt v2 (Price Broker 2.11.0)",
                    "first load of 2.11.0"),
    "scanner_scan_ack": ("Scanner scans and the app's note (rowsImported)", "always"),
    "scanner_mail_ack": ("Scanner sold / expired / cancelled mails and the app's note",
                         "always"),
    "won_mail_import": ("Won mails stored by the app as purchase evidence (10G.4-B, A-1)",
                        None),
    "build_id": ("Build identity in both addons (10G.4-B, A-2)", None),
    "journal_ack_loaded": ("The game records which journalAck it loaded (10G.4-B, I-1)", None),
}

# What each detector measures, its source and what it cannot see.
DETECTORS = {
    "journal_seq_gap": {
        "measures": "a seq number missing inside a journal session (neither in the ring nor"
                    " acknowledged) while a later one exists",
        "source": "game: dj.ring + Data.lua journalAck; app: dj_gap cause unknown",
        "blind_to": "records lost after the last seq of a session (a crash before the save):"
                    " nothing later shows the gap (I-2); sessions never saved at all",
    },
    "journal_overflow": {
        "measures": "records the addon could not write, counted by the addon with a cause",
        "source": "game: dj.overflow; app: dj_gap causes full / serialize / capture /"
                  " folded / unsupported",
        "blind_to": "nothing the addon did not count",
    },
    "journal_duplicate": {
        "measures": "the same id twice in the ring; the same id with another content"
                    " (dj_conflict)",
        "source": "game ring; app dj_conflict",
        "blind_to": "a copy under another id (ids are unique by construction)",
    },
    "journal_pending": {
        "measures": "a record in the ring that the Data.lua read does not acknowledge, with"
                    " its age at that Data.lua",
        "source": "game ring vs Data.lua journalAck",
        "blind_to": "whether the game loaded the acknowledgement (I-1, 10G.4-B); without the"
                    " database, whether a pending record was imported and not yet published",
    },
    "execution_unknown": {
        "measures": "a sent decision whose execution is not confirmed (awaiting, unknown,"
                    " failed, reversed)",
        "source": "game ring (decisions still in it); app dj_decision.exec_status (all"
                  " imported)",
        "blind_to": "on the game side, decisions already released from the ring",
    },
    "scan_state": {
        "measures": "each scan kept by the Scanner: complete and acknowledged, complete and"
                    " waiting, aborted or failed (with the Scanner's reason)",
        "source": "game: Scanner scans (status, reason, rowsImported); app addon_scans",
        "blind_to": "scans the Scanner no longer keeps (it keeps the newest 100)",
    },
    "mail_state": {
        "measures": "each mail result kept by the Scanner: acknowledged, waiting, or not"
                    " imported by design (won mails until A-1)",
        "source": "game: Scanner mailResults (imported); app my_auction_results /"
                  " my_mail_skipped",
        "blind_to": "mails the Scanner never read (mailbox not opened)",
    },
    "own_auction_without_post": {
        "measures": "an auction of one of your characters seen in an in-game scan with no"
                    " Price Broker post of the same character, item, stack and unit price in"
                    " the 48 h before it (+15 min)",
        "source": "app: addon_auctions.seller vs my_posts",
        "blind_to": "posts made with another addon or the default UI look the same as a lost"
                    " record (they are listed, not counted as lost); auctions no scan saw",
    },
    "sale_without_post": {
        "measures": "a sold mail that pairs with no post (latest reconciliation unknown)",
        "source": "app: mail_reconciliation + my_auction_results",
        "blind_to": "sales of auctions posted outside Price Broker look the same",
    },
    "purchase_without_buy_record": {
        "measures": "a won mail with no Buy record",
        "source": "needs the won mails (A-1, 10G.4-B)",
        "blind_to": "everything until A-1 is deployed: not measured",
    },
    "tev_receipt": {
        "measures": "Test Center records imported, receipt published and loaded (stages 4-7)",
        "source": "app: tc_event, sync_import_log, sync_publish_log, receipt records",
        "blind_to": "see Sync & health (report 33)",
    },
}


class OpsError(ValueError):
    """The input cannot be read: nothing is reported."""


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "surrogateescape")).hexdigest()


# ---- game files ---------------------------------------------------------------------------
def _block(text: str, name: str) -> str | None:
    """The Lua table ``name = { ... }`` at the top level of Data.lua (braces
    inside strings ignored)."""
    m = re.search(r"(?m)^\s*" + re.escape(name) + r"\s*=\s*\{", text)
    if not m:
        return None
    i, depth, quote = m.end() - 1, 0, None
    while i < len(text):
        c = text[i]
        if quote:
            if c == "\\":
                i += 1
            elif c == quote:
                quote = None
        elif c in "\"'":
            quote = c
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return text[m.start():i + 1].strip()
        i += 1
    return None


def read_acks(data_text: str) -> tuple[int | None, dict[str, dict[str, set[int]]]]:
    """(generatedAt, {install: {session: {seq}}}) of an app Data.lua."""
    m = re.search(r"generatedAt\s*=\s*(\d+)", data_text)
    gen = int(m.group(1)) if m else None
    block = _block(data_text, "journalAck")
    acks: dict[str, dict[str, set[int]]] = {}
    if block:
        table = parse_saved_variables(block).get("journalAck") or {}
        for inst, sessions in table.items():
            for sess, ranges in (sessions or {}).items():
                seqs = acks.setdefault(str(inst), {}).setdefault(str(sess), set())
                for part in str(ranges).split(","):
                    a, _, b = part.partition("-")
                    if a.isdigit():
                        seqs.update(range(int(a), int(b or a) + 1))
    return gen, acks


def session_start(session: str) -> int | None:
    """A journal session id starts with the hex time of the load."""
    head = str(session).split("-")[0]
    try:
        return int(head, 16)
    except ValueError:
        return None


def _list(v) -> list:
    if isinstance(v, list):
        return v
    if isinstance(v, dict):
        return [v[k] for k in sorted(v, key=lambda k: (not isinstance(k, int), str(k)))]
    return []


def game_snapshot(pbf_text: str, afs_text: str | None, data_text: str | None) -> dict:
    """Everything the report needs from the game's files, as plain data."""
    try:
        pb = parse_saved_variables(pbf_text).get("PriceBrokerForeverDB") or {}
    except Exception as exc:  # noqa: BLE001 - any unreadable file is refused whole
        raise OpsError(f"Price Broker saved file does not read: {exc}") from exc
    j = pb.get("dj") or {}
    records, malformed = [], []
    for raw in _list(j.get("ring")):
        try:
            if isinstance(raw, str) and raw.startswith("E"):
                r = dj.parse_exec(raw)
                records.append({"kind": f"E{r['v']}", "id": r["e"], "install": r["install"],
                                "session": r["session"], "seq": r["seq"], "at": r["t"],
                                "decision": r["d"], "result": r["r"], "hash": dj._hash(raw)})
            else:
                r = dj.parse(raw)
                records.append({"kind": f"D{r['v']}", "id": r["d"], "install": r["install"],
                                "session": r["session"], "seq": r["seq"], "at": r["t"],
                                "action": r["a"], "dispatch": r.get("ex"),
                                "addon": r.get("av"), "hash": dj._hash(raw)})
        except dj.Malformed as exc:
            malformed.append(str(exc))
    overflow = []
    for line in _list(j.get("overflow")):
        p = dj.parse_overflow(line)
        overflow.append({"session": p[0], "from": p[1], "to": p[2], "n": p[3], "cause": p[4]}
                        if p else {"session": None, "cause": "malformed", "n": 1})
    snap: dict = {"install": j.get("install"), "activated_at": j.get("activatedAt"),
            "loads": j.get("loads"), "interruptions": j.get("interruptions") or 0,
            "records": records, "malformed": malformed, "overflow": overflow,
            "open": len(j.get("open") or {}), "generated_at": None, "acks": {},
            "scans": [], "mails": [], "scanner_read": afs_text is not None,
            "data_read": data_text is not None}
    if data_text is not None:
        snap["generated_at"], snap["acks"] = read_acks(data_text)
    if afs_text is not None:
        try:
            sc = parse_saved_variables(afs_text).get("AuctionForeverScannerDB") or {}
        except Exception as exc:  # noqa: BLE001
            raise OpsError(f"Scanner saved file does not read: {exc}") from exc
        for s in _list(sc.get("scans")):
            if isinstance(s, dict):
                snap["scans"].append({"id": s.get("id"), "status": s.get("status"),
                                      "at": s.get("startedAt"), "reason": s.get("reason"),
                                      "imported": bool(s.get("rowsImported"))})
        for m in _list(sc.get("mailResults")):
            if isinstance(m, dict):
                kind = str(m.get("signature") or m.get("mailKey") or "").split("|")[0]
                kind = kind.split(":")[-1]
                snap["mails"].append({"kind": kind if kind in MAIL_KINDS else "other",
                                      "at": m.get("receivedAt"),
                                      "imported": bool(m.get("imported"))})
    return snap


def _in(at, since, until) -> bool:
    return at is not None and (since is None or at >= since) and (until is None or at < until)


def _age_h(gen, at):
    return None if gen is None or at is None else round((gen - at) / 3600.0, 1)


def game_states(snap: dict, since: int | None = None, until: int | None = None) -> dict:
    """The states of every family, from the game's files only."""
    gen = snap["generated_at"]
    acks = snap["acks"]
    recs = [r for r in snap["records"] if _in(r["at"], since, until)]
    # -- journal records
    by_id: dict[str, list[dict]] = {}
    for r in snap["records"]:
        by_id.setdefault(r["id"], []).append(r)
    dup_copies = sum(1 for v in by_id.values() if len(v) > 1 and len({x["hash"] for x in v}) == 1)
    dup_conflicts = sum(1 for v in by_id.values() if len({x["hash"] for x in v}) > 1)
    acked = [r for r in recs if r["seq"] in acks.get(r["install"], {}).get(r["session"], ())]
    pending = [r for r in recs if r not in acked]
    pend_age = sorted(a for a in (_age_h(gen, r["at"]) for r in pending) if a is not None)
    # sequence gaps per session (sessions started in the window)
    sessions: dict[tuple[str, str], set[int]] = {}
    for r in snap["records"]:
        sessions.setdefault((r["install"], r["session"]), set()).add(r["seq"])
    for inst, ss in acks.items():
        for sess, seqs in ss.items():
            sessions.setdefault((inst, sess), set()).update(seqs)
    covered: dict[str, list[tuple[int, int, str]]] = {}
    for o in snap["overflow"]:
        if o.get("session"):
            covered.setdefault(o["session"], []).append((o["from"], o["to"], o["cause"]))
    gaps_unknown: list[dict] = []
    gaps_overflow: list[dict] = []
    win_sessions = [k for k in sessions if _in(session_start(k[1]), since, until)]
    for inst, sess in win_sessions:
        seqs = sessions[(inst, sess)]
        for seq in range(1, max(seqs) + 1):
            if seq in seqs:
                continue
            cause = next((c for a, b, c in covered.get(sess, ()) if a <= seq <= b), None)
            (gaps_overflow if cause else gaps_unknown).append(
                {"session": sess, "seq": seq, "cause": cause or "unknown"})
    over = [o for o in snap["overflow"]
            if o.get("session") is None or _in(session_start(o["session"]), since, until)]
    design = [o for o in over if str(o["cause"]).split(":")[0] in OVERFLOW_BY_DESIGN]
    by_design = {"lines": len(design), "records": sum(o.get("n") or 1 for o in design),
                 "causes": dict(Counter(o["cause"] for o in design))}
    lost_counted: Counter = Counter()   # records, by cause (an overflow line counts n)
    for o in over:
        if str(o["cause"]).split(":")[0] not in OVERFLOW_BY_DESIGN:
            lost_counted[str(o["cause"]).split(":")[0]] += o.get("n") or 1
    # -- executions of sent decisions still in the ring
    results: dict[str, set[str]] = {}
    for r in snap["records"]:
        if r["kind"].startswith("E"):
            results.setdefault(r["decision"], set()).add(r["result"])
    sent = [r for r in recs if r["kind"].startswith("D") and r.get("dispatch") == "sent"]
    exec_classes: Counter = Counter()
    for r in sent:
        res = results.get(r["id"], set())
        exec_classes["confirmed" if "confirmed" in res else
                     ("failed" if "failed" in res else
                      ("unknown" if "unknown" in res else "awaiting_evidence"))] += 1
    also = Counter(x for r in sent for x in results.get(r["id"], ()) if x != "confirmed"
                   and "confirmed" in results.get(r["id"], ()))
    kinds = Counter(r["kind"] for r in recs)
    journal = {
        "denominator": "journal records made in the window and still in the game's ring",
        "made_in_ring": len(recs), "by_kind": dict(sorted(kinds.items())),
        "acknowledged": len(acked), "pending": len(pending),
        "pending_oldest_h": pend_age[-1] if pend_age else None,
        "pending_over_limit": sum(1 for a in pend_age if a > PUBLISH_LIMIT_H),
        "sessions": len(win_sessions),
        "decisions": sum(v for k, v in kinds.items() if k.startswith("D")),
        "lost_detected": len(gaps_unknown), "lost_detected_list": gaps_unknown[:50],
        "lost_counted_by_addon": dict(lost_counted),
        "gaps_explained_by_overflow": len(gaps_overflow),
        "duplicate_copies": dup_copies, "duplicate_conflicts": dup_conflicts,
        "malformed": len(snap["malformed"]),
        "not_recorded_by_design": {"overflow_unsupported": by_design,
                                   "journal_off_interruptions": snap["interruptions"]},
        "sent": {"denominator": "decisions sent to the auction house (dispatch sent) still in"
                                " the ring", "n": len(sent), "by_evidence": dict(exec_classes),
                 "confirmed_with_other_records": dict(also)},
        "ack_loaded_by_game": "not observable (I-1, 10G.4-B)",
    }
    # -- Scanner scans
    scans = [s for s in snap["scans"] if _in(s["at"], since, until)]
    scan_states: Counter = Counter()
    unknown_scans: Counter = Counter()
    for s in scans:
        if s["status"] == "complete":
            scan_states["complete_acknowledged" if s["imported"] else "complete_pending"] += 1
        else:
            scan_states[str(s["status"] or "no_status")] += 1
            unknown_scans[f"{s['status']}: {s['reason'] or 'no reason recorded'}"] += 1
    scanner = {"denominator": "scans started in the window and kept by the Scanner",
               "n": len(scans), "states": dict(scan_states), "unknown_by_cause":
               dict(unknown_scans), "read": snap["scanner_read"]}
    # -- Scanner mails
    mails = [m for m in snap["mails"] if _in(m["at"], since, until)]
    mail_states: Counter = Counter()
    for m in mails:
        if m["imported"]:
            mail_states[f"{m['kind']}_acknowledged"] += 1
        elif m["kind"] == "won":
            mail_states["won_not_imported_by_design"] += 1
        else:
            mail_states[f"{m['kind']}_pending"] += 1
    won = [m["at"] for m in mails if m["kind"] == "won" and not m["imported"]]
    mail = {"denominator": "mail results read in the window and kept by the Scanner",
            "n": len(mails), "states": dict(sorted(mail_states.items())),
            "won_pending_first": min(won) if won else None,
            "won_pending_last": max(won) if won else None, "read": snap["scanner_read"]}
    return {"journal": journal, "scanner": scanner, "mails": mail,
            "data_generated_at": gen, "data_read": snap["data_read"]}


# ---- app database ------------------------------------------------------------------------
def _q(conn, sql: str, args=()):
    try:
        return conn.execute(sql, args).fetchall()
    except sqlite3.OperationalError as exc:
        return OpsError(str(exc))


def db_states(conn: sqlite3.Connection, region: str, since: int | None,
              until: int | None) -> dict:
    """The app's side: what was stored, and the independent detectors. A part
    whose table is missing says so (never a zero)."""
    lo, hi = since or 0, until or 2 ** 62
    out: dict = {}

    def part(name, rows, fn):
        out[name] = ({"available": False, "why": str(rows)} if isinstance(rows, OpsError)
                     else {"available": True, **fn(rows)})

    part("journal_gaps", _q(conn, "SELECT cause, COUNT(*), COALESCE(SUM(n), 0) FROM dj_gap"
                            " WHERE region=? AND resolved_at IS NULL AND found_at>=? AND"
                            " found_at<? GROUP BY cause", (region, lo, hi)),
         lambda rows: {"unresolved_by_cause": {c: {"gaps": g, "records": n}
                                               for c, g, n in rows}})
    part("journal_conflicts", _q(conn, "SELECT kind, COUNT(*) FROM dj_conflict WHERE region=?"
                                 " AND resolved_at IS NULL GROUP BY kind", (region,)),
         lambda rows: {"unresolved_by_kind": dict(rows)})
    part("journal_timeliness", _q(conn, "SELECT imported_at - at FROM dj_decision WHERE"
                                  " region=? AND at>=? AND at<? UNION ALL SELECT imported_at"
                                  " - at FROM dj_execution WHERE region=? AND at>=? AND at<?",
                                  (region, lo, hi, region, lo, hi)),
         lambda rows: {"denominator": "journal records made in the window and imported",
                       "n": len(rows),
                       "within_limit": sum(1 for (d,) in rows
                                           if d is not None and d <= IMPORT_LIMIT_H * 3600),
                       "note": "record time to import time: an upper bound of the save to"
                               " import time (the save time is not recorded)"})
    part("executions", _q(conn, "SELECT COALESCE(exec_status, 'none'), COUNT(*) FROM"
                          " dj_decision WHERE region=? AND at>=? AND at<? AND dispatch='sent'"
                          " GROUP BY 1", (region, lo, hi)),
         lambda rows: {"denominator": "decisions sent in the window (imported)",
                       "by_status": dict(rows)})
    part("scans", _q(conn, "SELECT status, COALESCE(import_state, '-'), COUNT(*) FROM"
                     " addon_scans WHERE region=? AND started_at>=? AND started_at<? GROUP BY"
                     " 1, 2", (region, lo, hi)),
         lambda rows: {"by_status_import": {f"{s}/{i}": n for s, i, n in rows}})
    part("tev_imports", _q(conn, "SELECT outcome, COUNT(*), COALESCE(SUM(rejected), 0),"
                           " COALESCE(SUM(conflicts), 0) FROM sync_import_log WHERE"
                           " checked_at>=? AND checked_at<? GROUP BY outcome", (lo, hi)),
         lambda rows: {"by_outcome": {o: {"imports": n, "rejected": r, "conflicts": c}
                                      for o, n, r, c in rows}})
    part("own_auction_without_post", _q(conn, """
        SELECT a.scan_id, a.item_id, a.quantity, a.unit_price, a.seller, s.started_at
          FROM addon_auctions a JOIN addon_scans s ON s.scan_id = a.scan_id
         WHERE s.region = ? AND s.started_at >= ? AND s.started_at < ?
           AND a.seller IS NOT NULL AND a.seller != ''
           AND a.seller IN (SELECT DISTINCT CASE WHEN instr(character, '-') > 0
                                 THEN substr(character, 1, instr(character, '-') - 1)
                                 ELSE character END FROM my_posts WHERE region = ?)
           AND NOT EXISTS (SELECT 1 FROM my_posts p WHERE p.region = s.region
                 AND (p.character = a.seller OR p.character LIKE a.seller || '-%')
                 AND p.item_id = a.item_id AND p.quantity = a.quantity
                 AND p.unit_price = a.unit_price
                 AND p.posted_at <= s.started_at + ? AND p.posted_at >= s.started_at - ?)
        """, (region, lo, hi, region, OWN_AUCTION_TOLERANCE_S, LISTING_MAX_S)),
         lambda rows: {"denominator": "auctions of your characters seen in scans of the window",
                       "without_post": len(rows), "examples": [
                           {"scan": r[0], "item": r[1], "quantity": r[2]} for r in rows[:20]],
                       "reading": "listed, not counted as lost: a post made with another"
                                  " addon or the default UI looks the same"})
    part("sale_without_post", _q(conn, """
        SELECT COUNT(*), COALESCE(SUM(CASE WHEN m.match = 'unknown' THEN 1 ELSE 0 END), 0)
          FROM my_auction_results r
          JOIN mail_reconciliation m ON m.region = r.region AND m.character = r.character
               AND m.mail_key = r.mail_key
               AND m.version = (SELECT MAX(version) FROM mail_reconciliation x
                                 WHERE x.region = m.region AND x.character = m.character
                                   AND x.mail_key = m.mail_key)
         WHERE r.region = ? AND r.outcome = 'sold' AND r.received_at >= ? AND r.received_at < ?
        """, (region, lo, hi)),
         lambda rows: {"denominator": "sold mails of the window with a reconciliation",
                       "n": rows[0][0], "unpaired": rows[0][1]})
    return out


# ---- criteria -----------------------------------------------------------------------------
def instruments_since(snap: dict | None, deployed: dict | None = None) -> dict:
    """Since when each instrument has data. ``deployed``: {name: unix time}
    for the 10G.4-B instruments once they are in the published addons."""
    deployed = deployed or {}
    out = {}
    for name, (what, since) in INSTRUMENTS.items():
        at = deployed.get(name)
        if at is None and since is not None and name.startswith("journal") and snap:
            at = snap.get("activated_at")
        out[name] = {"what": what, "since": at if at is not None else
                     (since if since is not None else None),
                     "available": at is not None or since is not None}
    return out


def _c(status: str, value, rule: str, needs=()) -> dict:
    return {"status": status, "value": value, "rule": rule, "needs": list(needs)}


def criteria(game: dict, db: dict | None, instruments: dict) -> dict:
    """C1-C7 (report 40 §5). status: pass / fail / not_evaluable /
    not_enough_data. Never an acceptance."""
    j, sc = game["journal"], game["scanner"]
    out = {}
    lost = j["lost_detected"]
    dbg = (db or {}).get("journal_gaps") or {}
    if dbg.get("available"):
        lost += sum(v["records"] or v["gaps"] for c, v in dbg["unresolved_by_cause"].items()
                    if c == "unknown")
    out["C1"] = _c("pass" if lost == 0 else "fail", {"journal_lost_detected": lost},
                   "0 journal or tev records lost as detected (gaps with cause unknown)")
    conf = j["duplicate_conflicts"] + j["duplicate_copies"]
    dbc = (db or {}).get("journal_conflicts") or {}
    if dbc.get("available"):
        conf += sum(dbc["unresolved_by_kind"].values())
    out["C2"] = _c("pass" if conf == 0 else "fail", {"duplicates_and_conflicts": conf},
                   "0 unresolved conflicts; 0 records stored twice")
    tl = (db or {}).get("journal_timeliness") or {}
    if not tl.get("available"):
        out["C3"] = _c("not_evaluable", {"pending_over_limit_in_game": j["pending_over_limit"]},
                       ">= 95 % imported within 24 h; every imported record acknowledged; tev"
                       " stage 7 for every run", needs=("app database copy",))
    else:
        share = tl["within_limit"] / tl["n"] if tl["n"] else None
        ok = share is not None and share >= IMPORTED_SHARE and j["pending_over_limit"] == 0
        out["C3"] = _c("not_enough_data" if share is None else ("pass" if ok else "fail"),
                       {"imported_within_24h": share,
                        "pending_over_limit_in_game": j["pending_over_limit"],
                        "journal_ack_loaded": "not observable until I-1"},
                       ">= 95 % imported within 24 h; every imported record acknowledged; tev"
                       " stage 7 for every run")
    own = (db or {}).get("own_auction_without_post") or {}
    sale = (db or {}).get("sale_without_post") or {}
    if not (own.get("available") and sale.get("available")):
        out["C4"] = _c("not_evaluable", None, "own auctions and sold mails explained",
                       needs=("app database copy",))
    else:
        out["C4"] = _c("pass" if own["without_post"] == 0 and sale["unpaired"] == 0 else "fail",
                       {"own_auction_without_post": own["without_post"],
                        "sold_mail_unpaired": sale["unpaired"],
                        "purchases": "not measured until A-1 (won mails)"},
                       "every own auction seen has a post record (or an explanation); every"
                       " sold mail pairs with a post or has a stated cause")
    unnamed = (sc["unknown_by_cause"].get("aborted: no reason recorded", 0)
               + sc["unknown_by_cause"].get("failed: no reason recorded", 0)
               + j["malformed"])
    out["C5"] = _c("pass" if unnamed == 0 else "fail",
                   {"unknown_without_cause": unnamed,
                    "unknown_executions": {k: v for k, v in j["sent"]["by_evidence"].items()
                                           if k != "confirmed"},
                    "aborted_or_failed_scans": sc["unknown_by_cause"],
                    "overflow": j["lost_counted_by_addon"]},
                   "every unknown result, aborted scan and overflow has a cause; none is"
                   " counted as success")
    out["C6"] = _c("not_evaluable", None,
                   "no pricing, posting, buying or scanning change in the week: checked on the"
                   " code (golden tests and the PR list), not in the data",
                   needs=("list of merged PRs in the week",))
    enough = j["sessions"] >= MIN_SESSIONS and j["decisions"] >= MIN_DECISIONS
    out["C7"] = _c("pass" if enough else "not_enough_data",
                   {"sessions": j["sessions"], "decisions": j["decisions"]},
                   f">= {MIN_SESSIONS} play sessions and >= {MIN_DECISIONS} journal decisions")
    for c in out.values():   # a criterion that needs a missing instrument says so
        c["instruments_missing"] = [n for n in ("won_mail_import", "build_id",
                                                "journal_ack_loaded")
                                    if not instruments[n]["available"]]
    return out


# ---- the report ---------------------------------------------------------------------------
def report(pbf_text: str, afs_text: str | None = None, data_text: str | None = None,
           conn: sqlite3.Connection | None = None, region: str = "eu",
           since: int | None = BASELINE_CUTOFF, until: int | None = None,
           deployed: dict | None = None, now: int | None = None) -> dict:
    snap = game_snapshot(pbf_text, afs_text, data_text)
    game = game_states(snap, since, until)
    db = db_states(conn, region, since, until) if conn is not None else None
    inst = instruments_since(snap, deployed)
    head = {"report_version": REPORT_VERSION,
            "generated_at": int(time.time() if now is None else now),
            "window": {"since": since, "until": until},
            "inputs": {"price_broker_sha256": sha256_text(pbf_text),
                       "scanner_sha256": sha256_text(afs_text) if afs_text is not None
                       else None,
                       "data_sha256": sha256_text(data_text) if data_text is not None else None,
                       "database": "given (read only)" if conn is not None else "not given"},
            "reading": "measured values only; acceptance is the Product Owner's decision"}
    body = {"header": head, "game": game, "app": db, "instruments": inst,
            "criteria": criteria(game, db, inst), "detectors": DETECTORS}
    head["report_sha256"] = hashlib.sha256(json.dumps(
        {k: v for k, v in body.items() if k != "header"}, sort_keys=True,
        default=str).encode()).hexdigest()
    return body


def baseline(pbf_text: str, afs_text: str | None, data_text: str | None) -> dict:
    """The read-only baseline: everything up to the publication."""
    r = report(pbf_text, afs_text, data_text, since=None, until=BASELINE_CUTOFF)
    j, sc, ml = r["game"]["journal"], r["game"]["scanner"], r["game"]["mails"]
    r["baseline"] = {
        "cutoff": BASELINE_CUTOFF,
        "journal_records_in_ring": j["made_in_ring"],
        "journal_records_acknowledged": j["acknowledged"],
        "sent_with_confirmed_execution": j["sent"]["by_evidence"].get("confirmed", 0),
        "sent": j["sent"]["n"],
        "scans_complete_acknowledged": sc["states"].get("complete_acknowledged", 0),
        "scans_aborted": sc["states"].get("aborted", 0),
        "won_mails_pending": ml["states"].get("won_not_imported_by_design", 0),
    }
    return r


def render_html(r: dict) -> str:
    """The Sync & health card "First week of real use"."""
    from html import escape as e
    if not r:
        return ""
    if r.get("error"):
        return ("<h3>First week of real use (10G.4)</h3><p>Not available: "
                f"{e(r['error'])}.</p>")
    w = r["header"]["window"]
    j = r["game"]["journal"]
    out = ["<h3>First week of real use (10G.4)</h3>",
           f"<p><i>{e(r['header']['reading'])}. Window from {e(_t(w['since']))}"
           f" to {e(_t(w['until']) if w['until'] else 'now')}.</i></p>",
           f"<p>Decision Journal: {j['made_in_ring']} record(s) in the game, "
           f"{j['acknowledged']} acknowledged, {j['pending']} waiting"
           f" ({j['pending_over_limit']} over {PUBLISH_LIMIT_H:g} h), {j['lost_detected']}"
           f" lost as detected, {j['duplicate_copies'] + j['duplicate_conflicts']}"
           f" duplicate(s); {j['sessions']} session(s), {j['decisions']} decision(s).</p>",
           "<table cellpadding='3'><tr><th>Criterion</th><th>Status</th><th>Measured</th>"
           "<th>Rule</th></tr>"]
    for k, c in r["criteria"].items():
        out.append("<tr>" + "".join(f"<td>{e(str(v))}</td>" for v in (
            k, c["status"].replace("_", " "), json.dumps(c["value"], default=str),
            c["rule"])) + "</tr>")
    out.append("</table><p>Not observable yet: " + e(", ".join(
        v["what"] for v in r["instruments"].values() if not v["available"])) + ".</p>")
    return "\n".join(out)


def week_card(conn: sqlite3.Connection | None, region: str, pb_files: list[Path] | None,
              data_file: Path | None, now: int | None = None) -> dict:
    """The Sync & health card: the week from the publication, read from the
    first Price Broker saved file found, the Scanner file next to it and the
    Data.lua in AddOns. Never raises: a problem is shown as a problem."""
    try:
        pbf = next((p for p in pb_files or [] if Path(p).is_file()), None)
        if pbf is None:
            return {"error": "no Price Broker saved file found"}
        afs = Path(pbf).parent / "AuctionForeverScanner.lua"
        until = int(time.time() if now is None else now)
        return report(_read(str(pbf)) or "", _read(str(afs)) if afs.is_file() else None,
                      _read(str(data_file)) if data_file and Path(data_file).is_file()
                      else None, conn, region, BASELINE_CUTOFF,
                      min(until, BASELINE_CUTOFF + WINDOW_DAYS * DAY), now=now)
    except (OpsError, OSError, sqlite3.Error) as exc:
        return {"error": str(exc)}


def _t(ts) -> str:
    return time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(ts)) if ts else "-"


def _read(path: str | None) -> str | None:
    """The file as it is (no newline translation): its sha256_text is the
    sha256 of the file's bytes."""
    if not path:
        return None
    with open(path, encoding="utf-8", errors="surrogateescape", newline="") as f:
        return f.read()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="10G.4-A first-week report (read only)")
    ap.add_argument("--pbf", required=True, help="a copy of PriceBrokerForever.lua")
    ap.add_argument("--scanner", help="a copy of AuctionForeverScanner.lua")
    ap.add_argument("--data", help="a copy of PriceBrokerForever_Data/Data.lua")
    ap.add_argument("--db", help="a COPY of the app database (opened read only)")
    ap.add_argument("--region", default="eu")
    ap.add_argument("--since", type=int, default=BASELINE_CUTOFF)
    ap.add_argument("--until", type=int)
    ap.add_argument("--baseline", action="store_true",
                    help="the read-only baseline up to the publication instead of a week")
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    try:
        pbf, afs, data = _read(args.pbf) or "", _read(args.scanner), _read(args.data)
        if args.baseline:
            rep = baseline(pbf, afs, data)
        else:
            conn = (sqlite3.connect(f"file:{Path(args.db).resolve().as_posix()}?mode=ro",
                                    uri=True) if args.db else None)
            try:
                rep = report(pbf, afs, data, conn, args.region, args.since, args.until)
            finally:
                if conn is not None:
                    conn.close()
    except (OpsError, OSError, sqlite3.Error) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    Path(args.out).write_text(json.dumps(rep, indent=1, sort_keys=True, default=str),
                              encoding="utf-8")
    print(json.dumps({"report_sha256": rep["header"]["report_sha256"],
                      "criteria": {k: v["status"] for k, v in rep["criteria"].items()}}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
