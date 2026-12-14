"""PR 9: economic accounting of the auction house activity, with every
number labelled for what it is (docs/audit/19, methodology section 32).

Kept apart, never added together:

* cash flow       what the gold ledger saw, by source; gold moved between your
                  own characters is a transfer (not wealth); "untracked" gold
                  (changed while the addon was off) is neither income nor cost;
* realized        auction proceeds of units whose sale mail is reconciled to a
                  post (outcomes.py): gross - cut - deposits lost. An auction
                  created is not a sale; units still listed or unresolved are
                  not realized;
* cost basis      only from your purchases (my_buys, first in first out per
                  item and suffix, bought before the sale). Units with no
                  purchase behind them have an UNKNOWN cost, never zero: their
                  proceeds are reported apart and no profit is claimed;
* unrealized      units listed (at their asking price, labelled "ask") and
                  units whose listing ended with no mail (unknown status);
                  never part of realized gold;
* vendor / DE     vendor gold only from confirmed journal decisions; a
                  disenchant has no realized value (its materials are not sold);
* time            logged-in hours, auction house open time (observed /
                  estimated / unknown closes) and mailbox time: open time is
                  not effort, and none of it is a counterfactual.

INGPAH (07 section 1) needs the baseline policy's gold on the same
opportunities: there is no valid counterfactual yet, so it is reported as
not computable, and only labelled proxies are shown.
"""

from __future__ import annotations

import sqlite3
from collections import defaultdict

from . import goldledger
from . import outcomes as oc

AH_SOURCES = ("ah_sale", "ah_cut", "ah_deposit", "ah_deposit_back", "ah_buy", "ah_refund",
              "ah_cancel", "ah_other")
TOP = 5


def _rows(conn, sql, args=()) -> list[dict]:
    try:
        cur = conn.execute(sql, args)
    except sqlite3.OperationalError:
        return []
    names = [d[0] for d in cur.description]
    return [dict(zip(names, r)) for r in cur]


def cash_flow(conn, region: str, since: int, until: int) -> dict:
    people = _rows(conn, "SELECT character, name FROM gold_characters WHERE region=?", (region,))
    own = {(p.get("name") or p["character"].split("-")[0]).lower() for p in people}
    by_source: dict = defaultdict(lambda: [0, 0])
    by_char: dict = defaultdict(list)
    for r in _rows(conn, "SELECT character, at, seq, source, amount, balance, detail FROM"
                   " gold_ledger WHERE region=? ORDER BY character, at, seq", (region,)):
        by_char[r["character"]].append(r)
    rows = [r for rs in by_char.values() for r in goldledger.repair(rs)
            if since <= r["at"] < until]
    for r in rows:
        src = goldledger.classify(r, own)
        if src in goldledger.SESSION_SOURCES:
            continue
        by_source[src][0] += r["amount"]
        by_source[src][1] += 1
    groups: dict = defaultdict(int)
    for src, (amount, _n) in by_source.items():
        groups[goldledger.group_of(src)] += amount
    counted = sum(a for s, (a, _n) in by_source.items() if s not in ("transfer", "untracked"))
    return {"by_source": {s: {"amount": a, "rows": n} for s, (a, n) in sorted(by_source.items())},
            "by_group": dict(sorted(groups.items())),
            "ah_net_cash": sum(by_source[s][0] for s in AH_SOURCES if s in by_source),
            "net_cash_excluding_transfers_and_untracked": counted,
            "transfers_between_own_characters": by_source.get("transfer", [0, 0])[0],
            "untracked": by_source.get("untracked", [0, 0])[0],
            "note": "cash, not profit: purchases include goods still held or crafted; transfers"
                    " between your characters and untracked changes are not wealth"}


def _lots(conn, region: str) -> dict:
    lots: dict = defaultdict(list)
    for r in _rows(conn, "SELECT bought_at, item_id, suffix, quantity, unit_price, buy_for"
                   " FROM my_buys WHERE region=? AND paper = 0 ORDER BY bought_at, id",
                   (region,)):
        lots[(r["item_id"], r["suffix"] or "")].append(
            [r["bought_at"], r["quantity"], r["unit_price"], r.get("buy_for")])
    return lots


