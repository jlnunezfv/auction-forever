"""PR 9: economic accounting of the auction house activity, with every
number labelled for what it is (docs/audit/19, methodology section 32).

A number we do not know is reported as unknown, never as a precise wrong
number (review of PR 108). Kept apart, never added together:

* scopes          the cash-flow period (ledger time), the posting cohort (posts
                  made in the period), the outcome horizon (hours after each
                  post), the common evidence cutoff and the activity-time
                  period are named in every report; there is no inventory
                  snapshot (asking prices of unresolved units are history, not
                  inventory value);
* cash flow       what the gold ledger saw, by source; gold moved between your
                  own characters is a transfer (not wealth); "untracked" gold
                  (changed while the addon was off) is neither income nor cost;
* realized        ONE reconciliation of every post and mail at a common cutoff
                  (outcomes.reconcile): every mail, sale, deposit and unit
                  counts once (outcomes.conservation). The layers: gross
                  proceeds; proceeds after a KNOWN cut; AH contribution after
                  the deposits lost on failed listings; realized profit after
                  an attributable acquisition cost. A sale with no gross or no
                  cut, a post with no deposit, units still listed or with no
                  mail are reported as incomplete, never as zero;
* cost basis      one lot ledger over all history (my_buys, not paper), per
                  character, item and suffix, consumed by every reconciled sale
                  and confirmed vendor sale in time order, so a lot is never
                  used twice and a purchase made after a post never pays for
                  its units. Craft purchases are treated as consumed. Every
                  allocation is an ESTIMATE (first in first out on an
                  incomplete inventory history); no sale is linked to its
                  purchase by evidence today. Units with no lot have an
                  UNKNOWN cost: their proceeds are not profit;
* journal         VENDOR / DISENCHANT outcomes from the journal, with their
                  validation status (operationally unvalidated until the
                  in-game tests pass) and conflicts left out; vendor gold is
                  already in the cash flow (vendor_sell) and is never added
                  to it again;
* time            logged-in hours, auction house open time (observed /
                  estimated / unknown closes) and mailbox time: open time is
                  not effort, and none of it is a counterfactual.

INGPAH (07 section 1) needs the baseline policy's gold on the same
opportunities and adequate cost and time coverage: it is not computable, and
only labelled proxies are shown, first the agreed one of 07 section 2 (net
AH cash, purchases included, per logged-in hour).
"""

from __future__ import annotations

import random
import sqlite3
import time
from collections import defaultdict

from . import goldledger
from . import outcomes as oc

AH_SOURCES = ("ah_sale", "ah_cut", "ah_deposit", "ah_deposit_back", "ah_buy", "ah_refund",
              "ah_cancel", "ah_other")
TOP = 5
PERMUTATIONS = 2000
SEED = 20261214
GEAR_CLASSES = (2, 4)          # weapon, armour (game_items.item_class); or a random suffix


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


# -- one reconciliation at a common cutoff -------------------------------------------------
class Book:
    """Every post and mail up to the cutoff, reconciled once."""

    def __init__(self, conn, region: str, cutoff: int, available_by: int | None = None):
        """cutoff: the evidence event cutoff (posted / received by then).
        available_by: when given, only evidence imported by then (what the app
        could have known at that time; review §5)."""
        posts, mails = oc.load(conn, region)
        if available_by is not None:
            posts = [p for p in posts if p.imported_at is None or p.imported_at <= available_by]
            mails = [m for m in mails if m.imported_at is None or m.imported_at <= available_by]
        self.posts = [p for p in posts if p.posted_at <= cutoff]
        self.mails = [m for m in mails if m.received_at <= cutoff]
        self.cutoff = cutoff
        self.available_by = available_by
        stamps = [p.imported_at for p in self.posts if p.imported_at] + [
            m.imported_at for m in self.mails if m.imported_at]
        self.available_until = max(stamps) if stamps else None
        self.rec = oc.reconcile(self.posts, self.mails)
        self.mail_of = {m.key: m for m in self.mails}
        self.links = self.rec.by_post()
        self.ambiguous = self.rec.ambiguous_posts()
        self.conservation = oc.conservation(self.rec, self.posts, self.mails)

    def outcome(self, p: oc.Post, horizon_h: int) -> dict:
        """The post's outcome at its horizon inside this one reconciliation:
        only the mails received by the horizon count, and a mail is on one
        post only (no double count across posts)."""
        t = min(self.cutoff, p.posted_at + horizon_h * 3600)
        links = [x for x in self.links.get(p.key, []) if self.mail_of[x[1]].received_at <= t]
        o = oc.post_outcome(p, links, self.mail_of, self.ambiguous.get(p.key, 0), t)
        o["_links"] = links
        return o


