from ratelimit import RateLimiter


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def test_R1_limit_within_window():
    clock = FakeClock()
    rl = RateLimiter(2, 10, clock=clock)
    assert rl.allow("a") is True
    assert rl.allow("a") is True
    assert rl.allow("a") is False
