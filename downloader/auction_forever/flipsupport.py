"""Recent support of a flip's resale price (Formulas & methodology, section 8,
"Recent support").

A flip says: buy these units now and the whole lot sells again at the resale
price within the flip's listing time (flipping.HORIZON). The resale price comes
from the sell-time model and the sales of the last weeks, so after a crash it
can still sit at the price of before the crash (Earthroot, 18-19 Dec 2026:
bought at 37c to post at 1s46c while every sale of the day was under 1s).
It is a check of the automatic flip recommendation only: a flip that fails it
stays in Flips (near misses) with the reason, and the buy list keeps what you
add yourself and the crafting reagents as before.

This check asks whether the same thing happened recently: in the last HOURS
hours (the flip's own horizon by default), did buyers take at least SHARE x the
lot's units at the resale price or above? Sales are inferred from the
API scans (no sale is confirmed by the game). Only units bought count: an auction
that disappeared before its end with no sign of a cancellation (all its units),
and the part bought of an auction still listed, expired or cancelled (its
units bought before), the rule of demandfactors.unknown_share. Listings never
count, so one cheap listing (the bargain the flip buys) cannot hide or fake
the support.

The answer is one of four states; only ``supported`` keeps the flip:

* ``stale``: the data are out of date: the newest scan is older than
  MAX_AGE_H when the statistics are computed (checked first: the listings the
  flip buys may be gone), or the flip is not supported and fewer than
  MIN_COVERAGE of the window's hours have a scan (sales may be missing);
* ``supported``: enough units sold at the resale price or above;
* ``low_activity``: too little recent activity to judge (fewer units bought
  than SHARE x the lot, or fewer than MIN_SALES auctions with units bought);
* ``low_volume``: enough recent activity, but not enough volume at the resale
  price. This is what a crash looks like, but also a stable market whose
  buyers pay less than the resale price: the check does not say why.

The check never makes up another resale price: a flip without support is
shown as not supported, with its numbers, and is not sent to the buy list.
"""

from __future__ import annotations

from dataclasses import dataclass

# Settings (tuning.py, Flipping)
ENABLED = True
HOURS = 0             # window (hours); 0 = the flip's listing time (flipping.HORIZON)
SHARE = 1.0           # units sold at or above the resale price / units of the lot
MIN_SALES = 5         # auctions with units bought needed to judge (else: low activity)
MIN_COVERAGE = 0.5    # share of the window's hours that must have a scan
MAX_AGE_H = 6.0       # newest scan older than this (hours) when computed: data out of date
# Report 45, decision 12: Price Broker uses a flip's original resale target as the
# recommended price only while this check, exported with the newest scan it read
# (flip_support_at), says it still sells and that evidence is at most this old (hours).
TARGET_MAX_AGE_H = 6.0

SUPPORTED, LOW_VOLUME, STALE, LOW_ACTIVITY = "supported", "low_volume", "stale", "low_activity"
STATES = (SUPPORTED, LOW_VOLUME, STALE, LOW_ACTIVITY)


def window_hours() -> int:
    from . import flipping
    return int(HOURS) if HOURS and HOURS > 0 else int(flipping.HORIZON)


@dataclass
class Support:
    state: str
    hours: int                 # window read
    units_at_target: float     # inferred units bought at the resale price or above
    units_sold: float          # inferred units bought at any price
    sales: int                 # auctions with inferred units bought
    median_price: int | None   # unit-weighted median price of those units
    coverage: float            # share of the window's hours with a scan
    age_h: float | None        # newest scan's age when computed (hours)
    at: int | None = None      # the newest scan the check read (t_end)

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
                return f"Data out of date: newest scan {self.age_h:.0f} h old"
            return f"Data out of date: only {self.coverage:.0%} of the last {h} h scanned"
        if self.state == LOW_ACTIVITY:
            return (f"Too little recent activity: last {h} h, {_n(self.units_sold)} inferred"
                    f" units bought in {self.sales} auctions, {_n(self.units_at_target)} at"
                    f" {_money(resell)} or more, lot of {_n(units)}")
        return (f"Not enough recent volume at the resale price: last {h} h,"
                f" {_n(self.units_at_target)} inferred units bought at {_money(resell)} or more,"
                f" lot of {_n(units)} ({_n(self.units_sold)} bought in all, median"
                f" {_money(self.median_price)})")

    def fields(self) -> dict:
        return {"flip_support": self.state, "flip_support_units": self.units_at_target,
                "flip_recent_units": self.units_sold, "flip_recent_median": self.median_price,
                "flip_support_at": self.at}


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
    """sales: (time, unit price, units bought) of the inferred sales of the
    item (recent_sales); scans: times of the market's scans; t_end: the newest scan (the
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
    # hours of the window (counted from its start) with at least one scan
    hours_scanned = len({min((t - start - 1) // 3600, h - 1)
                         for t in scans if start < t <= t_end})
    coverage = hours_scanned / h if h else 0.0
    age = (now - t_end) / 3600 if now is not None else None
    if age is not None and age > MAX_AGE_H:
        state = STALE
    elif at_target >= SHARE * units:
        state = SUPPORTED
    elif coverage < MIN_COVERAGE:
        state = STALE
    elif sold < SHARE * units or len(recent) < MIN_SALES:
        state = LOW_ACTIVITY
    else:
        state = LOW_VOLUME
    return Support(state, h, at_target, sold, len(recent), median, coverage,
                   round(age, 2) if age is not None else None, int(t_end))


def _marks(houses) -> str:
    return ",".join("?" * len(tuple(houses)))


def scan_times(conn, region: str, houses, t_end: int) -> list[int]:
    """Times of the market's scans in the window ending at t_end."""
    houses = tuple(houses)
    return [t for (t,) in conn.execute(
        f"SELECT taken_at FROM snapshots WHERE region=? AND house_id IN ({_marks(houses)})"
        " AND taken_at > ? AND taken_at <= ?",
        (region, *houses, t_end - window_hours() * 3600, t_end))]


def recent_sales(conn, region: str, houses, item: int, suffix: str,
                 t_end: int) -> list[tuple[int, int, float]]:
    """(time, unit price, units bought) of the auctions of an item with units
    bought in the window. An auction gone before its end with no cancellation
    sign counts all its units bought (sold_quantity); one gone with a
    cancellation sign only the part bought before (sold_quantity - quantity);
    one expired, unknown or still listed the part bought (sold_quantity), the
    rule of demandfactors.unknown_share. The time is when it ended, else when
    it was last seen (a part bought is known only between two scans, so it
    can be up to the listing's length early)."""
    houses = tuple(houses)
    h = window_hours()
    return conn.execute(
        "SELECT COALESCE(ended_at, last_seen), unit_price,"
        " CASE WHEN outcome = 'sold' AND COALESCE(cancel_signal, '') = '' THEN sold_quantity"
        " WHEN outcome = 'sold' THEN MAX(sold_quantity - quantity, 0) ELSE sold_quantity END"
        " FROM auctions INDEXED BY ix_auctions_item"
        f" WHERE region=? AND house_id IN ({_marks(houses)}) AND item_id=?"
        " AND first_seen >= ? AND COALESCE(ended_at, last_seen) > ?"
        " AND COALESCE(ended_at, last_seen) <= ?"
        " AND COALESCE(suffix, '')=? AND unit_price > 0 AND sold_quantity > 0",
        (region, *houses, item, t_end - (h + 72) * 3600, t_end - h * 3600, t_end,
         suffix or "")).fetchall()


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
