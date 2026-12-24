import pytest

from ratelimit import RateLimiter


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return FakeClock()


def test_R1_sliding_not_fixed_buckets(clock):
    rl = RateLimiter(2, 10, clock=clock)
    clock.now = 1009.0
    assert rl.allow("a") and rl.allow("a")
    clock.now = 1011.0  # a fixed 10 s bucket would have reset at 1010
    assert rl.allow("a") is False
    clock.now = 1018.9
    assert rl.allow("a") is False


def test_R2_keys_are_independent(clock):
    rl = RateLimiter(1, 10, clock=clock)
    assert rl.allow("a") is True
    assert rl.allow("b") is True
    assert rl.allow("a") is False and rl.allow("b") is False


def test_R3_window_boundary(clock):
    rl = RateLimiter(1, 10, clock=clock)
    assert rl.allow("a") is True
    clock.now = 1009.999
    assert rl.allow("a") is False
    clock.now = 1010.0
    assert rl.allow("a") is True


def test_R3_oldest_call_expires_first(clock):
    rl = RateLimiter(2, 10, clock=clock)
    assert rl.allow("a")
    clock.now = 1005.0
    assert rl.allow("a")
    clock.now = 1010.0
    assert rl.allow("a") is True   # the call at 1000 expired
    assert rl.allow("a") is False  # 1005 and 1010 still count


def test_R4_denied_calls_do_not_count(clock):
    rl = RateLimiter(1, 10, clock=clock)
    assert rl.allow("a")
    for t in (1001.0, 1005.0, 1009.0):
        clock.now = t
        assert rl.allow("a") is False
    clock.now = 1015.0  # well after the window (the exact boundary is R3)
    assert rl.allow("a") is True


@pytest.mark.parametrize(("limit", "window"), [(0, 10), (-1, 10), (1.5, 10), (True, 10), (1, 0), (1, -5), (1, "10"),
                                                (1, float("nan")), (1, float("inf")), (1, True)])
def test_R5_invalid_construction(limit, window):
    with pytest.raises(ValueError):
        RateLimiter(limit, window)


def test_R5_float_window_accepted(clock):
    assert RateLimiter(3, 0.5, clock=clock).allow("a")


def test_R6_remaining_does_not_record(clock):
    rl = RateLimiter(3, 10, clock=clock)
    assert rl.remaining("a") == 3
    assert rl.remaining("a") == 3
    rl.allow("a")
    assert rl.remaining("a") == 2
    clock.now = 1015.0
    assert rl.remaining("a") == 3
    assert rl.remaining("b") == 3
