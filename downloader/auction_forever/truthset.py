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
    """Mail and post units under one pairing: a mail on several posts (a
    split allocation), a mail giving more units than it has, a post given
    more than it listed (these two duplicate evidence)."""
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
    # a mail split across posts is a genuine allocation when its units (and
    # so its money) are conserved (review P0-63): reported, not a duplicate
    return {"mails_used": len(per_mail), "mail_units_used": sum(per_mail.values()),
            "mail_units": sum(mq.values()), "violations": v,
            "split_allocations": v["mail_on_several_posts"],
            "duplicating": v["mail_gives_more_than_it_has"] + v["post_above_its_quantity"]}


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
CLUSTER_CLASSES = ("feasible", "feasible_with_reallocation", "infeasible", "unknown",
                   "no_post_to_judge")
SEARCH_LIMIT = 200_000         # allocation steps before a cluster is left 'unknown'


class _TooBig(Exception):
    pass


def _allocate(todo: list, capacity: dict) -> bool:
    """True when every (mail, units, candidate posts) can go WHOLE to one
    candidate with room (capacity is restored); raises _TooBig."""
    order = sorted(todo, key=lambda m: (len(m[2]), -m[1], m[0]))
    steps = [0]

    def go(i: int) -> bool:
        steps[0] += 1
        if steps[0] > SEARCH_LIMIT:
            raise _TooBig
        if i == len(order):
            return True
        _k, q, cands = order[i]
        for pk in cands:
            if capacity[pk] >= q:
                capacity[pk] -= q
                ok = go(i + 1)
                capacity[pk] += q
                if ok:
                    return True
        return False
    return go(0)


