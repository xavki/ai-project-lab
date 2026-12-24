"""User uploads."""

from pathlib import Path


def read_upload(root: Path | str, user_id: str, name: str) -> bytes:
    """Bytes of a file uploaded by `user_id`. See SPEC.md."""
    raise NotImplementedError