def realized(book: Book, cohort: list, horizon_h: int) -> dict:
    """The money layers of the posting cohort (module docstring)."""
    t: dict = defaultdict(int)
    by_ev: dict = defaultdict(lambda: defaultdict(int))
    items: dict = defaultdict(lambda: defaultdict(int))
    expiry_kinds: dict = defaultdict(int)
    supported: dict = defaultdict(int)
    outcomes = []
    for p in cohort:
        o = book.outcome(p, horizon_h)
        outcomes.append((p, o))
        for k in ("sold_qty", "expired_qty", "cancelled_qty", "pending_qty", "unresolved_qty"):
            t[k] += o[k]
        t["posts"] += 1
        t["units_posted"] += p.quantity
        if o["expiry_kind"]:
            expiry_kinds[o["expiry_kind"]] += 1
        complete_sale = True
        if o["sold_qty"]:
            if o["gross"] is None:
                t["sold_units_gross_unknown"] += o["sold_qty"]
                complete_sale = False
            else:
                t["gross_known"] += o["gross"]
                if o["cut"] is None:
                    t["sold_units_cut_unknown"] += o["sold_qty"]
                    t["gross_with_cut_unknown"] += o["gross"]
                    complete_sale = False
                else:
                    t["cut_known"] += o["cut"]
                    t["proceeds_after_known_cut"] += o["gross"] - o["cut"]
        contradictory = o["deposit_basis"] == "contradictory"
        if p.deposit is None:
            t["posts_deposit_unknown"] += 1
            t["failed_units_deposit_unknown"] += o["expired_qty"] + o["cancelled_qty"]
        elif contradictory:
            # the mails return more than the post paid or its units allow (review P0-45b):
            # counted apart, never clipped into the totals
            t["posts_deposit_contradictory"] += 1
            t["deposits_paid_contradictory"] += p.deposit
            t["failed_units_deposit_contradictory"] += o["expired_qty"] + o["cancelled_qty"]
        else:
            t["deposits_paid_known"] += p.deposit
            t["deposit_lost_known"] += o["deposit_lost"]
            t["deposit_returned"] += o["deposit_returned"]
            t["deposit_unresolved"] += o["deposit_unresolved"]
            # returned: 'mail' = observed in the sale mails, 'proportional' = estimated
            t[f"deposit_returned_{o['deposit_basis']}"] += o["deposit_returned"]
        ev = o["evidence"]
        by_ev[ev]["posts"] += 1
        by_ev[ev]["units"] += p.quantity
        # fully supported: every unit resolved (none pending or unresolved) by exact /
        # unique evidence, money all known, deposit known and consistent (review P0-45b)
        if (ev in ("exact", "unique") and complete_sale and p.deposit is not None
                and not contradictory and o["pending_qty"] == 0 and o["unresolved_qty"] == 0):
            supported["posts"] += 1
            supported["proceeds_after_cut"] += (o["gross"] or 0) - (o["cut"] or 0)
            supported["deposit_lost"] += o["deposit_lost"]
        it = items[(p.item_id, p.suffix or "")]
        it["posts"] += 1
        it["units_posted"] += p.quantity
        it["units_sold"] += o["sold_qty"]
        it["failed_posts"] += 1 if (o["expired_qty"] or o["cancelled_qty"]) else 0
        it["expired_posts"] += 1 if o["expired_qty"] else 0
        it["deposit_lost"] += o["deposit_lost"] or 0
        if o["sold_qty"] and o["gross"] is not None and o["cut"] is not None:
            it["net"] += o["gross"] - o["cut"]
        it["net"] -= o["deposit_lost"] or 0
        it["historical_ask_of_unresolved"] += o["unresolved_qty"] * p.unit_price
    t["ah_contribution_known"] = t["proceeds_after_known_cut"] - t["deposit_lost_known"]
    incomplete = {k: t[k] for k in ("sold_units_gross_unknown", "sold_units_cut_unknown",
                                    "gross_with_cut_unknown", "posts_deposit_unknown",
                                    "failed_units_deposit_unknown", "pending_qty",
                                    "unresolved_qty", "deposit_unresolved",
                                    "posts_deposit_contradictory",
                                    "deposits_paid_contradictory",
                                    "failed_units_deposit_contradictory")}
    supported["contribution"] = supported["proceeds_after_cut"] - supported["deposit_lost"]
    failed = t["expired_qty"] + t["cancelled_qty"]
    resolved = t["sold_qty"] + failed
    allu = resolved + t["unresolved_qty"]
    sensitivity = {
        "sell_through_resolved_units": t["sold_qty"] / resolved if resolved else None,
        "sell_through_if_unresolved_unsold": t["sold_qty"] / allu if allu else None,
        "sell_through_if_unresolved_sold": (t["sold_qty"] + t["unresolved_qty"]) / allu
        if allu else None,
        "deposit_lost_range": [t["deposit_lost_known"],
                               t["deposit_lost_known"] + t["deposit_unresolved"]],
        "deposit_lost_range_label": "conditional on the known original deposits: posts with an"
                                    " unknown or contradictory deposit are outside it",
    }
    deposits = {
        "returned_observed_in_mails": t["deposit_returned_mail"],
        "returned_proportional_estimate": t["deposit_returned_proportional"],
        "lost_estimate": t["deposit_lost_known"],
        "lost_basis": "derived: original deposit x failed units / units (no mail states it)",
        "posts_contradictory": t["posts_deposit_contradictory"],
        "posts_unknown": t["posts_deposit_unknown"]}
    return {"totals": dict(t), "incomplete": incomplete, "fully_supported": dict(supported),
            "by_evidence": {k: dict(v) for k, v in sorted(by_ev.items())},
            "expiry_kinds": dict(sorted(expiry_kinds.items())),
            "sensitivity_to_unresolved": sensitivity,
            "deposits": deposits,
            "layers_note": "gross -> after known cut -> AH contribution after the deposits lost"
                           " on failed listings -> profit only where an acquisition cost is"
                           " attributable (cost_basis); every unknown component is counted"
                           " apart, never as zero",
            "_items": items, "_outcomes": outcomes}


