"""PR 10A: experimental readiness and the validation baseline (docs/audit/20).

An offline tool (Phase 0). From one backup it builds, in a throw-away copy:

* a versioned **validation dataset**: one row per own post up to the event
  cutoff, with separate axes that are never merged: mail-to-post identity,
  post-to-API identity, outcome completeness and outcome class, conflict and
  operational validation status (review P0-50);
* a **manifest** binding the dataset to its inputs (SHA-256 of every byte of
  the backup files, input hashes of posts, mails and journal, the code, the
  pairing and accounting parameters, the full effective statistics settings,
  the five times below and the dataset's own hash);
* the **frozen baseline**: the production behaviour (stored statistics and
  the Data.lua entries that today's export code projects from them, not the
  bytes the addon loaded) kept apart from the limited PR 7A price replay,
  which is not the full economic Champion; external PR 7A / 7B reports are
  bound only when compatible, else kept as historical references (P0-51);
* the **evidence quality and selection-bias report** and the answers to the
  review's descriptive questions;
* **experiment-specific eligibility and readiness** (10G forecast
  observations, 10H opportunity coverage) computed from the data, separate
  from sample sizes (P0-52), and the feasibility matrix with exact and
  cluster-aware planning estimates (P1-53).

Times (review P0-49), kept apart and all recorded:

* statistics computation time: the stored run's clock (``item_kpis``);
  the PR 7B preflight refuses a production baseline when the backup holds
  data after it or statistics of mixed vintages;
* decision time: each post's ``posted_at`` (a journal decision's ``at``);
* outcome event cutoff: only posts made and mails received by then;
* evidence availability: only evidence imported by then;
* retrospective evidence vintage: what the backup holds (the newest import
  used, and the API auctions in their FINAL state at the backup). An API
  ending after the event cutoff is reported open at the cutoff, never as a
  label known then; the API's labels themselves are retrospective.

Identity: a post-to-API link is (region, house id, auction id), never an
auction id alone. ``confirmed`` post-to-API identity needs evidence that does
not exist today (``API_IDENTITY_CONFIRMED``): that subset stays empty.

Status: exploratory. This backup has already been examined; confirmatory
tests need a prospective sample after a freeze date (docs/audit/20 §6).

Nothing here changes a price, a setting, a statistic or anything in game, and
no correction is applied.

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
import random
import shutil
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

from . import accounting as acc
from . import correctionimpact as ci
from . import outcomes as oc
from . import pitbacktest

DATASET_VERSION = 2
REGION = "eu"
HORIZON_H = 168            # the final outcome: every listing (<= 24 h + slack) has ended
API_IDENTITY_CONFIRMED = False   # no evidence joins a post to an API auction for certain
ANALYSIS_STATUS = ("exploratory: this backup has already been examined; confirmatory tests"
                   " use a prospective sample collected after the protocol freeze")
HOLDOUT_KEY = "pr10a-holdout-20261214"   # frozen item split (docs/audit/20 §6)
HOLDOUT_SHARE = 5                        # 1 item in 5 is holdout
MIN_CLUSTERS = 20          # fewer clusters: no cluster bootstrap, the limitation is stated
BOOTSTRAP = 2000
SEED = 20261214
KINDS = ("full_sale", "partial_sale", "full_expiry", "residual_expiry", "partial_expiry",
         "cancellation", "mixed", "censored", "unresolved")
API_IDENTITY = {"unique": "heuristic_unique", "ambiguous": "ambiguous", "none": "none",
                "no_house": "no_house"}
COLUMNS = ("post_key", "character", "realm", "market", "item_id", "suffix", "gear", "commodity",
           "liquidity", "holdout", "posted_at", "day", "duration_h", "quantity", "unit_price",
           "lowest", "price_mode", "deposit",
           "mail_identity", "api_identity", "completeness", "outcome_class", "kind",
           "status", "validation",
           "sold_qty", "expired_qty", "cancelled_qty", "pending_qty", "unresolved_qty",
           "full_observation", "sold_all", "gross", "cut", "deposit_basis",
           "api_region", "api_house_id", "api_auction_id", "api_ended_at", "api_last_seen",
           "api_state_at_cutoff", "api_outcome", "api_label", "api_cancel_signal",
           "decision_id", "journal_action", "journal_conflict", "clean",
           "evidence_available_at")
Z_A = 1.959964            # two-sided 5 %
Z_B = 0.841621            # power 80 %
# 10H readiness: the share of each component an economic comparison needs (docs/audit/20 §5)
READINESS = {"opportunity_identity": 0.95, "champion_candidate": 0.95,
             "challenger_candidate": 0.95, "economic_outcome": 0.80, "acquisition_cost": 0.80,
             "activity_time": 0.80, "operationally_validated": 1.0}
PLANNING_EFFECT = 0.10    # reference planning effect (an assumption the user sets, 04 §4.3)


class BaselineError(Exception):
    """A backup, work folder, report or output the tool refuses to use."""


# -- times ---------------------------------------------------------------------------------------
def times_of(stats_now: int, event_cutoff: int | None = None,
             available_by: int | None = None) -> dict:
    """The five times (review P0-49). Defaults: the event cutoff and the
    availability are the statistics time, so the production behaviour and
    the evidence describe one moment."""
    cut = stats_now if event_cutoff is None else event_cutoff
    return {"statistics_computed_at": stats_now,
            "decision_time": "per row: the post's posted_at (journal: the decision's at)",
            "outcome_event_cutoff": cut,
            "evidence_available_by": cut if available_by is None else available_by,
            "retrospective_vintage": "posts and mails as imported by the availability time;"
                                     " API auctions in their final state at the backup (an"
                                     " ending after the event cutoff is open at the cutoff)"}


def temporal_checks(conn, region: str, times: dict) -> dict:
    """The PR 7B preflight (no input row after the statistics time, one
    statistical vintage) and what the backup holds after the cutoffs. A
    failed preflight refuses the production baseline, never silently
    filters it."""
    out: dict = {}
    try:
        out["preflight"] = {"status": "ok", **ci.preflight(conn, region,
                                                           times["statistics_computed_at"])}
    except ci.ImpactError as exc:
        out["preflight"] = {"status": "refused", "reason": str(exc)}
    cut, avail = times["outcome_event_cutoff"], times["evidence_available_by"]
    later = {
        "posts_after_event_cutoff": "SELECT COUNT(*) FROM my_posts WHERE region=? AND"
                                    " posted_at > ?",
        "mails_after_event_cutoff": "SELECT COUNT(*) FROM my_auction_results WHERE region=?"
                                    " AND received_at > ?",
        "api_endings_after_event_cutoff": "SELECT COUNT(*) FROM auctions WHERE region=? AND"
                                          " ended_at > ?",
        "snapshots_after_event_cutoff": "SELECT COUNT(*) FROM snapshots WHERE region=? AND"
                                        " taken_at > ?"}
    for name, sql in later.items():
        rows = pitbacktest._rows(conn, sql, (region, cut))
        out[name] = int(rows[0][0] or 0) if rows else None
    for name, sql in (("posts_imported_after_availability", "SELECT COUNT(*) FROM my_posts"
                       " WHERE region=? AND imported_at > ?"),
                      ("mails_imported_after_availability", "SELECT COUNT(*) FROM"
                       " my_auction_results WHERE region=? AND imported_at > ?"),
                      ("journal_imported_after_availability", "SELECT COUNT(*) FROM dj_decision"
                       " WHERE region=? AND imported_at > ?")):
        rows = pitbacktest._rows(conn, sql, (region, avail))
        out[name] = int(rows[0][0] or 0) if rows else None
    out["production_baseline"] = "usable" if out["preflight"]["status"] == "ok" else "refused"
    return out


# -- the dataset ----------------------------------------------------------------------------------
def outcome_kind(o: dict, quantity: int) -> str:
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


def completeness_of(o: dict) -> str:
    if o["pending_qty"]:
        return "censored"
    if o["unresolved_qty"]:
        return "unresolved"
    return "complete"


def outcome_class(o: dict, quantity: int) -> str | None:
    """sold_all / none_sold / partial on complete outcomes only."""
    if o["pending_qty"] or o["unresolved_qty"]:
        return None
    if o["sold_qty"] == quantity:
        return "sold_all"
    return "none_sold" if o["sold_qty"] == 0 else "partial"


def mail_identity(o: dict) -> str:
    """exact / unique / ambiguous / unknown / pending (outcomes.post_outcome)."""
    return o["evidence"]


def holdout(item_id: int, suffix: str) -> int:
    """The frozen keyed item split: 1 when the item is in the holdout."""
    h = hashlib.sha256(f"{HOLDOUT_KEY}|{item_id}|{suffix or ''}".encode()).hexdigest()
    return int(int(h[:8], 16) % HOLDOUT_SHARE == 0)


def _journal(conn, region: str, available_by: int | None = None) -> tuple[dict, dict]:
    from . import decisionjournal
    sql = "SELECT decision_id, action FROM dj_decision WHERE region=?"
    args: tuple = (region,)
    if available_by is not None:
        sql += " AND imported_at <= ?"
        args = (region, available_by)
    rows = acc._rows(conn, sql, args)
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


def api_state(conn, region: str, ident: tuple | None, cutoff: int) -> dict:
    """The API auction of one full identity (region, house, auction), read
    by all three, with its state AT the event cutoff: an auction still listed
    or ended after the cutoff is 'open_at_cutoff' and has no label then. The
    label of an ended auction is the API's final (retrospective) one."""
    empty = {"api_region": None, "api_house_id": None, "api_auction_id": None,
             "api_ended_at": None, "api_last_seen": None, "api_state_at_cutoff": None,
             "api_outcome": None, "api_label": None, "api_cancel_signal": None}
    if ident is None:
        return empty
    house, aid = ident
    rows = pitbacktest._rows(conn, "SELECT outcome, COALESCE(cancel_signal, ''), ended_at,"
                             " last_seen FROM auctions WHERE region=? AND house_id=? AND"
                             " auction_id=?", (region, house, aid))
    if not rows:
        return {**empty, "api_region": region, "api_house_id": house, "api_auction_id": aid,
                "api_state_at_cutoff": "missing"}
    outcome, signal, ended, last = rows[0]
    out = {**empty, "api_region": region, "api_house_id": house, "api_auction_id": aid,
           "api_ended_at": ended, "api_last_seen": last}
    if ended is None or ended > cutoff:
        out["api_state_at_cutoff"] = "open_at_cutoff"
        return out
    out.update(api_state_at_cutoff="ended_retrospective_label", api_outcome=outcome,
               api_label=ci._label(outcome, signal), api_cancel_signal=signal)
    return out


