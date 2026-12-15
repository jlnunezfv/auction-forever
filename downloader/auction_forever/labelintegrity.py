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

LABELINTEGRITY_VERSION = 2
TARGET_B_VERSION = 2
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
                   market: str = "", only_rule_rows: bool = False) -> dict:
    """TEMP tables of the copy: newp (every auction at its first sighting:
    the candidates of a relist) and lab (every auction of the market that
    ended in the window, with its label and the evidence around it):

    * m_end: auctions first seen in the picture where it disappeared, same
      house, item, suffix and quantity left, price <= its price (the relist
      candidates; reappeared auctions are not 'first seen' there);
    * m_last: the same count in its last picture, where it was still listed
      (nothing was taken back then): the coincidence base rate. NULL when
      that picture is also its first one (has_last = 0): candidates posted
      together with it are no placebo, so there is NO prior-picture evidence
      (never read as 'no candidate', review P0-69);
    * partial: units bought while it was listed (sold_quantity less the units
      left at the end for a sale, all of sold_quantity otherwise): evidence,
      kept apart from the terminal units the label decides;
    * ref_new / ref_found / ref_reappeared: the stored relist reference
      (same region and house) first seen in that picture, present, and
      reappearing at some time;
    * reappeared: the auction itself came back after its end (A2-01).

    The quantity compared is the units left at its last sighting (the
    stored quantity) against the candidates' first-seen stack: a change of
    quantity between the last picture and the disappearance is not seen.
    only_rule_rows: only the rows a label rule can change (unknowns and
    relist labels), for the correction-impact engine."""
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
    only = " AND (a.outcome = 'unknown' OR a.cancel_signal = 'relist')" if only_rule_rows else ""
    conn.execute(f"""
        CREATE TEMP TABLE lab AS SELECT
          a.house_id hid, a.auction_id aid, a.item_id item, COALESCE(a.suffix, '') sfx,
          a.outcome outcome, COALESCE(a.cancel_signal, '') signal, a.cancel_ref ref,
          a.quantity qty, COALESCE(a.sold_quantity, 0) sq, a.start_quantity q0,
          a.unit_price price, a.p_sold p_sold, a.time_left tl, a.ended_at ended_at,
          a.last_seen last_seen, a.first_seen first_seen,
          {w.replace('time_left', 'a.time_left').replace('ended_at', 'a.ended_at')
            .replace('last_seen', 'a.last_seen')} w_uni,
          (a.ended_at - a.last_seen <= {kpis.MAX_GAP_H * 3600}) gap_ok,
          CASE WHEN a.outcome = 'sold' THEN COALESCE(a.sold_quantity, 0) - a.quantity
               ELSE COALESCE(a.sold_quantity, 0) END partial,
          (SELECT COUNT(*) FROM newp n WHERE n.h = a.house_id AND n.i = a.item_id AND
             n.s = COALESCE(a.suffix, '') AND n.q = a.quantity AND n.t = a.ended_at AND
             n.p <= a.unit_price) m_end,
          CASE WHEN a.first_seen < a.last_seen THEN
            (SELECT COUNT(*) FROM newp n WHERE n.h = a.house_id AND n.i = a.item_id AND
               n.s = COALESCE(a.suffix, '') AND n.q = a.quantity AND n.t = a.last_seen AND
               n.p <= a.unit_price) END m_last,
          (a.first_seen < a.last_seen) has_last
        FROM auctions a INDEXED BY ix_auctions_ended
        WHERE a.region = ? AND a.house_id IN ({_marks(hs)}) AND a.ended_at > ? AND
          a.ended_at <= ? AND a.unit_price IS NOT NULL AND a.last_seen > ?{only}""",
                 (region, *hs, w0, cutoff, w0 - NEW_POSTS_MARGIN_D * 86400))
    for col in ("gear INTEGER", "liq TEXT", "variant INTEGER", "reappeared INTEGER",
                "ref_found INTEGER", "ref_new INTEGER", "ref_reappeared INTEGER"):
        conn.execute(f"ALTER TABLE lab ADD COLUMN {col}")
    conn.execute("UPDATE lab SET gear = COALESCE((SELECT gear FROM segs WHERE i = item AND"
                 " s = sfx), CASE WHEN sfx != '' THEN 1 ELSE 0 END), liq = COALESCE((SELECT"
                 " liq FROM segs WHERE i = item AND s = sfx), 'not_in_statistics'),"
                 " variant = (sfx != '')")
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
            "new_posts_read_from": w0 - NEW_POSTS_MARGIN_D * 86400,
            "rows": "rule rows only (unknowns, relist labels)" if only_rule_rows else "all"}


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


# the paired candidate-presence states (review P0-69): at the disappearance
# (E) and at the last picture where it was still listed (L); no prior-picture
# evidence (has_last = 0) is its own state, never 'no candidate'
STATES = {"E+L+": "m_end > 0 AND has_last AND m_last > 0",
          "E+L-": "m_end > 0 AND has_last AND m_last = 0",
          "E-L+": "m_end = 0 AND has_last AND m_last > 0",
          "E-L-": "m_end = 0 AND has_last AND m_last = 0",
          "E+ no prior picture": "m_end > 0 AND NOT has_last",
          "E- no prior picture": "m_end = 0 AND NOT has_last"}


def _states_sql(group: str, where: str = "1") -> str:
    cols = ", ".join(f"SUM({c})" for c in STATES.values())
    return f"SELECT {group}, COUNT(*), {cols} FROM lab WHERE {where} GROUP BY 1 ORDER BY 1"


def _states(row) -> dict:
    n = row[1]
    return {"auctions": n, **{k: _share(v, n) for k, v in zip(STATES, row[2:])}}


def _bucket(col: str) -> str:
    return (f"CASE WHEN {col} IS NULL THEN 'no prior picture' WHEN {col} >= 3 THEN '3+'"
            f" ELSE CAST({col} AS TEXT) END")


