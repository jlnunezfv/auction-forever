"""Data age and notices (settings in tuning.py)."""

STALE_MINUTES = 90          # prices are based on old data after this
NOTIFY_FLIPS = True         # Windows notice for good flips after a download
NOTIFY_MIN_PROFIT = 50000   # copper


def is_stale(data_time: float | None, now: float | None = None) -> bool:
    import time
    now = time.time() if now is None else now
    return bool(data_time) and now - data_time > STALE_MINUTES * 60
