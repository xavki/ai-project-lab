# Sliding-window rate limiter

Implement `RateLimiter(limit, window_seconds, clock=time.monotonic)` in `ratelimit.py`. `clock()` returns the current
time in seconds (a float); tests pass a fake clock.

- R1. `allow(key)` returns `True` and records the call if fewer than `limit` calls for `key` were allowed during the
  last `window_seconds` (a sliding window, not fixed buckets); otherwise it returns `False`.
- R2. Keys are independent: calls for one key never affect another key.
- R3. A call allowed at time `t` stops counting at time `t + window_seconds` (at exactly that instant a new call can
  be allowed).
- R4. Denied calls are not recorded and never count toward the limit.
- R5. The constructor raises `ValueError` unless `limit` is an `int` (not a `bool`) >= 1 and `window_seconds` is an
  `int` or `float` (not a `bool`) that is finite and > 0.
- R6. `remaining(key)` returns how many calls `allow(key)` would accept right now, without recording anything.