# -- cost basis: one lot ledger over all history -------------------------------------------
def _ident(character: str | None, realm: str | None = None) -> tuple[str, str | None] | None:
    """(name, realm or None) of a character written 'Name' or 'Name-Realm';
    None when no character is known (review P0-44b)."""
    if not character or not character.strip():
        return None
    name, _, rest = character.strip().partition("-")
    r = oc._realm(realm) or oc._realm(rest)
    return name.strip().lower(), r or None


def _same(a: tuple | None, b: tuple | None) -> bool:
    """Same character: same name, and the realms agree when both are known
    (the same name on two realms is two characters)."""
    if a is None or b is None:
        return False
    return a[0] == b[0] and (a[1] is None or b[1] is None or a[1] == b[1])


def cost_basis(conn, region: str, book: Book, cohort_keys: set,
               horizon_h: int | None = None) -> dict:
    """Lots (my_buys) consumed by every reconciled sale up to the cutoff, in
    the time order of each sale's own evidence (the mail). A lot is used
    once; a lot bought after the post never pays for those units; craft lots
    are consumed elsewhere; a lot with no character is never used by a clean
    first in first out (its owner is unknown). A journal VENDOR sale is
    operationally unvalidated (and may be conflicted): it never consumes a
    lot cleanly, it holds the lot units it could have used, and an auction
    sale that needs them has an unknown cost (review P0-44b). Every prior
    sale still consumes; only the cohort's sales whose mail arrived within
    the outcome horizon are reported, the same units as realized()."""
    from . import decisionjournal
    lots: dict = defaultdict(list)
    no_char = 0
    for r in _rows(conn, "SELECT id, character, bought_at, item_id, suffix, quantity, unit_price,"
                   " buy_for FROM my_buys WHERE region=? AND paper = 0 ORDER BY bought_at, id",
                   (region,)):
        if r["buy_for"] == "craft":
            continue
        who = _ident(r["character"])
        if who is None:
            no_char += r["quantity"]
        lots[(r["item_id"], r["suffix"] or "")].append(
            {"char": who, "at": r["bought_at"], "left": r["quantity"], "held": 0,
             "unit": r["unit_price"], "for": r["buy_for"] or "unknown_list"})
    crafts = {(r["item_id"], r["suffix"] or "") for r in _rows(
        conn, "SELECT DISTINCT item_id, suffix FROM my_buys WHERE region=? AND paper = 0 AND"
        " buy_for = 'craft'", (region,))}
    post_of = {p.key: p for p in book.posts}
    events: list[tuple] = []
    for pk, mk, units, _match, _b in book.rec.links:
        m = book.mail_of[mk]
        if m.outcome != "sold":
            continue
        p = post_of[pk]
        end = min(book.cutoff, p.posted_at + horizon_h * 3600) if horizon_h else book.cutoff
        report = pk in cohort_keys and m.received_at <= end
        events.append((m.received_at, 0, mk, _ident(p.character, p.realm), p.item_id,
                       p.suffix or "", units, p.posted_at, m.gross, m.cut, report, None))
    conflicts = decisionjournal.decision_conflicts(conn, region)
    for r in _rows(conn, "SELECT decision_id, character, at, item_id, suffix, action_qty FROM"
                   " dj_decision WHERE region=? AND action = 'VENDOR' AND exec_status ="
                   " 'confirmed' AND at <= ?", (region, book.cutoff)):
        why = "conflicted" if r["decision_id"] in conflicts else "operationally_unvalidated"
        events.append((r["at"], 1, r["decision_id"], _ident(r["character"]), r["item_id"],
                       r["suffix"] or "", r["action_qty"] or 0, r["at"], None, None, False,
                       why))
    known = {"units": 0, "cost": 0, "proceeds_after_cut": 0,
             "units_proceeds_unknown": 0, "cost_of_units_proceeds_unknown": 0}
    unknown: dict = defaultdict(int)
    unknown_proceeds = 0
    sources: dict = defaultdict(int)
    vendor_held: dict = defaultdict(int)
    reported_units = 0

    def fits(lot, char, post_at) -> bool:
        return lot["at"] <= post_at and _same(lot["char"], char)

    for at, kind, _k, char, item, sfx, units, post_at, gross, cut, report, vwhy in sorted(
            events, key=lambda e: e[:3]):
        pool = lots.get((item, sfx), [])
        left = units
        if kind == 1:      # VENDOR: holds the units, never a clean consumption
            for lot in pool:
                if left <= 0:
                    break
                if lot["left"] > 0 and fits(lot, char, post_at):
                    take = min(left, lot["left"])
                    lot["left"] -= take
                    lot["held"] += take
                    left -= take
                    vendor_held[vwhy] += take
            continue
        costs = []
        for lot in pool:
            if left <= 0:
                break
            if lot["left"] > 0 and fits(lot, char, post_at):
                take = min(left, lot["left"])
                lot["left"] -= take
                left -= take
                costs.append((take, lot["unit"], lot["for"]))
        held_used = 0
        for lot in pool:      # units a vendor sale may already have taken: cost unknown
            if left <= 0:
                break
            if lot["held"] > 0 and fits(lot, char, post_at):
                take = min(left, lot["held"])
                lot["held"] -= take
                left -= take
                held_used += take
        if not report:
            continue
        reported_units += units
        per_unit = None if gross is None or cut is None else (gross - cut) / units
        for take, unit, src in costs:
            known["units"] += take
            sources[src] += take
            if per_unit is None:     # never a profit from a cost whose proceeds are unknown
                known["units_proceeds_unknown"] += take
                known["cost_of_units_proceeds_unknown"] += take * unit
            else:
                known["cost"] += take * unit
                known["proceeds_after_cut"] += round(per_unit * take)
        if held_used:
            unknown["lot_possibly_used_by_vendor_sale"] += held_used
            if per_unit is not None:
                unknown_proceeds += round(per_unit * held_used)
        if left:
            if any(lot["at"] > post_at and _same(lot["char"], char) for lot in pool):
                why = "lot_bought_after_the_post"
            elif any(lot["char"] is None for lot in pool):
                why = "lot_character_unknown"
            elif any(not _same(lot["char"], char) for lot in pool):
                why = "lot_of_another_character"
            elif (item, sfx) in crafts:
                why = "craft_lots_only"
            elif pool:
                why = "lots_already_used"
            else:
                why = "no_purchase"
            unknown[why] += left
            if per_unit is not None:
                unknown_proceeds += round(per_unit * left)
    unknown_units = sum(unknown.values())
    return {
        "actual_linked": {"units": 0, "note": "no sale is linked to its purchase by evidence"
                                              " (no lot id travels with the items)"},
        "sold_units_reported": reported_units,
        "outcome_horizon_h": horizon_h,
        "fifo_estimated": {**known, "estimated_profit": known["proceeds_after_cut"]
                           - known["cost"],
                           "label": "estimated: first in first out over an incomplete"
                                    " inventory history; profit only on units whose proceeds"
                                    " are known (the cost of the others is apart); excludes"
                                    " deposits lost on earlier failed listings of the same"
                                    " units (not attributable)"},
        "unknown_cost": {"units": unknown_units, "by_reason": dict(sorted(unknown.items())),
                         "proceeds_after_cut": unknown_proceeds, "profit": None},
        "purchase_sections": dict(sources),
        "vendor_units_holding_lots": dict(sorted(vendor_held.items())),
        "lot_units_without_character": no_char,
        "note": "an unknown cost is not zero: proceeds of units with no purchase behind them"
                " (looted, gathered, crafted, mailed from another character) are not profit;"
                " lots with no character and lots a journal vendor sale may have used are"
                " never given to a sale"}