def build_dataset(conn, region: str, times: dict | int, horizon_h: int = HORIZON_H,
                  api: bool = True) -> list[dict]:
    """One row per own post made by the event cutoff and imported by the
    availability time (the whole eligible universe), from one reconciliation
    (accounting.Book), sorted by post key. `times`: times_of(...) or an
    event cutoff (then also the availability time)."""
    if isinstance(times, int):
        times = times_of(times)
    cut, avail = times["outcome_event_cutoff"], times["evidence_available_by"]
    book = acc.Book(conn, region, cut, avail)
    links = oc.api_links(conn, region, book.posts) if api else {}
    actions, conflicts = _journal(conn, region, avail)
    gear = _gear_items(conn)
    liquidity = _liquidity(conn, region)
    extra = _post_extra(conn, region)
    rows = []
    for p in sorted(book.posts, key=lambda p: p.key):
        o = book.outcome(p, horizon_h)
        kind = outcome_kind(o, p.quantity)
        comp = completeness_of(o)
        cls = outcome_class(o, p.quantity)
        mid = mail_identity(o)
        lowest, mode, commodity = extra.get(p.key, (None, None, None))
        link, ident, _out, _c = links.get(p.key, ("not_run", None, None, ()))
        action = actions.get(p.decision_id) if p.decision_id else None
        conflict = conflicts.get(p.decision_id) if p.decision_id and action else None
        full = mid in ("exact", "unique") and comp == "complete"
        rows.append({
            "post_key": p.key, "character": p.character, "realm": p.realm or "",
            "market": p.market or "", "item_id": p.item_id, "suffix": p.suffix or "",
            "gear": int(bool(p.suffix) or p.item_id in gear),
            "commodity": commodity, "liquidity": liquidity.get(
                f"{p.market}|{p.item_id}|{p.suffix or ''}", "not_in_statistics"),
            "holdout": holdout(p.item_id, p.suffix or ""),
            "posted_at": p.posted_at, "day": p.posted_at // 86400,
            "duration_h": p.duration_h, "quantity": p.quantity, "unit_price": p.unit_price,
            "lowest": lowest, "price_mode": mode, "deposit": p.deposit,
            "mail_identity": mid,
            "api_identity": ("confirmed" if API_IDENTITY_CONFIRMED and link == "unique"
                             else API_IDENTITY.get(link, link)),
            "completeness": comp, "outcome_class": cls, "kind": kind,
            "status": "conflict" if conflict else "clean",
            "validation": ("operationally_unvalidated" if action in oc.UNVALIDATED
                           else "journal" if action else "no_journal"),
            "sold_qty": o["sold_qty"], "expired_qty": o["expired_qty"],
            "cancelled_qty": o["cancelled_qty"], "pending_qty": o["pending_qty"],
            "unresolved_qty": o["unresolved_qty"], "full_observation": int(full),
            "sold_all": ({"sold_all": 1, "none_sold": 0}.get(cls) if full and cls else None),
            "gross": o["gross"], "cut": o["cut"], "deposit_basis": o["deposit_basis"],
            **api_state(conn, region, ident, cut),
            "decision_id": p.decision_id, "journal_action": action,
            "journal_conflict": conflict, "clean": int(conflict is None),
            "evidence_available_at": o["evidence_available_at"]})
    return rows


def decisions_without_posts(conn, region: str, times: dict) -> dict:
    """Journal decisions made by the event cutoff and imported by the
    availability time, by action, execution, validation and conflict."""
    _actions, conflicts = _journal(conn, region)
    out: dict = defaultdict(lambda: defaultdict(int))
    for r in acc._rows(conn, "SELECT decision_id, action, exec_status FROM dj_decision WHERE"
                       " region=? AND at <= ? AND imported_at <= ?",
                       (region, times["outcome_event_cutoff"], times["evidence_available_by"])):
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


# -- statistics helpers (planning estimates, never evidence that a correction works) ----------
def wilson(k: int, n: int) -> list | None:
    """NOMINAL 95 % Wilson interval: independent observations assumed, not
    adjusted for clustering by item or day."""
    if not n:
        return None
    p = k / n
    d = 1 + Z_A ** 2 / n
    c = (p + Z_A ** 2 / (2 * n)) / d
    h = Z_A * math.sqrt(p * (1 - p) / n + Z_A ** 2 / (4 * n * n)) / d
    return [round(c - h, 4), round(c + h, 4)]


def cluster_bootstrap(values_by_cluster: dict, draws: int = BOOTSTRAP,
                      seed: int = SEED) -> dict:
    """Percentile 95 % interval of a proportion resampling whole clusters
    (items or days). Not computed with fewer than MIN_CLUSTERS clusters:
    the limitation is reported instead."""
    groups = [v for v in values_by_cluster.values() if v]
    k = len(groups)
    if k < MIN_CLUSTERS:
        return {"interval": None, "clusters": k,
                "limitation": f"fewer than {MIN_CLUSTERS} clusters: no cluster-aware interval"}
    rng = random.Random(seed)
    stats = []
    for _ in range(draws):
        pick = [groups[rng.randrange(k)] for _ in range(k)]
        n = sum(len(g) for g in pick)
        stats.append(sum(sum(g) for g in pick) / n)
    stats.sort()
    return {"interval": [round(stats[int(0.025 * draws)], 4),
                         round(stats[int(0.975 * draws) - 1], 4)],
            "clusters": k, "draws": draws, "seed": seed}


