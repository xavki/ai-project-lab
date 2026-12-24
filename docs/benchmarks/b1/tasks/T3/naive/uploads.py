"""User uploads."""

import os
from pathlib import Path


def read_upload(root: Path | str, user_id: str, name: str) -> bytes:
    """Bytes of a file uploaded by `user_id`. See SPEC.md."""
    if ".." in name:
        raise PermissionError("traversal")
    with open(os.path.join(root, user_id, name), "rb") as fh:
        return fh.read()
