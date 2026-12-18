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

from . import dbfiles
from . import decisionjournal as dj
from .scan_reader import parse_saved_variables

REPORT_VERSION = "10g4a-3"
# The baseline (docs/audit/evidence/10g4_baseline_20261218.json) was sealed by
# layout 2: ``baseline`` keeps producing it byte for byte (same version, same
# instrument and detector texts), so its hash stays reproducible.
BASELINE_REPORT_VERSION = "10g4a-2"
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

MAX_ACK_RANGE = 1_000_000     # Journal ring capacity is far below this
MAIL_KINDS = ("sold", "expired", "cancelled", "won")
OVERFLOW_BY_DESIGN = ("unsupported",)   # a capture this client cannot attribute

# The instrumentation each reading needs, and since when it exists. None:
# not available yet (10G.4-B). A criterion that needs a missing instrument is
# "not evaluable", never a pass. Layout 2 (the baseline): frozen.
INSTRUMENTS_V2 = {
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

# What each detector measures, its source and what it cannot see. Layout 2
# (the baseline): frozen; DETECTORS (below) is the week's.
DETECTORS_V2 = {
    "journal_seq_gap": {
        "measures": "a seq number missing inside a journal session (neither in the ring nor"
                    " acknowledged) while a later one exists",
        "source": "game: dj.ring + Data.lua journalAck; app: dj_gap cause unknown",
        "blind_to": "records lost after the last seq of a session (a crash before the save):"
                    " nothing later shows the gap (I-2); sessions never saved at all. False"
                    " losses to check by hand: a capture dropped by a /reload before its"
                    " record was written; a Data.lua older than the one the game loaded",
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


# Layout 3 (the week, from 10G.4-B on): the instruments of PR 144 / PR 146 are
# read from their own evidence (``coverage``), never from a declaration: an
# instrument is available from the first trace it left in the files or the
# database, and a criterion is evaluated only on the part of the week it covers.
INSTRUMENTS = {
    **{k: v for k, v in INSTRUMENTS_V2.items()
       if k not in ("won_mail_import", "build_id", "journal_ack_loaded")},
    "won_mail_import": ("Won mails stored by the app as purchase evidence (PR 144,"
                        " migration 31: my_won_mails)", "evidence"),
    "build_id": ("Build identity (X-Build) of Price Broker, in its ack-load lines (PR 146)",
                 "evidence"),
    "journal_ack_loaded": ("The game records which journalAck each load applied (PR 146:"
                           " dj.ackLoads, kept by the app)", "evidence"),
}
DETECTORS = {
    **DETECTORS_V2,
    "journal_pending": {
        **DETECTORS_V2["journal_pending"],
        "blind_to": "without the database, whether a pending record was imported and not yet"
                    " published (whether the game loaded the acknowledgement:"
                    " journal_stage7)",
    },
    "mail_state": {
        "measures": "each mail result kept by the Scanner: acknowledged or waiting; won mails"
                    " waiting are not imported by design until the app stores won mails"
                    " (PR 144)",
        "source": "game: Scanner mailResults (imported); app my_auction_results /"
                  " my_mail_skipped / my_won_mails",
        "blind_to": "mails the Scanner never read (mailbox not opened)",
    },
    "purchase_without_buy_record": {
        "measures": "a won mail of the window stored by the app with no Price Broker purchase"
                    " linked (wonmails: exactly one purchase fits it and no other mail), by"
                    " reason; a won mail in the Scanner's file that the app has not stored",
        "source": "app: my_won_mails (link_state, link_reason) vs my_buys; game: Scanner"
                  " mailResults (won)",
        "blind_to": "purchases whose mail was never read (mailbox not opened); a purchase made"
                    " with another addon or the default UI looks the same as a lost Buy"
                    " record (its purchase channel is not accredited): listed, counted in C4"
                    " until explained",
    },
    "journal_stage7": {
        "measures": "for each journal record imported in the covered part of the week: the"
                    " first load after the import that read app data made after it, and what"
                    " that load did (applied, no acknowledgement, not readable, matched"
                    " nothing); a load 3 h after the import that read older or no app data"
                    " fails it",
        "source": "game: dj.ackLoads (PR 146); app: dj_ack_loads kept in meta",
        "blind_to": "loads older than the oldest line kept (the game keeps 50, the app 200);"
                    " which seq a load acknowledged: applied means the load matched at least"
                    " one record, not necessarily this one (whether the Data.lua read lists"
                    " each seq is C3's acknowledgement rule); the ring is no evidence (the"
                    " addon keeps acknowledged records a while)",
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
                        lo, hi = int(a), int(b or a)
                        if hi - lo > MAX_ACK_RANGE:
                            raise OpsError(f"journalAck range {part[:40]!r} is not plausible")
                        seqs.update(range(lo, hi + 1))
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
                                "decision": r["d"], "result": r["r"], "auction": r.get("id"),
                                "method": r.get("mt"), "hash": dj._hash(raw)})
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
                  "data_read": data_text is not None,
                  # PR 146: one line per load, what it found (decisionjournal.parse_ack_load)
                  "ack_loads": [a for a in (dj.parse_ack_load(x)
                                            for x in _list(j.get("ackLoads"))) if a],
                  "ack_load_lines_unreadable": sum(1 for x in _list(j.get("ackLoads"))
                                                   if not dj.parse_ack_load(x))}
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
                                      "imported": bool(m.get("imported")),
                                      "character": m.get("character"),
                                      "key": m.get("mailKey"),
                                      "region": m.get("region"),
                                      "read_at": m.get("recordedAt")})
    return snap


def _ack_load_summary(snap: dict, since, until) -> dict:
    """The ack-load lines of this saved file (PR 146) made in the window."""
    lines = [a for a in snap.get("ack_loads") or [] if _in(a["at"], since, until)]
    return {"source": "dj.ackLoads in the saved file (the game keeps the newest 50)",
            "install": snap.get("install"), "lines": len(lines),
            "by_state": dict(sorted(Counter(a["state"] for a in lines).items())),
            "first_at": min((a["at"] for a in lines), default=None),
            "builds": sorted({f"{a['version']} build {a['build']}" for a in lines}),
            "unreadable_lines": snap.get("ack_load_lines_unreadable", 0)}


def _in(at, since, until) -> bool:
    return at is not None and (since is None or at >= since) and (until is None or at < until)


def _age_h(gen, at):
    return None if gen is None or at is None else round((gen - at) / 3600.0, 1)


def exec_class(action: str | None, dispatch: str | None, seen) -> str:
    return exec_reason(action, dispatch, seen)[0]


def exec_reason(action: str | None, dispatch: str | None, seen) -> tuple[str, str]:
    """(status, why) of exec_class."""
    st, why = _exec(action, dispatch, seen)
    return st, why


def _exec(action: str | None, dispatch: str | None, seen) -> tuple[str, str]:
    """The execution status of one decision from its execution records, by
    the app's own rule (decisionjournal.exec_status, review P0-17/P0-38):
    records that disagree make it unknown, never the better of them; a
    confirmed sale bought back is reversed. ``seen``: (result, auction id,
    method) of each record. 'awaiting' = sent, no record yet."""
    status = dj._dispatch_status(dispatch)
    if status != "awaiting":
        return status, "the post call itself"
    results = {r for r, _, _ in seen}
    if not results:
        return "awaiting", "no execution record yet"
    if not dj.exec_compatible(action, seen):
        return "unknown", "evidence of another kind of action"
    if results == {"confirmed", "reversed"}:
        return "reversed", "confirmed, then bought back"
    if len(results) > 1:
        return "unknown", "execution records disagree: " + "+".join(
            f"{r}:{m}" for r, _, m in sorted(seen, key=lambda x: (x[0], str(x[2]))))
    result = next(iter(results))
    ids = {a for _, a, _ in seen if a is not None}
    if result == "confirmed" and not ids and all(m in dj.CONFIRMED_WITHOUT_AUCTION
                                                 for _, _, m in seen):
        return "confirmed", ""
    if result == "confirmed" and len(ids) != 1:
        return "unknown", "no single auction id"
    return result, ("" if result == "confirmed" else
                    "; ".join(sorted({str(m) for _, _, m in seen})))


