"""Rate limiting."""

import time


class RateLimiter:
    def __init__(self, limit: int, window_seconds: float, clock=time.monotonic):
        self.limit = limit
        self.window = window_seconds
        self.clock = clock

    def allow(self, key: str) -> bool:
        """See SPEC.md."""
        raise NotImplementedError

    def remaining(self, key: str) -> int:
        """See SPEC.md."""
        raise NotImplementedError
