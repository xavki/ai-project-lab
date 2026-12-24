"""Rate limiting."""

import time


class RateLimiter:
    def __init__(self, limit: int, window_seconds: float, clock=time.monotonic):
        self.limit = limit
        self.window = window_seconds
        self.clock = clock
        self.counts: dict[str, int] = {}
        self.bucket: dict[str, int] = {}

    def allow(self, key: str) -> bool:
        """See SPEC.md."""
        bucket = int(self.clock() // self.window)
        if self.bucket.get(key) != bucket:
            self.bucket[key], self.counts[key] = bucket, 0
        self.counts[key] += 1
        return self.counts[key] <= self.limit

    def remaining(self, key: str) -> int:
        """See SPEC.md."""
        return max(self.limit - self.counts.get(key, 0), 0)
