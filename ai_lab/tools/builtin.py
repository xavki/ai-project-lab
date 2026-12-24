"""Initial tool set. Read-only unless marked privileged."""

from __future__ import annotations

import fnmatch
import hashlib
import re
from typing import ClassVar

from ..errors import AILabError, SandboxError
from .base import Tool, ToolContext, ToolError

MAX_LIST = 500
MAX_MATCHES = 100


def _s(desc: str, required: bool = False) -> dict:
    return {"type": "string", "required": required, "description": desc}


def _i(desc: str) -> dict:
    return {"type": "integer", "required": False, "description": desc}


class ReadFile(Tool):
    name = "read_file"
    description = "Read a text file of the project (optionally a line range). Secret files are never readable."
    parameters: ClassVar[dict[str, dict]] = {"path": _s("relative path", True), "start_line": _i("first line, 1-based"),
                  "end_line": _i("last line, inclusive")}

    async def execute(self, arguments: dict, ctx: ToolContext) -> str:
        path = arguments["path"]
        try:
            ctx.workspace.resolve(path)  # rejects traversal, absolute paths, symlinks escaping the workspace
        except SandboxError as exc:
            raise ToolError("PATH_REJECTED", str(exc)) from None
        text = ctx.workspace.read_file(path)
        if text is None:
            raise ToolError("NOT_READABLE", f"{path}: missing, binary or protected (secrets are never readable)")
        ctx.files_loaded.add(path)
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
        lines = text.splitlines()
        start, end = arguments.get("start_line") or 1, arguments.get("end_line") or len(lines)
        start, end = max(1, start), min(len(lines), end)
        body = "\n".join(f"{n:>5} | {line}" for n, line in enumerate(lines[start - 1:end], start))
        return f"file: {path} (lines {start}-{end} of {len(lines)}, sha256:{digest})\n{body}"


class ListFiles(Tool):
    name = "list_files"
    description = "List project files, optionally filtered by a glob pattern (e.g. 'src/**/*.py' or '*.ts')."
    parameters: ClassVar[dict[str, dict]] = {"pattern": _s("glob pattern")}

    async def execute(self, arguments: dict, ctx: ToolContext) -> str:
        pattern = arguments.get("pattern")
        files = [f for f in ctx.workspace.list_files()
                 if not pattern or fnmatch.fnmatch(f, pattern) or fnmatch.fnmatch(f.rsplit("/", 1)[-1], pattern)]
        extra = f"\n[{len(files) - MAX_LIST} more not shown]" if len(files) > MAX_LIST else ""
        return "\n".join(files[:MAX_LIST]) + extra if files else "(no files)"


class Search(Tool):
    name = "search"
    description = "Search text in project files. Returns file:line: text. Secret files are skipped."
    parameters: ClassVar[dict[str, dict]] = {"query": _s("text to find", True), "regex": {"type": "boolean", "required": False,
                                                               "description": "treat query as a regex"},
                  "path_glob": _s("restrict to files matching this glob")}

    async def execute(self, arguments: dict, ctx: ToolContext) -> str:
        query = arguments["query"]
        try:
            matcher = re.compile(query if arguments.get("regex") else re.escape(query), re.IGNORECASE)
        except re.error as exc:
            raise ToolError("INVALID_ARGUMENTS", f"bad regex: {exc}") from None
        glob = arguments.get("path_glob")
        hits: list[str] = []
        for rel in ctx.workspace.list_files():
            if glob and not fnmatch.fnmatch(rel, glob):
                continue
            text = ctx.workspace.read_file(rel)
            if not text:
                continue
            for n, line in enumerate(text.splitlines(), 1):
                if matcher.search(line):
                    hits.append(f"{rel}:{n}: {line.strip()[:200]}")
                    if len(hits) >= MAX_MATCHES:
                        return "\n".join(hits) + f"\n[stopped at {MAX_MATCHES} matches; refine the query]"
        return "\n".join(hits) or "(no matches)"


class FindSymbol(Tool):
    name = "find_symbol"
    description = "Find where a function/class/variable is defined."
    parameters: ClassVar[dict[str, dict]] = {"name": _s("symbol name", True)}

    async def execute(self, arguments: dict, ctx: ToolContext) -> str:
        name = re.escape(arguments["name"])
        pattern = re.compile(rf"^\s*(?:export\s+)?(?:async\s+)?(?:def|class|function|const|let|var|interface|type|"
                             rf"func|fn|struct)\s+{name}\b|^\s*{name}\s*=", re.MULTILINE)
        hits = []
        for rel in ctx.workspace.list_files():
            text = ctx.workspace.read_file(rel)
            for m in pattern.finditer(text or ""):
                line = text[:m.start()].count("\n") + 1  # type: ignore[union-attr]
                hits.append(f"{rel}:{line}: {m.group(0).strip()}")
        return "\n".join(hits[:MAX_MATCHES]) or f"(no definition of {arguments['name']} found)"


class _GitTool(Tool):
    def _git(self, ctx: ToolContext):
        if ctx.git is None or not ctx.git.is_repo():
            raise ToolError("UNAVAILABLE", "no git repository")
        return ctx.git


