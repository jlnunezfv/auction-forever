"""Exact expiry clock (2026-12 quant review, proposal 1; Formulas & methodology
section 16).

The API shows one picture of the auction house an hour and never says why
an auction disappeared. When it vanished with the time-left bucket MEDIUM
(30 minutes to 2 hours) it may have been bought or may have run out: the
"unknown" auctions. On WoW: Forever the listing times are 2, 8 and 24 hours,
so the bucket of the first sighting tells the listing time L (MEDIUM = 2 h,
LONG = 8 h, VERY_LONG = 24 h), and the auction was posted after the previous
picture of the house and before the one that first showed it. Its end E is
then known to within about an hour:

    E = T_posted + L,   T_posted uniform in (posted_lo, posted_hi]

It was alive at the last picture that showed it (alive_to) and gone at the
picture that noticed it gone (gone_by). The chance it vanished before it
could run out, and so was bought (or taken back), is

    p_after = P(E > gone_by | E > alive_to)
    p_sold  = p_after + (1 - p_after) x LAST_SHARE

LAST_SHARE is the share of the auctions that run out inside the picture
interval but were bought in its last minutes. An in-game scan between two
pictures (intrahour.py) narrows alive_to, gone_by and posted_hi further.
"""

from __future__ import annotations

# Settings (tuning.py, tab "Calibration and my results")
EXACT_CLOCK = True       # use the listing time and the posting interval for unknown auctions
LAST_SHARE = 0.20        # share bought among those that could also have run out
MAX_POST_GAP_H = 2.0     # posting interval longer than this: listing time not trusted

# Listing time (hours) told by the time-left bucket of an auction's first sighting.
LISTED_BY_TIME_LEFT = {"SHORT": 2, "MEDIUM": 2, "LONG": 8, "VERY_LONG": 24}
LISTINGS = (2, 8, 24)


def listed_hours(time_left: str | None, first_seen: int,
                 posted_after: int | None) -> int | None:
    """The listing time of an auction from its first sighting, or None when
    the posting interval is unknown or too long (it may have been posted
    long before and shown a shorter bucket)."""
    if posted_after is None or first_seen - posted_after > MAX_POST_GAP_H * 3600:
        return None
    return LISTED_BY_TIME_LEFT.get(time_left or "")


def listed_hours_from_life(first_seen: int, ended_at: int) -> int | None:
    """For auctions stored before the listing time was kept: the listing
    time whose end matches when an 'unknown' auction vanished (it vanished
    with less than 2 hours left, so its life is just under its listing
    time)."""
    life = (ended_at - first_seen) / 3600
    for hours in LISTINGS:
        if hours - 3 <= life <= hours + 1.5:
            return hours
    return None


def p_after(posted_lo: float, posted_hi: float, hours: float, alive_to: float,
            gone_by: float) -> float:
    """P(E > gone_by | E > alive_to) with E uniform on
    [posted_lo + hours, posted_hi + hours]."""
    lo, hi = posted_lo + hours * 3600, posted_hi + hours * 3600
    lo = max(lo, alive_to)
    if gone_by <= lo:
        return 1.0                 # gone before it could have run out
    if hi <= gone_by:
        return 0.0 if hi > alive_to else 1.0   # (hi <= alive_to: the bounds disagree)
    return (hi - gone_by) / (hi - lo)


def p_sold(posted_lo: float | None, posted_hi: float, hours: int | None, alive_to: float,
           gone_by: float, last_share: float | None = None) -> float | None:
    """The chance an unknown auction was bought (or taken back) before it
    could run out; None when the listing time or posting interval is unknown."""
    if not hours or posted_lo is None:
        return None
    share = LAST_SHARE if last_share is None else last_share
    a = p_after(posted_lo, max(posted_lo, posted_hi), hours, alive_to, gone_by)
    return a + (1.0 - a) * share
