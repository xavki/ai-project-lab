"""Native repo map: symbols and imports per file, ranked by keyword overlap.

Zero dependencies, no LLM. Used when Graphify is not installed or disabled.
"""

from __future__ import annotations

import ast
import re

from ..execution.workspace import Workspace
from .base import KnowledgeProvider, KnowledgeResult

CODE_EXTENSIONS = (".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".go", ".rs", ".java", ".cs", ".rb", ".php")
JS_SYMBOL = re.compile(r"^\s*(?:export\s+(?:default\s+)?)?(?:async\s+)?(?:function\*?|class|const|let|interface|type|enum)\s+([A-Za-z_$][\w$]*)", re.M)
JS_IMPORT = re.compile(r"""(?:import\s[^'"]*from\s*|require\()\s*['"]([^'"]+)['"]""")
GENERIC_SYMBOL = re.compile(r"^\s*(?:pub\s+)?(?:func|fn|def|class|struct|interface|type|public\s+class)\s+([A-Za-z_]\w*)", re.M)
WORD = re.compile(r"[A-Za-z][A-Za-z0-9]{2,}")
MAX_FILE_BYTES = 200_000


def _words(text: str) -> set[str]:
    words: set[str] = set()
    for token in WORD.findall(text):
        words.add(token.lower())
        words.update(p.lower() for p in re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])", token) if len(p) > 2)
    return words


class RepoMap(KnowledgeProvider):
    name = "repomap"

    def __init__(self, workspace: Workspace):
        self.workspace = workspace
        self.entries: dict[str, tuple[list[str], list[str]]] = {}  # path -> (symbols, imports)

    def refresh(self) -> None:
        entries = {}
        for rel in self.workspace.list_files():
            if not rel.endswith(CODE_EXTENSIONS):
                continue
            path = self.workspace.root / rel
            try:
                if path.stat().st_size > MAX_FILE_BYTES:
                    continue
            except OSError:
                continue
            text = self.workspace.read_file(rel) or ""
            entries[rel] = self._analyze(rel, text)
        self.entries = entries

    @staticmethod
    def _analyze(rel: str, text: str) -> tuple[list[str], list[str]]:
        if rel.endswith(".py"):
            try:
                tree = ast.parse(text)
            except SyntaxError:
                return GENERIC_SYMBOL.findall(text), []
            symbols, imports = [], []
            for node in tree.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    symbols.append(f"{node.name}()")
                elif isinstance(node, ast.ClassDef):
                    methods = [n.name for n in node.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                               and not n.name.startswith("__")]
                    symbols.append(f"class {node.name}" + (f"[{', '.join(methods[:8])}]" if methods else ""))
                elif isinstance(node, ast.Import):
                    imports.extend(a.name for a in node.names)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    imports.append(("." * node.level) + node.module)
            return symbols, imports
        if rel.endswith((".js", ".jsx", ".ts", ".tsx", ".mjs")):
            return JS_SYMBOL.findall(text), JS_IMPORT.findall(text)
        return GENERIC_SYMBOL.findall(text), []

    def query(self, question: str, budget_tokens: int = 1500) -> KnowledgeResult:
        if not self.entries:
            self.refresh()
        if not self.entries:
            return KnowledgeResult(source=self.name)
        terms = _words(question)
        scored = []
        for rel, (symbols, imports) in self.entries.items():
            haystack = _words(rel + " " + " ".join(symbols))
            score = len(terms & haystack) + (0.5 if "test" not in rel.lower() else 0)
            scored.append((score, rel))
        scored.sort(key=lambda s: (-s[0], s[1]))
        budget_chars = budget_tokens * 4
        lines, files = ["Repo map (file: symbols | imports):"], []
        for _, rel in scored:
            symbols, imports = self.entries[rel]
            line = f"- {rel}: {', '.join(symbols[:15]) or '-'}" + (f" | imports {', '.join(imports[:10])}" if imports else "")
            if sum(len(x) for x in lines) + len(line) > budget_chars:
                break
            lines.append(line)
            files.append(rel)
        relevant = [rel for score, rel in scored if score >= 1][:10]
        return KnowledgeResult("\n".join(lines), relevant, self.name)