def icc(groups: dict) -> float | None:
    """One-way ANOVA intraclass correlation of a 0/1 outcome by cluster;
    None when it cannot be estimated. Negative estimates are reported as 0."""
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
    if not sizes or rho is None:
        return 1.0
    m = sum(sizes) / len(sizes)
    return 1 + (m - 1) * rho


def mde_proportion(p: float | None, n: float, design: float = 1.0, groups: int = 1) -> \
        float | None:
    """Normal-approximation minimum detectable difference (two-sided 5 %,
    power 80 %): against a fixed reference (groups 1) or between two
    INDEPENDENT groups of n each (groups 2). Not for rare events (use
    exact_mde_decrease) nor paired designs (mcnemar_min_discordant)."""
    if not n or p is None:
        return None
    var = p * (1 - p) * design * (2 if groups == 2 else 1)
    return round((Z_A + Z_B) * math.sqrt(var / n), 4)


def n_for(p: float, delta: float, design: float = 1.0, groups: int = 1) -> int | None:
    if not delta or p is None:
        return None
    var = p * (1 - p) * design * (2 if groups == 2 else 1)
    return math.ceil((Z_A + Z_B) ** 2 * var / delta ** 2)


def _binom_cdf(c: int, n: int, p: float) -> float:
    return sum(math.comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(c + 1))


def exact_mde_decrease(p0: float, n: int, alpha: float = 0.025, power: float = 0.8) -> dict:
    """Exact one-sided binomial test of a lower rate than p0 on n
    independent observations: the critical count and the largest rate p1
    that would be detected with the power asked. A rare event on a small n
    may be undetectable at any effect (no count is significant)."""
    if n <= 0 or p0 <= 0:
        return {"critical_count": None, "detectable_rate": None,
                "note": "no sample or no event: nothing to detect"}
    c = -1
    while c + 1 <= n and _binom_cdf(c + 1, n, p0) <= alpha:
        c += 1
    if c < 0:
        return {"critical_count": None, "detectable_rate": None,
                "note": "undetectable at any effect: even 0 events are not significant"
                        f" (P(X = 0 | p0) = {round((1 - p0) ** n, 4)})"}
    lo, hi = 0.0, p0
    for _ in range(60):
        mid = (lo + hi) / 2
        if _binom_cdf(c, n, mid) >= power:
            lo = mid
        else:
            hi = mid
    return {"critical_count": c, "detectable_rate": round(lo, 5),
            "note": "exact binomial, independent observations (nominal)"}


def mcnemar_min_discordant(alpha: float = 0.05) -> int:
    """The fewest discordant pairs (all in one direction) for an exact
    two-sided McNemar test to reach alpha: the floor of any PAIRED
    before/after comparison on the same observations."""
    d = 1
    while 2 * 0.5 ** d > alpha:
        d += 1
    return d


def smd(a: list, b: list) -> float | None:
    a = [x for x in a if x is not None]
    b = [x for x in b if x is not None]
    if len(a) < 2 or len(b) < 2:
        return None
    ma, mb = sum(a) / len(a), sum(b) / len(b)
    va = sum((x - ma) ** 2 for x in a) / (len(a) - 1)
    vb = sum((x - mb) ** 2 for x in b) / (len(b) - 1)
    s = math.sqrt((va + vb) / 2)
    return round((ma - mb) / s, 3) if s else 0.0


def _mean(values) -> float | None:
    v = [x for x in values if x is not None]
    return round(sum(v) / len(v), 4) if v else None


def _round(x) -> float | None:
    return round(x, 4) if x is not None else None


# -- evidence quality and selection bias ---------------------------------------------------------
def _covariates(r: dict) -> dict:
    return {"gear": r["gear"], "duration_24h": int(r["duration_h"] == 24),
            "duration_2h": int(r["duration_h"] == 2),
            "log10_unit_price": math.log10(r["unit_price"]) if r["unit_price"] else None,
            "quantity": r["quantity"],
            "price_vs_lowest": (r["unit_price"] / r["lowest"]) if r["lowest"] else None,
            "high_liquidity": int(r["liquidity"] in ("q3", "q4")),
            "app_or_smart_price": int(r["price_mode"] in ("app", "smart"))}


def _api_unique(r) -> bool:
    return r["api_identity"] in ("heuristic_unique", "confirmed")


SUBSETS = (
    ("full_observation", lambda r: r["full_observation"] == 1),
    ("full_observation_clean", lambda r: r["full_observation"] == 1 and r["clean"] == 1),
    ("api_heuristic_unique", _api_unique),
    ("binary_api_validation_sample", lambda r: _api_unique(r) and r["sold_all"] is not None
     and r["clean"] == 1),
    ("journal_linked", lambda r: r["journal_action"] is not None),
)


def _by_cluster(rows, key) -> dict:
    out: dict = defaultdict(list)
    for r in rows:
        if r["sold_all"] is not None:
            out[key(r)].append(r["sold_all"])
    return out


def denominators(rows: list[dict]) -> dict:
    """The different denominators, never mixed (review P1-53)."""
    complete = [r for r in rows if r["completeness"] == "complete"]
    return {
        "posts": len(rows),
        "complete_outcomes": len(complete),
        "binary_full_observations": sum(1 for r in rows if r["sold_all"] is not None),
        "full_sales": sum(1 for r in complete if r["outcome_class"] == "sold_all"),
        "full_negatives": sum(1 for r in complete if r["outcome_class"] == "none_sold"),
        "partial_sales": sum(1 for r in complete if r["outcome_class"] == "partial"),
        "censored": sum(1 for r in rows if r["completeness"] == "censored"),
        "unresolved": sum(1 for r in rows if r["completeness"] == "unresolved"),
        "units_sold": sum(r["sold_qty"] for r in rows),
        "units_failed": sum(r["expired_qty"] + r["cancelled_qty"] for r in rows),
        "units_unresolved_or_pending": sum(r["unresolved_qty"] + r["pending_qty"] for r in rows),
        "note": "post-level rates use binary full observations (partial sales excluded);"
                " unit-level rates use resolved units with unresolved units as bounds"}


def evidence_quality(rows: list[dict]) -> dict:
    axes: dict = {a: defaultdict(int) for a in ("mail_identity", "api_identity", "completeness",
                                                "outcome_class", "status", "validation",
                                                "kind")}
    for r in rows:
        for a in axes:
            axes[a][str(r[a])] += 1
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
            "sell_through_interval_nominal": wilson(sum(sold), len(sold)),
            "sell_through_interval_item_clusters": cluster_bootstrap(
                _by_cluster(sub, lambda r: (r["item_id"], r["suffix"]))),
            "smd_vs_universe": {n: smd([c[n] for c in cov], [u[n] for u in universe])
                                for n in names},
            "means": {n: _mean([c[n] for c in cov]) for n in names}}
    segments = {}
    for name, keep in (("commodity", lambda r: not r["gear"]), ("gear", lambda r: r["gear"])):
        seg = [r for r in rows if keep(r)]
        binary = [r["sold_all"] for r in seg if r["sold_all"] is not None and r["clean"]]
        api = [r for r in seg if _api_unique(r)]
        segments[name] = {
            "posts": len(seg), "full_observations": len(binary),
            "sell_through": round(sum(binary) / len(binary), 4) if binary else None,
            "sell_through_interval_nominal": wilson(sum(binary), len(binary)),
            "api_heuristic_unique": len(api),
            "api_unique_share": round(len(api) / len(seg), 4) if seg else None,
            "api_label_L2": api_label_dependence(seg)["L2_complete_binary_clean"]}
    sold_units = sum(r["sold_qty"] for r in rows)
    unres = sum(r["unresolved_qty"] + r["pending_qty"] for r in rows)
    failed = sum(r["expired_qty"] + r["cancelled_qty"] for r in rows)
    return {
        "universe": {"posts": len(rows), "units": sum(r["quantity"] for r in rows),
                     "items": len({(r["item_id"], r["suffix"]) for r in rows}),
                     "days": len({r["day"] for r in rows}),
                     "means": {n: _mean([u[n] for u in universe]) for n in names}},
        "axes": {a: dict(sorted(v.items())) for a, v in axes.items()},
        "conflicted_posts": sum(1 for r in rows if not r["clean"]),
        "selection": selection,
        "segments": segments,
        "denominators": denominators(rows),
        "unit_sell_through_bounds": {
            "resolved_units": round(sold_units / (sold_units + failed), 4)
            if sold_units + failed else None,
            "if_unresolved_unsold": round(sold_units / (sold_units + failed + unres), 4)
            if sold_units + failed + unres else None,
            "if_unresolved_sold": round((sold_units + unres) / (sold_units + failed + unres), 4)
            if sold_units + failed + unres else None},
        "interval_note": "nominal Wilson intervals assume independent posts; the item-cluster"
                         " bootstrap is given where at least MIN_CLUSTERS items exist",
        "smd_note": "standardized mean difference against the whole post universe;"
                    " |smd| > 0.1 noticeable, > 0.25 large"}


