"""Error hierarchy.

Infrastructure errors (provider, sandbox, git, configuration) are kept separate
from failures of the generated code (tests, review) so the orchestrator never
mistakes a network outage for a bad implementation.
"""

from __future__ import annotations


class AILabError(Exception):
    """Base class for every AI Project Lab error."""


class ConfigurationError(AILabError):
    pass


class ProviderError(AILabError):
    def __init__(self, message: str, provider: str | None = None, status: int | None = None):
        super().__init__(message)
        self.provider = provider
        self.status = status


class RateLimitError(ProviderError):
    """Quota or rate limit reached (HTTP 429, subscription usage limit...)."""


class ProviderAuthError(ProviderError):
    pass


class ProviderUnavailableError(ProviderError):
    """Provider not reachable or not installed."""


class ProviderTimeoutError(ProviderUnavailableError):
    """The provider did not answer in time (a subclass: existing handling of 'unavailable' still applies)."""


class AgentOutputError(AILabError):
    """The model answered, but not in the required format."""


class ExecutionError(AILabError):
    pass


class SandboxError(AILabError):
    """Operation rejected by the workspace guard (e.g. path outside workspace)."""


class PolicyDenied(SandboxError):
    """Command rejected by the command policy."""


class TestFailure(AILabError):
    __test__ = False  # not a pytest test class


class ReviewFailure(AILabError):
    pass


class GitError(AILabError):
    pass


class GraphError(AILabError):
    pass


class PlanningError(AILabError):
    pass
