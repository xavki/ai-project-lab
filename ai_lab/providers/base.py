"""Provider abstraction. Agents never talk to a concrete provider."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

Message = dict[str, str]  # {"role": "user" | "assistant", "content": "..."}


@dataclass
class ProviderResponse:
    text: str
    provider: str
    model: str | None
    duration: float = 0.0
    usage: dict[str, Any] = field(default_factory=dict)


class AIProvider(ABC):
    name: str = "base"

    @abstractmethod
    async def generate(self, messages: list[Message], model: str | None = None,
                       system: str | None = None, tools: list[dict] | None = None,
                       json_mode: bool = False) -> ProviderResponse:
        """Return the model's answer. `json_mode` is a best-effort hint.

        `tools` is reserved for native tool calling (later phases); providers that
        do not support it must ignore it rather than fail.
        """
        raise NotImplementedError

    async def health(self) -> str:
        """Short human-readable status; raise ProviderError if unusable."""
        return "ok"


def render_transcript(messages: list[Message]) -> str:
    """Flatten a conversation for providers that only accept one prompt."""
    if len(messages) == 1:
        return messages[0]["content"]
    parts = []
    for msg in messages:
        label = "USER" if msg["role"] == "user" else "YOUR PREVIOUS REPLY"
        parts.append(f"### {label}\n{msg['content']}")
    return "\n\n".join(parts)
