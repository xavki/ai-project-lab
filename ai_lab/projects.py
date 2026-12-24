"""Multiple projects, each with its own workspace, state and logs.

- The default project `project` keeps the historical layout
  (workspace/project, state/, logs/) so existing runs stay valid.
- Any other project `<name>` uses workspace/<name>, state/projects/<name>/
  and logs/projects/<name>/.
- An existing repository elsewhere on disk can be registered with a path
  (projects.json); AI Project Lab never deletes project files - removing a
  project only unregisters it.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from .errors import ConfigurationError

DEFAULT_PROJECT = "project"
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")
RESERVED_NAMES = {"history", "projects", "con", "prn", "aux", "nul"}
REGISTRY_FILE = "projects.json"


@dataclass(frozen=True)
class ProjectInfo:
    name: str
    workspace: Path
    external: bool = False


def validate_name(name: str) -> str:
    name = (name or "").strip().lower()
    if not NAME_RE.match(name) or name in RESERVED_NAMES:
        raise ConfigurationError(f"invalid project name {name!r}: use a-z, 0-9, '-' or '_' (max 40 chars)")
    return name


def _registry_path(root: Path) -> Path:
    return root / REGISTRY_FILE


def load_registry(root: Path) -> dict[str, dict]:
    path = _registry_path(root)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ConfigurationError(f"{REGISTRY_FILE} is not valid JSON: {exc}") from None
    return data if isinstance(data, dict) else {}


def _save_registry(root: Path, registry: dict[str, dict]) -> None:
    _registry_path(root).write_text(json.dumps(registry, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def project_dirs(root: Path, name: str, workspace_root: Path, state_root: Path, logs_root: Path,
                 default_workspace: Path) -> tuple[Path, Path, Path]:
    """(workspace, state_dir, logs_dir) for a project."""
    registry = load_registry(root)
    if name in registry and registry[name].get("path"):
        workspace = Path(registry[name]["path"]).expanduser().resolve()
    elif name == DEFAULT_PROJECT:
        workspace = default_workspace
    else:
        workspace = (workspace_root / name).resolve()
    if name == DEFAULT_PROJECT:
        return workspace, state_root, logs_root
    return workspace, state_root / "projects" / name, logs_root / "projects" / name


def list_projects(root: Path, workspace_root: Path, default_workspace: Path) -> list[ProjectInfo]:
    registry = load_registry(root)
    names = {DEFAULT_PROJECT}
    if workspace_root.is_dir():
        names |= {p.name for p in workspace_root.iterdir() if p.is_dir() and NAME_RE.match(p.name)}
    names |= set(registry)
    out = []
    for name in sorted(names, key=lambda n: (n != DEFAULT_PROJECT, n)):
        external = bool(registry.get(name, {}).get("path"))
        if external:
            workspace = Path(registry[name]["path"]).expanduser().resolve()
        elif name == DEFAULT_PROJECT:
            workspace = default_workspace
        else:
            workspace = workspace_root / name
        out.append(ProjectInfo(name, workspace, external))
    return out


def create_project(root: Path, workspace_root: Path, name: str, path: str | None = None) -> ProjectInfo:
    name = validate_name(name)
    registry = load_registry(root)
    if path:
        target = Path(path).expanduser().resolve()
        if not target.is_dir():
            raise ConfigurationError(f"directory not found: {target}")
        registry[name] = {"path": str(target)}
        _save_registry(root, registry)
        return ProjectInfo(name, target, True)
    target = workspace_root / name
    target.mkdir(parents=True, exist_ok=True)
    return ProjectInfo(name, target, False)


def unregister_project(root: Path, name: str) -> bool:
    """Forget an external project. Never deletes files."""
    registry = load_registry(root)
    if name not in registry:
        return False
    del registry[name]
    _save_registry(root, registry)
    return True
