"""Sell-time model: the best price to sell within 2, 8 and 24 hours at 80 %
(Formulas & methodology (methodology.py) section 12), and the time patterns of an item (12.8).

With a commodity auction house a stack of q units posted at price p is
bought once buyers have taken every unit listed cheaper, plus the stack.
Competitors keep posting while it waits; units posted below p jump the
queue. So, for a horizon of H hours,

    sold within H  <=>  D_H - C_H(p) >= A(p) + q

A(p) = units listed now below p, D_H = genuine units bought in the next H
hours, C_H(p) = new units posted below p in those hours. D and C are taken
together from past windows of H hours that started at about the same hour
of the day (busy hours bring both more buyers and more sellers), recent
windows weighing more. P(p, q, H) is the weighted share of windows where the
stack would have sold.

Posted units are stored by relative price r = unit price / P50 of the item
at the time (in 2 % steps), so the model follows a market whose price moved.
"""

from __future__ import annotations

import math
import random
from bisect import bisect_left, bisect_right
from dataclasses import dataclass, field
from datetime import datetime
from itertools import compress
from operator import mul as _mul, sub as _sub

HORIZONS = (2, 8, 24)
TARGET = 0.80            # the user's chance: 80 %
STRICT_TARGET = 0.85     # used where the 80 % was too optimistic (calibration, 12.3)
ENGINE_DAYS = 28
HALF_LIFE_H = 7 * 24     # weight of a window halves every 7 days
MIN_WINDOWS = 20
HOUR_SPREAD = 1          # windows start within +-1 hour of the current hour
MIN_COVERAGE = 0.8       # share of the hours of a window with a scan
K_SHRINK = 20            # 12.1: strength of the faction prior for thin houses
R_STEP = math.log(1.02)  # relative price steps of posted units
R_MAX = 2.0              # posts above 2 x P50 never compete
LISTINGS = (2, 8, 24)    # listing durations seen on WoW: Forever (hours)
CUT_FACTION = 0.05
CUT_NEUTRAL = 0.15
INTERVAL_Z = 1.28        # width of the price interval (1.28 = 80 %)
EV_PER_HOUR = True       # also find the price with the most gold per hour (12.9)
# 12.2c: the live order book bounds the price from below. Below the cheapest
# competing listing every price has the same place in the queue (first), so a
# lower price only buys protection against later undercuts, at a large cost.
MARKET_FLOOR = True      # never price far below the cheapest competing listing
MAX_UNDERCUT = 0.0       # at most this share below it (0 = 1 copper below)
BAIT_SKIP = 0.10         # cheapest units ignored as bait: this share of a day of sales
FOLLOW_MARKET_UP = True  # allow prices above P90 when the cheapest listing is dearer
TOP_OF_QUEUE = True      # nothing reaches the chance: post first in the queue anyway
# 2026-12 review (P2): limits on the two fallbacks above
FOLLOW_UP_LIMIT = 1.0    # follow a dearer market at most this share above P90 (0 = no limit)
QUEUE_TOP_MIN_CHANCE = 0.25  # first in the queue only when it still sells with this chance
# 2026-12 review (P4): what decides "do not post now"
FLOOR_RULE = False       # wait under the min price (P25 of the sales)
RESERVE_RULE = True      # wait under the reserve price (what holding is worth, selltiming)
# 2026-12 review (P5): the one recommended price
OBJECTIVE = 2            # 0 = chance aimed at, 1 = most gold per hour, 2 = balanced
# quant review 4, balanced: most gold per hour among the (price, listing time)
# that sell within that listing time with at least this chance
MIN_CHANCE_2H = 0.25
MIN_CHANCE_8H = 0.40
MIN_CHANCE_24H = 0.60


def min_chances() -> dict:
    return {2: MIN_CHANCE_2H, 8: MIN_CHANCE_8H, 24: MIN_CHANCE_24H}
# 2026-12 review (F3): what unsold units are worth (flips, My flips, Portfolio)
LIQ_DAYS = 3.0           # units a usual day of sales takes in this many days sell at the 24 h price
LIQ_EXTRA = 0.85         # the units beyond them: this share of the min price


def r_bucket(price: float, p50: float) -> int:
    """Relative price step of `price` against `p50` (0 = at P50)."""
    return int(math.floor(math.log(max(price, 1) / p50) / R_STEP))


def r_bucket_max() -> int:
    return int(math.floor(math.log(R_MAX) / R_STEP))


def listing_hours(horizon: float) -> int:
    """Shortest listing duration that lasts the whole horizon."""
    return next((h for h in LISTINGS if h >= horizon), LISTINGS[-1])


def cut_of(faction: str | None) -> float:
    return CUT_NEUTRAL if (faction or "") in ("neutral", "") else CUT_FACTION


def shrink(x_house, n: float, x_faction, k: float | None = None):
    """12.1: (n x_house + K x_faction) / (n + K); either may be missing."""
    k = K_SHRINK if k is None else k
    if x_house is None:
        return x_faction if n == 0 else None
    if x_faction is None:
        return x_house
    return (n * x_house + k * x_faction) / (n + k)


def shrink_price(x_house, n: float, x_faction, k: float | None = None):
    """Same on log price, for percentiles."""
    k = K_SHRINK if k is None else k
    if not x_house or not x_faction:
        return x_house
    w = n / (n + k)
    return int(round(math.exp(w * math.log(x_house) + (1 - w) * math.log(x_faction))))


def weighted_quantile(pairs: list[tuple[float, float]], q: float) -> float | None:
    """Value at cumulative weight share q of (value, weight) pairs."""
    pairs = sorted(pairs)
    return _quantile(pairs, sum(w for _, w in pairs), q)


def _quantile(pairs: list[tuple[float, float]], total: float, q: float) -> float | None:
    """weighted_quantile of pairs already sorted, `total` the sum of their weights."""
    if total <= 0:
        return None
    cum = 0.0
    for v, w in pairs:
        cum += w
        if cum >= q * total - 1e-12:
            return v
    return pairs[-1][0]


def logit(p: float) -> float:
    p = min(max(p, 1e-4), 1 - 1e-4)
    return math.log(p / (1 - p))


def logistic(x: float) -> float:
    if x >= 0:
        return 1 / (1 + math.exp(-x))
    e = math.exp(x)
    return e / (1 + e)