def _judge(clusters: list, posts: list, mails: list, rec: oc.Reconciliation) -> tuple:
    """Feasibility of each identical-mail cluster on individual capacities
    (review P0-62). A mail's candidates are the posts that fit its own
    evidence (outcomes.why_not, which keeps character, realm, house /
    market, item, suffix, price and window; room ignored). Clusters sharing
    a candidate post are judged together. 'feasible': every mail of the
    group goes whole to one candidate with the room left by the mails the
    unified engine gave elsewhere; 'feasible_with_reallocation': only when
    the other mails that fit those posts may move too; 'infeasible': not
    even then (more units than the posts can hold: a possible duplicate);
    'unknown': a mail fits no post while another does, or the search is too
    large; 'no_post_to_judge': no mail fits a post."""
    by_group: dict = defaultdict(list)
    for p in posts:
        by_group[p.group].append(p)
    mail_of = {m.key: m for m in mails}
    qty = {p.key: p.quantity for p in posts}

    def cands(k: str) -> tuple:
        m = mail_of[k]
        return tuple(sorted(p.key for p in by_group.get(m.group, [])
                            if oc.why_not(m, p) is None))
    given_to: dict = defaultdict(int)
    for pk, mk, u, _m, _b in rec.links:
        given_to[(pk, mk)] += u
    # clusters joined when they share a candidate post
    cc = [{k for _t, k in c} for c in clusters]
    cand_of = {k: cands(k) for ks in cc for k in ks}
    parent = list(range(len(cc)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    owner: dict = {}
    for i, ks in enumerate(cc):
        for k in ks:
            for pk in cand_of[k]:
                if pk in owner:
                    parent[find(i)] = find(owner[pk])
                else:
                    owner[pk] = i
    comps: dict = defaultdict(list)
    for i in range(len(cc)):
        comps[find(i)].append(i)
    verdict_of: dict = {}
    for members in comps.values():
        group = sorted(k for i in members for k in cc[i])
        v: dict
        cposts = sorted({pk for k in group for pk in cand_of[k]})
        with_post = [k for k in group if cand_of[k]]
        if not with_post:
            v = {"class": "no_post_to_judge"}
        elif len(with_post) < len(group):
            v = {"class": "unknown", "why": "a mail of the cluster fits no post"}
        else:
            # the room left by mails outside the group (fixed), then with every
            # other mail that fits these posts allowed to move as well
            others = sorted({mk for (pk, mk) in given_to if pk in cposts and mk not in group})
            fixed = {pk: qty[pk] - sum(u for (q, mk), u in given_to.items()
                                       if q == pk and mk not in group) for pk in cposts}
            todo = [(k, mail_of[k].quantity or 0, cand_of[k]) for k in group]
            try:
                if _allocate(todo, dict(fixed)):
                    v = {"class": "feasible"}
                else:
                    more = {mk: tuple(c for c in cands(mk)) for mk in others}
                    allp = sorted(set(cposts) | {pk for c in more.values() for pk in c})
                    free = {pk: qty[pk] - sum(u for (q, mk), u in given_to.items()
                                              if q == pk and mk not in group and mk not in more)
                            for pk in allp}
                    todo += [(mk, mail_of[mk].quantity or 0, c) for mk, c in more.items()]
                    v = {"class": "feasible_with_reallocation" if _allocate(todo, free)
                         else "infeasible"}
            except _TooBig:
                v = {"class": "unknown", "why": "search too large"}
        v.update(candidates={k: list(cand_of[k]) for k in group}, joined_clusters=len(members))
        for i in members:
            verdict_of[i] = v
    return clusters, [verdict_of[i] for i in range(len(cc))]


def mail_duplicates(conn, region: str, posts: list, mails: list,
                    rec: oc.Reconciliation) -> dict:
    """A2-28: reads of one mail stored twice vs repeated identical results.
    Mails of one character with the same identity (ingame.mail_identity:
    outcome, subject, bid, buyout, other player) within SAME_MAIL_SECONDS
    are one cluster, judged by _judge (review P0-62). Never decided by
    deletion or merging: a feasible allocation does not prove the mails are
    distinct transactions, an infeasible one does not prove a duplicate."""
    from .ingame import SAME_MAIL_SECONDS, mail_identity, mail_key_fields, mail_taken
    # 10G.4-B: second reads of won mails are not results (my_won_mails)
    skipped = conn.execute("SELECT COUNT(*) FROM my_mail_skipped WHERE region=?"
                           " AND mail_key NOT LIKE '%:won|%'", (region,)).fetchone()[0]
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
    status: dict = defaultdict(int)
    flagged: dict = {}
    records = []
    for c, verdict in zip(*_judge([c for c in clusters if len(c) > 1], posts, mails, rec)):
        status[verdict["class"]] += 1
        records.append({"mails": [k for _t, k in c], **verdict})
        for _t, k in c:
            flagged[k] = verdict["class"]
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
            "cluster_records": records, "_flags": flagged}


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


# -- the production consumers, reproduced with post identity (review P0-60) ---------------
def scopes(conn, region: str) -> list[tuple]:
    """(market, houses, t_end) of every market with pictures, as the
    statistics run them (analysis.market_houses, the newest picture)."""
    from . import markets
    out = []
    for (m,) in conn.execute(f"SELECT DISTINCT {markets.MARKET_SQL} FROM houses h WHERE"
                             " h.region = ? ORDER BY 1", (region,)):
        hs = tuple(h for (h,) in conn.execute(
            f"SELECT h.house_id FROM houses h WHERE h.region = ? AND {markets.MARKET_SQL} = ?"
            " ORDER BY h.house_id", (region, m)))
        if not hs:
            continue
        t_end = conn.execute(f"SELECT MAX(taken_at) FROM snapshots WHERE region=? AND house_id"
                             f" IN ({','.join('?' * len(hs))})", (region, *hs)).fetchone()[0]
        if t_end:
            out.append((m, hs, int(t_end)))
    return out


def _mail_keys(conn, region: str) -> dict:
    return {rowid: f"{c}|{k}" for rowid, c, k in conn.execute(
        "SELECT rowid, character, mail_key FROM my_auction_results WHERE region=?", (region,))}


def production_a(conn, region: str, houses, now: int, keys: set | None = None) -> dict:
    """ownresults.cases as the statistics run it for one market (houses,
    run time `now`, no item filter: fill table and A/B rules; the
    calibration further keeps only items with a model), step by step with
    the same queries and order, keeping each post's identity: post cases
    {post key: (mail key, outcome)} and the API cases with their full
    (region, house, auction) identity. `cases` is the Case list itself, to
    check fidelity against ownresults.cases. keys: the calibration's item
    filter, applied as production applies it, BEFORE pairing (pair_cases
    skips the post, its mails stay free) and to the API cases (PR 10D
    review P0-65)."""
    from . import ownresults as orr
    houses = tuple(houses)
    since = now - orr.OWN_DAYS * 86400
    marks = ",".join("?" * len(houses))
    mails = conn.execute(
        "SELECT rowid, character, received_at, outcome, item_id, quantity, unit_price,"
        " auction_id FROM my_auction_results WHERE region=? AND received_at >= ?"
        f" AND (house_id IN ({marks}) OR house_id IS NULL) AND item_id IS NOT NULL",
        (region, since, *houses)).fetchall()
    rows = conn.execute(
        "SELECT character, posted_at, item_id, suffix, quantity, unit_price, duration_h,"
        f" {orr.TRUSTED_ID}, ident FROM my_posts WHERE region=? AND posted_at >= ?"
        " ORDER BY posted_at", (region, since)).fetchall()
    tuples = [tuple(r[:8]) for r in rows]
    key_of = {id(t): oc.post_key(r[0], r[1], r[2], r[4], r[5], r[8])
              for t, r in zip(tuples, rows)}
    mkey = _mail_keys(conn, region)
    houses_of_char = orr._houses_of_characters(conn, region)
    out_cases: list = []
    case_keys: list = []       # the post key of each case, or api:<house>:<auction>
    post_cases: dict = {}
    used: set = set()
    for post, pick in orr.pair_cases(tuples, mails, houses_of_char, houses, keys):
        char, at, item, sfx, qty, unit, dur, _pid = post
        if pick[4]:
            used.add(pick[4])
        hours = max(0.0, (pick[1] - at) / 3600)
        post_cases[key_of[id(post)]] = (mkey[pick[0]], pick[2])
        case_keys.append(key_of[id(post)])
        out_cases.append(orr.Case(item, sfx or "", at, unit, qty, dur,
                                  hours if pick[2] == "sold" else None,
                                  hours if pick[2] != "sold" else None,
                                  orr._weight(at, now), "post"))
    api = []
    for rowid, house, auction_id, item, sfx, first, unit, qty, rat in conn.execute(
            "SELECT r.rowid, r.house_id, r.auction_id, a.item_id, COALESCE(a.suffix, ''),"
            " a.first_seen, a.unit_price, a.start_quantity, r.received_at FROM"
            " my_auction_results r JOIN auctions a ON a.region = r.region AND a.house_id ="
            " r.house_id AND a.auction_id = r.auction_id WHERE r.region=? AND"
            f" r.outcome='sold' AND r.house_id IN ({marks}) AND r.received_at >= ?",
            (region, *houses, since)):
        if auction_id in used or not unit or not qty or not first:
            continue
        if keys is not None and (item, sfx) not in keys:
            continue
        api.append({"mail": mkey[rowid], "region": region, "house_id": house,
                    "auction_id": auction_id, "item_id": item, "suffix": sfx,
                    "first_seen": first, "quantity": qty, "unit_price": unit})
        case_keys.append(f"api:{house}:{auction_id}")
        out_cases.append(orr.Case(item, sfx, first, unit, qty, None,
                                  max(0.0, (rat - first) / 3600), None,
                                  orr._weight(first, now), "api"))
    population = {key_of[id(t)] for t, r in zip(tuples, rows) if not (
        houses_of_char.get(r[0].lower()) is not None
        and not houses_of_char[r[0].lower()] & set(houses))}
    return {"post_cases": post_cases, "api_cases": api, "cases": out_cases,
            "case_keys": case_keys,
            "posts_in_window": len(rows), "population": population,
            "mails_read": len(mails), "since": since, "now": now}


def production_b(conn, region: str, now: int, days: int | None = None) -> dict:
    """sellresults.load (the Selling results page) for the run time `now`:
    the same population and pairing, with the links kept: {post key:
    [(mail key, units)]} and the page's own sold / back per post."""
    from . import sellresults as sr
    from .ownresults import trusted_id
    days = sr.HISTORY_DAYS if days is None else days
    since = now - days * 86400 if days else 0
    posts = sr._rows(conn, "SELECT * FROM my_posts WHERE region = ? AND posted_at >= ?",
                     (region, since))
    for p in posts:
        p["auction_id"] = trusted_id(p)
        p["_key"] = oc.post_key(p["character"], p["posted_at"], p["item_id"], p["quantity"],
                                p["unit_price"], p["ident"])
    mails = sr._rows(conn, "SELECT character, received_at, outcome, item_id, quantity,"
                     " unit_price, gross, cut, auction_id, mail_key FROM my_auction_results"
                     " WHERE region = ? AND item_id IS NOT NULL AND received_at >= ?",
                     (region, since - 600))
    by_key: dict = {}
    for p in posts:
        by_key.setdefault((p["character"].lower(), p["item_id"]), ([], []))[0].append(p)
    for m in mails:
        k = ((m["character"] or "").lower(), m["item_id"])
        if k in by_key:
            by_key[k][1].append(m)
    links: dict = defaultdict(list)
    for ps, ms in by_key.values():
        got: list = []
        sr.pair(ps, ms, got)
        for pd, md, take in got:
            links[pd["_key"]].append((f"{md['character']}|{md['mail_key']}", take))
    return {"links": dict(links), "units": {p["_key"]: (p["sold"], p["back"]) for p in posts},
            "posts": len(posts), "mails_read": len(mails), "since": since, "now": now}


def fidelity(conn, region: str, houses, now: int, pa: dict, pb: dict) -> dict:
    """The reproductions against the consumers themselves (unchanged code):
    the same Case list (values and order) and the same sold / back on every
    post of the Selling results page."""
    from dataclasses import astuple

    from . import ownresults, sellresults
    real = [astuple(c) for c in ownresults.cases(conn, region, houses, now)]
    mine = [astuple(c) for c in pa["cases"]]
    page = sellresults.load(conn, region, now)
    shown = {oc.post_key(p["character"], p["posted_at"], p["item_id"], p["quantity"],
                         p["unit_price"], p["ident"]): (p["sold"], p["back"])
             for p in page.posts}
    return {"a_cases_identical": real == mine, "a_cases": len(real),
            "b_posts_identical": shown == pb["units"], "b_posts": len(shown)}


def normalized_vs_production(posts: list, units: dict, pa: dict, pb: dict) -> dict:
    """The normalized comparison (every post and mail, no window, market or
    item filter) against the populations the consumers really use: per post
    the same units, different units, or outside the consumer's population."""
    qty = {p.key: p.quantity for p in posts}
    pa_units = {k: ((qty[k], 0) if o == "sold" else (0, qty[k]))
                for k, (_mk, o) in pa["post_cases"].items()}
    out: dict = {}
    for name, prod, pop in (("a", pa_units, pa["population"]), ("b", pb["units"],
                                                                 set(pb["units"]))):
        reasons: dict = defaultdict(int)
        for p in posts:
            n = units[name].get(p.key, (0, 0))
            if p.key not in pop:
                reasons["outside_population" + (":normalized_has_units" if sum(n) else "")] += 1
            elif prod.get(p.key, (0, 0)) == n:
                reasons["same"] += 1
            else:
                reasons["different_units"] += 1
        out[name] = dict(sorted(reasons.items()))
    out["a_population"] = {"posts_in_window": pa["posts_in_window"],
                           "posts_in_market": len(pa["population"]),
                           "post_cases": len(pa["post_cases"]), "api_cases": len(pa["api_cases"]),
                           "normalized_post_cases": sum(1 for p in posts if units["a"].get(p.key)
                                                        and sum(units["a"][p.key]))}
    out["b_population"] = {"posts_on_page": pb["posts"],
                           "with_units": sum(1 for v in pb["units"].values() if sum(v)),
                           "normalized_with_units": sum(1 for p in posts if units["b"].get(p.key)
                                                        and sum(units["b"][p.key]))}
    return out


API_CLASSES = ("api_only", "api_of_post_absent_from_a", "possible_overlap",
               "duplicate_supported")


def classify_api_cases(pa: dict, rec: oc.Reconciliation, api_link: dict) -> dict:
    """The API cases of the real calibration construction (production_a),
    each with its evidence (review P0-61):
    api_only - no post of yours fits the sale mail (unified engine);
    api_of_post_absent_from_a - the mail fits a post (given or candidate)
      that has no post case in A: no overlap, A just did not pair it;
    possible_overlap - a candidate or the given post already has a post case
      in A (ambiguous mails are never attributed);
    duplicate_supported - the mail is given to one post that has a post case
      in A AND that post's own API listing (outcomes.api_links, the same
      region + house + auction) is this auction: two independent heuristic
      links agree. Still not confirmed identity (no shared id namespace)."""
    records = []
    counts: dict = {k: 0 for k in API_CLASSES}
    for c in pa["api_cases"]:
        mt = rec.matches.get(c["mail"])
        cands = tuple(mt.candidates) if mt and mt.match != "unknown" else ()
        in_a = sorted(k for k in cands if k in pa["post_cases"])
        ident = (c["house_id"], c["auction_id"])
        same_listing = sorted(k for k in cands if (api_link.get(k) or (None, None))[0] == "unique"
                              and api_link[k][1] == ident)
        if not cands:
            cls = "api_only"
        elif not in_a:
            cls = "api_of_post_absent_from_a"
        elif mt and mt.match in ("exact", "unique") and same_listing == list(cands):
            cls = "duplicate_supported"
        else:
            cls = "possible_overlap"
        counts[cls] += 1
        records.append({**c, "class": cls, "unified": mt.match if mt else None,
                        "unified_reason": mt.reason if mt else None,
                        "candidates": list(cands), "candidates_with_a_post_case": in_a,
                        "a_post_case_mail": {k: pa["post_cases"][k][0] for k in in_a},
                        "candidates_whose_api_listing_is_this_auction": same_listing})
    return {"counts": counts, "records": records}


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
POST_COLUMNS = (
    "post_key", "character", "realm", "market", "item_id", "suffix", "quantity", "unit_price",
    "duration_h", "segment", "suffix_variant", "repeated_listing", "split_sale", "liquidity",
    "price_mode", "grade", "u_sold", "u_back", "u_open", "u_ambiguous_mails", "u_alloc",
    "a_alloc", "b_alloc", "a_production_case", "b_production_sold", "b_production_back",
    "a_agrees", "b_agrees", "id_match", "duplicate_mail_flag",
    # eligibility (10A guarantees, at the event cutoff; review P0-63)
    "any_matched_units", "complete_outcome", "mature", "full_sale", "partial_sale",
    "complete_non_sale", "binary", "ten_a_binary", "conflict_free_binary", "clean_cohort",
    "forecast_eligible", "forecast_why_not",
    "kind_at_cutoff", "mail_identity", "api_identity", "journal_conflict", "import_collision",
    "evidence_available_at")
MAIL_COLUMNS = ("mail_key", "character", "received_at", "outcome", "item_id", "suffix",
                "quantity", "match", "basis", "reason", "candidates", "u_post", "a_post",
                "b_alloc", "duplicate_cluster")


def grade_of(p, links: list, ambiguous: int) -> str:
    """Evidence grade of a post in the unified engine, all mails stored
    (docs/audit/22 §4); eligibility is in separate columns."""
    if ambiguous:
        return "ambiguous"
    if not links:
        return "unresolved"
    given = sum(u for _mk, u, _m, _b in links)
    if all(m == "exact" for _mk, _u, m, _b in links):
        return "confirmed" if given == p.quantity else "heuristic_partial"
    return "heuristic_complete" if given == p.quantity else "heuristic_partial"


def _alloc(ls) -> str:
    return ";".join(f"{k}:{u}" for k, u in sorted(ls))


def eligibility(r: dict | None, stats_now: int, horizon_h: int, collisions: set) -> dict:
    """The separate eligibility columns of one post from its PR 10A row
    (one accounting.Book reconciliation at the event cutoff, horizon
    horizon_h): never merged into one flag. These are historical outcome
    eligibility; forecast eligibility (a shown chance recorded before the
    outcome) is its own column. clean_cohort is the per-post intersection
    complete AND mature AND binary AND conflict-free; ten_a_binary keeps
    PR 10A's own binary test for the comparison."""
    if r is None:
        return {"forecast_why_not": "not_in_10a_universe"}
    o_end = min(stats_now, r["posted_at"] + horizon_h * 3600)
    complete = r["completeness"] == "complete"
    sold, q = r["sold_qty"], r["quantity"]
    mature = oc.state_of(o_end, stats_now) != "provisional"
    binary = r["sold_all"] is not None
    collision = r["post_key"].rsplit("|", 1)[0] in collisions
    # review P0-63b: an unresolved import collision or a decision conflict is
    # never clean, whatever 10A's own 'clean' says (kept apart as ten_a_binary)
    clean_binary = (binary and bool(r["clean"]) and not r.get("journal_conflict")
                    and not collision)
    if not r.get("decision_id"):
        why = "no_decision_record"
    elif r.get("journal_conflict"):
        why = "decision_conflict"
    elif r["sold_all"] is None:
        why = "no_binary_outcome"
    else:
        why = "shown_chance_not_recorded"
    return {
        "any_matched_units": int(sold + r["expired_qty"] + r["cancelled_qty"] > 0),
        "complete_outcome": int(complete),
        "mature": int(mature),
        "full_sale": int(r["kind"] == "full_sale"),
        "partial_sale": int(complete and 0 < sold < q),
        "complete_non_sale": int(complete and sold == 0),
        "binary": int(binary),
        "ten_a_binary": int(binary and bool(r["clean"])),
        "conflict_free_binary": int(clean_binary),
        "clean_cohort": int(complete and mature and clean_binary),
        "forecast_eligible": 0, "forecast_why_not": why,
        "kind_at_cutoff": r["kind"], "mail_identity": r["mail_identity"],
        "api_identity": r["api_identity"], "journal_conflict": r["journal_conflict"] or "",
        "import_collision": int(collision),
        "evidence_available_at": r["evidence_available_at"]}


def truth_rows(posts: list, mails: list, rec: oc.Reconciliation, units: dict, links: dict,
               seg: dict, id_match: dict, dup_flags: dict, ten_a: dict, pa: dict, pb: dict,
               stats_now: int, horizon_h: int, collisions: set) -> tuple[list, list]:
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
        r = ten_a.get(p.key)
        u = units["u"].get(p.key, (0, 0))
        a = units["a"].get(p.key, (0, 0))
        b = units["b"].get(p.key, (0, 0))
        case = pa["post_cases"].get(p.key)
        bp = pb["units"].get(p.key)
        row = {"post_key": p.key, "character": p.character, "realm": p.realm or "",
               "market": p.market or "", "item_id": p.item_id, "suffix": p.suffix,
               "quantity": p.quantity, "unit_price": p.unit_price, "duration_h": p.duration_h,
               "segment": segment_of(s), "suffix_variant": s["suffix"],
               "repeated_listing": s["repeated"], "split_sale": s["split"],
               "liquidity": r["liquidity"] if r else "", "price_mode": r["price_mode"] if r
               else "", "grade": grade_of(p, by_post.get(p.key, []), amb.get(p.key, 0)),
               "u_sold": u[0], "u_back": u[1], "u_open": p.quantity - sum(u),
               "u_ambiguous_mails": amb.get(p.key, 0),
               "u_alloc": _alloc(links["u"].get(p.key, [])),
               "a_alloc": _alloc(links["a"].get(p.key, [])),
               "b_alloc": _alloc(links["b"].get(p.key, [])),
               "a_production_case": f"{case[0]}:{case[1]}" if case else "",
               "b_production_sold": bp[0] if bp else "", "b_production_back": bp[1] if bp
               else "", "a_agrees": int(a == u), "b_agrees": int(b == u),
               "id_match": id_match.get(p.key) or "",
               "duplicate_mail_flag": dup_posts.get(p.key, "")}
        row.update({k: "" for k in POST_COLUMNS if k not in row})
        row.update(eligibility(r, stats_now, horizon_h, collisions))
        prow.append(row)
    a_of = {mk: pk for pk, ls in links["a"].items() for mk, _u in ls}
    b_of: dict = defaultdict(list)
    for pk, ls in links["b"].items():
        for mk, uu in ls:
            b_of[mk].append((pk, uu))
    mrow = []
    for m in sorted(mails, key=lambda m: m.key):
        mt = rec.matches.get(m.key)
        mrow.append({"mail_key": m.key, "character": m.character, "received_at": m.received_at,
                     "outcome": m.outcome, "item_id": m.item_id, "suffix": m.suffix,
                     "quantity": m.quantity, "match": mt.match if mt else "",
                     "basis": (mt.basis or "") if mt else "",
                     "reason": (mt.reason or "") if mt else "",
                     "candidates": ";".join(mt.candidates) if mt else "",
                     "u_post": mt.candidates[0] if mt and mt.match in ("exact", "unique")
                     else "", "a_post": a_of.get(m.key, ""), "b_alloc": _alloc(b_of[m.key]),
                     "duplicate_cluster": dup_flags.get(m.key, "")})
    return prow, mrow


ELIGIBILITY_COLUMNS = ("any_matched_units", "complete_outcome", "mature", "full_sale",
                       "partial_sale", "complete_non_sale", "binary", "ten_a_binary",
                       "conflict_free_binary", "clean_cohort", "forecast_eligible",
                       "import_collision")


def eligibility_summary(prow: list) -> dict:
    """Marginal counts per column, and the intersections counted post by post
    (review P0-63b: marginal counts are never read as an eligible intersection)."""
    marg = {k: sum(1 for r in prow if r[k] == 1) for k in ELIGIBILITY_COLUMNS}
    steps = (("complete", "complete_outcome"), ("mature", "mature"), ("binary", "binary"),
             ("conflict_free", "conflict_free_binary"))
    inter: dict = {}
    keep = list(prow)
    name = ""
    for label, col in steps:
        keep = [r for r in keep if r[col] == 1]
        name = f"{name}+{label}" if name else label
        inter[name] = len(keep)
    excluded = {"journal_conflict": sum(1 for r in prow if r["binary"] == 1
                                        and r["journal_conflict"]),
                "import_collision": sum(1 for r in prow if r["binary"] == 1
                                        and r["import_collision"] == 1)}
    return {"marginal": marg, "intersection_post_by_post": inter,
            "clean_cohort": marg["clean_cohort"], "binary_excluded_by": excluded,
            "historical_outcome_eligibility_not_forecast_eligibility": True}


def reconcile_with_10a(prow: list) -> dict:
    """The truth set's complete grade (all mails stored, no cutoff) against
    PR 10A's binary observations (event cutoff, horizon, clean): every post
    in one and not the other, with why."""
    truth = {r["post_key"] for r in prow if r["grade"] == "heuristic_complete"}
    binary = {r["post_key"] for r in prow if r["ten_a_binary"] == 1}
    why: dict = defaultdict(list)
    for r in prow:
        k = r["post_key"]
        if k in truth and k not in binary:
            why["complete_but_not_binary:" + (
                "partial_sale" if r["partial_sale"] == 1 else
                "not_complete_at_cutoff:" + str(r["kind_at_cutoff"]) if r["complete_outcome"] != 1
                else "conflict" if r["journal_conflict"] else "other")].append(k)
        elif k in binary and k not in truth:
            why["binary_but_not_complete:" + r["grade"]].append(k)
    clean = {r["post_key"] for r in prow if r["conflict_free_binary"] == 1}
    return {"truth_complete": len(truth), "ten_a_binary": len(binary),
            "both": len(truth & binary),
            "ten_a_binary_not_conflict_free": sorted(binary - clean),
            "differences": {k: {"posts": len(v), "keys": sorted(v)} for k, v in
                            sorted(why.items())}}


COMPOSITION_FIELDS = ("segment", "duration_h", "liquidity", "price_mode")


def composition(prow: list, pa: dict) -> dict:
    """Who is in each population (review §8 Q5), descriptive only."""
    pops = {
        "a_normalized": lambda r: r["a_alloc"] != "",
        "a_production_post_cases": lambda r: r["a_production_case"] != "",
        "b_normalized": lambda r: r["b_alloc"] != "",
        "b_production_with_units": lambda r: r["b_production_sold"] not in ("", 0)
        or r["b_production_back"] not in ("", 0),
        "u_any_units": lambda r: r["u_alloc"] != "",
        "u_complete_at_cutoff": lambda r: r["complete_outcome"] == 1,
        "u_conflict_free_binary": lambda r: r["conflict_free_binary"] == 1,
        "u_clean_cohort": lambda r: r["clean_cohort"] == 1,
        "u_recovered_vs_a_production": lambda r: r["u_alloc"] != ""
        and r["a_production_case"] == "",
        "all_posts": lambda r: True}
    out: dict = {}
    for name, f in pops.items():
        rows = [r for r in prow if f(r)]
        out[name] = {"posts": len(rows),
                     **{fld: dict(sorted(((str(k), n) for k, n in _count(rows, fld).items())))
                        for fld in COMPOSITION_FIELDS}}
    rec = [r for r in prow if pops["u_recovered_vs_a_production"](r)]
    out["recovered_vs_a_production_eligibility"] = {
        k: sum(1 for r in rec if r[k] == 1) for k in
        ("any_matched_units", "complete_outcome", "mature", "full_sale", "partial_sale",
         "complete_non_sale", "binary", "ten_a_binary", "conflict_free_binary",
         "clean_cohort", "forecast_eligible")}
    out["recovered_vs_a_production_eligibility"]["posts"] = len(rec)
    out["a_production_api_cases"] = len(pa["api_cases"])
    return out


def _count(rows: list, field: str) -> dict:
    c: dict = defaultdict(int)
    for r in rows:
        c[r[field]] += 1
    return c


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
def parameters() -> dict:
    """The effective parameters of every rule this report reads."""
    from . import ingame, ownresults, sellresults, validationbaseline
    return {"outcomes": dict(oc.PARAMS), "ownresults": {
                "OWN_DAYS": ownresults.OWN_DAYS, "MATCH_SLACK_H": ownresults.MATCH_SLACK_H},
            "sellresults": {"HISTORY_DAYS": sellresults.HISTORY_DAYS,
                            "MATCH_SLACK_H": sellresults.MATCH_SLACK_H,
                            "PRICE_TOLERANCE": sellresults.PRICE_TOLERANCE},
            "ingame": {"SAME_MAIL_SECONDS": ingame.SAME_MAIL_SECONDS,
                       "MAIL_MATCH_BEFORE": ingame.MAIL_MATCH_BEFORE,
                       "MAIL_MATCH_AFTER": ingame.MAIL_MATCH_AFTER},
            "truthset": {"REPEAT_S": REPEAT_S, "SEARCH_LIMIT": SEARCH_LIMIT,
                         "version": TRUTHSET_VERSION},
            "validationbaseline": {"HORIZON_H": validationbaseline.HORIZON_H}}


def vintage(conn, region: str, stats_now: int) -> dict:
    q = lambda sql: conn.execute(sql, (region,)).fetchone()[0]  # noqa: E731
    return {"statistics_computed_at": stats_now,
            "last_post": q("SELECT MAX(posted_at) FROM my_posts WHERE region=?"),
            "last_post_import": q("SELECT MAX(imported_at) FROM my_posts WHERE region=?"),
            "last_mail": q("SELECT MAX(received_at) FROM my_auction_results WHERE region=?"),
            "last_mail_import": q("SELECT MAX(imported_at) FROM my_auction_results WHERE"
                                  " region=?"),
            "last_picture": q("SELECT MAX(taken_at) FROM snapshots WHERE region=?"),
            "label": "retrospective: posts and mails as stored in the backup; the 10A"
                     " eligibility columns use the event cutoff = statistics time and only"
                     " evidence imported by then; historical availability of earlier"
                     " imports is not recoverable beyond imported_at"}


def compute(conn, region: str = REGION, now: int | None = None) -> dict:
    """Everything but the A2-01 scenario and the re-import (each on a copy of
    its own: run), on an open copy. now: the statistics time (default: the
    stored statistics' computed_at, else the newest picture)."""
    from . import validationbaseline as vb
    stats_now = now or conn.execute("SELECT MAX(computed_at) FROM item_kpis WHERE region=?",
                                    (region,)).fetchone()[0] or conn.execute(
        "SELECT MAX(taken_at) FROM snapshots WHERE region=?", (region,)).fetchone()[0] or 0
    stats_now = int(stats_now)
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
    seg = segments(posts, vb._gear_items(conn), commodity, units["u"], links["u"])
    legacy = oc.compare_legacy(posts, mails)
    md = mail_duplicates(conn, region, posts, mails, rec)
    flags = md.pop("_flags")
    # the production consumers, per market, at the statistics time
    prod: dict = {}
    for market, houses, t_end in scopes(conn, region):
        pa = production_a(conn, region, houses, stats_now)
        if not pa["post_cases"] and not pa["api_cases"]:
            continue
        prod[market] = (houses, t_end, pa)
    primary = max(prod, key=lambda m: (len(prod[m][2]["post_cases"]), m)) if prod else None
    pb = production_b(conn, region, stats_now)
    empty = {"post_cases": {}, "api_cases": [], "cases": [], "posts_in_window": 0,
             "population": set(), "mails_read": 0}
    pa = prod[primary][2] if primary else empty
    api_link = oc.api_links(conn, region, posts)
    ten_a_rows = vb.build_dataset(conn, region, vb.times_of(stats_now), vb.HORIZON_H)
    ten_a = {r["post_key"]: r for r in ten_a_rows}
    collisions = {f"{c}|{at_}|{item}|{q}|{unit}" for c, at_, item, q, unit in conn.execute(
        "SELECT character, posted_at, item_id, quantity, unit_price FROM my_post_collisions"
        " WHERE region=? AND COALESCE(reconciled, 0) = 0", (region,))}
    prow, mrow = truth_rows(posts, mails, rec, units, links, seg, id_match, flags, ten_a, pa,
                            pb, stats_now, vb.HORIZON_H, collisions)
    pcsv, mcsv = to_csv(prow, POST_COLUMNS), to_csv(mrow, MAIL_COLUMNS)
    grades: dict = defaultdict(int)
    for r in prow:
        grades[r["grade"]] += 1
    matches: dict = defaultdict(int)
    for m in rec.matches.values():
        matches[f"{m.match}:{m.reason or m.basis}"] += 1
    result = {
        "version": TRUTHSET_VERSION, "region": region,
        "engine": oc.ENGINE, "id_namespaces_equivalent": oc.ID_NAMESPACES_EQUIVALENT,
        "inputs_hash": oc.inputs_hash(posts, mails),
        "statistics_time": stats_now,
        "consumers": list(CONSUMERS),
        "duplicates": {"mails": md, "posts": post_duplicates(conn, region, posts)},
        "conservation": {k: conservation_of(v, posts, mails) for k, v in links.items()},
        "unified_conservation": oc.conservation(rec, posts, mails),
        "mail_classes": dict(sorted(matches.items())),
        "grades": {g: grades.get(g, 0) for g in GRADES},
        "production": {
            "primary_market": primary,
            "markets": {m: {"houses": list(h), "t_end": t, "post_cases": len(x["post_cases"]),
                            "api_cases": len(x["api_cases"]),
                            "posts_in_market": len(x["population"]),
                            "fidelity": fidelity(conn, region, h, stats_now, x, pb)}
                        for m, (h, t, x) in sorted(prod.items())},
            "selling_results": {"posts": pb["posts"], "mails_read": pb["mails_read"],
                                "since": pb["since"]},
            "normalized_vs_production": normalized_vs_production(posts, units, pa, pb)},
        "api_cases": classify_api_cases(pa, rec, api_link),
        "legacy_vs_unified": {k: {kk: vv for kk, vv in legacy[k].items()
                                  if kk != "material_list"} for k in ("a", "b")},
        "differences": differences(posts, units, seg, legacy),
        "effects": effects(posts, units, seg, mails, links),
        "evidence_left_out_by_unified": evidence_left_out(links, rec, mails),
        "eligibility": eligibility_summary(prow),
        "reconciliation_with_10a": reconcile_with_10a(prow),
        "composition": composition(prow, pa),
        "truth_set": {"posts_sha256": sha(pcsv), "mails_sha256": sha(mcsv),
                      "post_rows": len(prow), "mail_rows": len(mrow)},
        "parameters": parameters(), "vintage": vintage(conn, region, stats_now)}
    # the main analysis only: the re-import and the A2-01 scenario are added
    # by run() on copies of their own and covered by report_sha256 (P1-64)
    result["main_analysis_sha256"] = sha(json.dumps(result, sort_keys=True, default=str))
    result["_posts_csv"], result["_mails_csv"] = pcsv, mcsv
    result["_post_rows"] = prow          # for PR 10D; never hashed or written
    return result


VOLATILE = ("run",)        # execution metadata: never part of a deterministic hash


def report_sha256(result: dict) -> str:
    """The whole deterministic report: main analysis, re-import and isolated
    scenarios, without volatile execution metadata (review P1-64)."""
    body = {k: v for k, v in result.items()
            if k not in VOLATILE and k != "report_sha256" and not k.startswith("_")}
    return sha(json.dumps(body, sort_keys=True, default=str))


class TruthSetError(Exception):
    pass


def _on_copy(folder: Path, stamp: str, work: Path, name: str, files: dict, job):
    """job(conn) on a fresh copy of the backup of its own (checked against
    the manifest), deleted afterwards: the main report, the re-import and
    the A2-01 scenario never see each other's writes (review §9)."""
    copy = work / f"truthset-{stamp}-{name}"
    if copy.exists():
        raise TruthSetError(f"{copy} exists: remove it first")
    copy.mkdir()
    (copy / ci.COPY_MARKER).write_text("truthset\n")
    try:
        history = ci.make_copy(folder, stamp, copy, files)
        ci.migrate_copy(history)
        conn = ci.connect_copy(history)
        try:
            before = oc.inputs_hash(*oc.load(conn, REGION))
            return before, job(conn)
        finally:
            conn.close()
    finally:
        shutil.rmtree(copy, ignore_errors=True)


def run(folder: Path, stamp: str, work: Path, out: Path, a201: bool = False) -> dict:
    folder, work, out = Path(folder), Path(work), Path(out)
    for x in (work, out):
        if ci._overlap(folder, x):
            raise TruthSetError(f"{x} may not overlap the backup folder")
    if out.exists() and any(out.iterdir()):
        raise TruthSetError(f"{out} is not empty: never written over")
    files = ci.source_files(folder, stamp)
    work.mkdir(parents=True, exist_ok=True)
    started = int(time.time())
    main_in, result = _on_copy(folder, stamp, work, "main", files, lambda c: compute(c, REGION))
    now = result["statistics_time"]
    re_in, result["reimport"] = _on_copy(folder, stamp, work, "reimport", files,
                                         lambda c: reimport(c, REGION, now))
    result["reimport"]["inputs_hash_before"] = re_in
    if a201:
        def scenario(c):
            posts, mails = oc.load(c, REGION)
            return a201_scenario(c, REGION, posts, mails, now)
        a_in, result["a201_isolated"] = _on_copy(folder, stamp, work, "a201", files, scenario)
        result["a201_isolated"]["inputs_hash_before"] = a_in
    if main_in != result["inputs_hash"]:
        raise TruthSetError("the main copy changed while it was read")
    identities = {"main": main_in, "reimport": re_in}
    if a201:
        identities["a201"] = a_in
    if len(set(identities.values())) != 1:
        raise TruthSetError(f"the copies do not hold the same inputs: {identities}")
    result["input_identity"] = {"copies": identities, "identical": True,
                                "files": {k: {"name": v["name"], "sha256": v["sha256"],
                                              "bytes": v["bytes"]}
                                          for k, v in sorted(files.items())}}
    result["report_sha256"] = report_sha256(result)
    result["run"] = {"backup": stamp, "code": ci.code_hash(),
                     "started_at": started, "finished_at": int(time.time()),
                     "volatile": "run metadata: not part of any deterministic hash"}
    out.mkdir(parents=True, exist_ok=True)
    result.pop("_post_rows", None)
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
                      "main_analysis_sha256": res["main_analysis_sha256"],
                      "report_sha256": res["report_sha256"],
                      "reimport_ok": res["reimport"]["ok"]}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