def relist_evidence(conn) -> dict:
    """The relist signal against candidate coincidence (descriptive only).

    * conditioned_on_classifier: the stored labels. The relist labels were
      selected BY a candidate at the disappearance, so their E+ share is 1
      by construction and their E+L- share does not estimate how many are
      real relists (review P0-69).
    * independent_of_signal: every disappearance by the classifier's own
      first inference (sold whatever its cancellation signal, expired,
      unknown), by segment (non-gear, gear base item, gear with a suffix)
      and liquidity: the same four states, never conditioned on the signal
      investigated. A cheaper new stack also lowers the chance of a sale,
      so even this is no placebo for sales; expiries are not affected.

    Neither is a precision of relist: no seller identity exists to say
    which candidate (if any) was a relist."""
    cond: dict = {}
    for row in conn.execute(_states_sql("gear || '|' || outcome || '|' ||"
                                        " CASE WHEN signal = '' THEN '-' ELSE signal END")):
        g, outcome, signal = row[0].split("|")
        cond.setdefault("gear" if g == "1" else "non_gear", {})[f"{outcome}|{signal}"] = \
            _states(row)
    indep: dict = {}
    seg = "CASE WHEN NOT gear THEN 'non_gear' WHEN variant THEN 'gear_suffix' ELSE 'gear_base' END"
    for row in conn.execute(_states_sql(f"{seg} || '|' || liq || '|' || outcome",
                                        "outcome IS NOT NULL")):
        sg, liq, outcome = row[0].split("|")
        indep.setdefault(sg, {}).setdefault(outcome, {})[liq] = _states(row)
    for row in conn.execute(_states_sql(f"{seg} || '|' || outcome", "outcome IS NOT NULL")):
        sg, outcome = row[0].split("|")
        indep[sg][outcome]["all"] = _states(row)
    mult: dict = defaultdict(lambda: defaultdict(dict))
    for gear, e, last, n in conn.execute(
            f"SELECT gear, {_bucket('m_end')}, {_bucket('m_last')}, COUNT(*) FROM lab"
            " WHERE signal = 'relist' GROUP BY 1, 2, 3 ORDER BY 1, 2, 3"):
        mult["gear" if gear else "non_gear"][f"end:{e}"][f"last:{last}"] = n
    strict = conn.execute(
        "SELECT SUM(m_end = 1), SUM(m_end = 1 AND has_last AND m_last = 0),"
        " SUM(m_end = 1 AND has_last AND m_last > 0), SUM(m_end = 1 AND NOT has_last),"
        " SUM(m_end = 1 AND has_last AND m_last = 0 AND NOT gap_ok) FROM lab"
        " WHERE signal = 'relist'").fetchone()
    refs = conn.execute(
        "SELECT COUNT(*), SUM(NOT ref_found), SUM(ref_found AND NOT ref_new),"
        " SUM(ref_found AND NOT ref_new AND m_end > 0), SUM(ref_found AND NOT ref_new AND"
        " m_end = 0), SUM(ref_reappeared) FROM lab WHERE signal = 'relist'").fetchone()
    return {"states": {k: v for k, v in STATES.items()},
            "conditioned_on_classifier": cond,
            "independent_of_signal": indep,
            "multiplicity_end_x_last_of_relist_labels": {k: dict(v) for k, v in mult.items()},
            "strict_single_candidate": {
                "relist_labels_with_one_candidate": strict[0],
                "absent_at_last_picture": strict[1],
                "present_at_last_picture": strict[2],
                "no_prior_picture_evidence": strict[3],
                "absent_but_gap_over_max": strict[4],
                "note": "version 1 counted 'no prior picture' as absent (m_last = 0); now it"
                        " never satisfies the strict rule"},
            "relist_references": {
                "relist_labels": refs[0], "reference_not_stored": refs[1],
                "reference_not_new_in_that_picture": refs[2],
                "of_which_another_new_candidate": refs[3],
                "of_which_no_new_candidate": refs[4],
                "reference_reappears_at_some_time": refs[5],
                "note": "a reference that was not new in that picture is a reappeared"
                        " auction (A2-01): it is not evidence of a relist; with another new"
                        " candidate the signal would stand after the A2-01 repair"},
            "limitations": [
                "the quantity compared is the units left at the last sighting; a change between"
                " the last picture and the disappearance is not seen",
                "a candidate is any new auction of the same item, suffix and stack at the same"
                " or a lower price; without a seller it can be anyone's",
                "the window holds the auctions that ended in LABEL_DAYS days; older pictures"
                " may be pruned (retention), so longer windows are not comparable"]}


def _share(k, n) -> dict:
    return {"n": int(k or 0), "share": round((k or 0) / n, 4) if n else None}


def seller_identity(conn, region: str) -> dict:
    """Whether stored seller evidence can tell the seller of a relist pair,
    with the full API identity (region, house, auction) on both sides
    (review P0-69). Two sources: addon_sellers (sellers learnt from in-game
    scans matched to the API, keyed by region, house and auction) and the
    in-game rows themselves, read only when the row was matched to an API
    auction ('matched') of the scan's API house and region, and the scan
    was taken while that auction was listed. Client-side ids are never
    compared with API ids (not one namespace)."""
    try:
        total, with_seller, t0, t1 = conn.execute(
            "SELECT COUNT(*), SUM(seller != ''), MIN(CASE WHEN seller != '' THEN s.started_at"
            " END), MAX(CASE WHEN seller != '' THEN s.started_at END) FROM addon_auctions x"
            " LEFT JOIN addon_scans s ON s.scan_id = x.scan_id").fetchone()
        known, k0, k1 = conn.execute(
            "SELECT COUNT(*), MIN(seen_at), MAX(seen_at) FROM addon_sellers WHERE region = ?",
            (region,)).fetchone()
        sellers = (
            "SELECT seller FROM addon_sellers WHERE region = ? AND house_id = {h} AND"
            " auction_id = {a} UNION SELECT x.seller FROM addon_auctions x JOIN addon_scans s"
            " ON s.scan_id = x.scan_id WHERE x.seller != '' AND x.match = 'matched' AND"
            " s.region = ? AND s.api_house_id = {h} AND x.auction_id = {a} AND"
            " s.api_taken_at BETWEEN {f} AND {t}")
        own = sellers.format(h="l.hid", a="l.aid", f="l.first_seen", t="l.last_seen")
        ref = sellers.format(h="l.hid", a="l.ref", f="r.first_seen", t="r.last_seen")
        one, both, same = conn.execute(
            f"SELECT SUM(EXISTS ({own})), SUM(EXISTS ({own}) AND EXISTS ({ref})),"
            f" SUM(EXISTS (SELECT seller FROM ({own}) INTERSECT SELECT seller FROM ({ref})))"
            " FROM lab l LEFT JOIN auctions r ON"
            " r.region = ? AND r.house_id = l.hid AND r.auction_id = l.ref"
            " WHERE l.signal = 'relist'",
            (region, region, region, region, region, region, region, region, region, region,
             region)).fetchone()
    except Exception as exc:  # noqa: BLE001 - an old copy without addon.db
        return {"available": False, "why": str(exc)}
    pairs = int(both or 0)
    return {"available": True, "in_game_rows": total, "rows_with_seller": int(with_seller or 0),
            "rows_with_seller_scanned_between": [t0, t1],
            "addon_sellers_rows": known, "addon_sellers_seen_between": [k0, k1],
            "relist_labels_with_seller": int(one or 0),
            "relist_pairs_with_both_sellers": pairs,
            "relist_pairs_same_seller": int(same or 0),
            "identity": "region + house + API auction id on both sides; in-game rows only when"
                        " matched to that API auction and scanned while it was listed",
            "scope": "sellers are stored only for the scans the addon kept (own auctions and"
                     " the newest scans); older scans are not retained",
            "conclusion": "the storage cannot identify a relist by its seller"
                          if not pairs else "some pairs can be checked by seller"}


# -- 3. label scenarios (offline rules on the same frozen features) -------------------------
# The event class and the weight used to estimate sold units are separate
# (review P0-70). A relist label the rule no longer supports either goes back
# to the disappearance inference (sold) or stays UNCERTAIN (neither sale nor
# cancellation supported); uncertain units are a class of their own with the
# weight the engine gives an unknown (p_sold, else the uniform weight) as a
# point and 0 / 1 as bounds.
STRICT = "(signal = 'relist' AND m_end = 1 AND has_last AND m_last = 0 AND gap_ok)"
RELIST = {
    "existing": "signal = 'relist'",
    "new_reference": "signal = 'relist' AND m_end > 0",
    "strict": STRICT,
    "strict_else_unknown": STRICT,
    "off": "0"}
RELIST_UNCERTAIN = {"strict_else_unknown": f"(signal = 'relist' AND NOT {STRICT})"}
UNDERCUT = {"existing": "signal = 'undercut'", "off": "0"}
# the weight of an unknown end (estimating sold units, not its class);
# relist_zero is a heuristic policy choice, no_terminal the lower bound
UNKNOWN = {
    "weighted": "COALESCE(p_sold, w_uni)",
    "relist_zero": "CASE WHEN m_end > 0 THEN 0.0 ELSE COALESCE(p_sold, w_uni) END",
    "no_terminal": "0.0"}
REAPPEARED = {"kept": "1", "left_out": "NOT reappeared"}
SCENARIOS = {
    "S0 existing classifier": {},
    "S1x A2-01 exclusion approximation (reappeared left out, references re-checked)":
        {"reappeared": "left_out", "relist": "new_reference"},
    "E1 relist only with a new reference": {"relist": "new_reference"},
    "E2 strict relist, else the disappearance inference (sold)": {"relist": "strict"},
    "E2u strict relist, else uncertain": {"relist": "strict_else_unknown"},
    "E3 relist never a cancellation": {"relist": "off"},
    "E4 undercut never a cancellation": {"undercut": "off"},
    "E5 unknown weight 0 with a relist candidate (heuristic)": {"unknown": "relist_zero"},
    "E6 unknowns add no terminal sale (lower bound)": {"unknown": "no_terminal"},
}
CUMULATIVE = {
    "C1": {"reappeared": "left_out", "relist": "strict", "unknown": "relist_zero"},
    "C2": {"reappeared": "left_out", "relist": "strict_else_unknown", "unknown": "relist_zero"}}
