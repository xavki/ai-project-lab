"""Knowledge layer selection: Graphify when available, native repo map otherwise."""

from __future__ import annotations

from ..config import Settings
from ..errors import ConfigurationError
from ..execution.workspace import Workspace
from .base import KnowledgeProvider, KnowledgeResult, NullKnowledge
from .repomap import RepoMap


def create_knowledge(settings: Settings, workspace: Workspace) -> KnowledgeProvider:
    if settings.graphify_enabled:
        from ..integrations.graphify import GraphifyKnowledge
        try:
            return GraphifyKnowledge(workspace)
        except ConfigurationError:
            if settings.graphify_required:
                raise ConfigurationError("GRAPHIFY_REQUIRED=true but graphify is not installed") from None
    return RepoMap(workspace)


__all__ = ["KnowledgeProvider", "KnowledgeResult", "NullKnowledge", "RepoMap", "create_knowledge"]
