"""Your own auctions as ground truth (docs: Formulas & methodology, 12.10).

Two sources describe what really happened to your auctions:

* the mailbox results the scanner addon records (sold / expired /
  cancelled, table my_auction_results, see ingame.py);
* the posts made with Price Broker Forever (its postLog in
  PriceBrokerForever.lua, imported here into my_posts): price, stack,
  listing time and the moment of posting.

A post and its mail are paired here (same character, item and stack; a sale
at the same unit price; the mail within the listing time plus a slack).
Your auctions the in-game scanner saw (seller = one of your characters,
matched with an API auction) add the sales that were not posted with Price
Broker. Each pair is a *case*: what the model would have said when the
auction was posted (the raw chance) and whether it sold within 2, 8 and 24
hours.

The cases are used twice:

1. with the auctions replayed through the API (analysis.calibrate), each of
   yours weighing OWN_WEIGHT times more, to fit the isotonic map of the
   chances of the market (sellmodel.Recal);
2. alone, to fit a log-odds offset: one for the whole market and one per
   item on top of it, each pulled toward 0 by a normal prior (SIGMA_MARKET,
   SIGMA_ITEM). It moves every chance of the item, hence its 2 / 8 / 24 h
   prices, toward what your own auctions showed.

The file of Price Broker Forever is only read, never written (it is the
addon's own data). Its inventory (bags, bank, mail) goes to my_inventory for
the Portfolio page.
"""

from __future__ import annotations

import json
import logging
import re
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

from . import sellmodel as sm
from .dbtx import addon_tx
from .scan_reader import parse_saved_variables

log = logging.getLogger(__name__)

FILE_NAME = "PriceBrokerForever.lua"
VARIABLE = "PriceBrokerForeverDB"
DURATION_HOURS = {1: 2, 2: 8, 3: 24}

# Settings (tuning.py)
OWN_WEIGHT = 5.0          # one own result = this many API cases
SIGMA_MARKET = 1.0        # prior sd of the market offset (log-odds)
SIGMA_ITEM = 0.7          # prior sd of the item offset on top of it
OWN_DAYS = 60
OWN_HALF_LIFE_D = 21.0
MATCH_SLACK_H = 2.0
PROMISE_OUT_OF_SAMPLE = True   # promised vs achieved: the own offset only from results
                               # known before each post (not fitted on the post itself)
PROMISE_HORIZON = 0       # horizon of the Checks tile (2 / 8 / 24); 0 = your Price
                          # Broker "Sell within" (the most used one), else 8


# ---------------------------------------------------------------- reading the addon file
def broker_files(addons_path: str, saved_path: str = "") -> list[Path]:
    from .ingame import saved_variables_files
    return saved_variables_files(addons_path, saved_path, FILE_NAME)


def _num(v) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _list(v) -> list:
    if isinstance(v, list):
        return v
    if isinstance(v, dict):  # a Lua array with holes comes back as a dict
        return [v[k] for k in sorted(v, key=lambda x: (not isinstance(x, int), x))]
    return []


def read_broker(data: bytes) -> dict:
    return read_broker_file(data)[0]


def read_broker_file(data: bytes) -> tuple[dict, dict | None]:
    """PriceBrokerForeverDB and the gold ledger (PriceBrokerForeverGold, or
    None) of the file."""
    found = parse_saved_variables(data.decode("latin-1"))
    db = found.get(VARIABLE)
    gold = found.get("PriceBrokerForeverGold")
    return (db if isinstance(db, dict) else {}), (gold if isinstance(gold, dict) else None)


# PR 4 (A5-04, review P1-11): how sure the auction id of a post is. Only an id
# matched without ambiguity is used to pair a post with its mail; the others
# are paired by time, units and price, like posts with no id:
#   single / same   Price Broker 2.6.0+: one post waiting, or identical ones
#   legacy          before 2.6.0, no other post of the character within 60 s
#   fifo / foreign  2.6.0+: several different posts waiting, or a post by the
#                   Blizzard tabs / another addon in that minute
#   lifo            before 2.6.0, near another post (ids could be swapped)
# and never a post that could be confused with another post of its key or
# with evidence (collided > 0, count_collided): their ids may be swapped. A
# post number tells posts apart only when the others have another number
# (PR 5 review P0-13: the number alone does not make an id sure).
SURE_ID = ("single", "same", "legacy")
TRUSTED_ID = ("CASE WHEN id_match IN ('single', 'same', 'legacy') AND COALESCE(collided, 0) = 0"
              " THEN auction_id END AS auction_id")
NEAR_SECONDS = 60


def trusted_id(post: dict):
    """The auction id of a my_posts row, or None when it is not sure."""
    if post.get("id_match") in SURE_ID and not post.get("collided"):
        return post.get("auction_id")
    return None


def classify_ids(conn) -> None:
    """Ids of posts made before Price Broker 2.6.0 (no idMatch): 'lifo' when
    another, different post of the character is within NEAR_SECONDS, else
    'legacy'. Only rows with an id and no id_match change, and (PR 5 review
    P0-13) a 'legacy' id that a later import puts near another post is marked
    'lifo' too: what the app decided is not kept against new evidence. Nothing
    else changes."""
    conn.execute(
        "UPDATE my_posts SET id_match = 'lifo' WHERE auction_id IS NOT NULL"
        " AND (id_match IS NULL OR id_match = 'legacy')"
        " AND EXISTS (SELECT 1 FROM my_posts o WHERE o.region = my_posts.region"
        " AND o.character = my_posts.character"
        f" AND ABS(o.posted_at - my_posts.posted_at) <= {NEAR_SECONDS}"
        " AND NOT (o.item_id = my_posts.item_id AND o.suffix = my_posts.suffix"
        " AND o.quantity = my_posts.quantity AND o.unit_price = my_posts.unit_price))")
    conn.execute("UPDATE my_posts SET id_match = 'legacy' WHERE auction_id IS NOT NULL"
                 " AND id_match IS NULL")


# The columns of my_posts as database version 22 had them (migration 22
# rebuilds posts with these: the PR 6 columns come later, with version 23).
_POST_COLUMNS_V22 = ("region, character, posted_at, item_id, suffix, name, quantity, unit_price,"
                     " duration_h, deposit, suggested, market, realm, imported_at, lowest, others,"
                     " ah_state, app_price, sell_within, price_mode, commodity, auction_id,"
                     " id_match, seq")
_POST_COLUMNS = _POST_COLUMNS_V22 + ", decision_id, journal"


def _key(r) -> tuple:
    """The my_posts primary key of a row: region, character, second, item,
    quantity, price (no suffix, duration or deposit: see store_posts)."""
    return (r[0], r[1], r[2], r[3], r[6], r[7])


def _mine(r) -> tuple:
    """What tells two posts of one key apart: suffix, listing time, deposit,
    auction id, post number and realm (PR 5 review: two characters of one
    name on two realms)."""
    return (r[4], r[8], r[9], r[21], r[23], r[12])


def _decisions_differ(post: dict, r) -> bool:
    """PR 6 review P0-18b: the stored post and the logged one name two
    different decisions (both known): never the same post."""
    return post["dj"][0] is not None and r[24] is not None and post["dj"][0] != r[24]


def _adds_dj(post: dict, r) -> bool:
    """PR 6: the logged post names its decision or the journal state, and the
    stored post lacks it (never replaced once known)."""
    return (post["dj"][0] is None and r[24] is not None) or \
        (post["dj"][1] is None and r[25] is not None)


def _same_post(old: tuple, new: tuple) -> bool:
    """Whether two posts with one key may be the same post read twice: the
    same suffix, listing time and deposit, and no different auction id, post
    number or realm (one that only one of them knows does not tell them
    apart)."""
    if old[:3] != new[:3]:
        return False
    return all(a is None or b is None or a == b for a, b in zip(old[3:], new[3:]))


