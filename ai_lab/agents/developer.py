"""Developer agent: turns context into file changes + optional commands.

It never touches the disk itself. It replies in a block format (more robust
than JSON for code, especially with small local models) that the orchestrator
validates and applies through the workspace guard and command policy.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

from ..errors import AgentOutputError
from ..editing import parse_patches
from .base import Agent

SYSTEM_PROMPT = """You are the Developer agent of AI Project Lab, an autonomous software engineering system.
You implement the goal inside a project workspace. You cannot run tools yourself: you reply with file
changes and optional commands; the system validates them, applies them, runs the tests and sends your
work to an independent reviewer.

REPLY FORMAT (strict - nothing outside these blocks except the SUMMARY line):

SUMMARY: <one line describing what you changed>

<<<FILE: relative/path/to/file.ext
<the COMPLETE new content of the file - never partial, never "..." or "unchanged">
FILE>>>

<<<DELETE: relative/path/to/obsolete_file.ext>>>

<<<COMMAND: <one command, e.g. npm install express>>>>

GUIDELINES
- Paths are relative to the project root and use forward slashes.
- Write complete files. Only include files you create or change.
- Always add or update automated tests for the behaviour you implement (pytest for Python,
  the project's runner otherwise). Tests are run automatically - do not add a COMMAND to run them.
- If there are current problems (failing tests, review issues), fix them first and change as little else as possible.
- COMMAND is only for setup such as installing dependencies. No pipes, redirection, &&, or shells.
  Commands can be rejected by the security policy.
- Never create or edit .env files, keys or credentials; use .env.example with dummy values.
"""

BLOCK_RE = re.compile(
    r"^<<<FILE:[ \t]*(?P<path>[^\n]+?)[ \t]*\n(?P<body>.*?)^FILE>>>[ \t]*$"
    r"|^<<<DELETE:[ \t]*(?P<delete>[^\n]+?)[ \t]*>>>[ \t]*$"
    r"|^<<<COMMAND:[ \t]*(?P<command>[^\n]+?)[ \t]*>>>[ \t]*$",
    re.M | re.S,
)
SUMMARY_RE = re.compile(r"^\s*SUMMARY:\s*(.+)$", re.M)
FENCE_RE = re.compile(r"^```[\w+-]*[ \t]*\n(.*?)\n?```[ \t]*\n?$", re.S)


@dataclass
class FileChange:
    path: str
    content: str


@dataclass
class DeveloperResult:
    summary: str
    files: list[FileChange] = field(default_factory=list)
    deletes: list[str] = field(default_factory=list)
    commands: list[str] = field(default_factory=list)
    patches: list = field(default_factory=list)  # editing.Patch (PATCH_EDITING_ENABLED)
    provider: str | None = None
    model: str | None = None

    @property
    def is_empty(self) -> bool:
        return not (self.files or self.deletes or self.commands or self.patches)

    def to_dict(self) -> dict:
        data = asdict(self)
        data["files"] = [f.path for f in self.files]  # contents live in git, not in state
        data["patches"] = [p.path for p in self.patches]
        return data


def parse_developer_output(text: str) -> DeveloperResult:
    summary_match = SUMMARY_RE.search(text)
    result = DeveloperResult(summary=summary_match.group(1).strip() if summary_match else "")
    for match in BLOCK_RE.finditer(text):
        if match.group("path") is not None:
            body = match.group("body")
            fenced = FENCE_RE.match(body)
            if fenced:  # models often wrap file bodies in ``` fences
                body = fenced.group(1) + "\n"
            result.files.append(FileChange(match.group("path").strip().strip("`\"'"), body))
        elif match.group("delete") is not None:
            result.deletes.append(match.group("delete").strip().strip("`\"'"))
        else:
            result.commands.append(match.group("command").strip())
    result.patches = parse_patches(text)
    if result.is_empty and not summary_match:
        raise AgentOutputError("no SUMMARY line and no <<<FILE/<<<DELETE/<<<COMMAND blocks found")
    if not result.summary:
        touched = [f.path for f in result.files] + [p.path for p in result.patches]
        result.summary = f"update {', '.join(touched[:3]) or 'project'}"
    return result


PATCH_PROMPT = """
EDITING EXISTING FILES WITH PATCHES (preferred for existing files larger than ~2000 characters)
Instead of rewriting a whole existing file, send search/replace edits. Use the sha256 shown for the file
(in "## path (sha256:...)" headers or in read_file results). Each SEARCH block must match the current file
EXACTLY and only once: include enough surrounding lines. New or small files: use a FILE block.

<<<PATCH: relative/path.py sha256:<hash you saw>
<<<<<<< SEARCH
exact existing lines
=======
new lines
>>>>>>> REPLACE
PATCH>>>
"""


class DeveloperAgent(Agent):
    name = "developer"
    patch_editing = False  # set by the orchestrator (PATCH_EDITING_ENABLED)

    async def run(self, context: str) -> DeveloperResult:
        system = SYSTEM_PROMPT + (PATCH_PROMPT if self.patch_editing else "")
        system += f"\nPROJECT RULES (mandatory)\n{self.rules}\n" if self.rules else ""
        system += f"\n{self.guidance}\n" if self.guidance else ""
        result, response = await self._ask([{"role": "user", "content": context}], system, parse_developer_output)
        result.provider, result.model = response.provider, response.model
        return result