def api_label_dependence(rows: list[dict]) -> dict:
    """The API label's agreement with your own outcomes at successively
    stricter, NESTED evidence levels (each a subset of the one before):
    L0 own mail evidence exact/unique and a heuristic-unique API link;
    L1 + complete binary outcome; L2 + no conflict; L3 + confirmed
    post-to-API identity (empty while API_IDENTITY_CONFIRMED is False).
    Only API endings known by the event cutoff count as decided."""
    l0 = [r for r in rows if r["mail_identity"] in ("exact", "unique") and _api_unique(r)]
    l1 = [r for r in l0 if r["completeness"] == "complete" and r["sold_all"] is not None]
    l2 = [r for r in l1 if r["clean"] == 1]
    l3 = [r for r in l2 if r["api_identity"] == "confirmed"]
    out: dict = {}
    for name, sub in (("L0_mail_and_api_link", l0), ("L1_complete_binary", l1),
                      ("L2_complete_binary_clean", l2), ("L3_confirmed_api_identity", l3)):
        neg = [r for r in sub if r["sold_all"] == 0]
        pos = [r for r in sub if r["sold_all"] == 1]
        dn = [r for r in neg if r["api_label"] in ("sold", "expired", "cancelled")]
        dp = [r for r in pos if r["api_label"] in ("sold", "expired", "cancelled")]
        fs = sum(1 for r in dn if r["api_label"] == "sold")
        ms = sum(1 for r in dp if r["api_label"] != "sold")
        out[name] = {
            "posts": len(sub), "negatives": len(neg), "negatives_api_decided": len(dn),
            "negatives_api_open_at_cutoff": sum(1 for r in neg
                                                if r["api_state_at_cutoff"] == "open_at_cutoff"),
            "negatives_api_unknown": sum(1 for r in neg if r["api_label"] == "unknown"),
            "api_false_sales": fs,
            "api_false_sale_rate": round(fs / len(dn), 4) if dn else None,
            "api_false_sale_interval_nominal": wilson(fs, len(dn)),
            "positives": len(pos), "positives_api_decided": len(dp),
            "api_missed_sales": ms,
            "api_missed_sale_interval_nominal": wilson(ms, len(dp)),
            "partial_outcomes": sum(1 for r in sub if r["outcome_class"] == "partial")}
    out["nested"] = all({id(r) for r in b} <= {id(r) for r in a}
                        for a, b in ((l0, l1), (l1, l2), (l2, l3)))
    full = [r for r in l2 if r["api_outcome"] == "sold"]
    flagged = [r for r in full if r["api_cancel_signal"] in ("relist", "undercut")]
    out["cancel_signal_check"] = {
        "api_sold_on_L2": len(full),
        "flagged_relist": sum(1 for r in flagged if r["api_cancel_signal"] == "relist"),
        "flagged_undercut": sum(1 for r in flagged if r["api_cancel_signal"] == "undercut"),
        "flagged_on_own_full_sales": sum(1 for r in flagged if r["sold_all"] == 1),
        "flagged_on_own_full_non_sales": sum(1 for r in flagged if r["sold_all"] == 0),
        "unflagged_on_own_full_non_sales": sum(
            1 for r in full if r["sold_all"] == 0 and r not in flagged),
        "note": "the API classifier's cancellation signal against your own outcome; the"
                " classifier is not changed"}
    return out


# -- the review's descriptive questions (no model, no correction) ------------------------------
def _rate(rows) -> float | None:
    v = [r["sold_all"] for r in rows if r["sold_all"] is not None]
    return sum(v) / len(v) if v else None


def descriptive_questions(rows: list[dict]) -> dict:
    """The review's §9 questions 1-4, descriptive only: linked
    (heuristic-unique API link) vs unlinked posts among clean binary full
    observations, with direct standardization over strata."""
    base = [r for r in rows if r["sold_all"] is not None and r["clean"]]
    linked = [r for r in base if _api_unique(r)]
    unlinked = [r for r in base if not _api_unique(r)]
    lr, ur = _rate(linked), _rate(unlinked)
    raw = lr - ur if lr is not None and ur is not None else None

    def stratum(r, by):
        return tuple(str(r[b]) for b in by)

    def standardized(by):
        """Linked minus unlinked within strata, weighted by the linked
        composition; linked posts in a stratum with no unlinked post are
        left out and counted."""
        strata: dict = defaultdict(lambda: ([], []))
        for r in linked:
            strata[stratum(r, by)][0].append(r)
        for r in unlinked:
            strata[stratum(r, by)][1].append(r)
        num = den = 0.0
        skipped = 0
        for a, b in strata.values():
            if a and b:
                num += len(a) * ((_rate(a) or 0) - (_rate(b) or 0))
                den += len(a)
            elif a:
                skipped += len(a)
        return (num / den if den else None), skipped

    g1, s1 = standardized(("gear",))
    g2, s2 = standardized(("gear", "duration_h"))
    strata_rows = {}
    for key in sorted({stratum(r, ("gear", "duration_h")) for r in base}):
        a = [r for r in linked if stratum(r, ("gear", "duration_h")) == key]
        b = [r for r in unlinked if stratum(r, ("gear", "duration_h")) == key]
        strata_rows[f"gear={key[0]}|duration={key[1]}"] = {
            "linked": len(a), "unlinked": len(b), "linked_rate": _round(_rate(a)),
            "unlinked_rate": _round(_rate(b)),
            "link_share": _round(len(a) / (len(a) + len(b))) if a or b else None}
    missed = [r for r in linked if r["sold_all"] == 1 and r["api_label"] in
              ("expired", "cancelled")]
    causes: dict = defaultdict(int)
    for r in missed:
        causes[r["api_cancel_signal"] if r["api_label"] == "cancelled" else "api_expired"] += 1
    cov_l = [_covariates(r) for r in linked]
    cov_u = [_covariates(r) for r in unlinked]
    names = list(cov_l[0]) if cov_l else []
    return {
        "q1_gap_and_gear_mix": {
            "linked": len(linked), "unlinked": len(unlinked),
            "linked_rate": _round(lr), "unlinked_rate": _round(ur), "raw_gap": _round(raw),
            "gap_within_gear": _round(g1),
            "share_explained_by_gear_mix": _round(1 - g1 / raw) if raw and g1 is not None
            else None, "linked_left_out": s1},
        "q2_within_gear_and_duration": {
            "gap_within_strata": _round(g2),
            "share_explained": _round(1 - g2 / raw) if raw and g2 is not None else None,
            "linked_left_out": s2, "strata": strata_rows},
        "q3_missed_sales_by_cause": {"missed": len(missed), **dict(sorted(causes.items()))},
        "q4_linked_vs_unlinked_smd": {n: smd([c[n] for c in cov_l], [c[n] for c in cov_u])
                                      for n in names},
        "note": "descriptive associations among clean binary full observations; no causal"
                " claim, no model fitted"}


# -- experiment-specific eligibility and readiness (review P0-52) -------------------------------
G_STEPS = ("post_decisions", "with_shown_chance", "action_is_recommendation",
           "quantity_and_duration_consistent", "with_temporal_provenance",
           "linked_to_one_consistent_post", "mature_at_chance_horizon",
           "final_outcome_complete_and_clean", "event_decided")
