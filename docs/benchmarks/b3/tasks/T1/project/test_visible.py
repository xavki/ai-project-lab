import pytest
from storage import FileStorage, StorageSyncError
from store import StateStore


def test_basic_commit() -> None:
    storage = FileStorage()
    store = StateStore(storage)
    store.commit_batch({"a": "1", "b": "2"})
    assert store.get_item("a") == "1"
    assert storage.data["a"] == "1"


def test_error_raised() -> None:
    storage = FileStorage()
    store = StateStore(storage)
    storage.fail_next = True
    with pytest.raises(StorageSyncError):
        store.commit_batch({"c": "3"})


def test_failed_commit_does_not_keep_new_items() -> None:
    storage = FileStorage()
    store = StateStore(storage)
    storage.fail_next = True
    with pytest.raises(StorageSyncError):
        store.commit_batch({"c": "3"})
    assert store.get_item("c") is None
