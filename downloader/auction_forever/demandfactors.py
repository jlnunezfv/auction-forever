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

DEMANDFACTORS_VERSION = 1
LABEL_BASELINE = {"labelintegrity": li.LABELINTEGRITY_VERSION, "labelimpact": 3,
                  "results_sha256": "0b0f2b7187fc8bab6ae6fe14b5df3e44978a9adc5d4e0eef5d63b6ba82b95281"}
REGION = "eu"
SCOPE = "pve_horde"
IDENTITY_MODES = ("trusted", "historical")   # PR 4 rule / every recorded id (before PR 4)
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
        "sale_check": {"code": "checks.sale_check", "default_on": checks.SALE_CHECK_CORRECT,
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
def identity(mode: str):
    """'trusted': the current rule (a sure id only, PR 4). 'historical': every
    recorded id, as before PR 4 (what the stored run used)."""
    if mode not in IDENTITY_MODES:
        raise DemandFactorError(f"unknown identity mode {mode}")
    from . import ownresults
    real = ownresults.trusted_id
    if mode == "historical":
        ownresults.trusted_id = lambda p: p.get("auction_id")   # type: ignore[assignment]
    try:
        yield
    finally:
        ownresults.trusted_id = real   # type: ignore[assignment]


def sample(conn, region: str, houses: tuple, now: int, mode: str) -> list[dict]:
    """The posts checks.sale_check reads under an identity mode, with the
    features of their API auction (labelintegrity._own_features), its unknown
    weight, the post's own quantity and whether the API item agrees."""
    from . import sellresults
    since = now - checks.CHECK_DAYS * 86400
    with identity(mode):
        posts = [p for p in sellresults.load(conn, region, now, days=checks.CHECK_DAYS).posts
                 if p.get("auction_id") and p["posted_at"] >= since
                 and p.get("status") in ("sold", "expired", "cancelled")]
    out = []
    for p in posts:
        for house in houses:
            f = li._own_features(conn, region, house, int(p["auction_id"]))
            if f is None or f["ended_at"] is None:
                continue
            w = conn.execute(f"SELECT COALESCE(p_sold, {_W_SQL}) FROM auctions WHERE region = ?"
                             " AND house_id = ? AND auction_id = ?",
                             (region, house, int(p["auction_id"]))).fetchone()[0]
            out.append({"post": p.get("seq") or p.get("id") or p["auction_id"],
                        "auction": int(p["auction_id"]), "house": house,
                        "truth": p["status"], "post_quantity": int(p.get("quantity") or 0),
                        "post_item": p["item_id"], "post_suffix": p.get("suffix") or "",
                        "unit_price": p.get("unit_price"), "id_match": p.get("id_match"),
                        "item_agrees": f["item"] == p["item_id"], "weight": float(w or 0.0),
                        "features": f})
            break
    out.sort(key=lambda r: (r["house"], r["auction"]))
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
            "production_used": (n >= checks.SALE_CHECK_MIN and checks.SALE_CHECK_CORRECT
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
        out[k] = {"valid_draws": len(d), "undefined_draws": undefined[k],
                  "p2_5": d[int(0.025 * (len(d) - 1))] if d else None,
                  "p97_5": d[int(0.975 * (len(d) - 1))] if d else None}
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
        out[dim] = {g: {**{k: v for k, v in variants(rs, {}).items() if k != "cells"},
                        "interval": bootstrap(rs, {}, b=500)["intervals"] if rs else {}}
                    for g, rs in sorted(groups.items())}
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


# -- 5. the analysis on copies ---------------------------------------------------------------
def _houses(conn, region: str) -> tuple:
    return tuple(h for (h,) in conn.execute(
        "SELECT DISTINCT house_id FROM snapshots WHERE region = ? ORDER BY 1", (region,)))


def analyse_copy(conn, region: str, run: dict, stored_hidden: dict | None) -> dict:
    """Everything that reads the unrepaired copy."""
    now = run["now"]
    houses = _houses(conn, region)
    out: dict = {"houses": list(houses)}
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
                f = checks.sale_check(conn, region, SCOPE, houses, now)
            repro[m] = {"returned": f, "rows": checks.rows(conn, region, SCOPE, "sale_check")}
        out["reproduction"] = repro
        hist = samples["historical"]
        out["variants"] = {m: {name: variants(samples[m], rules)
                               for name, rules in LABEL_RULES.items()} for m in IDENTITY_MODES}
        out["intervals"] = {name: bootstrap(hist, rules) for name, rules in LABEL_RULES.items()}
        out["selection"] = selection(conn, region, houses, now, hist, "historical")
        out["segments"] = segments(conn, region, houses, now, hist)
        sold_ph = (stored_hidden or {}).get("detail", {}).get("sold_per_hour") \
            if stored_hidden else None
        out["hidden"] = hidden(conn, region, houses, now, sold_ph)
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


def run(folder: Path, stamp: str, work: Path, out: Path, settings: dict | None) -> dict:
    """The whole 10F analysis on two throwaway copies; writes out/demandfactors.json."""
    from . import pitbacktest
    folder, work, out = Path(folder), Path(work), Path(out)
    for x in (work, out):
        if ci._overlap(folder, x):
            raise DemandFactorError(f"{x} may not overlap the backup folder")
    work.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    files = ci.source_files(folder, stamp)
    conn = pitbacktest.open_backup(folder, stamp)
    try:
        run_ = ci.stored_run(conn, REGION, settings)
        st = stored(conn, REGION)
    finally:
        conn.close()
    hidden_row = next((r for r in st["hidden_flow"] if r["scope"] == SCOPE), None)
    main = _on_copy(folder, stamp, work, "f10-main", files,
                    lambda c: analyse_copy(c, REGION, run_, hidden_row))
    repaired = _on_copy(folder, stamp, work, "f10-a201", files,
                        lambda c: analyse_repaired(c, REGION, run_))
    if ci.source_files(folder, stamp) != files:
        raise DemandFactorError("the backup changed while it was read")
    results = {"version": DEMANDFACTORS_VERSION, "label_baseline": LABEL_BASELINE,
               "inventory": inventory(), "stored": st, "main": main, "a201_actual": repaired}
    rep = {"header": {"stamp": stamp, "now": run_["now"], "settings_basis": run_["basis"],
                      "source_files": files, "code_sha256": ci.code_hash()},
           "results": results,
           "results_sha256": li.ts.sha(json.dumps(results, sort_keys=True, default=str))}
    (out / "demandfactors.json").write_text(json.dumps(rep, indent=1, sort_keys=True,
                                                       default=str), encoding="utf-8")
    return rep


# -- 6. engine runs: the total effect through the unchanged statistics -------------------------
FACTOR_RUNS = (("F1", (), "off"), ("FH", (), "historical"), ("FW", (), "weighted"),
               ("FD4", (), "hidden"), ("FC2H", li.C2, "historical"),
               ("FC2W", li.C2, "weighted"))


def weighted_sale_check(conn, region: str, scope: str, houses, now: int) -> float | None:
    """The sale check with the unknown weights in its denominator (A2-03) on
    the historical sample, clamped and gated like production. Offline only."""
    rows = sample(conn, region, tuple(houses), now, "historical")
    v = variants(rows, {})
    lo, hi = checks.FACTOR_LIMITS
    factor = (None if v["weighted"] is None or v["n"] < checks.SALE_CHECK_MIN
              else min(max(v["weighted"], lo), hi))
    checks._write(conn, region, scope, "sale_check", [
        ("total", v["n"], None, factor,
         json.dumps({"factor_mode": "weighted", "true_sold": v["true_sold"],
                     "weighted_sold": v["weighted_sold"], "counted_sold": v["counted_sold"]}))]
        + [(k, n, None, None, None) for k, n in v["cells"].items()], now)
    return factor


def _no_sale_check(conn, region: str, scope: str, houses, now: int) -> None:
    """No sale factor, recorded as such (the copy's stored rows would else
    show the backup's factor)."""
    checks._write(conn, region, scope, "sale_check",
                  [("total", 0, None, None, json.dumps({"factor_mode": "off"}))], now)
    return None


@contextmanager
def factor_mode(mode: str):
    """The factor the recompute uses on a copy: off (none), historical (the
    production formula on every recorded id), weighted (A2-03 variant on the
    same sample) or hidden (D4 on, sale factor off)."""
    real_sc, real_hf = checks.sale_check, checks.HIDDEN_FLOW
    try:
        if mode in ("off", "hidden"):
            checks.sale_check = _no_sale_check   # type: ignore[assignment]
            checks.HIDDEN_FLOW = mode == "hidden"
            yield
        elif mode == "historical":
            with identity("historical"):
                yield
        elif mode == "weighted":
            checks.sale_check = weighted_sale_check   # type: ignore[assignment]
            yield
        else:
            raise DemandFactorError(f"unknown factor mode {mode}")
    finally:
        checks.sale_check, checks.HIDDEN_FLOW = real_sc, real_hf   # type: ignore[assignment]


def run_factor_scenario(folder: Path, stamp: str, work: Path, region: str, name: str,
                        run_: dict, inputs: dict) -> dict:
    """One factor run in its own copy: the label corrections (if any), all
    rollups rebuilt (as the 7B label runs), the recompute under the factor
    mode. Written to its own work folder."""
    ci.bind_work(work, inputs)
    done = ci.load_scenario(work, name, inputs)
    if done is not None:
        return done
    flags, mode = next((f, m) for n, f, m in FACTOR_RUNS if n == name)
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
                ci.rebuild_rollups(conn, region)
                with factor_mode(mode):
                    ci.recompute(conn, region, run_)
                rows = ci.kpi_rows(conn, region)
                factors = {"sale_check": checks.rows(conn, region, SCOPE, "sale_check"),
                           "hidden_flow": checks.rows(conn, region, SCOPE, "hidden_flow")}
                result = {"name": name, "inputs": inputs, "flags": list(flags),
                          "factor_mode": mode, "rollups_rebuilt": True, "factors": factors,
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


FACTOR_PAIRS = (("F1", "FH", "historical factor against none"),
                ("F1", "FW", "weighted factor against none"),
                ("FW", "FH", "historical against weighted"),
                ("F1", "FD4", "hidden flow against none"),
                ("FH", "FC2H", "C2 labels under the historical factor"),
                ("FW", "FC2W", "C2 labels under the weighted factor"),
                ("F1", "FC2W", "C2 and weighted factor against none"))


def _velocity_ratio(a: dict, b: dict) -> dict:
    """The direct effect: velocity_per_hour of b over a, per market row."""
    from . import labelimpact as lm
    vals = []
    for k, ra in a["kpis"].items():
        if not lm._is_market(k):
            continue
        va, vb_ = (ra or {}).get("velocity_per_hour"), (b["kpis"].get(k) or {}).get("velocity_per_hour")
        if va and vb_:
            vals.append(vb_ / va)
    return ci._dist(vals)


def impact_report(folder: Path, stamp: str, work: Path, region: str = REGION,
                  settings: dict | None = None, engine_code: Path | None = None,
                  engine_commit: str | None = None) -> dict:
    """The factor runs compared pairwise (FACTOR_PAIRS) through the PR 7B
    comparison, each run read under its verified execution identity; the
    direct effect (velocity ratio) apart from the total effect (every other
    field the unchanged engine derives). One run pair in memory at a time."""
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
    with ci.settings_in_effect(run_):
        for a_name, b_name, what in FACTOR_PAIRS:
            a = ci.load_scenario(Path(work), a_name, inputs)
            b = ci.load_scenario(Path(work), b_name, inputs)
            if a is None or b is None:
                raise DemandFactorError(f"run {a_name} or {b_name} not computed")
            for n, r in ((a_name, a), (b_name, b)):
                heads[n] = {"flags": r["flags"], "factor_mode": r["factor_mode"],
                            "factors": r["factors"], "content_sha256": r["content_sha256"]}
            cmp = ci.compare(a, b)
            summ = lm._run_summary(a, b, cmp, lm._touched(b), classes)
            summ["what"] = what
            summ["direct_velocity_ratio"] = _velocity_ratio(a, b)
            out[f"{a_name}->{b_name}"] = summ
            del a, b, cmp
    results = {"pairs": out, "not_evaluated": "predictive accuracy and economic value: no"
                                              " recorded forecast; no factor is proposed"}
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
    a2.add_argument("--work", required=True)
    a2.add_argument("--scenario", required=True, choices=[n for n, _f, _m in FACTOR_RUNS])
    a3.add_argument("--work", required=True)
    a3.add_argument("--engine-code")
    a3.add_argument("--engine-commit")
    a3.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    settings = json.loads(Path(a.settings).read_text(encoding="utf-8")) if a.settings else None
    folder = Path(a.backups)
    from . import codeidentity, labelimpact, pitbacktest
    try:
        if a.cmd == "analyse":
            rep = run(folder, a.stamp, Path(a.work), Path(a.out), settings)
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
                r = run_factor_scenario(folder, a.stamp, work, REGION, a.scenario, run_, inputs)
            print(json.dumps({"scenario": a.scenario, "rows": len(r["kpis"]),
                              "seconds": r["seconds"], "factors": r["factors"],
                              "content_sha256": r["content_sha256"]}, default=str))
            return 0
        rep = impact_report(folder, a.stamp, Path(a.work), REGION, settings,
                            Path(a.engine_code) if a.engine_code else None, a.engine_commit)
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
