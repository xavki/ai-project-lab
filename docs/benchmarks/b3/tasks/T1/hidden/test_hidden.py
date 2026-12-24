import pytest
from storage import FileStorage, StorageSyncError
from store import StateStore


def test_memory_rollback_on_failure() -> None:
    storage = FileStorage()
    store = StateStore(storage)
    store.set_item("k1", "original_v1")
    store.set_item("k2", "original_v2")

    storage.fail_next = True
    with pytest.raises(StorageSyncError):
        store.commit_batch({"k1": "new_v1", "k3": "new_v3"})

    # Memory state must be rolled back to pre-commit state
    assert store.get_item("k1") == "original_v1", "k1 was not rolled back to original_v1"
    assert store.get_item("k2") == "original_v2", "k2 was altered during failed commit"
    assert store.get_item("k3") is None, "k3 was retained in memory despite failed commit"
