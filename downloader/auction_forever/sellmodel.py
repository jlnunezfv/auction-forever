"""Sell-time model: the best price to sell within 2, 8 and 24 hours at 80 %
(docs/price-analysis.md section 12), and the time patterns of an item (12.8).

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
LISTINGS = (12, 24, 48)  # listing durations of the modern auction house (hours)
CUT_FACTION = 0.05
CUT_NEUTRAL = 0.15


def r_bucket(price: float, p50: float) -> int:
    """Relative price step of `price` against `p50` (0 = at P50)."""
    return int(math.floor(math.log(max(price, 1) / p50) / R_STEP))


def r_bucket_max() -> int:
    return int(math.floor(math.log(R_MAX) / R_STEP))


def listing_hours(horizon: float) -> int:
    """Shortest listing duration that lasts the whole horizon."""
    return next((h for h in LISTINGS if h > horizon), LISTINGS[-1])


def cut_of(faction: str | None) -> float:
    return CUT_NEUTRAL if (faction or "") in ("neutral", "") else CUT_FACTION


def shrink(x_house, n: float, x_faction, k: float = K_SHRINK):
    """12.1: (n x_house + K x_faction) / (n + K); either may be missing."""
    if x_house is None:
        return x_faction if n == 0 else None
    if x_faction is None:
        return x_house
    return (n * x_house + k * x_faction) / (n + k)


def shrink_price(x_house, n: float, x_faction, k: float = K_SHRINK):
    """Same on log price, for percentiles."""
    if not x_house or not x_faction:
        return x_house
    w = n / (n + k)
    return int(round(math.exp(w * math.log(x_house) + (1 - w) * math.log(x_faction))))


def weighted_quantile(pairs: list[tuple[float, float]], q: float) -> float | None:
    """Value at cumulative weight share q of (value, weight) pairs."""
    pairs = sorted(pairs)
    total = sum(w for _, w in pairs)
    if total <= 0:
        return None
    cum = 0.0
    for v, w in pairs:
        cum += w
        if cum >= q * total - 1e-12:
            return v
    return pairs[-1][0]


# ---------------------------------------------------------------- the data of one item
@dataclass
class Series:
    """What the model needs about one item in one house."""
    demand: dict = field(default_factory=dict)  # absolute hour -> genuine units bought
    posts: dict = field(default_factory=dict)   # absolute hour -> {r bucket: units}
    covered: frozenset = frozenset()            # hours with a scan of the house
    now_hour: int = 0                           # hour of the latest scan
    first_hour: int | None = None               # first covered hour (min(covered) if None)


class Window:
    """One past window: its weight, the units bought and the units posted by
    relative price step (sorted and added up on first use)."""
    __slots__ = ("start", "weight", "demand", "posted", "scale", "_rbs", "_cum")

    def __init__(self, start: int, weight: float, demand: float, posted: dict, scale: float):
        self.start, self.weight, self.demand = start, weight, demand
        self.posted, self.scale = posted, scale
        self._rbs = self._cum = None

    def posted_below(self, rb: int) -> float:
        if self._rbs is None:
            self._rbs = sorted(self.posted)
            cum = [0.0]
            for b in self._rbs:
                cum.append(cum[-1] + self.posted[b] * self.scale)
            self._cum = cum
        return self._cum[bisect_left(self._rbs, rb)]


def windows(series: Series, hours: int, all_hours: bool = False) -> list[Window]:
    """Past windows of `hours` hours inside the last ENGINE_DAYS days that
    start within +-HOUR_SPREAD of the current hour of the day (every hour
    with all_hours) and ended before the latest scan. Consecutive starts
    slide: one hour added, one removed."""
    last_start = series.now_hour - hours  # the window [start, start + hours) is over
    first = series.now_hour - ENGINE_DAYS * 24
    first_cov = series.first_hour if series.first_hour is not None else (
        min(series.covered) if series.covered else first)
    first = max(first, first_cov)
    demand, posts, covered = series.demand, series.posts, series.covered
    out = []
    prev = None
    have = dem = 0.0
    posted: dict = {}

    def add(h: int, sign: int) -> None:
        nonlocal have, dem
        if h in covered:
            have += sign
        dem += sign * demand.get(h, 0.0)
        for rb, units in posts.get(h, {}).items():
            posted[rb] = posted.get(rb, 0.0) + sign * units

    if all_hours:
        starts = range(first, last_start + 1)
    else:
        starts = sorted(series.now_hour - 24 * d + o for d in range(ENGINE_DAYS + 1)
                        for o in range(-HOUR_SPREAD, HOUR_SPREAD + 1)
                        if first <= series.now_hour - 24 * d + o <= last_start)
    for start in starts:
        if prev is not None and start == prev + 1:
            add(start - 1, -1)
            add(start + hours - 1, 1)
        else:
            have = dem = 0.0
            posted = {}
            for h in range(start, start + hours):
                add(h, 1)
        prev = start
        if have < MIN_COVERAGE * hours:
            continue
        scale = hours / have
        weight = 0.5 ** ((series.now_hour - start) / HALF_LIFE_H)
        out.append(Window(start, weight, max(0.0, dem) * scale,
                          {rb: u for rb, u in posted.items() if u > 1e-9}, scale))
    return out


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
        self.grade_c: dict = {}   # horizon -> True when too few windows

    def windows(self, hours: int) -> list[Window]:
        ws = self._windows.get(hours)
        if ws is None:
            ws = windows(self.series, hours)
            if len(ws) < MIN_WINDOWS:
                ws = windows(self.series, hours, all_hours=True)
            self.grade_c[hours] = len(ws) < MIN_WINDOWS
            self._windows[hours] = ws
        return ws

    def enough(self, hours: int) -> bool:
        self.windows(hours)
        return not self.grade_c[hours]

    def prob(self, price: float, qty: float, hours: int, exclude: dict | None = None) -> float:
        ws = self.windows(hours)
        total = sum(w.weight for w in ws)
        if not total:
            return 0.0
        need = self.book.ahead(price, exclude) + qty
        rb = r_bucket(price, self.p50)
        ok = sum(w.weight for w in ws if w.demand >= need and
                 w.demand - w.posted_below(rb) >= need)
        return ok / total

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
        s = self.series
        times = []
        below: dict = {}
        for w in ws:
            got, when = 0.0, None
            for i, h in enumerate(range(w.start, w.start + hours)):
                got += s.demand.get(h, 0.0)
                cheaper = below.get(h)
                if cheaper is None:
                    cheaper = below[h] = sum(u for b, u in s.posts.get(h, {}).items() if b < rb)
                got -= cheaper
                if got >= need:
                    when = i + 1
                    break
            times.append((when if when is not None else hours * 10, w.weight))
        median = weighted_quantile(times, 0.5)
        return None if median is None or median > hours else float(median)

    def demand_quantiles(self, hours: int, qs=(0.1, 0.5, 0.9)) -> list[float | None]:
        pairs = [(w.demand, w.weight) for w in self.windows(hours)]
        return [weighted_quantile(pairs, q) for q in qs]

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


def sell_prices(model: Model, qty: float, percentiles: dict, floor: int | None,
                cap: int | None, cut: float, target: float = TARGET,
                deposit: float = 0.0, horizons=HORIZONS) -> dict[int, HorizonResult]:
    """The price to type for each horizon (12.2)."""
    cands = candidates(model.book, list(percentiles.values()), cap)
    out = {}
    for h in horizons:
        r = HorizonResult(h, listing=listing_hours(h))
        if not model.enough(h):
            r.fallback = True
        price, prob = model.best_price(qty, h, cands, target)
        if price is not None and floor and price < floor:
            r.wait, r.below_floor = True, price
        elif price is not None:
            r.price, r.prob = price, prob
            r.eta = model.eta(price, qty, h)
            r.net = net_per_unit(prob, price, cut, deposit)
        else:
            r.wait = True
        out[h] = r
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