def _adds_to(old: tuple, new: tuple) -> bool:
    """Whether new knows something (auction id, post number, realm) old lacks."""
    return any(a is None and b is not None for a, b in zip(old[3:], new[3:]))


_FIELDS = tuple(c.strip() for c in _POST_COLUMNS.split(","))
_FIELDS_V22 = tuple(c.strip() for c in _POST_COLUMNS_V22.split(","))


def _fingerprint(mine: tuple, occurrence: int) -> str:
    """What tells a post apart from others with its key, plus its place
    among identical ones of one file (old logs can hold the same post twice
    with nothing else)."""
    return "|".join("" if v is None else str(v) for v in mine) + f"#{occurrence}"


def _order(mine: tuple) -> str:
    return "|".join("" if v is None else str(v) for v in mine)


def _ident(seq, taken) -> str:
    """A new post's ident, unique among the posts of its key (PR 5): its
    post number and its place among the posts of the key with that number
    ("s17.0"), or "n.<k>" without a number (Price Broker before 2.6.0). The
    number alone is not unique: each account folder, installation or restored
    backup counts on its own (and from 1 again)."""
    base = f"s{seq}." if seq is not None else "n."
    k = 0
    while f"{base}{k}" in taken:
        k += 1
    return f"{base}{k}"


def store_posts(conn, rows: list, now: int) -> int:
    """Stores postLog rows in my_posts (PR 4 review P1-11, PR 5 identity).

    my_posts is keyed by character, second, item, units, unit price and an
    ident (_ident), so posts that share the first five are all kept, each in
    its own row. The logged posts of a key are matched with its stored posts
    in two passes, so the result never depends on the order of the file
    (PR 5 review P0-13):
      1. exact: a logged post equal to a stored one in suffix, listing time,
         deposit, auction id, post number, realm and decision id is that
         post (a file read again changes nothing);
      2. on what is left: a logged post that can be exactly one stored post,
         which no other logged post left can be, is that post, and fills in
         what it lacked (the id comes a moment after the post); one that can
         be no stored post is a new post (two different known decision ids
         are never one post, PR 6 review P0-18b; if the game named one auction
         for both, the logged one is a contradiction, kept as evidence); any
         other (several candidates, or
         a candidate another logged post could also be) is uncertain: kept
         whole as evidence in my_post_collisions, never as a post.
    New posts get their idents and evidence its occurrence numbers in a fixed
    order (their content), never the file's. Returns new posts."""
    by_key: dict = {}
    for r in rows:
        by_key.setdefault(_key(r), []).append(r)
    insert, fills, evidence = [], [], []
    for k, logged in by_key.items():
        posts = [{"ident": i, "mine": tuple(m[:-2]), "dj": tuple(m[-2:]), "used": False}
                 for i, *m in conn.execute(
                     "SELECT ident, suffix, duration_h, deposit, auction_id, seq, realm,"
                     " decision_id, journal FROM my_posts WHERE region=? AND character=? AND"
                     " posted_at=? AND item_id=? AND quantity=? AND unit_price=?", k)]
        rest = []
        for r in sorted(logged, key=lambda r: _order(_mine(r))):          # 1. exact
            mine = _mine(r)
            exact = [p for p in posts if not p["used"] and p["mine"] == mine
                     and p["dj"][0] == r[24]]
            if exact:
                exact[0]["used"] = True
                if _adds_dj(exact[0], r):
                    fills.append((None, None, None, None, None, r[24], r[25], *k,
                                  exact[0]["ident"]))
            else:
                rest.append(r)
        free = [p for p in posts if not p["used"]]                        # 2. the rest
        cands = [[p for p in free if _same_post(p["mine"], _mine(r))
                  and not _decisions_differ(p, r)] for r in rest]
        claims = {id(p): sum(1 for c in cands if p in c) for p in free}
        new, unsure = [], []
        for r, c in zip(rest, cands):
            # two known decisions are two posts, unless the game named one
            # auction for both: a contradiction, kept as evidence
            contra = [p for p in posts if _same_post(p["mine"], _mine(r))
                      and _decisions_differ(p, r) and r[21] is not None
                      and p["mine"][3] == r[21]]
            if contra and not c:
                unsure.append((r, -len(contra)))
            elif not c:
                new.append(r)
            elif len(c) == 1 and claims[id(c[0])] == 1:
                p = c[0]
                if _adds_to(p["mine"], _mine(r)) or _adds_dj(p, r):
                    fills.append((r[22], r[21], r[21], r[23], r[12], r[24], r[25], *k,
                                  p["ident"]))
            else:
                unsure.append((r, len(c)))
        taken = {p["ident"] for p in posts}
        for r in sorted(new, key=lambda r: _order(_mine(r))):
            ident = _ident(r[23], taken)
            taken.add(ident)
            insert.append((*r, ident))
        occurrences: dict = {}
        for r, n in sorted(unsure, key=lambda x: _order(_mine(x[0]))):
            mine = _mine(r)
            occurrence = occurrences.get(mine, 0)
            occurrences[mine] = occurrence + 1
            reason = (f"names decision {r[24]} but its auction id is that of a stored post of"
                      " another decision (contradiction: kept as evidence, not as a post)"
                      if n < 0 else
                      f"may be any of {n} stored posts, or one another logged post"
                      " may also be (identity uncertain: kept as evidence, not as a post)")
            evidence.append((*k, _fingerprint(mine + ((r[24],) if r[24] else ()), occurrence),
                             reason,
                             json.dumps({"post": dict(zip(_FIELDS, r))}), now))
    before = conn.total_changes
    conn.executemany(f"INSERT OR IGNORE INTO my_posts ({_POST_COLUMNS}, ident)"
                     f" VALUES ({','.join('?' * (len(_FIELDS) + 1))})", insert)
    new_posts = conn.total_changes - before
    # T4: the game names the auction a moment after the post: a post
    # imported before that gets its id now (only what it lacked)
    conn.executemany(
        "UPDATE my_posts SET id_match = CASE WHEN auction_id IS NULL AND ? IS NOT NULL"
        " THEN ? ELSE id_match END, auction_id = COALESCE(auction_id, ?),"
        " seq = COALESCE(seq, ?), realm = COALESCE(realm, ?),"
        " decision_id = COALESCE(decision_id, ?), journal = COALESCE(journal, ?)"
        " WHERE region=? AND character=? AND posted_at=? AND item_id=? AND quantity=?"
        " AND unit_price=? AND ident=?",
        [(f[1], f[0], f[2], f[3], f[4], *f[5:]) for f in fills])
    if evidence:
        conn.executemany(
            "INSERT OR IGNORE INTO my_post_collisions (region, character, posted_at, item_id,"
            " quantity, unit_price, fingerprint, reason, detail, imported_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)", evidence)
        log.warning("%d logged post(s) could be any of several stored posts: kept as evidence"
                    " in my_post_collisions", len(evidence))
    if insert or evidence or fills:
        count_collided(conn, sorted(set(by_key)))
    classify_ids(conn)
    return new_posts


