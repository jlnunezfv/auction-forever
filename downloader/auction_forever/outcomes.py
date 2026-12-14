"""PR 9: one post <-> mail reconciliation engine and versioned outcomes
(docs/audit/19_PR9_OUTCOMES_ACCOUNTING.md, methodology section 32).

The app had two pairings of your posts (my_posts) with your mailbox results
(my_auction_results): `ownresults.cases` (one mail per post, same quantity,
24 h) and `sellresults.pair` (units first in first out, 48 h). Neither used
the suffix, and both took the first mail that fitted, so an expired mail
could be given to any post of the same item in the window. This module is
the single engine; the old two are kept unchanged (their pages are not
switched in this PR) and `compare_legacy` explains every difference.

Every mail gets one match class, never forced:

* exact      the sale mail carries the auction id of a post (trusted id only);
* unique     exactly one post fits the mail's own evidence and the post has
             room for its units (decided in rounds: a mail made unique by
             units another unique mail took counts too);
* ambiguous  several posts fit: the candidates are kept, no unit is given;
* unknown    no post fits (posted without Price Broker, mail of an item the
             addon could not name, a post never imported...).

The evidence of a mail, per outcome (same character, item and suffix):

* sold       unit price within PRICE_TOLERANCE of the post's, the mail after
             the post (BEFORE_S) and before its listing time plus
             SALE_SLACK_H; a mail with another auction id than the post's
             trusted id never fits it;
* expired    the mail arrives when the listing time ends: within
             EXPIRY_TOLERANCE_S of posted_at + duration (measured on the real
             data: 173 of 189 expiry mails within 60 s, doc 19 section 4).
             A post whose duration is unknown is never a candidate;
* cancelled  within the listing time (weaker evidence: "window").

No id is made up and no ambiguous mail is split between posts. Outcomes are
versioned and append-only (dj_outcome for journal decisions, post_outcome for
every post, mail_reconciliation for every mail): a later mail, or a change of
this code, adds a version with its reason; an older version is never
updated or deleted. An outcome at horizon h uses only mails received by the
decision (post) time plus h: later evidence never leaks into it.
"""

from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
import time
from collections import defaultdict
from dataclasses import dataclass, field

log = logging.getLogger(__name__)

ENGINE = "pairing-1"           # bump when the pairing rules change (adds pairing_fix versions)
POLICY_VERSION = "accounting-1"
BEFORE_S = 600                 # a mail this long before its post still fits (clock and mail times)
SALE_SLACK_H = 2.0             # a sale mail this long after the listing time ends
EXPIRY_TOLERANCE_S = 900       # an expiry mail this close to the end of the listing time
PRICE_TOLERANCE = 0.002        # a sale fits a post at this relative unit price difference
DEFAULT_LISTING_H = 48         # a post of unknown duration: the longest window (sales only)
HORIZONS = (24, 72, 168)       # doc 06 section 8
FREEZE_DAYS = 7                # an outcome is recomputed until horizon + this, then frozen
MATCHES = ("exact", "unique", "ambiguous", "unknown")


@dataclass
class Post:
    key: str
    character: str
    posted_at: int
    item_id: int
    suffix: str
    quantity: int
    unit_price: int
    duration_h: int | None
    deposit: int | None = None
    auction_id: int | None = None      # trusted ids only (ownresults.trusted_id)
    decision_id: str | None = None
    market: str | None = None

    @property
    def group(self) -> tuple:
        return (self.character.lower(), self.item_id, self.suffix or "")

    def sale_end(self) -> int:
        return (self.posted_at + (self.duration_h or DEFAULT_LISTING_H) * 3600
                + int(SALE_SLACK_H * 3600))

    def expiry(self) -> int | None:
        return None if not self.duration_h else self.posted_at + self.duration_h * 3600


@dataclass
class Mail:
    key: str
    character: str
    received_at: int
    outcome: str
    item_id: int | None
    suffix: str
    quantity: int | None
    unit_price: int | None
    gross: int | None = None
    cut: int | None = None
    auction_id: int | None = None

    @property
    def group(self) -> tuple:
        return (self.character.lower(), self.item_id, self.suffix or "")


