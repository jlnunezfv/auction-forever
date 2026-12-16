"""PR 10F (Phase 0): global demand correction factors, offline.

docs/audit/25_PR10F_DEMAND_FACTORS.md, methodology section 38. Audit items
A2-03 (the sale-check factor ignores the unknown weights already counted),
A2-04 (it is measured on a selected subset and applied to all demand),
A2-05 (one factor for every market segment) and A2-17 (the hidden-flow
factor, off by default).

Nothing in the app changes: no factor, setting, label or statistic is
written to the app's databases, no model is fitted. Every reading is made
on a throwaway copy of a backup (`correctionimpact.make_copy`), deleted
afterwards.

The global factors (analysis.market_v2):

    velocity_per_hour *= (1 - item miss rate) x sale factor x hidden factor

- D1 sale factor (checks.sale_check, on by default): among your Price
  Broker posts whose recorded auction id is an ended API auction and whose
  mails all came, true sales / auctions the app counted as sold, clamped to
  [0.5, 2], used with at least SALE_CHECK_MIN auctions;
- D4 hidden factor (checks.hidden_flow, off by default): 1 + units of
  in-game listings no API picture held x HIDDEN_SOLD_SHARE per scan / units
  sold per hour;
- the 12.4 re-post miss rate (analysis.miss_rates), per item, shrunk to the
  market rate.

Six evidence layers are kept apart: observed market evidence (the API
pictures), inferred terminal sales (the classifier's labels), observed
quantity reductions (partial purchases), unknown-outcome contributions
(their weights), hidden intrahour activity (D4) and selection and coverage
(which posts can be checked at all).

Every figure is exploratory on one historical backup. The own sample is
small and selected (PR 10A / 10D: linkability depends on the outcome); a
recorded id of a post made before Price Broker 2.6.0 is a guess (lifo /
legacy), never a confirmed identity. The 10E label scenarios used here are
an explicitly versioned exploratory baseline (labelintegrity v2,
labelimpact v3), not validated or approved rules.
"""
from __future__ import annotations

import argparse
import json
import random
import shutil
import sys
import time
from contextlib import contextmanager
from pathlib import Path

from . import checks
from . import correctionimpact as ci
from . import kpis
from . import labelintegrity as li

DEMANDFACTORS_VERSION = 2   # the engine runs' version (part of their execution identity)
# Version 3 (final review 16-12-2026) changes the analysis and the report only.
# Module-level names of this module count as scenario generation for the
# engine runs (codeidentity), so the names those runs saw are kept as they
# were and the report-only additions below are new inert constants.
DEMANDFACTORS_REPORT_VERSION = 3
LABEL_BASELINE = {"labelintegrity": li.LABELINTEGRITY_VERSION, "labelimpact": 3,
                  "results_sha256": "0b0f2b7187fc8bab6ae6fe14b5df3e44978a9adc5d4e0eef5d63b6ba82b95281"}
# The 10E S0r run as listed in that report's run manifest (review P1-81b).
# Before the D1 safety change, the sale check's factor was applied by default
# (setting "Sale check: correct the demand", removed). The offline scenarios
# that reproduce it (FH, the reproduction) use legacy_sale_check.
LEGACY_SALE_CHECK_CORRECT = True
# What each offline D1 mode really applies (recorded in the run and on its
# sale check total row; D1 safety review P1-84).
D1_OFFLINE_APPLICATION = {
    "off": "offline_off: 1",
    "historical": "offline_legacy: the clamped candidate from SALE_CHECK_MIN auctions on",
    "weighted": "offline_weighted: the clamped weighted ratio from SALE_CHECK_MIN on"}
S0R_CONTENT_SHA256 = "5645cfd5c0473d270143ca79a5b07f66cb520c08d7b5541fb6feee063dd74418"
# Baseline comparison states (review P1-81b): only the first two are a verified
# comparison; only "verified_identical" can count as acceptance evidence.
BASELINE_STATES = ("verified_identical", "verified_different", "not_supplied", "unverifiable")
# Inputs that differ between the 10E and 10F run sets by design (different
# engine trees, each verified by its own execution identity).
BASELINE_INPUTS_IGNORED = ("code_sha256", "stored_code")
REGION = "eu"
SCOPE = "pve_horde"
IDENTITY_MODES = ("trusted", "historical")   # PR 4 rule / every recorded id (before PR 4)
API_MODES = ("api_compatible", "sure_api_compatible")   # review P0-77, identity_audit
# A post's API auction is first seen in the first hourly picture after the post:
# from 10 minutes before (clocks) to 3 hours after (one or two missed pictures).
TIMING_BEFORE_S, TIMING_AFTER_S = 600, 3 * 3600
MIN_VALID_SHARE, MIN_CLUSTERS = 0.95, 20    # an interval is reported only above both
SEGMENT_MIN_N, SEGMENT_MIN_CLUSTERS = 30, 10
LABEL_RULES = {"S0": {}, "LS": {"relist": "strict"}, "LU": {"relist": "strict_else_unknown"},
               "LZ": {"unknown": "relist_zero"}, "LN": {"unknown": "no_terminal"},
               "C1x": li.CUMULATIVE["C1"], "C2x": li.CUMULATIVE["C2"]}
# On the copy repaired for A2-01 (lifecycle.repair): the actual repair alone and
# the cumulative candidates with it (reappeared rows are no longer left out).
REPAIRED_RULES = {"A201": {}, "C1": {"relist": "strict", "unknown": "relist_zero"},
                  "C2": {"relist": "strict_else_unknown", "unknown": "relist_zero"}}
BOOT = 2000
SEED = 20261215
HIDDEN_SHARES = (0.0, 0.25, 0.5, 0.75, 1.0)
HIDDEN_WINDOWS_H = (1, 2, 3)
_W_SQL = kpis._W   # the engine's unknown weight when p_sold is empty


class DemandFactorError(Exception):
    pass


# -- 1. inventory ---------------------------------------------------------------------------
def inventory() -> dict:
    """Where the global factors come from and where they act (code, settings)."""
    return {
        "application": "analysis.market_v2: miss = 1 - (1 - item miss rate) x sale factor x"
                       " hidden factor; velocity_per_hour *= 1 - miss; days_of_supply ="
                       " listed / (velocity x 24); miss_rate stored per row",
        "sale_check": {"code": "checks.sale_check", "default_on": LEGACY_SALE_CHECK_CORRECT,
                       "applied_since_safety_change": checks.D1_APPLIED,
                       "min_auctions": checks.SALE_CHECK_MIN, "days": checks.CHECK_DAYS,
                       "limits": list(checks.FACTOR_LIMITS),
                       "formula": "true sales / auctions counted sold (guess 'sold'; unknown"
                                  " guesses count 0)",
                       "sample": "my_posts with a recorded auction id (ownresults.trusted_id"
                                 " since PR 4), status sold / expired / cancelled, joined to"
                                 " an ended API auction by auction id and house only"},
        "hidden_flow": {"code": "checks.hidden_flow", "default_on": checks.HIDDEN_FLOW,
                        "sold_share": checks.HIDDEN_SOLD_SHARE,
                        "window_s": checks.HIDDEN_WINDOW,
                        "formula": "1 + hidden units x sold share / scans / units sold per hour"},
        "repost_miss": {"code": "analysis.miss_rates / item_miss_rate",
                        "formula": "(k + MISS_K x market rate) / (n + MISS_K), sellers known"},
        "consumers": ["velocity_per_hour (export field vel)", "days_of_supply",
                      "miss_rate",
                      "the hourly demand series of the sell-time model (analysis._scaled,"
                      " through miss_rate): demand percentiles, sale chances, recommended"
                      " prices and everything derived from them"],
        "not_scaled": "nothing the engine derives from demand escapes it: the factor reaches"
                      " the sell-time model through miss_rate (analysis._scaled)"}


def stored(conn, region: str = REGION) -> dict:
    """The factors the stored run used (kpi_checks) and the miss rate it wrote."""
    out: dict = {"sale_check": [], "hidden_flow": []}
    for kind in out:
        for scope, part, cases, value, value2, detail, at in conn.execute(
                "SELECT scope, part, cases, value, value2, detail, computed_at FROM kpi_checks"
                " WHERE region = ? AND kind = ? ORDER BY scope, cases DESC", (region, kind)):
            out[kind].append({"scope": scope, "part": part, "cases": cases, "value": value,
                              "factor": value2, "detail": json.loads(detail) if detail else None,
                              "computed_at": at})
    out["miss_rate"] = [
        {"scope": s, "rows": n, "distinct": d, "min": lo, "max": hi}
        for s, n, d, lo, hi in conn.execute(
            "SELECT scope, COUNT(*), COUNT(DISTINCT miss_rate), MIN(miss_rate), MAX(miss_rate)"
            " FROM item_kpis WHERE region = ? GROUP BY scope", (region,))]
    return out


# -- 2. the checked sample -------------------------------------------------------------------
@contextmanager
def identity(mode: str, allowed: set | None = None):
    """Which recorded auction ids the app's readers see (ownresults.trusted_id,
    which both the sale check and the mail pairing use):
    'trusted' the current rule (a sure client id, PR 4); 'historical' every
    recorded id (before PR 4, what the stored run used); 'api_compatible' /
    'sure_api_compatible' every recorded / sure id whose post is in `allowed`
    (identity_audit: one API auction, compatible on item, suffix, quantity,
    price and timing, no other post recording the same id)."""
    if mode not in IDENTITY_MODES + API_MODES:
        raise DemandFactorError(f"unknown identity mode {mode}")
    if mode in API_MODES and allowed is None:
        raise DemandFactorError(f"identity mode {mode} needs the compatible posts")
    from . import ownresults
    real = ownresults.trusted_id
    keep: set = allowed or set()
    if mode == "historical":
        ownresults.trusted_id = lambda p: p.get("auction_id")   # type: ignore[assignment]
    elif mode == "api_compatible":
        ownresults.trusted_id = (
            lambda p: p.get("auction_id") if post_key(p) in keep else None)  # type: ignore[assignment]
    elif mode == "sure_api_compatible":
        ownresults.trusted_id = (
            lambda p: real(p) if post_key(p) in keep else None)  # type: ignore[assignment]
    try:
        yield
    finally:
        ownresults.trusted_id = real   # type: ignore[assignment]


def post_key(p: dict) -> tuple:
    """The my_posts primary key of a post (character, time, item, quantity,
    price, ident): two posts never share it."""
    return (str(p.get("character") or "").lower(), int(p["posted_at"]), int(p["item_id"]),
            int(p.get("quantity") or 0), int(p.get("unit_price") or 0), p.get("ident") or "")


def _weight_sql() -> str:
    """The unknown weight exactly as the engine reads it (kpis._units_sql):
    p_sold only with EXACT_CLOCK on."""
    from . import saleclock
    return f"COALESCE(p_sold, {_W_SQL})" if saleclock.EXACT_CLOCK else _W_SQL


