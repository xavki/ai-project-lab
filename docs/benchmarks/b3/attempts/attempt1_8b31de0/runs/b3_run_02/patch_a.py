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
        # Save the previous state for rollback
        previous_state = {k: self.items.get(k) for k in new_items}
        
        # Update memory first
        for k, v in new_items.items():
            self.items[k] = v
        
        try:
            self.storage.write_batch(new_items)
        except IOError as e:
            # Rollback memory to previous state
            for k, v in previous_state.items():
                if v is None:
                    self.items.pop(k, None)
                else:
                    self.items[k] = v
            raise StorageSyncError("Failed to write batch to storage") from e