class Recal:
    """A non-decreasing map of chances fitted by isotonic regression (12.3):
    points (raw chance, real share sold), linear in between."""
    __slots__ = ("xs", "ys")

    def __init__(self, points: list[tuple[float, float]]):
        pts = sorted(points)
        self.xs = [x for x, _ in pts]
        self.ys = [y for _, y in pts]

    def __call__(self, p: float) -> float:
        xs, ys = self.xs, self.ys
        if not xs:
            return p
        if p <= xs[0]:
            return ys[0] if xs[0] <= 0 else ys[0] * p / xs[0] if xs[0] else ys[0]
        if p >= xs[-1]:
            return ys[-1] if xs[-1] >= 1 else ys[-1] + (1 - ys[-1]) * (p - xs[-1]) / (1 - xs[-1])
        i = bisect_right(xs, p)
        x0, x1, y0, y1 = xs[i - 1], xs[i], ys[i - 1], ys[i]
        return y0 + (y1 - y0) * (p - x0) / (x1 - x0) if x1 > x0 else y1


def isotonic_fit(cases: list[tuple[float, float, float]], bins: int = 20
                 ) -> list[tuple[float, float]]:
    """Pool-adjacent-violators on (raw chance, outcome 0/1, weight), first
    grouped into `bins` equal-weight bins. Returns the points of a Recal."""
    cases = sorted(c for c in cases if c[2] > 0)
    if not cases:
        return []
    total = sum(w for _, _, w in cases)
    groups = []   # [sum w x, sum w y, sum w]
    step = total / bins
    acc = [0.0, 0.0, 0.0]
    for x, y, w in cases:
        acc[0] += w * x
        acc[1] += w * y
        acc[2] += w
        if acc[2] >= step:
            groups.append(acc)
            acc = [0.0, 0.0, 0.0]
    if acc[2] > 0:
        groups.append(acc)
    blocks: list = []  # [sum wx, sum wy, sum w]
    for g in groups:
        blocks.append(list(g))
        while len(blocks) > 1 and blocks[-2][1] / blocks[-2][2] > blocks[-1][1] / blocks[-1][2]:
            b = blocks.pop()
            for j in range(3):
                blocks[-1][j] += b[j]
    return [(b[0] / b[2], b[1] / b[2]) for b in blocks]


def daily_demand(demand: dict, hour: int, days: int = 7) -> float:
    """Units bought per day in the `days` days before `hour` (quant review 5)."""
    get = demand.get
    return sum(get(h, 0.0) for h in range(hour - days * 24, hour)) / days


# ---------------------------------------------------------------- the data of one item
@dataclass
class Series:
    """What the model needs about one item in one house."""
    demand: dict = field(default_factory=dict)  # absolute hour -> genuine units bought
    posts: dict = field(default_factory=dict)   # absolute hour -> {r bucket: units}
    covered: frozenset = frozenset()            # hours with a scan of the house
    now_hour: int = 0                           # hour of the latest scan
    first_hour: int | None = None               # first covered hour (min(covered) if None)
    # windows already worked out, by length and start (see windows()); share
    # it only between Series with the same demand, posts and covered
    memo: dict = field(default_factory=dict, compare=False, repr=False)


class _History:
    """Running totals of one item's hours, shared by all its windows: units
    bought and hours with a scan added up hour by hour (from `lo`), and the
    posts in time order, added up per price step on first use. Any window is
    then a difference of two totals instead of a sum over its hours.

    The totals below a price step only change at the steps that hold posts,
    so they are kept by rank(): the number of those steps under it. Two
    prices with no posts between them share the same totals."""
    __slots__ = ("lo", "hi", "dem", "cov", "ev_hours", "ev_rbs", "ev_units", "_below", "_net",
                 "_steps", "_ev_at", "plain")

    def __init__(self, series: Series, lo: int, hi: int):
        self.lo, self.hi = lo, hi
        demand_get, covered = series.demand.get, series.covered
        dem, cov = [0.0], [0]
        d = c = 0
        for h in range(lo, hi):
            d += demand_get(h, 0.0)
            if h in covered:
                c += 1
            dem.append(d)
            cov.append(c)
        self.dem, self.cov = dem, cov
        events = sorted((h, rb, u) for h, p in series.posts.items() if lo <= h < hi
                        for rb, u in p.items())
        self.ev_hours = [h for h, _, _ in events]
        self.ev_rbs = [rb for _, rb, _ in events]
        self.ev_units = [u for _, _, u in events]
        self._below: dict = {}
        self._net: dict = {}
        self._steps = sorted(set(self.ev_rbs))
        self._ev_at: list | None = None
        # no negative units: the totals never fall, a window never needs max(0, ...)
        self.plain = not events or min(self.ev_units) >= 0

    def rank(self, rb: int) -> int:
        """How many of the price steps with posts are below `rb`."""
        return bisect_left(self._steps, rb)

    def ev_at(self) -> list[int]:
        """ev_at[k] = number of posts before the hour lo + k (the place of a
        window's start and end in the totals of below())."""
        at = self._ev_at
        if at is None:
            at = self._ev_at = []
            n = 0
            ev_hours, total = self.ev_hours, len(self.ev_hours)
            for h in range(self.lo, self.hi + 1):
                while n < total and ev_hours[n] < h:
                    n += 1
                at.append(n)
        return at

    def net(self, rb: int) -> list[float]:
        """net[k] = units bought minus units posted at a price step below
        `rb`, added up over the hours lo .. lo + k - 1 (the units that reach
        a stack at that step, hour by hour: 13.1 eta)."""
        rank = bisect_left(self._steps, rb)
        net = self._net.get(rank)
        if net is None:
            lo = self.lo
            posted = [0.0] * (self.hi - lo)
            for h, b, u in zip(self.ev_hours, self.ev_rbs, self.ev_units):
                if b < rb:
                    posted[h - lo] += u
            net = [0.0] * (len(posted) + 1)
            t = 0.0
            for k, (d, p) in enumerate(zip(self.dem[1:], posted), 1):
                t += p
                net[k] = d - t
            self._net[rank] = net
        return net

    def below(self, rb: int) -> list[float] | None:
        """cum[i] = units of the first i posts at a price step below `rb`
        (None when no post is below it: every total is zero)."""
        rank = bisect_left(self._steps, rb)
        if not rank:
            return None
        cum = self._below.get(rank)
        if cum is None:
            cum = [0.0]
            t = 0.0
            for b, u in zip(self.ev_rbs, self.ev_units):
                if b < rb:
                    t += u
                cum.append(t)
            self._below[rank] = cum
        return cum


