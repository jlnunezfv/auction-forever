"""A/B test of the new sell rules (Formulas & methodology, section 24).

The new rules (gear by item + suffix with the post-or-vendor decision,
section 21; the wall for materials, section 22) are tested against the old
one (just under the cheapest auction) with your own auctions: a fixed random
draw puts SHARE of the items (and gear variants) in the arm "old" for the
DAYS days of the test, the rest in "new". Price Broker Forever gets the arm
of every item (field abOld) and prices the old arm the old way.

The result is the net gold per post, per arm and type (materials / gear):
sold -> units x price x (1 - cut); not sold -> - deposit (lost). Shown on the
Checks of the method page (kind 'abr' of kpi_checks). The test starts at the
first statistics run with it on (kept with the rows) and stops after DAYS:
then every item is in "new" and the rows stay for the reading.
"""

from __future__ import annotations

import json
import logging
import sqlite3
import zlib

log = logging.getLogger(__name__)

ENABLED = True     # run the test (Settings, Price algorithm)
SHARE = 0.50       # share of the items priced the old way
DAYS = 14          # length of the test
KIND = "abr"


def start(conn, region: str, scope: str, now: int) -> int:
    """When the test began for this market (now when it has no rows yet)."""
    try:
        row = conn.execute("SELECT value FROM kpi_checks WHERE region=? AND scope=? AND kind=?"
                           " AND part='start'", (region, scope, KIND)).fetchone()
    except sqlite3.OperationalError:
        row = None
    return int(row[0]) if row and row[0] else int(now)


def arm(item_id: int, suffix: str, at: int, began: int | None) -> str:
    """'old' or 'new': the same answer for the whole test (a hash of the item
    and the start); 'new' outside the test."""
    if not ENABLED or SHARE <= 0 or began is None or not began <= at < began + DAYS * 86400:
        return "new"
    h = zlib.crc32(f"{item_id}:{suffix or ''}:{began}".encode()) / 2 ** 32
    return "old" if h < SHARE else "new"


def _deposits(conn, region: str, since: int) -> dict:
    try:
        return {(item, at, price): dep for item, at, price, dep in conn.execute(
            "SELECT item_id, posted_at, unit_price, deposit FROM my_posts WHERE region=?"
            " AND posted_at >= ? AND deposit IS NOT NULL", (region, since))}
    except sqlite3.OperationalError:
        return {}


def rows(own: list, began: int, gear: set, deposits: dict, cut: float) -> list[tuple]:
    """(part 'arm:type', posts, net gold per post, share sold, detail JSON)."""
    acc: dict = {}
    for c in own:
        if c.posted_at < began or c.posted_at >= began + DAYS * 86400:
            continue
        if c.sold_after is None and c.ended_after is None:
            continue
        kind = "gear" if (c.suffix or c.item_id in gear) else "materials"
        a = acc.setdefault((arm(c.item_id, c.suffix, c.posted_at, began), kind),
                           {"posts": 0, "sold": 0, "gross": 0.0, "deposits": 0.0})
        a["posts"] += 1
        if c.sold_after is not None:
            a["sold"] += 1
            a["gross"] += c.quantity * c.unit_price * (1 - cut)
        else:
            a["deposits"] += deposits.get((c.item_id, c.posted_at, c.unit_price)) or 0
    out = []
    for (a_name, kind), a in sorted(acc.items()):
        net = a["gross"] - a["deposits"]
        out.append((f"{a_name}:{kind}", a["posts"], net / a["posts"], a["sold"] / a["posts"],
                    json.dumps({**a, "net": net})))
    return out


def write(conn, region: str, scope: str, houses, house_k: dict, cut: float, now: int) -> None:
    """Gives every item its arm (rules_arm) and stores the results so far."""
    if not ENABLED:
        return
    began = start(conn, region, scope, now)
    gear = {key[0] for key, k in house_k.items() if k.get("gear_rate") is not None}
    for key, k in house_k.items():
        k["rules_arm"] = arm(key[0], key[1], now, began)
    try:
        from . import ownresults
        own = ownresults.cases(conn, region, houses, now)
    except sqlite3.OperationalError:
        own = []
    data = rows(own, began, gear, _deposits(conn, region, began), cut)
    try:
        with conn:
            conn.execute("DELETE FROM kpi_checks WHERE region=? AND scope=? AND kind=?",
                         (region, scope, KIND))
            conn.executemany(
                "INSERT INTO kpi_checks (region, scope, kind, part, cases, value, value2,"
                " detail, computed_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [(region, scope, KIND, "start", 0, began, None,
                  json.dumps({"days": DAYS, "share": SHARE}), now)]
                + [(region, scope, KIND, *r, now) for r in data])
    except sqlite3.OperationalError:
        pass