PRECISION_HALF_WIDTH = 0.05      # 10G precision target: a calibration rate within +-5 points
EVENT_SEMANTICS = (
    "the shown chance is the app's c<h> = rec_prob_<h>h (measured fill table, methodology 23):"
    " a chance at the recommended price, for the app's usual stack, within h hours of a listing"
    " at least h long. Whether its event is 'every unit sold' or 'at least one unit sold' is"
    " not established by the model's documentation, so only observations on which both"
    " readings agree (every unit sold within h, or no unit sold at all) are eligible; a"
    " partial sale or a sale whose time within h cannot be shown is uncertain and ineligible")


def _g_event(book, p, h: int) -> tuple[str, int | None]:
    """(how, event) for one forecast observation: whether the predicted
    event happened within h hours, from the final reconciliation. A listing
    still open at h can be decided later: no unit ever sold -> 0 after the
    listing ended; every sale mail received by h -> 1 (a mail follows its
    sale). Anything else is uncertain (a sale mail after h may be a sale
    before h: mails can lag, PR 9 D-1)."""
    final = book.outcome(p, HORIZON_H)
    if completeness_of(final) != "complete" or final["evidence"] not in ("exact", "unique"):
        return "final_outcome_uncertain", None
    cls = outcome_class(final, p.quantity)
    end = p.posted_at + (p.duration_h or 0) * 3600
    if cls == "none_sold":
        return ("decided_at_horizon" if end <= p.posted_at + h * 3600
                else "decided_after_horizon"), 0
    if cls == "sold_all":
        at_h = book.outcome(p, h)
        if at_h["sold_qty"] == p.quantity:
            return "decided_at_horizon", 1
        return "uncertain_sale_time", None
    return "partial_sale_semantics_unknown", None


def eligibility_10g(conn, region: str, times: dict) -> dict:
    """The forecast observations a probability recalibration could be
    scored on, step by step and PER HORIZON (review P0-52b; never pooled).
    The forecast, the recommendation, the action and the linked post must
    agree on price, quantity and duration; the recommendation's data must
    be computed and published before the decision; the outcome final,
    complete, exact or unique, clean; the predicted event decided
    (EVENT_SEMANTICS). Uncertain observations stay ineligible."""
    cut, avail = times["outcome_event_cutoff"], times["evidence_available_by"]
    book = acc.Book(conn, region, cut, avail)
    post_of: dict = defaultdict(list)
    for p in book.posts:
        if p.decision_id:
            post_of[p.decision_id].append(p)
    _a, conflicts = _journal(conn, region)
    total: dict = {k: 0 for k in G_STEPS}
    by_h: dict = defaultdict(lambda: {k: 0 for k in G_STEPS})
    how_by_h: dict = defaultdict(lambda: defaultdict(int))
    events_by_h: dict = defaultdict(list)

    def step(h, name):
        total[name] += 1
        if h is not None:
            by_h[h][name] += 1

    for r in acc._rows(conn, "SELECT * FROM dj_decision WHERE region=? AND at <= ? AND"
                       " imported_at <= ? AND action IN ('POST', 'OVERRIDE')",
                       (region, cut, avail)):
        h = int(r["shown_chance_h"]) if r.get("shown_chance_h") else None
        step(h, "post_decisions")
        c = r.get("shown_chance")
        if c is None or h is None or not 0 <= c <= 1:
            continue
        step(h, "with_shown_chance")
        if not (r["action"] == "POST" and r.get("rec_kind") == "POST"
                and r.get("rec_price") is not None and r.get("action_price") == r["rec_price"]):
            continue
        step(h, "action_is_recommendation")
        aq, ad = r.get("action_qty"), r.get("action_duration_h")
        if aq is None or ad is None or ad < h \
                or (r.get("rec_qty") is not None and aq != r["rec_qty"]) \
                or (r.get("rec_duration_h") is not None and ad != r["rec_duration_h"]):
            continue
        step(h, "quantity_and_duration_consistent")
        comp, pub, at = r.get("data_computed_at"), r.get("data_published_at"), r["at"]
        loaded = r.get("data_loaded_at")
        if comp is None or pub is None or not comp <= pub <= at \
                or (loaded is not None and not pub <= loaded <= at):
            continue
        step(h, "with_temporal_provenance")
        found = post_of.get(r["decision_id"], [])
        if len(found) != 1:
            continue
        p = found[0]
        if (p.unit_price, p.quantity, p.duration_h) != (r["action_price"], aq, ad):
            continue
        step(h, "linked_to_one_consistent_post")
        if p.posted_at + (h + oc.MATURE_H) * 3600 > cut:
            continue
        step(h, "mature_at_chance_horizon")
        how, event = _g_event(book, p, h)
        how_by_h[h][how] += 1
        if how == "final_outcome_uncertain" or r["decision_id"] in conflicts:
            continue
        step(h, "final_outcome_complete_and_clean")
        if event is None:
            continue
        step(h, "event_decided")
        events_by_h[h].append((c, event))
    precision_n = math.ceil(Z_A ** 2 * 0.25 / PRECISION_HALF_WIDTH ** 2)
    improvement_n = n_for(0.5, PRECISION_HALF_WIDTH) or 0
    readiness = {}
    for h in sorted(set(by_h) | set(events_by_h)):
        n = len(events_by_h[h])
        readiness[h] = {
            "eligible": n,
            "mean_shown_chance": _round(sum(c for c, _e in events_by_h[h]) / n) if n else None,
            "event_rate": _round(sum(e for _c, e in events_by_h[h]) / n) if n else None,
            "precision_target_n": precision_n,
            "precision_ready": n >= precision_n,
            "improvement_detection_n": improvement_n,
            "improvement_ready": n >= improvement_n}
    return {"funnel": total, "funnel_by_horizon_h": {h: by_h[h] for h in sorted(by_h)},
            "decision_by_horizon_h": {h: dict(sorted(v.items()))
                                      for h, v in sorted(how_by_h.items())},
            "eligible_by_horizon_h": {h: len(events_by_h[h]) for h in sorted(events_by_h)},
            "readiness_by_horizon_h": readiness,
            "event_semantics": EVENT_SEMANTICS,
            "targets": {
                "precision": f"a calibration rate within +-{PRECISION_HALF_WIDTH:.2f} at p 0.5"
                             f" (95 %): {precision_n} per horizon",
                "improvement": f"detect a {PRECISION_HALF_WIDTH:.2f} shift at p 0.5 (two-sided"
                               f" 5 %, power 80 %): {improvement_n} per horizon",
                "pooling": "never: each horizon must reach its own target"}}


# What exists today (review P0-52c). Each is a fact about the code and the
# operational state, changed only by the PR that builds or validates it.
FULL_CHAMPION_IMPLEMENTED = False      # 04 §4.6 / 07 §1 economic Champion
CHALLENGER_FORECASTS_RECORDED = False  # no journal field holds a Challenger's own recommendation
LINKED_ACQUISITION_COST = False        # costs are FIFO estimates, not lots linked to sales
ACTIVITY_TIME_ESTABLISHED = False      # AH/mailbox open-close coverage cannot be established
JOURNAL_OPERATIONALLY_ACCEPTED = False # PR 6 / PR 8 acceptance pending; VENDOR / DE unvalidated


