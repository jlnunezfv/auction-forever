"""Quant review 5: a discrete-time hazard model of the time to sell
(Formulas & methodology, section 16).

The queue model of sellmodel.py counts past windows. This model learns the
chance to sell straight from what happened to replayed auctions (the cases
of analysis.calibrate), with the time cut in the listing steps of the game:

    intervals j = (0, 2], (2, 8], (8, 24] hours
    hazard  h_j(x) = logistic(a_j + b_need x_need + b_price x_price + b_vol x_vol)
    P(sold within H) = 1 - prod over the intervals up to H of (1 - h_j)

(a part of an interval counts as (1 - h_j) ^ share of it). The features:

    x_need  = ln((units ahead + stack + 1) / (units sold per day + 1))
    x_price = ln(price / P50), kept within ln 0.2 .. ln 5
    x_vol   = ln(1 + units sold per day)

Censoring: an auction cancelled before a horizon stops counting there; an
"unknown" end counts with its chance to have sold (p_sold) as a soft label.
Fitted by weighted logistic regression (Newton / IRLS, pure Python) with a
small ridge; b_need and b_price must not be positive (more units ahead or a
dearer price never sell faster): a positive one is fixed at 0 and the rest
fitted again. So the chance never rises with the price, as the price search
needs.
"""

from __future__ import annotations

import math

INTERVALS = ((0, 2), (2, 8), (8, 24))
RIDGE = 1.0               # L2 penalty on the slopes (not the intercepts)
MIN_CASES = 60            # replayed auctions needed to fit
NAMES = ("a_0_2h", "a_2_8h", "a_8_24h", "b_need", "b_price", "b_vol")
NEGATIVE = (3, 4)         # slopes that must be <= 0


def features(ahead: float, qty: float, daily: float, r: float) -> tuple[float, float, float]:
    daily = max(daily or 0.0, 0.0)
    need = math.log((max(ahead or 0.0, 0.0) + max(qty or 1.0, 1.0) + 1) / (daily + 1))
    price = math.log(min(max(r or 1.0, 0.2), 5.0))
    return need, price, math.log1p(daily)


def _logistic(x: float) -> float:
    if x >= 0:
        return 1 / (1 + math.exp(-x))
    e = math.exp(x)
    return e / (1 + e)


class Hazard:
    """The fitted coefficients (NAMES) and the chance of a sale in time."""
    __slots__ = ("coef", "cases")

    def __init__(self, coef: list[float], cases: int = 0):
        self.coef = list(coef)
        self.cases = cases

    def hazards(self, x: tuple) -> list[float]:
        c = self.coef
        lin = c[3] * x[0] + c[4] * x[1] + c[5] * x[2]
        return [_logistic(c[j] + lin) for j in range(len(INTERVALS))]

    def prob(self, x: tuple, hours: float) -> float:
        surv = 1.0
        for (lo, hi), h in zip(INTERVALS, self.hazards(x)):
            if hours <= lo:
                break
            share = min(1.0, (hours - lo) / (hi - lo))
            surv *= (1 - h) ** share
        if hours > INTERVALS[-1][1]:   # beyond 24 h: the last hazard goes on
            h = self.hazards(x)[-1]
            span = INTERVALS[-1][1] - INTERVALS[-1][0]
            surv *= (1 - h) ** ((hours - INTERVALS[-1][1]) / span)
        return 1 - surv

    def to_json(self) -> dict:
        return {"coef": dict(zip(NAMES, self.coef)), "cases": self.cases}


def person_periods(cases: list[tuple[tuple, dict, float]]) -> list[tuple[int, tuple, float, float]]:
    """cases: (features, {horizon: y in [0, 1]}, weight). Returns rows
    (interval, features, y, weight): in each interval the auction was
    watched, the share that sold in it (event, y = 1) and the share still
    unsold at its end (y = 0)."""
    out = []
    ends = [hi for _lo, hi in INTERVALS]
    for x, ys, w in cases:
        prev = 0.0
        for j, end in enumerate(ends):
            if end not in ys:
                break                     # censored: not watched to the end of it
            y = min(max(ys[end], prev), 1.0)
            if prev >= 1.0:
                break
            event = y - prev
            if event > 0:
                out.append((j, x, 1.0, w * event))
            if 1 - y > 0:
                out.append((j, x, 0.0, w * (1 - y)))
            prev = y
    return out


def _solve(a: list[list[float]], b: list[float]) -> list[float] | None:
    """Gaussian elimination with partial pivoting (small systems)."""
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(m[r][col]))
        if abs(m[piv][col]) < 1e-12:
            return None
        m[col], m[piv] = m[piv], m[col]
        for r in range(n):
            if r != col and m[r][col]:
                f = m[r][col] / m[col][col]
                for c in range(col, n + 1):
                    m[r][c] -= f * m[col][c]
    return [m[i][n] / m[i][i] for i in range(n)]


def _irls(rows, fixed: set, iters: int = 40) -> list[float]:
    k = len(NAMES)
    free = [i for i in range(k) if i not in fixed]
    coef = [0.0] * k
    for _ in range(iters):
        g = [0.0] * k
        hm = [[0.0] * k for _ in range(k)]
        for j, x, y, w in rows:
            z = [0.0, 0.0, 0.0, x[0], x[1], x[2]]
            z[j] = 1.0
            p = _logistic(sum(c * v for c, v in zip(coef, z)))
            r = w * (y - p)
            s = w * p * (1 - p)
            for a in free:
                if z[a]:
                    g[a] += r * z[a]
                    for b in free:
                        if z[b]:
                            hm[a][b] += s * z[a] * z[b]
        for a in free:
            if a >= len(INTERVALS):
                g[a] -= RIDGE * coef[a]
                hm[a][a] += RIDGE
            hm[a][a] += 1e-9
        step = _solve([[hm[a][b] for b in free] for a in free], [g[a] for a in free])
        if step is None:
            break
        big = max(abs(s) for s in step) if step else 0.0
        scale = 1.0 if big <= 5 else 5 / big
        for a, s in zip(free, step):
            coef[a] += s * scale
        if big < 1e-7:
            break
    return coef


def fit(cases: list[tuple[tuple, dict, float]]) -> Hazard | None:
    """The model from (features, {horizon: y}, weight) cases, or None when
    there are fewer than MIN_CASES."""
    if len(cases) < MIN_CASES:
        return None
    rows = person_periods(cases)
    if not rows:
        return None
    fixed: set = set()
    coef = _irls(rows, fixed)
    for _ in range(len(NEGATIVE)):
        bad = [i for i in NEGATIVE if i not in fixed and coef[i] > 0]
        if not bad:
            break
        fixed |= set(bad)
        coef = _irls(rows, fixed)
    if any(math.isnan(c) or math.isinf(c) for c in coef):
        return None
    return Hazard(coef, len(cases))