# -- concentration, independence, per-attempt vendor comparison ------------------------------
def _gear(conn) -> set:
    return {r["item_id"] for r in _rows(conn, "SELECT item_id FROM game_items WHERE item_class"
                                        " IN (%s)" % ",".join(map(str, GEAR_CLASSES)))}


def failures_and_concentration(conn, items: dict) -> dict:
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

    known = _gear(conn)
    gear = {k for k in items if k[1] or k[0] in known}
    repeated = {k: v for k, v in items.items() if v["failed_posts"] >= 2}
    lost_total = sum(v["deposit_lost"] for v in items.values())
    gear_lost = sum(v["deposit_lost"] for k, v in items.items() if k in gear)
    gear_losses = sum(v["net"] for k, v in items.items() if k in gear and v["net"] < 0)
    all_losses = sum(v["net"] for v in items.values() if v["net"] < 0)
    return {
        "net_by_item": top("net"),
        "losses_by_item": top("net", reverse=False),
        "deposit_lost_by_item": top("deposit_lost"),
        "historical_ask_of_unresolved_by_item": top("historical_ask_of_unresolved"),
        "ask_note": "asking prices of units whose listing ended with no mail: history, not the"
                    " value of anything held now",
        "items": len(items),
        "items_failed_twice_or_more": len(repeated),
        "deposit_lost_on_those": sum(v["deposit_lost"] for v in repeated.values()),
        "deposit_lost_total_known": lost_total,
        "gear": {"definition": "a random suffix, or weapon / armour in game_items",
                 "items": len(gear), "deposit_lost": gear_lost,
                 "deposit_lost_share": gear_lost / lost_total if lost_total else None,
                 "net_losses": gear_losses,
                 "net_losses_share": gear_losses / all_losses if all_losses else None},
    }