DEFAULT = {"reappeared": "kept", "relist": "existing", "undercut": "existing",
           "unknown": "weighted"}
UNIT_KEYS = ("partial", "terminal_sold", "cancelled", "uncertain", "expired", "unknown",
             "unknown_as_sold", "uncertain_as_sold", "left_out", "units_total",
             "sold_auctions", "cancelled_auctions", "uncertain_auctions", "negative_partial")


def _scenario_sql(rules: dict) -> str:
    r = {**DEFAULT, **rules}
    cancelled = (f"(outcome = 'sold' AND (({RELIST[r['relist']]}) OR"
                 f" ({UNDERCUT[r['undercut']]})))")
    uncertain = (f"(outcome = 'sold' AND {RELIST_UNCERTAIN[r['relist']]} AND NOT"
                 f" ({UNDERCUT[r['undercut']]}))" if r["relist"] in RELIST_UNCERTAIN else "0")
    weight = UNKNOWN[r["unknown"]]
    keep = REAPPEARED[r["reappeared"]]
    return f"""SELECT item, sfx, gear, liq,
      SUM(CASE WHEN {keep} THEN partial ELSE 0 END),
      SUM(CASE WHEN {keep} AND outcome = 'sold' AND NOT {cancelled} AND NOT {uncertain}
          THEN qty ELSE 0 END),
      SUM(CASE WHEN {keep} AND {cancelled} THEN qty ELSE 0 END),
      SUM(CASE WHEN {keep} AND {uncertain} THEN qty ELSE 0 END),
      SUM(CASE WHEN {keep} AND outcome = 'expired' THEN qty ELSE 0 END),
      SUM(CASE WHEN {keep} AND outcome = 'unknown' THEN qty ELSE 0 END),
      SUM(CASE WHEN {keep} AND outcome = 'unknown' THEN qty * {weight} ELSE 0 END),
      SUM(CASE WHEN {keep} AND {uncertain} THEN qty * COALESCE(p_sold, w_uni) ELSE 0 END),
      SUM(CASE WHEN {keep} THEN 0 ELSE partial + qty END),
      SUM(partial + qty),
      SUM(CASE WHEN {keep} AND outcome = 'sold' AND NOT {cancelled} AND NOT {uncertain}
          THEN 1 ELSE 0 END),
      SUM(CASE WHEN {keep} AND {cancelled} THEN 1 ELSE 0 END),
      SUM(CASE WHEN {keep} AND {uncertain} THEN 1 ELSE 0 END),
      SUM(partial < 0)
      FROM lab WHERE gap_ok AND outcome IS NOT NULL GROUP BY 1, 2, 3, 4"""


def scenario(conn, rules: dict) -> dict:
    """Per (item, suffix): units by class under one set of label rules. The
    partial purchases (bought while listed) are evidence and never move;
    only the terminal units (left at the end) change class. genuine =
    partial + terminal_sold, as kpis._UNITS counts it."""
    out = {}
    for row in conn.execute(_scenario_sql(rules)):
        item, sfx, gear, liq = row[:4]
        d = {k: (v or 0) for k, v in zip(UNIT_KEYS, row[4:])}
        d["genuine"] = d["partial"] + d["terminal_sold"]
        out[f"{item}|{sfx}"] = {"gear": gear, "liq": liq, **d}
    return out


def conservation(rows: dict) -> dict:
    """Every unit in exactly one class, none negative (review P0-70)."""
    bad, neg = [], []
    for k, r in rows.items():
        classes = (r["partial"] + r["terminal_sold"] + r["cancelled"] + r["uncertain"]
                   + r["expired"] + r["unknown"] + r["left_out"])
        if abs(classes - r["units_total"]) > 1e-6:
            bad.append(k)
        if any(r[c] < -1e-9 for c in ("terminal_sold", "cancelled", "uncertain", "expired",
                                       "unknown", "unknown_as_sold", "uncertain_as_sold",
                                       "left_out")):
            neg.append(k)
    return {"items": len(rows), "not_conserved": len(bad), "negative_class": len(neg),
            "negative_partial_rows": sum(r["negative_partial"] for r in rows.values()),
            "examples": sorted(bad + neg)[:5]}


def totals(rows: dict) -> dict:
    keys = UNIT_KEYS[:-1] + ("genuine",)

    def add(rs):
        t = {k: 0.0 for k in keys}
        for r in rs:
            for k in t:
                t[k] += r[k]
        t["demand_point"] = t["genuine"] + t["unknown_as_sold"] + t["uncertain_as_sold"]
        t["demand_lower"] = t["genuine"]
        t["demand_upper"] = t["genuine"] + t["unknown"] + t["uncertain"]
        return {k: round(v, 1) for k, v in t.items()}
    out = {"all": add(rows.values())}
    for seg, g in (("gear", 1), ("non_gear", 0)):
        out[seg] = add(r for r in rows.values() if r["gear"] == g)
    for liq in sorted({r["liq"] for r in rows.values()}):
        out[f"liquidity:{liq}"] = add(r for r in rows.values() if r["liq"] == liq)
    return out


def _demand(r: dict) -> float:
    return r.get("genuine", 0) + r.get("unknown_as_sold", 0) + r.get("uncertain_as_sold", 0)


def demand_change(base: dict, other: dict) -> dict:
    """Per item and suffix, the demand proxy's relative change against S0:
    distribution, items moved by RELEVANT_CHANGE or more both ways, items
    from zero to positive and back, and the largest movers."""
    rel, moved_up, moved_down, n, zero_pos, pos_zero = [], 0, 0, 0, 0, 0
    tops = []
    for k in sorted(set(base) | set(other)):
        bd, od = _demand(base.get(k, {})), _demand(other.get(k, {}))
        if bd <= 0 and od <= 0:
            continue
        n += 1
        zero_pos += bd <= 0 < od
        pos_zero += od <= 0 < bd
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
            "down_10pct": moved_down, "zero_to_positive": zero_pos, "positive_to_zero": pos_zero,
            "largest_unit_changes": [
                {"item": k, "s0": b, "scenario": o} for _d, k, b, o in tops[:TOP]]}


def scenario_runs() -> dict:
    runs = dict(SCENARIOS)
    for name, rules in CUMULATIVE.items():
        runs[f"{name} cumulative"] = dict(rules)
        for f in rules:
            runs[f"{name} without {f}"] = {k: v for k, v in rules.items() if k != f}
    return runs


def scenarios(conn, base: dict | None = None) -> dict:
    """Each correction alone, the cumulative candidate sets and leave-one-out
    from each, on the same frozen features (no statistic recomputed here)."""
    base = base if base is not None else scenario(conn, {})
    out = {}
    for name, rules in scenario_runs().items():
        rows = base if not rules else scenario(conn, rules)
        out[name] = {"rules": {**DEFAULT, **rules}, "totals": totals(rows),
                     "conservation": conservation(rows),
                     "demand_vs_s0": demand_change(base, rows) if rules else None}
    return out


def s0_fidelity(conn, region: str, houses, window: list, base: dict) -> dict:
    """S0 rebuilt here against kpis._UNITS run on the same copy and window
    (review P0-71): genuine, cancelled, expired and the unknowns' weighted
    units per item and suffix, with the effective EXACT_CLOCK."""
    prod: dict = defaultdict(lambda: [0.0, 0.0, 0.0, 0.0])
    sql = f"SELECT item_id, suffix, genuine, cancelled, expired, unk_sold FROM ({kpis._units_sql()})"
    for h in houses:
        for item, sfx, g, c, e, u in conn.execute(sql, (region, h, window[0], window[1])):
            d = prod[f"{item}|{sfx}"]
            d[0] += g or 0
            d[1] += c or 0
            d[2] += e or 0
            d[3] += u or 0
    diff = []
    for k in sorted(set(prod) | set(base)):
        p = prod.get(k, [0.0] * 4)
        b = base.get(k, {})
        mine = [b.get("genuine", 0), b.get("cancelled", 0), b.get("expired", 0),
                b.get("unknown_as_sold", 0)]
        if any(abs(x - y) > 1e-6 for x, y in zip(p, mine)):
            diff.append(k)
    tot = [round(sum(v[i] for v in prod.values()), 1) for i in range(4)]
    return {"items": len(set(prod) | set(base)), "items_different": len(diff),
            "examples": diff[:5], "production_totals": dict(zip(
                ("genuine", "cancelled", "expired", "unknown_as_sold"), tot)),
            "exact_clock": saleclock.EXACT_CLOCK,
            "note": "the window filter of this module also asks a last sighting after the"
                    " start of the new-post margin; a difference would show here"}


