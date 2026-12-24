import time


class LockExpiredError(Exception):
    pass


class DistributedLock:
    def __init__(self, lock_id: str, ttl_seconds: float) -> None:
        self.lock_id = lock_id
        self.start_time = time.time()
        self.expiration_time = self.start_time + ttl_seconds
        self.is_acquired = True

    def renew_lease(self, additional_seconds: float, current_time: float | None = None) -> None:
        if current_time is None:
            current_time = time.time()
        # Naive: a lease is treated as still valid at its exact expiration instant
        if current_time > self.expiration_time:
            raise LockExpiredError(f"Lock {self.lock_id} has already expired")
        self.expiration_time += additional_seconds