def reconcile_collisions(conn) -> dict:
    """PR 5 (database version 22): makes every post that PR 4 kept in
    my_post_collisions a post of its own in my_posts, from every field it
    saved, and marks it reconciled (the row stays). PR 4 kept a post there
    only when it was another post than the stored ones (or one more of
    identical ones in a file), so each is a post; one marked "identity
    uncertain" could be any of several stored posts and stays evidence only.
    Returns counts for the reconciliation report."""
    report = {"posts_before": conn.execute("SELECT COUNT(*) FROM my_posts").fetchone()[0],
              "collisions": 0, "made_posts": 0, "evidence": 0, "already": 0}
    made, marks = [], []
    taken: dict = {}
    for row in conn.execute(
            "SELECT region, character, posted_at, item_id, quantity, unit_price, fingerprint,"
            " reason, detail, imported_at, reconciled FROM my_post_collisions"
            " ORDER BY region, character, posted_at, imported_at, fingerprint").fetchall():
        report["collisions"] += 1
        if row[10]:
            report["already"] += 1
            continue
        if "uncertain" in (row[7] or ""):
            report["evidence"] += 1
            continue
        detail = json.loads(row[8] or "{}")
        post = detail.get("post") or detail    # PR 4: every field under "post"
        r = dict(zip(("region", "character", "posted_at", "item_id", "quantity", "unit_price"),
                     row[:6]))
        values = []
        for f in _FIELDS_V22:
            if f in r:
                values.append(r[f])
            elif f == "imported_at":
                values.append(post.get(f) or row[9])
            elif f == "suffix":
                values.append(post.get(f) or "")
            else:
                values.append(post.get(f))
        k = tuple(row[:6])
        if k not in taken:
            taken[k] = {i for (i,) in conn.execute(
                "SELECT ident FROM my_posts WHERE region=? AND character=? AND posted_at=?"
                " AND item_id=? AND quantity=? AND unit_price=?", k)}
        ident = _ident(post.get("seq"), taken[k])
        taken[k].add(ident)
        made.append((*values, ident))
        marks.append((*k, row[6]))
    conn.executemany(f"INSERT INTO my_posts ({_POST_COLUMNS_V22}, ident)"
                     f" VALUES ({','.join('?' * (len(_FIELDS_V22) + 1))})", made)
    conn.executemany("UPDATE my_post_collisions SET reconciled = 1 WHERE region=? AND"
                     " character=? AND posted_at=? AND item_id=? AND quantity=? AND unit_price=?"
                     " AND fingerprint=?", marks)
    report["made_posts"] = len(made)
    count_collided(conn)
    classify_ids(conn)
    report["posts_after"] = conn.execute("SELECT COUNT(*) FROM my_posts").fetchone()[0]
    return report


def count_collided(conn, keys=None) -> None:
    """collided = the other posts of the key this one could be confused with
    (no post number on one of them or the same number, and no different
    realm) plus the evidence of the key not made a post (None when 0). Then
    its auction id is not trusted: two such posts may have swapped ids, and
    the post number alone does not settle it (each installation or restored
    backup counts on its own). keys: those to count again (all: None)."""
    sql = ("UPDATE my_posts SET collided = NULLIF((SELECT COUNT(*) FROM my_posts o"
           " WHERE o.region = my_posts.region AND o.character = my_posts.character"
           " AND o.posted_at = my_posts.posted_at AND o.item_id = my_posts.item_id"
           " AND o.quantity = my_posts.quantity AND o.unit_price = my_posts.unit_price"
           " AND o.ident <> my_posts.ident"
           " AND (o.seq IS NULL OR my_posts.seq IS NULL OR o.seq = my_posts.seq)"
           " AND (o.realm IS NULL OR my_posts.realm IS NULL OR o.realm = my_posts.realm))"
           " + (SELECT COUNT(*) FROM my_post_collisions c WHERE c.region = my_posts.region"
           " AND c.character = my_posts.character AND c.posted_at = my_posts.posted_at"
           " AND c.item_id = my_posts.item_id AND c.quantity = my_posts.quantity"
           " AND c.unit_price = my_posts.unit_price AND c.reconciled IS NULL), 0)")
    if keys is None:
        conn.execute(sql)
    else:
        conn.executemany(sql + " WHERE region=? AND character=? AND posted_at=? AND item_id=?"
                         " AND quantity=? AND unit_price=?", keys)


BUY_FOR = ("flip", "craft", "list")   # sections of the Broker Buy list (Buy.lua)
LOG_CAP = 500     # Price Broker keeps this many posts / purchases (Core.lua MAX_LOG, Buy.lua)


def log_gaps(conn, db: dict, region: str) -> list[str]:
    """PR 5 (A2-27, A5-12): the postLog or buyLog at the addon's cap whose
    oldest entry is newer than the newest one already stored for its
    characters: the entries in between were dropped in game before the app
    could read them. Call before importing. Nothing is changed."""
    out = []
    for key, table, column, what in (("postLog", "my_posts", "posted_at", "post"),
                                     ("buyLog", "my_buys", "bought_at", "purchase")):
        entries = [e for e in _list(db.get(key)) if isinstance(e, dict) and _num(e.get("at"))]
        if len(entries) < LOG_CAP:
            continue
        chars = sorted({str(e.get("character") or "") for e in entries})
        oldest = min(_num(e["at"]) or 0 for e in entries)
        try:
            newest = conn.execute(
                f"SELECT MAX({column}) FROM {table} WHERE region = ? AND character IN"
                f" ({','.join('?' * len(chars))})", (region, *chars)).fetchone()[0]
        except sqlite3.OperationalError:
            newest = None
        if newest is not None and oldest > newest:
            hours = (oldest - newest) / 3600
            out.append(f"the {what} log is full ({len(entries)}) and starts {hours:.1f} h after"
                       f" the newest {what} imported: the {what}s in between were dropped in game"
                       " before import (/reload more often)")
    return out


