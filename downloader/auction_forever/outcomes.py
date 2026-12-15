"""PR 9: one post <-> mail reconciliation engine and versioned outcomes
(docs/audit/19_PR9_OUTCOMES_ACCOUNTING.md, methodology section 32).

The app had two pairings of your posts (my_posts) with your mailbox results
(my_auction_results): `ownresults.cases` (one mail per post, same quantity,
24 h) and `sellresults.pair` (units first in first out, 48 h). Neither used
the suffix, and both took the first mail that fitted, so an expired mail
could be given to any post of the same item in the window. This module is
the single engine; the old two are kept unchanged (their pages are not
switched in this PR) and `compare_legacy` explains every difference.

Mail-to-post reconciliation is evidence about YOUR outcomes. It is not
post-to-API-auction reconciliation (needed to validate the API classifier's
labels): `api_links` measures that apart, and never feeds the pairing.

Every mail gets one match class, never forced:

* exact      confirmed identity: the mail and the post carry the same auction
             id IN ONE NAMESPACE, and nothing else contradicts it. The post's
             trusted id is the game client's; a mail's id is an API auction
             found by matching (ingame.match_mails, a heuristic). The two
             namespaces are not known to be the same (review P0-41: none of
             the 54 inferred API ids equals one of the client ids), so ids are
             neither evidence for nor against a pairing
             (ID_NAMESPACES_EQUIVALENT) and no mail is exact today;
* unique     a heuristic match: exactly one post fits the mail's own evidence
             and has room for its units (decided in rounds: a mail made unique
             by units another unique mail took counts too). Never confirmed
             identity;
* ambiguous  several posts fit, or mails contend for one post: the candidates
             are kept, no unit is given;
* unknown    no post fits (posted without Price Broker, mail of an item the
             addon could not name, a post never imported...).

The evidence of a mail, per outcome (same character, realm when both are
known, house / market when both are known, item and suffix):

* sold       unit price within PRICE_TOLERANCE of the post's (basis
             price_window); a sale mail with no price is a weaker
             window_no_price basis, never presented as price evidence; the
             mail after the post (BEFORE_S) and before its listing time plus
             SALE_SLACK_H;
* expired    the mail arrives when the listing time ends: within
             EXPIRY_TOLERANCE_S of posted_at + duration (measured on the real
             data: doc 19 section 4). A post whose duration is unknown is
             never a candidate. An expiry of the units left after a partial
             sale is "residual", of a whole post "full";
* cancelled  within the listing time (weaker evidence: "window").

Times kept apart (review P0-43): the event (posted_at, received_at), when it
became available to the app (imported_at), the evaluation cutoff of an
outcome (posted_at + horizon), when it was computed (computed_at) and the
evidence vintage (the latest mail used, and when the latest one used was
imported). A horizon's outcome is a retrospective reconstruction at EVENT
time from the evidence imported so far, not a replay of what the app knew at
the cutoff: mails imported after the cutoff are counted (late_imported_qty).
An outcome is provisional until MATURE_H after its cutoff, mature, and frozen
after FREEZE_DAYS: only a version that was itself computed mature can be
frozen. Versions are append-only (dj_outcome for journal decisions,
post_outcome for every post, mail_reconciliation for every mail).

Per-post horizon outcomes are NOT summable across posts: each uses its own
cutoff, so a mail can sit on one post at one cutoff and on another at a
later one (review P0-42). Economic totals use one reconciliation at a common
cutoff (accounting.py), where every mail and unit counts once
(`conservation`).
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

ENGINE = "pairing-2"           # bump when the pairing rules change (adds pairing_fix versions)
POLICY_VERSION = "accounting-2"
BEFORE_S = 600                 # a mail this long before its post still fits (clock and mail times)
SALE_SLACK_H = 2.0             # a sale mail this long after the listing time ends
EXPIRY_TOLERANCE_S = 900       # an expiry mail this close to the end of the listing time
PRICE_TOLERANCE = 0.002        # a sale fits a post at this relative unit price difference
DEFAULT_LISTING_H = 48         # a post of unknown duration: the longest window (sales only)
HORIZONS = (24, 72, 168)       # doc 06 section 8
MATURE_H = 24                  # an outcome is provisional until its cutoff + this (imports lag)
FREEZE_DAYS = 7                # a mature outcome is recomputed until horizon + this, then frozen
MATCHES = ("exact", "unique", "ambiguous", "unknown")
# Client auction ids (my_posts, the game's) and API auction ids (my_auction_results, found by
# matching) are not known to be one namespace: ids neither confirm nor exclude a pairing.
ID_NAMESPACES_EQUIVALENT = False
RECONSTRUCTION = "event_time_retrospective"
PARAMS = {"engine": ENGINE, "policy": POLICY_VERSION, "before_s": BEFORE_S,
          "sale_slack_h": SALE_SLACK_H, "expiry_tolerance_s": EXPIRY_TOLERANCE_S,
          "price_tolerance": PRICE_TOLERANCE, "default_listing_h": DEFAULT_LISTING_H,
          "horizons": list(HORIZONS), "mature_h": MATURE_H, "freeze_days": FREEZE_DAYS,
          "id_namespaces_equivalent": ID_NAMESPACES_EQUIVALENT,
          "reconstruction": RECONSTRUCTION}
# house label of a mail -> faction token of a market key (pve_horde, pvp_alliance...)
HOUSE_FACTION = {"horde": "horde", "alliance": "alliance", "blackwater": "neutral",
                 "neutral": "neutral"}


def _realm(text: str | None) -> str:
    return (text or "").strip().lower().replace(" ", "")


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
    client_id: int | None = None       # the game client's auction id, trusted ids only
    decision_id: str | None = None
    market: str | None = None
    realm: str | None = None
    imported_at: int | None = None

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
    api_id: int | None = None          # an API auction found by matching (heuristic)
    realm: str | None = None
    house_id: int | None = None
    house_label: str | None = None
    imported_at: int | None = None
    deposit: int | None = None         # deposit the mail gave back, when it says

    @property
    def group(self) -> tuple:
        return (self.character.lower(), self.item_id, self.suffix or "")


@dataclass
class Match:
    mail: str
    match: str                  # exact / unique / ambiguous / unknown
    basis: str | None           # auction_id / expiry_time / price_window / window_no_price / window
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
def why_not(m: Mail, p: Post, room: int | None = None,
            ids: bool = ID_NAMESPACES_EQUIVALENT) -> str | None:
    """None when post p fits mail m on the mail's own evidence; else the
    first rule that fails (used for the candidates and to explain the
    differences with the old pairings)."""
    if m.group != p.group:
        if (m.character.lower(), m.item_id) == (p.character.lower(), p.item_id):
            return "suffix"
        return "other_item"
    rule = _evidence(m, p, ids)
    if rule is not None:
        return rule
    qty = m.quantity or 0
    if qty > p.quantity:
        return "quantity"
    if room is not None and room < qty:
        return "room"
    return None


def _house_ok(market: str | None, label: str | None) -> bool:
    """False only when both are known and name different factions."""
    if not market or not label:
        return True
    want = HOUSE_FACTION.get(label.strip().lower())
    have = market.strip().lower().rsplit("_", 1)[-1]
    return want is None or have not in HOUSE_FACTION.values() or want == have


def _evidence(m: Mail, p: Post, ids: bool = ID_NAMESPACES_EQUIVALENT) -> str | None:
    """The identity / time / price / id evidence of a mail against a post,
    units aside."""
    if _realm(m.realm) and _realm(p.realm) and _realm(m.realm) != _realm(p.realm):
        return "realm"
    if not _house_ok(p.market, m.house_label):
        return "house"
    if m.outcome == "sold":
        if ids and m.api_id and p.client_id and m.api_id != p.client_id:
            return "auction_id"
        if m.received_at < p.posted_at - BEFORE_S or m.received_at > p.sale_end():
            return "window"
        if m.unit_price is not None and abs(m.unit_price - p.unit_price) > max(
                1, p.unit_price * PRICE_TOLERANCE):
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


def basis_of(m: Mail) -> str:
    if m.outcome == "sold":
        return "price_window" if m.unit_price is not None else "window_no_price"
    return {"expired": "expiry_time", "cancelled": "window"}.get(m.outcome, "window")


def reconcile(posts: list[Post], mails: list[Mail],
              ids: bool = ID_NAMESPACES_EQUIVALENT) -> Reconciliation:
    """The one pairing (module docstring). Deterministic and independent of
    the order of its inputs. ids: treat a mail's API id and a post's client
    id as one namespace (off: module docstring)."""
    rec = Reconciliation()
    room = {p.key: p.quantity for p in posts}
    by_group: dict = defaultdict(list)
    for p in sorted(posts, key=lambda p: (p.posted_at, p.key)):
        by_group[p.group].append(p)
    by_id: dict = {}
    if ids:
        for p in posts:
            if p.client_id:
                by_id.setdefault((p.character.lower(), p.client_id), []).append(p)
    todo: dict = defaultdict(list)
    exact_claims: dict = defaultdict(list)
    for m in sorted(mails, key=lambda m: (m.received_at, m.key)):
        if m.item_id is None:
            rec.matches[m.key] = Match(m.key, "unknown", None, reason="no_item")
            continue
        if not m.quantity or m.quantity <= 0:
            rec.matches[m.key] = Match(m.key, "unknown", None, reason="no_quantity")
            continue
        if ids and m.outcome == "sold" and m.api_id:
            owners = by_id.get((m.character.lower(), m.api_id), [])
            if len(owners) > 1:
                rec.matches[m.key] = Match(m.key, "ambiguous", "auction_id",
                                           tuple(sorted(p.key for p in owners)), "id_shared")
                continue
            if len(owners) == 1:
                p = owners[0]
                rule = why_not(m, p, None, ids)      # the id must not contradict the rest
                if rule is not None:
                    rec.matches[m.key] = Match(m.key, "unknown", "auction_id", (p.key,),
                                               f"id_contradicted:{rule}")
                    continue
                exact_claims[p.key].append(m)
                continue
        todo[m.group].append(m)
    # exact mails of one post: all of them fit its units, or none is given (never first fit)
    for pk in sorted(exact_claims):
        ms = exact_claims[pk]
        if sum(m.quantity for m in ms) > room[pk]:
            for m in ms:
                rec.matches[m.key] = Match(m.key, "ambiguous", "auction_id", (pk,),
                                           "id_contended")
            continue
        for m in ms:
            room[pk] -= m.quantity
            rec.matches[m.key] = Match(m.key, "exact", "auction_id", (pk,), None, m.quantity)
            rec.links.append((pk, m.key, m.quantity, "exact", "auction_id"))
    for group, ms in sorted(todo.items(), key=lambda kv: repr(kv[0])):
        ps = by_group.get(group, [])
        while True:
            fits = {m.key: [p for p in ps if why_not(m, p, room[p.key], ids) is None]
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
                    basis = basis_of(m)
                    rec.matches[m.key] = Match(m.key, "unique", basis, (pk,), None, m.quantity)
                    rec.links.append((pk, m.key, m.quantity, "unique", basis))
                progress = True
            if not progress:
                break
        for m in ms:
            if m.key in rec.matches:
                continue
            cands = [p for p in ps if why_not(m, p, room[p.key], ids) is None]
            if len(cands) >= 2:
                rec.matches[m.key] = Match(m.key, "ambiguous", basis_of(m),
                                           tuple(p.key for p in cands), "several_posts")
            elif len(cands) == 1:
                rec.matches[m.key] = Match(m.key, "ambiguous", basis_of(m),
                                           (cands[0].key,), "contended")
            else:
                near = [why_not(m, p, None, ids) for p in ps]
                reason = ("no_post" if not ps else "room" if None in near else
                          sorted({x for x in near if x})[0])
                rec.matches[m.key] = Match(m.key, "unknown", None, reason=reason)
    return rec


def conservation(rec: Reconciliation, posts: list[Post], mails: list[Mail]) -> dict:
    """Every mail on at most one post, with its own units; no post above its
    quantity; mail units = given + not given. violations must be 0."""
    qty = {p.key: p.quantity for p in posts}
    mail_of = {m.key: m for m in mails}
    per_mail: dict = defaultdict(int)
    per_post: dict = defaultdict(int)
    posts_of_mail: dict = defaultdict(set)
    for pk, mk, units, _m, _b in rec.links:
        per_mail[mk] += units
        per_post[pk] += units
        posts_of_mail[mk].add(pk)
    total = sum(m.quantity or 0 for m in mails)
    given = sum(per_mail.values())
    violations = {
        "mail_on_several_posts": sum(1 for v in posts_of_mail.values() if len(v) > 1),
        "mail_units_other_than_its_own": sum(
            1 for mk, u in per_mail.items() if u != (mail_of[mk].quantity or 0)),
        "post_above_its_quantity": sum(1 for pk, u in per_post.items() if u > qty.get(pk, 0)),
        "mail_without_class": sum(1 for m in mails if m.key not in rec.matches),
    }
    return {"mail_units": total, "given": given, "not_given": total - given,
            "violations": violations, "ok": not any(violations.values())}


# -- outcomes ----------------------------------------------------------------------------
def _expiry_kind(sold: int, expired: int, quantity: int) -> str | None:
    if not expired:
        return None
    if expired == quantity:
        return "full"
    return "residual" if sold else "partial"


def post_outcome(p: Post, links: list, mails: dict, ambiguous: int, as_of: int) -> dict:
    """The outcome of one post from its links, as of `as_of` (the mails
    given were all received by then). Unknown money stays None (review
    P0-45): a sale with no gross makes gross None, one with no cut makes cut
    None; the deposit splits exactly into returned (sold units: the sale
    mails' own deposit when every one says it, else proportional), lost
    (expired / cancelled units, proportional) and unresolved (units still
    listed or with no mail: unknown, never zero)."""
    sold = expired = cancelled = 0
    gross: int | None = 0
    cut: int | None = 0
    mail_dep: int | None = 0
    classes = set()
    bases = set()
    late = 0
    avail = None
    for _pk, mk, units, match, basis in links:
        m = mails[mk]
        classes.add(match)
        bases.add(basis)
        if m.imported_at is not None:
            avail = m.imported_at if avail is None else max(avail, m.imported_at)
            if m.imported_at > as_of:
                late += units
        if m.outcome == "sold":
            sold += units
            g = m.gross if m.gross is not None else (
                m.unit_price * m.quantity if m.unit_price is not None and m.quantity else None)
            gross = None if gross is None or g is None else gross + g
            cut = None if cut is None or m.cut is None else cut + m.cut
            mail_dep = None if mail_dep is None or m.deposit is None else mail_dep + m.deposit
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
    returned = lost = rest = None
    dep_basis = None
    if dep is not None:
        if sold and mail_dep is not None:
            returned, dep_basis = mail_dep, "mail"
        else:
            returned, dep_basis = dep * sold // p.quantity, "proportional" if sold else "none"
        lost = dep * (expired + cancelled) // p.quantity        # always a proportional estimate
        if returned + lost > dep:
            # the mails give back more than the post paid, or more than its units allow:
            # contradictory, kept out of the accounting (review P0-45b), never clipped
            returned = lost = rest = None
            dep_basis = "contradictory"
        else:
            rest = dep - returned - lost
    return {
        "sold_qty": sold, "expired_qty": expired, "cancelled_qty": cancelled,
        "pending_qty": pending, "unresolved_qty": unresolved,
        "gross": gross if sold else 0, "cut": cut if sold else 0,
        "deposit": dep, "deposit_lost": lost, "deposit_returned": returned,
        "deposit_unresolved": rest, "deposit_basis": dep_basis,
        "expiry_kind": _expiry_kind(sold, expired, p.quantity),
        "evidence": evidence,
        "pair_method": ENGINE + (":" + "+".join(sorted(bases)) if bases else ""),
        "links": ";".join(f"{mk}={units}:{match}" for _pk, mk, units, match, _b in
                          sorted(links, key=lambda x: x[1])),
        "late_imported_qty": late, "evidence_available_at": avail,
    }


def outcomes_at(posts: list[Post], mails: list[Mail], horizon_h: int | None,
                now: int) -> dict:
    """post key -> outcome at the horizon (hours after the post; None = all
    the evidence up to now). Each post is reconciled with the posts made and
    the mails received (event time) by its own cutoff: a per-post historical
    evaluation, not summable across posts (module docstring)."""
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
            o["cutoff"] = p.posted_at + horizon_h * 3600 if horizon_h is not None else now
            o["evidence_vintage"] = max((mail_of[link[1]].received_at
                                         for link in rec.by_post().get(p.key, [])), default=None)
            out[p.key] = o
    return out


def state_of(cutoff: int, now: int) -> str:
    """provisional before cutoff + MATURE_H, mature, frozen after cutoff +
    FREEZE_DAYS (doc 19 section 3)."""
    if now < cutoff + MATURE_H * 3600:
        return "provisional"
    if now > cutoff + FREEZE_DAYS * 86400:
        return "frozen"
    return "mature"


# -- loading -----------------------------------------------------------------------------
def post_key(character: str, posted_at: int, item_id: int, quantity: int, unit_price: int,
             ident: str) -> str:
    return f"{character}|{posted_at}|{item_id}|{quantity}|{unit_price}|{ident}"


def _cols(conn, table: str) -> set:
    return {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}


def load(conn: sqlite3.Connection, region: str) -> tuple[list[Post], list[Mail]]:
    from .ownresults import TRUSTED_ID
    cols = _cols(conn, "my_posts")
    ident = "ident" if "ident" in cols else "'n.0'"
    trusted = TRUSTED_ID if "id_match" in cols else "NULL"
    decision = "decision_id" if "decision_id" in cols else "NULL"
    posts = [Post(post_key(c, at, item, q, unit, idn), c, at, item, sfx or "", q, unit, dur,
                  dep, aid, dec, mk, realm, imp)
             for c, at, item, sfx, q, unit, dur, dep, aid, dec, mk, idn, realm, imp in
             conn.execute(
                 "SELECT character, posted_at, item_id, suffix, quantity, unit_price, duration_h,"
                 f" deposit, {trusted}, {decision}, market, {ident}, realm, imported_at"
                 " FROM my_posts WHERE region=?", (region,))]
    mails = [Mail(f"{c}|{k}", c, at, out, item, sfx or "", q, unit, gross, cut, aid, realm,
                  house, label, imp, dep)
             for c, k, at, out, item, sfx, q, unit, gross, cut, aid, realm, house, label, imp,
             dep in conn.execute(
                 "SELECT character, mail_key, received_at, outcome, item_id, suffix, quantity,"
                 " unit_price, gross, cut, auction_id, realm, house_id, house_label,"
                 " imported_at, deposit FROM my_auction_results WHERE region=?", (region,))]
    return posts, mails


def journal_hash(conn: sqlite3.Connection, region: str) -> str:
    """The journal evidence an update used: decisions, execution records,
    unresolved conflicts (review P0-43: the run manifest names it)."""
    h = hashlib.sha1()
    for sql in ("SELECT decision_id, action, exec_status, at, imported_at, action_qty,"
                " action_price, link_method, continuity, exec_compatible, opportunity_id,"
                " opp_units, dispatch, character, item_id, suffix FROM dj_decision WHERE"
                " region=? ORDER BY 1",
                "SELECT record_id, decision_id, at, result, auction_id, method, imported_at"
                " FROM dj_execution WHERE region=? ORDER BY 1",
                "SELECT record_id, payload_hash, kind FROM dj_conflict WHERE region=? AND"
                " resolved_at IS NULL ORDER BY 1, 2",
                "SELECT opportunity_id, state, close_decision_id FROM dj_opportunity WHERE"
                " region=? AND state = 'conflict' ORDER BY 1"):
        try:
            for row in conn.execute(sql, (region,)):
                h.update(repr(row).encode())
        except sqlite3.OperationalError:
            h.update(b"-")
    return h.hexdigest()[:16]


def version_state(conn: sqlite3.Connection, region: str) -> str:
    """The stored outcome versions an update builds on (their count and
    latest computation per table): a plan made on one state is never
    written over another (review §5)."""
    h = hashlib.sha1()
    for table in ("mail_reconciliation", "post_outcome", "dj_outcome"):
        try:
            h.update(repr(conn.execute(f"SELECT COUNT(*), MAX(computed_at), SUM(version) FROM"
                                       f" {table} WHERE region=?", (region,)).fetchone())
                     .encode())
        except sqlite3.OperationalError:
            h.update(b"-")
    return h.hexdigest()[:16]


def guard(conn: sqlite3.Connection, region: str) -> str:
    """Everything a plan reads: posts, mails, the journal fields used and
    the stored version state. addonjob compares it inside the write lock."""
    posts, mails = load(conn, region)
    return inputs_hash(posts, mails, journal_hash(conn, region)) + ":" + version_state(conn,
                                                                                         region)


def inputs_hash(posts: list[Post], mails: list[Mail], journal: str = "") -> str:
    h = hashlib.sha1()
    for p in sorted(posts, key=lambda p: p.key):
        h.update(repr((p.key, p.suffix, p.duration_h, p.deposit, p.client_id,
                       p.decision_id, p.market, p.realm)).encode())
    for m in sorted(mails, key=lambda m: m.key):
        h.update(repr((m.key, m.received_at, m.outcome, m.item_id, m.suffix, m.quantity,
                       m.unit_price, m.gross, m.cut, m.api_id, m.realm, m.house_label,
                       m.imported_at, m.deposit)).encode())
    h.update(journal.encode())
    h.update(json.dumps(PARAMS, sort_keys=True).encode())
    return h.hexdigest()[:16]


# -- versions (append-only) --------------------------------------------------------------
POST_FIELDS = ("sold_qty", "expired_qty", "cancelled_qty", "pending_qty", "unresolved_qty",
               "gross", "cut", "deposit", "deposit_lost", "deposit_returned",
               "deposit_unresolved", "deposit_basis", "expiry_kind", "evidence",
               "pair_method", "links", "evidence_vintage", "late_imported_qty",
               "evidence_available_at", "state")
MAIL_FIELDS = ("match", "basis", "candidates", "units", "reason")


def _latest(conn, sql: str, args) -> dict:
    out: dict = {}
    cur = conn.execute(sql, args)
    names = [d[0] for d in cur.description]
    for row in cur:
        r = dict(zip(names, row))
        out[r.pop("_k")] = r
    return out


def _reason(old: dict | None, code_version: str, new: dict | None = None,
            fields=()) -> str:
    if old is None:
        return "first"
    if old.get("code_version") != code_version:
        return "pairing_fix"
    if new is not None and all(old.get(f) == new.get(f) for f in fields if f != "state"):
        return "matured"            # the same figures, a later state
    return "late_evidence"


def _keep(prev: dict | None, new: dict, fields, code_version: str) -> str | None:
    """Why no new version is written: 'same' (nothing changed) or 'frozen'
    (a version computed mature or frozen, past its freeze point, same code).
    A provisional version is never frozen (review P0-43)."""
    if prev is None:
        return None
    same_code = prev.get("code_version") == code_version
    if not same_code:
        return None
    if all(prev.get(f) == new.get(f) for f in fields):
        return "same"
    if prev.get("state") == "frozen":
        return "frozen"
    if new.get("state") == "frozen" and prev.get("state") == "mature":
        if all(prev.get(f) == new.get(f) for f in fields if f != "state"):
            return None             # the same mature figures, written once more as frozen
        return "frozen"
    return None


@dataclass
class Plan:
    """What update() writes, computed from reads only (the write lock is
    taken only to write it, review: import duration)."""
    region: str
    now: int
    code_version: str
    digest: str
    guard: str
    mail_rows: list
    post_rows: list
    decision_rows: list
    counts: dict
    summary: dict


def plan(conn: sqlite3.Connection, region: str, now: int | None = None,
         code_version: str = ENGINE) -> Plan:
    """Reads and reconciles; nothing is written."""
    now = int(now if now is not None else time.time())
    posts, mails = load(conn, region)
    jh = journal_hash(conn, region)
    digest = inputs_hash(posts, mails, jh)
    state = digest + ":" + version_state(conn, region)
    final = reconcile(posts, mails)
    counts = {"mail_versions": 0, "post_versions": 0, "decision_versions": 0, "frozen": 0}
    old = _latest(conn, "SELECT character || '|' || mail_key AS _k, version, match, basis,"
                  " candidates, units, reason, code_version FROM mail_reconciliation m WHERE"
                  " region=? AND version = (SELECT MAX(version) FROM mail_reconciliation x"
                  " WHERE x.region = m.region AND x.character = m.character AND x.mail_key ="
                  " m.mail_key)", (region,))
    mail_of = {m.key: m for m in mails}
    mail_rows = []
    for mk, mt in sorted(final.matches.items()):
        new = {"match": mt.match, "basis": mt.basis, "candidates": ",".join(mt.candidates),
               "units": mt.units, "reason": mt.reason}
        prev = old.get(mk)
        if prev is not None and all(prev[f] == new[f] for f in MAIL_FIELDS) \
                and prev["code_version"] == code_version:
            continue
        m = mail_of[mk]
        mail_rows.append((region, m.character, mk.split("|", 1)[1],
                          (prev["version"] + 1) if prev else 1, *[new[f] for f in MAIL_FIELDS],
                          _reason(prev, code_version), now, code_version))
    old = _latest(conn, "SELECT post_key || '#' || horizon_h AS _k, * FROM post_outcome o"
                  " WHERE region=? AND version = (SELECT MAX(version) FROM post_outcome x WHERE"
                  " x.region = o.region AND x.post_key = o.post_key AND x.horizon_h ="
                  " o.horizon_h)", (region,))
    post_of = {p.key: p for p in posts}
    post_rows = []
    by_decision: dict = defaultdict(list)
    for h in HORIZONS:
        for pk, o in sorted(outcomes_at(posts, mails, h, now).items()):
            p = post_of[pk]
            o["state"] = state_of(o["cutoff"], now)
            prev = old.get(f"{pk}#{h}")
            keep = _keep(prev, o, POST_FIELDS, code_version)
            if keep == "frozen":
                counts["frozen"] += 1
            version = 1 if prev is None else prev["version"] + (0 if keep else 1)
            if p.decision_id:
                # the post version this decision outcome is derived from (the one kept)
                by_decision[(p.decision_id, h)].append(
                    (prev if keep == "frozen" else o, p, version))
            if keep:
                continue
            post_rows.append((region, pk, h, version, p.character, p.posted_at, p.item_id,
                              p.suffix, p.quantity, p.unit_price, p.decision_id,
                              *[o[f] for f in POST_FIELDS], o["as_of"], o["cutoff"],
                              RECONSTRUCTION, _reason(prev, code_version, o, POST_FIELDS), now,
                              code_version,
                              POLICY_VERSION, digest))
    decision_rows, frozen = _decision_rows(conn, region, now, code_version, by_decision, digest)
    counts["frozen"] += frozen
    counts["mail_versions"] = len(mail_rows)
    counts["post_versions"] = len(post_rows)
    counts["decision_versions"] = len(decision_rows)
    totals = {k: 0 for k in MATCHES}
    for mt in final.matches.values():
        totals[mt.match] += 1
    summary = {**counts, "matches": totals, "journal_hash": jh, "params": PARAMS,
               "posts": len(posts), "mails": len(mails),
               "conservation": conservation(final, posts, mails)}
    return Plan(region, now, code_version, digest, state, mail_rows, post_rows, decision_rows,
                counts, summary)


def write(conn: sqlite3.Connection, pl: Plan) -> dict:
    """Appends the plan's versions and its run manifest. The caller holds
    the write transaction."""
    conn.executemany("INSERT INTO mail_reconciliation (region, character, mail_key, version,"
                     " match, basis, candidates, units, reason, change, computed_at,"
                     " code_version) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", pl.mail_rows)
    conn.executemany(
        "INSERT INTO post_outcome (region, post_key, horizon_h, version, character, posted_at,"
        " item_id, suffix, quantity, unit_price, decision_id, " + ", ".join(POST_FIELDS) +
        ", as_of, cutoff, reconstruction, reason, computed_at, code_version, policy_version,"
        " inputs_hash) VALUES (" + ",".join("?" * (11 + len(POST_FIELDS) + 8)) + ")",
        pl.post_rows)
    conn.executemany(
        "INSERT INTO dj_outcome (region, decision_id, horizon_h, version, " +
        ", ".join(DJ_FIELDS) + ", reason, computed_at, code_version, policy_version,"
        " inputs_hash) VALUES (" + ",".join("?" * (4 + len(DJ_FIELDS) + 5)) + ")",
        pl.decision_rows)
    conn.execute("INSERT OR REPLACE INTO outcome_runs (region, run_at, code_version,"
                 " policy_version, inputs_hash, posts, mails, summary) VALUES (?,?,?,?,?,?,?,?)",
                 (pl.region, pl.now, pl.code_version, POLICY_VERSION, pl.digest,
                  pl.summary["posts"], pl.summary["mails"],
                  json.dumps(pl.summary, sort_keys=True)))
    return pl.counts


def update(conn: sqlite3.Connection, region: str, now: int | None = None,
           code_version: str = ENGINE) -> dict:
    """Reconciles every post and mail of the region and appends the versions
    that changed: mail_reconciliation, post_outcome (HORIZONS) and dj_outcome
    for the journal's decisions. The caller holds the write transaction.
    Returns the counts of new versions."""
    return write(conn, plan(conn, region, now, code_version))


DJ_FIELDS = ("sold_qty", "gross", "cut", "deposit_lost", "vendor_gold", "de_value", "held_qty",
             "evidence", "pair_method", "expired_qty", "cancelled_qty", "pending_qty",
             "unresolved_qty", "deposit_returned", "links", "validation", "state", "cutoff",
             "exec_status_at")
UNVALIDATED = ("VENDOR", "DISENCHANT")     # PR 8: until in-game J-12..J-16 pass


def decision_outcome(action: str, exec_status: str | None, aq: int | None, ap: int | None,
                     units: int | None, post: dict | None, conflict: str | None = None,
                     posts_named: int = 1, continuity: str | None = None) -> dict:
    """The outcome of one journal decision (append-only dj_outcome).
    exec_status is the status AT the outcome's cutoff. A decision with
    contradicted evidence (PR 8 rules, decisionjournal.decision_conflicts) or
    named by several posts has no outcome values: evidence 'conflict'. A post
    (POST / OVERRIDE) takes its post's outcome; a VENDOR sale has gold only
    when its execution was confirmed by the cutoff (reversed: 0); a
    DISENCHANT never has a realized value (materials are not sold); VENDOR
    and DISENCHANT stay 'operationally_unvalidated'; WAIT / NONE are an
    inferred holding (units seen, not proof of the same units held
    throughout); UNRESOLVED is unknown."""
    o = dict.fromkeys(DJ_FIELDS)
    o["exec_status_at"] = exec_status
    if action in UNVALIDATED:
        o["validation"] = "operationally_unvalidated"
    if conflict:
        o.update(evidence="conflict", pair_method=conflict)
        return o
    if action in ("POST", "OVERRIDE"):
        if posts_named > 1:
            o.update(evidence="conflict", pair_method="several_posts")
        elif post is None:
            o.update(evidence="unknown", pair_method=ENGINE + ":no_post")
        else:
            o.update({k: post.get(k) for k in DJ_FIELDS if k in post and k not in (
                "validation", "state", "cutoff", "exec_status_at")})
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
                 pair_method="spellcast:no_realized_value")
        return o
    if action in ("WAIT", "NONE"):
        if continuity == "interrupted":
            o.update(evidence="unknown", pair_method="interrupted")
        else:
            o.update(held_qty=units, evidence="inferred", pair_method="held")
        return o
    o.update(evidence="unknown", pair_method="unresolved")
    return o


def _decision_rows(conn, region, now, code_version, by_decision, digest) -> tuple[list, int]:
    from . import decisionjournal
    try:
        decisions = conn.execute(
            "SELECT decision_id, action, action_qty, action_price, opp_units, at, link_method,"
            " continuity FROM dj_decision WHERE region=?", (region,)).fetchall()
    except sqlite3.OperationalError:
        return [], 0
    conflicts = decisionjournal.decision_conflicts(conn, region)
    old = _latest(conn, "SELECT decision_id || '#' || horizon_h AS _k, * FROM dj_outcome o"
                  " WHERE region=? AND version = (SELECT MAX(version) FROM dj_outcome x WHERE"
                  " x.region = o.region AND x.decision_id = o.decision_id AND x.horizon_h ="
                  " o.horizon_h)", (region,))
    rows = []
    frozen = 0
    for did, action, aq, ap, units, at, link, continuity in sorted(decisions):
        for h in HORIZONS:
            cutoff = at + h * 3600
            status, _aid = decisionjournal.exec_status(conn, region, did, until=min(cutoff, now))
            found = by_decision.get((did, h), []) if action in ("POST", "OVERRIDE") else []
            conflict = conflicts.get(did)
            if conflict is None and action in ("POST", "OVERRIDE") and link == "ambiguous":
                conflict = "ambiguous_link"
            post = found[0][0] if len(found) == 1 else None
            o = decision_outcome(action, status, aq, ap, units, post, conflict,
                                 posts_named=len(found), continuity=continuity)
            if len(found) == 1:
                o["links"] = f"post={found[0][1].key}#v{found[0][2]}"
            elif len(found) > 1:
                o["links"] = ",".join(sorted(f"post={f[1].key}#v{f[2]}" for f in found))
            o["cutoff"] = cutoff
            o["state"] = state_of(cutoff, now)
            prev = old.get(f"{did}#{h}")
            keep = _keep(prev, o, DJ_FIELDS, code_version)
            if keep == "frozen":
                frozen += 1
            if keep:
                continue
            rows.append((region, did, h, (prev["version"] + 1) if prev else 1,
                         *[o.get(f) for f in DJ_FIELDS], _reason(prev, code_version, o, DJ_FIELDS),
                         now,
                         code_version, POLICY_VERSION, digest))
    return rows, frozen


def latest_post_outcomes(conn: sqlite3.Connection, region: str, horizon_h: int) -> list[dict]:
    cur = conn.execute(
        "SELECT * FROM post_outcome o WHERE region=? AND horizon_h=? AND version = (SELECT"
        " MAX(version) FROM post_outcome x WHERE x.region = o.region AND x.post_key ="
        " o.post_key AND x.horizon_h = o.horizon_h)", (region, horizon_h))
    names = [d[0] for d in cur.description]
    return [dict(zip(names, r)) for r in cur]


def clean_outcomes(conn: sqlite3.Connection, region: str, horizon_h: int) -> dict:
    """The latest outcomes at one horizon that a validation dataset may use
    (review §5). Frozen rows stay as written (immutable), but a conflict
    found after they were written excludes them here: a decision that is
    conflicted now (decisionjournal.decision_conflicts) or whose stored
    outcome says 'conflict', and a post whose decision is conflicted now."""
    from . import decisionjournal
    conflicts = decisionjournal.decision_conflicts(conn, region)
    posts, _mails = load(conn, region)
    decision_of = {p.key: p.decision_id for p in posts}
    excluded: dict = defaultdict(int)
    clean_posts = []
    for r in latest_post_outcomes(conn, region, horizon_h):
        if decision_of.get(r["post_key"]) in conflicts:
            excluded["post_of_a_conflicted_decision" + (
                "_frozen" if r.get("state") == "frozen" else "")] += 1
        else:
            clean_posts.append(r)
    clean_decisions = []
    try:
        cur = conn.execute(
            "SELECT * FROM dj_outcome o WHERE region=? AND horizon_h=? AND version = (SELECT"
            " MAX(version) FROM dj_outcome x WHERE x.region = o.region AND x.decision_id ="
            " o.decision_id AND x.horizon_h = o.horizon_h)", (region, horizon_h))
        names = [d[0] for d in cur.description]
        rows = [dict(zip(names, r)) for r in cur]
    except sqlite3.OperationalError:
        rows = []
    for r in rows:
        if r.get("evidence") == "conflict":
            excluded["decision_outcome_conflict"] += 1
        elif r["decision_id"] in conflicts:
            excluded["decision_conflicted_later" + (
                "_frozen" if r.get("state") == "frozen" else "")] += 1
        else:
            clean_decisions.append(r)
    return {"posts": clean_posts, "decisions": clean_decisions,
            "excluded": dict(sorted(excluded.items()))}


def horizon_overlap(conn: sqlite3.Connection, region: str, horizon_h: int) -> dict:
    """Mails that the latest per-post outcomes at one horizon give to more
    than one post (each post at its own cutoff, review P0-42): why those
    outcomes are never summed for money."""
    seen: dict = defaultdict(set)
    for r in latest_post_outcomes(conn, region, horizon_h):
        for part in (r.get("links") or "").split(";"):
            if part:
                seen[part.split("=", 1)[0]].add(r["post_key"])
    multi = {k: sorted(v) for k, v in seen.items() if len(v) > 1}
    return {"mails_linked": len(seen), "mails_on_several_posts": len(multi),
            "examples": dict(sorted(multi.items())[:5])}


# -- posts and the API's auctions (independent of the mails) -----------------------------
API_FIRST_SEEN_S = (-600, 2 * 3600)    # the API sees a new auction within this of the post


def _name_realm(character: str | None, realm: str | None) -> tuple[str, str]:
    name, _, rest = (character or "").strip().partition("-")
    return name.strip().lower(), _realm(realm) or _realm(rest)


def api_houses(conn: sqlite3.Connection, region: str) -> list[tuple]:
    """(name, realm, house id, house label) seen in the character's mails."""
    out = []
    try:
        for c, realm, h, label in conn.execute(
                "SELECT DISTINCT character, realm, house_id, house_label FROM my_auction_results"
                " WHERE region=? AND house_id IS NOT NULL", (region,)):
            out.append((*_name_realm(c, realm), h, label))
    except sqlite3.OperationalError:
        pass
    return out


def api_links(conn: sqlite3.Connection, region: str, posts: list[Post],
              houses: list[tuple] | None = None) -> dict:
    """post key -> (class, API identity or None, API outcome or None,
    candidate identities). An API identity is (house id, auction id): the
    same auction id can exist in several houses (review P0-50). A post is linked to an API auction (auctions,
    the downloaded history) on the API's own observation only: same house,
    item, suffix, starting quantity, unit price, first seen within
    API_FIRST_SEEN_S of the post. The house is one where the character's
    mails were seen, on the post's market (faction) and realm (review
    P0-48); a post of an unknown character or house stays 'no_house'.
    Uniqueness is judged over every post given (pass the whole eligible
    universe, not only the sample): 'unique' = one candidate auction that no
    other post lists among its candidates; several, or one another post also
    lists = 'ambiguous'; none = 'none'. A heuristic link, never confirmed
    identity (ids are not one namespace)."""
    if houses is None:
        houses = api_houses(conn, region)
    want: dict = {}
    for p in posts:
        name, realm = _name_realm(p.character, p.realm)
        hs = sorted({h for n, r, h, label in houses
                     if name and n == name and (not realm or not r or r == realm)
                     and _house_ok(p.market, label)})
        if not hs:
            want[p.key] = None
            continue
        found = []
        for h in hs:
            found += conn.execute(
                "SELECT house_id, auction_id, outcome FROM auctions WHERE region=? AND"
                " house_id=? AND"
                " item_id=? AND first_seen BETWEEN ? AND ? AND start_quantity=? AND"
                " unit_price=? AND COALESCE(suffix, '')=?",
                (region, h, p.item_id, p.posted_at + API_FIRST_SEEN_S[0],
                 p.posted_at + API_FIRST_SEEN_S[1], p.quantity, p.unit_price,
                 p.suffix or "")).fetchall()
        want[p.key] = tuple(sorted(set(found)))
    listed: dict = defaultdict(int)
    for cands in want.values():
        for h, aid, _o in cands or ():
            listed[(h, aid)] += 1
    out: dict = {}
    for k, cands in want.items():
        ids = tuple((h, a) for h, a, _o in cands or ())
        if cands is None:
            out[k] = ("no_house", None, None, ())
        elif not cands:
            out[k] = ("none", None, None, ())
        elif len(cands) > 1 or listed[ids[0]] > 1:
            out[k] = ("ambiguous", None, None, ids)
        else:
            out[k] = ("unique", ids[0], cands[0][2], ids)
    return out


# -- the old pairings, compared ----------------------------------------------------------
def legacy_links(posts: list[Post], mails: list[Mail]) -> tuple[dict, dict]:
    """The two old pairings (ownresults.pair_cases = A, sellresults.pair = B)
    run on these posts and mails, as {post key: [(mail key, units)]} each
    (PR 10C reuses them on frozen inputs)."""
    from . import ownresults, sellresults

    # old A: one mail per post, same quantity, no suffix
    idx = {i: m for i, m in enumerate(sorted(mails, key=lambda m: m.key))}
    a_mails = [(i, m.character, m.received_at, m.outcome, m.item_id, m.quantity,
                m.unit_price, m.api_id) for i, m in idx.items() if m.item_id is not None]
    a_posts = sorted(posts, key=lambda p: (p.posted_at, p.key))
    a_links: dict = {}
    # one tuple object per post: identical posts stay distinct (review P0-60:
    # matching the tuple back by its values put both mails on the first one)
    tuples = [(p.character, p.posted_at, p.item_id, p.suffix, p.quantity, p.unit_price,
               p.duration_h, p.client_id) for p in a_posts]
    post_of_tuple = {id(t): p for t, p in zip(tuples, a_posts)}
    for post, pick in ownresults.pair_cases(tuples, a_mails):
        p = post_of_tuple[id(post)]
        m = idx[pick[0]]
        a_links.setdefault(p.key, []).append((m.key, p.quantity))
    # old B: units first in first out, per character and item
    b_links: dict = defaultdict(list)
    groups: dict = {}
    for p in posts:
        d = {"key": p.key, "posted_at": p.posted_at, "quantity": p.quantity,
             "unit_price": p.unit_price, "duration_h": p.duration_h,
             "auction_id": p.client_id}
        groups.setdefault((p.character.lower(), p.item_id), ([], []))[0].append(d)
    for m in mails:
        k = (m.character.lower(), m.item_id)
        if k in groups and m.item_id is not None:
            groups[k][1].append({"key": m.key, "received_at": m.received_at,
                                 "outcome": m.outcome, "quantity": m.quantity,
                                 "unit_price": m.unit_price, "gross": m.gross, "cut": m.cut,
                                 "auction_id": m.api_id})
    for ps, ms in groups.values():
        links: list = []
        sellresults.pair(ps, ms, links)
        for pd, md, take in links:
            b_links[pd["key"]].append((md["key"], take))
    return a_links, dict(b_links)


def compare_legacy(posts: list[Post], mails: list[Mail]) -> dict:
    """Runs the two old pairings (ownresults.pair_cases, sellresults.pair) and
    this engine on the same posts and mails and explains every difference of
    a post's outcome (units sold / come back) by the rule behind it."""
    new = reconcile(posts, mails)
    new_by_post = new.by_post()
    mail_of = {m.key: m for m in mails}
    post_of = {p.key: p for p in posts}
    a_links, b_links = legacy_links(posts, mails)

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