def _history(series: Series, lo: int, hi: int) -> _History:
    """The running totals of `series` covering the hours [lo, hi), kept in
    series.memo (made again, wider, when a window falls outside them)."""
    hist = series.memo.get("history")
    if hist is None or lo < hist.lo or hi > hist.hi:
        if hist is not None:  # a week more back: calibration asks older ones in turn
            lo, hi = min(lo, hist.lo - 7 * 24), max(hi, hist.hi)
        hist = series.memo["history"] = _History(series, lo, hi)
    return hist


class Window:
    """One past window: its weight, the units bought and (on request) the
    units posted below a relative price step."""
    __slots__ = ("start", "weight", "demand", "scale", "_hist", "_i", "_j")

    def __init__(self, start: int, end: int, weight: float, demand: float, scale: float,
                 hist: _History):
        self.start, self.weight, self.demand = start, weight, demand
        self.scale, self._hist = scale, hist
        self._i = bisect_left(hist.ev_hours, start)
        self._j = bisect_left(hist.ev_hours, end, self._i)

    def posted_below(self, rb: int) -> float:
        cum = self._hist.below(rb)
        if cum is None:
            return 0.0
        return max(0.0, cum[self._j] - cum[self._i]) * self.scale


class Windows:
    """The past windows of one length, as columns (one value per window, in
    time order) instead of one object each: the model reads whole columns.
    Iterating gives Window objects, made on request."""
    __slots__ = ("hours", "hist", "idx", "weights", "demands", "scales", "_ev")

    def __init__(self, hours: int, hist: _History | None, idx: list, weights: list,
                 demands: list, scales: list):
        self.hours, self.hist = hours, hist
        self.idx = idx            # start hour - hist.lo
        self.weights, self.demands, self.scales = weights, demands, scales
        self._ev: tuple | None = None

    def __len__(self) -> int:
        return len(self.idx)

    def __iter__(self):
        hist, hours = self.hist, self.hours
        for i, w, d, s in zip(self.idx, self.weights, self.demands, self.scales):
            start = hist.lo + i
            yield Window(start, start + hours, w, d, s, hist)

    def __getitem__(self, n):
        return list(self)[n]

    def left(self, rb: int) -> list[float]:
        """D - C(p) of every window: the units bought minus the units posted
        below the price step `rb` (the same list as demands when none was)."""
        hist = self.hist
        cum = hist.below(rb) if hist is not None else None
        if cum is None:
            return self.demands
        ev = self._ev
        if ev is None:
            at, hours = hist.ev_at(), self.hours
            ev = self._ev = ([at[i] for i in self.idx], [at[i + hours] for i in self.idx])
        get = cum.__getitem__
        posted = map(_sub, map(get, ev[1]), map(get, ev[0]))
        if not hist.plain:
            posted = [x if x > 0.0 else 0.0 for x in posted]
        return list(map(_sub, self.demands, map(_mul, posted, self.scales)))


_WEIGHTS: dict = {}  # half-life -> [weight of a window that started k hours ago]


def _weights(upto: int) -> list[float]:
    table = _WEIGHTS.get(HALF_LIFE_H)
    if table is None or len(table) <= upto:
        if len(_WEIGHTS) > 8:
            _WEIGHTS.clear()
        table = _WEIGHTS[HALF_LIFE_H] = [0.5 ** (k / HALF_LIFE_H) for k in range(upto + 200)]
    return table