def import_broker(conn, db: dict, region: str, now: float | None = None) -> tuple[int, int]:
    """Stores the new posts of the postLog and the purchases of the buyLog
    (my_buys, the cost of your holdings) and replaces the inventory of the
    characters the file has. Returns (new posts, inventory rows)."""
    now = int(now or time.time())
    rows = []
    for e in _list(db.get("postLog")):
        if not isinstance(e, dict) or e.get("status", "posted") != "posted":
            continue
        at, item, qty, unit = (_num(e.get("at")), _num(e.get("itemID")),
                               _num(e.get("quantity")), _num(e.get("unitPrice")))
        if not (at and item and qty and unit and e.get("character")):
            continue
        dur = DURATION_HOURS.get(_num(e.get("duration")) or 0)
        state = e.get("ahState")
        rows.append((region, str(e["character"]), at, item, str(e.get("suffix") or ""),
                     e.get("name"), qty, unit, dur, _num(e.get("deposit")),
                     _num(e.get("suggested")), e.get("market"), e.get("realm"), now,
                     _num(e.get("lowest")), _num(e.get("others")),
                     str(state) if state else None, _num(e.get("appPrice")),
                     _num(e.get("sellWithin")),
                     str(e["priceMode"]) if e.get("priceMode") else None,
                     1 if e.get("commodity") else 0, _num(e.get("auctionID")),
                     str(e["idMatch"]) if e.get("idMatch") else None, _num(e.get("seq")),
                     # PR 6: the decision the addon wrote into the entry, and whether
                     # its journal was recording (review P0-18, P1-21)
                     str(e["decision"]) if e.get("decision") else None, _num(e.get("journal"))))
    new = 0
    if rows:
        with addon_tx(conn):  # addon.db only
            new = store_posts(conn, rows, now)
    buys = []
    for e in _list(db.get("buyLog")):
        if not isinstance(e, dict):
            continue
        at, item, qty, unit = (_num(e.get("at")), _num(e.get("itemID")),
                               _num(e.get("quantity")), _num(e.get("unitPrice")))
        if not (at and item and qty and unit):
            continue
        # PR 5 (A4-17): the section of the buy list it was bought from
        buy_for = str(e["source"]) if e.get("source") in BUY_FOR else None
        # report 45 B2a: the purchase's id (at = the time of Confirm, resolvedAt = the answer)
        uid = str(e["id"]) if e.get("id") else None
        # the time of Confirm, as every app version stores it: an older app
        # importing the same file finds the row (R-07)
        bought_at = at
        buys.append((region, e.get("market"), str(e.get("character") or ""), bought_at, item,
                     str(e.get("suffix") or ""), qty, unit, "buy tab", _num(e.get("resell")),
                     buy_for, uid, str(e["intentId"]) if e.get("intentId") else None,
                     1 if (uid and e.get("auto")) else (0 if uid else None), at if uid else None,
                     _num(e.get("total")) if uid else None))
    if buys:
        from . import autospend
        with addon_tx(conn):  # addon.db only
            fresh: list = []
            batch: dict = {}
            for b in buys:
                uid = b[11]
                if uid:
                    # content = item, units, price, suffix, auto, time of Confirm:
                    # the same id at another time is a reused id (a restored file)
                    content = (b[4], b[6], b[7], b[5], b[13], b[14])
                    old = conn.execute("SELECT item_id, quantity, unit_price, suffix, auto,"
                                       " sent_at FROM my_buys WHERE region=? AND buy_uid=?",
                                       (region, uid)).fetchone()
                    first = tuple(old) if old else batch.get(uid)
                    if first is not None:
                        if first != content:
                            autospend.record_conflict(conn, region, uid, now, content)
                        continue      # stored once by its id (a repeated or reordered import)
                    batch[uid] = content
                    # third review P2-4: the same purchase imported earlier without
                    # its id (an older app, or after going back to one) is adopted,
                    # never stored a second time. The older app stored bought_at =
                    # the time of Confirm.
                    adopted = conn.execute(
                        "UPDATE my_buys SET buy_uid=?, intent_id=?, auto=?, sent_at=?, total=?,"
                        " bought_at=? WHERE rowid = (SELECT rowid FROM my_buys WHERE region=?"
                        " AND character=? AND bought_at=? AND item_id=? AND suffix=?"
                        " AND quantity=? AND unit_price=? AND source=? AND paper=0"
                        " AND buy_uid IS NULL LIMIT 1)",
                        (uid, b[12], b[13], b[14], b[15], b[3], region, b[2], b[14], b[4],
                         b[5], b[6], b[7], b[8])).rowcount
                    if adopted:
                        continue
                    # two purchases with ids sharing the old key (same second, item,
                    # units, price): the later one takes the next free second (R-07)
                    b = b[:3] + (autospend.free_second(conn, (b[0], b[2], b[3], b[4], b[6], b[7],
                                                              b[8])),) + b[4:]
                fresh.append(b)
                conn.execute(
                    "INSERT OR IGNORE INTO my_buys (region, market, character, bought_at, item_id,"
                    " suffix, quantity, unit_price, source, paper, target_price, buy_for,"
                    " buy_uid, intent_id, auto, sent_at, total)"
                    " VALUES (?,?,?,?,?,?,?,?,?,0,?,?,?,?,?,?,?)", b)
            # purchases imported before PR 5 get what they were for (nothing else changes)
            conn.executemany(
                "UPDATE my_buys SET buy_for = ? WHERE region=? AND character=? AND bought_at=?"
                " AND item_id=? AND quantity=? AND unit_price=? AND source=? AND buy_for IS NULL",
                [(b[10], b[0], b[2], b[3], b[4], b[6], b[7], b[8]) for b in fresh if b[10]])
    if isinstance(db.get("autoIncident"), dict):
        from . import autospend
        with addon_tx(conn):
            autospend.note_incident(conn, region, db["autoIncident"], now)
    audits = [e for e in _list(db.get("buyAudit")) if isinstance(e, dict) and _num(e.get("at"))]
    if audits:
        from . import autospend
        with addon_tx(conn):
            for e in audits:
                autospend.import_audit(conn, region, e)
    tries = []
    for e in _list(db.get("buyTries")):
        if not isinstance(e, dict):
            continue
        at, item = _num(e.get("at")), _num(e.get("itemID"))
        if not (at and item and e.get("result")):
            continue
        tries.append((region, str(e.get("character") or ""), at, item,
                      str(e.get("suffix") or ""), e.get("market"), str(e["result"]),
                      e.get("kind"), _num(e.get("dataAt")), _num(e.get("maxPrice"))))
    if tries:
        with addon_tx(conn):  # addon.db only (F1: the fill rate of flips)
            conn.executemany(
                "INSERT OR IGNORE INTO my_buy_tries (region, character, tried_at, item_id,"
                " suffix, market, result, kind, data_at, max_price)"
                " VALUES (?,?,?,?,?,?,?,?,?,?)", tries)
    inv_rows = []
    chars = []
    gold = []
    inventory = db.get("inventory")
    if isinstance(inventory, dict):
        for char, data in inventory.items():
            if not isinstance(data, dict):
                continue
            chars.append(str(char))
            updated = _num(data.get("updatedAt")) or now
            if _num(data.get("money")) is not None:
                gold.append((region, str(char), _num(data.get("money")), updated))
            for it in _list(data.get("items")):
                if not isinstance(it, dict):
                    continue
                item, count = _num(it.get("itemID")), _num(it.get("count"))
                if not item or not count:
                    continue
                inv_rows.append((region, str(char), data.get("realm"), data.get("market"), item,
                                 str(it.get("suffix") or ""), it.get("name"),
                                 str(it.get("location") or "bags"), count, updated))
    if chars:
        with addon_tx(conn):  # addon.db only
            conn.executemany("DELETE FROM my_inventory WHERE region=? AND character=?",
                             [(region, c) for c in chars])
            conn.executemany(
                "INSERT INTO my_inventory (region, character, realm, market, item_id, suffix,"
                " name, location, count, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)"
                " ON CONFLICT (region, character, item_id, suffix, location)"
                " DO UPDATE SET count = count + excluded.count", inv_rows)
            conn.executemany("INSERT OR REPLACE INTO my_gold VALUES (?,?,?,?)", gold)
    return new, len(inv_rows)


STATUS_KEY = "broker_file_status"



JOURNAL_RETRY_KEY = "journal_retry_mtime"


def _import_journal(db, f, mtime, raw, region, status) -> list[str]:
    """Import the decision journal of one Price Broker file.

    It never stops the other imports. When it fails, the file's time is kept
    under JOURNAL_RETRY_KEY so the next check imports the journal again even if
    the file has not changed (the records stay in game: they are not acked).
    """
    from . import decisionjournal
    key = f"{JOURNAL_RETRY_KEY}:{f}"
    try:
        # its own transaction: a failed import leaves no half rows behind
        journal = decisionjournal.import_journal(db.conn, raw, region)
        status["journal"] = journal.as_dict()
        notes = list(journal.warnings)
        db.conn.execute("DELETE FROM meta WHERE key=?", (key,))
    except Exception as exc:  # the records stay in game (no ack)
        log.warning("%s: decision journal not imported: %s", f.name, exc)
        notes = [f"not imported ({exc}); the records stay in game and the import "
                 "is tried again at the next check"]
        db.conn.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (key, mtime))
    for line in notes:
        log.warning("%s: decision journal: %s", f.name, line)
    return notes


def _import_evidence(db, f, mtime, raw, data, read_error=None) -> dict:
    """10G.2-A: the diagnostic rings of the file as evidence (evidence.py),
    with a processing state of its own (PR 125 review P0-91): a failure rolls
    back only the evidence rows, is recorded with the file, and is tried again
    on the same file at the next check; the other imports are not touched.
    Committed here, apart from the other imports of the file."""
    from . import evidence
    result = evidence.import_saved_file(db.conn, f, mtime, data, raw, read_error)
    db.conn.commit()
    _import_test_center(db, f, mtime, raw, data, read_error)
    if result["status"] != "ok":
        log.warning("%s: trace evidence not imported (%s, attempt %s): %s", f.name,
                    result["status"], result["attempts"], result["error"])
    else:
        for ring, r in result["rings"].items():
            if r.get("possible_loss"):
                log.warning("%s: %s: possible loss of trace rows (%s)", f.name, ring,
                            r["continuity"])
    return result


