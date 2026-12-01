"""Text formatting shared by the window (no GUI imports, so it is testable)."""

from __future__ import annotations

from datetime import datetime

from .dashboard_data import format_money

__all__ = ["format_money", "time_text", "item_name", "num", "duration", "mb", "pct",
           "local_hours", "trend", "kpi_text", "KPI_FIELDS"]


def time_text(ts: int | float | None, seconds: bool = False) -> str:
    """Unix time -> local 'YYYY-MM-DD HH:MM'."""
    if not ts:
        return ""
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M" + (":%S" if seconds else ""))


def item_name(name: str | None) -> str:
    if name is None:
        return "(name not loaded yet)"
    return name or "(unknown to Blizzard)"


def num(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and not value.is_integer():
        return f"{value:,.1f}"
    return f"{int(value):,}"


def duration(seconds: float | None) -> str:
    """12.3 -> '12.3s', 83 -> '1m 23s', 3700 -> '1h 01m'."""
    if seconds is None:
        return ""
    if seconds < 60:
        return f"{seconds:.1f}s"
    seconds = int(round(seconds))
    if seconds < 3600:
        return f"{seconds // 60}m {seconds % 60:02d}s"
    if seconds < 86400 * 2:
        return f"{seconds // 3600}h {seconds % 3600 // 60:02d}m"
    return f"{seconds / 86400:.1f} days"


def mb(n: int | None) -> str:
    return f"{n / 1_000_000:,.1f} MB" if n else ""


def pct(value: float | None, signed: bool = False) -> str:
    if value is None:
        return ""
    return f"{value * 100:+.0f}%" if signed else f"{value * 100:.0f}%"


def local_hours(utc_hours: str | None) -> str:
    """UTC hours of the day ("18,19,20") -> local start times ("19h, 20h, 21h")."""
    if not utc_hours:
        return ""
    offset = datetime.now().astimezone().utcoffset()
    shift = int(offset.total_seconds() // 3600) if offset else 0
    hours = sorted((int(h) + shift) % 24 for h in utc_hours.split(",") if h.strip())
    return ", ".join(f"{h:02d}h" for h in hours)


def trend(value: float | None) -> str:
    if value is None:
        return ""
    arrow = " ▲" if value > 0.15 else " ▼" if value < -0.15 else ""
    return pct(value, signed=True) + arrow


# Selling statistics (kpis.py): field, column title, tooltip, kind.
KPI_FIELDS = [
    ("max_price", "Max price", "The most to ask so it most likely sells within 8 hours", "money"),
    ("floor_price", "Min price", "Below this you sell cheaper than 3 of 4 buyers paid", "money"),
    ("sell_prob_8h", "Sells in 8 h", "Chance that a unit listed at the max price sells in 8 h",
     "pct"),
    ("sell_prob_24h", "Sells in 24 h", "Chance that it sells in 24 h", "pct"),
    ("grade", "Confidence", "A = reliable, B = approximate, C = little data", "text"),
    ("velocity_per_hour", "Sales / hour", "Units bought per hour (cancellations left out)",
     "rate"),
    ("days_of_supply", "Days of stock", "Units listed now divided by the daily sales", "days"),
    ("units_below_max", "Units below max", "Units listed now below the max price", "int"),
    ("min_price_now", "Lowest now", "Lowest unit price listed now", "money"),
    ("price_vs_normal", "Now vs usual", "Lowest price now against its usual lowest price",
     "signed"),
    ("p25", "Sale P25", "A quarter of the sales were at this price or less", "money"),
    ("p50", "Sale P50", "Median price of the sales", "money"),
    ("p75", "Sale P75", "Three quarters of the sales were at this price or less", "money"),
    ("p90", "Sale P90", "Nine in ten sales were at this price or less", "money"),
    ("cancel_share", "Cancelled", "Share of the units that vanished and were cancellations",
     "pct"),
    ("trend_3d_vs_14d", "Trend 3d/14d", "Median sale price of 3 days against 14 days", "trend"),
    ("best_hours_utc", "Best hours", "Hours with most sales (local time, needs 7 days)",
     "hours"),
    ("median_hours_to_sell", "Time to sell", "Median time from posting to sale", "hours_dur"),
    ("ended_auctions", "Sample", "Ended auctions the statistics are based on", "int"),
]


def kpi_text(field_kind: str, value, velocity: float | None = None) -> str:
    """One selling statistic as text (see KPI_FIELDS)."""
    if field_kind == "money":
        return format_money(value)
    if field_kind == "pct":
        return pct(value)
    if field_kind == "signed":
        return pct(value, signed=True)
    if field_kind == "trend":
        return trend(value)
    if field_kind == "hours":
        return local_hours(value)
    if field_kind == "hours_dur":
        return duration(value * 3600) if value is not None else ""
    if field_kind == "rate":
        return f"{value:,.1f}" if value else ("0" if value == 0 else "")
    if field_kind == "days":
        if value is None:
            return "no sales" if velocity == 0 else ""
        return f"{value:,.2f}"
    if field_kind == "int":
        return num(value)
    return "" if value is None else str(value)


def parse_money(text: str) -> int | None:
    """Copper from what a player types: "12g 34s 56c", "12g", "3s50c", "1.5g",
    "12 34 56" (gold silver copper) or a plain number of copper. None when
    it cannot be read."""
    import re
    t = (text or "").strip().lower().replace(",", ".")
    if not t:
        return None
    parts = re.findall(r"(\d+(?:\.\d+)?)\s*([gsc]?)", t)
    if not parts or re.sub(r"[\d.\sgsc]", "", t):
        return None
    if all(unit == "" for _v, unit in parts):
        if len(parts) == 1:
            return int(round(float(parts[0][0])))
        if len(parts) <= 3:   # gold silver copper
            values = [float(v) for v, _u in parts]
            values = [0.0] * (3 - len(values)) + values
            return int(round(values[0] * 10000 + values[1] * 100 + values[2]))
        return None
    total = 0.0
    for v, unit in parts:
        total += float(v) * {"g": 10000, "s": 100, "c": 1, "": 1}[unit]
    return int(round(total))