class GitStatus(_GitTool):
    name = "git_status"
    description = "Working tree status (porcelain)."
    parameters: ClassVar[dict[str, dict]] = {}

    async def execute(self, arguments: dict, ctx: ToolContext) -> str:
        return self._git(ctx).status() or "(clean)"


class GitDiff(_GitTool):
    name = "git_diff"
    description = "Diff of all changes since the current phase started (or since HEAD with since='head')."
    parameters: ClassVar[dict[str, dict]] = {"since": _s("'phase' (default) or 'head'")}

    def __init__(self, phase_base=lambda: None):
        self.phase_base = phase_base

    async def execute(self, arguments: dict, ctx: ToolContext) -> str:
        git = self._git(ctx)
        base = git.head() if arguments.get("since") == "head" else self.phase_base()
        return git.diff(base) or "(no changes)"


class GitLog(_GitTool):
    name = "git_log"
    description = "Recent commits."
    parameters: ClassVar[dict[str, dict]] = {"limit": _i("number of commits (default 15, max 50)")}

    async def execute(self, arguments: dict, ctx: ToolContext) -> str:
        return self._git(ctx).log_lines(max(1, min(50, arguments.get("limit") or 15))) or "(no commits)"


class GraphQuery(Tool):
    name = "graph_query"
    description = "Ask the structural index (Graphify / repo map) which code relates to a question."
    parameters: ClassVar[dict[str, dict]] = {"question": _s("question about the code structure", True)}

    async def execute(self, arguments: dict, ctx: ToolContext) -> str:
        if ctx.knowledge is None:
            raise ToolError("UNAVAILABLE", "no knowledge layer")
        try:
            result = ctx.knowledge.query(arguments["question"], 1200)
        except AILabError as exc:
            raise ToolError("UNAVAILABLE", str(exc)) from None
        files = f"\nrelevant files: {', '.join(result.files)}" if result.files else ""
        return (result.text or "(no structural context)") + files


class GraphPath(Tool):
    name = "graph_path"
    description = "Shortest dependency path between two symbols/files (Graphify only)."
    parameters: ClassVar[dict[str, dict]] = {"source": _s("from", True), "target": _s("to", True)}

    async def execute(self, arguments: dict, ctx: ToolContext) -> str:
        run = getattr(ctx.knowledge, "_run", None)
        if run is None or getattr(ctx.knowledge, "name", "") != "graphify":
            raise ToolError("UNAVAILABLE", "graph_path needs Graphify (the repo map has no call graph)")
        try:
            return run("path", arguments["source"], arguments["target"])
        except AILabError as exc:
            raise ToolError("UNAVAILABLE", str(exc)) from None


class ReadProjectState(Tool):
    name = "read_project_state"
    description = "Current run state: phases and progress (.project/STATE.md)."
    parameters: ClassVar[dict[str, dict]] = {}

    async def execute(self, arguments: dict, ctx: ToolContext) -> str:
        path = ctx.artifacts_root / "STATE.md" if ctx.artifacts_root else None
        if path is None or not path.is_file():
            raise ToolError("UNAVAILABLE", "no project state yet")
        return path.read_text(encoding="utf-8")


class ReadPhase(Tool):
    name = "read_phase"
    description = "Plan, research or verification of a phase (default: all documents of the given phase)."
    parameters: ClassVar[dict[str, dict]] = {"phase_id": _s("e.g. 01-foundation", True), "document": _s("PLAN | RESEARCH | VERIFICATION")}

    async def execute(self, arguments: dict, ctx: ToolContext) -> str:
        phase_id = arguments["phase_id"]
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,60}", phase_id):
            raise ToolError("INVALID_ARGUMENTS", "invalid phase id")
        base = ctx.artifacts_root / "phases" / phase_id if ctx.artifacts_root else None
        if base is None or not base.is_dir():
            raise ToolError("NOT_FOUND", f"no phase {phase_id}")
        docs = [arguments["document"].upper()] if arguments.get("document") else ["PLAN", "RESEARCH", "VERIFICATION"]
        parts = [f"## {d}\n{(base / f'{d}.md').read_text(encoding='utf-8')}" for d in docs
                 if (base / f"{d}.md").is_file()]
        return "\n\n".join(parts) or "(no documents)"


class RunTests(Tool):
    name = "run_tests"
    description = "Run the project's test suite (through the command policy and sandbox)."
    parameters: ClassVar[dict[str, dict]] = {}
    privileged = True

    async def execute(self, arguments: dict, ctx: ToolContext) -> str:
        if ctx.tests is None:
            raise ToolError("UNAVAILABLE", "no test runner")
        report = ctx.tests.run()
        failures = "\n".join(report.failures[:30])
        return f"{report.summary()}\n{failures}\n{report.output[-4000:]}".strip()


def builtin_tools(phase_base=lambda: None) -> list[Tool]:
    return [ReadFile(), ListFiles(), Search(), FindSymbol(), GitStatus(), GitDiff(phase_base), GitLog(),
            GraphQuery(), GraphPath(), ReadProjectState(), ReadPhase(), RunTests()]