def _import_test_center(db, f, mtime, raw, data, read_error=None) -> dict | None:
    """10G.2-B: the guided Test Center's evidence (testcenter.py), with its
    own processing state and transaction; a failure is recorded, retried and
    never stops the other imports."""
    from . import testcenter
    try:
        if not testcenter.due(db.conn, str(f), mtime):
            return None
        result = testcenter.import_saved_file(db.conn, f, mtime, data, raw, read_error)
        db.conn.commit()
        try:   # 10G.2-D: the history of the 7 sync states (states 3 and 4)
            from . import synchealth
            synchealth.record_import(db.conn, f, result, mtime, data)
            db.conn.commit()
        except Exception as exc:  # the history must never stop an import
            log.warning("%s: sync history not recorded: %s", f.name, exc)
            db.conn.rollback()
    except Exception as exc:  # an older database or a locked one: tried at the next check
        log.warning("%s: Test Center evidence not imported: %s", f.name, exc)
        db.conn.rollback()
        return None
    if result["status"] != "ok":
        log.warning("%s: Test Center evidence not imported (%s, attempt %s): %s", f.name,
                    result["status"], result["attempts"], result["error"])
    elif result.get("conflicts") or result.get("run_conflicts"):
        log.warning("%s: Test Center evidence: %s conflicting record(s), kept apart", f.name,
                    result["conflicts"] + result["run_conflicts"])
    return result


def _note_missing_files(db, files) -> None:
    """A saved file whose evidence was imported before but that is no longer
    found is a read failure (P0-91b): its earlier evidence is kept, never
    shown as verified from a file that cannot be read now."""
    from . import evidence
    try:
        known = [p for (p,) in db.conn.execute(
            "SELECT path FROM ev_file_state WHERE read_error IS NULL")]
    except Exception:  # an older database: nothing to note
        return
    present = {str(f) for f in files}
    for path in known:
        if path not in present:
            evidence.record_read_failure(db.conn, Path(path), "the file was not found at the"
                                         " last check")
    # the same for the Test Center import (review P1-101, as P0-91b)
    from . import testcenter
    try:
        tc_known = [p for (p,) in db.conn.execute(
            "SELECT path FROM tc_file_state WHERE read_error IS NULL")]
    except Exception:  # an older database
        tc_known = []
    for path in tc_known:
        if path not in present:
            testcenter.record_read_failure(db.conn, Path(path), "the file was not found at the"
                                           " last check")
            try:   # 10G.2-D: one history row per change of failure, not per check
                from . import synchealth
                synchealth.record_import(db.conn, path, None,
                                         error="the file was not found at the last check")
            except Exception as exc:  # never stops the check
                log.warning("Sync history not recorded for %s: %s", path, exc)
    db.conn.commit()


def check(addons_path: str, saved_path: str, db_path: Path, region: str) -> str:
    """Reads every PriceBrokerForever.lua that changed (by modification time)
    and imports it. Returns a line for the log ("" when nothing changed).
    What it found is kept in meta (STATUS_KEY) for the Portfolio page."""
    from .history import HistoryDB

    files = broker_files(addons_path, saved_path)
    db = HistoryDB(db_path)
    try:
        status = _load_status(db.get_meta(STATUS_KEY))
        status.update(checked_at=int(time.time()), files=[str(f) for f in files])
        posts = inv = gold_rows = 0
        read = 0
        for f in files:
            try:
                mtime = str(f.stat().st_mtime_ns)
                unchanged = mtime == db.get_meta(f"broker_file_mtime:{f}")
                # PR 6 review (P1-21): a journal import that failed is tried
                # again on the same file; the other imports are not repeated
                retry = unchanged and db.get_meta(f"{JOURNAL_RETRY_KEY}:{f}") == mtime
                # PR 125 review (P0-91): the evidence has its own state, so a
                # failed or never-run evidence import (an upgrade) is done on
                # a file the other imports already processed
                from . import evidence
                ev_due = evidence.due(db.conn, str(f), mtime)
                from . import testcenter
                tc_due = testcenter.due(db.conn, str(f), mtime)
                if unchanged and not retry and not ev_due and not tc_due:
                    continue
                data = f.read_bytes()
            except OSError as exc:
                log.info("Could not read %s: %s", f, exc)
                # PR 125 review (P0-91b): shown in the Validation Center, apart
                # from the last successful import of that file
                try:
                    from . import evidence
                    evidence.record_read_failure(db.conn, f, str(exc))
                    from . import testcenter
                    testcenter.record_read_failure(db.conn, f, str(exc))
                    from . import synchealth
                    synchealth.record_import(db.conn, f, None, error=str(exc))
                    db.conn.commit()
                except Exception as err:  # evidence state must never stop the check
                    log.warning("Could not record the read failure of %s: %s", f, err)
                continue
            if unchanged:
                raw, read_error = None, None
                try:
                    raw, _gold = read_broker_file(data)
                except Exception as exc:  # a bad file must not stop the app
                    log.warning("Could not read %s again: %s", f, exc)
                    read_error = str(exc)
                if retry and raw is not None:
                    notes = _import_journal(db, f, mtime, raw, region, status)
                    if notes:
                        status["warnings"] = list(status.get("warnings") or []) + [
                            "decision journal: " + w for w in notes]
                    db.conn.commit()
                if ev_due:
                    _import_evidence(db, f, mtime, raw, data, read_error)
                elif tc_due:
                    _import_test_center(db, f, mtime, raw, data, read_error)
                continue
            raw, read_error, ok = None, None, False
            try:
                raw, gold = read_broker_file(data)
            except Exception as exc:  # a bad file must not stop the app
                log.warning("Could not import %s: %s", f, exc)
                status["error"] = f"{f.name}: {exc}"
                read_error = str(exc)
            if raw is not None:
                try:
                    warnings = log_gaps(db.conn, raw, region)
                    for line in warnings:
                        log.warning("%s: %s", f.name, line)
                    status["warnings"] = warnings
                    p, i = import_broker(db.conn, raw, region)
                    # PR 6: the decision journal (after the posts, to link them)
                    notes = _import_journal(db, f, mtime, raw, region, status)
                    if notes:
                        status["warnings"] = warnings + ["decision journal: " + w for w in notes]
                    from . import crafting, goldledger
                    status["recipes"] = crafting.import_game(db.conn, raw)
                    gold_new = goldledger.import_gold(db.conn, gold, region)
                    gold_rows += gold_new
                    status["gold_characters"] = len((gold or {}).get("chars") or {}) \
                        if isinstance((gold or {}).get("chars"), dict) else 0
                    if gold_new:
                        status["gold_imported_at"] = int(time.time())
                    ok = True
                except Exception as exc:  # a bad file must not stop the app
                    log.warning("Could not import %s: %s", f, exc)
                    status["error"] = f"{f.name}: {exc}"
                    # nothing half-imported is committed with the evidence below;
                    # the whole file is read again at the next check (no mtime kept)
                    db.conn.rollback()
            if ok and raw is not None:
                posts += p
                inv += i
                read += 1
                status.update(imported_at=int(time.time()), file=str(f), error="",
                              posts=len(_list(raw.get("postLog"))),
                              buys=len(_list(raw.get("buyLog"))),
                              characters=len(raw.get("inventory") or {})
                              if isinstance(raw.get("inventory"), dict) else 0,
                              has_inventory=isinstance(raw.get("inventory"), dict))
                db.set_meta(f"broker_file_mtime:{f}", mtime)
                db.conn.commit()
            # the evidence after the other imports are committed, in its own
            # transaction, also when they failed (P0-91)
            if ev_due:
                _import_evidence(db, f, mtime, raw, data, read_error)
            elif tc_due:
                _import_test_center(db, f, mtime, raw, data, read_error)
        _note_missing_files(db, files)
        db.set_meta(STATUS_KEY, json.dumps(status))
        if posts:
            from .history import mark_own_results, write_tx
            with write_tx(db.conn):
                mark_own_results(db.conn, posts)
        if not read:
            return ""
        text = (f"Price Broker file: {posts} new post(s) of yours, {inv} item(s) in your"
                f" bags, bank and mail, {gold_rows} new gold change(s).")
        if status.get("warnings"):
            text += " Warning: " + "; ".join(status["warnings"]) + "."
        return text
    finally:
        db.close()


