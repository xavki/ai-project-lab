"""Tool abstraction shared by every provider (no native function calling assumed).

Security model:
- read-only tools (`privileged=False`) cannot change anything;
- privileged tools (commands, writes) always need authorization and run
  through the command policy and the sandbox;
- every result is untrusted DATA: it is redacted, truncated and wrapped in a
  <tool_result> envelope that the model is told never to obey.
"""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, ClassVar

from ..secret_guard import Redactor, redaction_note

TYPES = {"string": str, "integer": int, "boolean": bool}


class ToolError(Exception):
    """Structured error returned to the model (never crashes the conversation)."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass
class ToolContext:
    """What tools may use. Built by the orchestrator; tests can build a minimal one."""
    workspace: Any
    git: Any = None
    knowledge: Any = None
    tests: Any = None
    artifacts_root: Any = None  # Path to .project/
    redactor: Redactor = field(default_factory=Redactor)
    max_file_size: int = 20000
    files_loaded: set[str] = field(default_factory=set)


class Tool(ABC):
    name: str = ""
    description: str = ""
    parameters: ClassVar[dict[str, dict]] = {}  # name -> {"type": "string"|"integer"|"boolean", "required": bool, "description"}
    privileged: bool = False  # False = read-only

    @abstractmethod
    async def execute(self, arguments: dict, ctx: ToolContext) -> str: ...

    def validate(self, arguments: Any) -> dict:
        if not isinstance(arguments, dict):
            raise ToolError("INVALID_ARGUMENTS", "'arguments' must be a JSON object")
        unknown = [k for k in arguments if k not in self.parameters]
        if unknown:
            raise ToolError("INVALID_ARGUMENTS", f"unknown argument(s): {', '.join(unknown)}")
        for key, spec in self.parameters.items():
            if key not in arguments:
                if spec.get("required"):
                    raise ToolError("INVALID_ARGUMENTS", f"missing required argument '{key}'")
                continue
            expected = TYPES[spec["type"]]
            value = arguments[key]
            if not isinstance(value, expected) or (expected is int and isinstance(value, bool)):
                raise ToolError("INVALID_ARGUMENTS", f"argument '{key}' must be of type {spec['type']}")
        return arguments

    def signature(self) -> str:
        params = ", ".join(f"{k}: {v['type']}{'' if v.get('required') else '?'}" for k, v in self.parameters.items())
        kind = "PRIVILEGED (needs authorization)" if self.privileged else "read-only"
        return f"- {self.name}({params}) [{kind}]: {self.description}"


Authorizer = Callable[[Tool, dict], bool | Awaitable[bool]]


@dataclass
class ToolOutcome:
    tool: str
    status: str  # ok | error
    content: str  # already wrapped
    error_code: str | None = None
    duration: float = 0.0
    redactions: int = 0


class ToolRegistry:
    def __init__(self, ctx: ToolContext, authorize: Authorizer | None = None, log: Any = None,
                 agent: str = "agent"):
        self.ctx = ctx
        self.tools: dict[str, Tool] = {}
        self.authorize = authorize
        self.log = log
        self.agent = agent

    def register(self, tool: Tool) -> None:
        if not tool.name or tool.name in self.tools:
            raise ValueError(f"invalid or duplicate tool name {tool.name!r}")
        self.tools[tool.name] = tool

    def describe(self) -> str:
        return "\n".join(t.signature() for t in self.tools.values())

    async def execute(self, name: str, arguments: Any) -> ToolOutcome:
        start = time.monotonic()
        tool = self.tools.get(name)
        try:
            if tool is None:
                raise ToolError("UNKNOWN_TOOL", f"no tool named {name!r}. Available: {', '.join(self.tools)}")
            arguments = tool.validate(arguments)
            if tool.privileged and not await self._authorized(tool, arguments):
                raise ToolError("DENIED", f"'{name}' is privileged and was not authorized")
            raw = await tool.execute(arguments, self.ctx)
            content, redactions = self._envelope(name, "ok", raw)
            outcome = ToolOutcome(name, "ok", content, None, time.monotonic() - start, redactions)
        except ToolError as exc:
            content, redactions = self._envelope(name, "error", f"{exc.code}: {exc}")
            outcome = ToolOutcome(name, "error", content, exc.code, time.monotonic() - start, redactions)
        except Exception as exc:  # noqa: BLE001 - a tool bug must not end the conversation
            content, redactions = self._envelope(name, "error", f"TOOL_FAILED: {type(exc).__name__}: {exc}")
            outcome = ToolOutcome(name, "error", content, "TOOL_FAILED", time.monotonic() - start, redactions)
        if self.log:
            self.log.event("agents", "tool_call", agent=self.agent, result=outcome.status, tool=name,
                           error_code=outcome.error_code, duration=outcome.duration,
                           redactions=outcome.redactions or None, chars=len(outcome.content))
        return outcome

    async def _authorized(self, tool: Tool, arguments: dict) -> bool:
        if self.authorize is None:
            return False  # privileged tools never run without an explicit authorizer
        verdict = self.authorize(tool, arguments)
        if hasattr(verdict, "__await__"):
            verdict = await verdict  # type: ignore[misc]
        return bool(verdict)

    def _envelope(self, name: str, status: str, raw: str) -> tuple[str, int]:
        text, redactions = self.ctx.redactor.apply(raw or "")
        limit = self.ctx.max_file_size
        if len(text) > limit:
            text = text[:limit] + f"\n[truncated: {len(text) - limit} more characters; narrow the request]"
        if redactions:
            text = redaction_note(redactions, "tool result") + text
        text = text.replace("</tool_result>", "<\\/tool_result>")  # the data cannot close its own envelope
        return (f'<tool_result tool="{name}" status="{status}" trusted="false">\n{text}\n</tool_result>',
                redactions)