@dataclass
class Match:
    mail: str
    match: str                  # exact / unique / ambiguous / unknown
    basis: str | None           # auction_id / expiry_time / price_window / window
    candidates: tuple = ()      # post keys that fit (ambiguous), the post (exact / unique)
    reason: str | None = None   # why unknown or ambiguous
    units: int = 0


@dataclass
class Reconciliation:
    matches: dict = field(default_factory=dict)          # mail key -> Match
    links: list = field(default_factory=list)            # (post key, mail key, units, match, basis)

    def by_post(self) -> dict:
        out: dict = defaultdict(list)
        for link in self.links:
            out[link[0]].append(link)
        return out

    def ambiguous_posts(self) -> dict:
        out: dict = defaultdict(int)
        for m in self.matches.values():
            if m.match == "ambiguous":
                for k in m.candidates:
                    out[k] += 1
        return out


# -- the rules ---------------------------------------------------------------------------
def why_not(m: Mail, p: Post, room: int | None = None) -> str | None:
    """None when post p fits mail m on the mail's own evidence; else the
    first rule that fails (used for the candidates and to explain the
    differences with the old pairings)."""
    if m.group != p.group:
        if (m.character.lower(), m.item_id) == (p.character.lower(), p.item_id):
            return "suffix"
        return "other_item"
    rule = _evidence(m, p)
    if rule is not None:
        return rule
    qty = m.quantity or 0
    if qty > p.quantity:
        return "quantity"
    if room is not None and room < qty:
        return "room"
    return None


def _evidence(m: Mail, p: Post) -> str | None:
    """The time / price / id evidence of a mail against a post, units aside."""
    if m.outcome == "sold":
        if m.auction_id and p.auction_id and m.auction_id != p.auction_id:
            return "auction_id"
        if m.received_at < p.posted_at - BEFORE_S or m.received_at > p.sale_end():
            return "window"
        if m.unit_price and abs(m.unit_price - p.unit_price) > max(1, p.unit_price
                                                                  * PRICE_TOLERANCE):
            return "price"
        return None
    if m.outcome == "expired":
        end = p.expiry()
        if end is None:
            return "duration_unknown"
        if abs(m.received_at - end) > EXPIRY_TOLERANCE_S:
            return "expiry_time"
        return None
    if m.outcome == "cancelled":
        end = p.expiry() or p.posted_at + DEFAULT_LISTING_H * 3600
        if m.received_at < p.posted_at - BEFORE_S or m.received_at > end + EXPIRY_TOLERANCE_S:
            return "window"
        return None
    return "outcome"


BASIS = {"sold": "price_window", "expired": "expiry_time", "cancelled": "window"}