def realized(conn, region: str, since: int, until: int, horizon_h: int = 168) -> dict:
    """Posts made in [since, until), their latest outcome at the horizon."""
    posts = [p for p in oc.latest_post_outcomes(conn, region, horizon_h)
             if since <= (p["posted_at"] or 0) < until]
    tot: dict = defaultdict(int)
    by_ev: dict = defaultdict(lambda: defaultdict(int))
    items: dict = defaultdict(lambda: defaultdict(int))
    unknown_cut = deposit_unknown = 0
    for p in posts:
        for k in ("sold_qty", "expired_qty", "cancelled_qty", "pending_qty", "unresolved_qty",
                  "gross"):
            tot[k] += p[k] or 0
        tot["posts"] += 1
        tot["units_posted"] += p["quantity"] or 0
        if p["sold_qty"] and p["cut"] is None:
            unknown_cut += 1
        tot["cut"] += p["cut"] or 0
        if p["deposit"] is None:
            deposit_unknown += 1
        else:
            tot["deposits_paid"] += p["deposit"]
            tot["deposit_lost"] += p["deposit_lost"] or 0
            tot["deposit_returned"] += p["deposit_returned"] or 0
        ev = p["evidence"]
        by_ev[ev]["posts"] += 1
        by_ev[ev]["units"] += p["quantity"] or 0
        net = (p["gross"] or 0) - (p["cut"] or 0) - (p["deposit_lost"] or 0)
        it = items[(p["item_id"], p["suffix"] or "")]
        it["net"] += net
        it["gross"] += p["gross"] or 0
        it["deposit_lost"] += p["deposit_lost"] or 0
        it["posts"] += 1
        it["expired_posts"] += 1 if p["expired_qty"] else 0
        it["ask_open"] += (p["pending_qty"] + p["unresolved_qty"]) * (p["unit_price"] or 0)
        it["units_sold"] += p["sold_qty"] or 0
        it["units_posted"] += p["quantity"] or 0
    tot["net_realized"] = tot["gross"] - tot["cut"] - tot["deposit_lost"]
    return {"totals": dict(tot), "by_evidence": {k: dict(v) for k, v in sorted(by_ev.items())},
            "posts_with_sale_but_unknown_cut": unknown_cut,
            "posts_with_unknown_deposit": deposit_unknown, "_items": items, "_posts": posts}


def cost_basis(conn, region: str, posts: list[dict]) -> dict:
    """First in first out per item and suffix over your purchases; a sold
    unit with no purchase bought before its sale has an UNKNOWN cost."""
    lots = _lots(conn, region)
    known = {"units": 0, "cost": 0, "proceeds": 0}
    unknown = {"units": 0, "proceeds": 0}
    sources: dict = defaultdict(int)
    for p in sorted(posts, key=lambda p: (p["evidence_vintage"] or p["posted_at"], p["post_key"])):
        sold = p["sold_qty"] or 0
        if not sold:
            continue
        per_unit = ((p["gross"] or 0) - (p["cut"] or 0)) / sold
        at = p["evidence_vintage"] or p["posted_at"]
        queue = lots.get((p["item_id"], p["suffix"] or ""), [])
        left = sold
        for lot in queue:
            if left <= 0:
                break
            if lot[0] > at or lot[1] <= 0:
                continue
            take = min(left, lot[1])
            lot[1] -= take
            left -= take
            known["units"] += take
            known["cost"] += take * lot[2]
            known["proceeds"] += int(round(per_unit * take))
            sources[lot[3] or "unknown_list"] += take
        if left:
            unknown["units"] += left
            unknown["proceeds"] += int(round(per_unit * left))
    return {"known_cost": {**known, "realized_profit": known["proceeds"] - known["cost"]},
            "unknown_cost": {**unknown, "realized_profit": None},
            "purchase_sections": dict(sources),
            "note": "an unknown cost is not zero: proceeds of units with no purchase behind"
                    " them (looted, gathered, crafted, mailed from another character) carry"
                    " no profit figure; a crafted item's cost is not imported here"}


