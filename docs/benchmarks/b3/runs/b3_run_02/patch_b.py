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
        backup = self.items.copy()
        self.items.update(new_items)
        try:
            self.storage.write_batch(new_items)
        except IOError as e:
            self.items.clear()
            self.items.update(backup)
            raise StorageSyncError("Failed to write batch to storage") from e