def independence(outcomes: list, seed: int = SEED, n: int = PERMUTATIONS) -> dict:
    """Are repeated posts of one item independent? Within-item agreement of
    sold / not sold over resolved posts against a permutation reference:
    the same labels shuffled across all posts, item sizes kept (a
    pair-weighted reference). Descriptive, not proof of causal dependence."""
    by_item: dict = defaultdict(list)
    for p, o in outcomes:
        if o["evidence"] in ("exact", "unique") and not o["pending_qty"]:
            by_item[(p.item_id, p.suffix or "")].append(1 if o["sold_qty"] else 0)
    sizes = [len(v) for v in by_item.values() if len(v) >= 2]
    labels = [x for v in by_item.values() if len(v) >= 2 for x in v]

    def agreement(values) -> tuple[int, int]:
        pairs = agree = i = 0
        for size in sizes:
            v = values[i:i + size]
            i += size
            ones = sum(v)
            pairs += size * (size - 1) // 2
            agree += ones * (ones - 1) // 2 + (size - ones) * (size - ones - 1) // 2
        return agree, pairs

    agree, pairs = agreement(labels)
    if not pairs:
        return {"items_with_two_or_more": 0, "pairs": 0, "within_item_agreement": None}
    rng = random.Random(seed)
    shuffled = list(labels)
    refs = []
    for _ in range(n):
        rng.shuffle(shuffled)
        refs.append(agreement(shuffled)[0] / pairs)
    observed = agree / pairs
    refs.sort()
    return {"items_with_two_or_more": len(sizes), "posts": len(labels), "pairs": pairs,
            "within_item_agreement": observed,
            "permutation_mean": sum(refs) / n,
            "permutation_95": [refs[int(0.025 * n)], refs[int(0.975 * n) - 1]],
            "permutation_p": (1 + sum(1 for r in refs if r >= observed)) / (n + 1),
            "permutations": n, "seed": seed,
            "note": "descriptive: agreement above the shuffled reference means repeated posts"
                    " of one item are not independent observations (count items or cluster"
                    " by item); it is not evidence of a cause"}


