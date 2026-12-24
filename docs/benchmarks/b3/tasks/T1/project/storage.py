class StorageSyncError(Exception):
    pass


class FileStorage:
    def __init__(self) -> None:
        self.fail_next: bool = False
        self.data: dict[str, str] = {}

    def write_batch(self, items: dict[str, str]) -> None:
        if self.fail_next:
            self.fail_next = False
            raise IOError("Disk write error")
        self.data.update(items)
