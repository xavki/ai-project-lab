import pytest
from lock import DistributedLock, LockExpiredError


def test_renewal_after_expiration_fails() -> None:
    lock = DistributedLock("lock-2", ttl_seconds=5.0)
    expired_time = lock.start_time + 6.0  # Called 1s after expiration

    with pytest.raises(LockExpiredError):
        lock.renew_lease(10.0, current_time=expired_time)

    # Expiration time must remain unchanged
    assert lock.expiration_time == lock.start_time + 5.0


def test_renewal_at_exact_expiration_fails() -> None:
    lock = DistributedLock("lock-3", ttl_seconds=5.0)
    exact_exp = lock.start_time + 5.0

    with pytest.raises(LockExpiredError):
        lock.renew_lease(10.0, current_time=exact_exp)
