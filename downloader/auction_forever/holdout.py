"""Quant review 2, 5 and 7: the chances checked out of sample
(Formulas & methodology, section 16).

The replayed auctions of analysis.calibrate (kpi_calib_cases) are split by
time: the newest HOLDOUT_SHARE are kept aside, the corrections are fitted on
the older ones and scored on the kept ones (Brier score = mean of
(chance - outcome)^2, lower is better; ECE = the gap between the chance and
the share sold, averaged over 10 bins of chance). Competitors:

* raw: the queue model as it is;
* isotonic: the step map of 12.3 (sellmodel.isotonic_fit);
* platt: a smooth map P = logistic(a + b logit(p)), b >= 0, fitted by
  weighted logistic regression (two parameters: steadier with few cases);
* survival: the hazard model of survival.py.

CALIB_METHOD chooses the correction (3 = auto: the lower Brier score on the
kept cases, all horizons together). SURVIVAL_MODE 1 uses the hazard model
instead of the queue model when it scores better than the chosen correction.
Then everything is fitted again on all cases for use.

Quant review 7: the confidence grade of an item comes from how accurate the
chances proved for items like it: the kept cases are grouped by units sold
per day (TIERS) and each group gets A (ECE <= GRADE_ECE_A with
GRADE_MIN_A cases), B (ECE <= GRADE_ECE_B with GRADE_MIN_B cases) or C.

Rows go to kpi_checks: kind 'holdout' (part "<h>h <method>", value =
Brier, value2 = ECE), part 'choice' with the decision, and kind
'grade_tier' (part = tier, value = ECE, detail = grade).
"""

from __future__ import annotations

import json
import math
import sqlite3

from . import sellmodel as sm
from . import survival

# Settings (tuning.py, Calibration and my results)
CALIB_METHOD = 3          # 0 none, 1 isotonic, 2 platt, 3 auto
HOLDOUT_SHARE = 0.30      # newest share of the replayed auctions kept aside
HOLDOUT_MIN = 40          # kept cases needed to decide (else platt)
SURVIVAL_MODE = 1         # 0 off, 1 when it scores better, 2 always
GRADE_MODE = 1            # 0 class pooling (D3), 1 measured accuracy, 2 the lower of both
GRADE_ECE_A = 0.05
GRADE_ECE_B = 0.10
GRADE_MIN_A = 100
GRADE_MIN_B = 30

METHODS = ("raw", "isotonic", "platt")
TIERS = ((0.0, 1.0, "under 1 a day"), (1.0, 10.0, "1-10 a day"),
         (10.0, 100.0, "10-100 a day"), (100.0, math.inf, "over 100 a day"))
PLATT_GRID = (0.005, 0.01, 0.02, 0.05, 0.1, 0.15, 0.2, 0.25, 0.3, 0.35, 0.4, 0.45, 0.5,
              0.55, 0.6, 0.65, 0.7, 0.75, 0.8, 0.85, 0.9, 0.95, 0.98, 0.99, 0.995)


# ---------------------------------------------------------------- Platt scaling
def platt_fit(cases: list[tuple[float, float, float]]) -> tuple[float, float] | None:
    """(a, b) of P = logistic(a + b logit(p)) from (p, y, w) cases."""
    pts = [(sm.logit(min(max(p, 1e-4), 1 - 1e-4)), y, w) for p, y, w in cases if w > 0]
    if len(pts) < 10:
        return None
    a, b = 0.0, 1.0

    def loglik(a_, b_):
        return sum(w * (math.log(max(q, 1e-12)) if y else math.log(max(1 - q, 1e-12)))
                   for x, y, w in pts for q in (sm.logistic(a_ + b_ * x),))
    cur = loglik(a, b)
    for _ in range(50):
        ga = gb = haa = hab = hbb = 0.0
        for x, y, w in pts:
            p = sm.logistic(a + b * x)
            r, s = w * (y - p), w * p * (1 - p)
            ga += r
            gb += r * x
            haa += s
            hab += s * x
            hbb += s * x * x
        hbb += 1e-6
        haa += 1e-6
        det = haa * hbb - hab * hab
        if abs(det) < 1e-12:
            break
        da = (hbb * ga - hab * gb) / det
        db = (haa * gb - hab * ga) / det
        step = 1.0
        while step > 1e-4:    # damped Newton: never lower the likelihood
            new = loglik(a + step * da, b + step * db)
            if new >= cur - 1e-12:
                break
            step /= 2
        a, b, cur = a + step * da, b + step * db, new
        if abs(da) + abs(db) < 1e-8:
            break
    if b < 0:   # no skill (or worse): the share sold, whatever the raw chance
        b = 0.0
        tw = sum(w for _, _, w in pts)
        share = min(max(sum(w * y for _, y, w in pts) / tw, 1e-4), 1 - 1e-4)
        a = sm.logit(share)
    return a, b