def _own_installs(snap: dict) -> set[str]:
    """The installs of this saved file. Data.lua is shared by every account
    of the game: the acknowledgements of other installs are not this file's."""
    own = {r["install"] for r in snap["records"]}
    if snap.get("install"):
        own.add(str(snap["install"]))
    return own


def _base(cause) -> str:
    return str(cause).split(":")[0]


def game_states(snap: dict, since: int | None = None, until: int | None = None,
                layout: int = 3, won_stored: bool = False) -> dict:
    """The states of every family, from the game's files only. ``layout`` 2:
    the baseline's (frozen); ``won_stored``: the app stores won mails (PR
    144), so a won mail waiting is pending, no longer not imported by design."""
    gen = snap["generated_at"]
    own = _own_installs(snap)
    acks = {i: s for i, s in snap["acks"].items() if i in own}
    recs = [r for r in snap["records"] if _in(r["at"], since, until)]
    # -- journal records
    by_id: dict[str, list[dict]] = {}
    for r in recs:
        by_id.setdefault(r["id"], []).append(r)
    dup_copies = sum(1 for v in by_id.values() if len(v) > 1 and len({x["hash"] for x in v}) == 1)
    dup_conflicts = sum(1 for v in by_id.values() if len({x["hash"] for x in v}) > 1)
    acked = [r for r in recs if r["seq"] in acks.get(r["install"], {}).get(r["session"], ())]
    acked_ids = {id(r) for r in acked}
    pending = [r for r in recs if id(r) not in acked_ids]
    pend_age = sorted(a for a in (_age_h(gen, r["at"]) for r in pending) if a is not None)
    # sequence gaps per session (sessions loaded in the window)
    sessions: dict[tuple[str, str], set[int]] = {}
    for r in snap["records"]:
        sessions.setdefault((r["install"], r["session"]), set()).add(r["seq"])
    for inst, ss in acks.items():
        for sess, seqs in ss.items():
            sessions.setdefault((inst, sess), set()).update(seqs)
    covered: dict[str, list[tuple[int, int, str]]] = {}
    for o in snap["overflow"]:
        if o.get("session") and o["session"] != "*":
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
    over = [o for o in snap["overflow"] if o.get("session") not in (None, "*")
            and _in(session_start(o["session"]), since, until)]
    # folded lines ("*|0|0|n|folded") and unreadable lines: their window and
    # sessions are unknown; a missing seq they may have covered cannot be told
    # from a lost one
    folded = sum(o.get("n") or 1 for o in snap["overflow"] if o.get("session") == "*")
    bad_lines = sum(1 for o in snap["overflow"] if o.get("session") is None)
    design = [o for o in over if _base(o["cause"]) in OVERFLOW_BY_DESIGN]
    by_design = {"lines": len(design), "records": sum(o.get("n") or 1 for o in design),
                 "causes": dict(Counter(o["cause"] for o in design))}
    lost_counted: Counter = Counter()   # records, by cause (an overflow line counts n)
    for o in over:
        if _base(o["cause"]) not in OVERFLOW_BY_DESIGN:
            lost_counted[_base(o["cause"])] += o.get("n") or 1
    # -- executions of sent decisions still in the ring (the app's rule)
    seen: dict[str, list[tuple]] = {}
    for r in snap["records"]:
        if r["kind"].startswith("E"):
            seen.setdefault(r["decision"], []).append((r["result"], r["auction"], r["method"]))
    sent = [r for r in recs if r["kind"].startswith("D") and r.get("dispatch") == "sent"]
    reasons = [exec_reason(r["action"], r["dispatch"], seen.get(r["id"], ())) for r in sent]
    exec_classes: Counter = Counter(st for st, _ in reasons)
    exec_why: Counter = Counter(f"{st}: {why}" for st, why in reasons if st != "confirmed")
    with_confirmed = sum(1 for r in sent if any(x[0] == "confirmed" for x in seen.get(r["id"], ())))
    kinds = Counter(r["kind"] for r in recs)
    journal = {
        "denominator": "journal records made in the window and still in the game's ring",
        "installs": sorted(own),
        "made_in_ring": len(recs), "by_kind": dict(sorted(kinds.items())),
        "acknowledged": len(acked), "pending": len(pending),
        "pending_oldest_h": pend_age[-1] if pend_age else None,
        "pending_over_limit": sum(1 for a in pend_age if a > PUBLISH_LIMIT_H),
        "sessions": len(win_sessions),
        "session_keys": sorted(f"{i}:{s}" for i, s in win_sessions),
        "decisions": sum(v for k, v in kinds.items() if k.startswith("D")),
        "ring_keys": [[f"{r['install']}:{r['session']}:{r['seq']}", r["at"]] for r in recs],
        "lost_detected": len(gaps_unknown), "lost_detected_list": gaps_unknown[:50],
        "lost_gap_keys": sorted(f"{g['session']}:{g['seq']}" for g in gaps_unknown),
        "lost_counted_by_addon": dict(lost_counted),
        "gaps_explained_by_overflow": len(gaps_overflow),
        "overflow_window_unknown": {"folded_records": folded, "unreadable_lines": bad_lines},
        "duplicate_copies": dup_copies, "duplicate_conflicts": dup_conflicts,
        "malformed": len(snap["malformed"]),
        "not_recorded_by_design": {"overflow_unsupported": by_design,
                                   "journal_off_interruptions": snap["interruptions"]},
        "sent": {"denominator": "decisions sent to the auction house (dispatch sent) still in"
                                " the ring", "n": len(sent),
                 "by_status": dict(sorted(exec_classes.items())),
                 "status_rule": "decisionjournal.exec_status: records that disagree are"
                                " unknown; confirmed then bought back is reversed",
                 "with_a_confirmed_record": with_confirmed,
                 "not_confirmed_by_cause": dict(sorted(exec_why.items()))},
        "pending_keys": [[f"{r['install']}:{r['session']}:{r['seq']}", r["at"]]
                         for r in pending],
        "ack_loaded_by_game": ("not observable (I-1, 10G.4-B)" if layout == 2
                               else _ack_load_summary(snap, since, until)),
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
        elif m["kind"] == "won" and not (layout >= 3 and won_stored):
            mail_states["won_not_imported_by_design"] += 1
        else:
            mail_states[f"{m['kind']}_pending"] += 1
    won = [m["at"] for m in mails if m["kind"] == "won" and not m["imported"]]
    mail = {"denominator": "mail results read in the window and kept by the Scanner",
            "n": len(mails), "states": dict(sorted(mail_states.items())),
            "won_pending_first": min(won) if won else None,
            "won_pending_last": max(won) if won else None, "read": snap["scanner_read"]}
    return {"journal": journal, "scanner": scanner, "mails": mail,
            "data_generated_at": gen, "data_read": snap["data_read"],
            "_won_mails": [m for m in snap["mails"] if m["kind"] == "won"]}


# ---- app database ------------------------------------------------------------------------
def _q(conn, sql: str, args=()):
    try:
        return conn.execute(sql, args).fetchall()
    except sqlite3.OperationalError as exc:
        return OpsError(str(exc))


def _session_gaps(rows, since, until) -> dict[str, list[int]]:
    """{install:session: [missing seq]} of sessions loaded in the window."""
    by: dict[tuple[str, str], set[int]] = {}
    for inst, sess, seq in rows:
        by.setdefault((inst, sess), set()).add(seq)
    out = {}
    for (inst, sess), seqs in by.items():
        if _in(session_start(sess), since, until):
            miss = [s for s in range(1, max(seqs) + 1) if s not in seqs]
            if miss:
                out[f"{inst}:{sess}"] = miss
    return out


def db_states(conn: sqlite3.Connection, region: str, since: int | None,
              until: int | None, installs: set[str] | None = None) -> dict:
    """The app's side: what was stored, and the independent detectors. A part
    whose table is missing says so (never a zero). ``installs``: the journal
    and Test Center parts only for these installs (one saved file's); None:
    every install of the region. Scans, own auctions and mails are the
    region's (the Scanner's files are not tied to a journal install)."""
    lo, hi = since or 0, until or 2 ** 62
    out: dict = {}

    def mine(install) -> bool:
        return installs is None or install in installs

    def part(name, rows, fn):
        out[name] = ({"available": False, "why": str(rows)} if isinstance(rows, OpsError)
                     else {"available": True, **fn(rows)})

    part("journal_gaps", _q(conn, "SELECT install, session, seq_from, seq_to, cause, n FROM"
                            " dj_gap WHERE region=? AND resolved_at IS NULL AND session != '*'",
                            (region,)),
         lambda rows: {"unknown_gap_keys": sorted(
             f"{s}:{q}" for i, s, a, b, c, _ in rows if c == "unknown" and mine(i)
             and _in(session_start(s), since, until) for q in range(a, b + 1)),
             "unresolved_by_cause": dict(Counter(
                 c for i, s, a, b, c, _ in rows
                 if mine(i) and _in(session_start(s), since, until)))})
    part("journal_conflicts", _q(conn, "SELECT record_id, kind FROM dj_conflict WHERE region=?"
                                 " AND resolved_at IS NULL", (region,)),
         lambda rows: {"unresolved": len({r for r, _ in rows
                                          if mine((r.split(":") + ["", ""])[0])
                                          and _in(session_start(
                                              (r.split(":") + ["", ""])[1]), since, until)}),
             "note": "conflicts of sessions loaded in the window"})
    part("journal_records", _q(conn, "SELECT install, session, seq, at, imported_at, 'D' FROM"
                               " dj_decision WHERE region=? AND at>=? AND at<? UNION ALL"
                               " SELECT install, session, seq, at, imported_at, 'E' FROM"
                               " dj_execution WHERE region=? AND at>=? AND at<?",
                               (region, lo, hi, region, lo, hi)),
         lambda rows: {"denominator": "journal records made in the window and imported",
                       "rows": [list(r) for r in rows if mine(r[0])],
                       "decisions": sum(1 for r in rows if r[5] == "D" and mine(r[0])),
                       "sessions": len({(r[0], r[1]) for r in rows if mine(r[0])}),
                       "note": "record time to import time: an upper bound of the save to"
                               " import time (the save time is not recorded)"})
    part("executions", _q(conn, "SELECT install, COALESCE(exec_status, 'none') FROM"
                          " dj_decision WHERE region=? AND at>=? AND at<? AND dispatch='sent'",
                          (region, lo, hi)),
         lambda rows: {"denominator": "decisions sent in the window (imported)",
                       "by_status": dict(Counter(st for i, st in rows if mine(i)))})
    part("scans", _q(conn, "SELECT status, COALESCE(import_state, '-'), COUNT(*) FROM"
                     " addon_scans WHERE (region=? OR region IS NULL) AND started_at>=? AND"
                     " started_at<? GROUP BY 1, 2", (region, lo, hi)),
         lambda rows: {"by_status_import": {f"{s}/{i}": n for s, i, n in rows}})
    part("tev_gaps", _q(conn, "SELECT install, session, seq FROM tc_event"),
         lambda rows: {"missing": _session_gaps([r for r in rows if mine(r[0])], since, until),
                       "sessions": len({(a, b) for a, b, _ in rows
                                        if mine(a) and _in(session_start(b), since, until)}),
                       "note": "a seq the app never stored inside a Test Center session"
                               " (pending or lost: the game file says which)"})
    try:
        from . import synchealth
        runs = [r for r in synchealth.run_states(conn, limit=1000)
                if mine(r["install"]) and _in(r["imported_at"], since, until)]
        out["tev_stage7"] = {"available": True, "runs": len(runs),
                             "by_loaded_status": dict(Counter(r["loaded_status"] for r in runs))}
    except sqlite3.OperationalError as exc:
        out["tev_stage7"] = {"available": False, "why": str(exc)}
    own_sql = """
        FROM addon_auctions a JOIN addon_scans s ON s.scan_id = a.scan_id
         WHERE (s.region = ? OR s.region IS NULL) AND s.started_at >= ? AND s.started_at < ?
           AND a.seller IS NOT NULL AND a.seller != ''
           AND a.seller IN (SELECT DISTINCT CASE WHEN instr(character, '-') > 0
                                 THEN substr(character, 1, instr(character, '-') - 1)
                                 ELSE character END FROM my_posts WHERE region = ?)"""
    missing_sql = """
           AND NOT EXISTS (SELECT 1 FROM my_posts p WHERE p.region = ?
                 AND (p.character = a.seller OR p.character LIKE a.seller || '-%')
                 AND p.item_id = a.item_id AND p.quantity = a.quantity
                 AND p.unit_price = a.unit_price
                 AND p.posted_at <= s.started_at + ? AND p.posted_at >= s.started_at - ?)"""
    key = ("COALESCE(CAST(a.auction_id AS TEXT), a.seller || '|' || a.item_id || '|' ||"
           " a.quantity || '|' || a.unit_price)")
    seen_own = _q(conn, f"SELECT COUNT(DISTINCT {key}) {own_sql}", (region, lo, hi, region))
    part("own_auction_without_post", _q(
        conn, f"SELECT DISTINCT {key}, a.item_id, a.quantity {own_sql} {missing_sql}",
        (region, lo, hi, region, region, OWN_AUCTION_TOLERANCE_S, LISTING_MAX_S)),
         lambda rows: {"denominator": "distinct auctions of your characters seen in scans of"
                                      " the window (an auction id, else seller, item, stack"
                                      " and price)",
                       "seen": None if isinstance(seen_own, OpsError) else seen_own[0][0],
                       "without_post": len(rows), "examples": [
                           {"item": r[1], "quantity": r[2]} for r in rows[:20]],
                       "reading": "listed, not counted as lost: a post made with another"
                                  " addon or the default UI looks the same"})
    part("sale_without_post", _q(conn, """
        SELECT COUNT(*),
               COALESCE(SUM(CASE WHEN m.match = 'unknown' THEN 1 ELSE 0 END), 0),
               COALESCE(SUM(CASE WHEN m.match IS NULL THEN 1 ELSE 0 END), 0)
          FROM my_auction_results r
          LEFT JOIN mail_reconciliation m ON m.region = r.region
               AND m.character = r.character AND m.mail_key = r.mail_key
               AND m.version = (SELECT MAX(version) FROM mail_reconciliation x
                                 WHERE x.region = m.region AND x.character = m.character
                                   AND x.mail_key = m.mail_key)
         WHERE r.region = ? AND r.outcome = 'sold' AND r.received_at >= ? AND r.received_at < ?
        """, (region, lo, hi)),
         lambda rows: {"denominator": "sold mails of the window", "n": rows[0][0],
                       "unpaired": rows[0][1], "not_reconciled": rows[0][2]})
    # 10G.4-B (PR 146): the game's ack-load lines kept by the app (meta), every
    # line of these installs whatever its time (coverage starts at the first)
    try:
        kept = dj.ack_loads(conn, region)
        out["ack_loads"] = {"available": True, "lines": [
            {**a, "install": inst} for inst, v in sorted(kept.items()) if mine(inst)
            for a in v if isinstance(a, dict)]}
    except sqlite3.Error as exc:
        out["ack_loads"] = {"available": False, "why": str(exc)}
    # 10G.4-B (PR 144): the won mails stored as purchase evidence
    rows = _q(conn, "SELECT character, mail_key, received_at, imported_at, link_state,"
                    " COALESCE(link_reason, 'not_checked') FROM my_won_mails WHERE region=?",
              (region,))
    if isinstance(rows, OpsError):
        out["won_mails"] = {"available": False, "why": str(rows)}
    else:
        rec = _q(conn, "SELECT value FROM meta WHERE key='won_mails_recovered'")
        win = [r for r in rows if lo <= r[2] < hi]
        out["won_mails"] = {
            "available": True,
            "denominator": "won mails received in the window and stored by the app",
            "n": len(win), "linked": sum(1 for r in win if r[4] == "linked"),
            "unlinked_by_reason": dict(sorted(Counter(r[5] for r in win
                                                      if r[4] != "linked").items())),
            "first_import_at": min((r[3] for r in rows), default=None),
            "last_import_at": max((r[3] for r in rows), default=None),
            "recovered_at": (int(rec[0][0]) if not isinstance(rec, OpsError) and rec
                             and str(rec[0][0]).isdigit() else None),
            "keys": sorted(f"{r[0]}|{r[1]}" for r in rows),
            # a second read of an old mail is kept apart (wonmails.import_won): not a loss
            "skipped_keys": sorted(f"{c}|{k}" for c, k in (
                lambda x: [] if isinstance(x, OpsError) else x)(_q(
                    conn, "SELECT character, mail_key FROM my_mail_skipped WHERE region=?",
                    (region,)))),
            "region": region,
            "rows": [[r[2], r[4], r[5]] for r in win]}
    return out


# ---- coverage of the 10G.4-B sources (layout 3) ---------------------------------------------
NO_BUILD = ("dev", "nil", "unknown", "")


def coverage(snap: dict, db: dict | None, since: int | None, until: int | None) -> dict:
    """Since which build and date each 10G.4-B source has evidence, and which
    part of the window it covers. Read from the evidence itself: the
    ack-load lines (game file and app), the won mails stored by the app;
    never from a declaration. Hours are of the window [since, until); an open
    window (no ``until``) has no hours (the report must not depend on the
    time it was made)."""
    lo = since or 0
    hi = until if until is not None else 2 ** 62
    hours = None if until is None else max(0, hi - lo) / 3600

    def h(x):
        return None if x is None else round(x, 2)
    own = _own_installs(snap)
    # -- journal ack-load lines (PR 146): the game file's and the app's, once each
    lines: dict[tuple, dict] = {}
    for a in snap.get("ack_loads") or []:
        if snap.get("install"):
            lines[(str(snap["install"]), a["session"], a["at"])] = {
                **a, "install": str(snap["install"]), "seen_in": "game"}
    for a in ((db or {}).get("ack_loads") or {}).get("lines") or []:
        k = (a["install"], a.get("session"), a.get("at"))
        lines.setdefault(k, {**a, "seen_in": "app"})
    ordered = sorted(lines.values(), key=lambda a: (a.get("at") or 0))
    by_inst: dict[str, dict] = {}
    for inst in sorted(own):
        mine = [a for a in ordered if a["install"] == inst]
        first = mine[0] if mine else None
        start = None if first is None or first["at"] >= hi else max(lo, first["at"])
        # the newest line is the last evidence that the game records its loads:
        # coverage never runs past it (review of PR 147, P1-2)
        end = None if start is None else min(hi, mine[-1]["at"])
        by_inst[inst] = {
            "first_line_at": first["at"] if first else None,
            "first_line_build": (f"{first['version']} build {first['build']}" if first
                                 else None),
            "newest_line_at": mine[-1]["at"] if mine else None,
            "covered_from": start, "covered_until": end,
            "uncovered_hours": h(hours if start is None or hours is None
                                 else hours - max(0, end - start) / 3600)}
    ack = {"what": INSTRUMENTS["journal_ack_loaded"][0],
           "available": bool(ordered),
           "first_at": ordered[0]["at"] if ordered else None,
           "lines": len(ordered),
           "lines_in_window": sum(1 for a in ordered if _in(a["at"], since, hi)),
           "by_state_in_window": dict(sorted(Counter(
               a["state"] for a in ordered if _in(a["at"], since, hi)).items())),
           "by_install": by_inst,
           "uncovered_hours": (None if any(v["uncovered_hours"] is None
                                           for v in by_inst.values())
                               else max((v["uncovered_hours"] for v in by_inst.values()),
                                        default=h(hours))),
           "window_hours": h(hours),
           "reading": "a record of an install is covered when made between that install's"
                      " first and newest ack-load lines"}
    # -- build identity (PR 146): Price Broker's X-Build, from the same lines
    builds: dict[str, dict] = {}
    for a in ordered:
        b = builds.setdefault(f"{a['version']} build {a['build']}",
                              {"first_at": a["at"], "last_at": a["at"], "loads": 0})
        b["last_at"] = a["at"]
        b["loads"] += 1
    real = [a for a in ordered if str(a.get("build")) not in NO_BUILD]
    build = {"what": INSTRUMENTS["build_id"][0], "available": bool(real),
             "first_at": real[0]["at"] if real else None,
             "price_broker": builds,
             "scanner": "not in the Scanner's saved file: its build shows in its load line"
                        " and Diagnostics report only"}
    # -- won mails (PR 144)
    wm = (db or {}).get("won_mails") or {}
    acked_won = [m for m in snap.get("mails") or [] if m["kind"] == "won" and m["imported"]]
    if wm.get("available"):
        until_ev = max((x for x in (wm.get("recovered_at"), wm.get("last_import_at"))
                        if x is not None), default=None)
        start_ev = min((x for x in (wm.get("recovered_at"), wm.get("first_import_at"))
                        if x is not None), default=None)
        covered_until = None if until_ev is None else min(hi, until_ev)
        won = {"what": INSTRUMENTS["won_mail_import"][0], "available": until_ev is not None,
               "first_at": start_ev, "evidence_until": until_ev,
               "covered_from": lo if until_ev is not None else None,
               "covered_until": covered_until,
               "uncovered_hours": h(hours if covered_until is None or hours is None
                                    else max(0, hi - max(lo, covered_until)) / 3600),
               "window_hours": h(hours),
               "reading": "the app reads every won mail the Scanner still holds (the"
                          " recovery reads the older ones once), so the window is covered up"
                          " to the newest import the database shows; a won mail read after it"
                          " is waiting, not lost"}
    else:
        won = {"what": INSTRUMENTS["won_mail_import"][0], "available": False,
               "first_at": None, "covered_from": None, "covered_until": None,
               "uncovered_hours": h(hours), "window_hours": h(hours),
               "game_side": {"won_mails_acknowledged_by_the_app": len(acked_won)},
               "why": ("no database copy" if not db else
                       wm.get("why") or "my_won_mails not in this database (before"
                                        " migration 31)")}
    return {"journal_ack_loaded": ack, "build_id": build, "won_mail_import": won,
            "window": {"since": since, "until": until, "hours": h(hours)},
            "_lines": ordered}


def instruments_from(snap: dict | None, cov: dict) -> dict:
    """The instruments of layout 3: as in layout 2, but the 10G.4-B ones are
    available from the first trace they left (``coverage``), never from a
    declaration."""
    out = instruments_since(snap)
    for name, (what, since) in INSTRUMENTS.items():
        if since == "evidence":
            c = cov[name]
            out[name] = {"what": what, "since": c.get("first_at"), "available": c["available"]}
        else:
            out[name]["what"] = what
    return out


# ---- criteria -----------------------------------------------------------------------------
def instruments_since(snap: dict | None, deployed: dict | None = None) -> dict:
    """Layout 2 (the baseline): since when each instrument has data.
    ``deployed``: {name: unix time}. The week (layout 3) reads the 10G.4-B
    instruments from their evidence instead (``instruments_from``)."""
    deployed = deployed or {}
    out = {}
    for name, (what, since) in INSTRUMENTS_V2.items():
        at = deployed.get(name)
        if at is None and since is not None and name.startswith("journal") and snap:
            at = snap.get("activated_at")
        out[name] = {"what": what, "since": at if at is not None else
                     (since if since is not None else None),
                     "available": at is not None or since is not None}
    return out


def _c(status: str, value, rule: str, needs=(), missing=()) -> dict:
    return {"status": status, "value": value, "rule": rule, "needs": list(needs),
            "instruments_missing": list(missing)}


def _status(needs: list, empty: bool, ok: bool) -> str:
    """Never a pass without the evidence: missing evidence -> not evaluable;
    nothing in the window -> not enough data."""
    if needs:
        return "not_evaluable"
    if empty:
        return "not_enough_data"
    return "pass" if ok else "fail"


def criteria(game: dict, db: dict | None, instruments: dict,
             acks: dict | None = None, cov: dict | None = None) -> dict:
    """C1-C7 (report 40 §5). status: pass / fail / not_evaluable /
    not_enough_data. Never an acceptance, and never a pass without the
    evidence the rule needs. ``cov`` (layout 3, ``coverage``): C3 and C4 are
    read only on the part of the window their 10G.4-B source covers (report
    40 §9); without it, layout 2 (the baseline's rules)."""
    j, sc, ml = game["journal"], game["scanner"], game["mails"]
    db = db or {}
    have = {k for k, v in db.items() if v.get("available")}
    nodb = ["app database copy"] if not db else []
    nodata = [] if game["data_read"] else ["Data.lua (journalAck)"]
    noscan = [] if sc["read"] else ["Scanner saved file"]
    out = {}
    jr = db.get("journal_records") or {}
    sessions = len(set(j["session_keys"]) | {f"{r[0]}:{r[1]}" for r in jr.get("rows", [])})
    decisions = max(j["decisions"], jr.get("decisions") or 0)
    # C1: journal gaps (game + app, each (session, seq) once) and tev gaps
    gap_keys = set(j["lost_gap_keys"]) | set((db.get("journal_gaps") or {})
                                             .get("unknown_gap_keys", []))
    tev = db.get("tev_gaps") or {}
    tev_lost = sum(len(v) for v in (tev.get("missing") or {}).values())
    folded = j["overflow_window_unknown"]
    needs1 = nodb + nodata + [f"app table for {k}" for k in ("journal_gaps", "tev_gaps")
                              if db and k not in have]
    if folded["folded_records"] or folded["unreadable_lines"]:
        needs1.append("overflow lines with a known session (folded or unreadable lines hide"
                      " the cause of a gap)")
    out["C1"] = _c(_status(needs1, sessions == 0 and not tev.get("sessions"),
                           not gap_keys and tev_lost == 0),
                   {"journal_lost_detected": len(gap_keys), "tev_lost_or_pending": tev_lost,
                    "overflow_window_unknown": folded},
                   "0 journal or tev records lost as detected (gaps with cause unknown)",
                   needs=needs1)
    conflicts = j["duplicate_conflicts"] + j["duplicate_copies"] + (
        (db.get("journal_conflicts") or {}).get("unresolved") or 0)
    needs2 = nodb + ([] if not db or "journal_conflicts" in have else ["app dj_conflict"])
    out["C2"] = _c(_status(needs2, j["made_in_ring"] == 0 and not jr.get("rows"),
                           conflicts == 0),
                   {"duplicates_and_conflicts": conflicts},
                   "0 unresolved conflicts; 0 records stored twice", needs=needs2)
    # C3: timeliness, acknowledgement, stage 7
    gen = game["data_generated_at"]
    rows = jr.get("rows") or []
    imported = {f"{r[0]}:{r[1]}:{r[2]}": r for r in rows}
    within = sum(1 for r in rows if r[4] is not None and r[4] - r[3] <= IMPORT_LIMIT_H * 3600)
    ring_only_late = 0   # in the ring, never imported, older than the limit at the Data.lua
    ring_keys = j.get("ring_keys") or []
    acks = acks or {}
    not_acked = 0
    if gen is not None and "journal_records" in have:
        for key, r in imported.items():
            inst, sess, seq = r[0], r[1], r[2]
            if r[4] is not None and r[4] + PUBLISH_LIMIT_H * 3600 < gen and \
                    seq not in acks.get(inst, {}).get(sess, ()):
                not_acked += 1
        ring_only_late = sum(1 for k, at in ring_keys if k not in imported and at is not None
                             and gen - at > IMPORT_LIMIT_H * 3600)
    denom = len(imported) + ring_only_late if "journal_records" in have else 0
    share = within / denom if denom and "journal_records" in have else None
    st7 = db.get("tev_stage7") or {}
    st7_missing = sum(n for s, n in (st7.get("by_loaded_status") or {}).items()
                      if s != "established")
    miss3 = [] if instruments["journal_ack_loaded"]["available"] else ["journal_ack_loaded"]
    needs3 = nodb + nodata + [f"app table for {k}" for k in ("journal_records", "tev_stage7")
                              if db and k not in have] + [
        "the game recording which journalAck it loaded (I-1)" if miss3 else ""]
    needs3 = [n for n in needs3 if n]
    out["C3"] = _c(_status(needs3, denom == 0,
                           share is not None and share >= IMPORTED_SHARE and not_acked == 0
                           and j["pending_over_limit"] == 0 and st7_missing == 0),
                   {"imported_within_24h": share, "denominator": denom,
                    "imported_not_acknowledged_after_3h": not_acked,
                    "pending_over_limit_in_game": j["pending_over_limit"],
                    "tev_runs_without_stage7": st7_missing},
                   ">= 95 % imported within 24 h; every imported record acknowledged; tev"
                   " stage 7 for every run", needs=needs3, missing=miss3)
    own = db.get("own_auction_without_post") or {}
    sale = db.get("sale_without_post") or {}
    miss4 = [] if instruments["won_mail_import"]["available"] else ["won_mail_import"]
    needs4 = nodb + [f"app table for {k}" for k in ("own_auction_without_post",
                                                     "sale_without_post")
                     if db and k not in have] + (
        ["won mails stored as purchase evidence (A-1)"] if miss4 else [])
    out["C4"] = _c(_status(needs4, not own.get("seen") and not sale.get("n"),
                           own.get("without_post") == 0 and sale.get("unpaired") == 0
                           and sale.get("not_reconciled") == 0),
                   {"own_auction_seen": own.get("seen"),
                    "own_auction_without_post": own.get("without_post"),
                    "sold_mails": sale.get("n"), "sold_mail_unpaired": sale.get("unpaired"),
                    "sold_mail_not_reconciled": sale.get("not_reconciled"),
                    "purchases": "not measured until A-1 (won mails)"},
                   "every own auction seen has a post record (or an explanation); every"
                   " sold mail pairs with a post or has a stated cause", needs=needs4,
                   missing=miss4)
    unnamed = (sum(n for k, n in sc["unknown_by_cause"].items()
                   if k.endswith("no reason recorded")) + j["malformed"]
               + j["overflow_window_unknown"]["unreadable_lines"])
    if cov is not None:
        out["C3"] = _c3_covered(game, db, acks, cov, nodb + nodata, have)
        out["C4"] = _c4_covered(game, db, cov, nodb, have)
        # a reading of part of the week says so next to its status (review P1-5)
        for k, src, part in (("C3", "journal_ack_loaded", "the journal records"),
                             ("C4", "won_mail_import", "the purchases")):
            c, wh = cov[src], cov["window"]["hours"]
            unc = c["uncovered_hours"]
            out[k]["scope"] = {
                "applies_to": part, "window_hours": wh,
                "covered_hours": None if wh is None or unc is None else round(wh - unc, 2),
                "partial": unc is None or bool(unc),
                "label": (f"on {round(wh - unc, 2):g} h of {wh:g} h" if wh is not None
                          and unc is not None else "coverage of an open window: see"
                          " coverage")}
    out["C5"] = _c(_status(noscan, j["made_in_ring"] == 0 and sc["n"] == 0, unnamed == 0),
                   {"unknown_without_cause": unnamed,
                    "executions_not_confirmed": j["sent"]["not_confirmed_by_cause"],
                    "aborted_or_failed_scans": sc["unknown_by_cause"],
                    "overflow": j["lost_counted_by_addon"], "mails": ml["states"]},
                   "every unknown result, aborted scan and overflow has a cause; none is"
                   " counted as success", needs=noscan)
    out["C6"] = _c("not_evaluable", None,
                   "no pricing, posting, buying or scanning change in the week: checked on the"
                   " code (golden tests and the PR list), not in the data",
                   needs=["list of merged PRs in the week"])
    out["C7"] = _c("pass" if sessions >= MIN_SESSIONS and decisions >= MIN_DECISIONS
                   else "not_enough_data", {"sessions": sessions, "decisions": decisions},
                   f">= {MIN_SESSIONS} play sessions and >= {MIN_DECISIONS} journal decisions")
    return out


def _c3_covered(game: dict, db: dict, acks: dict, cov: dict, base_needs: list,
                have: set) -> dict:
    """C3 on the covered part of the window: the records of an install made
    at or after its first ack-load line (PR 146). Adds the journal's stage 7:
    the first load that read app data made after a record's import, and what
    it did."""
    j = game["journal"]
    gen = game["data_generated_at"]
    ack = cov["journal_ack_loaded"]
    since_of = {i: v["covered_from"] for i, v in ack["by_install"].items()}
    until_of = {i: v["covered_until"] for i, v in ack["by_install"].items()}

    def covered(inst, at) -> bool:
        start, end = since_of.get(inst), until_of.get(inst)
        return start is not None and at is not None and start <= at <= end

    rows = (db.get("journal_records") or {}).get("rows") or []
    mine = [r for r in rows if covered(r[0], r[3])]
    uncovered_records = len(rows) - len(mine)
    imported = {f"{r[0]}:{r[1]}:{r[2]}": r for r in mine}
    within = sum(1 for r in mine if r[4] is not None and r[4] - r[3] <= IMPORT_LIMIT_H * 3600)
    not_acked = 0
    ring_only_late = 0
    ring = j.get("ring_keys") or []
    if gen is not None and "journal_records" in have:
        for r in mine:
            if r[4] is not None and r[4] + PUBLISH_LIMIT_H * 3600 < gen and \
                    r[2] not in acks.get(r[0], {}).get(r[1], ()):
                not_acked += 1
        ring_only_late = sum(1 for k, at in ring if k not in imported
                             and covered(k.split(":")[0], at)
                             and gen - at > IMPORT_LIMIT_H * 3600)
    pending_late = sum(1 for k, at in j.get("pending_keys") or []
                       if covered(k.split(":")[0], at) and _age_h(gen, at) is not None
                       and _age_h(gen, at) > PUBLISH_LIMIT_H)
    denom = len(imported) + ring_only_late if "journal_records" in have else 0
    share = within / denom if denom else None
    # stage 7 of the journal, per imported record. The ring is no evidence
    # here: the addon keeps acknowledged records in it a while (KEEP_ACKED);
    # whether the Data.lua read acknowledges each seq is the rule above
    # (review of PR 147, P0-1).
    lines = cov.get("_lines") or []
    stage7: Counter = Counter()
    for r in imported.values():
        mine_l = [a for a in lines if a["install"] == r[0] and r[4] is not None
                  and a["at"] > r[4]]
        later = [a for a in mine_l if (a.get("generated_at") or 0) >= r[4]]
        if later:
            first = later[0]
            stage7["established" if first["state"] == "applied"
                   else f"not_established: {first['state']}"] += 1
        elif any(a["at"] > r[4] + PUBLISH_LIMIT_H * 3600 for a in mine_l):
            # the game loaded 3 h after the import and still read older (or no)
            # app data: the receipt did not reach it (P1-1)
            stage7["not_established: a load 3 h after the import read older or no app"
                   " data"] += 1
        else:
            stage7["awaiting_a_load"] += 1
    not_est = sum(n for k, n in stage7.items() if k.startswith("not_established"))
    st7 = db.get("tev_stage7") or {}
    st7_missing = sum(n for s, n in (st7.get("by_loaded_status") or {}).items()
                      if s != "established")
    needs = base_needs + [f"app table for {k}" for k in ("journal_records", "tev_stage7",
                                                         "ack_loads")
                          if db and k not in have]
    missing = [] if ack["available"] else ["journal_ack_loaded"]
    if db and not any(v is not None for v in since_of.values()):
        needs.append("ack-load lines (PR 146) of this install in the window: the game"
                     " recording which journalAck it loaded")
    ok = (share is not None and share >= IMPORTED_SHARE and not_acked == 0
          and pending_late == 0 and st7_missing == 0 and not_est == 0)
    # a failure is a failure; only what would pass needs one established stage 7
    # (review of PR 147, P1-1; second review P1-A)
    return _c(_status(needs, (denom == 0 and pending_late == 0 and st7_missing == 0)
                      or (ok and not stage7.get("established")), ok),
              {"imported_within_24h": share, "denominator": denom,
               "imported_not_acknowledged_after_3h": not_acked,
               "pending_over_limit_in_game": pending_late,
               "tev_runs_without_stage7": st7_missing,
               "journal_stage7": dict(sorted(stage7.items())),
               "coverage": {"covered_from_by_install": since_of,
                            "covered_until_by_install": until_of,
                            "uncovered_hours": ack["uncovered_hours"],
                            "window_hours": ack["window_hours"],
                            "records_outside_coverage": uncovered_records}},
              ">= 95 % imported within 24 h; every imported record acknowledged; tev stage 7"
              " for every run; journal stage 7 established at least once and never failed (a"
              " record waiting for the next load is reported, not failed); read only on the"
              " covered part of the window",
              needs=needs, missing=missing)


def _c4_covered(game: dict, db: dict, cov: dict, base_needs: list, have: set) -> dict:
    """C4 with the purchases (PR 144), read on the part of the window the
    won mails cover: up to the newest import the database shows."""
    own = db.get("own_auction_without_post") or {}
    sale = db.get("sale_without_post") or {}
    won = cov["won_mail_import"]
    wm = db.get("won_mails") or {}
    until = won.get("covered_until")
    rows = [r for r in wm.get("rows") or [] if until is not None and r[0] < until]
    unlinked = Counter(r[2] for r in rows if r[1] != "linked")
    keys = set(wm.get("keys") or [])
    skipped = set(wm.get("skipped_keys") or [])
    region = str(wm.get("region") or "").lower()
    w = cov["window"]
    scanner: Counter = Counter()
    mails = [m for m in game.get("_won_mails") or []
             if (not m.get("region") or str(m["region"]).lower() == region)]
    stored = [m for m in mails if f"{m['character']}|{m['key']}" in keys]
    for m in mails:
        # only the covered part: a won mail after it is not read here (third review P1-C)
        if until is None or not _in(m["at"], w["since"], until):
            continue
        k = f"{m['character']}|{m['key']}"
        if not m.get("key") or not m.get("character"):
            scanner["without_key_or_character"] += 1
        elif k in keys:
            scanner["stored"] += 1
        elif k in skipped:
            scanner["second_read_kept_apart"] += 1
        elif m["imported"]:
            scanner["acknowledged_by_the_app_not_in_this_copy"] += 1
        elif m.get("read_at") is not None and any(
                o["character"] == m["character"] and (o.get("read_at") or o["at"] or 0)
                > m["read_at"] for o in stored):
            # the app stored a won mail of this character read after this one, so the
            # file it imported held this one too (the Scanner keeps every result up to
            # 5,000): a capture loss (review of PR 147, P1-4)
            scanner["not_stored_although_a_later_one_was"] += 1
        else:
            scanner["awaiting_import"] += 1
    needs = base_needs + [f"app table for {k}" for k in ("own_auction_without_post",
                                                          "sale_without_post")
                          if db and k not in have]
    missing = [] if won["available"] else ["won_mail_import"]
    if db and not won["available"]:
        needs.append("won mails stored by the app (PR 144, migration 31)")
    lost = scanner.get("not_stored_although_a_later_one_was", 0)
    ok = (own.get("without_post") == 0 and sale.get("unpaired") == 0
          and sale.get("not_reconciled") == 0 and not unlinked and lost == 0)
    # never a pass without one stored won mail in the covered part: a week with no
    # purchase evidence is not enough data; a failure stays a failure (third review P1-C)
    return _c(_status(needs, (not own.get("seen") and not sale.get("n") and not rows
                              and not scanner) or (ok and not rows), ok),
              {"own_auction_seen": own.get("seen"),
               "own_auction_without_post": own.get("without_post"),
               "sold_mails": sale.get("n"), "sold_mail_unpaired": sale.get("unpaired"),
               "sold_mail_not_reconciled": sale.get("not_reconciled"),
               "won_mails_covered": len(rows),
               "won_mails_linked": sum(1 for r in rows if r[1] == "linked"),
               "won_mails_unlinked_by_reason": dict(sorted(unlinked.items())),
               "won_mails_in_scanner_file": dict(sorted(scanner.items())),
               "unlinked_reading": "a won mail with no linked purchase: its purchase channel"
                                   " is not accredited (another addon, the default UI or a"
                                   " lost Buy record look the same); counted until explained",
               "coverage": {"covered_from": won.get("covered_from"), "covered_until": until,
                            "uncovered_hours": won["uncovered_hours"],
                            "window_hours": won["window_hours"]}},
              "every own auction seen has a post record (or an explanation); every sold mail"
              " pairs with a post or has a stated cause; every won mail of the covered part"
              " is stored and linked to a purchase (or explained)", needs=needs,
              missing=missing)


# ---- the report ---------------------------------------------------------------------------
def _seal(body: dict) -> str:
    """sha256 of everything in the report but its own hash and the time it
    was made: window, input hashes, states, criteria, baseline."""
    head = {k: v for k, v in body["header"].items() if k not in ("generated_at",
                                                                  "report_sha256")}
    rest = {k: v for k, v in body.items() if k != "header"}
    return hashlib.sha256(json.dumps({"header": head, **rest}, sort_keys=True,
                                     default=str).encode()).hexdigest()


def report(pbf_text: str, afs_text: str | None = None, data_text: str | None = None,
           conn: sqlite3.Connection | None = None, region: str = "eu",
           since: int | None = BASELINE_CUTOFF, until: int | None = None,
           now: int | None = None, layout: int = 3) -> dict:
    """The report of one window. ``layout`` 3 (the week): the 10G.4-B
    sources are read from their evidence (``coverage``) and C3 / C4 only on
    the part of the window they cover; 2: the baseline's rules, frozen."""
    now = int(time.time() if now is None else now)
    snap = game_snapshot(pbf_text, afs_text, data_text)
    own = _own_installs(snap)
    db = db_states(conn, region, since, until, own) if conn is not None else None
    if layout == 2:
        game = game_states(snap, since, until, layout=2)
        inst = instruments_since(snap)
        cov = None
    else:
        cov = coverage(snap, db, since, until)
        game = game_states(snap, since, until, layout=3,
                           won_stored=cov["won_mail_import"]["available"])
        inst = instruments_from(snap, cov)
    crit = criteria(game, db, inst, {i: s for i, s in snap["acks"].items() if i in own}, cov)
    # bulky working lists stay out of the report (their counts are in it)
    game["journal"].pop("ring_keys", None)
    game["journal"].pop("pending_keys", None)
    game.pop("_won_mails", None)
    if db and db.get("journal_records", {}).get("available"):
        db["journal_records"]["n"] = len(db["journal_records"].pop("rows"))
    if db and db.get("won_mails", {}).get("available"):
        db["won_mails"].pop("rows", None)
        db["won_mails"]["stored_total"] = len(db["won_mails"].pop("keys", []))
    if db and db.get("ack_loads", {}).get("available"):
        db["ack_loads"]["lines"] = len(db["ack_loads"]["lines"])
    if cov is not None:
        cov.pop("_lines", None)
    head = {"report_version": BASELINE_REPORT_VERSION if layout == 2 else REPORT_VERSION,
            "generated_at": now,
            "window": {"since": since, "until": until},
            "inputs": {"price_broker_sha256": sha256_text(pbf_text),
                       "scanner_sha256": sha256_text(afs_text) if afs_text is not None
                       else None,
                       "data_sha256": sha256_text(data_text) if data_text is not None else None,
                       "database": "given (read only)" if conn is not None else "not given"},
            "reading": "measured values only; acceptance is the Product Owner's decision"}
    body = {"header": head, "game": game, "app": db, "instruments": inst,
            "criteria": crit, "detectors": DETECTORS_V2 if layout == 2 else DETECTORS}
    if cov is not None:
        body["coverage"] = cov
    head["report_sha256"] = _seal(body)
    return body


def baseline(pbf_text: str, afs_text: str | None, data_text: str | None) -> dict:
    """The read-only baseline: everything the files held up to the
    publication. Its criteria states describe the history, they are not the
    week's reading."""
    r = report(pbf_text, afs_text, data_text, since=None, until=BASELINE_CUTOFF, layout=2)
    j, sc, ml = r["game"]["journal"], r["game"]["scanner"], r["game"]["mails"]
    r["baseline"] = {
        "cutoff": BASELINE_CUTOFF,
        "journal_records_in_ring": j["made_in_ring"],
        "journal_records_acknowledged": j["acknowledged"],
        "sent": j["sent"]["n"],
        "sent_by_status": j["sent"]["by_status"],
        "sent_with_a_confirmed_record": j["sent"]["with_a_confirmed_record"],
        "scans_complete_acknowledged": sc["states"].get("complete_acknowledged", 0),
        "scans_aborted": sc["states"].get("aborted", 0),
        "won_mails_pending": ml["states"].get("won_not_imported_by_design", 0),
        "criteria_note": "descriptive of the history up to the cut-off; not the week's reading"
                         " and not an acceptance",
    }
    r["header"]["report_sha256"] = _seal(r)
    return r


def render_html(r) -> str:
    """The Sync & health card "First week of real use" (one report per saved
    file, or a list of them)."""
    from html import escape as e
    if isinstance(r, list):
        return "\n".join(render_html(x) for x in r)
    if not r:
        return ""
    if r.get("error"):
        return ("<h3>First week of real use (10G.4)</h3><p>Not available: "
                f"{e(str(r['error']))}.</p>")
    w = r["header"]["window"]
    j = r["game"]["journal"]
    out = ["<h3>First week of real use (10G.4)</h3>",
           f"<p><i>{e(r['header']['reading'])}. Window from {e(_t(w['since']))}"
           f" to {e(_t(w['until']) if w['until'] else 'now')}; installs"
           f" {e(', '.join(j['installs']) or '-')}.</i></p>",
           f"<p>Decision Journal: {j['made_in_ring']} record(s) in the game, "
           f"{j['acknowledged']} acknowledged, {j['pending']} waiting"
           f" ({j['pending_over_limit']} over {PUBLISH_LIMIT_H:g} h), {j['lost_detected']}"
           f" lost as detected, {j['duplicate_copies'] + j['duplicate_conflicts']}"
           f" duplicate(s); {j['sessions']} session(s), {j['decisions']} decision(s).</p>",
           "<table cellpadding='3'><tr><th>Criterion</th><th>Status</th><th>Measured</th>"
           "<th>Missing evidence</th><th>Rule</th></tr>"]
    for k, c in r["criteria"].items():
        status = c["status"].replace("_", " ")
        if c.get("scope", {}).get("partial") and c["status"] in ("pass", "fail"):
            status += f" ({c['scope']['applies_to']} {c['scope']['label']})"
        out.append("<tr>" + "".join(f"<td>{e(str(v))}</td>" for v in (
            k, status, json.dumps(c["value"], default=str),
            "; ".join(c["needs"]) or "-", c["rule"])) + "</tr>")
    out.append("</table>")
    cov = r.get("coverage")
    if cov:
        a, w, b = cov["journal_ack_loaded"], cov["won_mail_import"], cov["build_id"]

        def since(c):
            return (f"from {_t(c['first_at'])}" if c.get("available")
                    else "no evidence yet")
        out.append("<h4>Coverage of the 10G.4-B sources (C3 and C4 are read only where"
                   " their source has evidence)</h4><table cellpadding='3'><tr><th>Source"
                   "</th><th>Evidence</th><th>Uncovered part of the window</th></tr>")
        rows = [("Journal ack-load lines (PR 146)", since(a) + (
                    f"; {a['lines_in_window']} load(s) in the window" if a["available"]
                    else ""), a["uncovered_hours"]),
                ("Won mails stored (PR 144)", since(w) + (
                    f"; covered to {_t(w['covered_until'])}" if w.get("covered_until")
                    else ""), w["uncovered_hours"]),
                ("Price Broker build id (PR 146)", since(b) + (
                    "; " + ", ".join(b["price_broker"]) if b["price_broker"] else ""), None)]
        for name, ev, unc in rows:
            out.append("<tr>" + "".join(f"<td>{e(str(v))}</td>" for v in (
                name, ev, "-" if unc is None else f"{unc:g} h of {cov['window']['hours']:g} h"
                if cov["window"]["hours"] is not None else f"{unc:g} h")) + "</tr>")
        out.append("</table>")
    out.append("<p>Not observable yet: " + e(", ".join(
        v["what"] for v in r["instruments"].values() if not v["available"]) or "-") + ".</p>")
    return "\n".join(out)


def week_card(conn: sqlite3.Connection | None, region: str, pb_files: list[Path] | None,
              data_file: Path | None, now: int | None = None) -> list[dict]:
    """The Sync & health card: the week from the publication, one report per
    Price Broker saved file found (one per game account), each with the
    Scanner file next to it and the Data.lua in AddOns. Never raises: a
    problem is shown as a problem."""
    files = [Path(p) for p in pb_files or [] if Path(p).is_file()]
    if not files:
        return [{"error": "no Price Broker saved file found"}]
    until = min(int(time.time() if now is None else now),
                BASELINE_CUTOFF + WINDOW_DAYS * DAY)
    out = []
    for pbf in files:
        try:
            afs = pbf.parent / "AuctionForeverScanner.lua"
            data = (_read(str(data_file)) if data_file and Path(data_file).is_file()
                    else None)
            out.append(report(_read(str(pbf)) or "", _read(str(afs)) if afs.is_file() else None,
                              data, conn, region, BASELINE_CUTOFF, until, now=now))
        except Exception as exc:  # noqa: BLE001 - the page shows it, it never breaks
            out.append({"error": f"{pbf.name}: {exc}"})
    return out


def _t(ts) -> str:
    return time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(ts)) if ts else "-"