def readiness_10h(conn, region: str, times: dict, rows: list[dict]) -> dict:
    """Fail-closed readiness of an economic comparison (review P0-52c). The
    denominator is the ELIGIBLE OPPORTUNITIES (journal opportunities made by
    the cutoff, imported by the availability time, with no conflicted
    decision). Validated coverage is given only for a component that exists;
    otherwise it is None and blocks. Proxies (a non-empty arms field, an
    observed AH interval, FIFO cost estimates, outcomes of linked posts) are
    reported apart and never count as validated coverage."""
    cut, avail = times["outcome_event_cutoff"], times["evidence_available_by"]
    dec = acc._rows(conn, "SELECT decision_id, opportunity_id, action, baseline_price, arms,"
                    " exec_status FROM dj_decision WHERE region=? AND at <= ? AND imported_at"
                    " <= ?", (region, cut, avail))
    _a, conflicts = _journal(conn, region)
    by_opp: dict = defaultdict(list)
    for d in dec:
        if d["opportunity_id"]:
            by_opp[d["opportunity_id"]].append(d)
    eligible = {o: ds for o, ds in by_opp.items()
                if not any(d["decision_id"] in conflicts for d in ds)}
    n = len(eligible)
    linked = {r["decision_id"]: r for r in rows if r["decision_id"]}

    def share(k):
        return round(k / n, 4) if n else None

    def any_of(pred):
        return share(sum(1 for ds in eligible.values() if any(pred(d) for d in ds)))
    since = min((r["posted_at"] for r in rows), default=cut)
    t = acc.time_spent(conn, region, since, cut)
    book = acc.Book(conn, region, cut, avail)
    cb = acc.cost_basis(conn, region, book, {p.key for p in book.posts}, HORIZON_H)
    sold = cb["sold_units_reported"]
    proxies = {
        "decisions_with_opportunity_id": share(sum(1 for d in dec if d["opportunity_id"]))
        if n else None,
        "opportunities_with_baseline_price": any_of(lambda d: d["baseline_price"] is not None),
        "opportunities_with_arms_field": any_of(lambda d: bool(d["arms"])),
        "opportunities_with_complete_linked_outcome": any_of(
            lambda d: d["decision_id"] in linked
            and linked[d["decision_id"]]["completeness"] == "complete"),
        "sold_units_with_fifo_cost_estimate": round(cb["fifo_estimated"]["units"] / sold, 4)
        if sold else None,
        "ah_open_observed_minutes": t["ah_open"]["observed_min"],
        "opportunities_with_unvalidated_action": any_of(lambda d: d["action"]
                                                        in oc.UNVALIDATED)}
    coverage = {
        "opportunity_identity": share(n) if n else None,
        "champion_candidate": proxies["opportunities_with_baseline_price"]
        if FULL_CHAMPION_IMPLEMENTED else None,
        "challenger_candidate": proxies["opportunities_with_arms_field"]
        if CHALLENGER_FORECASTS_RECORDED else None,
        "economic_outcome": proxies["opportunities_with_complete_linked_outcome"]
        if LINKED_ACQUISITION_COST else None,
        "acquisition_cost": proxies["sold_units_with_fifo_cost_estimate"]
        if LINKED_ACQUISITION_COST else None,
        "activity_time": None,
        "operationally_validated": (share(n) - (proxies["opportunities_with_unvalidated_action"]
                                                or 0)) if n and JOURNAL_OPERATIONALLY_ACCEPTED
        else None}
    reasons = {
        "champion_candidate": None if FULL_CHAMPION_IMPLEMENTED else
        "the full economic Champion does not exist",
        "challenger_candidate": None if CHALLENGER_FORECASTS_RECORDED else
        "Challenger recommendations are not recorded (an arms field is not a Challenger"
        " forecast)",
        "economic_outcome": None if LINKED_ACQUISITION_COST else
        "an economic outcome needs the acquisition cost of the units sold",
        "acquisition_cost": None if LINKED_ACQUISITION_COST else
        "FIFO estimates are not linked acquisition costs",
        "activity_time": "activity-time coverage cannot be established (an observed AH"
                         " interval is not coverage of the period)"
        if not ACTIVITY_TIME_ESTABLISHED else None,
        "operationally_validated": None if JOURNAL_OPERATIONALLY_ACCEPTED else
        "journal operational acceptance pending; VENDOR / DISENCHANT unvalidated",
        "opportunity_identity": None if n else "no eligible opportunity"}
    blocking = sorted(k for k, need in READINESS.items()
                      if (v := coverage[k]) is None or v < need)
    return {"eligible_opportunities": n, "decisions": len(dec),
            "conflicted_opportunities": len(by_opp) - n,
            "denominator": "eligible opportunities (no conflicted decision)",
            "coverage_validated": coverage, "proxies_not_validated": proxies,
            "blocking_reasons": {k: reasons[k] or "below threshold" for k in blocking},
            "thresholds": READINESS, "blocking": blocking, "ready": not blocking,
            "full_champion": "implemented" if FULL_CHAMPION_IMPLEMENTED else
            "not implemented: the economic Champion of 04 §4.6 / 07 §1 (vendor, disenchant,"
            " hold, 24 h repost) remains to be built and validated before 10H"}