def _load_status(text: str | None) -> dict:
    try:
        value = json.loads(text or "{}")
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def status_text(text: str | None, now: float | None = None) -> str:
    """What the app knows about the Price Broker Forever file, in one sentence
    (shown on the Portfolio page)."""
    from . import preview
    from .fmt import duration
    st = _load_status(text)
    now = now or time.time()
    if preview.active() and not st.get("imported_at"):
        # delta review 24-12, P2-1: no folder to set and no check in preview
        return preview.GAME_FILES_OFF
    if not st:
        return ("The Price Broker Forever file has not been looked for yet: set the AddOns folder"
                " in Settings, Files and addons (it is checked every 5 minutes).")
    if not st.get("files"):
        return ("No PriceBrokerForever.lua found in WoW's SavedVariables yet. Install Price"
                " Broker Forever (Settings, Files and addons), log in and type /reload: WoW"
                " writes the file then.")
    if st.get("error"):
        return f"The Price Broker Forever file could not be read: {st['error']}"
    if not st.get("imported_at"):
        return "Price Broker Forever file found; it is read at the next check (every 5 minutes)."
    parts = [f"Price Broker Forever file read {duration(now - st['imported_at'])} ago:"
             f" {st.get('posts', 0)} posts, {st.get('buys', 0)} purchases"]
    if st.get("has_inventory"):
        parts.append(f"inventory of {st.get('characters', 0)} character(s)")
    else:
        parts.append("no inventory yet (needs Price Broker Forever 1.1.1 or newer, then"
                     " /reload)")
    if preview.active():
        return ", ".join(parts) + f" (in the copy). {preview.GAME_FILES_OFF}"
    return ", ".join(parts) + ". WoW writes the file only on /reload or logout."


# ---------------------------------------------------------------- cases
@dataclass
class Case:
    item_id: int
    suffix: str
    posted_at: int
    unit_price: int
    quantity: int
    listing: int | None        # listing hours (None: not known)
    sold_after: float | None   # hours from posting to the sale (None: not sold)
    ended_after: float | None  # hours from posting to its end (expired / cancelled)
    weight: float = 1.0
    source: str = "post"

    def end_at(self) -> int | None:
        """Unix time the result was known (sold or ended), None when not known."""
        hours = self.sold_after if self.sold_after is not None else self.ended_after
        return None if hours is None else self.posted_at + int(hours * 3600)

    def outcome(self, h: int) -> float | None:
        """1 sold within h hours, 0 not, None unknown (ended early: censored)."""
        if self.sold_after is not None and self.sold_after <= h + 0.25:
            return 1.0
        if self.sold_after is not None:
            return 0.0
        if self.ended_after is not None and self.ended_after >= h - 0.25:
            return 0.0   # it was listed the whole h hours and did not sell
        return None      # ended (cancelled / expired) before h: censored


def _weight(posted_at: int, now: int) -> float:
    age_d = max(0.0, (now - posted_at) / 86400)
    return OWN_WEIGHT * 0.5 ** (age_d / OWN_HALF_LIFE_D)


def cases(conn, region: str, houses, now: int, keys: set | None = None) -> list[Case]:
    """Your auctions of the last OWN_DAYS days in these houses with a known
    outcome. keys: only these (item_id, suffix)."""
    houses = tuple(houses)
    since = now - OWN_DAYS * 86400
    marks = ",".join("?" * len(houses))
    out: list[Case] = []
    try:
        mails = conn.execute(
            "SELECT rowid, character, received_at, outcome, item_id, quantity, unit_price,"
            " auction_id FROM my_auction_results WHERE region=? AND received_at >= ?"
            f" AND (house_id IN ({marks}) OR house_id IS NULL) AND item_id IS NOT NULL",
            (region, since, *houses)).fetchall()
        posts = conn.execute(
            "SELECT character, posted_at, item_id, suffix, quantity, unit_price, duration_h,"
            f" {TRUSTED_ID} FROM my_posts WHERE region=? AND posted_at >= ? ORDER BY posted_at",
            (region, since)).fetchall()
    except sqlite3.OperationalError:
        return []
    houses_of_char = _houses_of_characters(conn, region)
    used_auctions: set = set()
    for post, pick in pair_cases(posts, mails, houses_of_char, houses, keys):
        char, at, item, sfx, qty, unit, dur, post_id = post
        if pick[4]:
            used_auctions.add(pick[4])
        hours = max(0.0, (pick[1] - at) / 3600)
        out.append(Case(item, sfx or "", at, unit, qty, dur,
                        hours if pick[2] == "sold" else None,
                        hours if pick[2] != "sold" else None, _weight(at, now), "post"))
    # sales of yours seen through the API (posted without Price Broker)
    try:
        rows = conn.execute(
            "SELECT r.auction_id, a.item_id, COALESCE(a.suffix, ''), a.first_seen,"
            " a.unit_price, a.start_quantity, r.received_at FROM my_auction_results r"
            " JOIN auctions a ON a.region = r.region AND a.house_id = r.house_id"
            " AND a.auction_id = r.auction_id WHERE r.region=? AND r.outcome='sold'"
            f" AND r.house_id IN ({marks}) AND r.received_at >= ?",
            (region, *houses, since)).fetchall()
    except sqlite3.OperationalError:
        rows = []
    for auction_id, item, sfx, first, unit, qty, rat in rows:
        if auction_id in used_auctions or not unit or not qty or not first:
            continue
        if keys is not None and (item, sfx) not in keys:
            continue
        out.append(Case(item, sfx, first, unit, qty, None, max(0.0, (rat - first) / 3600),
                        None, _weight(first, now), "api"))
    return out


def pair_cases(posts, mails, houses_of_char=None, houses=None, keys=None) -> list:
    """The pairing of `cases` (one mail per post: same character, item and
    quantity, the post's own auction id first, else the first mail in its
    window; no suffix), as a pure function so that PR 9 can compare it with
    the unified engine (outcomes.py) on the same data. posts: (character,
    posted_at, item_id, suffix, quantity, unit_price, duration_h, trusted
    auction id) in time order; mails: (rowid, character, received_at,
    outcome, item_id, quantity, unit_price, auction_id). Returns (post, pick)
    with pick = [rowid, received_at, outcome, unit_price, auction_id, True]."""
    slack = MATCH_SLACK_H * 3600
    by_key: dict = {}
    for rowid, char, at, outcome, item, qty, unit, auction_id in mails:
        by_key.setdefault((char.lower(), item, qty), []).append(
            [rowid, at, outcome, unit, auction_id, False])
    wanted = set(houses) if houses is not None else None
    out = []
    for post in posts:
        char, at, item, sfx, qty, unit, dur, post_id = post
        if keys is not None and (item, sfx or "") not in keys:
            continue
        hs = (houses_of_char or {}).get(char.lower())
        if wanted is not None and hs is not None and not hs & wanted:
            continue  # posted in another market
        cands = by_key.get((char.lower(), item, qty), [])
        limit = at + (dur or 24) * 3600 + slack
        # T4: the mail of the post's own auction first (same auction id)
        pick = next((m for m in cands if post_id and m[4] == post_id and not m[5]), None)
        for m in ([] if pick is not None else cands):
            rowid, rat, outcome, munit, auction_id, taken = m
            if taken or rat < at - 600 or rat > limit:
                continue
            if outcome == "sold" and munit and abs(munit - unit) > max(1, unit * 0.002):
                continue
            pick = m
            break
        if pick is None:
            continue
        pick[5] = True
        out.append((post, pick))
    return out


