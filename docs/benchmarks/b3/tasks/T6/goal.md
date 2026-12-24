# Task T6: Distributed Lock Lease Renewal Race Condition Fix

Fix the lease renewal bug in `lock.py`.
`DistributedLock.renew_lease(additional_seconds)` must check if the lock is expired relative to current time before renewing.
If `current_time >= expiration_time`, `renew_lease` must raise `LockExpiredError` and leave expiration unchanged.