# -- feasibility (planning estimates) -------------------------------------------------------------
def feasibility(rows: list[dict], dep: dict, decisions: dict, weeks: float,
                g: dict | None = None, hready: dict | None = None) -> dict:
    """The six corrections of 04 §8.1 and the economic step. Sample size,
    readiness and design (paired / independent) are kept apart; every
    verdict is computed from the data given, never fixed to one backup."""
    full = [r for r in rows if r["sold_all"] is not None and r["clean"]]
    sold_rate = sum(r["sold_all"] for r in full) / len(full) if full else None
    by_item = _by_cluster(full, lambda r: (r["item_id"], r["suffix"]))
    by_day = _by_cluster(full, lambda r: r["day"])
    rho_item, rho_day = icc(by_item), icc(by_day)
    d_item = deff([len(v) for v in by_item.values()], rho_item)
    d_day = deff([len(v) for v in by_day.values()], rho_day)
    design = max(d_item, d_day)
    per_week = len(full) / weeks if weeks else None
    l2 = dep["L2_complete_binary_clean"]
    neg_n, pos_n = l2["negatives_api_decided"], l2["positives_api_decided"]
    fs_rate = l2["api_false_sale_rate"]
    exact_10b = exact_mde_decrease(fs_rate or 0.0, neg_n)
    n_diff = n_for(sold_rate if sold_rate is not None else 0.5, PLANNING_EFFECT, design, 2)
    g = g or {"funnel": {}, "eligible_by_horizon_h": {}, "readiness_by_horizon_h": {}}
    g_ready = g.get("readiness_by_horizon_h") or {}
    g_n = {h: v["eligible"] for h, v in g_ready.items()}

    def g_verdict():
        if not any(g_n.values()):
            return "not evaluable: no eligible forecast observation at any horizon"
        parts = []
        for h, v in sorted(g_ready.items()):
            state = ("improvement-detection size reached" if v["improvement_ready"]
                     else "precision target reached" if v["precision_ready"]
                     else "below the precision target")
            parts.append(f"{h} h: {v['eligible']} eligible, {state}")
        return "; ".join(parts) + " (per horizon, never pooled; exploratory until a" \
                                  " prospective sample)"
    hready = hready or {"ready": False, "blocking": ["no journal"], "eligible_opportunities": 0}
    confirmed = sum(1 for r in rows if r["api_identity"] == "confirmed")

    def weeks_for(n_needed):
        if n_needed is None or not per_week:
            return None
        return round(max(0.0, n_needed - len(full)) / per_week, 1)

    if exact_10b["critical_count"] is None:
        verdict_10b = ("deterministic part evaluable now; empirical label effect not"
                       " detectable on this sample (" + exact_10b["note"] + ")")
    else:
        verdict_10b = ("deterministic part evaluable now; empirical label effect detectable"
                       f" only down to a rate of {exact_10b['detectable_rate']}")
    return {
        "clustering": {
            "binary_full_observations": len(full),
            "sell_rate": _round(sold_rate),
            "sell_rate_interval_nominal": wilson(sum(r["sold_all"] for r in full), len(full)),
            "sell_rate_interval_item_clusters": cluster_bootstrap(by_item),
            "sell_rate_interval_day_clusters": cluster_bootstrap(by_day),
            "icc_item": _round(rho_item), "icc_day": _round(rho_day),
            "deff_item": round(d_item, 3), "deff_day": round(d_day, 3),
            "design_effect_used": round(design, 3),
            "items": len(by_item), "days": len(by_day),
            "full_observations_per_week": round(per_week, 1) if per_week else None,
            "note": "the larger of the item and day design effects (too few days for a two-way"
                    " estimate); a day-cluster interval needs MIN_CLUSTERS days"},
        "corrections": [
            {"step": "10B", "correction": "A2-01 reappearing auctions and phantom sales",
             "acceptance": "deterministic correctness (invariants) first; empirical label"
                           " effect separately",
             "design": "paired: the same own negatives before / after the correction",
             "sample": neg_n, "baseline_rate": fs_rate,
             "precision_now_nominal": wilson(l2["api_false_sales"], neg_n),
             "exact_power_decrease": exact_10b,
             "paired_floor_discordant_pairs": mcnemar_min_discordant(),
             "needs_confirmed_api_identity": True, "verdict": verdict_10b},
            {"step": "10C", "correction": "duplicates and truth-set reconciliation",
             "acceptance": "deterministic correctness only (equality on frozen inputs)",
             "design": "not statistical", "sample": len(rows),
             "needs_confirmed_api_identity": False,
             "verdict": "evaluable now without a statistical sample"},
            {"step": "10D", "correction": "own-calibration selection bias (A3-06, A3-37)",
             "acceptance": "empirical",
             "design": "descriptive bias estimate (subset vs universe), then an independent"
                       " holdout comparison",
             "sample": len(full), "baseline_rate": _round(sold_rate),
             "mde_independent_halves": mde_proportion(sold_rate, len(full) / 2, design, 2),
             "n_per_group_for_planning_effect": n_diff,
             "weeks_for_planning_effect": weeks_for(2 * n_diff if n_diff else None),
             "needs_confirmed_api_identity": False,
             "verdict": "bias measurable now on own mail-to-post outcomes; a correction effect"
                        " of the planning size needs the sample shown"},
            {"step": "10E", "correction": "sale, cancellation and expiry labels",
             "acceptance": "empirical", "design": "paired: the same linked endings re-labelled",
             "sample": {"negatives": neg_n, "positives": pos_n,
                        "negatives_without_api_ending": l2["negatives_api_unknown"]
                        + l2["negatives_api_open_at_cutoff"]},
             "precision_now_nominal": {
                 "false_sale": wilson(l2["api_false_sales"], neg_n),
                 "missed_sale": wilson(l2["api_missed_sales"], pos_n)},
             "needs_confirmed_api_identity": True,
             "verdict": ("not evaluable confirmatorily: no confirmed post-to-API identity"
                         if not confirmed else "evaluable on confirmed identities")},
            {"step": "10F", "correction": "global demand correction factors (sale check)",
             "acceptance": "empirical", "design": "ratio with cluster bootstrap",
             "sample": pos_n + neg_n, "needs_confirmed_api_identity": True,
             "verdict": "after 10B-10E only (its meaning changes with each)"},
            {"step": "10G", "correction": "probability recalibration",
             "acceptance": "empirical",
             "design": "paired: the same forecast observations scored by both maps, holdout",
             "eligibility": g, "sample_by_horizon_h": g_n,
             "needs_confirmed_api_identity": False, "verdict": g_verdict()},
            {"step": "10H", "correction": "Champion-Challenger economic experiments",
             "acceptance": "economic", "design": "shadow (paired on the same opportunities)",
             "readiness": hready, "sample": hready.get("eligible_opportunities", 0),
             "needs_confirmed_api_identity": False,
             "verdict": ("not ready: " + ", ".join(hready["blocking"])) if not hready["ready"]
             else "components covered; the sample sizes of 04 §4.3 still apply"},
        ],
        "journal": decisions,
        "assumptions": {"alpha": 0.05, "power": 0.8, "planning_effect": PLANNING_EFFECT,
                        "status": "planning estimates, not evidence that a correction works;"
                                  " the effect worth acting on is the user's choice"}}


def availability_lags(rows: list[dict]) -> dict:
    """How long after its post the complete evidence of an outcome became
    available (imported): the embargo must cover it (review P1-53)."""
    lags = sorted((r["evidence_available_at"] - r["posted_at"]) / 3600 for r in rows
                  if r["completeness"] == "complete" and r["evidence_available_at"])
    if not lags:
        return {"n": 0}

    def q(p):
        return round(lags[min(len(lags) - 1, int(p * len(lags)))], 2)
    p99 = q(0.99)
    return {"n": len(lags), "p50_h": q(0.5), "p95_h": q(0.95), "p99_h": p99,
            "max_h": round(lags[-1], 2),
            "embargo_h": math.ceil(max(p99, 24 + oc.SALE_SLACK_H) + oc.MATURE_H),
            "rule": "embargo = max(P99 of the availability lag, longest listing + sale slack)"
                    " + maturity"}


# -- provenance of external reports (review P0-51) -----------------------------------------------
def _report_hash_ok(rep: dict) -> bool:
    return hashlib.sha256(pitbacktest.canonical(rep.get("results")).encode()).hexdigest() \
        == rep.get("results_sha256")


def _verdict(checks: dict) -> dict:
    if not checks["content_hash"]:
        status = "invalid"
    elif all(checks.values()):
        status = "compatible"
    else:
        status = "historical_reference"
    return {"status": status, "checks": checks}


INDEPENDENT_SETTINGS = ("kpi_snapshot_runs", "given")


def compat_7b(rep: dict, files: dict, region: str, stats_now: int, settings_hash: str,
              effective_sha: str | None = None, window_days: int | None = None,
              preflight_ok: bool = False, settings_source: str = "kpi_snapshot_runs") -> dict:
    """A PR 7B report is the same experimental baseline only on the same
    backup bytes, region, statistics time, recorded and EFFECTIVE settings
    (defaults included), engine and label windows, and a successful
    temporal preflight here (review P0-51b). Settings this tool took from
    the report itself match it by construction: that is circular, reported
    as 'not independently verified', and the report is then a historical
    reference, never the same baseline."""
    inp = (rep.get("header") or {}).get("inputs") or {}
    sf = inp.get("source_files") or {}
    checks = {
        "content_hash": _report_hash_ok(rep),
        "region": inp.get("region") == region,
        "backup_bytes": bool(sf) and bool(files) and all(
            sf.get(k, {}).get("sha256") == v.get("sha256") for k, v in files.items()),
        "statistics_time": inp.get("now") == stats_now,
        "settings": inp.get("settings_hash") == settings_hash,
        "effective_settings": effective_sha is not None
        and inp.get("settings_effective_sha256") == effective_sha,
        "engine_window": window_days is not None
        and inp.get("engine_window_days") == window_days,
        "label_window": window_days is not None
        and inp.get("label_window_days") == window_days,
        "temporal_preflight": bool(preflight_ok),
        "settings_independently_verified": settings_source in INDEPENDENT_SETTINGS}
    out = _verdict(checks)
    out["settings_source"] = settings_source
    if not checks["settings_independently_verified"]:
        out["settings_note"] = ("the statistics settings were taken from this report's own"
                                " header (the backup does not record them): agreement is"
                                " circular, not an independent verification")
    return out


def compat_7a(rep: dict, region: str, stamp: str, cutoff: int, events_between: int,
              posts: int) -> dict:
    """A PR 7A report names its backup but carries no byte hashes of it:
    its compatibility cannot be established, it stays a historical
    reference (its other checks are still reported)."""
    h = rep.get("header") or {}
    kind = h.get("source_kind") or {}
    opps = (rep.get("results") or {}).get("opportunities") or {}
    checks = {
        "content_hash": _report_hash_ok(rep),
        "region": h.get("region") == region,
        "backup_bytes": False,
        "backup_named": f"backup {stamp}" in str(kind.get("source") or h.get("source") or ""),
        "evaluation_window": h.get("now") is not None and events_between == 0
        and int(h["now"]) <= cutoff,
        "universe": opps.get("posts") == posts}
    out = _verdict(checks)
    out["window"] = {"report_now": h.get("now"), "days": h.get("days"), "cutoff": cutoff,
                     "events_between": events_between}
    return out