def platt_points(ab: tuple[float, float]) -> list[tuple[float, float]]:
    a, b = ab
    return [(x, sm.logistic(a + b * sm.logit(x))) for x in PLATT_GRID]


def fit_map(method: str, cases: list) -> sm.Recal | None:
    if method == "isotonic":
        pts = sm.isotonic_fit(cases)
        return sm.Recal(pts) if pts else None
    if method == "platt":
        ab = platt_fit(cases)
        return sm.Recal(platt_points(ab)) if ab else None
    return None


# ---------------------------------------------------------------- scores
def brier(pairs: list[tuple[float, float]]) -> float | None:
    return sum((p - y) ** 2 for p, y in pairs) / len(pairs) if pairs else None


def ece(pairs: list[tuple[float, float]], bins: int = 10) -> float | None:
    if not pairs:
        return None
    acc = [[0, 0.0, 0.0] for _ in range(bins)]
    for p, y in pairs:
        b = acc[min(int(p * bins), bins - 1)]
        b[0] += 1
        b[1] += p
        b[2] += y
    n = len(pairs)
    return sum(c / n * abs(sp / c - sy / c) for c, sp, sy in acc if c)


def tier_of(daily: float | None) -> str:
    d = daily or 0.0
    for lo, hi, name in TIERS:
        if lo <= d < hi:
            return name
    return TIERS[-1][2]


def grade_of(e: float | None, n: int) -> str:
    if e is not None and n >= GRADE_MIN_A and e <= GRADE_ECE_A:
        return "A"
    if e is not None and n >= GRADE_MIN_B and e <= GRADE_ECE_B:
        return "B"
    return "C"


# ---------------------------------------------------------------- the cases
def load(conn, region: str, scope: str) -> list[dict]:
    """The replayed auctions grouped by case: {at, item, x, p: {h: p}, y: {h: y}}."""
    try:
        rows = conn.execute(
            "SELECT case_no, at, item_id, horizon, p, y, ahead, qty, daily, r"
            " FROM kpi_calib_cases WHERE region=? AND scope=?", (region, scope)).fetchall()
    except sqlite3.OperationalError:
        return []
    out: dict = {}
    for n, (case_no, at, item, h, p, y, ahead, qty, daily, r) in enumerate(rows):
        key = case_no if case_no is not None else -1 - n
        c = out.get(key)
        if c is None:
            x = survival.features(ahead, qty, daily, r) if daily is not None else None
            c = out[key] = {"at": at, "item": item, "x": x, "daily": daily, "p": {}, "y": {}}
        c["p"][h] = p
        c["y"][h] = y
    return list(out.values())


def split(cases: list[dict]) -> tuple[list[dict], list[dict]]:
    """(older, newest HOLDOUT_SHARE). Cases with no time are always fitted on."""
    timed = sorted((c for c in cases if c["at"] is not None), key=lambda c: c["at"])
    k = int(len(timed) * HOLDOUT_SHARE)
    if k <= 0:
        return list(cases), []
    test = timed[-k:]
    ids = {id(c) for c in test}
    return [c for c in cases if id(c) not in ids], test


def _flat(cases: list[dict], h: int) -> list[tuple[float, float, float]]:
    return [(c["p"][h], c["y"][h], 1.0) for c in cases if h in c["p"]]


def _surv_cases(cases: list[dict]) -> list:
    return [(c["x"], c["y"], 1.0) for c in cases if c["x"] is not None]


# ---------------------------------------------------------------- the decision
class Choice:
    def __init__(self):
        self.method = "isotonic"
        self.recal: dict = {}          # horizon -> Recal fitted on every case
        self.hazard: survival.Hazard | None = None
        self.scores: dict = {}         # (h, name) -> (brier, ece, cases)
        self.tiers: dict = {}          # tier -> (grade, ece, cases)
        self.reason = ""