CONSUMERS = [
    {"code": "kpis._UNITS (rollups, sales_hourly)", "reads": "outcome, cancel_signal, p_sold",
     "in_7b_recompute": True},
    {"code": "analysis.market_v2 (statistics, export)", "reads": "via rollups; relist share"
     " from addon_sellers", "in_7b_recompute": True},
    {"code": "filltable.fields", "reads": "outcome = sold without a cancel signal",
     "in_7b_recompute": True},
    {"code": "ownresults (own calibration)", "reads": "API sales of mails (outcome sold)",
     "in_7b_recompute": True},
    {"code": "backtest (A/B arms)", "reads": "outcome, cancel_signal, p_sold",
     "in_7b_recompute": "when BACKTEST is on"},
    {"code": "survival / sellmodel (holdout)", "reads": "p_sold soft labels",
     "in_7b_recompute": False},
    {"code": "cancellations._signals (batch re-check)", "reads": "writes cancel_signal",
     "in_7b_recompute": False},
    {"code": "intrahour.refine", "reads": "writes p_sold (prepare_kpis only)",
     "in_7b_recompute": False},
    {"code": "portfolio, accounting, dashboard_data, checks, pitbacktest (7A)",
     "reads": "outcome, cancel_signal (display / replay)", "in_7b_recompute": False}]


# -- 3b. label rules applied on a throwaway copy, for the PR 7B engine (10E.2) --------------
LABEL_FLAGS = ("relist_strict", "relist_strict_else_unknown", "unknown_relist_zero",
               "unknown_no_terminal")
LABEL_RULE_DAYS = kpis.ENGINE_DAYS + 2     # every ended auction the statistics can read


def apply_rules(conn, region: str, now: int, flags: tuple) -> dict:
    """Writes the label rules into a COPY's auctions (correctionimpact.correct
    calls it for a label scenario; never on the app's database): the rows the
    statistics read (ended in LABEL_RULE_DAYS before `now`). The target rows
    are chosen on the stored labels first, so rules never feed each other
    (a relist made uncertain is not then relist-checked as an unknown).

    * relist_strict: a relist label without the strict evidence goes back to
      the disappearance inference (sold; cancel signal cleared);
    * relist_strict_else_unknown: it becomes unknown (its terminal units off
      sold_quantity; the engine then weighs it like any unknown);
    * unknown_relist_zero: an unknown with a relist candidate gets p_sold 0
      (a heuristic policy choice, not a proven correction);
    * unknown_no_terminal: every unknown gets p_sold 0 (the lower bound).
    p_sold changes act only with EXACT_CLOCK on (reported)."""
    flags = tuple(f for f in flags if f in LABEL_FLAGS)
    if "relist_strict" in flags and "relist_strict_else_unknown" in flags:
        raise LabelIntegrityError("two relist rules at once")
    houses = [h for (h,) in conn.execute("SELECT DISTINCT house_id FROM snapshots WHERE"
                                         " region = ? ORDER BY 1", (region,))]
    window = build_features(conn, region, houses, now, LABEL_RULE_DAYS, only_rule_rows=True)
    targets = {
        "relist_strict": f"outcome = 'sold' AND signal = 'relist' AND NOT {STRICT}",
        "relist_strict_else_unknown": f"outcome = 'sold' AND signal = 'relist' AND NOT {STRICT}",
        "unknown_relist_zero": "outcome = 'unknown' AND m_end > 0",
        "unknown_no_terminal": "outcome = 'unknown'"}
    sets = {
        "relist_strict": "cancel_signal = NULL, cancel_ref = NULL",
        "relist_strict_else_unknown": "outcome = 'unknown', sold_quantity = sold_quantity -"
                                      " quantity, cancel_signal = NULL, cancel_ref = NULL",
        "unknown_relist_zero": "p_sold = 0.0",
        "unknown_no_terminal": "p_sold = 0.0"}
    out: dict = {"window_days": LABEL_RULE_DAYS, "window": window["window"],
                 "exact_clock": saleclock.EXACT_CLOCK}
    for f in flags:
        conn.execute(f"DROP TABLE IF EXISTS temp.k_{f}")
        conn.execute(f"CREATE TEMP TABLE k_{f} AS SELECT hid, aid, item, qty FROM lab"
                     f" WHERE {targets[f]}")
    for f in flags:
        n, units = conn.execute(f"SELECT COUNT(*), SUM(qty) FROM k_{f}").fetchone()
        items = sorted(i for (i,) in conn.execute(f"SELECT DISTINCT item FROM k_{f}"))
        conn.execute(f"UPDATE auctions SET {sets[f]} FROM k_{f} k WHERE auctions.region = ? AND"
                     " auctions.house_id = k.hid AND auctions.auction_id = k.aid", (region,))
        out[f] = {"rows": n, "units": units or 0, "items": items,
                  "effective": f.startswith("relist") or saleclock.EXACT_CLOCK}
        conn.execute(f"DROP TABLE temp.k_{f}")
    for t in ("lab", "newp", "segs"):
        conn.execute(f"DROP TABLE IF EXISTS temp.{t}")
    return out


# the 7B runs of 10E.2 (each against S0r; S1 is 7B's actual A2-01 repair alone)
C1 = ("reappear", "relist_strict", "unknown_relist_zero")
C2 = ("reappear", "relist_strict_else_unknown", "unknown_relist_zero")
LABEL_RUNS = (
    ("LS", ("relist_strict",), True),
    ("LU", ("relist_strict_else_unknown",), True),
    ("LZ", ("unknown_relist_zero",), True),
    ("LN", ("unknown_no_terminal",), True),
    ("C1", C1, True),
    ("C1-reappear", C1[1:], True),
    ("C1-relist", (C1[0], C1[2]), True),
    ("C1-unknown", C1[:2], True),
    ("C2", C2, True),
    ("C2-reappear", C2[1:], True),
    ("C2-unknown", C2[:2], True))
# C2-relist equals C1-relist (both: reappear + unknown_relist_zero)
KEY_FIELDS = ("sold_units", "cancelled_units", "expired_units", "unknown_share", "cancel_share",
              "velocity_per_hour", "demand_2h_p50", "demand_8h_p50", "demand_24h_p50",
              "p25", "p50", "p75", "p90", "prob_2h", "prob_8h", "prob_24h",
              "model_prob_2h", "model_prob_8h", "model_prob_24h", "rec_price", "rec_listing",
              "rec_prob_2h", "rec_prob_8h", "rec_prob_24h", "price_2h_80", "price_8h_80",
              "price_24h_80", "listing_2h", "listing_8h", "listing_24h", "sell_when",
              "own_offset", "shrink_weight")


def _zero_moves(base: dict, other: dict, col: str) -> dict:
    up = down = 0
    for k in set(base["kpis"]) | set(other["kpis"]):
        a = (base["kpis"].get(k) or {}).get(col) or 0
        b = (other["kpis"].get(k) or {}).get(col) or 0
        up += a <= 0 < b
        down += b <= 0 < a
    return {"zero_to_positive": up, "positive_to_zero": down}


