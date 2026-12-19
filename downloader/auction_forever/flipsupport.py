"""Recent support of a flip's resale price (Formulas & methodology, section 8,
"Recent support").

A flip says: buy these units now and the whole lot sells again at the resale
price within the flip's listing time (flipping.HORIZON). The resale price comes
from the sell-time model and the sales of the last weeks, so after a crash it
can still sit at the price of before the crash (Earthroot, 18-19 Dec 2026:
bought at 37c to post at 1s46c while every sale of the day was under 1s).

This check asks whether the same thing happened recently: in the last HOURS
hours (the flip's own horizon by default), did buyers take at least SHARE x the
lot's units at the resale price or above? Only genuine sales count (an auction
that disappeared before its end with no sign of a cancellation, the sales the
statistics use); listings never count, so one cheap listing (the bargain the
flip buys) cannot hide or fake the support.

The answer is one of four states; only the first keeps the flip:

* ``supported``: enough units sold at the resale price or above;
* ``stale``: the data cannot tell: the newest scan is older than MAX_AGE_H
  when the statistics are computed, or fewer than MIN_COVERAGE of the window's
  hours were scanned;
* ``insufficient``: too few recent sales to judge (fewer units than the lot,
  or fewer than MIN_SALES sales);
* ``fall``: enough recent sales, but under the resale price: the price fell.

The check never makes up another resale price: a flip without support is
shown as not supported, with its numbers, and is not sent to the buy list.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

# Settings (tuning.py, Flipping)
ENABLED = True
HOURS = 0             # window (hours); 0 = the flip's listing time (flipping.HORIZON)
SHARE = 1.0           # units sold at or above the resale price / units of the lot
MIN_SALES = 5         # genuine sales needed to say the price fell (else: too few sales)
MIN_COVERAGE = 0.5    # share of the window's hours that must have a scan
MAX_AGE_H = 6.0       # newest scan older than this (hours) when computed: data out of date

SUPPORTED, FALL, STALE, THIN = "supported", "fall", "stale", "insufficient"
STATES = (SUPPORTED, FALL, STALE, THIN)


def window_hours() -> int:
    from . import flipping
    return int(HOURS) if HOURS and HOURS > 0 else int(flipping.HORIZON)


@dataclass
class Support:
    state: str
    hours: int                 # window read
    units_at_target: float     # genuine units sold at the resale price or above
    units_sold: float          # genuine units sold at any price
    sales: int                 # genuine sales (auctions with a sale)
    median_price: int | None   # unit-weighted median price of those units
    coverage: float            # share of the window's hours with a scan
    age_h: float | None        # newest scan's age when computed (hours)

    @property
    def ok(self) -> bool:
        return self.state == SUPPORTED

    def why(self, units: int, resell: int) -> str | None:
        """The reason shown in Why not (None when supported). Prices in copper."""
        h = self.hours
        if self.state == SUPPORTED:
            return None
        if self.state == STALE:
            if self.age_h is not None and self.age_h > MAX_AGE_H:
                return (f"resale price not backed: data out of date (newest scan"
                        f" {self.age_h:.0f} h old)")
            return (f"resale price not backed: data out of date (only {self.coverage:.0%} of"
                    f" the last {h} h scanned)")
        if self.state == THIN:
            return (f"resale price not backed: too few recent sales ({_n(self.units_sold)}"
                    f" units in {self.sales} sales in the last {h} h, lot of {_n(units)})")
        return (f"resale price not backed: price fell (last {h} h: {_n(self.units_sold)} units"
                f" sold, median {_money(self.median_price)}; {_n(self.units_at_target)} at"
                f" {_money(resell)} or more, lot of {_n(units)})")

    def fields(self) -> dict:
        return {"flip_support": self.state, "flip_support_units": self.units_at_target,
                "flip_recent_units": self.units_sold, "flip_recent_median": self.median_price}


def _n(x: float) -> str:
    return f"{int(round(x)):,}"


def _money(copper: int | None) -> str:
    if copper is None:
        return "-"
    g, rest = divmod(int(copper), 10000)
    s, c = divmod(rest, 100)
    if g:
        return f"{g}g {s:02d}s {c:02d}c"
    if s:
        return f"{s}s {c:02d}c"
    return f"{c}c"


def evaluate(sales: list[tuple[int, int, float]], scans: list[int], t_end: int,
             now: int | None, units: int, resell: int) -> Support:
    """sales: (time noticed, unit price, units) of the genuine sales of the
    item; scans: times of the market's scans; t_end: the newest scan (the
    time of the statistics); now: when they are computed (None: t_end)."""
    h = window_hours()
    start = t_end - h * 3600
    recent = [(p, q) for t, p, q in sales if start < t <= t_end and q > 0]
    sold = sum(q for _, q in recent)
    at_target = sum(q for p, q in recent if p >= resell)
    median = None
    if sold:
        acc = 0.0
        for p, q in sorted(recent):
            acc += q
            if acc >= sold / 2:
                median = int(p)
                break
    hours_scanned = len({t // 3600 for t in scans if start < t <= t_end})
    coverage = hours_scanned / h if h else 0.0
    age = (now - t_end) / 3600 if now is not None else None
    if at_target >= SHARE * units:
        state = SUPPORTED
    elif (age is not None and age > MAX_AGE_H) or coverage < MIN_COVERAGE:
        state = STALE
    elif sold < SHARE * units or len(recent) < MIN_SALES:
        state = THIN
    else:
        state = FALL
    return Support(state, h, at_target, sold, len(recent), median, coverage,
                   round(age, 2) if age is not None else None)


def _marks(houses) -> str:
    return ",".join("?" * len(tuple(houses)))


def scan_times(conn, region: str, houses, t_end: int) -> list[int]:
    """Times of the market's scans in the window ending at t_end."""
    houses = tuple(houses)
    try:
        return [t for (t,) in conn.execute(
            f"SELECT taken_at FROM snapshots WHERE region=? AND house_id IN ({_marks(houses)})"
            " AND taken_at > ? AND taken_at <= ?",
            (region, *houses, t_end - window_hours() * 3600, t_end))]
    except sqlite3.OperationalError:
        return []