def reconcile(posts: list[Post], mails: list[Mail]) -> Reconciliation:
    """The one pairing (module docstring). Deterministic and independent of
    the order of its inputs."""
    rec = Reconciliation()
    room = {p.key: p.quantity for p in posts}
    by_group: dict = defaultdict(list)
    for p in sorted(posts, key=lambda p: (p.posted_at, p.key)):
        by_group[p.group].append(p)
    by_id: dict = {}
    for p in posts:
        if p.auction_id:
            by_id.setdefault((p.character.lower(), p.auction_id), []).append(p)
    todo: dict = defaultdict(list)
    for m in sorted(mails, key=lambda m: (m.received_at, m.key)):
        if m.item_id is None:
            rec.matches[m.key] = Match(m.key, "unknown", None, reason="no_item")
            continue
        if not m.quantity or m.quantity <= 0:
            rec.matches[m.key] = Match(m.key, "unknown", None, reason="no_quantity")
            continue
        if m.outcome == "sold" and m.auction_id:
            owners = by_id.get((m.character.lower(), m.auction_id), [])
            if len(owners) == 1 and owners[0].item_id == m.item_id:
                p = owners[0]
                if room[p.key] >= m.quantity:
                    room[p.key] -= m.quantity
                    rec.matches[m.key] = Match(m.key, "exact", "auction_id", (p.key,),
                                               None if p.group == m.group else "suffix_differs",
                                               m.quantity)
                    rec.links.append((p.key, m.key, m.quantity, "exact", "auction_id"))
                    continue
                rec.matches[m.key] = Match(m.key, "unknown", "auction_id", (p.key,),
                                           "id_over_quantity")
                continue
            if len(owners) > 1:
                rec.matches[m.key] = Match(m.key, "ambiguous", "auction_id",
                                           tuple(sorted(p.key for p in owners)), "id_shared")
                continue
        todo[m.group].append(m)
    for group, ms in sorted(todo.items(), key=lambda kv: repr(kv[0])):
        ps = by_group.get(group, [])
        while True:
            fits = {m.key: [p for p in ps if why_not(m, p, room[p.key]) is None]
                    for m in ms if m.key not in rec.matches}
            single: dict = defaultdict(list)
            for m in ms:
                if m.key in fits and len(fits[m.key]) == 1:
                    single[fits[m.key][0].key].append(m)
            progress = False
            for pk in sorted(single):
                taking = single[pk]
                if sum(m.quantity for m in taking) > room[pk]:
                    continue    # contended: they stay ambiguous below
                for m in taking:
                    room[pk] -= m.quantity
                    basis = BASIS[m.outcome]
                    rec.matches[m.key] = Match(m.key, "unique", basis, (pk,), None, m.quantity)
                    rec.links.append((pk, m.key, m.quantity, "unique", basis))
                progress = True
            if not progress:
                break
        for m in ms:
            if m.key in rec.matches:
                continue
            cands = [p for p in ps if why_not(m, p, room[p.key]) is None]
            if len(cands) >= 2:
                rec.matches[m.key] = Match(m.key, "ambiguous", BASIS[m.outcome],
                                           tuple(p.key for p in cands), "several_posts")
            elif len(cands) == 1:
                rec.matches[m.key] = Match(m.key, "ambiguous", BASIS[m.outcome],
                                           (cands[0].key,), "contended")
            else:
                near = [why_not(m, p) for p in ps]
                reason = ("no_post" if not ps else "room" if None in near else
                          sorted({x for x in near if x})[0])
                rec.matches[m.key] = Match(m.key, "unknown", None, reason=reason)
    return rec


# -- outcomes ----------------------------------------------------------------------------
def post_outcome(p: Post, links: list, mails: dict, ambiguous: int, as_of: int) -> dict:
    """The outcome of one post from its links, as of `as_of` (the mails
    given were all received by then)."""
    sold = expired = cancelled = 0
    gross = cut = 0
    cut_known = True
    classes = set()
    bases = set()
    for _pk, mk, units, match, basis in links:
        m = mails[mk]
        classes.add(match)
        bases.add(basis)
        if m.outcome == "sold":
            sold += units
            g = m.gross if m.gross is not None else (m.unit_price or 0) * (m.quantity or 0)
            gross += g * units // (m.quantity or 1)
            if m.cut is None:
                cut_known = False
            else:
                cut += m.cut * units // (m.quantity or 1)
        elif m.outcome == "expired":
            expired += units
        else:
            cancelled += units
    left = p.quantity - sold - expired - cancelled
    end = p.expiry()
    open_until = p.sale_end() if end is None else end + EXPIRY_TOLERANCE_S
    pending = left if as_of < open_until else 0
    unresolved = left - pending
    if unresolved and ambiguous:
        evidence = "ambiguous"
    elif unresolved:
        evidence = "unknown"
    elif pending and not classes:
        evidence = "pending"
    elif "unique" in classes:
        evidence = "unique"
    elif classes:
        evidence = "exact"
    else:
        evidence = "pending"
    dep = p.deposit
    return {
        "sold_qty": sold, "expired_qty": expired, "cancelled_qty": cancelled,
        "pending_qty": pending, "unresolved_qty": unresolved,
        "gross": gross if sold else 0, "cut": (cut if cut_known else None) if sold else 0,
        "deposit": dep,
        "deposit_lost": None if dep is None else dep * (expired + cancelled) // p.quantity,
        "deposit_returned": None if dep is None else dep * sold // p.quantity,
        "evidence": evidence,
        "pair_method": ENGINE + (":" + "+".join(sorted(bases)) if bases else ""),
        "links": ";".join(f"{mk}={units}:{match}" for _pk, mk, units, match, _b in
                          sorted(links, key=lambda x: x[1])),
    }


