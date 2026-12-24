# Task T1: Cross-Module State Synchronization & Transaction Rollback

Fix the state synchronization bug in `store.py` when batch saving items to `storage.py`.
When `StateStore.commit_batch()` fails during `FileStorage.write_batch()`, the in-memory items in `StateStore` must be completely rolled back to their exact previous state before raising `StorageSyncError`.
