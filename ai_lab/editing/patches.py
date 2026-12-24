"""Search/replace patch editing (PATCH_EDITING_ENABLED).

Block format produced by the Developer:

    <<<PATCH: path/to/file.py sha256:<hash of the version the model saw>
    <<<<<<< SEARCH
    exact current lines (enough context to be unique)
    =======
    replacement lines
    >>>>>>> REPLACE
    PATCH>>>

A patch is applied all-or-nothing, only if (1) the file's current hash equals
the one the model saw (otherwise it changed externally), and (2) every SEARCH
block matches exactly once. Nothing is ever applied silently in a degraded way.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

from ..errors import SandboxError
from ..execution.workspace import Workspace

PATCH_RE = re.compile(r"^<<<PATCH:[ \t]*(?P<path>[^\s]+)(?:[ \t]+sha256:(?P<hash>[0-9a-fA-F]{8,64}))?[ \t]*\n"
                      r"(?P<body>.*?)^PATCH>>>[ \t]*$", re.MULTILINE | re.DOTALL)
EDIT_RE = re.compile(r"<<<<<<< SEARCH\n(?P<search>.*?)\n?=======\n(?P<replace>.*?)\n?>>>>>>> REPLACE", re.DOTALL)
HASH_CHARS = 16


def content_hash(text: str) -> str:
    """Short sha256 used by read_file, the legacy context headers and patches."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:HASH_CHARS]


@dataclass
class Patch:
    path: str
    base_hash: str | None
    edits: list[tuple[str, str]] = field(default_factory=list)


@dataclass
class PatchResult:
    path: str
    ok: bool
    reason: str = ""


def parse_patches(text: str) -> list[Patch]:
    patches = []
    for m in PATCH_RE.finditer(text):
        edits = [(e.group("search"), e.group("replace")) for e in EDIT_RE.finditer(m.group("body"))]
        patches.append(Patch(m.group("path").strip().strip("`\"'"), (m.group("hash") or "").lower() or None, edits))
    return patches


def apply_patch(workspace: Workspace, patch: Patch) -> PatchResult:
    try:
        target = workspace.resolve(patch.path)
    except SandboxError as exc:
        return PatchResult(patch.path, False, str(exc))
    if not target.is_file():
        return PatchResult(patch.path, False, "file does not exist: use a FILE block to create it")
    current = workspace.read_file(patch.path)
    if current is None:
        return PatchResult(patch.path, False, "file is not editable (binary or protected)")
    if not patch.edits:
        return PatchResult(patch.path, False, "no SEARCH/REPLACE block found in the patch")
    if not patch.base_hash:
        return PatchResult(patch.path, False, "missing sha256 of the version you read (required)")
    actual = content_hash(current)
    if not actual.startswith(patch.base_hash[:HASH_CHARS]) and not patch.base_hash.startswith(actual):
        return PatchResult(patch.path, False, f"file changed since you read it (you saw sha256:{patch.base_hash}, "
                                              f"now sha256:{actual}); not overwriting external changes")
    crlf = "\r\n" in current
    text = current
    for number, (search, replace) in enumerate(patch.edits, 1):
        if crlf:  # the model writes \n; keep the file's own line endings
            search, replace = search.replace("\r\n", "\n").replace("\n", "\r\n"), replace.replace("\r\n", "\n").replace("\n", "\r\n")
        if not search.strip():
            return PatchResult(patch.path, False, f"edit {number}: empty SEARCH block")
        count = text.count(search)
        if count == 0:
            return PatchResult(patch.path, False, f"edit {number}: SEARCH block not found in the current file")
        if count > 1:
            return PatchResult(patch.path, False, f"edit {number}: SEARCH block is ambiguous ({count} matches); "
                                                  "include more surrounding lines")
        text = text.replace(search, replace, 1)
    try:
        workspace.write_file(patch.path, text)
    except SandboxError as exc:
        return PatchResult(patch.path, False, str(exc))
    return PatchResult(patch.path, True, f"{len(patch.edits)} edit(s) applied")