def outcomes_at(posts: list[Post], mails: list[Mail], horizon_h: int | None,
                now: int) -> dict:
    """post key -> outcome at the horizon (hours after the post; None = all
    the evidence up to now). Point in time: each post is reconciled with
    the posts made and the mails received by its own horizon time."""
    out: dict = {}
    by_group_p: dict = defaultdict(list)
    for p in posts:
        by_group_p[p.group].append(p)
    by_group_m: dict = defaultdict(list)
    for m in mails:
        by_group_m[m.group].append(m)
    mail_of = {m.key: m for m in mails}
    for group, ps in by_group_p.items():
        cache: dict = {}
        for p in ps:
            t = now if horizon_h is None else min(now, p.posted_at + horizon_h * 3600)
            if t not in cache:
                cache[t] = reconcile([q for q in ps if q.posted_at <= t],
                                     [m for m in by_group_m.get(group, [])
                                      if m.received_at <= t])
            rec = cache[t]
            o = post_outcome(p, rec.by_post().get(p.key, []), mail_of,
                             rec.ambiguous_posts().get(p.key, 0), t)
            o["as_of"] = t
            o["evidence_vintage"] = max((mail_of[link[1]].received_at
                                         for link in rec.by_post().get(p.key, [])), default=None)
            out[p.key] = o
    return out


# -- loading -----------------------------------------------------------------------------
def post_key(character: str, posted_at: int, item_id: int, quantity: int, unit_price: int,
             ident: str) -> str:
    return f"{character}|{posted_at}|{item_id}|{quantity}|{unit_price}|{ident}"


def load(conn: sqlite3.Connection, region: str) -> tuple[list[Post], list[Mail]]:
    from .ownresults import TRUSTED_ID
    cols = {r[1] for r in conn.execute("PRAGMA table_info(my_posts)")}
    ident = "ident" if "ident" in cols else "'n.0'"
    trusted = TRUSTED_ID if "id_match" in cols else "NULL"
    decision = "decision_id" if "decision_id" in cols else "NULL"
    posts = [Post(post_key(c, at, item, q, unit, idn), c, at, item, sfx or "", q, unit, dur,
                  dep, aid, dec, mk)
             for c, at, item, sfx, q, unit, dur, dep, aid, dec, mk, idn in conn.execute(
                 "SELECT character, posted_at, item_id, suffix, quantity, unit_price, duration_h,"
                 f" deposit, {trusted}, {decision}, market, {ident} FROM my_posts WHERE region=?",
                 (region,))]
    mails = [Mail(f"{c}|{k}", c, at, out, item, sfx or "", q, unit, gross, cut, aid)
             for c, k, at, out, item, sfx, q, unit, gross, cut, aid in conn.execute(
                 "SELECT character, mail_key, received_at, outcome, item_id, suffix, quantity,"
                 " unit_price, gross, cut, auction_id FROM my_auction_results WHERE region=?",
                 (region,))]
    return posts, mails


def inputs_hash(posts: list[Post], mails: list[Mail]) -> str:
    h = hashlib.sha1()
    for p in sorted(posts, key=lambda p: p.key):
        h.update(repr((p.key, p.suffix, p.duration_h, p.deposit, p.auction_id,
                       p.decision_id)).encode())
    for m in sorted(mails, key=lambda m: m.key):
        h.update(repr((m.key, m.received_at, m.outcome, m.item_id, m.suffix, m.quantity,
                       m.unit_price, m.gross, m.cut, m.auction_id)).encode())
    return h.hexdigest()[:16]