def failures_and_concentration(items: dict) -> dict:
    def top(key, reverse=True):
        rows = sorted(items.items(), key=lambda kv: (-kv[1][key] if reverse else kv[1][key],
                                                     kv[0]))
        if not reverse:     # losses: the items below zero, as a share of all losses
            rows = [kv for kv in rows if kv[1][key] < 0]
            total = sum(v[key] for v in items.values() if v[key] < 0)
        else:
            total = sum(v[key] for v in items.values())
        picked = [{"item_id": k[0], "suffix": k[1], key: v[key]} for k, v in rows[:TOP]
                  if v[key]]
        share = (sum(r[key] for r in picked) / total) if total else None
        return {"top": picked, "total": total, "top_share": share}

    repeated = {k: v for k, v in items.items() if v["expired_posts"] >= 2}
    lost_total = sum(v["deposit_lost"] for v in items.values())
    return {
        "net_by_item": top("net"),
        "losses_by_item": top("net", reverse=False),
        "deposit_lost_by_item": top("deposit_lost"),
        "ask_open_by_item": top("ask_open"),
        "items": len(items),
        "items_expired_twice_or_more": len(repeated),
        "deposit_lost_on_those": sum(v["deposit_lost"] for v in repeated.values()),
        "deposit_lost_total": lost_total,
    }


def independence(posts: list[dict]) -> dict:
    """Are repeated posts of one item independent? Within-item agreement of
    sold / not sold against the agreement independent posts would have
    (p^2 + (1-p)^2), over items with two or more resolved posts."""
    by_item: dict = defaultdict(list)
    for p in posts:
        if p["evidence"] in ("exact", "unique") and not p["pending_qty"]:
            by_item[(p["item_id"], p["suffix"] or "")].append(1 if p["sold_qty"] else 0)
    pairs = agree = 0
    flat = [x for v in by_item.values() for x in v]
    for v in by_item.values():
        n = len(v)
        ones = sum(v)
        pairs += n * (n - 1) // 2
        agree += ones * (ones - 1) // 2 + (n - ones) * (n - ones - 1) // 2
    share = sum(flat) / len(flat) if flat else None
    return {"items_with_two_or_more": sum(1 for v in by_item.values() if len(v) >= 2),
            "pairs": pairs, "within_item_agreement": agree / pairs if pairs else None,
            "agreement_if_independent": (share * share + (1 - share) ** 2)
            if share is not None else None,
            "sold_share": share,
            "note": "higher agreement within an item than independence gives means repeated"
                    " posts of one item are not independent observations: count items, not"
                    " posts, or cluster by item"}


def vendor_versus_relisting(conn, items: dict) -> dict:
    """For items whose posts expired: the gold the units posted would have
    brought at a vendor (the game's sell price) against what the auction
    house gave net. An estimate, not a causal result: the units might not
    have been sold at a vendor, and the price paid for time is not here."""
    rows = []
    for (item, sfx), v in items.items():
        if not v["expired_posts"]:
            continue
        price = conn.execute("SELECT sell_price FROM game_items WHERE item_id=?",
                             (item,)).fetchone()
        if not price or price[0] is None:
            continue
        rows.append({"item_id": item, "suffix": sfx, "units_posted": v["units_posted"],
                     "vendor_value": price[0] * v["units_posted"], "ah_net": v["net"]})
    better = [r for r in rows if r["vendor_value"] >= r["ah_net"]]
    return {"items_compared": len(rows), "vendor_at_least_ah_net": len(better),
            "vendor_value": sum(r["vendor_value"] for r in rows),
            "ah_net": sum(r["ah_net"] for r in rows),
            "note": "estimated: units still listed or unresolved count as posted; no counterfactual"}