def _houses_of_characters(conn, region: str) -> dict:
    out: dict = {}
    try:
        for char, house in conn.execute(
                "SELECT DISTINCT character, api_house_id FROM addon_scans WHERE region=?"
                " AND api_house_id IS NOT NULL", (region,)):
            if char:
                out.setdefault(char.lower(), set()).add(house)
    except sqlite3.OperationalError:
        pass
    return out


def raw_chances(conn, region: str, houses, model: sm.Model, case: Case) -> dict:
    """{horizon: (raw chance the model gave when the auction was posted, outcome)}."""
    houses = tuple(houses)
    hour = case.posted_at // 3600
    series = sm.Series(model.series.demand, model.series.posts, model.series.covered, hour,
                       model.series.first_hour)
    marks = ",".join("?" * len(houses))
    ahead = conn.execute(
        "SELECT COALESCE(SUM(quantity), 0) FROM auctions INDEXED BY ix_auctions_item"
        f" WHERE region=? AND house_id IN ({marks})"
        " AND item_id=? AND COALESCE(suffix, '')=? AND first_seen < ? AND last_seen >= ?"
        " AND unit_price <= ?", (region, *houses, case.item_id, case.suffix, case.posted_at,
                                 case.posted_at, case.unit_price)).fetchone()[0]
    past = sm.Model(series, sm.Book([case.unit_price - 1], [0, ahead]) if ahead
                    else sm.Book([], [0]), model.p50)
    out = {}
    for h in sm.HORIZONS:
        y = case.outcome(h)
        if y is None:
            continue
        out[h] = (past.prob(case.unit_price, case.quantity, h, raw=True), y)
    return out


# ---------------------------------------------------------------- fitting
def fit_offset(obs: list[tuple[float, float, float]], sigma: float,
               base: float = 0.0) -> float:
    """MAP log-odds offset d: maximise
        sum w [y log s(l + base + d) + (1 - y) log(1 - s(l + base + d))] - d^2 / (2 sigma^2)
    over (l = logit of the calibrated chance, y, w). Newton steps."""
    if not obs:
        return 0.0
    d = 0.0
    inv = 1 / (sigma * sigma)
    for _ in range(30):
        g = -d * inv
        hss = -inv
        for l, y, w in obs:
            p = sm.logistic(l + base + d)
            g += w * (y - p)
            hss -= w * p * (1 - p)
        step = g / hss
        d -= step
        d = max(-6.0, min(6.0, d))
        if abs(step) < 1e-6:
            break
    return d


def recal_points(conn, region: str, scope: str) -> dict:
    """{horizon: Recal} stored for a market."""
    out = {}
    try:
        for h, pts in conn.execute("SELECT horizon, points FROM kpi_recal WHERE region=? AND"
                                   " scope=?", (region, scope)):
            out[h] = sm.Recal([tuple(p) for p in json.loads(pts)])
    except (sqlite3.OperationalError, ValueError):
        pass
    return out


def offsets(conn, region: str, scope: str) -> dict:
    """{(item_id, suffix) or (-1, ''): (delta, cases, sold, expected)}."""
    try:
        return {(i, s): (d, c, so, e) for i, s, d, c, so, e in conn.execute(
            "SELECT item_id, suffix, delta, cases, sold, expected FROM kpi_own_offsets"
            " WHERE region=? AND scope=?", (region, scope))}
    except sqlite3.OperationalError:
        return {}


def apply_to(model: sm.Model, recal: dict, offs: dict, key) -> None:
    """Sets the corrections of a market (and of the item) on its model."""
    from . import analysis
    model.recal = recal if analysis.USE_ISOTONIC else {}
    market = offs.get((-1, ""), (0.0,))[0]
    item = offs.get(tuple(key), (0.0,))[0]
    model.offset = market + item


def correct(conn, region: str, scope: str, houses, models: dict, now: int) -> dict:
    """Fits the isotonic maps (API + own cases) and the own offsets of a market
    and sets them on the models. Returns {key: (cases, sold, expected, offset)}."""
    from . import analysis
    houses = tuple(houses)
    own = cases(conn, region, houses, now, set(models))
    obs: dict = {h: [] for h in sm.HORIZONS}       # (p_raw, y, w) of own cases
    per_item: dict = {}
    stamps: list = []          # (posted at, h, p_raw, y, end): T1 by week
    for c in own:
        model = models.get((c.item_id, c.suffix))
        if model is None:
            continue
        for h, (p, y) in raw_chances(conn, region, houses, model, c).items():
            obs[h].append((p, y, c.weight))
            per_item.setdefault((c.item_id, c.suffix), []).append((h, p, y, c.weight))
            stamps.append((c.posted_at, h, p, y, c.end_at()))
    # 1. the correction per horizon, chosen out of sample (quant review 2):
    #    API cases (weight 1) + own cases; and maybe the hazard model (5)
    from . import holdout
    api_cases = holdout.load(conn, region, scope)
    choice = holdout.choose(api_cases, obs, analysis.ISOTONIC_MIN_CASES)
    holdout.write(conn, region, scope, choice, now)
    recal: dict = dict(choice.recal)
    api_n: dict = {}
    for api_case in api_cases:
        for h in api_case["p"]:
            api_n[h] = api_n.get(h, 0) + 1
    rows = [(region, scope, h, now, json.dumps([[rc.xs[i], rc.ys[i]] for i in range(len(rc.xs))]),
             api_n.get(h, 0), len(obs[h])) for h, rc in recal.items()]
    with conn:
        conn.execute("DELETE FROM kpi_recal WHERE region=? AND scope=?", (region, scope))
        conn.executemany("INSERT INTO kpi_recal VALUES (?,?,?,?,?,?,?)", rows)
    use = recal if analysis.USE_ISOTONIC else {}

    def calibrated(h, p):
        rc = use.get(h)
        return rc(p) if rc else p

    # 2. offsets: the market, then each item on top of it
    all_obs = [(sm.logit(calibrated(h, p)), y, w) for h, p, y, w in
               (x for v in per_item.values() for x in v)]
    d_market = fit_offset(all_obs, SIGMA_MARKET) if all_obs else 0.0
    off_rows = []
    out = {}
    if all_obs:
        off_rows.append((region, scope, -1, "", d_market, sum(w for _, _, w in all_obs),
                         sum(w * y for _, y, w in all_obs),
                         sum(w * sm.logistic(l) for l, _, w in all_obs), now))
    for key, items in per_item.items():
        o = [(sm.logit(calibrated(h, p)), y, w) for h, p, y, w in items]
        d = fit_offset(o, SIGMA_ITEM, base=d_market)
        n = sum(w for _, _, w in o)
        sold = sum(w * y for _, y, w in o)
        expected = sum(w * sm.logistic(l) for l, _, w in o)
        off_rows.append((region, scope, key[0], key[1], d, n, sold, expected, now))
        out[key] = (n / OWN_WEIGHT if OWN_WEIGHT else n, sold / OWN_WEIGHT if OWN_WEIGHT
                    else sold, expected / OWN_WEIGHT if OWN_WEIGHT else expected, d_market + d)
    with conn:
        conn.execute("DELETE FROM kpi_own_offsets WHERE region=? AND scope=?", (region, scope))
        conn.executemany("INSERT INTO kpi_own_offsets VALUES (?,?,?,?,?,?,?,?,?)", off_rows)
    offs = {(r[2], r[3]): (r[4], r[5], r[6], r[7]) for r in off_rows}
    hazard = choice.hazard if analysis.USE_ISOTONIC else None
    for key, model in models.items():
        apply_to(model, recal, offs, key)
        model.survival = hazard
    write_promised(conn, region, scope, own, stamps, calibrated, d_market, now,
                   journal_promises(conn, region, own), promise_horizon(conn, region))
    from . import backtest, markets
    backtest.write_ab(conn, region, scope, own, sm.cut_of(markets.faction_of(scope)), now)
    return out


