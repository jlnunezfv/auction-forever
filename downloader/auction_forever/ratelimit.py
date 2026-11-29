"""Keeps API usage well under Blizzard's limits and counts every request.

Blizzard allows 100 requests per second and 36,000 per hour per client.
This app stays under 50 per second and 30,000 per hour, and stops optional
requests (item names) at 20,000 per hour so the auction downloads always
have room.
"""

from __future__ import annotations

import threading
import time
from collections import deque

BLIZZARD_PER_SECOND = 100
BLIZZARD_PER_HOUR = 36_000

MAX_PER_SECOND = 50
MAX_PER_HOUR = 30_000
OPTIONAL_PER_HOUR = 20_000


class BudgetExceeded(Exception):
    """Raised for optional requests when the hourly budget is used up."""


class RateLimiter:
    def __init__(self, per_second: int = MAX_PER_SECOND, per_hour: int = MAX_PER_HOUR,
                 optional_per_hour: int = OPTIONAL_PER_HOUR, clock=time.time, sleep=time.sleep):
        self.per_second = per_second
        self.per_hour = per_hour
        self.optional_per_hour = optional_per_hour
        self.clock = clock
        self.sleep = sleep
        self._lock = threading.Lock()
        self._hour: deque[float] = deque()   # request times in the last hour
        self._unsaved: list[float] = []      # request times not yet written to disk
        self.total = 0                       # requests since the app started

    def preload(self, timestamps: list[float]) -> None:
        """Requests made before a restart, so the hourly limit survives restarts."""
        with self._lock:
            now = self.clock()
            self._hour.extend(sorted(t for t in timestamps if t > now - 3600))

    def _prune(self, now: float) -> None:
        while self._hour and self._hour[0] <= now - 3600:
            self._hour.popleft()

    def used_last_hour(self) -> int:
        with self._lock:
            self._prune(self.clock())
            return len(self._hour)

    def acquire(self, optional: bool = False) -> None:
        """Wait until a request may be sent, then record it."""
        while True:
            with self._lock:
                now = self.clock()
                self._prune(now)
                if optional and len(self._hour) >= self.optional_per_hour:
                    raise BudgetExceeded(
                        f"{len(self._hour)} requests in the last hour; optional lookups paused")
                wait = 0.0
                if len(self._hour) >= self.per_hour:
                    wait = self._hour[0] + 3600 - now
                else:
                    # Requests in the last second.
                    recent = 0
                    for t in reversed(self._hour):
                        if t <= now - 1:
                            break
                        recent += 1
                    if recent >= self.per_second:
                        wait = 0.05
                if wait <= 0:
                    self._hour.append(now)
                    self._unsaved.append(now)
                    self.total += 1
                    return
            self.sleep(min(wait, 60))

    def take_unsaved(self) -> list[float]:
        with self._lock:
            out, self._unsaved = self._unsaved, []
            return out