def engine_row(conn, region: str, house: int, aid: int) -> dict:
    """The engine's own unit contributions of one auction: kpis._units_sql
    (9.1 cleaning: valid price, gap at most MAX_GAP_H, the effective unknown
    weight) restricted to that auction, unclamped, plus its weight. An auction
    the engine leaves out says why."""
    sql = kpis._units_sql()
    sql = sql.replace("SELECT item_id,", f"SELECT {_weight_sql()} AS w, quantity, item_id,", 1)
    sql = sql.replace("INDEXED BY ix_auctions_ended", "")
    sql = sql.replace("AND ended_at > ? AND ended_at <= ?", "AND auction_id = ?")
    cur = conn.execute(sql, (region, house, aid))
    r = cur.fetchone()
    if r is None:
        why = conn.execute(
            "SELECT ended_at IS NULL, unit_price IS NULL, ended_at - last_seen FROM auctions"
            " WHERE region = ? AND house_id = ? AND auction_id = ?", (region, house, aid)).fetchone()
        if why is None:
            return {"excluded": "no_row"}
        return {"excluded": "not_ended" if why[0] else "no_price" if why[1] else
                "gap_over_max" if (why[2] or 0) > kpis.MAX_GAP_H * 3600 else "other"}
    d = dict(zip([c[0] for c in cur.description], r))
    return {"w": float(d["w"] or 0.0), "quantity": d["quantity"], "outcome": d["outcome"],
            "cancel_signal": d["cancel_signal"], "genuine": float(d["genuine"] or 0),
            "cancelled": float(d["cancelled"] or 0), "expired": float(d["expired"] or 0),
            "unk_sold": float(d["unk_sold"] or 0), "unk_expired": float(d["unk_expired"] or 0),
            "stored_sold": float(d["stored_sold"] or 0)}


def sample(conn, region: str, houses: tuple, now: int, mode: str,
           allowed: set | None = None) -> list[dict]:
    """The posts checks.sale_check reads under an identity mode (the same
    filters, the same house query), with the features of their API auction
    (labelintegrity._own_features), its unknown weight as the engine reads
    it, the engine's own unit contributions (engine_row), the post's key,
    quantity and the units its mails sold."""
    from . import sellresults
    since = now - checks.CHECK_DAYS * 86400
    with identity(mode, allowed):
        posts = [p for p in sellresults.load(conn, region, now, days=checks.CHECK_DAYS).posts
                 if p.get("auction_id") and p["posted_at"] >= since
                 and p.get("status") in ("sold", "expired", "cancelled")]
    hq = ",".join("?" * len(houses))
    out = []
    for p in posts:
        hit = conn.execute(
            f"SELECT house_id FROM auctions WHERE region = ? AND auction_id = ? AND house_id IN"
            f" ({hq}) AND ended_at IS NOT NULL", (region, int(p["auction_id"]), *houses)).fetchone()
        if hit is None:
            continue
        house = hit[0]
        f = li._own_features(conn, region, house, int(p["auction_id"]))
        if f is None:
            continue
        w = conn.execute(f"SELECT {_weight_sql()} FROM auctions WHERE region = ?"
                         " AND house_id = ? AND auction_id = ?",
                         (region, house, int(p["auction_id"]))).fetchone()[0]
        out.append({"post": post_key(p), "auction": int(p["auction_id"]), "house": house,
                    "truth": p["status"], "post_quantity": int(p.get("quantity") or 0),
                    "post_sold": int(p.get("sold") or 0), "post_posted_at": int(p["posted_at"]),
                    "post_item": p["item_id"], "post_suffix": p.get("suffix") or "",
                    "unit_price": p.get("unit_price"), "id_match": p.get("id_match"),
                    "collided": int(p.get("collided") or 0),
                    "item_agrees": f["item"] == p["item_id"], "weight": float(w or 0.0),
                    "engine": engine_row(conn, region, house, int(p["auction_id"])),
                    "features": f})
    out.sort(key=lambda r: (r["house"], r["auction"], r["post"]))
    return out


def production_cells(rows: list[dict]) -> dict:
    """The production rows of the sale check (guess -> truth), as checks.sale_check
    writes them, from the sample (used to verify the reproduction)."""
    cells: dict = {}
    for r in rows:
        f = r["features"]
        guess = checks._guess(None if f["outcome"] == "listed" else f["outcome"],
                              f["signal"] or None)
        k = f"{guess} -> {r['truth']}"
        cells[k] = cells.get(k, 0) + 1
    return dict(sorted(cells.items()))


# -- 2b. identity standards (review P0-77) --------------------------------------------------
def api_identity(post: dict, candidates: list[dict], posts_with_id: int) -> dict:
    """How far a recorded auction id is an identity, from the API evidence
    alone (never proof: the API has no seller). candidates: the API auctions
    of the region with that id, in any house; posts_with_id: posts recording
    the same id. Status: no_api_row, ambiguous_houses (several houses hold
    the id), duplicate_id (several posts record it), conflict (item, suffix,
    quantity, price or timing disagree; all listed) or compatible."""
    if not candidates:
        return {"status": "no_api_row", "conflicts": []}
    if len(candidates) > 1:
        return {"status": "ambiguous_houses", "conflicts": [],
                "houses": sorted(c["house"] for c in candidates)}
    c = candidates[0]
    conflicts = []
    if c["item"] != post["item_id"]:
        conflicts.append("item")
    if (c.get("suffix") or "") != (post.get("suffix") or ""):
        conflicts.append("suffix")
    if c.get("start_quantity") is not None and c["start_quantity"] != post.get("quantity"):
        conflicts.append("quantity")
    if c.get("unit_price") is not None and c["unit_price"] != post.get("unit_price"):
        conflicts.append("price")
    t = c.get("first_seen")
    if t is None or not (post["posted_at"] - TIMING_BEFORE_S <= t
                         <= post["posted_at"] + TIMING_AFTER_S):
        conflicts.append("timing")
    if posts_with_id > 1:
        return {"status": "duplicate_id", "conflicts": conflicts}
    return {"status": "conflict" if conflicts else "compatible", "conflicts": conflicts}


def identity_audit(conn, region: str, houses: tuple, now: int) -> dict:
    """Every post of the check window with a recorded id, by client id class
    (ownresults.SURE_ID, collided) and API identity (api_identity, searched
    in every house of the region, not only yours), and the posts left at
    each step of the check under four identity standards. Returns also the
    keys of the compatible posts (for identity())."""
    from . import ownresults
    since = now - checks.CHECK_DAYS * 86400
    from .sellresults import _rows
    posts = _rows(conn, "SELECT * FROM my_posts WHERE region = ? AND posted_at >= ? AND"
                  " auction_id IS NOT NULL", (region, since))
    per_id: dict = {}
    for p in posts:
        per_id[p["auction_id"]] = per_id.get(p["auction_id"], 0) + 1
    table: dict = {}
    reasons: dict = {}
    compatible: set = set()
    sure_compatible: set = set()
    # every house of the region the auctions table holds (one scan), then one
    # primary-key lookup per house and post
    all_houses = [h for (h,) in conn.execute("SELECT DISTINCT house_id FROM auctions"
                                             " WHERE region = ? ORDER BY 1", (region,))]
    for p in posts:
        cands = []
        for h in all_houses:
            r = conn.execute(
                "SELECT item_id, COALESCE(suffix, ''), start_quantity, unit_price, first_seen"
                " FROM auctions WHERE region = ? AND house_id = ? AND auction_id = ?",
                (region, h, int(p["auction_id"]))).fetchone()
            if r is not None:
                cands.append({"house": h, "item": r[0], "suffix": r[1], "start_quantity": r[2],
                              "unit_price": r[3], "first_seen": r[4]})
        a = api_identity(p, cands, per_id[p["auction_id"]])
        sure = ownresults.trusted_id(p) is not None
        cls = f"{p.get('id_match') or 'none'}{'/collided' if p.get('collided') else ''}"
        k = f"{cls} | {'sure' if sure else 'not_sure'} | {a['status']}"
        table[k] = table.get(k, 0) + 1
        for c in a["conflicts"]:
            reasons[c] = reasons.get(c, 0) + 1
        if a["status"] == "compatible":
            compatible.add(post_key(p))
            if sure:
                sure_compatible.add(post_key(p))
    steps: dict = {}
    for mode, allowed in (("historical", None), ("trusted", None),
                          ("api_compatible", compatible),
                          ("sure_api_compatible", sure_compatible)):
        rows = sample(conn, region, houses, now, mode, allowed)
        dup: dict = {}
        for r in rows:
            dup[r["auction"]] = dup.get(r["auction"], 0) + 1
        steps[mode] = {"check_rows": len(rows),
                       "duplicate_auctions_in_check": sum(1 for v in dup.values() if v > 1),
                       "reactivates": len(rows) >= checks.SALE_CHECK_MIN
                       and LEGACY_SALE_CHECK_CORRECT
                       and any(checks._guess(None if r["features"]["outcome"] == "listed"
                                             else r["features"]["outcome"],
                                             r["features"]["signal"] or None) == "sold"
                               for r in rows)}
    return {"posts_with_recorded_id": len(posts), "houses_searched": all_houses,
            "ids_recorded_by_several_posts": sum(1 for v in per_id.values() if v > 1),
            "by_class_sureness_api": dict(sorted(table.items())),
            "conflict_reasons": dict(sorted(reasons.items())),
            "compatible_posts": len(compatible), "sure_compatible_posts": len(sure_compatible),
            "check_rows_by_standard": steps,
            "reactivation_condition": REACTIVATION,
            "_compatible": compatible, "_sure_compatible": sure_compatible}


REACTIVATION = (
    "Before the D1 safety change (since then the applied factor is checks.D1_APPLIED, 1, at"
    " any count): checks.sale_check returned a factor (analysis.market_v2 applied it) when"
    " SALE_CHECK_CORRECT"
    " is on (default) AND n >= SALE_CHECK_MIN (30) AND counted_sold > 0, where n counts the"
    " my_posts rows posted in the last CHECK_DAYS (30) days whose status after the mail pairing"
    " (sellresults.load) is sold, expired or cancelled (not partly sold, listed or waiting)"
    " and whose ownresults.trusted_id (id_match single / same / legacy and not collided) is the"
    " auction id of an ended API auction of one of your houses (the first such row, any"
    " house). n counts accepted joins, not confirmed identities: nothing compares item, suffix,"
    " quantity, price or timing, and two posts recording one id both count.")


