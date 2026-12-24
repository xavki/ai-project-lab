"""Graphify integration (structural knowledge graph of the workspace).

Uses only Graphify's LLM-free code path: `graphify update . --no-cluster` to
(re)build `graphify-out/graph.json` and `graphify query` for BFS context. Runs
with the scrubbed sandbox environment, so no API key is ever handed to it.
"""

from __future__ import annotations

import re
import shutil
import subprocess

from ..errors import ConfigurationError, GraphError
from ..execution.sandbox import Sandbox
from ..execution.workspace import Workspace
from ..knowledge.base import KnowledgeProvider, KnowledgeResult
from ..vcs.infra import InfraArtifacts

NODE_SRC = re.compile(r"^NODE .*?\[src=([^\s\]]+)", re.M)
GRAPH_DIR = "graphify-out"
IGNORED = (".project/", "graphify-out/")
IGNORE_FILE = ".graphifyignore"


class GraphifyKnowledge(KnowledgeProvider):
    name = "graphify"

    def __init__(self, workspace: Workspace, command: str = "graphify", timeout: int = 180):
        self.workspace = workspace
        self.executable = shutil.which(command)
        if not self.executable:
            raise ConfigurationError("graphify is not installed")
        self.timeout = timeout
        self.sandbox = Sandbox()

    def _run(self, *args: str) -> str:
        try:
            proc = subprocess.run([self.executable, *args], cwd=self.workspace.root, env=self.sandbox.env(),
                                  capture_output=True, text=True, encoding="utf-8", errors="replace",
                                  timeout=self.timeout, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise GraphError(f"graphify {args[0]} failed: {exc}") from exc
        if proc.returncode != 0:
            raise GraphError(f"graphify {args[0]} exited {proc.returncode}: {(proc.stderr or proc.stdout)[-500:]}")
        return proc.stdout

    def has_graph(self) -> bool:
        return (self.workspace.root / GRAPH_DIR / "graph.json").is_file()

    def _ensure_ignore(self) -> None:
        """Keep planning docs and the graph itself out of the code graph.

        The file is recorded as an infrastructure artifact only when it did not exist or was still exactly
        what we generated: if the user edited it, the missing lines are added but the file stays a user
        change (never hidden from checkpoints)."""
        path = self.workspace.root / IGNORE_FILE
        infra = InfraArtifacts(self.workspace.root)
        ours = not path.is_file() or infra.is_generated(IGNORE_FILE)
        current = path.read_text(encoding="utf-8").splitlines() if path.is_file() else []
        missing = [line for line in IGNORED if line not in current]
        if missing:
            path.write_text("\n".join(current + missing) + "\n", encoding="utf-8")
            if ours:
                infra.record(IGNORE_FILE)

    def refresh(self) -> None:
        if not self.workspace.list_files():
            return
        self._ensure_ignore()
        # --force: after refactors that delete code the graph legitimately shrinks.
        self._run("update", ".", "--no-cluster", "--force")

    def query(self, question: str, budget_tokens: int = 1500) -> KnowledgeResult:
        if not self.has_graph():
            return KnowledgeResult(source=self.name)
        out = self._run("query", question[:500], "--budget", str(budget_tokens))
        files: list[str] = []
        for src in NODE_SRC.findall(out):
            src = src.replace("\\", "/").removeprefix("./")
            if src and src not in files:
                files.append(src)
        # Graphify may exceed --budget ("edges are never dropped"); enforce it (~4 chars per token).
        text = out.strip()
        limit = budget_tokens * 4
        if len(text) > limit:
            text = text[:limit].rsplit("\n", 1)[0] + "\n... [truncated to the context budget]"
        return KnowledgeResult(text, files[:10], self.name)

    def status(self) -> str:
        return f"graphify ({self.executable}){'' if self.has_graph() else ', no graph yet'}"
