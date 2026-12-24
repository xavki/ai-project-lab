"""Native Ollama provider (independent from any router)."""

from __future__ import annotations

import asyncio
import time

from ..errors import ConfigurationError, ProviderError
from .base import AIProvider, Message, ProviderResponse
from .http import request_json


class OllamaProvider(AIProvider):
    name = "ollama"

    def __init__(self, base_url: str = "http://localhost:11434", num_ctx: int = 16384, timeout: float = 600):
        self.base_url = base_url.rstrip("/")
        # Ollama's default context is small and truncates prompts silently.
        self.num_ctx = num_ctx
        self.timeout = timeout

    async def generate(self, messages: list[Message], model: str | None = None,
                       system: str | None = None, tools: list[dict] | None = None,
                       json_mode: bool = False) -> ProviderResponse:
        if not model:
            raise ConfigurationError("ollama: a model name is required (e.g. qwen2.5-coder:7b)")
        payload: dict = {
            "model": model,
            "messages": ([{"role": "system", "content": system}] if system else []) + messages,
            "stream": False,
            "options": {"num_ctx": self.num_ctx},
        }
        if json_mode:
            payload["format"] = "json"
        start = time.monotonic()
        data = await asyncio.to_thread(request_json, "POST", f"{self.base_url}/api/chat", self.name, payload, None, self.timeout)
        try:
            text = data["message"]["content"]
        except (KeyError, TypeError):
            raise ProviderError("ollama: unexpected response shape", self.name) from None
        # done_reason is documented by the Ollama API ("stop", "unload", ...; "length" when a limit cut the reply).
        usage = {"prompt_tokens": data.get("prompt_eval_count"), "completion_tokens": data.get("eval_count"),
                 "done_reason": data.get("done_reason")}
        return ProviderResponse(text, self.name, model, time.monotonic() - start, usage)

    async def health(self) -> str:
        data = await asyncio.to_thread(request_json, "GET", f"{self.base_url}/api/tags", self.name, None, None, 10)
        models = [m.get("name") for m in data.get("models", [])]
        return f"reachable, models: {', '.join(models) or 'none pulled'}"
