"""Generic provider for any OpenAI-compatible `/chat/completions` endpoint.

One adapter covers 9Router, LiteLLM, Groq, Gemini (OpenAI endpoint), OpenRouter,
Cerebras, Mistral, GitHub Models, LM Studio, vLLM... Switching router or vendor
is a `.env` change, never a code change.
"""

from __future__ import annotations

import asyncio
import time

from ..errors import ConfigurationError, ProviderError
from .base import AIProvider, Message, ProviderResponse
from .http import request_json

# name -> (default base URL, env prefix for <PREFIX>_BASE_URL / <PREFIX>_API_KEY)
PRESETS: dict[str, tuple[str, str]] = {
    "9router": ("http://localhost:20128/v1", "ROUTER"),
    "litellm": ("http://localhost:4000/v1", "LITELLM"),
    "groq": ("https://api.groq.com/openai/v1", "GROQ"),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai", "GEMINI"),
    "openrouter": ("https://openrouter.ai/api/v1", "OPENROUTER"),
    "cerebras": ("https://api.cerebras.ai/v1", "CEREBRAS"),
    "mistral": ("https://api.mistral.ai/v1", "MISTRAL"),
    "github": ("https://models.github.ai/inference", "GITHUB_MODELS"),
    "lmstudio": ("http://localhost:1234/v1", "LMSTUDIO"),
}
LOCAL_HOSTS = ("localhost", "127.0.0.1", "[::1]")


class OpenAICompatibleProvider(AIProvider):
    def __init__(self, name: str, base_url: str, api_key: str | None = None,
                 timeout: float = 300, extra_headers: dict[str, str] | None = None):
        self.name = name
        self.base_url = base_url.rstrip("/")
        self._api_key = api_key
        self.timeout = timeout
        self.extra_headers = extra_headers or {}
        self.retries = 1
        self.retry_delay = 4.0  # seconds

    @property
    def is_local(self) -> bool:
        return any(h in self.base_url for h in LOCAL_HOSTS)

    def _headers(self) -> dict[str, str]:
        headers = dict(self.extra_headers)
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        return headers

    async def generate(self, messages: list[Message], model: str | None = None,
                       system: str | None = None, tools: list[dict] | None = None,
                       json_mode: bool = False) -> ProviderResponse:
        if not model:
            raise ConfigurationError(f"{self.name}: a model name is required (set <ROLE>_MODEL)")
        if not self._api_key and not self.is_local:
            raise ConfigurationError(f"{self.name}: missing API key")
        payload: dict = {"model": model, "messages": ([{"role": "system", "content": system}] if system else []) + messages}
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        url = f"{self.base_url}/chat/completions"
        start = time.monotonic()
        try:
            data = await self._post(url, payload)
        except ProviderError as exc:
            # Not every model supports response_format; retry once without it.
            if not (json_mode and exc.status == 400):
                raise
            payload.pop("response_format")
            data = await self._post(url, payload)
        try:
            text = data["choices"][0]["message"].get("content") or ""
        except (KeyError, IndexError, TypeError, AttributeError):
            raise ProviderError(f"{self.name}: unexpected response shape", self.name) from None
        return ProviderResponse(text, self.name, model, time.monotonic() - start, data.get("usage") or {})

    async def _post(self, url: str, payload: dict) -> dict:
        """POST with one retry on transient server errors (5xx, e.g. "high demand" 503s)."""
        for attempt in range(self.retries + 1):
            try:
                return await asyncio.to_thread(request_json, "POST", url, self.name, payload, self._headers(), self.timeout)
            except ProviderError as exc:
                if exc.status is None or exc.status < 500 or attempt == self.retries:
                    raise
                await asyncio.sleep(self.retry_delay * (attempt + 1))
        raise AssertionError("unreachable")

    async def health(self) -> str:
        if not self._api_key and not self.is_local:
            raise ConfigurationError(f"{self.name}: missing API key")
        await asyncio.to_thread(request_json, "GET", f"{self.base_url}/models", self.name, None, self._headers(), 20)
        return f"reachable ({self.base_url})"
