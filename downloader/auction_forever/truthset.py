"""PR 10C: duplicates and truth-set reconciliation (docs/audit/22). Offline.

Roadmap step 2 of docs/audit/04 §8.1 (A5-04, A2-23, A2-24, A2-28, A3-28). Own
posts paired with their mails are the yardstick (L1) of every later step, so
before any consumer is moved to the unified engine (outcomes.reconcile, PR 9)
this module measures, on one frozen copy of a backup:

* every consumer of a post <-> mail pairing or of the mail rows themselves
  (CONSUMERS), and what each one reads;
* duplicate representations: mails read twice or identical mails, posts
  sharing a key, a client id or a burst of identical listings, legacy ids
  (A5-04 history), the API sales the calibration adds on top of the posts
  (`ownresults.cases` source "api") that belong to a post of yours;
* the three pairings (A = ownresults.pair_cases, calibration; B =
  sellresults.pair, Selling results; U = the unified engine) on identical
  inputs: per post units sold / come back, conservation of mail and post
  units, attributed proceeds, every difference with its reason
  (outcomes.compare_legacy) and its segment (gear / commodity, suffix,
  partial, repeated listing);
* descriptive effects of the choice of pairing on sell-through, sample sizes
  and proceeds (no test, no recalibration);
* a reproducible truth set (one row per post, one per mail) with explicit
  evidence grades, and its SHA-256;
* idempotent re-import of the stored posts and mails;
* optionally, in an isolated scenario on the same throwaway copy after
  everything else, what the A2-01 historical repair (lifecycle.repair) would
  change in the evidence that links mails and posts to API auctions.

Nothing in the app changes: no consumer is moved, no setting is added; the
module only reads a copy (correctionimpact.make_copy / migrate_copy) that it
deletes afterwards. Mail and post ids are not one namespace
(outcomes.ID_NAMESPACES_EQUIVALENT): no pairing is called confirmed.

    python -m auction_forever.truthset <backup folder> <stamp> <work> <out>
        [--a201-scenario]
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import shutil
import sys
import time
from collections import defaultdict
from pathlib import Path

from . import correctionimpact as ci
from . import outcomes as oc

TRUTHSET_VERSION = 1
REGION = "eu"
REPEAT_S = 3600            # identical listings (group, units, price) this close: a burst
PAIRINGS = ("a", "b", "u")
GRADES = ("confirmed", "heuristic_complete", "heuristic_partial", "ambiguous", "unresolved")

# Every consumer of a post <-> mail pairing or of the mail rows (inventory,
# docs/audit/22 §2). pairing: A / B / U (above), F = flips (purchases to mails,
# FIFO), none = mail rows counted directly. suffix: whether it tells suffix
# variants of one item apart (A2-23).
CONSUMERS = (
    {"name": "calibration_cases", "code": "ownresults.cases", "pairing": "A",
     "feeds": "own calibration of the sale chances (own_* offsets), promise checks",
     "suffix": "no (pairing by character, item, quantity)",
     "extra": "adds API-seen sales of yours not used by a post (source 'api')"},
    {"name": "fill_table", "code": "filltable (ownresults.cases)", "pairing": "A",
     "feeds": "fill table", "suffix": "no", "extra": "as calibration_cases"},
    {"name": "rules_ab", "code": "rulesab (ownresults.cases)", "pairing": "A",
     "feeds": "A/B rule comparison", "suffix": "no", "extra": "as calibration_cases"},
    {"name": "selling_results", "code": "sellresults.pair (page, by-mode summary)",
     "pairing": "B", "feeds": "My auctions > Selling results", "suffix": "no",
     "extra": "units first in first out per character and item, 48 h"},
    {"name": "pit_backtest", "code": "pitbacktest (sellresults.pair)", "pairing": "B",
     "feeds": "PR 7A backtest L1 labels", "suffix": "no", "extra": ""},
    {"name": "unified_outcomes", "code": "outcomes.reconcile", "pairing": "U",
     "feeds": "dj_outcome versions, accounting (PR 9), validation dataset (PR 10A)",
     "suffix": "yes", "extra": "exact / unique / ambiguous / unknown, never forced"},
    {"name": "flip_results", "code": "flipresults", "pairing": "F",
     "feeds": "Opportunities > My flips", "suffix": "via the mail's API auction only",
     "extra": "purchases followed FIFO with the mails of the item"},
    {"name": "my_auctions_totals", "code": "myauctions (_summary, by item)", "pairing": "none",
     "feeds": "My auctions totals, sell-through by item", "suffix": "no", "extra": ""},
    {"name": "unsold_streaks", "code": "selltiming.unsold_counts", "pairing": "none",
     "feeds": "unsold in a row, sell now / wait", "suffix": "no", "extra": ""},
    {"name": "gear_own_results", "code": "gearprice.own_results", "pairing": "none",
     "feeds": "gear post-or-not", "suffix": "yes", "extra": ""},
    {"name": "portfolio", "code": "portfolio (sales, days)", "pairing": "none",
     "feeds": "Gold / portfolio pages", "suffix": "no", "extra": ""},
    {"name": "item_detail", "code": "analysis (deposits, results list)", "pairing": "none",
     "feeds": "item detail, deposit estimate", "suffix": "no", "extra": ""},
)


# -- units per post under each pairing --------------------------------------------------
def u_links(rec: oc.Reconciliation) -> dict:
    out: dict = defaultdict(list)
    for pk, mk, units, _m, _b in rec.links:
        out[pk].append((mk, units))
    return dict(out)


def post_units(links: dict, mail_of: dict) -> dict:
    """{post key: (units sold, units come back)}."""
    out = {}
    for pk, ls in links.items():
        sold = sum(u for mk, u in ls if mail_of[mk].outcome == "sold")
        out[pk] = (sold, sum(u for mk, u in ls) - sold)
    return out


def conservation_of(links: dict, posts: list, mails: list) -> dict:
    """Mail and post units under one pairing: a mail on several posts, a
    mail giving more units than it has, a post given more than it listed.
    Any of these duplicates evidence."""
    qty = {p.key: p.quantity for p in posts}
    mq = {m.key: m.quantity or 0 for m in mails}
    per_mail: dict = defaultdict(int)
    per_post: dict = defaultdict(int)
    posts_of: dict = defaultdict(set)
    for pk, ls in links.items():
        for mk, u in ls:
            per_mail[mk] += u
            per_post[pk] += u
            posts_of[mk].add(pk)
    v = {"mail_on_several_posts": sum(1 for s in posts_of.values() if len(s) > 1),
         "mail_gives_more_than_it_has": sum(1 for k, u in per_mail.items() if u > mq[k]),
         "mail_gives_other_than_its_units": sum(1 for k, u in per_mail.items() if u != mq[k]),
         "post_above_its_quantity": sum(1 for k, u in per_post.items() if u > qty.get(k, 0))}
    return {"mails_used": len(per_mail), "mail_units_used": sum(per_mail.values()),
            "mail_units": sum(mq.values()), "violations": v,
            "duplicating": v["mail_on_several_posts"] + v["mail_gives_more_than_it_has"]
            + v["post_above_its_quantity"]}


def proceeds(links: dict, mails: list) -> dict:
    """Gross of the sale mails given to posts (a mail's gross split by its
    units), against the gross of all sale mails: more than 100 % of a mail
    would be a duplicated economic outcome."""
    mail_of = {m.key: m for m in mails}
    given: dict = defaultdict(float)
    for ls in links.values():
        for mk, u in ls:
            m = mail_of[mk]
            if m.outcome == "sold" and m.gross and m.quantity:
                given[mk] += m.gross * u / m.quantity
    total = sum(m.gross or 0 for m in mails if m.outcome == "sold")
    over = sum(1 for mk, g in given.items() if g > (mail_of[mk].gross or 0) + 1e-6)
    return {"sale_gross_all": total, "sale_gross_attributed": round(sum(given.values())),
            "share": round(sum(given.values()) / total, 4) if total else None,
            "mails_attributed_above_their_gross": over}


# -- segments ------------------------------------------------------------------------------
FLAGS = ("suffix", "partial", "split", "repeated")


def segments(posts: list, gear: set, commodity: dict, u_units: dict,
             u_mails: dict | None = None) -> dict:
    """{post key: {gear, commodity, suffix, partial, split, repeated}}:
    partial = some units sold, not all (unified engine); split = its units
    came in several mails or in a mail of another size; repeated = another
    post of the same group, units and price within REPEAT_S."""
    by: dict = defaultdict(list)
    for p in posts:
        by[(p.group, p.quantity, p.unit_price)].append(p.posted_at)
    out = {}
    for p in posts:
        times = by[(p.group, p.quantity, p.unit_price)]
        sold, back = u_units.get(p.key, (0, 0))
        out[p.key] = {
            "gear": int(bool(p.suffix) or p.item_id in gear),
            "commodity": commodity.get(p.key),
            "suffix": int(bool(p.suffix)),
            "partial": int(0 < sold < p.quantity),
            "split": int(len((u_mails or {}).get(p.key, [])) > 1 or any(
                u != p.quantity for _mk, u in (u_mails or {}).get(p.key, []))),
            "repeated": int(sum(1 for t in times if abs(t - p.posted_at) <= REPEAT_S) > 1)}
    return out


def segment_of(s: dict) -> str:
    return "gear" if s["gear"] else "commodity" if s["commodity"] == 1 else "other"


# -- duplicates ------------------------------------------------------------------------------
def mail_duplicates(conn, region: str, posts: list, mails: list,
                    rec: oc.Reconciliation) -> dict:
    """A2-28: reads of one mail stored twice vs repeated identical results.
    Mails of one character with the same identity (ingame.mail_identity:
    outcome, subject, bid, buyout, other player) within SAME_MAIL_SECONDS
    are one cluster. A cluster whose mails were each given to a post of
    their own (unified engine) is legitimate repetition;
    one whose mails all fit posts that can hold their units is absorbable
    (consistent with repeated sales, which post is not known); one with more
    units than the posts that fit is a possible duplicate; none fitting any
    post cannot be judged. Never decided by deletion."""
    from .ingame import SAME_MAIL_SECONDS, mail_identity, mail_key_fields, mail_taken
    skipped = conn.execute("SELECT COUNT(*) FROM my_mail_skipped WHERE region=?",
                           (region,)).fetchone()[0]
    groups: dict = defaultdict(list)
    no_key = 0
    plus = 0
    taken_stored = 0
    for m in mails:
        raw = m.key.partition("|")[2]
        f = mail_key_fields(raw)
        ident = mail_identity(f)
        if ident is None:
            no_key += 1
            continue
        if raw.endswith("+"):
            plus += 1
        if mail_taken(f):
            taken_stored += 1
        groups[(m.character.lower(), ident)].append((m.received_at, m.key))
    clusters = []
    for _k, ms in groups.items():
        ms.sort()
        cur = [ms[0]]
        for t, k in ms[1:]:
            if t - cur[-1][0] <= SAME_MAIL_SECONDS:
                cur.append((t, k))
            else:
                clusters.append(cur)
                cur = [(t, k)]
        clusters.append(cur)
    qty = {p.key: p.quantity for p in posts}
    mq = {m.key: m.quantity or 0 for m in mails}
    status: dict = defaultdict(int)
    flagged: dict = {}
    for c in clusters:
        if len(c) < 2:
            continue
        ms = [rec.matches.get(k) for _t, k in c]
        given = [m for m in ms if m and m.match in ("exact", "unique")]
        related = [m for m in ms if m and m.match != "unknown"]
        cands = {pk for m in related for pk in m.candidates}
        units = sum(mq[k] for _t, k in c)
        if len(given) == len(ms) and len({m.candidates[0] for m in given}) == len(given):
            s = "legitimate_repeat"          # each one given to a post of its own
        elif len(related) == len(ms) and sum(qty.get(k, 0) for k in cands) >= units:
            s = "absorbable_repeat"          # the posts that fit can hold them all
        elif related:
            s = "possible_duplicate"         # more units than the posts that fit
        else:
            s = "no_post_to_judge"           # no post fits any of them
        status[s] += 1
        for _t, k in c:
            flagged[k] = s
    repeated_identity = sum(1 for ms in groups.values() if len(ms) > 1)
    api_shared = conn.execute(
        "SELECT COUNT(*) FROM (SELECT house_id, auction_id FROM my_auction_results WHERE"
        " region=? AND auction_id IS NOT NULL GROUP BY 1, 2 HAVING COUNT(*) > 1)",
        (region,)).fetchone()[0]
    return {"stored": len(mails), "second_reads_kept_apart": skipped,
            "stored_taken_reads": taken_stored, "same_read_identical_marked": plus,
            "without_parsable_key": no_key,
            "identities_seen_more_than_once": repeated_identity,
            "clusters_within_same_mail_seconds": dict(sorted(status.items())),
            "mails_in_clusters": len(flagged), "api_id_on_several_mails": api_shared,
            "_flags": flagged}


def post_duplicates(conn, region: str, posts: list) -> dict:
    """Posts sharing the stored key (same second, item, units, price: several
    idents), a burst of identical listings, a client id on several posts,
    the id_match classes (A5-04: 'lifo' / 'legacy' ids were attached newest
    first) and the evidence kept apart as collisions."""
    five: dict = defaultdict(int)
    for p in posts:
        five[p.key.rsplit("|", 1)[0]] += 1
    ids: dict = defaultdict(int)
    for p in posts:
        if p.client_id:
            ids[(p.character.lower(), p.client_id)] += 1
    raw_ids: dict = defaultdict(int)
    matches: dict = defaultdict(int)
    for c, aid, how in conn.execute("SELECT character, auction_id, id_match FROM my_posts"
                                    " WHERE region=?", (region,)):
        matches[how or "none"] += 1
        if aid:
            raw_ids[(c.lower(), aid)] += 1
    coll = dict(conn.execute("SELECT COALESCE(reconciled, 0), COUNT(*) FROM"
                             " my_post_collisions WHERE region=? GROUP BY 1", (region,)))
    return {"posts": len(posts),
            "keys_with_several_posts": sum(1 for n in five.values() if n > 1),
            "posts_sharing_a_key": sum(n for n in five.values() if n > 1),
            "trusted_client_id_on_several_posts": sum(1 for n in ids.values() if n > 1),
            "any_client_id_on_several_posts": sum(1 for n in raw_ids.values() if n > 1),
            "id_match": dict(sorted(matches.items())),
            "collision_evidence_unresolved": coll.get(0, 0),
            "collision_evidence_made_posts": coll.get(1, 0)}


def api_cases(conn, region: str, mails: list, a_links: dict, rec: oc.Reconciliation) -> dict:
    """ownresults.cases adds, for calibration, every sale mail with an API
    auction that pairing A did not give to a post (source 'api': "posted
    without Price Broker"). Here: how many of them the unified engine gives
    to a Price Broker post (or keeps as a candidate), i.e. the same sale
    counted twice, once as a post case and once as an API case (A3-28)."""
    used = {mk for ls in a_links.values() for mk, _u in ls}
    joined = {f"{c}|{k}" for c, k in conn.execute(
        "SELECT r.character, r.mail_key FROM my_auction_results r JOIN auctions a ON"
        " a.region = r.region AND a.house_id = r.house_id AND a.auction_id = r.auction_id"
        " WHERE r.region=? AND r.outcome='sold'", (region,))}
    out: dict = defaultdict(int)
    for m in mails:
        if m.key not in joined or m.key in used:
            continue
        mt = rec.matches.get(m.key)
        out["api_cases"] += 1
        if mt and mt.match in ("exact", "unique"):
            out["of_a_post_given_by_unified"] += 1
        elif mt and mt.match == "ambiguous":
            out["of_a_post_ambiguous"] += 1
        else:
            out["no_post_found"] += 1
    return dict(sorted(out.items()))


# -- comparison and effects -------------------------------------------------------------------
def outcome_of(units: tuple | None, quantity: int) -> str:
    sold, back = units or (0, 0)
    if sold and sold + back >= quantity:
        return "sold" if sold == quantity else "partial_sold"
    if sold:
        return "partial_open"
    if back:
        return "not_sold"
    return "unresolved"


def effects(posts: list, units: dict, seg: dict, mails: list, links: dict) -> dict:
    """Descriptive, per pairing and segment: posts resolved (any unit given),
    sell-through = posts with a sale / posts resolved, units sold, and the
    proceeds given. No test, no recalibration (docs/audit/22 §5)."""
    out: dict = {}
    for name in PAIRINGS:
        per: dict = {}
        for s in ("all", "gear", "commodity", "other"):
            ps = [p for p in posts if s == "all" or segment_of(seg[p.key]) == s]
            got = [units[name].get(p.key) for p in ps]
            resolved = [g for g in got if g and sum(g)]
            sold = [g for g in resolved if g[0]]
            per[s] = {"posts": len(ps), "resolved": len(resolved), "with_sale": len(sold),
                      "sell_through": round(len(sold) / len(resolved), 4) if resolved else None,
                      "units_sold": sum(g[0] for g in resolved),
                      "units_back": sum(g[1] for g in resolved)}
        per["proceeds"] = proceeds(links[name], mails)
        out[name] = per
    return out


def differences(posts: list, units: dict, seg: dict, legacy: dict) -> dict:
    """Old vs unified per post, by segment, with compare_legacy's reasons."""
    why = {name: {d["post"]: d["why"] for d in legacy[name]["material_list"]} for name in ("a", "b")}
    out: dict = {}
    for name in ("a", "b"):
        by_seg: dict = defaultdict(lambda: defaultdict(int))
        by_flag: dict = defaultdict(int)
        by_reason_seg: dict = defaultdict(lambda: defaultdict(int))
        transitions: dict = defaultdict(int)
        for p in posts:
            o, n = units[name].get(p.key, (0, 0)), units["u"].get(p.key, (0, 0))
            if o == n:
                continue
            s = seg[p.key]
            for flag in FLAGS:
                if s[flag]:
                    by_flag[flag] += 1
            by_seg[segment_of(s)]["material"] += 1
            transitions[f"{outcome_of(o, p.quantity)}->{outcome_of(n, p.quantity)}"] += 1
            for w in why[name].get(p.key, ["unexplained"]):
                by_reason_seg[w][segment_of(s)] += 1
        out[name] = {"material": sum(transitions.values()),
                     "by_segment": {k: dict(v) for k, v in sorted(by_seg.items())},
                     "by_flag": {f: by_flag.get(f, 0) for f in FLAGS},
                     "posts_with_flag": {f: sum(1 for p in posts if seg[p.key][f])
                                         for f in FLAGS},
                     "transitions_old_to_unified": dict(sorted(transitions.items())),
                     "reasons_by_segment": {k: dict(v) for k, v in sorted(by_reason_seg.items())},
                     "unexplained": sum(by_reason_seg.get("unexplained", {}).values())}
    return out


def evidence_left_out(links: dict, rec: oc.Reconciliation, mails: list) -> dict:
    """Mails an old pairing used that the unified engine gives to no post,
    by the engine's class and reason: evidence the engine may lose (or
    pairings the old rule forced). Units included."""
    mq = {m.key: m.quantity or 0 for m in mails}
    out: dict = {}
    for name in ("a", "b"):
        used = {mk for ls in links[name].values() for mk, _u in ls}
        per: dict = defaultdict(lambda: [0, 0])
        for mk in used:
            mt = rec.matches.get(mk)
            if mt and mt.match in ("exact", "unique"):
                continue
            k = f"{mt.match}:{mt.reason}" if mt else "none"
            per[k][0] += 1
            per[k][1] += mq[mk]
        out[name] = {k: {"mails": v[0], "units": v[1]} for k, v in sorted(per.items())}
    given_u = {mk for ls in links["u"].values() for mk, _u in ls}
    for name in ("a", "b"):
        used = {mk for ls in links[name].values() for mk, _u in ls}
        out[f"u_given_not_used_by_{name}"] = len(given_u - used)
    return out


# -- the truth set ---------------------------------------------------------------------------
POST_COLUMNS = ("post_key", "character", "item_id", "suffix", "quantity", "unit_price",
                "duration_h", "segment", "suffix_variant", "repeated_listing", "grade",
                "u_sold", "u_back", "u_open", "u_ambiguous_mails", "a_sold", "a_back", "b_sold",
                "b_back", "a_agrees", "b_agrees", "id_match", "duplicate_mail_flag")
MAIL_COLUMNS = ("mail_key", "character", "received_at", "outcome", "item_id", "suffix",
                "quantity", "match", "basis", "reason", "candidates", "post_key",
                "a_post", "b_units", "duplicate_cluster")


def grade_of(p, links: list, ambiguous: int) -> str:
    """Evidence grade of a post in the unified engine (docs/audit/22 §4)."""
    if ambiguous:
        return "ambiguous"
    if not links:
        return "unresolved"
    if all(m == "exact" for _mk, _u, m, _b in links):
        given = sum(u for _mk, u, _m, _b in links)
        return "confirmed" if given == p.quantity else "heuristic_partial"
    given = sum(u for _mk, u, _m, _b in links)
    return "heuristic_complete" if given == p.quantity else "heuristic_partial"


def truth_rows(posts: list, mails: list, rec: oc.Reconciliation, units: dict, links: dict,
               seg: dict, id_match: dict, dup_flags: dict) -> tuple[list, list]:
    amb = rec.ambiguous_posts()
    by_post: dict = defaultdict(list)
    for pk, mk, u, m, b in rec.links:
        by_post[pk].append((mk, u, m, b))
    dup_posts: dict = {}
    for pk, ls in by_post.items():
        flags = sorted({dup_flags[mk] for mk, _u, _m, _b in ls if mk in dup_flags})
        if flags:
            dup_posts[pk] = ";".join(flags)
    prow = []
    for p in sorted(posts, key=lambda p: p.key):
        s = seg[p.key]
        u = units["u"].get(p.key, (0, 0))
        a = units["a"].get(p.key, (0, 0))
        b = units["b"].get(p.key, (0, 0))
        prow.append({"post_key": p.key, "character": p.character, "item_id": p.item_id,
                     "suffix": p.suffix, "quantity": p.quantity, "unit_price": p.unit_price,
                     "duration_h": p.duration_h, "segment": segment_of(s),
                     "suffix_variant": s["suffix"], "repeated_listing": s["repeated"],
                     "grade": grade_of(p, by_post.get(p.key, []), amb.get(p.key, 0)),
                     "u_sold": u[0], "u_back": u[1], "u_open": p.quantity - sum(u),
                     "u_ambiguous_mails": amb.get(p.key, 0), "a_sold": a[0], "a_back": a[1],
                     "b_sold": b[0], "b_back": b[1], "a_agrees": int(a == u),
                     "b_agrees": int(b == u), "id_match": id_match.get(p.key) or "",
                     "duplicate_mail_flag": dup_posts.get(p.key, "")})
    a_of = {mk: pk for pk, ls in links["a"].items() for mk, _u in ls}
    b_of: dict = defaultdict(int)
    for ls in links["b"].values():
        for mk, uu in ls:
            b_of[mk] += uu
    mrow = []
    for m in sorted(mails, key=lambda m: m.key):
        mt = rec.matches.get(m.key)
        mrow.append({"mail_key": m.key, "character": m.character, "received_at": m.received_at,
                     "outcome": m.outcome, "item_id": m.item_id, "suffix": m.suffix,
                     "quantity": m.quantity, "match": mt.match if mt else "",
                     "basis": (mt.basis or "") if mt else "",
                     "reason": (mt.reason or "") if mt else "",
                     "candidates": len(mt.candidates) if mt else 0,
                     "post_key": mt.candidates[0] if mt and mt.match in ("exact", "unique")
                     else "", "a_post": a_of.get(m.key, ""), "b_units": b_of.get(m.key, 0),
                     "duplicate_cluster": dup_flags.get(m.key, "")})
    return prow, mrow


def to_csv(rows: list, columns: tuple) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=columns, lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({k: "" if r[k] is None else r[k] for k in columns})
    return buf.getvalue()


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# -- idempotency -------------------------------------------------------------------------------
def _digest(conn, sql: str, args=()) -> str:
    h = hashlib.sha256()
    for r in conn.execute(sql, args):
        h.update(repr(tuple(r)).encode())
    return h.hexdigest()


def reimport(conn, region: str, now: int) -> dict:
    """Stores every stored post and mail again through the app's own import
    (ownresults.store_posts, ingame.import_mails): an idempotent import adds
    nothing and changes nothing. Writes to the copy only."""
    from . import ingame, ownresults
    from .scan_reader import MailResult
    tables = {t: f"SELECT * FROM {t} WHERE region=? ORDER BY 1, 2, 3, 4"
              for t in ("my_posts", "my_post_collisions", "my_auction_results",
                        "my_mail_skipped")}
    before = {t: _digest(conn, q, (region,)) for t, q in tables.items()}
    cols = [c.strip() for c in ownresults._POST_COLUMNS.split(",")]
    rows = conn.execute(f"SELECT {', '.join(cols)} FROM my_posts WHERE region=?",
                        (region,)).fetchall()
    from .dbtx import addon_tx
    with addon_tx(conn):
        new_posts = ownresults.store_posts(conn, [tuple(r) for r in rows], now)
    mails = [MailResult(mail_key=k, outcome=o, received_at=at, recorded_at=None,
                        region=region, realm=realm or "", character=c, player_faction="",
                        house=label or "", sender="", subject="", item_id=item,
                        item_name=name or "", item_link=None, quantity=q, money=net or 0,
                        bid=gross, deposit=dep, cut=cut, other_player=buyer)
             for k, o, at, realm, c, label, item, name, q, net, gross, dep, cut, buyer in
             conn.execute("SELECT mail_key, outcome, received_at, realm, character,"
                          " house_label, item_id, item_name, quantity, net, gross, deposit,"
                          " cut, buyer FROM my_auction_results WHERE region=?", (region,))]
    new_mails = ingame.import_mails(conn, mails, region, now)
    after = {t: _digest(conn, q, (region,)) for t, q in tables.items()}
    return {"posts_given": len(rows), "new_posts": new_posts, "mails_given": len(mails),
            "new_mails": new_mails,
            "tables_changed": sorted(t for t in tables if before[t] != after[t]),
            "ok": new_posts == 0 and new_mails == 0 and before == after}


# -- A2-01, isolated -------------------------------------------------------------------------
def _rematch(conn, region: str) -> dict:
    """Every sale mail matched again with an API auction from scratch, in
    time order (ingame._mail_auction), on the database as it is."""
    from .ingame import _mail_auction
    taken: set = set()
    out = {}
    for c, k, house, item, q, unit, at in conn.execute(
            "SELECT character, mail_key, house_id, item_id, quantity, unit_price, received_at"
            " FROM my_auction_results WHERE region=? AND outcome='sold' ORDER BY received_at,"
            " character, mail_key", (region,)):
        aid = _mail_auction(conn, region, house, item, q, unit, at, taken)
        if aid is not None:
            taken.add(aid)
        out[f"{c}|{k}"] = aid
    return out


def a201_scenario(conn, region: str, posts: list, mails: list, at: int) -> dict:
    """What the A2-01 historical repair would change in the API evidence of
    own results, on this throwaway copy only (it writes the repair), never
    in production and never as an activation. The unified pairing does not
    read API auctions (ids are not one namespace), so it cannot change;
    checked. The mail -> API auction matching reads ended_at, the API link
    of posts reads the auction's outcome: both may change."""
    from . import lifecycle
    from .history import write_tx
    before_rec = oc.reconcile(posts, mails)
    before_mail = _rematch(conn, region)
    before_links = oc.api_links(conn, region, posts)
    with write_tx(conn):
        rep = lifecycle.repair(conn, region, at)
    after_mail = _rematch(conn, region)
    after_links = oc.api_links(conn, region, posts)
    after_rec = oc.reconcile(posts, mails)
    stored = {m.key: m.api_id for m in mails if m.outcome == "sold"}
    changed_mail = [k for k in before_mail if before_mail[k] != after_mail[k]]
    link_class: dict = defaultdict(int)
    outcome_changes: dict = defaultdict(int)
    for k, b in before_links.items():
        a = after_links[k]
        if a[0] != b[0]:
            link_class[f"{b[0]}->{a[0]}"] += 1
        elif a[0] == "unique" and a[2] != b[2]:
            outcome_changes[f"{b[2]}->{a[2]}"] += 1
    return {"status": "isolated offline scenario on a throwaway copy; not an activation",
            "repair": {k: rep[k] for k in ("rows", "candidates", "evidence")},
            "unified_pairing_unchanged": before_rec.links == after_rec.links
            and {k: (v.match, v.candidates) for k, v in before_rec.matches.items()}
            == {k: (v.match, v.candidates) for k, v in after_rec.matches.items()},
            "sale_mails": len(before_mail),
            "rematch_vs_stored_before_repair": sum(1 for k, v in before_mail.items()
                                                   if v != stored.get(k)),
            "mail_api_auction_changed_by_repair": len(changed_mail),
            "mail_api_found_before_after": [sum(1 for v in before_mail.values() if v),
                                            sum(1 for v in after_mail.values() if v)],
            "post_api_link_class_changes": dict(sorted(link_class.items())),
            "post_api_outcome_changes_unique": dict(sorted(outcome_changes.items()))}


# -- everything ----------------------------------------------------------------------------
def compute(conn, region: str = REGION, now: int | None = None) -> dict:
    """Everything but the A2-01 scenario and the re-import, on an open copy."""
    from .validationbaseline import _gear_items
    posts, mails = oc.load(conn, region)
    rec = oc.reconcile(posts, mails)
    a_links, b_links = oc.legacy_links(posts, mails)
    links = {"a": a_links, "b": b_links, "u": u_links(rec)}
    mail_of = {m.key: m for m in mails}
    units = {k: post_units(v, mail_of) for k, v in links.items()}
    commodity: dict = {}
    id_match: dict = {}
    for c, at_, item, q, unit, idn, com, how in conn.execute(
            "SELECT character, posted_at, item_id, quantity, unit_price, ident, commodity,"
            " id_match FROM my_posts WHERE region=?", (region,)):
        k = oc.post_key(c, at_, item, q, unit, idn)
        commodity[k] = com
        id_match[k] = how
    seg = segments(posts, _gear_items(conn), commodity, units["u"], links["u"])
    legacy = oc.compare_legacy(posts, mails)
    md = mail_duplicates(conn, region, posts, mails, rec)
    flags = md.pop("_flags")
    prow, mrow = truth_rows(posts, mails, rec, units, links, seg, id_match, flags)
    pcsv, mcsv = to_csv(prow, POST_COLUMNS), to_csv(mrow, MAIL_COLUMNS)
    grades: dict = defaultdict(int)
    for r in prow:
        grades[r["grade"]] += 1
    matches: dict = defaultdict(int)
    for m in rec.matches.values():
        matches[f"{m.match}:{m.reason or m.basis}"] += 1
    sizes = {"posts": len(posts),
             "a_post_cases": len(a_links),
             "a_api_cases": api_cases(conn, region, mails, a_links, rec),
             "b_posts_with_units": sum(1 for v in b_links.values() if v),
             "u_posts_with_units": sum(1 for v in links["u"].values() if v),
             "u_mails_given": sum(1 for m in rec.matches.values()
                                  if m.match in ("exact", "unique"))}
    return {
        "version": TRUTHSET_VERSION, "region": region,
        "engine": oc.ENGINE, "id_namespaces_equivalent": oc.ID_NAMESPACES_EQUIVALENT,
        "inputs_hash": oc.inputs_hash(posts, mails),
        "consumers": list(CONSUMERS),
        "duplicates": {"mails": md, "posts": post_duplicates(conn, region, posts)},
        "conservation": {k: conservation_of(v, posts, mails) for k, v in links.items()},
        "unified_conservation": oc.conservation(rec, posts, mails),
        "mail_classes": dict(sorted(matches.items())),
        "grades": {g: grades.get(g, 0) for g in GRADES},
        "sample_sizes": sizes,
        "legacy_vs_unified": {k: {kk: vv for kk, vv in legacy[k].items() if kk != "material_list"}
                              for k in ("a", "b")},
        "differences": differences(posts, units, seg, legacy),
        "effects": effects(posts, units, seg, mails, links),
        "evidence_left_out_by_unified": evidence_left_out(links, rec, mails),
        "truth_set": {"posts_sha256": sha(pcsv), "mails_sha256": sha(mcsv),
                      "post_rows": len(prow), "mail_rows": len(mrow)},
        "_posts_csv": pcsv, "_mails_csv": mcsv}


class TruthSetError(Exception):
    pass


def run(folder: Path, stamp: str, work: Path, out: Path, a201: bool = False,
        keep_copy: bool = False) -> dict:
    folder, work, out = Path(folder), Path(work), Path(out)
    for x in (work, out):
        if ci._overlap(folder, x):
            raise TruthSetError(f"{x} may not overlap the backup folder")
    if out.exists() and any(out.iterdir()):
        raise TruthSetError(f"{out} is not empty: never written over")
    files = ci.source_files(folder, stamp)
    work.mkdir(parents=True, exist_ok=True)
    copy = work / f"truthset-{stamp}"
    if copy.exists():
        raise TruthSetError(f"{copy} exists: remove it first")
    copy.mkdir()
    (copy / ci.COPY_MARKER).write_text("truthset\n")
    try:
        history = ci.make_copy(folder, stamp, copy, files)
        ci.migrate_copy(history)
        conn = ci.connect_copy(history)
        try:
            now = int(conn.execute("SELECT MAX(taken_at) FROM snapshots").fetchone()[0] or 0)
            result = compute(conn, REGION, now)
            if a201:
                posts, mails = oc.load(conn, REGION)
                result["a201_isolated"] = a201_scenario(conn, REGION, posts, mails, now)
            result["reimport"] = reimport(conn, REGION, now)
        finally:
            conn.close()
    finally:
        if not keep_copy:
            shutil.rmtree(copy, ignore_errors=True)
    result["manifest"] = {"backup": stamp, "files": files, "computed_at": int(time.time()),
                          "code": ci.code_hash()}
    out.mkdir(parents=True, exist_ok=True)
    (out / "truth_posts.csv").write_text(result.pop("_posts_csv"), encoding="utf-8")
    (out / "truth_mails.csv").write_text(result.pop("_mails_csv"), encoding="utf-8")
    (out / "truthset.json").write_text(json.dumps(result, indent=1, sort_keys=True,
                                                  default=str), encoding="utf-8")
    return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m auction_forever.truthset")
    ap.add_argument("backups")
    ap.add_argument("stamp")
    ap.add_argument("work")
    ap.add_argument("out")
    ap.add_argument("--a201-scenario", action="store_true",
                    help="also run the isolated A2-01 scenario on the throwaway copy")
    a = ap.parse_args(argv)
    try:
        res = run(Path(a.backups), a.stamp, Path(a.work), Path(a.out), a.a201_scenario)
    except (TruthSetError, ci.ImpactError) as exc:
        print(json.dumps({"refused": str(exc)}))
        return 2
    print(json.dumps({"truth_set": res["truth_set"], "grades": res["grades"],
                      "reimport_ok": res["reimport"]["ok"]}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
