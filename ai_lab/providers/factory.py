"""Provider factory + role-bound fallback chain.

New provider kinds are added with `ProviderFactory.register(...)`; agents are
never touched.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from ..errors import (
    ConfigurationError,
    ProviderAuthError,
    ProviderError,
    ProviderUnavailableError,
)
from ..secret_guard import Redactor
from .base import AIProvider, Message, ProviderResponse
from .claude_cli import ClaudeCLIProvider
from .gemini_cli import GeminiCLIProvider
from .ollama import OllamaProvider
from .openai_compat import PRESETS, OpenAICompatibleProvider

if TYPE_CHECKING:
    from ..config import ModelTarget, Settings
    from ..observability import EventLog

Builder = Callable[[str, "Settings"], AIProvider]
PLANNED: dict[str, str] = {}


def _int(settings: Settings, key: str, default: int) -> int:
    try:
        return int(settings.get(key, str(default)))
    except ValueError as exc:
        raise ConfigurationError(f"{key} must be an integer") from exc


def _ollama(name: str, s: Settings) -> AIProvider:
    timeout_key = "OLLAMA_TIMEOUT_SECONDS" if s.get("OLLAMA_TIMEOUT_SECONDS") else "OLLAMA_TIMEOUT"
    return OllamaProvider(s.get("OLLAMA_BASE_URL", "http://localhost:11434"),
                          num_ctx=_int(s, "OLLAMA_NUM_CTX", 16384), timeout=_int(s, timeout_key, 600))


def _claude_cli(name: str, s: Settings) -> AIProvider:
    return ClaudeCLIProvider(s.get("CLAUDE_CLI_COMMAND", "claude"), timeout=_int(s, "CLAUDE_CLI_TIMEOUT", 900),
                             use_api_key=(s.get("CLAUDE_CLI_USE_API_KEY", "false").lower() == "true"))


def _gemini_cli(name: str, s: Settings) -> AIProvider:
    return GeminiCLIProvider(s.get("GEMINI_CLI_COMMAND", "gemini"), timeout=_int(s, "GEMINI_CLI_TIMEOUT", 900),
                             use_api_key=(s.get("GEMINI_CLI_USE_API_KEY", "false").lower() == "true"))


def _openai_compatible(name: str, s: Settings) -> AIProvider:
    default_url, prefix = PRESETS.get(name, (None, name.upper().replace("-", "_")))
    base_url = s.get(f"{prefix}_BASE_URL", default_url)
    if not base_url:
        raise ConfigurationError(f"Unknown provider '{name}': define {prefix}_BASE_URL for an OpenAI-compatible endpoint")
    return OpenAICompatibleProvider(name, base_url, s.get(f"{prefix}_API_KEY"), timeout=_int(s, "PROVIDER_TIMEOUT", 300))


class ProviderFactory:
    _builders: dict[str, Builder] = {"ollama": _ollama, "claude_cli": _claude_cli, "gemini_cli": _gemini_cli}

    @classmethod
    def register(cls, name: str, builder: Builder) -> None:
        cls._builders[name.lower()] = builder

    @classmethod
    def create(cls, provider_name: str, config: Settings) -> AIProvider:
        name = provider_name.lower()
        if name in cls._builders:
            return cls._builders[name](name, config)
        if name in PLANNED:
            raise ConfigurationError(f"Provider '{name}' is planned for {PLANNED[name]}")
        return _openai_compatible(name, config)


class ProviderChain:
    """What agents see: `generate()` for a role, with configured fallbacks.

    Fallback only happens on infrastructure errors (rate limit, outage, missing
    config for a fallback) - never because the answer was bad. Every attempt is
    logged so a run shows which model actually produced each output.
    """

    def __init__(self, role: str, settings: Settings, log: EventLog | None = None,
                 factory: type[ProviderFactory] = ProviderFactory):
        cfg = settings.role(role)
        self.role = role
        self.targets: list[ModelTarget] = [cfg.primary] + (list(cfg.fallbacks) if settings.fallback_enabled else [])
        self.settings = settings
        self.log = log
        self.factory = factory
        # Targets that failed for a non-transient reason (not logged in, not installed, account
        # not eligible) are skipped for the rest of this chain's life instead of failing every call.
        self.disabled: dict[str, str] = {}
        # The single boundary to every provider (Claude CLI, Gemini API/CLI, OpenAI-compatible, Ollama): whatever
        # each path already redacted, nothing leaves with a secret value or a known secret pattern in it.
        self.redactor = Redactor(settings.secret_values())

    async def generate(self, messages: list[Message], system: str | None = None,
                       json_mode: bool = False) -> ProviderResponse:
        messages = [{**m, "content": self.redactor(m.get("content") or "")} for m in messages]
        system = self.redactor(system) if system else system
        errors: list[str] = []
        attempts: list[Exception] = []  # the original exceptions, so callers can classify the failure
        for index, target in enumerate(self.targets):
            if str(target) in self.disabled:
                errors.append(f"{target}: skipped ({self.disabled[str(target)]})")
                continue
            try:
                provider = self.factory.create(target.provider, self.settings)
                response = await provider.generate(messages, model=target.model, system=system, json_mode=json_mode)
            except (ProviderError, ConfigurationError) as exc:
                # A misconfigured *primary* is a user error: surface it immediately.
                if isinstance(exc, ConfigurationError) and index == 0:
                    raise
                errors.append(f"{target}: {exc}")
                attempts.append(exc)
                self._log("provider_failed", target, result=type(exc).__name__, error=str(exc))
                if isinstance(exc, (ProviderAuthError, ProviderUnavailableError, ConfigurationError)):
                    self.disabled[str(target)] = type(exc).__name__
                continue
            self._log("provider_call", target, result="ok", duration=response.duration,
                      fallback_index=index or None, usage=response.usage or None)
            return response
        failure = ProviderError(f"All providers failed for role '{self.role}': " + " | ".join(errors))
        failure.attempts = attempts  # type: ignore[attr-defined]
        raise failure

    def _log(self, action: str, target: ModelTarget, **fields) -> None:
        if self.log:
            self.log.event("agents", action, agent=self.role, provider=target.provider, model=target.model, **fields)