def pairing_effect(conn, region: str, now: int) -> dict:
    """Does the identity rule change the mail pairing itself (the truth of
    the check), apart from which posts reach the API join? The pairing of
    every post of the window under the current and the historical rule."""
    from . import sellresults
    res = {}
    for mode in IDENTITY_MODES:
        with identity(mode):
            res[mode] = {post_key(p): (p["status"], int(p.get("sold") or 0), int(p.get("back") or 0))
                         for p in sellresults.load(conn, region, now,
                                                   days=checks.CHECK_DAYS).posts}
    a, b = res["trusted"], res["historical"]
    changed = {k for k in a if a[k] != b.get(k)}
    trans: dict = {}
    for k in changed:
        t = f"{a[k][0]} -> {b[k][0]}"
        trans[t] = trans.get(t, 0) + 1
    return {"posts": len(a), "pairing_changed": len(changed),
            "status_changed": sum(1 for k in changed if a[k][0] != b[k][0]),
            "sold_units_changed": sum(1 for k in changed if a[k][1] != b[k][1]),
            "transitions": dict(sorted(trans.items())), "_changed": changed}


def engine_variants(rows: list[dict]) -> dict:
    """The ratios against the engine's own contributions (engine_row), not a
    reconstruction: auction counts (true sales / auctions the engine counts
    sold, then plus the unknown weights) apart from unit volumes (your mailed
    sold units / the units the engine counts: terminal sales, partial
    purchases and weighted unknowns kept apart). Auctions the engine leaves
    out are counted, never clamped or guessed."""
    out: dict = {"n": len(rows), "excluded": {}, "negative_partial": 0}
    true = counted = expected = 0.0
    tu = terminal = partial = unk = 0.0
    used = 0
    for r in rows:
        e = r["engine"]
        if "excluded" in e:
            out["excluded"][e["excluded"]] = out["excluded"].get(e["excluded"], 0) + 1
            continue
        used += 1
        sold = r["truth"] == "sold"
        true += sold
        tu += r["post_sold"]
        is_sold = e["outcome"] == "sold" and e["cancelled"] == 0 and \
            (e["cancel_signal"] or "") not in ("relist", "undercut")
        if is_sold:
            counted += 1
            expected += 1
            terminal += e["genuine"]
        else:
            if e["genuine"] < 0:
                out["negative_partial"] += 1
            partial += e["genuine"]
            if e["outcome"] == "unknown":
                expected += e["w"]
                unk += e["unk_sold"]
    app_units = terminal + partial + unk

    def ratio(a, b):
        return round(a / b, 4) if b else None
    out.update({"used": used, "true_sold": int(true), "counted_sold": int(counted),
                "expected_sold": round(expected, 3), "true_units": int(tu),
                "engine_units": {"terminal_sold": round(terminal, 3), "partial": round(partial, 3),
                                 "unknown_weighted": round(unk, 3), "total": round(app_units, 3)},
                "count_production": ratio(true, counted), "count_weighted": ratio(true, expected),
                "units": ratio(tu, app_units),
                "units_without_partial": ratio(tu, terminal + unk)})
    return out


def reconcile(rows: list[dict]) -> dict:
    """The label reconstruction (_contrib under S0) against the engine's own
    contributions, auction by auction: how many agree, and why the others
    differ."""
    agree = 0
    why: dict = {}
    for r in rows:
        e = r["engine"]
        if "excluded" in e:
            why[f"engine_excludes:{e['excluded']}"] = why.get(f"engine_excludes:{e['excluded']}", 0) + 1
            continue
        label = li.label_of(r["features"], {})
        c, w, u = _contrib(label, r["features"], r["weight"])
        eu = e["genuine"] + e["unk_sold"]
        ew = 1.0 if label == "sold" else (e["w"] if e["outcome"] == "unknown" else 0.0)
        if abs(u - eu) < 1e-6 and abs(w - ew) < 1e-9:
            agree += 1
            continue
        k = ("negative_partial_clamped" if e["genuine"] < 0 else
             "weight" if abs(w - ew) >= 1e-9 else "units")
        why[k] = why.get(k, 0) + 1
    return {"rows": len(rows), "agree": agree, "differ": dict(sorted(why.items()))}


def partial_sales(conn, region: str, houses: tuple, now: int, mode: str) -> dict:
    """Posts the check never reads because they were partly sold (status
    'partly'), with a recorded id and an ended API auction: their units and
    what the engine counts for them."""
    from . import sellresults
    since = now - checks.CHECK_DAYS * 86400
    with identity(mode):
        posts = [p for p in sellresults.load(conn, region, now, days=checks.CHECK_DAYS).posts
                 if p["posted_at"] >= since and p.get("status") == "partly"]
    hq = ",".join("?" * len(houses))
    linked = sold = back = 0
    eng = 0.0
    for p in posts:
        if not p.get("auction_id"):
            continue
        hit = conn.execute(f"SELECT house_id FROM auctions WHERE region = ? AND auction_id = ?"
                           f" AND house_id IN ({hq}) AND ended_at IS NOT NULL",
                           (region, int(p["auction_id"]), *houses)).fetchone()
        if hit is None:
            continue
        linked += 1
        sold += int(p.get("sold") or 0)
        back += int(p.get("back") or 0)
        e = engine_row(conn, region, hit[0], int(p["auction_id"]))
        if "excluded" not in e:
            eng += e["genuine"] + e["unk_sold"]
    return {"identity": mode, "partly_sold_posts": len(posts), "linked_to_ended_api": linked,
            "units_sold": sold, "units_back": back, "engine_units": round(eng, 3),
            "units_ratio": round(sold / eng, 4) if eng else None}


def populations(rows: list[dict], compatible: set, now: int) -> dict:
    """The engine ratios on the historical check population and on narrower,
    volume-compatible ones (each step keeps the previous)."""
    window = now - kpis.WINDOW_DAYS * 86400
    steps = [("historical_check", rows)]
    a = [r for r in rows if "excluded" not in r["engine"]]
    steps.append(("engine_included", a))
    b = [r for r in a if r["post"] in compatible]
    steps.append(("api_compatible_identity", b))
    c = [r for r in b if r["features"]["start_quantity"] == r["post_quantity"]]
    steps.append(("quantity_matches", c))
    d = [r for r in c if (r["features"]["ended_at"] or 0) > window]
    steps.append(("in_velocity_window", d))
    return {name: engine_variants(rs) for name, rs in steps} | {
        "velocity_window_days": kpis.WINDOW_DAYS,
        "check_rows_in_velocity_window": sum(1 for r in rows
                                             if (r["features"]["ended_at"] or 0) > window)}


# -- 3. factor variants ----------------------------------------------------------------------
def _contrib(label: str, f: dict, w: float) -> tuple[float, float, float]:
    """(counted sold auctions, weighted sold auctions, app units) of one row
    under a layer-2 class."""
    q, sq = f["quantity_left"] or 0, f["sold_quantity"] or 0
    partial = max(sq - q, 0) if f["outcome"] == "sold" else sq
    if label == "sold":
        return 1.0, 1.0, float(sq)
    if label in ("uncertain", "unknown_weighted"):
        return 0.0, w, partial + q * w
    return 0.0, 0.0, float(partial)


def variants(rows: list[dict], rules: dict) -> dict:
    """Every factor variant of one sample under one set of label rules."""
    n = true = counted = weighted = 0.0
    cls_true = cls_counted = 0.0
    true_units = app_units = 0.0
    cells: dict = {}
    left_out = 0
    for r in rows:
        label = li.label_of(r["features"], rules)
        if label == "left_out_reappeared":
            left_out += 1
            continue
        c, wt, units = _contrib(label, r["features"], r["weight"])
        sold = r["truth"] == "sold"
        n += 1
        true += sold
        counted += c
        weighted += wt
        true_units += r["post_quantity"] if sold else 0
        app_units += units
        if label not in ("uncertain", "unknown_weighted", "unknown_weight_0",
                         "unknown_no_terminal"):
            cls_true += sold
            cls_counted += c
        k = f"{label} -> {r['truth']}"
        cells[k] = cells.get(k, 0) + 1

    def ratio(a, b):
        return round(a / b, 4) if b else None

    lo, hi = checks.FACTOR_LIMITS
    prod = ratio(true, counted)
    return {"n": int(n), "left_out_reappeared": left_out, "true_sold": int(true),
            "counted_sold": int(counted), "weighted_sold": round(weighted, 3),
            "true_units": int(true_units), "app_units": round(app_units, 3),
            "production": prod,
            "production_clamped": None if prod is None else round(min(max(prod, lo), hi), 4),
            "production_used": (n >= checks.SALE_CHECK_MIN and LEGACY_SALE_CHECK_CORRECT
                                and prod is not None),
            "weighted": ratio(true, weighted), "units": ratio(true_units, app_units),
            "classification_only": ratio(cls_true, cls_counted),
            "classification_only_n": int(sum(1 for r in rows if li.label_of(r["features"], rules)
                                             in ("sold", "cancelled", "expired"))),
            "cells": dict(sorted(cells.items()))}


def bootstrap(rows: list[dict], rules: dict, keys=("production", "weighted", "units"),
              b: int = BOOT, seed: int = SEED) -> dict:
    """Item-cluster bootstrap (posts of one item resampled together)
    percentile intervals; draws with an undefined ratio are counted, not
    used."""
    clusters: dict = {}
    for r in rows:
        clusters.setdefault(r["post_item"], []).append(r)
    items = sorted(clusters)
    if not items:
        return {}
    rng = random.Random(seed)
    draws: dict = {k: [] for k in keys}
    undefined = {k: 0 for k in keys}
    for _ in range(b):
        pick = [r for _i in items for r in clusters[items[rng.randrange(len(items))]]]
        v = variants(pick, rules)
        for k in keys:
            if v[k] is None:
                undefined[k] += 1
            else:
                draws[k].append(v[k])
    out = {}
    for k in keys:
        d = sorted(draws[k])
        why = ("too_few_valid_draws" if len(d) < MIN_VALID_SHARE * b else
               "too_few_clusters" if len(items) < MIN_CLUSTERS else None)
        out[k] = {"valid_draws": len(d), "undefined_draws": undefined[k],
                  "reported": why is None, "not_reported_because": why,
                  "p2_5": d[int(0.025 * (len(d) - 1))] if d and why is None else None,
                  "p97_5": d[int(0.975 * (len(d) - 1))] if d and why is None else None}
    return {"draws": b, "clusters": len(items), "intervals": out}