def recent_sales(conn, region: str, houses, item: int, suffix: str,
                 t_end: int) -> list[tuple[int, int, float]]:
    """(time noticed, unit price, units) of the genuine sales of an item that
    ended in the window: outcome 'sold' with no cancellation sign (filltable.py),
    its units the units bought (sold_quantity)."""
    houses = tuple(houses)
    h = window_hours()
    try:
        return conn.execute(
            "SELECT ended_at, unit_price, sold_quantity FROM auctions INDEXED BY ix_auctions_item"
            f" WHERE region=? AND house_id IN ({_marks(houses)}) AND item_id=?"
            " AND first_seen >= ? AND ended_at > ? AND ended_at <= ?"
            " AND COALESCE(suffix, '')=? AND outcome='sold' AND COALESCE(cancel_signal, '')=''"
            " AND unit_price > 0 AND sold_quantity > 0",
            (region, *houses, item, t_end - (h + 48) * 3600, t_end - h * 3600, t_end,
             suffix or "")).fetchall()
    except sqlite3.OperationalError:
        return []


def check(conn, region: str, houses, key: tuple, t_end: int, now: int | None,
          units: int, resell: int, scans: list[int] | None = None) -> Support:
    """The recent support of one flip (key = (item_id, suffix))."""
    if scans is None:
        scans = scan_times(conn, region, houses, t_end)
    return evaluate(recent_sales(conn, region, houses, key[0], key[1], t_end), scans, t_end,
                    now, units, resell)


def apply(f, s: Support) -> None:
    """Turns a flip (flipping.Flip) off when its resale price is not supported."""
    reason = s.why(f.units, f.resell)
    if reason:
        f.why.append(reason)
        f.ok = False