def time_spent(conn, region: str, since: int, until: int) -> dict:
    out: dict = {"session_hours": 0.0, "ah_open": {"observed_min": 0.0, "estimated_min": 0.0,
                                             "unknown_closes": 0},
           "mail_open": {"observed_min": 0.0, "estimated_min": 0.0, "unknown_closes": 0},
           "characters": 0}
    by_char: dict = defaultdict(list)
    for r in _rows(conn, "SELECT character, at, seq, source, amount, balance FROM gold_ledger"
                   " WHERE region=? ORDER BY character, at, seq", (region,)):
        by_char[r["character"]].append(r)
    for rows in by_char.values():
        rows = goldledger.repair(rows)
        out["characters"] += 1
        out["session_hours"] += goldledger.sessions(rows, since, until)
        for w in ("ah", "mail"):
            t = goldledger.window_time(rows, since, until, w)
            o = out[f"{w}_open"]
            o["observed_min"] += t["observed"]
            o["estimated_min"] += t["estimated"]
            o["unknown_closes"] += t["unknown_closes"]
    return out


def negative_evidence(conn, region: str) -> dict:
    rows = conn.execute(
        "SELECT r.outcome, m.match, COUNT(*) FROM mail_reconciliation m JOIN my_auction_results"
        " r ON r.region = m.region AND r.character = m.character AND r.mail_key = m.mail_key"
        " WHERE m.region=? AND m.version = (SELECT MAX(version) FROM mail_reconciliation x"
        " WHERE x.region = m.region AND x.character = m.character AND x.mail_key = m.mail_key)"
        " GROUP BY 1, 2", (region,)).fetchall()
    out: dict = defaultdict(lambda: dict.fromkeys(oc.MATCHES, 0))
    for outcome, match, n in rows:
        out[outcome][match] = n
    for row in out.values():
        n = sum(row[k] for k in oc.MATCHES)
        row["reliable_share"] = (row["exact"] + row["unique"]) / n if n else None
    id_linked = conn.execute("SELECT COUNT(*) FROM my_auction_results WHERE region=? AND"
                             " auction_id IS NOT NULL", (region,)).fetchone()[0]
    neg = sum(out[o]["exact"] + out[o]["unique"] for o in ("expired", "cancelled") if o in out)
    return {"mails": {k: v for k, v in sorted(out.items())},
            "mails_with_auction_id_before": id_linked,
            "reliable_negative_mails_now": neg,
            "note": "before PR 9 only sale mails could be tied to an auction (by its id);"
                    " expiry mails carry no id and are now tied to a post by the end of its"
                    " listing time"}


def report(conn: sqlite3.Connection, region: str, since: int, until: int,
           horizon_h: int = 168) -> dict:
    """Everything above for one period (the module docstring)."""
    real = realized(conn, region, since, until, horizon_h)
    items = real.pop("_items")
    posts = real.pop("_posts")
    t = time_spent(conn, region, since, until)
    net = real["totals"].get("net_realized", 0)
    ah_obs_h = t["ah_open"]["observed_min"] / 60
    proxy = {
        "net_realized_per_logged_in_hour": net / t["session_hours"] if t["session_hours"]
        else None,
        "net_realized_per_observed_ah_hour": net / ah_obs_h if ah_obs_h else None,
        "ah_time_status": "observed" if ah_obs_h else "unavailable (no auction house open /"
                                                      " close rows in this period)",
        "label": "proxy, not INGPAH: no baseline policy on the same opportunities, open time"
                 " is not effort, logged-in time includes everything else you did"}
    return {
        "period": [since, until], "horizon_h": horizon_h, "policy_version": oc.POLICY_VERSION,
        "engine": oc.ENGINE,
        "cash_flow": cash_flow(conn, region, since, until),
        "realized": real,
        "cost_basis": cost_basis(conn, region, posts),
        "failures_and_concentration": failures_and_concentration(items),
        "independence": independence(posts),
        "vendor_versus_relisting": vendor_versus_relisting(conn, items),
        "time": t,
        "ingpah": {"status": "not computable",
                   "reason": "needs the baseline policy's gold on the same opportunities"
                             " (07 section 1); the journal records decisions, not what the"
                             " baseline would have earned"},
        "proxies": proxy,
        "negative_evidence": negative_evidence(conn, region),
    }