def windows(series: Series, hours: int, all_hours: bool = False,
            at_least: int = 0) -> Windows:
    """Past windows of `hours` hours inside the last ENGINE_DAYS days that
    start within +-HOUR_SPREAD of the current hour of the day (every hour
    with all_hours) and ended before the latest scan. Each window is the
    difference of two running totals (_History), kept in series.memo and
    shared by every model of the same item (the shifted ones of 13.2 and the
    past ones of calibration). at_least: no windows at all when fewer than
    that many could exist (the caller would not use them)."""
    now = series.now_hour
    last_start = now - hours  # the window [start, start + hours) is over
    first = now - ENGINE_DAYS * 24
    first_cov = series.first_hour if series.first_hour is not None else (
        min(series.covered) if series.covered else first)
    first = max(first, first_cov)
    if first > last_start:
        return Windows(hours, None, [], [], [], [])
    if all_hours:
        hour_starts: list | range = range(first, last_start + 1)
    else:
        # oldest day first: already in time order unless the spread wraps a day
        spread = range(-HOUR_SPREAD, HOUR_SPREAD + 1)
        hour_starts = [h for d in range(min(ENGINE_DAYS, (now - first + HOUR_SPREAD) // 24),
                                        -1, -1)
                       for o in spread if first <= (h := now - 24 * d + o) <= last_start]
        if HOUR_SPREAD >= 12:
            hour_starts.sort()
    if len(hour_starts) < at_least:
        return Windows(hours, None, [], [], [], [])
    # one day more than needed: the models shifted up to 21 hours back
    # (13.2) then use the same totals
    hist = _history(series, max(first_cov, first - 24), now)
    dem, cov, lo = hist.dem, hist.cov, hist.lo
    starts = [h - lo for h in hour_starts]
    need = MIN_COVERAGE * hours
    kept = [(i, have) for i in starts if (have := cov[i + hours] - cov[i]) >= need]
    idx = [i for i, _ in kept]
    scales = [hours / have for _, have in kept]
    age = now - lo
    table = _weights(age)
    weights = [table[age - i] for i in idx]
    demands = [(x if (x := dem[i + hours] - dem[i]) > 0.0 else 0.0) * s
               for i, s in zip(idx, scales)]
    return Windows(hours, hist, idx, weights, demands, scales)


@dataclass
class Book:
    """The order book now: sorted prices and units cheaper than each."""
    prices: list
    below: list   # below[i] = units listed at prices[:i]

    @classmethod
    def of(cls, book: dict) -> "Book":
        prices = sorted(p for p, u in book.items() if u > 0)
        below = [0]
        for p in prices:
            below.append(below[-1] + book[p])
        return cls(prices, below)

    def ahead(self, price: float, exclude: dict | None = None) -> float:
        """Units bought before a stack posted at `price`: every unit listed
        cheaper, and at the same price (posted earlier)."""
        units = self.below[bisect_right(self.prices, price)]
        if exclude:
            units -= sum(u for p, u in exclude.items() if p <= price)
        return max(0, units)

    def wall(self) -> tuple[int | None, int | None]:
        """(units at the lowest price, gap to the 2nd price level)."""
        if not self.prices:
            return None, None
        units = self.below[1]
        gap = self.prices[1] / self.prices[0] - 1 if len(self.prices) > 1 else None
        return units, gap


class Model:
    """P(p, q, H) for one item in one house (see the module text)."""

    def __init__(self, series: Series, book: Book, p50: float):
        self.series = series
        self.book = book
        self.p50 = p50
        self._windows: dict = {}
        self._total: dict = {}    # horizon -> sum of the window weights
        self._left: dict = {}     # (horizon, rank of the price step) -> [D - C(p)]
        self._eta: dict = {}      # (horizon, units needed, rank of the price step) -> eta
        self._raw: dict = {}      # (price, stack, horizon) -> raw_prob without exclude
        self._reach: dict = {}    # (horizon, rank of the price step) -> best total per window
        self._sorted: dict = {}   # horizon -> (windows by units bought, sum of weights)
        self._low: tuple | None = None  # market_low() and the settings it was made with
        self.grade_c: dict = {}   # horizon -> True when too few windows
        # 12.3 / 12.10: corrections from what really sold. recal: {horizon:
        # Recal} (isotonic map of the raw chance), offset: log-odds added
        # after it (from the user's own results, market + item).
        self.recal: dict = {}
        self.offset: float = 0.0
        # quant review 5: the hazard model (survival.Hazard) used instead of
        # the queue model when it proved better out of sample (holdout.py)
        self.survival = None
        self._daily: float | None = None
        # 13.2: a model shifted to a later start hour keeps the market floor
        # of now (same order book), set here so it is not computed again
        self.fixed_low: int | None = None

    def windows(self, hours: int) -> Windows:
        ws = self._windows.get(hours)
        if ws is None:
            ws = windows(self.series, hours, at_least=MIN_WINDOWS)
            if len(ws) < MIN_WINDOWS:
                ws = windows(self.series, hours, all_hours=True)
            self.grade_c[hours] = len(ws) < MIN_WINDOWS
            self._windows[hours] = ws
        return ws

    def enough(self, hours: int) -> bool:
        self.windows(hours)
        return not self.grade_c[hours]

    def raw_prob(self, price: float, qty: float, hours: int,
                 exclude: dict | None = None) -> float:
        """The share of past windows (weighted) where the stack would have sold."""
        if not exclude:
            # the same price is asked again and again (binary searches, gold
            # per hour, the recommended price): about half the calls
            key = (price, qty, hours)
            p = self._raw.get(key)
            if p is None:
                p = self._raw[key] = self._raw_prob(price, qty, hours, exclude)
            return p
        return self._raw_prob(price, qty, hours, exclude)

    def _raw_prob(self, price: float, qty: float, hours: int,
                  exclude: dict | None) -> float:
        total = self._total.get(hours)
        if total is None:
            total = self._total[hours] = sum(self.windows(hours).weights)
        if not total:
            return 0.0
        need = self.book.ahead(price, exclude) + qty
        ws = self._windows[hours]
        left = self.left(hours, r_bucket(price, self.p50))
        # A window sold when D - C(p) >= need (then D >= need too: C(p) >= 0).
        # The weights of those windows, added up in time order.
        ok = sum(compress(ws.weights, map(float(need).__le__, left)))
        return ok / total

    def left(self, hours: int, rb: int) -> list[float]:
        """D - C(p) of every window of the horizon for the price step `rb`.
        It depends only on the posts below the step: kept by the rank of the
        step among the steps with posts, for the next prices that share it
        (the binary searches ask many)."""
        ws = self.windows(hours)
        if ws.hist is None:
            return ws.demands
        key = (hours, ws.hist.rank(rb))
        left = self._left.get(key)
        if left is None:
            left = self._left[key] = ws.left(rb)
        return left

    def adjust(self, p: float, hours: int) -> float:
        """The raw chance corrected by calibration (isotonic) and own results."""
        rc = self.recal.get(hours)
        if rc is not None:
            p = rc(p)
        if self.offset:
            p = logistic(logit(p) + self.offset)
        return p

    def prob(self, price: float, qty: float, hours: int, exclude: dict | None = None,
             raw: bool = False) -> float:
        if not raw and self.survival is not None and self.p50:
            p = self.survival_prob(price, qty, hours, exclude)
            return logistic(logit(p) + self.offset) if self.offset else p
        p = self.raw_prob(price, qty, hours, exclude)
        return p if raw else self.adjust(p, hours)

    def daily(self) -> float:
        if self._daily is None:
            self._daily = daily_demand(self.series.demand, self.series.now_hour)
        return self._daily

    def survival_prob(self, price: float, qty: float, hours: int,
                      exclude: dict | None = None) -> float:
        from .survival import features
        x = features(self.book.ahead(price, exclude), qty, self.daily(), price / self.p50)
        return self.survival.prob(x, hours)

    def n_eff(self, hours: int) -> float:
        """Effective number of windows: (sum w)^2 / sum w^2."""
        ws = self.windows(hours).weights
        s1 = sum(ws)
        s2 = sum(w ** 2 for w in ws)
        return s1 * s1 / s2 if s2 else 0.0

    def price_band(self, qty: float, hours: int, candidates: list[int], target: float,
                   exclude: dict | None = None) -> tuple[int | None, int | None]:
        """(low, high) prices around the price at `target`: the prices at the
        chance target +- z standard errors of a share of n_eff windows. The
        high end is what may still sell, the low end what surely sells."""
        n = self.n_eff(hours)
        if n <= 0:
            return None, None
        se = math.sqrt(max(target * (1 - target), 0.01) / n)
        lo_t = min(0.999, target + INTERVAL_Z * se)
        hi_t = max(0.01, target - INTERVAL_Z * se)
        lo = self.best_price(qty, hours, candidates, lo_t, exclude)[0]
        hi = self.best_price(qty, hours, candidates, hi_t, exclude)[0]
        return lo, hi

    def best_price(self, qty: float, hours: int, candidates: list[int], target: float,
                   exclude: dict | None = None) -> tuple[int | None, float]:
        """Highest candidate with P >= target, and its P. P never rises with
        the price, so a binary search over the sorted candidates is enough."""
        cands = sorted(set(c for c in candidates if c and c > 0))
        lo, hi, best = 0, len(cands) - 1, (None, 0.0)
        while lo <= hi:
            mid = (lo + hi) // 2
            p = self.prob(cands[mid], qty, hours, exclude)
            if p >= target:
                best = (cands[mid], p)
                lo = mid + 1
            else:
                hi = mid - 1
        return best

    def eta(self, price: float, qty: float, hours: int) -> float | None:
        """Median hours until the stack is bought, over the windows (hours
        cut at the horizon: windows that did not sell count as later)."""
        ws = self.windows(hours)
        if not ws:
            return None
        need = self.book.ahead(price) + qty
        rb = r_bucket(price, self.p50)
        hist = ws.hist
        rank = hist.rank(rb)
        key = (hours, need, rank)  # the same answer for every price of the step
        if key in self._eta:
            return self._eta[key]
        # The units that reach the stack, added up hour by hour: the first
        # hour where they cover the units ahead and the stack. Read from the
        # running totals of the item (_History.net) instead of summing the
        # hours of every window again.
        net = hist.net(rb)
        # the best total of each window, the same for every stack size asked
        reach = self._reach.get((hours, rank))
        if reach is None:
            reach = self._reach[(hours, rank)] = [max(net[i0 + 1:i0 + hours + 1])
                                                  for i0 in ws.idx]
        unsold = hours * 10
        times = []
        for i0, weight, best in zip(ws.idx, ws.weights, reach):
            target = net[i0] + need
            when = unsold
            # most windows never get there: one look at the best hour first
            if best >= target:
                for j in range(i0 + 1, i0 + hours + 1):
                    if net[j] >= target:
                        when = j - i0
                        break
            times.append((when, weight))
        median = weighted_quantile(times, 0.5)
        out = self._eta[key] = None if median is None or median > hours else float(median)
        return out

    def demand_quantiles(self, hours: int, qs=(0.1, 0.5, 0.9)) -> list[float | None]:
        done = self._sorted.get(hours)
        if done is None:  # sorted once for every share asked of the horizon
            ws = self.windows(hours)
            pairs = sorted(zip(ws.demands, ws.weights))
            done = self._sorted[hours] = (pairs, sum(w for _, w in pairs))
        return [_quantile(done[0], done[1], q) for q in qs]

    def inflow_below(self, rb: int = 0, days: int = 7) -> float | None:
        """New units per hour posted below P50 in the last `days` days, at
        the same hours of the day (+-1 h) as now."""
        s = self.series
        hours = units = 0
        for h in range(s.now_hour - days * 24, s.now_hour):
            diff = (h - s.now_hour) % 24
            if min(diff, 24 - diff) > HOUR_SPREAD or h not in s.covered:
                continue
            hours += 1
            units += sum(u for b, u in s.posts.get(h, {}).items() if b < rb)
        return units / hours if hours else None


def market_anchor(book: Book, daily_units: float | None) -> int | None:
    """12.2c: the cheapest competing price that is not bait: the price of the
    first unit after the cheapest BAIT_SKIP x (a usual day of sales) units."""
    skip = int(max(0.0, BAIT_SKIP) * (daily_units or 0.0))
    for i, price in enumerate(book.prices):
        if book.below[i + 1] > skip:
            return price
    return None


def market_low(model: "Model") -> int | None:
    """12.2c: the lowest price the model may give: the market anchor minus
    MAX_UNDERCUT (1 copper below it when 0). None when the rule is off or
    nothing is listed."""
    if not MARKET_FLOOR or not model.book.prices:
        return None
    if model.fixed_low is not None:
        return model.fixed_low
    made_with = (MAX_UNDERCUT, BAIT_SKIP)
    if model._low is not None and model._low[0] == made_with:
        return model._low[1]   # asked again for every horizon and price search
    daily = model.demand_quantiles(24, (0.5,))[0] if model.windows(24) else None
    anchor = market_anchor(model.book, daily)
    if anchor is None:
        low = None
    else:
        low = int(anchor * (1 - MAX_UNDERCUT)) if MAX_UNDERCUT > 0 else anchor - 1
        low = max(1, min(low, anchor - 1)) if anchor > 1 else 1
    model._low = (made_with, low)
    return low


def candidates(book: Book, percentiles: list, cap: int | None) -> list[int]:
    """Prices a seller would type: every price level minus 1 copper (to be
    the cheapest at that level) and the genuine sale percentiles."""
    out = [p - 1 for p in book.prices if p > 1]
    out += [int(p) for p in percentiles if p]
    if cap:
        out = [p for p in out if p <= cap]
    return out


def net_per_unit(prob: float, price: float, cut: float, deposit: float = 0.0) -> float:
    """12.2: expected net gold per unit: P p (1 - cut) - (1 - P) deposit."""
    return prob * price * (1 - cut) - (1 - prob) * deposit


@dataclass
class HorizonResult:
    hours: int
    price: int | None = None      # None = wait (nothing reaches the chance above floor)
    prob: float | None = None
    eta: float | None = None
    net: float | None = None
    listing: int = 12
    wait: bool = False
    fallback: bool = False        # too few windows: grade C
    below_floor: int | None = None  # the price that would reach the chance, under the floor
    low: int | None = None        # interval around the price (INTERVAL_Z)
    high: int | None = None
    queue_top: bool = False       # 12.2c: nothing reached the chance above the market
    #                               floor, so the price is first in the queue (prob lower)
    market_low: int | None = None  # 12.2c: lowest price allowed by the live order book
    followed_up: bool = False     # the price follows a market dearer than P90
    low_chance: bool = False      # first in the queue had less than QUEUE_TOP_MIN_CHANCE


def sell_prices(model: Model, qty: float, percentiles: dict, floor: int | None,
                cap: int | None, cut: float, target: float | None = None,
                deposit: float = 0.0, horizons=HORIZONS, light: bool = False
                ) -> dict[int, HorizonResult]:
    """The price to type for each horizon (12.2), with its interval. The live
    order book bounds it from below (12.2c): never under market_low(). light:
    the price and its chance only (no time, net or interval)."""
    target = TARGET if target is None else target
    low_ok = market_low(model)
    followed = False
    if low_ok and cap and cap < low_ok and FOLLOW_MARKET_UP:
        # the market is dearer than every recent sale: follow it, at most
        # FOLLOW_UP_LIMIT above P90 (a lone greedy listing does not set the price)
        if FOLLOW_UP_LIMIT <= 0 or low_ok <= cap * (1 + FOLLOW_UP_LIMIT):
            cap, followed = low_ok, True
        else:
            # far dearer: at most the limit, which is first in the queue anyway
            cap, followed, low_ok = int(cap * (1 + FOLLOW_UP_LIMIT)), True, None
    cands = candidates(model.book, list(percentiles.values()), cap)
    if followed and low_ok is None and cap:
        cands.append(cap)
    if low_ok:
        cands = [c for c in cands if c >= low_ok]
        if not cap or low_ok <= cap:
            cands.append(low_ok)
    out = {}
    for h in horizons:
        r = HorizonResult(h, listing=listing_hours(h), market_low=low_ok)
        if not model.enough(h):
            r.fallback = True
        price, prob = model.best_price(qty, h, cands, target)
        if price is None and low_ok and TOP_OF_QUEUE and (not cap or low_ok <= cap):
            price, prob = low_ok, model.prob(low_ok, qty, h)
            r.queue_top = True
            if prob < QUEUE_TOP_MIN_CHANCE:
                # even first in the queue it rarely sells in time: wait
                r.low_chance, r.wait, r.prob = True, True, prob
                r.queue_top = False
                out[h] = r
                continue
        r.followed_up = followed and price is not None and bool(cap) and price > (
            percentiles.get("p90") or cap)
        if price is not None and floor and price < floor:
            r.wait, r.below_floor = True, price
            r.queue_top = False
        elif price is not None:
            r.price, r.prob = price, prob
            if light:
                out[h] = r
                continue
            r.eta = model.eta(price, qty, h)
            r.net = net_per_unit(prob, price, cut, deposit)
            if not r.queue_top:
                r.low, r.high = model.price_band(qty, h, cands, target)
            for bound in (floor, low_ok):
                if r.low is not None and bound:
                    r.low = max(r.low, bound)
        else:
            r.wait = True
        out[h] = r
    return out


def sell_floor(k: dict) -> int | None:
    """P4: the lowest price worth posting at now: the reserve price (what
    holding the item is worth, selltiming.reserve_price) and/or the min
    price (P25 of the sales), as the Price algorithm tab chooses."""
    vals = []
    if FLOOR_RULE and k.get("floor_price"):
        vals.append(int(k["floor_price"]))
    if RESERVE_RULE and k.get("reserve_price"):
        vals.append(int(k["reserve_price"]))
    return max(vals) if vals else None


def liquidation_value(units: float, price_24h: float | None, floor: float | None,
                      day_demand: float | None, cut: float) -> float:
    """F3: what `units` unsold units are worth after the cut: the units a
    usual day of sales takes in LIQ_DAYS days at the 24 h price, the rest at
    LIQ_EXTRA x the min price (more than the market buys at that price)."""
    if units <= 0:
        return 0.0
    price = price_24h or floor or 0
    extra = (floor or price or 0) * LIQ_EXTRA
    if day_demand is None or day_demand <= 0:
        fast = units
    else:
        fast = min(units, LIQ_DAYS * day_demand)
    return (fast * price + (units - fast) * min(extra, price)) * (1 - cut)


@dataclass
class Recommended:
    price: int
    listing: int
    chances: dict          # horizon -> chance of this price
    rate: float | None     # net copper per hour per unit when re-posted until sold
    why: str               # chance / gold per hour / balanced


def recommend(model: Model, qty: float, res: dict, cut: float, deposit_per_hour: float,
              extra: list[int], floor: int | None, plan_hours: int = 8,
              listing: int | None = None, objective: int | None = None
              ) -> Recommended | None:
    """P3 / P5: one price to post at, as OBJECTIVE asks (or `objective`, the
    A/B arm of the item), with its chance of selling within 2, 8 and 24
    hours. res: sell_prices results by horizon."""
    goal = OBJECTIVE if objective is None else objective
    base = res.get(plan_hours) or next((r for r in res.values() if r.price), None)
    low_ok = market_low(model)
    if goal in (1, 2):
        cands = allowed([r.price for r in res.values() if r.price] + extra, floor, low_ok)
        best = gold_per_hour(model, qty, cands, cut, deposit_per_hour,
                             min_chances() if goal == 2 else None) if cands else None
        if best is not None:
            return Recommended(best.price, best.listing,
                               {h: model.prob(best.price, qty, h) for h in HORIZONS},
                               best.rate, "gold per hour" if goal == 1 else "balanced")
    if base is None or not base.price:
        return None
    return Recommended(base.price, listing or base.listing,
                       {h: model.prob(base.price, qty, h) for h in HORIZONS}, None, "chance")


def allowed(prices: list, floor: int | None, low_ok: int | None) -> list[int]:
    """The prices of a list that respect the floor (P25) and the market floor (12.2c)."""
    bound = max(floor or 0, low_ok or 0)
    return [int(p) for p in prices if p and p >= bound]


@dataclass
class GoldPerHour:
    price: int
    listing: int        # hours
    prob: float         # chance to sell in one listing
    hours: float        # expected hours of one listing (sold earlier or the whole time)
    rate: float         # expected net copper per hour per unit, re-posting until sold


def gold_per_hour(model: Model, qty: float, prices: list[int], cut: float,
                  deposit_per_hour: float = 0.0, min_chance: dict | None = None
                  ) -> GoldPerHour | None:
    """12.9: the price and listing time with the most net gold per hour when
    the stack is posted again each time it does not sell (renewal-reward:
    every listing is a cycle, the long-run rate is the expected net of a cycle
    over its expected length):

        rate(p, L) = [P p (1 - cut) - (1 - P) d L] / [P t_sold + (1 - P) L]

    P = chance to sell within L, t_sold = expected hours to sell when it
    sells, d = deposit per unit and hour (lost when it does not sell).
    min_chance: {listing hours: least chance to sell within it} (balanced)."""
    best = None
    for L in LISTINGS:
        least = max(0.02, (min_chance or {}).get(L, 0.0))
        for p in sorted(set(x for x in prices if x and x > 0)):
            prob = model.prob(p, qty, L)
            if prob < least or prob <= 0.02:
                continue
            eta = model.eta(p, qty, L)
            t_sold = eta if eta is not None else L * 0.75
            hours = prob * t_sold + (1 - prob) * L
            net = prob * p * (1 - cut) - (1 - prob) * deposit_per_hour * L
            rate = net / max(hours, 0.25)
            if best is None or rate > best.rate:
                best = GoldPerHour(p, L, prob, hours, rate)
    return best


def undercut_chance(undercut_minutes: float | None, hours: float) -> float | None:
    """Chance that a cheaper listing appears within `hours`, from the median
    minutes m between two drops of the lowest price (exponential waiting
    times with rate ln 2 / m)."""
    if not undercut_minutes or undercut_minutes <= 0:
        return None
    return 1 - math.exp(-math.log(2) / undercut_minutes * 60 * hours)


def kaplan_meier(durations: list[tuple[float, bool, float]], at: tuple = (2, 8, 24)
                 ) -> dict[float, float | None]:
    """Share sold within each time of `at` (hours) from (hours listed, sold?,
    weight): auctions that expired or were cancelled are censored, not
    failures (Kaplan-Meier: S(t) = prod over sale times t_i <= t of
    (1 - d_i / n_i))."""
    if not durations:
        return {t: None for t in at}
    events = sorted(durations)
    total = sum(w for _, _, w in events)
    at_risk = total
    surv = 1.0
    out = {}
    i = 0
    targets = sorted(at)
    ti = 0
    while i < len(events):
        t = events[i][0]
        while ti < len(targets) and targets[ti] < t:
            out[targets[ti]] = 1 - surv
            ti += 1
        d = c = 0.0
        while i < len(events) and events[i][0] == t:
            if events[i][1]:
                d += events[i][2]
            else:
                c += events[i][2]
            i += 1
        if at_risk > 0 and d:
            surv *= 1 - d / at_risk
        at_risk -= d + c
    while ti < len(targets):
        out[targets[ti]] = 1 - surv
        ti += 1
    return out


# ---------------------------------------------------------------- trends (12.6, 12.8)
def median(values: list[float]) -> float | None:
    v = sorted(values)
    n = len(v)
    if not n:
        return None
    return v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2


def theil_sen(points: list[tuple[float, float]]) -> float | None:
    """Median of the slopes between every pair of points (robust trend)."""
    if len(points) < 3:
        return None
    slopes = [(y2 - y1) / (x2 - x1) for i, (x1, y1) in enumerate(points)
              for x2, y2 in points[i + 1:] if x2 != x1]
    return median(slopes)


def trend_per_week(daily: dict[int, float], last_day: int, days: int) -> float | None:
    """Theil-Sen slope of ln(daily price) over the last `days` days, as % per
    week (0.05 = +5 % a week). Needs at least half of the days."""
    pts = [(d, math.log(v)) for d, v in daily.items() if last_day - days < d <= last_day and v]
    if len(pts) < max(3, days // 2):
        return None
    slope = theil_sen(pts)
    return math.exp(slope * 7) - 1 if slope is not None else None


def mad(values: list[float]) -> float | None:
    m = median(values)
    if m is None:
        return None
    return median([abs(v - m) for v in values])


def regime_change(daily: dict[int, float], last_day: int) -> int:
    """+1 / -1 when the 3-day median of ln(price) has been outside the median
    of the 7 days before it +- 3 MAD on the last two days (at least 24 h);
    0 otherwise."""
    def check(day: int) -> int:
        recent = [math.log(daily[d]) for d in range(day - 2, day + 1) if daily.get(d)]
        base = [math.log(daily[d]) for d in range(day - 9, day - 2) if daily.get(d)]
        if len(recent) < 2 or len(base) < 5:
            return 0
        m, spread = median(base), max(mad(base) or 0.0, 0.01)
        r = median(recent)
        return 1 if r > m + 3 * spread else (-1 if r < m - 3 * spread else 0)
    a, b = check(last_day), check(last_day - 1)
    return a if a == b else 0


def volatility_day(lo_hi: dict[int, tuple[float, float, float]]) -> float | None:
    """Median over days of (highest - lowest) / centre of the lowest price."""
    values = [(hi - lo) / c for lo, hi, c in lo_hi.values() if c and hi is not None]
    return median(values)


# ---------------------------------------------------------------- time patterns (12.8)
MIN_DAYS_HOURS = 14
MIN_DAYS_WEEKDAYS = 28
PRICE_EFFECT = 0.03
DEMAND_EFFECT = 0.15
BOOTSTRAP = 200


def _rolling_median(points: list[tuple[int, float]], half: int) -> list[float]:
    """Centred rolling median of y over +-half seconds (points sorted by t)."""
    times = [t for t, _ in points]
    out = []
    for t, _y in points:
        lo, hi = bisect_left(times, t - half), bisect_right(times, t + half)
        out.append(median([y for _, y in points[lo:hi]]))
    return out


def _bootstrap_ci(groups: dict, stat, rng: random.Random, reps: int = BOOTSTRAP):
    """90 % interval of stat(list of group values) resampling whole groups (days)."""
    keys = list(groups)
    if len(keys) < 2:
        return None, None
    values = []
    for _ in range(reps):
        sample = [v for k in (rng.choice(keys) for _ in keys) for v in groups[k]]
        s = stat(sample)
        if s is not None:
            values.append(s)
    if not values:
        return None, None
    values.sort()
    return values[int(0.05 * len(values))], values[int(0.95 * len(values)) - 1]


@dataclass
class Effect:
    key: int                # local hour 0..23 or weekday 0 (Monday)..6
    effect: float | None    # price: +0.05 = 5 % dearer than the trend; demand: +0.2 = 20 % more
    low: float | None = None
    high: float | None = None
    shown: bool = False     # repeats (interval excludes 0) and is large enough


@dataclass
class Patterns:
    days: float = 0.0
    hours: list = field(default_factory=list)        # price effect per local hour
    weekdays: list = field(default_factory=list)     # price effect per weekday
    demand_hours: list = field(default_factory=list)  # demand effect per local hour
    heat: dict = field(default_factory=dict)          # (weekday, hour) -> price effect
    note: str = ""

    def best_hours(self, n: int = 3) -> list[int]:
        shown = [e for e in self.hours if e.shown and e.effect and e.effect > 0]
        return [e.key for e in sorted(shown, key=lambda e: -e.effect)[:n]]

    def best_demand_hours(self, n: int = 3) -> list[int]:
        shown = [e for e in self.demand_hours if e.shown and e.effect and e.effect > 0]
        return [e.key for e in sorted(shown, key=lambda e: -e.effect)[:n]]

    def best_day(self) -> int | None:
        shown = [e for e in self.weekdays if e.shown and e.effect and e.effect > 0]
        return max(shown, key=lambda e: e.effect).key if shown else None


def _local(ts: int, tz=None) -> datetime:
    return datetime.fromtimestamp(ts, tz)


def patterns(prices: list[tuple[int, int]], demand: dict[int, float], tz=None,
             seed: int = 1) -> Patterns:
    """prices: (unix time, lowest price) per scan; demand: absolute hour ->
    genuine units bought. Effects in the PC's time zone (tz=None) or tz."""
    rng = random.Random(seed)
    pts = sorted((t, math.log(p)) for t, p in prices if p and p > 0)
    out = Patterns()
    if len(pts) < 2:
        out.note = "Not enough price history yet."
        return out
    out.days = (pts[-1][0] - pts[0][0]) / 86400
    trend = _rolling_median(pts, 84 * 3600)
    resid = [(t, y - tr) for (t, y), tr in zip(pts, trend)]
    by_day_hour: dict = {}
    by_day: dict = {}
    for t, s in resid:
        d = _local(t, tz)
        day = d.date().toordinal()
        by_day_hour.setdefault(day, []).append((d.hour, s))
        by_day.setdefault(day, []).append(s)

    def hour_stat(h):
        return lambda sample: median([s for hh, s in sample if hh == h])

    def effect(groups, stat, threshold, min_days):
        e = stat([v for vs in groups.values() for v in vs])
        if e is None:
            return Effect(0, None)
        low, high = _bootstrap_ci(groups, stat, rng) if out.days >= min_days else (None, None)
        shown = (low is not None and (low > 0 or high < 0)
                 and abs(math.exp(e) - 1 if threshold == PRICE_EFFECT else e) >= threshold)
        return Effect(0, e, low, high, shown)

    for h in range(24):
        e = effect(by_day_hour, hour_stat(h), PRICE_EFFECT, MIN_DAYS_HOURS)
        e.key = h
        out.hours.append(_as_pct(e))
    # weekday: daily mean of the residual, median by weekday
    daily = {day: sum(v) / len(v) for day, v in by_day.items()}
    by_week: dict = {}
    for day, v in daily.items():
        by_week.setdefault(day // 7, []).append((datetime.fromordinal(day).weekday(), v))
    for wd in range(7):
        e = effect(by_week, lambda sample, wd=wd: median([v for w, v in sample if w == wd]),
                   PRICE_EFFECT, MIN_DAYS_WEEKDAYS)
        e.key = wd
        out.weekdays.append(_as_pct(e))
    if out.days >= MIN_DAYS_WEEKDAYS:
        cells: dict = {}
        for t, s in resid:
            d = _local(t, tz)
            cells.setdefault((d.weekday(), d.hour), []).append(s)
        out.heat = {k: math.exp(median(v)) - 1 for k, v in cells.items()}
    # demand: share of the day's units bought in each local hour vs 1/24
    day_units: dict = {}
    for hour, units in demand.items():
        d = _local(hour * 3600, tz)
        day_units.setdefault(d.date().toordinal(), []).append((d.hour, units))
    days_with = {k: v for k, v in day_units.items() if sum(u for _, u in v) > 0}

    def share_stat(h):
        def stat(sample):
            total = sum(u for _, u in sample)
            return (sum(u for hh, u in sample if hh == h) / total * 24 - 1) if total else None
        return stat

    demand_days = len(days_with)
    for h in range(24):
        if not days_with:
            out.demand_hours.append(Effect(h, None))
            continue
        stat = share_stat(h)
        e = stat([v for vs in days_with.values() for v in vs])
        low, high = _bootstrap_ci(days_with, stat, rng) if demand_days >= MIN_DAYS_HOURS \
            else (None, None)
        shown = (e is not None and low is not None and (low > 0 or high < 0)
                 and abs(e) >= DEMAND_EFFECT)
        out.demand_hours.append(Effect(h, e, low, high, shown))
    if out.days < MIN_DAYS_HOURS:
        out.note = (f"{out.days:.0f} days of history: hour patterns need {MIN_DAYS_HOURS},"
                    f" weekday patterns {MIN_DAYS_WEEKDAYS}.")
    elif out.days < MIN_DAYS_WEEKDAYS:
        out.note = f"Weekday patterns need {MIN_DAYS_WEEKDAYS} days of history."
    return out


def _as_pct(e: Effect) -> Effect:
    """Log effects -> relative (+0.05 = 5 % dearer)."""
    f = (lambda v: math.exp(v) - 1 if v is not None else None)
    return Effect(e.key, f(e.effect), f(e.low), f(e.high), e.shown)


# ---------------------------------------------------------------- events (12.8)
RESET = {"eu": (2, 7), "us": (1, 15), "kr": (3, 23), "tw": (3, 23)}  # weekday, UTC hour


def weekly_resets(region: str, start: int, end: int) -> list[int]:
    """Unix times of the weekly resets between start and end."""
    weekday, hour = RESET.get(region, RESET["eu"])
    day = start // 86400
    out = []
    while day * 86400 <= end:
        # 1970-01-01 was a Thursday (weekday 3)
        if (day + 3) % 7 == weekday:
            t = day * 86400 + hour * 3600
            if start <= t <= end:
                out.append(t)
        day += 1
    return out
