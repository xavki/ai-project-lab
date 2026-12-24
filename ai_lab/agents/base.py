"""Agent interface. Agents depend on an `LLM` protocol, never on a provider."""

from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol, TypeVar

from ..errors import AgentOutputError
from ..providers.base import Message, ProviderResponse

T = TypeVar("T")


class LLM(Protocol):
    async def generate(self, messages: list[Message], system: str | None = None,
                       json_mode: bool = False) -> ProviderResponse: ...


def load_rules(rules_dir: Path, names: tuple[str, ...]) -> str:
    """Project rules (rules/*.md) - they take priority over provider defaults."""
    parts = []
    for name in names:
        path = rules_dir / f"{name}.md"
        if path.is_file():
            parts.append(path.read_text(encoding="utf-8").strip())
    return "\n\n".join(parts)


class Agent(ABC):
    name: str = "agent"

    def __init__(self, llm: LLM, rules: str = ""):
        self.llm = llm
        self.rules = rules
        self.guidance = ""  # per-phase skills / language rules, set by the orchestrator

    @abstractmethod
    async def run(self, context: Any) -> Any: ...

    async def _ask(self, messages: list[Message], system: str, parse: Callable[[str], T],
                   json_mode: bool = False) -> tuple[T, ProviderResponse]:
        """Call the model and parse; on a format error, ask once for a corrected reply."""
        response = await self.llm.generate(messages, system=system, json_mode=json_mode)
        try:
            return parse(response.text), response
        except AgentOutputError as exc:
            retry = messages + [
                {"role": "assistant", "content": response.text[:6000]},
                {"role": "user", "content": f"Your reply could not be processed: {exc}. "
                                            "Reply again, following the required format exactly."},
            ]
            response = await self.llm.generate(retry, system=system, json_mode=json_mode)
            return parse(response.text), response


def extract_json(text: str) -> dict:
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.I)
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError:
        start, end = cleaned.find("{"), cleaned.rfind("}")
        if start == -1 or end <= start:
            raise AgentOutputError("no JSON object found") from None
        try:
            data = json.loads(cleaned[start:end + 1])
        except json.JSONDecodeError as exc:
            raise AgentOutputError(f"invalid JSON: {exc}") from None
    if not isinstance(data, dict):
        raise AgentOutputError("top-level JSON value must be an object")
    return data
