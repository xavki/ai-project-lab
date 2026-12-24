"""Gemini through the official Gemini CLI (`gemini -p`).

Uses whatever the CLI is logged into (e.g. a Google account on the free tier),
no API key needed. Like the Claude CLI adapter it only returns text: it runs in
an empty temporary directory and in the default approval mode, so any tool the
model tries to use needs an approval that never comes in non-interactive mode.
The system prompt is passed through GEMINI_SYSTEM_MD (a file), and the user
prompt through stdin, which avoids Windows command-line quoting limits.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from ..errors import ProviderAuthError, ProviderError, ProviderUnavailableError, RateLimitError
from .base import AIProvider, Message, ProviderResponse, render_transcript

_LIMIT_MARKERS = ("quota", "rate limit", "resource_exhausted", "429", "too many requests")
_AUTH_MARKERS = ("login", "authenticate", "auth", "api key", "credentials")
# Google moved free personal access ("Code Assist for individuals") to Antigravity for some accounts.
_INELIGIBLE_MARKERS = ("ineligible", "migrate to the antigravity", "assist for individuals")
_PROMPT_SUFFIX = "Answer the request above."


class GeminiCLIProvider(AIProvider):
    name = "gemini_cli"

    def __init__(self, command: str = "gemini", timeout: float = 900, use_api_key: bool = False):
        self.command = command
        self.timeout = timeout
        self.use_api_key = use_api_key  # False: strip GEMINI_API_KEY so the logged-in account is used

    def _executable(self) -> str:
        exe = shutil.which(self.command)
        if not exe:
            raise ProviderUnavailableError(f"gemini_cli: '{self.command}' not found in PATH "
                                           "(npm install -g @google/gemini-cli)", self.name)
        return exe

    def _env(self, system_file: Path | None) -> dict[str, str]:
        env = dict(os.environ)
        if not self.use_api_key:
            env.pop("GEMINI_API_KEY", None)
            env.pop("GOOGLE_API_KEY", None)
        if system_file is not None:
            env["GEMINI_SYSTEM_MD"] = str(system_file)
        return env

    async def generate(self, messages: list[Message], model: str | None = None,
                       system: str | None = None, tools: list[dict] | None = None,
                       json_mode: bool = False) -> ProviderResponse:
        exe = self._executable()
        prompt = render_transcript(messages)
        if json_mode:
            prompt += "\n\nRespond with a single JSON object only."
        start = time.monotonic()
        with tempfile.TemporaryDirectory(prefix="ai-lab-gemini-") as tmp:
            system_file = None
            if system:
                system_file = Path(tmp) / "system.md"
                system_file.write_text(system, encoding="utf-8")
            args = [exe, "-p", _PROMPT_SUFFIX, "--output-format", "json"]
            if model:
                args += ["-m", model]
            try:
                proc = await asyncio.to_thread(
                    subprocess.run, args, input=prompt, capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=self.timeout, cwd=tmp, env=self._env(system_file))
            except subprocess.TimeoutExpired:
                raise ProviderError(f"gemini_cli: timed out after {self.timeout}s", self.name) from None
            except OSError as exc:
                raise ProviderUnavailableError(f"gemini_cli: cannot start: {exc}", self.name) from None
        return self._parse(proc, model, time.monotonic() - start)

    def _parse(self, proc: subprocess.CompletedProcess, model: str | None, duration: float) -> ProviderResponse:
        out = (proc.stdout or "").strip()
        data = None
        if out.startswith("{"):
            try:
                data = json.loads(out)
            except json.JSONDecodeError:
                data = None
        error = data.get("error") if isinstance(data, dict) else None
        if proc.returncode != 0 or error:
            detail = (json.dumps(error) if error else (proc.stderr or out))[-500:]
            lowered = detail.lower()
            if any(m in lowered for m in _INELIGIBLE_MARKERS):
                raise ProviderAuthError(
                    "gemini_cli: this Google account can no longer use the Gemini CLI with personal login "
                    "(Google moved it to Antigravity). Use a free API key from Google AI Studio instead: "
                    "provider 'gemini' + GEMINI_API_KEY", self.name)
            if any(m in lowered for m in _LIMIT_MARKERS):
                raise RateLimitError(f"gemini_cli: quota/rate limit: {detail}", self.name)
            if any(m in lowered for m in _AUTH_MARKERS):
                raise ProviderAuthError(f"gemini_cli: not authenticated: {detail}", self.name)
            raise ProviderError(f"gemini_cli: exit {proc.returncode}: {detail}", self.name)
        # --output-format json -> {"response": "...", "stats": {...}}; older versions print plain text.
        text = data.get("response", "") if isinstance(data, dict) else out
        usage = (data.get("stats") or {}) if isinstance(data, dict) else {}
        return ProviderResponse(text or "", self.name, model or "default", duration,
                                usage if isinstance(usage, dict) else {})

    async def health(self) -> str:
        exe = self._executable()
        proc = await asyncio.to_thread(subprocess.run, [exe, "--version"], capture_output=True, text=True, timeout=60)
        return f"installed ({proc.stdout.strip() or 'unknown version'})"
