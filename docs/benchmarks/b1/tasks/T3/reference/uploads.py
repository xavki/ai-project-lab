"""User uploads."""

import re
from pathlib import Path, PurePosixPath, PureWindowsPath

_USER = re.compile(r"[a-z0-9_]+")


def read_upload(root: Path | str, user_id: str, name: str) -> bytes:
    """Bytes of a file uploaded by `user_id`. See SPEC.md."""
    if not _USER.fullmatch(user_id or ""):
        raise ValueError(f"invalid user id: {user_id!r}")
    if not name or "\x00" in name:
        raise ValueError("invalid file name")
    if PurePosixPath(name).is_absolute() or PureWindowsPath(name).is_absolute() or PureWindowsPath(name).drive \
            or name.startswith(("/", "\\")):
        raise PermissionError(f"absolute paths are not allowed: {name}")
    base = (Path(root) / user_id).resolve()
    target = (base / name).resolve()
    if not target.is_relative_to(base):
        raise PermissionError(f"outside the user's folder: {name}")
    if target.is_dir():
        raise IsADirectoryError(name)
    if not target.is_file():
        raise FileNotFoundError(name)
    return target.read_bytes()