def selection(conn, region: str, houses: tuple, now: int, rows: list[dict], mode: str) -> dict:
    """Coverage and outcome-dependent selection: the share of your completed
    posts that reach the check, by outcome, and the factors reweighted by
    the inverse of that share (a sensitivity, not an identified correction)."""
    from . import sellresults
    since = now - checks.CHECK_DAYS * 86400
    posts = [p for p in sellresults.load(conn, region, now, days=checks.CHECK_DAYS).posts
             if p["posted_at"] >= since and p.get("status") in ("sold", "expired", "cancelled")]
    total: dict = {}
    for p in posts:
        total[p["status"]] = total.get(p["status"], 0) + 1
    checked: dict = {}
    for r in rows:
        checked[r["truth"]] = checked.get(r["truth"], 0) + 1
    share = {s: round(checked.get(s, 0) / t, 4) for s, t in sorted(total.items()) if t}
    wrows = []
    for r in rows:
        p = share.get(r["truth"])
        wrows.append((r, 1.0 / p if p else 0.0))
    num = sum(w for r, w in wrows if r["truth"] == "sold")
    res: dict = {}
    scenarios: tuple[tuple[str, dict], ...] = (("S0", {}),)
    for name, rules in scenarios:
        den_c = den_w = 0.0
        for r, w in wrows:
            label = li.label_of(r["features"], rules)
            if label == "left_out_reappeared":
                continue
            c, wt, _u = _contrib(label, r["features"], r["weight"])
            den_c += c * w
            den_w += wt * w
        res[name] = {"production_ipw": round(num / den_c, 4) if den_c else None,
                     "weighted_ipw": round(num / den_w, 4) if den_w else None}
    return {"identity": mode, "completed_posts": total, "checked": checked,
            "checked_share": share, "reweighted": res,
            "note": "inverse-probability weights by outcome only: the check's selection"
                    " may also depend on item, time and stack, which this does not model"}


SEGMENTS = ("kind", "stack", "price", "gap", "liquidity")


def _segment(r: dict, price_cuts: tuple, liq_cuts: tuple, liq: dict, classes: dict) -> dict:
    f = r["features"]
    gear = bool(r["post_suffix"]) or classes.get(str(r["post_item"])) in ci.GEAR_CLASSES
    q = r["post_quantity"]
    price = r["unit_price"] or 0
    gap = (f["ended_at"] - f["last_seen"]) / 3600 if f["ended_at"] and f["last_seen"] else None
    n = liq.get(r["post_item"], 0)
    return {"kind": "gear" if gear else "commodity",
            "stack": "1" if q <= 1 else "2-19" if q < 20 else "20+",
            "price": "low" if price <= price_cuts[0] else "mid" if price <= price_cuts[1]
            else "high",
            "gap": "none" if gap is None else "<=1h" if gap <= 1 else "1-2h" if gap <= 2
            else ">2h",
            "liquidity": "q1" if n <= liq_cuts[0] else "q2" if n <= liq_cuts[1]
            else "q3" if n <= liq_cuts[2] else "q4"}


