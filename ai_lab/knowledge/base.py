"""Knowledge layer: structural context about the workspace.

It is an index, never the source of truth (files + git + tests are). Every
implementation is optional; failures degrade to "no extra context".
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass
class KnowledgeResult:
    text: str = ""
    files: list[str] = field(default_factory=list)  # most relevant first
    source: str = "none"


class KnowledgeProvider(ABC):
    name = "none"

    @abstractmethod
    def refresh(self) -> None:
        """Update the index after code changes."""

    @abstractmethod
    def query(self, question: str, budget_tokens: int = 1500) -> KnowledgeResult: ...

    def status(self) -> str:
        return self.name


class NullKnowledge(KnowledgeProvider):
    name = "disabled"

    def refresh(self) -> None:
        pass

    def query(self, question: str, budget_tokens: int = 1500) -> KnowledgeResult:
        return KnowledgeResult()