# -- versions (append-only) --------------------------------------------------------------
POST_FIELDS = ("sold_qty", "expired_qty", "cancelled_qty", "pending_qty", "unresolved_qty",
               "gross", "cut", "deposit", "deposit_lost", "deposit_returned", "evidence",
               "pair_method", "links", "evidence_vintage")
MAIL_FIELDS = ("match", "basis", "candidates", "units", "reason")


def _latest(conn, sql: str, args) -> dict:
    out: dict = {}
    cur = conn.execute(sql, args)
    names = [d[0] for d in cur.description]
    for row in cur:
        r = dict(zip(names, row))
        out[r.pop("_k")] = r
    return out


def _reason(old: dict | None, code_version: str) -> str:
    if old is None:
        return "first"
    if old.get("code_version") != code_version:
        return "pairing_fix"
    return "late_evidence"


def update(conn: sqlite3.Connection, region: str, now: int | None = None,
           code_version: str = ENGINE) -> dict:
    """Reconciles every post and mail of the region and appends the versions
    that changed: mail_reconciliation, post_outcome (HORIZONS) and dj_outcome
    for the journal's decisions. The caller holds the write transaction.
    Returns the counts of new versions."""
    now = int(now if now is not None else time.time())
    posts, mails = load(conn, region)
    digest = inputs_hash(posts, mails)
    final = reconcile(posts, mails)
    counts = {"mail_versions": 0, "post_versions": 0, "decision_versions": 0, "frozen": 0}
    # mails
    old = _latest(conn, "SELECT character || '|' || mail_key AS _k, version, match, basis,"
                  " candidates, units, reason, code_version FROM mail_reconciliation m WHERE"
                  " region=? AND version = (SELECT MAX(version) FROM mail_reconciliation x"
                  " WHERE x.region = m.region AND x.character = m.character AND x.mail_key ="
                  " m.mail_key)", (region,))
    mail_of = {m.key: m for m in mails}
    rows = []
    for mk, mt in sorted(final.matches.items()):
        new = {"match": mt.match, "basis": mt.basis, "candidates": ",".join(mt.candidates),
               "units": mt.units, "reason": mt.reason}
        prev = old.get(mk)
        if prev is not None and all(prev[f] == new[f] for f in MAIL_FIELDS) \
                and prev["code_version"] == code_version:
            continue
        m = mail_of[mk]
        rows.append((region, m.character, mk.split("|", 1)[1],
                     (prev["version"] + 1) if prev else 1, *[new[f] for f in MAIL_FIELDS],
                     _reason(prev, code_version), now, code_version))
    conn.executemany("INSERT INTO mail_reconciliation (region, character, mail_key, version,"
                     " match, basis, candidates, units, reason, change, computed_at,"
                     " code_version) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    counts["mail_versions"] = len(rows)
    # posts at each horizon
    old = _latest(conn, "SELECT post_key || '#' || horizon_h AS _k, * FROM post_outcome o"
                  " WHERE region=? AND version = (SELECT MAX(version) FROM post_outcome x WHERE"
                  " x.region = o.region AND x.post_key = o.post_key AND x.horizon_h ="
                  " o.horizon_h)", (region,))
    post_of = {p.key: p for p in posts}
    rows = []
    by_decision: dict = {}
    for h in HORIZONS:
        for pk, o in sorted(outcomes_at(posts, mails, h, now).items()):
            p = post_of[pk]
            prev = old.get(f"{pk}#{h}")
            frozen = now > p.posted_at + (h + FREEZE_DAYS * 24) * 3600
            if p.decision_id:
                by_decision[(p.decision_id, h)] = (o, p)
            if prev is not None and all(prev[f] == o[f] for f in POST_FIELDS) \
                    and prev["code_version"] == code_version:
                continue
            if prev is not None and frozen and prev["code_version"] == code_version:
                counts["frozen"] += 1
                continue
            rows.append((region, pk, h, (prev["version"] + 1) if prev else 1, p.character,
                         p.posted_at, p.item_id, p.suffix, p.quantity, p.unit_price,
                         p.decision_id, *[o[f] for f in POST_FIELDS], o["as_of"],
                         _reason(prev, code_version), now, code_version, POLICY_VERSION,
                         digest))
    conn.executemany(
        "INSERT INTO post_outcome (region, post_key, horizon_h, version, character, posted_at,"
        " item_id, suffix, quantity, unit_price, decision_id, " + ", ".join(POST_FIELDS) +
        ", as_of, reason, computed_at, code_version, policy_version, inputs_hash) VALUES (" +
        ",".join("?" * (11 + len(POST_FIELDS) + 6)) + ")", rows)
    counts["post_versions"] = len(rows)
    counts["decision_versions"] = _decision_outcomes(conn, region, now, code_version,
                                                     by_decision, digest)
    totals = {k: 0 for k in MATCHES}
    for mt in final.matches.values():
        totals[mt.match] += 1
    conn.execute("INSERT OR REPLACE INTO outcome_runs (region, run_at, code_version,"
                 " policy_version, inputs_hash, posts, mails, summary) VALUES (?,?,?,?,?,?,?,?)",
                 (region, now, code_version, POLICY_VERSION, digest, len(posts), len(mails),
                  json.dumps({**counts, "matches": totals}, sort_keys=True)))
    return counts


DJ_FIELDS = ("sold_qty", "gross", "cut", "deposit_lost", "vendor_gold", "de_value", "held_qty",
             "evidence", "pair_method", "expired_qty", "cancelled_qty", "pending_qty",
             "unresolved_qty", "deposit_returned", "links")


def decision_outcome(action: str, exec_status: str | None, aq: int | None, ap: int | None,
                     units: int | None, post: dict | None) -> dict:
    """The outcome of one journal decision (append-only dj_outcome). A post
    (POST / OVERRIDE) takes its post's outcome; a VENDOR sale has gold only
    when its execution was confirmed (reversed: 0); a DISENCHANT never has a
    realized value (materials are not sold); WAIT / NONE hold units;
    UNRESOLVED is unknown."""
    o = dict.fromkeys(DJ_FIELDS)
    if action in ("POST", "OVERRIDE"):
        if post is None:
            o.update(evidence="unknown", pair_method=ENGINE, reason_detail="no_post")
        else:
            o.update({k: post.get(k) for k in DJ_FIELDS if k in post})
        return o
    if action == "VENDOR":
        if exec_status == "confirmed" and ap is not None and aq:
            o.update(vendor_gold=ap * aq, sold_qty=aq, evidence="exact",
                     pair_method="ledger_exact")
        elif exec_status == "reversed":
            o.update(vendor_gold=0, sold_qty=0, evidence="exact", pair_method="buyback")
        else:
            o.update(evidence="unknown", pair_method="ledger")
        return o
    if action == "DISENCHANT":
        o.update(evidence="unknown" if exec_status != "confirmed" else "exact",
                 pair_method="spellcast", reason_detail="no_realized_value")
        return o
    if action in ("WAIT", "NONE"):
        o.update(held_qty=units, evidence="not_applicable", pair_method="held")
        return o
    o.update(evidence="unknown", pair_method="unresolved")
    return o


def _decision_outcomes(conn, region, now, code_version, by_decision, digest) -> int:
    try:
        decisions = conn.execute(
            "SELECT decision_id, action, exec_status, action_qty, action_price, opp_units, at"
            " FROM dj_decision WHERE region=?", (region,)).fetchall()
    except sqlite3.OperationalError:
        return 0
    old = _latest(conn, "SELECT decision_id || '#' || horizon_h AS _k, * FROM dj_outcome o"
                  " WHERE region=? AND version = (SELECT MAX(version) FROM dj_outcome x WHERE"
                  " x.region = o.region AND x.decision_id = o.decision_id AND x.horizon_h ="
                  " o.horizon_h)", (region,))
    rows = []
    for did, action, status, aq, ap, units, at in decisions:
        for h in HORIZONS:
            if action in ("POST", "OVERRIDE"):
                found = by_decision.get((did, h))
                post = found[0] if found else None
            else:
                post = None
                if now < at + h * 3600 and action == "VENDOR" and status in (None, "awaiting"):
                    continue
            o = decision_outcome(action, status, aq, ap, units, post)
            o.pop("reason_detail", None)
            prev = old.get(f"{did}#{h}")
            if prev is not None and all(prev.get(f) == o.get(f) for f in DJ_FIELDS) \
                    and prev.get("code_version") == code_version:
                continue
            if prev is not None and now > at + (h + FREEZE_DAYS * 24) * 3600 \
                    and prev.get("code_version") == code_version:
                continue
            rows.append((region, did, h, (prev["version"] + 1) if prev else 1,
                         *[o.get(f) for f in DJ_FIELDS], _reason(prev, code_version), now,
                         code_version, POLICY_VERSION, digest))
    conn.executemany(
        "INSERT INTO dj_outcome (region, decision_id, horizon_h, version, " +
        ", ".join(DJ_FIELDS) + ", reason, computed_at, code_version, policy_version,"
        " inputs_hash) VALUES (" + ",".join("?" * (4 + len(DJ_FIELDS) + 5)) + ")", rows)
    return len(rows)


def latest_post_outcomes(conn: sqlite3.Connection, region: str, horizon_h: int) -> list[dict]:
    cur = conn.execute(
        "SELECT * FROM post_outcome o WHERE region=? AND horizon_h=? AND version = (SELECT"
        " MAX(version) FROM post_outcome x WHERE x.region = o.region AND x.post_key ="
        " o.post_key AND x.horizon_h = o.horizon_h)", (region, horizon_h))
    names = [d[0] for d in cur.description]
    return [dict(zip(names, r)) for r in cur]


# -- the old pairings, compared ----------------------------------------------------------
def compare_legacy(posts: list[Post], mails: list[Mail]) -> dict:
    """Runs the two old pairings (ownresults.pair_cases, sellresults.pair) and
    this engine on the same posts and mails and explains every difference of
    a post's outcome (units sold / come back) by the rule behind it."""
    from . import ownresults, sellresults

    new = reconcile(posts, mails)
    new_by_post = new.by_post()
    mail_of = {m.key: m for m in mails}
    post_of = {p.key: p for p in posts}
    # old A: one mail per post, same quantity, no suffix
    idx = {i: m for i, m in enumerate(sorted(mails, key=lambda m: m.key))}
    a_mails = [(i, m.character, m.received_at, m.outcome, m.item_id, m.quantity,
                m.unit_price, m.auction_id) for i, m in idx.items() if m.item_id is not None]
    a_posts = sorted(posts, key=lambda p: (p.posted_at, p.key))
    a_links: dict = {}
    for post, pick in ownresults.pair_cases(
            [(p.character, p.posted_at, p.item_id, p.suffix, p.quantity, p.unit_price,
              p.duration_h, p.auction_id) for p in a_posts], a_mails):
        p = next(q for q in a_posts if (q.character, q.posted_at, q.item_id, q.suffix,
                                        q.quantity, q.unit_price, q.duration_h,
                                        q.auction_id) == post)
        m = idx[pick[0]]
        a_links.setdefault(p.key, []).append((m.key, p.quantity))
    # old B: units first in first out, per character and item
    b_links: dict = defaultdict(list)
    groups: dict = {}
    for p in posts:
        d = {"key": p.key, "posted_at": p.posted_at, "quantity": p.quantity,
             "unit_price": p.unit_price, "duration_h": p.duration_h,
             "auction_id": p.auction_id}
        groups.setdefault((p.character.lower(), p.item_id), ([], []))[0].append(d)
    for m in mails:
        k = (m.character.lower(), m.item_id)
        if k in groups and m.item_id is not None:
            groups[k][1].append({"key": m.key, "received_at": m.received_at,
                                 "outcome": m.outcome, "quantity": m.quantity,
                                 "unit_price": m.unit_price, "gross": m.gross, "cut": m.cut,
                                 "auction_id": m.auction_id})
    for ps, ms in groups.values():
        links: list = []
        sellresults.pair(ps, ms, links)
        for pd, md, take in links:
            b_links[pd["key"]].append((md["key"], take))

    def units(links, which):
        return sum(u for mk, u in links if (mail_of[mk].outcome == "sold") == (which == "sold"))

    out = {"posts": len(posts), "mails": len(mails), "a": {}, "b": {}}
    for name, old in (("a", a_links), ("b", b_links)):
        diffs = []
        reasons: dict = defaultdict(int)
        same = 0
        for p in posts:
            o_links = old.get(p.key, [])
            n_links = [(mk, u) for _pk, mk, u, _mt, _b in new_by_post.get(p.key, [])]
            o_sold, o_back = units(o_links, "sold"), units(o_links, "back")
            n_sold, n_back = units(n_links, "sold"), units(n_links, "back")
            if (o_sold, o_back) == (n_sold, n_back) and sorted(o_links) == sorted(n_links):
                same += 1
                continue
            why = set()
            n_keys = {mk for mk, _ in n_links}
            o_keys = {mk for mk, _ in o_links}
            for mk in o_keys - n_keys:
                mt = new.matches.get(mk)
                if mt is None:
                    why.add("new:not_seen")
                elif mt.match in ("exact", "unique"):
                    why.add(f"new:{mt.match}_elsewhere:{mt.basis}")
                elif mt.match == "ambiguous":
                    why.add(f"new:ambiguous:{mt.reason}")
                else:
                    rule = why_not(mail_of[mk], post_of[p.key])
                    why.add(f"new:not_a_candidate:{rule or mt.reason}")
            for mk in n_keys - o_keys:
                m = mail_of[mk]
                if name == "a" and m.quantity != p.quantity:
                    why.add("old:needs_same_quantity")
                elif name == "a" and m.received_at > p.posted_at + (p.duration_h or 24) * 3600 \
                        + 2 * 3600:
                    why.add("old:window_24h")
                else:
                    taken = [q for q, ls in old.items() if any(x == mk for x, _ in ls)]
                    if taken:
                        why.add("old:given_to_another_post")
                    elif m.suffix != (p.suffix or "") or m.item_id is None:
                        why.add("old:other_key")
                    else:
                        why.add("old:not_paired")
            if not why and (o_sold, o_back) != (n_sold, n_back):
                why.add("units_split")
            if not why:
                why.add("same_units_other_split")
            for w in why:
                reasons[w] += 1
            diffs.append({"post": p.key, "old": [o_sold, o_back], "new": [n_sold, n_back],
                          "why": sorted(why)})
        material = [d for d in diffs if d["old"] != d["new"]]
        out[name] = {"same": same, "different": len(diffs), "material": len(material),
                     "reasons": dict(sorted(reasons.items())),
                     "unexplained": sum(1 for d in diffs if not d["why"]),
                     "material_list": material}
    return out


def summary(rec: Reconciliation, mails: list[Mail]) -> dict:
    """Mails by outcome x match class, and how many are reliable (exact or
    unique): the negative evidence (expired / cancelled) is the point."""
    out: dict = {}
    mail_of = {m.key: m for m in mails}
    for mk, mt in rec.matches.items():
        row = out.setdefault(mail_of[mk].outcome, {k: 0 for k in MATCHES})
        row[mt.match] += 1
    for row in out.values():
        n = sum(row[k] for k in MATCHES)
        row["reliable_share"] = (row["exact"] + row["unique"]) / n if n else None
    reasons: dict = defaultdict(int)
    for mt in rec.matches.values():
        if mt.match in ("ambiguous", "unknown"):
            reasons[f"{mt.match}:{mt.reason}"] += 1
    return {"by_outcome": out, "reasons": dict(sorted(reasons.items()))}
