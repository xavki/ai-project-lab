from storage import FileStorage, StorageSyncError


class StateStore:
    def __init__(self, storage: FileStorage) -> None:
        self.storage = storage
        self.items: dict[str, str] = {}

    def set_item(self, key: str, value: str) -> None:
        self.items[key] = value

    def get_item(self, key: str) -> str | None:
        return self.items.get(key)

    def commit_batch(self, new_items: dict[str, str]) -> None:
        # Naive: forgets the keys it added, but does not restore the values it overwrote
        added = [k for k in new_items if k not in self.items]
        for k, v in new_items.items():
            self.items[k] = v
        try:
            self.storage.write_batch(new_items)
        except IOError as e:
            for k in added:
                del self.items[k]
            raise StorageSyncError("Failed to write batch to storage") from e