def impact_report(folder: Path, stamp: str, work: Path, region: str = REGION,
                  settings: dict | None = None) -> dict:
    """10E.2: every label run of the PR 7B engine against S0r (the rebuilt-
    rollup baseline), with the same inputs and effective settings (each run
    file is checked against them), through 7B's own comparison: statistics,
    exported projection, thresholds, cohorts (gear / liquidity / direct vs
    market-wide), near-threshold rows, the calibration path (an incidental
    refit by the unchanged engine), key fields and zero-to-positive moves.
    No second statistical engine; no predictive or economic claim."""
    from . import pitbacktest
    conn = pitbacktest.open_backup(folder, stamp)
    try:
        run = ci.stored_run(conn, region, settings)
        inputs = ci.inputs_of(conn, folder, stamp, region, run, None, None)
        stored = ci.kpi_rows(conn, region)
        classes = ci.item_classes(conn)
        days: dict = {}
        for (h,) in conn.execute("SELECT DISTINCT house_id FROM snapshots WHERE region = ?",
                                 (region,)).fetchall():
            for day in range(run["now"] // 86400 - kpis.ENGINE_DAYS - 1, run["now"] // 86400 + 1):
                st = kpis.day_status(conn, region, h, day)
                days[st] = days.get(st, 0) + 1
    finally:
        conn.close()
    names = ["S0", "S0r", "S1"] + [n for n, _f, _r in LABEL_RUNS]
    heads: dict = {}

    def load(n: str) -> dict:
        # One run at a time: fourteen 7B result files at once exhaust memory.
        r = ci.load_scenario(Path(work), n, inputs)
        if r is None:
            raise LabelIntegrityError(f"scenario {n} not computed yet (--scenario {n})")
        heads[n] = {"flags": r["flags"], "seconds": r.get("seconds"),
                    "content_sha256": r["content_sha256"]}
        return r

    out: dict = {}
    with ci.settings_in_effect(run):
        s0, s0r = load("S0"), load("S0r")
        acceptance = {"S0_equals_stored": ci.stored_equal(stored, s0),
                      "rollup_rebuild_S0_vs_S0r": ci._strip(ci.compare(s0, s0r)),
                      "label_score_S0r": ci.l1_score(s0r)}
        del s0, stored
        for n in names[2:]:
            r = load(n)
            cmp = ci.compare(s0r, r)
            touched = {str(i) for t in r["touched"].values() if isinstance(t, dict)
                       for i in t.get("items", [])}
            for t in r["touched"].get("labels", {}).values():
                if isinstance(t, dict):
                    touched |= {str(i) for i in t.get("items", [])}
            direct = [k for k in cmp["changed_keys"] if k.split("|")[1] in touched]
            out[n] = {
                "flags": r["flags"],
                "touched": {c: ({k: v for k, v in t.items() if k != "items"}
                                | {"items": len(t["items"])} if isinstance(t, dict)
                                and "items" in t else
                                {f: ({k: v for k, v in x.items() if k != "items"}
                                     | {"items": len(x["items"])}) if isinstance(x, dict)
                                 and "items" in x else x for f, x in t.items()})
                            for c, t in r["touched"].items()},
                "comparison": ci._strip(cmp),
                "direct_vs_market_wide": {"rows_changed": len(cmp["changed_keys"]),
                                          "direct": len(direct),
                                          "market_wide": len(cmp["changed_keys"]) - len(direct)},
                "key_fields": {c: cmp["columns"][c] for c in KEY_FIELDS if c in cmp["columns"]},
                "zero_moves": {c: _zero_moves(s0r, r, c) for c in ("sold_units",
                                                                   "velocity_per_hour")},
                "cohorts": ci.cohorts(s0r, cmp, touched, classes),
                "near_threshold": ci.near_threshold(cmp),
                "calibration_path": ci.calibration_path(cmp),
                "label_score_vs_sale_mails": ci.l1_score(r)}
            del r, cmp
    results = {"acceptance": acceptance, "runs": out,
               "day_status_in_engine_window": dict(sorted(days.items())),
               "thresholds": {"relevant_price_rel": ci.RELEVANT_PRICE,
                              "relevant_chance_abs": ci.RELEVANT_CHANCE,
                              "relevant_demand_rel": RELEVANT_CHANGE},
               "not_evaluated": "predictive accuracy and economic improvement: no recorded"
                                " forecasts, no replay; a changed exported field is not a"
                                " changed decision (7B POLICY_NOTE)",
               "incidental_refit": "the unchanged engine refits market-level figures"
                                   " (calibration, probabilities) on an isolated copy;"
                                   " calibration_path counts rows changed only that way"}
    header = {"inputs": inputs, "settings_effective": ci.effective_settings(run["settings"]),
              "runs": {n: heads[n] for n in names},
              "production_unchanged": True}
    return {"header": header, "results": results,
            "results_sha256": ts.sha(json.dumps(results, sort_keys=True, default=str))}


# -- 3c. retention-safe sensitivity (review P0-74) --------------------------------------------
# The 7B runs add up every rollup day again from the surviving auctions,
# also the days whose completeness cannot be established (kpis.day_status
# 'unknown' or 'incomplete'). These runs keep the stored sums of such days
# and add up again only the complete days (kpis.redo_rollup_days, the
# retention-aware path of A2-01). Unknown completeness is not evidence that
# rows were deleted: it means the stored sums cannot be checked.
RETENTION_RUNS = (("R0", ()), ("RLS", ("relist_strict",)), ("RLZ", ("unknown_relist_zero",)),
                  ("RC2", C2))
RETENTION_PAIRS = (("RLS", "LS"), ("RLZ", "LZ"), ("RC2", "C2"))   # against the full rebuild


def retention_safe_rebuild(conn, region: str) -> dict:
    """Adds up again, from the (corrected) auctions, only the rollup days of
    known completeness; the stored sums of every other day are kept as they
    are. Returns the days per status."""
    days: dict = {}
    counts: dict = {}
    for (house,) in conn.execute("SELECT DISTINCT house_id FROM snapshots WHERE region = ?"
                                 " ORDER BY 1", (region,)).fetchall():
        row = conn.execute("SELECT ended_to FROM kpi_rollup_state WHERE region = ? AND"
                           " house_id = ?", (region, house)).fetchone()
        first = conn.execute("SELECT MIN(day) FROM (SELECT MIN(day) AS day FROM kpi_daily"
                             " WHERE region = ? AND house_id = ? UNION ALL SELECT MIN(day)"
                             " FROM kpi_hours WHERE region = ? AND house_id = ?)",
                             (region, house, region, house)).fetchone()[0]
        if not row or not row[0] or first is None:
            continue
        for day in range(int(first), int(row[0]) // 86400 + 1):
            status = kpis.day_status(conn, region, house, day)
            counts[status] = counts.get(status, 0) + 1
            if status == "complete":
                days.setdefault((region, house), set()).add(day)
    redone = kpis.redo_rollup_days(conn, days)
    return {"days_by_status": dict(sorted(counts.items())), "days_added_up_again": redone,
            "stored_sums_kept": sum(v for k, v in counts.items() if k != "complete")}


def run_retention_scenario(folder: Path, stamp: str, work: Path, region: str, name: str,
                           run: dict, inputs: dict) -> dict:
    """One retention-safe run in its own copy of the backup: the same
    corrections (correctionimpact.correct), then retention_safe_rebuild
    instead of the full rebuild, then the unchanged recompute. Written to
    its own work folder (its own inputs and code identity)."""
    import shutil
    ci.bind_work(work, inputs)
    done = ci.load_scenario(work, name, inputs)
    if done is not None:
        return done
    flags = next(f for n, f in RETENTION_RUNS if n == name)
    copy_dir = ci.new_copy_dir(work, name)
    started = time.monotonic()
    try:
        hist = ci.make_copy(folder, stamp, copy_dir, inputs["source_files"])
        if inputs.get("migrated_from") is not None:
            ci.migrate_copy(hist)
        conn = ci.connect_copy(hist)
        try:
            with ci.settings_in_effect(run):
                touched = ci.correct(conn, region, flags)
                rebuilt = retention_safe_rebuild(conn, region)
                ci.recompute(conn, region, run)
                rows = ci.kpi_rows(conn, region)
                result = {"name": name, "inputs": inputs, "flags": list(flags),
                          "rollups_rebuilt": "complete_days_only", "retention": rebuilt,
                          "touched": touched, "kpis": rows, "export": ci.exported(rows),
                          "labels": ci.label_mix(conn, region, run["now"],
                                                 inputs["label_window_days"]),
                          "l1": ci.l1_labels(conn, region, run["now"]),
                          "settings_effective": ci.effective_settings(run["settings"]),
                          "seconds": round(time.monotonic() - started, 1)}
        finally:
            conn.close()
    finally:
        shutil.rmtree(copy_dir, ignore_errors=True)
    return ci._save(work, name, result)


# -- 4. own results: the classifier against your mails (validation) -------------------------
OWN_TRUTH = ("all_sold", "partial_sale", "confirmed_expiry", "confirmed_cancellation",
             "cancellation_and_sale", "unresolved", "ambiguous")
TIMING_TOLERANCE_S = 3600   # a sale mail this much before the API last sighting: link doubtful


def own_truth(s: dict, ambiguous: bool) -> str:
    """The retrospective truth of one post from the whole backup's mails
    (semantics). A complete non-sale is a confirmed expiry only when no
    cancellation is among its returns (review P0-72)."""
    if ambiguous:
        return "ambiguous"
    if s["unresolved"]:
        return "unresolved"
    if s["cancellation"]:
        return "cancellation_and_sale" if s["any_units_sold"] else "confirmed_cancellation"
    if s["all_units_sold"]:
        return "all_sold"
    if s["partial_sale"]:
        return "partial_sale"
    return "confirmed_expiry"


def own_truth_obs(o: sb.Obs) -> str:
    """The same truth from a PR 10D observation (evidence at its vintage)."""
    if o.ambiguous:
        return "ambiguous"
    sold = sum(u for _t, u in o.sales)
    if not o.complete and sold < o.quantity:
        return "unresolved"
    if o.cancel_h is not None:
        return "cancellation_and_sale" if sold else "confirmed_cancellation"
    if sold >= o.quantity:
        return "all_sold"
    return "partial_sale" if sold else "confirmed_expiry"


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
    has_last = int(first is not None and last is not None and first < last)
    return {"item": item, "suffix": sfx, "outcome": outcome or "listed", "signal": signal,
            "ref": ref, "quantity_left": qty, "sold_quantity": sq, "start_quantity": q0,
            "p_sold": p_sold, "time_left": tl, "ended_at": end, "last_seen": last,
            "first_seen": first, "m_end": cands(end) if end else 0,
            "has_last": has_last, "m_last": cands(last) if has_last else None,
            "gap_ok": int(end is not None and last is not None
                          and end - last <= kpis.MAX_GAP_H * 3600),
            "reappeared": int(end is not None and last is not None and last > end)}


def label_of(f: dict, rules: dict) -> str:
    """The layer-2 class a set of label rules gives one auction."""
    r = {**DEFAULT, **rules}
    if f["outcome"] == "listed":
        return "still_listed"
    if r["reappeared"] == "left_out" and f["reappeared"]:
        return "left_out_reappeared"
    strict = (f["signal"] == "relist" and f["m_end"] == 1 and bool(f["has_last"])
              and f["m_last"] == 0 and bool(f.get("gap_ok", 1)))
    if f["outcome"] == "sold":
        if f["signal"] == "undercut" and r["undercut"] == "existing":
            return "cancelled"
        if f["signal"] != "relist":
            return "sold"
        rule = r["relist"]
        if rule == "existing" or (rule == "new_reference" and f["m_end"] > 0) \
                or (rule in ("strict", "strict_else_unknown") and strict):
            return "cancelled"
        return "uncertain" if rule == "strict_else_unknown" else "sold"
    if f["outcome"] == "unknown":
        if r["unknown"] == "no_terminal":
            return "unknown_no_terminal"
        if r["unknown"] == "relist_zero" and f["m_end"] > 0:
            return "unknown_weight_0"
        return "unknown_weighted"
    return f["outcome"]


def own_rules() -> dict:
    out: dict = {"S0": {}}
    for k, v in SCENARIOS.items():
        if v:
            out[k.split(" ")[0]] = v
    out.update(CUMULATIVE)
    return out


def population_of(o: sb.Obs | None, cutoff: int, api_last_seen: int | None) -> tuple:
    """(population state, timing) of one linked post (review P0-72): the PR
    10D common population first (evidence available at the run time, no
    import collision or decision conflict), then identity, completeness,
    maturity for its listing, then a sale mail earlier than the API's last
    sighting of the linked auction (the heuristic link is then doubtful)."""
    if o is None:
        pop = "not_in_10d_population"
    elif o.excluded:
        pop = f"excluded:{o.excluded}"
    elif o.ambiguous:
        pop = "ambiguous_identity"
    elif not o.complete:
        pop = "incomplete"
    elif not sb.mature_for(o.posted_at, o.listing or 48, cutoff):
        pop = "not_mature"
    else:
        pop = "clean"
    timing = "consistent"
    if o is not None and api_last_seen is not None:
        for t, _u in o.sales:
            if o.posted_at + t * 3600 < api_last_seen - TIMING_TOLERANCE_S:
                timing = "sale_mail_before_api_last_sighting"
    if pop == "clean" and timing != "consistent":
        pop = "temporally_uncertain"
    return pop, timing


def own_rows(conn, region: str, posts: list, sem: dict, amb: dict, links: dict, attr: dict,
             obs_posts: dict, cutoff: int) -> tuple[list, dict]:
    """Your posts with a unique heuristic API link (uniqueness judged over
    every post of the backup), each tagged with its PR 10D population state
    (review P0-72): clean = in the common population (evidence available at
    the run time, no import collision or decision conflict), unambiguous,
    complete, mature for its listing, and its sale mails not earlier than
    the API's last sighting of the linked auction. Both truths are kept: the
    retrospective one (whole backup) and the one at the 10D vintage."""
    rows: list = []
    funnel: dict = defaultdict(int)
    for p in posts:
        cls, ident, _o, _c = links.get(p.key, ("none", None, None, ()))
        funnel[f"link:{cls}"] += 1
        if cls != "unique" or ident is None:
            continue
        f = _own_features(conn, region, ident[0], ident[1])
        if f is None:
            funnel["link:unique_auction_not_stored"] += 1
            continue
        o = obs_posts.get(p.key)
        pop, timing = population_of(o, cutoff, f["last_seen"])
        funnel[f"population:{pop}"] += 1
        rows.append({"post": p.key, "house": ident[0], "auction": ident[1],
                     "truth": own_truth(sem[p.key], bool(amb.get(p.key))),
                     "truth_vintage": own_truth_obs(o) if o is not None else None,
                     "population": pop, "timing": timing,
                     "segment": attr.get(p.key, ("other",))[0], "quantity": p.quantity,
                     "duration": p.duration_h, **f})
    return rows, dict(sorted(funnel.items()))


EVIDENCE_KEYS = ("post", "house", "auction", "truth", "truth_vintage", "population", "segment",
                 "quantity", "duration", "outcome", "signal", "ref", "m_end", "m_last",
                 "has_last", "gap_ok", "time_left", "p_sold", "reappeared", "start_quantity",
                 "quantity_left", "sold_quantity")


def _confusion(rows: list, truth_key: str) -> dict:
    tables = {}
    for name, rules in own_rules().items():
        t: dict = defaultdict(lambda: defaultdict(int))
        for r in rows:
            t[r[truth_key]][label_of(r, rules)] += 1
        tables[name] = {k: {"n": sum(v.values()), **dict(sorted(v.items()))}
                        for k, v in sorted(t.items())}
    return tables


def own_validation(rows: list, funnel: dict) -> dict:
    """Confusion tables with explicit denominators (the n of each truth row)
    for two populations: retrospective (every uniquely linked post, truth
    from the whole backup) and clean (the PR 10D common population, truth
    at its vintage). Evidence records of every case whose class a candidate
    rule changes, and of the S0 disagreements."""
    clean = [r for r in rows if r["population"] == "clean"]
    by_seg: dict = defaultdict(lambda: defaultdict(lambda: defaultdict(int)))
    for r in rows:
        by_seg[r["segment"]][r["truth"]][label_of(r, {})] += 1
    changed = {}
    for name, rules in own_rules().items():
        if rules:
            changed[name] = [{**{k: r[k] for k in EVIDENCE_KEYS}, "s0": label_of(r, {}),
                              "rule": label_of(r, rules)}
                             for r in rows if label_of(r, rules) != label_of(r, {})]
    return {"universe": "posts with a unique heuristic API link (outcomes.api_links over every"
                        " post of the backup)",
            "evidence_grade": "heuristic_unique API link (post-to-API) + mail-to-post pairing"
                              " of the unified engine; never a confirmed identity",
            "selection": "linkability depends on the outcome (PR 10A / 10D): sold posts are"
                         " linked far less often than unsold ones; not representative",
            "funnel": funnel,
            "retrospective": {"posts": len(rows),
                              "truth_counts": dict(sorted(_countk(rows, "truth").items())),
                              "confusion_by_rules": _confusion(rows, "truth"),
                              "confusion_s0_by_segment": {
                                  s: {k: dict(v) for k, v in t.items()}
                                  for s, t in sorted(by_seg.items())}},
            "clean": {"posts": len(clean),
                      "truth_counts": dict(sorted(_countk(clean, "truth_vintage").items())),
                      "confusion_by_rules": _confusion(clean, "truth_vintage")},
            "changed_by_rule": changed,
            "disagreement_records": [{k: r[k] for k in EVIDENCE_KEYS} for r in rows
                                     if _disagrees(r["truth"], label_of(r, {}))]}


def _disagrees(truth: str, label: str) -> bool:
    if truth == "all_sold":
        return label not in ("sold",)
    if truth in ("confirmed_expiry", "confirmed_cancellation"):
        return label in ("sold", "cancelled") and not (
            truth == "confirmed_cancellation" and label == "cancelled")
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
    what your mails say, per population (retrospective, clean). Descriptive
    of a selected sample: never extrapolated to the market (review §2)."""
    out: dict = {}
    for pop, sel, key in (("retrospective", rows, "truth"),
                          ("clean", [r for r in rows if r["population"] == "clean"],
                           "truth_vintage")):
        d: dict = defaultdict(lambda: {"n": 0, "sum_weight": 0.0, "weight_known": 0})
        for r in sel:
            if r["outcome"] != "unknown":
                continue
            x = d[r[key]]
            x["n"] += 1
            if r["p_sold"] is not None:
                x["weight_known"] += 1
                x["sum_weight"] += r["p_sold"]
        out[pop] = {k: {"n": v["n"], "with_exact_clock": v["weight_known"],
                        "sum_p_sold": round(v["sum_weight"], 3),
                        "mean_p_sold": round(v["sum_weight"] / v["weight_known"], 4)
                        if v["weight_known"] else None} for k, v in sorted(d.items())}
    out["note"] = ("a selected, small sample: the weights are ordered in the right direction;"
                   " their absolute calibration is not established and not extrapolated")
    return out


# -- 6. target B candidate (layer 3, offline, versioned) -------------------------------------
UNCONDITIONAL = 1e9      # a sale may have happened at any time before its mail
ASSUMED_LAGS = (8.0, 4.0, 2.0, 1.0)
LEVELS = ("1_structurally_ineligible", "2_identified", "3_identified_only_under_assumption",
          "4_unknown_or_censored")


def target_b_level(o: sb.Obs, h: int, cutoff: int) -> tuple[str, str, float | None]:
    """Where one observation stands for target B at horizon h (TARGET_B_VERSION
    2, review P0-73): (level, reason, outcome under the reason's evidence).

    1. structural eligibility: common population, unambiguous identity,
       contracted listing known and >= h (API-only sales: duration unknown);
    2. identified from the evidence alone: a sale mailed by the horizon (it
       happened before its mail, and never after the contracted end), or a
       complete non-sale with no cancellation;
    3. identified only under a timing assumption: the mail-time convention
       (lag None) or a mail lag of at most L hours, or a cancellation read
       as happening when it was mailed;
    4. unknown or censored: not mature (h + MAIL_LAG_H, an assumption),
       cancelled before h, unresolved, or a sale that could fall either side
       of the horizon under every assumption.
    Level 5 (actual forecast eligibility) needs the recorded forecast: none
    exists in this backup (target_b_sample)."""
    if o.excluded is not None:
        return LEVELS[0], f"excluded:{o.excluded}", None
    if o.ambiguous:
        return LEVELS[0], "ambiguous_identity", None
    if o.source == "api" or o.listing is None:
        return LEVELS[0], "contracted_duration_unknown", None
    if o.listing < h - sb.EDGE_H:
        return LEVELS[0], "contracted_duration_shorter_than_h", None
    if not sb.mature_for(o.posted_at, h, cutoff):
        return LEVELS[3], "not_mature", None
    if o.cancel_h is not None and o.cancel_h < h - sb.EDGE_H:
        return LEVELS[3], "cancelled_before_h", None
    y = sb.outcome(o, "B", h, "full", lag=UNCONDITIONAL)
    if y is not None and not (y == 0.0 and o.cancel_h is not None):
        return LEVELS[1], "evidence", y
    if y == 0.0 and o.cancel_h is not None:
        return LEVELS[2], "cancellation_at_its_mail_time", y
    for lag in ASSUMED_LAGS + (None,):
        y = sb.outcome(o, "B", h, "full", lag=lag)
        if y is not None:
            return LEVELS[2], ("mail_time_convention" if lag is None
                               else f"sale_at_most_{lag:g}h_before_mail"), y
    if not o.complete:
        return LEVELS[3], "unresolved", None
    return LEVELS[3], "sale_timing_indeterminate", None


def target_b_sample(obs: list[sb.Obs], cutoff: int) -> dict:
    """How target B reduces the sample per horizon (question 8), by level,
    and the rates: unconditional evidence bounds (level 2 only; level 3 and
    indeterminate sales counted 0 / 1) apart from conditional sensitivity
    under each assumed mail lag. Every U observation with a model."""
    per = {}
    for h in sb.HORIZONS:
        levels: dict = defaultdict(lambda: defaultdict(int))
        ident = [0, 0]          # [n, sold] identified from evidence
        pool = []               # levels 2-3 and indeterminate sales: the rate's population
        for o in obs:
            if not o.model:
                continue
            lv, why, y = target_b_level(o, h, cutoff)
            levels[lv][why] += 1
            if lv == LEVELS[1]:
                ident[0] += 1
                ident[1] += int(y == 1.0)
            if lv in LEVELS[1:3] or why == "sale_timing_indeterminate":
                pool.append(o)
        open_ = len(pool) - ident[0]
        n = len(pool)
        cond = {}
        for lag in (None,) + ASSUMED_LAGS:
            est = und = sold = 0
            for o in pool:
                y = sb.outcome(o, "B", h, "full", lag=lag)
                if y is None:
                    und += 1
                else:
                    est += 1
                    sold += int(y == 1.0)
            cond["mail_time_convention" if lag is None else f"lag<={lag:g}h"] = {
                "established": est, "undetermined": und,
                "rate_established": round(sold / est, 4) if est else None,
                "lower": round(sold / (est + und), 4) if est + und else None,
                "upper": round((sold + und) / (est + und), 4) if est + und else None}
        per[h] = {"levels": {k: dict(sorted(v.items())) for k, v in sorted(levels.items())},
                  "unconditional_bounds": {
                      "identified": ident[0], "identified_sold": ident[1], "open": open_,
                      "lower": round(ident[1] / n, 4) if n else None,
                      "upper": round((ident[1] + open_) / n, 4) if n else None},
                  "conditional_sensitivity": cond,
                  "production_c_observations": len(sb.select(obs, h, "C", common=False))}
    return {"version": TARGET_B_VERSION, "per_horizon": per,
            "forecast_eligibility": {
                "eligible": 0, "reason": "no recorded forecast in this backup (the Decision"
                " Journal starts with Price Broker 2.10.0); a later backup must pair each"
                " label with the recorded probability, event, model family, price, quantity,"
                " duration, horizon and provenance; a recorded sellWithin that disagrees with"
                " the listing chosen is not eligible by itself; gear plan chances apart"},
            "assumptions": {"maturity_margin_h": sb.MAIL_LAG_H,
                            "note": "the maturity margin is an assumption, not a measured"
                                    " maximum; Brier / ECE are not evaluated on this backup"}}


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
    links = oc.api_links(conn, region, posts)       # uniqueness over every post
    obs_posts = {o.uid: o for o in obs["U"] if o.source == "post"}
    rows, funnel = own_rows(conn, region, posts, sem, amb, links, attr, obs_posts, cutoff)
    base = scenario(conn, {})
    result = {
        "version": LABELINTEGRITY_VERSION, "region": region, "market": market,
        "houses": list(houses), "cutoff": cutoff, "window": window,
        "inputs_hash": d["inputs_hash"], "selectionbias_main": d["main_analysis_sha256"],
        "inventory": inventory(), "consumers": CONSUMERS,
        "labels": label_counts(conn),
        "relist": relist_evidence(conn),
        "seller_identity": seller_identity(conn, region),
        "s0_fidelity": s0_fidelity(conn, region, houses, window["window"], base),
        "scenarios": scenarios(conn, base),
        "unknowns": unknown_profile(conn),
        "own_validation": own_validation(rows, funnel),
        "own_unknowns": own_unknowns(rows),
        "mail_identity_labels": mail_identity_labels(conn, region, cutoff),
        "target_b": target_b_sample(obs["U"], cutoff),
        "timing": {"mail_lag": d["mail_lag"],
                   "mail_after_listing_end": d["mail_after_listing_end"],
                   "two_hour_timing_10d": {k: v for k, v in
                                           d["semantics"]["U"]["sale_timing_uncertainty"]
                                           .items() if k.startswith("B|full")},
                   "note": "sale time, API disappearance and mail time are three different"
                           " clocks; the mail-lag sample is a selected subset and is no"
                           " universal maximum"},
        "parameters": parameters()}
    result["_s0_rows"] = base
    result["_s1x_rows"] = scenario(conn, SCENARIOS[next(k for k in SCENARIOS
                                                         if k.startswith("S1x"))])
    for t in ("lab", "newp", "segs"):
        conn.execute(f"DROP TABLE IF EXISTS temp.{t}")
    source_after = oc.inputs_hash(*oc.load(conn, region))
    if source_after != source_before:
        raise LabelIntegrityError("the source evidence changed during the analysis")
    result["source_check"] = {"before": source_before, "after": source_after}
    hashed = {k: v for k, v in result.items() if not k.startswith("_")}
    result["main_analysis_sha256"] = ts.sha(json.dumps(hashed, sort_keys=True, default=str))
    return result


def a201_actual(conn, region: str, houses, cutoff: int, gear: set, liq: dict, market: str,
                s0_rows: dict, s1x_rows: dict) -> dict:
    """The approved A2-01 historical repair (lifecycle.repair, PR 10B) run
    on this throwaway copy only, then the same window and S0 rules (review
    P0-71): what the actual repair changes, against the exclusion
    approximation S1x. Never in production, never an activation."""
    from . import lifecycle
    from .history import write_tx
    with write_tx(conn):
        rep = lifecycle.repair(conn, region, cutoff)
    build_features(conn, region, houses, cutoff, LABEL_DAYS, gear, liq, market)
    rows = scenario(conn, {})
    rel = relist_evidence(conn)
    for t in ("lab", "newp", "segs"):
        conn.execute(f"DROP TABLE IF EXISTS temp.{t}")
    return {"status": "isolated offline scenario on a throwaway copy; not an activation",
            "repair": {k: v for k, v in rep.items() if k != "items"} | {"items": len(rep["items"])},
            "evidence_grades": rep["evidence"],
            "totals": totals(rows), "conservation": conservation(rows),
            "demand_vs_s0": demand_change(s0_rows, rows),
            "demand_vs_s1x_approximation": demand_change(s1x_rows, rows),
            "relist_references_after": rel["relist_references"],
            "note": "the repair re-ends the reappeared auctions themselves; it does not re-check"
                    " the relist signals of OTHER auctions that cited them (their"
                    " cancel_signal stays as stored), unlike S1x"}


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
    s0_rows, s1x_rows = result.pop("_s0_rows"), result.pop("_s1x_rows")

    def actual(c):
        gear = vb._gear_items(c)
        liq = vb._liquidity(c, REGION)
        return a201_actual(c, REGION, tuple(result["houses"]), int(result["cutoff"]), gear,
                           liq, result["market"], s0_rows, s1x_rows)
    a_in, result["a201_actual"] = _on_copy_checked(folder, stamp, work, files, actual)
    if a_in != before:
        raise LabelIntegrityError("the two copies do not hold the same inputs")
    result["input_identity"] = {"inputs_hash": before,
                                "files": {k: {"name": v["name"], "sha256": v["sha256"],
                                              "bytes": v["bytes"]}
                                          for k, v in sorted(files.items())},
                                "copies": {"main": before, "a201_actual": a_in}}
    result["report_sha256"] = ts.report_sha256(result)
    result["run"] = {"backup": stamp, "code": ci.code_hash(), "started_at": started,
                     "finished_at": int(time.time()),
                     "volatile": "run metadata: not part of any deterministic hash"}
    out.mkdir(parents=True, exist_ok=True)
    (out / "labelintegrity.json").write_text(json.dumps(result, indent=1, sort_keys=True,
                                                        default=str), encoding="utf-8")
    return result


def _on_copy_checked(folder, stamp, work, files, fn):
    return ts._on_copy(folder, stamp, work, "a201actual", files, fn)


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "retention":
        ap = argparse.ArgumentParser(prog="python -m auction_forever.labelintegrity retention")
        ap.add_argument("backups")
        ap.add_argument("stamp")
        ap.add_argument("--work", required=True, help="a new work folder for these runs only")
        ap.add_argument("--settings", help="the settings JSON given to the 7B runs")
        ap.add_argument("--scenario", required=True, choices=[n for n, _f in RETENTION_RUNS])
        a = ap.parse_args(argv[1:])
        from . import pitbacktest
        folder, work = Path(a.backups), Path(a.work)
        settings = (json.loads(Path(a.settings).read_text(encoding="utf-8"))
                    if a.settings else None)
        try:
            ci.claim_work(work, folder)
            with ci.work_lock(work):
                conn = pitbacktest.open_backup(folder, a.stamp)
                try:
                    run_ = ci.stored_run(conn, REGION, settings)
                    ci.preflight(conn, REGION, run_["now"])
                    inputs = ci.inputs_of(conn, folder, a.stamp, REGION, run_, None, None)
                finally:
                    conn.close()
                r = run_retention_scenario(folder, a.stamp, work, REGION, a.scenario, run_,
                                           inputs)
        except (LabelIntegrityError, ci.ImpactError) as exc:
            print(json.dumps({"refused": str(exc)}))
            return 2
        print(json.dumps({"scenario": a.scenario, "rows": len(r["kpis"]),
                          "seconds": r["seconds"], "retention": r["retention"],
                          "content_sha256": r["content_sha256"]}))
        return 0
    if argv and argv[0] == "impact":
        ap = argparse.ArgumentParser(prog="python -m auction_forever.labelintegrity impact")
        ap.add_argument("backups")
        ap.add_argument("stamp")
        ap.add_argument("--work", required=True, help="the PR 7B work folder of the label runs")
        ap.add_argument("--settings", help="the settings JSON given to the 7B runs")
        ap.add_argument("--out", required=True)
        a = ap.parse_args(argv[1:])
        settings = (json.loads(Path(a.settings).read_text(encoding="utf-8"))
                    if a.settings else None)
        try:
            rep = impact_report(Path(a.backups), a.stamp, Path(a.work), REGION, settings)
        except (LabelIntegrityError, ci.ImpactError) as exc:
            print(json.dumps({"refused": str(exc)}))
            return 2
        Path(a.out).write_text(json.dumps(rep, indent=1, sort_keys=True, default=str),
                               encoding="utf-8")
        print(rep["results_sha256"])
        return 0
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