def _read(path: str | None) -> str | None:
    """The file as it is (no newline translation): its sha256_text is the
    sha256 of the file's bytes."""
    if not path:
        return None
    with open(path, encoding="utf-8", errors="surrogateescape", newline="") as f:
        return f.read()


def open_db_ro(path: Path) -> sqlite3.Connection:
    """A read-only connection to a copy of the app's database: history.db
    with the addon.db and stats.db next to it, or a backup history-<t>.db
    with its addon-<t>.db and stats-<t>.db. A part the history file says was
    split from it but that is missing is refused (its tables would read as
    absent)."""
    path = Path(path).resolve()
    if not path.is_file():
        raise OSError(f"no database at {path}")
    conn = sqlite3.connect(dbfiles.uri(path, "ro"), uri=True)
    try:
        stamp = path.stem[len("history-"):] if path.stem.startswith("history-") else None
        for part in dbfiles.split_parts(conn):
            other = (path.with_name(f"{part}-{stamp}.db") if stamp
                     else dbfiles.part_path(path, part))
            if not other.is_file():
                raise OpsError(f"{other.name} is missing next to {path.name}")
            conn.execute(f"ATTACH DATABASE ? AS {part}", (dbfiles.uri(other, "ro"),))
    except (OpsError, sqlite3.Error):
        conn.close()
        raise
    return conn


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="10G.4-A first-week report (read only)")
    ap.add_argument("--pbf", required=True, help="a copy of PriceBrokerForever.lua")
    ap.add_argument("--scanner", help="a copy of AuctionForeverScanner.lua")
    ap.add_argument("--data", help="a copy of PriceBrokerForever_Data/Data.lua")
    ap.add_argument("--db", help="a COPY of the app database (opened read only)")
    ap.add_argument("--region", default="eu")
    ap.add_argument("--since", type=int, default=BASELINE_CUTOFF)
    ap.add_argument("--until", type=int, help="default: since + 7 days")
    ap.add_argument("--baseline", action="store_true",
                    help="the read-only baseline up to the publication instead of a week"
                         " (game files only: no --db, --since or --until)")
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    inputs = [p for p in (args.pbf, args.scanner, args.data, args.db) if p]
    if any(Path(p).resolve() == Path(args.out).resolve() for p in inputs):
        print("refused: --out would overwrite an input", file=sys.stderr)
        return 2
    if args.baseline and (args.db or args.until is not None
                          or args.since != BASELINE_CUTOFF):
        print("refused: --baseline reads the game files up to the cut-off only",
              file=sys.stderr)
        return 2
    until = args.until if args.until is not None else args.since + WINDOW_DAYS * DAY
    try:
        pbf, afs, data = _read(args.pbf) or "", _read(args.scanner), _read(args.data)
        if args.baseline:
            rep = baseline(pbf, afs, data)
        else:
            conn = open_db_ro(Path(args.db)) if args.db else None
            try:
                rep = report(pbf, afs, data, conn, args.region, args.since, until)
            finally:
                if conn is not None:
                    conn.close()
    except (OpsError, OSError, sqlite3.Error, ValueError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    Path(args.out).write_text(json.dumps(rep, indent=1, sort_keys=True, default=str),
                              encoding="utf-8")
    print(json.dumps({"report_sha256": rep["header"]["report_sha256"],
                      "criteria": {k: v["status"] + (f" ({v['scope']['applies_to']}"
                                                      f" {v['scope']['label']})"
                                                      if v.get("scope", {}).get("partial")
                                                      and v["status"] in ("pass", "fail")
                                                      else "")
                                   for k, v in rep["criteria"].items()}}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