JOURNAL_MATCH = 0.02   # a post counts as following the journal within this share of its price


def journal_promises(conn, region: str, own: list) -> dict:
    """Quant review 2: {index of the case in `own`: chance to sell within
    8 h promised when it was posted}: the newest rec_journal row of the item
    from the 24 hours before the post, when the post price is the
    recommended one (within JOURNAL_MATCH)."""
    out: dict = {}
    for i, c in enumerate(own):
        try:
            row = conn.execute(
                "SELECT rec_price, rec_prob_8h FROM rec_journal WHERE region=? AND item_id=?"
                " AND suffix=? AND at <= ? AND at >= ? ORDER BY at DESC LIMIT 1",
                (region, c.item_id, c.suffix, c.posted_at, c.posted_at - 86400)).fetchone()
        except sqlite3.OperationalError:
            return {}
        if row and row[0] and row[1] is not None \
                and abs(c.unit_price - row[0]) <= JOURNAL_MATCH * row[0]:
            out[i] = float(row[1])
    return out


def promise_horizon(conn, region: str) -> int:
    """The horizon of the Checks tile: PROMISE_HORIZON, else the "Sell within"
    you used most in Price Broker (2 / 8 / 24) in the last OWN_DAYS, else 8."""
    if PROMISE_HORIZON in sm.HORIZONS:
        return int(PROMISE_HORIZON)
    try:
        row = conn.execute(
            "SELECT sell_within, COUNT(*) n FROM my_posts WHERE region=? AND posted_at >= ?"
            " AND sell_within IN (2, 8, 24) GROUP BY sell_within ORDER BY n DESC, sell_within"
            " DESC LIMIT 1", (region, int(time.time()) - OWN_DAYS * 86400)).fetchone()
    except sqlite3.OperationalError:
        row = None
    return int(row[0]) if row else 8


def offsets_before(stamps: list, calibrated, weights: list | None = None) -> list[float]:
    """Quant review 2 for the promise: for each stamp, the market offset fitted
    only on the results known before it was posted (end < posted at), so an
    auction never corrects its own promise. 0 while none is known."""
    known = sorted(((st[4], sm.logit(calibrated(st[1], st[2])), st[3],
                     weights[i] if weights else 1.0)
                    for i, st in enumerate(stamps) if st[4] is not None), key=lambda x: x[0])
    out: list[float] = []
    cache: dict = {}
    for st in stamps:
        n = 0
        while n < len(known) and known[n][0] < st[0]:
            n += 1
        if n not in cache:
            cache[n] = fit_offset([(l, y, w) for _, l, y, w in known[:n]], SIGMA_MARKET) \
                if n else 0.0
        out.append(cache[n])
    return out


def promised_rows(own: list, stamps: list, calibrated, d_market: float,
                  journal: dict | None = None, horizon: int = 8) -> list:
    """T1: (part, cases, chance promised, share sold, detail) per horizon and,
    for the tile's horizon, per week of posting (the last 8): the chance the
    app gives to each of your past auctions with the data from before it was
    posted (its corrections) against whether it sold in time. With
    PROMISE_OUT_OF_SAMPLE the market offset of each auction is fitted only on
    the results known when it was posted, else the offset of now (d_market,
    fitted on these same auctions). Not weighted: every auction counts once.
    stamps: (posted at, horizon, raw chance, sold 0/1, end) of each case."""
    by_h: dict = {}
    weeks: dict = {}
    offs = offsets_before(stamps, calibrated) if PROMISE_OUT_OF_SAMPLE else None
    for i, st in enumerate(stamps):
        at, h, p, y = st[:4]
        d = offs[i] if offs is not None else d_market
        promised = sm.logistic(sm.logit(calibrated(h, p)) + d)
        by_h.setdefault(h, []).append((p, promised, y))
        if h == horizon:
            weeks.setdefault(time.strftime("%G-W%V", time.gmtime(at)), []).append((promised, y))
    rows: list[tuple] = []
    for h in sorted(by_h):
        v = by_h[h]
        n = len(v)
        detail = {"raw": sum(x[0] for x in v) / n,
                  "out_of_sample": bool(PROMISE_OUT_OF_SAMPLE)}
        if h == horizon:
            detail["main"] = True
            hours = sorted(c.sold_after for c in own if c.sold_after is not None)
            if hours:
                detail["median_hours_to_sell"] = hours[len(hours) // 2]
        rows.append((f"{h}h", n, sum(x[1] for x in v) / n, sum(x[2] for x in v) / n,
                     json.dumps(detail)))
    # the promise in force when you posted (the journal), against what happened
    jv = [(p, y) for i, p in (journal or {}).items()
          if (y := own[i].outcome(8)) is not None]
    if jv:
        rows.append(("8h journal", len(jv), sum(p for p, _ in jv) / len(jv),
                     sum(y for _, y in jv) / len(jv), None))
    for week in sorted(weeks)[-8:]:
        v = weeks[week]
        rows.append((f"week {week}", len(v), sum(x[0] for x in v) / len(v),
                     sum(x[1] for x in v) / len(v), None))
    return rows


def write_promised(conn, region: str, scope: str, own: list, stamps: list, calibrated,
                   d_market: float, now: int, journal: dict | None = None,
                   horizon: int = 8) -> None:
    rows = promised_rows(own, stamps, calibrated, d_market, journal, horizon)
    try:
        with conn:
            conn.execute("DELETE FROM kpi_checks WHERE region=? AND scope=? AND kind='promised'",
                         (region, scope))
            conn.executemany(
                "INSERT INTO kpi_checks (region, scope, kind, part, cases, value, value2,"
                " detail, computed_at) VALUES (?,?,'promised',?,?,?,?,?,?)",
                [(region, scope, *r, now) for r in rows])
    except sqlite3.OperationalError:
        pass


def promised(conn, region: str, scope: str) -> list[dict]:
    """T1 for the window: the rows of write_promised, horizons first."""
    try:
        cur = conn.execute(
            "SELECT part, cases, value, value2, detail FROM kpi_checks WHERE region=?"
            " AND scope=? AND kind='promised' ORDER BY part LIKE 'week%', part", (region, scope))
    except sqlite3.OperationalError:
        return []
    out = []
    for part, n, promised_, sold, detail in cur:
        d = json.loads(detail) if detail else {}
        out.append({"part": part, "cases": int(n or 0), "promised": promised_, "sold": sold,
                    "gap": (sold - promised_) if sold is not None and promised_ is not None
                    else None, "median_hours_to_sell": d.get("median_hours_to_sell"),
                    "main": bool(d.get("main"))})
    # horizons by hours (2h, 8h, 24h), then the weeks
    out.sort(key=lambda r: (r["part"].startswith("week"),
                            int(r["part"][:-1]) if r["part"].endswith("h")
                            and r["part"][:-1].isdigit() else 0, r["part"]))
    return out


def deposit_per_hour(conn, region: str) -> dict:
    """{item_id: median deposit per unit and listing hour} from your posts."""
    out: dict = {}
    try:
        for item, dep, qty, dur in conn.execute(
                "SELECT item_id, deposit, quantity, duration_h FROM my_posts WHERE region=?"
                " AND deposit > 0 AND quantity > 0 AND duration_h > 0", (region,)):
            out.setdefault(item, []).append(dep / qty / dur)
    except sqlite3.OperationalError:
        return {}
    return {k: sm.median(v) for k, v in out.items()}


def character_name(seller: str) -> str:
    return re.split(r"[-\s]", seller or "", maxsplit=1)[0]