def _load(path: str | None) -> tuple[dict | None, str | None]:
    if not path:
        return None, None
    raw = Path(path).read_bytes()
    return json.loads(raw), hashlib.sha256(raw).hexdigest()


def _events_between(conn, region: str, a: int, b: int) -> int:
    lo, hi = min(a, b), max(a, b)
    n = 0
    for sql in ("SELECT COUNT(*) FROM my_posts WHERE region=? AND posted_at > ? AND"
                " posted_at <= ?", "SELECT COUNT(*) FROM my_auction_results WHERE region=?"
                " AND received_at > ? AND received_at <= ?"):
        rows = pitbacktest._rows(conn, sql, (region, lo, hi))
        n += int(rows[0][0] or 0) if rows else 0
    return n


# -- the frozen baseline --------------------------------------------------------------------------
def production_baseline(conn, region: str, rows: list[dict], window_days: int, now: int,
                        temporal: dict) -> dict:
    if temporal["production_baseline"] != "usable":
        return {"status": "refused", "reason": temporal["preflight"].get("reason")}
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
        "status": "usable",
        "kind": "production statistics as stored at the statistics time",
        "statistics_rows": len(kpis),
        "statistics_sha256": content_sha256(pitbacktest.canonical(kpis)),
        "exported_projection_rows": len(export),
        "exported_projection_sha256": content_sha256(pitbacktest.canonical(export)),
        "exported_basis": "reconstructed projection: today's broker_export code applied to the"
                          " stored statistics; not the Data.lua bytes written then, nor what"
                          " the addon loaded (neither is in the backup)",
        "universe_rows": len(universe), "universe_rows_in_statistics": len(items),
        "universe_exported_projection": {k: export[k] for k in sorted(universe)
                                         if k in export},
        "universe_statistics": items,
        "universe_api_label_mix": dict(sorted(mix.items())),
        "label_window_days": window_days,
        "label_basis": "API labels of the final (retrospective) auctions table"}


def champion_baseline(pit: dict | None, pit_sha: str | None, compat: dict | None) -> dict:
    out: dict = {
        "pr7a_price_replay": {
            "kind": "limited replay: commodity price only (cheapest other auction minus the"
                    " minimum decrement); gear not simulated",
            "decrement_copper": pitbacktest.DECREMENT},
        "full_economic_champion": "not implemented: 04 §4.6 / 07 §1 (commodities at cheapest -"
                                  " step 24 h with repost; gear max(vendor, disenchant net, AH);"
                                  " hold) remains to be built and validated before 10H"}
    if pit is None:
        out["pr7a_price_replay"]["report"] = "not given (--pit-report)"
        return out
    res = pit.get("results") or {}
    header = pit.get("header") or {}
    strict = (res.get("modes") or {}).get("strict") or {}
    out["pr7a_price_replay"]["report"] = {
        "role": "same experimental baseline" if compat and compat["status"] == "compatible"
        else "separate historical reference (compatibility not established)",
        "compatibility": compat, "report_sha256": pit_sha,
        "results_sha256": pit.get("results_sha256"), "now": header.get("now"),
        "days": header.get("days"), "source": header.get("source"), "code": header.get("code"),
        "strict_S0": ((strict.get("scenarios") or {}).get("S0") or {}).get("summary"),
        "opportunities": res.get("opportunities")}
    return out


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
                             settings, settings_source=source)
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
            settings: dict | None = None, event_cutoff: int | None = None,
            available_by: int | None = None, settings_source: str | None = None) -> dict:
    """Everything, on an open copy (the five times: times_of)."""
    stored = ci.stored_run(conn, region, settings)
    settings_source = settings_source or ("given" if settings is not None
                                          else "kpi_snapshot_runs")
    times = times_of(stored["now"], event_cutoff, available_by)
    temporal = temporal_checks(conn, region, times)
    rows = build_dataset(conn, region, times, horizon_h)
    text = dataset_csv(rows)
    posts, mails = oc.load(conn, region)
    span = (max(r["posted_at"] for r in rows) - min(r["posted_at"] for r in rows)) / 86400 \
        if rows else 0
    decisions = decisions_without_posts(conn, region, times)
    quality = evidence_quality(rows)
    dep = api_label_dependence(rows)
    quality["api_label_by_identity_level"] = dep
    quality["descriptive_questions"] = descriptive_questions(rows)
    quality["availability_lags"] = availability_lags(rows)
    g = eligibility_10g(conn, region, times)
    hready = readiness_10h(conn, region, times, rows)
    pit, pit_sha = _load(pit_report)
    impact, impact_sha = _load(impact_report)
    effective = ci.effective_settings(stored["settings"] or {})
    window = int(effective.get("window_days") or 14)
    available = [r["evidence_available_at"] for r in rows if r["evidence_available_at"]]
    cut = times["outcome_event_cutoff"]
    compat_a = None
    if pit:
        pnow = int((pit.get("header") or {}).get("now") or cut)
        compat_a = compat_7a(pit, region, stamp, cut, _events_between(conn, region, pnow, cut),
                             len(rows))
    compat_b = compat_7b(impact, files, region, stored["now"], stored["settings_hash"],
                         content_sha256(pitbacktest.canonical(effective)), window,
                         temporal["preflight"]["status"] == "ok", settings_source) \
        if impact else None
    manifest = {
        "dataset_version": DATASET_VERSION, "analysis_status": ANALYSIS_STATUS,
        "region": region, "backup_stamp": stamp,
        "backup_files": files, "schema_after_migration": ci.schema_of(conn),
        "inputs": {"posts_mails_journal": oc.inputs_hash(posts, mails,
                                                         oc.journal_hash(conn, region)),
                   "journal_hash": oc.journal_hash(conn, region),
                   "posts": len(posts), "mails": len(mails)},
        "code": {**pitbacktest.code_version(), "package_sha256": ci.code_hash()},
        "pairing_parameters": oc.PARAMS, "accounting_policy": oc.POLICY_VERSION,
        "statistics_run": {**{k: stored[k] for k in ("now", "run_id", "basis",
                                                      "settings_hash")},
                           "settings_source": settings_source},
        "statistics_settings_effective": effective,
        "statistics_settings_effective_sha256": content_sha256(pitbacktest.canonical(effective)),
        "times": times, "temporal_checks": temporal,
        "outcome_horizon_h": horizon_h,
        "evidence_vintage": {"newest_import_used": max(available) if available else None,
                             "reconstruction": oc.RECONSTRUCTION},
        "identity": {"api_identity_key": "region + house_id + auction_id",
                     "api_identity_confirmed_available": API_IDENTITY_CONFIRMED},
        "holdout": {"key": HOLDOUT_KEY, "share": f"1 in {HOLDOUT_SHARE} items",
                    "items_in_holdout": len({(r["item_id"], r["suffix"]) for r in rows
                                             if r["holdout"]})},
        "universe": {"posts": len(rows), "markets": sorted({r["market"] for r in rows}),
                     "items": len({(r["item_id"], r["suffix"]) for r in rows}),
                     "first_post": min((r["posted_at"] for r in rows), default=None),
                     "last_post": max((r["posted_at"] for r in rows), default=None)},
        "dataset_sha256": content_sha256(text), "columns": list(COLUMNS), "kinds": list(KINDS)}
    baseline = {
        "production": production_baseline(conn, region, rows, window, stored["now"], temporal),
        "champion": champion_baseline(pit, pit_sha, compat_a),
        "correction_impact_7b": {"report_sha256": impact_sha, "compatibility": compat_b,
                                 "role": "same experimental baseline"
                                 if compat_b and compat_b["status"] == "compatible"
                                 else "separate historical reference",
                                 "header": (impact or {}).get("header")} if impact else
        {"status": "not given (--impact-report)"},
        "axes": quality["axes"], "denominators": quality["denominators"],
        "note": "production behaviour, the limited PR 7A price replay and the (not yet built)"
                " full economic Champion are different things, kept apart; nothing is"
                " activated"}
    return {"manifest": manifest, "baseline": baseline, "evidence_quality": quality,
            "feasibility": feasibility(rows, dep, decisions, span / 7 if span else 0, g,
                                       hready),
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
