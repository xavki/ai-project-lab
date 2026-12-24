import pytest
from lock import DistributedLock, LockExpiredError


def test_basic_lease_renewal() -> None:
    lock = DistributedLock("lock-1", ttl_seconds=10.0)
    old_exp = lock.expiration_time
    lock.renew_lease(5.0, current_time=lock.start_time + 2.0)
    assert lock.expiration_time == old_exp + 5.0


def test_renewing_a_long_expired_lease_fails() -> None:
    lock = DistributedLock("lock-4", ttl_seconds=10.0)
    with pytest.raises(LockExpiredError):
        lock.renew_lease(5.0, current_time=lock.start_time + 60.0)
