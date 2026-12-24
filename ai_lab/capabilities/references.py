"""Deterministic verification of the references an auxiliary model makes (H5): files, symbols, modules,
dependencies and relations. A reference is OBSERVED only when the workspace itself confirms it.

Sources, all read-only and existing:
- filesystem: Workspace.resolve / read_file (path guard: traversal, symlinks, .git, protected files);
- repo_map: RepoMap._analyze (symbols and imports per file, AST for Python);
- graphify: graphify-out/graph.json when Graphify built it (nodes with source_file/source_location, links);
- manifest: pyproject.toml, requirements*.txt, Pipfile, package.json, lockfiles, Cargo.toml, go.mod.

Every verified reference carries its evidence {type, source, path, line, verified}; every rejected one its reason.
Nothing here guesses: a reference that cannot be confirmed is rejected, never "corrected" into a real one.
"""

from __future__ import annotations

import json
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..errors import SandboxError
from ..execution.workspace import Workspace
from ..knowledge.repomap import CODE_EXTENSIONS, RepoMap
from ..secret_guard import is_protected_path
from .citations import normalize_path

GRAPH_FILE = "graphify-out/graph.json"
PATH_TOKEN = re.compile(r"(?<![\w/.-])((?:[\w.-]+/)*[\w-]+\.(?:py|pyi|js|jsx|ts|tsx|mjs|go|rs|java|cs|rb|php|json|toml|"
                        r"ya?ml|cfg|ini|txt|md|html|css|sh|lock))(?![\w/-])")
MAX_FILES_INDEXED = 2000
TECH_NAMES = {"node.js", "vue.js", "next.js", "nuxt.js", "express.js", "react.js", "three.js", "d3.js", "chart.js"}


@dataclass
class Check:
    ok: bool
    evidence: dict = field(default_factory=dict)   # when ok
    reason: str = ""                               # when not ok


def _norm_dep(name: str) -> str:
    """PEP 503-style name normalization (also fine for npm/cargo names): case and -_. are not significant."""
    return re.sub(r"[-_.]+", "-", name.strip().lower())


def _line_of(text: str, pattern: str) -> int | None:
    match = re.search(pattern, text, re.MULTILINE)
    return text.count("\n", 0, match.start()) + 1 if match else None