def vendor_per_attempt(conn, outcomes: list) -> dict:
    """Per failed attempt (a post whose units came back), the vendor value of
    the units that came back against the deposit that attempt lost. An
    analytical per-attempt comparison: the same units relisted count again
    at every attempt, so nothing here is summed into liquidation proceeds."""
    rows = 0
    deposit_above_vendor = 0
    no_price = 0
    ratios = []
    for p, o in outcomes:
        back = o["expired_qty"] + o["cancelled_qty"]
        if not back or o["evidence"] not in ("exact", "unique") or o["deposit_lost"] is None:
            continue
        price = conn.execute("SELECT sell_price FROM game_items WHERE item_id=?",
                             (p.item_id,)).fetchone()
        if not price or price[0] is None:
            no_price += 1
            continue
        rows += 1
        vendor = price[0] * back
        if o["deposit_lost"] >= vendor:
            deposit_above_vendor += 1
        if vendor:
            ratios.append(o["deposit_lost"] / vendor)
    ratios.sort()
    return {"failed_attempts_compared": rows, "no_vendor_price": no_price,
            "deposit_lost_at_least_vendor_value": deposit_above_vendor,
            "median_deposit_over_vendor": ratios[len(ratios) // 2] if ratios else None,
            "note": "per attempt, never summed: relisted units count at every attempt;"
                    " the distinct holdings behind the attempts are not identifiable from"
                    " posts alone"}


def journal_dispositions(conn, region: str, since: int, until: int) -> dict:
    """VENDOR / DISENCHANT decisions of the period: execution status, the
    gold of confirmed vendor sales, conflicts left out. Vendor gold is
    already in the cash flow (vendor_sell); not added again."""
    from . import decisionjournal
    conflicts = decisionjournal.decision_conflicts(conn, region)
    out: dict = {}
    for r in _rows(conn, "SELECT decision_id, action, exec_status, action_qty, action_price"
                   " FROM dj_decision WHERE region=? AND action IN ('VENDOR', 'DISENCHANT')"
                   " AND at >= ? AND at < ?", (region, since, until)):
        a = out.setdefault(r["action"], {"decisions": 0, "by_status": {}, "conflicts": 0,
                                         "units_confirmed": 0, "vendor_gold_confirmed": 0,
                                         "validation": "operationally_unvalidated"})
        a["decisions"] += 1
        if r["decision_id"] in conflicts:
            a["conflicts"] += 1
            continue
        s = r["exec_status"] or "awaiting"
        a["by_status"][s] = a["by_status"].get(s, 0) + 1
        if s == "confirmed":
            a["units_confirmed"] += r["action_qty"] or 0
            if r["action"] == "VENDOR":
                a["vendor_gold_confirmed"] += (r["action_qty"] or 0) * (r["action_price"] or 0)
    return {"actions": out,
            "note": "vendor gold is already in cash_flow (vendor_sell) and is not added to the"
                    " auction figures; a disenchant has no realized value; both stay"
                    " operationally unvalidated until the in-game tests J-12..J-16 pass"}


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


def negative_evidence(book: Book, outcomes: list) -> dict:
    out: dict = defaultdict(lambda: dict.fromkeys(oc.MATCHES, 0))
    for mk, mt in book.rec.matches.items():
        out[book.mail_of[mk].outcome][mt.match] += 1
    for row in out.values():
        n = sum(row[k] for k in oc.MATCHES)
        row["reliable_share"] = (row["exact"] + row["unique"]) / n if n else None
    api = sum(1 for m in book.mails if m.api_id is not None)
    kinds: dict = defaultdict(int)
    kind_of = {p.key: o["expiry_kind"] for p, o in outcomes}
    for pk, mk, _u, _m, _b in book.rec.links:
        if book.mail_of[mk].outcome == "expired":
            kinds[kind_of.get(pk) or "outside_cohort"] += 1
    neg = sum(out[o]["exact"] + out[o]["unique"] for o in ("expired", "cancelled") if o in out)
    return {"mails": {k: v for k, v in sorted(out.items())},
            "sale_mails_with_an_inferred_api_id": api,
            "reliable_negative_mails": neg,
            "expiry_mails_by_kind": dict(sorted(kinds.items())),
            "note": "mail-to-post evidence of your own outcomes; it does not link a post to an"
                    " API auction (api_link), which is what validating the API labels needs"}


def _full(p, o) -> str | None:
    """'sold' / 'not_sold' when every unit is resolved, else None."""
    if o["pending_qty"] or o["unresolved_qty"]:
        return None
    if o["sold_qty"] == p.quantity:
        return "sold"
    if o["sold_qty"] == 0 and o["expired_qty"] + o["cancelled_qty"] == p.quantity:
        return "not_sold"
    return None


def _api_rows(conn, region: str, ids) -> list[dict]:
    """The API rows of (house id, auction id) identities: never by auction
    id alone, which several houses can share (review P0-50)."""
    out = []
    for house, aid in ids:
        out += _rows(conn, "SELECT house_id, auction_id, first_seen, last_seen, ended_at,"
                     " outcome, start_quantity, quantity, sold_quantity, unit_price,"
                     " cancel_signal, p_sold FROM auctions WHERE region=? AND house_id=? AND"
                     " auction_id=?", (region, house, aid))
    return out


def api_link(conn, region: str, outcomes: list, book: Book | None = None) -> dict:
    """How many reliable post outcomes can be linked to an API auction on the
    API's own observations (outcomes.api_links), and how the API's ending
    compares with the post's own outcome (review P0-48): uniqueness over the
    whole eligible post universe (every post up to the cutoff), only fully
    resolved own outcomes in the binary sample (partial, pending or
    unresolved ones are not full observations), the link graded
    'heuristic_unique', an evidence record for every disagreement. Needs the
    downloaded auctions. The API classifier is not changed."""
    try:
        conn.execute("SELECT 1 FROM auctions LIMIT 1")
    except sqlite3.OperationalError:
        return {"status": "no API auctions in this database"}
    reliable = [(p, o) for p, o in outcomes if o["evidence"] in ("exact", "unique")]
    universe = book.posts if book is not None else [p for p, _ in outcomes]
    links = oc.api_links(conn, region, universe)
    by_class: dict = defaultdict(int)
    agree: dict = defaultdict(int)
    not_full: dict = defaultdict(int)
    disagreements = []
    for p, o in reliable:
        cls, aid, api_outcome, cands = links[p.key]
        by_class[cls] += 1
        if cls != "unique":
            continue
        own = _full(p, o)
        if own is None:
            not_full["partial" if o["sold_qty"] else "pending_or_unresolved"] += 1
            continue
        label = api_outcome or "open"
        agree[f"{own}:{label}"] += 1
        if (own, label) in (("not_sold", "sold"), ("sold", "expired")):
            mails = []
            for _pk, mk, units, match, basis in o.get("_links", []):
                m = book.mail_of[mk] if book is not None else None
                mails.append({"mail": mk, "units": units, "match": match, "basis": basis,
                              "outcome": m.outcome if m else None,
                              "received_at": m.received_at if m else None,
                              "imported_at": m.imported_at if m else None,
                              "gross": m.gross if m else None})
            disagreements.append({
                "post": {"key": p.key, "character": p.character, "realm": p.realm,
                         "market": p.market, "posted_at": p.posted_at, "item_id": p.item_id,
                         "suffix": p.suffix, "quantity": p.quantity,
                         "unit_price": p.unit_price, "duration_h": p.duration_h,
                         "imported_at": p.imported_at},
                "own_outcome": own, "evidence": o["evidence"], "mails": mails,
                "api_candidates": _api_rows(conn, region, cands),
                "api_link": {"grade": "heuristic_unique", "house_id": aid[0],
                             "auction_id": aid[1], "api_label": label}})
    negatives = sum(n for k, n in agree.items() if k.startswith("not_sold:"))
    return {"reliable_post_outcomes": len(reliable), "universe_posts": len(universe),
            "by_class": dict(sorted(by_class.items())),
            "grade": "heuristic_unique",
            "own_outcome_vs_api_outcome": dict(sorted(agree.items())),
            "unique_links_not_full_observations": dict(sorted(not_full.items())),
            "negative_outcomes_linked_to_an_api_auction": negatives,
            "disagreements": disagreements,
            "note": "a heuristic link (house of the post's market and realm, item, suffix,"
                    " quantity, unit price, first seen near the post; unique over every post"
                    " up to the cutoff), never confirmed identity: client and API ids are not"
                    " known to be one namespace; only fully resolved own outcomes are"
                    " compared"}


def report(conn: sqlite3.Connection, region: str, since: int, until: int,
           horizon_h: int = 168, cutoff: int | None = None, api: bool = False,
           available_by: int | None = None) -> dict:
    """Everything above for one period (the module docstring). cutoff: the
    common evidence event cutoff, the same for every period compared
    (default: now); available_by: only evidence imported by then (default:
    everything imported so far)."""
    computed_at = int(time.time())
    cutoff = computed_at if cutoff is None else cutoff
    book = Book(conn, region, cutoff, available_by)
    cohort = [p for p in book.posts if since <= p.posted_at < until]
    real = realized(book, cohort, horizon_h)
    items = real.pop("_items")
    outcomes = real.pop("_outcomes")
    t = time_spent(conn, region, since, until)
    cash = cash_flow(conn, region, since, until)
    hours = t["session_hours"]
    ah_obs_h = t["ah_open"]["observed_min"] / 60
    contrib = real["totals"].get("ah_contribution_known", 0)
    proxies = {
        "north_star_proxy": {
            "name": "net AH cash per logged-in hour (07 section 2)",
            "value": cash["ah_net_cash"] / hours if hours else None,
            "numerator": "gold-ledger AH sources, purchases included (cash-flow period)",
            "biases": "purchases include goods still held or crafted; logged-in time includes"
                      " everything else you did; session hours undercounted by /reload gaps"},
        "ah_contribution_per_logged_in_hour": {
            "value": contrib / hours if hours else None,
            "scope": "posting cohort, known components only, purchases excluded"},
        "ah_contribution_per_observed_ah_hour": {
            "value": contrib / ah_obs_h if ah_obs_h else None,
            "status": "observed" if ah_obs_h else "unavailable (no auction house open / close"
                                                  " rows in this period)"},
        "label": "proxies, not INGPAH: no baseline policy on the same opportunities, open time"
                 " is not effort"}
    return {
        "scopes": {"cash_flow_period": [since, until], "posting_cohort": [since, until],
                   "outcome_horizon_h": horizon_h, "evidence_cutoff": cutoff,
                   "evidence_event_cutoff": cutoff,
                   "evidence_available_by": available_by,
                   "evidence_available_until": book.available_until,
                   "computed_at": computed_at,
                   "times_note": "event cutoff = when the evidence happened (posted, mail"
                                 " received); available = when the app imported it;"
                                 " computed = when this report ran",
                   "activity_time_period": [since, until], "inventory_snapshot": None,
                   "reconstruction": oc.RECONSTRUCTION},
        "policy_version": oc.POLICY_VERSION, "engine": oc.ENGINE,
        "conservation": book.conservation,
        "cash_flow": cash,
        "realized": real,
        "cost_basis": cost_basis(conn, region, book, {p.key for p in cohort}, horizon_h),
        "failures_and_concentration": failures_and_concentration(conn, items),
        "independence": independence(outcomes),
        "vendor_per_attempt": vendor_per_attempt(conn, outcomes),
        "journal_dispositions": journal_dispositions(conn, region, since, until),
        "time": t,
        "ingpah": {"status": "not computable",
                   "reason": "needs the baseline policy's gold on the same opportunities"
                             " (07 section 1) and adequate cost and time coverage"},
        "proxies": proxies,
        "negative_evidence": negative_evidence(book, outcomes),
        "api_link": api_link(conn, region, outcomes, book) if api else {"status": "not run"},
    }