def choose(cases: list[dict], own: dict | None = None, min_cases: float = 0) -> Choice:
    """Steps above. own: {horizon: [(p, y, w)]} of your own auctions (added
    to every fit, never kept aside: they are few)."""
    own = own or {}
    ch = Choice()
    train, test = split(cases)
    # 1. scores on the kept cases
    names = list(METHODS)
    haz_train = survival.fit(_surv_cases(train)) if SURVIVAL_MODE else None
    if haz_train is not None:
        names.append("survival")
    preds: dict = {n: [] for n in names}   # name -> [(p, y, daily)]
    for h in sm.HORIZONS:
        fit_on = _flat(train, h) + own.get(h, [])
        maps = {m: fit_map(m, fit_on) for m in ("isotonic", "platt")}
        for c in test:
            if h not in c["p"]:
                continue
            p, y = c["p"][h], c["y"][h]
            preds["raw"].append((h, p, y, c["daily"]))
            for m, rc in maps.items():
                preds[m].append((h, rc(p) if rc else p, y, c["daily"]))
            if haz_train is not None:
                q = haz_train.prob(c["x"], h) if c["x"] is not None else p
                preds["survival"].append((h, q, y, c["daily"]))
    for name, v in preds.items():
        for h in (*sm.HORIZONS, 0):
            pairs = [(p, y) for hh, p, y, _d in v if h in (0, hh)]
            if pairs:
                ch.scores[(h, name)] = (brier(pairs), ece(pairs), len(pairs))
    enough = len(test) >= HOLDOUT_MIN
    # 2. the correction
    total = {n: ch.scores.get((0, n), (None,))[0] for n in names}
    if CALIB_METHOD == 3:
        if enough:
            best = min(METHODS, key=lambda n: (total[n] if total[n] is not None else 9, n))
            ch.method = "none" if best == "raw" else best
            ch.reason = "lowest Brier score on the kept cases"
        else:
            ch.method = "platt"
            ch.reason = f"fewer than {HOLDOUT_MIN} kept cases: the steadier Platt map"
    else:
        ch.method = ("none", "isotonic", "platt")[min(max(int(CALIB_METHOD), 0), 2)]
        ch.reason = "set in Settings"
    # 3. the hazard model
    chosen = "raw" if ch.method == "none" else ch.method
    if SURVIVAL_MODE == 2 or (SURVIVAL_MODE == 1 and enough and total.get("survival") is not None
                              and total.get(chosen) is not None
                              and total["survival"] < total[chosen]):
        ch.hazard = survival.fit(_surv_cases(cases))
    # 4. fitted again on everything
    if ch.method != "none":
        for h in sm.HORIZONS:
            allc = _flat(cases, h) + own.get(h, [])
            if sum(w for _, _, w in allc) >= min_cases and len(allc) >= 10:
                rc = fit_map(ch.method, allc)
                if rc is not None:
                    ch.recal[h] = rc
    # 5. grades by measured accuracy (the predictor in use, kept cases)
    used = "survival" if ch.hazard is not None else chosen
    by_tier: dict = {}
    for _h, p, y, daily in preds.get(used, []):
        by_tier.setdefault(tier_of(daily), []).append((p, y))
    for _lo, _hi, name in TIERS:
        pairs = by_tier.get(name, [])
        e = ece(pairs)
        ch.tiers[name] = (grade_of(e, len(pairs)), e, len(pairs))
    return ch


def write(conn, region: str, scope: str, ch: Choice, now: int) -> None:
    rows = [(region, scope, "holdout", f"{h}h {n}" if h else f"all {n}", c, b, e, None, now)
            for (h, n), (b, e, c) in sorted(ch.scores.items())]
    rows.append((region, scope, "holdout", "choice", None, None, None, json.dumps({
        "calibration": ch.method, "survival": ch.hazard is not None, "why": ch.reason,
        "hazard": ch.hazard.to_json() if ch.hazard else None}), now))
    rows += [(region, scope, "grade_tier", name, n, e, None, json.dumps({"grade": g}), now)
             for name, (g, e, n) in ch.tiers.items()]
    try:
        with conn:
            conn.execute("DELETE FROM kpi_checks WHERE region=? AND scope=? AND kind IN"
                         " ('holdout', 'grade_tier')", (region, scope))
            conn.executemany(
                "INSERT INTO kpi_checks (region, scope, kind, part, cases, value, value2,"
                " detail, computed_at) VALUES (?,?,?,?,?,?,?,?,?)", rows)
    except sqlite3.OperationalError:
        pass


def tier_grades(conn, region: str, scope: str) -> dict:
    """{tier: grade} last stored for a market."""
    try:
        return {part: json.loads(d or "{}").get("grade", "C") for part, d in conn.execute(
            "SELECT part, detail FROM kpi_checks WHERE region=? AND scope=?"
            " AND kind='grade_tier'", (region, scope))}
    except (sqlite3.OperationalError, ValueError):
        return {}


def report(conn, region: str, scope: str) -> dict:
    """For the Checks of the method page: {"choice": {...}, "scores": [...], "tiers": [...]}."""
    out: dict = {"choice": {}, "scores": [], "tiers": []}
    try:
        for kind, part, n, v, v2, d in conn.execute(
                "SELECT kind, part, cases, value, value2, detail FROM kpi_checks WHERE"
                " region=? AND scope=? AND kind IN ('holdout', 'grade_tier')", (region, scope)):
            if kind == "holdout" and part == "choice":
                out["choice"] = json.loads(d or "{}")
            elif kind == "holdout":
                out["scores"].append({"part": part, "cases": n, "brier": v, "ece": v2})
            else:
                out["tiers"].append({"tier": part, "cases": n, "ece": v,
                                     "grade": json.loads(d or "{}").get("grade")})
    except (sqlite3.OperationalError, ValueError):
        pass
    return out


def combine_grades(old: str, measured: str) -> str:
    """GRADE_MODE: which grade an item shows."""
    if GRADE_MODE == 0:
        return old
    if GRADE_MODE == 1:
        return measured
    return max(old or "C", measured or "C")   # 'C' > 'B' > 'A': the lower grade
