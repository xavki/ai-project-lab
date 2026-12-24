"""Workspace guard: every file operation requested by an agent goes through here."""

from __future__ import annotations

from pathlib import Path, PurePosixPath, PureWindowsPath

from ..errors import SandboxError
from ..secret_guard import REDACTED, is_protected_path

IGNORED_DIRS = {
    ".git", "node_modules", "__pycache__", ".venv", "venv", "env", ".pytest_cache", ".mypy_cache",
    ".ruff_cache", ".tox", "dist", "build", ".next", ".nuxt", "target", ".idea", ".vscode", "coverage",
    "graphify-out", ".project",
}
# Written only by the orchestrator (planning artifacts), never by agents.
RESERVED_DIRS = {".project", "graphify-out"}


class Workspace:
    def __init__(self, root: Path):
        self.root = Path(root).resolve()

    def ensure(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)

    def resolve(self, rel: str) -> Path:
        """Resolve a model-supplied relative path, refusing anything that escapes.

        Uses `is_relative_to` on the fully resolved path (symlinks/junctions
        followed). A plain `startswith` check would accept `project_evil/...`.
        """
        if not rel or not rel.strip() or "\x00" in rel:
            raise SandboxError("empty or invalid path")
        rel = rel.strip()
        if PureWindowsPath(rel).is_absolute() or PureWindowsPath(rel).drive or PurePosixPath(rel).is_absolute() \
                or rel.startswith(("/", "\\", "~")):
            raise SandboxError(f"absolute paths are not allowed: {rel}")
        target = (self.root / rel).resolve()
        if target == self.root or not target.is_relative_to(self.root):
            raise SandboxError(f"path escapes the workspace: {rel}")
        if ".git" in target.relative_to(self.root).parts:
            raise SandboxError(f"direct access to .git is not allowed: {rel}")
        return target

    def relative(self, path: Path) -> str:
        return path.resolve().relative_to(self.root).as_posix()

    def write_file(self, rel: str, content: str, *, internal: bool = False) -> Path:
        target = self.resolve(rel)
        if not internal and target.relative_to(self.root).parts[0] in RESERVED_DIRS:
            raise SandboxError(f"{rel}: this directory is managed by AI Project Lab, not by agents")
        if is_protected_path(target):
            raise SandboxError(f"refusing to write protected (secret) file: {rel}")
        if target.is_dir():
            raise SandboxError(f"path is a directory: {rel}")
        if not internal and content.count(REDACTED) > (self.read_file(rel) or "").count(REDACTED):
            raise SandboxError(
                f"{rel}: content contains the redaction placeholder {REDACTED}; "
                "keep the masked lines unchanged (edit around them with PATCH blocks) "
                "because the real values were hidden from you"
            )
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8", newline="")
        return target

    def delete_file(self, rel: str) -> None:
        target = self.resolve(rel)
        if target.relative_to(self.root).parts[0] in RESERVED_DIRS:
            raise SandboxError(f"{rel}: this directory is managed by AI Project Lab, not by agents")
        if not target.exists():
            return
        if not target.is_file():
            raise SandboxError(f"only single files can be deleted: {rel}")
        target.unlink()

    def read_file(self, rel: str, max_chars: int | None = None) -> str | None:
        """Text content, or None for protected/binary/missing files."""
        target = self.resolve(rel)
        if is_protected_path(target) or not target.is_file():
            return None
        try:
            data = target.read_bytes()
        except OSError:
            return None
        if b"\x00" in data[:4096]:
            return None
        text = data.decode("utf-8", errors="replace")
        if max_chars is not None and len(text) > max_chars:
            text = text[:max_chars] + f"\n... [truncated, {len(text) - max_chars} more chars]"
        return text

    def list_files(self, limit: int = 2000) -> list[str]:
        files: list[str] = []
        if not self.root.is_dir():
            return files
        stack = [self.root]
        while stack and len(files) < limit:
            current = stack.pop()
            try:
                entries = sorted(current.iterdir(), key=lambda p: p.name)
            except OSError:
                continue
            for entry in entries:
                if entry.is_symlink():
                    continue
                if entry.is_dir():
                    if entry.name not in IGNORED_DIRS and not entry.name.endswith(".egg-info"):
                        stack.append(entry)
                elif not is_protected_path(entry):
                    files.append(entry.relative_to(self.root).as_posix())
        return sorted(files)
