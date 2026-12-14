"""PR 10A: experimental readiness and the validation baseline (docs/audit/20).

An offline tool (Phase 0). From one backup it builds, in a throw-away copy:

* a versioned **validation dataset**: one row per own post up to the
  evaluation cutoff, with its outcome kind (full sale, partial sale, full
  expiry, residual expiry, cancellation, censored, unresolved), its evidence
  grade and the independent heuristic API link, the journal decision behind
  it and whether that evidence is conflicted or operationally unvalidated;
* a **manifest** binding the dataset to its inputs (SHA-256 of every byte of
  the backup files, input hashes of posts, mails and journal, the code, the
  pairing and accounting parameters, the statistics run and its settings,
  the cutoff and the evidence vintage) and to its own content hash;
* the **frozen baseline**: the production behaviour (the stored statistics
  and the Data.lua entries the addon reads, for the items you posted) kept
  apart from the predefined **Champion** policy (cheapest other minus the
  minimum decrement, replayed by PR 7A), the label mix and grades, sample
  sizes and exclusions;
* the **evidence quality and selection-bias report**: coverage by grade, how
  each validation subset differs from the whole universe, and how much an
  estimated error depends on the identity required;
* the **feasibility matrix** of the six corrections (04 §8.1) and of the
  economic Champion-Challenger step: sample available, clustering, minimum
  detectable effect, verdict.

Grades (never merged; a heuristic link is never confirmed identity):

* ``confirmed_identity``: every unit resolved by exact mail evidence (one
  id namespace; none today, ``outcomes.ID_NAMESPACES_EQUIVALENT``);
* ``unique_mail``: every unit resolved, each mail tied to this post alone;
* ``ambiguous``: a unit without a mail while a mail could be this post's;
* ``unresolved``: units past their listing time with no mail;
* ``censored``: units still listed at the cutoff (outcome not known yet).

The API link (``api_grade``: heuristic_unique / ambiguous / none / no_house)
is a second, independent axis: ``outcomes.api_links`` over the whole post
universe. Clean evaluation excludes conflicted journal evidence.

Nothing here changes a price, a setting, a statistic or anything in game, and
no correction is applied: corrections are only prepared (docs/audit/20).

    python -m auction_forever.validationbaseline <backups> <stamp> --work <dir> \\
        --out <dir> [--horizon 168] [--pit-report f.json] [--impact-report f.json]
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import shutil
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

from . import accounting as acc
from . import correctionimpact as ci
from . import outcomes as oc
from . import pitbacktest

DATASET_VERSION = 1
REGION = "eu"
HORIZON_H = 168            # the final outcome: every listing (<= 24 h + slack) has ended
GRADES = ("confirmed_identity", "unique_mail", "ambiguous", "unresolved", "censored")
KINDS = ("full_sale", "partial_sale", "full_expiry", "residual_expiry", "partial_expiry",
         "cancellation", "mixed", "censored", "unresolved")
API_GRADES = {"unique": "heuristic_unique", "ambiguous": "ambiguous", "none": "none",
              "no_house": "no_house"}
COLUMNS = ("post_key", "character", "realm", "market", "item_id", "suffix", "gear", "commodity",
           "liquidity", "posted_at", "day", "duration_h", "quantity", "unit_price", "lowest",
           "price_mode", "deposit", "kind", "grade", "mail_evidence", "sold_qty",
           "expired_qty", "cancelled_qty", "pending_qty", "unresolved_qty", "full_observation",
           "sold_all", "gross", "cut", "deposit_basis", "api_grade", "api_auction_id",
           "api_outcome", "api_label", "api_cancel_signal", "decision_id", "journal_action",
           "journal_validation", "journal_conflict", "clean", "evidence_available_at")
Z_A = 1.959964            # two-sided 5 %
Z_B = 0.841621            # power 80 %


class BaselineError(Exception):
    """A backup, work folder or output the tool refuses to use."""


# -- the dataset ----------------------------------------------------------------------------------
def outcome_kind(o: dict, quantity: int) -> str:
    """The outcome kind of one post (the five kinds of the brief kept apart)."""
    s, e, c = o["sold_qty"], o["expired_qty"], o["cancelled_qty"]
    if o["pending_qty"]:
        return "censored"
    if o["unresolved_qty"]:
        return "unresolved"
    if s == quantity:
        return "full_sale"
    if e == quantity:
        return "full_expiry"
    if c == quantity:
        return "cancellation"
    if s and e and not c:
        return "residual_expiry"
    if e and c and not s:
        return "partial_expiry"
    return "mixed"


def grade_of(o: dict) -> str:
    if o["pending_qty"]:
        return "censored"
    if o["evidence"] == "ambiguous":
        return "ambiguous"
    if o["unresolved_qty"]:
        return "unresolved"
    return "confirmed_identity" if o["evidence"] == "exact" else "unique_mail"


def _journal(conn, region: str) -> tuple[dict, dict]:
    from . import decisionjournal
    rows = acc._rows(conn, "SELECT decision_id, action FROM dj_decision WHERE region=?", (region,))
    return {r["decision_id"]: r["action"] for r in rows}, \
        decisionjournal.decision_conflicts(conn, region)


def _gear_items(conn) -> set:
    return {int(k) for k, v in ci.item_classes(conn).items() if v in acc.GEAR_CLASSES}


def _liquidity(conn, region: str) -> dict:
    rows = {}
    for scope, item, sfx, n, units in conn.execute(
            "SELECT scope, item_id, COALESCE(suffix, ''), auctions_with_sale, sold_units FROM"
            " item_kpis WHERE region=?", (region,)):
        rows[f"{scope}|{item}|{sfx}"] = {"auctions_with_sale": n, "sold_units": units}
    cohorts, _bounds = ci.liquidity_cohorts({"kpis": rows})
    return cohorts


def _post_extra(conn, region: str) -> dict:
    out = {}
    for c, at, item, q, unit, idn, lowest, mode, commodity in conn.execute(
            "SELECT character, posted_at, item_id, quantity, unit_price, ident, lowest,"
            " price_mode, commodity FROM my_posts WHERE region=?", (region,)):
        out[oc.post_key(c, at, item, q, unit, idn)] = (lowest, mode, commodity)
    return out


def build_dataset(conn, region: str, cutoff: int, horizon_h: int = HORIZON_H,
                  api: bool = True) -> list[dict]:
    """One row per own post up to the cutoff (the whole eligible universe),
    from one reconciliation at the common cutoff (accounting.Book), sorted
    by post key."""
    book = acc.Book(conn, region, cutoff)
    links = oc.api_links(conn, region, book.posts) if api else {}
    actions, conflicts = _journal(conn, region)
    gear = _gear_items(conn)
    liquidity = _liquidity(conn, region)
    extra = _post_extra(conn, region)
    api_rows = {}
    ids = sorted({v[1] for v in links.values() if v[0] == "unique"})
    for i in range(0, len(ids), 500):
        for r in pitbacktest._rows(
                conn, "SELECT auction_id, outcome, COALESCE(cancel_signal, '') FROM auctions"
                " WHERE region=? AND auction_id IN (%s)" % ",".join("?" * len(ids[i:i + 500])),
                (region, *ids[i:i + 500])):
            api_rows[r[0]] = (r[1], r[2])
    rows = []
    for p in sorted(book.posts, key=lambda p: p.key):
        o = book.outcome(p, horizon_h)
        kind = outcome_kind(o, p.quantity)
        grade = grade_of(o)
        lowest, mode, commodity = extra.get(p.key, (None, None, None))
        cls, aid, _out, _c = links.get(p.key, ("not_run", None, None, ()))
        api_outcome, signal = api_rows.get(aid, (None, None)) if aid else (None, None)
        action = actions.get(p.decision_id) if p.decision_id else None
        conflict = conflicts.get(p.decision_id) if p.decision_id else None
        full = grade in ("confirmed_identity", "unique_mail")
        rows.append({
            "post_key": p.key, "character": p.character, "realm": p.realm or "",
            "market": p.market or "", "item_id": p.item_id, "suffix": p.suffix or "",
            "gear": int(bool(p.suffix) or p.item_id in gear),
            "commodity": commodity, "liquidity": liquidity.get(
                f"{p.market}|{p.item_id}|{p.suffix or ''}", "not_in_statistics"),
            "posted_at": p.posted_at, "day": p.posted_at // 86400,
            "duration_h": p.duration_h, "quantity": p.quantity, "unit_price": p.unit_price,
            "lowest": lowest, "price_mode": mode, "deposit": p.deposit,
            "kind": kind, "grade": grade, "mail_evidence": o["evidence"],
            "sold_qty": o["sold_qty"], "expired_qty": o["expired_qty"],
            "cancelled_qty": o["cancelled_qty"], "pending_qty": o["pending_qty"],
            "unresolved_qty": o["unresolved_qty"], "full_observation": int(full),
            "sold_all": (1 if kind == "full_sale" else 0 if kind in (
                "full_expiry", "cancellation", "partial_expiry") else None) if full else None,
            "gross": o["gross"], "cut": o["cut"], "deposit_basis": o["deposit_basis"],
            "api_grade": API_GRADES.get(cls, cls), "api_auction_id": aid,
            "api_outcome": api_outcome,
            "api_label": ci._label(api_outcome, signal) if api_outcome else None,
            "api_cancel_signal": signal, "decision_id": p.decision_id,
            "journal_action": action,
            "journal_validation": ("operationally_unvalidated" if action in oc.UNVALIDATED
                                   else "journal" if action else None),
            "journal_conflict": conflict, "clean": int(conflict is None),
            "evidence_available_at": o["evidence_available_at"]})
    return rows


def decisions_without_posts(conn, region: str, cutoff: int) -> dict:
    """Journal decisions that are not posts (VENDOR, DISENCHANT, WAIT, NONE,
    UNRESOLVED) by action, validation and conflict: what PR 6 / PR 8
    recorded and what stays operationally unvalidated."""
    _actions, conflicts = _journal(conn, region)
    out: dict = defaultdict(lambda: defaultdict(int))
    for r in acc._rows(conn, "SELECT decision_id, action, exec_status FROM dj_decision WHERE"
                       " region=? AND at <= ?", (region, cutoff)):
        d = out[r["action"]]
        d["decisions"] += 1
        d[f"exec_{r['exec_status'] or 'none'}"] += 1
        if r["decision_id"] in conflicts:
            d["conflicted"] += 1
        if r["action"] in oc.UNVALIDATED:
            d["operationally_unvalidated"] += 1
    return {k: dict(sorted(v.items())) for k, v in sorted(out.items())}


def dataset_csv(rows: list[dict]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=COLUMNS, lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({k: ("" if r[k] is None else r[k]) for k in COLUMNS})
    return buf.getvalue()


def content_sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


# -- statistics helpers -------------------------------------------------------------------------
def wilson(k: int, n: int) -> list | None:
    if not n:
        return None
    p = k / n
    d = 1 + Z_A ** 2 / n
    c = (p + Z_A ** 2 / (2 * n)) / d
    h = Z_A * math.sqrt(p * (1 - p) / n + Z_A ** 2 / (4 * n * n)) / d
    return [round(c - h, 4), round(c + h, 4)]


def icc(groups: dict) -> float | None:
    """One-way ANOVA intraclass correlation of a 0/1 outcome by cluster;
    None when it cannot be estimated (fewer than two clusters with a size
    above one). Negative estimates are reported as 0."""
    gs = [v for v in groups.values() if v]
    n = sum(len(v) for v in gs)
    k = len(gs)
    if k < 2 or n <= k:
        return None
    mean = sum(sum(v) for v in gs) / n
    ssb = sum(len(v) * (sum(v) / len(v) - mean) ** 2 for v in gs)
    ssw = sum(sum((x - sum(v) / len(v)) ** 2 for x in v) for v in gs)
    msb, msw = ssb / (k - 1), ssw / (n - k)
    m0 = (n - sum(len(v) ** 2 for v in gs) / n) / (k - 1)
    den = msb + (m0 - 1) * msw
    return max(0.0, (msb - msw) / den) if den > 0 else None


def deff(sizes: list[int], rho: float | None) -> float:
    """Design effect 1 + (m - 1) rho with m the mean cluster size."""
    if not sizes or rho is None:
        return 1.0
    m = sum(sizes) / len(sizes)
    return 1 + (m - 1) * rho


def mde_proportion(p: float | None, n: float, design: float = 1.0, groups: int = 1) -> \
        float | None:
    """Minimum detectable difference (two-sided 5 %, power 80 %) of a
    proportion p estimated on n units: against a fixed reference (groups 1)
    or between two independent groups of n each (groups 2)."""
    if not n or p is None:
        return None
    var = p * (1 - p) * design * (2 if groups == 2 else 1)
    return round((Z_A + Z_B) * math.sqrt(var / n), 4)


def n_for(p: float, delta: float, design: float = 1.0, groups: int = 1) -> int | None:
    if not delta or p is None:
        return None
    var = p * (1 - p) * design * (2 if groups == 2 else 1)
    return math.ceil((Z_A + Z_B) ** 2 * var / delta ** 2)


def smd(a: list[float], b: list[float]) -> float | None:
    """Standardized mean difference of subset a against universe b."""
    a = [x for x in a if x is not None]
    b = [x for x in b if x is not None]
    if len(a) < 2 or len(b) < 2:
        return None
    ma, mb = sum(a) / len(a), sum(b) / len(b)
    va = sum((x - ma) ** 2 for x in a) / (len(a) - 1)
    vb = sum((x - mb) ** 2 for x in b) / (len(b) - 1)
    s = math.sqrt((va + vb) / 2)
    return round((ma - mb) / s, 3) if s else 0.0


# -- the evidence quality and selection-bias report ------------------------------------------
def _covariates(r: dict) -> dict:
    return {"gear": r["gear"], "duration_24h": int(r["duration_h"] == 24),
            "duration_2h": int(r["duration_h"] == 2),
            "log10_unit_price": math.log10(r["unit_price"]) if r["unit_price"] else None,
            "quantity": r["quantity"],
            "price_vs_lowest": (r["unit_price"] / r["lowest"]) if r["lowest"] else None,
            "high_liquidity": int(r["liquidity"] in ("q3", "q4")),
            "app_or_smart_price": int(r["price_mode"] in ("app", "smart"))}


SUBSETS = (
    ("full_observation", lambda r: r["full_observation"] == 1),
    ("full_observation_clean", lambda r: r["full_observation"] == 1 and r["clean"] == 1),
    ("api_heuristic_unique", lambda r: r["api_grade"] == "heuristic_unique"),
    ("binary_api_validation_sample", lambda r: r["api_grade"] == "heuristic_unique"
     and r["sold_all"] is not None and r["clean"] == 1),
    ("journal_linked", lambda r: r["decision_id"] is not None),
)


def evidence_quality(rows: list[dict]) -> dict:
    by_grade: dict = defaultdict(lambda: {"posts": 0, "units": 0})
    by_kind: dict = defaultdict(int)
    cross: dict = defaultdict(int)
    for r in rows:
        by_grade[r["grade"]]["posts"] += 1
        by_grade[r["grade"]]["units"] += r["quantity"]
        by_kind[r["kind"]] += 1
        cross[f"{r['grade']}|{r['api_grade']}"] += 1
    universe = [_covariates(r) for r in rows]
    names = list(universe[0]) if universe else []
    selection = {}
    for name, keep in SUBSETS:
        sub = [r for r in rows if keep(r)]
        cov = [_covariates(r) for r in sub]
        sold = [r["sold_all"] for r in sub if r["sold_all"] is not None]
        selection[name] = {
            "posts": len(sub), "share_of_universe": round(len(sub) / len(rows), 4)
            if rows else None,
            "items": len({(r["item_id"], r["suffix"]) for r in sub}),
            "days": len({r["day"] for r in sub}),
            "sell_through_full_observations": round(sum(sold) / len(sold), 4) if sold else None,
            "sell_through_interval": wilson(sum(sold), len(sold)),
            "smd_vs_universe": {n: smd([c[n] for c in cov], [u[n] for u in universe])
                                for n in names},
            "means": {n: _mean([c[n] for c in cov]) for n in names}}
    segments = {}
    for name, keep in (("commodity", lambda r: not r["gear"]), ("gear", lambda r: r["gear"])):
        seg = [r for r in rows if keep(r)]
        binary = [r["sold_all"] for r in seg if r["sold_all"] is not None and r["clean"]]
        api = [r for r in seg if r["api_grade"] == "heuristic_unique"]
        segments[name] = {
            "posts": len(seg), "full_observations": len(binary),
            "sell_through": round(sum(binary) / len(binary), 4) if binary else None,
            "sell_through_interval": wilson(sum(binary), len(binary)),
            "api_heuristic_unique": len(api),
            "api_unique_share": round(len(api) / len(seg), 4) if seg else None,
            "api_label_by_identity_level": api_label_dependence(seg)[
                "L2_full_observation_clean"]}
    resolved = [r for r in rows if r["kind"] not in ("censored", "unresolved")]
    sold_units = sum(r["sold_qty"] for r in rows)
    unres = sum(r["unresolved_qty"] for r in rows)
    failed = sum(r["expired_qty"] + r["cancelled_qty"] for r in rows)
    return {
        "universe": {"posts": len(rows), "units": sum(r["quantity"] for r in rows),
                     "items": len({(r["item_id"], r["suffix"]) for r in rows}),
                     "days": len({r["day"] for r in rows}),
                     "means": {n: _mean([u[n] for u in universe]) for n in names}},
        "by_grade": {g: dict(by_grade[g]) for g in GRADES if g in by_grade},
        "by_kind": {k: by_kind[k] for k in KINDS if k in by_kind},
        "grade_by_api_grade": dict(sorted(cross.items())),
        "conflicted_posts": sum(1 for r in rows if not r["clean"]),
        "posts_resolved": len(resolved),
        "selection": selection,
        "segments": segments,
        "unit_sell_through_bounds": {
            "resolved_units": round(sold_units / (sold_units + failed), 4)
            if sold_units + failed else None,
            "if_unresolved_unsold": round(sold_units / (sold_units + failed + unres), 4)
            if sold_units + failed + unres else None,
            "if_unresolved_sold": round((sold_units + unres) / (sold_units + failed + unres), 4)
            if sold_units + failed + unres else None},
        "smd_note": "standardized mean difference of the subset against the whole post"
                    " universe; |smd| > 0.1 is a noticeable imbalance, > 0.25 a large one"}


def _mean(values) -> float | None:
    v = [x for x in values if x is not None]
    return round(sum(v) / len(v), 4) if v else None


def api_label_dependence(rows: list[dict]) -> dict:
    """How the API label's measured agreement with your own outcomes moves
    with the identity required (review hypothesis: the 125 negatives shrink
    under stricter identity). Each level is a subset of the one before."""
    levels = (
        ("L0_api_unique_any_mail_evidence", lambda r: r["api_grade"] == "heuristic_unique"
         and r["mail_evidence"] in ("exact", "unique")),
        ("L1_full_observation", lambda r: r["api_grade"] == "heuristic_unique"
         and r["sold_all"] is not None),
        ("L2_full_observation_clean", lambda r: r["api_grade"] == "heuristic_unique"
         and r["sold_all"] is not None and r["clean"] == 1),
        ("L3_confirmed_identity", lambda r: r["api_grade"] == "heuristic_unique"
         and r["grade"] == "confirmed_identity"),
    )
    out: dict = {}
    for name, keep in levels:
        sub = [r for r in rows if keep(r)]
        neg = [r for r in sub if r["sold_qty"] == 0 and r["sold_all"] == 0]
        pos = [r for r in sub if r["sold_all"] == 1]
        decided_neg = [r for r in neg if r["api_label"] in ("sold", "expired", "cancelled")]
        decided_pos = [r for r in pos if r["api_label"] in ("sold", "expired", "cancelled")]
        false_sales = sum(1 for r in decided_neg if r["api_label"] == "sold")
        missed = sum(1 for r in decided_pos if r["api_label"] != "sold")
        out[name] = {
            "posts": len(sub), "negatives": len(neg), "negatives_api_decided": len(decided_neg),
            "negatives_api_unknown_or_open": len(neg) - len(decided_neg),
            "api_false_sales": false_sales,
            "api_false_sale_rate": round(false_sales / len(decided_neg), 4)
            if decided_neg else None,
            "api_false_sale_interval": wilson(false_sales, len(decided_neg)),
            "positives": len(pos), "positives_api_decided": len(decided_pos),
            "api_missed_sales": missed,
            "api_missed_sale_interval": wilson(missed, len(decided_pos))}
    full = [r for r in rows if r["api_grade"] == "heuristic_unique" and r["sold_all"] is not None
            and r["clean"] == 1 and r["api_outcome"] == "sold"]
    flagged = [r for r in full if r["api_cancel_signal"] in ("relist", "undercut")]
    out["cancel_signal_check"] = {
        "api_sold_on_full_observations": len(full),
        "flagged_relist_or_undercut": len(flagged),
        "flagged_on_own_full_sales": sum(1 for r in flagged if r["sold_all"] == 1),
        "flagged_on_own_full_non_sales": sum(1 for r in flagged if r["sold_all"] == 0),
        "unflagged_on_own_full_non_sales": sum(
            1 for r in full if r["sold_all"] == 0 and r not in flagged),
        "note": "the API classifier's cancellation signal (a 'sold' ending re-labelled"
                " cancelled when the seller relisted or undercut) against your own outcome;"
                " the classifier is not changed"}
    return out


# -- the feasibility matrix ---------------------------------------------------------------------
def _icc_by(rows, key, value) -> tuple[float | None, list[int]]:
    groups: dict = defaultdict(list)
    for r in rows:
        v = value(r)
        if v is not None:
            groups[key(r)].append(v)
    return icc(groups), [len(v) for v in groups.values()]


def feasibility(rows: list[dict], dep: dict, decisions: dict, weeks: float) -> dict:
    """The six corrections of 04 §8.1 and the economic step: what can be
    evaluated now, with which sample, and the minimum detectable effect.
    Every assumed effect is labelled; nothing is forced when the sample is
    too small."""
    full = [r for r in rows if r["sold_all"] is not None and r["clean"]]
    sold_rate = sum(r["sold_all"] for r in full) / len(full) if full else None
    rho_item, sizes_item = _icc_by(full, lambda r: (r["item_id"], r["suffix"]),
                                   lambda r: r["sold_all"])
    rho_day, sizes_day = _icc_by(full, lambda r: r["day"], lambda r: r["sold_all"])
    d_item = deff(sizes_item, rho_item)
    d_day = deff(sizes_day, rho_day)
    design = max(d_item, d_day)
    per_week = len(full) / weeks if weeks else None
    l2 = dep["L2_full_observation_clean"]
    neg_n = l2["negatives_api_decided"]
    pos_n = l2["positives_api_decided"]
    fs_rate = l2["api_false_sale_rate"]
    journal_posts = sum(1 for r in full if r["decision_id"])

    def weeks_for(n_needed):
        if n_needed is None or not per_week:
            return None
        return round(max(0.0, n_needed - len(full)) / per_week, 1)

    gear_full = [r for r in full if r["gear"]]
    comm_full = [r for r in full if not r["gear"]]
    n_mde_diff = n_for(sold_rate or 0.5, 0.10, design, groups=2)
    return {
        "clustering": {
            "full_observations": len(full), "sell_rate": round(sold_rate, 4) if sold_rate
            is not None else None,
            "icc_item": round(rho_item, 4) if rho_item is not None else None,
            "icc_day": round(rho_day, 4) if rho_day is not None else None,
            "deff_item": round(d_item, 3), "deff_day": round(d_day, 3),
            "design_effect_used": round(design, 3),
            "items": len(sizes_item), "days": len(sizes_day),
            "full_observations_per_week": round(per_week, 1) if per_week else None,
            "gear_full_observations": len(gear_full),
            "commodity_full_observations": len(comm_full),
            "note": "the larger of the item and day design effects (no two-way estimate with"
                    " this few clusters)"},
        "corrections": [
            {"step": "10B", "correction": "A2-01 reappearing auctions and phantom sales",
             "kind": "deterministic correctness, then empirical label effect",
             "verifiable_now": "yes, mechanically: re-opened auctions, units capped, no double"
                               " end (PR 7B counted 29,751 re-opened rows on this backup)",
             "empirical_metric": "API false-sale rate among own full negatives",
             "sample": neg_n, "baseline_rate": fs_rate,
             "precision_now": wilson(l2["api_false_sales"], neg_n),
             "mde_vs_fixed_reference": mde_proportion(fs_rate if fs_rate else 0.05, neg_n),
             "verdict": "deterministic part evaluable now; its effect on label accuracy is"
                        " not detectable with this sample (the baseline false-sale rate is"
                        " itself within a wide interval)"},
            {"step": "10C", "correction": "duplicates and truth-set reconciliation",
             "kind": "deterministic correctness",
             "verifiable_now": "yes: conservation (every mail unit once), one pairing, legacy"
                               " differences listed with a reason (PR 9); migration of old"
                               " consumers checked by equality on frozen inputs",
             "empirical_metric": None, "sample": len(rows),
             "verdict": "evaluable now without a statistical sample"},
            {"step": "10D", "correction": "own-calibration selection bias (A3-06, A3-37)",
             "kind": "empirical", "empirical_metric":
                 "own sell rate on the full sample vs the API-linked subset",
             "sample": len(full), "baseline_rate": round(sold_rate, 4)
             if sold_rate is not None else None,
             "mde_two_groups": mde_proportion(sold_rate, len(full) / 2, design, groups=2),
             "n_per_group_for_10_points": n_mde_diff,
             "weeks_for_10_points": weeks_for(2 * n_mde_diff if n_mde_diff else None),
             "verdict": "measurable as a bias estimate (subset vs universe) now; a 10-point"
                        " correction effect needs the sample shown"},
            {"step": "10E", "correction": "sale, cancellation and expiry labels",
             "kind": "empirical", "empirical_metric":
                 "API label accuracy against own full outcomes (heuristic-unique links)",
             "sample": {"negatives": neg_n, "positives": pos_n},
             "precision_now": {"false_sale": wilson(l2["api_false_sales"], neg_n),
                               "missed_sale": wilson(l2["api_missed_sales"], pos_n)},
             "verdict": "the unknown label (no API ending) dominates: most own negatives have"
                        " no decided API label; re-weighting unknown endings is not"
                        " identifiable from this sample"},
            {"step": "10F", "correction": "global demand correction factors (sale check)",
             "kind": "empirical", "empirical_metric": "true sales / counted sales on own"
                                                      " heuristic-unique links",
             "sample": pos_n + neg_n,
             "verdict": "depends on 10B-10E; not evaluable before them (the factor's"
                        " meaning changes with each)"},
            {"step": "10G", "correction": "probability recalibration",
             "kind": "empirical", "empirical_metric": "Brier / ECE of the chance shown at"
                                                      " the decision, censoring-aware",
             "sample": journal_posts,
             "verdict": "not evaluable: too few journal decisions with a shown chance and a"
                        " full outcome; collect prospectively (shadow, no action)"},
            {"step": "10H", "correction": "Champion-Challenger economic experiments",
             "kind": "economic", "empirical_metric": "net gold per eligible opportunity"
                                                     " vs the Champion (INGPAH not computable)",
             "sample": len(full),
             "verdict": "not evaluable: 04 §4.3 sizes (hundreds to thousands per arm) against"
                        f" about {round(per_week) if per_week else '?'} full observations a"
                        " week; shadow mode and replay only"},
        ],
        "journal": decisions,
        "assumptions": {"alpha": 0.05, "power": 0.8,
                        "reference_effect_sell_rate": "10 points, an assumption to be set by"
                                                      " the user (04 §4.3: a business choice)"}}


# -- the frozen baseline --------------------------------------------------------------------------
def production_baseline(conn, region: str, rows: list[dict], window_days: int, now: int) -> dict:
    """The stored statistics and Data.lua entries (the production behaviour)
    for the items you posted, plus a hash of every stored statistic."""
    kpis = ci.kpi_rows(conn, region)
    export = ci.exported(kpis)
    universe = {f"{r['market']}|{r['item_id']}|{r['suffix']}" for r in rows if r["market"]}
    fields = ("sell_prob_8h", "sell_prob_24h", "p25", "p50", "p75", "p90", "velocity_per_hour",
              "demand_24h_p50", "ended_auctions", "auctions_with_sale", "sold_units",
              "rec_price", "rec_prob_8h", "rec_prob_24h", "price_8h_80", "grade")
    items = {k: {f: kpis[k].get(f) for f in fields} for k in sorted(universe) if k in kpis}
    labels = ci.label_mix(conn, region, now, window_days)
    mix: dict = defaultdict(int)
    for item in {k.split("|")[1] for k in universe}:
        for label, n in labels.get(item, {}).items():
            if label != "sold_units":
                mix[label] += n
    return {
        "kind": "production (stored statistics and exported Data.lua entries)",
        "statistics_rows": len(kpis),
        "statistics_sha256": content_sha256(pitbacktest.canonical(kpis)),
        "exported_rows": len(export),
        "exported_sha256": content_sha256(pitbacktest.canonical(export)),
        "universe_rows": len(universe), "universe_rows_in_statistics": len(items),
        "universe_exported": {k: export[k] for k in sorted(universe) if k in export},
        "universe_statistics": items,
        "universe_api_label_mix": dict(sorted(mix.items())),
        "label_window_days": window_days}


def champion_baseline(pit: dict | None, pit_sha: str | None) -> dict:
    out = {"kind": "predefined Champion policy (04 §4.6): cheapest other auction minus the"
                   " minimum valid decrement, replayed point in time by PR 7A; not production",
           "decrement_copper": pitbacktest.DECREMENT}
    if pit is None:
        out["replay"] = "not given (--pit-report)"
        return out
    res = pit.get("results") or {}
    header = pit.get("header") or {}
    strict = (res.get("modes") or {}).get("strict") or {}
    out["replay"] = {"report_sha256": pit_sha, "results_sha256": pit.get("results_sha256"),
                     "now": header.get("now"), "days": header.get("days"),
                     "source": header.get("source"), "code": header.get("code"),
                     "strict_S0": ((strict.get("scenarios") or {}).get("S0") or {}).get(
                         "summary"),
                     "opportunities": res.get("opportunities")}
    return out


def _load(path: str | None) -> tuple[dict | None, str | None]:
    if not path:
        return None, None
    raw = Path(path).read_bytes()
    return json.loads(raw), hashlib.sha256(raw).hexdigest()


# -- the run --------------------------------------------------------------------------------------
def run(folder: Path, stamp: str, work: Path, out: Path, horizon_h: int = HORIZON_H,
        pit_report: str | None = None, impact_report: str | None = None,
        keep_copy: bool = False, settings: dict | None = None) -> dict:
    """settings: the statistics run's settings when the backup does not
    record them (default: those PR 7B was given, from --impact-report)."""
    folder, work, out = Path(folder), Path(work), Path(out)
    source = "kpi_snapshot_runs"
    if settings is not None:
        source = "given"
    elif impact_report:
        given = (_load(impact_report)[0] or {}).get("header", {}).get("settings")
        if given:
            settings, source = given, "pr7b_report_header"
    for a, b in ((folder, work), (folder, out)):
        if ci._overlap(a, b):
            raise BaselineError(f"{b} may not overlap the backup folder")
    if out.exists() and any(out.iterdir()):
        raise BaselineError(f"{out} is not empty: never written over")
    files = ci.source_files(folder, stamp)
    work.mkdir(parents=True, exist_ok=True)
    copy = work / f"validation-{stamp}"
    if copy.exists():
        raise BaselineError(f"{copy} exists: remove it first")
    copy.mkdir()
    (copy / ci.COPY_MARKER).write_text("validationbaseline\n")
    try:
        history = ci.make_copy(folder, stamp, copy, files)
        ci.migrate_copy(history)
        conn = ci.connect_copy(history)
        try:
            result = compute(conn, REGION, horizon_h, files, stamp, pit_report, impact_report,
                             settings)
            result["manifest"]["statistics_run"]["settings_source"] = source
        finally:
            conn.close()
    finally:
        if not keep_copy:
            shutil.rmtree(copy, ignore_errors=True)
    out.mkdir(parents=True, exist_ok=True)
    (out / "validation_dataset.csv").write_text(result.pop("_csv"), encoding="utf-8")
    for name in ("manifest", "baseline", "evidence_quality", "feasibility"):
        (out / f"{name}.json").write_text(json.dumps(result[name], indent=1, sort_keys=True,
                                                     default=str), encoding="utf-8")
    return result


def compute(conn, region: str, horizon_h: int, files: dict, stamp: str,
            pit_report: str | None = None, impact_report: str | None = None,
            settings: dict | None = None) -> dict:
    """Everything, on an open copy. The evaluation cutoff is the time of the
    stored statistics (their run's clock): production behaviour and evidence
    share one cutoff."""
    stored = ci.stored_run(conn, region, settings)
    cutoff = stored["now"]
    rows = build_dataset(conn, region, cutoff, horizon_h)
    text = dataset_csv(rows)
    posts, mails = oc.load(conn, region)
    days = (max(r["posted_at"] for r in rows) - min(r["posted_at"] for r in rows)) / 86400 \
        if rows else 0
    decisions = decisions_without_posts(conn, region, cutoff)
    quality = evidence_quality(rows)
    dep = api_label_dependence(rows)
    quality["api_label_by_identity_level"] = dep
    pit, pit_sha = _load(pit_report)
    impact, impact_sha = _load(impact_report)
    settings = stored["settings"] or {}
    window = int(settings.get("window_days") or 14)
    available = [r["evidence_available_at"] for r in rows if r["evidence_available_at"]]
    manifest = {
        "dataset_version": DATASET_VERSION, "region": region, "backup_stamp": stamp,
        "backup_files": files, "schema_after_migration": ci.schema_of(conn),
        "inputs": {"posts_mails_journal": oc.inputs_hash(posts, mails,
                                                         oc.journal_hash(conn, region)),
                   "journal_hash": oc.journal_hash(conn, region),
                   "posts": len(posts), "mails": len(mails)},
        "code": {**pitbacktest.code_version(), "package_sha256": ci.code_hash()},
        "pairing_parameters": oc.PARAMS, "accounting_policy": oc.POLICY_VERSION,
        "statistics_run": {k: stored[k] for k in ("now", "run_id", "basis", "settings_hash")},
        "evaluation_cutoff": cutoff, "outcome_horizon_h": horizon_h,
        "evidence_vintage": {"newest_import_used": max(available) if available else None,
                             "reconstruction": oc.RECONSTRUCTION},
        "universe": {"posts": len(rows), "markets": sorted({r["market"] for r in rows}),
                     "items": len({(r["item_id"], r["suffix"]) for r in rows}),
                     "first_post": min((r["posted_at"] for r in rows), default=None),
                     "last_post": max((r["posted_at"] for r in rows), default=None)},
        "dataset_sha256": content_sha256(text), "columns": list(COLUMNS),
        "grades": list(GRADES), "kinds": list(KINDS)}
    baseline = {
        "production": production_baseline(conn, region, rows, window, cutoff),
        "champion": champion_baseline(pit, pit_sha),
        "correction_impact_7b": {"report_sha256": impact_sha,
                                 "header": (impact or {}).get("header")} if impact else
        {"status": "not given (--impact-report)"},
        "labels_and_grades": {"by_kind": quality["by_kind"], "by_grade": quality["by_grade"]},
        "sample_sizes": {"posts": len(rows), "full_observations": sum(
            r["full_observation"] for r in rows), "clean_full_observations": sum(
            1 for r in rows if r["full_observation"] and r["clean"]),
            "excluded": {"censored": quality["by_grade"].get("censored", {}).get("posts", 0),
                         "unresolved": quality["by_grade"].get("unresolved", {}).get("posts", 0),
                         "ambiguous": quality["by_grade"].get("ambiguous", {}).get("posts", 0),
                         "conflicted": quality["conflicted_posts"]}},
        "note": "production behaviour and the Champion policy are different things, kept"
                " apart; nothing is activated"}
    return {"manifest": manifest, "baseline": baseline, "evidence_quality": quality,
            "feasibility": feasibility(rows, dep, decisions, days / 7 if days else 0),
            "_csv": text}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("backups")
    ap.add_argument("stamp")
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--horizon", type=int, default=HORIZON_H)
    ap.add_argument("--pit-report")
    ap.add_argument("--impact-report")
    ap.add_argument("--settings", help="a JSON file of the statistics settings (when the"
                                       " backup does not record them)")
    args = ap.parse_args(argv)
    try:
        settings = (json.loads(Path(args.settings).read_text(encoding="utf-8"))
                    if args.settings else None)
        res = run(Path(args.backups), args.stamp, Path(args.work), Path(args.out), args.horizon,
                  args.pit_report, args.impact_report, settings=settings)
    except (BaselineError, ci.ImpactError, sqlite3.Error) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({"dataset_sha256": res["manifest"]["dataset_sha256"],
                      "posts": res["manifest"]["universe"]["posts"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