class ReferenceIndex:
    """What the workspace really contains, built once per Research call from the existing tools."""

    def __init__(self, workspace: Workspace):
        self.workspace = workspace
        self.files = workspace.list_files(MAX_FILES_INDEXED)
        self.repo = RepoMap(workspace)
        self.repo.refresh()
        self.graph_nodes, self.graph_links = self._load_graph()
        self.dependencies = self._load_manifests()  # normalized name -> (manifest, line)

    # ------------------------------------------------------------ loaders
    def _load_graph(self) -> tuple[list[dict], list[dict]]:
        try:
            text = self.workspace.read_file(GRAPH_FILE)
            data = json.loads(text) if text else {}
        except (SandboxError, ValueError):
            return [], []
        nodes = [n for n in data.get("nodes") or [] if isinstance(n, dict)]
        links = [link for link in data.get("links") or [] if isinstance(link, dict)]
        return nodes, links

    def _load_manifests(self) -> dict[str, tuple[str, int | None]]:
        found: dict[str, tuple[str, int | None]] = {}
        for rel in self.files:
            name = rel.rsplit("/", 1)[-1]
            if name not in {"pyproject.toml", "Pipfile", "package.json", "package-lock.json", "poetry.lock",
                            "uv.lock", "Cargo.toml", "go.mod"} and not re.fullmatch(r"requirements.*\.txt", name):
                continue
            text = self.workspace.read_file(rel) or ""
            for dep in self._manifest_names(name, text):
                key = _norm_dep(dep)
                if key and key not in found:
                    found[key] = (rel, _line_of(text, re.escape(dep)))
        return found

    @staticmethod
    def _manifest_names(name: str, text: str) -> list[str]:
        spec = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")
        try:
            if name.endswith(".txt"):
                return [m.group(1) for line in text.splitlines()
                        if not line.strip().startswith(("#", "-")) and (m := spec.match(line))]
            if name == "go.mod":
                return re.findall(r"(?m)^\s*(?:require\s+)?([\w.-]+\.[\w./-]+)\s+v[\d.]", text)
            if name.endswith(".json"):
                data = json.loads(text)
                found = [k for key in ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies")
                         for k in (data.get(key) or {})]
                found += [k.rsplit("node_modules/", 1)[-1] for k in (data.get("packages") or {}) if k]
                return found
            data = tomllib.loads(text)
        except (ValueError, tomllib.TOMLDecodeError):
            return []
        names: list[str] = []
        project = data.get("project") or {}
        for entry in [*(project.get("dependencies") or []),
                      *[d for group in (project.get("optional-dependencies") or {}).values() for d in group],
                      *[d for group in (data.get("dependency-groups") or {}).values() for d in group
                        if isinstance(d, str)]]:
            if isinstance(entry, str) and (m := spec.match(entry)):
                names.append(m.group(1))
        poetry = (data.get("tool") or {}).get("poetry") or {}
        names += [k for k in (poetry.get("dependencies") or {}) if k != "python"]
        names += [k for key in ("packages", "dev-packages", "dependencies", "dev-dependencies") for k in
                  (data.get(key) or {} if isinstance(data.get(key), dict) else {})]
        names += [p.get("name", "") for p in data.get("package") or [] if isinstance(p, dict)]  # lockfiles
        return names

    # ------------------------------------------------------------ checks
    def file(self, raw: object) -> Check:
        path = normalize_path((raw.get("path") or raw.get("file")) if isinstance(raw, dict) else raw)
        if not path:
            return Check(False, reason="no path")
        try:
            target = self.workspace.resolve(path)
        except SandboxError as exc:
            return Check(False, reason=f"outside the workspace or not allowed: {exc}")
        if is_protected_path(target):
            return Check(False, reason="protected file (never read nor cited)")
        rel = self.workspace.relative(target)
        if target.is_dir():
            return Check(True, {"type": "directory", "path": rel, "source": "filesystem", "verified": True})
        if not target.is_file():
            return Check(False, reason="file does not exist")
        if self.workspace.read_file(rel) is None:
            return Check(False, reason="file is not readable text (binary)")
        return Check(True, {"type": "file", "path": rel, "source": "filesystem", "verified": True})

    def mentions_missing_path(self, text: str) -> list[str]:
        """Path-like tokens in free text that match nothing in the workspace (an inference cannot invent a file)."""
        missing = []
        for token in dict.fromkeys(PATH_TOKEN.findall(text or "")):
            path = normalize_path(token)
            if path.lower() in TECH_NAMES or self.file(path).ok or ("/" not in path and any(f.rsplit("/", 1)[-1] == path for f in self.files)):
                continue
            missing.append(path)
        return missing

    def _symbols_of(self, rel: str) -> list[str]:
        symbols, _ = self.repo.entries.get(rel, ([], []))
        names = []
        for s in symbols:
            base = s.removeprefix("class ").split("[", 1)[0].removesuffix("()")
            names.append(base)
            if "[" in s:
                names += [f"{base}.{m.strip()}" for m in s.split("[", 1)[1].rstrip("]").split(",")]
        return names

    def _module_file(self, module: str) -> str | None:
        base = module.strip().strip(".").replace(".", "/")
        for candidate in (f"{base}.py", f"{base}/__init__.py", f"src/{base}.py", f"src/{base}/__init__.py",
                          *(f"{base}{ext}" for ext in CODE_EXTENSIONS)):
            if candidate in self.files:
                return candidate
        return None

    def symbol(self, raw: object) -> Check:
        if isinstance(raw, dict):
            name = str(raw.get("symbol") or raw.get("name") or "").strip()
            path = normalize_path(raw.get("file") or raw.get("path"))
            kind = str(raw.get("kind") or "").lower()
        else:
            name, path, kind = str(raw or "").strip(), "", ""
        name = name.removeprefix("class ").removesuffix("()").strip("`")
        if not name:
            return Check(False, reason="no symbol name")
        if kind in {"module", "package"} or (not path and re.fullmatch(r"[A-Za-z_]\w*(\.[A-Za-z_]\w*)+", name)
                                             and self._module_file(name)):
            module_file = self._module_file(name)
            if module_file and (not path or path == module_file):
                return Check(True, {"type": "module", "symbol": name, "path": module_file, "line": 1,
                                    "source": "filesystem", "verified": True})
            return Check(False, reason=f"module {name} does not resolve to a workspace file")
        if path:
            located = self.file(path)
            if not located.ok:
                return Check(False, reason=f"{path}: {located.reason}")
            path = located.evidence["path"]
        short = name.rsplit(".", 1)[-1]
        for node in self.graph_nodes:  # Graphify confirms the symbol with its own location
            label = str(node.get("label") or "").removesuffix("()")
            src = normalize_path(node.get("source_file"))
            if (label == name or (label.lstrip(".") == short and path)) and src and (not path or src == path) and src in self.files:
                loc = re.match(r"L(\d+)", str(node.get("source_location") or ""))
                return Check(True, {"type": "symbol", "symbol": name, "path": src,
                                    "line": int(loc.group(1)) if loc else None, "source": "graphify",
                                    "verified": True})
        candidates = [path] if path else list(self.repo.entries)
        for rel in candidates:
            if name in self._symbols_of(rel):  # "add", "Cart" or "Cart.total": exact, never a partial match
                text = self.workspace.read_file(rel) or ""
                line = _line_of(text, rf"^[ \t]*(?:export\s+)?(?:async\s+)?(?:def|class|function|const|let|fn|func|"
                                      rf"interface|type|struct)\s+{re.escape(short)}\b")
                return Check(True, {"type": "symbol", "symbol": name, "path": rel, "line": line,
                                    "source": "repo_map", "verified": True})
        where = f" in {path}" if path else " in the workspace"
        return Check(False, reason=f"symbol {name} not found{where} (repo map / Graphify)")

    def dependency(self, raw: object) -> Check:
        name = str((raw.get("name") if isinstance(raw, dict) else raw) or "").strip().strip("`")
        name = re.split(r"[\s<>=!~;\[@]", name, maxsplit=1)[0] if name else ""
        if not name:
            return Check(False, reason="no dependency name")
        hit = self.dependencies.get(_norm_dep(name))
        if hit:
            return Check(True, {"type": "dependency", "name": name, "path": hit[0], "line": hit[1],
                                "source": "manifest", "verified": True})
        top = name.split(".")[0]
        for rel, (_, imports) in self.repo.entries.items():  # imported by workspace code (repo map / AST)
            if any(imp == name or imp.split(".")[0] == top for imp in imports if not imp.startswith(".")):
                text = self.workspace.read_file(rel) or ""
                line = _line_of(text, rf"^[ \t]*(?:from\s+{re.escape(top)}\b|import\s+{re.escape(top)}\b|.*require\(\s*"
                                      rf"['\"]{re.escape(name)}|.*from\s+['\"]{re.escape(name)})")
                return Check(True, {"type": "import", "name": name, "path": rel, "line": line, "source": "repo_map",
                                    "verified": True})
        return Check(False, reason=f"dependency {name} is not declared in any manifest nor imported by workspace code")

    def relation(self, raw: object) -> Check:
        if not isinstance(raw, dict) or not raw.get("from") or not raw.get("to"):
            return Check(False, reason="not a verifiable relation (needs from/to)")
        src = self.file(raw.get("from"))
        if not src.ok or src.evidence["type"] != "file":
            return Check(False, reason=f"relation source {raw.get('from')}: {src.reason or 'not a file'}")
        frm, to = src.evidence["path"], normalize_path(raw.get("to"))
        to_file = to if to in self.files else self._module_file(to.removesuffix(".py").replace("/", "."))
        if self.graph_links and to_file:
            ids = {n.get("id"): normalize_path(n.get("source_file")) for n in self.graph_nodes}
            for link in self.graph_links:
                pair = {ids.get(link.get("source")), ids.get(link.get("target"))}
                if pair == {frm, to_file}:
                    return Check(True, {"type": "relation", "path": frm, "to": to_file,
                                        "relation": str(link.get("relation") or "related"), "source": "graphify",
                                        "verified": True})
        _, imports = self.repo.entries.get(frm, ([], []))
        targets = {to.removesuffix(".py").replace("/", "."), Path(to).stem}
        if to_file:
            targets |= {to_file.removesuffix(".py").replace("/", "."), Path(to_file).stem}
        for imp in imports:
            if imp.lstrip(".") in targets or imp.lstrip(".").split(".")[-1] in targets:
                return Check(True, {"type": "relation", "path": frm, "to": to_file or to, "relation": "imports",
                                    "source": "repo_map", "verified": True})
        return Check(False, reason=f"no relation {frm} -> {to} in Graphify or the repo map")


def describe(evidence: dict) -> str:
    """One OBSERVED line for the Developer, with where it was verified."""
    loc = evidence.get("path", "") + (f":{evidence['line']}" if evidence.get("line") else "")
    kind = evidence["type"]
    if kind in {"file", "directory"}:
        text = f"{kind} {evidence['path']} exists"
    elif kind in {"symbol", "module"}:
        text = f"{kind} {evidence['symbol']} defined at {loc}"
    elif kind == "dependency":
        text = f"dependency {evidence['name']} declared in {loc}"
    elif kind == "import":
        text = f"{evidence['name']} imported at {loc} (not declared in a manifest)"
    elif kind == "relation":
        text = f"{evidence['path']} {evidence['relation']} {evidence['to']}"
    else:
        text = loc
    return f"{text} [{evidence['source']}]"


def as_strings(values: Any) -> list[str]:
    return [str(x)[:300] for x in values or [] if isinstance(x, (str, int, float)) and str(x).strip()]
