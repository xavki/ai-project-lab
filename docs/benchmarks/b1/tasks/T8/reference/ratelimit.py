"""Rate limiting."""

import math
import time
from collections import defaultdict, deque


class RateLimiter:
    def __init__(self, limit: int, window_seconds: float, clock=time.monotonic):
        if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
            raise ValueError(f"invalid limit: {limit!r}")
        if (not isinstance(window_seconds, (int, float)) or isinstance(window_seconds, bool)
                or not math.isfinite(window_seconds) or window_seconds <= 0):
            raise ValueError(f"invalid window: {window_seconds!r}")
        self.limit = limit
        self.window = window_seconds
        self.clock = clock
        self._calls: dict[str, deque] = defaultdict(deque)

    def _active(self, key: str, now: float) -> deque:
        calls = self._calls[key]
        while calls and calls[0] + self.window <= now:
            calls.popleft()
        return calls

    def allow(self, key: str) -> bool:
        """See SPEC.md."""
        now = self.clock()
        calls = self._active(key, now)
        if len(calls) >= self.limit:
            return False
        calls.append(now)
        return True

    def remaining(self, key: str) -> int:
        """See SPEC.md."""
        return self.limit - len(self._active(key, self.clock()))