def segments(conn, region: str, houses: tuple, now: int, rows: list[dict]) -> dict:
    """The factor variants by segment of the checked sample (with intervals):
    gear / commodity, stack size, unit price tercile, snapshot gap at the end,
    and item liquidity (ended auctions of the item in the window, quartiles
    over the sample's items)."""
    since = now - checks.CHECK_DAYS * 86400
    liq: dict = {}
    for item in sorted({r["post_item"] for r in rows}):
        liq[item] = conn.execute(
            "SELECT COUNT(*) FROM auctions INDEXED BY ix_auctions_item WHERE region = ? AND"
            f" house_id IN ({','.join('?' * len(houses))}) AND item_id = ? AND ended_at > ?",
            (region, *houses, item, since)).fetchone()[0]
    vals = sorted(liq.values()) or [0]
    liq_cuts = tuple(vals[min(len(vals) - 1, int(q * len(vals)))] for q in (0.25, 0.5, 0.75))
    prices = sorted(r["unit_price"] or 0 for r in rows) or [0]
    price_cuts = (prices[len(prices) // 3], prices[2 * len(prices) // 3])
    classes = ci.item_classes(conn)
    seg_of = [(r, _segment(r, price_cuts, liq_cuts, liq, classes)) for r in rows]
    out: dict = {"price_cuts": list(price_cuts), "liquidity_cuts": list(liq_cuts)}
    for dim in SEGMENTS:
        groups: dict = {}
        for r, s in seg_of:
            groups.setdefault(s[dim], []).append(r)
        out[dim] = {}
        for g, rs in sorted(groups.items()):
            clusters = len({r["post_item"] for r in rs})
            supported = len(rs) >= SEGMENT_MIN_N and clusters >= SEGMENT_MIN_CLUSTERS
            out[dim][g] = {**{k: v for k, v in variants(rs, {}).items() if k != "cells"},
                           "clusters": clusters, "supported": supported,
                           "interval": bootstrap(rs, {}, b=500)["intervals"] if rs else {}}
    return out


# -- 4. hidden flow (D4) ---------------------------------------------------------------------
def hidden(conn, region: str, houses: tuple, now: int, sold_per_hour: float | None) -> dict:
    """D4 decomposed: hidden units per scan by window and by stack size, and
    the factor over the sold-share assumption (not identified: an unseen
    listing may have been bought, cancelled or still be listed)."""
    since = now - checks.CHECK_DAYS * 86400
    scans = conn.execute(
        "SELECT scan_id, api_house_id, started_at FROM addon_scans WHERE region = ?"
        f" AND api_house_id IN ({','.join('?' * len(houses))}) AND api_final = 1"
        " AND started_at >= ? AND import_state = 'complete' ORDER BY started_at",
        (region, *houses, since)).fetchall()
    by_window: dict = {}
    by_stack: dict = {}
    seen_total = 0
    for scan_id, house, at in scans:
        seen_total += conn.execute(
            "SELECT TOTAL(quantity) FROM addon_auctions WHERE scan_id = ?"
            " AND match IN ('matched', 'ambiguous', 'not_found')", (scan_id,)).fetchone()[0]
        rows = conn.execute(
            "SELECT item_id, COALESCE(suffix, ''), quantity, unit_price FROM addon_auctions"
            " WHERE scan_id = ? AND match = 'not_found' AND unit_price", (scan_id,)).fetchall()
        items: dict = {}
        for item, sfx, qty, unit in rows:
            items.setdefault(item, []).append((sfx, qty, unit))
        for hrs in HIDDEN_WINDOWS_H:
            hidden_units = 0
            for item, listings in items.items():
                later = set(conn.execute(
                    "SELECT COALESCE(suffix, ''), start_quantity, unit_price FROM auctions"
                    " INDEXED BY ix_auctions_item WHERE region = ? AND house_id = ? AND"
                    " item_id = ? AND first_seen > ? AND first_seen <= ?",
                    (region, house, item, at, at + hrs * 3600)).fetchall())
                for key in listings:
                    if key not in later:
                        hidden_units += key[1] or 0
                        if hrs * 3600 == checks.HIDDEN_WINDOW:
                            q = key[1] or 0
                            b = "1" if q <= 1 else "2-19" if q < 20 else "20+"
                            by_stack[b] = by_stack.get(b, 0) + q
            by_window[hrs] = by_window.get(hrs, 0) + hidden_units
    n = len(scans)
    grid = {}
    for hrs, units in sorted(by_window.items()):
        for share in HIDDEN_SHARES:
            per = units * share / n if n else None
            grid[f"{hrs}h/{share}"] = (round(min(1 + per / sold_per_hour, checks.FACTOR_LIMITS[1]), 4)
                                       if per is not None and sold_per_hour else None)
    return {"scans": n, "seen_units": int(seen_total),
            "hidden_units_by_window_h": {str(k): int(v) for k, v in sorted(by_window.items())},
            "hidden_units_by_stack": dict(sorted(by_stack.items())),
            "sold_per_hour": sold_per_hour, "factor_grid": grid,
            "production_setting": {"window_h": checks.HIDDEN_WINDOW / 3600,
                                   "sold_share": checks.HIDDEN_SOLD_SHARE,
                                   "on": checks.HIDDEN_FLOW}}


def _exact_clock() -> bool:
    from . import saleclock
    return bool(saleclock.EXACT_CLOCK)


def _dist(vals: list) -> dict:
    v = sorted(vals)
    if not v:
        return {"n": 0}
    return {"n": len(v), "p10": round(v[int(0.1 * (len(v) - 1))], 3),
            "median": round(v[len(v) // 2], 3), "p90": round(v[int(0.9 * (len(v) - 1))], 3),
            "max": round(v[-1], 3)}


def hidden_semantics(conn, region: str, houses: tuple, now: int) -> dict:
    """What D4's counts are (review P0-79): inventory observed in scans, not
    sales. Per scan of the check window: whether its follow-up window of API
    pictures is complete; listings by match status; the hidden units under
    the production rule (a listing is hidden when no API auction of its
    (suffix, stack, unit price) was first seen in the window: a set) and
    under a multiset rule (as many hidden as listings beyond the API
    auctions that fit); how many hidden listings were already in the
    previous scan (the same inventory seen again) and how many identical
    listings share one key (indistinguishable stacks); unique hidden keys
    over the window; and the intervals between scans. No hidden-sale rate is
    estimated: what happened to an unseen listing is not observed."""
    from collections import Counter
    since = now - checks.CHECK_DAYS * 86400
    hq = ",".join("?" * len(houses))
    scans = conn.execute(
        "SELECT scan_id, api_house_id, started_at FROM addon_scans WHERE region = ?"
        f" AND api_house_id IN ({hq}) AND api_final = 1 AND started_at >= ?"
        " AND import_state = 'complete' ORDER BY api_house_id, started_at",
        (region, *houses, since)).fetchall()
    newest = {h: conn.execute("SELECT MAX(taken_at) FROM snapshots WHERE region = ? AND"
                              " house_id = ?", (region, h)).fetchone()[0] or 0 for h in houses}
    win = checks.HIDDEN_WINDOW
    tot: dict = Counter()
    status: dict = Counter()
    unique_hidden: set = set()
    unique_hidden_units = 0
    gaps: list = []
    prev_keys: dict = {}
    prev_at: dict = {}
    incomplete = 0
    for scan_id, house, at in scans:
        complete = newest.get(house, 0) >= at + win
        incomplete += not complete
        rows = conn.execute("SELECT item_id, suffix, quantity, unit_price, match FROM"
                            " addon_auctions WHERE scan_id = ?", (scan_id,)).fetchall()
        keys: Counter = Counter()
        for item, sfx, qty, unit, match in rows:
            status[match] += qty or 0
            if match in ("matched", "ambiguous", "not_found"):
                tot["seen_units"] += qty or 0
                keys[(item, sfx or "", qty, unit)] += 1
        hidden_c: Counter = Counter()
        for item, sfx, qty, unit, match in rows:
            if match == "not_found" and unit:
                hidden_c[(item, sfx or "", qty, unit)] += 1
        later: dict = {}
        for item in {k[0] for k in hidden_c}:
            later[item] = Counter(
                (sfx, q, u) for sfx, q, u in conn.execute(
                    "SELECT COALESCE(suffix, ''), start_quantity, unit_price FROM auctions"
                    " INDEXED BY ix_auctions_item WHERE region = ? AND house_id = ? AND"
                    " item_id = ? AND first_seen > ? AND first_seen <= ?",
                    (region, house, item, at, at + win)))
        pk = prev_keys.get(house, Counter())
        for key, n in hidden_c.items():
            item, sfx, qty, unit = key
            m = later[item].get((sfx, qty, unit), 0)
            q = qty or 0
            set_hidden = n if m == 0 else 0
            ms_hidden = max(0, n - m)
            tot["hidden_set_units"] += set_hidden * q
            tot["hidden_multiset_units"] += ms_hidden * q
            if n > 1:
                tot["hidden_listings_sharing_a_key"] += n
                if m:
                    tot["ambiguous_keys_with_some_api_match"] += 1
            if set_hidden:
                rep = min(n, pk.get(key, 0))
                tot["hidden_set_units_seen_in_previous_scan"] += rep * q
                tot["hidden_set_units_new"] += (n - rep) * q
                if complete:
                    tot["hidden_set_units_complete_followup"] += set_hidden * q
                if key not in unique_hidden:
                    unique_hidden.add(key)
                    unique_hidden_units += q
        if house in prev_at:
            gaps.append((at - prev_at[house]) / 3600)
        prev_keys[house] = keys
        prev_at[house] = at
    n = len(scans)
    return {"scans": n, "scans_without_complete_followup": incomplete,
            "units_by_match_status": dict(sorted(status.items())),
            "units": dict(sorted(tot.items())),
            "unique_hidden_keys": len(unique_hidden), "unique_hidden_key_units": unique_hidden_units,
            "hours_between_scans": _dist(gaps),
            "per_scan_normalisation": "production divides the hidden units of all scans by the"
                                      " number of scans and compares that with units sold per"
                                      " hour: one scan is read as one hour of new hidden flow,"
                                      " whatever the time between scans",
            "sensitivity_note": "1.00-1.22 is the factor the current formula gives for sold"
                                " shares 0-1: a conditional sensitivity of that formula, not"
                                " a bound on hidden sales"}


# -- 5. the analysis on copies ---------------------------------------------------------------
def _houses(conn, region: str) -> tuple:
    """The houses production passes to checks.sale_check / hidden_flow for
    SCOPE: kpis groups the houses with snapshots by market key (server type +
    faction, markets.MARKET_SQL) and gives market_v2 those of one market
    (review P1-82; version 2 took every house with snapshots in the region)."""
    from . import pitbacktest
    return tuple(pitbacktest.market_houses(conn, region).get(SCOPE, ()))


def market_scope(conn, region: str) -> dict:
    """The house populations this analysis uses, against the production
    consumer's (review P1-82): the market's houses (the check and the factor,
    as production computes them), every house with snapshots in the region
    (what version 2 used), and the wider search of the identity audit (every
    house with auctions in the region, on purpose: cross-house ambiguity can
    only be seen there). Production also leaves out a market house whose
    statistics cannot be read (kpis: house_market None); that is not
    reproduced here."""
    from . import pitbacktest
    by_market = pitbacktest.market_houses(conn, region)
    market = sorted(by_market.get(SCOPE, ()))
    snap = sorted(h for hs in by_market.values() for h in hs)
    search = [h for (h,) in conn.execute(
        "SELECT DISTINCT house_id FROM auctions WHERE region = ? ORDER BY 1", (region,))]
    return {"scope": SCOPE, "production_market_houses": market,
            "markets_with_snapshots": {k: sorted(v) for k, v in sorted(by_market.items())},
            "region_snapshot_houses": snap,
            "version_2_houses_differ": snap != market,
            "outside_market_in_version_2": [h for h in snap if h not in market],
            "identity_search_houses": search,
            "identity_search_wider_on_purpose": [h for h in search if h not in market],
            "not_reproduced": "a market house whose statistics production cannot read"
                              " (kpis house_market None) is dropped there, not here"}


def analyse_copy(conn, region: str, run: dict, stored_hidden: dict | None) -> dict:
    """Everything that reads the unrepaired copy."""
    now = run["now"]
    houses = _houses(conn, region)
    out: dict = {"houses": list(houses), "market_scope": market_scope(conn, region)}
    with ci.settings_in_effect(run), ci.frozen_clock(now):
        samples = {m: sample(conn, region, houses, now, m) for m in IDENTITY_MODES}
        out["sample"] = {}
        for m, rows in samples.items():
            agree = {"agrees": sum(r["item_agrees"] for r in rows),
                     "differs": sum(not r["item_agrees"] for r in rows)}
            ids: dict = {}
            for r in rows:
                ids[str(r["id_match"])] = ids.get(str(r["id_match"]), 0) + 1
            out["sample"][m] = {"n": len(rows), "production_cells": production_cells(rows),
                                "item_agreement": agree, "id_match": dict(sorted(ids.items()))}
        # the reproduction: the production code on the copy, under each identity mode
        repro = {}
        for m in IDENTITY_MODES:
            with identity(m):
                f = legacy_sale_check(conn, region, SCOPE, houses, now)
            repro[m] = {"returned": f, "rows": checks.rows(conn, region, SCOPE, "sale_check")}
        out["reproduction"] = repro
        hist = samples["historical"]
        audit = identity_audit(conn, region, houses, now)
        compatible = audit.pop("_compatible")
        audit.pop("_sure_compatible")
        out["identity"] = audit
        pe = pairing_effect(conn, region, now)
        changed = pe.pop("_changed")
        pe["check_rows_whose_pairing_changed"] = sum(1 for r in hist if r["post"] in changed)
        out["pairing"] = pe
        out["engine"] = {"reconcile_s0": reconcile(hist),
                         "populations": populations(hist, compatible, now),
                         "partial_sales": {m: partial_sales(conn, region, houses, now, m)
                                           for m in IDENTITY_MODES},
                         "exact_clock": _exact_clock()}
        out["variants"] = {m: {name: variants(samples[m], rules)
                               for name, rules in LABEL_RULES.items()} for m in IDENTITY_MODES}
        out["intervals"] = {name: bootstrap(hist, rules) for name, rules in LABEL_RULES.items()}
        out["selection"] = selection(conn, region, houses, now, hist, "historical")
        out["segments"] = segments(conn, region, houses, now, hist)
        sold_ph = (stored_hidden or {}).get("detail", {}).get("sold_per_hour") \
            if stored_hidden else None
        out["hidden"] = hidden(conn, region, houses, now, sold_ph)
        out["hidden_semantics"] = hidden_semantics(conn, region, houses, now)
        out["hidden_reproduction"] = hidden_reproduction(conn, region, houses, now, sold_ph)
        out["unknown_share"] = unknown_share(conn, region, houses, now)
    return out


def hidden_reproduction(conn, region: str, houses: tuple, now: int,
                        sold_per_hour: float | None) -> dict:
    """D4 through the production code, with the per-scan units it keeps
    (kind hidden_scan) and with them recounted, plus the scans whose kept
    units differ from a recount. Writes only to the throwaway copy (the
    production code commits its rows), so it runs after every other read of
    kpi_checks."""
    def total() -> dict:
        r = [x for x in checks.rows(conn, region, SCOPE, "hidden_flow") if x["part"] == "total"]
        return {"factor": r[0]["value2"], "detail": r[0]["detail"]} if r else {}

    out: dict = {}
    kept = {part: (int(h), int(v)) for part, h, v in conn.execute(
        "SELECT part, cases, value FROM kpi_checks WHERE region = ? AND scope = ?"
        " AND kind = 'hidden_scan'", (region, SCOPE))}
    checks.hidden_flow(conn, region, SCOPE, houses, now, sold_per_hour)
    out["with_kept_units"] = total()
    conn.execute("DELETE FROM kpi_checks WHERE region = ? AND scope = ? AND kind = 'hidden_scan'",
                 (region, SCOPE))
    checks.hidden_flow(conn, region, SCOPE, houses, now, sold_per_hour)
    out["recounted"] = total()
    differ = hid = seen = 0
    for part, (h, v) in kept.items():
        at = conn.execute("SELECT api_house_id, started_at FROM addon_scans WHERE scan_id = ?",
                          (part,)).fetchone()
        if at is None:
            continue
        now_units = checks._scan_units(conn, region, at[0], part, at[1])
        if now_units is not None and now_units != (h, v):
            differ += 1
            hid += h - now_units[0]
            seen += v - now_units[1]
    out["kept_scans"] = len(kept)
    out["kept_differ"] = {"scans": differ, "hidden_units_excess": hid, "seen_units_excess": seen}
    return out


def unknown_share(conn, region: str, houses: tuple, now: int) -> dict:
    """How much of the market's counted demand (engine window) comes from
    unknown outcomes, the part the production factor's denominator ignores
    while the factor scales it (A2-03)."""
    since = now - kpis.ENGINE_DAYS * 86400
    genuine, unknown = conn.execute(
        "SELECT TOTAL(CASE WHEN outcome = 'sold' AND COALESCE(cancel_signal, '') NOT IN"
        " ('relist', 'undercut') THEN sold_quantity WHEN outcome = 'sold' THEN"
        " MAX(sold_quantity - quantity, 0) ELSE sold_quantity END),"
        f" TOTAL(CASE WHEN outcome = 'unknown' THEN quantity * COALESCE(p_sold, {_W_SQL})"
        " ELSE 0 END) FROM auctions WHERE region = ?"
        f" AND house_id IN ({','.join('?' * len(houses))}) AND ended_at > ? AND ended_at <= ?",
        (region, *houses, since, now)).fetchone()
    total = (genuine or 0) + (unknown or 0)
    return {"genuine_units": round(genuine or 0), "unknown_weighted_units": round(unknown or 0),
            "unknown_share": round((unknown or 0) / total, 4) if total else None}


def analyse_repaired(conn, region: str, run: dict) -> dict:
    """The actual A2-01 repair (lifecycle.repair) on its own copy, then the
    factor variants under it alone and under the cumulative candidates."""
    from . import lifecycle
    now = run["now"]
    houses = _houses(conn, region)
    snap = conn.execute("SELECT MAX(taken_at) FROM snapshots WHERE region = ?",
                        (region,)).fetchone()[0]
    with ci.settings_in_effect(run):
        rep = lifecycle.repair(conn, region, int(snap))
        conn.commit()
        with ci.frozen_clock(now):
            rows = sample(conn, region, houses, now, "historical")
            return {"repair": {k: v for k, v in rep.items() if k not in ("items",)}
                    if isinstance(rep, dict) else rep,
                    "variants": {n: variants(rows, r) for n, r in REPAIRED_RULES.items()},
                    "intervals": {n: bootstrap(rows, r) for n, r in REPAIRED_RULES.items()}}


def analyse_engine_labels(conn, region: str, run: dict, flags: tuple) -> dict:
    """The label rules as the engine actually applies them (review P0-78:
    correctionimpact.correct writes them into the copy's auctions, A2-01
    repair included), then the check sample and the engine's own
    contributions on that copy, and the production check under the
    historical identity."""
    now = run["now"]
    houses = _houses(conn, region)
    with ci.settings_in_effect(run):
        touched = ci.correct(conn, region, flags)
        with ci.frozen_clock(now):
            rows = sample(conn, region, houses, now, "historical")
            with identity("historical"):
                f = legacy_sale_check(conn, region, SCOPE, houses, now)
            cells: dict = {}
            for r in rows:
                e = r["engine"]
                k = ("excluded" if "excluded" in e else
                     f"{e['outcome']}{'/' + e['cancel_signal'] if e['cancel_signal'] else ''}")
                cells[f"{k} -> {r['truth']}"] = cells.get(f"{k} -> {r['truth']}", 0) + 1
            return {"flags": list(flags),
                    "labels_touched": {k: {x: y for x, y in v.items() if x != "items"}
                                       if isinstance(v, dict) else v
                                       for k, v in (touched.get("labels") or {}).items()},
                    "production_historical": f, "engine": engine_variants(rows),
                    "engine_cells": dict(sorted(cells.items()))}


def _on_copy(folder: Path, stamp: str, work: Path, name: str, files: dict, job):
    d = ci.new_copy_dir(work, name)
    try:
        hist = ci.make_copy(folder, stamp, d, files)
        ci.migrate_copy(hist)
        conn = ci.connect_copy(hist)
        try:
            return job(conn)
        finally:
            conn.close()
    finally:
        shutil.rmtree(d, ignore_errors=True)


def verify_baseline(path: Path | None) -> dict:
    """The 10E report this analysis builds on (review P1-81): its results
    hash recomputed from its content, against the recorded constant."""
    if path is None:
        return {"verified": False, "why": "no 10E report given (--baseline)"}
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    recomputed = li.ts.sha(json.dumps(d["results"], sort_keys=True, default=str))
    ok = recomputed == d.get("results_sha256") == LABEL_BASELINE["results_sha256"]
    if not ok:
        raise DemandFactorError("the 10E baseline report does not match its recorded hash")
    return {"verified": True, "file": Path(path).name, "results_sha256": recomputed}


def run(folder: Path, stamp: str, work: Path, out: Path, settings: dict | None,
        baseline: Path | None = None) -> dict:
    """The whole 10F analysis on throwaway copies; writes out/demandfactors.json
    (refused when it exists: a report is never overwritten)."""
    from . import pitbacktest
    folder, work, out = Path(folder), Path(work), Path(out)
    for x in (work, out):
        if ci._overlap(folder, x):
            raise DemandFactorError(f"{x} may not overlap the backup folder")
    if (out / "demandfactors.json").exists():
        raise DemandFactorError(f"{out / 'demandfactors.json'} exists: not overwritten")
    base = verify_baseline(baseline)
    work.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    files = ci.source_files(folder, stamp)
    conn = pitbacktest.open_backup(folder, stamp)
    try:
        run_ = ci.stored_run(conn, REGION, settings)
        pre = ci.preflight(conn, REGION, run_["now"])
        st = stored(conn, REGION)
    finally:
        conn.close()
    hidden_row = next((r for r in st["hidden_flow"] if r["scope"] == SCOPE), None)
    main = _on_copy(folder, stamp, work, "f10-main", files,
                    lambda c: analyse_copy(c, REGION, run_, hidden_row))
    repaired = _on_copy(folder, stamp, work, "f10-a201", files,
                        lambda c: analyse_repaired(c, REGION, run_))
    c2 = _on_copy(folder, stamp, work, "f10-c2", files,
                  lambda c: analyse_engine_labels(c, REGION, run_, li.C2))
    if ci.source_files(folder, stamp) != files:
        raise DemandFactorError("the backup changed while it was read")
    results = {"version": DEMANDFACTORS_VERSION, "report_version": DEMANDFACTORS_REPORT_VERSION, "label_baseline": LABEL_BASELINE,
               "inventory": inventory(), "stored": st, "main": main, "a201_actual": repaired,
               "c2_engine": c2}
    rep = {"header": {"stamp": stamp, "now": run_["now"], "settings_basis": run_["basis"],
                      "settings_effective": ci.effective_settings(run_["settings"]),
                      "preflight": pre, "label_baseline_check": base,
                      "source_files": files, "code_sha256": ci.code_hash()},
           "results": results,
           "results_sha256": li.ts.sha(json.dumps(results, sort_keys=True, default=str))}
    (out / "demandfactors.json").write_text(json.dumps(rep, indent=1, sort_keys=True,
                                                       default=str), encoding="utf-8")
    return rep


# -- 6. engine runs: the total effect through the unchanged statistics -------------------------
# Every run states both global factors (review P0-80): D1 off / historical (the
# production formula on every recorded id) / weighted (the engine's own unknown
# weights in its denominator); D4 off / stale (production's kept per-scan
# counts) / recount (the same formula, every scan counted again).
FACTOR_RUNS = (("F1", (), "off", "off"), ("FH", (), "historical", "off"),
               ("FW", (), "weighted", "off"), ("FD4", (), "off", "stale"),
               ("FD4R", (), "off", "recount"), ("FC2N", li.C2, "off", "off"),
               ("FC2H", li.C2, "historical", "off"), ("FC2W", li.C2, "weighted", "off"))
# The main alternatives again with retention-safe rollups (labelintegrity
# retention_safe_rebuild: complete days only, stored sums of the others kept).
RETENTION_FACTOR_RUNS = (("RF1", (), "off", "off"), ("RFH", (), "historical", "off"),
                         ("RFW", (), "weighted", "off"), ("RFC2N", li.C2, "off", "off"))
D1_MODES = ("off", "historical", "weighted")
D4_MODES = ("off", "stale", "recount")


def weighted_sale_check(conn, region: str, scope: str, houses, now: int) -> float | None:
    """The sale check with the unknown weights in its denominator (A2-03),
    taken from the engine's own contributions (engine_row) on the historical
    sample, clamped and gated like production. Offline only; an exploratory
    variant, not an identified correction."""
    rows = sample(conn, region, tuple(houses), now, "historical")
    v = engine_variants(rows)
    lo, hi = checks.FACTOR_LIMITS
    w = v["count_weighted"]
    factor = (None if w is None or v["used"] < checks.SALE_CHECK_MIN else min(max(w, lo), hi))
    checks._write(conn, region, scope, "sale_check", [
        ("total", v["used"], None, factor,
         json.dumps({"factor_mode": "weighted", "application_policy": "offline_weighted",
                     "applied": 1.0 if factor is None else factor, "true_sold": v["true_sold"],
                     "expected_sold": v["expected_sold"], "counted_sold": v["counted_sold"],
                     "excluded": v["excluded"]}))], now)
    return factor


def legacy_sale_check(conn, region: str, scope: str, houses, now: int) -> float | None:
    """The sale check as production applied it before the D1 safety change
    (offline only, to reproduce the historical factor): the clamped
    candidate of checks.sale_check_diagnostic when the old switch was on and
    at least SALE_CHECK_MIN auctions were checked, else None."""
    d = checks.sale_check_diagnostic(conn, region, scope, houses, now)
    applied = d["candidate"] if LEGACY_SALE_CHECK_CORRECT else None
    _record_offline_application(conn, region, scope, now, applied, "offline_legacy")
    return applied


def _record_offline_application(conn, region: str, scope: str, now: int,
                                applied: float | None, policy: str) -> None:
    """The total row of an offline scenario's sale check records the factor
    the scenario really applies (D1 safety review P1-84): never the
    production policy's 1 when the scenario multiplies the demand."""
    rows = checks.rows(conn, region, scope, "sale_check")
    out = []
    for r in rows:
        detail = dict(r["detail"] or {})
        if r["part"] == "total":
            detail.update(applied=1.0 if applied is None else applied,
                          application_policy=policy)
        out.append((r["part"], r["cases"], r["value"], r["value2"],
                    json.dumps(detail, sort_keys=True) if detail else None))
    checks._write(conn, region, scope, "sale_check", out, now)


def _no_sale_check(conn, region: str, scope: str, houses, now: int) -> None:
    """No sale factor, recorded as such (the copy's stored rows would else
    show the backup's factor)."""
    checks._write(conn, region, scope, "sale_check",
                  [("total", 0, None, None, json.dumps({
                      "factor_mode": "off", "applied": 1.0,
                      "application_policy": "offline_off"}))], now)
    return None


@contextmanager
def factor_mode(d1: str, d4: str):
    """Both global factors of one recompute on a copy, set explicitly; yields
    the effective settings as they stand inside the context. d4 'recount'
    needs the kept per-scan counts deleted on the copy (run_factor_scenario)."""
    if d1 not in D1_MODES or d4 not in D4_MODES:
        raise DemandFactorError(f"unknown factor mode {d1}/{d4}")
    from . import ownresults
    real_sc, real_hf, real_id = checks.sale_check, checks.HIDDEN_FLOW, ownresults.trusted_id
    try:
        checks.HIDDEN_FLOW = d4 != "off"
        if d1 == "off":
            checks.sale_check = _no_sale_check   # type: ignore[assignment]
        elif d1 == "weighted":
            checks.sale_check = weighted_sale_check   # type: ignore[assignment]
        if d1 == "historical":
            checks.sale_check = legacy_sale_check   # type: ignore[assignment]
            ownresults.trusted_id = lambda p: p.get("auction_id")   # type: ignore[assignment]
        yield {"d1": d1, "d4": d4, "sale_check": getattr(checks.sale_check, "__name__", "?"),
               "trusted_id": "every recorded id" if d1 == "historical" else "sure ids (PR 4)",
               "SALE_CHECK_CORRECT": LEGACY_SALE_CHECK_CORRECT if d1 == "historical" else None,
               "d1_applied": D1_OFFLINE_APPLICATION[d1],
               "production_D1_APPLIED": checks.D1_APPLIED,
               "SALE_CHECK_MIN": checks.SALE_CHECK_MIN, "FACTOR_LIMITS": list(checks.FACTOR_LIMITS),
               "HIDDEN_FLOW": checks.HIDDEN_FLOW, "HIDDEN_SOLD_SHARE": checks.HIDDEN_SOLD_SHARE,
               "HIDDEN_WINDOW": checks.HIDDEN_WINDOW, "exact_clock": _exact_clock()}
    finally:
        checks.sale_check, checks.HIDDEN_FLOW = real_sc, real_hf   # type: ignore[assignment]
        ownresults.trusted_id = real_id   # type: ignore[assignment]


def _factor_run(folder: Path, stamp: str, work: Path, region: str, name: str, run_: dict,
                inputs: dict, spec: tuple, retention: bool) -> dict:
    ci.bind_work(work, inputs)
    done = ci.load_scenario(work, name, inputs)
    if done is not None:
        return done
    flags, d1, d4 = spec
    copy_dir = ci.new_copy_dir(work, name)
    started = time.monotonic()
    try:
        hist = ci.make_copy(folder, stamp, copy_dir, inputs["source_files"])
        if inputs.get("migrated_from") is not None:
            ci.migrate_copy(hist)
        conn = ci.connect_copy(hist)
        try:
            with ci.settings_in_effect(run_):
                touched = ci.correct(conn, region, flags)
                rebuilt = None
                if retention:
                    rebuilt = li.retention_safe_rebuild(conn, region)
                else:
                    ci.rebuild_rollups(conn, region)
                if d4 == "recount":
                    conn.execute("DELETE FROM kpi_checks WHERE region = ? AND kind ="
                                 " 'hidden_scan'", (region,))
                    conn.commit()
                with factor_mode(d1, d4) as effective:
                    ci.recompute(conn, region, run_)
                rows = ci.kpi_rows(conn, region)
                factors = {"sale_check": checks.rows(conn, region, SCOPE, "sale_check"),
                           "hidden_flow": checks.rows(conn, region, SCOPE, "hidden_flow")}
                result = {"name": name, "inputs": inputs, "flags": list(flags),
                          "factor_mode": {"d1": d1, "d4": d4}, "factor_settings": effective,
                          "rollups_rebuilt": "complete_days_only" if retention else True,
                          "retention": rebuilt if retention else None, "factors": factors,
                          "touched": touched, "kpis": rows, "export": ci.exported(rows),
                          "labels": ci.label_mix(conn, region, run_["now"],
                                                 inputs["label_window_days"]),
                          "l1": ci.l1_labels(conn, region, run_["now"]),
                          "settings_effective": ci.effective_settings(run_["settings"]),
                          "seconds": round(time.monotonic() - started, 1)}
        finally:
            conn.close()
    finally:
        shutil.rmtree(copy_dir, ignore_errors=True)
    return ci._save(work, name, result)


def run_factor_scenario(folder: Path, stamp: str, work: Path, region: str, name: str,
                        run_: dict, inputs: dict) -> dict:
    """One factor run in its own copy: the label corrections (if any), all
    rollups rebuilt (as the 7B label runs), the recompute under both factors
    set explicitly. Written to its own work folder."""
    spec = next((f, d1, d4) for n, f, d1, d4 in FACTOR_RUNS if n == name)
    return _factor_run(folder, stamp, work, region, name, run_, inputs, spec, False)


def run_retention_factor(folder: Path, stamp: str, work: Path, region: str, name: str,
                         run_: dict, inputs: dict) -> dict:
    """The same with retention-safe rollups (complete days only), in its own
    work folder."""
    spec = next((f, d1, d4) for n, f, d1, d4 in RETENTION_FACTOR_RUNS if n == name)
    return _factor_run(folder, stamp, work, region, name, run_, inputs, spec, True)


FACTOR_PAIRS = (("F1", "FH", "historical D1 against none"),
                ("F1", "FW", "weighted D1 against none"),
                ("FW", "FH", "historical against weighted D1"),
                ("F1", "FD4", "D4 (stale counts) against none"),
                ("F1", "FD4R", "D4 (recounted) against none"),
                ("FD4R", "FD4", "stale against recounted D4"),
                ("F1", "FC2N", "C2 labels, both factors neutral"),
                ("FC2N", "FC2H", "historical D1 under C2"),
                ("FC2N", "FC2W", "weighted D1 under C2"),
                ("FH", "FC2H", "C2 labels under the historical D1"),
                ("FW", "FC2W", "C2 labels under the weighted D1"),
                ("F1", "FC2W", "C2 and weighted D1 against none"))
RETENTION_FACTOR_PAIRS = (("RF1", "RFH", "F1", "FH"), ("RF1", "RFW", "F1", "FW"),
                          ("RF1", "RFC2N", "F1", "FC2N"))
# Version 2 field groups, kept unchanged for the engine runs' identity (see
# DEMANDFACTORS_REPORT_VERSION); the report uses REPORT_FIELD_GROUPS.
FIELD_GROUPS = {
    "direct": ("velocity_per_hour", "days_of_supply", "miss_rate", "demand_2h_p10",
               "demand_2h_p50", "demand_2h_p90", "demand_8h_p10", "demand_8h_p50",
               "demand_8h_p90", "demand_24h_p10", "demand_24h_p50", "demand_24h_p90"),
    "price": ("rec_price", "max_price", "sell_floor", "reserve_price", "price_2h_80",
              "price_8h_80", "price_24h_80", "gear_price", "evh_price", "flip_max_buy",
              "flip_resell"),
    "probability": ("rec_prob_2h", "rec_prob_8h", "rec_prob_24h", "prob_2h", "prob_8h",
                    "prob_24h", "model_prob_2h", "model_prob_8h", "model_prob_24h",
                    "sell_prob_24h", "gear_chance_2h", "gear_chance_8h", "gear_chance_24h",
                    "evh_prob", "flip_prob", "meas_prob_2h", "meas_prob_8h", "meas_prob_24h"),
    "duration": ("eta_2h", "eta_8h", "eta_24h", "rec_listing", "listing_2h", "listing_8h",
                 "listing_24h", "median_hours_to_sell", "half_life_h", "flip_exit_h",
                 "dp_wait_h"),
    "decision": ("flip_ok", "queue_top_2h", "queue_top_8h", "queue_top_24h", "low_chance_2h",
                 "low_chance_8h", "low_chance_24h", "followed_up", "flip_units", "flip_kelly")}

# Field groups for the decomposition (review P0-80, P1-82). "multiplier": the
# fields analysis.market_v2 scales deterministically by the factor (miss_rate,
# velocity_per_hour, the demand series via _scaled); "derived": arithmetic on
# them (days_of_supply = listed / velocity); together the direct effect. The
# other groups are indirect engine effects: downstream fields that changed.
# The comparison does not show whether a downstream change came from a
# deterministic derivation or from a re-estimated parameter, so no group is
# called a refit (actual parameter refits are not measured here).
DIRECT_GROUPS = ("multiplier", "derived")
REPORT_FIELD_GROUPS = {
    "multiplier": ("velocity_per_hour", "miss_rate", "demand_2h_p10",
                   "demand_2h_p50", "demand_2h_p90", "demand_8h_p10", "demand_8h_p50",
                   "demand_8h_p90", "demand_24h_p10", "demand_24h_p50", "demand_24h_p90"),
    "derived": ("days_of_supply",),
    "price": ("rec_price", "max_price", "sell_floor", "reserve_price", "price_2h_80",
              "price_8h_80", "price_24h_80", "gear_price", "evh_price", "flip_max_buy",
              "flip_resell"),
    "probability": ("rec_prob_2h", "rec_prob_8h", "rec_prob_24h", "prob_2h", "prob_8h",
                    "prob_24h", "model_prob_2h", "model_prob_8h", "model_prob_24h",
                    "sell_prob_24h", "gear_chance_2h", "gear_chance_8h", "gear_chance_24h",
                    "evh_prob", "flip_prob", "meas_prob_2h", "meas_prob_8h", "meas_prob_24h"),
    "duration": ("eta_2h", "eta_8h", "eta_24h", "rec_listing", "listing_2h", "listing_8h",
                 "listing_24h", "median_hours_to_sell", "half_life_h", "flip_exit_h",
                 "dp_wait_h"),
    "decision": ("flip_ok", "queue_top_2h", "queue_top_8h", "queue_top_24h", "low_chance_2h",
                 "low_chance_8h", "low_chance_24h", "followed_up", "flip_units", "flip_kelly")}


def _velocity_ratio(a: dict, b: dict) -> dict:
    """The direct effect: velocity_per_hour of b over a, per market row, with
    the rows where it is not a ratio counted apart (missing on one side,
    zero, undefined)."""
    from . import labelimpact as lm
    vals = []
    cats = {"missing": 0, "zero_before": 0, "zero_after": 0, "undefined": 0}
    for k in set(a["kpis"]) | set(b["kpis"]):
        if not lm._is_market(k):
            continue
        ra, rb = a["kpis"].get(k), b["kpis"].get(k)
        if ra is None or rb is None:
            cats["missing"] += 1
            continue
        va, vb_ = ra.get("velocity_per_hour"), rb.get("velocity_per_hour")
        if va is None or vb_ is None:
            cats["undefined"] += 1
        elif va == 0:
            cats["zero_before"] += 1
        elif vb_ == 0:
            cats["zero_after"] += 1
            vals.append(0.0)
        else:
            vals.append(vb_ / va)
    return {"ratio": ci._dist(vals), "not_a_ratio": cats}


def _groups(a: dict, b: dict) -> dict:
    """Market rows with a changed statistic, per field group (any field of
    the group changed), and the rows whose only changed statistics are
    direct fields (multiplier and derived, no indirect engine effect)."""
    from . import labelimpact as lm
    out: dict = {g: 0 for g in REPORT_FIELD_GROUPS}
    other = only_direct = direct_and_indirect = only_indirect = changed = 0
    known = {c for cols in REPORT_FIELD_GROUPS.values() for c in cols}
    direct = {c for g in DIRECT_GROUPS for c in REPORT_FIELD_GROUPS[g]}
    for k in set(a["kpis"]) | set(b["kpis"]):
        if not lm._is_market(k):
            continue
        ra, rb = a["kpis"].get(k), b["kpis"].get(k)
        if ra == rb:
            continue
        changed += 1
        if ra is None or rb is None:
            other += 1
            continue
        fields = {c for c in set(ra) | set(rb) if ra.get(c) != rb.get(c)}
        for g, cols in REPORT_FIELD_GROUPS.items():
            if fields & set(cols):
                out[g] += 1
        if fields - known:
            other += 1
        if fields <= direct:
            only_direct += 1
        elif fields & direct:
            direct_and_indirect += 1
        else:
            only_indirect += 1
    return {"market_rows_changed": changed, "rows_changed_by_group": out,
            "rows_with_other_fields_changed": other,
            "rows_changed_only_in_direct_fields": only_direct,
            "rows_with_direct_and_indirect_engine_effects": direct_and_indirect,
            "rows_with_indirect_engine_effects_only": only_indirect,
            "actual_parameter_refits": "not measured: the comparison shows downstream"
                                       " field changes only"}


def _row_universe(a: dict, b: dict) -> dict:
    """Both directions of a row-by-row comparison: rows only in a, only in b,
    identical and different among the shared ones."""
    ka, kb = set(a), set(b)
    shared = ka & kb
    same = sum(1 for k in shared if a[k] == b[k])
    return {"rows_a": len(ka), "rows_b": len(kb), "only_in_a": len(ka - kb),
            "only_in_b": len(kb - ka), "shared": len(shared), "identical": same,
            "different": len(shared) - same,
            "examples_only_in_a": sorted(ka - kb)[:5], "examples_only_in_b": sorted(kb - ka)[:5]}


def _as_rows(x) -> dict:
    if isinstance(x, dict):
        return x
    if isinstance(x, list):
        return {json.dumps(e, sort_keys=True, default=str): e for e in x}
    return {"value": x}


def baseline_provenance(a: dict, b: dict) -> list[str]:
    """What fails in the provenance of the baseline run b against the run a it
    is compared with (review P1-81b): its content hash recomputed, the hash
    listed in the verified 10E report's manifest, the scenario (S0r: no label
    flag, full rebuild), and the inputs and effective settings of both runs
    (the engine trees excepted, each verified by its own identity)."""
    fails = []
    stored = b.get("content_sha256")
    try:
        recomputed = ci.content_sha256(b)
    except (TypeError, ValueError) as e:
        return [f"content hash not computable: {e}"]
    if not stored or recomputed != stored:
        fails.append("content hash does not match the file's own")
    if recomputed != S0R_CONTENT_SHA256:
        fails.append("content hash is not the S0r listed in the verified 10E report")
    if b.get("name") != "S0r":
        fails.append(f"scenario name {b.get('name')!r}, not S0r")
    if b.get("flags") != []:
        fails.append("label flags set")
    if b.get("retention") is not None or b.get("rollups_rebuilt") is not True:
        fails.append("not a full-rebuild run")
    ia, ib = a.get("inputs") or {}, b.get("inputs") or {}
    if not ib:
        fails.append("no inputs recorded")
    for k in sorted(set(ia) | set(ib)):
        if k not in BASELINE_INPUTS_IGNORED and ia.get(k) != ib.get(k):
            fails.append(f"input {k} differs")
    sa, sb = a.get("settings_effective"), b.get("settings_effective")
    if sb is None:
        fails.append("no effective settings recorded")
    elif sa != sb:
        fails.append("effective settings differ: "
                     + ", ".join(sorted(k for k in set(sa or {}) | set(sb)
                                        if (sa or {}).get(k) != sb.get(k)))[:400])
    return fails


def _baseline_run(a: dict, path: Path | None) -> dict:
    """F1 against the 10E S0r run (review P1-81 / P1-81b): one of
    BASELINE_STATES. Not supplied and unverifiable are never a comparison;
    verified_different reports the rows and export entries that differ, in
    both directions."""
    if path is None:
        return {"status": "not_supplied", "acceptance": False}
    try:
        b = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return {"status": "unverifiable", "acceptance": False,
                "why": [f"not readable: {type(e).__name__}"]}
    if not isinstance(b, dict) or not isinstance(b.get("kpis"), dict):
        return {"status": "unverifiable", "acceptance": False, "why": ["not a run file"]}
    fails = baseline_provenance(a, b)
    if fails:
        return {"status": "unverifiable", "acceptance": False, "why": fails,
                "file_content_sha256": b.get("content_sha256")}
    rows = _row_universe(a["kpis"], b["kpis"])
    export = _row_universe(_as_rows(a.get("export")), _as_rows(b.get("export")))
    same = all(u["only_in_a"] == u["only_in_b"] == u["different"] == 0 for u in (rows, export))
    status = "verified_identical" if same else "verified_different"
    return {"status": status, "acceptance": same,
            "provenance": {"s0r_content_sha256": b["content_sha256"],
                           "listed_in_10e_report": LABEL_BASELINE["results_sha256"],
                           "scenario": {"name": b["name"], "flags": b["flags"],
                                        "full_rebuild": True},
                           "inputs_compared_except": list(BASELINE_INPUTS_IGNORED),
                           "settings_effective": "equal",
                           "factor_semantics": "S0r ran the production D1 (dormant under the"
                                               " PR 4 identity rule: 3 accepted joins < 30)"
                                               " and D4 off; F1 sets both off explicitly; the"
                                               " two agree only while D1 stays dormant"},
            "rows": rows, "export": export}


def impact_report(folder: Path, stamp: str, work: Path, region: str = REGION,
                  settings: dict | None = None, engine_code: Path | None = None,
                  engine_commit: str | None = None, retention_work: Path | None = None,
                  baseline_run: Path | None = None) -> dict:
    """The factor runs compared pairwise (FACTOR_PAIRS) through the PR 7B
    comparison, each run read under its verified execution identity; per
    pair the direct effect (velocity ratio, with the rows that are not a
    ratio counted) apart from the indirect engine effects (downstream field
    groups) and the total; the retention-safe runs against their full-rebuild twins.
    One run pair in memory at a time."""
    from . import codeidentity as cid
    from . import labelimpact as lm
    from . import pitbacktest
    conn = pitbacktest.open_backup(folder, stamp)
    try:
        run_ = ci.stored_run(conn, region, settings)
        base_inputs = ci.inputs_of(conn, folder, stamp, region, run_, None, None)
        classes = ci.item_classes(conn)
    finally:
        conn.close()
    roots = cid.EXECUTION_ROOTS + (("demandfactors", "run_factor_scenario"),)
    ident = lm.run_set_identity(work, engine_code, roots, engine_commit)
    inputs = lm.expected_inputs(base_inputs, ident)
    heads: dict = {}
    out: dict = {}
    above: dict = {}
    with ci.settings_in_effect(run_):
        f1 = ci.load_scenario(Path(work), "F1", inputs)
        if f1 is None:
            raise DemandFactorError("run F1 not computed")
        baseline = _baseline_run(f1, baseline_run)
        del f1
        for a_name, b_name, what in FACTOR_PAIRS:
            a = ci.load_scenario(Path(work), a_name, inputs)
            b = ci.load_scenario(Path(work), b_name, inputs)
            if a is None or b is None:
                raise DemandFactorError(f"run {a_name} or {b_name} not computed")
            for n, r in ((a_name, a), (b_name, b)):
                heads[n] = {"flags": r["flags"], "factor_mode": r["factor_mode"],
                            "factor_settings": r.get("factor_settings"),
                            "factors": r["factors"], "content_sha256": r["content_sha256"]}
            cmp = ci.compare(a, b)
            summ = lm._run_summary(a, b, cmp, lm._touched(b), classes)
            summ["what"] = what
            summ["direct_velocity_ratio"] = _velocity_ratio(a, b)
            summ["field_groups"] = _groups(a, b)
            if a_name == "F1":
                above[b_name] = lm._above(cmp)
            out[f"{a_name}->{b_name}"] = summ
            del a, b, cmp
        retention: dict = {}
        if retention_work is not None:
            rroots = cid.EXECUTION_ROOTS + (("demandfactors", "run_retention_factor"),)
            rident = lm.run_set_identity(retention_work, engine_code, rroots, engine_commit)
            rinputs = lm.expected_inputs(base_inputs, rident)
            for a_name, b_name, fa, fb in RETENTION_FACTOR_PAIRS:
                a = ci.load_scenario(Path(retention_work), a_name, rinputs)
                b = ci.load_scenario(Path(retention_work), b_name, rinputs)
                if a is None or b is None:
                    raise DemandFactorError(f"run {a_name} or {b_name} not computed")
                heads[a_name] = {"retention": a.get("retention"),
                                 "content_sha256": a["content_sha256"]}
                heads[b_name] = {"retention": b.get("retention"),
                                 "content_sha256": b["content_sha256"]}
                cmp = ci.compare(a, b)
                retention[f"{a_name}->{b_name}"] = {
                    "classes": ci._strip(cmp)["classes"],
                    "direct_velocity_ratio": _velocity_ratio(a, b),
                    "field_groups": _groups(a, b),
                    "against_full_rebuild": lm._overlap(above.get(fb, set()), lm._above(cmp))}
                del a, b, cmp
            ident = {"main": ident, "retention": rident}
    results = {"pairs": out, "retention_safe": retention, "baseline_f1_vs_10e_s0r": baseline,
               "not_evaluated": "predictive accuracy and economic value: no recorded forecast;"
                                " no factor is proposed"}
    return {"header": {"inputs": base_inputs, "identity": ident, "runs": heads,
                       "production_unchanged": True},
            "results": results,
            "results_sha256": li.ts.sha(json.dumps(results, sort_keys=True, default=str))}


# -- CLI -------------------------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    ap = argparse.ArgumentParser(prog="python -m auction_forever.demandfactors")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a1 = sub.add_parser("analyse", help="the factor analysis on throwaway copies")
    a2 = sub.add_parser("run", help="one factor run through the statistics engine")
    a3 = sub.add_parser("impact", help="the factor runs compared")
    for p in (a1, a2, a3):
        p.add_argument("backups")
        p.add_argument("stamp")
        p.add_argument("--settings", help="the settings JSON (when not recorded)")
    a1.add_argument("work")
    a1.add_argument("out")
    a1.add_argument("--baseline", help="the 10E impact report (verified against its hash)")
    a2.add_argument("--work", required=True)
    a2.add_argument("--scenario", required=True,
                    choices=[n for n, *_x in FACTOR_RUNS + RETENTION_FACTOR_RUNS])
    a3.add_argument("--work", required=True)
    a3.add_argument("--retention-work")
    a3.add_argument("--engine-code")
    a3.add_argument("--engine-commit")
    a3.add_argument("--baseline-run", help="the 10E S0r run file, compared with F1")
    a3.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    settings = json.loads(Path(a.settings).read_text(encoding="utf-8")) if a.settings else None
    folder = Path(a.backups)
    from . import codeidentity, labelimpact, pitbacktest
    try:
        if a.cmd == "analyse":
            rep = run(folder, a.stamp, Path(a.work), Path(a.out), settings,
                      Path(a.baseline) if a.baseline else None)
            print(rep["results_sha256"])
            return 0
        if a.cmd == "run":
            work = Path(a.work)
            ci.claim_work(work, folder)
            with ci.work_lock(work):
                conn = pitbacktest.open_backup(folder, a.stamp)
                try:
                    run_ = ci.stored_run(conn, REGION, settings)
                    ci.preflight(conn, REGION, run_["now"])
                    inputs = ci.inputs_of(conn, folder, a.stamp, REGION, run_, None, None)
                finally:
                    conn.close()
                job = (run_retention_factor if a.scenario.startswith("R")
                       else run_factor_scenario)
                r = job(folder, a.stamp, work, REGION, a.scenario, run_, inputs)
            print(json.dumps({"scenario": a.scenario, "rows": len(r["kpis"]),
                              "seconds": r["seconds"], "factors": r["factors"],
                              "content_sha256": r["content_sha256"]}, default=str))
            return 0
        if Path(a.out).exists():
            raise DemandFactorError(f"{a.out} exists: not overwritten")
        rep = impact_report(folder, a.stamp, Path(a.work), REGION, settings,
                            Path(a.engine_code) if a.engine_code else None, a.engine_commit,
                            Path(a.retention_work) if a.retention_work else None,
                            Path(a.baseline_run) if a.baseline_run else None)
        Path(a.out).write_text(json.dumps(rep, indent=1, sort_keys=True, default=str),
                               encoding="utf-8")
        print(rep["results_sha256"])
        return 0
    except (DemandFactorError, ci.ImpactError, labelimpact.LabelImpactError,
            codeidentity.CodeIdentityError) as exc:
        print(json.dumps({"refused": str(exc)}))
        return 2


if __name__ == "__main__":
    sys.exit(main())
