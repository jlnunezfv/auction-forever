"""PR 10E (Phase 0): outcome classification and label integrity, offline.

docs/audit/24_PR10E_LABEL_INTEGRITY.md, methodology section 37. Audit items
A2-02 (unknowns weighted without the cancellation checks), A2-06 (two
undercut thresholds), A2-07 / A2-08 (the relist rule), A2-09 / A2-14 (the
unknown weights), with A2-01 kept off and evaluated apart, and the design
decisions of PR 10D (A3-06, A3-37, the short-listing defect; target B).

Nothing in the app changes: no label is rewritten, no statistic, offset,
price or setting is written, no model is fitted. The module reads a
throwaway copy of a backup (`truthset._on_copy`); every temporary table it
builds lives in the TEMP schema of that copy and is dropped with it.

Three evidence layers are kept apart:

1. market observations (the API pictures: identity, first / last sighting,
   time left, quantity, disappearance, reappearance);
2. the economic event the classifier gives a disappearance (`history.record`:
   sold / expired / unknown, and for a sale the cancellation checks relist
   and undercut; `kpis._UNITS` turns them into units);
3. calibration-label eligibility (target, horizon, contracted duration,
   unit rule, maturity, identity and timing confidence, conflicts): a layer-2
   class never becomes a layer-3 label by itself (`target_b_candidate`).

It reports the classifier inventory, the evidence behind the relist signal
(a paired test: the same auction at its disappearance against its last
sighting before it, when nothing was taken back), the candidate
multiplicity, references to reappeared auctions (A2-01 interaction),
seller-identity coverage, label scenarios one at a time, cumulative and
leave-one-out (label mix, units, a demand proxy per item), the own-results
confusion tables with explicit denominators and evidence grades, the
unknown-outcome coverage, and the target B candidate's eligible sample.

Every figure is exploratory on one historical backup. Own results are a
small, selected sample (PR 10A / 10D: linkability depends on the outcome);
a heuristic API link is never a confirmed auction identity.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections import defaultdict
from pathlib import Path

from . import correctionimpact as ci
from . import history
from . import kpis
from . import outcomes as oc
from . import saleclock
from . import selectionbias as sb
from . import truthset as ts
from . import validationbaseline as vb

LABELINTEGRITY_VERSION = 1
TARGET_B_VERSION = 1
REGION = "eu"
LABEL_DAYS = 7          # the auctions ended in the last LABEL_DAYS days before the cutoff
NEW_POSTS_MARGIN_D = 2  # new posts read this much earlier (the last sightings of the window)
RELEVANT_CHANGE = 0.10  # an item's demand proxy moved by 10 % or more
TOP = 20


# -- 1. the classifier inventory (code) ------------------------------------------------------
def inventory() -> dict:
    """What decides each label today, with the constants in effect (layer 2)."""
    return {
        "disappearance": {
            "code": "history.guess_outcome(time_left, gap_hours, vanished_by, expires_lo)",
            "rule": "gone with more time left than the gap since the last picture: sold;"
                    " less: expired; else unknown. EXPIRY_CLOCK: gone before the latest"
                    " lower bound of its end (expires_lo): sold",
            "time_left_hours": history.TIME_LEFT_HOURS, "EXPIRY_CLOCK": history.EXPIRY_CLOCK},
        "exact_clock": {
            "code": "saleclock.p_sold (record: unknown with p_sold >= 0.999 becomes sold)",
            "EXACT_CLOCK": saleclock.EXACT_CLOCK, "LAST_SHARE": saleclock.LAST_SHARE,
            "MAX_POST_GAP_H": saleclock.MAX_POST_GAP_H},
        "relist": {
            "code": "history.record: a 'sold' auction is 'relist' when, in the same picture,"
                    " an auction not listed in the previous picture has the same item,"
                    " suffix and exactly the quantity left, at the same or a lower price",
            "note": "no seller identity (the API does not give it); 'not listed in the"
                    " previous picture' also takes in auctions that reappear (A2-01)"},
        "undercut": {
            "code": "history.record: else 'undercut' when an auction of the same item and"
                    " suffix listed before and still listed is at most CANCEL_UNDERCUT x its"
                    " price",
            "CANCEL_UNDERCUT_online": history.CANCEL_UNDERCUT,
            "UNDERCUT_batch_setting": kpis.UNDERCUT,
            "A2-06": "two constants: the online check is hard-coded, the setting only"
                     " drives the batch re-check (cancellations._signals)",
            "consistent_now": history.CANCEL_UNDERCUT == kpis.UNDERCUT},
        "units": {
            "code": "kpis._UNITS: sold with relist/undercut -> cancelled (remaining units);"
                    " unknown -> quantity x COALESCE(p_sold, uniform weight) as sold, the"
                    " rest as expired; partial purchases (quantity drops while listed) are"
                    " sold whatever the final outcome; gaps over MAX_GAP_H hours left out",
            "MAX_GAP_H": kpis.MAX_GAP_H,
            "A2-02": "an unknown is weighted as a sale without the relist / undercut checks"},
        "calibration_eligibility": {
            "code": "selectionbias.outcome (layer 3, offline); production ownresults."
                    "Case.outcome = target C",
            "target_b": "approved estimand (PR 10D): contracted listing >= h, full stack"}}


# -- 2. market observations and the classifier's labels (layers 1-2) -------------------------
def _marks(houses) -> str:
    return ",".join("?" * len(houses))


def build_features(conn, region: str, houses, cutoff: int, days: int = LABEL_DAYS,
                   gear: set | None = None, liquidity: dict | None = None,
                   market: str = "") -> dict:
    """TEMP tables of the copy: newp (every auction at its first sighting:
    the candidates of a relist) and lab (every auction of the market that
    ended in the window, with its label and the evidence around it):

    * m_end: auctions first seen in the picture where it disappeared, same
      item, suffix and quantity left, price <= its price (the relist
      candidates; reappeared auctions are not 'first seen' there);
    * m_last: the same count in its last picture, where it was still listed
      (nothing was taken back then): the coincidence base rate;
    * ref_new / ref_found / ref_reappeared: the stored relist reference
      first seen in that picture, present, and reappearing at some time;
    * reappeared: the auction itself came back after its end (A2-01)."""
    hs = tuple(houses)
    w0 = cutoff - days * 86400
    conn.execute("DROP TABLE IF EXISTS temp.newp")
    conn.execute("DROP TABLE IF EXISTS temp.lab")
    conn.execute("DROP TABLE IF EXISTS temp.segs")
    conn.execute(
        "CREATE TEMP TABLE newp AS SELECT house_id h, item_id i, COALESCE(suffix, '') s,"
        " start_quantity q, first_seen t, unit_price p FROM auctions WHERE region = ? AND"
        f" house_id IN ({_marks(hs)}) AND first_seen > ? AND first_seen <= ? AND"
        " unit_price IS NOT NULL", (region, *hs, w0 - NEW_POSTS_MARGIN_D * 86400, cutoff))
    conn.execute("CREATE INDEX temp.ix_newp ON newp (h, i, s, q, t, p)")
    conn.execute("CREATE TEMP TABLE segs (i INTEGER, s TEXT, gear INTEGER, liq TEXT,"
                 " PRIMARY KEY (i, s))")
    gear = gear or set()
    liquidity = liquidity or {}
    rows = {}
    for key, cohort in liquidity.items():
        m, item, sfx = key.split("|", 2)
        if m == market:
            rows[(int(item), sfx)] = cohort
    conn.executemany("INSERT OR REPLACE INTO segs VALUES (?, ?, ?, ?)",
                     [(i, s, int(bool(s) or i in gear), c) for (i, s), c in rows.items()])
    w = kpis._W
    conn.execute(f"""
        CREATE TEMP TABLE lab AS SELECT
          a.house_id hid, a.auction_id aid, a.item_id item, COALESCE(a.suffix, '') sfx,
          a.outcome outcome, COALESCE(a.cancel_signal, '') signal, a.cancel_ref ref,
          a.quantity qty, a.sold_quantity sq, a.start_quantity q0, a.unit_price price,
          a.p_sold p_sold, a.time_left tl, a.ended_at ended_at, a.last_seen last_seen,
          a.first_seen first_seen,
          {w.replace('time_left', 'a.time_left').replace('ended_at', 'a.ended_at')
            .replace('last_seen', 'a.last_seen')} w_uni,
          (a.ended_at - a.last_seen <= {kpis.MAX_GAP_H * 3600}) gap_ok,
          (SELECT COUNT(*) FROM newp n WHERE n.h = a.house_id AND n.i = a.item_id AND
             n.s = COALESCE(a.suffix, '') AND n.q = a.quantity AND n.t = a.ended_at AND
             n.p <= a.unit_price) m_end,
          (SELECT COUNT(*) FROM newp n WHERE n.h = a.house_id AND n.i = a.item_id AND
             n.s = COALESCE(a.suffix, '') AND n.q = a.quantity AND n.t = a.last_seen AND
             n.p <= a.unit_price AND a.first_seen < a.last_seen) m_last,
          (a.first_seen < a.last_seen) has_last
        FROM auctions a INDEXED BY ix_auctions_ended
        WHERE a.region = ? AND a.house_id IN ({_marks(hs)}) AND a.ended_at > ? AND
          a.ended_at <= ? AND a.unit_price IS NOT NULL AND a.last_seen > ?""",
                 (region, *hs, w0, cutoff, w0 - NEW_POSTS_MARGIN_D * 86400))
    conn.execute("ALTER TABLE lab ADD COLUMN gear INTEGER")
    conn.execute("ALTER TABLE lab ADD COLUMN liq TEXT")
    conn.execute("ALTER TABLE lab ADD COLUMN reappeared INTEGER")
    conn.execute("ALTER TABLE lab ADD COLUMN ref_found INTEGER")
    conn.execute("ALTER TABLE lab ADD COLUMN ref_new INTEGER")
    conn.execute("ALTER TABLE lab ADD COLUMN ref_reappeared INTEGER")
    conn.execute("UPDATE lab SET gear = COALESCE((SELECT gear FROM segs WHERE i = item AND"
                 " s = sfx), CASE WHEN sfx != '' THEN 1 ELSE 0 END), liq = COALESCE((SELECT"
                 " liq FROM segs WHERE i = item AND s = sfx), 'not_in_statistics')")
    if gear:
        conn.execute(f"UPDATE lab SET gear = 1 WHERE item IN ({','.join(map(str, sorted(gear)))})")
    conn.execute("CREATE INDEX temp.ix_lab ON lab (hid, aid)")
    # the auction came back after its end (its last sighting is later)
    conn.execute("UPDATE lab SET reappeared = (last_seen > ended_at)")
    conn.execute(
        "UPDATE lab SET ref_found = (r.auction_id IS NOT NULL), ref_new = (r.first_seen ="
        " lab.ended_at), ref_reappeared = (r.ended_at IS NOT NULL AND r.last_seen >"
        " r.ended_at) FROM (SELECT l.hid, l.aid, x.auction_id, x.first_seen, x.ended_at,"
        " x.last_seen FROM lab l LEFT JOIN auctions x ON x.region = ? AND x.house_id = l.hid"
        " AND x.auction_id = l.ref WHERE l.signal = 'relist') r WHERE r.hid = lab.hid AND"
        " r.aid = lab.aid", (region,))
    n = conn.execute("SELECT COUNT(*) FROM lab").fetchone()[0]
    active = conn.execute(
        f"SELECT COUNT(*) FROM auctions INDEXED BY ix_auctions_open_item WHERE region = ? AND"
        f" house_id IN ({_marks(hs)}) AND ended_at IS NULL", (region, *hs)).fetchone()[0]
    return {"window": [w0, cutoff], "days": days, "auctions_ended": n,
            "still_listed_at_cutoff": active,
            "new_posts_read_from": w0 - NEW_POSTS_MARGIN_D * 86400}


def label_counts(conn) -> dict:
    """Layer 2 as stored: auctions and units by label and segment."""
    out: dict = {}
    for gear, outcome, signal, n, units in conn.execute(
            "SELECT gear, COALESCE(outcome, 'listed'), signal, COUNT(*), SUM(qty) FROM lab"
            " GROUP BY 1, 2, 3 ORDER BY 1, 2, 3"):
        seg = "gear" if gear else "non_gear"
        out.setdefault(seg, {})[f"{outcome}|{signal or '-'}"] = {"auctions": n,
                                                                  "units_left": units}
    return out


def relist_evidence(conn) -> dict:
    """The paired test of the relist signal: for every auction that ended,
    whether a candidate (new, same item, suffix and quantity, price <=)
    appeared in its disappearance picture (m_end) and in its last picture,
    where it was still listed (m_last: the coincidence base rate). A
    cancellation signal should be more frequent at the disappearance than
    at a picture where nothing was taken back. Caveat: a cheaper new stack
    also makes a purchase of this one less likely, so the comparison is not
    a pure placebo for sales; expiries are not affected by that."""
    out: dict = {}
    for gear, outcome, signal, n, e1, l1, both, e_only in conn.execute(
            "SELECT gear, outcome, signal, COUNT(*), SUM(m_end > 0), SUM(m_last > 0),"
            " SUM(m_end > 0 AND m_last > 0), SUM(m_end > 0 AND m_last = 0) FROM lab"
            " WHERE has_last GROUP BY 1, 2, 3 ORDER BY 1, 2, 3"):
        seg = "gear" if gear else "non_gear"
        out.setdefault(seg, {})[f"{outcome}|{signal or '-'}"] = {
            "auctions": n, "candidate_at_disappearance": _share(e1, n),
            "candidate_at_last_sighting": _share(l1, n),
            "at_both": _share(both, n), "only_at_disappearance": _share(e_only, n)}
    mult: dict = defaultdict(dict)
    for gear, k, n in conn.execute(
            "SELECT gear, CASE WHEN m_end >= 3 THEN '3+' ELSE CAST(m_end AS TEXT) END, COUNT(*)"
            " FROM lab WHERE signal = 'relist' GROUP BY 1, 2 ORDER BY 1, 2"):
        mult["gear" if gear else "non_gear"][k] = n
    refs = conn.execute(
        "SELECT COUNT(*), SUM(NOT ref_found), SUM(ref_found AND NOT ref_new),"
        " SUM(ref_found AND NOT ref_new AND m_end > 0), SUM(ref_found AND NOT ref_new AND"
        " m_end = 0), SUM(ref_reappeared) FROM lab WHERE signal = 'relist'").fetchone()
    return {"paired_test": out,
            "candidates_at_disappearance_of_relist_labels": dict(mult),
            "relist_references": {
                "relist_labels": refs[0], "reference_not_stored": refs[1],
                "reference_not_new_in_that_picture": refs[2],
                "of_which_another_new_candidate": refs[3],
                "of_which_no_new_candidate": refs[4],
                "reference_reappears_at_some_time": refs[5],
                "note": "a reference that was not new in that picture is a reappeared"
                        " auction (A2-01): it is not evidence of a relist; with another new"
                        " candidate the signal would stand after the A2-01 repair"}}


def _share(k, n) -> dict:
    return {"n": int(k or 0), "share": round((k or 0) / n, 4) if n else None}


def seller_identity(conn) -> dict:
    """Whether stored in-game scans can tell the seller of a relist pair."""
    try:
        total, with_seller = conn.execute(
            "SELECT COUNT(*), SUM(seller != '') FROM addon_auctions").fetchone()
        pairs = conn.execute(
            "SELECT COUNT(*) FROM lab l WHERE l.signal = 'relist' AND EXISTS (SELECT 1 FROM"
            " addon_auctions x WHERE x.auction_id = l.aid AND x.seller != '') AND EXISTS"
            " (SELECT 1 FROM addon_auctions y WHERE y.auction_id = l.ref AND y.seller != '')"
            ).fetchone()[0]
    except Exception as exc:  # noqa: BLE001 - an old copy without addon.db
        return {"available": False, "why": str(exc)}
    return {"available": True, "in_game_rows": total, "rows_with_seller": int(with_seller or 0),
            "relist_pairs_with_both_sellers": pairs,
            "conclusion": "the storage cannot identify a relist by its seller"
                          if not pairs else "some pairs can be checked by seller"}


# -- 3. label scenarios (offline rules on the same frozen features) -------------------------
RELIST = {
    "existing": "signal = 'relist'",
    "new_reference": "signal = 'relist' AND m_end > 0",
    "strict": "signal = 'relist' AND m_end = 1 AND m_last = 0",
    "off": "0"}
UNDERCUT = {"existing": "signal = 'undercut'", "off": "0"}
UNKNOWN = {
    "weighted": "COALESCE(p_sold, w_uni)",
    "relist_checked": "CASE WHEN m_end > 0 THEN 0.0 ELSE COALESCE(p_sold, w_uni) END",
    "left_unknown": "NULL"}
REAPPEARED = {"kept": "1", "left_out": "NOT reappeared"}
SCENARIOS = {
    "S0 existing classifier": {},
    "S1 A2-01 isolated (reappeared auctions left out, references re-checked)":
        {"reappeared": "left_out", "relist": "new_reference"},
    "E1 relist only with a new reference": {"relist": "new_reference"},
    "E2 relist only with one candidate absent from the last picture": {"relist": "strict"},
    "E3 relist never a cancellation": {"relist": "off"},
    "E4 undercut never a cancellation": {"undercut": "off"},
    "E5 unknowns relist-checked (A2-02)": {"unknown": "relist_checked"},
    "E6 unknowns left unknown": {"unknown": "left_unknown"},
}
CUMULATIVE = {"reappeared": "left_out", "relist": "strict", "unknown": "relist_checked"}
DEFAULT = {"reappeared": "kept", "relist": "existing", "undercut": "existing",
           "unknown": "weighted"}


def _scenario_sql(rules: dict) -> str:
    r = {**DEFAULT, **rules}
    cancelled = (f"(outcome = 'sold' AND (({RELIST[r['relist']]}) OR"
                 f" ({UNDERCUT[r['undercut']]})))")
    weight = UNKNOWN[r["unknown"]]
    return f"""SELECT item, sfx, gear, liq,
      SUM(CASE WHEN {cancelled} THEN sq - qty ELSE sq END) genuine,
      SUM(CASE WHEN {cancelled} THEN qty ELSE 0 END) cancelled,
      SUM(CASE WHEN outcome = 'expired' THEN qty ELSE 0 END) expired,
      SUM(CASE WHEN outcome = 'unknown' THEN qty ELSE 0 END) unknown,
      SUM(CASE WHEN outcome = 'unknown' THEN qty * COALESCE({weight}, 0) ELSE 0 END) unk_sold,
      SUM(CASE WHEN outcome = 'sold' AND NOT {cancelled} THEN 1 ELSE 0 END) sold_auctions,
      SUM(CASE WHEN {cancelled} THEN 1 ELSE 0 END) cancelled_auctions
      FROM lab WHERE gap_ok AND ({REAPPEARED[r['reappeared']]}) GROUP BY 1, 2, 3, 4"""


def scenario(conn, rules: dict) -> dict:
    """Per (item, suffix): units by class and the demand proxy (genuine
    sold units plus the unknowns' weighted share), as kpis._UNITS counts
    them, under one set of label rules."""
    out = {}
    for item, sfx, gear, liq, gen, can, exp, unk, unk_sold, sa, ca in conn.execute(
            _scenario_sql(rules)):
        out[f"{item}|{sfx}"] = {"gear": gear, "liq": liq, "genuine": gen or 0,
                                "cancelled": can or 0, "expired": exp or 0,
                                "unknown": unk or 0, "unknown_as_sold": unk_sold or 0.0,
                                "sold_auctions": sa or 0, "cancelled_auctions": ca or 0}
    return out


def totals(rows: dict) -> dict:
    def add(rs):
        t = {k: 0.0 for k in ("genuine", "cancelled", "expired", "unknown", "unknown_as_sold",
                              "sold_auctions", "cancelled_auctions")}
        for r in rs:
            for k in t:
                t[k] += r[k]
        t["demand_proxy"] = t["genuine"] + t["unknown_as_sold"]
        return {k: round(v, 1) for k, v in t.items()}
    out = {"all": add(rows.values())}
    for seg, g in (("gear", 1), ("non_gear", 0)):
        out[seg] = add(r for r in rows.values() if r["gear"] == g)
    for liq in sorted({r["liq"] for r in rows.values()}):
        out[f"liquidity:{liq}"] = add(r for r in rows.values() if r["liq"] == liq)
    return out


def demand_change(base: dict, other: dict) -> dict:
    """Per item and suffix, the demand proxy's relative change against S0:
    distribution, share of items moved by RELEVANT_CHANGE or more, both
    directions, and the largest movers."""
    rel, moved_up, moved_down, n = [], 0, 0, 0
    tops = []
    for k in sorted(set(base) | set(other)):
        b = base.get(k, {})
        o = other.get(k, {})
        bd = b.get("genuine", 0) + b.get("unknown_as_sold", 0)
        od = o.get("genuine", 0) + o.get("unknown_as_sold", 0)
        if bd <= 0 and od <= 0:
            continue
        n += 1
        r = (od - bd) / bd if bd > 0 else None
        if r is not None:
            rel.append(r)
            if r >= RELEVANT_CHANGE:
                moved_up += 1
            elif r <= -RELEVANT_CHANGE:
                moved_down += 1
        tops.append((abs(od - bd), k, round(bd, 1), round(od, 1)))
    tops.sort(reverse=True)
    return {"items": n, "relative_change": ci._dist(rel), "up_10pct": moved_up,
            "down_10pct": moved_down, "largest_unit_changes": [
                {"item": k, "s0": b, "scenario": o} for _d, k, b, o in tops[:TOP]]}


def scenarios(conn) -> dict:
    """Each correction alone, the cumulative candidate set and leave-one-out
    from it, on the same frozen features (no statistic recomputed here)."""
    base = scenario(conn, {})
    out = {}
    runs = dict(SCENARIOS)
    runs["C cumulative (S1 + E2 + E5)"] = dict(CUMULATIVE)
    for f in CUMULATIVE:
        runs[f"C without {f}"] = {k: v for k, v in CUMULATIVE.items() if k != f}
    for name, rules in runs.items():
        rows = base if not rules else scenario(conn, rules)
        out[name] = {"rules": {**DEFAULT, **rules}, "totals": totals(rows),
                     "demand_vs_s0": demand_change(base, rows) if rules else None}
    return out


# -- 4. own results: the classifier against your mails (validation) -------------------------
OWN_TRUTH = ("all_sold", "partial_sale", "none_sold", "cancelled", "unresolved", "ambiguous")


def own_truth(s: dict, ambiguous: bool) -> str:
    if ambiguous:
        return "ambiguous"
    if s["unresolved"]:
        return "unresolved"
    if s["cancellation"]:
        return "cancelled"
    if s["all_units_sold"]:
        return "all_sold"
    if s["partial_sale"]:
        return "partial_sale"
    return "none_sold"


def _own_features(conn, region: str, house: int, aid: int) -> dict | None:
    r = conn.execute(
        "SELECT item_id, COALESCE(suffix, ''), outcome, COALESCE(cancel_signal, ''),"
        " cancel_ref, quantity, sold_quantity, start_quantity, unit_price, p_sold, time_left,"
        " ended_at, last_seen, first_seen FROM auctions WHERE region = ? AND house_id = ? AND"
        " auction_id = ?", (region, house, aid)).fetchone()
    if r is None:
        return None
    item, sfx, outcome, signal, ref, qty, sq, q0, price, p_sold, tl, end, last, first = r

    def cands(t):
        if t is None or price is None:
            return 0
        return conn.execute(
            "SELECT COUNT(*) FROM auctions INDEXED BY ix_auctions_item WHERE region = ? AND"
            " house_id = ? AND item_id = ? AND first_seen = ? AND COALESCE(suffix, '') = ? AND"
            " start_quantity = ? AND unit_price <= ?",
            (region, house, item, t, sfx, qty, price)).fetchone()[0]
    return {"item": item, "suffix": sfx, "outcome": outcome or "listed", "signal": signal,
            "ref": ref, "quantity_left": qty, "sold_quantity": sq, "start_quantity": q0,
            "p_sold": p_sold, "time_left": tl, "ended_at": end, "last_seen": last,
            "first_seen": first, "m_end": cands(end) if end else 0,
            "m_last": cands(last) if first is not None and last is not None and first < last
            else 0, "reappeared": int(end is not None and last is not None and last > end)}


def label_of(f: dict, rules: dict) -> str:
    """The layer-2 class a set of label rules gives one auction."""
    r = {**DEFAULT, **rules}
    if f["outcome"] == "listed":
        return "still_listed"
    if r["reappeared"] == "left_out" and f["reappeared"]:
        return "left_out_reappeared"
    if f["outcome"] == "sold":
        relist = f["signal"] == "relist" and (
            r["relist"] == "existing" or (r["relist"] == "new_reference" and f["m_end"] > 0)
            or (r["relist"] == "strict" and f["m_end"] == 1 and f["m_last"] == 0))
        under = f["signal"] == "undercut" and r["undercut"] == "existing"
        return "cancelled" if relist or under else "sold"
    if f["outcome"] == "unknown":
        if r["unknown"] == "left_unknown":
            return "unknown"
        if r["unknown"] == "relist_checked" and f["m_end"] > 0:
            return "unknown_weight_0"
        return "unknown_weighted"
    return f["outcome"]


def own_validation(conn, region: str, posts: list, sem: dict, amb: dict, links: dict,
                   attr: dict) -> dict:
    """Your posts uniquely linked to an API auction (heuristic, never a
    confirmed identity), the unified outcome of your mails against the
    class each rule set gives that auction: confusion tables with explicit
    denominators, by segment; and evidence records of the disagreements."""
    rows = []
    for p in posts:
        cls, ident, _o, cands = links.get(p.key, ("none", None, None, ()))
        if cls != "unique" or ident is None:
            continue
        f = _own_features(conn, region, ident[0], ident[1])
        if f is None:
            continue
        truth = own_truth(sem[p.key], bool(amb.get(p.key)))
        rows.append({"post": p.key, "house": ident[0], "auction": ident[1], "truth": truth,
                     "segment": attr.get(p.key, ("other",))[0], "quantity": p.quantity,
                     "duration": p.duration_h, **f})
    runs = {"S0": {}, **{k.split(" ")[0]: v for k, v in SCENARIOS.items() if v},
            "C": dict(CUMULATIVE)}
    tables = {}
    for name, rules in runs.items():
        t: dict = defaultdict(lambda: defaultdict(int))
        for r in rows:
            t[r["truth"]][label_of(r, rules)] += 1
        tables[name] = {k: dict(sorted(v.items())) for k, v in sorted(t.items())}
    by_seg: dict = defaultdict(lambda: defaultdict(lambda: defaultdict(int)))
    for r in rows:
        by_seg[r["segment"]][r["truth"]][label_of(r, {})] += 1
    records = [{k: r[k] for k in ("post", "house", "auction", "truth", "segment", "quantity",
                                  "duration", "outcome", "signal", "ref", "m_end", "m_last",
                                  "time_left", "p_sold", "reappeared", "start_quantity",
                                  "quantity_left", "sold_quantity")}
               for r in rows if _disagrees(r["truth"], label_of(r, {}))]
    return {"universe": "posts with a unique heuristic API link (outcomes.api_links)",
            "evidence_grade": "heuristic_unique API link; mails paired by the unified engine",
            "selection": "linkability depends on the outcome (PR 10A / 10D): sold posts are"
                         " linked far less often than unsold ones; not representative",
            "posts": len(rows), "truth_counts": dict(sorted(_countk(rows, "truth").items())),
            "confusion_by_rules": tables,
            "confusion_s0_by_segment": {s: {k: dict(v) for k, v in t.items()}
                                        for s, t in sorted(by_seg.items())},
            "disagreement_records": records}


def _disagrees(truth: str, label: str) -> bool:
    if truth == "all_sold":
        return label not in ("sold",)
    if truth == "none_sold":
        return label in ("sold", "cancelled")
    return False


def _countk(rows: list, k: str) -> dict:
    out: dict = defaultdict(int)
    for r in rows:
        out[str(r[k])] += 1
    return out


def mail_identity_labels(conn, region: str, now: int) -> dict:
    """PR 7B's L1 set (mails that carry the auction id: sale mails only):
    what the classifier said of auctions you know were sold."""
    l1 = ci.l1_labels(conn, region, now)
    t: dict = defaultdict(lambda: defaultdict(int))
    for v in l1["clean"].values():
        t[v["truth"]][v["label"]] += 1
    return {"clean": len(l1["clean"]), "excluded": len(l1["excluded"]),
            "confusion": {k: dict(v) for k, v in sorted(t.items())},
            "note": "expiry mails carry no auction id: false sales cannot be seen here"}


# -- 5. unknown outcomes ---------------------------------------------------------------------
def unknown_profile(conn) -> dict:
    """Coverage of each class in units, and the unknowns' weights by segment
    and liquidity (the evidence behind A2-09 / A2-14)."""
    out: dict = {}
    for gear, liq, outcome, n, units, wsum, exact, mean_w in conn.execute(
            "SELECT gear, liq, outcome, COUNT(*), SUM(qty), SUM(qty * COALESCE(p_sold, w_uni)),"
            " SUM(p_sold IS NOT NULL), AVG(COALESCE(p_sold, w_uni)) FROM lab WHERE gap_ok"
            " GROUP BY 1, 2, 3 ORDER BY 1, 2, 3"):
        seg = "gear" if gear else "non_gear"
        d = out.setdefault(seg, {}).setdefault(liq, {})
        d[outcome or "listed"] = {"auctions": n, "units": units}
        if outcome == "unknown":
            d["unknown"].update({"weighted_sold_units": round(wsum or 0, 1),
                                 "exact_clock_share": round(exact / n, 4) if n else None,
                                 "mean_weight": round(mean_w or 0, 4)})
    bins: dict = {}
    for b, n, w in conn.execute(
            "SELECT CAST(MIN(COALESCE(p_sold, w_uni), 0.999) * 5 AS INT), COUNT(*),"
            " SUM(qty) FROM lab WHERE outcome = 'unknown' AND gap_ok GROUP BY 1 ORDER BY 1"):
        bins[f"{b / 5:.1f}-{(b + 1) / 5:.1f}"] = {"auctions": n, "units": w}
    return {"by_segment_liquidity": out, "weight_bins": bins}


def own_unknowns(rows: list) -> dict:
    """Your linked posts the classifier called unknown: their weight against
    what your mails say (the 2 / 48 of the audit, now with denominators)."""
    out: dict = defaultdict(lambda: {"n": 0, "sum_weight": 0.0, "weight_known": 0})
    for r in rows:
        if r["outcome"] != "unknown":
            continue
        d = out[r["truth"]]
        d["n"] += 1
        if r["p_sold"] is not None:
            d["weight_known"] += 1
            d["sum_weight"] += r["p_sold"]
    return {k: {"n": v["n"], "with_exact_clock": v["weight_known"],
                "mean_p_sold": round(v["sum_weight"] / v["weight_known"], 4)
                if v["weight_known"] else None} for k, v in sorted(out.items())}


# -- 6. target B candidate (layer 3, offline, versioned) -------------------------------------
def target_b_candidate(o: sb.Obs, h: int, cutoff: int, lag: float | None = None) -> str:
    """Why an observation is or is not a clean target B label at horizon h
    (TARGET_B_VERSION; review of PR 10D: contracted duration >= h, full
    stack, maturity, no unresolved identity or conflict, cancellations per
    the estimand, explicit timing uncertainty). 'eligible' or the first
    reason; never activated."""
    if o.excluded is not None:
        return f"excluded:{o.excluded}"
    if o.ambiguous:
        return "ambiguous_identity"
    if o.source == "api" or o.listing is None:
        return "contracted_duration_unknown"
    if o.listing < h - sb.EDGE_H:
        return "contracted_duration_shorter_than_h"
    if not sb.mature_for(o.posted_at, h, cutoff):
        return "not_mature"
    y = sb.outcome(o, "B", h, "full", lag=lag)
    if y is not None:
        return "eligible"
    if o.cancel_h is not None and o.cancel_h < h - sb.EDGE_H:
        return "cancelled_before_h"
    if not o.complete:
        return "unresolved"
    return "sale_timing_undetermined"


def target_b_sample(obs: list[sb.Obs], cutoff: int) -> dict:
    """How much target B reduces the sample per horizon (question 8): every
    U observation of the window with a model, reasons in order."""
    out: dict = {}
    for lag in (None, 1.0, 2.0):
        per = {}
        for h in sb.HORIZONS:
            reasons: dict = defaultdict(int)
            for o in obs:
                if o.model:
                    reasons[target_b_candidate(o, h, cutoff, lag)] += 1
            c_n = len(sb.select(obs, h, "C", common=False))
            per[h] = {"reasons": dict(sorted(reasons.items())),
                      "eligible": reasons.get("eligible", 0),
                      "production_c_observations": c_n}
        out["mail_time" if lag is None else f"sale_up_to_{lag:g}h_before_mail"] = per
    return {"version": TARGET_B_VERSION, "per_lag": out,
            "rules": ["known contracted listing >= h", "full stack", "mature (h + 8 h)",
                      "no ambiguous identity, conflict or unknown availability",
                      "cancellation before h censored", "sale timing established",
                      "API-only sales (duration unknown) out"]}


# -- the whole report ------------------------------------------------------------------------
def parameters() -> dict:
    return {"labelintegrity": {"version": LABELINTEGRITY_VERSION,
                               "TARGET_B_VERSION": TARGET_B_VERSION,
                               "LABEL_DAYS": LABEL_DAYS,
                               "NEW_POSTS_MARGIN_D": NEW_POSTS_MARGIN_D,
                               "RELEVANT_CHANGE": RELEVANT_CHANGE},
            "classifier": {"CANCEL_UNDERCUT": history.CANCEL_UNDERCUT,
                           "UNDERCUT": kpis.UNDERCUT, "MAX_GAP_H": kpis.MAX_GAP_H,
                           "EXACT_CLOCK": saleclock.EXACT_CLOCK,
                           "LAST_SHARE": saleclock.LAST_SHARE,
                           "EXPIRY_CLOCK": history.EXPIRY_CLOCK,
                           "REAPPEAR_FIX": history.REAPPEAR_FIX},
            "selectionbias": sb.parameters()["selectionbias"]}


def compute(conn, region: str = REGION) -> dict:
    """The whole diagnosis on an open copy (TEMP tables only)."""
    source_before = oc.inputs_hash(*oc.load(conn, region))
    d = sb.compute(conn, region, keep_obs=True)
    obs = d.pop("_obs")
    attr = d.pop("_attr")
    market, houses, cutoff = d["market"], tuple(d["houses"]), int(d["run_time"])
    gear = vb._gear_items(conn)
    liq = vb._liquidity(conn, region)
    window = build_features(conn, region, houses, cutoff, LABEL_DAYS, gear, liq, market)
    posts, mails = oc.load(conn, region)
    rec = oc.reconcile(posts, mails)
    u = ts.u_links(rec)
    mail_of = {m.key: m for m in mails}
    sem = {p.key: sb.semantics(p, u.get(p.key, []), mail_of) for p in posts}
    amb = rec.ambiguous_posts()
    links = oc.api_links(conn, region, posts)
    val = own_validation(conn, region, posts, sem, amb, links, attr)
    own_rows = _own_rows(conn, region, posts, sem, amb, links)
    result = {
        "version": LABELINTEGRITY_VERSION, "region": region, "market": market,
        "houses": list(houses), "cutoff": cutoff, "window": window,
        "inputs_hash": d["inputs_hash"], "selectionbias_main": d["main_analysis_sha256"],
        "inventory": inventory(),
        "labels": label_counts(conn),
        "relist": relist_evidence(conn),
        "seller_identity": seller_identity(conn),
        "scenarios": scenarios(conn),
        "unknowns": unknown_profile(conn),
        "own_validation": val,
        "own_unknowns": own_unknowns(own_rows),
        "mail_identity_labels": mail_identity_labels(conn, region, cutoff),
        "target_b": target_b_sample(obs["U"], cutoff),
        "timing": {"mail_lag": d["mail_lag"],
                   "mail_after_listing_end": d["mail_after_listing_end"],
                   "two_hour_timing": {k: v for k, v in
                                       d["semantics"]["U"]["sale_timing_uncertainty"].items()
                                       if k.startswith("B|full")},
                   "note": "sale time, API disappearance and mail time are three different"
                           " clocks; the mail-lag sample is a selected subset and is no"
                           " universal maximum"},
        "parameters": parameters()}
    for t in ("lab", "newp", "segs"):
        conn.execute(f"DROP TABLE IF EXISTS temp.{t}")
    source_after = oc.inputs_hash(*oc.load(conn, region))
    if source_after != source_before:
        raise LabelIntegrityError("the source evidence changed during the analysis")
    result["source_check"] = {"before": source_before, "after": source_after}
    result["main_analysis_sha256"] = ts.sha(json.dumps(result, sort_keys=True, default=str))
    return result


def _own_rows(conn, region, posts, sem, amb, links) -> list:
    rows = []
    for p in posts:
        cls, ident, _o, _c = links.get(p.key, ("none", None, None, ()))
        if cls != "unique" or ident is None:
            continue
        f = _own_features(conn, region, ident[0], ident[1])
        if f is not None:
            rows.append({**f, "truth": own_truth(sem[p.key], bool(amb.get(p.key)))})
    return rows


class LabelIntegrityError(Exception):
    pass


def run(folder: Path, stamp: str, work: Path, out: Path) -> dict:
    folder, work, out = Path(folder), Path(work), Path(out)
    for x in (work, out):
        if ci._overlap(folder, x):
            raise LabelIntegrityError(f"{x} may not overlap the backup folder")
    if out.exists() and any(out.iterdir()):
        raise LabelIntegrityError(f"{out} is not empty: never written over")
    files = ci.source_files(folder, stamp)
    work.mkdir(parents=True, exist_ok=True)
    started = int(time.time())
    before, result = ts._on_copy(folder, stamp, work, "labelintegrity", files,
                                 lambda c: compute(c, REGION))
    if before != result["inputs_hash"]:
        raise LabelIntegrityError("the copy changed while it was read")
    result["input_identity"] = {"inputs_hash": before,
                                "files": {k: {"name": v["name"], "sha256": v["sha256"],
                                              "bytes": v["bytes"]}
                                          for k, v in sorted(files.items())}}
    result["report_sha256"] = ts.report_sha256(result)
    result["run"] = {"backup": stamp, "code": ci.code_hash(), "started_at": started,
                     "finished_at": int(time.time()),
                     "volatile": "run metadata: not part of any deterministic hash"}
    out.mkdir(parents=True, exist_ok=True)
    (out / "labelintegrity.json").write_text(json.dumps(result, indent=1, sort_keys=True,
                                                        default=str), encoding="utf-8")
    return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m auction_forever.labelintegrity")
    ap.add_argument("backups")
    ap.add_argument("stamp")
    ap.add_argument("work")
    ap.add_argument("out")
    a = ap.parse_args(argv)
    try:
        res = run(Path(a.backups), a.stamp, Path(a.work), Path(a.out))
    except (LabelIntegrityError, sb.SelectionBiasError, ts.TruthSetError,
            ci.ImpactError) as exc:
        print(json.dumps({"refused": str(exc)}))
        return 2
    print(json.dumps({"main_analysis_sha256": res["main_analysis_sha256"],
                      "report_sha256": res["report_sha256"]}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
